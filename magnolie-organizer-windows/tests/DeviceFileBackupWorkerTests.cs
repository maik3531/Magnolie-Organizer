using System.Diagnostics;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class DeviceFileBackupWorkerTests
{
    private static readonly NativeBackupIdleObservation Healthy = new(NativeMediaBackupPolicy.MinimumIdleMs,
        0, NativeMediaBackupPolicy.MinimumAvailableBytes);
    private static NativeBackupIdlePermit Idle() => new(() => Healthy, () => { });
    private static NativeMediaBackupParent[] Sources(int count) => Enumerable.Range(0, count).Select(index =>
        new NativeMediaBackupParent(@"C:\synthetic-backup-" + index, @"\\?\Volume{00000000-0000-0000-0000-000000000001}\backup-" + index,
            new DeviceFileNativeDirectory.Identity(1, (ulong)index + 1, 0))).ToArray();
    private static NativeMediaBackupMaintenanceResult None() => new(false, false, "no_candidate");
    private static NativeMediaBackupMaintenanceResult Attempted(bool compressed = false)
        => new(true, compressed, compressed ? "compressed" : "unprofitable");

    private sealed class Release(Action release) : IDisposable
    {
        private Action? action = release;
        public void Dispose() => Interlocked.Exchange(ref action, null)?.Invoke();
    }

    private static void Reject(Action action)
    {
        try { action(); }
        catch (InvalidDataException) { return; }
        catch (OperationCanceledException) { return; }
        throw new InvalidOperationException("Revoked native work was accepted.");
    }

    internal static Task PreAttemptRotationAsync()
    {
        var sources = Sources(3); var visited = new List<NativeMediaBackupParent>();
        var pass = new NativeBackupMaintenancePass(() => 1000);
        var result = pass.Run(Idle(), sources, (source, attempt) =>
        {
            visited.Add(source);
            if (source == sources[0]) throw new IOException("offline source");
            if (source == sources[1]) throw new InvalidDataException("unavailable catalog");
            attempt(); return Attempted(compressed: true);
        });
        TestAssert.That(result == new NativeBackupMaintenancePassResult(3, 1, 1, 2) && visited.SequenceEqual(sources),
            "Offline/pre-attempt catalog failures prevented the later eligible source from being considered.");
        return Task.CompletedTask;
    }

    internal static Task AttemptFailureBudgetAsync()
    {
        foreach (var count in new[] { 2, 16 })
        {
            var sources = Sources(count); var pass = new NativeBackupMaintenancePass(() => 1000); var calls = 0;
            var failed = pass.Run(Idle(), sources, (source, attempt) =>
            {
                TestAssert.That(source == sources[0], "One failed actual attempt fell through to another catalog.");
                calls++; attempt(); throw new IOException("compression interrupted");
            });
            TestAssert.That(calls == 1 && failed == new NativeBackupMaintenancePassResult(1, 1, 0, 1),
                "A failed compression did not consume the entire pass budget.");
            NativeMediaBackupParent? resumed = null;
            var next = pass.Run(Idle(), sources, (source, attempt) => { resumed = source; attempt(); return Attempted(); });
            TestAssert.That(resumed == sources[1] && next == new NativeBackupMaintenancePassResult(1, 1, 0, 0),
                "The next pass lost rotation or retried the failed first catalog immediately.");
        }
        return Task.CompletedTask;
    }

    internal static Task ScanBoundsAndClockAsync()
    {
        var pass = new NativeBackupMaintenancePass(() => 1000);
        TestAssert.That(pass.Run(Idle(), [], (_, _) => throw new InvalidOperationException("Empty sources were visited.")) ==
            new NativeBackupMaintenancePassResult(0, 0, 0, 0), "Empty maintenance pass created work.");
        var sources = Sources(40); var visited = new List<NativeMediaBackupParent>();
        for (var index = 0; index < 3; index++)
        {
            var scanned = pass.Run(Idle(), sources, (source, _) => { visited.Add(source); return None(); });
            TestAssert.That(scanned == new NativeBackupMaintenancePassResult(16, 0, 0, 0), "No-candidate scan exceeded sixteen sources or invented attempts.");
        }
        TestAssert.That(visited.SequenceEqual(sources.Concat(sources.Take(8))), "Bounded scan did not rotate across all historical sources.");
        var failures = new NativeBackupMaintenancePass(() => 1000).Run(Idle(), sources, (_, _) => throw new IOException("offline"));
        TestAssert.That(failures == new NativeBackupMaintenancePassResult(16, 0, 0, 16), "Pre-attempt exceptions bypassed the scan bound.");
        foreach (var stopAt in new long[] { 11000, 999 })
        {
            long now = 1000; var calls = 0; var bounded = new NativeBackupMaintenancePass(() => now);
            Reject(() => bounded.Run(Idle(), sources, (_, _) => { calls++; now = stopAt; return None(); }));
            TestAssert.That(calls == 1, "Expired/reversed monotonic clock permitted another catalog.");
        }
        return Task.CompletedTask;
    }

    internal static Task RevocationEscapesAsync()
    {
        for (var scenario = 0; scenario < 4; scenario++)
        {
            using var stop = new CancellationTokenSource();
            NativeBackupIdleObservation? observation = Healthy; var bookCurrent = true; var calls = 0;
            var permit = new NativeBackupIdlePermit(() => observation,
                () => { if (!bookCurrent) throw new InvalidDataException("book changed"); }, stop.Token);
            var pass = new NativeBackupMaintenancePass(() => 1000);
            Reject(() => pass.Run(permit, Sources(2), (_, attempt) =>
            {
                calls++; attempt();
                if (scenario == 0) observation = Healthy with { IdleMs = 0 };
                if (scenario == 1) observation = Healthy with { AvailableBytes = 0 };
                if (scenario == 2) bookCurrent = false;
                if (scenario == 3) stop.Cancel();
                permit.Require(); return Attempted();
            }));
            TestAssert.That(calls == 1, "Activity/book/stop revocation was swallowed as an ordinary catalog failure.");
            observation = Healthy; bookCurrent = true;
            Reject(permit.Require); // A later idle sample never revives this attempt.
            var next = pass.Run(Idle(), Sources(2), (_, attempt) => { attempt(); return Attempted(); });
            TestAssert.That(next.Attempted == 1, "Failed pass left the single-run admission stuck.");
        }
        NativeBackupIdleObservation? lateObservation = Healthy;
        var latePermit = new NativeBackupIdlePermit(() => lateObservation, () => { });
        var latePass = new NativeBackupMaintenancePass(() => 1000);
        Reject(() => latePass.Run(latePermit, Sources(1), (_, attempt) =>
        {
            attempt(); lateObservation = Healthy with { IdleMs = 0 };
            return Attempted(compressed: true);
        }));
        lateObservation = Healthy; Reject(latePermit.Require);
        return Task.CompletedTask;
    }

    internal static async Task ConcurrentPassAsync()
    {
        using var entered = new ManualResetEventSlim(); using var release = new ManualResetEventSlim();
        var pass = new NativeBackupMaintenancePass(() => 1000); var calls = 0; var sources = Sources(1);
        var running = Task.Factory.StartNew(() => pass.Run(Idle(), sources, (_, attempt) =>
        {
            Interlocked.Increment(ref calls); attempt(); entered.Set();
            TestAssert.That(release.Wait(TimeSpan.FromSeconds(10)), "Concurrent pass fixture was not released.");
            return Attempted();
        }), CancellationToken.None, TaskCreationOptions.LongRunning, TaskScheduler.Default);
        try
        {
            TestAssert.That(entered.Wait(TimeSpan.FromSeconds(10)), "Actual maintenance callback did not start.");
            TestAssert.Throws<InvalidDataException>(() => pass.Run(Idle(), sources, (_, _) =>
            { Interlocked.Increment(ref calls); return None(); }), "Concurrent pass entered the catalog callback.");
        }
        finally { release.Set(); }
        var result = await running.WaitAsync(TimeSpan.FromSeconds(10));
        TestAssert.That(calls == 1 && result.Attempted == 1, "Concurrent pass duplicated actual work.");
        TestAssert.That(pass.Run(Idle(), sources, (_, _) => None()).Checked == 1, "Completed pass did not release its admission.");
    }

    internal static Task GateOwnershipAsync()
    {
        var acquired = 0; var released = 0;
        var gate = new NativeMediaWorkGate(() => { acquired++; return new Release(() => released++); });
        var first = gate.AcquireMedia(); var second = gate.AcquireMedia();
        TestAssert.That(acquired == 1 && gate.TryMaintenance() is null, "Shared media acquired duplicate OS ownership or admitted maintenance.");
        first.Dispose(); first.Dispose();
        TestAssert.That(released == 0 && gate.TryMaintenance() is null, "A duplicate/partial media release freed the shared owner.");
        second.Dispose();
        TestAssert.That(released == 1, "Last media owner failed to release native admission.");
        var maintenance = gate.TryMaintenance() ?? throw new InvalidOperationException("Idle maintenance admission missing.");
        maintenance.Require();
        using (gate.AcquireMedia()) maintenance.Require(); // The synchronous catalog uses the same dedicated thread.
        TestAssert.That(acquired == 2 && released == 1 && gate.TryMaintenance() is null, "Nested catalog detached or duplicated maintenance admission.");
        maintenance.Dispose(); maintenance.Dispose();
        TestAssert.That(released == 2, "Maintenance release was duplicated or lost.");
        Reject(maintenance.Require);
        using var recovered = gate.AcquireMedia();
        TestAssert.That(acquired == 3, "Foreground media did not resume after maintenance release.");
        return Task.CompletedTask;
    }

    internal static Task GateCrossThreadRevocationAsync()
    {
        var released = 0; var gate = new NativeMediaWorkGate(() => new Release(() => released++));
        using (var maintenance = gate.TryMaintenance() ?? throw new InvalidOperationException("Maintenance admission missing."))
        {
            Task.Factory.StartNew(() =>
            {
                TestAssert.Throws<InvalidDataException>(maintenance.Require, "Maintenance authority flowed to another thread.");
                TestAssert.Throws<InvalidDataException>(() => gate.AcquireMedia().Dispose(), "Other-thread media ran beside maintenance.");
            }, CancellationToken.None, TaskCreationOptions.LongRunning, TaskScheduler.Default).GetAwaiter().GetResult();
            Reject(maintenance.Require);
            TestAssert.Throws<InvalidDataException>(() => gate.AcquireMedia().Dispose(), "Revoked maintenance retained its nested-catalog exemption.");
            TestAssert.That(released == 0 && gate.TryMaintenance() is null, "Foreground request released a still-running maintenance owner.");
        }
        TestAssert.That(released == 1, "Revoked owner did not release admission after ending.");
        using (var maintenance = gate.TryMaintenance() ?? throw new InvalidOperationException("Fresh maintenance admission missing."))
        {
            gate.RevokeMaintenance(); Reject(maintenance.Require);
        }
        using var foreground = gate.AcquireMedia();
        return Task.CompletedTask;
    }

    internal static Task GateExternalContentionAsync()
    {
        var taken = false; var acquisitions = 0; var releases = 0;
        IDisposable? External()
        {
            if (taken) return null;
            taken = true; acquisitions++;
            return new Release(() => { taken = false; releases++; });
        }
        var owner = new NativeMediaWorkGate(External); var contender = new NativeMediaWorkGate(External);
        using (var maintenance = owner.TryMaintenance() ?? throw new InvalidOperationException("External fixture admission missing."))
        {
            for (var index = 0; index < 8; index++)
            {
                TestAssert.That(contender.TryMaintenance() is null, "External maintenance holder was ignored.");
                TestAssert.Throws<InvalidDataException>(() => contender.AcquireMedia().Dispose(), "External media admission failure was ignored.");
            }
            TestAssert.That(acquisitions == 1 && releases == 0, "Failed native admission manufactured/released an ownership lease.");
        }
        using (contender.AcquireMedia()) TestAssert.That(acquisitions == 2 && releases == 1, "External owner release did not allow retry.");
        var failOnce = true;
        var throwing = new NativeMediaWorkGate(() => { if (failOnce) { failOnce = false; throw new IOException("native acquisition failed"); } return External(); });
        TestAssert.Throws<IOException>(() => throwing.AcquireMedia().Dispose(), "Native acquisition exception was hidden.");
        using var recovered = throwing.TryMaintenance() ?? throw new InvalidOperationException("Failed native acquisition poisoned future admission.");
        recovered.Require(); return Task.CompletedTask;
    }

    internal static int WindowsGateProbe(string mode)
    {
        if (!OperatingSystem.IsWindows()) return 77;
        try
        {
            if (mode == "hold")
            {
                using var media = NativeMediaWorkGate.EnterMedia();
                Console.WriteLine("held"); Console.Out.Flush();
                return Console.ReadLine() == "release" ? 0 : 1;
            }
            using var maintenance = NativeMediaWorkGate.Shared.TryMaintenance();
            if (mode == "available") { maintenance?.Require(); return maintenance is null ? 2 : 0; }
            if (mode != "blocked" || maintenance is not null) return 3;
            try { using var media = NativeMediaWorkGate.EnterMedia(); return 4; }
            catch (InvalidDataException) { return 0; }
        }
        catch (Exception error) { Console.Error.WriteLine(error.GetType().Name + ": " + error.Message); return 5; }
    }

    private static Process StartGateProbe(string mode)
    {
        var executable = Environment.ProcessPath ?? throw new InvalidOperationException("Test process path unavailable.");
        var start = new ProcessStartInfo(executable) { UseShellExecute = false, CreateNoWindow = true,
            RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true };
        if (Path.GetFileNameWithoutExtension(executable).Equals("dotnet", StringComparison.OrdinalIgnoreCase))
            start.ArgumentList.Add(typeof(DeviceFileBackupWorkerTests).Assembly.Location);
        start.ArgumentList.Add("--backup-maintenance-gate-probe"); start.ArgumentList.Add(mode);
        return Process.Start(start) ?? throw new InvalidOperationException("Native gate test child did not start.");
    }

    private static void ProbeGateExit(string mode)
    {
        using var child = StartGateProbe(mode);
        try
        {
            TestAssert.That(child.WaitForExit(15000), "Native gate child exceeded its bounded lifetime.");
            TestAssert.That(child.ExitCode == 0, "Native cross-process admission result: " + child.StandardError.ReadToEnd());
        }
        finally { if (!child.HasExited) { child.Kill(entireProcessTree: true); child.WaitForExit(5000); } }
    }

    internal static Task WindowsCrossProcessGateAsync()
    {
        using (var held = NativeMediaWorkGate.Shared.TryMaintenance() ?? throw new InvalidOperationException("Native fixture gate already busy."))
        {
            ProbeGateExit("blocked"); held.Require();
        }
        ProbeGateExit("available");
        using var crashed = StartGateProbe("hold");
        try
        {
            var line = crashed.StandardOutput.ReadLineAsync().WaitAsync(TimeSpan.FromSeconds(15)).GetAwaiter().GetResult();
            TestAssert.That(line == "held", "Native child did not acquire its media admission.");
            for (var index = 0; index < 8; index++)
            {
                TestAssert.That(NativeMediaWorkGate.Shared.TryMaintenance() is null, "Maintenance ran beside another process's media work.");
                TestAssert.Throws<InvalidDataException>(() => NativeMediaWorkGate.EnterMedia().Dispose(), "Foreign process admission was bypassed.");
            }
            crashed.Kill(entireProcessTree: true);
            TestAssert.That(crashed.WaitForExit(15000), "Killed gate owner did not exit.");
            using var recovered = NativeMediaWorkGate.Shared.TryMaintenance()
                ?? throw new InvalidOperationException("Crashed owner or failed acquisition attempts left native admission stuck.");
            recovered.Require();
        }
        finally { if (!crashed.HasExited) { crashed.Kill(entireProcessTree: true); crashed.WaitForExit(5000); } }
        ProbeGateExit("available");
        return Task.CompletedTask;
    }
}
