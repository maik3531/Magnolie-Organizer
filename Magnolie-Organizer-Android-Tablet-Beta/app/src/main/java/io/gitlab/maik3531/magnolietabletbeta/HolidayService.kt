package io.gitlab.maik3531.magnolietabletbeta

import java.net.URI
import java.net.URLEncoder
import java.nio.ByteBuffer
import java.nio.charset.CodingErrorAction
import java.text.Normalizer
import org.threeten.bp.LocalDate
import java.util.Locale
import java.util.concurrent.CancellationException
import org.json.JSONArray
import org.json.JSONObject
import org.json.JSONTokener

/** Safe codes only; provider payloads and network exception messages never reach the UI. */
class HolidayException(val code: String) : Exception(code)

/** Public data only, fixed HTTPS origin, no credentials or persistent/partial cache.
 * fetch blocks: use the dedicated network executor, never Android's main/store thread.
 */
class HolidayService(
    private val transport: BoundedHttpTransport = OkHttpBoundedTransport(),
    private val monotonicNanos: () -> Long = System::nanoTime
) {
    private var routingJson: String = OfficialHolidayCatalogData.routingJson
    internal constructor(transport: BoundedHttpTransport, routingJson: String,
        monotonicNanos: () -> Long = System::nanoTime) : this(transport, monotonicNanos) {
        this.routingJson = routingJson
    }
    data class Region(val code: String, val name: String)

    class Query(
        country: String, regions: List<Region> = emptyList(), years: List<Int>, includeSchool: Boolean,
        regionRequired: Boolean = false, language: String = "EN", val requestId: String? = null
    ) {
        val country: String
        val regions: List<Region>
        val years: List<Int>
        val includeSchool: Boolean
        val language: String
        val displayLanguage: String
        init {
            this.country = country.trim().uppercase(Locale.ROOT)
            if (country.length > 32 || !COUNTRY.matches(this.country) || years.isEmpty() || years.size > 256 ||
                years.toSet().size > 3 || years.any { it !in 1..9999 } || regions.size > 26 ||
                language.length > 128 || requestId != null && (requestId.isEmpty() || requestId.length > 256 || requestId.any { it < ' ' })) invalidQuery()
            this.regions = regions.map {
                val code = it.code.trim().uppercase(Locale.ROOT)
                if (it.code.length > 128 || !REGION.matches(code) || it.name.length > 256 || it.name.any { c -> c < ' ' }) invalidQuery()
                if (this.country == "AT" && code !in AUSTRIAN_PROVIDER_REGIONS) invalidQuery()
                if (this.country in OFFICIAL_REGIONS && code !in OFFICIAL_REGIONS.getValue(this.country)) invalidQuery()
                if (this.country in OfficialHolidayCatalogData.providerRegions &&
                    code !in OfficialHolidayCatalogData.providerRegions.getValue(this.country)) invalidQuery()
                Region(code, it.name.trim())
            }.distinctBy { it.code }.toList()
            if (this.country in OfficialHolidayCatalogData.exclusiveCountries && this.regions.size > 1) invalidQuery()
            this.years = years.distinct().sorted()
            this.includeSchool = includeSchool && (!regionRequired || this.regions.isNotEmpty())
            this.language = providerLanguage(language)
            this.displayLanguage = normalizedLanguage(language)
        }

        companion object {
            /** The bridge supplies the current saved UI language, never a remote URL. */
            fun fromMessage(message: JSONObject, language: String = "EN"): Query {
                val allowed = setOf("cmd", "land", "region", "regionen", "jahre", "ferien", "regionErforderlich", "requestId", "session", "revision")
                if (message.keys().asSequence().any { it !in allowed } || message.opt("cmd") != "feiertage") invalidQuery()
                for (key in listOf("session", "revision")) if (message.has(key) && message.opt(key) !is String) invalidQuery()
                fun string(key: String, default: String? = null): String = when (val value = message.opt(key)) {
                    null, JSONObject.NULL -> default ?: invalidQuery()
                    is String -> value
                    else -> invalidQuery()
                }
                fun boolean(key: String, default: Boolean): Boolean = when (val value = message.opt(key)) {
                    null -> default
                    is Boolean -> value
                    else -> invalidQuery()
                }
                val country = string("land")
                val selected = string("region", "")
                val rawRegions = when (val raw = message.opt("regionen")) {
                    null -> JSONArray()
                    is JSONArray -> raw
                    else -> invalidQuery()
                }
                if (rawRegions.length() > 26) invalidQuery()
                val regions = (0 until rawRegions.length()).map { index ->
                    when (val raw = rawRegions.get(index)) {
                        is JSONObject -> {
                            if (raw.keys().asSequence().any { it !in setOf("code", "name") }) invalidQuery()
                            Region(raw.opt("code") as? String ?: invalidQuery(), raw.opt("name") as? String ?: invalidQuery())
                        }
                        is JSONArray -> {
                            if (raw.length() != 2) invalidQuery()
                            Region(raw.opt(0) as? String ?: invalidQuery(), raw.opt(1) as? String ?: invalidQuery())
                        }
                        else -> invalidQuery()
                    }
                }
                val rawYears = message.opt("jahre") as? JSONArray ?: invalidQuery()
                if (rawYears.length() !in 1..256) invalidQuery()
                val years = (0 until rawYears.length()).map { index ->
                    // JSON booleans, numeric strings, fractions and overflow must not become years.
                    val raw = rawYears.get(index)
                    if (raw !is Int && raw !is Long) invalidQuery()
                    val number = (raw as Number).toLong()
                    if (number !in 1..9999) invalidQuery()
                    number.toInt()
                }
                val requestId = when (val raw = message.opt("requestId")) {
                    null, JSONObject.NULL -> null
                    is String -> raw
                    else -> invalidQuery()
                }
                return Query(country, if (selected.isNotBlank()) listOf(Region(selected, "")) else regions,
                    years, boolean("ferien", true), boolean("regionErforderlich", false), language, requestId)
            }
        }
    }

    data class Entry(
        val start: String, val end: String, val name: String, val kind: String, val country: String,
        val nationwide: Boolean, val regions: List<String>, val selectedRegions: List<String>,
        val regionNames: List<String>, val regionLabel: String,
        val providerType: String, val temporalScope: String, val comment: String,
        val sourceId: String = "", val sourceRevision: String = "", val sourceRecordId: String = "", val sourceScope: String = ""
    ) {
        /** OpenHolidays endDate is inclusive; do not add/subtract a day. */
        fun organizerValue(): JSONObject = JSONObject().put("von", start).put("bis", end).put("name", name)
            .put("art", kind).put("country", country).put("nationwide", nationwide)
            .put("regions", JSONArray(regions)).put("region", selectedRegions.joinToString(","))
            .put("regionName", regionLabel).put("providerType", providerType)
            .put("temporalScope", temporalScope).put("comment", comment)
            .also { if (sourceId.isNotEmpty()) it.put("sourceId", sourceId).put("sourceRevision", sourceRevision)
                .put("sourceRecordId", sourceRecordId).put("sourceScope", sourceScope) }
    }

    data class Coverage(val country: String, val region: String, val kind: String, val start: String, val end: String) {
        fun organizerValue(): JSONObject = JSONObject().put("country", country).put("region", region)
            .put("art", kind).put("von", start).put("bis", end)
    }

    data class SourceState(val country: String, val region: String, val kind: String, val year: Int,
        val sourceId: String, val sourceRevision: String, val status: String, val scope: String) {
        fun organizerValue(): JSONObject = JSONObject().put("country", country).put("region", region).put("art", kind)
            .put("year", year).put("sourceId", sourceId).put("sourceRevision", sourceRevision).put("status", status).put("scope", scope)
    }

    data class Result(val entries: List<Entry>, val years: List<Int>, val requestId: String?, val report: String,
        val coverage: List<Coverage> = emptyList(), val sources: List<SourceState> = emptyList()) {
        fun callbackValue(): JSONObject = JSONObject().put("feiertage", JSONArray(entries.map { it.organizerValue() }))
            .put("jahre", JSONArray(years)).put("bericht", report)
            .put("abrufbereiche", JSONArray(coverage.map { it.organizerValue() }))
            .put("quellen", JSONArray(sources.map { it.organizerValue() }))
            .also { if (requestId != null) it.put("requestId", requestId) }
    }

    private data class Key(val start: String, val end: String, val name: String, val kind: String,
        val providerType: String, val temporalScope: String, val comment: String, val nationwide: Boolean?,
        val sourceId: String = "", val sourceRevision: String = "", val sourceRecordId: String = "", val sourceScope: String = "",
        val sourceRegion: String = "")
    private class Group(val start: String, val end: String, val name: String, val kind: String,
        val providerType: String, val temporalScope: String, val comment: String,
        val sourceId: String = "", val sourceRevision: String = "", val sourceRecordId: String = "", val sourceScope: String = "") {
        var nationwide = false
        val regions = sortedSetOf<String>()
        val selected = sortedSetOf<String>()
        val names = sortedSetOf<String>()
        fun snapshot() = Group(start, end, name, kind, providerType, temporalScope, comment,
            sourceId, sourceRevision, sourceRecordId, sourceScope).also {
            it.nationwide = nationwide; it.regions.addAll(regions); it.selected.addAll(selected); it.names.addAll(names)
        }
    }

    private data class SourceProfile(val id: String, val revision: String, val scope: String, val kind: String,
        val requiresRegion: Boolean, val regions: Set<String>, val calendar: JSONObject)

    /** A managed kind never silently falls back to HTTP when every candidate is unavailable. */
    private class Routing(json: String, country: String) {
        private val sources: JSONObject
        val policies: Map<String, List<String>>
        val managedRegions: Map<String, Set<String>>
        val publicRegionAliases: Map<String, String>
        init {
            val root = try { JSONObject(json) } catch (_: Exception) { invalidResponse() }
            val version = root.opt("schemaVersion")
            if ((version !is Int && version !is Long) || (version as Number).toLong() != 1L) invalidResponse()
            sources = root.optJSONObject("sources") ?: invalidResponse()
            val values = root.optJSONArray("policies") ?: invalidResponse()
            if (sources.length() > 256 || values.length() > 256) invalidResponse()
            val aliases = if (root.has("publicRegionAliases"))
                root.optJSONObject("publicRegionAliases") ?: invalidResponse() else JSONObject()
            val publicAliases = mutableMapOf<String, String>()
            for (territory in aliases.keys()) {
                if (!COUNTRY.matches(territory)) invalidResponse()
                val mappings = aliases.optJSONObject(territory) ?: invalidResponse()
                for (selectedRegion in mappings.keys()) {
                    val publicRegion = mappings.opt(selectedRegion) as? String ?: invalidResponse()
                    val pattern = Regex("^" + territory + "-[A-Z0-9-]{1,60}$")
                    if (!pattern.matches(selectedRegion) || !pattern.matches(publicRegion) ||
                        selectedRegion == publicRegion || mappings.has(publicRegion)) invalidResponse()
                    if (territory == country) publicAliases[selectedRegion] = publicRegion
                }
            }
            publicRegionAliases = publicAliases
            val selected = mutableMapOf<String, List<String>>()
            val regional = mutableMapOf<String, Set<String>>()
            for (index in 0 until values.length()) {
                val policy = values.optJSONObject(index) ?: invalidResponse()
                val policyCountry = policy.opt("country") as? String ?: invalidResponse()
                val kind = policy.opt("art") as? String ?: invalidResponse()
                val candidates = policy.optJSONArray("sources") ?: invalidResponse()
                if (!COUNTRY.matches(policyCountry) || kind !in setOf("public-holiday", "school-holiday") ||
                    candidates.length() !in 1..32) invalidResponse()
                val ids = (0 until candidates.length()).map {
                    val id = candidates.opt(it) as? String ?: invalidResponse()
                    if (!SOURCE_ID.matches(id)) invalidResponse()
                    id
                }
                if (ids.toSet().size != ids.size) invalidResponse()
                if (policyCountry == country) {
                    if (kind in selected) invalidResponse()
                    if (policy.has("managedRegions")) {
                        val owned = policy.optJSONArray("managedRegions") ?: invalidResponse()
                        if (kind != "school-holiday" || owned.length() == 0) invalidResponse()
                        val pattern = Regex("^" + country + "-[A-Z0-9-]{1,60}$")
                        val codes = mutableSetOf<String>()
                        for (i in 0 until owned.length()) {
                            val code = owned.opt(i) as? String ?: invalidResponse()
                            if (!pattern.matches(code) || !codes.add(code)) invalidResponse()
                        }
                        for (id in ids) {
                            val profile = sources.optJSONObject(id) ?: invalidResponse()
                            val areas = profile.optJSONArray("regions") ?: invalidResponse()
                            if (profile.opt("requiresRegion") != true || areas.length() == 0 ||
                                (0 until areas.length()).any { (areas.opt(it) as? String)?.let(codes::contains) != true }) invalidResponse()
                        }
                        regional[kind] = codes
                    }
                    selected[kind] = ids
                }
            }
            policies = selected
            managedRegions = regional
        }
        // Ownership survives blocked sources and unpublished years.
        fun owns(kind: String, region: String): Boolean {
            if (kind !in policies) return false
            val owned = managedRegions[kind] ?: return true
            return region.isEmpty() || region in owned
        }
        fun source(country: String, kind: String, region: String, year: Int): SourceProfile? {
            for (id in policies[kind].orEmpty()) {
                val raw = sources.optJSONObject(id) ?: continue
                if (raw.opt("status") != "verified") continue
                val sourceCountry = raw.opt("country") as? String ?: invalidResponse()
                val sourceKind = raw.opt("art") as? String ?: invalidResponse()
                val revision = raw.opt("revision") as? String ?: invalidResponse()
                val scope = raw.opt("scope") as? String ?: invalidResponse()
                val reviewedOn = raw.opt("reviewedOn") as? String ?: invalidResponse()
                val requiresRegion = raw.opt("requiresRegion") as? Boolean ?: invalidResponse()
                if (raw.opt("provider") != "official-catalog" || !COUNTRY.matches(sourceCountry) ||
                    sourceKind !in setOf("public-holiday", "school-holiday") || !SOURCE_REVISION.matches(revision) ||
                    !SOURCE_ID.matches(scope) || !validDate(reviewedOn)) invalidResponse()
                val areaValues = raw.optJSONArray("regions") ?: invalidResponse()
                val regions = (0 until areaValues.length()).map {
                    val code = areaValues.opt(it) as? String ?: invalidResponse()
                    if (!REGION.matches(code) || !code.startsWith(sourceCountry + "-")) invalidResponse()
                    code
                }.toSet()
                if (regions.size != areaValues.length()) invalidResponse()
                val yearValues = raw.optJSONArray("years") ?: invalidResponse()
                if (yearValues.length() == 0) invalidResponse()
                val years = (0 until yearValues.length()).map {
                    val value = yearValues.opt(it)
                    if ((value !is Int && value !is Long) || (value as Number).toLong() !in 1900L..2200L) invalidResponse()
                    (value as Number).toInt()
                }.toSet()
                val calendar = raw.optJSONObject("calendar") ?: invalidResponse()
                if (sourceCountry != country || sourceKind != kind || year !in years ||
                    requiresRegion && region.isEmpty() || region.isNotEmpty() && region !in regions) continue
                return SourceProfile(id, revision, scope, kind, requiresRegion, regions, calendar)
            }
            return null
        }
    }

    fun fetch(query: Query, cancellation: DavCancellation = DavCancellation()): Result {
        val started = monotonicNanos()
        fun remainingMillis(): Long {
            cancellation.check()
            val elapsed = (monotonicNanos() - started) / 1_000_000
            if (elapsed < 0 || elapsed >= TOTAL_TIMEOUT_MILLIS) throw HolidayException("holiday_timeout")
            return TOTAL_TIMEOUT_MILLIS - elapsed
        }
        // A recognized finite catalog never falls back to another provider for
        // an unpublished year. Preserve cancellation/deadline checks offline.
        if (query.country in OFFICIAL_REGIONS) {
            val result = officialResult(query) { remainingMillis() }
            remainingMillis()
            return result
        }
        val routing = Routing(routingJson, query.country)
        val selections: List<Region?> = if (query.regions.isEmpty()) listOf(null) else query.regions
        // Refs #854: OpenHolidays school groups are not administrative subdivisions.
        val schoolGroups = when (query.country) {
            "BE" -> setOf("BE-DE", "BE-FR", "BE-NL")
            "NL" -> setOf("NL-NO", "NL-MI", "NL-ZU")
            else -> emptySet()
        }
        val groupSelection = query.regions.any { it.code in schoolGroups }
        if (groupSelection && query.regions.any { it.code !in schoolGroups }) invalidQuery()
        val kinds = if (query.includeSchool) listOf("PublicHolidays" to "public-holiday", "SchoolHolidays" to "school-holiday")
            else listOf("PublicHolidays" to "public-holiday")
        val groups = linkedMapOf<Key, Group>()
        val coverage = mutableListOf<Coverage>()
        val sources = mutableListOf<SourceState>()
        val onlineFailures = mutableListOf<HolidayException>()
        val mixedSources = kinds.any { it.second in routing.policies }
        var receivedBytes = 0
        for (year in query.years) for ((endpoint, kind) in kinds) for (region in
            if (groupSelection && kind == "public-holiday") listOf(null) else selections) {
            remainingMillis()
            if (routing.owns(kind, region?.code.orEmpty())) {
                val source = routing.source(query.country, kind, region?.code.orEmpty(), year)
                if (source == null) {
                    sources.add(SourceState(query.country, region?.code.orEmpty(), kind, year, "", "", "unavailable", ""))
                } else {
                    val part = Query(query.country, region?.let { listOf(it) }.orEmpty(), listOf(year),
                        kind == "school-holiday", language = query.displayLanguage)
                    val result = officialResult(part, source) { remainingMillis() }
                    for (entry in result.entries) {
                        val key = Key(entry.start, entry.end, entry.name, entry.kind, entry.providerType, entry.temporalScope,
                            entry.comment, entry.nationwide, entry.sourceId, entry.sourceRevision, entry.sourceRecordId,
                            entry.sourceScope, entry.selectedRegions.joinToString(","))
                        val group = groups.getOrPut(key) { Group(entry.start, entry.end, entry.name, entry.kind,
                            entry.providerType, entry.temporalScope, entry.comment, entry.sourceId, entry.sourceRevision,
                            entry.sourceRecordId, entry.sourceScope) }
                        group.nationwide = entry.nationwide; group.regions.addAll(entry.regions)
                        group.selected.addAll(entry.selectedRegions); group.names.addAll(entry.regionNames)
                        if (groups.size > 20_000) throw HolidayException("holiday_response_too_large")
                    }
                    coverage.addAll(result.coverage)
                    sources.add(SourceState(query.country, region?.code.orEmpty(), kind, year, source.id,
                        source.revision, if (result.entries.isEmpty()) "unavailable" else "verified", source.scope))
                }
                continue
            }
            // Refs #864/#865: hold the known incorrect Polish school calendar years.
            if (kind == "school-holiday" && query.country == "PL" && year in 2026..2027) continue
            val selectedCode = region?.code.orEmpty()
            val regionalLegacy = kind in routing.managedRegions
            val queryRegionCode = if (kind == "public-holiday")
                routing.publicRegionAliases[selectedCode] ?: selectedCode else selectedCode
            val groupScope = kind == "school-holiday" && schoolGroups.isNotEmpty() && (groupSelection || region == null)
            val remaining = remainingMillis()
            val fields = linkedMapOf("countryIsoCode" to query.country, "languageIsoCode" to query.language,
                "validFrom" to "%04d-01-01".format(Locale.ROOT, year), "validTo" to "%04d-12-31".format(Locale.ROOT, year))
            if (region != null) fields[if (groupScope) "groupCode" else "subdivisionCode"] = if (query.country == "AT")
                AUSTRIAN_PROVIDER_REGIONS.getValue(queryRegionCode) else queryRegionCode
            val uri = URI("https://openholidaysapi.org/$endpoint?" + fields.entries.joinToString("&") {
                URLEncoder.encode(it.key, "UTF-8") + "=" + URLEncoder.encode(it.value, "UTF-8")
            })
            val previousGroups = if (mixedSources) groups.mapValues { it.value.snapshot() } else null
            val previousCoverageCount = coverage.size
            try {
                val response = try {
                    transport.send(BoundedHttpRequest(uri, headers = mapOf("Accept" to "application/json",
                        "User-Agent" to "Magnolie-Organizer-Android-Tablet/2.0.30"),
                        timeoutMillis = minOf(20_000, remaining), maxResponseBytes = RESPONSE_BYTES), cancellation)
                } catch (error: CancellationException) { throw error }
                  catch (error: Exception) {
                      cancellation.check()
                      throw HolidayException(when {
                          error is DavException && error.code == "timeout" || error is java.io.InterruptedIOException -> "holiday_timeout"
                          error is DavException && error.code == "response_too_large" -> "holiday_response_too_large"
                          error is HolidayException && error.code in setOf("holiday_timeout", "holiday_response_too_large") -> error.code
                          else -> "holiday_transport_error"
                      })
                  }
                remainingMillis()
                receivedBytes += response.body.size
                if (response.body.size > RESPONSE_BYTES || receivedBytes > TOTAL_BYTES) throw HolidayException("holiday_response_too_large")
                if (response.status != 200) throw HolidayException("holiday_http_error")
                val rows = parse(response.body) { remainingMillis() }
                if (rows.length() > 10_000) throw HolidayException("holiday_response_too_large")
                // #860: empty HTTP-200 responses may mean that a year is unpublished;
                // they cannot authorize deletion of the existing holiday cache.
                // Unfiltered Czech school responses also cannot certify every district.
                var complete = !regionalLegacy && rows.length() > 0 && !(query.country == "CZ" && region == null && kind == "school-holiday")
                val observedGroups = mutableSetOf<String>()
                for (index in 0 until rows.length()) {
                    remainingMillis()
                    val row = rows.opt(index) as? JSONObject ?: invalidResponse()
                    val start = (row.opt("startDate") as? String ?: invalidResponse()).trim().take(10)
                    val end = when (val raw = row.opt("endDate")) {
                        null, JSONObject.NULL -> start
                        is String -> raw.trim().take(10).ifEmpty { start }
                        else -> invalidResponse()
                    }
                    val name = title(row.opt("name"), query.language)
                    if (!validDate(start) || !validDate(end) || end < start || name.isEmpty() || name.length > 1024) invalidResponse()
                    // Refs #860: preserve bank/optional holidays, half-days and
                    // school boundary markers rather than claiming full-day leave.
                    val allowedTypes = if (kind == "public-holiday") setOf("Public", "Bank", "Optional")
                        else setOf("School", "BackToSchool", "EndOfLessons")
                    val providerType = if (row.has("type")) row.opt("type") else if (kind == "public-holiday") "Public" else "School"
                    val temporalScope = if (row.has("temporalScope")) row.opt("temporalScope") else "FullDay"
                    if (providerType !is String || providerType !in allowedTypes || temporalScope !is String ||
                        temporalScope !in setOf("FullDay", "HalfDay")) { complete = false; continue }
                    val rawComment = row.opt("comment")
                    if (row.has("comment") && rawComment !is String && rawComment !is JSONArray) { complete = false; continue }
                    if (rawComment is JSONArray && (rawComment.length() > 256 || (0 until rawComment.length()).any { index ->
                        val value = rawComment.opt(index) as? JSONObject
                        value == null || value.opt("text") !is String || (value.has("language") && value.opt("language") !is String)
                    })) { complete = false; continue }
                    val comment = if (rawComment == null) "" else try { title(rawComment, query.language) }
                        catch (_: HolidayException) { complete = false; continue }
                    if (comment.length > 4096) { complete = false; continue }
                    // Refs #855: tolerated metadata must not authorize cache deletion.
                    val rawNationwide = row.opt("nationwide")
                    val rawEnd = row.opt("endDate")
                    if (rawNationwide !is Boolean || rawEnd !is String || rawEnd.isBlank()) complete = false
                    if (end < fields.getValue("validFrom") || start > fields.getValue("validTo")) complete = false
                    val rawNames = row.opt("name")
                    if (rawNames is JSONArray && (0 until rawNames.length()).any { index ->
                        val value = rawNames.opt(index) as? JSONObject
                        value == null || value.opt("text") !is String || (value.has("language") && value.opt("language") !is String)
                    }) complete = false
                    val nationwide = row.opt("nationwide") == true
                    val scopes = sortedSetOf<String>()
                    if (row.has("subdivisions") && row.opt("subdivisions") !is JSONArray) complete = false
                    when (val subdivisions = row.opt("subdivisions")) {
                        null, JSONObject.NULL -> Unit
                        is JSONArray -> {
                            if (subdivisions.length() > 256) invalidResponse()
                            for (i in 0 until subdivisions.length()) {
                                remainingMillis()
                                val raw = subdivisions.opt(i) as? JSONObject ?: invalidResponse()
                                val providerCode = (raw.opt("code") as? String ?: invalidResponse()).trim().uppercase(Locale.ROOT)
                                val code = if (query.country == "AT") AUSTRIAN_ISO_REGIONS[providerCode] ?: providerCode else providerCode
                                if (!REGION.matches(code)) invalidResponse()
                                if (query.country == "AT" && code !in AUSTRIAN_PROVIDER_REGIONS) complete = false
                                scopes.add(code)
                            }
                        }
                        else -> invalidResponse()
                    }
                    if (groupScope) {
                        // Refs #857: the provider expands explicit groups into their
                        // administrative subdivisions; preserve the school identities.
                        if (row.has("regionalScope") && row.opt("regionalScope") !in setOf("National", "Regional", "Local")) complete = false
                        val rawGroups = row.opt("groups")
                        val codes = sortedSetOf<String>()
                        if (rawGroups != null) {
                            if (rawGroups !is JSONArray || rawGroups.length() > 256) { complete = false; continue }
                            var validGroups = true
                            for (i in 0 until rawGroups.length()) {
                                remainingMillis()
                                val code = (rawGroups.opt(i) as? JSONObject)?.opt("code") as? String
                                if (code == null || code !in schoolGroups) { validGroups = false; break }
                                codes.add(code)
                            }
                            if (!validGroups) { complete = false; continue }
                        }
                        val hasSubdivisions = scopes.isNotEmpty()
                        if ((row.has("subdivisions") && row.opt("subdivisions") !is JSONArray) ||
                            scopes.any { !it.startsWith(query.country + "-") }) { complete = false; continue }
                        // Local/subdivision-only rows may remain in a country query,
                        // but cannot establish coverage of a whole school group.
                        if (row.opt("regionalScope") == "Local" || (codes.isEmpty() && hasSubdivisions)) {
                            complete = false
                            if (region != null || nationwide || !hasSubdivisions) continue
                        } else {
                            if (nationwide) {
                                if (codes.isNotEmpty() && codes != schoolGroups) { complete = false; continue }
                            } else if (codes.isEmpty() || (region != null && region.code !in codes)) {
                                complete = false; continue
                            }
                            scopes.clear()
                            scopes.addAll(codes)
                            observedGroups.addAll(codes)
                        }
                    }
                    if (regionalLegacy) {
                        // A sibling may retain positive, exactly applicable rows, never
                        // nationwide or replacement authority. Do not invent missing geography.
                        if (selectedCode.isEmpty() || rawNationwide !is Boolean ||
                            end < fields.getValue("validFrom") || start > fields.getValue("validTo") ||
                            scopes.any { !it.startsWith(query.country + "-") } ||
                            (!nationwide && selectedCode !in scopes)) continue
                        scopes.clear(); scopes.add(selectedCode)
                    }
                    val key = Key(start, end, normalizedName(name), kind, providerType, temporalScope, comment, null,
                        sourceRegion = if (regionalLegacy) selectedCode else "")
                    val group = groups.getOrPut(key) { Group(start, end, name, kind, providerType, temporalScope, comment) }
                    if (scopes.any { "-" in it && !it.startsWith(query.country + "-") }) complete = false
                    if (!nationwide && region == null && scopes.isEmpty()) complete = false
                    if (!nationwide && region != null && scopes.isNotEmpty() && scopes.none {
                        val code = if ("-" in it || it == query.country) it else query.country + "-" + it
                        code == queryRegionCode || code.startsWith(queryRegionCode + "-") || queryRegionCode.startsWith(code + "-")
                    }) complete = false
                    if (region != null) {
                        group.selected.add(region.code)
                        if (region.name.isNotEmpty()) group.names.add(region.name)
                        if (!groupScope && !nationwide && scopes.isEmpty()) scopes.add(queryRegionCode)
                    }
                    group.nationwide = !regionalLegacy && (group.nationwide || nationwide)
                    group.regions.addAll(scopes)
                    if (groups.size > 20_000) throw HolidayException("holiday_response_too_large")
                }
                if (groupScope && !observedGroups.containsAll(if (region == null) schoolGroups else setOf(region.code))) complete = false
                if (complete) coverage.add(Coverage(query.country, region?.code.orEmpty(), kind,
                    fields.getValue("validFrom"), fields.getValue("validTo")))
            } catch (error: CancellationException) { throw error }
              catch (error: HolidayException) {
                remainingMillis()
                if (!mixedSources || previousGroups == null || error.code in setOf("holiday_timeout", "holiday_response_too_large")) throw error
                groups.clear(); groups.putAll(previousGroups)
                coverage.subList(previousCoverageCount, coverage.size).clear()
                sources.add(SourceState(query.country, region?.code.orEmpty(), kind, year, "openholidays", "", "failed", ""))
                onlineFailures.add(error)
              }
        }
        if (groups.values.none { it.sourceId.isNotEmpty() } && onlineFailures.isNotEmpty()) throw onlineFailures.first()
        val allNames = query.regions.map { it.name }.filter { it.isNotEmpty() }.toSet()
        val entries = groups.values.map { group ->
            remainingMillis()
            val label = when {
                query.regions.size <= 1 || group.names.isEmpty() -> group.names.firstOrNull().orEmpty()
                groupSelection -> group.names.joinToString(", ")
                group.names == allNames -> if (query.language == "DE") {
                    if (query.country == "CH") "alle Kantone" else "alle Bundesländer"
                } else if (query.country == "CH") "all cantons" else "all states"
                group.names.size > allNames.size / 2 -> (if (query.language == "DE") "alle außer " else "all except ") +
                    allNames.subtract(group.names).sorted().joinToString(", ")
                else -> group.names.joinToString(", ")
            }
            Entry(group.start, group.end, group.name + if (query.regions.size > 1 && label.isNotEmpty()) " ($label)" else "",
                group.kind, query.country, group.nationwide, group.regions.toList(), group.selected.toList(), group.names.toList(), label,
                group.providerType, group.temporalScope, group.comment,
                group.sourceId, group.sourceRevision, group.sourceRecordId, group.sourceScope)
        }.sortedWith(compareBy({ it.start }, { it.name }, { it.kind }, { it.providerType }, { it.temporalScope }, { it.comment },
            { it.sourceId }, { it.sourceRecordId }, { it.selectedRegions.joinToString(",") }))
        remainingMillis()
        return Result(entries, query.years, query.requestId, report(entries, query), coverage.toList(), sources.toList())
    }

    companion object {
        private val COUNTRY = Regex("^[A-Z]{2}$")
        private val REGION = Regex("^[A-Z0-9-]{1,64}$")
        private val SOURCE_ID = Regex("^[A-Za-z0-9._:-]{1,128}$")
        private val SOURCE_REVISION = Regex("^[a-f0-9]{64}$")
        // Refs #860: US-FED is the federal-employee calendar, not a claim that
        // every US worker or state observes these dates.
        private val OFFICIAL_REGIONS = OfficialHolidayCatalogData.regions
        // Refs #860: use the UI language independently of the holiday country.
        // OpenHolidays /Languages (2026-11-29); unavailable UI languages use EN.
        private val PROVIDER_LANGUAGES = setOf(
            "BE", "BG", "CA", "CS", "DE", "EN", "ES", "ET", "EU", "FR", "GA", "GL", "HR", "HU", "IT",
            "LB", "LT", "LV", "MT", "NL", "PL", "PT", "RM", "RO", "RU", "SK", "SL", "SQ", "SR", "SV")
        private fun normalizedLanguage(language: String): String {
            val normalized = language.trim().uppercase(Locale.ROOT)
            // Native callers resolve system first; preserve the legacy direct-call default.
            if (normalized == "SYSTEM") return "DE"
            return normalized.split('-', '_', '.', '@').first()
        }
        private fun providerLanguage(language: String): String {
            val primary = normalizedLanguage(language)
            return if (primary in PROVIDER_LANGUAGES) primary else "EN"
        }
        // Refs #856: official OpenHolidays /Subdivisions (AT), verified 2026-11-28.
        // Only the HTTP boundary uses provider codes; settings and cache stay ISO.
        private val AUSTRIAN_PROVIDER_REGIONS = mapOf("AT-1" to "AT-BL", "AT-2" to "AT-KÄ",
            "AT-3" to "AT-NÖ", "AT-4" to "AT-OÖ", "AT-5" to "AT-SB", "AT-6" to "AT-SM",
            "AT-7" to "AT-TI", "AT-8" to "AT-VA", "AT-9" to "AT-WI")
        private val AUSTRIAN_ISO_REGIONS = AUSTRIAN_PROVIDER_REGIONS.entries.associate { (iso, provider) -> provider to iso }
        private val DATE = Regex("^[0-9]{4}-[0-9]{2}-[0-9]{2}$")
        private const val RESPONSE_BYTES = 2 * 1024 * 1024
        private const val TOTAL_BYTES = 16 * 1024 * 1024
        private const val TOTAL_TIMEOUT_MILLIS = 90_000L
        private fun invalidQuery(): Nothing = throw HolidayException("holiday_invalid_query")
        private fun invalidResponse(): Nothing = throw HolidayException("holiday_invalid_response")
        private fun validDate(value: String): Boolean = DATE.matches(value) && !value.startsWith("0000") &&
            try { LocalDate.parse(value); true } catch (_: Exception) { false }
        private fun normalizedName(value: String): String = Normalizer.normalize(value, Normalizer.Form.NFKD)
            .replace("ß", "ss").replace(Regex("\\p{M}"), "").lowercase(Locale.ROOT).trim().replace(Regex("\\s+"), " ")
        private fun title(value: Any?, language: String): String {
            if (value is String) return value.trim()
            val names = value as? JSONArray ?: invalidResponse()
            if (names.length() > 256) invalidResponse()
            var fallback = ""
            var english = ""
            for (i in 0 until names.length()) {
                val item = names.opt(i) as? JSONObject ?: invalidResponse()
                val text = (item.opt("text") as? String ?: invalidResponse()).trim()
                if (text.isEmpty()) continue
                if (fallback.isEmpty()) fallback = text
                val code = (item.opt("language") as? String)?.uppercase(Locale.ROOT)
                if (code == language) return text
                if (code == "EN" && english.isEmpty()) english = text
            }
            return english.ifEmpty { fallback }
        }
        private fun parse(data: ByteArray, checkpoint: () -> Unit): JSONArray {
            try {
                checkpoint()
                val text = Charsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
                    .onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(data)).toString()
                // Bound JSON recursion before Android's recursive JSONTokener sees provider input.
                var depth = 0; var quoted = false; var escaped = false
                for ((index, char) in text.withIndex()) {
                    if (index % 4096 == 0) checkpoint()
                    if (quoted) {
                        if (escaped) escaped = false else if (char == '\\') escaped = true else if (char == '"') quoted = false
                    } else when (char) {
                        '"' -> quoted = true
                        '{', '[' -> { depth++; if (depth > 32) invalidResponse() }
                        '}', ']' -> { depth--; if (depth < 0) invalidResponse() }
                    }
                }
                if (quoted || depth != 0 || text.trimStart().firstOrNull() !in listOf('[', '{')) invalidResponse()
                val tokener = JSONTokener(text)
                val document = tokener.nextValue()
                checkpoint()
                if (tokener.nextClean() != '\u0000') invalidResponse()
                return when (document) {
                    is JSONArray -> document
                    is JSONObject -> document.opt("data") as? JSONArray ?: invalidResponse()
                    else -> invalidResponse()
                }
            } catch (error: CancellationException) { throw error }
              catch (error: HolidayException) { throw error }
              catch (_: Exception) { invalidResponse() }
        }

        /** Positive school dates do not imply a complete calendar-year scope. */
        private fun officialResult(query: Query, source: SourceProfile? = null, checkpoint: () -> Unit): Result {
            checkpoint()
            val calendar: JSONObject
            val expectedRegions: Set<String>
            if (source != null) {
                calendar = source.calendar; expectedRegions = source.regions
            } else {
                val root = try { JSONObject(OfficialHolidayCatalogData.json) } catch (_: Exception) { invalidResponse() }
                val version = root.opt("schemaVersion")
                if ((version !is Int && version !is Long) || (version as Number).toLong() != 2L) invalidResponse()
                calendar = root.optJSONObject("countries")?.optJSONObject(query.country) ?: invalidResponse()
                expectedRegions = OFFICIAL_REGIONS[query.country] ?: invalidResponse()
            }
            val knownRegions = calendar.optJSONArray("regions") ?: invalidResponse()
            val codes = (0 until knownRegions.length()).map { knownRegions.opt(it) as? String ?: invalidResponse() }.toSet()
            if (codes != expectedRegions) invalidResponse()
            fun years(key: String): Set<Int> {
                val values = calendar.optJSONArray(key) ?: invalidResponse()
                return (0 until values.length()).map {
                    val value = values.opt(it)
                    if ((value !is Int && value !is Long) || (value as Number).toLong() !in 1900L..2200L) invalidResponse()
                    (value as Number).toInt()
                }.toSet()
            }
            fun coverageMap(prefix: String): Map<String, Set<Int>> {
                val available = years(prefix + "Years")
                val scopes = calendar.optJSONObject(prefix + "Coverage") ?: invalidResponse()
                return scopes.keys().asSequence().associateWith { scope ->
                    if (scope.isNotEmpty() && scope !in expectedRegions) invalidResponse()
                    val values = scopes.optJSONArray(scope) ?: invalidResponse()
                    (0 until values.length()).map { index ->
                        val value = values.opt(index)
                        if ((value !is Int && value !is Long) || (value as Number).toLong() !in 1900L..2200L ||
                            (value as Number).toInt() !in available) invalidResponse()
                        (value as Number).toInt()
                    }.toSet()
                }
            }
            val publicYears = coverageMap("public")
            val schoolYears = coverageMap("school")
            fun localized(row: JSONObject, singular: String, plural: String): String {
                val canonical = row.opt(singular) as? String ?: invalidResponse()
                if (canonical.length > 4096) invalidResponse()
                val choices = mutableMapOf<String, String>()
                if (row.has(plural)) {
                    val translations = row.optJSONObject(plural) ?: invalidResponse()
                    for (key in translations.keys()) {
                        val text = translations.opt(key) as? String ?: invalidResponse()
                        if (text.length > 4096) invalidResponse()
                        choices[key.uppercase(Locale.ROOT)] = text.trim()
                    }
                }
                return choices[query.displayLanguage]?.takeIf { it.isNotEmpty() }
                    ?: choices["EN"]?.takeIf { it.isNotEmpty() } ?: canonical.trim()
            }
            val rows = calendar.optJSONArray("entries") ?: invalidResponse()
            if (rows.length() > 20_000) invalidResponse()
            val groups = linkedMapOf<Key, Group>()
            val sourceRecords = mutableSetOf<String>()
            for (index in 0 until rows.length()) {
                checkpoint()
                val row = rows.optJSONObject(index) ?: invalidResponse()
                val start = row.opt("von") as? String ?: invalidResponse()
                val end = row.opt("bis") as? String ?: invalidResponse()
                if (!validDate(start) || !validDate(end) || end < start || row.opt("country") != query.country) invalidResponse()
                val kind = row.opt("art") as? String ?: invalidResponse()
                val providerType = row.opt("providerType") as? String ?: invalidResponse()
                val temporalScope = row.opt("temporalScope") as? String ?: invalidResponse()
                val allowedTypes = when (kind) {
                    "public-holiday" -> setOf("Public", "Bank", "Optional", "Observance")
                    "school-holiday" -> setOf("School", "BackToSchool", "EndOfLessons")
                    else -> invalidResponse()
                }
                if (providerType !in allowedTypes || temporalScope !in setOf("FullDay", "HalfDay", "PartDay")) invalidResponse()
                val recordId = if (source == null) "" else {
                    val id = row.opt("sourceRecordId") as? String ?: invalidResponse()
                    if (kind != source.kind || !SOURCE_ID.matches(id) || !sourceRecords.add(id)) invalidResponse()
                    id
                }
                val nationwide = row.opt("nationwide") as? Boolean ?: invalidResponse()
                val scopes = row.optJSONArray("regions") ?: invalidResponse()
                val regions = (0 until scopes.length()).map {
                    val code = scopes.opt(it) as? String ?: invalidResponse()
                    if (code !in expectedRegions) invalidResponse()
                    code
                }.toSet()
                if (nationwide && regions.isNotEmpty() && !(source?.requiresRegion == true && regions == expectedRegions) ||
                    !nationwide && regions.isEmpty()) invalidResponse()
                val name = localized(row, "name", "names")
                val comment = localized(row, "comment", "comments")
                if (name.isEmpty() || name.length > 1024) invalidResponse()
                if (kind == "school-holiday" && !query.includeSchool || query.years.none {
                    start <= "%04d-12-31".format(Locale.ROOT, it) && end >= "%04d-01-01".format(Locale.ROOT, it)
                }) continue
                val selected = query.regions.filter { nationwide || it.code in regions }
                if (query.regions.isNotEmpty() && selected.isEmpty()) continue
                val boundToSelection = source?.requiresRegion == true
                if (boundToSelection && selected.size != 1) invalidResponse()
                val effectiveNationwide = if (boundToSelection) false else nationwide
                val effectiveRegions = if (boundToSelection) selected.map { it.code }.toSet() else regions
                val key = Key(start, end, name, kind, providerType, temporalScope, comment, effectiveNationwide,
                    source?.id.orEmpty(), source?.revision.orEmpty(), recordId, source?.scope.orEmpty(),
                    if (boundToSelection) selected.single().code else "")
                val group = groups.getOrPut(key) { Group(start, end, name, kind, providerType, temporalScope, comment,
                    source?.id.orEmpty(), source?.revision.orEmpty(), recordId, source?.scope.orEmpty()) }
                group.nationwide = effectiveNationwide
                group.regions.addAll(effectiveRegions)
                group.selected.addAll(selected.map { it.code })
                group.names.addAll(selected.map { it.name }.filter { it.isNotEmpty() })
            }
            val entries = groups.values.map { group ->
                Entry(group.start, group.end, group.name, group.kind, query.country, group.nationwide,
                    group.regions.toList(), group.selected.toList(), group.names.toList(), group.names.joinToString(", "),
                    group.providerType, group.temporalScope, group.comment,
                    group.sourceId, group.sourceRevision, group.sourceRecordId, group.sourceScope)
            }.sortedWith(compareBy({ it.start }, { it.name }, { it.kind }, { it.providerType }, { it.temporalScope }, { it.comment },
                { it.sourceId }, { it.sourceRecordId }, { it.selectedRegions.joinToString(",") }))
            val coverage = mutableListOf<Coverage>()
            val targets = query.regions.map { it.code }.ifEmpty { listOf("") }
            for (target in targets) {
                // Positive rows and available years do not certify replacement.
                for ((kind, byScope) in listOf("public-holiday" to publicYears, "school-holiday" to schoolYears)) {
                    if (source != null && kind != source.kind) continue
                    if (kind == "school-holiday" && !query.includeSchool) continue
                    val published = byScope[target] ?: emptySet()
                    for (year in query.years.filter { it in published }) {
                        coverage.add(Coverage(query.country, target, kind, "%04d-01-01".format(Locale.ROOT, year),
                            "%04d-12-31".format(Locale.ROOT, year)))
                    }
                }
            }
            checkpoint()
            return Result(entries, query.years, query.requestId, report(entries, query), coverage)
        }

        private fun report(entries: List<Entry>, query: Query): String {
            if (entries.isEmpty()) return if (query.language == "DE") "Der Dienst hat für diese Auswahl keine Einträge geliefert."
                else "The service returned no entries for this selection."
            val public = entries.count { it.kind == "public-holiday" && it.providerType == "Public" && it.temporalScope == "FullDay" }
            val school = entries.count { it.kind == "school-holiday" && it.providerType == "School" && it.temporalScope == "FullDay" }
            val information = entries.size - public - school
            val parts = mutableListOf<String>()
            if (public > 0) parts.add(if (query.language == "DE") "$public Feiertag${if (public == 1) "" else "e"}"
                else "$public public holiday${if (public == 1) "" else "s"}")
            if (school > 0) parts.add(if (query.language == "DE") "$school Ferienabschnitt${if (school == 1) "" else "e"}"
                else "$school holiday period${if (school == 1) "" else "s"}")
            if (information > 0) parts.add(if (query.language == "DE") "Zusätzliche Informationen: $information"
                else "Additional information: $information")
            return (if (query.language == "DE") "Abgerufen: " else "Retrieved: ") + parts.joinToString(", ") +
                " ${if (query.language == "DE") "für" else "for"} ${query.years.joinToString(", ")}."
        }
    }
}
