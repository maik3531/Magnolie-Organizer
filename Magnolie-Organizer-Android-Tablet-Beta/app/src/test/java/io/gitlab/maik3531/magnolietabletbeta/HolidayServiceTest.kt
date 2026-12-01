package io.gitlab.maik3531.magnolietabletbeta

import java.util.concurrent.CancellationException
import java.io.File
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

class HolidayServiceTest {
    private fun sourceRouting(edit: (JSONObject) -> Unit = {}): String =
        JSONObject(OfficialHolidayCatalogData.routingJson).also(edit).toString()
    private fun polishQuery(region: String = "PL-MZ", year: Int = 2026, language: String = "EN") =
        HolidayService.Query("PL", if (region.isEmpty()) emptyList() else listOf(HolidayService.Region(region, region)),
            listOf(year), true, language = language)
    private fun czechQuery(region: String = "CZ-PR-1-5", year: Int = 2027, school: Boolean = true) =
        HolidayService.Query("CZ", if (region.isEmpty()) emptyList() else listOf(HolidayService.Region(region, region)),
            listOf(year), school)

    @Test fun czechPragueGroupsAndDistrictKeepOfficialSpringDatesAndPublicQueryScopes() {
        val expected = listOf(
            Triple("CZ-PR-1-5", 2027, "2027-02-22|2027-02-28"), Triple("CZ-PR-1-5", 2028, "2028-03-06|2028-03-12"),
            Triple("CZ-PR-6-10", 2027, "2027-03-01|2027-03-07"), Triple("CZ-PR-6-10", 2028, "2028-03-13|2028-03-19"),
            Triple("CZ-ST-BN", 2027, "2027-02-15|2027-02-21"), Triple("CZ-ST-BN", 2028, "2028-02-28|2028-03-05"))
        for ((region, year, interval) in expected) {
            val publicRegion = if (region.startsWith("CZ-PR-")) "CZ-PR" else region
            val transport = Transport { request, _ ->
                assertEquals("/PublicHolidays", request.uri.path)
                assertEquals(publicRegion, fields(request)["subdivisionCode"])
                response(row("$year-01-01").put("subdivisions", JSONArray().put(JSONObject().put("code", publicRegion))))
            }
            val result = HolidayService(transport).fetch(czechQuery(region, year))
            val school = result.entries.filter { it.kind == "school-holiday" }
            assertEquals(if (year == 2027) 8 else 5, school.size)
            val spring = school.single { it.sourceRecordId.startsWith("spring-") }
            assertEquals(interval, "${spring.start}|${spring.end}")
            assertTrue(school.all { it.sourceId == "cz-msmt-general" && it.sourceScope == "general-school-calendar" &&
                it.regions == listOf(region) && it.selectedRegions == listOf(region) && !it.nationwide })
            assertFalse(school.any { it.start <= "2027-10-28" && it.end >= "2027-10-28" })
            assertEquals(1, transport.requests.size)
            assertEquals(1, result.coverage.size)
            assertEquals(region, result.coverage.single().region)
            assertEquals("public-holiday", result.coverage.single().kind)
            val publicRow = result.entries.single { it.kind == "public-holiday" }
            assertEquals(listOf(region), publicRow.selectedRegions); assertEquals(listOf(publicRegion), publicRow.regions)
            assertEquals(region, result.sources.single().region)
        }
    }

    @Test fun czechMissingRegionAndUnpublishedYearsNeverFallBackToSchoolHttp() {
        for ((region, year) in listOf("" to 2027, "CZ-PR-1-5" to 2025, "CZ-PR-6-10" to 2029)) {
            val transport = Transport { request, _ -> assertEquals("/PublicHolidays", request.uri.path); response() }
            val result = HolidayService(transport).fetch(czechQuery(region, year))
            assertTrue(result.entries.isEmpty() && result.coverage.isEmpty())
            assertEquals(listOf("unavailable"), result.sources.map { it.status })
            assertEquals(1, transport.requests.size)
        }
        val result = HolidayService(Transport { _, _ -> response() }).fetch(czechQuery("CZ-ST-BN", 2026))
        assertEquals(2, result.entries.size); assertTrue(result.entries.all { it.start >= "2026-09-01" })
        assertTrue(result.coverage.isEmpty())
    }

    @Test fun czechPublicAliasesRemainActiveAfterSchoolOptOut() {
        val transport = Transport { request, _ ->
            assertEquals("/PublicHolidays", request.uri.path); assertEquals("CZ-PR", fields(request)["subdivisionCode"])
            response(row("2027-01-01").put("subdivisions", JSONArray().put(JSONObject().put("code", "CZ-PR"))))
        }
        val result = HolidayService(transport).fetch(czechQuery("CZ-PR-6-10", school = false))
        assertEquals(1, result.entries.size); assertEquals(1, transport.requests.size); assertTrue(result.sources.isEmpty())
        assertEquals(listOf("CZ-PR-6-10"), result.entries.single().selectedRegions)
        assertEquals(listOf("CZ-PR"), result.entries.single().regions)
        assertEquals("CZ-PR-6-10", result.coverage.single().region)
    }

    @Test fun czechUnknownRegionsFailBeforeHttpAndPublicFailureKeepsReviewedSchool() {
        val transport = Transport { _, _ -> BoundedHttpResponse(503) }
        for (region in listOf("CZ-PR", "CZ-PR-UNKNOWN", "CZ-ST", "DE-SN"))
            expect("holiday_invalid_query") { HolidayService(transport).fetch(czechQuery(region)) }
        assertTrue(transport.requests.isEmpty())
        val result = HolidayService(transport).fetch(czechQuery())
        assertEquals(8, result.entries.size); assertTrue(result.entries.all { it.sourceId == "cz-msmt-general" })
        assertTrue(result.coverage.isEmpty()); assertEquals(setOf("failed", "verified"), result.sources.map { it.status }.toSet())
        assertTrue(result.sources.all { it.region == "CZ-PR-1-5" })
    }

    @Test fun malformedPublicAliasMetadataFailsBeforeHttp() {
        val malformed: List<Any> = listOf(JSONObject.NULL, JSONArray(), JSONObject().put("CZ", JSONArray()),
            JSONObject().put("CZ", JSONObject().put("CZ-PR-1-5", 7)),
            JSONObject().put("CZ", JSONObject().put("CZ-PR-1-5", "DE-SN")),
            JSONObject().put("CZ", JSONObject().put("CZ-PR-1-5", "CZ-PR-1-5")),
            JSONObject().put("CZ", JSONObject().put("CZ-PR-1-5", "CZ-PR-6-10").put("CZ-PR-6-10", "CZ-PR")))
        for (aliases in malformed) {
            val transport = Transport { _, _ -> response() }
            val json = sourceRouting { it.put("publicRegionAliases", aliases) }
            expect("holiday_invalid_response") { HolidayService(transport, routingJson = json).fetch(czechQuery()) }
            assertTrue(transport.requests.isEmpty())
        }
    }

    @Test fun mixedPolishSourcesKeepExactRegionsProvenanceAndIndependentCoverage() {
        val transport = Transport { request, _ ->
            assertEquals("openholidaysapi.org", request.uri.host); assertEquals("/PublicHolidays", request.uri.path)
            response(row(start = "2027-01-01", name = "Public fixture").put("nationwide", true).put("subdivisions", JSONArray()))
        }
        val query = HolidayService.Query("PL", listOf(HolidayService.Region("PL-LB", "Lubelskie"),
            HolidayService.Region("PL-LU", "Lubuskie")), listOf(2027), true, requestId = "mixed-source-fixture")
        val result = HolidayService(transport).fetch(query)
        assertEquals(listOf("/PublicHolidays", "/PublicHolidays"), transport.requests.map { it.uri.path })
        val school = result.entries.filter { it.kind == "school-holiday" }
        assertFalse(school.isEmpty())
        assertTrue(school.all { it.sourceId == "pl-men-general" && it.sourceRevision.length == 64 &&
            it.sourceRecordId.isNotEmpty() && it.sourceScope == "general-public-school" && !it.nationwide &&
            it.selectedRegions.size == 1 && it.regions == it.selectedRegions && it.selectedRegions.single() in setOf("PL-LB", "PL-LU") })
        assertEquals(setOf("PL-LB", "PL-LU"), school.flatMap { it.selectedRegions }.toSet())
        assertTrue(school.any { it.selectedRegions == listOf("PL-LB") && it.start == "2027-02-01" && it.end == "2027-02-14" })
        assertTrue(school.any { it.selectedRegions == listOf("PL-LU") && it.start == "2027-02-15" && it.end == "2027-02-28" })
        assertTrue(school.all { it.organizerValue().getString("sourceRecordId") == it.sourceRecordId })
        assertTrue(result.entries.filter { it.kind == "public-holiday" }.all { it.sourceId.isEmpty() && !it.organizerValue().has("sourceId") })
        assertEquals(2, result.coverage.size); assertTrue(result.coverage.all { it.kind == "public-holiday" })
        assertEquals(listOf("PL-LB", "PL-LU"), result.sources.map { it.region })
        assertTrue(result.sources.all { it.kind == "school-holiday" && it.year == 2027 && it.status == "verified" &&
            it.sourceId == "pl-men-general" && it.scope == "general-public-school" })
        val callback = result.callbackValue()
        assertEquals("mixed-source-fixture", callback.getString("requestId"))
        assertEquals(2, callback.getJSONArray("quellen").length())
        assertEquals("school-holiday", callback.getJSONArray("quellen").getJSONObject(0).getString("art"))
        assertTrue((0 until callback.getJSONArray("feiertage").length()).map { callback.getJSONArray("feiertage").getJSONObject(it) }
            .filter { it.getString("art") == "school-holiday" }.all { it.getString("sourceId") == "pl-men-general" })
    }

    @Test fun everyVerifiedPolishRegionUsesOfficialWinterDatesWithoutSchoolHttp() {
        val regions = JSONObject(OfficialHolidayCatalogData.routingJson).getJSONObject("sources")
            .getJSONObject("pl-men-general").getJSONArray("regions")
        assertEquals(16, regions.length())
        val first = setOf("PL-MZ", "PL-PK", "PL-PM", "PL-SL", "PL-WN")
        val second = setOf("PL-DS", "PL-KP", "PL-LD", "PL-MA", "PL-OP", "PL-ZP")
        for (index in 0 until regions.length()) {
            val region = regions.getString(index)
            val transport = Transport { request, _ -> assertEquals("/PublicHolidays", request.uri.path); response() }
            val result = HolidayService(transport).fetch(polishQuery(region))
            val winter = result.entries.single { it.sourceRecordId.startsWith("winter-2026-") }
            val expected = when (region) {
                in first -> "2026-01-19|2026-02-01"
                in second -> "2026-02-02|2026-02-15"
                else -> "2026-02-16|2026-03-01"
            }
            assertEquals(region, expected, "${winter.start}|${winter.end}")
            assertTrue(result.entries.all { it.selectedRegions == listOf(region) && it.regions == listOf(region) && !it.nationwide })
            assertTrue(result.coverage.isEmpty()); assertEquals(listOf("verified"), result.sources.map { it.status })
            assertEquals(1, transport.requests.size)
        }
    }

    @Test fun missingRegionForeignSubregionAndUnpublishedYearNeverFallBackToSchoolHttp() {
        for ((region, year) in listOf("" to 2026, "PL-MZ" to 2029)) {
            val transport = Transport { request, _ -> assertEquals("/PublicHolidays", request.uri.path); response() }
            val result = HolidayService(transport).fetch(polishQuery(region, year))
            assertTrue(result.entries.isEmpty() && result.coverage.isEmpty())
            assertEquals(listOf("unavailable"), result.sources.map { it.status })
            assertEquals(region, result.sources.single().region); assertEquals(year, result.sources.single().year)
            assertEquals(1, transport.requests.size)
        }
        for (region in listOf("DE-BY", "PL-MZ-UNREVIEWED")) expect("holiday_invalid_query") { polishQuery(region) }
    }

    @Test fun blockedSourceAndOrderedVerifiedAlternativeAreSelectedPerKind() {
        for (fallback in listOf(false, true)) {
            val json = sourceRouting { root ->
                val sources = root.getJSONObject("sources")
                val original = sources.getJSONObject("pl-men-general")
                if (fallback) sources.put("verified-alternative", JSONObject(original.toString()).put("revision", "b".repeat(64)))
                original.put("status", "blocked")
                root.put("policies", JSONArray().put(JSONObject().put("country", "PL").put("art", "school-holiday")
                    .put("sources", JSONArray(if (fallback) listOf("pl-men-general", "verified-alternative") else listOf("pl-men-general")))))
            }
            val transport = Transport { request, _ -> assertEquals("/PublicHolidays", request.uri.path); response() }
            val result = HolidayService(transport, routingJson = json).fetch(polishQuery(year = 2028))
            assertEquals(listOf(if (fallback) "verified" else "unavailable"), result.sources.map { it.status })
            assertEquals(!fallback, result.entries.isEmpty()); assertTrue(result.coverage.isEmpty())
            if (fallback) assertTrue(result.entries.all { it.sourceId == "verified-alternative" && it.sourceRevision == "b".repeat(64) })
            assertEquals(1, transport.requests.size)
        }
    }

    @Test fun failedPublicPartKeepsVerifiedSchoolDatesAndRollsBackItsOwnRows() {
        for (fixture in listOf(BoundedHttpResponse(503), BoundedHttpResponse(200, body = "not-json".toByteArray()),
            response(row(start = "2026-01-01", name = "Partial fixture").put("nationwide", true), JSONObject().put("startDate", "invalid")))) {
            val transport = Transport { request, _ -> assertEquals("/PublicHolidays", request.uri.path); fixture }
            val result = HolidayService(transport).fetch(polishQuery())
            assertFalse(result.entries.isEmpty())
            assertTrue(result.entries.all { it.kind == "school-holiday" && it.sourceId == "pl-men-general" })
            assertTrue(result.coverage.isEmpty()); assertEquals(listOf("failed", "verified"), result.sources.map { it.status })
            assertEquals("openholidays", result.sources.first().sourceId); assertEquals("", result.sources.first().sourceRevision)
            assertEquals(1, transport.requests.size)
        }
        val disconnected = Transport { _, _ -> throw java.io.IOException("offline fixture") }
        val result = HolidayService(disconnected).fetch(polishQuery())
        assertFalse(result.entries.isEmpty()); assertEquals(listOf("failed", "verified"), result.sources.map { it.status })
    }

    @Test fun failedSecondPublicRegionDoesNotMutateEarlierSuccessfulScope() {
        val transport = Transport { request, _ ->
            val first = row(start = "2026-01-01", name = "Public fixture").put("nationwide", true).put("subdivisions", JSONArray())
            if (fields(request)["subdivisionCode"] == "PL-LB") response(first) else response(first, JSONObject().put("startDate", "invalid"))
        }
        val result = HolidayService(transport).fetch(HolidayService.Query("PL", listOf(
            HolidayService.Region("PL-LB", "Lubelskie"), HolidayService.Region("PL-LU", "Lubuskie")), listOf(2026), true))
        assertEquals(listOf(listOf("PL-LB")), result.entries.filter { it.kind == "public-holiday" }.map { it.selectedRegions })
        assertEquals(listOf("PL-LB"), result.coverage.map { it.region })
        assertEquals(listOf("PL-LU"), result.sources.filter { it.status == "failed" }.map { it.region })
        assertEquals(setOf("PL-LB", "PL-LU"), result.entries.filter { it.kind == "school-holiday" }.flatMap { it.selectedRegions }.toSet())
    }

    @Test fun mixedSourcesDoNotSwallowCancellationTimeoutOrResourceLimits() {
        for ((error, code) in listOf(DavException("timeout") to "holiday_timeout",
            DavException("response_too_large") to "holiday_response_too_large", java.net.SocketTimeoutException() to "holiday_timeout")) {
            expect(code) { HolidayService(Transport { _, _ -> throw error }).fetch(polishQuery()) }
        }
        try {
            HolidayService(Transport { _, _ -> throw CancellationException() }).fetch(polishQuery())
            fail("Cancellation must remain fatal")
        } catch (_: CancellationException) {}
        expect("holiday_response_too_large") {
            HolidayService(Transport { _, _ -> BoundedHttpResponse(200, body = ByteArray(2 * 1024 * 1024 + 1)) }).fetch(polishQuery())
        }
        var now = 0L
        expect("holiday_timeout") {
            HolidayService(Transport { _, _ -> now = 91_000_000_000L; response() }) { now }.fetch(polishQuery())
        }
    }

    @Test fun failedOnlineRequestWithoutVerifiedRowsRemainsAnOperationFailure() {
        expect("holiday_http_error") { HolidayService(Transport { _, _ -> BoundedHttpResponse(503) }).fetch(polishQuery(year = 2029)) }
        val json = sourceRouting { it.getJSONObject("sources").getJSONObject("pl-men-general")
            .getJSONObject("calendar").put("entries", JSONArray()) }
        val empty = HolidayService(Transport { _, _ -> response() }, routingJson = json).fetch(polishQuery())
        assertTrue(empty.entries.isEmpty() && empty.coverage.isEmpty())
        assertEquals(listOf("unavailable"), empty.sources.map { it.status })
    }

    @Test fun sourceRecordIdentitySurvivesTranslationAndDistinctRecordsDoNotCollapse() {
        val json = sourceRouting { root ->
            val source = root.getJSONObject("sources").getJSONObject("pl-men-general")
            val calendar = source.getJSONObject("calendar")
            val rows = calendar.getJSONArray("entries")
            val row = (0 until rows.length()).map { rows.getJSONObject(it) }.first {
                it.getString("sourceRecordId") == "winter-2026-group-1"
            }
            row.put("sourceRecordId", "stable-period-a").put("names", JSONObject().put("DE", "Übersetzter Zeitraum").put("EN", "Translated period"))
            val duplicate = JSONObject(row.toString()).put("sourceRecordId", "stable-period-b")
            calendar.put("entries", JSONArray().put(row).put(duplicate))
        }
        for (language in listOf("DE", "EN")) {
            val result = HolidayService(Transport { _, _ -> response() }, routingJson = json).fetch(polishQuery(language = language))
            assertEquals(2, result.entries.size)
            assertEquals(setOf("stable-period-a", "stable-period-b"), result.entries.map { it.sourceRecordId }.toSet())
            assertEquals(setOf(if (language == "DE") "Übersetzter Zeitraum" else "Translated period"), result.entries.map { it.name }.toSet())
        }
        val changed = JSONObject(json)
        val source = changed.getJSONObject("sources").getJSONObject("pl-men-general").put("revision", "c".repeat(64))
        val rows = source.getJSONObject("calendar").getJSONArray("entries")
        for (index in 0 until rows.length()) rows.getJSONObject(index).put("von", "2026-11-01").put("bis", "2026-11-02")
        val updated = HolidayService(Transport { _, _ -> response() }, routingJson = changed.toString()).fetch(polishQuery())
        assertEquals(setOf("stable-period-a", "stable-period-b"), updated.entries.map { it.sourceRecordId }.toSet())
        assertTrue(updated.entries.all { it.start == "2026-11-01" && it.end == "2026-11-02" && it.sourceRevision == "c".repeat(64) })
    }

    @Test fun corruptVerifiedSourceFailsClosedAndLegacyPolishGuardRemains() {
        val json = sourceRouting { it.getJSONObject("sources").getJSONObject("pl-men-general").remove("calendar") }
        val transport = Transport { request, _ -> assertEquals("/PublicHolidays", request.uri.path); response() }
        expect("holiday_invalid_response") { HolidayService(transport, routingJson = json).fetch(polishQuery()) }
        val result = HolidayService(transport, routingJson = """{"schemaVersion":1,"sources":{},"policies":[]}""").fetch(polishQuery())
        assertTrue(result.entries.isEmpty() && result.coverage.isEmpty() && result.sources.isEmpty())
        assertTrue(transport.requests.all { it.uri.path == "/PublicHolidays" })
    }

    @Test fun globalCatalogEveryCountryAndRegionPreservesScopeAndCertifiedYears() {
        val profiles = JSONObject(OfficialHolidayCatalogData.json).getJSONObject("countries")
        assertEquals(36, profiles.length())
        for ((country, areas) in OfficialHolidayCatalogData.regions) {
            val transport = offlineTransport()
            val service = HolidayService(transport)
            for (area in listOf("") + areas.sorted()) {
                val query = HolidayService.Query(country, if (area.isEmpty()) emptyList() else listOf(HolidayService.Region(area, area)),
                    listOf(2026, 2027, 2028), true)
                val result = service.fetch(query)
                assertFalse(country + area, result.entries.isEmpty())
                assertTrue(country + area, result.entries.all { it.country == country &&
                    (it.nationwide || area.isEmpty() || area in it.regions) && it.nationwide == it.regions.isEmpty() })
                val expected = mutableSetOf<String>()
                for (prefix in listOf("public", "school")) {
                    val years = profiles.getJSONObject(country).getJSONObject(prefix + "Coverage").optJSONArray(area) ?: JSONArray()
                    for (index in 0 until years.length()) {
                        val year = years.getInt(index)
                        if (year in 2026..2028) expected.add("$country|$area|$prefix-holiday|$year-01-01|$year-12-31")
                    }
                }
                assertEquals(country + area, expected, result.coverage.map { "${it.country}|${it.region}|${it.kind}|${it.start}|${it.end}" }.toSet())
            }
            assertTrue(transport.requests.isEmpty())
            if (country in OfficialHolidayCatalogData.exclusiveCountries && areas.size > 1) {
                expect("holiday_invalid_query") { HolidayService.Query(country,
                    areas.sorted().take(2).map { HolidayService.Region(it, it) }, listOf(2026), true) }
            }
        }
    }

    @Test fun globalPartialDaysAndInformationalStatusNeverBecomeFullDayLeave() {
        val service = HolidayService(offlineTransport())
        val ukraine = service.fetch(HolidayService.Query("UA", years = listOf(2026, 2027), includeSchool = true))
        assertEquals(22, ukraine.entries.size); assertTrue(ukraine.coverage.isEmpty())
        assertTrue(ukraine.entries.all { it.providerType == "Observance" && it.comment.isNotEmpty() })
        val queensland = service.fetch(HolidayService.Query("AU", listOf(HolidayService.Region("AU-QLD", "Queensland")), listOf(2026, 2027), true))
        val evening = queensland.entries.filter { it.temporalScope == "PartDay" }
        assertEquals(2, evening.size); assertTrue(evening.all { "18:00" in it.comment })
        val china = service.fetch(HolidayService.Query("CN", years = listOf(2026, 2027), includeSchool = true))
        assertEquals(14, china.entries.count { it.providerType == "Public" })
        for (day in listOf("2026-01-04", "2026-02-14", "2026-02-28", "2026-05-09", "2026-09-20", "2026-10-10",
            "2027-01-31", "2027-02-14", "2027-05-08", "2027-09-26", "2027-10-09")) {
            assertFalse(day, china.entries.any { it.providerType == "Public" && it.start <= day && day <= it.end })
        }
        val india = service.fetch(HolidayService.Query("IN", listOf(HolidayService.Region("IN-CG-DL", "Central offices")), listOf(2026, 2027), true))
        assertTrue(india.entries.any { it.start == "2026-05-28" && it.providerType == "Public" })
        assertTrue(india.entries.any { it.start == "2026-04-14" && it.providerType == "Public" })
        assertEquals(4, india.entries.count { it.providerType == "Observance" })
        assertFalse(india.coverage.any { it.start.startsWith("2027") })
        val japan = service.fetch(HolidayService.Query("JP", years = listOf(2028), includeSchool = true))
        assertFalse(japan.entries.any { it.kind == "public-holiday" })
        assertTrue(japan.entries.any { it.providerType == "School" && it.regions == listOf("JP-YOKOHAMA-COMPULSORY") })
        assertTrue(japan.coverage.isEmpty())
    }

    @Test fun osloElectionSchoolDayDependsOnSchoolLevel() {
        val service = HolidayService(offlineTransport())
        for ((region, closed) in listOf("NO-OSLO-GR" to true, "NO-OSLO-VGS" to false)) {
            val result = service.fetch(HolidayService.Query("NO", listOf(HolidayService.Region(region, region)), listOf(2027), true))
            assertEquals(closed, result.entries.any { it.kind == "school-holiday" && it.providerType == "School" &&
                it.start <= "2027-09-13" && "2027-09-13" <= it.end })
            assertFalse(result.coverage.any { it.kind == "school-holiday" })
        }
    }

    @Test fun chineseSchoolLevelsKeepDistinctBreaksAndPublicWorkdayStatus() {
        val transport = offlineTransport()
        val service = HolidayService(transport)
        for ((region, periods) in listOf(
            "CN-BJ-COMPULSORY" to listOf("2027-01-18|2027-02-21", "2027-07-06|2027-08-31"),
            "CN-BJ-UPPER" to listOf("2027-01-25|2027-02-21", "2027-07-13|2027-08-31"),
            "CN-SH-SCHOOLS" to listOf("2027-01-23|2027-02-21", "2027-07-01|2027-08-31"))) {
            val result = service.fetch(HolidayService.Query("CN", listOf(HolidayService.Region(region, region)), listOf(2026, 2027), true))
            val school = result.entries.filter { it.providerType == "School" }
            assertEquals(region, periods, school.map { "${it.start}|${it.end}" })
            assertTrue(school.all { !it.nationwide && it.regions == listOf(region) && it.selectedRegions == listOf(region) })
            assertEquals(14, result.entries.count { it.providerType == "Public" })
            assertTrue(school.any { it.start <= "2027-01-31" && "2027-01-31" <= it.end })
            assertFalse(result.entries.any { it.providerType == "Public" && it.start <= "2027-01-31" && "2027-01-31" <= it.end })
            assertFalse(result.coverage.any { it.kind == "school-holiday" })
        }
        assertTrue(transport.requests.isEmpty())
    }

    @Test fun kvsRegionalSchoolCalendarsDoNotInheritCentralOfficeHolidays() {
        val transport = offlineTransport()
        val service = HolidayService(transport)
        for ((region, periods) in listOf(
            "IN-KVS-CHENNAI" to listOf("2026-05-03|2026-06-20", "2026-10-15|2026-10-24", "2026-12-23|2027-01-02"),
            "IN-KVS-ERNAKULAM" to listOf("2026-04-09|2026-05-28", "2026-10-15|2026-10-24", "2026-12-23|2027-01-01"))) {
            val result = service.fetch(HolidayService.Query("IN", listOf(HolidayService.Region(region, region)), listOf(2026, 2027), true))
            assertEquals(region, periods, result.entries.map { "${it.start}|${it.end}" })
            assertTrue(result.entries.all { it.providerType == "School" && !it.nationwide && it.regions == listOf(region) })
            assertTrue(result.coverage.isEmpty())
            val publicOnly = service.fetch(HolidayService.Query("IN", listOf(HolidayService.Region(region, region)), listOf(2026, 2027), false))
            assertTrue(publicOnly.entries.isEmpty() && publicOnly.coverage.isEmpty())
        }
        assertTrue(transport.requests.isEmpty())
    }

    @Test fun yokohamaSchoolRulesKeepChangedSummerAndPublished2028Periods() {
        val transport = offlineTransport()
        val service = HolidayService(transport)
        val region = HolidayService.Region("JP-YOKOHAMA-COMPULSORY", "Yokohama compulsory schools")
        val result = service.fetch(HolidayService.Query("JP", listOf(region), listOf(2026, 2027, 2028), true))
        val school = result.entries.filter { it.providerType == "School" }
        assertEquals(listOf("2026-04-01|2026-04-06", "2026-07-21|2026-08-26", "2026-12-26|2027-01-06", "2027-03-26|2027-03-31",
            "2027-04-01|2027-04-06", "2027-07-21|2027-08-31", "2027-12-26|2028-01-06", "2028-03-26|2028-03-31"),
            school.map { "${it.start}|${it.end}" })
        assertTrue(school.all { !it.nationwide && it.regions == listOf(region.code) })
        val published = service.fetch(HolidayService.Query("JP", listOf(region), listOf(2028), true))
        assertEquals(listOf("2027-12-26|2028-01-06", "2028-03-26|2028-03-31"), published.entries.map { "${it.start}|${it.end}" })
        assertTrue(published.entries.all { it.providerType == "School" })
        assertTrue(published.coverage.isEmpty())
        assertTrue(transport.requests.isEmpty())
    }

    @Test fun arabicSchoolAuthoritiesAndFutureUaePeriodsKeepExactLimitedScope() {
        val transport = offlineTransport()
        val service = HolidayService(transport)
        for ((country, region, start, end) in listOf(
            arrayOf("EG", "EG-MOE-SCHOOLS", "2027-01-23", "2027-02-04"),
            arrayOf("JO", "JO-MOE-SCHOOLS", "2027-01-05", "2027-01-23"),
            arrayOf("KW", "KW-MOE-SCHOOLS", "2027-01-24", "2027-02-04"),
            arrayOf("SY", "SY-MOE-SCHOOLS", "2027-01-13", "2027-01-21"),
            arrayOf("SD", "SD-GZ-SCHOOLS", "2027-02-07", "2027-02-13"))) {
            val result = service.fetch(HolidayService.Query(country, listOf(HolidayService.Region(region, region)), listOf(2027), true))
            val school = result.entries.filter { it.providerType == "School" }
            assertEquals(region, listOf("$start|$end"), school.map { "${it.start}|${it.end}" })
            assertTrue(school.all { !it.nationwide && it.regions == listOf(region) && it.temporalScope == "FullDay" })
            assertFalse(result.coverage.any { it.kind == "school-holiday" })
        }
        val published = service.fetch(HolidayService.Query("AE", listOf(HolidayService.Region("AE-MOE", "Ministry schools")), listOf(2027, 2028, 2029), true))
        val periods = published.entries.filter { it.providerType == "School" }.map { "${it.start}|${it.end}" }.toSet()
        assertTrue(periods.containsAll(listOf("2027-10-11|2027-10-17", "2027-12-13|2028-01-02", "2028-03-27|2028-04-02",
            "2028-10-16|2028-10-22", "2028-12-11|2029-01-01", "2029-03-29|2029-04-01")))
        assertFalse(published.coverage.any { it.kind == "school-holiday" })
        val future = service.fetch(HolidayService.Query("AE", listOf(HolidayService.Region("AE-MOE", "Ministry schools")), listOf(2029), true))
        assertEquals(listOf("2028-12-11|2029-01-01", "2029-03-29|2029-04-01"), future.entries.map { "${it.start}|${it.end}" })
        assertTrue(future.entries.all { it.providerType == "School" && it.regions == listOf("AE-MOE") })
        assertTrue(future.coverage.isEmpty())
        assertTrue(transport.requests.isEmpty())
    }

    @Test fun regionalProviderOriginalResponsesKeepExactCodesDatesAndSourceGeography() {
        for ((country, region, start, end) in listOf(
            arrayOf("IT", "IT-TR-BZ", "2026-02-14", "2026-02-22"), arrayOf("IT", "IT-TR-TN", "2026-02-16", "2026-02-18"),
            arrayOf("IT", "IT-TO", "2026-04-02", "2026-04-07"), arrayOf("IT", "IT-TO-FI", "2026-04-02", "2026-04-07"),
            arrayOf("ES", "ES-MD", "2026-03-28", "2026-04-05"), arrayOf("ES", "ES-CT", "2026-03-28", "2026-04-06"),
            arrayOf("ES", "ES-AN-SE", "2026-03-30", "2026-04-05"), arrayOf("PT", "PT-LI-LI", "2026-03-30", "2026-04-10"),
            arrayOf("PT", "PT-PO-PO", "2026-03-30", "2026-04-10"), arrayOf("RO", "RO-BU", "2026-02-16", "2026-02-20"),
            arrayOf("RO", "RO-CJ", "2026-02-09", "2026-02-13"), arrayOf("SI", "SI-ZR", "2026-02-16", "2026-02-20"),
            arrayOf("SI", "SI-VR", "2026-02-23", "2026-02-27"), arrayOf("SI", "SI-VR-SA-LU", "2026-02-23", "2026-02-27"),
            arrayOf("SK", "SK-BL", "2026-02-16", "2026-02-20"), arrayOf("SK", "SK-KI", "2026-03-02", "2026-03-06"))) {
            val transport = Transport { request, _ ->
                assertEquals("https", request.uri.scheme); assertEquals("openholidaysapi.org", request.uri.host)
                assertEquals(mapOf("countryIsoCode" to country, "subdivisionCode" to region, "languageIsoCode" to "EN",
                    "validFrom" to "2026-01-01", "validTo" to "2026-12-31"), fields(request))
                assertTrue(request.uri.path in listOf("/PublicHolidays", "/SchoolHolidays"))
                BoundedHttpResponse(200, body = providerFixture(region, request.uri.path.removePrefix("/")))
            }
            val result = HolidayService(transport).fetch(HolidayService.Query(country,
                listOf(HolidayService.Region(region, region)), listOf(2026), true, language = "EN"))
            assertEquals(listOf("/PublicHolidays", "/SchoolHolidays"), transport.requests.map { it.uri.path })
            assertTrue(region, result.entries.any { it.providerType == "School" && it.start == start && it.end == end })
            assertTrue(result.entries.all { it.country == country && it.selectedRegions == listOf(region) })
            for (endpoint in listOf("PublicHolidays", "SchoolHolidays")) {
                val originals = JSONArray(String(providerFixture(region, endpoint), Charsets.UTF_8))
                for (index in 0 until originals.length()) {
                    val original = originals.getJSONObject(index)
                    val name = englishText(original.getJSONArray("name"))
                    val comment = englishText(original.optJSONArray("comment"))
                    val matching = result.entries.filter { it.start == original.getString("startDate") &&
                        it.end == original.getString("endDate") && it.name == name &&
                        it.providerType == original.getString("type") && it.comment == comment }
                    assertEquals("$region $name", 1, matching.size)
                    val entry = matching.single()
                    assertEquals(original.getBoolean("nationwide"), entry.nationwide)
                    assertEquals(original.getString("temporalScope"), entry.temporalScope)
                    val subdivisions = original.optJSONArray("subdivisions") ?: JSONArray()
                    assertEquals((0 until subdivisions.length()).map { subdivisions.getJSONObject(it).getString("code") }.sorted(), entry.regions)
                }
            }
            assertEquals(setOf("public-holiday", "school-holiday"), result.coverage.map { it.kind }.toSet())
            assertEquals(2, result.coverage.size)
            assertTrue(result.coverage.all { it.country == country && it.region == region && it.start == "2026-01-01" && it.end == "2026-12-31" })
        }
    }

    @Test fun foreignAndUnreviewedRegionalProviderCodesFailBeforeHttp() {
        for ((country, invalid) in listOf("IT" to "IT-32", "ES" to "ES-M", "PT" to "PT-11",
            "RO" to "RO-B", "SI" to "SI-061", "SK" to "SK-BL-UNREVIEWED")) {
            for (region in listOf(invalid, "DE-BY")) {
                expect("holiday_invalid_query") { HolidayService.Query(country,
                    listOf(HolidayService.Region(region, region)), listOf(2026), true) }
            }
        }
    }

    @Test fun providerSchoolCohortsOptionalDaysAndEndMarkersAreNotPromoted() {
        fun result(country: String, region: String): HolidayService.Result {
            val transport = Transport { request, _ ->
                BoundedHttpResponse(200, body = providerFixture(region, request.uri.path.removePrefix("/")))
            }
            return HolidayService(transport).fetch(HolidayService.Query(country,
                listOf(HolidayService.Region(region, region)), listOf(2026), true, language = "EN"))
        }
        val portugal = result("PT", "PT-LI-LI")
        assertEquals(listOf("2026-06-06|9th, 11th and 12th grades", "2026-06-13|5th, 6th, 7th, 8th and 10th grades",
            "2026-07-01|Pre-school education and 1st, 2nd, 3rd and 4th grades"),
            portugal.entries.filter { it.providerType == "School" && it.end == "2026-09-10" }.map { "${it.start}|${it.comment}" })
        assertTrue(portugal.entries.any { it.providerType == "Optional" && it.start == "2026-06-13" && "PT-LI-LI" in it.regions })
        assertFalse(portugal.entries.any { it.providerType == "Public" && it.start <= "2026-06-13" && "2026-06-13" <= it.end })
        for ((region, day) in listOf("IT-TR-BZ" to "2026-06-16", "IT-TR-TN" to "2026-06-10")) {
            val italy = result("IT", region)
            assertTrue(italy.entries.any { it.providerType == "EndOfLessons" && it.start == day && it.end == day })
            assertFalse(italy.entries.any { it.providerType == "School" && it.start <= day && day <= it.end })
        }
    }

    private class Transport(val handler: (BoundedHttpRequest, DavCancellation) -> BoundedHttpResponse) : BoundedHttpTransport {
        val requests = mutableListOf<BoundedHttpRequest>()
        override fun send(request: BoundedHttpRequest, cancellation: DavCancellation): BoundedHttpResponse {
            cancellation.check(); requests.add(request); return handler(request, cancellation)
        }
    }
    private fun response(vararg rows: JSONObject) = BoundedHttpResponse(200, body = JSONArray(rows.toList()).toString().toByteArray())
    private fun row(start: String = "2028-02-29", end: String = start, name: Any = "Spring") =
        JSONObject().put("startDate", start).put("endDate", end).put("name", name).put("nationwide", false)
    private fun names() = JSONArray().put(JSONObject().put("language", "EN").put("text", "Spring"))
        .put(JSONObject().put("language", "DE").put("text", "Frühling"))
    private fun query(regions: List<HolidayService.Region> = emptyList(), school: Boolean = false) =
        HolidayService.Query("DE", regions, listOf(2028), school)
    private fun message() = JSONObject().put("cmd", "feiertage").put("land", "DE").put("jahre", JSONArray().put(2028))
    private fun fields(request: BoundedHttpRequest) = request.uri.rawQuery.split('&').associate {
        val parts = it.split('=', limit = 2); parts[0] to java.net.URLDecoder.decode(parts[1], "UTF-8")
    }
    private fun expect(code: String, action: () -> Unit) {
        try { action(); fail("Expected $code") } catch (error: HolidayException) { assertEquals(code, error.code) }
    }
    private fun offlineTransport() = Transport { _, _ -> error("Official calendar unexpectedly attempted HTTP") }
    private fun providerFixture(region: String, endpoint: String): ByteArray {
        val starts = mutableListOf(File(System.getProperty("user.dir")))
        System.getenv("GITHUB_WORKSPACE")?.let { starts.add(File(it)) }
        for (start in starts) {
            for (directory in generateSequence(start.absoluteFile) { it.parentFile }) {
                val file = File(directory, "contracts/fixtures/holiday-provider-regions-2026-11-30/$region-$endpoint-2026.json")
                if (file.isFile) return file.readBytes()
            }
        }
        error("Missing archived regional provider fixture: $region $endpoint")
    }
    private fun englishText(values: JSONArray?): String {
        if (values == null) return ""
        return (0 until values.length()).map { values.getJSONObject(it) }
            .firstOrNull { it.optString("language") == "EN" }?.getString("text") ?: ""
    }

    @Test fun officialCountryCalendarsDispatchWithoutHttpAndCertifyOnlySupportedScopes() {
        for (country in listOf("US", "GB", "RU", "TR")) {
            val transport = offlineTransport()
            val result = HolidayService(transport).fetch(HolidayService.Query(country, years = listOf(2026), includeSchool = true))
            assertFalse(country, result.entries.isEmpty())
            assertTrue(country, transport.requests.isEmpty())
            assertTrue(country, result.entries.all { it.country == country })
            assertTrue(country, result.coverage.none { it.kind == "school-holiday" })
            if (country in listOf("US", "GB")) {
                assertTrue(country, result.coverage.isEmpty())
                assertTrue(country, result.entries.all { !it.nationwide && it.regions.isNotEmpty() && it.selectedRegions.isEmpty() })
            } else {
                assertEquals(country, 1, result.coverage.size)
                assertEquals(country, "", result.coverage.single().region)
            }
        }
    }

    @Test fun officialUsFederalCalendarPreservesObservedDatesAndEmploymentScope() {
        val transport = offlineTransport()
        val query = HolidayService.Query("US", listOf(HolidayService.Region("US-FED", "Federal employees")),
            listOf(2026, 2027), true, requestId = "official-us-17")
        val result = HolidayService(transport).fetch(query)
        val observed = result.entries.single { it.start == "2026-07-03" }
        assertEquals("Independence Day", observed.name)
        assertTrue(observed.comment.contains("2026-07-04"))
        assertFalse(observed.nationwide)
        assertEquals(listOf("US-FED"), observed.selectedRegions)
        assertTrue(result.entries.none { it.start == "2026-07-04" })
        assertTrue(result.entries.any { it.start == "2027-12-31" && it.name.contains("New Year") })
        assertTrue(result.entries.all { it.kind == "public-holiday" && it.regions == listOf("US-FED") })
        assertEquals(listOf(listOf("US-FED", "public-holiday", "2026-01-01"), listOf("US-FED", "public-holiday", "2027-01-01")),
            result.coverage.map { listOf(it.region, it.kind, it.start) })
        assertEquals("official-us-17", result.callbackValue().getString("requestId"))
        assertTrue(transport.requests.isEmpty())
    }

    @Test fun officialBritishNationSelectionRejectsCombinedScopesAndKeepsExactRegions() {
        val transport = offlineTransport()
        val service = HolidayService(transport)
        fun selected(vararg regions: HolidayService.Region) = HolidayService.Query("GB", regions.toList(), listOf(2026), true)
        val england = service.fetch(selected(HolidayService.Region("GB-ENG", "England")))
        val scotland = service.fetch(selected(HolidayService.Region("GB-SCT", "Scotland")))
        assertTrue(england.entries.none { it.start == "2026-01-02" })
        assertTrue(scotland.entries.any { it.start == "2026-01-02" })
        assertTrue(england.entries.any { it.start == "2026-04-06" })
        assertTrue(scotland.entries.none { it.start == "2026-04-06" })
        assertTrue(scotland.entries.any { it.start == "2026-08-03" })
        assertTrue(england.entries.none { it.start == "2026-08-03" })
        assertTrue(england.entries.all { it.selectedRegions == listOf("GB-ENG") && "GB-ENG" in it.regions })
        for ((code, label) in listOf("GB-ENG" to "England", "GB-WLS" to "Wales", "GB-SCT" to "Scotland", "GB-NIR" to "Northern Ireland")) {
            val nation = service.fetch(selected(HolidayService.Region(code, label)))
            val january = nation.entries.single { it.start == "2026-01-01" && it.providerType == "Public" }
            assertEquals("New Year’s Day", january.name)
            assertEquals(listOf(code), january.selectedRegions); assertEquals(label, january.regionLabel)
            assertTrue(code in january.regions); assertFalse(january.nationwide)
            assertEquals(1, nation.coverage.size)
            assertTrue(nation.coverage.all { it.region == code && it.kind == "public-holiday" })
        }
        expect("holiday_invalid_query") {
            selected(HolidayService.Region("GB-ENG", "England"), HolidayService.Region("GB-WLS", "Wales"),
                HolidayService.Region("GB-SCT", "Scotland"), HolidayService.Region("GB-NIR", "Northern Ireland"))
        }
        for (code in listOf("GB-ENG-LEEDS-LA", "GB-WLS-CARDIFF", "GB-SCT-EDINBURGH", "GB-NIR-COMMON")) {
            val school = service.fetch(selected(HolidayService.Region(code, code)))
            assertTrue(school.entries.any { it.providerType == "Public" && it.start == "2026-01-01" && code in it.regions })
            assertTrue(school.entries.any { it.providerType == "School" && code in it.regions })
            assertTrue("School authority must not inherit a whole-year replacement scope: $code", school.coverage.isEmpty())
        }
        assertTrue(transport.requests.isEmpty())
    }

    @Test fun officialRussianStatutoryAndTransferredDaysExcludeWorkingSaturday() {
        val transport = offlineTransport()
        val query = HolidayService.Query("RU", years = listOf(2026, 2027), includeSchool = true, language = "ru-RU")
        val result = HolidayService(transport).fetch(query)
        assertEquals(18, result.entries.count { it.start.startsWith("2026") })
        assertEquals(20, result.entries.count { it.start.startsWith("2027") })
        for (day in listOf("2026-01-08", "2026-01-09", "2026-03-09", "2026-05-11", "2026-12-31", "2027-01-08",
            "2027-02-22", "2027-05-03", "2027-05-10", "2027-06-14", "2027-11-05", "2027-12-31")) {
            assertTrue(day, result.entries.any { it.start == day })
        }
        assertEquals("Новогодние каникулы", result.entries.single { it.start == "2026-01-08" }.name)
        assertTrue(result.entries.none { it.start == "2027-02-20" })
        assertTrue(result.entries.all { it.nationwide && it.regions.isEmpty() && it.kind == "public-holiday" })
        assertEquals(2, result.coverage.size)
        assertTrue(transport.requests.isEmpty())
    }

    @Test fun officialTurkishHalfDaysReligiousDatesAndPartialSchoolData() {
        val transport = offlineTransport()
        val query = HolidayService.Query("TR", years = listOf(2026, 2027), includeSchool = true, language = "tr_TR.UTF-8")
        assertEquals("EN", query.language) // OpenHolidays still has no TR translation.
        assertEquals("TR", query.displayLanguage)
        val result = HolidayService(transport).fetch(query)
        val publicRows = result.entries.filter { it.kind == "public-holiday" }
        assertEquals(34, publicRows.size)
        val halfDays = publicRows.filter { it.temporalScope == "HalfDay" }
        assertEquals(listOf("2026-03-19", "2026-05-26", "2026-10-28", "2027-03-08", "2027-05-15", "2027-10-28"), halfDays.map { it.start })
        assertTrue(halfDays.all { it.providerType == "Public" && it.comment.contains("13.00") &&
            it.organizerValue().getString("temporalScope") == "HalfDay" })
        assertEquals("Ramazan Bayramı (1. gün)", publicRows.single { it.start == "2027-03-09" }.name)
        assertEquals(2, publicRows.count { it.start == "2027-05-19" })
        val summer = result.entries.single { it.start == "2026-06-27" }
        assertEquals("2026-09-06", summer.end)
        assertEquals("School", summer.providerType)
        assertEquals("EndOfLessons", result.entries.single { it.start == "2027-06-25" }.providerType)
        assertTrue(result.entries.none { it.kind == "school-holiday" && it.providerType == "School" && it.start > "2027-03-12" })
        assertEquals(2, result.coverage.size)
        assertTrue(result.coverage.all { it.kind == "public-holiday" })
        val publicOnly = HolidayService(transport).fetch(HolidayService.Query("TR", years = listOf(2027),
            includeSchool = false, language = "ja-JP"))
        assertEquals(17, publicOnly.entries.size)
        assertEquals("Ramadan Feast (day 1)", publicOnly.entries.single { it.start == "2027-03-09" }.name)
        assertTrue(transport.requests.isEmpty())
    }

    @Test fun officialUnpublishedYearsStayEmptyWithoutHttpOrReplacementScopes() {
        for (country in listOf("US", "GB", "RU", "TR")) {
            val transport = offlineTransport()
            val regions = when (country) {
                "US" -> listOf(HolidayService.Region("US-FED", "Federal employees"))
                "GB" -> listOf(HolidayService.Region("GB-ENG", "England"))
                else -> emptyList()
            }
            val service = HolidayService(transport)
            val missing = service.fetch(HolidayService.Query(country, regions, listOf(2029), true))
            assertTrue(country, missing.entries.isEmpty())
            assertTrue(country, missing.coverage.isEmpty())
            val mixed = service.fetch(HolidayService.Query(country, regions, listOf(2026, 2029), true))
            assertFalse(country, mixed.entries.isEmpty())
            assertTrue(country, mixed.entries.all { it.start.startsWith("2026") })
            assertEquals(country, 1, mixed.coverage.size)
            assertEquals(country, "2026-01-01", mixed.coverage.single().start)
            assertTrue(country, transport.requests.isEmpty())
        }
    }

    @Test fun officialRegionsRejectUnsupportedAndForeignCodes() {
        for ((country, invalid) in listOf("US" to "US-CA", "US" to "GB-ENG", "GB" to "GB-UK",
            "GB" to "GB-ENG-LOCAL", "RU" to "RU-MOW", "TR" to "TR-34")) {
            expect("holiday_invalid_query") {
                HolidayService.Query(country, listOf(HolidayService.Region(invalid, "Unverified")), listOf(2026), false)
            }
        }
    }

    @Test fun officialCatalogStillHonorsCancellationAndDeadlineBeforePublishing() {
        val transport = offlineTransport()
        val query = HolidayService.Query("TR", years = listOf(2026), includeSchool = true)
        val token = DavCancellation().also { it.cancel() }
        try { HolidayService(transport).fetch(query, token); fail("Cancelled catalog completed") } catch (_: CancellationException) {}
        var calls = 0
        expect("holiday_timeout") {
            HolidayService(transport) { if (++calls >= 3) 91_000_000_000L else 0L }.fetch(query)
        }
        assertTrue(transport.requests.isEmpty())
    }

    @Test fun canonicalMessageParsesSingleAndAllRegionsWithAuthority() {
        val all = message().put("regionen", JSONArray().put(JSONArray().put("de-be").put("Berlin"))
            .put(JSONObject().put("code", "DE-BB").put("name", "Brandenburg")))
            .put("ferien", true).put("regionErforderlich", true).put("requestId", "request-17")
            .put("session", "host-validated").put("revision", "host-validated")
        val parsed = HolidayService.Query.fromMessage(all, "de-DE")
        assertEquals(listOf("DE-BE", "DE-BB"), parsed.regions.map { it.code })
        assertEquals("DE", parsed.language); assertTrue(parsed.includeSchool); assertEquals("request-17", parsed.requestId)
        val single = HolidayService.Query.fromMessage(all.put("region", "DE-BY"))
        assertEquals(listOf(HolidayService.Region("DE-BY", "")), single.regions)
    }

    @Test fun wrongBridgeTypesAndUnrequestedUrlsAreRejected() {
        for (keyValue in listOf("jahre" to JSONArray().put(true), "jahre" to JSONArray().put(2028.5),
            "jahre" to JSONArray().put("2028"), "jahre" to JSONArray().put(2147483648L),
            "ferien" to "true", "regionErforderlich" to 1, "land" to 123,
            "regionen" to JSONObject(), "regionen" to JSONArray().put(JSONArray().put("DE-BE")),
            "requestId" to 17, "session" to JSONObject.NULL, "url" to "https://example.invalid")) {
            expect("holiday_invalid_query") { HolidayService.Query.fromMessage(message().put(keyValue.first, keyValue.second)) }
        }
    }

    @Test fun queryBoundsNormalizationAndDeduplication() {
        val q = HolidayService.Query(" de ", listOf(HolidayService.Region("de-be", " Berlin "), HolidayService.Region("DE-BE", "Berlin")),
            listOf(2028, 2026, 2028), false, language = "system")
        assertEquals("DE", q.country); assertEquals(listOf(2026, 2028), q.years)
        assertEquals(listOf(HolidayService.Region("DE-BE", "Berlin")), q.regions); assertEquals("DE", q.language)
        for (years in listOf(emptyList(), listOf(0), listOf(10000), listOf(2025, 2026, 2027, 2028)))
            expect("holiday_invalid_query") { HolidayService.Query("DE", years = years, includeSchool = false) }
        for (country in listOf("", "DE/../", "D", "DEU")) expect("holiday_invalid_query") { HolidayService.Query(country, years = listOf(2028), includeSchool = false) }
        expect("holiday_invalid_query") { query(List(27) { HolidayService.Region("DE-$it", "Region $it") }) }
        expect("holiday_invalid_query") { query(listOf(HolidayService.Region("DE&countryIsoCode=US", "Berlin"))) }
    }

    @Test fun fixedOriginEndpointLanguageAndInclusiveLeapDates() {
        val transport = Transport { request, _ ->
            val school = request.uri.path == "/SchoolHolidays"
            response(row(end = if (school) "2028-03-04" else "2028-02-29", name = names())
                .put("nationwide", !school).put("subdivisions", JSONArray().also { if (school) it.put(JSONObject().put("code", "DE-BE")) }))
        }
        val query = HolidayService.Query("de", listOf(HolidayService.Region("DE-BE", "Berlin")), listOf(2028), true, true, "de-DE", "req-1")
        val result = HolidayService(transport).fetch(query)
        assertEquals(2, result.entries.size); assertTrue(result.entries.all { it.name == "Frühling" })
        val school = result.entries.single { it.kind == "school-holiday" }
        assertEquals("2028-02-29", school.start); assertEquals("2028-03-04", school.end)
        assertEquals(listOf("DE-BE"), school.regions); assertEquals("Berlin", school.regionLabel)
        assertEquals(listOf("/PublicHolidays", "/SchoolHolidays"), transport.requests.map { it.uri.path })
        for (request in transport.requests) {
            assertEquals("https", request.uri.scheme); assertEquals("openholidaysapi.org", request.uri.host)
            assertEquals("GET", request.method); assertFalse(request.headers.keys.any { it.equals("Authorization", true) })
            assertTrue(request.timeoutMillis in 1..20_000); assertEquals(2 * 1024 * 1024, request.maxResponseBytes)
            assertEquals(mapOf("countryIsoCode" to "DE", "languageIsoCode" to "DE", "validFrom" to "2028-01-01", "validTo" to "2028-12-31", "subdivisionCode" to "DE-BE"), fields(request))
        }
        val callback = result.callbackValue()
        assertEquals("req-1", callback.getString("requestId")); assertEquals(2028, callback.getJSONArray("jahre").getInt(0))
        assertEquals("2028-03-04", (0 until 2).map { callback.getJSONArray("feiertage").getJSONObject(it) }
            .single { it.getString("art") == "school-holiday" }.getString("bis"))
        assertFalse(callback.has("fehler")); assertTrue(callback.getString("bericht").contains("2028"))
    }

    // Refs #860: all 20 product locales, mapped independently from /Languages.
    @Test fun allProductLanguagesSelectProviderNamesIndependentlyOfCountry() {
        val locales = linkedMapOf("ar" to "EN", "be" to "BE", "cs" to "CS", "da" to "EN", "de" to "DE", "en" to "EN",
            "es" to "ES", "fr" to "FR", "hi" to "EN", "hsb" to "EN", "it" to "IT", "ja" to "EN",
            "nb" to "EN", "nl" to "NL", "pl" to "PL", "pt" to "PT", "ru" to "RU", "tr" to "EN", "uk" to "EN", "zh_CN" to "EN")
        assertEquals(20, locales.size)
        for ((locale, expected) in locales) {
            val title = if (expected == "EN") "English fallback" else "Selected $expected"
            val transport = Transport { request, _ ->
                val names = JSONArray().put(JSONObject().put("language", "ZZ").put("text", "Unrelated first name"))
                    .put(JSONObject().put("language", "EN").put("text", "English fallback"))
                if (expected != "EN") names.put(JSONObject().put("language", expected).put("text", title))
                response(row(end = if (request.uri.path == "/SchoolHolidays") "2028-03-04" else "2028-02-29", name = names)
                    .put("nationwide", true).put("subdivisions", JSONArray()))
            }
            val q = HolidayService.Query("FR", years = listOf(2028), includeSchool = true, language = locale)
            val result = HolidayService(transport).fetch(q)
            assertEquals(locale, expected, q.language)
            assertEquals(locale, 2, transport.requests.size)
            assertEquals(locale, 2, result.entries.size)
            assertTrue(locale, result.entries.all { it.name == title && it.country == "FR" && it.nationwide })
            assertEquals(locale, "2028-03-04", result.entries.single { it.kind == "school-holiday" }.end)
            assertEquals(locale, setOf("public-holiday", "school-holiday"), result.coverage.map { it.kind }.toSet())
            for (request in transport.requests) {
                assertEquals(locale, expected, fields(request)["languageIsoCode"])
                assertEquals(locale, "FR", fields(request)["countryIsoCode"])
                assertEquals(locale, "2028-01-01", fields(request)["validFrom"])
                assertEquals(locale, "2028-12-31", fields(request)["validTo"])
            }
        }
    }

    @Test fun languageTagVariantsAndUnavailableTranslationsUseSafeFallback() {
        val variants = linkedMapOf(" fr-FR " to "FR", "pt_BR.UTF-8" to "PT", "cs_CZ@latin" to "CS", "DE-de" to "DE",
            "ru-RU" to "RU", "system" to "DE", "SYSTEM" to "DE", "hsb-DE" to "EN", "nb_NO" to "EN",
            "zh-Hans-CN" to "EN", "" to "EN", "deutsch" to "EN", "fr&countryIsoCode=US" to "EN")
        for ((locale, expected) in variants) assertEquals(locale, expected,
            HolidayService.Query("CH", years = listOf(2028), includeSchool = false, language = locale).language)
    }

    @Test fun nameFallbackPrefersEnglishThenFirstNonemptyAndSkipsBlankPreferredNames() {
        val cases = listOf(
            listOf("DE" to "Deutsch", "EN" to "English") to "English",
            listOf("FR" to "  ", "EN" to "English", "FR" to " Français ") to "Français",
            listOf("FR" to "  ", "DE" to " Deutsch ") to "Deutsch")
        for ((names, expected) in cases) {
            val values = JSONArray(names.map { JSONObject().put("language", it.first).put("text", it.second) })
            val transport = Transport { _, _ -> response(row(name = values).put("nationwide", true).put("subdivisions", JSONArray())) }
            val result = HolidayService(transport).fetch(
                HolidayService.Query("CH", years = listOf(2028), includeSchool = false, language = "FR"))
            assertEquals(listOf(expected), result.entries.map { it.name })
            assertEquals(1, result.coverage.size)
        }
    }

    @Test fun swissPublicOptionalAndHalfDayRowsRemainSeparateWithLocalizedComments() {
        fun scoped(date: String, name: String, type: String, temporal: String, region: String) =
            row(start = date, name = name).put("type", type).put("temporalScope", temporal)
                .put("subdivisions", JSONArray().put(JSONObject().put("code", region)))
        val transport = Transport { _, _ -> response(
            scoped("2026-01-02", "Berchtoldstag", "Public", "FullDay", "CH-BE"),
            scoped("2026-01-02", "Berchtoldstag", "Optional", "FullDay", "CH-ZH"),
            scoped("2026-05-01", "Tag der Arbeit", "Public", "FullDay", "CH-ZH"),
            scoped("2026-05-01", "Tag der Arbeit", "Public", "HalfDay", "CH-SO-SO").put("comment", JSONArray()
                .put(JSONObject().put("language", "FR").put("text", "à partir de 12:00"))
                .put(JSONObject().put("language", "EN").put("text", "from 12:00"))
                .put(JSONObject().put("language", "DE").put("text", "ab 12:00 Uhr")))) }
        val result = HolidayService(transport).fetch(
            HolidayService.Query("CH", years = listOf(2026), includeSchool = false, language = "de"))
        assertEquals(4, result.entries.size)
        assertEquals(listOf("CH-ZH"), result.entries.single { it.providerType == "Optional" }.regions)
        val half = result.entries.single { it.temporalScope == "HalfDay" }
        assertEquals(listOf("CH-SO-SO"), half.regions)
        assertEquals("ab 12:00 Uhr", half.comment)
        assertEquals("Public", half.organizerValue().getString("providerType"))
        assertEquals("HalfDay", half.organizerValue().getString("temporalScope"))
        assertEquals("ab 12:00 Uhr", half.organizerValue().getString("comment"))
        assertEquals(1, result.coverage.size)
    }

    @Test fun luxembourgBankHolidayAndSchoolBoundaryTypesArePreserved() {
        val bank = HolidayService(Transport { _, _ -> response(row(start = "2026-04-03", name = "Good Friday")
            .put("type", "Bank").put("temporalScope", "FullDay").put("nationwide", true)) }).fetch(
                HolidayService.Query("LU", years = listOf(2026), includeSchool = false))
        assertEquals(listOf("Bank"), bank.entries.map { it.providerType })
        assertEquals("Bank", bank.entries.single().organizerValue().getString("providerType"))
        val school = HolidayService(Transport { request, _ ->
            if (request.uri.path == "/PublicHolidays") response()
            else response(
                row(start = "2027-04-10", end = "2027-04-25", name = "Holiday period").put("type", "School").put("nationwide", true),
                row(start = "2027-07-03", name = "End of lessons").put("type", "EndOfLessons").put("nationwide", true),
                row(start = "2027-09-01", name = "Back to school").put("type", "BackToSchool").put("nationwide", true))
        }).fetch(HolidayService.Query("FR", years = listOf(2027), includeSchool = true))
        assertEquals(listOf("School", "EndOfLessons", "BackToSchool"), school.entries.map { it.providerType })
        assertTrue(school.entries.all { it.kind == "school-holiday" && it.temporalScope == "FullDay" })
        assertEquals(listOf("school-holiday"), school.coverage.map { it.kind })
    }

    @Test fun missingSemanticFieldsKeepLegacyDefaultsButExplicitInvalidValuesDenyCoverage() {
        for (school in listOf(false, true)) {
            val endpoint = if (school) "/SchoolHolidays" else "/PublicHolidays"
            val defaultType = if (school) "School" else "Public"
            val invalid = listOf("type" to "FutureType", "type" to if (school) "Public" else "School",
                "type" to JSONObject.NULL, "type" to 7, "temporalScope" to "Night", "temporalScope" to JSONObject.NULL,
                "temporalScope" to 7, "comment" to JSONObject.NULL, "comment" to 7, "comment" to "x".repeat(4097),
                "comment" to JSONArray().put(JSONObject().put("language", "EN").put("text", "Good")).put(JSONObject().put("text", JSONObject.NULL)))
            for ((key, value) in invalid) {
                val transport = Transport { request, _ ->
                    if (request.uri.path != endpoint) response()
                    else response(row(start = "2027-01-01", name = "Legacy valid").put("nationwide", true),
                        row(start = "2027-01-01", name = "Rejected").put("nationwide", true).put(key, value))
                }
                val result = HolidayService(transport).fetch(HolidayService.Query("FR", years = listOf(2027), includeSchool = school))
                assertEquals(key, listOf("Legacy valid"), result.entries.map { it.name })
                assertEquals(key, listOf(defaultType), result.entries.map { it.providerType })
                assertEquals(key, listOf("FullDay"), result.entries.map { it.temporalScope })
                assertEquals(key, listOf(""), result.entries.map { it.comment })
                assertTrue(key, result.coverage.isEmpty())
            }
        }
    }

    @Test fun differentProviderCommentsDoNotMergeIdenticalHalfDays() {
        val result = HolidayService(Transport { _, _ -> response(*listOf("from 12:00", "from 14:00").map { comment ->
            row(start = "2027-05-01", name = "Local half-day").put("type", "Public").put("temporalScope", "HalfDay")
                .put("comment", comment).put("nationwide", true)
        }.toTypedArray()) }).fetch(HolidayService.Query("CH", years = listOf(2027), includeSchool = false))
        assertEquals(listOf("from 12:00", "from 14:00"), result.entries.map { it.comment })
    }

    @Test fun missingSchoolRegionStillFetchesCountryPublicHolidays() {
        val transport = Transport { _, _ -> response() }
        val q = HolidayService.Query("CH", years = listOf(2028), includeSchool = true, regionRequired = true)
        assertFalse(q.includeSchool)
        assertTrue(HolidayService(transport).fetch(q).entries.isEmpty())
        assertEquals(1, transport.requests.size); assertEquals("/PublicHolidays", transport.requests.single().uri.path)
        assertFalse(fields(transport.requests.single()).containsKey("subdivisionCode"))
    }

    // Refs #856: OpenHolidays /Subdivisions AT fixture, retrieved 2026-11-28.
    // Provider codes are not ISO 3166-2; settings/cache identities remain ISO.
    private val austrianProviders = linkedMapOf("AT-1" to "AT-BL", "AT-2" to "AT-KÄ",
        "AT-3" to "AT-NÖ", "AT-4" to "AT-OÖ", "AT-5" to "AT-SB", "AT-6" to "AT-SM",
        "AT-7" to "AT-TI", "AT-8" to "AT-VA", "AT-9" to "AT-WI")

    @Test fun austrianQueriesTranslateAllNineIsoCodesAndEncodeProviderUnicode() {
        for ((iso, provider) in austrianProviders) {
            val transport = Transport { _, _ -> response(row().put("nationwide", true)) }
            val q = HolidayService.Query("AT", listOf(HolidayService.Region(iso, "Fixture region")),
                listOf(2028), true)
            val result = HolidayService(transport).fetch(q)
            assertEquals(listOf(iso), q.regions.map { it.code })
            assertEquals(2, transport.requests.size)
            for (request in transport.requests) {
                assertEquals(provider, fields(request).getValue("subdivisionCode"))
                assertTrue(request.uri.rawQuery.contains("subdivisionCode=" + java.net.URLEncoder.encode(provider, "UTF-8")))
                assertTrue(request.uri.toASCIIString().all { it.code < 128 })
            }
            assertEquals(listOf(iso, iso), result.coverage.map { it.region })
            assertTrue(result.entries.all { it.selectedRegions == listOf(iso) })
        }
    }

    @Test fun austrianProviderRepliesBecomeCanonicalIsoBeforeCoverageChecks() {
        for ((iso, provider) in austrianProviders) for (returned in listOf(provider, iso)) {
            val transport = Transport { _, _ -> response(row().put("subdivisions",
                JSONArray().put(JSONObject().put("code", returned)))) }
            val result = HolidayService(transport).fetch(HolidayService.Query("AT",
                listOf(HolidayService.Region(iso, "Fixture region")), listOf(2028), false))
            assertEquals(listOf(iso), result.entries.single().regions)
            assertEquals(listOf(iso), result.entries.single().selectedRegions)
            assertEquals(iso, result.coverage.single().region)
            assertEquals(iso, result.callbackValue().getJSONArray("feiertage").getJSONObject(0)
                .getJSONArray("regions").getString(0))
        }
    }

    @Test fun austrianSharedPeriodsKeepAllCanonicalRegionsAndDeduplicateSelections() {
        val transport = Transport { _, _ -> response(row().put("subdivisions", JSONArray()
            .put(JSONObject().put("code", "AT-NÖ")).put(JSONObject().put("code", "AT-WI")))) }
        val q = HolidayService.Query("AT", listOf(HolidayService.Region("AT-3", "Lower Austria"),
            HolidayService.Region("AT-9", "Vienna")), listOf(2028), true)
        val result = HolidayService(transport).fetch(q)
        assertEquals(2, result.entries.size)
        assertTrue(result.entries.all { it.regions == listOf("AT-3", "AT-9") &&
            it.selectedRegions == listOf("AT-3", "AT-9") })
        assertEquals(listOf("AT-3", "AT-9", "AT-3", "AT-9"), result.coverage.map { it.region })
    }

    @Test fun unknownAustrianQueryNeverStartsHttp() {
        for (code in listOf("AT-0", "AT-10", "AT-UNKNOWN", "AT-WI", "DE-SN")) {
            val transport = Transport { _, _ -> response() }
            expect("holiday_invalid_query") {
                HolidayService(transport).fetch(HolidayService.Query("AT",
                    listOf(HolidayService.Region(code, "Unknown")), listOf(2028), true))
            }
            assertTrue(transport.requests.isEmpty())
        }
    }

    @Test fun unknownAndForeignAustrianReplyCodesNeverCertifyCacheReplacement() {
        for (code in listOf("AT-UNKNOWN", "AT-10", "AT-9-UNKNOWN", "DE-SN", "UNKNOWN")) {
            val result = HolidayService(Transport { _, _ -> response(row().put("subdivisions",
                JSONArray().put(JSONObject().put("code", "AT-9")).put(JSONObject().put("code", code)))) }).fetch(HolidayService.Query("AT",
                listOf(HolidayService.Region("AT-9", "Vienna")), listOf(2028), false))
            assertTrue(result.coverage.isEmpty())
        }
        expect("holiday_invalid_response") {
            HolidayService(Transport { _, _ -> response(row().put("subdivisions",
                JSONArray().put(JSONObject().put("code", "AT-ÄUNKNOWN")))) }).fetch(HolidayService.Query("AT",
                listOf(HolidayService.Region("AT-9", "Vienna")), listOf(2028), false))
        }
    }

    @Test fun austrianOptOutCountryAndSwissQueriesKeepTheirCoverageBoundaries() {
        for ((country, selected) in listOf("AT" to "AT-2", "AT" to "", "CH" to "CH-ZH")) {
            val transport = Transport { _, _ -> response(row().put("nationwide", true)) }
            val result = HolidayService(transport).fetch(HolidayService.Query(country,
                if (selected.isEmpty()) emptyList() else listOf(HolidayService.Region(selected, "Fixture")),
                listOf(2028), false))
            assertEquals(1, transport.requests.size)
            assertEquals("/PublicHolidays", transport.requests.single().uri.path)
            assertEquals(selected, result.coverage.single().region)
            assertEquals("public-holiday", result.coverage.single().kind)
            assertEquals(when (selected) { "" -> null; "AT-2" -> "AT-KÄ"; else -> selected },
                fields(transport.requests.single())["subdivisionCode"])
        }
    }

    @Test fun successfulNonemptyResponsesCertifyOnlyTheirActualRequestedScopes() {
        val transport = Transport { request, _ -> response(row(start = fields(request).getValue("validFrom")).put("nationwide", true)) }
        val q = HolidayService.Query("DE", listOf(HolidayService.Region("DE-BE", "Berlin"),
            HolidayService.Region("DE-BB", "Brandenburg")), listOf(2028, 2027), true, true, requestId = "coverage-1")
        val result = HolidayService(transport).fetch(q)
        assertFalse(result.entries.isEmpty()); assertEquals(8, result.coverage.size)
        val expected = transport.requests.map { request ->
            val f = fields(request)
            listOf(f.getValue("countryIsoCode"), f.getValue("subdivisionCode"),
                if (request.uri.path == "/SchoolHolidays") "school-holiday" else "public-holiday",
                f.getValue("validFrom"), f.getValue("validTo"))
        }
        assertEquals(expected, result.coverage.map { listOf(it.country, it.region, it.kind, it.start, it.end) })
        val callback = result.callbackValue()
        assertEquals("coverage-1", callback.getString("requestId"))
        val scopes = callback.getJSONArray("abrufbereiche")
        assertEquals(expected, (0 until scopes.length()).map { index ->
            val value = scopes.getJSONObject(index)
            listOf("country", "region", "art", "von", "bis").map(value::getString)
        })
    }

    @Test fun emptyPublicAndSchoolResponsesNeverCertifyCacheReplacement() {
        for (country in listOf("ES", "FR", "DE", "AT", "CH", "CZ")) {
            val transport = Transport { _, _ -> response() }
            val result = HolidayService(transport).fetch(
                HolidayService.Query(country, years = listOf(2027), includeSchool = true))
            assertTrue(country, result.entries.isEmpty())
            assertTrue(country, result.coverage.isEmpty())
            assertEquals(country, 0, result.callbackValue().getJSONArray("abrufbereiche").length())
            assertEquals(country, if (country == "CZ") 1 else 2, transport.requests.size)
            if (country == "CZ") assertEquals(listOf("unavailable"), result.sources.map { it.status })
        }
        for (emptyEndpoint in listOf("/PublicHolidays", "/SchoolHolidays")) {
            val transport = Transport { request, _ ->
                if (request.uri.path == emptyEndpoint) response()
                else response(row(start = "2027-01-01").put("nationwide", true))
            }
            val result = HolidayService(transport).fetch(
                HolidayService.Query("ES", years = listOf(2027), includeSchool = true))
            val remaining = if (emptyEndpoint == "/PublicHolidays") "school-holiday" else "public-holiday"
            assertEquals(listOf(remaining), result.entries.map { it.kind })
            assertEquals(listOf(remaining), result.coverage.map { it.kind })
        }
    }

    @Test fun schoolOptOutAndMissingRequiredRegionNeverCertifySchoolScopes() {
        for (q in listOf(query(listOf(HolidayService.Region("DE-BE", "Berlin")), school = false),
            HolidayService.Query("CH", years = listOf(2028), includeSchool = true, regionRequired = true))) {
            val result = HolidayService(Transport { _, _ -> response(row().put("nationwide", true)) }).fetch(q)
            assertEquals(1, result.coverage.size)
            assertEquals("public-holiday", result.coverage.single().kind)
            assertEquals(q.regions.singleOrNull()?.code.orEmpty(), result.coverage.single().region)
        }
    }

    @Test fun toleratedMalformedMetadataNeverCertifiesCacheReplacement() {
        val regions = listOf(HolidayService.Region("DE-BE", "Berlin"))
        for (bad in listOf(row().put("nationwide", "true"), row().put("nationwide", JSONObject.NULL),
            row(end = ""), row().put("endDate", JSONObject.NULL), row().put("subdivisions", JSONObject.NULL),
            row().also { it.remove("endDate") }, row().also { it.remove("nationwide") },
            row(name = JSONArray().put(JSONObject().put("language", "EN").put("text", "Spring")).put(JSONObject())))) {
            val result = HolidayService(Transport { _, _ -> response(bad) }).fetch(query(regions))
            assertEquals(1, result.entries.size)
            assertTrue(result.coverage.isEmpty())
            assertEquals(0, result.callbackValue().getJSONArray("abrufbereiche").length())
        }
        val partial = HolidayService(Transport { request, _ ->
            if (request.uri.path == "/SchoolHolidays") response(row().put("nationwide", "true")) else response(row().put("nationwide", true))
        }).fetch(query(regions, school = true))
        assertEquals(listOf("public-holiday"), partial.coverage.map { it.kind })
        assertEquals(setOf("public-holiday", "school-holiday"), partial.entries.map { it.kind }.toSet())
    }

    @Test fun unrelatedYearsOrRegionsNeverCertifyTheRequestedScope() {
        val q = query(listOf(HolidayService.Region("DE-BE", "Berlin")))
        for (bad in listOf(row("2027-12-25"),
            row().put("subdivisions", JSONArray().put(JSONObject().put("code", "AT-9"))),
            row().put("subdivisions", JSONArray().put(JSONObject().put("code", "DE-BY"))))) {
            val result = HolidayService(Transport { _, _ -> response(bad) }).fetch(q)
            assertEquals(1, result.entries.size); assertTrue(result.coverage.isEmpty())
        }
        for (code in listOf("DE-BE-TEST", "BE")) {
            val matching = row().put("subdivisions", JSONArray().put(JSONObject().put("code", code)))
            val result = HolidayService(Transport { _, _ -> response(matching) }).fetch(q)
            assertEquals("DE-BE", result.coverage.single().region)
        }
        val unknown = HolidayService(Transport { _, _ -> response(row()) }).fetch(query())
        assertEquals(1, unknown.entries.size); assertTrue(unknown.coverage.isEmpty())
    }

    @Test fun groupedRowsRetainEveryFallbackRegionAndNationwideBoolean() {
        val regions = listOf(HolidayService.Region("DE-BE", "Berlin"), HolidayService.Region("DE-BB", "Brandenburg"))
        val transport = Transport { _, _ -> response(row().put("nationwide", "true")) }
        val entry = HolidayService(transport).fetch(query(regions)).entries.single()
        assertEquals(listOf("DE-BB", "DE-BE"), entry.regions)
        assertEquals(listOf("DE-BB", "DE-BE"), entry.selectedRegions)
        assertFalse(entry.nationwide); assertEquals("Spring (all states)", entry.name)
        assertEquals("all states", entry.organizerValue().getString("regionName"))
        assertEquals("DE-BB,DE-BE", entry.organizerValue().getString("region"))
        val national = HolidayService(Transport { _, _ -> response(row().put("nationwide", true)) }).fetch(query(regions)).entries.single()
        assertTrue(national.nationwide); assertTrue(national.regions.isEmpty())
    }

    @Test fun providerScopesUnionAndAllExceptLabelsPreserveSelection() {
        val regions = listOf(HolidayService.Region("DE-BE", "Berlin"), HolidayService.Region("DE-BB", "Brandenburg"), HolidayService.Region("DE-BY", "Bayern"))
        val transport = Transport { request, _ ->
            if (fields(request)["subdivisionCode"] == "DE-BY") response()
            else response(row().put("subdivisions", JSONArray().put(JSONObject().put("code", fields(request)["subdivisionCode"]))))
        }
        val entry = HolidayService(transport).fetch(query(regions)).entries.single()
        assertEquals("Spring (all except Bayern)", entry.name)
        assertEquals("all except Bayern", entry.regionLabel)
        assertEquals(listOf("DE-BB", "DE-BE"), entry.regions)
    }

    @Test fun canonicalNamesMergeAndLanguageFallsBackToFirstNonempty() {
        var n = 0
        val regions = listOf(HolidayService.Region("CH-BE", "Bern"), HolidayService.Region("CH-ZH", "Zürich"))
        val transport = Transport { _, _ -> response(row(name = if (n++ == 0) "Straße Fête" else "STRASSE  FETE")) }
        val q = HolidayService.Query("CH", regions, listOf(2028), false, language = "de")
        val entry = HolidayService(transport).fetch(q).entries.single()
        assertEquals("Straße Fête (alle Kantone)", entry.name)
        val fallback = JSONArray().put(JSONObject().put("language", "FR").put("text", " "))
            .put(JSONObject().put("language", "FR").put("text", "Fête"))
        val result = HolidayService(Transport { _, _ -> response(row(name = fallback)) }).fetch(query())
        assertEquals("Fête", result.entries.single().name)
    }

    @Test fun wrapperDatesAndDeterministicOrdering() {
        val transport = Transport { _, _ -> BoundedHttpResponse(200, body = JSONObject().put("data", JSONArray()
            .put(row("2028-12-25", name = "Winter")).put(row("2028-01-01T00:00:00", "", "New Year"))).toString().toByteArray()) }
        val entries = HolidayService(transport).fetch(query()).entries
        assertEquals(listOf("2028-01-01", "2028-12-25"), entries.map { it.start })
        assertEquals("2028-01-01", entries.first().end)
    }

    @Test fun failedSchoolOrLaterYearReturnsNoPartialResultAndNoPersistentCache() {
        var count = 0
        val transport = Transport { _, _ -> if (++count == 2) BoundedHttpResponse(503) else response(row()) }
        val service = HolidayService(transport)
        expect("holiday_http_error") { service.fetch(query(school = true)) }
        // A subsequent empty response must not reuse the first request's successful public rows.
        val empty = HolidayService(Transport { _, _ -> response() }).fetch(query())
        assertTrue(empty.entries.isEmpty()); assertFalse(empty.callbackValue().has("requestId"))
    }

    @Test fun redirectsAndMalformedDataCannotProducePartialRows() {
        val bad = listOf(BoundedHttpResponse(302, mapOf("Location" to "https://example.invalid")),
            BoundedHttpResponse(503), BoundedHttpResponse(200, body = "not-json".toByteArray()),
            BoundedHttpResponse(200, body = "[] trailing".toByteArray()),
            BoundedHttpResponse(200, body = byteArrayOf(0xC3.toByte(), 0x28)),
            BoundedHttpResponse(200, body = "{\"data\":{}}".toByteArray()),
            response(row("2027-02-29")), response(row(end = "2028-02-28")),
            response(row(), row(name = "")), response(row().put("subdivisions", "DE-BE")),
            response(row().put("subdivisions", JSONArray().put(JSONObject().put("code", "../bad")))))
        for (response in bad) {
            try { HolidayService(Transport { _, _ -> response }).fetch(query()); fail("Invalid response accepted") }
            catch (_: HolidayException) { /* No Result exists, so the caller cannot apply a successful subset. */ }
        }
    }

    @Test fun responseByteTotalRowAndDepthLimitsAreEnforced() {
        expect("holiday_response_too_large") {
            HolidayService(Transport { _, _ -> BoundedHttpResponse(200, body = ByteArray(2 * 1024 * 1024 + 1)) }).fetch(query())
        }
        val padded = "[]".padEnd(2 * 1024 * 1024).toByteArray()
        val transport = Transport { _, _ -> BoundedHttpResponse(200, body = padded) }
        val q = HolidayService.Query("DE", (0..8).map { HolidayService.Region("DE-$it", "Region $it") }, listOf(2028), false)
        expect("holiday_response_too_large") { HolidayService(transport).fetch(q) }
        assertEquals(9, transport.requests.size)
        val rows = JSONArray(); repeat(10_001) { rows.put(row()) }
        expect("holiday_response_too_large") { HolidayService(Transport { _, _ -> BoundedHttpResponse(200, body = rows.toString().toByteArray()) }).fetch(query()) }
        val deep = "[".repeat(40) + "]".repeat(40)
        expect("holiday_invalid_response") { HolidayService(Transport { _, _ -> BoundedHttpResponse(200, body = deep.toByteArray()) }).fetch(query()) }
    }

    @Test fun totalDeadlineBoundsLaterRequestAndRejectsItsLateResponse() {
        var now = 0L; var count = 0
        val transport = Transport { _, _ -> now += if (++count == 1) 88_000_000_000L else 3_000_000_000L; response(row()) }
        expect("holiday_timeout") { HolidayService(transport) { now }.fetch(query(school = true)) }
        assertEquals(listOf(20_000L, 2_000L), transport.requests.map { it.timeoutMillis })
    }

    @Test fun cancellationBeforeAndDuringTransportNeverPublishesData() {
        val token = DavCancellation().also { it.cancel() }
        val transport = Transport { _, _ -> response(row()) }
        try { HolidayService(transport).fetch(query(), token); fail("Cancelled query completed") } catch (_: CancellationException) {}
        assertTrue(transport.requests.isEmpty())
        val during = Transport { _, cancellation -> cancellation.cancel(); response(row()) }
        try { HolidayService(during).fetch(query()); fail("Cancelled response accepted") } catch (_: CancellationException) {}
    }

    @Test fun transportErrorsExposeNoRemoteOrSensitiveMessage() {
        expect("holiday_transport_error") {
            HolidayService(Transport { _, _ -> throw IllegalStateException("remote private payload") }).fetch(query())
        }
        expect("holiday_timeout") {
            HolidayService(Transport { _, _ -> throw DavException("timeout") }).fetch(query())
        }
    }

    @Test fun deadlineAndCancellationAlsoFenceJsonParsing() {
        var clockCalls = 0
        val transport = Transport { _, _ -> response(row()) }
        expect("holiday_timeout") {
            HolidayService(transport) { if (++clockCalls >= 5) 91_000_000_000L else 0L }.fetch(query())
        }
        val token = DavCancellation()
        clockCalls = 0
        try {
            HolidayService(transport) { if (++clockCalls == 5) token.cancel(); 0L }.fetch(query(), token)
            fail("Cancellation during parsing accepted")
        } catch (_: CancellationException) {}
    }

    // Synthetic profile only: never adds any real German source to the registry.
    private fun regionalRouting(owned: Any = JSONArray(listOf("DE-SN")), blocked: Boolean = false,
        profileRegion: String = "DE-SN", required: Any = true): String = sourceRouting { root ->
        val record = JSONObject().put("country", "DE").put("art", "school-holiday")
            .put("von", "2026-02-01").put("bis", "2026-02-02").put("name", "Synthetic")
            .put("comment", "").put("providerType", "School").put("temporalScope", "FullDay")
            .put("nationwide", false).put("regions", JSONArray(listOf("DE-SN"))).put("sourceRecordId", "synthetic-1")
        val calendar = JSONObject().put("regions", JSONArray(listOf(profileRegion)))
            .put("publicYears", JSONArray()).put("schoolYears", JSONArray(listOf(2026)))
            .put("publicCoverage", JSONObject()).put("schoolCoverage", JSONObject()).put("entries", JSONArray().put(record))
        root.getJSONObject("sources").put("synthetic-de-sn", JSONObject().put("country", "DE")
            .put("art", "school-holiday").put("status", if (blocked) "blocked" else "verified")
            .put("provider", "official-catalog").put("revision", "a".repeat(64)).put("scope", "synthetic-only")
            .put("reviewedOn", "2026-12-01").put("requiresRegion", required)
            .put("regions", JSONArray(listOf(profileRegion))).put("years", JSONArray(listOf(2026))).put("calendar", calendar))
        root.getJSONArray("policies").put(JSONObject().put("country", "DE").put("art", "school-holiday")
            .put("sources", JSONArray(listOf("synthetic-de-sn"))).put("managedRegions", owned))
    }

    private fun regionalTransport() = Transport { request, _ ->
        fun fixture(name: String, region: String?, year: Int = 2026, national: Boolean = false) =
            row("$year-03-01", "$year-03-02", name).put("nationwide", national)
                .put("type", "School").put("temporalScope", "FullDay").put("subdivisions",
                    if (region == null) JSONArray() else JSONArray().put(JSONObject().put("code", region)))
        if (request.uri.path == "/SchoolHolidays") response(
            fixture("exact", "DE-BY"), fixture("owned", "DE-SN"), fixture("wrong year", "DE-BY", 2029),
            fixture("national", null, national = true), fixture("unknown", null), fixture("foreign", "FR-X"),
            fixture("ambiguous", "DE-BY").put("nationwide", "true"),
            fixture("mixed geography", "DE-BY").put("subdivisions",
                JSONArray().put(JSONObject().put("code", "DE-BY")).put(JSONObject().put("code", "FR-X"))))
        else response()
    }
    private fun regionalQuery(vararg regions: String, year: Int = 2026, school: Boolean = true, country: String = "DE") =
        HolidayService.Query(country, regions.map { HolidayService.Region(it, it) }, listOf(year), school)
    private fun schoolRows(result: HolidayService.Result) = result.entries.filter { it.kind == "school-holiday" }

    @Test fun regionalOwnerRetainsOfficialRowsAndNoReplacementAuthority() {
        val transport = regionalTransport()
        val r = HolidayService(transport, routingJson = regionalRouting()).fetch(regionalQuery("DE-SN"))
        assertEquals(listOf("/PublicHolidays"), transport.requests.map { it.uri.path })
        assertEquals(listOf("synthetic-de-sn"), schoolRows(r).map { it.sourceId })
        assertTrue(r.coverage.isEmpty()); assertEquals(listOf("verified"), r.sources.map { it.status })
    }
    @Test fun regionalSiblingKeepsOnlyExactlyApplicablePositiveRows() {
        val transport = regionalTransport()
        val r = HolidayService(transport, routingJson = regionalRouting()).fetch(regionalQuery("DE-BY"))
        assertEquals(listOf("/PublicHolidays", "/SchoolHolidays"), transport.requests.map { it.uri.path })
        assertEquals(setOf("exact", "national"), schoolRows(r).map { it.name }.toSet())
        assertTrue(schoolRows(r).all { it.regions == listOf("DE-BY") && it.selectedRegions == listOf("DE-BY") && !it.nationwide && it.sourceId.isEmpty() })
        assertTrue(r.coverage.isEmpty()); assertTrue(r.sources.isEmpty())
    }
    @Test fun regionalMixedSelectionSeparatesOwnerAndSibling() {
        val transport = regionalTransport()
        val r = HolidayService(transport, routingJson = regionalRouting()).fetch(regionalQuery("DE-SN", "DE-BY"))
        assertEquals(listOf("/PublicHolidays", "/PublicHolidays", "/SchoolHolidays"), transport.requests.map { it.uri.path })
        assertEquals("DE-BY", fields(transport.requests.last())["subdivisionCode"])
        assertEquals(3, schoolRows(r).size); assertTrue(r.coverage.isEmpty())
        assertEquals(listOf("DE-SN"), r.sources.map { it.region })
        assertTrue(schoolRows(r).all { it.regions == it.selectedRegions && it.regions.size == 1 && !it.nationwide })
    }
    @Test fun regionalMissingOrBlockedOwnerNeverFallsBackButSiblingRemains() {
        for ((region, year, blocked) in listOf(Triple("", 2026, false), Triple("DE-SN", 2027, false), Triple("DE-SN", 2026, true))) {
            val transport = regionalTransport()
            val r = HolidayService(transport, routingJson = regionalRouting(blocked = blocked))
                .fetch(regionalQuery(*if (region.isEmpty()) emptyArray() else arrayOf(region), year = year))
            assertEquals(listOf("/PublicHolidays"), transport.requests.map { it.uri.path })
            assertTrue(r.entries.isEmpty() && r.coverage.isEmpty()); assertEquals(listOf("unavailable"), r.sources.map { it.status })
        }
        val transport = regionalTransport()
        val r = HolidayService(transport, routingJson = regionalRouting(blocked = true)).fetch(regionalQuery("DE-BY"))
        assertEquals(2, schoolRows(r).size); assertTrue(r.coverage.isEmpty())
    }
    @Test fun regionalOwnershipRejectsMalformedOrOutOfScopeProfilesBeforeHttp() {
        val invalid = listOf(JSONObject.NULL, JSONArray(), "DE-SN", JSONArray(listOf("DE-SN", "DE-SN")),
            JSONArray(listOf("FR-GP")), JSONArray(listOf("")), JSONArray(listOf(7)))
        val registries = invalid.map { regionalRouting(owned = it) } +
            listOf(regionalRouting(profileRegion = "DE-BY"), regionalRouting(required = false), regionalRouting(required = "true"))
        for (registry in registries) {
            val transport = regionalTransport()
            expect("holiday_invalid_response") { HolidayService(transport, routingJson = registry).fetch(regionalQuery("DE-BY")) }
            assertTrue(transport.requests.isEmpty())
        }
    }
    @Test fun regionalOptOutAndOldCountryWidePolicyRemainUnchanged() {
        val transport = regionalTransport()
        val optOut = HolidayService(transport, routingJson = regionalRouting()).fetch(regionalQuery("DE-BY", school = false))
        assertEquals(listOf("/PublicHolidays"), transport.requests.map { it.uri.path }); assertTrue(optOut.sources.isEmpty())
        for ((country, region) in listOf("PL" to "PL-MZ", "CZ" to "CZ-PR-1-5")) {
            val old = regionalTransport()
            val r = HolidayService(old, routingJson = regionalRouting()).fetch(regionalQuery(region, year = 2029, country = country))
            assertEquals(listOf("/PublicHolidays"), old.requests.map { it.uri.path })
            assertTrue(schoolRows(r).isEmpty()); assertEquals(listOf("unavailable"), r.sources.map { it.status })
        }
    }
}
