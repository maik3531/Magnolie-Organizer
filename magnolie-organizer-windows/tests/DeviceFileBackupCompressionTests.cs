using System.Buffers.Binary;
using System.IO.Compression;
using System.Security.Cryptography;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class DeviceFileBackupCompressionTests
{
    private static string Hash(byte[] bytes) => Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
    private static byte[] Raw(int size) => Enumerable.Range(0, size).Select(index => (byte)(index % 37)).ToArray();
    private static (byte[] Bytes, NativeMediaBackupCompression.Encoded Stored) Pack(byte[] raw)
    {
        using var source = new MemoryStream(raw, writable: false); using var target = new MemoryStream();
        var stored = NativeMediaBackupCompression.Compress(source, target, raw.Length, Hash(raw), () => { });
        return (target.ToArray(), stored);
    }
    private static void Verify(byte[] packed, byte[] raw, string? storedHash = null)
    {
        using var source = new MemoryStream(packed, writable: false);
        NativeMediaBackupCompression.Verify(source, new(packed.Length, storedHash ?? Hash(packed)), raw.Length, Hash(raw), () => { });
    }
    private static void Reject(byte[] packed, byte[] raw, string message)
        => TestAssert.Throws<InvalidDataException>(() => Verify(packed, raw), message);

    internal static Task RoundTripAsync()
    {
        foreach (var size in new[] { 257, 65535, 65536, 65537, 3 * NativeMediaBackupCompression.BlockBytes + 19 })
        {
            var raw = Raw(size); var (bytes, stored) = Pack(raw);
            TestAssert.That(stored.Size == bytes.Length && stored.Sha256 == Hash(bytes) && bytes.Length < raw.Length,
                "Compression result did not describe the actual smaller container.");
            Verify(bytes, raw);
            using var source = new MemoryStream(bytes, writable: false); using var target = new MemoryStream();
            NativeMediaBackupCompression.RestoreOwnedCandidate(source, stored, target, raw.Length, Hash(raw), () => { }, requireEmpty: true);
            TestAssert.That(target.ToArray().SequenceEqual(raw), "Block boundary or trailing original bytes changed.");
        }
        foreach (var raw in new[] { Array.Empty<byte>(), Raw(48), RandomNumberGenerator.GetBytes(2 * NativeMediaBackupCompression.BlockBytes) })
        {
            using var source = new MemoryStream(raw, writable: false); using var target = new MemoryStream();
            TestAssert.Throws<NativeMediaBackupCompression.NotWorthwhileException>(
                () => NativeMediaBackupCompression.Compress(source, target, raw.Length, Hash(raw), () => { }),
                "Empty/small/incompressible input exceeded the bounded candidate limit.");
            TestAssert.That(target.Length < raw.Length || target.Length == 0, "Unprofitable candidate grew beyond raw bytes.");
        }
        return Task.CompletedTask;
    }

    internal static Task MalformedAsync()
    {
        var raw = Raw(2 * NativeMediaBackupCompression.BlockBytes + 127); var (packed, _) = Pack(raw);
        var wrongMagic = packed.ToArray(); wrongMagic[0] ^= 1; Reject(wrongMagic, raw, "Wrong container magic was accepted.");
        var wrongSize = packed.ToArray(); BinaryPrimitives.WriteInt64LittleEndian(wrongSize.AsSpan(8, 8), long.MaxValue);
        Reject(wrongSize, raw, "Oversized header was accepted.");
        var wrongDigest = packed.ToArray(); wrongDigest[16] ^= 1; Reject(wrongDigest, raw, "Wrong original hash was accepted.");
        var emptyBlock = packed.ToArray(); BinaryPrimitives.WriteInt32LittleEndian(emptyBlock.AsSpan(48, 4), 0);
        Reject(emptyBlock, raw, "Empty block was accepted.");
        var hugeBlock = packed.ToArray(); BinaryPrimitives.WriteInt32LittleEndian(hugeBlock.AsSpan(48, 4), int.MaxValue);
        Reject(hugeBlock, raw, "Oversized block length was accepted.");
        foreach (var length in new[] { 0, 47, 49, packed.Length - 1 })
            Reject(packed[..length], raw, "Truncated container was accepted.");
        Reject(packed.Concat(new byte[] { 0 }).ToArray(), raw, "Trailing container bytes were accepted.");
        TestAssert.Throws<InvalidDataException>(() => Verify(packed, raw, new string('0', 64)), "Wrong stored hash was accepted.");
        var mutated = packed.ToArray(); mutated[^1] ^= 0x40; Reject(mutated, raw, "Altered block was accepted.");

        var firstLength = BinaryPrimitives.ReadInt32LittleEndian(packed.AsSpan(48, 4));
        var surplus = packed[..(52 + firstLength)].Concat(new byte[] { 0 }).Concat(packed[(52 + firstLength)..]).ToArray();
        BinaryPrimitives.WriteInt32LittleEndian(surplus.AsSpan(48, 4), firstLength + 1);
        Reject(surplus, raw, "Additional bytes after a valid Brotli block were consumed silently.");
        var duplicate = packed[..(52 + firstLength)].Concat(packed.AsSpan(52, firstLength).ToArray()).Concat(packed[(52 + firstLength)..]).ToArray();
        BinaryPrimitives.WriteInt32LittleEndian(duplicate.AsSpan(48, 4), 2 * firstLength);
        Reject(duplicate, raw, "Concatenated Brotli streams were accepted as one block.");

        byte[] ReplaceFirst(byte[] encoded)
        {
            var value = packed[..52].Concat(encoded).Concat(packed[(52 + firstLength)..]).ToArray();
            BinaryPrimitives.WriteInt32LittleEndian(value.AsSpan(48, 4), encoded.Length); return value;
        }
        var overproducing = Raw(NativeMediaBackupCompression.BlockBytes + 1);
        var buffer = new byte[BrotliEncoder.GetMaxCompressedLength(overproducing.Length)];
        TestAssert.That(BrotliEncoder.TryCompress(overproducing, buffer, out var output, quality: 4, window: 16), "Test fixture could not compress oversized block.");
        Reject(ReplaceFirst(buffer[..output]), raw, "A block expanded beyond the fixed original bound.");
        TestAssert.That(BrotliEncoder.TryCompress(raw.AsSpan(0, NativeMediaBackupCompression.BlockBytes), buffer, out output, quality: 4, window: 22),
            "Test fixture could not compress a large-window block.");
        TestAssert.That((buffer[0] & 1) != 0, "Large-window fixture unexpectedly used WBITS 16.");
        Reject(ReplaceFirst(buffer[..output]), raw, "An unbounded decoder window was admitted.");
        return Task.CompletedTask;
    }

    internal static Task ResumeAndAbortAsync()
    {
        var raw = Raw(3 * NativeMediaBackupCompression.BlockBytes + 17); var (packed, stored) = Pack(raw);
        var prefix = NativeMediaBackupCompression.BlockBytes + 19;
        using (var source = new MemoryStream(packed, writable: false))
        using (var target = new MemoryStream())
        {
            target.Write(raw.AsSpan(0, prefix));
            NativeMediaBackupCompression.RestoreOwnedCandidate(source, stored, target, raw.Length, Hash(raw), () => { });
            TestAssert.That(target.ToArray().SequenceEqual(raw), "Interrupted restore did not preserve the exact prefix.");
        }
        using (var source = new MemoryStream(packed, writable: false))
        using (var target = new MemoryStream())
        {
            target.Write(raw.AsSpan(0, prefix)); target.Position = prefix - 1; target.WriteByte(255);
            var before = target.ToArray();
            TestAssert.Throws<InvalidDataException>(
                () => NativeMediaBackupCompression.RestoreOwnedCandidate(source, stored, target, raw.Length, Hash(raw), () => { }),
                "Wrong restored prefix was overwritten/adopted.");
            TestAssert.That(target.ToArray().SequenceEqual(before), "Prefix mismatch appended or changed candidate bytes.");
        }
        using (var source = new MemoryStream(packed, writable: false))
        using (var target = new MemoryStream())
        {
            target.WriteByte(1);
            TestAssert.Throws<InvalidDataException>(
                () => NativeMediaBackupCompression.RestoreOwnedCandidate(source, stored, target, raw.Length, Hash(raw), () => { }, requireEmpty: true),
                "New restore accepted an existing target.");
            TestAssert.That(target.ToArray().SequenceEqual(new byte[] { 1 }), "Rejected new restore changed target.");
        }
        using (var source = new MemoryStream(raw, writable: false))
        using (var candidate = new MemoryStream())
        {
            void Current() { if (candidate.Length > NativeMediaBackupCompression.HeaderBytes + 4) throw new OperationCanceledException(); }
            TestAssert.Throws<OperationCanceledException>(
                () => NativeMediaBackupCompression.Compress(source, candidate, raw.Length, Hash(raw), Current),
                "Compression ignored activity/cancellation after a bounded block.");
            TestAssert.That(candidate.Length > 0 && candidate.Length < packed.Length, "Canceled compression wrote the whole container.");
            source.Position = 0;
            var resumed = NativeMediaBackupCompression.Compress(source, candidate, raw.Length, Hash(raw), () => { });
            TestAssert.That(resumed == stored && candidate.ToArray().SequenceEqual(packed), "Interrupted compression was not resumed byte-for-byte.");
        }
        using (var source = new MemoryStream(raw, writable: false))
        using (var candidate = new MemoryStream())
        {
            candidate.Write(packed.AsSpan(0, 53)); candidate.Position = 52; candidate.WriteByte((byte)(packed[52] ^ 1));
            var before = candidate.ToArray();
            TestAssert.Throws<InvalidDataException>(
                () => NativeMediaBackupCompression.Compress(source, candidate, raw.Length, Hash(raw), () => { }),
                "Altered compressed prefix was adopted.");
            TestAssert.That(candidate.ToArray().SequenceEqual(before), "Rejected compressed prefix was overwritten.");
        }
        using (var source = new MemoryStream(packed, writable: false))
        using (var target = new MemoryStream())
        {
            void Current() { if (target.Length > 0) throw new OperationCanceledException(); }
            TestAssert.Throws<OperationCanceledException>(
                () => NativeMediaBackupCompression.RestoreOwnedCandidate(source, stored, target, raw.Length, Hash(raw), Current),
                "Restore ignored activity/cancellation after a bounded block.");
            TestAssert.That(target.Length == NativeMediaBackupCompression.BlockBytes, "Restore cancellation crossed more than one bounded block.");
        }
        return Task.CompletedTask;
    }

    private sealed class Fixture : IDisposable
    {
        internal readonly string Root = Path.Combine(Path.GetTempPath(), "magnolie-backup-codec392-" + Guid.NewGuid().ToString("N"));
        internal readonly DeviceFileNativeDirectory Owner;
        internal Fixture() { Directory.CreateDirectory(Root); Owner = DeviceFileNativeDirectory.OpenExistingForReceive(Root); }
        public void Dispose() { Owner.Dispose(); Directory.Delete(Root, true); }
    }
    private static void Fill(DeviceFileNativeDirectory.DeviceFileNativeStagedFile target, byte[] bytes)
    {
        for (var offset = 0; offset < bytes.Length;)
        {
            var count = Math.Min(DeviceFileManifest.ChunkBytes, bytes.Length - offset);
            target.WriteChunk(offset, bytes.AsSpan(offset, count)); offset += count;
        }
        _ = target.DurableCheckpoint();
    }

    internal static Task WindowsRoundTripAsync()
    {
        using var fixture = new Fixture(); var raw = Raw(2 * NativeMediaBackupCompression.BlockBytes + 19);
        using var original = fixture.Owner.CreateStagedFile("original.raw"); Fill(original, raw);
        using var compressed = fixture.Owner.CreateStagedFile("candidate.mbr");
        var stored = NativeMediaBackupCompression.Compress(original, compressed, raw.Length, Hash(raw), () => { });
        TestAssert.That(stored.Identity != original.Observe().Identity && stored.Size < raw.Length, "Compressed object shared the original FID or was not smaller.");
        _ = NativeMediaBackupCompression.Verify(compressed, stored, raw.Length, Hash(raw), () => { });
        using var restored = fixture.Owner.CreateStagedFile("restore.raw");
        var result = NativeMediaBackupCompression.RestoreOwnedCandidate(compressed, stored, restored, raw.Length, Hash(raw), () => { }, requireEmpty: true);
        TestAssert.That(result.Identity != stored.Identity && result.Identity != original.Observe().Identity && result.Sha256 == Hash(raw),
            "Restore shared source identity or changed the original bytes.");
        using var resumed = fixture.Owner.CreateStagedFile("resume.raw"); Fill(resumed, raw[..(NativeMediaBackupCompression.BlockBytes + 9)]);
        _ = NativeMediaBackupCompression.RestoreOwnedCandidate(compressed, stored, resumed, raw.Length, Hash(raw), () => { });
        _ = NativeMediaBackupBytes.Verify(original, raw.Length, Hash(raw), () => { });
        using var empty = fixture.Owner.CreateStagedFile("untouched.raw");
        TestAssert.Throws<InvalidDataException>(() => NativeMediaBackupCompression.RestoreOwnedCandidate(compressed,
            stored with { Identity = original.Observe().Identity }, empty, raw.Length, Hash(raw), () => { }), "Different FID adopted from matching bytes.");
        TestAssert.That(empty.Observe().Size == 0, "Rejected compressed identity touched restore target.");
        TestAssert.Throws<InvalidDataException>(() => NativeMediaBackupCompression.RestoreOwnedCandidate(compressed,
            stored, restored, raw.Length, Hash(raw), () => { }, requireEmpty: true), "Existing native target was overwritten.");
        return Task.CompletedTask;
    }

    internal static Task WindowsAbortAsync()
    {
        using var fixture = new Fixture(); var raw = Raw(3 * NativeMediaBackupCompression.BlockBytes + 7);
        using var original = fixture.Owner.CreateStagedFile("original.raw"); Fill(original, raw);
        using var candidate = fixture.Owner.CreateStagedFile("candidate.mbr");
        void Current() { if (candidate.Observe().Size > NativeMediaBackupCompression.HeaderBytes + 4) throw new OperationCanceledException(); }
        TestAssert.Throws<OperationCanceledException>(
            () => NativeMediaBackupCompression.Compress(original, candidate, raw.Length, Hash(raw), Current), "Native compression ignored revocation.");
        var identity = candidate.Observe().Identity;
        _ = NativeMediaBackupBytes.Verify(original, raw.Length, Hash(raw), () => { });
        var stored = NativeMediaBackupCompression.Compress(original, candidate, raw.Length, Hash(raw), () => { });
        TestAssert.That(stored.Identity == identity, "Compression resume replaced the registered FID.");
        using var restored = fixture.Owner.CreateStagedFile("restore.raw");
        void RestoreCurrent() { if (restored.Observe().Size > 0) throw new OperationCanceledException(); }
        TestAssert.Throws<OperationCanceledException>(() => NativeMediaBackupCompression.RestoreOwnedCandidate(
            candidate, stored, restored, raw.Length, Hash(raw), RestoreCurrent), "Native restore ignored revocation.");
        TestAssert.That(restored.Observe().Size == NativeMediaBackupCompression.BlockBytes, "Native restore exceeded bounded cancellation.");
        _ = NativeMediaBackupCompression.RestoreOwnedCandidate(candidate, stored, restored, raw.Length, Hash(raw), () => { });
        return Task.CompletedTask;
    }
}
