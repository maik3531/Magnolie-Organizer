using System.IO.Compression;
using System.Text.Json.Nodes;
using System.Security.Cryptography;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;
internal static class ManagedAccountComponentRecoveryTests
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
    private static void Case(int locked, bool pendingRecovery)
    {
        var root = Path.Combine(Path.GetTempPath(), "magnolie-272-recovery-" + Guid.NewGuid().ToString("N"));
        var runtime = Path.Combine(root, "runtime");
        var bundled = Path.Combine(runtime, "magnolie-extensions");
        var profile = Path.Combine(root, "profile");
        var bridge = Path.Combine(root, "bridge.xpi");
        string[] ids = ["tbsync@jobisoft.de", "eas4tbsync@jobisoft.de", ThunderbirdBridge.ExtensionId];
        string[] sources = [Path.Combine(bundled, ids[0] + ".xpi"), Path.Combine(bundled, ids[1] + ".xpi"), bridge];
        string[] destinations = ids.Select(id => Path.Combine(profile, "extensions", id + ".xpi")).ToArray();
        FileStream? gate = null;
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
            var journal = Path.Combine(profile, "magnolie-extension-transaction.json");
            var oldHashes = destinations.Select(Hash).ToArray();
            var oldStamps = destinations.Select(File.GetLastWriteTimeUtc).ToArray();
            var oldMarker = Hash(marker);
            var oldPrefs = Hash(prefs);
            var oldCache = Hash(cache);
            bool DataPreserved() => File.ReadAllText(account) == "SYNTHETIC ACCOUNT DATA" &&
                Hash(marker) == oldMarker && Hash(prefs) == oldPrefs && Hash(cache) == oldCache;
            bool OriginalIntact() => destinations.Select(Hash).SequenceEqual(oldHashes) &&
                destinations.Select(File.GetLastWriteTimeUtc).SequenceEqual(oldStamps) && DataPreserved();
            for (int i = 0; i < ids.Length; i++) Addon(sources[i], ids[i], "2.0");
            if (!pendingRecovery) gate = new FileStream(destinations[locked], FileMode.Open, FileAccess.Read, FileShare.Read);
            bool rejected = false;
            try
            {
                ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de", pendingRecovery ? index =>
                {
                    if (index != 0) return;
                    gate = new FileStream(destinations[0], FileMode.Open, FileAccess.Read, FileShare.Read);
                    throw new IOException("Synthetic interruption after first replacement.");
                } : null);
            }
            catch (IOException) { rejected = true; }
            TestAssert.That(rejected && DataPreserved(), "Failed component generation did not reject safely or changed account data.");
            if (!pendingRecovery)
            {
                TestAssert.That(OriginalIntact() && !File.Exists(journal), "Locked target left a mixed component set or pending journal.");
            }
            else
            {
                TestAssert.That(File.Exists(journal) && Hash(destinations[0]) != oldHashes[0], "Blocked rollback did not preserve the pending transaction.");
            }
            gate?.Dispose(); gate = null;
            if (pendingRecovery)
            {
                Addon(sources[1], "wrong@example.invalid", "2.0");
                TestAssert.Throws<InvalidDataException>(() => ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de"),
                    "Recovery followed by invalid new source should reject new update.");
                TestAssert.That(OriginalIntact() && !File.Exists(journal), "Restart did not restore old set before validating new sources.");
                Addon(sources[1], ids[1], "2.0");
            }
            ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de");
            TestAssert.That(destinations.Select(Hash).SequenceEqual(sources.Select(Hash)) && DataPreserved() && !File.Exists(journal),
                "Valid retry did not publish the complete new set.");
            Console.WriteLine($"272 RECOVERY target={locked}, pending={pendingRecovery}: PASS");
        }
        finally
        {
            gate?.Dispose();
            if (Directory.Exists(root)) Directory.Delete(root, true);
        }
    }
    internal static void Run()
    {
        if (!OperatingSystem.IsWindows()) return; // Windows sharing semantics
        Case(0, false); Case(1, false); Case(2, false); Case(0, true);
    }
}
