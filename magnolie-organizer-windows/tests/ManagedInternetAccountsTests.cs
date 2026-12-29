using System.Text.Json.Nodes;
using System.IO.Compression;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class ManagedInternetAccountsTests
{
    private static void ProfileScopeDoesNotAcquireSharedAccounts()
    {
        var installed = new WindowsPaths();
        TestAssert.That(installed.IsDefaultUserProfile, "The installed user profile lost its account scope.");
        TestAssert.That(new WindowsPaths(Path.Combine(installed.Root, ".")).IsDefaultUserProfile &&
            new WindowsPaths(installed.Root + Path.DirectorySeparatorChar).IsDefaultUserProfile,
            "Equivalent installed profile paths lost their normal account scope.");
        var isolated = Path.Combine(Path.GetTempPath(), "magnolie-isolated-scope-" + Guid.NewGuid().ToString("N"));
        TestAssert.That(!Directory.Exists(isolated) && !new WindowsPaths(isolated).IsDefaultUserProfile &&
            !Directory.Exists(isolated), "Scope inspection created a profile or admitted an isolated book to shared accounts.");
        TestAssert.That(!new WindowsPaths(Path.Combine(installed.Root, "separate-book")).IsDefaultUserProfile,
            "A child profile was mistaken for the installed user's global account scope.");
    }

    private static async Task OwnerRegressionAsync()
    {
        var profile = Path.GetFullPath("synthetic-owner");
        var owner = new ManagedInternetAccounts.HelperOwner();
        // Only a local handle. Never send IPC or wait on the test process.
        using var launcher = System.Diagnostics.Process.GetCurrentProcess();
        owner.Started(launcher, profile, "new");
        var reply = new JsonObject
        {
            ["managed"] = true, ["profile"] = profile, ["pid"] = launcher.Id,
            ["ready"] = true, ["launch"] = "old"
        };
        bool Refused()
        {
            try { owner.Bind(reply, profile, shutdown: false); return false; }
            catch (InvalidDataException) { return true; }
        }
        TestAssert.That(Refused() && owner.Pending && !owner.ReleaseExited(),
            "A stale ready ping consumed a pending launch.");
        reply.Remove("launch");
        TestAssert.That(Refused() && owner.Pending, "The launcher PID alone proved handoff.");
        reply["launch"] = "new";
        reply["ready"] = false;
        TestAssert.That(owner.Bind(reply, profile, shutdown: false) == launcher && !owner.Pending &&
            !ManagedInternetAccounts.HelperReady(reply), "Process identity implied readiness.");
        reply["ready"] = true;
        reply["launch"] = "old";
        TestAssert.That(Refused(), "A stale ready reply replaced an identified child.");
        reply["launch"] = "new";
        reply["pid"] = launcher.Id + 1;
        TestAssert.That(Refused(), "The same launch changed its confirmed PID.");
        reply["pid"] = launcher.Id;
        TestAssert.That(owner.Bind(reply, profile, shutdown: false) == launcher &&
            ManagedInternetAccounts.HelperReady(reply), "A late matching ready reply was lost.");

        var sends = 0;
        Task Reject(JsonObject request, CancellationToken token)
        {
            TestAssert.That(request["op"]?.GetValue<string>() == "shutdown-owned" &&
                request["expectedPid"]?.GetValue<int>() == launcher.Id &&
                request["ticket"]?.GetValue<string>() == reply["shutdownTicket"]?.GetValue<string>(),
                "Shutdown was not bound to the latest ticket.");
            sends++;
            throw new IOException("Synthetic lost response.");
        }
        TestAssert.That(!await owner.SendStopAsync(reply, profile, default, Reject) &&
            sends == 0 && owner.Target == launcher, "Legacy helper silently stopped or lost.");
        using var expired = new CancellationTokenSource();
        reply["shutdownTicket"] = new string('c', 32);
        try
        {
            await owner.SendStopAsync(reply, profile, expired.Token, (_, active) =>
            {
                expired.Cancel();
                return Task.FromCanceled(active);
            });
        }
        catch (OperationCanceledException) { }
        TestAssert.That(owner.Stopping && Refused() && owner.Target == launcher &&
            owner.Launch == "new", "An expired dispatch allowed reuse of a possibly closing process.");
        foreach (var digit in "ab")
        {
            reply["shutdownTicket"] = new string(digit, 32);
            try { await owner.SendStopAsync(reply, profile, default, Reject); }
            catch (IOException) { }
            TestAssert.That(owner.Stopping && Refused() && owner.Target == launcher &&
                owner.ProfileName == profile && !owner.ReleaseExited(), "An uncertain stop lost its target.");
        }
        TestAssert.That(sends == 2, "An explicit stop was lost or automatically repeated.");

        var untouched = Path.Combine(Path.GetTempPath(), Guid.NewGuid().ToString("N"), "profile");
        using (var reserved = ManagedInternetAccounts.ReserveForStop(untouched, false))
            TestAssert.That(reserved is null && !Directory.Exists(Path.GetDirectoryName(untouched)),
                "Stopping unused accounts created a directory or reservation.");
        static bool Current() => true;
        try
        {
            owner.ReadRequest(profile, null);
            throw new InvalidOperationException("Background read resumed a shutdown.");
        }
        catch (InvalidDataException) { }
        var query = owner.ReadRequest(profile, Current);
        var previous = new string('b', 32);
        TestAssert.That(query["previousTicket"]?.GetValue<string>() == previous &&
            query["expectedPid"]?.GetValue<int>() == launcher.Id && query["profile"]?.GetValue<string>() == profile,
            "The manual read lost its owner binding.");
        reply.Remove("shutdownTicket");
        bool Denied(Func<bool> current)
        {
            try { owner.AcceptRead(reply, profile, current); return false; }
            catch (InvalidDataException) { return owner.Stopping && owner.Target == launcher; }
        }
        TestAssert.That(Denied(Current), "Plain environment cleared an uncertain stop.");
        reply["refused"] = true;
        reply["refusedTicket"] = new string('a', 32);
        TestAssert.That(Denied(Current), "A stale ticket authorized a subsequent stop.");
        reply["refusedTicket"] = previous;
        reply["refused"] = false;
        TestAssert.That(Denied(Current), "Missing refusal evidence.");
        reply["refused"] = true;
        reply["ready"] = false;
        TestAssert.That(Denied(Current), "An unready helper consumed the receipt.");
        reply["ready"] = true;
        reply["pid"] = launcher.Id + 1;
        TestAssert.That(Denied(Current), "A different process resumed.");
        reply["pid"] = launcher.Id;
        reply["profile"] = profile + "-other";
        TestAssert.That(Denied(Current), "A different profile resumed.");
        reply["profile"] = profile;
        reply["launch"] = "other";
        TestAssert.That(Denied(Current), "A different launch resumed.");
        reply["launch"] = "new";
        TestAssert.That(Denied(() => false) &&
            owner.ReadRequest(profile, Current)["previousTicket"]?.GetValue<string>() == previous,
            "Superseded or lost reply consumed the refusal.");
        owner.AcceptRead(reply, profile, Current);
        TestAssert.That(!owner.Stopping && owner.Target == launcher && sends == 2 &&
            owner.ReadRequest(profile, null)["previousTicket"] is null, "Explicit read failed or repeated shutdown.");

        var late = new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
        Task? operation = null;
        var result = await ManagedInternetAccounts.ConfirmStopAsync(_ => late.Task, run =>
        {
            operation = run(default);
            return Task.CompletedTask;
        });
        late.SetResult(true);
        await operation!;
        TestAssert.That(!result && !await ManagedInternetAccounts.ConfirmStopAsync(
            _ => Task.FromResult(true), _ => Task.CompletedTask) &&
            await ManagedInternetAccounts.ConfirmStopAsync(_ => Task.FromResult(true), run => run(default)),
            "An expired or joined stop fabricated success, or a fresh receipt was ignored.");
    }

    private static async Task PendingPipeAsync()
    {
        var profile = Path.GetFullPath("pending-pipe-272");
        var owner = new ManagedInternetAccounts.HelperOwner();
        using var launcher = System.Diagnostics.Process.GetCurrentProcess();
        owner.Started(launcher, profile, Guid.NewGuid().ToString("N"));
        using var limit = new CancellationTokenSource(TimeSpan.FromSeconds(5));
        var name = "magnolie-pending-test-" + Guid.NewGuid().ToString("N");
        var attempts = 0;
        var frames = 0;
        async Task<JsonObject> Connect(JsonObject request, CancellationToken token)
        {
            TestAssert.That(token == limit.Token && ++attempts <= 2, "Repeated a submitted shutdown probe.");
            if (attempts == 1)
                return await ThunderbirdBridge.CallAsync(request, token, 50, managed: true, testPipeName: name);

            using var server = new System.IO.Pipes.NamedPipeServerStream(name, System.IO.Pipes.PipeDirection.InOut, 1,
                System.IO.Pipes.PipeTransmissionMode.Byte, System.IO.Pipes.PipeOptions.Asynchronous | System.IO.Pipes.PipeOptions.CurrentUserOnly);
            var connected = server.WaitForConnectionAsync(token);
            var answer = ThunderbirdBridge.CallAsync(request, token, 500, managed: true, testPipeName: name);
            await connected;
            var probe = JsonNode.Parse(await ThunderbirdBridge.ReadFrameAsync(server, 1024, token))!.AsObject();
            TestAssert.That(probe.Count == 4 && probe["version"]!.GetValue<int>() == 1 &&
                probe["op"]!.GetValue<string>() == "environment" && probe["purpose"]!.GetValue<string>() == "shutdown" &&
                Guid.TryParseExact(probe["id"]!.GetValue<string>(), "N", out _), "Invalid shutdown probe.");
            frames++;
            var no = new JsonObject { ["version"] = 1, ["id"] = probe["id"]!.GetValue<string>(), ["ok"] = false };
            await ThunderbirdBridge.WriteFrameAsync(server, System.Text.Encoding.UTF8.GetBytes(no.ToJsonString()), 1024, token);
            return await answer;
        }

        await TestAssert.ThrowsAsync<ThunderbirdBridgeException>(
            () => owner.ReadShutdownAsync(profile, limit.Token, Connect), "A denied shutdown probe did not fail.");
        TestAssert.That(attempts == 2 && frames == 1 && owner.Pending && !owner.Stopping,
            "The pending owner changed after a denied probe.");
        var ordinary = 0;
        foreach (var request in new[] {
            new JsonObject { ["op"] = "environment" }, new JsonObject { ["op"] = "shutdown-owned" },
            new JsonObject { ["op"] = "environment", ["purpose"] = "shutdown" } })
        {
            try
            {
                await ThunderbirdBridge.CallAsync(request, limit.Token, 50, managed: ordinary != 2, testPipeName: name);
                throw new InvalidOperationException("Synthetic missing pipe connected.");
            }
            catch (TimeoutException error) when (error is not ThunderbirdBridge.ShutdownConnectTimeout) { ordinary++; }
        }
        TestAssert.That(ordinary == 3, "Unrelated calls acquired the shutdown retry marker.");
        Console.WriteLine("272 PENDING connect=2 frames=1 rejected=1 ordinary=3");
    }

    private static async Task PendingShutdownAsync()
    {
        var profile = Path.GetFullPath("pending-shutdown-272");
        var launch = Guid.NewGuid().ToString("N");
        using var launcher = System.Diagnostics.Process.GetCurrentProcess();
        using var budget = new CancellationTokenSource();
        var owner = new ManagedInternetAccounts.HelperOwner();
        owner.Started(launcher, profile, launch);
        var ticket = new string('b', 32);
        var reply = new JsonObject
        {
            ["managed"] = true, ["profile"] = profile, ["pid"] = launcher.Id,
            ["launch"] = launch, ["shutdownTicket"] = ticket
        };
        var sends = 0;
        Task Dispatch(JsonObject request, CancellationToken token)
        {
            sends++;
            TestAssert.That(token == budget.Token && request["op"]?.GetValue<string>() == "shutdown-owned" &&
                request["ticket"]?.GetValue<string>() == ticket &&
                request["expectedPid"]?.GetValue<int>() == launcher.Id, "Unbound or re-budgeted shutdown.");
            // Never send IPC or wait on the test process.
            throw new TimeoutException("Lost dispatch response.");
        }
        async Task Stop(CancellationToken token, Func<JsonObject, CancellationToken, Task<JsonObject>> probe)
        {
            var answer = await owner.ReadShutdownAsync(profile, token, probe);
            await owner.SendStopAsync(answer, profile, token, Dispatch);
        }
        static ThunderbirdBridge.ShutdownConnectTimeout Miss() => new(new TimeoutException());

        var calls = 0;
        using (var expired = new CancellationTokenSource())
        {
            await TestAssert.ThrowsAsync<OperationCanceledException>(() => Stop(expired.Token, (_, active) =>
            {
                TestAssert.That(++calls == 1, "Expired probe was repeated.");
                TestAssert.That(active == expired.Token, "The original stop deadline was replaced.");
                expired.Cancel();
                throw Miss();
            }), "Connect timeout extended a cancelled stop.");
        }
        TestAssert.That(calls == 1 && sends == 0 && owner.Pending, "Expired probe changed ownership.");

        calls = 0;
        await TestAssert.ThrowsAsync<ThunderbirdBridgeException>(() => Stop(budget.Token, (_, _) =>
        {
            TestAssert.That(++calls == 1, "Repeated rejected environment request.");
            throw new ThunderbirdBridgeException();
        }), "Bridge rejection was retried.");
        await TestAssert.ThrowsAsync<TimeoutException>(() => Stop(budget.Token, (_, _) =>
        {
            TestAssert.That(++calls == 2, "Repeated an environment request after submission.");
            throw new TimeoutException("Timeout after submitting the environment frame.");
        }), "An ambiguous timeout was treated as a connect miss.");
        reply["launch"] = Guid.NewGuid().ToString("N");
        await TestAssert.ThrowsAsync<InvalidDataException>(() => Stop(budget.Token, (_, _) =>
        {
            TestAssert.That(++calls == 3, "Retried a foreign response.");
            return Task.FromResult(reply);
        }), "Foreign launch accepted.");
        TestAssert.That(calls == 3 && sends == 0 && owner.Pending && owner.Launch == launch,
            "An invalid response caused a retry, dispatch or handoff.");
        reply["launch"] = launch;
        using (var cancelled = new CancellationTokenSource())
        {
            await TestAssert.ThrowsAsync<OperationCanceledException>(() => Stop(cancelled.Token, (_, _) =>
            {
                cancelled.Cancel();
                return Task.FromResult(reply);
            }), "A reply arriving after cancellation triggered shutdown.");
        }

        calls = 0;
        JsonObject? previous = null;
        await TestAssert.ThrowsAsync<TimeoutException>(() => Stop(budget.Token, (request, active) =>
        {
            TestAssert.That(++calls <= 2 && !ReferenceEquals(previous, request) && active == budget.Token &&
                request["op"]?.GetValue<string>() == "environment" &&
                request["purpose"]?.GetValue<string>() == "shutdown", "Unexpected probe or deadline.");
            previous = request;
            if (calls == 1) throw Miss();
            return Task.FromResult(reply);
        }), "Lost shutdown reply was treated as success.");
        TestAssert.That(calls == 2 && sends == 1 && owner.Stopping && !owner.Pending && owner.Target == launcher,
            "The delayed connection lost its target or repeated a shutdown.");

        calls = 0;
        await TestAssert.ThrowsAsync<ThunderbirdBridge.ShutdownConnectTimeout>(() =>
            Stop(budget.Token, (_, _) =>
            {
                TestAssert.That(++calls == 1, "A confirmed handoff regained pending connect waits.");
                throw Miss();
            }), "Connect timeout after handoff was hidden.");
        TestAssert.That(calls == 1 && sends == 1 && owner.Stopping, "An uncertain stop was repeated.");
    }

    internal static async Task StopRaceAsync()
    {
        await OwnerRegressionAsync();
        await PendingShutdownAsync();
        await PendingPipeAsync();
        const string profile = "synthetic-owned";
        var reply = new JsonObject
        {
            ["managed"] = true, ["profile"] = profile, ["pid"] = 42,
            ["shutdownTicket"] = new string('a', 32), ["launch"] = "child"
        };
        JsonObject? Request(int pid, string? pending = null) =>
            ManagedInternetAccounts.ShutdownRequest(reply, profile, pid, pending);
        TestAssert.That(Request(42)?["op"]?.GetValue<string>() == "shutdown-owned" &&
            Request(44) is null && Request(44, "other") is null &&
            Request(44, "child")?["expectedPid"]?.GetValue<int>() == 42,
            "A different process was adopted without the launch identity, or a confirmed handoff was lost.");
        reply["profile"] = "synthetic-other";
        TestAssert.That(Request(42) is null, "Another profile was eligible for shutdown.");
        reply["profile"] = profile;
        reply["managed"] = false;
        TestAssert.That(Request(42) is null, "An unmanaged process was eligible for shutdown.");
        reply["managed"] = true;
        reply.Remove("shutdownTicket");
        TestAssert.That(Request(42) is null, "An unbound shutdown was allowed.");

        static TaskCompletionSource Signal() => new(TaskCreationOptions.RunContinuationsAsynchronously);
        static async Task<bool> Cancelled(Task task)
        {
            try { await task; return false; }
            catch (OperationCanceledException) { return true; }
        }

        using var limit = new CancellationTokenSource(TimeSpan.FromSeconds(15));
        var entered = Signal();
        var release = Signal();
        var shutdown = Signal();
        var finish = Signal();
        var calls = 0;
        var running = 0;
        var overlap = false;
        var starts = 0;
        Task Start(CancellationToken token, CancellationToken epoch)
        {
            Interlocked.Increment(ref starts);
            return Task.CompletedTask;
        }
        async Task Shutdown(CancellationToken token)
        {
            Interlocked.Increment(ref calls);
            if (Volatile.Read(ref running) != 0) overlap = true;
            shutdown.TrySetResult();
            await finish.Task.WaitAsync(token);
        }
        CancellationToken previous = default;
        TestAssert.That(await Cancelled(ManagedInternetAccounts.RunStartAsync(new CancellationToken(true), Start))
            && starts == 0, "A signalled caller entered startup.");
        var active = ManagedInternetAccounts.RunStartAsync(limit.Token, async (token, epoch) =>
        {
            previous = epoch;
            Interlocked.Increment(ref running);
            entered.SetResult();
            try { await release.Task.WaitAsync(limit.Token); }
            finally { Interlocked.Decrement(ref running); }
            epoch.ThrowIfCancellationRequested();
            token.ThrowIfCancellationRequested();
            await Start(token, epoch);
        });
        await entered.Task.WaitAsync(limit.Token);
        var queued = ManagedInternetAccounts.RunStartAsync(limit.Token, Start);
        var stop = ManagedInternetAccounts.StopAsync(Shutdown);
        var duplicate = ManagedInternetAccounts.StopAsync(Shutdown);
        var during = ManagedInternetAccounts.RunStartAsync(limit.Token, Start);
        release.SetResult();
        await shutdown.Task.WaitAsync(limit.Token);
        var inside = ManagedInternetAccounts.RunStartAsync(limit.Token, Start);
        finish.SetResult();
        await Task.WhenAll(stop, duplicate).WaitAsync(limit.Token);
        var results = await Task.WhenAll(Cancelled(active), Cancelled(queued), Cancelled(during), Cancelled(inside))
            .WaitAsync(limit.Token);
        TestAssert.That(ReferenceEquals(stop, duplicate) && !overlap && calls == 1 && results.All(x => x) && starts == 0,
            "Stop overlapped start, ran twice, or admitted a previous waiter.");

        var stale = false;
        try { await ManagedAccountRuntimeUpdater.Schedule("late", previous, limit.Token, _ => Task.CompletedTask); }
        catch (OperationCanceledException) { stale = true; }
        TestAssert.That(stale, "A delayed availability check scheduled staging after stop.");

        await ManagedAccountRuntimeUpdater.Retirement.WaitAsync(limit.Token);
        var launched = Signal();
        var reading = Signal();
        var disposed = false;
        var waiting = ManagedInternetAccounts.RunStartAsync(limit.Token, async (token, epoch) =>
        {
            launched.SetResult();
            try { await Task.Delay(Timeout.Infinite, token); }
            finally { reading.SetResult(); }
        });
        await launched.Task.WaitAsync(limit.Token);
        await ManagedInternetAccounts.StopAsync(_ =>
        {
            disposed = reading.Task.IsCompleted;
            return Task.CompletedTask;
        }).WaitAsync(limit.Token);
        TestAssert.That(disposed && await Cancelled(waiting).WaitAsync(limit.Token),
            "A launch was disposed before its readiness reader left the gate.");

        await ManagedAccountRuntimeUpdater.Retirement.WaitAsync(limit.Token);
        var staged = Signal();
        var cancelling = Signal();
        var cleanup = Signal();
        var stopped = Signal();
        var epochNow = ManagedAccountRuntimeUpdater.Capture();
        async Task Stage(CancellationToken token)
        {
            using var registration = token.Register(() => cancelling.TrySetResult());
            staged.SetResult();
            await cleanup.Task.WaitAsync(limit.Token);
            token.ThrowIfCancellationRequested();
        }
        var worker = ManagedAccountRuntimeUpdater.Schedule("synthetic", epochNow, limit.Token, Stage);
        await staged.Task.WaitAsync(limit.Token);
        TestAssert.That(ReferenceEquals(worker, ManagedAccountRuntimeUpdater.Schedule("synthetic", epochNow, limit.Token, Stage)),
            "Concurrent stages were admitted.");
        var draining = ManagedInternetAccounts.StopAsync(_ => { stopped.SetResult(); return Task.CompletedTask; });
        await cancelling.Task.WaitAsync(limit.Token);
        var early = stopped.Task.IsCompleted || draining.IsCompleted;
        cleanup.SetResult();
        await draining.WaitAsync(limit.Token);
        TestAssert.That(!early && stopped.Task.IsCompleted && await Cancelled(worker), "Stage cleanup escaped stop.");
        await ManagedInternetAccounts.RunStartAsync(limit.Token, Start);
        TestAssert.That(starts == 1, "An explicit restart was blocked or duplicated.");

        var failures = new List<string>();
        foreach (var held in new[] { "start", "shutdown", "stage" })
        {
            var old = ManagedAccountRuntimeUpdater.Capture();
            var blocked = Signal();
            var unblock = Signal();
            var callsBefore = starts;
            var shutdownCalls = 0;
            var shortLimit = TimeSpan.FromMilliseconds(40);
            async Task Hold()
            {
                blocked.SetResult();
                // Deliberately ignore lifecycle cancellation until released.
                await unblock.Task.WaitAsync(limit.Token);
            }
            async Task Close(CancellationToken token)
            {
                Interlocked.Increment(ref shutdownCalls);
                if (held == "shutdown") await Hold();
            }
            async Task Expire()
            {
                // Arm only once the shutdown delegate really owns StartGate.
                if (held == "shutdown") await blocked.Task.WaitAsync(limit.Token);
                await Task.Delay(shortLimit, limit.Token);
            }
            Task? holder = null;
            Task? waiter = null;
            if (held == "start")
            {
                holder = ManagedInternetAccounts.RunStartAsync(limit.Token, (_, _) => Hold());
                await blocked.Task.WaitAsync(limit.Token);
                waiter = ManagedInternetAccounts.RunStartAsync(limit.Token, Start);
            }
            if (held == "stage")
            {
                holder = ManagedAccountRuntimeUpdater.Schedule(held, old, limit.Token, _ => Hold());
                await blocked.Task.WaitAsync(limit.Token);
            }

            var bounded = ManagedInternetAccounts.StopAsync(Close, shortLimit, held == "stage" ? null : Expire);
            await blocked.Task.WaitAsync(limit.Token);
            await bounded.WaitAsync(TimeSpan.FromSeconds(2), limit.Token);
            var retirement = ManagedAccountRuntimeUpdater.Retirement;
            var captured = ManagedAccountRuntimeUpdater.Capture();
            var rejected = ManagedInternetAccounts.RunStartAsync(limit.Token, Start);
            var closed = !retirement.IsCompleted && captured == old && captured.IsCancellationRequested &&
                rejected.IsCanceled && ReferenceEquals(bounded, ManagedInternetAccounts.StopAsync(Close));
            unblock.SetResult();
            await retirement.WaitAsync(limit.Token);
            if (holder is not null)
            {
                if (held == "stage") await holder.WaitAsync(limit.Token);
                else TestAssert.That(await Cancelled(holder).WaitAsync(limit.Token), "Old start survived stop.");
            }
            if (waiter is not null)
                TestAssert.That(await Cancelled(waiter).WaitAsync(limit.Token), "Queued start crossed generations.");
            var refused = await Cancelled(rejected).WaitAsync(limit.Token);
            if (!closed || !refused || starts != callsBefore || shutdownCalls != (held == "start" ? 0 : 1))
                failures.Add(held);

            var beforeRestart = starts;
            await ManagedInternetAccounts.RunStartAsync(limit.Token, Start).WaitAsync(limit.Token);
            var current = ManagedAccountRuntimeUpdater.Capture();
            TestAssert.That(starts == beforeRestart + 1 && old.IsCancellationRequested &&
                current != old && !current.IsCancellationRequested, "Restart did not open a fresh epoch: " + held);
            var late = false;
            try { await ManagedAccountRuntimeUpdater.Schedule(held, old, limit.Token, _ => Task.CompletedTask); }
            catch (OperationCanceledException) { late = true; }
            var replacements = 0;
            await ManagedAccountRuntimeUpdater.Schedule(held, current, limit.Token, _ =>
            {
                Interlocked.Increment(ref replacements);
                return Task.CompletedTask;
            }).WaitAsync(limit.Token);
            TestAssert.That(late && replacements == 1, "Stale capture or missing replacement stage: " + held);
        }
        TestAssert.That(failures.Count == 0, "Generation reopened before cleanup: " + string.Join(", ", failures));

        var helperCalls = 0;
        Task<bool> AcceptStop(CancellationToken _)
        {
            Interlocked.Increment(ref helperCalls);
            return Task.FromResult(true);
        }
        var bound = TimeSpan.FromSeconds(2);
        var stageToken = new TaskCompletionSource<CancellationToken>(TaskCreationOptions.RunContinuationsAsynchronously);
        var releaseStage = Signal();
        var heldWorker = ManagedAccountRuntimeUpdater.Schedule("stop-confirm", ManagedAccountRuntimeUpdater.Capture(),
            limit.Token, async token =>
            {
                stageToken.SetResult(token);
                await releaseStage.Task; // Cleanup deliberately outlives cancellation.
            });
        try
        {
            var token = await stageToken.Task.WaitAsync(bound, limit.Token);
            var confirmed = await ManagedInternetAccounts.StopAndConfirmAsync(AcceptStop, TimeSpan.FromMilliseconds(40))
                .WaitAsync(bound, limit.Token);
            TestAssert.That(Volatile.Read(ref helperCalls) == 1 && token.IsCancellationRequested &&
                !heldWorker.IsCompleted && !ManagedAccountRuntimeUpdater.Retirement.IsCompleted,
                "Expected one positive helper reply while cancelled work was still retiring.");
            TestAssert.That(!confirmed, "Helper success confirmed stop before worker cleanup finished.");
        }
        finally
        {
            var pendingRetirement = ManagedAccountRuntimeUpdater.Retirement;
            releaseStage.TrySetResult();
            await Task.WhenAll(heldWorker, pendingRetirement).WaitAsync(bound);
        }
        TestAssert.That(Volatile.Read(ref helperCalls) == 1, "Retirement repeated the shutdown helper.");

        await ManagedInternetAccounts.RunStartAsync(limit.Token, Start).WaitAsync(bound, limit.Token);
        var cleanStop = await ManagedInternetAccounts.StopAndConfirmAsync(AcceptStop).WaitAsync(bound, limit.Token);
        await ManagedAccountRuntimeUpdater.Retirement.WaitAsync(bound, limit.Token);
        TestAssert.That(cleanStop && Volatile.Read(ref helperCalls) == 2,
            "A clean stop with one positive helper reply was not confirmed.");
        Console.WriteLine("272 STOP held=false clean=true");
    }

    internal static async Task RunAsync()
    {
        await StopRaceAsync();
        ProfileScopeDoesNotAcquireSharedAccounts();
        ManagedAccountComponentSetTests.Run();
        ManagedAccountRuntimePolicyTests.Run();
        var root = Path.Combine(Path.GetTempPath(), "magnolie-account-profile-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try
        {
            CheckLoadedEvidence(root);
            var runtime = Path.Combine(root, "runtime");
            Directory.CreateDirectory(Path.Combine(runtime, "magnolie-extensions"));
            foreach (var file in new[] { "thunderbird.exe", "runtime.json" })
                File.WriteAllText(Path.Combine(runtime, file), "fixture");
            foreach (var id in new[] { "tbsync@jobisoft.de", "eas4tbsync@jobisoft.de" })
                WriteAddon(Path.Combine(runtime, "magnolie-extensions", id + ".xpi"), id, "1.0");
            var xpi = Path.Combine(root, "bridge.xpi"); WriteAddon(xpi, ThunderbirdBridge.ExtensionId, "1.0");
            var personal = Path.Combine(root, "personal"); Directory.CreateDirectory(personal);
            File.WriteAllText(Path.Combine(personal, "prefs.js"), "PERSONAL PROFILE");
            TestAssert.Throws<InvalidDataException>(() => ManagedInternetAccounts.PrepareProfile(personal, runtime, xpi, "de"),
                "An existing personal Thunderbird profile was reconfigured.");
            TestAssert.That(File.ReadAllText(Path.Combine(personal, "prefs.js")) == "PERSONAL PROFILE", "Personal settings changed.");
            var profile = Path.Combine(root, "managed");
            ManagedInternetAccounts.PrepareProfile(profile, runtime, xpi, "de");
            File.WriteAllText(Path.Combine(profile, "keep-account-data"), "PRESERVE");
            ManagedInternetAccounts.PrepareProfile(profile, runtime, xpi, "fr");
            TestAssert.That(File.ReadAllText(Path.Combine(profile, "keep-account-data")) == "PRESERVE" &&
                File.ReadAllText(Path.Combine(profile, "user.js")).Contains("extensions.magnolie.managed") &&
                File.Exists(Path.Combine(profile, "extensions", ThunderbirdBridge.ExtensionId + ".xpi")),
                "Managed setup lost account data or required manual add-on installation.");
            var addon = "tbsync@jobisoft.de";
            var bundled = Path.Combine(runtime, "magnolie-extensions", addon + ".xpi");
            var destination = Path.Combine(profile, "extensions", addon + ".xpi");
            var cachedStamp = DateTime.UtcNow.AddHours(-2);
            File.SetLastWriteTimeUtc(destination, cachedStamp);
            File.WriteAllText(Path.Combine(profile, "extensions.json"), new JsonObject { ["addons"] = new JsonArray(
                new JsonObject { ["id"] = addon, ["version"] = "1.0", ["lastModifiedTime"] = new DateTimeOffset(cachedStamp).ToUnixTimeMilliseconds() }) }.ToJsonString());
            WriteAddon(bundled, addon, "1.1"); File.SetLastWriteTimeUtc(bundled, cachedStamp);
            ManagedInternetAccounts.PrepareProfile(profile, runtime, xpi, "de");
            TestAssert.That(File.ReadAllBytes(bundled).SequenceEqual(File.ReadAllBytes(destination)) &&
                File.GetLastWriteTimeUtc(destination) > cachedStamp,
                "Updated addon bytes retained the stale startup-cache stamp, leaving its old incompatible manifest active.");
            // A previous attempt may already have copied the new XPI while
            // Thunderbird still reports the old cached manifest version.
            File.SetLastWriteTimeUtc(destination, cachedStamp);
            ManagedInternetAccounts.PrepareProfile(profile, runtime, xpi, "de");
            TestAssert.That(File.GetLastWriteTimeUtc(destination) > cachedStamp,
                "An already copied addon with stale manifest metadata did not request a rescan.");
            static long Millis(DateTime utc) => new DateTimeOffset(utc).ToUnixTimeMilliseconds();
            var future = DateTime.UnixEpoch.AddYears(120);
            var collision = Millis(future.AddSeconds(2));
            TestAssert.That(ManagedInternetAccounts.NextExtensionStamp(future.AddTicks(1), future,
                new HashSet<long> { Millis(future) - 1, Millis(future) - 2 }) == future.AddMilliseconds(-3),
                "Sub-millisecond changes or consecutive cached dates did not invalidate Gecko's timestamp.");
            var cachePath = Path.Combine(profile, "extensions.json");
            // Inspect the collected dates directly; a wall-clock collision is not deterministic.
            File.WriteAllText(cachePath, $$"""
                {"addons":[
                  {"id":"\uD800","version":"0.9","updateDate":11},
                  {"id":"{{addon}}","version":"\uDC00","updateDate":12},
                  {"id":"{{addon}}","version":"1.0","updateDate":13},
                  {"id":"{{addon}}","version":"\uD800","updateDate":14},
                  {"id":"{{addon}}","version":"0.8","location":"\uDC00","updateDate":15},
                  {"id":"{{addon}}","version":"1.1","location":"app-profile","updateDate":16}
                ]}
                """);
            {
                const System.Reflection.BindingFlags hidden = System.Reflection.BindingFlags.NonPublic;
                var owner = typeof(ManagedInternetAccounts);
                var type = owner.GetNestedType("ExtensionTarget", hidden)!;
                using var target = (IDisposable)Activator.CreateInstance(type, profile, addon, Stream.Null, "1.1")!;
                var targets = Array.CreateInstance(type, 1);
                targets.SetValue(target, 0);
                var read = owner.GetMethod("CachedAddonVersions", hidden | System.Reflection.BindingFlags.Static)!;
                var versions = (Dictionary<string, string>)read.Invoke(null, new object[] { profile, targets })!;
                var dates = (HashSet<long>)type.GetProperty("UpdateDates", hidden | System.Reflection.BindingFlags.Instance)!.GetValue(target)!;
                TestAssert.That(versions[addon] == "1.0" && dates.SetEquals(new long[] { 12, 13, 14, 16 }),
                    "Invalid cache strings hid a valid date or a later stale version.");
            }
            var staleRows = new JsonObject { ["addons"] = new JsonArray(
                new JsonObject { ["id"] = addon, ["version"] = "1.0", ["updateDate"] = collision },
                new JsonObject { ["id"] = addon, ["version"] = "1.1", ["updateDate"] = long.MaxValue }) }.ToJsonString();
            File.WriteAllText(cachePath, staleRows);
            foreach (var mode in new[] { "replace", "stale", "create" })
            {
                if (mode == "replace") WriteAddon(destination, addon, "1.0");
                if (mode == "create") File.Delete(destination);
                else File.SetLastWriteTimeUtc(destination, future);
                ManagedInternetAccounts.PrepareProfile(profile, runtime, xpi, "de");
                var actual = Millis(File.GetLastWriteTimeUtc(destination));
                TestAssert.That(actual != Millis(future) && actual != collision && actual <= Millis(DateTime.UtcNow) &&
                    File.ReadAllBytes(destination).SequenceEqual(File.ReadAllBytes(bundled)) &&
                    File.ReadAllText(cachePath) == staleRows,
                    $"Gecko timestamp collision or cache mutation during {mode}.");
            }
            File.WriteAllText(Path.Combine(profile, "extensions.json"), new JsonObject { ["addons"] = new JsonArray(
                new JsonObject { ["id"] = addon, ["version"] = "1.1",
                    ["updateDate"] = Millis(File.GetLastWriteTimeUtc(destination)) },
                new JsonObject { ["id"] = addon, ["location"] = "app-system-defaults", ["version"] = "0.9" }) }.ToJsonString());
            var readyStamp = File.GetLastWriteTimeUtc(destination);
            ManagedInternetAccounts.PrepareProfile(profile, runtime, xpi, "de");
            TestAssert.That(File.GetLastWriteTimeUtc(destination) == readyStamp && File.ReadAllText(Path.Combine(profile, "keep-account-data")) == "PRESERVE",
                "An unchanged current addon was reinstalled or account data changed during a status restart.");
            Console.WriteLine("272 STAMP replace=1 stale=1 create=1 unchanged=1 consecutive=3");
            var start = ManagedInternetAccounts.CreateStartInfo(Path.Combine(runtime, "thunderbird.exe"), profile);
            TestAssert.That(start.ArgumentList.Contains("-silent") && start.Environment["MOZ_APP_SILENT_START"] == "1" && !start.UseShellExecute && start.CreateNoWindow,
                "Opening account settings may open Thunderbird's normal mail/privacy/start windows.");
            var lockPath = Path.Combine(profile, "parent.lock");
            File.WriteAllText(lockPath, "existing lock metadata");
            TestAssert.That(!ManagedInternetAccounts.ProfileIsLocked(profile), "A stale lock file was treated as a running helper.");
            using (var held = new FileStream(lockPath, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
                TestAssert.That(ManagedInternetAccounts.ProfileIsLocked(profile), "A locked profile could launch another helper and its native profile-lock dialog.");
            TestAssert.That(File.ReadAllText(lockPath) == "existing lock metadata", "Inspecting the lock changed profile metadata.");
            TestAssert.That(ThunderbirdBridge.IsManagedSource("thunderbird-calendar:managed:profile:calendar") &&
                !ThunderbirdBridge.IsManagedSource("thunderbird-calendar:personal:calendar"), "Managed and personal sources share a transport.");
            await TestOperationsAsync();
            var providerCalls = 0;
            var preparing = new ManagedAccountOperations(() => true, _ => throw new AccountRuntimeUpdatingException(),
                (_, _) => { providerCalls++; return Task.FromResult(new JsonObject()); }, (_, _, _) => { providerCalls++; return Task.FromResult(new JsonObject()); });
            foreach (var action in new[] { "read", "sign_in", "rename", "remove", "edit" })
                await TestAssert.ThrowsAsync<AccountRuntimeUpdatingException>(() => preparing.ExecuteAsync(action, "google", "owned@example.test",
                    "owned@example.test", "Owned", null, default), "Component preparation reached an account action or claimed a ready inventory.");
            TestAssert.That(providerCalls == 0, "An account provider was called before its component became available.");
        }
        finally { Directory.Delete(root, true); }
    }

    private static void WriteAddon(string path, string id, string version)
    {
        using var file = new FileStream(path, FileMode.Create, FileAccess.Write, FileShare.None);
        using var archive = new ZipArchive(file, ZipArchiveMode.Create);
        using var writer = new StreamWriter(archive.CreateEntry("manifest.json").Open());
        writer.Write(new JsonObject { ["version"] = version,
            ["browser_specific_settings"] = new JsonObject { ["gecko"] = new JsonObject { ["id"] = id } } }.ToJsonString());
    }

    private static async Task TestAccountReadbackAsync()
    {
        var passed = 0;
        var total = 0;
        static JsonObject Status() => JsonNode.Parse("""
            {"google":{"accounts":["a","b"],"details":[{"id":"a","name":"First","enabled":false},{"id":"b","name":"Second","enabled":true}]},
             "microsoft":{"protocol":1,"ready":true,"accounts":[{"id":"a","name":"Work","enabled":false,"error":true},{"id":"b","name":"Other","enabled":true}]}}
            """)!.AsObject();
        static JsonArray Rows(JsonObject state, string provider) =>
            state[provider]![provider == "google" ? "details" : "accounts"]!.AsArray();

        async Task Check(string provider, string action, Action<JsonObject>? before = null,
            Action<JsonObject>? after = null, bool success = false, string name = "New")
        {
            total++;
            var first = Status();
            var last = Status();
            var rows = Rows(last, provider);
            if (action == "rename") rows[0]!["name"] = name;
            else
            {
                rows.RemoveAt(0);
                if (provider == "google") last["google"]!["accounts"]!.AsArray().RemoveAt(0);
            }
            before?.Invoke(first);
            after?.Invoke(last);
            var reads = 0;
            var writes = 0;
            var unexpected = false;
            var operations = new ManagedAccountOperations(() => true, _ => Task.CompletedTask, (request, _) =>
            {
                if (request["op"]!.GetValue<string>() == "status")
                    return Task.FromResult(++reads == 1 ? first : last);
                writes++;
                unexpected |= reads != 1 || request["op"]!.GetValue<string>() != "manage-account" ||
                    request["provider"]?.GetValue<string>() != provider || request["action"]?.GetValue<string>() != action ||
                    request["accountId"]?.GetValue<string>() != "a";
                return Task.FromResult(new JsonObject { ["ok"] = true });
            }, (_, _, _) => throw new InvalidOperationException());
            var matched = false;
            try
            {
                var result = await operations.ExecuteAsync(action, provider, "a", "", name, null, default);
                matched = success && result.Accepted && result.Verified;
            }
            catch (InvalidDataException) { matched = !success; }
            var blocked = before is not null && !success;
            if (matched && !unexpected && writes == (blocked ? 0 : 1) && reads == (blocked ? 1 : 2)) passed++;
        }

        const string google = "google", microsoft = "microsoft";
        foreach (var provider in new[] { google, microsoft })
        {
            var other = provider == google ? microsoft : google;
            await Check(provider, "rename", after: state =>
            {
                var rows = Rows(state, provider);
                rows[0]!["error"] = provider == google;
                rows[0]!["lastSync"] = 42;
                var first = rows[0];
                rows.RemoveAt(0);
                rows.Add(first);
            }, success: true);
            await Check(provider, "remove", success: true);
            await Check(provider, "rename", after: s => Rows(s, provider)[0]!["enabled"] = true);
            await Check(provider, "rename", after: s => Rows(s, provider)[1]!["name"] = "Changed");
            await Check(provider, "remove", after: s => Rows(s, provider)[0]!["enabled"] = false);
            await Check(provider, "remove", after: s =>
            {
                Rows(s, provider).Clear();
                if (provider == google) s[google]!["accounts"]!.AsArray().Clear();
            });
            await Check(provider, "rename", after: s => Rows(s, other)[0]!["name"] = "Changed");
            await Check(provider, "remove", after: s =>
            {
                Rows(s, other).RemoveAt(0);
                if (other == google) s[google]!["accounts"]!.AsArray().RemoveAt(0);
            });
            await Check(provider, "remove", before: s => Rows(s, provider)[1]!["name"] = " ");
            await Check(provider, "rename", before: s => Rows(s, provider)[0]!.AsObject().Remove("enabled"));
        }

        await Check(google, "rename", name: "a", success: true);
        await Check(google, "rename", name: "a", after: s => Rows(s, google)[0]!.AsObject().Remove("name"));
        await Check(google, "remove", before: s => s[google]!.AsObject().Remove("details"));
        await Check(google, "rename", before: s => Rows(s, google).RemoveAt(1));
        await Check(google, "rename", after: s => Rows(s, google).RemoveAt(1));
        await Check(google, "rename", after: s => Rows(s, google)[1] = "invalid");
        await Check(google, "rename", after: s => Rows(s, google)[1]!["id"] = "a");
        await Check(google, "rename", after: s => Rows(s, google)[1]!["id"] = "foreign");
        await Check(google, "remove", after: s => Rows(s, google).Add(Rows(s, google)[0]!.DeepClone()));
        await Check(google, "remove", after: s => Rows(s, google).Add(Status()[google]!["details"]![0]!.DeepClone()));
        await Check(google, "remove", after: s => Rows(s, google)[0]!.AsObject().Remove("enabled"));
        await Check(google, "remove", after: s => s[google]!.AsObject().Remove("details"));
        await Check(microsoft, "remove", before: s => s[microsoft]!["ready"] = false);
        await Check(microsoft, "rename", before: s => s[microsoft]!.AsObject().Remove("protocol"));
        await Check(microsoft, "remove", after: s => s[microsoft]!["ready"] = false);
        await Check(microsoft, "rename", after: s => s[microsoft]!.AsObject().Remove("ready"));
        await Check(microsoft, "rename", after: s => s[microsoft]!["protocol"] = 2);
        await Check(microsoft, "rename", after: s => Rows(s, microsoft)[0]!.AsObject().Remove("enabled"));
        await Check(microsoft, "remove", after: s => Rows(s, microsoft)[0]!["id"] = "replacement");
        await Check(google, "remove", before: s => s[microsoft]!["ready"] = false,
            after: s => s[microsoft]!["ready"] = false, success: true);
        Console.WriteLine($"Managed account readback: {passed}/{total}");
        TestAssert.That(passed == total, "Managed account readback checks failed.");
    }

    private static async Task TestLoginCancellationAsync()
    {
        var raw = JsonNode.Parse("""
            {"google":{"accounts":[],"pending":false},
             "microsoft":{"protocol":1,"ready":true,"accounts":[{"id":"a","name":"A","enabled":true}],
             "login":{"pending":false,"error":false,"cancelled":true}}}
            """)!.AsObject();
        var login = raw["microsoft"]!["login"]!.AsObject();
        login["attempt"] = Guid.NewGuid().ToString();
        var immediate = false;
        JsonObject Start()
        {
            var id = Guid.NewGuid().ToString();
            login["attempt"] = id;
            login["pending"] = !immediate;
            login["cancelled"] = immediate;
            return new JsonObject { ["ok"] = true, ["opened"] = true, ["attempt"] = id };
        }
        var operations = new ManagedAccountOperations(() => true, _ => Task.CompletedTask,
            (request, _) => Task.FromResult(request["op"]!.GetValue<string>() == "status" ? raw.DeepClone().AsObject() : Start()),
            (provider, _, _) => Task.FromResult(provider == "google" ? new JsonObject() : Start()));
        Task<ManagedAccountReceipt> Run(string action = "read", string provider = "personal-ms", bool gui = true) =>
            operations.ExecuteAsync(action, provider, "a", "a@example.test", "", null, default, forDisplay: gui);
        static bool Cancelled(ManagedAccountReceipt receipt) =>
            receipt.State.Display["microsoft"]!["login"]!["cancelled"]?.GetValue<bool>() == true;
        void Finish()
        {
            login["pending"] = false;
            login["cancelled"] = true;
        }
        var initial = await Run();
        TestAssert.That(!Cancelled(initial), "Unowned cancellation.");
        raw["google"]!["error"] = true;
        await Run("sign_in");
        Finish();
        var snapshot = await Run(gui: false);
        var poll = await Run();
        TestAssert.That(!Cancelled(snapshot) && Cancelled(poll) && !Cancelled(await Run()) &&
            poll.State.Display["google"]!["error"]!.GetValue<bool>() &&
            JsonNode.DeepEquals(snapshot.State.Public, poll.State.Public),
            "Settings snapshot consumed cancellation or a previous Google failure masked it.");
        raw["google"]!.AsObject().Remove("error");
        foreach (var action in new[] { "sign_in", "edit" })
        {
            var started = await Run(action, action == "edit" ? "microsoft" : "office365");
            TestAssert.That(!Cancelled(started) && !Cancelled(await Run()), "Pending cancellation.");
            Finish();
            TestAssert.That(!Cancelled(await Run(gui: false)), "MCP consumed a GUI event.");
            var checks = 0;
            Task<ManagedAccountReceipt> DisplayRead(bool current) =>
                operations.ExecuteAsync("read", "", "", "", "", null, default, forDisplay: true,
                    displayCurrent: () => { checks++; return current; });
            var stale = await DisplayRead(false);
            var done = await DisplayRead(true);
            TestAssert.That(checks == 2 && !Cancelled(stale) && JsonNode.DeepEquals(stale.State.Public, done.State.Public),
                "A superseded read consumed an event or changed the public account state.");
            TestAssert.That(Cancelled(done) && !Cancelled(await Run()) &&
                done.State.Revision == initial.State.Revision && JsonNode.DeepEquals(done.State.Public, initial.State.Public) &&
                done.State.Display["microsoft"]!["accounts"]![0]!["enabled"]!.GetValue<bool>() &&
                !done.State.Display.ToJsonString().Contains("attempt", StringComparison.Ordinal), "Incorrect cancellation projection.");
        }
        await Run("sign_in");
        Finish();
        login["cancelled"] = "true";
        TestAssert.That(!Cancelled(await Run()), "String accepted.");
        Finish();
        TestAssert.That(!Cancelled(await Run()), "Stale event after malformed status.");
        await Run("sign_in");
        Finish();
        login["attempt"] = Guid.NewGuid().ToString();
        TestAssert.That(!Cancelled(await Run()), "Foreign attempt.");
        await Run("sign_in");
        Finish();
        await Run("sign_in", "google");
        TestAssert.That(!Cancelled(await Run()), "Cancellation carried to Google.");
        await Run("sign_in", gui: false);
        Finish();
        TestAssert.That(!Cancelled(await Run()), "Non-GUI start.");
        await Run("sign_in");
        Finish();
        await Run("sign_in");
        login["pending"] = false;
        TestAssert.That(!Cancelled(await Run()), "New sign-in inherited cancellation.");
        await Run("sign_in");
        login["cancelled"] = true;
        TestAssert.That(!Cancelled(await Run()), "Contradictory pending status.");
        Finish();
        TestAssert.That(!Cancelled(await Run()), "Malformed event replayed.");
        immediate = true;
        TestAssert.That(Cancelled(await Run("sign_in")) && !Cancelled(await Run()), "Immediate cancellation lost or repeated.");
    }

    private static async Task TestAccountDisplayAsync()
    {
        var passed = 0; var total = 0;
        void Check(bool ok) { total++; if (ok) passed++; }
        static JsonObject Display(ManagedAccountReceipt receipt) => receipt.State.Display;
        var raw = JsonNode.Parse("""
            {"extra":"private","fehler":"private","runtime_updating":true,
             "google":{"accounts":["z@example.test","a@example.test"],"pending":true,"error":"private",
              "tasks":{"available":false,"extra":"private"},"details":[
               {"id":"a@example.test","name":"A","enabled":false},
               {"id":"z@example.test","name":"Z","enabled":true,"error":"private","extra":"private"}]},
             "microsoft":{"protocol":1,"ready":true,"login":{"pending":false,"extra":"private"},
              "tasks":{"available":true},"accounts":[
               {"id":"2","name":"Two","enabled":true,"folders":[{"name":"private"}]},
               {"id":"1","name":"One","enabled":true,"error":{"detail":"private"}}]}}
            """)!.AsObject();
        var operations = new ManagedAccountOperations(() => true, _ => Task.CompletedTask, (request, _) =>
        {
            if (request["op"]!.GetValue<string>() == "manage-account")
                raw["microsoft"]!["accounts"]![0]!["name"] = request["name"]!.GetValue<string>();
            return Task.FromResult(raw.DeepClone().AsObject());
        }, (_, _, _) => Task.FromResult(new JsonObject()));
        Task<ManagedAccountReceipt> Read() => operations.ExecuteAsync("read", "", "", "", "", null, CancellationToken.None);
        var first = await Read();
        var expected = JsonNode.Parse("""
            {"bereit":true,"google":{"accounts":["z@example.test","a@example.test"],"pending":true,"error":true,
             "tasks":{"available":false},"details":[
              {"id":"z@example.test","name":"Z","enabled":true,"error":true},
              {"id":"a@example.test","name":"A","enabled":false,"error":false}]},
             "microsoft":{"ready":true,"login":{"pending":false,"error":false},"tasks":{"available":true},
              "accounts":[{"id":"2","name":"Two","enabled":true,"error":false},
                          {"id":"1","name":"One","enabled":true,"error":true}]}}
            """)!.AsObject();
        Check(JsonNode.DeepEquals(Display(first), expected));
        var offlineExpected = expected.DeepClone().AsObject();
        offlineExpected["thunderbirdOffline"] = true;
        foreach (var signal in new JsonNode?[] { JsonValue.Create(true), JsonValue.Create(false),
            JsonValue.Create("true"), JsonValue.Create(1), new JsonObject(), null })
        {
            raw["thunderbirdOffline"] = signal;
            var snapshot = await Read();
            Check(snapshot.State.Revision == first.State.Revision &&
                JsonNode.DeepEquals(snapshot.State.Public, first.State.Public));
            Check(JsonNode.DeepEquals(Display(snapshot), signal?.ToJsonString() == "true" ? offlineExpected : expected));
        }
        raw.Remove("thunderbirdOffline");
        Check(JsonNode.DeepEquals(Display(await Read()), expected));
        Check(JsonNode.DeepEquals(ManagedAccountOperations.Project(new JsonObject
            { ["bereit"] = false, ["thunderbirdOffline"] = true }).Display, new JsonObject { ["bereit"] = false }));
        Check(first.State.Public["accounts"]![0]!["id"]!.GetValue<string>() == "a@example.test");
        foreach (var readiness in new JsonNode?[] { JsonValue.Create(false), JsonValue.Create("true"), null })
        {
            if (readiness is null) raw["microsoft"]!.AsObject().Remove("ready");
            else raw["microsoft"]!["ready"] = readiness;
            var read = await Read();
            Check(read.State.Revision == first.State.Revision && JsonNode.DeepEquals(read.State.Public, first.State.Public));
            Check(Display(read)["microsoft"]!["accounts"]![0]!["enabled"]!.GetValue<bool>() == false);
        }
        raw["microsoft"]!["ready"] = true;
        foreach (var protocol in new JsonNode?[] { JsonValue.Create(2), JsonValue.Create("1"), null })
        {
            raw["microsoft"]!["protocol"] = protocol;
            var read = await Read();
            Check(read.State.Revision == first.State.Revision && !Display(read)["microsoft"]!["accounts"]![0]!["enabled"]!.GetValue<bool>());
        }
        raw["microsoft"]!["protocol"] = 1;
        raw["google"]!["pending"] = false;
        expected["google"]!["pending"] = false;
        raw["google"]!["error"] = false;
        expected["google"]!["error"] = false;
        raw["microsoft"]!["login"]!["pending"] = true;
        raw["microsoft"]!["login"]!["error"] = "private";
        expected["microsoft"]!["login"]!["pending"] = true;
        expected["microsoft"]!["login"]!["error"] = true;
        Check(JsonNode.DeepEquals(Display(await Read()), expected));
        raw["microsoft"]!["login"]!["pending"] = false;
        expected["microsoft"]!["login"]!["pending"] = false;
        var renamed = await operations.ExecuteAsync("rename", "microsoft", "2", "", "New", null, CancellationToken.None);
        expected["microsoft"]!["accounts"]![0]!["name"] = "New";
        Check(renamed.Verified && JsonNode.DeepEquals(Display(renamed), expected));
        Console.WriteLine($"Managed account display: {passed}/{total}");
        TestAssert.That(passed == total, "Managed account display checks failed.");
    }

    private static async Task TestOperationsAsync()
    {
        await TestAccountDisplayAsync();
        await TestLoginCancellationAsync();
        await TestAccountReadbackAsync();
        var raw = JsonNode.Parse("""
            {"google":{"accounts":["alice@example.test","bob@example.test"],"details":[{"id":"alice@example.test","name":"Alice","enabled":true},{"id":"bob@example.test","name":"Bob","enabled":true}],"pending":false,"tasks":{"available":false},"token":"owned-private-google-token"},
             "microsoft":{"accounts":[{"id":"owned-ms","name":"Work","enabled":true,"error":"owned-private-provider-error"}],"login":{"pending":false},"tasks":{"available":true},"secret":"owned-private-ms-token"}}
            """)!.AsObject();
        var configured = true; var permitted = true; var ignoreWrite = false; var writes = 0; var starts = 0; var ensures = 0;
        var operations = new ManagedAccountOperations(() => configured, _ => { ensures++; return Task.CompletedTask; }, (request, _) =>
        {
            if (request["op"]!.GetValue<string>() == "status") return Task.FromResult(raw.DeepClone().AsObject());
            writes++;
            if (!ignoreWrite)
            {
                var id = request["accountId"]!.GetValue<string>(); var action = request["action"]!.GetValue<string>();
                var details = raw["google"]!["details"]!.AsArray();
                if (request["provider"]!.GetValue<string>() == "google")
                {
                    var detail = details.OfType<JsonObject>().Single(item => item["id"]!.GetValue<string>() == id);
                    if (action == "rename") detail["name"] = request["name"]!.GetValue<string>();
                    if (action == "remove") { details.Remove(detail); var ids = raw["google"]!["accounts"]!.AsArray(); ids.Remove(ids.Single(item => item!.GetValue<string>() == id)); }
                }
            }
            return Task.FromResult(new JsonObject { ["ok"] = true });
        }, (provider, email, _) =>
        {
            TestAssert.That(provider == "google" && email == "new@example.test", "Managed sign-in lost its actual provider/email input.");
            configured = true; starts++; raw["google"]!["pending"] = true; return Task.FromResult(new JsonObject());
        }, () => permitted);
        Task<ManagedAccountReceipt> Execute(string action = "read", string? revision = null, string account = "alice@example.test", string name = "Renamed") =>
            operations.ExecuteAsync(action, "google", account, "new@example.test", name, revision, default);
        var first = await Execute();
        TestAssert.That(first.State.Public["accounts"]!.AsArray().Count == 3 && !first.Accepted && !first.Verified &&
            !first.State.Public.ToJsonString().Contains("owned-private", StringComparison.Ordinal), "Managed account inventory exposed raw provider fields.");
        var renamed = await Execute("rename", first.State.Revision);
        TestAssert.That(renamed.Accepted && renamed.Verified && renamed.State.Revision != first.State.Revision &&
            renamed.State.Public["accounts"]![0]!["name"]!.GetValue<string>() == "Renamed", "Rename did not verify actual provider status.");
        var before = writes;
        await TestAssert.ThrowsAsync<InvalidOperationException>(() => Execute("remove", first.State.Revision), "Stale account revision was accepted.");
        TestAssert.That(writes == before, "Stale account revision still mutated the provider.");
        ignoreWrite = true;
        await TestAssert.ThrowsAsync<InvalidDataException>(() => Execute("rename", renamed.State.Revision, name: "Ignored"), "A false backend ACK was reported as verified rename.");
        ignoreWrite = false;
        var current = await Execute();
        var removed = await Execute("remove", current.State.Revision);
        TestAssert.That(removed.Verified && removed.State.Public["accounts"]!.AsArray().Count == 2 &&
            removed.State.Public["accounts"]!.AsArray().All(item => item!["id"]!.GetValue<string>() != "alice@example.test"), "Selective removal affected another account or was not read back.");
        permitted = false; before = writes;
        await TestAssert.ThrowsAsync<OperationCanceledException>(() => Execute("remove", removed.State.Revision, "bob@example.test"), "Profile/sync mutation gate was ignored.");
        TestAssert.That(writes == before, "A disallowed account operation reached the provider."); permitted = true;
        configured = false; var previousEnsures = ensures;
        var empty = await Execute();
        TestAssert.That(!empty.State.Public["ready"]!.GetValue<bool>() && ensures == previousEnsures, "Reading an unconfigured account helper started it.");
        var opening = await Execute("sign_in", empty.State.Revision);
        TestAssert.That(opening.Accepted && !opening.Verified && starts == 1 && opening.State.Public["google_pending"]!.GetValue<bool>(), "Opening a provider sign-in window claimed completed authentication.");
        await TestAssert.ThrowsAsync<InvalidOperationException>(() => Execute("remove", opening.State.Revision, "bob@example.test"), "Pending sign-in did not block account mutation.");
        var malformed = raw.DeepClone().AsObject(); malformed["bereit"] = true; malformed["microsoft"]!["accounts"]!.AsArray().Add("owned-bad-row");
        TestAssert.Throws<InvalidDataException>(() => ManagedAccountOperations.Project(malformed), "Malformed account rows were silently omitted from revision/readback.");
    }

    private const string SyncId = "tbsync@jobisoft.de", EasId = "eas4tbsync@jobisoft.de";

    private static FileStream OpenProbeFile(string path)
    {
        foreach (var item in new[] { Path.GetDirectoryName(path)!, path })
            if ((File.GetAttributes(item) & FileAttributes.ReparsePoint) != 0) throw new InvalidDataException();
        return File.OpenRead(path);
    }

    private static string VerifiedVersion(Stream package, Stream staged, string id, List<string> hashes)
    {
        var version = ManagedInternetAccounts.ExtensionVersion(package, id);
        if (ManagedInternetAccounts.ExtensionVersion(staged, id) != version) throw new InvalidDataException();
        package.Position = staged.Position = 0;
        var hash = System.Security.Cryptography.SHA256.HashData(package);
        if (!hash.SequenceEqual(System.Security.Cryptography.SHA256.HashData(staged))) throw new InvalidDataException();
        hashes.Add(Convert.ToHexString(hash));
        return version;
    }

    private static JsonObject ExpectedLoaded(string app, string build, string bridge, string sync, string eas)
    {
        static JsonObject Addon(string id, string version)
        {
            var value = new JsonObject { ["id"] = id, ["version"] = version, ["hasShutdown"] = false };
            if (id != ThunderbirdBridge.ExtensionId) value["backgroundState"] = "running";
            return value;
        }
        return new JsonObject { ["appVersion"] = app, ["appBuildID"] = build,
            ["bridge"] = Addon(ThunderbirdBridge.ExtensionId, bridge),
            ["sync"] = Addon(SyncId, sync), ["eas"] = Addon(EasId, eas) };
    }

    private static void RequireLoaded(JsonObject expected, JsonObject reply)
    {
        if (!JsonNode.DeepEquals(expected, reply["loaded"])) throw new InvalidDataException();
    }

    private static async Task<string> CheckLoadedAsync(string runtime, string profile, JsonObject environment,
        System.Diagnostics.Process process, CancellationToken token)
    {
        try
        {
            if (environment["managed"]?.GetValue<bool>() != true || environment["probe"]?.GetValue<bool>() != true ||
                !string.Equals(Path.TrimEndingDirectorySeparator(Path.GetFullPath(environment["profile"]!.GetValue<string>())),
                    profile, StringComparison.OrdinalIgnoreCase) ||
                !string.Equals(process.MainModule!.FileName, Path.GetFullPath(Path.Combine(runtime, "thunderbird.exe")),
                    StringComparison.OrdinalIgnoreCase)) throw new InvalidDataException();
            var app = ManagedAccountRuntimeResolver.ReadIni(Path.Combine(runtime, "application.ini"), "App");
            var hashes = new List<string>();
            FileStream Provider(string id) => OpenProbeFile(Path.Combine(runtime, "magnolie-extensions", id + ".xpi"));
            FileStream Staged(string id) => OpenProbeFile(Path.Combine(profile, "extensions", id + ".xpi"));
            // Public InstallHost writes this shared XPI. Also bind its contents
            // to the four shipped files, independently of the shared location.
            using var bridge = OpenProbeFile(Path.Combine(Path.GetDirectoryName(ThunderbirdBridge.ManagedManifestPath)!,
                "Magnolie-Thunderbird.xpi"));
            using (var zip = new ZipArchive(bridge, ZipArchiveMode.Read, leaveOpen: true))
            {
                string[] parts = ["manifest.json", "background.js", "api.js", "schema.json"];
                if (zip.Entries.Count != parts.Length) throw new InvalidDataException();
                foreach (var name in parts)
                {
                    using var input = OpenProbeFile(Path.Combine(AppContext.BaseDirectory, "thunderbird", name));
                    var entry = zip.GetEntry(name) ?? throw new InvalidDataException();
                    if (entry.Length != input.Length || input.Length > 1024 * 1024) throw new InvalidDataException();
                    using var body = entry.Open();
                    var bytes = new byte[(int)input.Length];
                    body.ReadExactly(bytes);
                    if (body.ReadByte() != -1 || !System.Security.Cryptography.SHA256.HashData(bytes)
                        .SequenceEqual(System.Security.Cryptography.SHA256.HashData(input))) throw new InvalidDataException();
                }
            }
            bridge.Position = 0;
            using var sync = Provider(SyncId);
            using var eas = Provider(EasId);
            using var stagedBridge = Staged(ThunderbirdBridge.ExtensionId);
            using var stagedSync = Staged(SyncId);
            using var stagedEas = Staged(EasId);
            var expected = ExpectedLoaded(app["Version"], app["BuildID"],
                VerifiedVersion(bridge, stagedBridge, ThunderbirdBridge.ExtensionId, hashes),
                VerifiedVersion(sync, stagedSync, SyncId, hashes), VerifiedVersion(eas, stagedEas, EasId, hashes));
            var reply = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "probe-loaded",
                ["purpose"] = "isolated-probe", ["expectedPid"] = process.Id }, token, managed: true);
            RequireLoaded(expected, reply);
            if (process.HasExited) throw new InvalidDataException();
            return expected.ToJsonString() + string.Concat(hashes);
        }
        catch (Exception error) when (error is not OperationCanceledException)
        {
            throw new InvalidDataException("Could not verify the loaded account components.");
        }
    }

    private static void CheckLoadedEvidence(string root)
    {
        var expected = ExpectedLoaded("140.0", "20260101010101", "1.0", "2.0", "3.0");
        var reply = new JsonObject { ["ready"] = true, ["providerReady"] = true };
        void Reject() => TestAssert.Throws<InvalidDataException>(() => RequireLoaded(expected, reply),
            "Inconsistent loaded account components were accepted.");
        Reject();
        reply["loaded"] = expected.DeepClone();
        RequireLoaded(expected, reply);
        foreach (var name in new[] { "bridge", "sync", "eas" })
        {
            foreach (var field in new[] { "version", "id", "hasShutdown", "backgroundState" })
            {
                var entry = reply["loaded"]![name]!;
                if (field == "hasShutdown") entry[field] = true;
                else entry[field] = field == "backgroundState" ? "starting" : "0";
                Reject();
                reply["loaded"] = expected.DeepClone();
            }
        }
        foreach (var field in new[] { "appVersion", "appBuildID", "sync", "eas", "bridge" })
        {
            reply["loaded"]![field] = "0";
            Reject();
            reply["loaded"] = expected.DeepClone();
        }
        var path = Path.Combine(root, "probe-addon.xpi");
        WriteAddon(path, SyncId, "2.0");
        var bytes = File.ReadAllBytes(path);
        using var package = new MemoryStream(bytes, writable: false);
        using var staged = new MemoryStream((byte[])bytes.Clone());
        VerifiedVersion(package, staged, SyncId, new());
        staged.Position = 10; // Different ZIP timestamp, identical manifest.
        staged.WriteByte((byte)(bytes[10] ^ 1));
        package.Position = staged.Position = 0;
        TestAssert.Throws<InvalidDataException>(() => VerifiedVersion(package, staged, SyncId, new()),
            "A different profile package with the same version was accepted.");
        Console.WriteLine("Managed loaded evidence: 18 inconsistent reports and one different profile XPI rejected.");
    }

    internal static async Task<int> ProbeAsync(string runtime, string profile, string nativeExecutable, bool lifecycle = false, bool restart = false)
    {
        profile = Path.TrimEndingDirectorySeparator(Path.GetFullPath(profile));
        if (string.Equals(profile, Path.GetFullPath(ManagedInternetAccounts.Profile), StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("Isolated profile required.");
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(lifecycle ? 180 : 60));
        System.Diagnostics.Process? process = null;
        const string helperReady = "Managed account helper: bundled runtime, automatic isolated profile and add-on setup, dedicated native channel, Microsoft adapter ready.";
        var probeCompleted = false;
        try
        {
            await ManagedInternetAccounts.EnsureStartedAsync(timeout.Token, profile, runtime, nativeExecutable, _ => { });
            var environment = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "environment" }, timeout.Token, managed: true);
            var status = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "status" }, timeout.Token, managed: true);
            TestAssert.That(environment["managed"]?.GetValue<bool>() == true && environment["ready"]?.GetValue<bool>() == true,
                "The managed helper did not finish automatic setup.");
            TestAssert.That(ManagedInternetAccounts.MailWindows(environment, hide: false) == 0, "The background helper exposed a mail window.");
            TestAssert.That(status["microsoft"]?["protocol"]?.GetValue<int>() == 1, "The bundled Microsoft account adapter is unavailable.");
            process = System.Diagnostics.Process.GetProcessById(environment["pid"]!.GetValue<int>());
            var loaded = await CheckLoadedAsync(runtime, profile, environment, process, timeout.Token);
            if (restart)
            {
                TestAssert.That(Path.GetFileName(profile).StartsWith("fresh-", StringComparison.Ordinal), "Owned fresh fixture profile required.");
                status["bereit"] = true;
                var before = ManagedAccountOperations.Project(status).Revision;
                Console.WriteLine("CHECK272 resumed-loaded");
                var firstStopped = await ManagedInternetAccounts.StopAsync();
                TestAssert.That(process.WaitForExit(5000), "The fresh helper did not exit.");
                process.Dispose(); process = null;
                TestAssert.That(firstStopped, "StopAsync did not confirm shutdown of the fresh helper.");
                Console.WriteLine("CHECK272 resumed-stopped");
                await ManagedInternetAccounts.EnsureStartedAsync(timeout.Token, profile, runtime, nativeExecutable, _ => { });
                var warm = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "environment" }, timeout.Token, managed: true);
                process = System.Diagnostics.Process.GetProcessById(warm["pid"]!.GetValue<int>());
                TestAssert.That(warm["ready"]?.GetValue<bool>() == true && ManagedInternetAccounts.MailWindows(warm, hide: false) == 0,
                    "Warm profile startup failed or exposed a mail window.");
                var reloaded = await CheckLoadedAsync(runtime, profile, warm, process, timeout.Token);
                TestAssert.That(loaded == reloaded, "Loaded account components changed on restart.");
                var after = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "status" }, timeout.Token, managed: true);
                after["bereit"] = true;
                TestAssert.That(ManagedAccountOperations.Project(after).Revision == before, "Warm startup changed account state.");
                Console.WriteLine("CHECK272 warm-loaded-state-preserved");
            }
            if (!restart) Console.WriteLine(helperReady);
            if (lifecycle)
            {
                TestAssert.That(Path.GetFileName(profile).StartsWith("accounts38-lifecycle-", StringComparison.Ordinal), "Fixture profile required.");
                var google = status["google"]!["accounts"]!.AsArray();
                var microsoft = status["microsoft"]!["accounts"]!.AsArray();
                TestAssert.That(google.Count == 2 && google.All(x => x!.GetValue<string>().EndsWith("@example.invalid", StringComparison.Ordinal)) &&
                    microsoft.Count == 2 && microsoft.All(x => x!["name"]!.GetValue<string>().StartsWith("Fixture38-", StringComparison.Ordinal)), "Synthetic fixture required.");
                var googleId = google[0]!.GetValue<string>(); var microsoftId = microsoft[0]!["id"]!.GetValue<string>();
                async Task Change(string provider, string id, string action, string name = "") =>
                    _ = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "manage-account", ["provider"] = provider,
                        ["accountId"] = id, ["action"] = action, ["name"] = name }, timeout.Token, managed: true);
                await Change("google", googleId, "rename", "Fixture38-Google-renamed");
                await Change("microsoft", microsoftId, "rename", "Fixture38-Microsoft-renamed");
                await ManagedInternetAccounts.StopAsync();
                await ManagedInternetAccounts.EnsureStartedAsync(timeout.Token, profile, runtime, nativeExecutable);
                var restarted = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "status" }, timeout.Token, managed: true);
                TestAssert.That(restarted["google"]!["details"]!.AsArray().Any(x => x!["name"]!.GetValue<string>() == "Fixture38-Google-renamed") &&
                    restarted["microsoft"]!["accounts"]!.AsArray().Any(x => x!["name"]!.GetValue<string>() == "Fixture38-Microsoft-renamed"), "Renamed accounts did not survive restart.");
                await Change("google", googleId, "remove"); await Change("microsoft", microsoftId, "remove");
                await ManagedInternetAccounts.StopAsync();
                await ManagedInternetAccounts.EnsureStartedAsync(timeout.Token, profile, runtime, nativeExecutable);
                var final = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "status" }, timeout.Token, managed: true);
                TestAssert.That(final["google"]!["accounts"]!.AsArray().Count == 1 &&
                    final["google"]!["accounts"]![0]!.GetValue<string>() != googleId &&
                    final["microsoft"]!["accounts"]!.AsArray().Count == 1 &&
                    final["microsoft"]!["accounts"]![0]!["id"]!.GetValue<string>() != microsoftId, "Removal affected another account or did not persist.");
                Console.WriteLine("Account lifecycle: renamed, restarted, selectively removed, restarted; both other accounts retained.");
            }
            probeCompleted = true;
            return 0;
        }
        finally
        {
            var stopped = await ManagedInternetAccounts.StopAsync();
            if (process is not null)
            {
                var exited = process.WaitForExit(5000);
                process.Dispose();
                if (!restart || probeCompleted)
                {
                    TestAssert.That(exited, "The owned account helper remained running after shutdown.");
                    if (restart)
                    {
                        TestAssert.That(stopped, "StopAsync did not confirm shutdown of the warm helper.");
                        Console.WriteLine("Warm account profile restart confirmed; account state preserved.");
                        Console.WriteLine(helperReady);
                        Console.WriteLine("STOP272 first=true warm=true");
                    }
                    Console.WriteLine("Managed account helper shutdown confirmed.");
                }
            }
        }
    }
}
