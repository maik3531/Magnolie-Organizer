using System.Text.Json;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

internal sealed partial class BridgeDispatcher
{
    private bool calendarRepairOffered;
    private bool calendarRepairRecoveryBlocked;
    private bool calendarReminderProjectionNeedsRefresh;

    private static bool CalendarRepairFailure(Exception error) => error is IOException or UnauthorizedAccessException or
        InvalidDataException or InvalidOperationException or JsonException or FormatException or OverflowException or
        ArgumentException or System.Security.Cryptography.CryptographicException;

    private bool CalendarRepairPending => calendarRepairRecoveryBlocked || calendarRepairReceipts.Pending;

    private bool RestorePendingDuringCalendarRepair()
    {
        var path = Path.Combine(paths.Telefon, "restore-fence.json");
        return restoreInProgress || Path.Exists(path) || Path.Exists(AtomicStore.BackupPath(path));
    }

    private bool ResumeCalendarRepairAtStartup()
    {
        try
        {
            var pending = calendarRepairReceipts.Pending;
            calendarRepairReceipts.Finish();
            calendarReminderProjectionNeedsRefresh |= pending;
            calendarRepairRecoveryBlocked = false;
        }
        catch (Exception error) when (CalendarRepairFailure(error))
        {
            calendarRepairRecoveryBlocked = true;
            RotatingLog.Append(Path.Combine(paths.Logs, "bridge.log"), "Calendar repair: " + error.Message);
        }
        return !calendarRepairRecoveryBlocked;
    }

    private async Task<bool> RecoverCalendarRepairBeforeOpenAsync()
    {
        // Both InitializeAsync and UnlockAsync must stop before recovery or migration.
        if (passwordRestartRequired) return false;
        if (!CalendarRepairPending) return true;
        await MutationGate.Global.WaitAsync(backgroundLifetime.Token);
        try
        {
            if (passwordRestartRequired) return false;
            await reminders.ShutdownAsync();
            if (!ResumeCalendarRepairAtStartup()) return false;
            reminders = new ReminderScheduler(paths.ReminderState, form.ShowScheduledReminder);
            return true;
        }
        finally { MutationGate.Global.Release(); }
    }

    private async Task<(string Plain, string Stored)> OfferCalendarRepairAsync(string plain, string stored)
    {
        if (calendarRepairOffered || RestorePendingDuringCalendarRepair() ||
            !form.Visible || form.WindowState == FormWindowState.Minimized)
            return (plain, stored);
        CalendarPairRepair? pair;
        try
        {
            pair = await Task.Run(() => JsonNode.Parse(plain) is JsonObject book ? CalendarPairRepair.Find(book) : null,
                backgroundLifetime.Token);
        }
        catch (Exception error) when (CalendarRepairFailure(error)) { return (plain, stored); }
        if (pair is null || disposed || !form.Visible || form.WindowState == FormWindowState.Minimized) return (plain, stored);
        var revision = store.ReadRawRevision(paths.Data);
        if (revision is null || store.Read(paths.Data) != stored || store.ReadRawRevision(paths.Data) != revision)
            throw new InvalidDataException(T("The save request is invalid."));
        var session = encryption.Session;
        calendarRepairOffered = true;
        var appointment = pair.Kept;
        var title = CalendarPairRepair.Text(appointment, "titel");
        var date = CalendarPairRepair.Text(appointment, "datum");
        var time = CalendarPairRepair.Text(appointment, "zeit");
        var shortTitle = title.Length == 0 ? T("Untitled appointment") : title[..Math.Min(title.Length, 150)];
        var description = string.Join(" · ", new[] { shortTitle, date, time }.Where(value => value.Length != 0));
        if (MessageBox.Show(form, T("Merge this pair individually") + Environment.NewLine + Environment.NewLine + description,
                T("Calendar") + " · " + T("Duplicates"), MessageBoxButtons.OKCancel,
                MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) != DialogResult.OK)
            return (plain, stored);

        await MutationGate.Global.WaitAsync(backgroundLifetime.Token);
        try
        {
            if (disposed || passwordRestartRequired || RestorePendingDuringCalendarRepair() || !ReferenceEquals(session, encryption.Session) ||
                store.ReadRawRevision(paths.Data) != revision || store.Read(paths.Data) != stored)
                throw new InvalidDataException(T("The save request is invalid."));
            await reminders.ShutdownAsync();
            var committed = await Task.Run(() => CommitCalendarRepair(pair, revision, session is not null));
            reminders = new ReminderScheduler(paths.ReminderState, form.ShowScheduledReminder);
            if (committed is not { } result)
            {
                await ReportErrorAsync("calendar_repair", T("The required recovery snapshot could not be created."));
                return (plain, stored);
            }
            calendarReminderProjectionNeedsRefresh = true;
            actorBookOwner.InvalidateSaved();
            baumSyncSnapshot.Saved(plain, result.Plain, null, changed: true, covered: false);
            contactCleanupSnapshot.Saved(result.Plain);
            return result;
        }
        finally { MutationGate.Global.Release(); }
    }

    private (string Plain, string Stored)? CommitCalendarRepair(CalendarPairRepair pair, string revision, bool encrypted)
    {
        var next = pair.Proposed.ToJsonString();
        var nextStored = encrypted ? encryption.EncryptData(next) : next;
        string? after = null;
        try
        {
            var checkpoint = recovery.CreateExactBook(pair.Original, AppVersion,
                encrypted ? encryption.EncryptData : null, encrypted ? encryption.DecryptDataWithSession : null,
                SnapshotReason.PreChange);
            var archived = recovery.ReadPayload(checkpoint.Id);
            if (EncryptionService.IsEncrypted(archived) != encrypted)
                throw new InvalidDataException(T("The required recovery snapshot could not be created."));
            if (encrypted) archived = encryption.DecryptDataWithSession(archived);
            if (!NativeBookJson.Same(GesamtarchivService.ReadOriginalBook(archived, requireExactBook: true).Daten, pair.Original) ||
                store.ReadRawRevision(paths.Data) != revision)
                throw new InvalidDataException(T("The required recovery snapshot could not be created."));
            after = calendarRepairReceipts.Prepare(pair, revision, nextStored);
            store.WriteRecoverableJson(paths.Data, nextStored);
            calendarRepairReceipts.Finish();
        }
        catch (Exception error) when (CalendarRepairFailure(error))
        {
            if (!ResumeCalendarRepairAtStartup()) throw;
            var actual = store.ReadRawRevision(paths.Data);
            if (actual == revision) return null;
            if (after is null || actual != after) throw;
        }
        if (store.ReadRawRevision(paths.Data) != after || store.Read(paths.Data) != nextStored ||
            store.Read(AtomicStore.BackupPath(paths.Data)) != nextStored)
            throw new IOException(T("The save request is invalid."));
        return (next, nextStored);
    }

    private async Task RefreshCalendarProjectionAfterOpenAsync()
    {
        if (!calendarReminderProjectionNeedsRefresh) return;
        try
        {
            RefreshReminderData(currentPlainText, encryption.Session is not null);
            calendarReminderProjectionNeedsRefresh = false;
        }
        catch (Exception error) when (CalendarRepairFailure(error))
        {
            await ReportErrorAsync("calendar_repair", error.Message);
        }
    }
}
