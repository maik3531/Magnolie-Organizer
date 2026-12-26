using System.Security.Cryptography;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class DeviceFileBackupNativeTests
{
    private sealed class Fixture : IDisposable
    {
        internal readonly string Root = Path.Combine(Path.GetTempPath(), "magnolie-backup-native392-" + Guid.NewGuid().ToString("N"));
        internal readonly DeviceFileNativeDirectory Owner;
        internal Fixture() { Directory.CreateDirectory(Root); Owner = DeviceFileNativeDirectory.OpenExistingForReceive(Root); }
        public void Dispose() { Owner.Dispose(); Directory.Delete(Root, true); }
    }

    private static string Hash(byte[] value) => Convert.ToHexString(SHA256.HashData(value)).ToLowerInvariant();
    private static void Fill(DeviceFileNativeDirectory.DeviceFileNativeStagedFile held, byte[] value)
    {
        for (var offset = 0; offset < value.Length;)
        {
            var count = Math.Min(DeviceFileManifest.ChunkBytes, value.Length - offset);
            held.WriteChunk(offset, value.AsSpan(offset, count)); offset += count;
        }
        _ = held.DurableCheckpoint();
    }

    internal static Task VolumeGeometryAsync()
    {
        var normal = DeviceFileNativeDirectory.ValidateBackupVolumeSpace(1000, 100, 100, 8, 512);
        TestAssert.That(normal == new NativeBackupVolumeSpace(4096, 409600), "Native allocation units were not converted to caller-available bytes.");
        var quota = DeviceFileNativeDirectory.ValidateBackupVolumeSpace(100, 25, 1000, 8, 512);
        TestAssert.That(quota.AvailableBytes == 102400, "Quota space used unrestricted physical free space or rejected a valid quota total.");
        TestAssert.That(DeviceFileNativeDirectory.ValidateBackupVolumeSpace(100, 0, 0, 8, 512).AvailableBytes == 0,
            "A full volume became unlimited space.");
        foreach (var values in new (long Total, long Caller, long Actual, uint Sectors, uint Bytes)[]
        {
            (0, 0, 0, 8, 512), (-1, 0, 0, 8, 512), (100, -1, 10, 8, 512), (100, 0, -1, 8, 512),
            (100, 101, 200, 8, 512), (100, 50, 49, 8, 512), (100, 50, 50, 0, 512), (100, 50, 50, 8, 0),
            (1, 1, 1, uint.MaxValue, uint.MaxValue), (long.MaxValue, 0, 0, 8, 512), (1, 0, long.MaxValue, 8, 512)
        })
            TestAssert.Throws<InvalidDataException>(() => DeviceFileNativeDirectory.ValidateBackupVolumeSpace(
                values.Total, values.Caller, values.Actual, values.Sectors, values.Bytes), "Invalid native volume geometry or overflowing capacity admitted maintenance.");
        return Task.CompletedTask;
    }

    internal static Task WindowsAllocationAndResetAsync()
    {
        using var fixture = new Fixture();
        var space = fixture.Owner.BackupVolumeSpace();
        TestAssert.That(space.AllocationUnitBytes > 0 && space.AvailableBytes >= 0 && space.AvailableBytes % space.AllocationUnitBytes == 0,
            "Held Windows directory did not produce bounded volume allocation evidence.");
        var original = RandomNumberGenerator.GetBytes(DeviceFileManifest.ChunkBytes + 13);
        var replacement = RandomNumberGenerator.GetBytes(33);
        DeviceFileNativeDirectory.Identity identity;
        using (var candidate = fixture.Owner.CreateStagedFile("candidate.deflate"))
        {
            Fill(candidate, original); identity = candidate.Observe().Identity;
            TestAssert.That(candidate.AllocatedBytes() >= 0, "Held Windows file returned negative physical allocation.");
            candidate.ResetOwnedCompressionCandidate(() => { });
            TestAssert.That(candidate.Observe() == new DeviceFileNativeDirectory.DeviceFileNativeStagedFile.Observation(identity, 0),
                "Candidate reset replaced its registered FID or retained logical data.");
            TestAssert.That(candidate.DurableCheckpoint() == (0L, Hash([])), "Reset kept the previous incremental hash.");
            Fill(candidate, replacement);
            _ = NativeMediaBackupBytes.Verify(candidate, replacement.Length, Hash(replacement), () => { });
            TestAssert.That(candidate.DurableCheckpoint() == (replacement.LongLength, Hash(replacement)), "Reused candidate hash includes retired bytes.");
        }
        using var reopened = fixture.Owner.OpenOriginalStagedFile("candidate.deflate", identity, replacement.Length, Hash(replacement));
        _ = NativeMediaBackupBytes.Verify(reopened, replacement.Length, Hash(replacement), () => { });
        return Task.CompletedTask;
    }

    internal static Task WindowsMetadataFootprintAsync()
    {
        using var fixture = new Fixture();
        var bytes = RandomNumberGenerator.GetBytes(8193);
        long expected = 0;
        foreach (var name in new[] { "catalog-current.seal", "catalog-orphan.seal" })
        {
            using var file = fixture.Owner.CreateStagedFile(name); Fill(file, bytes);
            expected += file.AllocatedBytes();
        }
        using (var payload = fixture.Owner.CreateStagedFile("object.raw")) Fill(payload, bytes);
        var footprint = fixture.Owner.BackupMetadataFootprint(() => { });
        TestAssert.That(footprint == new NativeBackupMetadataFootprint(expected, 2),
            "Metadata footprint omitted an orphan snapshot or included the media payload.");
        TestAssert.That(File.ReadAllBytes(Path.Combine(fixture.Root, "catalog-orphan.seal")).SequenceEqual(bytes),
            "Read-only metadata accounting changed an orphan snapshot.");
        TestAssert.Throws<OperationCanceledException>(() => fixture.Owner.BackupMetadataFootprint(() => throw new OperationCanceledException()),
            "Revoked metadata accounting continued.");
        using var invalid = fixture.Owner.CreateChild("catalog-foreign-directory.seal");
        TestAssert.Throws<InvalidDataException>(() => fixture.Owner.BackupMetadataFootprint(() => { }),
            "Directory masquerading as a catalog snapshot was treated as zero metadata cost.");
        return Task.CompletedTask;
    }

    internal static Task WindowsRetirementGuardsAsync()
    {
        using var fixture = new Fixture();
        var bytes = RandomNumberGenerator.GetBytes(8193);
        using var raw = fixture.Owner.CreateStagedFile("owned.raw"); Fill(raw, bytes);
        var identity = raw.Observe().Identity;
        TestAssert.Throws<OperationCanceledException>(() => raw.RetireOwnedBackupRaw(() => throw new OperationCanceledException()),
            "Revoked retirement changed original bytes.");
        _ = NativeMediaBackupBytes.Verify(raw, bytes.Length, Hash(bytes), () => { });
        TestAssert.Throws<InvalidDataException>(() => raw.ResetOwnedCompressionCandidate(() =>
        {
            // Even a swallowed reentry failure invalidates the outer attempt.
            TestAssert.Throws<InvalidDataException>(() => raw.RetireOwnedBackupRaw(() => { }), "Reentrant truncation was permitted.");
        }), "Outer truncation ignored a reentrant mutation attempt.");
        _ = NativeMediaBackupBytes.Verify(raw, bytes.Length, Hash(bytes), () => { });
        raw.RetireOwnedBackupRaw(() => { });
        TestAssert.That(raw.Observe().Identity == identity && raw.DurableCheckpoint() == (0L, Hash([])),
            "Raw retirement deleted/replaced its FID or failed to durably clear bytes and hash.");
        raw.Dispose();
        using var reopened = fixture.Owner.OpenOriginalStagedFile("owned.raw", identity, 0, Hash([]));
        TestAssert.That(reopened.Observe().Identity == identity && reopened.Observe().Size == 0,
            "Committed raw tombstone could not be recognized after reopening.");
        return Task.CompletedTask;
    }

    internal static Task WindowsPublishedAndLateStopAsync()
    {
        using var fixture = new Fixture();
        var bytes = RandomNumberGenerator.GetBytes(105);
        using var candidate = fixture.Owner.CreateStagedFile("temporary.raw"); Fill(candidate, bytes);
        _ = candidate.Publish(fixture.Owner, "published.jpg", bytes.Length, Hash(bytes), () => { });
        TestAssert.Throws<InvalidDataException>(() => candidate.ResetOwnedCompressionCandidate(() => { }), "Published data was reset as a compression candidate.");
        TestAssert.Throws<InvalidDataException>(() => candidate.RetireOwnedBackupRaw(() => { }), "Published data was retired as a catalog raw representation.");
        _ = NativeMediaBackupBytes.Verify(candidate, bytes.Length, Hash(bytes), () => { });
        using var raw = fixture.Owner.CreateStagedFile("committed.raw"); Fill(raw, bytes);
        var calls = 0;
        TestAssert.Throws<OperationCanceledException>(() => raw.RetireOwnedBackupRaw(() => { if (++calls == 2) throw new OperationCanceledException(); }),
            "Late cancellation was ignored.");
        TestAssert.That(raw.DurableCheckpoint() == (0L, Hash([])), "Late stop left the actual truncation and in-memory checkpoint inconsistent.");
        return Task.CompletedTask;
    }
}
