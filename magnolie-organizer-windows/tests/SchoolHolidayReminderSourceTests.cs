using System.Globalization;
using System.Text.Json;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class SchoolHolidayReminderSourceTests
{
    private static readonly (string Name, Func<string, string> Apply)[] Projections =
    [
        ("direct", text => text),
        ("runtime", ReminderScheduler.SelectRuntimeData),
        ("background", text => ReminderScheduler.SelectBackgroundData(text)!)
    ];

    private static JsonObject Rule(string field = "icsQuelleId", string id = "school-calendar") =>
        new() { ["feld"] = field, ["id"] = id };

    private static JsonObject Book(JsonArray appointments, JsonArray? rules = null) => new()
    {
        ["termine"] = appointments.DeepClone(),
        ["einstellungen"] = new JsonObject
        {
            ["regional"] = new JsonObject { ["timeZone"] = "UTC" },
            ["sicherheit"] = new JsonObject { ["erinnernTrotzKennwort"] = true },
            ["erinnerung"] = new JsonObject
            {
                ["an"] = true, ["vorlauf"] = 0, ["verpasste"] = false,
                ["schulferienQuellen"] = rules?.DeepClone() ?? new JsonArray()
            }
        }
    };

    internal static Task RunAsync()
    {
        SourceVectors();
        ActualIcsImport();
        AlarmKindsAndChanges();
        SavedDelivery();
        return Task.CompletedTask;
    }

    private static string ReadFixture(string marker)
    {
        var configured = Environment.GetEnvironmentVariable("MAGNOLIE_TEST_SOURCE_ROOT");
        var starts = string.IsNullOrWhiteSpace(configured)
            ? new[] { Directory.GetCurrentDirectory(), AppContext.BaseDirectory } : new[] { configured };
        foreach (var start in starts)
            for (DirectoryInfo? directory = new(Path.GetFullPath(start)); directory is not null; directory = directory.Parent)
                foreach (var relative in new[] { marker, "shared/" + marker })
                {
                    var file = Path.Combine(directory.FullName, relative);
                    if (File.Exists(file)) return File.ReadAllText(file);
                }
        throw new FileNotFoundException($"School holiday fixture is missing from checkout or standalone source: {marker}");
    }

    private static void SourceVectors()
    {
        const string marker = "contracts/fixtures/holiday-reminder-sources-161.json";
        using var vectors = JsonDocument.Parse(ReadFixture(marker));
        var sourceCount = 0;
        foreach (var test in vectors.RootElement.GetProperty("sourceCases").EnumerateArray())
        {
            var actual = SchoolHolidayReminderSources.Source(test.GetProperty("item"));
            var expected = test.GetProperty("expectedSource");
            TestAssert.That(expected.ValueKind == JsonValueKind.Null ? actual is null :
                actual is { } source && source.Field == expected.GetProperty("feld").GetString() &&
                source.Id == expected.GetProperty("id").GetString(), $"Source identity: {test.GetProperty("name").GetString()}");
            sourceCount++;
        }
        var matchCount = 0;
        foreach (var test in vectors.RootElement.GetProperty("matchCases").EnumerateArray())
        {
            var root = Book(new JsonArray(), JsonNode.Parse(test.GetProperty("rules").GetRawText()) as JsonArray);
            // Preserve malformed non-array rule inputs for the negative vectors.
            root["einstellungen"]!["erinnerung"]!["schulferienQuellen"] = JsonNode.Parse(test.GetProperty("rules").GetRawText());
            using var document = JsonDocument.Parse(root.ToJsonString());
            var actual = SchoolHolidayReminderSources.Create(document.RootElement)(test.GetProperty("item"));
            TestAssert.That(actual == test.GetProperty("expectedMatch").GetBoolean(),
                $"Source match: {test.GetProperty("name").GetString()}");
            matchCount++;
        }
        TestAssert.That(sourceCount > 0 && matchCount > 0, "The shared source policy vectors were empty.");
        Console.WriteLine($"School holiday sources: {sourceCount} shared identity vectors, {matchCount} shared match vectors.");
    }

    private static void ActualIcsImport()
    {
        const string marker = "magnolie-organizer/pruefungen/fixtures/openholidays-schulferien-bw-2026.ics";
        var text = ReadFixture(marker);
        var imported = ExchangeCodec.ParseIcs(text, "school-calendar", TimeZoneInfo.Utc);
        TestAssert.That(imported.Termine.Count == 7 && imported.FehlerhafteTermine == 0 && imported.Uebersprungen == 0,
            "The original OpenHolidays ICS fixture was not fully imported by the native Windows parser.");
        var unchanged = imported.Termine.ToJsonString();
        var ordinary = Book(imported.Termine);
        var chosen = Book(imported.Termine, new JsonArray(Rule()));
        // A private appointment with the same title and category is still an
        // ordinary appointment when its actual source was not selected.
        var privateCopy = imported.Termine[3]!.DeepClone();
        privateCopy["uid"] = "private-copy";
        privateCopy["icsQuelleId"] = "private-calendar";
        chosen["termine"]!.AsArray().Add(privateCopy);
        chosen["feiertage"] = new JsonArray(new JsonObject
        {
            ["art"] = "school-holiday", ["von"] = "2026-07-30", ["bis"] = "2026-09-12", ["name"] = "Native school holidays"
        });
        foreach (var (name, project) in Projections)
        {
            var preparedOrdinary = project(ordinary.ToJsonString());
            var preparedChosen = project(chosen.ToJsonString());
            foreach (var item in imported.Termine.OfType<JsonObject>())
            {
                var now = DateTime.SpecifyKind(DateTime.ParseExact(item["datum"]!.GetValue<string>(), "yyyy-MM-dd",
                    CultureInfo.InvariantCulture).AddHours(8), DateTimeKind.Utc);
                TestAssert.That(ReminderScheduler.DueAppointments(preparedOrdinary, now).Count == 1,
                    $"{name}: unselected ICS import lost its existing reminder behavior.");
                var expected = item["datum"]!.GetValue<string>() == "2026-07-30" ? 1 : 0;
                TestAssert.That(ReminderScheduler.DueAppointments(preparedChosen, now).Count == expected,
                    $"{name}: source selection failed for {item["titel"]} or changed the other calendar.");
            }
            if (name != "direct")
            {
                using var projected = JsonDocument.Parse(preparedChosen);
                TestAssert.That(projected.RootElement.GetProperty("termine").GetArrayLength() == 1 &&
                    !projected.RootElement.GetProperty("einstellungen").GetProperty("erinnerung").TryGetProperty("schulferienQuellen", out _),
                    $"{name}: filtered school entries or the source registry leaked into the reminder projection.");
            }
        }
        TestAssert.That(imported.Termine.ToJsonString() == unchanged && chosen["termine"]!.AsArray().Count == 8,
            "Reminder policy modified imported appointments instead of filtering only the projection.");
    }

    private static void AlarmKindsAndChanges()
    {
        const string text = """
            BEGIN:VCALENDAR
            VERSION:2.0
            BEGIN:VEVENT
            UID:source-alarm-fixture
            SUMMARY:Sommerferien
            CATEGORIES:School
            DTSTART;VALUE=DATE:20260730
            DTEND;VALUE=DATE:20260803
            X-MAGNOLIE-ERINNERUNG-TAGE:1
            BEGIN:VALARM
            ACTION:DISPLAY
            TRIGGER;VALUE=DATE-TIME:20260728T103017Z
            END:VALARM
            BEGIN:VALARM
            ACTION:DISPLAY
            TRIGGER:-PT60M
            END:VALARM
            END:VEVENT
            END:VCALENDAR
            """;
        var imported = ExchangeCodec.ParseIcs(text, "school-calendar", TimeZoneInfo.Utc);
        TestAssert.That(imported.Termine.Count == 1 && imported.FehlerhafteTermine == 0, "The alarm fixture did not import.");
        var chosen = Book(imported.Termine, new JsonArray(Rule()));
        var before = chosen.ToJsonString();
        var removed = chosen.DeepClone().AsObject();
        removed["einstellungen"]!["erinnerung"]!["schulferienQuellen"] = new JsonArray();
        var changed = chosen.DeepClone().AsObject();
        changed["termine"]![0]!["icsQuelleId"] = "different-calendar";
        var alias = changed.DeepClone().AsObject();
        alias["termine"]![0]!["syncKalenderUid"] = "school-calendar";
        alias["einstellungen"]!["erinnerung"]!["schulferienQuellen"] = new JsonArray(Rule("syncKalenderUid"));
        var sameIdOtherField = changed.DeepClone().AsObject();
        sameIdOtherField["termine"]![0]!["icsQuelleId"] = "school-calendar";
        sameIdOtherField["einstellungen"]!["erinnerung"]!["schulferienQuellen"] = new JsonArray(Rule("syncKalenderUid"));
        foreach (var (name, project) in Projections)
        foreach (var now in new[]
        {
            new DateTime(2026, 7, 28, 10, 30, 17, DateTimeKind.Utc), // absolute VALARM
            new DateTime(2026, 7, 29, 8, 0, 0, DateTimeKind.Utc), // individual lead
            new DateTime(2026, 7, 30, 7, 0, 0, DateTimeKind.Utc), // relative VALARM
            new DateTime(2026, 7, 30, 8, 0, 0, DateTimeKind.Utc) // standard
        })
        {
            TestAssert.That(ReminderScheduler.DueAppointments(project(before), now).Count == 0,
                $"{name}: selected source scheduled an alarm at {now:O}.");
            foreach (var (label, other) in new[] { ("removed", removed), ("changed", changed), ("alias", alias), ("other field", sameIdOtherField) })
                TestAssert.That(ReminderScheduler.DueAppointments(project(other.ToJsonString()), now).Count > 0,
                    $"{name}/{label}: source scope incorrectly suppressed a normal alarm at {now:O}.");
        }
        TestAssert.That(chosen.ToJsonString() == before, "Filtering altered the user's stored source settings or appointment.");
    }

    private static void SavedDelivery()
    {
        var directory = Directory.CreateTempSubdirectory("magnolie-school-source-");
        try
        {
            var imported = ExchangeCodec.ParseIcs("BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:VEVENT\nUID:school\n" +
                "SUMMARY:School holidays\nDTSTART;VALUE=DATE:20260730\nDTEND;VALUE=DATE:20260913\nEND:VEVENT\nEND:VCALENDAR",
                "school-calendar", TimeZoneInfo.Utc);
            var privateItem = imported.Termine[0]!.DeepClone();
            privateItem["uid"] = "private"; privateItem["icsQuelleId"] = "private-calendar";
            imported.Termine.Add(privateItem);
            var book = Book(imported.Termine, new JsonArray(Rule()));
            var now = new DateTime(2026, 7, 30, 8, 0, 0, DateTimeKind.Utc);
            foreach (var (name, project) in Projections)
            {
                var path = Path.Combine(directory.FullName, name + ".json");
                var notices = new List<ReminderNotice>();
                using (var scheduler = new ReminderScheduler(path, notices.Add))
                {
                    scheduler.UpdateData(project(book.ToJsonString()));
                    scheduler.RunOnce(now);
                    TestAssert.That(notices.Count == 1 && File.Exists(path), $"{name}: private reminder was not delivered and persisted alone.");
                }
                notices.Clear();
                using (var restarted = new ReminderScheduler(path, notices.Add))
                {
                    restarted.UpdateData(project(book.ToJsonString()));
                    restarted.RunOnce(now.AddMinutes(1));
                    TestAssert.That(notices.Count == 0, $"{name}: restarting repeated a private reminder or revived selected school data.");
                    var allowed = book.DeepClone().AsObject();
                    allowed["einstellungen"]!["erinnerung"]!["schulferienQuellen"] = new JsonArray();
                    restarted.UpdateData(project(allowed.ToJsonString()));
                    restarted.RunOnce(now.AddMinutes(2));
                    TestAssert.That(notices.Count == 1, $"{name}: removing a source selection could not restore its normal reminder.");
                }
                using var reread = JsonDocument.Parse(File.ReadAllText(path));
                TestAssert.That(reread.RootElement.GetProperty("reported").GetArrayLength() == 2,
                    $"{name}: delivery evidence no longer distinguishes the two calendar sources.");
            }
        }
        finally { directory.Delete(recursive: true); }
    }
}
