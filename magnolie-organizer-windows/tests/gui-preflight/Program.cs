using System.Diagnostics;

namespace MagnolieOrganizer.Windows.GuiPreflight;

internal static class Program
{
    [STAThread]
    private static int Main(string[] args) => GuiPreflightCommand.Run(args,
        WindowsDesktopProbe.Capture, RunChild, Console.Out, Console.Error);

    private static int RunChild(string executable, IReadOnlyList<string> arguments, Action started)
    {
        var startInfo = new ProcessStartInfo(executable) { UseShellExecute = false };
        foreach (var argument in arguments) startInfo.ArgumentList.Add(argument);
        // Inherit account, session, desktop, working directory and environment.
        // Do not request elevation, impersonate, use a shell, or reconnect RDP.
        using var child = Process.Start(startInfo)
            ?? throw new InvalidOperationException("Der GUI-Prüfprozess konnte nicht gestartet werden.");
        try { started(); }
        finally { child.WaitForExit(); }
        return child.ExitCode;
    }
}
