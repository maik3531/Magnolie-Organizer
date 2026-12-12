using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Serialization;

namespace MagnolieOrganizer.Windows;

// A durable end-name reservation independent of a version's private stage.
internal sealed class DavFileDownloadNameReservation : IDisposable
{
    private const int Limit = 64 * 1024;
    private static readonly JsonSerializerOptions RecordFormat = new() { UnmappedMemberHandling = JsonUnmappedMemberHandling.Disallow };
    private sealed record Reservation(int Format, DavFileDownloadStageScope Scope, string? StageId);
    private readonly FileStream owner;
    private readonly string head;
    private readonly string publicationIntent;
    private readonly Reservation expected;
    private readonly ISecretProtector protector;
    private readonly Action requireCurrent;
    private readonly AtomicStore store = new();
    private bool bound;

    internal DavFileDownloadNameReservation(string privateRoot, DavFileDownloadStageScope scope, string? stageId,
        ISecretProtector protector, Action requireCurrent)
    {
        DavFileDownloadStage.RequireValidScope(stageId, scope);
        requireCurrent();
        this.protector = protector;
        this.requireCurrent = requireCurrent;
        expected = new(1, scope, stageId);
        privateRoot = Path.GetFullPath(privateRoot);
        if (!Directory.Exists(privateRoot)) throw new DirectoryNotFoundException(privateRoot);
        AtomicStore.RejectReparseDirectories(privateRoot);
        var uri = new Uri(scope.Href);
        var leaf = DeviceFileNativeDirectory.ReceiveLeaf(Uri.UnescapeDataString(uri.Segments[^1]));
        var binding = JsonSerializer.SerializeToUtf8Bytes(new { scope.Account, scope.Grant, scope.Direction, Name = leaf.ToUpperInvariant() });
        var name = Convert.ToHexString(SHA256.HashData(binding)).ToLowerInvariant();
        var directory = Path.Combine(privateRoot, "name-" + name);
        Directory.CreateDirectory(directory);
        AtomicStore.RejectReparseDirectories(directory);
        var ownerPath = Path.Combine(directory, "owner");
        head = Path.Combine(directory, "head.dpapi");
        publicationIntent = Path.Combine(directory, "publication");
        if (File.Exists(ownerPath)) AtomicStore.RejectReparsePoint(ownerPath);
        owner = new FileStream(ownerPath, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);

        try
        {
            if (store.Read(head, Limit) is { } stored)
            {
                if (!File.Exists(publicationIntent)) throw Held();
                AtomicStore.RejectReparsePoint(publicationIntent);
                var sealedBytes = Convert.FromBase64String(stored);
                byte[]? clear = null;
                try
                {
                    clear = protector.Unprotect(sealedBytes);
                    if (JsonSerializer.Deserialize<Reservation>(clear, RecordFormat) != expected) throw Held();
                    bound = true;
                }
                finally
                {
                    CryptographicOperations.ZeroMemory(sealedBytes);
                    if (clear is not null) CryptographicOperations.ZeroMemory(clear);
                }
            }
            else if (Directory.EnumerateFileSystemEntries(directory).Any(path => path != ownerPath))
                throw Held();
            requireCurrent();
        }
        catch { owner.Dispose(); throw; }
    }

    // Taking the lock to verify a download does not bind a stale listing or transient failure.
    // Once publication can begin, an interrupted or missing head must hold the name.
    internal void BindForPublication()
    {
        requireCurrent();
        if (bound) return;
        var clear = JsonSerializer.SerializeToUtf8Bytes(expected, RecordFormat);
        byte[]? sealedBytes = null;
        try
        {
            sealedBytes = protector.Protect(clear);
            if (sealedBytes.Length == 0 || sealedBytes.AsSpan().SequenceEqual(clear))
                throw new CryptographicException("dav_original_download_name_unprotected");
            requireCurrent();
            using (var marker = new FileStream(publicationIntent, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            {
                marker.WriteByte(1);
                marker.Flush(true);
            }
            store.Write(head, Convert.ToBase64String(sealedBytes), Limit);
            bound = true;
            requireCurrent();
        }
        finally
        {
            CryptographicOperations.ZeroMemory(clear);
            if (sealedBytes is not null) CryptographicOperations.ZeroMemory(sealedBytes);
        }
    }

    private static InvalidDataException Held() => new("dav_original_download_name_held");

    public void Dispose() => owner.Dispose();
}
