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

    // Explicit original mapping identity only. This does not select arbitrary
    // collection members or confer a phone SEND grant. The composition owner
    // supplies its live saved-book/intent/local-consent guard on every read.
    internal ManagedSource OpenManagedSource(string nativeName, Identity expected, Action requireNative, ulong? expectedCreation = null)
    {
        var name = ReceiveLeaf(nativeName);
        return WithHandle(parent =>
        {
            requireNative();
            var source = new ManagedSource(this,
                OpenRelative(parent, name, 0x80100080, ShareRead, OpenOnly, FileSynchronousNoReparse), expected, requireNative, expectedCreation);
            try { source.Require(); return source; }
            catch { source.Dispose(); throw; }
        });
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
                return new ManagedSource(this, file, identity, requireCurrent, ReadCollectionCreation(file), davOriginal: true);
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

    internal sealed class ManagedSource : IDisposable
    {
        private readonly object sourceGate = new();
        private readonly DeviceFileNativeDirectory parent;
        private readonly SafeFileHandle file;
        private readonly Identity parentIdentity;
        private readonly DeviceFileNativeStagedFile.Observation original;
        private readonly Action requireNative;
        private readonly ulong? expectedCreation;
        private readonly CollectionSignature? collectionSignature;
        private readonly bool davOriginal;
        private bool retired;

        internal ManagedSource(DeviceFileNativeDirectory parent, SafeFileHandle file, Identity expected, Action requireNative,
            ulong? expectedCreation = null, bool davOriginal = false)
        {
            this.parent = parent; this.file = file; this.requireNative = requireNative; this.expectedCreation = expectedCreation;
            this.davOriginal = davOriginal;
            try
            {
                parentIdentity = parent.CurrentIdentity();
                original = DeviceFileNativeStagedFile.ReadFile(file, MaximumBytes);
                if (expectedCreation is not null) collectionSignature = ReadCollectionSignature(file, MaximumBytes);
                if (original.Identity != expected || (!davOriginal && original.Size == 0))
                    throw DeviceFileControl.Error("media_source_original_file_required");
                Require();
            }
            catch { retired = true; file.Dispose(); throw; }
        }

        private long MaximumBytes => davOriginal ? long.MaxValue : DeviceFileManifest.MaxFileBytes;
        internal long Size => original.Size;
        internal Identity FileIdentity => original.Identity;
        internal CollectionSignature ObserveCollection()
        {
            lock (sourceGate) { Require(); return ReadCollectionSignature(file, MaximumBytes); }
        }

        internal void Require()
        {
            lock (sourceGate)
            {
                try
                {
                    if (retired || file.IsClosed) throw DeviceFileControl.Error("media_source_retired");
                    requireNative();
                    if (parent.CurrentIdentity() != parentIdentity || DeviceFileNativeStagedFile.ReadFile(file, MaximumBytes) != original)
                        throw DeviceFileControl.Error("media_source_original_file_changed");
                    if (expectedCreation is ulong creation && ReadCollectionCreation(file) != creation)
                        throw DeviceFileControl.Error("media_collection_file_generation_changed");
                    if (collectionSignature is not null && ReadCollectionSignature(file, MaximumBytes) != collectionSignature)
                        throw DeviceFileControl.Error("media_collection_original_content_changed");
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
                var maximumRead = davOriginal ? DavOriginalReadBytes : DeviceFileManifest.ChunkBytes;
                if (offset < 0 || count < 1 || count > maximumRead || offset > Size - count)
                    throw DeviceFileControl.Error("media_source_read_bounds");
                var result = new byte[count];
                try
                {
                    var read = 0;
                    while (read < count)
                    {
                        Require();
                        var next = RandomAccess.Read(file, result.AsSpan(read), offset + read);
                        if (next == 0) throw DeviceFileControl.Error("media_source_short_read");
                        read += next;
                    }
                    Require(); return result;
                }
                catch { retired = true; CryptographicOperations.ZeroMemory(result); throw; }
            }
        }

        internal bool MatchesPhotoMetadata()
        {
            lock (sourceGate)
            {
                Require();
                var prefix = new byte[(int)Math.Min(Size, PhotoCaptureMetadata.MaximumBytes)];
                try
                {
                    for (var offset = 0; offset < prefix.Length;)
                    {
                        var chunk = ReadExact(offset, Math.Min(DeviceFileManifest.ChunkBytes, prefix.Length - offset));
                        try { chunk.CopyTo(prefix, offset); offset += chunk.Length; }
                        finally { CryptographicOperations.ZeroMemory(chunk); }
                    }
                    Require();
                    var selected = PhotoCaptureMetadata.Matches(prefix);
                    Require(); return selected; // Exclusion is never deletion evidence.
                }
                finally { CryptographicOperations.ZeroMemory(prefix); }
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
