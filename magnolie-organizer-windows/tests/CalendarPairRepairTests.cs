using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class CalendarPairRepairTests
{
    private const string Password = "synthetic-calendar-pair-test";
    private static readonly DateTime Absolute = new(2030, 5, 10, 10, 30, 17, DateTimeKind.Utc);
    private static readonly DateTime Noon = new(2030, 5, 10, 12, 0, 0, DateTimeKind.Utc);

    internal static async Task RunAsync()
    {
        var root = Path.Combine(Path.GetTempPath(), $"magnolie-calendar-repair-{Guid.NewGuid():N}");
        Directory.CreateDirectory(root);
        try
        {
            VerifyPlan();
            await VerifyTransitionAsync(Path.Combine(root, "before"), commit: false);
            await VerifyTransitionAsync(Path.Combine(root, "after"), commit: true);
            await VerifyUnknownPrimaryAsync(Path.Combine(root, "unknown"));
            await VerifyDamagedLedgerAsync(Path.Combine(root, "damaged"));
        }
        finally { Directory.Delete(root, recursive: true); }
    }

    private static void VerifyPlan()
    {
        var book = Fixture();
        var original = NativeBookJson.Hash(book);
        var repair = CalendarPairRepair.Find(book) ?? throw new InvalidOperationException("The exact pair did not qualify.");
        TestAssert.That(NativeBookJson.Hash(book) == original && repair.Proposed["termine"]!.AsArray().Count == 1,
            "The plan mutated its original input or retained both copies.");
        TestAssert.That(repair.Survivor["id"]!.GetValue<string>() == "first-local" &&
            repair.Survivor["aufgaben"]!.AsArray().Count == 2 &&
            repair.Proposed["aufgaben"]!.AsArray().All(task => task!["vonTermin"]!.GetValue<string>() == "first-local") &&
            repair.Survivor["futureField"]!["keep"]!.GetValue<int>() == 7 &&
            repair.Proposed["aufgaben"]![1]!["futureTask"]!.GetValue<string>() == "keep",
            "The plan lost a local identity, task link or unknown field.");
        book["termine"]![1]!["icsRoundtrip"]![0] = "RECURRENCE-ID:20300507T100001Z";
        TestAssert.That(CalendarPairRepair.Find(book) is null, "A distinct raw recurrence ID qualified for repair.");
        book = Fixture();
        book["termine"]![1]!["futureField"]!["keep"] = 8;
        TestAssert.That(CalendarPairRepair.Find(book) is null, "A conflicting unknown field qualified for repair.");
    }

    private static async Task VerifyTransitionAsync(string root, bool commit)
    {
        var (paths, store, cipher, repair, original) = SetUp(root);
        var transition = new CalendarRepairReceiptTransition(paths, store);
        var old = ReminderScheduler.CalendarRepairCoordinates(repair.Original, repair.Removed);
        var next = ReminderScheduler.CalendarRepairCoordinates(repair.Proposed, repair.Survivor);
        TestAssert.That(old.Count == 4 && old.Keys.ToHashSet(StringComparer.Ordinal).SetEquals(next.Keys) &&
            old.Keys.Count(key => key.EndsWith(":" + Noon.Ticks, StringComparison.Ordinal)) == 2,
            "Real alarm coordinates changed or simultaneous standard and END were collapsed.");
        var oldKeys = old.Values.Select(keys => keys[1]).ToArray();
        var oldState = new JsonObject
        {
            ["version"] = 2,
            ["reported"] = new JsonArray(oldKeys.Select(key => (JsonNode?)JsonValue.Create(key)).ToArray()),
            ["reportedAt"] = new JsonObject(),
            ["futureLedgerField"] = "untouched"
        };
        store.WriteRecoverableJson(paths.ReminderState, oldState.ToJsonString());
        var oldProjection = ReminderScheduler.SelectBackgroundData(repair.Original.ToJsonString())!;
        store.WriteRecoverableJson(paths.ReminderData, oldProjection);
        var stored = cipher.EncryptData(repair.Proposed.ToJsonString());
        var before = store.ReadRawRevision(paths.Data)!;
        var after = transition.Prepare(repair, before, stored);
        TestAssert.That(store.Read(paths.Data) == original && transition.Pending, "Preparing receipts changed the primary.");
        var interrupted = new AtomicStore(stage =>
        {
            var failure = commit ? AtomicStore.WriteStage.PrimaryReplaced : AtomicStore.WriteStage.TemporaryFlushed;
            if (stage == failure) throw new IOException("synthetic stop");
        });
        await TestAssert.ThrowsAsync<IOException>(() => Task.Run(() => interrupted.WriteRecoverableJson(paths.Data, stored)),
            "The simulated write interruption was not reached.");
        if (commit)
        {
            var interruptedReceiptStore = new AtomicStore(stage =>
            {
                if (stage == AtomicStore.WriteStage.PrimaryReplaced) throw new IOException("synthetic receipt backup interruption");
            });
            await TestAssert.ThrowsAsync<IOException>(() => Task.Run(() =>
                new CalendarRepairReceiptTransition(paths, interruptedReceiptStore).Finish()),
                "The simulated receipt interruption was not reached.");
            TestAssert.That(transition.Pending &&
                store.Read(paths.ReminderState) != store.Read(AtomicStore.BackupPath(paths.ReminderState)),
                "Unconfirmed receipt readback retired the repair transition.");
        }
        transition.Finish();
        transition.Finish();
        TestAssert.That(!transition.Pending && store.ReadRawRevision(paths.Data) == (commit ? after : before),
            "Recovery committed an unapproved revision or failed to retire the witnessed transition.");
        var actualState = store.Read(paths.ReminderState)!;
        var loaded = JsonNode.Parse(actualState)!.AsObject();
        var actualKeys = loaded["reported"]!.AsArray().Select(value => value!.GetValue<string>()).ToHashSet(StringComparer.Ordinal);
        TestAssert.That(loaded["futureLedgerField"]!.GetValue<string>() == "untouched" &&
            actualKeys.SetEquals(commit ? oldKeys.Concat(next.Values.SelectMany(keys => keys)) : oldKeys),
            "Receipt recovery changed unrelated data or transferred receipts before the book commit.");
        TestAssert.That((store.Read(paths.ReminderData) is null) == commit, "The old privacy projection outlived its primary.");
        if (!commit) return;
        TestAssert.That(store.ReadRawRevision(AtomicStore.BackupPath(paths.Data)) == after &&
            store.Read(AtomicStore.BackupPath(paths.ReminderState)) == actualState,
            "The recovered primary or receipt backup was out of date.");
        var reopened = new EncryptionService().Unlock(store.Read(paths.Data)!, Password);
        TestAssert.That(NativeBookJson.Same(JsonNode.Parse(reopened)!, repair.Proposed), "The repaired encrypted book did not reopen.");
        var notices = new List<ReminderNotice>();
        using var scheduler = new ReminderScheduler(paths.ReminderState, notices.Add);
        scheduler.UpdateData(ReminderScheduler.SelectRuntimeData(reopened));
        scheduler.RunOnce(Absolute);
        scheduler.RunOnce(Noon);
        TestAssert.That(notices.Count == 0, "A delivered alert was repeated after encrypted repair and reopening.");
    }

    private static async Task VerifyUnknownPrimaryAsync(string root)
    {
        var (paths, store, cipher, repair, original) = SetUp(root);
        var transition = new CalendarRepairReceiptTransition(paths, store);
        transition.Prepare(repair, store.ReadRawRevision(paths.Data)!, cipher.EncryptData(repair.Proposed.ToJsonString()));
        store.Write(paths.Data, original + "\n");
        await TestAssert.ThrowsAsync<InvalidDataException>(() => Task.Run(transition.Finish),
            "A different exact primary was accepted by receipt recovery.");
        TestAssert.That(transition.Pending && store.Read(paths.Data) == original + "\n" && store.Read(paths.ReminderState) is null,
            "Recovery of an unknown primary changed the book, receipts or intent.");
    }

    private static async Task VerifyDamagedLedgerAsync(string root)
    {
        var (paths, store, cipher, repair, _) = SetUp(root);
        var transition = new CalendarRepairReceiptTransition(paths, store);
        var stored = cipher.EncryptData(repair.Proposed.ToJsonString());
        transition.Prepare(repair, store.ReadRawRevision(paths.Data)!, stored);
        store.WriteRecoverableJson(paths.Data, stored);
        store.Write(paths.ReminderState, "{\"reported\":");
        await TestAssert.ThrowsAsync<System.Text.Json.JsonException>(() => Task.Run(transition.Finish),
            "A damaged receipt store was accepted during recovery.");
        TestAssert.That(transition.Pending && store.Read(paths.Data) == stored && store.Read(paths.ReminderState) == "{\"reported\":",
            "Damaged receipt recovery rewrote durable evidence.");
    }

    private static (WindowsPaths Paths, AtomicStore Store, EncryptionService Cipher, CalendarPairRepair Repair, string Original) SetUp(string root)
    {
        Directory.CreateDirectory(root);
        var paths = new WindowsPaths(root);
        var store = new AtomicStore();
        var cipher = new EncryptionService();
        var book = Fixture();
        var original = cipher.Enable(book.ToJsonString(), Password);
        store.WriteRecoverableJson(paths.Data, original);
        return (paths, store, cipher, CalendarPairRepair.Find(book)!, original);
    }

    private static JsonObject Fixture()
    {
        var appointment = JsonNode.Parse("""
            {"id":"first-local","uid":"detached-fixture","icsQuelleId":"source","icsSerienUid":"series",
             "titel":"Detached appointment","datum":"2030-05-10","zeit":"12:00",
             "icsRoundtrip":["RECURRENCE-ID:20300507T100000Z","DTSTART:20300510T120000Z","DTEND:20300510T130000Z",
               "BEGIN:VALARM","ACTION:DISPLAY","TRIGGER;VALUE=DATE-TIME:20300510T103017Z","END:VALARM"],
             "alarme":[{"offsetMinuten":15,"related":"START","bearbeitbar":true,"aktiviert":true,"aktion":"display"},
                       {"offsetMinuten":60,"related":"END","bearbeitbar":true,"aktiviert":true,"aktion":"display"}],
             "aufgaben":["task-a"],"futureField":{"keep":7}}
            """)!.AsObject();
        var second = appointment.DeepClone();
        second["id"] = "second-local";
        second["aufgaben"] = new JsonArray("task-b");
        return new JsonObject
        {
            ["termine"] = new JsonArray(appointment, second),
            ["aufgaben"] = JsonNode.Parse("""
                [{"id":"task-a","vonTermin":"first-local"},
                 {"id":"task-b","vonTermin":"second-local","futureTask":"keep"}]
                """),
            ["einstellungen"] = JsonNode.Parse("""
                {"regional":{"timeZone":"UTC"},"sicherheit":{"erinnernTrotzKennwort":true},"erinnerung":{"an":true,"vorlauf":0}}
                """)
        };
    }
}
