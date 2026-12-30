using System.Text.Json;
#nullable enable
using System;

namespace MagnolieOrganizer.Windows;

internal static class SyntheticCases
{
    public static void Main(string[] args)
    {
        UpdateOriginTests.Check();
        var range = AccountAddonCompatibility.Parse("140.0", "140.*");
        var before = new ComponentSet(MozillaRuntimeBuild.Parse("140.1_20260101000000"), "runtime-A",
            new("tbsync@jobisoft.de", "8.0.11", "sync-A", range),
            new("eas4tbsync@jobisoft.de", "9.0.2", "eas-A", range),
            new("magnolie-bridge@magnolie-organizer.org", "1.0", "bridge-A",
                AccountAddonCompatibility.Parse("140.0", null)));
        var active = new AccountRuntimeCandidate("synthetic", before.Thunderbird,
            AccountRuntimeSource.Managed, true);
        var after = before with {
            Thunderbird = MozillaRuntimeBuild.Parse("140.1_20260102000000"),
            RuntimeBinding = "runtime-B",
            TbSync = before.TbSync with { Version = "8.1.11", Binding = "sync-B" },
            Eas = before.Eas with { Version = "9.1.2", Binding = "eas-B" }
        };
        var edge = new VerifiedSuccessor(before, after);


        var ids = new HashSet<string>();
        var scheduled = 0;
        var decisions = 0;
        foreach (var raw in File.ReadLines(args.Single()))
        {
            using var doc = BridgeDispatcherContract.Parse(raw);
            var packet = doc.RootElement;
            if (packet.GetProperty("cmd").GetString() != "update_pruefen" ||
                !ids.Add(packet.GetProperty("requestId").GetString()!)) throw new InvalidDataException();
            bool startup = packet.TryGetProperty("scheduledStartup", out var marker) && marker.ValueKind == JsonValueKind.True;
            if (startup) scheduled++;
            foreach (var succeeded in new[]{ false, true })
            foreach (var verified in new[]{ false, true })
            {
                var context = new CheckContext(startup ? CheckOrigin.Scheduled : CheckOrigin.Unknown, startup, succeeded);
                var result = GenerationDecision.Recommend(context, active, before, after, verified ? edge : null, null);
                if (!ReferenceEquals(result, startup && succeeded && verified ? after : null)) throw new InvalidDataException();
                decisions++;
            }
        }
        if (ids.Count != 12 || scheduled != 3 || decisions != 48) throw new InvalidDataException();
        Console.WriteLine("WIRE272 packets=12 scheduled=3 other=9 syntheticDecisions=48");
    }
}
public static class UpdateOriginTests
{
    public static void Check()
    {
        const string prefix = "{\"cmd\":\"update_pruefen\"";
        const string id = ",\"requestId\":\"a78c94b5-b074-4456-8a72-57f337753a88\"";
        const string marker = ",\"scheduledStartup\":";
        string[] unchanged = [prefix + "}", prefix + id + "}", prefix + ",\"requestId\":\"manual-9\"}"];
        string scheduled = prefix + id + marker + "true}";
        foreach (var raw in unchanged.Append(scheduled))
        {
            using var doc = BridgeDispatcherContract.Parse(raw);
            if (doc.RootElement.TryGetProperty("scheduledStartup", out var flag) != (raw == scheduled) ||
                raw == scheduled && flag.ValueKind != JsonValueKind.True)
                throw new Exception("wrong update origin");
        }
        string[] rejected = [prefix + marker + "true}", prefix + id + marker + "true" + marker + "true}",
            prefix + ",\"requestId\":\"\"" + marker + "true}", prefix + ",\"requestId\":\"manual-9\"" + marker + "true}",
            "{\"cmd\":\"update_installieren\"" + marker + "true}", prefix + id + ",\"scheduled\":true}",
            prefix + id + marker + "false}", prefix + id + marker + "null}", prefix + id + marker + "1}",
            prefix + id + marker + "\"true\"}", prefix + id + marker + "[]}", prefix + id + marker + "{}}"];
        foreach (var raw in rejected)
        {
            try { using var doc = BridgeDispatcherContract.Parse(raw); }
            catch (InvalidDataException) { continue; }
            throw new Exception("unexpected update packet accepted");
        }
        Console.WriteLine($"ORIGIN272 native parser {unchanged.Length}+1 accepted {rejected.Length} rejected");
    }
}
