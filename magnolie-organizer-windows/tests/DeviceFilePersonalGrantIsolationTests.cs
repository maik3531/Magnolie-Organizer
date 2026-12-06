using System.Security.Cryptography;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows.Tests;

// Refs #924: exercise the original encrypted reader, not just its JSON comparer.
// Portable cases establish actual Hello/ACK receipts. Windows cases additionally
// persist and match the native media choice through the unchanged DPAPI boundary.
internal static class DeviceFilePersonalGrantIsolationTests
{
    internal static readonly string[] PersonalGrants =
        ["personal_notes_sync", "personal_tasks_sync", "personal_deletions_sync"];

    private static JsonObject Message(string kind, JsonObject body)
    {
        var now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        return new() { ["type"] = "message", ["v"] = 1, ["message_id"] = Guid.NewGuid().ToString("D"),
            ["kind"] = kind, ["created_ms"] = now, ["expires_ms"] = now + 60_000, ["body"] = body.DeepClone() };
    }

    private static JsonObject Ack(JsonObject frame, string status = "accepted", string error = "none") => new()
    {
        ["type"] = "ack", ["message_id"] = frame["message_id"]!.DeepClone(), ["status"] = status, ["error"] = error
    };

    private static JsonObject Hello()
    {
        var frame = Message("media_support.hello", new JsonObject { ["format"] = 1, ["feature"] = "shared_settings" });
        frame["expires_ms"] = TelefonProtocolContract.Integer(frame["created_ms"]) + 10_000;
        return frame;
    }

    // The production secure writer still owns encryption, output, Dispose-on-
    // failure and reader cleanup. The decorator injects one failed physical write.
    private sealed class WriteFaultStream(Stream inner) : Stream
    {
        internal bool FailNextWrite;
        internal int FailedWrites;
        internal Action? BeforeWrite;
        public override bool CanRead => inner.CanRead;
        public override bool CanWrite => inner.CanWrite;
        public override bool CanSeek => false;
        public override long Length => throw new NotSupportedException();
        public override long Position { get => throw new NotSupportedException(); set => throw new NotSupportedException(); }
        public override void Flush() => inner.Flush();
        public override Task FlushAsync(CancellationToken cancellationToken) => inner.FlushAsync(cancellationToken);
        public override int Read(byte[] buffer, int offset, int count) => inner.Read(buffer, offset, count);
        public override ValueTask<int> ReadAsync(Memory<byte> buffer, CancellationToken cancellationToken = default) => inner.ReadAsync(buffer, cancellationToken);
        public override void Write(byte[] buffer, int offset, int count) { Check(); inner.Write(buffer, offset, count); }
        public override ValueTask WriteAsync(ReadOnlyMemory<byte> buffer, CancellationToken cancellationToken = default)
        { Check(); return inner.WriteAsync(buffer, cancellationToken); }
        private void Check()
        {
            BeforeWrite?.Invoke();
            if (!FailNextWrite) return;
            FailNextWrite = false; FailedWrites++;
            throw new IOException("Synthetic original-reader secure ACK write failure (#924)");
        }
        public override long Seek(long offset, SeekOrigin origin) => throw new NotSupportedException();
        public override void SetLength(long value) => throw new NotSupportedException();
        protected override void Dispose(bool disposing) { if (disposing) inner.Dispose(); base.Dispose(disposing); }
    }

    private sealed class Fixture : IAsyncDisposable
    {
        internal readonly PhoneCameraParentTests.Fixture Native;
        internal readonly WriteFaultStream Output;
        internal TelefonConnection Connection => Native.Connection;
        internal TelefonStore Store => Native.Store;
        internal readonly Task Reader;
        internal readonly JsonObject Capabilities;
        internal JsonObject Grants;
        internal JsonObject InitialGrantFrame = null!;
        internal JsonObject HelloReply = null!;
        internal JsonObject? Selection;
        internal Func<bool>? OriginalImport;
        internal Func<Task>? BeforeAck;
        internal bool RejectMetadata, IgnoreMetadata;
        private long sent, received;

        internal Fixture(string? initialGrant = null, bool initialValue = false)
        {
            WriteFaultStream? output = null;
            Native = new(filePairingEpoch: new string('a', 64), receive: Publish,
                lifetime: TimeSpan.FromSeconds(20), transportDecorator: stream => output = new(stream));
            Output = output!;
            Store.SavePeers([Native.Peer]); Store.Enabled = true;
            Store.SetPersonalSettings(Native.Peer.Id, ownDevice: true, remoteOwnDevice: true);
            Connection.NativeMediaSupportChecked = true;
            Capabilities = TelefonProtocolContract.DesktopCapabilities();
            Capabilities["items"]!["device_status"]!["versions"] = new JsonArray(1, 21, 22);
            Grants = TelefonProtocolContract.DesktopGrants();
            if (initialGrant is not null) Grants[initialGrant] = initialValue;
            Reader = Connection.RunAsync();
        }

        private async Task<TelefonAck?> Publish(TelefonStore store, TelefonPeer peer, JsonObject message)
        {
            if (!RejectMetadata && !IgnoreMetadata)
            {
                var body = message["body"]!.AsObject();
                switch (message["kind"]!.GetValue<string>())
                {
                    case "capabilities.update": store.UpdatePeerProtocol(peer.Id, TelefonProtocolContract.Integer(body["revision"]), body["items"]!.AsObject(), 0, null); break;
                    case "grants.update": store.UpdatePeerProtocol(peer.Id, 0, null, TelefonProtocolContract.Integer(body["revision"]), body["grants"]!.AsObject()); break;
                    case "personal_sync.settings": store.SetPersonalSettings(peer.Id, remoteOwnDevice: body["own_device"]!.GetValue<bool>()); break;
                    default: throw new InvalidOperationException("Unexpected ordinary dispatch in media-isolation fixture.");
                }
            }
            if (BeforeAck is not null) await BeforeAck();
            return RejectMetadata ? new(message["message_id"]!.GetValue<string>(), "rejected", "not_granted") : null;
        }

        internal Task Send(JsonObject frame) => Native.Send(frame, sent++);
        internal Task<JsonObject> Read() => Native.Read(received++, 65_536);

        internal async Task Exchange(JsonObject frame, string status = "accepted", string error = "none")
        {
            await Send(frame);
            var response = await Read();
            while (response["kind"]?.GetValue<string>() is SharedSyncSettings.Kind or PersonalSyncContract.DesktopFeaturesKind or TimeSyncContract.Settings)
            {
                await Send(Ack(response)); response = await Read();
            }
            TestAssert.That(JsonNode.DeepEquals(Ack(frame, status, error), response),
                $"Wrong encrypted {frame["kind"]} receipt: {response}");
        }

        internal async Task Barrier()
        {
            var ping = new JsonObject { ["type"] = "ping", ["ping_id"] = Guid.NewGuid().ToString("D"),
                ["sent_ms"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() };
            await Send(ping); ping["type"] = "pong";
            TestAssert.That(JsonNode.DeepEquals(ping, await Read()), "Original authenticated reader did not complete its heartbeat barrier.");
        }

        internal async Task Seed(bool nativeSelection = false)
        {
            await Exchange(Message("capabilities.update", Capabilities));
            InitialGrantFrame = GrantFrame(1);
            await Exchange(InitialGrantFrame);
            await Exchange(Message("personal_sync.settings", new JsonObject { ["format"] = 1, ["own_device"] = true }));
            var hello = Hello(); await Send(hello);
            HelloReply = await Read();
            TestAssert.That(HelloReply["kind"]?.GetValue<string>() == "media_support.hello" &&
                JsonNode.DeepEquals(HelloReply["body"], hello["body"]) && !Connection.NativeMediaSupportEstablished &&
                JsonNode.DeepEquals(Ack(hello), await Read()), "Media support did not wait for both actual Hello acknowledgements.");
            await Send(Ack(HelloReply)); await Barrier();
            TestAssert.That(Connection.NativeMediaSupportEstablished && Connection.OriginalMediaReceiveSelected &&
                !Connection.MediaSharedControlsReady && !Store.HasNativeMediaSharedSettings(Native.Peer.Id),
                "Original reader was not independently negotiated, or portable setup fabricated a native choice.");
            if (!nativeSelection) return;
            if (!OperatingSystem.IsWindows()) throw new PlatformNotSupportedException("Native media selection requires unchanged Windows DPAPI.");
            var local = Store.LoadOrCreateIdentity(); CryptographicOperations.ZeroMemory(local.PrivateKey);
            File.WriteAllText(Native.Paths.TelefonStorageKey, Convert.ToBase64String(ProtectedData.Protect(
                new byte[32], "magnolie-phone-storage-v1"u8.ToArray(), DataProtectionScope.CurrentUser)));
            var selected = MediaSyncSettings.Create(Native.Peer.Id);
            selected = MediaSyncSettings.Change(selected, Native.Peer.Id, local.Id, "enabled", JsonValue.Create(true)!);
            selected = MediaSyncSettings.Change(selected, Native.Peer.Id, local.Id, "direction", JsonValue.Create("phone_to_pc")!);
            selected = MediaSyncSettings.Change(selected, Native.Peer.Id, local.Id, "videos_enabled", JsonValue.Create(true)!);
            await Exchange(Message(MediaSyncSettings.Kind, selected));
            var echo = await Read();
            TestAssert.That(echo["kind"]?.GetValue<string>() == MediaSyncSettings.Kind, "Native selection did not produce its protected echo.");
            await Send(Ack(echo)); await Barrier();
            TestAssert.That(!Connection.PrivateMediaSettingsMatched, "One-sided selection ACK fabricated matching.");
            await Exchange(Message(MediaSyncSettings.Kind, echo["body"]!.AsObject())); await Barrier();
            Selection = Store.ReadNativeMediaSharedSettings(Native.Peer.Id, Native.Peer.PublicKey)!.DeepClone().AsObject();
            OriginalImport = Connection.CapturePrivateMediaPhoneImport(Selection);
            AssertCurrent("native setup");
        }

        internal JsonObject GrantFrame(long revision) => Message("grants.update", new JsonObject { ["revision"] = revision, ["grants"] = Grants.DeepClone() });

        internal void AssertCurrent(string context)
        {
            TestAssert.That(Connection.NativeMediaSupportEstablished && Connection.FileMetadataReady(videos: true),
                "Original WLAN media support retired after " + context);
            if (Selection is null) return;
            TestAssert.That(Connection.PrivateMediaSettingsMatched && OriginalImport?.Invoke() == true &&
                JsonNode.DeepEquals(Selection, Store.ReadNativeMediaSharedSettings(Native.Peer.Id, Native.Peer.PublicKey)),
                "Original matched selection or captured reader changed after " + context);
        }

        internal void AssertRetired(string context)
        {
            TestAssert.That(!Connection.NativeMediaSupportEstablished && !Connection.PrivateMediaSettingsMatched &&
                OriginalImport?.Invoke() != true, "Revoked original reader remained authoritative: " + context);
        }

        internal async Task ObserveBeforeAck(JsonObject frame, bool current)
        {
            var reached = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
            var release = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
            BeforeAck = async () => { reached.TrySetResult(); await release.Task.WaitAsync(TimeSpan.FromSeconds(5)); };
            var exchange = Exchange(frame);
            try
            {
                await reached.Task.WaitAsync(TimeSpan.FromSeconds(5));
                if (current) AssertCurrent("durable update before its new secure ACK");
                else AssertRetired("changed authority before its secure ACK");
            }
            finally { BeforeAck = null; release.TrySetResult(); await exchange; }
            await Barrier();
        }

        public async ValueTask DisposeAsync()
        {
            Connection.Dispose();
            try
            {
                try { await Reader.WaitAsync(TimeSpan.FromSeconds(5)); }
                catch (Exception error) when (error is IOException or OperationCanceledException or ObjectDisposedException) { }
            }
            finally { Native.Dispose(); }
        }
    }

    internal static async Task PersonalAsync(string grant, bool enabled, bool nativeSelection = false)
    {
        await using var f = new Fixture(grant, !enabled);
        await f.Seed(nativeSelection);
        var localGrants = f.Store.LocalGrants().DeepClone();
        f.Grants[grant] = enabled;
        var update = f.GrantFrame(2);
        await f.ObserveBeforeAck(update, current: true);
        f.AssertCurrent(grant + "=" + enabled);
        var saved = f.Store.LoadPeers().Single();
        TestAssert.That(saved.GrantRevision == 2 && JsonNode.DeepEquals(saved.Grants, f.Grants) &&
            f.Store.ReceivedMatches(f.Native.Peer.Id, update) && JsonNode.DeepEquals(localGrants, f.Store.LocalGrants()) &&
            !f.Native.HasUnexpectedFrame, "Personal update lost exact durable grants/receipt, altered local rights or renegotiated media.");
    }

    internal static async Task EquivalentRenewalAsync()
    {
        await using var f = new Fixture(); await f.Seed();
        await f.ObserveBeforeAck(f.GrantFrame(2), current: true);
        var caps = f.Capabilities.DeepClone().AsObject(); caps["revision"] = 2;
        await f.ObserveBeforeAck(Message("capabilities.update", caps), current: true);
        f.AssertCurrent("equivalent monotone metadata renewal");
    }

    internal static async Task OtherGrantsAsync()
    {
        foreach (var grant in TelefonProtocolContract.GrantNames.Except(PersonalGrants))
        {
            await using var f = new Fixture(); await f.Seed();
            f.Grants[grant] = !f.Grants[grant]!.GetValue<bool>();
            await f.ObserveBeforeAck(f.GrantFrame(2), current: false);
            f.AssertRetired(grant);
            await f.Send(Ack(f.HelloReply)); await f.Send(Hello()); await f.Barrier();
            f.AssertRetired("late Hello ACK after " + grant);
        }
    }

    internal static async Task CapabilityAndOwnDeviceAsync()
    {
        foreach (var change in new[] { "video", "personal-capability", "own-device" })
        {
            await using var f = new Fixture(); await f.Seed();
            var body = f.Capabilities.DeepClone().AsObject(); body["revision"] = 2;
            if (change == "video") body["items"]!["device_status"]!["versions"] = new JsonArray(1, 21);
            if (change == "personal-capability") body["items"]!["personal_notes_sync"]!["versions"] = new JsonArray(1);
            var frame = change == "own-device"
                ? Message("personal_sync.settings", new JsonObject { ["format"] = 1, ["own_device"] = false })
                : Message("capabilities.update", body);
            await f.ObserveBeforeAck(frame, current: false); f.AssertRetired(change);
        }
    }

    internal static async Task InvalidPersonalSchemaAsync()
    {
        foreach (var malformed in new[] { "missing", "string", "null", "additional" })
        {
            await using var f = new Fixture(); await f.Seed();
            if (malformed == "missing") f.Grants.Remove("personal_notes_sync");
            if (malformed == "string") f.Grants["personal_notes_sync"] = "true";
            if (malformed == "null") f.Grants["personal_notes_sync"] = null;
            if (malformed == "additional") f.Grants["personal_unknown_sync"] = false;
            var beforeWrites = 0;
            f.Output.BeforeWrite = () =>
            {
                beforeWrites++;
                f.AssertRetired("malformed grant before rejected secure ACK: " + malformed);
            };
            await f.Exchange(f.GrantFrame(2), "rejected", "invalid_schema");
            f.Output.BeforeWrite = null;
            TestAssert.That(beforeWrites > 0, "Invalid schema did not exercise the actual secure ACK writer.");
            await f.Barrier();
            f.AssertRetired("malformed grant " + malformed);
            TestAssert.That(f.Store.LoadPeers().Single().GrantRevision == 1, "Invalid schema changed durable revision.");
        }
    }

    internal static async Task ReplayAndRevisionAsync()
    {
        foreach (var scenario in new[] { "same", "older", "duplicate" })
        {
            await using var f = new Fixture(); await f.Seed();
            await f.Exchange(f.GrantFrame(2)); await f.Barrier(); f.AssertCurrent("refresh before replay");
            var frame = scenario == "duplicate" ? f.InitialGrantFrame : f.GrantFrame(scenario == "same" ? 2 : 1);
            await f.Exchange(frame, scenario == "duplicate" ? "duplicate" : "rejected",
                scenario == "duplicate" ? "none" : "invalid_schema"); await f.Barrier();
            f.AssertRetired(scenario + " revision");
            await f.Exchange(f.GrantFrame(3)); await f.Send(Ack(f.HelloReply)); await f.Send(Hello()); await f.Barrier();
            f.AssertRetired("new ordinary ACK cannot undo reader retirement");
        }
    }

    internal static async Task RejectedAndUncommittedAsync()
    {
        foreach (var rejected in new[] { true, false })
        {
            await using var f = new Fixture(); await f.Seed();
            f.RejectMetadata = rejected; f.IgnoreMetadata = !rejected;
            f.Grants["personal_notes_sync"] = true;
            await f.Exchange(f.GrantFrame(2), rejected ? "rejected" : "accepted", rejected ? "not_granted" : "none");
            await f.Barrier(); f.AssertRetired(rejected ? "rejected callback" : "ACK without matching durable grants");
            TestAssert.That(f.Store.LoadPeers().Single().GrantRevision == 1, "Rejected/uncommitted callback changed metadata.");
        }
    }

    internal static async Task AckWriteFailureAsync(bool nativeSelection = false)
    {
        await using var f = new Fixture(); await f.Seed(nativeSelection);
        f.Grants["personal_notes_sync"] = true;
        var update = f.GrantFrame(2);
        f.BeforeAck = () => { f.Output.FailNextWrite = true; return Task.CompletedTask; };
        await f.Send(update);
        var failed = false;
        try { await f.Reader.WaitAsync(TimeSpan.FromSeconds(5)); }
        catch (IOException error) when (error.Message.Contains("#924", StringComparison.Ordinal)) { failed = true; }
        TestAssert.That(failed && f.Output.FailedWrites == 1 && f.Store.LoadPeers().Single().GrantRevision == 2,
            "The test did not fail actual secure output after durable metadata commit.");
        f.AssertRetired("secure ACK output failure and original reader cleanup");
    }

    internal static async Task DurableIdentityAsync()
    {
        foreach (var change in new[] { "pairing", "key", "unpaired", "disabled", "restore" })
        {
            await using var f = new Fixture(); await f.Seed();
            var before = f.Store.LoadPeers().Single();
            if (change == "pairing") f.Store.SavePeers([before with { FilePairingEpoch = new string('b', 64) }]);
            if (change == "key") f.Store.SavePeers([before with { PublicKey = Enumerable.Repeat((byte)19, 32).ToArray() }]);
            if (change == "unpaired") f.Store.SavePeers([before with { State = "pair_commit_pending" }]);
            if (change == "disabled") f.Store.Enabled = false;
            if (change == "restore") f.Store.BeginRestore();
            f.AssertRetired(change);
            if (change == "restore") f.Store.CompleteRestore(Guid.NewGuid().ToString("D"));
            f.Store.SavePeers([before]); f.Store.Enabled = true;
            f.AssertRetired("restored old durable state after " + change);
        }
    }

    internal static async Task NativeMediaOffAsync()
    {
        await using var f = new Fixture(); await f.Seed(nativeSelection: true);
        var local = f.Store.ReadFileIdentity();
        var off = MediaSyncSettings.Change(f.Selection!, f.Native.Peer.Id, local.DeviceId, "enabled", JsonValue.Create(false)!);
        await f.Exchange(Message(MediaSyncSettings.Kind, off));
        var echo = await f.Read();
        TestAssert.That(echo["kind"]?.GetValue<string>() == MediaSyncSettings.Kind, "Media OFF did not emit its new settings receipt.");
        await f.Send(Ack(echo)); await f.Exchange(Message(MediaSyncSettings.Kind, echo["body"]!.AsObject())); await f.Barrier();
        var saved = f.Store.ReadNativeMediaSharedSettings(f.Native.Peer.Id, f.Native.Peer.PublicKey)!;
        TestAssert.That(f.Connection.NativeMediaSupportEstablished && f.Connection.PrivateMediaSettingsMatched &&
            f.OriginalImport?.Invoke() == false && f.Connection.CapturePrivateMediaPhoneImport(saved) is null &&
            MediaSyncSettings.Effective(saved)["enabled"]!.GetValue<bool>() == false,
            "Genuine media OFF failed to revoke the old reader's captured import authority.");
    }
}
