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


    // Restart Manager identifies current resource users, not the particular
    // exclusive handle or an authenticated caller. Diagnostic only.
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
    private static extern uint RmStartSession(out uint session, uint flags, System.Text.StringBuilder key);
    [DllImport("rstrtmgr.dll")]
    private static extern uint RmEndSession(uint session);
    [DllImport("rstrtmgr.dll", CharSet = CharSet.Unicode)]
    private static extern uint RmRegisterResources(uint session, uint files,
        [MarshalAs(UnmanagedType.LPArray, ArraySubType = UnmanagedType.LPWStr)] string[] paths,
        uint processes, nint processList, uint services, nint serviceList);
    [DllImport("rstrtmgr.dll")]
    private static extern uint RmGetList(uint session, out uint needed, ref uint count, nint list, ref uint reasons);

    private sealed record FileUsers(string Status, uint Error, (uint Pid, long Creation)[] Users)
    {
        internal bool Matches(Process process) => Status == "ok" && !process.HasExited &&
            Users.Any(u => u.Pid == (uint)process.Id &&
                u.Creation == process.StartTime.ToUniversalTime().ToFileTimeUtc());
    }

    private static FileUsers QueryFileUsers(string file)
    {
        if (!File.Exists(file)) return new("absent-or-inaccessible", 0, []);
        var error = RmStartSession(out var session, 0, new System.Text.StringBuilder(33));
        if (error != 0) return new("start-error", error, []);
        try
        {
            error = RmRegisterResources(session, 1, [Path.GetFullPath(file)], 0, 0, 0, 0);
            if (error != 0) return new("register-error", error, []);
            uint count = 0, reasons = 0;
            error = RmGetList(session, out var needed, ref count, 0, ref reasons);
            if (error == 0 && count == 0) return new("ok", 0, []);
            int size = Marshal.SizeOf<RmProcessInfo>();
            for (int attempt = 0; attempt < 4 && error == 234; attempt++)
            {
                if (needed == 0 || needed > 256) return new("capacity", error, []);
                count = needed;
                uint capacity = count;
                nint buffer = Marshal.AllocHGlobal(checked(size * (int)capacity));
                try
                {
                    error = RmGetList(session, out needed, ref count, buffer, ref reasons);
                    if (error == 234) continue;
                    if (error != 0) return new("query-error", error, []);
                    if (count > capacity) return new("invalid-count", 0, []);
                    var users = new (uint Pid, long Creation)[(int)count];
                    for (int i = 0; i < users.Length; i++)
                    {
                        var item = Marshal.PtrToStructure<RmProcessInfo>(buffer + checked(i * size));
                        users[i] = (item.Process.Pid, item.Process.Creation);
                    }
                    return new("ok", 0, users);
                }
                finally { Marshal.FreeHGlobal(buffer); }
            }
            return new("query-error-or-changing-list", error, []);
        }
        finally { _ = RmEndSession(session); }
    }

    private static void LogFileUsers(string phase, FileUsers users, bool? expectedMatch)
    {
        // Do not publish process names, command lines or paths of other users.
        Console.WriteLine(new JsonObject { ["fileUsersPhase"] = phase, ["status"] = users.Status,
            ["error"] = users.Error, ["count"] = users.Users.Length,
            ["expectedPidAndCreationMatch"] = expectedMatch }.ToJsonString());
    }

    private static async Task CheckFileUsersControlAsync(string profile, CancellationToken token)
    {
        var control = profile + "-control";
        if (Directory.Exists(control) || File.Exists(control))
            throw new InvalidOperationException("Existing control path refused.");
        Directory.CreateDirectory(control);
        var file = Path.Combine(control, "parent.lock");
        File.WriteAllBytes(file, []);
        LogFileUsers("control-unlocked-before", QueryFileUsers(file), null);
        var start = new ProcessStartInfo(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System),
            "WindowsPowerShell", "v1.0", "powershell.exe"))
        { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true,
            RedirectStandardError = true, RedirectStandardInput = true };
        start.Environment["MAGNOLIE_272_CONTROL_FILE"] = file;
        foreach (var arg in new[] { "-NoLogo", "-NoProfile", "-NonInteractive", "-Command",
            "$ErrorActionPreference='Stop'; $f=[IO.File]::Open($env:MAGNOLIE_272_CONTROL_FILE,'Open','ReadWrite','None'); try {[Console]::WriteLine('READY'); [Console]::ReadLine() | Out-Null} finally {$f.Dispose()}" })
            start.ArgumentList.Add(arg);
        using var holder = Process.Start(start) ?? throw new IOException("Cannot start lock control.");
        var stderr = holder.StandardError.ReadToEndAsync(token);
        try
        {
            TestAssert.That(await holder.StandardOutput.ReadLineAsync(token) == "READY",
                "Control lock was not acquired.");
            TestAssert.That(ManagedInternetAccounts.ProfileIsLocked(control), "Control must be locked.");
            var users = QueryFileUsers(file);
            using var self = Process.GetCurrentProcess();
            LogFileUsers("control-locked-by-child", users, users.Matches(holder));
            LogFileUsers("control-wrong-process", users, users.Matches(self));
            await holder.StandardInput.WriteLineAsync();
            await holder.WaitForExitAsync(token);
            _ = await stderr;
            TestAssert.That(holder.ExitCode == 0 && !ManagedInternetAccounts.ProfileIsLocked(control),
                "Control did not release its lock.");
            LogFileUsers("control-unlocked-after", QueryFileUsers(file), null);
        }
        finally
        {
            if (!holder.HasExited) { holder.Kill(); await holder.WaitForExitAsync(); }
        }
    }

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
        var fileUsers = QueryFileUsers(Path.Combine(profile, "parent.lock"));
        LogFileUsers(phase, fileUsers, fileUsers.Matches(browserProcess));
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


    // Expected values are taken from the fixture's source artifacts, not
    // from the RPC response or the profile's Thunderbird extension cache.
    private static MozillaRuntimeBuild ExpectedRuntime(string runtime)
    {
        var fields = new Dictionary<string, string>(StringComparer.Ordinal);
        bool inApp = false;
        foreach (var raw in File.ReadLines(Path.Combine(runtime, "application.ini")))
        {
            var line = raw.Trim();
            if (line.StartsWith("[", StringComparison.Ordinal))
            { inApp = line == "[App]"; continue; }
            if (!inApp) continue;
            var index = line.IndexOf('=');
            if (index <= 0) continue;
            var key = line[..index].Trim();
            if (key is "Version" or "BuildID") fields.Add(key, line[(index + 1)..].Trim());
        }
        var result = MozillaRuntimeBuild.Parse(fields["Version"] + "_" + fields["BuildID"]);
        TestAssert.That(result.BuildId > 0, "Missing expected runtime build.");
        return result;
    }

    private static string ManifestVersion(JsonNode manifest, string expectedId)
    {
        var id = manifest["browser_specific_settings"]?["gecko"]?["id"]?.GetValue<string>() ??
            manifest["applications"]?["gecko"]?["id"]?.GetValue<string>();
        TestAssert.That(id == expectedId, "Fixture manifest identity mismatch.");
        return manifest["version"]?.GetValue<string>() ?? throw new InvalidDataException("Missing manifest version.");
    }

    private static string XpiVersion(string path, string id)
    {
        using var zip = System.IO.Compression.ZipFile.OpenRead(path);
        var entry = zip.GetEntry("manifest.json") ?? throw new InvalidDataException("Missing XPI manifest.");
        using var stream = entry.Open();
        return ManifestVersion(JsonNode.Parse(stream) ?? throw new InvalidDataException(), id);
    }

    private static string FileDigest(string path)
    {
        using var stream = File.OpenRead(path);
        return Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(stream));
    }

    private static bool CorrelatedReadback(JsonObject response, string id, string profile, int pid,
        MozillaRuntimeBuild expectedRuntime, IReadOnlyDictionary<string, string> expectedAddons) =>
        response["id"]?.GetValue<string>() == id &&
        ManagedComponentReadback.Matches(response, profile, pid, expectedRuntime, expectedAddons);

    private static async Task ObserveComponentsAsync(string phase, string runtime, string profile, string nativeHost,
        (int Browser, int Host) previous, CancellationToken token, string? providerSource = null)
    {
        var expectedRuntime = ExpectedRuntime(runtime);
        providerSource ??= runtime;
        var ids = new[] { "tbsync@jobisoft.de", "eas4tbsync@jobisoft.de", ThunderbirdBridge.ExtensionId };
        var expected = new Dictionary<string, string>(StringComparer.Ordinal);
        var originals = new[]
        {
            Path.Combine(providerSource, "magnolie-extensions", ids[0] + ".xpi"),
            Path.Combine(providerSource, "magnolie-extensions", ids[1] + ".xpi"),
            Path.Combine(Path.GetDirectoryName(ThunderbirdBridge.ManagedManifestPath)!, "Magnolie-Thunderbird.xpi")
        };
        for (var i = 0; i < ids.Length; i++)
            expected.Add(ids[i], XpiVersion(originals[i], ids[i]));
        TestAssert.That(expected[ids[2]] == ManifestVersion(JsonNode.Parse(File.ReadAllText(
            Path.Combine(AppContext.BaseDirectory, "thunderbird", "manifest.json"))) ??
            throw new InvalidDataException(), ids[2]), "Generated bridge version differs from source.");

        // Disk equality is a separate observation; it does not attest loaded code.
        for (var i = 0; i < ids.Length; i++)
            TestAssert.That(FileDigest(originals[i]) == FileDigest(Path.Combine(profile, "extensions", ids[i] + ".xpi")),
                "Staged XPI differs from expected fixture source.");

        using var browser = Process.GetProcessById(previous.Browser);
        using var host = Process.GetProcessById(previous.Host);
        var browserCreated = browser.StartTime.ToUniversalTime().ToFileTimeUtc();
        var hostCreated = host.StartTime.ToUniversalTime().ToFileTimeUtc();
        TestAssert.That(SamePath(browser.MainModule?.FileName, Path.Combine(runtime, "thunderbird.exe")) &&
            SamePath(host.MainModule?.FileName, nativeHost), "Unexpected fixture process path.");
        var lockFile = Path.Combine(profile, "parent.lock");
        var before = QueryFileUsers(lockFile);
        TestAssert.That(before.Users.Length == 1 && before.Matches(browser) &&
            ManagedInternetAccounts.ProfileIsLocked(profile), "Independent pre-RPC fixture owner observation failed.");

        using var pipe = new NamedPipeClientStream(".", ThunderbirdBridge.PipeName + "-accounts",
            PipeDirection.InOut, PipeOptions.Asynchronous | PipeOptions.CurrentUserOnly);
        await pipe.ConnectAsync(10000, token);
        using var peer = ManagedPipePeer.Capture(pipe);
        TestAssert.That(peer.MatchesExpected(pipe, previous.Host, hostCreated, nativeHost),
            "RPC pipe peer differs from previously observed fixture host.");
        var id = Guid.NewGuid().ToString("N");
        var request = new JsonObject { ["version"] = 1, ["id"] = id, ["op"] = "managed-components" };
        await ThunderbirdBridge.WriteFrameAsync(pipe, JsonSerializer.SerializeToUtf8Bytes(request),
            ThunderbirdBridge.MaximumRequestBytes, token);
        var response = JsonNode.Parse(await ThunderbirdBridge.ReadFrameAsync(pipe,
            ThunderbirdBridge.MaximumResponseBytes, token)) as JsonObject ?? throw new InvalidDataException();
        TestAssert.That(CorrelatedReadback(response, id, profile, previous.Browser, expectedRuntime, expected),
            "Native component RPC did not match the independent fixture expectations.");

        // Negative controls use the real response and intentionally wrong local
        // expectations, not injected traffic or modifications to the profile.
        var wrongId = id[0] == '0' ? "1" + id[1..] : "0" + id[1..];
        TestAssert.That(!CorrelatedReadback(response, wrongId, profile, previous.Browser, expectedRuntime, expected),
            "Wrong correlation accepted.");
        var wrong = new Dictionary<string, string>(expected, StringComparer.Ordinal);
        wrong[ids[0]] = expected[ids[0]] == "0.0" ? "0.1" : "0.0";
        TestAssert.That(!CorrelatedReadback(response, id, profile, previous.Browser, expectedRuntime, wrong),
            "Wrong expected component version accepted.");
        var after = QueryFileUsers(lockFile);
        TestAssert.That(!browser.HasExited && !host.HasExited &&
            browser.StartTime.ToUniversalTime().ToFileTimeUtc() == browserCreated &&
            host.StartTime.ToUniversalTime().ToFileTimeUtc() == hostCreated &&
            after.Users.Length == 1 && after.Matches(browser) &&
            ManagedInternetAccounts.ProfileIsLocked(profile), "Fixture identity changed during readback.");

        Console.WriteLine(new JsonObject { ["componentPhase"] = phase, ["correlated"] = true,
            ["runtimeVersion"] = response["runtime"]!["version"]!.GetValue<string>(),
            ["runtimeBuildId"] = response["runtime"]!["build_id"]!.GetValue<string>(),
            ["addonVersions"] = new JsonArray(ids.Select(id => (JsonNode?)JsonValue.Create(expected[id])).ToArray()),
            ["allActive"] = true, ["diskXpisMatch"] = true, ["wrongIdRejected"] = true,
            ["wrongVersionRejected"] = true, ["fixtureOwnerBeforeAfter"] = true }.ToJsonString());
    }

    // Diagnostic comparison on a dedicated, already ready runtime only.
    // The host-image-only variant is the prior RPC check, not an authorized product start.
    private static async Task MeasureStartGuardAsync(string phase, string runtime, string profile,
        string nativeHost, int expectedPid, CancellationToken token)
    {
        async Task<double> SampleAsync(bool guarded)
        {
            using var timeout = CancellationTokenSource.CreateLinkedTokenSource(token);
            timeout.CancelAfter(TimeSpan.FromSeconds(15));
            var request = new JsonObject { ["op"] = "environment" };
            var watch = Stopwatch.StartNew();
            var response = await ThunderbirdBridge.CallAsync(request, timeout.Token, 500,
                managed: true, expectedManagedHost: nativeHost,
                expectedManagedProfile: guarded ? profile : null,
                packagedManagedRuntime: guarded ? runtime : null, preferInstalledManagedRuntime: false);
            watch.Stop();
            TestAssert.That(response["managed"]?.GetValue<bool>() == true &&
                response["ready"]?.GetValue<bool>() == true &&
                response["pid"]?.GetValue<int>() == expectedPid &&
                SamePath(response["profile"]?.GetValue<string>(), profile),
                "Timed RPC did not return the same ready fixture identity.");
            return watch.Elapsed.TotalMilliseconds;
        }

        // Exclude warm-up from the samples; alternate the order to reduce drift.
        _ = await SampleAsync(false);
        _ = await SampleAsync(true);
        for (int pair = 0; pair < 6; pair++)
        {
            bool guardedFirst = pair % 2 != 0;
            double image, guarded;
            if (guardedFirst)
            {
                guarded = await SampleAsync(true);
                image = await SampleAsync(false);
            }
            else
            {
                image = await SampleAsync(false);
                guarded = await SampleAsync(true);
            }
            Console.WriteLine(new JsonObject { ["latencyPhase"] = phase, ["pair"] = pair,
                ["guardedFirst"] = guardedFirst, ["imageOnlyMs"] = image,
                ["browserProfileMs"] = guarded, ["differenceMs"] = guarded - image }.ToJsonString());
        }
    }

    private static async Task MeasureWarmAttachAsync(string phase, string runtime, string profile,
        string nativeHost, Action<string> diagnostics, CancellationToken token)
    {
        var watch = Stopwatch.StartNew();
        await ManagedInternetAccounts.EnsureStartedAsync(token, profile, runtime, nativeHost, diagnostics);
        watch.Stop();
        Console.WriteLine(new JsonObject { ["warmAttachPhase"] = phase,
            ["elapsedMs"] = watch.Elapsed.TotalMilliseconds }.ToJsonString());
    }

    // Real signed runtime in a synthetic completed-cache layout. The fixture
    // deliberately lacks packaged application.ini so selection must use the
    // cache. This is not a MAR/update provenance or installed-package test.
    private static (string Packaged, string Cached) PrepareCacheFixture(string runtime, string profile,
        CancellationToken token)
    {
        var root = Path.GetDirectoryName(profile)!;
        var cache = Path.Combine(root, "runtime-cache");
        if (Directory.Exists(cache) || File.Exists(cache))
            throw new InvalidOperationException("Existing runtime cache refused.");
        var packaged = Path.Combine(root, "packaged-272-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(packaged);
        Directory.CreateDirectory(Path.Combine(packaged, "magnolie-extensions"));
        foreach (var name in new[] { "thunderbird.exe", "runtime.json",
            "magnolie-extensions/tbsync@jobisoft.de.xpi", "magnolie-extensions/eas4tbsync@jobisoft.de.xpi" })
            File.Copy(Path.Combine(runtime, name), Path.Combine(packaged, name), false);
        var source = ManagedAccountRuntimeResolver.ReadCandidate(Path.Combine(runtime, "thunderbird.exe"),
            AccountRuntimeSource.Managed) ?? throw new InvalidDataException("Signed fixture runtime not available.");
        var version = ManagedAccountRuntimeResolver.ReadIni(Path.Combine(runtime, "application.ini"), "App")["Version"];
        var cached = Path.Combine(cache, "tb-" + version + "-" +
            source.Build.BuildId.ToString(System.Globalization.CultureInfo.InvariantCulture) + "-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(cache);
        File.WriteAllText(Path.Combine(cache, "magnolie-runtime-cache.json"), "{\"schema\":1}");
        ManagedAccountRuntimeUpdater.CopyRuntime(runtime, cached, token);
        var executable = Path.Combine(cached, "thunderbird.exe");
        TestAssert.That(FileDigest(source.Executable) == FileDigest(executable),
            "Cached executable differs from extracted source.");
        TestAssert.That(ManagedAccountRuntimeResolver.ReadCandidate(Path.Combine(packaged, "thunderbird.exe"),
            AccountRuntimeSource.Managed) is null, "Packaged fixture must not be selectable.");
        TestAssert.That(!ManagedAccountRuntimeUpdater.IsAdmittedRunningRuntime(profile, packaged, executable, false),
            "Unfinished cached runtime was admitted.");
        File.WriteAllText(Path.Combine(cached, "magnolie-runtime.json"), new JsonObject
        {
            ["schema"] = 1, ["version"] = version, ["build_id"] = source.Build.BuildId
        }.ToJsonString());
        var selected = ManagedAccountRuntimeResolver.SelectExisting(profile, packaged, [cached], [])
            ?? throw new InvalidDataException("Completed cache not selectable.");
        TestAssert.That(SamePath(selected.Executable, executable) &&
            ManagedAccountRuntimeUpdater.IsAdmittedRunningRuntime(profile, packaged, executable, false),
            "Completed signed cache was not selected/admitted.");
        Console.WriteLine(new JsonObject { ["cacheFixture"] = "selected",
            ["unmarkedRejected"] = true, ["packagedUnavailable"] = true, ["signedCopyMatches"] = true }.ToJsonString());
        return (packaged, cached);
    }

    // Isolated read-only fallback diagnosis. Never trust or repair an invalid cache.
    private static async Task<int> ProbeCacheFailureAsync(string runtime, string root, CancellationToken token)
    {
        var executable = Path.Combine(runtime, "thunderbird.exe");
        var package = ManagedAccountRuntimeResolver.ReadCandidate(executable, AccountRuntimeSource.Managed)
            ?? throw new InvalidDataException("Expected a signed package fixture.");
        var version = ManagedAccountRuntimeResolver.ReadIni(Path.Combine(runtime, "application.ini"), "App")["Version"];
        var originalDigest = FileDigest(executable);
        var originalProviders = new[] { "tbsync@jobisoft.de", "eas4tbsync@jobisoft.de" }
            .Select(id => FileDigest(Path.Combine(runtime, "magnolie-extensions", id + ".xpi"))).ToArray();
        Directory.CreateDirectory(root);
        static string[] Snapshot(string directory) => Directory.EnumerateFileSystemEntries(directory, "*", SearchOption.AllDirectories)
            .Select(path => Path.GetRelativePath(directory, path) + (File.Exists(path) ? "|" + FileDigest(path) : "|directory"))
            .OrderBy(value => value, StringComparer.Ordinal).ToArray();
        try
        {
            foreach (var name in new[] { "no-cache", "owned-incomplete", "unowned", "invalid-json", "wrong-schema", "unowned-signed", "owned-signed" })
            {
                var fixture = Path.Combine(root, name);
                var profile = Path.Combine(fixture, "profile");
                var cache = Path.Combine(fixture, "runtime-cache");
                Directory.CreateDirectory(profile);
                File.WriteAllText(Path.Combine(profile, "compatibility.ini"),
                    "[Compatibility]\nLastVersion=" + version + "_" + package.Build.BuildId.ToString(System.Globalization.CultureInfo.InvariantCulture) + "\n");
                if (name != "no-cache")
                {
                    Directory.CreateDirectory(cache);
                    Directory.CreateDirectory(Path.Combine(cache, ".staging-fixture"));
                    File.WriteAllText(Path.Combine(cache, ".staging-fixture", "unfinished"), "fixture");
                    if (name is not ("unowned" or "unowned-signed"))
                        File.WriteAllText(Path.Combine(cache, "magnolie-runtime-cache.json"),
                            name == "invalid-json" ? "{" : name == "wrong-schema" ? "{\"schema\":2}" : "{\"schema\":1}");
                }
                var signedCache = name is "unowned-signed" or "owned-signed";
                var incompletePackage = Path.Combine(fixture, "incomplete-package");
                string? cachedExecutable = null;
                if (signedCache)
                {
                    var completed = Path.Combine(cache, "tb-" + version + "-" +
                        package.Build.BuildId.ToString(System.Globalization.CultureInfo.InvariantCulture) + "-" + Guid.NewGuid().ToString("N"));
                    Directory.CreateDirectory(completed);
                    foreach (var file in new[] { "thunderbird.exe", "application.ini" })
                        File.Copy(Path.Combine(runtime, file), Path.Combine(completed, file));
                    cachedExecutable = Path.Combine(completed, "thunderbird.exe");
                    File.WriteAllText(Path.Combine(completed, "magnolie-runtime.json"), new JsonObject
                    {
                        ["schema"] = 1, ["version"] = version, ["build_id"] = package.Build.BuildId
                    }.ToJsonString());
                    TestAssert.That(ManagedAccountRuntimeResolver.ReadCandidate(cachedExecutable, AccountRuntimeSource.Managed) is not null,
                        "Signed cached candidate not independently readable.");
                    Directory.CreateDirectory(Path.Combine(incompletePackage, "magnolie-extensions"));
                    foreach (var id in new[] { "tbsync@jobisoft.de", "eas4tbsync@jobisoft.de" })
                        File.Copy(Path.Combine(runtime, "magnolie-extensions", id + ".xpi"),
                            Path.Combine(incompletePackage, "magnolie-extensions", id + ".xpi"));
                }
                var before = Snapshot(fixture);
                string outcome;
                var cacheOnlyBlocked = false;
                try
                {
                    var selected = await ManagedAccountRuntimeUpdater.EnsureAvailableAsync(profile,
                        name == "owned-signed" ? incompletePackage : runtime, false, token);
                    var expected = name == "owned-signed" ? cachedExecutable! : executable;
                    TestAssert.That(SamePath(selected.Executable, expected) && selected.Build == package.Build,
                        "Wrong runtime returned from fallback.");
                    outcome = name == "owned-signed" ? "cache-selected" : "package-selected";
                }
                catch (InvalidDataException) { outcome = "invalid-cache-blocked"; }
                catch (System.Text.Json.JsonException) { outcome = "invalid-json-blocked"; }
                TestAssert.That(outcome == (name == "owned-signed" ? "cache-selected" : "package-selected"),
                    "Expected independent package fallback or owned-cache selection.");
                if (name == "unowned-signed")
                {
                    try { await ManagedAccountRuntimeUpdater.EnsureAvailableAsync(profile, incompletePackage, false, token); }
                    catch (InvalidDataException) { cacheOnlyBlocked = true; }
                    TestAssert.That(cacheOnlyBlocked, "An unowned cache must not be used without a compatible independent runtime.");
                }
                TestAssert.That(before.SequenceEqual(Snapshot(fixture)), "Cache/profile fixture changed during selection.");
                TestAssert.That(FileDigest(executable) == originalDigest &&
                    originalProviders.SequenceEqual(new[] { "tbsync@jobisoft.de", "eas4tbsync@jobisoft.de" }
                        .Select(id => FileDigest(Path.Combine(runtime, "magnolie-extensions", id + ".xpi")))),
                    "Packaged executable or providers changed.");
                Console.WriteLine(new JsonObject { ["cacheFailureCase"] = name, ["outcome"] = outcome,
                    ["fixtureUnchanged"] = true, ["packageUnchanged"] = true, ["cacheOnlyBlocked"] = cacheOnlyBlocked }.ToJsonString());
            }
            Console.WriteLine("272 CACHE FALLBACK REGRESSION COMPLETE: 7 cases.");
            return 0;
        }
        finally { await ManagedAccountRuntimeUpdater.StopAsync(); Directory.Delete(root, true); }
    }

    // Snapshot the isolated, stopped fixture; never traverse links.
    private static string[] SnapshotStoppedProfile(string profile)
    {
        TestAssert.That(!ManagedInternetAccounts.ProfileIsLocked(profile), "Profile must be stopped before snapshot.");
        var pending = new Stack<string>();
        var entries = new List<string>();
        long total = 0;
        pending.Push(profile);
        while (pending.TryPop(out var directory))
        {
            if ((File.GetAttributes(directory) & FileAttributes.ReparsePoint) != 0)
                throw new InvalidDataException("Profile fixture contains a link.");
            foreach (var path in Directory.EnumerateFileSystemEntries(directory))
            {
                if (entries.Count >= 10000) throw new InvalidDataException("Profile fixture exceeds entry limit.");
                var attributes = File.GetAttributes(path);
                if ((attributes & FileAttributes.ReparsePoint) != 0)
                    throw new InvalidDataException("Profile fixture contains a link.");
                var relative = Path.GetRelativePath(profile, path);
                if ((attributes & FileAttributes.Directory) != 0)
                {
                    entries.Add("D:" + relative);
                    pending.Push(path);
                }
                else
                {
                    total = checked(total + new FileInfo(path).Length);
                    if (total > 500L * 1024 * 1024) throw new InvalidDataException("Profile fixture exceeds size limit.");
                    entries.Add("F:" + relative + ":" + FileDigest(path));
                }
            }
        }
        return entries.OrderBy(item => item, StringComparer.Ordinal).ToArray();
    }

    private static string[] LegacyRuntimeFiles(string runtime) =>
        new[] { "thunderbird.exe", "application.ini", "runtime.json",
            "magnolie-extensions/tbsync@jobisoft.de.xpi", "magnolie-extensions/eas4tbsync@jobisoft.de.xpi" }
        .Select(name => FileDigest(Path.Combine(runtime, name))).ToArray();

    private static async Task<string[]> ProbeLegacyProfileAsync(
        string legacy, string profile, string nativeHost, CancellationToken token)
    {
        TestAssert.That(!Directory.Exists(profile), "Legacy fixture must start absent.");
        TestAssert.That(ExpectedRuntime(legacy).Version == MozillaRuntimeBuild.Parse("158.0.1").Version &&
            XpiVersion(Path.Combine(legacy, "magnolie-extensions", "tbsync@jobisoft.de.xpi"), "tbsync@jobisoft.de") == "5.3.8.4" &&
            XpiVersion(Path.Combine(legacy, "magnolie-extensions", "eas4tbsync@jobisoft.de.xpi"), "eas4tbsync@jobisoft.de") == "5.3.11.2",
            "Unexpected legacy package generation.");
        int launcher = 0;
        void ObserveStart(string line)
        {
            if (line.StartsWith("started-pid=", StringComparison.Ordinal) &&
                int.TryParse(line["started-pid=".Length..], out int pid)) launcher = pid;
        }
        try
        {
            await ManagedInternetAccounts.EnsureStartedAsync(token, profile, legacy, nativeHost, ObserveStart);
            TestAssert.That(launcher > 0, "Legacy launch not observed.");
            var old = await ObserveAsync("legacy-before", legacy, profile, nativeHost, launcher, token);
            await ObserveComponentsAsync("legacy-before", legacy, profile, nativeHost, old, token);
            using var browser = Process.GetProcessById(old.Browser);
            await ManagedInternetAccounts.StopAsync();
            await browser.WaitForExitAsync(token);
        }
        finally { await ManagedInternetAccounts.StopAsync(); }
        TestAssert.That(!ManagedInternetAccounts.ProfileIsLocked(profile), "Legacy profile remains locked.");
        var requirement = ManagedAccountRuntimePolicy.ProfileRequirement(profile);
        TestAssert.That(requirement is not null && requirement.Version == MozillaRuntimeBuild.Parse("158.0.1").Version &&
            requirement.BuildId > 0, "Legacy profile was not actually opened by the old runtime.");
        TestAssert.That(File.Exists(Path.Combine(profile, "magnolie-managed.json")) &&
            File.Exists(Path.Combine(profile, "prefs.js")) &&
            File.Exists(Path.Combine(profile, "extensions.json")), "Legacy profile data missing.");
        var sentinel = Path.Combine(profile, "magnolie-review-272-sentinel.txt");
        using (var stream = new FileStream(sentinel, FileMode.CreateNew, FileAccess.Write, FileShare.None))
        using (var writer = new StreamWriter(stream)) writer.Write("synthetic-profile-data-" + Guid.NewGuid().ToString("N"));
        var snapshot = SnapshotStoppedProfile(profile);
        Console.WriteLine(new JsonObject { ["migrationPhase"] = "legacy-stopped", ["version"] = requirement!.Version.ToString(),
            ["snapshotEntries"] = snapshot.Length, ["actualProfile"] = true }.ToJsonString());
        return snapshot;
    }

    // Exercise real network/MAR staging with a separate synthetic compatibility
    // floor; the start profile can be fresh or a stopped, real legacy fixture.
    private static async Task<(string Runtime, string Profile)> ProbeMarStageAsync(
        string package, string root, CancellationToken token, string[]? existingSnapshot = null)
    {
        Directory.CreateDirectory(root);
        var floor = Path.Combine(root, "synthetic-floor");
        var live = Path.Combine(root, "live-profile");
        var cache = Path.Combine(root, "runtime-cache");
        Directory.CreateDirectory(floor);
        var compatibility = Path.Combine(floor, "compatibility.ini");
        File.WriteAllText(compatibility, "[Compatibility]\nLastVersion=160.0\n");
        var sentinel = Path.Combine(floor, "unchanged-fixture.txt");
        File.WriteAllText(sentinel, "synthetic profile only");
        var before = new[] { compatibility, sentinel }.Select(FileDigest).ToArray();
        var files = new[] { "thunderbird.exe", "updater.exe", "application.ini", "runtime.json",
            "magnolie-extensions/tbsync@jobisoft.de.xpi", "magnolie-extensions/eas4tbsync@jobisoft.de.xpi" };
        var original = files.Select(name => FileDigest(Path.Combine(package, name))).ToArray();
        var packaged = ManagedAccountRuntimeResolver.ReadCandidate(Path.Combine(package, "thunderbird.exe"), AccountRuntimeSource.Managed)
            ?? throw new InvalidDataException("Expected signed base runtime.");
        TestAssert.That(packaged.Build.Version == MozillaRuntimeBuild.Parse("158.0.1").Version,
            "Unexpected base runtime.");
        var ids = new[] { "tbsync@jobisoft.de", "eas4tbsync@jobisoft.de" };
        var expectedVersions = new[] { "5.3.9.4", "5.3.13.2" };
        for (int i = 0; i < ids.Length; i++)
            TestAssert.That(XpiVersion(Path.Combine(package, "magnolie-extensions", ids[i] + ".xpi"), ids[i])
                == expectedVersions[i], "Unexpected candidate provider.");
        var bounds = ManagedAccountRuntimeResolver.ProviderCompatibility(package);
        TestAssert.That(bounds.All(x => x.Supports(MozillaRuntimeBuild.Parse("160.0").Version)) &&
            bounds.All(x => !x.Supports(MozillaRuntimeBuild.Parse("162.0").Version)),
            "Candidate compatibility must not be widened.");
        var requirement = ManagedAccountRuntimePolicy.ProfileRequirement(floor);
        TestAssert.That(ManagedAccountRuntimePolicy.UpdateVersion("162.0", requirement, packaged.Build, bounds) == "160.0" &&
            ManagedAccountRuntimeResolver.SelectExisting(floor, package, [], []) is null,
            "Synthetic floor must require a different runtime.");
        Console.WriteLine("272 REAL MAR BEGIN: 158.0.1 base, 160.0 synthetic floor, candidate provider bounds unchanged.");
        try
        {
            await ManagedAccountRuntimeUpdater.StageAsync(floor, package, cache, token);
        }
        finally
        {
            TestAssert.That(before.SequenceEqual(new[] { compatibility, sentinel }.Select(FileDigest)) &&
                Directory.GetFileSystemEntries(floor).Length == 2,
                "Staging modified synthetic profile.");
            TestAssert.That(original.SequenceEqual(files.Select(name => FileDigest(Path.Combine(package, name)))),
                "Staging modified base runtime or provider sources.");
            if (existingSnapshot is not null)
                TestAssert.That(existingSnapshot.SequenceEqual(SnapshotStoppedProfile(live)),
                    "Staging modified the stopped legacy profile.");
            Console.WriteLine("272 REAL MAR INPUTS UNCHANGED");
        }
        var selected = await ManagedAccountRuntimeUpdater.EnsureAvailableAsync(floor, package, false, token);
        var selectedDirectory = Path.GetDirectoryName(selected.Executable)!;
        TestAssert.That(SamePath(Path.GetDirectoryName(selectedDirectory), cache) &&
            selected.Build.Version == MozillaRuntimeBuild.Parse("160.0").Version &&
            selected.Build.BuildId > 0 && selected.Trusted &&
            ManagedAccountRuntimeUpdater.IsAdmittedRunningRuntime(floor, package, selected.Executable, false),
            "Actual staged cache not selected and admitted.");
        var state = JsonNode.Parse(File.ReadAllText(Path.Combine(selectedDirectory, "magnolie-runtime.json")))!;
        TestAssert.That(state["schema"]?.GetValue<int>() == 1 &&
            state["build_id"]?.GetValue<long>() == selected.Build.BuildId &&
            state["mar_sha512"]?.GetValue<string>() is { Length: 128 } &&
            !Directory.EnumerateDirectories(cache, ".staging-*").Any(),
            "Stage did not publish its own complete marker or left unfinished work.");
        var next = await ManagedAccountRuntimeUpdater.EnsureAvailableAsync(live, package, false, token);
        TestAssert.That(SamePath(next.Executable, selected.Executable), "Start profile did not select the completed cache.");
        TestAssert.That(existingSnapshot is null ? !Directory.Exists(live) :
            existingSnapshot.SequenceEqual(SnapshotStoppedProfile(live)),
            "Runtime selection wrote the start profile.");
        Console.WriteLine(new JsonObject { ["marStage"] = "selected", ["version"] = selected.Build.Version.ToString(),
            ["buildId"] = selected.Build.BuildId, ["sha512"] = state["mar_sha512"]!.GetValue<string>(),
            ["packageUnchanged"] = true, ["syntheticProfileUnchanged"] = true,
            ["freshProfileStillAbsent"] = existingSnapshot is null,
            ["existingProfileUnchanged"] = existingSnapshot is not null }.ToJsonString());
        return (selectedDirectory, live);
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
        var migrationMode = Environment.GetEnvironmentVariable("MAGNOLIE_272_MIGRATION_PROBE") == "1";
        using var deadline = new CancellationTokenSource(TimeSpan.FromMinutes(migrationMode ? 12 : 8));
        if (Environment.GetEnvironmentVariable("MAGNOLIE_272_CACHE_FAILURE_PROBE") == "1")
            return await ProbeCacheFailureAsync(runtime, profile, deadline.Token);
        var marMode = Environment.GetEnvironmentVariable("MAGNOLIE_272_MAR_PROBE") == "1";
        if (migrationMode && !marMode) throw new InvalidOperationException("Migration requires the real MAR probe.");
        var cacheMode = marMode || Environment.GetEnvironmentVariable("MAGNOLIE_272_CACHE_FIXTURE") == "1";
        var packagedRuntime = runtime;
        string? legacyRuntime = null, markerDigest = null, sentinelDigest = null;
        string[]? legacyFiles = null;
        if (marMode)
        {
            string[]? existingSnapshot = null;
            if (migrationMode)
            {
                legacyRuntime = Path.Combine(temp, "owner-runtime-legacy");
                legacyFiles = LegacyRuntimeFiles(legacyRuntime);
                var live = Path.Combine(profile, "live-profile");
                existingSnapshot = await ProbeLegacyProfileAsync(legacyRuntime, live, nativeHost, deadline.Token);
                markerDigest = FileDigest(Path.Combine(live, "magnolie-managed.json"));
                sentinelDigest = FileDigest(Path.Combine(live, "magnolie-review-272-sentinel.txt"));
            }
            (runtime, profile) = await ProbeMarStageAsync(packagedRuntime, profile, deadline.Token, existingSnapshot);
        }
        else if (cacheMode)
        {
            (packagedRuntime, runtime) = PrepareCacheFixture(runtime, profile, deadline.Token);
        }
        int launcher = 0;
        void ObserveStart(string line)
        {
            if (line.StartsWith("started-pid=", StringComparison.Ordinal) &&
                int.TryParse(line["started-pid=".Length..], out int pid)) launcher = pid;
        }
        try
        {
            if (!cacheMode) await CheckFileUsersControlAsync(profile, deadline.Token);
            await ManagedInternetAccounts.EnsureStartedAsync(deadline.Token, profile, packagedRuntime, nativeHost, ObserveStart);
            TestAssert.That(launcher > 0, "Cold launch not observed.");
            var cold = await ObserveAsync("cold", runtime, profile, nativeHost, launcher, deadline.Token);
            await ObserveComponentsAsync("cold", runtime, profile, nativeHost, cold, deadline.Token, marMode ? packagedRuntime : null);
            int originalLauncher = launcher;
            if (cacheMode)
            {
                await ManagedInternetAccounts.EnsureStartedAsync(deadline.Token, profile, packagedRuntime, nativeHost, ObserveStart);
                TestAssert.That(launcher == originalLauncher, "Cache warm attach launched another process.");
                Console.WriteLine(new JsonObject { ["cacheAttachPhase"] = "cold-ready", ["noNewLauncher"] = true }.ToJsonString());
            }
            else
            {
                await MeasureStartGuardAsync("cold-ready", runtime, profile, nativeHost, cold.Browser, deadline.Token);
                await MeasureWarmAttachAsync("cold-ready", runtime, profile, nativeHost, ObserveStart, deadline.Token);
            }
            TestAssert.That(launcher == originalLauncher, "Warm attach launched another process.");
            var again = await ObserveAsync("reconnect", runtime, profile, nativeHost, launcher, deadline.Token);
            await ObserveComponentsAsync("reconnect", runtime, profile, nativeHost, again, deadline.Token, marMode ? packagedRuntime : null);
            TestAssert.That(cold == again, "Repeated pipe connection changed browser/host identity.");
            using var previousBrowser = Process.GetProcessById(cold.Browser);
            await ManagedInternetAccounts.StopAsync();
            await previousBrowser.WaitForExitAsync(deadline.Token);
            TestAssert.That(!ManagedInternetAccounts.ProfileIsLocked(profile), "Old profile remains locked after stop.");
            LogFileUsers("stopped", QueryFileUsers(Path.Combine(profile, "parent.lock")), null);
            launcher = 0;
            await ManagedInternetAccounts.EnsureStartedAsync(deadline.Token, profile, packagedRuntime, nativeHost, ObserveStart);
            TestAssert.That(launcher > 0, "Warm launch not observed.");
            var warm = await ObserveAsync("warm", runtime, profile, nativeHost, launcher, deadline.Token);
            await ObserveComponentsAsync("warm", runtime, profile, nativeHost, warm, deadline.Token, marMode ? packagedRuntime : null);
            originalLauncher = launcher;
            if (cacheMode)
            {
                await ManagedInternetAccounts.EnsureStartedAsync(deadline.Token, profile, packagedRuntime, nativeHost, ObserveStart);
                TestAssert.That(launcher == originalLauncher, "Cache warm attach launched another process.");
                Console.WriteLine(new JsonObject { ["cacheAttachPhase"] = "restart-ready", ["noNewLauncher"] = true }.ToJsonString());
            }
            else
            {
                await MeasureStartGuardAsync("restart-ready", runtime, profile, nativeHost, warm.Browser, deadline.Token);
                await MeasureWarmAttachAsync("restart-ready", runtime, profile, nativeHost, ObserveStart, deadline.Token);
            }
            TestAssert.That(launcher == originalLauncher, "Repeated warm attach launched another process.");
            var warmAgain = await ObserveAsync("warm-reconnect", runtime, profile, nativeHost, launcher, deadline.Token);
            await ObserveComponentsAsync("warm-reconnect", runtime, profile, nativeHost, warmAgain, deadline.Token, marMode ? packagedRuntime : null);
            TestAssert.That(warm == warmAgain, "Warm repeated pipe connection changed browser/host identity.");
            if (migrationMode)
            {
                using var migratedBrowser = Process.GetProcessById(warm.Browser);
                await ManagedInternetAccounts.StopAsync();
                await migratedBrowser.WaitForExitAsync(deadline.Token);
                TestAssert.That(!ManagedInternetAccounts.ProfileIsLocked(profile), "Migrated profile remains locked.");
                var migrated = ManagedAccountRuntimePolicy.ProfileRequirement(profile);
                TestAssert.That(migrated is not null && migrated.Version == MozillaRuntimeBuild.Parse("160.0").Version &&
                    migrated.BuildId > 0, "Existing profile did not record the migrated runtime.");
                TestAssert.That(FileDigest(Path.Combine(profile, "magnolie-managed.json")) == markerDigest &&
                    FileDigest(Path.Combine(profile, "magnolie-review-272-sentinel.txt")) == sentinelDigest &&
                    !File.Exists(Path.Combine(profile, "magnolie-extension-transaction.json")) &&
                    legacyFiles!.SequenceEqual(LegacyRuntimeFiles(legacyRuntime!)),
                    "Migration lost fixture data, ownership, or left recovery pending.");
                Console.WriteLine(new JsonObject { ["migrationPhase"] = "migrated-stopped", ["version"] = migrated!.Version.ToString(),
                    ["sameProfile"] = true, ["sentinelUnchanged"] = true, ["ownerUnchanged"] = true,
                    ["legacyPackageUnchanged"] = true, ["recoveryPending"] = false }.ToJsonString());
            }
            Console.WriteLine("272 REAL RUNTIME OBSERVATION COMPLETE: 4 new phases; inspect ownerCandidate fields, not an authorization proof.");
            return 0;
        }
        finally { await ManagedInternetAccounts.StopAsync(); }
    }
}
