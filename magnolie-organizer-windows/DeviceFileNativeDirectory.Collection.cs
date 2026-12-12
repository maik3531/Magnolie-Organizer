using System.Security.Cryptography;

namespace MagnolieOrganizer.Windows;

internal sealed partial class DeviceFileNativeDirectory
{
    internal sealed record CollectionDirectory(string Name, Identity Identity, ulong CreationFileTime);
    internal sealed record CollectionMember(IReadOnlyList<CollectionDirectory> Parents, string Name, Identity Identity, long Size, ulong CreationFileTime);
    internal sealed record CollectionInventory(IReadOnlyList<CollectionMember> Members, bool NeedsReview);
    internal ulong CurrentCollectionCreationFileTime()
    {
        _ = CurrentCollectionSourceIdentity();
        return WithHandle(ReadCollectionCreation);
    }

    // Metadata witness for an actual native receive-folder choice, not a grant.
    internal ulong CurrentReceiveCreationFileTime()
    {
        _ = CurrentReceiveIdentity();
        return WithHandle(ReadCollectionCreation);
    }

    internal sealed class CollectionSource : IDisposable
    {
        private readonly ManagedSource source;
        private readonly IReadOnlyList<DeviceFileNativeDirectory> parents;
        internal ulong CreationFileTime { get; }
        internal CollectionSource(ManagedSource source, IReadOnlyList<DeviceFileNativeDirectory> parents, ulong creation)
        { this.source = source; this.parents = parents; CreationFileTime = creation; }
        internal long Size => source.Size;
        internal Identity FileIdentity => source.FileIdentity;
        internal CollectionSignature Observe() => source.ObserveCollection();
        internal void Require() => source.Require();
        internal byte[] ReadExact(long offset, int count) => source.ReadExact(offset, count);
        internal bool MatchesPhotoMetadata() => source.MatchesPhotoMetadata();
        public void Dispose()
        {
            try { source.Dispose(); }
            finally { for (var index = parents.Count - 1; index >= 0; index--) parents[index].Dispose(); }
        }
    }

    internal CollectionSource OpenCollectionMember(CollectionMember member, Action current)
    {
        if (member.Parents.Count > 16) throw DeviceFileControl.Error("media_collection_inventory_bound");
        _ = CurrentCollectionSourceIdentity(); NativeMediaBackupExclusions.RequireMediaDirectory(this);
        var held = new List<DeviceFileNativeDirectory>(); ManagedSource? source = null;
        var rootCreation = CurrentCollectionCreationFileTime();
        void Require()
        {
            current(); _ = CurrentIdentity();
            if (CurrentCollectionCreationFileTime() != rootCreation) throw DeviceFileControl.Error("media_collection_root_generation_changed");
            for (var index = 0; index < held.Count; index++)
                if (held[index].CurrentCollectionCreationFileTime() != member.Parents[index].CreationFileTime)
                    throw DeviceFileControl.Error("media_collection_directory_generation_changed");
        }
        try
        {
            Require(); var parent = this;
            foreach (var item in member.Parents)
            {
                parent = parent.OpenCollectionDirectory(item.Name, item.Identity, item.CreationFileTime, Require); held.Add(parent);
                NativeMediaBackupExclusions.RequireMediaDirectory(parent);
            }
            if (member.Name.StartsWith(".magnolie-", StringComparison.OrdinalIgnoreCase) ||
                member.Parents.Any(item => item.Name.StartsWith(".magnolie-", StringComparison.OrdinalIgnoreCase)))
                throw DeviceFileControl.Error("media_collection_private_storage_excluded");
            source = parent.OpenManagedSource(member.Name, member.Identity, Require, member.CreationFileTime);
            if (source.Size != member.Size) throw DeviceFileControl.Error("media_collection_member_changed");
            Require(); return new(source, held.AsReadOnly(), member.CreationFileTime);
        }
        catch
        {
            source?.Dispose();
            for (var index = held.Count - 1; index >= 0; index--) held[index].Dispose();
            throw;
        }
    }

    // Read-only local source discovery. Nothing here is a phone reference,
    // consent, stable completed snapshot, absence evidence or send grant.
    // The caller must retain this root and independently fence book/intent/peer.
    internal CollectionInventory InventoryCollection(Action current, CancellationToken cancellation,
        int maximumEntries = 4096, int maximumDepth = 16)
    {
        if (maximumEntries is < 1 or > 4096 || maximumDepth is < 0 or > 16)
            throw DeviceFileControl.Error("media_collection_inventory_bound");
        _ = CurrentCollectionSourceIdentity(); NativeMediaBackupExclusions.RequireMediaDirectory(this);
        var members = new List<CollectionMember>(); var count = 0; var review = false;
        var identities = new HashSet<Identity>();
        var rootCreation = CurrentCollectionCreationFileTime();
        void Require()
        {
            cancellation.ThrowIfCancellationRequested(); current(); _ = CurrentIdentity();
            if (CurrentCollectionCreationFileTime() != rootCreation) throw DeviceFileControl.Error("media_collection_root_generation_changed");
        }
        void Walk(DeviceFileNativeDirectory directory, CollectionDirectory[] parents, ulong creation)
        {
            void DirectoryCurrent()
            {
                Require();
                if (directory.CurrentCollectionCreationFileTime() != creation) throw DeviceFileControl.Error("media_collection_directory_generation_changed");
            }
            DirectoryCurrent();
            foreach (var child in directory.CollectionChildren(DirectoryCurrent))
            {
                DirectoryCurrent();
                if (++count > maximumEntries) throw DeviceFileControl.Error("media_collection_inventory_bound");
                // Private backup/trash/staging names are never source material.
                // These deny-only exclusions do not prove ownership or deletion.
                if (child.Name.Equals("Backup", StringComparison.OrdinalIgnoreCase) ||
                    child.Name.StartsWith(".magnolie-", StringComparison.OrdinalIgnoreCase)) continue;
                if ((child.Attributes & 0x400) != 0) { review = true; continue; }
                if (!identities.Add(child.Identity)) throw DeviceFileControl.Error("media_collection_ambiguous_identity");
                if ((child.Attributes & 0x10) != 0)
                {
                    if (parents.Length >= maximumDepth) throw DeviceFileControl.Error("media_collection_inventory_bound");
                    using var nested = directory.OpenCollectionDirectory(child.Name, child.Identity, child.CreationFileTime, DirectoryCurrent);
                    NativeMediaBackupExclusions.RequireMediaDirectory(nested);
                    Walk(nested, parents.Append(new CollectionDirectory(child.Name, child.Identity, child.CreationFileTime)).ToArray(), child.CreationFileTime);
                }
                else
                {
                    if (child.Size is < 1 or > DeviceFileManifest.MaxFileBytes) { review = true; continue; }
                    // Verify a plain, single-link, unchanged actual handle now;
                    // a later sender must independently reopen the same identity.
                    using var source = directory.OpenManagedSource(child.Name, child.Identity, DirectoryCurrent, child.CreationFileTime);
                    if (source.Size != child.Size) throw DeviceFileControl.Error("media_collection_member_changed");
                    members.Add(new(Array.AsReadOnly(parents.ToArray()), child.Name, child.Identity, child.Size, child.CreationFileTime));
                }
            }
            DirectoryCurrent();
        }
        Require(); identities.Add(CurrentIdentity()); Walk(this, [], rootCreation); Require();
        return new(members.AsReadOnly(), review);
    }

    private DeviceFileNativeDirectory OpenCollectionDirectory(string name, Identity expected, ulong creation, Action current)
        => WithHandle(parent =>
        {
            current();
            var child = new DeviceFileNativeDirectory(OpenRelative(parent, ReceiveLeaf(name), ReadDirectoryAccess,
                ShareDirectory, OpenOnly, DirectorySynchronousNoReparse));
            try
            {
                if (child.CurrentIdentity() != expected || child.CurrentCollectionCreationFileTime() != creation)
                    throw DeviceFileControl.Error("media_collection_original_directory_required");
                current(); return child;
            }
            catch { child.Dispose(); throw; }
        });

    internal sealed record MetadataMember(string Name, Identity Identity, long Size, ulong CreationFileTime);

    // Shallow private-metadata inventory only. It is a contradiction witness,
    // never a source inventory, current-selection fallback or deletion grant.
    internal IReadOnlyList<MetadataMember> NativeMetadataFiles(Action current, int maximumEntries)
    {
        if (maximumEntries is < 1 or > 128) throw DeviceFileControl.Error("file_selection_witness_capacity");
        var creation = CurrentReceiveCreationFileTime();
        void Require()
        {
            current();
            if (CurrentReceiveCreationFileTime() != creation) throw DeviceFileControl.Error("file_selection_witness_changed");
        }
        var children = CollectionChildren(Require, maximumEntries);
        if (children.Any(child => (child.Attributes & (0x10 | 0x400)) != 0 || child.Size < 0 || child.CreationFileTime == 0))
            throw DeviceFileControl.Error("file_selection_witness_invalid");
        Require();
        return children.Select(child => new MetadataMember(child.Name, child.Identity, child.Size, child.CreationFileTime)).ToArray();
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
                OpenRelative(parent, name, 0x80100080, ShareRead, OpenOnly, FileSynchronousNoReparse), expected, requireNative,
                DeviceFileManifest.MaxFileBytes, DeviceFileManifest.ChunkBytes, expectedCreation);
            try { source.Require(); return source; }
            catch { source.Dispose(); throw; }
        });
    }

    internal sealed partial class ManagedSource
    {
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
    }
}
