using System.Buffers.Binary;
using System.Globalization;
using System.Text;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

/// <summary>Values for one advertised remote path; never a physical-volume claim.</summary>
internal sealed record KdeSftpCapacityResult(string Path, string State, string? Reason = null,
    string? Source = null, ulong? Total = null, ulong? Free = null, ulong? Available = null,
    ulong? Used = null)
{
    internal JsonObject ToJson(string scope = "advertised_path") => new()
    {
        ["path"] = Path, ["state"] = State, ["reason"] = Reason, ["source"] = Source,
        // JavaScript cannot represent every uint64 exactly. Transport bytes as decimal text.
        ["total_bytes"] = Decimal(Total), ["free_bytes"] = Decimal(Free),
        ["available_bytes"] = Decimal(Available), ["used_bytes"] = Decimal(Used),
        ["scope"] = scope, ["storage_kind"] = "unknown"
    };
    private static string? Decimal(ulong? value) => value?.ToString(CultureInfo.InvariantCulture);
}

/// <summary>
/// Bounded SFTP v3 capacity exchange on an already authenticated, dedicated channel.
/// The caller owns SSH authentication and must bind current() to that channel, the
/// granted source and the concrete live mount. No local FUSE/DriveInfo measurements.
/// </summary>
internal static class KdeSftpCapacity
{
    internal const int MaximumPacket = 65536;
    internal const int MaximumJsonBytes = 32768;
    private const int MaximumExtensions = 128;
    private const string Statvfs = "statvfs@openssh.com", SpaceAvailable = "space-available";
    private static readonly UTF8Encoding Utf8 = new(false, true);

    internal static async Task<JsonObject> ProbeAsync(
        Stream input, Stream output, KdeSftpDescription report,
        Func<bool> current, CancellationToken cancellation)
    {
        var mountRoot = report.Path;
        var roots = Roots(report);
        var result = roots.Select(path => new KdeSftpCapacityResult(path, "unknown", "not_measured")).ToArray();
        string? failure = null;
        void Unknown(string reason)
        { failure = reason; for (var i = 0; i < roots.Length; i++) result[i] = new(roots[i], "unknown", reason); }
        var canonicalMount = mountRoot.TrimEnd('/');
        bool Valid(string path) => CanonicalPath(path) && CanonicalPath(mountRoot) &&
            (mountRoot == "/" || path.TrimEnd('/') == canonicalMount || path.StartsWith(canonicalMount + "/", StringComparison.Ordinal));
        for (var i = 0; i < roots.Length; i++)
        {
            if (!Valid(roots[i]) || roots[i] == "/") result[i] = new(roots[i], "unknown", "unmapped_path");
        }
        cancellation.ThrowIfCancellationRequested();
        if (!current()) { Unknown("source_changed"); return Summary(report, result, "source_changed"); }
        if (result.All(value => value.Reason != "not_measured")) return Summary(report, result);
        using var deadline = CancellationTokenSource.CreateLinkedTokenSource(cancellation);
        deadline.CancelAfter(TimeSpan.FromSeconds(5));
        try
        {
            var token = deadline.Token;
            await WriteAsync(output, new byte[] { 1, 0, 0, 0, 3 }, token).ConfigureAwait(false);
            var methods = Methods(await ReadAsync(input, token).ConfigureAwait(false));
            uint id = 0;
            for (var i = 0; i < roots.Length; i++)
            {
                if (result[i].Reason != "not_measured") continue;
                if (!current()) { Unknown("source_changed"); return Summary(report, result, "source_changed"); }
                if (methods.Count == 0) { result[i] = new(roots[i], "unknown", "extension_unsupported"); continue; }
                foreach (var method in methods)
                {
                    if (!current()) { Unknown("source_changed"); return Summary(report, result, failure); }
                    id++;
                    using var request = new MemoryStream();
                    request.WriteByte(200); UInt32(request, id); Text(request, method); Text(request, roots[i]);
                    await WriteAsync(output, request.ToArray(), token).ConfigureAwait(false);
                    var packet = await ReadAsync(input, token).ConfigureAwait(false);
                    if (!current()) { Unknown("source_changed"); return Summary(report, result, failure); }
                    result[i] = Response(packet, id, method, roots[i]);
                    if (result[i].Reason != "extension_unsupported") break;
                }
            }
            if (!current()) Unknown("source_changed");
        }
        catch (OperationCanceledException) when (!cancellation.IsCancellationRequested) { Unknown("timeout"); }
        catch (InvalidDataException) { Unknown("invalid_response"); }
        catch (EndOfStreamException) { Unknown("invalid_response"); }
        catch (IOException) { Unknown("unavailable"); }
        catch (OverflowException) { Unknown("invalid_response"); }
        catch (DecoderFallbackException) { Unknown("invalid_response"); }
        if (!current()) { Unknown("source_changed"); return Summary(report, result, "source_changed"); }
        return Summary(report, result, failure);
    }

    private static string[] Roots(KdeSftpDescription report) =>
        (report.StoragePaths.Count > 0 ? report.StoragePaths : report.Path == "/" ? Array.Empty<string>() : new[] { report.Path })
        .Distinct(StringComparer.Ordinal).ToArray();

    internal static JsonObject Unknown(KdeSftpDescription report, string reason) =>
        Summary(report, Roots(report).Select(path => new KdeSftpCapacityResult(path, "unknown", reason)).ToArray(), reason);

    private static JsonObject Summary(KdeSftpDescription report, IReadOnlyList<KdeSftpCapacityResult> paths, string? failure = null)
    {
        var value = failure is not null ? new KdeSftpCapacityResult(report.Path, "unknown", failure) :
            report.Path == "/" ? new KdeSftpCapacityResult("/", "unknown", "virtual_root") :
            paths.FirstOrDefault(item => item.Path == report.Path) ?? new(report.Path, "unknown", "unmapped_path");
        // A virtual mount is never the sum of its advertised children; several
        // roots can refer to the very same remote filesystem.
        var result = value.ToJson("mounted_path");
        result["paths"] = new JsonArray(paths.Select(path => (JsonNode)path.ToJson()).ToArray());
        if (Encoding.UTF8.GetByteCount(result.ToJsonString()) > MaximumJsonBytes)
        {
            var bounded = new KdeSftpCapacityResult("", "unknown", "result_too_large").ToJson("mounted_path");
            bounded["path"] = null; bounded["paths"] = new JsonArray(); bounded["omitted_paths"] = paths.Count;
            return bounded;
        }
        return result;
    }

    private static bool CanonicalPath(string value)
    {
        if (value.Length is < 1 or > 4096 || !value.StartsWith('/') || value.Contains('\\') ||
            value.Contains("//", StringComparison.Ordinal) || value.Split('/').Any(part => part is "." or "..")) return false;
        try { Utf8.GetByteCount(value); }
        catch (EncoderFallbackException) { return false; }
        foreach (var rune in value.EnumerateRunes())
        {
            var category = Rune.GetUnicodeCategory(rune);
            if (category is UnicodeCategory.Control or UnicodeCategory.Format or UnicodeCategory.Surrogate or
                UnicodeCategory.PrivateUse or UnicodeCategory.OtherNotAssigned or UnicodeCategory.LineSeparator or
                UnicodeCategory.ParagraphSeparator || category == UnicodeCategory.SpaceSeparator && rune.Value != 32) return false;
        }
        return true;
    }

    private static IReadOnlyList<string> Methods(byte[] packet)
    {
        var reader = new Reader(packet);
        if (reader.Byte() != 2 || reader.UInt32() != 3) throw new InvalidDataException();
        var extensions = new List<(byte[] Name, byte[] Value)>();
        var available = false;
        while (!reader.End)
        {
            if (extensions.Count >= MaximumExtensions) throw new InvalidDataException();
            var name = reader.String(MaximumPacket); var value = reader.String(MaximumPacket);
            // OpenSSH explicitly allows the same extension with several versions.
            extensions.Add((name, value));
        }
        foreach (var (name, value) in extensions)
        {
            var first = name.AsSpan().SequenceEqual("supported"u8);
            var second = name.AsSpan().SequenceEqual("supported2"u8);
            if (!first && !second) continue;
            var supported = new Reader(value);
            supported.Skip(20);
            if (second)
            {
                supported.Skip(4);
                var attributes = supported.UInt32();
                if (attributes > MaximumExtensions) throw new InvalidDataException();
                for (var i = 0; i < attributes; i++) supported.String(MaximumPacket);
                var count = supported.UInt32();
                if (count > MaximumExtensions) throw new InvalidDataException();
                for (var i = 0; i < count; i++) if (supported.String(MaximumPacket).AsSpan().SequenceEqual("space-available"u8)) available = true;
            }
            else
            {
                var count = 0;
                while (!supported.End)
                { if (++count > MaximumExtensions) throw new InvalidDataException(); if (supported.String(MaximumPacket).AsSpan().SequenceEqual("space-available"u8)) available = true; }
            }
            supported.Finish();
        }
        var methods = new List<string>();
        if (extensions.Any(pair => pair.Name.AsSpan().SequenceEqual("statvfs@openssh.com"u8) && pair.Value.AsSpan().SequenceEqual("2"u8))) methods.Add(Statvfs);
        // space-available is an extension name in supported/supported2, not an
        // OpenSSH-style top-level key whose arbitrary value proves support.
        if (available) methods.Add(SpaceAvailable);
        return methods.AsReadOnly();
    }

    private static KdeSftpCapacityResult Response(byte[] packet, uint expectedId, string method, string path)
    {
        var reader = new Reader(packet); var kind = reader.Byte();
        if (reader.UInt32() != expectedId) throw new InvalidDataException();
        if (kind == 101)
        {
            var code = reader.UInt32(); reader.String(MaximumPacket); reader.String(MaximumPacket); reader.Finish();
            // Server messages are untrusted and may contain private paths; do not expose them.
            if (code == 0) throw new InvalidDataException();
            return new(path, "unknown", code switch { 8 => "extension_unsupported", 3 => "permission_denied", 2 => "path_unavailable", _ => "remote_error" }, method);
        }
        if (kind != 201) throw new InvalidDataException();
        if (method == Statvfs)
        {
            reader.UInt64(); var fragment = reader.UInt64();
            var blocks = reader.UInt64(); var freeBlocks = reader.UInt64(); var availableBlocks = reader.UInt64();
            reader.UInt64(); reader.UInt64(); reader.UInt64();
            reader.UInt64(); reader.UInt64(); reader.UInt64(); reader.Finish();
            if (fragment == 0 || blocks == 0 || freeBlocks > blocks || availableBlocks > freeBlocks ||
                blocks > ulong.MaxValue / fragment)
                return new(path, "unknown", "invalid_values", method);
            var total = blocks * fragment; var free = freeBlocks * fragment;
            var available = availableBlocks * fragment;
            return new(path, "known", Source: method, Total: total, Free: free, Available: available,
                Used: total - free);
        }
        var device = reader.UInt64(); var unused = reader.UInt64();
        var userLimit = reader.UInt64(); var userUnused = reader.UInt64(); reader.UInt32(); reader.Finish();
        // draft-ietf-secsh-filexfer-09 §9.2: zero means unknown in these fields.
        ulong? totalBytes = device == 0 ? null : device, freeBytes = unused == 0 ? null : unused;
        ulong? availableBytes = userUnused == 0 ? null : userUnused;
        if (device > 0 && unused > device || userLimit > 0 && userUnused > userLimit ||
            device > 0 && userUnused > device || unused > 0 && userUnused > unused)
            return new(path, "unknown", "invalid_values", method);
        ulong? usedBytes = totalBytes.HasValue && freeBytes.HasValue ? device - unused : null;
        var state = totalBytes.HasValue && freeBytes.HasValue && availableBytes.HasValue ? "known" :
            totalBytes.HasValue || freeBytes.HasValue || availableBytes.HasValue ? "partial" : "unknown";
        return new(path, state, state == "unknown" ? "no_capacity_values" : state == "partial" ? "partial_values" : null, method,
            totalBytes, freeBytes, availableBytes, usedBytes);
    }

    private static async Task<byte[]> ReadAsync(Stream stream, CancellationToken token)
    {
        var header = new byte[4]; await stream.ReadExactlyAsync(header, token).ConfigureAwait(false);
        var length = BinaryPrimitives.ReadUInt32BigEndian(header);
        if (length is < 5 or > MaximumPacket) throw new InvalidDataException();
        var packet = new byte[length]; await stream.ReadExactlyAsync(packet, token).ConfigureAwait(false); return packet;
    }
    private static async Task WriteAsync(Stream stream, byte[] packet, CancellationToken token)
    {
        var frame = new byte[packet.Length + 4]; BinaryPrimitives.WriteUInt32BigEndian(frame, (uint)packet.Length);
        packet.CopyTo(frame, 4); await stream.WriteAsync(frame, token).ConfigureAwait(false); await stream.FlushAsync(token).ConfigureAwait(false);
    }
    private static void UInt32(Stream stream, uint value)
    { Span<byte> bytes = stackalloc byte[4]; BinaryPrimitives.WriteUInt32BigEndian(bytes, value); stream.Write(bytes); }
    private static void Text(Stream stream, string value)
    { var data = Utf8.GetBytes(value); UInt32(stream, (uint)data.Length); stream.Write(data); }

    private sealed class Reader(byte[] data)
    {
        private int offset;
        internal bool End => offset == data.Length;
        internal void Skip(int size)
        { if (size < 0 || size > data.Length - offset) throw new InvalidDataException(); offset += size; }
        internal byte Byte() { var start = offset; Skip(1); return data[start]; }
        internal uint UInt32() { var start = offset; Skip(4); return BinaryPrimitives.ReadUInt32BigEndian(data.AsSpan(start, 4)); }
        internal ulong UInt64() { var start = offset; Skip(8); return BinaryPrimitives.ReadUInt64BigEndian(data.AsSpan(start, 8)); }
        internal byte[] String(int maximum)
        { var length = UInt32(); if (length > maximum) throw new InvalidDataException(); var start = offset; Skip((int)length); return data.AsSpan(start, (int)length).ToArray(); }
        internal string Text(int maximum) => Utf8.GetString(String(maximum));
        internal void Finish() { if (!End) throw new InvalidDataException(); }
    }
}
