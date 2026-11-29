using System.Net;
using System.Net.Sockets;
using System.Reflection;
using System.Security.Cryptography;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

// Counterpart for the Notes JVM encrypted loopback test, using only scratch data.
internal static class NotesConnectionInteropHost
{
    private static readonly BindingFlags Private = BindingFlags.Instance | BindingFlags.NonPublic;

    internal static async Task<int> RunAsync()
    {
        var peerId = FixtureVariable("PHONE_TEST_DEVICE_ID");
        var desktopId = FixtureVariable("ORGANIZER_TEST_DEVICE_ID");
        var incomingHash = Environment.GetEnvironmentVariable("PHONE_TEST_INITIATOR_ORIGINAL_SHA256");
        var order = StringComparer.Ordinal.Compare(peerId, desktopId);
        TestAssert.That(TelefonProtocolContract.IsUuidV4(peerId) && TelefonProtocolContract.IsUuidV4(desktopId) &&
            (incomingHash is null ? order > 0 : order < 0), "The selected fixture must be the elected initiator.");
        var root = Path.Combine(Path.GetTempPath(), $"magnolie-notes-interop-{Guid.NewGuid():N}");
        Directory.CreateDirectory(root);
        try
        {
            await ExchangeAsync(root, peerId, desktopId, incomingHash);
            return 0;
        }
        finally
        {
            Microsoft.Data.Sqlite.SqliteConnection.ClearAllPools();
            Directory.Delete(root, true);
        }
    }

    private static async Task ExchangeAsync(string root, string peerId, string desktopId, string? incomingHash)
    {
        var paths = new WindowsPaths(root);
        var store = new TelefonStore(paths, Enumerable.Repeat((byte)29, 32).ToArray());
        var existing = store.LoadOrCreateIdentity();
        try
        {
            typeof(TelefonStore).GetMethod("SaveIdentity", Private)!.Invoke(store, [existing with { Id = desktopId }]);
        }
        finally { CryptographicOperations.ZeroMemory(existing.PrivateKey); }
        var peer = new TelefonPeer(peerId, "Synthetic Notes", Enumerable.Repeat((byte)23, 32).ToArray());
        store.SavePeers([peer]);
        store.SetPersonalSettings(peerId, ownDevice: true, remoteOwnDevice: true);
        store.SetLocalGrant("personal_notes_sync", true);
        store.SetLocalGrant("personal_tasks_sync", true);
        store.ChangeSharedSetting(peerId, peer.PublicKey, "content_mode", JsonValue.Create("phone_scope")!);
        store.ChangeSharedSetting(peerId, peer.PublicKey, "auto_mode", JsonValue.Create("connection")!);
        var capabilities = TelefonProtocolContract.DesktopCapabilities();
        foreach (var module in new[] { "personal_notes_sync", "personal_tasks_sync" })
        {
            var item = capabilities["items"]![module]!.AsObject();
            item["versions"] = new JsonArray(item["versions"]!.AsArray().Select(TelefonProtocolContract.Integer)
                .Append(PersonalSyncContract.AutoConnectionVersion).Where(version => version != 14).Distinct().Order()
                .Select(version => (JsonNode?)JsonValue.Create((int)version)).ToArray());
        }
        var grants = TelefonProtocolContract.DesktopGrants();
        grants["personal_notes_sync"] = true;
        grants["personal_tasks_sync"] = true;

        Task<TelefonAck?> ReceiveControl(TelefonPeer _, JsonObject message)
        {
            var body = message["body"]!.AsObject();
            var kind = message["kind"]!.GetValue<string>();
            Console.Error.WriteLine($"Notes control: {kind}");
            switch (kind)
            {
                case "capabilities.update":
                    store.UpdatePeerProtocol(peerId, TelefonProtocolContract.Integer(body["revision"]), body["items"]!.AsObject(), 0, null);
                    break;
                case "grants.update":
                    store.UpdatePeerProtocol(peerId, 0, null, TelefonProtocolContract.Integer(body["revision"]), body["grants"]!.AsObject());
                    break;
                case "personal_sync.settings":
                    store.SetPersonalSettings(peerId, remoteOwnDevice: body["own_device"]!.GetValue<bool>());
                    break;
                default: throw new InvalidOperationException("The scoped run escaped to the ordinary receive path.");
            }
            return Task.FromResult<TelefonAck?>(null);
        }

        using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(75));
        using var listener = new TcpListener(IPAddress.Loopback, 0);
        listener.Start();
        Console.WriteLine(((IPEndPoint)listener.LocalEndpoint).Port);
        Console.Out.Flush();
        using var socket = await listener.AcceptTcpClientAsync(deadline.Token);
        listener.Stop();
        var material = Enumerable.Repeat((byte)11, 32).Concat(Enumerable.Repeat((byte)12, 4))
            .Concat(Enumerable.Repeat((byte)13, 32)).Concat(Enumerable.Repeat((byte)14, 4)).ToArray();
        using var connection = new TelefonConnection(peer, socket.GetStream(), Enumerable.Repeat((byte)7, 16).ToArray(),
            material, store, ReceiveControl, deadline.Token, "wifi") { AuthenticatedLocalId = desktopId };
        CryptographicOperations.ZeroMemory(material);
        using var coordinator = new TelefonCoordinator(paths, (_, _) => Task.CompletedTask, dataStore: store, foregroundEnabled: true, localOnly: true);
        var online = (Dictionary<string, TelefonConnection>)typeof(TelefonCoordinator).GetField("online", Private)!.GetValue(coordinator)!;
        online.Add(peerId, connection);
        var organizerOriginal = Enumerable.Repeat((byte)0x61, 8 * PersonalSyncContract.ChunkRaw + 31).ToArray();
        new byte[] { 0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a }.CopyTo(organizerOriginal, 0);
        var organizerHash = Hex(organizerOriginal);
        var organizerData = $"data:image/png;base64,{Convert.ToBase64String(organizerOriginal)}";
        var descriptor = new JsonObject
        {
            ["attachment_id"] = "organizer-original", ["name"] = "organizer-original.png", ["kind"] = "image",
            ["mime"] = "image/png", ["size"] = organizerOriginal.Length, ["sha256"] = organizerHash
        };
        var initialRows = new JsonArray();
        if (incomingHash is null)
        {
            var note = JsonNode.Parse(FixtureVariable("PHONE_TEST_ORIGINAL_RECORDS"))!.AsArray().Single()!.AsObject();
            initialRows.Add(UpdateNote(note, desktopId, descriptor));
        }
        var initialBook = new JsonObject
        {
            ["personalSync"] = new JsonObject { ["applied_batches"] = new JsonArray() },
            ["notizen"] = new JsonArray(initialRows.OfType<JsonObject>().Select(row => (JsonNode?)LocalNote(row, organizerData)).ToArray())
        };
        var nativeText = initialBook.ToJsonString();
        var native = new PersonalActorNativeSaveHost(Path.Combine(root, "book"), nativeText)
            { ConnectionCoordinator = coordinator };
        coordinator.NativeSavedBook = native.Saved;
        connection.CurrentConnectionReader = source => ReferenceEquals(source, online.GetValueOrDefault(peerId));
        connection.SharedLocalCapabilities = () => capabilities["items"]!.AsObject();
        connection.ConnectionReplyBook = native.Saved;
        var success = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        connection.PersonalSuccessConfirmed = (_, _) => success.TrySetResult();
        if (incomingHash is null)
        {
            var fingerprint = TelefonCrypto.Fingerprint(peer.PublicKey);
            connection.CollectionChanged = async _ =>
            {
                if (!connection.CanOfferScopedConnectionStart()) return;
                var plan = await coordinator.PrepareScopedConnectionStartAsync(peerId, fingerprint, deadline.Token);
                var format = plan["format"]!.GetValue<int>();
                var runId = plan["run_id"]!.GetValue<string>();
                var request = new JsonObject
                {
                    ["format"] = format, ["run_id"] = runId, ["trigger"] = PersonalSyncContract.AutoConnectionTrigger,
                    ["modules"] = new JsonArray("notes", "tasks")
                };
                await coordinator.StageScopedConnectionStartAsync(peerId, plan["token"]!.GetValue<string>(), native.Saved()!.Sha256,
                    request, [Batch(initialRows, runId, format, reply: false)], nativeText, deadline.Token);
                Console.Error.WriteLine("Windows took the elected start on the exact Notes scope.");
            };
        }
        connection.ScopedConnectionBatchReady = async offer =>
        {
            Console.Error.WriteLine("Notes originals reached the Windows writer.");
            var body = offer["body"]!.AsObject();
            var records = body["records"]!.AsArray();
            var originals = body["attachment_data"]!.AsObject();
            var expectedHash = incomingHash ?? organizerHash;
            var incoming = originals[expectedHash]!.GetValue<string>();
            TestAssert.That(Hex(Convert.FromBase64String(incoming[(incoming.IndexOf(',') + 1)..])) == expectedHash,
                "The exact Notes original did not reach the Windows book writer.");
            var sourceNote = records.OfType<JsonObject>().Single(record => record["id"]!.GetValue<string>() == "phone-note");
            var local = new JsonArray(LocalNote(sourceNote, incoming));
            JsonArray? replyRows = null;
            if (incomingHash is not null)
            {
                var priorReturn = records.OfType<JsonObject>().Single(record => record["id"]!.GetValue<string>() == "return-note");
                var update = UpdateNote(priorReturn, desktopId, descriptor);
                replyRows = new JsonArray(sourceNote.DeepClone(), update);
                local.Add(LocalNote(update, organizerData));
            }
            else TestAssert.That(body["reply"]?.GetValue<bool>() == true && incoming == organizerData,
                "The elected Windows receiver did not get its byte-identical Notes reply.");
            var token = offer["commit_token"]!.GetValue<string>();
            var messageId = offer["pending_message_id"]!.GetValue<string>();
            var candidate = new JsonObject
            {
                ["personalSync"] = new JsonObject { ["applied_batches"] = new JsonArray(token) },
                ["notizen"] = local
            };
            var text = candidate.ToJsonString();
            var response = await native.SaveBridgeEnvelopeAsync(new JsonObject
            {
                ["cmd"] = "speichern", ["id"] = 1, ["text"] = text,
                ["personalConnectionLauf"] = new JsonObject { ["peer"] = peerId, ["messageId"] = messageId,
                    ["token"] = token, ["before"] = native.Saved()!.Sha256 }
            });
            TestAssert.That(response["ok"]?.GetValue<bool>() == true &&
                new EncryptionService().Unlock(File.ReadAllText(native.DataPath), PersonalActorNativeSaveHost.Password) == text,
                "The Windows book did not reopen with the exact incoming and reply originals.");
            if (replyRows is not null)
            {
                var reply = Batch(replyRows, body["run_id"]!.GetValue<string>(), body["format"]!.GetValue<int>(), reply: true);
                await coordinator.QueueScopedConnectionReplyAsync(peerId, messageId, token, [reply], 0, 0, deadline.Token, text);
                Console.Error.WriteLine("The saved Windows reply and original were staged.");
            }
        };
        try
        {
            while (store.CurrentOwnRevision("capabilities") < 2) store.NextOwnRevision("capabilities");
            capabilities["revision"] = store.NextOwnRevision("capabilities");
            store.Enqueue(peerId, "capabilities.update", capabilities, 60_000, Now());
            store.Enqueue(peerId, "grants.update", new JsonObject { ["revision"] = store.NextOwnRevision("grants"), ["grants"] = grants }, 60_000, Now());
            store.Enqueue(peerId, "personal_sync.settings", new JsonObject { ["format"] = 1, ["own_device"] = true }, 60_000, Now());
            var run = connection.RunAsync();
            var first = await Task.WhenAny(success.Task, run).WaitAsync(deadline.Token);
            if (first == run) await run;
            TestAssert.That(success.Task.IsCompletedSuccessfully, "The actual Notes endpoint never confirmed the final Windows report.");
            await connection.SendPlainAsync(new JsonObject { ["type"] = "close", ["reason"] = "normal" });
            socket.Close();
            try { await run; } catch (IOException) { }
            Console.WriteLine("final report confirmed");
            Console.WriteLine(organizerHash);
        }
        finally { online.Remove(peerId); }
    }

    private static JsonObject UpdateNote(JsonObject note, string actor, JsonObject descriptor)
    {
        var update = note.DeepClone().AsObject();
        var value = update["value"]!.AsObject();
        value["text"] = "Organizer original update";
        value["html"] = "";
        value["modified_ms"] = TelefonProtocolContract.Integer(value["modified_ms"]) + 1;
        value["attachments"] = new JsonArray(descriptor.DeepClone());
        update["modified_ms"] = value["modified_ms"]!.DeepClone();
        update["hash"] = PersonalSyncContract.ProjectionHash(value);
        var clock = PersonalSyncContract.NormalizeClock(update["clock"]).OfType<JsonObject>()
            .ToDictionary(item => item["actor_id"]!.GetValue<string>(), item => TelefonProtocolContract.Integer(item["counter"]), StringComparer.Ordinal);
        clock[actor] = clock.GetValueOrDefault(actor) + 1;
        update["clock"] = new JsonArray(clock.OrderBy(item => item.Key, StringComparer.Ordinal).Select(item =>
            (JsonNode?)new JsonObject { ["actor_id"] = item.Key, ["counter"] = item.Value }).ToArray());
        return update;
    }

    private static JsonObject Batch(JsonArray records, string runId, int format, bool reply) => new()
    {
        ["format"] = format, ["run_id"] = runId, ["batch_id"] = Guid.NewGuid().ToString("D"),
        ["sequence"] = 0, ["reply"] = reply, ["last"] = true, ["records"] = records.DeepClone(),
        ["records_hash"] = PersonalSyncContract.RecordsHash(records)
    };

    private static JsonObject LocalNote(JsonObject record, string data)
    {
        var descriptor = record["value"]!["attachments"]!.AsArray().Single()!.AsObject();
        return new JsonObject
        {
            ["id"] = record["id"]!.DeepClone(), ["text"] = record["value"]!["text"]!.DeepClone(),
            ["anhaenge"] = new JsonArray(new JsonObject { ["id"] = descriptor["attachment_id"]!.DeepClone(),
                ["name"] = descriptor["name"]!.DeepClone(), ["art"] = descriptor["kind"]!.DeepClone(), ["daten"] = data })
        };
    }

    private static string FixtureVariable(string key) => Environment.GetEnvironmentVariable(key) ??
        throw new InvalidOperationException($"Missing test input {key}.");
    private static string Hex(byte[] bytes) => Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
    private static long Now() => DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
}
