using System.Text.Json;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class LegacyTimeExceptionTests
{
    private static JsonObject Legacy() => JsonNode.Parse("""
        {"id":"legacy-382","uid":"legacy-382","titel":"Legacy clocks",
         "datum":"2026-12-01","zeit":"09:00","endZeit":"09:30",
         "wiederholung":{"art":"weekly","intervall":1},
         "icsZusatzDaten":["2026-12-08"],
         "icsZusatzTermine":[{"datum":"2026-12-08","zeit":"15:00"},
                              {"datum":"2026-12-08","zeit":"15:00:01"}]}
        """)!.AsObject();

    private static JsonObject Exclusion(string clock) => new() { ["datum"] = "2026-12-08", ["zeit"] = clock };

    private static string[] Clocks(JsonNode item, DateTime? day = null)
    {
        var start = day ?? new DateTime(2026, 12, 8, 0, 0, 0, DateTimeKind.Utc);
        return CalendarRecurrence.Expand(JsonSerializer.SerializeToElement(item), start,
            start.AddDays(1).AddTicks(-1), TimeZoneInfo.Utc)
            .Select(value => value.Start.ToString("HH:mm:ss")).Order().ToArray();
    }

    private static void Roundtrip(JsonObject item, string[] expected, string label, DateTime? day = null)
    {
        var original = item.ToJsonString();
        TestAssert.That(Clocks(item, day).SequenceEqual(expected), label + ": wrong native occurrence set.");
        var written = ExchangeCodec.WriteIcs("ics-termine", JsonSerializer.SerializeToElement(new[] { item })).Text;
        var imported = ExchangeCodec.ParseIcs(written, "legacy-test", TimeZoneInfo.Utc).Termine;
        TestAssert.That(imported.Count == 1 && Clocks(imported[0]!, day).SequenceEqual(expected),
            label + ": native export/import changed the occurrence set.");
        TestAssert.That(item.ToJsonString() == original, label + ": original legacy record changed.");
    }

    internal static Task RunAsync()
    {
        foreach (var (clock, expected) in new[] {
            ("15:00", new[] { "09:00:00", "15:00:01" }),
            ("15:00:00", new[] { "09:00:00", "15:00:01" }),
            ("15:00:01", new[] { "09:00:00", "15:00:00" }),
            ("09:00", new[] { "15:00:00", "15:00:01" })
        })
        {
            var item = Legacy();
            item["icsAusnahmeTermine"] = new JsonArray(Exclusion(clock));
            Roundtrip(item, expected, clock);
        }
        var dated = Legacy();
        dated["icsAusnahmen"] = new JsonArray("2026-12-08");
        dated["icsAusnahmeTermine"] = new JsonArray(Exclusion("15:00"));
        Roundtrip(dated, [], "whole date still excludes every clock");

        var custom = Legacy();
        custom["wiederholung"] = JsonNode.Parse("""{"art":"custom","daten":["2026-12-08"]}""");
        custom["icsAusnahmeTermine"] = new JsonArray(Exclusion("15:00"));
        Roundtrip(custom, ["15:00:01"], "custom compatibility dates");

        var single = Legacy();
        single["wiederholung"] = JsonNode.Parse("""{"art":"none"}""");
        single["icsAusnahmeTermine"] = new JsonArray(Exclusion("15:00:01"));
        Roundtrip(single, ["15:00:00"], "additional clocks without RRULE");

        foreach (var allDay in new[] { false, true })
        {
            var fallback = Legacy();
            fallback["wiederholung"] = JsonNode.Parse("""{"art":"none"}""");
            fallback["icsZusatzDaten"] = new JsonArray();
            fallback["icsZusatzTermine"] = new JsonArray(new JsonObject { ["datum"] = "2026-12-08", ["zeit"] = "" });
            if (allDay) { fallback["zeit"] = ""; fallback["endZeit"] = ""; }
            var expected = new[] { allDay ? "00:00:00" : "09:00:00" };
            Roundtrip(fallback, expected, "empty clock inherits master " + allDay);
            var field = allDay ? "icsAusnahmen" : "icsAusnahmeTermine";
            fallback[field] = allDay ? new JsonArray("2026-12-08") : new JsonArray(Exclusion("09:00:00"));
            Roundtrip(fallback, [], "empty clock exclusion " + allDay);
            fallback[field] = new JsonArray();
            Roundtrip(fallback, expected, "empty clock restore " + allDay);
        }

        foreach (var form in new[] { "byday", "bysetpos" })
        {
            var ordinal = Legacy();
            ordinal["datum"] = "2026-01-13";
            ordinal["wiederholung"] = new JsonObject { ["art"] = "monthly", ["ordinal"] = 2,
                ["wochentag"] = "TU", ["intervall"] = 2, ["rruleForm"] = form };
            ordinal["icsZusatzDaten"] = new JsonArray();
            ordinal["icsZusatzTermine"] = new JsonArray(new JsonObject { ["datum"] = "2026-02-10", ["zeit"] = "15:00" });
            ordinal["icsAusnahmeTermine"] = new JsonArray(new JsonObject { ["datum"] = "2026-02-10", ["zeit"] = "15:00" });
            Roundtrip(ordinal, [], "ordinal interval skips intermediate month " + form,
                new DateTime(2026, 2, 10, 0, 0, 0, DateTimeKind.Utc));
            Roundtrip(ordinal, ["09:00:00"], "ordinal interval keeps next month " + form,
                new DateTime(2026, 3, 10, 0, 0, 0, DateTimeKind.Utc));
        }

        var seconds = Legacy();
        seconds["zeit"] = "09:00:01";
        seconds["endZeit"] = "09:30:01";
        seconds["icsAusnahmeTermine"] = new JsonArray(Exclusion("09:00:00"));
        Roundtrip(seconds, ["09:00:01", "15:00:00", "15:00:01"], "second precision base clock");

        var first = Legacy();
        first["datum"] = "2026-12-08";
        first["icsAusnahmeTermine"] = new JsonArray(Exclusion("09:00:00"), Exclusion("15:00"));
        Roundtrip(first, ["15:00:01"], "first occurrence excluded");
        first["icsAusnahmeTermine"]!.AsArray().RemoveAt(1);
        Roundtrip(first, ["15:00:00", "15:00:01"], "restore retains another exclusion");

        foreach (var (anchor, kind, day) in new[] {
            ("2026-01-29", "monthly", new DateTime(2026, 2, 28, 0, 0, 0, DateTimeKind.Utc)),
            ("2026-01-30", "monthly", new DateTime(2026, 2, 28, 0, 0, 0, DateTimeKind.Utc)),
            ("2026-01-31", "monthly", new DateTime(2026, 2, 28, 0, 0, 0, DateTimeKind.Utc)),
            ("2024-02-29", "yearly", new DateTime(2026, 2, 28, 0, 0, 0, DateTimeKind.Utc)),
            ("2024-02-29", "yearly", new DateTime(2028, 2, 29, 0, 0, 0, DateTimeKind.Utc))
        })
        {
            var item = Legacy();
            item["datum"] = anchor;
            item["wiederholung"] = new JsonObject { ["art"] = kind };
            var date = day.ToString("yyyy-MM-dd");
            item["icsZusatzDaten"] = new JsonArray(date);
            item["icsZusatzTermine"] = new JsonArray(new JsonObject { ["datum"] = date, ["zeit"] = "15:00" });
            item["icsAusnahmeTermine"] = new JsonArray(new JsonObject { ["datum"] = date, ["zeit"] = "15:00" });
            Roundtrip(item, ["09:00:00"], "native clamping " + anchor + "/" + date, day);
        }

        foreach (var clock in new[] { "00:00", "00:00:00" })
        {
            var allDay = Legacy();
            allDay["zeit"] = "";
            allDay["endZeit"] = "";
            allDay["icsZusatzDaten"] = new JsonArray();
            allDay["icsZusatzTermine"] = new JsonArray();
            allDay["icsAusnahmeTermine"] = new JsonArray(Exclusion(clock));
            Roundtrip(allDay, ["00:00:00"], "all-day ignores timed midnight exclusion " + clock);
        }

        CheckReminderPersistence();
        return Task.CompletedTask;
    }

    private static void CheckReminderPersistence()
    {
        var directory = Directory.CreateTempSubdirectory("magnolie-legacy-clocks-");
        try
        {
            var item = Legacy();
            item["icsAusnahmeTermine"] = new JsonArray(Exclusion("09:00"), Exclusion("15:00"));
            var book = new JsonObject
            {
                ["termine"] = new JsonArray(item),
                ["einstellungen"] = JsonNode.Parse("""
                    {"regional":{"timeZone":"UTC"},"sicherheit":{"erinnernTrotzKennwort":true},
                     "erinnerung":{"an":true,"vorlauf":0,"verpasste":true}}
                    """)
            };
            foreach (var projection in new[] { "direct", "runtime", "background" })
            {
                string Source() => projection switch {
                    "runtime" => ReminderScheduler.SelectRuntimeData(book.ToJsonString()),
                    "background" => ReminderScheduler.SelectBackgroundData(book.ToJsonString())!,
                    _ => book.ToJsonString()
                };
                var now = new DateTime(2026, 12, 8, 15, 0, 0, DateTimeKind.Utc);
                var path = Path.Combine(directory.FullName, projection + ".json");
                var notices = new List<ReminderNotice>();
                using (var scheduler = new ReminderScheduler(path, notices.Add))
                {
                    scheduler.UpdateData(Source());
                    scheduler.RunOnce(now);
                    TestAssert.That(notices.Count == 0, projection + ": deleted clock still fired.");
                    scheduler.RunOnce(now.AddSeconds(1));
                    TestAssert.That(notices.Count == 1 && File.Exists(path), projection + ": other second did not fire once.");
                }
                notices.Clear();
                using var restarted = new ReminderScheduler(path, notices.Add);
                restarted.UpdateData(Source());
                restarted.RunOnce(now.AddMinutes(1));
                TestAssert.That(notices.Count == 0, projection + ": unchanged clock repeated after restart.");
                item["icsAusnahmeTermine"]!.AsArray().RemoveAt(1);
                restarted.UpdateData(Source());
                restarted.RunOnce(now.AddMinutes(1));
                TestAssert.That(notices.Count == 1, projection + ": exact restore did not restore just the removed clock.");
                item["icsAusnahmeTermine"]!.AsArray().Add(Exclusion("15:00"));
            }
        }
        finally { directory.Delete(recursive: true); }
    }
}
