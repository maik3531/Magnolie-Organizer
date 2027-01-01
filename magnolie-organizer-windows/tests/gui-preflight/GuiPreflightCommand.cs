using System.Text;
using System.Text.Json;

namespace MagnolieOrganizer.Windows.GuiPreflight;

internal sealed class GuiPreflightReport
{
    public string Schema { get; } = "magnolie.windows-gui-preflight.v1";
    public DateTimeOffset MeasuredAtUtc { get; } = DateTimeOffset.UtcNow;
    public string GuiAcceptance { get; } = "not-assessed";
    public PixelSize RequestedClient { get; } = GuiPreflightPolicy.RequestedClient;
    public PixelSize RequiredClient { get; } = GuiPreflightPolicy.RequiredClient;
    public PixelSize MinimumWindow { get; } = GuiPreflightPolicy.MinimumWindow;
    public string Status { get; set; } = "ERROR";
    public string Phase { get; set; } = "arguments";
    public int? ExitCode { get; set; } = 1;
    public IReadOnlyList<Finding> Reasons { get; set; } = Array.Empty<Finding>();
    public DesktopSnapshot? Snapshot { get; set; }
    public bool ChildRequested { get; set; }
    public bool ChildStarted { get; set; }
    public int? ChildExitCode { get; set; }
}

internal static class GuiPreflightCommand
{
    private static readonly JsonSerializerOptions JsonOptions = new() { PropertyNamingPolicy = JsonNamingPolicy.CamelCase };

    internal static int Run(string[] args, Func<DesktopSnapshot> capture,
        Func<string, IReadOnlyList<string>, Action, int> runChild, TextWriter output, TextWriter error,
        Action<string>? trace = null)
    {
        if (args.Length == 1 && args[0] == "--help")
        {
            output.WriteLine("GuiPreflight [--report <neue.json>] [--run <absolute.exe> [Argumente...]]");
            output.WriteLine("READY/0 = Voraussetzungen erfüllt; BLOCKED/2 = Umgebung ungeeignet; ERROR/1 = Prüffehler.");
            output.WriteLine("--run startet nur nach READY und reicht den Kind-Exitcode weiter. READY ist keine GUI-Abnahme.");
            return 0;
        }

        var report = new GuiPreflightReport();
        FileStream? reportFile = null;
        var reportingFailed = false;
        void Fail(string code, string message)
        {
            report.Status = "ERROR";
            report.ExitCode = 1;
            report.Reasons = report.Reasons.Append(new Finding(code, message)).ToArray();
        }

        bool Emit()
        {
            try
            {
                var json = JsonSerializer.Serialize(report, JsonOptions);
                if (reportFile is not null)
                {
                    var bytes = Encoding.UTF8.GetBytes(json + "\n");
                    reportFile.Position = 0;
                    reportFile.Write(bytes);
                    reportFile.SetLength(bytes.Length);
                    trace?.Invoke(report.Phase + ":report-flush-start");
                    reportFile.Flush(flushToDisk: true);
                    trace?.Invoke(report.Phase + ":report-flushed");
                }
                // This copy survives Build.ps1's deliberate staging cleanup.
                output.WriteLine("MAGNOLIE_GUI_PREFLIGHT " + json);
                trace?.Invoke(report.Phase + ":stdout-flush-start");
                output.Flush();
                trace?.Invoke(report.Phase + ":stdout-flushed");
                return true;
            }
            catch (Exception exception) when (exception is IOException or UnauthorizedAccessException or NotSupportedException or ObjectDisposedException)
            {
                reportingFailed = true;
                Fail("REPORT_WRITE_FAILED", $"Prüfbericht konnte nicht geschrieben werden: {exception.GetType().Name}.");
                // Publish the corrected result if stdout is still usable. A
                // failed report flush must never leave READY as the last record.
                try
                {
                    output.WriteLine("MAGNOLIE_GUI_PREFLIGHT " + JsonSerializer.Serialize(report, JsonOptions));
                    output.Flush();
                }
                catch (Exception diagnostic) when (diagnostic is IOException or UnauthorizedAccessException or NotSupportedException or ObjectDisposedException) { }
                try { error.WriteLine("GUI-Vorprüfung ERROR: Prüfbericht konnte nicht geschrieben werden."); }
                catch (Exception diagnostic) when (diagnostic is IOException or UnauthorizedAccessException or NotSupportedException or ObjectDisposedException) { }
                return false;
            }
        }

        try
        {
            var options = Parse(args);
            report.ChildRequested = options.Executable is not null;
            if (options.ReportPath is not null)
            {
                // A report must never overwrite a package, existing evidence or
                // another user's file. Keep this one owned handle for updates.
                report.Phase = "report";
                reportFile = new FileStream(options.ReportPath, FileMode.CreateNew,
                    FileAccess.Write, FileShare.Read);
            }

            report.Phase = "preflight";
            report.Snapshot = capture();
            var decision = GuiPreflightPolicy.Evaluate(report.Snapshot);
            report.Status = decision.Status;
            report.ExitCode = decision.ExitCode;
            report.Reasons = decision.Reasons;
            report.Phase = "preflight-complete";
            if (!Emit()) return 1;
            if (decision.ExitCode != 0 || options.Executable is null)
                return decision.ExitCode;

            report.Phase = "test-starting";
            report.ExitCode = null;
            if (!Emit()) return 1; // No child without a writable preflight record.
            var childExit = runChild(options.Executable, options.Arguments, () =>
            {
                report.Phase = "test-running";
                report.ChildStarted = true;
                // A reporting error must not abandon an already started child.
                // Wait for its result; the final wrapper result remains ERROR.
                Emit();
            });
            if (!report.ChildStarted)
                throw new InvalidOperationException("Der Start des GUI-Prüfprozesses wurde nicht bestätigt.");
            report.ChildExitCode = childExit;
            report.Phase = "test-completed";
            report.ExitCode = reportingFailed ? 1 : childExit;
            if (!Emit()) return 1;
            return report.ExitCode.Value;
        }
        catch (Exception exception)
        {
            var code = report.Phase switch
            {
                "arguments" => "INVALID_ARGUMENTS",
                "report" => "REPORT_CREATE_FAILED",
                "preflight" => "MEASUREMENT_FAILED",
                _ => "TEST_EXECUTION_FAILED"
            };
            Fail(code, $"{exception.GetType().Name}: {exception.Message}");
            Emit();
            return 1;
        }
        finally
        {
            reportFile?.Dispose();
            if (reportFile is not null) trace?.Invoke("report-disposed");
        }
    }

    private sealed record Options(string? ReportPath, string? Executable, IReadOnlyList<string> Arguments);

    private static Options Parse(string[] args)
    {
        string? reportPath = null;
        for (var index = 0; index < args.Length; index++)
        {
            if (args[index] == "--report" && reportPath is null)
            {
                if (++index == args.Length || string.IsNullOrWhiteSpace(args[index]) || args[index].StartsWith("--", StringComparison.Ordinal))
                    throw new ArgumentException("--report benötigt einen neuen JSON-Dateipfad.");
                reportPath = Path.GetFullPath(args[index]);
                continue;
            }
            if (args[index] == "--run")
            {
                if (++index == args.Length || !Path.IsPathFullyQualified(args[index]) || !File.Exists(args[index]))
                    throw new ArgumentException("--run benötigt einen absoluten Pfad zu einem vorhandenen Prüfprogramm.");
                return new(reportPath, args[index], args.Skip(index + 1).ToArray());
            }
            throw new ArgumentException("Unbekannte oder doppelte Vorprüfungsoption; siehe --help.");
        }
        return new(reportPath, null, Array.Empty<string>());
    }
}
