"""CI-only #194: extend the existing generated SaveAsync host with exact snapshot methods."""
from pathlib import Path
import hashlib
root = Path("magnolie-organizer-windows")
src = (root / "BridgeDispatcher.cs").read_text(encoding="utf-8")
def section(start, end):
    assert src.count(start) == 1 and src.count(end) == 1
    a = src.index(start)
    b = src.index(end, a)
    result = src[a:b]
    print(start.strip(), hashlib.sha256(result.encode()).hexdigest())
    return result
snapshot = section("    private SnapshotInfo CreateSnapshot(SnapshotReason reason)", "    private SnapshotInfo CreateRestorePoint()")
mutation = section("    private async Task CreateMutationSnapshotAsync(JsonElement message)", "    private async Task PreviewSnapshotAsync(")
host_path = root / "tests/PersonalActorNativeSaveHost.cs"
host = host_path.read_text(encoding="utf-8")
stub = "    private void CreateSnapshot(SnapshotReason reason) => Snapshots++;"
assert host.count(stub) == 1
host_path.write_text(host.replace(stub, """    private void CreateSnapshot(SnapshotReason reason)
    {
        if (mergeProbeJournal is not null) _ = CreateMergeProbeSnapshot(reason);
        Snapshots++;
    }"""), encoding="utf-8")
probe = r'''
using System.Text.Json;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows.Tests;
internal sealed partial class PersonalActorNativeSaveHost
{
    private RecoveryJournal? mergeProbeJournal;
    private RecoveryJournal recovery => mergeProbeJournal ?? throw new InvalidOperationException("Probe journal not attached");
    private string AppVersion => "2.0.34"; // archive metadata only; no product assembly loaded
'''
probe += snapshot.replace("private SnapshotInfo CreateSnapshot(", "private SnapshotInfo CreateMergeProbeSnapshot(")
probe += mutation
probe += r'''
    internal static async Task VerifyMergeSnapshotAndSaveAckAsync()
    {
        foreach (var encrypted in new[] { false, true })
        foreach (var mode in new[] { "success", "locked", "archive-failure", "invalid-reason", "stale-epoch" })
        {
            var root = Path.Combine(Path.GetTempPath(), "magnolie-194-merge-wire-" + Guid.NewGuid().ToString("N"));
            try
            {
                var before = JsonNode.Parse("""{"version":6,"syncEpoch":"merge-probe","kontakte":[{"id":"a","vorname":"Alex"},{"id":"b","vorname":"Alex"}],"aufgaben":[{"id":"t","kontaktId":"b"}],"notizen":[{"id":"n","text":"Keep"}],"einstellungen":{"allgemein":{"wiederherstellungsmodus":"weekly","mergeMarker":"current"}},"unknown":{"value":0.125}}""")!.AsObject();
                var host = new PersonalActorNativeSaveHost(Path.Combine(root, "book"), before.ToJsonString());
                if (!encrypted)
                    TestAssert.That((await host.SavePlainForExactProtectionAsync(before))["ok"]!.GetValue<bool>(), "Plain setup save failed");
                var originalBytes = File.ReadAllBytes(host.DataPath);
                var originalText = host.CurrentNativeText!;
                var journalRoot = Path.Combine(root, "journal");
                var now = new DateTimeOffset(2026, 12, 20, 12, 0, 0, TimeSpan.Zero);
                host.mergeProbeJournal = new RecoveryJournal(journalRoot, Path.Combine(root, "settings.json"), clock: () => now);
                var old = before.DeepClone().AsObject();
                old["einstellungen"]!["allgemein"]!["mergeMarker"] = "older";
                Func<string,string>? protect = encrypted ? host.encryption.EncryptData : null;
                string Unprotect(string payload) => EncryptionService.IsEncrypted(payload) ? host.encryption.DecryptDataWithSession(payload) : payload;
                var oldPoint = host.recovery.Create(old, SnapshotReason.PreChange, "2.0.34", protect, unprotect: Unprotect);
                now = now.AddMinutes(1);
                if (mode == "archive-failure")
                {
                    Directory.Delete(journalRoot, recursive: true);
                    File.WriteAllText(journalRoot, "synthetic path collision");
                }
                if (mode == "locked") host.currentPlainTextAvailable = false;
                using var msg = BridgeDispatcherContract.Parse(new JsonObject {
                    ["cmd"] = "mutations_snapshot", ["token"] = "merge-token",
                    ["reason"] = mode == "invalid-reason" ? "invalid" : "pre-contact-merge"
                }.ToJsonString());
                await host.CreateMutationSnapshotAsync(msg.RootElement);
                var snapshotReply = host.Responses.Last();
                TestAssert.That(snapshotReply.Callback == "App.mutationsSnapshot" &&
                    snapshotReply.Value["token"]!.GetValue<string>() == "merge-token", "Snapshot reply lost correlation");
                TestAssert.That(originalBytes.AsSpan().SequenceEqual(File.ReadAllBytes(host.DataPath)), "Snapshot changed primary");
                var expected = mode is "success" or "stale-epoch";
                TestAssert.That(snapshotReply.Value["ok"]!.GetValue<bool>() == expected, "Unexpected snapshot result: " + mode);
                if (expected)
                {
                    var merge = host.recovery.List().Single(x => x.Reason == "pre-contact-merge");
                    TestAssert.That(merge.Id != oldPoint.Id && merge.Encrypted == encrypted &&
                        NativeBookJson.Same(GesamtarchivService.ReadOriginalBook(Unprotect(host.recovery.ReadPayload(merge.Id)),
                            requireExactBook: true).Daten, before), "Snapshot reused older/mismatched book");
                    var candidate = before.DeepClone().AsObject();
                    candidate["kontakte"]!.AsArray().RemoveAt(1);
                    candidate["aufgaben"]![0]!["kontaktId"] = "a";
                    if (mode == "stale-epoch") candidate["syncEpoch"] = "old-epoch";
                    var text = candidate.ToJsonString();
                    var reply = await host.SaveBridgeEnvelopeAsync(new JsonObject { ["cmd"]="speichern", ["id"]=73, ["text"]=text });
                    TestAssert.That(reply["id"]!.GetValue<int>() == 73 &&
                        reply["ok"]!.GetValue<bool>() == (mode == "success"), "SaveACK id/epoch wrong");
                    if (mode == "success")
                    {
                        var stored = File.ReadAllText(host.DataPath);
                        TestAssert.That(Unprotect(stored) == text && reply["standSha256"]!.GetValue<string>() ==
                            BaumSyncSnapshot.Hash(text) && reply["committed"]!.GetValue<bool>(), "SaveACK does not match primary");
                        TestAssert.That(NativeBookJson.Same(GesamtarchivService.ReadOriginalBook(
                            Unprotect(host.recovery.ReadPayload(merge.Id)), requireExactBook: true).Daten, before),
                            "Original lost after successful merge save");
                    }
                    else TestAssert.That(originalBytes.AsSpan().SequenceEqual(File.ReadAllBytes(host.DataPath)) &&
                        host.CurrentNativeText == originalText, "Rejected epoch changed primary");
                }
                else if (mode != "archive-failure")
                    TestAssert.That(!host.recovery.List().Any(x => x.Reason == "pre-contact-merge"), "Rejected snapshot left a positive archive");
                var gateReleased = MutationGate.Global.Wait(0);
                if (gateReleased) MutationGate.Global.Release();
                TestAssert.That(gateReleased, "Mutation gate not released");
                Console.WriteLine($"PASS #194 Windows mutation snapshot/save host encrypted={encrypted} mode={mode}");
                host.encryption.Clear();
            }
            finally { if (Directory.Exists(root)) Directory.Delete(root, recursive: true); }
        }
        Console.WriteLine("#194 Windows native snapshot/SaveACK host: 10/10 cases");
    }
}
'''
(root / "tests/Review194MergeSnapshotProbe.cs").write_text(probe, encoding="utf-8")
program_path = root / "tests/Program.cs"
program = program_path.read_text(encoding="utf-8")
anchor = 'using MagnolieOrganizer.Windows.Tests;\n'
assert program.count(anchor) == 1
program_path.write_text(program.replace(anchor, anchor + '''
if (args.Length == 1 && args[0] == "--review-194-merge-snapshot-saveack")
{
    await PersonalActorNativeSaveHost.VerifyMergeSnapshotAndSaveAckAsync();
    return 0;
}
'''), encoding="utf-8")
