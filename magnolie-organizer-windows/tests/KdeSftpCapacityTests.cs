using System.Buffers.Binary;
using System.Text;
using System.Text.Json.Nodes;
using MagnolieOrganizer.Windows;

namespace MagnolieOrganizer.Windows.Tests;

internal static class KdeSftpCapacityTests
{
    private const string Statvfs = "statvfs@openssh.com", Space = "space-available";
    internal static readonly List<string> Passed = new();
    private static void Check(bool condition, string message) => TestAssert.That(condition, message);
    private static async Task Case(string name, Func<Task> body)
    { await body(); Passed.Add(name); }
    private static KdeSftpDescription Report(string path = "/storage/a", params string[] roots)
    {
        var value = new JsonObject { ["port"] = 1739, ["user"] = "kdeconnect", ["path"] = path, ["password"] = "fixture-secret" };
        if (roots.Length > 0) value["multiPaths"] = new JsonArray(roots.Select(root => (JsonNode)JsonValue.Create(root)!).ToArray());
        return KdeSftpDescription.Parse(value);
    }
    private static byte[] U32(uint value)
    { var result = new byte[4]; BinaryPrimitives.WriteUInt32BigEndian(result, value); return result; }
    private static byte[] U64(ulong value)
    { var result = new byte[8]; BinaryPrimitives.WriteUInt64BigEndian(result, value); return result; }
    private static byte[] Join(params byte[][] parts) => parts.SelectMany(part => part).ToArray();
    private static byte[] S(byte[] value) => Join(U32((uint)value.Length), value);
    private static byte[] S(string value) => S(Encoding.UTF8.GetBytes(value));
    private static byte[] Frame(byte[] value) => Join(U32((uint)value.Length), value);
    private static byte[] Version(params (string Name, byte[] Value)[] extensions) =>
        Frame(Join(new byte[] { 2 }, U32(3), extensions.SelectMany(pair => Join(S(pair.Name), S(pair.Value))).ToArray()));
    private static byte[] OpenSsh() => Version((Statvfs, "2"u8.ToArray()));
    private static byte[] Supported(bool modern = false, bool statvfs = false)
    {
        var content = modern ? Join(new byte[24], U32(1), S("attrib-example"), U32(2), S("other-extension"), S(Space)) :
            Join(new byte[20], S("other-extension"), S(Space));
        return statvfs ? Version((Statvfs, "2"u8.ToArray()), (modern ? "supported2" : "supported", content)) :
            Version((modern ? "supported2" : "supported", content));
    }
    private static byte[] Stat(uint id = 1, ulong fragment = 4096, ulong total = 100, ulong free = 40, ulong available = 30,
        ulong block = 16384, ulong fsid = 1234) => Frame(Join(new byte[] { 201 }, U32(id),
            new[] { block, fragment, total, free, available, 1000UL, 900UL, 800UL, fsid, 0UL, 255UL }.SelectMany(U64).ToArray()));
    private static byte[] SpaceReply(ulong total, ulong free, ulong userLimit = 0, ulong available = 0, uint id = 1) =>
        Frame(Join(new byte[] { 201 }, U32(id), U64(total), U64(free), U64(userLimit), U64(available), U32(0)));
    private static byte[] Status(uint code = 8, uint id = 1) =>
        Frame(Join(new byte[] { 101 }, U32(id), U32(code), S("server-private-secret"), S("en")));
    private static byte[][] Frames(byte[] data)
    {
        var frames = new List<byte[]>(); var offset = 0;
        while (offset < data.Length)
        { var length = checked((int)BinaryPrimitives.ReadUInt32BigEndian(data.AsSpan(offset, 4))); offset += 4;
          frames.Add(data.AsSpan(offset, length).ToArray()); offset += length; }
        return frames.ToArray();
    }
    private static async Task<(JsonObject Value, byte[][] Requests)> Probe(byte[] received, KdeSftpDescription? report = null,
        Func<bool>? current = null, bool fragmented = false)
    {
        using Stream input = fragmented ? new Fragmented(received) : new MemoryStream(received);
        using var output = new MemoryStream();
        var value = await KdeSftpCapacity.ProbeAsync(input, output, report ?? Report(), current ?? (() => true), CancellationToken.None);
        Check(!value.ToJsonString().Contains("fixture-secret") && !value.ToJsonString().Contains("server-private-secret"), "Credential or peer error leaked.");
        return (value, Frames(output.ToArray()));
    }
    private static void Unknown(JsonObject value, string reason)
    {
        Check(value["state"]!.GetValue<string>() == "unknown" && value["reason"]!.GetValue<string>() == reason, "Wrong unknown state: " + value);
        foreach (var key in new[] { "total_bytes", "free_bytes", "available_bytes", "used_bytes" }) Check(value[key] is null, "Unknown result retains a measurement.");
    }

    internal static async Task RunAsync()
    {
        Passed.Clear();
        await Case("statvfs-fragment-size-reserved-blocks", async () =>
        {
            var (value, sent) = await Probe(Join(OpenSsh(), Stat()));
            Check(value["state"]!.GetValue<string>() == "known" && value["total_bytes"]!.GetValue<string>() == "409600" &&
                value["free_bytes"]!.GetValue<string>() == "163840" && value["available_bytes"]!.GetValue<string>() == "122880" &&
                value["used_bytes"]!.GetValue<string>() == "245760", "Wrong fragment-size or reserved-block calculation.");
            Check(value["storage_kind"]!.GetValue<string>() == "unknown" && value["scope"]!.GetValue<string>() == "mounted_path", "Remote path became physical-volume evidence.");
            Check(sent.Length == 2 && sent[1].SequenceEqual(Join(new byte[] { 200 }, U32(1), S(Statvfs), S("/storage/a"))), "Request lost exact path binding.");
        });
        await Case("missing-extension-does-not-query", async () =>
        { var (value, sent) = await Probe(Version()); Unknown(value, "extension_unsupported"); Check(sent.Length == 1, "Unadvertised extension requested."); });
        await Case("wrong-statvfs-version-does-not-query", async () =>
        { var (value, sent) = await Probe(Version((Statvfs, "1"u8.ToArray()))); Unknown(value, "extension_unsupported"); Check(sent.Length == 1, "Wrong extension version accepted."); });
        await Case("coexisting-statvfs-versions", async () =>
        { var (value, _) = await Probe(Join(Version((Statvfs, "1"u8.ToArray()), (Statvfs, "2"u8.ToArray())), Stat())); Check(value["state"]!.GetValue<string>() == "known", "Supported extension version lost."); });
        await Case("local-placeholder-size-is-valid-when-server-reported", async () =>
        { var (value, _) = await Probe(Join(OpenSsh(), Stat(fragment: 1024, total: 1048576000, free: 1048576000, available: 1048576000)));
          Check(value["state"]!.GetValue<string>() == "known" && value["total_bytes"]!.GetValue<string>() == "1073741824000", "A real response was rejected by a magic number."); });
        await Case("full-filesystem-is-known-zero", async () =>
        { var (value, _) = await Probe(Join(OpenSsh(), Stat(free: 0, available: 0))); Check(value["available_bytes"]!.GetValue<string>() == "0" && value["used_bytes"]!.GetValue<string>() == "409600", "Statvfs zero became unknown."); });
        await Case("uint64-json-stays-exact", async () =>
        { var (value, _) = await Probe(Join(OpenSsh(), Stat(fragment: 1, total: ulong.MaxValue, free: 4, available: 3)));
          Check(value["total_bytes"]!.GetValue<string>() == "18446744073709551615", "JSON rounded uint64."); });
        await Case("separate-offered-roots-no-virtual-sum", async () =>
        {
            var (value, sent) = await Probe(Join(OpenSsh(), Stat(), Stat(id: 2, total: 200)), Report("/ignored", "/storage/a", "/storage/b"));
            Unknown(value, "virtual_root"); var paths = value["paths"]!.AsArray();
            Check(paths.Count == 2 && paths[0]!["total_bytes"]!.GetValue<string>() == "409600" && paths[1]!["total_bytes"]!.GetValue<string>() == "819200", "Two paths conflated.");
            Check(sent[2].SequenceEqual(Join(new byte[] { 200 }, U32(2), S(Statvfs), S("/storage/b"))), "Second request wrong path or ID.");
        });
        await Case("virtual-root-without-offers-no-io", async () =>
        { var (value, sent) = await Probe(Array.Empty<byte>(), Report("/")); Unknown(value, "virtual_root"); Check(sent.Length == 0 && value["paths"]!.AsArray().Count == 0, "Virtual root probed."); });
        await Case("noncanonical-offer-is-not-probed", async () =>
        { var (value, sent) = await Probe(Array.Empty<byte>(), Report("/", "/a//b", "/")); Unknown(value, "virtual_root"); Check(sent.Length == 0 && value["paths"]![0]!["reason"]!.GetValue<string>() == "unmapped_path", "Unmapped path probed."); });
        await Case("invalid-utf16-path-does-not-escape-probe", async () =>
        { var (value, sent) = await Probe(Array.Empty<byte>(), Report("/storage/\ud800")); Unknown(value, "unmapped_path"); Check(sent.Length == 0, "Invalid UTF16 path reached the wire."); });
        await Case("valid-unicode-path-retains-utf8", async () =>
        { const string path = "/storage/📁 Daten"; var (value, sent) = await Probe(Join(OpenSsh(), Stat()), Report(path)); Check(value["state"]!.GetValue<string>() == "known" && sent[1].SequenceEqual(Join(new byte[] { 200 }, U32(1), S(Statvfs), S(path))), "Unicode path changed."); });
        await Case("unknown-result-is-also-byte-bounded", () =>
        {
            var roots = Enumerable.Range(0, 64).Select(index => "/storage/" + index + new string('x', 990)).ToArray();
            var value = KdeSftpCapacity.Unknown(Report("/", roots), "authenticated_transport_unavailable");
            Unknown(value, "result_too_large"); Check(value["path"] is null && value["paths"]!.AsArray().Count == 0 &&
                value["omitted_paths"]!.GetValue<int>() == 64 && Encoding.UTF8.GetByteCount(value.ToJsonString()) < KdeSftpCapacity.MaximumJsonBytes, "Unknown result exceeded IPC budget.");
            return Task.CompletedTask;
        });
        await Case("duplicate-roots-query-once", async () =>
        { var (value, sent) = await Probe(Join(OpenSsh(), Stat()), Report("/", "/storage/a", "/storage/a")); Check(sent.Length == 2 && value["paths"]!.AsArray().Count == 1, "Duplicate root measured twice."); });
        foreach (var modern in new[] { false, true })
        {
            await Case("mina-space-available-" + (modern ? "supported2" : "supported"), async () =>
            { var (value, sent) = await Probe(Join(Supported(modern), SpaceReply(409601, 163841)));
              Check(value["state"]!.GetValue<string>() == "partial" && value["total_bytes"]!.GetValue<string>() == "409601" && value["used_bytes"]!.GetValue<string>() == "245760" && value["available_bytes"] is null,
                  "MINA unknown user quota became zero or rounded KiB.");
              Check(sent[1].SequenceEqual(Join(new byte[] { 200 }, U32(1), S(Space), S("/storage/a"))), "Wrong space-available query."); });
        }
        await Case("space-zero-values-unknown", async () =>
        { var (value, _) = await Probe(Join(Supported(), SpaceReply(0, 0))); Unknown(value, "no_capacity_values"); });
        await Case("space-zero-free-is-not-full", async () =>
        { var (value, _) = await Probe(Join(Supported(), SpaceReply(409600, 0))); Check(value["state"]!.GetValue<string>() == "partial" && value["free_bytes"] is null && value["used_bytes"] is null, "Space zero was treated as full."); });
        await Case("space-available-complete-user-values", async () =>
        { var (value, _) = await Probe(Join(Supported(), SpaceReply(409600, 163840, 409600, 122880))); Check(value["state"]!.GetValue<string>() == "known" && value["available_bytes"]!.GetValue<string>() == "122880", "Complete space values missing."); });
        await Case("space-user-free-with-unknown-device-free", async () =>
        { var (value, _) = await Probe(Join(Supported(), SpaceReply(409600, 0, 409600, 122880))); Check(value["state"]!.GetValue<string>() == "partial" && value["available_bytes"]!.GetValue<string>() == "122880" && value["free_bytes"] is null, "Known user-free value lost."); });
        await Case("space-account-limit-may-exceed-physical-total", async () =>
        { var (value, _) = await Probe(Join(Supported(), SpaceReply(409600, 163840, 819200, 122880))); Check(value["state"]!.GetValue<string>() == "known", "Account limit was substituted for physical capacity."); });
        await Case("unsupported-statvfs-falls-back-to-advertised-space", async () =>
        { var (value, sent) = await Probe(Join(Supported(statvfs: true), Status(), SpaceReply(409600, 163840, id: 2))); Check(value["source"]!.GetValue<string>() == Space && sent.Length == 3, "Advertised fallback missing."); });
        await Case("permission-error-never-parent-fallback", async () =>
        { var (value, sent) = await Probe(Join(Supported(statvfs: true), Status(3))); Unknown(value, "permission_denied"); Check(sent.Length == 2, "Permission error caused alternate query."); });
        await Case("bare-space-name-does-not-prove-support", async () =>
        { var (value, sent) = await Probe(Version((Space, "anything"u8.ToArray()))); Unknown(value, "extension_unsupported"); Check(sent.Length == 1, "Unspecified extension version accepted."); });
        foreach (var (name, reply) in new (string, byte[])[]
        {
            ("zero-fragment", Stat(fragment: 0)), ("zero-total", Stat(total: 0, free: 0, available: 0)),
            ("free-greater-total", Stat(free: 101)), ("available-greater-free", Stat(available: 41)),
            ("uint64-overflow", Stat(fragment: ulong.MaxValue, total: 2, free: 1, available: 1))
        })
            await Case("invalid-statvfs-" + name, async () => { var (value, _) = await Probe(Join(OpenSsh(), reply)); Unknown(value, "invalid_values"); });
        foreach (var (name, reply) in new (string, byte[])[]
        {
            ("free-greater-total", SpaceReply(10, 11)), ("user-free-greater-limit", SpaceReply(100, 30, 20, 21)),
            ("user-free-greater-physical", SpaceReply(100, 30, 100, 31))
        })
            await Case("invalid-space-" + name, async () => { var (value, _) = await Probe(Join(Supported(), reply)); Unknown(value, "invalid_values"); });
        foreach (var (name, received) in new (string, byte[])[]
        {
            ("request-id", Join(OpenSsh(), Stat(id: 9))),
            ("success-status-without-values", Join(OpenSsh(), Status(0))),
            ("truncated", Join(OpenSsh(), Stat()[..^1])),
            ("oversized", Join(OpenSsh(), U32(65537))),
            ("zero-length", Join(OpenSsh(), U32(0))),
            ("reply-type", Join(OpenSsh(), Frame(Join(new byte[] { 104 }, U32(1))))),
            ("trailing-statvfs-byte", Join(OpenSsh(), Frame(Join(Stat()[4..], new byte[1])))),
            ("supported-truncation", Version(("supported", new byte[19]))),
            ("supported2-count", Version(("supported2", Join(new byte[24], U32(uint.MaxValue))))),
            ("protocol-version", Frame(new byte[] { 2, 0, 0, 0, 6 }))
        })
            await Case("invalid-response-" + name, async () => { var (value, _) = await Probe(received); Unknown(value, "invalid_response"); });
        await Case("fragmented-wire-reads", async () =>
        { var (value, _) = await Probe(Join(OpenSsh(), Stat()), fragmented: true); Check(value["state"]!.GetValue<string>() == "known", "Fragmented stream failed."); });
        await Case("source-revoked-before-query", async () =>
        { var (value, sent) = await Probe(Join(OpenSsh(), Stat()), current: () => false); Unknown(value, "source_changed"); Check(sent.Length == 0, "Revoked source sent request."); });
        await Case("source-revoked-after-reply-discards-values", async () =>
        { var calls = 0; var (value, _) = await Probe(Join(OpenSsh(), Stat()), current: () => ++calls < 3); Unknown(value, "source_changed"); });
        await Case("source-revoked-in-unsupported-reply-prevents-fallback", async () =>
        {
            var prefix = Join(Supported(statvfs: true), Status()); var allowed = true;
            using var input = new RevokeAfter(prefix.Length, Join(prefix, SpaceReply(409600, 163840, id: 2)), () => allowed = false);
            using var output = new MemoryStream();
            var value = await KdeSftpCapacity.ProbeAsync(input, output, Report(), () => allowed, CancellationToken.None);
            Unknown(value, "source_changed"); Check(Frames(output.ToArray()).Length == 2, "Revoked source sent fallback request.");
        });
        await Case("virtual-root-propagates-protocol-failure", async () =>
        { var (value, _) = await Probe(Join(OpenSsh(), Stat(id: 8)), Report("/", "/storage/a")); Unknown(value, "invalid_response"); });
        await Case("explicit-cancellation-propagates", async () =>
        {
            using var input = new NeverReplies(); using var output = new MemoryStream(); using var cancel = new CancellationTokenSource(25);
            await TestAssert.ThrowsAsync<OperationCanceledException>(async () =>
                { await KdeSftpCapacity.ProbeAsync(input, output, Report(), () => true, cancel.Token); }, "Cancellation swallowed.");
        });
        await Case("bounded-global-timeout", async () =>
        {
            using var input = new NeverReplies(); using var output = new MemoryStream(); var watch = System.Diagnostics.Stopwatch.StartNew();
            var value = await KdeSftpCapacity.ProbeAsync(input, output, Report(), () => true, CancellationToken.None);
            Unknown(value, "timeout"); Check(watch.Elapsed < TimeSpan.FromSeconds(8), "Global deadline did not bound IO.");
        });
        await Case("windows-default-never-reads-synthetic-filesystem-space", async () =>
        {
            IKdeFilesystemBrowser browser = new NoCapacityBrowser();
            var value = await browser.CapacityAsync("fixture", System.Net.IPAddress.Loopback, Report(), "key", () => true, CancellationToken.None);
            Unknown(value, "authenticated_transport_unavailable");
            value = await browser.CapacityAsync("fixture", System.Net.IPAddress.Loopback, Report(), "key", () => false, CancellationToken.None);
            Unknown(value, "source_changed");
        });
        var vectorPath = Path.Combine(TestSource.Root("contracts/kde-sftp-capacity-v1-vectors.json"), "contracts/kde-sftp-capacity-v1-vectors.json");
        await RunVectorsAsync(vectorPath);
    }

    internal static async Task<JsonArray> RunVectorsAsync(string path)
    {
        var corpus = JsonNode.Parse(await File.ReadAllTextAsync(path))!.AsObject(); var results = new JsonArray();
        foreach (var vectorNode in corpus["cases"]!.AsArray())
        {
            var vector = vectorNode!.AsObject(); var name = vector["name"]!.GetValue<string>();
            var report = KdeSftpDescription.Parse(vector["description"]!.DeepClone().AsObject());
            using var input = new MemoryStream(Convert.FromBase64String(vector["sftp_input_base64"]!.GetValue<string>()));
            using var output = new MemoryStream();
            var result = await KdeSftpCapacity.ProbeAsync(input, output, report, () => true, CancellationToken.None);
            Check(JsonNode.DeepEquals(result, vector["expected"]), "Shared wire result differs for " + name + ": " + result);
            var sent = Convert.ToBase64String(output.ToArray());
            Check(sent == vector["expected_requests_base64"]!.GetValue<string>(), "Shared wire requests differ for " + name);
            results.Add(new JsonObject { ["name"] = name, ["result"] = result, ["sent_base64"] = sent });
            Passed.Add("shared-vector-" + name);
        }
        return results;
    }

    private sealed class Fragmented(byte[] data) : MemoryStream(data)
    {
        public override ValueTask<int> ReadAsync(Memory<byte> buffer, CancellationToken cancellationToken = default) =>
            base.ReadAsync(buffer[..Math.Min(1, buffer.Length)], cancellationToken);
    }
    private sealed class NeverReplies : MemoryStream
    {
        public override async ValueTask<int> ReadAsync(Memory<byte> buffer, CancellationToken cancellationToken = default)
        { await Task.Delay(Timeout.Infinite, cancellationToken); return 0; }
    }
    private sealed class RevokeAfter(int limit, byte[] data, Action revoke) : MemoryStream(data)
    {
        public override async ValueTask<int> ReadAsync(Memory<byte> buffer, CancellationToken cancellationToken = default)
        { var count = await base.ReadAsync(buffer, cancellationToken); if (Position >= limit) revoke(); return count; }
    }
    private sealed class NoCapacityBrowser : IKdeFilesystemBrowser
    {
        public bool Available => true;
        public Task OpenAsync(string token, System.Net.IPAddress address, KdeSftpDescription report, string key, Func<bool> current, CancellationToken cancel) => Task.CompletedTask;
        public Task CloseAsync(string? token = null) => Task.CompletedTask;
        public ValueTask DisposeAsync() => ValueTask.CompletedTask;
    }
}
