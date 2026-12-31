using System.Diagnostics;
using System.IO.Compression;
using System.Text.Json.Nodes;
using Microsoft.Win32;

namespace MagnolieOrganizer.Windows;

internal static class ManagedAccountRuntimeResolver
{
    private const string ThunderbirdId = "{3550f703-e582-4d05-9a08-453d09bdfdc6}";

    internal static IEnumerable<string> InstalledExecutables()
    {
        if (!OperatingSystem.IsWindows()) return [];
        var paths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var hive in new[] { RegistryHive.CurrentUser, RegistryHive.LocalMachine })
            foreach (var view in new[] { RegistryView.Registry64, RegistryView.Registry32 })
            {
                try
                {
                    using var registry = RegistryKey.OpenBaseKey(hive, view);
                    using var key = registry.OpenSubKey(@"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths\thunderbird.exe");
                    if (key?.GetValue("") is string path && Path.IsPathFullyQualified(path.Trim('"')))
                        paths.Add(Path.GetFullPath(path.Trim('"')));
                }
                catch (Exception error) when (error is IOException or UnauthorizedAccessException or System.Security.SecurityException or ArgumentException) { }
            }
        foreach (var folder in new[] { Environment.SpecialFolder.ProgramFiles, Environment.SpecialFolder.ProgramFilesX86,
            Environment.SpecialFolder.LocalApplicationData })
        {
            var root = Environment.GetFolderPath(folder);
            if (root.Length != 0) paths.Add(Path.Combine(root, "Mozilla Thunderbird", "thunderbird.exe"));
        }
        return paths;
    }

    internal static AccountRuntimeCandidate? ReadCandidate(string executable, AccountRuntimeSource source)
    {
        try
        {
            executable = Path.GetFullPath(executable);
            var directory = Path.GetDirectoryName(executable)!;
            if (!File.Exists(executable) || (File.GetAttributes(executable) & FileAttributes.ReparsePoint) != 0 ||
                (File.GetAttributes(directory) & FileAttributes.ReparsePoint) != 0 || !IsX64(executable) || !MozillaCodeTrust.IsTrusted(executable)) return null;
            var application = ReadIni(Path.Combine(directory, "application.ini"), "App");
            if (application.GetValueOrDefault("ID") != ThunderbirdId || application.GetValueOrDefault("Name") != "Thunderbird" ||
                FileVersionInfo.GetVersionInfo(executable).ProductName?.Contains("Thunderbird", StringComparison.OrdinalIgnoreCase) != true) return null;
            var build = MozillaRuntimeBuild.Parse(application["Version"] + "_" + application["BuildID"]);
            var binary = MozillaRuntimeBuild.Parse(FileVersionInfo.GetVersionInfo(executable).ProductVersion ?? "");
            if (binary.Version != build.Version) return null;
            return new(executable, build, source, true);
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or ArgumentException or InvalidDataException or KeyNotFoundException)
        { return null; }
    }

    internal static IReadOnlyList<AccountAddonCompatibility> ProviderCompatibility(string runtime)
    {
        var result = new List<AccountAddonCompatibility>();
        foreach (var id in new[] { "tbsync@jobisoft.de", "eas4tbsync@jobisoft.de" })
        {
            var path = Path.Combine(runtime, "magnolie-extensions", id + ".xpi");
            if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0) throw new InvalidDataException("Account extensions cannot be links.");
            using var source = File.OpenRead(path);
            result.Add(ProviderRange(ReadExtension(source, id).Gecko));
        }
        return result;
    }

    internal static IReadOnlyList<AccountAddonCompatibility> RuntimeCompatibility(string runtime, string? app,
        MozillaRuntimeBuild? requirement)
    {
        var providers = ProviderCompatibility(runtime);
        if (app is null) return providers; // Standalone provider fixtures have no application bundle.
        AccountAddonCompatibility[] ranges = [.. providers, PackagedBridgeRange(app)];
        // No release lookup can repair an empty intersection above the profile floor.
        var floor = ranges.Select(range => range.Minimum).Append(requirement?.Version ?? new Version(0, 0)).Max()!;
        if (ranges.Any(range => !range.Supports(floor)))
            throw new InvalidDataException("No Thunderbird version satisfies the profile and account extensions.");
        return ranges;
    }

    private static AccountAddonCompatibility PackagedBridgeRange(string app)
    {
        var directory = Path.Combine(app, "thunderbird");
        var path = Path.Combine(directory, "manifest.json");
        if (((File.GetAttributes(directory) | File.GetAttributes(path)) & FileAttributes.ReparsePoint) != 0)
            throw new InvalidDataException("Account bridge manifest cannot be a link.");
        using var source = File.OpenRead(path);
        var length = source.Length;
        if (length is < 1 or > 256 * 1024) throw new InvalidDataException("Invalid account bridge manifest.");
        var bytes = new byte[(int)length];
        source.ReadExactly(bytes);
        if (source.ReadByte() != -1) throw new InvalidDataException("Invalid account bridge manifest.");
        return BridgeRange(ReadManifest(bytes, ThunderbirdBridge.ExtensionId).Gecko);
    }

    internal static AccountAddonCompatibility BridgeRange(JsonObject gecko)
    {
        static string Bound(JsonNode? node) =>
            node is JsonValue value && value.TryGetValue<string>(out var text) && !string.IsNullOrWhiteSpace(text)
                ? text : throw new InvalidDataException("Invalid Thunderbird bridge version bound.");
        var minimum = Bound(gecko["strict_min_version"]);
        var maximum = gecko.TryGetPropertyValue("strict_max_version", out var limit) ? Bound(limit) : null;
        return AccountAddonCompatibility.Parse(minimum, maximum);
    }

    internal static (string Version, JsonObject Gecko) ReadExtension(Stream source, string expectedId)
    {
        using var archive = new ZipArchive(source, ZipArchiveMode.Read, leaveOpen: true);
        var entries = archive.Entries.Where(item => item.FullName == "manifest.json").Take(2).ToArray();
        if (entries.Length != 1) throw new InvalidDataException("Expected exactly one account extension manifest.");
        var entry = entries[0];
        if (entry.Length is < 1 or > 256 * 1024) throw new InvalidDataException("Account extension manifest is invalid.");
        using var input = entry.Open();
        var bytes = new byte[(int)entry.Length];
        input.ReadExactly(bytes);
        if (input.ReadByte() != -1) throw new InvalidDataException("Account extension manifest is invalid.");
        return ReadManifest(bytes, expectedId);
    }

    private static (string Version, JsonObject Gecko) ReadManifest(byte[] bytes, string expectedId)
    {
        // Match ThunderbirdHostPreparation.CheckBundle's optional UTF-8 BOM.
        // Replacement decoding would silently change the version used for cache comparison.
        var payload = bytes.AsSpan();
        if (payload.StartsWith(System.Text.Encoding.UTF8.Preamble)) payload = payload[3..];
        string json;
        try
        {
            json = new System.Text.UTF8Encoding(false, true).GetString(payload);
        }
        catch (System.Text.DecoderFallbackException error)
        { throw new InvalidDataException("Invalid UTF-8 in account extension manifest.", error); }
        var manifest = JsonNode.Parse(json) as JsonObject ??
            throw new InvalidDataException("Account extension manifest is invalid.");
        if (manifest["browser_specific_settings"]?["gecko"] is not JsonObject gecko ||
            gecko["id"]?.GetValue<string>() != expectedId ||
            manifest["version"] is not JsonValue value || !value.TryGetValue<string>(out var version) ||
            string.IsNullOrWhiteSpace(version) || version.Length > 128)
            throw new InvalidDataException("Unexpected account extension identity.");
        return (version, gecko);
    }

    internal static AccountAddonCompatibility ProviderRange(JsonObject gecko) =>
        AccountAddonCompatibility.Parse(gecko["strict_min_version"]?.GetValue<string>() ?? throw new InvalidDataException(),
            gecko["strict_max_version"]?.GetValue<string>() ?? throw new InvalidDataException());

    internal static AccountRuntimeCandidate? SelectExisting(string profile, string packagedRuntime,
        IEnumerable<string> managedRuntimes, IEnumerable<string>? installedExecutables = null, string? app = null)
    {
        var requirement = ManagedAccountRuntimePolicy.ProfileRequirement(profile);
        var extensions = RuntimeCompatibility(packagedRuntime, app, requirement);
        var candidates = new List<AccountRuntimeCandidate>();
        foreach (var executable in (installedExecutables ?? InstalledExecutables()).Distinct(StringComparer.OrdinalIgnoreCase).Take(32))
            if (ReadCandidate(executable, AccountRuntimeSource.Installed) is { } candidate) candidates.Add(candidate);
        foreach (var directory in managedRuntimes.Prepend(packagedRuntime).Distinct(StringComparer.OrdinalIgnoreCase).Take(32))
            if (ReadCandidate(Path.Combine(directory, "thunderbird.exe"), AccountRuntimeSource.Managed) is { } candidate) candidates.Add(candidate);
        return ManagedAccountRuntimePolicy.Select(candidates, requirement, extensions);
    }

    internal static Dictionary<string, string> ReadIni(string path, string requestedSection)
    {
        var file = new FileInfo(path);
        if (!file.Exists || file.Length is < 1 or > 256 * 1024 || (file.Attributes & FileAttributes.ReparsePoint) != 0)
            throw new InvalidDataException("Invalid Mozilla application metadata.");
        var section = "";
        var values = new Dictionary<string, string>(StringComparer.Ordinal);
        foreach (var line in File.ReadLines(path))
        {
            var text = line.Trim();
            if (text.StartsWith('[') && text.EndsWith(']')) { section = text[1..^1]; continue; }
            var separator = text.IndexOf('=');
            if (section != requestedSection || separator < 1 || text.StartsWith(';') || text.StartsWith('#')) continue;
            if (!values.TryAdd(text[..separator], text[(separator + 1)..])) throw new InvalidDataException("Duplicate Mozilla metadata.");
        }
        return values;
    }

    private static bool IsX64(string path)
    {
        using var stream = File.OpenRead(path);
        using var reader = new BinaryReader(stream);
        if (stream.Length < 64 || reader.ReadUInt16() != 0x5A4D) return false;
        stream.Position = 0x3C;
        var offset = reader.ReadInt32();
        if (offset < 64 || offset > stream.Length - 6) return false;
        stream.Position = offset;
        return reader.ReadUInt32() == 0x00004550 && reader.ReadUInt16() == 0x8664;
    }
}
