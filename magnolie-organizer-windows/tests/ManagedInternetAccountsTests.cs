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

    internal static async Task RunAsync()
    {
        ProfileScopeDoesNotAcquireSharedAccounts();
        ManagedAccountComponentSetTests.Run();
        ManagedAccountRuntimePolicyTests.Run();
        var root = Path.Combine(Path.GetTempPath(), "magnolie-account-profile-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try
        {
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
            File.WriteAllText(Path.Combine(profile, "extensions.json"), new JsonObject { ["addons"] = new JsonArray(
                new JsonObject { ["id"] = addon, ["version"] = "1.1" }) }.ToJsonString());
            var readyStamp = File.GetLastWriteTimeUtc(destination);
            ManagedInternetAccounts.PrepareProfile(profile, runtime, xpi, "de");
            TestAssert.That(File.GetLastWriteTimeUtc(destination) == readyStamp && File.ReadAllText(Path.Combine(profile, "keep-account-data")) == "PRESERVE",
                "An unchanged current addon was reinstalled or account data changed during a status restart.");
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
        foreach (var action in new[] { "sign_in", "edit" })
        {
            var started = await Run(action, action == "edit" ? "microsoft" : "office365");
            TestAssert.That(!Cancelled(started) && !Cancelled(await Run()), "Pending cancellation.");
            Finish();
            TestAssert.That(!Cancelled(await Run(gui: false)), "MCP consumed a GUI event.");
            var done = await Run();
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

    internal static async Task<int> ProbeAsync(string runtime, string profile, string nativeExecutable, bool lifecycle = false, bool restart = false)
    {
        using var timeout = new CancellationTokenSource(TimeSpan.FromSeconds(lifecycle ? 180 : 60));
        System.Diagnostics.Process? process = null;
        try
        {
            await ManagedInternetAccounts.EnsureStartedAsync(timeout.Token, profile, runtime, nativeExecutable, Console.WriteLine);
            var environment = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "environment" }, timeout.Token, managed: true);
            var status = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "status" }, timeout.Token, managed: true);
            TestAssert.That(environment["managed"]?.GetValue<bool>() == true && environment["ready"]?.GetValue<bool>() == true,
                "The managed helper did not finish automatic setup.");
            TestAssert.That(ManagedInternetAccounts.MailWindows(environment, hide: false) == 0, "The background helper exposed a mail window.");
            TestAssert.That(status["microsoft"]?["protocol"]?.GetValue<int>() == 1, "The bundled Microsoft account adapter is unavailable.");
            process = System.Diagnostics.Process.GetProcessById(environment["pid"]!.GetValue<int>());
            TestAssert.That(string.Equals(process.MainModule!.FileName, Path.GetFullPath(Path.Combine(runtime, "thunderbird.exe")), StringComparison.OrdinalIgnoreCase),
                "The probe used an installed mail client instead of the packaged helper.");
            Console.WriteLine("Managed account helper: bundled runtime, automatic isolated profile and add-on setup, dedicated native channel, Microsoft adapter ready.");
            if (restart)
            {
                TestAssert.That(Path.GetFileName(profile).StartsWith("fresh-", StringComparison.Ordinal), "Owned fresh fixture profile required.");
                status["bereit"] = true;
                var before = ManagedAccountOperations.Project(status).Revision;
                await ManagedInternetAccounts.StopAsync();
                TestAssert.That(process.WaitForExit(5000), "The fresh helper did not exit.");
                process.Dispose(); process = null;
                await ManagedInternetAccounts.EnsureStartedAsync(timeout.Token, profile, runtime, nativeExecutable, Console.WriteLine);
                var warm = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "environment" }, timeout.Token, managed: true);
                process = System.Diagnostics.Process.GetProcessById(warm["pid"]!.GetValue<int>());
                TestAssert.That(warm["ready"]?.GetValue<bool>() == true && ManagedInternetAccounts.MailWindows(warm, hide: false) == 0,
                    "Warm profile startup failed or exposed a mail window.");
                var after = await ThunderbirdBridge.CallAsync(new JsonObject { ["op"] = "status" }, timeout.Token, managed: true);
                after["bereit"] = true;
                TestAssert.That(ManagedAccountOperations.Project(after).Revision == before, "Warm startup changed account state.");
                Console.WriteLine("Warm account profile restart confirmed; account state preserved.");
            }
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
