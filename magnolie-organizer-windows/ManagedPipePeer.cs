using System.ComponentModel;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Runtime.Versioning;
using System.Text;
using Microsoft.Win32.SafeHandles;

namespace MagnolieOrganizer.Windows;

// Kernel observation of the native messaging HOST, never the Thunderbird
// browser itself. A caller must supply independently known expected identity.
// Not an authentication protocol or a profile / loaded-component proof.
[SupportedOSPlatform("windows")]
internal sealed class ManagedPipePeer : IDisposable
{
    private readonly NamedPipeClientStream pipe;
    private readonly SafePipeHandle pipeHandle;
    private readonly SafeProcessHandle process;
    internal int Pid { get; }
    internal long CreationFileTime { get; }
    internal string ImagePath { get; }

    private ManagedPipePeer(NamedPipeClientStream pipe, SafePipeHandle pipeHandle,
        SafeProcessHandle process, int pid, long creationFileTime, string imagePath)
    {
        this.pipe = pipe;
        this.pipeHandle = pipeHandle;
        this.process = process;
        Pid = pid;
        CreationFileTime = creationFileTime;
        ImagePath = imagePath;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool GetNamedPipeServerProcessId(SafePipeHandle pipe, out uint pid);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern SafeProcessHandle OpenProcess(uint access, bool inherit, uint pid);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern bool GetProcessTimes(SafeProcessHandle process,
        out long created, out long exited, out long kernel, out long user);

    [DllImport("kernel32.dll", EntryPoint = "QueryFullProcessImageNameW",
        CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool QueryFullProcessImageName(SafeProcessHandle process,
        uint flags, StringBuilder image, ref uint length);

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern uint WaitForSingleObject(SafeProcessHandle handle, uint milliseconds);

    private static IOException NativeFailure(string operation) =>
        new IOException(operation, new Win32Exception(Marshal.GetLastWin32Error()));

    internal static ManagedPipePeer Capture(NamedPipeClientStream pipe)
    {
        if (!pipe.IsConnected) throw new IOException("Account pipe is not connected.");
        var handle = pipe.SafePipeHandle;
        if (!GetNamedPipeServerProcessId(handle, out var pid))
            throw NativeFailure("Cannot query account pipe server PID.");
        if (pid == 0 || pid > int.MaxValue) throw new IOException("Invalid account pipe server PID.");
        // QUERY_LIMITED_INFORMATION | SYNCHRONIZE, no write or terminate access.
        var process = OpenProcess(0x00101000, false, pid);
        try
        {
            if (process.IsInvalid) throw NativeFailure("Cannot open account pipe server.");
            if (!GetProcessTimes(process, out var created, out _, out _, out _))
                throw NativeFailure("Cannot query account pipe server creation time.");
            var image = new StringBuilder(32768);
            var length = (uint)image.Capacity;
            if (!QueryFullProcessImageName(process, 0, image, ref length))
                throw NativeFailure("Cannot query account pipe server image.");
            var path = image.ToString();
            if (created <= 0 || !Path.IsPathFullyQualified(path))
                throw new IOException("Incomplete account pipe server identity.");
            var result = new ManagedPipePeer(pipe, handle, process, (int)pid, created, path);
            if (!result.IsLiveOn(pipe))
                throw new IOException("Account pipe server disappeared during observation.");
            return result;
        }
        catch
        {
            process.Dispose();
            throw;
        }
    }

    internal bool IsLiveOn(NamedPipeClientStream current)
    {
        try
        {
            return ReferenceEquals(pipe, current) && current.IsConnected &&
                ReferenceEquals(pipeHandle, current.SafePipeHandle) &&
                !process.IsClosed && !process.IsInvalid &&
                WaitForSingleObject(process, 0) == 258 && // WAIT_TIMEOUT: still running
                GetNamedPipeServerProcessId(pipeHandle, out var pid) && pid == (uint)Pid;
        }
        catch (Exception error) when (error is IOException or InvalidOperationException)
        { return false; }
    }

    internal bool MatchesExpected(NamedPipeClientStream current, int expectedPid,
        long expectedCreationFileTime, string expectedImagePath) =>
        expectedPid == Pid && expectedCreationFileTime == CreationFileTime &&
        MatchesImage(current, expectedImagePath);

    // Independent image path, not an independently established expected PID.
    // The same captured process and pipe handles must remain live.
    internal bool MatchesImage(NamedPipeClientStream current, string expectedImagePath)
    {
        try
        {
            return Path.IsPathFullyQualified(expectedImagePath) &&
                string.Equals(Path.GetFullPath(expectedImagePath), Path.GetFullPath(ImagePath),
                    StringComparison.OrdinalIgnoreCase) && IsLiveOn(current);
        }
        catch (Exception error) when (error is ArgumentException or IOException or NotSupportedException)
        { return false; }
    }

    // Read the direct creator PID while the exact live pipe host is held.
    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct ProcessEntry
    {
        internal uint Size, Usage, Pid;
        internal nuint DefaultHeap;
        internal uint ModuleId, Threads, ParentPid;
        internal int BasePriority;
        internal uint Flags;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 260)] internal string ExeFile;
    }

    [DllImport("kernel32.dll", SetLastError = true)]
    private static extern SafeFileHandle CreateToolhelp32Snapshot(uint flags, uint pid);
    [DllImport("kernel32.dll", EntryPoint = "Process32FirstW", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool Process32First(SafeFileHandle snapshot, ref ProcessEntry entry);
    [DllImport("kernel32.dll", EntryPoint = "Process32NextW", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern bool Process32Next(SafeFileHandle snapshot, ref ProcessEntry entry);

    internal uint DirectParentPid(NamedPipeClientStream current)
    {
        if (!IsLiveOn(current)) throw new ManagedPipePeerRejectedException();
        using var snapshot = CreateToolhelp32Snapshot(2, 0); // TH32CS_SNAPPROCESS
        if (snapshot.IsInvalid) throw NativeFailure("Cannot observe native host parent.");
        var entry = new ProcessEntry { Size = (uint)Marshal.SizeOf<ProcessEntry>(), ExeFile = "" };
        if (!Process32First(snapshot, ref entry)) throw NativeFailure("Cannot read process snapshot.");
        do
        {
            if (entry.Pid == (uint)Pid && entry.ParentPid != 0 && entry.ParentPid != entry.Pid && IsLiveOn(current))
                return entry.ParentPid;
        } while (Process32Next(snapshot, ref entry));
        throw new ManagedPipePeerRejectedException();
    }

    // Only query and synchronization rights; keep the exact live object.
    internal sealed class BrowserProcess : IDisposable
    {
        private readonly SafeProcessHandle handle;
        internal uint Pid { get; }
        internal long Creation { get; }
        internal string ImagePath { get; }
        private BrowserProcess(SafeProcessHandle handle, uint pid, long created, string path)
        { this.handle = handle; Pid = pid; Creation = created; ImagePath = path; }

        internal static BrowserProcess Open(uint pid, long hostCreation)
        {
            var handle = OpenProcess(0x00101000, false, pid);
            try
            {
                if (handle.IsInvalid || !GetProcessTimes(handle, out var created, out _, out _, out _) ||
                    created <= 0 || created >= hostCreation) throw new ManagedPipePeerRejectedException();
                var image = new StringBuilder(32768);
                var length = (uint)image.Capacity;
                if (!QueryFullProcessImageName(handle, 0, image, ref length) ||
                    !Path.IsPathFullyQualified(image.ToString())) throw new ManagedPipePeerRejectedException();
                var result = new BrowserProcess(handle, pid, created, image.ToString());
                if (!result.IsLive) throw new ManagedPipePeerRejectedException();
                return result;
            }
            catch { handle.Dispose(); throw; }
        }

        internal bool IsLive => !handle.IsClosed && !handle.IsInvalid && WaitForSingleObject(handle, 0) == 258;
        public void Dispose() => handle.Dispose();
    }

    public void Dispose() => process.Dispose();
}
