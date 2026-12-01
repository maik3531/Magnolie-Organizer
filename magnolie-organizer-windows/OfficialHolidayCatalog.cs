using System.Globalization;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace MagnolieOrganizer.Windows;

// Refs #860: official country calendars have exact published-year and region
// boundaries. A recognized country never silently falls back to another source.
internal static class OfficialHolidayCatalog
{
    internal sealed record SourceContext(string Id, string Revision, string Scope, bool RequiresRegion);
    internal sealed record RoutedResult(IReadOnlySet<string> ManagedKinds, IReadOnlyList<HolidayEntry> Entries,
        IReadOnlyList<HolidayFetchScope> Coverage, IReadOnlyList<HolidaySourceState> Sources,
        IReadOnlyDictionary<string, string> PublicRegionAliases,
        IReadOnlySet<(string Kind, string Region)> ManagedScopes, IReadOnlySet<string> RegionalKinds);

    internal static bool TryFetch(string country, IReadOnlyList<(string Code, string Name)> targets,
        IReadOnlyList<int> years, bool includeSchool, string language, Func<string, string> translate,
        out IReadOnlyList<HolidayEntry> entries, out IReadOnlyList<HolidayFetchScope> coverage,
        string? catalogJson = null, JsonElement? calendarData = null, string[]? sourceRegions = null,
        string? onlyKind = null, SourceContext? source = null)
    {
        entries = Array.Empty<HolidayEntry>();
        coverage = Array.Empty<HolidayFetchScope>();
        var recognized = OfficialHolidayCatalogData.Regions.TryGetValue(country, out var expectedRegions);
        if (calendarData is null && !recognized) return false;
        expectedRegions = sourceRegions ?? expectedRegions;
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
            (calendarData is not null || countries.TryGetProperty(country, out _)));
        var data = calendarData ?? countries.GetProperty(country);
        Require(data.ValueKind == JsonValueKind.Object);
        Require(data.TryGetProperty("regions", out var regionsNode) && regionsNode.ValueKind == JsonValueKind.Array &&
            regionsNode.EnumerateArray().All(value => value.ValueKind == JsonValueKind.String &&
                Regex.IsMatch(value.GetString() ?? "", "^" + Regex.Escape(country) + "-[A-Z0-9-]{1,60}$")));
        var knownRegions = regionsNode.EnumerateArray().Select(value => value.GetString()!).ToHashSet(StringComparer.Ordinal);
        Require(expectedRegions is not null && knownRegions.SetEquals(expectedRegions));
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
            Require(nationwide ? scopes.Length == 0 || source is { RequiresRegion: true } && knownRegions.SetEquals(scopes) : scopes.Length > 0);
            var name = Localized(item, "name", "names"); var comment = Localized(item, "comment", "comments");
            Require(name.Trim().Length > 0);
            if (onlyKind is not null && kind != onlyKind || kind == "school-holiday" && !includeSchool || !years.Any(year =>
                StringComparer.Ordinal.Compare(from, $"{year}-12-31") <= 0 && StringComparer.Ordinal.Compare(to, $"{year}-01-01") >= 0)) continue;
            var recordId = source is null ? null : Text(item, "sourceRecordId");
            Require(source is null || Regex.IsMatch(recordId ?? "", "^[A-Za-z0-9._:-]{1,128}$"));
            foreach (var target in targets.Where(target => target.Code.Length == 0 || nationwide || scopes.Contains(target.Code, StringComparer.Ordinal)))
            {
                Require(source is not { RequiresRegion: true } || target.Code.Length > 0);
                selectedRows.Add(new HolidayEntry(from, to, name, kind, target.Code, target.Name, country,
                    source is { RequiresRegion: true } ? false : nationwide,
                    source is { RequiresRegion: true } ? [target.Code] : scopes, type, temporal, comment,
                    source?.Id, source?.Revision, recordId, source?.Scope));
            }
        }
        entries = selectedRows.GroupBy(item => new { item.von, item.bis, item.name, item.art,
                item.providerType, item.temporalScope, item.comment, item.nationwide,
                item.sourceId, item.sourceRevision, item.sourceRecordId, item.sourceScope,
                sourceRegion = item.sourceId is null ? "" : item.region })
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
                if (onlyKind is not null && kind != onlyKind || kind == "school-holiday" && !includeSchool) continue;
                if (!byScope.TryGetValue(target, out var publishedYears)) continue;
                foreach (var year in years.Where(publishedYears.Contains))
                    certified.Add(new HolidayFetchScope(country, target, kind, $"{year}-01-01", $"{year}-12-31"));
            }
        }
        coverage = certified;
        return true;
    }

    // Policy ownership and source eligibility are distinct: a blocked or
    // unpublished managed scope must never silently fall through to an API.
    internal static RoutedResult FetchRouted(string country, IReadOnlyList<(string Code, string Name)> targets,
        IReadOnlyList<int> years, bool includeSchool, string language, Func<string, string> translate,
        string? routingJson = null)
    {
        void Require(bool condition)
        {
            if (!condition) throw new InvalidDataException(translate("The holiday service returned an unreadable response."));
        }
        using var document = JsonDocument.Parse(routingJson ?? OfficialHolidayCatalogData.RoutingJson);
        var root = document.RootElement;
        Require(root.ValueKind == JsonValueKind.Object && root.TryGetProperty("schemaVersion", out var version) &&
            version.ValueKind == JsonValueKind.Number && version.TryGetInt32(out var number) && number == 1);
        Require(root.TryGetProperty("sources", out var sources) && sources.ValueKind == JsonValueKind.Object &&
            root.TryGetProperty("policies", out var policies) && policies.ValueKind == JsonValueKind.Array);
        var publicAliases = new Dictionary<string, string>(StringComparer.Ordinal);
        if (root.TryGetProperty("publicRegionAliases", out var aliases))
        {
            Require(aliases.ValueKind == JsonValueKind.Object);
            foreach (var territory in aliases.EnumerateObject())
            {
                Require(Regex.IsMatch(territory.Name, "^[A-Z]{2}$") && territory.Value.ValueKind == JsonValueKind.Object);
                foreach (var alias in territory.Value.EnumerateObject())
                {
                    var actual = alias.Value.ValueKind == JsonValueKind.String ? alias.Value.GetString()! : "";
                    var pattern = "^" + Regex.Escape(territory.Name) + "-[A-Z0-9-]{1,60}$";
                    Require(Regex.IsMatch(alias.Name, pattern) && Regex.IsMatch(actual, pattern) &&
                        alias.Name != actual && !territory.Value.TryGetProperty(actual, out _));
                    if (territory.Name == country) Require(publicAliases.TryAdd(alias.Name, actual));
                }
            }
        }
        var managed = new HashSet<string>(StringComparer.Ordinal);
        var managedScopes = new HashSet<(string Kind, string Region)>();
        var regionalKinds = new HashSet<string>(StringComparer.Ordinal);
        var policyKeys = new HashSet<(string, string)>();
        var entries = new List<HolidayEntry>();
        var coverage = new List<HolidayFetchScope>();
        var states = new List<HolidaySourceState>();
        foreach (var policy in root.GetProperty("policies").EnumerateArray())
        {
            Require(policy.ValueKind == JsonValueKind.Object);
            var policyCountry = Text(policy, "country"); var kind = Text(policy, "art");
            Require(Regex.IsMatch(policyCountry, "^[A-Z]{2}$") && kind is ("public-holiday" or "school-holiday") &&
                policy.TryGetProperty("sources", out var ids) && ids.ValueKind == JsonValueKind.Array &&
                ids.EnumerateArray().All(value => value.ValueKind == JsonValueKind.String &&
                    Regex.IsMatch(value.GetString() ?? "", "^[A-Za-z0-9._:-]{1,128}$") && sources.TryGetProperty(value.GetString()!, out _)));
            Require(policyKeys.Add((policyCountry, kind)));
            if (policyCountry != country) continue;
            // A regional policy owns only its explicit school regions and
            // the ambiguous national selection, independently of year/status.
            var regional = policy.TryGetProperty("managedRegions", out var owned);
            var ownedCodes = new HashSet<string>(StringComparer.Ordinal);
            if (regional)
            {
                Require(kind == "school-holiday" && owned.ValueKind == JsonValueKind.Array &&
                    owned.GetArrayLength() > 0 && owned.EnumerateArray().All(value =>
                        value.ValueKind == JsonValueKind.String &&
                        Regex.IsMatch(value.GetString() ?? "", "^" + Regex.Escape(country) + "-[A-Z0-9-]{1,60}$") &&
                        ownedCodes.Add(value.GetString()!)));
                foreach (var id in policy.GetProperty("sources").EnumerateArray())
                {
                    var profile = sources.GetProperty(id.GetString()!);
                    Require(profile.ValueKind == JsonValueKind.Object &&
                        profile.TryGetProperty("requiresRegion", out var required) && required.ValueKind == JsonValueKind.True &&
                        profile.TryGetProperty("regions", out var profileRegions) && profileRegions.ValueKind == JsonValueKind.Array &&
                        profileRegions.GetArrayLength() > 0 && profileRegions.EnumerateArray().All(value =>
                            value.ValueKind == JsonValueKind.String && ownedCodes.Contains(value.GetString()!)));
                }
                regionalKinds.Add(kind);
                foreach (var code in ownedCodes) managedScopes.Add((kind, code));
                managedScopes.Add((kind, ""));
            }
            else managed.Add(kind);
            if (kind == "school-holiday" && !includeSchool) continue;
            foreach (var target in targets.Where(target => !regional || target.Code.Length == 0 || ownedCodes.Contains(target.Code)))
            foreach (var year in years)
            {
                JsonElement? chosen = null;
                string chosenId = "";
                foreach (var id in policy.GetProperty("sources").EnumerateArray())
                {
                    var candidate = sources.GetProperty(id.GetString()!);
                    Require(candidate.ValueKind == JsonValueKind.Object);
                    Require(Text(candidate, "provider") == "official-catalog" && Text(candidate, "country") == country &&
                        Text(candidate, "art") == kind && Text(candidate, "status") is ("verified" or "blocked" or "unverified" or "retired") &&
                        Regex.IsMatch(Text(candidate, "revision"), "^[0-9a-f]{64}$") &&
                        Regex.IsMatch(Text(candidate, "scope"), "^[A-Za-z0-9._:-]{1,128}$") &&
                        candidate.TryGetProperty("requiresRegion", out var requiresRegion) && requiresRegion.ValueKind is JsonValueKind.True or JsonValueKind.False);
                    Require(candidate.TryGetProperty("regions", out var regionCodes) && regionCodes.ValueKind == JsonValueKind.Array &&
                        regionCodes.EnumerateArray().All(value => value.ValueKind == JsonValueKind.String &&
                            Regex.IsMatch(value.GetString() ?? "", "^" + Regex.Escape(country) + "-[A-Z0-9-]{1,60}$")));
                    Require(candidate.TryGetProperty("years", out var sourceYears) && sourceYears.ValueKind == JsonValueKind.Array &&
                        sourceYears.EnumerateArray().All(value => value.ValueKind == JsonValueKind.Number &&
                            value.TryGetInt32(out var sourceYear) && sourceYear is >= 1900 and <= 2200));
                    if (Text(candidate, "status") != "verified" || !sourceYears.EnumerateArray().Any(value => value.GetInt32() == year) ||
                        target.Code.Length > 0 && !regionCodes.EnumerateArray().Any(value => value.GetString() == target.Code) ||
                        target.Code.Length == 0 && candidate.GetProperty("requiresRegion").GetBoolean()) continue;
                    chosen = candidate; chosenId = id.GetString()!; break;
                }
                if (chosen is not { } selected)
                {
                    states.Add(new HolidaySourceState(country, target.Code, kind, year, "", "", "unavailable", ""));
                    continue;
                }
                Require(selected.TryGetProperty("calendar", out var calendar) && calendar.ValueKind == JsonValueKind.Object);
                var source = new SourceContext(chosenId, Text(selected, "revision"), Text(selected, "scope"),
                    selected.GetProperty("requiresRegion").GetBoolean());
                Require(TryFetch(country, [target], [year], includeSchool, language, translate, out var rows, out var scopes,
                    calendarData: calendar, sourceRegions: selected.GetProperty("regions").EnumerateArray().Select(value => value.GetString()!).ToArray(),
                    onlyKind: kind, source: source));
                entries.AddRange(rows); coverage.AddRange(scopes);
                states.Add(new HolidaySourceState(country, target.Code, kind, year, source.Id, source.Revision,
                    rows.Count > 0 ? "verified" : "unavailable", source.Scope));
            }
        }
        return new RoutedResult(managed, entries, coverage, states, publicAliases, managedScopes, regionalKinds);
    }

    private static string Text(JsonElement value, string key) => value.TryGetProperty(key, out var node) &&
        node.ValueKind == JsonValueKind.String ? node.GetString() ?? "" : "";
}
