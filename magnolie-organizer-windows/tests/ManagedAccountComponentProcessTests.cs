using System.Diagnostics;
using System.Globalization;
using System.IO.Compression;
using System.Security.Cryptography;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

// Every worker calls the real product path in a separate process. A parent kill
// bypasses the update catch/finally blocks, unlike an injected IOException.
internal static class ManagedAccountComponentProcessTests
{
    private static readonly string[] Ids =
        ["tbsync@jobisoft.de", "eas4tbsync@jobisoft.de", ThunderbirdBridge.ExtensionId];
    private static readonly TimeSpan Deadline = TimeSpan.FromSeconds(20);
    private const string FixtureMarker = "SYNTHETIC MAGNOLIE COMPONENT PROCESS TEST 272";

    private sealed record FileState(string Hash, long Stamp);

    private static string Hash(string path)
    {
        using var stream = File.OpenRead(path);
        return Convert.ToHexString(SHA256.HashData(stream));
    }

    private static FileState State(string path) => new(Hash(path), File.GetLastWriteTimeUtc(path).Ticks);

    private static void Addon(string path, string id, string version)
    {
        using var file = new FileStream(path, FileMode.Create, FileAccess.Write, FileShare.None);
        using var archive = new ZipArchive(file, ZipArchiveMode.Create);
        using var writer = new StreamWriter(archive.CreateEntry("manifest.json").Open());
        writer.Write(new JsonObject { ["version"] = version,
            ["browser_specific_settings"] = new JsonObject { ["gecko"] = new JsonObject { ["id"] = id } } }.ToJsonString());
    }

    private sealed class Fixture : IDisposable
    {
        internal string Root { get; } = Path.Combine(Path.GetTempPath(), "magnolie 272 process " + Guid.NewGuid().ToString("N"));
        internal string Runtime => Path.Combine(Root, "runtime");
        internal string Profile => Path.Combine(Root, "profile");
        internal string Bridge => Path.Combine(Root, "bridge.xpi");
        internal string Journal => Path.Combine(Profile, "magnolie-extension-transaction.json");
        internal string[] Sources => [Path.Combine(Runtime, "magnolie-extensions", Ids[0] + ".xpi"),
            Path.Combine(Runtime, "magnolie-extensions", Ids[1] + ".xpi"), Bridge];
        internal string[] Targets => Ids.Select(id => Path.Combine(Profile, "extensions", id + ".xpi")).ToArray();
        internal string[] Data => [Path.Combine(Profile, "keep-account-data"), Path.Combine(Profile, "magnolie-managed.json"),
            Path.Combine(Profile, "user.js"), Path.Combine(Profile, "extensions.json")];
        internal FileState[] Old { get; }
        private readonly string[] dataHashes;

        internal Fixture(bool existing = true)
        {
            Directory.CreateDirectory(Path.Combine(Runtime, "magnolie-extensions"));
            File.WriteAllText(Path.Combine(Root, "fixture.txt"), FixtureMarker);
            File.WriteAllText(Path.Combine(Runtime, "thunderbird.exe"), "SYNTHETIC EXECUTABLE; NEVER STARTED");
            File.WriteAllText(Path.Combine(Runtime, "runtime.json"), "SYNTHETIC RUNTIME; PREPARE ONLY");
            SetSourceVersion("1.0");
            if (!existing) { Old = []; dataHashes = []; return; }
            ManagedInternetAccounts.PrepareProfile(Profile, Runtime, Bridge, "de");
            File.WriteAllText(Data[0], "SYNTHETIC ACCOUNT DATA");
            File.WriteAllText(Data[3], new JsonObject { ["addons"] = new JsonArray(Ids.Select(id => (JsonNode)new JsonObject
                { ["id"] = id, ["version"] = "1.0" }).ToArray()) }.ToJsonString());
            // Deliberately distinct timestamps also detect incomplete rollback.
            for (int i = 0; i < Targets.Length; i++)
                File.SetLastWriteTimeUtc(Targets[i], new DateTime(2024, 1, 2, 3, 4, 6 + 2 * i, DateTimeKind.Utc));
            Old = Targets.Select(State).ToArray();
            dataHashes = Data.Select(Hash).ToArray();
        }

        internal void SetSourceVersion(string version)
        {
            for (int i = 0; i < Ids.Length; i++) Addon(Sources[i], Ids[i], version);
        }

        internal void AssertData() => TestAssert.That(Data.Select(Hash).SequenceEqual(dataHashes),
            "Component process failure changed account, ownership, preferences or extension cache bytes.");

        internal void AssertOriginal()
        {
            TestAssert.That(Targets.Select(State).SequenceEqual(Old), "Fresh-process recovery did not restore every original XPI hash and timestamp.");
            AssertData();
            TestAssert.That(!File.Exists(Journal), "Successful recovery left an active transaction journal.");
        }

        internal void AssertNew()
        {
            TestAssert.That(Targets.Select(Hash).SequenceEqual(Sources.Select(Hash)), "Retry did not publish the complete validated XPI set.");
            if (dataHashes.Length > 0) AssertData();
            TestAssert.That(!File.Exists(Journal), "Complete retry left an active transaction journal.");
        }

        internal Dictionary<string, FileState> Snapshot() => Directory.EnumerateFiles(Profile, "*", SearchOption.AllDirectories)
            .Where(path => Path.GetFileName(path) is not ("parent.lock" or "magnolie-extension-transaction.lock"))
            .ToDictionary(path => Path.GetRelativePath(Profile, path), State, StringComparer.Ordinal);

        internal void AssertSnapshot(Dictionary<string, FileState> before)
        {
            var after = Snapshot();
            TestAssert.That(before.Count == after.Count && before.All(entry => after.TryGetValue(entry.Key, out var actual) && actual == entry.Value),
                "A competing process changed the active set, recovery records or profile data while another process owned the gate.");
        }

        public void Dispose() { if (Directory.Exists(Root)) Directory.Delete(Root, true); }
    }

    private sealed class Worker : IAsyncDisposable
    {
        internal Process Process { get; }
        private readonly Task<string> output;
        private readonly Task<string> errors;

        internal Worker(Fixture fixture, string operation, int index = -1)
        {
            var executable = Environment.ProcessPath ?? throw new InvalidOperationException("Missing test host executable.");
            var start = new ProcessStartInfo(executable)
            { UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true, CreateNoWindow = true };
            if (string.Equals(Path.GetFileNameWithoutExtension(executable), "dotnet", StringComparison.OrdinalIgnoreCase))
                start.ArgumentList.Add(typeof(ManagedAccountComponentProcessTests).Assembly.Location);
            foreach (var argument in new[] { "--managed-component-worker", operation, fixture.Root, index.ToString(CultureInfo.InvariantCulture) })
                start.ArgumentList.Add(argument);
            Process = System.Diagnostics.Process.Start(start) ?? throw new InvalidOperationException("Component fixture worker did not start.");
            output = Process.StandardOutput.ReadToEndAsync();
            errors = Process.StandardError.ReadToEndAsync();
        }

        internal async Task WaitForCheckpointAsync(Fixture fixture, string checkpoint)
        {
            var path = Path.Combine(fixture.Root, checkpoint);
            using var timeout = new CancellationTokenSource(Deadline);
            while (!File.Exists(path))
            {
                if (Process.HasExited)
                    throw new InvalidOperationException("Component worker exited before checkpoint: " + await output + await errors);
                await Task.Delay(20, timeout.Token);
            }
            TestAssert.That(!Process.HasExited, "Component worker exited instead of waiting for the parent kill.");
        }

        internal async Task ExpectExitAsync(int expected)
        {
            using var timeout = new CancellationTokenSource(Deadline);
            await Process.WaitForExitAsync(timeout.Token);
            TestAssert.That(Process.ExitCode == expected,
                $"Component worker exit {Process.ExitCode}, expected {expected}: " + await output + await errors);
        }

        internal async Task KillAsync()
        {
            TestAssert.That(!Process.HasExited, "Component worker exited before the deliberate process kill.");
            Process.Kill(entireProcessTree: true);
            using var timeout = new CancellationTokenSource(Deadline);
            await Process.WaitForExitAsync(timeout.Token);
            TestAssert.That(Process.ExitCode != 0, "Killed component worker reported normal completion.");
        }

        public async ValueTask DisposeAsync()
        {
            try
            {
                if (!Process.HasExited) { Process.Kill(entireProcessTree: true); await Process.WaitForExitAsync().WaitAsync(Deadline); }
                await Task.WhenAll(output, errors).WaitAsync(Deadline);
            }
            finally { Process.Dispose(); }
        }
    }

    private static void PauseAt(string root, string checkpoint)
    {
        File.WriteAllText(Path.Combine(root, checkpoint), "REACHED");
        // The parent must kill us. A timeout is a failed test, never a successful
        // simulation of the product catch/finally behavior.
        Thread.Sleep(TimeSpan.FromSeconds(40));
        throw new TimeoutException("Parent did not kill the component test worker.");
    }

    internal static Task<int> RunWorkerAsync(string[] args)
    {
        if (args.Length != 4 || args[0] != "--managed-component-worker") return Task.FromResult(90);
        try
        {
            var root = Path.GetFullPath(args[2]);
            if (File.ReadAllText(Path.Combine(root, "fixture.txt")) != FixtureMarker) return Task.FromResult(91);
            var profile = Path.Combine(root, "profile");
            var runtime = Path.Combine(root, "runtime");
            var bridge = Path.Combine(root, "bridge.xpi");
            var index = int.Parse(args[3], CultureInfo.InvariantCulture);
            switch (args[1])
            {
                case "replace":
                    ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de", replaced =>
                    { if (replaced == index) PauseAt(root, "replace-reached"); });
                    return Task.FromResult(92);
                case "recover-missing":
                    try { ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de"); }
                    catch (FileNotFoundException) { return Task.FromResult(0); }
                    throw new InvalidOperationException("Unavailable runtime was accepted.");
                case "recover-pause":
                    ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de", afterExtensionRestore: restored =>
                    { if (restored == index) PauseAt(root, "restore-reached"); });
                    return Task.FromResult(96);
                case "recover-invalid":
                    try { ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de"); }
                    catch (InvalidDataException error) when (error.Message == "Unexpected account extension identity.") { return Task.FromResult(0); }
                    throw new InvalidOperationException("Invalid provider identity was accepted.");
                case "prepare-reject":
                    try { ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de"); }
                    catch (Exception error) when (error is IOException or UnauthorizedAccessException) { return Task.FromResult(0); }
                    throw new InvalidOperationException("Concurrent profile preparation was accepted.");
                case "prepare":
                    ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de");
                    return Task.FromResult(0);
                case "initialize":
                    ManagedInternetAccounts.InitializeProfile(profile, () => PauseAt(root, "initialize-staged"));
                    return Task.FromResult(99);
                case "startup":
                    return RunStartupWorkerAsync(root, profile, pause: true);
                case "startup-recover-missing":
                    return RunStartupWorkerAsync(root, profile, pause: false);
                case "lock-parent":
                    using (var locked = new FileStream(Path.Combine(profile, "parent.lock"), FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None))
                        PauseAt(root, "parent-locked");
                    return Task.FromResult(93);
                default:
                    return Task.FromResult(94);
            }
        }
        catch (Exception error)
        {
            Console.Error.WriteLine(error);
            return Task.FromResult(95);
        }
    }

    private static async Task<int> RunStartupWorkerAsync(string root, string profile, bool pause)
    {
        bool gateSeen = false;
        try
        {
            using var timeout = new CancellationTokenSource(Deadline);
            await ManagedInternetAccounts.EnsureStartedAsync(timeout.Token, profile, Path.Combine(root, "missing-runtime"),
                diagnostics: checkpoint =>
                {
                    if (checkpoint != "profile-preparation-locked") return;
                    gateSeen = true;
                    if (pause) PauseAt(root, "startup-locked");
                }, testPipeName: "magnolie-272-test-" + Guid.NewGuid().ToString("N"));
            return 97;
        }
        catch (Exception error) when (!pause && gateSeen && error is FileNotFoundException or DirectoryNotFoundException)
        {
            return 0;
        }
        catch (Exception error)
        {
            Console.Error.WriteLine(error);
            return 98;
        }
    }

    private static async Task RunWorkerToExitAsync(Fixture fixture, string operation)
    {
        await using var worker = new Worker(fixture, operation);
        await worker.ExpectExitAsync(0);
    }

    private static async Task KillAndRecoverAsync(int index, bool invalidSource)
    {
        using var fixture = new Fixture();
        fixture.SetSourceVersion("2.0");
        await using (var worker = new Worker(fixture, "replace", index))
        {
            await worker.WaitForCheckpointAsync(fixture, "replace-reached");
            TestAssert.That(File.Exists(fixture.Journal), "Checkpoint was reached without a durable recovery journal.");
            for (int member = 0; member < Ids.Length; member++)
                TestAssert.That(Hash(fixture.Targets[member]) == (member <= index ? Hash(fixture.Sources[member]) : fixture.Old[member].Hash),
                    "Process-kill checkpoint did not have the expected partially replaced set.");
            fixture.AssertData();
            if (index == 0 && !invalidSource)
            {
                var before = fixture.Snapshot();
                await RunWorkerToExitAsync(fixture, "prepare-reject");
                fixture.AssertSnapshot(before);
            }
            await worker.KillAsync();
        }
        TestAssert.That(File.Exists(fixture.Journal), "Process kill unexpectedly executed successful transaction cleanup.");
        if (invalidSource)
        {
            Addon(fixture.Sources[1], "wrong@example.invalid", "2.0");
            await RunWorkerToExitAsync(fixture, "recover-invalid");
            fixture.AssertOriginal();
            Addon(fixture.Sources[1], Ids[1], "2.0");
        }
        else
        {
            Directory.Move(fixture.Runtime, fixture.Runtime + "-offline");
            File.Move(fixture.Bridge, fixture.Bridge + "-offline");
            await RunWorkerToExitAsync(fixture, "recover-missing");
            fixture.AssertOriginal();
            Directory.Move(fixture.Runtime + "-offline", fixture.Runtime);
            File.Move(fixture.Bridge + "-offline", fixture.Bridge);
        }
        await RunWorkerToExitAsync(fixture, "prepare");
        fixture.AssertNew();
        Console.WriteLine($"272 PROCESS killed-after={index}, source={(invalidSource ? "invalid" : "offline")}: PASS");
    }

    private static async Task LockedProfileAsync()
    {
        using var fixture = new Fixture();
        fixture.SetSourceVersion("2.0");
        await using (var locker = new Worker(fixture, "lock-parent"))
        {
            await locker.WaitForCheckpointAsync(fixture, "parent-locked");
            var before = fixture.Snapshot();
            await RunWorkerToExitAsync(fixture, "prepare-reject");
            fixture.AssertSnapshot(before);
            fixture.AssertOriginal();
            await locker.KillAsync();
        }
        await RunWorkerToExitAsync(fixture, "prepare");
        fixture.AssertNew();
        Console.WriteLine("272 PROCESS parent.lock refusal and retry: PASS");
    }

    private static async Task InterruptedRecoveryAsync()
    {
        using var fixture = new Fixture();
        fixture.SetSourceVersion("2.0");
        await using (var update = new Worker(fixture, "replace", 2))
        {
            await update.WaitForCheckpointAsync(fixture, "replace-reached");
            await update.KillAsync();
        }
        Directory.Move(fixture.Runtime, fixture.Runtime + "-offline");
        File.Move(fixture.Bridge, fixture.Bridge + "-offline");
        await using (var recovery = new Worker(fixture, "recover-pause", 2))
        {
            await recovery.WaitForCheckpointAsync(fixture, "restore-reached");
            TestAssert.That(File.Exists(fixture.Journal) && State(fixture.Targets[2]) == fixture.Old[2] &&
                Hash(fixture.Targets[0]) != fixture.Old[0].Hash && Hash(fixture.Targets[1]) != fixture.Old[1].Hash,
                "Recovery checkpoint did not preserve a resumable partially restored transaction.");
            fixture.AssertData();
            await recovery.KillAsync();
        }
        await RunWorkerToExitAsync(fixture, "recover-missing");
        fixture.AssertOriginal();
        Directory.Move(fixture.Runtime + "-offline", fixture.Runtime);
        File.Move(fixture.Bridge + "-offline", fixture.Bridge);
        await RunWorkerToExitAsync(fixture, "prepare");
        fixture.AssertNew();
        Console.WriteLine("272 PROCESS second kill during rollback and fresh-process recovery: PASS");
    }

    private static async Task StartupGateAsync()
    {
        using var fixture = new Fixture();
        fixture.SetSourceVersion("2.0");
        await using (var startup = new Worker(fixture, "startup"))
        {
            await startup.WaitForCheckpointAsync(fixture, "startup-locked");
            var before = fixture.Snapshot();
            await RunWorkerToExitAsync(fixture, "prepare-reject");
            fixture.AssertSnapshot(before);
            fixture.AssertOriginal();
            await startup.KillAsync();
        }
        await RunWorkerToExitAsync(fixture, "prepare");
        fixture.AssertNew();
        Console.WriteLine("272 PROCESS actual startup excludes concurrent preparation and releases gate after kill: PASS");
    }

    private static async Task StartupRecoveryAsync()
    {
        using var fixture = new Fixture();
        fixture.SetSourceVersion("2.0");
        await using (var update = new Worker(fixture, "replace", 1))
        {
            await update.WaitForCheckpointAsync(fixture, "replace-reached");
            await update.KillAsync();
        }
        await RunWorkerToExitAsync(fixture, "startup-recover-missing");
        fixture.AssertOriginal();
        TestAssert.That(!Directory.Exists(Path.Combine(fixture.Root, "runtime-cache")),
            "Offline startup recovery unexpectedly prepared a runtime cache.");
        await RunWorkerToExitAsync(fixture, "prepare");
        fixture.AssertNew();
        Console.WriteLine("272 PROCESS actual startup recovers before missing runtime: PASS");
    }

    private static async Task FirstSetupAsync()
    {
        using var fixture = new Fixture(existing: false);
        await using (var worker = new Worker(fixture, "replace", 0))
        {
            await worker.WaitForCheckpointAsync(fixture, "replace-reached");
            await worker.KillAsync();
        }
        Directory.Move(fixture.Runtime, fixture.Runtime + "-offline");
        await RunWorkerToExitAsync(fixture, "recover-missing");
        TestAssert.That(fixture.Targets.All(path => !File.Exists(path)) && !File.Exists(fixture.Journal) &&
            File.Exists(Path.Combine(fixture.Profile, "magnolie-managed.json")),
            "First-setup recovery left partial XPIs or lost its owned-resume marker.");
        Directory.Move(fixture.Runtime + "-offline", fixture.Runtime);
        await RunWorkerToExitAsync(fixture, "prepare");
        fixture.AssertNew();
        Console.WriteLine("272 PROCESS first setup kill and offline recovery: PASS");
    }

    private static async Task ProfileInitializationAsync()
    {
        using var fixture = new Fixture(existing: false);
        string staged;
        await using (var initialize = new Worker(fixture, "initialize"))
        {
            await initialize.WaitForCheckpointAsync(fixture, "initialize-staged");
            TestAssert.That(!Directory.Exists(fixture.Profile), "Profile was published before its ownership marker was staged.");
            staged = Directory.GetDirectories(fixture.Root, ".magnolie-profile-*").Single();
            AssertSmallOwnedStage(staged);
            await initialize.KillAsync();
        }
        TestAssert.That(!Directory.Exists(fixture.Profile), "Process kill left an unowned destination profile that would permanently reject retry.");
        // A pre-publication kill can leave this one tiny owned staging directory.
        // It contains only the marker, never copied XPIs or account data; no
        // assertion grants permission to recursively delete similarly named paths.
        AssertSmallOwnedStage(staged);
        await RunWorkerToExitAsync(fixture, "prepare");
        fixture.AssertNew();
        if (Directory.Exists(staged)) AssertSmallOwnedStage(staged);

        var equivalent = Path.Combine(fixture.Root, "trailing-separator-profile");
        ManagedInternetAccounts.PrepareProfile(equivalent + Path.DirectorySeparatorChar, fixture.Runtime, fixture.Bridge, "de");
        TestAssert.That(File.Exists(Path.Combine(equivalent, "magnolie-managed.json")) &&
            Ids.Select(id => Hash(Path.Combine(equivalent, "extensions", id + ".xpi"))).SequenceEqual(fixture.Sources.Select(Hash)),
            "An equivalent profile path with a trailing separator broke atomic first setup.");

        var unowned = Path.Combine(fixture.Root, "unowned-profile");
        Directory.CreateDirectory(unowned);
        var sentinel = Path.Combine(unowned, "keep-unowned-data");
        File.WriteAllText(sentinel, "SYNTHETIC UNOWNED PROFILE DATA");
        var original = State(sentinel);
        TestAssert.Throws<InvalidDataException>(() => ManagedInternetAccounts.InitializeProfile(unowned),
            "Atomic first setup claimed an existing unowned profile.");
        TestAssert.That(State(sentinel) == original && Directory.EnumerateFileSystemEntries(unowned).Single() == sentinel,
            "Unowned-profile refusal modified existing data or installed an ownership marker.");
        Console.WriteLine("272 PROCESS atomic profile initialization kill, retry and unowned refusal: PASS");
    }

    private static void AssertSmallOwnedStage(string staged)
    {
        var marker = Path.Combine(staged, "magnolie-managed.json");
        TestAssert.That(Directory.EnumerateFileSystemEntries(staged).Single() == marker && new FileInfo(marker).Length <= 1024 &&
            JsonNode.Parse(File.ReadAllText(marker))?["schema"]?.GetValue<int>() == 1,
            "Interrupted profile initialization left more than its small ownership marker in staging.");
    }

    internal static async Task RunAsync()
    {
        await RunFileRecoveryAsync();
        await StartupGateAsync();
        await StartupRecoveryAsync();
    }

    // The full group always runs startup too. This explicit subset is useful
    // on source-build hosts that do not permit named-pipe transport.
    internal static async Task RunFileRecoveryAsync()
    {
        for (int index = 0; index < Ids.Length; index++) await KillAndRecoverAsync(index, invalidSource: false);
        await KillAndRecoverAsync(1, invalidSource: true);
        await InterruptedRecoveryAsync();
        await LockedProfileAsync();
        await ProfileInitializationAsync();
        await FirstSetupAsync();
    }

    internal static Task ParentLockOnlyAsync() => LockedProfileAsync();
}
