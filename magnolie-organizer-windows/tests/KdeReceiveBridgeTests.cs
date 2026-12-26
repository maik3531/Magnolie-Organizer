using System.Text.Json;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

// Compile the ACTUAL receive bridge partial. Only WinForms' modal boundary,
// the existing command scheduler and service facade are supplied by this host.
// Actual TLS/staging/publication have separate real-backend integration tests.
namespace MagnolieOrganizer.Windows
{
    internal static class NativeMethods
    {
        internal static bool FailDownloads;
        internal static string UserDownloadsPath() => FailDownloads ? throw new IOException("Downloads fixture") : "C:\\Native-Downloads-Fixture";
    }
    internal static class Clipboard
    {
        internal static string Value = "original fixture clipboard";
        internal static void SetText(string value) => Value = value;
        internal static void Clear() => Value = "";
    }
    internal enum DialogResult { OK, Cancel }
    internal sealed class FolderBrowserDialog : IDisposable
    {
        public string Description { get; set; } = "";
        public bool UseDescriptionForTitle { get; set; }
        public bool ShowNewFolderButton { get; set; }
        public string SelectedPath { get; set; } = "C:\\Owned-Fixture";
        internal static int Shown;
        internal static Action? OnShow;
        internal static DialogResult Result = DialogResult.OK;
        public DialogResult ShowDialog(KdeReceiveBridgeForm form) { Shown++; OnShow?.Invoke(); return Result; }
        public void Dispose() { }
    }
    internal sealed class KdeReceiveBridgeForm
    {
        internal readonly List<(string Function, object Payload)> Sent = [];
        internal Task SendAsync(string function, object payload) { Sent.Add((function, payload)); return Task.CompletedTask; }
        internal void ShowTelefonNotification(string title, string text) { }
    }
    internal sealed class KdeReceiveBridgeService
    {
        internal KdeFileReceiveProposal? Proposal;
        internal KdeClipboardReceiveProposal? ClipboardProposal;
        internal readonly List<(bool Enabled, string Device, bool Automatic, Func<bool>? Permission)> ClipboardConfigurations = [];
        internal readonly List<(bool Enabled, string Device, string Directory, Func<bool>? Permission)> Configurations = [];
        internal readonly List<(string Id, string Directory)> Accepted = [];
        internal readonly List<string> Rejected = [];
        internal bool FailText, FailFileDisable;
        internal void ConfigureFileReceive(bool enabled, string device, string directory, Func<bool>? permission = null)
        {
            if (!enabled && FailFileDisable) throw new IOException("file disable fixture");
            if (enabled && permission?.Invoke() != true) throw new InvalidOperationException("file owner fixture");
            if (enabled && directory == "invalid-target") throw new InvalidDataException("incoming_destination_must_exist");
            Configurations.Add((enabled, device, directory, permission));
            Proposal = null;
        }
        internal string[] PendingFileReceiveIds() => Proposal is { } pending ? [pending.Id] : [];
        internal KdeFileReceiveProposal? CurrentFileReceiveProposal(string id) => Proposal?.Id == id ? Proposal : null;
        internal void ConfigureClipboardReceive(bool enabled, string device, bool automatic, Func<bool>? permission = null)
        {
            if (enabled && permission?.Invoke() != true) throw new InvalidOperationException("clipboard owner fixture");
            ClipboardConfigurations.Add((enabled, device, automatic, permission));
            ClipboardProposal = null;
            if (enabled && FailText) throw new InvalidOperationException("after clipboard publication fixture");
        }
        internal KdeClipboardReceiveProposal? CurrentClipboardReceiveProposal(string id) => ClipboardProposal?.Id == id ? ClipboardProposal : null;
        internal string? TakeClipboardReceive(string id, bool accept)
        {
            var current = CurrentClipboardReceiveProposal(id); ClipboardProposal = null;
            return accept ? current?.Text : null;
        }
        internal Task RejectFileReceiveAsync(string id) { Rejected.Add(id); return Task.CompletedTask; }
        internal Task<JsonObject> AcceptFileReceiveAsync(string id, string directory, CancellationToken cancellation)
        { cancellation.ThrowIfCancellationRequested(); Accepted.Add((id, directory)); return Task.FromResult(new JsonObject { ["ok"] = true, ["id"] = id }); }
    }
    internal sealed partial class BridgeDispatcher
    {
        private readonly KdeReceiveBridgeForm form = new();
        private readonly KdeReceiveBridgeService kdeInstance = new();
        private KdeReceiveBridgeService kdeConnectSms => kdeInstance;
        private readonly WindowsPaths paths = new("/tmp/opencode/unused-receive-bridge-no-io");
        private readonly NativeBookOwnerScope actorBookOwner = new();
        private bool disposed = false, currentPlainTextAvailable = true, restoreInProgress = false;
        private string currentPlainText = "{}";
        private readonly Queue<Func<Task>> commands = new();
        internal BridgeDispatcher() { actorBookOwner.SetReady(true); }
        private string? NativeActorBookSource() => actorBookOwner.Current("owned-fixture", currentPlainTextAvailable && !restoreInProgress && !disposed);
        private static string Text(JsonElement value, string key) => value.TryGetProperty(key, out var child) && child.ValueKind == JsonValueKind.String ? child.GetString()! : "";
        private static bool Boolean(JsonElement value, string key) => value.TryGetProperty(key, out var child) && child.ValueKind == JsonValueKind.True;
        private static string T(string text) => text;
        private static Task SafeBackgroundAsync(Func<Task> work) => work();
        private static CancellationTokenSource NetworkDeadline(TimeSpan duration) => new(duration);
        private void QueueNetworkCommand(Func<Task> work, string owner, Func<string, Task>? onAborted = null) => commands.Enqueue(work);

        internal async Task CheckReceiveBridgeAsync()
        {
            using var document = JsonDocument.Parse("{\"einstellungen\":{\"sync\":{\"kdeEmpfang\":{\"dateien\":true,\"geraetId\":\"fixture\",\"ordner\":\"/Linux/Downloads\"}}}}");
            currentPlainText = document.RootElement.GetRawText(); ApplySavedReceiveConfiguration();
            ApplySavedReceiveConfiguration();
            Tests.TestAssert.That(kdeInstance.Configurations.Count == 1, "Unchanged book save revoked receiving by reconfiguration.");
            var permission = kdeInstance.Configurations.Single().Permission!;
            actorBookOwner.RecordSaved("owned-fixture", true, new string('a', 64));
            Tests.TestAssert.That(permission(), "An ordinary saved-book revision canceled stable-owner receive authority.");
            actorBookOwner.Invalidate();
            Tests.TestAssert.That(!permission(), "An old owner token survived lock/restore invalidation.");
            ApplySavedReceiveConfiguration();
            Tests.TestAssert.That(kdeInstance.Configurations.Count == 2 && kdeInstance.Configurations.Last().Permission!(),
                "A new native owner did not receive a separate live permission lease.");
            restoreInProgress = true; Tests.TestAssert.That(!kdeInstance.Configurations.Last().Permission!(), "Restore retained receive permission.");
            restoreInProgress = false;
            ConfigureReceive(true, "fixture", "C:\\Saved-Receive-Fixture", chooseEach: false);
            Tests.TestAssert.That(kdeInstance.Configurations.Last().Directory == "C:\\Saved-Receive-Fixture", "Saved native receive folder was ignored.");
            ConfigureReceive(true, "fixture", chooseEach: false);
            Tests.TestAssert.That(kdeInstance.Configurations.Last().Directory == NativeMethods.UserDownloadsPath(), "Default receive folder was guessed instead of using native Downloads.");
            ConfigureReceive(true, "fixture", "C:\\Saved-Receive-Fixture", chooseEach: true);
            Tests.TestAssert.That(kdeInstance.Configurations.Last().Directory == "", "Per-file choice retained a fixed receive destination.");
            async Task Send(string command, string id, bool accept = true)
            {
                using var input = JsonDocument.Parse(JsonSerializer.Serialize(new { cmd = command, id, accept, directory = "C:\\Injected" }));
                await KdeReceiveAsync(input.RootElement);
            }
            var id = new string('a', 32);
            kdeInstance.Proposal = new(id, "fixture", [new("first.txt", 1), new("second.txt", 2)], 3, DateTimeOffset.UtcNow.AddMinutes(5), false);
            FolderBrowserDialog.Shown = 0; FolderBrowserDialog.Result = DialogResult.OK; FolderBrowserDialog.OnShow = null;
            await PresentPendingKdeFileOffersAsync();
            var replay = form.Sent.Single();
            var replayPayload = JsonSerializer.SerializeToElement(replay.Payload);
            Tests.TestAssert.That(replay.Function == "App.kdeEmpfangAngebot" &&
                replayPayload.GetProperty("id").GetString() == id && replayPayload.GetProperty("files").GetArrayLength() == 2 &&
                FolderBrowserDialog.Shown == 0 && kdeInstance.Accepted.Count == 0,
                "Restoring from the tray did not re-present the full offer for explicit review.");
            form.Sent.Clear();
            restoreInProgress = true;
            await PresentPendingKdeFileOffersAsync();
            Tests.TestAssert.That(form.Sent.Count == 0, "Restoring a book re-presented an unauthorized receive offer.");
            restoreInProgress = false;
            await Send("kde_receive_ziel_waehlen", "not-an-id");
            await Send("kde_receive_ziel_waehlen", new string('b', 32));
            Tests.TestAssert.That(FolderBrowserDialog.Shown == 0, "Invalid/expired IDs opened a destination picker.");
            await Send("kde_receive_decide", id);
            await Send("kde_receive_ziel_waehlen", id);
            Tests.TestAssert.That(FolderBrowserDialog.Shown == 1 && kdeInstance.Accepted.Count == 0 && commands.Count == 1,
                "Duplicate acceptance opened two pickers or copied in the bridge command lane.");
            await commands.Dequeue()();
            Tests.TestAssert.That(kdeInstance.Accepted.Single().Directory == "C:\\Owned-Fixture", "Caller-supplied path bypassed the native folder chooser.");
            kdeInstance.Proposal = kdeInstance.Proposal with { DestinationFixed = true };
            await Send("kde_receive_ziel_waehlen", id); await commands.Dequeue()();
            Tests.TestAssert.That(FolderBrowserDialog.Shown == 1 && kdeInstance.Accepted.Last().Directory == "",
                "Partial retry asked for another folder instead of retaining the native bound destination.");
            kdeInstance.Proposal = kdeInstance.Proposal with { DestinationFixed = false };
            FolderBrowserDialog.Result = DialogResult.Cancel;
            await Send("kde_receive_ziel_waehlen", id); await commands.Dequeue()();
            Tests.TestAssert.That(kdeInstance.Rejected.SequenceEqual([id]) && kdeInstance.Accepted.Count == 2,
                "Canceling native destination selection saved files or failed to reject the offer.");
            FolderBrowserDialog.Result = DialogResult.OK;
            FolderBrowserDialog.OnShow = () => actorBookOwner.Invalidate();
            await Send("kde_receive_ziel_waehlen", id);
            Tests.TestAssert.That(commands.Count == 0, "Owner change during the native chooser retained publication authority.");
            FolderBrowserDialog.OnShow = null;
            await Send("kde_receive_ziel_waehlen", id);
            actorBookOwner.Invalidate(); await commands.Dequeue()();
            Tests.TestAssert.That(kdeInstance.Accepted.Count == 2, "Queued acceptance survived owner revocation before IO started.");
            currentPlainTextAvailable = false;
            Tests.TestAssert.That(!kdeInstance.Configurations.Last().Permission!(), "Lock retained native receiving authority.");
        }

        // The saved-settings error path must not write a real background log.
        private static class RotatingLog
        {
            internal static int Entries;
            internal static void Append(string path, string message) => Entries++;
        }

        internal async Task CheckReceiveConsentAsync()
        {
            const string phone = "fixture", bad = "invalid-target";
            async Task Send(bool files, bool clipboard, bool automatic, string directory = "valid", string device = phone)
            {
                using var input = BridgeDispatcherContract.Parse(JsonSerializer.Serialize(new
                {
                    cmd = "kde_receive_settings", files, deviceId = device, directory,
                    chooseEach = false, clipboard, automaticClipboard = automatic
                }));
                await KdeReceiveAsync(input.RootElement);
            }
            static async Task Fails<T>(Task operation) where T : Exception
            {
                try { await operation; }
                catch (T) { return; }
                throw new InvalidOperationException("The failing receive configuration was silently accepted.");
            }
            void Save(bool clipboard, bool automatic)
            {
                currentPlainText = JsonSerializer.Serialize(new { einstellungen = new { sync = new { kdeEmpfang = new
                {
                    dateien = true, geraetId = phone, ordner = bad, ordnerBeiAnnahme = false,
                    zwischenablage = clipboard, zwischenablageAutomatisch = automatic
                } } } });
                var before = RotatingLog.Entries;
                ApplySavedReceiveConfiguration();
                Tests.TestAssert.That(RotatingLog.Entries == before + 1, "Saved invalid destination escaped or was not retried.");
            }
            var files = kdeInstance.Configurations;
            var text = kdeInstance.ClipboardConfigurations;
            await Send(true, true, true);
            var firstFile = files.Last().Permission!;
            var firstText = text.Last().Permission!;
            var offer = new KdeFileReceiveProposal(new string('e', 32), phone, [new("keep.txt", 1)], 1,
                DateTimeOffset.UtcNow.AddMinutes(5), true);
            kdeInstance.Proposal = offer;
            await Send(true, true, false);
            Tests.TestAssert.That(!firstText() && firstFile() && files.Count == 1 && kdeInstance.Proposal == offer,
                "Restricting automatic text invalidated the unchanged file offer or retained automatic authority.");
            await Send(true, true, true);
            var automatic = text.Last().Permission!;
            var pending = new KdeClipboardReceiveProposal(new string('d', 32), phone, "pending", true);
            kdeInstance.ClipboardProposal = pending;
            var textCalls = text.Count;
            await Send(true, true, true, "second");
            Save(true, true);
            Tests.TestAssert.That(text.Count == textCalls && automatic() && kdeInstance.ClipboardProposal == pending &&
                !firstFile() && !files.Last().Enabled, "An unrelated folder change or saved error reset text reception.");

            Save(true, false);
            var manual = text.Last().Permission!;
            Tests.TestAssert.That(!automatic() && manual() && !text.Last().Automatic && kdeInstance.ClipboardProposal is null,
                "An invalid saved folder prevented manual-only reception.");
            textCalls = text.Count;
            await Fails<InvalidDataException>(Send(true, true, true, bad));
            Tests.TestAssert.That(text.Count == textCalls && manual(),
                "A failed automatic upgrade replaced the manual grant.");
            Save(false, false);
            Tests.TestAssert.That(!manual() && !text.Last().Enabled, "An invalid saved folder prevented text revocation.");
            await Send(true, true, true);
            var previous = text.Last().Permission!;
            await Fails<InvalidDataException>(Send(true, false, false, bad));
            Tests.TestAssert.That(!previous() && !text.Last().Enabled, "A live invalid folder prevented text revocation.");
            await Send(true, true, true);
            previous = text.Last().Permission!;
            NativeMethods.FailDownloads = true;
            try { await Fails<IOException>(Send(true, true, false, "")); }
            finally { NativeMethods.FailDownloads = false; }
            Tests.TestAssert.That(!previous() && text.Last().Permission!() && !text.Last().Automatic,
                "Native Downloads resolution blocked an automatic-text downgrade.");

            await Send(true, true, true);
            var stable = files.Last().Permission!;
            kdeInstance.Proposal = offer;
            kdeInstance.FailText = true;
            await Fails<InvalidOperationException>(Send(true, true, false));
            Tests.TestAssert.That(stable() && kdeInstance.Proposal == offer && !text.Last().Enabled,
                "A failed downgrade kept automatic text or revoked unchanged files.");
            await Fails<InvalidOperationException>(Send(false, true, true));
            Tests.TestAssert.That(!stable() && !files.Last().Enabled && !text.Last().Enabled,
                "Text failure blocked file revocation or left a partially installed grant.");
            var failedText = text.Last(x => x.Enabled).Permission!;
            Tests.TestAssert.That(!failedText(), "A failed clipboard installation retained authority.");

            // Return to the exact earlier state after the second backend threw.
            await Send(false, false, false, "", "");
            await Fails<InvalidOperationException>(Send(true, true, true));
            var partial = files.Last(x => x.Enabled).Permission!;
            await Send(false, false, false, "", "");
            Tests.TestAssert.That(!partial() && !files.Last().Enabled && !text.Last().Enabled,
                "A previous all-off signature concealed a partial activation.");
            kdeInstance.FailText = false;
            await Send(true, true, true);
            var oldOwner = text.Last().Permission!;
            var oldFiles = files.Last().Permission!;
            actorBookOwner.Invalidate();
            await Fails<InvalidDataException>(Send(true, true, false, bad));
            Tests.TestAssert.That(!oldOwner() && !oldFiles() && !text.Last().Enabled,
                "A new owner inherited a downgrade exception.");
            await Send(true, true, true);
            var oldDevice = text.Last().Permission!;
            await Fails<InvalidDataException>(Send(true, true, false, bad, "other"));
            Tests.TestAssert.That(!oldDevice() && !text.Last().Enabled && !text.Any(x => x.Enabled && x.Device == "other"),
                "A failed cross-device update transferred manual reception.");
            await Send(true, true, true);
            var restored = files.Last().Permission!;
            var restoredText = text.Last().Permission!;
            Tests.TestAssert.That(restored() && restoredText() && !partial() && !failedText(),
                "A retry skipped fresh permissions or revived stale callbacks.");
            kdeInstance.FailFileDisable = true;
            await Fails<IOException>(Send(false, false, false, "", ""));
            Tests.TestAssert.That(!restored() && !restoredText() && !text.Last().Enabled,
                "A backend disable failure left a live permission.");
            kdeInstance.FailFileDisable = false;
            await Send(false, false, false, "", "");
            Tests.TestAssert.That(!files.Last().Enabled, "Failed file cleanup was cached as successful.");
            await Send(true, true, true);
            currentPlainText = "{";
            ApplySavedReceiveConfiguration();
            Tests.TestAssert.That(!files.Last().Enabled && !text.Last().Enabled,
                "Malformed settings left unverified permissions active.");
        }

        internal async Task CheckClipboardBridgeAsync()
        {
            ConfigureReceive(false, "fixture", clipboard: true);
            Tests.TestAssert.That(kdeInstance.ClipboardConfigurations.Single().Enabled &&
                !kdeInstance.ClipboardConfigurations.Single().Automatic, "Clipboard receive did not default to confirmation.");
            var id = new string('c', 32);
            async Task Send(string command, bool accept)
            {
                using var input = JsonDocument.Parse(JsonSerializer.Serialize(new { cmd = command, id, accept, text = "injected" }));
                await KdeReceiveAsync(input.RootElement);
            }
            kdeInstance.ClipboardProposal = new(id, "fixture", "Actual received clipboard text", false);
            await Send("kde_receive_angebot", false);
            var projection = JsonSerializer.SerializeToElement(form.Sent.Last().Payload);
            Tests.TestAssert.That(projection.GetProperty("kind").GetString() == "clipboard" &&
                projection.GetProperty("text").GetString() == kdeInstance.ClipboardProposal.Text &&
                !projection.GetProperty("automatic").GetBoolean(), "Clipboard preview did not read the actual live offer.");
            await Send("kde_receive_decide", false);
            Tests.TestAssert.That(Clipboard.Value == "original fixture clipboard", "Rejecting an offer changed the clipboard.");
            kdeInstance.ClipboardProposal = new(id, "fixture", "Actual received clipboard text", false);
            await Send("kde_receive_decide", true);
            Tests.TestAssert.That(Clipboard.Value == "Actual received clipboard text", "Native receive used a caller-supplied clipboard value.");
            kdeInstance.ClipboardProposal = new(id, "fixture", "Revoked offer", false);
            currentPlainTextAvailable = false;
            await Send("kde_receive_decide", true);
            Tests.TestAssert.That(Clipboard.Value == "Actual received clipboard text", "Locked book accepted an old clipboard offer.");
            currentPlainTextAvailable = true;
            ConfigureReceive(false, "fixture", clipboard: true, automaticClipboard: true);
            Tests.TestAssert.That(kdeInstance.ClipboardConfigurations.Last().Automatic, "Explicit automatic acceptance was lost.");
            kdeInstance.ClipboardProposal = new(id, "fixture", "", true);
            await Send("kde_receive_decide", true);
            Tests.TestAssert.That(Clipboard.Value == "", "Received empty clipboard did not clear its previous text.");
        }
    }
}

namespace MagnolieOrganizer.Windows.Tests
{
    internal static class KdeReceiveBridgeTests
    {
        private static void CheckReceiveParser()
        {
            static void Reject(string raw)
            {
                try { using var unexpected = BridgeDispatcherContract.Parse(raw); }
                catch (InvalidDataException) { return; }
                throw new InvalidOperationException("Unexpected receive envelope accepted: " + raw);
            }

            static void Check(string raw)
            {
                using var parsed = BridgeDispatcherContract.Parse(raw);
                foreach (var field in parsed.RootElement.EnumerateObject())
                {
                    var message = JsonNode.Parse(raw)!.AsObject();
                    message.Remove(field.Name);
                    Reject(message.ToJsonString());
                    if (field.Value.ValueKind == JsonValueKind.String) message[field.Name] = false;
                    else message[field.Name] = "true";
                    Reject(message.ToJsonString());
                }
                Reject(raw[..^1] + ",\"destination\":\"fixture\"}");
            }

            Check("""{"cmd":"kde_receive_settings","files":false,"deviceId":"","directory":"","chooseEach":true,"clipboard":false,"automaticClipboard":false}""");
            Check("""{"cmd":"kde_receive_settings","files":true,"deviceId":"fixture","directory":"C:\\Fixture","chooseEach":false,"clipboard":true,"automaticClipboard":true}""");
            Check("""{"cmd":"kde_receive_directory","requestId":"01234567-89ab-4cde-8123-456789abcdef","directory":""}""");
            Check("""{"cmd":"kde_receive_angebot","id":"0123456789abcdef0123456789abcdef"}""");
            Check("""{"cmd":"kde_receive_decide","id":"0123456789abcdef0123456789abcdef","accept":false}""");
            Check("""{"cmd":"kde_receive_decide","id":"0123456789abcdef0123456789abcdef","accept":true}""");
            Check("""{"cmd":"kde_receive_ziel_waehlen","id":"0123456789abcdef0123456789abcdef","accept":true}""");
            Reject("""{"cmd":"kde_receive_ziel_waehlen","id":"0123456789abcdef0123456789abcdef","accept":false}""");
            Reject("""{"cmd":"kde_receive_ziel_waehlen","id":"0123456789abcdef0123456789abcdef","accept":true,"directory":"C:\\Fixture"}""");
            Reject("""{"cmd":"kde_receive_decide","id":"0123456789abcdef0123456789abcdef","accept":false,"accept":true}""");
            Reject("""{"cmd":"kde_receive_unknown","id":"0123456789abcdef0123456789abcdef"}""");
        }

        internal static async Task RunAsync()
        {
            CheckReceiveParser();
            await new BridgeDispatcher().CheckReceiveBridgeAsync();
            await new BridgeDispatcher().CheckClipboardBridgeAsync();
            await new BridgeDispatcher().CheckReceiveConsentAsync();
        }
    }
}
