using Microsoft.Data.Sqlite;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

internal sealed partial class PersonalSyncStore
{
    internal IReadOnlyList<string> StageConnectionContentReply(string peerId, JsonObject requestFrame, string authority,
        NativeBookSaveState book, string savedText, IReadOnlyList<JsonObject> batches, long now, Func<string> requireCurrent,
        int conflicts = 0, int oversized = 0) =>
        store.CommitConnectionContent<IReadOnlyList<string>>(() =>
    {
        if (BaumSyncSnapshot.Hash(savedText) != book.Sha256)
            throw new InvalidOperationException("Reply content needs the exact native saved book.");
        if (conflicts < 0 || oversized < 0) throw new InvalidDataException("Invalid reply projection counts.");
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction();
        var (key, run) = ReadConnectionContentStart(db, tx, peerId, requestFrame, authority, now, requireCurrent);
        var save = run["content_initial_save"] as JsonObject;
        if (save is null || !JsonNode.DeepEquals(save["reply_source"] ?? save["after"], SavedBookReceipt(book)))
            throw new InvalidOperationException("Reply content has no current initial book receipt.");
        var input = ReadConnectionContentBookInput(db, tx, peerId, requestFrame, run, authority, now, requireCurrent, includeData: false);
        if (input is null || save["commit_token"]?.GetValue<string>() != input.Batch.CommitToken ||
            save["message_id"]?.GetValue<string>() != input.Batch.PendingMessageId ||
            save["records_hash"]?.GetValue<string>() != input.Batch.RecordsHash)
            throw new InvalidOperationException("Reply content has no exact acknowledged initial batch.");
        foreach (var original in ScopedOriginalDescriptors(input.Batch.Records))
        {
            var hash = original["sha256"]!.GetValue<string>();
            var result = run["content_initial_results"]?[hash];
            if (result?["written"]?.GetValue<bool>() != true || result["ack_received"]?.GetValue<bool>() != true)
                throw new InvalidOperationException("Reply content is waiting for an original Result ACK.");
        }

        return StageConnectionContentOutgoingPlan(db, tx, key, run, peerId, requestFrame, book, savedText, batches,
            now, input.Deadline, authority, requireCurrent, reply: true, conflicts, oversized);
    });

    internal IReadOnlyList<string> StageConnectionContentInitialPlan(string peerId, JsonObject requestFrame, string authority,
        NativeActorBookSnapshot snapshot, IReadOnlyList<JsonObject> batches, long now, Func<string> requireCurrent) =>
        store.CommitConnectionContent<IReadOnlyList<string>>(() =>
    {
        var book = snapshot.SavedBook;
        if (BaumSyncSnapshot.Hash(snapshot.Text) != book.Sha256)
            throw new InvalidOperationException("Initial content needs the exact native book.");
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction();
        var (key, run) = ReadConnectionContentStart(db, tx, peerId, requestFrame, authority, now, requireCurrent, outgoing: true);
        if (run["content_initial_projection"] is JsonObject projection &&
            !JsonNode.DeepEquals(projection["after"], SavedBookReceipt(book)))
            throw new InvalidOperationException("The initial plan no longer owns its projection save.");
        var deadline = TelefonProtocolContract.Integer(run["expires_ms"]);
        return StageConnectionContentOutgoingPlan(db, tx, key, run, peerId, requestFrame, book, snapshot.Text, batches,
            now, deadline, authority, requireCurrent, reply: false, conflicts: 0, oversized: 0);
    });

    internal void RequireConnectionContentInitialProjection(string peerId, JsonObject start, string authority,
        long now, Func<string> requireCurrent)
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction(deferred: true);
        ReadUnwrittenConnectionContentInitialProjection(db, tx, peerId, start, authority, now, requireCurrent);
    }

    internal void RecordConnectionContentInitialProjection(string peerId, JsonObject start, string authority,
        NativeBookSaveState before, NativeBookSaveState saved, long now, Func<string> requireCurrent)
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction();
        var (key, run) = ReadUnwrittenConnectionContentInitialProjection(db, tx, peerId, start, authority, now, requireCurrent);
        run["content_initial_projection"] = new JsonObject { ["before"] = SavedBookReceipt(before), ["after"] = SavedBookReceipt(saved) };
        WriteMeta(key, "personal_run", run, true, (db, tx));
        if (requireCurrent() != authority) throw new InvalidOperationException("The initial projection lost its reader or book.");
        tx.Commit();
    }

    private (string Key, JsonObject Run) ReadUnwrittenConnectionContentInitialProjection(SqliteConnection db, SqliteTransaction tx,
        string peerId, JsonObject start, string authority, long now, Func<string> requireCurrent)
    {
        var (key, run) = ReadConnectionContentStart(db, tx, peerId, start, authority, now, requireCurrent, outgoing: true);
        if (run["content_initial_projection"] is not null || run["content_outgoing_batches"] is not null)
            throw new InvalidOperationException("The initial projection has already been saved or staged.");
        return (key, run);
    }

    private IReadOnlyList<string> StageConnectionContentOutgoingPlan(SqliteConnection db, SqliteTransaction tx,
        string key, JsonObject run, string peerId, JsonObject requestFrame, NativeBookSaveState book, string savedText,
        IReadOnlyList<JsonObject> batches, long now, long deadline, string authority, Func<string> requireCurrent,
        bool reply, int conflicts, int oversized)
    {
        var envelope = requestFrame["body"]!.AsObject();
        var aggregate = ValidateConnectionContentOutgoingBatches(envelope, batches, reply);
        var planKey = reply ? "content_reply_batches" : "content_outgoing_batches";
        var digest = PersonalSyncContract.ProjectionHash(new JsonObject {
            ["batches"] = new JsonArray(batches.Select(batch => batch.DeepClone()).ToArray()),
            ["conflicts"] = conflicts, ["oversized_skipped"] = oversized });
        if (run[planKey] is JsonObject previous)
        {
            if (previous["plan_sha256"]?.GetValue<string>() != digest ||
                !JsonNode.DeepEquals(previous["source_book"], SavedBookReceipt(book)))
                throw new InvalidOperationException("Connection content was already staged with another plan or book.");
            return previous["message_ids"]!.AsArray().Select(value => value!.GetValue<string>()).ToArray();
        }

        var runId = envelope["body"]!["run_id"]!.GetValue<string>();
        var recordsHash = batches[0]["records_hash"]!.GetValue<string>();
        var originals = new Dictionary<string, long>(StringComparer.Ordinal);
        var hasOriginals = ValidateScopedOriginalManifest(aggregate);
        var document = aggregate.Count > 0 && (!reply || hasOriginals) ? JsonNode.Parse(savedText)!.AsObject() : null;
        if (!reply && document is not null) VerifyConnectionContentProjectionBook(aggregate, document);
        if (hasOriginals)
        {
            VerifyScopedOriginalBook(aggregate, document!, (descriptor, bytes) =>
            {
                var hash = descriptor["sha256"]!.GetValue<string>();
                if (!originals.TryAdd(hash, bytes.LongLength)) return;
                StageAttachmentCore(peerId, runId, reply, recordsHash, descriptor, "outgoing",
                    ConnectionOriginalPolicy, deadline, bytes.Chunk(PersonalSyncContract.ChunkRaw).Select((piece, index) => (index, piece)),
                    (db, tx));
            });
        }
        var ids = StoreConnectionContentBatchFrames(db, tx, peerId, envelope, batches, now, deadline);
        run[planKey] = new JsonObject { ["plan_sha256"] = digest, ["records_hash"] = recordsHash, ["source_book"] = SavedBookReceipt(book),
            ["message_ids"] = new JsonArray(ids.Select(id => (JsonNode?)JsonValue.Create(id)).ToArray()),
            ["original_sizes"] = new JsonObject(originals.Select(entry => KeyValuePair.Create<string, JsonNode?>(entry.Key, JsonValue.Create(entry.Value)))),
            ["acknowledged_count"] = 0, ["expires_ms"] = deadline, ["sent"] = CountRecords(aggregate),
            ["conflicts"] = conflicts, ["oversized_skipped"] = oversized };
        WriteMeta(key, "personal_run", run, true, (db, tx));
        if (requireCurrent() != authority)
            throw new InvalidOperationException("Outgoing connection content lost its original reader or native book.");
        tx.Commit();
        return ids;
    }

    internal void RequireEmptyConnectionReplySource(string peerId, ConnectionContentBookOffer offer, NativeBookSaveState before,
        long now, Func<string> requireCurrent)
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction(deferred: true);
        ReadEmptyConnectionReplySource(db, tx, peerId, offer, before, now, requireCurrent);
    }

    internal void RecordEmptyConnectionReplySource(string peerId, ConnectionContentBookOffer offer, NativeBookSaveState before,
        NativeBookSaveState saved, long now, Func<string> requireCurrent)
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction();
        var (key, run) = ReadEmptyConnectionReplySource(db, tx, peerId, offer, before, now, requireCurrent);
        if (saved.BookSource != before.BookSource || saved.Sequence != checked(before.Sequence + 1) || saved.Sha256 == before.Sha256)
            throw new InvalidOperationException("The reply projection requires the next native writer sequence.");
        run["content_initial_save"]!["reply_source"] = SavedBookReceipt(saved);
        WriteMeta(key, "personal_run", run, true, (db, tx));
        if (requireCurrent() != offer.Authority) throw new InvalidOperationException("Reply projection lost its original reader.");
        tx.Commit();
    }

    private (string Key, JsonObject Run) ReadEmptyConnectionReplySource(SqliteConnection db, SqliteTransaction tx, string peerId,
        ConnectionContentBookOffer offer, NativeBookSaveState before, long now, Func<string> requireCurrent)
    {
        var (key, run) = ReadConnectionContentStart(db, tx, peerId, offer.Frame, offer.Authority, now, requireCurrent);
        var save = run["content_initial_save"];
        var input = ReadConnectionContentBookInput(db, tx, peerId, offer.Frame, run, offer.Authority, now, requireCurrent, includeData: false);
        if (save?["empty"]?.GetValue<bool>() != true || save["reply_source"] is not null || run["content_reply_batches"] is not null ||
            !JsonNode.DeepEquals(save["before"], save["after"]) || !JsonNode.DeepEquals(save["after"], SavedBookReceipt(before)) ||
            input is null || input.Batch.Records.Count != 0 || input.Batch.PendingMessageId != offer.Input.Batch.PendingMessageId ||
            save["message_id"]?.GetValue<string>() != input.Batch.PendingMessageId ||
            save["commit_token"]?.GetValue<string>() != input.Batch.CommitToken ||
            save["records_hash"]?.GetValue<string>() != input.Batch.RecordsHash)
            throw new InvalidOperationException("The reply projection lacks the exact no-write receipt.");
        return (key, run);
    }

    internal static void VerifyConnectionContentProjectionSave(JsonObject start, JsonObject previous, JsonObject candidate)
    {
        var envelope = start["body"]!.AsObject();
        var modules = ConnectionContentReplyModules(envelope);
        var oldSync = previous["personalSync"] as JsonObject ?? throw new InvalidDataException("Missing original projection state.");
        var newSync = candidate["personalSync"] as JsonObject ?? throw new InvalidDataException("Missing new projection state.");
        var oldActor = oldSync["actor_id"]?.GetValue<string>();
        var newActor = newSync["actor_id"]?.GetValue<string>();
        if ((!string.IsNullOrEmpty(oldActor) ? oldActor != newActor : !TelefonProtocolContract.IsUuidV4(newActor ?? "")) ||
            TelefonProtocolContract.Integer(newSync["counter"]) < (oldSync["counter"] is { } counter ? TelefonProtocolContract.Integer(counter) : 0))
            throw new InvalidDataException("The reply projection changed the actor or rewound its clock.");
        var oldEntities = oldSync["entities"] as JsonObject ?? new JsonObject();
        var newEntities = newSync["entities"] as JsonObject ?? throw new InvalidDataException("Missing reply projection identities.");
        if (oldEntities.Any(entry => !newEntities.ContainsKey(entry.Key)))
            throw new InvalidDataException("The reply projection removed a sync identity.");
        foreach (var (key, value) in newEntities)
        {
            if (!JsonNode.DeepEquals(oldEntities[key], value) &&
                (!ReplyEntityInModules(key, modules) || value?["state"]?.GetValue<string>() != "live"))
                throw new InvalidDataException("The reply projection changed an unrelated sync identity.");
        }
        if (modules.Count == 0 || !ReplySourceFieldsMatch(oldSync, newSync, "actor_id", "counter", "entities") ||
            !ReplySourceFieldsMatch(previous, candidate, "personalSync", "notizen", "aufgaben") ||
            !ReplySourceRowsMatch(previous["notizen"], candidate["notizen"], modules.Contains("notes")) ||
            !ReplySourceRowsMatch(previous["aufgaben"], candidate["aufgaben"], modules.Contains("tasks")))
            throw new InvalidDataException("An empty incoming batch cannot change document content.");
    }

    private static bool ReplySourceFieldsMatch(JsonObject before, JsonObject after, params string[] omitted) =>
        before.Where(entry => !omitted.Contains(entry.Key)).All(entry =>
            after.TryGetPropertyValue(entry.Key, out var value) && JsonNode.DeepEquals(entry.Value, value)) &&
        after.All(entry => omitted.Contains(entry.Key) || before.ContainsKey(entry.Key));

    private static bool ReplySourceRowsMatch(JsonNode? before, JsonNode? after, bool selected)
    {
        if (JsonNode.DeepEquals(before, after)) return true;
        return selected && before is JsonArray oldRows && after is JsonArray newRows && oldRows.Count == newRows.Count &&
            oldRows.Zip(newRows).All(pair => pair.First is JsonObject oldRow && pair.Second is JsonObject newRow &&
                ReplySourceFieldsMatch(oldRow, newRow, "personalGeaendert"));
    }

    private static bool ReplyEntityInModules(string key, HashSet<string> modules) => key.Split('\0', 2)[0] switch
    {
        "task" => modules.Contains("tasks"),
        "note" or "notebook" or "attachment" => modules.Contains("notes"),
        _ => false
    };

    internal static void VerifyConnectionContentReplyProjection(JsonObject start, string savedText, IReadOnlyList<JsonObject> batches)
    {
        var records = ValidateConnectionContentOutgoingBatches(start["body"]!.AsObject(), batches, reply: true);
        if (records.Count == 0) return;
        VerifyConnectionContentProjectionBook(records, JsonNode.Parse(savedText)!.AsObject());
    }

    private static void VerifyConnectionContentProjectionBook(JsonArray records, JsonObject book)
    {
        var entities = book["personalSync"]?["entities"] as JsonObject ?? throw new InvalidDataException("Missing saved personal projection.");
        foreach (var row in records.OfType<JsonObject>())
        {
            var key = row["kind"]!.GetValue<string>() + "\0" + row["id"]!.GetValue<string>();
            var meta = entities[key];
            if (meta?["state"]?.GetValue<string>() != "live" ||
                PersonalSyncContract.ProjectionHash(row["value"]!.AsObject()) != row["hash"]!.GetValue<string>() ||
                !JsonNode.DeepEquals(meta["hash"], row["hash"]) || !JsonNode.DeepEquals(meta["clock"], row["clock"]) ||
                !JsonNode.DeepEquals(meta["modified_ms"], row["modified_ms"]))
                throw new InvalidDataException("The connection reply differs from its saved personal projection.");
        }
    }

    private static JsonArray ValidateConnectionContentOutgoingBatches(JsonObject envelope, IReadOnlyList<JsonObject> batches, bool reply)
    {
        if (batches.Count is < 1 or > 4096) throw new InvalidDataException("Invalid connection reply batch count.");
        var request = envelope["body"]!.AsObject();
        var modules = ConnectionContentReplyModules(envelope);
        var records = new JsonArray();
        var batchIds = new HashSet<string>(StringComparer.Ordinal);
        var hash = batches[0]["records_hash"]?.GetValue<string>();
        for (var index = 0; index < batches.Count; index++)
        {
            var batch = batches[index];
            PersonalSyncContract.ValidateBody("personal_sync.batch", batch);
            var rows = batch["records"]!.AsArray();
            if (!JsonNode.DeepEquals(batch["run_id"], request["run_id"]) || !JsonNode.DeepEquals(batch["format"], request["format"]) ||
                batch["reply"]!.GetValue<bool>() != reply || TelefonProtocolContract.Integer(batch["sequence"]) != index ||
                batch["last"]!.GetValue<bool>() != (index == batches.Count - 1) || batch["records_hash"]?.GetValue<string>() != hash ||
                !batchIds.Add(batch["batch_id"]!.GetValue<string>()) || rows.Count == 0 && batches.Count != 1)
                throw new InvalidDataException("Conflicting connection content reply batch.");
            foreach (var row in rows.OfType<JsonObject>())
            {
                if (!modules.Contains(row["kind"]!.GetValue<string>() == "task" ? "tasks" : "notes"))
                    throw new InvalidOperationException("Reply content exceeded its selected direction or modules.");
                records.Add(row.DeepClone());
            }
            if (records.Count > 100_000) throw new InvalidDataException("The connection content reply is too large.");
        }
        if (PersonalSyncContract.RecordsHash(records) != hash)
            throw new InvalidDataException("The connection content reply digest is invalid.");
        return records;
    }

    private static HashSet<string> ConnectionContentReplyModules(JsonObject envelope)
    {
        var modules = envelope["body"]!["modules"]!.AsArray().Select(value => value!.GetValue<string>()).ToHashSet(StringComparer.Ordinal);
        if (envelope["content_mode"]?.GetValue<string>() == "phone_import") modules.Remove("notes");
        return modules;
    }

    private IReadOnlyList<string> StoreConnectionContentBatchFrames(SqliteConnection db, SqliteTransaction tx,
        string peerId, JsonObject envelope, IReadOnlyList<JsonObject> batches, long now, long expires)
    {
        var used = Scalar(db, tx, "SELECT COALESCE(SUM(length(payload)),0) FROM outbox");
        using var insert = db.CreateCommand();
        insert.Transaction = tx;
        insert.CommandText = """
            INSERT INTO outbox(message_id,peer_id,kind,created_ms,expires_ms,payload,attempts,next_attempt_ms,last_error,transport_policy)
            VALUES($id,$peer,$kind,$now,$expires,$payload,0,$now,'','connection_only')
            """;
        var idValue = insert.Parameters.Add("$id", SqliteType.Text);
        var payload = insert.Parameters.Add("$payload", SqliteType.Blob);
        insert.Parameters.AddWithValue("$peer", peerId);
        insert.Parameters.AddWithValue("$kind", PersonalSyncContract.ConnectionDataKind);
        insert.Parameters.AddWithValue("$now", now);
        insert.Parameters.AddWithValue("$expires", expires);
        var ids = new List<string>();
        foreach (var batch in batches)
        {
            var id = Guid.NewGuid().ToString("D");
            var content = envelope.DeepClone().AsObject();
            content["kind"] = "personal_sync.batch";
            content["body"] = batch.DeepClone();
            var frame = new JsonObject { ["type"] = "message", ["v"] = 1, ["kind"] = PersonalSyncContract.ConnectionDataKind,
                ["message_id"] = id, ["created_ms"] = now, ["expires_ms"] = expires, ["body"] = content };
            TelefonMessageContract.ValidateMessage(frame, now, false, connectionContent: true);
            var bytes = store.Seal("outbox", id, TelefonCrypto.Canonical(frame));
            used = checked(used + bytes.Length);
            if (used > TelefonStore.OutboxLimitBytes) throw new InvalidOperationException("queue_full");
            idValue.Value = id; payload.Value = bytes;
            insert.ExecuteNonQuery();
            ids.Add(id);
        }
        return ids;
    }

    internal JsonObject? NextConnectionContentOutgoingBatch(string peerId, JsonObject start, string authority,
        NativeBookSaveState book, long now, Func<string> requireCurrent, bool reply) => store.CommitConnectionContent<JsonObject?>(() =>
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction(deferred: true);
        var (_, run, plan) = ReadConnectionContentOutgoingPlan(db, tx, peerId, start, authority, book, now, requireCurrent, reply);
        var sequence = plan["acknowledged_count"]!.GetValue<int>();
        var ids = plan["message_ids"]!.AsArray();
        if (sequence == ids.Count) return null;
        var id = ids[sequence]!.GetValue<string>();
        return ReadConnectionContentOutgoingBatch(db, tx, peerId, start, run, plan, id, sequence, now, reply);
    });

    internal bool RecordConnectionContentOutgoingBatch(string peerId, JsonObject start, string authority, NativeBookSaveState book,
        JsonObject frame, long now, bool? acknowledged, Func<string> requireCurrent, bool reply) => store.CommitConnectionContent(() =>
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction(deferred: acknowledged is null);
        var (key, run, plan) = ReadConnectionContentOutgoingPlan(db, tx, peerId, start, authority, book, now, requireCurrent, reply);
        var sequence = plan["acknowledged_count"]!.GetValue<int>();
        var ids = plan["message_ids"]!.AsArray();
        var id = frame["message_id"]!.GetValue<string>();
        if (sequence >= ids.Count || ids[sequence]!.GetValue<string>() != id ||
            !JsonNode.DeepEquals(ReadConnectionContentOutgoingBatch(db, tx, peerId, start, run, plan, id, sequence, now, reply), frame))
            throw new InvalidOperationException("The exact outgoing batch is no longer next on this reader.");
        if (acknowledged is { } confirm)
        {
            if (confirm)
            {
                if (plan["written_message_id"]?.GetValue<string>() != id)
                    throw new InvalidOperationException("The outgoing batch was not written on its reader.");
                plan.Remove("written_message_id");
                plan["acknowledged_count"] = sequence + 1;
            }
            else
            {
                plan["written_message_id"] = id;
            }
            WriteMeta(key, "personal_run", run, true, (db, tx));
            if (requireCurrent() != authority) throw new InvalidOperationException("The outgoing batch lost its source book or reader.");
            tx.Commit();
        }
        return acknowledged == true;
    });

    private (string Key, JsonObject Run, JsonObject Plan) ReadConnectionContentOutgoingPlan(SqliteConnection db, SqliteTransaction tx,
        string peerId, JsonObject start, string authority, NativeBookSaveState book, long now, Func<string> requireCurrent, bool reply = true)
    {
        var (key, run) = ReadConnectionContentStart(db, tx, peerId, start, authority, now, requireCurrent, outgoing: !reply);
        var save = run["content_initial_save"];
        var receipt = SavedBookReceipt(book);
        var planKey = reply ? "content_reply_batches" : "content_outgoing_batches";
        if (run[planKey] is not JsonObject plan || !JsonNode.DeepEquals(plan["source_book"], receipt) ||
            reply && !JsonNode.DeepEquals(save?["reply_source"] ?? save?["after"], receipt))
            throw new InvalidOperationException("The original outgoing plan or native saved book is unavailable.");
        var sequence = plan["acknowledged_count"]?.GetValue<int>();
        if (plan["message_ids"] is not JsonArray ids || sequence is null || sequence < 0 || sequence > ids.Count)
            throw new InvalidDataException("Invalid outgoing connection content sequence.");
        return (key, run, plan);
    }

    private JsonObject ReadConnectionContentOutgoingBatch(SqliteConnection db, SqliteTransaction tx, string peerId, JsonObject start,
        JsonObject run, JsonObject plan, string id, int sequence, long now, bool reply)
    {
        var deadline = Math.Min(TelefonProtocolContract.Integer(run["expires_ms"]), TelefonProtocolContract.Integer(plan["expires_ms"]));
        var frame = ReadConnectionContentOutgoingFrame(db, tx, peerId, start, plan, id, "personal_sync.batch", deadline, now, reply);
        var batch = frame["body"]!["body"]!.AsObject();
        if (TelefonProtocolContract.Integer(batch["sequence"]) != sequence ||
            !JsonNode.DeepEquals(batch["format"], start["body"]!["body"]!["format"]) ||
            batch["last"]?.GetValue<bool>() != (sequence == plan["message_ids"]!.AsArray().Count - 1))
            throw new InvalidDataException("The protected batch contradicts its sequence or format.");
        return frame;
    }

    private JsonObject ReadConnectionContentOutgoingFrame(SqliteConnection db, SqliteTransaction tx, string peerId, JsonObject start,
        JsonObject plan, string id, string kind, long deadline, long now, bool reply = true)
    {
        using var query = db.CreateCommand();
        query.Transaction = tx;
        query.CommandText = """
            SELECT payload,expires_ms FROM outbox WHERE peer_id=$peer AND message_id=$id AND kind=$kind
            AND transport_policy='connection_only' AND expires_ms>$now
            """;
        query.Parameters.AddWithValue("$peer", peerId);
        query.Parameters.AddWithValue("$id", id);
        query.Parameters.AddWithValue("$kind", PersonalSyncContract.ConnectionDataKind);
        query.Parameters.AddWithValue("$now", now);
        using var row = query.ExecuteReader();
        if (!row.Read()) throw new InvalidOperationException("The exact outgoing connection content frame is unavailable.");
        var frame = JsonNode.Parse(store.Open("outbox", id, (byte[])row[0]))!.AsObject();
        TelefonMessageContract.ValidateMessage(frame, now, false, connectionContent: true);
        var request = start["body"]!.AsObject();
        var envelope = frame["body"]!.AsObject();
        var batch = envelope["body"]!.AsObject();
        if (frame["kind"]?.GetValue<string>() != PersonalSyncContract.ConnectionDataKind ||
            frame["message_id"]?.GetValue<string>() != id || envelope["kind"]?.GetValue<string>() != kind ||
            TelefonProtocolContract.Integer(frame["expires_ms"]) != row.GetInt64(1) || row.GetInt64(1) > deadline ||
            !JsonNode.DeepEquals(envelope["settings_sha256"], request["settings_sha256"]) ||
            !JsonNode.DeepEquals(envelope["content_mode"], request["content_mode"]) ||
            !JsonNode.DeepEquals(batch["run_id"], request["body"]?["run_id"]) ||
            !JsonNode.DeepEquals(batch["records_hash"], plan["records_hash"]) ||
            batch["reply"]?.GetValue<bool>() != reply)
            throw new InvalidDataException("The protected outgoing frame contradicts its authenticated plan.");
        return frame;
    }

    internal bool RecordConnectionContentOutgoingOriginalControl(string peerId, JsonObject start, string authority, NativeBookSaveState book,
        JsonObject frame, long now, bool? ackWritten, Func<string> requireCurrent, bool reply) => store.CommitConnectionContent(() =>
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction(deferred: ackWritten is null);
        var (key, run, plan) = ReadConnectionContentOutgoingPlan(db, tx, peerId, start, authority, book, now, requireCurrent, reply);
        var id = frame["message_id"]!.GetValue<string>();
        var wrapper = frame["body"]!.AsObject();
        var body = wrapper["body"]!.AsObject();
        var request = start["body"]!.AsObject();
        var runId = request["body"]!["run_id"]!.GetValue<string>();
        var deadline = TelefonProtocolContract.Integer(plan["expires_ms"]);
        var flowDeadline = plan["outgoing_original_deadline"] is { } bound ? TelefonProtocolContract.Integer(bound) : deadline;
        if (request["content_mode"]?.GetValue<string>() != "two_way" ||
            !JsonNode.DeepEquals(wrapper["content_mode"], request["content_mode"]) ||
            !JsonNode.DeepEquals(wrapper["settings_sha256"], request["settings_sha256"]) ||
            body["run_id"]?.GetValue<string>() != runId || body["reply"]?.GetValue<bool>() != reply ||
            !JsonNode.DeepEquals(body["records_hash"], plan["records_hash"]) ||
            plan["original_sizes"] is not JsonObject { Count: > 0 } originals || now >= flowDeadline ||
            TelefonProtocolContract.Integer(frame["created_ms"]) > now || TelefonProtocolContract.Integer(frame["expires_ms"]) <= now)
            throw new InvalidOperationException("Original control is outside its outgoing leg, source book or request.");
        if (plan["acknowledged_count"]!.GetValue<int>() != plan["message_ids"]!.AsArray().Count)
            throw new IOException("The original requires all outgoing batch acknowledgements.");

        if (ackWritten is null)
        {
            if (!JsonNode.DeepEquals(ReadConnectionReceipt(db, tx, peerId, id, now, PersonalSyncContract.ConnectionDataKind, pendingBatch: true), frame))
                throw new InvalidOperationException("The exact outgoing original control is no longer current.");
            return false;
        }
        if (ackWritten == true)
        {
            ConfirmConnectionContentReceipt(db, tx, peerId, frame, now);
        }
        else
        {
            var prior = ReadConnectionReceipt(db, tx, peerId, id, now, PersonalSyncContract.ConnectionDataKind, pendingBatch: true);
            if (prior is not null)
            {
                if (!JsonNode.DeepEquals(prior, frame)) throw new InvalidDataException("Conflicting outgoing original control.");
                return true;
            }
            var aggregate = plan["records_hash"]!.GetValue<string>();
            var hashes = new JsonArray(originals.Select(entry => (JsonNode?)JsonValue.Create(entry.Key)).ToArray());
            flowDeadline = Math.Min(flowDeadline, TelefonProtocolContract.Integer(frame["expires_ms"]));
            plan["outgoing_original_deadline"] = flowDeadline;
            if (wrapper["kind"]?.GetValue<string>() == "personal_sync.attachment_request")
            {
                if (plan["outgoing_window"] is not null) throw new IOException("The previous outgoing original window is still active.");
                plan["outgoing_window"] = StageOutgoingOriginalWindow(db, tx, peerId, runId, aggregate, hashes, plan, frame,
                    now, deadline, reply, connectionContent: true, boundDeadline: flowDeadline);
            }
            else
            {
                var hash = body["sha256"]!.GetValue<string>();
                var transfer = RequireOutgoingOriginal(db, tx, peerId, runId, aggregate, hash, hashes, now, deadline, reply);
                var total = checked((int)TelefonProtocolContract.Integer(transfer["total_chunks"]));
                if (body["state"]?.GetValue<string>() != "complete" || body["error"]?.GetValue<string>() != "none")
                    throw new InvalidOperationException("An outgoing original requires a positive result.");
                if (ReplyChunkMask(plan, hash) != (1L << total) - 1)
                    throw new IOException("The original is still awaiting written chunk acknowledgements.");
                MarkScopedOriginalComplete(db, tx, peerId, runId, reply, aggregate, hash, "outgoing", deadline, now);
                var results = plan["outgoing_results"]?.AsObject() ?? new JsonObject();
                results.Add(hash, id);
                if (results.Parent is null) plan["outgoing_results"] = results;
            }
            WriteConnectionReceipt(db, tx, peerId, frame, now, "staged");
            WriteMeta(key, "personal_run", run, true, (db, tx));
        }
        if (requireCurrent() != authority) throw new InvalidOperationException("Outgoing original lost its native book or reader.");
        tx.Commit();
        return false;
    });

    internal JsonObject? NextConnectionContentOutgoingChunk(string peerId, JsonObject start, string authority, NativeBookSaveState book,
        long now, Func<string> requireCurrent, bool reply) => store.CommitConnectionContent<JsonObject?>(() =>
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction(deferred: true);
        var (_, _, plan) = ReadConnectionContentOutgoingPlan(db, tx, peerId, start, authority, book, now, requireCurrent, reply);
        return ReadConnectionContentOutgoingChunk(db, tx, peerId, start, plan, now, reply);
    });

    internal bool RecordConnectionContentOutgoingChunk(string peerId, JsonObject start, string authority, NativeBookSaveState book,
        JsonObject frame, long now, bool? acknowledged, Func<string> requireCurrent, bool reply) => store.CommitConnectionContent(() =>
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction(deferred: acknowledged is null);
        var (key, run, plan) = ReadConnectionContentOutgoingPlan(db, tx, peerId, start, authority, book, now, requireCurrent, reply);
        if (!JsonNode.DeepEquals(ReadConnectionContentOutgoingChunk(db, tx, peerId, start, plan, now, reply), frame))
            throw new InvalidOperationException("The exact outgoing original chunk is no longer current.");
        if (acknowledged is { } confirm)
        {
            var window = plan["outgoing_window"]!.AsObject();
            var id = frame["message_id"]!.GetValue<string>();
            if (confirm)
            {
                if (window["written_message_id"]?.GetValue<string>() != id)
                    throw new InvalidOperationException("The outgoing original chunk was not written.");
                using var remove = db.CreateCommand();
                remove.Transaction = tx;
                remove.CommandText = "DELETE FROM outbox WHERE peer_id=$peer AND message_id=$id AND transport_policy='connection_only'";
                remove.Parameters.AddWithValue("$peer", peerId);
                remove.Parameters.AddWithValue("$id", id);
                if (remove.ExecuteNonQuery() != 1) throw new InvalidOperationException("The exact outgoing chunk disappeared.");
                window.Remove("written_message_id");
                AcknowledgeScopedOutgoingChunk(plan);
            }
            else window["written_message_id"] = id;
            WriteMeta(key, "personal_run", run, true, (db, tx));
            if (requireCurrent() != authority) throw new InvalidOperationException("Outgoing original lost its native book or reader.");
            tx.Commit();
        }
        return acknowledged == true;
    });

    private JsonObject? ReadConnectionContentOutgoingChunk(SqliteConnection db, SqliteTransaction tx, string peerId, JsonObject start,
        JsonObject plan, long now, bool reply)
    {
        if (plan["outgoing_window"] is not JsonObject window) return null;
        var deadline = TelefonProtocolContract.Integer(window["expires_ms"]);
        var requestId = window["request_id"]!.GetValue<string>();
        if (now >= deadline || ReadConnectionReceipt(db, tx, peerId, requestId, now, PersonalSyncContract.ConnectionDataKind,
            acknowledgedBatch: true) is null) return null;
        var next = window["frames"]![0]!.AsObject();
        var frame = ReadConnectionContentOutgoingFrame(db, tx, peerId, start, plan, next["message_id"]!.GetValue<string>(),
            "personal_sync.attachment_chunk", deadline, now, reply);
        var body = frame["body"]!["body"]!.AsObject();
        if (!JsonNode.DeepEquals(body["sha256"], next["sha256"]) || !JsonNode.DeepEquals(body["index"], next["index"]))
            throw new InvalidDataException("The protected outgoing chunk contradicts its window.");
        return frame;
    }

    internal JsonObject? StageConnectionContentReplyReport(string peerId, JsonObject start, string authority, NativeBookSaveState book,
        string transport, long now, Func<string> requireCurrent) => store.CommitConnectionContent<JsonObject?>(() =>
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction();
        var (key, run, plan) = ReadConnectionContentOutgoingPlan(db, tx, peerId, start, authority, book, now, requireCurrent);
        var input = ReadConnectionContentReportInput(db, tx, peerId, start, run, plan, authority, now, requireCurrent);
        if (input is null || plan["report_acknowledged"]?.GetValue<bool>() == true) return null;
        if (plan["report_frame"] is JsonObject prior) return prior.DeepClone().AsObject();
        var envelope = start["body"]!.DeepClone().AsObject();
        var incoming = ScopedOriginalDescriptors(input.Batch.Records)
            .DistinctBy(item => item["sha256"]!.GetValue<string>(), StringComparer.Ordinal).ToArray();
        var outgoing = plan["original_sizes"]!.AsObject();
        var oversized = plan["oversized_skipped"]!.GetValue<int>();
        envelope["kind"] = "personal_sync.report";
        envelope["body"] = new JsonObject { ["format"] = input.Batch.Format, ["run_id"] = input.Batch.RunId,
            ["state"] = oversized == 0 ? "complete" : "partial", ["trigger"] = PersonalSyncContract.AutoConnectionTrigger,
            ["transport"] = transport, ["sent"] = plan["sent"]!.DeepClone(), ["received"] = CountRecords(input.Batch.Records),
            ["conflicts"] = plan["conflicts"]!.DeepClone(), ["oversized_skipped"] = oversized, ["attachments_omitted"] = 0,
            ["started_ms"] = start["created_ms"]!.DeepClone(), ["finished_ms"] = now, ["error"] = "none",
            ["attachments"] = new JsonObject { ["declared"] = outgoing.Count, ["requested"] = incoming.Length,
                ["sent"] = outgoing.Count, ["received"] = incoming.Length, ["reused"] = 0, ["preserved"] = 0, ["failed"] = 0,
                ["bytes"] = outgoing.Sum(item => TelefonProtocolContract.Integer(item.Value)) +
                    incoming.Sum(item => TelefonProtocolContract.Integer(item["size"])) },
            ["deletions"] = new JsonObject { ["pending"] = 0, ["deleted"] = 0, ["restored"] = 0, ["conflicts"] = 0,
                ["blocked"] = 0, ["trash"] = new JsonObject { ["notes"] = 0, ["tasks"] = 0, ["notebooks"] = 0, ["attachments"] = 0 } } };
        var deadline = plan["outgoing_original_deadline"] is { } bound ? Math.Min(input.Deadline, TelefonProtocolContract.Integer(bound)) : input.Deadline;
        var frame = new JsonObject { ["type"] = "message", ["v"] = 1, ["kind"] = PersonalSyncContract.ConnectionDataKind,
            ["message_id"] = Guid.NewGuid().ToString("D"), ["created_ms"] = now, ["expires_ms"] = deadline, ["body"] = envelope };
        TelefonMessageContract.ValidateMessage(frame, now, false, connectionContent: true);
        plan["report_frame"] = frame.DeepClone();
        WriteMeta(key, "personal_run", run, true, (db, tx));
        if (requireCurrent() != authority) throw new InvalidOperationException("Reply report lost its native book or reader.");
        tx.Commit();
        return frame;
    });

    internal bool RecordConnectionContentReplyReport(string peerId, JsonObject start, string authority, NativeBookSaveState book,
        JsonObject frame, long now, bool? acknowledged, Func<string> requireCurrent) => store.CommitConnectionContent(() =>
    {
        using var db = store.OpenDatabase(); db.Open(); using var tx = db.BeginTransaction(deferred: acknowledged is null);
        var (key, run, plan) = ReadConnectionContentOutgoingPlan(db, tx, peerId, start, authority, book, now, requireCurrent);
        if (plan["report_acknowledged"]?.GetValue<bool>() == true || !JsonNode.DeepEquals(plan["report_frame"], frame) ||
            TelefonProtocolContract.Integer(frame["expires_ms"]) <= now ||
            ReadConnectionContentReportInput(db, tx, peerId, start, run, plan, authority, now, requireCurrent) is null)
            throw new InvalidOperationException("The exact connection report is not current.");
        if (acknowledged is { } confirm)
        {
            if (confirm && plan["report_written"]?.GetValue<bool>() != true)
                throw new InvalidOperationException("The connection report was not written.");
            plan[confirm ? "report_acknowledged" : "report_written"] = true;
            WriteMeta(key, "personal_run", run, true, (db, tx));
            if (requireCurrent() != authority) throw new InvalidOperationException("Reply report lost its native book or reader.");
            tx.Commit();
        }
        return acknowledged == true;
    });

    private ConnectionContentBookInput? ReadConnectionContentReportInput(SqliteConnection db, SqliteTransaction tx, string peerId,
        JsonObject start, JsonObject run, JsonObject plan, string authority, long now, Func<string> requireCurrent)
    {
        var input = ReadConnectionContentBookInput(db, tx, peerId, start, run, authority, now, requireCurrent, includeData: false);
        var save = run["content_initial_save"]!;
        if (input is null || input.Deadline != TelefonProtocolContract.Integer(plan["expires_ms"]) ||
            save["message_id"]?.GetValue<string>() != input.Batch.PendingMessageId ||
            save["records_hash"]?.GetValue<string>() != input.Batch.RecordsHash ||
            save["commit_token"]?.GetValue<string>() != input.Batch.CommitToken) return null;
        return ConnectionContentIncomingResultsComplete(run, input, now) &&
            ConnectionContentOutgoingLegComplete(db, tx, peerId, input.Batch.RunId, plan, now, reply: true) ? input : null;
    }

    private static bool ConnectionContentIncomingResultsComplete(JsonObject run, ConnectionContentBookInput input, long now)
    {
        var resultKey = ConnectionContentResultKey(input.Batch.Reply);
        foreach (var descriptor in ScopedOriginalDescriptors(input.Batch.Records))
        {
            var result = run[resultKey]?[descriptor["sha256"]!.GetValue<string>()];
            if (result?["written"]?.GetValue<bool>() != true || result["ack_received"]?.GetValue<bool>() != true ||
                TelefonProtocolContract.Integer(result["frame"]?["expires_ms"]) <= now) return false;
        }
        return true;
    }

    private bool ConnectionContentOutgoingLegComplete(SqliteConnection db, SqliteTransaction tx, string peerId,
        string runId, JsonObject plan, long now, bool reply)
    {
        if (plan["acknowledged_count"]!.GetValue<int>() != plan["message_ids"]!.AsArray().Count ||
            plan["outgoing_window"] is not null || TelefonProtocolContract.Integer(plan["expires_ms"]) <= now ||
            plan["outgoing_original_deadline"] is { } bound && TelefonProtocolContract.Integer(bound) <= now) return false;
        foreach (var (hash, size) in plan["original_sizes"]!.AsObject())
        {
            if (plan["outgoing_results"]?[hash]?.GetValue<string>() is not { } id ||
                ReadConnectionReceipt(db, tx, peerId, id, now, PersonalSyncContract.ConnectionDataKind, acknowledgedBatch: true) is not { } result ||
                result["body"]?["kind"]?.GetValue<string>() != "personal_sync.attachment_result" ||
                result["body"]?["body"]?["sha256"]?.GetValue<string>() != hash ||
                result["body"]?["body"]?["reply"]?.GetValue<bool>() != reply) return false;
            var aggregate = plan["records_hash"]!.GetValue<string>();
            var transfer = LoadAttachmentMetadata(peerId, runId, reply, aggregate, hash, "outgoing", now, (db, tx));
            if (transfer["complete"]?.GetValue<bool>() != true || transfer["transport_policy"]?.GetValue<string>() != ConnectionOriginalPolicy ||
                !JsonNode.DeepEquals(transfer["size"], size)) return false;
        }
        return true;
    }
}
