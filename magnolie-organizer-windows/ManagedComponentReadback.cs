using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace MagnolieOrganizer.Windows;

// Payload comparison only. The caller must independently verify the native
// process/profile owner, correlate the RPC and authenticate the expected
// generation. A matching report is not evidence of loaded XPI bytes.
internal static class ManagedComponentReadback
{
    private static readonly string[] Ids =
        ["tbsync@jobisoft.de", "eas4tbsync@jobisoft.de", ThunderbirdBridge.ExtensionId];

    private static bool NumericVersion(string? value) => value is not null &&
        Regex.IsMatch(value, @"\A[0-9]{1,5}(?:\.[0-9]{1,5}){1,3}\z", RegexOptions.CultureInvariant);

    private static bool ExactKeys(JsonObject value, params string[] keys) =>
        value.Count == keys.Length && keys.All(value.ContainsKey);

    internal static bool Matches(JsonObject response, string verifiedProfile, int verifiedPid,
        MozillaRuntimeBuild expectedRuntime, IReadOnlyDictionary<string, string> expectedAddons)
    {
        try
        {
            if (verifiedPid <= 0 || !Path.IsPathFullyQualified(verifiedProfile) ||
                expectedRuntime.BuildId <= 0 || expectedAddons.Count != Ids.Length ||
                !Ids.All(id => expectedAddons.Keys.Any(key => string.Equals(key, id, StringComparison.Ordinal)) &&
                    expectedAddons.TryGetValue(id, out var version) && NumericVersion(version))) return false;
            if (!ExactKeys(response, "id", "version", "ok", "component_schema", "profile", "pid", "runtime", "addons", "all_active") ||
                response["version"]?.GetValue<int>() != 1 || response["ok"]?.GetValue<bool>() != true ||
                response["component_schema"]?.GetValue<int>() != 1 ||
                response["pid"]?.GetValue<int>() != verifiedPid || response["all_active"]?.GetValue<bool>() != true ||
                response["profile"]?.GetValue<string>() is not { } profile || !Path.IsPathFullyQualified(profile) ||
                !string.Equals(Path.TrimEndingDirectorySeparator(Path.GetFullPath(profile)),
                    Path.TrimEndingDirectorySeparator(Path.GetFullPath(verifiedProfile)),
                    OperatingSystem.IsWindows() ? StringComparison.OrdinalIgnoreCase : StringComparison.Ordinal) ||
                response["runtime"] is not JsonObject runtime || !ExactKeys(runtime, "version", "build_id") ||
                runtime["version"]?.GetValue<string>() is not { } runtimeVersion ||
                runtime["build_id"]?.GetValue<string>() is not { } build ||
                !Regex.IsMatch(build, @"\A[0-9]{14}\z", RegexOptions.CultureInvariant) ||
                !NumericVersion(runtimeVersion.EndsWith("esr", StringComparison.Ordinal) ? runtimeVersion[..^3] : runtimeVersion) ||
                MozillaRuntimeBuild.Parse(runtimeVersion + "_" + build).CompareTo(expectedRuntime) != 0 ||
                response["addons"] is not JsonArray addons || addons.Count != Ids.Length) return false;

            var seen = new HashSet<string>(StringComparer.Ordinal);
            foreach (var item in addons)
            {
                if (item is not JsonObject addon || !ExactKeys(addon, "id", "version", "active") ||
                    addon["id"]?.GetValue<string>() is not { } id || !Ids.Contains(id, StringComparer.Ordinal) ||
                    !seen.Add(id) || addon["version"]?.GetValue<string>() is not { } version ||
                    !NumericVersion(version) || !string.Equals(expectedAddons[id], version, StringComparison.Ordinal) ||
                    addon["active"]?.GetValue<bool>() != true) return false;
            }
            return seen.Count == Ids.Length;
        }
        catch (Exception error) when (error is InvalidOperationException or ArgumentException or
            InvalidDataException or IOException or JsonException or FormatException or OverflowException or NotSupportedException)
        { return false; }
    }
}
