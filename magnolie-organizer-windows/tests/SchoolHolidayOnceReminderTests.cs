using System.Globalization;
using System.Text.Json;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class SchoolHolidayOnceReminderTests
{
    private static int assertions;
    private static readonly DateTime July = new(2026, 7, 30, 8, 0, 0, DateTimeKind.Utc);
    private static readonly (string Name, Func<string, string> Apply)[] Projections =
    [
        ("direct", text => text),
        ("runtime", ReminderScheduler.SelectRuntimeData),
        ("background", text => ReminderScheduler.SelectBackgroundData(text)!)
    ];
    private static void Check(bool value, string message) { assertions++; TestAssert.That(value, message); }
    private static JsonObject Row(string uid = "summer", string source = "school") => new()
    {
        ["id"] = "local-id", ["uid"] = uid, ["icsQuelleId"] = source,
        ["datum"] = "2026-07-30", ["endDatum"] = "2026-08-03", ["zeit"] = "", ["endZeit"] = "",
        ["titel"] = "Sommerferien", ["standardErinnerung"] = true
    };
    private static JsonObject Book(params JsonObject[] appointments) => new()
    {
        ["termine"] = new JsonArray(appointments.Select(row => (JsonNode)row.DeepClone()).ToArray()),
        ["einstellungen"] = new JsonObject
        {
            ["regional"] = new JsonObject { ["timeZone"] = "UTC" },
            ["ort"] = new JsonObject { ["land"] = "DE", ["region"] = "DE-BW", ["ferien"] = true },
            ["sicherheit"] = new JsonObject { ["erinnernTrotzKennwort"] = true },
            ["erinnerung"] = new JsonObject
            {
                ["an"] = true, ["vorlauf"] = 0, ["verpasste"] = false, ["schulferienEinmal"] = true,
                ["schulferienQuellen"] = new JsonArray(new JsonObject { ["feld"] = "icsQuelleId", ["id"] = "school" })
            }
        }
    };
    private static JsonObject Reminder(JsonObject book) => book["einstellungen"]!["erinnerung"]!.AsObject();
    private static (string Key, DateTime Start, DateTime Due)[] Due(JsonObject book, DateTime? now = null, Func<string, string>? project = null) =>
        ReminderScheduler.DueAppointments((project ?? (text => text))(book.ToJsonString()), now ?? July).ToArray();

    internal static Task RunAsync()
    {
        assertions = 0;
        Identities();
        ImportedPeriods();
        NativePeriods();
        Recurrences();
        Persistence();
        CorruptionAndFailures();
        Console.WriteLine($"School holiday once: {assertions} assertions.");
        return Task.CompletedTask;
    }

    private static void Identities()
    {
        Check(SchoolHolidayOnceReminders.Key("v1", "import", "icsQuelleId", "férias😀", "uid", "Sommer:1", "") ==
            "school-holiday-once:e7474fb5b976c1c1b775ff2c1e18945e8fa6eded0f809f669a4accc8694ca357",
            "UTF-8 length framing differs from the independent Python SHA-256 vector.");
        Check(SchoolHolidayOnceReminders.Key("ab", "c") != SchoolHolidayOnceReminders.Key("a", "bc"), "Ambiguous identity framing.");
        foreach (var value in new[] { "", "\u0000", "x\u007f", new string('x', 2049), "\ud800", "\udc00" })
            Check(!SchoolHolidayOnceReminders.ValidId(value), "Malformed once ID accepted.");
        Check(SchoolHolidayOnceReminders.ValidId(" férias😀 "), "Exact Unicode identity was trimmed or rejected.");
        var baseline = Due(Book(Row())).Single().Key;
        var renamed = Row(); renamed["id"] = "reimport-new-local-id"; renamed["titel"] = "Summer break";
        Check(Due(Book(renamed)).Single().Key == baseline, "Display/local identity changed the period receipt.");
        renamed["datum"] = "2026-07-31"; renamed["endDatum"] = "2026-08-04";
        Check(Due(Book(renamed), July.AddDays(1)).Single().Key == baseline, "Date correction changed the non-series identity.");
        renamed = Row(); renamed.Remove("icsQuelleId"); renamed["syncKalenderUid"] = "school";
        var differentField = Book(renamed);
        Reminder(differentField)["schulferienQuellen"] = new JsonArray(new JsonObject { ["feld"] = "syncKalenderUid", ["id"] = "school" });
        Check(Due(differentField).Single().Key != baseline, "Same text in another source field reused a receipt.");
        var selectedOther = Book(Row(source: "other"));
        Reminder(selectedOther)["schulferienQuellen"] = new JsonArray(new JsonObject { ["feld"] = "icsQuelleId", ["id"] = "other" });
        Check(Due(selectedOther).Single().Key != baseline, "Another source reused a receipt.");
    }

    private static void ImportedPeriods()
    {
        foreach (var (name, project) in Projections)
        {
            var book = Book(Row());
            Check(Due(book, project: project).Length == 1, name + ": one multi-day period was not scheduled.");
            Check(Due(book, July.AddDays(1), project).Length == 0, name + ": a following day generated a daily alarm.");
            Reminder(book)["schulferienEinmal"] = false;
            Check(Due(book, project: project).Length == 0, name + ": default silent policy was bypassed.");
            Reminder(book).Remove("schulferienEinmal");
            Check(Due(book, project: project).Length == 0, name + ": legacy setting enabled once.");
            book = Book(Row(), Row(source: "private"));
            Check(Due(book, project: project).Length == 2, name + ": private same-title reminder changed: " + string.Join(", ", Due(book, project: project).Select(row => row.Key)));
            var day = Row(); day["endDatum"] = "2026-07-30";
            book = Book(day);
            Check(Due(book, project: project).Length == 0, name + ": single daily UID was promoted to a period.");
            var rows = Enumerable.Range(0, 3).Select(index =>
            {
                var row = Row("day-" + index); row["datum"] = $"2026-07-{30 + index:00}";
                if (index == 2) row["datum"] = "2026-08-01";
                row["endDatum"] = row["datum"]!.DeepClone();
                row["schulferienPeriode"] = new JsonObject { ["id"] = "shared-period", ["von"] = "2026-07-30", ["bis"] = "2026-08-01" };
                return row;
            }).ToArray();
            book = Book(rows);
            Check(Due(book, project: project).Length == 1, name + ": explicit daily grouping did not deduplicate.");
            book["termine"]![1]!["schulferienPeriode"]!["bis"] = "2026-08-02";
            Check(Due(book, project: project).Length == 0, name + ": contradictory period boundaries were accepted.");
            book = Book(Row(), Row());
            book["termine"]![1]!["endDatum"] = "2026-08-04";
            Check(Due(book, project: project).Length == 0, name + ": contradictory UID period boundaries were accepted.");
            foreach (var uid in new JsonNode?[] { null, JsonValue.Create(3), JsonValue.Create(""), JsonValue.Create("x\n") })
            {
                var row = Row(); row["uid"] = uid?.DeepClone();
                Check(Due(Book(row), project: project).Length == 0, name + ": invalid UID classified.");
            }
            foreach (var field in new[] { "zeit", "endZeit" })
            {
                var row = Row(); row[field] = "09:00";
                Check(Due(Book(row), project: project).Length == 0, name + ": timed source row classified as all-day period.");
            }
            var invalid = Row(); invalid["schulferienUidUngueltig"] = true;
            Check(Due(Book(invalid), project: project).Length == 0, name + ": normalized invalid UID marker lost.");
            invalid = Row(); invalid["icsStatus"] = "CANCELLED";
            Check(Due(Book(invalid), project: project).Length == 0, name + ": cancelled period scheduled.");
            invalid = Row(); invalid["schulferienPeriode"] = null;
            Check(Due(Book(invalid), project: project).Length == 0, name + ": invalid explicit metadata fell back to the UID.");
            invalid = Row(); invalid["schulferienPeriode"] = new JsonObject { ["id"] = "group", ["von"] = "2026-07-01", ["bis"] = "2026-07-10" };
            Check(Due(Book(invalid), project: project).Length == 0, name + ": unrelated row granted an explicit period.");
            invalid["schulferienPeriode"] = new JsonObject { ["id"] = "group", ["von"] = "2026-07-30", ["bis"] = "2026-08-03" };
            invalid["icsRoundtrip"] = new JsonArray("DTSTART;VALUE=DATE:20269999", "DTEND;VALUE=DATE:20260804");
            Check(Due(Book(invalid), project: project).Length == 0, name + ": malformed raw ICS date authorized an explicit period.");
            var privateRow = Row(); privateRow["vertraulich"] = true;
            Check(Due(Book(privateRow), project: project).Length == (name == "background" ? 0 : 1), name + ": confidentiality policy changed.");
            privateRow = Row(); privateRow["icsRoundtrip"] = new JsonArray("CLASS:PRIVATE");
            Check(Due(Book(privateRow), project: project).Length == (name == "background" ? 0 : 1), name + ": raw confidentiality did not protect the background copy.");
            var lead = Book(Row()); Reminder(lead)["vorlauf"] = 15;
            Check(Due(lead, July.AddMinutes(-16), project).Length == 0 && Due(lead, July.AddMinutes(-15), project).Length == 1,
                name + ": configured lead time is not honored.");
        }
        var fixture = ReadFixture("magnolie-organizer/pruefungen/fixtures/openholidays-schulferien-bw-2026.ics");
        var imported = ExchangeCodec.ParseIcs(fixture, "school", TimeZoneInfo.Utc);
        Check(imported.Termine.Count == 7, "Actual historical ICS fixture did not parse.");
        var actual = Book(); actual["termine"] = imported.Termine.DeepClone();
        var original = actual.ToJsonString();
        foreach (var (_, project) in Projections)
            Check(Due(actual, project: project).Length == 1, "The real ICS summer period was not scheduled once.");
        Check(actual.ToJsonString() == original, "Projection changed imported calendar data or alarms.");
    }

    private static JsonObject Native(string id = "provider-period") => new()
    {
        ["id"] = "cache-local-id", ["ferienPeriodenId"] = id, ["von"] = "2026-07-30", ["bis"] = "2026-08-03",
        ["name"] = "Sommerferien", ["art"] = "school-holiday", ["providerType"] = "School",
        ["temporalScope"] = "FullDay", ["country"] = "DE", ["regions"] = new JsonArray("DE-BW")
    };

    private static void NativePeriods()
    {
        foreach (var (name, project) in Projections)
        {
            var book = Book(); book["feiertage"] = new JsonArray(Native());
            var key = Due(book, project: project).Single().Key;
            Check(Due(book, project: project).Length == 1, name + ": native period without appointments missing.");
            var second = Native(); second["name"] = "Summer break";
            book["feiertage"]!.AsArray().Add(second);
            Check(Due(book, project: project).Length == 1, name + ": repeated provider/year retrieval generated two alarms.");
            second["bis"] = "2026-08-04";
            Check(Due(book, project: project).Length == 0, name + ": contradictory provider period accepted.");
            book["feiertage"] = new JsonArray(Native());
            book["feiertage"]![0]!["id"] = "different-local-cache-id";
            Check(Due(book, project: project).Single().Key == key, name + ": cache ID controlled the receipt.");
            foreach (var (field, value) in new[] { ("art", "public-holiday"), ("providerType", "BackToSchool"),
                         ("temporalScope", "HalfDay"), ("country", "AT"), ("ferienPeriodenId", "") })
            {
                var bad = Book(); var row = Native(); row[field] = value; bad["feiertage"] = new JsonArray(row);
                Check(Due(bad, project: project).Length == 0, name + ": invalid native " + field + " was scheduled.");
            }
            book["einstellungen"]!["ort"]!["region"] = "DE-SN";
            Check(Due(book, project: project).Length == 0, name + ": old region cache scheduled.");
            book["einstellungen"]!["ort"]!["alleRegionen"] = true;
            Check(Due(book, project: project).Single().Key == key, name + ": selected regions changed period identity.");
            book["einstellungen"]!["ort"]!["ferien"] = false;
            Check(Due(book, project: project).Length == 0, name + ": disabled native school data scheduled.");
            foreach (var malformed in new JsonNode?[] { JsonValue.Create("DE-BW"), new JsonArray("AT-1"), new JsonArray(5), new JsonArray("DE-BW", "bad-code") })
            {
                var invalid = Native(); invalid["nationwide"] = true; invalid["regions"] = malformed?.DeepClone();
                var bad = Book(); bad["feiertage"] = new JsonArray(invalid);
                Check(Due(bad, project: project).Length == 0, name + ": nationwide flag overrode malformed regional evidence.");
            }
            foreach (var originField in new[] { "sourceId", "sourceRevision", "sourceRecordId", "sourceScope" })
            {
                var invalid = Native(); invalid[originField] = "incomplete";
                var bad = Book(); bad["feiertage"] = new JsonArray(invalid);
                Check(Due(bad, project: project).Length == 0, name + ": stronger incomplete native origin granted a fallback.");
            }
            var marked = Native(); marked["schulferienHerkunftUngueltig"] = true;
            var markedBook = Book(); markedBook["feiertage"] = new JsonArray(marked);
            Check(Due(markedBook, project: project).Length == 0, name + ": saved invalid origin marker was ignored.");
            marked = Native(); marked["schulferienZeitraumUngueltig"] = true;
            markedBook["feiertage"] = new JsonArray(Native(), marked);
            Check(Due(markedBook, project: project).Length == 0, name + ": repaired native dates failed to poison the known period.");
        }
        using var provider = JsonDocument.Parse("""
            [{"id":"actual-provider-id","name":[{"language":"DE","text":"Sommerferien"}],"startDate":"2026-07-30",
              "endDate":"2026-08-03","nationwide":false,"subdivisions":[{"code":"DE-BW"}],"type":"School","temporalScope":"FullDay"}]
            """);
        var parsed = OpenHolidayData.Parse(provider.RootElement, "school-holiday", "DE", "DE-BW", "Baden-Württemberg", "DE");
        Check(parsed.Single().ferienPeriodenId == "actual-provider-id", "Native provider ID was not preserved.");
        foreach (var (field, value) in new (string, string?)[]
        {
            ("startDate", "2026-07-30T00:00:00"), ("endDate", "2026-02-31"), ("endDate", "2026-07-01"),
            ("endDate", null), ("type", null), ("temporalScope", null), ("id", "")
        })
        {
            var invalid = JsonNode.Parse(provider.RootElement.GetRawText())!.AsArray();
            if (value is null) invalid[0]!.AsObject().Remove(field); else invalid[0]![field] = value;
            using var invalidDocument = JsonDocument.Parse(invalid.ToJsonString());
            Check(OpenHolidayData.Parse(invalidDocument.RootElement, "school-holiday", "DE", "DE-BW", "", "DE")
                .All(row => row.ferienPeriodenId is null), "Provider display fallback invented a valid once identity for " + field);
        }
        var nativeBook = Book(); nativeBook["feiertage"] = JsonSerializer.SerializeToNode(parsed);
        Check(Due(nativeBook).Length == 1, "Actual parsed provider result did not reach once scheduling.");
        nativeBook["einstellungen"]!["regional"]!["timeZone"] = "America/Los_Angeles";
        Check(Due(nativeBook, new DateTime(2026, 7, 30, 15, 0, 0, DateTimeKind.Utc)).Length == 1,
            "All-day period 08:00 was interpreted as UTC instead of organizer-local time.");
    }

    private static void Recurrences()
    {
        const string ics = """
            BEGIN:VCALENDAR
            VERSION:2.0
            BEGIN:VEVENT
            UID:annual-school-period
            DTSTART;VALUE=DATE:20260730
            DTEND;VALUE=DATE:20260804
            RRULE:FREQ=YEARLY;COUNT=3
            SUMMARY:Sommerferien
            END:VEVENT
            END:VCALENDAR
            """;
        foreach (var (name, project) in Projections)
        {
            var book = Book(); book["termine"] = ExchangeCodec.ParseIcs(ics, "school", TimeZoneInfo.Utc).Termine;
            var first = Due(book, project: project).Single().Key;
            var next = Due(book, July.AddYears(1), project).Single().Key;
            Check(first != next, name + ": yearly period occurrences share a permanent receipt.");
            var shifted = ics.Replace("END:VCALENDAR", """
                BEGIN:VEVENT
                UID:annual-school-period
                RECURRENCE-ID;VALUE=DATE:20270730
                DTSTART;VALUE=DATE:20270802
                DTEND;VALUE=DATE:20270807
                SUMMARY:Changed school period
                END:VEVENT
                END:VCALENDAR
                """);
            book["termine"] = ExchangeCodec.ParseIcs(shifted, "school", TimeZoneInfo.Utc).Termine;
            // A saved book can reach the scheduler without passing through the
            // file parser in this process. Remove its derived linkage and let
            // the actual scheduler perform source-qualified reconciliation.
            foreach (var row in book["termine"]!.AsArray().OfType<JsonObject>())
                if (!(row["icsRoundtrip"] as JsonArray ?? []).Any(line => line!.ToString().StartsWith("RECURRENCE-ID")))
                {
                    row.Remove("icsAusnahmen"); row.Remove("icsRangeOverrides");
                    if (row["icsRoundtrip"] is JsonArray raw)
                        foreach (var line in raw.Where(line => line!.ToString().StartsWith("EXDATE")).ToArray()) raw.Remove(line);
                }
            Check(Due(book, July.AddYears(1), project).Length == 0, name + ": replaced occurrence remained scheduled.");
            Check(Due(book, July.AddYears(1).AddDays(3), project).Single().Key == next,
                name + ": moved RECURRENCE-ID lost its original occurrence receipt.");
            var rawUidBook = book.DeepClone().AsObject();
            foreach (var row in rawUidBook["termine"]!.AsArray().OfType<JsonObject>())
            {
                row["uid"] = "local-" + row["datum"]!.ToString(); row.Remove("icsSerienUid");
                row["icsRoundtrip"]!.AsArray().Add("UID:annual-school-period");
            }
            Check(Due(rawUidBook, July.AddYears(1), project).Length == 0,
                name + ": exact raw UID did not link the moved exception to its master.");
            Check(Due(rawUidBook, July.AddYears(1).AddDays(3), project).Single().Key == next,
                name + ": local UID shadowed the provider's raw UID identity.");
            var projected = JsonNode.Parse(project(book.ToJsonString()))!;
            if (name != "direct")
            {
                Check(projected["schulferienSerien"]!.AsArray().Count > 0, name + ": permanent series projection missing.");
                var serialized = projected["schulferienSerien"]!.ToJsonString();
                Check(!serialized.Contains("icsQuelleId") && !serialized.Contains("annual-school-period"),
                    name + ": source identity leaked into series projection.");
            }
            var otherMaster = ExchangeCodec.ParseIcs(ics, "other-school", TimeZoneInfo.Utc).Termine[0]!.DeepClone();
            book["termine"]!.AsArray().Add(otherMaster);
            Reminder(book)["schulferienQuellen"]!.AsArray().Add(new JsonObject { ["feld"] = "icsQuelleId", ["id"] = "other-school" });
            Check(Due(book, July.AddYears(1), project).Length == 1, name + ": exception cancelled another selected source's master.");

            var privateMoved = shifted.Replace("SUMMARY:Changed school period", "SUMMARY:Private moved period\nCLASS:PRIVATE");
            var privateBook = Book(); privateBook["termine"] = ExchangeCodec.ParseIcs(privateMoved, "school", TimeZoneInfo.Utc).Termine;
            foreach (var row in privateBook["termine"]!.AsArray().OfType<JsonObject>())
                if (!(row["icsRoundtrip"] as JsonArray ?? []).Any(line => line!.ToString().StartsWith("RECURRENCE-ID")))
                {
                    row.Remove("icsAusnahmen");
                    if (row["icsRoundtrip"] is JsonArray raw)
                        foreach (var line in raw.Where(line => line!.ToString().StartsWith("EXDATE")).ToArray()) raw.Remove(line);
                }
            Check(Due(privateBook, July.AddYears(1), project).Length == 0,
                name + ": hidden detached exception revived the master's original date.");
            Check(Due(privateBook, July.AddYears(1).AddDays(3), project).Length == (name == "background" ? 0 : 1),
                name + ": detached exception confidentiality was not respected.");

            var privateRange = privateMoved.Replace("RECURRENCE-ID;VALUE=DATE:20270730",
                "RECURRENCE-ID;VALUE=DATE;RANGE=THISANDFUTURE:20270730");
            privateBook["termine"] = ExchangeCodec.ParseIcs(privateRange, "school", TimeZoneInfo.Utc).Termine;
            var rangeProjection = project(privateBook.ToJsonString());
            Check(Due(privateBook, project: project).Length == 1, name + ": later private range removed an earlier public period.");
            Check(Due(privateBook, July.AddYears(2).AddDays(3), project).Length == (name == "background" ? 0 : 1),
                name + ": private range inherited into public future reminders.");
            Check(name != "background" || !rangeProjection.Contains("Private moved period"),
                name + ": private range title leaked into reduced cleartext data.");
            // Some saved books carry confidentiality only as the normalized
            // boolean; old master range blocks may lack the raw CLASS line.
            foreach (var row in privateBook["termine"]!.AsArray().OfType<JsonObject>())
            {
                if (row["icsRoundtrip"] is JsonArray raw)
                    foreach (var line in raw.Where(line => line!.ToString().StartsWith("CLASS:")).ToArray()) raw.Remove(line);
                if (row["icsRangeOverrides"] is JsonArray ranges)
                    foreach (var rawRange in ranges.OfType<JsonArray>())
                        foreach (var line in rawRange.Where(line => line!.ToString().StartsWith("CLASS:")).ToArray()) rawRange.Remove(line);
            }
            Check(Due(privateBook, July.AddYears(2).AddDays(3), project).Length == (name == "background" ? 0 : 1),
                name + ": normalized private range did not override its stored public block.");
            Check(name != "background" || !project(privateBook.ToJsonString()).Contains("Private moved period"),
                name + ": normalized private range content leaked into the background projection.");
        }
    }

    private static void Persistence()
    {
        foreach (var (name, project) in Projections)
        {
            var dir = Directory.CreateTempSubdirectory("magnolie-holiday-once-");
            try
            {
                var path = Path.Combine(dir.FullName, "state.json");
                var book = Book(Row());
                var notices = new List<ReminderNotice>();
                using (var scheduler = new ReminderScheduler(path, notice =>
                {
                    Check(File.ReadAllText(path).Contains(SchoolHolidayOnceReminders.Prefix), name + ": delivery preceded durable receipt.");
                    notices.Add(notice);
                }))
                {
                    scheduler.UpdateData(project(book.ToJsonString())); scheduler.RunOnce(July); scheduler.RunOnce(July);
                }
                Check(notices.Count == 1, name + ": first delivery repeated in one process.");
                book["termine"]![0]!["id"] = "reimported";
                book["termine"]![0]!["datum"] = "2026-10-30";
                book["termine"]![0]!["endDatum"] = "2026-11-03";
                using (var scheduler = new ReminderScheduler(path, notices.Add))
                {
                    var off = book.DeepClone().AsObject(); Reminder(off)["schulferienEinmal"] = false;
                    scheduler.UpdateData(project(off.ToJsonString())); scheduler.RunOnce(July.AddMonths(3));
                    scheduler.UpdateData(project(book.ToJsonString())); scheduler.RunOnce(July.AddMonths(3));
                }
                Check(notices.Count == 1, name + ": restart/date change/toggle revived delivered period.");
                using (var scheduler = new ReminderScheduler(path, notices.Add))
                {
                    var triggerPrune = Book(Row("next-period")); triggerPrune["termine"]![0]!["datum"] = "2026-10-30";
                    triggerPrune["termine"]![0]!["endDatum"] = "2026-11-03";
                    scheduler.UpdateData(project(triggerPrune.ToJsonString())); scheduler.RunOnce(July.AddMonths(3));
                }
                Check(notices.Count == 2, name + ": distinct later period did not deliver.");
                using var receipts = JsonDocument.Parse(File.ReadAllText(path));
                Check(receipts.RootElement.GetProperty("reported").EnumerateArray().Count(item => item.GetString()!.StartsWith(SchoolHolidayOnceReminders.Prefix)) == 2,
                    name + ": ten-day pruning erased a permanent period receipt.");
            }
            finally { dir.Delete(true); }
        }
    }

    private static void CorruptionAndFailures()
    {
        foreach (var corrupt in new[] { "broken-json", "{}", """{"reported":{}}""", """{"reported":[5]}""" })
        {
            var dir = Directory.CreateTempSubdirectory("magnolie-holiday-ledger-");
            try
            {
                var path = Path.Combine(dir.FullName, "state.json");
                File.WriteAllText(path, corrupt);
                File.WriteAllText(path + ".bak", """{"version":2,"reported":[],"reportedAt":{}}""");
                var notices = new List<ReminderNotice>();
                using var scheduler = new ReminderScheduler(path, notices.Add);
                scheduler.UpdateData(Book(Row(), Row(source: "private")).ToJsonString());
                scheduler.RunOnce(July);
                Check(notices.Count == 1 && scheduler.LastError is not null, "Damaged ledger revived once or stopped ordinary reminder.");
                Check(File.ReadAllText(path) == corrupt, "Damaged ledger evidence was overwritten.");
            }
            finally { dir.Delete(true); }
        }
        foreach (var stage in new[] { AtomicStore.WriteStage.TemporaryFlushed, AtomicStore.WriteStage.PrimaryReplaced })
        {
            var dir = Directory.CreateTempSubdirectory("magnolie-holiday-write-");
            try
            {
                var path = Path.Combine(dir.FullName, "state.json"); var fail = true;
                var store = new AtomicStore(checkpoint => { if (fail && checkpoint == stage) throw new IOException("Controlled receipt write failure"); });
                var notices = new List<ReminderNotice>();
                using (var scheduler = new ReminderScheduler(path, notices.Add, store))
                {
                    scheduler.UpdateData(Book(Row()).ToJsonString()); scheduler.RunOnce(July);
                    Check(notices.Count == 0, "One-time reminder delivered without a confirmed receipt write.");
                    fail = false; scheduler.RunOnce(July);
                    Check(notices.Count == (stage == AtomicStore.WriteStage.TemporaryFlushed ? 1 : 0),
                        "Write retry ignored whether the primary receipt already committed.");
                }
                using (var scheduler = new ReminderScheduler(path, notices.Add))
                { scheduler.UpdateData(Book(Row()).ToJsonString()); scheduler.RunOnce(July); }
                Check(notices.Count == (stage == AtomicStore.WriteStage.TemporaryFlushed ? 1 : 0),
                    "Restart repeated a definitely/possibly committed delivery.");
            }
            finally { dir.Delete(true); }
        }
    }

    private static string ReadFixture(string marker)
    {
        foreach (var start in new[] { Directory.GetCurrentDirectory(), AppContext.BaseDirectory })
            for (DirectoryInfo? directory = new(start); directory is not null; directory = directory.Parent)
                foreach (var relative in new[] { marker, "shared/" + marker })
                    if (File.Exists(Path.Combine(directory.FullName, relative)))
                        return File.ReadAllText(Path.Combine(directory.FullName, relative));
        throw new FileNotFoundException(marker);
    }
}
