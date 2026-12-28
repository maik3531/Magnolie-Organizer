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
        if (OperatingSystem.IsWindows()) JournalScope441Tests.Run();
        return Task.CompletedTask;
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
