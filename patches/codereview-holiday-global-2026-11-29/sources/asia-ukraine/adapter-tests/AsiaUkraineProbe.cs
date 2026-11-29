// Compile with the actual OpenHolidayData.cs, OfficialHolidayCatalog.cs and
// OfficialHolidayCatalogData.Generated.cs. No alternate catalog/parser is used.
namespace MagnolieOrganizer.Windows;

internal static class AsiaUkraineProbe
{
    private static void Require(bool value, string message)
    {
        if (!value) throw new InvalidOperationException(message);
    }
    private static (IReadOnlyList<HolidayEntry> Rows, IReadOnlyList<HolidayFetchScope> Coverage) Fetch(
        string country, int[] years, string region = "", string language = "EN")
    {
        Require(OfficialHolidayCatalog.TryFetch(country, new[] { (region, region) }, years, true,
            language, text => text, out var entries, out var coverage), country + " not in actual catalog");
        return (entries, coverage);
    }
    public static void Main()
    {
        var china = Fetch("CN", [2026, 2027]);
        Require(china.Rows.Count == 14 && china.Coverage.Count == 2, "CN published periods/coverage");
        foreach (var day in new[] { "2026-01-04", "2026-02-14", "2026-02-28", "2026-05-09", "2026-09-20", "2026-10-10",
                                   "2027-01-31", "2027-02-14", "2027-05-08", "2027-09-26", "2027-10-09" })
            Require(!china.Rows.Any(row => string.CompareOrdinal(row.von, day) <= 0 && string.CompareOrdinal(day, row.bis) <= 0), "CN workday became holiday: " + day);
        var japan = Fetch("JP", [2026, 2027], language: "ja-JP");
        Require(japan.Rows.Count == 35 && japan.Rows.Any(row => row.von == "2026-09-22" && row.name == "国民の休日") &&
            japan.Rows.Any(row => row.von == "2027-03-22" && row.name == "振替休日"), "JP extra published days/localization");
        var jpFuture = Fetch("JP", [2028]);
        Require(jpFuture.Rows.Count == 0 && jpFuture.Coverage.Count == 0, "JP unpublished 2028 extrapolated");
        var india = Fetch("IN", [2026], "IN-CG-DL");
        Require(india.Rows.Count == 19 && india.Coverage.Count == 1, "IN 2026 scope/count");
        foreach (var day in new[] { "2026-04-14", "2026-05-28", "2026-09-11" })
            Require(india.Rows.Any(row => row.von == day && row.providerType == "Public"), "IN official amendment missing: " + day);
        Require(!india.Rows.Any(row => row.von is "2026-05-27" or "2026-01-01"), "IN stale or restricted date");
        Require(Fetch("IN", [2026]).Coverage.Count == 0, "IN nationwide entitlement overclaim");
        var inFuture = Fetch("IN", [2027], "IN-CG-DL");
        Require(inFuture.Coverage.Count == 0 && inFuture.Rows.Count(row => row.providerType == "Public") == 13 &&
            inFuture.Rows.Count(row => row.providerType == "Observance") == 4, "IN provisional moon dates/coverage");
        Require(inFuture.Rows.Count(row => row.von == "2027-08-15") == 2 && !inFuture.Rows.Any(row => row.von == "2027-08-16"), "IN overlapping dates/substitute rule");
        Require(inFuture.Rows.All(row => !row.nationwide && row.regions.SequenceEqual(new[] { "IN-CG-DL" })), "IN scope lost");
        var ukraine = Fetch("UA", [2026, 2027], language: "uk-UA");
        Require(ukraine.Rows.Count == 22 && ukraine.Coverage.Count == 0 && ukraine.Rows.All(row => row.providerType == "Observance"), "UA automatic free-day/coverage overclaim");
        Require(ukraine.Rows.All(row => row.comment.Contains("29 січня 2027")), "UA bounded status notice lost");
        Console.WriteLine("PASS: actual Windows adapter CN/JP/IN/UA source and status regressions");
    }
}
