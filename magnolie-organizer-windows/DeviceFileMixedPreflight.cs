using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

internal static class DeviceFileMixedPreflight
{
    internal const string RequestKind = "file_transfer.media_mixed_preflight";
    internal const string ResultKind = "file_transfer.media_mixed_preflight.result";
    internal const long LifetimeMs = 10_000;
    private const long MaximumWallMs = 253402300799999;
    private static readonly string[] BodyFields = ["format", "settings_sha256", "binding_sha256"];

    internal static InvalidDataException Invalid() => DeviceFileControl.Error("media_mixed_preflight_invalid");

    internal static JsonObject CreateRequest(JsonObject settings, DeviceTransferBinding binding, long now)
    {
        if (now < 0 || now > MaximumWallMs - LifetimeMs) throw Invalid();
        return new JsonObject {
            ["type"] = "message", ["v"] = 1, ["message_id"] = Guid.NewGuid().ToString("D"),
            ["kind"] = RequestKind, ["created_ms"] = now, ["expires_ms"] = now + LifetimeMs,
            ["body"] = Witness(settings, binding)
        };
    }

    internal static void RequireResult(JsonObject result, JsonObject request, JsonObject settings, DeviceTransferBinding binding, long now)
    {
        var original = ReadBody(request, RequestKind, BodyFields, now);
        if (!JsonNode.DeepEquals(original, Witness(settings, binding))) throw Invalid();
        var body = ReadBody(result, ResultKind, [.. BodyFields, "request_id"], now);
        var expected = original.DeepClone().AsObject();
        expected["request_id"] = request["message_id"]!.DeepClone();
        if (JsonNode.DeepEquals(result["message_id"], request["message_id"]) ||
            TelefonProtocolContract.Integer(result["created_ms"]) < TelefonProtocolContract.Integer(request["created_ms"]) ||
            !JsonNode.DeepEquals(result["expires_ms"], request["expires_ms"]) ||
            !JsonNode.DeepEquals(body, expected)) throw Invalid();
    }

    private static JsonObject Witness(JsonObject settings, DeviceTransferBinding binding)
    {
        binding.Validate();
        var values = MediaSyncSettings.Effective(settings);
        if (values["collection_mode"]?.GetValue<string>() != "entire_collection" ||
            values["direction"]?.GetValue<string>() != "pc_to_phone" ||
            values["enabled"]?.GetValue<bool>() != true || values["photos_enabled"]?.GetValue<bool>() != true ||
            values["videos_enabled"]?.GetValue<bool>() != true ||
            binding.DestinationToken != new string('0', 64)) throw Invalid();
        return new JsonObject {
            ["format"] = 1,
            ["settings_sha256"] = DeviceFileControl.Digest("magnolie-mixed-settings-v1\0", settings),
            ["binding_sha256"] = DeviceFileControl.Digest("magnolie-mixed-control-v1\0", binding.Snapshot())
        };
    }

    private static JsonObject ReadBody(JsonObject message, string kind, string[] fields, long now)
    {
        TelefonProtocolContract.ExactObject(message, "type", "v", "message_id", "kind", "created_ms", "expires_ms", "body");
        var created = TelefonProtocolContract.Integer(message["created_ms"]);
        var expires = TelefonProtocolContract.Integer(message["expires_ms"]);
        var id = message["message_id"] is JsonValue value && value.TryGetValue<string>(out var text) ? text : null;
        if (!JsonNode.DeepEquals(message["type"], JsonValue.Create("message")) ||
            TelefonProtocolContract.Integer(message["v"]) != 1 || !JsonNode.DeepEquals(message["kind"], JsonValue.Create(kind)) ||
            !TelefonProtocolContract.IsUuidV4(id) || created < 0 || created > now || now >= expires ||
            expires > MaximumWallMs || expires - created > LifetimeMs) throw Invalid();
        var body = TelefonProtocolContract.ExactObject(message["body"]!, fields);
        if (TelefonProtocolContract.Integer(body["format"]) != 1) throw Invalid();
        return body;
    }
}

// Serialized by the caller's original connection lane. The result is metadata;
// no provider, library root or worker is opened by this owner.
internal sealed class PendingDeviceFileMixedPreflight
{
    private readonly JsonObject settings;
    private readonly DeviceTransferBinding binding;
    private readonly Func<long> wall;
    private readonly Func<long> monotonic;
    private readonly Func<bool> current;
    private readonly long started, created;
    private readonly JsonObject request;
    private bool written, ready, closed;

    internal PendingDeviceFileMixedPreflight(JsonObject settings, DeviceTransferBinding binding,
        Func<long> wall, Func<long> monotonic, Func<bool> current)
    {
        this.settings = settings.DeepClone().AsObject();
        this.binding = binding;
        this.wall = wall;
        this.monotonic = monotonic;
        this.current = current;
        started = monotonic();
        created = wall();
        request = DeviceFileMixedPreflight.CreateRequest(this.settings, binding, created);
    }

    private void RequireCurrent()
    {
        var elapsed = monotonic() - started;
        var now = wall();
        if (closed || elapsed < 0 || elapsed >= DeviceFileMixedPreflight.LifetimeMs ||
            now < created || now >= created + DeviceFileMixedPreflight.LifetimeMs || !current())
        {
            closed = true;
            throw DeviceFileMixedPreflight.Invalid();
        }
    }

    internal JsonObject Request()
    {
        RequireCurrent();
        if (written) throw DeviceFileMixedPreflight.Invalid();
        return request.DeepClone().AsObject();
    }

    internal void MarkWritten()
    {
        RequireCurrent();
        if (written) throw DeviceFileMixedPreflight.Invalid();
        written = true;
    }

    internal void Observe(JsonObject result)
    {
        RequireCurrent();
        if (!written || ready) throw DeviceFileMixedPreflight.Invalid();
        DeviceFileMixedPreflight.RequireResult(result, request, settings, binding, wall());
        ready = true;
    }

    internal void Consume()
    {
        RequireCurrent();
        if (!ready) throw DeviceFileMixedPreflight.Invalid();
        Close();
    }

    internal void Close() => closed = true;
}
