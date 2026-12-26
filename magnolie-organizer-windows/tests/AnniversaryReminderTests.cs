using System.Text.Json;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class AnniversaryReminderTests
{
    private static void CatchupWindow()
    {
        var zone = TimeZoneInfo.FindSystemTimeZoneById("Europe/Berlin");
        DateTime Utc(DateTime local) => TimeZoneInfo.ConvertTimeToUtc(local, zone);
        // Full hour matrix, including 00:00 and 23:00, for normal and
        // year-crossing occurrences and independent advance alarms.
        foreach (var day in new[] { new DateTime(2026, 5, 10), new DateTime(2026, 12, 31),
                     new DateTime(2027, 1, 1) })
        foreach (var hour in Enumerable.Range(0, 24))
        foreach (var lead in new[] { 0, 1, 2, 30 })
        {
            var start = day.AddHours(hour);
            var due = start.AddDays(-lead);
            var mode = lead == 0 ? "am-tag" : "vorlauf";
            var key = FormattableString.Invariant($"jahrestag:sample@{start:yyyyMMddHHmm}:{mode}");
            var json = JsonSerializer.Serialize(new
            {
                jahrestage = new[] { new { id = "sample", name = "Sample", datum = FormattableString.Invariant($"--{day:MM-dd}"), typ = "birthday" } },
                einstellungen = new
                {
                    regional = new { timeZone = "Europe/Berlin" },
                    erinnerung = new { verpasste = false, jahrestage = new { an = true, tage = lead, amTag = false, stunde = hour } }
                }
            });
            using var document = JsonDocument.Parse(json);
            var root = document.RootElement;
            var reminder = root.GetProperty("einstellungen").GetProperty("erinnerung");
            foreach (var (offset, expected) in new[]
            {
                (TimeSpan.FromTicks(-1), false), (TimeSpan.Zero, true),
                (TimeSpan.FromHours(14) - TimeSpan.FromTicks(1), true),
                (TimeSpan.FromHours(14), true), (TimeSpan.FromHours(14) + TimeSpan.FromTicks(1), false),
                (TimeSpan.FromHours(24), false), (TimeSpan.FromHours(72), false)
            })
            {
                var entries = ReminderScheduler.DueAnniversaries(root, reminder, Utc(due.Add(offset)));
                TestAssert.That(entries.Count == (expected ? 1 : 0), $"Anniversary catch-up: {key}, {offset}.");
                if (expected)
                    TestAssert.That(entries[0] == (key, start, due), $"Anniversary receipt or coordinates changed: {key}.");
            }
        }

        // Both alarms enabled: do not deliver an expired advance alarm when
        // the independent on-day alarm becomes due.
        using var both = JsonDocument.Parse("""
            {"jahrestage":[{"id":"both","name":"Sample","datum":"--01-01","typ":"birthday"}],
             "einstellungen":{"regional":{"timeZone":"Europe/Berlin"},"erinnerung":{"jahrestage":{"an":true,"tage":1,"amTag":true,"stunde":23}}}}
            """);
        var bothRoot = both.RootElement;
        var bothReminder = bothRoot.GetProperty("einstellungen").GetProperty("erinnerung");
        var onDay = new DateTime(2027, 1, 1, 23, 0, 0);
        var bothEntries = ReminderScheduler.DueAnniversaries(bothRoot, bothReminder, Utc(onDay));
        TestAssert.That(bothEntries.Count == 1 && bothEntries[0].Key == "jahrestag:both@202701012300:am-tag",
            "Expired advance alarm must not be delivered with the on-day alarm.");

        // Linux uses wall-clock hours, including the spring/fall clock changes.
        foreach (var day in new[] { new DateTime(2026, 3, 29), new DateTime(2026, 10, 25) })
        {
            using var dst = JsonDocument.Parse(JsonSerializer.Serialize(new
            {
                jahrestage = new[] { new { id = "dst", datum = FormattableString.Invariant($"--{day:MM-dd}") } },
                einstellungen = new { regional = new { timeZone = "Europe/Berlin" },
                    erinnerung = new { jahrestage = new { an = true, tage = 0, stunde = 0 } } }
            }));
            var root = dst.RootElement;
            var reminder = root.GetProperty("einstellungen").GetProperty("erinnerung");
            TestAssert.That(ReminderScheduler.DueAnniversaries(root, reminder, Utc(day.AddHours(14))).Count == 1,
                "Anniversary must remain due at 14 local hours across a clock change.");
            TestAssert.That(ReminderScheduler.DueAnniversaries(root, reminder, Utc(day.AddHours(14).AddTicks(1))).Count == 0,
                "Anniversary must expire after 14 local hours across a clock change.");
        }

        // Ordinary appointment/task reminders still use the original 72-hour policy.
        const string ordinary = """
            {"termine":[{"id":"appointment","titel":"Appointment","datum":"2026-05-10","zeit":"08:00"}],
             "aufgaben":[{"id":"task","titel":"Task","faellig":"2026-05-10","faelligZeit":"08:00","erinnern":true}],
             "einstellungen":{"regional":{"timeZone":"Europe/Berlin"},"erinnerung":{"vorlauf":0,"verpasste":true}}}
            """;
        using var ordinaryDocument = JsonDocument.Parse(ordinary);
        var ordinaryRoot = ordinaryDocument.RootElement;
        var ordinaryReminder = ordinaryRoot.GetProperty("einstellungen").GetProperty("erinnerung");
        var ordinaryStart = new DateTime(2026, 5, 10, 8, 0, 0);
        foreach (var hours in new[] { 15, 48, 72 })
        {
            var instant = Utc(ordinaryStart.AddHours(hours));
            TestAssert.That(ReminderScheduler.DueAppointments(ordinary, instant).Any(x => x.Key == "appointment@202605100800:standard"),
                "Ordinary appointment lost its existing catch-up window.");
            TestAssert.That(ReminderScheduler.DueTasks(ordinaryRoot, ordinaryReminder, instant).Any(x => x.Key == "aufgabe:task@202605100800:faellig"),
                "Ordinary task lost its existing catch-up window.");
        }
        var expired = Utc(ordinaryStart.AddHours(72).AddTicks(1));
        TestAssert.That(ReminderScheduler.DueAppointments(ordinary, expired).Count == 0, "Appointment exceeded 72 hours.");
        TestAssert.That(ReminderScheduler.DueTasks(ordinaryRoot, ordinaryReminder, expired).Count == 0, "Task exceeded 72 hours.");
    }

    internal static Task RunAsync()
    {
        CatchupWindow();
        var language = NativeLocalization.Language;
        NativeLocalization.SetLanguage("en");
        try
        {
            using var data = JsonDocument.Parse("""
                {"jahrestage":[{"id":"birth","name":"Sample %s","datum":"--09-30","typ":"birthday"}],
                 "einstellungen":{"regional":{"timeZone":"Europe/Berlin"},
                    "erinnerung":{"an":true,"jahrestage":{"an":true}}}}
                """);
            var root = data.RootElement;
            var occurrence = new DateTime(2026, 9, 30, 8, 0, 0);
            var now = new DateTime(2026, 9, 30, 6, 0, 0, DateTimeKind.Utc);
            ReminderNotice Notice(DateTime instant) => ReminderScheduler.AnniversaryNotice(root,
                "jahrestag:birth@202609300800:am-tag", occurrence, instant, "notification", "system");
            var today = Notice(now);
            TestAssert.That(today.Title == "Birthday today" && today.Body == "Sample %s has a birthday today.",
                "Birthday notification lost its explanatory text or altered the person's name.");
            TestAssert.That(today.RequireDismissal && today.Kind == "notification", "Anniversaries must default to explicit dismissal.");
            NativeLocalization.SetLanguage("de");
            var german = Notice(now);
            TestAssert.That(german.Title == "Geburtstag heute" && german.Body == "Sample %s hat heute Geburtstag.",
                "Die deutsche Geburtstagserinnerung entspricht nicht dem verständlichen Linux-Text.");
            NativeLocalization.SetLanguage("en");
            TestAssert.That(Notice(now.AddDays(-1)).Body.EndsWith("tomorrow."), "Advance reminder says today.");
            TestAssert.That(Notice(now.AddDays(-2)).Body.EndsWith("the day after tomorrow."), "Two-day reminder is incorrect.");
            TestAssert.That(!Notice(now.AddDays(1)).Body.Contains("today"), "Missed birthday was presented as today's birthday.");
            using var automatic = JsonDocument.Parse(root.GetRawText().Replace("\"jahrestage\":{\"an\":true}",
                "\"jahrestage\":{\"an\":true,\"autoAusblenden\":true}"));
            var explicitAutomatic = ReminderScheduler.AnniversaryNotice(automatic.RootElement,
                "jahrestag:birth@202609300800:am-tag", occurrence, now, "notification", "magnolie");
            TestAssert.That(!explicitAutomatic.RequireDismissal, "Explicit automatic dismissal was ignored.");
            TestAssert.That(!new ReminderNotice("Appointment", "Ordinary appointment", "notification", "magnolie").RequireDismissal,
                "Anniversary default leaked into ordinary appointments.");
            using var projected = JsonDocument.Parse(ReminderScheduler.SelectRuntimeData(automatic.RootElement.GetRawText()));
            TestAssert.That(projected.RootElement.GetProperty("einstellungen").GetProperty("erinnerung")
                .GetProperty("jahrestage").GetProperty("autoAusblenden").GetBoolean(), "Background projection lost the independent setting.");
            CheckAppointmentDismissal();
            TypedNotices(occurrence, now);
            TypedSchedule(occurrence, now);
        }
        finally { NativeLocalization.SetLanguage(language); }
        return Task.CompletedTask;
    }

    private static void CheckAppointmentDismissal()
    {
        var book = JsonNode.Parse("""
            {"termine":[{"id":"event","titel":"Appointment fixture","datum":"2026-12-13","zeit":"08:00"},
                        {"id":"advent","titel":"Third Advent fixture","datum":"2026-12-13"}],
             "aufgaben":[{"id":"task","titel":"Task fixture","faellig":"2026-12-13","faelligZeit":"08:00","erinnern":true}],
             "jahrestage":[{"id":"birth","name":"Birthday fixture","datum":"--12-13","typ":"birthday"}],
             "einstellungen":{"regional":{"timeZone":"Europe/Berlin"},"sicherheit":{"erinnernTrotzKennwort":true},
                "erinnerung":{"an":true,"vorlauf":0,"art":"notification","stil":"system",
                   "jahrestage":{"an":true,"tage":0,"amTag":true,"stunde":8,"autoAusblenden":true}}}}
            """)!;
        var settings = book["einstellungen"]!["erinnerung"]!.AsObject();
        var directory = Directory.CreateTempSubdirectory("magnolie-dismissal-");
        try
        {
            foreach (var automatic in new bool?[] { null, false, true })
            {
                if (automatic.HasValue) settings["autoAusblenden"] = automatic.Value;
                var delivered = new List<ReminderNotice>();
                using var scheduler = new ReminderScheduler(Path.Combine(directory.FullName, $"{automatic}.json"), delivered.Add);
                scheduler.UpdateData(ReminderScheduler.SelectBackgroundData(book.ToJsonString())!);
                scheduler.RunOnce(new DateTime(2026, 12, 13, 7, 0, 0, DateTimeKind.Utc));
                TestAssert.That(delivered.Count == 4, "Expected two appointments, a task and a birthday from the background snapshot.");
                foreach (var notice in delivered)
                {
                    var appointment = notice.Title == "Appointment";
                    TestAssert.That(notice.RequireDismissal == (appointment && automatic == false),
                        $"Wrong dismissal policy for {notice.Title} with auto dismiss = {automatic}.");
                }
            }
        }
        finally { directory.Delete(recursive: true); }
    }

    private static void TypedNotices(DateTime occurrence, DateTime now)
    {
        // Independent Linux JT_TYPEN fixture: IDs, source labels and legacy labels.
        (string Id, string English, string German)[] types =
        [
            ("birthday", "Birthday", "Geburtstag"),
            ("death-anniversary", "Death anniversary", "Todestag"),
            ("wedding-anniversary", "Wedding anniversary", "Hochzeitstag"),
            ("partnership-anniversary", "Partnership anniversary", "Partnerschaftstag"),
            ("name-day", "Name day", "Namenstag"),
            ("baptism", "Baptism", "Tauftag"),
            ("first-communion", "First Communion", "Kommunion"),
            ("confirmation", "Confirmation", "Konfirmation"),
            ("catholic-confirmation", "Catholic confirmation", "Firmung"),
            ("anniversary", "Anniversary", "Jubiläum"),
            ("club-anniversary", "Club anniversary", "Vereinsjubiläum"),
            ("work-anniversary", "Work anniversary", "Dienstjubiläum"),
            ("founding-day", "Founding day", "Gründungstag"),
            ("memorial-day", "Memorial day", "Gedenktag"),
            ("other", "Other", "Sonstiges")
        ];
        string[] locales = ["en", "de", "fr", "es", "it", "nl", "pt", "ru", "cs", "pl",
            "hsb", "da", "nb", "hi", "zh_CN", "ja", "ar", "uk", "be", "tr"];
        using var catalog = JsonDocument.Parse(File.ReadAllText(Path.Combine(AppContext.BaseDirectory, "native-i18n.json")));
        const string custom = "Eigener Anlass %s 🪻";
        const string name = "Fixture %s";
        foreach (var locale in locales)
        {
            NativeLocalization.SetLanguage(locale);
            string T(string message) => locale == "en" ? message :
                catalog.RootElement.GetProperty("locales").GetProperty(locale).GetProperty(message).GetString()!;
            foreach (var (id, english, german) in types)
            {
                var label = T(english);
                TestAssert.That(!string.IsNullOrWhiteSpace(label), $"Missing {locale} anniversary label: {id}");
                if (locale == "de")
                    TestAssert.That(label == german, $"Wrong German type label: {id}");
                foreach (var alias in new[] { id, english, german })
                    Verify(alias, id, label);
            }
            Verify(custom, "", custom);
            Verify("  ", "", T("Anniversary"));

            void Verify(string storedType, string id, string label)
            {
                foreach (var auto in new[] { false, true })
                {
                    using var data = JsonDocument.Parse(JsonSerializer.Serialize(new
                    {
                        jahrestage = new[] { new { id = "typed", name, datum = "--09-30", typ = storedType } },
                        einstellungen = new { regional = new { timeZone = "Europe/Berlin" },
                            erinnerung = new { jahrestage = new { an = true, autoAusblenden = auto } } }
                    }));
                    foreach (var days in new[] { 3, 2, 1, 0, -1 })
                    {
                        var key = "jahrestag:typed@202609300800:" + (days > 0 ? "vorlauf" : "am-tag");
                        var notice = ReminderScheduler.AnniversaryNotice(data.RootElement, key, occurrence,
                            now.AddDays(-days), "notification", "magnolie");
                        var when = days switch
                        {
                            0 => T("today"), 1 => T("tomorrow"), 2 => T("the day after tomorrow"),
                            _ => occurrence.ToString("d", System.Globalization.CultureInfo.CurrentCulture)
                        };
                        var heading = id == "birthday" ? T(days == 0 ? "Birthday today" : "Birthday") :
                            id == "wedding-anniversary" ? T("Wedding anniversary") : T("Anniversary");
                        var context = $"{locale}/{storedType}/{days}/{auto}";
                        TestAssert.That(notice.Title == heading, $"Wrong heading: {context}");
                        if (id == "birthday" && days is >= 0 and <= 2)
                            TestAssert.That(notice.Body.Contains(name, StringComparison.Ordinal) &&
                                notice.Body.Contains(when, StringComparison.Ordinal), $"Birthday text lost name/day: {context}");
                        else
                            TestAssert.That(notice.Body == $"{name}: {label} — {when}",
                                $"Anniversary type/day lost: {context}: {notice.Body}");
                        TestAssert.That(notice.RequireDismissal == !auto &&
                            notice.Kind == "notification" && notice.Style == "magnolie", $"Delivery options changed: {context}");
                    }
                }
            }
        }
        // A stored foreign translation is still recognizable after a UI language change.
        NativeLocalization.SetLanguage("en");
        // Use the real catalog value rather than assuming French wording.
        var french = catalog.RootElement.GetProperty("locales").GetProperty("fr").GetProperty("Death anniversary").GetString()!;
        using var actual = JsonDocument.Parse(JsonSerializer.Serialize(new
        {
            jahrestage = new[] { new { id = "typed", name = "Fixture", datum = "--09-30", typ = french } },
            einstellungen = new { regional = new { timeZone = "Europe/Berlin" } }
        }));
        var foreign = ReminderScheduler.AnniversaryNotice(actual.RootElement,
            "jahrestag:typed@202609300800:am-tag", occurrence, now, "notification", "system");
        TestAssert.That(foreign.Body == "Fixture: Death anniversary — today", "Localized stored type was not recognized.");
    }

    private static void TypedSchedule(DateTime occurrence, DateTime now)
    {
        NativeLocalization.SetLanguage("en");
        using var data = JsonDocument.Parse("""
            {"jahrestage":[{"id":"typed","name":"Fixture","datum":"--09-30","typ":"death-anniversary"}],
             "einstellungen":{"regional":{"timeZone":"Europe/Berlin"},
               "erinnerung":{"an":true,"jahrestage":{"an":true,"tage":2,"amTag":true,"stunde":8}}}}
            """);
        var root = data.RootElement;
        var settings = root.GetProperty("einstellungen").GetProperty("erinnerung");
        var lead = "jahrestag:typed@202609300800:vorlauf";
        var day = "jahrestag:typed@202609300800:am-tag";
        // #1386: each alarm expires independently 14 local hours after its own trigger.
        foreach (var (offset, expectedLead, expectedDay) in new[]
        {
            (TimeSpan.FromDays(-2) - TimeSpan.FromTicks(1), false, false),
            (TimeSpan.FromDays(-2), true, false),
            (TimeSpan.FromDays(-2) + TimeSpan.FromHours(14), true, false),
            (TimeSpan.FromDays(-2) + TimeSpan.FromHours(14) + TimeSpan.FromTicks(1), false, false),
            (TimeSpan.FromDays(-1), false, false),
            (TimeSpan.Zero, false, true),
            (TimeSpan.FromHours(14), false, true),
            (TimeSpan.FromHours(14) + TimeSpan.FromTicks(1), false, false),
            (TimeSpan.FromDays(1), false, false)
        })
        {
            var instant = now.Add(offset);
            var due = ReminderScheduler.DueAnniversaries(root, settings, instant);
            TestAssert.That(due.Count == (expectedLead ? 1 : 0) + (expectedDay ? 1 : 0),
                $"Alarm count changed: {offset}");
            TestAssert.That(due.Any(item => item.Key == lead && item.Start == occurrence &&
                item.Due == occurrence.AddDays(-2)) == expectedLead, $"Advance key/trigger changed: {offset}");
            TestAssert.That(due.Any(item => item.Key == day && item.Start == occurrence &&
                item.Due == occurrence) == expectedDay, $"On-day key/trigger changed: {offset}");
            foreach (var item in due)
            {
                var notice = ReminderScheduler.AnniversaryNotice(root, item.Key, item.Start, instant, "notification", "system");
                TestAssert.That(notice.Body.Contains("Death anniversary", StringComparison.Ordinal),
                    $"Scheduled notification lost type: {offset}/{item.Key}");
            }
        }
    }

}
