using System.Globalization;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace MagnolieOrganizer.Windows;

// Refs #860: official country calendars have exact published-year and region
// boundaries. A recognized country never silently falls back to another source.
internal static class OfficialHolidayCatalog
{
    internal static bool TryFetch(string country, IReadOnlyList<(string Code, string Name)> targets,
        IReadOnlyList<int> years, bool includeSchool, string language, Func<string, string> translate,
        out IReadOnlyList<HolidayEntry> entries, out IReadOnlyList<HolidayFetchScope> coverage,
        string? catalogJson = null)
    {
        entries = Array.Empty<HolidayEntry>();
        coverage = Array.Empty<HolidayFetchScope>();
        if (!OfficialHolidayCatalogData.Regions.TryGetValue(country, out var expectedRegions)) return false;
        void Require(bool condition)
        {
            if (!condition) throw new InvalidDataException(translate("The holiday service returned an unreadable response."));
        }
        // The optional source lets the contract test exercise malformed catalog
        // rows through this parser; production always uses the generated data.
        using var document = JsonDocument.Parse(catalogJson ?? OfficialHolidayCatalogData.Json);
        var root = document.RootElement;
        Require(root.ValueKind == JsonValueKind.Object && root.TryGetProperty("schemaVersion", out var version) &&
            version.ValueKind == JsonValueKind.Number && version.TryGetInt32(out var number) && number == 2);
        Require(root.TryGetProperty("countries", out var countries) && countries.ValueKind == JsonValueKind.Object &&
            countries.TryGetProperty(country, out _));
        var data = countries.GetProperty(country);
        Require(data.ValueKind == JsonValueKind.Object);
        Require(data.TryGetProperty("regions", out var regionsNode) && regionsNode.ValueKind == JsonValueKind.Array &&
            regionsNode.EnumerateArray().All(value => value.ValueKind == JsonValueKind.String &&
                Regex.IsMatch(value.GetString() ?? "", "^" + Regex.Escape(country) + "-[A-Z0-9-]{1,60}$")));
        var knownRegions = regionsNode.EnumerateArray().Select(value => value.GetString()!).ToHashSet(StringComparer.Ordinal);
        Require(knownRegions.SetEquals(expectedRegions));
        if (OfficialHolidayCatalogData.ExclusiveCountries.Contains(country) &&
            targets.Select(target => target.Code).Distinct(StringComparer.Ordinal).Count() > 1)
            throw new ArgumentException(translate("School holidays are not available for this region."));
        if (targets.Any(target => target.Code.Length > 0 && !knownRegions.Contains(target.Code)))
            throw new ArgumentException(translate("School holidays are not available for this region."));
        var coverageYears = new Dictionary<string, Dictionary<string, HashSet<int>>>(StringComparer.Ordinal);
        foreach (var (kind, prefix) in new[] { ("public-holiday", "public"), ("school-holiday", "school") })
        {
            Require(data.TryGetProperty(prefix + "Years", out var value) && value.ValueKind == JsonValueKind.Array &&
                value.EnumerateArray().All(item => item.ValueKind == JsonValueKind.Number &&
                    item.TryGetInt32(out var year) && year is >= 1900 and <= 2200));
            var available = value.EnumerateArray().Select(item => item.GetInt32()).ToHashSet();
            Require(data.TryGetProperty(prefix + "Coverage", out var scopes) && scopes.ValueKind == JsonValueKind.Object);
            var scopeYears = new Dictionary<string, HashSet<int>>(StringComparer.Ordinal);
            foreach (var scope in scopes.EnumerateObject())
            {
                Require((scope.Name.Length == 0 || knownRegions.Contains(scope.Name)) &&
                    scope.Value.ValueKind == JsonValueKind.Array && scope.Value.EnumerateArray().All(item =>
                    item.ValueKind == JsonValueKind.Number && item.TryGetInt32(out var year) && available.Contains(year)));
                scopeYears[scope.Name] = scope.Value.EnumerateArray().Select(item => item.GetInt32()).ToHashSet();
            }
            coverageYears[kind] = scopeYears;
        }
        Require(data.TryGetProperty("entries", out var rows) && rows.ValueKind == JsonValueKind.Array);
        language = language.Trim().Split(['-', '_', '.', '@'], 2)[0].ToUpperInvariant();
        if (language == "SYSTEM") language = "DE";
        string Localized(JsonElement item, string singular, string plural)
        {
            Require(item.TryGetProperty(singular, out var node) && node.ValueKind == JsonValueKind.String &&
                (node.GetString()?.Length ?? 0) <= 4096);
            var text = node.GetString()!;
            if (item.TryGetProperty(plural, out var translations))
            {
                Require(translations.ValueKind == JsonValueKind.Object && translations.EnumerateObject().All(pair =>
                    pair.Value.ValueKind == JsonValueKind.String && (pair.Value.GetString()?.Length ?? 0) <= 4096));
                var chosen = translations.EnumerateObject().FirstOrDefault(pair => pair.Name.Equals(language, StringComparison.OrdinalIgnoreCase));
                var english = translations.EnumerateObject().FirstOrDefault(pair => pair.Name.Equals("EN", StringComparison.OrdinalIgnoreCase));
                if (chosen.Value.ValueKind == JsonValueKind.String && chosen.Value.GetString()!.Length > 0) text = chosen.Value.GetString()!;
                else if (english.Value.ValueKind == JsonValueKind.String && english.Value.GetString()!.Length > 0) text = english.Value.GetString()!;
            }
            return text;
        }
        var selectedRows = new List<HolidayEntry>();
        foreach (var item in rows.EnumerateArray())
        {
            Require(item.ValueKind == JsonValueKind.Object);
            Require(Text(item, "country") == country);
            var from = Text(item, "von"); var to = Text(item, "bis");
            Require(DateOnly.TryParseExact(from, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var start) &&
                DateOnly.TryParseExact(to, "yyyy-MM-dd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var end) && end >= start);
            var kind = Text(item, "art"); var type = Text(item, "providerType"); var temporal = Text(item, "temporalScope");
            Require((kind == "public-holiday" && type is ("Public" or "Bank" or "Optional" or "Observance") ||
                    kind == "school-holiday" && type is ("School" or "BackToSchool" or "EndOfLessons")) &&
                    temporal is ("FullDay" or "HalfDay" or "PartDay"));
            Require(item.TryGetProperty("nationwide", out var whole) && whole.ValueKind is JsonValueKind.True or JsonValueKind.False);
            var nationwide = whole.GetBoolean();
            Require(item.TryGetProperty("regions", out var scopesNode) && scopesNode.ValueKind == JsonValueKind.Array &&
                scopesNode.EnumerateArray().All(value => value.ValueKind == JsonValueKind.String && knownRegions.Contains(value.GetString()!)));
            var scopes = scopesNode.EnumerateArray().Select(value => value.GetString()!).Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal).ToArray();
            Require(nationwide ? scopes.Length == 0 : scopes.Length > 0);
            var name = Localized(item, "name", "names"); var comment = Localized(item, "comment", "comments");
            Require(name.Trim().Length > 0);
            if (kind == "school-holiday" && !includeSchool || !years.Any(year =>
                StringComparer.Ordinal.Compare(from, $"{year}-12-31") <= 0 && StringComparer.Ordinal.Compare(to, $"{year}-01-01") >= 0)) continue;
            foreach (var target in targets.Where(target => target.Code.Length == 0 || nationwide || scopes.Contains(target.Code, StringComparer.Ordinal)))
                selectedRows.Add(new HolidayEntry(from, to, name, kind, target.Code, target.Name, country, nationwide, scopes, type, temporal, comment));
        }
        entries = selectedRows.GroupBy(item => new { item.von, item.bis, item.name, item.art,
                item.providerType, item.temporalScope, item.comment, item.nationwide })
            .Select(group => group.First() with {
                region = string.Join(",", group.Select(item => item.region).Where(code => code.Length > 0).Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal)),
                regionName = string.Join(", ", group.Select(item => item.regionName).Where(name => name.Length > 0).Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal)),
                regions = group.SelectMany(item => item.regions).Distinct(StringComparer.Ordinal).Order(StringComparer.Ordinal).ToArray()
            }).OrderBy(item => item.von, StringComparer.Ordinal).ThenBy(item => item.name, StringComparer.Ordinal).ToArray();
        var certified = new List<HolidayFetchScope>();
        foreach (var target in targets.Select(target => target.Code).Distinct(StringComparer.Ordinal))
        {
            // No fallback from a positive year label to replacement authority.
            foreach (var (kind, byScope) in coverageYears)
            {
                if (kind == "school-holiday" && !includeSchool) continue;
                if (!byScope.TryGetValue(target, out var publishedYears)) continue;
                foreach (var year in years.Where(publishedYears.Contains))
                    certified.Add(new HolidayFetchScope(country, target, kind, $"{year}-01-01", $"{year}-12-31"));
            }
        }
        coverage = certified;
        return true;
    }

    private static string Text(JsonElement value, string key) => value.TryGetProperty(key, out var node) &&
        node.ValueKind == JsonValueKind.String ? node.GetString() ?? "" : "";
}
