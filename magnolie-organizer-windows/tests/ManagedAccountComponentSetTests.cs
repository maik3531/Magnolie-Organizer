using SetupStep = MagnolieOrganizer.Windows.ManagedInternetAccounts.SetupStep;
using System.IO.Compression;
using System.Text.Json.Nodes;
using System.Security.Cryptography;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class ManagedAccountComponentSetTests
{
    private static void Addon(string path, string id, string version, string? minimum = null, string? maximum = null,
        Action<JsonObject>? configure = null)
    {
        using var file = new FileStream(path, FileMode.Create, FileAccess.Write, FileShare.None);
        using var archive = new ZipArchive(file, ZipArchiveMode.Create);
        using var writer = new StreamWriter(archive.CreateEntry("manifest.json").Open());
        var gecko = new JsonObject { ["id"] = id };
        if (minimum is not null) gecko["strict_min_version"] = minimum;
        if (maximum is not null) gecko["strict_max_version"] = maximum;
        configure?.Invoke(gecko);
        writer.Write(new JsonObject { ["version"] = version,
            ["browser_specific_settings"] = new JsonObject { ["gecko"] = gecko } }.ToJsonString());
    }

    private static string Hash(string path) => Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(path)));

    private static bool Case(string invalid, int? locked = null, bool missingFirst = false)
    {
        var root = Path.Combine(Path.GetTempPath(), "magnolie-272-" + Guid.NewGuid().ToString("N"));
        var runtime = Path.Combine(root, "runtime");
        var bundled = Path.Combine(runtime, "magnolie-extensions");
        var profile = Path.Combine(root, "profile");
        var bridge = Path.Combine(root, "bridge.xpi");
        string[] ids = ["tbsync@jobisoft.de", "eas4tbsync@jobisoft.de", ThunderbirdBridge.ExtensionId];
        string[] sources = [Path.Combine(bundled, ids[0] + ".xpi"), Path.Combine(bundled, ids[1] + ".xpi"), bridge];
        string[] destinations = ids.Select(id => Path.Combine(profile, "extensions", id + ".xpi")).ToArray();
        try
        {
            Directory.CreateDirectory(bundled);
            File.WriteAllText(Path.Combine(runtime, "thunderbird.exe"), "fixture");
            File.WriteAllText(Path.Combine(runtime, "runtime.json"), "fixture");
            for (int i = 0; i < ids.Length; i++) Addon(sources[i], ids[i], "1.0");
            if (invalid == "freshGate")
            {
                var gate = Path.Combine(root, ".magnolie-PROFILE.start.lock");
                File.WriteAllText(gate, "reservation metadata");
                var independent = Path.Combine(root, "independent");
                using (File.Open(gate, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
                {
                    foreach (var candidate in new[] { profile, Path.Combine(root, "ProFile") + Path.DirectorySeparatorChar })
                    {
                        try { ManagedInternetAccounts.PrepareProfile(candidate, runtime, bridge, "de"); return false; }
                        catch (IOException) { }
                    }
                    if (Directory.Exists(profile) || Directory.Exists(Path.Combine(root, "ProFile"))) return false;
                    ManagedInternetAccounts.PrepareProfile(independent, runtime, bridge, "de");
                }
                if (!File.Exists(Path.Combine(independent, "magnolie-managed.json"))) return false;
                ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de");
                return destinations.Select(Hash).SequenceEqual(sources.Select(Hash))
                    && File.ReadAllText(gate) == "reservation metadata";
            }
            ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de");
            var account = Path.Combine(profile, "keep-account-data");
            File.WriteAllText(account, "SYNTHETIC ACCOUNT DATA");
            var marker = Path.Combine(profile, "magnolie-managed.json");
            var prefs = Path.Combine(profile, "user.js");
            var oldHashes = destinations.Select(Hash).ToArray();
            var oldStamps = destinations.Select(File.GetLastWriteTimeUtc).ToArray();
            var oldMarker = Hash(marker);
            var oldPrefs = Hash(prefs);

            for (int i = 0; i < ids.Length; i++) Addon(sources[i], ids[i], "2.0");
            if (invalid is "prefsFailure" or "prefsMissing" or "prefsShared")
            {
                void Prepare() => ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "fr");
                var cache = Path.Combine(profile, "extensions.json");
                File.WriteAllText(cache, new JsonObject { ["addons"] = new JsonArray(
                    new JsonObject { ["id"] = ids[1], ["version"] = "1.0" }) }.ToJsonString());
                // Second extension needs only a cache-invalidating timestamp.
                File.Copy(sources[1], destinations[1], true);
                if (invalid == "prefsShared") File.Copy(sources[0], destinations[0], true);
                if (invalid == "prefsMissing") File.Delete(destinations[0]);
                File.WriteAllText(marker, "{\"schema\":1,\"keep\":true}");
                var watched = destinations.Concat(new[] { marker, cache, account }).ToArray();
                foreach (var path in watched.Where(File.Exists))
                    File.SetLastWriteTimeUtc(path, DateTime.UtcNow.AddDays(-3));
                static (string?, DateTime) Snapshot(string path) => File.Exists(path)
                    ? (Hash(path), File.GetLastWriteTimeUtc(path)) : (null, DateTime.MinValue);
                var before = watched.Select(Snapshot).ToArray();
                var prefsBefore = Snapshot(prefs);
                bool blocked = false;
                // A Windows reader denies replacement. Unix permits rename over
                // open files, so use a nonempty directory as the obstruction.
                var sentinel = Path.Combine(prefs, "keep");
                if (!OperatingSystem.IsWindows())
                {
                    File.Delete(prefs);
                    Directory.CreateDirectory(prefs);
                    File.WriteAllText(sentinel, "keep");
                }
                using var shared = invalid == "prefsShared" ? File.OpenRead(destinations[0]) : null;
                using (OperatingSystem.IsWindows() ? File.OpenRead(prefs) : null)
                {
                    try { Prepare(); }
                    catch (Exception e) when (e is IOException or UnauthorizedAccessException)
                    {
                        // Do not mistake a failed undo for the original publication error.
                        blocked = e.InnerException is not AggregateException;
                    }
                }
                var after = watched.Select(Snapshot).ToArray();
                var changedMask = string.Concat(after.Select((value, i) => value == before[i] ? "0" : "1"));
                bool preserved = after.SequenceEqual(before);
                bool prefsSafe = OperatingSystem.IsWindows() ? Snapshot(prefs) == prefsBefore
                    : File.ReadAllText(sentinel) == "keep";
                if (!OperatingSystem.IsWindows()) Directory.Delete(prefs, true);
                Prepare();
                var retried = destinations.Select(Hash).SequenceEqual(sources.Select(Hash))
                    && File.GetLastWriteTimeUtc(destinations[1]) > before[1].Item2
                    && watched.Skip(3).Select(Snapshot).SequenceEqual(before.Skip(3)) && Hash(prefs) != oldPrefs;
                Console.WriteLine($"272 {invalid}: blocked={blocked}, preserved={preserved}, prefs={prefsSafe}, retry={retried}, changed={changedMask}");
                return blocked && preserved && prefsSafe && retried;
            }
            if (invalid is "gate" or "helper")
            {
                var gate = Path.Combine(root, ".magnolie-PROFILE.start.lock");
                File.WriteAllText(gate, "reservation metadata");
                var parentLock = Path.Combine(profile, "parent.lock");
                void Prepare() => ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "fr");
                var watched = destinations.Concat(new[] { marker, prefs, account }).ToArray();
                foreach (var path in watched) File.SetLastWriteTimeUtc(path, DateTime.UtcNow.AddDays(-2));
                static (string, DateTime) Snapshot(string path) => (Hash(path), File.GetLastWriteTimeUtc(path));
                var before = watched.Select(Snapshot).ToArray();
                if (ManagedInternetAccounts.ProfileIsLocked(profile) || File.Exists(parentLock)) return false;
                var helper = invalid == "helper";
                if (helper) File.WriteAllText(parentLock, "helper metadata");
                bool blocked = false;
                using (File.Open(helper ? parentLock : gate, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
                {
                    try { Prepare(); }
                    catch (IOException) { blocked = true; }
                }
                var preserved = watched.Select(Snapshot).SequenceEqual(before);
                Prepare();
                return blocked && preserved && destinations.Select(Hash).SequenceEqual(sources.Select(Hash))
                    && Hash(prefs) != oldPrefs && Snapshot(account) == before[^1]
                    && (helper ? File.ReadAllText(parentLock) == "helper metadata" : !File.Exists(parentLock))
                    && File.ReadAllText(gate) == "reservation metadata";
            }
            if (locked is int index)
            {
                void Prepare() => ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "fr");
                var watched = destinations.Concat(new[] { marker, prefs, account }).ToArray();
                foreach (var path in watched) File.SetLastWriteTimeUtc(path, DateTime.UtcNow.AddDays(-2));
                if (missingFirst) File.Delete(destinations[0]);
                static (string?, DateTime) Snapshot(string path) => File.Exists(path)
                    ? (Hash(path), File.GetLastWriteTimeUtc(path)) : (null, DateTime.MinValue);
                var before = watched.Select(Snapshot).ToArray();
                // Unix sharing is advisory; use an exclusive holder for the host simulation.
                var share = OperatingSystem.IsWindows() ? FileShare.Read : FileShare.None;
                bool blocked = false;
                using (File.Open(destinations[index], FileMode.Open, FileAccess.Read, share))
                {
                    try { Prepare(); }
                    catch (IOException) { blocked = true; }
                }
                var after = watched.Select(Snapshot).ToArray();
                var preserved = after.SequenceEqual(before);
                var changedMask = string.Concat(after.Select((value, i) => value == before[i] ? "0" : "1"));
                Prepare();
                var retried = destinations.Select(Hash).SequenceEqual(sources.Select(Hash))
                    && Snapshot(account) == before[^1] && Hash(marker) == oldMarker && Hash(prefs) != oldPrefs;

                // The same target now matches and must not require write access.
                var current = Snapshot(destinations[index]);
                var other = (index + 1) % ids.Length;
                Addon(sources[other], ids[other], "3.0");
                using (File.Open(destinations[index], FileMode.Open, FileAccess.Read, FileShare.Read))
                    Prepare();
                var shared = Snapshot(destinations[index]) == current
                    && destinations.Select(Hash).SequenceEqual(sources.Select(Hash)) && Snapshot(account) == before[^1];
                Console.WriteLine($"272 LOCK {index}: missingFirst={missingFirst}, blocked={blocked}, preserved={preserved}, retried={retried}, shared={shared}, changed={changedMask}");
                return blocked && preserved && retried && shared;
            }
            if (invalid == "provider") Addon(sources[1], "wrong@example.invalid", "2.0");
            if (invalid == "bridge") Addon(sources[2], "wrong@example.invalid", "2.0");
            if (invalid == "version") Addon(bridge, ids[2], "");
            if (invalid == "duplicate")
            {
                using var archive = ZipFile.Open(bridge, ZipArchiveMode.Update);
                using var writer = new StreamWriter(archive.CreateEntry("manifest.json").Open());
                writer.Write("{}");
            }
            var fresh = Path.Combine(root, "fresh");
            bool freshRejected = false;
            if (invalid != "none")
            {
                try { ManagedInternetAccounts.PrepareProfile(fresh, runtime, bridge, "de"); }
                catch (InvalidDataException) { freshRejected = true; }
            }
            File.SetLastWriteTimeUtc(marker, DateTime.UtcNow.AddDays(-1));
            var markerStamp = File.GetLastWriteTimeUtc(marker);
            bool rejected = false;
            try { ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de"); }
            catch (InvalidDataException ex) when (ex.Message == (invalid == "duplicate"
                ? "Expected exactly one account extension manifest." : "Unexpected account extension identity.")) { rejected = true; }
            var changed = destinations.Select((d, i) => Hash(d) != oldHashes[i]).ToArray();
            var stampChanged = destinations.Select((d, i) => File.GetLastWriteTimeUtc(d) != oldStamps[i]).ToArray();
            var accountPreserved = File.ReadAllText(account) == "SYNTHETIC ACCOUNT DATA" && Hash(marker) == oldMarker && Hash(prefs) == oldPrefs;
            bool valid;
            if (invalid == "none")
            {
                valid = !rejected && accountPreserved && destinations.Select(Hash).SequenceEqual(sources.Select(Hash)) && changed.All(x => x);
                var stamps = destinations.Select(File.GetLastWriteTimeUtc).ToArray();
                ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de");
                valid &= destinations.Select(File.GetLastWriteTimeUtc).SequenceEqual(stamps) && destinations.Select(Hash).SequenceEqual(sources.Select(Hash));
            }
            else
            {
                valid = rejected && accountPreserved && changed.All(x => !x) && stampChanged.All(x => !x)
                    && File.GetLastWriteTimeUtc(marker) == markerStamp && freshRejected && !Directory.Exists(fresh);
            }
            Console.WriteLine($"272 CASE {invalid}: rejected={rejected}, changed={string.Join(",", changed)}, stampChanged={string.Join(",", stampChanged)}, accountPreserved={accountPreserved}, expected={valid}");
            return valid;
        }
        finally { if (Directory.Exists(root)) Directory.Delete(root, true); }
    }

    private sealed class SourceFailure : IOException { }

    private sealed class InterruptedSource(byte[] bytes, int stop) : MemoryStream(bytes)
    {
        private int resets;
        public override long Position
        {
            get => base.Position;
            set
            {
                if (value == 0 && ++resets == 2 && stop < 0) throw new SourceFailure();
                base.Position = value;
            }
        }

        public override int Read(byte[] buffer, int offset, int count)
        {
            if (resets < 2) return base.Read(buffer, offset, count);
            if (Position >= stop) throw new SourceFailure();
            return base.Read(buffer, offset, Math.Min(count, stop - (int)Position));
        }

        // Keep the predecessor's CopyTo on the same faulting read path.
        public override void CopyTo(Stream destination, int bufferSize)
        {
            var buffer = new byte[bufferSize];
            int count;
            while ((count = Read(buffer, 0, buffer.Length)) != 0)
                destination.Write(buffer, 0, count);
        }
    }

    private static bool Interrupted(int stop, bool fresh = false, bool foreign = false, bool late = false)
    {
        const System.Reflection.BindingFlags members = System.Reflection.BindingFlags.Instance |
            System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Public;
        var type = typeof(ManagedInternetAccounts).GetNestedType("ExtensionTarget",
            System.Reflection.BindingFlags.NonPublic)!;
        var root = Directory.CreateTempSubdirectory("magnolie-272-");
        var path = Path.Combine(root.FullName, "probe.xpi");
        byte[] before = [9, 8, 7, 6, 5], after = [1, 2, 3, 4], other = [4, 3];
        try
        {
            var stamp = DateTime.UnixEpoch;
            if (!fresh)
            {
                File.WriteAllBytes(path, before);
                File.SetLastWriteTimeUtc(path, DateTime.UtcNow.AddDays(-2));
                stamp = File.GetLastWriteTimeUtc(path);
            }
            using var source = new InterruptedSource(after, stop);
            var rejected = false;
            using (var target = (IDisposable)Activator.CreateInstance(type, members, null,
                new object[] { root.FullName, "probe", source, "1" }, null)!)
            {
                void Call(string method, params object[] args) =>
                    type.GetMethod(method, members)!.Invoke(target, args);
                Call("Reserve", new Dictionary<string, string>());
                try { Call("Stage"); return false; }
                catch (System.Reflection.TargetInvocationException e) when (e.InnerException is SourceFailure) { }
                var held = (FileStream)type.GetField("file", members)!.GetValue(target)!;
                held.Flush();
                held.Position = 0;
                var prefix = new byte[(int)held.Length];
                held.ReadExactly(prefix);
                if (!prefix.SequenceEqual(after.Take(Math.Max(0, stop)))) return false;
                if (foreign)
                {
                    if (late) Call("ValidateUndo");
                    var written = File.GetLastWriteTimeUtc(held.SafeFileHandle);
                    held.Position = 0;
                    held.Write(other);
                    held.Flush();
                    File.SetLastWriteTimeUtc(held.SafeFileHandle, written);
                }
                try { if (!late) Call("ValidateUndo"); Call("Undo"); }
                catch (System.Reflection.TargetInvocationException e) when (foreign && e.InnerException is IOException)
                { rejected = true; }
            }
            if (foreign) return rejected && File.ReadAllBytes(path).SequenceEqual(other);
            return fresh ? !File.Exists(path) :
                File.ReadAllBytes(path).SequenceEqual(before) && File.GetLastWriteTimeUtc(path) == stamp;
        }
        finally { root.Delete(true); }
    }

    internal static void RunRanges()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-272-range-");
        try
        {
            var runtime = Path.Combine(root.FullName, "runtime");
            var bundled = Directory.CreateDirectory(Path.Combine(runtime, "magnolie-extensions")).FullName;
            File.WriteAllText(Path.Combine(runtime, "thunderbird.exe"), "fixture");
            File.WriteAllText(Path.Combine(runtime, "runtime.json"), "{}");
            var profile = Path.Combine(root.FullName, "owned");
            var fresh = Path.Combine(root.FullName, "fresh");
            var bridge = Path.Combine(root.FullName, "bridge.xpi");
            const string sync = "tbsync@jobisoft.de", eas = "eas4tbsync@jobisoft.de";
            var syncPath = Path.Combine(bundled, sync + ".xpi");
            var easPath = Path.Combine(bundled, eas + ".xpi");
            var build = new Version(158, 0, 1, 0);
            void Prepare(string target, string language) =>
                ManagedInternetAccounts.PrepareProfileForBuild(target, runtime, bridge, language, build);
            void Compatible(string version)
            {
                Addon(syncPath, sync, version, "153.0", "158.*");
                Addon(easPath, eas, version, "158.0.1", "158.0.1");
            }
            Compatible("1.0");
            Addon(bridge, ThunderbirdBridge.ExtensionId, "1.0", "140.0");
            Prepare(profile, "de");
            var keep = Path.Combine(profile, "keep");
            File.WriteAllText(keep, "synthetic");
            var watched = new[] { sync, eas, ThunderbirdBridge.ExtensionId }
                .Select(id => Path.Combine(profile, "extensions", id + ".xpi"))
                .Concat(new[] { Path.Combine(profile, "magnolie-managed.json"), Path.Combine(profile, "user.js"), keep }).ToArray();
            foreach (var path in watched) File.SetLastWriteTimeUtc(path, DateTime.UtcNow.AddDays(-2));
            static (string, DateTime) Snapshot(string path) => (Hash(path), File.GetLastWriteTimeUtc(path));
            var before = watched.Select(Snapshot).ToArray();
            Addon(bridge, ThunderbirdBridge.ExtensionId, "2.0", "140.0");
            foreach (var change in new[] { "sync", "eas", "both", "minimum", "missing", "malformed" })
            {
                Compatible("2.0");
                var selected = ManagedAccountRuntimeResolver.ProviderCompatibility(runtime);
                TestAssert.That(selected.Count == 2 && selected.All(range => range.Supports(build)),
                    "Invalid initial provider selection: " + change);
                // Replace the packaged contents after selection, keeping ID and add-on version.
                if (change is "sync" or "both") Addon(syncPath, sync, "2.0", "153.0", "157.*");
                if (change is "eas" or "both") Addon(easPath, eas, "2.0", "153.0", "157.*");
                if (change == "minimum") Addon(syncPath, sync, "2.0", "158.0.2", "*");
                if (change == "missing") Addon(easPath, eas, "2.0", "153.0");
                if (change == "malformed") Addon(syncPath, sync, "2.0", "153.0", "158.*.*");
                TestAssert.Throws<InvalidDataException>(() => Prepare(fresh, "fr"), "Fresh profile accepted " + change);
                TestAssert.Throws<InvalidDataException>(() => Prepare(profile, "fr"), "Owned profile accepted " + change);
                TestAssert.That(!Directory.Exists(fresh) && watched.Select(Snapshot).SequenceEqual(before),
                    "Provider rejection modified the profile: " + change);
            }
            Compatible("2.0");
            Prepare(profile, "fr");
            TestAssert.That(watched.Take(3).Select(Hash).SequenceEqual(new[] { syncPath, easPath, bridge }.Select(Hash)) &&
                Snapshot(keep) == before[^1], "Compatible retry did not stage the expected component set.");
            Console.WriteLine("272 RANGES fresh=6 owned=6 unchanged=true compatibleRetry=true");
        }
        finally { root.Delete(true); }
        RunBridgeRanges();
    }

    internal static void RunBridgeRanges()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-272-bridge-");
        try
        {
            var runtime = Path.Combine(root.FullName, "runtime");
            var bundled = Directory.CreateDirectory(Path.Combine(runtime, "magnolie-extensions")).FullName;
            File.WriteAllText(Path.Combine(runtime, "thunderbird.exe"), "fixture");
            File.WriteAllText(Path.Combine(runtime, "runtime.json"), "{}");
            var owned = Path.Combine(root.FullName, "owned");
            var fresh = Path.Combine(root.FullName, "fresh");
            var bridge = Path.Combine(root.FullName, "bridge.xpi");
            var build = new Version(158, 0, 1, 0);
            string[] ids = ["tbsync@jobisoft.de", "eas4tbsync@jobisoft.de", ThunderbirdBridge.ExtensionId];
            string[] sources = [Path.Combine(bundled, ids[0] + ".xpi"), Path.Combine(bundled, ids[1] + ".xpi"), bridge];
            void Prepare(string target, string language) =>
                ManagedInternetAccounts.PrepareProfileForBuild(target, runtime, bridge, language, build);
            void Providers(string version)
            {
                Addon(sources[0], ids[0], version, "153.0", "158.*");
                Addon(sources[1], ids[1], version, "158.0.1", "158.0.1");
                var ranges = ManagedAccountRuntimeResolver.ProviderCompatibility(runtime);
                TestAssert.That(ranges.Count == 2 && ranges.All(range => range.Supports(build)),
                    "Bridge test requires two compatible providers.");
            }
            Providers("1.0");
            Addon(bridge, ids[2], "1.2.8", "140.0");
            Prepare(owned, "de");
            var keep = Path.Combine(owned, "keep");
            var marker = Path.Combine(owned, "magnolie-managed.json");
            var cache = Path.Combine(owned, "extensions.json");
            var prefs = Path.Combine(owned, "user.js");
            File.WriteAllText(keep, "synthetic");
            File.WriteAllText(cache, "{\"addons\":[]}");
            foreach (var file in Directory.GetFiles(owned, "*", SearchOption.AllDirectories))
                File.SetLastWriteTimeUtc(file, DateTime.UtcNow.AddDays(-2));
            static (string, DateTime) FileState(string path) => (Hash(path), File.GetLastWriteTimeUtc(path));
            var preserved = new[] { marker, cache, keep };
            var original = preserved.Select(FileState).ToArray();
            var oldPrefs = Hash(prefs);
            (string, string, DateTime)[] Snapshot() =>
                Directory.GetFileSystemEntries(owned, "*", SearchOption.AllDirectories).Append(owned)
                    .OrderBy(path => path, StringComparer.Ordinal)
                    .Select(path => Directory.Exists(path) ? (path, "", Directory.GetLastWriteTimeUtc(path)) :
                        (path, Hash(path), File.GetLastWriteTimeUtc(path))).ToArray();
            var before = Snapshot();
            Providers("2.0");
            const string min = "strict_min_version", max = "strict_max_version";
            (string Name, Action<JsonObject> Change)[] invalid =
            [
                ("floor", g => g[min] = "159.0"),
                ("ceiling", g => g[max] = "158.0.0"),
                ("wild", g => g[max] = "157.*"),
                ("nul-wild", g => g[max] = "158\0.*"),
                ("number-min", g => g[min] = 140),
                ("null-max", g => g[max] = null),
                ("missing-min", g => g.Remove(min)),
                ("null-min", g => g[min] = null),
                ("blank-min", g => g[min] = " "),
                ("empty-min", g => g[min] = ""),
                ("nul-min", g => g[min] = "140.0\0"),
                ("wild-min", g => g[min] = "*"),
                ("number-max", g => g[max] = 159),
                ("empty-max", g => g[max] = ""),
                ("nul-max", g => g[max] = "158.0.1\0"),
                ("malformed-max", g => g[max] = "158.*.*")
            ];
            foreach (var (name, change) in invalid)
            {
                Addon(bridge, ids[2], "1.2.9", "140.0", configure: change);
                TestAssert.Throws<InvalidDataException>(() => Prepare(fresh, "fr"), "Fresh bridge accepted " + name);
                TestAssert.Throws<InvalidDataException>(() => Prepare(owned, "fr"), "Owned bridge accepted " + name);
                TestAssert.That(!Path.Exists(fresh) && Snapshot().SequenceEqual(before),
                    "Bridge rejection modified profile bytes, entries or timestamps: " + name);
            }

            (string Minimum, string? Maximum)[] valid =
            [
                ("140.0", null), ("140.0", "*"), ("140.0", "158.*"), ("140.0", "158.0.*"),
                ("158.0.1", "158.0.1")
            ];
            for (int i = 0; i < valid.Length; i++)
            {
                // First successful retry uses the very same paths, providers and bridge version.
                Addon(bridge, ids[2], "1.2.9", valid[i].Minimum, valid[i].Maximum);
                var empty = i == 0 ? fresh : fresh + i;
                foreach (var target in new[] { empty, owned })
                {
                    Prepare(target, "fr");
                    TestAssert.That(ids.Select(id => Hash(Path.Combine(target, "extensions", id + ".xpi")))
                        .SequenceEqual(sources.Select(Hash)) && File.Exists(Path.Combine(target, "magnolie-managed.json")) &&
                        Hash(Path.Combine(target, "user.js")) != oldPrefs, "Compatible bridge was not staged: " + i);
                }
                TestAssert.That(preserved.Select(FileState).SequenceEqual(original), "Retry changed retained profile data.");
            }
            Console.WriteLine($"272 BRIDGE-RANGES fresh={invalid.Length} owned={invalid.Length} validFresh={valid.Length} validOwned={valid.Length} unchanged=true compatibleRetry=true");
        }
        finally { root.Delete(true); }
    }

    private static string SetupRoot(Guid id) => Path.Combine(Path.GetTempPath(), "magnolie-272-setup-" + id.ToString("N"));

    internal static int InterruptNative(string name)
    {
        if (!OperatingSystem.IsWindows() || Environment.GetEnvironmentVariable("RUNNER_ENVIRONMENT") != "github-hosted")
            throw new InvalidOperationException();
        var step = Enum.Parse<SetupStep>(name);
        if (!Enum.IsDefined(step) || step.ToString() != name) throw new InvalidDataException();
        var root = Path.Combine(Environment.GetEnvironmentVariable("RUNNER_TEMP")!, "native272");
        var profile = Path.Combine(root, name, "fresh-272");
        if (Path.Exists(profile)) throw new InvalidDataException("Profile already exists.");
        var runtime = Path.Combine(root, "runtime");
        var selected = ManagedAccountRuntimeResolver.SelectExisting(profile, runtime, [], [])
            ?? throw new InvalidDataException("No compatible managed runtime.");
        var bridge = ThunderbirdBridge.InstallHost(managed: true, Path.Combine(root, "host", "Magnolie Organizer.exe"));
        ManagedInternetAccounts.PrepareIsolatedProfile(profile, runtime, bridge,
            System.Globalization.CultureInfo.CurrentUICulture.Name, selected.Build.Version,
            current => { if (current == step) Environment.Exit(72); });
        return 1;
    }

    internal static int InterruptSetup(string id, string step)
    {
        var root = SetupRoot(Guid.ParseExact(id, "N"));
        var at = Enum.Parse<SetupStep>(step);
        ManagedInternetAccounts.PrepareIsolatedProfile(Path.Combine(root, "profile"), Path.Combine(root, "runtime"),
            Path.Combine(root, "bridge.xpi"), "de", new Version(158, 0, 1, 0),
            current => { if (current == at) Environment.Exit(72); }); // No exception unwinding or finally.
        return 1;
    }

    private static void StopChild(Guid id, SetupStep step)
    {
        var start = new System.Diagnostics.ProcessStartInfo(Environment.ProcessPath!) { UseShellExecute = false };
        if (string.Equals(Path.GetFileNameWithoutExtension(start.FileName), "dotnet", StringComparison.OrdinalIgnoreCase))
            start.ArgumentList.Add(typeof(ManagedAccountComponentSetTests).Assembly.Location);
        start.ArgumentList.Add("--managed-setup-interrupt");
        start.ArgumentList.Add(id.ToString("N"));
        start.ArgumentList.Add(step.ToString());
        using var child = System.Diagnostics.Process.Start(start) ?? throw new IOException("Missing setup probe.");
        if (!child.WaitForExit(30000))
        {
            child.Kill(entireProcessTree: true);
            child.WaitForExit();
            throw new TimeoutException(step.ToString());
        }
        TestAssert.That(child.ExitCode == 72, $"Setup did not stop at {step}: {child.ExitCode}");
    }

    private static void FirstSetup()
    {
        var id = Guid.NewGuid();
        var root = SetupRoot(id);
        var runtime = Path.Combine(root, "runtime");
        var profile = Path.Combine(root, "profile");
        var marker = Path.Combine(profile, "magnolie-managed.json");
        var prefs = Path.Combine(profile, "user.js");
        var bundled = Path.Combine(runtime, "magnolie-extensions");
        string[] ids = ["tbsync@jobisoft.de", "eas4tbsync@jobisoft.de", ThunderbirdBridge.ExtensionId];
        string[] sources = [Path.Combine(bundled, ids[0] + ".xpi"), Path.Combine(bundled, ids[1] + ".xpi"),
            Path.Combine(root, "bridge.xpi")];
        var targets = ids.Select(name => Path.Combine(profile, "extensions", name + ".xpi")).ToArray();
        void Retry() => ManagedInternetAccounts.PrepareProfileForBuild(profile, runtime, sources[2], "de", new Version(158, 0, 1, 0));
        void Ready() => TestAssert.That(JsonNode.Parse(File.ReadAllText(marker))?["schema"]?.GetValue<int>() == 1 &&
            File.ReadAllText(prefs).Contains("extensions.magnolie.managed") &&
            targets.Select(Hash).SequenceEqual(sources.Select(Hash)), "Incomplete first setup.");
        static string[] Snapshot(string directory) => Directory.EnumerateFileSystemEntries(directory, "*", SearchOption.AllDirectories)
            .Order().Select(p => Directory.Exists(p) ? p : p + ":" + File.GetLastWriteTimeUtc(p).Ticks + ":" + Hash(p)).ToArray();
        string[] Debris() => Directory.GetDirectories(root, ".magnolie-init-*").Order().SelectMany(d => Snapshot(d).Prepend(d)).ToArray();
        try
        {
            Directory.CreateDirectory(bundled);
            File.WriteAllText(Path.Combine(runtime, "thunderbird.exe"), "fixture");
            File.WriteAllText(Path.Combine(runtime, "runtime.json"), "{}");
            for (int i = 0; i < ids.Length; i++) Addon(sources[i], ids[i], "1.0", "140.0", "158.*");
            foreach (var step in Enum.GetValues<SetupStep>())
            {
                StopChild(id, step);
                var published = step == SetupStep.ProfilePublished;
                TestAssert.That(Path.Exists(profile) == published, "Partial profile exposed at " + step);
                if (published) Ready();
                var abandoned = Debris();
                Retry();
                Ready();
                var account = Path.Combine(profile, "prefs.js");
                var extra = Path.Combine(profile, "extensions", "unrelated.xpi");
                File.WriteAllText(account, "synthetic account");
                File.WriteAllText(extra, "unchanged");
                var keep = targets.Concat(new[] { account, extra, marker }).ToArray();
                var before = keep.Select(p => (Hash(p), File.GetLastWriteTimeUtc(p))).ToArray();
                Retry();
                Ready();
                TestAssert.That(keep.Select(p => (Hash(p), File.GetLastWriteTimeUtc(p))).SequenceEqual(before) &&
                    Debris().SequenceEqual(abandoned), "Retry changed retained files at " + step);
                Console.WriteLine($"272 SETUP {step} published={published} retries=2 preserved=true");
                Directory.Delete(profile, true);
            }

            // Even a previously used start lock and a complete temporary marker prove nothing.
            Directory.CreateDirectory(profile);
            void Refuse()
            {
                var before = Snapshot(profile);
                TestAssert.Throws<InvalidDataException>(Retry, "Adopted a foreign profile.");
                TestAssert.That(Snapshot(profile).SequenceEqual(before), "Foreign profile changed.");
            }
            Refuse();
            File.WriteAllText(Path.Combine(profile, ".magnolie-managed.json." + Guid.NewGuid().ToString("N") + ".tmp"), "{\"schema\":1}");
            Refuse();
            File.WriteAllText(Path.Combine(profile, "prefs.js"), "foreign account");
            Directory.CreateDirectory(Path.GetDirectoryName(targets[0])!);
            File.WriteAllText(targets[0], "foreign extension");
            Refuse();
            File.WriteAllText(marker, "{\"schema\":2}");
            Refuse();
            File.Delete(marker);
            var realMarker = Path.Combine(root, "other-marker");
            File.WriteAllText(realMarker, "{\"schema\":1}");
            if (!OperatingSystem.IsWindows())
            {
                File.CreateSymbolicLink(marker, realMarker);
                Refuse();
                File.Delete(marker);
                Console.WriteLine("272 SETUP linked marker refused");
            }
            Directory.Delete(profile, true);
            Directory.CreateDirectory(profile);
            File.Copy(realMarker, marker);
            File.WriteAllText(Path.Combine(profile, "prefs.js"), "legacy account");
            Retry();
            Ready();
            TestAssert.That(Hash(marker) == Hash(realMarker) &&
                File.ReadAllText(Path.Combine(profile, "prefs.js")) == "legacy account", "Legacy profile altered.");
            Console.WriteLine("272 SETUP legacy schema 1 resumed");
            Directory.Delete(profile, true);

            void Attempt(Action<SetupStep> action) =>
                ManagedInternetAccounts.PrepareIsolatedProfile(profile, runtime, sources[2], "de", null, action);
            TestAssert.Throws<IOException>(() => Attempt(step =>
            {
                if (step == SetupStep.MarkerPublished) Directory.CreateDirectory(profile);
            }), "Replaced a competing empty profile.");
            TestAssert.That(!Directory.EnumerateFileSystemEntries(profile).Any(), "Competing directory changed.");
            Refuse();
            Directory.Delete(profile);
            void Changed<T>(SetupStep when, string relative, string data) where T : Exception
            {
                var prior = Directory.GetDirectories(root);
                string? changed = null;
                TestAssert.Throws<T>(() => Attempt(step =>
                {
                    if (step != when) return;
                    var stage = Directory.GetDirectories(root).Except(prior).Single();
                    changed = Path.Combine(stage, relative);
                    File.WriteAllText(changed, data);
                }), "Changed setup accepted: " + relative);
                TestAssert.That(!Path.Exists(profile) && changed is not null && File.ReadAllText(changed) == data,
                    "Unverified setup published or changed: " + relative);
            }
            Changed<IOException>(SetupStep.PreferencesFlushed, "user.js", "competing preferences");
            Changed<IOException>(SetupStep.MarkerFlushed, "magnolie-managed.json", "competing marker");
            Changed<InvalidDataException>(SetupStep.MarkerPublished, "magnolie-managed.json", "{\"schema\":1}");
            Changed<InvalidDataException>(SetupStep.MarkerPublished, "prefs.js", "foreign account");
            Changed<InvalidDataException>(SetupStep.MarkerPublished, Path.Combine("extensions", ids[0] + ".xpi"), "changed");
            Changed<InvalidDataException>(SetupStep.MarkerPublished, "user.js", "changed");
            Retry();
            Ready();
            Console.WriteLine("272 SETUP foreign=preserved collision=refused changedSetup=6/6 retry=ready");
        }
        finally { if (Directory.Exists(root)) Directory.Delete(root, true); }
    }

    internal static void Run()
    {
        FirstSetup();
        RunRanges();
        var results = new[] { Case("provider"), Case("bridge"), Case("none"), Case("duplicate"), Case("version") };
        var restored = Case("prefsFailure");
        var shared = Case("prefsShared");
        var removed = !OperatingSystem.IsWindows() || Case("prefsMissing");
        TestAssert.That(restored && shared && removed, "Failed preferences commit left staged account extensions.");
        var gates = new[] { Case("freshGate"), Case("gate"), Case("helper") };
        Console.WriteLine($"272 GATE fresh={gates[0]}, existing={gates[1]}, helper={gates[2]}");
        TestAssert.That(gates.All(x => x), "Profile reservation, isolation or release failed.");
        var locks = new[] { Case("lock", 0), Case("lock", 1), Case("lock", 2), Case("lock", 2, missingFirst: true) };
        TestAssert.That(locks.All(x => x), "XPI sharing conflict changed the profile, or retry/shared read failed.");
        TestAssert.That(results.All(x => x), "Invalid component set modified an existing profile, or valid set/retry failed.");
        var empty = Interrupted(0);
        var partial = Interrupted(2);
        var full = Interrupted(4);
        var foreign = Interrupted(2, foreign: true);
        var late = Interrupted(2, foreign: true, late: true);
        bool? created = OperatingSystem.IsWindows() ? Interrupted(-1, fresh: true) : null;
        bool? newPartial = OperatingSystem.IsWindows() ? Interrupted(2, fresh: true) : null;
        Console.WriteLine($"272 STAGE empty={empty}, partial={partial}, full={full}, foreign={foreign}, late={late}, " +
            $"created={created?.ToString() ?? "skip"}, newPartial={newPartial?.ToString() ?? "skip"}");
        TestAssert.That(empty && partial && full && foreign && late && created != false && newPartial != false,
            "Interrupted account extension staging lost rollback evidence.");
    }
}
