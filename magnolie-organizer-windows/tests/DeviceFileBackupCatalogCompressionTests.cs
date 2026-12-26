using System.Security.Cryptography;
using System.Text.Json.Nodes;
using Microsoft.Data.Sqlite;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class DeviceFileBackupCatalogCompressionTests
{
    private static byte[] Data() => DeviceFileSourceSendTests.PaddedPng(length: DeviceFileManifest.ChunkBytes * 4 + 33);
    private static string Folder(DeviceFileReceiveJobTests.Fixture f) => Path.Combine(f.Root, "Backup");
    private static string Raw(DeviceFileReceiveJobTests.Fixture f) => Directory.GetFiles(Folder(f), "object-*.raw").Single();
    private static string? Candidate(DeviceFileReceiveJobTests.Fixture f) => Directory.GetFiles(Folder(f), "object-*.br").SingleOrDefault();
    private static long Old(long saved) => saved + 31 * NativeMediaBackupPolicy.DayMs;
    private static DeviceFileNativeDirectory.Identity Identity(string path)
    {
        using var root = DeviceFileNativeDirectory.OpenExistingForReceive(Path.GetDirectoryName(path)!);
        return root.FileIdentityAt(Path.GetFileName(path));
    }
    private static NativeBackupIdlePermit Idle(Func<bool>? current = null)
        => new(() => new(NativeMediaBackupPolicy.MinimumIdleMs, 0, NativeMediaBackupPolicy.MinimumAvailableBytes),
            () => { if (current?.Invoke() == false) throw new InvalidDataException("synthetic native maintenance withdrawal"); });
    private static NativeMediaBackupMaintenanceResult Run(DeviceFileReceiveJobTests.Fixture f, long now, int days = 0,
        Func<bool>? current = null, Action? onAttempt = null)
    {
        using var lease = NativeMediaWorkGate.Shared.TryMaintenance() ?? throw new Exception("Synthetic maintenance could not acquire its native lane.");
        lease.Require();
        return f.Native.Store.CompressNativeMediaBackupOnce(NativeMediaBackupParent.FromDestination(f.Destination), Idle(current), now, days, onAttempt);
    }
    private static (string Scope, JsonObject Value) Anchor(DeviceFileReceiveJobTests.Fixture f)
    {
        using var db = new SqliteConnection(new SqliteConnectionStringBuilder { DataSource = f.Native.Paths.TelefonDatabase, Mode = SqliteOpenMode.ReadWrite }.ToString());
        db.Open(); using var query = db.CreateCommand(); query.CommandText = "SELECT scope,value FROM native_media_backup_anchors";
        using var rows = query.ExecuteReader(); TestAssert.That(rows.Read(), "Fixture has no native backup anchor.");
        var scope = rows.GetString(0); var clear = f.Native.Store.Open("native_media_backup_anchor", scope, (byte[])rows[1]);
        try { return (scope, JsonNode.Parse(clear)!.AsObject()); }
        finally { CryptographicOperations.ZeroMemory(clear); }
    }
    private static long Revision(DeviceFileReceiveJobTests.Fixture f) => Anchor(f).Value["revision"]!.GetValue<long>();
    private static JsonObject Catalog(DeviceFileReceiveJobTests.Fixture f)
    {
        var anchor = Anchor(f);
        var path = Path.Combine(Folder(f), anchor.Value["name"]!.GetValue<string>());
        using var input = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete);
        using var bytes = new MemoryStream(); input.CopyTo(bytes);
        var clear = f.Native.Store.Open("native_media_backup_catalog", anchor.Scope, bytes.ToArray());
        try { return JsonNode.Parse(clear)!.AsObject(); }
        finally { CryptographicOperations.ZeroMemory(clear); }
    }
    private static JsonObject Compression(DeviceFileReceiveJobTests.Fixture f)
        => Catalog(f)["objects"]!.AsArray().Single()!["compression"]!.AsObject();
    private static void Restore(DeviceFileReceiveJobTests.Fixture f, NativeMediaBackupVersion selected, byte[] bytes, string name)
    {
        using (var root = f.Destination.OpenNative())
        using (var target = root.CreateStagedFile(name))
        {
            _ = f.Native.Store.RestoreNativeMediaBackup(f.Destination, selected, target, () => true);
            TestAssert.Throws<InvalidDataException>(() => f.Native.Store.RestoreNativeMediaBackup(f.Destination, selected, target, () => true),
                "Compressed restore overwrote an occupied target.");
        }
        TestAssert.That(File.ReadAllBytes(Path.Combine(f.Root, name)).SequenceEqual(bytes), "Compressed recovery changed original media bytes.");
    }

    [System.Runtime.Versioning.SupportedOSPlatform("windows")]
    internal static async Task WindowsReopenHashCancellationAsync()
    {
        using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync(); var bytes = Data();
        await DeviceFileBackupCatalogTests.Seed(f, bytes); var saved = DeviceFileBackupCatalogTests.Save(f);
        var raw = Raw(f); var rawId = Identity(raw); var revision = Revision(f);
        const FileShare share = FileShare.ReadWrite | FileShare.Delete;
        var checks = 0;
        bool Current()
        {
            // Count only checks while the native ShareRead payload handle is held.
            try { using var probe = File.OpenHandle(raw, FileMode.Open, FileAccess.Write, share); }
            catch (IOException error) when (error.HResult == unchecked((int)0x80070020)) // ERROR_SHARING_VIOLATION
            {
                if (++checks == 2) throw new OperationCanceledException();
            }
            return true;
        }
        using (var first = File.Open(raw, FileMode.Open, FileAccess.Read, share))
        {
            // Control: the first read must fall between checks one and two.
            first.Lock(0, DeviceFileManifest.ChunkBytes);
            TestAssert.Throws<IOException>(() => Run(f, Old(saved.SavedMs), current: Current),
                "The first hash read did not encounter the locked block.");
            TestAssert.That(checks == 1, "Cancellation checks did not bracket the first hash read.");
        }
        checks = 0;
        using (var barrier = File.Open(raw, FileMode.Open, FileAccess.Read, share))
        {
            // A guard deferred until Verify would hit the locked second block first.
            barrier.Lock(DeviceFileManifest.ChunkBytes, DeviceFileManifest.ChunkBytes);
            TestAssert.Throws<OperationCanceledException>(() => Run(f, Old(saved.SavedMs), current: Current),
                "Reopening the raw payload ignored cancellation between hash reads.");
        }
        using (var exclusive = File.Open(raw, FileMode.Open, FileAccess.Read, FileShare.None))
            TestAssert.That(checks == 2 && exclusive.Length == bytes.Length, "Cancelled hash retained or truncated the payload.");
        TestAssert.That(Revision(f) == revision && Candidate(f) is null && Identity(raw) == rawId &&
            File.ReadAllBytes(raw).SequenceEqual(bytes), "Incomplete hash changed the catalog or original payload.");
        Restore(f, saved, bytes, "after-hash-stop.png");
    }

    internal static async Task WindowsSharedRoundTripAsync()
    {
        using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync(); var bytes = Data();
        await DeviceFileBackupCatalogTests.Seed(f, bytes);
        var first = DeviceFileBackupCatalogTests.Save(f);
        var second = DeviceFileBackupCatalogTests.Save(f, 2.ToString("x32"));
        var history = f.Native.Store.NativeMediaReceiveHistory(f.Native.Peer.Id).ToArray();
        var versions = f.Native.Store.NativeMediaBackupVersions(f.Destination, () => true).ToArray();
        var raw = Raw(f); var rawId = Identity(raw); var packets = f.Native.Stream.ToArray(); var attempted = 0;
        var result = Run(f, Old(second.SavedMs), onAttempt: () => attempted++);
        TestAssert.That(result is { Attempted: true, Compressed: true, State: "compressed" } && attempted == 1,
            "Native catalog did not complete exactly one actual compression trial.");
        TestAssert.That(new FileInfo(raw).Length == 0 && Identity(raw) == rawId && Candidate(f) is not null &&
            Compression(f)["raw_retired"]!.GetValue<bool>(), "Compression did not durably switch to a verified independent representation.");
        TestAssert.That(first.ObjectKey == second.ObjectKey &&
            f.Native.Store.NativeMediaBackupVersions(f.Destination, () => true).SequenceEqual(versions) &&
            f.Native.Store.NativeMediaReceiveHistory(f.Native.Peer.Id).SequenceEqual(history) && f.Native.Stream.ToArray().SequenceEqual(packets),
            "Compression changed independent version timestamps/references, phone history or wire output.");
        var files = Directory.GetFiles(Folder(f)).Order().ToArray();
        TestAssert.That(DeviceFileBackupCatalogTests.Save(f) == first && DeviceFileBackupCatalogTests.Save(f, 2.ToString("x32")) == second &&
            Directory.GetFiles(Folder(f)).Order().SequenceEqual(files), "Compressed dedup recopied raw data, renewed history or made a second representation.");
        f.Native.Connection.Dispose();
        Restore(f, first, bytes, "compressed-first.png"); Restore(f, second, bytes, "compressed-second.png");
        TestAssert.That(Identity(Path.Combine(f.Root, "compressed-first.png")) != Identity(Candidate(f)!), "Restore created a hardlink to the backup.");
        TestAssert.That(Run(f, Old(second.SavedMs)) is { Attempted: false, Compressed: false }, "A completed compressed object was retried.");
    }

    internal static async Task WindowsAgesAndPendingAsync()
    {
        using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync(); var bytes = Data();
        await DeviceFileBackupCatalogTests.Seed(f, bytes); var first = DeviceFileBackupCatalogTests.Save(f);
        await Task.Delay(20);
        var second = DeviceFileBackupCatalogTests.Save(f, 2.ToString("x32")); var attempted = 0;
        foreach (var (now, days) in new[]
        {
            (first.SavedMs + NativeMediaBackupPolicy.MinimumAgeMs + 1, 0),
            (second.SavedMs + NativeMediaBackupPolicy.MinimumAgeMs, 0),
            (Old(second.SavedMs), 7), (Old(second.SavedMs), 30),
            (second.SavedMs + 90 * NativeMediaBackupPolicy.DayMs, 90),
            (second.SavedMs + 365 * NativeMediaBackupPolicy.DayMs, 365)
        }) TestAssert.That(Run(f, now, days, onAttempt: () => attempted++) is { Attempted: false },
            "Young shared reference, exact thirty-day boundary, short retention or expired retention admitted compression.");
        TestAssert.That(attempted == 0 && Candidate(f) is null && File.ReadAllBytes(Raw(f)).SequenceEqual(bytes),
            "Metadata-only age/retention refusals wrote backup data or created a candidate.");
        TestAssert.That(Run(f, second.SavedMs + NativeMediaBackupPolicy.MinimumAgeMs + 1, 90).Compressed,
            "Strictly older retained shared content was never compressed.");

        using var pending = await DeviceFileReceiveJobTests.Fixture.CreateAsync();
        await DeviceFileBackupCatalogTests.Seed(pending, bytes); var saved = DeviceFileBackupCatalogTests.Save(pending);
        var revision = Revision(pending);
        TestAssert.Throws<InvalidDataException>(() => DeviceFileBackupCatalogTests.Save(pending, 2.ToString("x32"), () => Revision(pending) <= revision),
            "Synthetic interruption failed to retain the pending second reference.");
        TestAssert.That(Catalog(pending)["pending"]!.AsArray().Count == 1 &&
            pending.Native.Store.NativeMediaBackupVersions(pending.Destination, () => true).Count == 1,
            "Interrupted lineage was lost or marked complete.");
        TestAssert.That(Run(pending, Old(saved.SavedMs)) is { Attempted: false } && Candidate(pending) is null,
            "A pending reference allowed shared original bytes to be retired.");
        Restore(pending, saved, bytes, "pending-pinned.png");
    }

    internal static async Task WindowsUnprofitableOnceAsync()
    {
        using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync();
        var bytes = RandomNumberGenerator.GetBytes(DeviceFileManifest.ChunkBytes * 2 + 19);
        await DeviceFileBackupCatalogTests.Seed(f, bytes); var saved = DeviceFileBackupCatalogTests.Save(f);
        var raw = Raw(f); var rawId = Identity(raw); var attempts = 0;
        TestAssert.That(Run(f, Old(saved.SavedMs), onAttempt: () => attempts++) is { Attempted: true, Compressed: false, State: "unprofitable" },
            "Incompressible content was adopted despite missing real savings.");
        TestAssert.That(File.ReadAllBytes(raw).SequenceEqual(bytes) && Identity(raw) == rawId && new FileInfo(Candidate(f)!).Length == 0 &&
            Compression(f)["phase"]!.GetValue<string>() == "unprofitable", "Failed compression lost originals or retained waste payload.");
        var files = Directory.GetFiles(Folder(f)).Order().ToArray();
        TestAssert.That(Run(f, Old(saved.SavedMs), onAttempt: () => attempts++) is { Attempted: false } && attempts == 1 &&
            Directory.GetFiles(Folder(f)).Order().SequenceEqual(files), "An unprofitable trial repeated or grew the catalog on every timer pass.");
        Restore(f, saved, bytes, "unprofitable-original.png");
    }

    internal static async Task WindowsInterruptedRepresentationsAsync()
    {
        foreach (var phase in new[] { "candidate", "published", "retired" })
        {
            using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync(); var bytes = Data();
            await DeviceFileBackupCatalogTests.Seed(f, bytes); var saved = DeviceFileBackupCatalogTests.Save(f);
            var raw = Raw(f); var rawId = Identity(raw); var revision = Revision(f);
            bool Current()
            {
                if (phase == "candidate") return Candidate(f) is not { } path || new FileInfo(path).Length == 0;
                if (phase == "published") return Revision(f) < revision + 2;
                return new FileInfo(raw).Length != 0;
            }
            var attempts = 0;
            TestAssert.Throws<InvalidDataException>(() => Run(f, Old(saved.SavedMs), current: Current, onAttempt: () => attempts++),
                "Native withdrawal falsely completed compression at " + phase);
            TestAssert.That(attempts == 1 && Candidate(f) is not null && Identity(raw) == rawId,
                "Interrupted compression lost its original registered file identities.");
            var candidateId = Identity(Candidate(f)!);
            if (phase != "retired") TestAssert.That(File.ReadAllBytes(raw).SequenceEqual(bytes), "Pre-retirement failure removed the original representation.");
            else TestAssert.That(new FileInfo(raw).Length == 0 && Compression(f)["phase"]!.GetValue<string>() == "published" &&
                !Compression(f)["raw_retired"]!.GetValue<bool>(), "Native interruption did not exercise the committed-container/raw-retirement gap.");
            Restore(f, saved, bytes, "interrupted-" + phase + ".png");
            TestAssert.That(Run(f, Old(saved.SavedMs)) is { Attempted: true, Compressed: true } &&
                Identity(Candidate(f)!) == candidateId && Identity(raw) == rawId && new FileInfo(raw).Length == 0,
                "Retry adopted new files, renewed lineage or failed to finish the original representation.");
            TestAssert.That(f.Native.Store.NativeMediaBackupVersions(f.Destination, () => true).Single() == saved,
                "Interrupted maintenance renewed the selected original version.");
        }
    }

    internal static async Task WindowsCorruptCompressedAsync()
    {
        foreach (var replace in new[] { false, true })
        {
            using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync(); var bytes = Data();
            await DeviceFileBackupCatalogTests.Seed(f, bytes); var saved = DeviceFileBackupCatalogTests.Save(f);
            TestAssert.That(Run(f, Old(saved.SavedMs)).Compressed, "Corruption fixture was not actually compressed.");
            var path = Candidate(f)!; var container = File.ReadAllBytes(path);
            if (replace) { File.Move(path, path + ".held-original"); File.WriteAllBytes(path, container); }
            else { container[^1] ^= 1; File.WriteAllBytes(path, container); }
            using (var root = f.Destination.OpenNative())
            using (var target = root.CreateStagedFile("untouched-bad-container.png"))
            {
                TestAssert.Throws<InvalidDataException>(() => f.Native.Store.RestoreNativeMediaBackup(f.Destination, saved, target, () => true),
                    "Corrupt bytes or a foreign compressed FID were adopted.");
                TestAssert.That(target.Observe().Size == 0, "Unverified compressed content wrote the restore candidate.");
            }
            TestAssert.Throws<InvalidDataException>(() => DeviceFileBackupCatalogTests.Save(f), "Dedup silently accepted a corrupted shared compressed object.");
            TestAssert.That(File.ReadAllBytes(path).SequenceEqual(container) && new FileInfo(Raw(f)).Length == 0,
                "Corruption handling repaired, deleted or fabricated a representation.");
        }
    }

    internal static async Task WindowsMetadataSavingsAsync()
    {
        foreach (var afterPublication in new[] { false, true })
        {
            using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync(); var bytes = Data();
            await DeviceFileBackupCatalogTests.Seed(f, bytes); var saved = DeviceFileBackupCatalogTests.Save(f);
            var revision = Revision(f); var injected = false;
            bool Current()
            {
                if (!injected && (afterPublication ? Revision(f) >= revision + 2 : Candidate(f) is { } path && new FileInfo(path).Length > 0))
                {
                    injected = true;
                    File.WriteAllBytes(Path.Combine(Folder(f), "catalog-orphan-only-for-test.seal"), RandomNumberGenerator.GetBytes(bytes.Length * 2));
                }
                return true;
            }
            TestAssert.That(Run(f, Old(saved.SavedMs), current: Current) is { Attempted: true, Compressed: false, State: "unprofitable" } && injected,
                "Actual new/orphan snapshot allocation was ignored when deciding total savings.");
            TestAssert.That(File.ReadAllBytes(Raw(f)).SequenceEqual(bytes) && new FileInfo(Candidate(f)!).Length == 0 &&
                Compression(f)["phase"]!.GetValue<string>() == "unprofitable", "Late no-saving rollback left the original unusable.");
            Restore(f, saved, bytes, "metadata-original.png");
            TestAssert.That(Run(f, Old(saved.SavedMs)) is { Attempted: false }, "An unprofitable published rollback repeated forever.");
        }
    }

    internal static async Task WindowsInterruptedRollbackAsync()
    {
        using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync(); var bytes = Data();
        await DeviceFileBackupCatalogTests.Seed(f, bytes); var saved = DeviceFileBackupCatalogTests.Save(f);
        var revision = Revision(f); var injected = false;
        bool Current()
        {
            var current = Revision(f);
            if (!injected && current >= revision + 2)
            {
                injected = true;
                File.WriteAllBytes(Path.Combine(Folder(f), "catalog-late-orphan-only-for-test.seal"), RandomNumberGenerator.GetBytes(bytes.Length * 2));
            }
            return current < revision + 3;
        }
        TestAssert.Throws<InvalidDataException>(() => Run(f, Old(saved.SavedMs), current: Current), "Interrupted rollback falsely completed.");
        TestAssert.That(injected && Compression(f)["phase"]!.GetValue<string>() == "discarding" &&
            File.ReadAllBytes(Raw(f)).SequenceEqual(bytes) && new FileInfo(Candidate(f)!).Length > 0,
            "Rollback discarded the published container before its verified raw mapping was durable.");
        var identity = Identity(Candidate(f)!);
        Restore(f, saved, bytes, "rollback-safe-original.png");
        TestAssert.That(Run(f, Old(saved.SavedMs)) is { Attempted: true, Compressed: false, State: "unprofitable" } &&
            Identity(Candidate(f)!) == identity && new FileInfo(Candidate(f)!).Length == 0,
            "Rollback resume replaced the owned candidate or retried compression.");
    }

    internal static async Task WindowsCompressedRestoreResumeAsync()
    {
        using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync(); var bytes = Data();
        await DeviceFileBackupCatalogTests.Seed(f, bytes); var saved = DeviceFileBackupCatalogTests.Save(f);
        TestAssert.That(Run(f, Old(saved.SavedMs)).Compressed, "Restore fixture was not compressed.");
        bool Current()
        {
            var path = Directory.GetFiles(f.Root, ".magnolie-restore-*.part").SingleOrDefault();
            return path is null || new FileInfo(path).Length == 0;
        }
        TestAssert.Throws<InvalidDataException>(() => f.Native.Store.RestoreNativeMediaBackupToDestination(f.Destination, saved, Current),
            "Compressed native restore ignored cancellation between blocks.");
        var stage = Directory.GetFiles(f.Root, ".magnolie-restore-*.part").Single(); var identity = Identity(stage);
        TestAssert.That(new FileInfo(stage).Length is > 0 && new FileInfo(stage).Length < bytes.Length, "Restore cancellation was not exercised during actual output.");
        var result = f.Native.Store.RestoreNativeMediaBackupToDestination(f.Destination, saved, () => true);
        TestAssert.That(result.State == "restored" && !result.IsRemoteSavedReceipt && Identity(Path.Combine(f.Root, result.Name)) == identity &&
            File.ReadAllBytes(Path.Combine(f.Root, result.Name)).SequenceEqual(bytes) && Directory.GetFiles(f.Root, ".magnolie-restore-*.part").Length == 0,
            "Compressed resume lost original bytes, replaced the registered target or forged a phone Saved receipt.");
    }

    internal static async Task WindowsPreparedSourcePinAsync()
    {
        using var f = await DeviceFileReceiveJobTests.Fixture.CreateAsync(sharedMedia: true); var bytes = Data();
        void Set(string field, JsonNode value) => f.Native.Store.ChangeNativeMediaSharedSetting(f.Native.Peer.Id, f.Native.Peer.PublicKey,
            field, value, f.Native.Store.NativeMediaSharedFieldVersion(f.Native.Peer.Id, f.Native.Peer.PublicKey, field));
        // The shared-controls fixture starts disabled and unmatched. Establish
        // its actual phone-to-PC receive choice before seeding Saved/END bytes.
        Set("enabled", JsonValue.Create(true)!);
        await DeviceFileSharedTransportTests.MatchAsync(f.Native);
        await DeviceFileBackupCatalogTests.Seed(f, bytes); var incoming = DeviceFileBackupCatalogTests.Save(f);
        TestAssert.That(Run(f, Old(incoming.SavedMs)).Compressed, "Prepared source dedup fixture was not compressed.");
        var raw = Raw(f); var rawIdentity = Identity(raw); var compressedIdentity = Identity(Candidate(f)!);
        Set("direction", JsonValue.Create("pc_to_phone")!);
        Set("collection_mode", JsonValue.Create("entire_collection")!); Set("photos_only", JsonValue.Create(false)!);
        await DeviceFileSharedTransportTests.MatchAsync(f.Native);
        await DeviceFileMappedSourceTests.AllowSending(f, pcReceive: false, phoneRead: false);
        var sourcePath = Path.Combine(f.Native.Paths.Root, "new-prepared-pc-source"); Directory.CreateDirectory(sourcePath);
        File.WriteAllBytes(Path.Combine(sourcePath, "new-pc.png"), bytes);
        NativeMediaCollectionRoot collection;
        using (var root = DeviceFileNativeDirectory.OpenExisting(sourcePath))
            collection = f.Native.Store.AddNativeMediaCollectionRoot(f.Native.Peer.Id, "images", root, () => { });
        DeviceFileNativeDirectory.CollectionMember member;
        using (var root = collection.OpenNative()) member = root.InventoryCollection(() => { }, CancellationToken.None).Members.Single();
        var host = new PersonalActorNativeSaveHost(Path.Combine(f.Native.Paths.Root, "prepared-compression-book"),
            "{\"syncEpoch\":\"compression-test\",\"einstellungen\":{\"papierkorb\":{\"an\":true,\"tage\":0}}}");
        NativeMediaBackupVersion prepared;
        using (var source = f.Native.Connection.OpenNativeCollectionMediaSource("images", collection.Id, collection.Version, member,
            new string('f', 64), NativeMediaBookPermit.Capture(host.Snapshot()!, host.Saved)))
        using (var cache = source.Freeze())
        using (var output = f.Destination.OpenNative())
            prepared = f.Native.Store.SaveNativePreparedPcBackup(cache, output, () => true);
        TestAssert.That(prepared.ObjectKey == incoming.ObjectKey && prepared.Id != incoming.Id &&
            Identity(raw) == rawIdentity && File.ReadAllBytes(raw).SequenceEqual(bytes) && Identity(Candidate(f)!) == compressedIdentity &&
            !Compression(f)["raw_retired"]!.GetValue<bool>(), "Prepared PC dedup did not safely reconstitute the original raw FID.");
        TestAssert.That(Run(f, Old(prepared.SavedMs)) is { Attempted: false }, "A prepared PC source reference allowed raw retirement without source lifecycle authority.");
        Restore(f, incoming, bytes, "retained-incoming.png");
    }
}
