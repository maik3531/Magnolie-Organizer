using MagnolieOrganizer.Windows;
using System.Reflection;
using System.Security.Cryptography;

namespace MagnolieOrganizer.Windows.Tests;

internal static class ManagedAccountRuntimePolicyTests
{
    internal static async Task<int> NativeUpdateProbeAsync(string packagedRuntime, string root, string originalMar)
    {
        if (!OperatingSystem.IsWindows() || !Path.GetFileName(root).StartsWith("Magnolie-Update210-", StringComparison.Ordinal) ||
            !string.Equals(Path.GetDirectoryName(Path.GetFullPath(root)), Path.TrimEndingDirectorySeparator(Path.GetTempPath()), StringComparison.OrdinalIgnoreCase))
            throw new InvalidDataException("An owned native updater fixture is required.");
        using var timeout = new CancellationTokenSource(TimeSpan.FromMinutes(4));
        var profile = Path.Combine(root, "profile"); Directory.CreateDirectory(profile);
        var compatibility = "[Compatibility]\nLastVersion=158.0.1_20261019221403\n";
        var compatibilityPath = Path.Combine(profile, "compatibility.ini"); File.WriteAllText(compatibilityPath, compatibility);
        static byte[] Digest(string path) { using var file = File.OpenRead(path); return SHA256.HashData(file); }
        var before = Digest(Path.Combine(packagedRuntime, "thunderbird.exe"));
        try
        {
            var pending = false;
            try { await ManagedAccountRuntimeUpdater.EnsureAvailableAsync(profile, packagedRuntime, false, timeout.Token); }
            catch (AccountRuntimeUpdatingException) { pending = true; }
            TestAssert.That(pending, "A missing compatible component did not enter the bounded background update path.");
            var taskField = typeof(ManagedAccountRuntimeUpdater).GetField("worker", BindingFlags.Static | BindingFlags.NonPublic)!;
            var task = (Task)taskField.GetValue(null)!;
            try { await ManagedAccountRuntimeUpdater.EnsureAvailableAsync(profile, packagedRuntime, false, timeout.Token); }
            catch (AccountRuntimeUpdatingException) { }
            TestAssert.That(ReferenceEquals(task, taskField.GetValue(null)), "Repeated status reads started duplicate component workers.");
            await task.WaitAsync(timeout.Token);
            var selected = await ManagedAccountRuntimeUpdater.EnsureAvailableAsync(profile, packagedRuntime, false, timeout.Token);
            TestAssert.That(selected.Source == AccountRuntimeSource.Managed && selected.Build.CompareTo(MozillaRuntimeBuild.Parse("158.0.1_20261019221403")) >= 0,
                "The automatic worker did not publish a verified compatible runtime.");
            TestAssert.That(File.ReadAllText(compatibilityPath) == compatibility && before.SequenceEqual(Digest(Path.Combine(packagedRuntime, "thunderbird.exe"))),
                "Component preparation altered the source installation or profile metadata.");
            using (var cancelled = new CancellationTokenSource())
            {
                cancelled.Cancel();
                await TestAssert.ThrowsAsync<OperationCanceledException>(() =>
                    ManagedAccountRuntimeUpdater.EnsureAvailableAsync(profile, packagedRuntime, false, cancelled.Token),
                    "A cancelled caller still received a component result.");
            }
            var negative = Path.Combine(root, "negative");
            var source = Path.Combine(negative, "base");
            ManagedAccountRuntimeUpdater.CopyRuntime(packagedRuntime, source, timeout.Token);
            var patch = Path.Combine(negative, "patch"); Directory.CreateDirectory(patch);
            var mar = Path.Combine(patch, "update.mar"); File.Copy(originalMar, mar);
            using (var file = new FileStream(mar, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
            { file.Position = 4096; var value = file.ReadByte(); file.Position = 4096; file.WriteByte((byte)(value ^ 1)); file.Flush(true); }
            File.WriteAllText(Path.Combine(patch, "update.status"), "pending");
            var rejected = false;
            try { await ManagedAccountRuntimeUpdater.ApplyMozillaStagingAsync(source, patch, timeout.Token); }
            catch (IOException) { rejected = true; }
            var negativeStatus = File.ReadAllText(Path.Combine(patch, "update.status")).Trim();
            TestAssert.That(rejected && negativeStatus == "failed: 19", "Mozilla did not reject the tampered MAR specifically with CERT_VERIFY_ERROR.");
            TestAssert.That(before.SequenceEqual(Digest(Path.Combine(source, "thunderbird.exe"))) &&
                File.ReadAllText(compatibilityPath) == compatibility, "A rejected signed update altered original executable/profile data.");
            Console.WriteLine(System.Text.Json.JsonSerializer.Serialize(new
            { background_worker_shared = true, selected_version = selected.Build.Version.ToString(), selected_source = selected.Source.ToString(),
                signature_readback = true, profile_unchanged = true, packaged_source_unchanged = true,
                cancelled_caller_rejected = true, tampered_mar_rejected = true, tampered_mar_status = negativeStatus }));
            return 0;
        }
        finally { await ManagedAccountRuntimeUpdater.StopAsync(); }
    }

    internal static int NativeProbe(string packagedRuntime, string stagedRuntime)
    {
        if (!OperatingSystem.IsWindows()) throw new PlatformNotSupportedException();
        var root = Path.Combine(Path.GetTempPath(), "magnolie-runtime-trust-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try
        {
            var packaged = ManagedAccountRuntimeResolver.ReadCandidate(Path.Combine(packagedRuntime, "thunderbird.exe"), AccountRuntimeSource.Managed)
                ?? throw new InvalidDataException("Packaged Mozilla signature, x64 identity or build metadata validation failed.");
            var staged = ManagedAccountRuntimeResolver.ReadCandidate(Path.Combine(stagedRuntime, "thunderbird.exe"), AccountRuntimeSource.Managed)
                ?? throw new InvalidDataException("Staged Mozilla signature, x64 identity or build metadata validation failed.");
            var tampered = Path.Combine(root, "tampered.exe");
            File.Copy(packaged!.Executable, tampered);
            using (var file = new FileStream(tampered, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
            { file.Position = 128; var value = file.ReadByte(); file.Position = 128; file.WriteByte((byte)(value ^ 1)); file.Flush(true); }
            TestAssert.That(!MozillaCodeTrust.IsTrusted(tampered), "Native trust accepted a tampered signed executable.");
            var extensions = ManagedAccountRuntimeResolver.ProviderCompatibility(packagedRuntime);
            var installed = ManagedAccountRuntimeResolver.InstalledExecutables().Select(path =>
                ManagedAccountRuntimeResolver.ReadCandidate(path, AccountRuntimeSource.Installed)).OfType<AccountRuntimeCandidate>().ToArray();
            var preferred = ManagedAccountRuntimePolicy.Select(installed.Append(packaged), null, extensions);
            if (installed.Any(candidate => extensions.All(extension => extension.Supports(candidate.Build.Version))))
                TestAssert.That(preferred?.Source == AccountRuntimeSource.Installed, "The native resolver ignored a compatible installed application.");
            File.WriteAllText(Path.Combine(root, "compatibility.ini"), "[Compatibility]\nLastVersion=158.0.1_20261019221403\n");
            var required = ManagedAccountRuntimePolicy.ProfileRequirement(root);
            TestAssert.That(ManagedAccountRuntimePolicy.Select(installed.Append(packaged), required, extensions) is null,
                "The reported profile could still reach an older/incompatible application.");
            Console.WriteLine(System.Text.Json.JsonSerializer.Serialize(new
            { packaged = packaged.Build.Version.ToString(), staged = staged!.Build.Version.ToString(),
                signed_candidates_verified = true, tampered_executable_rejected = true,
                installed_candidates = installed.Length, installed_preference = preferred?.Source.ToString(),
                profile_downgrade_rejected = true, staged_provider_compatible = extensions.All(extension => extension.Supports(staged.Build.Version)) }));
            return 0;
        }
        finally { Directory.Delete(root, true); }
    }

    private static void RuntimeDigits272()
    {
        const string app = "158.0.1esr_20261019221403";
        const string platform = "/20261018221403";
        const string badBuild = "158.0.1_2026101922140\u0663";
        var expected = new MozillaRuntimeBuild(new Version(158, 0, 1, 0), 20261019221403L);
        var results = new List<string>();
        var failed = 0;
        void Reject(string name, Action read)
        {
            try { read(); results.Add(name + "=accepted"); }
            catch (InvalidDataException) { results.Add(name + "=InvalidDataException"); return; }
            catch (FormatException) { results.Add(name + "=FormatException"); }
            failed++;
        }

        Reject("build", () => MozillaRuntimeBuild.Parse(badBuild));
        Reject("version", () => MozillaRuntimeBuild.Parse("158.\uFF10.1"));
        Reject("end", () => MozillaRuntimeBuild.Parse(app + "\n"));
        Reject("releaseEnd", () => ManagedAccountRuntimePolicy.UpdateVersion("158.0.1\n", null, expected,
            [AccountAddonCompatibility.Parse("153.0", "158.*")]));
        var root = Directory.CreateTempSubdirectory("Magnolie-Digits272-").FullName;
        try
        {
            MozillaRuntimeBuild? Read(string value)
            {
                var path = Path.Combine(root, "compatibility.ini");
                var content = "[Compatibility]\nLastVersion=" + value + "\n";
                File.WriteAllText(path, content);
                try { return ManagedAccountRuntimePolicy.ProfileRequirement(root); }
                finally { TestAssert.That(File.ReadAllText(path) == content, "Runtime digits #272: profile changed."); }
            }
            TestAssert.That(Read(app) == expected && Read(app + platform) == expected,
                "Runtime digits #272: valid ESR profile lost its application build.");
            Reject("application", () => Read(badBuild));
            Reject("applicationPair", () => Read(badBuild + platform));
            Reject("platform", () => Read(app + "/2026101822140\uFF13"));
        }
        finally { Directory.Delete(root, true); }
        var report = $"runtime-digits-272 failed={failed} " + string.Join(" ", results);
        Console.WriteLine(report);
        TestAssert.That(failed == 0, report);
    }

    private static void PlatformRange272()
    {
        static AccountAddonCompatibility Range(string minimum, string maximum) =>
            ManagedAccountRuntimeResolver.ProviderRange(new System.Text.Json.Nodes.JsonObject
            {
                ["strict_min_version"] = minimum,
                ["strict_max_version"] = maximum
            });

        var milestone = new Version(158, 0, 1, 0);
        foreach (var value in new[] { "158.0.1esr", "158.0.1_20261019221403",
            "158.0.1esr_20261019221403", "158.0.1.0esr" })
        {
            TestAssert.Throws<InvalidDataException>(() => Range("153.0", value),
                "Accepted qualified strict_max_version: " + value);
            TestAssert.Throws<InvalidDataException>(() => Range(value, "*"),
                "Accepted qualified strict_min_version: " + value);
            TestAssert.That(MozillaRuntimeBuild.Parse(value).Version == milestone,
                "Lost runtime version support: " + value);
        }
        var exact = Range("158.0.1", "158.0.1.0");
        TestAssert.That(exact.Supports(milestone) && !exact.Supports(new Version(158, 0, 0, 9)) &&
            !exact.Supports(new Version(158, 0, 1, 1)) && Range("158.0", "158.0.1").Supports(milestone),
            "Numeric extension bounds must remain inclusive.");
        Console.WriteLine("272 PLATFORM qualified=8 runtime=4 numeric=true");
    }

    private static void Wildcard272()
    {
        var invalid = 0;
        foreach (var maximum in new[] { "158\0.*", "158.0\0.*", "158\0.0.*" })
        {
            try { AccountAddonCompatibility.Parse("153.0", maximum); }
            catch (InvalidDataException) { invalid++; continue; }
            throw new InvalidOperationException("Accepted a NUL in a wildcard component.");
        }

        var version = MozillaRuntimeBuild.Parse("158.0.1").Version;
        var valid = 0;
        foreach (var maximum in new[] { "*", "158.*", "158.0.*", "158.0.1.*" })
        {
            TestAssert.That(AccountAddonCompatibility.Parse("153.0", maximum).Supports(version),
                "Rejected a valid wildcard: " + maximum);
            valid++;
        }
        Console.WriteLine($"272 WILDCARD invalid={invalid} valid={valid}");
    }

    internal static void Run()
    {
        RuntimeDigits272();
        Wildcard272();
        PlatformRange272();
        static AccountRuntimeCandidate Candidate(string version, AccountRuntimeSource source = AccountRuntimeSource.Installed, bool trusted = true) =>
            new(source + "/thunderbird.exe", MozillaRuntimeBuild.Parse(version), source, trusted);
        var required = MozillaRuntimeBuild.Parse("158.0.1_20261019221403");
        var extensions = new[] { AccountAddonCompatibility.Parse("153.0", "158.*"), AccountAddonCompatibility.Parse("153.0", "158.*") };
        var oldPackage = Candidate("155.0", AccountRuntimeSource.Managed);
        var oldInstalled = Candidate("156.0");
        TestAssert.That(ManagedAccountRuntimePolicy.Select([oldInstalled, oldPackage], required, extensions) is null,
            "A downgraded Thunderbird was selected for the reported 158 profile.");
        var managed = Candidate("158.0.1_20261019221403", AccountRuntimeSource.Managed);
        var installed = Candidate("158.0.2_20261021221403");
        TestAssert.That(ManagedAccountRuntimePolicy.Select([oldPackage, managed, installed], required, extensions) == installed,
            "An installed compatible Thunderbird was not preferred.");
        TestAssert.That(ManagedAccountRuntimePolicy.Select([Candidate("159.0"), managed], required, extensions) == managed,
            "A system upgrade beyond provider compatibility was allowed to upgrade the managed profile.");
        TestAssert.That(ManagedAccountRuntimePolicy.Select([Candidate("158.0.2", trusted: false), managed], required, extensions) == managed,
            "An untrusted installed executable displaced the verified managed runtime.");
        TestAssert.That(ManagedAccountRuntimePolicy.Select([Candidate("158.0.1_20261018221403"), managed], required, extensions) == managed,
            "An older same-version build was selected for a newer profile build.");
        TestAssert.That(ManagedAccountRuntimePolicy.Select([managed], required,
            [AccountAddonCompatibility.Parse("153.0", "157.*")]) is null,
            "Updating Thunderbird silently bypassed the actual extension maximum.");
        TestAssert.That(MozillaRuntimeBuild.Parse("158.0").CompareTo(MozillaRuntimeBuild.Parse("158.0.0")) == 0,
            "Equivalent Mozilla version forms compared differently.");
        TestAssert.That(AccountAddonCompatibility.Parse("153.0", "158.0.*").Supports(MozillaRuntimeBuild.Parse("158.0.9").Version) &&
            !AccountAddonCompatibility.Parse("153.0", "158.0.*").Supports(MozillaRuntimeBuild.Parse("158.1").Version),
            "Wildcard extension bounds permitted an unsupported version.");
        TestAssert.That(ManagedAccountRuntimePolicy.UpdateVersion("158.0.1", required, oldPackage.Build, extensions) == "158.0.1",
            "The supported current release was not selected for component repair.");
        TestAssert.That(ManagedAccountRuntimePolicy.UpdateVersion("159.0", MozillaRuntimeBuild.Parse("158.0.2"), managed.Build, extensions) == "158.0.2",
            "An unsupported newer major blocked repair of a known supported profile version.");
        TestAssert.That(ManagedAccountRuntimePolicy.UpdateVersion("159.0", null, managed.Build, extensions) == "158.0.1" &&
            ManagedAccountRuntimePolicy.UpdateVersion("155.0", required, managed.Build, extensions) == "158.0.1",
            "Component repair selected an unsupported release or downgraded the packaged component.");
        TestAssert.Throws<InvalidDataException>(() => ManagedAccountRuntimePolicy.UpdateVersion("159.0", required, oldPackage.Build,
            [AccountAddonCompatibility.Parse("153.0", "157.*")]), "Component repair ignored the actual provider maximum.");
        var root = Path.Combine(Path.GetTempPath(), "magnolie-runtime-policy-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        try
        {
            TestAssert.That(ManagedAccountRuntimePolicy.ProfileRequirement(root) is null, "An unused profile invented a version requirement.");
            var path = Path.Combine(root, "compatibility.ini");
            var content = "[Compatibility]\nLastVersion=158.0.1_20261019221403\nLastOSABI=WINNT_x86_64-msvc\n";
            File.WriteAllText(path, content);
            TestAssert.That(ManagedAccountRuntimePolicy.ProfileRequirement(root) == required && File.ReadAllText(path) == content,
                "Profile compatibility inspection changed or misread existing metadata.");
            foreach (var platformBuild in new[] { "20261019221403", "20261018221403" })
            {
                content = $"[Compatibility]\nLastVersion=158.0.1_20261019221403/{platformBuild}\nLastOSABI=WINNT_x86_64-msvc\n";
                File.WriteAllText(path, content);
                TestAssert.That(ManagedAccountRuntimePolicy.ProfileRequirement(root) == required && File.ReadAllText(path) == content,
                    "The real Mozilla application/platform build format blocked startup or changed the profile.");
            }
            foreach (var invalid in new[] { "[Compatibility]\n", "[Compatibility]\nLastVersion=invalid\n",
                "[Compatibility]\nLastVersion=158.0\nLastVersion=155.0\n",
                "[Compatibility]\nLastVersion=158.0.1_20261019221403/invalid\n",
                "[Compatibility]\nLastVersion=158.0.1_20261019221403/20261019221403/20261019221403\n" })
            {
                File.WriteAllText(path, invalid);
                TestAssert.Throws<InvalidDataException>(() => ManagedAccountRuntimePolicy.ProfileRequirement(root),
                    "Malformed profile metadata was treated as permission to downgrade.");
                TestAssert.That(File.ReadAllText(path) == invalid, "Invalid compatibility metadata was silently repaired/reset.");
            }
        }
        finally { Directory.Delete(root, true); }
        RuntimeInputs();
        RuntimeCachePublication();
        RuntimeCacheEntries();
    }

    private static void RuntimeCacheEntries()
    {
        var completed = typeof(ManagedAccountRuntimeUpdater)
            .GetMethod("CompletedDirectories", BindingFlags.Static | BindingFlags.NonPublic)!
            .CreateDelegate<Func<string, IEnumerable<string>>>();
        var cache = Directory.CreateTempSubdirectory("Magnolie-CacheEntry272-").FullName;
        try
        {
            File.WriteAllText(Path.Combine(cache, "magnolie-runtime-cache.json"), "{\"schema\":1}");
            var markers = new Dictionary<string, string>();
            string Add(string json, string version = "158.0.1", long build = 0, string? suffix = null)
            {
                var path = Path.Combine(cache, $"tb-{version}-{build}-{suffix ?? Guid.NewGuid().ToString("N")}");
                Directory.CreateDirectory(path);
                var marker = Path.Combine(path, "magnolie-runtime.json");
                File.WriteAllText(marker, json);
                markers.Add(marker, json);
                return path;
            }

            const string zero = "{\"schema\":1,\"version\":\"158.0.1\",\"build_id\":0}";
            var expected = new HashSet<string>
            {
                Add("{\"schema\":1,\"version\":\"157.0\",\"build_id\":20261019221403,\"mar_sha512\":\"old\"}",
                    "157.0", 20261019221403),
                Add(zero.PadRight(4096)),
                Add("{\"schema\":1,\"version\":\"158.0.1.2\",\"build_id\":9223372036854775807}",
                    "158.0.1.2", long.MaxValue)
            };
            foreach (var extra in new[]
            {
                "\"schema\":1", "\"version\":\"158.0.1\"", "\"build_id\":0", "\"build\\u005fid\":0",
                "\"extra\":0,\"extra\":1", "\"extra\":[{\"x\":1,\"x\":2}]"
            }) Add(zero[..^1] + "," + extra + "}");
            foreach (var number in new[] { "9223372036854775808", "-9223372036854775809", "0.0", "0e0", "\"0\"", "null", "[]" })
                Add(zero.Replace(":0}", ":" + number + "}"));
            foreach (var number in new[] { "2147483648", "-2147483649", "1.0", "1e0", "\"1\"", "null", "{}" })
                Add(zero.Replace(":1,", ":" + number + ","));
            Add("{\"version\":\"158.0.1\",\"build_id\":0}");
            Add("{\"schema\":1,\"version\":\"158.0.1\"}");
            Add("{\"schema\":1,\"build_id\":0}");
            Add("{\"schema\":1,\"version\":158,\"build_id\":0}");
            Add(zero.PadRight(4097));
            Add("");
            Add("{");
            Add("[]");
            Add(zero, suffix: "invalid");
            Add(zero, build: 1);
            Add(zero.Replace(":0}", ":-1}"), build: -1);
            Add(zero, version: "158.0");
            Add(zero.Replace("158.0.1", "158"), version: "158");

            string[] visible = [];
            var errors = 0;
            try { visible = completed(cache).ToArray(); }
            catch (Exception error) when (error is ArgumentException or FormatException or OverflowException or
                InvalidOperationException or System.Text.Json.JsonException)
            {
                errors++;
                Console.WriteLine(error.GetType().Name);
            }
            var valid = visible.Intersect(expected).Count();
            var invalid = visible.Length - valid;
            Console.WriteLine($"272 CACHE-ENTRY valid={valid} invalid={invalid} errors={errors}");
            TestAssert.That(markers.Count == 36 && errors == 0 && valid == expected.Count && invalid == 0 &&
                markers.All(pair => File.Exists(pair.Key) && File.ReadAllText(pair.Key) == pair.Value),
                "A cache entry blocked a valid neighbour, passed malformed metadata or changed a marker.");
        }
        finally { Directory.Delete(cache, true); }
    }

    private static void RuntimeCachePublication()
    {
        const BindingFlags flags = BindingFlags.Static | BindingFlags.NonPublic;
        var type = typeof(ManagedAccountRuntimeUpdater);
        var publish = (type.GetMethod("PublishRuntime", flags) ?? throw new MissingMethodException(type.FullName, "PublishRuntime"))
            .CreateDelegate<Action<string, string, string, long, CancellationToken>>();
        var completed = type.GetMethod("CompletedDirectories", flags)!
            .CreateDelegate<Func<string, IEnumerable<string>>>();
        var root = Directory.CreateTempSubdirectory("Magnolie-Cache272-").FullName;
        try
        {
            const string version = "158.0.1";
            const long build = 20261019221403;
            const string marker = "{\"schema\":1,\"version\":\"158.0.1\",\"build_id\":20261019221403}";
            var cache = Directory.CreateDirectory(Path.Combine(root, "runtime-cache")).FullName;
            var ownership = Path.Combine(cache, "magnolie-runtime-cache.json");
            var reservation = Path.Combine(cache, ".publish.lock");
            var updated = Path.Combine(cache, ".staging-test", "base", "updated");
            void Stage(string value)
            {
                Directory.CreateDirectory(updated);
                File.WriteAllText(Path.Combine(updated, "magnolie-runtime.json"), marker);
                File.WriteAllText(Path.Combine(updated, "payload"), value);
            }
            void Publish() => publish(cache, updated, version, build, CancellationToken.None);
            string[] Entries() => Directory.GetDirectories(cache, "tb-*");
            Stage("first");
            const string schema = "{\"schema\":1}";
            File.WriteAllText(ownership, schema);
            var previous = new Dictionary<string, string>();
            for (var i = 0; i < 29; i++)
            {
                var path = Path.Combine(cache, $"tb-{version}-{build}-{Guid.NewGuid():N}");
                Directory.CreateDirectory(path);
                File.WriteAllText(Path.Combine(path, "magnolie-runtime.json"), marker);
                File.WriteAllText(Path.Combine(path, "payload"), $"original-{i}");
                previous.Add(path, $"original-{i}");
            }
            Publish();
            Console.WriteLine($"runtime-cache-272 previous={previous.Keys.Count(Directory.Exists)}/29 entries={Entries().Length}");
            var first = Entries().Except(previous.Keys).Single();
            previous.Add(first, "first");
            TestAssert.That(!Directory.Exists(updated) && completed(cache).ToHashSet().SetEquals(previous.Keys),
                "Publication lost a previous generation or hid the new one.");
            Stage("last");
            File.Delete(ownership);
            TestAssert.Throws<InvalidDataException>(Publish, "An unmarked cache accepted publication.");
            if (!OperatingSystem.IsWindows())
            {
                var target = Path.Combine(root, "foreign.json");
                File.WriteAllText(target, schema);
                File.CreateSymbolicLink(ownership, target);
                TestAssert.Throws<InvalidDataException>(Publish, "A linked cache marker authorized publication.");
                File.Delete(ownership);
                TestAssert.That(File.ReadAllText(target) == schema, "The linked marker target changed.");
            }
            File.WriteAllText(ownership, schema);
            File.WriteAllText(reservation, "occupied");
            TestAssert.Throws<IOException>(Publish, "Publication bypassed another cache reservation.");
            TestAssert.That(File.ReadAllText(reservation) == "occupied", "A foreign reservation changed.");
            File.Delete(reservation);
            TestAssert.Throws<OperationCanceledException>(() => publish(cache, updated, version, build, new CancellationToken(true)),
                "Cancelled publication moved a generation.");
            var foreign = Directory.CreateDirectory(Path.Combine(cache, "tb-foreign")).FullName;
            File.WriteAllText(Path.Combine(foreign, "payload"), "foreign");
            TestAssert.Throws<IOException>(Publish, "A foreign directory was ignored for admission.");
            TestAssert.That(File.ReadAllText(Path.Combine(foreign, "payload")) == "foreign" &&
                completed(cache).ToHashSet().SetEquals(previous.Keys), "An unmarked directory changed cache selection.");
            Directory.Move(foreign, Path.Combine(root, "foreign"));
            Publish();
            previous.Add(Entries().Except(previous.Keys).Single(), "last");
            Stage("overflow");
            TestAssert.Throws<IOException>(Publish, "Publication exceeded the resolver budget.");
            TestAssert.That(Entries().Length == 31 && completed(cache).ToHashSet().SetEquals(previous.Keys) &&
                File.ReadAllText(Path.Combine(updated, "payload")) == "overflow" && !File.Exists(reservation) &&
                previous.All(pair => File.ReadAllText(Path.Combine(pair.Key, "payload")) == pair.Value &&
                    File.ReadAllText(Path.Combine(pair.Key, "magnolie-runtime.json")) == marker),
                "Full cache publication changed a generation, staging input or reservation.");
            Console.WriteLine("runtime-cache-publication-272 preserved=31 overflow=blocked reserved=blocked cancelled=blocked foreign=preserved");
        }
        finally { Directory.Delete(root, true); }
    }

    private static void RuntimeInputs()
    {
        var results = new List<string>();
        var failed = 0;
        void Check(string name, bool passed)
        {
            results.Add($"{name}={(passed ? 1 : 0)}");
            if (!passed) failed++;
        }
        static bool Rejected(Action read)
        {
            try { read(); return false; }
            catch (InvalidDataException) { return true; }
        }

        var root = Directory.CreateTempSubdirectory("magnolie-runtime-inputs-").FullName;
        try
        {
            var profile = Path.Combine(root, "profile");
            var ini = Path.Combine(profile, "compatibility.ini");
            MozillaRuntimeBuild? Requirement() => ManagedAccountRuntimePolicy.ProfileRequirement(profile);
            Check("missingProfile", Requirement() is null && !Directory.Exists(profile));
            File.WriteAllText(profile, "marker");
            Check("profileFile", Rejected(() => Requirement()) && File.ReadAllText(profile) == "marker");
            File.Delete(profile);
            if (!OperatingSystem.IsWindows())
            {
                var target = Directory.CreateDirectory(Path.Combine(root, "target")).FullName;
                Directory.CreateSymbolicLink(profile, target);
                Check("profileLink", Rejected(() => Requirement()));
                Directory.Delete(profile);
            }
            Directory.CreateDirectory(profile);
            Check("missingIni", Requirement() is null && !File.Exists(ini));
            Directory.CreateDirectory(ini);
            Check("iniDirectory", Rejected(() => Requirement()) && Directory.Exists(ini));
            Directory.Delete(ini);
            if (!OperatingSystem.IsWindows())
            {
                File.CreateSymbolicLink(ini, Path.Combine(root, "absent"));
                Check("danglingIni", Rejected(() => Requirement()));
                File.Delete(ini);
            }
            const string content = "[Compatibility]\nLastVersion=158.0.1_20261019221403/20261018221403\n";
            File.WriteAllText(ini, content);
            Check("platformBuild", Requirement() == MozillaRuntimeBuild.Parse("158.0.1_20261019221403") &&
                File.ReadAllText(ini) == content);

            const string sync = "tbsync@jobisoft.de", eas = "eas4tbsync@jobisoft.de";
            var folder = Directory.CreateDirectory(Path.Combine(root, "magnolie-extensions")).FullName;
            static string Manifest(string id, string version = "\"1.0\"") =>
                "{\"browser_specific_settings\":{\"gecko\":{\"id\":\"" + id +
                "\",\"strict_min_version\":\"153.0\",\"strict_max_version\":\"158.*\"}}" +
                (version.Length == 0 ? "" : ",\"version\":" + version) + "}";
            void Write(string id, params string[] manifests) =>
                WriteBytes(id, manifests.Select(text => System.Text.Encoding.UTF8.GetBytes(text)));
            void WriteBytes(string id, IEnumerable<byte[]> manifests)
            {
                using var file = File.Create(Path.Combine(folder, id + ".xpi"));
                using var zip = new System.IO.Compression.ZipArchive(file, System.IO.Compression.ZipArchiveMode.Create);
                foreach (var bytes in manifests)
                {
                    using var output = zip.CreateEntry("manifest.json").Open();
                    output.Write(bytes);
                }
            }
            IReadOnlyList<AccountAddonCompatibility> Providers() => ManagedAccountRuntimeResolver.ProviderCompatibility(root);
            void Invalid(string name, params string[] manifests)
            {
                Write(eas, manifests);
                Check(name, Rejected(() => Providers()));
            }
            Write(sync, Manifest(sync));
            var valid = Manifest(eas);
            Write(eas, valid);
            var expected = AccountAddonCompatibility.Parse("153.0", "158.*");
            bool Valid() => Providers().SequenceEqual(new[] { expected, expected });
            Check("providers", Valid());
            var appRoot = Path.Combine(root, "app");
            var bundle = Directory.CreateDirectory(Path.Combine(appRoot, "thunderbird")).FullName;
            foreach (var part in new[] { "api.js", "background.js", "schema.json" })
                File.WriteAllText(Path.Combine(bundle, part), "{}");
            var bridgePath = Path.Combine(bundle, "manifest.json");
            void Bridge(string gecko, string? id = null) => File.WriteAllText(bridgePath,
                "{\"version\":\"1.0\",\"permissions\":[\"nativeMessaging\"],\"background\":{\"scripts\":[\"background.js\"]}," +
                "\"experiment_apis\":{\"magnolie\":{\"schema\":\"schema.json\",\"parent\":{\"script\":\"api.js\"}}}," +
                "\"browser_specific_settings\":{\"gecko\":{\"id\":\"" + (id ?? ThunderbirdBridge.ExtensionId) + "\"," + gecko + "}}}",
                new System.Text.UTF8Encoding(true));
            IReadOnlyList<AccountAddonCompatibility> Ranges() =>
                ManagedAccountRuntimeResolver.RuntimeCompatibility(root, appRoot, null);
            bool RefusedBeforeWorker()
            {
                // A cancelled epoch prevents worker creation even if the validation regresses.
                try
                {
                    ManagedAccountRuntimeUpdater.EnsureAvailableAsync(profile, root, false, CancellationToken.None,
                        new CancellationToken(true), appRoot).GetAwaiter().GetResult();
                    return false;
                }
                catch (OperationCanceledException) { return false; }
                catch (InvalidDataException) { return true; }
                catch (IOException error) when (error is not AccountRuntimeUpdatingException) { return true; }
            }
            Check("bridgeMissing", RefusedBeforeWorker());
            const string min = "\"strict_min_version\":\"156.0\"";
            const string max = ",\"strict_max_version\":";
            Bridge(min, sync);
            Check("bridgeIdentity", RefusedBeforeWorker());
            Bridge(min + max + "null");
            Check("bridgeNullMax", Rejected(() => Ranges()));
            Bridge("\"strict_max_version\":\"157.*\"");
            Check("bridgeMissingMin", Rejected(() => Ranges()));
            Bridge(min + max + "\"155.*\"");
            Check("bridgeEmpty", RefusedBeforeWorker() && Rejected(() => Ranges()));
            Bridge(min);
            Check("bridgeCompatibleControl", !RefusedBeforeWorker() && File.ReadAllText(ini) == content &&
                !Directory.Exists(Path.Combine(root, "runtime-cache")));
            var open = Ranges();
            Check("bridgeOpen", Valid() && open.Count == 3 && open[2] == AccountAddonCompatibility.Parse("156.0", null));
            Bridge(min + max + "\"157.*\"");
            var ranges = Ranges();
            Check("bridgeProfileFloor", RefusedBeforeWorker()); // compatibility.ini requires 158.0.1
            var managed = new AccountRuntimeCandidate("managed", MozillaRuntimeBuild.Parse("157.2"), AccountRuntimeSource.Managed, true);
            var installed = new AccountRuntimeCandidate("installed", MozillaRuntimeBuild.Parse("156.0"), AccountRuntimeSource.Installed, true);
            var tooOld = installed with { Build = MozillaRuntimeBuild.Parse("155.9") };
            var tooNew = installed with { Build = MozillaRuntimeBuild.Parse("158.0") };
            Check("bridgeFallback", ManagedAccountRuntimePolicy.Select([tooOld, tooNew, managed], null, ranges) == managed);
            Check("bridgePreference", ManagedAccountRuntimePolicy.Select([managed, installed], null, ranges) == installed);
            Check("bridgeNone", ManagedAccountRuntimePolicy.Select([tooOld, tooNew], null, ranges) is null);
            Check("bridgeArchive", ManagedAccountRuntimePolicy.UpdateVersion("158.0", null, managed.Build, ranges) == "157.2");
            Check("bridgeNoDownload", Rejected(() => ManagedAccountRuntimePolicy.UpdateVersion("158.0", null, tooOld.Build, ranges)));
            Bridge(min + max + "\"157.1\"");
            Check("bridgeExact", ManagedAccountRuntimePolicy.Select([managed], null, Ranges()) is null);
            Invalid("noManifest");
            Invalid("duplicateManifest", valid, valid);
            Invalid("wrongId", Manifest(sync));
            Invalid("missingVersion", Manifest(eas, ""));
            Invalid("emptyVersion", Manifest(eas, "\"\""));
            Invalid("blankVersion", Manifest(eas, "\"  \""));
            Invalid("numericVersion", Manifest(eas, "1"));
            Invalid("longVersion", Manifest(eas, "\"" + new string('v', 129) + "\""));
            Invalid("missingMinimum", valid.Replace("\"strict_min_version\":\"153.0\",", ""));
            Invalid("missingMaximum", valid.Replace(",\"strict_max_version\":\"158.*\"", ""));
            var boundary = Manifest(eas, "\"" + new string('v', 128) + "\"").PadRight(256 * 1024);
            Write(eas, boundary);
            Check("inclusiveLimits", Valid());
            Invalid("oversize", boundary + " ");
            var utf8 = System.Text.Encoding.UTF8;
            var runtime = MozillaRuntimeBuild.Parse("158.0.1").Version;
            foreach (var (provider, id, version) in new[] { ("TbSync", sync, "5.3.8.11"), ("Eas", eas, "5.3.11.2") })
            foreach (var bom in new[] { false, true })
            {
                var name = $"utf8{provider}{(bom ? "Bom" : "NoBom")}";
                var json = utf8.GetBytes(Manifest(id, $"\"{version}\""));
                byte[] bytes = bom ? [.. utf8.GetPreamble(), .. json] : json;
                var offset = bytes.AsSpan().IndexOf(utf8.GetBytes(version));
                (string Version, System.Text.Json.Nodes.JsonObject Gecko) Read()
                {
                    using var file = File.OpenRead(Path.Combine(folder, id + ".xpi"));
                    return ManagedAccountRuntimeResolver.ReadExtension(file, id);
                }
                WriteBytes(id, [bytes]);
                var actual = Read();
                Check(name + "Valid", actual.Version == version &&
                    ManagedAccountRuntimeResolver.ProviderRange(actual.Gecko) == expected && expected.Supports(runtime));
                foreach (byte bad in new byte[] { 0xFF, 0x80, 0xC3 })
                {
                    bytes[offset] = bad;
                    WriteBytes(id, [bytes]);
                    Check($"{name}Reject{bad:X2}", Rejected(() => Read()));
                }
            }
            Console.WriteLine($"runtime-inputs total={results.Count} passed={results.Count - failed} failed={failed} " +
                string.Join(" ", results));
            TestAssert.That(failed == 0, "Runtime input validation failed: " + string.Join(" ", results));
        }
        finally { Directory.Delete(root, true); }
    }
}
