// Reuse the encrypted duplex fixture without opening a device or camera.
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class DecisionAckTests
{
    internal static async Task RunAsync()
    {
        foreach (var scenario in new[] { "accepted", "duplicate", "rejected", "temporary", "stale", "repaired", "unknown", "changed", "local-off", "remote-off",
            "reader-epoch", "restart-off", "wait-ok", "wait-local", "wait-remote", "wait-peer", "wait-reader",
            "wait-purge", "tray-local", "tray-peer" })
        {
            TelefonPeer? delivered = null;
            using var f = new PhoneCameraParentTests.Fixture(filePairingEpoch: new string('a', 64),
                receive: (store, origin, frame) => {
                    delivered = origin;
                    var at = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
                    var domain = new PersonalSyncStore(store);
                    var pending = domain.StageDecisionIntent(origin.Id, frame, "wifi", at, origin);
                    TestAssert.That(store.ProposalPeer(pending, at)?.DecisionEpoch == origin.DecisionEpoch &&
                        domain.CommitDecisionIntent(origin.Id, pending.PendingMessageId, pending.CommitToken, "applied", at),
                        "Reader lost the admitted proposal");
                    return Task.FromResult<TelefonAck?>(new TelefonAck(pending.PendingMessageId, "accepted", "none"));
                });
            f.Peer.Grants["personal_tasks_sync"] = true;
            f.Peer.Grants["personal_deletions_sync"] = true;
            f.Store.SavePeers([f.Peer]);
            f.Store.SetPersonalSyncMode(f.Peer.Id,true,false);
            var admitted=f.Store.AdmitDecisionSession(f.Peer)!;
            f.Connection.DecisionSession=admitted;
            var now = DateTimeOffset.UtcNow.ToUnixTimeMilliseconds();
            string Id() => Guid.NewGuid().ToString("D");
            string run = Id(), proposal = Id(), decision = Id();
            var clock = new JsonArray(new JsonObject { ["actor_id"] = Id(), ["counter"] = 1 });
            new PersonalSyncStore(f.Store).RememberRun(f.Peer.Id, new JsonObject {
                ["format"] = 1, ["run_id"] = run, ["trigger"] = "manual", ["modules"] = new JsonArray("tasks") }, now);
            var proposals = new JsonObject {
                ["format"] = 1, ["run_id"] = run, ["proposal_batch_id"] = Id(), ["sequence"] = 0, ["last"] = true,
                ["proposals"] = new JsonArray(new JsonObject { ["proposal_id"] = proposal, ["kind"] = "task", ["id"] = "x",
                    ["parent_id"] = "", ["label"] = "Test", ["clock"] = clock.DeepClone(),
                    ["prior_hash"] = new string('b', 64), ["deleted_ms"] = now }) };
            string source = Id();
            var incoming = new JsonObject { ["type"]="message", ["v"]=1, ["kind"]="personal_sync.deletion_proposals",
                ["message_id"]=source, ["created_ms"]=now, ["expires_ms"]=now+60000, ["body"]=proposals };
            if (scenario == "reader-epoch")
            {
                f.Connection.CurrentConnectionReader = c => ReferenceEquals(c, f.Connection);
                var loop = f.Connection.RunAsync();
                await f.Send(incoming, 0);
                var response = await f.Read(0);
                await f.Send(new JsonObject { ["type"]="close", ["reason"]="normal" }, 1);
                await loop;
                TestAssert.That(f.Peer.DecisionEpoch is null && admitted.DecisionEpoch is { Length: 64 } &&
                    delivered?.DecisionEpoch == admitted.DecisionEpoch && f.Store.LoadPeers().Single().DecisionEpoch == admitted.DecisionEpoch &&
                    f.LegacyReceives == 1 && response["message_id"]?.GetValue<string>() == source &&
                    response["status"]?.GetValue<string>() == "accepted", scenario);
                continue;
            }
            var staged=f.Store.CommitIncoming(admitted.Id,incoming,now,(_,_)=>null,
                deferAcceptance:true,reauthorizeDuplicates:true,proposalOrigin:admitted);
            TestAssert.That(staged.Process, "No stage: "+staged.Status+" / "+staged.Error);
            var sync=new PersonalSyncStore(f.Store);
            var intent=sync.DecisionIntents(now).Single();
            TestAssert.That(f.Store.ProposalPeer(intent,now)?.DecisionEpoch==admitted.DecisionEpoch,"Intent lost");
            var binding = new JsonObject { ["epoch"]=admitted.DecisionEpoch, ["source"]=source,
                ["peer_key"]=Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(admitted.PublicKey)).ToLowerInvariant(),
                ["target"]=new JsonObject {["proposal_id"]=proposal,["id"]="x",["parent_id"]="",
                    ["kind"]="task",["prior_hash"]=new string('b',64)} };
            var body = new JsonObject { ["format"] = 1, ["run_id"] = run, ["decision_id"] = decision,
                ["decisions"] = new JsonArray(new JsonObject { ["proposal_id"] = proposal,
                    ["decision"] = "restore", ["expected_clock"] = clock.DeepClone() }) };
            string Enqueue(JsonObject value) => f.Store.EnqueueDecision(admitted.Id,body,now,"any",value);
            TestAssert.Throws<InvalidOperationException>(()=>Enqueue(binding),"Before commit");
            TestAssert.That(sync.CommitDecisionIntent(admitted.Id,source,intent.CommitToken,"applied",now),"commit");
            var wrong=binding.DeepClone().AsObject(); wrong["source"]=Id();
            TestAssert.Throws<InvalidOperationException>(()=>Enqueue(wrong),"Wrong source");
            wrong=binding.DeepClone().AsObject(); wrong["target"]!["id"]="other";
            TestAssert.Throws<InvalidOperationException>(()=>Enqueue(wrong),"Wrong target");
            var mid = Enqueue(binding);
            TestAssert.That(mid==Enqueue(binding),"Duplicate decision");
            var receipts = new List<string>();
            var active = true;
            f.Connection.CurrentConnectionReader = source => active && ReferenceEquals(source, f.Connection);
            f.Connection.DecisionAccepted = (id, value) => {
                TestAssert.That(id == mid && JsonNode.DeepEquals(body, value), "Falsche Entscheidung.");
                receipts.Add(id); return Task.CompletedTask;
            };
            var ack = new JsonObject { ["type"] = "ack", ["message_id"] = mid, ["status"] = "accepted", ["error"] = "none" };
            await f.Connection.HandlePlainAsync(ack);
            TestAssert.That(receipts.Count == 0 && f.Store.OutboxMessage(f.Peer.Id, mid) is not null, "Ungesendete Entscheidung.");
            if (scenario == "restart-off")
            {
                f.Store.SetLocalGrant("personal_tasks_sync", false);
                var reopened = new TelefonStore(f.Paths, new byte[32]);
                var held = reopened.OutboxMessage(admitted.Id, mid)!;
                TestAssert.That(!reopened.DecisionReady(admitted, held, now) && reopened.ProposalPeer(intent, now) is null, scenario);
                TestAssert.Throws<InvalidOperationException>(() => reopened.EnqueueDecision(admitted.Id, body, now, "any", binding), scenario);
                using var next = new PhoneCameraParentTests.Fixture(previous: f);
                next.Connection.DecisionSession = next.Store.AdmitDecisionSession(next.Store.LoadPeers().Single());
                next.Connection.CurrentConnectionReader = c => ReferenceEquals(c, next.Connection);
                next.Connection.DecisionAccepted = f.Connection.DecisionAccepted;
                await CheckBlocked(next, held);
                continue;
            }
            async Task CheckBlocked(PhoneCameraParentTests.Fixture target, JsonObject? expected)
            {
                var loop = target.Connection.RunAsync();
                await target.Send(ack, 0);
                var ping = Id();
                await target.Send(new JsonObject { ["type"]="ping", ["ping_id"]=ping,
                    ["sent_ms"]=DateTimeOffset.UtcNow.ToUnixTimeMilliseconds() }, 1);
                var first = await target.Read(0);
                await target.Send(new JsonObject { ["type"]="close", ["reason"]="normal" }, 2);
                await loop;
                TestAssert.That(first["type"]?.GetValue<string>() == "pong" && first["ping_id"]?.GetValue<string>() == ping &&
                    receipts.Count == 0 && JsonNode.DeepEquals(expected, target.Store.OutboxMessage(admitted.Id, mid)), scenario);
            }
            if (scenario.StartsWith("wait-", StringComparison.Ordinal) || scenario.StartsWith("tray-", StringComparison.Ordinal))
            {
                var before = f.Store.OutboxMessage(admitted.Id, mid)!;
                var entered = false;
                f.Connection.CurrentConnectionReader = c => { entered = true; return active && ReferenceEquals(c, f.Connection); };
                var tray = new NativeSyncActivity();
                f.Connection.TraySyncActivity = tray;
                var observed = false;
                void Revoke()
                {
                    if (scenario is "wait-peer" or "tray-peer")
                        f.Store.SavePeers([admitted with { DecisionEpoch = Id().Replace("-", "") + Id().Replace("-", "") }]);
                    if (scenario is "wait-local" or "tray-local") f.Store.SetLocalGrant("personal_deletions_sync", false);
                    if (scenario == "wait-reader") active = false;
                    if (scenario == "wait-purge") sync.PurgeDeletionProtocol(admitted.Id);
                    if (scenario == "wait-remote")
                    {
                        var current = f.Store.LoadPeers().Single();
                        current.Grants["personal_tasks_sync"] = false;
                        f.Store.SavePeers([current]);
                    }
                }
                var late = scenario.StartsWith("tray-", StringComparison.Ordinal);
                tray.Changed += () => {
                    if (!tray.Active || observed) return;
                    if (late) Revoke();
                    observed = true;
                };
                await f.Writer.WaitAsync();
                Task pump;
                try
                {
                    pump = f.Connection.PumpOutboxNowAsync();
                    TestAssert.That(entered && !pump.IsCompleted && !observed && !f.HasUnexpectedFrame, scenario);
                    if (!late) Revoke();
                }
                finally { f.Writer.Release(); }
                await pump;
                TestAssert.That(!tray.Active && observed == (late || scenario == "wait-ok"), scenario);
                if (scenario != "wait-ok")
                {
                    await CheckBlocked(f, scenario == "wait-purge" ? null : before);
                    continue;
                }
            }
            var reader = f.Connection.RunAsync();
            var sent = await f.Read(0);
            TestAssert.That(JsonNode.DeepEquals(sent, f.Store.OutboxMessage(f.Peer.Id, mid)), "Anderer Frame.");
            if (scenario == "stale") active = false;
            if (scenario == "repaired") f.Store.SavePeers([admitted with { DecisionEpoch = new string('c', 64) }]);
            if (scenario == "local-off") f.Store.SetLocalGrant("personal_deletions_sync", false);
            if (scenario == "remote-off") {
                var other=f.Store.LoadPeers().Single(); other.Grants["personal_tasks_sync"]=false;
                f.Store.SavePeers([other]);
            }
            if (scenario == "unknown") ack["message_id"] = Id();
            if (scenario == "duplicate") ack["status"] = "duplicate";
            if (scenario is "temporary" or "rejected")
            {
                ack["status"] = "rejected";
                ack["error"] = scenario == "temporary" ? "temporary_failure" : "permanent_failure";
            }
            if (scenario == "changed")
            {
                sent["body"]!["decisions"]![0]!["decision"] = "delete";
                using var db = f.Store.OpenDatabase(); db.Open(); using var cmd = db.CreateCommand();
                cmd.CommandText = "UPDATE outbox SET payload=$p WHERE message_id=$id";
                cmd.Parameters.AddWithValue("$p", f.Store.Seal("outbox", mid, TelefonCrypto.Canonical(sent)));
                cmd.Parameters.AddWithValue("$id", mid); cmd.ExecuteNonQuery();
            }
            await f.Send(ack, 0);
            await f.Send(ack, 1);
            await f.Send(new JsonObject { ["type"] = "close", ["reason"] = "normal" }, 2);
            await reader;
            TestAssert.That(receipts.Count == (scenario is "accepted" or "duplicate" or "wait-ok" ? 1 : 0), scenario);
            TestAssert.That((f.Store.OutboxMessage(f.Peer.Id, mid) is null) ==
                (scenario is "accepted" or "duplicate" or "rejected" or "wait-ok"), "Outbox: " + scenario);
        }
    }
}
