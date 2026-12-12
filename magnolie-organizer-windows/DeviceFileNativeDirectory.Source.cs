using System.ComponentModel;
using System.Security.Cryptography;
using Microsoft.Win32.SafeHandles;

namespace MagnolieOrganizer.Windows;

internal sealed partial class DeviceFileNativeDirectory
{
    internal const int DavOriginalReadBytes = 1024 * 1024;
    internal sealed record DavUploadLeaf(string Name, Identity Identity, long Bytes, ulong CreationFileTime);

    // This shallow observation never authorizes a transfer or establishes absence.
    internal IReadOnlyList<DavUploadLeaf> ListDavUploadLeaves(Action requireCurrent, Func<string, bool> acceptsName,
        long minimumBytes, long maximumBytes)
    {
        _ = CurrentCollectionSourceIdentity();
        return CollectionChildren(requireCurrent, int.MaxValue, child =>
                (child.Attributes & (0x10 | 0x400)) == 0 && child.CreationFileTime != 0 &&
                child.Size >= minimumBytes && child.Size <= maximumBytes &&
                !child.Name.StartsWith(".magnolie-", StringComparison.OrdinalIgnoreCase) && acceptsName(child.Name))
            .OrderBy(child => child.Name, StringComparer.Ordinal)
            .Select(child => new DavUploadLeaf(child.Name, child.Identity, child.Size, child.CreationFileTime))
            .ToArray();
    }

    internal Identity CurrentCollectionSourceIdentity()
    {
        if (receiveAccess) throw new InvalidDataException("media_collection_readonly_source_required");
        RequireCollectionDirectory(NativePath, VolumePath);
        return CurrentIdentity();
    }

    internal static void RequireCollectionDirectory(string path, string volumePath)
    {
        NativeMediaBackupExclusions.RequireMediaDirectory(path, volumePath);
        if (path.Split('\\').Concat(volumePath.Split('\\')).Any(item => item.StartsWith(".magnolie-", StringComparison.OrdinalIgnoreCase)))
            throw new InvalidDataException("media_collection_private_storage_excluded");
    }

    internal ManagedSource OpenDavUploadSource(string nativeName, Action requireCurrent)
    {
        var name = ReceiveLeaf(nativeName);
        _ = CurrentCollectionSourceIdentity();
        if (name.StartsWith(".magnolie-", StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("dav_original_upload_name_invalid");
        return WithHandle(parent =>
        {
            requireCurrent();
            var file = OpenRelative(parent, name, 0x80100080, ShareRead, OpenOnly, FileSynchronousNoReparse);
            try
            {
                var (identity, _) = ReadPlainFile(file);
                var exactPath = VolumePath.TrimEnd('\\') + "\\" + name;
                if (!string.Equals(ReadFinalName(file, 1), exactPath, StringComparison.Ordinal))
                    throw new InvalidDataException("dav_original_upload_name_changed");
                return new ManagedSource(this, file, identity, requireCurrent, long.MaxValue, DavOriginalReadBytes,
                    ReadCollectionCreation(file), allowEmpty: true);
            }
            catch { file.Dispose(); throw; }
        });
    }

    // Called only for a named, explicit delete. Directory enumeration and the
    // handle-relative lookup must both agree; filtered scans cannot call this
    // observation a deletion grant.
    internal void RequireDavUploadNameAbsent(string nativeName, Action requireCurrent)
    {
        var name = ReceiveLeaf(nativeName);
        _ = CurrentCollectionSourceIdentity();
        _ = WithHandle(parent =>
        {
            requireCurrent();
            if (CollectionChildren(requireCurrent).Any(child => string.Equals(child.Name, name, StringComparison.OrdinalIgnoreCase)))
                throw new InvalidDataException("dav_original_upload_source_present");
            try
            {
                using var existing = OpenRelative(parent, name, 0x00100080, ShareDirectory, OpenOnly, FileSynchronousNoReparse);
                throw new InvalidDataException("dav_original_upload_source_present");
            }
            catch (IOException error) when (error.InnerException is Win32Exception { NativeErrorCode: 2 })
            {
                requireCurrent();
                return true;
            }
        });
    }

    internal sealed partial class ManagedSource : IDisposable
    {
        private readonly object sourceGate = new();
        private readonly DeviceFileNativeDirectory parent;
        private readonly SafeFileHandle file;
        private readonly Identity parentIdentity;
        private readonly (Identity Identity, long Size) original;
        private readonly Action requireNative;
        private readonly ulong? expectedCreation;
        private readonly CollectionSignature? collectionSignature;
        private readonly long maximumBytes;
        private readonly int maximumRead;
        private bool retired;

        internal ManagedSource(DeviceFileNativeDirectory parent, SafeFileHandle file, Identity expected, Action requireNative,
            long maximumBytes, int maximumRead, ulong? expectedCreation, bool allowEmpty = false)
        {
            this.parent = parent; this.file = file; this.requireNative = requireNative; this.expectedCreation = expectedCreation;
            this.maximumBytes = maximumBytes;
            this.maximumRead = maximumRead;
            try
            {
                parentIdentity = parent.CurrentIdentity();
                original = ReadBoundPlainFile(file, maximumBytes);
                if (expectedCreation is not null) collectionSignature = ReadCollectionSignature(file, maximumBytes);
                if (original.Identity != expected || (!allowEmpty && original.Size == 0))
                    throw new InvalidDataException("media_source_original_file_required");
                Require();
            }
            catch { retired = true; file.Dispose(); throw; }
        }

        internal long Size => original.Size;
        internal Identity FileIdentity => original.Identity;
        internal CollectionSignature ObserveCollection()
        {
            lock (sourceGate) { Require(); return ReadCollectionSignature(file, maximumBytes); }
        }

        internal void Require()
        {
            lock (sourceGate)
            {
                try
                {
                    if (retired || file.IsClosed) throw new InvalidDataException("media_source_retired");
                    requireNative();
                    if (parent.CurrentIdentity() != parentIdentity || ReadBoundPlainFile(file, maximumBytes) != original)
                        throw new InvalidDataException("media_source_original_file_changed");
                    if (expectedCreation is ulong creation && ReadCollectionCreation(file) != creation)
                        throw new InvalidDataException("media_collection_file_generation_changed");
                    if (collectionSignature is not null && ReadCollectionSignature(file, maximumBytes) != collectionSignature)
                        throw new InvalidDataException("media_collection_original_content_changed");
                    requireNative();
                }
                catch { retired = true; throw; }
            }
        }

        internal byte[] ReadExact(long offset, int count)
        {
            lock (sourceGate)
            {
                Require();
                if (offset < 0 || count < 1 || count > maximumRead || offset > Size - count)
                    throw new InvalidDataException("media_source_read_bounds");
                var result = new byte[count];
                try
                {
                    var read = 0;
                    while (read < count)
                    {
                        Require();
                        var next = RandomAccess.Read(file, result.AsSpan(read), offset + read);
                        if (next == 0) throw new InvalidDataException("media_source_short_read");
                        read += next;
                    }
                    Require(); return result;
                }
                catch { retired = true; CryptographicOperations.ZeroMemory(result); throw; }
            }
        }

        public void Dispose()
        {
            // Cancellation must retire the permission callback first; closing
            // waits for the actual bounded read to return, not merely UI stop.
            lock (sourceGate) { retired = true; file.Dispose(); }
        }
    }
}
