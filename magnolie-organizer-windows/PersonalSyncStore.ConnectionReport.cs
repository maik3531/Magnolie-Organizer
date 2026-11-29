using System.Text.Json.Nodes;
using Microsoft.Data.Sqlite;

namespace MagnolieOrganizer.Windows;

internal sealed partial class PersonalSyncStore
{
    internal (TelefonAck Receipt, string Authority) StageScopedConnectionReport(string peerId, JsonObject envelope, string transport, long now,
        Func<JsonObject, JsonObject, string> currentAuthority, Func<NativeBookSaveState?> currentBook)
    {
        using var db = Store.OpenDatabase(); db.Open(); using var transaction = db.BeginTransaction();
        var plan = RequireScopedConnectionReport(db, transaction, peerId, envelope, transport, now, currentAuthority, currentBook);
        var id = envelope["message_id"]!.GetValue<string>();
        var authority = plan["authority"]!.GetValue<string>();
        var key = ScopedReportReceiptKey(peerId, envelope);
        var existing = ReadMeta(key, "personal_connection_report", (db, transaction));
        if (existing is not null)
        {
            if (existing["message_id"]?.GetValue<string>() != id ||
                !JsonNode.DeepEquals(ReadConnectionReceipt(db, transaction, peerId, id, now), envelope))
                throw new InvalidDataException("The original reader already has a different connection report.");
            return (new TelefonAck(id, "duplicate", "none"), authority);
        }
        WriteConnectionReceipt(db, transaction, peerId, envelope, now);
        WriteMeta(key, "personal_connection_report", new JsonObject { ["message_id"] = id, ["ack_written"] = false },
            false, (db, transaction));
        RequireScopedReplyAuthority(plan, currentAuthority, currentBook);
        transaction.Commit();
        return (new TelefonAck(id, "accepted", "none"), authority);
    }

    internal bool ConfirmScopedConnectionReport(string peerId, JsonObject envelope, string transport, long now,
        Func<JsonObject, JsonObject, string> currentAuthority, Func<NativeBookSaveState?> currentBook)
    {
        using var db = Store.OpenDatabase(); db.Open(); using var transaction = db.BeginTransaction();
        var plan = RequireScopedConnectionReport(db, transaction, peerId, envelope, transport, now, currentAuthority, currentBook);
        var key = ScopedReportReceiptKey(peerId, envelope);
        var report = ReadMeta(key, "personal_connection_report", (db, transaction));
        var id = envelope["message_id"]!.GetValue<string>();
        if (report?["message_id"]?.GetValue<string>() != id ||
            !JsonNode.DeepEquals(ReadConnectionReceipt(db, transaction, peerId, id, now), envelope))
            throw new InvalidOperationException("The written report acknowledgement has no exact receipt.");
        if (report["ack_written"]?.GetValue<bool>() == true) return false;
        report["ack_written"] = true;
        WriteMeta(key, "personal_connection_report", report, true, (db, transaction));
        RequireScopedReplyAuthority(plan, currentAuthority, currentBook);
        transaction.Commit();
        return true;
    }

    private JsonObject RequireScopedConnectionReport(SqliteConnection db, SqliteTransaction transaction, string peerId, JsonObject envelope,
        string transport, long now, Func<JsonObject, JsonObject, string> currentAuthority, Func<NativeBookSaveState?> currentBook)
    {
        var wrapper = envelope["body"]!.AsObject();
        var body = wrapper["body"]!.AsObject();
        var runId = body["run_id"]!.GetValue<string>();
        var run = LoadRun(peerId, runId, now, (db, transaction));
        var plan = ReadMeta(ConnectionOriginalResultsKey(peerId, runId), "personal_connection_reply", (db, transaction));
        if (run is not { Expired: false, Policy: "connection_only" } || plan?["incoming_reply"]?.GetValue<bool>() != true ||
            wrapper["scope"] is not JsonObject reference || !JsonNode.DeepEquals(plan["scope"], reference) ||
            !JsonNode.DeepEquals(plan["request"], run.Request) || !JsonNode.DeepEquals(body["format"], run.Request["format"]) ||
            body["trigger"]?.GetValue<string>() != PersonalSyncContract.AutoConnectionTrigger ||
            body["state"]?.GetValue<string>() != "complete" || body["error"]?.GetValue<string>() != "none" ||
            body["transport"]?.GetValue<string>() != transport || TelefonProtocolContract.Integer(envelope["expires_ms"]) <= now ||
            TelefonProtocolContract.Integer(envelope["expires_ms"]) > run.ExpiresMs || TelefonProtocolContract.Integer(plan["expires_ms"]) <= now)
            throw new InvalidOperationException("The exact scoped report has no confirmed reply on this reader.");
        var authority = plan["authority"]!.GetValue<string>();
        if (TelefonProtocolContract.Integer(plan["acknowledged"]) != plan["message_ids"]!.AsArray().Count ||
            !ScopedInitialAcknowledged(db, transaction, peerId, runId, now, authority, reference))
            throw new IOException("The connection report is waiting for the saved reply and actual original acknowledgements.");
        RequireScopedReplyAuthority(plan, currentAuthority, currentBook);
        return plan;
    }

    private static string ScopedReportReceiptKey(string peerId, JsonObject envelope) =>
        $"personal_report:{peerId}:{envelope["body"]!["body"]!["run_id"]!.GetValue<string>()}:connection_received_report";

    internal bool RecordConnectionContentIncomingReport(string peerId, JsonObject start, string authority,
        NativeBookSaveState initialBook, NativeBookSaveState replyBook, JsonObject frame, string transport, long now,
        bool? ackWritten, Func<string> requireCurrent) => store.CommitConnectionContent(() =>
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction(deferred: ackWritten is null);
        var (key, run, plan) = ReadConnectionContentOutgoingPlan(db, tx, peerId, start, authority, initialBook, now, requireCurrent, reply: false);
        var request = start["body"]!.AsObject();
        var wrapper = frame["body"]!.AsObject();
        var report = wrapper["body"]!.AsObject();
        var runId = request["body"]!["run_id"]!.GetValue<string>();
        var created = TelefonProtocolContract.Integer(frame["created_ms"]);
        var expires = TelefonProtocolContract.Integer(frame["expires_ms"]);
        if (wrapper["kind"]?.GetValue<string>() != "personal_sync.report" ||
            !JsonNode.DeepEquals(wrapper["settings_sha256"], request["settings_sha256"]) ||
            !JsonNode.DeepEquals(wrapper["content_mode"], request["content_mode"]) ||
            report["run_id"]?.GetValue<string>() != runId || !JsonNode.DeepEquals(report["format"], request["body"]!["format"]) ||
            report["trigger"]?.GetValue<string>() != PersonalSyncContract.AutoConnectionTrigger ||
            report["transport"]?.GetValue<string>() != transport || report["state"]?.GetValue<string>() != "complete" ||
            report["error"]?.GetValue<string>() != "none" || created > now || expires <= now || expires - created > 3_600_000 ||
            TelefonProtocolContract.Integer(report["finished_ms"]) > created)
            throw new InvalidOperationException("The Notes report does not match the original connection request.");
        if (run["content_reply_save"] is not JsonObject save)
            throw new TimeoutException("The Notes report is waiting for the native reply book.");
        if (!JsonNode.DeepEquals(save["before"], SavedBookReceipt(initialBook)) || !JsonNode.DeepEquals(save["after"], SavedBookReceipt(replyBook)))
            throw new InvalidOperationException("The Notes report no longer owns its native books.");
        var input = ReadConnectionContentBookInput(db, tx, peerId, start, run, authority, now, requireCurrent, includeData: false);
        if (input is null || save["message_id"]?.GetValue<string>() != input.Batch.PendingMessageId ||
            save["commit_token"]?.GetValue<string>() != input.Batch.CommitToken ||
            save["records_hash"]?.GetValue<string>() != input.Batch.RecordsHash ||
            save["empty"]?.GetValue<bool>() != (input.Batch.Records.Count == 0) ||
            !ConnectionContentOutgoingLegComplete(db, tx, peerId, runId, plan, now, reply: false) ||
            !ConnectionContentIncomingResultsComplete(run, input, now))
            throw new TimeoutException("The Notes report is waiting for exact batch and original receipts.");
        var sentOriginals = ScopedOriginalDescriptors(input.Batch.Records).Select(row => row["sha256"]!.GetValue<string>())
            .Distinct(StringComparer.Ordinal).Count();
        var receivedOriginals = plan["original_sizes"]!.AsObject();
        var attachments = new JsonObject { ["declared"] = sentOriginals, ["requested"] = receivedOriginals.Count,
            ["sent"] = sentOriginals, ["received"] = receivedOriginals.Count, ["reused"] = 0, ["preserved"] = 0, ["failed"] = 0,
            ["bytes"] = receivedOriginals.Sum(item => TelefonProtocolContract.Integer(item.Value)) };
        var deletions = new JsonObject { ["pending"] = 0, ["deleted"] = 0, ["restored"] = 0, ["conflicts"] = 0, ["blocked"] = 0,
            ["trash"] = new JsonObject { ["notes"] = 0, ["tasks"] = 0, ["notebooks"] = 0, ["attachments"] = 0 } };
        if (!JsonNode.DeepEquals(report["sent"], CountRecords(input.Batch.Records)) ||
            !JsonNode.DeepEquals(report["received"], plan["sent"]) || !JsonNode.DeepEquals(report["attachments"], attachments) ||
            !JsonNode.DeepEquals(report["deletions"], deletions) || TelefonProtocolContract.Integer(report["attachments_omitted"]) != 0 ||
            TelefonProtocolContract.Integer(report["oversized_skipped"]) != 0)
            throw new InvalidDataException("The Notes report counts do not match the authenticated legs.");

        var id = frame["message_id"]!.GetValue<string>();
        if (run["content_received_report"] is JsonObject receipt)
        {
            if (receipt["message_id"]?.GetValue<string>() != id ||
                !JsonNode.DeepEquals(ReadConnectionReceipt(db, tx, peerId, id, now, PersonalSyncContract.ConnectionDataKind, pendingBatch: true), frame))
                throw new InvalidDataException("A different report was already admitted for this connection.");
            if (ackWritten is null or false) return true;
            if (receipt["ack_written"]?.GetValue<bool>() == true) return false;
            if (!ConfirmConnectionContentReceipt(db, tx, peerId, frame, now))
                throw new InvalidOperationException("The staged report receipt is no longer current.");
            receipt["ack_written"] = true;
        }
        else
        {
            if (ackWritten != false) throw new InvalidOperationException("The report has no exact staged receipt.");
            WriteConnectionReceipt(db, tx, peerId, frame, now, "staged");
            run["content_received_report"] = new JsonObject { ["message_id"] = id, ["ack_written"] = false };
            run["expires_ms"] = Math.Min(TelefonProtocolContract.Integer(run["expires_ms"]), expires);
        }
        WriteMeta(key, "personal_run", run, true, (db, tx));
        if (requireCurrent() != authority) throw new InvalidOperationException("The Notes report lost its reader or saved book.");
        tx.Commit();
        return ackWritten == true;
    });
}
