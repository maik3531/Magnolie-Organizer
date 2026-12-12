using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace MagnolieOrganizer.Windows;

internal sealed record DavFileDownloadStageScope(string Account, string Grant, DavFileDirection Direction, string Href,
    long Size, string? StrongETag);
internal sealed record DavFileTargetPreparation(DavLocalFolder Destination, string PrivateName, string FinalName,
    DavLocalFolder? PrivateDirectory = null, DeviceFileNativeDirectory.Identity? FileIdentity = null, ulong? FileCreation = null,
    bool PublicationStarted = false, bool Published = false);

// Each block is sealed before the head advances. A block left behind by a
// failed head write cannot become progress without receiving those bytes again.
internal sealed class DavFileDownloadStage : IDisposable
{
    internal const int BlockBytes = 1024 * 1024;
    // Both directory witnesses carry drive and volume paths. Preserve their
    // full Windows path lengths after JSON escaping, DPAPI and base64 encoding.
    private const int HeadLimit = 2 * BlockBytes, BlockLimit = 2 * BlockBytes;
    private static readonly JsonSerializerOptions RecordFormat = new() { UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow };
    private sealed record Head(int Format, string Id, DavFileDownloadStageScope Scope, long Bytes, string? CompleteSha,
        DavFileTargetPreparation? Target = null,
        [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingDefault)] bool RestartingUnversioned = false,
        [property: JsonIgnore(Condition = JsonIgnoreCondition.WhenWritingDefault)] bool MatchedExisting = false);
    private readonly string directory;
    private readonly string headPath;
    private readonly ISecretProtector protector;
    private readonly Action requireCurrent;
    private readonly AtomicStore files;
    private readonly FileStream ownership;
    private readonly string scopeDigest;
    private bool canAppend;
    private Head head;
    private int streamOpened;

    internal DavFileDownloadStage(string privateRoot, string? stageId, DavFileDownloadStageScope scope, ISecretProtector protector,
        Action requireCurrent, AtomicStore? store = null)
    {
        RequireValidScope(stageId, scope);
        this.protector = protector;
        this.requireCurrent = requireCurrent;
        files = store ?? new AtomicStore();
        scopeDigest = Convert.ToHexString(SHA256.HashData(JsonSerializer.SerializeToUtf8Bytes(scope, RecordFormat)));
        // The name locates the stage after a restart. The protected head still
        // checks the full scope and the exclusive owner controls all writes.
        stageId ??= scopeDigest[..32].ToLowerInvariant();
        privateRoot = Path.GetFullPath(privateRoot);
        directory = Path.Combine(privateRoot, stageId);
        headPath = Path.Combine(directory, "head.dpapi");
        requireCurrent();
        if (!Directory.Exists(privateRoot)) throw new DirectoryNotFoundException(privateRoot);
        AtomicStore.RejectReparseDirectories(privateRoot);
        Directory.CreateDirectory(directory);
        AtomicStore.RejectReparseDirectories(directory);
        var ownerPath = Path.Combine(directory, "owner");
        if (File.Exists(ownerPath)) AtomicStore.RejectReparsePoint(ownerPath);
        ownership = new FileStream(ownerPath, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
        try
        {
            var stored = files.Read(headPath, HeadLimit);
            if (stored is null)
            {
                if (Directory.EnumerateFileSystemEntries(directory).Any(path => path != ownerPath))
                    throw new InvalidDataException("dav_original_stage_unowned");
                head = new(1, stageId, scope, 0, null);
                StoreHead(head);
            }
            else
            {
                var clear = Unseal(stored);
                try { head = JsonSerializer.Deserialize<Head>(clear, RecordFormat) ?? throw InvalidHead(); }
                finally { CryptographicOperations.ZeroMemory(clear); }
                var format = head switch
                {
                    { MatchedExisting: true } => 4,
                    { RestartingUnversioned: true } => 3,
                    { Target: not null } => 2,
                    _ => 1
                };
                if (head.Format != format || head.Id != stageId || head.Scope != scope || head.Bytes < 0 || head.Bytes > scope.Size ||
                    (head.Bytes != scope.Size && head.Bytes % BlockBytes != 0) ||
                    (head.CompleteSha is not null && (head.Bytes != scope.Size || !IsHex(head.CompleteSha, 64))) ||
                    (head.RestartingUnversioned && (scope.StrongETag is not null || head.Target is not null || head.CompleteSha is not null)) ||
                    (head.MatchedExisting && (head.Target is not null || scope.StrongETag is not null && head.CompleteSha is null)))
                    throw InvalidHead();
                if (head.Target is { } target) ValidateTarget(target);
            }
            canAppend = !head.RestartingUnversioned && (head.Bytes == 0 || scope.StrongETag is not null);
            Current();
        }
        catch { ownership.Dispose(); throw; }
    }

    internal static void RequireValidScope(string? stageId, DavFileDownloadStageScope scope)
    {
        if ((stageId is not null && !IsHex(stageId, 32)) || !IsHex(scope.Account, 64) || !IsHex(scope.Grant, 32) || scope.Size < 0 ||
            scope.Direction is not (DavFileDirection.PhotoDownload or DavFileDirection.VideoDownload) ||
            !Uri.TryCreate(scope.Href, UriKind.Absolute, out var href) || href.Scheme != Uri.UriSchemeHttps ||
            href.UserInfo.Length != 0 || href.Query.Length != 0 || href.Fragment.Length != 0 ||
            scope.StrongETag is { } advertised && !IsStrongETag(advertised))
            throw new InvalidDataException("dav_original_stage_scope_invalid");
    }

    internal long DurableBytes => head.RestartingUnversioned ? 0 : head.Bytes;

    internal StageStream OpenStream()
    {
        Current();
        if (head.RestartingUnversioned) throw new InvalidOperationException("dav_original_stage_restart_pending");
        if (Interlocked.Exchange(ref streamOpened, 1) != 0)
            throw new InvalidOperationException("dav_original_stage_stream_already_open");
        return new StageStream(this);
    }

    internal DavFileDownloadPrefix? ReadPrefix()
    {
        Current();
        if (head.Bytes == 0) return null;
        if (head.Bytes == head.Scope.Size || head.Scope.StrongETag is not { } tag)
            throw new InvalidDataException("dav_original_stage_prefix_not_resumable");
        return new(head.Bytes, tag, HashStored());
    }

    // No strong validator means no old byte can authorize continuation.
    // Record the restart before discarding only this stage's sealed blocks.
    internal void RestartUnversionedDownload()
    {
        Current();
        if (head.Scope.StrongETag is not null) return;
        if (head.Target is not null || Volatile.Read(ref streamOpened) != 0)
            throw new InvalidOperationException("dav_original_stage_restart_held");
        if (!head.RestartingUnversioned)
        {
            if (head.Bytes == 0 && head.CompleteSha is null && !File.Exists(BlockPath(0))) return;
            var restarting = head with { Format = head.MatchedExisting ? 4 : 3, CompleteSha = null, RestartingUnversioned = true };
            StoreHead(restarting);
            head = restarting;
            canAppend = false;
        }

        // A crash can also leave one sealed block beyond the committed prefix.
        for (long offset = 0; offset <= head.Bytes && offset < head.Scope.Size;)
        {
            Current();
            var count = (int)Math.Min(BlockBytes, head.Scope.Size - offset);
            var path = BlockPath(offset);
            if (files.Read(path, BlockLimit) is { } stored)
            {
                var clear = OpenBlock(stored, offset, count, out _);
                CryptographicOperations.ZeroMemory(clear);
                Current();
                File.Delete(path);
            }
            offset += count;
        }

        var empty = head with { Format = head.MatchedExisting ? 4 : 1, Bytes = 0, RestartingUnversioned = false };
        StoreHead(empty);
        head = empty;
        canAppend = true;
    }

    // The writer supplies complete blocks from the version-checked stream,
    // including the shorter last block when the full length is not aligned.
    internal void Append(ReadOnlySpan<byte> original) => Append(original, null);

    private void Append(ReadOnlySpan<byte> original, string? completeSha)
    {
        Current();
        if (!canAppend || head.CompleteSha is not null || head.Bytes >= head.Scope.Size ||
            original.Length != Math.Min(BlockBytes, head.Scope.Size - head.Bytes))
            throw new InvalidDataException("dav_original_stage_block_invalid");
        var next = head with { Bytes = head.Bytes + original.Length, CompleteSha = completeSha };
        if (completeSha is not null && (next.Bytes != head.Scope.Size || !IsHex(completeSha, 64) || HashStored(original) != completeSha))
            throw new InvalidDataException("dav_original_stage_download_unverified");
        var block = BlockPath(head.Bytes);
        var existing = files.Read(block, BlockLimit);
        if (existing is null)
        {
            var binding = BlockBinding(head.Bytes);
            var clear = new byte[binding.Length + original.Length];
            try
            {
                binding.CopyTo(clear, 0);
                original.CopyTo(clear.AsSpan(binding.Length));
                var encoded = Seal(clear);
                Current();
                files.Write(block, encoded, BlockLimit);
            }
            finally { CryptographicOperations.ZeroMemory(clear); }
        }
        else
        {
            var sealedBlock = OpenBlock(existing, head.Bytes, original.Length, out var skip);
            try
            {
                if (!CryptographicOperations.FixedTimeEquals(sealedBlock.AsSpan(skip), original))
                    throw new InvalidDataException("dav_original_stage_uncommitted_block_changed");
            }
            finally { CryptographicOperations.ZeroMemory(sealedBlock); }
        }
        StoreHead(next);
        head = next;
    }

    internal DavFileDownloadResult ConfirmComplete(string transportSha256)
    {
        Current();
        if (head.RestartingUnversioned || head.Bytes != head.Scope.Size || !IsHex(transportSha256, 64) ||
            (head.CompleteSha is not null && head.CompleteSha != transportSha256) || HashStored() != transportSha256)
            throw new InvalidDataException("dav_original_stage_download_unverified");
        if (head.CompleteSha is null)
        {
            var completed = head with { CompleteSha = transportSha256 };
            StoreHead(completed);
            head = completed;
        }
        Current();
        return new(head.Bytes, transportSha256, head.Scope.StrongETag);
    }

    internal DavFileDownloadResult? ReadVerifiedOriginal()
    {
        Current();
        return head.CompleteSha is { } sha ? ConfirmComplete(sha) : null;
    }

    internal DavFileTargetPreparation? ReadTargetPreparation()
    {
        Current();
        return head.Target;
    }

    internal string VerifiedFinalName(DavFileDownloadResult verified)
    {
        Current();
        RequireVerified(verified);
        return FinalName();
    }

    internal void RecordMatchedTarget(DavFileDownloadResult verified)
    {
        Current();
        RequireVerified(verified);
        if (head.Target is not null) throw InvalidHead();
        if (head.MatchedExisting) return;
        var matched = head with { Format = 4, MatchedExisting = true };
        StoreHead(matched);
        head = matched;
    }

    // Reserve exactly one private name before any target file creation. An
    // interrupted reservation is held, never treated as authority to retry I/O.
    internal DavFileTargetPreparation PlanTarget(DavLocalFolder destination, DavFileDownloadResult verified)
    {
        Current();
        RequireVerified(verified);
        if (head.Target is not null || head.MatchedExisting)
            throw new InvalidOperationException("dav_original_target_preparation_held");
        var target = new DavFileTargetPreparation(destination, ".magnolie-dav-" + Guid.NewGuid().ToString("N"), FinalName());
        ValidateTarget(target);
        var planned = head with { Format = 2, Target = target };
        StoreHead(planned);
        head = planned;
        return target;
    }

    internal DavFileTargetPreparation RecordPreparedTarget(DavFileTargetPreparation plan, DavLocalFolder directory,
        DeviceFileNativeDirectory.Identity file, ulong creation)
    {
        Current();
        if (head.Target != plan || plan.FileIdentity is not null) throw InvalidHead();
        var target = plan with { PrivateDirectory = directory, FileIdentity = file, FileCreation = creation };
        ValidateTarget(target);
        var prepared = head with { Target = target };
        StoreHead(prepared);
        head = prepared;
        return target;
    }

    internal DavFileTargetPreparation StartTargetPublication(DavFileTargetPreparation expected, DavFileDownloadResult verified)
    {
        Current();
        RequireVerified(verified);
        if (head.Target != expected || expected.FileIdentity is null || expected.PublicationStarted)
            throw new InvalidOperationException("dav_original_target_preparation_held");
        var target = expected with { PublicationStarted = true };
        var started = head with { Target = target };
        StoreHead(started);
        head = started;
        return target;
    }

    internal void RecordPublishedTarget(DavFileTargetPreparation expected, DeviceFileNativeDirectory.Identity observed,
        ulong creation, DavFileDownloadResult verified)
    {
        Current();
        RequireVerified(verified);
        if (head.Target != expected || !expected.PublicationStarted || expected.FileIdentity != observed ||
            expected.FileCreation != creation)
            throw new InvalidDataException("dav_original_target_readback_changed");
        if (expected.Published) return;
        var published = head with { Target = expected with { Published = true } };
        StoreHead(published);
        head = published;
    }

    // The destination is a separate, exclusive unpublished file. Its owner
    // must keep the original handle through a later no-replace publication.
    internal void CopyVerifiedToUnpublished(DavFileDownloadResult verified, Stream target)
    {
        Current();
        RequireVerified(verified);
        if (!target.CanRead || !target.CanWrite || !target.CanSeek || target.Length != 0 || target.Position != 0)
            throw new InvalidDataException("dav_original_stage_publication_source_invalid");
        if (HashStored(target: target) != verified.Sha256 || target.Length != verified.Bytes)
            throw new InvalidDataException("dav_original_stage_download_unverified");
        Current();
        target.Flush();
        target.Position = 0;
        using var digest = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        var buffer = new byte[BlockBytes];
        long length = 0;
        try
        {
            while (length < verified.Bytes)
            {
                Current();
                var read = target.Read(buffer.AsSpan(0, (int)Math.Min(buffer.Length, verified.Bytes - length)));
                if (read == 0) throw new EndOfStreamException("dav_original_destination_short_read");
                digest.AppendData(buffer.AsSpan(0, read));
                length += read;
            }
            Current();
            if (target.ReadByte() != -1 || target.Length != length ||
                !CryptographicOperations.FixedTimeEquals(digest.GetHashAndReset(), Convert.FromHexString(verified.Sha256)))
                throw new InvalidDataException("dav_original_destination_hash_changed");
            Current();
        }
        finally { CryptographicOperations.ZeroMemory(buffer); }
    }

    private string HashStored(ReadOnlySpan<byte> suffix = default, Stream? target = null)
    {
        using var digest = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        for (long offset = 0; offset < head.Bytes;)
        {
            Current();
            var count = (int)Math.Min(BlockBytes, head.Bytes - offset);
            var stored = files.Read(BlockPath(offset), BlockLimit) ?? throw InvalidHead();
            var clear = OpenBlock(stored, offset, count, out var skip);
            try
            {
                var original = clear.AsSpan(skip);
                digest.AppendData(original);
                if (target is not null)
                {
                    Current();
                    target.Write(original);
                }
            }
            finally { CryptographicOperations.ZeroMemory(clear); }
            offset += count;
        }
        digest.AppendData(suffix);
        Current();
        return Convert.ToHexString(digest.GetHashAndReset()).ToLowerInvariant();
    }

    private byte[] OpenBlock(string encoded, long offset, int count, out int skip)
    {
        var binding = BlockBinding(offset);
        skip = binding.Length;
        var clear = Unseal(encoded);
        if (clear.Length == skip + count && clear.AsSpan(0, skip).SequenceEqual(binding)) return clear;
        CryptographicOperations.ZeroMemory(clear);
        throw new InvalidDataException("dav_original_stage_block_changed");
    }

    private string BlockPath(long offset) => Path.Combine(directory, $"block-{(offset / BlockBytes).ToString(CultureInfo.InvariantCulture)}.dpapi");
    private byte[] BlockBinding(long offset) => Encoding.UTF8.GetBytes("magnolie-file-dav-block-v1\0" + head.Id + "\0" +
        scopeDigest + "\0" + offset.ToString(CultureInfo.InvariantCulture));

    private void StoreHead(Head value)
    {
        var clear = JsonSerializer.SerializeToUtf8Bytes(value, RecordFormat);
        try
        {
            var encoded = Seal(clear);
            Current();
            files.Write(headPath, encoded, HeadLimit);
        }
        finally { CryptographicOperations.ZeroMemory(clear); }
    }

    private void RequireVerified(DavFileDownloadResult verified)
    {
        if (head.CompleteSha is null || verified.Bytes != head.Bytes || verified.Sha256 != head.CompleteSha ||
            verified.StrongETag != head.Scope.StrongETag)
            throw new InvalidDataException("dav_original_stage_publication_source_invalid");
    }

    private string FinalName() => DeviceFileNativeDirectory.ReceiveLeaf(
        Uri.UnescapeDataString(new Uri(head.Scope.Href).AbsolutePath.Split('/')[^1]));

    private void ValidateTarget(DavFileTargetPreparation target)
    {
        const string prefix = ".magnolie-dav-";
        if (head.CompleteSha is null || target.FinalName != FinalName() || target.Destination is null ||
            target.PrivateName is null || !target.PrivateName.StartsWith(prefix, StringComparison.Ordinal) ||
            !IsHex(target.PrivateName[prefix.Length..], 32))
            throw InvalidHead();
        static void ValidateFolder(DavLocalFolder folder)
        {
            _ = DeviceFileNativeDirectory.NtDirectoryName(folder.Path);
            if (folder.CreationFileTime == 0 || folder.Identity is null ||
                (folder.Identity.FileIdLow == 0 && folder.Identity.FileIdHigh == 0) ||
                folder.VolumePath is null || !folder.VolumePath.StartsWith(@"\\?\Volume{", StringComparison.Ordinal))
                throw InvalidHead();
        }
        ValidateFolder(target.Destination);
        if (target.Published && !target.PublicationStarted) throw InvalidHead();
        if (target.PrivateDirectory is null && target.FileIdentity is null && target.FileCreation is null)
        {
            if (target.PublicationStarted) throw InvalidHead();
            return;
        }
        if (target.PrivateDirectory is not { } directory || target.FileIdentity is not { } file ||
            target.FileCreation is null or 0 || (file.FileIdLow == 0 && file.FileIdHigh == 0))
            throw InvalidHead();
        ValidateFolder(directory);
        if (file.VolumeSerial != target.Destination.Identity.VolumeSerial || directory.Identity.VolumeSerial != file.VolumeSerial ||
            directory.Identity == target.Destination.Identity ||
            !directory.VolumePath.Equals(target.Destination.VolumePath.TrimEnd('\\') + "\\" + target.PrivateName, StringComparison.OrdinalIgnoreCase))
            throw InvalidHead();
    }

    private string Seal(byte[] clear)
    {
        var cipher = protector.Protect(clear);
        try
        {
            if (cipher.Length == 0 || cipher.AsSpan().SequenceEqual(clear))
                throw new CryptographicException("dav_original_stage_unprotected");
            return Convert.ToBase64String(cipher);
        }
        finally { CryptographicOperations.ZeroMemory(cipher); }
    }

    private byte[] Unseal(string encoded)
    {
        var cipher = Convert.FromBase64String(encoded);
        try { return protector.Unprotect(cipher); }
        finally { CryptographicOperations.ZeroMemory(cipher); }
    }

    private int ReadAt(long position, Span<byte> destination)
    {
        Current();
        if (destination.Length == 0 || position >= head.Bytes) return 0;
        var offset = position - position % BlockBytes;
        var count = (int)Math.Min(BlockBytes, head.Bytes - offset);
        var stored = files.Read(BlockPath(offset), BlockLimit) ?? throw InvalidHead();
        var clear = OpenBlock(stored, offset, count, out var skip);
        try
        {
            var within = (int)(position - offset);
            var length = Math.Min(destination.Length, count - within);
            clear.AsSpan(skip + within, length).CopyTo(destination);
            return length;
        }
        finally { CryptographicOperations.ZeroMemory(clear); }
    }

    private void Current()
    {
        ObjectDisposedException.ThrowIf(ownership.SafeFileHandle.IsClosed, this);
        requireCurrent();
        AtomicStore.RejectReparseDirectories(directory);
    }

    private static bool IsHex(string? value, int length) => value?.Length == length && value.All(char.IsAsciiHexDigitLower);
    private static bool IsStrongETag(string value) =>
        System.Net.Http.Headers.EntityTagHeaderValue.TryParse(value, out var tag) && !tag.IsWeak && tag.Tag != "*" && tag.ToString() == value;
    private static InvalidDataException InvalidHead() => new("dav_original_stage_head_invalid");

    public void Dispose() => ownership.Dispose();

    // The transport can replay the durable prefix and append. The last block
    // stays in memory until the transport has checked EOF and its full SHA.
    internal sealed class StageStream(DavFileDownloadStage stage) : Stream
    {
        private readonly byte[] pending = new byte[BlockBytes];
        private long position;
        private int pendingBytes;
        private bool disposed;

        public override bool CanRead => !disposed;
        public override bool CanSeek => !disposed;
        public override bool CanWrite => !disposed;
        public override long Length => stage.DurableBytes + pendingBytes;
        public override long Position
        {
            get => position;
            set
            {
                ObjectDisposedException.ThrowIf(disposed, this);
                if (pendingBytes != 0 || value < 0 || value > stage.DurableBytes) throw new ArgumentOutOfRangeException(nameof(value));
                position = value;
            }
        }

        public override long Seek(long offset, SeekOrigin origin)
        {
            Position = origin switch
            {
                SeekOrigin.Begin => offset,
                SeekOrigin.Current => checked(position + offset),
                SeekOrigin.End => checked(Length + offset),
                _ => throw new ArgumentOutOfRangeException(nameof(origin))
            };
            return position;
        }

        public override int Read(byte[] buffer, int offset, int count) => Read(buffer.AsSpan(offset, count));
        public override int Read(Span<byte> buffer)
        {
            ObjectDisposedException.ThrowIf(disposed, this);
            var read = stage.ReadAt(position, buffer);
            position += read;
            return read;
        }

        public override ValueTask<int> ReadAsync(Memory<byte> buffer, CancellationToken cancellationToken = default)
        {
            cancellationToken.ThrowIfCancellationRequested();
            return ValueTask.FromResult(Read(buffer.Span));
        }

        public override void Write(byte[] buffer, int offset, int count) => Write(buffer.AsSpan(offset, count));
        public override void Write(ReadOnlySpan<byte> buffer)
        {
            ObjectDisposedException.ThrowIf(disposed, this);
            stage.Current();
            if (position != Length || pendingBytes == BlockBytes || buffer.Length > stage.head.Scope.Size - position)
                throw new InvalidDataException("dav_original_stage_invalid_write");
            while (!buffer.IsEmpty)
            {
                var take = Math.Min(BlockBytes - pendingBytes, buffer.Length);
                buffer[..take].CopyTo(pending.AsSpan(pendingBytes));
                buffer = buffer[take..];
                position += take;
                pendingBytes += take;
                if (pendingBytes == BlockBytes && position < stage.head.Scope.Size)
                {
                    stage.Append(pending);
                    CryptographicOperations.ZeroMemory(pending);
                    pendingBytes = 0;
                }
            }
        }

        public override ValueTask WriteAsync(ReadOnlyMemory<byte> buffer, CancellationToken cancellationToken = default)
        {
            cancellationToken.ThrowIfCancellationRequested();
            Write(buffer.Span);
            return ValueTask.CompletedTask;
        }

        public override void SetLength(long value) => throw new NotSupportedException();
        public override void Flush() => stage.Current();
        public override Task FlushAsync(CancellationToken cancellationToken)
        {
            cancellationToken.ThrowIfCancellationRequested();
            Flush();
            return Task.CompletedTask;
        }

        internal DavFileDownloadResult Finish(DavFileDownloadResult verified)
        {
            ObjectDisposedException.ThrowIf(disposed, this);
            if (verified.Bytes != stage.head.Scope.Size || Length != verified.Bytes ||
                stage.head.Scope.StrongETag is { } tag && tag != verified.StrongETag)
                throw new InvalidDataException("dav_original_stage_download_unverified");
            if (pendingBytes == 0) return stage.ConfirmComplete(verified.Sha256);
            stage.Append(pending.AsSpan(0, pendingBytes), verified.Sha256);
            CryptographicOperations.ZeroMemory(pending);
            pendingBytes = 0;
            stage.Current();
            return verified with { StrongETag = stage.head.Scope.StrongETag };
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing) CryptographicOperations.ZeroMemory(pending);
            disposed = true;
            base.Dispose(disposing);
        }
    }
}
