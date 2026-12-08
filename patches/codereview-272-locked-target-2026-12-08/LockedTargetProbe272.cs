using System.IO.Compression;
using System.Text.Json.Nodes;
using System.Security.Cryptography;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;
internal static class LockedTargetProbe272
{
    private static void Addon(string path, string id, string version)
    {
        using var file = new FileStream(path, FileMode.Create, FileAccess.Write, FileShare.None);
        using var archive = new ZipArchive(file, ZipArchiveMode.Create);
        using var writer = new StreamWriter(archive.CreateEntry("manifest.json").Open());
        writer.Write(new JsonObject { ["version"] = version,
            ["browser_specific_settings"] = new JsonObject { ["gecko"] = new JsonObject { ["id"] = id } } }.ToJsonString());
    }
    private static string Hash(string path) => Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(path)));
    private static bool Case(int locked)
    {
        var root = Path.Combine(Path.GetTempPath(), "magnolie-272-locked-" + Guid.NewGuid().ToString("N"));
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
            ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de");
            var account = Path.Combine(profile, "keep-account-data");
            File.WriteAllText(account, "SYNTHETIC ACCOUNT DATA");
            var marker = Path.Combine(profile, "magnolie-managed.json");
            var prefs = Path.Combine(profile, "user.js");
            var cache = Path.Combine(profile, "extensions.json");
            File.WriteAllText(cache, new JsonObject { ["addons"] = new JsonArray(ids.Select(id => (JsonNode)new JsonObject { ["id"] = id, ["version"] = "1.0" }).ToArray()) }.ToJsonString());
            var oldHashes = destinations.Select(Hash).ToArray();
            var oldStamps = destinations.Select(File.GetLastWriteTimeUtc).ToArray();
            var oldMarker = Hash(marker);
            var oldPrefs = Hash(prefs);
            var oldCache = Hash(cache);
            for (int i = 0; i < ids.Length; i++) Addon(sources[i], ids[i], "2.0");
            bool rejected = false;
            using (var gate = new FileStream(destinations[locked], FileMode.Open, FileAccess.Read, FileShare.Read))
            {
                try { ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de"); }
                catch (Exception ex) when (ex is IOException or UnauthorizedAccessException)
                {
                    Console.WriteLine("272 IO rejection " + ex.GetType().Name + " 0x" + ex.HResult.ToString("X8"));
                    rejected = true;
                }
            }
            var changed = destinations.Select((d, i) => Hash(d) != oldHashes[i]).ToArray();
            var stampChanged = destinations.Select((d, i) => File.GetLastWriteTimeUtc(d) != oldStamps[i]).ToArray();
            bool DataPreserved() => File.ReadAllText(account) == "SYNTHETIC ACCOUNT DATA" &&
                Hash(marker) == oldMarker && Hash(prefs) == oldPrefs && Hash(cache) == oldCache;
            var preserved = DataPreserved();
            var expectedPartial = Enumerable.Range(0, ids.Length).Select(i => i < locked).ToArray();
            var intact = !changed.Any(x => x) && !stampChanged.Any(x => x);
            ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de");
            var retry = destinations.Select(Hash).SequenceEqual(sources.Select(Hash)) && DataPreserved();
            var observation = rejected && preserved && changed.SequenceEqual(expectedPartial) && retry;
            Console.WriteLine($"272 LOCKED target={locked}: rejected={rejected}, changed={string.Join(",",changed)}, stampChanged={string.Join(",",stampChanged)}, intact={intact}, accountPreserved={preserved}, retry={retry}, expectedObservation={observation}");
            return observation;
        }
        finally { if (Directory.Exists(root)) Directory.Delete(root, true); }
    }
    internal static int Run()
    {
        if (!OperatingSystem.IsWindows()) throw new PlatformNotSupportedException("Windows sharing semantics required");
        var results = new[] { Case(0), Case(1), Case(2) };
        Console.WriteLine($"272 LOCKED observation {results.Count(x => x)}/{results.Length}; observations of defect, not passing preservation regression");
        return results.All(x => x) ? 0 : 1;
    }
}
