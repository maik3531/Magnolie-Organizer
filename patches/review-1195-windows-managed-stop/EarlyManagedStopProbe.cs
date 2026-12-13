using System.Diagnostics;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class EarlyManagedStopProbe
{
    internal static async Task<int> RunAsync(string runtime, string profile, string host)
    {
        profile = Path.GetFullPath(profile);
        TestAssert.That(Path.GetFileName(profile).StartsWith("early-1195-", StringComparison.Ordinal) &&
            !Directory.Exists(profile), "A fresh owned early-stop profile is required.");
        Directory.CreateDirectory(profile);
        File.WriteAllText(Path.Combine(profile, "magnolie-managed.json"), "{\"schema\":1}");
        File.WriteAllText(Path.Combine(profile, "magnolie-1195-fixture.json"), "{}");
        var release = Path.Combine(profile, "magnolie-1195-release.json");
        var trace = Path.Combine(profile, "browser-lifecycle.log");
        using var deadline = new CancellationTokenSource(TimeSpan.FromSeconds(35));
        using var startup = CancellationTokenSource.CreateLinkedTokenSource(deadline.Token);
        var starting = ManagedInternetAccounts.EnsureStartedAsync(startup.Token, profile, runtime, host, _ => { });
        Process? process = null;
        try
        {
            while (process is null)
            {
                deadline.Token.ThrowIfCancellationRequested();
                if (starting.IsFaulted) await starting;
                if (File.Exists(trace))
                {
                    string transcript;
                    using (var stream = new FileStream(trace, FileMode.Open, FileAccess.Read, FileShare.ReadWrite))
                    using (var reader = new StreamReader(stream))
                        transcript = await reader.ReadToEndAsync(deadline.Token);
                    TestAssert.That(!transcript.Contains("magnolie-1195: provider continuing", StringComparison.Ordinal),
                        "The startup hold ended before the stop request could be observed.");
                    if (transcript.Contains("magnolie-1195: provider waiting", StringComparison.Ordinal))
                    {
                        var owner = await ThunderbirdBridge.CallAsync(
                            new JsonObject { ["op"] = "environment", ["purpose"] = "shutdown" },
                            deadline.Token, managed: true);
                        TestAssert.That(owner["managed"]?.GetValue<bool>() == true &&
                            string.Equals(owner["profile"]?.GetValue<string>(), profile, StringComparison.OrdinalIgnoreCase),
                            "The observed helper does not own the synthetic profile.");
                        process = Process.GetProcessById(owner["pid"]!.GetValue<int>());
                    }
                }
                if (process is null) await Task.Delay(50, deadline.Token);
            }

            var stopping = ManagedInternetAccounts.StopAsync();
            await Task.Delay(350, deadline.Token);
            File.WriteAllText(release, "{}");
            await stopping.WaitAsync(deadline.Token);
            await process.WaitForExitAsync(deadline.Token);
            TestAssert.That(process.ExitCode == 0, "The early-stop helper did not exit cleanly.");
            TestAssert.That(!ManagedInternetAccounts.ProfileIsLocked(profile), "The stopped helper left its profile locked.");
            Console.WriteLine("1195 EARLY STOP PASS: exact profile identified while startup was pending; helper exited cleanly.");
            return 0;
        }
        finally
        {
            File.WriteAllText(release, "{}");
            startup.Cancel();
            try { await starting.WaitAsync(TimeSpan.FromSeconds(6)); }
            catch (Exception error) when (error is IOException or OperationCanceledException or TimeoutException) { }
            await ManagedInternetAccounts.StopAsync();
            process?.Dispose();
        }
    }
}
