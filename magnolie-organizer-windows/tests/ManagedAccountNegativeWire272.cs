using System.Diagnostics;
using System.IO.Pipes;
using System.Text;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

// A separate synthetic Windows process owns a random test pipe.
// No Thunderbird executable, registry installation, user profile or provider.
internal static class ManagedAccountNegativeWire272
{
    private const string Marker = "ISOLATED NEGATIVE WIRE FIXTURE 272";
    private static readonly string[] Cases =
        ["unowned", "owned-unlocked", "owned-stale-lock", "owned-foreign-lock", "wrong-id", "wrong-version", "matching-image", "same-image-unowned", "same-image-self-lock"];

    private static bool IsWireControl(string kind) => kind is "wrong-id" or "wrong-version" or "matching-image";

    private static bool IsSameImageProbe(string kind) => kind is "same-image-unowned" or "same-image-self-lock";
    private static bool HasMarker(string kind) => kind is not ("unowned" or "same-image-unowned");
    private static bool HasHeldLock(string kind) => kind is "owned-foreign-lock" or "same-image-self-lock";

    internal static async Task<int> RunAsync(string kind, string expectedHost)
    {
        if (!OperatingSystem.IsWindows() || !Cases.Contains(kind, StringComparer.Ordinal)) return 77;
        var workerImage = Environment.ProcessPath ?? throw new InvalidOperationException();
        expectedHost = Path.GetFullPath(expectedHost);
        TestAssert.That(File.Exists(expectedHost) &&
            !string.Equals(expectedHost, Path.GetFullPath(workerImage), StringComparison.OrdinalIgnoreCase),
            "Fixture must use an independently different expected host executable.");
        var root = Path.Combine(Path.GetTempPath(), "magnolie-272-negative-" + Guid.NewGuid().ToString("N"));
        var profile = Path.Combine(root, "profile");
        Directory.CreateDirectory(profile);
        File.WriteAllText(Path.Combine(root, "fixture.txt"), Marker);
        var sentinel = Path.Combine(profile, "keep-data.txt");
        File.WriteAllText(sentinel, "SYNTHETIC ACCOUNT DATA");
        if (HasMarker(kind))
            File.WriteAllText(Path.Combine(profile, "magnolie-managed.json"), "{\"schema\":1}");
        var lockPath = Path.Combine(profile, "parent.lock");
        if (kind == "owned-stale-lock" || HasHeldLock(kind))
            File.WriteAllText(lockPath, "SYNTHETIC LOCK");
        var name = "magnolie-272-negative-" + Guid.NewGuid().ToString("N");
        var start = new ProcessStartInfo(Environment.ProcessPath ?? throw new InvalidOperationException())
            { UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true };
        if (string.Equals(Path.GetFileNameWithoutExtension(start.FileName), "dotnet", StringComparison.OrdinalIgnoreCase))
            start.ArgumentList.Add(typeof(ManagedAccountNegativeWire272).Assembly.Location);
        foreach (var arg in new[] { "--managed-account-negative-wire-worker-272", root, name, kind })
            start.ArgumentList.Add(arg);
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(15));
        Process? worker = null;
        try
        {
            worker = Process.Start(start) ?? throw new InvalidOperationException("Fixture worker did not start.");
            var output = worker.StandardOutput.ReadToEndAsync();
            var errors = worker.StandardError.ReadToEndAsync();
            while (!File.Exists(Path.Combine(root, "ready")))
            {
                if (worker.HasExited) throw new InvalidOperationException("Fixture worker exited: " + await errors);
                await Task.Delay(20, timeout.Token);
            }
            TestAssert.That(ManagedInternetAccounts.ProfileIsLocked(profile) == HasHeldLock(kind),
                "Independent fixture lock precondition failed.");
            bool accepted = false;
            if (IsSameImageProbe(kind))
            {
                // Product warm-attach, not the raw transport control. The worker
                // uses this same executable but is not a Thunderbird process.
                TestAssert.That(worker.Id != Environment.ProcessId &&
                    string.Equals(worker.MainModule?.FileName, workerImage, StringComparison.OrdinalIgnoreCase),
                    "Same-image fixture precondition failed.");
                await ManagedInternetAccounts.EnsureStartedAsync(timeout.Token, profile,
                    Path.Combine(root, "missing-runtime"), workerImage, testPipeName: name);
                accepted = true; // diagnostic expectation on unchanged product
                TestAssert.That(!worker.HasExited, "Fixture exited before warm-attach observation.");
            }
            else if (IsWireControl(kind))
            {
                try
                {
                    await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "environment" }, timeout.Token,
                        managed: true, testPipeName: name, expectedManagedHost: workerImage);
                    accepted = true;
                }
                catch (InvalidDataException) { }
                TestAssert.That(accepted == (kind == "matching-image"),
                    "Correct image must not weaken wire correlation.");
            }
            else
            {
                try
                {
                    await ManagedInternetAccounts.EnsureStartedAsync(timeout.Token, profile,
                        Path.Combine(root, "missing-runtime"), expectedHost, testPipeName: name);
                    accepted = true;
                }
                catch (ManagedPipePeerRejectedException) { }
                TestAssert.That(!accepted, "Unexpected native host image accepted.");
            }
            File.WriteAllText(Path.Combine(root, "done"), "DONE");
            await worker.WaitForExitAsync(timeout.Token);
            TestAssert.That(worker.ExitCode == 0, "Fixture worker failed: " + await errors);
            var observed = await output;
            TestAssert.That(observed.Contains(IsWireControl(kind) || IsSameImageProbe(kind) ? "WIRE REQUEST AND RESPONSE COMPLETE" :
                "REJECTED BEFORE FIRST REQUEST BYTE", StringComparison.Ordinal),
                "Independent peer did not observe the expected transport behavior.");
            if (!IsWireControl(kind) && !IsSameImageProbe(kind)) Console.WriteLine("REJECTED BEFORE FIRST REQUEST BYTE");
            if (IsSameImageProbe(kind))
                Console.WriteLine("DIAGNOSTIC: matching image accepted without a verified Thunderbird browser; not a fix.");
            TestAssert.That(File.ReadAllText(sentinel) == "SYNTHETIC ACCOUNT DATA" &&
                !Directory.Exists(Path.Combine(root, "missing-runtime")) &&
                !Directory.Exists(Path.Combine(root, "runtime-cache")) &&
                !Directory.Exists(Path.Combine(profile, "extensions")) &&
                !File.Exists(Path.Combine(profile, "magnolie-extension-transaction.json")),
                "Observation changed the isolated profile or attempted runtime staging.");
            TestAssert.That(File.Exists(Path.Combine(profile, "magnolie-managed.json")) == HasMarker(kind),
                "Ownership marker changed.");
            if (kind == "owned-stale-lock" || HasHeldLock(kind))
                TestAssert.That(File.ReadAllText(lockPath) == "SYNTHETIC LOCK", "Lock metadata changed.");
            Console.WriteLine($"272 NEGATIVE WIRE case={kind} accepted={accepted} workerPid={worker.Id}; no actual Thunderbird or account");
            return 0;
        }
        finally
        {
            if (worker is not null)
            {
                if (!worker.HasExited)
                {
                    worker.Kill(entireProcessTree: true);
                    await worker.WaitForExitAsync().WaitAsync(TimeSpan.FromSeconds(5));
                }
                worker.Dispose();
            }
            Directory.Delete(root, true);
        }
    }

    internal static async Task<int> WorkerAsync(string[] args)
    {
        if (args.Length != 4 || !Cases.Contains(args[3], StringComparer.Ordinal)) return 90;
        var root = Path.GetFullPath(args[1]);
        var name = args[2];
        var kind = args[3];
        if (!Path.GetFileName(root).StartsWith("magnolie-272-negative-", StringComparison.Ordinal) ||
            !name.StartsWith("magnolie-272-negative-", StringComparison.Ordinal) ||
            File.ReadAllText(Path.Combine(root, "fixture.txt")) != Marker) return 91;
        var profile = Path.Combine(root, "profile");
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(15));
        using var held = HasHeldLock(kind) ?
            new FileStream(Path.Combine(profile, "parent.lock"), FileMode.Open, FileAccess.ReadWrite, FileShare.None) : null;
        using var pipe = new NamedPipeServerStream(name, PipeDirection.InOut, 1, PipeTransmissionMode.Byte,
            PipeOptions.Asynchronous | PipeOptions.CurrentUserOnly);
        File.WriteAllText(Path.Combine(root, "ready"), "READY");
        await pipe.WaitForConnectionAsync(timeout.Token);
        if (!IsWireControl(kind) && !IsSameImageProbe(kind))
        {
            var firstByte = new byte[1];
            TestAssert.That(await pipe.ReadAsync(firstByte, timeout.Token) == 0,
                "Request bytes reached the wrong native executable.");
            Console.WriteLine("REJECTED BEFORE FIRST REQUEST BYTE");
            // Keep the worker alive until the client has observed the refusal.
            while (!File.Exists(Path.Combine(root, "done"))) await Task.Delay(20, timeout.Token);
            return 0;
        }
        var request = JsonNode.Parse(await ThunderbirdBridge.ReadFrameAsync(pipe,
            ThunderbirdBridge.MaximumRequestBytes, timeout.Token))!.AsObject();
        TestAssert.That(request["op"]?.GetValue<string>() == "environment" &&
            request["version"]?.GetValue<int>() == 1, "Unexpected request in readiness-only fixture.");
        var response = new JsonObject
        {
            ["id"] = kind == "wrong-id" ? "fixture-wrong-id" : request["id"]!.GetValue<string>(),
            ["version"] = kind == "wrong-version" ? 2 : 1,
            ["ok"] = true, ["managed"] = true, ["ready"] = true, ["profile"] = profile,
            ["pid"] = Environment.ProcessId, ["mailWindows"] = new JsonArray()
        };
        await ThunderbirdBridge.WriteFrameAsync(pipe, Encoding.UTF8.GetBytes(response.ToJsonString()),
            ThunderbirdBridge.MaximumResponseBytes, timeout.Token);
        Console.WriteLine("WIRE REQUEST AND RESPONSE COMPLETE");
        // Remain alive until the parent has observed the response and process.
        while (!File.Exists(Path.Combine(root, "done"))) await Task.Delay(20, timeout.Token);
        return 0;
    }
}
