using System.Text.Json.Nodes;
using System.Security.Cryptography;
using Microsoft.Data.Sqlite;

namespace MagnolieOrganizer.Windows;

internal sealed partial class TelefonConnection
{
    private JsonObject? sentConnectionGrants;
    private string? connectionContentRestoreEpoch;
    private JsonObject? incomingConnectionContentStart;
    private JsonObject? outgoingConnectionContentStart;
    private string? outgoingConnectionContentAuthority;
    private bool outgoingConnectionContentWritten, outgoingConnectionContentConfirmed;
    private long nextConnectionContentAttempt;
    private bool connectionContentBatchReceiptsChanged, incomingContentWindowAcknowledged;
    private JsonObject? incomingContentOriginalWindow;
    private long nextContentWindowAttempt;
    private ConnectionContentBookOffer? connectionContentBookOffer;
    private bool connectionContentBookWriteStarted;
    private bool connectionContentBookPending, emptyConnectionContentBookConfirmed;
    private bool connectionContentReplyNoWriteConfirmed;
    private bool emptyConnectionContentProjectionWriteStarted;
    private long nextConnectionContentBookAttempt;
    private volatile NativeBookSaveState? connectionContentSavedBook;
    private JsonObject? outgoingConnectionContentOriginalResult;
    private bool connectionContentOriginalResultsComplete;
    private long nextConnectionContentResultAttempt;
    private volatile NativeBookSaveState? connectionContentReplyBook;
    private volatile NativeBookSaveState? connectionContentInitialBook;
    private sealed record ConnectionContentInitialProjectionOffer(JsonObject Start, string Authority, NativeBookSaveState Book);
    private ConnectionContentInitialProjectionOffer? connectionContentInitialProjectionOffer;
    private bool connectionContentInitialProjectionWriteStarted;
    private NativeBookSaveState? connectionContentInitialProjectionSavedBook;
    private long nextConnectionContentInitialProjectionAttempt;
    internal Func<JsonObject, Task>? ConnectionContentInitialProjectionReady { get; set; }
    private JsonObject? outgoingConnectionContentBatch;
    private bool connectionContentBatchesComplete;
    private long nextConnectionContentBatchAttempt;
    private JsonObject? outgoingConnectionContentChunk;
    private bool connectionContentOutgoingWindowPending;
    private long nextConnectionContentOutgoingChunkAttempt;
    private JsonObject? outgoingConnectionContentReplyReport;
    private long nextConnectionContentReplyReportAttempt;
    private bool connectionContentReplyReportComplete;
    private sealed record ConnectionContentReplyProjection(NativeActorBookSnapshot Snapshot, IReadOnlyList<JsonObject> Batches,
        int Conflicts, int Oversized);
    private volatile ConnectionContentReplyProjection? connectionContentReplyProjection;
    private long nextConnectionContentProjectionAttempt;
    internal Func<Func<bool>, bool>? CommitOnConnectionContentReader { get; init; }
    internal Func<NativeBookSaveState?>? ConnectionContentBook { get; set; }
    private NativeBookSaveState? CurrentConnectionContentBook() =>
        ConnectionContentBook is { } openedOrSaved ? openedOrSaved() : ConnectionReplyBook?.Invoke();

    private static readonly string[] ConnectionContentModules = ["notes", "tasks"];

    private (JsonObject Binding, Dictionary<string, int[]> Formats) ConnectionContentOffer()
    {
        var sent = Volatile.Read(ref sentConnectionCapabilities);
        var grants = Volatile.Read(ref sentConnectionGrants);
        var local = SharedLocalCapabilities();
        if (!SharedControlsReady || CurrentConnectionReader?.Invoke(this) != true ||
            transport is not ("wifi" or "bluetooth") || sent is null || grants is null ||
            connectionContentRestoreEpoch is null ||
            TelefonProtocolContract.Integer(sent["revision"]) != store.CurrentOwnRevision("capabilities") ||
            TelefonProtocolContract.Integer(grants["revision"]) != store.CurrentOwnRevision("grants") ||
            connectionContentRestoreEpoch != store.ConnectionContentRestoreEpoch())
            throw new InvalidOperationException("Connection content controls are not current.");

        var remote = store.LoadPeers().SingleOrDefault(value => value.Id == peer.Id && value.State == "paired" &&
            value.PublicKey.SequenceEqual(peer.PublicKey));
        if (remote is null || remote.CapabilityRevision != Interlocked.Read(ref actorCapabilityRevision) ||
            remote.GrantRevision != Interlocked.Read(ref actorGrantRevision))
            throw new InvalidOperationException("Remote connection content controls are not current.");
        var settings = store.SharedSettings(peer.Id, peer.PublicKey) ?? throw new InvalidOperationException("No shared choices.");
        var selected = SharedSyncSettings.Effective(settings);
        var mode = selected["content_mode"]?.GetValue<string>();
        var hash = SharedSyncSettings.ConnectionContentHash(settings);
        if (selected["auto_mode"]?.GetValue<string>() != "connection" || mode is not ("two_way" or "phone_import") ||
            AcknowledgedContentSettings != hash || sentSharedSettings is null || receivedSharedSettings is null ||
            SharedSyncSettings.ConnectionContentHash(sentSharedSettings) != hash ||
            SharedSyncSettings.ConnectionContentHash(receivedSharedSettings) != hash)
            throw new InvalidOperationException("Connection content settings have not been agreed.");

        var localGrants = store.LocalGrants();
        var formats = new Dictionary<string, int[]>(StringComparer.Ordinal);
        foreach (var module in ConnectionContentModules)
        {
            var name = $"personal_{module}_sync";
            if (localGrants[name]?.GetValue<bool>() != true || grants["grants"]?[name]?.GetValue<bool>() != true ||
                remote.Grants[name]?.GetValue<bool>() != true) continue;
            var sources = new[] { local, sent["items"]!.AsObject(), remote.Capabilities };
            if (!sources.All(items => HasConnectionVersion(items, name, PersonalSyncContract.AutoConnectionVersion) &&
                HasConnectionVersion(items, name, PersonalSyncContract.ConnectionContentVersion))) continue;
            var supported = new[] { 3, 14 }.Where(format => sources.All(items => HasConnectionVersion(items, name, format))).ToArray();
            if (supported.Length > 0) formats.Add(module, supported);
        }
        return (new JsonObject {
            ["reader"] = actorSourceEpoch, ["transport"] = transport, ["peer"] = remote.Id,
            ["key"] = Convert.ToBase64String(remote.PublicKey), ["restore_epoch"] = connectionContentRestoreEpoch,
            ["remote_capabilities"] = remote.CapabilityRevision, ["remote_grants"] = remote.GrantRevision,
            ["local_capabilities"] = sent["revision"]!.DeepClone(), ["local_grants"] = grants["revision"]!.DeepClone(),
            ["settings_sha256"] = hash, ["content_mode"] = mode
        }, formats);
    }

    private static bool HasConnectionVersion(JsonObject items, string name, int version) =>
        items[name] is JsonObject capability && capability["available"]?.GetValue<bool>() == true &&
        capability["versions"] is JsonArray versions && versions.Any(value => TelefonProtocolContract.Integer(value) == version);

    private string ConnectionContentStartAuthority(JsonObject frame, bool outgoing)
    {
        var now = Now();
        if (AuthenticatedLocalId is not { } localId || (outgoing
            ? StringComparer.Ordinal.Compare(localId, peer.Id) >= 0 : StringComparer.Ordinal.Compare(peer.Id, localId) >= 0) ||
            scopedConnectionStarted || receivedConnectionRequestHash is not null ||
            TelefonProtocolContract.Integer(frame["created_ms"]) > now || TelefonProtocolContract.Integer(frame["expires_ms"]) <= now)
            throw new InvalidOperationException("This reader cannot start connection content in that role.");
        var (binding, formats) = ConnectionContentOffer();
        var envelope = frame["body"]!.AsObject();
        var request = envelope["body"]!.AsObject();
        var format = request["format"]!.GetValue<int>();
        if (!JsonNode.DeepEquals(binding["content_mode"], envelope["content_mode"]) ||
            !JsonNode.DeepEquals(binding["settings_sha256"], envelope["settings_sha256"]) ||
            request["modules"]!.AsArray().Any(value =>
                !formats.TryGetValue(value!.GetValue<string>(), out var supported) || !supported.Contains(format)))
            throw new InvalidOperationException("The connection content request exceeds the negotiated choice.");
        binding["frame_sha256"] = PersonalSyncContract.ProjectionHash(frame);
        binding["outgoing"] = outgoing;
        return PersonalSyncContract.ProjectionHash(binding);
    }

    private async Task HandleConnectionContentAsync(JsonObject frame)
    {
        try { TelefonMessageContract.ValidateMessage(frame, Now(), true, connectionContent: true); }
        catch (TelefonMessageException error)
        {
            if (!TelefonProtocolContract.IsUuidV4(error.MessageId)) throw;
            await SendPlainAsync(ConnectionContentAck(error.MessageId, "rejected", error.Error));
            return;
        }
        var id = frame["message_id"]!.GetValue<string>();
        var kind = frame["body"]?["kind"]?.GetValue<string>();
        if (kind == "personal_sync.batch")
        {
            await HandleConnectionContentIncomingBatchAsync(frame, id);
            return;
        }
        if (kind == "personal_sync.attachment_chunk")
        {
            await HandleConnectionContentOriginalChunkAsync(frame, id);
            return;
        }
        if (kind is "personal_sync.attachment_request" or "personal_sync.attachment_result")
        {
            await HandleConnectionContentOutgoingOriginalControlAsync(frame, id, kind == "personal_sync.attachment_request");
            return;
        }
        if (kind == "personal_sync.report")
        {
            await HandleConnectionContentIncomingReportAsync(frame, id);
            return;
        }
        if (kind != "personal_sync.request")
        {
            await SendPlainAsync(ConnectionContentAck(id, "rejected", "not_granted"));
            return;
        }
        string Current() => ConnectionContentStartAuthority(frame, outgoing: false);
        string authority;
        bool duplicate;
        await store.NotePolicyGate.WaitAsync(cancellation);
        try
        {
            var previous = incomingConnectionContentStart;
            if (previous is not null && !JsonNode.DeepEquals(previous, frame))
                throw new InvalidOperationException("The original reader already admitted a request.");
            authority = Current();
            duplicate = CommitConnectionContentStart(frame, authority,
                outgoing: false, allowInsert: previous is null, confirmed: false, Current);
            incomingConnectionContentStart = frame.DeepClone().AsObject();
        }
        catch (Exception error) when (error is InvalidOperationException or SqliteException)
        {
            await SendPlainAsync(ConnectionContentAck(id, "rejected", error is SqliteException ? "temporary_failure" : "not_granted"));
            return;
        }
        finally { store.NotePolicyGate.Release(); }
        try
        {
            await WritePlainAsync(ConnectionContentAck(id, duplicate ? "duplicate" : "accepted", "none"), () => {
                if (Current() != authority) throw new InvalidOperationException("Connection content authority changed before ACK.");
            });
        }
        catch (InvalidOperationException)
        {
            await SendPlainAsync(ConnectionContentAck(id, "rejected", "not_granted"));
            return;
        }
        try
        {
            CommitConnectionContentStart(frame, authority,
                outgoing: false, allowInsert: false, confirmed: true, Current);
        }
        catch (Exception error) when (error is InvalidOperationException or SqliteException)
        {
            // Only the exact request on this reader can recover a missing receipt.
        }
    }

    private static JsonObject ConnectionContentAck(string id, string status, string error) =>
        new() { ["type"] = "ack", ["message_id"] = id, ["status"] = status, ["error"] = error };

    private async Task HandleConnectionContentIncomingBatchAsync(JsonObject frame, string id)
    {
        var runs = new PersonalSyncStore(store);
        var envelope = frame["body"]!.AsObject();
        var batch = envelope["body"]!.AsObject();
        var runId = batch["run_id"]!.GetValue<string>();
        var reply = batch["reply"]!.GetValue<bool>();
        var start = reply ? outgoingConnectionContentStart : incomingConnectionContentStart;
        var initialBook = reply ? connectionContentInitialBook : null;
        string Current()
        {
            var now = Now();
            if (start is null || start["body"]?["body"]?["run_id"]?.GetValue<string>() != runId ||
                reply && (initialBook is null || !outgoingConnectionContentConfirmed) ||
                TelefonProtocolContract.Integer(frame["created_ms"]) > now ||
                TelefonProtocolContract.Integer(frame["expires_ms"]) <= now ||
                TelefonProtocolContract.Integer(frame["expires_ms"]) - TelefonProtocolContract.Integer(frame["created_ms"]) > 3_600_000 ||
                runs.LoadRun(peer.Id, runId, now) is not { Policy: "connection_only", Expired: false })
                throw new InvalidOperationException("The batch is outside the original connection content request.");
            return reply ? RequireConnectionContentReplyBook(start, initialBook!, outgoing: true) :
                ConnectionContentStartAuthority(start, outgoing: false);
        }
        try
        {
            var authority = Current();
            var duplicate = OnConnectionContentReader(() =>
                runs.StageConnectionContentIncomingBatch(peer.Id, frame, transport, Now(), authority, Current, initialBook));
            await WritePlainAsync(ConnectionContentAck(id, duplicate ? "duplicate" : "accepted", "none"), () => {
                if (Current() != authority) throw new InvalidOperationException("Connection content changed before batch ACK.");
            });
            try
            {
                if (OnConnectionContentReader(() => runs.ConfirmConnectionContentIncomingBatchAck(peer.Id, frame, Now(), authority,
                    Current, initialBook)))
                {
                    connectionContentBatchReceiptsChanged = true;
                    connectionContentBookPending = true;
                    nextConnectionContentBookAttempt = 0;
                }
            }
            catch (Exception error) when (error is InvalidOperationException or InvalidDataException or SqliteException or CryptographicException or TimeoutException) { }
        }
        catch (Exception error) when (error is InvalidOperationException or InvalidDataException or SqliteException or CryptographicException or TimeoutException)
        {
            var reason = error is SqliteException or TimeoutException ? "temporary_failure" : error is InvalidDataException ? "invalid_schema" : "not_granted";
            await SendPlainAsync(ConnectionContentAck(id, "rejected", reason));
        }
    }

    private bool OnConnectionContentReader(Func<bool> action) =>
        CommitOnConnectionContentReader is { } originalReader ? originalReader(action) : action();

    internal ConnectionContentBookOffer? PrepareConnectionContentBook(NativeBookSaveState book)
    {
        if (connectionContentBookWriteStarted || connectionContentReplyNoWriteConfirmed ||
            ConnectionContentIncomingSource() is not { } source) return null;
        var (frame, initialBook, reply) = source;
        if (initialBook is not null && initialBook != book) return null;
        var runs = new PersonalSyncStore(store);
        string Current() => RequireConnectionContentIncomingSource(frame, initialBook);
        var authority = Current();
        var input = runs.ReadConnectionContentBookInput(peer.Id, frame, authority, Now(), Current, includeData: true, initialBook);
        if (input is null) return null;
        if (CurrentConnectionContentBook() != book)
            throw new InvalidOperationException("The current native book changed.");
        if (input.Batch.Records.Count == 0)
        {
            OnConnectionContentReader(() =>
            {
                if (CurrentConnectionContentBook() != book)
                    throw new InvalidOperationException("The current native book changed.");
                runs.RecordConnectionContentIncomingSave(peer.Id, frame, authority, Now(), input, book, book, Current);
                return true;
            });
            if (reply)
            {
                connectionContentReplyNoWriteConfirmed = true;
                return null;
            }
            emptyConnectionContentBookConfirmed = true;
            connectionContentBookOffer = new ConnectionContentBookOffer(frame, authority, input, book);
            connectionContentOriginalResultsComplete = true;
            connectionContentSavedBook = book;
            return null;
        }
        return connectionContentBookOffer = new ConnectionContentBookOffer(frame, authority, input, book);
    }

    private async Task TryOfferConnectionContentBookAsync()
    {
        if (!connectionContentBookPending || connectionContentBookWriteStarted || connectionContentReplyNoWriteConfirmed ||
            connectionContentReplyProjection is not null || connectionContentReplyBook is not null ||
            ScopedConnectionBatchReady is not { } deliver || Environment.TickCount64 < nextConnectionContentBookAttempt ||
            CurrentConnectionContentBook() is not { } book) return;
        nextConnectionContentBookAttempt = Environment.TickCount64 + 10_000;
        try
        {
            ConnectionContentBookOffer? offer = null;
            OnConnectionContentReader(() =>
            {
                if (!emptyConnectionContentBookConfirmed) offer = PrepareConnectionContentBook(book);
                if (emptyConnectionContentBookConfirmed && connectionContentSavedBook == book && connectionContentBookOffer is { } empty &&
                    empty.Input.Deadline > Now() && RequireConnectionContentReplyBook(empty.Frame, book) == empty.Authority) offer = empty;
                return offer is not null;
            });
            if (offer is null) return;
            var batch = offer.Input.Batch;
            var envelope = offer.Frame["body"]!.AsObject();
            var body = new JsonObject { ["format"] = batch.Format, ["run_id"] = batch.RunId, ["records"] = batch.Records.DeepClone(),
                ["requested_modules"] = envelope["body"]!["modules"]!.DeepClone(), ["reply"] = batch.Reply };
            if (offer.Input.AttachmentData.Count > 0) body["attachment_data"] = offer.Input.AttachmentData.DeepClone();
            await deliver(new JsonObject { ["device_id"] = peer.Id, ["transport"] = transport,
                ["pending_message_id"] = batch.PendingMessageId, ["commit_token"] = batch.CommitToken,
                ["expires_ms"] = offer.Input.Deadline, ["connection_content_mode"] = envelope["content_mode"]!.DeepClone(),
                ["connection_book_sha256"] = book.Sha256, ["connection_empty"] = batch.Records.Count == 0,
                ["connection_book_opened"] = book.Sequence == 0,
                ["content_scope_fingerprint"] = TelefonCrypto.Fingerprint(peer.PublicKey),
                ["body"] = body });
        }
        catch (Exception error) when (error is IOException or InvalidDataException or InvalidOperationException or
            OperationCanceledException or TimeoutException or SqliteException) { }
    }

    internal bool WriteConnectionContentBook(string messageId, string token, NativeBookSaveState before,
        JsonObject candidate, string text, Action<string> writer, Func<NativeBookSaveState?> currentBook) =>
        store.CommitConnectionContent(() =>
    {
        var offer = connectionContentBookOffer;
        if (offer is null || offer.Input.Batch.PendingMessageId != messageId) return false;
        var reply = offer.Input.Batch.Reply;
        string Current() => ConnectionContentStartAuthority(offer.Frame, outgoing: reply);
        if (connectionContentBookWriteStarted || offer.Input.Batch.CommitToken != token || offer.Book != before ||
            reply && connectionContentInitialBook != before || currentBook() != before || Current() != offer.Authority)
            throw new InvalidOperationException("The protected connection book or commit token changed.");
        var runs = new PersonalSyncStore(store);
        var input = runs.ReadConnectionContentBookInput(peer.Id, offer.Frame, offer.Authority, Now(),
            () => currentBook() == before ? Current() : "", includeData: false, initialBook: reply ? before : null);
        if (input is null || input.Batch.CommitToken != token || input.Batch.PendingMessageId != messageId ||
            input.Deadline != offer.Input.Deadline)
            throw new InvalidOperationException("The original connection book input is no longer available.");
        PersonalSyncStore.VerifyConnectionContentBookCandidate(input, candidate);
        if (currentBook() != before || Current() != offer.Authority)
            throw new InvalidOperationException("The connection content book changed before the write.");
        connectionContentBookWriteStarted = true;
        writer(text);
        var saved = currentBook();
        if (saved is null || saved.BookSource != before.BookSource || saved.Sequence != checked(before.Sequence + 1) ||
            saved.Sha256 != BaumSyncSnapshot.Hash(text))
            throw new InvalidOperationException("The native writer did not confirm the exact connection content book.");
        runs.RecordConnectionContentIncomingSave(peer.Id, offer.Frame, offer.Authority, Now(), input, before, saved,
            () => currentBook() == saved ? Current() : "");
        // Publish after the durable receipt. The reader only needs the proof,
        // not another in-memory copy of the delivered attachment bytes.
        connectionContentBookOffer = offer with { Input = input };
        connectionContentSavedBook = saved;
        return true;
    });

    internal void WriteEmptyConnectionContentReplySource(string messageId, string token, NativeBookSaveState before,
        JsonObject previous, JsonObject candidate, string text, Action<string> writer, Func<NativeBookSaveState?> currentBook)
    {
        store.CommitConnectionContent(() =>
        {
            if (!emptyConnectionContentBookConfirmed || emptyConnectionContentProjectionWriteStarted ||
                connectionContentSavedBook != before || connectionContentBookOffer is not { } offer ||
                offer.Book != before || offer.Input.Batch.PendingMessageId != messageId || offer.Input.Batch.CommitToken != token ||
                connectionContentReplyProjection is not null || connectionContentReplyBook is not null)
                throw new InvalidOperationException("No empty incoming batch owns the reply projection write.");
            string Current() => ConnectionContentStartAuthority(offer.Frame, outgoing: false);
            var runs = new PersonalSyncStore(store);
            runs.RequireEmptyConnectionReplySource(peer.Id, offer, before, Now(), Current);
            PersonalSyncStore.VerifyConnectionContentProjectionSave(offer.Frame, previous, candidate);
            var hash = BaumSyncSnapshot.Hash(text);
            if (hash == before.Sha256 || currentBook() != before || Current() != offer.Authority)
                throw new InvalidOperationException("The exact reply projection write is unavailable.");
            emptyConnectionContentProjectionWriteStarted = true;
            writer(text);
            var saved = currentBook();
            if (saved is null || saved.BookSource != before.BookSource || saved.Sequence != checked(before.Sequence + 1) || saved.Sha256 != hash)
                throw new InvalidOperationException("The native writer did not confirm the reply projection.");
            runs.RecordEmptyConnectionReplySource(peer.Id, offer, before, saved, Now(), () => currentBook() == saved ? Current() : "");
            connectionContentSavedBook = saved;
            return true;
        });
    }

    private string RequireConnectionContentResultBook(ConnectionContentBookOffer offer, NativeBookSaveState book)
    {
        if (CurrentConnectionContentBook() != book || !ReferenceEquals(connectionContentBookOffer, offer))
            throw new InvalidOperationException("The native original book changed before its result.");
        return ConnectionContentStartAuthority(offer.Frame, outgoing: offer.Input.Batch.Reply);
    }

    internal IReadOnlyList<string> StageConnectionContentReply(NativeActorBookSnapshot snapshot, IReadOnlyList<JsonObject> batches,
        int conflicts = 0, int oversized = 0)
    {
        var start = incomingConnectionContentStart ?? throw new InvalidOperationException("No original incoming request.");
        string Current() => RequireConnectionContentReplyBook(start, snapshot.SavedBook);
        IReadOnlyList<string> ids = [];
        OnConnectionContentReader(() =>
        {
            ids = new PersonalSyncStore(store).StageConnectionContentReply(peer.Id, start, Current(), snapshot.SavedBook,
                snapshot.Text, batches, Now(), Current, conflicts, oversized);
            connectionContentReplyBook = snapshot.SavedBook;
            return true;
        });
        return ids;
    }

    internal void QueueConnectionContentReplyProjection(string messageId, string token, NativeActorBookSnapshot snapshot,
        IReadOnlyList<JsonObject> batches, int conflicts, int oversized)
    {
        if (connectionContentSavedBook != snapshot.SavedBook || connectionContentBookOffer is not { } offer ||
            offer.Input.Batch.PendingMessageId != messageId || offer.Input.Batch.CommitToken != token ||
            RequireConnectionContentReplyBook(offer.Frame, snapshot.SavedBook) != offer.Authority ||
            connectionContentReplyProjection is not null || connectionContentReplyBook is not null)
            throw new InvalidOperationException("The connection reply has no unused original book receipt.");
        PersonalSyncStore.VerifyConnectionContentReplyProjection(offer.Frame, snapshot.Text, batches);
        connectionContentReplyProjection = new ConnectionContentReplyProjection(snapshot,
            batches.Select(batch => batch.DeepClone().AsObject()).ToArray(), conflicts, oversized);
    }

    private void TryStageConnectionContentReplyProjection()
    {
        if (!connectionContentOriginalResultsComplete || connectionContentReplyProjection is not { } projection ||
            Environment.TickCount64 < nextConnectionContentProjectionAttempt) return;
        nextConnectionContentProjectionAttempt = Environment.TickCount64 + 10_000;
        try
        {
            OnConnectionContentReader(() =>
            {
                StageConnectionContentReply(projection.Snapshot, projection.Batches, projection.Conflicts, projection.Oversized);
                connectionContentReplyProjection = null;
                return true;
            });
        }
        catch (SqliteException) { } // The same candidate can be retried on this reader.
        catch (Exception error) when (error is InvalidOperationException or InvalidDataException or CryptographicException)
        {
            connectionContentReplyProjection = null;
        }
    }

    private string RequireConnectionContentReplyBook(JsonObject start, NativeBookSaveState book, bool outgoing = false)
    {
        if (CurrentConnectionContentBook() != book)
            throw new InvalidOperationException("The connection content source book is no longer current.");
        return ConnectionContentStartAuthority(start, outgoing);
    }

    private (JsonObject Start, NativeBookSaveState Book, bool Reply)? ConnectionContentBatchSource()
    {
        if (connectionContentReplyBook is { } replyBook && incomingConnectionContentStart is { } incoming)
            return (incoming, replyBook, true);
        if (connectionContentInitialBook is { } initialBook && outgoingConnectionContentStart is { } outgoing)
            return (outgoing, initialBook, false);
        return null;
    }

    private async Task TrySendConnectionContentBatchAsync()
    {
        if (connectionContentBatchesComplete || Environment.TickCount64 < nextConnectionContentBatchAttempt ||
            ConnectionContentBatchSource() is not { } source) return;
        var (start, book, reply) = source;
        var runs = new PersonalSyncStore(store);
        string Current() => RequireConnectionContentReplyBook(start, book, outgoing: !reply);
        nextConnectionContentBatchAttempt = Environment.TickCount64 + 10_000;
        try
        {
            var authority = Current();
            JsonObject? pending = null;
            OnConnectionContentReader(() => (pending = runs.NextConnectionContentOutgoingBatch(peer.Id, start, authority, book, Now(), Current, reply)) is not null);
            if (pending is not { } frame)
            {
                connectionContentBatchesComplete = true;
                return;
            }
            outgoingConnectionContentBatch = frame;
            await WritePlainAsync(frame, () => OnConnectionContentReader(() =>
                runs.RecordConnectionContentOutgoingBatch(peer.Id, start, authority, book, frame, Now(), acknowledged: null, Current, reply)));
            OnConnectionContentReader(() =>
                runs.RecordConnectionContentOutgoingBatch(peer.Id, start, authority, book, frame, Now(), acknowledged: false, Current, reply));
        }
        catch (Exception error) when (error is InvalidOperationException or InvalidDataException or SqliteException or TelefonMessageException or CryptographicException) { }
    }

    private bool ObserveConnectionContentBatchAck(string id, string status, string error)
    {
        if (outgoingConnectionContentBatch is not { } frame || frame["message_id"]?.GetValue<string>() != id) return false;
        if (status is not ("accepted" or "duplicate") || error != "none" ||
            ConnectionContentBatchSource() is not { } source) return true;
        var (start, book, reply) = source;
        try
        {
            var runs = new PersonalSyncStore(store);
            string Current() => RequireConnectionContentReplyBook(start, book, outgoing: !reply);
            if (OnConnectionContentReader(() => runs.RecordConnectionContentOutgoingBatch(peer.Id, start, Current(), book, frame, Now(),
                acknowledged: true, Current, reply)))
            {
                outgoingConnectionContentBatch = null;
                nextConnectionContentBatchAttempt = 0;
            }
        }
        catch (Exception failure) when (failure is InvalidOperationException or InvalidDataException or SqliteException or TelefonMessageException or CryptographicException) { }
        return true;
    }

    private async Task HandleConnectionContentOutgoingOriginalControlAsync(JsonObject frame, string id, bool request)
    {
        if (ConnectionContentBatchSource() is not { } source)
        {
            await SendPlainAsync(ConnectionContentAck(id, "rejected", "not_granted"));
            return;
        }
        var (start, book, reply) = source;
        var runs = new PersonalSyncStore(store);
        string Current() => RequireConnectionContentReplyBook(start, book, outgoing: !reply);
        string authority;
        bool duplicate;
        try
        {
            authority = Current();
            duplicate = OnConnectionContentReader(() => runs.RecordConnectionContentOutgoingOriginalControl(peer.Id, start, authority,
                book, frame, Now(), ackWritten: false, Current, reply));
        }
        catch (Exception error) when (error is InvalidOperationException or InvalidDataException or SqliteException or IOException or CryptographicException)
        {
            var reason = error is InvalidDataException ? "invalid_schema" : error is SqliteException or IOException ? "temporary_failure" : "not_granted";
            await SendPlainAsync(ConnectionContentAck(id, "rejected", reason));
            return;
        }
        try
        {
            await WritePlainAsync(ConnectionContentAck(id, duplicate ? "duplicate" : "accepted", "none"), () =>
                OnConnectionContentReader(() => runs.RecordConnectionContentOutgoingOriginalControl(peer.Id, start, authority,
                    book, frame, Now(), ackWritten: null, Current, reply)));
        }
        catch (Exception error) when (error is InvalidOperationException or InvalidDataException or SqliteException or CryptographicException)
        {
            await SendPlainAsync(ConnectionContentAck(id, "rejected", "not_granted"));
            return;
        }
        try
        {
            OnConnectionContentReader(() => runs.RecordConnectionContentOutgoingOriginalControl(peer.Id, start, authority,
                book, frame, Now(), ackWritten: true, Current, reply));
            if (request && !connectionContentOutgoingWindowPending)
            {
                connectionContentOutgoingWindowPending = true;
                nextConnectionContentOutgoingChunkAttempt = 0;
            }
            if (!request && reply) nextConnectionContentReplyReportAttempt = 0;
        }
        catch (Exception error) when (error is InvalidOperationException or InvalidDataException or SqliteException or IOException or CryptographicException) { }
    }

    private async Task TrySendConnectionContentOutgoingChunkAsync()
    {
        if (!connectionContentOutgoingWindowPending || Environment.TickCount64 < nextConnectionContentOutgoingChunkAttempt ||
            ConnectionContentBatchSource() is not { } source) return;
        var (start, book, reply) = source;
        var runs = new PersonalSyncStore(store);
        string Current() => RequireConnectionContentReplyBook(start, book, outgoing: !reply);
        nextConnectionContentOutgoingChunkAttempt = Environment.TickCount64 + 10_000;
        try
        {
            var authority = Current();
            JsonObject? pending = null;
            OnConnectionContentReader(() => (pending = runs.NextConnectionContentOutgoingChunk(peer.Id, start, authority, book, Now(), Current, reply)) is not null);
            if (pending is not { } frame)
            {
                connectionContentOutgoingWindowPending = false;
                return;
            }
            outgoingConnectionContentChunk = frame;
            await WritePlainAsync(frame, () => OnConnectionContentReader(() =>
                runs.RecordConnectionContentOutgoingChunk(peer.Id, start, authority, book, frame, Now(), acknowledged: null, Current, reply)));
            OnConnectionContentReader(() =>
                runs.RecordConnectionContentOutgoingChunk(peer.Id, start, authority, book, frame, Now(), acknowledged: false, Current, reply));
        }
        catch (Exception error) when (error is InvalidOperationException or InvalidDataException or SqliteException or TelefonMessageException or CryptographicException) { }
    }

    private bool ObserveConnectionContentOutgoingChunkAck(string id, string status, string error)
    {
        if (outgoingConnectionContentChunk is not { } frame || frame["message_id"]?.GetValue<string>() != id) return false;
        if (status is not ("accepted" or "duplicate") || error != "none" ||
            ConnectionContentBatchSource() is not { } source) return true;
        var (start, book, reply) = source;
        try
        {
            var runs = new PersonalSyncStore(store);
            string Current() => RequireConnectionContentReplyBook(start, book, outgoing: !reply);
            if (OnConnectionContentReader(() => runs.RecordConnectionContentOutgoingChunk(peer.Id, start, Current(), book, frame, Now(),
                acknowledged: true, Current, reply)))
            {
                outgoingConnectionContentChunk = null;
                nextConnectionContentOutgoingChunkAttempt = 0;
            }
        }
        catch (Exception failure) when (failure is InvalidOperationException or InvalidDataException or SqliteException or TelefonMessageException or CryptographicException) { }
        return true;
    }

    private async Task HandleConnectionContentIncomingReportAsync(JsonObject frame, string id)
    {
        if (!outgoingConnectionContentConfirmed || outgoingConnectionContentStart is not { } start ||
            connectionContentInitialBook is not { } initialBook)
        {
            await SendPlainAsync(ConnectionContentAck(id, "rejected", "not_granted"));
            return;
        }
        var replyBook = connectionContentReplyNoWriteConfirmed ? initialBook : connectionContentSavedBook;
        if (replyBook is null)
        {
            await SendPlainAsync(ConnectionContentAck(id, "rejected", "temporary_failure"));
            return;
        }
        var runs = new PersonalSyncStore(store);
        string Current() => RequireConnectionContentReplyBook(start, replyBook, outgoing: true);
        string authority;
        bool Record(string binding, bool? ackWritten) => OnConnectionContentReader(() =>
            runs.RecordConnectionContentIncomingReport(peer.Id, start, binding, initialBook, replyBook, frame,
                transport, Now(), ackWritten, Current));
        try
        {
            authority = Current();
            var duplicate = Record(authority, ackWritten: false);
            await WritePlainAsync(ConnectionContentAck(id, duplicate ? "duplicate" : "accepted", "none"),
                () => Record(authority, ackWritten: null));
        }
        catch (Exception error) when (error is InvalidOperationException or InvalidDataException or SqliteException or CryptographicException or TimeoutException)
        {
            var reason = error is SqliteException or TimeoutException ? "temporary_failure" : error is InvalidDataException ? "invalid_schema" : "not_granted";
            await SendPlainAsync(ConnectionContentAck(id, "rejected", reason));
            return;
        }
        try
        {
            if (Record(authority, ackWritten: true))
                PersonalSuccessConfirmed?.Invoke(this, frame["body"]!["body"]!.AsObject());
        }
        catch (Exception error) when (error is InvalidOperationException or InvalidDataException or SqliteException or CryptographicException or TimeoutException)
        {
            // Only an exact replay on this reader can recover a missing written ACK receipt.
        }
    }

    private async Task TrySendConnectionContentReplyReportAsync()
    {
        if (!connectionContentBatchesComplete || connectionContentReplyReportComplete ||
            connectionContentReplyBook is not { } book || incomingConnectionContentStart is not { } start ||
            Environment.TickCount64 < nextConnectionContentReplyReportAttempt) return;
        var runs = new PersonalSyncStore(store);
        string Current() => RequireConnectionContentReplyBook(start, book);
        nextConnectionContentReplyReportAttempt = Environment.TickCount64 + 10_000;
        try
        {
            var authority = Current();
            JsonObject? pending = null;
            OnConnectionContentReader(() => (pending = runs.StageConnectionContentReplyReport(peer.Id, start, authority, book,
                transport, Now(), Current)) is not null);
            if (pending is not { } frame) return;
            outgoingConnectionContentReplyReport = frame;
            await WritePlainAsync(frame, () => OnConnectionContentReader(() =>
                runs.RecordConnectionContentReplyReport(peer.Id, start, authority, book, frame, Now(), acknowledged: null, Current)));
            OnConnectionContentReader(() =>
                runs.RecordConnectionContentReplyReport(peer.Id, start, authority, book, frame, Now(), acknowledged: false, Current));
        }
        catch (Exception error) when (error is InvalidOperationException or InvalidDataException or SqliteException or TelefonMessageException or CryptographicException) { }
    }

    private bool ObserveConnectionContentReplyReportAck(string id, string status, string error)
    {
        if (outgoingConnectionContentReplyReport is not { } frame || frame["message_id"]?.GetValue<string>() != id) return false;
        if (status is not ("accepted" or "duplicate") || error != "none" ||
            connectionContentReplyBook is not { } book || incomingConnectionContentStart is not { } start) return true;
        try
        {
            var runs = new PersonalSyncStore(store);
            string Current() => RequireConnectionContentReplyBook(start, book);
            if (OnConnectionContentReader(() => runs.RecordConnectionContentReplyReport(peer.Id, start, Current(), book, frame, Now(),
                acknowledged: true, Current)))
            {
                connectionContentReplyReportComplete = true;
                outgoingConnectionContentReplyReport = null;
                var report = frame["body"]!["body"]!.AsObject();
                if (report["state"]?.GetValue<string>() == "complete") PersonalSuccessConfirmed?.Invoke(this, report);
            }
        }
        catch (Exception failure) when (failure is InvalidOperationException or InvalidDataException or SqliteException or TelefonMessageException or CryptographicException) { }
        return true;
    }

    private async Task TrySendConnectionContentOriginalResultAsync()
    {
        if (connectionContentSavedBook is not { } book || connectionContentBookOffer is not { } offer ||
            connectionContentOriginalResultsComplete || Environment.TickCount64 < nextConnectionContentResultAttempt) return;
        var runs = new PersonalSyncStore(store);
        string Current() => RequireConnectionContentResultBook(offer, book);
        nextConnectionContentResultAttempt = Environment.TickCount64 + 10_000;
        try
        {
            JsonObject? pending = null;
            OnConnectionContentReader(() => (pending = runs.StageConnectionContentOriginalResult(peer.Id, offer, book, Now(), Current)) is not null);
            if (pending is not { } frame)
            {
                connectionContentOriginalResultsComplete = true;
                return;
            }
            outgoingConnectionContentOriginalResult = frame;
            await WritePlainAsync(frame, () => OnConnectionContentReader(() =>
                runs.RecordConnectionContentOriginalResult(peer.Id, offer, book, frame, Now(), acknowledged: null, Current)));
            OnConnectionContentReader(() =>
                runs.RecordConnectionContentOriginalResult(peer.Id, offer, book, frame, Now(), acknowledged: false, Current));
        }
        catch (Exception error) when (error is InvalidOperationException or InvalidDataException or SqliteException) { }
    }

    private bool ObserveConnectionContentOriginalResultAck(string id, string status, string error)
    {
        if (outgoingConnectionContentOriginalResult is not { } frame || frame["message_id"]?.GetValue<string>() != id) return false;
        if (status is not ("accepted" or "duplicate") || error != "none" ||
            connectionContentSavedBook is not { } book || connectionContentBookOffer is not { } offer) return true;
        try
        {
            var runs = new PersonalSyncStore(store);
            if (OnConnectionContentReader(() => runs.RecordConnectionContentOriginalResult(peer.Id, offer, book, frame, Now(),
                acknowledged: true, () => RequireConnectionContentResultBook(offer, book))))
            {
                outgoingConnectionContentOriginalResult = null;
                nextConnectionContentResultAttempt = 0;
            }
        }
        catch (Exception failure) when (failure is InvalidOperationException or InvalidDataException or SqliteException) { }
        return true;
    }

    private (JsonObject Start, NativeBookSaveState? InitialBook, bool Reply)? ConnectionContentIncomingSource()
    {
        if (incomingConnectionContentStart is { } incoming) return (incoming, null, false);
        if (outgoingConnectionContentConfirmed && outgoingConnectionContentStart is { } outgoing &&
            connectionContentInitialBook is { } book) return (outgoing, book, true);
        return null;
    }

    private string RequireConnectionContentIncomingSource(JsonObject start, NativeBookSaveState? initialBook) =>
        initialBook is null ? ConnectionContentStartAuthority(start, outgoing: false) :
            RequireConnectionContentReplyBook(start, initialBook, outgoing: true);

    private async Task TrySendConnectionContentOriginalWindowAsync()
    {
        if (incomingContentWindowAcknowledged ||
            !connectionContentBatchReceiptsChanged && incomingContentOriginalWindow is null ||
            Environment.TickCount64 < nextContentWindowAttempt || ConnectionContentIncomingSource() is not { } source) return;
        var (start, initialBook, reply) = source;
        var runs = new PersonalSyncStore(store);
        string Current() => RequireConnectionContentIncomingSource(start, initialBook);
        try
        {
            var authority = Current();
            var window = incomingContentOriginalWindow;
            if (window is null)
            {
                OnConnectionContentReader(() =>
                    (window = runs.StageConnectionContentOriginalWindow(peer.Id, start, authority, Now(), Current, reply)) is not null);
                connectionContentBatchReceiptsChanged = false;
                if (window is null) return;
                incomingContentOriginalWindow = window;
            }
            nextContentWindowAttempt = Environment.TickCount64 + 10_000;
            await WritePlainAsync(window, () => OnConnectionContentReader(() =>
                runs.RecordConnectionContentOriginalWindow(peer.Id, start, window, authority, Now(), acknowledged: null, Current, reply)));
            OnConnectionContentReader(() => store.CommitConnectionContent(() =>
                runs.RecordConnectionContentOriginalWindow(peer.Id, start, window, authority, Now(), acknowledged: false, Current, reply)));
        }
        catch (Exception error) when (error is InvalidOperationException or InvalidDataException or SqliteException) { }
    }

    private bool ObserveConnectionContentOriginalWindowAck(string id, string status, string error)
    {
        if (ConnectionContentIncomingSource() is not { } source || incomingContentOriginalWindow is not { } window ||
            window["message_id"]?.GetValue<string>() != id) return false;
        if (incomingContentWindowAcknowledged || status is not ("accepted" or "duplicate") || error != "none") return true;
        var runs = new PersonalSyncStore(store);
        var (start, initialBook, reply) = source;
        string Current() => RequireConnectionContentIncomingSource(start, initialBook);
        try
        {
            var authority = Current();
            incomingContentWindowAcknowledged = OnConnectionContentReader(() => store.CommitConnectionContent(() =>
                runs.RecordConnectionContentOriginalWindow(peer.Id, start, window, authority, Now(), acknowledged: true, Current, reply)));
        }
        catch (Exception failure) when (failure is InvalidOperationException or InvalidDataException or SqliteException) { }
        return true;
    }

    private async Task HandleConnectionContentOriginalChunkAsync(JsonObject frame, string id)
    {
        if (ConnectionContentIncomingSource() is not { } source)
        {
            await SendPlainAsync(ConnectionContentAck(id, "rejected", "not_granted"));
            return;
        }
        var (start, initialBook, reply) = source;
        var runs = new PersonalSyncStore(store);
        string Current()
        {
            var now = Now();
            var runId = frame["body"]!["body"]!["run_id"]!.GetValue<string>();
            if (start["body"]?["body"]?["run_id"]?.GetValue<string>() != runId ||
                frame["body"]?["body"]?["reply"]?.GetValue<bool>() != reply ||
                runs.LoadRun(peer.Id, runId, now) is not { Policy: "connection_only", Expired: false } ||
                TelefonProtocolContract.Integer(frame["expires_ms"]) <= now)
                throw new InvalidOperationException("The original chunk has no current request.");
            return RequireConnectionContentIncomingSource(start, initialBook);
        }
        try
        {
            var authority = Current();
            var duplicate = OnConnectionContentReader(() =>
                runs.StageConnectionContentOriginalChunk(peer.Id, start, frame, authority, Now(), Current, reply));
            await WritePlainAsync(ConnectionContentAck(id, duplicate ? "duplicate" : "accepted", "none"), () => {
                if (Current() != authority) throw new InvalidOperationException("Original chunk lost its reader before ACK.");
            });
            try
            {
                if (OnConnectionContentReader(() => runs.ConfirmConnectionContentOriginalChunkAck(peer.Id, start, frame, authority, Now(), Current, reply)))
                {
                    incomingContentOriginalWindow = null;
                    incomingContentWindowAcknowledged = false;
                    connectionContentBatchReceiptsChanged = true;
                    nextConnectionContentBookAttempt = 0;
                    nextContentWindowAttempt = 0;
                }
            }
            catch (Exception error) when (error is InvalidOperationException or InvalidDataException or SqliteException) { }
        }
        catch (Exception error) when (error is InvalidOperationException or InvalidDataException or SqliteException)
        {
            var reason = error is SqliteException ? "temporary_failure" : error is InvalidDataException ? "invalid_schema" : "not_granted";
            await SendPlainAsync(ConnectionContentAck(id, "rejected", reason));
        }
    }

    private bool CommitConnectionContentStart(JsonObject frame, string authority, bool outgoing,
        bool allowInsert, bool confirmed, Func<string> requireCurrent)
    {
        return OnConnectionContentReader(() => new PersonalSyncStore(store).StageConnectionContentStart(peer.Id, frame, authority, Now(),
            outgoing, allowInsert, confirmed, requireCurrent));
    }

    private async Task TrySendConnectionContentStartAsync()
    {
        if (AuthenticatedLocalId is not { } localId || StringComparer.Ordinal.Compare(localId, peer.Id) >= 0 ||
            outgoingConnectionContentConfirmed || Environment.TickCount64 < nextConnectionContentAttempt ||
            connectionContentRestoreEpoch is null || sentConnectionCapabilities is null || sentConnectionGrants is null) return;
        await store.NotePolicyGate.WaitAsync(cancellation);
        try
        {
            var frame = outgoingConnectionContentStart ?? BuildConnectionContentStart();
            if (frame is null) return;
            var authority = ConnectionContentStartAuthority(frame, outgoing: true);
            if (outgoingConnectionContentAuthority is not null && outgoingConnectionContentAuthority != authority) return;
            CommitConnectionContentStart(frame, authority, outgoing: true,
                allowInsert: outgoingConnectionContentStart is null, confirmed: false,
                () => ConnectionContentStartAuthority(frame, outgoing: true));
            outgoingConnectionContentStart = frame;
            outgoingConnectionContentAuthority = authority;
            nextConnectionContentAttempt = Environment.TickCount64 + 10_000;
            await WritePlainAsync(frame, () => {
                if (ConnectionContentStartAuthority(frame, outgoing: true) != authority)
                    throw new InvalidOperationException("Connection content authority changed before write.");
            });
            outgoingConnectionContentWritten = true;
        }
        catch (Exception error) when (error is InvalidOperationException or SqliteException) { }
        finally { store.NotePolicyGate.Release(); }
    }

    private JsonObject? BuildConnectionContentStart()
    {
        var (binding, formats) = ConnectionContentOffer();
        var format = new[] { 14, 3 }.FirstOrDefault(candidate => formats.Values.All(values => values.Contains(candidate)));
        if (formats.Count == 0 || format == 0) return null;
        var request = new JsonObject {
            ["format"] = format, ["run_id"] = Guid.NewGuid().ToString("D"),
            ["trigger"] = PersonalSyncContract.AutoConnectionTrigger,
            ["modules"] = new JsonArray(formats.Keys.Order(StringComparer.Ordinal).Select(name => (JsonNode?)JsonValue.Create(name)).ToArray())
        };
        var now = Now();
        return new JsonObject { ["type"] = "message", ["v"] = 1, ["message_id"] = Guid.NewGuid().ToString("D"),
            ["kind"] = PersonalSyncContract.ConnectionDataKind, ["created_ms"] = now, ["expires_ms"] = now + 3_600_000,
            ["body"] = new JsonObject { ["format"] = 1, ["content_mode"] = binding["content_mode"]!.DeepClone(),
                ["settings_sha256"] = binding["settings_sha256"]!.DeepClone(), ["kind"] = "personal_sync.request", ["body"] = request }
        };
    }

    private async Task TryOfferConnectionContentInitialProjectionAsync()
    {
        if (ConnectionContentInitialProjectionReady is not { } deliver || !outgoingConnectionContentConfirmed ||
            connectionContentInitialBook is not null || Environment.TickCount64 < nextConnectionContentInitialProjectionAttempt)
            return;
        nextConnectionContentInitialProjectionAttempt = Environment.TickCount64 + 10_000;
        try
        {
            JsonObject? payload = null;
            OnConnectionContentReader(() =>
            {
                if (connectionContentInitialBook is not null || outgoingConnectionContentStart is not { } start ||
                    outgoingConnectionContentAuthority is not { } authority ||
                    CurrentConnectionContentBook() is not { } book)
                    return false;
                var offer = connectionContentInitialProjectionOffer ?? new ConnectionContentInitialProjectionOffer(start, authority, book);
                var source = connectionContentInitialProjectionWriteStarted ? connectionContentInitialProjectionSavedBook : offer.Book;
                if (source != book || RequireConnectionContentReplyBook(start, book, outgoing: true) != authority) return false;
                connectionContentInitialProjectionOffer = offer;
                var envelope = start["body"]!.AsObject();
                var request = envelope["body"]!.AsObject();
                payload = new JsonObject { ["device_id"] = peer.Id, ["transport"] = transport,
                    ["pending_message_id"] = start["message_id"]!.DeepClone(), ["commit_token"] = authority,
                    ["content_scope_fingerprint"] = TelefonCrypto.Fingerprint(peer.PublicKey),
                    ["expires_ms"] = start["expires_ms"]!.DeepClone(), ["connection_content_mode"] = envelope["content_mode"]!.DeepClone(),
                    ["connection_book_sha256"] = book.Sha256, ["connection_book_opened"] = book.Sequence == 0,
                    ["body"] = new JsonObject { ["format"] = request["format"]!.DeepClone(), ["run_id"] = request["run_id"]!.DeepClone(),
                        ["requested_modules"] = request["modules"]!.DeepClone() } };
                return true;
            });
            if (payload is not null) await deliver(payload);
        }
        catch (Exception error) when (error is IOException or InvalidOperationException or OperationCanceledException or SqliteException) { }
    }

    private ConnectionContentInitialProjectionOffer RequireConnectionContentInitialProjectionOffer(string messageId, string token)
    {
        if (!outgoingConnectionContentConfirmed || connectionContentInitialProjectionOffer is not { } offer ||
            offer.Start["message_id"]?.GetValue<string>() != messageId || offer.Authority != token)
            throw new InvalidOperationException("The initial projection does not match the acknowledged request.");
        return offer;
    }

    internal void WriteConnectionContentInitialProjection(string messageId, string token, NativeBookSaveState before,
        JsonObject previous, JsonObject candidate, string text, Action<string> writer, Func<NativeBookSaveState?> currentBook)
    {
        store.CommitConnectionContent(() =>
        {
            var offer = RequireConnectionContentInitialProjectionOffer(messageId, token);
            if (connectionContentInitialProjectionWriteStarted || connectionContentInitialBook is not null || offer.Book != before)
                throw new InvalidOperationException("The issued initial projection no longer owns this write.");
            string Current() => ConnectionContentStartAuthority(offer.Start, outgoing: true);
            var runs = new PersonalSyncStore(store);
            runs.RequireConnectionContentInitialProjection(peer.Id, offer.Start, offer.Authority, Now(),
                () => currentBook() == before ? Current() : "");
            PersonalSyncStore.VerifyConnectionContentProjectionSave(offer.Start, previous, candidate);
            var hash = BaumSyncSnapshot.Hash(text);
            if (hash == before.Sha256 || currentBook() != before || Current() != offer.Authority)
                throw new InvalidOperationException("The exact initial projection write is unavailable.");
            connectionContentInitialProjectionWriteStarted = true;
            writer(text);
            var saved = currentBook();
            if (saved is null || saved.BookSource != before.BookSource || saved.Sequence != checked(before.Sequence + 1) || saved.Sha256 != hash)
                throw new InvalidOperationException("The native writer did not confirm the initial projection.");
            runs.RecordConnectionContentInitialProjection(peer.Id, offer.Start, offer.Authority, before, saved, Now(),
                () => currentBook() == saved ? Current() : "");
            connectionContentInitialProjectionSavedBook = saved;
            return true;
        });
    }

    internal void QueueConnectionContentInitialProjection(string messageId, string token, NativeActorBookSnapshot snapshot,
        IReadOnlyList<JsonObject> batches)
    {
        var offer = RequireConnectionContentInitialProjectionOffer(messageId, token);
        var source = connectionContentInitialProjectionWriteStarted ? connectionContentInitialProjectionSavedBook : offer.Book;
        if (snapshot.SavedBook != source)
            throw new InvalidOperationException("The initial projection no longer owns the source book.");
        StageConnectionContentInitialPlan(snapshot, batches);
    }

    internal IReadOnlyList<string> StageConnectionContentInitialPlan(NativeActorBookSnapshot snapshot, IReadOnlyList<JsonObject> batches)
    {
        IReadOnlyList<string> ids = [];
        OnConnectionContentReader(() =>
        {
            if (!outgoingConnectionContentConfirmed || outgoingConnectionContentStart is not { } start ||
                outgoingConnectionContentAuthority is not { } authority)
                throw new InvalidOperationException("The outgoing connection request is not acknowledged.");
            string Current() => RequireConnectionContentReplyBook(start, snapshot.SavedBook, outgoing: true);
            ids = new PersonalSyncStore(store).StageConnectionContentInitialPlan(peer.Id, start, authority, snapshot, batches, Now(), Current);
            connectionContentInitialBook = snapshot.SavedBook;
            return true;
        });
        return ids;
    }

    private bool ObserveConnectionContentStartAck(string id, string status, string error)
    {
        var frame = outgoingConnectionContentStart;
        if (frame?["message_id"]?.GetValue<string>() != id) return false;
        if (!outgoingConnectionContentWritten || outgoingConnectionContentConfirmed ||
            status is not ("accepted" or "duplicate") || error != "none") return true;
        try
        {
            CommitConnectionContentStart(frame, outgoingConnectionContentAuthority!,
                outgoing: true, allowInsert: false, confirmed: true, () => ConnectionContentStartAuthority(frame, outgoing: true));
            outgoingConnectionContentConfirmed = true;
        }
        catch (Exception failure) when (failure is InvalidOperationException or SqliteException) { }
        return true;
    }
}

internal sealed record ConnectionContentBookOffer(JsonObject Frame, string Authority, ConnectionContentBookInput Input, NativeBookSaveState Book);
