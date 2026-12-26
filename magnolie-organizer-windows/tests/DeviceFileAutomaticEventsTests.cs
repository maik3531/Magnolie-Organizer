using System.Diagnostics;
using System.Reflection;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows.Tests;

// These tests use the real private encrypted reader, admitted native roots and
// the production service loop. They deliberately do not invoke a scheduling
// hint or a second RunNativeMediaAutomaticOnceAsync to start the successor.
internal static partial class SharedSyncTransportTests
{
    internal static Task NativeOriginalPcImageEventLoopAsync() => OriginalAutomaticEventScenarioAsync("idle");
    internal static Task NativeOriginalPcImageActiveEventLoopAsync() => OriginalAutomaticEventScenarioAsync("active");
    internal static Task NativeOriginalPcImageStoppedEventLoopAsync() => OriginalAutomaticEventScenarioAsync("stop");
    internal static Task NativeOriginalPcImageDisabledEventLoopAsync() => OriginalAutomaticEventScenarioAsync("off");
    internal static Task NativeOriginalPcMixedActiveEventLoopAsync() => OriginalAutomaticEventScenarioAsync("mixed_active");
    internal static Task NativeOriginalPcImageSavedBookEventLoopAsync() => OriginalAutomaticEventScenarioAsync("book_saved");
    internal static Task NativeOriginalPcImageChangedBookEventLoopAsync() => OriginalAutomaticEventScenarioAsync("book_changed");
    internal static Task NativeOriginalPcMixedVideoHoldEventLoopAsync() => OriginalAutomaticEventScenarioAsync("mixed_hold");

    private static Task OriginalAutomaticEventScenarioAsync(string scenario)
    {
        if (!OperatingSystem.IsWindows() || !DesktopPhoneBuild.PrivateMediaSettings)
            throw new PlatformNotSupportedException("The automatic event integration requires native Windows and the private media composition.");
        return NativeMediaSupportAsync(firstReceive: scenario is "mixed_active" or "mixed_hold" ? "pc_mixed_automatic" : "pc_image_automatic",
            transfer: true, composed: true, eventScenario: scenario);
    }

    private static Task StartAutomaticEventLoop(TelefonCoordinator coordinator, CancellationToken token)
    {
        var method = typeof(TelefonCoordinator).GetMethod("NativeMediaAutomaticLoopAsync", BindingFlags.Instance | BindingFlags.NonPublic)
            ?? throw new InvalidOperationException("The actual native automatic service loop is missing.");
        return Task.Run(() => (Task)method.Invoke(coordinator, [token])!, token);
    }

    private static async Task WaitForAutomaticIdleAsync(TelefonCoordinator coordinator, string peer, CancellationToken token)
    {
        using var limit = CancellationTokenSource.CreateLinkedTokenSource(token);
        limit.CancelAfter(TimeSpan.FromSeconds(10));
        while (coordinator.NativeMediaUiStatus(peer)["automatic_busy"]?.GetValue<bool>() == true)
            await Task.Delay(20, limit.Token);
    }

    private static async Task AutomaticWireBarrierAsync(Func<Task<JsonObject>> read, Func<JsonObject, Task> send,
        NativeFileControlSession controls, NativeFileControlPeer desktop, CancellationToken token, bool allowRevocation = false)
    {
        var ping = new JsonObject { ["type"] = "ping", ["ping_id"] = Guid.NewGuid().ToString("D"),
            ["sent_ms"] = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() };
        await send(ping);
        ping["type"] = "pong";
        while (true)
        {
            var frame = await read().WaitAsync(token);
            if (frame["type"]?.GetValue<string>() == "ping")
            {
                frame["type"] = "pong";
                await send(frame);
                continue;
            }
            if (allowRevocation && frame["kind"]?.GetValue<string>() == DeviceFileControl.Kind)
            {
                var packet = DeviceFileControlEnvelope.Validate(frame, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds());
                TestAssert.That(!packet.Grants.SendFiles, "A retired event re-enabled native SEND.");
                controls.ObserveRemote(packet, desktop);
                if (controls.NeedsPacket)
                {
                    var reply = controls.Packet(); controls.MarkSent(reply);
                    await send(DeviceFileControlEnvelope.Create(reply, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()));
                }
                continue;
            }
            TestAssert.That(JsonNode.DeepEquals(frame, ping),
                $"An unchanged or retired automatic choice emitted work: {frame["type"]} / {frame["kind"]}.");
            return;
        }
    }

    private static async Task<JsonObject> NextEventOfferAsync(Func<Task<JsonObject>> read, Func<JsonObject, Task> send,
        NativeFileControlSession controls, NativeFileControlPeer desktop, CancellationToken token, Stopwatch sinceEvent,
        AutomaticEventTrace trace, JsonObject? mixedSettings = null)
    {
        // Idle: measured from the real write. Active: measured after verifying
        // the original END(s); collection cleanup may still be in progress.
        using var beforeInterval = CancellationTokenSource.CreateLinkedTokenSource(token);
        beforeInterval.CancelAfter(TimeSpan.FromSeconds(20));
        trace.Mark("wait");
        using var report = new AutomaticEventTrace.WaitReport(trace, sinceEvent, token, beforeInterval.Token);
        while (true)
        {
            var frame = await read().WaitAsync(beforeInterval.Token);
            if (frame["type"]?.GetValue<string>() == "ping")
            {
                frame["type"] = "pong";
                await send(frame);
                continue;
            }
            if (frame["kind"]?.GetValue<string>() == DeviceFileControl.Kind)
            {
                trace.Mark("control");
                controls.ObserveRemote(DeviceFileControlEnvelope.Validate(frame, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()), desktop);
                if (controls.NeedsPacket)
                {
                    var reply = controls.Packet(); controls.MarkSent(reply);
                    await send(DeviceFileControlEnvelope.Create(reply, DateTimeOffset.UtcNow.ToUnixTimeMilliseconds()));
                }
                continue;
            }
            if (mixedSettings is not null && frame["kind"]?.GetValue<string>() == DeviceFileMixedPreflight.RequestKind)
            {
                trace.Mark("preflight-request");
                var now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
                var result = DeviceFileMixedPreflightTests.Ready(frame, now);
                DeviceFileMixedPreflight.RequireResult(result, frame, mixedSettings, controls.Binding(new string('0', 64))!, now);
                await send(result);
                continue;
            }
            TestAssert.That(frame["kind"]?.GetValue<string>() == MediaOfferEnvelope.Kind &&
                sinceEvent.Elapsed < TimeSpan.FromSeconds(20), "The production loop did not offer new content before the periodic interval.");
            trace.Mark("offer");
            Console.WriteLine($"Native collection event to successor offer: {sinceEvent.Elapsed.TotalMilliseconds:F0} ms (periodic interval: 30000 ms).");
            return frame;
        }
    }

    private static Func<Task<JsonObject>> WithFirstFrame(JsonObject first, Func<Task<JsonObject>> read)
    {
        JsonObject? buffered = first;
        return () =>
        {
            var value = buffered;
            buffered = null;
            return value is null ? read() : Task.FromResult(value);
        };
    }

    private static string AutomaticEventSourceId(PhoneCameraParentTests.Fixture fixture, JsonObject frame) =>
        MediaOfferEnvelope.Validate(frame, fixture.Store.ReadFileIdentity().DeviceId, fixture.Peer.Id,
            DateTimeOffset.UtcNow.ToUnixTimeMilliseconds(), allowPcBatch: true).Manifest.SourceId;

    private static async Task VerifyImageAutomaticEventsAsync(PhoneCameraParentTests.Fixture fixture, TelefonCoordinator coordinator,
        Func<Task<JsonObject>> read, Func<JsonObject, Task> send, Func<string, JsonObject, Task> control,
        string root, Dictionary<string, byte[]> originals, CancellationTokenSource deadline,
        NativeFileControlSession controls, NativeFileControlPeer desktop, string scenario, PersonalActorNativeSaveHost nativeBook)
    {
        var peer = fixture.Peer.Id;
        var pcReceive = fixture.Store.ReadNativeMediaReceiveConsent(peer);
        using var lifetime = CancellationTokenSource.CreateLinkedTokenSource(deadline.Token);
        var trace = new AutomaticEventTrace(coordinator, fixture.Connection);
        var loop = StartAutomaticEventLoop(coordinator, lifetime.Token);
        var added = new Dictionary<string, byte[]> { ["after-first.png"] = DeviceFileSourceSendTests.PaddedPng(length: 384) };
        var addedPath = Path.Combine(root, added.Keys.Single());
        var insertedDuringWork = false;
        string? firstSourceId = null;
        async Task<JsonObject> FirstRead()
        {
            var frame = await read();
            if (frame["kind"]?.GetValue<string>() == MediaOfferEnvelope.Kind)
                firstSourceId = AutomaticEventSourceId(fixture, frame);
            if (scenario == "active" && !insertedDuringWork && frame["kind"]?.GetValue<string>() == MediaOfferEnvelope.Kind)
            {
                TestAssert.That(coordinator.NativeMediaUiStatus(peer)["automatic_busy"]?.GetValue<bool>() == true,
                    "The late file was not added while an actual native transfer owned the lane.");
                insertedDuringWork = true;
                trace.Mark("active-write");
                // Multiple actual completed writes are coalesced by the real
                // native watcher; no scheduler test hook is called.
                for (var index = 0; index < 3; index++) File.WriteAllBytes(addedPath, added.Values.Single());
                await Task.Delay(1200, lifetime.Token);
            }
            return frame;
        }
        try
        {
            await DeviceFileOriginalImagesTests.VerifyTransferAsync(fixture, FirstRead, send, false,
                originals, root, loop, deadline, controls, anotherMedium: true);
            trace.Mark("image-end-verified");
            if (scenario != "active") await WaitForAutomaticIdleAsync(coordinator, peer, lifetime.Token);
            // Cache "ready" and transfer END are deliberately separate journals.
            // Bind the receipt to the exact offer observed on the real reader;
            // a legitimately already-preparing successor is not that original.
            var firstHistory = fixture.Store.NativeMediaSourceHistory(peer).Where(row => row.JobId == firstSourceId).ToArray();
            TestAssert.That(firstHistory.Length == 1 && firstSourceId is not null &&
                DeviceFileSourceSendTests.Exchange(fixture.Store, peer, firstSourceId)["phase"]?.GetValue<string>() == "source_ended" &&
                (scenario != "active" || insertedDuringWork),
                "The first automatic transfer did not retain exactly its original Saved/readback/END history.");
            var originalBook = nativeBook.Saved()!;
            if (scenario == "book_saved")
            {
                var document = JsonNode.Parse(nativeBook.CurrentNativeText!)!.AsObject();
                document["notizen"] = new JsonArray(new JsonObject { ["id"] = Guid.NewGuid().ToString("D"),
                    ["titel"] = "Ordinary native save", ["text"] = "Synthetic note before the next media event." });
                var saved = await nativeBook.SaveBridgeEnvelopeAsync(new JsonObject { ["cmd"] = "speichern", ["id"] = 937,
                    ["text"] = document.ToJsonString() });
                TestAssert.That(saved["ok"]?.GetValue<bool>() == true && nativeBook.Saved() is { } currentBook &&
                    currentBook.BookSource == originalBook.BookSource && currentBook.Sequence > originalBook.Sequence &&
                    currentBook.Sha256 != originalBook.Sha256 &&
                    new EncryptionService().Unlock(File.ReadAllText(nativeBook.DataPath), PersonalActorNativeSaveHost.Password) == document.ToJsonString(),
                    "The ordinary save did not create a fresh exact saved snapshot of the same native book.");
            }
            var replacementBook = scenario == "book_changed"
                ? new PersonalActorNativeSaveHost(Path.Combine(fixture.Paths.Root, "another-event-book"), nativeBook.CurrentNativeText!) : null;
            var originalBookBytes = File.ReadAllBytes(nativeBook.DataPath);
            var replacementBookBytes = replacementBook is null ? null : File.ReadAllBytes(replacementBook.DataPath);
            var sinceEvent = Stopwatch.StartNew();
            var disabledVersion = scenario == "off" ? coordinator.NativeMediaUiStatus(peer)["shared_settings"]!["versions"]!["enabled"]!.GetValue<string>() : null;
            if (scenario != "active")
            {
                // This clean quiet period also catches self-generated Backup
                // events. It is far shorter than the original 30-second loop.
                await Task.Delay(1500, lifetime.Token);
                await AutomaticWireBarrierAsync(read, send, controls, desktop, lifetime.Token);
                trace.Mark("idle-write");
                sinceEvent.Restart();
                File.WriteAllBytes(addedPath, added.Values.Single());
            }
            if (replacementBook is not null)
            {
                TestAssert.That(replacementBook.Saved()!.BookSource != originalBook.BookSource,
                    "The book-switch counterexample accidentally used the original native book identity.");
                coordinator.NativeProducerBook = replacementBook.Snapshot;
                coordinator.NativeSavedBook = replacementBook.Saved;
                await Task.Delay(1800, lifetime.Token);
                await AutomaticWireBarrierAsync(read, send, controls, desktop, lifetime.Token, allowRevocation: true);
                await coordinator.RunNativeMediaAutomaticOnceAsync(peer, lifetime.Token);
                TestAssert.That(firstHistory.SequenceEqual(fixture.Store.NativeMediaSourceHistory(peer)) &&
                    coordinator.NativeMediaUiStatus(peer)["automatic"]?.GetValue<bool>() != true &&
                    File.ReadAllBytes(nativeBook.DataPath).SequenceEqual(originalBookBytes) &&
                    File.ReadAllBytes(replacementBook.DataPath).SequenceEqual(replacementBookBytes!) &&
                    File.ReadAllBytes(addedPath).SequenceEqual(added.Values.Single()),
                    "A queued original-book event survived a native book switch or modified either saved book.");
                coordinator.NativeProducerBook = nativeBook.Snapshot;
                coordinator.NativeSavedBook = nativeBook.Saved;
                await coordinator.RunNativeMediaAutomaticOnceAsync(peer, lifetime.Token);
                await AutomaticWireBarrierAsync(read, send, controls, desktop, lifetime.Token);
                TestAssert.That(firstHistory.SequenceEqual(fixture.Store.NativeMediaSourceHistory(peer)) &&
                    coordinator.NativeMediaUiStatus(peer)["automatic"]?.GetValue<bool>() != true,
                    "Returning to the original book revived its retired event without a new explicit choice.");
                return;
            }
            if (scenario is "stop" or "off")
            {
                if (scenario == "stop")
                    TestAssert.That(coordinator.StopNativeMediaAutomatic(peer), "STOP did not own the armed automatic source.");
                else
                {
                    await coordinator.ChangeNativeMediaUiSharedSettingAsync(peer, "enabled", JsonValue.Create(false)!, disabledVersion!);
                    var proposal = await read().WaitAsync(lifetime.Token);
                    TestAssert.That(proposal["kind"]?.GetValue<string>() == MediaSyncSettings.Kind, "OFF did not publish its native setting.");
                    await send(new JsonObject { ["type"] = "ack", ["message_id"] = proposal["message_id"]!.DeepClone(),
                        ["status"] = "accepted", ["error"] = "none" });
                    await control(MediaSyncSettings.Kind, proposal["body"]!.AsObject());
                }
                await Task.Delay(1800, lifetime.Token);
                await AutomaticWireBarrierAsync(read, send, controls, desktop, lifetime.Token, allowRevocation: true);
                await coordinator.RunNativeMediaAutomaticOnceAsync(peer, lifetime.Token);
                TestAssert.That(firstHistory.SequenceEqual(fixture.Store.NativeMediaSourceHistory(peer)) &&
                    coordinator.NativeMediaUiStatus(peer)["automatic"]?.GetValue<bool>() != true &&
                    File.ReadAllBytes(addedPath).SequenceEqual(added.Values.Single()),
                    "A queued filesystem event survived STOP/OFF or changed its untransferred original.");
                return;
            }
            var offer = await NextEventOfferAsync(read, send, controls, desktop, lifetime.Token, sinceEvent, trace);
            await DeviceFileOriginalImagesTests.VerifyTransferAsync(fixture, WithFirstFrame(offer, read), send, false,
                added, root, loop, deadline, controls, anotherMedium: true);
            await WaitForAutomaticIdleAsync(coordinator, peer, lifetime.Token);
            var completed = fixture.Store.NativeMediaSourceHistory(peer).ToArray();
            TestAssert.That(completed.Length == 2 && firstHistory.All(completed.Contains) &&
                fixture.Store.ReadNativeMediaReceiveConsent(peer) == pcReceive &&
                originals.All(pair => File.ReadAllBytes(Path.Combine(root, pair.Key)).SequenceEqual(pair.Value)),
                "The successor changed original history, repeated prior payloads or gained PC RECEIVE.");
            await Task.Delay(1800, lifetime.Token);
            await coordinator.RunNativeMediaAutomaticOnceAsync(peer, lifetime.Token);
            await AutomaticWireBarrierAsync(read, send, controls, desktop, lifetime.Token);
            TestAssert.That(completed.SequenceEqual(fixture.Store.NativeMediaSourceHistory(peer)) && !loop.IsCompleted,
                "Repeated events or an unchanged scan started another transfer, or the real service loop ended.");
        }
        finally
        {
            lifetime.Cancel();
            try { await loop.WaitAsync(TimeSpan.FromSeconds(10)); }
            catch (OperationCanceledException) when (lifetime.IsCancellationRequested) { }
        }
    }

    private static async Task VerifyMixedAutomaticEventsAsync(PhoneCameraParentTests.Fixture fixture, TelefonCoordinator coordinator,
        JsonObject settings, Func<Task<JsonObject>> read, Func<JsonObject, Task> send, string photos, string videos,
        byte[] png, byte[] mp4, Task firstPass, CancellationTokenSource deadline,
        NativeFileControlSession controls, NativeFileControlPeer desktop, string scenario)
    {
        var peer = fixture.Peer.Id;
        using var lifetime = CancellationTokenSource.CreateLinkedTokenSource(deadline.Token);
        // The first complete mixed round already runs inside this actual loop.
        // Its next periodic deadline is set only after both media kinds finish.
        var loop = firstPass;
        var trace = new AutomaticEventTrace(coordinator, fixture.Connection);
        var added = new Dictionary<string, byte[]> { ["after-photo.png"] = DeviceFileSourceSendTests.PaddedPng(length: 384) };
        var inserted = false;
        string? imageSourceId = null, videoSourceId = null;
        async Task<JsonObject> FirstRead()
        {
            var frame = await read();
            if (!inserted && frame["kind"]?.GetValue<string>() == MediaOfferEnvelope.Kind)
            {
                imageSourceId = AutomaticEventSourceId(fixture, frame);
                inserted = true;
                trace.Mark("mixed-write");
                File.WriteAllBytes(Path.Combine(photos, added.Keys.Single()), added.Values.Single());
                if (scenario == "mixed_hold")
                    File.WriteAllBytes(Path.Combine(videos, "original.mp4"), new byte[mp4.Length]);
                await Task.Delay(1200, lifetime.Token);
                TestAssert.That(!firstPass.IsCompleted && coordinator.NativeMediaUiStatus(peer)["automatic_busy"]?.GetValue<bool>() == true,
                    "A new photo ended the active mixed round before its original transfer.");
            }
            return frame;
        }
        async Task<JsonObject> VideoRead()
        {
            var frame = await read();
            if (frame["kind"]?.GetValue<string>() == MediaOfferEnvelope.Kind)
                videoSourceId = AutomaticEventSourceId(fixture, frame);
            return frame;
        }
        try
        {
            await DeviceFileOriginalImagesTests.VerifyTransferAsync(fixture, FirstRead, send, false,
                new() { ["original.png"] = png }, photos, firstPass, deadline, controls, anotherMedium: true);
            if (scenario == "mixed_hold")
            {
                // The next actual video inventory rejects the corrupted MP4.
                // The already admitted image transfer still has its own END.
                await WaitForAutomaticIdleAsync(coordinator, peer, lifetime.Token);
                var held = coordinator.NativeMediaUiStatus(peer);
                var imageHistory = fixture.Store.NativeMediaSourceHistory(peer).ToArray();
                TestAssert.That(inserted && held["automatic_phase"]?.GetValue<string>() == "held" &&
                    imageHistory.Length == 1 && imageHistory[0].JobId == imageSourceId && imageSourceId is not null &&
                    DeviceFileSourceSendTests.Exchange(fixture.Store, peer, imageSourceId)["phase"]?.GetValue<string>() == "source_ended" && !loop.IsCompleted,
                    "A photo hint cancelled the original image, bypassed the actual video failure, or hid its HOLD.");
                await AutomaticWireBarrierAsync(read, send, controls, desktop, lifetime.Token, allowRevocation: true);
                File.WriteAllBytes(Path.Combine(videos, "original.mp4"), mp4);
                await Task.Delay(1800, lifetime.Token);
                await coordinator.RunNativeMediaAutomaticOnceAsync(peer, lifetime.Token);
                await AutomaticWireBarrierAsync(read, send, controls, desktop, lifetime.Token, allowRevocation: true);
                TestAssert.That(coordinator.NativeMediaUiStatus(peer)["automatic_phase"]?.GetValue<string>() == "held" &&
                    imageHistory.SequenceEqual(fixture.Store.NativeMediaSourceHistory(peer)) &&
                    File.ReadAllBytes(Path.Combine(photos, added.Keys.Single())).SequenceEqual(added.Values.Single()) &&
                    File.ReadAllBytes(Path.Combine(videos, "original.mp4")).SequenceEqual(mp4),
                    "A pending photo or new video event immediately covered the admitted mixed round's HOLD.");
                return;
            }
            await DeviceFileOriginalImagesTests.VerifyTransferAsync(fixture, VideoRead, send, true,
                new() { ["original.mp4"] = mp4 }, videos, firstPass, deadline, controls, anotherMedium: true);
            trace.Mark("video-end-verified");
            var originalHistory = fixture.Store.NativeMediaSourceHistory(peer)
                .Where(row => row.JobId == imageSourceId || row.JobId == videoSourceId).ToArray();
            TestAssert.That(inserted && imageSourceId is not null && videoSourceId is not null && originalHistory.Length == 2 &&
                originalHistory.All(row => DeviceFileSourceSendTests.Exchange(fixture.Store, peer, row.JobId)["phase"]?.GetValue<string>() == "source_ended"),
                "The queued photo hint prevented the admitted video from reaching Saved/readback/END.");
            var sinceEnd = Stopwatch.StartNew();
            var offer = await NextEventOfferAsync(read, send, controls, desktop, lifetime.Token, sinceEnd, trace, settings);
            await DeviceFileOriginalImagesTests.VerifyTransferAsync(fixture, WithFirstFrame(offer, read), send, false,
                added, photos, loop, deadline, controls, anotherMedium: true);
            await WaitForAutomaticIdleAsync(coordinator, peer, lifetime.Token);
            var completed = fixture.Store.NativeMediaSourceHistory(peer).ToArray();
            TestAssert.That(completed.Length == 3 && originalHistory.All(completed.Contains) &&
                File.ReadAllBytes(Path.Combine(videos, "original.mp4")).SequenceEqual(mp4),
                "The next mixed round repeated the unchanged video or rewrote an original history.");
            await Task.Delay(1800, lifetime.Token);
            await AutomaticWireBarrierAsync(read, send, controls, desktop, lifetime.Token);
            TestAssert.That(completed.SequenceEqual(fixture.Store.NativeMediaSourceHistory(peer)),
                "The coalesced mixed event started another payload transfer.");
        }
        finally
        {
            deadline.Cancel();
            lifetime.Cancel();
            try { await loop.WaitAsync(TimeSpan.FromSeconds(10)); }
            catch (OperationCanceledException) when (lifetime.IsCancellationRequested) { }
        }
    }
}
