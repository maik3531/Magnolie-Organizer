using System.Globalization;
using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using System.Text.Json.Nodes;
using System.Text.RegularExpressions;

namespace MagnolieOrganizer.Windows;

// Refs #161. These identities describe periods, not daily appointment alarms.
// The user's source selection is still the only authority for imported calendars.
internal static class SchoolHolidayOnceReminders
{
    internal const string Prefix = "school-holiday-once:";
    private static readonly UTF8Encoding Utf8 = new(false, true);
    private static readonly IReadOnlyDictionary<string, string[]> RegionParents = ReadRegionParents();
    internal sealed record Projection(JsonObject[] Periods, JsonObject[] Series);
    private static readonly string[] SchedulingFields =
    [
        "datum", "zeit", "endDatum", "endZeit", "titel", "wiederholung",
        "icsAusnahmen", "icsZusatzDaten", "icsZusatzTermine", "icsAusnahmeTermine",
        "icsTimezones", "icsStatus", "icsOriginalDatum"
    ];
    private static readonly HashSet<string> SchedulingProperties =
        ["DTSTART", "DTEND", "DURATION", "RRULE", "RDATE", "EXDATE", "EXRULE", "RECURRENCE-ID", "STATUS"];

    private static IReadOnlyDictionary<string, string[]> ReadRegionParents()
    {
        using var document = JsonDocument.Parse(OfficialHolidayCatalogData.RegionParentsJson);
        return document.RootElement.EnumerateObject().SelectMany(country => country.Value.EnumerateObject().Select(region =>
            new KeyValuePair<string, string[]>(country.Name + "|" + region.Name,
                region.Value.EnumerateArray().Select(value => value.GetString()!).ToArray())))
            .ToDictionary(pair => pair.Key, pair => pair.Value, StringComparer.Ordinal);
    }

    private static JsonElement Child(JsonElement item, string name) =>
        item.ValueKind == JsonValueKind.Object && item.TryGetProperty(name, out var value) ? value : default;
    private static string Text(JsonElement item, string name) =>
        Child(item, name) is { ValueKind: JsonValueKind.String } value ? value.GetString()! : "";
    private static bool True(JsonElement item, string name) => Child(item, name).ValueKind == JsonValueKind.True;
    private static bool Date(string value, out DateTime date)
    {
        date = default;
        return value.Length == 10 && DateTime.TryParseExact(value, "yyyy-MM-dd", CultureInfo.InvariantCulture,
            DateTimeStyles.None, out date);
    }

    internal static bool ValidId(string? value)
    {
        if (value is not { Length: > 0 and <= 2048 } || value.Any(c => c < 32 || c == 127)) return false;
        try { _ = Utf8.GetByteCount(value); return true; }
        catch (EncoderFallbackException) { return false; }
    }

    internal static bool ValidKey(string key) => key.StartsWith(Prefix, StringComparison.Ordinal) &&
        key.Length == Prefix.Length + 64 && key[Prefix.Length..].All(char.IsAsciiHexDigitLower);

    internal static string Key(params string[] parts)
    {
        using var buffer = new MemoryStream();
        foreach (var part in parts)
        {
            var bytes = Utf8.GetBytes(part);
            buffer.Write(Encoding.ASCII.GetBytes(bytes.Length.ToString(CultureInfo.InvariantCulture) + ":"));
            buffer.Write(bytes);
        }
        return Prefix + Convert.ToHexString(SHA256.HashData(buffer.ToArray())).ToLowerInvariant();
    }

    internal static string OccurrenceKey(string basisKey, string originalDate) =>
        Key("v1", "occurrence", basisKey, originalDate);

    private static bool Cancelled(JsonElement item) => Text(item, "icsStatus").Equals("CANCELLED", StringComparison.OrdinalIgnoreCase) ||
        CalendarRecurrence.Properties(item).Any(p => p.Name == "STATUS" && p.Value.Equals("CANCELLED", StringComparison.OrdinalIgnoreCase));

    private static bool Confidential(JsonElement item) => True(item, "vertraulich") ||
        item.ValueKind == JsonValueKind.Object && CalendarRecurrence.Properties(item).Any(p =>
            p.Name == "CLASS" && p.Value.ToUpperInvariant() is "PRIVATE" or "CONFIDENTIAL");

    private static string Raw(CalendarRecurrence.Property property) =>
        property.Name + (property.Parameters.Length == 0 ? "" : ";" + string.Join(";", property.Parameters)) + ":" + property.Value;

    private static string? Uid(JsonElement item)
    {
        var series = Child(item, "icsSerienUid");
        if (series.ValueKind is not (JsonValueKind.Undefined or JsonValueKind.Null) &&
            !(series.ValueKind == JsonValueKind.String && series.GetString() == ""))
            return series.ValueKind == JsonValueKind.String && ValidId(series.GetString()) ? series.GetString() : null;
        var raw = CalendarRecurrence.Properties(item).Where(p => p.Name == "UID").ToArray();
        if (raw.Length > 0)
        {
            var values = raw.Select(p => CalendarRecurrence.TextValue(p.Value)).Distinct(StringComparer.Ordinal).ToArray();
            return values.Length == 1 && ValidId(values[0]) ? values[0] : null;
        }
        var uid = Child(item, "uid");
        return uid.ValueKind == JsonValueKind.String && ValidId(uid.GetString()) ? uid.GetString() : null;
    }

    private static bool Recurring(JsonElement item)
    {
        if (CalendarRecurrence.Properties(item).Any(p => p.Name is "RRULE" or "RDATE" or "EXRULE" or "RECURRENCE-ID")) return true;
        var kind = Text(Child(item, "wiederholung"), "art");
        return kind is not ("" or "none" or "keine") ||
            Child(item, "icsZusatzDaten") is { ValueKind: JsonValueKind.Array } dates && dates.GetArrayLength() > 0 ||
            Child(item, "icsZusatzTermine") is { ValueKind: JsonValueKind.Array } times && times.GetArrayLength() > 0;
    }

    private static JsonObject SeriesDescriptor(JsonElement item, string basisKey)
    {
        var result = new JsonObject { ["basisKey"] = basisKey };
        foreach (var field in SchedulingFields)
            if (item.TryGetProperty(field, out var value)) result[field] = JsonNode.Parse(value.GetRawText());
        var raw = new JsonArray();
        foreach (var property in CalendarRecurrence.Properties(item).Where(p => SchedulingProperties.Contains(p.Name)))
            raw.Add(Raw(property));
        result["icsRoundtrip"] = raw;
        if (Child(item, "icsRangeOverrides") is { ValueKind: JsonValueKind.Array } ranges)
        {
            var selected = new JsonArray();
            foreach (var block in ranges.EnumerateArray())
            {
                if (block.ValueKind != JsonValueKind.Array) continue;
                var lines = new JsonArray();
                foreach (var line in block.EnumerateArray())
                    if (line.ValueKind == JsonValueKind.String &&
                        CalendarRecurrence.ParseProperty(line.GetString()!) is { } p &&
                        (SchedulingProperties.Contains(p.Name) || p.Name == "SUMMARY")) lines.Add(line.GetString());
                selected.Add(lines);
            }
            result["icsRangeOverrides"] = selected;
        }
        return result;
    }

    private static bool AllDay(JsonElement item)
    {
        foreach (var field in new[] { "zeit", "endZeit" })
        {
            var value = Child(item, field);
            if (value.ValueKind is not (JsonValueKind.Undefined or JsonValueKind.Null) &&
                !(value.ValueKind == JsonValueKind.String && value.GetString() == "")) return false;
        }
        return !CalendarRecurrence.Properties(item).Any(p => (p.Name is "DTSTART" or "DTEND" or "RECURRENCE-ID") &&
            !p.Parameter("VALUE").Equals("DATE", StringComparison.OrdinalIgnoreCase));
    }

    private static bool SingleSpan(JsonElement item, DateTime first, CalendarRecurrence.SourceZone zone,
        out CalendarOccurrence occurrence)
    {
        occurrence = default;
        try
        {
            var occurrences = CalendarRecurrence.Expand(item, first.AddDays(-1), first.AddDays(1), zone);
            if (occurrences.Count != 1 || !occurrences[0].AllDay || occurrences[0].End <= occurrences[0].Start) return false;
            occurrence = occurrences[0];
            return true;
        }
        catch (Exception error) when (error is InvalidDataException or ArgumentException or FormatException or OverflowException or InvalidOperationException)
        { return false; }
    }

    private static bool NativeSelected(JsonElement item, JsonElement root)
    {
        var place = Child(Child(root, "einstellungen"), "ort");
        var country = Text(item, "country");
        if (True(item, "schulferienHerkunftUngueltig") || Text(item, "art") != "school-holiday" || Text(item, "providerType") != "School" ||
            Text(item, "temporalScope") != "FullDay" || !Regex.IsMatch(country, "^[A-Z]{2}$") ||
            country != Text(place, "land") || Child(place, "ferien").ValueKind == JsonValueKind.False) return false;
        var regions = Child(item, "regions");
        if (regions.ValueKind is not (JsonValueKind.Undefined or JsonValueKind.Null or JsonValueKind.Array)) return false;
        string[] scopes;
        if (regions.ValueKind == JsonValueKind.Array && regions.GetArrayLength() > 0)
        {
            if (regions.EnumerateArray().Any(v => v.ValueKind != JsonValueKind.String)) return false;
            scopes = regions.EnumerateArray().Select(v => v.GetString()!).ToArray();
        }
        else
        {
            var rawRegion = Child(item, "region");
            if (rawRegion.ValueKind is not (JsonValueKind.Undefined or JsonValueKind.String)) return false;
            scopes = Text(item, "region") is { Length: > 0 } value ? value.Split(',') : [];
        }
        if (scopes.Any(code => !Regex.IsMatch(code, "^[A-Z0-9-]{1,64}$"))) return false;
        string Normalize(string code) => code.Contains('-') ? code : country + "-" + code;
        scopes = scopes.Select(Normalize).ToArray();
        if (scopes.Any(code => !code.StartsWith(country + "-", StringComparison.Ordinal))) return false;
        if (True(item, "nationwide") || True(place, "alleRegionen")) return true;
        var region = Text(place, "region");
        if (!Regex.IsMatch(region, "^[A-Z0-9-]{1,64}$")) return false;
        region = Normalize(region);
        if (!region.StartsWith(country + "-", StringComparison.Ordinal)) return false;
        var accepted = new HashSet<string>(StringComparer.Ordinal) { region };
        foreach (var parent in RegionParents.GetValueOrDefault(country + "|" + region, [])) accepted.Add(parent);
        return scopes.Any(accepted.Contains);
    }

    private static string? NativeKey(JsonElement item)
    {
        var source = Child(item, "sourceId");
        if (new[] { "sourceId", "sourceRevision", "sourceRecordId", "sourceScope" }.Any(field =>
            Child(item, field) is var value && value.ValueKind is not (JsonValueKind.Undefined or JsonValueKind.Null) &&
            !(value.ValueKind == JsonValueKind.String && value.GetString() == "")))
        {
            var revision = Text(item, "sourceRevision");
            var scope = Child(item, "sourceScope");
            var record = Text(item, "sourceRecordId");
            if (source.ValueKind != JsonValueKind.String || !ValidId(source.GetString()) || !ValidId(record) ||
                !Regex.IsMatch(revision, "^[a-f0-9]{64}$") || scope.ValueKind != JsonValueKind.String ||
                scope.GetString() is not { Length: <= 2048 } scopeText || scopeText.Length > 0 && !ValidId(scopeText)) return null;
            return Key("v1", "native", source.GetString()!, Text(item, "country"), scopeText, record);
        }
        var id = Text(item, "ferienPeriodenId");
        return ValidId(id) ? Key("v1", "native", "openholidays", Text(item, "country"), "", id) : null;
    }

    private sealed class Periods
    {
        private readonly Dictionary<string, JsonObject> values = new(StringComparer.Ordinal);
        private readonly HashSet<string> conflicting = new(StringComparer.Ordinal);
        internal void Reject(string key) { conflicting.Add(key); values.Remove(key); }
        internal void Add(string key, string from, string through, string title)
        {
            if (conflicting.Contains(key)) return;
            if (!ValidKey(key) || !Date(from, out var start) || !Date(through, out var end) || end < start)
            { Reject(key); return; }
            if (values.TryGetValue(key, out var old))
            {
                if (old["von"]!.GetValue<string>() != from || old["bis"]!.GetValue<string>() != through) Reject(key);
                return;
            }
            values.Add(key, new JsonObject { ["key"] = key, ["von"] = from, ["bis"] = through, ["name"] = title });
        }
        internal JsonObject[] Result() => values.Values.ToArray();
    }

    private static IEnumerable<JsonElement> SourceOccurrences(JsonElement appointments, Func<JsonElement, bool> selected,
        Func<JsonElement, bool> excluded, bool confidential, CalendarRecurrence.SourceZone zone)
    {
        // The general import reconciler uses icsQuelleId internally. Give it
        // one exact (field, id) group at a time so fallback source fields can
        // neither cancel nor replace another source's master.
        foreach (var group in appointments.EnumerateArray().Where(selected)
            .GroupBy(item => SchoolHolidayReminderSources.Source(item)))
        {
            var rows = new JsonArray(group.Select(item =>
            {
                var row = JsonNode.Parse(item.GetRawText())!.AsObject();
                // The normal importer may use a detached local UID. The once
                // identity always uses the exact checked provider series UID.
                var uid = Uid(item) ?? "";
                row["uid"] = uid; row["icsSerienUid"] = uid;
                return (JsonNode)row;
            }).ToArray());
            var hiddenRanges = new HashSet<(string Uid, string Original)>();
            foreach (var row in rows.OfType<JsonObject>())
            {
                var value = JsonSerializer.SerializeToElement(row);
                if (!excluded(value) && (confidential || !Confidential(value))) continue;
                var recurrence = CalendarRecurrence.Properties(value).FirstOrDefault(p => p.Name == "RECURRENCE-ID");
                if (recurrence.Name is null) continue;
                if (recurrence.Parameter("RANGE").Equals("THISANDFUTURE", StringComparison.OrdinalIgnoreCase))
                    hiddenRanges.Add((Text(value, "uid"), recurrence.Value));
                // A hidden exception still removes the master's old member.
                // Its private content must never enter a master descriptor.
                row["icsRoundtrip"] = new JsonArray(Raw(recurrence), "STATUS:CANCELLED");
                row["icsStatus"] = "CANCELLED";
            }
            foreach (var row in rows.OfType<JsonObject>())
                if (row["icsRangeOverrides"] is JsonArray ranges)
                    for (var index = 0; index < ranges.Count; index++)
                    {
                        if (ranges[index] is not JsonArray block) continue;
                        var properties = block.OfType<JsonValue>().Select(line => CalendarRecurrence.ParseProperty(line.ToString()))
                            .OfType<CalendarRecurrence.Property>().ToArray();
                        var recurrence = properties.FirstOrDefault(p => p.Name == "RECURRENCE-ID");
                        if (recurrence.Name is null) continue;
                        if ((!confidential && properties.Any(p => p.Name == "CLASS" && p.Value.ToUpperInvariant() is "PRIVATE" or "CONFIDENTIAL")) ||
                            hiddenRanges.Contains((row["uid"]!.GetValue<string>(), recurrence.Value)))
                            ranges[index] = new JsonArray(Raw(recurrence), "STATUS:CANCELLED");
                    }
            try { ExchangeCodec.ReconcileRecurrences(rows, zone); }
            catch (Exception error) when (error is InvalidDataException or ArgumentException or FormatException or OverflowException or InvalidOperationException)
            { continue; }
            foreach (var row in rows.OfType<JsonObject>()) yield return JsonSerializer.SerializeToElement(row);
        }
    }

    internal static Projection Project(JsonElement root, bool confidential = true)
    {
        if (!True(Child(Child(root, "einstellungen"), "erinnerung"), "schulferienEinmal")) return new([], []);
        var periods = new Periods();
        var series = new List<JsonObject>();
        if (True(root, "nurErinnerungen") && Child(root, "version") is { ValueKind: JsonValueKind.Number } version &&
            version.TryGetInt32(out var number) && number == 1)
        {
            if (Child(root, "schulferienPerioden") is { ValueKind: JsonValueKind.Array } projected)
                foreach (var item in projected.EnumerateArray())
                    periods.Add(Text(item, "key"), Text(item, "von"), Text(item, "bis"), Text(item, "name"));
            if (Child(root, "schulferienSerien") is { ValueKind: JsonValueKind.Array } recurrences)
                foreach (var item in recurrences.EnumerateArray())
                    if (ValidKey(Text(item, "basisKey")) && AllDay(item)) series.Add(SeriesDescriptor(item, Text(item, "basisKey")));
            return new(periods.Result(), series.ToArray());
        }
        if (Child(root, "feiertage") is { ValueKind: JsonValueKind.Array } native)
            foreach (var item in native.EnumerateArray())
            {
                if (!NativeSelected(item, root) || !confidential && Confidential(item)) continue;
                if (NativeKey(item) is { } key)
                {
                    if (True(item, "schulferienZeitraumUngueltig")) periods.Reject(key);
                    else periods.Add(key, Text(item, "von"), Text(item, "bis"), Text(item, "name"));
                }
            }
        var selected = SchoolHolidayReminderSources.Create(root);
        var excluded = ContactGroupExclusions.Create(root, kind: "appointment");
        var zone = CalendarRecurrence.OrganizerZone(root);
        if (Child(root, "termine") is { ValueKind: JsonValueKind.Array } appointments)
            foreach (var item in SourceOccurrences(appointments, selected, excluded, confidential, zone))
            {
                if (excluded(item) || !confidential && Confidential(item) ||
                    SchoolHolidayReminderSources.Source(item) is not { } source ||
                    !ValidId(source.Id) || True(item, "schulferienUidUngueltig") || !AllDay(item) || Cancelled(item)) continue;
                var period = Child(item, "schulferienPeriode");
                if (period.ValueKind != JsonValueKind.Undefined)
                {
                    if (!ValidId(Text(period, "id"))) continue;
                    var key = Key("v1", "import", source.Field, source.Id, "period", Text(period, "id"), "");
                    var from = Text(period, "von"); var through = Text(period, "bis");
                    if (!Date(from, out var start) || !Date(through, out var end) ||
                        !Date(Text(item, "datum"), out var rowStart) || rowStart < start || rowStart > end ||
                        Text(item, "endDatum") is { Length: > 0 } rowEnd && (!Date(rowEnd, out var rowThrough) || rowThrough < rowStart || rowThrough > end) ||
                        Recurring(item) || !SingleSpan(item, rowStart, zone, out var actual) ||
                        actual.Start.Date < start || actual.End.AddDays(-1).Date > end)
                    { periods.Reject(key); continue; }
                    periods.Add(key, from, through, Text(item, "titel"));
                    continue;
                }
                if (Uid(item) is not { } uid) continue;
                var baseKey = Key("v1", "import", source.Field, source.Id, "uid", uid, "");
                if (!Date(Text(item, "datum"), out var first) ||
                    !Date(Text(item, "endDatum"), out var last) || last <= first)
                { periods.Reject(baseKey); continue; } // Daily UID rows are deliberately not periods.
                var descriptor = SeriesDescriptor(item, baseKey);
                if (Recurring(item)) { series.Add(descriptor); continue; }
                if (!SingleSpan(item, first, zone, out var occurrence) || occurrence.End <= occurrence.Start.AddDays(1))
                { periods.Reject(baseKey); continue; }
                periods.Add(baseKey, occurrence.Start.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture),
                    occurrence.End.AddDays(-1).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture), Text(item, "titel"));
            }
        return new(periods.Result(), series.ToArray());
    }

    internal static IReadOnlyList<(string Key, DateTime Start, DateTime Due)> Due(
        JsonElement root, DateTime now, Dictionary<string, string>? titles = null,
        Dictionary<string, string>? errors = null, Dictionary<string, bool>? allDay = null)
    {
        var projection = Project(root);
        var periods = new Periods();
        foreach (var item in projection.Periods)
            periods.Add(item["key"]!.GetValue<string>(), item["von"]!.GetValue<string>(),
                item["bis"]!.GetValue<string>(), item["name"]!.GetValue<string>());
        var zone = CalendarRecurrence.OrganizerZone(root);
        var nowUtc = CalendarRecurrence.NowUtc(now);
        foreach (var descriptor in projection.Series)
        {
            var basisKey = descriptor["basisKey"]!.GetValue<string>();
            try
            {
                using var document = JsonDocument.Parse(descriptor.ToJsonString());
                foreach (var occurrence in CalendarRecurrence.Expand(document.RootElement, nowUtc.AddDays(-4), nowUtc.AddDays(2), zone))
                {
                    if (!occurrence.AllDay || occurrence.End <= occurrence.Start.AddDays(1)) continue;
                    var original = (occurrence.OriginalStart ?? occurrence.Start).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture);
                    var key = OccurrenceKey(basisKey, original);
                    periods.Add(key, occurrence.Start.ToString("yyyy-MM-dd", CultureInfo.InvariantCulture),
                        occurrence.End.AddDays(-1).ToString("yyyy-MM-dd", CultureInfo.InvariantCulture),
                        occurrence.Summary is not null ? CalendarRecurrence.TextValue(occurrence.Summary) : Text(document.RootElement, "titel"));
                }
            }
            catch (Exception error) when (error is InvalidDataException or ArgumentException or FormatException or OverflowException or InvalidOperationException or TimeZoneNotFoundException or InvalidTimeZoneException)
            {
                if (errors is not null) errors[basisKey] = error.Message;
            }
        }
        var reminder = Child(Child(root, "einstellungen"), "erinnerung");
        var leadValue = Child(reminder, "vorlauf");
        var lead = leadValue.ValueKind == JsonValueKind.Number && leadValue.TryGetInt32(out var minutes) ? Math.Clamp(minutes, 0, 120) : 15;
        var includeMissed = Child(reminder, "verpasste").ValueKind != JsonValueKind.False;
        var result = new List<(string, DateTime, DateTime)>();
        foreach (var item in periods.Result())
        {
            var key = item["key"]!.GetValue<string>();
            Date(item["von"]!.GetValue<string>(), out var day);
            var start = day.AddHours(8);
            var startUtc = CalendarRecurrence.ToUtc(start, zone);
            var dueUtc = startUtc.AddMinutes(-lead);
            if (nowUtc < dueUtc || startUtc < nowUtc.AddHours(-72) || !includeMissed && nowUtc > startUtc.AddMinutes(5)) continue;
            result.Add((key, start, CalendarRecurrence.FromUtc(dueUtc, zone)));
            if (titles is not null) titles[key] = item["name"]!.GetValue<string>();
            if (allDay is not null) allDay[key] = true;
        }
        return result;
    }
}
