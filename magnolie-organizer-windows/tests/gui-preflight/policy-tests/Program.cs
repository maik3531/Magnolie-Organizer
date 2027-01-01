using System.Text.Json;
using System.Text.RegularExpressions;
using System.Xml.Linq;
using MagnolieOrganizer.Windows.GuiPreflight;

internal static class Program
{
    private static int passed;
    private static int failed;
    private static int assertions;

    private static int Main(string[] args)
    {
        if (args.Length != 0 && (args.Length != 2 || args[0] != "--source-root"))
        {
            Console.Error.WriteLine("Usage: GuiPreflight.PolicyTests [--source-root <Windows-source-or-repository-root>]");
            return 1;
        }

        var sourceRoot = FindWindowsRoot(args.Length == 2 ? args[1] : Directory.GetCurrentDirectory())
            ?? FindWindowsRoot(AppContext.BaseDirectory);
        Test("ready snapshot is eligibility, not acceptance", () => Expect(Ready(), "READY", 0));
        Test("issue 884 records both noninteractive and undersized desktop", () =>
        {
            var decision = Expect(Ready() with
            {
                UserInteractive = false, WinFormsUserInteractive = false, SessionId = 0,
                Window = Geometry(1028, 749, 16, 39, 1024, 768)
            }, "BLOCKED", 2, "NON_INTERACTIVE_SESSION", "CLIENT_AREA_TOO_SMALL", "WORK_AREA_TOO_SMALL");
            Check(decision.Reasons.Count == 3, "The known failure must preserve its independent causes.");
        });
        Test("Environment interactivity independently blocks", () => Expect(Ready() with { UserInteractive = false }, "BLOCKED", 2, "NON_INTERACTIVE_SESSION"));
        Test("WinForms interactivity independently blocks", () => Expect(Ready() with { WinFormsUserInteractive = false }, "BLOCKED", 2, "NON_INTERACTIVE_SESSION"));
        Test("session zero never qualifies even when flags disagree", () => Expect(Ready() with { SessionId = 0 }, "BLOCKED", 2, "SERVICE_SESSION"));
        Test("remote interactive session is not categorically rejected", () => Expect(Ready() with { RemoteSession = true }, "READY", 0));

        foreach (var (width, height, status) in new[]
        {
            (1199, 700, "BLOCKED"), (1200, 699, "BLOCKED"), (1199, 699, "BLOCKED"),
            (1200, 700, "READY"), (1440, 890, "READY")
        })
        {
            Test($"client boundary {width}x{height}", () => Expect(Ready() with
            { Window = Geometry(width, height) }, status, status == "READY" ? 0 : 2,
                status == "READY" ? Array.Empty<string>() : ["CLIENT_AREA_TOO_SMALL"]));
        }
        Test("exact work area including measured frame qualifies", () => Expect(Ready() with
        { Window = Geometry(1200, 700, 16, 39, 1216, 739) }, "READY", 0));
        Test("work area one pixel too narrow blocks", () => Expect(Ready() with
        { Window = Geometry(1200, 700, 16, 39, 1215, 739) }, "BLOCKED", 2, "WORK_AREA_TOO_SMALL"));
        Test("work area one pixel too short blocks", () => Expect(Ready() with
        { Window = Geometry(1200, 700, 16, 39, 1216, 738) }, "BLOCKED", 2, "WORK_AREA_TOO_SMALL"));
        Test("large track extent does not combine monitor work areas", () => Expect(Ready() with
        { Window = Geometry(1440, 890, 16, 39, 1024, 768) with { MaxWindowTrackSize = new(3860, 1100) } },
            "BLOCKED", 2, "WORK_AREA_TOO_SMALL"));
        Test("negative monitor origin remains valid", () => Expect(Ready() with
        { Window = Geometry() with { MonitorBounds = new(-1920, -100, 1920, 1080), WorkingArea = new(-1920, -100, 1920, 1040) } }, "READY", 0));
        Test("high DPI uses measured frame, not fixed 96-DPI margin", () => Expect(Ready() with
        { Window = Geometry(1200, 700, 32, 78, 1232, 778) with { DeviceDpi = 192 } }, "READY", 0));
        Test("high DPI frame cannot be silently ignored", () => Expect(Ready() with
        { Window = Geometry(1200, 700, 32, 78, 1216, 739) with { DeviceDpi = 192 } }, "BLOCKED", 2, "WORK_AREA_TOO_SMALL"));
        Test("large frame arithmetic does not wrap into readiness", () => Expect(Ready() with
        { Window = Geometry(1, 1, int.MaxValue - 1, int.MaxValue - 1, 1920, 1040) },
            "BLOCKED", 2, "CLIENT_AREA_TOO_SMALL", "WORK_AREA_TOO_SMALL"));

        foreach (var (name, snapshot) in new (string, DesktopSnapshot)[]
        {
            ("missing Environment flag", Ready() with { UserInteractive = null }),
            ("missing WinForms flag", Ready() with { WinFormsUserInteractive = null }),
            ("missing session", Ready() with { SessionId = null }),
            ("negative session", Ready() with { SessionId = -1 })
        })
            Test(name, () => Expect(snapshot, "ERROR", 1, "SESSION_MEASUREMENT_FAILED"));
        Test("missing window measurement is error", () => Expect(Ready() with { Window = null }, "ERROR", 1, "WINDOW_MEASUREMENT_MISSING"));
        Test("recorded measurement failure overrides blocked result", () => Expect(Ready() with
        { UserInteractive = false, MeasurementError = "Native probe failed." }, "ERROR", 1, "MEASUREMENT_FAILED", "NON_INTERACTIVE_SESSION"));
        foreach (var (name, window) in new (string, WindowMeasurement)[]
        {
            ("no HWND", Geometry() with { HandleCreated = false }),
            ("visible probe", Geometry() with { Visible = true }),
            ("missing DPI", Geometry() with { DeviceDpi = 0 }),
            ("wrong DPI mode", Geometry() with { HighDpiMode = "SystemAware" }),
            ("zero client width", Geometry() with { ClientAfterHandle = new(0, 890) }),
            ("negative client height", Geometry() with { ClientAfterHandle = new(1440, -1) }),
            ("outer width smaller than client", Geometry() with { OuterAfterHandle = new(1439, 929) }),
            ("outer height smaller than client", Geometry() with { OuterAfterHandle = new(1456, 889) }),
            ("missing work width", Geometry() with { WorkingArea = new(0, 0, 0, 1040) }),
            ("negative work height", Geometry() with { WorkingArea = new(0, 0, 1920, -1) }),
            ("missing monitor bounds", Geometry() with { MonitorBounds = new(0, 0, 0, 0) })
        })
            Test(name, () => Expect(Ready() with { Window = window }, "ERROR", 1, "WINDOW_MEASUREMENT_INVALID"));

        Test("CLI blocked environment never launches a target", () =>
        {
            using var c = new CommandCase { Snapshot = Ready() with { UserInteractive = false } };
            Check(c.Run() == 2 && c.Captures == 1 && c.Launches == 0, "BLOCKED must stop the child.");
            c.ExpectLast("BLOCKED", "preflight-complete", "NON_INTERACTIVE_SESSION");
        });
        Test("CLI malformed snapshot never launches", () =>
        {
            using var c = new CommandCase { Snapshot = Ready() with { Window = null } };
            Check(c.Run() == 1 && c.Launches == 0, "ERROR must stop the child.");
            c.ExpectLast("ERROR", "preflight-complete", "WINDOW_MEASUREMENT_MISSING");
        });
        Test("CLI capture exception is reported before launch", () =>
        {
            using var c = new CommandCase { CaptureFailure = new InvalidOperationException("synthetic capture failure") };
            Check(c.Run() == 1 && c.Launches == 0, "Capture failure must stop the child.");
            c.ExpectLast("ERROR", "preflight", "MEASUREMENT_FAILED");
        });
        Test("CLI ready without run only reports eligibility", () =>
        {
            using var c = new CommandCase();
            Check(c.Run([]) == 0 && c.Captures == 1 && c.Launches == 0, "Standalone preflight cannot start a child.");
            c.ExpectLast("READY", "preflight-complete");
            Check(!c.Last.GetProperty("childRequested").GetBoolean(), "No child requested.");
        });
        Test("help does not capture or launch", () =>
        {
            using var c = new CommandCase();
            Check(c.Run(["--help"]) == 0 && c.Captures == 0 && c.Launches == 0, "Help must be side-effect free.");
        });
        foreach (var arguments in new[]
        {
            new[] { "--unknown" }, new[] { "--report" }, new[] { "--report", "" },
            new[] { "--report", "--run" }, new[] { "--run" }, new[] { "--run", "relative.exe" },
            new[] { "--help", "--unknown" }
        })
            Test("invalid arguments: " + string.Join(" ", arguments.Select(a => a == "" ? "<empty>" : a)), () =>
            {
                using var c = new CommandCase();
                Check(c.Run(arguments) == 1 && c.Captures == 0 && c.Launches == 0, "Invalid options must stop before capture.");
                c.ExpectLast("ERROR", "arguments", "INVALID_ARGUMENTS");
            });
        Test("nonexistent absolute target is rejected before capture", () =>
        {
            using var c = new CommandCase();
            Check(c.Run(["--run", Path.Combine(c.Root, "missing.exe")]) == 1 && c.Captures == 0 && c.Launches == 0, "Target must exist.");
            c.ExpectLast("ERROR", "arguments", "INVALID_ARGUMENTS");
        });
        Test("duplicate report argument cannot create evidence", () =>
        {
            using var c = new CommandCase();
            var report = Path.Combine(c.Root, "duplicate.json");
            Check(c.Run(["--report", report, "--report", report]) == 1 && c.Captures == 0 && c.Launches == 0 && !File.Exists(report), "Duplicate report argument must fail before creation.");
        });
        Test("existing report bytes survive without capture or launch", () =>
        {
            using var c = new CommandCase();
            var report = Path.Combine(c.Root, "existing.json");
            var original = new byte[] { 0, 13, 10, 255, 65 };
            File.WriteAllBytes(report, original);
            Check(c.Run(["--report", report, "--run", c.Target]) == 1 && c.Captures == 0 && c.Launches == 0, "Existing report cannot be overwritten.");
            Check(File.ReadAllBytes(report).SequenceEqual(original), "Existing evidence bytes changed.");
            c.ExpectLast("ERROR", "report", "REPORT_CREATE_FAILED");
        });
        Test("report creation failure prevents capture and launch", () =>
        {
            using var c = new CommandCase();
            Check(c.Run(["--report", Path.Combine(c.Root, "missing", "new.json"), "--run", c.Target]) == 1 && c.Captures == 0 && c.Launches == 0, "Missing report parent must fail closed.");
            c.ExpectLast("ERROR", "report", "REPORT_CREATE_FAILED");
        });
        foreach (var exitCode in new[] { 0, 2, 7, 17, 42 })
            Test($"child exit {exitCode} is preserved without claiming GUI acceptance", () =>
            {
                using var c = new CommandCase { ChildExitCode = exitCode };
                var reportPath = Path.Combine(c.Root, "result.json");
                Check(c.Run(["--report", reportPath, "--run", c.Target]) == exitCode, "Child exit code changed.");
                Check(c.Launches == 1 && c.Completed, "Child must launch once and complete.");
                c.ExpectLast("READY", "test-completed");
                Check(c.Trace.TakeLast(5).SequenceEqual(["test-completed:report-flush-start",
                    "test-completed:report-flushed", "test-completed:stdout-flush-start",
                    "test-completed:stdout-flushed", "report-disposed"]), "Final flush/dispose order changed.");
                Check(c.Last.GetProperty("childStarted").GetBoolean() && c.Last.GetProperty("childExitCode").GetInt32() == exitCode, "Child execution facts missing.");
                Check(c.Records.Select(r => r.GetProperty("phase").GetString()).SequenceEqual(["preflight-complete", "test-starting", "test-running", "test-completed"]), "Execution phase sequence changed.");
                using var file = JsonDocument.Parse(File.ReadAllText(reportPath));
                Check(file.RootElement.GetProperty("phase").GetString() == "test-completed" && file.RootElement.GetProperty("exitCode").GetInt32() == exitCode, "Final report must contain child's result.");
                Check(file.RootElement.GetProperty("guiAcceptance").GetString() == "not-assessed", "Report must not upgrade child success into acceptance.");
            });
        Test("child target and each argument are preserved exactly", () =>
        {
            using var c = new CommandCase();
            string[] forwarded = ["--ui-self-test", "space inside", "\"quoted\"", "", "Grüße 日本語", "--report", "child report.json"];
            Check(c.Run(["--run", c.Target, .. forwarded]) == 0 && c.Launches == 1, "Expected one launch.");
            Check(c.LaunchedTarget == c.Target && c.LaunchedArguments.SequenceEqual(forwarded), "Target or argument boundary was changed.");
            Check(!File.Exists(Path.Combine(c.Root, "child report.json")), "--report after --run belongs exclusively to the child.");
        });
        Test("launch exception remains a wrapper error", () =>
        {
            using var c = new CommandCase { LaunchFailure = new IOException("synthetic launch failure") };
            Check(c.Run() == 1 && c.Launches == 1 && !c.Completed, "Failed launch cannot become success.");
            c.ExpectLast("ERROR", "test-starting", "TEST_EXECUTION_FAILED");
            Check(!c.Last.GetProperty("childStarted").GetBoolean(), "Failed launch must not claim child started.");
        });
        Test("unconfirmed child start is rejected", () =>
        {
            using var c = new CommandCase { ConfirmStarted = false };
            Check(c.Run() == 1, "Unconfirmed launch cannot become success.");
            c.ExpectLast("ERROR", "test-starting", "TEST_EXECUTION_FAILED");
        });
        foreach (var failedWrite in new[] { 1, 2 })
            Test($"report write {failedWrite} failure prevents child launch", () =>
            {
                using var c = new CommandCase { Output = new FaultingWriter(failedWrite) };
                Check(c.Run() == 1 && c.Launches == 0, "No child may start without its preflight evidence.");
            });
        foreach (var failedWrite in new[] { 3, 4 })
            Test($"report write {failedWrite} failure still waits for started child", () =>
            {
                using var c = new CommandCase { Output = new FaultingWriter(failedWrite), ChildExitCode = 17 };
                Check(c.Run() == 1 && c.Launches == 1 && c.Completed, "Reporting failure cannot abandon a child or report success.");
                if (failedWrite == 3)
                {
                    c.ExpectLast("ERROR", "test-completed", "REPORT_WRITE_FAILED");
                    Check(c.Last.GetProperty("childExitCode").GetInt32() == 17, "Completed child's result must survive report error.");
                }
            });
        Test("simultaneous output and diagnostic failure cannot abandon child", () =>
        {
            using var c = new CommandCase { Output = new FaultingWriter(3), Errors = new FaultingWriter(1), ChildExitCode = 9 };
            Check(c.Run() == 1 && c.Launches == 1 && c.Completed, "Closed stdout and stderr must not interrupt the wait for a started child.");
        });
        Test("report timestamps are UTC and include evidence schema", () =>
        {
            using var c = new CommandCase();
            var before = DateTimeOffset.UtcNow;
            Check(c.Run([]) == 0, "Expected standalone readiness.");
            var measured = c.Last.GetProperty("measuredAtUtc").GetDateTimeOffset();
            Check(measured.Offset == TimeSpan.Zero && measured >= before && measured <= DateTimeOffset.UtcNow, "Timestamp must belong to this UTC run.");
            Check(c.Last.GetProperty("schema").GetString() == "magnolie.windows-gui-preflight.v1", "Evidence schema not identified.");
        });

        Test("source discovery supports repository and standalone archive layouts", () =>
        {
            using var c = new CommandCase();
            var repository = Path.Combine(c.Root, "repository");
            var windows = Path.Combine(repository, "magnolie-organizer-windows");
            var archive = Path.Combine(c.Root, "Magnolie-Organizer-Windows-Source");
            foreach (var root in new[] { windows, archive })
            {
                Directory.CreateDirectory(Path.Combine(root, "tests", "nested"));
                File.WriteAllText(Path.Combine(root, "MagnolieOrganizer.Windows.csproj"), "<Project />");
            }
            Check(FindWindowsRoot(repository) == windows, "Monorepo lookup failed.");
            Check(FindWindowsRoot(Path.Combine(windows, "tests", "nested")) == windows, "Nested monorepo lookup failed.");
            Check(FindWindowsRoot(archive) == archive, "Standalone source lookup failed.");
            Check(FindWindowsRoot(Path.Combine(archive, "tests", "nested")) == archive, "Nested standalone lookup failed.");
        });
        Test("probe constants remain bound to actual product source", () =>
        {
            Check(sourceRoot is not null, "Cannot find Windows product source; use --source-root.");
            VerifySourceContract(sourceRoot!);
        });

        Console.WriteLine($"GUI-PREFLIGHT-HOST-TESTS: {passed} passed, {failed} failed, {assertions} assertions; native GUI not executed.");
        return failed == 0 ? 0 : 1;
    }

    private static DesktopSnapshot Ready() => new()
    {
        UserInteractive = true, WinFormsUserInteractive = true, SessionId = 1,
        RemoteSession = false, Window = Geometry()
    };

    private static WindowMeasurement Geometry(int width = 1440, int height = 890,
        int frameWidth = 16, int frameHeight = 39, int workWidth = 1920, int workHeight = 1040) => new()
    {
        ClientBeforeHandle = new(1440, 890), ClientAfterHandle = new(width, height),
        OuterAfterHandle = new(width + frameWidth, height + frameHeight),
        MaxWindowTrackSize = new(1940, 1100), MonitorBounds = new(0, 0, 1920, 1080),
        WorkingArea = new(0, 0, workWidth, workHeight), Monitor = "synthetic-selected-monitor",
        HighDpiMode = "PerMonitorV2", DeviceDpi = 96, HandleCreated = true, Visible = false
    };

    private static PreflightDecision Expect(DesktopSnapshot snapshot, string status, int exitCode, params string[] reasons)
    {
        var decision = GuiPreflightPolicy.Evaluate(snapshot);
        Check(decision.Status == status && decision.ExitCode == exitCode,
            $"Expected {status}/{exitCode}, got {decision.Status}/{decision.ExitCode}.");
        foreach (var reason in reasons)
            Check(decision.Reasons.Any(r => r.Code == reason), "Missing reason: " + reason);
        if (status == "READY") Check(decision.Reasons.Count == 0, "Readiness cannot hide unresolved findings.");
        return decision;
    }

    private static void Check(bool condition, string message)
    {
        assertions++;
        if (!condition) throw new InvalidOperationException(message);
    }

    private static void Test(string name, Action body)
    {
        try { body(); passed++; Console.WriteLine("PASS " + name); }
        catch (Exception error) { failed++; Console.Error.WriteLine("FAIL " + name + ": " + error.Message); }
    }

    private static string? FindWindowsRoot(string start)
    {
        for (var directory = new DirectoryInfo(Path.GetFullPath(start)); directory is not null; directory = directory.Parent)
        {
            if (File.Exists(Path.Combine(directory.FullName, "MagnolieOrganizer.Windows.csproj"))) return directory.FullName;
            var nested = Path.Combine(directory.FullName, "magnolie-organizer-windows");
            if (File.Exists(Path.Combine(nested, "MagnolieOrganizer.Windows.csproj"))) return nested;
        }
        return null;
    }

    private static void VerifySourceContract(string root)
    {
        var mainForm = File.ReadAllText(Path.Combine(root, "MainForm.cs"));
        var selfTest = File.ReadAllText(Path.Combine(root, "UiSelfTest.cs"));
        PixelSize ReadSize(string property)
        {
            var match = Regex.Match(mainForm, @"\b" + property + @"\s*=\s*new\s+Size\(\s*(\d+)\s*,\s*(\d+)\s*\)");
            Check(match.Success, "Cannot locate product " + property + "; review the independent probe contract.");
            return new(int.Parse(match.Groups[1].Value), int.Parse(match.Groups[2].Value));
        }
        Check(ReadSize("ClientSize") == GuiPreflightPolicy.RequestedClient, "Product initial client size changed; update and revalidate the probe.");
        Check(ReadSize("MinimumSize") == GuiPreflightPolicy.MinimumWindow, "Product minimum window size changed; update and revalidate the probe.");
        Check(Regex.IsMatch(mainForm, @"StartPosition\s*=\s*FormStartPosition\.CenterScreen\s*;"), "Product starting monitor policy changed.");
        var minimum = Regex.Match(selfTest, @"Test\(\s*form\.ClientSize\.Width\s*>=\s*(\d+)\s*&&\s*form\.ClientSize\.Height\s*>=\s*(\d+)\s*,");
        Check(minimum.Success, "Original MainForm size assertion was removed or changed; it must still detect product regressions.");
        Check(new PixelSize(int.Parse(minimum.Groups[1].Value), int.Parse(minimum.Groups[2].Value)) == GuiPreflightPolicy.RequiredClient, "Preflight threshold no longer matches the original product test.");
        var app = XDocument.Load(Path.Combine(root, "MagnolieOrganizer.Windows.csproj"));
        var probe = XDocument.Load(Path.Combine(root, "tests", "gui-preflight", "GuiPreflight.csproj"));
        string? Value(XDocument document, string name) => document.Descendants(name).SingleOrDefault()?.Value;
        Check(Value(app, "ApplicationHighDpiMode") == "PerMonitorV2" && Value(probe, "ApplicationHighDpiMode") == "PerMonitorV2", "Probe and product must share the measured DPI mode.");
        Check(Value(app, "TargetFramework") == Value(probe, "TargetFramework") && Value(app, "RuntimeIdentifier") == Value(probe, "RuntimeIdentifier"), "Probe and product native target/runtime drifted.");
        var manifest = XDocument.Load(Path.Combine(root, "app.manifest"));
        Check(!manifest.Descendants().Any(e => e.Name.LocalName is "dpiAware" or "dpiAwareness"), "A manifest DPI override needs review against the independent probe.");
        static bool Removes(XDocument document, string pattern) => document.Descendants("Compile")
            .Select(e => ((string?)e.Attribute("Remove") ?? "").Replace('\\', '/'))
            .SelectMany(value => value.Split(';')).Contains(pattern);
        Check(Removes(app, "tests/**/*.cs"), "Package compilation must exclude all test/probe source.");
        Check(Removes(XDocument.Load(Path.Combine(root, "tests", "CoreTests.csproj")), "gui-preflight/**/*.cs"), "CoreTests must exclude the separate probe and its host entry point.");
        Check(Value(probe, "EnableDefaultCompileItems") == "false", "Native probe must explicitly bound its compile input.");
        Check(probe.Descendants("Compile").Select(e => (string?)e.Attribute("Include")).Order()
            .SequenceEqual(new[] { "Program.cs", "WindowsDesktopProbe.cs", "GuiPreflightPolicy.cs", "GuiPreflightCommand.cs" }.Order()), "Native probe compiled unexpected product or host-test sources.");
        Check(!probe.Descendants("ProjectReference").Any() && !probe.Descendants("PackageReference").Any(), "Standalone probe must not load a product project or added package dependency.");
    }

    private sealed class CommandCase : IDisposable
    {
        internal string Root { get; } = Path.Combine(Path.GetTempPath(), "magnolie-gui-preflight-host-" + Guid.NewGuid().ToString("N"));
        internal string Target { get; }
        internal DesktopSnapshot Snapshot { get; init; } = Ready();
        internal Exception? CaptureFailure { get; init; }
        internal Exception? LaunchFailure { get; init; }
        internal int ChildExitCode { get; init; }
        internal bool ConfirmStarted { get; init; } = true;
        internal List<string> Trace { get; } = [];
        internal StringWriter Output { get; init; } = new();
        internal StringWriter Errors { get; init; } = new();
        internal int Captures { get; private set; }
        internal int Launches { get; private set; }
        internal bool Completed { get; private set; }
        internal string? LaunchedTarget { get; private set; }
        internal string[] LaunchedArguments { get; private set; } = [];
        internal JsonElement[] Records => Output.ToString().Split('\n', StringSplitOptions.RemoveEmptyEntries)
            .Where(line => line.StartsWith("MAGNOLIE_GUI_PREFLIGHT ", StringComparison.Ordinal))
            .Select(line => { using var json = JsonDocument.Parse(line[23..]); return json.RootElement.Clone(); }).ToArray();
        internal JsonElement Last => Records.Last();

        internal CommandCase()
        {
            Directory.CreateDirectory(Root);
            Target = Path.Combine(Root, "GUI Prüfer ü.exe");
            File.WriteAllText(Target, "Synthetic target pathname only; never executed.");
        }

        internal int Run(string[]? args = null) => GuiPreflightCommand.Run(args ?? ["--run", Target], () =>
        {
            Captures++;
            if (CaptureFailure is not null) throw CaptureFailure;
            return Snapshot;
        }, (executable, arguments, started) =>
        {
            Launches++;
            LaunchedTarget = executable;
            LaunchedArguments = arguments.ToArray();
            if (LaunchFailure is not null) throw LaunchFailure;
            if (ConfirmStarted) started();
            Completed = true;
            return ChildExitCode;
        }, Output, Errors, Trace.Add);

        internal void ExpectLast(string status, string phase, string? reason = null)
        {
            Check(Last.GetProperty("status").GetString() == status && Last.GetProperty("phase").GetString() == phase,
                $"Expected {status}/{phase} report.");
            foreach (var record in Records)
                Check(record.GetProperty("guiAcceptance").GetString() == "not-assessed", "No wrapper record may claim GUI acceptance.");
            if (reason is not null)
                Check(Last.GetProperty("reasons").EnumerateArray().Any(item => item.GetProperty("code").GetString() == reason), "Missing report reason: " + reason);
        }

        public void Dispose()
        {
            Output.Dispose();
            Errors.Dispose();
            Directory.Delete(Root, recursive: true);
        }
    }

    private sealed class FaultingWriter(int failAtWrite) : StringWriter
    {
        private int writes;
        public override void WriteLine(string? value)
        {
            if (++writes == failAtWrite) throw new IOException("Synthetic closed evidence stream.");
            base.WriteLine(value);
        }
    }
}
