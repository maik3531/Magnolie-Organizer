using System.Security.Cryptography;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

internal sealed partial class TelefonConnection
{
    internal Action? NativeMediaAutomaticReadinessChanged { get; set; }
    private readonly object fileRouteGate = new();
    private readonly SemaphoreSlim fileControlIo = new(1, 1);
    private NativeFileControlSession? fileControls;
    private NativeFileControlIdentity? fileLocalIdentity;
    private bool fileRouteFaulted;
    private sealed record MixedPreflightExchange(PendingDeviceFileMixedPreflight Pending, TaskCompletionSource Ready);
    private MixedPreflightExchange? mixedPreflight;
    private long mixedPreflightGeneration;

    // The caller owns the shared pass and checks its book, SEND choices and roots.
    // A successful round trip is a setup receipt only, never a worker lease.
    internal async Task<Action> ConfirmMixedPcMediaAsync(JsonObject intent, Func<bool> nativeCurrent, CancellationToken token)
    {
        var settings = intent.DeepClone().AsObject();
        var agreement = CapturePrivateMediaAgreement(settings);
        var photos = CapturePrivatePcImageDiscovery();
        if (agreement is null || photos is null || !NativePcVideoExportChecked)
            throw DeviceFileMixedPreflight.Invalid();
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(token, cancellation);
        deadline.CancelAfter(TimeSpan.FromMilliseconds(DeviceFileMixedPreflight.LifetimeMs));
        MixedPreflightExchange? exchange = null;
        Action? requireAdmission = null;
        try
        {
            await fileControlIo.WaitAsync(deadline.Token);
            try
            {
                var owner = RequireNativeFileControls();
                var destination = new string('0', 64);
                var binding = owner.Binding(destination, senderIsLocal: true);
                var position = owner.RemoteControlWitness();
                if (binding is null || position is null)
                    throw DeviceFileMixedPreflight.Invalid();
                var generation = Volatile.Read(ref mixedPreflightGeneration);
                bool Current() => !deadline.IsCancellationRequested && nativeCurrent() && agreement() && photos() &&
                    NativePcVideoExportChecked && NativeMediaUiMetadataAvailable(videos: true) &&
                    Volatile.Read(ref mixedPreflightGeneration) == generation &&
                    ReferenceEquals(RequireNativeFileControls(owner), owner) &&
                    owner.RemoteControlWitness() == position && owner.Binding(destination, senderIsLocal: true) == binding;
                var pending = new PendingDeviceFileMixedPreflight(settings, binding, Now, () => Environment.TickCount64, Current);
                var request = pending.Request();
                var started = Environment.TickCount64;
                var expires = TelefonProtocolContract.Integer(request["expires_ms"]);
                lock (fileRouteGate)
                {
                    if (disposed || fileRouteFaulted || !ReferenceEquals(fileControls, owner) || mixedPreflight is not null)
                        throw DeviceFileMixedPreflight.Invalid();
                    exchange = new(pending, new(TaskCreationOptions.RunContinuationsAsynchronously));
                    Volatile.Write(ref mixedPreflight, exchange);
                }
                if (!await SendNativeMediaSupportFrameAsync(request, () => ReferenceEquals(Volatile.Read(ref mixedPreflight), exchange) &&
                    Environment.TickCount64 - started < DeviceFileMixedPreflight.LifetimeMs && Now() < expires, deadline.Token))
                    throw DeviceFileMixedPreflight.Invalid();
                pending.MarkWritten();
                // Deny-only guard usable under the source store's lock. The
                // file writers independently recheck the positive binding.
                requireAdmission = () =>
                {
                    token.ThrowIfCancellationRequested();
                    if (disposed || cancellation.IsCancellationRequested || !mediaSupportReaderActive ||
                        Volatile.Read(ref mixedPreflightGeneration) != generation ||
                        !ReferenceEquals(Volatile.Read(ref fileControls), owner) || !owner.NativeMetadataPositionUnchanged(position))
                        throw DeviceFileMixedPreflight.Invalid();
                };
            }
            finally { fileControlIo.Release(); }

            await exchange.Ready.Task.WaitAsync(deadline.Token);
            await fileControlIo.WaitAsync(deadline.Token);
            try
            {
                if (!ReferenceEquals(Volatile.Read(ref mixedPreflight), exchange)) throw DeviceFileMixedPreflight.Invalid();
                exchange.Pending.Consume();
                return requireAdmission;
            }
            finally { fileControlIo.Release(); }
        }
        finally
        {
            if (exchange is not null) Interlocked.CompareExchange(ref mixedPreflight, null, exchange);
        }
    }

    private async Task ObserveMixedPcMediaResultAsync(JsonObject result)
    {
        var original = Volatile.Read(ref mixedPreflight);
        if (original is null) return;
        await fileControlIo.WaitAsync(cancellation);
        try
        {
            if (!ReferenceEquals(Volatile.Read(ref mixedPreflight), original)) return;
            original.Pending.Observe(result);
            original.Ready.TrySetResult();
        }
        catch (InvalidDataException) { /* Ignore unrelated or invalid replies; no storage and no authorization. */ }
        finally { fileControlIo.Release(); }
    }

    private void StopMixedPcMediaPreflight()
    {
        Interlocked.Increment(ref mixedPreflightGeneration);
        Interlocked.Exchange(ref mixedPreflight, null)?.Ready.TrySetCanceled();
    }

    internal NativeFileControlSession OpenNativeFileControls(Func<NativeLocalFileGrant?> currentLocal)
    {
        ArgumentNullException.ThrowIfNull(currentLocal);
        if (!FileMetadataReady()) throw DeviceFileControl.Error("file_control_metadata_pending");
        var identity = store.ReadFileIdentity();
        var owner = new NativeFileControlSession(identity, () => CurrentFileControlPeer(identity), currentLocal);
        lock (fileRouteGate)
        {
            if (disposed || fileRouteFaulted || fileControls is not null)
            { owner.Dispose(); throw DeviceFileControl.Error("file_control_native_owner_unavailable"); }
            fileControls = owner; fileLocalIdentity = identity;
        }
        return owner;
    }

    private NativeFileControlPeer? CurrentFileControlPeer(NativeFileControlIdentity expected)
    {
        try
        {
            if (!FileMetadataReady()) return null;
            var local = store.ReadFileIdentity();
            if (local != expected) { CloseNativeFileRoute(); return null; }
            var current = store.LoadPeers().SingleOrDefault(value => value.Id == peer.Id);
            if (!FileMetadataChannelCurrent(current) || !FileMetadataReady()) return null;
            var personal = store.PersonalSettings(peer.Id);
            return new(current!.Id, Convert.ToHexString(SHA256.HashData(current.PublicKey)).ToLowerInvariant(), this,
                true, current.State == "paired", personal.OwnDevice, personal.RemoteOwnDevice, true, current.FilePairingEpoch);
        }
        catch { CloseNativeFileRoute(); throw; }
    }

    private NativeFileControlSession RequireNativeFileControls(NativeFileControlSession? expected = null)
    {
        NativeFileControlSession owner;
        lock (fileRouteGate)
        {
            if (disposed || fileRouteFaulted || fileControls is null || expected is not null && !ReferenceEquals(expected, fileControls))
                throw DeviceFileControl.Error("file_control_native_owner_changed");
            owner = fileControls;
        }
        if (!FileMetadataReady()) throw DeviceFileControl.Error("file_control_metadata_pending");
        return owner;
    }

    internal async Task<bool> SendNativeFileControlsAsync()
    {
        await fileControlIo.WaitAsync(cancellation);
        try
        {
            var sent = await SendNativeFileControlsCoreAsync(RequireNativeFileControls()); CheckNativeMediaSendControl(); return sent;
        }
        finally { fileControlIo.Release(); }
    }

    private async Task<bool> SendNativeFileControlsCoreAsync(NativeFileControlSession owner)
    {
        if (!owner.NeedsPacket) return false;
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(cancellation);
        deadline.CancelAfter(TimeSpan.FromSeconds(15));
        await writer.WaitAsync(deadline.Token);
        var outputStarted = false;
        try
        {
            RequireNativeFileControls(owner);
            var packet = owner.Packet();
            var message = DeviceFileControlEnvelope.Create(packet, Now());
            var envelope = Seal(message);
            outputStarted = true;
            await TelefonCoordinator.WriteFrameAsync(stream, envelope, deadline.Token);
            lastSentMs = Now();
            RequireNativeFileControls(owner);
            DeviceFileControlEnvelope.Validate(message, Now());
            owner.MarkSent(packet); // Actual secure write, never enqueue acceptance.
            return true;
        }
        catch
        {
            CloseNativeFileRoute();
            if (outputStarted) stream.Dispose();
            throw;
        }
        finally { writer.Release(); }
    }

    partial void ReceiveNativeFileMessage(JsonObject message, ref Task? handling)
    {
        handling = ReceiveNativeFileControlAsync(message);
    }

    private async Task ReceiveNativeFileControlAsync(JsonObject message)
    {
        var kind = message["kind"]?.GetValue<string>();
        if (kind == DeviceFileMixedPreflight.ResultKind)
        {
            await ObserveMixedPcMediaResultAsync(message);
            return;
        }
        if (kind == DeviceFileMixedPreflight.RequestKind) return; // This side only initiates PC export.
        if (kind is DeviceFileAcceptanceEnvelope.Kind or DeviceFileChunkEnvelope.RequestKind or DeviceFileSavedEnvelope.Kind or DevicePublishedReadbackEnvelope.Kind)
        {
            await ReceiveNativeMediaSendAsync(message);
            return;
        }
        if (kind == DeviceFileChunkEnvelope.ResultKind)
        {
            await ReceiveNativeMediaChunkAsync(message);
            return;
        }
        if (kind == DeviceFileOfferEnvelope.Kind)
        {
            await ReceiveNativeSourceOfferAsync(message);
            return;
        }
        bool commandPending;
        lock (fileRouteGate) commandPending = nativeSourceCommand is not null;
        if (kind is DeviceFileSources.CatalogKind or DeviceFileSources.PermissionResultKind or DeviceFileSources.RunResultKind or DeviceFileSources.MediaKind or DeviceFileSources.ResumeKind || kind == DeviceFileSources.ResultKind && commandPending)
        {
            await ReceiveNativeSourceCommandAsync(message);
            return;
        }
        if (message["kind"]?.GetValue<string>() == DeviceFileSources.ResultKind)
        {
            await ReceiveNativeSourceStatusAsync(message);
            return;
        }
        // Reserved but unjoined data cannot enter the generic inbox/outbox.
        if (message["kind"]?.GetValue<string>() != DeviceFileControl.Kind)
        {
            CloseNativeFileRoute();
            throw DeviceFileControl.Error("file_control_data_handler_unavailable");
        }
        await fileControlIo.WaitAsync(cancellation);
        try
        {
            var owner = RequireNativeFileControls();
            var packet = DeviceFileControlEnvelope.Validate(message, Now());
            NativeFileControlIdentity identity;
            lock (fileRouteGate) identity = fileLocalIdentity ?? throw DeviceFileControl.Error("file_control_native_owner_changed");
            var current = CurrentFileControlPeer(identity) ?? throw DeviceFileControl.Error("file_control_native_scope_changed");
            owner.ObserveRemote(packet, current);
            CheckNativeSourceStatusControl(owner);
            CheckNativeSourceCommandControl(owner);
            CheckNativeMediaTransferControl();
            CheckNativeMediaSendControl();
            await SendNativeFileControlsCoreAsync(owner);
        }
        catch { CloseNativeFileRoute(); throw; }
        finally { fileControlIo.Release(); }
        // The secure control/echo may complete SEND/RECEIVE readiness after an
        // automatic attempt returned waiting_for_phone. Recheck on the existing
        // service loop, outside the control lane; this is not a content hint.
        NativeMediaAutomaticReadinessChanged?.Invoke();
    }

    partial void CloseNativeFileRoute()
    {
        NativeFileControlSession? owner;
        lock (fileRouteGate)
        {
            fileRouteFaulted = true; owner = fileControls;
            fileControls = null; fileLocalIdentity = null;
        }
        CloseNativeSourceStatus();
        CloseNativeSourceCommands();
        CloseNativeMediaData();
        CloseNativeMediaSend();
        StopMixedPcMediaPreflight();
        owner?.Dispose();
    }
}
