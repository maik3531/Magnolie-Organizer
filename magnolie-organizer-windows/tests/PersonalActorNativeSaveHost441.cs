using System.Text.Json;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows.Tests;

// #441: real extracted native writer and native sync-commit/journal-selection methods.
// No provider, WebView, or live user profile; no scope is inferred for a legacy journal.
internal sealed partial class PersonalActorNativeSaveHost
{
    internal static async Task Verify441NativeSaveAsync()
    {
        if (!OperatingSystem.IsWindows()) throw new PlatformNotSupportedException("Native DPAPI regression requires Windows");
        var tx = new string('a', 64);
        var other = new string('b', 64);
        static JsonObject Annual(string id, string uid) => new()
        {
            ["id"] = id, ["uid"] = uid, ["syncKalenderUid"] = "fixture-calendar",
            ["typ"] = "wedding", ["name"] = "Synthetic " + id, ["datum"] = "2001-02-03"
        };
        static JsonObject Collections(bool ambiguous, bool changedContact = false) => new()
        {
            ["termine"] = new JsonArray(), ["aufgaben"] = new JsonArray(),
            ["kontakte"] = new JsonArray(new JsonObject { ["id"] = "fixture-contact", ["uid"] = "contact-uid", ["vorname"] = changedContact ? "Updated" : "Original" }),
            ["jahrestage"] = new JsonArray(Annual("a", "shared"), Annual("b", ambiguous ? "shared" : "unique")),
            ["geloescht"] = new JsonObject { ["termine"] = new JsonArray(), ["aufgaben"] = new JsonArray(), ["kontakte"] = new JsonArray() }
        };
        var cases = new (string Name, bool Scope, bool Ambiguous, bool LegacyPath, string Phase, string Negative, bool Expected)[]
        {
            ("bound-ambiguous-local-edit", true, true, false, "complete", "", true),
            ("bound-unique", true, false, false, "complete", "", true),
            ("bound-wrong-content", true, true, false, "complete", "content", false),
            ("bound-wrong-proof", true, false, false, "complete", "proof", false),
            ("bound-wrong-marker", true, false, false, "complete", "marker", false),
            ("bound-wrong-epoch", true, false, false, "complete", "epoch", false),
            ("bound-progress", true, false, false, "contacts:windows-contacts", "", false),
            ("legacy-unsuffixed-unique", false, false, true, "complete", "", true),
            ("legacy-suffixed-unique", false, false, false, "complete", "", true),
            // Preserve the existing conservative failure: the old journal lacks scope evidence.
            ("legacy-unsuffixed-ambiguous", false, true, true, "complete", "", false),
            ("legacy-suffixed-ambiguous", false, true, false, "complete", "", false)
        };
        var failures = new List<string>();
        foreach (var item in cases)
        {
            var root = Directory.CreateTempSubdirectory("magnolie-441-native-save-");
            try
            {
                var before = Collections(item.Ambiguous);
                before["syncEpoch"] = "fixture-epoch";
                before["letzterSync"] = 0L;
                before["letzteSyncs"] = new JsonObject();
                before["syncMetadaten"] = new JsonObject { ["nextcloud"] = new JsonObject { ["ausstehendeTransaktion"] = tx } };
                var host = new PersonalActorNativeSaveHost(root.FullName, before.ToJsonString());
                var result = Collections(item.Ambiguous, changedContact: true);
                result["syncEpoch"] = item.Negative == "epoch" ? "wrong-epoch" : "fixture-epoch";
                result["transactionId"] = tx;
                result["syncAbgleichBasis"] = Collections(item.Ambiguous);
                result["letzterSync"] = 100L;
                result["letzteSyncs"] = new JsonObject();
                result["syncMetadaten"] = new JsonObject { ["nextcloud"] = new JsonObject { ["ausstehendeTransaktion"] = tx, ["pendingCommitId"] = tx } };
                result["syncNachRestore"] = null;
                if (item.Scope) result["syncScope"] = NextcloudSyncJournal.CreateScope("windows-contacts", []);
                var journalPath = host.paths.NextcloudSyncJournal + (item.LegacyPath ? "" : "." + tx);
                var journal = new NextcloudSyncJournal(journalPath);
                journal.Save(tx, item.Phase, result);
                var unrelatedPath = host.paths.NextcloudSyncJournal + "." + other;
                new NextcloudSyncJournal(unrelatedPath).Save(other, "start", new JsonObject());
                var untouched = File.ReadAllBytes(unrelatedPath);
                var journalBytes = File.ReadAllBytes(journalPath);
                TestAssert.That(!host.CommitSynchronization(tx) && File.ReadAllBytes(journalPath).SequenceEqual(journalBytes),
                    "Commit accepted before native durable save");
                var local = Collections(item.Ambiguous);
                local["jahrestage"]![1]!["notiz"] = "Local edit";
                var saved = result.DeepClone().AsObject();
                saved["syncEpoch"] = "fixture-epoch";
                saved.Remove("syncAbgleichBasis");
                saved.Remove("syncScope");
                saved.Remove("transactionId");
                saved["jahrestage"] = local["jahrestage"]!.DeepClone();
                local["transactionId"] = item.Negative == "proof" ? other : tx;
                saved["syncAbgleichNachweis"] = local;
                saved["syncMetadaten"]!["nextcloud"]!.AsObject().Remove("ausstehendeTransaktion");
                if (item.Negative == "marker") saved["syncMetadaten"]!["nextcloud"]!["pendingCommitId"] = other;
                if (item.Negative == "content") saved["jahrestage"]![1]!["notiz"] = "Unexpected edit";
                using (var message = JsonDocument.Parse(new JsonObject { ["id"] = 1, ["text"] = saved.ToJsonString() }.ToJsonString()))
                    await host.SaveAsync(message.RootElement);
                var ack = host.Responses.Last();
                TestAssert.That(ack.Callback == "App.gespeichert" && ack.Value["ok"]?.GetValue<bool>() == true &&
                    ack.Value["committed"]?.GetValue<bool>() == true, "Actual native writer did not acknowledge the fixture");
                var encryptedBytes = File.ReadAllBytes(host.DataPath);
                TestAssert.That(EncryptionService.IsEncrypted(File.ReadAllText(host.DataPath)), "Expected encrypted native book");
                var reopened = new PersonalActorNativeSaveHost(root.FullName, before.ToJsonString(), reopen: true);
                TestAssert.That(JsonNode.DeepEquals(JsonNode.Parse(reopened.CurrentNativeText!), saved), "Actual reopened book differed");
                var accepted = reopened.CommitSynchronization(tx);
                TestAssert.That(accepted == item.Expected, "Unexpected native commit outcome");
                TestAssert.That(File.Exists(journalPath) == !item.Expected, "Wrong journal retirement");
                if (!item.Expected)
                    TestAssert.That(File.ReadAllBytes(journalPath).SequenceEqual(journalBytes), "Rejected journal modified");
                else
                    TestAssert.That(!reopened.CommitSynchronization(tx), "Commit replay succeeded");
                TestAssert.That(File.ReadAllBytes(unrelatedPath).SequenceEqual(untouched), "Unrelated journal modified");
                TestAssert.That(File.ReadAllBytes(reopened.DataPath).SequenceEqual(encryptedBytes), "Commit modified saved book");
                Console.WriteLine($"NATIVE441 {item.Name} expected={item.Expected} observed={accepted} pass=True");
            }
            catch (Exception error)
            {
                failures.Add(item.Name + ": " + error.Message);
                Console.WriteLine($"NATIVE441 {item.Name} pass=False {error.GetType().Name}: {error.Message}");
            }
            finally { root.Delete(recursive: true); }
        }
        Console.WriteLine($"NATIVE441 cases={cases.Length} passed={cases.Length - failures.Count} failed={failures.Count}");
        TestAssert.That(failures.Count == 0, "Native save and commit regression: " + string.Join("; ", failures));
    }
}
