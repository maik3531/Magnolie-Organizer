using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace MagnolieOrganizer.Windows;

internal enum DavFileDirection { PhotoUpload, PhotoDownload, VideoUpload, VideoDownload }

internal sealed record DavLocalFolder(string Path, string VolumePath, DeviceFileNativeDirectory.Identity Identity, ulong CreationFileTime)
{
    internal static DavLocalFolder Select(DavFileDirection direction, string nativeSelectedPath)
    {
        using var directory = Open(direction, nativeSelectedPath);
        var (identity, creation) = directory.CurrentDirectoryWitness();
        return new(directory.NativePath, directory.VolumePath, identity, creation);
    }

    internal DeviceFileNativeDirectory OpenCurrent(DavFileDirection direction)
    {
        var directory = Open(direction, Path);
        try
        {
            if (directory.CurrentDirectoryWitness() != (Identity, CreationFileTime) ||
                !string.Equals(directory.VolumePath, VolumePath, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("dav_original_local_folder_changed");
            return directory;
        }
        catch { directory.Dispose(); throw; }
    }

    private static DeviceFileNativeDirectory Open(DavFileDirection direction, string path) => direction switch
    {
        DavFileDirection.PhotoUpload or DavFileDirection.VideoUpload => DeviceFileNativeDirectory.OpenExisting(path),
        DavFileDirection.PhotoDownload or DavFileDirection.VideoDownload => DeviceFileNativeDirectory.OpenExistingForReceive(path),
        _ => throw new ArgumentOutOfRangeException(nameof(direction))
    };
}

internal sealed record DavFileFolderGrant(string Id, string Revision, IReadOnlyList<string> Remote, DavLocalFolder Local, bool ApplyDeletions);
internal sealed record DavFileFolderStatus(DavFileFolderGrant? Grant, bool Unavailable);

internal sealed class DavFileFolderStore(NextcloudMailboxSettingsStore account, string directory, ISecretProtector protector)
{
    private const int MaximumRecordBytes = 256 * 1024;
    private static readonly JsonSerializerOptions RecordFormat = new() { UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow };
    private sealed record StoredGrant(int Format, string Account, DavFileDirection Direction, DavFileFolderGrant? Grant);

    internal DavFileFolderStore(NextcloudMailboxSettingsStore account, string directory) :
        this(account, directory, new DpapiCurrentUserProtector()) { }

    internal DavFileFolderGrant? Read(DavFileDirection direction, string? revision = null) =>
        account.WithDavFileAccount(revision, identity => Read(identity, direction));

    internal IReadOnlyDictionary<DavFileDirection, DavFileFolderStatus> ReadAll(string revision) =>
        account.WithDavFileAccount(revision, identity => Enum.GetValues<DavFileDirection>()
            .ToDictionary(direction => direction, direction => ReadStatus(identity, direction)));

    // expectedGrantRevision is null only for an empty direction. A change to
    // deletion consent invalidates earlier pending selections and revocations.
    internal DavFileFolderGrant Save(string revision, DavFileDirection direction, string? expectedGrantRevision,
        IReadOnlyList<string> remote, DavLocalFolder local) =>
        account.WithDavFileAccount(revision, identity =>
        {
            var prior = RequireExpected(identity, direction, expectedGrantRevision);
            var record = new DavFileFolderGrant(Guid.NewGuid().ToString("N"), Guid.NewGuid().ToString("N"), remote.ToArray(), local, false);
            Validate(record);
            if (prior is not null && prior.Remote.SequenceEqual(record.Remote) && prior.Local == record.Local) return prior;
            Write(identity, direction, record);
            return record;
        });

    internal DavFileFolderGrant SetDeletions(string revision, DavFileDirection direction, string expectedGrantRevision, bool applyDeletions) =>
        account.WithDavFileAccount(revision, identity =>
        {
            var prior = RequireExpected(identity, direction, expectedGrantRevision)
                ?? throw new InvalidOperationException("dav_original_folder_grant_changed");
            if (prior.ApplyDeletions == applyDeletions) return prior;
            var updated = prior with { Revision = Guid.NewGuid().ToString("N"), ApplyDeletions = applyDeletions };
            Write(identity, direction, updated);
            return updated;
        });

    internal void Revoke(string revision, DavFileDirection direction, string expectedGrantRevision) =>
        account.WithDavFileAccount(revision, identity =>
        {
            RequireExpected(identity, direction, expectedGrantRevision);
            Write(identity, direction, null);
            return true;
        });

    private DavFileFolderGrant? RequireExpected(string accountId, DavFileDirection direction, string? expectedGrantRevision)
    {
        var grant = Read(accountId, direction);
        if (grant?.Revision != expectedGrantRevision) throw new InvalidOperationException("dav_original_folder_grant_changed");
        return grant;
    }

    private DavFileFolderStatus ReadStatus(string accountId, DavFileDirection direction)
    {
        try { return new(Read(accountId, direction), false); }
        catch (Exception error) when (error is InvalidDataException or IOException or UnauthorizedAccessException or
            CryptographicException or JsonException or FormatException)
        { return new(null, true); }
    }

    private DavFileFolderGrant? Read(string accountId, DavFileDirection direction)
    {
        var encoded = new AtomicStore().Read(GrantPath(direction), MaximumRecordBytes);
        if (encoded is null) return null;
        var protectedBytes = Convert.FromBase64String(encoded);
        byte[]? plain = null;
        try
        {
            plain = protector.Unprotect(protectedBytes);
            var record = JsonSerializer.Deserialize<StoredGrant>(plain, RecordFormat);
            if (record is null || record.Format != 1 || record.Direction != direction || !IsId(record.Account, 64))
                throw new InvalidDataException("dav_original_folder_grant_invalid");
            if (record.Grant is { } grant) Validate(grant);
            return record.Account == accountId ? record.Grant : null;
        }
        finally
        {
            CryptographicOperations.ZeroMemory(protectedBytes);
            if (plain is not null) CryptographicOperations.ZeroMemory(plain);
        }
    }

    private void Write(string accountId, DavFileDirection direction, DavFileFolderGrant? grant)
    {
        var plain = JsonSerializer.SerializeToUtf8Bytes(new StoredGrant(1, accountId, direction, grant), RecordFormat);
        byte[]? protectedBytes = null;
        try
        {
            protectedBytes = protector.Protect(plain);
            if (protectedBytes.Length == 0 || protectedBytes.AsSpan().SequenceEqual(plain))
                throw new CryptographicException("dav_original_folder_grant_unprotected");
            new AtomicStore().Write(GrantPath(direction), Convert.ToBase64String(protectedBytes), MaximumRecordBytes);
        }
        finally
        {
            CryptographicOperations.ZeroMemory(plain);
            if (protectedBytes is not null) CryptographicOperations.ZeroMemory(protectedBytes);
        }
    }

    private string GrantPath(DavFileDirection direction)
    {
        if (!Enum.IsDefined(direction)) throw new ArgumentOutOfRangeException(nameof(direction));
        return Path.Combine(directory, direction + ".dpapi");
    }

    private static void Validate(DavFileFolderGrant grant)
    {
        if (!IsId(grant.Id, 32) || !IsId(grant.Revision, 32) || grant.Remote is null || grant.Local is not { Identity: { } identity } local ||
            local.CreationFileTime == 0 || (identity.FileIdLow == 0 && identity.FileIdHigh == 0) ||
            local.VolumePath is not { Length: > 11 and <= 16048 } || !local.VolumePath.StartsWith(@"\\?\Volume{", StringComparison.Ordinal) ||
            local.VolumePath.Any(char.IsControl))
            throw new InvalidDataException("dav_original_folder_grant_invalid");
        _ = DeviceFileNativeDirectory.NtDirectoryName(local.Path);
        _ = EncodeRemote(grant.Remote);
    }

    private static bool IsId(string? value, int length) =>
        value?.Length == length && value.All(char.IsAsciiHexDigitLower);

    internal static string EncodeRemote(IReadOnlyList<string> components)
    {
        const int pathLimit = 4096;
        if (components.Count > 32 || components.Any(name => name is null || name.Length is 0 or > pathLimit ||
                name is "." or ".." || name.StartsWith(".magnolie-upload-", StringComparison.Ordinal) ||
                name.IndexOfAny(['/', '\\']) >= 0 || name.Any(char.IsControl) ||
                Encoding.UTF8.GetString(Encoding.UTF8.GetBytes(name)) != name))
            throw new InvalidDataException("invalid_file_folder");
        var relative = string.Join("/", components.Select(Uri.EscapeDataString));
        if (relative.Length > pathLimit) throw new InvalidDataException("invalid_file_folder");
        return relative;
    }
}
