namespace MagnolieOrganizer.Windows.GuiPreflight;

internal sealed record PixelSize(int Width, int Height);
internal sealed record PixelRect(int X, int Y, int Width, int Height);

internal sealed record WindowMeasurement
{
    public required PixelSize ClientBeforeHandle { get; init; }
    public required PixelSize ClientAfterHandle { get; init; }
    public required PixelSize OuterAfterHandle { get; init; }
    public required PixelSize MaxWindowTrackSize { get; init; }
    public required PixelRect MonitorBounds { get; init; }
    public required PixelRect WorkingArea { get; init; }
    public required string Monitor { get; init; }
    public required string HighDpiMode { get; init; }
    public int DeviceDpi { get; init; }
    public bool HandleCreated { get; init; }
    public bool Visible { get; init; }
}

internal sealed record DesktopSnapshot
{
    public bool? UserInteractive { get; init; }
    public bool? WinFormsUserInteractive { get; init; }
    public int? SessionId { get; init; }
    public bool? RemoteSession { get; init; }
    public string? OperatingSystem { get; init; }
    public string? Runtime { get; init; }
    public string? WinFormsVersion { get; init; }
    public string? ProcessArchitecture { get; init; }
    public WindowMeasurement? Window { get; init; }
    public string? MeasurementError { get; init; }
}

internal sealed record Finding(string Code, string Message);
internal sealed record PreflightDecision(string Status, int ExitCode, IReadOnlyList<Finding> Reasons);

internal static class GuiPreflightPolicy
{
    // Bound to MainForm's fresh-profile defaults and UiSelfTest's existing
    // assertion. The host tests detect drift; no application assembly is loaded.
    internal static readonly PixelSize RequestedClient = new(1440, 890);
    internal static readonly PixelSize MinimumWindow = new(980, 640);
    internal static readonly PixelSize RequiredClient = new(1200, 700);

    internal static PreflightDecision Evaluate(DesktopSnapshot snapshot)
    {
        var reasons = new List<Finding>();
        var invalid = false;
        void Error(string code, string message)
        {
            invalid = true;
            reasons.Add(new(code, message));
        }

        if (snapshot.UserInteractive is null || snapshot.WinFormsUserInteractive is null ||
            snapshot.SessionId is null or < 0)
            Error("SESSION_MEASUREMENT_FAILED", "Interaktivität und Prozesssitzung konnten nicht vollständig ermittelt werden.");
        if (snapshot.UserInteractive is false || snapshot.WinFormsUserInteractive is false)
            reasons.Add(new("NON_INTERACTIVE_SESSION", "Der Prozess läuft nicht interaktiv; ein vollständiger GUI-Lauf mit Handbuchfenster ist hier nicht möglich."));
        else if (snapshot.SessionId == 0)
            reasons.Add(new("SERVICE_SESSION", "Session 0 ist kein interaktiver Windows-Testdesktop."));

        if (snapshot.MeasurementError is not null)
            Error("MEASUREMENT_FAILED", snapshot.MeasurementError);

        if (snapshot.Window is not { } window)
            Error("WINDOW_MEASUREMENT_MISSING", "Die tatsächliche Clientfläche nach HWND-Erzeugung ist nicht belegt.");
        else
        {
            var client = window.ClientAfterHandle;
            var outer = window.OuterAfterHandle;
            var area = window.WorkingArea;
            if (!window.HandleCreated || window.Visible || window.DeviceDpi <= 0 ||
                window.HighDpiMode != "PerMonitorV2" ||
                client.Width <= 0 || client.Height <= 0 ||
                outer.Width < client.Width || outer.Height < client.Height ||
                area.Width <= 0 || area.Height <= 0 ||
                window.MonitorBounds.Width <= 0 || window.MonitorBounds.Height <= 0)
                Error("WINDOW_MEASUREMENT_INVALID", "HWND-, DPI- oder Größenmessung ist unvollständig oder widersprüchlich.");
            else
            {
                if (client.Width < RequiredClient.Width || client.Height < RequiredClient.Height)
                    reasons.Add(new("CLIENT_AREA_TOO_SMALL",
                        $"WinForms bietet nach HWND-Erzeugung {client.Width}×{client.Height} Clientpixel; benötigt werden mindestens {RequiredClient.Width}×{RequiredClient.Height}."));

                // Use the selected monitor and measured frame, never the sum of
                // multiple monitors or a guessed fixed title-bar/DPI allowance.
                var requiredWidth = (long)RequiredClient.Width + outer.Width - client.Width;
                var requiredHeight = (long)RequiredClient.Height + outer.Height - client.Height;
                if (area.Width < requiredWidth || area.Height < requiredHeight)
                    reasons.Add(new("WORK_AREA_TOO_SMALL",
                        $"Die Arbeitsfläche des Probe-Monitors ({area.Width}×{area.Height}) bietet mit dem gemessenen Fensterrahmen nicht die benötigten {RequiredClient.Width}×{RequiredClient.Height} Clientpixel."));
            }
        }

        return new(invalid ? "ERROR" : reasons.Count == 0 ? "READY" : "BLOCKED",
            invalid ? 1 : reasons.Count == 0 ? 0 : 2, reasons);
    }
}
