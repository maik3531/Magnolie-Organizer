using System.Security.Cryptography;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

internal sealed partial class TelefonConnection
{
    internal bool NativeMediaUiMetadataAvailable(bool videos = false)
    {
        lock (fileRouteGate) if (disposed || fileRouteFaulted) return false;
        return FileMetadataReady(videos);
    }
    internal bool NativeMediaLegacyActivationAvailable()
        => peer.FilePairingEpoch is null && FileMetadataReady(forLegacyActivation: true);

    internal void ActivateLegacyNativeMediaPairing()
    {
        void Current()
        {
            if (!NativeMediaLegacyActivationAvailable()) throw DeviceFileControl.Error("file_pairing_native_activation_changed");
            lock (fileRouteGate) if (fileControls is not null) throw DeviceFileControl.Error("file_media_native_owner_busy");
        }
        store.InitializeNativeMediaPairing(peer, Current);
        // A new native relationship requires a fresh authenticated channel and
        // fresh metadata receipts. Do not transplant the old channel's proofs.
        Dispose();
    }
    private sealed class NativeMediaUiAuthority(TelefonStore store, TelefonPeer peer, Func<NativeBookSaveState?> savedBook, Func<bool> sharedMatched)
    {
        private readonly object gate = new();
        private readonly object owner = new();
        private DeviceFileGrantState? grants;
        private NativeMediaPreferences? preferences;
        private NativeMediaSendConsent? sending;
        private NativeMediaReceiveConsent? receiving;
        private string? bookSource;
        private bool revoked;
        private Func<bool>? reopenedPhotoBook;

        internal void Choose(bool forSending = false, string? originalExportKind = null)
        {
            store.RequireNativeMediaStorageKey();
            var receive = store.ReadNativeMediaReceiveConsent(peer.Id);
            var send = store.ReadNativeMediaSendConsent(peer.Id);
            var saved = savedBook() ?? throw DeviceFileControl.Error("file_media_current_saved_book_required");
            var choice = store.ReadNativeMediaPreferences(peer.Id);
            if (originalExportKind is null && !choice.PhotosEnabled && !choice.VideosEnabled)
                throw DeviceFileControl.Error("file_media_native_choice_required");
            var intent = sharedMatched() ? store.ReadNativeMediaSharedSettings(peer.Id, peer.PublicKey) : null;
            var canSend = intent is not null && send.Explicit &&
                (originalExportKind == "mixed" ? send.Photos && send.Videos &&
                    MediaSyncSettings.TransferRequestedFor(intent, "images", toPhone: true) &&
                    MediaSyncSettings.TransferRequestedFor(intent, "video", toPhone: true) :
                (originalExportKind == "images" || originalExportKind is null && choice.PhotosEnabled) && send.Photos &&
                    MediaSyncSettings.TransferRequestedFor(intent, "images", toPhone: true) ||
                  (originalExportKind == "video" || originalExportKind is null && choice.VideosEnabled) && send.Videos &&
                    MediaSyncSettings.TransferRequestedFor(intent, "video", toPhone: true));
            var canReceive = originalExportKind is null && receive.Granted;
            if (forSending ? !canSend : !canReceive)
                throw DeviceFileControl.Error(forSending ? "media_source_local_sending_consent_required" : "file_media_local_receive_consent_required");
            lock (gate)
            {
                if (grants is not null && !revoked && reopenedPhotoBook is null && preferences == choice && sending == send && receiving == receive &&
                    grants.SendFiles == canSend && grants.ReceiveFiles == canReceive && bookSource == saved.BookSource) return;
                grants = new((grants?.Revision ?? 0) + 1, Convert.ToHexString(RandomNumberGenerator.GetBytes(32)).ToLowerInvariant(), sendFiles: canSend, receiveFiles: canReceive);
                preferences = choice; sending = send; receiving = receive; bookSource = saved.BookSource; reopenedPhotoBook = null; revoked = false;
            }
        }

        internal void ChooseReopenedPhotoBook(Func<bool> bookCurrent)
        {
            lock (gate)
            {
                grants = new((grants?.Revision ?? 0) + 1,
                    Convert.ToHexString(RandomNumberGenerator.GetBytes(32)).ToLowerInvariant(), sendFiles: true);
                reopenedPhotoBook = bookCurrent;
                revoked = false;
            }
        }

        internal void ReleaseReopenedPhotoBook(Func<bool> bookCurrent)
        {
            lock (gate)
            {
                if (!ReferenceEquals(reopenedPhotoBook, bookCurrent)) return;
                reopenedPhotoBook = null;
                revoked = true;
            }
        }

        internal NativeLocalFileGrant? Current()
        {
            // Called while the control session may own its lock. NEVER read
            // TelefonStore here (store -> session is the receive-job order).
            // Actual metadata/data IO separately rechecks key/preferences/root;
            // explicit UI preference changes revoke this memory owner below.
            NativeBookSaveState? saved = null;
            try { saved = savedBook(); } catch { }
            Func<bool>? reopened;
            lock (gate) reopened = reopenedPhotoBook;
            var reopenedCurrent = reopened?.Invoke();
            lock (gate)
            {
                if (grants is null || !ReferenceEquals(reopened, reopenedPhotoBook)) return null;
                if (reopenedCurrent.HasValue ? !reopenedCurrent.Value : saved?.BookSource != bookSource) revoked = true;
                if (revoked && (grants.SendFiles || grants.ReceiveFiles))
                    grants = new(grants.Revision + 1, Convert.ToHexString(RandomNumberGenerator.GetBytes(32)).ToLowerInvariant());
                return new(grants, owner, handlersReady: true);
            }
        }

        internal void Revoke() { lock (gate) revoked = true; }
    }
    private NativeMediaUiAuthority? nativeMediaUiAuthority;
    private readonly string nativeMediaUiStartEpoch = Convert.ToHexString(RandomNumberGenerator.GetBytes(32)).ToLowerInvariant();
    internal string NativeMediaSharedUiVersion(JsonObject intent)
        => Convert.ToHexString(SHA256.HashData(TelefonCrypto.Canonical(new JsonObject {
            ["channel"] = nativeMediaUiStartEpoch, ["settings"] = intent.DeepClone() }))).ToLowerInvariant();
    internal void RevokeNativeMediaUiConsent()
    {
        nativeMediaUiAuthority?.Revoke();
        StopMixedPcMediaPreflight();
    }

    internal Action CaptureNativeDestinationContext()
    {
        var controls = Volatile.Read(ref fileControls);
        var position = controls?.RemoteControlWitness();
        KeyValuePair<string, JsonObject>[] receipts;
        lock (fileMetadataGate) receipts = fileMetadataReceipts.ToArray();
        // Deny-only: no Scope(), Packet() or callbackful data agreement under
        // the destination store CAS. Actual metadata readiness is checked outside.
        return () => {
            cancellation.ThrowIfCancellationRequested();
            if (disposed || !ReferenceEquals(controls, Volatile.Read(ref fileControls)) ||
                controls is not null && !controls.NativeMetadataPositionUnchanged(position))
                throw DeviceFileControl.Error("file_destination_native_context_changed");
            lock (fileMetadataGate)
                if (fileMetadataRevoked || fileMetadataReceipts.Count != receipts.Length ||
                    receipts.Any(value => !fileMetadataReceipts.TryGetValue(value.Key, out var actual) || !ReferenceEquals(value.Value, actual)))
                    throw DeviceFileControl.Error("file_destination_native_context_changed");
        };
    }

    internal Action CaptureNativeCollectionFolderContext(string mediaType)
    {
        if (mediaType is not ("images" or "video")) throw DeviceFileControl.Error("media_collection_native_choice_invalid");
        var controls = Volatile.Read(ref fileControls);
        var position = controls?.RemoteControlWitness();
        var original = OriginalMediaReceiveSelected && store.ReadNativeMediaSharedSettings(peer.Id, peer.PublicKey) is { } intent
            ? CapturePrivatePcMixedExport(intent) ??
                (mediaType == "images" ? CapturePrivatePcImageExport(intent) : CapturePrivatePcVideoExport(intent)) : null;
        void Current()
        {
            cancellation.ThrowIfCancellationRequested();
            if (!ReferenceEquals(controls, Volatile.Read(ref fileControls)) ||
                controls is not null && !controls.NativeMetadataPositionUnchanged(position) ||
                !NativeMediaUiMetadataAvailable(mediaType == "video") || !(original?.Invoke() ?? MediaSharedSettingsReady))
                throw DeviceFileControl.Error("media_collection_native_context_changed");
        }
        Current(); return Current;
    }

    internal async Task PrepareNativeMediaUiAsync(Func<NativeBookSaveState?> savedBook, string mediaType, CancellationToken token)
    {
        token.ThrowIfCancellationRequested();
        if (!store.ReadNativeMediaReceiveConsent(peer.Id).Granted) throw DeviceFileControl.Error("file_media_local_receive_consent_required");
        var selected = store.ReadNativeMediaDestination(peer.Id, mediaType) ?? throw DeviceFileControl.Error("file_receive_native_destination_required");
        using (var root = selected.OpenNative()) _ = root.CurrentIdentity();
        NativeMediaUiAuthority authority;
        lock (fileRouteGate)
        {
            if (fileControls is not null && nativeMediaUiAuthority is null) throw DeviceFileControl.Error("file_media_native_owner_busy");
            authority = nativeMediaUiAuthority ??= new(store, peer, savedBook, () => MediaSharedSettingsReady);
        }
        authority.Choose();
        bool open; lock (fileRouteGate) open = fileControls is null;
        if (open) _ = OpenNativeFileControls(authority.Current);
        await SendNativeFileControlsAsync();
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(token, cancellation); deadline.CancelAfter(TimeSpan.FromSeconds(60));
        // Wait for the actual bilateral METADATA echo. A freshly installed
        // phone has its source policy closed: requiring data SendFiles here
        // would prevent the very status/configure commands that enable it.
        // Data reception still independently requires Binding() after configure.
        while (true)
        {
            deadline.Token.ThrowIfCancellationRequested();
            var current = authority.Current();
            if (current?.Grants.ReceiveFiles != true) throw DeviceFileControl.Error("file_media_native_choice_changed");
            var destination = store.ReadNativeMediaDestination(peer.Id, mediaType) ?? throw DeviceFileControl.Error("file_receive_native_destination_required");
            bool ready;
            await fileControlIo.WaitAsync(deadline.Token);
            try
            {
                var controls = RequireNativeFileControls();
                try
                {
                    var ticket = controls.ReceiverCommandTicket();
                    controls.FinishReceiverCommand(ticket); ready = true;
                }
                catch (InvalidDataException error) when (error.Message == "file_control_receiver_command_not_ready") { ready = false; }
            }
            finally { fileControlIo.Release(); }
            if (ready) break;
            await Task.Delay(100, deadline.Token);
        }
    }

    internal async Task<DeviceTransferBinding?> PrepareNativeMediaSendUiAsync(Func<NativeBookSaveState?> savedBook, string mediaType, CancellationToken token,
        Func<bool>? originalExport = null, NativeMediaSendConsent? expectedSend = null, bool waitForReceiveEcho = true)
    {
        var saved = savedBook() ?? throw DeviceFileControl.Error("file_media_current_saved_book_required");
        var consent = store.ReadNativeMediaSendConsent(peer.Id);
        var mixed = mediaType == "mixed";
        if (!consent.Explicit || !(mixed ? consent.Photos && consent.Videos :
                mediaType == "images" ? consent.Photos : mediaType == "video" && consent.Videos) ||
            expectedSend is not null && consent != expectedSend)
            throw DeviceFileControl.Error("media_source_local_sending_consent_required");
        var intent = store.ReadNativeMediaSharedSettings(peer.Id, peer.PublicKey);
        bool Matched() => originalExport?.Invoke() ?? MediaSharedSettingsReady;
        void Current()
        {
            token.ThrowIfCancellationRequested();
            if (savedBook() != saved || store.ReadNativeMediaSendConsent(peer.Id) != consent || !Matched() ||
                intent is null || !JsonNode.DeepEquals(store.ReadNativeMediaSharedSettings(peer.Id, peer.PublicKey), intent) ||
                !MediaSyncSettings.TransferRequestedFor(intent, mixed ? "images" : mediaType, toPhone: true) ||
                mixed && !MediaSyncSettings.TransferRequestedFor(intent, "video", toPhone: true) ||
                !NativeMediaUiMetadataAvailable(videos: mixed || mediaType == "video"))
                throw DeviceFileControl.Error("media_source_current_sending_owner_required");
        }
        Current();
        NativeMediaUiAuthority? authority;
        lock (fileRouteGate)
        {
            // Explicit native non-UI compositions retain their existing owner.
            // They still need the exact positive actual bilateral SEND below.
            authority = fileControls is not null && nativeMediaUiAuthority is null ? null
                : nativeMediaUiAuthority ??= new(store, peer, savedBook, () => OriginalMediaReceiveSelected
                    ? PrivateMediaSettingsMatched : MediaSharedSettingsReady);
        }
        if (authority is not null)
        {
            authority.Choose(forSending: true, originalExportKind: originalExport is null ? null : mediaType);
            bool open; lock (fileRouteGate) open = fileControls is null;
            if (open) _ = OpenNativeFileControls(authority.Current);
            await SendNativeFileControlsAsync();
        }
        return await AwaitNativeMediaSendBindingAsync(Current, waitForReceiveEcho, token);
    }

    private async Task<DeviceTransferBinding?> AwaitNativeMediaSendBindingAsync(Action current, bool waitForReceiveEcho, CancellationToken token)
    {
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(token, cancellation);
        deadline.CancelAfter(TimeSpan.FromSeconds(60));
        while (true)
        {
            deadline.Token.ThrowIfCancellationRequested(); current();
            await fileControlIo.WaitAsync(deadline.Token);
            DeviceTransferBinding? binding;
            try { binding = RequireNativeFileControls().Binding(new string('0', 64), senderIsLocal: true); }
            finally { fileControlIo.Release(); }
            if (binding is not null || !waitForReceiveEcho) { current(); return binding; }
            await Task.Delay(100, deadline.Token);
        }
    }

    internal async Task ReopenPhotoEndFromUiAsync(TelefonStore.PendingPhotoEnd pending, NativePhotoEndBook reopened, JsonObject intent,
        NativeMediaSendConsent send, Func<NativeBookSaveState?> savedBook, Func<bool> agreement, Action requireSelected, CancellationToken token)
    {
        bool BookCurrent() => !token.IsCancellationRequested && reopened.IsCurrent();
        void Current()
        {
            token.ThrowIfCancellationRequested();
            requireSelected();
            if (!BookCurrent() || !agreement() || store.ReadNativeMediaSendConsent(peer.Id) != send ||
                !JsonNode.DeepEquals(intent, store.ReadNativeMediaSharedSettings(peer.Id, peer.PublicKey)))
                throw DeviceFileControl.Error("media_source_batch_pending_photo_book_changed");
        }

        async Task WithBook(Func<NativeMediaBookReceipt.ReopenLease, Task> use)
        {
            await MutationGate.Global.WaitAsync(token);
            try
            {
                Current();
                using var book = reopened.Open() ?? throw DeviceFileControl.Error("media_source_batch_pending_photo_book_changed");
                book.Require(reopened.Version);
                await use(book);
            }
            finally { MutationGate.Global.Release(); }
        }

        // Prove the profile before issuing SEND. Neither the writer gate nor
        // the file handles are held while waiting for the phone's echo.
        await WithBook(_ => Task.CompletedTask);
        NativeMediaUiAuthority authority;
        lock (fileRouteGate)
        {
            if (fileControls is not null && nativeMediaUiAuthority is null)
                throw DeviceFileControl.Error("file_media_native_owner_busy");
            authority = nativeMediaUiAuthority ??= new(store, peer, savedBook, () => PrivateMediaSettingsMatched);
        }
        Func<bool> bookCurrent = BookCurrent;
        authority.ChooseReopenedPhotoBook(bookCurrent);
        try
        {
            Current();
            bool open; lock (fileRouteGate) open = fileControls is null;
            if (open) _ = OpenNativeFileControls(authority.Current);
            await SendNativeFileControlsAsync();
            await AwaitNativeMediaSendBindingAsync(Current, waitForReceiveEcho: true, token);
            await WithBook(book =>
                FinishReopenedPhotoEndAsync(pending.JobId, pending.ExchangeVersion, intent, send, book, requireSelected, token));
        }
        finally { authority.ReleaseReopenedPhotoBook(bookCurrent); }
    }

    internal void RequireKnownNativeMediaAlbum(string version, string catalog, string album, string mediaType)
    {
        var owner = RequireNativeFileControls();
        if (KnownNativeAlbum(owner, mediaType, version, catalog, album) is null) throw DeviceFileControl.Error("file_media_native_catalog_choice_changed");
    }

    internal async Task AwaitNativeMediaDataAgreementAsync(string mediaType, CancellationToken token, Action? nativeGuard = null)
    {
        var owner = RequireNativeFileControls();
        var preferences = store.ReadNativeMediaPreferences(peer.Id);
        var destination = store.ReadNativeMediaDestination(peer.Id, mediaType) ?? throw DeviceFileControl.Error("file_receive_native_destination_required");
        var authority = nativeMediaUiAuthority ?? throw DeviceFileControl.Error("file_media_native_owner_busy");
        var expected = authority.Current()?.Grants ?? throw DeviceFileControl.Error("file_media_native_choice_changed");
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(token, cancellation); deadline.CancelAfter(TimeSpan.FromSeconds(60));
        while (true)
        {
            deadline.Token.ThrowIfCancellationRequested(); nativeGuard?.Invoke(); RequireNativeFileControls(owner); store.RequireNativeMediaStorageKey();
            var current = authority.Current();
            if (current is null || !current.Grants.ReceiveFiles || !current.Grants.SamePermission(expected) ||
                store.ReadNativeMediaPreferences(peer.Id) != preferences || store.ReadNativeMediaDestination(peer.Id, mediaType) != destination)
                throw DeviceFileControl.Error("file_media_native_choice_changed");
            if (owner.Binding(destination.DestinationToken) is not null) return;
            await Task.Delay(100, deadline.Token);
        }
    }
}

internal sealed partial class TelefonCoordinator
{
    internal Func<NativePhotoEndBook?> NativeReopenedPhotoBook { private get; set; } = () => null;
    private sealed record ReopenedPhotoEndChoice(TelefonStore.PendingPhotoEnd Pending, NativePhotoEndBook Book,
        NativeMediaSendConsent Send, Func<bool> Agreement);

    private ReopenedPhotoEndChoice? SelectReopenedPhotoEnd(TelefonConnection connection, string peerId, JsonObject intent,
        NativeMediaSendConsent send)
    {
        if (!DesktopPhoneBuild.PrivateMediaSettings || !send.Explicit || !send.Photos ||
            connection.CapturePrivatePcImageExport(intent) is not { } agreement) return null;
        try
        {
            if (NativeReopenedPhotoBook() is not { } book) return null;
            var pending = store.FindReopenedPhotoEnd(peerId, book, send, intent);
            return pending is not null && agreement() ? new(pending, book, send, agreement) : null;
        }
        catch (Exception error) when (error is IOException or InvalidDataException or CryptographicException or
            UnauthorizedAccessException or FormatException or System.Text.Json.JsonException or System.ComponentModel.Win32Exception)
        {
            return null;
        }
    }

    private static string ReopenedPhotoEndActionVersion(TelefonConnection connection, JsonObject intent, ReopenedPhotoEndChoice choice) =>
        connection.NativeMediaSharedUiVersion(new JsonObject { ["operation"] = "original_image_end_action",
            ["settings"] = intent.DeepClone(), ["job"] = choice.Pending.JobId, ["exchange"] = choice.Pending.ExchangeVersion,
            ["book"] = choice.Book.Version, ["send"] = choice.Send.Version });
    private int nativeMediaCollectionDialog;

    private string NativeDestinationChoiceVersion(string peerId, string mediaType, TelefonConnection connection)
    {
        var peer = store.LoadPeers().Single(value => value.Id == peerId && value.State == "paired");
        // Local descriptors contain unsigned native IDs, outside the signed
        // protocol integer range. Bind their complete deterministic JSON as
        // opaque text; only the final digest crosses the renderer boundary.
        string Snapshot<T>(T value) => System.Text.Json.JsonSerializer.Serialize(value);
        return connection.NativeMediaSharedUiVersion(new JsonObject {
            ["media_type"] = mediaType, ["book"] = NativeSavedBook()?.BookSource,
            ["peer_key"] = Convert.ToBase64String(peer.PublicKey), ["pairing_epoch"] = peer.FilePairingEpoch,
            ["intent"] = store.ReadNativeMediaSharedSettings(peerId, peer.PublicKey)?.DeepClone(),
            ["preferences"] = Snapshot(store.ReadNativeMediaPreferences(peerId)),
            ["send"] = Snapshot(store.ReadNativeMediaSendConsent(peerId)),
            ["receive"] = Snapshot(store.ReadNativeMediaReceiveConsent(peerId)),
            ["sources"] = Snapshot(store.NativeMediaCollectionRoots(peerId)),
            ["images"] = Snapshot(store.ReadNativeMediaDestination(peerId, "images")),
            ["video"] = Snapshot(store.ReadNativeMediaDestination(peerId, "video")),
            ["image_choices"] = Snapshot(store.ReadNativeMediaDestinationChoices(peerId, "images")),
            ["video_choices"] = Snapshot(store.ReadNativeMediaDestinationChoices(peerId, "video")) });
    }

    internal JsonObject ChooseNativeMediaDestination(string peerId, string mediaType, string version,
        Func<Action, DeviceFileNativeDirectory?> pickNative)
    {
        ArgumentNullException.ThrowIfNull(pickNative);
        if (mediaType is not ("images" or "video")) throw DeviceFileControl.Error("file_media_type_invalid");
        if (Interlocked.CompareExchange(ref nativeMediaCollectionDialog, 1, 0) != 0)
            throw DeviceFileControl.Error("media_collection_native_choice_pending");
        var timer = System.Diagnostics.Stopwatch.StartNew(); var canceled = false;
        try
        {
            var connection = NativeMediaOnlineConnection(peerId);
            var control = connection.CaptureNativeDestinationContext();
            var permit = NativeMediaLocalBookPermit();
            var destination = store.ReadNativeMediaDestination(peerId, mediaType);
            var revoked = false;
            void Current()
            {
                try
                {
                    permit.Require(); control(); store.RequireNativeMediaStorageKey();
                    if (revoked || timer.Elapsed >= TimeSpan.FromSeconds(60) ||
                        !ReferenceEquals(connection, NativeMediaOnlineConnection(peerId)) ||
                        NativeDestinationChoiceVersion(peerId, mediaType, connection) != version)
                        throw DeviceFileControl.Error("file_destination_native_context_changed");
                    if (Volatile.Read(ref nativeMediaWorker) != 0) throw DeviceFileControl.Error("file_media_native_worker_busy");
                }
                catch { revoked = true; throw; }
            }
            void Ready()
            {
                Current();
                if (!connection.NativeMediaUiMetadataAvailable(mediaType == "video"))
                    throw DeviceFileControl.Error("file_media_native_peer_unavailable");
                RequireNativeMediaUiDestinationConsent(peerId);
                Current();
            }
            Ready();
            using var selected = pickNative(Current);
            Ready();
            if (selected is null) canceled = true;
            else store.SetNativeMediaDestination(peerId, mediaType, destination?.Version, selected, Current);
            permit.Require();
        }
        finally { Volatile.Write(ref nativeMediaCollectionDialog, 0); }
        var result = NativeMediaUiStatus(peerId);
        if (canceled) result["canceled"] = true;
        return result;
    }

    internal JsonObject ChooseNativeMediaCollectionFolder(string peerId, string mediaType, string version,
        Func<Action, DeviceFileNativeDirectory?> pickNative)
    {
        ArgumentNullException.ThrowIfNull(pickNative);
        if (Interlocked.CompareExchange(ref nativeMediaCollectionDialog, 1, 0) != 0)
            throw DeviceFileControl.Error("media_collection_native_choice_pending");
        var timer = System.Diagnostics.Stopwatch.StartNew();
        var canceled = false;
        try
        {
            var connection = NativeMediaOnlineConnection(peerId);
            var currentControl = connection.CaptureNativeCollectionFolderContext(mediaType);
            var permit = NativeMediaLocalBookPermit(); permit.Require();
            var peer = store.LoadPeers().Single(value => value.Id == peerId);
            var intent = store.ReadNativeMediaSharedSettings(peerId, peer.PublicKey)
                ?? throw DeviceFileControl.Error("media_collection_current_intent_required");
            var preferences = store.ReadNativeMediaPreferences(peerId);
            var send = store.ReadNativeMediaSendConsent(peerId);
            var receive = store.ReadNativeMediaReceiveConsent(peerId);
            var expectedRoots = store.NativeMediaCollectionRoots(peerId);
            void Current()
            {
                permit.Require(); currentControl();
                if (!ReferenceEquals(connection, NativeMediaOnlineConnection(peerId)) || timer.Elapsed >= TimeSpan.FromSeconds(60) ||
                    connection.NativeMediaSharedUiVersion(intent) != version ||
                    !JsonNode.DeepEquals(intent, store.ReadNativeMediaSharedSettings(peerId, peer.PublicKey)) ||
                    MediaSyncSettings.Effective(intent)["collection_mode"]?.GetValue<string>() != "entire_collection" ||
                    !MediaSyncSettings.TransferRequestedFor(intent, mediaType, toPhone: true) ||
                    store.ReadNativeMediaPreferences(peerId) != preferences || store.ReadNativeMediaSendConsent(peerId) != send ||
                    store.ReadNativeMediaReceiveConsent(peerId) != receive || !send.Explicit || !(mediaType == "video" ? send.Videos : send.Photos))
                    throw DeviceFileControl.Error("media_collection_native_choice_changed");
                if (Volatile.Read(ref nativeMediaWorker) != 0)
                    throw DeviceFileControl.Error("file_media_native_worker_busy");
            }
            Current();
            // Only the native WinForms bridge supplies this callback/owner.
            // Neither renderer paths nor a receive destination are accepted.
            using var selected = pickNative(Current);
            Current();
            if (selected is null) canceled = true;
            else store.AddNativeMediaCollectionRoot(peerId, mediaType, selected, Current, expectedRoots);
            permit.Require();
        }
        finally { Volatile.Write(ref nativeMediaCollectionDialog, 0); }
        var result = NativeMediaUiStatus(peerId);
        if (canceled) result["canceled"] = true;
        return result;
    }

    private Task NativeMediaSharedPreferencesChangedAsync(string peerId, TelefonConnection connection)
    {
        try
        {
            ApplyMatchedNativeMediaPreferences(peerId, connection);
            ObserveOriginalAutomaticExport(peerId, connection);
        }
        catch (Exception error) when (error is InvalidDataException or IOException or InvalidOperationException or CryptographicException)
        { /* Shared choices stay durable; a missing local authority HOLDs IO, not metadata. */ }
        emit("MagnolieMedia.changed", new { device_id = peerId });
        return Task.CompletedTask;
    }

    internal bool ApplyMatchedNativeMediaPreferences(string peerId, TelefonConnection connection)
    {
        if (!ReferenceEquals(NativeMediaOnlineConnection(peerId), connection) || !connection.MediaSharedSettingsReady) return false;
        var permit = NativeMediaLocalBookPermit(); permit.Require();
        var currentPeer = store.LoadPeers().Single(value => value.Id == peerId);
        var body = store.ReadNativeMediaSharedSettings(peerId, currentPeer.PublicKey) ?? throw DeviceFileControl.Error("media_shared_snapshot_unavailable");
        void Current()
        {
            permit.Require();
            if (!connection.MediaSharedSettingsReady) throw DeviceFileControl.Error("media_shared_snapshot_changed");
        }
        var previous = store.ReadNativeMediaPreferences(peerId);
        var next = store.ProjectNativeMediaSharedPreferences(peerId, currentPeer.PublicKey, body, Current);
        if (next != previous)
        {
            connection.RevokeNativeMediaUiConsent();
            if (!next.AutomaticWifi) StopNativeMediaAutomatic(peerId);
            else if (!previous.AutomaticWifi && nativeAutomaticMedia.TryGetValue(peerId, out var state))
                lock (state) { state.Paused = false; state.Phase = "idle"; }
        }
        return true;
    }
    private TelefonConnection NativeMediaOnlineConnection(string peerId)
    {
        lock (gate)
            return !disposed && online.TryGetValue(peerId, out var connection) ? connection : throw DeviceFileControl.Error("file_media_native_peer_offline");
    }

    internal JsonObject NativeMediaUiStatus(string peerId)
    {
        TelefonConnection? connection; lock (gate) online.TryGetValue(peerId, out connection);
        var imagesReady = connection?.NativeMediaUiMetadataAvailable() == true;
        // Unsupported, disabled and not-yet-acknowledged peers have no advanced
        // media section. A claimed version or compiled implementation alone is
        // deliberately not a positive native availability projection.
        if (!imagesReady) return connection?.NativeMediaLegacyActivationAvailable() == true
            ? new JsonObject { ["supported"] = true, ["activation_required"] = true }
            : new JsonObject { ["supported"] = false };
        if (store.HasNativeMediaSharedSettings(peerId) && !connection!.MediaSharedControlsReady && !connection.OriginalMediaReceiveSelected)
            return new JsonObject { ["supported"] = false };
        var videosReady = connection!.NativeMediaUiMetadataAvailable(videos: true);
        var preference = store.ReadNativeMediaPreferences(peerId);
        JsonNode? Destination(string kind)
        {
            var value = store.ReadNativeMediaDestination(peerId, kind);
            if (value is not null)
            {
                var isDefault = false;
                try
                {
                    var name = store.LoadPeers().Single(peer => peer.Id == peerId).Name;
                    var expected = kind == "images"
                        ? Path.Combine(PhotoDestinationPaths.NativePicturesDirectory(), PhotoDestinationPaths.NativeFolderComponent(name))
                        : Path.Combine(VideoDestinationPaths.NativeVideosDirectory(), VideoDestinationPaths.NativeFolderComponent(name));
                    isDefault = string.Equals(Path.GetFullPath(value.NativePath).TrimEnd('\\'), Path.GetFullPath(expected).TrimEnd('\\'), StringComparison.OrdinalIgnoreCase);
                }
                catch (InvalidDataException) { }
                return new JsonObject { ["version"] = value.Version, ["display_path"] = value.NativePath, ["default"] = isDefault };
            }
            // Read-only default projection. Merely opening settings must never
            // create folders, persist a destination, or enable a transfer.
            try
            {
                var name = store.LoadPeers().Single(peer => peer.Id == peerId).Name;
                var path = kind == "images"
                    ? Path.Combine(PhotoDestinationPaths.NativePicturesDirectory(), PhotoDestinationPaths.NativeFolderComponent(name))
                    : Path.Combine(VideoDestinationPaths.NativeVideosDirectory(), VideoDestinationPaths.NativeFolderComponent(name));
                return new JsonObject { ["version"] = null, ["display_path"] = path, ["default"] = true };
            }
            catch (InvalidDataException) { return null; }
        }
        var automaticPhase = "idle"; var automaticBusy = false; var automaticExportArmed = false;
        if (nativeAutomaticMedia.TryGetValue(peerId, out var automatic) && ReferenceEquals(automatic.Connection, connection))
            lock (automatic)
            {
                automaticPhase = automatic.Phase;
                automaticBusy = automatic.Active is not null;
                automaticExportArmed = !automatic.Paused && automatic.AutomaticExport is not null;
            }
        var result = new JsonObject { ["supported"] = true, ["photos"] = preference.PhotosEnabled, ["videos"] = preference.VideosEnabled,
            ["automatic"] = preference.AutomaticWifi, ["skip_deletions"] = preference.SkipDeletions is bool skip ? JsonValue.Create(skip) : null,
            ["version"] = preference.Version, ["pictures"] = Destination("images"), ["video_destination"] = Destination("video"),
            ["metadata_ready"] = new JsonObject { ["images"] = imagesReady, ["video"] = videosReady },
            ["automatic_phase"] = automaticPhase, ["automatic_busy"] = automaticBusy,
            ["busy"] = Volatile.Read(ref nativeMediaWorker) != 0, ["deletions_ready"] = false, ["automatic_ready"] = true };
        try
        {
            result["destination_choices"] = new JsonObject {
                ["images"] = NativeDestinationChoiceVersion(peerId, "images", connection),
                ["video"] = videosReady ? NativeDestinationChoiceVersion(peerId, "video", connection) : null };
        }
        catch (InvalidDataException error) when (error.Message == "file_receive_existing_storage_key_required")
        {
            // A read-only legacy status must not bootstrap the native key.
            // No choice hint is exposed until its original context is provable.
            result["destination_choices"] = null;
        }
        if (connection.OriginalMediaReceiveSelected)
        {
            var currentPeer = store.LoadPeers().Single(value => value.Id == peerId);
            var intent = store.ReadNativeMediaSharedSettings(peerId, currentPeer.PublicKey);
            if (!connection.OriginalMediaSettingsEditable) return new JsonObject { ["supported"] = false };
            result["shared_settings"] = store.NativeMediaSharedSettingsView(peerId, currentPeer.PublicKey);
            result["original_receive_settings"] = true;
            result["original_settings_editable"] = true;
            result["shared_matched"] = connection.PrivateMediaSettingsMatched;
            result["shared_runtime_ready"] = false; // The legacy settings writer does not own this reader.
            var receive = store.ReadNativeMediaReceiveConsent(peerId);
            result["receive_consent"] = new JsonObject { ["granted"] = receive.Granted, ["version"] = receive.Version };
            result["automatic"] = automaticExportArmed;
            var send = store.ReadNativeMediaSendConsent(peerId);
            var imageBook = NativeSavedBook();
            var imageSetup = imageBook is not null && intent is not null && connection.CapturePrivatePcImageExport(intent) is not null;
            var videoSetup = imageBook is not null && intent is not null && connection.CapturePrivatePcVideoExport(intent) is not null;
            var mixedSetup = imageBook is not null && intent is not null && connection.CapturePrivatePcMixedExport(intent) is not null;
            var sendKinds = new JsonArray();
            if (imageSetup || mixedSetup || send.Explicit && send.Photos) sendKinds.Add("images");
            if (videoSetup || mixedSetup || send.Explicit && send.Videos) sendKinds.Add("video");
            if (sendKinds.Count != 0)
            {
                result["send_consent"] = new JsonObject { ["photos"] = send.Photos, ["videos"] = send.Videos, ["version"] = send.Version };
                result["send_choice_kinds"] = sendKinds;
            }
            if (imageSetup || videoSetup || mixedSetup)
            {
                result["collection_sources_supported"] = true;
                result["collection_sources_version"] = connection.NativeMediaSharedUiVersion(intent!);
                var kind = mixedSetup ? "mixed" : imageSetup ? "images" : "video";
                var roots = OriginalExportRoots(peerId, kind);
                result["collection_sources"] = new JsonArray(roots.Select(root => (JsonNode)new JsonObject {
                    ["id"] = root.Id, ["version"] = root.Version, ["media_type"] = root.MediaType, ["display_path"] = root.NativePath }).ToArray());
                if (OriginalExportChoicesReady(kind, send, roots))
                {
                    result[kind switch {
                        "mixed" => "private_pc_mixed_manual_start", "images" => "private_pc_image_manual_start",
                        _ => "private_pc_video_manual_start" }] = true;
                    result["shared_start_version"] = OriginalExportActionVersion(connection, kind, intent!, send, imageBook!, roots);
                }
            }
            else if (imageBook is null && intent is not null && SelectReopenedPhotoEnd(connection, peerId, intent, send) is { } reopened)
            {
                result["private_pc_image_manual_start"] = true;
                result["shared_start_version"] = ReopenedPhotoEndActionVersion(connection, intent, reopened);
            }
            if (intent is not null && NativeSavedBook() is { } book &&
                (receive.Granted || receive.CanInitializeFirstReceive(preference)))
            {
                var manual = OriginalReceiveAvailable(connection, intent, "manual");
                var auto = OriginalReceiveAvailable(connection, intent, "wifi");
                var armed = auto && receive.Granted && preference.OriginalAutomaticKey is { } key &&
                    key == OriginalAutomaticReceiveKey(peerId, intent, receive, book);
                result["automatic"] = armed || automaticExportArmed;
                if (manual || auto && !armed)
                {
                    result["manual_receive_setup"] = manual && !receive.Granted;
                    result["original_manual_receive"] = manual;
                    result["automatic_receive_setup"] = auto;
                    result["shared_start_version"] = OriginalReceiveActionVersion(connection, intent, receive, book);
                }
            }
            return result;
        }
        if (connection.MediaSharedControlsReady)
        {
            var currentPeer = store.LoadPeers().Single(value => value.Id == peerId);
            result["shared_settings"] = store.NativeMediaSharedSettingsView(peerId, currentPeer.PublicKey);
            result["shared_matched"] = connection.MediaSharedSettingsReady;
            // Availability/version hints only, never native file authority.
            result["shared_runtime_ready"] = connection.MediaSharedControlsReady;
            var intent = store.ReadNativeMediaSharedSettings(peerId, currentPeer.PublicKey);
            if (intent is not null && connection.MediaSharedSettingsReady && NativeMediaSharedUiChoiceAvailable(peerId, intent))
                result["shared_start_version"] = connection.NativeMediaSharedUiVersion(intent);
            var receive = store.ReadNativeMediaReceiveConsent(peerId);
            result["receive_consent"] = new JsonObject { ["granted"] = receive.Granted, ["version"] = receive.Version };
            var send = store.ReadNativeMediaSendConsent(peerId);
            result["send_consent"] = new JsonObject { ["photos"] = send.Photos, ["videos"] = send.Videos, ["version"] = send.Version };
            result["collection_sources_supported"] = true;
            if (intent is not null && connection.MediaSharedSettingsReady && MediaSyncSettings.Effective(intent)["collection_mode"]?.GetValue<string>() == "entire_collection")
                result["collection_sources_version"] = connection.NativeMediaSharedUiVersion(intent);
            var roots = new JsonArray();
            foreach (var root in store.NativeMediaCollectionRoots(peerId)) roots.Add(new JsonObject {
                ["id"] = root.Id, ["version"] = root.Version, ["media_type"] = root.MediaType, ["display_path"] = root.NativePath });
            result["collection_sources"] = roots;
        }
        return result;
    }

    private bool NativeMediaSharedUiChoiceAvailable(string peerId, JsonObject intent)
    {
        var receive = store.ReadNativeMediaReceiveConsent(peerId);
        var send = store.ReadNativeMediaSendConsent(peerId);
        return new[] { "images", "video" }.Any(kind =>
            receive.Granted && MediaSyncSettings.TransferRequestedFor(intent, kind, toPhone: false) ||
            send.Explicit && (kind == "images" ? send.Photos : send.Videos) && MediaSyncSettings.TransferRequestedFor(intent, kind, toPhone: true));
    }

    private static bool OriginalReceiveAvailable(TelefonConnection connection, JsonObject intent, string mode)
    {
        var images = MediaSyncSettings.TransferRequestedFor(intent, "images", toPhone: false);
        var video = MediaSyncSettings.TransferRequestedFor(intent, "video", toPhone: false);
        return (images || video) && MediaSyncSettings.Effective(intent)["auto_mode"]?.GetValue<string>() == mode &&
            (!video || connection.NativeMediaUiMetadataAvailable(videos: true)) &&
            connection.CapturePrivateMediaPhoneImport(intent) is not null;
    }

    private static string OriginalReceiveActionVersion(TelefonConnection connection, JsonObject intent,
        NativeMediaReceiveConsent consent, NativeBookSaveState book) =>
        connection.NativeMediaSharedUiVersion(new JsonObject { ["operation"] = "original_receive_action",
            ["settings"] = intent.DeepClone(), ["receive"] = consent.Version, ["book"] = book.BookSource });

    private NativeMediaCollectionRoot[] OriginalExportRoots(string peerId, string kind) =>
        store.NativeMediaCollectionRoots(peerId).Where(root => root.MediaType == kind ||
            kind == "mixed" && root.MediaType is "images" or "video").ToArray();

    private static bool OriginalExportChoicesReady(string kind, NativeMediaSendConsent consent, NativeMediaCollectionRoot[] roots) =>
        consent.Explicit && (kind switch {
            "mixed" => consent.Photos && consent.Videos && roots.Any(root => root.MediaType == "images") &&
                roots.Any(root => root.MediaType == "video"),
            "images" => consent.Photos && roots.Length > 0,
            _ => consent.Videos && roots.Length > 0
        });

    private static string OriginalExportActionVersion(TelefonConnection connection, string kind, JsonObject intent,
        NativeMediaSendConsent consent, NativeBookSaveState book, NativeMediaCollectionRoot[] roots) =>
        connection.NativeMediaSharedUiVersion(new JsonObject { ["operation"] = kind switch {
            "mixed" => "original_mixed_send_action", "images" => "original_image_send_action", _ => "original_video_send_action" },
            ["settings"] = intent.DeepClone(), ["send"] = consent.Version, ["book"] = book.BookSource,
            ["roots"] = new JsonArray(roots.Select(root => (JsonNode?)JsonValue.Create(root.Version)).ToArray()) });

    internal async Task<string> DispatchNativeMediaUiSharedAsync(NativeMediaUiRequest request, Func<object, Task> reply, CancellationToken token)
    {
        using var lifetime = CancellationTokenSource.CreateLinkedTokenSource(token);
        var pass = RunNativeMediaUiSharedAsync(request, lifetime.Token);
        try { await reply(new { requestId = request.RequestId, device_id = request.PeerId, ok = true, state = "running" }); }
        catch
        {
            lifetime.Cancel();
            try { await pass; } catch { /* Retain the original reply failure, after actual worker exit. */ }
            throw;
        }
        var phase = await pass;
        await reply(new { requestId = request.RequestId, device_id = request.PeerId, ok = true, state = phase });
        return phase;
    }

    internal Task<string> RunNativeMediaUiSharedAsync(NativeMediaUiRequest request, CancellationToken token)
    {
        if (request.Action != "sync_shared" || !DeviceFileControl.Hash(request.Version ?? ""))
            throw DeviceFileControl.Error("file_media_ui_request_invalid");
        token.ThrowIfCancellationRequested();
        var connection = NativeMediaOnlineConnection(request.PeerId);
        var peer = store.LoadPeers().Single(value => value.Id == request.PeerId);
        var intent = store.ReadNativeMediaSharedSettings(request.PeerId, peer.PublicKey);
        if (connection.OriginalMediaReceiveSelected)
        {
            if (intent is null)
                throw DeviceFileControl.Error("file_media_manual_intent_changed");
            if (NativeSavedBook() is not { } book)
            {
                var recovered = SelectReopenedPhotoEnd(connection, request.PeerId, intent, store.ReadNativeMediaSendConsent(request.PeerId));
                if (recovered is null || ReopenedPhotoEndActionVersion(connection, intent, recovered) != request.Version)
                    throw DeviceFileControl.Error("file_media_manual_choice_required");
                return Task.Run(() => RunNativeMediaInventoryOnceAsync(request.PeerId, intent, token, connection, reopenedPhotoEnd: recovered), token);
            }
            var imageExport = connection.CapturePrivatePcImageExport(intent);
            var mixedExport = connection.CapturePrivatePcMixedExport(intent);
            if ((mixedExport ?? imageExport ?? connection.CapturePrivatePcVideoExport(intent)) is { } export)
            {
                var kind = mixedExport is not null ? "mixed" : imageExport is null ? "video" : "images";
                var send = store.ReadNativeMediaSendConsent(request.PeerId);
                var roots = OriginalExportRoots(request.PeerId, kind);
                if (!OriginalExportChoicesReady(kind, send, roots) ||
                    OriginalExportActionVersion(connection, kind, intent, send, book, roots) != request.Version)
                    throw DeviceFileControl.Error("file_media_manual_choice_required");
                return Task.Run(() => RunNativeMediaInventoryOnceAsync(request.PeerId, intent, token, connection,
                    originalExport: new(kind, book, send, roots, peer.PublicKey, export)), token);
            }
            var consent = store.ReadNativeMediaReceiveConsent(request.PeerId);
            var preference = store.ReadNativeMediaPreferences(request.PeerId);
            var automaticSetup = OriginalReceiveAvailable(connection, intent, "wifi") &&
                !(consent.Granted && preference.OriginalAutomaticKey is { } key &&
                    key == OriginalAutomaticReceiveKey(request.PeerId, intent, consent, book));
            if ((!automaticSetup && !OriginalReceiveAvailable(connection, intent, "manual")) ||
                OriginalReceiveActionVersion(connection, intent, consent, book) != request.Version ||
                !consent.Granted && !consent.CanInitializeFirstReceive(preference))
                throw DeviceFileControl.Error("file_media_manual_choice_required");
            return RunNativeMediaInventoryOnceAsync(request.PeerId, intent.DeepClone().AsObject(), token, connection, consent, book,
                originalAutomaticSetup: automaticSetup);
        }
        if (intent is null || !connection.MediaSharedSettingsReady || connection.NativeMediaSharedUiVersion(intent) != request.Version)
            throw DeviceFileControl.Error("file_media_manual_intent_changed");
        if (!NativeMediaSharedUiChoiceAvailable(request.PeerId, intent))
            throw DeviceFileControl.Error("file_media_manual_choice_required");
        // Capture only native state; browser input carries neither intent nor grants.
        NativeMediaLocalBookPermit().Require();
        return RunNativeMediaInventoryOnceAsync(request.PeerId, intent.DeepClone().AsObject(), token, connection);
    }

    internal async Task<JsonObject> ChangeNativeMediaUiSharedSettingAsync(string peerId, string field, JsonNode value, string version)
    {
        var connection = NativeMediaOnlineConnection(peerId);
        if (!connection.MediaSharedControlsReady && !connection.OriginalMediaSettingsEditable)
            throw DeviceFileControl.Error("media_shared_controls_unavailable");
        var permit = NativeMediaLocalBookPermit(); permit.Require();
        var currentPeer = store.LoadPeers().Single(peer => peer.Id == peerId);
        if (connection.OriginalMediaReceiveSelected)
        {
            await connection.EditOriginalMediaSettingAsync(() =>
            {
                permit.Require();
                if (!ReferenceEquals(connection, NativeMediaOnlineConnection(peerId)))
                    throw DeviceFileControl.Error("media_shared_controls_unavailable");
                JsonObject Update() => store.ChangeNativeMediaSharedSetting(peerId, currentPeer.PublicKey, field, value, version);
                return field == "auto_mode" && JsonNode.DeepEquals(value, JsonValue.Create("wifi"))
                    ? RememberMixedWifiChoice(peerId, currentPeer.PublicKey, connection, Update) : Update();
            });
            RetireChangedAutomaticExport(peerId, connection);
            permit.Require(); return NativeMediaUiStatus(peerId);
        }
        store.ChangeNativeMediaSharedSetting(peerId, currentPeer.PublicKey, field, value, version);
        // An edit is shared intent, never local receive rights or an IO start.
        connection.RevokeNativeMediaUiConsent();
        await connection.SendMediaSharedSettingsAsync();
        permit.Require(); return NativeMediaUiStatus(peerId);
    }

    internal JsonObject ChangeNativeMediaUiReceiveConsent(string peerId, string version, bool granted)
    {
        var connection = NativeMediaOnlineConnection(peerId);
        if (!connection.MediaSharedControlsReady && (!connection.OriginalMediaReceiveSelected || granted))
            throw DeviceFileControl.Error("media_shared_controls_unavailable");
        var permit = NativeMediaLocalBookPermit(); permit.Require();
        if (granted && Volatile.Read(ref nativeMediaWorker) != 0) throw DeviceFileControl.Error("file_media_native_worker_busy");
        store.ChangeNativeMediaReceiveConsent(peerId, version, granted);
        connection.RevokeNativeMediaUiConsent();
        if (!granted) StopNativeMediaAutomatic(peerId);
        if (!connection.OriginalMediaReceiveSelected) ApplyMatchedNativeMediaPreferences(peerId, connection);
        permit.Require(); return NativeMediaUiStatus(peerId);
    }

    internal JsonObject ConfirmNativeMediaUiSendConsent(string peerId, string version, bool photos, bool videos, Func<bool> confirmNative)
    {
        ArgumentNullException.ThrowIfNull(confirmNative);
        if (Volatile.Read(ref nativeMediaCollectionDialog) != 0) throw DeviceFileControl.Error("media_collection_native_choice_pending");
        var connection = NativeMediaOnlineConnection(peerId);
        var permit = NativeMediaBookPermit.Capture(NativeProducerBook() ?? throw DeviceFileControl.Error("file_media_current_saved_book_required"), NativeSavedBook);
        var before = store.ReadNativeMediaSendConsent(peerId);
        if (before.Version != version) throw DeviceFileControl.Error("media_send_consent_stale_choice");
        var timer = System.Diagnostics.Stopwatch.StartNew();
        var peer = store.LoadPeers().Single(value => value.Id == peerId);
        var intent = connection.OriginalMediaReceiveSelected ? store.ReadNativeMediaSharedSettings(peerId, peer.PublicKey) : null;
        var original = intent is null ? null : videos != before.Videos && photos == before.Photos
            ? connection.CapturePrivatePcVideoExport(intent)
            : videos == before.Videos ? connection.CapturePrivatePcImageExport(intent) : null;
        if (intent is not null) original ??= connection.CapturePrivatePcMixedExport(intent);
        var increasing = photos && !before.Photos || videos && !before.Videos;
        var revokeOriginal = connection.OriginalMediaReceiveSelected && !increasing && (before.Photos != photos || before.Videos != videos);
        if (connection.OriginalMediaReceiveSelected && !revokeOriginal && original is null)
            throw DeviceFileControl.Error("media_send_consent_native_context_changed");
        void Current()
        {
            permit.Require();
            if (!ReferenceEquals(connection, NativeMediaOnlineConnection(peerId)) || !(revokeOriginal || (original?.Invoke() ?? connection.MediaSharedControlsReady)) ||
                !connection.NativeMediaUiMetadataAvailable() || timer.Elapsed > TimeSpan.FromSeconds(60))
                throw DeviceFileControl.Error("media_send_consent_native_context_changed");
            if (store.ReadNativeMediaSendConsent(peerId) != before) throw DeviceFileControl.Error("media_send_consent_stale_choice");
        }
        Current();
        if (increasing && Volatile.Read(ref nativeMediaWorker) != 0) throw DeviceFileControl.Error("file_media_native_worker_busy");
        // Only the native bridge supplies this modal-dialog callback. There is
        // no browser-confirmed bit, and dismissal never persists a choice.
        if (increasing && !confirmNative())
        {
            var canceled = NativeMediaUiStatus(peerId); canceled["canceled"] = true; return canceled;
        }
        Current();
        if (increasing && Volatile.Read(ref nativeMediaWorker) != 0) throw DeviceFileControl.Error("file_media_native_worker_busy");
        store.ChangeNativeMediaSendConsent(peerId, version, photos, videos);
        connection.RevokeNativeMediaUiConsent();
        if (before.Photos && !photos || before.Videos && !videos) StopNativeMediaAutomatic(peerId);
        permit.Require(); return NativeMediaUiStatus(peerId);
    }

    internal void RequireNativeMediaUiDestinationConsent(string peerId)
    {
        TelefonConnection? connection; lock (gate) online.TryGetValue(peerId, out connection);
        if (connection is not null && (connection.MediaSharedControlsReady || connection.OriginalMediaReceiveSelected) &&
            !store.ReadNativeMediaReceiveConsent(peerId).Granted)
            throw DeviceFileControl.Error("file_media_local_receive_consent_required");
    }

    internal void ActivateLegacyNativeMediaUi(string peerId)
        => NativeMediaLocalOperation(() => {
            var permit = NativeMediaLocalBookPermit();
            permit.Require(); NativeMediaOnlineConnection(peerId).ActivateLegacyNativeMediaPairing();
            return true;
        });

    internal JsonObject SetNativeMediaUiAutomaticMode(string peerId, string? version, bool automaticWifi)
    {
        store.RequireNativeMediaStorageKey();
        _ = NativeMediaBookPermit.Capture(NativeProducerBook() ?? throw DeviceFileControl.Error("file_media_current_saved_book_required"), NativeSavedBook);
        if (automaticWifi && Volatile.Read(ref nativeMediaWorker) != 0) throw DeviceFileControl.Error("file_media_native_worker_busy");
        var current = store.ReadNativeMediaPreferences(peerId);
        store.SetNativeMediaPreferences(peerId, version, current.PhotosEnabled, current.VideosEnabled, automaticWifi);
        if (!automaticWifi) StopNativeMediaAutomatic(peerId);
        else if (nativeAutomaticMedia.TryGetValue(peerId, out var state)) lock (state) { state.Paused = false; state.Phase = "idle"; }
        return NativeMediaUiStatus(peerId);
    }

    internal JsonObject SetNativeMediaUiChoices(string peerId, string? expectedVersion, bool photos, bool videos, bool skipDeletions)
    {
        NativeMediaLocalOperation(() => {
        store.RequireNativeMediaStorageKey();
        var permit = NativeMediaBookPermit.Capture(NativeProducerBook() ?? throw DeviceFileControl.Error("file_media_current_saved_book_required"), NativeSavedBook);
        // Preserve single-checkbox intent for both directions, but no missing
        // deletion executor is represented as complete or silently enabled.
        var current = store.ReadNativeMediaPreferences(peerId);
        if (current.Version != expectedVersion) throw DeviceFileControl.Error("file_preferences_stale_selection");
        if (photos && store.ReadNativeMediaDestination(peerId, "images") is null)
            EnsureNativeMediaDefaultDestination(peerId, "images", PhotoDestinationPaths.NativePicturesDirectory());
        if (videos && store.ReadNativeMediaDestination(peerId, "video") is null)
            EnsureNativeMediaDefaultDestination(peerId, "video", VideoDestinationPaths.NativeVideosDirectory());
        permit.Require();
        store.SetNativeMediaPreferences(peerId, expectedVersion, photos, videos, automaticWifi: current.AutomaticWifi,
            deleteFromPhone: !skipDeletions, deleteFromDesktop: !skipDeletions);
        TelefonConnection? connection; lock (gate) online.TryGetValue(peerId, out connection);
        connection?.RevokeNativeMediaUiConsent();
        permit.Require(); return true;
        });
        return NativeMediaUiStatus(peerId);
    }

    internal void EnsureNativeMediaDefaultDestination(string peerId, string mediaType, string nativeKnownFolder)
    {
        RequireNativeMediaUiDestinationConsent(peerId);
        if (store.ReadNativeMediaDestination(peerId, mediaType) is not null) return;
        SetNativeMediaDefaultDestination(peerId, mediaType, nativeKnownFolder, null);
    }

    internal JsonObject ResetNativeMediaUiDestination(string peerId, string mediaType, string version)
        => ChooseNativeMediaDestination(peerId, mediaType, version, current => {
            current();
            var parentPath = mediaType == "images" ? PhotoDestinationPaths.NativePicturesDirectory() : VideoDestinationPaths.NativeVideosDirectory();
            var name = store.LoadPeers().Single(value => value.Id == peerId && value.State == "paired").Name;
            var leaf = mediaType == "images" ? PhotoDestinationPaths.NativeFolderComponent(name) : VideoDestinationPaths.NativeFolderComponent(name);
            using var parent = DeviceFileNativeDirectory.OpenExistingForReceive(parentPath);
            current();
            try { return DeviceFileNativeDirectory.OpenExistingForReceive(Path.Combine(parent.NativePath, leaf)); }
            catch (IOException error) when (error.InnerException is System.ComponentModel.Win32Exception native && native.NativeErrorCode is 2 or 3)
            { current(); return parent.CreateChild(leaf); }
        });

    private void SetNativeMediaDefaultDestination(string peerId, string mediaType, string nativeKnownFolder, string? version)
    {
        RequireNativeMediaUiDestinationConsent(peerId);
        if (store.ReadNativeMediaDestination(peerId, mediaType)?.Version != version) throw DeviceFileControl.Error("file_destination_stale_choice");
        var permit = NativeMediaLocalBookPermit(); permit.Require();
        var peer = store.LoadPeers().Single(value => value.Id == peerId && value.State == "paired");
        var name = mediaType == "images" ? PhotoDestinationPaths.NativeFolderComponent(peer.Name)
            : mediaType == "video" ? VideoDestinationPaths.NativeFolderComponent(peer.Name)
            : throw DeviceFileControl.Error("file_media_type_invalid");
        using var parent = DeviceFileNativeDirectory.OpenExistingForReceive(nativeKnownFolder);
        DeviceFileNativeDirectory child;
        try { child = DeviceFileNativeDirectory.OpenExistingForReceive(Path.Combine(parent.NativePath, name)); }
        catch (IOException error) when (error.InnerException is System.ComponentModel.Win32Exception native && native.NativeErrorCode is 2 or 3)
        { child = parent.CreateChild(name); }
        using (child)
        {
            permit.Require(); _ = parent.CurrentReceiveIdentity();
            store.SetNativeMediaDestination(peerId, mediaType, version, child);
            permit.Require();
        }
    }

    private void EnsureConfiguredNativeMediaDefault(string peerId, string mediaType)
    {
        var preferences = store.ReadNativeMediaPreferences(peerId);
        if (!(mediaType == "images" ? preferences.PhotosEnabled : mediaType == "video" && preferences.VideosEnabled))
            throw DeviceFileControl.Error("file_media_native_choice_required");
        if (store.ReadNativeMediaDestination(peerId, mediaType) is null)
            EnsureNativeMediaDefaultDestination(peerId, mediaType, mediaType == "images"
                ? PhotoDestinationPaths.NativePicturesDirectory() : VideoDestinationPaths.NativeVideosDirectory());
    }

    internal async Task<(string Version, DeviceFileCatalogPage Page)> DiscoverNativeMediaUiAsync(string peerId, string mediaType, CancellationToken token)
        => await ExclusiveNativeMediaUiMetadataAsync(async () =>
    {
        var permit = NativeMediaBookPermit.Capture(NativeProducerBook() ?? throw DeviceFileControl.Error("file_media_current_saved_book_required"), NativeSavedBook);
        var connection = NativeMediaOnlineConnection(peerId);
        EnsureConfiguredNativeMediaDefault(peerId, mediaType); permit.Require();
        await connection.PrepareNativeMediaUiAsync(NativeSavedBook, mediaType, token); permit.Require();
        var status = await connection.ReadNativeFileSourceStatusAsync(token); permit.Require();
        var configured = await connection.PrepareNativeMediaSourceAsync(status, mediaType, token); permit.Require();
        await connection.AwaitNativeMediaDataAgreementAsync(mediaType, token); permit.Require();
        return (configured.Version, await connection.DiscoverNativeMediaAlbumsAsync(configured.Version, mediaType, token: token));
    });

    internal async Task<(string Version, DeviceFileCatalogPage Page)> PageNativeMediaUiAsync(string peerId, string mediaType, string version, string catalog, int after, CancellationToken token)
        => await ExclusiveNativeMediaUiMetadataAsync(async () => (version, await NativeMediaOnlineConnection(peerId).DiscoverNativeMediaAlbumsAsync(version, mediaType, catalog, after, token)));

    internal Task<DeviceFilePermissionResult> RequestNativeMediaUiReadAsync(string peerId, string mediaType, string? version, CancellationToken token)
        => ExclusiveNativeMediaUiMetadataAsync(async () => {
            var permit = NativeMediaLocalBookPermit();
            EnsureConfiguredNativeMediaDefault(peerId, mediaType); permit.Require();
            var connection = NativeMediaOnlineConnection(peerId);
            if (version is null)
            {
                await connection.PrepareNativeMediaUiAsync(NativeSavedBook, mediaType, token); permit.Require();
                var status = await connection.ReadNativeFileSourceStatusAsync(token); permit.Require();
                var configured = await connection.PrepareNativeMediaSourceAsync(status, mediaType, token); permit.Require();
                version = configured.Version;
                await connection.AwaitNativeMediaDataAgreementAsync(mediaType, token); permit.Require();
            }
            var result = await connection.RequestNativeMediaReadAsync(version, mediaType, token); permit.Require();
            return result;
        });

    private async Task<T> ExclusiveNativeMediaUiMetadataAsync<T>(Func<Task<T>> action)
    {
        if (Interlocked.CompareExchange(ref nativeMediaWorker, 1, 0) != 0) throw DeviceFileControl.Error("file_media_native_worker_busy");
        try { return await action(); }
        finally { Interlocked.Exchange(ref nativeMediaWorker, 0); }
    }

    internal async Task<TelefonConnection.NativeMediaAlbumOutcome> SynchronizeNativeMediaUiAsync(string peerId, string mediaType,
        string version, string catalog, string album, CancellationToken token)
    {
        NativeMediaOnlineConnection(peerId).RequireKnownNativeMediaAlbum(version, catalog, album, mediaType);
        return await SynchronizeNativeMediaAlbumFromSavedBookAsync(peerId, version, catalog, album, true, mediaType, token);
    }
}
