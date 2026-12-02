using System.Diagnostics;
using System.Drawing;
using System.Runtime.InteropServices;
using System.Windows.Forms;

namespace MagnolieOrganizer.Windows.GuiPreflight;

internal static class WindowsDesktopProbe
{
    internal static DesktopSnapshot Capture()
    {
        var snapshot = new DesktopSnapshot();
        try
        {
            using var process = Process.GetCurrentProcess();
            snapshot = snapshot with
            {
                UserInteractive = Environment.UserInteractive,
                WinFormsUserInteractive = SystemInformation.UserInteractive,
                SessionId = process.SessionId,
                RemoteSession = SystemInformation.TerminalServerSession,
                OperatingSystem = RuntimeInformation.OSDescription,
                Runtime = RuntimeInformation.FrameworkDescription,
                WinFormsVersion = typeof(Form).Assembly.GetName().Version?.ToString(),
                ProcessArchitecture = RuntimeInformation.ProcessArchitecture.ToString()
            };

            // Same process DPI setup as Magnolie, without its entry point,
            // MainForm, profile, WebView2, notifications or application services.
            ApplicationConfiguration.Initialize();
            using var form = new Form
            {
                StartPosition = FormStartPosition.CenterScreen,
                FormBorderStyle = FormBorderStyle.Sizable,
                MinimumSize = new Size(GuiPreflightPolicy.MinimumWindow.Width, GuiPreflightPolicy.MinimumWindow.Height),
                ClientSize = new Size(GuiPreflightPolicy.RequestedClient.Width, GuiPreflightPolicy.RequestedClient.Height)
            };
            var before = Size(form.ClientSize);
            // Never Show/Activate/Run the form. HWND creation is necessary:
            // #884's 1440x890 request was clamped only at this exact boundary.
            var handle = form.Handle;
            var screen = Screen.FromHandle(handle);
            snapshot = snapshot with
            {
                Window = new WindowMeasurement
                {
                    ClientBeforeHandle = before,
                    ClientAfterHandle = Size(form.ClientSize),
                    OuterAfterHandle = Size(form.Size),
                    MaxWindowTrackSize = Size(SystemInformation.MaxWindowTrackSize),
                    MonitorBounds = Rect(screen.Bounds),
                    WorkingArea = Rect(screen.WorkingArea),
                    Monitor = screen.DeviceName,
                    HighDpiMode = Application.HighDpiMode.ToString(),
                    DeviceDpi = form.DeviceDpi,
                    HandleCreated = form.IsHandleCreated,
                    Visible = form.Visible
                }
            };
        }
        catch (Exception error)
        {
            snapshot = snapshot with { MeasurementError = $"{error.GetType().Name}: {error.Message}" };
        }
        return snapshot;
    }

    private static PixelSize Size(Size value) => new(value.Width, value.Height);
    private static PixelRect Rect(Rectangle value) => new(value.X, value.Y, value.Width, value.Height);
}
