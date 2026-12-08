using System.IO.Compression;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text.Json;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

// Review-only counterexample. Calls the actual PrepareProfile implementation.
internal static class ParentLockRecoveryProbe272
{
    private static void Addon(string path, string id, string version)
    {
        using var file = new FileStream(path, FileMode.Create, FileAccess.Write, FileShare.None);
        using var archive = new ZipArchive(file, ZipArchiveMode.Create);
        using var writer = new StreamWriter(archive.CreateEntry("manifest.json").Open());
        writer.Write(new JsonObject
        {
            ["version"] = version,
            ["browser_specific_settings"] = new JsonObject
            {
                ["gecko"] = new JsonObject { ["id"] = id }
            }
        }.ToJsonString());
    }

    private static string Hash(string path) => Convert.ToHexString(SHA256.HashData(File.ReadAllBytes(path)));

    internal static int Run()
    {
        var root = Path.Combine(Path.GetTempPath(), "magnolie-272-parentlock-probe-" + Guid.NewGuid().ToString("N"));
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
            File.WriteAllText(Path.Combine(runtime, "thunderbird.exe"), "SYNTHETIC FILE - NEVER EXECUTED");
            File.WriteAllText(Path.Combine(runtime, "runtime.json"), "SYNTHETIC FILE");
            for (int i = 0; i < ids.Length; i++) Addon(sources[i], ids[i], "1.0");
            ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de");
            var oldStamp = new DateTime(2026, 12, 1, 0, 0, 0, DateTimeKind.Utc);
            foreach (var destination in destinations) File.SetLastWriteTimeUtc(destination, oldStamp);
            var account = Path.Combine(profile, "account-sentinel");
            File.WriteAllText(account, "SYNTHETIC ACCOUNT DATA");
            var marker = Path.Combine(profile, "magnolie-managed.json");
            var prefs = Path.Combine(profile, "user.js");
            var oldHashes = destinations.Select(Hash).ToArray();
            var oldStamps = destinations.Select(File.GetLastWriteTimeUtc).ToArray();
            var oldMarker = Hash(marker);
            var oldPrefs = Hash(prefs);
            for (int i = 0; i < ids.Length; i++) Addon(sources[i], ids[i], "2.0");

            var parentLock = Path.Combine(profile, "parent.lock");
            File.WriteAllText(parentLock, "SYNTHETIC NATIVE PROFILE LOCK METADATA");
            bool detectedLocked;
            bool rejected = false;
            string? errorType = null;
            using (var held = new FileStream(parentLock, FileMode.Open, FileAccess.ReadWrite, FileShare.None))
            {
                detectedLocked = ManagedInternetAccounts.ProfileIsLocked(profile);
                try { ManagedInternetAccounts.PrepareProfile(profile, runtime, bridge, "de"); }
                catch (Exception error) when (error is IOException or UnauthorizedAccessException)
                { rejected = true; errorType = error.GetType().Name; }
            }
            var actualHashes = destinations.Select(Hash).ToArray();
            var actualStamps = destinations.Select(File.GetLastWriteTimeUtc).ToArray();
            var changed = actualHashes.Select((hash, i) => hash != oldHashes[i]).ToArray();
            var stampChanged = actualStamps.Select((stamp, i) => stamp != oldStamps[i]).ToArray();
            var dataPreserved = File.ReadAllText(account) == "SYNTHETIC ACCOUNT DATA" &&
                Hash(marker) == oldMarker && Hash(prefs) == oldPrefs;
            var lockPreserved = File.ReadAllText(parentLock) == "SYNTHETIC NATIVE PROFILE LOCK METADATA";
            var pass = detectedLocked && rejected && !changed.Any(x => x) && !stampChanged.Any(x => x) &&
                dataPreserved && lockPreserved;
            Console.WriteLine(JsonSerializer.Serialize(new
            {
                probe = "272 native-profile-lock protects component set",
                operatingSystem = RuntimeInformation.OSDescription,
                framework = RuntimeInformation.FrameworkDescription,
                detectedLocked, rejected, errorType, changed, stampChanged, dataPreserved, lockPreserved,
                journalPresent = File.Exists(Path.Combine(profile, "magnolie-extension-transaction.json")),
                oldHashes, actualHashes,
                oldStamps = oldStamps.Select(stamp => stamp.ToString("O")).ToArray(),
                actualStamps = actualStamps.Select(stamp => stamp.ToString("O")).ToArray(),
                expectedProtectionPassed = pass
            }));
            return pass ? 0 : 2;
        }
        finally { if (Directory.Exists(root)) Directory.Delete(root, true); }
    }
}
