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
        AnniversarySourceIdentity();
        return Task.CompletedTask;
    }
    // Refs #441: exercise the actual native saved-result verifier, not a copied implementation.
    private static void AnniversarySourceIdentity()
    {
        const string same = "synthetic-shared-uid";
        JsonObject Annual(string id, string source = "", string uid = same) => new()
        {
            ["id"] = id, ["uid"] = uid, ["syncKalenderUid"] = source,
            ["name"] = "Synthetic " + id, ["typ"] = "wedding", ["datum"] = "2000-12-25", ["notiz"] = id + " original"
        };
        JsonObject Change(JsonObject item, string field, string value)
        { var copy = item.DeepClone().AsObject(); copy[field] = value; return copy; }
        JsonArray Rows(params JsonObject[] items) => new(items.Select(i => i.DeepClone()).ToArray());
        JsonObject Collection(JsonArray rows) => new()
        {
            ["termine"] = new JsonArray(), ["aufgaben"] = new JsonArray(), ["kontakte"] = new JsonArray(),
            ["jahrestage"] = rows.DeepClone(), ["geloescht"] = new JsonObject
            { ["termine"] = new JsonArray(), ["aufgaben"] = new JsonArray(), ["kontakte"] = new JsonArray() },
            ["syncEpoch"] = "synthetic-epoch", ["letzterSync"] = 100L,
            ["letzteSyncs"] = new JsonObject(), ["syncMetadaten"] = new JsonObject()
        };
        var a = Annual("a", "calendar-a"); var b = Annual("b", "calendar-b");
        var edited = Change(b, "notiz", "b local edit");
        var first = Change(Annual("a"), "icsQuelleId", "import-a");
        var bound = Change(first, "syncKalenderUid", "calendar-a");
        var sameSource = Annual("b", "calendar-a");
        var importedA = Change(Annual("a"), "icsQuelleId", "import-a");
        var importedB = Change(Annual("b"), "icsQuelleId", "import-b");
        var idOnly = Annual("b", "", "");
        var uidOnly = Annual("a", "", "b");
        var legacyA = Annual("a", "", "legacy-a");
        var legacyB = Annual("b", "", "legacy-b");
        var cases = new (string Name, JsonArray Before, JsonArray Local, JsonArray Remote, JsonArray Saved, bool Expected)[]
        {
            ("different calendars unchanged", Rows(a,b), Rows(a,b), Rows(a,b), Rows(a,b), true),
            ("different calendars local edit", Rows(a,b), Rows(a,edited), Rows(a,b), Rows(a,edited), true),
            ("collapsed output", Rows(a,b), Rows(a,edited), Rows(a,b), Rows(Change(a,"notiz","b local edit")), false),
            ("delete A", Rows(a,b), Rows(b), Rows(a,b), Rows(b), true),
            ("wrong record kept", Rows(a,b), Rows(b), Rows(a,b), Rows(a), false),
            ("delete B", Rows(a,b), Rows(a), Rows(a,b), Rows(a), true),
            ("different import sources", Rows(importedA,importedB), Rows(importedA,importedB), Rows(importedA,importedB), Rows(importedA,importedB), true),
            ("UID and ID namespaces", Rows(uidOnly,idOnly), Rows(uidOnly,idOnly), Rows(uidOnly,idOnly), Rows(uidOnly,idOnly), true),
            ("first binding with local edit", Rows(first), Rows(Change(first,"notiz","local edit")), Rows(bound), Rows(Change(bound,"notiz","local edit")), true),
            ("ambiguous same source rejected", Rows(a,sameSource), Rows(a,sameSource), Rows(a,sameSource), Rows(a,sameSource), false),
            ("duplicate remote rejected", Rows(a), Rows(a), Rows(a,a), Rows(a,a), false),
            ("legacy unique unchanged", Rows(legacyA,legacyB), Rows(legacyA,legacyB), Rows(legacyA,legacyB), Rows(legacyA,legacyB), true),
            ("legacy wrong content rejected", Rows(legacyA), Rows(legacyA), Rows(legacyA), Rows(Change(legacyA,"notiz","wrong")), false),
            ("source mismatch rejected", Rows(a), Rows(a), Rows(a), Rows(Change(a,"syncKalenderUid","calendar-b")), false),
        };
        int passed = 0;
        foreach (var test in cases)
        {
            var result = Collection(test.Remote); var saved = Collection(test.Saved);
            result["transactionId"] = new string('a',64);
            result["syncAbgleichBasis"] = Collection(test.Before);
            var proof = Collection(test.Local); proof["transactionId"] = result["transactionId"]!.DeepClone();
            saved["syncAbgleichNachweis"] = proof;
            try
            {
                bool actual = SyncBaseline.ContainsSavedResult(result, saved);
                bool ok = actual == test.Expected;
                if (ok) passed++;
                Console.WriteLine($"#441 {(ok ? "PASS" : "FAIL")} {test.Name}: expected={test.Expected}, actual={actual}");
            }
            catch (Exception ex)
            {
                Console.WriteLine($"#441 FAIL {test.Name}: {ex.GetType().Name}: {ex.Message}");
            }
        }
        Console.WriteLine($"#441 Windows SaveACK: {passed}/{cases.Length}");
        TestAssert.That(passed == cases.Length, "Source-qualified anniversary SaveACK regression");
    }

}
