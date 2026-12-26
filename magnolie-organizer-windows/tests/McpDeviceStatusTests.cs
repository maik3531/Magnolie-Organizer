using System.Collections.Generic;
using System.Reflection;
using System.Text.Json.Nodes;
using Microsoft.Data.Sqlite;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class McpDeviceStatusTests
{
    internal static Task GuiIdentifierClock()
    {
        var root = Path.Combine(Path.GetTempPath(), "magnolie-gui-identifier-clock-" + Guid.NewGuid().ToString("N"));
        try
        {
            var store = new TelefonStore(new WindowsPaths(root), Enumerable.Repeat((byte)19, 32).ToArray());
            var capabilities = TelefonProtocolContract.DesktopCapabilities()["items"]!.DeepClone().AsObject();
            capabilities["device_status"]!["versions"] = new JsonArray(1, 2, 3, 4);
            var peer = new TelefonPeer(Guid.NewGuid().ToString("D"), "Owned phone", Enumerable.Repeat((byte)112, 32).ToArray(),
                CapabilityRevision: 1, StoredCapabilities: capabilities, GrantRevision: 1, StoredGrants: TelefonProtocolContract.DesktopGrants());
            store.SavePeers([peer]);
            var query = Guid.NewGuid().ToString("D");
            var request = new JsonObject { ["request_id"] = query, ["version"] = 4, ["include_identifiers"] = true };
            var sent = 0;
            TestAssert.That(store.SendIdentifierRequest(peer, request, () => sent++) && sent == 1, "The original GUI query was not written exactly once.");
            var now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() - 3_600_000;
            var report = JsonNode.Parse(File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "resources", "telefon-control-contract.json")))!["device_status_v3"]!.DeepClone().AsObject();
            report["request_id"] = query;
            report["captured_ms"] = now;
            report["version"] = 4;
            report["identifiers"] = new JsonObject {
                ["phone_number"] = new JsonObject { ["status"] = "permission_missing", ["value"] = "" },
                ["serial"] = new JsonObject { ["status"] = "os_restricted", ["value"] = "" },
                ["imei"] = new JsonObject { ["status"] = "available", ["value"] = "000000000000001" } };
            const long life = 30_000;
            TestAssert.That(store.AcceptIdentifiers(peer, report, now, now + life), "The current GUI reply was not accepted.");
            var reference = TelefonDeviceStatusContract.WithoutIdentifiers(report);
            foreach (var cleanupTime in new[] { now - 3_600_000, now + 3_600_000 })
            {
                store.Cleanup(cleanupTime);
                var result = store.CurrentIdentifierStatus(peer, reference);
                TestAssert.That(result["identifiers"]?["imei"]?["value"]?.GetValue<string>() == "000000000000001" &&
                    result["identifiers_expires_ms"]?.GetValue<long>() == now + life &&
                    result["identifiers_window_ms"]?.GetValue<long>() is > 0 and <= 60_000,
                    "A wall-clock jump retired a still-current reply or changed its metadata.");
            }
            store.PurgeIdentifiers(peer.Id);
            TestAssert.That(!store.CurrentIdentifierStatus(peer, reference).ContainsKey("identifiers") && store.LoadStatus(peer.Id) is null,
                "A retired GUI identifier leaked or entered the status cache.");
        }
        finally { SqliteConnection.ClearAllPools(); if (Directory.Exists(root)) Directory.Delete(root, true); }
        return Task.CompletedTask;
    }

    private sealed class StatusClock : TimeProvider
    {
        internal long Wall = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        internal long Elapsed;
        public override long TimestampFrequency => 1000;
        public override long GetTimestamp() => Volatile.Read(ref Elapsed);
        public override DateTimeOffset GetUtcNow() => DateTimeOffset.FromUnixTimeMilliseconds(Volatile.Read(ref Wall));
    }

    internal static async Task RunAsync()
    {
        foreach (var scenario in new[] { "basic", "identifiers", "own_off_basic", "own_off", "grant_off", "key_changed", "channel_changed", "cancel", "replay", "wrong_channel",
            "timezone", "timezone_bt", "timezone_own_off", "timezone_cancel", "timezone_unpaired", "timezone_legacy", "timezone_unavailable",
            "status_clock_forward", "status_clock_backward", "timezone_clock_forward", "timezone_clock_backward" })
            await ReadAsync(scenario);
    }
    private static async Task ReadAsync(string scenario)
    {
        var root = Path.Combine(Path.GetTempPath(), "magnolie-owned-status-" + Guid.NewGuid().ToString("N"));
        try
        {
            var paths = new WindowsPaths(root); var store = new TelefonStore(paths, Enumerable.Repeat((byte)19, 32).ToArray());
            var capabilities = TelefonProtocolContract.DesktopCapabilities()["items"]!.DeepClone().AsObject();
            capabilities["device_status"]!["versions"] = new JsonArray(1, 2, 3, 4); capabilities["device_status"]!["available"] = true;
            var timeZone = scenario.StartsWith("timezone", StringComparison.Ordinal);
            if (timeZone && scenario != "timezone_legacy") capabilities["device_status"]!["versions"]!.AsArray().Add(12);
            var peer = new TelefonPeer(Guid.NewGuid().ToString("D"), "Owned phone", Enumerable.Repeat((byte)112, 32).ToArray(),
                CapabilityRevision: 1, StoredCapabilities: capabilities, GrantRevision: 1, StoredGrants: TelefonProtocolContract.DesktopGrants());
            store.SavePeers([peer]); store.SetPersonalSettings(peer.Id, ownDevice: true, remoteOwnDevice: true);
            var guiEvents = new List<string>();
            var clock = scenario.Contains("_clock_", StringComparison.Ordinal) ? new StatusClock() : null;
            using var coordinator = new TelefonCoordinator(paths, (callback, _) => { guiEvents.Add(callback); return Task.CompletedTask; },
                dataStore: store, foregroundEnabled: true, localOnly: true, statusResultClock: clock);
            var accept = typeof(TelefonCoordinator).GetMethod("AcceptMcpStatusRead", BindingFlags.Instance | BindingFlags.NonPublic)!;
            var reject = typeof(TelefonCoordinator).GetMethod("RejectContactRead", BindingFlags.Instance | BindingFlags.NonPublic)!;
            var gate = typeof(TelefonCoordinator).GetField("gate", BindingFlags.Instance | BindingFlags.NonPublic)!.GetValue(coordinator)!;
            TelefonAck? Receive(TelefonConnection source, TelefonPeer sender, JsonObject message)
            {
                lock (gate)
                {
                    var ack = (TelefonAck?)accept.Invoke(coordinator, [source, sender, message]);
                    // Report accepted, but the awaiting request is still behind this lock.
                    if (clock is not null && ack?.Status == "accepted")
                    {
                        clock.Wall += scenario.EndsWith("_forward", StringComparison.Ordinal) ? 3_600_000 : -3_600_000;
                        clock.Elapsed += 500;
                    }
                    return ack;
                }
            }
            using var stream = new MemoryStream(); using var lifetime = new CancellationTokenSource(TimeSpan.FromSeconds(10));
            using var connection = new TelefonConnection(peer, stream, new byte[16], new byte[72], store, (_, _) => Task.FromResult<TelefonAck?>(null), lifetime.Token, scenario == "timezone_bt" ? "bluetooth" : "wifi",
                rejectContactRead: (source, sender, ack) => (bool)reject.Invoke(coordinator, [source, sender, ack])!,
                receiveStatusRead: Receive);
            var online = (IDictionary<string, TelefonConnection>)typeof(TelefonCoordinator).GetField("online", BindingFlags.Instance | BindingFlags.NonPublic)!.GetValue(coordinator)!;
            online[peer.Id] = connection;
            TestAssert.That(!connection.StatusReadReady(false), "Cached capabilities/grants authorized status access.");
            if (timeZone) TestAssert.That(!connection.StatusReadReady(false, true), "Cached controls authorized a timezone query.");
            foreach (var flag in new[] { "freshCapabilities", "freshGrants", "freshOwnSettings" })
                typeof(TelefonConnection).GetField(flag, BindingFlags.Instance | BindingFlags.NonPublic)!.SetValue(connection, true);
            var include = !timeZone && scenario is not ("basic" or "own_off_basic");
            if (scenario == "timezone_unpaired") store.SavePeers([peer with { State = "pair_commit_pending" }]);
            if (scenario is "timezone_unpaired" or "timezone_legacy")
            {
                TestAssert.That(await coordinator.ReadOwnTimeZoneAsync(lifetime.Token) is null && stream.Length == 0,
                    "An unconfirmed pairing or legacy phone was queried for a timezone.");
                online.Clear(); return;
            }
            if (scenario == "timezone_bt") TestAssert.That(!connection.StatusReadReady(false) && connection.StatusReadReady(false, true), "Timezone support widened ordinary WiFi-only status reads.");
            if (scenario == "own_off_basic") store.SetPersonalSettings(peer.Id, ownDevice: false, remoteOwnDevice: false);
            var query = Guid.NewGuid().ToString("D"); var fingerprint = TelefonCrypto.Fingerprint(peer.PublicKey);
            var read = coordinator.ReadDeviceStatusAsync(peer.Id, fingerprint, coordinator.McpStatus()["revision"]!.GetValue<string>(), query, include, lifetime.Token, timeZone);
            var ordinary = JsonNode.Parse(File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "resources", "telefon-control-contract.json")))!["device_status_v3"]!.DeepClone().AsObject();
            ordinary["request_id"] = query; ordinary["captured_ms"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
            if (timeZone) ordinary = new JsonObject { ["version"] = 12, ["request_id"] = query,
                ["state"] = scenario == "timezone_unavailable" ? "unavailable" : "available", ["time_zone"] = scenario == "timezone_unavailable" ? "" : "Asia/Tokyo",
                ["captured_ms"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() };
            if (include)
            {
                ordinary["version"] = 4;
                ordinary["identifiers"] = new JsonObject {
                    ["phone_number"] = new JsonObject { ["status"] = "permission_missing", ["value"] = "" },
                    ["serial"] = new JsonObject { ["status"] = "os_restricted", ["value"] = "" },
                    ["imei"] = new JsonObject { ["status"] = "available", ["value"] = "000000000000001" } };
            }
            var now = clock?.Wall ?? DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
            JsonObject Packet() => new() { ["type"] = "message", ["v"] = 1, ["message_id"] = Guid.NewGuid().ToString("D"), ["kind"] = "device_status.report",
                ["created_ms"] = now, ["expires_ms"] = now + (clock is null ? 60000 : 2000), ["body"] = ordinary.DeepClone() };
            if (scenario is "cancel" or "timezone_cancel")
            {
                TestAssert.That(coordinator.CancelDeviceStatus(peer.Id, fingerprint, query), "Pending native status read could not be cancelled.");
                try { await read; throw new InvalidOperationException("Cancelled status query succeeded."); } catch (OperationCanceledException) { }
                await connection.HandlePlainAsync(Packet());
            }
            else
            {
                if (scenario == "wrong_channel")
                {
                    using var otherStream = new MemoryStream(); using var other = new TelefonConnection(peer, otherStream, new byte[16], new byte[72], store,
                        (_, _) => Task.FromResult<TelefonAck?>(null), lifetime.Token, "wifi");
                    var ack = (TelefonAck)accept.Invoke(coordinator, [other, peer, Packet()])!;
                    TestAssert.That(ack.Status == "rejected" && !read.IsCompleted, "Wrong channel completed the scoped query.");
                }
                await connection.HandlePlainAsync(Packet()); var token = await read;
                if (scenario is "own_off" or "timezone_own_off") store.SetPersonalSettings(peer.Id, ownDevice: false);
                if (scenario == "grant_off") store.SavePeers([peer with { Grants = new JsonObject(peer.Grants.Select(item =>
                    KeyValuePair.Create(item.Key, item.Key == "device_status" ? JsonValue.Create(false) as JsonNode : item.Value?.DeepClone()))) }]);
                if (scenario == "key_changed") store.SavePeers([peer with { PublicKey = Enumerable.Repeat((byte)20, 32).ToArray() }]);
                if (scenario == "channel_changed") online.Remove(peer.Id);
                var expired = scenario.EndsWith("_backward", StringComparison.Ordinal);
                if (clock is not null) clock.Elapsed = expired ? 2000 : 1750;
                var result = coordinator.CurrentMcpDeviceStatus(token);
                if (expired || scenario is "grant_off" or "key_changed" or "channel_changed")
                    TestAssert.That(result["ok"]!.GetValue<bool>() == false && !result.ToJsonString().Contains("000000000000001", StringComparison.Ordinal), "Revoked source/identifier permission leaked a queued result.");
                else
                {
                    var data = result["deviceStatus"]!.AsObject();
                    TestAssert.That(result["ok"]!.GetValue<bool>() && data["include_identifiers"]!.GetValue<bool>() == include &&
                        data["request_correlated"]!.GetValue<bool>() && !data["persisted"]!.GetValue<bool>(), "Scoped status result lost its real source/correlation flags.");
                    TestAssert.That(data["report"]!.AsObject().ContainsKey("identifiers") == include, "Default status read inherited GUI identifier permission.");
                    if (clock is not null)
                        TestAssert.That(data["received_ms"]!.GetValue<long>() == now && data["expires_ms"]!.GetValue<long>() == now + 2000,
                            "Clock jump changed the accepted report timestamps.");
                    if (timeZone) TestAssert.That(data["protocol_version"]!.GetValue<int>() == 12 && data["report"]!.AsObject().Count == 5 &&
                        data["transport"]!.GetValue<string>() == (scenario == "timezone_bt" ? "bluetooth" : "wifi"), "Timezone read lost its exact scope or actual transport.");
                    if (include) TestAssert.That(data["report"]!["identifiers"]!["imei"]!["value"]!.GetValue<string>() == "000000000000001", "Explicit transient identifier was lost.");
                    TestAssert.That(coordinator.CurrentMcpDeviceStatus(token)["ok"]!.GetValue<bool>() == false, "Sensitive result could be consumed twice.");
                }
                if (scenario == "replay") await connection.HandlePlainAsync(Packet());
            }
            TestAssert.That(guiEvents.Count == 0 && store.LoadStatus(peer.Id) is null, "Scoped/late status report reached the GUI or durable cache.");
            using var database = new SqliteConnection(new SqliteConnectionStringBuilder { DataSource = paths.TelefonDatabase }.ToString()); database.Open();
            foreach (var table in new[] { "inbox", "outbox" })
            {
                using var command = database.CreateCommand(); command.CommandText = "SELECT COUNT(*) FROM " + table;
                TestAssert.That(Convert.ToInt64(command.ExecuteScalar()) == 0, "Scoped status report entered durable " + table);
            }
            online.Clear();
        }
        finally { SqliteConnection.ClearAllPools(); if (Directory.Exists(root)) Directory.Delete(root, true); }
    }
}
