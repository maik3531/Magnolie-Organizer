using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class RecoveryJournalTests
{
    internal static async Task RunAsync()
    {
        BackupDataValidationTests.Run();
        var root = Path.Combine(Path.GetTempPath(), $"magnolie-journal-{Guid.NewGuid():N}");
        var now = new DateTimeOffset(2026, 8, 12, 10, 0, 0, TimeSpan.Zero);
        try
        {
            await TestLoadedOutboxQuarantine(root);
            TestUnchangedContents(root);
            TestExactContactMerge(root);
            var syncJournal = new RecoveryJournal(Path.Combine(root, "sync-once"), Path.Combine(root, "sync-once.json"));
            var beforeSync = new JsonObject { ["kontakte"] = new JsonArray(new JsonObject { ["id"] = "before" }),
                ["einstellungen"] = new JsonObject { ["allgemein"] = new JsonObject { ["wiederherstellungsmodus"] = "change" } } };
            TestAssert.That(RecoveryJournal.CreationMode(new JsonObject()) == "weekly" &&
                RecoveryJournal.CreationPeriod(new JsonObject()) == TimeSpan.FromDays(7), "Missing recovery preference must default to weekly.");
            TestAssert.That(RecoveryJournal.CreationMode(beforeSync) == "change", "Explicit change preference was overridden.");
            var explicitBefore = syncJournal.Create(beforeSync, SnapshotReason.PreContactImport, "2.0.22");
            var automaticBefore = syncJournal.Create(beforeSync, SnapshotReason.PreChange, "2.0.22");
            TestAssert.That(explicitBefore.Id == automaticBefore.Id && syncJournal.List().Count == 1,
                "Explicit synchronization protection and its following save created duplicate snapshots.");
            var changedState = beforeSync.DeepClone().AsObject(); changedState["kontakte"]![0]!["vorname"] = "Changed";
            var distinctBefore = syncJournal.Create(changedState, SnapshotReason.PreChange, "2.0.22");
            TestAssert.That(distinctBefore.Id != explicitBefore.Id && syncJournal.List().Count == 2,
                "A genuinely different recoverable state was discarded by snapshot deduplication.");
            var batchJournal = new RecoveryJournal(Path.Combine(root, "batch"), Path.Combine(root, "batch-settings.json"));
            var batchPoints = Enumerable.Range(0, 3).Select(index => batchJournal.Create(
                new JsonObject { ["notizen"] = new JsonArray(new JsonObject { ["id"] = "n", ["text"] = "point-" + index }) },
                SnapshotReason.Manual, "2.0.20")).ToArray();
            try { batchJournal.DeleteMany([batchPoints[0].Id, "../outside"]); throw new Exception("Invalid batch selection accepted."); }
            catch (InvalidDataException) { }
            TestAssert.That(batchJournal.List().Count == 3, "Invalid batch removed a valid point before rejecting the selection.");
            try { batchJournal.DeleteMany([]); throw new Exception("Empty batch selection accepted."); }
            catch (InvalidDataException) { }
            TestAssert.That(batchJournal.DeleteMany([batchPoints[0].Id, batchPoints[1].Id, batchPoints[0].Id]) == 2,
                "Batch deletion did not remove exactly the two unique selected points.");
            TestAssert.That(batchJournal.List().Single().Id == batchPoints[2].Id && batchJournal.DeleteMany([batchPoints[0].Id]) == 0,
                "Unselected point was removed or a repeated request was not idempotent.");
            var conditionalJournal = new RecoveryJournal(Path.Combine(root, "conditional"), Path.Combine(root, "conditional-settings.json"));
            var conditionalPoints = Enumerable.Range(0, 2).Select(index => conditionalJournal.Create(
                new JsonObject { ["notizen"] = new JsonArray(new JsonObject { ["id"] = "owned", ["text"] = "conditional-" + index }) },
                SnapshotReason.Manual, "2.0.27")).ToArray();
            var expectedRevisions = conditionalPoints.ToDictionary(item => item.Id, item => conditionalJournal.SnapshotRevision(item.Id));
            TestAssert.That(conditionalJournal.ReadPayload(conditionalPoints[0].Id, expectedRevisions[conditionalPoints[0].Id]).Contains("conditional-0"), "Current snapshot revision could not read the payload.");
            var activeRestore = conditionalJournal.CreateRestorePoint(new JsonObject { ["notizen"] = new JsonArray(new JsonObject { ["id"] = "owned-restore" }) }, "2.0.27");
            TestAssert.Throws<InvalidDataException>(() => conditionalJournal.DeleteMany([activeRestore.Id], new Dictionary<string, string> { [activeRestore.Id] = conditionalJournal.SnapshotRevision(activeRestore.Id) }),
                "Revision-checked deletion removed an active restore checkpoint.");
            conditionalJournal.ReleaseRestoreLease(activeRestore.Id);
            conditionalJournal.DeleteMany([activeRestore.Id], new Dictionary<string, string> { [activeRestore.Id] = conditionalJournal.SnapshotRevision(activeRestore.Id) });
            File.AppendAllText(Path.Combine(conditionalPoints[1].Directory, conditionalPoints[1].PayloadFile), "owned tamper");
            TestAssert.Throws<InvalidDataException>(() => conditionalJournal.ReadPayload(conditionalPoints[1].Id, expectedRevisions[conditionalPoints[1].Id]), "A changed snapshot was read using a stale restore revision.");
            TestAssert.Throws<InvalidDataException>(() => conditionalJournal.DeleteMany(conditionalPoints.Select(item => item.Id), expectedRevisions),
                "Stale snapshot revisions were accepted.");
            TestAssert.That(conditionalPoints.All(item => Directory.Exists(item.Directory)), "A stale selection deleted an unchanged snapshot before validating the complete batch.");
            TestAssert.Throws<InvalidDataException>(() => conditionalJournal.Inspect(conditionalPoints[1].Id, true), "Damaged payload passed verification.");
            var damagedInspection = conditionalJournal.Inspect(conditionalPoints[1].Id, false);
            TestAssert.That(damagedInspection.Revision != expectedRevisions[conditionalPoints[1].Id], "Inspection ignored changed payload bytes.");
            var currentRevisions = conditionalPoints.ToDictionary(item => item.Id, item => conditionalJournal.SnapshotRevision(item.Id));
            TestAssert.That(conditionalJournal.DeleteMany(conditionalPoints.Select(item => item.Id), currentRevisions) == 2,
                "Current revisions could not remove a selected damaged snapshot.");
            var migrationRoot = Path.Combine(root, "migration");
            var migrationPaths = new WindowsPaths(migrationRoot);
            Directory.CreateDirectory(migrationPaths.RecoveryJournal);
            var currentId = Guid.NewGuid().ToString();
            Directory.CreateDirectory(Path.Combine(migrationPaths.RecoveryJournal, currentId));
            var legacy = Path.Combine(migrationRoot, "wiederherstellungsstaende");
            Directory.CreateDirectory(legacy);
            var legacyId = Guid.NewGuid().ToString();
            Directory.CreateDirectory(Path.Combine(legacy, legacyId));
            migrationPaths.EnsureDirectories();
            TestAssert.That(!Directory.Exists(legacy) &&
                Directory.Exists(Path.Combine(migrationPaths.RecoveryJournal, currentId)) &&
                Directory.Exists(Path.Combine(migrationPaths.RecoveryJournal, legacyId)),
                "Nach der ersten Migration neu angelegte alte Snapshotpunkte werden nicht sicher nachgezogen.");

            var journal = new RecoveryJournal(Path.Combine(root, "wiederherstellungsstaende"),
                Path.Combine(root, "journal.json"), clock: () => now);
            TestAssert.That(journal.Schedule() is { Mode: "days", Maximum: 20, Days: 3650 },
                "Recovery defaults diverged from the desktop settings contract.");
            var data = new JsonObject { ["termine"] = new JsonArray(new JsonObject { ["id"] = "t1" }),
                ["kontakte"] = new JsonArray(), ["notizen"] = new JsonArray(new JsonObject { ["id"] = "n1",
                    ["anhaenge"] = new JsonArray(new JsonObject { ["name"] = "a.pdf", ["sha256"] = new string('a', 64),
                        ["daten"] = "data:application/pdf;base64,JVBERg==" }) }), ["syncEpoch"] = "epoch-1" };
            var preferences = data.DeepClone().AsObject();
            preferences["einstellungen"] = JsonNode.Parse("{\"ansicht\":\"month\",\"schrift\":{\"groesse\":\"large\"}}");
            preferences["letzterSync"] = 123;
            preferences["syncMetadaten"] = JsonNode.Parse("{\"nextcloud\":{\"ausstehendeTransaktion\":\"test\"}}");
            var photoBefore = new JsonObject { ["kontakte"] = new JsonArray(new JsonObject { ["id"] = "one", ["foto"] = "original" }) };
            var photoCache = photoBefore.DeepClone().AsObject();
            photoCache["kontaktFotoCache"] = new JsonObject { ["entries"] = new JsonArray() };
            photoCache["kontakte"]![0]!["fotoQuelle"] = new JsonObject { ["uid"] = "source", ["hash"] = new string('a', 64) };
            TestAssert.That(!RecoveryJournal.HasRecoverableChanges(photoBefore, photoCache), "Photo cache bookkeeping created a recovery point.");
            photoCache["kontakte"]![0]!["foto"] = "changed";
            TestAssert.That(RecoveryJournal.HasRecoverableChanges(photoBefore, photoCache), "Actual photo change lost its recovery boundary.");
            TestAssert.That(!RecoveryJournal.HasRecoverableChanges(data, preferences),
                "Einstellungen und Sync-Buchhaltung erzeugen unnötige Vorher-Stände.");
            var bookkeeping = data.DeepClone().AsObject();
            bookkeeping["notizen"]![0]!["uid"] = "other-source";
            bookkeeping["notizen"]![0]!["angelegt"] = 123;
            bookkeeping["notizen"]![0]!["geaendert"] = 456;
            bookkeeping["notizen"]![0]!["baumInhaltVersion"] = 3;
            bookkeeping["notizen"]![0]!["persoenlichVerknuepft"] = true;
            bookkeeping["notizen"]![0]!["baumFreigabe"] = JsonNode.Parse("{\"id\":\"shared\",\"partner\":[\"peer\"]}");
            bookkeeping["personalSync"] = JsonNode.Parse("{\"revision\":2}");
            TestAssert.That(!RecoveryJournal.HasRecoverableChanges(data, bookkeeping),
                "Note timestamps or source associations created a content snapshot.");
            bookkeeping["notizen"]![0]!["text"] = "Actual edit";
            TestAssert.That(RecoveryJournal.HasRecoverableChanges(data, bookkeeping), "Actual note content was treated as bookkeeping.");
            foreach (var field in new[] { "termine", "kontakte", "notizen", "customOrganizer", "gesundheit", "smsPlanung", "futureContent" })
            {
                var changed = preferences.DeepClone().AsObject();
                changed[field] = JsonNode.Parse("[{\"id\":\"changed\"}]");
                TestAssert.That(RecoveryJournal.HasRecoverableChanges(data, changed), "Inhaltsänderung wurde übersehen: " + field);
            }
            var deleted = data.DeepClone().AsObject(); deleted.Remove("notizen");
            TestAssert.That(RecoveryJournal.HasRecoverableChanges(data, deleted), "Gelöschte Inhalte wurden übersehen.");
            var first = journal.Create(data, SnapshotReason.Periodic, "2.0.2");
            var manifest = JsonNode.Parse(File.ReadAllText(Path.Combine(first.Directory, "manifest.json")))!.AsObject();
            TestAssert.That(manifest["format"]?.GetValue<string>() == "magnolie-snapshot" &&
                manifest["version"]?.GetValue<int>() == 1 && manifest["platform"]?.GetValue<string>() == "windows" &&
                manifest["reason"]?.GetValue<string>() == "weekly" && first.Reason == "weekly" &&
                Guid.TryParse(manifest["id"]?.GetValue<string>(), out _) && first.SyncEpoch == "epoch-1",
                "Snapshot-Manifest verletzt Format, UUID, Plattform oder Sync-Epoche.");
            TestAssert.That(GesamtarchivService.Read(journal.ReadPayload(first.Id)).Daten["termine"]!.AsArray().Count == 1,
                "Journal verwendet nicht den vorhandenen Gesamtarchiv-Payload.");
            TestAssert.That(GesamtarchivService.Read(journal.ReadPayload(first.Id)).Anhaenge == 1 &&
                data["notizen"]![0]!["anhaenge"]![0]!["daten"]!.ToString().StartsWith("data:", StringComparison.Ordinal),
                "Snapshot lost attachment bytes or mutated live data.");
            var archivedData = GesamtarchivService.Read(journal.ReadPayload(first.Id)).Daten;
            TestAssert.That(JsonNode.DeepEquals(RestoreSelection.Select(archivedData, new JsonObject(),
                ["all"], "replace")["notizen"], data["notizen"]), "Deleted attachment was not recovered from snapshot bytes.");
            foreach (var field in new[] { "sha256", "attachment_id", "id" })
            {
                var legacyAttachment = new JsonObject { [field] = "unique", ["name"] = "same.pdf", ["daten"] = "" };
                var liveAttachment = legacyAttachment.DeepClone().AsObject();
                liveAttachment["daten"] = "data:application/pdf;base64,JVBERg==";
                var legacyData = new JsonObject { ["anhaenge"] = new JsonArray(legacyAttachment) };
                var liveData = new JsonObject { ["anhaenge"] = new JsonArray(liveAttachment) };
                TestAssert.That(RestoreSelection.Select(legacyData, liveData, ["all"], "replace")["anhaenge"]![0]!["daten"]!
                    .ToString().StartsWith("data:"), "Unique legacy attachment was not recovered.");
                liveData["anhaenge"]!.AsArray().Add(liveAttachment.DeepClone());
                try { RestoreSelection.Select(legacyData, liveData, ["all"], "replace"); throw new Exception("Ambiguous identity accepted."); }
                catch (InvalidDataException) { }
                try { RestoreSelection.Select(legacyData, new JsonObject(), ["all"], "replace"); throw new Exception("Missing bytes accepted."); }
                catch (InvalidDataException) { }
            }
            var filenameOnly = JsonNode.Parse("{\"anhaenge\":[{\"name\":\"same.pdf\",\"daten\":\"\"}]}")!.AsObject();
            var sameFilename = JsonNode.Parse("{\"anhaenge\":[{\"name\":\"same.pdf\",\"daten\":\"data:application/pdf;base64,JVBERg==\"}]}")!.AsObject();
            try { RestoreSelection.Select(filenameOnly, sameFilename, ["all"], "replace"); throw new Exception("Filename-only identity accepted."); }
            catch (InvalidDataException) { }
            now = now.AddMinutes(1);
            var duplicate = journal.Create(data, SnapshotReason.Periodic, "2.0.2");
            TestAssert.That(duplicate.Id == first.Id && journal.List().Count == 1, "15-Minuten-Deduplizierung greift nicht.");

            File.AppendAllText(Path.Combine(first.Directory, "payload.magnolie"), "x");
            TestAssert.That(journal.List().Single(item => item.Id == first.Id).Integrity == "damaged",
                "Ein beschädigter Snapshot wird in der Liste fälschlich als intakt gemeldet.");
            try { journal.Verify(first.Id); throw new InvalidOperationException("Manipulierter Payload wurde angenommen."); }
            catch (InvalidDataException) { }
            var replacement = journal.Create(data, SnapshotReason.Periodic, "2.0.2");
            TestAssert.That(replacement.Id != first.Id && journal.Verify(replacement.Id).Id == replacement.Id,
                "Ein beschädigter Snapshot wurde als gültiges Deduplizierungsziel wiederverwendet.");

            var contact = journal.Create(data, SnapshotReason.PreContact, "2.0.2");
            var grouped = new RecoveryJournal(Path.Combine(root, "grouped-points"), Path.Combine(root, "grouped-settings.json"), clock: () => now);
            var groupedData = new JsonObject { ["einstellungen"] = new JsonObject { ["allgemein"] = new JsonObject {
                ["wiederherstellungsmodus"] = "interval", ["wiederherstellungsminuten"] = 30 } }, ["notizen"] = new JsonArray() };
            var groupedFirst = grouped.Create(groupedData, SnapshotReason.PreChange, "2.0.27");
            now = now.AddMinutes(10); groupedData["notizen"] = new JsonArray(new JsonObject { ["id"] = "changed", ["titel"] = "Changed" });
            TestAssert.That(grouped.Create(groupedData, SnapshotReason.PreContact, "2.0.27").Id == groupedFirst.Id,
                "Changed content produced another snapshot inside the configured interval.");
            TestAssert.That(grouped.Create(groupedData, SnapshotReason.Manual, "2.0.27").Id != groupedFirst.Id &&
                grouped.Create(groupedData, SnapshotReason.PreRestore, "2.0.27").Id != groupedFirst.Id, "Manual/restore points were suppressed.");
            now = now.AddMinutes(21);
            TestAssert.That(grouped.Create(groupedData, SnapshotReason.PreChange, "2.0.27").Id != groupedFirst.Id, "No new interval snapshot after expiry.");
            TestAssert.That(contact.Id == replacement.Id && contact.Reason == replacement.Reason,
                "Ein anderer Auslöser erzeugte bei unverändertem Inhalt einen zusätzlichen Punkt.");
            var contactManifestPath = Path.Combine(contact.Directory, "manifest.json");
            var legacyManifest = JsonNode.Parse(File.ReadAllText(contactManifestPath))!.AsObject();
            legacyManifest["reason"] = "periodic";
            File.WriteAllText(contactManifestPath, legacyManifest.ToJsonString());
            TestAssert.That(journal.Verify(contact.Id).Reason == "weekly",
                "Ein vorhandener Windows-Grund 'periodic' wird nicht als 'weekly' normalisiert.");

            if (Directory.Exists(first.Directory)) Directory.Delete(first.Directory, true);
            var manual = journal.Create(data, SnapshotReason.Manual, "2.0.2");
            now = now.AddDays(400);
            journal.Prune(2L * 1024 * 1024 * 1024, 20L * 1024 * 1024 * 1024);
            TestAssert.That(journal.List().Any(item => item.Id == manual.Id), "Angehefteter manueller Stand wurde entfernt.");
            TestAssert.That(journal.Schedule().Interval == "weekly" && journal.IsDue(), "Standardintervall ist nicht wöchentlich/fällig.");
            journal.RecordPeriodicResult(true);
            TestAssert.That(!journal.IsDue(), "Scheduler bleibt direkt nach erfolgreichem Lauf fällig.");
            foreach (var interval in new[] { "off", "6h", "12h", "daily", "weekly" })
                TestAssert.That(journal.SetInterval(interval).Interval == interval, $"Intervall {interval} wird nicht angenommen.");
            TestAssert.That(journal.SetMaximum(3).Maximum == 3,
                "Die gewählte Anzahl der Wiederherstellungspunkte wird nicht gespeichert.");
            for (var index = 0; index < 5; index++)
            {
                now = now.AddHours(1);
                journal.Create(new JsonObject { ["termine"] = new JsonArray(
                    new JsonObject { ["id"] = $"retention-{index}" }),
                    ["einstellungen"] = new JsonObject { ["allgemein"] = new JsonObject { ["wiederherstellungsmodus"] = "change" } } }, SnapshotReason.PreSync, "2.0.2");
            }
            TestAssert.That(journal.List().Count == 3,
                "Die gewählte Anzahl der Wiederherstellungspunkte wird nicht durchgesetzt.");
            var daysSchedule = journal.SetRetention("days", 9, 2);
            TestAssert.That(daysSchedule.Mode == "days" && daysSchedule.Maximum == 9 && daysSchedule.Days == 2,
                "Der tagebasierte Aufbewahrungsmodus wird nicht vollständig gespeichert.");
            var persistedJournal = new RecoveryJournal(Path.Combine(root, "wiederherstellungsstaende"),
                Path.Combine(root, "journal.json"), clock: () => now);
            TestAssert.That(persistedJournal.Schedule() is { Mode: "days", Maximum: 9, Days: 2 },
                "Die Aufbewahrungswahl überlebt keinen Neustart.");
            var expiring = journal.Create(new JsonObject { ["termine"] = new JsonArray(
                new JsonObject { ["id"] = "days-old" }),
                ["einstellungen"] = new JsonObject { ["allgemein"] = new JsonObject { ["wiederherstellungsmodus"] = "change" } } }, SnapshotReason.PreSync, "2.0.2");
            now = now.AddDays(3);
            var current = journal.Create(new JsonObject { ["termine"] = new JsonArray(
                new JsonObject { ["id"] = "days-current" }),
                ["einstellungen"] = new JsonObject { ["allgemein"] = new JsonObject { ["wiederherstellungsmodus"] = "change" } } }, SnapshotReason.PreSync, "2.0.2");
            TestAssert.That(journal.List().All(item => item.Id != expiring.Id) &&
                journal.List().Any(item => item.Id == current.Id) && journal.List().Any(item => item.Id == manual.Id),
                "Die tagebasierte Aufbewahrung entfernt junge oder angeheftete Stände nicht korrekt.");
            TestAssert.That(journal.SetMaximum(2) is { Mode: "count", Maximum: 2, Days: 2 },
                "Der alte journal_anzahl-Vertrag schaltet nicht kompatibel auf Anzahl zurück.");

            var protectedMaximumRoot = Path.Combine(root, "protected-maximum");
            var protectedMaximum = new RecoveryJournal(protectedMaximumRoot,
                Path.Combine(root, "protected-maximum.json"), clock: () => now);
            protectedMaximum.SetRetention("count", 2, 1);
            var pinnedOne = protectedMaximum.Create(new JsonObject { ["id"] = "manual-1" }, SnapshotReason.Manual, "2.0.2");
            now = now.AddSeconds(1);
            var pinnedTwo = protectedMaximum.Create(new JsonObject { ["id"] = "manual-2" }, SnapshotReason.Manual, "2.0.2");
            now = now.AddSeconds(1);
            var newest = protectedMaximum.Create(new JsonObject { ["id"] = "automatic" }, SnapshotReason.Periodic, "2.0.2");
            TestAssert.That(protectedMaximum.List().Any(item => item.Id == pinnedOne.Id) &&
                protectedMaximum.List().Any(item => item.Id == pinnedTwo.Id) &&
                protectedMaximum.List().Any(item => item.Id == newest.Id),
                "Ein neuer automatischer Stand wurde gelöscht, obwohl bereits alle Zählplätze geschützt waren.");
            now = now.AddSeconds(1);
            var nextAutomatic = protectedMaximum.Create(new JsonObject { ["id"] = "next-automatic" }, SnapshotReason.Periodic, "2.0.2");
            TestAssert.That(protectedMaximum.List().Count == 3 &&
                protectedMaximum.List().Any(item => item.Id == nextAutomatic.Id) &&
                protectedMaximum.List().All(item => item.Id != newest.Id),
                "The temporary creation lease retained an extra old automatic point.");

            var compressionRoot = Path.Combine(root, "compression");
            var compressionNow = new DateTimeOffset(2024, 1, 1, 10, 0, 0, TimeSpan.Zero);
            var compressionJournal = new RecoveryJournal(compressionRoot,
                Path.Combine(root, "compression.json"), clock: () => compressionNow);
            var compressionData = new JsonObject { ["notizen"] = new JsonArray(
                Enumerable.Range(0, 200).Select(index => (JsonNode)new JsonObject
                    { ["id"] = index.ToString(), ["text"] = new string('M', 200) }).ToArray()) };
            var oldPoint = compressionJournal.Create(compressionData, SnapshotReason.Manual, "2.0.2");
            var originalCompressionPayload = compressionJournal.ReadPayload(oldPoint.Id);
            var originalCompressionManifest = File.ReadAllBytes(Path.Combine(oldPoint.Directory, "manifest.json"));
            compressionNow = compressionNow.AddDays(366);
            var compressed = compressionJournal.CompressOld();
            if (compressed == (0, 0))
            {
                var diagnostic = DiagnoseXz(compressionRoot, oldPoint.Directory);
                TestAssert.That(OperatingSystem.IsWindows() && diagnostic.Contains(
                    "CreateExit=1; CreateError=tar.exe: Unsupported compression option --xz;", StringComparison.Ordinal),
                    "Komprimierung wurde ohne nachgewiesen fehlende XZ-Fähigkeit übersprungen: " + diagnostic);
                TestAssert.That(compressionJournal.ReadPayload(oldPoint.Id) == originalCompressionPayload &&
                    File.ReadAllBytes(Path.Combine(oldPoint.Directory, "manifest.json")).AsSpan().SequenceEqual(originalCompressionManifest) &&
                    !File.Exists(Path.Combine(oldPoint.Directory, "payload.magnolie.tar.xz")) &&
                    Directory.GetDirectories(compressionRoot).All(path => !Path.GetFileName(path).StartsWith(".", StringComparison.Ordinal)),
                    "Fehlende XZ-Fähigkeit veränderte den Originalsnapshot oder hinterließ eine Rewrite-Stage.");
                TestAssert.That(compressionJournal.CompressOld() == (0, 0) &&
                    compressionJournal.Verify(oldPoint.Id).Hash == oldPoint.Hash,
                    "Wiederholter XZ-Rückfall veränderte den unkomprimierten Snapshot.");
            }
            else
            {
                TestAssert.That(compressed == (1, 0),
                    $"XZ-Snapshot-Ergebnis Changed={compressed.Changed}, Failed={compressed.Failed}, OriginalBytes={oldPoint.Size}. " +
                    (compressed == (1, 0) ? "" : DiagnoseXz(compressionRoot, oldPoint.Directory)));
                TestAssert.That(File.Exists(Path.Combine(oldPoint.Directory, "payload.magnolie.tar.xz")) &&
                    !File.Exists(Path.Combine(oldPoint.Directory, "payload.magnolie")), "XZ-Snapshot wurde nicht atomar auf den komprimierten Payload umgestellt.");
                try
                {
                    var readback = compressionJournal.ReadPayload(oldPoint.Id);
                    TestAssert.That(readback == originalCompressionPayload,
                        "XZ-Snapshot-Readback hat die ursprünglichen Payloadbytes verändert.");
                    TestAssert.That(GesamtarchivService.Read(readback).Daten["notizen"]!.AsArray().Count == 200,
                        "XZ-Snapshot-Readback verlor synthetische Notizen.");
                }
                catch (Exception error)
                {
                    throw new InvalidOperationException("XZ-Snapshot-Readback nach erfolgreicher Komprimierung fehlgeschlagen. " +
                        DiagnoseXz(compressionRoot, oldPoint.Directory), error);
                }
                var compressedPoint = compressionJournal.Verify(oldPoint.Id);
                TestAssert.That(compressedPoint.Id == oldPoint.Id && compressedPoint.CreatedUtc == oldPoint.CreatedUtc &&
                    compressedPoint.Reason == oldPoint.Reason && compressedPoint.Pinned == oldPoint.Pinned &&
                    compressedPoint.Encrypted == oldPoint.Encrypted,
                    "XZ-Komprimierung veränderte Identität, Zeit, Schutzstatus oder Herkunft des Snapshots.");
                var compressedPath = Path.Combine(oldPoint.Directory, "payload.magnolie.tar.xz");
                var compressedBytes = File.ReadAllBytes(compressedPath);
                TestAssert.That(compressionJournal.CompressOld() == (0, 0) &&
                    File.ReadAllBytes(compressedPath).AsSpan().SequenceEqual(compressedBytes),
                    "Ein bereits komprimierter XZ-Snapshot wurde bei Wiederholung neu geschrieben.");
                try
                {
                    var tampered = compressedBytes.ToArray(); tampered[^1] ^= 1;
                    File.WriteAllBytes(compressedPath, tampered);
                    TestAssert.Throws<InvalidDataException>(() => compressionJournal.Verify(oldPoint.Id),
                        "Ein manipulierter komprimierter Payload wurde trotz Manifest-Prüfsumme akzeptiert.");
                }
                finally { File.WriteAllBytes(compressedPath, compressedBytes); }
                TestAssert.That(compressionJournal.ReadPayload(oldPoint.Id) == originalCompressionPayload,
                    "Der wiederhergestellte synthetische XZ-Kontrollstand ist nicht mehr lesbar.");
            }
            TestAssert.That(RecoveryJournal.IsUnsupportedXz(1, "tar.exe: Unsupported compression option --xz\r\n") &&
                !RecoveryJournal.IsUnsupportedXz(0, "tar.exe: Unsupported compression option --xz") &&
                !RecoveryJournal.IsUnsupportedXz(1, "tar.exe: Permission denied") &&
                !RecoveryJournal.IsUnsupportedXz(1, "tar.exe: Unsupported compression option --xz\nadditional failure"),
                "Die XZ-Fähigkeitserkennung unterdrückt andere Werkzeugfehler.");
            foreach (var unavailable in new[] { true, false })
            {
                var fallbackRoot = Path.Combine(root, unavailable ? "xz-unavailable" : "xz-io-failure");
                var fallbackNow = new DateTimeOffset(2024, 1, 1, 10, 0, 0, TimeSpan.Zero);
                var calls = 0;
                var fallbackJournal = new RecoveryJournal(fallbackRoot, fallbackRoot + ".json", clock: () => fallbackNow,
                    runTar: (directory, arguments) =>
                    {
                        calls++;
                        // Even a partial failed output must never replace the original.
                        File.WriteAllText(arguments[1], "partial synthetic output");
                        if (unavailable) throw new RecoveryJournal.XzUnavailableException();
                        throw new IOException("controlled write failure");
                    });
                var point = fallbackJournal.Create(compressionData, SnapshotReason.Manual, "2.0.2");
                var payload = fallbackJournal.ReadPayload(point.Id);
                var fallbackManifest = File.ReadAllBytes(Path.Combine(point.Directory, "manifest.json"));
                fallbackNow = fallbackNow.AddDays(366);
                for (var attempt = 0; attempt < 2; attempt++)
                {
                    TestAssert.That(fallbackJournal.CompressOld() == (0, unavailable ? 0 : 1) &&
                        fallbackJournal.ReadPayload(point.Id) == payload && fallbackJournal.Verify(point.Id).Hash == point.Hash &&
                        File.ReadAllBytes(Path.Combine(point.Directory, "manifest.json")).AsSpan().SequenceEqual(fallbackManifest) &&
                        !File.Exists(Path.Combine(point.Directory, "payload.magnolie.tar.xz")) &&
                        Directory.GetDirectories(fallbackRoot).All(path => !Path.GetFileName(path).StartsWith(".", StringComparison.Ordinal)),
                        "Optionaler XZ-Rückfall oder echter Schreibfehler verlor den Originalstand/Fehlerstatus.");
                }
                TestAssert.That(calls == 2, "Eine fehlende XZ-Fähigkeit wurde dauerhaft statt laufbezogen gespeichert.");
            }
            using (var retentionCommand = BridgeDispatcherContract.Parse(
                "{\"cmd\":\"journal_aufbewahrung\",\"modus\":\"days\",\"maximum\":20,\"tage\":14}")) { }
            using (var legacyCountCommand = BridgeDispatcherContract.Parse(
                "{\"cmd\":\"journal_anzahl\",\"maximum\":20}")) { }
            File.WriteAllText(Path.Combine(root, "journal.json"), "{kaputt");
            File.WriteAllText(AtomicStore.BackupPath(Path.Combine(root, "journal.json")), "{auch-kaputt");
            var damagedSchedule = journal.Schedule();
            TestAssert.That(damagedSchedule.Interval == "off" && damagedSchedule.Status == "off" && damagedSchedule.Error.Length > 0,
                "Beschädigte Journal-Einstellungen aktivierten fail-open neue Snapshots.");
            try { journal.ReadPayload("../fremd"); throw new InvalidOperationException("Pfadtraversal wurde angenommen."); }
            catch (InvalidDataException) { }

            var encryption = new EncryptionService();
            _ = encryption.Enable("{}", "Rosenholz1896");
            var protectedPoint = journal.Create(new JsonObject { ["notizen"] = new JsonArray() }, SnapshotReason.PreRestore,
                "2.0.2", encryption.EncryptData);
            var protectedPayload = journal.ReadPayload(protectedPoint.Id);
            TestAssert.That(EncryptionService.IsEncrypted(protectedPayload) &&
                GesamtarchivService.Read(encryption.DecryptDataWithSession(protectedPayload)).Daten["notizen"] is JsonArray,
                "Geschützter Snapshot ist unverschlüsselt oder nicht mit der Sitzung lesbar.");
            var protectedCopies = journal.RewritePayloads((text, encrypted) => encrypted
                ? encryption.RewrapWithSession(text) : encryption.EncryptData(text));
            TestAssert.That(protectedCopies.Failed == 0 && journal.List().All(item => item.Encrypted),
                "Vorhandene Recovery-Payloads wurden beim Kennwortschutz nicht vollständig geschützt.");
            var plainCopies = journal.RewritePayloads((text, encrypted) => encrypted
                ? encryption.DecryptDataWithSession(text) : text);
            TestAssert.That(plainCopies.Failed == 0 && journal.List().All(item => !item.Encrypted),
                "Recovery-Payloads blieben nach Entfernen des Kennwortschutzes verschlüsselt.");

            var rewriteWrites = 0;
            var failingJournal = new RecoveryJournal(Path.Combine(root, "wiederherstellungsstaende"),
                Path.Combine(root, "journal.json"), new AtomicStore(stage =>
                {
                    if (stage == AtomicStore.WriteStage.TemporaryFlushed && ++rewriteWrites == 2)
                        throw new IOException("simulierter Fehler zwischen Payload und Manifest");
                }), () => now);
            var beforeFailedRewrite = failingJournal.ReadPayload(protectedPoint.Id);
            var failedRewrite = failingJournal.RewritePayloads((text, _) =>
                text == beforeFailedRewrite ? text + "veraendert" : text);
            TestAssert.That(failedRewrite.Failed == 1 && failingJournal.ReadPayload(protectedPoint.Id) == beforeFailedRewrite,
                "Ein Fehler zwischen Payload- und Manifest-Schreibvorgang verlor den gültigen Snapshot-Stand.");

            var interruptedDirectory = protectedPoint.Directory;
            var interruptedPrevious = Path.Combine(Path.GetDirectoryName(interruptedDirectory)!, $".{protectedPoint.Id}.rewrite-old");
            Directory.Move(interruptedDirectory, interruptedPrevious);
            TestAssert.That(failingJournal.List().Any(item => item.Id == protectedPoint.Id) && Directory.Exists(interruptedDirectory),
                "Ein Prozessabbruch während des Snapshot-Swaps stellte den alten gültigen Stand nicht wieder her.");

            var leasedPoint = journal.CreateRestorePoint(
                new JsonObject { ["notizen"] = new JsonArray(new JsonObject { ["id"] = "rollback" }) }, "2.0.2");
            journal.Prune(1024L * 1024 * 1024 - 1, 20L * 1024 * 1024 * 1024);
            TestAssert.That(journal.List().Any(item => item.Id == leasedPoint.Id && item.Pinned),
                "Der aktive Pre-Restore-Lease wurde bei weniger als 1 GiB freiem Speicher gelöscht.");

            var restartedJournal = new RecoveryJournal(Path.Combine(root, "wiederherstellungsstaende"),
                Path.Combine(root, "journal.json"), clock: () => now);
            restartedJournal.Prune(0, 20L * 1024 * 1024 * 1024);
            TestAssert.That(restartedJournal.List().Any(item => item.Id == leasedPoint.Id && item.Pinned),
                "Der Pre-Restore-Lease überlebte einen Neustart oder die Nullspeichergrenze nicht.");

            var leasedPayloadPath = Path.Combine(leasedPoint.Directory, "payload.magnolie");
            var leasedPayload = File.ReadAllText(leasedPayloadPath);
            File.AppendAllText(leasedPayloadPath, "manipuliert");
            TestAssert.That(restartedJournal.ReleaseAbandonedRestoreLeases() == 1 &&
                !File.Exists(Path.Combine(leasedPoint.Directory, ".restore-lease")),
                "Die Lease-Bereinigung hing von der Payload-Prüfung ab oder gab den Lease nicht frei.");
            try { restartedJournal.ReadPayload(leasedPoint.Id); throw new InvalidOperationException("Manipulierter Restore-Payload wurde angenommen."); }
            catch (InvalidDataException) { }
            File.WriteAllText(leasedPayloadPath, leasedPayload);
            TestAssert.That(restartedJournal.List().Any(item => item.Id == leasedPoint.Id && !item.Pinned),
                "Ein nach Daten-Recovery verwaister Restore-Lease wurde nicht sauber freigegeben.");
            restartedJournal.Prune(1024L * 1024 * 1024, 20L * 1024 * 1024 * 1024);
            TestAssert.That(restartedJournal.List().Any(item => item.Id == leasedPoint.Id),
                "Die 1-GiB-Grenze wurde fälschlich als Speichermangel behandelt.");
            restartedJournal.Prune(1024L * 1024 * 1024 - 1, 20L * 1024 * 1024 * 1024);
            TestAssert.That(restartedJournal.List().All(item => item.Id != leasedPoint.Id),
                "Der freigegebene Restore-Lease blieb unterhalb der Speichergrenze dauerhaft angeheftet.");

            var failedRestorePoint = restartedJournal.CreateRestorePoint(
                new JsonObject { ["notizen"] = new JsonArray(new JsonObject { ["id"] = "failed-restore" }) }, "2.0.2");
            try { throw new IOException("simulierter Restore-Fehler"); }
            catch (IOException) { }
            finally { restartedJournal.ReleaseRestoreLease(failedRestorePoint.Id); }
            restartedJournal.Prune(0, 20L * 1024 * 1024 * 1024);
            TestAssert.That(restartedJournal.List().All(item => item.Id != failedRestorePoint.Id),
                "Ein Restore-Fehler gab den Pre-Restore-Lease nicht sauber frei.");

            var restored = new JsonObject { ["syncEpoch"] = "old", ["geloescht"] = new JsonObject
                { ["kontakte"] = new JsonArray(new JsonObject { ["uid"] = "dead" }), ["termine"] = new JsonArray(),
                    ["aufgaben"] = new JsonArray(new JsonObject { ["uid"] = "dead-task" }) } };
            var newEpoch = RestoreSyncState.Prepare(restored, now);
            TestAssert.That(newEpoch != "old" && restored["syncNachRestore"]?["additiv"]?.GetValue<bool>() == true &&
                restored["geloescht"]?["kontakte"]?.AsArray().Count == 0 &&
                restored["geloescht"]?["aufgaben"]?.AsArray().Count == 0 &&
                restored["syncMetadaten"]?["quarantinedDeletes"]?["geloescht"]?["kontakte"]?.AsArray().Count == 1 &&
                restored["syncMetadaten"]?["quarantinedDeletes"]?["geloescht"]?["aufgaben"]?.AsArray().Count == 1,
                "Restore erneuert die Epoche oder quarantänisiert alte Tombstones nicht.");
            var crossPlatform = JsonNode.Parse(File.ReadAllText("tests/fixtures/recovery-deletions.json"))!.AsObject();
            foreach (var platform in new[] { "linux", "windows" })
            {
                var fixture = crossPlatform[platform]!.DeepClone().AsObject();
                RestoreSyncState.Prepare(fixture, now);
                foreach (var field in new[] { "geloescht", "tombstones", "baumKontaktGeloescht" })
                    TestAssert.That(JsonNode.DeepEquals(fixture["syncMetadaten"]!["quarantinedDeletes"]![field],
                        crossPlatform[platform]![field]), "Cross-platform deletion quarantine lost " + field);
                TestAssert.That(fixture["tombstones"]!.AsArray().Count == 0 && fixture["baumKontaktGeloescht"]!.AsArray().Count == 0,
                    "Archived deletion authority remains active.");
            }
            var liveCustom = new JsonObject { ["personalSync"] = new JsonObject {
                ["actor_id"] = "live-actor", ["custom_revision"] = 100,
                ["custom_entities"] = new JsonObject { ["retained"] = new JsonObject { ["item_id"] = "removed-item", ["hash"] = "prior" } } } };
            foreach (var archive in new[] { new JsonObject(), new JsonObject { ["personalSync"] = new JsonObject {
                ["actor_id"] = "archive-actor", ["custom_revision"] = 10, ["custom_auto_hash"] = "old-proof" } } })
            {
                RestoreSyncState.Prepare(archive, now, liveCustom);
                TestAssert.That(archive["personalSync"]?["actor_id"]?.GetValue<string>() == "live-actor" &&
                    archive["personalSync"]?["custom_revision"]?.GetValue<int>() == 100 &&
                    JsonNode.DeepEquals(archive["personalSync"]?["custom_entities"], liveCustom["personalSync"]?["custom_entities"]) &&
                    archive["personalSync"]?["custom_auto_hash"] is null, "Restore imported archive protocol authority or lost deletion baseline.");
            }
        }
        finally { try { Directory.Delete(root, true); } catch { } }
    }

    private static string DiagnoseXz(string root, string originalDirectory)
    {
        // Failure-only diagnostic of the same system tool/arguments on generated
        // fixture data. Never replace the required compression/readback assertions.
        var temporary = Path.Combine(root, "xz-diagnostic-" + Guid.NewGuid().ToString("N"));
        Directory.CreateDirectory(temporary);
        try
        {
            var tool = OperatingSystem.IsWindows() ? Path.Combine(Environment.SystemDirectory, "tar.exe") : "/usr/bin/tar";
            (int Exit, byte[] Output, string Error) Run(params string[] arguments)
            {
                var start = new System.Diagnostics.ProcessStartInfo(tool) { WorkingDirectory = temporary,
                    UseShellExecute = false, RedirectStandardOutput = true, RedirectStandardError = true, CreateNoWindow = true };
                foreach (var argument in arguments) start.ArgumentList.Add(argument);
                using var process = System.Diagnostics.Process.Start(start) ?? throw new IOException("Diagnostic tar start failed.");
                using var output = new MemoryStream();
                var copy = process.StandardOutput.BaseStream.CopyToAsync(output);
                var error = process.StandardError.ReadToEndAsync();
                if (!process.WaitForExit(15_000))
                {
                    process.Kill(entireProcessTree: true); process.WaitForExit();
                    copy.GetAwaiter().GetResult(); _ = error.GetAwaiter().GetResult();
                    throw new TimeoutException("Owned diagnostic tar exceeded 15 seconds.");
                }
                copy.GetAwaiter().GetResult();
                return (process.ExitCode, output.ToArray(), error.GetAwaiter().GetResult().Trim());
            }
            var version = Run("--version");
            var original = Path.Combine(originalDirectory, "payload.magnolie");
            var payload = Path.Combine(temporary, "payload.magnolie");
            // A successful journal rewrite has already removed the original;
            // use another bounded, explicitly synthetic payload in that case.
            if (File.Exists(original)) File.Copy(original, payload);
            else File.WriteAllText(payload, new string('M', 40_000));
            var archive = Path.Combine(temporary, "payload.magnolie.tar.xz");
            var create = Run("-cJf", archive, "-C", temporary, "--", "payload.magnolie");
            var detail = $"Tool={tool}; VersionExit={version.Exit}; Version={System.Text.Encoding.UTF8.GetString(version.Output).Trim()}; " +
                $"CreateExit={create.Exit}; CreateError={create.Error}; OriginalProbeBytes={new FileInfo(payload).Length}; " +
                $"ArchiveBytes={(File.Exists(archive) ? new FileInfo(archive).Length : -1)}";
            if (create.Exit == 0)
            {
                var extract = Run("-xJOf", archive, "--", "payload.magnolie");
                detail += $"; ExtractExit={extract.Exit}; ExtractError={extract.Error}; ReadbackEqual={File.ReadAllBytes(payload).AsSpan().SequenceEqual(extract.Output)}";
            }
            return detail;
        }
        catch (Exception error) { return $"XZ diagnostic failed: {error.GetType().Name}: {error.Message}"; }
        finally { if (Directory.Exists(temporary)) Directory.Delete(temporary, true); }
    }

    private static void TestExactContactMerge(string root)
    {
        foreach (var mode in new[] { "weekly", "daily", "interval", "startup", "change" })
        {
            var now = new DateTimeOffset(2026, 12, 20, 8, 0, 0, TimeSpan.Zero);
            var journal = new RecoveryJournal(Path.Combine(root, "merge-" + mode),
                Path.Combine(root, "merge-" + mode + ".json"), clock: () => now);
            var data = new JsonObject
            {
                ["version"] = 6,
                ["kontakte"] = new JsonArray(new JsonObject { ["id"] = "before" }),
                ["einstellungen"] = new JsonObject { ["allgemein"] = new JsonObject
                { ["wiederherstellungsmodus"] = mode, ["wiederherstellungsminuten"] = 30 } }
            };
            var older = journal.Create(data, SnapshotReason.PreChange, "2.0.34");
            now = now.AddMinutes(1);
            // Settings-only change must not be discarded by ordinary deduplication.
            data["einstellungen"]!["mergeTestPreference"] = "current";
            var before = NativeBookJson.Hash(data);
            var point = journal.Create(data, SnapshotReason.PreContactMerge, "2.0.34");
            TestAssert.That(point.Id != older.Id && point.Reason == "pre-contact-merge" && !point.Encrypted,
                "Contact merge reused a non-exact earlier snapshot: " + mode);
            TestAssert.That(NativeBookJson.Same(GesamtarchivService.ReadOriginalBook(
                journal.ReadPayload(point.Id), requireExactBook: true).Daten, data), "Contact merge lost original book: " + mode);
            now = now.AddMinutes(1);
            TestAssert.That(journal.Create(data, SnapshotReason.PreContactMerge, "2.0.34").Id == point.Id,
                "Identical exact merge snapshot was not reused: " + mode);

            var encryption = new EncryptionService();
            _ = encryption.Enable("{}", "Synthetic-merge-test-1896");
            now = now.AddMinutes(1);
            var protectedPoint = journal.Create(data, SnapshotReason.PreContactMerge, "2.0.34",
                encryption.EncryptData, unprotect: encryption.DecryptDataWithSession);
            TestAssert.That(protectedPoint.Id != point.Id && protectedPoint.Encrypted &&
                EncryptionService.IsEncrypted(journal.ReadPayload(protectedPoint.Id)), "Merge snapshot reused plaintext: " + mode);
            TestAssert.That(NativeBookJson.Same(GesamtarchivService.ReadOriginalBook(
                encryption.DecryptDataWithSession(journal.ReadPayload(protectedPoint.Id)), requireExactBook: true).Daten, data),
                "Protected merge snapshot lost original book: " + mode);
            now = now.AddMinutes(1);
            TestAssert.That(journal.Create(data, SnapshotReason.PreContactMerge, "2.0.34",
                encryption.EncryptData, unprotect: encryption.DecryptDataWithSession).Id == protectedPoint.Id,
                "Identical encrypted merge snapshot was not reused: " + mode);
            now = now.AddMinutes(1);
            var plainAgain = journal.Create(data, SnapshotReason.PreContactMerge, "2.0.34");
            TestAssert.That(plainAgain.Id != protectedPoint.Id && !plainAgain.Encrypted &&
                NativeBookJson.Same(GesamtarchivService.ReadOriginalBook(journal.ReadPayload(plainAgain.Id),
                    requireExactBook: true).Daten, data), "Merge snapshot reused encrypted data: " + mode);
            TestAssert.That(NativeBookJson.Hash(data) == before, "Snapshot mutated the original book: " + mode);
        }

        // A callback that returns a valid encrypted but different exact archive
        // must never be treated as coverage of the proposed merge.
        var bad = new RecoveryJournal(Path.Combine(root, "merge-wrong-payload"), Path.Combine(root, "merge-wrong-payload.json"));
        var actual = new JsonObject { ["version"] = 6, ["kontakte"] = new JsonArray(new JsonObject { ["id"] = "actual" }) };
        var other = new JsonObject { ["version"] = 6, ["kontakte"] = new JsonArray(new JsonObject { ["id"] = "other" }) };
        var crypto = new EncryptionService();
        _ = crypto.Enable("{}", "Synthetic-merge-test-1896");
        try
        {
            bad.Create(actual, SnapshotReason.PreContactMerge, "2.0.34",
                _ => crypto.EncryptData(GesamtarchivService.CreateExactBook(other, "windows", "2.0.34")),
                unprotect: crypto.DecryptDataWithSession);
            throw new Exception("Different authenticated archive was accepted for merge.");
        }
        catch (InvalidDataException error) when (error.Message == "contact_merge_exact_protection_required") { }
    }

    private static void TestUnchangedContents(string root)
    {
        var now = new DateTimeOffset(2026, 10, 11, 12, 0, 0, TimeSpan.Zero);
        var journal = new RecoveryJournal(Path.Combine(root, "content-only"), Path.Combine(root, "content-only-settings.json"), clock: () => now);
        var original = JsonNode.Parse("{\"notizen\":[{\"id\":\"a\",\"titel\":\"A\",\"text\":\"Keep A\"},{\"id\":\"b\",\"titel\":\"B\",\"text\":\"Keep B\"}],\"kontakte\":[{\"id\":\"c\",\"vorname\":\"Same\"}]}")!.AsObject();
        original["einstellungen"] = new JsonObject { ["allgemein"] = new JsonObject { ["wiederherstellungsmodus"] = "change" } };
        var first = journal.Create(original, SnapshotReason.PreSync, "2.0.27");
        var metadata = original.DeepClone().AsObject();
        metadata["notizen"] = new JsonArray(metadata["notizen"]!.AsArray().Reverse().Select(item => item!.DeepClone()).ToArray());
        metadata["notizen"]![0]!["geaendert"] = 456;
        metadata["kontakte"]![0]!["kdeImportStaende"] = new JsonObject { ["revision"] = 123 };
        metadata["personalSync"] = new JsonObject { ["revision"] = 123 };
        metadata["einstellungen"] = new JsonObject { ["view"] = "changed preference",
            ["allgemein"] = new JsonObject { ["wiederherstellungsmodus"] = "change" } };
        now = now.AddDays(60);
        foreach (var reason in new[] { SnapshotReason.Periodic, SnapshotReason.Startup, SnapshotReason.PreContact, SnapshotReason.Manual, SnapshotReason.PreRestore })
            TestAssert.That(journal.Create(metadata, reason, "2.0.27").Id == first.Id, "Unchanged contents created a point: " + reason);
        TestAssert.That(journal.List().Count == 1 && journal.Verify(first.Id).Pinned, "Manual reuse did not protect the existing point");
        metadata["notizen"]![0]!["text"] = "Real content change";
        var second = journal.Create(metadata, SnapshotReason.PreChange, "2.0.27");
        TestAssert.That(second.Id != first.Id && journal.List().Count == 2, "Actual content change was suppressed");
        now = now.AddMinutes(1);
        var third = journal.Create(original, SnapshotReason.PreChange, "2.0.27");
        TestAssert.That(third.Id != first.Id && third.Id != second.Id && journal.List().Count == 3,
            "Returning to older contents reused a historical rather than the latest point");
        var encryption = new EncryptionService();
        _ = encryption.Enable("{}", "Rosenholz1896");
        var encrypted = new RecoveryJournal(Path.Combine(root, "content-encrypted"), Path.Combine(root, "content-encrypted-settings.json"), clock: () => now);
        var protectedPoint = encrypted.Create(original, SnapshotReason.PreSync, "2.0.27", encryption.EncryptData);
        var changedMetadata = original.DeepClone().AsObject(); changedMetadata["personalSync"] = new JsonObject { ["revision"] = 99 };
        now = now.AddDays(1);
        TestAssert.That(encrypted.Create(changedMetadata, SnapshotReason.Startup, "2.0.27", encryption.EncryptData,
            unprotect: encryption.DecryptDataWithSession).Id == protectedPoint.Id && encrypted.List().Count == 1,
            "Encrypted unchanged contents created another point");
    }

    private static async Task TestLoadedOutboxQuarantine(string root)
    {
        var paths = new WindowsPaths(Path.Combine(root, "loaded-tree"));
        var storage = new MagnolienbaumStore(paths); var state = storage.LoadOrCreate();
        state["partner"] = new JsonArray(new JsonObject { ["kennung"] = "peer", ["name"] = "Peer", ["bestaetigt"] = true,
            ["oeffentlich"] = Convert.ToBase64String(MagnolienbaumCrypto.GenerateX25519().Public),
            ["adresse"] = "192.0.2.1", ["port"] = 8737, ["protokoll"] = "baum-1" });
        storage.SaveState(state);
        storage.SaveOutbox(new JsonArray(new JsonObject { ["id"] = "before-restore", ["transportId"] = Convert.ToBase64String(new byte[16]),
            ["an"] = "peer", ["art"] = "notiz", ["inhalt"] = new JsonObject { ["art"] = "notiz", ["text"] = "OLD" },
            ["versuche"] = 0, ["angelegt"] = DateTime.Now.ToString("yyyy-MM-dd HH:mm:ss"), ["zuletzt"] = "" }));
        using var coordinator = new MagnolienbaumCoordinator(paths, (_, _) => Task.CompletedTask);
        using var handler = new WaitingOutboxHandler();
        var flags = System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance;
        var clientField = typeof(MagnolienbaumCoordinator).GetField("client", flags)!;
        ((HttpClient)clientField.GetValue(coordinator)!).Dispose(); clientField.SetValue(coordinator, new HttpClient(handler));
        var maintain = typeof(MagnolienbaumCoordinator).GetMethod("MaintainOutboxAsync", flags)!;
        var inFlight = (Task)maintain.Invoke(coordinator, [1, CancellationToken.None])!;
        await handler.Started.Task.WaitAsync(TimeSpan.FromSeconds(5));
        var quarantine = await coordinator.QuarantineOutboxAsync().WaitAsync(TimeSpan.FromSeconds(5));
        await TestAssert.ThrowsAsync<OperationCanceledException>(() => inFlight, "Restore did not cancel the old in-flight delivery.");
        TestAssert.That(quarantine is not null && File.Exists(quarantine) && JsonNode.Parse(File.ReadAllText(quarantine))!.AsArray().Count == 1 &&
            new MagnolienbaumStore(paths).LoadOutbox().Count == 0, "Restore did not durably quarantine the loaded queue.");
        await (Task)maintain.Invoke(coordinator, [1, CancellationToken.None])!;
        TestAssert.That(handler.Calls == 1 && !File.Exists(paths.BaumOutbox), "Quarantined memory state sent or recreated the old live queue.");
        var dispatcher = File.ReadAllText("BridgeDispatcher.cs");
        foreach (var method in new[] { "RestoreBackupAsync", "ImportGesamtarchivAsync", "RestoreSnapshotAsync" })
        {
            var start = dispatcher.IndexOf("private async Task " + method, StringComparison.Ordinal);
            var end = dispatcher.IndexOf("\n    private ", start + 1, StringComparison.Ordinal);
            var body = dispatcher[start..end];
            var quarantineAt = body.IndexOf("await baum.QuarantineOutboxAsync();", StringComparison.Ordinal);
            var writeAt = body.IndexOf("CommitRestoredProfile(", StringComparison.Ordinal);
            TestAssert.That(quarantineAt >= 0 && writeAt > quarantineAt, "Restore replaced data before quiescing and quarantining the live outbox.");
        }
        var commitStart = dispatcher.IndexOf("private string CommitRestoredProfile(", StringComparison.Ordinal);
        var commitEnd = dispatcher.IndexOf("\n    private ", commitStart + 1, StringComparison.Ordinal);
        var commit = dispatcher[commitStart..commitEnd];
        var intentAt = commit.IndexOf("telefon.PrepareRestoreCommit(", StringComparison.Ordinal);
        TestAssert.That(intentAt >= 0 && intentAt < commit.IndexOf("store.WriteRecoverableJson(paths.Data,", StringComparison.Ordinal),
            "Profile replacement lost its durable restore intent.");
    }

    private sealed class WaitingOutboxHandler : HttpMessageHandler
    {
        internal readonly TaskCompletionSource<bool> Started = new(TaskCreationOptions.RunContinuationsAsynchronously);
        internal int Calls;
        protected override async Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken)
        {
            Calls++; Started.TrySetResult(true);
            await Task.Delay(Timeout.InfiniteTimeSpan, cancellationToken);
            throw new InvalidOperationException("Old delivery unexpectedly completed.");
        }
    }
}
