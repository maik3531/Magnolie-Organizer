using System.Globalization;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace MagnolieOrganizer.Windows.Tests;

internal static class CalendarAnniversaryDetachedTests
{
    private const string SeriesUid = "issue947-anniversary-series@example.test";
    private const string ControlUid = "issue947-independent-anniversary@example.test";

    internal static Task RunAsync()
    {
        // Keep this byte-identical to the Linux fixture; Windows source archives
        // carry their own tests/fixtures directory without the Linux sources.
        const string fixture = "tests/fixtures/ics-anniversary-detached.ics";
        var source = File.ReadAllText(Path.Combine(TestSource.Root(fixture), fixture), Encoding.UTF8)
            .Replace("\r\n", "\n", StringComparison.Ordinal).Replace("\n", "\r\n", StringComparison.Ordinal);
        var directory = Path.Combine(Path.GetTempPath(), "magnolie-ics947-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(directory);
        try
        {
            var file = Path.Combine(directory, "series.ics");
            var saved = Path.Combine(directory, "series.json");
            var store = new AtomicStore();
            foreach (var marker in new[] { "X-MAGNOLIE-JAHRESTAG-TYP:birthday", "X-MAGNOLIE-TYPE-ID:birthday", "X-MAGNOLIE-TYP:Geburtstag" })
            foreach (var reverse in new[] { false, true })
            {
                var variant = source.Replace("X-MAGNOLIE-JAHRESTAG-TYP:birthday", marker, StringComparison.Ordinal);
                var blocks = Regex.Matches(variant, @"(?ms)^BEGIN:VEVENT\r\n.*?^END:VEVENT\r\n")
                    .Select(match => match.Value).ToArray();
                TestAssert.That(blocks.Length == 3, "Issue 947 fixture must contain its master and both detached instances.");
                var control = blocks[0].Replace(SeriesUid, ControlUid, StringComparison.Ordinal)
                    .Replace("SUMMARY:Issue 947 master", "SUMMARY:Independent anniversary", StringComparison.Ordinal);
                var ordered = reverse ? blocks.Reverse() : blocks.AsEnumerable();
                var input = variant[..variant.IndexOf("BEGIN:VEVENT", StringComparison.Ordinal)] + string.Concat(ordered) + control + "END:VCALENDAR\r\n";
                var label = marker + (reverse ? " / exceptions first" : " / master first");
                File.WriteAllText(file, input, new UTF8Encoding(false));
                var imported = ExchangeCodec.ParseImport(File.ReadAllBytes(file), "ics", Path.GetFileName(file));
                AssertSeries(imported, label, anniversaries: 1);
                TestAssert.That(imported.Jahrestage[0]!["uid"]!.GetValue<string>() == ControlUid,
                    label + ": A detached instance changed an unrelated annual series.");
                using (var independent = JsonDocument.Parse(imported.Jahrestage.ToJsonString()))
                {
                    var annual = ExchangeCodec.WriteIcs("ics-jahrestage", independent.RootElement);
                    File.WriteAllText(Path.Combine(directory, "annual.ics"), annual.Text, new UTF8Encoding(false));
                    var ordinary = ExchangeCodec.ParseImport(File.ReadAllBytes(Path.Combine(directory, "annual.ics")), "ics", "annual.ics");
                    TestAssert.That(annual.Skipped == 0 && ordinary.Termine.Count == 0 && ordinary.Jahrestage.Count == 1 &&
                        ordinary.Jahrestage[0]!["uid"]!.GetValue<string>() == ControlUid,
                        label + ": An independent anniversary did not survive its file roundtrip.");
                }
                var identities = Identities(imported.Termine);
                for (var cycle = 0; cycle < 2; cycle++)
                {
                    var before = imported.Termine.ToJsonString();
                    store.Write(saved, before);
                    using var restarted = JsonDocument.Parse(store.Read(saved)!);
                    TestAssert.That(JsonNode.DeepEquals(imported.Termine, JsonNode.Parse(restarted.RootElement.GetRawText())),
                        label + ": JSON persistence changed the imported series.");
                    var output = ExchangeCodec.WriteIcs("ics-termine", restarted.RootElement);
                    TestAssert.That(output.Count == 3 && output.Skipped == 0 && imported.Termine.ToJsonString() == before,
                        label + ": Export skipped or mutated part of the series.");
                    AssertWire(output.Text, label);
                    File.WriteAllText(file, output.Text, new UTF8Encoding(false));
                    imported = ExchangeCodec.ParseImport(File.ReadAllBytes(file), "ics", Path.GetFileName(file));
                    AssertSeries(imported, label + " / roundtrip " + (cycle + 1));
                    TestAssert.That(Identities(imported.Termine).SequenceEqual(identities),
                        label + ": File roundtrip changed local instance or external series identities.");
                }
            }
        }
        finally { Directory.Delete(directory, recursive: true); }
        return Task.CompletedTask;
    }

    private static string[] Identities(JsonArray items) => items.OfType<JsonObject>()
        .Select(item => item["uid"]!.GetValue<string>() + "|" + item["icsSerienUid"]!.GetValue<string>())
        .OrderBy(value => value, StringComparer.Ordinal).ToArray();

    private static string[] Raw(JsonObject item) => item["icsRoundtrip"]!.AsArray()
        .Select(value => value!.GetValue<string>()).ToArray();

    private static void AssertSeries(ExchangeImportResult result, string label, int anniversaries = 0)
    {
        TestAssert.That(result.Termine.Count == 3 && result.Jahrestage.Count == anniversaries &&
            result.Uebersprungen == 0 && result.FehlerhafteTermine == 0,
            label + $": Expected three appointments and {anniversaries} independent anniversaries, got {result.Termine.Count}/{result.Jahrestage.Count}.");
        var items = result.Termine.OfType<JsonObject>().ToArray();
        TestAssert.That(items.Select(item => item["uid"]!.GetValue<string>()).Distinct(StringComparer.Ordinal).Count() == 3 &&
            items.All(item => item["icsSerienUid"]!.GetValue<string>() == SeriesUid && item["zeit"]!.GetValue<string>() == ""),
            label + ": Original series identity, distinct instances or DATE semantics changed.");
        var master = items.Single(item => item["titel"]!.GetValue<string>() == "Issue 947 master");
        var moved = items.Single(item => item["titel"]!.GetValue<string>() == "Issue 947 moved");
        var cancelled = items.Single(item => item["titel"]!.GetValue<string>() == "Issue 947 cancelled");
        TestAssert.That(master["datum"]!.GetValue<string>() == "2026-12-05" &&
            moved["datum"]!.GetValue<string>() == "2027-12-07" && cancelled["datum"]!.GetValue<string>() == "2028-12-05" &&
            moved["notiz"]!.GetValue<string>() == "Ausnahme für Änne – synthetischer Test" &&
            cancelled["icsStatus"]!.GetValue<string>() == "CANCELLED",
            label + ": Date, moved description or cancellation changed.");
        TestAssert.That(Raw(master).Where(line => line.StartsWith("RRULE", StringComparison.Ordinal))
                .SequenceEqual(new[] { "RRULE:FREQ=YEARLY" }) &&
            Raw(master).Where(line => line.StartsWith("EXDATE", StringComparison.Ordinal)).OrderBy(line => line, StringComparer.Ordinal)
                .SequenceEqual(new[] { "EXDATE;VALUE=DATE:20271205", "EXDATE;VALUE=DATE:20281205" }) &&
            !Raw(moved).Any(line => line.StartsWith("RRULE", StringComparison.Ordinal)) &&
            !Raw(cancelled).Any(line => line.StartsWith("RRULE", StringComparison.Ordinal)) &&
            Raw(moved).Contains("RECURRENCE-ID;VALUE=DATE:20271205") &&
            Raw(cancelled).Contains("RECURRENCE-ID;VALUE=DATE:20281205") &&
            Raw(cancelled).Contains("STATUS:CANCELLED"), label + ": Recurrence rule, identity or exclusion was lost or duplicated.");
        foreach (var (item, role) in new[] { (master, "master"), (moved, "moved"), (cancelled, "cancelled") })
            TestAssert.That(Raw(item).Contains($"X-ISSUE947-OPAQUE;X-ROLE={role}:preserve-{role}"), label + ": Opaque source property was lost.");
        TestAssert.That(Raw(moved).Count(line => line == "BEGIN:VALARM") == 1 && Raw(moved).Contains("TRIGGER:-P1D"),
            label + ": The moved instance lost its alarm.");
        using var data = JsonDocument.Parse(result.Termine.ToJsonString());
        var occurrences = data.RootElement.EnumerateArray().SelectMany(item => CalendarRecurrence.Expand(item,
            new DateTime(2026, 1, 1), new DateTime(2029, 12, 31, 23, 59, 59), CalendarRecurrence.Zone("UTC")))
            .OrderBy(item => item.Start).Select(item => item.Start.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture)).ToArray();
        TestAssert.That(occurrences.SequenceEqual(new[] { "2026-12-05", "2027-12-07", "2029-12-05" }),
            label + ": The old or cancelled occurrence reappeared, or a later ordinary occurrence was lost.");
    }

    private static void AssertWire(string text, string label)
    {
        var lines = text.Replace("\r\n ", "", StringComparison.Ordinal).Split("\r\n");
        TestAssert.That(lines.Count(line => line == "BEGIN:VEVENT") == 3 &&
            lines.Count(line => line == "UID:" + SeriesUid) == 3 &&
            lines.Where(line => line.StartsWith("RRULE", StringComparison.Ordinal)).SequenceEqual(new[] { "RRULE:FREQ=YEARLY" }) &&
            lines.Count(line => line == "RECURRENCE-ID;VALUE=DATE:20271205") == 1 &&
            lines.Count(line => line == "RECURRENCE-ID;VALUE=DATE:20281205") == 1 &&
            lines.Count(line => line == "STATUS:CANCELLED") == 1 &&
            lines.Where(line => line.StartsWith("EXDATE", StringComparison.Ordinal)).OrderBy(line => line, StringComparer.Ordinal)
                .SequenceEqual(new[] { "EXDATE;VALUE=DATE:20271205", "EXDATE;VALUE=DATE:20281205" }),
            label + ": Serialized components changed identity, recurrence or cancellation semantics.");
    }
}
