// Compile with the actual HolidayService.kt, OfficialHolidayCatalogData.kt and
// existing transport-only tests/holiday-groups-live/Doubles.kt, org.json and ThreeTenBP.
package io.gitlab.maik3531.magnolietabletbeta

private fun fetch(country: String, years: List<Int>, region: String = "", language: String = "EN"): HolidayService.Result {
    val regions = if (region.isEmpty()) emptyList() else listOf(HolidayService.Region(region, region))
    return HolidayService().fetch(HolidayService.Query(country, regions, years, true, language = language))
}

fun main() {
    val china = fetch("CN", listOf(2026, 2027))
    check(china.entries.size == 14 && china.coverage.size == 2) { "CN periods/coverage" }
    for (day in listOf("2026-01-04", "2026-02-14", "2026-02-28", "2026-05-09", "2026-09-20", "2026-10-10",
                       "2027-01-31", "2027-02-14", "2027-05-08", "2027-09-26", "2027-10-09")) {
        check(china.entries.none { it.start <= day && day <= it.end }) { "CN workday became holiday: $day" }
    }
    val japan = fetch("JP", listOf(2026, 2027), language = "ja-JP")
    check(japan.entries.size == 35 && japan.entries.any { it.start == "2026-09-22" && it.name == "国民の休日" }) { "JP citizens holiday" }
    check(japan.entries.any { it.start == "2027-03-22" && it.name == "振替休日" }) { "JP substitute holiday" }
    val jpFuture = fetch("JP", listOf(2028))
    check(jpFuture.entries.isEmpty() && jpFuture.coverage.isEmpty()) { "JP unpublished 2028" }
    val india = fetch("IN", listOf(2026), "IN-CG-DL")
    check(india.entries.size == 19 && india.coverage.size == 1) { "IN count/coverage" }
    for (day in listOf("2026-04-14", "2026-05-28", "2026-09-11")) {
        check(india.entries.any { it.start == day && it.providerType == "Public" }) { "IN missing amendment: $day" }
    }
    check(india.entries.none { it.start in setOf("2026-05-27", "2026-01-01") }) { "IN stale/restricted date" }
    check(fetch("IN", listOf(2026)).coverage.isEmpty()) { "IN nationwide scope overclaim" }
    val inFuture = fetch("IN", listOf(2027), "IN-CG-DL")
    check(inFuture.coverage.isEmpty() && inFuture.entries.count { it.providerType == "Public" } == 13 &&
          inFuture.entries.count { it.providerType == "Observance" } == 4) { "IN provisional moon dates" }
    check(inFuture.entries.count { it.start == "2027-08-15" } == 2 && inFuture.entries.none { it.start == "2027-08-16" }) { "IN coincidence/substitute rule" }
    check(inFuture.entries.all { !it.nationwide && it.regions == listOf("IN-CG-DL") }) { "IN employment scope lost" }
    val ukraine = fetch("UA", listOf(2026, 2027), language = "uk-UA")
    check(ukraine.entries.size == 22 && ukraine.coverage.isEmpty() && ukraine.entries.all { it.providerType == "Observance" }) { "UA free-day/coverage overclaim" }
    check(ukraine.entries.all { "29 січня 2027" in it.comment }) { "UA time-bounded notice lost" }
    println("PASS: actual Android adapter CN/JP/IN/UA source and status regressions")
}
