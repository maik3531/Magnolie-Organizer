using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using Microsoft.Win32.SafeHandles;

namespace MagnolieOrganizer.Windows;

internal sealed record NativeBackupVolumeSpace(long AllocationUnitBytes, long AvailableBytes);
internal sealed record NativeBackupMetadataFootprint(long AllocatedBytes, int Files);

internal sealed partial class DeviceFileNativeDirectory
{
    // Include interrupted, unreferenced catalog snapshots in the real cost of
    // compression. This grants no ownership of their contents and never reads
    // payload bytes, repairs a catalog or removes anything.
    internal NativeBackupMetadataFootprint BackupMetadataFootprint(Action ensureNative)
    {
        ArgumentNullException.ThrowIfNull(ensureNative);
        return WithHandle(parent =>
        {
            void CurrentMetadata() { ensureNative(); _ = CurrentReceiveIdentity(); }
            static bool Snapshot(CollectionChild child) => child.Name.StartsWith("catalog-", StringComparison.OrdinalIgnoreCase) &&
                child.Name.EndsWith(".seal", StringComparison.OrdinalIgnoreCase);
            CurrentMetadata();
            var before = CollectionChildren(CurrentMetadata, 16384).Where(Snapshot).OrderBy(child => child.Name, StringComparer.OrdinalIgnoreCase).ToArray();
            long allocated = 0;
            foreach (var child in before)
            {
                CurrentMetadata();
                if ((child.Attributes & (0x10 | 0x400)) != 0 || child.Size < 0 || child.CreationFileTime == 0)
                    throw DeviceFileControl.Error("media_backup_metadata_allocation_invalid");
                // FILE_READ_ATTRIBUTES | SYNCHRONIZE, no data-read/write/delete
                // access. A concurrently writable snapshot is held for retry.
                using var held = OpenRelative(parent, child.Name, 0x00100080, ShareRead, OpenOnly, FileSynchronousNoReparse);
                var original = DeviceFileNativeStagedFile.ReadFile(held);
                if (original.Identity != child.Identity || original.Size != child.Size || ReadCollectionCreation(held) != child.CreationFileTime)
                    throw DeviceFileControl.Error("media_backup_metadata_allocation_changed");
                if (!GetFileStandardInformationByHandle(held, 1, out var information, (uint)Marshal.SizeOf<FileStandardInformation>()))
                    throw NativeFailure("media_backup_metadata_allocation_unavailable");
                if (information.AllocationSize < 0 || information.EndOfFile != child.Size || information.NumberOfLinks != 1 ||
                    information.DeletePending != 0 || information.Directory != 0 || DeviceFileNativeStagedFile.ReadFile(held) != original)
                    throw DeviceFileControl.Error("media_backup_metadata_allocation_changed");
                try { allocated = checked(allocated + information.AllocationSize); }
                catch (OverflowException) { throw DeviceFileControl.Error("media_backup_metadata_allocation_invalid"); }
                CurrentMetadata();
            }
            var after = CollectionChildren(CurrentMetadata, 16384).Where(Snapshot).OrderBy(child => child.Name, StringComparer.OrdinalIgnoreCase).ToArray();
            if (!before.SequenceEqual(after)) throw DeviceFileControl.Error("media_backup_metadata_allocation_changed");
            CurrentMetadata(); return new NativeBackupMetadataFootprint(allocated, before.Length);
        });
    }

    // The catalog already holds this exact directory. A path-based free-space
    // query could inspect another volume after a mount/alias change.
    internal NativeBackupVolumeSpace BackupVolumeSpace()
        => WithHandle(parent =>
        {
            var size = (uint)Marshal.SizeOf<FileFsFullSizeInformation>();
            var status = NtQueryVolumeInformationFile(parent, out var io, out var information, size, 7);
            if (status != 0)
                throw new IOException("media_backup_volume_space_unavailable", new Win32Exception((int)RtlNtStatusToDosError(status)));
            if (unchecked((int)io.Status.ToInt64()) != 0 || io.Information.ToInt64() != size)
                throw DeviceFileControl.Error("media_backup_volume_space_incomplete");
            return ValidateBackupVolumeSpace(information.TotalAllocationUnits, information.CallerAvailableAllocationUnits,
                information.ActualAvailableAllocationUnits, information.SectorsPerAllocationUnit, information.BytesPerSector);
        });

    internal static NativeBackupVolumeSpace ValidateBackupVolumeSpace(long totalAllocationUnits,
        long callerAvailableAllocationUnits, long actualAvailableAllocationUnits, uint sectorsPerAllocationUnit, uint bytesPerSector)
    {
        // TotalAllocationUnits is also quota-sensitive. Actual free units may
        // exceed that total; only caller-available units authorize the budget.
        // Unsupported geometry is reported as zero by the native API and must
        // never become an assumed cluster size or an unlimited-space fallback.
        if (totalAllocationUnits <= 0 || callerAvailableAllocationUnits < 0 || actualAvailableAllocationUnits < 0 ||
            callerAvailableAllocationUnits > totalAllocationUnits || callerAvailableAllocationUnits > actualAvailableAllocationUnits ||
            sectorsPerAllocationUnit == 0 || bytesPerSector == 0)
            throw DeviceFileControl.Error("media_backup_volume_space_invalid");
        try
        {
            var allocationUnitBytes = checked((long)sectorsPerAllocationUnit * bytesPerSector);
            _ = checked(totalAllocationUnits * allocationUnitBytes);
            _ = checked(actualAvailableAllocationUnits * allocationUnitBytes);
            return new(allocationUnitBytes, checked(callerAvailableAllocationUnits * allocationUnitBytes));
        }
        catch (OverflowException) { throw DeviceFileControl.Error("media_backup_volume_space_invalid"); }
    }

    internal sealed partial class DeviceFileNativeStagedFile
    {
        private bool backupMutationInProgress, backupMutationReentered;

        // Physical allocation, including sparse/compressed-file behavior, not
        // merely the logical EOF rounded using a guessed filesystem unit.
        internal long AllocatedBytes()
        {
            lock (fileGate)
            {
                Current();
                if (!GetFileStandardInformationByHandle(file, 1, out var information,
                    (uint)Marshal.SizeOf<FileStandardInformation>()))
                    throw NativeFailure("media_backup_allocation_unavailable");
                Current();
                if (information.AllocationSize < 0 || information.EndOfFile != written || information.NumberOfLinks != 1 ||
                    information.DeletePending != 0 || information.Directory != 0)
                    throw DeviceFileControl.Error("media_backup_allocation_invalid");
                return information.AllocationSize;
            }
        }

        // Only a compression candidate whose exact FID is already registered
        // in the protected catalog. The caller retains the verified raw source.
        internal void ResetOwnedCompressionCandidate(Action ensureNative) => TruncateOwnedBackup(ensureNative);

        // Only after the verified compressed representation and its mapping
        // have been durably committed. Preserve this FID as an empty tombstone:
        // an interrupted retirement can be recognized without adopting a new
        // file by name or guessing whether a deleted path was ours.
        internal void RetireOwnedBackupRaw(Action ensureNative) => TruncateOwnedBackup(ensureNative);

        private void TruncateOwnedBackup(Action ensureNative)
        {
            ArgumentNullException.ThrowIfNull(ensureNative);
            lock (fileGate)
            {
                if (backupMutationInProgress)
                {
                    backupMutationReentered = true;
                    throw DeviceFileControl.Error("media_backup_native_mutation_reentered");
                }
                Current();
                if (published) throw DeviceFileControl.Error("media_backup_private_original_required");
                var before = ReadFile(file);
                backupMutationInProgress = true; backupMutationReentered = false;
                try
                {
                    ensureNative(); Current();
                    if (published || backupMutationReentered || ReadFile(file) != before)
                        throw DeviceFileControl.Error("media_backup_private_original_changed");
                    RandomAccess.SetLength(file, 0);
                    written = 0;
                    CryptographicOperations.ZeroMemory(prefix.GetHashAndReset());
                    // Finish the durable checkpoint even if cancellation arrives
                    // after truncation. No successful result precedes the flush.
                    if (!FlushFileBuffers(file)) throw NativeFailure("media_backup_truncation_flush_failed");
                    Current();
                    ensureNative(); Current();
                    if (published || backupMutationReentered || written != 0)
                        throw DeviceFileControl.Error("media_backup_private_original_changed");
                }
                finally { backupMutationInProgress = false; }
            }
        }
    }

    // FILE_FS_FULL_SIZE_INFORMATION: three LARGE_INTEGERs and two ULONGs.
    // https://learn.microsoft.com/windows-hardware/drivers/ddi/ntddk/ns-ntddk-_file_fs_full_size_information
    [StructLayout(LayoutKind.Sequential)]
    private struct FileFsFullSizeInformation
    {
        internal long TotalAllocationUnits, CallerAvailableAllocationUnits, ActualAvailableAllocationUnits;
        internal uint SectorsPerAllocationUnit, BytesPerSector;
    }

    // FILE_STANDARD_INFO uses BOOLEAN (one byte), not a four-byte BOOL.
    [StructLayout(LayoutKind.Sequential)]
    private struct FileStandardInformation
    {
        internal long AllocationSize, EndOfFile;
        internal uint NumberOfLinks;
        internal byte DeletePending, Directory;
    }

    [DllImport("ntdll.dll", ExactSpelling = true)]
    private static extern int NtQueryVolumeInformationFile(SafeFileHandle file, out IoStatusBlock io,
        out FileFsFullSizeInformation information, uint length, int informationClass);

    [DllImport("kernel32.dll", EntryPoint = "GetFileInformationByHandleEx", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetFileStandardInformationByHandle(SafeFileHandle file, int informationClass,
        out FileStandardInformation information, uint size);
}
