using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

// #441: characterize actual archive provenance; not a new scope-authorization rule.
internal static class Review441SnapshotOriginTests
{
    internal static void Run()
    {
        if (!OperatingSystem.IsWindows()) throw new PlatformNotSupportedException("Windows native snapshot regression");
        var root = Directory.CreateTempSubdirectory("magnolie-441-origin-");
        var now = new DateTimeOffset(2026, 12, 29, 1, 0, 0, TimeSpan.Zero);
        var tx = new string('a', 64);
        var other = new string('b', 64);
        JsonObject Book(string transaction, string epoch, string mode, string[]? calendars)
        {
            var choice = new JsonObject { ["adressbuchUid"] = "fixture-book", ["kalenderUid"] = calendars?.FirstOrDefault() ?? "" };
            if (calendars is not null) choice["kalenderUids"] = new JsonArray(calendars.Select(x => (JsonNode?)JsonValue.Create(x)).ToArray());
            return new JsonObject
            {
                ["version"] = 7,
                ["termine"] = new JsonArray(), ["aufgaben"] = new JsonArray(),
                ["kontakte"] = new JsonArray(new JsonObject { ["id"] = "fixture", ["vorname"] = "Synthetic" }),
                ["jahrestage"] = new JsonArray(), ["geloescht"] = new JsonObject(),
                ["einstellungen"] = new JsonObject { ["allgemein"] = new JsonObject { ["wiederherstellungsmodus"] = mode } },
                ["syncEpoch"] = epoch,
                ["syncAbgleichBasis"] = new JsonObject { ["wahl"] = choice, ["syncEpoch"] = epoch },
                ["syncMetadaten"] = new JsonObject { ["nextcloud"] = new JsonObject { ["ausstehendeTransaktion"] = transaction } }
            };
        }
        RecoveryJournal Journal(string name) => new(Path.Combine(root.FullName, name), Path.Combine(root.FullName, name + ".json"), clock: () => now);
        static JsonObject Read(RecoveryJournal journal, SnapshotInfo point) =>
            GesamtarchivService.ReadOriginalBook(journal.ReadPayload(point.Id, journal.SnapshotRevision(point.Id))).Daten;
        static string? Tx(JsonObject book) => book["syncMetadaten"]?["nextcloud"]?["ausstehendeTransaktion"]?.GetValue<string>();
        static JsonObject Choice(JsonObject book) => book["syncAbgleichBasis"]!["wahl"]!.AsObject();
        var passed = 0;
        var failed = new List<string>();
        void Case(string name, Action action)
        {
            try { action(); passed++; Console.WriteLine("SNAPSHOT441 " + name + " pass=True"); }
            catch (Exception ex) { failed.Add(name + ": " + ex.Message); Console.WriteLine("SNAPSHOT441 " + name + " pass=False " + ex.GetType().Name + ": " + ex.Message); }
        }
        try
        {
            Case("interval-reuses-older-transaction", () =>
            {
                var j = Journal("interval");
                var older = Book(other, "epoch-1", "weekly", ["old-calendar"]);
                var intended = Book(tx, "epoch-1", "weekly", []);
                var first = j.Create(older, SnapshotReason.Periodic, "2.0.34");
                now = now.AddMinutes(1);
                var actual = j.Create(intended, SnapshotReason.PreContact, "2.0.34");
                var read = Read(j, actual);
                TestAssert.That(actual.Id == first.Id && Tx(read) == other && read["syncEpoch"]!.GetValue<string>() == "epoch-1" &&
                    Choice(read)["kalenderUids"]!.AsArray().Count == 1, "Expected the older verified payload, not a transaction-bound snapshot");
            });
            Case("change-deduplicates-conflicting-scope", () =>
            {
                var j = Journal("choice");
                var older = Book(tx, "epoch-1", "change", ["old-calendar"]);
                var intended = Book(tx, "epoch-1", "change", []);
                var first = j.Create(older, SnapshotReason.PreContact, "2.0.34");
                now = now.AddMinutes(1);
                TestAssert.That(!RecoveryJournal.HasRecoverableChanges(older, intended), "Bookkeeping unexpectedly became user content");
                var actual = j.Create(intended, SnapshotReason.PreContact, "2.0.34");
                var read = Read(j, actual);
                TestAssert.That(actual.Id == first.Id && Tx(read) == tx && Choice(read)["kalenderUids"]!.AsArray().Count == 1,
                    "Expected conflicting original choice despite matching transaction and epoch");
            });
            Case("change-deduplicates-older-epoch", () =>
            {
                var j = Journal("epoch");
                var older = Book(tx, "old-epoch", "change", []);
                var intended = Book(tx, "new-epoch", "change", []);
                var first = j.Create(older, SnapshotReason.PreContact, "2.0.34");
                now = now.AddMinutes(1);
                var actual = j.Create(intended, SnapshotReason.PreContact, "2.0.34");
                TestAssert.That(actual.Id == first.Id && actual.SyncEpoch == "old-epoch" &&
                    Read(j, actual)["syncAbgleichBasis"]!["syncEpoch"]!.GetValue<string>() == "old-epoch", "Expected older epoch to remain visible");
            });
            Case("fresh-ordinary-archive-preserves-choice", () =>
            {
                var j = Journal("fresh");
                var point = j.Create(Book(tx, "epoch-1", "change", []), SnapshotReason.PreContact, "2.0.34");
                var read = Read(j, point);
                TestAssert.That(Tx(read) == tx && Choice(read)["kalenderUids"] is JsonArray a && a.Count == 0 &&
                    read["syncAbgleichBasis"]!["syncEpoch"]!.GetValue<string>() == "epoch-1", "Explicit empty scope lost in fresh archive");
            });
            Case("exact-book-distinguishes-missing-from-empty", () =>
            {
                var j = Journal("exact");
                var missing = Book(tx, "epoch-1", "change", null);
                var empty = Book(tx, "epoch-1", "change", []);
                var first = j.CreateExactBook(missing, "2.0.34");
                now = now.AddMinutes(1);
                var second = j.CreateExactBook(empty, "2.0.34");
                var firstData = GesamtarchivService.ReadOriginalBook(j.ReadPayload(first.Id), requireExactBook: true).Daten;
                var secondData = GesamtarchivService.ReadOriginalBook(j.ReadPayload(second.Id), requireExactBook: true).Daten;
                TestAssert.That(first.Id != second.Id && !Choice(firstData).ContainsKey("kalenderUids") &&
                    Choice(secondData)["kalenderUids"] is JsonArray list && list.Count == 0 &&
                    NativeBookJson.Same(secondData, empty), "Exact archive did not distinguish original choices");
            });
            Case("exact-book-preserves-wrong-transaction-not-authority", () =>
            {
                var j = Journal("exact-tx");
                var point = j.CreateExactBook(Book(other, "epoch-1", "change", []), "2.0.34");
                var read = Read(j, point);
                TestAssert.That(Tx(read) == other && Tx(read) != tx, "Archive reader replaced original transaction");
            });
            Case("restore-invalidates-old-scope-and-markers", () =>
            {
                var j = Journal("restore");
                var before = Book(tx, "epoch-1", "change", []);
                before["syncMetadaten"]!["nextcloud"]!["pendingCommitId"] = tx;
                var point = j.CreateExactBook(before, "2.0.34");
                var bytes = j.ReadPayload(point.Id);
                var read = Read(j, point);
                var epoch = RestoreSyncState.Prepare(read, now, restoreSmsPlans: false);
                TestAssert.That(epoch != "epoch-1" && read["syncEpoch"]!.GetValue<string>() == epoch &&
                    !read.ContainsKey("syncAbgleichBasis") && Tx(read) is null &&
                    read["syncMetadaten"]!["nextcloud"]!["pendingCommitId"] is null &&
                    read["syncNachRestore"]!["additiv"]!.GetValue<bool>() &&
                    j.ReadPayload(point.Id) == bytes, "Restore retained stale transaction authority or mutated archive");
            });
            Console.WriteLine($"SNAPSHOT441 cases={passed + failed.Count} passed={passed} failed={failed.Count}");
            TestAssert.That(failed.Count == 0, "Snapshot provenance regression: " + string.Join("; ", failed));
        }
        finally { root.Delete(recursive: true); }
    }
}
