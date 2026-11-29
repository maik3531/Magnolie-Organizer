using Microsoft.Data.Sqlite;
using System.Security.Cryptography;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

internal sealed partial class PersonalSyncStore
{
    internal bool StageConnectionContentStart(string peerId, JsonObject frame, string authority, long now,
        bool outgoing, bool allowInsert, bool confirmed, Func<string> requireCurrent) =>
        store.CommitConnectionContent(() =>
    {
        if (!ValidConnectionAuthority(authority) || requireCurrent() != authority)
            throw new InvalidOperationException("Connection content authority changed.");
        if (frame["kind"]?.GetValue<string>() != PersonalSyncContract.ConnectionDataKind ||
            frame["body"]?["kind"]?.GetValue<string>() != "personal_sync.request")
            throw new InvalidDataException("A connection content request is required.");
        var request = frame["body"]!["body"]!.AsObject();
        var id = frame["message_id"]!.GetValue<string>();
        var key = RunKey(peerId, request["run_id"]!.GetValue<string>());
        var expires = TelefonProtocolContract.Integer(frame["expires_ms"]);
        if (expires <= now) throw new InvalidOperationException("Connection content start expired.");

        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction();
        var run = ReadMeta(key, "personal_run", (db, tx));
        var duplicate = run is not null;
        if (run is null)
        {
            if (!allowInsert || confirmed)
                throw new InvalidOperationException("The original connection content start is absent.");
            run = new JsonObject {
                ["body"] = request.DeepClone(), ["created_ms"] = now, ["expires_ms"] = expires,
                ["connection_authority"] = authority, ["content_start"] = frame.DeepClone(),
                ["content_outgoing"] = outgoing, ["content_start_confirmed"] = false
            };
            WriteMeta(key, "personal_run", run, false, (db, tx));
            if (!outgoing) WriteConnectionReceipt(db, tx, peerId, frame, now);
        }
        else
        {
            if (run["connection_authority"]?.GetValue<string>() != authority ||
                run["content_outgoing"]?.GetValue<bool>() != outgoing ||
                !JsonNode.DeepEquals(run["content_start"], frame) ||
                TelefonProtocolContract.Integer(run["expires_ms"]) <= now ||
                !outgoing && !JsonNode.DeepEquals(ReadConnectionReceipt(db, tx, peerId, id, now, PersonalSyncContract.ConnectionDataKind), frame))
                throw new InvalidOperationException("The run does not belong to this connection content start.");
            if (confirmed && run["content_start_confirmed"]?.GetValue<bool>() != true)
            {
                run["content_start_confirmed"] = true;
                WriteMeta(key, "personal_run", run, true, (db, tx));
            }
        }
        if (requireCurrent() != authority)
            throw new InvalidOperationException("Connection content authority changed before commit.");
        tx.Commit();
        return duplicate;
    });

    internal bool StageConnectionContentIncomingBatch(string peerId, JsonObject frame, string transport, long now,
        string authority, Func<string> requireCurrent, NativeBookSaveState? initialBook = null)
    {
        TelefonMessageContract.ValidateMessage(frame, now, true, connectionContent: true);
        var envelope = frame["body"]!.AsObject();
        if (frame["kind"]?.GetValue<string>() != PersonalSyncContract.ConnectionDataKind ||
            envelope["kind"]?.GetValue<string>() != "personal_sync.batch")
            throw new InvalidDataException("The initial batch needs its connection envelope.");
        var batch = envelope["body"]!.AsObject();
        if (batch["records"] is JsonArray { Count: 0 } records &&
            (TelefonProtocolContract.Integer(batch["sequence"]) != 0 || batch["last"]?.GetValue<bool>() != true ||
            batch["records_hash"]?.GetValue<string>() != PersonalSyncContract.RecordsHash(records)))
            throw new InvalidDataException("An empty leg needs a canonical final batch at sequence zero.");
        var inner = frame.DeepClone().AsObject();
        inner["kind"] = "personal_sync.batch";
        inner["body"] = batch.DeepClone();
        return store.CommitConnectionContent(() =>
        {
            StageBatch(peerId, inner, transport, now, (frame, null, authority, requireCurrent), out var alreadyStaged, initialBook);
            return alreadyStaged;
        });
    }

    private void RequireConnectionContentIncomingBatch(SqliteConnection db, SqliteTransaction tx, string peerId, JsonObject frame,
        string authority, long now, Func<string> requireCurrent, NativeBookSaveState? initialBook)
    {
        var envelope = frame["body"]!.AsObject();
        var batch = envelope["body"]!.AsObject();
        var reply = batch["reply"]!.GetValue<bool>();
        var key = RunKey(peerId, batch["run_id"]!.GetValue<string>());
        var run = ReadMeta(key, "personal_run", (db, tx));
        if (!ValidConnectionAuthority(authority) || store.RestoreFenced || requireCurrent() != authority ||
            run?["connection_authority"]?.GetValue<string>() != authority ||
            run["content_outgoing"]?.GetValue<bool>() != reply || run["content_start_confirmed"]?.GetValue<bool>() != true ||
            (initialBook is not null) != reply || TelefonProtocolContract.Integer(run["expires_ms"]) <= now ||
            TelefonProtocolContract.Integer(frame["expires_ms"]) <= now ||
            run["content_start"]?["body"] is not JsonObject requestEnvelope ||
            !JsonNode.DeepEquals(requestEnvelope["content_mode"], envelope["content_mode"]) ||
            !JsonNode.DeepEquals(requestEnvelope["settings_sha256"], envelope["settings_sha256"]))
            throw new InvalidOperationException("The incoming batch has no acknowledged connection content request.");
        if (reply)
        {
            var (_, _, plan) = ReadConnectionContentOutgoingPlan(db, tx, peerId, run["content_start"]!.AsObject(),
                authority, initialBook!, now, requireCurrent, reply: false);
            if (!ConnectionContentOutgoingLegComplete(db, tx, peerId, batch["run_id"]!.GetValue<string>(), plan, now, reply: false))
                throw new TimeoutException("The initial leg has not been fully acknowledged.");
        }
        var modules = requestEnvelope["body"]!["modules"]!.AsArray();
        if (batch["records"]!.AsArray().OfType<JsonObject>().Any(record =>
            !modules.Any(module => module?.GetValue<string>() == (record["kind"]?.GetValue<string>() == "task" ? "tasks" : "notes"))))
            throw new InvalidOperationException("The incoming batch contains a module outside the request.");
    }

    private void RecordConnectionContentIncomingSequence(SqliteConnection db, SqliteTransaction tx, string peerId, JsonObject frame, int sequence)
    {
        var batch = frame["body"]!["body"]!.AsObject();
        var key = RunKey(peerId, batch["run_id"]!.GetValue<string>());
        var run = ReadMeta(key, "personal_run", (db, tx))!;
        var last = batch["last"]!.GetValue<bool>();
        var hash = batch["records_hash"]!.GetValue<string>();
        var maxSequence = run["content_batch_max_sequence"]?.GetValue<int>() ?? -1;
        var finalSequence = run["content_batch_final_sequence"]?.GetValue<int>();
        var count = (run["content_batch_record_count"]?.GetValue<int>() ?? 0) + batch["records"]!.AsArray().Count;
        if (run["content_batch_hash"] is JsonValue previous && previous.GetValue<string>() != hash ||
            finalSequence is { } final && (last || sequence >= final) || last && sequence < maxSequence || count > 100_000)
            throw new InvalidDataException("Inconsistent connection content batch group.");
        if (last) run["content_batch_final_sequence"] = sequence;
        run["content_batch_max_sequence"] = Math.Max(maxSequence, sequence);
        run["content_batch_record_count"] = count;
        run["content_batch_hash"] = hash;
        var deadline = Math.Min(TelefonProtocolContract.Integer(run["expires_ms"]), TelefonProtocolContract.Integer(frame["expires_ms"]));
        if (run["content_outgoing_batches"]?["outgoing_original_deadline"] is { } originalDeadline)
            deadline = Math.Min(deadline, TelefonProtocolContract.Integer(originalDeadline));
        run["expires_ms"] = deadline;
        WriteMeta(key, "personal_run", run, true, (db, tx));
    }

    internal bool ConfirmConnectionContentIncomingBatchAck(string peerId, JsonObject frame, long now,
        string authority, Func<string> requireCurrent, NativeBookSaveState? initialBook = null) => store.CommitConnectionContent(() =>
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction();
        RequireConnectionContentIncomingBatch(db, tx, peerId, frame, authority, now, requireCurrent, initialBook);
        var wrote = ConfirmConnectionContentReceipt(db, tx, peerId, frame, now);
        RequireConnectionContentIncomingBatch(db, tx, peerId, frame, authority, now, requireCurrent, initialBook);
        tx.Commit();
        return wrote;
    });

    private bool ConfirmConnectionContentReceipt(SqliteConnection db, SqliteTransaction tx, string peerId, JsonObject frame, long now)
    {
        var id = frame["message_id"]!.GetValue<string>();
        if (!JsonNode.DeepEquals(ReadConnectionReceipt(db, tx, peerId, id, now, PersonalSyncContract.ConnectionDataKind, pendingBatch: true), frame))
            throw new InvalidOperationException("No exact staged connection content receipt on this reader.");
        using var update = db.CreateCommand(); update.Transaction = tx;
        update.CommandText = "UPDATE inbox SET state='staged_ack_written' WHERE peer_id=$peer AND message_id=$id AND state='staged'";
        update.Parameters.AddWithValue("$peer", peerId); update.Parameters.AddWithValue("$id", id);
        return update.ExecuteNonQuery() == 1;
    }

    internal JsonObject? StageConnectionContentOriginalWindow(string peerId, JsonObject requestFrame, string authority,
        long now, Func<string> requireCurrent, bool reply) => store.CommitConnectionContent<JsonObject?>(() =>
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction();
        var (key, run) = ReadConnectionContentStart(db, tx, peerId, requestFrame, authority, now, requireCurrent, outgoing: reply);
        if (run["content_original_window"] is JsonObject old && old["drained"]?.GetValue<bool>() != true)
            return old["ack_received"]?.GetValue<bool>() == true ? null : old["frame"]!.DeepClone().AsObject();
        if (run["content_batch_final_sequence"] is null) return null;
        var envelope = requestFrame["body"]!.AsObject();
        var batch = ReadAcknowledgedConnectionContentBatch(db, tx, peerId, envelope, now, reply);
        if (batch is null) return null;
        foreach (var descriptor in ScopedOriginalDescriptors(batch.Records)
            .DistinctBy(value => value["sha256"]!.GetValue<string>(), StringComparer.Ordinal)
            .OrderBy(value => value["sha256"]!.GetValue<string>(), StringComparer.Ordinal))
        {
            var frame = PrepareConnectionContentOriginalWindow(db, tx, peerId, batch, descriptor, envelope, run, now);
            if (frame is null) continue;
            WriteMeta(key, "personal_run", run, true, (db, tx));
            if (requireCurrent() != authority) throw new InvalidOperationException("Original window lost its reader.");
            tx.Commit();
            return frame;
        }
        return null;
    });

    private JsonObject? PrepareConnectionContentOriginalWindow(SqliteConnection db, SqliteTransaction tx, string peerId,
        PersonalSyncStagedBatch batch, JsonObject descriptor, JsonObject envelope, JsonObject run, long now)
    {
        var runId = batch.RunId;
        var hash = descriptor["sha256"]!.GetValue<string>();
        var chunks = ConnectionContentOriginalChunkCount(descriptor);
        var indices = ReadIncomingOriginalIndices(db, tx, peerId, runId, batch.Reply, batch.RecordsHash, hash);
        var start = Enumerable.Range(0, chunks).FirstOrDefault(index => !indices.Contains(index), -1);
        if (start < 0) return null;
        var end = start + 1;
        while (end < chunks && end < start + ConnectionWindowSize && !indices.Contains(end)) end++;
        var expires = Math.Min(batch.ExpiresMs, TelefonProtocolContract.Integer(run["expires_ms"]));
        var content = envelope.DeepClone().AsObject();
        content["kind"] = "personal_sync.attachment_request";
        content["body"] = new JsonObject { ["format"] = 2, ["run_id"] = runId, ["reply"] = batch.Reply,
            ["records_hash"] = batch.RecordsHash, ["wants"] = new JsonArray(new JsonObject {
                ["sha256"] = hash, ["ranges"] = new JsonArray(new JsonArray(start, end))
            })
        };
        var frame = new JsonObject { ["v"] = 1, ["type"] = "message", ["kind"] = PersonalSyncContract.ConnectionDataKind,
            ["message_id"] = Guid.NewGuid().ToString("D"), ["created_ms"] = now, ["expires_ms"] = expires, ["body"] = content };
        TelefonMessageContract.ValidateMessage(frame, now, false, connectionContent: true);
        if (indices.Count == 0)
            StageAttachmentCore(peerId, runId, batch.Reply, batch.RecordsHash, descriptor, "incoming", ConnectionOriginalPolicy, expires, [], (db, tx));
        run["content_original_window"] = new JsonObject { ["frame"] = frame.DeepClone(), ["descriptor"] = descriptor.DeepClone(),
            ["written"] = false, ["ack_received"] = false, ["pieces"] = new JsonObject() };
        return frame;
    }

    internal bool RecordConnectionContentOriginalWindow(string peerId, JsonObject requestFrame, JsonObject windowFrame,
        string authority, long now, bool? acknowledged, Func<string> requireCurrent, bool reply)
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction(deferred: acknowledged is null);
        var (key, run) = ReadConnectionContentStart(db, tx, peerId, requestFrame, authority, now, requireCurrent, outgoing: reply);
        if (run["content_original_window"] is not JsonObject window ||
            !JsonNode.DeepEquals(window["frame"], windowFrame) || TelefonProtocolContract.Integer(windowFrame["expires_ms"]) <= now)
            throw new InvalidOperationException("The exact original window is no longer staged.");
        if (acknowledged is { } confirm)
        {
            if (confirm && window["written"]?.GetValue<bool>() != true)
                throw new InvalidOperationException("The original window was not written.");
            var field = confirm ? "ack_received" : "written";
            if (window[field]?.GetValue<bool>() != true)
            {
                window[field] = true;
                WriteMeta(key, "personal_run", run, true, (db, tx));
            }
            if (requireCurrent() != authority) throw new InvalidOperationException("Original window lost its reader.");
            tx.Commit();
        }
        return window["ack_received"]?.GetValue<bool>() == true;
    }

    internal bool StageConnectionContentOriginalChunk(string peerId, JsonObject requestFrame, JsonObject frame,
        string authority, long now, Func<string> requireCurrent, bool reply) => store.CommitConnectionContent(() =>
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction();
        var (key, run) = ReadConnectionContentStart(db, tx, peerId, requestFrame, authority, now, requireCurrent, outgoing: reply);
        var chunk = RequireConnectionContentOriginalChunk(requestFrame, frame, run, now, reply);
        var id = frame["message_id"]!.GetValue<string>();
        var recorded = ReadConnectionReceipt(db, tx, peerId, id, now, PersonalSyncContract.ConnectionDataKind, pendingBatch: true);
        if (recorded is not null)
        {
            if (!JsonNode.DeepEquals(recorded, frame)) throw new InvalidDataException("Conflicting original chunk replay.");
            return true;
        }
        var window = run["content_original_window"] as JsonObject ?? throw new InvalidOperationException("No original window.");
        var index = checked((int)TelefonProtocolContract.Integer(chunk["index"]));
        var range = ConnectionContentOriginalRange(window);
        var descriptor = window["descriptor"]!.AsObject();
        var hash = chunk["sha256"]!.GetValue<string>();
        var pieceKey = index.ToString(System.Globalization.CultureInfo.InvariantCulture);
        var pieces = window["pieces"]!.AsObject();
        if (window["written"]?.GetValue<bool>() != true || window["ack_received"]?.GetValue<bool>() != true ||
            index < range.Start || index >= range.End || descriptor["sha256"]?.GetValue<string>() != hash ||
            TelefonProtocolContract.Integer(frame["expires_ms"]) > TelefonProtocolContract.Integer(window["frame"]?["expires_ms"]))
            throw new InvalidOperationException("The chunk is outside its acknowledged original window.");
        if (pieces.ContainsKey(pieceKey)) throw new InvalidDataException("The original index has another message identity.");
        var runId = chunk["run_id"]!.GetValue<string>();
        var aggregate = chunk["records_hash"]!.GetValue<string>();
        var transfer = LoadAttachmentMetadata(peerId, runId, reply, aggregate, hash, "incoming", now, (db, tx));
        var expires = TelefonProtocolContract.Integer(transfer["expires_ms"]);
        var bytes = Convert.FromBase64String(chunk["data"]!.GetValue<string>());
        try
        {
            StageAttachmentCore(peerId, runId, reply, aggregate, descriptor, "incoming", ConnectionOriginalPolicy, expires, [(index, bytes)], (db, tx));
            var total = ConnectionContentOriginalChunkCount(descriptor);
            if (ReadIncomingOriginalIndices(db, tx, peerId, runId, reply, aggregate, hash).Count == total)
                VerifyIncomingOriginal(db, tx, peerId, runId, reply, aggregate, descriptor, total);
        }
        finally { CryptographicOperations.ZeroMemory(bytes); }
        WriteConnectionReceipt(db, tx, peerId, frame, now, "staged");
        pieces[pieceKey] = id;
        run["expires_ms"] = Math.Min(TelefonProtocolContract.Integer(run["expires_ms"]), TelefonProtocolContract.Integer(frame["expires_ms"]));
        WriteMeta(key, "personal_run", run, true, (db, tx));
        if (requireCurrent() != authority) throw new InvalidOperationException("Original chunk lost its reader.");
        tx.Commit();
        return false;
    });

    internal bool ConfirmConnectionContentOriginalChunkAck(string peerId, JsonObject requestFrame, JsonObject frame,
        string authority, long now, Func<string> requireCurrent, bool reply) => store.CommitConnectionContent(() =>
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction();
        var (key, run) = ReadConnectionContentStart(db, tx, peerId, requestFrame, authority, now, requireCurrent, outgoing: reply);
        var chunk = RequireConnectionContentOriginalChunk(requestFrame, frame, run, now, reply);
        var id = frame["message_id"]!.GetValue<string>();
        ConfirmConnectionContentReceipt(db, tx, peerId, frame, now);
        var drained = false;
        if (run["content_original_window"] is JsonObject window && window["drained"]?.GetValue<bool>() != true &&
            window["pieces"] is JsonObject pieces && pieces.Any(piece => piece.Value?.GetValue<string>() == id))
        {
            var range = ConnectionContentOriginalRange(window);
            drained = pieces.Count == range.End - range.Start &&
                pieces.All(piece => ReadConnectionReceipt(db, tx, peerId, piece.Value!.GetValue<string>(), now,
                    PersonalSyncContract.ConnectionDataKind, acknowledgedBatch: true) is not null);
            if (drained)
            {
                var descriptor = window["descriptor"]!.AsObject();
                var hash = descriptor["sha256"]!.GetValue<string>();
                var runId = chunk["run_id"]!.GetValue<string>();
                var aggregate = chunk["records_hash"]!.GetValue<string>();
                if (ReadIncomingOriginalIndices(db, tx, peerId, runId, reply, aggregate, hash).Count == ConnectionContentOriginalChunkCount(descriptor))
                {
                    var transfer = LoadAttachmentMetadata(peerId, runId, reply, aggregate, hash, "incoming", now, (db, tx));
                    MarkScopedOriginalComplete(db, tx, peerId, runId, reply, aggregate, hash, "incoming",
                        TelefonProtocolContract.Integer(transfer["expires_ms"]), now);
                }
                window["drained"] = true;
                WriteMeta(key, "personal_run", run, true, (db, tx));
            }
        }
        if (requireCurrent() != authority) throw new InvalidOperationException("Original chunk lost its reader before confirmation.");
        tx.Commit();
        return drained;
    });

    private static JsonObject RequireConnectionContentOriginalChunk(JsonObject requestFrame, JsonObject frame, JsonObject run, long now, bool reply)
    {
        var request = requestFrame["body"]!.AsObject();
        var envelope = frame["body"]!.AsObject();
        var chunk = envelope["body"]!.AsObject();
        if (envelope["kind"]?.GetValue<string>() != "personal_sync.attachment_chunk" ||
            chunk["reply"]?.GetValue<bool>() != reply ||
            !JsonNode.DeepEquals(chunk["run_id"], request["body"]?["run_id"]) ||
            !JsonNode.DeepEquals(chunk["records_hash"], run["content_batch_hash"]) ||
            !JsonNode.DeepEquals(envelope["content_mode"], request["content_mode"]) ||
            !JsonNode.DeepEquals(envelope["settings_sha256"], request["settings_sha256"]) ||
            TelefonProtocolContract.Integer(frame["created_ms"]) > now || TelefonProtocolContract.Integer(frame["expires_ms"]) <= now)
            throw new InvalidOperationException("The original chunk does not match the acknowledged request.");
        return chunk;
    }

    private static (int Start, int End) ConnectionContentOriginalRange(JsonObject window)
    {
        var ranges = window["frame"]!["body"]!["body"]!["wants"]!.AsArray().Single()!["ranges"]!.AsArray().Single()!.AsArray();
        return (ranges[0]!.GetValue<int>(), ranges[1]!.GetValue<int>());
    }

    private static int ConnectionContentOriginalChunkCount(JsonObject descriptor) =>
        checked((int)((TelefonProtocolContract.Integer(descriptor["size"]) + PersonalSyncContract.ChunkRaw - 1) / PersonalSyncContract.ChunkRaw));

    private PersonalSyncStagedBatch? ReadAcknowledgedConnectionContentBatch(SqliteConnection db, SqliteTransaction tx,
        string peerId, JsonObject envelope, long now, bool reply)
    {
        var runId = envelope["body"]!["run_id"]!.GetValue<string>();
        using var first = db.CreateCommand();
        first.Transaction = tx;
        first.CommandText = "SELECT commit_token FROM personal_batch WHERE peer_id=$peer AND run_id=$run AND reply=$reply AND sequence=0";
        Parameters(first, peerId, runId, reply);
        return first.ExecuteScalar() is string token
            ? CompleteBatch(db, peerId, runId, reply, token, tx, scopedNow: now, acknowledgedConnectionContent: envelope) : null;
    }

    internal ConnectionContentBookInput? ReadConnectionContentBookInput(string peerId, JsonObject requestFrame, string authority,
        long now, Func<string> requireCurrent, bool includeData, NativeBookSaveState? initialBook = null)
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction(deferred: true);
        var reply = initialBook is not null;
        var (_, run) = ReadConnectionContentStart(db, tx, peerId, requestFrame, authority, now, requireCurrent, outgoing: reply);
        if (run[ConnectionContentSaveKey(reply)] is not null) return null;
        if (initialBook is not null)
        {
            var (_, _, plan) = ReadConnectionContentOutgoingPlan(db, tx, peerId, requestFrame, authority, initialBook, now, requireCurrent, reply: false);
            var runId = requestFrame["body"]!["body"]!["run_id"]!.GetValue<string>();
            if (!ConnectionContentOutgoingLegComplete(db, tx, peerId, runId, plan, now, reply: false)) return null;
        }
        return ReadConnectionContentBookInput(db, tx, peerId, requestFrame, run, authority, now, requireCurrent, includeData);
    }

    private ConnectionContentBookInput? ReadConnectionContentBookInput(SqliteConnection db, SqliteTransaction tx,
        string peerId, JsonObject requestFrame, JsonObject run, string authority, long now, Func<string> requireCurrent, bool includeData)
    {
        if (run["content_batch_final_sequence"] is null) return null;
        var envelope = requestFrame["body"]!.AsObject();
        var reply = run["content_outgoing"]!.GetValue<bool>();
        var batch = ReadAcknowledgedConnectionContentBatch(db, tx, peerId, envelope, now, reply);
        if (batch is null) return null;
        var deadline = Math.Min(batch.ExpiresMs, TelefonProtocolContract.Integer(run["expires_ms"]));
        var data = new JsonObject();
        foreach (var descriptor in ScopedOriginalDescriptors(batch.Records)
            .DistinctBy(value => value["sha256"]!.GetValue<string>(), StringComparer.Ordinal))
        {
            var hash = descriptor["sha256"]!.GetValue<string>();
            var mime = descriptor["mime"]!.GetValue<string>();
            var size = TelefonProtocolContract.Integer(descriptor["size"]);
            // This format intentionally shortens the run without rewriting older
            // transfer records; the batch/run deadline remains the upper bound.
            if (Scalar(db, tx, "SELECT COUNT(*) FROM personal_attachment_transfer WHERE peer_id=$peer AND run_id=$run " +
                "AND reply=$reply AND records_hash=$records AND sha256=$hash AND direction=$direction",
                peerId, batch.RunId, reply, batch.RecordsHash, hash, "incoming") != 1) return null;
            var transfer = LoadAttachmentMetadata(peerId, batch.RunId, reply, batch.RecordsHash, hash, "incoming", now, (db, tx));
            if (transfer["complete"]?.GetValue<bool>() != true) return null;
            if (transfer["transport_policy"]?.GetValue<string>() != ConnectionOriginalPolicy ||
                TelefonProtocolContract.Integer(transfer["expires_ms"]) < deadline ||
                TelefonProtocolContract.Integer(transfer["size"]) != size || transfer["mime"]?.GetValue<string>() != mime)
                throw new InvalidOperationException("Connection content original changed after completion.");
            if (!includeData) continue;
            using var output = new MemoryStream(checked((int)size));
            try
            {
                VerifyScopedOriginal(db, tx, batch, descriptor, ConnectionContentOriginalChunkCount(descriptor), output);
                data[hash] = $"data:{mime};base64,{Convert.ToBase64String(output.GetBuffer(), 0, checked((int)output.Length))}";
            }
            finally { CryptographicOperations.ZeroMemory(output.GetBuffer()); }
        }
        if (requireCurrent() != authority) throw new InvalidOperationException("The connection content book input lost its reader.");
        return new ConnectionContentBookInput(batch, deadline, data);
    }

    private static string ConnectionContentSaveKey(bool reply) => reply ? "content_reply_save" : "content_initial_save";

    internal void RecordConnectionContentIncomingSave(string peerId, JsonObject requestFrame, string authority, long now,
        ConnectionContentBookInput input, NativeBookSaveState before, NativeBookSaveState saved, Func<string> requireCurrent)
    {
        store.CommitConnectionContent(() =>
        {
            var empty = input.Batch.Records.Count == 0;
            if (empty ? saved != before : saved.BookSource != before.BookSource || saved.Sequence != checked(before.Sequence + 1))
                throw new InvalidOperationException("An exact native writer transition is required.");
            var reply = input.Batch.Reply;
            var saveKey = ConnectionContentSaveKey(reply);
            var current = ReadConnectionContentBookInput(peerId, requestFrame, authority, now, requireCurrent, includeData: false,
                initialBook: reply ? before : null);
            if (current is null || current.Deadline != input.Deadline || current.Batch.CommitToken != input.Batch.CommitToken ||
                current.Batch.PendingMessageId != input.Batch.PendingMessageId || current.Batch.RecordsHash != input.Batch.RecordsHash)
                throw new InvalidOperationException("The book receipt does not own the acknowledged connection batch.");
            using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction();
            var (key, run) = ReadConnectionContentStart(db, tx, peerId, requestFrame, authority, now, requireCurrent, outgoing: reply);
            if (run[saveKey] is not null)
                throw new InvalidOperationException("The original connection book already has a save receipt.");
            run[saveKey] = new JsonObject { ["message_id"] = input.Batch.PendingMessageId,
                ["commit_token"] = input.Batch.CommitToken, ["records_hash"] = input.Batch.RecordsHash, ["empty"] = empty,
                ["before"] = SavedBookReceipt(before), ["after"] = SavedBookReceipt(saved) };
            WriteMeta(key, "personal_run", run, true, (db, tx));
            if (requireCurrent() != authority) throw new InvalidOperationException("Book receipt lost the original reader.");
            tx.Commit();
            return true;
        });
    }

    internal static void VerifyConnectionContentBookCandidate(ConnectionContentBookInput input, JsonObject candidate)
    {
        if (input.Batch.HasScopedOriginals) VerifyScopedOriginalBook(input.Batch.Records, candidate);
    }

    private static JsonObject SavedBookReceipt(NativeBookSaveState book) =>
        new() { ["book_source"] = book.BookSource, ["sequence"] = book.Sequence, ["sha256"] = book.Sha256 };

    private static string ConnectionContentResultKey(bool reply) => reply ? "content_reply_results" : "content_initial_results";

    internal JsonObject? StageConnectionContentOriginalResult(string peerId, ConnectionContentBookOffer offer,
        NativeBookSaveState book, long now, Func<string> requireCurrent) => store.CommitConnectionContent<JsonObject?>(() =>
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction();
        var (key, run, input) = ReadSavedConnectionContentOriginals(db, tx, peerId, offer, book, now, requireCurrent);
        var resultKey = ConnectionContentResultKey(input.Batch.Reply);
        var results = (run[resultKey] as JsonObject) ?? new JsonObject();
        var hash = ScopedOriginalDescriptors(input.Batch.Records).Select(row => row["sha256"]!.GetValue<string>())
            .Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal)
            .FirstOrDefault(sha => results[sha]?["ack_received"]?.GetValue<bool>() != true);
        if (hash is null) return null;
        if (results[hash] is JsonObject prior) return prior["frame"]!.DeepClone().AsObject();
        var envelope = offer.Frame["body"]!.DeepClone().AsObject();
        envelope["kind"] = "personal_sync.attachment_result";
        envelope["body"] = new JsonObject { ["format"] = 2, ["run_id"] = input.Batch.RunId, ["reply"] = input.Batch.Reply,
            ["records_hash"] = input.Batch.RecordsHash, ["sha256"] = hash, ["state"] = "complete", ["error"] = "none" };
        var frame = new JsonObject { ["type"] = "message", ["v"] = 1, ["kind"] = PersonalSyncContract.ConnectionDataKind,
            ["message_id"] = Guid.NewGuid().ToString("D"), ["created_ms"] = now, ["expires_ms"] = input.Deadline, ["body"] = envelope };
        TelefonMessageContract.ValidateMessage(frame, now, false, connectionContent: true);
        results[hash] = new JsonObject { ["frame"] = frame.DeepClone(), ["written"] = false, ["ack_received"] = false };
        if (results.Parent is null) run[resultKey] = results;
        WriteMeta(key, "personal_run", run, true, (db, tx));
        if (requireCurrent() != offer.Authority) throw new InvalidOperationException("Original result lost its native book.");
        tx.Commit();
        return frame;
    });

    internal bool RecordConnectionContentOriginalResult(string peerId, ConnectionContentBookOffer offer, NativeBookSaveState book,
        JsonObject frame, long now, bool? acknowledged, Func<string> requireCurrent) => store.CommitConnectionContent(() =>
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction(deferred: acknowledged is null);
        var (key, run, input) = ReadSavedConnectionContentOriginals(db, tx, peerId, offer, book, now, requireCurrent);
        var hash = frame["body"]!["body"]!["sha256"]!.GetValue<string>();
        if (run[ConnectionContentResultKey(input.Batch.Reply)]?[hash] is not JsonObject result ||
            !JsonNode.DeepEquals(result["frame"], frame) || TelefonProtocolContract.Integer(frame["expires_ms"]) <= now)
            throw new InvalidOperationException("The exact original result is no longer staged.");
        if (acknowledged is { } confirm)
        {
            if (confirm && result["written"]?.GetValue<bool>() != true)
                throw new InvalidOperationException("The original result was not written.");
            var field = confirm ? "ack_received" : "written";
            if (result[field]?.GetValue<bool>() != true)
            {
                result[field] = true;
                WriteMeta(key, "personal_run", run, true, (db, tx));
            }
            if (requireCurrent() != offer.Authority) throw new InvalidOperationException("Original result lost its native book.");
            tx.Commit();
        }
        return result["ack_received"]?.GetValue<bool>() == true;
    });

    private (string Key, JsonObject Run, ConnectionContentBookInput Input) ReadSavedConnectionContentOriginals(
        SqliteConnection db, SqliteTransaction tx, string peerId, ConnectionContentBookOffer offer,
        NativeBookSaveState book, long now, Func<string> requireCurrent)
    {
        var reply = offer.Input.Batch.Reply;
        var (key, run) = ReadConnectionContentStart(db, tx, peerId, offer.Frame, offer.Authority, now, requireCurrent, outgoing: reply);
        if (run[ConnectionContentSaveKey(reply)] is not JsonObject save || save["empty"]?.GetValue<bool>() != false ||
            !JsonNode.DeepEquals(save["before"], SavedBookReceipt(offer.Book)) || !JsonNode.DeepEquals(save["after"], SavedBookReceipt(book)))
            throw new InvalidOperationException("The native original book is no longer current.");
        if (reply)
        {
            var (_, _, plan) = ReadConnectionContentOutgoingPlan(db, tx, peerId, offer.Frame, offer.Authority,
                offer.Book, now, requireCurrent, reply: false);
            if (!ConnectionContentOutgoingLegComplete(db, tx, peerId, offer.Input.Batch.RunId, plan, now, reply: false))
                throw new InvalidOperationException("There is no fully acknowledged initial leg for this original result.");
        }
        var input = ReadConnectionContentBookInput(db, tx, peerId, offer.Frame, run, offer.Authority, now, requireCurrent, includeData: false);
        if (input is null || input.Batch.PendingMessageId != offer.Input.Batch.PendingMessageId ||
            save["message_id"]?.GetValue<string>() != input.Batch.PendingMessageId ||
            save["commit_token"]?.GetValue<string>() != input.Batch.CommitToken ||
            save["records_hash"]?.GetValue<string>() != input.Batch.RecordsHash)
            throw new InvalidOperationException("The result has no exact saved batch receipt.");
        return (key, run, input);
    }

    private (string Key, JsonObject Run) ReadConnectionContentStart(SqliteConnection db, SqliteTransaction tx,
        string peerId, JsonObject requestFrame, string authority, long now, Func<string> requireCurrent, bool outgoing = false)
    {
        var runId = requestFrame["body"]!["body"]!["run_id"]!.GetValue<string>();
        var key = RunKey(peerId, runId);
        var run = ReadMeta(key, "personal_run", (db, tx));
        if (store.RestoreFenced || !ValidConnectionAuthority(authority) || requireCurrent() != authority ||
            run?["connection_authority"]?.GetValue<string>() != authority ||
            run["content_outgoing"]?.GetValue<bool>() != outgoing || run["content_start_confirmed"]?.GetValue<bool>() != true ||
            !JsonNode.DeepEquals(run["content_start"], requestFrame) || TelefonProtocolContract.Integer(run["expires_ms"]) <= now)
            throw new InvalidOperationException("The connection content start is not current.");
        return (key, run);
    }
}

internal sealed record ConnectionContentBookInput(PersonalSyncStagedBatch Batch, long Deadline, JsonObject AttachmentData);
