using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using Microsoft.Win32.SafeHandles;

namespace MagnolieOrganizer.Windows;

internal sealed partial class DeviceFileNativeDirectory
{
    // Native receiver ownership must be established by the caller before these
    // primitives are used. A path/name or a successful create is not a grant.
    internal DeviceFileNativeDirectory CreateChild(string nativeName)
    {
        var name = ReceiveLeaf(nativeName);
        return WithHandle(parent =>
        {
            RequireReceive();
            return new DeviceFileNativeDirectory(OpenRelative(parent, name, ReadDirectoryAccess | 6,
                ShareDirectory, CreateOnly, DirectorySynchronousNoReparse), true);
        });
    }

    internal DeviceFileNativeStagedFile CreateStagedFile(string nativeName)
    {
        var name = ReceiveLeaf(nativeName);
        return WithHandle(parent =>
        {
            RequireReceive();
            // GENERIC_READ | GENERIC_WRITE | DELETE | SYNCHRONIZE. No shared
            // WRITE/DELETE: other handles cannot edit, link or replace this file.
            return new DeviceFileNativeStagedFile(this, OpenRelative(parent, name, 0xc0110000,
                ShareRead, CreateOnly, FileSynchronousNoReparse));
        });
    }

    internal DeviceFileNativeDirectory OpenOriginalChild(string nativeName, Identity expected)
    {
        var name = ReceiveLeaf(nativeName);
        return WithHandle(parent =>
        {
            RequireReceive();
            var child = new DeviceFileNativeDirectory(OpenRelative(parent, name, ReadDirectoryAccess | 6,
                ShareDirectory, OpenOnly, DirectorySynchronousNoReparse), true);
            try
            {
                if (child.CurrentIdentity() != expected) throw DeviceFileControl.Error("file_destination_original_stage_required");
                return child;
            }
            catch { child.Dispose(); throw; }
        });
    }

    internal DeviceFileNativeStagedFile OpenOriginalStagedFile(string nativeName, Identity expected, long size, string prefixSha256)
    {
        var name = ReceiveLeaf(nativeName);
        return WithHandle(parent =>
        {
            RequireReceive();
            return new DeviceFileNativeStagedFile(this, OpenRelative(parent, name, 0xc0110000,
                ShareRead, OpenOnly, FileSynchronousNoReparse), expected, size, prefixSha256);
        });
    }

    internal Identity FileIdentityAt(string nativeName)
    {
        var name = ReceiveLeaf(nativeName);
        return WithHandle(parent =>
        {
            // Verification only. Sharing permits the already-held source
            // handle; that original handle still forbids all other mutation.
            using var file = OpenRelative(parent, name, 0x80100080, 7, OpenOnly, FileSynchronousNoReparse);
            return DeviceFileNativeStagedFile.ReadFile(file).Identity;
        });
    }

    internal Identity? ExistingFileIdentity(string nativeName)
    {
        try { return FileIdentityAt(nativeName); }
        catch (IOException error) when (error.InnerException is Win32Exception { NativeErrorCode: 2 }) { return null; }
    }

    internal sealed record ManagedObservation(Identity Identity, long Size, string Sha256);

    internal ManagedObservation? ObserveManagedFile(string nativeName, Action ensureNative)
    {
        var name = ReceiveLeaf(nativeName);
        try
        {
            return WithHandle<ManagedObservation?>(parent =>
            {
                ensureNative();
                // Read only, with no WRITE/DELETE sharing while observing the
                // actual original leaf. Never hash a path reopened by name later.
                using var file = OpenRelative(parent, name, 0x80100080, ShareRead, OpenOnly, FileSynchronousNoReparse);
                var before = DeviceFileNativeStagedFile.ReadFile(file);
                using var digest = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
                var buffer = new byte[DeviceFileManifest.ChunkBytes]; long offset = 0;
                try
                {
                    while (offset < before.Size)
                    {
                        ensureNative();
                        var count = RandomAccess.Read(file, buffer.AsSpan(0, (int)Math.Min(buffer.Length, before.Size - offset)), offset);
                        if (count == 0) throw DeviceFileControl.Error("file_destination_observation_short_read");
                        digest.AppendData(buffer.AsSpan(0, count)); offset += count;
                    }
                    ensureNative();
                    if (DeviceFileNativeStagedFile.ReadFile(file) != before) throw DeviceFileControl.Error("file_destination_observation_changed");
                    return new(before.Identity, before.Size, Convert.ToHexString(digest.GetHashAndReset()).ToLowerInvariant());
                }
                finally { CryptographicOperations.ZeroMemory(buffer); }
            });
        }
        catch (IOException error) when (error.InnerException is Win32Exception { NativeErrorCode: 2 }) { ensureNative(); return null; }
    }

    internal sealed class DeviceFileNativeStagedFile : IDisposable
    {
        private readonly DeviceFileNativeDirectory originalParent;
        private readonly SafeFileHandle file;
        private readonly object fileGate = new();
        private readonly Identity originalIdentity;
        private readonly IncrementalHash prefix = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        private long written;
        private bool closed, published;
        internal sealed record Observation(Identity Identity, long Size);

        internal DeviceFileNativeStagedFile(DeviceFileNativeDirectory parent, SafeFileHandle file,
            Identity? expectedIdentity = null, long expectedSize = 0, string? expectedPrefix = null)
        {
            originalParent = parent; this.file = file;
            try
            {
                var observed = ReadFile(file); originalIdentity = observed.Identity;
                if (expectedIdentity is null)
                {
                    if (observed.Size != 0) throw DeviceFileControl.Error("file_destination_new_stage_not_empty");
                }
                else
                {
                    if (observed.Identity != expectedIdentity || observed.Size != expectedSize || expectedSize < 0 || expectedSize > DeviceFileManifest.MaxFileBytes ||
                        !DeviceFileControl.Hash(expectedPrefix)) throw DeviceFileControl.Error("file_destination_original_checkpoint_required");
                    written = expectedSize;
                    var buffer = new byte[DeviceFileManifest.ChunkBytes]; long position = 0;
                    try
                    {
                        while (position < written)
                        {
                            var count = RandomAccess.Read(file, buffer.AsSpan(0, (int)Math.Min(buffer.Length, written - position)), position);
                            if (count == 0) throw DeviceFileControl.Error("file_destination_stage_short_read");
                            prefix.AppendData(buffer.AsSpan(0, count)); position += count;
                        }
                    }
                    finally { CryptographicOperations.ZeroMemory(buffer); }
                    if (Convert.ToHexString(prefix.GetCurrentHash()).ToLowerInvariant() != expectedPrefix)
                        throw DeviceFileControl.Error("file_destination_original_checkpoint_changed");
                    Current();
                }
            }
            catch { prefix.Dispose(); file.Dispose(); throw; }
        }

        private void Current()
        {
            ObjectDisposedException.ThrowIf(closed, this);
            _ = originalParent.CurrentIdentity();
            var value = ReadFile(file);
            if (value.Identity != originalIdentity || value.Size != written)
                throw DeviceFileControl.Error("file_destination_stage_changed");
        }

        internal Observation Observe()
        {
            lock (fileGate) { Current(); return ReadFile(file); }
        }

        internal ulong CurrentCreationFileTime()
        {
            lock (fileGate) { Current(); return ReadCollectionCreation(file); }
        }

        internal (long Size, string Sha256) DurableCheckpoint()
        {
            lock (fileGate)
            {
                Current();
                if (!FlushFileBuffers(file)) throw NativeFailure("file_destination_stage_flush_failed");
                Current(); return (written, Convert.ToHexString(prefix.GetCurrentHash()).ToLowerInvariant());
            }
        }

        internal byte[] ReadExact(long offset, int count)
        {
            lock (fileGate)
            {
                Current();
                if (offset < 0 || count < 0 || count > DeviceFileManifest.ChunkBytes || offset > written - count)
                    throw DeviceFileControl.Error("file_destination_stage_read_invalid");
                var result = new byte[count]; var read = 0;
                try
                {
                    while (read < count)
                    {
                        var amount = RandomAccess.Read(file, result.AsSpan(read), offset + read);
                        if (amount == 0) throw DeviceFileControl.Error("file_destination_stage_short_read"); read += amount;
                    }
                    Current(); return result;
                }
                catch { CryptographicOperations.ZeroMemory(result); throw; }
            }
        }

        internal void WriteChunk(long offset, ReadOnlySpan<byte> bytes)
        {
            lock (fileGate)
            {
                Current();
                if (published || offset != written || bytes.Length is < 1 or > DeviceFileManifest.ChunkBytes ||
                    offset > DeviceFileManifest.MaxFileBytes - bytes.Length)
                    throw DeviceFileControl.Error("file_destination_stage_chunk_invalid");
                RandomAccess.Write(file, bytes, offset);
                written += bytes.Length;
                Current();
                prefix.AppendData(bytes);
            }
        }

        // Hash the actual held file, not a sender-supplied digest or an earlier
        // in-memory buffer. Caller's durable prepared-history record must exist
        // BEFORE Publish; an uncertain successful rename is never rolled back.
        internal Observation Publish(DeviceFileNativeDirectory destination, string nativeName,
            long expectedSize, string expectedSha256, Action ensureNative)
        {
            var name = ReceiveLeaf(nativeName);
            if (ensureNative is null || expectedSize is < 0 or > DeviceFileManifest.MaxFileBytes ||
                string.IsNullOrEmpty(expectedSha256) || expectedSha256.Length != 64 || expectedSha256.Any(c => !char.IsAsciiHexDigitLower(c)))
                throw DeviceFileControl.Error("file_destination_publication_invalid");
            lock (fileGate)
            {
                Current();
                if (published || written != expectedSize) throw DeviceFileControl.Error("file_destination_stage_not_complete");
                ensureNative();
                if (!FlushFileBuffers(file)) throw NativeFailure("file_destination_stage_flush_failed");
                using var digest = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
                var buffer = new byte[DeviceFileManifest.ChunkBytes]; long position = 0;
                try
                {
                    while (position < written)
                    {
                        ensureNative(); Current();
                        var count = RandomAccess.Read(file, buffer.AsSpan(0, (int)Math.Min(buffer.Length, written - position)), position);
                        if (count == 0) throw DeviceFileControl.Error("file_destination_stage_short_read");
                        digest.AppendData(buffer.AsSpan(0, count)); position += count;
                    }
                }
                finally { CryptographicOperations.ZeroMemory(buffer); }
                if (Convert.ToHexString(digest.GetHashAndReset()).ToLowerInvariant() != expectedSha256)
                    throw DeviceFileControl.Error("file_destination_stage_hash_changed");
                Current(); ensureNative();
                return destination.WithHandle(parent =>
                {
                    destination.RequireReceive(); Current(); ensureNative();
                    if (destination.OriginalIdentity.VolumeSerial != originalIdentity.VolumeSerial)
                        throw DeviceFileControl.Error("file_destination_same_volume_required");
                    RenameNoReplace(file, parent, name);
                    published = true; // Preserve the file after any later failure.
                    ensureNative();
                    if (!FlushFileBuffers(file)) throw NativeFailure("file_destination_publication_flush_failed");
                    Current();
                    if (destination.FileIdentityAt(name) != originalIdentity)
                        throw DeviceFileControl.Error("file_destination_publication_readback_failed");
                    ensureNative(); return ReadFile(file);
                });
            }
        }

        // Only the trash lifecycle calls this after its durable purge_prepared
        // event. This is the SAME held, fully verified FID, never Delete(path).
        internal void RemoveOriginal(Action ensureNative)
        {
            lock (fileGate)
            {
                Current(); ensureNative();
                if (published) throw DeviceFileControl.Error("media_trash_original_file_required");
                var data = Marshal.AllocHGlobal(1);
                try
                {
                    Marshal.WriteByte(data, 1);
                    Current(); ensureNative();
                    var status = NtSetInformationFile(file, out _, data, 1, 13); // FileDispositionInformation, delete on close.
                    if (status < 0) throw new IOException("media_trash_native_remove_failed", new Win32Exception((int)RtlNtStatusToDosError(status)));
                    // No rollback after the kernel accepted removal. A later
                    // failure retains the prepared journal for explicit repair.
                    closed = true; prefix.Dispose(); file.Dispose();
                }
                finally { Marshal.FreeHGlobal(data); }
            }
        }

        internal static Observation ReadFile(SafeFileHandle file, long maximumBytes = DeviceFileManifest.MaxFileBytes)
        {
            var (identity, size) = ReadPlainFile(file);
            if (size > (ulong)maximumBytes) throw DeviceFileControl.Error("file_destination_file_size_invalid");
            return new(identity, (long)size);
        }

        public void Dispose()
        {
            lock (fileGate) { if (closed) return; closed = true; prefix.Dispose(); file.Dispose(); }
        }
    }

}
