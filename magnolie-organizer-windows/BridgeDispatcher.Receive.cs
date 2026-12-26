using System.Text.Json;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

internal sealed partial class BridgeDispatcher
{
    private readonly object receiveConfigurationGate = new();
    private readonly System.Collections.Concurrent.ConcurrentDictionary<string, byte> receiveChoosers = new(StringComparer.Ordinal);

    private bool ReceiveOwnerCurrent(string? owner) => owner is not null && !disposed &&
        currentPlainTextAvailable && !restoreInProgress && NativeActorBookSource() == owner;

    private sealed record ReceiveBinding(string? Owner, string Device, string Destination, bool Automatic);

    // Both backends synchronously validate permission during installation. Until
    // the whole update succeeds, only its thread may see the new bindings
    // (also used to advertise both capabilities in the second identity).
    private sealed class ReceiveGrant(ReceiveBinding binding)
    {
        internal ReceiveBinding Binding => binding;
        internal volatile bool Active;

        private volatile int installingThread = Environment.CurrentManagedThreadId;
        internal Func<bool> Permission(BridgeDispatcher host) => () =>
            (Active || installingThread == Environment.CurrentManagedThreadId) && host.ReceiveOwnerCurrent(binding.Owner);
        internal void EndInstallation() => installingThread = 0;
    }

    private ReceiveGrant? fileGrant, clipboardGrant;

    private void ConfigureReceive(bool enabled, string device, string directory = "", bool chooseEach = true,
        bool clipboard = false, bool automaticClipboard = false, string? expectedOwner = null)
    {
        lock (receiveConfigurationGate)
        {
            var owner = NativeActorBookSource();
            if (expectedOwner is not null && owner != expectedOwner) return;
            if (!ReceiveOwnerCurrent(owner)) enabled = clipboard = false;
            var text = clipboard ? new ReceiveBinding(owner, device, "", automaticClipboard) : null;
            var downgrade = text is { Automatic: false } && clipboardGrant is { Active: true } previous &&
                previous.Binding == (text with { Automatic = true });
            var upgrade = text is { Automatic: true } && clipboardGrant is { Active: true } manual &&
                manual.Binding == (text with { Automatic = false });
            if (!upgrade && clipboardGrant is { } oldText && oldText.Binding != text) oldText.Active = false;

            void ClearFiles()
            {
                if (fileGrant is not { Active: false }) return;
                kdeInstance?.ConfigureFileReceive(false, "", "");
                fileGrant = null;
            }
            void ClearText()
            {
                if (clipboardGrant is not { Active: false }) return;
                kdeInstance?.ConfigureClipboardReceive(false, "", false);
                clipboardGrant = null;
            }

            ReceiveBinding? files = null;
            try
            {
                try
                {
                    if (enabled)
                    {
                        var destination = chooseEach ? "" : directory.Length != 0 ? directory : NativeMethods.UserDownloadsPath();
                        files = new ReceiveBinding(owner, device, destination, false);
                    }
                }
                finally
                {
                    if (fileGrant is { } oldFiles && oldFiles.Binding != files) oldFiles.Active = false;
                    // This restriction must survive even a failed Downloads lookup.
                    if (downgrade)
                    {
                        clipboardGrant = new ReceiveGrant(text!);
                        kdeConnectSms.ConfigureClipboardReceive(true, device, false, clipboardGrant.Permission(this));
                        clipboardGrant.Active = true;
                    }
                }
                if (files is null) ClearFiles();
                if (text is null) ClearText();
                if (files is not null && fileGrant is not { Active: true })
                {
                    fileGrant = new ReceiveGrant(files);
                    kdeConnectSms.ConfigureFileReceive(true, device, files.Destination, fileGrant.Permission(this));
                }
                if (upgrade) clipboardGrant!.Active = false;
                if (text is not null && clipboardGrant is not { Active: true })
                {
                    clipboardGrant = new ReceiveGrant(text);
                    kdeConnectSms.ConfigureClipboardReceive(true, device, automaticClipboard, clipboardGrant.Permission(this));
                }
                if (fileGrant is not null && files is not null) fileGrant.Active = true;
                if (clipboardGrant is not null && text is not null) clipboardGrant.Active = true;
            }
            finally
            {
                // Invalidate even a backend that wrote preferences before throwing.
                // A failed disable keeps an inactive entry so the next call retries.
                fileGrant?.EndInstallation();
                clipboardGrant?.EndInstallation();
                try { ClearFiles(); }
                finally { ClearText(); }
            }
        }
    }

    private void ApplySavedReceiveConfiguration()
    {
        lock (receiveConfigurationGate)
        {
            var owner = NativeActorBookSource();
            var parsed = false;
            try
            {
                using var document = JsonDocument.Parse(currentPlainText);
                var root = document.RootElement;
                if (owner is not null && root.TryGetProperty("einstellungen", out var settings) && settings.TryGetProperty("sync", out var sync) &&
                    sync.TryGetProperty("kdeEmpfang", out var receive) && receive.ValueKind == JsonValueKind.Object)
                {
                    var files = Boolean(receive, "dateien");
                    var device = Text(receive, "geraetId");
                    var directory = Text(receive, "ordner");
                    var chooseEach = !receive.TryGetProperty("ordnerBeiAnnahme", out var choose) || choose.ValueKind != JsonValueKind.False;
                    var clipboard = Boolean(receive, "zwischenablage");
                    var automatic = Boolean(receive, "zwischenablageAutomatisch");
                    parsed = true;
                    ConfigureReceive(files, device, directory, chooseEach, clipboard, automatic, owner);
                }
                else ConfigureReceive(false, "");
            }
            catch (Exception error) when (error is JsonException or InvalidOperationException or InvalidDataException or IOException
                or UnauthorizedAccessException or System.Runtime.InteropServices.COMException)
            {
                if (!parsed) ConfigureReceive(false, "");
                RotatingLog.Append(Path.Combine(paths.Logs, "background.log"), "KDE receive configuration: " + error.GetType().Name);
            }
        }
    }

    private static bool ReceiveId(string id) => id.Length == 32 && id.All(char.IsAsciiHexDigitLower);

    private async Task KdeReceiveAsync(JsonElement message)
    {
        var command = Text(message, "cmd");
        if (command == "kde_receive_settings")
        {
            var settingsOwner = NativeActorBookSource();
            if (!ReceiveOwnerCurrent(settingsOwner)) return;
            ConfigureReceive(Boolean(message, "files"), Text(message, "deviceId"), Text(message, "directory"),
                !message.TryGetProperty("chooseEach", out var choose) || choose.ValueKind != JsonValueKind.False,
                Boolean(message, "clipboard"), Boolean(message, "automaticClipboard"), settingsOwner);
            return;
        }
        if (command == "kde_receive_directory")
        {
            var requestId = Text(message, "requestId");
            if (!Guid.TryParse(requestId, out _)) return;
            var owner = NativeActorBookSource();
            if (!ReceiveOwnerCurrent(owner)) return;
            using var dialog = new FolderBrowserDialog { Description = T("Choose folder …"), UseDescriptionForTitle = true,
                ShowNewFolderButton = true, SelectedPath = Text(message, "directory") };
            var selected = dialog.ShowDialog(form) == DialogResult.OK && ReceiveOwnerCurrent(owner) &&
                KdeIncomingFileBatch.RealDirectoryChain(dialog.SelectedPath) ? dialog.SelectedPath : "";
            await form.SendAsync("App.kdeEmpfangsordner", new { requestId, pfad = selected });
            return;
        }
        var id = Text(message, "id");
        if (!ReceiveId(id)) return;
        if (command == "kde_receive_angebot")
        {
            var clipboard = kdeInstance?.CurrentClipboardReceiveProposal(id);
            if (clipboard is not null && ReceiveOwnerCurrent(NativeActorBookSource()))
            {
                await form.SendAsync("App.kdeEmpfangGeprueft", new { id, live = true, kind = "clipboard",
                    text = clipboard.Text, automatic = clipboard.Automatic });
                return;
            }
            var live = kdeInstance?.CurrentFileReceiveProposal(id);
            await form.SendAsync("App.kdeEmpfangGeprueft", live is null ? new { id, live = false } :
                (object)new { id, live = true, destination_fixed = live.DestinationFixed,
                    files = live.Files.Select(file => new { name = file.Name, size = file.Size }) });
            return;
        }
        if (command == "kde_receive_decide" && kdeInstance?.CurrentClipboardReceiveProposal(id) is not null)
        {
            var accept = Boolean(message, "accept") && ReceiveOwnerCurrent(NativeActorBookSource());
            var text = kdeInstance.TakeClipboardReceive(id, accept);
            if (text is not null && ReceiveOwnerCurrent(NativeActorBookSource()))
            {
                if (text.Length == 0) Clipboard.Clear(); else Clipboard.SetText(text);
            }
            await form.SendAsync("App.kdeEmpfangBeendet", new { id });
            return;
        }
        if (command == "kde_receive_decide" && !Boolean(message, "accept"))
        {
            QueueNetworkCommand(() => kdeConnectSms.RejectFileReceiveAsync(id), "kde");
            return;
        }
        // Even a caller using the old direct-accept command must select a native
        // destination. Frontend-supplied paths never authorize publication.
        var proposal = kdeInstance?.CurrentFileReceiveProposal(id);
        if (proposal is null || !ReceiveOwnerCurrent(NativeActorBookSource()))
        { await form.SendAsync("App.kdeEmpfangBeendet", new { id }); return; }
        if (!receiveChoosers.TryAdd(id, 0)) return;
        var queued = false;
        try
        {
            var owner = NativeActorBookSource();
            var selected = "";
            if (!proposal.DestinationFixed)
            {
                using var dialog = new FolderBrowserDialog { Description = T("Choose folder …"),
                    UseDescriptionForTitle = true, ShowNewFolderButton = true };
                if (kdeInstance?.CurrentFileReceiveProposal(id) is null || !ReceiveOwnerCurrent(owner)) return;
                if (dialog.ShowDialog(form) != DialogResult.OK)
                {
                    QueueNetworkCommand(() => kdeConnectSms.RejectFileReceiveAsync(id), "kde");
                    await form.SendAsync("App.kdeEmpfangBeendet", new { id }); return;
                }
                selected = dialog.SelectedPath;
            }
            if (!ReceiveOwnerCurrent(owner) || kdeInstance?.CurrentFileReceiveProposal(id) is null)
            { await form.SendAsync("App.kdeEmpfangBeendet", new { id }); return; }
            QueueNetworkCommand(async () =>
            {
                try
                {
                    if (!ReceiveOwnerCurrent(owner) || kdeInstance?.CurrentFileReceiveProposal(id) is null) return;
                    using var deadline = NetworkDeadline(TimeSpan.FromMinutes(10));
                    var result = await kdeConnectSms.AcceptFileReceiveAsync(id, selected, deadline.Token).ConfigureAwait(false);
                    await form.SendAsync("App.kdeEmpfangErgebnis", result).ConfigureAwait(false);
                }
                finally
                {
                    receiveChoosers.TryRemove(id, out _);
                    var retry = kdeInstance?.CurrentFileReceiveProposal(id);
                    if (retry is not null && ReceiveOwnerCurrent(owner)) HandleKdeFileProposed(retry);
                }
            }, "kde", reason =>
            {
                receiveChoosers.TryRemove(id, out _);
                return form.SendAsync("App.kdeEmpfangBeendet", new { id });
            });
            queued = true;
        }
        finally { if (!queued) receiveChoosers.TryRemove(id, out _); }
    }

    internal Task PresentPendingKdeFileOffersAsync() => SafeBackgroundAsync(async () =>
    {
        if (!ReceiveOwnerCurrent(NativeActorBookSource()) || kdeInstance is not { } backend) return;
        foreach (var id in backend.PendingFileReceiveIds())
            await PresentKdeFileOfferAsync(id, notify: false);
    });

    private void HandleKdeFileProposed(KdeFileReceiveProposal proposal) =>
        _ = SafeBackgroundAsync(() => PresentKdeFileOfferAsync(proposal.Id, notify: true));

    private async Task PresentKdeFileOfferAsync(string id, bool notify)
    {
        var live = kdeInstance?.CurrentFileReceiveProposal(id);
        if (live is null || receiveChoosers.ContainsKey(id) || !ReceiveOwnerCurrent(NativeActorBookSource())) return;
        if (notify)
            form.ShowTelefonNotification(T("Receive files"), T("Open") + " · " + live.Files.Count.ToString(System.Globalization.CultureInfo.InvariantCulture));
        await form.SendAsync("App.kdeEmpfangAngebot", new { id = live.Id, device_id = live.DeviceId,
            size = live.Size, destination_fixed = live.DestinationFixed,
            files = live.Files.Select(file => new { name = file.Name, size = file.Size }) });
    }

    private void HandleKdeClipboardProposed(KdeClipboardReceiveProposal proposal) => _ = SafeBackgroundAsync(async () =>
    {
        if (kdeInstance?.CurrentClipboardReceiveProposal(proposal.Id) is null || !ReceiveOwnerCurrent(NativeActorBookSource())) return;
        if (!proposal.Automatic) form.ShowTelefonNotification(T("Transfer received text to the clipboard"), T("Open"));
        await form.SendAsync("App.kdeEmpfangAngebot", new { id = proposal.Id });
    });

    private void HandleKdeFileReceiveProgress(KdeFileReceiveProgress progress) => _ = SafeBackgroundAsync(async () =>
    {
        if (progress.State is "expired" or "rejected" or "saved")
            await form.SendAsync("App.kdeEmpfangBeendet", new { id = progress.Id });
        else if (progress.State == "failed")
            await form.SendAsync("App.kdeEmpfangFehler", new { id = progress.Id, fehler = T("KDE Connect reception failed.") });
    });

    private void HandleKdeFileSaved(KdeSavedIncomingFile file) => _ = SafeBackgroundAsync(() =>
        form.SendAsync("App.kdeDateiEmpfangen", new { name = file.Name, size = file.Size }));
}
