using System.Diagnostics;
using System.IO.Pipes;
using System.Runtime.InteropServices;
using System.Runtime.Versioning;
using System.Text.Json;
using System.Text.Json.Nodes;
using Microsoft.Win32;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

// Evidence only. Never used to authorize a product operation.
[SupportedOSPlatform("windows")]
internal static class ManagedAccountOwnerObservation
{
    [DllImport("shell32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
    private static extern nint CommandLineToArgvW(string commandLine, out int count);
    [DllImport("kernel32.dll")]
    private static extern nint LocalFree(nint memory);

    private static bool SamePath(string? a, string b) =>
        a is not null && Path.IsPathFullyQualified(a) &&
        string.Equals(Path.GetFullPath(a), Path.GetFullPath(b), StringComparison.OrdinalIgnoreCase);

    private static bool ProfileArg(string? command, string profile)
    {
        if (string.IsNullOrEmpty(command)) return false;
        var argv = CommandLineToArgvW(command, out var count);
        if (argv == 0) return false;
        try
        {
            for (int i = 1; i + 1 < count; i++)
            {
                var arg = Marshal.PtrToStringUni(Marshal.ReadIntPtr(argv, i * IntPtr.Size));
                if (string.Equals(arg, "-profile", StringComparison.OrdinalIgnoreCase) &&
                    SamePath(Marshal.PtrToStringUni(Marshal.ReadIntPtr(argv, (i + 1) * IntPtr.Size)), profile))
                    return true;
            }
            return false;
        }
        finally { _ = LocalFree(argv); }
    }

    private static async Task<JsonArray> SnapshotAsync(int pid, CancellationToken token)
    {
        // Query only the observed process and up to seven reported ancestors.
        // Never publish command lines, account identifiers, or raw CIM output.
        var script = "$p=" + pid.ToString(System.Globalization.CultureInfo.InvariantCulture) + @";
$seen=@{}; $rows=@();
for($i=0; $i -lt 8 -and $p -gt 0 -and !$seen.ContainsKey($p); $i++){
  $seen[$p]=$true;
  $r=Get-CimInstance Win32_Process -Filter ('ProcessId='+$p) -ErrorAction Stop;
  if(!$r){break};
  $rows+=@{pid=[int]$r.ProcessId; parent=[int]$r.ParentProcessId;
    image=$r.ExecutablePath; command=$r.CommandLine;
    created=$r.CreationDate.ToUniversalTime().ToFileTimeUtc()};
  $p=[int]$r.ParentProcessId
};
ConvertTo-Json -InputObject @($rows) -Compress -Depth 3";
        var start = new ProcessStartInfo(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System),
            "WindowsPowerShell", "v1.0", "powershell.exe"))
        { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true };
        foreach (var arg in new[] { "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", script }) start.ArgumentList.Add(arg);
        using var child = Process.Start(start) ?? throw new IOException("Cannot start process observation.");
        try
        {
            var output = child.StandardOutput.ReadToEndAsync(token);
            var errors = child.StandardError.ReadToEndAsync(token);
            await child.WaitForExitAsync(token);
            var json = await output; _ = await errors;
            if (child.ExitCode != 0 || json.Length > 128 * 1024) throw new IOException("Process observation unavailable.");
            return JsonNode.Parse(json) as JsonArray ?? throw new InvalidDataException("Invalid process observation.");
        }
        finally { if (!child.HasExited) { child.Kill(); await child.WaitForExitAsync(); } }
    }

    private static async Task<(int Browser, int Host)> ObserveAsync(string phase, string runtime, string profile,
        string nativeHost, int launcher, CancellationToken token)
    {
        using var pipe = new NamedPipeClientStream(".", ThunderbirdBridge.PipeName + "-accounts",
            PipeDirection.InOut, PipeOptions.Asynchronous | PipeOptions.CurrentUserOnly);
        await pipe.ConnectAsync(10000, token);
        using var peer = ManagedPipePeer.Capture(pipe);
        var rows = await SnapshotAsync(peer.Pid, token);
        TestAssert.That(peer.IsLiveOn(pipe) && SamePath(peer.ImagePath, nativeHost), "Unexpected native messaging host.");
        var requestId = Guid.NewGuid().ToString("N");
        var request = new JsonObject { ["version"] = 1, ["id"] = requestId, ["op"] = "environment" };
        await ThunderbirdBridge.WriteFrameAsync(pipe, JsonSerializer.SerializeToUtf8Bytes(request), ThunderbirdBridge.MaximumRequestBytes, token);
        var bytes = await ThunderbirdBridge.ReadFrameAsync(pipe, ThunderbirdBridge.MaximumResponseBytes, token);
        var env = JsonNode.Parse(bytes) as JsonObject ?? throw new InvalidDataException();
        TestAssert.That(env["id"]?.GetValue<string>() == requestId && env["version"]?.GetValue<int>() == 1 &&
            env["ok"]?.GetValue<bool>() == true && env["managed"]?.GetValue<bool>() == true &&
            env["ready"]?.GetValue<bool>() == true && SamePath(env["profile"]?.GetValue<string>(), profile),
            "Correlated environment did not identify ready test profile.");
        var browser = env["pid"]!.GetValue<int>();
        using var browserProcess = Process.GetProcessById(browser);
        var expectedBrowser = Path.Combine(runtime, "thunderbird.exe");
        TestAssert.That(browser != peer.Pid && SamePath(browserProcess.MainModule?.FileName, expectedBrowser),
            "Reported browser was not distinct and in the fixture runtime.");
        var locked = ManagedInternetAccounts.ProfileIsLocked(profile);
        TestAssert.That(locked, "Expected native profile lock absent.");
        // Parent PIDs are historical observations, not live authenticated owner handles.
        // Reject chronology inversions and require a matching creation time for the pipe host.
        bool chain = rows.Count != 0;
        long previous = long.MaxValue;
        int expectedPid = peer.Pid;
        bool browserInChain = false, browserProfileArg = false;
        var redacted = new JsonArray();
        foreach (var row in rows.OfType<JsonObject>())
        {
            int pid = row["pid"]!.GetValue<int>(), parent = row["parent"]!.GetValue<int>();
            long created = row["created"]!.GetValue<long>();
            string? image = row["image"]?.GetValue<string>(), command = row["command"]?.GetValue<string>();
            chain &= pid == expectedPid && created > 0 && created <= previous;
            if (pid == peer.Pid) chain &= Math.Abs(created - peer.CreationFileTime) <= TimeSpan.TicksPerSecond;
            var isBrowser = SamePath(image, expectedBrowser);
            var hasProfile = isBrowser && ProfileArg(command, profile);
            if (pid == browser)
            {
                browserInChain = chain && isBrowser &&
                    Math.Abs(created - browserProcess.StartTime.ToUniversalTime().ToFileTimeUtc()) <= TimeSpan.TicksPerSecond;
                browserProfileArg = hasProfile;
            }
            redacted.Add(new JsonObject { ["pid"] = pid, ["parent"] = parent,
                ["nativeHostImage"] = SamePath(image, nativeHost), ["runtimeImage"] = isBrowser,
                ["fixtureProfileArgument"] = hasProfile, ["chronologyOk"] = chain });
            if (pid == browser) break;
            expectedPid = parent; previous = created;
        }
        Console.WriteLine(new JsonObject { ["phase"] = phase, ["launchPid"] = launcher, ["browserPidReported"] = browser,
            ["pipeHostPidKernel"] = peer.Pid, ["launcherHandoffObserved"] = launcher != browser,
            ["profileLocked"] = locked, ["browserInObservedHostChain"] = browserInChain,
            ["browserProfileArgument"] = browserProfileArg, ["ownerCandidate"] = browserInChain && browserProfileArg,
            ["chain"] = redacted }.ToJsonString());
        return (browser, peer.Pid);
    }

    internal static async Task<int> RunAsync(string runtime, string profile, string nativeHost)
    {
        // Dedicated fresh hosted runner only; InstallHost writes a per-user registry entry.
        if (Environment.GetEnvironmentVariable("GITHUB_ACTIONS") != "true" ||
            Environment.GetEnvironmentVariable("RUNNER_ENVIRONMENT") != "github-hosted")
            throw new InvalidOperationException("Fresh hosted runner required.");
        var temp = Path.GetFullPath(Environment.GetEnvironmentVariable("RUNNER_TEMP") ?? throw new InvalidOperationException());
        profile = Path.GetFullPath(profile); runtime = Path.GetFullPath(runtime); nativeHost = Path.GetFullPath(nativeHost);
        if (!SamePath(Path.GetDirectoryName(profile), temp) ||
            !Path.GetFileName(profile).StartsWith("fresh-272-", StringComparison.Ordinal) ||
            Directory.Exists(profile) || File.Exists(profile) || File.Exists(ThunderbirdBridge.ManagedManifestPath) ||
            File.Exists(ThunderbirdBridge.ManifestPath) || Directory.Exists(ManagedInternetAccounts.Profile))
            throw new InvalidOperationException("Existing profile or native host registration refused.");
        foreach (var host in new[] { ThunderbirdBridge.HostName, ThunderbirdBridge.ManagedHostName })
        {
            using var key = Registry.CurrentUser.OpenSubKey(@"Software\Mozilla\NativeMessagingHosts\" + host);
            if (key is not null) throw new InvalidOperationException("Existing host registration refused.");
        }
        foreach (var existing in Process.GetProcessesByName("thunderbird"))
        { existing.Dispose(); throw new InvalidOperationException("Existing Thunderbird process refused."); }
        using var deadline = new CancellationTokenSource(TimeSpan.FromMinutes(4));
        int launcher = 0;
        void ObserveStart(string line)
        {
            if (line.StartsWith("started-pid=", StringComparison.Ordinal) &&
                int.TryParse(line["started-pid=".Length..], out int pid)) launcher = pid;
        }
        try
        {
            await ManagedInternetAccounts.EnsureStartedAsync(deadline.Token, profile, runtime, nativeHost, ObserveStart);
            TestAssert.That(launcher > 0, "Cold launch not observed.");
            var cold = await ObserveAsync("cold", runtime, profile, nativeHost, launcher, deadline.Token);
            var again = await ObserveAsync("reconnect", runtime, profile, nativeHost, launcher, deadline.Token);
            TestAssert.That(cold == again, "Repeated pipe connection changed browser/host identity.");
            using var previousBrowser = Process.GetProcessById(cold.Browser);
            await ManagedInternetAccounts.StopAsync();
            await previousBrowser.WaitForExitAsync(deadline.Token);
            TestAssert.That(!ManagedInternetAccounts.ProfileIsLocked(profile), "Old profile remains locked after stop.");
            launcher = 0;
            await ManagedInternetAccounts.EnsureStartedAsync(deadline.Token, profile, runtime, nativeHost, ObserveStart);
            TestAssert.That(launcher > 0, "Warm launch not observed.");
            var warm = await ObserveAsync("warm", runtime, profile, nativeHost, launcher, deadline.Token);
            var warmAgain = await ObserveAsync("warm-reconnect", runtime, profile, nativeHost, launcher, deadline.Token);
            TestAssert.That(warm == warmAgain, "Warm repeated pipe connection changed browser/host identity.");
            Console.WriteLine("272 REAL RUNTIME OBSERVATION COMPLETE: 4 phases; inspect ownerCandidate fields, not an authorization proof.");
            return 0;
        }
        finally { await ManagedInternetAccounts.StopAsync(); }
    }
}
