package io.gitlab.maik3531.magnolietabletbeta

import java.io.File
import java.security.MessageDigest
import org.json.JSONArray
import org.json.JSONObject

// #860: compare each annual response separately, including periods crossing New Year.
private data class FranceRow(
    val kind: String, val start: String, val end: String, val name: String,
    val type: String, val scope: String, val nationwide: Boolean,
    val subdivisions: List<String>, val selected: List<String>, val periodId: String
)

private fun rawRow(row: JSONObject, kind: String, region: String): FranceRow {
    val names = row.getJSONArray("name")
    val french = (0 until names.length()).map { names.getJSONObject(it) }
        .single { it.getString("language") == "FR" }.getString("text").trim()
    val subdivisions = if (row.has("subdivisions")) row.getJSONArray("subdivisions") else JSONArray()
    val codes = (0 until subdivisions.length()).map { subdivisions.getJSONObject(it).getString("code") }
    val type = row.getString("type")
    val scope = row.getString("temporalScope")
    val period = if (kind == "school-holiday" && type == "School" && scope == "FullDay") {
        row.getString("id").also { check(it.isNotBlank()) }
    } else ""
    return FranceRow(kind, row.getString("startDate"), row.getString("endDate"), french,
        type, scope, row.getBoolean("nationwide"), codes.distinct().sorted(), listOf(region), period)
}

private fun sha256(bytes: ByteArray): String = MessageDigest.getInstance("SHA-256").digest(bytes)
    .joinToString("") { (it.toInt() and 255).toString(16).padStart(2, '0') }

fun main(args: Array<String>) {
    require(args.size == 1) { "Usage: FranceKt <response-directory>" }
    val dir = File(args.single())
    require(dir.isDirectory) { "Expected a response directory" }
    val manifest = JSONObject(File(dir, "manifest.json").readText(Charsets.UTF_8))
    val departments = setOf("FR-GE-BR", "FR-GE-HR", "FR-GE-MO")
    val regions = departments + listOf("FR-ZA", "FR-ZB", "FR-ZC", "FR-MQ", "FR-YT", "FR-SP", "FR-RU")
    val pairs = regions.flatMap { region -> (2025..2027).map { year -> region to year } }
    val keys = pairs.flatMap { (region, year) ->
        val school = "School-$region-$year"
        if (region in departments) listOf(school, "Public-$region-$year") else listOf(school)
    }.toSet()
    val listed = manifest.keys().asSequence().toSet()
    check(listed == keys) { "Manifest: missing=${keys - listed}, unexpected=${listed - keys}" }

    val consumed = mutableSetOf<String>()
    var controls = 0
    var matched = 0
    for ((region, year) in pairs) {
        val label = "$region-$year"
        val responses = mutableMapOf<String, ByteArray>()
        val expected = mutableListOf<FranceRow>()
        val emptyKinds = mutableSetOf<String>()
        for ((endpoint, kind) in listOf("Public" to "public-holiday", "School" to "school-holiday")) {
            val key = "$endpoint-$label"
            val url = "https://openholidaysapi.org/${endpoint}Holidays?countryIsoCode=FR&languageIsoCode=FR" +
                "&validFrom=$year-01-01&validTo=$year-12-31&subdivisionCode=$region"
            if (key !in listed) {
                check(endpoint == "Public" && region !in departments) { "Missing response: $key" }
                responses[url] = "[]".toByteArray(Charsets.UTF_8)
                emptyKinds.add(kind)
                controls++
                continue
            }
            val info = manifest.getJSONArray(key)
            check(info.length() == 3 && info.getString(0) == url) { "$key: unexpected manifest URL or shape" }
            val bytes = File(dir, "$key.json").readBytes()
            check(sha256(bytes) == info.getString(2)) { "$key: SHA-256 mismatch" }
            val rows = JSONArray(String(bytes, Charsets.UTF_8))
            check(rows.length() == info.getInt(1)) { "$key: unexpected row count" }
            if (rows.length() == 0) emptyKinds.add(kind)
            for (i in 0 until rows.length()) expected.add(rawRow(rows.getJSONObject(i), kind, region))
            responses[url] = bytes
        }

        val transport = BoundedHttpTransport { request, _ ->
            val url = request.uri.toASCIIString()
            val bytes = responses.remove(url) ?: throw AssertionError("$label: unexpected or repeated request: $url")
            Response(200, bytes)
        }
        val query = HolidayService.Query(country = "FR", language = "FR", years = listOf(year),
            regions = listOf(HolidayService.Region(region, region)), includeSchool = true)
        val result = HolidayService(transport).fetch(query)
        check(responses.isEmpty()) { "$label: missing requests: ${responses.keys}" }
        check(result.years == listOf(year)) { "$label: wrong year selection" }
        // A nonempty answer need not establish replacement coverage; an empty one never does.
        check(result.coverage.none { it.kind in emptyKinds }) { "$label: coverage from an empty response" }
        for (entry in result.entries) {
            check(entry.country == "FR") { "$label: unexpected country ${entry.country}" }
            val actual = FranceRow(entry.kind, entry.start, entry.end, entry.name, entry.providerType,
                entry.temporalScope, entry.nationwide, entry.regions.sorted(), entry.selectedRegions, entry.holidayPeriodId)
            check(expected.remove(actual)) { "$label: unexpected or repeated entry: $actual" }
            matched++
        }
        check(expected.isEmpty()) { "$label: ${expected.size} missing entries, first: ${expected.first()}" }
        for (endpoint in listOf("Public", "School")) {
            val key = "$endpoint-$label"
            if (key in listed) check(consumed.add(key)) { "Repeated response: $key" }
        }
    }
    check(consumed == listed && consumed.size == 39 && matched == 266 && controls == 21) {
        "Unexpected totals: responses=${consumed.size}, rows=$matched, controls=$controls"
    }
    println("FR: ${pairs.size} queries, ${consumed.size} original responses, $matched matched rows, $controls empty Public controls")
}
