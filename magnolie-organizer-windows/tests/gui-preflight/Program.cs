using System.Diagnostics;

namespace MagnolieOrganizer.Windows.GuiPreflight;

internal static class Program
{
    [STAThread]
    private static int Main(string[] args)
    {
        // Optional independent evidence even when the last stdout write stalls.
        const string key = "MAGNOLIE_GUI_TRACE";
        var path = Environment.GetEnvironmentVariable(key);
        if (path is not null) Environment.SetEnvironmentVariable(key, null);
        using var trace = path is null ? null : new StreamWriter(
            new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.Read))
            { AutoFlush = true };
        void Mark(string step) => trace?.WriteLine($"{DateTimeOffset.UtcNow:O} {step}");

        var result = GuiPreflightCommand.Run(args, WindowsDesktopProbe.Capture,
            (exe, argv, started) => RunChild(exe, argv, started, Mark),
            Console.Out, Console.Error, Mark);
        Mark("command-returned");
        return result;
    }

    private static int RunChild(string executable, IReadOnlyList<string> arguments, Action started,
        Action<string> mark)
    {
        var startInfo = new ProcessStartInfo(executable) { UseShellExecute = false };
        foreach (var argument in arguments) startInfo.ArgumentList.Add(argument);
        // Inherit account, session, desktop, working directory and environment.
        // Do not request elevation, impersonate, use a shell, or reconnect RDP.
        int code;
        using (var child = Process.Start(startInfo)
            ?? throw new InvalidOperationException("Der GUI-Prüfprozess konnte nicht gestartet werden."))
        {
            try { started(); }
            finally { child.WaitForExit(); }
            code = child.ExitCode;
            mark($"child-exit={code}");
        }
        mark("child-disposed");
        return code;
    }
}
