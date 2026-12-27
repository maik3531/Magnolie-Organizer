using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class PhoneContactReadTests
{
    internal static async Task RunAsync()
    {
        var request = new JsonObject { ["version"] = 5, ["request_id"] = Guid.NewGuid().ToString("D"),
            ["action"] = "index", ["offset"] = 0, ["uids"] = new JsonArray() };
        PhoneContactRead.ValidateRequest(request);
        foreach (var action in new[] { "delete", "write", "import" })
        {
            var invalid = request.DeepClone().AsObject(); invalid["action"] = action;
            TestAssert.Throws<InvalidDataException>(() => PhoneContactRead.ValidateRequest(invalid), "A contact write operation was accepted.");
        }
        var report = new JsonObject { ["version"] = 5, ["request_id"] = request["request_id"]!.DeepClone(),
            ["action"] = "index", ["offset"] = 0, ["total"] = 0, ["contacts"] = new JsonArray() };
        PhoneContactRead.ValidateReport(report);
        report["total"] = 1;
        TestAssert.Throws<InvalidDataException>(() => PhoneContactRead.ValidateReport(report), "An empty nonfinal page could cause an endless read.");
        var fingerprint = new string('a', 64);
        TestAssert.That(KdeContactImport.Binding("notes:fixture", fingerprint, "uid", "notes") !=
            KdeContactImport.Binding("notes:fixture", fingerprint, "uid"), "KDE and Notes source bindings collided.");
        await RejectedReadBindingAsync();
        foreach (var change in new[] { "revoke", "channel", "revision" })
            await OwnProfileSourceAsync(change);
    }

    // Capture the complete outbound frame before the synthetic phone replies.
    private sealed class ProfileWire : MemoryStream
    {
        internal readonly TaskCompletionSource<byte[]> FirstFrame = new(TaskCreationOptions.RunContinuationsAsynchronously);

        public override async Task FlushAsync(CancellationToken cancellationToken)
        {
            await base.FlushAsync(cancellationToken);
            FirstFrame.TrySetResult(ToArray());
        }
    }

    private static async Task OwnProfileSourceAsync(string change)
    {
        var root = Path.Combine(Path.GetTempPath(), "own-profile-source-" + Guid.NewGuid().ToString("N"));
        try
        {
            var paths = new WindowsPaths(root);
            var store = new TelefonStore(paths, Enumerable.Repeat((byte)19, 32).ToArray());
            var peer = new TelefonPeer("22222222-2222-4222-8222-222222222222", "Fixture", Enumerable.Repeat((byte)112, 32).ToArray(),
                CapabilityRevision: 1, StoredCapabilities: TelefonProtocolContract.DesktopCapabilities()["items"]!.DeepClone().AsObject(),
                GrantRevision: 1, StoredGrants: TelefonProtocolContract.DesktopGrants());
            store.SavePeers([peer]);
            store.SetPersonalSettings(peer.Id, ownDevice: true, remoteOwnDevice: true);
            using var coordinator = new TelefonCoordinator(paths, (_, _) => Task.CompletedTask, dataStore: store);
            using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(10));
            const BindingFlags flags = BindingFlags.Instance | BindingFlags.NonPublic;
            var handler = typeof(TelefonCoordinator).GetMethod("HandleMessageAsync", flags)!;
            TelefonConnection Connect(Stream wire)
            {
                var channel = new TelefonConnection(peer, wire, new byte[32], new byte[72], store,
                    (sender, message) => (Task<TelefonAck?>)handler.Invoke(coordinator, [sender, message, "wifi"])!,
                    deadline.Token, "wifi");
                foreach (var field in new[] { "freshCapabilities", "freshGrants", "freshOwnSettings" })
                    typeof(TelefonConnection).GetField(field, flags)!.SetValue(channel, true);
                return channel;
            }
            using var wire = new ProfileWire();
            using var connection = Connect(wire);
            var online = (IDictionary<string, TelefonConnection>)typeof(TelefonCoordinator)
                .GetField("online", flags)!.GetValue(coordinator)!;
            online[peer.Id] = connection;
            Func<bool>? sourceCurrent = null;
            var read = coordinator.ReadOwnProfileAsync(peer.Id, deadline.Token, bindSource: check => sourceCurrent = check);
            try
            {
                if (await Task.WhenAny(read, wire.FirstFrame.Task) == read)
                {
                    await read;
                    throw new InvalidOperationException("Profile read completed without a phone response.");
                }
                using var frame = new MemoryStream(await wire.FirstFrame.Task);
                var message = (await SharedSyncTransportTests.DrainAsync(frame)).Single();
                var request = message["body"]!.AsObject();
                PhoneContactRead.ValidateRequest(request);
                TestAssert.That(message["kind"]!.GetValue<string>() == "device_status.request" &&
                    request["version"]!.GetValue<int>() == PhoneContactRead.ProfileVersion &&
                    request["action"]!.GetValue<string>() == "profile", "Expected an own-profile request.");
                const string card = "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Profile Fixture\r\nEND:VCARD\r\n";
                var now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
                var reportId = Guid.NewGuid().ToString("D");
                await connection.HandlePlainAsync(new JsonObject {
                    ["type"] = "message", ["v"] = 1, ["message_id"] = reportId,
                    ["kind"] = "device_status.report", ["created_ms"] = now, ["expires_ms"] = now + 8_000,
                    ["body"] = new JsonObject {
                        ["version"] = PhoneContactRead.ProfileVersion, ["request_id"] = request["request_id"]!.DeepClone(),
                        ["action"] = "profile", ["offset"] = 0, ["total"] = 1, ["contacts"] = new JsonArray(),
                        ["profile"] = new JsonObject { ["state"] = "available", ["vcard"] = card }
                    }
                });
                var result = await read;
                var frames = await SharedSyncTransportTests.DrainAsync(wire);
                TestAssert.That(frames.Count == 2 && JsonNode.DeepEquals(message, frames[0]) &&
                    JsonNode.DeepEquals(frames[1], new JsonObject { ["type"] = "ack", ["message_id"] = reportId,
                        ["status"] = "accepted", ["error"] = "none" }), "Expected a single, correlated profile ACK.");
                TestAssert.That(result["device_id"]!.GetValue<string>() == peer.Id &&
                    result["profile"]!["state"]!.GetValue<string>() == "available" &&
                    result["profile"]!["vcard"]!.GetValue<string>() == card, "The requested own profile was lost.");
                var current = sourceCurrent ?? throw new InvalidOperationException("Missing native profile source check.");
                TestAssert.That(current(), "The successful profile read lost its original source.");
                if (change == "revision")
                {
                    store.NextOwnRevision("grants");
                    TestAssert.That(coordinator.ContactReadAvailable(peer.Id) && !current(),
                        "A new local grant revision inherited a profile response.");
                }
                else if (change == "channel")
                {
                    using var otherWire = new MemoryStream();
                    using var other = Connect(otherWire);
                    online[peer.Id] = other;
                    TestAssert.That(connection.ContactReadReady && coordinator.ContactReadAvailable(peer.Id),
                        "Channel replacement unexpectedly removed contact access.");
                    TestAssert.That(!current(), "A different channel inherited the original profile response.");
                }
                else
                {
                    var grants = peer.Grants.DeepClone().AsObject();
                    grants["device_status"] = false;
                    store.SavePeers([peer with { Grants = grants }]);
                    TestAssert.That(!coordinator.ContactReadAvailable(peer.Id), "Profile grant revocation failed.");
                    TestAssert.That(!current(), "The profile response remained usable after grant revocation.");
                }
            }
            finally
            {
                deadline.Cancel();
                online.Remove(peer.Id);
                if (!read.IsCompleted)
                    try { await read; } catch (OperationCanceledException) { }
            }
        }
        finally
        {
            Microsoft.Data.Sqlite.SqliteConnection.ClearAllPools();
            if (Directory.Exists(root)) Directory.Delete(root, true);
        }
    }

    private static async Task RejectedReadBindingAsync()
    {
        var root = Path.Combine(Path.GetTempPath(), "contact-ack-test-" + Guid.NewGuid().ToString("N"));
        try
        {
            var paths = new WindowsPaths(root);
            var store = new TelefonStore(paths, Enumerable.Repeat((byte)19, 32).ToArray());
            var peer = new TelefonPeer("22222222-2222-4222-8222-222222222222", "Fixture", Enumerable.Repeat((byte)112, 32).ToArray());
            store.SavePeers([peer]);
            using var coordinator = new TelefonCoordinator(paths, (_, _) => Task.CompletedTask, dataStore: store);
            var reject = typeof(TelefonCoordinator).GetMethod("RejectContactRead", BindingFlags.Instance | BindingFlags.NonPublic)!;
            using var stream = new MemoryStream();
            using var connection = new TelefonConnection(peer, stream, new byte[32], new byte[72], store,
                (_, _) => Task.FromResult<TelefonAck?>(null), CancellationToken.None, "wifi",
                rejectContactRead: (source, sender, ack) => (bool)reject.Invoke(coordinator, [source, sender, ack])!);
            using var otherStream = new MemoryStream();
            using var other = new TelefonConnection(peer, otherStream, new byte[32], new byte[72], store,
                (_, _) => Task.FromResult<TelefonAck?>(null), CancellationToken.None, "wifi");
            var online = (IDictionary<string, TelefonConnection>)typeof(TelefonCoordinator)
                .GetField("online", BindingFlags.Instance | BindingFlags.NonPublic)!.GetValue(coordinator)!;
            online[peer.Id] = connection;
            var requests = (System.Collections.IDictionary)typeof(TelefonCoordinator)
                .GetField("contactReads", BindingFlags.Instance | BindingFlags.NonPublic)!.GetValue(coordinator)!;
            var waitType = typeof(TelefonCoordinator).GetNestedType("ContactReadWait", BindingFlags.NonPublic)!;
            foreach (var change in new[] { "none", "other_message", "other_channel", "rekey", "expired", "accepted", "completed" })
            {
                var messageId = Guid.NewGuid().ToString("D");
                var completion = new TaskCompletionSource<JsonObject>(TaskCreationOptions.RunContinuationsAsynchronously);
                if (change == "completed") completion.SetResult(new JsonObject());
                var key = change == "rekey" ? new byte[32] : peer.PublicKey.ToArray();
                var deadline = Environment.TickCount64 + (change == "expired" ? -1 : 8_000);
                var wait = Activator.CreateInstance(waitType, peer.Id, key, connection, new JsonObject(), messageId,
                    completion, deadline, CancellationToken.None)!;
                requests["fixture"] = wait;
                var ack = new TelefonAck(change == "other_message" ? Guid.NewGuid().ToString("D") : messageId,
                    change == "accepted" ? "accepted" : "rejected", change == "accepted" ? "none" : "temporary_failure");
                var handled = (bool)reject.Invoke(coordinator, [change == "other_channel" ? other : connection, peer, ack])!;
                TestAssert.That(handled == (change == "none") && completion.Task.IsFaulted == (change == "none"),
                    "A contact rejection released the wrong request: " + change);
                if (completion.Task.IsFaulted) _ = completion.Task.Exception;
                requests.Clear();
            }
            var pendingMessage = Guid.NewGuid().ToString("D");
            var receiver = new TaskCompletionSource<JsonObject>(TaskCreationOptions.RunContinuationsAsynchronously);
            requests["fixture"] = Activator.CreateInstance(waitType, peer.Id, peer.PublicKey.ToArray(), connection, new JsonObject(),
                pendingMessage, receiver, Environment.TickCount64 + 8_000, CancellationToken.None)!;
            await connection.HandlePlainAsync(new JsonObject { ["type"] = "ack", ["message_id"] = pendingMessage,
                ["status"] = "rejected", ["error"] = "temporary_failure" });
            TestAssert.That(receiver.Task.IsFaulted, "Validated connection acknowledgement never reached the contact waiter.");
            _ = receiver.Task.Exception;
        }
        finally
        {
            Microsoft.Data.Sqlite.SqliteConnection.ClearAllPools();
            if (Directory.Exists(root)) Directory.Delete(root, true);
        }
    }

    internal static async Task<int> HostAsync()
    {
        var valueUid = Environment.GetEnvironmentVariable("PHONE_TEST_VALUES_UID");
        var titleUid = Environment.GetEnvironmentVariable("PHONE_TEST_GROUP_TITLE_UID");
        var phone = Environment.GetEnvironmentVariable("PHONE_TEST_DEVICE_ID") ?? "22222222-2222-4222-8222-222222222222";
        var root = Path.Combine(Path.GetTempPath(), "contact-read-host-" + Guid.NewGuid().ToString("N"));
        try
        {
            var paths = new WindowsPaths(root);
            var store = new TelefonStore(paths, Enumerable.Repeat((byte)19, 32).ToArray());
            typeof(TelefonStore).GetMethod("SaveIdentity", BindingFlags.Instance | BindingFlags.NonPublic)!.Invoke(store,
                [store.LoadOrCreateIdentity() with { Id = "11111111-1111-4111-8111-111111111111" }]);
            var capabilities = TelefonProtocolContract.DesktopCapabilities()["items"]!.DeepClone().AsObject();
            var peer = new TelefonPeer(phone, "Synthetic phone", Enumerable.Repeat((byte)112, 32).ToArray(),
                CapabilityRevision: 1, StoredCapabilities: capabilities,
                GrantRevision: 1, StoredGrants: TelefonProtocolContract.DesktopGrants());
            store.SavePeers([peer]); store.SetPersonalSettings(phone, ownDevice: true, remoteOwnDevice: false);
            store.InitializeSharedSettings(phone, peer.PublicKey, SharedSyncSettings.Effective(
                SharedSyncSettings.Create(store.LoadOrCreateIdentity().Id, new JsonObject { ["content_mode"] = "phone_import" })));
            using var coordinator = new TelefonCoordinator(paths, (_, _) => Task.CompletedTask, dataStore: store);
            using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(45));
            using var listener = new TcpListener(IPAddress.Loopback, 0); listener.Start(1);
            Console.WriteLine(((IPEndPoint)listener.LocalEndpoint).Port);
            using var socket = await listener.AcceptTcpClientAsync(deadline.Token);
            var material = Enumerable.Repeat((byte)11, 32).Concat(Enumerable.Repeat((byte)12, 4))
                .Concat(Enumerable.Repeat((byte)13, 32)).Concat(Enumerable.Repeat((byte)14, 4)).ToArray();
            var handler = typeof(TelefonCoordinator).GetMethod("HandleMessageAsync", BindingFlags.Instance | BindingFlags.NonPublic)!;
            using var connection = new TelefonConnection(peer, socket.GetStream(), Enumerable.Repeat((byte)7, 32).ToArray(), material, store,
                (source, message) => (Task<TelefonAck?>)handler.Invoke(coordinator, [source, message, "wifi"])!, deadline.Token, "wifi");
            var groupHandler = typeof(TelefonCoordinator).GetMethod("AcceptContactGroupRead", BindingFlags.Instance | BindingFlags.NonPublic)!;
            var discardTitleSave = !string.IsNullOrEmpty(titleUid);
            connection.ContactGroupReportReceived = (source, message) => {
                if (discardTitleSave && message["body"]?["version"]?.GetValue<int>() == 20 && message["body"]?["action"]?.GetValue<string>() == "apply")
                {
                    discardTitleSave = false; // Simulate a lost result after the provider has actually saved it.
                    return new TelefonAck(message["message_id"]!.GetValue<string>(), "accepted", "none");
                }
                return (TelefonAck)groupHandler.Invoke(coordinator, [source, peer, message])!;
            };
            var online = (IDictionary<string, TelefonConnection>)typeof(TelefonCoordinator)
                .GetField("online", BindingFlags.Instance | BindingFlags.NonPublic)!.GetValue(coordinator)!;
            online[phone] = connection;
            var receive = connection.RunAsync();
            try
            {
                TestAssert.That(!coordinator.ContactReadAvailable(phone), "Stored capabilities enabled contact access before fresh session controls.");
                await connection.SendCapabilitiesAsync(1);
                await connection.SendGrantsAsync(1, store.LocalGrants());
                await connection.SendMessageAsync("personal_sync.settings", new JsonObject { ["format"] = 1, ["own_device"] = true }, 60_000);
                while (!connection.ContactReadReady)
                {
                    if (receive.IsCompleted) await receive;
                    await Task.Delay(5, deadline.Token);
                }
                if (!string.IsNullOrEmpty(titleUid))
                    await PhoneContactGroupTitleWriteTests.TransportRoundTripAsync(coordinator, peer, titleUid, deadline.Token);
                else if (!string.IsNullOrEmpty(valueUid))
                    await PhoneContactValueWriteTests.TransportRoundTripAsync(coordinator, peer, valueUid, deadline.Token);
                else if (Environment.GetEnvironmentVariable("PHONE_TEST_GROUP_UID") is { Length: > 0 } groupUid)
                {
                    while (!coordinator.ContactGroupsAvailable(phone)) await Task.Delay(5, deadline.Token);
                    if (Environment.GetEnvironmentVariable("PHONE_TEST_GROUP_PROBE") == "1")
                        await PhoneContactGroupTests.TransportProbeAsync(coordinator, peer, groupUid, deadline.Token);
                    else await PhoneContactGroupTests.TransportRoundTripAsync(coordinator, peer, groupUid, deadline.Token);
                }
                else {
                var index = await coordinator.ReadContactsAsync(phone, null, deadline.Token);
                TestAssert.That(index["contacts"]!.AsArray().Count == 130 && index["device_id"]!.GetValue<string>() == "notes:" + phone,
                    "Paged Notes contact index was incomplete or attributed to KDE.");
                for (var indexCard = 0; indexCard < 6; indexCard++)
                {
                    var uid = $"fixture-{indexCard:D3}";
                    var cards = await coordinator.ReadContactsAsync(phone, new JsonArray(uid), deadline.Token);
                    TestAssert.That(cards["contacts"]!.AsArray().Count == 1 && cards["contacts"]![0]!["uid"]!.GetValue<string>() == uid,
                        "Serial preview read returned a different contact or widened selection.");
                    var contact = ExchangeCodec.ParseVCard(cards["contacts"]![0]!["vcard"]!.GetValue<string>()).Kontakte.Single()!.AsObject();
                    TestAssert.That(contact["vorname"]!.GetValue<string>() == "Fixture" && contact["foto"]!.GetValue<string>().StartsWith("data:image/png;base64,", StringComparison.Ordinal) &&
                        contact["sozialeMedien"]!.AsArray().Count == 1, "Contact, photo or explicit messenger source was lost in transport.");
                    KdeContactImport.Project(cards, "notes:" + phone, [uid], "notes");
                    TestAssert.That(cards["contacts"]![0]!["bindung"]!.GetValue<string>().StartsWith("urn:magnolie:import:notes:", StringComparison.Ordinal),
                        "Notes preview lacks its own authenticated source binding.");
                }
                }
                // Resource completion precedes its transport ACK. Fence the wire
                // before testing revocation/closing, not by an arbitrary delay.
                var pong = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
                var pingId = Guid.NewGuid().ToString("D");
                connection.ControlPongObserved = (_, value) => { if (value["ping_id"]?.GetValue<string>() == pingId) pong.TrySetResult(); };
                var send = typeof(TelefonConnection).GetMethod("SendPlainAsync", BindingFlags.Instance | BindingFlags.NonPublic)!;
                await (Task)send.Invoke(connection, [new JsonObject { ["type"] = "ping", ["ping_id"] = pingId,
                    ["sent_ms"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() }])!;
                await pong.Task.WaitAsync(TimeSpan.FromSeconds(5), deadline.Token);
                TestAssert.That(store.LoadStatus(phone) is null, "A contact response leaked into ordinary device-status history.");
                var confirmed = store.LoadPeers().Single();
                store.SavePeers([confirmed with { State = "pair_commit_pending" }]);
                TestAssert.That(!coordinator.ContactReadAvailable(phone), "An unconfirmed pairing inherited contact-read access.");
                store.SavePeers([confirmed]);
                store.SavePeers([confirmed with { Grants = new JsonObject(confirmed.Grants.Select(pair =>
                    KeyValuePair.Create(pair.Key, pair.Key == "device_status" ? (JsonNode?)JsonValue.Create(false) : pair.Value?.DeepClone()))) }]);
                TestAssert.That(!coordinator.ContactReadAvailable(phone), "Feature-grant revocation left contact access enabled.");
                try { await coordinator.ReadContactsAsync(phone, null, deadline.Token); throw new Exception("Revoked contact read reached the network."); }
                catch (InvalidOperationException) { }
                await (Task)send.Invoke(connection, [new JsonObject { ["type"] = "close", ["reason"] = "normal" }])!;
                socket.Client.Shutdown(SocketShutdown.Send);
                try { await receive.WaitAsync(TimeSpan.FromSeconds(5), deadline.Token); } catch (IOException) { }
                Console.WriteLine("C# Notes contact paging, photo, messenger preview, source binding and revocation passed.");
            }
            finally
            {
                deadline.Cancel();
                try { await receive; } catch (OperationCanceledException) { } catch (IOException) { }
                online.Remove(phone);
            }
            return 0;
        }
        finally
        {
            Microsoft.Data.Sqlite.SqliteConnection.ClearAllPools();
            if (Directory.Exists(root)) Directory.Delete(root, true);
        }
    }
}
