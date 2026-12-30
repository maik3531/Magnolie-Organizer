using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class SyncCommitProjectionTests
{
    internal static Task RunAsync()
    {
        var id = new string('a', 64);
        var baseline = new JsonObject { ["termine"] = new JsonArray(new JsonObject { ["uid"] = "synthetic-event", ["titel"] = "Synthetic" }),
            ["aufgaben"] = new JsonArray(), ["kontakte"] = new JsonArray(new JsonObject { ["id"] = "synthetic-contact", ["vorname"] = "Synthetic",
                ["syncQuellen"] = new JsonObject { ["source"] = new JsonObject { ["id"] = "bound-resource", ["etag"] = "v1" } } }),
            ["jahrestage"] = new JsonArray(), ["geloescht"] = new JsonObject { ["termine"] = new JsonArray(), ["aufgaben"] = new JsonArray(), ["kontakte"] = new JsonArray() },
            ["syncEpoch"] = "existing-book-epoch", ["letzterSync"] = 100L, ["letzteSyncs"] = new JsonObject(), ["syncMetadaten"] = new JsonObject() };
        var result = baseline.DeepClone().AsObject(); result["transactionId"] = id; result["syncAbgleichBasis"] = baseline.DeepClone();
        result["syncMetadaten"]!["nextcloud"] = new JsonObject { ["ausstehendeTransaktion"] = id };
        var saved = result.DeepClone().AsObject();
        saved["syncMetadaten"]!["nextcloud"]!.AsObject().Remove("ausstehendeTransaktion");
        var proof = baseline.DeepClone().AsObject(); proof["transactionId"] = id; saved["syncAbgleichNachweis"] = proof;
        TestAssert.That(SyncBaseline.ContainsSavedResult(result, saved), "A matching saved result was rejected solely because the frontend retired its own transient progress marker.");
        TestAssert.That(result["syncMetadaten"]!["nextcloud"]!["ausstehendeTransaktion"]!.GetValue<string>() == id, "Verification mutated the pending recovery journal payload.");
        foreach (var change in new[] { "epoch", "proof", "transaction", "source", "content", "sync-metadata", "durable-marker" })
        {
            var expected = result.DeepClone().AsObject(); var actual = saved.DeepClone().AsObject();
            if (change == "epoch") actual["syncEpoch"] = "other-restore-epoch";
            else if (change == "proof") actual.Remove("syncAbgleichNachweis");
            else if (change == "transaction") actual["syncAbgleichNachweis"]!["transactionId"] = new string('b', 64);
            else if (change == "source") actual["kontakte"]![0]!["syncQuellen"]!["source"]!["etag"] = "foreign";
            else if (change == "content") actual["termine"]![0]!["titel"] = "discarded provider content";
            else if (change == "sync-metadata") expected["syncMetadaten"]!["nextcloud"]!["ausstehendeTransaktion"] = new string('b', 64);
            else expected["syncMetadaten"]!["nextcloud"]!["pendingCommitId"] = id;
            TestAssert.That(!SyncBaseline.ContainsSavedResult(expected, actual), "Retiring one transient marker weakened the saved result proof: " + change);
        }
        TestJournalScope(result, saved, id);
        TestContactDeletionBindings(result, saved);
        TestContactCardIdentities(result, saved);
        return Task.CompletedTask;
    }

    private static void TestJournalScope(JsonObject result, JsonObject saved, string id)
    {
        const string epoch = "existing-book-epoch", book = "nextcloud-addressbook:B";
        const string a = "nextcloud-calendar:A", b = "nextcloud-calendar:B";
        static JsonObject Choice(string source, string primary, params string[] ids) => new()
        {
            ["adressbuchUid"] = source, ["kalenderUid"] = primary,
            ["kalenderUids"] = new JsonArray(ids.Select(x => JsonValue.Create(x)).ToArray())
        };
        var basis = result["syncAbgleichBasis"]!.DeepClone().AsObject();
        var input = basis.DeepClone().AsObject();
        var original = Choice(book, a, a, b);
        basis["wahl"] = original;
        var data = new JsonObject { ["syncAbgleichBasis"] = basis, ["syncEpoch"] = epoch,
            ["syncMetadaten"] = result["syncMetadaten"]!.DeepClone() };
        JsonObject? Bind(JsonObject? prior, string phase, JsonObject request, bool createsOnly = false) =>
            NextcloudSyncJournal.BindScope(prior, createsOnly, phase, request, data.ToJsonString(), id, epoch, input);
        static void Reject(Func<JsonObject?> action)
        {
            try { action(); }
            catch (InvalidDataException) { return; }
            throw new InvalidOperationException("Unproven journal selection accepted.");
        }
        var only = Choice(book, "");
        var bound = Bind(null, "", original);
        TestAssert.That(JsonNode.DeepEquals(bound, original), "Original selection was lost.");
        Reject(() => Bind(null, "", only));
        basis.Remove("wahl");
        Reject(() => Bind(null, "", only));
        TestAssert.That(Bind(null, "", only, true) is null, "CREATE-only journal acquired a scope.");
        Reject(() => Bind(new JsonObject(), "start", only));
        basis["wahl"] = only;
        only.Remove("kalenderUids");
        Reject(() => Bind(null, "", only));
        only["kalenderUids"] = new JsonArray();
        basis["syncEpoch"] = "other";
        Reject(() => Bind(null, "", only));
        basis["syncEpoch"] = epoch;
        data["syncMetadaten"]!["nextcloud"]!["ausstehendeTransaktion"] = new string('b', 64);
        Reject(() => Bind(null, "", only));
        data["syncMetadaten"]!["nextcloud"]!["ausstehendeTransaktion"] = id;
        var journal = new JsonObject { ["syncScope"] = bound, ["syncAbgleichBasis"] = input.DeepClone() };
        Reject(() => Bind(journal, "complete", only));
        basis["wahl"] = original;
        input["jahrestage"]!.AsArray().Add(new JsonObject());
        Reject(() => Bind(null, "", original));
        input["jahrestage"]!.AsArray().Clear();
        foreach (var phase in new[] { "start", "contacts:" + book, "calendar:" + a, "complete" })
        {
            TestAssert.That(JsonNode.DeepEquals(Bind(journal, phase, original), original), "Stored choice lost.");
            foreach (var other in new[] { only, Choice(book, b, a, b), Choice(book, a, b, a),
                Choice(book, a, a), Choice(book + "2", a, a, b) })
                Reject(() => Bind(journal, phase, other));
            Reject(() => Bind(new JsonObject { ["syncScope"] = null, ["syncAbgleichBasis"] = input.DeepClone() }, phase, original));
            if (phase != "start")
                TestAssert.That(Bind(new JsonObject(), phase, only) is null, "Legacy phase acquired a scope.");
        }
        if (OperatingSystem.IsWindows())
        {
            var directory = Directory.CreateTempSubdirectory("magnolie-scope-441-");
            try
            {
                var path = Path.Combine(directory.FullName, "test.journal");
                var uri = new Uri("https://calendar.example.invalid/fixture/one.ics");
                const string body = "BEGIN:VCALENDAR\r\nVERSION:2.0\r\nEND:VCALENDAR\r\n";
                NextcloudSyncJournal Open() => new(path);
                TestAssert.That(!Open().HasCreateJournal(), "Unexpected CREATE before first write.");
                Open().PrepareCreate(id, uri, "text/calendar", body);
                var created = File.ReadAllBytes(path + ".creates");
                TestAssert.That(Open().HasPendingCreate(id, uri) && Open().Load() is null &&
                    Bind(null, "", only, Open().HasCreateJournal()) is null, "CREATE-only evidence rebound.");
                TestAssert.That(!File.Exists(path) && created.SequenceEqual(File.ReadAllBytes(path + ".creates")),
                    "Unbound CREATE changed during inspection.");
                foreach (var phase in new[] { "start", "contacts:" + book, "calendar:" + a, "complete" })
                {
                    Open().Save(id, phase, journal);
                    var written = File.ReadAllBytes(path);
                    var reopened = Open().Load() ?? throw new InvalidOperationException("Missing phase.");
                    TestAssert.That(reopened.Id == id && reopened.Phase == phase &&
                        JsonNode.DeepEquals(reopened.Payload, journal), "Fresh journal reader changed the payload.");
                    Reject(() => Bind(reopened.Payload, reopened.Phase, only));
                    TestAssert.That(JsonNode.DeepEquals(Bind(reopened.Payload, reopened.Phase, original), original),
                        "Lost original selection after reopen.");
                    TestAssert.That(written.SequenceEqual(File.ReadAllBytes(path)) &&
                        created.SequenceEqual(File.ReadAllBytes(path + ".creates")), "Reopen or conflict modified recovery files.");
                }
                var legacy = journal.DeepClone().AsObject();
                legacy.Remove("syncScope");
                Open().Save(id, "complete", legacy);
                var beforeLegacy = File.ReadAllBytes(path);
                var older = Open().Load() ?? throw new InvalidOperationException("Missing legacy phase.");
                TestAssert.That(Bind(older.Payload, older.Phase, only) is null && beforeLegacy.SequenceEqual(File.ReadAllBytes(path)) &&
                    created.SequenceEqual(File.ReadAllBytes(path + ".creates")), "Legacy evidence changed.");
            }
            finally { directory.Delete(recursive: true); }
            Console.WriteLine("ORIGIN441 fresh-readers=4 unchanged-on-conflict=4 legacy=1 creates-only=1");
        }

        var expected = result.DeepClone().AsObject();
        expected["syncScope"] = only.DeepClone();
        TestAssert.That(SyncBaseline.ContainsSavedResult(expected, saved), "Contact-only result rejected.");
        foreach (var field in new[] { "termine", "aufgaben", "jahrestage", "deleted-termine", "deleted-aufgaben" })
        {
            JsonArray Rows(JsonNode value) => (field.StartsWith("deleted-", StringComparison.Ordinal)
                ? value["geloescht"]![field[8..]] : value[field])!.AsArray();
            var remote = expected.DeepClone().AsObject();
            var local = saved.DeepClone().AsObject();
            var extra = new JsonObject { ["id"] = "addition", ["sync"] = true };
            Rows(remote).Add(extra.DeepClone());
            Rows(local).Add(extra.DeepClone());
            TestAssert.That(!SyncBaseline.ContainsSavedResult(remote, local), "Calendar mutation accepted: " + field);
            TestAssert.That(!SyncBaseline.ContainsSavedResult(expected, local), "Unproven local change: " + field);
            Rows(local["syncAbgleichNachweis"]!).Add(extra);
            TestAssert.That(SyncBaseline.ContainsSavedResult(expected, local), "Local change lost: " + field);
            extra["sync"] = 1;
            TestAssert.That(!SyncBaseline.ContainsSavedResult(expected, local), "Changed JSON type: " + field);
        }
        if (OperatingSystem.IsWindows())
        {
            var temp = Directory.CreateTempSubdirectory("magnolie-commit-441-");
            try
            {
                var location = new WindowsPaths(temp.FullName);
                var file = location.NextcloudSyncJournal + "." + id;
                var completed = expected.DeepClone().AsObject();
                completed["syncMetadaten"]!["nextcloud"]!["pendingCommitId"] = id;
                var adopted = saved.DeepClone().AsObject();
                adopted.Remove("transactionId");
                adopted.Remove("syncAbgleichBasis");
                adopted["syncMetadaten"]!["nextcloud"]!["pendingCommitId"] = id;
                foreach (var bookState in new[] { completed, adopted })
                    bookState["kontakte"]![0]!["geburtstag"] = "2000-01-02";
                var before = input.DeepClone().AsObject();
                before["syncAbgleichBasis"] = input.DeepClone();
                before["syncAbgleichBasis"]!["wahl"] = only.DeepClone();
                before["syncMetadaten"] = data["syncMetadaten"]!.DeepClone();
                var host = new PersonalActorNativeSaveHost(temp.FullName, before.ToJsonString());
                PersonalActorNativeSaveHost Reopen() => new(temp.FullName, "not-a-witness", reopen: true);
                var storage = new NextcloudSyncJournal(file);
                storage.PrepareCreate(id, new Uri("https://calendar.example.invalid/fixture/one.vcf"),
                    "text/vcard", "BEGIN:VCARD\r\nVERSION:3.0\r\nFN:Synthetic\r\nEND:VCARD\r\n");
                storage.Save(id, "complete", completed);
                var originalJournal = File.ReadAllBytes(file);
                var originalCreate = File.ReadAllBytes(file + ".creates");
                void Preserve()
                {
                    TestAssert.That(originalJournal.SequenceEqual(File.ReadAllBytes(file)) &&
                        originalCreate.SequenceEqual(File.ReadAllBytes(file + ".creates")), "Commit attempt changed recovery data.");
                }
                var replay = new NextcloudSyncJournal(file).Load() ?? throw new InvalidOperationException();
                TestAssert.That(JsonNode.DeepEquals(NextcloudSyncJournal.BindScope(replay.Payload, false, replay.Phase, only,
                    Reopen().CurrentNativeText!, id, epoch, input), only), "Lost selection before adoption.");
                TestAssert.That(!host.CommitSynchronization(id), "Committed before durable adoption.");
                Preserve();
                host.ReplacePrimaryForExactProtectionTest(adopted);
                var writer = Reopen();
                Reject(() => NextcloudSyncJournal.BindScope(replay.Payload, false, replay.Phase, only,
                    writer.CurrentNativeText!, id, epoch, input));
                var otherId = new string('b', 64);
                foreach (var change in new[] { "epoch", "proof", "transaction", "pending", "birthday", "deletion" })
                {
                    var edited = adopted.DeepClone().AsObject();
                    switch (change)
                    {
                        case "epoch": edited["syncEpoch"] = "other-restore"; break;
                        case "proof": edited.Remove("syncAbgleichNachweis"); break;
                        case "transaction": edited["syncAbgleichNachweis"]!["transactionId"] = otherId; break;
                        case "pending": edited["syncMetadaten"]!["nextcloud"]!["pendingCommitId"] = otherId; break;
                        case "birthday": edited["jahrestage"]!.AsArray().Add(new JsonObject { ["datum"] = "2000-01-02" }); break;
                        case "deletion": edited["geloescht"]!["termine"]!.AsArray().Add(new JsonObject { ["uid"] = "extra" }); break;
                    }
                    writer.ReplacePrimaryForExactProtectionTest(edited);
                    var disk = File.ReadAllBytes(location.Data);
                    TestAssert.That(!writer.CommitSynchronization(id) && !Reopen().CommitSynchronization(id) &&
                        disk.SequenceEqual(File.ReadAllBytes(location.Data)), "Committed or modified a mismatched disk state: " + change);
                    Preserve();
                }
                var stale = Reopen();
                writer.ReplacePrimaryForExactProtectionTest(adopted);
                var committed = File.ReadAllBytes(location.Data);
                TestAssert.That(!Reopen().CommitSynchronization(otherId), "Wrong transaction committed.");
                Preserve();
                TestAssert.That(stale.CommitSynchronization(id) && !File.Exists(file) && !File.Exists(file + ".creates"),
                    "Matching durable book was not committed.");
                TestAssert.That(!Reopen().CommitSynchronization(id) && committed.SequenceEqual(File.ReadAllBytes(location.Data)) &&
                    !File.Exists(file) && !File.Exists(file + ".creates"), "Retry recreated a journal or replaced the book.");
            }
            finally { temp.Delete(recursive: true); }
            Console.WriteLine("DURABLE441 before=1 after=1 mismatches=6 stale-and-fresh=12 commit=1 duplicate=1");
        }

        var missing = saved.DeepClone().AsObject();
        missing.Remove("syncAbgleichNachweis");
        TestAssert.That(!SyncBaseline.ContainsSavedResult(expected, missing), "Missing witness accepted.");
    }

    private static void TestContactDeletionBindings(JsonObject result, JsonObject saved)
    {
        static JsonObject Mark(long time, params (string Source, string Id, string Revision)[] bindings)
        {
            var sources = new JsonObject();
            foreach (var (source, id, revision) in bindings)
                sources[source] = new JsonObject { ["id"] = id, ["etag"] = revision };
            return new JsonObject { ["uid"] = "restored-contact", ["zeit"] = time, ["syncQuellen"] = sources };
        }
        var old = Mark(1, ("selected", "live", "old"), ("different", "other-book", "other"));
        var detached = Mark(1, ("selected", "detached", "different-record"));
        var kept = Mark(1, ("different", "other-book", "other"));
        var newDeletion = Mark(2, ("selected", "live", "locally-observed"));
        result["syncAbgleichBasis"]!["geloescht"]!["kontakte"] = new JsonArray(old.DeepClone(), detached.DeepClone());
        saved["syncAbgleichNachweis"]!["geloescht"]!["kontakte"] = new JsonArray(old, detached.DeepClone(), newDeletion.DeepClone());
        result["geloescht"]!["kontakte"] = new JsonArray(kept.DeepClone(), detached.DeepClone());
        saved["geloescht"]!["kontakte"] = new JsonArray(kept, detached, newDeletion);
        TestAssert.That(SyncBaseline.ContainsSavedResult(result, saved), "Exact contact deletion bindings were not confirmed.");
        foreach (var change in new[] { "missing", "extra", "duplicated", "revision" })
        {
            var changed = saved.DeepClone().AsObject();
            var marks = changed["geloescht"]!["kontakte"]!.AsArray();
            if (change == "missing") marks.RemoveAt(0);
            else if (change == "extra")
                marks[0]!["syncQuellen"]!["foreign"] = new JsonObject { ["id"] = "unexpected-row" };
            else if (change == "duplicated") marks.Add(marks[0]!.DeepClone());
            else marks[2]!["syncQuellen"]!["selected"]!["etag"] = "unobserved";
            TestAssert.That(!SyncBaseline.ContainsSavedResult(result, changed), "Incorrect deletion proof was accepted: " + change);
        }
    }

    private static void TestContactCardIdentities(JsonObject result, JsonObject saved)
    {
        var first = new JsonObject { ["id"] = "card-a", ["uid"] = "shared-contact", ["vorname"] = "Synthetic A" };
        var second = new JsonObject { ["id"] = "card-b", ["uid"] = "shared-contact", ["vorname"] = "Synthetic B" };
        result["syncAbgleichBasis"]!["kontakte"] = new JsonArray(first.DeepClone(), second.DeepClone());
        var proof = new JsonArray(first.DeepClone(), second.DeepClone());
        proof[1]!["notiz"] = "Concurrent B";
        saved["syncAbgleichNachweis"]!["kontakte"] = proof;
        first["notiz"] = "Provider A";
        result["kontakte"] = new JsonArray(first.DeepClone(), second.DeepClone());
        second["notiz"] = "Concurrent B";
        saved["kontakte"] = new JsonArray(first, second);
        TestAssert.That(SyncBaseline.ContainsSavedResult(result, saved), "Two distinct cards with the same source UID were not confirmed.");
        var altered = saved.DeepClone().AsObject();
        altered["kontakte"]![1]!["notiz"] = "Provider A";
        TestAssert.That(!SyncBaseline.ContainsSavedResult(result, altered), "The commit proof accepted another card's note.");
        var ambiguous = result.DeepClone().AsObject();
        ambiguous["kontakte"]![1]!["id"] = "card-a";
        TestAssert.That(!SyncBaseline.ContainsSavedResult(ambiguous, saved), "The commit proof accepted ambiguous local card IDs.");
    }
}
