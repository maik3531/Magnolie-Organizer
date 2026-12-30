using System.IO.Compression;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class Switch272
{
    private const string Sync = "tbsync@jobisoft.de";
    private const string Eas = "eas4tbsync@jobisoft.de";
    private const string Bridge = ThunderbirdBridge.ExtensionId;

    private sealed record Delivery(string Runtime, string BridgeXpi, byte[] SyncBytes,
        byte[] EasBytes, byte[] BridgeBytes, string SyncVersion, string BridgeVersion);

    private static void Require(bool ok)
    {
        if (!ok) throw new InvalidDataException();
    }

    private static string Child(string parent, string name, bool directory = false)
    {
        var path = Path.Combine(parent, name);
        var flags = File.GetAttributes(path);
        Require((flags & (FileAttributes.ReparsePoint | FileAttributes.Device)) == 0 &&
                flags.HasFlag(FileAttributes.Directory) == directory);
        return path;
    }

    private static Delivery Load(string root, string work, string label,
        string syncVersion, string bridgeVersion)
    {
        var package = Child(root, label, true);
        var runtime = Child(package, "account-runtime", true);
        Child(runtime, "thunderbird.exe");
        Child(runtime, "runtime.json");
        var extensions = Child(runtime, "magnolie-extensions", true);
        var source = Child(package, "thunderbird", true);
        // ThunderbirdBridge.cs at 8c0972e2: reproduce only the in-memory ZIP.
        using var memory = new MemoryStream();
        using (var zip = new ZipArchive(memory, ZipArchiveMode.Create, true))
        {
            foreach (var name in new[] { "manifest.json", "background.js", "api.js", "schema.json" })
            {
                var entry = zip.CreateEntry(name);
                entry.LastWriteTime = new DateTimeOffset(2024, 1, 1, 0, 0, 0, TimeSpan.Zero);
                using var output = entry.Open();
                using var input = File.OpenRead(Child(source, name));
                input.CopyTo(output);
            }
        }
        var bytes = memory.ToArray();
        var xpi = Path.Combine(work, label + ".xpi");
        using (var file = File.Open(xpi, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            file.Write(bytes);
        return new Delivery(runtime, xpi,
            File.ReadAllBytes(Child(extensions, Sync + ".xpi")),
            File.ReadAllBytes(Child(extensions, Eas + ".xpi")),
            bytes, syncVersion, bridgeVersion);
    }

    private static void VerifyXpi(string path, string id, byte[] expected, string version)
    {
        var bytes = File.ReadAllBytes(path);
        Require(bytes.AsSpan().SequenceEqual(expected));
        using var input = new MemoryStream(bytes, writable: false);
        Require(ManagedAccountRuntimeResolver.ReadExtension(input, id).Version == version);
    }

    internal static void Run(string root)
    {
        try
        {
            Check(root);
        }
        catch (Exception)
        {
            // Do not propagate paths, file contents or profile data to the CI log.
            throw new InvalidOperationException("Switch272");
        }
        Console.WriteLine("PASS Switch272");
    }

    private static void Check(string root)
    {
        Require(OperatingSystem.IsWindows() && Path.IsPathFullyQualified(root));
        root = Path.TrimEndingDirectorySeparator(Path.GetFullPath(root));
        Require(Path.GetPathRoot(root)?.Length == 3 && root.Length > 3);
        Require((File.GetAttributes(root) & (FileAttributes.Directory | FileAttributes.ReparsePoint))
                == FileAttributes.Directory);
        var work = Path.Combine(root, "switch272-" + Guid.NewGuid().ToString("N"));
        Require(!Path.Exists(work));
        Directory.CreateDirectory(work);
        var oldSet = Load(root, work, "old", "5.3.8.4", "1.2.6");
        var newSet = Load(root, work, "new", "5.3.8.11", "1.2.10");
        Require(oldSet.EasBytes.AsSpan().SequenceEqual(newSet.EasBytes));

        var profile = Path.Combine(work, "profile");
        var supported = new Version(158, 0, 1, 0);
        void Prepare(Delivery set, Version version) =>
            ManagedInternetAccounts.PrepareProfileForBuild(profile, set.Runtime, set.BridgeXpi, "de", version);

        Require(!Path.Exists(profile));
        Prepare(oldSet, supported);
        var extensions = Child(profile, "extensions", true);
        var sync = Child(extensions, Sync + ".xpi");
        var eas = Child(extensions, Eas + ".xpi");
        var bridge = Child(extensions, Bridge + ".xpi");
        var marker = Child(profile, "magnolie-managed.json");
        var continuity = Path.Combine(profile, "switch272-continuity.bin");
        byte[] sentinel = [0x27, 0x02, 0x00, 0xff];
        using (var file = File.Open(continuity, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            file.Write(sentinel);
        var originalMarker = File.ReadAllBytes(marker);
        Require(originalMarker.Length > 0);
        var markerTime = File.GetLastWriteTimeUtc(marker);
        var continuityTime = File.GetLastWriteTimeUtc(continuity);
        var easTime = File.GetLastWriteTimeUtc(eas);
        var syncTime = File.GetLastWriteTimeUtc(sync);
        var bridgeTime = File.GetLastWriteTimeUtc(bridge);

        void Verify(Delivery set)
        {
            VerifyXpi(sync, Sync, set.SyncBytes, set.SyncVersion);
            VerifyXpi(eas, Eas, set.EasBytes, "5.3.11.2");
            VerifyXpi(bridge, Bridge, set.BridgeBytes, set.BridgeVersion);
            Require(File.ReadAllBytes(marker).AsSpan().SequenceEqual(originalMarker));
            Require(File.ReadAllBytes(continuity).AsSpan().SequenceEqual(sentinel));
            Require(File.GetLastWriteTimeUtc(marker) == markerTime &&
                    File.GetLastWriteTimeUtc(continuity) == continuityTime &&
                    File.GetLastWriteTimeUtc(eas) == easTime);
        }

        Verify(oldSet);
        var rejected = false;
        try
        {
            Prepare(newSet, new Version(159, 0, 0, 0));
        }
        catch (InvalidDataException ex) when
            (ex.Message == "Account extensions do not support the selected Thunderbird version.")
        {
            rejected = true;
        }
        Require(rejected);
        Verify(oldSet);
        Require(File.GetLastWriteTimeUtc(sync) == syncTime &&
                File.GetLastWriteTimeUtc(bridge) == bridgeTime);

        // Windows FileShare.Read also prevents a byte-identical rewrite or replacement.
        using var keepEas = File.OpenRead(eas);
        Prepare(newSet, supported);
        Verify(newSet);
        syncTime = File.GetLastWriteTimeUtc(sync);
        bridgeTime = File.GetLastWriteTimeUtc(bridge);
        using var keepSync = File.OpenRead(sync);
        using var keepBridge = File.OpenRead(bridge);
        Prepare(newSet, supported);
        Verify(newSet);
        Require(File.GetLastWriteTimeUtc(sync) == syncTime &&
                File.GetLastWriteTimeUtc(bridge) == bridgeTime);
    }
}
