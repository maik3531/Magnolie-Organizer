using System.IO.Compression;
using System.Text.Json.Nodes;
using System.Security.Cryptography;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class ComponentSetProbe272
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

    private static bool Case(string invalid, bool baseline)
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
            if (invalid == "provider") Addon(sources[1], "wrong@example.invalid", "2.0");
            if (invalid == "bridge") Addon(sources[2], "wrong@example.invalid", "2.0");
            bool rejected = false;
            try { ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de"); }
            catch (InvalidDataException ex) when (ex.Message == "Unexpected account extension identity.") { rejected = true; }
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
                var expected = invalid == "provider" ? new[] { true, false, false } : new[] { true, true, false };
                valid = rejected && accountPreserved && (baseline
                    ? changed.SequenceEqual(expected)
                    : changed.All(x => !x) && stampChanged.All(x => !x));
            }
            Console.WriteLine($"272 CASE {invalid}: rejected={rejected}, changed={string.Join(",", changed)}, stampChanged={string.Join(",", stampChanged)}, accountPreserved={accountPreserved}, expected={valid}");
            return valid;
        }
        finally { if (Directory.Exists(root)) Directory.Delete(root, true); }
    }

    internal static int Run(bool baseline)
    {
        var results = new[] { Case("provider", baseline), Case("bridge", baseline), Case("none", baseline) };
        Console.WriteLine($"272 { (baseline ? "BASELINE" : "CANDIDATE") }: {results.Count(x => x)}/{results.Length}");
        return results.All(x => x) ? 0 : 1;
    }
}
