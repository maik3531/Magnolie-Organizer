using System.Net;
using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;
using System.Diagnostics;
using Microsoft.Data.Sqlite;

namespace MagnolieOrganizer.Windows;

internal sealed partial class BridgeDispatcher : IDisposable
{
    private readonly MainForm form;
    private readonly WindowsPaths paths;
    private readonly AtomicStore store = new();
    private EncryptionService encryption = new();
    private readonly HttpClient http = DeadlineHttp.Create(TimeSpan.FromSeconds(15));
    private string currentPlainText = "{}";
    private readonly ContactCleanupSnapshot contactCleanupSnapshot = new();
    private readonly SyncSnapshotHandoff syncSnapshotHandoff = new();
    private readonly BaumSyncSnapshot baumSyncSnapshot = new();
    private string currentEnvelope = "";
    private readonly NativeBookOwnerScope actorBookOwner = new();
    private ContactSourceSavedCommit? contactSourceSavedCommit;
    private ContactSourceSavedCommit OriginalContactCommit => LazyInitializer.EnsureInitialized(ref contactSourceSavedCommit, () => new(NativeActorSavedBook));
    private bool plainTextAvailable;
    private bool currentPlainTextAvailable
    {
        get => !passwordRestartRequired && Volatile.Read(ref plainTextAvailable);
        set { actorBookOwner.SetReady(value); Volatile.Write(ref plainTextAvailable, value); }
    }
    internal string? NativeActorBookSource() => actorBookOwner.Current(Path.GetFullPath(paths.Data),
        currentPlainTextAvailable && !restoreInProgress && !disposed);
    internal NativeBookSaveState? NativeActorSavedBook()
    {
        var state = actorBookOwner.SaveState(Path.GetFullPath(paths.Data), currentPlainTextAvailable && !restoreInProgress && !disposed);
        return state is not null && state.Sequence > 0 && state.Sha256 == BaumSyncSnapshot.Hash(currentPlainText) ? state : null;
    }
    internal NativeActorBookSnapshot? NativeActorBook() =>
        NativeActorBookSnapshot.Capture(NativeActorSavedBook, () => currentPlainTextAvailable && !restoreInProgress && !disposed ? currentPlainText : null);
    private int failedUnlocks;
    private long unlockBlockedUntil;
    private ReminderScheduler reminders;
    private readonly CalendarRepairReceiptTransition calendarRepairReceipts;
    private readonly SemaphoreSlim bridgeCommands = new(1, 1);
    private string pendingTelefonPairingId = "";
    private string pendingKdePairingId = "";
    private readonly RecoveryJournal recovery;
    private readonly System.Threading.Timer recoveryTimer;
    private bool startupRecoveryChecked;
    private DateTimeOffset lastRecoveryMaintenance = DateTimeOffset.MinValue;
    private readonly byte[]? contributorHash = ReadContributorHash();
    private readonly WindowsUpdateService updates;
    private readonly CloudBackupService cloudBackups;
    private readonly FirstRunSetupSelections? setupSelections;
    private bool postStartActionHandled;
    private string firewallHint = "";
    private bool disposed;

    internal BridgeDispatcher(MainForm form, WindowsPaths paths,
        FirstRunSetupSelections? setupSelections = null)
    {
        this.form = form;
        this.paths = paths;
        this.setupSelections = setupSelections;
        calendarRepairReceipts = new CalendarRepairReceiptTransition(paths, store);
        var repairReady = ResumeCalendarRepairAtStartup();
        reminders = new ReminderScheduler(paths.ReminderState, form.ShowScheduledReminder);
        if (repairReady) LoadPersistentReminders();
        recovery = new RecoveryJournal(paths.RecoveryJournal, paths.RecoverySettings, store);
        recoveryTimer = new System.Threading.Timer(_ => QueueBackground(RunPeriodicSnapshotAsync), null,
            TimeSpan.FromMinutes(1), TimeSpan.FromMinutes(1));
        http.DefaultRequestHeaders.UserAgent.ParseAdd($"Magnolie-Organizer-Windows/{AppVersion}");
        updates = new WindowsUpdateService(paths.Root);
        cloudBackups = new CloudBackupService(paths.CloudBackupPassword);
        cloudWorker = new CloudBackupWorker(cloudBackups, Path.Combine(paths.Root, "cloud-backup-state.json"), AppVersion, form.SendAsync);
    }

    internal async Task HandleAsync(string rawMessage)
    {
        if (disposed) return;
        if (BridgeDispatcherContract.IsCompactSaveEnvelope(rawMessage))
        {
            // Preserve command order, but do not parse/copy/hash large profiles
            // on the WinForms thread. HandleCoreAsync performs full validation.
            await bridgeCommands.WaitAsync(backgroundLifetime.Token);
            try { await QueueBackground(() => HandleCoreAsync(rawMessage), ownsBridgeLane: true); }
            finally { bridgeCommands.Release(); }
            return;
        }
        using (var parsed = BridgeDispatcherContract.Parse(rawMessage))
        {
            var command = parsed.RootElement.GetProperty("cmd").GetString()!;
            if (command == "telefon_medien" && Text(parsed.RootElement, "action") is not ("activate" or "trash_purge" or "trash_empty" or "status" or "mode" or "settings" or "pick_destination" or "cancel"))
            {
                var mediaRequest = Text(parsed.RootElement, "requestId"); var mediaPeer = Text(parsed.RootElement, "device_id");
                QueueNetworkCommand(() => HandleCoreAsync(rawMessage), "phone", code => form.SendAsync("MagnolieMedia.receive", new {
                    requestId = mediaRequest, device_id = mediaPeer, ok = false, state = "held", error = code }));
                return;
            }
            if (command is "wetter" or "feiertage" or "update_pruefen" or "journal_liste" or "import_lokal" or
                "update_herunterladen" or "eds_status" or "graph_anmelden" or "baum_suchen" or "baum_paaren" or "baum_briefkasten_pruefen" or "baum_dav_pruefen" or "dav_originale_ordner_pruefen" or "baum_mailbox_schreibpruefen" or "kde_sms_senden" or "cloud_sicherung_test" or
                "baum_ein" or "baum_mcp" or "baum_teilen" or "baum_delegieren" or "baum_rueckmeldung" or "baum_weitergeben" or "baum_weitergabe_annehmen" or "telefon_mcp" or "kde_mcp" or "notiz_versand" or "telefon_ein" or "telefon_verbindung_ein" or
                "telefon_status_anfordern" or "telefon_entwickler_diagnose" or "kde_dateisystem_stand" or "kde_dateisystem_oeffnen" or "telefon_waehlen" or "telefon_annehmen" or "telefon_auflegen" or
                "sync" or "kontakt_originalquellen_freigabe" or "kontakt_originalquellen_update" or "personal_sync_senden" or "personal_sync_lauf_senden" or "handbuch_herunterladen" or "baum_internet_adresse" or
                "telefon_oeffnen" or "telefon_verbinden" or "telefon_pairing_oeffnen" or "kde_pairing_start" or "kde_pairing_complete" or
                "kde_paaren" or "kde_pairing_confirm" or "kde_paarung_bestaetigen" or "baum_briefkasten_speichern" or "graph_client_id_speichern" or
                "internet_konto_anmelden" or "internet_konten_status" or "internet_konto_verwalten" or "internet_konten_mcp" or "telefon_kontaktfotos" or "telefon_kontakte" or "telefon_kontaktgruppen" or "telefon_kontaktwerte" or "telefon_kontaktgruppentitel" or "zeitzone_erkennen")
            {
                var owner = command is "telefon_kontaktfotos" or "telefon_kontakte" ? "kontaktfotos" :
                    command is "sync" or "kontakt_originalquellen_freigabe" or "kontakt_originalquellen_update" or "baum_briefkasten_speichern" or "graph_client_id_speichern" or "internet_konto_verwalten" ? "sync" :
                    command.StartsWith("personal_sync", StringComparison.Ordinal) || command.StartsWith("telefon", StringComparison.Ordinal) ? "phone" :
                    command.StartsWith("kde", StringComparison.Ordinal) ? "kde" :
                    command == "dav_originale_ordner_pruefen" || command.StartsWith("baum", StringComparison.Ordinal) ? "baum" :
                    command.StartsWith("update", StringComparison.Ordinal) || command == "handbuch_herunterladen" ? "update" : command;
                if (command is "internet_konto_anmelden" or "internet_konto_verwalten" or "internet_konten_status" or "internet_konten_mcp")
                {
                    // Copy only the reply selectors before the parsed document is disposed.
                    var initial = command == "internet_konten_status" && Boolean(parsed.RootElement, "initial");
                    var requestId = command is "internet_konten_mcp" or "internet_konten_status" ? Text(parsed.RootElement, "requestId") : "";
                    if (!initial && command != "internet_konten_mcp")
                        currentAccountStatusId = requestId;
                    var claimed = 0;
                    QueueNetworkCommand(() =>
                    {
                        // Once dispatched the operation owns its reply. A later exception
                        // cannot prove non-delivery or justify a second notification.
                        if (Interlocked.Exchange(ref claimed, 1) != 0) return Task.CompletedTask;
                        return HandleCoreAsync(rawMessage);
                    }, owner, code =>
                    {
                        if (Interlocked.Exchange(ref claimed, 1) != 0) return Task.CompletedTask;
                        return command switch
                        {
                            "internet_konto_anmelden" => form.SendAsync("App.internetKontoAnmeldung",
                                new { ok = false, fehler = T("Account sign-in could not be started. Please try again.") }),
                            "internet_konto_verwalten" => form.SendAsync("App.internetKontoVerwaltet",
                                new { ok = false, fehler = T("Unavailable") }),
                            "internet_konten_status" => SendAccountStatusAsync(initial, requestId,
                                new { bereit = false, fehler = T("Unavailable") }),
                            _ => form.SendAsync("App.internetKontenMcp", new { requestId, ok = false,
                                code = code == "source_changed" ? "locked_or_cancelled" : code })
                        };
                    });
                    return;
                }
                var revision = Volatile.Read(ref graphRevision);
                var syncReplyId = command == "sync" && Boolean(parsed.RootElement, "mcp") ? Text(parsed.RootElement, "transactionId") : "";
                var originalContactReplyId = Text(parsed.RootElement, "requestId");
                QueueNetworkCommand(() =>
                {
                    if (command != "graph_anmelden") return HandleCoreAsync(rawMessage);
                    lock (serviceGate) return revision != graphRevision ? Task.CompletedTask : HandleCoreAsync(rawMessage);
                }, owner, command == "update_pruefen"
                    ? code => SendUpdateAsync(originalContactReplyId, new { ok = false, code, fehler = T("That did not work.") })
                    : command == "dav_originale_ordner_pruefen"
                    ? code => form.SendAsync("App.davOriginaleOrdnerPruefung", new { requestId = originalContactReplyId, ok = false, code })
                    : command is "kontakt_originalquellen_freigabe" or "kontakt_originalquellen_update"
                    ? code => form.SendAsync(command == "kontakt_originalquellen_freigabe" ? "App.originalKontaktFreigabe" : "App.originalKontaktErgebnis",
                        new { requestId = originalContactReplyId, ok = false, code })
                    : syncReplyId.Length == 0 ? null : code => form.SendAsync("App.syncMcpFehler", new { nativeId = syncReplyId, code }));
                return;
            }
        }
        await bridgeCommands.WaitAsync(backgroundLifetime.Token);
        try { await HandleCoreAsync(rawMessage); }
        finally { bridgeCommands.Release(); }
    }

    private async Task HandleCoreAsync(string rawMessage)
    {
        JsonDocument document;
        try { document = BridgeDispatcherContract.Parse(rawMessage); }
        catch (InvalidDataException) { return; }
        using (document)
        {
            var message = document.RootElement;
            if (message.ValueKind != JsonValueKind.Object || !message.TryGetProperty("cmd", out var commandNode))
                return;
            var command = commandNode.GetString() ?? "";
            try
            {
                switch (command)
                {
                    case "bereit": form.StartMcpServer(); await InitializeAsync(); break;
                    case "zeitzone_erkennen": await DetectTimeZoneAsync(message); break;
                    case "mcp_antwort": form.McpReply(message); break;
                    case "entsperren": await UnlockAsync(Text(message, "kennwort")); break;
                    case "kennwort_setzen": await SetPasswordAsync(message); break;
                    case "password_status": await ReadPasswordStatusAsync(message); break;
                    case "kennwort_entfernen": await RemovePasswordAsync(message); break;
                    case "speichern": await SaveAsync(message); break;
                    case "contributor_pruefen": await CheckContributorAsync(Text(message, "key")); break;
                    case "beenden": form.RequestClose(); break;
                    case "beenden_bereit": form.CloseAfterSave(); break;
                    case "beenden_abgebrochen": form.CancelClose(); break;
                    case "ablage_kopieren": SetClipboard(Text(message, "text")); break;
                    case "ablage_holen": await GetClipboardAsync(); break;
                    case "sicherung": await BackupAsync(message); break;
                    case "cloud_sicherung_status": await SendCloudBackupStatusAsync(requestId: Text(message, "requestId")); break;
                    case "cloud_sicherung_kennwort": await StoreCloudBackupPasswordAsync(Text(message, "kennwort"), Text(message, "requestId")); break;
                    case "cloud_sicherung_test": await RunCloudBackupTestAsync(Text(message, "requestId"), Text(message, "sourceToken")); break;
                    case "sicherung_waehlen": await SelectBackupAsync(); break;
                    case "sicherung_wiederherstellen": await RestoreBackupAsync(message); break;
                    case "sicherung_pruefen": await PreviewBackupAsync(message); break;
                    case "journal_liste": await SendRecoveryStatusAsync(Text(message, "requestId")); break;
                    case "journal_erzeugen":
                    case "journal_manuell": await CreateManualSnapshotAsync(Text(message, "requestId")); break;
                    case "journal_vorschau": await PreviewSnapshotAsync(SnapshotId(message), Text(message, "requestId"), !message.TryGetProperty("verify", out var verifySnapshot) || verifySnapshot.GetBoolean()); break;
                    case "journal_intervall": recovery.SetInterval(Text(message, "intervall")); await SendRecoveryStatusAsync(); break;
                    case "journal_anzahl": recovery.SetMaximum(Integer(message, "maximum")); await SendRecoveryStatusAsync(); break;
                    case "journal_aufbewahrung": recovery.SetRetention(Text(message, "modus"), Integer(message, "maximum"), Integer(message, "tage")); await SendRecoveryStatusAsync(); break;
                    case "journal_einstellungen_setzen": await ApplyRecoverySettingsAsync(message); break;
                    case "journal_loeschen": await DeleteSnapshotsAsync(message); break;
                    case "journal_wiederherstellen": await RestoreSnapshotAsync(message); break;
                    case "mutations_snapshot": await CreateMutationSnapshotAsync(message); break;
                    case "gesamtarchiv_waehlen": await SelectGesamtarchivAsync(); break;
                    case "gesamtarchiv_pruefen": await PreviewGesamtarchivAsync(Text(message, "pfad"), Text(message, "kennwort"), Text(message, "requestId")); break;
                    case "gesamtarchiv_importieren": await ImportGesamtarchivAsync(message); break;
                    case "gesamtarchiv_exportieren": await ExportGesamtarchivAsync(Text(message, "kennwort"), Text(message, "pfad"), Text(message, "requestId"), message.TryGetProperty("overwrite", out var overwriteArchive) && overwriteArchive.GetBoolean()); break;
                    case "ordner_waehlen": await SelectFolderAsync(); break;
                    case "drucken":
                        if (Text(message, "requestId") is { Length: > 0 } printRequest)
                        {
                            try
                            {
                                var printHtml = Text(message, "html");
                                if (Encoding.UTF8.GetByteCount(printHtml) > 750000) throw new InvalidDataException("Print page exceeds correlated request limit.");
                                await form.ShowPrintDialogAsync(printHtml);
                                await form.SendAsync("App.printErgebnis", new { requestId = printRequest, ok = true, stage = "dialog_requested", dialogAction = "unknown" });
                            }
                            catch (Exception)
                            { await form.SendAsync("App.printErgebnis", new { requestId = printRequest, ok = false, code = "native_operation_failed" }); }
                        }
                        else form.ShowPrintDialog(Text(message, "html"));
                        break;
                    case "notiz_anhang_datei": await HandleAttachmentFileAsync(message); break;
                    case "zeichenblatt_svg_speichern":
                        var svgBytes = DrawingSvg.Validate(Text(message, "svg"));
                        using (var svgDialog = new SaveFileDialog { Title = T("Save"), FileName = Path.GetFileName(Text(message, "name")),
                            Filter = "SVG (*.svg)|*.svg", DefaultExt = "svg", AddExtension = true, OverwritePrompt = true })
                            if (svgDialog.ShowDialog(form) == DialogResult.OK) await File.WriteAllBytesAsync(svgDialog.FileName, svgBytes);
                        break;
                    case "zeichenblatt_exportieren":
                    {
                        var vector = DrawingSvg.Validate(Text(message, "svg"));
                        var raster = AttachmentFile.Parse(Text(message, "png"), "drawing.png");
                        var editable = Text(message, "json");
                        if (editable.Length > 0 && JsonNode.Parse(editable) is not JsonObject) throw new InvalidDataException("Invalid drawing format.");
                        using var drawingDialog = new SaveFileDialog { Title = T("Save as…"),
                            FileName = Path.GetFileNameWithoutExtension(Text(message, "name")),
                            Filter = "PNG (*.png)|*.png|SVG (*.svg)|*.svg" + (editable.Length > 0 ? "|Magnolie JSON (*.json)|*.json" : ""), DefaultExt = "png", AddExtension = true, OverwritePrompt = true };
                        if (drawingDialog.ShowDialog(form) == DialogResult.OK)
                        {
                            var extension = Path.GetExtension(drawingDialog.FileName).ToLowerInvariant();
                            var svg = extension == ".svg" || extension.Length == 0 && drawingDialog.FilterIndex == 2;
                            var json = extension == ".json" || extension.Length == 0 && drawingDialog.FilterIndex == 3;
                            await File.WriteAllBytesAsync(drawingDialog.FileName, json ? System.Text.Encoding.UTF8.GetBytes(editable) : svg ? vector : raster.Bytes);
                        }
                        break;
                    }
                    case "zeichenblatt_svg_pruefen":
                    {
                        var requestId = Text(message, "requestId");
                        try { _ = DrawingSvg.Validate(Text(message, "svg")); await form.SendAsync("App.zeichenSvgGeprueft", new { requestId, ok = true }); }
                        catch (Exception error) when (error is InvalidDataException or System.Xml.XmlException) { await form.SendAsync("App.zeichenSvgGeprueft", new { requestId, ok = false }); }
                        break;
                    }
                    case "zeichenblatt_pdf_oeffnen":
                    {
                        var requestId = Text(message, "requestId");
                        try
                        {
                            if (!currentPlainTextAvailable) throw new InvalidOperationException("locked");
                            var preview = await PdfPreview.RenderAsync(Text(message, "daten"), message.GetProperty("seite").GetInt32());
                            await form.SendAsync("App.zeichenPdfGeoeffnet", new { requestId, ok = true, pages = preview.Pages, page = preview.Page, data = preview.Data });
                        }
                        catch (Exception) { await form.SendAsync("App.zeichenPdfGeoeffnet", new { requestId, ok = false, fehler = T("The file could not be read.") }); }
                        break;
                    }
                    case "update_oeffnen": await OpenValidatedResultAsync("App.updateGeoeffnet",
                        Text(message, "url"), updates.IsValidatedReleaseUrl); break;
                    case "handbuch_herunterladen": await DownloadManualAsync(message); break;
                    case "handbuch_oeffnen": await OpenManualAsync(); break;
                    case "protokoll_zeigen": await OpenLogsAsync(); break;
                    case "medikament_suchen": OpenMedicine(Text(message, "name")); break;
                    case "mail": await OpenAddressResultAsync(MailUri(message)); break;
                    case "karte": await OpenAddressResultAsync(MapUri(message)); break;
                    case "sozial": await OpenAddressResultAsync(SocialUri(message)); break;
                    case "update_pruefen": await CheckUpdateAsync(Text(message, "requestId")); break;
                    case "update_herunterladen": await DownloadUpdateAsync(); break;
                    case "update_installieren": await PrepareUpdateInstallationAsync(); break;
                    case "wetter": await FetchWeatherAsync(message); break;
                    case "feiertage": await FetchHolidaysAsync(message); break;
                    case "regional_einstellungen": await SaveRegionalSettingsAsync(message); break;
                    case "regional_einstellungen_status": await SendRegionalSettingsAsync(Text(message, "requestId")); break;
                    case "import": await ImportAsync(message); break;
                    case "import_lokal": await ImportLocalAsync(message); break;
                    case "export": await ExportAsync(message); break;
                    case "brief": await CreateLetterAsync(message); break;
                    case "adressen_ods": await CreateSpreadsheetAsync(message, "Adressen", "Magnolie-Adressen.ods"); break;
                    case "planer_ods": await CreateSpreadsheetAsync(message, "Planer", "Magnolie-Planer.ods"); break;
                    case "gesundheit_ods": await CreateHealthSpreadsheetAsync(message); break;
                    case "zeit_ods": await CreateTimeSpreadsheetAsync(message); break;
                    case "eds_status": await ContactSourcesAsync(Text(message, "requestId")); break;
                    case "internet_konto_anmelden": await SignInInternetAccountAsync(message); break;
                    case "internet_konten_status": await InternetAccountStatusAsync(Boolean(message, "initial"), Text(message, "requestId"), Boolean(message, "manual")); break;
                    case "internet_konten_mcp": await ManagedAccountMcpAsync(message); break;
                    case "internet_konto_verwalten": await ManageInternetAccountAsync(message); break;
                    case "thunderbird_einrichten":
                        try
                        {
                            var extensionPath = ThunderbirdBridge.InstallHost();
                            System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo("explorer.exe")
                            { ArgumentList = { "/select,", extensionPath }, UseShellExecute = false });
                            await form.SendAsync("App.thunderbirdEinrichtung", new { pfad = extensionPath });
                        }
                        catch (Exception error)
                        {
                            await ReportErrorAsync(command, error.ToString());
                            await form.SendAsync("App.thunderbirdEinrichtung", new { fehler = T("That did not work.") });
                        }
                        break;
                    case "sync": await SynchronizeContactsAsync(message); break;
                    case "kontakt_originalquellen_freigabe": await ConfigureOriginalContactSourcesAsync(message); break;
                    case "kontakt_originalquellen_widerrufen": await RevokeOriginalContactSourcesAsync(message); break;
                    case "kontakt_originalquellen_update": await UpdateOriginalContactSourcesAsync(message); break;
                    case "notes_original_save_cancel": NativeNotesUi?.Cancel(Text(message, "token")); break;
                    case "notes_original_ready": await AcceptNotesReadinessAsync(Text(message, "token"), Boolean(message, "bereit")); break;
                    case "notes_setup_prepared": await AcceptNotesSetupPreparationAsync(Text(message, "token"), Boolean(message, "bereit"), Text(message, "standSha256")); break;
                    case "sync_commit":
                        if (Text(message, "requestId") is { Length: > 0 } commitRequest)
                        {
                            var committed = false;
                            try { committed = CommitSynchronization(Text(message, "transactionId")); } catch (Exception) { }
                            await form.SendAsync("App.syncCommitErgebnis", new { requestId = commitRequest, transactionId = Text(message, "transactionId"), ok = committed });
                        }
                        else CommitSynchronization(Text(message, "transactionId"));
                        break;
                    case "graph_client_id_speichern": await SaveGraphConfigurationAsync(message); break;
                    case "graph_anmelden": await SignInGraphAsync(); break;
                    case "graph_abmelden": await SignOutGraphAsync(); break;
                    case "lo_benutzer":
                        await form.SendAsync("App.loBenutzer", await Task.Run(() => PersonalUserData()));
                        break;
                    case "tray_einstellungen":
                        if (message.TryGetProperty("einstellungen", out var tray)) await form.ApplyTraySettingsAsync(tray, Text(message, "requestId"), message.TryGetProperty("expectedState", out var trayExpected) ? trayExpected : default);
                        break;
                    case "tray_status": await form.SendTrayStatusAsync(Text(message, "requestId")); break;
                    case "tray_darstellung_test": await HandleTrayVisualTestAsync(message, clear: false); break;
                    case "tray_darstellung_test_ende": await HandleTrayVisualTestAsync(message, clear: true); break;
                    case "background_settings_get":
                    case "background_settings_set":
                        await form.SendAsync("App.backgroundSettings", new { ok = false, supported = false, requestId = Text(message, "requestId"), code = "unsupported_feature" });
                        break;
                    case "tray_zaehler": form.UpdateTrayCounter(Integer(message, "anzahl")); break;
                    case "rechtschreibung": break;
                    case "vorschlaege": await SpellSuggestionsAsync(message); break;
                    case "wort_merken": await RememberWordAsync(message); break;
                    case "baum_stand": await baum.ReportStatusAsync(); break;
                    case "baum_mcp": await BaumMcpAsync(message); break;
                    case "baum_ein":
                        if (Boolean(message, "an")) await EnsureFirewallAsync();
                        await baum.SwitchAsync(Boolean(message, "an"), Text(message, "name"));
                        break;
                    case "baum_suchen": await baum.SearchAsync(); break;
                    case "baum_paaren": await baum.PairV1Async(Text(message, "adresse"), Integer(message, "port"), Text(message, "fingerabdruck"), Boolean(message, "anfrage")); break;
                    case "baum_bestaetigen": await baum.ConfirmAsync(Text(message, "kennung"), Boolean(message, "ja"), Text(message, "fingerabdruck")); break;
                    case "baum_entfernen": await baum.RemoveAsync(Text(message, "kennung")); break;
                    case "baum_partner_einstellungen": await baum.SetPartnerAsync(Text(message, "kennung"), Boolean(message, "vertraut"), Boolean(message, "kontakte"), Boolean(message, "kontaktLoeschen"), Text(message, "fernAdresse"), Port(message, "fernPort")); break;
                    case "baum_weitergabe_erlauben": await baum.SetSharingPermissionAsync(Text(message, "kennung"), Text(message, "fingerabdruck"), Boolean(message, "erlaubt")); break;
                    case "baum_weitergeben": await baum.ShareConnectionAsync(Text(message, "kennung"), Text(message, "ziel"), Text(message, "fingerabdruck"), Text(message, "zielFingerabdruck")); break;
                    case "baum_weitergabe_annehmen": await baum.AcceptSharedOfferAsync(Text(message, "id"), Boolean(message, "ja")); break;
                    case "baum_delegieren": await BaumSendAsync(message, "aufgabe", "aufgabe"); break;
                    case "baum_teilen": await BaumSendAsync(message, Text(message, "art"), "inhalt"); break;
                    case "baum_rueckmeldung": await BaumSendAsync(message, "stand", "stand"); break;
                    case "baum_eingang_geleert": BaumClearInbox(message); break;
                    case "baum_paarungsdatei_erzeugen": await CreateBaumPairingFileAsync(message); break;
                    case "baum_paarungsdatei_importieren": await ImportBaumPairingFileAsync(); break;
                    case "baum_internet_adresse": await BaumInternetAddressAsync(); break;
                    case "baum_briefkasten_status": await ReportDavAccountStatusAsync(Text(message, "requestId")); break;
                    case "baum_briefkasten_speichern": await SaveDavAccountAsync(message); break;
                    case "baum_briefkasten_pruefen": await baum.TestMailboxAsync(); break;
                    case "baum_dav_pruefen": await TestDavConnectionAsync(message); break;
                    case "dav_originale_ordner_pruefen": await TestDavFileCollectionAsync(message); break;
                    case "baum_mailbox_schreibpruefen": await TestMailboxWriteAsync(message); break;
                    case "graph_konto_stand": await ReportGraphAccountAsync(Text(message, "requestId")); break;
                    case "graph_konto_aendern": await ChangeGraphAccountMcpAsync(message); break;
                    case "graph_mcp_start": await GraphMcpSignInAsync(message, "start"); break;
                    case "graph_mcp_status": await GraphMcpSignInAsync(message, "status"); break;
                    case "graph_mcp_cancel": await GraphMcpSignInAsync(message, "cancel"); break;
                    case "telefon_stand":
                    case "telefon_verbindung_stand": await telefon.ReportStatusAsync(); break;
                    case "telefon_medien":
                        Task? mediaHandling = null;
                        HandleNativeMediaUi(message, ref mediaHandling);
                        if (mediaHandling is not null) await mediaHandling;
                        else await form.SendAsync("MagnolieMedia.receive", new { requestId = Text(message, "requestId"), device_id = Text(message, "device_id"), ok = true, supported = false });
                        break;
                    case "telefon_mcp": await TelefonMcpAsync(message); break;
                    case "telefon_ein":
                    case "telefon_verbindung_ein":
                        if (Boolean(message, "an")) await EnsureFirewallAsync();
                        await telefon.SwitchAsync(Boolean(message, "an"));
                        break;
                    case "telefon_pairing_oeffnen":
                    case "telefon_verbinden":
                        await EnsureFirewallAsync();
                        await telefon.StartPairingAsync();
                        break;
                    case "telefon_pairing_abbrechen": CancelTelefonPairing(); break;
                    case "telefon_pairing_bestaetigen":
                    case "telefon_paarung_bestaetigen": ConfirmTelefonPairing(message); break;
                    case "telefon_entfernen": await RemoveTelefonAsync(Text(message, "kennung")); break;
                    case "telefon_status_anfordern": await telefon.RequestDeviceStatusAsync(Text(message, "kennung"), Text(message, "requestId")); break;
                    case "kde_dateisystem_stand":
                    case "kde_dateisystem_oeffnen":
                        await KdeFilesystemAsync(message);
                        break;
                    case "telefon_entwickler_diagnose":
                    {
                        var requestId = Text(message, "requestId"); var kennung = Text(message, "kennung");
                        try
                        {
                            if (!currentPlainTextAvailable) throw new InvalidOperationException("developer_diagnostics_unavailable");
                            var diagnose = await telefon.ReadDeveloperDiagnosticsAsync(kennung, backgroundLifetime.Token);
                            if (!currentPlainTextAvailable) throw new InvalidOperationException("developer_diagnostics_unavailable");
                            await form.SendAsync("App.telefonEntwicklerDiagnose", new { requestId, kennung, ok = true, diagnose });
                        }
                        catch (Exception error)
                        { await form.SendAsync("App.telefonEntwicklerDiagnose", new { requestId, kennung, ok = false, fehler = error.Message }); }
                        break;
                    }
                    case "telefon_oeffnen": await OpenDeviceAsync(Text(message, "kennung")); break;
                    case "telefon_freigabe": await telefon.SetGrantAsync(Text(message, "kennung"), Text(message, "name"), Boolean(message, "an")); break;
                    case "telefon_freigaben": await telefon.SetLocalGrantsAsync(Boolean(message, "smsEmpfangen"), Boolean(message, "benachrichtigungen")); break;
                    case "telefon_waehlen": await DialTelefonAsync(message); break;
                    case "telefon_annehmen": await AnswerTelefonAsync(message); break;
                    case "telefon_auflegen": await EndTelefonCallAsync(message); break;
                    case "telefon_bluetooth_schalten": await SetTelefonBluetoothAsync(message); break;
                    case "telefon_sms_benachrichtigen": form.ShowTelefonMessage(Text(message, "name"), Text(message, "text"),
                        new JsonObject { ["nummer"] = Text(message, "nummer"), ["device_id"] = Text(message, "kennung") }); break;
                    case "telefon_meldung_anzeigen": form.ShowTelefonNotification(Text(message, "app"),
                        string.Join(": ", new[] { Text(message, "titel"), Text(message, "text") }.Where(value => value.Length > 0))); break;
                    case "telefon_anruf_anzeigen": form.ShowIncomingCall(message); break;
                    case "telefon_anruf_lautstaerke_wiederherstellen": break;
                    case "personal_sync_einstellungen": await telefon.SetPersonalSyncAsync(Text(message, "kennung"), Boolean(message, "eigen"), Boolean(message, "autoWlan")); break;
                    case "personal_sync_notizrichtung": await telefon.SetNoteModeAsync(Text(message, "kennung"), Text(message, "modus")); break;
                    case "personal_sync_gemeinsam_initialisieren":
                        await telefon.SetCommonPreferencesAsync(Text(message, "kennung"), Text(message, "fingerabdruck"),
                            JsonNode.Parse(message.GetProperty("initial").GetRawText())!.AsObject()); break;
                    case "personal_sync_gemeinsam_start":
                        await telefon.StartCommonSyncAsync(Text(message, "kennung"), Text(message, "fingerabdruck"),
                            JsonNode.Parse(message.GetProperty("initial").GetRawText())!.AsObject()); break;
                    case "personal_sync_gemeinsam_aendern":
                    {
                        var id = Text(message, "kennung"); var field = Text(message, "feld"); var requestId = Text(message, "requestId");
                        try
                        {
                            await telefon.SetCommonPreferencesAsync(id, Text(message, "fingerabdruck"),
                                JsonNode.Parse(message.GetProperty("initial").GetRawText())!.AsObject(), field,
                                JsonNode.Parse(message.GetProperty("wert").GetRawText()));
                            if (requestId.Length > 0) await form.SendAsync("App.gemeinsameSyncGespeichert", new {
                                requestId, kennung = id, feld = field, ok = true, status = telefon.SharedPreferences(id) });
                        }
                        catch (Exception error)
                        {
                            if (requestId.Length == 0) throw;
                            await form.SendAsync("App.gemeinsameSyncGespeichert", new { requestId, kennung = id, feld = field, ok = false, fehler = error.Message });
                        }
                        break;
                    }
                    case "personal_sync_betrieb": await telefon.SetPersonalSyncModeAsync(Text(message, "kennung"), Boolean(message, "autoWlan"), Boolean(message, "loeschungenAuslassen")); break;
                    case "personal_sync_desktop_features": await telefon.SetDesktopFeaturesAsync(Boolean(message, "customTab"), Boolean(message, "baumAktiv")); break;
                    case "personal_sync_senden": await SendPersonalSyncAsync(message); break;
                    case "personal_sync_lauf_senden": await SendPersonalSyncRunAsync(message); break;
                    case "eigenes_profil_office":
                    {
                        var requestId = Text(message, "requestId");
                        try
                        {
                            var fields = Object(message, "felder").ToDictionary(pair => pair.Key, pair => pair.Value!.GetValue<string>());
                            var result = await Task.Run(() => LibreOfficeUserData.ExchangeProfile(requestId, Text(message, "operation"), fields, Text(message, "stamp")));
                            await form.SendAsync("App.eigenesProfilOffice", result);
                        }
                        catch (Exception error) { await form.SendAsync("App.eigenesProfilOffice", new { requestId, ok = false, fehler = error.Message }); }
                        break;
                    }
                    case "eigenes_profil_telefon":
                    {
                        var requestId = Text(message, "requestId"); var peerId = Text(message, "kennung");
                        try
                        {
                            if (!currentPlainTextAvailable) throw new InvalidOperationException("locked");
                            Func<bool>? sourceCurrent = null;
                            var source = await telefon.ReadOwnProfileAsync(peerId, CancellationToken.None, check => sourceCurrent = check);
                            var profile = source["profile"]!.AsObject();
                            if (profile["state"]!.GetValue<string>() != "available")
                            {
                                if (sourceCurrent?.Invoke() != true || !currentPlainTextAvailable || disposed || restoreInProgress)
                                    throw new InvalidOperationException("contacts_not_granted");
                                await form.SendAsync("App.eigenesProfilTelefon", new { requestId, device_id = peerId, ok = false, state = "unavailable" });
                                break;
                            }
                            var parsed = ExchangeCodec.ParseVCard(profile["vcard"]!.GetValue<string>());
                            if (parsed.Kontakte.Count != 1 || !currentPlainTextAvailable) throw new InvalidDataException("invalid_profile");
                            var data = parsed.Kontakte[0]!.DeepClone().AsObject();
                            foreach (var key in new[] { "id", "uid", "sync", "importBindungen", "baumKontakt" }) data.Remove(key);
                            if (sourceCurrent?.Invoke() != true || !currentPlainTextAvailable || disposed || restoreInProgress)
                                throw new InvalidOperationException("contacts_not_granted");
                            await form.SendAsync("App.eigenesProfilTelefon", new { requestId, device_id = peerId,
                                fingerprint = source["fingerprint"]!.GetValue<string>(), ok = true, data });
                        }
                        catch { await form.SendAsync("App.eigenesProfilTelefon", new { requestId, device_id = peerId, ok = false }); }
                        break;
                    }
                    case "personal_sync_attachment_index": await IndexPersonalSyncAttachmentsAsync(message); break;
                    case "telefon_personal_sync_commit": await CommitPersonalSyncAsync(message); break;
                    case "telefon_personal_connection_reply": await QueueScopedConnectionReplyAsync(message); break;
                    case "telefon_personal_connection_prepare": await PrepareScopedConnectionStartAsync(message); break;
                    case "telefon_personal_connection_start": await StageScopedConnectionStartAsync(message); break;
                    case "kde_sms_senden": await SendKdeSmsAsync(message); break;
                    case "telefon_kontaktfotos": await ReadContactPhotosAsync(message); break;
                    case "telefon_kontakte": await ReadContactPhotosAsync(message, fullContacts: true); break;
                    case "telefon_kontaktgruppen": await ContactGroupsAsync(message); break;
                    case "telefon_kontaktwerte": await ContactValuesAsync(message); break;
                    case "telefon_kontaktgruppentitel": await ContactGroupTitleAsync(message); break;
                    case "kde_zeichnen": await ConfigureDrawingInputAsync(message); break;
                    case "kde_medien_geraete":
                    case "kde_player_stand":
                    case "kde_player_waehlen":
                    case "kde_player_datei":
                    case "kde_player_titel":
                    case "kde_medien_stand":
                    case "kde_medien_aktion": await KdeMediaAsync(message); break;
                    case "telefon_screen_stand":
                    case "telefon_screen_start":
                    case "telefon_screen_stop": await PhoneScreenActionAsync(message); break;
                    case "telefon_webcam_stand":
                    case "telefon_webcam_start":
                    case "telefon_webcam_stop": await DesktopWebcamActionAsync(message); break;
                    case "kde_input_stand":
                    case "kde_input_einstellungen":
                    case "kde_input_senden": await KdeInputAsync(message); break;
                    case "kde_receive_settings":
                    case "kde_receive_directory":
                    case "kde_receive_decide":
                    case "kde_receive_angebot":
                    case "kde_receive_ziel_waehlen": await KdeReceiveAsync(message); break;
                    case "kde_pairing_start":
                    case "kde_pairing_complete":
                    case "kde_paaren": await EnsureFirewallAsync(); await StartKdePairingAsync(message); break;
                    case "kde_pairing_confirm": await ConfirmKdePairingAsync(pendingKdePairingId, Boolean(message, "ja")); break;
                    case "kde_paarung_bestaetigen": await ConfirmKdePairingAsync(Text(message, "kennung"), Boolean(message, "ja")); break;
                    case "kde_mcp": await KdeMcpAsync(message); break;
                    case "notiz_versand": await NoteSendAsync(message); break;
                    case "kde_reconnect": await telefon.ReportStatusAsync(); break;
                    case "kde_entfernen": kdeConnectSms.Remove(Text(message, "kennung")); break;
                    case "erinnerung_zeigen":
                        form.ShowReminder(Text(message, "kopf"), Text(message, "rumpf"), Text(message, "art"), Text(message, "stil"),
                            message.TryGetProperty("autoAusblenden", out var autoDismiss) && autoDismiss.ValueKind == JsonValueKind.False);
                        break;
                    case "erinnerung_einrichten": await ConfigureRemindersAsync(message); break;
                    case "reminder_privacy_status": await ReadReminderPrivacyAsync(message); break;
                    default: await ReportUnsupportedAsync(command); break;
                }
            }
            catch (Exception error)
            {
                if (command == "update_pruefen") throw; // QueueBackground owns the correlated failure.
                await ReportCommandErrorAsync(command, message, error.Message);
            }
        }
    }

    internal TelefonPeer[] ConfirmedDevicePartners() => telefonInstance?.Enabled == true ? telefonInstance.Peers : [];

    private async Task RemoveTelefonAsync(string id, string? expectedFingerprint = null, string? expectedRevision = null)
    {
        if (expectedFingerprint is not null) telefon.AssertMcpTarget(id, expectedFingerprint, expectedRevision);
        if (pendingTelefonPairingId == id) pendingTelefonPairingId = "";
        ClearPersonalSyncRuntime(id);
        await telefon.RemoveAsync(id, expectedFingerprint, expectedRevision);
    }

    private async Task SendKdeSmsAsync(JsonElement message)
    {
        var clientRef = Text(message, "clientRef");
        try
        {
            var result = await kdeConnectSms.SendWithResultAsync(Text(message, "nummer"), Text(message, "text"), Text(message, "land"), clientRef,
                Text(message, "device_id"), Text(message, "device_fingerprint"), backgroundLifetime.Token);
            await form.SendAsync("App.kdeSmsStatus", new { ok = result.Ok, state = result.State,
                device_id = result.DeviceId, client_ref = clientRef, error = result.Error ?? "" });
        }
        catch (Exception error)
        {
            await form.SendAsync("App.kdeSmsStatus", new { ok = false, state = "failed", client_ref = clientRef, error = error.Message });
        }
    }

    private async Task StartKdePairingAsync(JsonElement message)
    {
        if (Boolean(message, "erneuern"))
        {
            var id = Text(message, "kennung");
            if (id.Length == 0) throw new InvalidOperationException(T("The KDE Connect device to renew is missing."));
            kdeConnectSms.Remove(id);
        }
        var pairing = await kdeConnectSms.StartPairingAsync();
        pendingKdePairingId = pairing.DeviceId;
    }

    private async Task ConfirmKdePairingAsync(string deviceId, bool accept)
    {
        if (string.IsNullOrWhiteSpace(deviceId)) throw new InvalidOperationException(T("No KDE Connect pairing is awaiting confirmation."));
        await kdeConnectSms.ConfirmPairingAsync(deviceId, accept);
    }

    internal async Task OpenDeviceAsync(string id)
    {
        var partner = telefon.Peers.FirstOrDefault(item => item.Id == id);
        if (partner is null) return;
        telefon.ClearDeviceIdentifiers(id);
        var notifications = telefon.RecentNotifications(id);
        foreach (var notification in notifications.OfType<JsonObject>()) ResolveTelefonContact(notification, false);
        await form.SendAsync("App.geraetOeffnen", new
        {
            kennung = partner.Id,
            name = partner.Name,
            status = telefon.CachedDeviceStatus(id),
            grants = telefon.LocalGrants(),
            notifications
        });
    }

    private async Task HandleTelefonEventAsync(string function, object payload)
    {
        if (function == "App.telefonVerbindungStand") form.QueueTrayAppearanceRefresh();
        var message = payload as JsonObject ?? JsonSerializer.SerializeToNode(payload, JsonOptions.Default) as JsonObject;
        if (function == "App.telefonVerbindungStand" && message is not null)
        {
            await form.SendAsync("App.telefonStand", await BuildTelefonStatusAsync(message));
            return;
        }
        if (function == "App.telefonPaarung" && message is not null)
        {
            await HandleTelefonPairingEventAsync(message);
            return;
        }
        if (function == "App.telefonStatus" && message is not null)
        {
            object Current() => new { kennung = message["kennung"]?.GetValue<string>() ?? "", status = telefon.CurrentDeviceStatus(message) };
            await form.SendAsync("App.geraetStatus", message, Current);
            return;
        }
        if (function == "App.telefonPersonalSync" && message is not null)
        {
            await HandlePersonalSyncEventAsync(message);
            return;
        }
        if (function == "App.telefonPersonalSyncEinstellungen")
        {
            await telefon.ReportStatusAsync();
            return;
        }
        if (function == "App.telefonBenachrichtigung" && message is not null)
        {
            function = "App.telefonMeldung";
        }
        if (function == "App.telefonWaehlstatus") function = "App.telefonWaehlStatus";
        if (function == "App.telefonAnnehmstatus") function = "App.telefonAnnehmStatus";
        if (function == "App.telefonAuflegestatus") function = "App.telefonAuflegeStatus";
        if (function is "App.telefonAnnehmStatus" or "App.telefonAuflegeStatus" && message?["state"]?.GetValue<string>() == "failed")
            form.ShowTelefonNotification(NativeLocalization.Gettext("Phone"), NativeLocalization.Gettext(
                "Call controls unavailable. Check Android call permission; no dialer role is requested automatically."));
        if (function == "App.telefonEingehenderAnruf" && message is not null)
        {
            message = PhoneRegionInfo.Enrich(message);
            ResolveTelefonContact(message, true, "number");
            form.TrackIncomingCall(message);
            // Native dispatch works before WebView readiness and while the book is hidden.
            if (currentPlainTextAvailable && TelefonCallActions.IsRinging(message))
            {
                var settings = (JsonNode.Parse(currentPlainText) as JsonObject)?["einstellungen"];
                var options = settings?["adressen"]?["kommunikation"]?["anruf"];
                if (options?["art"]?.GetValue<string>() == "magnolie" && options["telefonId"]?.GetValue<string>() == message["device_id"]?.GetValue<string>() &&
                    (options["eingehendBenachrichtigen"]?.GetValue<bool>() == true || options["computerTelefonie"]?.GetValue<bool>() == true))
                    form.ShowIncomingCall(JsonSerializer.SerializeToElement(new { kennung = message["device_id"]?.GetValue<string>(),
                        callRef = message["call_ref"]?.GetValue<string>(), revision = message["revision"]?.GetValue<long>(),
                        annehmen = options["computerTelefonie"]?.GetValue<bool>() == true,
                        stil = settings?["erinnerung"]?["stil"]?.GetValue<string>() ?? "system" }));
            }
        }
        await form.SendAsync(function, message ?? payload);
    }

    private void ResolveTelefonContact(JsonObject message, bool sms, string phoneField = "from")
    {
        if (!currentPlainTextAvailable) return;
        try
        {
            var root = JsonNode.Parse(currentPlainText) as JsonObject; var contacts = root?["kontakte"] as JsonArray;
            var source = message["source"]?.GetValue<string>() ?? "";
            var sought = sms ? PhoneRegionInfo.MatchKey(message[phoneField]?.GetValue<string>()) : (message["sender"]?.GetValue<string>() ?? "").Trim().ToLowerInvariant();
            var matches = contacts?.OfType<JsonObject>().Where(contact => sms
                ? sought.Length > 0 && ContactPhones(contact).Any(phone => PhoneRegionInfo.MatchKey(phone) == sought)
                : (contact["sozialeMedien"] as JsonArray)?.OfType<JsonObject>().Any(item =>
                    (item["dienst"]?.GetValue<string>() ?? "").Equals(source, StringComparison.OrdinalIgnoreCase) &&
                    (item["wert"]?.GetValue<string>() ?? "").Trim().Equals(sought, StringComparison.OrdinalIgnoreCase)) == true).Take(2).ToArray() ?? [];
            if (matches.Length != 1) return;
            var contact = matches[0]; var name = string.Join(" ", new[] { contact["vorname"]?.GetValue<string>(), contact["nachname"]?.GetValue<string>() }.Where(value => !string.IsNullOrWhiteSpace(value)));
            if (name.Length == 0) name = contact["firma"]?.GetValue<string>() ?? "";
            message["kontaktName"] = name; message["kontaktId"] = contact["id"]?.GetValue<string>() ?? "";
            if ((contact["foto"]?.GetValue<string>() ?? "").StartsWith("data:image/", StringComparison.OrdinalIgnoreCase)) message["kontaktFoto"] = contact["foto"]!.DeepClone();
        }
        catch (Exception) { }
    }

    private static IEnumerable<string> ContactPhones(JsonObject contact)
    {
        if (contact["telefone"] is JsonArray phones) foreach (var phone in phones.OfType<JsonObject>()) yield return phone["wert"]?.GetValue<string>() ?? "";
        yield return contact["telefon"]?.GetValue<string>() ?? ""; yield return contact["mobil"]?.GetValue<string>() ?? "";
    }
    private async Task InitializeAsync()
    {
        if (passwordRestartRequired) { await SendPasswordRestartForInitAsync(); return; }
        await CancelNotesSetupAsync(); // Join explicit setup before replacing/locking the current native profile.
        currentPlainTextAvailable = false;
        if (!await RecoverCalendarRepairBeforeOpenAsync())
        {
            if (passwordRestartRequired) { await SendPasswordRestartForInitAsync(); return; }
            await form.SendAsync("App.init", new { gesperrt = true, neu = false, ladeFehler = T("The file could not be read.") });
            return;
        }
        var text = store.ReadRecoverableJson(paths.Data);
        recovery.ReleaseAbandonedRestoreLeases();
        if (EncryptionService.IsEncrypted(text))
        {
            currentEnvelope = text!;
            await form.SendAsync("App.init", new
            {
                gesperrt = true, wartet = 0, datenPfad = paths.Data,
                trayVerfuegbar = true, handbuchInstalliert = ManualInstalled(),
                handbuchVersion = ManualVersion(),
                teamsVerfuegbar = NativeMethods.HasUriScheme("msteams"),
                trayEinstellungen = form.CurrentTraySettings,
                contributorAktiv = contributorHash is not null,
                regional = RegionalSettings.Read(paths.RegionalSettings),
                setupSelections
            });
            return;
        }
        try { currentPlainText = text is null ? "{}" : (await OfferCalendarRepairAsync(text, text)).Plain; }
        catch (Exception error) when (CalendarRepairFailure(error))
        {
            await ReportErrorAsync("calendar_repair", error.Message);
            if (passwordRestartRequired) { await SendPasswordRestartForInitAsync(); return; }
            await form.SendAsync("App.init", new { gesperrt = true, neu = false, ladeFehler = T("The file could not be read.") });
            return;
        }
        await RefreshCalendarProjectionAfterOpenAsync();
        UpdateReminderRuntime(currentPlainText);
        await InitializeWithPlainTextAsync(currentPlainText, text is null);
        // Only the real initialization response enables writes, never a UI timeout.
        currentPlainTextAvailable = true;
        cloudWorker.UpdateSnapshot(currentPlainText);
        _ = QueueBackground(ResumeOptionalServicesAsync);
    }

    private async Task InitializeWithPlainTextAsync(string text, bool isNew = false)
    {
        JsonNode data;
        try { data = JsonNode.Parse(text) ?? new JsonObject(); }
        catch (JsonException) { data = new JsonObject(); }
        await form.SendAsync("App.init", new
        {
            gesperrt = false,
            kennwort = encryption.Session is not null,
            daten = data,
            neu = isNew,
            echterErststart = isNew,
            migriert = false,
            datenPfad = paths.Data,
            wayland = false,
            trayVerfuegbar = true,
            kontaktSyncPruefung = true,
            teamsVerfuegbar = NativeMethods.HasUriScheme("msteams"),
            trayEinstellungen = form.CurrentTraySettings,
            handbuchInstalliert = ManualInstalled(),
            handbuchVersion = ManualVersion(),
            contributorAktiv = contributorHash is not null,
            regional = RegionalSettings.Read(paths.RegionalSettings),
            setupSelections
        });
        if (!postStartActionHandled && setupSelections?.RestoreRequest == true)
        {
            postStartActionHandled = true;
            await SelectBackupAsync();
        }
        _ = QueueBackground(RunPeriodicSnapshotAsync);
    }

    private static string ManualPath => Path.Combine(AppContext.BaseDirectory, "handbuch", "index.html");

    private async Task SaveRegionalSettingsAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        try
        {
            if (!message.TryGetProperty("regional", out var regional)) throw new ArgumentException(T("The regional settings are invalid."));
            if (message.TryGetProperty("expectedBookSource", out var expectedSource) && expectedSource.GetString() != NativeActorBookSource())
                throw new InvalidOperationException("source_changed");
            var clean = string.IsNullOrEmpty(requestId) ? RegionalSettings.Write(paths.RegionalSettings, regional)
                : RegionalSettings.WriteChecked(paths.RegionalSettings, regional, message.TryGetProperty("expectedRegional", out var expected) ? expected : default);
            await form.SendAsync("App.regionalErgebnis", new { ok = true, requestId, regional = clean });
        }
        catch (Exception error)
        {
            await form.SendAsync("App.regionalErgebnis", new { ok = false, requestId,
                code = error.Message == "regional_conflict" ? "conflict" : error.Message == "source_changed" ? "source_changed" : error.Message == "invalid_regional_settings" ? "invalid_settings" : "native_operation_failed", fehler = error.Message });
        }
    }

    private async Task SendRegionalSettingsAsync(string requestId)
    {
        try { await form.SendAsync("App.regionalStand", new { ok = true, requestId, regional = RegionalSettings.ReadVerified(paths.RegionalSettings),
            time_zone_preview_version = 1, book_source = NativeActorBookSource() }); }
        catch (Exception) { await form.SendAsync("App.regionalStand", new { ok = false, requestId }); }
    }

    private static bool ManualInstalled() => File.Exists(ManualPath);

    internal static string ManualVersion(string? baseDirectory = null)
    {
        var path = Path.Combine(baseDirectory ?? AppContext.BaseDirectory, "handbuch", "version.json");
        try
        {
            using var document = JsonDocument.Parse(File.ReadAllText(path));
            var version = PropertyText(document.RootElement, "version").Trim();
            return VersionPattern().IsMatch(version) ? version : "";
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or JsonException) { return ""; }
    }

    private async Task OpenManualAsync()
    {
        var installed = ManualInstalled();
        var opened = installed && await form.OpenHandbookAsync(ManualPath);
        await form.SendAsync("App.handbuchGeoeffnet", new
        {
            ok = opened,
            fehler = opened ? "" : installed
                ? T("The manual could not be opened.")
                : T("The Magnolie manual is not installed.")
        });
    }

    private async Task HandleAttachmentFileAsync(JsonElement message)
    {
        var action = Text(message, "aktion");
        var requestId = Text(message, "requestId");
        if (!string.IsNullOrEmpty(requestId) && action == "save") action = "speichern";
        if (!string.IsNullOrEmpty(requestId) && action == "open") action = "oeffnen";
        if (action is not ("oeffnen" or "speichern"))
        {
            await form.SendAsync("App.notizAnhangDateiErgebnis", new { requestId, aktion = action, ok = false, abgebrochen = false });
            return;
        }
        try
        {
            var attachment = AttachmentFile.Parse(Text(message, "daten"), Text(message, "name"));
            if (action == "speichern")
            {
                if (!string.IsNullOrEmpty(requestId))
                {
                    var path = Path.GetFullPath(Text(message, "pfad"));
                    if (File.Exists(path) && !Boolean(message, "overwrite")) throw new IOException("export_target_exists");
                    if (string.Equals(path, Path.GetFullPath(paths.Data), StringComparison.OrdinalIgnoreCase) || new FileInfo(path).LinkTarget is not null)
                        throw new IOException("invalid_export_target");
                    await File.WriteAllBytesAsync(path, attachment.Bytes);
                    var actual = new byte[attachment.Bytes.Length];
                    using var input = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
                    if (input.Length != actual.Length) throw new IOException("export_verification_failed");
                    await input.ReadExactlyAsync(actual);
                    if (!actual.AsSpan().SequenceEqual(attachment.Bytes)) throw new IOException("export_verification_failed");
                    await form.SendAsync("App.notizAnhangDateiErgebnis", new { requestId, ok = true, pfad = path, bytes = actual.Length,
                        sha256 = Convert.ToHexString(SHA256.HashData(actual)).ToLowerInvariant() });
                    return;
                }
                using var dialog = new SaveFileDialog
                {
                    Title = T("Save") + " - " + T("Attachments"),
                    FileName = attachment.FileName,
                    Filter = AttachmentFilter(attachment.MimeType, attachment.Extension),
                    DefaultExt = attachment.Extension[1..],
                    AddExtension = true,
                    OverwritePrompt = true
                };
                if (dialog.ShowDialog(form) != DialogResult.OK)
                {
                    await form.SendAsync("App.notizAnhangDateiErgebnis", new { aktion = action, ok = false, abgebrochen = true });
                    return;
                }
                await File.WriteAllBytesAsync(dialog.FileName, attachment.Bytes);
            }
            else
            {
                var directory = Path.Combine(Path.GetTempPath(), "Magnolie Organizer", "Anhaenge");
                Directory.CreateDirectory(directory);
                CleanOldAttachments(directory);
                var path = Path.Combine(directory, Guid.NewGuid().ToString("N") + attachment.Extension);
                await File.WriteAllBytesAsync(path, attachment.Bytes);
                if (!ShellLauncher.OpenLocalFile(path, directory))
                {
                    try { File.Delete(path); } catch (Exception) { }
                    throw new IOException(T("No application is registered for the attachment."));
                }
            }
            await form.SendAsync("App.notizAnhangDateiErgebnis", new { requestId, aktion = action, ok = true, launched = action == "oeffnen", abgebrochen = false });
        }
        catch (Exception error) when (error is InvalidDataException or IOException or UnauthorizedAccessException or ArgumentException)
        {
            await form.SendAsync("App.notizAnhangDateiErgebnis", new { requestId, aktion = action, ok = false, abgebrochen = false });
        }
    }

    private static string AttachmentFilter(string mime, string extension) => mime switch
    {
        "image/jpeg" => "JPEG (*.jpg)|*.jpg",
        "image/png" => "PNG (*.png)|*.png",
        "image/webp" => "WebP (*.webp)|*.webp",
        "image/gif" => "GIF (*.gif)|*.gif",
        _ => $"PDF (*{extension})|*{extension}"
    };

    private static void CleanOldAttachments(string directory)
    {
        var cutoff = DateTime.UtcNow.AddDays(-7);
        try
        {
            foreach (var file in Directory.EnumerateFiles(directory))
            {
                try { if (File.GetLastWriteTimeUtc(file) < cutoff) File.Delete(file); }
                catch (Exception error) when (error is IOException or UnauthorizedAccessException) { }
            }
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException) { }
    }

    internal static byte[]? ReadContributorHash()
    {
        var path = Path.Combine(AppContext.BaseDirectory, "build-config.json");
        try
        {
            if (!File.Exists(path) || new FileInfo(path).Length > 4096) return null;
            using var document = JsonDocument.Parse(File.ReadAllText(path));
            if (!document.RootElement.TryGetProperty("contributorHash", out var node)) return null;
            var value = node.GetString() ?? "";
            return Regex.IsMatch(value, "^[0-9a-fA-F]{64}$")
                ? Convert.FromHexString(value)
                : null;
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or JsonException or FormatException)
        {
            return null;
        }
    }

    private async Task CheckContributorAsync(string key)
    {
        var actual = SHA256.HashData(Encoding.UTF8.GetBytes(key));
        var valid = contributorHash is not null &&
            CryptographicOperations.FixedTimeEquals(actual, contributorHash);
        await form.SendAsync("App.contributorGeprueft", new { ok = valid });
    }

    private async Task SaveAsync(JsonElement message, NativeHistoricalWriterInvocation? historical = null, NotesOriginalBootstrapSave? notesBootstrap = null,
        NotesOriginalController.SaveCompletion? notesCompletion = null)
    {
        var locked = false;
        var contactAckCommitted = false;
        Func<Task>? contactAckCompletion = null;
        void FailNotesCompletion() { try { notesCompletion?.Failed(); } catch (Exception) { } } // Never block native failure reporting.
        var id = Integer(message, "id");
        Task RejectSaveAsync(string error) => passwordRestartRequired
            ? form.SendAsync("App.gespeichert", new { id, ok = false, committed = false, reloadRequired = true, fehler = PasswordRestartMessage })
            : form.SendAsync("App.gespeichert", new { id, ok = false, fehler = error });
        var text = Text(message, "text");
        if (!currentPlainTextAvailable)
        {
            FailNotesCompletion();
            await RejectSaveAsync(T("The save request is invalid."));
            return;
        }
        if (id < 1 || string.IsNullOrWhiteSpace(text))
        {
            FailNotesCompletion();
            await RejectSaveAsync(T("The save request is invalid."));
            return;
        }
        if (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null)
        {
            FailNotesCompletion();
            await RejectSaveAsync(T("Save rejected: The data is encrypted and has not been unlocked yet."));
            return;
        }
        try
        {
            await RetryRestoreRepairAsync();
            if (restoreInProgress) throw new InvalidOperationException(T("Synchronization failed."));
            await MutationGate.Global.WaitAsync(); locked = true;
            // A password write may have invalidated this session while we waited.
            if (!ProfileWritable()) throw new InvalidOperationException(T("The save request is invalid."));
            string? notesContactToken = null;
            var notesUiToken = Text(message, "notesOriginalLauf");
            if (notesUiToken.Length != 0)
            {
                if (notesCompletion is not null || notesBootstrap is not null || historical is not null || Text(message, "kontaktOriginalLauf").Length != 0)
                    throw new InvalidOperationException("notes_ui_mixed_native_save_not_ready");
                var claimed = (NativeNotesUi ?? throw new InvalidOperationException("notes_ui_native_session_required")).Claim(notesUiToken, text);
                notesCompletion = claimed.Completion; notesBootstrap = claimed.Bootstrap; notesContactToken = claimed.ContactToken;
            }
            using var document = JsonDocument.Parse(text);
            if (document.RootElement.ValueKind != JsonValueKind.Object)
                throw new JsonException(T("The data is not a JSON object."));
            JsonObject? contactPlan = null;
            if (Boolean(message, "kontaktePruefen")) contactPlan = ContactCleanupPlan.Create(document.RootElement,
                RegionalSettings.Read(paths.RegionalSettings)["homeCountry"]?.GetValue<string>() ?? "DE");
            // The persisted restore epoch fences requests queued before or sent after restore.
            var previousData = JsonNode.Parse(currentPlainText) as JsonObject;
            var proposedData = JsonNode.Parse(text)!.AsObject();
            var originalContactToken = notesContactToken ?? Text(message, "kontaktOriginalLauf");
            var originalContactWrite = originalContactToken.Length == 0 ? null : OriginalContactCommit.Prepare(originalContactToken, proposedData);
            var coveredBySync = previousData is not null && syncSnapshotHandoff.CoversSave(previousData, proposedData);
            var previousText = currentPlainText;
            var treeProof = message.TryGetProperty("baumSyncLauf", out var proof) && proof.ValueKind == JsonValueKind.Object
                ? JsonNode.Parse(proof.GetRawText())!.AsObject() : null;
            var coveredByTree = previousData is not null && baumSyncSnapshot.Covers(previousText, treeProof);
            var changed = previousData is not null && RecoveryJournal.HasRecoverableChanges(previousData, proposedData);
            var epoch = previousData?["syncEpoch"]?.GetValue<string>() ?? "";
            if (epoch.Length != 0 && Text(document.RootElement, "syncEpoch") != epoch)
                throw new JsonException(T("The save request is invalid."));
            var connectionSave = message.TryGetProperty("personalConnectionLauf", out var connectionClaim);
            if (connectionSave && (connectionClaim.ValueKind != JsonValueKind.Object ||
                !connectionClaim.EnumerateObject().Select(value => value.Name).Order(StringComparer.Ordinal)
                    .SequenceEqual(new[] { "before", "messageId", "peer", "token" }) ||
                historical is not null || notesBootstrap is not null || notesCompletion is not null ||
                originalContactWrite is not null || contactPlan is not null || treeProof is not null || coveredBySync || coveredByTree))
                throw new InvalidOperationException("connection_batch_mixed_native_save_not_ready");
            if (historical is not null && (contactPlan is not null || treeProof is not null || coveredBySync || coveredByTree))
                throw new InvalidOperationException("actor_historical_mixed_save_not_ready");
            if (originalContactWrite is not null && (historical is not null || contactPlan is not null || treeProof is not null || coveredBySync || coveredByTree))
                throw new InvalidOperationException("contact_source_mixed_save_not_ready");
            if (notesBootstrap is not null && (historical is not null || originalContactWrite is not null || contactPlan is not null || treeProof is not null || coveredBySync || coveredByTree))
                throw new InvalidOperationException("notes_bootstrap_mixed_save_not_ready");
            if (notesCompletion is not null && (historical is not null || contactPlan is not null || treeProof is not null || coveredBySync || coveredByTree))
                throw new InvalidOperationException("notes_controller_mixed_save_not_ready");
            notesCompletion?.Begin(text, originalContactToken, notesBootstrap);
            var historicalWriteStarted = false;
            ContactSourceApprovalStore? contactConsent = null;
            ContactSourceApprovalStore.SaveIntent? contactConsentWrite = null;
            var contactConsentError = false;
            var notesConsent = NativeNotesChoices;
            NotesOriginalChoiceStore.SaveIntent? notesConsentWrite = null;
            var notesConsentError = false;
            try { contactConsent = OriginalContactApprovals; }
            catch (Exception) { contactConsentError = true; } // Consent storage cannot prevent an ordinary save.
            void NativeWrite(string payload)
            {
                if (contactConsent is not null)
                    try { contactConsentWrite = contactConsent.PrepareCurrentSave(payload); }
                    catch (Exception) { contactConsentError = true; } // Unknown/pending state holds automatic delivery, not user edits.
                if (notesConsent is not null)
                    try { notesConsentWrite = notesConsent.PrepareCurrentSave(payload); }
                    catch (Exception) { notesConsentError = true; } // No unknown-book adoption and no blocked ordinary user save.
                actorBookOwner.InvalidateSaved();
                historicalWriteStarted = historical is not null;
                if (!coveredBySync && !coveredByTree && changed)
                    CreateSnapshot(SnapshotReason.PreChange);
                if (encryption.Session is not null)
                {
                    var envelope = encryption.EncryptData(payload);
                    store.WriteRecoverableJson(paths.Data, envelope);
                    currentEnvelope = envelope;
                }
                else store.WriteRecoverableJson(paths.Data, payload);
                currentPlainText = payload;
                currentPlainTextAvailable = true;
                actorBookOwner.RecordSaved(Path.GetFullPath(paths.Data), !restoreInProgress && !disposed, BaumSyncSnapshot.Hash(payload));
                // Complete the private known-book chain before a source result's
                // post-writer guard. This is not a wire ACK or a saved-witness issuer.
                if (notesConsent is not null && notesConsentWrite is not null && !notesConsentError)
                    try { notesConsent.ConfirmSave(notesConsentWrite, NativeActorBook() ??
                        throw new InvalidOperationException("notes_choice_real_saved_book_required")); }
                    catch (Exception) { notesConsentError = true; }
            }
            if (connectionSave)
            {
                var writeStarted = false;
                try
                {
                    await telefon.WriteScopedConnectionBatchAsync(Text(connectionClaim, "peer"), Text(connectionClaim, "messageId"),
                        Text(connectionClaim, "token"), Text(connectionClaim, "before"), previousData, proposedData, text, payload =>
                        {
                            if (store.Read(paths.Data) != (currentEnvelope.Length != 0 ? currentEnvelope : previousText))
                                throw new InvalidOperationException("connection_batch_primary_book_changed");
                            writeStarted = true;
                            NativeWrite(payload);
                            if (store.Read(paths.Data) != (currentEnvelope.Length != 0 ? currentEnvelope : payload))
                                throw new IOException("connection_batch_saved_bytes_unconfirmed");
                        }, backgroundLifetime.Token);
                }
                catch
                {
                    if (writeStarted) currentPlainTextAvailable = false;
                    throw;
                }
            }
            else if (originalContactWrite is not null) originalContactWrite.Write(text, NativeWrite);
            else if (notesBootstrap is not null) notesBootstrap.Write(text, NativeWrite);
            else if (historical is null) NativeWrite(text);
            else
            {
                try { await historical.WriteAsync(text, NativeWrite, backgroundLifetime.Token); }
                catch
                {
                    // Rename may have succeeded before backup/fsync failed.
                    // Do not let a subsequent ordinary autosave overwrite that
                    // unknown actual file with the stale in-memory before book.
                    if (historicalWriteStarted) currentPlainTextAvailable = false;
                    throw;
                }
            }
            var notesCompletionError = false;
            if (notesCompletion is not null)
                try { notesCompletion.Complete(); }
                catch (Exception) { notesCompletionError = true; FailNotesCompletion(); } // Actual user save succeeded; missing journal authority holds Notes only.
            baumSyncSnapshot.Saved(previousText, text, treeProof, changed, coveredByTree);
            if (coveredBySync) syncSnapshotHandoff.Saved();
            if (contactPlan is not null) contactCleanupSnapshot.Planned(contactPlan);
            else contactCleanupSnapshot.Saved(text);
            RefreshReminderData(currentPlainText, encryption.Session is not null);
            UpdateReminderRuntime(currentPlainText);
            var contactConsentRecognized = false;
            if (contactConsent is not null && !contactConsentError)
                try
                {
                    if (contactConsentWrite is not null)
                        contactConsent.ConfirmSave(contactConsentWrite, NativeActorBook() ??
                            throw new InvalidOperationException("contact_source_native_saved_book_required"));
                    contactConsentRecognized = contactConsent.RecognizesSaved(); // Correlation marker only, NOT usable permission.
                }
                catch (Exception) { contactConsentError = true; }
            var notesConsentRecognized = false;
            if (notesConsent is not null && !notesConsentError)
                try { notesConsentRecognized = notesConsent.RecognizesSaved(); }
                catch (Exception) { notesConsentError = true; }
            // Fix the native lifecycle BEFORE the frontend may begin a new
            // decision in response to this ACK. Restoration/notification remains
            // deferred until after the ACK and mutation-gate release below.
            contactAckCompletion = PrepareOriginalContactSaveAcknowledgement(id, BaumSyncSnapshot.Hash(text),
                contactConsentRecognized && !contactConsentError);
            await form.SendAsync("App.gespeichert", new { id, ok = true, fehler = "", kontaktPruefung = contactPlan,
                committed = true, repairPending = false,
                kontaktQuellenDauerhaft = contactConsentRecognized && !contactConsentError,
                kontaktQuellenFehler = contactConsentError,
                notesOriginalDauerhaft = notesConsentRecognized && !notesConsentError,
                notesOriginalFehler = notesConsentError || notesCompletionError,
                standSha256 = BaumSyncSnapshot.Hash(text),
                kontaktOriginalGespeichert = originalContactWrite?.Completed == true ? originalContactWrite.Token : "" });
            await RunCloudBackupAfterSaveAsync(document.RootElement.GetRawText(), force: false);
            contactAckCommitted = true;
        }
        catch (Exception error)
        {
            FailNotesCompletion();
            await ReportErrorAsync("speichern", error.ToString());
            await RejectSaveAsync(T("Warning: The data could not be saved."));
        }
        finally
        {
            if (locked) MutationGate.Global.Release();
            if (notesCompletion is not null)
                try { NativeNotesWake?.Invoke(); } catch (Exception) { } // Deferred wake cannot turn a genuine user save into failure.
        }
        if (contactAckCommitted && contactAckCompletion is not null) await contactAckCompletion();
    }

    // Private native issuer, never an ExecuteMcp/request action. The frontend
    // caller must retain its pristine mutation boundary until actual SaveAsync
    // result, then adopt the saved candidate even if terminal Confirm is delayed.
    internal async Task<(JsonObject Claim, NativeHistoricalWriterInvocation Invocation)> PreparePersonalActorHistoricalSaveAsync(
        TelefonCoordinator source, PersonalActorHandle handle, string reviewRevision, IReadOnlyList<JsonObject> choices, string candidateText)
    {
        await RetryRestoreRepairAsync();
        await MutationGate.Global.WaitAsync(backgroundLifetime.Token);
        try
        {
            if (disposed || restoreInProgress || !currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null))
                throw new InvalidOperationException("actor_historical_native_writer_unavailable");
            var before = NativeActorSavedBook() ?? throw new InvalidOperationException("actor_native_saved_book_unavailable");
            var plan = await source.PreparePersonalActorHistoricalRestoreSaveAsync(handle, reviewRevision, choices, candidateText, backgroundLifetime.Token);
            if (plan["book_source"]?.GetValue<string>() != before.BookSource || plan["before_sequence"]?.GetValue<long>() != before.Sequence || NativeActorSavedBook() != before)
            {
                await source.WithPersonalActorStoreAsync(registry => registry.Cancel(handle));
                throw new InvalidOperationException("actor_historical_native_writer_source_changed");
            }
            return (plan, new NativeHistoricalWriterInvocation(source, handle, plan["claim_token"]!.GetValue<string>()));
        }
        finally { MutationGate.Global.Release(); }
    }

    private async Task UnlockAsync(string password)
    {
        if (passwordRestartRequired) { await SendPasswordRestartForUnlockAsync(); return; }
        var now = Stopwatch.GetTimestamp();
        if (now < unlockBlockedUntil)
        {
            var remaining = (int)Math.Ceiling((unlockBlockedUntil - now) / (double)Stopwatch.Frequency);
            await form.SendAsync("App.entsperrtFehler", new { fehler = T("Too many failed attempts. Wait a moment."), wartet = remaining });
            return;
        }
        try
        {
            if (!await RecoverCalendarRepairBeforeOpenAsync())
                throw new IOException(T("The file could not be read."));
            currentPlainTextAvailable = false;
            currentPlainText = encryption.Unlock(currentEnvelope, password);
            failedUnlocks = 0; unlockBlockedUntil = 0;
            // Alte Hüllen werden beim nächsten Speichern in die DEK-Hülle migriert.
            if (encryption.Session is null)
            {
                currentEnvelope = encryption.Enable(currentPlainText, password);
                store.WriteRecoverableJson(paths.Data, currentEnvelope);
            }
            (currentPlainText, currentEnvelope) = await OfferCalendarRepairAsync(currentPlainText, currentEnvelope);
            await RefreshCalendarProjectionAfterOpenAsync();
            UpdateReminderRuntime(currentPlainText);
            currentPlainTextAvailable = true;
            await InitializeWithPlainTextAsync(currentPlainText);
            cloudWorker.UpdateSnapshot(currentPlainText);
            _ = QueueBackground(ResumeOptionalServicesAsync);
        }
        catch (CryptographicException error)
        {
            failedUnlocks++;
            var wait = 0;
            if (failedUnlocks >= 3)
            {
                failedUnlocks = 0; wait = 5 * 60;
                unlockBlockedUntil = Stopwatch.GetTimestamp() + wait * Stopwatch.Frequency;
            }
            await form.SendAsync("App.entsperrtFehler", new { fehler = error.Message, wartet = wait });
        }
        catch (Exception error)
        {
            if (passwordRestartRequired) { await SendPasswordRestartForUnlockAsync(); return; }
            await form.SendAsync("App.entsperrtFehler", new { fehler = error.Message, wartet = 0 });
        }
    }

    // A fresh dispatcher must open the on-disk profile after an uncertain
    // transition. Neither a WebView reload nor an old unlock can lift this fence.
    private volatile bool passwordRestartRequired;
    private bool ProfileWritable() => currentPlainTextAvailable && !restoreInProgress && !disposed &&
        (string.IsNullOrEmpty(currentEnvelope) || encryption.Session is not null);
    private static string PasswordRestartMessage =>
        T("The password change may have taken effect. Restart Magnolie Organizer before saving again.");

    private Task SendPasswordRestartForInitAsync() =>
        form.SendAsync("App.init", new { gesperrt = true, neu = false, reloadRequired = true, ladeFehler = PasswordRestartMessage,
            regional = new { language = NativeLocalization.Language } });

    private Task SendPasswordRestartForUnlockAsync() =>
        form.SendAsync("App.entsperrtFehler", new { reloadRequired = true, fehler = PasswordRestartMessage, wartet = 0 });

    private Task SendPasswordRestartForRestoreAsync(string callback, string requestId) =>
        form.SendAsync(callback, new { ok = false, requestId, committed = false, daten = (object?)null,
            repairPending = restoreInProgress, code = "native_operation_failed", reloadRequired = true, fehler = PasswordRestartMessage });

    private (int Changed, int Failed) WritePasswordProfile(JsonElement message, string stored,
        EncryptionService candidate, bool removeProtection)
    {
        // MutationGate is held. Never use recoverable reads here: the mirror
        // can still contain the previous protection and repair over the primary.
        var before = store.ReadRawRevision(paths.Data);
        try
        {
            store.WriteRecoverableJson(paths.Data, stored);
            return RewriteProtectedCopies(message, candidate, removeProtection);
        }
        catch
        {
            var unchanged = false;
            try { unchanged = store.ReadRawRevision(paths.Data) == before; }
            catch (Exception) { } // An unreadable primary cannot confirm the old session.
            if (!unchanged)
            {
                passwordRestartRequired = true;
                currentPlainTextAvailable = false;
                encryption.Clear();
                currentEnvelope = "";
                currentPlainText = "{}";
            }
            throw;
        }
    }

    private PasswordSource ReadPasswordSource()
    {
        if (!currentPlainTextAvailable) throw new InvalidOperationException();
        return PasswordSource.Read(store, paths.Data, encryption);
    }

    private PasswordSource? CheckMcpPasswordSource(JsonElement message)
    {
        if (Text(message, "requestId").Length == 0) return null;
        var source = ReadPasswordSource();
        source.Require(Text(message, "expectedRevision"), Text(message, "expectedBookRevision"));
        return source;
    }

    private async Task ReadPasswordStatusAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        await MutationGate.Global.WaitAsync();
        try
        {
            var source = ReadPasswordSource();
            await form.SendAsync("App.passwordStand", new { ok = true, requestId, state = new {
                encrypted = source.Encrypted, state_revision = source.StateRevision, book_revision = source.BookRevision } });
        }
        catch (Exception)
        {
            if (passwordRestartRequired)
                await form.SendAsync("App.passwordStand", new { ok = false, requestId, code = "native_operation_failed",
                    reloadRequired = true, fehler = PasswordRestartMessage });
            else await form.SendAsync("App.passwordStand", new { ok = false, requestId, code = "native_operation_failed" });
        }
        finally { MutationGate.Global.Release(); }
    }

    private async Task SetPasswordAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        var oldPassword = Text(message, "alt");
        var newPassword = Text(message, "neu");
        EncryptionService? candidate = null;
        await MutationGate.Global.WaitAsync();
        try
        {
            if (CalendarRepairPending) throw new IOException(T("The file could not be read."));
            if (!ProfileWritable()) throw new InvalidOperationException(T("The save request is invalid."));
            var source = CheckMcpPasswordSource(message);
            candidate = string.IsNullOrEmpty(currentEnvelope) ? new EncryptionService() : encryption.CloneUnlocked();
            if (newPassword.Length < 4)
                throw new InvalidOperationException(T("The password must contain at least four characters."));
            var envelope = source?.Raw ?? currentEnvelope;
            var nextEnvelope = string.IsNullOrEmpty(currentEnvelope)
                ? candidate.Enable(currentPlainText, newPassword)
                : string.IsNullOrEmpty(oldPassword) ? candidate.ChangePasswordWithSession(envelope, newPassword)
                    : candidate.ChangePassword(envelope, oldPassword, newPassword);
            CheckMcpPasswordSource(message);
            var copies = WritePasswordProfile(message, nextEnvelope, candidate, removeProtection: false);
            encryption.Clear(); encryption = candidate; currentEnvelope = nextEnvelope;
            try { RefreshReminderData(currentPlainText, encrypted: true); }
            catch { copies.Failed++; }
            await form.SendAsync("App.kennwortStand", new
            {
                ok = true, an = true, requestId, sicherungen = copies.Changed, sicherungenFehler = copies.Failed,
                fehler = copies.Failed == 0 ? "" : T("Some existing backups could not be encrypted.")
            });
        }
        catch (Exception error)
        {
            if (!ReferenceEquals(encryption, candidate)) candidate?.Clear();
            await form.SendAsync("App.kennwortStand", new { ok = false, an = true, requestId,
                code = error.Message == "mcp_conflict" ? "conflict" : "native_operation_failed",
                reloadRequired = passwordRestartRequired, fehler = passwordRestartRequired ? PasswordRestartMessage : error.Message });
        }
        finally { MutationGate.Global.Release(); }
    }

    private async Task RemovePasswordAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        EncryptionService? candidate = null;
        await MutationGate.Global.WaitAsync();
        try
        {
            if (CalendarRepairPending) throw new IOException(T("The file could not be read."));
            if (!ProfileWritable()) throw new InvalidOperationException(T("The save request is invalid."));
            var source = CheckMcpPasswordSource(message);
            candidate = string.IsNullOrEmpty(currentEnvelope) ? new EncryptionService() : encryption.CloneUnlocked();
            var oldPassword = Text(message, "alt");
            var plainText = source?.Plain ?? (string.IsNullOrEmpty(currentEnvelope) ? currentPlainText : string.IsNullOrEmpty(oldPassword)
                ? candidate.DecryptDataWithSession(currentEnvelope) : candidate.Unlock(currentEnvelope, oldPassword));
            CheckMcpPasswordSource(message);
            var copies = WritePasswordProfile(message, plainText, candidate, removeProtection: true);
            candidate.Clear();
            encryption.Clear(); encryption = candidate; currentPlainText = plainText; currentEnvelope = "";
            try { RefreshReminderData(currentPlainText, encrypted: false); }
            catch { copies.Failed++; }
            await form.SendAsync("App.kennwortStand", new
            {
                ok = true, an = false, requestId, sicherungen = copies.Changed, sicherungenFehler = copies.Failed,
                fehler = copies.Failed == 0 ? "" : T("Some existing backups could not be decrypted.")
            });
        }
        catch (Exception error)
        {
            if (!ReferenceEquals(encryption, candidate)) candidate?.Clear();
            await form.SendAsync("App.kennwortStand", new { ok = false, an = true, requestId,
                code = error.Message == "mcp_conflict" ? "conflict" : "native_operation_failed",
                reloadRequired = passwordRestartRequired, fehler = passwordRestartRequired ? PasswordRestartMessage : error.Message });
        }
        finally { MutationGate.Global.Release(); }
    }

    private async Task BackupAsync(JsonElement message)
    {
        var locked = false;
        var requested = Text(message, "pfad");
        var directory = string.IsNullOrWhiteSpace(requested) ? paths.Backups : requested;
        try
        {
            await MutationGate.Global.WaitAsync(); locked = true;
            if (passwordRestartRequired) throw new InvalidOperationException(T("The backup could not be created."));
            string target;
            if (!string.IsNullOrWhiteSpace(requested))
            {
                var password = Text(message, "kennwort");
                if (password.Length < 4) throw new InvalidOperationException(T("Backups outside the data location require a password with at least four characters."));
                var data = JsonNode.Parse(currentPlainText) as JsonObject ?? throw new InvalidDataException(T("The data is invalid."));
                var archive = GesamtarchivService.Create(data, "windows", AppVersion, password);
                Directory.CreateDirectory(directory);
                target = Path.Combine(directory,
                    $"magnolie-sicherung-{DateTime.Now:yyyyMMdd-HHmmss-fff}-{Guid.NewGuid():N}.magnolie");
                store.Write(target, archive, AtomicStore.MaxArchiveBytes);
                _ = GesamtarchivService.Read(store.Read(target, AtomicStore.MaxArchiveBytes)
                    ?? throw new IOException(T("The backup is empty.")), password);
            }
            else target = store.Backup(paths.Data, directory);
            await form.SendAsync("App.sicherungFertig", new { ok = true, requestId = Text(message, "requestId"), pfad = target, fehler = "" });
        }
        catch (Exception error)
        {
            if (Text(message, "requestId").Length == 0) await ReportErrorAsync("sicherung", error.ToString());
            await form.SendAsync("App.sicherungFertig", new { ok = false, requestId = Text(message, "requestId"), pfad = "",
                reloadRequired = passwordRestartRequired, fehler = passwordRestartRequired ? PasswordRestartMessage : T("The backup could not be created.") });
        }
        finally { if (locked) MutationGate.Global.Release(); }
    }

    private async Task SendCloudBackupStatusAsync(string status = "", string? requestId = null, string? sourceToken = null) =>
        await form.SendAsync("App.cloudSicherungStand", new
        {
            requestId, sourceToken, kennwortVorhanden = cloudBackups.PasswordAvailable, status
        });

    private async Task StoreCloudBackupPasswordAsync(string password, string? requestId = null)
    {
        try { cloudBackups.StorePassword(password); await SendCloudBackupStatusAsync("ready", requestId); }
        catch { await SendCloudBackupStatusAsync("secret_unavailable", requestId); }
    }

    private async Task RunCloudBackupTestAsync(string? requestId = null, string? sourceToken = null)
    {
        if (!currentPlainTextAvailable) { await SendCloudBackupStatusAsync("locked", requestId, sourceToken); return; }
        cloudWorker.UpdateSnapshot(currentPlainText);
        await cloudWorker.RunNowAsync(requestId, sourceToken).ConfigureAwait(false);
    }

    private async Task RunCloudBackupAfterSaveAsync(string plainText, bool force)
    {
        cloudWorker.UpdateSnapshot(plainText);
        if (force) await cloudWorker.RunNowAsync().ConfigureAwait(false);
    }

    private (int Changed, int Failed) RewriteProtectedCopies(JsonElement message, EncryptionService session,
        bool removeProtection)
    {
        var changed = 0; var failed = 0;
        var requested = message.TryGetProperty("sicherungsordner", out var folder) && folder.ValueKind == JsonValueKind.String
            ? folder.GetString() ?? "" : "";
        var directory = string.IsNullOrWhiteSpace(requested) ? paths.Backups : requested;
        try
        {
            if (Directory.Exists(directory))
            {
                var files = Directory.EnumerateFiles(directory, "magnolie-sicherung-*.json", SearchOption.TopDirectoryOnly)
                    .Take(1001).ToArray();
                if (files.Length > 1000) { failed += files.Length - 1000; files = files[..1000]; }
                foreach (var file in files)
                {
                    try
                    {
                        var text = store.Read(file, AtomicStore.MaxDataBytes) ?? throw new IOException(T("The backup is empty."));
                        var encrypted = EncryptionService.IsEncrypted(text);
                        var rewritten = removeProtection
                            ? encrypted ? session.DecryptDataWithSession(text) : text
                            : encrypted ? session.RewrapWithSession(text) : session.EncryptData(text);
                        if (rewritten != text) { store.Write(file, rewritten, AtomicStore.MaxDataBytes); changed++; }
                    }
                    catch (Exception error) when (error is IOException or UnauthorizedAccessException or InvalidDataException or
                                                   JsonException or CryptographicException)
                    { failed++; }
                }
            }
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException) { failed++; }
        try
        {
            var snapshots = recovery.RewritePayloads((text, encrypted) => removeProtection
                ? encrypted ? session.DecryptDataWithSession(text) : text
                : encrypted ? session.RewrapWithSession(text) : session.EncryptData(text));
            changed += snapshots.Changed; failed += snapshots.Failed;
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or InvalidDataException)
        { failed++; }
        return (changed, failed);
    }

    private async Task SelectBackupAsync()
    {
        using var dialog = new OpenFileDialog
        {
            Title = T("Restore backup"),
            Filter = T("Magnolie backup (*.json)") + "|*.json|" +
                T("Magnolie complete archive (.magnolie) …") + "|*.magnolie|" +
                T("All files") + " (*.*)|*.*",
            CheckFileExists = true,
            Multiselect = false
        };
        if (dialog.ShowDialog(form) != DialogResult.OK)
        {
            await form.SendAsync("App.sicherungAusgewaehlt", new { ok = false, abgebrochen = true });
            return;
        }
        try
        {
            if (GesamtarchivService.IsArchivePath(dialog.FileName))
            {
                await PreviewGesamtarchivAsync(dialog.FileName, "");
                return;
            }
            var text = store.Read(dialog.FileName) ?? throw new IOException(T("The backup is empty."));
            var encrypted = EncryptionService.IsEncrypted(text);
            if (!encrypted) RequireJsonObject(text);
            await form.SendAsync("App.sicherungAusgewaehlt", new
            {
                ok = true, pfad = dialog.FileName, verschluesselt = encrypted,
                brauchtKennwort = encrypted, fehler = ""
            });
        }
        catch (Exception error)
        {
            await form.SendAsync("App.sicherungAusgewaehlt", new
            {
                ok = false, abgebrochen = false, fehler = error.Message
            });
        }
    }

    private async Task PreviewBackupAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        try
        {
            var source = Text(message, "pfad");
            if (GesamtarchivService.IsArchivePath(source)) throw new InvalidDataException("use_archive_preview");
            var text = store.Read(source) ?? throw new IOException("Empty backup.");
            var encrypted = EncryptionService.IsEncrypted(text);
            var decoder = new EncryptionService();
            var plain = encrypted ? decoder.Unlock(text, Text(message, "kennwort")) : text;
            decoder.Clear();
            var data = JsonNode.Parse(plain) as JsonObject ?? throw new InvalidDataException("Invalid backup.");
            BackupDataValidation.Validate(data);
            var counts = new[] { "notizen", "aufgaben", "termine", "kontakte", "jahrestage" }
                .ToDictionary(key => key, key => (data[key] as JsonArray)?.Count ?? 0);
            await form.SendAsync("App.sicherungAusgewaehlt", new { ok = true, requestId, pfad = Path.GetFullPath(source),
                revision = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(text))).ToLowerInvariant(),
                verschluesselt = encrypted, anzahlen = counts });
        }
        catch (Exception) { await form.SendAsync("App.sicherungAusgewaehlt", new { ok = false, requestId }); }
    }

    // GUI restore IDs occupy a separate namespace; MCP still uses plain UUIDs.
    private static bool IsGuiRestore(string? id) =>
        string.IsNullOrEmpty(id) || id.StartsWith("gui-restore:", StringComparison.Ordinal);

    private async Task RestoreBackupAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        if (passwordRestartRequired) { await SendPasswordRestartForRestoreAsync("App.sicherungWiederhergestellt", requestId); return; }
        var locked = false;
        var committed = false;
        SnapshotInfo? restorePoint = null;
        try
        {
            var source = Text(message, "pfad");
            if (GesamtarchivService.IsArchivePath(source))
            {
                if (!IsGuiRestore(requestId)) throw new InvalidDataException("use_archive_import");
                await PreviewGesamtarchivAsync(source, Text(message, "kennwort"),
                    requestId.Length == 0 ? null : "preview:" + requestId);
                return;
            }
            var storedText = store.Read(source) ?? throw new IOException(T("The backup is empty."));
            var expectedRevision = Text(message, "expectedRevision");
            if (expectedRevision.Length != 0 && expectedRevision != Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(storedText))).ToLowerInvariant())
                throw new InvalidDataException("backup_conflict");
            var encrypted = EncryptionService.IsEncrypted(storedText);
            var plainText = storedText;
            var restoredEncryption = new EncryptionService();
            if (encrypted)
            {
                var password = Text(message, "kennwort");
                plainText = restoredEncryption.Unlock(storedText, password);
                if (restoredEncryption.Session is null)
                    storedText = restoredEncryption.Enable(plainText, password);
            }
            RequireJsonObject(plainText);
            var restoredData = JsonNode.Parse(plainText)!.AsObject();
            BackupDataValidation.Validate(restoredData);
            await FencePhoneRestoreAsync();
            await MutationGate.Global.WaitAsync(); locked = true;
            restorePoint = CreateRestorePoint();
            telefon.SetRestoreSnapshot(restoreToken!, restorePoint.Id);
            PrepareRestoredData(restoredData);
            plainText = restoredData.ToJsonString(new JsonSerializerOptions { WriteIndented = true });
            storedText = encrypted ? restoredEncryption.EncryptData(plainText) : plainText;
            if (File.Exists(paths.Data)) store.Backup(paths.Data, paths.Backups);
            await baum.QuarantineOutboxAsync();
            var commitWarning = CommitRestoredProfile(storedText, plainText);
            committed = true;
            encryption.Clear();
            encryption = restoredEncryption;
            currentPlainText = plainText;
            currentPlainTextAvailable = true;
            currentEnvelope = encrypted ? storedText : "";
            var warning = commitWarning + await CompleteRestoreRuntimeAsync(currentPlainText, encrypted, resumeTree: true);
            await SendRestoreResultAsync("App.sicherungWiederhergestellt", warning, requestId, restorePoint.Id);
        }
        catch (Exception error)
        {
            if (committed) { await SendRestoreResultAsync("App.sicherungWiederhergestellt", T("Synchronization failed."), requestId, restorePoint?.Id); return; }
            var warning = await ReleaseRestoreFence();
            if (passwordRestartRequired) { await SendPasswordRestartForRestoreAsync("App.sicherungWiederhergestellt", requestId); return; }
            if (IsGuiRestore(requestId)) await ReportErrorAsync("restore_backup", error.Message);
            await form.SendAsync("App.sicherungWiederhergestellt", new
            {
                ok = false, requestId, committed = false, code = error.Message == "backup_conflict" ? "conflict" : "native_operation_failed",
                daten = (object?)null, kennwort = false, repairPending = restoreInProgress, fehler = T("The backup could not be restored.") + " " + warning
            });
        }
        finally
        {
            try { if (restorePoint is not null && !restoreInProgress) recovery.ReleaseRestoreLease(restorePoint.Id); }
            finally { if (locked) MutationGate.Global.Release(); }
        }
    }

    private static void RequireJsonObject(string text)
    {
        using var document = JsonDocument.Parse(text);
        if (document.RootElement.ValueKind != JsonValueKind.Object)
            throw new JsonException(T("The data is not a JSON object."));
    }

    private async Task SelectGesamtarchivAsync()
    {
        using var dialog = new OpenFileDialog
        {
            Title = T("Import Magnolie complete archive"),
            Filter = T("Magnolie complete archive (.magnolie) …") + "|*.magnolie",
            CheckFileExists = true, Multiselect = false
        };
        if (dialog.ShowDialog(form) != DialogResult.OK)
        {
            await form.SendAsync("App.gesamtarchivAusgewaehlt", new { ok = false, abgebrochen = true });
            return;
        }
        var text = "";
        try
        {
            text = store.Read(dialog.FileName, AtomicStore.MaxArchiveBytes)
                ?? throw new IOException(T("The complete archive is empty."));
            if (EncryptionService.IsEncrypted(text))
            {
                await form.SendAsync("App.gesamtarchivAusgewaehlt", new
                {
                    ok = true, pfad = dialog.FileName, verschluesselt = true,
                    brauchtKennwort = true, geprueft = false
                });
                return;
            }
            await SendGesamtarchivPreviewAsync(dialog.FileName, GesamtarchivService.Read(text));
        }
        catch (Exception error)
        {
            await ReportErrorAsync("gesamtarchiv_auswaehlen", error.ToString());
            await form.SendAsync("App.gesamtarchivAusgewaehlt", new
                { ok = false, abgebrochen = false, pfad = dialog.FileName, fehler = T("The complete archive could not be verified.") });
        }
    }

    private async Task PreviewGesamtarchivAsync(string path, string password, string? requestId = null)
    {
        try
        {
            var text = store.Read(path, AtomicStore.MaxArchiveBytes)
                ?? throw new IOException(T("The complete archive is empty."));
            await SendGesamtarchivPreviewAsync(path, GesamtarchivService.Read(text, password), requestId,
                Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(text))).ToLowerInvariant());
        }
        catch (Exception error)
        {
            if (string.IsNullOrEmpty(requestId) || requestId.StartsWith("preview:gui-restore:", StringComparison.Ordinal)) await ReportErrorAsync("gesamtarchiv_pruefen", error.ToString());
            await form.SendAsync("App.gesamtarchivAusgewaehlt", new
                { ok = false, requestId, abgebrochen = false, pfad = path, verschluesselt = true,
                  brauchtKennwort = true, fehler = T("The complete archive could not be verified.") });
        }
    }

    private Task SendGesamtarchivPreviewAsync(string path, GesamtarchivInfo info, string? requestId = null, string? revision = null) =>
        form.SendAsync("App.gesamtarchivAusgewaehlt", new
        {
            ok = true, requestId, revision, pfad = path, verschluesselt = info.Verschluesselt,
            brauchtKennwort = false, geprueft = true, erstellt = info.Erstellt,
            plattform = info.Plattform, appversion = info.Appversion,
            anzahlen = info.Anzahlen, fotos = info.Fotos, anhaenge = info.Anhaenge
        });

    private async Task ExportGesamtarchivAsync(string password, string? targetPath = null, string? requestId = null, bool overwrite = false)
    {
        var explicitTarget = !string.IsNullOrEmpty(targetPath);
        if (!explicitTarget)
        {
            if (!string.IsNullOrEmpty(requestId)) { await form.SendAsync("App.gesamtarchivExportiert", new { ok = false, requestId, abgebrochen = false }); return; }
            using var dialog = new SaveFileDialog
            {
                Title = T("Export Magnolie complete archive"), FileName = "magnolie-gesamtarchiv.magnolie",
                Filter = T("Magnolie complete archive (.magnolie) …") + "|*.magnolie", AddExtension = true, OverwritePrompt = true
            };
            if (dialog.ShowDialog(form) != DialogResult.OK)
            {
                await form.SendAsync("App.gesamtarchivExportiert", new { ok = false, abgebrochen = true }); return;
            }
            targetPath = dialog.FileName;
        }
        try
        {
            targetPath = await WriteGesamtarchivAsync(targetPath!, explicitTarget, overwrite, password);
            await form.SendAsync("App.gesamtarchivExportiert", new
                { ok = true, requestId, abgebrochen = false, pfad = targetPath, verschluesselt = password.Length > 0 });
        }
        catch (Exception error)
        {
            if (string.IsNullOrEmpty(requestId)) await ReportErrorAsync("gesamtarchiv_exportieren", error.ToString());
            await form.SendAsync("App.gesamtarchivExportiert", new
                { ok = false, requestId, abgebrochen = false, reloadRequired = passwordRestartRequired,
                    fehler = passwordRestartRequired ? PasswordRestartMessage : T("Export failed.") });
        }
    }

    private async Task<string> WriteGesamtarchivAsync(string targetPath, bool explicitTarget, bool overwrite, string password)
    {
        // The password state can change while the file dialog is open.
        await MutationGate.Global.WaitAsync();
        try
        {
            if (passwordRestartRequired) throw new InvalidOperationException(T("Export failed."));
            targetPath = Path.GetFullPath(targetPath);
            if (explicitTarget && File.Exists(targetPath) && !overwrite) throw new IOException("export_target_exists");
            if (explicitTarget && string.Equals(targetPath, Path.GetFullPath(paths.Data), StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException("active_profile_target");
            if (new FileInfo(targetPath).LinkTarget is not null) throw new IOException("Linked export targets are not supported.");
            var data = JsonNode.Parse(currentPlainText) as JsonObject
                ?? throw new InvalidDataException(T("The current organizer data is incomplete."));
            var version = AppVersion;
            var archive = GesamtarchivService.Create(data, "windows", version, password);
            store.Write(targetPath, archive, AtomicStore.MaxArchiveBytes);
            _ = GesamtarchivService.Read(store.Read(targetPath, AtomicStore.MaxArchiveBytes) ?? throw new IOException("Empty exported archive."), password);
            return targetPath;
        }
        finally { MutationGate.Global.Release(); }
    }

    private async Task ImportGesamtarchivAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        if (passwordRestartRequired) { await SendPasswordRestartForRestoreAsync("App.gesamtarchivImportiert", requestId); return; }
        var locked = false;
        var committed = false;
        SnapshotInfo? restorePoint = null;
        try
        {
            if (Text(message, "modus") != "vollstaendig-ersetzen")
                throw new InvalidOperationException(T("Only 'Replace completely' is supported."));
            var source = Text(message, "pfad");
            var text = store.Read(source, AtomicStore.MaxArchiveBytes)
                ?? throw new IOException(T("The complete archive is empty."));
            var expectedRevision = Text(message, "expectedRevision");
            if (expectedRevision.Length != 0 && expectedRevision != Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(text))).ToLowerInvariant())
                throw new InvalidDataException("archive_conflict");
            var info = GesamtarchivService.Read(text, Text(message, "kennwort"));
            await FencePhoneRestoreAsync();
            await MutationGate.Global.WaitAsync(); locked = true;
            restorePoint = CreateRestorePoint();
            telefon.SetRestoreSnapshot(restoreToken!, restorePoint.Id);
            var local = JsonNode.Parse(currentPlainText) as JsonObject ?? new JsonObject();
            var imported = GesamtarchivService.PreserveDeviceSettings(info.Daten, local, info.Plattform != "windows");
            PrepareRestoredData(imported);
            var plain = imported.ToJsonString(new JsonSerializerOptions { WriteIndented = true });

            if (File.Exists(paths.Data)) store.Backup(paths.Data, paths.Backups);
            var stored = encryption.Session is not null ? encryption.EncryptData(plain) : plain;
            await baum.QuarantineOutboxAsync();
            var commitWarning = CommitRestoredProfile(stored, plain);
            committed = true;
            currentPlainText = plain;
            currentPlainTextAvailable = true;
            currentEnvelope = encryption.Session is not null ? stored : "";
            var warning = commitWarning + await CompleteRestoreRuntimeAsync(currentPlainText, encryption.Session is not null, resumeTree: false);
            await SendRestoreResultAsync("App.gesamtarchivImportiert", warning, requestId, restorePoint.Id);
        }
        catch (Exception error)
        {
            if (committed) { await SendRestoreResultAsync("App.gesamtarchivImportiert", T("Synchronization failed."), requestId, restorePoint?.Id); return; }
            var warning = await ReleaseRestoreFence();
            if (passwordRestartRequired) { await SendPasswordRestartForRestoreAsync("App.gesamtarchivImportiert", requestId); return; }
            if (IsGuiRestore(requestId)) await ReportErrorAsync("gesamtarchiv_importieren", error.ToString());
            await form.SendAsync("App.gesamtarchivImportiert", new
                { ok = false, requestId, committed = false, code = error.Message == "archive_conflict" ? "conflict" : "native_operation_failed",
                  daten = (object?)null, repairPending = restoreInProgress, fehler = T("The complete archive could not be verified.") + " " + warning });
        }
        finally
        {
            try { if (restorePoint is not null && !restoreInProgress) recovery.ReleaseRestoreLease(restorePoint.Id); }
            finally { if (locked) MutationGate.Global.Release(); }
        }
    }

    private string AppVersion => typeof(BridgeDispatcher).Assembly.GetName().Version?.ToString(3) ?? "0.0.0";

    private SnapshotInfo CreateSnapshot(SnapshotReason reason)
    {
        if (!currentPlainTextAvailable) throw new InvalidOperationException(T("The locked data cannot be backed up."));
        var data = JsonNode.Parse(currentPlainText) as JsonObject ?? throw new InvalidDataException(T("The data is invalid."));
        return recovery.Create(data, reason, AppVersion,
            encryption.Session is null ? null : archive => encryption.EncryptData(archive),
            unprotect: text => EncryptionService.IsEncrypted(text) ? encryption.DecryptDataWithSession(text) : text);
    }

    private SnapshotInfo CreateRestorePoint()
    {
        if (!currentPlainTextAvailable) throw new InvalidOperationException(T("The locked data cannot be backed up."));
        var data = JsonNode.Parse(currentPlainText) as JsonObject ?? throw new InvalidDataException(T("The data is invalid."));
        return recovery.CreateRestorePoint(data, AppVersion,
            encryption.Session is null ? null : archive => encryption.EncryptData(archive),
            unprotect: text => EncryptionService.IsEncrypted(text) ? encryption.DecryptDataWithSession(text) : text);
    }

    private async Task RunPeriodicSnapshotAsync()
    {
        await RetryRestoreRepairAsync();
        if (disposed || !currentPlainTextAvailable || !await MutationGate.Global.WaitAsync(0)) return;
        try
        {
            var now = DateTimeOffset.UtcNow;
            if (now - lastRecoveryMaintenance >= TimeSpan.FromMinutes(15)) { recovery.Prune(); lastRecoveryMaintenance = now; }
            var data = JsonNode.Parse(currentPlainText)!.AsObject();
            var mode = RecoveryJournal.CreationMode(data); var period = RecoveryJournal.CreationPeriod(data);
            var startup = !startupRecoveryChecked;
            if (mode != "startup") startupRecoveryChecked = true;
            if (mode == "change" || mode == "startup" && !startup) return;
            if (period is not null)
            {
                var last = recovery.NewestForSchedule()?.CreatedUtc;
                var checkedAt = recovery.Schedule().Last;
                if (checkedAt > last || last is null) last = checkedAt;
                if (last is not null && now - last.Value < period.Value) return;
            }
            CreateSnapshot(mode == "startup" ? SnapshotReason.Startup : SnapshotReason.Periodic);
            startupRecoveryChecked = true;
            recovery.RecordPeriodicResult(true);
        }
        catch (Exception error) { recovery.RecordPeriodicResult(false, error.Message); }
        finally { MutationGate.Global.Release(); }
        await SendRecoveryStatusAsync();
    }

    private async Task CreateManualSnapshotAsync(string? requestId = null)
    {
        await MutationGate.Global.WaitAsync();
        try { var snapshot = CreateSnapshot(SnapshotReason.Manual); await form.SendAsync("App.journalErgebnis", new { ok = true, requestId, snapshot = NativeSnapshot(snapshot), deleted = false, fehler = "" }); await SendRecoveryStatusAsync(); }
        catch (Exception error) { await form.SendAsync("App.journalErgebnis", new { ok = false, requestId, deleted = false, fehler = error.Message }); }
        finally { MutationGate.Global.Release(); }
    }

    private async Task ApplyRecoverySettingsAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        try
        {
            recovery.SetInterval(Text(message, "intervall"));
            recovery.SetRetention(Text(message, "modus"), Integer(message, "maximum"), Integer(message, "tage"));
            await SendRecoveryStatusAsync(requestId);
        }
        catch (Exception error) { await form.SendAsync("App.journalStand", new { ok = false, requestId, fehler = error.Message }); }
    }

    private async Task CreateMutationSnapshotAsync(JsonElement message)
    {
        var token = Text(message, "token");
        await MutationGate.Global.WaitAsync();
        try
        {
            var reason = Text(message, "reason") switch
            {
                "pre-change" => SnapshotReason.PreChange,
                "pre-contact" => SnapshotReason.PreContact,
                "pre-contact-delete" => SnapshotReason.PreContactDelete,
                "pre-contact-merge" => SnapshotReason.PreContactMerge,
                "pre-contact-import" => SnapshotReason.PreContactImport,
                "pre-sync" => SnapshotReason.PreSync,
                "pre-restore" => SnapshotReason.PreRestore,
                _ => throw new InvalidDataException(T("The recovery snapshot reason is invalid."))
            };
            CreateSnapshot(reason);
            if (reason == SnapshotReason.PreContactMerge) contactCleanupSnapshot.Snapshotted(JsonNode.Parse(currentPlainText)!.AsObject());
            await form.SendAsync("App.mutationsSnapshot", new { token, ok = true, fehler = "" });
        }
        catch (Exception error) { await form.SendAsync("App.mutationsSnapshot", new { token, ok = false, fehler = error.Message }); }
        finally { MutationGate.Global.Release(); }
    }

    private async Task PreviewSnapshotAsync(string id, string? requestId = null, bool verify = true)
    {
        try
        {
            SnapshotInfo item;
            string? revision = null;
            if (string.IsNullOrEmpty(requestId) && verify) item = recovery.Verify(id);
            else { var inspection = recovery.Inspect(id, verify); item = inspection.Snapshot; revision = inspection.Revision; }
            await form.SendAsync("App.journalVorschau", new { ok = true, requestId, verified = verify, revision, snapshot = NativeSnapshot(item), summary = item.Summary, fehler = "" });
        }
        catch (Exception error) { await form.SendAsync("App.journalVorschau", new { ok = false, requestId, fehler = error.Message }); }
    }

    private async Task SendRecoveryStatusAsync(string? requestId = null)
    {
        requestId = string.IsNullOrEmpty(requestId) ? null : requestId;
        try
        {
            var schedule = recovery.Schedule();
            await form.SendAsync("App.journalStand", new
            {
                ok = true, requestId, intervall = schedule.Interval, letzte = schedule.Last?.ToString("O"),
                naechste = schedule.Next?.ToString("O"), status = schedule.Status, fehler = schedule.Error,
                mode = schedule.Mode, maximum = schedule.Maximum, days = schedule.Days,
                snapshots = recovery.List().Select(NativeSnapshot).ToArray()
            });
        }
        catch (Exception error)
        {
            await form.SendAsync("App.journalStand", new { ok = false, requestId, snapshots = Array.Empty<object>(), fehler = error.Message, status = error.Message });
        }
    }

    private static object NativeSnapshot(SnapshotInfo item) => new
    {
        snapshotId = item.Id, createdAt = item.CreatedUtc.ToString("O"), reason = item.Reason,
        integrity = item.Integrity, summary = item.Summary, payload = new { size = item.Size },
        encrypted = item.Encrypted, pinned = item.Pinned
    };

    private static string SnapshotId(JsonElement message)
    {
        var id = Text(message, "snapshotId");
        return id.Length == 0 ? Text(message, "id") : id;
    }

    private async Task DeleteSnapshotsAsync(JsonElement message)
    {
        var bulk = message.TryGetProperty("snapshotIds", out var selected);
        try
        {
            var ids = bulk ? selected.EnumerateArray().Select(item => item.GetString() ?? "").ToArray()
                : new[] { SnapshotId(message) };
            var expected = message.TryGetProperty("expectedRevisions", out var expectedNode)
                ? expectedNode.EnumerateObject().ToDictionary(item => item.Name, item => item.Value.GetString() ?? "", StringComparer.Ordinal) : null;
            var count = recovery.DeleteMany(ids, expected);
            await form.SendAsync("App.journalErgebnis", new { ok = true, requestId = Text(message, "requestId"), deleted = true, bulk, anzahl = count, fehler = "" });
        }
        catch (Exception error)
        {
            await form.SendAsync("App.journalErgebnis", new { ok = false, requestId = Text(message, "requestId"), bulk,
                code = error.Message == "snapshot_conflict" ? "conflict" : error.Message == "snapshot_busy" ? "busy" : "native_operation_failed", fehler = error.Message });
        }
        finally { await SendRecoveryStatusAsync(); }
    }

    private async Task RestoreSnapshotAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        if (passwordRestartRequired) { await SendPasswordRestartForRestoreAsync("App.journalWiederhergestellt", requestId); return; }
        var locked = false;
        var committed = false;
        SnapshotInfo? restorePoint = null;
        try
        {
            var expectedRevision = Text(message, "expectedRevision");
            var payload = recovery.ReadPayload(SnapshotId(message), expectedRevision.Length == 0 ? null : expectedRevision);
            if (EncryptionService.IsEncrypted(payload)) payload = encryption.DecryptDataWithSession(payload);
            var snapshot = GesamtarchivService.Read(payload).Daten.DeepClone().AsObject();
            var areas = message.TryGetProperty("bereiche", out var areaNode) && areaNode.ValueKind == JsonValueKind.Array
                ? areaNode.EnumerateArray().Select(item => item.GetString() ?? "").ToArray() : ["all"];
            var mode = Text(message, "modus");
            if (mode.Length == 0) mode = "replace";
            await FencePhoneRestoreAsync();
            await MutationGate.Global.WaitAsync(); locked = true;
            restorePoint = CreateRestorePoint();
            telefon.SetRestoreSnapshot(restoreToken!, restorePoint.Id);
            var restored = RestoreSelection.Select(snapshot, JsonNode.Parse(currentPlainText)!.AsObject(), areas, mode);
            PrepareRestoredData(restored, restoreSmsPlans: areas.Contains("all"));
            var plain = restored.ToJsonString(new JsonSerializerOptions { WriteIndented = true });
            var stored = encryption.Session is null ? plain : encryption.EncryptData(plain);
            await baum.QuarantineOutboxAsync();
            var commitWarning = CommitRestoredProfile(stored, plain);
            committed = true;
            currentPlainText = plain; currentPlainTextAvailable = true; currentEnvelope = encryption.Session is null ? "" : stored;
            var warning = commitWarning + await CompleteRestoreRuntimeAsync(currentPlainText, encryption.Session is not null, resumeTree: false);
            await SendRestoreResultAsync("App.journalWiederhergestellt", warning, requestId, restorePoint.Id);
            await SendRecoveryStatusAsync();
        }
        catch (Exception error)
        {
            if (committed) { await SendRestoreResultAsync("App.journalWiederhergestellt", T("Synchronization failed."), requestId, restorePoint?.Id); return; }
            var warning = await ReleaseRestoreFence();
            if (passwordRestartRequired) { await SendPasswordRestartForRestoreAsync("App.journalWiederhergestellt", requestId); return; }
            if (IsGuiRestore(requestId)) await ReportErrorAsync("restore_snapshot", error.Message);
            await form.SendAsync("App.journalWiederhergestellt", new { ok = false, requestId, committed = false, daten = (object?)null, repairPending = restoreInProgress,
                code = error.Message == "snapshot_conflict" ? "conflict" : "native_operation_failed", fehler = T("Restore failed.") + " " + warning });
        }
        finally
        {
            try { if (restorePoint is not null && !restoreInProgress) recovery.ReleaseRestoreLease(restorePoint.Id); }
            finally { if (locked) MutationGate.Global.Release(); }
        }
    }

    private void PrepareRestoredData(JsonObject data, bool restoreSmsPlans = true)
    {
        if (!currentPlainTextAvailable) throw new InvalidOperationException(T("The locked data cannot be backed up."));
        RestoreSyncState.Prepare(data, live: JsonNode.Parse(currentPlainText)!.AsObject(), restoreSmsPlans: restoreSmsPlans);
    }

    private async Task<string> CompleteRestoreRuntimeAsync(string plainText, bool encrypted, bool resumeTree)
    {
        try
        {
            if (CalendarRepairPending) throw new IOException(T("The file could not be read."));
            var epoch = JsonNode.Parse(plainText)!["syncEpoch"]!.GetValue<string>();
            var stored = store.Read(paths.Data) ?? throw new IOException();
            var pending = telefon.PendingRestore ?? throw new InvalidDataException();
            if (TelefonStore.ProfileHash(stored) != pending["after"]?.GetValue<string>()) throw new InvalidDataException();
            // Repair the mirror from the committed primary, never from a previous UI snapshot.
            store.WriteRecoverableJson(paths.Data, stored);
            await telefon.CompleteRestoreAsync(epoch, restoreToken, releaseFence: false).ConfigureAwait(false);
            cloudWorker.UpdateSnapshot(plainText);
            RefreshReminderData(plainText, encrypted);
            UpdateReminderRuntime(plainText);
            if (resumeTree) await baum.ResumeAsync();
            if (pending["snapshot"]?.GetValue<string>() is { } snapshot) recovery.ReleaseRestoreLease(snapshot);
            telefon.ReleaseRestore(restoreToken!);
            await ReleaseRestoreFence();
            return "";
        }
        catch (Exception error)
        {
            await ReportErrorAsync("restore_repair", error.Message);
            return T("Synchronization failed.");
        }
    }

    private string CommitRestoredProfile(string stored, string plain)
    {
        if (passwordRestartRequired) throw new InvalidOperationException(PasswordRestartMessage);
        if (CalendarRepairPending) throw new IOException(T("The file could not be read."));
        var epoch = JsonNode.Parse(plain)!["syncEpoch"]!.GetValue<string>();
        telefon.PrepareRestoreCommit(restoreToken!, stored, epoch);
        try { store.WriteRecoverableJson(paths.Data, stored); }
        catch
        {
            // WriteRecoverableJson may fail after the primary rename. Reading a recovery
            // mirror here would hide the actual commit and could resurrect old content.
            string? actual;
            try { actual = store.Read(paths.Data); }
            catch { currentPlainTextAvailable = false; throw; }
            if (actual != stored) throw;
            restoreContentCommitted = true;
            return T("Synchronization failed.") + " ";
        }
        restoreContentCommitted = true;
        return "";
    }

    private async Task SendRestoreResultAsync(string callback, string warning, string? requestId = null, string? previousSnapshotId = null)
    {
        await form.SendAsync(callback, new { ok = true, requestId, vorher = previousSnapshotId, daten = JsonNode.Parse(currentPlainText),
            kennwort = encryption.Session is not null, committed = true, repairPending = restoreInProgress, fehler = warning });
        // Restore callbacks adopt data on ok=true; their success toast ignores fehler.
        if (warning.Length != 0) await form.SendAsync("App.syncFehler", T("Saved") + " · " + warning);
    }

    partial void HandleNativeMediaUi(JsonElement message, ref Task? handling);

    private async Task SelectFolderAsync()
    {
        using var dialog = new FolderBrowserDialog
        {
            Description = T("Select backup folder"),
            UseDescriptionForTitle = true,
            ShowNewFolderButton = true
        };
        if (dialog.ShowDialog(form) == DialogResult.OK)
            await form.SendAsync("App.sicherungsordnerGewaehlt", new { pfad = dialog.SelectedPath });
    }

    private async Task ReadReminderPrivacyAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        await MutationGate.Global.WaitAsync();
        try
        {
            if (!currentPlainTextAvailable) throw new InvalidOperationException();
            var stored = store.Read(paths.Data, 64 * 1024 * 1024) ?? throw new FileNotFoundException();
            var encrypted = EncryptionService.IsEncrypted(stored);
            var plain = encrypted ? encryption.DecryptDataWithSession(stored) : stored;
            using var document = JsonDocument.Parse(plain);
            var security = document.RootElement.GetProperty("einstellungen").GetProperty("sicherheit");
            var actual = store.Read(paths.ReminderData, 64 * 1024 * 1024);
            var backup = store.Read(AtomicStore.BackupPath(paths.ReminderData), 64 * 1024 * 1024);
            var verified = ReminderScheduler.BackgroundProjectionMatches(plain, encrypted, actual, backup) &&
                store.Read(paths.Data, 64 * 1024 * 1024) == stored;
            await form.SendAsync("App.reminderPrivacyStand", new { ok = true, requestId, state = new {
                encrypted, projection_present = actual is not null, projection_verified = verified,
                allow_when_locked = Boolean(security, "erinnernTrotzKennwort"), include_confidential = Boolean(security, "vertraulicheErinnerungen") } });
        }
        catch (Exception)
        { await form.SendAsync("App.reminderPrivacyStand", new { ok = false, requestId, code = "native_operation_failed" }); }
        finally { MutationGate.Global.Release(); }
    }

    private async Task ConfigureRemindersAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        if (passwordRestartRequired)
        {
            await form.SendAsync("App.erinnerungStand", new { ok = false, requestId, committed = false,
                code = "native_operation_failed", reloadRequired = true, fehler = PasswordRestartMessage });
            return;
        }
        try
        {
            if (CalendarRepairPending) throw new IOException(T("The file could not be read."));
            var active = message.TryGetProperty("an", out var enabled) && enabled.ValueKind == JsonValueKind.True;
            reminders.UpdateData(ReminderScheduler.SelectRuntimeData(currentPlainText));
            reminders.Configure(active);
            var autostartError = form.SetReminderAutostart(active);
            var autostartRegistered = form.ReminderAutostartRegistered;
            var wake = message.TryGetProperty("wecken", out var wakeNode) && wakeNode.ValueKind == JsonValueKind.True;
            await form.SendAsync("App.erinnerungStand", new
            {
                ok = autostartError.Length == 0 && (string.IsNullOrEmpty(requestId) ||
                    (reminders.IsEnabled == active && autostartRegistered == active)),
                requestId,
                native_state = string.IsNullOrEmpty(requestId) ? null : new { backend = "windows-scheduler", foreground_enabled = reminders.IsEnabled,
                    worker_running = false, autostart_registered = autostartRegistered },
                fehler = autostartError,
                weckruf = wake ? new { ok = false, fehler = T("This system did not allow waking from suspend. The reminder will appear as soon as the computer is running again.") } : null
            });
        }
        catch (Exception) when (!string.IsNullOrEmpty(requestId))
        { await form.SendAsync("App.erinnerungStand", new { ok = false, requestId, code = "native_operation_failed" }); }
    }

    private void LoadPersistentReminders()
    {
        try
        {
            var stored = store.ReadRecoverableJson(paths.Data);
            if (stored is null) { form.SetReminderAutostart(false); return; }
            var reminderData = stored;
            if (EncryptionService.IsEncrypted(stored))
                reminderData = store.ReadRecoverableJson(paths.ReminderData) ?? "";
            if (reminderData.Length == 0) { form.SetReminderAutostart(false); return; }
            UpdateReminderRuntime(reminderData);
        }
        catch (Exception) { form.SetReminderAutostart(false); }
    }

    private void UpdateReminderRuntime(string text)
    {
        ApplySavedReceiveConfiguration();
        var selected = ReminderScheduler.SelectRuntimeData(text);
        reminders.UpdateData(selected);
        var active = false;
        try
        {
            using var document = JsonDocument.Parse(selected);
            active = document.RootElement.TryGetProperty("einstellungen", out var settings) &&
                     settings.TryGetProperty("erinnerung", out var reminder) &&
                     reminder.TryGetProperty("an", out var enabled) && enabled.ValueKind == JsonValueKind.True;
        }
        catch (JsonException) { }
        reminders.Configure(active);
        var error = form.SetReminderAutostart(active);
        if (!string.IsNullOrEmpty(error)) throw new IOException(error);
    }

    private void RefreshReminderData(string plainText, bool encrypted)
    {
        if (!encrypted)
        {
            DeleteReminderData();
            return;
        }
        var selected = ReminderScheduler.SelectBackgroundData(plainText);
        if (selected is null) DeleteReminderData();
        else store.WriteRecoverableJson(paths.ReminderData, selected, 64 * 1024 * 1024);
    }

    private void DeleteReminderData()
    {
        foreach (var path in new[] { AtomicStore.BackupPath(paths.ReminderData), paths.ReminderData })
            File.Delete(path);
    }

    internal async Task ShutdownAsync()
    {
        lock (serviceGate) { if (disposed) return; disposed = true; }
        currentPlainTextAvailable = false;
        await StopNativeNotesSessionAsync().ConfigureAwait(false);
        StopOriginalContactMonitor(); originalContactAutomation?.Dispose();
        noteSendJobs?.Dispose();
        backgroundLifetime.Cancel();
        ClearPersonalSyncRuntime();
        recoveryTimer.Dispose(); http.Dispose(); updates.Dispose();
        await reminders.ShutdownAsync().ConfigureAwait(false);
        if (baumInstance is not null) await baumInstance.ShutdownAsync().ConfigureAwait(false);
        if (telefonInstance is not null) await telefonInstance.ShutdownAsync().ConfigureAwait(false);
        kdeInstance?.Dispose();
        await cloudWorker.DisposeAsync().ConfigureAwait(false);
        while (!backgroundWork.IsEmpty) await Task.WhenAll(backgroundWork.Keys).ConfigureAwait(false);
        encryption.Clear();
    }

    public void Dispose()
    {
        _ = ShutdownAsync();
    }

    private async Task BaumSendAsync(JsonElement message, string kind, string property)
    {
        if (!message.TryGetProperty(property, out var content) || content.ValueKind != JsonValueKind.Object)
        {
            await form.SendAsync("App.baumGesendet", new { ok = false, fehler = T("The content is missing.") });
            return;
        }
        var node = JsonNode.Parse(content.GetRawText()) ?? new JsonObject();
        await baum.SendAsync(Text(message, "kennung"), kind, node);
    }

    private void BaumClearInbox(JsonElement message)
    {
        var ids = message.TryGetProperty("ids", out var values) && values.ValueKind == JsonValueKind.Array
            ? values.EnumerateArray().Where(value => value.ValueKind == JsonValueKind.String).Select(value => value.GetString() ?? "")
            : Enumerable.Empty<string>();
        baum.ClearInbox(ids);
    }

    private async Task CreateBaumPairingFileAsync(JsonElement message)
    {
        using var dialog = new SaveFileDialog { Title = T("Save Magnolienbaum pairing file"), FileName = "magnolie-paarung.magnolie-paarung",
            Filter = T("Magnolienbaum pairing file (*.magnolie-paarung)") + "|*.magnolie-paarung", AddExtension = true, OverwritePrompt = true };
        if (dialog.ShowDialog(form) != DialogResult.OK) return;
        try
        {
            var document = baum.CreatePairingFile(Text(message, "adresse"), Port(message, "port"));
            store.Write(dialog.FileName, document.ToJsonString(new JsonSerializerOptions { WriteIndented = true }));
            await form.SendAsync("App.baumPaarungsdatei", new { ok = true, art = "erzeugt", pfad = dialog.FileName,
                gueltigBis = document["gueltigBis"]?.GetValue<long>() ?? 0, fehler = "" });
            await baum.ReportStatusAsync();
        }
        catch (Exception error) { await form.SendAsync("App.baumPaarungsdatei", new { ok = false, art = "erzeugt", fehler = error.Message }); }
    }

    private async Task ImportBaumPairingFileAsync()
    {
        using var dialog = new OpenFileDialog { Title = T("Open Magnolienbaum pairing file"),
            Filter = T("Magnolienbaum pairing file (*.magnolie-paarung)") + "|*.magnolie-paarung", CheckFileExists = true };
        if (dialog.ShowDialog(form) != DialogResult.OK) return;
        try
        {
            var info = new FileInfo(dialog.FileName); if (info.Length > 8192) throw new IOException(T("The pairing file is too large."));
            var text = store.Read(dialog.FileName, 8192) ?? throw new IOException(T("The pairing file is empty."));
            var document = JsonNode.Parse(text) as JsonObject ?? throw new InvalidDataException(T("The pairing file is damaged."));
            QueueNetworkCommand(() => baum.ImportPairingFileAsync(document));
        }
        catch (Exception error) { await form.SendAsync("App.baumPaarungsdatei", new { ok = false, art = "importiert", fehler = error.Message }); }
    }

    private async Task BaumInternetAddressAsync()
    {
        try
        {
            var value = await MagnolienbaumCoordinator.ResolvePublicAddressAsync(http);
            await form.SendAsync("App.baumInternet", new { ok = true, adresse = value, fehler = "" });
        }
        catch (Exception error) { await form.SendAsync("App.baumInternet", new { ok = false, adresse = "", fehler = error.Message }); }
    }

    private static void SetClipboard(string text)
    {
        if (!string.IsNullOrEmpty(text)) Clipboard.SetText(text);
    }

    private async Task GetClipboardAsync()
    {
        var text = Clipboard.ContainsText() ? Clipboard.GetText() : "";
        await form.SendAsync("App.ablage", new { text });
    }

    private async Task OpenResultAsync(string callback, string target)
    {
        var ok = IsAllowedWebTarget(target) && ShellLauncher.OpenWebUri(target);
        await form.SendAsync(callback, new { ok, fehler = ok ? "" : T("The address could not be opened.") });
    }

    private async Task OpenValidatedResultAsync(string callback, string target, Func<string, bool> allowed)
    {
        var ok = allowed(target) && ShellLauncher.OpenWebUri(target);
        await form.SendAsync(callback, new { ok, fehler = ok ? "" : T("The download address is not permitted for this platform.") });
    }

    private async Task OpenLogsAsync()
    {
        try
        {
            var unlocked = LogPresentation.HasPersistentContributorUnlock(
                currentPlainText, contributorHash is not null, currentPlainTextAvailable);
            var viewPath = LogPresentation.CreateView(paths.Logs, unlocked);
            var ok = ShellLauncher.OpenLocalDirectory(viewPath, paths.Logs);
            await form.SendAsync("App.protokollStand", new { ok, pfad = viewPath, womit = ok ? "explorer" : "", fehler = ok ? "" : T("The log folder could not be opened.") });
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException)
        {
            await form.SendAsync("App.protokollStand", new { ok = false, pfad = paths.Logs, womit = "", fehler = error.Message });
        }
    }

    private async Task SpellSuggestionsAsync(JsonElement message)
    {
        var word = Text(message, "wort").Trim(); var identifier = Text(message, "kennung");
        var requestId = Text(message, "requestId");
        if (word.Length == 0) { await form.SendAsync("App.vorschlaege", new { requestId, kennung = identifier, wort = "", richtig = true, vorschlaege = Array.Empty<string>(), fehler = "" }); return; }
        try
        {
            var result = await Task.Run(() => WindowsSpellChecker.Check(word, Text(message, "sprache")));
            await form.SendAsync("App.vorschlaege", new { requestId, kennung = identifier, wort = word, richtig = result.Correct, vorschlaege = result.Suggestions, fehler = "" });
        }
        catch (Exception error)
        {
            await form.SendAsync("App.vorschlaege", new { requestId, kennung = identifier, wort = word, richtig = true, vorschlaege = Array.Empty<string>(), fehler = error.Message });
        }
    }

    private async Task RememberWordAsync(JsonElement message)
    {
        var word = Text(message, "wort").Trim();
        var requestId = Text(message, "requestId");
        if (word.Length == 0) { await form.SendAsync("App.wortGemerkt", new { requestId, wort = "", ok = false, fehler = T("No word was provided.") }); return; }
        try { await Task.Run(() => WindowsSpellChecker.Add(word, Text(message, "sprache"))); await form.SendAsync("App.wortGemerkt", new { requestId, wort = word, ok = true, fehler = "" }); }
        catch (Exception error) { await form.SendAsync("App.wortGemerkt", new { requestId, wort = word, ok = false, fehler = error.Message }); }
    }

    private async Task OpenAddressResultAsync(string target)
    {
        var ok = ShellLauncher.OpenContactUri(target);
        await form.SendAsync("App.adressWeg", new { ok, fehler = ok ? "" : T("The destination could not be opened.") });
    }

    private static void OpenMedicine(string name)
    {
        if (string.IsNullOrWhiteSpace(name)) return;
        ShellLauncher.OpenWebUri("https://www.gelbe-liste.de/suche?query=" + Uri.EscapeDataString(name.Trim()));
    }

    private async Task SendUpdateAsync(string requestId, object result)
    {
        if (requestId.Length != 0)
        {
            var payload = JsonSerializer.SerializeToNode(result, JsonOptions.Default)!.AsObject();
            payload["requestId"] = requestId;
            result = payload;
        }
        await form.SendAsync("App.updateErgebnis", result);
    }

    private async Task CheckUpdateAsync(string requestId)
    {
        var result = await updates.CheckAsync(AppVersion);
        if (!result.Ok)
        {
            await SendUpdateAsync(requestId, new { ok = false, fehler = result.Error });
            return;
        }
        var release = result.Release!;
        var manualPayload = result.Manual is null ? new { } : (object)new
        {
            version = result.Manual.Version, url = result.Manual.Url,
            sha256 = result.Manual.Sha256, platform = result.Manual.Platform
        };
        await SendUpdateAsync(requestId, new
        {
            ok = true, aktuell = result.Current, version = release.Version,
            url = result.Current ? "" : release.Url, sha256 = release.Sha256,
            handbuch = manualPayload, handbuchFehler = "", windows = true, fehler = ""
        });
    }

    private async Task DownloadUpdateAsync()
    {
        var result = await updates.DownloadAsync();
        await form.SendAsync("App.updateHeruntergeladen", new { ok = result.Ok, fehler = result.Error,
            version = result.Version, artifact = result.Artifact, bereit = result.Ready });
    }

    private async Task PrepareUpdateInstallationAsync()
    {
        var result = updates.PrepareInstallation();
        await form.SendAsync("App.updateInstallationVorbereitet", new { ok = result.Ok, fehler = result.Error,
            version = result.Version, artifact = result.Artifact, bereitZumBeenden = result.ReadyToExit });
    }

    private async Task DownloadManualAsync(JsonElement message)
    {
        var requested = new ValidatedManualRelease(Text(message, "version"), Text(message, "url"),
            Text(message, "sha256").ToLowerInvariant(), Text(message, "platform"));
        if (updates.LastManualRelease is null || requested != updates.LastManualRelease)
        {
            await form.SendAsync("App.handbuchDownloadGeoeffnet", new { ok = false, fehler = T("The manual download request is no longer valid.") });
            return;
        }
        try
        {
            var ok = await updates.DownloadAndOpenManualAsync(requested);
            await form.SendAsync("App.handbuchDownloadGeoeffnet", new { ok, fehler = ok ? "" : T("The manual download request is no longer valid.") });
        }
        catch (Exception error)
        {
            await ReportErrorAsync("handbuch_herunterladen", error.Message);
            await form.SendAsync("App.handbuchDownloadGeoeffnet", new { ok = false,
                fehler = T("The manual package could not be opened.") });
        }
    }

    private LibreOfficeUserDataResult PersonalUserData(string purpose = "address")
    {
        var profile = string.IsNullOrEmpty(currentPlainText) ? null : JsonNode.Parse(currentPlainText)?["eigenesProfil"] as JsonObject;
        return OwnProfileFallback.Resolve(LibreOfficeUserData.Read(), profile, purpose);
    }

    private async Task FetchWeatherAsync(JsonElement message)
    {
        var identifier = Integer(message, "kennung");
        var allowApproximate = !message.TryGetProperty("ohneOrtAbrufen", out var approximate) ||
                               approximate.ValueKind != JsonValueKind.False;
        var weatherLocation = WeatherLocationSelector.Select(Text(message, "ort"), allowApproximate, () => PersonalUserData("location"));
        if (!weatherLocation.ShouldFetch)
        {
            await form.SendAsync("App.wetterErgebnis", new
            {
                ok = true, ohneOrt = true, ort = "", quelle = "none",
                tage = Array.Empty<object>(), fehler = "", kennung = identifier
            });
            return;
        }
        try
        {
            var location = weatherLocation.SearchLocation;
            var language = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName == "de" ? "de" : "en";
            var root = await WeatherRequests.FetchAsync(http, location, language);
            var days = new List<object>();
            if (root.TryGetProperty("weather", out var weather) && weather.ValueKind == JsonValueKind.Array)
            {
                foreach (var day in weather.EnumerateArray().Take(3))
                {
                    var date = PropertyText(day, "date");
                    if (!DateOnly.TryParseExact(date, "yyyy-MM-dd", CultureInfo.InvariantCulture,
                            DateTimeStyles.None, out _)) continue;
                    var noon = day.TryGetProperty("hourly", out var hourly) && hourly.ValueKind == JsonValueKind.Array
                        ? hourly.EnumerateArray().OrderBy(hour => Math.Abs(PropertyInt(hour, "time") - 1200)).FirstOrDefault()
                        : default;
                    if (!double.TryParse(PropertyText(day, "mintempC"), NumberStyles.Float,
                            CultureInfo.InvariantCulture, out var minimum) ||
                        !double.TryParse(PropertyText(day, "maxtempC"), NumberStyles.Float,
                            CultureInfo.InvariantCulture, out var maximum)) continue;
                    var description = FirstValue(noon, $"lang_{language}");
                    if (description.Length == 0) description = FirstValue(noon, "weatherDesc");
                    days.Add(new
                    {
                        datum = date,
                        min = (int)Math.Round(minimum),
                        max = (int)Math.Round(maximum),
                        code = PropertyInt(noon, "weatherCode"),
                        beschreibung = description
                    });
                }
            }
            if (days.Count == 0) throw new IOException(T("The weather service returned no forecast."));
            var place = "";
            if (root.TryGetProperty("nearest_area", out var areas) && areas.ValueKind == JsonValueKind.Array)
                place = FirstValue(areas.EnumerateArray().FirstOrDefault(), "areaName");
            await form.SendAsync("App.wetterErgebnis", new
            {
                ok = true, ort = weatherLocation.DisplayName(place),
                quelle = weatherLocation.Source,
                anbieter = root.TryGetProperty("provider", out var provider) ? provider.GetString() : "wttr.in",
                tage = days, fehler = "", kennung = identifier
            });
        }
        catch (Exception error)
        {
            await ReportErrorAsync("wetter", error.GetBaseException().Message);
            await form.SendAsync("App.wetterErgebnis", new
            {
                ok = false, kennung = identifier
            });
        }
    }

    private async Task FetchHolidaysAsync(JsonElement message)
    {
        var requestId = Text(message, "requestId");
        try
        {
            var country = Text(message, "land").Trim().ToUpperInvariant();
            var region = Text(message, "region").Trim().ToUpperInvariant();
            if (country.Length == 0) throw new ArgumentException(T("Select a country first."));
            var years = message.TryGetProperty("jahre", out var yearsNode) && yearsNode.ValueKind == JsonValueKind.Array
                ? yearsNode.EnumerateArray().Select(node => node.TryGetInt32(out var year) ? year : 0)
                    .Where(year => year is >= 1900 and <= 2200).Distinct().Order().Take(3).ToArray()
                : Array.Empty<int>();
            if (years.Length == 0) throw new ArgumentException(T("Select at least one year."));
            var includeSchool = !message.TryGetProperty("ferien", out var school) || school.ValueKind != JsonValueKind.False;
            var regions = new List<HolidayRegion>();
            if (message.TryGetProperty("regionen", out var regionsNode) && regionsNode.ValueKind == JsonValueKind.Array)
            {
                foreach (var item in regionsNode.EnumerateArray())
                {
                    if (item.ValueKind != JsonValueKind.Array) continue;
                    var parts = item.EnumerateArray().ToArray();
                    if (parts.Length < 2) continue;
                    var code = parts[0].ToString().Trim().ToUpperInvariant();
                    var name = parts[1].ToString().Trim();
                    if (code.Length > 0 && name.Length > 0 && !regions.Any(value => value.Code == code && value.Name == name))
                        regions.Add(new HolidayRegion(code, name));
                }
            }
            if (regions.Count > 26) throw new ArgumentException(T("Too many regions were selected."));
            if (region.Length > 0) regions.Clear();
            if (Boolean(message, "regionErforderlich") && region.Length == 0 && regions.Count == 0)
                includeSchool = false;
            var targets = region.Length > 0
                ? new[] { new HolidayRegion(region, "") }
                : regions.Count > 0 ? regions.ToArray() : new[] { new HolidayRegion("", "") };
            if (OfficialHolidayCatalog.TryFetch(country, targets.Select(target => (target.Code, target.Name)).ToArray(),
                years, includeSchool, CultureInfo.CurrentUICulture.Name, T, out var officialEntries, out var officialCoverage))
            {
                var officialReport = officialEntries.Count == 0 ? T("The service returned no entries for this selection.") : T("The holidays were imported.");
                await form.SendAsync("App.feiertageErgebnis", new { requestId, feiertage = officialEntries,
                    bericht = officialReport, jahre = years, abrufbereiche = officialCoverage });
                return;
            }
            var sourcePlan = OfficialHolidayCatalog.FetchRouted(country,
                targets.Select(target => (target.Code, target.Name)).ToArray(), years, includeSchool,
                CultureInfo.CurrentUICulture.Name, T);
            var schoolGroups = OpenHolidayData.SchoolHolidayGroups(country);
            var groupSelection = targets.Any(target => schoolGroups.Contains(target.Code));
            if (groupSelection && targets.Any(target => !schoolGroups.Contains(target.Code)))
                throw new ArgumentException(T("School holidays are not available for this region."));
            if ((country is "DE" or "AT" or "CH" || OfficialHolidayCatalogData.ProviderRegions.ContainsKey(country)) && targets.Any(target => target.Code.Length > 0 &&
                FirstRunSetupSelectionNormalizer.SchoolHolidayRegion(country, target.Code) != target.Code))
                throw new ArgumentException(T("School holidays are not available for this region."));
            var entries = new List<HolidayEntry>(sourcePlan.Entries);
            var coverage = new List<HolidayFetchScope>(sourcePlan.Coverage);
            var sources = new List<HolidaySourceState>(sourcePlan.Sources);
            var downloadedBytes = 0;
            foreach (var year in years)
            {
                // Refs #864/#865: the provider's Polish calendar data is known to be wrong for these years.
                var fetchSchool = includeSchool && !sourcePlan.ManagedKinds.Contains("school-holiday") &&
                    !(country == "PL" && year is 2026 or 2027);
                var publicFetched = false;
                foreach (var target in targets)
                {
                    // Public holidays have no school-group filter. Query the
                    // country once, with its own independent coverage scope.
                    if (!sourcePlan.ManagedKinds.Contains("public-holiday") && (!groupSelection || !publicFetched))
                    {
                        var publicTarget = groupSelection ? new HolidayRegion("", "") : target;
                        try
                        {
                            await AddHolidayEntriesAsync(entries, coverage, "PublicHolidays", "public-holiday",
                                country, publicTarget, year, HolidayDownloadMaxBytes - downloadedBytes,
                                count => downloadedBytes += count,
                                sourcePlan.PublicRegionAliases.TryGetValue(publicTarget.Code, out var publicCode) ? publicCode : publicTarget.Code);
                        }
                        catch (Exception error) when (sourcePlan.Entries.Count > 0 && error is HttpRequestException or JsonException)
                        {
                            // Keep the independently verified school source.
                            // Timeouts, cancellation and byte limits remain fatal.
                            sources.Add(new HolidaySourceState(country, publicTarget.Code, "public-holiday", year,
                                "openholidays", "", "failed", ""));
                        }
                        publicFetched = true;
                    }
                    if (fetchSchool)
                    {
                        try
                        {
                            await AddHolidayEntriesAsync(entries, coverage, "SchoolHolidays", "school-holiday",
                                country, target, year, HolidayDownloadMaxBytes - downloadedBytes,
                                count => downloadedBytes += count);
                        }
                        catch (HttpRequestException) { }
                    }
                }
            }
            var allRegionNames = regions.Select(item => item.Name).ToHashSet(StringComparer.CurrentCultureIgnoreCase);
            var clean = entries.GroupBy(item => new { item.von, item.bis, item.name, item.art,
                    item.providerType, item.temporalScope, item.comment,
                    item.sourceId, item.sourceRevision, item.sourceRecordId, item.sourceScope, item.ferienPeriodenId,
                    sourceRegion = item.sourceId is null ? "" : item.region })
                .Select(group =>
                {
                    var first = group.First();
                    var names = group.Select(item => item.regionName).Where(name => name.Length > 0)
                        .Distinct(StringComparer.CurrentCultureIgnoreCase).Order(StringComparer.CurrentCultureIgnoreCase).ToArray();
                    var codes = group.Select(item => item.region).Where(code => code.Length > 0)
                        .Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal).ToArray();
                    var nationwide = group.Any(item => item.nationwide);
                    var scopes = group.SelectMany(item => item.regions).Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal).ToArray();
                    if (regions.Count == 0 || names.Length == 0) return first with { nationwide = nationwide, regions = scopes };
                    string suffix;
                    if (groupSelection) suffix = string.Join(", ", names);
                    else if (names.Length == allRegionNames.Count) suffix = country == "CH" ? T("all cantons") : T("all states");
                    else if (names.Length > allRegionNames.Count / 2)
                    {
                        var missing = allRegionNames.Except(names, StringComparer.CurrentCultureIgnoreCase)
                            .Order(StringComparer.CurrentCultureIgnoreCase);
                        suffix = T("all except %(regions)s").Replace("%(regions)s", string.Join(", ", missing));
                    }
                    else suffix = string.Join(", ", names);
                    return first with { name = $"{first.name} ({suffix})", region = string.Join(",", codes),
                        regionName = suffix, nationwide = nationwide, regions = scopes };
                }).OrderBy(item => item.von).ThenBy(item => item.name).ToArray();
            var report = clean.Length == 0 ? T("The service returned no entries for this selection.") : T("The holidays were imported.");
            await form.SendAsync("App.feiertageErgebnis", new { requestId, feiertage = clean, bericht = report, jahre = years,
                abrufbereiche = coverage, quellen = sources });
        }
        catch (Exception error)
        {
            await form.SendAsync("App.feiertageErgebnis", new { requestId, fehler = error.Message });
        }
    }

    private const int HolidayDownloadMaxBytes = 8 * 1024 * 1024;

    private async Task<int> AddHolidayEntriesAsync(List<HolidayEntry> target, List<HolidayFetchScope> coverage, string path, string kind,
        string country, HolidayRegion region, int year, int remainingBytes, Action<int>? downloaded = null,
        string? publicRegionCode = null)
    {
        if (remainingBytes <= 0) throw new IOException(T("The holiday service returned too much data."));
        var language = OpenHolidayData.LanguageCode(CultureInfo.CurrentUICulture.Name);
        // Source calendar areas and public administrative subdivisions are
        // distinct. Only the HTTP scope changes; the selection stays stable.
        var queryRegion = kind == "public-holiday" ? publicRegionCode ?? region.Code : region.Code;
        var groupQuery = kind == "school-holiday" && OpenHolidayData.SchoolHolidayGroups(country).Contains(region.Code);
        var filter = groupQuery ? "groupCode" : "subdivisionCode";
        var query = $"countryIsoCode={Uri.EscapeDataString(country)}&languageIsoCode={language}" +
                    $"&validFrom={year}-01-01&validTo={year}-12-31" +
                    (queryRegion.Length > 0 ? $"&{filter}={Uri.EscapeDataString(OpenHolidayData.ProviderSubdivisionCode(country, queryRegion))}" : "");
        using var response = await http.GetAsync($"https://openholidaysapi.org/{path}?{query}", HttpCompletionOption.ResponseHeadersRead);
        response.EnsureSuccessStatusCode();
        if (response.Content.Headers.ContentLength > remainingBytes)
            throw new IOException(T("The holiday service returned too much data."));
        await using var stream = await response.Content.ReadAsStreamAsync();
        using var buffer = new MemoryStream();
        var chunk = new byte[81920];
        while (true)
        {
            var read = await stream.ReadAsync(chunk.AsMemory(0, Math.Min(chunk.Length, remainingBytes - (int)buffer.Length + 1)));
            if (read == 0) break;
            if (buffer.Length + read > remainingBytes)
                throw new IOException(T("The holiday service returned too much data."));
            buffer.Write(chunk, 0, read);
            // Failed JSON still consumed network and memory budget. Account
            // bytes before parsing so isolated failures cannot reset the limit.
            downloaded?.Invoke(read);
        }
        buffer.Position = 0;
        using var document = await JsonDocument.ParseAsync(buffer);
        var entries = OpenHolidayData.Parse(document.RootElement, kind, country, queryRegion, region.Name, language, out var complete);
        target.AddRange(entries.Select(entry => entry with { region = region.Code }));
        // A valid empty response can mean an unpublished year; retain cached
        // records and report unconfirmed coverage instead of deleting them.
        if (entries.Count > 0 && complete && OpenHolidayData.HasSchoolGroupCoverage(entries, kind, country, queryRegion) &&
            OpenHolidayData.ReturnedRowsMatchQuery(entries, country, queryRegion, year))
            coverage.Add(new HolidayFetchScope(country, region.Code, kind, $"{year}-01-01", $"{year}-12-31"));
        return checked((int)buffer.Length);
    }

    private async Task ImportAsync(JsonElement message)
    {
        var art = Text(message, "art");
        var requestId = Text(message, "requestId");
        var schulferienToken = art == "ics" ? Text(message, "schulferienToken") : "";
        void AddSource(JsonObject payload, ImportFileSource source)
        {
            if (requestId.Length == 0) return;
            payload["requestId"] = requestId; payload["ok"] = true; payload["pfad"] = source.Path;
            payload["bytes"] = source.Bytes.Length; payload["sha256"] = source.Sha256; payload["revision"] = source.Revision;
        }
        var filter = art switch
        {
            "muell" => T("Calendar (*.ics)") + " / " + T("CSV files (*.csv)") + "|*.ics;*.csv|" + T("All files") + " (*.*)|*.*",
            "ics" => T("Calendar (*.ics)") + "|*.ics;*.vcs;*.lcs;*.zip|" + T("All files") + " (*.*)|*.*",
            "vcf" => T("Contact cards (*.vcf)") + "|*.vcf;*.csv;*.zip|" + T("All files") + " (*.*)|*.*",
            "lotus" => "Lotus Organizer 6 (*.or6, *.csv)|*.or6;*.csv;*.zip|" + T("All files") + " (*.*)|*.*",
            "ldif" => T("LDIF address book (*.ldif)") + "|*.ldif;*.ldi;*.zip|" + T("All files") + " (*.*)|*.*",
            "claws" => T("Claws Mail address book (*.xml)") + "|*.xml;*.ldif;*.ldi;*.zip|" + T("All files") + " (*.*)|*.*",
            _ => ""
        };
        if (filter.Length == 0)
        {
            await form.SendAsync("App.importErgebnis", new { art, requestId, ok = false, abgebrochen = false, code = "unsupported_feature", fehler = T("This import format is not yet available on Windows.") });
            return;
        }
        var fileName = Text(message, "pfad");
        if (requestId.Length == 0)
        {
            using var dialog = new OpenFileDialog { Title = T("Import"), Filter = filter, CheckFileExists = true, Multiselect = false };
            if (dialog.ShowDialog(form) != DialogResult.OK)
            {
                if (art == "muell") await form.SendAsync("App.importErgebnis", new { art, abgebrochen = true, muellToken = Text(message, "muellToken") });
                else if (art == "ics") await form.SendAsync("App.importErgebnis", new { art, abgebrochen = true, schulferienToken });
                else await form.SendAsync("App.importErgebnis", new { art, abgebrochen = true });
                return;
            }
            fileName = dialog.FileName;
        }
        try
        {
            if (requestId.Length != 0 && (!currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null))) throw new InvalidOperationException();
            var expectedRevision = requestId.Length == 0 ? null : Text(message, "expectedRevision");
            var source = await Task.Run(() => ImportFileSource.Read(art, fileName, expectedRevision));
            var bytes = source.Bytes;
            if (art == "muell")
            {
                var waste = ExchangeCodec.ParseWasteImport(bytes, source.Path);
                waste["muellToken"] = Text(message, "muellToken");
                AddSource(waste, source);
                await form.SendAsync("App.importErgebnis", waste);
                return;
            }
            var result = ExchangeCodec.ParseImport(bytes, art == "ldif" ? "claws" : art, source.Path);
            if (art == "ldif") foreach (var contact in result.Kontakte.OfType<JsonObject>())
            {
                // Match additive merge defaults even for plain LDIF without a vCard.
                contact["vcardRoundtrip"] ??= new JsonArray();
                contact["vcardParameter"] ??= new JsonObject();
            }
            var payload = result.ToPayload(art, Path.GetFileName(source.Path));
            if (art == "ics") payload["schulferienToken"] = schulferienToken;
            payload["kontaktQuelle"] = "datei:" + Convert.ToHexString(SHA256.HashData(
                Encoding.UTF8.GetBytes(source.Path))).ToLowerInvariant();
            AddSource(payload, source);
            await form.SendAsync("App.importErgebnis", payload);
        }
        catch (Exception error)
        {
            if (art == "muell") await form.SendAsync("App.importErgebnis", new { art, requestId, ok = false, abgebrochen = false,
                code = error.Message == "mcp_conflict" ? "conflict" : "native_operation_failed", fehler = error.Message, muellToken = Text(message, "muellToken") });
            else if (art == "ics") await form.SendAsync("App.importErgebnis", new { art, requestId, ok = false, abgebrochen = false,
                code = error.Message == "mcp_conflict" ? "conflict" : "native_operation_failed", fehler = error.Message, schulferienToken });
            else await form.SendAsync("App.importErgebnis", new { art, requestId, ok = false, abgebrochen = false,
                code = error.Message == "mcp_conflict" ? "conflict" : "native_operation_failed", fehler = error.Message });
        }
    }

    private int localImportReading;

    private async Task ImportLocalAsync(JsonElement message)
    {
        var area = Text(message, "bereich");
        var requestId = Text(message, "requestId");
        var source = Text(message, "quelle");
        var scope = area == "kontakte" ? "contacts" : "all";
        var guiImportId = requestId.Length == 0 ? Text(message, "guiImportId") : "";
        var quelle = area == "kontakte" ? "windows_contacts" : area == "thunderbird" ? "thunderbird" : "alle";
        var bereich = area == "kontakte" ? "kontakte" : "alle";
        var acquired = false;
        try
        {
            if (requestId.Length != 0)
            {
                if (!currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null)) throw new InvalidOperationException("profile_locked");
                if (source is not ("windows_contacts" or "thunderbird")) throw new InvalidOperationException("unsupported_feature");
                if (area is not ("kontakte" or "alle")) throw new ArgumentException("Invalid local import scope.");
                if (Interlocked.CompareExchange(ref localImportReading, 1, 0) != 0) throw new InvalidOperationException("native_busy");
                acquired = true; area = source == "windows_contacts" ? "kontakte" : "thunderbird";
            }
            if (guiImportId.Length != 0 && (!currentPlainTextAvailable || disposed || restoreInProgress))
                throw new InvalidOperationException("profile_locked");
            var payload = await Task.Run(() => LocalImportSource.ReadAsync(area, requestId.Length != 0 && scope == "contacts",
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.UserProfile), "Contacts"),
                Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.ApplicationData), "Thunderbird")));
            if (requestId.Length != 0)
            {
                LocalImportSource.BindSnapshot(payload, source, scope, Text(message, "expectedRevision"));
                payload["requestId"] = requestId;
            }
            if (guiImportId.Length != 0 && (!currentPlainTextAvailable || disposed || restoreInProgress))
                throw new InvalidOperationException("profile_locked");
            var count = payload["kontakte"]!.AsArray().Count;
            var files = payload["localCalendarStores"]!.GetValue<int>(); var books = payload["localAddressBooks"]!.GetValue<int>();
            payload["bericht"] = area == "kontakte" ? $"{T("Windows Contacts folder")}: {count}" :
                area == "thunderbird" ? $"{books} Thunderbird-Adressbücher und {files} Kalenderablagen gelesen." :
                    $"{count} Kontakte und {files} Thunderbird-Kalenderablagen gelesen.";
            if (guiImportId.Length != 0)
            {
                payload["guiImportId"] = guiImportId;
                payload["quelle"] = quelle;
                payload["bereich"] = bereich;
            }
            await form.SendAsync("App.importErgebnis", payload);
        }
        catch (Exception error)
        {
            if (guiImportId.Length != 0) await form.SendAsync("App.importErgebnis",
                new { art = "lokal", guiImportId, quelle, bereich, abgebrochen = false, fehler = error.Message });
            else if (requestId.Length == 0) await form.SendAsync("App.importErgebnis", new { art = "lokal", abgebrochen = false, fehler = error.Message });
            else await form.SendAsync("App.importErgebnis", new { art = "lokal", requestId, ok = false,
                code = error.Message == "mcp_conflict" ? "conflict" : error.Message is "unsupported_feature" or "native_busy" ? error.Message : "native_operation_failed" });
        }
        finally { if (acquired) Interlocked.Exchange(ref localImportReading, 0); }
    }

    private async Task ExportAsync(JsonElement message)
    {
        var art = Text(message, "art");
        var requestId = Text(message, "requestId");
        if (requestId.Length != 0)
        {
            try
            {
                if (!currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null)) throw new InvalidOperationException();
                var result = RecordExportFile.Convert(art, message.GetProperty("daten"));
                var written = RecordExportFile.WriteVerified(store, Text(message, "pfad"), paths.Data, art, result, Boolean(message, "overwrite"));
                await form.SendAsync("App.exportErgebnis", new { requestId, art, ok = true, pfad = written.Path, bytes = written.Bytes, sha256 = written.Sha256,
                    anzahl = result.Count, uebersprungen = art == "ldif-adressen" ? 0 : result.Skipped, rawVerworfen = result.RawOmitted,
                    ldifUnbrauchbar = art == "ldif-adressen" ? result.Skipped : 0, ldifFotoVerloren = result.PhotoOmitted, bericht = result.Bericht });
            }
            catch (Exception)
            { await form.SendAsync("App.exportErgebnis", new { requestId, ok = false, code = "native_operation_failed" }); }
            return;
        }
        var settings = art switch
        {
            "ics-termine" => ("magnolie-termine.ics", T("Calendar (*.ics)") + "|*.ics"),
            "ics-jahrestage" => ("magnolie-jahrestage.ics", T("Calendar (*.ics)") + "|*.ics"),
            "ics-aufgaben" => ("magnolie-aufgaben.ics", T("Calendar (*.ics)") + "|*.ics"),
            "vcf-adressen" => ("magnolie-adressen.vcf", T("Contact cards (*.vcf)") + "|*.vcf"),
            "ldif-adressen" => ("magnolie-adressen-claws.ldif", T("LDIF address book (*.ldif)") + "|*.ldif"),
            "csv-termine" => ("magnolie-termine-lotus.csv", T("CSV files (*.csv)") + "|*.csv"),
            _ => ("", "")
        };
        if (settings.Item1.Length == 0)
        {
            await form.SendAsync("App.exportErgebnis", new { art, abgebrochen = false, ok = false, fehler = T("This export format is not yet available on Windows.") });
            return;
        }
        using var dialog = new SaveFileDialog { Title = T("Export"), FileName = settings.Item1, Filter = settings.Item2, AddExtension = true, OverwritePrompt = true };
        if (dialog.ShowDialog(form) != DialogResult.OK)
        {
            await form.SendAsync("App.exportErgebnis", new { art, abgebrochen = true });
            return;
        }
        try
        {
            if (!message.TryGetProperty("daten", out var data)) throw new ArgumentException(T("The export data is missing."));
            var result = RecordExportFile.Convert(art, data);
            if (art == "ldif-adressen") new AtomicStore().Write(dialog.FileName, result.Text);
            else await File.WriteAllTextAsync(dialog.FileName, result.Text, new UTF8Encoding(art == "csv-termine"));
            await form.SendAsync("App.exportErgebnis", new { art, abgebrochen = false, ok = true, pfad = dialog.FileName, anzahl = result.Count, uebersprungen = art == "ldif-adressen" ? 0 : result.Skipped, bericht = result.Bericht, rawVerworfen = result.RawOmitted, ldifUnbrauchbar = art == "ldif-adressen" ? result.Skipped : 0, ldifFotoVerloren = result.PhotoOmitted });
        }
        catch (Exception error)
        {
            await form.SendAsync("App.exportErgebnis", new { art, abgebrochen = false, ok = false, fehler = error.Message });
        }
    }

    private async Task CreateLetterAsync(JsonElement message)
    {
        if (Text(message, "requestId").Length != 0)
        { await ExportDocumentFileAsync(message, () => DocumentExportService.CreateLetter(message.GetProperty("kontakt"), Text(message, "absender"), Text(message, "layout")), "odt"); return; }
        try
        {
            if (!message.TryGetProperty("kontakt", out var contact) || contact.ValueKind != JsonValueKind.Object) throw new ArgumentException(T("The contact is missing."));
            var bytes = DocumentExportService.CreateLetter(contact, Text(message, "absender"), Text(message, "layout"));
            using var dialog = new SaveFileDialog
            {
                Title = T("Save") + " - " + T("Letter"),
                FileName = $"Brief-{DateTime.Now:yyyyMMdd-HHmmss}.odt",
                Filter = T("Letter") + " (*.odt)|*.odt",
                DefaultExt = "odt",
                AddExtension = true,
                OverwritePrompt = true
            };
            if (dialog.ShowDialog(form) != DialogResult.OK)
            {
                await form.SendAsync("App.adressWeg", new { ok = false, abgebrochen = true, pfad = "", womit = "", fehler = "" });
                return;
            }
            var file = DocumentExportService.LetterFileName(dialog.FileName);
            await File.WriteAllBytesAsync(file, bytes);
            var opened = ShellLauncher.OpenLocalFile(file, Path.GetDirectoryName(Path.GetFullPath(file))!);
            await form.SendAsync("App.adressWeg", new { ok = opened, pfad = file, womit = opened ? "system" : "", fehler = opened ? "" : T("The letter was created but could not be opened.") });
        }
        catch (Exception error) { await form.SendAsync("App.adressWeg", new { ok = false, pfad = "", womit = "", fehler = error.Message }); }
    }

    private async Task ExportDocumentFileAsync(JsonElement message, Func<byte[]> build, string format = "ods")
    {
        var requestId = Text(message, "requestId");
        try
        {
            if (!currentPlainTextAvailable || (!string.IsNullOrEmpty(currentEnvelope) && encryption.Session is null)) throw new InvalidOperationException();
            var path = Text(message, "pfad"); var overwrite = Boolean(message, "overwrite");
            var written = await Task.Run(() => VerifiedDocumentFile.Write(path, paths.Data, build(), overwrite));
            bool? launcherAccepted = Boolean(message, "open_with_registered_app")
                ? ShellLauncher.OpenLocalFile(written.Path, Path.GetDirectoryName(written.Path)!) : null;
            await form.SendAsync("App.documentExportErgebnis", new { requestId, ok = true, pfad = written.Path, bytes = written.Bytes, sha256 = written.Sha256, format, launcherAccepted });
        }
        catch (Exception)
        { await form.SendAsync("App.documentExportErgebnis", new { requestId, ok = false, code = "native_operation_failed" }); }
    }

    private async Task CreateSpreadsheetAsync(JsonElement message, string defaultName, string fileName)
    {
        if (Text(message, "requestId").Length != 0)
        { await ExportDocumentFileAsync(message, () => DocumentExportService.CreateSpreadsheet(new[] { DocumentExportService.ReadSheet(message, defaultName) })); return; }
        try
        {
            var sheet = DocumentExportService.ReadSheet(message, defaultName);
            await WriteAndOpenSpreadsheetAsync(DocumentExportService.CreateSpreadsheet(new[] { sheet }), fileName);
        }
        catch (Exception error) { await form.SendAsync("App.adressWeg", new { ok = false, pfad = "", womit = "", fehler = error.Message }); }
    }

    private async Task CreateHealthSpreadsheetAsync(JsonElement message)
    {
        if (Text(message, "requestId").Length != 0)
        { await ExportDocumentFileAsync(message, () => DocumentExportService.CreateSpreadsheet(DocumentExportService.ReadHealthSheets(message))); return; }
        try
        {
            var sheets = DocumentExportService.ReadHealthSheets(message);
            await WriteAndOpenSpreadsheetAsync(DocumentExportService.CreateSpreadsheet(sheets), "Magnolie-Gesundheit.ods");
        }
        catch (Exception error) { await form.SendAsync("App.adressWeg", new { ok = false, pfad = "", womit = "", fehler = error.Message }); }
    }

    private async Task CreateTimeSpreadsheetAsync(JsonElement message)
    {
        if (Text(message, "requestId").Length != 0)
        { await ExportDocumentFileAsync(message, () => DocumentExportService.CreateTimeSpreadsheet(message.GetProperty("sheet"))); return; }
        try
        {
            var report = message.GetProperty("sheet");
            var bytes = DocumentExportService.CreateTimeSpreadsheet(report);
            await WriteAndOpenSpreadsheetAsync(bytes, "Magnolie-Zeiterfassung-" + report.GetProperty("month").GetString() + ".ods", unique: true);
        }
        catch (Exception error) { await form.SendAsync("App.adressWeg", new { ok = false, pfad = "", womit = "", fehler = error.Message }); }
    }

    private async Task WriteAndOpenSpreadsheetAsync(byte[] bytes, string fileName, bool unique = false)
    {
        var directory = Path.Combine(Path.GetTempPath(), "Magnolie Organizer", "Tabellen");
        if (unique) directory = Path.Combine(directory, Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(directory);
        var file = Path.Combine(directory, fileName);
        await File.WriteAllBytesAsync(file, bytes);
        var opened = ShellLauncher.OpenLocalFile(file, directory);
        await form.SendAsync("App.adressWeg", new { ok = opened, pfad = file, womit = opened ? "system" : "", fehler = opened ? "" : T("The spreadsheet was created but could not be opened.") });
    }

    private static string FirstValue(JsonElement element, string name)
    {
        if (element.ValueKind != JsonValueKind.Object || !element.TryGetProperty(name, out var values) ||
            values.ValueKind != JsonValueKind.Array) return "";
        var first = values.EnumerateArray().FirstOrDefault();
        return PropertyText(first, "value");
    }

    private static string PropertyText(JsonElement element, string name) =>
        element.ValueKind == JsonValueKind.Object && element.TryGetProperty(name, out var value)
            ? value.ToString().Trim() : "";

    private static int PropertyInt(JsonElement element, string name) =>
        int.TryParse(PropertyText(element, name), NumberStyles.Integer, CultureInfo.InvariantCulture,
            out var value) ? value : 0;

    private Task ReportUnsupportedAsync(string command)
    {
        RotatingLog.Append(Path.Combine(paths.Logs, "bridge.log"), $"{DateTimeOffset.Now:O} unsupported={command}");
        return Task.CompletedTask;
    }

    private static string T(string message) => NativeLocalization.Gettext(message);

    /// <summary>
    /// Ohne Firewallregel nimmt Windows keine eingehende Netzwerkverbindung an.
    /// Die Regel wird genau dann angelegt, wenn der Benutzer einen Netzwerkdienst
    /// ausdrücklich einschaltet oder eine Paarung startet – nur dann ist die
    /// UAC-Abfrage für ihn nachvollziehbar. Der lange laufende Aufruf gehört
    /// nicht auf den Oberflächenfaden.
    /// </summary>
    private async Task EnsureFirewallAsync()
    {
        try { firewallHint = await Task.Run(WindowsFirewall.Ensure); }
        catch (Exception error) { firewallHint = WindowsFirewall.FirewallHint; await ReportErrorAsync("firewall", error.Message); }
    }

    private Task ReportErrorAsync(string command, string error)
    {
        RotatingLog.Append(Path.Combine(paths.Logs, "bridge.log"),
            $"{DateTimeOffset.Now:O} command={command} error={error}");
        return Task.CompletedTask;
    }

    private async Task ReportCommandErrorAsync(string command, JsonElement message, string error)
    {
        if (command == "telefon_waehlen")
            await form.SendAsync("App.telefonWaehlStatus", new { device_id = Text(message, "kennung"),
                client_ref = Text(message, "clientRef"), state = "failed", error, occurred_ms = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() });
        else if (command == "telefon_auflegen")
            await form.SendAsync("App.telefonAuflegeStatus", new { device_id = Text(message, "kennung"),
                call_ref = Text(message, "callRef"), command_ref = Text(message, "commandRef"), state = "failed", error,
                occurred_ms = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() });
        else if (command == "telefon_annehmen")
            await form.SendAsync("App.telefonAnnehmStatus", new { device_id = Text(message, "kennung"),
                call_ref = Text(message, "callRef"), command_ref = Text(message, "commandRef"), state = "failed", error,
                occurred_ms = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() });
        else if (command.StartsWith("personal_sync_", StringComparison.Ordinal) || command == "telefon_personal_sync_commit")
            await form.SendAsync("App.personalSyncFehler", new { fehler = error });
        else if (command.StartsWith("telefon_pairing_", StringComparison.Ordinal))
            await form.SendAsync("App.telefonPairingFehler", new { fehler = error });
        else if (command.StartsWith("kde_pairing_", StringComparison.Ordinal))
            await form.SendAsync("App.kdePairingStatus", new { state = "failed", error });
        await ReportErrorAsync(command, error);
    }

    private static string MailUri(JsonElement message)
    {
        var address = Text(message, "email").Trim();
        if (address.StartsWith("mailto:", StringComparison.OrdinalIgnoreCase)) address = address[7..];
        var angle = Regex.Match(address, @"<([^<>]+)>$"); if (angle.Success) address = angle.Groups[1].Value;
        if (!EmailPattern().IsMatch(address) || address.Length > 254 || address.EndsWith(".invalid", StringComparison.OrdinalIgnoreCase)) return "";
        var name = Regex.Replace(Text(message, "name").ReplaceLineEndings(" ").Replace("<", "").Replace(">", ""), @"\s+", " ").Trim();
        var target = name.Length > 0 ? $"{name} <{address}>" : address;
        return "mailto:" + Uri.EscapeDataString(target).Replace("%40", "@", StringComparison.OrdinalIgnoreCase);
    }

    private static string MapUri(JsonElement message)
    {
        if (!message.TryGetProperty("kontakt", out var contact) || contact.ValueKind != JsonValueKind.Object) return "";
        var country = Text(message, "land").Trim();
        var google = Text(message, "dienst") != "openstreetmap";
        var route = message.TryGetProperty("route", out var routeNode) && routeNode.ValueKind == JsonValueKind.True;
        string destination;
        if (contact.TryGetProperty("position", out _))
        {
            country = "";
            var point = PlaceMapPoint.Read(contact, Text(message, "dienst"));
            if (point is null) return "";
            destination = point.Destination;
            if (!route && !google) return point.Marker;
        }
        else
        {
            var street = PropertyText(contact, "strasse"); var city = $"{PropertyText(contact, "plz")} {PropertyText(contact, "ort")}".Trim();
            destination = string.Join(", ", new[] { street, city, country }.Where(value => value.Length > 0).Distinct(StringComparer.OrdinalIgnoreCase));
            if (destination.Length == 0) return "";
        }
        if (!route) return google
            ? "https://www.google.com/maps/search/?api=1&query=" + Uri.EscapeDataString(destination)
            : "https://www.openstreetmap.org/search?query=" + Uri.EscapeDataString(destination);
        var origin = SenderAddress(Text(message, "absender"), country);
        if (origin.Length == 0) return "";
        return google
            ? $"https://www.google.com/maps/dir/?api=1&destination={Uri.EscapeDataString(destination)}&origin={Uri.EscapeDataString(origin)}"
            : $"https://www.openstreetmap.org/directions?from={Uri.EscapeDataString(origin)}&to={Uri.EscapeDataString(destination)}";
    }

    private static string SocialUri(JsonElement message)
    {
        var value = Text(message, "wert").Trim();
        var service = Text(message, "dienst").Trim().ToLowerInvariant() switch { "telefon" => "phone", "twitter" => "x", "likedin" => "linkedin", var other => other };
        var action = Text(message, "aktionArt"); var actionTarget = Text(message, "aktionZiel");
        if (action == "program") return "";
        if (action == "website")
        {
            var replaced = actionTarget.Replace("{wert}", Uri.EscapeDataString(value)).Replace("{ziel}", Uri.EscapeDataString(value));
            return IsAllowedHttpsTarget(replaced) ? replaced : "";
        }
        if (service is "whatsapp" or "signal" or "sms" or "phone" or "teams-call")
        {
            var phoneUri = PhoneUri.Build(service, value, Text(message, "land"),
                NativeMethods.HasUriScheme("msteams"));
            if (phoneUri.Length == 0) return "";
            var phone = phoneUri.StartsWith("tel:", StringComparison.Ordinal) ? phoneUri[4..] : "";
            if (service == "teams-call") return phoneUri;
            return service switch { "whatsapp" => "https://wa.me/" + phone.TrimStart('+'), "signal" => "https://signal.me/#p/" + phone,
                "sms" => "sms:" + phone, _ => phoneUri };
        }
        var clean = value.Trim().TrimStart('@');
        return service switch
        {
            "threema" => "https://web.threema.ch/", "facebook" => Profile("https://www.facebook.com/", clean),
            "instagram" => Profile("https://www.instagram.com/", clean), "teams" => "https://teams.microsoft.com/l/chat/0/0?users=" + Uri.EscapeDataString(value),
            "snapchat" => Profile("https://www.snapchat.com/add/", clean), "tiktok" => Profile("https://www.tiktok.com/@", clean),
            "youtube" => Profile("https://www.youtube.com/@", clean), "telegram" => Profile("https://t.me/", clean),
            "x" => Profile("https://x.com/", clean), "linkedin" => Profile("https://www.linkedin.com/in/", clean),
            "reddit" => Profile("https://www.reddit.com/user/", clean), "custom" when IsAllowedHttpsTarget(value) => value,
            _ => ""
        };
    }

    private static bool IsAllowedWebTarget(string target) =>
        Uri.TryCreate(target, UriKind.Absolute, out var uri) &&
            (uri.Scheme == Uri.UriSchemeHttps || uri.Scheme == Uri.UriSchemeHttp);

    private static bool IsAllowedHttpsTarget(string target) => Uri.TryCreate(target, UriKind.Absolute, out var uri) &&
        uri.Scheme == Uri.UriSchemeHttps && uri.Host.Length > 0 && string.IsNullOrEmpty(uri.UserInfo);
    internal static bool IsAllowedManualUrl(string target, string version) =>
        VersionPattern().IsMatch(version) && IsAllowedPackageUrl(target,
            $"Magnolie-Organizer-Windows-{version}-Setup-x64", ".exe") &&
        Uri.TryCreate(target, UriKind.Absolute, out var uri) &&
        Path.GetFileName(uri.AbsolutePath) == $"Magnolie-Organizer-Windows-{version}-Setup-x64.exe";
    private static bool IsAllowedPackageUrl(string target, string prefix, string suffix) => Uri.TryCreate(target, UriKind.Absolute, out var uri) &&
        uri.Scheme == Uri.UriSchemeHttps && uri.Host.Equals("gitlab.com", StringComparison.OrdinalIgnoreCase) && string.IsNullOrEmpty(uri.Query) &&
        string.IsNullOrEmpty(uri.Fragment) && string.IsNullOrEmpty(uri.UserInfo) &&
        uri.AbsolutePath.StartsWith("/maik3531/mint-forgs/-/raw/main/Magnolie-Organitzer/" + prefix, StringComparison.Ordinal) && uri.AbsolutePath.EndsWith(suffix, StringComparison.Ordinal);
    private static string Profile(string prefix, string value) => value.Length > 0 ? prefix + Uri.EscapeDataString(value) : "";
    private static string SenderAddress(string sender, string country)
    {
        var lines = sender.ReplaceLineEndings("\n").Split('\n', StringSplitOptions.RemoveEmptyEntries | StringSplitOptions.TrimEntries);
        var useful = lines.Where(line => line.Any(char.IsDigit)).Take(2).ToList(); if (country.Length > 0) useful.Add(country);
        return string.Join(", ", useful);
    }
    private static int CompareVersions(string left, string right)
    {
        var a = Regex.Matches(left.TrimStart('v', 'V'), @"\d+").Select(match => int.Parse(match.Value, CultureInfo.InvariantCulture)).ToArray();
        var b = Regex.Matches(right.TrimStart('v', 'V'), @"\d+").Select(match => int.Parse(match.Value, CultureInfo.InvariantCulture)).ToArray();
        for (var index = 0; index < Math.Max(a.Length, b.Length); index++) { var result = (index < a.Length ? a[index] : 0).CompareTo(index < b.Length ? b[index] : 0); if (result != 0) return result; }
        return 0;
    }

    [GeneratedRegex(@"^[^\s<>,;:@]+@[^\s<>,;:@]+\.[^\s<>,;:@]+$", RegexOptions.CultureInvariant)] private static partial Regex EmailPattern();
    [GeneratedRegex(@"^[vV]?\d+(?:\.\d+)*(?:-\d+)?$", RegexOptions.CultureInvariant)] private static partial Regex VersionPattern();
    [GeneratedRegex(@"^[0-9a-f]{64}$", RegexOptions.CultureInvariant)] private static partial Regex ShaPattern();

    private static string Text(JsonElement element, string name) =>
        element.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.String
            ? value.GetString() ?? "" : "";

    private static int Integer(JsonElement element, string name) =>
            element.TryGetProperty(name, out var value) && value.TryGetInt32(out var number) ? number : 0;

    private static bool Boolean(JsonElement element, string name) =>
        element.TryGetProperty(name, out var value) && value.ValueKind == JsonValueKind.True;

    private static int Port(JsonElement element, string name)
    {
        if (!element.TryGetProperty(name, out var value)) return 8737;
        if (value.ValueKind == JsonValueKind.Number && value.TryGetInt32(out var number) && number is >= 1 and <= 65535) return number;
        if (value.ValueKind == JsonValueKind.String && int.TryParse(value.GetString(), out number) && number is >= 1 and <= 65535) return number;
        throw new ArgumentException(T("The port must be between 1 and 65535."));
    }

    private sealed record HolidayRegion(string Code, string Name);
}
