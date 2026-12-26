using System.Security.Cryptography;
using System.Text;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

internal static class PersonalSyncContract
{
    internal const int ChunkRaw = 180_000;
    internal const int MaxChunkBody = 256 * 1024;
    internal const int MaximumAttachment = 8 * 1024 * 1024;
    private const long MaximumTimestamp = 253402300799999;
    private const long MaximumSafeInteger = 9007199254740991;
    private static readonly HashSet<string> Kinds = new(StringComparer.Ordinal) { "note", "task", "notebook" };
    private static readonly HashSet<string> DeletionKinds = new(Kinds, StringComparer.Ordinal) { "attachment" };
    private static readonly Dictionary<string, string> MimeKinds = new(StringComparer.Ordinal)
    { ["image/jpeg"] = "image", ["image/png"] = "image", ["image/webp"] = "image", ["image/gif"] = "image", ["application/pdf"] = "pdf" };

    internal static void ValidateSelectedRecords(JsonObject request, IEnumerable<JsonObject> records, bool complete = false, bool reply = false)
    {
        if (request["send_item"] is not JsonObject selected) return;
        var all = records.ToArray(); var kind = selected["kind"]!.GetValue<string>(); var id = selected["id"]!.GetValue<string>();
        if (all.Any(record => record["kind"]!.GetValue<string>() == "notebook" ? kind != "note" :
            record["kind"]!.GetValue<string>() != kind || record["id"]!.GetValue<string>() != id))
            throw new InvalidDataException("Record outside selected personal entry.");
        if (complete && (all.Length > 0 || !reply))
        {
            var target = all.Where(record => record["kind"]!.GetValue<string>() == kind && record["id"]!.GetValue<string>() == id).ToArray();
            if (target.Length != 1 || all.Any(record => record["kind"]!.GetValue<string>() == "notebook" &&
                record["id"]!.GetValue<string>() != target[0]["value"]?["notebook_id"]?.GetValue<string>()))
                throw new InvalidDataException("Single-entry send contains unrelated or missing content.");
        }
    }

    internal static void ValidateBody(string kind, JsonObject body)
    {
        switch (kind)
        {
            case DesktopFeaturesKind: ValidateDesktopFeatures(body); break;
            case NoteModeKind: ValidateNoteSettings(body); break;
            case "personal_sync.settings":
                Exact(body, "format", "own_device"); Number(body, "format", 1, 1); Bool(body, "own_device"); break;
            case "personal_sync.request": ValidateRequest(body); break;
            case "personal_sync.batch": ValidateBatch(body); break;
            case "personal_sync.report": ValidateReport(body); break;
            case "personal_sync.attachment_request": ValidateAttachmentRequest(body); break;
            case "personal_sync.attachment_chunk": ValidateAttachmentChunk(body); break;
            case "personal_sync.attachment_result": ValidateAttachmentResult(body); break;
            case "personal_sync.deletion_proposals": ValidateDeletionProposals(body); break;
            case "personal_sync.deletion_decision": ValidateDeletionDecision(body); break;
            default: throw new InvalidDataException("Unbekannte Personal-Sync-Nachricht.");
        }
    }

    internal static string ProjectionHash(JsonObject value) => Convert.ToHexString(SHA256.HashData(TelefonCrypto.Canonical(value))).ToLowerInvariant();

    internal const int NoteModeVersion = 5;
    internal const string NoteModeKind = "personal_sync.note_settings";
    internal const int DesktopFeaturesVersion = 6;
    internal const string DesktopFeaturesKind = "personal_sync.desktop_features";

    // Capability marker only: existing record formats and Wi-Fi-only runs keep their meaning.
    internal const int AutoConnectionVersion = 8;
    internal const string AutoConnectionTrigger = "auto_connection";
    internal const string ConnectionDataKind = "personal_sync.connection_data";

    internal static void ValidateConnectionData(JsonObject envelope)
    {
        Exact(envelope, "format", "content_mode", "settings_sha256", "kind", "body");
        Number(envelope, "format", 1, 1);
        if (String(envelope, "content_mode") is not ("two_way" or "phone_import") ||
            !Hash(String(envelope, "settings_sha256")) || envelope["body"] is not JsonObject body)
            throw new InvalidDataException("Invalid connection content envelope.");
        var kind = String(envelope, "kind");
        var format = DataFormat(body);
        switch (kind)
        {
            case "personal_sync.request" when format is 3 or 14: ValidateScopedConnectionRequest(body); break;
            case "personal_sync.report" when format is 3 or 14: ValidateScopedConnectionReport(body); break;
            case "personal_sync.batch" when format is 3 or 14:
            case "personal_sync.attachment_request" or "personal_sync.attachment_chunk" or "personal_sync.attachment_result" when format == 2:
                ValidateBody(kind, body); break;
            default: throw new InvalidDataException("Invalid connection content kind or format.");
        }
        if (TelefonCrypto.Canonical(envelope).Length > 256 * 1024)
            throw new InvalidDataException("Connection content envelope too large.");
    }

    internal static bool AutoConnectionSupported(JsonObject localItems, JsonObject remoteItems)
    {
        static bool Marked(JsonObject items) => new[] { "personal_notes_sync", "personal_tasks_sync" }.All(name =>
            items[name] is JsonObject item && item["available"] is JsonValue available &&
            available.TryGetValue<bool>(out var enabled) && enabled && item["versions"] is JsonArray versions &&
            versions.Any(version => version is JsonValue value && value.TryGetValue<int>(out var marker) && marker == AutoConnectionVersion));
        return Marked(localItems) && Marked(remoteItems);
    }

    internal static string? AutomaticTrigger(string transport, bool negotiated) => transport is not ("wifi" or "bluetooth")
        ? null : negotiated ? AutoConnectionTrigger : transport == "wifi" ? "auto_wifi" : null;

    internal static bool SyncTriggerAllowed(string trigger, bool negotiated) =>
        trigger is "manual" or "auto_wifi" || trigger == AutoConnectionTrigger && negotiated;

    internal static bool AutomaticTrigger(string trigger) => trigger is "auto_wifi" or AutoConnectionTrigger;

    internal static void ValidateDesktopFeatures(JsonObject body)
    {
        Exact(body, "format", "revision", "custom_tab", "tree");
        Number(body, "format", DesktopFeaturesVersion, DesktopFeaturesVersion);
        Number(body, "revision", 1, MaximumSafeInteger); Bool(body, "custom_tab"); Bool(body, "tree");
    }

    internal static JsonObject AcceptDesktopFeatures(JsonObject? current, JsonObject incoming)
    {
        ValidateDesktopFeatures(incoming);
        if (current is not null)
        {
            ValidateDesktopFeatures(current);
            var revision = TelefonProtocolContract.Integer(incoming["revision"]);
            var previous = TelefonProtocolContract.Integer(current["revision"]);
            if (revision < previous || revision == previous && !JsonNode.DeepEquals(current, incoming))
                throw new InvalidDataException("Stale desktop features.");
        }
        return incoming.DeepClone().AsObject();
    }

    internal static void ValidateNoteSettings(JsonObject body)
    {
        Exact(body, "format", "mode", "revision", "epoch", "peer_epoch");
        Number(body, "format", NoteModeVersion, NoteModeVersion); Enum(body, "mode", "two_way", "phone_import");
        Number(body, "revision", 1, MaximumSafeInteger); Uuid4(String(body, "epoch"));
        if (String(body, "peer_epoch").Length > 0) Uuid4(String(body, "peer_epoch"));
    }

    internal static JsonObject NoteSettings(string mode = "phone_import", long revision = 1, string peerEpoch = "")
    {
        var result = new JsonObject { ["format"] = NoteModeVersion, ["mode"] = mode, ["revision"] = revision,
            ["epoch"] = Guid.NewGuid().ToString("D"), ["peer_epoch"] = peerEpoch };
        ValidateNoteSettings(result); return result;
    }

    internal static JsonObject AcceptNoteSettings(JsonObject? current, JsonObject incoming)
    {
        ValidateNoteSettings(incoming);
        if (current is not null)
        {
            ValidateNoteSettings(current);
            var revision = Number(incoming, "revision", 1, MaximumSafeInteger);
            var previous = Number(current, "revision", 1, MaximumSafeInteger);
            var a = current.DeepClone().AsObject(); var b = incoming.DeepClone().AsObject();
            a.Remove("peer_epoch"); b.Remove("peer_epoch");
            if (revision < previous || revision == previous && !JsonNode.DeepEquals(a, b) ||
                revision > previous && String(incoming, "epoch") == String(current, "epoch"))
                throw new InvalidDataException("Stale note direction.");
        }
        return incoming.DeepClone().AsObject();
    }

    internal static JsonObject NoteSettingsEcho(JsonObject local, JsonObject? remote)
    {
        ValidateNoteSettings(local); if (remote is not null) ValidateNoteSettings(remote);
        var result = local.DeepClone().AsObject(); result["peer_epoch"] = remote is null ? "" : String(remote, "epoch");
        return result;
    }

    internal static bool NoteImportMode(JsonObject? local, JsonObject? remote)
    {
        if (local is not null) ValidateNoteSettings(local); if (remote is not null) ValidateNoteSettings(remote);
        return local is not null && String(local, "mode") == "phone_import" || remote is not null && String(remote, "mode") == "phone_import";
    }

    internal static bool NoteSettingsReady(JsonObject? local, JsonObject? remote, bool receivedOnConnection, bool sentOnConnection)
    {
        if (!receivedOnConnection || !sentOnConnection || local is null || remote is null) return false;
        try { ValidateNoteSettings(local); ValidateNoteSettings(remote); }
        catch (InvalidDataException) { return false; }
        return String(local, "peer_epoch") == String(remote, "epoch") && String(remote, "peer_epoch") == String(local, "epoch");
    }

    internal static bool SameNotePolicy(JsonObject? left, JsonObject? right)
    {
        if (left is null || right is null) return false;
        var a = left.DeepClone().AsObject(); var b = right.DeepClone().AsObject();
        a.Remove("peer_epoch"); b.Remove("peer_epoch"); return JsonNode.DeepEquals(a, b);
    }

    internal static bool NoteMessageUsesNotes(string kind, JsonObject body, IReadOnlyList<string>? decisionKinds = null)
    {
        if (kind == "personal_sync.batch") return (body["records"] as JsonArray ?? []).OfType<JsonObject>().Any(record =>
            record["kind"]?.ToString() is "note" or "notebook");
        if (kind == "personal_sync.request") return (body["modules"] as JsonArray ?? []).Any(value => value?.ToString() == "notes");
        if (kind is "personal_sync.attachment_request" or "personal_sync.attachment_chunk" or "personal_sync.attachment_result") return true;
        if (kind == "personal_sync.deletion_proposals") return (body["proposals"] as JsonArray ?? []).OfType<JsonObject>().Any(value => value["kind"]?.ToString() != "task");
        if (kind == "personal_sync.deletion_decision") return decisionKinds is null || decisionKinds.Any(value => value != "task");
        return kind == "personal_sync.report" && new[] { "sent", "received" }.Any(direction =>
            new[] { "notes", "notebooks" }.Any(name => TelefonProtocolContract.TryInteger(body[direction]?[name], out var count) && count > 0));
    }

    internal static bool NoteDirectionAllowed(string role, bool outgoing, string kind, JsonObject body, bool importing,
        IReadOnlyList<string>? decisionKinds = null)
    {
        if (role is not ("phone" or "desktop")) throw new ArgumentException("Invalid endpoint role.");
        if (!importing || kind is NoteModeKind or "personal_sync.settings") return true;
        var phoneToDesktop = outgoing ? role == "phone" : role == "desktop";
        if (kind == "personal_sync.batch") return body["records"] is JsonArray records &&
            (phoneToDesktop || records.All(value => value is JsonObject record && record["kind"]?.ToString() == "task"));
        if (kind == "personal_sync.attachment_chunk") return phoneToDesktop;
        if (kind == "personal_sync.attachment_request") return !phoneToDesktop;
        if (kind == "personal_sync.deletion_proposals") return body["proposals"] is JsonArray proposals &&
            proposals.All(value => value is JsonObject proposal && proposal["kind"]?.ToString() == "task");
        if (kind == "personal_sync.deletion_decision") return body["decisions"] is JsonArray decisions && decisionKinds is not null &&
            decisions.Count == decisionKinds.Count && decisionKinds.All(value => value == "task");
        return true;
    }

    internal static string CustomSourceId(string sourceId, string itemId)
    {
        Uuid4(sourceId);
        var utf8 = new UTF8Encoding(false, true);
        try
        {
            if (itemId.Length == 0 || utf8.GetByteCount(itemId) > 640 ||
                itemId.Any(c => c < 32 || c == 127)) throw new InvalidDataException("Invalid custom source identity.");
        }
        catch (EncoderFallbackException error) { throw new InvalidDataException("Invalid custom source identity.", error); }
        var material = new JsonArray("personal-custom-v1", sourceId, itemId);
        return "custom:" + Convert.ToHexString(SHA256.HashData(TelefonCrypto.Canonical(material))).ToLowerInvariant();
    }

    // V4 scope consent does not alter the ordinary V1 settings key set.
    internal static void ValidateCustomSettings(JsonObject body)
    {
        Exact(body, "format", "scope", "enabled", "revision", "epoch");
        Number(body, "format", 4, 4); Enum(body, "scope", "custom"); Bool(body, "enabled");
        Number(body, "revision", 1, MaximumSafeInteger); Uuid4(String(body, "epoch"));
    }

    internal static bool CustomScopeAllowed(JsonObject? local, JsonObject? remote,
        IEnumerable<int> localVersions, IEnumerable<int> remoteVersions, bool ownDevice,
        bool remoteOwnDevice, string senderEpoch, string receiverEpoch, long senderRevision, long receiverRevision)
    {
        if (local is null || remote is null) return false;
        try { ValidateCustomSettings(local); ValidateCustomSettings(remote); }
        catch (InvalidDataException) { return false; }
        return ownDevice && remoteOwnDevice && localVersions.Contains(4) && remoteVersions.Contains(4) &&
            Bool(local, "enabled") && Bool(remote, "enabled") &&
            String(remote, "epoch") == senderEpoch && String(local, "epoch") == receiverEpoch &&
            Number(remote, "revision", 1, MaximumSafeInteger) == senderRevision &&
            Number(local, "revision", 1, MaximumSafeInteger) == receiverRevision;
    }

    internal static JsonObject AcceptCustomSettings(JsonObject? current, JsonObject incoming)
    {
        ValidateCustomSettings(incoming);
        if (current is not null)
        {
            ValidateCustomSettings(current);
            var revision = Number(incoming, "revision", 1, MaximumSafeInteger);
            var previous = Number(current, "revision", 1, MaximumSafeInteger);
            if (revision == previous && JsonNode.DeepEquals(current, incoming)) return current.DeepClone().AsObject();
            if (revision <= previous || String(current, "epoch") == String(incoming, "epoch"))
                throw new InvalidDataException("Stale custom sync settings.");
        }
        return incoming.DeepClone().AsObject();
    }

    internal static void ValidateCustomBody(string kind, JsonObject body)
    {
        if (kind == "personal_sync.custom_settings") { ValidateCustomSettings(body); return; }
        var fields = new[] { "format", "sender_epoch", "receiver_epoch", "sender_revision", "receiver_revision", "trigger" };
        if (kind == "personal_sync.custom_batch") fields = fields.Concat(["source_id", "revision", "upserts", "deletions"]).ToArray();
        else if (kind != "personal_sync.custom_request") throw new InvalidDataException("Unknown custom message.");
        Exact(body, fields); Number(body, "format", 4, 4); Enum(body, "trigger", "manual", "auto_wifi");
        Uuid4(String(body, "sender_epoch")); Uuid4(String(body, "receiver_epoch"));
        Number(body, "sender_revision", 1, MaximumSafeInteger); Number(body, "receiver_revision", 1, MaximumSafeInteger);
        if (kind == "personal_sync.custom_request") return;
        var source = String(body, "source_id"); Uuid4(source); Number(body, "revision", 1, MaximumSafeInteger);
        if (body["upserts"] is not JsonArray upserts || body["deletions"] is not JsonArray deletions ||
            upserts.Count + deletions.Count is < 1 or > 32) throw new InvalidDataException("Invalid custom batch size.");
        var ids = new HashSet<string>(StringComparer.Ordinal);
        foreach (var (array, deleting) in new[] { (upserts, false), (deletions, true) }) foreach (var raw in array)
        {
            var record = raw as JsonObject ?? throw new InvalidDataException();
            Exact(record, deleting ? ["id", "item_id", "prior_hash"] : ["id", "item_id", "kind", "hash", "value"]);
            var id = String(record, "id");
            if (id != CustomSourceId(source, String(record, "item_id")) || !ids.Add(id) ||
                !Hash(String(record, deleting ? "prior_hash" : "hash"))) throw new InvalidDataException("Invalid custom identity.");
            if (deleting) continue;
            Enum(record, "kind", "task", "appointment");
            var value = record["value"] as JsonObject ?? throw new InvalidDataException();
            Exact(value, "module_id", "module_title", "title", "note", "date", "time", "timezone", "completed", "module_reminders", "item_reminder", "lead_minutes", "default_minute", "recurrence");
            CustomSourceId(source, String(value, "module_id"));
            foreach (var (field, limit) in new[] { ("module_title", 480), ("title", 1200), ("note", 20000), ("timezone", 160) })
            {
                var text = String(value, field);
                try { if (new UTF8Encoding(false, true).GetByteCount(text) > limit || text.Any(c => (c < 32 && c != '\n' && c != '\r' && c != '\t') || c == 127)) throw new InvalidDataException(); }
                catch (EncoderFallbackException error) { throw new InvalidDataException("Invalid custom text.", error); }
            }
            CustomDate(String(value, "date")); var time = String(value, "time");
            if (time.Length != 0 && !System.Text.RegularExpressions.Regex.IsMatch(time, "^(?:[01][0-9]|2[0-3]):[0-5][0-9]$")) throw new InvalidDataException();
            try {
                var zone = String(value, "timezone");
                if (!System.Text.RegularExpressions.Regex.IsMatch(zone, @"\A[A-Za-z][A-Za-z0-9_+.-]*(?:/[A-Za-z0-9_+.-]+)*\z") ||
                    zone is "localtime" or "posixrules" || zone.StartsWith("posix/", StringComparison.Ordinal) ||
                    zone.StartsWith("right/", StringComparison.Ordinal) || zone.StartsWith("SystemV/", StringComparison.Ordinal))
                    throw new InvalidDataException("Invalid custom timezone.");
                // These IANA legacy rule names have no CLDR Windows-ID mapping.
                // Validation only: the original wire ID is retained for Android's tzdb.
                if (zone is not ("CET" or "EET" or "MET" or "WET" or "EST5EDT" or "CST6CDT" or "MST7MDT" or "PST8PDT")) {
                    var resolved = TimeZoneInfo.FindSystemTimeZoneById(zone);
                    if (resolved.HasIanaId ? resolved.Id != zone : !TimeZoneInfo.TryConvertIanaIdToWindowsId(zone, out _))
                        throw new InvalidDataException("Invalid custom timezone.");
                }
            }
            catch (Exception error) when (error is TimeZoneNotFoundException or InvalidTimeZoneException) { throw new InvalidDataException("Invalid custom timezone.", error); }
            Bool(value, "completed"); Bool(value, "module_reminders"); Bool(value, "item_reminder");
            Number(value, "lead_minutes", 0, 525600); Number(value, "default_minute", 0, 1439);
            var recurrence = value["recurrence"] as JsonObject ?? throw new InvalidDataException();
            Exact(recurrence, "frequency", "interval", "until", "dates", "ordinal", "weekday");
            Enum(recurrence, "frequency", "none", "daily", "weekly", "monthly", "yearly", "custom");
            Number(recurrence, "interval", 1, 3660); var ordinal = Number(recurrence, "ordinal", -1, 4);
            var weekday = Number(recurrence, "weekday", 0, 7); CustomDate(String(recurrence, "until"));
            if (recurrence["dates"] is not JsonArray dates || dates.Count > 1000) throw new InvalidDataException();
            var days = dates.Select(String).ToArray();
            foreach (var day in days) { if (day.Length == 0) throw new InvalidDataException(); CustomDate(day); }
            var frequency = String(recurrence, "frequency");
            if (!days.SequenceEqual(days.Distinct().OrderBy(x => x, StringComparer.Ordinal)) ||
                (frequency != "custom" && days.Length != 0) || (frequency == "custom" && String(recurrence, "until").Length != 0) ||
                ((ordinal != 0) != (weekday != 0)) || (frequency != "monthly" && ordinal != 0) ||
                (String(record, "kind") == "task" && frequency != "none") || (String(record, "kind") == "appointment" && Bool(value, "completed")) ||
                ProjectionHash(value) != String(record, "hash")) throw new InvalidDataException("Invalid custom recurrence/hash.");
        }
        if (TelefonCrypto.Canonical(body).Length > 192 * 1024) throw new InvalidDataException("Oversized custom batch.");
    }

    private static void CustomDate(string value)
    {
        if (value.Length != 0 && !DateOnly.TryParseExact(value, "yyyy-MM-dd", System.Globalization.CultureInfo.InvariantCulture,
            System.Globalization.DateTimeStyles.None, out _)) throw new InvalidDataException("Invalid custom date.");
    }

    // Complete ordinary send only, after validating the individual bodies.
    internal static string ValidateOutgoingDirection(JsonObject request, IReadOnlyList<JsonObject> batches)
    {
        if (batches.Count == 0) throw new InvalidDataException("Missing personal synchronization batches.");
        var reply = Bool(batches[0], "reply");
        var modules = request["modules"]!.AsArray().Select(item => String(item)).ToHashSet(StringComparer.Ordinal);
        var records = new JsonArray();
        for (var index = 0; index < batches.Count; index++)
        {
            var batch = batches[index];
            if (Bool(batch, "reply") != reply || Number(batch, "sequence", 0, 100000) != index ||
                Bool(batch, "last") != (index == batches.Count - 1))
                throw new InvalidDataException("Invalid personal synchronization batch sequence.");
            foreach (var record in batch["records"]!.AsArray().OfType<JsonObject>())
            {
                if (!modules.Contains(String(record, "kind") == "task" ? "tasks" : "notes"))
                    throw new InvalidDataException("Record outside requested personal synchronization modules.");
                records.Add(record.DeepClone());
            }
        }
        var hash = RecordsHash(records);
        if (batches.Any(batch => String(batch, "records_hash") != hash))
            throw new InvalidDataException("Invalid personal synchronization records hash.");
        return hash;
    }

    internal static string RecordsHash(JsonArray records)
    {
        var keys = records.Select(item =>
        {
            var record = item as JsonObject ?? throw new InvalidDataException("Datensatz erwartet.");
            return (Kind: String(record, "kind"), Id: String(record, "id"));
        }).ToArray();
        if (!keys.SequenceEqual(keys.Distinct().OrderBy(item => item.Kind, Utf8Comparer.Instance).ThenBy(item => item.Id, Utf8Comparer.Instance)))
            throw new InvalidDataException("Datensatzsortierung ungültig.");
        return Convert.ToHexString(SHA256.HashData(TelefonCrypto.Canonical(records))).ToLowerInvariant();
    }

    internal static JsonArray NormalizeClock(JsonNode? node)
    {
        if (node is not JsonArray clock || clock.Count is < 1 or > 16) throw new InvalidDataException("Vektoruhr ungültig.");
        var result = new JsonArray(); string? previous = null;
        foreach (var raw in clock)
        {
            var item = raw as JsonObject ?? throw new InvalidDataException("Vektoruhr ungültig."); Exact(item, "actor_id", "counter");
            var actor = String(item, "actor_id"); Uuid4(actor); var counter = Number(item, "counter", 1, MaximumSafeInteger);
            if (previous is not null && Utf8Comparer.Instance.Compare(actor, previous) <= 0) throw new InvalidDataException("Vektoruhr ist nicht streng sortiert.");
            previous = actor; result.Add(new JsonObject { ["actor_id"] = actor, ["counter"] = counter });
        }
        return result;
    }

    internal static string CompareClocks(JsonNode left, JsonNode right)
    {
        var a = ClockMap(NormalizeClock(left)); var b = ClockMap(NormalizeClock(right)); var greater = false; var smaller = false;
        foreach (var key in a.Keys.Union(b.Keys)) { greater |= a.GetValueOrDefault(key) > b.GetValueOrDefault(key); smaller |= a.GetValueOrDefault(key) < b.GetValueOrDefault(key); }
        return greater && smaller ? "concurrent" : greater ? "dominates" : smaller ? "dominated" : "equal";
    }

    internal static JsonArray MergeClocks(JsonNode left, JsonNode right)
    {
        var values = ClockMap(NormalizeClock(left));
        foreach (var item in ClockMap(NormalizeClock(right))) values[item.Key] = Math.Max(values.GetValueOrDefault(item.Key), item.Value);
        if (values.Count > 16) throw new InvalidDataException("Vektoruhrüberlauf.");
        return new JsonArray(values.OrderBy(item => item.Key, Utf8Comparer.Instance).Select(item => (JsonNode)new JsonObject { ["actor_id"] = item.Key, ["counter"] = item.Value }).ToArray());
    }

    internal static string ConflictId(string kind, string id, string loserHash)
    {
        if (!Kinds.Contains(kind) || !Identifier(id) || !Hash(loserHash)) throw new InvalidDataException("Konfliktidentität ungültig.");
        return ShapedUuid(SHA256.HashData(Encoding.UTF8.GetBytes(kind + "\0" + id + "\0" + loserHash)));
    }

    internal static string DeletionProposalId(string peerId, string kind, string id, string parentId, JsonNode clock, string priorHash)
    {
        Uuid4(peerId); if (!DeletionKinds.Contains(kind) || !Identifier(id) || !Identifier(parentId, true) || !Hash(priorHash)) throw new InvalidDataException("Löschvorschlagsidentität ungültig.");
        var normalized = NormalizeClock(clock);
        var material = new JsonArray(peerId, kind, id, parentId, normalized.DeepClone(), priorHash);
        return ShapedUuid(SHA256.HashData(Encoding.UTF8.GetBytes("personal-deletion-v1\0").Concat(TelefonCrypto.Canonical(material)).ToArray()));
    }

    internal static string? MimeFromMagic(ReadOnlySpan<byte> raw)
    {
        if (raw.StartsWith(new byte[] { 0xff, 0xd8, 0xff })) return "image/jpeg";
        if (raw.StartsWith(new byte[] { 0x89, 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a })) return "image/png";
        if (raw.Length >= 12 && raw[..4].SequenceEqual("RIFF"u8) && raw[8..12].SequenceEqual("WEBP"u8)) return "image/webp";
        if (raw.StartsWith("GIF87a"u8) || raw.StartsWith("GIF89a"u8)) return "image/gif";
        if (raw.StartsWith("%PDF-"u8)) return "application/pdf";
        return null;
    }

    internal static (string Mime, byte[] Data) DecodeDataUrl(string value)
    {
        if (value.Length > 12_000_000 || !value.StartsWith("data:", StringComparison.Ordinal)) throw new InvalidDataException("Attachment-Data-URL ungültig.");
        const string marker = ";base64,"; var split = value.IndexOf(marker, StringComparison.Ordinal);
        if (split <= 5 || value.IndexOf(marker, split + marker.Length, StringComparison.Ordinal) >= 0) throw new InvalidDataException("Attachment-Data-URL ungültig.");
        var mime = value[5..split]; if (!MimeKinds.ContainsKey(mime)) throw new InvalidDataException("Attachment-MIME ungültig.");
        var encoded = value[(split + marker.Length)..]; byte[] raw;
        try { raw = Convert.FromBase64String(encoded); } catch (FormatException error) { throw new InvalidDataException("Attachment-Base64 ungültig.", error); }
        if (raw.Length is < 1 or > MaximumAttachment || Convert.ToBase64String(raw) != encoded || MimeFromMagic(raw) != mime) throw new InvalidDataException("Attachment-Inhalt ungültig.");
        return (mime, raw);
    }

    private static long DataFormat(JsonObject body)
    {
        var format = Number(body, "format", 1, 14);
        if (format is not (1 or 2 or 3 or 14)) throw new InvalidDataException("Personal-Sync-Format ungültig.");
        return format;
    }

    internal static void ValidateScopedConnectionRequest(JsonObject body) => ValidateRequest(body, scopedConnection: true);

    private static void ValidateRequest(JsonObject body, bool scopedConnection = false)
    {
        Exact(body, body.ContainsKey("send_item") ? ["format", "run_id", "trigger", "modules", "send_item"] : ["format", "run_id", "trigger", "modules"]);
        var format = DataFormat(body);
        Uuid4(String(body, "run_id"));
        if (scopedConnection)
        {
            Enum(body, "trigger", AutoConnectionTrigger);
            if (format is not (3 or 14) || body.ContainsKey("send_item"))
                throw new InvalidDataException("Invalid scoped automatic connection request.");
        }
        else Enum(body, "trigger", "manual", "auto_wifi");
        if (body["modules"] is not JsonArray modules || !new[] { "notes", "tasks", "notes\0tasks" }.Contains(string.Join("\0", modules.Select(item => String(item)))))
            throw new InvalidDataException("Personal-Sync-Module ungültig.");
        if (body.ContainsKey("send_item"))
        {
            var item = body["send_item"]!.AsObject(); Exact(item, "kind", "id"); Enum(item, "kind", "note", "task");
            if (format is not (3 or 14) || String(body, "trigger") != "manual" || !Identifier(String(item, "id")) ||
                modules.Count != 1 || String(modules[0]) != (String(item, "kind") == "note" ? "notes" : "tasks"))
                throw new InvalidDataException("Ungültiger Einzelversand.");
        }
    }

    private static void ValidateBatch(JsonObject body)
    {
        var format = DataFormat(body); Exact(body, format >= 2 ? ["format", "run_id", "batch_id", "sequence", "last", "reply", "records", "records_hash"] : ["format", "run_id", "batch_id", "sequence", "last", "reply", "records"]);
        Uuid4(String(body, "run_id")); Uuid4(String(body, "batch_id")); Number(body, "sequence", 0, 100000); Bool(body, "last"); Bool(body, "reply");
        if (body["records"] is not JsonArray records || records.Count > 32) throw new InvalidDataException("Personal-Sync-Batch ungültig.");
        var keys = new List<(string Kind, string Id)>(); foreach (var raw in records) { var record = raw as JsonObject ?? throw new InvalidDataException(); ValidateRecord(record, (int)format); keys.Add((String(record, "kind"), String(record, "id"))); }
        if (!keys.SequenceEqual(keys.Distinct().OrderBy(item => item.Kind, Utf8Comparer.Instance).ThenBy(item => item.Id, Utf8Comparer.Instance)) || TelefonCrypto.Canonical(body).Length > 192 * 1024 || format >= 2 && !Hash(String(body, "records_hash")))
            throw new InvalidDataException("Personal-Sync-Batchsortierung ungültig.");
    }

    private static void ValidateRecord(JsonObject record, int format)
    {
        Exact(record, "kind", "id", "state", "clock", "hash", "modified_ms", "value"); var kind = String(record, "kind"); var id = String(record, "id");
        if (!Kinds.Contains(kind) || !Identifier(id) || String(record, "state") != "live" || !Hash(String(record, "hash"))) throw new InvalidDataException("Personal-Sync-Datensatz ungültig.");
        NormalizeClock(record["clock"]); var modified = Number(record, "modified_ms", 0, MaximumTimestamp); var value = record["value"] as JsonObject ?? throw new InvalidDataException();
        ValidateValue(kind, value, format); if (ProjectionHash(value) != String(record, "hash") || modified != Number(value, "modified_ms", 0, MaximumTimestamp)) throw new InvalidDataException("Projektionshash ungültig.");
    }

    private static void ValidateValue(string kind, JsonObject value, int format)
    {
        if (kind == "note")
        {
            var fields = new[] { "title", "text", "html", "notebook_id", "symbol", "created_ms", "modified_ms" };
            Exact(value, fields.Concat(format >= 2 ? ["attachments"] : Array.Empty<string>()).Concat(format == 14 ? ["origin_app"] : Array.Empty<string>()).ToArray());
            Text(value, "title"); Text(value, "text"); Text(value, "html"); Text(value, "notebook_id", 160, true); Text(value, "symbol", 160); Number(value, "created_ms", 0, MaximumTimestamp); Number(value, "modified_ms", 0, MaximumTimestamp);
            if (format >= 2) { if (value["attachments"] is not JsonArray values || values.Count > 64) throw new InvalidDataException(); var ids = values.Select(raw => ValidateAttachmentDescriptor(raw as JsonObject ?? throw new InvalidDataException())).ToArray(); if (ids.Distinct(StringComparer.Ordinal).Count() != ids.Length) throw new InvalidDataException("Doppelte Attachment-ID."); }
        }
        else if (kind == "task")
        {
            var fields = new[] { "title", "note", "due", "priority", "completed", "remind", "lead_days", "reminder_minute", "created_ms", "modified_ms" };
            Exact(value, fields.Concat(format is 3 or 14 ? ["uid", "parent_uid", "order"] : Array.Empty<string>()).Concat(format == 14 ? ["origin_app"] : Array.Empty<string>()).ToArray());
            Text(value, "title"); Text(value, "note"); var due = Text(value, "due", 160); if (due.Length != 0 && (due.Length != 10 || due[4] != '-' || due[7] != '-' || due.Where((_, index) => index is not (4 or 7)).Any(character => !char.IsAsciiDigit(character)))) throw new InvalidDataException("Fälligkeitsdatum ungültig.");
            Number(value, "priority", 1, 3); Bool(value, "completed"); Bool(value, "remind"); Number(value, "lead_days", 0, 365); Number(value, "reminder_minute", 0, 1439); Number(value, "created_ms", 0, MaximumTimestamp); Number(value, "modified_ms", 0, MaximumTimestamp);
            if (format is 3 or 14) { Text(value, "uid", 160, true); Text(value, "parent_uid", 160, true); Number(value, "order", 0, MaximumSafeInteger); }
        }
        else { Exact(value, "name", "modified_ms"); Text(value, "name"); Number(value, "modified_ms", 0, MaximumTimestamp); }
        if (format == 14 && kind is "note" or "task") Enum(value, "origin_app", "", "notes", "organizer");
    }

    internal static string ValidateAttachmentDescriptor(JsonObject value)
    {
        Exact(value, "attachment_id", "name", "kind", "mime", "size", "sha256"); var id = String(value, "attachment_id"); var name = String(value, "name"); var mime = String(value, "mime");
        if (!Identifier(id) || Encoding.UTF8.GetByteCount(name) is < 1 or > 720 || name.Any(character => character < 32 || character == 127 || character is '/' or '\\') ||
            !MimeKinds.TryGetValue(mime, out var expected) || String(value, "kind") != expected || Number(value, "size", 1, MaximumAttachment) < 1 || !Hash(String(value, "sha256"))) throw new InvalidDataException("Attachment-Deskriptor ungültig.");
        return id;
    }

    // The bridge has already validated the descriptors and verified the source hash.
    internal static bool AttachmentSourceMatches(IEnumerable<JsonObject> descriptors, string mime, long size) =>
        descriptors.All(descriptor => TelefonProtocolContract.Integer(descriptor["size"]) == size &&
            string.Equals(descriptor["mime"]?.GetValue<string>(), mime, StringComparison.Ordinal));

    internal static void ValidateScopedConnectionReport(JsonObject body) => ValidateReport(body, scopedConnection: true);

    private static void ValidateReport(JsonObject body, bool scopedConnection = false)
    {
        var format = DataFormat(body); Exact(body, format >= 2 ? ["format", "run_id", "state", "trigger", "transport", "sent", "received", "conflicts", "attachments_omitted", "oversized_skipped", "started_ms", "finished_ms", "error", "deletions", "attachments"] : ["format", "run_id", "state", "trigger", "transport", "sent", "received", "conflicts", "attachments_omitted", "oversized_skipped", "started_ms", "finished_ms", "error", "deletions"]);
        Uuid4(String(body, "run_id")); Enum(body, "state", "complete", "partial", "blocked", "failed");
        if (scopedConnection)
        {
            if (format is not (3 or 14)) throw new InvalidDataException("Invalid scoped connection report format.");
            Enum(body, "trigger", AutoConnectionTrigger);
        }
        else Enum(body, "trigger", "manual", "auto_wifi");
        Enum(body, "transport", "wifi", "bluetooth");
        Counts(body, "sent", "notes", "tasks", "notebooks"); Counts(body, "received", "notes", "tasks", "notebooks"); Number(body, "conflicts", 0, MaximumSafeInteger); Number(body, "attachments_omitted", 0, MaximumSafeInteger); Number(body, "oversized_skipped", 0, MaximumSafeInteger);
        var started = Number(body, "started_ms", 0, MaximumTimestamp); var finished = Number(body, "finished_ms", 0, MaximumTimestamp); if (finished < started) throw new InvalidDataException("Berichtszeitachse ungültig.");
        Enum(body, "error", "none", "offline", "not_granted", "too_large", "save_failed", "protocol", "unknown");
        if (format >= 2) Counts(body, "attachments", "declared", "requested", "sent", "received", "reused", "preserved", "failed", "bytes");
        var deletions = body["deletions"] as JsonObject ?? throw new InvalidDataException(); Exact(deletions, "pending", "deleted", "restored", "conflicts", "blocked", "trash");
        foreach (var name in new[] { "pending", "deleted", "restored", "conflicts", "blocked" }) Number(deletions, name, 0, MaximumSafeInteger); Counts(deletions, "trash", "notes", "tasks", "notebooks", "attachments");
    }

    private static void ValidateAttachmentRequest(JsonObject body)
    {
        AttachmentIdentity(body, "format", "run_id", "reply", "records_hash", "wants"); if (body["wants"] is not JsonArray wants || wants.Count is < 1 or > 64) throw new InvalidDataException();
        var hashes = new List<string>(); foreach (var raw in wants) { var want = raw as JsonObject ?? throw new InvalidDataException(); Exact(want, "sha256", "ranges"); var hash = String(want, "sha256"); if (!Hash(hash) || want["ranges"] is not JsonArray ranges || ranges.Count is < 1 or > 128) throw new InvalidDataException(); long previous = -1; foreach (var rangeRaw in ranges) { if (rangeRaw is not JsonArray range || range.Count != 2) throw new InvalidDataException(); var start = NodeNumber(range[0], 0, 46); var end = NodeNumber(range[1], 1, 47); if (start >= end || start < previous) throw new InvalidDataException(); previous = end; } hashes.Add(hash); }
        if (!hashes.SequenceEqual(hashes.Distinct().Order(Utf8Comparer.Instance))) throw new InvalidDataException("Attachment-Anforderung unsortiert.");
    }

    private static void ValidateAttachmentChunk(JsonObject body)
    {
        AttachmentIdentity(body, "format", "run_id", "reply", "records_hash", "sha256", "index", "data"); if (!Hash(String(body, "sha256"))) throw new InvalidDataException(); Number(body, "index", 0, 46);
        var encoded = String(body, "data"); byte[] raw; try { raw = Convert.FromBase64String(encoded); } catch (FormatException error) { throw new InvalidDataException("Chunk-Base64 ungültig.", error); }
        if (raw.Length is < 1 or > ChunkRaw || Convert.ToBase64String(raw) != encoded || TelefonCrypto.Canonical(body).Length > MaxChunkBody) throw new InvalidDataException("Attachment-Chunk ungültig.");
    }

    private static void ValidateAttachmentResult(JsonObject body)
    {
        AttachmentIdentity(body, "format", "run_id", "reply", "records_hash", "sha256", "state", "error"); if (!Hash(String(body, "sha256"))) throw new InvalidDataException();
        var state = Enum(body, "state", "complete", "failed"); var error = Enum(body, "error", "none", "not_found", "invalid", "too_large", "save_failed"); if ((state == "complete") != (error == "none")) throw new InvalidDataException("Attachment-Ergebnis ungültig.");
    }

    private static void ValidateDeletionProposals(JsonObject body)
    {
        Exact(body, "format", "run_id", "proposal_batch_id", "sequence", "last", "proposals"); Number(body, "format", 1, 1); Uuid4(String(body, "run_id")); Uuid4(String(body, "proposal_batch_id")); Number(body, "sequence", 0, 100000); Bool(body, "last");
        if (body["proposals"] is not JsonArray values || values.Count > 32) throw new InvalidDataException(); var ids = new List<string>();
        foreach (var raw in values) { var value = raw as JsonObject ?? throw new InvalidDataException(); Exact(value, "proposal_id", "kind", "id", "parent_id", "clock", "prior_hash", "deleted_ms", "label"); var proposal = String(value, "proposal_id"); Uuid4(proposal); var kind = String(value, "kind"); var id = String(value, "id"); var parent = String(value, "parent_id"); var label = String(value, "label"); if (!DeletionKinds.Contains(kind) || !Identifier(id) || !Identifier(parent, true) || (kind == "attachment") != (parent.Length != 0) || !Hash(String(value, "prior_hash")) || Encoding.UTF8.GetByteCount(label) > 240 || label.Any(character => character < 32 || character == 127)) throw new InvalidDataException(); NormalizeClock(value["clock"]); Number(value, "deleted_ms", 0, MaximumTimestamp); ids.Add(proposal); }
        OrderedIds(ids, body);
    }

    private static void ValidateDeletionDecision(JsonObject body)
    {
        Exact(body, "format", "run_id", "decision_id", "decisions"); Number(body, "format", 1, 1); Uuid4(String(body, "run_id")); Uuid4(String(body, "decision_id"));
        if (body["decisions"] is not JsonArray values || values.Count is < 1 or > 32) throw new InvalidDataException(); var ids = new List<string>();
        foreach (var raw in values) { var value = raw as JsonObject ?? throw new InvalidDataException(); Exact(value, "proposal_id", "decision", "expected_clock"); var id = String(value, "proposal_id"); Uuid4(id); Enum(value, "decision", "delete", "restore"); NormalizeClock(value["expected_clock"]); ids.Add(id); }
        OrderedIds(ids, body);
    }

    private static void AttachmentIdentity(JsonObject body, params string[] fields) { Exact(body, fields); Number(body, "format", 2, 2); Uuid4(String(body, "run_id")); Bool(body, "reply"); if (!Hash(String(body, "records_hash"))) throw new InvalidDataException(); }
    private static void Counts(JsonObject parent, string name, params string[] fields) { var value = parent[name] as JsonObject ?? throw new InvalidDataException(); Exact(value, fields); foreach (var field in fields) Number(value, field, 0, MaximumSafeInteger); }
    private static void OrderedIds(List<string> ids, JsonObject body) { if (!ids.SequenceEqual(ids.Distinct().Order(Utf8Comparer.Instance)) || TelefonCrypto.Canonical(body).Length > 192 * 1024) throw new InvalidDataException("Identitäten unsortiert."); }
    private static Dictionary<string, long> ClockMap(JsonArray clock) => clock.Select(raw => raw!.AsObject()).ToDictionary(item => String(item, "actor_id"), item => Number(item, "counter", 1, MaximumSafeInteger), StringComparer.Ordinal);
    private static string ShapedUuid(byte[] hash) { var bytes = hash[..16]; bytes[6] = (byte)((bytes[6] & 0x0f) | 0x40); bytes[8] = (byte)((bytes[8] & 0x3f) | 0x80); return new Guid(bytes.AsSpan(), bigEndian: true).ToString("D"); }
    private static bool Identifier(string value, bool allowEmpty = false) => Encoding.UTF8.GetByteCount(value) <= 160 && !value.Contains('\0') && value == value.Trim() && (allowEmpty || value.Length != 0);
    private static bool Hash(string value) => value.Length == 64 && value.All(character => character is >= '0' and <= '9' or >= 'a' and <= 'f');
    private static string Text(JsonObject body, string name, int maximum = 128 * 1024, bool identifier = false) { var value = String(body, name); if (Encoding.UTF8.GetByteCount(value) > maximum || identifier && value != value.Trim()) throw new InvalidDataException("Text ungültig."); return value; }
    private static string Enum(JsonObject body, string name, params string[] values) { var value = String(body, name); if (!values.Contains(value, StringComparer.Ordinal)) throw new InvalidDataException("Auswahlwert ungültig."); return value; }
    private static string String(JsonObject body, string name) => TelefonMessagingContract.String(body, name);
    private static string String(JsonNode? node) { if (node is not JsonValue value || !value.TryGetValue<string>(out var text)) throw new InvalidDataException("Text erwartet."); return text; }
    private static bool Bool(JsonObject body, string name) => TelefonMessagingContract.Boolean(body, name);
    private static long Number(JsonObject body, string name, long minimum, long maximum) => NodeNumber(body[name], minimum, maximum);
    private static long NodeNumber(JsonNode? node, long minimum, long maximum) { if (!TelefonProtocolContract.TryInteger(node, out var value) || value < minimum || value > maximum) throw new InvalidDataException("Ganzzahl ungültig."); return value; }
    private static void Uuid4(string value) { if (!TelefonProtocolContract.IsUuidV4(value)) throw new InvalidDataException("UUIDv4 ungültig."); }
    private static void Exact(JsonObject body, params string[] fields) => TelefonProtocolContract.ExactObject(body, fields);

    private sealed class Utf8Comparer : IComparer<string>
    {
        internal static readonly Utf8Comparer Instance = new();
        public int Compare(string? left, string? right) => (left, right) switch
        { (null, null) => 0, (null, _) => -1, (_, null) => 1, _ => Encoding.UTF8.GetBytes(left).AsSpan().SequenceCompareTo(Encoding.UTF8.GetBytes(right)) };
    }
}
