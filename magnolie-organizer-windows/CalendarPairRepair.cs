using System.Text.Json;
using System.Text.Json.Nodes;

namespace MagnolieOrganizer.Windows;

internal sealed record CalendarPairRepair(JsonObject Original, JsonObject Proposed,
    JsonObject Kept, JsonObject Removed, JsonObject Survivor)
{
    internal static CalendarPairRepair? Find(JsonObject book)
    {
        if (book["termine"] is not JsonArray appointments || appointments.Any(row => row is not JsonObject) ||
            book["aufgaben"] is not (null or JsonArray) ||
            book["aufgaben"] is JsonArray tasks && tasks.Any(row => row is not JsonObject)) return null;
        var counts = appointments.OfType<JsonObject>().GroupBy(row => Text(row, "uid"), StringComparer.Ordinal)
            .ToDictionary(group => group.Key, group => group.Count(), StringComparer.Ordinal);
        foreach (var row in appointments.OfType<JsonObject>())
        {
            var uid = Text(row, "uid");
            if (uid.Length == 0 || counts[uid] != 2) continue;
            if (Plan(book, row, appointments) is { } plan) return plan;
        }
        return null;
    }

    private static CalendarPairRepair? Plan(JsonObject book, JsonObject keep, JsonArray appointments)
    {
        var keepId = Text(keep, "id");
        var removed = appointments.OfType<JsonObject>().Single(row =>
            !ReferenceEquals(row, keep) && Text(row, "uid") == Text(keep, "uid"));
        var removeId = Text(removed, "id");
        if (keepId.Length == 0 || removeId.Length == 0 || keepId == removeId ||
            appointments.OfType<JsonObject>().Count(row => Text(row, "id") == keepId) != 1 ||
            appointments.OfType<JsonObject>().Count(row => Text(row, "id") == removeId) != 1 ||
            ExternallyBound(keep) || ExternallyBound(removed) ||
            ReadOccurrence(keep) is not { } exact || ReadOccurrence(removed) != exact ||
            !NativeBookJson.Same(WithoutLocalLinks(keep), WithoutLocalLinks(removed))) return null;
        foreach (var other in appointments.OfType<JsonObject>())
        {
            if (ReferenceEquals(other, keep) || ReferenceEquals(other, removed) ||
                Text(other, "icsQuelleId") != Text(keep, "icsQuelleId") ||
                Text(other, "icsSerienUid") != Text(keep, "icsSerienUid")) continue;
            if (IsSeriesMaster(other)) continue;
            if (ReadOccurrence(other) is not { } independent || independent.Value == exact.Value ||
                (independent.Zone, independent.LocalDate, independent.Utc) != (exact.Zone, exact.LocalDate, exact.Utc))
                return null;
        }

        if (Links(keep) is not { } keepLinks || Links(removed) is not { } removeLinks) return null;
        var links = keepLinks.Concat(removeLinks).Distinct(StringComparer.Ordinal).ToArray();
        var tasks = (book["aufgaben"] as JsonArray ?? []).OfType<JsonObject>().ToLookup(task => Text(task, "id"), StringComparer.Ordinal);
        foreach (var id in links)
        {
            var owners = tasks[id].ToArray();
            if (owners.Length != 1) return null;
            var backlink = owners[0]["vonTermin"];
            if (backlink is not null && String(backlink) is not "" && String(backlink) != keepId && String(backlink) != removeId)
                return null;
        }
        if (tasks.SelectMany(group => group).Any(task =>
            Text(task, "vonTermin") == removeId && !removeLinks.Contains(Text(task, "id"), StringComparer.Ordinal))) return null;

        var after = book.DeepClone().AsObject();
        var rows = after["termine"]!.AsArray();
        var survivor = rows.OfType<JsonObject>().Single(row => Text(row, "id") == keepId);
        rows.Remove(rows.OfType<JsonObject>().Single(row => Text(row, "id") == removeId));
        if (keep.ContainsKey("aufgaben") || removed.ContainsKey("aufgaben"))
            survivor["aufgaben"] = new JsonArray(links.Select(id => (JsonNode?)JsonValue.Create(id)).ToArray());
        foreach (var task in (after["aufgaben"] as JsonArray ?? []).OfType<JsonObject>())
            if (Text(task, "vonTermin") == removeId) task["vonTermin"] = keepId;
        return References(after, removeId) ? null : new(book, after, keep, removed, survivor);
    }

    private static (string Value, string Zone, bool LocalDate, bool Utc)? ReadOccurrence(JsonObject row)
    {
        var item = JsonSerializer.SerializeToElement(row);
        if (ReminderScheduler.DetachedCopyDigest(item) is null) return null;
        var rid = CalendarRecurrence.Properties(item).Single(property => property.Name == "RECURRENCE-ID");
        return (rid.Value, rid.Parameter("TZID"), rid.Value.Length == 8, rid.Value.EndsWith('Z'));
    }

    private static bool IsSeriesMaster(JsonObject row)
    {
        if (Text(row, "uid") != Text(row, "icsSerienUid") || row["icsRoundtrip"] is not JsonArray lines ||
            lines.Any(line => String(line)?.StartsWith("RECURRENCE-ID", StringComparison.OrdinalIgnoreCase) == true)) return false;
        return CalendarRecurrence.Properties(JsonSerializer.SerializeToElement(row)).Any(property => property.Name == "RRULE");
    }

    private static bool ExternallyBound(JsonObject row) =>
        row["sync"] is not null && (row["sync"] is not JsonValue sync || !sync.TryGetValue<bool>(out var active) || active) ||
        row["syncKalenderUid"] is not null && String(row["syncKalenderUid"]) != "" ||
        row["syncQuellen"] is not (null or JsonObject { Count: 0 }) ||
        row["kalenderQuelle"] is not (null or JsonObject { Count: 0 }) &&
        (row["kalenderQuelle"] is not JsonObject provider || Text(provider, "anbieter") != "ICS");

    private static JsonObject WithoutLocalLinks(JsonObject row)
    {
        var copy = row.DeepClone().AsObject();
        copy.Remove("id");
        copy.Remove("aufgaben");
        return copy;
    }

    private static string[]? Links(JsonObject row)
    {
        if (!row.ContainsKey("aufgaben")) return [];
        if (row["aufgaben"] is not JsonArray values) return null;
        var links = values.Select(String).ToArray();
        return links.Any(string.IsNullOrEmpty) || links.Distinct(StringComparer.Ordinal).Count() != links.Length
            ? null : links.Select(value => value!).ToArray();
    }

    private static bool References(JsonNode? node, string id) => node switch
    {
        JsonArray array => array.Any(value => References(value, id)),
        JsonObject map => map.Any(field => field.Key.Contains(id, StringComparison.Ordinal) || References(field.Value, id)),
        _ => String(node)?.Contains(id, StringComparison.Ordinal) == true
    };

    internal static string Text(JsonObject row, string field) => String(row[field]) ?? "";
    private static string? String(JsonNode? value) => value is JsonValue scalar && scalar.TryGetValue<string>(out var text) ? text : null;
}
