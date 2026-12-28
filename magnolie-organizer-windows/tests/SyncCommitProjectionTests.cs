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
        TestContactDeletionBindings(result, saved);
        TestContactCardIdentities(result, saved);
        TestAnniversaryIdentities();
        if (OperatingSystem.IsWindows()) JournalScope441Tests.Run();
        return Task.CompletedTask;
    }


    // #441: synthetic collections; no live provider, GUI or physical book.
    private static void TestAnniversaryIdentities()
    {
        static JsonObject Annual(string id, string source = "", string uid = "same")
            => new() { ["id"] = id, ["uid"] = uid, ["syncKalenderUid"] = source,
                ["typ"] = "wedding", ["datum"] = "2000-12-25", ["name"] = "Synthetic " + id,
                ["notiz"] = id + " original" };
        static JsonArray Rows(params JsonObject[] items)
            => new(items.Select(item => item.DeepClone()).ToArray());
        static JsonObject Edit(JsonObject item, string text)
        {
            var copy = item.DeepClone().AsObject(); copy["notiz"] = text; return copy;
        }
        static JsonObject Collection(JsonArray rows)
            => new() { ["termine"] = new JsonArray(), ["aufgaben"] = new JsonArray(),
                ["kontakte"] = new JsonArray(), ["jahrestage"] = rows.DeepClone(),
                ["geloescht"] = new JsonObject { ["termine"] = new JsonArray(), ["aufgaben"] = new JsonArray(), ["kontakte"] = new JsonArray() } };
        var failures = new List<string>();
        var total = 0;
        void Check(string name, JsonArray before, JsonArray local, JsonArray remote, JsonArray actual, bool expected)
        {
            total++;
            var tx = new string('a', 64);
            var result = Collection(remote); result["transactionId"] = tx;
            result["syncAbgleichBasis"] = Collection(before);
            result["syncEpoch"] = "synthetic-epoch";
            result["letzterSync"] = 100L; result["letzteSyncs"] = new JsonObject();
            result["syncMetadaten"] = new JsonObject { ["nextcloud"] = new JsonObject { ["ausstehendeTransaktion"] = tx } };
            var saved = result.DeepClone().AsObject(); saved["jahrestage"] = actual.DeepClone();
            saved["syncMetadaten"]!["nextcloud"]!.AsObject().Remove("ausstehendeTransaktion");
            var proof = Collection(local); proof["transactionId"] = tx; saved["syncAbgleichNachweis"] = proof;
            var unchanged = result.ToJsonString();
            try
            {
                var observed = SyncBaseline.ContainsSavedResult(result, saved);
                if (observed != expected || result.ToJsonString() != unchanged)
                    failures.Add(name + ": expected " + expected + ", got " + observed);
                else Console.WriteLine("ANNIVERSARY-441 PASS " + name);
            }
            catch (Exception e) { failures.Add(name + ": " + e.GetType().Name + ": " + e.Message); }
        }
        var a = Annual("a", "calendar-a"); var b = Annual("b", "calendar-b"); var edited = Edit(b, "local edit");
        Check("two calendars", Rows(a,b), Rows(a,b), Rows(a,b), Rows(a,b), true);
        Check("late local edit B", Rows(a,b), Rows(a,edited), Rows(a,b), Rows(a,edited), true);
        Check("collapsed wrong output", Rows(a,b), Rows(a,edited), Rows(a,b), Rows(Edit(a,"local edit")), false);
        Check("delete A", Rows(a,b), Rows(b), Rows(a,b), Rows(b), true);
        Check("wrong record after deletion", Rows(a,b), Rows(b), Rows(a,b), Rows(a), false);
        Check("delete B", Rows(a,b), Rows(a), Rows(a,b), Rows(a), true);
        var ia = Annual("a"); ia["icsQuelleId"] = "import-a";
        var ib = Annual("b"); ib["icsQuelleId"] = "import-b";
        Check("two imports", Rows(ia,ib), Rows(ia,Edit(ib,"late")), Rows(ia,ib), Rows(ia,Edit(ib,"late")), true);
        var ua = Annual("a", uid:"b"); var ub = Annual("b", uid:"");
        Check("UID vs ID", Rows(ua,ub), Rows(ua,ub), Rows(ua,ub), Rows(ua,ub), true);
        var bound = ia.DeepClone().AsObject(); bound["syncKalenderUid"] = "calendar-a";
        bound["sync"] = true; bound["syncQuellen"] = new JsonObject { ["calendar-a"] = new JsonObject { ["id"] = "/created", ["etag"] = "created" } };
        Check("first binding", Rows(ia), Rows(Edit(ia,"late")), Rows(bound), Rows(Edit(bound,"late")), true);
        var ambiguous = Annual("b", "calendar-a");
        Check("same source ambiguous", Rows(a,ambiguous), Rows(a,ambiguous), Rows(a,ambiguous), Rows(a), false);
        Check("duplicate remote", Rows(a), Rows(a), Rows(a,ambiguous), Rows(a,ambiguous), false);
        var x = Annual("x",uid:""); var y = Annual("y",uid:"");
        Check("ID only", Rows(x,y), Rows(x,y), Rows(x,y), Rows(x,y), true);
        var unique = Annual("a","calendar-a","unique");
        Check("ordinary unique", Rows(unique), Rows(unique), Rows(unique), Rows(unique), true);
        foreach (var failure in failures) Console.WriteLine("ANNIVERSARY-441 FAIL " + failure);
        Console.WriteLine($"ANNIVERSARY-441 cases={total} passed={total-failures.Count} failed={failures.Count}");
        TestAssert.That(failures.Count == 0, "Anniversary SaveACK regression: " + string.Join("; ", failures));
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
