using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Runtime.Versioning;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

// Narrow readiness check, not a complete authentication protocol.
// Restart Manager identifies current resource users, not the exclusive handle.
[SupportedOSPlatform("windows")]
internal sealed class ManagedAccountStartPeer : IDisposable
{
    private readonly ManagedPipePeer host;
    private readonly ManagedPipePeer.BrowserProcess browser;
    private readonly string profile;
    private ManagedAccountStartPeer(ManagedPipePeer host, ManagedPipePeer.BrowserProcess browser, string profile)
    { this.host = host; this.browser = browser; this.profile = profile; }

    internal static ManagedAccountStartPeer Capture(ManagedPipePeer host, NamedPipeClientStream pipe,
        string profile, string packagedRuntime, bool preferInstalled, string? expectedBrowser, CancellationToken token)
    {
        ManagedPipePeer.BrowserProcess? browser = null;
        try
        {
            token.ThrowIfCancellationRequested();
            ManagedInternetAccounts.ValidateOwnedProfile(profile);
            browser = ManagedPipePeer.BrowserProcess.Open(host.DirectParentPid(pipe), host.CreationFileTime);
            if ((expectedBrowser is not null && !SamePath(browser.ImagePath, expectedBrowser)) ||
                !ManagedAccountRuntimeUpdater.IsAdmittedRunningRuntime(profile, packagedRuntime, browser.ImagePath, preferInstalled))
                throw new ManagedPipePeerRejectedException();
            var result = new ManagedAccountStartPeer(host, browser, profile);
            result.VerifyLiveProfile(pipe, token);
            return result;
        }
        catch (Exception error) when (IsObservationFailure(error))
        {
            browser?.Dispose();
            if (error is ManagedPipePeerRejectedException) throw;
            throw new ManagedPipePeerRejectedException(error);
        }
        catch { browser?.Dispose(); throw; }
    }

    private static bool IsObservationFailure(Exception error) =>
        error is IOException or InvalidDataException or UnauthorizedAccessException or InvalidOperationException
            or ArgumentException or JsonException or NotSupportedException;

    private static bool SamePath(string? first, string second) =>
        first is not null && Path.IsPathFullyQualified(first) && Path.IsPathFullyQualified(second) &&
        string.Equals(Path.TrimEndingDirectorySeparator(Path.GetFullPath(first)),
            Path.TrimEndingDirectorySeparator(Path.GetFullPath(second)), StringComparison.OrdinalIgnoreCase);

    private void VerifyLiveProfile(NamedPipeClientStream pipe, CancellationToken token)
    {
        token.ThrowIfCancellationRequested();
        ManagedInternetAccounts.ValidateOwnedProfile(profile);
        var file = Path.Combine(profile, "parent.lock");
        if (!host.IsLiveOn(pipe) || !browser.IsLive || !File.Exists(file) ||
            (File.GetAttributes(file) & FileAttributes.ReparsePoint) != 0 ||
            !ManagedInternetAccounts.ProfileIsLocked(profile) ||
            !ContainsFileUser(file, browser.Pid, browser.Creation) ||
            !host.IsLiveOn(pipe) || !browser.IsLive)
            throw new ManagedPipePeerRejectedException();
        token.ThrowIfCancellationRequested();
    }

    internal void VerifyResponse(NamedPipeClientStream pipe, JsonObject response, CancellationToken token)
    {
        try
        {
            if (response["managed"]?.GetValue<bool>() != true ||
                response["pid"]?.GetValue<int>() != (int)browser.Pid ||
                !SamePath(response["profile"]?.GetValue<string>(), profile))
                throw new ManagedPipePeerRejectedException();
            VerifyLiveProfile(pipe, token);
        }
        catch (Exception error) when (IsObservationFailure(error))
        {
            if (error is ManagedPipePeerRejectedException) throw;
            throw new ManagedPipePeerRejectedException(error);
        }
    }

    [StructLayout(LayoutKind.Sequential)]
    private struct RmProcess
    {
        public uint Pid, StartLow, StartHigh;
        public long Creation => unchecked((long)(((ulong)StartHigh << 32) | StartLow));
    }

    [StructLayout(LayoutKind.Sequential, CharSet = CharSet.Unicode)]
    private struct RmProcessInfo
    {
        public RmProcess Process;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 256)] public string AppName;
        [MarshalAs(UnmanagedType.ByValTStr, SizeConst = 64)] public string ServiceName;
        public uint AppType, AppStatus, SessionId;
        [MarshalAs(UnmanagedType.Bool)] public bool Restartable;
    }

    [DllImport("rstrtmgr.dll", CharSet = CharSet.Unicode)]
    private static extern uint RmStartSession(out uint session, uint flags, StringBuilder key);
    [DllImport("rstrtmgr.dll")]
    private static extern uint RmEndSession(uint session);
    [DllImport("rstrtmgr.dll", CharSet = CharSet.Unicode)]
    private static extern uint RmRegisterResources(uint session, uint files,
        [MarshalAs(UnmanagedType.LPArray, ArraySubType = UnmanagedType.LPWStr)] string[] paths,
        uint processes, nint processList, uint services, nint serviceList);
    [DllImport("rstrtmgr.dll")]
    private static extern uint RmGetList(uint session, out uint needed, ref uint count, nint list, ref uint reasons);

    // Read-only, bounded list capacity/retries. Unknown/error fails closed.
    private static bool ContainsFileUser(string file, uint pid, long creation)
    {
        if (RmStartSession(out var session, 0, new StringBuilder(33)) != 0) return false;
        try
        {
            if (RmRegisterResources(session, 1, [Path.GetFullPath(file)], 0, 0, 0, 0) != 0) return false;
            uint count = 0, reasons = 0;
            var error = RmGetList(session, out var needed, ref count, 0, ref reasons);
            int size = Marshal.SizeOf<RmProcessInfo>();
            for (int attempt = 0; attempt < 4 && error == 234; attempt++)
            {
                if (needed == 0 || needed > 256) return false;
                count = needed;
                uint capacity = count;
                nint buffer = Marshal.AllocHGlobal(checked(size * (int)capacity));
                try
                {
                    error = RmGetList(session, out needed, ref count, buffer, ref reasons);
                    if (error == 234) continue;
                    if (error != 0 || count > capacity) return false;
                    for (int i = 0; i < (int)count; i++)
                    {
                        var item = Marshal.PtrToStructure<RmProcessInfo>(buffer + checked(i * size));
                        if (item.Process.Pid == pid && item.Process.Creation == creation) return true;
                    }
                    return false;
                }
                finally { Marshal.FreeHGlobal(buffer); }
            }
            return false;
        }
        finally { _ = RmEndSession(session); }
    }

    public void Dispose() => browser.Dispose();
}
