using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class AbsoluteCalendarAlarmTests
{
    internal static Task RunAsync()
    {
        var root = Directory.CreateTempSubdirectory("magnolie-absolute-alarms-");
        try
        {
            var failures = new List<string>();
            var now = new DateTime(2026, 11, 27, 10, 30, 17, DateTimeKind.Utc);
            foreach (var task in new[] { false, true })
            foreach (var (mode, day, recurrence, trigger) in new[] {
                ("absolute", "20261129", "", "TRIGGER;VALUE=DATE-TIME:20261127T103017Z"),
                ("series-outside-window", "20260801", "\nRRULE:FREQ=DAILY;COUNT=4", "TRIGGER;VALUE=DATE-TIME:20261127T103017Z"),
                ("relative-start", "20261127", "", "TRIGGER:-PT2H"),
                ("relative-end", "20261127", "", "TRIGGER;RELATED=END:-PT3H")
            })
            {
                var kind = task ? "VTODO" : "VEVENT";
                var data = Import(task,
                    $"DTSTART:{day}T123017Z\nDURATION:PT1H{recurrence}\n" +
                    $"BEGIN:VALARM\nACTION:DISPLAY\n{trigger}\nEND:VALARM").ToJsonString();
                foreach (var (projection, source) in new[] {
                    ("direct", data),
                    ("runtime", ReminderScheduler.SelectRuntimeData(data)),
                    ("background", ReminderScheduler.SelectBackgroundData(data)!)
                })
                {
                    var label = $"{kind}-{mode}-{projection}";
                    var path = Path.Combine(root.FullName, label + ".json");
                    var notices = new List<ReminderNotice>();
                    using (var scheduler = new ReminderScheduler(path, notices.Add))
                    {
                        scheduler.UpdateData(source);
                        scheduler.RunOnce(now.AddSeconds(-1));
                        if (notices.Count != 0) failures.Add($"{label}: fired before exact trigger.");
                        scheduler.RunOnce(now);
                        if (notices.Count != 1 || !File.Exists(path))
                            failures.Add($"{label}: expected one persisted notice, received {notices.Count}.");
                    }
                    notices.Clear();
                    using var restarted = new ReminderScheduler(path, notices.Add);
                    restarted.UpdateData(source);
                    restarted.RunOnce(now.AddMinutes(1));
                    if (notices.Count != 0) failures.Add($"{label}: repeated after restart.");
                }
            }
            TestAssert.That(failures.Count == 0, string.Join(Environment.NewLine, failures));
            CheckGuards(root.FullName, now);
            CheckDetachedCopies(root.FullName, now);
            CheckDetachedRelativeCopies(root.FullName);
        }
        finally { root.Delete(recursive: true); }
        return Task.CompletedTask;
    }

    private static JsonObject Import(bool task, string body)
    {
        var kind = task ? "VTODO" : "VEVENT";
        var imported = ExchangeCodec.ParseIcs(
            $"BEGIN:VCALENDAR\nVERSION:2.0\nBEGIN:{kind}\nUID:fixture\nSUMMARY:Fixture\n{body}\nEND:{kind}\nEND:VCALENDAR",
            "fixture", TimeZoneInfo.Utc);
        TestAssert.That((task ? imported.Aufgaben : imported.Termine).Count == 1, $"{kind}: native import lost the item.");
        return new JsonObject
        {
            ["termine"] = imported.Termine,
            ["aufgaben"] = imported.Aufgaben,
            ["einstellungen"] = JsonNode.Parse("""
                {"regional":{"timeZone":"UTC"},"sicherheit":{"erinnernTrotzKennwort":true},
                 "erinnerung":{"an":true,"vorlauf":0,"verpasste":true}}
                """)
        };
    }

    private static void CheckGuards(string root, DateTime now)
    {
        const string utc = "20261127T103017Z", later = "20261127T103041Z";
        const string anchor = "DTSTART:20261129T123000Z\nDURATION:PT1H";
        static string Alarm(string utc, string action = "DISPLAY") =>
            $"\nBEGIN:VALARM\nACTION:{action}\nTRIGGER;VALUE=DATE-TIME:{utc}\nEND:VALARM";
        foreach (var task in new[] { false, true })
        {
            foreach (var (label, line) in new[] {
                ("cancelled", "\nSTATUS:CANCELLED" + Alarm(utc)),
                ("different-action", Alarm(utc, "EMAIL")),
                ("invalid-local", Alarm("20261127T103017")),
                ("private", Alarm(utc)),
            }.Concat(task ? [("completed", "\nSTATUS:COMPLETED" + Alarm(utc))] : []))
            {
                var book = Import(task, anchor + line);
                if (label == "private") book[task ? "aufgaben" : "termine"]![0]!["vertraulich"] = true;
                var notices = new List<ReminderNotice>();
                using var scheduler = new ReminderScheduler(Path.Combine(root, $"{task}-{label}.json"), notices.Add);
                scheduler.UpdateData(ReminderScheduler.SelectBackgroundData(book.ToJsonString())!);
                scheduler.RunOnce(now);
                TestAssert.That(notices.Count == 0, $"{task}/{label}: an excluded alarm fired.");
            }

            var timed = Import(task, (task ? "" : anchor) + Alarm(utc) + Alarm(utc) + Alarm(later));
            var noticesInZone = new List<ReminderNotice>();
            using var timedScheduler = new ReminderScheduler(Path.Combine(root, $"{task}-two-seconds.json"), noticesInZone.Add);
            timed["einstellungen"]!["regional"]!["timeZone"] = "Europe/Berlin";
            timedScheduler.UpdateData(ReminderScheduler.SelectBackgroundData(timed.ToJsonString())!);
            timedScheduler.RunOnce(now);
            TestAssert.That(noticesInZone.Count == 1, "Duplicate absolute triggers or undated task scheduled incorrectly.");
            timed["einstellungen"]!["regional"]!["timeZone"] = "UTC";
            timedScheduler.UpdateData(timed.ToJsonString());
            timedScheduler.RunOnce(now.AddSeconds(24));
            TestAssert.That(noticesInZone.Count == 2, "Different seconds collapsed, or changing zone repeated a reported alarm.");
        }
    }

    private static void CheckDetachedCopies(string root, DateTime now)
    {
        var book = Import(false, """
            RECURRENCE-ID:20261125T123000Z
            DTSTART:20261129T123000Z
            DURATION:PT1H
            BEGIN:VALARM
            ACTION:DISPLAY
            TRIGGER;VALUE=DATE-TIME:20261127T103017Z
            END:VALARM
            """);
        var first = book["termine"]![0]!.AsObject();
        first["id"] = "first-local";
        first["notiz"] = "ONLY-IN-THE-PRIVATE-BOOK";
        var second = first.DeepClone().AsObject();
        second["id"] = "second-local";
        book["termine"]!.AsArray().Add(second);
        var original = book.ToJsonString();
        foreach (var (name, project) in new (string, Func<string, string>)[]
        {
            ("direct", text => text),
            ("runtime", ReminderScheduler.SelectRuntimeData),
            ("background", text => ReminderScheduler.SelectBackgroundData(text)!)
        })
        {
            var prepared = project(original);
            if (name != "direct")
                TestAssert.That(!prepared.Contains("ONLY-IN-THE-PRIVATE-BOOK"), $"{name}: note leaked into reminder projection.");
            TestAssert.That(ReminderScheduler.DueAppointments(prepared, now.AddSeconds(-1)).Count == 0 &&
                ReminderScheduler.DueAppointments(prepared, now).Count == 1, $"{name}: copies must notify once at the exact trigger.");

            var differentSource = book.DeepClone().AsObject();
            differentSource["termine"]![1]!["icsQuelleId"] = "another-source";
            var differentNote = book.DeepClone().AsObject();
            differentNote["termine"]![1]!["notiz"] = "Independent local change";
            var differentRid = book.DeepClone().AsObject();
            ReplaceRaw(differentRid["termine"]![1]!.AsObject(), "RECURRENCE-ID:", "RECURRENCE-ID:20261126T123000Z");
            foreach (var control in new[] { differentSource, differentNote, differentRid })
                TestAssert.That(ReminderScheduler.DueAppointments(project(control.ToJsonString()), now).Count == 2,
                    $"{name}: different copies were treated as identical.");

            var later = book.DeepClone().AsObject();
            var laterRow = later["termine"]![1]!.AsObject();
            ReplaceRaw(laterRow, "TRIGGER;", "TRIGGER;VALUE=DATE-TIME:20261127T103042Z");
            laterRow.Remove("alarme"); // Read the new absolute trigger from the native ICS lines.
            var laterSource = project(later.ToJsonString());
            TestAssert.That(ReminderScheduler.DueAppointments(laterSource, now).Count == 1 &&
                ReminderScheduler.DueAppointments(laterSource, now.AddSeconds(25)).Count == 2,
                $"{name}: distinct actual absolute trigger was lost.");

            for (var index = 0; index < 2; index++)
            {
                var previous = book.DeepClone().AsObject();
                previous["termine"]!.AsArray().RemoveAt(1 - index);
                previous["termine"]![0]!.AsObject().Remove("icsSerienUid"); // Before a qualified copy key was produced.
                var receipt = Path.Combine(root, $"{name}-detached-legacy-{index}.json");
                var notices = new List<ReminderNotice>();
                using (var scheduler = new ReminderScheduler(receipt, notices.Add))
                {
                    scheduler.UpdateData(project(previous.ToJsonString()));
                    scheduler.RunOnce(now);
                }
                TestAssert.That(notices.Count == 1, $"{name}: fixture did not create its legacy receipt.");
                notices.Clear();
                using (var restarted = new ReminderScheduler(receipt, notices.Add))
                {
                    restarted.UpdateData(prepared);
                    restarted.RunOnce(now);
                }
                var survivor = book.DeepClone().AsObject();
                survivor["termine"]!.AsArray().RemoveAt(index);
                using (var recovered = new ReminderScheduler(receipt, notices.Add))
                {
                    recovered.UpdateData(project(survivor.ToJsonString()));
                    recovered.RunOnce(now);
                }
                TestAssert.That(notices.Count == 0, $"{name}: old peer receipt did not survive a fresh scheduler and peer removal.");
            }
        }

        var path = Path.Combine(root, "detached-failed-write.json");
        var fail = true;
        var store = new AtomicStore(stage =>
        {
            if (fail && stage == AtomicStore.WriteStage.TemporaryFlushed) throw new IOException("Fixture receipt write failure.");
        });
        var retried = new List<ReminderNotice>();
        using (var scheduler = new ReminderScheduler(path, retried.Add, store))
        {
            scheduler.UpdateData(ReminderScheduler.SelectBackgroundData(original)!);
            scheduler.RunOnce(now);
            TestAssert.That(retried.Count == 0 && !File.Exists(path), "Failed receipt write must not notify or persist aliases.");
            fail = false;
            scheduler.RunOnce(now);
            TestAssert.That(retried.Count == 1, "The failed write must not consume the exact alarm.");
        }
        var reported = JsonNode.Parse(File.ReadAllText(path))!["reported"]!.AsArray();
        TestAssert.That(reported.Any(key => key!.GetValue<string>().StartsWith("first-local@", StringComparison.Ordinal)) &&
            reported.Any(key => key!.GetValue<string>().StartsWith("second-local@", StringComparison.Ordinal)),
            "The successful retry did not persist both local receipt keys.");
        TestAssert.That(book.ToJsonString() == original, "Reminder projection changed the original book.");

        static void ReplaceRaw(JsonObject row, string prefix, string replacement)
        {
            var lines = row["icsRoundtrip"]!.AsArray();
            var index = Enumerable.Range(0, lines.Count).Single(position =>
                lines[position]!.GetValue<string>().StartsWith(prefix, StringComparison.OrdinalIgnoreCase));
            lines[index] = replacement;
        }
    }

    private static void CheckDetachedRelativeCopies(string root)
    {
        var book = Import(false, """
            RECURRENCE-ID:20261125T123000Z
            DTSTART:20261129T120000Z
            DURATION:PT1H
            BEGIN:VALARM
            ACTION:DISPLAY
            TRIGGER:-PT15M
            END:VALARM
            BEGIN:VALARM
            ACTION:DISPLAY
            TRIGGER;RELATED=END:-PT1H
            END:VALARM
            """);
        var first = book["termine"]![0]!.AsObject();
        first["id"] = "first-local";
        var second = first.DeepClone().AsObject();
        second["id"] = "second-local";
        book["termine"]!.AsArray().Add(second);
        var atStart = new DateTime(2026, 11, 29, 12, 0, 0, DateTimeKind.Utc);
        var early = atStart.AddMinutes(-15);
        var data = ReminderScheduler.SelectBackgroundData(book.ToJsonString())!;
        var starting = ReminderScheduler.DueAppointments(data, atStart);
        TestAssert.That(starting.Count == 3 && starting.Any(row => row.Key.Contains(":standard:")) &&
            starting.Any(row => row.Key.Contains(":alarm-end-60:")), "An independent alarm at the same instant was merged.");
        var state = Path.Combine(root, "detached-relative.json");
        var notices = new List<ReminderNotice>();
        using (var scheduler = new ReminderScheduler(state, notices.Add))
        {
            scheduler.UpdateData(data);
            scheduler.RunOnce(early);
        }
        TestAssert.That(notices.Count == 1, "The retained pair repeated the early alarm.");
        notices.Clear();
        using (var restarted = new ReminderScheduler(state, notices.Add))
        {
            restarted.UpdateData(data);
            restarted.RunOnce(atStart);
        }
        TestAssert.That(notices.Count == 2, "The prior relative receipt did not survive restart or masked another mode.");
    }
}
