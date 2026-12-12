using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;

namespace MagnolieOrganizer.Windows;

internal sealed partial class DeviceFileNativeDirectory
{
    private sealed record CollectionChild(string Name, Identity Identity, long Size, uint Attributes, ulong CreationFileTime);

    // Access time is excluded: our own reads may update it. Keep the durable signature shape.
    internal sealed record CollectionSignature(Identity Identity, long Size, long Creation, long LastWrite, long Change, uint Attributes);

    [StructLayout(LayoutKind.Sequential)]
    private struct CollectionBasicInformation
    {
        internal long Creation, LastAccess, LastWrite, Change;
        internal uint Attributes;
    }

    private static (Identity Identity, long Size) ReadBoundPlainFile(SafeFileHandle file, long maximumBytes)
    {
        var (identity, size) = ReadPlainFile(file);
        if (size > (ulong)maximumBytes) throw new InvalidDataException("file_destination_file_size_invalid");
        return (identity, (long)size);
    }

    private static CollectionSignature ReadCollectionSignature(SafeFileHandle file, long maximumBytes)
    {
        var observed = ReadBoundPlainFile(file, maximumBytes);
        if (!GetCollectionBasicInformation(file, 0, out var basic, (uint)Marshal.SizeOf<CollectionBasicInformation>()))
            throw new IOException("media_collection_signature_unavailable", new Win32Exception(Marshal.GetLastWin32Error()));
        return new(observed.Identity, observed.Size, basic.Creation, basic.LastWrite, basic.Change, basic.Attributes);
    }

    private IReadOnlyList<CollectionChild> CollectionChildren(Action current, int maximumEntries = 4096,
        Func<CollectionChild, bool>? include = null)
        => WithHandle(parent =>
        {
            const int capacity = 65536;
            var bytes = new byte[capacity]; var buffer = Marshal.AllocHGlobal(capacity);
            var result = new List<CollectionChild>(); var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            try
            {
                var restart = true;
                while (true)
                {
                    current(); Array.Clear(bytes); Marshal.Copy(bytes, 0, buffer, bytes.Length);
                    // FILE_ID_EXTD_DIR_INFO, fixed header88, full128-bit file ID.
                    // A directory handle's enumeration cursor is protected by gate.
                    if (!GetCollectionInformation(parent, restart ? 20 : 19, buffer, capacity))
                    {
                        var error = Marshal.GetLastWin32Error();
                        if (error == 18) break; // ERROR_NO_MORE_FILES, not absence/deletion proof.
                        throw new IOException("media_collection_enumeration_failed", new Win32Exception(error));
                    }
                    restart = false; Marshal.Copy(buffer, bytes, 0, bytes.Length);
                    for (var offset = 0; ;)
                    {
                        current();
                        if (offset > capacity - 88) throw new InvalidDataException("media_collection_directory_record_invalid");
                        var next = BitConverter.ToUInt32(bytes, offset); var length = BitConverter.ToUInt32(bytes, offset + 60);
                        if (length is < 2 or > 510 || length % 2 != 0 || length > capacity - offset - 88 ||
                            next != 0 && (next % 8 != 0 || next < 88 + length || next > capacity - offset - 88))
                            throw new InvalidDataException("media_collection_directory_record_invalid");
                        var name = Encoding.Unicode.GetString(bytes, offset + 88, (int)length);
                        if (name is not ("." or ".."))
                        {
                            _ = ReceiveLeaf(name);
                            if (!names.Add(name) || result.Count >= maximumEntries) throw new InvalidDataException("media_collection_inventory_bound");
                            var id = new Identity(OriginalIdentity.VolumeSerial, BitConverter.ToUInt64(bytes, offset + 72), BitConverter.ToUInt64(bytes, offset + 80));
                            if (id.FileIdLow == 0 && id.FileIdHigh == 0) throw new InvalidDataException("media_collection_identity_required");
                            var child = new CollectionChild(name, id, BitConverter.ToInt64(bytes, offset + 40),
                                BitConverter.ToUInt32(bytes, offset + 56), BitConverter.ToUInt64(bytes, offset + 8));
                            if (include is null || include(child)) result.Add(child);
                        }
                        if (next == 0) break;
                        offset += (int)next;
                    }
                }
                current(); return result;
            }
            finally { Array.Clear(bytes); Marshal.Copy(bytes, 0, buffer, bytes.Length); Marshal.FreeHGlobal(buffer); }
        });

    [DllImport("kernel32.dll", EntryPoint = "GetFileInformationByHandleEx", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetCollectionInformation(SafeFileHandle file, int infoClass, IntPtr information, int length);

    [DllImport("kernel32.dll", EntryPoint = "GetFileInformationByHandleEx", SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)]
    private static extern bool GetCollectionBasicInformation(SafeFileHandle file, int infoClass, out CollectionBasicInformation information, uint length);
}
