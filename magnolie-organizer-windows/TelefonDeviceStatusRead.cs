using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

internal sealed partial class TelefonCoordinator
{
    private sealed class StatusReadWait
    {
        internal required string PeerId, RequestId, MessageId;
        internal required byte[] PublicKey;
        internal required TelefonConnection Connection;
        internal required bool Include;
        internal required int Version;
        internal required long Deadline;
        internal required CancellationTokenSource Cancellation;
        internal readonly TaskCompletionSource<StatusReadResult> Completion = new(TaskCreationOptions.RunContinuationsAsynchronously);
    }
    private sealed record StatusReadResult(string PeerId, byte[] PublicKey, TelefonConnection Connection, bool Include,
        int Version, JsonObject Report, long Received, long Expires, long ReceivedTick);
    private readonly TimeProvider statusResultClock;
    private bool StatusResultExpired(StatusReadResult result, long tick) =>
        tick < result.ReceivedTick ||
        statusResultClock.GetElapsedTime(result.ReceivedTick, tick) >= TimeSpan.FromMilliseconds(result.Expires - result.Received);
    private readonly Dictionary<string, StatusReadWait> statusReads = new(StringComparer.Ordinal);
    private readonly Dictionary<string, long> retiredStatusReads = new(StringComparer.Ordinal);
    private readonly Dictionary<string, StatusReadResult> statusReadResults = new(StringComparer.Ordinal);
    private void PurgeStatusReads()
    {
        var now = Environment.TickCount64;
        foreach (var key in retiredStatusReads.Where(item => item.Value <= now).Select(item => item.Key).ToArray()) retiredStatusReads.Remove(key);
        var tick = statusResultClock.GetTimestamp();
        foreach (var key in statusReadResults.Where(item => StatusResultExpired(item.Value, tick)).Select(item => item.Key).ToArray()) statusReadResults.Remove(key);
    }
    internal async Task<string> ReadDeviceStatusAsync(string id, string fingerprint, string? revision, string queryId,
        bool includeIdentifiers, CancellationToken cancellation, bool timeZone = false)
    {
        cancellation.ThrowIfCancellationRequested();
        if (!TelefonProtocolContract.IsUuidV4(queryId)) throw new InvalidDataException("invalid_status_request");
        StatusReadWait pending;
        lock (gate)
        {
            PurgeStatusReads(); CheckMcpRevision(revision);
            var peer = RequireMcpPeer(id, fingerprint);
            if (includeIdentifiers && timeZone || !Enabled || !online.TryGetValue(id, out var source) || !source.StatusReadReady(includeIdentifiers, timeZone)) throw new InvalidOperationException("device_status_not_granted");
            if (statusReads.Count >= 8 || statusReads.Count + retiredStatusReads.Count >= 128 || statusReadResults.Count >= 8)
                throw new InvalidOperationException("device_status_busy");
            if (statusReads.ContainsKey(queryId) || retiredStatusReads.ContainsKey(queryId)) throw new McpConflictException();
            var body = DeviceStatusRequest(queryId, peer.Capabilities["device_status"]?["versions"] as JsonArray, includeIdentifiers, timeZone);
            pending = new StatusReadWait { PeerId = id, PublicKey = peer.PublicKey.ToArray(), Connection = source,
                RequestId = queryId, MessageId = Guid.NewGuid().ToString("D"), Include = includeIdentifiers,
                Version = body["version"]?.GetValue<int>() ?? 1, Deadline = Environment.TickCount64 + 10000,
                Cancellation = CancellationTokenSource.CreateLinkedTokenSource(cancellation) };
            statusReads.Add(queryId, pending);
        }
        try
        {
            await RequestDeviceStatusAsync(id, queryId, includeIdentifiers, ephemeral: true, messageId: pending.MessageId);
            var result = await pending.Completion.Task.WaitAsync(TimeSpan.FromSeconds(10), pending.Cancellation.Token);
            lock (gate)
            {
                pending.Cancellation.Token.ThrowIfCancellationRequested();
                if (!online.TryGetValue(id, out var current) || !ReferenceEquals(current, pending.Connection) ||
                    !current.StatusReadReady(includeIdentifiers, timeZone) || Environment.TickCount64 >= pending.Deadline ||
                    !Peers.Any(peer => peer.Id == id && peer.PublicKey.SequenceEqual(pending.PublicKey))) throw new InvalidOperationException("device_status_source_changed");
                if (StatusResultExpired(result, statusResultClock.GetTimestamp()))
                    throw new InvalidOperationException("device_status_expired");
                statusReadResults[queryId] = result;
            }
            return queryId;
        }
        finally
        {
            lock (gate)
            {
                statusReads.Remove(queryId);
                // Request skew + normal report lifetime + report skew. A late
                // scoped reply must never fall into the ordinary GUI/cache path.
                retiredStatusReads[queryId] = Math.Max(Environment.TickCount64, pending.Deadline) + 15 * 60 * 1000;
                pending.Cancellation.Dispose();
            }
        }
    }
    private bool RejectMcpStatusRead(TelefonConnection source, TelefonPeer peer, TelefonAck ack)
    {
        lock (gate)
        {
            var pending = statusReads.Values.FirstOrDefault(item => item.MessageId == ack.MessageId && item.PeerId == peer.Id);
            if (pending is null || ack.Status != "rejected" || !pending.PublicKey.SequenceEqual(peer.PublicKey) ||
                !ReferenceEquals(source, pending.Connection) || !online.TryGetValue(peer.Id, out var current) || !ReferenceEquals(current, source) ||
                pending.Cancellation.IsCancellationRequested || Environment.TickCount64 >= pending.Deadline) return false;
            return pending.Completion.TrySetException(new IOException("device_status_" + ack.Error));
        }
    }
    private TelefonAck? AcceptMcpStatusRead(TelefonConnection source, TelefonPeer peer, JsonObject message)
    {
        if (message["body"] is not JsonObject body || body["request_id"] is not JsonValue value || !value.TryGetValue<string>(out var query)) return null;
        lock (gate)
        {
            PurgeStatusReads();
            statusReads.TryGetValue(query, out var pending);
            if (pending is null && !retiredStatusReads.ContainsKey(query))
                return TelefonProtocolContract.TryInteger(body["version"], out var unsolicitedVersion) && unsolicitedVersion == TelefonTimeZoneContract.Version
                    ? new(message["message_id"]?.GetValue<string>() ?? "", "rejected", "expired") : null;
            var messageId = message["message_id"]?.GetValue<string>() ?? "";
            try
            {
                var receivedAt = statusResultClock.GetTimestamp();
                var now = statusResultClock.GetUtcNow().ToUnixTimeMilliseconds();
                TelefonMessageContract.ValidateMessage(message, now, true);
                TelefonDeviceStatusContract.ValidateReport(body);
                if (pending is null) return new(messageId, "rejected", "expired");
                if (pending.PeerId != peer.Id || !pending.PublicKey.SequenceEqual(peer.PublicKey) || !ReferenceEquals(source, pending.Connection) ||
                    !online.TryGetValue(peer.Id, out var current) || !ReferenceEquals(source, current) || !source.StatusReadReady(pending.Include, pending.Version == TelefonTimeZoneContract.Version))
                    return new(messageId, "rejected", "not_granted");
                if (pending.Completion.Task.IsCompleted || pending.Cancellation.IsCancellationRequested || Environment.TickCount64 >= pending.Deadline ||
                    now >= TelefonProtocolContract.Integer(message["expires_ms"])) return new(messageId, "rejected", "expired");
                var expires = TelefonProtocolContract.Integer(message["expires_ms"]);
                var ttl = expires - TelefonProtocolContract.Integer(message["created_ms"]);
                var version = body["version"]?.GetValue<int>() ?? (body.ContainsKey("app_version") ? 3 : body.ContainsKey("sdk_int") ? 2 : 1);
                if (ttl > (pending.Include ? 60000 : 300000) || version != pending.Version || !pending.Include && body.ContainsKey("identifiers"))
                    return new(messageId, "rejected", "invalid_schema");
                // Keep UTC as report metadata; result dispatch uses the local interval captured here.
                pending.Completion.TrySetResult(new(pending.PeerId, pending.PublicKey, source, pending.Include, version,
                    body.DeepClone().AsObject(), now, Math.Min(expires, now + 60000), receivedAt));
                return new(messageId, "accepted", "none");
            }
            catch (TelefonMessageException error) { return new(error.MessageId, "rejected", error.Error); }
            catch (Exception error) when (error is InvalidDataException or InvalidOperationException or FormatException)
            { return new(messageId, "rejected", "invalid_schema"); }
        }
    }
    internal bool CancelDeviceStatus(string id, string fingerprint, string queryId)
    {
        lock (gate)
        {
            PurgeStatusReads();
            var cancelled = false;
            if (statusReads.TryGetValue(queryId, out var pending) && pending.PeerId == id && TelefonCrypto.Fingerprint(pending.PublicKey).Equals(fingerprint, StringComparison.OrdinalIgnoreCase))
            { pending.Cancellation.Cancel(); cancelled = true; }
            if (statusReadResults.TryGetValue(queryId, out var result) && result.PeerId == id && TelefonCrypto.Fingerprint(result.PublicKey).Equals(fingerprint, StringComparison.OrdinalIgnoreCase))
            { statusReadResults.Remove(queryId); cancelled = true; }
            return cancelled;
        }
    }
    internal JsonObject CurrentMcpDeviceStatus(string queryId)
    {
        lock (gate)
        {
            PurgeStatusReads();
            if (!statusReadResults.Remove(queryId, out var result) || !online.TryGetValue(result.PeerId, out var current) ||
                !ReferenceEquals(current, result.Connection) || !current.StatusReadReady(result.Include, result.Version == TelefonTimeZoneContract.Version) ||
                !Peers.Any(peer => peer.Id == result.PeerId && peer.PublicKey.SequenceEqual(result.PublicKey)) ||
                StatusResultExpired(result, statusResultClock.GetTimestamp()))
                return new() { ["ok"] = false, ["code"] = "source_changed" };
            return new() { ["ok"] = true, ["deviceStatus"] = new JsonObject { ["peer_id"] = result.PeerId,
                ["fingerprint"] = TelefonCrypto.Fingerprint(result.PublicKey), ["transport"] = current.StatusReadTransport, ["protocol_version"] = result.Version,
                ["received_ms"] = result.Received, ["expires_ms"] = result.Expires, ["include_identifiers"] = result.Include,
                ["report"] = result.Report.DeepClone(), ["source_verified"] = true, ["request_correlated"] = true, ["persisted"] = false } };
        }
    }
    internal async Task<JsonObject?> ReadOwnTimeZoneAsync(CancellationToken cancellation)
    {
        string id, fingerprint;
        lock (gate)
        {
            var peers = Peers;
            if (peers.Length != 1 || !online.TryGetValue(peers[0].Id, out var source) || !source.StatusReadReady(false, true)) return null;
            id = peers[0].Id; fingerprint = TelefonCrypto.Fingerprint(peers[0].PublicKey);
        }
        var query = Guid.NewGuid().ToString("D");
        try
        {
            await ReadDeviceStatusAsync(id, fingerprint, null, query, false, cancellation, timeZone: true).ConfigureAwait(false);
            var result = CurrentMcpDeviceStatus(query);
            if (result["ok"]?.GetValue<bool>() != true || result["deviceStatus"]?["report"] is not JsonObject report || report["state"]?.GetValue<string>() != "available") return null;
            return new JsonObject { ["zone"] = report["time_zone"]!.DeepClone(), ["captured_ms"] = report["captured_ms"]!.DeepClone() };
        }
        finally { CancelDeviceStatus(id, fingerprint, query); }
    }

    private async Task<JsonObject> ExecuteMcpStatusAsync(JsonObject request, CancellationToken cancellation)
    {
        try
        {
            var action = McpText(request, "action", true); var id = McpText(request, "peerId", true);
            var fingerprint = McpText(request, "fingerprint", true); var query = McpText(request, "queryId", true);
            if (!TelefonProtocolContract.IsUuidV4(query)) return new() { ["ok"] = false, ["code"] = "invalid_selection" };
            if (action == "device_status_cancel") return new() { ["ok"] = true, ["action"] = action,
                ["cancelled"] = CancelDeviceStatus(id, fingerprint, query), ["persisted"] = false };
            var include = request["includeIdentifiers"] is not null && McpFlag(request, "includeIdentifiers");
            var token = await ReadDeviceStatusAsync(id, fingerprint, McpText(request, "expectedRevision", true), query, include, cancellation);
            return new() { ["ok"] = true, ["action"] = action, ["deviceStatusToken"] = token, ["persisted"] = false };
        }
        catch (McpConflictException) { return new() { ["ok"] = false, ["code"] = "conflict" }; }
        catch (McpRequestException) { return new() { ["ok"] = false, ["code"] = "invalid_selection" }; }
        catch (OperationCanceledException) { return new() { ["ok"] = false, ["code"] = "cancelled" }; }
        catch (TimeoutException) { return new() { ["ok"] = false, ["code"] = "native_timeout" }; }
        catch (InvalidOperationException error) { return new() { ["ok"] = false, ["code"] = error.Message == "device_status_busy" ? "native_busy" : "not_granted" }; }
        catch (InvalidDataException) { return new() { ["ok"] = false, ["code"] = "invalid_selection" }; }
        catch (IOException) { return new() { ["ok"] = false, ["code"] = "native_operation_failed" }; }
    }
}

internal sealed partial class TelefonConnection
{
    private readonly Func<TelefonConnection, TelefonPeer, JsonObject, TelefonAck?>? receiveStatusRead;
    internal string StatusReadTransport => transport;
    internal bool StatusReadReady(bool includeIdentifiers, bool timeZone = false)
    {
        if (disposed || transport != "wifi" && !(timeZone && transport == "bluetooth") || cancellation.IsCancellationRequested || store.RestoreFenced || !freshCapabilities || !freshGrants) return false;
        var peers = store.LoadPeers();
        var current = peers.SingleOrDefault(value => value.Id == peer.Id && value.PublicKey.SequenceEqual(peer.PublicKey));
        if (peers.Count != 1 || current is null || current.State != "paired" || current.Grants["device_status"]?.GetValue<bool>() != true ||
            !TelefonCoordinator.RemoteCapability(current, "device_status") || current.Capabilities["device_status"]?["versions"] is not JsonArray versions ||
             !versions.Any(value => TelefonProtocolContract.Integer(value) == 1)) return false;
        if (timeZone)
        {
            var personal = store.PersonalSettings(peer.Id);
            if (!freshOwnSettings || !personal.OwnDevice || !personal.RemoteOwnDevice || store.LocalGrants()["device_status"]?.GetValue<bool>() != true ||
                !versions.Any(value => TelefonProtocolContract.Integer(value) == TelefonTimeZoneContract.Version)) return false;
        }
        return !includeIdentifiers || freshOwnSettings && store.IdentifiersAllowed(current);
    }
    private async Task<bool> HandleMcpStatusReadAsync(JsonObject message)
    {
        if (message["kind"]?.GetValue<string>() != "device_status.report") return false;
        var ack = receiveStatusRead?.Invoke(this, peer, message);
        if (ack is null) return false;
        await SendPlainAsync(new JsonObject { ["type"] = "ack", ["message_id"] = ack.MessageId, ["status"] = ack.Status, ["error"] = ack.Error });
        return true;
    }
}
