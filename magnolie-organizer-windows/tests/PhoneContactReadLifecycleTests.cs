using System.Reflection;
using System.Security.Cryptography;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class PhoneContactReadLifecycleTests
{
    // Diagnostic negative control: deliberately bypass the fixture gate at the
    // completed readiness check. This is not a native Windows product crash.
    internal static async Task UnfencedSwitchDiagnosticAsync()
    {
        using var fixture = new Fixture();
        await fixture.InitializeAsync();
        var id = fixture.QueueSettings();
        var queued = fixture.Store.OutboxMessage(fixture.Peer.Id, id);
        var reached = false;
        fixture.Connection.SharedSettingsSendBindingCheckpoint = () =>
        {
            TestAssert.That(fixture.Store.NotePolicyGate.CurrentCount == 0,
                "Diagnostic callback did not run inside the actual sender gate.");
            reached = true;
            fixture.Store.SavePeers([fixture.Peer with { State = "pair_commit_pending" }]);
        };
        var rejected = false;
        try { await fixture.Connection.PumpOutboxNowAsync().WaitAsync(fixture.Cancellation); }
        catch (InvalidOperationException failure) when (failure.Message == "shared_settings_peer_changed")
        { rejected = true; }
        TestAssert.That(reached && rejected, "The unfenced fixture switch did not reproduce the exact binding failure.");
        TestAssert.That(fixture.Wire.Length == 0 && JsonNode.DeepEquals(queued, fixture.Store.OutboxMessage(fixture.Peer.Id, id)),
            "The failed binding check wrote bytes or consumed the queued settings.");
        TestAssert.That(fixture.Store.Due(fixture.Peer.Id, Now()).Single(item => item.Id == id).Attempts == 0,
            "The failed binding check consumed a send attempt.");
    }

    internal static async Task SerializedSwitchAsync()
    {
        using var fixture = new Fixture();
        await fixture.InitializeAsync();
        var id = fixture.QueueSettings();
        var queued = fixture.Store.OutboxMessage(fixture.Peer.Id, id);
        Task? mutation = null;
        fixture.Connection.SharedSettingsSendBindingCheckpoint = () =>
        {
            if (mutation is null)
            {
                mutation = PhoneContactReadTests.SetFixturePeerAsync(fixture.Store,
                    fixture.Peer with { State = "pair_commit_pending" }, fixture.Cancellation);
                TestAssert.That(!mutation.IsCompleted && fixture.Store.LoadPeers().Single().State == "paired",
                    "Fixture mutation passed the sender gate before its authorized frame completed.");
            }
        };
        try { await fixture.Connection.PumpOutboxNowAsync().WaitAsync(fixture.Cancellation); }
        finally
        {
            // Even a failed assertion must drain its own pending mutation before disposal.
            if (mutation is not null) await mutation.WaitAsync(fixture.Cancellation);
        }
        fixture.Connection.SharedSettingsSendBindingCheckpoint = null;
        TestAssert.That(mutation is not null && fixture.Store.LoadPeers().Single().State == "pair_commit_pending",
            "The queued fixture mutation never completed after the sender released its gate.");
        var sent = await SharedSyncTransportTests.DrainAsync(fixture.Wire);
        TestAssert.That(sent.Count == 1 && JsonNode.DeepEquals(sent[0], queued),
            "The authorized sender did not write exactly its original encrypted settings frame.");

        var heldId = fixture.QueueSettings();
        var held = fixture.Store.OutboxMessage(fixture.Peer.Id, heldId);
        TestAssert.That(fixture.Store.OutboxMessage(fixture.Peer.Id, id) is null,
            "Replacing a shared-settings choice retained the earlier unacknowledged queue entry.");
        await fixture.Connection.PumpOutboxNowAsync().WaitAsync(fixture.Cancellation);
        TestAssert.That(fixture.Wire.Length == 0 && JsonNode.DeepEquals(held, fixture.Store.OutboxMessage(fixture.Peer.Id, heldId)) &&
            fixture.Store.Due(fixture.Peer.Id, Now()).Single(item => item.Id == heldId).Attempts == 0,
            "An unconfirmed pairing sent or consumed held shared settings.");
        TestAssert.That(!fixture.Coordinator.ContactReadAvailable(fixture.Peer.Id),
            "An unconfirmed fixture pairing retained contact readiness.");
        await PhoneContactReadTests.RequireContactReadDeniedAsync(fixture.Coordinator, fixture.Peer.Id, fixture.Cancellation);

        await PhoneContactReadTests.SetFixturePeerAsync(fixture.Store, fixture.Peer, fixture.Cancellation);
        TestAssert.That(fixture.Coordinator.ContactReadAvailable(fixture.Peer.Id),
            "Restoring the same confirmed fixture peer did not restore contact readiness.");
        await fixture.Connection.PumpOutboxNowAsync().WaitAsync(fixture.Cancellation);
        sent = await SharedSyncTransportTests.DrainAsync(fixture.Wire);
        TestAssert.That(sent.Count == 1 && JsonNode.DeepEquals(sent[0], held),
            "The restored fixture peer did not send exactly the previously held settings.");
    }

    internal static async Task DeniedReadsDoNotWriteAsync()
    {
        using var fixture = new Fixture();
        await fixture.InitializeAsync();
        var revoked = fixture.Peer.Grants.DeepClone().AsObject(); revoked["device_status"] = false;
        foreach (var changed in new[]
        {
            fixture.Peer with { State = "pair_commit_pending" },
            fixture.Peer with { PublicKey = Enumerable.Repeat((byte)113, 32).ToArray() },
            fixture.Peer with { Grants = revoked }
        })
        {
            await PhoneContactReadTests.SetFixturePeerAsync(fixture.Store, changed, fixture.Cancellation);
            var before = fixture.Wire.ToArray();
            TestAssert.That(!fixture.Coordinator.ContactReadAvailable(fixture.Peer.Id),
                "Pending pairing, changed key or revoked device-status grant retained contact readiness.");
            await PhoneContactReadTests.RequireContactReadDeniedAsync(fixture.Coordinator, fixture.Peer.Id, fixture.Cancellation);
            TestAssert.That(before.SequenceEqual(fixture.Wire.ToArray()),
                "Pending pairing, changed key or revoked device-status grant wrote a contact request.");
            await PhoneContactReadTests.SetFixturePeerAsync(fixture.Store, fixture.Peer, fixture.Cancellation);
            TestAssert.That(fixture.Coordinator.ContactReadAvailable(fixture.Peer.Id),
                "Restoring the same fixture peer failed the positive contact-readiness control.");
        }
    }

    private static long Now() => DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();

    private static JsonObject Message(string kind, JsonObject body) => new()
    {
        ["type"] = "message", ["v"] = 1, ["message_id"] = Guid.NewGuid().ToString("D"),
        ["kind"] = kind, ["created_ms"] = Now(), ["expires_ms"] = Now() + 60_000, ["body"] = body.DeepClone()
    };

    private static JsonObject Ack(string id) => new()
    { ["type"] = "ack", ["message_id"] = id, ["status"] = "accepted", ["error"] = "none" };

    private sealed class Fixture : IDisposable
    {
        private readonly string root = Path.Combine(Path.GetTempPath(), "contact-lifecycle-" + Guid.NewGuid().ToString("N"));
        private readonly CancellationTokenSource deadline = new(TimeSpan.FromSeconds(15));
        private readonly OwnedTelefonPool pools;
        private readonly IDictionary<string, TelefonConnection> online;
        internal readonly TelefonStore Store;
        internal readonly TelefonCoordinator Coordinator;
        internal readonly MemoryStream Wire = new();
        internal readonly TelefonConnection Connection;
        internal TelefonPeer Peer { get; private set; }
        private JsonObject settings = null!;
        internal CancellationToken Cancellation => deadline.Token;
        internal JsonObject Capabilities() => TelefonProtocolContract.DesktopCapabilities()["items"]!.DeepClone().AsObject();

        internal Fixture()
        {
            var paths = new WindowsPaths(root);
            Store = new TelefonStore(paths, Enumerable.Repeat((byte)19, 32).ToArray());
            pools = new OwnedTelefonPool(Store);
            Peer = new TelefonPeer("22222222-2222-4222-8222-222222222222", "Synthetic contact lifecycle",
                Enumerable.Repeat((byte)112, 32).ToArray(), CapabilityRevision: 1, StoredCapabilities: Capabilities(),
                GrantRevision: 1, StoredGrants: TelefonProtocolContract.DesktopGrants());
            Store.SavePeers([Peer]); Store.SetPersonalSettings(Peer.Id, ownDevice: true, remoteOwnDevice: false);
            Coordinator = new TelefonCoordinator(paths, (_, _) => Task.CompletedTask, dataStore: Store);
            var handler = typeof(TelefonCoordinator).GetMethod("HandleMessageAsync", BindingFlags.Instance | BindingFlags.NonPublic)!;
            Connection = new TelefonConnection(Peer, Wire, new byte[16], new byte[72], Store,
                (source, message) => (Task<TelefonAck?>)handler.Invoke(Coordinator, [source, message, "wifi"])!, Cancellation, "wifi");
            online = (IDictionary<string, TelefonConnection>)typeof(TelefonCoordinator)
                .GetField("online", BindingFlags.Instance | BindingFlags.NonPublic)!.GetValue(Coordinator)!;
            online[Peer.Id] = Connection;
            Connection.CurrentConnectionReader = source => online.TryGetValue(Peer.Id, out var current) && ReferenceEquals(current, source);
        }

        internal async Task InitializeAsync()
        {
            TestAssert.That(!Coordinator.ContactReadAvailable(Peer.Id), "Stored controls alone enabled contact reading.");
            await Connection.SendCapabilitiesAsync(1);
            await Connection.SendGrantsAsync(1, Store.LocalGrants());
            await Connection.SendMessageAsync("personal_sync.settings", new JsonObject { ["format"] = 1, ["own_device"] = true }, 60_000);
            var capabilities = TelefonProtocolContract.DesktopCapabilities(); capabilities["revision"] = 2;
            var controls = new[]
            {
                Message("capabilities.update", capabilities),
                Message("grants.update", new JsonObject { ["revision"] = 2, ["grants"] = TelefonProtocolContract.DesktopGrants() }),
                Message("personal_sync.settings", new JsonObject { ["format"] = 1, ["own_device"] = true })
            };
            foreach (var control in controls) await Connection.HandlePlainAsync(control);
            var frames = await SharedSyncTransportTests.DrainAsync(Wire);
            foreach (var control in controls)
                TestAssert.That(frames.Any(frame => frame["type"]?.GetValue<string>() == "ack" &&
                    JsonNode.DeepEquals(frame["message_id"], control["message_id"]) &&
                    frame["status"]?.GetValue<string>() == "accepted" && frame["error"]?.GetValue<string>() == "none"),
                    "Fresh session control was not accepted: " + control["kind"]);
            foreach (var frame in frames)
                if (frame["type"]?.GetValue<string>() == "message")
                    await Connection.HandlePlainAsync(Ack(frame["message_id"]!.GetValue<string>()));
            TestAssert.That(Wire.Length == 0, "Control acknowledgements left unexpected outgoing bytes: " + Wire.Length);
            TestAssert.That(Coordinator.ContactReadAvailable(Peer.Id), "Fresh session controls did not establish contact readiness.");
            Peer = Store.LoadPeers().Single();
            var identity = Store.LoadOrCreateIdentity();
            try
            {
                settings = Store.InitializeSharedSettings(Peer.Id, Peer.PublicKey,
                    SharedSyncSettings.Effective(SharedSyncSettings.Create(identity.Id, new JsonObject { ["content_mode"] = "phone_import" })));
            }
            finally { CryptographicOperations.ZeroMemory(identity.PrivateKey); }
        }

        internal string QueueSettings() => Store.Enqueue(Peer.Id, SharedSyncSettings.Kind, settings, 60_000, Now());

        public void Dispose()
        {
            deadline.Cancel(); online.Remove(Peer.Id); Connection.Dispose(); Coordinator.Dispose();
            Wire.Dispose(); pools.Dispose(); deadline.Dispose();
            if (Directory.Exists(root)) Directory.Delete(root, true);
        }
    }
}
