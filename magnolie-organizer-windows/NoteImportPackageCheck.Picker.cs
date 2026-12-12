using System.Runtime.InteropServices;
using System.Text;

namespace MagnolieOrganizer.Windows;

internal static partial class NoteImportPackageCheck
{
    // Win32 ownership and bounded messages are documented at:
    // https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-enumwindows
    // https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-getwindowthreadprocessid
    // https://learn.microsoft.com/windows/win32/api/winuser/nf-winuser-sendmessagetimeoutw
    // File-name controls use the documented cmb13/edt1 identifiers where exposed.
    // Modern Common Item Dialog layouts are verified at runtime, never assumed
    // equivalent to the older Explorer dialog. An unknown layout blocks acceptance.
    // https://learn.microsoft.com/windows/win32/dlgbox/open-and-save-as-dialog-boxes
    private static Task<int> SelectOwnFileAsync(nint owner, string file, CancellationToken token) => Task.Run(async () =>
    {
        var seen = new HashSet<nint>();
        var selected = false;
        DateTimeOffset? firstSeen = null;
        while (true)
        {
            token.ThrowIfCancellationRequested();
            var dialogs = OwnDialogs(owner);
            foreach (var dialog in dialogs) seen.Add(dialog);
            Require(seen.Count <= 1, "More than one owned native dialog appeared during the CSV selection.");
            if (selected && dialogs.Count == 0) return seen.Count;
            if (!selected && dialogs.Count == 1)
            {
                firstSeen ??= DateTimeOffset.UtcNow;
                var dialog = dialogs[0];
                var children = Children(dialog);
                var names = children.Where(window => WindowClass(window) == "Edit" && IsWindowVisible(window) &&
                    AncestorControl(window, dialog, 1148, 1152)).ToArray(); // cmb13 / edt1
                var buttons = children.Where(window => GetDlgCtrlID(window) == 1 && WindowClass(window) == "Button" &&
                    IsWindowVisible(window) && IsWindowEnabled(window)).ToArray(); // IDOK
                if (names.Length != 1 || buttons.Length != 1)
                {
                    // Shell controls may still be being created when the window is shown.
                    await Task.Delay(50, token);
                    continue;
                }
                if (GetForegroundWindow() != dialog)
                {
                    if (DateTimeOffset.UtcNow - firstSeen.Value > TimeSpan.FromSeconds(2))
                        throw new Blocked("The owned native file picker must be active on the interactive test desktop.");
                    await Task.Delay(50, token);
                    continue;
                }
                Require(OwnWindow(names[0]) && OwnWindow(buttons[0]) && OwnWindow(dialog), "The native controls changed process ownership.");
                Require(SendText(names[0], 0x000C, 0, file, 3, 2000, out var set) != nint.Zero && set != 0,
                    "The file-name control did not accept the fixture path."); // WM_SETTEXT
                var actual = new StringBuilder(32768);
                Require(ReadText(names[0], 0x000D, (nuint)actual.Capacity, actual, 3, 2000, out _) != nint.Zero &&
                    actual.ToString() == file, "The native file-name control did not retain the exact fixture path."); // WM_GETTEXT
                Require(PostMessage(buttons[0], 0x00F5, 0, 0), "The native Open button could not be invoked."); // BM_CLICK
                selected = true;
            }
            await Task.Delay(50, token);
        }
    }, token);

    private static bool AncestorControl(nint window, nint dialog, params int[] ids)
    {
        for (var current = window; current != nint.Zero && current != dialog; current = GetParent(current))
            if (ids.Contains(GetDlgCtrlID(current))) return true;
        return false;
    }
    private static List<nint> OwnDialogs(nint owner)
    {
        var result = new List<nint>();
        if (owner == nint.Zero) return result;
        EnumWindows((window, _) =>
        {
            if (OwnWindow(window) && IsWindowVisible(window) && WindowClass(window) == "#32770" &&
                GetAncestor(window, 3) == owner) result.Add(window); // GA_ROOTOWNER
            return true;
        }, 0);
        return result;
    }
    private static List<nint> Children(nint parent)
    {
        var result = new List<nint>();
        EnumChildWindows(parent, (window, _) => { if (OwnWindow(window)) result.Add(window); return true; }, 0);
        return result;
    }
    private static void CancelOwnDialogs(nint owner)
    {
        foreach (var dialog in OwnDialogs(owner)) PostMessage(dialog, 0x0010, 0, 0); // WM_CLOSE, failure cleanup only
    }
    private static bool OwnWindow(nint window) => GetWindowThreadProcessId(window, out var pid) != 0 && pid == (uint)Environment.ProcessId;
    private static string WindowClass(nint window)
    {
        var value = new StringBuilder(256); GetClassName(window, value, value.Capacity); return value.ToString();
    }
    private static bool InteractiveDesktop()
    {
        if (!OperatingSystem.IsWindows()) return false;
        var desktop = OpenInputDesktop(0, false, 1); // DESKTOP_READOBJECTS, same check as KdeWindowsInput
        if (desktop == nint.Zero) return false;
        try
        {
            var name = new StringBuilder(256);
            return GetUserObjectInformation(desktop, 2, name, 512, out _) && name.ToString().Equals("Default", StringComparison.OrdinalIgnoreCase);
        }
        finally { CloseDesktop(desktop); }
    }
    private delegate bool EnumerateWindow(nint window, nint state);
    [DllImport("user32.dll")] [return: MarshalAs(UnmanagedType.Bool)] private static extern bool EnumWindows(EnumerateWindow callback, nint state);
    [DllImport("user32.dll")] [return: MarshalAs(UnmanagedType.Bool)] private static extern bool EnumChildWindows(nint parent, EnumerateWindow callback, nint state);
    [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(nint window, out uint process);
    [DllImport("user32.dll")] private static extern nint GetAncestor(nint window, uint flags);
    [DllImport("user32.dll")] private static extern nint GetParent(nint window);
    [DllImport("user32.dll")] private static extern nint GetForegroundWindow();
    [DllImport("user32.dll")] private static extern int GetDlgCtrlID(nint window);
    [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetClassName(nint window, StringBuilder value, int capacity);
    [DllImport("user32.dll")] [return: MarshalAs(UnmanagedType.Bool)] private static extern bool IsWindowVisible(nint window);
    [DllImport("user32.dll")] [return: MarshalAs(UnmanagedType.Bool)] private static extern bool IsWindowEnabled(nint window);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "SendMessageTimeoutW", ExactSpelling = true, SetLastError = true)]
    private static extern nint SendText(nint window, uint message, nuint wParam, string text, uint flags, uint timeout, out nuint result);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "SendMessageTimeoutW", ExactSpelling = true, SetLastError = true)]
    private static extern nint ReadText(nint window, uint message, nuint wParam, StringBuilder text, uint flags, uint timeout, out nuint result);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "PostMessageW", ExactSpelling = true, SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)] private static extern bool PostMessage(nint window, uint message, nuint wParam, nint lParam);
    [DllImport("user32.dll", SetLastError = true)] private static extern nint OpenInputDesktop(uint flags, [MarshalAs(UnmanagedType.Bool)] bool inherit, uint access);
    [DllImport("user32.dll")] [return: MarshalAs(UnmanagedType.Bool)] private static extern bool CloseDesktop(nint desktop);
    [DllImport("user32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    [return: MarshalAs(UnmanagedType.Bool)] private static extern bool GetUserObjectInformation(nint handle, int index, StringBuilder value, uint length, out uint needed);
}
