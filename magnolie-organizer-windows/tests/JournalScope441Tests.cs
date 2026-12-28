using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

// #441: real native journal and SaveACK predicate; controlled synthetic bridge payload.
// Does not invoke the full BridgeDispatcher, provider, or user's book.
internal static class JournalScope441Tests
{
    internal static void Run()
    {
        if (!OperatingSystem.IsWindows()) throw new PlatformNotSupportedException("Windows native journal probe");
        var root = Path.Combine(Path.GetTempPath(), "magnolie-441-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(root);
        var tx = new string('a', 64);
        var failed = new List<string>();
        var count = 0;
        static JsonObject Annual(string id, string source, string uid = "same")
            => new() { ["id"] = id, ["uid"] = uid, ["syncKalenderUid"] = source,
                ["typ"] = "wedding", ["datum"] = "2000-12-25", ["name"] = "Synthetic " + id };
        static JsonArray Rows(params JsonObject[] items)
            => new(items.Select(x => x.DeepClone()).ToArray());
        static JsonObject Edit(JsonObject item)
        {
            var copy = item.DeepClone().AsObject(); copy["notiz"] = "Local edit"; return copy;
        }
        static JsonObject Collections(JsonArray items, bool changedContact = false)
            => new() { ["termine"] = new JsonArray(), ["aufgaben"] = new JsonArray(),
                ["kontakte"] = new JsonArray(new JsonObject { ["id"] = "fixture-contact", ["vorname"] = changedContact ? "Updated" : "Original" }),
                ["jahrestage"] = items.DeepClone(), ["geloescht"] = new JsonObject {
                    ["termine"] = new JsonArray(), ["aufgaben"] = new JsonArray(), ["kontakte"] = new JsonArray() } };
        void Check(string name, JsonArray before, JsonArray local, JsonArray actual, bool expected, string negative = "")
        {
            count++;
            var path = Path.Combine(root, count.ToString());
            var journal = new NextcloudSyncJournal(path);
            string observed = "not-run"; bool durable = false;
            try
            {
                var basis = Collections(before);
                var result = Collections(before, true);
                result["syncAbgleichBasis"] = basis.DeepClone();
                result["syncScope"] = NextcloudSyncJournal.CreateScope("windows-contacts", []);
                journal.Save(tx, "start", result);
                var start = journal.Load();
                TestAssert.That(start is not null && start.Value.Phase == "start" &&
                    NextcloudSyncJournal.MatchesScope(start.Value.Payload, NextcloudSyncJournal.CreateScope("windows-contacts", [])) &&
                    !NextcloudSyncJournal.MatchesScope(start.Value.Payload, NextcloudSyncJournal.CreateScope("windows-contacts", ["other-calendar"])) &&
                    !NextcloudSyncJournal.MatchesScope(start.Value.Payload, NextcloudSyncJournal.CreateScope("other-book", [])), "Scope binding");
                result["syncEpoch"] = "fixture-epoch";
                result["letzterSync"] = 100L;
                result["letzteSyncs"] = new JsonObject();
                result["syncMetadaten"] = new JsonObject { ["nextcloud"] = new JsonObject { ["pendingCommitId"] = tx } };
                result["syncNachRestore"] = null;
                journal.Save(tx, "contacts:windows-contacts", result);
                var progress = new NextcloudSyncJournal(path).Load();
                TestAssert.That(progress is not null && progress.Value.Id == tx && progress.Value.Phase == "contacts:windows-contacts"
                    && JsonNode.DeepEquals(progress.Value.Payload, result), "Progress roundtrip");
                result["transactionId"] = tx;
                result["bericht"] = "Synthetic completion";
                journal.Save(tx, "complete", result);
                var loaded = new NextcloudSyncJournal(path).Load();
                TestAssert.That(loaded is not null && loaded.Value.Id == tx && loaded.Value.Phase == "complete"
                    && JsonNode.DeepEquals(loaded.Value.Payload, result), "Completion roundtrip");
                var payload = loaded!.Value.Payload;
                var original = File.ReadAllBytes(path);
                var saved = result.DeepClone().AsObject();
                saved.Remove("syncAbgleichBasis");
                saved["jahrestage"] = actual.DeepClone();
                var proof = Collections(local); proof["transactionId"] = tx;
                saved["syncAbgleichNachweis"] = proof;
                if (negative == "transaction") proof["transactionId"] = new string('b', 64);
                if (negative == "epoch") saved["syncEpoch"] = "other-epoch";
                if (negative == "marker") saved["syncMetadaten"]!["nextcloud"]!["pendingCommitId"] = new string('b', 64);
                if (negative == "proof") saved.Remove("syncAbgleichNachweis");
                if (negative == "scope") payload["syncScope"]!["calendarIds"] = new JsonArray(new JsonObject());
                if (negative == "remote") payload["jahrestage"] = Rows(Edit(before[0]!.AsObject()));
                if (negative == "tombstones") saved["geloescht"]!["termine"] = new JsonArray(new JsonObject { ["uid"] = "unexpected" });
                var bookPath = path + ".book";
                File.WriteAllText(bookPath, saved.ToJsonString());
                var reopened = JsonNode.Parse(File.ReadAllText(bookPath))!.AsObject();
                try
                {
                    var ok = SyncBaseline.ContainsSavedResult(payload, reopened);
                    observed = ok ? "accept" : "reject";
                    if (ok)
                        durable = journal.Commit(tx) && journal.Load() is null && !File.Exists(path);
                    else
                        durable = File.Exists(path) && File.ReadAllBytes(path).SequenceEqual(original)
                            && JsonNode.DeepEquals(journal.Load()!.Value.Payload, result);
                }
                catch (Exception ex)
                {
                    observed = ex.GetType().Name;
                    durable = File.Exists(path) && File.ReadAllBytes(path).SequenceEqual(original);
                }
            }
            catch (Exception ex) { observed = "fixture-" + ex.GetType().Name; }
            var pass = observed == (expected ? "accept" : "reject") && durable;
            Console.WriteLine($"SCOPE441 {name} expected={(expected ? "accept" : "reject")} observed={observed} durable={durable} pass={pass}");
            if (!pass) failed.Add(name);
        }
        try
        {
            var a = Annual("a", "calendar-a"); var b = Annual("b", "calendar-a");
            var c = Annual("c", "calendar-b"); var d = Annual("d", "calendar-c", "different");
            Check("unique", Rows(d), Rows(d), Rows(d), true);
            Check("distinct-source", Rows(a,c), Rows(a,c), Rows(a,c), true);
            Check("ambiguous-untouched", Rows(a,b), Rows(a,b), Rows(a,b), true);
            Check("ambiguous-edit", Rows(a,b), Rows(a,Edit(b)), Rows(a,Edit(b)), true);
            Check("ambiguous-deletion", Rows(a,b), Rows(b), Rows(b), true);
            Check("ambiguous-insertion", Rows(a,b), Rows(a,b,d), Rows(a,b,d), true);
            Check("ambiguous-reorder", Rows(a,b), Rows(b,a), Rows(b,a), true);
            Check("wrong-drop", Rows(a,b), Rows(a,b), Rows(a), false);
            Check("wrong-content", Rows(d), Rows(d), Rows(Edit(d)), false);
            Check("wrong-transaction", Rows(d), Rows(d), Rows(d), false, "transaction");
            Check("wrong-epoch", Rows(d), Rows(d), Rows(d), false, "epoch");
            Check("wrong-marker", Rows(d), Rows(d), Rows(d), false, "marker");
            Check("missing-proof", Rows(d), Rows(d), Rows(d), false, "proof");
            Check("invalid-scope", Rows(d), Rows(d), Rows(d), false, "scope");
            Check("remote-changed-unselected", Rows(d), Rows(d), Rows(d), false, "remote");
            Check("extra-tombstone", Rows(d), Rows(d), Rows(d), false, "tombstones");
            Console.WriteLine($"SCOPE441 cases={count} passed={count-failed.Count} failed={failed.Count}");
            TestAssert.That(failed.Count == 0, "Journal scope regression: " + string.Join("; ", failed));
        }
        finally { Directory.Delete(root, true); }
    }
}
