using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows.Tests;

internal static class DeviceFileMixedPreflightTests
{
    internal static Task RunAsync()
    {
        const string sender = "11111111-1111-4111-8111-111111111111";
        const string receiver = "22222222-2222-4222-8222-222222222222";
        var settings = MediaSyncSettings.Create(sender);
        foreach (var (field, value) in new (string, JsonNode)[] {
            ("enabled", JsonValue.Create(true)!), ("videos_enabled", JsonValue.Create(true)!),
            ("direction", JsonValue.Create("pc_to_phone")!), ("collection_mode", JsonValue.Create("entire_collection")!),
            ("auto_mode", JsonValue.Create("wifi")!)
        })
            settings = MediaSyncSettings.Change(settings, sender, receiver, field, value);
        var binding = new DeviceTransferBinding(sender, receiver, new string('a', 64), new string('b', 64),
            new string('c', 64), new string('0', 64));
        const long start = 90_000;
        var request = DeviceFileMixedPreflight.CreateRequest(settings, binding, start);
        var body = request["body"]!.AsObject();
        // Same settings mutations and binding as the Linux codec.
        TestAssert.That(body["settings_sha256"]!.GetValue<string>() == "fd97c938adcfb40b3b9f753e00fc67d0bf3802e1569e5f8dc906e82c576de644" &&
            body["binding_sha256"]!.GetValue<string>() == "798bbece276db81847fd1009cc505458068e603c8d2ca1db140affd2d9cad714",
            "Windows did not emit the canonical Linux settings and control witnesses.");
        var result = Ready(request, start + 1);
        DeviceFileMixedPreflight.RequireResult(result, request, settings, binding, start + 1);

        void Reject(Action<JsonObject> alter, long now = start + 1)
        {
            var changed = result.DeepClone().AsObject();
            alter(changed);
            TestAssert.Throws<InvalidDataException>(() =>
                DeviceFileMixedPreflight.RequireResult(changed, request, settings, binding, now),
                "A result with the wrong request, witness, fields or expiry was accepted.");
        }
        Reject(reply => reply["body"]!["request_id"] = Guid.NewGuid().ToString("D"));
        Reject(reply => reply["body"]!["binding_sha256"] = new string('f', 64));
        Reject(reply => reply["body"]!["settings_sha256"] = new string('f', 64));
        Reject(reply => reply["body"]!["videos"] = true);
        Reject(reply => reply["created_ms"] = start - 1);
        Reject(reply => reply["created_ms"] = start + 250);
        Reject(reply => reply["expires_ms"] = start + DeviceFileMixedPreflight.LifetimeMs + 1);
        Reject(reply => reply["message_id"] = request["message_id"]!.DeepClone());
        Reject(_ => { }, start + DeviceFileMixedPreflight.LifetimeMs);
        TestAssert.Throws<InvalidDataException>(() => DeviceFileMixedPreflight.RequireResult(result, request, settings,
            binding with { PermissionEpoch = new string('d', 64) }, start + 1), "A changed native control binding was accepted.");
        var photoOnly = MediaSyncSettings.Change(settings, sender, receiver, "videos_enabled", JsonValue.Create(false)!);
        TestAssert.Throws<InvalidDataException>(() => DeviceFileMixedPreflight.CreateRequest(photoOnly, binding, start),
            "A mixed request was issued for a photo-only choice.");

        long tick = 1, wall = start;
        bool current = true;
        PendingDeviceFileMixedPreflight Begin() => new(settings, binding, () => wall, () => tick, () => current);
        var pending = Begin();
        var ready = Ready(pending.Request(), wall);
        TestAssert.Throws<InvalidDataException>(() => pending.Observe(ready), "An unwritten request admitted a reply.");
        pending.MarkWritten();
        TestAssert.Throws<InvalidDataException>(() => pending.Request(), "A written request was returned again.");
        TestAssert.Throws<InvalidDataException>(pending.Consume, "A request without a result was consumed.");
        pending.Observe(ready);
        TestAssert.Throws<InvalidDataException>(() => pending.Observe(ready), "The preflight accepted a replay.");
        pending.Consume();
        TestAssert.Throws<InvalidDataException>(pending.Consume, "The preflight was consumed twice.");

        void LostAfterReply(Action withdraw, Action restore)
        {
            var original = Begin();
            var response = Ready(original.Request(), wall);
            original.MarkWritten();
            original.Observe(response);
            withdraw();
            TestAssert.Throws<InvalidDataException>(original.Consume, "A displaced or expired owner consumed a ready reply.");
            restore();
            TestAssert.Throws<InvalidDataException>(original.Consume, "A displaced or expired owner revived.");
        }
        LostAfterReply(() => current = false, () => current = true);
        LostAfterReply(() => tick += DeviceFileMixedPreflight.LifetimeMs, () => tick = 1);
        LostAfterReply(() => wall += DeviceFileMixedPreflight.LifetimeMs, () => wall = start);
        pending = Begin();
        pending.Close();
        TestAssert.Throws<InvalidDataException>(() => pending.Request(), "A canceled owner emitted a request.");
        return Task.CompletedTask;
    }

    internal static JsonObject Ready(JsonObject pendingRequest, long now)
    {
        var result = pendingRequest.DeepClone().AsObject();
        result["kind"] = DeviceFileMixedPreflight.ResultKind;
        result["message_id"] = "33333333-3333-4333-8333-333333333333";
        result["created_ms"] = now;
        result["body"]!["request_id"] = pendingRequest["message_id"]!.DeepClone();
        return result;
    }
}
