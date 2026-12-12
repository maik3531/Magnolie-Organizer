using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Security.Principal;
using System.Text;
using Microsoft.Win32.SafeHandles;

namespace MagnolieOrganizer.Windows;

internal sealed partial class DeviceFileNativeDirectory
{
    private const uint CreateOnly = 2, FileSynchronousNoReparse = 0x00200060;

    internal static string ReceiveLeaf(string name)
    {
        if (string.IsNullOrEmpty(name) || name.Length > 255 || name.Contains('\\') || name.Contains('/') ||
            name.Normalize(NormalizationForm.FormC) != name)
            throw new InvalidDataException("file_destination_invalid_leaf");
        _ = NtDirectoryName(@"C:\" + name);
        return name;
    }

    internal T WithHandle<T>(Func<SafeFileHandle, T> action)
    {
        lock (gate)
        {
            _ = CurrentIdentity();
            var result = action(handle);
            try { _ = CurrentIdentity(); return result; }
            catch { if (result is IDisposable resource) resource.Dispose(); throw; }
        }
    }

    private void RequireReceive()
    {
        _ = CurrentIdentity();
        if (!receiveAccess) throw new InvalidDataException("file_destination_receive_handle_required");
    }

    internal Identity CurrentReceiveIdentity()
    {
        lock (gate) { RequireReceive(); return CurrentIdentity(); }
    }

    private static SafeFileHandle OpenRelative(SafeFileHandle parent, string name, uint access,
        uint share, uint disposition, uint options, uint fileAttributes = 0)
    {
        var text = Marshal.StringToHGlobalUni(name);
        var pointer = Marshal.AllocHGlobal(Marshal.SizeOf<UnicodeString>());
        var security = IntPtr.Zero;
        try
        {
            if (disposition == CreateOnly)
            {
                if (!OperatingSystem.IsWindows()) throw new PlatformNotSupportedException("file_destination_windows_required");
                using var identity = WindowsIdentity.GetCurrent();
                var user = identity.User?.Value ?? throw new InvalidDataException("file_destination_native_user_required");
                // Only this Windows user and SYSTEM can access new staging
                // files/directories. Existing directories are untouched.
                var descriptor = "O:" + user + "D:P(A;OICI;FA;;;SY)(A;OICI;FA;;;" + user + ")";
                if (!ConvertStringSecurityDescriptorToSecurityDescriptor(descriptor, 1, out security, out _))
                    throw NativeFailure("file_destination_private_security_failed");
            }
            Marshal.StructureToPtr(new UnicodeString { Length = checked((ushort)(name.Length * 2)),
                MaximumLength = checked((ushort)(name.Length * 2 + 2)), Buffer = text }, pointer, false);
            var attributes = new ObjectAttributes { Length = (uint)Marshal.SizeOf<ObjectAttributes>(),
                RootDirectory = parent.DangerousGetHandle(), ObjectName = pointer,
                Attributes = ObjCaseInsensitive | ObjDontReparse, SecurityDescriptor = security };
            var status = NtCreateFile(out var opened, access, ref attributes, out _, IntPtr.Zero,
                fileAttributes, share, disposition, options, IntPtr.Zero, 0);
            if (status < 0)
            {
                opened?.Dispose();
                throw new IOException("file_destination_relative_open_failed", new Win32Exception((int)RtlNtStatusToDosError(status)));
            }
            return opened;
        }
        finally
        {
            if (security != IntPtr.Zero) _ = LocalFree(security);
            Marshal.FreeHGlobal(pointer); Marshal.FreeHGlobal(text); GC.KeepAlive(parent);
        }
    }

    // Keep the new file and both directory witnesses open. This step does
    // not publish or grant permission to replace any existing end name.
    internal DavPreparedTarget PrepareDavTarget(DavFileDownloadStage source, DavFileDownloadResult verified,
        Action requireCurrent)
    {
        requireCurrent();
        _ = CurrentReceiveIdentity();
        var plan = source.PlanTarget(DavWitness(), verified);
        var leaf = plan.PrivateName;
        var child = WithHandle(parent =>
        {
            RequireReceive();
            requireCurrent();
            return new DeviceFileNativeDirectory(OpenRelative(parent, leaf, ReadDirectoryAccess | 6,
                ShareDirectory, CreateOnly, DirectorySynchronousNoReparse, fileAttributes: 0x2), true);
        });
        FileStream? stream = null;
        try
        {
            var file = child.WithHandle(parent =>
            {
                requireCurrent();
                return OpenRelative(parent, "original.pending", 0xc0110000, ShareRead, CreateOnly, FileSynchronousNoReparse);
            });
            try { stream = new FileStream(file, FileAccess.ReadWrite, bufferSize: 64 * 1024, isAsync: false); }
            catch { file.Dispose(); throw; }
            var original = ReadPlainFile(file);
            if (original.Size != 0) throw new InvalidDataException("dav_original_target_stage_not_empty");
            requireCurrent();
            source.CopyVerifiedToUnpublished(verified, stream);
            stream.Flush(flushToDisk: true);
            var final = ReadPlainFile(file);
            if (original.Identity != final.Identity || final.Size != (ulong)verified.Bytes)
                throw new InvalidDataException("dav_original_target_stage_changed");
            _ = CurrentReceiveIdentity();
            requireCurrent();
            var prepared = source.RecordPreparedTarget(plan, child.DavWitness(), final.Identity, ReadCollectionCreation(file));
            return new(this, child, stream, prepared, verified);
        }
        catch
        {
            stream?.Dispose();
            child.Dispose();
            throw;
        }
    }

    private DavLocalFolder DavWitness()
    {
        var (identity, creation) = CurrentDirectoryWitness();
        return new(NativePath, VolumePath, identity, creation);
    }

    internal bool MatchExistingDavTarget(DavFileDownloadStage source, DavFileDownloadResult verified, Action requireCurrent,
        Action? bindName = null) => WithHandle(parent =>
    {
        RequireReceive();
        requireCurrent();
        var name = source.VerifiedFinalName(verified);
        SafeFileHandle opened;
        try { opened = OpenRelative(parent, name, 0x80100080, ShareRead, OpenOnly, FileSynchronousNoReparse); }
        catch (IOException error) when (error.InnerException is Win32Exception { NativeErrorCode: 2 }) { return false; }
        using (opened)
        {
            var observation = ReadPlainFile(opened);
            var creation = ReadCollectionCreation(opened);
            if (observation.Size != (ulong)verified.Bytes || !HasDavTargetBytes(opened, observation, creation, verified, requireCurrent))
                throw new InvalidDataException("dav_original_target_occupied");
            bindName?.Invoke();
            source.RecordMatchedTarget(verified);
            return true;
        }
    });

    // Recovery inspects only the exact final name after a recorded attempt.
    // Missing or foreign final files never authorize another native rename.
    internal DavFileDownloadResult RecoverDavPublication(DavFileDownloadStage source, DavFileDownloadResult verified,
        Action requireCurrent)
    {
        requireCurrent();
        var target = source.ReadTargetPreparation();
        if (target is not { PublicationStarted: true } || target.Destination != DavWitness())
            throw new InvalidOperationException("dav_original_target_preparation_held");
        return WithHandle(parent =>
        {
            RequireReceive();
            ReadPublishedDavTarget(parent, source, target, verified, ShareRead, requireCurrent);
            return verified;
        });
    }

    private static void ReadPublishedDavTarget(SafeFileHandle directory, DavFileDownloadStage source,
        DavFileTargetPreparation target, DavFileDownloadResult verified, uint share, Action requireCurrent)
    {
        requireCurrent();
        var name = ReceiveLeaf(target.FinalName);
        using var published = OpenRelative(directory, name, 0x80100080, share, OpenOnly, FileSynchronousNoReparse);
        var observation = ReadPlainFile(published);
        var creation = ReadCollectionCreation(published);
        if (observation.Identity != target.FileIdentity || observation.Size != (ulong)verified.Bytes || creation != target.FileCreation ||
            !HasDavTargetBytes(published, observation, creation, verified, requireCurrent))
            throw new InvalidDataException("dav_original_target_readback_changed");
        source.RecordPublishedTarget(target, observation.Identity, creation, verified);
    }

    private static bool HasDavTargetBytes(SafeFileHandle file, (Identity Identity, ulong Size) observation,
        ulong creation, DavFileDownloadResult verified, Action requireCurrent)
    {
        using var hash = IncrementalHash.CreateHash(HashAlgorithmName.SHA256);
        var buffer = new byte[DavFileDownloadStage.BlockBytes];
        long offset = 0;
        try
        {
            while (offset < verified.Bytes)
            {
                requireCurrent();
                var length = (int)Math.Min(buffer.Length, verified.Bytes - offset);
                var read = RandomAccess.Read(file, buffer.AsSpan(0, length), offset);
                if (read == 0) throw new EndOfStreamException("dav_original_destination_short_read");
                hash.AppendData(buffer.AsSpan(0, read));
                offset += read;
            }
            requireCurrent();
            return ReadPlainFile(file) == observation && ReadCollectionCreation(file) == creation &&
                CryptographicOperations.FixedTimeEquals(hash.GetHashAndReset(), Convert.FromHexString(verified.Sha256));
        }
        finally { CryptographicOperations.ZeroMemory(buffer); }
    }

    internal sealed class DavPreparedTarget(DeviceFileNativeDirectory destination, DeviceFileNativeDirectory directory,
        FileStream stream, DavFileTargetPreparation prepared, DavFileDownloadResult verified) : IDisposable
    {
        internal string FolderName => prepared.PrivateName;
        internal Identity DestinationIdentity => destination.CurrentReceiveIdentity();
        internal Identity DirectoryIdentity => directory.CurrentReceiveIdentity();
        internal Identity FileIdentity => prepared.FileIdentity!;
        internal DavFileDownloadResult Verified { get; } = verified;

        internal DavFileDownloadResult Publish(DavFileDownloadStage source, Action requireCurrent) => destination.WithHandle(parent =>
        {
            requireCurrent();
            destination.RequireReceive();
            if (destination.DavWitness() != prepared.Destination || directory.DavWitness() != prepared.PrivateDirectory)
                throw new InvalidDataException("dav_original_target_stage_changed");
            var file = stream.SafeFileHandle;
            var observation = ReadPlainFile(file);
            if (observation.Identity != FileIdentity || observation.Size != (ulong)Verified.Bytes ||
                ReadCollectionCreation(file) != prepared.FileCreation)
                throw new InvalidDataException("dav_original_target_stage_changed");
            var name = ReceiveLeaf(prepared.FinalName);
            var started = source.StartTargetPublication(prepared, Verified);
            requireCurrent();
            RenameNoReplace(file, parent, name);
            stream.Flush(flushToDisk: true);
            // Sharing permits the existing private writer handle; no other
            // writer can have opened it while that handle remains held.
            ReadPublishedDavTarget(parent, source, started, Verified, 7, requireCurrent);
            return Verified;
        });

        public void Dispose()
        {
            stream.Dispose();
            directory.Dispose();
        }
    }

    private static (Identity Identity, ulong Size) ReadPlainFile(SafeFileHandle file)
    {
        if (!GetFileInformationByHandle(file, out var info)) throw NativeFailure("file_destination_file_attributes_unavailable");
        if ((info.Attributes & (0x10 | 0x400)) != 0 || info.Links != 1)
            throw new InvalidDataException("file_destination_not_plain_single_file");
        if (!GetFileInformationByHandleEx(file, 18, out var id, (uint)Marshal.SizeOf<FileIdInformation>()) || id.Low == 0 && id.High == 0)
            throw NativeFailure("file_destination_file_identity_unavailable");
        return (new(id.Volume, id.Low, id.High), ((ulong)info.SizeHigh << 32) | info.SizeLow);
    }

    private static void RenameNoReplace(SafeFileHandle file, SafeFileHandle parent, string name)
    {
        var bytes = Encoding.Unicode.GetBytes(name);
        var rootOffset = IntPtr.Size == 8 ? 8 : 4;
        var lengthOffset = rootOffset + IntPtr.Size; var nameOffset = lengthOffset + 4;
        var length = nameOffset + bytes.Length;
        var data = Marshal.AllocHGlobal(length);
        try
        {
            for (var i = 0; i < nameOffset; i++) Marshal.WriteByte(data, i, 0); // ReplaceIfExists = FALSE.
            Marshal.WriteIntPtr(data, rootOffset, parent.DangerousGetHandle());
            Marshal.WriteInt32(data, lengthOffset, bytes.Length); Marshal.Copy(bytes, 0, data + nameOffset, bytes.Length);
            var status = NtSetInformationFile(file, out _, data, (uint)length, 10); // FileRenameInformation.
            if (status < 0) throw new IOException("file_destination_no_replace_failed",
                new Win32Exception((int)RtlNtStatusToDosError(status)));
        }
        finally { Marshal.FreeHGlobal(data); GC.KeepAlive(parent); }
    }

    private static IOException NativeFailure(string code) => new(code, new Win32Exception(Marshal.GetLastWin32Error()));
    [DllImport("ntdll.dll", ExactSpelling = true)]
    private static extern int NtSetInformationFile(SafeFileHandle file, out IoStatusBlock io, IntPtr data, uint length, int kind);
    [DllImport("kernel32.dll", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool FlushFileBuffers(SafeFileHandle file);
    [DllImport("advapi32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool ConvertStringSecurityDescriptorToSecurityDescriptor(string text, uint revision, out IntPtr descriptor, out uint size);
    [DllImport("kernel32.dll")]
    private static extern IntPtr LocalFree(IntPtr memory);
}
