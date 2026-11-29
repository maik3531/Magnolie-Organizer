using System.Text.Json.Nodes;
using System.Buffers.Binary;
using System.Security.Cryptography;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class SharedSyncTransportTests
{
    internal static async Task<IReadOnlyList<JsonObject>> DrainAsync(MemoryStream wire)
    {
        using var input = new MemoryStream(wire.ToArray()); wire.SetLength(0); wire.Position = 0;
        var result = new List<JsonObject>();
        while (input.Position < input.Length)
        {
            var envelope = await TelefonCoordinator.ReadFrameAsync(input, 1_048_576, CancellationToken.None);
            var cipher = Convert.FromBase64String(envelope["ciphertext"]!.GetValue<string>());
            envelope.Remove("ciphertext");
            var nonce = new byte[12]; BinaryPrimitives.WriteUInt64BigEndian(nonce.AsSpan(4), (ulong)TelefonProtocolContract.Integer(envelope["seq"]));
            var clear = new byte[cipher.Length - 16];
            using var aes = new AesGcm(new byte[32], 16);
            aes.Decrypt(nonce, cipher.AsSpan(0, clear.Length), cipher.AsSpan(clear.Length), clear, TelefonCrypto.Canonical(envelope));
            result.Add(JsonNode.Parse(clear)!.AsObject());
        }
        return result;
    }

    private static JsonObject Message(string kind, JsonObject body)
    {
        var now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        return new JsonObject { ["type"] = "message", ["v"] = 1, ["message_id"] = Guid.NewGuid().ToString("D"),
            ["kind"] = kind, ["created_ms"] = now, ["expires_ms"] = now + 60000, ["body"] = body.DeepClone() };
    }

    internal static async Task LegacyMediaSupportAsync()
    {
        using var fixture = new PhoneCameraParentTests.Fixture();
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(8));
        var store = fixture.Store;
        var peer = fixture.Peer;
        store.SavePeers([peer]);
        store.SetPersonalSettings(peer.Id, ownDevice: true, remoteOwnDevice: true);
        var caps = TelefonProtocolContract.DesktopCapabilities();
        caps["items"]!["device_status"]!["versions"] = new JsonArray(1, 2, 3, 4, 5, 7, 8, 11, 12, 13, 17, 18, 19, 20, 21, 22);
        var revision = TelefonProtocolContract.ValidateCapabilities(caps);
        store.UpdatePeerProtocol(peer.Id, revision, caps["items"]!.AsObject(), 0, null);
        var before = store.LoadPeers().Single();
        var optIns = store.PersonalSettings(peer.Id);
        var grants = store.LocalGrants().DeepClone();
        var hello = Message("media_support.hello", new JsonObject { ["format"] = 1, ["feature"] = "shared_settings" });
        hello["expires_ms"] = TelefonProtocolContract.Integer(hello["created_ms"]) + 10_000;
        var ping = new JsonObject { ["type"] = "ping", ["ping_id"] = Guid.NewGuid().ToString("D"), ["sent_ms"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() };

        var run = fixture.Connection.RunAsync();
        try
        {
            await fixture.Send(hello, 0);
            var ack = await fixture.Read(0);
            // The Windows legacy kind allowlist rejects before authorization.
            TestAssert.That(JsonNode.DeepEquals(ack, new JsonObject { ["type"] = "ack", ["message_id"] = hello["message_id"]!.DeepClone(),
                ["status"] = "rejected", ["error"] = "invalid_schema" }), $"Unexpected legacy response to the synthetic probe: {ack}");
            await fixture.Send(ping, 1);
            ping["type"] = "pong";
            TestAssert.That(JsonNode.DeepEquals(await fixture.Read(1), ping), "Heartbeat did not continue on the original encrypted parent.");
            var after = store.LoadPeers().Single();
            TestAssert.That(after.Id == before.Id && after.State == before.State && after.PublicKey.SequenceEqual(before.PublicKey) &&
                after.FilePairingEpoch == before.FilePairingEpoch && after.CapabilityRevision == before.CapabilityRevision &&
                JsonNode.DeepEquals(after.Capabilities, before.Capabilities) && JsonNode.DeepEquals(after.Grants, before.Grants) &&
                store.PersonalSettings(peer.Id) == optIns && JsonNode.DeepEquals(grants, store.LocalGrants()) &&
                fixture.LegacyReceives == 0 && !fixture.Connection.SharedSettingsReady,
                "Unknown media probe altered pairing, capabilities, grants or ordinary preference processing.");
            await fixture.Send(new JsonObject { ["type"] = "close", ["reason"] = "normal" }, 2);
            await run.WaitAsync(timeout.Token);
        }
        finally
        {
            fixture.Connection.Dispose();
            try { await run.WaitAsync(timeout.Token); } catch (Exception error) when (error is IOException or OperationCanceledException or ObjectDisposedException) { }
        }
    }

    internal static Task NativeMediaSupportAsync() => NativeMediaSupportAsync(firstReceive: null);
    internal static Task NativeFirstReceiveEntryAsync() => NativeMediaSupportAsync(firstReceive: "images");
    internal static Task NativeFirstVideoReceiveEntryAsync() => NativeMediaSupportAsync(firstReceive: "video");
    internal static Task NativeFirstMixedReceiveEntryAsync() => NativeMediaSupportAsync(firstReceive: "mixed");
    internal static Task NativeFirstMixedReceiveContentAsync() => NativeMediaSupportAsync(firstReceive: "mixed", transfer: true);
    internal static Task NativeFirstMixedDefaultContentAsync() => NativeMediaSupportAsync(firstReceive: "mixed", transfer: true, useDefaults: true);
    internal static Task NativeOriginalAutomaticSetupAsync() => NativeMediaSupportAsync(firstReceive: "mixed", automatic: "missing_read");
    internal static Task NativeOriginalAutomaticContentAsync() => NativeMediaSupportAsync(firstReceive: "mixed", transfer: true, automatic: "content");
    internal static Task NativeOriginalAutomaticReconnectAsync() =>
        DesktopPhoneBuild.PrivateMediaSettings && OperatingSystem.IsWindows()
            ? NativeMediaSupportAsync(firstReceive: "mixed", transfer: true, automatic: "reconnect")
            : Task.CompletedTask;
    internal static Task NativeOriginalAutomaticStopAsync() => NativeMediaSupportAsync(firstReceive: "mixed", automatic: "stop");
    internal static Task NativeOriginalSettingsEditAsync() => NativeMediaSupportAsync(firstReceive: "settings");
    internal static Task NativeOriginalPcImageHelloAsync() =>
        DesktopPhoneBuild.PrivateMediaSettings && OperatingSystem.IsWindows()
            ? NativeMediaSupportAsync(firstReceive: "pc_image_hello")
            : Task.CompletedTask;
    internal static Task NativeOriginalMixedPreflightAsync() =>
        DesktopPhoneBuild.PrivateMediaSettings && OperatingSystem.IsWindows()
            ? NativeMediaSupportAsync(firstReceive: "pc_mixed_preflight", composed: true)
            : Task.CompletedTask;
    internal static Task NativeOriginalMixedManualAsync() =>
        DesktopPhoneBuild.PrivateMediaSettings && OperatingSystem.IsWindows()
            ? NativeMediaSupportAsync(firstReceive: "pc_mixed_manual", transfer: true, composed: true)
            : Task.CompletedTask;
    internal static Task NativeOriginalMixedAutomaticAsync(bool stop = false) =>
        DesktopPhoneBuild.PrivateMediaSettings && OperatingSystem.IsWindows()
            ? NativeMediaSupportAsync(firstReceive: stop ? "pc_mixed_automatic_stop" : "pc_mixed_automatic", transfer: true, composed: true)
            : Task.CompletedTask;
    internal static Task NativeOriginalPcImageManualAsync() =>
        DesktopPhoneBuild.PrivateMediaSettings && OperatingSystem.IsWindows()
            ? NativeMediaSupportAsync(firstReceive: "pc_image_manual", transfer: true, composed: true)
            : Task.CompletedTask;
    internal static Task NativeOriginalPcImageSavedRecoveryAsync() =>
        DesktopPhoneBuild.PrivateMediaSettings && OperatingSystem.IsWindows()
            ? NativeMediaSupportAsync(firstReceive: "pc_image_recovery", transfer: true, composed: true)
            : Task.CompletedTask;
    internal static Task NativeOriginalPcImageAutomaticAsync() =>
        DesktopPhoneBuild.PrivateMediaSettings && OperatingSystem.IsWindows()
            ? NativeMediaSupportAsync(firstReceive: "pc_image_automatic", transfer: true, composed: true)
            : Task.CompletedTask;
    internal static Task NativeOriginalPcVideoManualEntryAsync() =>
        DesktopPhoneBuild.PrivateMediaSettings && OperatingSystem.IsWindows()
            ? NativeMediaSupportAsync(firstReceive: "pc_video_manual_entry", transfer: true, composed: true)
            : Task.CompletedTask;
    internal static Task NativeOriginalPcVideoSavedRecoveryAsync() =>
        DesktopPhoneBuild.PrivateMediaSettings && OperatingSystem.IsWindows()
            ? NativeMediaSupportAsync(firstReceive: "pc_video_recovery", transfer: true, composed: true)
            : Task.CompletedTask;
    internal static Task NativeOriginalPcVideoAutomaticEntryAsync() =>
        DesktopPhoneBuild.PrivateMediaSettings && OperatingSystem.IsWindows()
            ? NativeMediaSupportAsync(firstReceive: "pc_video_automatic_entry", transfer: true, composed: true)
            : Task.CompletedTask;
    internal static Task NativeOriginalPcVideoAutomaticStopAsync() =>
        DesktopPhoneBuild.PrivateMediaSettings && OperatingSystem.IsWindows()
            ? NativeMediaSupportAsync(firstReceive: "pc_video_automatic_stop", composed: true)
            : Task.CompletedTask;
    internal static Task NativeOriginalPcVideoAutomaticOffAsync() =>
        DesktopPhoneBuild.PrivateMediaSettings && OperatingSystem.IsWindows()
            ? NativeMediaSupportAsync(firstReceive: "pc_video_automatic_off", composed: true)
            : Task.CompletedTask;
    internal static Task NativeOriginalCompositionAsync() =>
        DesktopPhoneBuild.PrivateMediaSettings && OperatingSystem.IsWindows()
            ? NativeMediaSupportAsync(firstReceive: null, composed: true)
            : Task.CompletedTask;

    private static async Task NativeMediaSupportAsync(string? firstReceive, bool transfer = false, bool composed = false,
        bool useDefaults = false, string? automatic = null)
    {
        Func<Task>? beforeMetadataAck = null;
        async Task<TelefonAck?> PublishMetadata(TelefonStore store, TelefonPeer peer, JsonObject message)
        {
            var body = message["body"]!.AsObject();
            switch (message["kind"]!.GetValue<string>())
            {
                case "capabilities.update": store.UpdatePeerProtocol(peer.Id, TelefonProtocolContract.Integer(body["revision"]), body["items"]!.AsObject(), 0, null); break;
                case "grants.update": store.UpdatePeerProtocol(peer.Id, 0, null, TelefonProtocolContract.Integer(body["revision"]), body["grants"]!.AsObject()); break;
                case "personal_sync.settings": store.SetPersonalSettings(peer.Id, remoteOwnDevice: body["own_device"]!.GetValue<bool>()); break;
                default: throw new InvalidOperationException("Unexpected ordinary dispatch");
            }
            if (beforeMetadataAck is not null) await beforeMetadataAck();
            return null;
        }
        using var fixture = new PhoneCameraParentTests.Fixture(filePairingEpoch: new string('a', 64), receive: PublishMetadata,
             lifetime: transfer ? TimeSpan.FromSeconds(firstReceive is "pc_mixed_manual" or "pc_mixed_automatic" or "pc_mixed_automatic_stop" or "pc_image_manual" or "pc_image_automatic" or "pc_image_recovery" or
                  "pc_video_manual_entry" or "pc_video_recovery" or "pc_video_automatic_entry" ? 240 : 50) : null,
            peerName: useDefaults ? "Magnolie Test " + Guid.NewGuid().ToString("N") : "Controlled original parent");
        var connection = fixture.Connection;
        fixture.Store.SavePeers([fixture.Peer]);
        fixture.Store.Enabled = true;
        fixture.Store.SetPersonalSettings(fixture.Peer.Id, ownDevice: true, remoteOwnDevice: true);
        using var composition = composed ? new TelefonCoordinator(fixture.Paths, (_, _) => Task.CompletedTask, dataStore: fixture.Store, localOnly: true) : null;
        if (composition is not null)
        {
            typeof(TelefonCoordinator).GetMethod("ConfigureNativeMediaConnection", System.Reflection.BindingFlags.Instance |
                System.Reflection.BindingFlags.NonPublic)!.Invoke(composition, [fixture.Peer, connection]);
            var versions = TelefonProtocolContract.DesktopCapabilities()["items"]!["device_status"]!["versions"]!.AsArray()
                .Select(TelefonProtocolContract.Integer).ToArray();
            TestAssert.That(connection.NativeMediaSupportChecked && versions.Contains((long)DeviceFileControl.DiscoveryVersion) &&
                versions.Contains((long)DeviceFileControl.VideoDiscoveryVersion) && !versions.Contains((long)MediaSyncSettings.DiscoveryVersion),
                "The actual connection composition did not advertise only the ordinary native media handlers.");
        }
        else connection.NativeMediaSupportChecked = true;
        long sent = 0, received = 0;
        static JsonObject PhoneCapabilities()
        {
            var caps = TelefonProtocolContract.DesktopCapabilities();
            caps["items"]!["device_status"]!["versions"] = new JsonArray(1, 2, 3, 4, 5, 7, 8, 11, 12, 13, 17, 18, 19, 20, 21, 22);
            return caps;
        }
        JsonObject Hello()
        {
            var hello = Message("media_support.hello", new JsonObject { ["format"] = 1, ["feature"] = "shared_settings" });
            hello["expires_ms"] = TelefonProtocolContract.Integer(hello["created_ms"]) + 10_000;
            return hello;
        }
        static JsonObject Ack(JsonObject frame) => new() { ["type"] = "ack", ["message_id"] = frame["message_id"]!.DeepClone(), ["status"] = "accepted", ["error"] = "none" };
        async Task Ping()
        {
            var ping = new JsonObject { ["type"] = "ping", ["ping_id"] = Guid.NewGuid().ToString("D"), ["sent_ms"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() };
            await fixture.Send(ping, sent++); ping["type"] = "pong";
            TestAssert.That(JsonNode.DeepEquals(ping, await fixture.Read(received++)), "Original parent did not answer heartbeat.");
        }
        async Task Control(string kind, JsonObject body)
        {
            var packet = Message(kind, body);
            await fixture.Send(packet, sent++);
            var response = await fixture.Read(received++);
            while (response["kind"]?.GetValue<string>() is SharedSyncSettings.Kind or PersonalSyncContract.DesktopFeaturesKind or TimeSyncContract.Settings)
            {
                await fixture.Send(Ack(response), sent++);
                response = await fixture.Read(received++);
            }
            TestAssert.That(JsonNode.DeepEquals(Ack(packet), response), $"Expected {kind} acknowledgement before discovery, got {response}.");
        }
        var run = connection.RunAsync();
        async Task Reconnect(TelefonCoordinator coordinator, Dictionary<string, TelefonConnection> online,
            Func<Func<Task<JsonObject>>, Func<JsonObject, Task>, TelefonConnection, Task> transferOriginals)
        {
            var peer = fixture.Peer;
            var saved = fixture.Store.ReadNativeMediaSharedSettings(peer.Id, peer.PublicKey);
            var photoRecovery = firstReceive == "pc_image_recovery";
            var videoRecovery = firstReceive == "pc_video_recovery";
            var retired = photoRecovery ? connection.CapturePrivatePcImageDiscovery() :
                videoRecovery ? connection.CapturePrivatePcVideoExport(saved!) : connection.CapturePrivateMediaPhoneImport(saved!);
            TestAssert.That(retired?.Invoke() == true && online.Remove(peer.Id), "Setup did not retain its original reader.");
            await fixture.Send(new JsonObject { ["type"] = "close", ["reason"] = "normal" }, sent++);
            await run;
            connection.Dispose();
            TestAssert.That(retired?.Invoke() != true, "The disconnected reader still authorizes media.");

            using var fresh = new PhoneCameraParentTests.Fixture(receive: PublishMetadata, previous: fixture,
                lifetime: TimeSpan.FromSeconds(photoRecovery || videoRecovery ? 140 : 50));
            typeof(TelefonCoordinator).GetMethod("ConfigureNativeMediaConnection", System.Reflection.BindingFlags.Instance |
                System.Reflection.BindingFlags.NonPublic)!.Invoke(coordinator, [peer, fresh.Connection]);
            online.Add(peer.Id, fresh.Connection);
            var reader = fresh.Connection.RunAsync();
            long incoming = 0, outgoing = 0;
            Task<JsonObject> Read() => fresh.Read(incoming++);
            Task Send(JsonObject frame) => fresh.Send(frame, outgoing++);
            async Task Metadata(string kind, JsonObject body)
            {
                var packet = Message(kind, body);
                await Send(packet);
                var response = await Read();
                while (response["kind"]?.GetValue<string>() is SharedSyncSettings.Kind or PersonalSyncContract.DesktopFeaturesKind or TimeSyncContract.Settings)
                {
                    await Send(Ack(response));
                    response = await Read();
                }
                TestAssert.That(JsonNode.DeepEquals(Ack(packet), response), $"Wrong fresh reader receipt for {kind}: {response}");
            }
            async Task Barrier()
            {
                var ping = new JsonObject { ["type"] = "ping", ["ping_id"] = Guid.NewGuid().ToString("D"),
                    ["sent_ms"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() };
                await Send(ping);
                ping["type"] = "pong";
                TestAssert.That(JsonNode.DeepEquals(ping, await Read()), "The fresh reader did not complete the receipt barrier.");
            }
            async Task AwaitingAgreement()
            {
                await Barrier();
                await coordinator.RunNativeMediaAutomaticOnceAsync(peer.Id, CancellationToken.None);
                TestAssert.That(!fresh.HasUnexpectedFrame && !fresh.Connection.PrivateMediaSettingsMatched &&
                    fixture.Store.NativeMediaReceiveHistory(peer.Id).Count == 0,
                    "A new reader inherited authority before fresh settings receipts.");
            }
            try
            {
                await AwaitingAgreement();
                var current = fixture.Store.LoadPeers().Single(value => value.Id == peer.Id);
                var caps = PhoneCapabilities();
                caps["revision"] = current.CapabilityRevision + 1;
                await Metadata("capabilities.update", caps);
                await Metadata("grants.update", new JsonObject { ["revision"] = current.GrantRevision + 1, ["grants"] = TelefonProtocolContract.DesktopGrants() });
                await Metadata("personal_sync.settings", new JsonObject { ["format"] = 1, ["own_device"] = true });
                var probe = Hello();
                await Send(probe);
                var reply = await Read();
                TestAssert.That(reply["kind"]?.GetValue<string>() == "media_support.hello" &&
                    JsonNode.DeepEquals(Ack(probe), await Read()), "The new reader did not negotiate original support.");
                await Send(Ack(reply));
                var restored = await Read();
                TestAssert.That(restored["kind"]?.GetValue<string>() == MediaSyncSettings.Kind &&
                    JsonNode.DeepEquals(saved, restored["body"]), "The new reader did not propose the persisted WLAN settings.");
                await Send(Ack(restored));
                await AwaitingAgreement();
                await Metadata(MediaSyncSettings.Kind, saved!);
                await Barrier();
                TestAssert.That(fresh.Connection.PrivateMediaSettingsMatched && retired?.Invoke() != true,
                    "Fresh receipts failed to bind the new reader exclusively.");
                if (photoRecovery)
                {
                    var photoProbe = Hello();
                    photoProbe["body"]!["feature"] = "pc_image_batch_v3";
                    await Send(photoProbe);
                    var photoReply = await Read();
                    TestAssert.That(photoReply["body"]?["feature"]?.GetValue<string>() == "pc_image_batch_v3" &&
                        JsonNode.DeepEquals(Ack(photoProbe), await Read()), "The replacement reader did not negotiate photo support.");
                    await Send(Ack(photoReply));
                    await Barrier();
                    TestAssert.That(fresh.Connection.CapturePrivatePcImageDiscovery()?.Invoke() == true,
                        "The fresh reader did not receive its own photo ACK.");
                }
                await transferOriginals(Read, Send, fresh.Connection);
                await Send(new JsonObject { ["type"] = "close", ["reason"] = "normal" });
                await reader;
            }
            finally
            {
                online.Remove(peer.Id);
                fresh.Connection.Dispose();
                try { await reader; } catch (Exception error) when (error is IOException or OperationCanceledException or ObjectDisposedException) { }
            }
        }
        try
        {
            await fixture.Send(Hello(), sent++);
            await Ping(); // A saved paired peer does not by itself authorize discovery.
            var caps = PhoneCapabilities();
            await Control("capabilities.update", caps);
            await Control("grants.update", new JsonObject { ["revision"] = 1, ["grants"] = TelefonProtocolContract.DesktopGrants() });
            var probe = Hello();
            var malformed = Hello(); malformed["body"]!["feature"] = "image_batch";
            if (composed)
            {
                probe["created_ms"] = TelefonProtocolContract.Integer(probe["created_ms"]) + 150;
                probe["expires_ms"] = TelefonProtocolContract.Integer(probe["created_ms"]) + 10_000;
                await fixture.Send(probe, sent++);
                await Ping(); // No hello reply before the final current native receipt.
            }
            await Control("personal_sync.settings", new JsonObject { ["format"] = 1, ["own_device"] = true });
            if (!composed)
            {
                await fixture.Send(malformed, sent++);
                await Ping();
                await fixture.Send(probe, sent++);
            }
            var reply = await fixture.Read(received++);
            TestAssert.That(reply["kind"]!.GetValue<string>() == "media_support.hello" && !connection.NativeMediaSupportEstablished &&
                TelefonProtocolContract.Integer(reply["expires_ms"]) <= TelefonProtocolContract.Integer(probe["expires_ms"]),
                "A one-sided probe already authorized settings.");
            TestAssert.That(JsonNode.DeepEquals(Ack(probe), await fixture.Read(received++)), "Remote probe did not get its exact ACK.");
            var local = fixture.Store.LoadOrCreateIdentity();
            CryptographicOperations.ZeroMemory(local.PrivateKey);
            var remote = fixture.Peer.Id;
            var selected = MediaSyncSettings.Change(MediaSyncSettings.Create(remote), remote, local.Id, "enabled", JsonValue.Create(true)!);
            var pcImages = firstReceive is "pc_image_hello" or "pc_image_manual" or "pc_image_automatic" or "pc_image_recovery";
            var pcVideo = firstReceive is "pc_video_manual_entry" or "pc_video_recovery" or "pc_video_automatic_entry" or "pc_video_automatic_stop" or "pc_video_automatic_off";
            var pcMixedAutomatic = firstReceive is "pc_mixed_automatic" or "pc_mixed_automatic_stop";
            var pcMixed = firstReceive is "pc_mixed_preflight" or "pc_mixed_manual" || pcMixedAutomatic;
            selected = MediaSyncSettings.Change(selected, remote, local.Id, "direction", JsonValue.Create(pcImages || pcVideo || pcMixed ? "pc_to_phone" : "phone_to_pc")!);
            if (pcImages || pcVideo || pcMixed)
                selected = MediaSyncSettings.Change(selected, remote, local.Id, "collection_mode", JsonValue.Create("entire_collection")!);
            if (firstReceive == "video" || pcVideo)
                selected = MediaSyncSettings.Change(selected, remote, local.Id, "photos_enabled", JsonValue.Create(false)!);
            if (firstReceive is "video" or "mixed" || pcVideo || pcMixed)
                selected = MediaSyncSettings.Change(selected, remote, local.Id, "videos_enabled", JsonValue.Create(true)!);
            if (automatic is not null)
                selected = MediaSyncSettings.Change(selected, remote, local.Id, "auto_mode", JsonValue.Create("wifi")!);
            if (composed && OperatingSystem.IsWindows())
            {
                File.WriteAllText(fixture.Paths.TelefonStorageKey, Convert.ToBase64String(ProtectedData.Protect(
                    new byte[32], "magnolie-phone-storage-v1"u8.ToArray(), DataProtectionScope.CurrentUser)));
                fixture.Store.MergeNativeMediaSharedSettings(remote, fixture.Peer.PublicKey, selected);
            }
            await fixture.Send(Ack(reply), sent++);
            var privateFrames = new List<JsonObject> { malformed, probe, reply };
            JsonObject? restored = null;
            if (composed)
            {
                restored = await fixture.Read(received++);
                TestAssert.That(restored["kind"]?.GetValue<string>() == MediaSyncSettings.Kind &&
                    JsonNode.DeepEquals(restored["body"], fixture.Store.ReadNativeMediaSharedSettings(remote, fixture.Peer.PublicKey)) &&
                    !connection.PrivateMediaSettingsMatched, "A fresh original WLAN reader did not propose the saved setting, or inherited authority without receipts.");
            }
            await Ping();
            TestAssert.That(connection.NativeMediaSupportEstablished && !connection.MediaSharedControlsReady, "Support was missing or granted the media runtime.");
            Func<bool>? originalImport = null;
            if (OperatingSystem.IsWindows())
            {
                if (!composed)
                {
                    File.WriteAllText(fixture.Paths.TelefonStorageKey, Convert.ToBase64String(ProtectedData.Protect(
                        new byte[32], "magnolie-phone-storage-v1"u8.ToArray(), DataProtectionScope.CurrentUser)));
                    await Control(MediaSyncSettings.Kind, selected);
                }
                var echo = restored ?? await fixture.Read(received++);
                privateFrames.Add(echo);
                TestAssert.That(echo["kind"]!.GetValue<string>() == MediaSyncSettings.Kind, "Missing protected shared settings echo.");
                await fixture.Send(Ack(echo), sent++);
                await Ping();
                TestAssert.That(!connection.PrivateMediaSettingsMatched, "Settings ACK without identical echo meant agreement.");
                await Control(MediaSyncSettings.Kind, echo["body"]!.AsObject());
                await Ping();
                TestAssert.That(connection.PrivateMediaSettingsMatched && !connection.MediaSharedSettingsReady,
                    "Private settings failed to converge or created a legacy file intent.");
                var body = echo["body"]!.AsObject();
                if (pcImages || pcMixed)
                {
                    await VerifyPcImageHello(fixture, body, () => fixture.Read(received++), frame => fixture.Send(frame, sent++),
                        manual: firstReceive is "pc_image_manual" or "pc_image_recovery",
                        automatic: firstReceive == "pc_image_automatic" ? composition : null, Control, Ping,
                        firstReceive == "pc_image_recovery" ? Reconnect : null,
                         mixedPreflight: firstReceive == "pc_mixed_preflight", mixedManual: firstReceive == "pc_mixed_manual",
                         mixedAutomatic: pcMixedAutomatic ? composition : null, stopMixedAutomatic: firstReceive == "pc_mixed_automatic_stop");
                    return;
                }
                if (pcVideo)
                {
                    await VerifyPcVideoEntry(fixture, composition!, () => fixture.Read(received++),
                        frame => fixture.Send(frame, sent++), Control, Ping, firstReceive!,
                        firstReceive == "pc_video_recovery" ? Reconnect : null);
                    return;
                }
                originalImport = connection.CapturePrivateMediaPhoneImport(body);
                var foreign = MediaSyncSettings.Change(body, remote, local.Id, "direction", JsonValue.Create("two_way")!);
                TestAssert.That(originalImport?.Invoke() == true && connection.CapturePrivateMediaPhoneImport(foreign) is null,
                    "Original read witness was absent or admitted a different direction.");
                if (composed)
                {
                    async Task ObserveRefresh(string kind, JsonObject metadata, bool staysCurrent)
                    {
                        var applied = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
                        var release = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
                        beforeMetadataAck = async () =>
                        {
                            applied.TrySetResult();
                            await release.Task.WaitAsync(TimeSpan.FromSeconds(3));
                        };
                        var exchanging = Control(kind, metadata);
                        try
                        {
                            await applied.Task.WaitAsync(TimeSpan.FromSeconds(3));
                            TestAssert.That(connection.PrivateMediaSettingsMatched == staysCurrent && (originalImport?.Invoke() == true) == staysCurrent,
                                "The original Windows WLAN agreement changed incorrectly before metadata ACK.");
                        }
                        finally { beforeMetadataAck = null; release.TrySetResult(); }
                        await exchanging;
                    }
                    caps["revision"] = 2;
                    await ObserveRefresh("capabilities.update", caps, staysCurrent: true);
                    await ObserveRefresh("grants.update", new JsonObject { ["revision"] = 2, ["grants"] = TelefonProtocolContract.DesktopGrants() }, staysCurrent: true);
                    await Ping();
                    TestAssert.That(connection.PrivateMediaSettingsMatched && originalImport?.Invoke() == true,
                        "An equivalent metadata refresh retired the same original Windows WLAN agreement.");
                    var withdrawn = TelefonProtocolContract.DesktopGrants(); withdrawn["device_status"] = false;
                    await ObserveRefresh("grants.update", new JsonObject { ["revision"] = 3, ["grants"] = withdrawn }, staysCurrent: false);
                }
                if (firstReceive is not null) await VerifyFirstReceiveEntry(fixture, connection, remote, firstReceive, transfer, useDefaults, automatic,
                    () => fixture.Read(received++), frame => fixture.Send(frame, sent++),
                    automatic == "reconnect" ? Reconnect : null);
                if (automatic == "reconnect") return;
            }
            else
            {
                var proposal = Message(MediaSyncSettings.Kind, selected);
                privateFrames.Add(proposal);
                await fixture.Send(proposal, sent++);
                var rejection = Ack(proposal); rejection["status"] = "rejected"; rejection["error"] = "not_granted";
                TestAssert.That(JsonNode.DeepEquals(rejection, await fixture.Read(received++)), "Missing native DPAPI was not held.");
                await Ping();
                TestAssert.That(!connection.PrivateMediaSettingsMatched, "Linux stand-in granted protected Windows settings.");
            }
            await Control("personal_sync.settings", new JsonObject { ["format"] = 1, ["own_device"] = false });
            await Control("personal_sync.settings", new JsonObject { ["format"] = 1, ["own_device"] = true });
            await fixture.Send(Ack(reply), sent++);
            await fixture.Send(Hello(), sent++);
            await Ping();
            TestAssert.That(!connection.NativeMediaSupportEstablished && fixture.LegacyReceives == (composed ? 8 : 5),
                "Withdrawal was reversed or discovery entered the ordinary dispatcher.");
            TestAssert.That(!connection.PrivateMediaSettingsMatched &&
                (OperatingSystem.IsWindows() == fixture.Store.HasNativeMediaSharedSettings(remote)),
                "Withdrawal erased saved choices, stored choices without DPAPI or kept the old agreement current.");
            TestAssert.That(originalImport?.Invoke() != true, "A captured reader witness revived after withdrawal.");
            foreach (var frame in privateFrames)
            {
                var id = frame["message_id"]!.GetValue<string>();
                TestAssert.That(fixture.Store.OutboxMessage(fixture.Peer.Id, id) is null && !fixture.Store.ReceivedMatches(fixture.Peer.Id, frame),
                    "A private probe entered durable phone storage.");
            }
            await fixture.Send(new JsonObject { ["type"] = "close", ["reason"] = "normal" }, sent++);
            await run;
        }
        catch when (firstReceive == "pc_image_automatic")
        {
            Console.WriteLine($"Original WLAN reader at failure: {run.Status}; {run.Exception?.GetBaseException().Message}");
            throw;
        }
        finally
        {
            connection.Dispose();
            try { await run; } catch (Exception error) when (error is IOException or OperationCanceledException or ObjectDisposedException) { }
        }
    }

    private static async Task VerifyPcVideoEntry(PhoneCameraParentTests.Fixture fixture, TelefonCoordinator coordinator,
        Func<Task<JsonObject>> read, Func<JsonObject, Task> send, Func<string, JsonObject, Task> control,
        Func<Task> heartbeat, string scenario, Func<TelefonCoordinator, Dictionary<string, TelefonConnection>,
            Func<Func<Task<JsonObject>>, Func<JsonObject, Task>, TelefonConnection, Task>, Task>? reconnect)
    {
        var peer = fixture.Peer.Id;
        var book = new PersonalActorNativeSaveHost(Path.Combine(fixture.Paths.Root, "pc-video-book"),
            "{\"einstellungen\":{\"papierkorb\":{\"an\":true,\"tage\":0}}}");
        coordinator.NativeProducerBook = book.Snapshot;
        coordinator.NativeSavedBook = book.Saved;
        var online = (Dictionary<string, TelefonConnection>)typeof(TelefonCoordinator).GetField("online",
            System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!.GetValue(coordinator)!;
        online.Add(peer, fixture.Connection);
        try
        {
            var view = coordinator.NativeMediaUiStatus(peer);
            TestAssert.That(view["send_choice_kinds"] is JsonArray kinds && kinds.Count == 1 &&
                kinds[0]?.GetValue<string>() == "video" && view["send_consent"] is not null,
                "The matched WLAN video-only settings did not expose independent video SEND.");
            TestAssert.That(view["shared_start_version"] is null && !fixture.HasUnexpectedFrame &&
                !fixture.Store.ReadNativeMediaSendConsent(peer).Explicit &&
                fixture.Store.NativeMediaCollectionRoots(peer).Count == 0,
                "Viewing the video choice granted SEND, picked a root, or started work.");
            if (scenario is "pc_video_manual_entry" or "pc_video_recovery")
            {
                await DeviceFileOriginalImagesTests.VerifyManualAsync(fixture, coordinator, read, send, video: true,
                    reconnect: reconnect is null ? null : transfer => reconnect(coordinator, online, transfer));
                return;
            }
            var stop = scenario == "pc_video_automatic_stop";
            var off = scenario == "pc_video_automatic_off";
            var pcReceive = fixture.Store.ReadNativeMediaReceiveConsent(peer);
            pcReceive = fixture.Store.ChangeNativeMediaReceiveConsent(peer, pcReceive.Version, granted: false);
            async Task Agree(JsonObject proposal)
            {
                await send(new JsonObject { ["type"] = "ack", ["message_id"] = proposal["message_id"]!.DeepClone(),
                    ["status"] = "accepted", ["error"] = "none" });
                await control(MediaSyncSettings.Kind, proposal["body"]!.AsObject());
                await heartbeat();
            }
            var sendVersion = view["send_consent"]!["version"]!.GetValue<string>();
            var allowed = coordinator.ConfirmNativeMediaUiSendConsent(peer, sendVersion, false, true, () => true);
            var root = Path.Combine(fixture.Paths.Root, "deliberate-wlan-video-source");
            Directory.CreateDirectory(root);
            var originals = new Dictionary<string, byte[]> { ["original.mp4"] = DeviceFileOriginalImagesTests.OriginalMp4() };
            File.WriteAllBytes(Path.Combine(root, "original.mp4"), originals["original.mp4"]);
            var selected = coordinator.ChooseNativeMediaCollectionFolder(peer, "video", allowed["collection_sources_version"]!.GetValue<string>(),
                current => { current(); return DeviceFileNativeDirectory.OpenExisting(root); });
            await coordinator.RunNativeMediaAutomaticOnceAsync(peer, CancellationToken.None);
            TestAssert.That(!fixture.HasUnexpectedFrame && fixture.Store.NativeMediaSourceHistory(peer).Count == 0,
                "A selected folder and manual settings started a background pass.");
            var timingVersion = selected["shared_settings"]!["versions"]!["auto_mode"]!.GetValue<string>();
            await coordinator.ChangeNativeMediaUiSharedSettingAsync(peer, "auto_mode", JsonValue.Create("wifi")!, timingVersion);
            var proposal = await read();
            TestAssert.That(proposal["kind"]?.GetValue<string>() == MediaSyncSettings.Kind, "Missing WLAN settings proposal.");
            await coordinator.RunNativeMediaAutomaticOnceAsync(peer, CancellationToken.None);
            TestAssert.That(!fixture.HasUnexpectedFrame, "Unacknowledged WLAN choice started a pass.");
            await send(new JsonObject { ["type"] = "ack", ["message_id"] = proposal["message_id"]!.DeepClone(),
                ["status"] = "accepted", ["error"] = "none" });
            await heartbeat();
            await coordinator.RunNativeMediaAutomaticOnceAsync(peer, CancellationToken.None);
            TestAssert.That(!fixture.HasUnexpectedFrame, "WLAN choice without the matching echo started a pass.");
            await control(MediaSyncSettings.Kind, proposal["body"]!.AsObject());
            await heartbeat();
            using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(230));
            var scheduled = coordinator.RunNativeMediaAutomaticOnceAsync(peer, deadline.Token);
            try
            {
                var next = read();
                if (await Task.WhenAny(next, scheduled).WaitAsync(deadline.Token) == scheduled) await scheduled;
                var packet = DeviceFileControlEnvelope.Validate(await next.WaitAsync(deadline.Token), DateTimeOffset.UtcNow.ToUnixTimeMilliseconds());
                TestAssert.That(packet.Grants.SendFiles && !packet.Grants.ReceiveFiles &&
                    fixture.Store.NativeMediaSourceHistory(peer).Count == 0,
                    "The background setup did not wait for separate phone RECEIVE before creating a source.");
                await scheduled;
                await coordinator.RunNativeMediaAutomaticOnceAsync(peer, deadline.Token);
                TestAssert.That(!fixture.HasUnexpectedFrame && fixture.Store.NativeMediaSourceHistory(peer).Count == 0,
                    "A repeated background tick without phone RECEIVE started work.");
                var identity = fixture.Store.ReadFileIdentity();
                var phone = new NativeFileControlIdentity(peer, Convert.ToHexString(SHA256.HashData(fixture.Peer.PublicKey)).ToLowerInvariant());
                var desktop = new NativeFileControlPeer(identity.DeviceId, identity.IdentitySha256, new object(),
                    true, true, true, true, true, fixture.Peer.FilePairingEpoch);
                var phoneGrant = new NativeLocalFileGrant(new(1, new string('a', 64), false, true), new object(), true);
                using var controls = new NativeFileControlSession(phone, () => desktop, () => phoneGrant);
                controls.ObserveRemote(packet, desktop);
                var waiting = coordinator.NativeMediaUiStatus(peer);
                TestAssert.That(waiting["automatic_phase"]?.GetValue<string>() == "waiting_for_phone" &&
                    waiting["automatic_busy"]?.GetValue<bool>() == false && waiting["automatic"]?.GetValue<bool>() == true &&
                    fixture.Store.ReadNativeMediaReceiveConsent(peer) == pcReceive,
                    "Waiting for phone RECEIVE did not release the worker or depended on PC RECEIVE.");
                if (stop) TestAssert.That(coordinator.StopNativeMediaAutomatic(peer), "The waiting SEND could not be stopped.");
                if (off)
                {
                    var enabledVersion = waiting["shared_settings"]!["versions"]!["enabled"]!.GetValue<string>();
                    var disabled = await coordinator.ChangeNativeMediaUiSharedSettingAsync(peer, "enabled", JsonValue.Create(false)!, enabledVersion);
                    TestAssert.That(disabled["automatic_phase"]?.GetValue<string>() != "waiting_for_phone" &&
                        disabled["automatic"]?.GetValue<bool>() == false,
                        "Switching OFF retained the waiting video setup.");
                    await Agree(await read().WaitAsync(deadline.Token));
                }
                var echoed = controls.Packet();
                controls.MarkSent(echoed);
                await send(DeviceFileControlEnvelope.Create(echoed, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()));
                var answer = DeviceFileControlEnvelope.Validate(await read().WaitAsync(deadline.Token), DateTimeOffset.UtcNow.ToUnixTimeMilliseconds());
                controls.ObserveRemote(answer, desktop);
                await heartbeat();
                scheduled = coordinator.RunNativeMediaAutomaticOnceAsync(peer, deadline.Token);
                if (stop || off)
                {
                    await scheduled;
                    TestAssert.That(!answer.Grants.SendFiles && !fixture.HasUnexpectedFrame &&
                        fixture.Store.NativeMediaSourceHistory(peer).Count == 0,
                        "A delayed RECEIVE echo revived the stopped video pass.");
                    if (stop)
                    {
                        foreach (var mode in new[] { "manual", "wifi" })
                        {
                            var timing = coordinator.NativeMediaUiStatus(peer)["shared_settings"]!["versions"]!["auto_mode"]!.GetValue<string>();
                            await coordinator.ChangeNativeMediaUiSharedSettingAsync(peer, "auto_mode", JsonValue.Create(mode)!, timing);
                            await Agree(await read().WaitAsync(deadline.Token));
                        }
                        TestAssert.That(coordinator.NativeMediaUiStatus(peer)["automatic"]?.GetValue<bool>() == true &&
                            !fixture.HasUnexpectedFrame && fixture.Store.NativeMediaSourceHistory(peer).Count == 0,
                            "A deliberate fresh WLAN choice did not resume the paused scheduler or started outside its tick.");
                    }
                    return;
                }
                var competingTick = coordinator.RunNativeMediaAutomaticOnceAsync(peer, deadline.Token);
                await DeviceFileOriginalImagesTests.VerifyTransferAsync(fixture, read, send, true, originals, root,
                    scheduled, deadline, controls);
                await competingTick;
                var retained = fixture.Store.NativeMediaSourceHistory(peer).Single();
                await coordinator.RunNativeMediaAutomaticOnceAsync(peer, CancellationToken.None);
                TestAssert.That(fixture.Store.NativeMediaSourceHistory(peer).Single() == retained && !fixture.HasUnexpectedFrame,
                    "The same confirmed WLAN settings started a second transfer after local END.");
            }
            finally
            {
                deadline.Cancel();
                try { await scheduled; } catch (OperationCanceledException) { }
            }
        }
        finally { online.Remove(peer); }
    }

    private static async Task VerifyPcImageHello(PhoneCameraParentTests.Fixture fixture, JsonObject settings,
        Func<Task<JsonObject>> read, Func<JsonObject, Task> send, bool manual, TelefonCoordinator? automatic,
        Func<string, JsonObject, Task> control, Func<Task> heartbeat,
        Func<TelefonCoordinator, Dictionary<string, TelefonConnection>,
            Func<Func<Task<JsonObject>>, Func<JsonObject, Task>, TelefonConnection, Task>, Task>? reconnect,
        bool mixedPreflight = false, bool mixedManual = false, TelefonCoordinator? mixedAutomatic = null, bool stopMixedAutomatic = false)
    {
        var remote = fixture.Peer.Id;
        using var ownedCoordinator = automatic is null && mixedAutomatic is null
            ? new TelefonCoordinator(fixture.Paths, (_, _) => Task.CompletedTask, dataStore: fixture.Store, localOnly: true) : null;
        var coordinator = mixedAutomatic ?? automatic ?? ownedCoordinator!;
        var book = new PersonalActorNativeSaveHost(Path.Combine(fixture.Paths.Root, "pc-image-book"),
            "{\"einstellungen\":{\"papierkorb\":{\"an\":true,\"tage\":0}}}");
        coordinator.NativeProducerBook = book.Snapshot;
        coordinator.NativeSavedBook = book.Saved;
        var online = (Dictionary<string, TelefonConnection>)typeof(TelefonCoordinator).GetField("online",
            System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!.GetValue(coordinator)!;
        online.Add(remote, fixture.Connection);
        try
        {
            var initial = coordinator.NativeMediaUiStatus(remote);
            TestAssert.That(initial["shared_matched"]?.GetValue<bool>() == true &&
                initial["send_consent"] is null && initial["shared_start_version"] is null &&
                fixture.Connection.CapturePrivateMediaPhoneImport(settings) is null,
                "Settings agreement alone projected a transfer or local SEND.");
            var probe = Message("media_support.hello", new JsonObject { ["format"] = 1, ["feature"] = "pc_image_batch_v3" });
            probe["expires_ms"] = TelefonProtocolContract.Integer(probe["created_ms"]) + 10_000;
            var ping = new JsonObject { ["type"] = "ping", ["ping_id"] = Guid.NewGuid().ToString("D"),
                ["sent_ms"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() };
            async Task AssertIgnored(JsonObject frame)
            {
                var pong = ping.DeepClone().AsObject();
                pong["type"] = "pong";
                await send(frame);
                await send(ping);
                TestAssert.That(JsonNode.DeepEquals(pong, await read()) && fixture.Connection.CapturePrivatePcImageDiscovery() is null,
                    "An unavailable or invalid image probe altered the reader.");
            }
            if (!fixture.Connection.NativePcImageBatchChecked)
            {
                await AssertIgnored(probe);
                fixture.Connection.NativePcImageBatchChecked = true;
            }
            var expired = probe.DeepClone().AsObject();
            expired["created_ms"] = TelefonProtocolContract.Integer(probe["created_ms"]) - 11_000;
            expired["expires_ms"] = TelefonProtocolContract.Integer(probe["created_ms"]) - 1_000;
            await AssertIgnored(expired);
            await send(probe);
            await send(ping);
            var reply = await read();
            TestAssert.That(reply["kind"]?.GetValue<string>() == "media_support.hello" &&
                reply["body"]?["feature"]?.GetValue<string>() == "pc_image_batch_v3" &&
                TelefonProtocolContract.Integer(reply["expires_ms"]) <= TelefonProtocolContract.Integer(probe["expires_ms"]),
                $"The original Windows reader did not negotiate Format 3 photo output; first reply: {reply["type"]}.");
            var ack = await read();
            TestAssert.That(JsonNode.DeepEquals(ack["message_id"], probe["message_id"]) &&
                ack["status"]?.GetValue<string>() == "accepted", "The image probe did not receive its own ACK.");
            ping["type"] = "pong";
            TestAssert.That(JsonNode.DeepEquals(ping, await read()) &&
                fixture.Connection.CapturePrivatePcImageDiscovery() is null &&
                coordinator.NativeMediaUiStatus(remote)["send_consent"] is null,
                "The image lane projected SEND before both support receipts.");
            await send(new JsonObject { ["type"] = "ack", ["message_id"] = reply["message_id"]!.DeepClone(),
                ["status"] = "accepted", ["error"] = "none" });
            ping["type"] = "ping";
            await send(ping);
            ping["type"] = "pong";
            TestAssert.That(JsonNode.DeepEquals(ping, await read()), "The image lane did not remain on the original reader.");
            var witness = fixture.Connection.CapturePrivatePcImageDiscovery();
            TestAssert.That(witness?.Invoke() == true && fixture.Connection.PrivateMediaSettingsMatched &&
                !fixture.Store.ReadNativeMediaSendConsent(remote).Explicit,
                "The distinct image ACK was not scoped to discovery on this original session.");
            ping["type"] = "ping";
            await send(probe);
            await send(ping);
            ping["type"] = "pong";
            TestAssert.That(JsonNode.DeepEquals(ping, await read()) && witness?.Invoke() == true,
                "A repeated image probe renewed or retired the original witness.");
            TestAssert.That(fixture.Store.OutboxMessage(remote, reply["message_id"]!.GetValue<string>()) is null &&
                !fixture.Store.ReceivedMatches(remote, probe), "An image support handshake entered durable storage.");
            if (mixedPreflight) await VerifyMixedPreflight(fixture, settings, read, send, heartbeat);
            if (mixedManual || mixedAutomatic is not null)
                await VerifyMixedPass(fixture, coordinator, settings, read, send, heartbeat, mixedAutomatic is null ? null : control, stopMixedAutomatic);
            if (manual) await DeviceFileOriginalImagesTests.VerifyManualAsync(fixture, coordinator, read, send,
                reconnect: reconnect is null ? null : transfer => reconnect(coordinator, online, transfer));
            if (automatic is not null) await VerifyPcImageAutomaticExport(fixture, automatic, read, send, control, heartbeat);
            fixture.Connection.Dispose();
            TestAssert.That(witness?.Invoke() != true, "A disconnected reader retained image discovery.");
        }
        finally { online.Remove(remote); }
    }

    private static async Task VerifyMixedPass(PhoneCameraParentTests.Fixture fixture, TelefonCoordinator coordinator,
        JsonObject settings, Func<Task<JsonObject>> read, Func<JsonObject, Task> send, Func<Task> heartbeat,
        Func<string, JsonObject, Task>? control, bool stopAutomatic)
    {
        var peer = fixture.Peer.Id;
        var offered = coordinator.NativeMediaUiStatus(peer);
        var withPhotoConsent = coordinator.ConfirmNativeMediaUiSendConsent(peer,
            offered["send_consent"]!["version"]!.GetValue<string>(), photos: true, videos: false, () => true);
        TestAssert.That(withPhotoConsent["shared_start_version"] is null, "One SEND choice exposed a mixed start.");
        var allowed = coordinator.ConfirmNativeMediaUiSendConsent(peer,
            withPhotoConsent["send_consent"]!["version"]!.GetValue<string>(), photos: true, videos: true, () => true);
        var sourceVersion = allowed["collection_sources_version"]!.GetValue<string>();
        var photos = Path.Combine(fixture.Paths.Root, "explicit-mixed-photos");
        var videos = Path.Combine(fixture.Paths.Root, "explicit-mixed-videos");
        Directory.CreateDirectory(photos);
        Directory.CreateDirectory(videos);
        var png = DeviceFileSourceSendTests.PaddedPng(length: 128);
        var mp4 = DeviceFileOriginalImagesTests.OriginalMp4();
        File.WriteAllBytes(Path.Combine(photos, "original.png"), png);
        File.WriteAllBytes(Path.Combine(videos, "original.mp4"), mp4);
        var one = coordinator.ChooseNativeMediaCollectionFolder(peer, "images", sourceVersion,
            current => { current(); return DeviceFileNativeDirectory.OpenExisting(photos); });
        TestAssert.That(one["shared_start_version"] is null && !fixture.HasUnexpectedFrame, "A single source root started work.");
        var both = coordinator.ChooseNativeMediaCollectionFolder(peer, "video", sourceVersion,
            current => { current(); return DeviceFileNativeDirectory.OpenExisting(videos); });
        TestAssert.That(both["private_pc_mixed_manual_start"]?.GetValue<bool>() == true && !fixture.HasUnexpectedFrame &&
            !Directory.Exists(Path.Combine(photos, "Backup")) && !Directory.Exists(Path.Combine(videos, "Backup")),
            "Root selection started a worker or failed to advertise the explicit mixed action.");
        var request = NativeMediaUiRequest.Parse(new JsonObject { ["cmd"] = "telefon_medien", ["device_id"] = peer,
            ["requestId"] = Guid.NewGuid().ToString("D"), ["action"] = "sync_shared", ["version"] = both["shared_start_version"]!.DeepClone() });
        using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(220));
        Task Tick() => coordinator.RunNativeMediaAutomaticOnceAsync(peer, deadline.Token);
        if (control is not null)
        {
            await Tick();
            TestAssert.That(!fixture.HasUnexpectedFrame, "Viewing or choosing roots armed a mixed WLAN pass.");
            var timing = both["shared_settings"]!["versions"]!["auto_mode"]!.GetValue<string>();
            await coordinator.ChangeNativeMediaUiSharedSettingAsync(peer, "auto_mode", JsonValue.Create("wifi")!, timing);
            var proposal = await read().WaitAsync(deadline.Token);
            settings = proposal["body"]!.AsObject();
            await Tick();
            TestAssert.That(!fixture.HasUnexpectedFrame, "An unacknowledged mixed WLAN setting started SEND.");
            await send(new JsonObject { ["type"] = "ack", ["message_id"] = proposal["message_id"]!.DeepClone(),
                ["status"] = "accepted", ["error"] = "none" });
            await heartbeat();
            await Tick();
            TestAssert.That(!fixture.HasUnexpectedFrame, "A mixed WLAN ACK without the echo started SEND.");
            await control(MediaSyncSettings.Kind, settings);
            await heartbeat();
        }
        var pass = control is null ? coordinator.RunNativeMediaUiSharedAsync(request, deadline.Token) : Tick();
        try
        {
            long Now() => DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
            var local = fixture.Store.ReadFileIdentity();
            var identity = new NativeFileControlIdentity(peer, Convert.ToHexString(SHA256.HashData(fixture.Peer.PublicKey)).ToLowerInvariant());
            var desktop = new NativeFileControlPeer(local.DeviceId, local.IdentitySha256, new object(),
                true, true, true, true, true, fixture.Peer.FilePairingEpoch);
            var grant = new NativeLocalFileGrant(new(1, new string('a', 64), false, true), new object(), true);
            using var controls = new NativeFileControlSession(identity, () => desktop, () => grant);
            controls.ObserveRemote(DeviceFileControlEnvelope.Validate(await read().WaitAsync(deadline.Token), Now()), desktop);
            if (control is not null)
            {
                await pass.WaitAsync(deadline.Token);
                TestAssert.That(coordinator.NativeMediaUiStatus(peer)["automatic_phase"]?.GetValue<string>() == "waiting_for_phone" &&
                    fixture.Store.NativeMediaSourceHistory(peer).Count == 0, "Mixed SEND did not wait for the actual phone echo.");
            }
            var echo = controls.Packet();
            controls.MarkSent(echo);
            await send(DeviceFileControlEnvelope.Create(echo, Now()));
            controls.ObserveRemote(DeviceFileControlEnvelope.Validate(await read().WaitAsync(deadline.Token), Now()), desktop);
            if (control is not null)
            {
                pass = Tick();
                var photoOnly = await read().WaitAsync(deadline.Token);
                TestAssert.That(photoOnly["kind"]?.GetValue<string>() == DeviceFileMixedPreflight.RequestKind,
                    "The first RECEIVE revision bypassed the joint preflight.");
                await pass.WaitAsync(deadline.Token); // The peer has not granted video; no positive result.
                await Tick();
                TestAssert.That(!fixture.HasUnexpectedFrame && fixture.Store.NativeMediaSourceHistory(peer).Count == 0 &&
                    !Directory.Exists(Path.Combine(photos, "Backup")) && !Directory.Exists(Path.Combine(videos, "Backup")),
                    "Photo RECEIVE alone retried the request or opened a media source.");
                if (stopAutomatic)
                    TestAssert.That(coordinator.StopNativeMediaAutomatic(peer), "STOP could not retire the waiting mixed WLAN choice.");
                grant = new(new(2, new string('b', 64), false, true), grant.Owner, handlersReady: true);
                echo = controls.Packet();
                controls.MarkSent(echo);
                await send(DeviceFileControlEnvelope.Create(echo, Now()));
                var newEcho = DeviceFileControlEnvelope.Validate(await read().WaitAsync(deadline.Token), Now());
                controls.ObserveRemote(newEcho, desktop);
                if (stopAutomatic)
                {
                    TestAssert.That(!newEcho.Grants.SendFiles, "STOP left SEND granted after a fresh phone RECEIVE.");
                    await control(MediaSyncSettings.Kind, settings);
                    await heartbeat();
                    await Tick();
                    var stopped = coordinator.NativeMediaUiStatus(peer);
                    TestAssert.That(stopped["automatic_phase"]?.GetValue<string>() == "paused" &&
                        stopped["automatic"]?.GetValue<bool>() != true && !fixture.HasUnexpectedFrame &&
                        fixture.Store.NativeMediaSourceHistory(peer).Count == 0 &&
                        !Directory.Exists(Path.Combine(photos, "Backup")) && !Directory.Exists(Path.Combine(videos, "Backup")),
                        "A later RECEIVE revision or repeat of the WLAN settings revived the stopped mixed pass.");
                    return;
                }
                pass = Tick();
            }
            var preflight = await read().WaitAsync(deadline.Token);
            var ready = DeviceFileMixedPreflightTests.Ready(preflight, Now());
            DeviceFileMixedPreflight.RequireResult(ready, preflight, settings, controls.Binding(new string('0', 64))!, Now());
            await heartbeat();
            TestAssert.That(!pass.IsCompleted && fixture.Store.NativeMediaSourceHistory(peer).Count == 0,
                "The mixed action opened a media source before both phone choices were confirmed.");
            await send(ready);
            await DeviceFileOriginalImagesTests.VerifyTransferAsync(fixture, read, send, false, new() { ["original.png"] = png },
                photos, pass, deadline, controls, anotherMedium: true);
            await DeviceFileOriginalImagesTests.VerifyTransferAsync(fixture, read, send, true, new() { ["original.mp4"] = mp4 },
                videos, pass, deadline, controls);
            if (control is not null)
            {
                var history = fixture.Store.NativeMediaSourceHistory(peer);
                await Tick();
                TestAssert.That(history.SequenceEqual(fixture.Store.NativeMediaSourceHistory(peer)) && !fixture.HasUnexpectedFrame,
                    "A consumed mixed WLAN choice started a second pass.");
            }
        }
        finally
        {
            deadline.Cancel();
            try { await pass.WaitAsync(TimeSpan.FromSeconds(10)); } catch { }
        }
    }

    private static async Task VerifyMixedPreflight(PhoneCameraParentTests.Fixture fixture, JsonObject settings,
        Func<Task<JsonObject>> read, Func<JsonObject, Task> send, Func<Task> heartbeat)
    {
        var connection = fixture.Connection;
        long Now() => DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        var nativeCurrent = true;
        Task Confirm() => connection.ConfirmMixedPcMediaAsync(settings, () => Volatile.Read(ref nativeCurrent), CancellationToken.None);
        await TestAssert.ThrowsAsync<InvalidDataException>(Confirm, "Missing file controls admitted a mixed request.");
        var identity = fixture.Store.ReadFileIdentity();
        var peer = fixture.Peer;
        var phone = new NativeFileControlIdentity(peer.Id, Convert.ToHexString(SHA256.HashData(peer.PublicKey)).ToLowerInvariant());
        var pc = new NativeFileControlPeer(identity.DeviceId, identity.IdentitySha256, new object(),
            true, true, true, true, true, peer.FilePairingEpoch);
        var phoneGrant = new NativeLocalFileGrant(new(1, new string('a', 64), false, true), new object(), true);
        using var controls = new NativeFileControlSession(phone, () => pc, () => phoneGrant);
        var pcGrant = new NativeLocalFileGrant(new(1, new string('b', 64), true, false), new object(), true);
        connection.OpenNativeFileControls(() => pcGrant);
        await connection.SendNativeFileControlsAsync();
        controls.ObserveRemote(DeviceFileControlEnvelope.Validate(await read(), Now()), pc);
        var packet = controls.Packet();
        controls.MarkSent(packet);
        await send(DeviceFileControlEnvelope.Create(packet, Now()));
        controls.ObserveRemote(DeviceFileControlEnvelope.Validate(await read(), Now()), pc);
        await heartbeat();
        var binding = controls.Binding(new string('0', 64))!;

        var attempt = Confirm();
        var request = await read();
        var result = DeviceFileMixedPreflightTests.Ready(request, Now());
        DeviceFileMixedPreflight.RequireResult(result, request, settings, binding, Now());
        await TestAssert.ThrowsAsync<InvalidDataException>(Confirm, "A second request overlapped the original.");
        var wrong = result.DeepClone().AsObject();
        wrong["body"]!["request_id"] = Guid.NewGuid().ToString("D");
        await send(wrong);
        await heartbeat();
        TestAssert.That(!attempt.IsCompleted, "An unrelated wire result satisfied the mixed request.");
        await send(result);
        await attempt.WaitAsync(TimeSpan.FromSeconds(3));
        await send(result);
        await heartbeat();
        TestAssert.That(fixture.Store.OutboxMessage(peer.Id, request["message_id"]!.GetValue<string>()) is null &&
            !fixture.Store.ReceivedMatches(peer.Id, result) && fixture.Store.NativeMediaSourceHistory(peer.Id).Count == 0,
            "Metadata entered durable storage or opened a file worker.");

        var stopped = Confirm();
        var oldRequest = await read();
        connection.RevokeNativeMediaUiConsent();
        await TestAssert.ThrowsAsync<OperationCanceledException>(() => stopped.WaitAsync(TimeSpan.FromSeconds(3)),
            "STOP left the original setup waiting.");
        await send(DeviceFileMixedPreflightTests.Ready(oldRequest, Now()));
        await heartbeat();
        var withdrawn = Confirm();
        var changed = await read();
        Volatile.Write(ref nativeCurrent, false);
        await send(DeviceFileMixedPreflightTests.Ready(changed, Now()));
        await heartbeat();
        TestAssert.That(!withdrawn.IsCompleted, "Withdrawn native authority accepted a result.");
        connection.RevokeNativeMediaUiConsent();
        await TestAssert.ThrowsAsync<OperationCanceledException>(() => withdrawn.WaitAsync(TimeSpan.FromSeconds(3)),
            "The withdrawn original setup did not stop.");
    }

    private static async Task VerifyPcImageAutomaticExport(PhoneCameraParentTests.Fixture fixture, TelefonCoordinator coordinator,
        Func<Task<JsonObject>> read, Func<JsonObject, Task> send, Func<string, JsonObject, Task> control, Func<Task> heartbeat)
    {
        var peer = fixture.Peer.Id;
        var pcReceive = fixture.Store.ChangeNativeMediaReceiveConsent(peer,
            fixture.Store.ReadNativeMediaReceiveConsent(peer).Version, granted: false);
        var view = coordinator.NativeMediaUiStatus(peer);
        var sendVersion = view["send_consent"]!["version"]!.GetValue<string>();
        var allowed = coordinator.ConfirmNativeMediaUiSendConsent(peer, sendVersion, true, false, () => true);
        var root = Path.Combine(fixture.Paths.Root, "deliberate-wlan-image-source");
        Directory.CreateDirectory(root);
        var originals = new Dictionary<string, byte[]> {
            ["first.png"] = DeviceFileSourceSendTests.PaddedPng(length: 128),
            ["second.png"] = DeviceFileSourceSendTests.PaddedPng(length: 256)
        };
        foreach (var (name, bytes) in originals) File.WriteAllBytes(Path.Combine(root, name), bytes);
        var selected = coordinator.ChooseNativeMediaCollectionFolder(peer, "images",
            allowed["collection_sources_version"]!.GetValue<string>(),
            current => { current(); return DeviceFileNativeDirectory.OpenExisting(root); });
        await coordinator.RunNativeMediaAutomaticOnceAsync(peer, CancellationToken.None);
        TestAssert.That(!fixture.HasUnexpectedFrame, "Manual photo settings or selecting a folder triggered a background run.");
        var timing = selected["shared_settings"]!["versions"]!["auto_mode"]!.GetValue<string>();
        await coordinator.ChangeNativeMediaUiSharedSettingAsync(peer, "auto_mode", JsonValue.Create("wifi")!, timing);
        var proposal = await read();
        await coordinator.RunNativeMediaAutomaticOnceAsync(peer, CancellationToken.None);
        TestAssert.That(!fixture.HasUnexpectedFrame, "An unacknowledged photo WLAN choice started a pass.");
        await send(new JsonObject { ["type"] = "ack", ["message_id"] = proposal["message_id"]!.DeepClone(),
            ["status"] = "accepted", ["error"] = "none" });
        await heartbeat();
        await coordinator.RunNativeMediaAutomaticOnceAsync(peer, CancellationToken.None);
        TestAssert.That(!fixture.HasUnexpectedFrame, "A photo WLAN ACK without the matching echo started a pass.");
        await control(MediaSyncSettings.Kind, proposal["body"]!.AsObject());
        await heartbeat();
        await coordinator.RunNativeMediaAutomaticOnceAsync(peer, CancellationToken.None);
        TestAssert.That(fixture.HasUnexpectedFrame, "Confirmed WLAN photo settings did not prepare SEND with settings closed.");
        var packet = DeviceFileControlEnvelope.Validate(await read(), DateTimeOffset.UtcNow.ToUnixTimeMilliseconds());
        TestAssert.That(packet.Grants.SendFiles && !packet.Grants.ReceiveFiles && fixture.Store.NativeMediaSourceHistory(peer).Count == 0,
            "The photo background setup did not wait for independent phone RECEIVE.");
        using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(230));
        await coordinator.RunNativeMediaAutomaticOnceAsync(peer, deadline.Token);
        var waiting = coordinator.NativeMediaUiStatus(peer);
        TestAssert.That(!fixture.HasUnexpectedFrame && waiting["automatic_phase"]?.GetValue<string>() == "waiting_for_phone" &&
            waiting["automatic_busy"]?.GetValue<bool>() == false && waiting["automatic"]?.GetValue<bool>() == true &&
            fixture.Store.NativeMediaSourceHistory(peer).Count == 0 &&
            fixture.Store.ReadNativeMediaReceiveConsent(peer) == pcReceive,
            "Waiting for photo RECEIVE created a source or depended on PC RECEIVE.");
        var identity = fixture.Store.ReadFileIdentity();
        var phone = new NativeFileControlIdentity(peer, Convert.ToHexString(SHA256.HashData(fixture.Peer.PublicKey)).ToLowerInvariant());
        var desktop = new NativeFileControlPeer(identity.DeviceId, identity.IdentitySha256, new object(),
            true, true, true, true, true, fixture.Peer.FilePairingEpoch);
        var phoneGrant = new NativeLocalFileGrant(new(1, new string('a', 64), false, true), new object(), true);
        using var controls = new NativeFileControlSession(phone, () => desktop, () => phoneGrant);
        controls.ObserveRemote(packet, desktop);
        var echoed = controls.Packet();
        controls.MarkSent(echoed);
        await send(DeviceFileControlEnvelope.Create(echoed, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()));
        controls.ObserveRemote(DeviceFileControlEnvelope.Validate(await read().WaitAsync(deadline.Token),
            DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()), desktop);
        await heartbeat();
        // Native preparation also does synchronous file I/O. Keep the
        // encrypted phone reader servicing heartbeats while it runs.
        var pass = Task.Run(() => coordinator.RunNativeMediaAutomaticOnceAsync(peer, deadline.Token), deadline.Token);
        await DeviceFileOriginalImagesTests.VerifyTransferAsync(fixture, read, send, false, originals, root, pass, deadline, controls);
        var retained = fixture.Store.NativeMediaSourceHistory(peer).Single();
        await coordinator.RunNativeMediaAutomaticOnceAsync(peer, CancellationToken.None);
        TestAssert.That(fixture.Store.NativeMediaSourceHistory(peer).Single() == retained && !fixture.HasUnexpectedFrame &&
            fixture.Store.ReadNativeMediaReceiveConsent(peer) == pcReceive,
            "The same WLAN photo setting exported twice or changed PC RECEIVE.");
    }

    private static async Task VerifyFirstReceiveEntry(PhoneCameraParentTests.Fixture fixture, TelefonConnection connection,
        string remote, string mediaType, bool transfer, bool useDefaults, string? automaticScenario, Func<Task<JsonObject>> read, Func<JsonObject, Task> send,
        Func<TelefonCoordinator, Dictionary<string, TelefonConnection>,
            Func<Func<Task<JsonObject>>, Func<JsonObject, Task>, TelefonConnection, Task>, Task>? reconnect)
    {
        var automatic = automaticScenario is not null;
        using var coordinator = new TelefonCoordinator(fixture.Paths, (_, _) => Task.CompletedTask, dataStore: fixture.Store, localOnly: true);
        var book = new PersonalActorNativeSaveHost(Path.Combine(fixture.Paths.Root, "first-receive-book"),
            "{\"einstellungen\":{\"papierkorb\":{\"an\":true,\"tage\":0}}}");
        coordinator.NativeProducerBook = book.Snapshot;
        coordinator.NativeSavedBook = book.Saved;
        var online = (Dictionary<string, TelefonConnection>)typeof(TelefonCoordinator).GetField("online",
            System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!.GetValue(coordinator)!;
        online.Add(remote, connection);
        var generated = new Dictionary<string, NativeMediaDestination>();
        try
        {
            var videoOnly = mediaType == "video";
            var mixed = mediaType == "mixed";
            var readType = mixed ? "video" : mediaType;
            var before = fixture.Store.ReadNativeMediaReceiveConsent(remote);
            var state = coordinator.NativeMediaUiStatus(remote);
            TestAssert.That(state[automatic ? "automatic_receive_setup" : "manual_receive_setup"]?.GetValue<bool>() == true &&
                state["shared_start_version"] is not null,
                $"The original encrypted WLAN reader agreed but did not expose a first-receive UI action for {mediaType}.");
            TestAssert.That(!before.Granted && fixture.Store.ReadNativeMediaReceiveConsent(remote) == before &&
                fixture.Store.ReadNativeMediaPreferences(remote).Version is null &&
                fixture.Store.ReadNativeMediaDestination(remote, "images") is null &&
                fixture.Store.ReadNativeMediaDestination(remote, "video") is null,
                "Viewing agreed settings granted RECEIVE or opened a destination.");
            if (automatic)
            {
                await coordinator.RunNativeMediaAutomaticOnceAsync(remote, CancellationToken.None);
                TestAssert.That(!fixture.HasUnexpectedFrame && fixture.Store.ReadNativeMediaReceiveConsent(remote) == before &&
                    fixture.Store.ReadNativeMediaPreferences(remote).Version is null, "A shared Wi-Fi choice started background work before explicit setup.");
            }
            if (mediaType == "settings")
            {
                var version = state["shared_settings"]!["versions"]!["enabled"]!.GetValue<string>();
                TestAssert.That(state["original_settings_editable"]?.GetValue<bool>() == true, "Original shared settings are read-only.");
                var changed = await coordinator.ChangeNativeMediaUiSharedSettingAsync(remote, "enabled", JsonValue.Create(false)!, version);
                var frame = await read();
                TestAssert.That(frame["kind"]?.GetValue<string>() == MediaSyncSettings.Kind &&
                    !MediaSyncSettings.Configured(frame["body"]!.AsObject())["enabled"]!.GetValue<bool>() &&
                    changed["shared_start_version"] is null && !connection.PrivateMediaSettingsMatched,
                    "Switching OFF did not send only the shared choice or left the previous agreement usable.");
                await DeviceFileConnectionSourcesTests.FailsAsync<InvalidDataException>(
                    coordinator.ChangeNativeMediaUiSharedSettingAsync(remote, "enabled", JsonValue.Create(true)!, version),
                    "A stale field version overwrote the OFF decision.");
                await send(new JsonObject { ["type"] = "ack", ["message_id"] = frame["message_id"]!.DeepClone(),
                    ["status"] = "accepted", ["error"] = "none" });
                var echo = Message(MediaSyncSettings.Kind, frame["body"]!.AsObject());
                await send(echo);
                var reply = await read();
                TestAssert.That(JsonNode.DeepEquals(reply["message_id"], echo["message_id"]) && reply["status"]?.GetValue<string>() == "accepted",
                    "The original reader did not acknowledge the matching echo.");
                var ping = new JsonObject { ["type"] = "ping", ["ping_id"] = Guid.NewGuid().ToString("D"), ["sent_ms"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() };
                await send(ping);
                TestAssert.That((await read())["type"]?.GetValue<string>() == "pong" &&
                    connection.PrivateMediaSettingsMatched && coordinator.NativeMediaUiStatus(remote)["shared_start_version"] is null &&
                    fixture.Store.ReadNativeMediaReceiveConsent(remote) == before && fixture.Store.OutboxMessage(remote, frame["message_id"]!.GetValue<string>()) is null &&
                    fixture.Store.NativeMediaReceiveHistory(remote).Count == 0,
                    "Converged OFF changed local RECEIVE, queued legacy traffic or started a native worker.");
                return;
            }
            var targets = new Dictionary<string, NativeMediaDestination>();
            var expectedPaths = new Dictionary<string, string>();
            foreach (var kind in mixed ? new[] { "images", "video" } : new[] { mediaType })
            {
                if (useDefaults)
                {
                    var parent = Environment.GetFolderPath(kind == "images" ? Environment.SpecialFolder.MyPictures : Environment.SpecialFolder.MyVideos);
                    var expected = Path.Combine(parent, fixture.Peer.Name + (kind == "images" ? "-Fotos" : "-Videos"));
                    var shown = state[kind == "images" ? "pictures" : "video_destination"];
                    TestAssert.That(Path.IsPathFullyQualified(parent) && Directory.Exists(parent) &&
                        shown?["display_path"]?.GetValue<string>() == expected && shown?["default"]?.GetValue<bool>() == true &&
                        !Directory.Exists(expected), "Viewing settings created or misreported the native reserved test default.");
                    expectedPaths.Add(kind, expected);
                    continue;
                }
                var target = Path.Combine(fixture.Paths.Root, "native-first-" + kind);
                Directory.CreateDirectory(target);
                using var root = DeviceFileNativeDirectory.OpenExistingForReceive(target);
                targets.Add(kind, fixture.Store.SetNativeMediaDestination(remote, kind, null, root));
            }
            var request = new JsonObject { ["cmd"] = "telefon_medien", ["device_id"] = remote,
                ["requestId"] = Guid.NewGuid().ToString("D"), ["action"] = "sync_shared", ["version"] = state["shared_start_version"]!.DeepClone() };
            var unbound = request.DeepClone().AsObject(); unbound["version"] = new string('0', 64);
            TestAssert.Throws<InvalidDataException>(() => coordinator.RunNativeMediaUiSharedAsync(
                NativeMediaUiRequest.Parse(unbound), CancellationToken.None), "A forged start version wrote an initial RECEIVE grant.");
            using var stop = new CancellationTokenSource(TimeSpan.FromSeconds(transfer ? 45 : 8));
            var pass = coordinator.RunNativeMediaUiSharedAsync(NativeMediaUiRequest.Parse(request), stop.Token);
            var localIdentity = fixture.Store.ReadFileIdentity();
            var phoneIdentity = new NativeFileControlIdentity(remote, Convert.ToHexString(SHA256.HashData(fixture.Peer.PublicKey)).ToLowerInvariant());
            var desktop = new NativeFileControlPeer(localIdentity.DeviceId, localIdentity.IdentitySha256, new object(),
                true, true, true, true, true, fixture.Peer.FilePairingEpoch);
            var phoneGrant = new NativeLocalFileGrant(new(1, new string('a', 64), false, false), new object(), true);
            using var phoneControls = new NativeFileControlSession(phoneIdentity, () => desktop, () => phoneGrant);
            var first = DeviceFileControlEnvelope.Validate(await read(), DateTimeOffset.UtcNow.ToUnixTimeMilliseconds());
            TestAssert.That(first.Grants.ReceiveFiles && !first.Grants.SendFiles && !pass.IsCompleted,
                "First local action did not send the positive RECEIVE choice and wait for the reader.");
            foreach (var (kind, path) in expectedPaths)
            {
                var actual = fixture.Store.ReadNativeMediaDestination(remote, kind);
                TestAssert.That(actual is not null && string.Equals(actual.NativePath, path, StringComparison.OrdinalIgnoreCase),
                    "The first native action did not bind the displayed OS default directory.");
                targets.Add(kind, actual!);
                generated.Add(kind, actual!);
            }
            phoneControls.ObserveRemote(first, desktop);
            async Task Echo(bool expectReply = true)
            {
                var packet = phoneControls.Packet(); phoneControls.MarkSent(packet);
                await send(DeviceFileControlEnvelope.Create(packet, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()));
                if (expectReply)
                    phoneControls.ObserveRemote(DeviceFileControlEnvelope.Validate(await read(), DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()), desktop);
            }
            await Echo();
            var status = await read();
            TestAssert.That(status["body"]?["operation"]?.GetValue<string>() == "status", "First start did not check the real phone policy.");
            await send(Message(DeviceFileSources.ResultKind, new JsonObject { ["format"] = 1,
                ["request_id"] = status["message_id"]!.DeepClone(), ["operation"] = "status", ["version"] = new string('c', 64),
                ["revision"] = 0, ["enabled"] = false, ["associated"] = false, ["repair_pending"] = false,
                ["kinds"] = new JsonArray(), ["videos"] = new JsonObject { ["enabled"] = false, ["revision"] = 0 } }));
            var configure = await read();
            TestAssert.That(configure["body"]?["operation"]?.GetValue<string>() == (videoOnly ? "configure_videos" : "configure"),
                "Absent phone policy did not yield the explicitly selected SEND.");
            var configured = DeviceFileConnectionCommandsTests.Configuration(configure, videoOnly);
            if (videoOnly) configured["body"]!["enabled"] = false;
            await send(configured);
            phoneGrant = new(new(2, new string('b', 64), true, false), phoneGrant.Owner, true);
            await Echo();
            if (videoOnly || mixed)
            {
                var rearm = await read();
                TestAssert.That(rearm["body"]?["operation"]?.GetValue<string>() == "configure_videos" &&
                    rearm["body"]?["expected_version"]?.GetValue<string>() == configured["body"]!["version"]!.GetValue<string>(),
                    "A newly echoed video grant did not rearm the original phone owner.");
                var confirmation = DeviceFileConnectionCommandsTests.Configuration(rearm, video: true);
                if (videoOnly) confirmation["body"]!["enabled"] = false;
                else
                {
                    confirmation["body"]!["version"] = new string('e', 64);
                    confirmation["body"]!["revision"] = 3;
                }
                await send(confirmation);
                configured = confirmation;
            }
            var sourceVersion = configured["body"]!["version"]!.GetValue<string>();
            async Task<JsonObject> Discover(string kind, bool canRead)
            {
                var discover = await read();
                TestAssert.That(discover["body"]?["operation"]?.GetValue<string>() == "discover" &&
                    (discover["body"]?["media_type"]?.GetValue<string>() ?? "images") == kind,
                    "A transfer or wrong discovery came before the next typed READ check: " + discover);
                var catalog = DeviceFileConnectionCommandsTests.Catalog(discover, kind == "video");
                var page = catalog["body"]!["page"]!.AsObject();
                catalog["body"]!["version"] = sourceVersion;
                if (!canRead) { page["coverage"] = "none"; page["albums"] = new JsonArray(); }
                await send(catalog);
                return page;
            }
            async Task RecheckExistingSources()
            {
                var freshStatus = await read();
                TestAssert.That(freshStatus["body"]?["operation"]?.GetValue<string>() == "status", "A new pass did not recheck SEND.");
                var reported = configured.DeepClone().AsObject();
                reported["message_id"] = Guid.NewGuid().ToString("D");
                reported["body"]!["request_id"] = freshStatus["message_id"]!.DeepClone();
                reported["body"]!["operation"] = "status";
                await send(reported);
                var rearm = await read();
                TestAssert.That(rearm["body"]?["operation"]?.GetValue<string>() == "configure_videos" &&
                    rearm["body"]?["expected_version"]?.GetValue<string>() == sourceVersion,
                    "A new pass did not rearm the already-positive video grant.");
                var confirmed = configured.DeepClone().AsObject();
                confirmed["message_id"] = Guid.NewGuid().ToString("D");
                confirmed["body"]!["request_id"] = rearm["message_id"]!.DeepClone();
                await send(confirmed);
            }
            async Task TransferMixed(JsonObject images)
            {
                await TransferFirstOriginal(images, "images", "first.png", DeviceFileSourceSendTests.PaddedPng(),
                    targets["images"], remote, localIdentity.DeviceId, sourceVersion, read, send);
                var video = await Discover("video", canRead: true);
                await TransferFirstOriginal(video, "video", "first.mp4", DeviceFileVideoPreviewTests.Fixture(),
                    targets["video"], remote, localIdentity.DeviceId, sourceVersion, read, send);
            }
            bool BothOriginalsFinished(TelefonConnection active) =>
                fixture.Store.NativeMediaReceiveHistory(remote).Count == 2 &&
                fixture.Store.NativeMediaReceiveBudget(remote) == (2, 0, 0L) && active.CurrentNativeMediaSourceRun is null;
            var photoCatalog = mixed ? await Discover("images", canRead: true) : null;
            await Discover(readType, canRead: transfer);
            if (transfer)
            {
                Task completion = pass;
                if (automatic)
                {
                    TestAssert.That(await pass == "waiting" && !fixture.HasUnexpectedFrame &&
                        fixture.Store.ReadNativeMediaPreferences(remote) is { AutomaticWifi: true, OriginalAutomaticKey: not null } &&
                        fixture.Store.NativeMediaReceiveHistory(remote).Count == 0 &&
                        coordinator.NativeMediaUiStatus(remote)["shared_start_version"] is null,
                        "Wi-Fi setup started a content run before arming or failed to store the completed native choice.");
                    if (reconnect is not null)
                    {
                        await reconnect(coordinator, online, async (freshRead, freshSend, freshConnection) =>
                        {
                            read = freshRead;
                            send = freshSend;
                            var freshDesktop = desktop with { Owner = new object() };
                            var freshGrant = new NativeLocalFileGrant(phoneGrant.Grants, new object(), true);
                            using var freshControls = new NativeFileControlSession(phoneIdentity, () => freshDesktop, () => freshGrant);
                            using var freshDeadline = new CancellationTokenSource(TimeSpan.FromSeconds(45));
                            var background = coordinator.RunNativeMediaAutomaticOnceAsync(remote, freshDeadline.Token);
                            try
                            {
                                var firstFresh = DeviceFileControlEnvelope.Validate(await read(), DateTimeOffset.UtcNow.ToUnixTimeMilliseconds());
                                TestAssert.That(firstFresh.Grants.ReceiveFiles, "The new reader did not publish its current protected RECEIVE choice.");
                                freshControls.ObserveRemote(firstFresh, freshDesktop);
                                var packet = freshControls.Packet(); freshControls.MarkSent(packet);
                                await send(DeviceFileControlEnvelope.Create(packet, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()));
                                freshControls.ObserveRemote(DeviceFileControlEnvelope.Validate(await read(), DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()), freshDesktop);
                                await RecheckExistingSources();
                                var images = await Discover("images", canRead: true);
                                await Discover("video", canRead: true);
                                await TransferMixed(images);
                                await background;
                                TestAssert.That(BothOriginalsFinished(freshConnection),
                                    "The reconnected background pass did not finish both original transfers.");
                            }
                            finally
                            {
                                freshDeadline.Cancel();
                                try { await background; } catch (OperationCanceledException) { }
                            }
                        });
                        return;
                    }
                    completion = coordinator.RunNativeMediaAutomaticOnceAsync(remote, stop.Token);
                    var freshControl = DeviceFileControlEnvelope.Validate(await read(), DateTimeOffset.UtcNow.ToUnixTimeMilliseconds());
                    phoneControls.ObserveRemote(freshControl, desktop);
                    await Echo(expectReply: false); // Phone SEND was already echoed; only desktop RECEIVE changed.
                    await RecheckExistingSources();
                    photoCatalog = await Discover("images", canRead: true);
                    await Discover("video", canRead: true);
                }
                await TransferMixed(photoCatalog!);
                await completion;
                TestAssert.That((automatic || await pass == "content_pass") && BothOriginalsFinished(connection),
                    "Mixed first receive did not close both source runs and finalize the original receipts.");
                return;
            }
            var readRequest = await read();
            TestAssert.That(readRequest["body"]?["operation"]?.GetValue<string>() == "request_read" &&
                (readRequest["body"]?["media_type"]?.GetValue<string>() ?? "images") == readType,
                "Missing OS READ was not surfaced for the selected type.");
            var permission = new JsonObject { ["format"] = 1,
                ["request_id"] = readRequest["message_id"]!.DeepClone(), ["operation"] = "request_read",
                ["version"] = configured["body"]!["version"]!.DeepClone(), ["state"] = "notification_posted" };
            if (readType == "video") permission["media_type"] = "video";
            var stopped = automaticScenario == "stop";
            if (stopped)
            {
                TestAssert.That(coordinator.StopNativeMediaAutomatic(remote), "Stop did not address the original Wi-Fi setup owner.");
                await DeviceFileConnectionSourcesTests.FailsAsync<OperationCanceledException>(pass, "Stopped Wi-Fi setup returned success.");
            }
            var permissionFrame = Message(DeviceFileSources.PermissionResultKind, permission);
            permissionFrame["expires_ms"] = readRequest["expires_ms"]!.DeepClone();
            await send(permissionFrame);
            TestAssert.That((stopped || await pass == "review") &&
                new[] { "images", "video" }.All(kind => fixture.Store.ReadNativeMediaDestination(remote, kind) == targets.GetValueOrDefault(kind)) &&
                fixture.Store.NativeMediaReceiveHistory(remote).Count == 0 &&
                targets.Keys.All(kind => !Directory.EnumerateFileSystemEntries(Path.Combine(fixture.Paths.Root, "native-first-" + kind)).Any()),
                "A missing READ decision yielded data I/O or altered a protected destination.");
            if (automatic)
            {
                await coordinator.RunNativeMediaAutomaticOnceAsync(remote, CancellationToken.None);
                TestAssert.That(!fixture.HasUnexpectedFrame &&
                    fixture.Store.ReadNativeMediaPreferences(remote) is { AutomaticWifi: false, OriginalAutomaticKey: null } &&
                    coordinator.NativeMediaUiStatus(remote)["automatic_receive_setup"]?.GetValue<bool>() == true,
                    "A missing typed READ permission armed a subsequent background run.");
            }
            if (stopped)
            {
                var ping = new JsonObject { ["type"] = "ping", ["ping_id"] = Guid.NewGuid().ToString("D"),
                    ["sent_ms"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() };
                await send(ping);
                TestAssert.That((await read())["type"]?.GetValue<string>() == "pong", "A stopped READ reply closed or reused the original reader.");
                var retry = request.DeepClone().AsObject();
                retry["requestId"] = Guid.NewGuid().ToString("D");
                retry["version"] = coordinator.NativeMediaUiStatus(remote)["shared_start_version"]!.DeepClone();
                var retryPass = coordinator.RunNativeMediaUiSharedAsync(NativeMediaUiRequest.Parse(retry), stop.Token);
                await RecheckExistingSources();
                await Discover("images", canRead: true);
                await Discover("video", canRead: true);
                TestAssert.That(await retryPass == "waiting" && fixture.Store.NativeMediaReceiveHistory(remote).Count == 0,
                    "Retry did not independently recheck both OS scopes before arming.");
            }
            var accepted = fixture.Store.ReadNativeMediaReceiveConsent(remote);
            coordinator.ChangeNativeMediaUiReceiveConsent(remote, accepted.Version, false);
            TestAssert.That(coordinator.NativeMediaUiStatus(remote)["shared_start_version"] is null &&
                !fixture.Store.ReadNativeMediaReceiveConsent(remote).Granted, "Local revocation left an enabled first-start path.");
        }
        finally
        {
            online.Remove(remote);
            foreach (var target in generated.Values)
            {
                using (var root = target.OpenNative()) _ = root.CurrentIdentity();
                Directory.Delete(target.NativePath, recursive: true);
            }
        }
    }

    private static async Task TransferFirstOriginal(JsonObject catalog, string kind, string name, byte[] data, NativeMediaDestination destination,
        string sender, string receiver, string version, Func<Task<JsonObject>> read, Func<JsonObject, Task> send)
    {
        async Task<JsonObject> Request(string operation)
        {
            var request = await read();
            TestAssert.That(request["body"]?["operation"]?.GetValue<string>() == operation &&
                (request["body"]?["media_type"]?.GetValue<string>() ?? "images") == kind,
                $"Expected {kind} {operation} but got {request}.");
            return request;
        }
        var run = Guid.NewGuid().ToString("D");
        JsonObject Reply(JsonObject request, string phase)
        {
            var reply = DeviceFileConnectionRunsTests.Reply(request, run, phase, batchEnd: true);
            reply["body"]!["version"] = version;
            return reply;
        }
        var batch = await Request("batch_run");
        var album = catalog["albums"]![0]!;
        TestAssert.That(JsonNode.DeepEquals(batch["body"]!["catalog_id"], catalog["catalog_id"]) &&
            JsonNode.DeepEquals(batch["body"]!["album_id"], album["album_id"]), "The source used a stale or wrong-kind catalog.");
        await send(Reply(batch, "snapshot_ready"));
        var hash = Convert.ToHexString(SHA256.HashData(data)).ToLowerInvariant();
        var file = new DeviceManifestFile(new string('1', 32), name, data.Length, hash);
        var manifest = new DeviceFileManifest(Guid.NewGuid().ToString("N"), Guid.NewGuid().ToString("N"), sender, receiver, [file], data.Length);
        var epoch = new string(kind == "video" ? 'c' : 'b', 64);
        var page = DeviceFileConnectionRunsTests.Media(await Request("media_page"), run, epoch: epoch);
        page["body"]!["version"] = version;
        page["body"]!["page"]!["total_files"] = 1;
        page["body"]!["page"]!["manifest_sha256"] = manifest.Fingerprint;
        page["body"]!["page"]!["entries"]![0]!["file_id"] = file.Id;
        await send(page);
        var offerRequest = await Request("offer_run");
        var offer = DeviceFileOfferEnvelope.Create(manifest, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds());
        offer["expires_ms"] = offerRequest["expires_ms"]!.DeepClone();
        await send(offer);
        var offered = Reply(offerRequest, "snapshot_ready");
        offered["body"]!["offer_id"] = offer["message_id"]!.DeepClone();
        offered["body"]!["manifest_sha256"] = manifest.Fingerprint;
        await send(offered);
        var acceptance = DeviceFileAcceptanceEnvelope.Parse(await read(), DateTimeOffset.UtcNow.ToUnixTimeMilliseconds());
        TestAssert.That(acceptance.DestinationToken == destination.DestinationToken &&
            acceptance.ManifestSha256 == manifest.Fingerprint, "Acceptance did not bind the selected kind's protected root and original manifest.");
        for (var offset = 0; offset < data.Length; offset += DeviceFileManifest.ChunkBytes)
        {
            var chunk = await read();
            var parsed = DeviceFileChunkEnvelope.ParseRequest(chunk, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds());
            TestAssert.That(parsed.FileId == file.Id && parsed.ChunkIndex == offset / DeviceFileManifest.ChunkBytes, "Unexpected original chunk request.");
            await send(DeviceFileConnectionReceiveTests.Chunk(chunk, data.AsSpan(offset, Math.Min(data.Length - offset, DeviceFileManifest.ChunkBytes)).ToArray()));
        }
        var saved = await read();
        TestAssert.That(saved["kind"]?.GetValue<string>() == DeviceFileSavedEnvelope.Kind, $"Expected {kind} Saved but got {saved}.");
        _ = DeviceFileSavedEnvelope.Parse(saved, manifest, acceptance, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds());
        foreach (var operation in new[] { "cancel_run", "end_run", "end_album" })
            await send(Reply(await Request(operation), "canceled_held"));
        var folder = new NativeMediaAlbumContext(epoch, album["display_name"]!.GetValue<string>()).Folder;
        TestAssert.That(File.ReadAllBytes(Path.Combine(destination.NativePath, folder, name)).SequenceEqual(data),
            $"Published {kind} bytes differed from the original.");
    }

    internal static async Task RunAsync()
    {
        await ScopedConnectionRequestAsync("wifi");
        await ScopedConnectionRequestAsync("bluetooth");
        await ScopedConnectionRequestAsync("wifi", originals: true);
        await ScopedConnectionRequestAsync("wifi", initiate: true);
        var root = Path.Combine(Path.GetTempPath(), "shared-sync-wire-" + Guid.NewGuid().ToString("N"));
        try
        {
            var store = new TelefonStore(new WindowsPaths(root), Enumerable.Repeat((byte)37, 32).ToArray());
            var identity = store.LoadOrCreateIdentity(); var actor = identity.Id;
            System.Security.Cryptography.CryptographicOperations.ZeroMemory(identity.PrivateKey);
            var peer = new TelefonPeer(Guid.NewGuid().ToString("D"), "Synthetic", Enumerable.Repeat((byte)23, 32).ToArray());
            store.SavePeers([peer]); store.SetPersonalSettings(peer.Id, ownDevice: true, remoteOwnDevice: true);
            store.SetLocalGrant("personal_notes_sync", true); store.SetLocalGrant("personal_tasks_sync", true);
            var body = store.ChangeSharedSetting(peer.Id, peer.PublicKey, "content_mode", JsonValue.Create("phone_scope")!);
            var negotiated = TelefonProtocolContract.DesktopCapabilities();
            TestAssert.That(SharedSyncSettings.Supported(negotiated["items"]!.AsObject(), negotiated["items"]!.AsObject()),
                "Shared-preference support was not advertised.");
            var legacyCapabilities = negotiated.DeepClone().AsObject();
            foreach (var name in new[] { "personal_notes_sync", "personal_tasks_sync" })
            {
                legacyCapabilities["items"]![name]!["versions"] = new JsonArray(legacyCapabilities["items"]![name]!["versions"]!.AsArray()
                    .Where(value => value!.GetValue<int>() < 9).Select(value => value!.DeepClone()).ToArray());
            }
            Task<TelefonAck?> Receive(TelefonPeer _, JsonObject message)
            {
                var content = message["body"]!.AsObject();
                switch (message["kind"]!.GetValue<string>())
                {
                    case "capabilities.update": store.UpdatePeerProtocol(peer.Id, TelefonProtocolContract.Integer(content["revision"]), content["items"]!.AsObject(), 0, null); break;
                    case "grants.update": store.UpdatePeerProtocol(peer.Id, 0, null, TelefonProtocolContract.Integer(content["revision"]), content["grants"]!.AsObject()); break;
                    case "personal_sync.settings": store.SetPersonalSettings(peer.Id, remoteOwnDevice: content["own_device"]!.GetValue<bool>()); break;
                }
                return Task.FromResult<TelefonAck?>(null);
            }
            TelefonConnection Connect(bool supported = true, MemoryStream? wire = null, string transport = "wifi") =>
                new TelefonConnection(peer, wire ?? new MemoryStream(), new byte[16], new byte[72], store, Receive, CancellationToken.None, transport)
                { SharedLocalCapabilities = () => (supported ? negotiated : legacyCapabilities)["items"]!.DeepClone().AsObject() };
            var caps = Message("capabilities.update", negotiated);
            var allowed = TelefonProtocolContract.DesktopGrants(); allowed["personal_notes_sync"] = true; allowed["personal_tasks_sync"] = true;
            var grants = Message("grants.update", new JsonObject { ["revision"] = 1, ["grants"] = allowed });
            var own = Message("personal_sync.settings", new JsonObject { ["format"] = 1, ["own_device"] = true });
            var remote = SharedSyncSettings.Merge(SharedSyncSettings.Create(peer.Id), body, peer.Id, actor);
            remote = SharedSyncSettings.Change(remote, peer.Id, actor, "content_mode", JsonValue.Create("two_way")!);
            var update = Message(SharedSyncSettings.Kind, remote);
            using (var connection = Connect())
            {
                await connection.HandlePlainAsync(update);
                TestAssert.That(JsonNode.DeepEquals(body, store.SharedSettings(peer.Id, peer.PublicKey)), "Missing fresh controls accepted preferences.");
                await connection.HandlePlainAsync(caps); await connection.HandlePlainAsync(grants); await connection.HandlePlainAsync(own);
                TestAssert.That(!connection.SharedSettingsReady, "Controls alone established preference agreement.");
                // A fresh message identity retries the previously unauthorized request.
                update = Message(SharedSyncSettings.Kind, remote);
                var beforeGrants = store.LocalGrants().DeepClone();
                await connection.HandlePlainAsync(update);
                var accepted = store.SharedSettings(peer.Id, peer.PublicKey)!;
                TestAssert.That(connection.SharedSettingsReady && SharedSyncSettings.Effective(accepted)["content_mode"]!.GetValue<string>() == "two_way",
                    "Authenticated common preference did not converge.");
                TestAssert.That(JsonNode.DeepEquals(beforeGrants, store.LocalGrants()), "Common preference exchange rewrote data grants.");
                await connection.HandlePlainAsync(update);
                TestAssert.That(connection.SharedSettingsReady && JsonNode.DeepEquals(accepted, store.SharedSettings(peer.Id, peer.PublicKey)), "Lost ACK replay changed preferences.");
                var altered = update.DeepClone().AsObject(); altered["body"] = SharedSyncSettings.Change(remote, peer.Id, actor, "auto_mode", JsonValue.Create("connection")!);
                await connection.HandlePlainAsync(altered);
                TestAssert.That(JsonNode.DeepEquals(accepted, store.SharedSettings(peer.Id, peer.PublicKey)), "Altered same-message replay changed preferences.");
            }
            using (var reconnect = Connect())
            {
                TestAssert.That(!reconnect.SharedSettingsReady, "Saved preferences opened a new connection.");
                await reconnect.HandlePlainAsync(caps); await reconnect.HandlePlainAsync(grants); await reconnect.HandlePlainAsync(own);
                TestAssert.That(!reconnect.SharedSettingsReady, "New controls reused old received preference evidence.");
                await reconnect.HandlePlainAsync(update);
                TestAssert.That(reconnect.SharedSettingsReady, "Identical authenticated replay did not refresh current connection evidence.");
            }
            using (var oldVersion = Connect(false))
            {
                await oldVersion.HandlePlainAsync(caps); await oldVersion.HandlePlainAsync(grants); await oldVersion.HandlePlainAsync(own);
                await oldVersion.HandlePlainAsync(Message(SharedSyncSettings.Kind, remote));
                TestAssert.That(!oldVersion.SharedSettingsReady, "One-sided capability negotiated common settings.");
            }
            using (var bootstrap = Connect())
            {
                await bootstrap.HandlePlainAsync(caps); await bootstrap.HandlePlainAsync(grants); await bootstrap.HandlePlainAsync(own);
                var staleBootstrap = remote.DeepClone().AsObject();
                staleBootstrap["settings"]!["auto_mode"]![actor]!["value"] = "wifi";
                var beforeGrants = store.LocalGrants().DeepClone();
                await bootstrap.HandlePlainAsync(Message(SharedSyncSettings.Kind, staleBootstrap));
                var reasserted = store.SharedSettings(peer.Id, peer.PublicKey)!;
                TestAssert.That(reasserted["settings"]!["auto_mode"]![actor]!["counter"]!.GetValue<long>() == 1 &&
                    reasserted["settings"]!["auto_mode"]![actor]!["value"]!.GetValue<string>() == "manual" &&
                    !bootstrap.SharedSettingsReady, "Stale bootstrap either blocked recovery or prematurely established agreement.");
                var echo = SharedSyncSettings.Merge(staleBootstrap, reasserted, peer.Id, actor);
                await bootstrap.HandlePlainAsync(Message(SharedSyncSettings.Kind, echo));
                TestAssert.That(bootstrap.SharedSettingsReady && JsonNode.DeepEquals(beforeGrants, store.LocalGrants()),
                    "Current bootstrap echo did not establish agreement without changing grants.");
                remote = echo; update = Message(SharedSyncSettings.Kind, remote);
            }
            using var scopeWire = new MemoryStream();
            using (var scoped = Connect(wire: scopeWire))
            {
                await scoped.HandlePlainAsync(caps); await scoped.HandlePlainAsync(grants); await scoped.HandlePlainAsync(own);
                await scoped.HandlePlainAsync(update);
                var manifest = PhoneContentScope.Create(Enumerable.Range(0, 100).Select(n => $"note-{n:D3}"), ["task"]);
                var pieces = PhoneContentScope.Chunks(manifest, 32);
                await scoped.HandlePlainAsync(Message(PhoneContentScope.Kind, pieces[0]));
                TestAssert.Throws<InvalidOperationException>(() => scoped.CurrentContentScope(PhoneContentScope.Reference(manifest)),
                    "Scope was accepted while full-collection mode was selected.");
                var choice = SharedSyncSettings.Change(remote, peer.Id, actor, "content_mode", JsonValue.Create("phone_scope")!);
                await scoped.HandlePlainAsync(Message(SharedSyncSettings.Kind, choice));
                TestAssert.That(scoped.SharedSettingsReady, "Scoped preference did not become current.");
                await scoped.HandlePlainAsync(Message(PhoneContentScope.Kind, pieces[^1]));
                TestAssert.Throws<InvalidOperationException>(() => scoped.CurrentContentScope(PhoneContentScope.Reference(manifest)), "Incomplete wire scope authorized reply.");
                foreach (var part in pieces.SkipLast(1)) await scoped.HandlePlainAsync(Message(PhoneContentScope.Kind, part));
                TestAssert.That(JsonNode.DeepEquals(manifest, scoped.CurrentContentScope(PhoneContentScope.Reference(manifest))), "Complete authenticated wire scope did not become current.");
                var single = new JsonObject { ["format"] = 3, ["run_id"] = Guid.NewGuid().ToString("D"),
                    ["trigger"] = "manual", ["modules"] = new JsonArray("notes"),
                    ["send_item"] = new JsonObject { ["kind"] = "note", ["id"] = "organizer-only" } };
                var singleNow = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
                new PersonalSyncStore(store).RememberRun(peer.Id, single, singleNow, singleNow + 60000);
                var singleId = store.Enqueue(peer.Id, "personal_sync.request", single, 60000, singleNow);
                await scoped.PumpOutboxNowAsync();
                TestAssert.That((await DrainAsync(scopeWire)).Any(value => value["message_id"]?.GetValue<string>() == singleId &&
                    value["kind"]?.GetValue<string>() == "personal_sync.request" && JsonNode.DeepEquals(value["body"], single)),
                    "A manually selected Organizer-only note did not use the existing transfer.");
                store.CompleteOutbox(peer.Id, singleId);
                var next = PhoneContentScope.Advance(manifest, Enumerable.Range(0, 100).Select(n => $"updated-{n:D3}"), []);
                var nextParts = PhoneContentScope.Chunks(next, 32);
                await scoped.HandlePlainAsync(Message(PhoneContentScope.Kind, nextParts[0]));
                TestAssert.Throws<InvalidOperationException>(() => scoped.CurrentContentScope(PhoneContentScope.Reference(manifest)), "New incomplete scope kept old membership authorized.");
                foreach (var part in nextParts.Skip(1)) await scoped.HandlePlainAsync(Message(PhoneContentScope.Kind, part));
                TestAssert.That(JsonNode.DeepEquals(next, scoped.CurrentContentScope(PhoneContentScope.Reference(next))), "Updated wire membership did not become current.");
                var changedTime = store.ChangeSharedSetting(peer.Id, peer.PublicKey, "time_enabled", JsonValue.Create(true)!);
                TestAssert.That(!scoped.SharedSettingsReady, "Time change did not require a fresh settings echo.");
                await DrainAsync(scopeWire);
                var retryPart = Message(PhoneContentScope.Kind, nextParts[0]);
                var pendingRequest = new JsonObject { ["format"] = 3, ["run_id"] = Guid.NewGuid().ToString("D"),
                    ["trigger"] = "manual", ["modules"] = new JsonArray("notes", "tasks") };
                var retryRequest = Message(PhoneContentScope.DataKind, PhoneContentScope.Wrap("personal_sync.request", pendingRequest, next));
                foreach (var packet in new[] { retryPart, retryRequest })
                {
                    await scoped.HandlePlainAsync(packet);
                    var ack = (await DrainAsync(scopeWire)).Last(value => value["type"]?.GetValue<string>() == "ack");
                    TestAssert.That(ack["status"]?.GetValue<string>() == "rejected" && ack["error"]?.GetValue<string>() == "temporary_failure", "Settings gap became a terminal scope failure.");
                }
                var pendingRuns = new PersonalSyncStore(store);
                var raw = pendingRequest.DeepClone().AsObject(); raw["run_id"] = Guid.NewGuid().ToString("D");
                await scoped.HandlePlainAsync(Message("personal_sync.request", raw));
                TestAssert.That((await DrainAsync(scopeWire)).Last()["error"]?.GetValue<string>() == "not_granted" &&
                    pendingRuns.LoadRun(peer.Id, raw["run_id"]!.GetValue<string>(), DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()) is null,
                    "A settings gap admitted raw legacy data.");
                var legacy = raw.DeepClone().AsObject(); legacy["run_id"] = Guid.NewGuid().ToString("D");
                var now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
                pendingRuns.RememberRun(peer.Id, legacy, now, now + 60000);
                store.Enqueue(peer.Id, "personal_sync.request", legacy, 60000, now);
                await scoped.PumpOutboxNowAsync();
                TestAssert.That(!(await DrainAsync(scopeWire)).Any(value => value["kind"]?.GetValue<string>() == "personal_sync.request"), "A settings gap sent unscoped content.");
                var echoed = SharedSyncSettings.Merge(choice, changedTime, peer.Id, actor);
                await scoped.HandlePlainAsync(Message(SharedSyncSettings.Kind, echoed));
                TestAssert.That(scoped.SharedSettingsReady, "Settings echo did not restore content readiness.");
                foreach (var packet in new[] { retryPart, retryRequest })
                {
                    await scoped.HandlePlainAsync(packet);
                    var ack = (await DrainAsync(scopeWire)).Last(value => value["type"]?.GetValue<string>() == "ack");
                    TestAssert.That(ack["status"]?.GetValue<string>() is "accepted" or "duplicate", "Temporary scope failure poisoned the original message ID.");
                }
                var request = new JsonObject { ["format"] = 3, ["run_id"] = Guid.NewGuid().ToString("D"),
                    ["trigger"] = "manual", ["modules"] = new JsonArray("notes", "tasks") };
                var wrappedRequest = Message(PhoneContentScope.DataKind, PhoneContentScope.Wrap("personal_sync.request", request, next));
                await scoped.HandlePlainAsync(wrappedRequest);
                var runs = new PersonalSyncStore(store); var runId = request["run_id"]!.GetValue<string>();
                TestAssert.That(JsonNode.DeepEquals(PhoneContentScope.Reference(next), runs.ScopedRunReference(peer.Id, peer.PublicKey, runId,
                    DateTimeOffset.UtcNow.ToUnixTimeMilliseconds())), "Scoped data dispatcher did not bind its request.");

                using var bluetoothWire = new MemoryStream();
                using (var bluetooth = Connect(wire: bluetoothWire, transport: "bluetooth"))
                {
                    await bluetooth.HandlePlainAsync(caps); await bluetooth.HandlePlainAsync(grants); await bluetooth.HandlePlainAsync(own);
                    await bluetooth.HandlePlainAsync(Message(SharedSyncSettings.Kind, echoed));
                    foreach (var part in nextParts) await bluetooth.HandlePlainAsync(Message(PhoneContentScope.Kind, part));
                    TestAssert.That(JsonNode.DeepEquals(next, bluetooth.CurrentContentScope(PhoneContentScope.Reference(next))),
                        "Bluetooth fixture did not establish fresh controls and membership.");
                    var automatic = request.DeepClone().AsObject();
                    var autoRunId = Guid.NewGuid().ToString("D");
                    automatic["run_id"] = autoRunId;
                    automatic["trigger"] = "auto_wifi";
                    var automaticBody = PhoneContentScope.Wrap("personal_sync.request", automatic, next);
                    var bluetoothRequest = Message(PhoneContentScope.DataKind, automaticBody);
                    await bluetooth.HandlePlainAsync(bluetoothRequest);
                    var bluetoothAck = (await DrainAsync(bluetoothWire)).Single(value =>
                        JsonNode.DeepEquals(value["message_id"], bluetoothRequest["message_id"]));
                    TestAssert.That(bluetoothAck["status"]?.GetValue<string>() == "rejected" &&
                        bluetoothAck["error"]?.GetValue<string>() == "not_granted", "Bluetooth accepted a WLAN-only request.");
                    var checkedAt = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
                    TestAssert.That(runs.LoadRun(peer.Id, autoRunId, checkedAt) is null &&
                        runs.ScopedRunReference(peer.Id, peer.PublicKey, autoRunId, checkedAt) is null,
                        "Rejected Bluetooth WLAN-only request left a durable scoped run.");

                    var wifiRequest = Message(PhoneContentScope.DataKind, automaticBody);
                    await scoped.HandlePlainAsync(wifiRequest);
                    var wifiAck = (await DrainAsync(scopeWire)).Single(value => JsonNode.DeepEquals(value["message_id"], wifiRequest["message_id"]));
                    TestAssert.That(wifiAck["status"]?.GetValue<string>() == "accepted" &&
                        runs.LoadRun(peer.Id, autoRunId, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds())?.Policy == "wifi_only",
                        "The same request could not start on WLAN with its WLAN-only policy.");
                }

                var rawRequest = Message("personal_sync.request", request);
                await scoped.HandlePlainAsync(rawRequest);
                using (var db = store.OpenDatabase())
                {
                    db.Open(); using var query = db.CreateCommand(); query.CommandText = "SELECT result FROM dedupe WHERE peer_id=$peer AND message_id=$id";
                    query.Parameters.AddWithValue("$peer", peer.Id); query.Parameters.AddWithValue("$id", rawRequest["message_id"]!.GetValue<string>());
                    TestAssert.That((string?)query.ExecuteScalar() == "rejected", "Raw request reused a scoped run without its wrapper.");
                }
                var alteredData = wrappedRequest.DeepClone().AsObject();
                alteredData["body"]!["body"]!["run_id"] = Guid.NewGuid().ToString("D");
                await scoped.HandlePlainAsync(alteredData);
                TestAssert.That(runs.LoadRun(peer.Id, alteredData["body"]!["body"]!["run_id"]!.GetValue<string>(), DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()) is null,
                    "Altered message identity created another scoped run before rejection.");
                var records = new JsonArray();
                var emptyBatch = new JsonObject { ["format"] = 3, ["run_id"] = runId, ["batch_id"] = Guid.NewGuid().ToString("D"),
                    ["sequence"] = 0, ["last"] = true, ["reply"] = true, ["records"] = records,
                    ["records_hash"] = PersonalSyncContract.RecordsHash(records) };
                var queued = store.Enqueue(peer.Id, "personal_sync.batch", emptyBatch, 60000, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds());
                await scoped.PumpOutboxNowAsync();
                var removed = PhoneContentScope.Advance(next, [], []);
                await scoped.HandlePlainAsync(Message(PhoneContentScope.Kind, PhoneContentScope.Chunks(removed).Single()));
                var rejectedAck = false;
                try { await scoped.HandlePlainAsync(new JsonObject { ["type"] = "ack", ["message_id"] = queued, ["status"] = "accepted", ["error"] = "none" }); }
                catch (Exception error) when (error is InvalidOperationException or InvalidDataException) { rejectedAck = true; }
                TestAssert.That(rejectedAck && store.OutboxMessage(peer.Id, queued) is not null, "Stale scope ACK removed queued content.");
                using var otherConnection = Connect();
                TestAssert.Throws<InvalidOperationException>(() => otherConnection.CurrentContentScope(PhoneContentScope.Reference(next)), "Other connection inherited current membership.");
                using var downgradedWire = new MemoryStream();
                using var downgraded = Connect(false, downgradedWire);
                await downgraded.HandlePlainAsync(caps); await downgraded.HandlePlainAsync(grants); await downgraded.HandlePlainAsync(own);
                await DrainAsync(downgradedWire);
                var downgradedRequest = request.DeepClone().AsObject(); downgradedRequest["run_id"] = Guid.NewGuid().ToString("D");
                await downgraded.HandlePlainAsync(Message("personal_sync.request", downgradedRequest));
                TestAssert.That((await DrainAsync(downgradedWire)).Last()["error"]?.GetValue<string>() == "not_granted" &&
                    runs.LoadRun(peer.Id, downgradedRequest["run_id"]!.GetValue<string>(), DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()) is null,
                    "Capability downgrade bypassed the persisted scope choice.");
            }
        }
        finally { Microsoft.Data.Sqlite.SqliteConnection.ClearAllPools(); if (Directory.Exists(root)) Directory.Delete(root, true); }
    }

    internal static Task RejectsNonElectedConnectionRequestAsync() =>
        ScopedConnectionRequestAsync("bluetooth", nonElectedPeer: true);

    internal static Task RejectsSecondConnectionRequestAfterUnsentAckAsync() =>
        ScopedConnectionRequestAsync("bluetooth", supersedeBeforeAck: true);

    internal static async Task ConnectionContentStartAsync(string transport, bool initiate, bool initialBatches = false,
        bool originalWindow = false, bool originalBytes = false, bool nativeBook = false, bool emptyBook = false,
        bool originalResult = false, bool replyBatches = false, bool replyTask = false, bool replySend = false, bool replyOriginals = false,
        bool replyProjection = false, bool openNative = false, bool initialPlan = false)
    {
        var localId = initiate ? "00000000-0000-4000-8000-000000000000" : "ffffffff-ffff-4fff-bfff-ffffffffffff";
        using var fixture = new PhoneCameraParentTests.Fixture(transport, receive: (store, peer, frame) =>
        {
            var body = frame["body"]!.AsObject();
            switch (frame["kind"]!.GetValue<string>())
            {
                case "capabilities.update":
                    store.UpdatePeerProtocol(peer.Id, TelefonProtocolContract.Integer(body["revision"]), body["items"]!.AsObject(), 0, null);
                    break;
                case "grants.update":
                    store.UpdatePeerProtocol(peer.Id, 0, null, TelefonProtocolContract.Integer(body["revision"]), body["grants"]!.AsObject());
                    break;
                case "personal_sync.settings":
                    store.SetPersonalSettings(peer.Id, remoteOwnDevice: body["own_device"]!.GetValue<bool>());
                    break;
                default: throw new InvalidOperationException("Connection content entered the ordinary receiver.");
            }
            return Task.FromResult<TelefonAck?>(null);
        }, lifetime: TimeSpan.FromSeconds(25), authenticatedLocalId: localId);
        var store = fixture.Store;
        var peer = fixture.Peer;
        var connection = fixture.Connection;
        var active = true;
        connection.CurrentConnectionReader = owner => ReferenceEquals(owner, connection) && Volatile.Read(ref active);
        store.SavePeers([peer]);
        store.SetPersonalSettings(peer.Id, ownDevice: true, remoteOwnDevice: true);
        store.SetLocalGrant("personal_notes_sync", true);
        var identity = store.LoadOrCreateIdentity() with { Id = localId };
        typeof(TelefonStore).GetMethod("SaveIdentity", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!
            .Invoke(store, [identity]);
        CryptographicOperations.ZeroMemory(identity.PrivateKey);
        var importing = transport == "bluetooth";
        var mode = importing ? "phone_import" : "two_way";
        store.ChangeSharedSetting(peer.Id, peer.PublicKey, "content_mode", JsonValue.Create(mode)!);
        var choice = store.ChangeSharedSetting(peer.Id, peer.PublicKey, "auto_mode", JsonValue.Create("connection")!);
        var caps = TelefonProtocolContract.DesktopCapabilities();
        var versions = caps["items"]!["personal_notes_sync"]!["versions"]!.AsArray();
        foreach (var marker in new[] { PersonalSyncContract.AutoConnectionVersion, PersonalSyncContract.ConnectionContentVersion })
            TestAssert.That(!versions.Any(value => TelefonProtocolContract.Integer(value) == marker), "Private marker is advertised.");
        caps["items"]!["personal_notes_sync"]!["versions"] = new JsonArray(versions.Select(TelefonProtocolContract.Integer)
            .Concat(new long[] { 8, 15 }).Where(version => !importing || version != 14).Order()
            .Select(version => (JsonNode?)JsonValue.Create((int)version)).ToArray());
        if (replyTask)
        {
            var taskVersions = caps["items"]!["personal_tasks_sync"]!["versions"]!.AsArray();
            caps["items"]!["personal_tasks_sync"]!["versions"] = new JsonArray(taskVersions.Select(TelefonProtocolContract.Integer)
                .Concat(new long[] { 8, 15 }).Order().Select(version => (JsonNode?)JsonValue.Create((int)version)).ToArray());
        }
        caps["revision"] = store.NextOwnRevision("capabilities");
        connection.SharedLocalCapabilities = () => caps["items"]!.AsObject();
        var grants = new JsonObject { ["revision"] = store.NextOwnRevision("grants"), ["grants"] = store.LocalGrants() };
        long tx = 0, rx = 0;
        var digest = SharedSyncSettings.ConnectionContentHash(choice);
        var request = new JsonObject { ["format"] = importing ? 3 : 14, ["run_id"] = Guid.NewGuid().ToString("D"),
            ["trigger"] = PersonalSyncContract.AutoConnectionTrigger,
            ["modules"] = replyTask ? new JsonArray("notes", "tasks") : new JsonArray("notes") };
        var original = originalBytes ? ConnectionWindowOriginal() : null;
        var originalHash = original is null ? new string('a', 64) : Convert.ToHexString(SHA256.HashData(original)).ToLowerInvariant();
        JsonObject RequestFrame() => Message(PersonalSyncContract.ConnectionDataKind, new JsonObject { ["format"] = 1,
            ["settings_sha256"] = digest, ["content_mode"] = mode, ["kind"] = "personal_sync.request", ["body"] = request.DeepClone() });
        var incoming = RequestFrame();
        async Task Ack(JsonObject frame) => await fixture.Send(new JsonObject { ["type"] = "ack",
            ["message_id"] = frame["message_id"]!.DeepClone(), ["status"] = "accepted", ["error"] = "none" }, tx++);
        JsonObject? actualSettings = null;
        var windows = new List<JsonObject>();
        var results = new List<JsonObject>();
        var initialFrames = new List<JsonObject>();
        var replyFrames = new List<JsonObject>();
        var replyChunks = new List<JsonObject>();
        var reports = new List<JsonObject>();
        var successes = new List<JsonObject>();
        connection.PersonalSuccessConfirmed = (_, report) => successes.Add(report);
        async Task<JsonObject> ReadProtocol()
        {
            while (true)
            {
                var output = await fixture.Read(rx++, maximum: replyOriginals || initialPlan ? 1_048_576 : 8192);
                var kind = output["kind"]?.GetValue<string>();
                if (kind == SharedSyncSettings.Kind)
                    actualSettings = output;
                else if (kind == PersonalSyncContract.ConnectionDataKind &&
                    output["body"]?["kind"]?.GetValue<string>() == "personal_sync.attachment_request")
                    windows.Add(output);
                else if (kind == PersonalSyncContract.ConnectionDataKind &&
                    output["body"]?["kind"]?.GetValue<string>() == "personal_sync.attachment_result")
                    results.Add(output);
                else if (kind == PersonalSyncContract.ConnectionDataKind &&
                    output["body"]?["kind"]?.GetValue<string>() == "personal_sync.batch")
                    (output["body"]?["body"]?["reply"]?.GetValue<bool>() == true ? replyFrames : initialFrames).Add(output);
                else if (kind == PersonalSyncContract.ConnectionDataKind &&
                    output["body"]?["kind"]?.GetValue<string>() == "personal_sync.attachment_chunk")
                    replyChunks.Add(output);
                else if (kind == PersonalSyncContract.ConnectionDataKind &&
                    output["body"]?["kind"]?.GetValue<string>() == "personal_sync.report")
                    reports.Add(output);
                else if (kind is null or "capabilities.update" or "grants.update" or PersonalSyncContract.ConnectionDataKind)
                    return output;
                else
                    await Ack(output);
            }
        }
        async Task Exchange(JsonObject frame, string status, string error = "none")
        {
            await fixture.Send(frame, tx++);
            var output = await ReadProtocol();
            TestAssert.That(JsonNode.DeepEquals(output["message_id"], frame["message_id"]) &&
                output["status"]?.GetValue<string>() == status && output["error"]?.GetValue<string>() == error,
                $"Unexpected connection content receipt: {output}");
        }
        async Task Barrier()
        {
            var ping = new JsonObject { ["type"] = "ping", ["ping_id"] = Guid.NewGuid().ToString("D"),
                ["sent_ms"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() };
            await fixture.Send(ping, tx++);
            var pong = await ReadProtocol();
            TestAssert.That(pong["type"]?.GetValue<string>() == "pong" && JsonNode.DeepEquals(pong["ping_id"], ping["ping_id"]),
                "An independent heartbeat was displaced.");
        }
        var processing = connection.RunAsync();
        await Exchange(Message("capabilities.update", caps), "accepted");
        await Exchange(Message("grants.update", grants), "accepted");
        await Exchange(Message("personal_sync.settings", new JsonObject { ["format"] = 1, ["own_device"] = true }), "accepted");
        await Exchange(Message(SharedSyncSettings.Kind, choice), "accepted");
        await Exchange(incoming, "rejected", "not_granted");
        var ownCaps = Message("capabilities.update", caps);
        await connection.SendPlainAsync(ownCaps);
        TestAssert.That(JsonNode.DeepEquals(await ReadProtocol(), ownCaps), "Missing local capability.");
        await Exchange(incoming, "rejected", "not_granted");
        var ownGrants = Message("grants.update", grants);
        await connection.SendPlainAsync(ownGrants);
        TestAssert.That(JsonNode.DeepEquals(await ReadProtocol(), ownGrants), "Missing local grants.");
        await Exchange(incoming, "rejected", "not_granted");
        await Ack(actualSettings ?? throw new InvalidDataException("Missing exact local Settings frame."));
        var runs = new PersonalSyncStore(store);
        var accepted = incoming;
        if (initiate)
        {
            accepted = await ReadProtocol();
            TestAssert.That(accepted["kind"]?.GetValue<string>() == PersonalSyncContract.ConnectionDataKind &&
                JsonNode.DeepEquals(accepted["body"]?["settings_sha256"], JsonValue.Create(digest)) &&
                JsonNode.DeepEquals(accepted["body"]?["body"]?["format"], JsonValue.Create(importing ? 3 : 14)),
                "Incorrect automatic Windows start.");
            if (initialPlan)
                await VerifyWindowsConnectionInitialPlan(fixture, accepted, importing, replyTask, initialFrames,
                    new ReplyProgressFixture(Exchange, replyChunks, reports, successes, true), windows, results, Barrier, Ack,
                    isActive => Volatile.Write(ref active, isActive));
            else await Ack(accepted);
            await Exchange(incoming, "rejected", "not_granted");
        }
        else
        {
            using (var db = store.OpenDatabase())
            {
                db.Open(); using var trigger = db.CreateCommand();
                trigger.CommandText = "CREATE TRIGGER fail_content_start BEFORE INSERT ON inbox WHEN NEW.kind='personal_sync.connection_data' " +
                    "BEGIN SELECT RAISE(ABORT,'synthetic request ledger failure'); END";
                trigger.ExecuteNonQuery();
                try
                {
                    await Exchange(incoming, "rejected", "temporary_failure");
                    TestAssert.That(!store.HasIncomingReceipt(peer.Id, incoming["message_id"]!.GetValue<string>()) &&
                        runs.LoadRun(peer.Id, request["run_id"]!.GetValue<string>(), DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()) is null,
                        "A failed admission consumed the start.");
                }
                finally { trigger.CommandText = "DROP TRIGGER fail_content_start"; trigger.ExecuteNonQuery(); }
            }
            if (initialBatches)
            {
                var firstWindow = await VerifyConnectionContentInitialBatches(store, peer, incoming, request, Exchange,
                    originalWindow, original?.Length ?? 8 * PersonalSyncContract.ChunkRaw + 31, originalHash);
                await Barrier();
                if (originalWindow)
                {
                    var acknowledged = firstWindow ?? throw new InvalidDataException("Missing original window receipt.");
                    TestAssert.That(!acknowledged(), "An original window was acknowledged before its ACK.");
                    TestAssert.That(windows.Count == 1, "Expected one window after every exact batch ACK.");
                    var window = windows.Single();
                    var windowId = window["message_id"]!.GetValue<string>();
                    var payload = window["body"]!["body"]!.AsObject();
                    var want = payload["wants"]!.AsArray().Single()!.AsObject();
                    TestAssert.That(payload["format"]?.GetValue<int>() == 2 && payload["reply"]?.GetValue<bool>() == false &&
                        want["sha256"]?.GetValue<string>() == originalHash &&
                        JsonNode.DeepEquals(want["ranges"], new JsonArray(new JsonArray(0, 8))) &&
                        store.OutboxMessage(peer.Id, windowId) is null,
                        "Original window did not use the manifest, eight-piece limit, and dedicated route.");
                    await Ack(new JsonObject { ["message_id"] = Guid.NewGuid().ToString("D") });
                    await Barrier();
                    TestAssert.That(!acknowledged(), "Unrelated ACK confirmed the original window.");
                    Volatile.Write(ref active, false);
                    await Ack(window);
                    await Barrier();
                    TestAssert.That(!acknowledged(), "Inactive reader confirmed the original window.");
                    Volatile.Write(ref active, true);
                    typeof(TelefonConnection).GetField("nextContentWindowAttempt", System.Reflection.BindingFlags.NonPublic |
                        System.Reflection.BindingFlags.Instance)!.SetValue(connection, 0L);
                    await Barrier(); await Barrier();
                    TestAssert.That(windows.Count == 2 && JsonNode.DeepEquals(windows[1], window), "Original window retry was not exact.");
                    if (original is not null)
                        await Exchange(ConnectionOriginalChunk(window, original, 0), "rejected", "not_granted");
                    await Ack(window);
                    await Barrier();
                    TestAssert.That(acknowledged(), "Exact original window ACK did not become durable.");
                    if (nativeBook)
                        TestAssert.That(connection.PrepareConnectionContentBook(new NativeBookSaveState("unavailable", 1, new string('a', 64))) is null,
                            "Book offer appeared before all original bytes were verified.");
                    if (original is not null)
                        await VerifyConnectionContentOriginalBytes(store, peer, original, window, windows, Exchange, Barrier, Ack);
                    if (nativeBook && original is not null)
                        await VerifyConnectionContentNativeBook(fixture, original, activeReader => Volatile.Write(ref active, activeReader),
                            originalResult, results, Barrier, Ack, replyBatches, replyTask, replySend ? replyFrames : null,
                            replySend ? new ReplyProgressFixture(Exchange, replyChunks, reports, successes, replyOriginals, replyProjection) : null, openNative);
                }
                else
                    TestAssert.That(windows.Count == 0, "A batch group without originals requested a window.");
            }
            else
                await Exchange(incoming, "accepted");
            if (emptyBook)
            {
                var wrapper = incoming["body"]!.DeepClone().AsObject();
                wrapper["kind"] = "personal_sync.batch";
                wrapper["body"] = new JsonObject { ["format"] = request["format"]!.DeepClone(), ["run_id"] = request["run_id"]!.DeepClone(),
                    ["batch_id"] = Guid.NewGuid().ToString("D"), ["sequence"] = 0, ["last"] = true, ["reply"] = false,
                    ["records_hash"] = PersonalSyncContract.RecordsHash(new JsonArray()), ["records"] = new JsonArray() };
                await Exchange(Message(PersonalSyncContract.ConnectionDataKind, wrapper), "accepted");
                await Barrier();
                await VerifyEmptyConnectionContentReply(fixture, wrapper["body"]!.AsObject(), replyTask, replyFrames,
                    new ReplyProgressFixture(Exchange, replyChunks, reports, successes, false), Barrier, Ack);
                TestAssert.That(windows.Count == 0 && results.Count == 0, "The canonical empty leg requested originals or emitted a result.");
            }
            await Exchange(incoming, "duplicate");
            await Exchange(RequestFrame(), "rejected", "not_granted");
            Volatile.Write(ref active, false);
            await Exchange(incoming, "rejected", "not_granted");
            Volatile.Write(ref active, true);
        }
        var runId = accepted["body"]!["body"]!["run_id"]!.GetValue<string>();
        var now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        TestAssert.That(runs.LoadRun(peer.Id, runId, now)?.Policy == "connection_only" &&
            runs.ScopedRunReference(peer.Id, peer.PublicKey, runId, now) is null && store.OutboxMessage(peer.Id, accepted["message_id"]!.GetValue<string>()) is null,
            "Connection content escaped the dedicated run.");
        using (var db = store.OpenDatabase())
        {
            db.Open(); using var cmd = db.CreateCommand();
            var key = $"personal_run:{peer.Id}:{runId}";
            cmd.CommandText = "SELECT value FROM meta WHERE key=$key";
            cmd.Parameters.AddWithValue("$key", key);
            var marker = JsonNode.Parse(store.Open("personal_run", key, (byte[])cmd.ExecuteScalar()!))!.AsObject();
            TestAssert.That(marker["content_start_confirmed"]?.GetValue<bool>() == true, "Original ACK was not durably confirmed.");
        }
        await fixture.Send(new JsonObject { ["type"] = "close", ["reason"] = "normal" }, tx++);
        await processing;
        if (initialBatches)
        {
            runs.PurgeModules(peer.Id, new HashSet<string>(StringComparer.Ordinal) { "notes" });
            using var db = store.OpenDatabase(); db.Open(); using var cmd = db.CreateCommand();
            cmd.CommandText = "SELECT COUNT(*) FROM inbox WHERE peer_id=$peer AND kind='personal_sync.connection_data'";
            cmd.Parameters.AddWithValue("$peer", peer.Id);
            TestAssert.That(runs.LoadRun(peer.Id, runId, now) is null &&
                !store.HasIncomingReceipt(peer.Id, incoming["message_id"]!.GetValue<string>()) && (long)cmd.ExecuteScalar()! == 0,
                "Revocation left protected connection content in the inbox.");
        }
    }

    private static async Task VerifyWindowsConnectionInitialPlan(PhoneCameraParentTests.Fixture fixture, JsonObject requestFrame,
        bool importing, bool selectedTask, List<JsonObject> sent, ReplyProgressFixture originals, List<JsonObject> windows, List<JsonObject> results,
        Func<Task> barrier, Func<JsonObject, Task> acknowledge,
        Action<bool> setOriginalReaderActive)
    {
        var (store, peer, connection) = (fixture.Store, fixture.Peer, fixture.Connection);
        var request = requestFrame["body"]!["body"]!.AsObject();
        var runId = request["run_id"]!.GetValue<string>();
        var actor = connection.AuthenticatedLocalId!;
        var original = ConnectionWindowOriginal();
        var hash = Convert.ToHexString(SHA256.HashData(original)).ToLowerInvariant();
        var value = new JsonObject { ["title"] = "Outgoing original", ["text"] = "", ["html"] = "", ["notebook_id"] = "",
            ["symbol"] = "", ["created_ms"] = 1, ["modified_ms"] = 1, ["attachments"] = new JsonArray(new JsonObject {
                ["attachment_id"] = "original", ["name"] = "Original.png", ["kind"] = "image", ["mime"] = "image/png",
                ["size"] = original.Length, ["sha256"] = hash }) };
        if (!importing) value["origin_app"] = "organizer";
        var note = new JsonObject { ["kind"] = "note", ["id"] = "initial-note", ["state"] = "live", ["value"] = value,
            ["clock"] = new JsonArray(new JsonObject { ["actor_id"] = actor, ["counter"] = 1 }), ["modified_ms"] = 1,
            ["hash"] = PersonalSyncContract.ProjectionHash(value) };
        var batch = ConnectionContentReplyFixture(request, empty: true);
        batch["reply"] = false;
        if (!importing)
        {
            var second = note.DeepClone().AsObject();
            second["id"] = "initial-note-z";
            second["value"]!["title"] = "Second note";
            second["value"]!["attachments"] = new JsonArray();
            second["hash"] = PersonalSyncContract.ProjectionHash(second["value"]!.AsObject());
            var rows = new JsonArray(note.DeepClone(), second);
            batch["records"] = rows;
            batch["records_hash"] = PersonalSyncContract.RecordsHash(rows);
        }
        if (selectedTask) AddConnectionContentReplyTask(batch, actor);

        var entities = new JsonObject();
        foreach (var row in batch["records"]!.AsArray().OfType<JsonObject>())
            entities[$"{row["kind"]!.GetValue<string>()}\0{row["id"]!.GetValue<string>()}"] = new JsonObject { ["state"] = "live",
                ["hash"] = row["hash"]!.DeepClone(), ["clock"] = row["clock"]!.DeepClone(), ["modified_ms"] = row["modified_ms"]!.DeepClone() };
        var data = "data:image/png;base64," + Convert.ToBase64String(original);
        var book = new JsonObject { ["personalSync"] = new JsonObject { ["actor_id"] = actor, ["counter"] = 1, ["entities"] = entities },
            ["notizen"] = new JsonArray(new JsonObject { ["id"] = "initial-note", ["titel"] = "Outgoing original",
                ["anhaenge"] = new JsonArray(new JsonObject { ["id"] = "original", ["name"] = "Original.png", ["art"] = "image", ["daten"] = data }) },
                new JsonObject { ["id"] = "initial-note-z", ["titel"] = "Second note" }),
            ["aufgaben"] = new JsonArray(new JsonObject { ["id"] = "reply-task", ["titel"] = "Shared task" }) };
        var root = Path.Combine(Path.GetDirectoryName(fixture.Paths.Data)!, "initial-plan-book");
        var initialBook = book.DeepClone().AsObject();
        if (!importing) initialBook["personalSync"]!["entities"]!.AsObject().Remove("note\0initial-note");
        var native = new PersonalActorNativeSaveHost(root, initialBook.ToJsonString());
        var snapshot = native.Snapshot() ?? throw new InvalidDataException("Missing initial plan book.");
        connection.ConnectionContentBook = native.NativeConnectionContentBook;
        var offered = new TaskCompletionSource<JsonObject>(TaskCreationOptions.RunContinuationsAsynchronously);
        connection.ConnectionContentInitialProjectionReady = value => { offered.TrySetResult(value); return Task.CompletedTask; };
        IReadOnlyList<string> Stage(JsonObject planned) => connection.StageConnectionContentInitialPlan(snapshot, [planned]);
        TestAssert.Throws<InvalidOperationException>(() => Stage(batch), "Initial batch staged before its Request ACK.");
        await acknowledge(new JsonObject { ["message_id"] = Guid.NewGuid().ToString("D") });
        await barrier();
        TestAssert.Throws<InvalidOperationException>(() => Stage(batch), "A foreign ACK released the initial batch.");
        TestAssert.That(!offered.Task.IsCompleted, "The renderer got a projection before the exact request ACK.");
        await acknowledge(requestFrame);
        await barrier();
        var offer = await offered.Task.WaitAsync(TimeSpan.FromSeconds(5));
        TestAssert.That(JsonNode.DeepEquals(offer["pending_message_id"], requestFrame["message_id"]) &&
            JsonNode.DeepEquals(offer["body"]?["requested_modules"], request["modules"]) &&
            offer["connection_book_sha256"]?.GetValue<string>() == snapshot.SavedBook.Sha256,
            "The renderer got a projection for a different request or book.");
        setOriginalReaderActive(false);
        TestAssert.Throws<InvalidOperationException>(() => Stage(batch), "Inactive reader staged the initial batch.");
        setOriginalReaderActive(true);
        var wrong = batch.DeepClone().AsObject();
        wrong["reply"] = true;
        TestAssert.Throws<InvalidDataException>(() => Stage(wrong), "An initial batch accepted reply=true.");
        var outside = batch.DeepClone().AsObject();
        if (importing)
        {
            outside["records"]!.AsArray().Insert(0, note.DeepClone());
            outside["records_hash"] = PersonalSyncContract.RecordsHash(outside["records"]!.AsArray());
        }
        else AddConnectionContentReplyTask(outside, actor);
        TestAssert.Throws<InvalidOperationException>(() => Stage(outside), "Initial batch escaped its selected direction or modules.");
        var batches = importing ? [batch] : batch["records"]!.AsArray().Select((record, index) =>
        {
            var chunk = batch.DeepClone().AsObject();
            chunk["batch_id"] = Guid.NewGuid().ToString("D");
            chunk["sequence"] = index;
            chunk["last"] = index == 1;
            chunk["records"] = new JsonArray(record!.DeepClone());
            return chunk;
        }).ToArray();
        IReadOnlyList<string> StageExact() => connection.StageConnectionContentInitialPlan(snapshot, batches);

        await SubmitWindowsConnectionInitialProjection(fixture, native, offer, book, batches, importing, setOriginalReaderActive);
        snapshot = native.Snapshot() ?? throw new InvalidDataException("Missing saved initial projection.");
        IReadOnlyList<string> ids = ConnectionContentRunMarker(store, peer.Id, runId)["content_outgoing_batches"]!["message_ids"]!.AsArray()
            .Select(value => value!.GetValue<string>()).ToArray();
        var id = ids[0];
        TestAssert.That(ids.Count == batches.Length && StageExact().SequenceEqual(ids), "Exact initial plan retry changed its message ID.");
        var newSequence = snapshot.SavedBook with { Sequence = snapshot.SavedBook.Sequence + 1 };
        connection.ConnectionContentBook = () => newSequence;
        var newSnapshot = NativeActorBookSnapshot.Capture(() => newSequence, () => snapshot.Text)!;
        TestAssert.Throws<InvalidOperationException>(() => connection.StageConnectionContentInitialPlan(newSnapshot, batches),
            "Replaying the initial batch adopted a same-byte book with a new sequence.");
        connection.ConnectionContentBook = native.NativeConnectionContentBook;
        using var db = store.OpenDatabase(); db.Open(); using var command = db.CreateCommand();
        command.CommandText = "SELECT payload FROM outbox WHERE peer_id=$peer AND message_id=$id AND transport_policy='connection_only'";
        command.Parameters.AddWithValue("$peer", peer.Id);
        command.Parameters.AddWithValue("$id", id);
        var encrypted = command.ExecuteScalar() as byte[] ?? throw new InvalidDataException("The initial frame was not committed.");
        var frame = JsonNode.Parse(store.Open("outbox", id, encrypted))!.AsObject();
        TestAssert.That(frame["kind"]?.GetValue<string>() == PersonalSyncContract.ConnectionDataKind &&
            frame["body"]?["kind"]?.GetValue<string>() == "personal_sync.batch" && JsonNode.DeepEquals(frame["body"]?["body"], batches[0]) &&
            store.OutboxMessage(peer.Id, id) is null &&
            store.Due(peer.Id, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(), transport: connection.Transport).All(row => row.Id != id),
            "The initial frame escaped its dedicated queue or differed from the plan.");
        var plan = ConnectionContentRunMarker(store, peer.Id, runId)["content_outgoing_batches"]!.AsObject();
        TestAssert.That(plan["acknowledged_count"]?.GetValue<int>() == 0 && plan["original_sizes"]!.AsObject().Count == (importing ? 0 : 1),
            "Initial plan has an unexpected original or premature ACK.");
        if (!importing)
        {
            command.CommandText = "SELECT payload FROM personal_attachment_chunk WHERE peer_id=$peer AND reply=0 AND direction='outgoing' AND chunk_index=0";
            var chunk = command.ExecuteScalar() as byte[] ?? throw new InvalidDataException("Missing planned original chunk.");
            var recordsHash = batch["records_hash"]!.GetValue<string>();
            TestAssert.That(store.Open("personal_attachment_chunk", $"{peer.Id}:{runId}:0:outgoing:{recordsHash}:{hash}:0", chunk)
                .AsSpan().SequenceEqual(original.AsSpan(0, PersonalSyncContract.ChunkRaw)), "The private initial plan changed the original bytes.");
        }
        var window = ReplyOriginalWindow(frame, batch, hash, 0, 8);
        window["expires_ms"] = Math.Min(TelefonProtocolContract.Integer(window["expires_ms"]), DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() + 45_000);
        var incoming = ConnectionContentReplyFixture(request, empty: true);
        if (!importing || selectedTask)
        {
            incoming["records"]!.AsArray().Add(note.DeepClone());
            incoming["records_hash"] = PersonalSyncContract.RecordsHash(incoming["records"]!.AsArray());
        }
        var answer = ConnectionContentReplyFrame(requestFrame, incoming);
        await VerifyWindowsConnectionInitialSend(store, peer, connection, runId, ids, batches, sent, frame, originals, window,
            answer, barrier, acknowledge, setOriginalReaderActive);
        await VerifyConnectionContentOutgoingOriginals(store, peer, connection, originals, frame, batch, original, hash, window,
            barrier, acknowledge, setOriginalReaderActive, answer);
        await VerifyWindowsConnectionReplyAdmission(store, peer, connection, originals.Exchange, requestFrame, answer,
            snapshot.SavedBook, native, windows, barrier, setOriginalReaderActive);
        if (incoming["records"]!.AsArray().Count == 0)
            TestAssert.That(windows.Count == 0, "An empty reply requested original bytes.");
        else
            await VerifyWindowsConnectionIncomingOriginals(store, peer, connection, originals, windows, answer, original,
                snapshot.SavedBook, native, barrier, acknowledge, setOriginalReaderActive);
        await VerifyWindowsConnectionReplyBook(fixture, native, snapshot.SavedBook, requestFrame, incoming, original, results,
            originals, barrier, acknowledge, setOriginalReaderActive);
    }

    private static async Task SubmitWindowsConnectionInitialProjection(PhoneCameraParentTests.Fixture fixture,
        PersonalActorNativeSaveHost native, JsonObject offer, JsonObject candidate, IReadOnlyList<JsonObject> batches, bool unchanged,
        Action<bool> setOriginalReaderActive)
    {
        var (store, peer, connection) = (fixture.Store, fixture.Peer, fixture.Connection);
        using var coordinator = new TelefonCoordinator(fixture.Paths, (_, _) => Task.CompletedTask, dataStore: store,
            foregroundEnabled: true, localOnly: true);
        var online = (Dictionary<string, TelefonConnection>)typeof(TelefonCoordinator)
            .GetField("online", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!.GetValue(coordinator)!;
        online.Add(peer.Id, connection);
        native.ConnectionCoordinator = coordinator;
        coordinator.NativeConnectionContentBook = native.NativeConnectionContentBook;
        var before = native.NativeConnectionContentBook()!;
        var originalFile = File.ReadAllBytes(native.DataPath);
        var token = offer["commit_token"]!.GetValue<string>();
        var messageId = offer["pending_message_id"]!.GetValue<string>();
        var id = 0;
        async Task<JsonObject> Save(JsonObject document) => await native.SaveBridgeEnvelopeAsync(new JsonObject {
            ["cmd"] = "speichern", ["id"] = ++id, ["text"] = document.ToJsonString(),
            ["personalConnectionLauf"] = new JsonObject { ["before"] = before.Sha256, ["peer"] = peer.Id,
                ["messageId"] = messageId, ["token"] = token, ["initialProjection"] = true }
        });
        if (!unchanged)
        {
            var wrong = candidate.DeepClone().AsObject();
            wrong["aufgaben"]![0]!["titel"] = "Unrelated task edit";
            TestAssert.That((await Save(wrong))["ok"]?.GetValue<bool>() == false, "The projection changed an unrelated task.");
            setOriginalReaderActive(false);
            TestAssert.That((await Save(candidate))["ok"]?.GetValue<bool>() == false &&
                originalFile.AsSpan().SequenceEqual(File.ReadAllBytes(native.DataPath)), "A stale reader changed the projection book.");
            setOriginalReaderActive(true);
            TestAssert.That((await Save(candidate))["ok"]?.GetValue<bool>() == true, "The protected initial projection save failed.");
        }
        var after = native.NativeConnectionContentBook()!;
        async Task Submit(string hash, string authority)
        {
            using var document = System.Text.Json.JsonDocument.Parse(new JsonObject { ["cmd"] = "telefon_personal_connection_content_initial",
                ["kennung"] = peer.Id, ["messageId"] = messageId, ["token"] = authority, ["sha256"] = hash,
                ["batches"] = new JsonArray(batches.Select(batch => batch.DeepClone()).ToArray()) }.ToJsonString());
            await native.QueueConnectionContentProjectionAsync(document.RootElement, initial: true);
        }
        if (!unchanged)
            await TestAssert.ThrowsAsync<InvalidOperationException>(() => Submit(before.Sha256, token), "A stale pre-save SHA released the projection.");
        await TestAssert.ThrowsAsync<InvalidOperationException>(() => Submit(after.Sha256, new string('a', 64)), "A different token staged the projection.");
        var runId = batches[0]["run_id"]!.GetValue<string>();
        using var db = store.OpenDatabase(); db.Open(); using var command = db.CreateCommand();
        command.CommandText = "CREATE TRIGGER fail_content_initial_plan BEFORE INSERT ON outbox WHEN NEW.kind='personal_sync.connection_data' " +
            "BEGIN SELECT RAISE(ABORT,'synthetic initial plan failure'); END";
        command.ExecuteNonQuery();
        try
        {
            await TestAssert.ThrowsAsync<Microsoft.Data.Sqlite.SqliteException>(() => Submit(after.Sha256, token), "Expected initial-stage rollback.");
            TestAssert.That(ConnectionContentRunMarker(store, peer.Id, runId)["content_outgoing_batches"] is null,
                "An uncommitted start plan left a receipt.");
            command.CommandText = "SELECT COUNT(*) FROM personal_attachment_transfer WHERE direction='outgoing'";
            TestAssert.That((long)command.ExecuteScalar()! == 0, "An uncommitted start plan left original data.");
        }
        finally { command.CommandText = "DROP TRIGGER fail_content_initial_plan"; command.ExecuteNonQuery(); }
        await Submit(after.Sha256, token);
        TestAssert.That(after.BookSource == before.BookSource && after.Sequence == before.Sequence + (unchanged ? 0 : 1) &&
            originalFile.AsSpan().SequenceEqual(File.ReadAllBytes(native.DataPath)) == unchanged,
            "No-write or the exact next native projection writer sequence was not preserved.");
        online.Remove(peer.Id);
    }

    private static async Task VerifyWindowsConnectionInitialSend(TelefonStore store, TelefonPeer peer, TelefonConnection connection,
        string runId, IReadOnlyList<string> ids, IReadOnlyList<JsonObject> batches, List<JsonObject> sent, JsonObject first,
        ReplyProgressFixture originals, JsonObject window, JsonObject answer, Func<Task> barrier, Func<JsonObject, Task> acknowledge,
        Action<bool> setOriginalReaderActive)
    {
        int Confirmed() => ConnectionContentRunMarker(store, peer.Id, runId)["content_outgoing_batches"]!["acknowledged_count"]!.GetValue<int>();
        await barrier(); await barrier();
        TestAssert.That(sent.Count == 1 && JsonNode.DeepEquals(sent[0], first) && Confirmed() == 0,
            "The regular reader did not send exactly the first original frame.");
        await originals.Exchange(window, "rejected", connection.Transport == "wifi" ? "temporary_failure" : "not_granted");
        await originals.Exchange(answer, "rejected", "temporary_failure");
        if (ids.Count > 1)
            await acknowledge(new JsonObject { ["message_id"] = ids[1] });
        await barrier();
        setOriginalReaderActive(false);
        await acknowledge(first);
        await barrier();
        setOriginalReaderActive(true);
        TestAssert.That(sent.Count == 1 && Confirmed() == 0, "An unsent or foreign-reader ACK advanced the initial leg.");
        using var db = store.OpenDatabase(); db.Open(); using var trigger = db.CreateCommand();
        trigger.CommandText = $"CREATE TRIGGER fail_initial_frame_ack BEFORE INSERT ON meta WHEN NEW.key='personal_run:{peer.Id}:{runId}' " +
            "BEGIN SELECT RAISE(ABORT,'synthetic initial ACK receipt failure'); END";
        trigger.ExecuteNonQuery();
        try
        {
            await acknowledge(first);
            await barrier();
            TestAssert.That(Confirmed() == 0 && sent.Count == 1, "An uncommitted initial ACK released another frame.");
        }
        finally { trigger.CommandText = "DROP TRIGGER fail_initial_frame_ack"; trigger.ExecuteNonQuery(); }
        typeof(TelefonConnection).GetField("nextConnectionContentBatchAttempt", System.Reflection.BindingFlags.NonPublic |
            System.Reflection.BindingFlags.Instance)!.SetValue(connection, 0L);
        await barrier(); await barrier();
        TestAssert.That(sent.Count == 2 && JsonNode.DeepEquals(sent[1], first), "The initial retry changed its written frame.");
        await acknowledge(first);
        await barrier(); await barrier();
        for (var sequence = 1; sequence < ids.Count; sequence++)
        {
            var chunk = sent[sequence + 1];
            TestAssert.That(Confirmed() == sequence && chunk["message_id"]?.GetValue<string>() == ids[sequence] &&
                JsonNode.DeepEquals(chunk["body"]?["body"], batches[sequence]), "The exact next initial frame was not released.");
            await acknowledge(chunk);
            await barrier(); await barrier();
        }
        TestAssert.That(Confirmed() == ids.Count && sent.Count == ids.Count + 1, "The regular initial leg did not finish once in order.");
    }

    private static JsonObject ConnectionContentReplyFrame(JsonObject start, JsonObject batch)
    {
        var wrapper = start["body"]!.DeepClone().AsObject();
        wrapper["kind"] = "personal_sync.batch";
        wrapper["body"] = batch.DeepClone();
        return Message(PersonalSyncContract.ConnectionDataKind, wrapper);
    }

    private static async Task VerifyWindowsConnectionReplyAdmission(TelefonStore store, TelefonPeer peer, TelefonConnection connection,
        Func<JsonObject, string, string, Task> exchange, JsonObject start, JsonObject reply, NativeBookSaveState book,
        PersonalActorNativeSaveHost native, List<JsonObject> windows, Func<Task> barrier, Action<bool> setOriginalReaderActive)
    {
        var body = reply["body"]!["body"]!.AsObject();
        var runId = body["run_id"]!.GetValue<string>();
        var id = reply["message_id"]!.GetValue<string>();
        var wrong = reply.DeepClone().AsObject();
        wrong["body"]!["body"]!["reply"] = false;
        await exchange(wrong, "rejected", "not_granted");
        setOriginalReaderActive(false);
        await exchange(reply, "rejected", "not_granted");
        setOriginalReaderActive(true);
        connection.ConnectionContentBook = () => book with { Sequence = book.Sequence + 1 };
        await exchange(reply, "rejected", "not_granted");
        connection.ConnectionContentBook = native.NativeConnectionContentBook;
        if (start["body"]?["body"]?["modules"] is JsonArray { Count: 1 })
        {
            var outside = ConnectionContentReplyFixture(body, empty: true);
            AddConnectionContentReplyTask(outside, peer.Id);
            await exchange(ConnectionContentReplyFrame(start, outside), "rejected", "not_granted");
        }
        using var db = store.OpenDatabase(); db.Open(); using var command = db.CreateCommand();
        command.Parameters.AddWithValue("$id", id);
        string? Receipt()
        {
            command.CommandText = "SELECT state FROM inbox WHERE message_id=$id";
            return command.ExecuteScalar() as string;
        }
        command.CommandText = $"CREATE TRIGGER fail_reply_batch_stage BEFORE INSERT ON inbox WHEN NEW.message_id='{id}' " +
            "BEGIN SELECT RAISE(ABORT,'synthetic received reply batch failure'); END";
        command.ExecuteNonQuery();
        try
        {
            await exchange(reply, "rejected", "temporary_failure");
            TestAssert.That(Receipt() is null && ConnectionContentRunMarker(store, peer.Id, runId)["content_batch_final_sequence"] is null,
                "A rolled-back reply changed the run or left an inbox receipt.");
        }
        finally { command.CommandText = "DROP TRIGGER fail_reply_batch_stage"; command.ExecuteNonQuery(); }
        command.CommandText = $"CREATE TRIGGER fail_reply_batch_ack BEFORE UPDATE ON inbox WHEN NEW.message_id='{id}' " +
            "BEGIN SELECT RAISE(ABORT,'synthetic received reply ACK failure'); END";
        command.ExecuteNonQuery();
        try
        {
            await exchange(reply, "accepted", "none");
            await barrier();
            TestAssert.That(Receipt() == "staged" && windows.Count == 0, "A rolled-back ACK released the original window.");
        }
        finally { command.CommandText = "DROP TRIGGER fail_reply_batch_ack"; command.ExecuteNonQuery(); }
        await exchange(reply, "duplicate", "none");
        await barrier();
        var run = ConnectionContentRunMarker(store, peer.Id, runId);
        var plan = run["content_outgoing_batches"]!.AsObject();
        var deadline = Math.Min(TelefonProtocolContract.Integer(reply["expires_ms"]),
            TelefonProtocolContract.Integer(plan["outgoing_original_deadline"] ?? plan["expires_ms"]));
        TestAssert.That(Receipt() == "staged_ack_written" && run["content_batch_final_sequence"]?.GetValue<int>() == 0 &&
            run["content_batch_record_count"]?.GetValue<int>() == body["records"]!.AsArray().Count &&
            TelefonProtocolContract.Integer(run["expires_ms"]) == deadline &&
            run["content_initial_save"] is null && native.NativeConnectionContentBook() == book,
            "The reply lacked its durable ACK/shortest deadline or changed the book during admission.");
    }

    private static async Task VerifyWindowsConnectionIncomingOriginals(TelefonStore store, TelefonPeer peer, TelefonConnection connection,
        ReplyProgressFixture fixture, List<JsonObject> windows, JsonObject answer, byte[] original, NativeBookSaveState book,
        PersonalActorNativeSaveHost native, Func<Task> barrier, Func<JsonObject, Task> acknowledge, Action<bool> setOriginalReaderActive)
    {
        var runId = answer["body"]!["body"]!["run_id"]!.GetValue<string>();
        var window = windows.Single();
        var pulled = window["body"]!["body"]!.AsObject();
        var deadline = TelefonProtocolContract.Integer(ConnectionContentRunMarker(store, peer.Id, runId)["expires_ms"]);
        TestAssert.That(pulled["reply"]?.GetValue<bool>() == true &&
            JsonNode.DeepEquals(pulled["records_hash"], answer["body"]!["body"]!["records_hash"]) &&
            TelefonProtocolContract.Integer(window["expires_ms"]) == deadline &&
            JsonNode.DeepEquals(pulled["wants"]![0]!["ranges"], new JsonArray(new JsonArray(0, 8))),
            "The reply pull did not match the exact response and shortest deadline.");
        var chunk = ConnectionOriginalChunk(window, original, 0);
        await fixture.Exchange(chunk, "rejected", "not_granted");
        TestAssert.That(connection.PrepareConnectionContentBook(book) is null, "Incomplete reply original was offered to the writer.");
        setOriginalReaderActive(false);
        await acknowledge(window);
        await barrier();
        setOriginalReaderActive(true);
        await fixture.Exchange(chunk, "rejected", "not_granted");
        await acknowledge(window);
        await barrier();
        var wrong = chunk.DeepClone().AsObject();
        wrong["body"]!["body"]!["reply"] = false;
        await fixture.Exchange(wrong, "rejected", "not_granted");
        connection.ConnectionContentBook = () => book with { Sequence = book.Sequence + 1 };
        await fixture.Exchange(chunk, "rejected", "not_granted");
        connection.ConnectionContentBook = native.NativeConnectionContentBook;
        await VerifyConnectionContentOriginalBytes(store, peer, original, window, windows, fixture.Exchange, barrier, acknowledge);
        TestAssert.That(native.NativeConnectionContentBook() == book && fixture.Reports.Count == 0,
            "Original byte verification invoked the native writer or report.");
    }

    private static async Task VerifyWindowsConnectionReplyBook(PhoneCameraParentTests.Fixture fixture, PersonalActorNativeSaveHost native,
        NativeBookSaveState before, JsonObject start, JsonObject batch, byte[] original, List<JsonObject> results,
        ReplyProgressFixture progress, Func<Task> barrier, Func<JsonObject, Task> acknowledge, Action<bool> setOriginalReaderActive)
    {
        var (store, peer, connection) = (fixture.Store, fixture.Peer, fixture.Connection);
        var runId = batch["run_id"]!.GetValue<string>();
        JsonObject Run() => ConnectionContentRunMarker(store, peer.Id, runId);
        var oldPlan = Run()["content_outgoing_batches"]!.DeepClone();
        var report = NotesConnectionContentReport(start, batch, oldPlan.AsObject(), connection.Transport);
        var noReplyRecords = batch["records"] is JsonArray { Count: 0 };
        if (!noReplyRecords)
            await progress.Exchange(report, "rejected", "temporary_failure");
        var diskBefore = File.ReadAllBytes(native.DataPath);
        var offered = new TaskCompletionSource<JsonObject>(TaskCreationOptions.RunContinuationsAsynchronously);
        connection.ScopedConnectionBatchReady = value => { offered.TrySetResult(value); return Task.CompletedTask; };
        if (noReplyRecords)
        {
            await barrier(); await barrier();
            var save = Run()["content_reply_save"];
            TestAssert.That(save?["empty"]?.GetValue<bool>() == true && JsonNode.DeepEquals(save["before"], save["after"]) &&
                native.NativeConnectionContentBook() == before && diskBefore.AsSpan().SequenceEqual(File.ReadAllBytes(native.DataPath)) &&
                !offered.Task.IsCompleted && results.Count == 0 && Run()["content_reply_results"] is null &&
                JsonNode.DeepEquals(oldPlan, Run()["content_outgoing_batches"]),
                "The empty end leg rewrote the source or reached the renderer.");
            await VerifyWindowsConnectionIncomingReport(store, peer, connection, before, report, progress, barrier, setOriginalReaderActive);
            return;
        }
        var offer = await offered.Task.WaitAsync(TimeSpan.FromSeconds(5));
        var body = offer["body"]!.AsObject();
        var token = offer["commit_token"]!.GetValue<string>();
        var messageId = offer["pending_message_id"]!.GetValue<string>();
        var data = body["attachment_data"]!.AsObject().Single().Value!.GetValue<string>();
        TestAssert.That(body["reply"]?.GetValue<bool>() == true && offer["connection_book_sha256"]?.GetValue<string>() == before.Sha256 &&
            JsonNode.DeepEquals(body["records"], batch["records"]) && Convert.FromBase64String(data.Split(',', 2)[1]).AsSpan().SequenceEqual(original),
            "No protected reply offer with the exact original bytes was delivered.");
        using var coordinator = new TelefonCoordinator(fixture.Paths, (_, _) => Task.CompletedTask, dataStore: store,
            foregroundEnabled: true, localOnly: true);
        var online = (Dictionary<string, TelefonConnection>)typeof(TelefonCoordinator)
            .GetField("online", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!.GetValue(coordinator)!;
        online.Add(peer.Id, connection);
        native.ConnectionCoordinator = coordinator;
        coordinator.NativeSavedBook = native.Saved;
        coordinator.NativeConnectionContentBook = native.NativeConnectionContentBook;
        var candidate = JsonNode.Parse(native.CurrentNativeText!)!.AsObject();
        candidate["personalSync"]!["applied_batches"] = new JsonArray(token);
        var note = candidate["notizen"]!.AsArray().OfType<JsonObject>().Single(row => row["id"]?.GetValue<string>() == "initial-note");
        note["anhaenge"]![0]!["daten"] = data;
        var id = 1;
        Task<JsonObject> Save(JsonObject document) => native.SaveBridgeEnvelopeAsync(new JsonObject {
            ["cmd"] = "speichern", ["id"] = id++, ["text"] = document.ToJsonString(),
            ["personalConnectionLauf"] = new JsonObject { ["before"] = before.Sha256, ["peer"] = peer.Id,
                ["messageId"] = messageId, ["token"] = token }
        });
        var changed = candidate.DeepClone().AsObject();
        changed["notizen"]![0]!["anhaenge"]![0]!["name"] = "Wrong.png";
        TestAssert.That((await Save(changed))["ok"]?.GetValue<bool>() == false, "A different original name was persisted.");
        setOriginalReaderActive(false);
        TestAssert.That((await Save(candidate))["ok"]?.GetValue<bool>() == false &&
            diskBefore.AsSpan().SequenceEqual(File.ReadAllBytes(native.DataPath)), "A foreign reader changed the saved book.");
        setOriginalReaderActive(true);
        await barrier();
        TestAssert.That(results.Count == 0, "The reply original was confirmed before the protected writer.");
        TestAssert.That((await Save(candidate))["ok"]?.GetValue<bool>() == true, "The protected reply writer failed.");
        var saved = native.NativeConnectionContentBook()!;
        var receipt = Run()["content_reply_save"];
        var reopened = new PersonalActorNativeSaveHost(Path.GetDirectoryName(native.DataPath)!, "", reopen: true);
        TestAssert.That(saved.Sequence == before.Sequence + 1 && saved.BookSource == before.BookSource &&
            receipt?["commit_token"]?.GetValue<string>() == token && receipt["before"]?["sha256"]?.GetValue<string>() == before.Sha256 &&
            receipt["after"]?["sha256"]?.GetValue<string>() == saved.Sha256 && Run()["content_initial_save"] is null &&
            JsonNode.DeepEquals(oldPlan, Run()["content_outgoing_batches"]) && reopened.CurrentNativeText == candidate.ToJsonString(),
            "The native writer did not persist an independent reply receipt or preserve the initial plan.");
        await progress.Exchange(report, "rejected", "temporary_failure");
        await VerifyConnectionContentOriginalResult(store, peer, connection, saved, runId,
            original, results, barrier, acknowledge, setOriginalReaderActive, reply: true);
        await VerifyWindowsConnectionIncomingReport(store, peer, connection, saved, report, progress, barrier, setOriginalReaderActive);
        TestAssert.That(JsonNode.DeepEquals(oldPlan, Run()["content_outgoing_batches"]) && Run()["content_initial_results"] is null,
            "Confirming a reply original rewrote its acknowledged initial leg.");
        online.Remove(peer.Id);
    }

    private static JsonObject NotesConnectionContentReport(JsonObject start, JsonObject batch, JsonObject initialPlan, string transport)
    {
        var wrapper = start["body"]!.DeepClone().AsObject();
        var records = batch["records"]!.AsArray();
        var hasOriginal = records.Any(row => row?["value"]?["attachments"] is JsonArray { Count: > 0 });
        var receivedOriginals = initialPlan["original_sizes"]!.AsObject();
        var now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        wrapper["kind"] = "personal_sync.report";
        wrapper["body"] = new JsonObject {
            ["format"] = batch["format"]!.DeepClone(), ["run_id"] = batch["run_id"]!.DeepClone(),
            ["state"] = "complete", ["trigger"] = PersonalSyncContract.AutoConnectionTrigger, ["transport"] = transport,
            ["sent"] = new JsonObject { ["notes"] = records.Count(row => row?["kind"]?.GetValue<string>() == "note"),
                ["tasks"] = 0, ["notebooks"] = 0 },
            ["received"] = initialPlan["sent"]!.DeepClone(), ["conflicts"] = 0, ["attachments_omitted"] = 0, ["oversized_skipped"] = 0,
            ["started_ms"] = start["created_ms"]!.DeepClone(), ["finished_ms"] = now, ["error"] = "none",
            ["attachments"] = new JsonObject { ["declared"] = hasOriginal ? 1 : 0, ["requested"] = receivedOriginals.Count,
                ["sent"] = hasOriginal ? 1 : 0, ["received"] = receivedOriginals.Count, ["reused"] = 0, ["preserved"] = 0, ["failed"] = 0,
                ["bytes"] = receivedOriginals.Sum(item => TelefonProtocolContract.Integer(item.Value)) },
            ["deletions"] = new JsonObject { ["pending"] = 0, ["deleted"] = 0, ["restored"] = 0, ["conflicts"] = 0, ["blocked"] = 0,
                ["trash"] = new JsonObject { ["notes"] = 0, ["tasks"] = 0, ["notebooks"] = 0, ["attachments"] = 0 } }
        };
        var frame = Message(PersonalSyncContract.ConnectionDataKind, wrapper);
        frame["expires_ms"] = now + 30_000;
        return frame;
    }

    private static async Task VerifyWindowsConnectionIncomingReport(TelefonStore store, TelefonPeer peer,
        TelefonConnection connection, NativeBookSaveState book, JsonObject report, ReplyProgressFixture progress,
        Func<Task> barrier, Action<bool> setOriginalReaderActive)
    {
        var id = report["message_id"]!.GetValue<string>();
        var body = report["body"]!["body"]!.AsObject();
        var runId = body["run_id"]!.GetValue<string>();
        JsonObject Run() => ConnectionContentRunMarker(store, peer.Id, runId);
        var originalExpiry = TelefonProtocolContract.Integer(Run()["expires_ms"]);
        var wrong = report.DeepClone().AsObject();
        wrong["body"]!["body"]!["transport"] = connection.Transport == "wifi" ? "bluetooth" : "wifi";
        await progress.Exchange(wrong, "rejected", "not_granted");
        wrong = report.DeepClone().AsObject();
        wrong["body"]!["body"]!["attachments"]!["received"] = 2;
        await progress.Exchange(wrong, "rejected", "invalid_schema");
        setOriginalReaderActive(false);
        await progress.Exchange(report, "rejected", "not_granted");
        setOriginalReaderActive(true);
        var currentBook = connection.ConnectionContentBook;
        connection.ConnectionContentBook = () => book with { Sequence = book.Sequence + 1 };
        await progress.Exchange(report, "rejected", "not_granted");
        connection.ConnectionContentBook = currentBook;
        TestAssert.That(Run()["content_received_report"] is null && progress.Successes.Count == 0, "A rejected report completed the run.");

        using var db = store.OpenDatabase(); db.Open(); using var command = db.CreateCommand();
        command.CommandText = $"CREATE TRIGGER fail_content_report_ack BEFORE UPDATE ON inbox WHEN NEW.message_id='{id}' " +
            "BEGIN SELECT RAISE(ABORT,'synthetic incoming report ACK failure'); END";
        command.ExecuteNonQuery();
        try
        {
            await progress.Exchange(report, "accepted", "none");
            await barrier();
            TestAssert.That(Run()["content_received_report"]?["ack_written"]?.GetValue<bool>() == false && progress.Successes.Count == 0,
                "A rolled-back report ACK completed the run.");
        }
        finally { command.CommandText = "DROP TRIGGER fail_content_report_ack"; command.ExecuteNonQuery(); }
        wrong = report.DeepClone().AsObject();
        wrong["body"]!["body"]!["conflicts"] = 1;
        await progress.Exchange(wrong, "rejected", "invalid_schema");
        await progress.Exchange(report, "duplicate", "none");
        await barrier();
        await progress.Exchange(report, "duplicate", "none");
        await barrier();
        var run = Run();
        TestAssert.That(run["content_received_report"]?["ack_written"]?.GetValue<bool>() == true &&
            TelefonProtocolContract.Integer(run["expires_ms"]) == Math.Min(originalExpiry, TelefonProtocolContract.Integer(report["expires_ms"])) &&
            JsonNode.DeepEquals(progress.Successes.Single(), body) && progress.Reports.Count == 0,
            "An exact report ACK did not complete the run once at its shortest deadline.");
    }

    private static async Task VerifyEmptyConnectionContentReply(PhoneCameraParentTests.Fixture fixture, JsonObject incoming, bool replyTask,
        List<JsonObject> replyFrames, ReplyProgressFixture progress, Func<Task> barrier, Func<JsonObject, Task> acknowledge)
    {
        var (store, peer, connection) = (fixture.Store, fixture.Peer, fixture.Connection);
        var runId = incoming["run_id"]!.GetValue<string>();
        var book = JsonNode.Parse("""
            {"personalSync":{"applied_batches":[],"counter":0,"entities":{}},"notizen":[],"aufgaben":[]}
            """)!.AsObject();
        if (replyTask)
        {
            book["notizen"]!.AsArray().Add(new JsonObject { ["id"] = "keep", ["titel"] = "Keep" });
            book["aufgaben"]!.AsArray().Add(new JsonObject { ["id"] = "reply-task", ["titel"] = "Shared task" });
        }
        var root = Path.Combine(Path.GetDirectoryName(fixture.Paths.Data)!, "empty-book-fixture");
        using var coordinator = new TelefonCoordinator(fixture.Paths, (_, _) => Task.CompletedTask, dataStore: store,
            foregroundEnabled: true, localOnly: true);
        var online = (Dictionary<string, TelefonConnection>)typeof(TelefonCoordinator)
            .GetField("online", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!.GetValue(coordinator)!;
        online.Add(peer.Id, connection);
        var previousOwner = new PersonalActorNativeSaveHost(root, book.ToJsonString()).Saved();
        var native = new PersonalActorNativeSaveHost(root, "", reopen: true) { ConnectionCoordinator = coordinator };
        var before = native.OpenConnectionContentBook() ?? throw new InvalidDataException("Missing newly opened primary.");
        TestAssert.That(before.Sequence == 0 && native.Saved() is null && before.BookSource != previousOwner?.BookSource,
            "Reopening the primary fabricated a writer or reused the old owner.");
        var diskBefore = File.ReadAllBytes(native.DataPath);
        coordinator.NativeSavedBook = native.Saved;
        coordinator.NativeConnectionContentBook = native.NativeConnectionContentBook;
        var offered = new TaskCompletionSource<JsonObject>(TaskCreationOptions.RunContinuationsAsynchronously);
        connection.ScopedConnectionBatchReady = offer => { offered.TrySetResult(offer); return Task.CompletedTask; };
        connection.ConnectionReplyBook = native.NativeConnectionContentBook;
        var offer = await offered.Task.WaitAsync(TimeSpan.FromSeconds(5));
        TestAssert.That(offer["connection_empty"]?.GetValue<bool>() == true &&
            offer["connection_book_opened"]?.GetValue<bool>() == true &&
            offer["connection_book_sha256"]?.GetValue<string>() == before.Sha256 &&
            offer["body"]?["records"] is JsonArray { Count: 0 } &&
            native.NativeConnectionContentBook() == before && diskBefore.AsSpan().SequenceEqual(File.ReadAllBytes(native.DataPath)),
            "The empty incoming leg did not offer its original untouched source.");
        JsonNode? Receipt() => ConnectionContentBookReceipt(store, peer.Id, runId);
        TestAssert.That(Receipt()?["empty"]?.GetValue<bool>() == true && JsonNode.DeepEquals(Receipt()?["before"], Receipt()?["after"]),
            "The empty leg lacks a separate no-write receipt.");
        var messageId = offer["pending_message_id"]!.GetValue<string>();
        var token = offer["commit_token"]!.GetValue<string>();
        var reply = ConnectionContentReplyFixture(incoming, empty: true);
        var source = before;
        if (replyTask)
        {
            AddConnectionContentReplyTask(reply, connection.AuthenticatedLocalId!);
            var entity = reply["records"]![0]!.AsObject();
            var candidate = book.DeepClone().AsObject();
            var sync = candidate["personalSync"]!.AsObject();
            sync["actor_id"] = connection.AuthenticatedLocalId;
            sync["counter"] = 1;
            sync["entities"]!["task\0reply-task"] = new JsonObject { ["state"] = "live", ["hash"] = entity["hash"]!.DeepClone(),
                ["clock"] = entity["clock"]!.DeepClone(), ["modified_ms"] = 1 };
            candidate["aufgaben"]![0]!["personalGeaendert"] = 1;
            var saveId = 1;
            Task<JsonObject> Save(JsonObject content, string claim, bool projection = true) => native.SaveBridgeEnvelopeAsync(new JsonObject {
                ["cmd"] = "speichern", ["id"] = saveId++, ["text"] = content.ToJsonString(),
                ["personalConnectionLauf"] = new JsonObject { ["before"] = before.Sha256, ["peer"] = peer.Id,
                    ["messageId"] = messageId, ["token"] = claim, ["replyProjection"] = projection }
            });
            var changedContent = candidate.DeepClone().AsObject();
            changedContent["aufgaben"]![0]!["titel"] = "Changed task";
            TestAssert.That((await Save(changedContent, token))["ok"]?.GetValue<bool>() == false &&
                (await Save(candidate, token + "-other"))["ok"]?.GetValue<bool>() == false &&
                (await Save(candidate, token, projection: false))["ok"]?.GetValue<bool>() == false &&
                native.NativeConnectionContentBook() == before && diskBefore.AsSpan().SequenceEqual(File.ReadAllBytes(native.DataPath)),
                "An invalid projection claim changed the native file.");
            TestAssert.That((await Save(candidate, token))["ok"]?.GetValue<bool>() == true, "Projection-only native SaveACK did not succeed.");
            source = native.Saved() ?? throw new InvalidDataException("Missing projected saved book.");
            TestAssert.That(source.Sequence == before.Sequence + 1 && Receipt()?["reply_source"]?["sha256"]?.GetValue<string>() == source.Sha256 &&
                JsonNode.DeepEquals(Receipt()?["before"], Receipt()?["after"]) &&
                new PersonalActorNativeSaveHost(root, "", reopen: true).CurrentNativeText == candidate.ToJsonString(),
                "The projection source lost its separate native sequence or no-write input receipt.");
        }
        await VerifyConnectionContentReplyProjectionAsync(native, peer.Id, messageId, token, source, reply, barrier);
        await barrier(); await barrier();
        var sent = replyFrames.Single();
        TestAssert.That(JsonNode.DeepEquals(sent["body"]?["body"], reply) && progress.Reports.Count == 0,
            "The original reader did not send the canonical reply or skipped its batch acknowledgement.");
        await acknowledge(sent);
        await barrier(); await barrier();
        await VerifyConnectionContentReplyReport(store, peer, connection, native, source, progress, reply, 0, barrier, acknowledge, receivedNotes: 0);
        TestAssert.That(native.NativeConnectionContentBook() == source &&
            (replyTask || diskBefore.AsSpan().SequenceEqual(File.ReadAllBytes(native.DataPath))),
            "Completing the empty incoming leg changed the saved source.");
        online.Remove(peer.Id);
    }

    private static async Task<Func<bool>?> VerifyConnectionContentInitialBatches(TelefonStore store, TelefonPeer peer,
        JsonObject requestFrame, JsonObject request, Func<JsonObject, string, string, Task> exchange, bool originalWindow,
        int originalSize, string originalHash)
    {
        var runId = request["run_id"]!.GetValue<string>();
        var envelope = requestFrame["body"]!.AsObject();
        var format = request["format"]!.GetValue<int>();
        JsonObject Note(string id)
        {
            var value = new JsonObject { ["title"] = id, ["text"] = "", ["html"] = "", ["notebook_id"] = "",
                ["symbol"] = "", ["created_ms"] = 1, ["modified_ms"] = 1, ["attachments"] = new JsonArray() };
            if (originalWindow && id == "a")
                value["attachments"] = new JsonArray(new JsonObject { ["attachment_id"] = "original", ["name"] = "Original.png",
                    ["kind"] = "image", ["mime"] = "image/png", ["size"] = originalSize, ["sha256"] = originalHash });
            if (format == 14) value["origin_app"] = "notes";
            return new JsonObject { ["kind"] = "note", ["id"] = id, ["state"] = "live", ["value"] = value,
                ["clock"] = new JsonArray(new JsonObject { ["actor_id"] = peer.Id, ["counter"] = 1 }),
                ["modified_ms"] = 1, ["hash"] = PersonalSyncContract.ProjectionHash(value) };
        }
        var first = Note("a");
        var last = Note("b");
        var hash = PersonalSyncContract.RecordsHash(new JsonArray(first.DeepClone(), last.DeepClone()));
        JsonObject Batch(int sequence, bool final, JsonObject? row, bool reply = false, string? recordsHash = null)
        {
            var wrapped = envelope.DeepClone().AsObject();
            wrapped["kind"] = "personal_sync.batch";
            wrapped["body"] = new JsonObject { ["format"] = format, ["run_id"] = runId, ["batch_id"] = Guid.NewGuid().ToString("D"),
                ["sequence"] = sequence, ["last"] = final, ["reply"] = reply, ["records_hash"] = recordsHash ?? hash,
                ["records"] = row is null ? new JsonArray() : new JsonArray(row.DeepClone()) };
            return Message(PersonalSyncContract.ConnectionDataKind, wrapped);
        }
        var initial = Batch(0, false, first);
        var final = Batch(1, true, last);
        final["expires_ms"] = TelefonProtocolContract.Integer(final["created_ms"]) + 20_000;
        using var db = store.OpenDatabase(); db.Open();
        void Sql(string sql) { using var cmd = db.CreateCommand(); cmd.CommandText = sql; cmd.ExecuteNonQuery(); }
        string? State(JsonObject frame)
        {
            using var cmd = db.CreateCommand();
            cmd.CommandText = "SELECT state FROM inbox WHERE peer_id=$peer AND kind='personal_sync.connection_data' AND message_id=$id";
            cmd.Parameters.AddWithValue("$peer", peer.Id);
            cmd.Parameters.AddWithValue("$id", frame["message_id"]!.GetValue<string>());
            return cmd.ExecuteScalar() as string;
        }
        var runs = new PersonalSyncStore(store);
        long Now() => DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
        JsonObject? Window(Microsoft.Data.Sqlite.SqliteConnection connection)
        {
            using var cmd = connection.CreateCommand();
            var key = $"personal_run:{peer.Id}:{runId}";
            cmd.CommandText = "SELECT value FROM meta WHERE key=$key";
            cmd.Parameters.AddWithValue("$key", key);
            return cmd.ExecuteScalar() is byte[] raw
                ? JsonNode.Parse(store.Open("personal_run", key, raw))?["content_original_window"] as JsonObject : null;
        }
        await exchange(initial, "rejected", "not_granted");
        Sql($"CREATE TRIGGER fail_start_ack BEFORE INSERT ON meta WHEN NEW.key='personal_run:{peer.Id}:{runId}' " +
            "AND EXISTS(SELECT 1 FROM meta WHERE key=NEW.key) BEGIN SELECT RAISE(ABORT,'synthetic ACK receipt failure'); END");
        try
        {
            await exchange(requestFrame, "accepted", "none");
            await exchange(initial, "rejected", "not_granted");
            TestAssert.That(State(initial) is null, "A batch was staged without the durable request ACK.");
        }
        finally { Sql("DROP TRIGGER fail_start_ack"); }
        await exchange(requestFrame, "duplicate", "none");
        await exchange(Batch(0, false, first, reply: true), "rejected", "not_granted");
        await exchange(Batch(0, false, null), "rejected", "invalid_schema");
        Sql("CREATE TRIGGER fail_content_batch_ack BEFORE UPDATE OF state ON inbox WHEN NEW.state='staged_ack_written' " +
            "BEGIN SELECT RAISE(ABORT,'synthetic batch ACK receipt failure'); END");
        try
        {
            await exchange(initial, "accepted", "none");
            await exchange(Batch(0, false, first, reply: true), "rejected", "not_granted");
            TestAssert.That(State(initial) == "staged", "The failed ACK receipt became durable.");
        }
        finally { Sql("DROP TRIGGER fail_content_batch_ack"); }
        if (!originalWindow) await exchange(initial, "duplicate", "none");
        await exchange(Batch(1, true, last, recordsHash: new string('f', 64)), "rejected", "invalid_schema");
        await exchange(final, "accepted", "none");
        await exchange(Batch(2, true, last), "rejected", "invalid_schema");
        TestAssert.That(Window(db) is null, "An original window started without a confirmed batch group.");
        await exchange(initial, "duplicate", "none");
        await exchange(Batch(1, true, last, reply: true), "rejected", "not_granted");
        TestAssert.That(State(initial) == "staged_ack_written" && State(final) == "staged_ack_written" &&
            runs.ReadyBatches(Now()).Count == 0 && runs.LoadRun(peer.Id, runId, Now())?.ExpiresMs == TelefonProtocolContract.Integer(final["expires_ms"]),
            "The batch group lost the exact ACK, minimum deadline, or normal pending-queue fence.");
        if (!originalWindow) return null;
        var durable = Window(db) ?? throw new InvalidDataException("The original window was not staged.");
        TestAssert.That(durable["written"]?.GetValue<bool>() == true &&
            TelefonProtocolContract.Integer(durable["frame"]?["expires_ms"]) == TelefonProtocolContract.Integer(final["expires_ms"]),
            "The original window was not written or did not inherit the shortest deadline.");
        return () =>
        {
            using var connection = store.OpenDatabase(); connection.Open();
            return Window(connection)?["ack_received"]?.GetValue<bool>() == true;
        };
    }

    private static byte[] ConnectionWindowOriginal()
    {
        var minimal = Convert.FromBase64String(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGNgYGAAAAAEAAH2FzhVAAAAAElFTkSuQmCC");
        var textLength = 8 * PersonalSyncContract.ChunkRaw;
        var chunk = new byte[textLength + 12];
        BinaryPrimitives.WriteInt32BigEndian(chunk.AsSpan(0, 4), textLength);
        "tEXtComment\0"u8.CopyTo(chunk.AsSpan(4));
        chunk.AsSpan(16, textLength - 8).Fill((byte)'a');
        var crc = uint.MaxValue;
        foreach (var b in chunk.AsSpan(4, textLength + 4))
        {
            crc ^= b;
            for (var bit = 0; bit < 8; bit++)
                crc = (crc >> 1) ^ ((crc & 1) == 0 ? 0u : 0xEDB88320u);
        }
        BinaryPrimitives.WriteUInt32BigEndian(chunk.AsSpan(textLength + 8), ~crc);
        return [.. minimal[..^12], .. chunk, .. minimal[^12..]];
    }

    private static async Task VerifyConnectionContentNativeBook(PhoneCameraParentTests.Fixture fixture, byte[] original,
        Action<bool> setOriginalReaderActive, bool originalResult, List<JsonObject> results,
        Func<Task> barrier, Func<JsonObject, Task> acknowledge, bool replyBatches, bool replyTask, List<JsonObject>? replyFrames,
        ReplyProgressFixture? progress, bool openNative)
    {
        var peer = fixture.Peer;
        var connection = fixture.Connection;
        var store = fixture.Store;
        var baseBook = new JsonObject {
            ["personalSync"] = new JsonObject { ["applied_batches"] = new JsonArray() },
            ["notizen"] = new JsonArray(new JsonObject { ["id"] = "local", ["titel"] = "Unchanged local note" })
        };
        if (replyTask) baseBook["aufgaben"] = new JsonArray(new JsonObject { ["id"] = "reply-task", ["titel"] = "Shared task" });
        var nativeRoot = Path.Combine(Path.GetDirectoryName(fixture.Paths.Data)!, "connection-book-fixture");
        using var coordinator = new TelefonCoordinator(fixture.Paths, (_, _) => Task.CompletedTask, dataStore: store,
            foregroundEnabled: true, localOnly: true);
        var online = (Dictionary<string, TelefonConnection>)typeof(TelefonCoordinator)
            .GetField("online", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!.GetValue(coordinator)!;
        online.Add(peer.Id, connection);
        var native = new PersonalActorNativeSaveHost(nativeRoot, baseBook.ToJsonString()) { ConnectionCoordinator = coordinator };
        if (openNative)
        {
            native = new PersonalActorNativeSaveHost(nativeRoot, "", reopen: true) { ConnectionCoordinator = coordinator };
            TestAssert.That(native.Saved() is null && native.OpenConnectionContentBook()?.Sequence == 0,
                "The reopened primary did not provide a distinct readback baseline.");
        }
        coordinator.NativeSavedBook = native.Saved;
        coordinator.NativeConnectionContentBook = native.NativeConnectionContentBook;
        connection.ConnectionReplyBook = native.NativeConnectionContentBook;
        var before = native.NativeConnectionContentBook() ?? throw new InvalidDataException("Missing initial book.");
        var offered = new TaskCompletionSource<JsonObject>(TaskCreationOptions.RunContinuationsAsynchronously);
        connection.ScopedConnectionBatchReady = value => { offered.TrySetResult(value); return Task.CompletedTask; };
        var offer = await offered.Task.WaitAsync(TimeSpan.FromSeconds(5));
        TestAssert.That(offer["content_scope"] is null && offer["connection_book_sha256"]?.GetValue<string>() == before.Sha256 &&
            offer["connection_book_opened"]?.GetValue<bool>() == openNative &&
            offer["connection_content_mode"]?.GetValue<string>() == (connection.Transport == "wifi" ? "two_way" : "phone_import"),
            "The regular reader did not deliver the protected full/import book claim.");
        var body = offer["body"]!.AsObject();
        var messageId = offer["pending_message_id"]!.GetValue<string>();
        var token = offer["commit_token"]!.GetValue<string>();
        var data = body["attachment_data"]!.AsObject().Single().Value!.GetValue<string>();
        TestAssert.That(Convert.FromBase64String(data[(data.IndexOf(',') + 1)..]).AsSpan().SequenceEqual(original),
            "The native input does not contain the verified original.");
        var candidate = baseBook.DeepClone().AsObject();
        candidate["personalSync"]!["applied_batches"]!.AsArray().Add(token);
        candidate["notizen"]!.AsArray().Add(new JsonObject { ["id"] = "a", ["titel"] = "a",
            ["anhaenge"] = new JsonArray(new JsonObject { ["id"] = "original", ["name"] = "Original.png", ["art"] = "image", ["daten"] = data })
        });
        candidate["notizen"]!.AsArray().Add(new JsonObject { ["id"] = "b", ["titel"] = "b" });
        var reply = ConnectionContentReplyFixture(body, connection.Transport == "bluetooth");
        if (replyTask) AddConnectionContentReplyTask(reply, connection.AuthenticatedLocalId!);
        if (progress?.TestProjection == true)
        {
            var entities = new JsonObject();
            foreach (var row in reply["records"]!.AsArray().OfType<JsonObject>())
                entities[row["kind"]!.GetValue<string>() + "\0" + row["id"]!.GetValue<string>()] = new JsonObject {
                    ["hash"] = row["hash"]!.DeepClone(), ["state"] = "live", ["clock"] = row["clock"]!.DeepClone(),
                    ["modified_ms"] = row["modified_ms"]!.DeepClone() };
            candidate["personalSync"]!["entities"] = entities;
        }
        var id = 1;
        Task<JsonObject> Save(JsonObject value, string marker) => native.SaveBridgeEnvelopeAsync(new JsonObject {
            ["cmd"] = "speichern", ["id"] = id++, ["text"] = value.ToJsonString(),
            ["personalConnectionLauf"] = new JsonObject { ["before"] = before.Sha256, ["peer"] = peer.Id,
                ["messageId"] = messageId, ["token"] = marker }
        });
        var diskBefore = File.ReadAllBytes(native.DataPath);
        var bad = candidate.DeepClone().AsObject();
        bad["notizen"]![1]!["anhaenge"]![0]!["name"] = "Different.png";
        TestAssert.That((await Save(bad, token))["ok"]?.GetValue<bool>() == false, "A changed original was saved.");
        setOriginalReaderActive(false);
        TestAssert.That((await Save(candidate, token))["ok"]?.GetValue<bool>() == false, "Inactive reader saved the book.");
        setOriginalReaderActive(true);
        TestAssert.That(native.NativeConnectionContentBook() == before && diskBefore.AsSpan().SequenceEqual(File.ReadAllBytes(native.DataPath)),
            "Rejected saves changed the native book or its writer sequence.");
        await barrier();
        TestAssert.That(results.Count == 0, "An original result was offered before native save.");
        TestAssert.That((await Save(candidate, token))["ok"]?.GetValue<bool>() == true, "Actual native save failed.");
        var after = native.Saved() ?? throw new InvalidDataException("Missing resulting saved book.");
        TestAssert.That(after.BookSource == before.BookSource && after.Sequence == before.Sequence + 1 &&
            after.Sha256 == BaumSyncSnapshot.Hash(candidate.ToJsonString()), "The book did not advance exactly one native sequence.");
        var receipt = ConnectionContentBookReceipt(store, peer.Id, body["run_id"]!.GetValue<string>());
        TestAssert.That(receipt?["after"]?["sha256"]?.GetValue<string>() == after.Sha256 &&
            receipt["commit_token"]?.GetValue<string>() == token, "Missing exact durable save receipt.");
        var reopened = new PersonalActorNativeSaveHost(nativeRoot, "", reopen: true);
        TestAssert.That(reopened.CurrentNativeText == candidate.ToJsonString() && !diskBefore.AsSpan().SequenceEqual(File.ReadAllBytes(native.DataPath)),
            "Reopened encrypted book differs from the confirmed original-preserving candidate.");
        if (progress?.TestProjection == true)
        {
            await VerifyConnectionContentReplyProjectionAsync(native, peer.Id, messageId, token, after, reply, barrier);
            TestAssert.That(replyFrames!.Count == 0 &&
                ConnectionContentRunMarker(store, peer.Id, body["run_id"]!.GetValue<string>())["content_reply_batches"] is null,
                "The queued renderer projection escaped before original results were acknowledged.");
        }
        else if (replyBatches)
            TestAssert.Throws<InvalidOperationException>(() => connection.StageConnectionContentReply(native.Snapshot()!, [reply]),
                "Reply staged before the original result ACK.");
        if (originalResult)
            await VerifyConnectionContentOriginalResult(store, peer, connection, after, body["run_id"]!.GetValue<string>(),
                original, results, barrier, acknowledge, setOriginalReaderActive);
        if (progress?.TestProjection == true)
        {
            await barrier(); await barrier();
            TestAssert.That(replyFrames!.Count == 1 && JsonNode.DeepEquals(replyFrames[0]["body"]?["body"], reply),
                "The original reader did not automatically stage and send the confirmed reply projection.");
        }
        else if (replyBatches)
        {
            var plan = replyFrames is not null && connection.Transport == "wifi"
                ? reply["records"]!.AsArray().Select((record, sequence) =>
                {
                    var separate = reply.DeepClone().AsObject();
                    separate["batch_id"] = Guid.NewGuid().ToString("D");
                    separate["sequence"] = sequence;
                    separate["last"] = sequence == reply["records"]!.AsArray().Count - 1;
                    separate["records"] = new JsonArray(record!.DeepClone());
                    return separate;
                }).ToArray() : [reply];
            var ids = VerifyConnectionContentReplyStage(store, peer, connection, native.Snapshot()!, body, plan, setOriginalReaderActive);
            if (replyFrames is not null)
                await VerifyConnectionContentReplyWire(store, peer, connection, after, native, body["run_id"]!.GetValue<string>(),
                    ids, replyFrames, barrier, acknowledge, setOriginalReaderActive, progress!, original, reply);
        }
        online.Remove(peer.Id);  // Fixture still drives this original connection until its normal close.
    }

    private static void AddConnectionContentReplyTask(JsonObject reply, string actorId)
    {
        var value = new JsonObject { ["title"] = "Shared task", ["note"] = "", ["due"] = "", ["priority"] = 2,
            ["completed"] = false, ["remind"] = false, ["lead_days"] = 0, ["reminder_minute"] = 480,
            ["uid"] = "", ["parent_uid"] = "", ["order"] = 0, ["created_ms"] = 1, ["modified_ms"] = 1 };
        if (reply["format"]?.GetValue<int>() == 14) value["origin_app"] = "organizer";
        var rows = reply["records"]!.AsArray();
        rows.Add(new JsonObject { ["kind"] = "task", ["id"] = "reply-task", ["state"] = "live", ["value"] = value,
            ["clock"] = new JsonArray(new JsonObject { ["actor_id"] = actorId, ["counter"] = 1 }),
            ["modified_ms"] = 1, ["hash"] = PersonalSyncContract.ProjectionHash(value) });
        reply["records_hash"] = PersonalSyncContract.RecordsHash(rows);
    }

    private static async Task VerifyConnectionContentReplyProjectionAsync(PersonalActorNativeSaveHost native, string peerId,
        string messageId, string token, NativeBookSaveState saved, JsonObject batch, Func<Task> barrier)
    {
        async Task Send(JsonObject reply, string sha256, string claim)
        {
            using var document = BridgeDispatcherContract.Parse(new JsonObject {
                ["cmd"] = "telefon_personal_connection_content_reply", ["kennung"] = peerId, ["sha256"] = sha256,
                ["messageId"] = messageId, ["token"] = claim, ["batches"] = new JsonArray(reply.DeepClone()),
                ["conflicts"] = 0, ["oversized"] = 0 }.ToJsonString());
            await native.QueueConnectionContentProjectionAsync(document.RootElement, initial: false);
        }
        await TestAssert.ThrowsAsync<InvalidOperationException>(() => Send(batch, new string('0', 64), token),
            "A different native book was accepted for the reply.");
        await TestAssert.ThrowsAsync<InvalidOperationException>(() => Send(batch, saved.Sha256, token + "-other"),
            "A different protected batch token was accepted.");
        var forged = batch.DeepClone().AsObject();
        var records = forged["records"]!.AsArray();
        if (records.Count > 0)
        {
            records[0]!["clock"]![0]!["counter"] = 2;
            forged["records_hash"] = PersonalSyncContract.RecordsHash(records);
            await TestAssert.ThrowsAsync<InvalidDataException>(() => Send(forged, saved.Sha256, token),
                "A reply clock absent from the saved book was accepted.");
        }
        await Send(batch, saved.Sha256, token);
        await barrier();
    }

    private static JsonObject ConnectionContentReplyFixture(JsonObject incoming, bool empty)
    {
        var rows = empty ? new JsonArray() : incoming["records"]!.DeepClone().AsArray();
        return new JsonObject { ["format"] = incoming["format"]!.DeepClone(), ["run_id"] = incoming["run_id"]!.DeepClone(),
            ["batch_id"] = Guid.NewGuid().ToString("D"), ["sequence"] = 0, ["last"] = true, ["reply"] = true,
            ["records_hash"] = PersonalSyncContract.RecordsHash(rows), ["records"] = rows };
    }

    private static IReadOnlyList<string> VerifyConnectionContentReplyStage(TelefonStore store, TelefonPeer peer, TelefonConnection connection,
        NativeActorBookSnapshot snapshot, JsonObject original, IReadOnlyList<JsonObject> plan, Action<bool> setOriginalReaderActive)
    {
        var reply = plan[0];
        var runId = reply["run_id"]!.GetValue<string>();
        var importing = connection.Transport == "bluetooth";
        if (importing)
            TestAssert.Throws<InvalidOperationException>(() => connection.StageConnectionContentReply(snapshot,
                [ConnectionContentReplyFixture(original, false)]), "Import accepted a Notes record in the Organizer reply.");
        setOriginalReaderActive(false);
        TestAssert.Throws<InvalidOperationException>(() => connection.StageConnectionContentReply(snapshot, plan),
            "The inactive reader staged a reply.");
        setOriginalReaderActive(true);
        using var db = store.OpenDatabase(); db.Open(); using var command = db.CreateCommand();
        command.CommandText = "CREATE TRIGGER fail_content_reply BEFORE INSERT ON outbox WHEN NEW.kind='personal_sync.connection_data' " +
            "BEGIN SELECT RAISE(ABORT,'synthetic reply batch failure'); END";
        command.ExecuteNonQuery();
        try
        {
            TestAssert.Throws<Microsoft.Data.Sqlite.SqliteException>(() => connection.StageConnectionContentReply(snapshot, plan),
                "The synthetic outgoing batch failure was not propagated.");
            TestAssert.That(ConnectionContentRunMarker(store, peer.Id, runId)["content_reply_batches"] is null,
                "A failed reply partially committed.");
            command.CommandText = "SELECT COUNT(*) FROM personal_attachment_transfer WHERE direction='outgoing'";
            TestAssert.That((long)command.ExecuteScalar()! == 0, "A failed reply left original data.");
        }
        finally { command.CommandText = "DROP TRIGGER fail_content_reply"; command.ExecuteNonQuery(); }
        var ids = connection.StageConnectionContentReply(snapshot, plan);
        var id = ids[0];
        TestAssert.That(ids.Count == plan.Count && connection.StageConnectionContentReply(snapshot, plan).SequenceEqual(ids),
            "Exact reply retry changed its IDs.");
        command.CommandText = "SELECT payload FROM outbox WHERE peer_id=$peer AND message_id=$id AND transport_policy='connection_only'";
        command.Parameters.AddWithValue("$peer", peer.Id);
        command.Parameters.AddWithValue("$id", id);
        var encrypted = command.ExecuteScalar() as byte[] ?? throw new InvalidDataException("The typed reply was not staged.");
        var saved = JsonNode.Parse(store.Open("outbox", id, encrypted))!.AsObject();
        TestAssert.That(saved["kind"]?.GetValue<string>() == PersonalSyncContract.ConnectionDataKind &&
            saved["body"]?["kind"]?.GetValue<string>() == "personal_sync.batch" &&
            JsonNode.DeepEquals(saved["body"]?["body"], reply) &&
            store.OutboxMessage(peer.Id, id) is null &&
            store.Due(peer.Id, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(), transport: connection.Transport)
                .All(item => item.Id != id), "The reply escaped the original-reader queue.");
        var marker = ConnectionContentRunMarker(store, peer.Id, runId)["content_reply_batches"]!.AsObject();
        TestAssert.That(marker["original_sizes"]!.AsObject().Count == (importing ? 0 : 1) &&
            marker["acknowledged_count"]?.GetValue<int>() == 0, "Unexpected original manifest or fabricated batch ACK.");
        return ids;
    }

    private static async Task VerifyConnectionContentReplyWire(TelefonStore store, TelefonPeer peer, TelefonConnection connection,
        NativeBookSaveState saved, PersonalActorNativeSaveHost native, string runId, IReadOnlyList<string> ids, List<JsonObject> frames,
        Func<Task> barrier, Func<JsonObject, Task> acknowledge, Action<bool> setOriginalReaderActive,
        ReplyProgressFixture progress, byte[] original, JsonObject reply)
    {
        int Count() => ConnectionContentRunMarker(store, peer.Id, runId)["content_reply_batches"]!["acknowledged_count"]!.GetValue<int>();
        await barrier(); await barrier();
        var first = frames.Single();
        TestAssert.That(first["message_id"]?.GetValue<string>() == ids[0] && Count() == 0, "The first frame escaped sequence zero.");
        var hash = Convert.ToHexString(SHA256.HashData(original)).ToLowerInvariant();
        var importing = connection.Transport == "bluetooth";
        var window = ReplyOriginalWindow(first, reply, hash, 0, 8);
        if (progress.TestOriginals)
            await progress.Exchange(window, "rejected", importing ? "not_granted" : "temporary_failure");
        if (ids.Count > 1)
        {
            await acknowledge(new JsonObject { ["message_id"] = ids[1] });
            await barrier();
        }
        setOriginalReaderActive(false);
        await acknowledge(first);
        await barrier();
        setOriginalReaderActive(true);
        connection.ConnectionReplyBook = () => saved with { Sequence = saved.Sequence + 1 };
        await acknowledge(first);
        await barrier();
        connection.ConnectionReplyBook = native.NativeConnectionContentBook;
        TestAssert.That(Count() == 0 && frames.Count == 1 && progress.Reports.Count == 0,
            "Unsent, foreign, or stale-book ACK advanced the reply.");
        using (var db = store.OpenDatabase())
        {
            db.Open(); using var trigger = db.CreateCommand();
            trigger.CommandText = $"CREATE TRIGGER fail_content_reply_ack BEFORE INSERT ON meta WHEN NEW.key='personal_run:{peer.Id}:{runId}' " +
                "BEGIN SELECT RAISE(ABORT,'synthetic reply ACK receipt failure'); END";
            trigger.ExecuteNonQuery();
            try
            {
                await acknowledge(first);
                await barrier();
                TestAssert.That(Count() == 0 && frames.Count == 1, "An uncommitted ACK advanced the reply.");
            }
            finally { trigger.CommandText = "DROP TRIGGER fail_content_reply_ack"; trigger.ExecuteNonQuery(); }
        }
        typeof(TelefonConnection).GetField("nextConnectionContentBatchAttempt", System.Reflection.BindingFlags.NonPublic |
            System.Reflection.BindingFlags.Instance)!.SetValue(connection, 0L);
        await barrier(); await barrier();
        TestAssert.That(frames.Count == 2 && JsonNode.DeepEquals(frames[1], first), "Retry produced another reply frame.");
        await acknowledge(first);
        await barrier(); await barrier();
        if (ids.Count > 1)
        {
            var second = frames[2];
            TestAssert.That(frames.Count == 3 && Count() == 1 && second["message_id"]?.GetValue<string>() == ids[1] &&
                second["body"]?["body"]?["last"]?.GetValue<bool>() == true, "The ACK did not release the exact final batch.");
            await acknowledge(second);
            await barrier();
        }
        TestAssert.That(Count() == ids.Count && frames.Count == ids.Count + 1, "Reply was not acknowledged exactly once in order.");
        if (progress.TestOriginals)
            await VerifyConnectionContentOutgoingOriginals(store, peer, connection, progress, first, reply, original, hash,
                window, barrier, acknowledge, setOriginalReaderActive);
        await barrier(); await barrier();
        if (importing || progress.TestOriginals)
            await VerifyConnectionContentReplyReport(store, peer, connection, native, saved, progress, reply, original.Length, barrier, acknowledge);
        else
            TestAssert.That(progress.Reports.Count == 0 && progress.Successes.Count == 0, "A reply original awaiting results allowed a report.");
    }

    private sealed record ReplyProgressFixture(Func<JsonObject, string, string, Task> Exchange, List<JsonObject> Chunks,
        List<JsonObject> Reports, List<JsonObject> Successes, bool TestOriginals, bool TestProjection = false);

    private static JsonObject ReplyOriginalControl(JsonObject batchFrame, JsonObject batch, string kind, JsonObject body)
    {
        var frame = batchFrame.DeepClone().AsObject();
        var envelope = frame["body"]!.AsObject();
        frame["message_id"] = Guid.NewGuid().ToString("D");
        envelope["kind"] = kind;
        body["format"] = 2;
        body["reply"] = batch["reply"]!.DeepClone();
        body["run_id"] = batch["run_id"]!.DeepClone();
        body["records_hash"] = batch["records_hash"]!.DeepClone();
        envelope["body"] = body;
        return frame;
    }

    private static JsonObject ReplyOriginalWindow(JsonObject frame, JsonObject batch, string hash, int start, int end) =>
        ReplyOriginalControl(frame, batch, "personal_sync.attachment_request", new JsonObject { ["wants"] =
            new JsonArray(new JsonObject { ["sha256"] = hash, ["ranges"] = new JsonArray(new JsonArray(start, end)) }) });

    private static async Task VerifyConnectionContentOutgoingOriginals(TelefonStore store, TelefonPeer peer, TelefonConnection connection,
        ReplyProgressFixture fixture, JsonObject frame, JsonObject batch, byte[] original, string hash, JsonObject first,
        Func<Task> barrier, Func<JsonObject, Task> acknowledge, Action<bool> setOriginalReaderActive, JsonObject? replyBatch = null)
    {
        var runId = batch["run_id"]!.GetValue<string>();
        var reply = batch["reply"]!.GetValue<bool>();
        var planKey = reply ? "content_reply_batches" : "content_outgoing_batches";
        JsonNode Plan() => ConnectionContentRunMarker(store, peer.Id, runId)[planKey]!;
        var result = ReplyOriginalControl(frame, batch, "personal_sync.attachment_result",
            new JsonObject { ["sha256"] = hash, ["state"] = "complete", ["error"] = "none" });
        var importing = connection.Transport == "bluetooth";
        if (importing)
        {
            await fixture.Exchange(first, "rejected", "not_granted");
            await fixture.Exchange(result, "rejected", "not_granted");
            TestAssert.That(fixture.Chunks.Count == 0 && Plan()["outgoing_results"] is null, "Import exposed reverse originals.");
            return;
        }
        var wrongLeg = ReplyOriginalWindow(frame, batch, hash, 0, 8);
        wrongLeg["body"]!["body"]!["reply"] = !reply;
        await fixture.Exchange(wrongLeg, "rejected", "not_granted");
        await fixture.Exchange(result, "rejected", "temporary_failure");
        if (replyBatch is not null) await fixture.Exchange(replyBatch, "rejected", "temporary_failure");
        await fixture.Exchange(ReplyOriginalWindow(frame, batch, hash, 0, 9), "rejected", "not_granted");
        await fixture.Exchange(ReplyOriginalWindow(frame, batch, new string('a', 64), 0, 1), "rejected", "not_granted");
        using var db = store.OpenDatabase(); db.Open(); using var trigger = db.CreateCommand();
        var id = first["message_id"]!.GetValue<string>();
        trigger.CommandText = $"CREATE TRIGGER fail_reply_window_ack BEFORE UPDATE ON inbox WHEN NEW.message_id='{id}' " +
            "BEGIN SELECT RAISE(ABORT,'synthetic window ACK receipt failure'); END";
        trigger.ExecuteNonQuery();
        try
        {
            await fixture.Exchange(first, "accepted", "none");
            await barrier();
            TestAssert.That(fixture.Chunks.Count == 0, "Chunks escaped without a durable request ACK.");
        }
        finally { trigger.CommandText = "DROP TRIGGER fail_reply_window_ack"; trigger.ExecuteNonQuery(); }
        await fixture.Exchange(first, "duplicate", "none");
        await barrier();
        var chunk = fixture.Chunks.Single();
        setOriginalReaderActive(false);
        await acknowledge(chunk);
        await barrier();
        setOriginalReaderActive(true);
        TestAssert.That(Plan()["outgoing_acked_chunks"] is null, "An inactive reader acknowledged the chunk.");
        await fixture.Exchange(ReplyOriginalWindow(frame, batch, hash, 8, 9), "rejected", "temporary_failure");
        using var reconstructed = new MemoryStream();
        for (var index = 0; index < 9; index++)
        {
            if (index == 8)
            {
                await fixture.Exchange(result, "rejected", "temporary_failure");
                await fixture.Exchange(ReplyOriginalWindow(frame, batch, hash, 8, 9), "accepted", "none");
                await barrier();
            }
            TestAssert.That(fixture.Chunks.Count == index + 1, "Unacknowledged or missing original chunk.");
            var piece = fixture.Chunks[index];
            var body = piece["body"]!["body"]!.AsObject();
            TestAssert.That(body["index"]?.GetValue<int>() == index && body["sha256"]?.GetValue<string>() == hash &&
                body["reply"]?.GetValue<bool>() == reply && JsonNode.DeepEquals(piece["expires_ms"], first["expires_ms"]),
                "An original chunk crossed its bound leg, window or deadline.");
            reconstructed.Write(Convert.FromBase64String(body["data"]!.GetValue<string>()));
            await acknowledge(piece);
            await barrier(); await barrier();
        }
        TestAssert.That(reconstructed.ToArray().AsSpan().SequenceEqual(original), "Reply original bytes changed.");
        var resultId = result["message_id"]!.GetValue<string>();
        trigger.CommandText = $"CREATE TRIGGER fail_reply_result_ack BEFORE UPDATE ON inbox WHEN NEW.message_id='{resultId}' " +
            "BEGIN SELECT RAISE(ABORT,'synthetic result ACK receipt failure'); END";
        trigger.ExecuteNonQuery();
        string ResultReceipt()
        {
            using var query = db.CreateCommand();
            query.CommandText = "SELECT state FROM inbox WHERE peer_id=$peer AND message_id=$id";
            query.Parameters.AddWithValue("$peer", peer.Id);
            query.Parameters.AddWithValue("$id", resultId);
            return (string)query.ExecuteScalar()!;
        }
        try
        {
            await fixture.Exchange(result, "accepted", "none");
            await barrier();
            TestAssert.That(ResultReceipt() == "staged" && fixture.Reports.Count == 0, "A failed Result ACK receipt released a report.");
            if (replyBatch is not null) await fixture.Exchange(replyBatch, "rejected", "temporary_failure");
        }
        finally { trigger.CommandText = "DROP TRIGGER fail_reply_result_ack"; trigger.ExecuteNonQuery(); }
        await fixture.Exchange(result, "duplicate", "none");
        await barrier();
        TestAssert.That(Plan()["outgoing_window"] is null && Plan()["outgoing_acked_chunks"]?[hash]?.GetValue<long>() == 511 &&
            Plan()["outgoing_results"]?[hash]?.GetValue<string>() == resultId && ResultReceipt() == "staged_ack_written",
            "Written chunks and the exact result did not become durable.");
        await fixture.Exchange(ReplyOriginalWindow(frame, batch, hash, 0, 1), "rejected", "not_granted");
    }

    private static async Task VerifyConnectionContentReplyReport(TelefonStore store, TelefonPeer peer, TelefonConnection connection,
        PersonalActorNativeSaveHost native, NativeBookSaveState saved, ReplyProgressFixture fixture, JsonObject batch, int bytes,
        Func<Task> barrier, Func<JsonObject, Task> acknowledge, int receivedNotes = 2)
    {
        var runId = batch["run_id"]!.GetValue<string>();
        JsonNode Plan() => ConnectionContentRunMarker(store, peer.Id, runId)["content_reply_batches"]!;
        bool Confirmed() => Plan()["report_acknowledged"]?.GetValue<bool>() == true;
        var frame = fixture.Reports.Single();
        var report = frame["body"]!["body"]!.AsObject();
        var importing = connection.Transport == "bluetooth";
        var tasks = batch["records"]!.AsArray().Count(row => row?["kind"]?.GetValue<string>() == "task");
        var notes = batch["records"]!.AsArray().Count(row => row?["kind"]?.GetValue<string>() == "note");
        TestAssert.That(JsonNode.DeepEquals(report["format"], batch["format"]) && report["run_id"]?.GetValue<string>() == runId &&
            report["state"]?.GetValue<string>() == "complete" && report["transport"]?.GetValue<string>() == connection.Transport &&
            report["trigger"]?.GetValue<string>() == PersonalSyncContract.AutoConnectionTrigger &&
            report["sent"]?["tasks"]?.GetValue<int>() == tasks && report["sent"]?["notes"]?.GetValue<int>() == notes &&
            report["received"]?["notes"]?.GetValue<int>() == receivedNotes &&
            report["attachments"]?["bytes"]?.GetValue<long>() == bytes * (importing ? 1L : 2L),
            $"The report does not match the acknowledged data: {report}");
        TestAssert.That(Plan()["report_written"]?.GetValue<bool>() == true && !Confirmed() && fixture.Successes.Count == 0,
            "The report was completed without its ACK.");
        await acknowledge(new JsonObject { ["message_id"] = Guid.NewGuid().ToString("D") });
        connection.ConnectionReplyBook = () => saved with { Sequence = saved.Sequence + 1 };
        await acknowledge(frame);
        await barrier();
        TestAssert.That(!Confirmed() && fixture.Successes.Count == 0, "A foreign or stale-book report ACK completed the run.");
        connection.ConnectionReplyBook = native.NativeConnectionContentBook;
        using var db = store.OpenDatabase(); db.Open(); using var trigger = db.CreateCommand();
        trigger.CommandText = $"CREATE TRIGGER fail_content_report_ack BEFORE INSERT ON meta WHEN NEW.key='personal_run:{peer.Id}:{runId}' " +
            "BEGIN SELECT RAISE(ABORT,'synthetic report ACK receipt failure'); END";
        trigger.ExecuteNonQuery();
        try
        {
            await acknowledge(frame);
            await barrier();
            TestAssert.That(!Confirmed() && fixture.Successes.Count == 0, "An uncommitted report ACK announced success.");
        }
        finally { trigger.CommandText = "DROP TRIGGER fail_content_report_ack"; trigger.ExecuteNonQuery(); }
        typeof(TelefonConnection).GetField("nextConnectionContentReplyReportAttempt", System.Reflection.BindingFlags.NonPublic |
            System.Reflection.BindingFlags.Instance)!.SetValue(connection, 0L);
        await barrier(); await barrier();
        TestAssert.That(fixture.Reports.Count == 2 && JsonNode.DeepEquals(fixture.Reports[1], frame), "Report replay changed its frame.");
        await acknowledge(frame);
        await barrier();
        await acknowledge(frame);
        await barrier();
        TestAssert.That(Confirmed() && fixture.Successes.Count == 1 && JsonNode.DeepEquals(fixture.Successes[0], report),
            "Only the exact durable report ACK may complete the run, once.");
    }

    private static JsonNode? ConnectionContentBookReceipt(TelefonStore store, string peerId, string runId)
        => ConnectionContentRunMarker(store, peerId, runId)["content_initial_save"];

    private static JsonObject ConnectionContentRunMarker(TelefonStore store, string peerId, string runId)
    {
        using var db = store.OpenDatabase(); db.Open(); using var query = db.CreateCommand();
        var key = $"personal_run:{peerId}:{runId}";
        query.CommandText = "SELECT value FROM meta WHERE key=$key";
        query.Parameters.AddWithValue("$key", key);
        return JsonNode.Parse(store.Open("personal_run", key, (byte[])query.ExecuteScalar()!))!.AsObject();
    }

    private static async Task VerifyConnectionContentOriginalResult(TelefonStore store, TelefonPeer peer,
        TelefonConnection connection, NativeBookSaveState saved, string runId, byte[] original,
        List<JsonObject> results, Func<Task> barrier, Func<JsonObject, Task> acknowledge, Action<bool> setOriginalReaderActive, bool reply = false)
    {
        await barrier(); await barrier();
        var frame = results.Single();
        var hash = Convert.ToHexString(SHA256.HashData(original)).ToLowerInvariant();
        var body = frame["body"]!["body"]!.AsObject();
        TestAssert.That(body["format"]?.GetValue<int>() == 2 && body["run_id"]?.GetValue<string>() == runId &&
            body["reply"]?.GetValue<bool>() == reply && body["state"]?.GetValue<string>() == "complete" &&
            body["sha256"]?.GetValue<string>() == hash && store.OutboxMessage(peer.Id, frame["message_id"]!.GetValue<string>()) is null,
            "The result does not describe the saved original.");
        var resultKey = reply ? "content_reply_results" : "content_initial_results";
        JsonNode? Receipt() => ConnectionContentRunMarker(store, peer.Id, runId)[resultKey]?[hash];
        bool Confirmed() => Receipt()?["ack_received"]?.GetValue<bool>() == true;
        TestAssert.That(Receipt()?["written"]?.GetValue<bool>() == true && !Confirmed(), "Missing write proof or fabricated result ACK.");
        await acknowledge(new JsonObject { ["message_id"] = Guid.NewGuid().ToString("D") });
        await barrier();
        setOriginalReaderActive(false);
        await acknowledge(frame);
        await barrier();
        setOriginalReaderActive(true);
        var currentBook = connection.ConnectionContentBook;
        connection.ConnectionContentBook = () => saved with { Sequence = saved.Sequence + 1 };
        await acknowledge(frame);
        await barrier();
        TestAssert.That(!Confirmed(), "A different reader or same-byte write confirmed a stale result.");
        connection.ConnectionContentBook = currentBook;
        using (var db = store.OpenDatabase())
        {
            db.Open(); using var trigger = db.CreateCommand();
            trigger.CommandText = $"CREATE TRIGGER fail_content_result_ack BEFORE INSERT ON meta WHEN NEW.key='personal_run:{peer.Id}:{runId}' " +
                "BEGIN SELECT RAISE(ABORT,'synthetic result receipt failure'); END";
            trigger.ExecuteNonQuery();
            try
            {
                await acknowledge(frame);
                await barrier();
                TestAssert.That(!Confirmed(), "A failed SQLite result ACK was announced as durable.");
            }
            finally { trigger.CommandText = "DROP TRIGGER fail_content_result_ack"; trigger.ExecuteNonQuery(); }
        }
        typeof(TelefonConnection).GetField("nextConnectionContentResultAttempt", System.Reflection.BindingFlags.NonPublic |
            System.Reflection.BindingFlags.Instance)!.SetValue(connection, 0L);
        await barrier(); await barrier();
        TestAssert.That(results.Count == 2 && JsonNode.DeepEquals(results[1], frame), "Original result retry changed its frame.");
        await acknowledge(frame);
        await barrier();
        TestAssert.That(Confirmed() && results.Count == 2, "The exact ACK did not complete the saved original.");
    }

    private static JsonObject ConnectionOriginalChunk(JsonObject window, byte[] original, int index, bool corrupt = false)
    {
        var envelope = window["body"]!.DeepClone().AsObject();
        var pull = envelope["body"]!.AsObject();
        var offset = index * PersonalSyncContract.ChunkRaw;
        var length = Math.Min(PersonalSyncContract.ChunkRaw, original.Length - offset);
        var bytes = original.AsSpan(offset, length).ToArray();
        if (corrupt) bytes[^1] ^= 1;
        envelope["kind"] = "personal_sync.attachment_chunk";
        envelope["body"] = new JsonObject { ["format"] = 2, ["run_id"] = pull["run_id"]!.DeepClone(),
            ["reply"] = pull["reply"]!.DeepClone(), ["records_hash"] = pull["records_hash"]!.DeepClone(), ["index"] = index,
            ["sha256"] = pull["wants"]![0]!["sha256"]!.DeepClone(), ["data"] = Convert.ToBase64String(bytes) };
        var frame = Message(PersonalSyncContract.ConnectionDataKind, envelope);
        frame["expires_ms"] = window["expires_ms"]!.DeepClone();
        return frame;
    }

    private static async Task VerifyConnectionContentOriginalBytes(TelefonStore store, TelefonPeer peer, byte[] original,
        JsonObject firstWindow, List<JsonObject> windows, Func<JsonObject, string, string, Task> exchange,
        Func<Task> barrier, Func<JsonObject, Task> acknowledge)
    {
        using var db = store.OpenDatabase(); db.Open();
        var windowCount = windows.Count;
        void Sql(string statement) { using var cmd = db.CreateCommand(); cmd.CommandText = statement; cmd.ExecuteNonQuery(); }
        int Chunks()
        {
            using var cmd = db.CreateCommand();
            cmd.CommandText = "SELECT COUNT(*) FROM personal_attachment_chunk WHERE direction='incoming'";
            return Convert.ToInt32(cmd.ExecuteScalar());
        }
        bool Complete()
        {
            using var cmd = db.CreateCommand();
            cmd.CommandText = "SELECT complete FROM personal_attachment_transfer WHERE direction='incoming'";
            return Convert.ToInt64(cmd.ExecuteScalar()) == 1;
        }

        await exchange(ConnectionOriginalChunk(firstWindow, original, 8), "rejected", "not_granted");
        TestAssert.That(Chunks() == 0, "An out-of-window piece was stored.");
        var first = ConnectionOriginalChunk(firstWindow, original, 0);
        var firstId = first["message_id"]!.GetValue<string>();
        Sql($"CREATE TRIGGER fail_chunk_ack BEFORE UPDATE OF state ON inbox WHEN NEW.message_id='{firstId}' " +
            "BEGIN SELECT RAISE(ABORT,'synthetic piece ACK receipt failure'); END");
        try
        {
            await exchange(first, "accepted", "none");
            await exchange(ConnectionOriginalChunk(firstWindow, original, 0), "rejected", "invalid_schema");
            for (var index = 1; index < 8; index++)
                await exchange(ConnectionOriginalChunk(firstWindow, original, index), "accepted", "none");
            await barrier();
            TestAssert.That(windows.Count == windowCount && Chunks() == 8 && !Complete(),
                "Window advanced before all chunk ACKs or marked an incomplete original complete.");
        }
        finally { Sql("DROP TRIGGER fail_chunk_ack"); }
        await exchange(first, "duplicate", "none");
        await barrier();
        TestAssert.That(windows.Count == windowCount + 1, "No follow-on window after exact chunk replay.");
        var tail = windows[^1];
        TestAssert.That(JsonNode.DeepEquals(tail["body"]?["body"]?["wants"]?[0]?["ranges"], new JsonArray(new JsonArray(8, 9))),
            "The follow-on window requested the wrong piece.");
        await acknowledge(tail);
        await barrier();
        await exchange(ConnectionOriginalChunk(tail, original, 8, corrupt: true), "rejected", "invalid_schema");
        TestAssert.That(Chunks() == 8 && !Complete(), "Invalid original was accepted or left data.");
        await exchange(ConnectionOriginalChunk(tail, original, 8), "accepted", "none");
        await barrier();
        await exchange(first, "duplicate", "none");
        TestAssert.That(Chunks() == 9 && Complete() && windows.Count == windowCount + 1, "Verified original did not complete exactly once.");
        var window = tail["body"]!["body"]!.AsObject();
        var runId = window["run_id"]!.GetValue<string>();
        var recordsHash = window["records_hash"]!.GetValue<string>();
        var hash = window["wants"]![0]!["sha256"]!.GetValue<string>();
        var leg = window["reply"]!.GetValue<bool>() ? 1 : 0;
        using var query = db.CreateCommand();
        query.CommandText = "SELECT chunk_index,payload FROM personal_attachment_chunk WHERE direction='incoming' AND reply=$reply ORDER BY chunk_index";
        query.Parameters.AddWithValue("$reply", leg);
        using var rows = query.ExecuteReader();
        using var copy = new MemoryStream();
        while (rows.Read())
            copy.Write(store.Open("personal_attachment_chunk", $"{peer.Id}:{runId}:{leg}:incoming:{recordsHash}:{hash}:{rows.GetInt32(0)}", (byte[])rows[1]));
        TestAssert.That(copy.ToArray().AsSpan().SequenceEqual(original), "Stored original bytes changed.");
    }

    private static async Task ScopedConnectionRequestAsync(string transport, bool originals = false, bool initiate = false,
        bool nonElectedPeer = false, bool supersedeBeforeAck = false)
    {
        static Task<TelefonAck?> PublishControls(TelefonStore store, TelefonPeer peer, JsonObject message)
        {
            var body = message["body"]!.AsObject();
            switch (message["kind"]!.GetValue<string>())
            {
                case "capabilities.update":
                    store.UpdatePeerProtocol(peer.Id, TelefonProtocolContract.Integer(body["revision"]), body["items"]!.AsObject(), 0, null);
                    break;
                case "grants.update":
                    store.UpdatePeerProtocol(peer.Id, 0, null, TelefonProtocolContract.Integer(body["revision"]), body["grants"]!.AsObject());
                    break;
                case "personal_sync.settings":
                    store.SetPersonalSettings(peer.Id, remoteOwnDevice: body["own_device"]!.GetValue<bool>());
                    break;
                default: throw new InvalidOperationException("A connection-only request entered the ordinary receiver.");
            }
            return Task.FromResult<TelefonAck?>(null);
        }

        var localId = initiate || nonElectedPeer ? "00000000-0000-4000-8000-000000000000" : "ffffffff-ffff-4fff-bfff-ffffffffffff";
        using var fixture = new PhoneCameraParentTests.Fixture(transport, receive: PublishControls,
            lifetime: TimeSpan.FromSeconds(35), authenticatedLocalId: localId);
        var store = fixture.Store;
        var peer = fixture.Peer;
        var connection = fixture.Connection;
        var active = true;
        connection.CurrentConnectionReader = source => ReferenceEquals(source, connection) && Volatile.Read(ref active);
        var offers = new List<JsonObject>();
        var offerArrived = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        connection.ScopedConnectionBatchReady = value => { offers.Add(value); offerArrived.TrySetResult(); return Task.CompletedTask; };
        store.SavePeers([peer]);
        store.SetPersonalSettings(peer.Id, ownDevice: true, remoteOwnDevice: true);
        store.SetLocalGrant("personal_notes_sync", true);
        store.SetLocalGrant("personal_tasks_sync", true);
        var desktop = store.LoadOrCreateIdentity() with { Id = localId };
        typeof(TelefonStore).GetMethod("SaveIdentity", System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!
            .Invoke(store, [desktop]);
        CryptographicOperations.ZeroMemory(desktop.PrivateKey);
        store.ChangeSharedSetting(peer.Id, peer.PublicKey, "content_mode", JsonValue.Create("phone_scope")!);
        var local = store.ChangeSharedSetting(peer.Id, peer.PublicKey, "auto_mode", JsonValue.Create("connection")!);
        var caps = TelefonProtocolContract.DesktopCapabilities();
        foreach (var module in new[] { "personal_notes_sync", "personal_tasks_sync" })
        {
            var versions = caps["items"]![module]!["versions"]!.AsArray();
            caps["items"]![module]!["versions"] = new JsonArray(versions.Select(TelefonProtocolContract.Integer)
                .Append(PersonalSyncContract.AutoConnectionVersion).Where(version => version != 14).Order()
                .Select(version => (JsonNode?)JsonValue.Create((int)version)).ToArray());
        }
        var grants = TelefonProtocolContract.DesktopGrants();
        grants["personal_notes_sync"] = true;
        grants["personal_tasks_sync"] = true;
        var agreed = SharedSyncSettings.Merge(SharedSyncSettings.Create(peer.Id), local, peer.Id, desktop.Id);
        var collection = PhoneContentScope.Create(["phone-note"], ["phone-task"]);
        var request = new JsonObject { ["format"] = 3, ["run_id"] = Guid.NewGuid().ToString("D"),
            ["trigger"] = PersonalSyncContract.AutoConnectionTrigger, ["modules"] = new JsonArray("notes", "tasks") };
        var runId = request["run_id"]!.GetValue<string>();
        var frame = Message(PhoneContentScope.DataKind, PhoneContentScope.Wrap("personal_sync.request", request, collection));
        long written = 0, received = 0;
        var checkSharedAck = !supersedeBeforeAck && !initiate && !nonElectedPeer;
        JsonObject? sharedSettingsFrame = null;
        async Task Ack(string id)
        {
            await fixture.Send(new JsonObject { ["type"] = "ack", ["message_id"] = id,
                ["status"] = "accepted", ["error"] = "none" }, written++);
        }
        async Task<JsonObject> Exchange(JsonObject packet)
        {
            await fixture.Send(packet, written++);
            while (true)
            {
                var response = await fixture.Read(received++);
                if (response["type"]?.GetValue<string>() != "message") return response;
                if (checkSharedAck && sharedSettingsFrame is null && response["kind"]?.GetValue<string>() == SharedSyncSettings.Kind &&
                    JsonNode.DeepEquals(response["body"], agreed))
                {
                    sharedSettingsFrame = response;
                    continue;
                }
                await Ack(response["message_id"]!.GetValue<string>());
            }
        }
        async Task Expect(JsonObject packet, string status, string error = "none")
        {
            var actual = await Exchange(packet);
            TestAssert.That(JsonNode.DeepEquals(actual["message_id"], packet["message_id"]) &&
                actual["status"]?.GetValue<string>() == status && actual["error"]?.GetValue<string>() == error,
                $"Unexpected {transport} receipt for {packet["kind"]}: {actual}");
        }

        var run = connection.RunAsync();
        try
        {
            await Expect(Message("capabilities.update", caps), "accepted");
            await Expect(Message("grants.update", new JsonObject { ["revision"] = 1, ["grants"] = grants }), "accepted");
            await Expect(Message("personal_sync.settings", new JsonObject { ["format"] = 1, ["own_device"] = true }), "accepted");
            await Expect(Message(SharedSyncSettings.Kind, agreed), "accepted");
            foreach (var part in PhoneContentScope.Chunks(collection))
                await Expect(Message(PhoneContentScope.Kind, part), "accepted");
            TestAssert.That(!connection.CanOfferScopedConnectionStart(), "A connection without actually advertised capabilities offered to initiate.");
            var runs = new PersonalSyncStore(store);
            long Now() => DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
            if (checkSharedAck)
            {
                async Task FlushAck(string id)
                {
                    await Ack(id);
                    var ping = new JsonObject { ["type"] = "ping", ["ping_id"] = Guid.NewGuid().ToString("D"), ["sent_ms"] = Now() };
                    var pong = await Exchange(ping);
                    TestAssert.That(pong["type"]?.GetValue<string>() == "pong" && JsonNode.DeepEquals(ping["ping_id"], pong["ping_id"]),
                        "Shared settings ACK displaced the active reader.");
                }
                var actual = sharedSettingsFrame?["message_id"]?.GetValue<string>()
                    ?? throw new InvalidDataException("Missing actual shared settings frame.");
                Volatile.Write(ref active, false);
                await FlushAck(actual);
                TestAssert.That(store.OutboxMessage(peer.Id, actual) is not null && connection.AcknowledgedContentSettings is null,
                    "An inactive reader consumed the previously written settings.");
                Volatile.Write(ref active, true);
                await FlushAck(actual);
                var acknowledged = SharedSyncSettings.ConnectionContentHash(agreed);
                TestAssert.That(store.OutboxMessage(peer.Id, actual) is null &&
                    connection.AcknowledgedContentSettings == acknowledged,
                    "The current reader did not confirm its actual settings write.");
                var changed = SharedSyncSettings.Change(agreed, desktop.Id, peer.Id, "skip_deletions", JsonValue.Create(false)!);
                var unsent = store.Enqueue(peer.Id, SharedSyncSettings.Kind, changed, 60_000, Now() + 60_000);
                await FlushAck(unsent);
                TestAssert.That(store.OutboxMessage(peer.Id, unsent) is not null && connection.AcknowledgedContentSettings == acknowledged,
                    "An ACK for an unsent settings message changed proof or consumed an Outbox row.");
                store.CompleteOutbox(peer.Id, unsent);
            }
            await Expect(frame, "rejected", "not_granted");
            TestAssert.That(runs.LoadRun(peer.Id, runId, Now()) is null, "Missing local wire announcement persisted a run.");

            var localCaps = caps.DeepClone().AsObject();
            localCaps["revision"] = store.NextOwnRevision("capabilities");
            var announcement = Message("capabilities.update", localCaps);
            await connection.SendPlainAsync(announcement);
            TestAssert.That(JsonNode.DeepEquals(announcement, await fixture.Read(received++)), "Local capability did not reach the original reader.");
            if (!supersedeBeforeAck && !initiate && !nonElectedPeer)
            {
                var envelope = new JsonObject { ["format"] = 1, ["content_mode"] = "phone_import",
                    ["settings_sha256"] = "62ff4324c1c68b6eb1f418ca319b37a154ddd46d21c5a73ee2221f66d6b9a54c",
                    ["kind"] = "personal_sync.request", ["body"] = request.DeepClone() };
                var unnegotiated = Message(PersonalSyncContract.ConnectionDataKind, envelope);
                await Expect(unnegotiated, "rejected", "not_granted");
                var malformed = envelope.DeepClone().AsObject();
                malformed["content_mode"] = "phone_scope";
                var invalid = Message(PersonalSyncContract.ConnectionDataKind, malformed);
                await Expect(invalid, "rejected", "invalid_schema");
                TestAssert.That(runs.LoadRun(peer.Id, runId, Now()) is null &&
                    !store.HasIncomingReceipt(peer.Id, unnegotiated["message_id"]!.GetValue<string>()) &&
                    !store.HasIncomingReceipt(peer.Id, invalid["message_id"]!.GetValue<string>()),
                    "Connection content without its own negotiation persisted run or receipt data.");
            }
            if (supersedeBeforeAck)
            {
                // Keep the request's ACK waiting after its SQLite commit, then supersede its capability.
                var firstReceipt = frame["message_id"]!.GetValue<string>();
                var nextCaps = localCaps.DeepClone().AsObject();
                TestAssert.That(await fixture.Writer.WaitAsync(TimeSpan.FromSeconds(5)), "Could not hold the encrypted writer.");
                try
                {
                    await fixture.Send(frame, written++);
                    using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(5));
                    while (!store.HasIncomingReceipt(peer.Id, firstReceipt))
                        await Task.Delay(10, deadline.Token);
                    nextCaps["revision"] = store.NextOwnRevision("capabilities");
                }
                finally { fixture.Writer.Release(); }
                var rejectedAck = await fixture.Read(received++);
                TestAssert.That(JsonNode.DeepEquals(rejectedAck["message_id"], frame["message_id"]) &&
                    rejectedAck["status"]?.GetValue<string>() == "rejected" && rejectedAck["error"]?.GetValue<string>() == "not_granted",
                    "A capability revision changed before the ACK, but the original acceptance was sent.");
                var nextAnnouncement = Message("capabilities.update", nextCaps);
                await connection.SendPlainAsync(nextAnnouncement);
                TestAssert.That(JsonNode.DeepEquals(nextAnnouncement, await fixture.Read(received++)), "The new capability was not sent.");
                var competing = request.DeepClone().AsObject();
                var competingId = Guid.NewGuid().ToString("D");
                competing["run_id"] = competingId;
                var packet = Message(PhoneContentScope.DataKind, PhoneContentScope.Wrap("personal_sync.request", competing, collection));
                await Expect(packet, "rejected", "not_granted");
                TestAssert.That(runs.LoadRun(peer.Id, runId, Now())?.Policy == "connection_only" &&
                    runs.LoadRun(peer.Id, competingId, Now()) is null &&
                    !store.HasIncomingReceipt(peer.Id, packet["message_id"]!.GetValue<string>()),
                    "The unsent ACK released the first committed admission.");
                await fixture.Send(new JsonObject { ["type"] = "close", ["reason"] = "normal" }, written++);
                await run;
                return;
            }
            if (nonElectedPeer)
            {
                await Expect(frame, "rejected", "not_granted");
                TestAssert.That(runs.LoadRun(peer.Id, runId, Now()) is null &&
                    !store.HasIncomingReceipt(peer.Id, frame["message_id"]!.GetValue<string>()),
                    "The non-elected peer left a persisted run or receipt.");
                await fixture.Send(new JsonObject { ["type"] = "close", ["reason"] = "normal" }, written++);
                await run;
                return;
            }
            if (initiate)
            {
                var original = "%PDF-1.4\nWindows initiated fixture\n%%EOF\n"u8.ToArray();
                var sha = Convert.ToHexString(SHA256.HashData(original)).ToLowerInvariant();
                var originalUrl = $"data:application/pdf;base64,{Convert.ToBase64String(original)}";
                var savedText = new JsonObject
                {
                    ["personalSync"] = new JsonObject(),
                    ["notizen"] = new JsonArray(new JsonObject { ["id"] = "phone-note", ["anhaenge"] = new JsonArray(new JsonObject
                    {
                        ["id"] = "original", ["name"] = "Initial.pdf", ["art"] = "pdf", ["daten"] = originalUrl
                    }) })
                }.ToJsonString();
                var book = new NativeBookSaveState("synthetic-book", 7, BaumSyncSnapshot.Hash(savedText));
                var fingerprint = TelefonCrypto.Fingerprint(peer.PublicKey);
                TestAssert.That(connection.CanOfferScopedConnectionStart(), "The elected reader did not become ready after original capability and scope.");
                TestAssert.Throws<InvalidOperationException>(() => connection.PrepareScopedConnectionStart(new string('b', 64), book),
                    "A different pairing fingerprint obtained a native start plan.");
                var plan = connection.PrepareScopedConnectionStart(fingerprint, book);
                var token = plan["token"]!.GetValue<string>();
                TestAssert.That(JsonNode.DeepEquals(plan, connection.PrepareScopedConnectionStart(fingerprint, book)) &&
                    plan["format"]?.GetValue<int>() == 3 && JsonNode.DeepEquals(plan["scope"], collection),
                    "A repeated offer or unnegotiated format changed the elected start.");
                var start = new JsonObject { ["format"] = 3, ["run_id"] = plan["run_id"]!.DeepClone(),
                    ["trigger"] = PersonalSyncContract.AutoConnectionTrigger, ["modules"] = new JsonArray("notes", "tasks") };
                var count = 0;
                void Stage(JsonObject reference, string authority)
                {
                    TestAssert.That(JsonNode.DeepEquals(reference, PhoneContentScope.Reference(collection)) && authority.Length == 64,
                        "The native initiator lost its exact collection or reader binding.");
                    count++;
                }
                active = false;
                TestAssert.Throws<InvalidOperationException>(() => connection.StartScopedConnection(token, start, book, Stage),
                    "An earlier reader's plan was consumed by an inactive reader.");
                active = true;
                TestAssert.Throws<InvalidOperationException>(() => connection.StartScopedConnection(token, start, book, Stage),
                    "A stale launch claim revived.");
                var fresh = connection.PrepareScopedConnectionStart(fingerprint, book);
                var freshToken = fresh["token"]!.GetValue<string>();
                start["run_id"] = fresh["run_id"]!.DeepClone();
                TestAssert.Throws<InvalidOperationException>(() => connection.StartScopedConnection(freshToken, start,
                    book with { BookSource = "other-book" }, Stage), "A replacement native book started a scoped run.");
                fresh = connection.PrepareScopedConnectionStart(fingerprint, book);
                freshToken = fresh["token"]!.GetValue<string>();
                start["run_id"] = fresh["run_id"]!.DeepClone();
                var content = new JsonObject
                {
                    ["title"] = "Initial original", ["text"] = "", ["html"] = "", ["notebook_id"] = "", ["symbol"] = "",
                    ["created_ms"] = 1, ["modified_ms"] = 1,
                    ["attachments"] = new JsonArray(new JsonObject
                    {
                        ["attachment_id"] = "original", ["name"] = "Initial.pdf", ["kind"] = "pdf", ["mime"] = "application/pdf",
                        ["size"] = original.Length, ["sha256"] = sha
                    })
                };
                var records = new JsonArray(new JsonObject
                {
                    ["kind"] = "note", ["id"] = "phone-note", ["state"] = "live", ["modified_ms"] = 1,
                    ["clock"] = new JsonArray(new JsonObject { ["actor_id"] = desktop.Id, ["counter"] = 1 }),
                    ["value"] = content, ["hash"] = PersonalSyncContract.ProjectionHash(content)
                });
                var aggregate = PersonalSyncContract.RecordsHash(records);
                JsonObject Batch() => new()
                {
                    ["format"] = 3, ["run_id"] = start["run_id"]!.DeepClone(), ["batch_id"] = Guid.NewGuid().ToString("D"),
                    ["sequence"] = 0, ["last"] = true, ["reply"] = false, ["records"] = records.DeepClone(),
                    ["records_hash"] = aggregate
                };
                using var db = store.OpenDatabase(); db.Open(); using var sql = db.CreateCommand();
                sql.CommandText = """
                    CREATE TRIGGER fail_initial_second BEFORE INSERT ON outbox
                    WHEN NEW.transport_policy='connection_only' AND (SELECT COUNT(*) FROM outbox WHERE transport_policy='connection_only')=1
                    BEGIN SELECT RAISE(ABORT,'test initial rollback'); END
                    """;
                sql.ExecuteNonQuery();
                TestAssert.Throws<Microsoft.Data.Sqlite.SqliteException>(() =>
                    connection.StageScopedConnectionStart(freshToken, start, [Batch()], savedText, book, () => book),
                    "A failed second insert did not abort the entire initial group.");
                sql.CommandText = "SELECT COUNT(*) FROM outbox WHERE transport_policy='connection_only'";
                TestAssert.That(count == 0 && (long)sql.ExecuteScalar()! == 0 &&
                    runs.LoadRun(peer.Id, start["run_id"]!.GetValue<string>(), Now()) is null, "An initial staging failure left a partial run.");
                sql.CommandText = "DROP TRIGGER fail_initial_second"; sql.ExecuteNonQuery();
                fresh = connection.PrepareScopedConnectionStart(fingerprint, book);
                freshToken = fresh["token"]!.GetValue<string>();
                start["run_id"] = fresh["run_id"]!.DeepClone();
                var initialRunId = start["run_id"]!.GetValue<string>();
                var initialBatch = Batch();
                NativeBookSaveState? currentBook = null;
                connection.ConnectionReplyBook = () => currentBook;
                connection.StageScopedConnectionStart(freshToken, start, [initialBatch], savedText, book, () => book);
                TestAssert.That(!connection.CanOfferScopedConnectionStart(), "The elected reader attempted a second native start.");
                TestAssert.Throws<InvalidOperationException>(() => connection.StartScopedConnection(freshToken, start, book, Stage), "The consumed token replayed.");
                sql.CommandText = "SELECT message_id FROM outbox WHERE transport_policy='connection_only' ORDER BY rowid";
                var ids = new List<string>();
                using (var frames = sql.ExecuteReader()) while (frames.Read()) ids.Add(frames.GetString(0));
                TestAssert.That(ids.Count == 2 && runs.LoadRun(peer.Id, initialRunId, Now())?.Policy == "connection_only" &&
                    ids.All(id => store.OutboxMessage(peer.Id, id) is null), "The atomic start escaped to the legacy queue.");
                Task InitialAck(string id) => fixture.Send(new JsonObject { ["type"] = "ack", ["message_id"] = id,
                    ["status"] = "accepted", ["error"] = "none" }, written++);
                async Task FencePing()
                {
                    var ping = Guid.NewGuid().ToString("D");
                    await fixture.Send(new JsonObject { ["type"] = "ping", ["ping_id"] = ping, ["sent_ms"] = Now() }, written++);
                    var pong = await fixture.Read(received++);
                    TestAssert.That(pong["ping_id"]?.GetValue<string>() == ping, "An unconfirmed initial frame escaped the saved-book gate.");
                }
                await InitialAck(ids[0]);
                await FencePing();
                currentBook = book;
                var sentRequest = await fixture.Read(received++);
                TestAssert.That(sentRequest["message_id"]?.GetValue<string>() == ids[0] &&
                    JsonNode.DeepEquals(sentRequest["body"]?["body"], start), "The initial request did not precede its batches.");
                await InitialAck(ids[1]);
                await InitialAck(ids[0]);
                var sentBatch = await fixture.Read(received++);
                while (sentBatch["message_id"]?.GetValue<string>() == ids[0]) sentBatch = await fixture.Read(received++);
                TestAssert.That(sentBatch["message_id"]?.GetValue<string>() == ids[1] &&
                    JsonNode.DeepEquals(sentBatch["body"]?["body"], initialBatch), "An early ACK removed an unsent initial batch.");
                await InitialAck(ids[1]);
                await FencePing();
                sql.CommandText = "SELECT COUNT(*) FROM outbox WHERE transport_policy='connection_only'";
                TestAssert.That((long)sql.ExecuteScalar()! == 0 && store.PersonalSuccess(peer.Id) is null,
                    "Initial ACKs did not drain their exact frames or falsely confirmed the entire run.");
                JsonObject OriginalControl(string kind, JsonObject payload)
                {
                    payload["format"] = 2; payload["reply"] = false; payload["run_id"] = initialRunId;
                    payload["records_hash"] = aggregate;
                    return Message(PhoneContentScope.DataKind, PhoneContentScope.Wrap($"personal_sync.attachment_{kind}", payload, collection));
                }
                var window = OriginalControl("request", new JsonObject
                {
                    ["wants"] = new JsonArray(new JsonObject { ["sha256"] = sha, ["ranges"] = new JsonArray(new JsonArray(0, 1)) })
                });
                var result = OriginalControl("result", new JsonObject { ["sha256"] = sha, ["state"] = "complete", ["error"] = "none" });
                await Expect(result, "rejected", "not_granted");
                await Expect(window, "accepted");
                var sentChunk = await fixture.Read(received++);
                var chunk = sentChunk["body"]!["body"]!.AsObject();
                TestAssert.That(sentChunk["body"]?["kind"]?.GetValue<string>() == "personal_sync.attachment_chunk" &&
                    chunk["reply"]?.GetValue<bool>() == false && chunk["sha256"]?.GetValue<string>() == sha &&
                    Convert.FromBase64String(chunk["data"]!.GetValue<string>()).AsSpan().SequenceEqual(original),
                    "The initial Notes-facing window did not return the exact source-book bytes.");
                await InitialAck(sentChunk["message_id"]!.GetValue<string>());
                await Expect(result, "accepted");
                await Expect(result, "duplicate");
                TestAssert.That((long)sql.ExecuteScalar()! == 0 && store.PersonalSuccess(peer.Id) is null,
                    "An initial-original result falsely completed the elected run.");
                var replyBatch = Batch();
                replyBatch["reply"] = true;
                var returned = Message(PhoneContentScope.DataKind, PhoneContentScope.Wrap("personal_sync.batch", replyBatch, collection));
                var reportBody = new JsonObject
                {
                    ["format"] = 3, ["run_id"] = initialRunId, ["state"] = "complete", ["trigger"] = PersonalSyncContract.AutoConnectionTrigger,
                    ["transport"] = "wifi", ["sent"] = Counts(), ["received"] = Counts(), ["conflicts"] = 0,
                    ["attachments_omitted"] = 0, ["oversized_skipped"] = 0, ["started_ms"] = Now(), ["finished_ms"] = Now(), ["error"] = "none",
                    ["attachments"] = new JsonObject { ["declared"] = 1, ["requested"] = 1, ["sent"] = 1, ["received"] = 1,
                        ["reused"] = 0, ["preserved"] = 0, ["failed"] = 0, ["bytes"] = original.Length },
                    ["deletions"] = new JsonObject { ["pending"] = 0, ["deleted"] = 0, ["restored"] = 0, ["conflicts"] = 0, ["blocked"] = 0,
                        ["trash"] = new JsonObject { ["notes"] = 0, ["tasks"] = 0, ["notebooks"] = 0, ["attachments"] = 0 } }
                };
                static JsonObject Counts() => new() { ["notes"] = 1, ["tasks"] = 0, ["notebooks"] = 0 };
                var report = Message(PhoneContentScope.DataKind, PhoneContentScope.Wrap("personal_sync.report", reportBody, collection));
                await Expect(report, "rejected", "not_granted");
                returned["expires_ms"] = sentRequest["expires_ms"]!.DeepClone();
                await Expect(returned, "accepted");
                var receiveWindow = await fixture.Read(received++);
                TestAssert.That(receiveWindow["body"]?["kind"]?.GetValue<string>() == "personal_sync.attachment_request" &&
                    receiveWindow["body"]?["body"]?["reply"]?.GetValue<bool>() == true, "The elected reader fetched originals in the wrong direction.");
                await InitialAck(receiveWindow["message_id"]!.GetValue<string>());
                var returnedChunk = Message(PhoneContentScope.DataKind, PhoneContentScope.Wrap("personal_sync.attachment_chunk",
                    new JsonObject { ["format"] = 2, ["run_id"] = initialRunId, ["reply"] = true, ["records_hash"] = aggregate,
                        ["sha256"] = sha, ["index"] = 0, ["data"] = Convert.ToBase64String(original) }, collection));
                returnedChunk["expires_ms"] = receiveWindow["expires_ms"]!.DeepClone();
                await Expect(returnedChunk, "accepted");
                await offerArrived.Task.WaitAsync(TimeSpan.FromSeconds(5));
                var receivedOffer = offers.Single();
                TestAssert.That(receivedOffer["body"]?["reply"]?.GetValue<bool>() == true &&
                    receivedOffer["body"]?["attachment_data"]?[sha]?.GetValue<string>() == originalUrl,
                    "The saved-reply offer did not retain the initiated direction and exact original.");
                using var coordinator = new TelefonCoordinator(fixture.Paths, (_, _) => Task.CompletedTask,
                    dataStore: store, foregroundEnabled: true, localOnly: true);
                var readers = (Dictionary<string, TelefonConnection>)typeof(TelefonCoordinator).GetField("online",
                    System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!.GetValue(coordinator)!;
                readers.Add(peer.Id, connection);
                try
                {
                    var host = new PersonalActorNativeSaveHost(Path.Combine(fixture.Paths.Root, "initiator-book"), savedText)
                        { ConnectionCoordinator = coordinator };
                    coordinator.NativeSavedBook = host.Saved;
                    connection.ConnectionReplyBook = host.Saved;
                    connection.PersonalSuccessConfirmed = (source, complete) => coordinator.RecordConfirmedPersonalSuccess(source, peer, complete);
                    var tokenForReply = receivedOffer["commit_token"]!.GetValue<string>();
                    var candidate = JsonNode.Parse(savedText)!.AsObject();
                    candidate["personalSync"]!["applied_batches"] = new JsonArray(tokenForReply);
                    var candidateText = candidate.ToJsonString();
                    var resultSave = await host.SaveBridgeEnvelopeAsync(new JsonObject
                    {
                        ["cmd"] = "speichern", ["id"] = 1, ["text"] = candidateText,
                        ["personalConnectionLauf"] = new JsonObject { ["peer"] = peer.Id, ["messageId"] = receivedOffer["pending_message_id"]!.DeepClone(),
                            ["token"] = tokenForReply, ["before"] = host.Saved()!.Sha256 }
                    });
                    TestAssert.That(resultSave["ok"]?.GetValue<bool>() == true &&
                        new EncryptionService().Unlock(File.ReadAllText(host.DataPath), PersonalActorNativeSaveHost.Password) == candidateText,
                        "The elected receiver did not reopen its exact encrypted reply book.");
                    var returnedResult = await fixture.Read(received++);
                    var returnedResultId = returnedResult["message_id"]!.GetValue<string>();
                    TestAssert.That(returnedResult["body"]?["kind"]?.GetValue<string>() == "personal_sync.attachment_result" &&
                        returnedResult["body"]?["body"]?["reply"]?.GetValue<bool>() == true,
                        "The saved reply did not emit its protected result.");
                    await fixture.Send(report, written++);
                    var early = await fixture.Read(received++);
                    TestAssert.That(early["status"]?.GetValue<string>() == "rejected" && early["error"]?.GetValue<string>() == "temporary_failure" &&
                        store.PersonalSuccess(peer.Id) is null, "The elected reader accepted a report before its actual original-result ACK.");
                    await InitialAck(returnedResultId);
                    await Expect(report, "accepted");
                    await Expect(report, "duplicate");
                    await FencePing();
                    TestAssert.That(store.PersonalSuccess(peer.Id)?["trigger"]?.GetValue<string>() == PersonalSyncContract.AutoConnectionTrigger,
                        "The elected reader did not confirm success after the actual report ACK.");
                }
                finally { readers.Remove(peer.Id); }
                await fixture.Send(new JsonObject { ["type"] = "close", ["reason"] = "normal" }, written++);
                await run;
                return;
            }
            var unshared = request.DeepClone().AsObject();
            unshared["format"] = 14; unshared["run_id"] = Guid.NewGuid().ToString("D");
            await Expect(Message(PhoneContentScope.DataKind, PhoneContentScope.Wrap("personal_sync.request", unshared, collection)), "rejected", "not_granted");
            await Expect(frame, "accepted");
            await Expect(frame, "duplicate");
            TestAssert.That(runs.LoadRun(peer.Id, runId, Now())?.Policy == "connection_only" &&
                store.ReceivedMatches(peer.Id, frame), "Original wire request did not make a typed committed receipt.");
            var repackaged = Message(PhoneContentScope.DataKind, PhoneContentScope.Wrap("personal_sync.request", request, collection));
            await Expect(repackaged, "rejected", "not_granted");
            TestAssert.That(!store.HasIncomingReceipt(peer.Id, repackaged["message_id"]!.GetValue<string>()),
                "Repackaging the request created another receipt.");
            var another = request.DeepClone().AsObject();
            var anotherId = Guid.NewGuid().ToString("D"); another["run_id"] = anotherId;
            await Expect(Message(PhoneContentScope.DataKind, PhoneContentScope.Wrap("personal_sync.request", another, collection)), "rejected", "not_granted");
            TestAssert.That(runs.LoadRun(peer.Id, anotherId, Now()) is null, "The reader admitted a second automatic request.");

            if (originals)
            {
                await VerifyScopedOriginalWindowsAsync(fixture, runId, collection, frame["expires_ms"]!.GetValue<long>(), offers,
                    offerArrived.Task, Expect, message => fixture.Send(message, written++), () => fixture.Read(received++, 1_048_576),
                    value => active = value);
                await fixture.Send(new JsonObject { ["type"] = "close", ["reason"] = "normal" }, written++);
                await run;
                return;
            }

            active = false;
            await Expect(frame, "rejected", "not_granted");
            var batch = new JsonObject { ["format"] = 3, ["run_id"] = runId, ["batch_id"] = Guid.NewGuid().ToString("D"),
                ["sequence"] = 0, ["last"] = true, ["reply"] = false, ["records"] = new JsonArray(),
                ["records_hash"] = PersonalSyncContract.RecordsHash(new JsonArray()) };
            var batchFrame = Message(PhoneContentScope.DataKind, PhoneContentScope.Wrap("personal_sync.batch", batch, collection));
            batchFrame["expires_ms"] = frame["expires_ms"]!.DeepClone();
            var batchId = batchFrame["message_id"]!.GetValue<string>();
            await Expect(batchFrame, "rejected", "not_granted");
            active = true;
            var unrelatedBook = new JsonObject { ["name"] = "Outside the phone collection", ["modified_ms"] = 1 };
            var unrelatedRecords = new JsonArray(new JsonObject { ["kind"] = "notebook", ["id"] = "outside",
                ["state"] = "live", ["clock"] = new JsonArray(new JsonObject { ["actor_id"] = peer.Id, ["counter"] = 1 }),
                ["modified_ms"] = 1, ["value"] = unrelatedBook, ["hash"] = PersonalSyncContract.ProjectionHash(unrelatedBook) });
            var unrelatedBatch = batch.DeepClone().AsObject();
            unrelatedBatch["records"] = unrelatedRecords;
            unrelatedBatch["records_hash"] = PersonalSyncContract.RecordsHash(unrelatedRecords);
            var unrelatedFrame = Message(PhoneContentScope.DataKind, PhoneContentScope.Wrap("personal_sync.batch", unrelatedBatch, collection));
            unrelatedFrame["expires_ms"] = frame["expires_ms"]!.DeepClone();
            await Expect(unrelatedFrame, "rejected", "not_granted");
            TestAssert.That(!store.HasIncomingReceipt(peer.Id, unrelatedFrame["message_id"]!.GetValue<string>()),
                "Unrelated notebook received a positive durable scoped receipt.");
            using (var database = store.OpenDatabase())
            {
                database.Open(); using var command = database.CreateCommand();
                command.CommandText = "CREATE TRIGGER fail_connection_batch_receipt BEFORE INSERT ON dedupe " +
                    $"WHEN NEW.message_id='{batchId}' BEGIN SELECT RAISE(ABORT,'synthetic batch receipt failure'); END";
                command.ExecuteNonQuery();
                await Expect(batchFrame, "rejected", "temporary_failure");
                command.CommandText = $"SELECT COUNT(*) FROM personal_batch WHERE message_id='{batchId}'";
                TestAssert.That((long)command.ExecuteScalar()! == 0 && !store.HasIncomingReceipt(peer.Id, batchId),
                    "The failed receipt left an acknowledged or staged connection batch behind.");
                command.CommandText = "DROP TRIGGER fail_connection_batch_receipt"; command.ExecuteNonQuery();
                await Expect(batchFrame, "accepted");
                await Expect(batchFrame, "duplicate");
                command.CommandText = $"SELECT commit_token FROM personal_batch WHERE message_id='{batchId}'";
                var token = (string)command.ExecuteScalar()!;
                TestAssert.That(store.ReceivedMatches(peer.Id, batchFrame) && runs.ReadyBatches(Now()).Count == 0 &&
                    !runs.CommitBatch(peer.Id, batchId, token, Now(), out _),
                    "The acknowledged connection batch escaped to the ordinary writer.");
                TestAssert.That(offers.Count == 1 && offers[0]["pending_message_id"]?.GetValue<string>() == batchId &&
                    offers[0]["commit_token"]?.GetValue<string>() == token && JsonNode.DeepEquals(offers[0]["content_scope"], collection),
                    "The durable acknowledged batch did not reach exactly one separate GUI dispatch.");
                await VerifyScopedConnectionNativeSaveAsync(fixture, runId, batchId, token, transport == "bluetooth",
                    message => fixture.Send(message, written++), () => fixture.Read(received++));
            }
            await fixture.Send(new JsonObject { ["type"] = "close", ["reason"] = "normal" }, written++);
            await run;
        }
        finally
        {
            connection.Dispose();
            try { await run; } catch (Exception error) when (error is IOException or OperationCanceledException or ObjectDisposedException) { }
        }
    }

    private static async Task VerifyScopedOriginalWindowsAsync(PhoneCameraParentTests.Fixture fixture, string runId, JsonObject collection,
        long requestExpiry, List<JsonObject> offers, Task offerArrived, Func<JsonObject, string, string, Task> expect,
        Func<JsonObject, Task> send, Func<Task<JsonObject>> read, Action<bool> readerActive)
    {
        var store = fixture.Store;
        var peer = fixture.Peer;
        const int chunkSize = PersonalSyncContract.ChunkRaw;
        var original = Enumerable.Repeat((byte)0x41, 8 * chunkSize + 16).ToArray();
        "%PDF-1.7\n"u8.CopyTo(original);
        var hash = Convert.ToHexString(SHA256.HashData(original)).ToLowerInvariant();
        var value = new JsonObject
        {
            ["title"] = "original note", ["text"] = "", ["html"] = "", ["notebook_id"] = "", ["symbol"] = "",
            ["created_ms"] = 1, ["modified_ms"] = 1,
            ["attachments"] = new JsonArray(new JsonObject
            {
                ["attachment_id"] = "original", ["name"] = "original.pdf", ["kind"] = "pdf",
                ["mime"] = "application/pdf", ["size"] = original.Length, ["sha256"] = hash
            })
        };
        var records = new JsonArray(new JsonObject
        {
            ["kind"] = "note", ["id"] = "phone-note", ["state"] = "live", ["modified_ms"] = 1,
            ["clock"] = new JsonArray(new JsonObject { ["actor_id"] = peer.Id, ["counter"] = 1 }),
            ["value"] = value, ["hash"] = PersonalSyncContract.ProjectionHash(value)
        });
        var aggregate = PersonalSyncContract.RecordsHash(records);
        var batchExpiry = requestExpiry - 1000;
        JsonObject Scoped(string kind, JsonObject body)
        {
            var message = Message(PhoneContentScope.DataKind, PhoneContentScope.Wrap(kind, body, collection));
            message["expires_ms"] = batchExpiry;
            return message;
        }
        var batch = Scoped("personal_sync.batch", new JsonObject
        {
            ["format"] = 3, ["run_id"] = runId, ["batch_id"] = Guid.NewGuid().ToString("D"), ["sequence"] = 0,
            ["last"] = true, ["reply"] = false, ["records"] = records, ["records_hash"] = aggregate
        });
        JsonObject Chunk(int index, bool corrupt = false)
        {
            var offset = index * chunkSize;
            var raw = original.AsSpan(offset, Math.Min(chunkSize, original.Length - offset)).ToArray();
            if (corrupt) raw[^1] ^= 1;
            return Scoped("personal_sync.attachment_chunk", new JsonObject
            {
                ["format"] = 2, ["run_id"] = runId, ["reply"] = false, ["records_hash"] = aggregate, ["sha256"] = hash,
                ["index"] = index, ["data"] = Convert.ToBase64String(raw)
            });
        }
        async Task<string> ReadWindow(int start, int end)
        {
            while (true)
            {
                var candidate = await read();
                var id = candidate["message_id"]!.GetValue<string>();
                var wrapper = candidate["body"];
                if (wrapper?["kind"]?.GetValue<string>() == "personal_sync.attachment_request")
                {
                    var content = wrapper["body"]!.AsObject();
                    var want = content["wants"]!.AsArray().Single()!.AsObject();
                    TestAssert.That(JsonNode.DeepEquals(wrapper["scope"], PhoneContentScope.Reference(collection)) &&
                        content["run_id"]!.GetValue<string>() == runId && content["records_hash"]!.GetValue<string>() == aggregate &&
                        want["sha256"]!.GetValue<string>() == hash && !content["reply"]!.GetValue<bool>() &&
                        JsonNode.DeepEquals(want["ranges"], new JsonArray(new JsonArray(start, end))) &&
                        candidate["expires_ms"]!.GetValue<long>() == batchExpiry,
                        "The original window did not bind the precise range, aggregate, expiry and scope.");
                    TestAssert.That(store.OutboxMessage(peer.Id, id) is null &&
                        !store.Due(peer.Id, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(), transport: "wifi")
                            .Any(item => item.Message["message_id"]?.GetValue<string>() == id),
                        "The original window escaped to the ordinary queue.");
                }
                await send(new JsonObject { ["type"] = "ack", ["message_id"] = id, ["status"] = "accepted", ["error"] = "none" });
                if (wrapper?["kind"]?.GetValue<string>() == "personal_sync.attachment_request") return id;
            }
        }
        using var db = store.OpenDatabase(); db.Open(); using var sql = db.CreateCommand();
        long StoredChunks()
        {
            sql.CommandText = "SELECT COUNT(*) FROM personal_attachment_chunk";
            return (long)sql.ExecuteScalar()!;
        }
        async Task Reject(JsonObject packet, string error)
        {
            await expect(packet, "rejected", error);
            TestAssert.That(!store.HasIncomingReceipt(peer.Id, packet["message_id"]!.GetValue<string>()),
                "A rejected original chunk left a positive receipt.");
        }

        var first = Chunk(0);
        await Reject(first, "not_granted");
        await expect(batch, "accepted", "none");
        var firstWindow = await ReadWindow(0, 8);
        await Reject(Chunk(8), "not_granted");
        readerActive(false);
        await Reject(first, "not_granted");
        readerActive(true);
        sql.CommandText = "CREATE TRIGGER fail_scoped_chunk BEFORE INSERT ON dedupe " +
            $"WHEN NEW.message_id='{first["message_id"]!.GetValue<string>()}' BEGIN SELECT RAISE(ABORT,'test rollback'); END";
        sql.ExecuteNonQuery();
        await Reject(first, "temporary_failure");
        TestAssert.That(StoredChunks() == 0, "Failing to store a chunk receipt left bytes behind.");
        sql.CommandText = "DROP TRIGGER fail_scoped_chunk"; sql.ExecuteNonQuery();
        await expect(first, "accepted", "none");
        await expect(first, "duplicate", "none");
        await Reject(Chunk(0), "invalid_schema");
        for (var index = 7; index >= 1; index--) await expect(Chunk(index), "accepted", "none");
        var secondWindow = await ReadWindow(8, 9);
        TestAssert.That(secondWindow != firstWindow && StoredChunks() == 8 && offers.Count == 0,
            "The first original window did not stage exactly eight chunks, or a partial original reached the renderer.");
        await Reject(Chunk(8, corrupt: true), "invalid_schema");
        TestAssert.That(StoredChunks() == 8, "A mismatching original was committed.");
        var last = Chunk(8);
        await expect(last, "accepted", "none");
        await expect(last, "duplicate", "none");
        await offerArrived.WaitAsync(TimeSpan.FromSeconds(5));
        TestAssert.That(StoredChunks() == 9 && store.ReceivedMatches(peer.Id, last) && offers.Count == 1,
            "The verified original was not staged and offered exactly once.");
        sql.CommandText = "SELECT transfer.transport_policy, length(chunk.payload), transfer.complete FROM personal_attachment_transfer AS transfer " +
            "JOIN personal_attachment_chunk AS chunk USING (peer_id,run_id,reply,records_hash,sha256,direction) WHERE chunk.chunk_index=8";
        using (var row = sql.ExecuteReader())
            TestAssert.That(row.Read() && row.GetString(0) == "connection_only" && row.GetInt64(1) > 16 && row.GetBoolean(2),
                "The verified original did not remain in protected encrypted staging.");

        var offer = offers.Single();
        var dataUrl = $"data:application/pdf;base64,{Convert.ToBase64String(original)}";
        TestAssert.That(offer["body"]?["attachment_data"]?[hash]?.GetValue<string>() == dataUrl,
            "The renderer did not receive the exact original bytes.");
        using var coordinator = new TelefonCoordinator(fixture.Paths, (_, _) => Task.CompletedTask,
            dataStore: store, foregroundEnabled: true, localOnly: true);
        var online = (Dictionary<string, TelefonConnection>)typeof(TelefonCoordinator).GetField("online",
            System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!.GetValue(coordinator)!;
        online.Add(peer.Id, fixture.Connection);
        try
        {
            var host = new PersonalActorNativeSaveHost(Path.Combine(fixture.Paths.Root, "connection-original-book"),
                """{"personalSync":{"applied_batches":[]},"notizen":[]}""") { ConnectionCoordinator = coordinator };
            coordinator.NativeSavedBook = host.Saved;
            fixture.Connection.ConnectionReplyBook = host.Saved;
            var prior = host.Saved()!;
            var token = offer["commit_token"]!.GetValue<string>();
            var localAttachment = new JsonObject { ["id"] = "original", ["name"] = "original.pdf", ["art"] = "pdf", ["daten"] = dataUrl };
            var candidate = new JsonObject
            {
                ["personalSync"] = new JsonObject { ["applied_batches"] = new JsonArray(token) },
                ["notizen"] = new JsonArray(new JsonObject { ["id"] = "phone-note", ["anhaenge"] = new JsonArray(localAttachment) })
            };
            var id = 0;
            Task<JsonObject> Save() => host.SaveBridgeEnvelopeAsync(new JsonObject
            {
                ["cmd"] = "speichern", ["id"] = ++id, ["text"] = candidate.ToJsonString(),
                ["personalConnectionLauf"] = new JsonObject { ["peer"] = peer.Id, ["messageId"] = offer["pending_message_id"]!.DeepClone(),
                    ["token"] = token, ["before"] = prior.Sha256 }
            });
            localAttachment["name"] = "other.pdf";
            TestAssert.That((await Save())["ok"]?.GetValue<bool>() == false && host.Saved() == prior,
                "Renamed original passed the native writer.");
            localAttachment["name"] = "original.pdf";
            original[^1] ^= 1;
            localAttachment["daten"] = $"data:application/pdf;base64,{Convert.ToBase64String(original)}";
            TestAssert.That((await Save())["ok"]?.GetValue<bool>() == false && host.Saved() == prior,
                "Substituted original bytes passed the native writer.");
            localAttachment["daten"] = dataUrl;
            readerActive(false);
            TestAssert.That((await Save())["ok"]?.GetValue<bool>() == false && host.Saved() == prior,
                "A retired reader's original passed the native writer.");
            readerActive(true);
            sql.CommandText = "SELECT COUNT(*) FROM outbox WHERE transport_policy='connection_only'";
            TestAssert.That((long)sql.ExecuteScalar()! == 0, "A failed original save queued a result.");
            var saved = await Save();
            var reopened = new EncryptionService().Unlock(File.ReadAllText(host.DataPath), PersonalActorNativeSaveHost.Password);
            TestAssert.That(saved["ok"]?.GetValue<bool>() == true && reopened == candidate.ToJsonString() &&
                host.Saved()?.Sha256 == saved["standSha256"]?.GetValue<string>(),
                "The native SaveACK did not prove the actual encrypted book with the exact original.");
            var replyRecords = records.DeepClone().AsArray();
            var reply = new JsonObject
            {
                ["format"] = 3, ["run_id"] = runId, ["batch_id"] = Guid.NewGuid().ToString("D"), ["sequence"] = 0,
                ["reply"] = true, ["last"] = true, ["records"] = replyRecords, ["records_hash"] = PersonalSyncContract.RecordsHash(replyRecords)
            };
            Task QueueReply(string text) => coordinator.QueueScopedConnectionReplyAsync(peer.Id,
                offer["pending_message_id"]!.GetValue<string>(), token, [reply], 0, 0, CancellationToken.None, text);
            await TestAssert.ThrowsAsync<InvalidOperationException>(() => QueueReply(reopened + " "), "Unconfirmed book text staged reply originals.");
            await QueueReply(reopened);
            fixture.Connection.PersonalSuccessConfirmed = (source, report) => coordinator.RecordConfirmedPersonalSuccess(source, peer, report);
            var consumedFrames = new HashSet<string>(StringComparer.Ordinal);
            async Task<JsonObject> ReadNext()
            {
                var next = await read();
                while (next["message_id"] is JsonValue value && consumedFrames.Contains(value.GetValue<string>())) next = await read();
                return next;
            }
            var result = await ReadNext();
            var resultId = result["message_id"]!.GetValue<string>();
            var wrapper = result["body"]!.AsObject();
            var body = wrapper["body"]!.AsObject();
            sql.CommandText = $"SELECT COUNT(*) FROM outbox WHERE transport_policy='connection_only' AND message_id='{resultId}'";
            TestAssert.That(wrapper["kind"]?.GetValue<string>() == "personal_sync.attachment_result" &&
                JsonNode.DeepEquals(wrapper["scope"], PhoneContentScope.Reference(collection)) &&
                body["run_id"]?.GetValue<string>() == runId && body["reply"]?.GetValue<bool>() == false &&
                body["records_hash"]?.GetValue<string>() == aggregate && body["sha256"]?.GetValue<string>() == hash &&
                body["state"]?.GetValue<string>() == "complete" && body["error"]?.GetValue<string>() == "none" &&
                result["expires_ms"]?.GetValue<long>() == batchExpiry && (long)sql.ExecuteScalar()! == 1,
                "The written result is not bound to the exact received original and confirmed book.");

            Task Ack(string messageId) => send(new JsonObject { ["type"] = "ack", ["message_id"] = messageId,
                ["status"] = "accepted", ["error"] = "none" });
            async Task DrainThroughPing()
            {
                var ping = Guid.NewGuid().ToString("D");
                await send(new JsonObject { ["type"] = "ping", ["ping_id"] = ping, ["sent_ms"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() });
                var response = await ReadNext();
                TestAssert.That(response["ping_id"]?.GetValue<string>() == ping, "The protected result blocked the regular connection.");
            }
            fixture.Connection.ConnectionReplyBook = () => prior;
            consumedFrames.Add(resultId);
            await Ack(resultId);
            await DrainThroughPing();
            TestAssert.That((long)sql.ExecuteScalar()! == 1, "A result ACK consumed a different native book's result.");
            fixture.Connection.ConnectionReplyBook = host.Saved;
            await Ack(resultId);
            var writtenReply = await ReadNext();
            TestAssert.That((long)sql.ExecuteScalar()! == 0 && store.PersonalSuccess(peer.Id) is null,
                "An exact result ACK failed to retire its frame or falsely completed the whole run.");
            TestAssert.That(writtenReply["body"]?["kind"]?.GetValue<string>() == "personal_sync.batch" &&
                JsonNode.DeepEquals(writtenReply["body"]?["body"], reply), "The exact reply did not follow the confirmed incoming result.");
            var replyId = writtenReply["message_id"]!.GetValue<string>();
            consumedFrames.Add(replyId);
            var originalReply = Convert.FromBase64String(dataUrl[(dataUrl.IndexOf(',') + 1)..]);
            var replyAggregate = reply["records_hash"]!.GetValue<string>();
            JsonObject Want(int start, int end) => Scoped("personal_sync.attachment_request", new JsonObject
            {
                ["format"] = 2, ["reply"] = true, ["run_id"] = runId, ["records_hash"] = replyAggregate,
                ["wants"] = new JsonArray(new JsonObject { ["sha256"] = hash, ["ranges"] = new JsonArray(new JsonArray(start, end)) })
            });
            JsonObject RemoteResult() => Scoped("personal_sync.attachment_result", new JsonObject
            {
                ["format"] = 2, ["reply"] = true, ["run_id"] = runId, ["records_hash"] = replyAggregate,
                ["sha256"] = hash, ["state"] = "complete", ["error"] = "none"
            });
            async Task Control(JsonObject message, string status, string error)
            {
                await send(message);
                var receipt = await ReadNext();
                TestAssert.That(receipt["type"]?.GetValue<string>() == "ack" && JsonNode.DeepEquals(receipt["message_id"], message["message_id"]) &&
                    receipt["status"]?.GetValue<string>() == status && receipt["error"]?.GetValue<string>() == error,
                    $"The scoped reply original control had an unexpected receipt: {receipt}");
            }
            await Control(Want(0, 8), "rejected", "temporary_failure");
            await Ack(replyId);
            await Control(RemoteResult(), "rejected", "not_granted");
            await Control(Want(0, 9), "rejected", "not_granted");
            async Task ReplyWindow(int start, int end)
            {
                await Control(Want(start, end), "accepted", "none");
                for (var index = start; index < end; index++)
                {
                    var frame = await ReadNext();
                    var wrapped = frame["body"]!.AsObject();
                    var chunk = wrapped["body"]!.AsObject();
                    var offset = index * chunkSize;
                    TestAssert.That(wrapped["kind"]?.GetValue<string>() == "personal_sync.attachment_chunk" &&
                        chunk["records_hash"]?.GetValue<string>() == replyAggregate && chunk["sha256"]?.GetValue<string>() == hash &&
                        chunk["reply"]?.GetValue<bool>() == true && TelefonProtocolContract.Integer(chunk["index"]) == index &&
                        Convert.FromBase64String(chunk["data"]!.GetValue<string>()).AsSpan().SequenceEqual(
                            originalReply.AsSpan(offset, Math.Min(chunkSize, originalReply.Length - offset))),
                        "The protected reply did not contain the exact saved original chunk.");
                    var id = frame["message_id"]!.GetValue<string>();
                    consumedFrames.Add(id);
                    await Ack(id);
                }
            }
            await ReplyWindow(0, 8);
            await ReplyWindow(8, 9);
            await DrainThroughPing();
            TestAssert.That(store.PersonalSuccess(peer.Id) is null, "Chunk ACKs completed the run without the recipient's exact result.");
            await Control(RemoteResult(), "accepted", "none");
            var reportFrame = await ReadNext();
            var reportId = reportFrame["message_id"]!.GetValue<string>();
            TestAssert.That(reportFrame["body"]?["kind"]?.GetValue<string>() == "personal_sync.report" &&
                TelefonProtocolContract.Integer(reportFrame["body"]?["body"]?["attachments"]?["sent"]) == 1 &&
                store.PersonalSuccess(peer.Id) is null, "The report skipped the original result or falsely confirmed before its own ACK.");
            consumedFrames.Add(reportId);
            await Ack(reportId);
            await DrainThroughPing();
            TestAssert.That(store.PersonalSuccess(peer.Id)?["trigger"]?.GetValue<string>() == PersonalSyncContract.AutoConnectionTrigger,
                "The final actual report ACK did not complete the protected original run.");
        }
        finally { online.Remove(peer.Id); }
    }

    private static async Task VerifyScopedConnectionNativeSaveAsync(PhoneCameraParentTests.Fixture fixture, string runId, string messageId,
        string token, bool failAfterPrimary, Func<JsonObject, Task> send, Func<Task<JsonObject>> read)
    {
        using var coordinator = new TelefonCoordinator(fixture.Paths, (_, _) => Task.CompletedTask,
            dataStore: fixture.Store, foregroundEnabled: true, localOnly: true);
        var online = (Dictionary<string, TelefonConnection>)typeof(TelefonCoordinator).GetField("online",
            System.Reflection.BindingFlags.Instance | System.Reflection.BindingFlags.NonPublic)!.GetValue(coordinator)!;
        online.Add(fixture.Peer.Id, fixture.Connection);
        try
        {
            var host = new PersonalActorNativeSaveHost(Path.Combine(fixture.Paths.Root, "connection-book"),
                """{"personalSync":{"applied_batches":[]}}""") { ConnectionCoordinator = coordinator };
            coordinator.NativeSavedBook = host.Saved;
            var original = host.Saved()!;
            var originalBytes = File.ReadAllBytes(host.DataPath);
            var proposed = new JsonObject { ["personalSync"] = new JsonObject { ["applied_batches"] = new JsonArray(token) } }.ToJsonString();
            var baseline = original.Sha256;
            var id = 0;
            Task<JsonObject> TrySave(string witness) => host.SaveBridgeEnvelopeAsync(new JsonObject {
                ["cmd"] = "speichern", ["id"] = ++id, ["text"] = proposed,
                ["personalConnectionLauf"] = new JsonObject { ["peer"] = fixture.Peer.Id, ["messageId"] = messageId,
                    ["token"] = witness, ["before"] = baseline } });
            static bool Saved(JsonObject response) => response["ok"]?.GetValue<bool>() == true;

            var batches = Enumerable.Range(0, 2).Select(index => new JsonObject { ["format"] = 3, ["run_id"] = runId,
                ["batch_id"] = Guid.NewGuid().ToString("D"), ["sequence"] = index, ["last"] = index == 1, ["reply"] = true,
                ["records"] = new JsonArray(), ["records_hash"] = PersonalSyncContract.RecordsHash(new JsonArray()) }).ToArray();
            Task QueueReply() => coordinator.QueueScopedConnectionReplyAsync(fixture.Peer.Id, messageId, token, batches, 0, 0, CancellationToken.None);
            await TestAssert.ThrowsAsync<InvalidOperationException>(QueueReply, "A batch receipt stood in for a native SaveACK.");

            TestAssert.That(!Saved(await TrySave(Convert.ToBase64String(new byte[32]))), "Forged batch token reached the native writer.");
            baseline = new string('a', 64);
            TestAssert.That(!Saved(await TrySave(token)), "Stale book bytes reached the native writer.");
            baseline = original.Sha256;
            using (var database = fixture.Store.OpenDatabase())
            {
                database.Open(); using var receipt = database.CreateCommand();
                receipt.CommandText = "UPDATE dedupe SET result=$result WHERE peer_id=$peer AND message_id=$id";
                receipt.Parameters.AddWithValue("$peer", fixture.Peer.Id); receipt.Parameters.AddWithValue("$id", messageId);
                var result = receipt.Parameters.AddWithValue("$result", "rejected");
                TestAssert.That(receipt.ExecuteNonQuery() == 1 && !Saved(await TrySave(token)),
                    "A durable batch without a positive exact receipt reached the native writer.");
                result.Value = "accepted";
                receipt.ExecuteNonQuery();
            }
            using (var replacement = new PhoneCameraParentTests.Fixture(previous: fixture))
            {
                online[fixture.Peer.Id] = replacement.Connection;
                TestAssert.That(!Saved(await TrySave(token)), "Replacement reader reused a protected batch.");
                online[fixture.Peer.Id] = fixture.Connection;
            }
            TestAssert.That(host.Saved() == original && originalBytes.AsSpan().SequenceEqual(File.ReadAllBytes(host.DataPath)),
                "Rejected protected write changed the native saved book.");

            host.FailAfterPrimary = failAfterPrimary;
            var response = await TrySave(token);
            TestAssert.That(Saved(response) != failAfterPrimary &&
                new EncryptionService().Unlock(File.ReadAllText(host.DataPath), PersonalActorNativeSaveHost.Password) == proposed,
                "Protected writer lost the actual encrypted bytes or falsely confirmed an uncertain write.");
            var saved = host.Saved();
            TestAssert.That(failAfterPrimary ? saved is null && !host.Available :
                saved is not null && saved.BookSource == original.BookSource && saved.Sequence == original.Sequence + 1 &&
                saved.Sha256 == response["standSha256"]?.GetValue<string>(), "SaveACK did not match the actual native book owner and bytes.");
            var persisted = File.ReadAllBytes(host.DataPath);
            TestAssert.That(!Saved(await TrySave(token)) && host.Saved() == saved && persisted.AsSpan().SequenceEqual(File.ReadAllBytes(host.DataPath)),
                "A stale/uncertain protected batch was written twice.");
            if (failAfterPrimary)
            {
                await TestAssert.ThrowsAsync<InvalidOperationException>(QueueReply, "An uncertain encrypted save queued a connection reply.");
                return;
            }

            using (var replacement = new PhoneCameraParentTests.Fixture(previous: fixture))
            {
                online[fixture.Peer.Id] = replacement.Connection;
                await TestAssert.ThrowsAsync<InvalidOperationException>(QueueReply, "A replacement reader used the original saved batch.");
                online[fixture.Peer.Id] = fixture.Connection;
            }
            using var db = fixture.Store.OpenDatabase(); db.Open();
            using var command = db.CreateCommand();
            command.CommandText = """
                CREATE TRIGGER fail_second_connection_reply BEFORE INSERT ON outbox
                WHEN NEW.transport_policy='connection_only' AND (SELECT COUNT(*) FROM outbox WHERE transport_policy='connection_only')=1
                BEGIN SELECT RAISE(ABORT,'synthetic second reply write failure'); END
                """;
            command.ExecuteNonQuery();
            await TestAssert.ThrowsAsync<Microsoft.Data.Sqlite.SqliteException>(QueueReply, "Reply staging did not reach the forced second insert failure.");
            command.CommandText = "SELECT COUNT(*) FROM outbox WHERE transport_policy='connection_only'";
            TestAssert.That((long)command.ExecuteScalar()! == 0 && host.Saved() == saved, "Partial reply staging changed the saved book or leaked an outbox row.");
            command.CommandText = "DROP TRIGGER fail_second_connection_reply"; command.ExecuteNonQuery();
            await QueueReply();
            var queuedIds = new List<string>();
            command.CommandText = "SELECT message_id,payload FROM outbox WHERE transport_policy='connection_only' ORDER BY rowid";
            using (var frames = command.ExecuteReader())
                while (frames.Read())
                {
                    var replyId = frames.GetString(0);
                    var queued = JsonNode.Parse(fixture.Store.Open("outbox", replyId, (byte[])frames[1]))!.AsObject();
                    var wrapper = queued["body"]!.AsObject();
                    var isBatch = queuedIds.Count < batches.Length;
                    TestAssert.That(queued["message_id"]?.GetValue<string>() == replyId && queued["kind"]?.GetValue<string>() == PhoneContentScope.DataKind &&
                        (isBatch ? JsonNode.DeepEquals(wrapper["body"], batches[queuedIds.Count]) :
                            wrapper["kind"]?.GetValue<string>() == "personal_sync.report" && wrapper["body"]?["run_id"]?.GetValue<string>() == runId),
                        "The reply outbox did not retain the exact scoped batch/report identity.");
                    queuedIds.Add(replyId);
                }
            TestAssert.That(queuedIds.Count == batches.Length + 1 &&
                fixture.Store.Due(fixture.Peer.Id, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()).All(item => !queuedIds.Contains(item.Id)) &&
                queuedIds.All(queuedId => fixture.Store.OutboxMessage(fixture.Peer.Id, queuedId) is null && !fixture.Store.CompleteOutbox(fixture.Peer.Id, queuedId) &&
                    !fixture.Store.CompletePersonalOutbox(fixture.Peer.Id, queuedId, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds())),
                "The ordinary WLAN queue or ACK path touched the protected reply.");
            await TestAssert.ThrowsAsync<InvalidOperationException>(QueueReply, "A consumed SaveACK requeued the reply.");
            TestAssert.That(host.Saved() == saved && persisted.AsSpan().SequenceEqual(File.ReadAllBytes(host.DataPath)), "Reply staging rewrote the encrypted book.");

            fixture.Connection.ConnectionReplyBook = host.Saved;
            fixture.Connection.PersonalSuccessConfirmed = (source, report) => coordinator.RecordConfirmedPersonalSuccess(source, fixture.Peer, report);
            Task Ack(string replyId) => send(new JsonObject { ["type"] = "ack", ["message_id"] = replyId,
                ["status"] = "accepted", ["error"] = "none" });
            var first = await read();
            TestAssert.That(first["message_id"]?.GetValue<string>() == queuedIds[0] &&
                JsonNode.DeepEquals(first["body"]?["body"], batches[0]), "The original reader did not write the first exact reply.");
            await Ack(queuedIds[1]); // Authenticated but not written by this reader.
            await Ack(queuedIds[2]);
            await Ack(queuedIds[0]);

            var second = await read();
            while (second["message_id"]?.GetValue<string>() == queuedIds[0]) second = await read();
            TestAssert.That(second["message_id"]?.GetValue<string>() == queuedIds[1] &&
                JsonNode.DeepEquals(second["body"]?["body"], batches[1]), "An unsent or unrelated acknowledgement consumed the second reply.");
            TestAssert.That(fixture.Store.PersonalSuccess(fixture.Peer.Id) is null, "An unsent report recorded success.");
            await Ack(queuedIds[1]);
            var reportFrame = await read();
            while (reportFrame["message_id"]?.GetValue<string>() == queuedIds[1]) reportFrame = await read();
            TestAssert.That(reportFrame["message_id"]?.GetValue<string>() == queuedIds[2] &&
                reportFrame["body"]?["kind"]?.GetValue<string>() == "personal_sync.report" &&
                reportFrame["body"]?["body"]?["trigger"]?.GetValue<string>() == PersonalSyncContract.AutoConnectionTrigger &&
                fixture.Store.PersonalSuccess(fixture.Peer.Id) is null, "Writing a report without its actual ACK recorded success.");
            await Ack(queuedIds[2]);
            var ping = Guid.NewGuid().ToString("D");
            await send(new JsonObject { ["type"] = "ping", ["ping_id"] = ping,
                ["sent_ms"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() });
            var pong = await read();
            while (pong["message_id"]?.GetValue<string>() == queuedIds[2]) pong = await read();
            TestAssert.That(pong["ping_id"]?.GetValue<string>() == ping, "The protected reply blocked the ordinary original reader.");
            command.CommandText = "SELECT COUNT(*) FROM outbox WHERE transport_policy='connection_only'";
            TestAssert.That((long)command.ExecuteScalar()! == 0 &&
                fixture.Store.PersonalSuccess(fixture.Peer.Id)?["trigger"]?.GetValue<string>() == PersonalSyncContract.AutoConnectionTrigger,
                "The original positive report acknowledgement did not finish the protected reply sequence.");
        }
        finally { online.Remove(fixture.Peer.Id); }
    }
}
