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

    private static async Task LifecycleAdmissionAsync()
    {
        static TaskCompletionSource Signal() => new(TaskCreationOptions.RunContinuationsAsynchronously);
        static Task Cancelled(Task task) => TestAssert.ThrowsAsync<OperationCanceledException>(
            () => task, "A cancelled start was admitted.");
        static Task Unexpected(CancellationToken _, CancellationToken __) =>
            throw new InvalidOperationException("Stale start entered the helper.");
        static Task Idle() => Task.CompletedTask;
        static Task Empty(CancellationToken _) => Task.CompletedTask;
        var budget = TimeSpan.FromSeconds(5);
        var gate = new ManagedAccountLifecycle();
        var starting = Signal();
        var release = Signal();
        var cancelled = Signal();
        var updateStopped = Signal();
        var shuttingDown = Signal();
        var finish = Signal();
        CancellationToken old = default;
        var active = gate.StartAsync(default, async (token, epoch) =>
        {
            old = epoch;
            using var registration = token.Register(() => cancelled.TrySetResult());
            starting.SetResult();
            await release.Task;
            // Return normally, as a late successful readiness reply might.
        });
        await starting.Task;
        using (var caller = new CancellationTokenSource())
        {
            var withdrawn = gate.StartAsync(caller.Token, Unexpected);
            caller.Cancel();
            await Cancelled(withdrawn);
            TestAssert.That(!old.IsCancellationRequested, "One caller cancelled another start.");
        }
        var queued = gate.StartAsync(default, Unexpected);
        var stop = gate.StopAsync(() => { updateStopped.SetResult(); return Task.CompletedTask; }, async token =>
        {
            token.ThrowIfCancellationRequested();
            shuttingDown.SetResult();
            await finish.Task;
        }, budget);
        TestAssert.That(old.IsCancellationRequested, "Stop returned without closing admission.");
        await Task.WhenAll(cancelled.Task, updateStopped.Task, Cancelled(queued));
        TestAssert.That(!shuttingDown.Task.IsCompleted && !stop.IsCompleted, "Stop raced the active owner.");
        await Cancelled(gate.StartAsync(default, Unexpected));
        release.SetResult();
        await Cancelled(active);
        await shuttingDown.Task;
        await Cancelled(gate.StartAsync(default, Unexpected));
        var joined = gate.StopAsync(Idle, Empty, budget);
        TestAssert.That(ReferenceEquals(stop, joined), "Concurrent stops started separate cleanup.");
        finish.SetResult();
        await joined;
        await TestAssert.ThrowsAsync<IOException>(() => gate.StartAsync(default, (_, _) =>
            throw new IOException("Synthetic startup failure.")), "A startup failure disappeared.");
        await gate.StartAsync(default, (token, epoch) =>
        {
            TestAssert.That(epoch != old && !epoch.IsCancellationRequested && !token.IsCancellationRequested,
                "The explicit restart inherited the old generation.");
            return Task.CompletedTask;
        });

        var closing = Signal();
        var close = gate.StopAsync(Idle, _ => closing.Task, budget);
        var final = gate.StopAsync(Idle, Empty, budget, final: true);
        TestAssert.That(ReferenceEquals(close, final), "Final stop lost pending cleanup.");
        closing.SetResult();
        await final;
        await Cancelled(gate.StartAsync(default, Unexpected));

        var blocked = new ManagedAccountLifecycle();
        var admitted = Signal();
        var unblock = Signal();
        var ownedStops = 0;
        var stuck = blocked.StartAsync(default, (_, _) => { admitted.SetResult(); return unblock.Task; });
        await admitted.Task;
        try
        {
            await blocked.StopAsync(Idle, _ => { Interlocked.Increment(ref ownedStops); return Task.CompletedTask; },
                TimeSpan.FromMilliseconds(100)).WaitAsync(budget);
            TestAssert.That(!stuck.IsCompleted && Volatile.Read(ref ownedStops) == 0,
                "Bounded stop disposed an in-use helper.");
            await Cancelled(blocked.StartAsync(default, Unexpected));
        }
        finally { unblock.SetResult(); }
        await Cancelled(stuck);
        TestAssert.That(Volatile.Read(ref ownedStops) == 0, "Expired cleanup reached the old owner.");
        var faulty = new ManagedAccountLifecycle();
        var callbackStarted = Signal();
        var callbackFailed = Signal();
        var waitForFailure = Signal();
        var request = faulty.StartAsync(default, async (token, _) =>
        {
            using var registration = token.Register(() =>
            {
                callbackFailed.SetResult();
                throw new InvalidOperationException("Synthetic failure during cancellation.");
            });
            callbackStarted.SetResult();
            await waitForFailure.Task;
        });
        await callbackStarted.Task;
        var safeStop = faulty.StopAsync(Idle, Empty, budget);
        await callbackFailed.Task;
        waitForFailure.SetResult();
        await Cancelled(request);
        await safeStop;
        await Cancelled(faulty.StartAsync(default, Unexpected));
        TestAssert.That(ReferenceEquals(safeStop, faulty.StopAsync(Idle, Empty, budget)),
            "A cancellation failure reopened admission.");
        Console.WriteLine("272 LIFECYCLE queued-cancel active-cancel exclusive-stop coalesced restart final timeout callback-failure");
    }

    internal static async Task RunAsync()
    {
        await LifecycleAdmissionAsync().WaitAsync(TimeSpan.FromSeconds(15));
        ProfileScopeDoesNotAcquireSharedAccounts();
        ManagedAccountComponentSetTests.Run();
        ManagedAccountRuntimePolicyTests.Run();
        var root = Path.Combine(Path.GetTempPath(), "magnolie-account-profile-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try
        {
            CheckProviderReadiness();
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

    // A loaded XPI and the correct RPC protocol do not prove that the provider
    // is still connected when status is read. Check both replies on every start.
    private static void RequireProviderReady(JsonObject environment, JsonObject status)
    {
        static bool Yes(JsonNode? node) =>
            node is JsonValue value && value.TryGetValue<bool>(out var result) && result;
        if (!Yes(environment["managed"]) || !Yes(environment["ready"]) || !Yes(environment["providerReady"]) ||
            status["microsoft"] is not JsonObject provider || !Yes(provider["ready"]) ||
            provider["protocol"] is not JsonValue protocol || !protocol.TryGetValue<int>(out var version) || version != 1)
            throw new InvalidDataException("The bundled account provider did not confirm readiness.");
    }

    private static void CheckProviderReadiness()
    {
        var environment = new JsonObject { ["managed"] = true, ["ready"] = true, ["providerReady"] = true };
        var provider = new JsonObject { ["protocol"] = 1, ["ready"] = true };
        var status = new JsonObject { ["microsoft"] = provider };
        RequireProviderReady(environment, status);
        var rejected = 0;
        void Reject()
        {
            TestAssert.Throws<InvalidDataException>(() => RequireProviderReady(environment, status),
                "A missing, mistyped or negative readiness signal was accepted.");
            rejected++;
        }
        foreach (var (owner, key) in new[] { (environment, "managed"), (environment, "ready"),
            (environment, "providerReady"), (provider, "ready") })
        {
            owner.Remove(key); Reject();
            owner[key] = null; Reject();
            owner[key] = false; Reject();
            owner[key] = "true"; Reject();
            owner[key] = 1; Reject();
            owner[key] = true;
        }
        provider.Remove("protocol"); Reject();
        provider["protocol"] = "1"; Reject();
        provider["protocol"] = 2; Reject();
        provider["protocol"] = 1;
        status.Remove("microsoft"); Reject();
        status["microsoft"] = new JsonArray(); Reject();
        status["microsoft"] = provider;
        RequireProviderReady(JsonNode.Parse(environment.ToJsonString())!.AsObject(),
            JsonNode.Parse(status.ToJsonString())!.AsObject());
        Console.WriteLine($"Managed provider readiness: accepted=2 rejected={rejected} synthetic=true");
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
        try
        {
            await ManagedInternetAccounts.EnsureStartedAsync(timeout.Token, profile, runtime, nativeExecutable, _ => { });
            var environment = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "environment" }, timeout.Token, managed: true);
            var status = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "status" }, timeout.Token, managed: true);
            RequireProviderReady(environment, status);
            TestAssert.That(ManagedInternetAccounts.MailWindows(environment, hide: false) == 0, "The background helper exposed a mail window.");
            process = System.Diagnostics.Process.GetProcessById(environment["pid"]!.GetValue<int>());
            var loaded = await CheckLoadedAsync(runtime, profile, environment, process, timeout.Token);
            if (restart)
            {
                TestAssert.That(Path.GetFileName(profile).StartsWith("fresh-", StringComparison.Ordinal), "Owned fresh fixture profile required.");
                status["bereit"] = true;
                var before = ManagedAccountOperations.Project(status).Revision;
                await ManagedInternetAccounts.StopAsync();
                TestAssert.That(process.WaitForExit(5000), "The fresh helper did not exit.");
                process.Dispose(); process = null;
                await ManagedInternetAccounts.EnsureStartedAsync(timeout.Token, profile, runtime, nativeExecutable, _ => { });
                var warm = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "environment" }, timeout.Token, managed: true);
                process = System.Diagnostics.Process.GetProcessById(warm["pid"]!.GetValue<int>());
                TestAssert.That(warm["ready"]?.GetValue<bool>() == true && ManagedInternetAccounts.MailWindows(warm, hide: false) == 0,
                    "Warm profile startup failed or exposed a mail window.");
                var reloaded = await CheckLoadedAsync(runtime, profile, warm, process, timeout.Token);
                TestAssert.That(loaded == reloaded, "Loaded account components changed on restart.");
                var after = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "status" }, timeout.Token, managed: true);
                RequireProviderReady(warm, after);
                after["bereit"] = true;
                TestAssert.That(ManagedAccountOperations.Project(after).Revision == before, "Warm startup changed account state.");
                Console.WriteLine("Warm account profile restart confirmed; account state preserved.");
            }
            Console.WriteLine("Managed account helper: bundled runtime, automatic isolated profile and add-on setup, dedicated native channel, Microsoft adapter ready.");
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
            return 0;
        }
        finally
        {
            await ManagedInternetAccounts.StopAsync();
            if (process is not null)
            {
                var exited = process.WaitForExit(5000);
                process.Dispose();
                TestAssert.That(exited, "The owned account helper remained running after shutdown.");
                Console.WriteLine("Managed account helper shutdown confirmed.");
            }
        }
    }
}
