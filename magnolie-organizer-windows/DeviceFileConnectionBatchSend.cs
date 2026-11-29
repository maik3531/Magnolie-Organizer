using System.Security.Cryptography;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

internal sealed partial class TelefonConnection
{
    // Refs #330. One live original offer/clock/control owner on the existing
    // file IO lane. Neither this run nor its remote DATA grants native END.
    internal sealed class NativeMediaBatchSendRun
    {
        internal readonly TelefonConnection Connection;
        internal readonly TelefonStore.NativePreparedMediaBatch Cache;
        internal readonly NativeFileControlSession Owner;
        internal readonly string PermissionEpoch;
        internal readonly JsonObject Offer;
        internal readonly JsonObject? RecoveryRequest;
        internal readonly string ReaderId;
        internal readonly CancellationTokenSource Lifetime;
        private readonly Func<bool>? counterpartCurrent;
        internal readonly TaskCompletionSource<RemoteFileAcceptance> Accepted = new(TaskCreationOptions.RunContinuationsAsynchronously);
        internal readonly TaskCompletionSource<RemoteSavedConfirmation> Saved = new(TaskCreationOptions.RunContinuationsAsynchronously);
        internal readonly TaskCompletionSource<RemotePublishedBatchReadback> Readback = new(TaskCreationOptions.RunContinuationsAsynchronously);
        internal TelefonStore.NativeMediaBatchSourceExchange Exchange = null!;
        internal RemoteFileAcceptance? Acceptance;
        internal long AcceptanceExpires;
        internal bool OutputDrained;

        internal NativeMediaBatchSendRun(TelefonConnection connection, TelefonStore.NativePreparedMediaBatch cache,
            NativeFileControlSession owner, string epoch, CancellationTokenSource lifetime, Func<bool>? counterpartCurrent = null)
        {
            Connection = connection; Cache = cache; Owner = owner; PermissionEpoch = epoch; Lifetime = lifetime;
            this.counterpartCurrent = counterpartCurrent;
            ReaderId = connection.nativeBatchReader;
            var recovery = cache.Recovery;
            if (recovery is null) Offer = cache.CreateMediaOffer(Now());
            else
            {
                if (counterpartCurrent is null || recovery.Exchange["reader_id"]?.GetValue<string>() == ReaderId)
                    throw DeviceFileControl.Error("media_source_batch_fresh_reader_required");
                Offer = recovery.Exchange["offer"]!.AsObject();
                var binding = owner.Binding(cache.Manifest.Fingerprint, senderIsLocal: true)
                    ?? throw DeviceFileControl.Error("media_source_send_grant_required");
                if (binding.PermissionEpoch != epoch) throw DeviceFileControl.Error("media_source_send_grant_required");
                RecoveryRequest = DeviceSavedBatchReadback.Create(Offer, recovery.Exchange["peer_saved"]!.AsObject(), binding, Now());
            }
        }

        internal void Require()
        {
            Lifetime.Token.ThrowIfCancellationRequested();
            RequireBatchCounterpart(counterpartCurrent);
            if (Exchange is null) Cache.Require(); else Exchange.Require();
            Connection.RequireNativeFileControls(Owner);
            var destination = RecoveryRequest is null ? Acceptance?.DestinationToken ?? new string('0', 64) : Cache.Manifest.Fingerprint;
            var binding = Owner.Binding(destination, senderIsLocal: true);
            lock (Connection.fileRouteGate)
                if (!ReferenceEquals(Connection.nativeMediaBatchSend, this) || binding is null || binding.PermissionEpoch != PermissionEpoch ||
                    binding.SenderId != Cache.Manifest.SenderId || binding.ReceiverId != Cache.Manifest.ReceiverId ||
                    Now() >= (RecoveryRequest ?? Offer)["expires_ms"]!.GetValue<long>() || Acceptance is not null && Now() >= AcceptanceExpires)
                    throw DeviceFileControl.Error("media_source_batch_send_original_owner_required");
        }
    }

    private readonly string nativeBatchReader = Convert.ToHexString(RandomNumberGenerator.GetBytes(32)).ToLowerInvariant();
    private NativeMediaBatchSendRun? nativeMediaBatchSend;
    private TelefonStore.NativeBatchSourceRetirement? nativeBatchRetirement;

    // This authority is issued only by the fresh reader. It cannot submit any wire frame or reconstruct an old sender.
    internal sealed class PendingPhotoEndAuthority
    {
        private readonly TelefonConnection connection;
        private readonly JsonObject intent;
        private readonly Action current;

        private PendingPhotoEndAuthority(TelefonConnection connection, JsonObject intent, Action current)
        { this.connection = connection; this.intent = intent; this.current = current; }

        internal static PendingPhotoEndAuthority Capture(TelefonConnection connection, JsonObject intent,
            Action requireSelectedConnection, CancellationToken token)
        {
            var settings = intent.DeepClone().AsObject();
            var automatic = MediaSyncSettings.Effective(settings)["auto_mode"]?.GetValue<string>() == "wifi";
            var agreement = connection.CapturePrivatePcImageExport(settings, automatic) ??
                throw DeviceFileControl.Error("media_source_batch_fresh_photo_agreement_required");
            var controls = connection.RequireNativeFileControls();
            var sending = controls.CaptureSendingControlWitness() ??
                throw DeviceFileControl.Error("media_source_positive_sending_grant_required");
            void Current()
            {
                token.ThrowIfCancellationRequested();
                requireSelectedConnection();
                if (!ReferenceEquals(Volatile.Read(ref connection.fileControls), controls) ||
                    !sending() || !agreement() || !JsonNode.DeepEquals(settings,
                        connection.store.ReadNativeMediaSharedSettings(connection.peer.Id, connection.peer.PublicKey)))
                    throw DeviceFileControl.Error("media_source_batch_fresh_photo_agreement_required");
            }
            Current();
            return new(connection, settings, Current);
        }

        internal void Require(string peerId, JsonObject settings, JsonObject exchange)
        {
            current();
            if (connection.peer.Id != peerId || !JsonNode.DeepEquals(settings, intent) ||
                exchange["source_drain"] is null || exchange["reader_id"]?.GetValue<string>() == connection.nativeBatchReader ||
                exchange["recovery"]?["reader_id"]?.GetValue<string>() == connection.nativeBatchReader)
                throw DeviceFileControl.Error("media_source_batch_original_drain_and_fresh_reader_required");
        }
    }

    internal async Task FinishReopenedPhotoEndAsync(string jobId, string exchangeVersion, JsonObject intent,
        NativeMediaSendConsent send, NativeMediaBookReceipt.ReopenLease book, Action requireSelectedConnection, CancellationToken token)
    {
        await fileControlIo.WaitAsync(token);
        try
        {
            var authority = PendingPhotoEndAuthority.Capture(this, intent, requireSelectedConnection, token);
            store.FinishPendingPhotoRetirement(peer.Id, jobId, exchangeVersion, send, book, authority);
        }
        finally { fileControlIo.Release(); }
    }

    internal void RequireNativeBatchRetirementLane(TelefonStore.NativeBatchSourceRetirement owner)
    {
        lock (fileRouteGate)
            if (!ReferenceEquals(nativeBatchRetirement, owner) || fileControlIo.CurrentCount != 0)
                throw DeviceFileControl.Error("media_source_batch_actual_output_drain_required");
    }

    // The worker supplies this connection's fresh authenticated
    // agreement, never a cached device status, UI choice or number of files.
    internal Task<(RemoteSavedConfirmation Saved, RemotePublishedBatchReadback Readback)> SendConnectedMediaBatchToSourceEndAsync(
        TelefonStore.NativePreparedMediaBatch cache, DeviceFileNativeDirectory output, IReadOnlyDictionary<string, NativeMediaBackupVersion> selected,
        Func<bool> nativePermit, Func<bool> counterpartCurrent, CancellationToken token = default, Action<string>? boundary = null) =>
        SendNativeMediaBatchCoreAsync(cache, output, selected, nativePermit, boundary, token,
            counterpartCurrent ?? throw DeviceFileControl.Error("media_source_batch_counterpart_required"));

    private static void RequireBatchCounterpart(Func<bool>? counterpartCurrent)
    {
        if (counterpartCurrent is not null && !counterpartCurrent()) throw DeviceFileControl.Error("media_source_batch_counterpart_required");
    }

    private async Task<(RemoteSavedConfirmation Saved, RemotePublishedBatchReadback Readback)> SendNativeMediaBatchCoreAsync(
        TelefonStore.NativePreparedMediaBatch cache, DeviceFileNativeDirectory? output, IReadOnlyDictionary<string, NativeMediaBackupVersion>? selected,
        Func<bool>? nativePermit, Action<string>? boundary, CancellationToken token, Func<bool>? counterpartCurrent = null)
    {
        RequireBatchCounterpart(counterpartCurrent);
        if (!ReferenceEquals(cache.OwnerStore, store) || !ReferenceEquals(cache.ConnectionOwner, this))
            throw DeviceFileControl.Error("media_source_send_native_cache_required");
        using var lifetime = CancellationTokenSource.CreateLinkedTokenSource(cancellation, token);
        lifetime.CancelAfter(TimeSpan.FromSeconds(60)); // Once for the original root, never per member/request.
        NativeMediaBatchSendRun? run = null;
        TelefonStore.NativeBatchSourceRetirement? retirement = null;
        var retirementReady = false;
        try
        {
            await fileControlIo.WaitAsync(lifetime.Token);
            try
            {
                RequireBatchCounterpart(counterpartCurrent);
                cache.Require(); var owner = RequireNativeFileControls();
                var binding = owner.Binding(new string('0', 64), senderIsLocal: true) ?? throw DeviceFileControl.Error("media_source_send_grant_required");
                run = new(this, cache, owner, binding.PermissionEpoch, lifetime, counterpartCurrent);
                lock (fileRouteGate)
                {
                    if (NativeMediaSendBusy || nativeMediaSourceRun is not null ||
                        nativeEndedMediaBatch is not null || nativeMediaTransfer is not null || nativeSourceCommand is not null || nativeSourceStatus is not null)
                        throw DeviceFileControl.Error("media_source_send_io_busy");
                    nativeMediaBatchSend = run;
                }
                run.Require(); cache.BeginSendAttempt(this); run.Exchange = new(run);
                await WriteNativeMediaFrameAsync(run.RecoveryRequest ?? run.Offer, run.Require, lifetime.Token);
                if (cache.Recovery is { } recovery) run.Saved.TrySetResult(recovery.Saved);
                else run.Exchange.OfferSent();
            }
            finally { fileControlIo.Release(); }
            if (run.RecoveryRequest is null) _ = await run.Accepted.Task.WaitAsync(lifetime.Token);
            var saved = await run.Saved.Task.WaitAsync(lifetime.Token); run.Require();
            var readback = await run.Readback.Task.WaitAsync(lifetime.Token); run.Require();
            if (output is not null)
            {
                var localPermit = nativePermit ?? throw DeviceFileControl.Error("media_backup_native_permit_changed");
                retirement = new(run, output, selected ?? throw DeviceFileControl.Error("media_source_batch_complete_backup_map_required"),
                    () => !token.IsCancellationRequested && !cancellation.IsCancellationRequested && localPermit(), boundary);
                retirement.Plan(); retirementReady = true;
            }
            return (saved, readback); // Peer assertions, never retirement/backup/deletion or native END.
        }
        finally
        {
            if (run is not null)
            {
                lifetime.Cancel();
                await fileControlIo.WaitAsync(CancellationToken.None); // Actual encrypted output return before releasing route ownership.
                try
                {
                    lock (fileRouteGate) if (ReferenceEquals(nativeMediaBatchSend, run)) nativeMediaBatchSend = null;
                    run.OutputDrained = true;
                    // Local native ownership, not a renewed wire grant. The
                    // serial output lane stays held through actual root END.
                    if (retirementReady)
                    {
                        lock (fileRouteGate) nativeBatchRetirement = retirement;
                        try { retirement!.RunAfterOutputDrain(); }
                        finally { lock (fileRouteGate) if (ReferenceEquals(nativeBatchRetirement, retirement)) nativeBatchRetirement = null; }
                    }
                    else if (retirement is not null) cache.Dispose();
                }
                finally { fileControlIo.Release(); }
            }
        }
    }

    private async Task ReceiveNativeMediaBatchSendAsync(JsonObject message)
    {
        await fileControlIo.WaitAsync(cancellation);
        NativeMediaBatchSendRun? run = null;
        try
        {
            lock (fileRouteGate) run = nativeMediaBatchSend;
            if (run is null) throw DeviceFileControl.Error("media_source_send_unsolicited_reply");
            run.Require(); var kind = message["kind"]!.GetValue<string>();
            if (run.RecoveryRequest is { } recoveryRequest && run.Cache.Recovery is { } recovery)
            {
                if (kind != DevicePublishedBatchReadbackEnvelope.Kind || !run.Saved.Task.IsCompletedSuccessfully || run.Readback.Task.IsCompleted)
                    throw DeviceFileControl.Error("media_source_send_unexpected_readback");
                var destination = TelefonMessagingContract.String(message["body"]!.AsObject(), "destination_token");
                var requestBinding = run.Owner.Binding(run.Cache.Manifest.Fingerprint, senderIsLocal: true)
                    ?? throw DeviceFileControl.Error("media_source_send_grant_required");
                var replyBinding = run.Owner.Binding(destination, senderIsLocal: true)
                    ?? throw DeviceFileControl.Error("media_source_send_grant_required");
                var observed = DeviceSavedBatchReadback.ParseReply(recoveryRequest, message, run.Offer,
                    recovery.Exchange["peer_saved"]!.AsObject(), recovery.Saved, requestBinding, replyBinding, Now());
                run.Require(); run.Exchange.PeerReadback(message); run.Readback.TrySetResult(observed);
                return;
            }
            if (run.Acceptance is not null && TelefonProtocolContract.Integer(message["expires_ms"]) > run.AcceptanceExpires)
                throw DeviceFileControl.Error("media_source_batch_original_acceptance_deadline_required");
            if (kind == DeviceFileAcceptanceEnvelope.Kind)
            {
                if (run.Acceptance is not null) throw DeviceFileControl.Error("media_source_send_duplicate_acceptance");
                var accepted = DeviceFileAcceptanceEnvelope.Parse(message, Now());
                if (accepted.OfferId != run.Offer["message_id"]!.GetValue<string>() || accepted.ManifestSha256 != run.Cache.Manifest.Fingerprint ||
                    accepted.TransferId != run.Cache.Manifest.TransferId || accepted.PermissionEpoch != run.PermissionEpoch ||
                    message["expires_ms"]!.GetValue<long>() > run.Offer["expires_ms"]!.GetValue<long>() ||
                    TelefonProtocolContract.Integer(message["created_ms"]) < TelefonProtocolContract.Integer(run.Offer["created_ms"]) ||
                    run.Owner.Binding(accepted.DestinationToken, senderIsLocal: true) is null)
                    throw DeviceFileControl.Error("media_source_send_acceptance_changed");
                run.Exchange.Accepted(message); run.AcceptanceExpires = TelefonProtocolContract.Integer(message["expires_ms"]);
                run.Acceptance = accepted; run.Require(); run.Accepted.TrySetResult(accepted);
                return;
            }
            var acceptance = run.Acceptance ?? throw DeviceFileControl.Error("media_source_send_actual_acceptance_required");
            if (kind == DeviceFileChunkEnvelope.RequestKind)
            {
                var request = DeviceFileChunkEnvelope.ParseRequest(message, Now());
                if (request.TransferId != acceptance.TransferId || request.ManifestSha256 != acceptance.ManifestSha256 ||
                    request.AcceptanceSha256 != acceptance.AcceptanceSha256 || request.PermissionEpoch != acceptance.PermissionEpoch ||
                    request.DestinationToken != acceptance.DestinationToken || request.Expires > run.Offer["expires_ms"]!.GetValue<long>())
                    throw DeviceFileControl.Error("media_source_send_chunk_changed");
                run.Exchange.PlanChunk(request);
                var bytes = run.Cache.ReadChunk(request.FileId, request.ChunkIndex);
                try
                {
                    var body = message["body"]!.DeepClone().AsObject(); body["request_id"] = request.RequestId;
                    body["data_base64"] = Convert.ToBase64String(bytes); body["data_sha256"] = Convert.ToHexString(SHA256.HashData(bytes)).ToLowerInvariant();
                    var response = NativeFileMessage(DeviceFileChunkEnvelope.ResultKind, body, Now(), request.Expires);
                    await WriteNativeMediaFrameAsync(response, run.Require, run.Lifetime.Token); run.Exchange.ChunkSent(request);
                }
                finally { CryptographicOperations.ZeroMemory(bytes); }
            }
            else if (kind == DevicePublishedBatchReadbackEnvelope.Kind)
            {
                if (!run.Saved.Task.IsCompletedSuccessfully || run.Readback.Task.IsCompleted)
                    throw DeviceFileControl.Error("media_source_send_unexpected_readback");
                var media = MediaOfferEnvelope.Validate(run.Offer, run.Cache.Manifest.SenderId, run.Cache.Manifest.ReceiverId, Now(), allowPcBatch: true);
                if (!media.PcBatch) throw DeviceFileControl.Error("media_source_batch_original_offer_required");
                var body = message["body"] as JsonObject ?? throw DeviceFileControl.Error("media_source_send_readback_required");
                var destination = body["destination_token"]?.GetValue<string>() ?? throw DeviceFileControl.Error("media_source_send_readback_required");
                var binding = run.Owner.Binding(destination, senderIsLocal: true) ?? throw DeviceFileControl.Error("media_source_send_grant_required");
                var readback = DevicePublishedBatchReadbackEnvelope.Parse(message, media.Offer, binding, media.MediaType, Now());
                foreach (var receipt in run.Saved.Task.Result.Members)
                {
                    var member = body["members"]![receipt.FileId]!;
                    if (member["publication_sha256"]?.GetValue<string>() != receipt.ReceiptSha256 ||
                        member["mime_type"]?.GetValue<string>() != media.MimeTypes[receipt.FileId]?.GetValue<string>())
                        throw DeviceFileControl.Error("media_source_send_publication_changed");
                }
                run.Require(); run.Exchange.PeerReadback(message); run.Readback.TrySetResult(readback);
            }
            else if (kind == DeviceFileSavedEnvelope.Kind)
            {
                var saved = DeviceFileSavedEnvelope.Parse(message, run.Cache.Manifest, acceptance, Now());
                if (message["expires_ms"]!.GetValue<long>() > run.Offer["expires_ms"]!.GetValue<long>())
                    throw DeviceFileControl.Error("media_source_send_saved_expired");
                run.Exchange.PeerSaved(message); run.Saved.TrySetResult(saved);
            }
            else throw DeviceFileControl.Error("media_source_batch_send_unexpected_reply");
        }
        catch (Exception error)
        {
            if (run is not null)
            {
                run.Accepted.TrySetException(error); run.Saved.TrySetException(error); run.Readback.TrySetException(error); run.Lifetime.Cancel();
            }
            CloseNativeFileRoute(); throw;
        }
        finally { fileControlIo.Release(); }
    }

    private void CheckNativeMediaBatchSendControl()
    {
        NativeMediaBatchSendRun? run; lock (fileRouteGate) run = nativeMediaBatchSend;
        if (run is null) return;
        try { run.Require(); } catch { run.Lifetime.Cancel(); }
    }
}
