using System.Runtime.Versioning;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace MagnolieOrganizer.Windows;

internal sealed record NativePhotoEndBook(string Version, Func<bool> IsCurrent, Func<NativeMediaBookReceipt.ReopenLease?> Open);

// A local writer receipt only. Reading it does not grant READ, SEND or END and never restores an actor owner.
internal static class NativeMediaBookReceipt
{
    internal const string Leaf = "book.dpapi";
    private const int Limit = 16 * 1024;
    private static readonly byte[] Entropy = "Magnolie/windows/media-writer-receipt/v1"u8.ToArray();
    private sealed record Receipt(int Version, string Binding, NativeBookSaveState Saved, NativeMediaBookFiles Files, string CipherHash);

    [SupportedOSPlatform("windows")]
    internal static void Record(string primary, NativeMediaBookFiles files, NativeBookSaveState saved, string cipher)
    {
        var receipt = new Receipt(1, Binding(primary), saved, files, BaumSyncSnapshot.Hash(cipher));
        if (saved.Sequence <= 0 || files.Primary == files.Backup || !EncryptionService.IsEncrypted(cipher))
            throw new InvalidDataException("media_book_writer_commit_required");
        using var main = Open(primary);
        using var backup = Open(AtomicStore.BackupPath(primary));
        Verify(receipt, main, backup);
        using var directory = DirectoryFor(primary).Open(create: true) ??
            throw new IOException("media_book_writer_receipt_unavailable");
        byte[] plain = JsonSerializer.SerializeToUtf8Bytes(receipt);
        try
        {
            var blob = ProtectedData.Protect(plain, Entropy, DataProtectionScope.CurrentUser);
            directory.Write(Leaf, Convert.ToBase64String(blob), Limit);
        }
        finally { CryptographicOperations.ZeroMemory(plain); }
    }

    // Metadata for a passive UI choice. Only OpenConfirmed compares the files
    // and decrypted book and can return a held lease.
    [SupportedOSPlatform("windows")]
    internal static string? PendingBookVersion(string path) =>
        Read(path) is { } receipt ? NativeMediaBookPermit.VersionOf(receipt.Saved) : null;

    [SupportedOSPlatform("windows")]
    private static Receipt? Read(string path)
    {
        using var directory = DirectoryFor(path).Open();
        var protectedReceipt = directory?.Read(Leaf, Limit);
        if (protectedReceipt is null) return null;
        var plain = ProtectedData.Unprotect(Convert.FromBase64String(protectedReceipt), Entropy, DataProtectionScope.CurrentUser);
        try
        {
            var receipt = JsonSerializer.Deserialize<Receipt>(plain);
            if (receipt is null || receipt.Version != 1 || receipt.Binding != Binding(path) ||
                receipt.Saved is not { Sequence: > 0 } || receipt.Files is null || receipt.Files.Primary == receipt.Files.Backup)
                throw new InvalidDataException("media_book_writer_receipt_invalid");
            return receipt;
        }
        finally { CryptographicOperations.ZeroMemory(plain); }
    }

    internal sealed class ReopenLease : IDisposable
    {
        private readonly FileStream primary, backup;
        private readonly EncryptionService encryption;
        private readonly EncryptionSession session;
        private readonly string version;
        private readonly Func<bool>? profileCurrent;
        private int disposed;

        private ReopenLease(FileStream primary, FileStream backup, EncryptionService encryption, EncryptionSession session, string version,
            Func<bool>? profileCurrent)
        {
            this.primary = primary; this.backup = backup; this.encryption = encryption; this.session = session; this.version = version;
            this.profileCurrent = profileCurrent;
        }

        internal void Require(string expectedVersion)
        {
            if (Volatile.Read(ref disposed) != 0 || version != expectedVersion || !ReferenceEquals(encryption.Session, session) ||
                profileCurrent?.Invoke() == false)
                throw new InvalidDataException("media_book_writer_lease_changed");
        }

        [SupportedOSPlatform("windows")]
        internal static ReopenLease? OpenConfirmed(string path, EncryptionService encryption, string expectedVersion,
            string? expectedPlainText = null, Func<bool>? profileCurrent = null)
        {
            var session = encryption.Session;
            if (session is null || !DeviceFileControl.Hash(expectedVersion)) return null;
            FileStream? main = Open(path);
            FileStream? backup = null;
            try
            {
                backup = Open(AtomicStore.BackupPath(path));
                var receipt = Read(path);
                if (receipt is null || NativeMediaBookPermit.VersionOf(receipt.Saved) != expectedVersion) return null;
                Verify(receipt, main, backup);
                main.Position = 0;
                using var reader = new StreamReader(main, new UTF8Encoding(false, true), detectEncodingFromByteOrderMarks: false, leaveOpen: true);
                var text = encryption.DecryptDataWithSession(reader.ReadToEnd());
                if (BaumSyncSnapshot.Hash(text) != receipt.Saved.Sha256 || expectedPlainText is not null && text != expectedPlainText)
                    throw new InvalidDataException("media_book_writer_cleartext_changed");
                var lease = new ReopenLease(main, backup, encryption, session, expectedVersion, profileCurrent);
                lease.Require(expectedVersion);
                main = backup = null;
                return lease;
            }
            finally
            {
                backup?.Dispose();
                main?.Dispose();
            }
        }

        public void Dispose()
        {
            if (Interlocked.Exchange(ref disposed, 1) != 0) return;
            try { backup.Dispose(); }
            finally { primary.Dispose(); }
        }
    }

    private static ContactSourcePrivateFiles DirectoryFor(string primary) =>
        new(Path.Combine(Path.GetDirectoryName(Path.GetFullPath(primary))!, "media-book-writer"),
            layout: ContactSourcePrivateFiles.Layout.MediaBookReceipt);

    private static string Binding(string primary) => BaumSyncSnapshot.Hash(Path.GetFullPath(primary).ToUpperInvariant());

    private static FileStream Open(string path)
    {
        AtomicStore.RejectReparseDirectories(Path.GetDirectoryName(Path.GetFullPath(path))!);
        AtomicStore.RejectReparsePoint(path);
        return new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.Read);
    }

    private static void Verify(Receipt receipt, FileStream main, FileStream backup)
    {
        if (WindowsBookFileIdentity.Read(main.SafeFileHandle) != receipt.Files.Primary ||
            WindowsBookFileIdentity.Read(backup.SafeFileHandle) != receipt.Files.Backup ||
            main.Length > AtomicStore.MaxDataBytes || backup.Length != main.Length ||
            Convert.ToHexString(SHA256.HashData(main)).ToLowerInvariant() != receipt.CipherHash ||
            Convert.ToHexString(SHA256.HashData(backup)).ToLowerInvariant() != receipt.CipherHash)
            throw new InvalidDataException("media_book_writer_files_changed");
    }
}
