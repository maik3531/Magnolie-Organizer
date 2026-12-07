using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class DeviceFileBatchDeduplicationTests
{
    // Complements the real automatic first/follow-up sender regression: equal
    // bytes in different native originals are not history, and an unfinished
    // earlier batch must block the full original selection before filtering.
    internal static async Task WindowsPendingHistoryAsync()
    {
        if (!OperatingSystem.IsWindows()) throw new PlatformNotSupportedException();
        using var fixture = await DeviceFileReceiveJobTests.Fixture.CreateAsync(sourceSend: false, sharedMedia: true);
        var store = fixture.Native.Store;
        var peer = fixture.Native.Peer;
        void Set(string field, JsonNode value) => store.ChangeNativeMediaSharedSetting(peer.Id, peer.PublicKey,
            field, value, store.NativeMediaSharedFieldVersion(peer.Id, peer.PublicKey, field));
        Set("enabled", JsonValue.Create(true)!);
        Set("direction", JsonValue.Create("pc_to_phone")!);
        Set("collection_mode", JsonValue.Create("entire_collection")!);
        Set("photos_only", JsonValue.Create(false)!);
        await DeviceFileSharedTransportTests.MatchAsync(fixture.Native);
        await DeviceFileMappedSourceTests.AllowSending(fixture, pcReceive: false, phoneRead: false);

        var path = Path.Combine(fixture.Native.Paths.Root, "dedupe-source");
        Directory.CreateDirectory(path);
        var bytes = DeviceFileSourceSendTests.PaddedPng(length: 256);
        File.WriteAllBytes(Path.Combine(path, "first.png"), bytes);
        File.WriteAllBytes(Path.Combine(path, "same-bytes.png"), bytes);
        NativeMediaCollectionRoot selection;
        using (var root = DeviceFileNativeDirectory.OpenExisting(path))
            selection = store.AddNativeMediaCollectionRoot(peer.Id, "images", root, () => { });
        var host = new PersonalActorNativeSaveHost(Path.Combine(fixture.Native.Paths.Root, "dedupe-book"),
            "{\"syncEpoch\":\"batch-dedupe-test\",\"einstellungen\":{\"papierkorb\":{\"an\":true,\"tage\":30}}}");
        var book = NativeMediaBookPermit.Capture(host.Snapshot()!, host.Saved);
        IReadOnlyList<DeviceFileNativeDirectory.CollectionMember> Members()
        {
            using var root = selection.OpenNative();
            return root.InventoryCollection(book.Require, CancellationToken.None).Members;
        }
        TelefonStore.NativeCollectionMediaBatch Source() => fixture.Native.Connection.OpenNativeCollectionMediaBatch(
            "images", selection.Id, selection.Version, Members(), new string('f', 64), book);

        string pendingJob;
        DeviceFileConnectionRunsTests.Clear(fixture);
        using (var original = Source())
        using (var cache = original.FreezeCache(omitCompletedMembers: true))
        {
            pendingJob = cache.JobId;
            TestAssert.That(cache.Manifest.Files.Count == 2 && cache.Manifest.Files.Select(file => file.Id).Distinct().Count() == 2 &&
                cache.Manifest.Files.Select(file => file.Sha256).Distinct().Count() == 1,
                "Equal contents in two different native originals were mistaken for completed transfer history.");
            var body = cache.Observation;
            var ids = cache.Manifest.Files.Select(file => file.Id).ToHashSet(StringComparer.Ordinal);
            TestAssert.That(new[] { "origins", "mime_types", "predecessors" }.All(field =>
                ids.SetEquals(body[field]!.AsObject().Select(pair => pair.Key))) &&
                body["predecessors"]!.AsObject().All(pair => pair.Value is null),
                "Initial automatic batch lost exact per-file metadata or invented predecessor receipts.");
            TestAssert.Throws<InvalidDataException>(() => original.FreezeCache(),
                "A frozen selection silently changed its deduplication contract.");
        }
        var history = store.NativeMediaSourceHistory(peer.Id).ToArray();
        TestAssert.That(history.Length == 1 && history[0].JobId == pendingJob && history[0].Phase == "ready",
            "Pending test source was not retained at its actual ready-before-send boundary.");
        File.WriteAllBytes(Path.Combine(path, "new.png"), DeviceFileSourceSendTests.PaddedPng(1, 256));
        using (var followUp = Source())
        {
            try
            {
                using var unexpected = followUp.FreezeCache(omitCompletedMembers: true);
                throw new InvalidOperationException("An unfinished predecessor was skipped as if its payload had reached native END.");
            }
            catch (InvalidDataException error)
            {
                TestAssert.That(error.Message == "media_source_batch_completed_previous_required",
                    "Pending original was held for an unrelated reason: " + error.Message);
            }
        }
        TestAssert.That(history.SequenceEqual(store.NativeMediaSourceHistory(peer.Id)) && fixture.Native.Stream.Length == 0 &&
            store.NativeMediaReceiveHistory(peer.Id).Count == 0,
            "Rejected filtering changed retained history, transmitted data, or granted receiving.");
        TestAssert.That(File.ReadAllBytes(Path.Combine(path, "first.png")).SequenceEqual(bytes) &&
            File.ReadAllBytes(Path.Combine(path, "same-bytes.png")).SequenceEqual(bytes),
            "Filtering or rejecting unfinished history rewrote a native original.");
    }
}
