using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class ManagedComponentReadbackTests
{
    internal static Task RunAsync()
    {
        var profile = Path.GetFullPath(Path.Combine(Path.GetTempPath(), "magnolie-readback-272"));
        var runtime = MozillaRuntimeBuild.Parse("158.0.1_20261019221403");
        var expected = new Dictionary<string, string>(StringComparer.Ordinal)
        {
            ["tbsync@jobisoft.de"] = "5.3.8.4",
            ["eas4tbsync@jobisoft.de"] = "5.3.11.2",
            [ThunderbirdBridge.ExtensionId] = "1.2.6"
        };
        JsonObject Fixture() => new()
        {
            ["id"] = new string('a', 32), ["version"] = 1, ["ok"] = true,
            ["component_schema"] = 1, ["profile"] = profile, ["pid"] = 42, ["all_active"] = true,
            ["runtime"] = new JsonObject { ["version"] = "158.0.1", ["build_id"] = "20261019221403" },
            ["addons"] = new JsonArray(expected.Select(pair => (JsonNode)new JsonObject
                { ["id"] = pair.Key, ["version"] = pair.Value, ["active"] = true }).ToArray())
        };
        var count = 0;
        void Check(string name, bool pass)
        {
            TestAssert.That(pass, name);
            count++; Console.WriteLine("PASS 272 " + name);
        }
        bool Matches(JsonObject reply) => ManagedComponentReadback.Matches(reply, profile, 42, runtime, expected);
        void Reject(string name, Action<JsonObject> mutate)
        {
            var reply = Fixture(); mutate(reply); Check(name, !Matches(reply));
        }
        Check("exact generation", Matches(Fixture()));
        var reordered = Fixture();
        var original = reordered["addons"]!.AsArray();
        reordered["addons"] = new JsonArray(original.Reverse().Select(x => x!.DeepClone()).ToArray());
        Check("add-on order independent", Matches(reordered));
        Reject("old wire version", x => x["version"] = 2);
        Reject("unsuccessful RPC", x => x["ok"] = false);
        Reject("unknown component schema", x => x["component_schema"] = 2);
        Reject("wrong PID", x => x["pid"] = 43);
        Reject("wrong profile", x => x["profile"] = profile + "-other");
        Reject("relative profile", x => x["profile"] = "relative");
        Reject("wrong runtime version", x => x["runtime"]!["version"] = "158.0.2");
        Reject("wrong runtime build", x => x["runtime"]!["build_id"] = "20261019221404");
        Reject("runtime trailing newline", x => x["runtime"]!["version"] = "158.0.1\n");
        Reject("build trailing newline", x => x["runtime"]!["build_id"] = "20261019221403\n");
        Reject("inactive summary", x => x["all_active"] = false);
        Reject("inactive member despite summary", x => x["addons"]![1]!["active"] = false);
        Reject("missing member", x => x["addons"]!.AsArray().RemoveAt(1));
        Reject("duplicate ID", x => x["addons"]![1]!["id"] = "tbsync@jobisoft.de");
        Reject("foreign ID", x => x["addons"]![1]!["id"] = "foreign@example.invalid");
        Reject("old member version", x => x["addons"]![1]!["version"] = "5.3.10.2");
        Reject("member version newline", x => x["addons"]![1]!["version"] = "5.3.11.2\n");
        Reject("missing version", x => x["addons"]![1]!["version"] = null);
        Reject("nonboolean activity", x => x["addons"]![1]!["active"] = "true");
        Reject("unexpected member field", x => x["addons"]![1]!["secret"] = "fixture");
        Reject("unexpected response field", x => x["other"] = true);
        Reject("wrong PID type", x => x["pid"] = "42");
        Reject("runtime array", x => x["runtime"] = new JsonArray());
        Reject("missing profile", x => x.Remove("profile"));
        Check("unverified PID rejected", !ManagedComponentReadback.Matches(Fixture(), profile, 0, runtime, expected));
        Check("missing expected set rejected", !ManagedComponentReadback.Matches(Fixture(), profile, 42, runtime,
            new Dictionary<string,string>()));
        Check("unknown expected build rejected", !ManagedComponentReadback.Matches(Fixture(), profile, 42,
            MozillaRuntimeBuild.Parse("158.0.1"), expected));
        var esr = Fixture(); esr["runtime"]!["version"] = "140.6.1esr";
        Check("ESR numeric build comparison", ManagedComponentReadback.Matches(esr, profile, 42,
            MozillaRuntimeBuild.Parse("140.6.1esr_20261019221403"), expected));
        Console.WriteLine("272 COMPONENT GENERATION READBACK PASS: " + count);
        return Task.CompletedTask;
    }
}
