using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

// Access is serialized by the native profile lease and mutation gate. The
// reminder worker must be stopped before preparing or completing a transition.
internal sealed class CalendarRepairReceiptTransition(WindowsPaths paths, AtomicStore store)
{
    private const int ReceiptLimit = 64 * 1024 * 1024;
    private const int IntentLimit = 1024 * 1024;
    private string IntentPath => Path.Combine(paths.Root, ".kalender-paarreparatur.json");
    internal bool Pending => Path.Exists(IntentPath);

    internal string Prepare(CalendarPairRepair repair, string beforeRevision, string nextStoredBook)
    {
        var afterRevision = Convert.ToHexString(SHA256.HashData(Encoding.UTF8.GetBytes(nextStoredBook))).ToLowerInvariant();
        if (Pending || beforeRevision == afterRevision || store.ReadRawRevision(paths.Data) != beforeRevision)
            throw new InvalidDataException("Calendar repair primary revision changed.");
        var (_, receipts, times) = ReadLedger();
        var additions = new JsonObject();
        if (receipts.Count != 0)
        {
            string[] Prefixes(JsonObject row)
            {
                var digest = ReminderScheduler.DetachedCopyDigest(JsonSerializer.SerializeToElement(row))
                    ?? throw new InvalidDataException("Calendar repair has no exact alarm identity.");
                return [CalendarPairRepair.Text(row, "id") + "@", "detached-copy:" + digest + "@"];
            }
            var oldPrefixes = Prefixes(repair.Kept).Concat(Prefixes(repair.Removed)).ToArray();
            var oldMarks = receipts.Where(key => oldPrefixes.Any(prefix => key.StartsWith(prefix, StringComparison.Ordinal))).ToArray();
            if (oldMarks.Length != 0)
            {
                var kept = ReminderScheduler.CalendarRepairCoordinates(repair.Original, repair.Kept);
                var removed = ReminderScheduler.CalendarRepairCoordinates(repair.Original, repair.Removed);
                var survivor = ReminderScheduler.CalendarRepairCoordinates(repair.Proposed, repair.Survivor);
                var coordinates = kept.Keys.ToHashSet(StringComparer.Ordinal);
                if (!coordinates.SetEquals(removed.Keys) || !coordinates.SetEquals(survivor.Keys))
                    throw new InvalidDataException("Calendar repair changed the alarm coordinates.");
                var sources = new Dictionary<string, string>(StringComparer.Ordinal);
                foreach (var coordinate in kept.Keys)
                    foreach (var key in kept[coordinate].Concat(removed[coordinate]))
                        if (!sources.TryAdd(key, coordinate) && sources[key] != coordinate)
                            throw new InvalidDataException("Calendar repair has ambiguous alarm receipts.");
                foreach (var key in oldMarks)
                {
                    if (!sources.TryGetValue(key, out var coordinate))
                        throw new InvalidDataException("Calendar repair cannot verify a previous alarm receipt.");
                    foreach (var target in survivor[coordinate])
                    {
                        if (receipts.Contains(target)) continue;
                        if (!additions.ContainsKey(target) || additions[target] is null)
                            additions[target] = times[key]?.DeepClone();
                    }
                }
            }
        }
        var intent = new JsonObject
        {
            ["version"] = 1, ["before"] = beforeRevision, ["after"] = afterRevision, ["receipts"] = additions
        };
        if (additions.Count > 1024 || additions.Any(entry => !ReceiptKey(entry.Key) || !Timestamp(entry.Value)))
            throw new InvalidDataException("Calendar repair has too many alarm receipts to verify.");
        var serialized = intent.ToJsonString();
        store.Write(IntentPath, serialized, IntentLimit);
        if (store.Read(IntentPath, IntentLimit) != serialized || store.ReadRawRevision(paths.Data) != beforeRevision)
            throw new InvalidDataException("Calendar repair changed while recording the transition.");
        return afterRevision;
    }

    internal void Finish()
    {
        var intentRevision = store.ReadRawRevision(IntentPath, IntentLimit);
        if (intentRevision is null) return;
        var intent = JsonNode.Parse(store.Read(IntentPath, IntentLimit) ?? "") as JsonObject;
        if (intent is not { Count: 4 } || intent["version"] is not JsonValue version ||
            !version.TryGetValue<int>(out var marker) || marker != 1 ||
            Revision(intent["before"]) is not { } before || Revision(intent["after"]) is not { } after ||
            before == after || intent["receipts"] is not JsonObject additions ||
            additions.Count > 1024 || additions.Any(entry => !ReceiptKey(entry.Key) || !Timestamp(entry.Value)))
            throw new InvalidDataException("Calendar repair transition is damaged.");
        var actual = store.ReadRawRevision(paths.Data);
        if (actual == after)
        {
            var (ledger, receipts, times) = ReadLedger();
            var values = ledger["reported"]!.AsArray();
            var changed = false;
            foreach (var (key, time) in additions)
            {
                if (!receipts.Add(key)) continue;
                values.Add(key);
                if (time is not null) times[key] = time.DeepClone();
                changed = true;
            }
            if (store.ReadRawRevision(paths.Data) != after)
                throw new InvalidDataException("Calendar repair primary revision changed.");
            if (changed)
            {
                var serialized = ledger.ToJsonString();
                store.WriteRecoverableJson(paths.ReminderState, serialized, ReceiptLimit);
                if (store.Read(paths.ReminderState, ReceiptLimit) != serialized)
                    throw new IOException("Calendar repair receipts could not be verified.");
            }
            if (additions.Count != 0)
            {
                var primaryLedger = store.Read(paths.ReminderState, ReceiptLimit)
                    ?? throw new IOException("Calendar repair receipts could not be verified.");
                var backupLedger = AtomicStore.BackupPath(paths.ReminderState);
                if (store.Read(backupLedger, ReceiptLimit) != primaryLedger)
                    store.Write(backupLedger, primaryLedger, ReceiptLimit);
                if (store.Read(backupLedger, ReceiptLimit) != primaryLedger)
                    throw new IOException("Calendar repair receipt backup could not be verified.");
            }
            var backup = AtomicStore.BackupPath(paths.Data);
            if (store.ReadRawRevision(backup) != after)
            {
                var primary = store.Read(paths.Data) ?? throw new IOException("Calendar repair primary book is missing.");
                if (store.ReadRawRevision(paths.Data) != after)
                    throw new InvalidDataException("Calendar repair primary revision changed.");
                store.Write(backup, primary);
                if (store.ReadRawRevision(backup) != after)
                    throw new IOException("Calendar repair backup could not be verified.");
            }
            // The old plaintext reminder projection belongs to the previous
            // primary. The normal unlocked path rebuilds it with current consent.
            File.Delete(AtomicStore.BackupPath(paths.ReminderData));
            File.Delete(paths.ReminderData);
        }
        else if (actual != before)
            throw new InvalidDataException("Calendar repair primary revision changed.");
        if (store.ReadRawRevision(paths.Data) != actual || store.ReadRawRevision(IntentPath, IntentLimit) != intentRevision)
            throw new InvalidDataException("Calendar repair changed during receipt recovery.");
        File.Delete(IntentPath);
    }

    private (JsonObject Ledger, HashSet<string> Keys, JsonObject Times) ReadLedger()
    {
        var text = store.Read(paths.ReminderState, ReceiptLimit);
        if (text is null && File.Exists(AtomicStore.BackupPath(paths.ReminderState)))
            throw new InvalidDataException("Calendar repair reminder receipts are unavailable.");
        var node = text is null ? new JsonArray() : JsonNode.Parse(text);
        var ledger = node switch
        {
            JsonArray legacy => new JsonObject { ["version"] = 2, ["reported"] = legacy },
            JsonObject current => current,
            _ => throw new InvalidDataException("Calendar repair reminder receipts are damaged.")
        };
        if (ledger["reported"] is not JsonArray reported ||
            ledger["reportedAt"] is not (null or JsonObject))
            throw new InvalidDataException("Calendar repair reminder receipts are damaged.");
        var times = ledger["reportedAt"] as JsonObject ?? new JsonObject();
        if (times.Parent is null) ledger["reportedAt"] = times;
        var keys = new HashSet<string>(StringComparer.Ordinal);
        foreach (var entry in reported)
            if (entry is not JsonValue value || !value.TryGetValue<string>(out var key) ||
                !ReceiptKey(key) || !keys.Add(key))
                throw new InvalidDataException("Calendar repair reminder receipts are damaged.");
        if (times.Any(entry => !ReceiptKey(entry.Key) || !Timestamp(entry.Value)))
            throw new InvalidDataException("Calendar repair reminder receipts are damaged.");
        return (ledger, keys, times);
    }

    private static string? Revision(JsonNode? value) => value is JsonValue scalar &&
        scalar.TryGetValue<string>(out var text) && text.Length == 64 && text.All(char.IsAsciiHexDigitLower) ? text : null;

    private static bool ReceiptKey(string key) => key.Length is > 0 and <= 8192 && !key.Any(char.IsControl);

    private static bool Timestamp(JsonNode? value) => value is null || value is JsonValue scalar &&
        scalar.TryGetValue<string>(out var text) && text.Length <= 128 &&
        DateTimeOffset.TryParse(text, System.Globalization.CultureInfo.InvariantCulture,
            System.Globalization.DateTimeStyles.None, out _);
}
