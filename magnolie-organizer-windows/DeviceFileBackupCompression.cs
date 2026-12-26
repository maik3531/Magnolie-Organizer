using System.Buffers;
using System.Buffers.Binary;
using System.IO.Compression;
using System.Security.Cryptography;

namespace MagnolieOrganizer.Windows;

// Representation IO only: the catalog owns the original source and must durably
// register the exact candidate FID before the first byte. No paths, creation,
// publication, deletion, retention decisions or native permission are inferred.
// v1 is a bounded container, not a bare Brotli stream: 48-byte header followed by
// a LE uint32 encoded length and one independent Brotli stream per 64-KiB block.
internal static class NativeMediaBackupCompression
{
    internal const string Format = "magnolie-br-blocks-v1";
    internal const int BlockBytes = DeviceFileManifest.ChunkBytes;
    internal const int HeaderBytes = 48;
    private static ReadOnlySpan<byte> Magic => "MGBR0001"u8;

    internal sealed record Encoded(long Size, string Sha256);
    internal sealed class NotWorthwhileException() : IOException("media_backup_compression_not_smaller");
    private delegate void BlockSink(long offset, ReadOnlySpan<byte> bytes);

    internal static NativeMediaBackupBytes.VerifiedRaw Compress(
        DeviceFileNativeDirectory.DeviceFileNativeStagedFile source,
        DeviceFileNativeDirectory.DeviceFileNativeStagedFile candidate,
        long rawSize, string rawSha256, Action guard)
    {
        var original = NativeMediaBackupBytes.Verify(source, rawSize, rawSha256, guard);
        guard(); var before = candidate.Observe();
        if (before.Identity == original.Identity || before.Size > rawSize)
            throw DeviceFileControl.Error("media_backup_original_candidate_changed");
        using var input = new NativeStream(source);
        using var output = new NativeStream(candidate);
        var encoded = Compress(input, output, rawSize, rawSha256, guard);
        guard(); var checkpoint = candidate.DurableCheckpoint();
        if (checkpoint.Size != encoded.Size || checkpoint.Sha256 != encoded.Sha256)
            throw DeviceFileControl.Error("media_backup_candidate_content_changed");
        var result = new NativeMediaBackupBytes.VerifiedRaw(before.Identity, encoded.Size, encoded.Sha256);
        // Verify actual flushed container bytes, their original SHA and size,
        // and the unchanged original before a catalog can switch representations.
        _ = Verify(candidate, result, rawSize, rawSha256, guard);
        if (NativeMediaBackupBytes.Verify(source, rawSize, rawSha256, guard) != original)
            throw DeviceFileControl.Error("media_backup_original_content_changed");
        guard(); return result;
    }

    internal static NativeMediaBackupBytes.VerifiedRaw Verify(
        DeviceFileNativeDirectory.DeviceFileNativeStagedFile source,
        NativeMediaBackupBytes.VerifiedRaw stored, long rawSize, string rawSha256, Action guard)
    {
        RequireStored(source, stored, guard);
        using var input = new NativeStream(source);
        Verify(input, new(stored.Size, stored.Sha256), rawSize, rawSha256, guard);
        RequireStored(source, stored, guard); return stored;
    }

    internal static NativeMediaBackupBytes.VerifiedRaw RestoreOwnedCandidate(
        DeviceFileNativeDirectory.DeviceFileNativeStagedFile source,
        NativeMediaBackupBytes.VerifiedRaw stored,
        DeviceFileNativeDirectory.DeviceFileNativeStagedFile target,
        long rawSize, string rawSha256, Action guard, bool requireEmpty = false)
    {
        RequireStored(source, stored, guard);
        guard(); var before = target.Observe();
        if (before.Identity == stored.Identity || before.Size > rawSize || requireEmpty && before.Size != 0)
            throw DeviceFileControl.Error("media_backup_new_candidate_required");
        using var input = new NativeStream(source);
        using var output = new NativeStream(target);
        RestoreOwnedCandidate(input, new(stored.Size, stored.Sha256), output, rawSize, rawSha256, guard, requireEmpty);
        guard(); var checkpoint = target.DurableCheckpoint();
        if (checkpoint.Size != rawSize || checkpoint.Sha256 != rawSha256)
            throw DeviceFileControl.Error("media_backup_candidate_content_changed");
        var restored = NativeMediaBackupBytes.Verify(target, rawSize, rawSha256, guard);
        if (restored.Identity != before.Identity)
            throw DeviceFileControl.Error("media_backup_original_candidate_changed");
        RequireStored(source, stored, guard); return restored;
    }

    private static void RequireStored(DeviceFileNativeDirectory.DeviceFileNativeStagedFile source,
        NativeMediaBackupBytes.VerifiedRaw stored, Action guard)
    {
        ArgumentNullException.ThrowIfNull(guard); ArgumentNullException.ThrowIfNull(stored);
        _ = NativeMediaBackupPolicy.ContentKey(stored.Size, stored.Sha256);
        guard(); var actual = source.Observe();
        if (actual.Identity != stored.Identity || actual.Size != stored.Size)
            throw DeviceFileControl.Error("media_backup_original_representation_changed");
    }

    // Stream entry points share exactly the production codec and prefix checks.
    // They supply no filesystem authority; native callers use held-FID adapters.
    internal static Encoded Compress(Stream source, Stream candidate, long rawSize, string rawSha256, Action guard)
    {
        ValidateRaw(rawSize, rawSha256); ArgumentNullException.ThrowIfNull(guard);
        guard(); RequireInput(source, rawSize); RequireTarget(candidate, rawSize);
        if (ReferenceEquals(source, candidate)) throw DeviceFileControl.Error("media_backup_new_candidate_required");
        if (rawSize <= HeaderBytes) throw new NotWorthwhileException();
        using var writer = new PrefixWriter(candidate, rawSize - 1, guard);
        var header = new byte[HeaderBytes];
        Magic.CopyTo(header); BinaryPrimitives.WriteInt64LittleEndian(header.AsSpan(8, 8), rawSize);
        Convert.FromHexString(rawSha256).CopyTo(header, 16);
        writer.Write(header);
        using var rawDigest = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        var raw = new byte[BlockBytes];
        var encoded = new byte[BrotliEncoder.GetMaxCompressedLength(BlockBytes)];
        var length = new byte[4];
        try
        {
            for (long offset = 0; offset < rawSize;)
            {
                guard(); var count = (int)Math.Min(BlockBytes, rawSize - offset);
                ReadExact(source, raw.AsSpan(0, count), guard);
                rawDigest.AppendData(raw.AsSpan(0, count));
                // Quality 4 and WBITS 16 keep each synchronous CPU step and the
                // dictionary bounded. The decoder rejects other window sizes.
                if (!BrotliEncoder.TryCompress(raw.AsSpan(0, count), encoded, out var stored, quality: 4, window: 16))
                    throw DeviceFileControl.Error("media_backup_compression_failed");
                guard(); writer.RequireFit(4L + stored);
                BinaryPrimitives.WriteInt32LittleEndian(length, stored);
                writer.Write(length); writer.Write(encoded.AsSpan(0, stored)); offset += count;
            }
            guard();
            if (source.Length != rawSize || source.Position != rawSize ||
                Convert.ToHexString(rawDigest.GetHashAndReset()).ToLowerInvariant() != rawSha256)
                throw DeviceFileControl.Error("media_backup_original_content_changed");
            return writer.Finish();
        }
        finally
        {
            CryptographicOperations.ZeroMemory(raw); CryptographicOperations.ZeroMemory(encoded);
            CryptographicOperations.ZeroMemory(header);
        }
    }

    internal static void Verify(Stream source, Encoded stored, long rawSize, string rawSha256, Action guard)
        => Decode(source, stored, rawSize, rawSha256, guard, null);

    internal static void RestoreOwnedCandidate(Stream source, Encoded stored, Stream target,
        long rawSize, string rawSha256, Action guard, bool requireEmpty = false)
    {
        ArgumentNullException.ThrowIfNull(guard); guard(); ValidateRaw(rawSize, rawSha256);
        RequireTarget(target, rawSize);
        if (ReferenceEquals(source, target) || requireEmpty && target.Length != 0)
            throw DeviceFileControl.Error("media_backup_new_candidate_required");
        // Validate the entire source before appending any restore bytes. All
        // existing target bytes must then match the original prefix, never be
        // overwritten, truncated or accepted from a digest alone.
        Verify(source, stored, rawSize, rawSha256, guard);
        source.Position = 0;
        using var writer = new PrefixWriter(target, rawSize, guard);
        Decode(source, stored, rawSize, rawSha256, guard, (_, bytes) => writer.Write(bytes));
        var result = writer.Finish();
        if (result.Size != rawSize || result.Sha256 != rawSha256)
            throw DeviceFileControl.Error("media_backup_candidate_content_changed");
    }

    private static void Decode(Stream source, Encoded stored, long rawSize, string rawSha256, Action guard, BlockSink? sink)
    {
        ArgumentNullException.ThrowIfNull(guard); ArgumentNullException.ThrowIfNull(stored);
        ValidateRaw(rawSize, rawSha256); _ = NativeMediaBackupPolicy.ContentKey(stored.Size, stored.Sha256);
        guard(); RequireInput(source, stored.Size);
        if (stored.Size < HeaderBytes || stored.Size >= rawSize)
            throw DeviceFileControl.Error("media_backup_compressed_size_invalid");
        using var storedDigest = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        using var rawDigest = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        var header = new byte[HeaderBytes]; var length = new byte[4];
        var raw = new byte[BlockBytes];
        var encoded = new byte[BrotliEncoder.GetMaxCompressedLength(BlockBytes)];
        long consumed = 0;
        void Read(Span<byte> bytes)
        {
            guard();
            if (consumed > stored.Size - bytes.Length) throw DeviceFileControl.Error("media_backup_compressed_truncated");
            ReadExact(source, bytes, guard); storedDigest.AppendData(bytes); consumed += bytes.Length;
        }
        try
        {
            Read(header);
            if (!header.AsSpan(0, 8).SequenceEqual(Magic) || BinaryPrimitives.ReadInt64LittleEndian(header.AsSpan(8, 8)) != rawSize ||
                !CryptographicOperations.FixedTimeEquals(header.AsSpan(16, 32), Convert.FromHexString(rawSha256)))
                throw DeviceFileControl.Error("media_backup_compressed_header_invalid");
            for (long offset = 0; offset < rawSize;)
            {
                Read(length); var count = (int)Math.Min(BlockBytes, rawSize - offset);
                var packed = BinaryPrimitives.ReadInt32LittleEndian(length);
                if (packed < 1 || packed > BrotliEncoder.GetMaxCompressedLength(count))
                    throw DeviceFileControl.Error("media_backup_compressed_block_size_invalid");
                Read(encoded.AsSpan(0, packed));
                // RFC 7932 section 9.1: WBITS=16 has the single low bit 0.
                // Check BEFORE constructing the decoder; neither larger legacy
                // windows nor extended-window streams can allocate their window.
                if ((encoded[0] & 1) != 0) throw DeviceFileControl.Error("media_backup_compressed_window_invalid");
                using var decoder = new BrotliDecoder();
                var status = decoder.Decompress(encoded.AsSpan(0, packed), raw.AsSpan(0, count), out var read, out var written);
                if (status != OperationStatus.Done || read != packed || written != count)
                    throw DeviceFileControl.Error("media_backup_compressed_block_invalid");
                guard(); rawDigest.AppendData(raw.AsSpan(0, count)); sink?.Invoke(offset, raw.AsSpan(0, count));
                offset += count;
            }
            guard();
            if (consumed != stored.Size || source.Position != stored.Size || source.Length != stored.Size ||
                Convert.ToHexString(storedDigest.GetHashAndReset()).ToLowerInvariant() != stored.Sha256 ||
                Convert.ToHexString(rawDigest.GetHashAndReset()).ToLowerInvariant() != rawSha256)
                throw DeviceFileControl.Error("media_backup_compressed_content_changed");
        }
        finally
        {
            CryptographicOperations.ZeroMemory(header); CryptographicOperations.ZeroMemory(raw);
            CryptographicOperations.ZeroMemory(encoded);
        }
    }

    private static void ValidateRaw(long size, string sha256) => _ = NativeMediaBackupPolicy.ContentKey(size, sha256);
    private static void RequireInput(Stream source, long size)
    {
        if (!source.CanRead || !source.CanSeek || source.Length != size || source.Position != 0)
            throw DeviceFileControl.Error("media_backup_original_content_changed");
    }
    private static void RequireTarget(Stream target, long size)
    {
        if (!target.CanRead || !target.CanWrite || !target.CanSeek || target.Length > size)
            throw DeviceFileControl.Error("media_backup_new_candidate_required");
    }
    private static void ReadExact(Stream source, Span<byte> bytes, Action guard)
    {
        for (var at = 0; at < bytes.Length;)
        {
            guard(); var read = source.Read(bytes[at..]);
            if (read <= 0) throw DeviceFileControl.Error("media_backup_compressed_truncated");
            at += read;
        }
        guard();
    }

    private sealed class PrefixWriter : IDisposable
    {
        private readonly Stream target;
        private readonly long maximum, prefix;
        private readonly Action guard;
        private readonly IncrementalHash digest = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        private readonly byte[] compare = new byte[BlockBytes];
        private long written;
        internal PrefixWriter(Stream target, long maximum, Action guard)
        { this.target = target; this.maximum = maximum; this.guard = guard; prefix = target.Length; }
        internal void RequireFit(long size)
        {
            guard();
            if (size < 0 || written > maximum - size) throw new NotWorthwhileException();
        }
        internal void Write(ReadOnlySpan<byte> bytes)
        {
            RequireFit(bytes.Length);
            for (var at = 0; at < bytes.Length;)
            {
                guard(); var count = Math.Min(BlockBytes, bytes.Length - at);
                var chunk = bytes.Slice(at, count);
                if (target.Length != Math.Max(prefix, written)) throw DeviceFileControl.Error("media_backup_original_candidate_changed");
                var matching = (int)Math.Min(count, Math.Max(0, prefix - written));
                if (matching > 0)
                {
                    target.Position = written; ReadExact(target, compare.AsSpan(0, matching), guard);
                    if (!CryptographicOperations.FixedTimeEquals(compare.AsSpan(0, matching), chunk[..matching]))
                        throw DeviceFileControl.Error("media_backup_original_candidate_changed");
                }
                if (matching < count)
                {
                    guard(); target.Position = written + matching; target.Write(chunk[matching..]);
                }
                digest.AppendData(chunk); written += count; at += count; guard();
            }
        }
        internal Encoded Finish()
        {
            guard();
            if (target.Length != written) throw DeviceFileControl.Error("media_backup_original_candidate_changed");
            target.Flush(); guard();
            return new(written, Convert.ToHexString(digest.GetHashAndReset()).ToLowerInvariant());
        }
        public void Dispose() { digest.Dispose(); CryptographicOperations.ZeroMemory(compare); }
    }

    private sealed class NativeStream(DeviceFileNativeDirectory.DeviceFileNativeStagedFile held) : Stream
    {
        private long position;
        public override bool CanRead => true;
        public override bool CanSeek => true;
        public override bool CanWrite => true;
        public override long Length => held.Observe().Size;
        public override long Position
        {
            get => position;
            set { if (value < 0 || value > Length) throw new ArgumentOutOfRangeException(nameof(value)); position = value; }
        }
        public override int Read(byte[] buffer, int offset, int count) => Read(buffer.AsSpan(offset, count));
        public override int Read(Span<byte> buffer)
        {
            var count = (int)Math.Min(Math.Min(buffer.Length, BlockBytes), Length - position);
            if (count == 0) return 0;
            var bytes = held.ReadExact(position, count);
            try { bytes.CopyTo(buffer); position += count; return count; }
            finally { CryptographicOperations.ZeroMemory(bytes); }
        }
        public override void Write(byte[] buffer, int offset, int count) => Write(buffer.AsSpan(offset, count));
        public override void Write(ReadOnlySpan<byte> buffer)
        {
            for (var at = 0; at < buffer.Length;)
            {
                var count = Math.Min(BlockBytes, buffer.Length - at);
                held.WriteChunk(position, buffer.Slice(at, count)); position += count; at += count;
            }
        }
        public override long Seek(long offset, SeekOrigin origin)
        {
            Position = checked((origin switch { SeekOrigin.Begin => 0, SeekOrigin.Current => position, SeekOrigin.End => Length, _ => throw new ArgumentOutOfRangeException(nameof(origin)) }) + offset);
            return position;
        }
        public override void Flush() { } // Native wrapper performs the durable checkpoint explicitly.
        public override void SetLength(long value) => throw new NotSupportedException();
    }
}
