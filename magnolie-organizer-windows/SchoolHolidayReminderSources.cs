using System.Text.Json;

namespace MagnolieOrganizer.Windows;

// Refs #161: only the user's exact source selection suppresses reminders.
// Calendar contents (title, UID, category and PRODID) never classify a source.
internal static class SchoolHolidayReminderSources
{
    private static readonly string[] Fields = ["icsQuelleId", "syncKalenderUid", "kalenderQuelle.id"];
    internal readonly record struct SourceIdentity(string Field, string Id);

    private static JsonElement Property(JsonElement value, string name) =>
        value.ValueKind == JsonValueKind.Object && value.TryGetProperty(name, out var item) ? item : default;

    private static bool ValidId(JsonElement value) => value.ValueKind == JsonValueKind.String &&
        value.GetString() is { Length: > 0 and <= 2048 } text && !text.Any(character => character < 32 || character == 127);

    internal static SourceIdentity? Source(JsonElement item)
    {
        foreach (var field in Fields)
        {
            var value = field == "kalenderQuelle.id"
                ? Property(Property(item, "kalenderQuelle"), "id") : Property(item, field);
            if (value.ValueKind is JsonValueKind.Undefined or JsonValueKind.Null ||
                value.ValueKind == JsonValueKind.String && value.GetString() == "") continue;
            // A malformed stronger identity must not grant an alias permission
            // to suppress an otherwise ordinary appointment's reminder.
            if (!ValidId(value)) return null;
            return new SourceIdentity(field, value.GetString()!);
        }
        return null;
    }

    internal static Func<JsonElement, bool> Create(JsonElement root)
    {
        var rules = Property(Property(Property(root, "einstellungen"), "erinnerung"), "schulferienQuellen");
        if (rules.ValueKind != JsonValueKind.Array) return _ => false;
        var selected = new HashSet<SourceIdentity>();
        foreach (var rule in rules.EnumerateArray().Take(256))
        {
            var field = Property(rule, "feld");
            var id = Property(rule, "id");
            if (field.ValueKind != JsonValueKind.String || !Fields.Contains(field.GetString(), StringComparer.Ordinal) || !ValidId(id))
                continue;
            selected.Add(new SourceIdentity(field.GetString()!, id.GetString()!));
        }
        if (selected.Count == 0) return _ => false;
        return item => Source(item) is { } identity && selected.Contains(identity);
    }
}
