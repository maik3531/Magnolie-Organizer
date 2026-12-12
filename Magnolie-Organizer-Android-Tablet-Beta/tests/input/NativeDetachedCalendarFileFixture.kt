package io.gitlab.maik3531.magnolietabletbeta

import org.json.JSONArray
import org.json.JSONObject
import java.nio.ByteBuffer
import java.nio.charset.CodingErrorAction
import java.security.MessageDigest
import java.util.Locale

/** Refs #947: one input for the real SAF chain and its independently bounded oracle.
 *
 * Six separate wire UIDs cover every marker and both component orders in one
 * picker operation. Expectations below are fixed civil dates and identity bytes;
 * they are never obtained by decoding the file being checked.
 */
internal class NativeDetachedCalendarFileFixture(val token: String) {
    init { require(token.matches(Regex("[A-Za-z0-9-]{1,48}"))) }

    private data class Series(val uid: String, val marker: String, val reversed: Boolean, val number: Int)
    private val markers = listOf("X-MAGNOLIE-JAHRESTAG-TYP", "X-MAGNOLIE-TYP", "X-MAGNOLIE-TYPE-ID")
    private val series = markers.flatMapIndexed { index, marker ->
        listOf(false, true).map { reversed ->
            val number = index * 2 + if (reversed) 1 else 0
            Series("native-947-$token-$number@example.test", marker, reversed, number)
        }
    }
    val seriesUIDs: Set<String> = series.map { it.uid }.toSet()
    val appointmentCount = 18
    val annualUid = "native-947-$token-annual@example.test"
    val fileName = "native-947-$token.ics"
    val calendarName = "Synthetic issue 947 $token"

    /** Test setup before any page/session exists; never a product restore or ICS import.
     * Keep native revision, consent, alarm receipts and unrelated data unchanged.
     * The normal cold launch/save subsequently derives alarms from this empty book.
     */
    fun emptyCalendarEnvelope(original: JSONObject): JSONObject {
        val format = original.opt("format")
        check((format is Int || format is Long) && (format as Number).toLong() == 1L) { "Invalid native fixture envelope format" }
        check((original.opt("revision") as? String)?.isNotBlank() == true) { "Existing native fixture revision required" }
        check(original.opt("enabled") == false && original.opt("customEnabled") == false) { "Native fixture requires disabled notification consent" }
        check(original.opt("alarms") is JSONArray && original.opt("delivered") is JSONObject) { "Invalid native fixture alarm envelope" }
        val book = original.opt("data") as? JSONObject ?: error("Missing native fixture book")
        val version = book.opt("version")
        check((version is Int || version is Long) && (version as Number).toLong() == 6L) { "Invalid native fixture book version" }
        for (group in listOf("termine", "aufgaben", "kontakte", "notizen")) {
            val rows = book.opt(group) as? JSONArray ?: error("Missing native fixture collection $group")
            check((0 until rows.length()).all { rows.opt(it) is JSONObject }) { "Invalid native fixture collection $group" }
        }
        check(book.opt("einstellungen") is JSONObject && book.getJSONObject("einstellungen").length() > 0) { "Invalid native fixture settings" }
        check(!book.has("jahrestage") || book.opt("jahrestage") is JSONArray) { "Invalid native fixture anniversaries" }
        check(!book.has("icsImportSources") || book.opt("icsImportSources") is JSONObject) { "Invalid native fixture import sources" }
        validateData(book)
        // Validate depth, cycles, Unicode and the full envelope bound before
        // copying. Do not stringify/parse: Android JSON can narrow large Doubles.
        VaultJson.encode(original, MAX_BYTES)
        fun copy(value: Any?): Any = when (value) {
            null, JSONObject.NULL -> JSONObject.NULL
            is JSONObject -> JSONObject().also { result -> for (key in value.keys()) result.put(key, copy(value.get(key))) }
            is JSONArray -> JSONArray().also { result -> for (index in 0 until value.length()) result.put(copy(value.get(index))) }
            else -> value
        }
        return (copy(original) as JSONObject).also { envelope ->
            val empty = envelope.getJSONObject("data")
            for (group in listOf("termine", "aufgaben", "jahrestage")) empty.put(group, JSONArray())
            empty.put("icsImportSources", JSONObject())
        }
    }

    /** The preceding native calendar-files stage stores two deliberately sparse
     * legacy control rows. A real JSON restore's ordinary page startup fills
     * these known defaults. Keep the recovery file itself untouched and do not
     * use the product normalizer/restore transform to derive this expectation.
     */
    fun expectedOriginalAfterRestore(original: JSONObject): JSONObject {
        val expected = BookRestore.copy(original)
        fun control(group: String, key: String, prefix: String): JSONObject {
            val rows = expected.opt(group) as? JSONArray ?: error("Missing original legacy collection $group")
            val controls = (0 until rows.length()).map { index ->
                rows.opt(index) as? JSONObject ?: error("Invalid original legacy collection $group")
            }.filter { (it.opt(key) as? String)?.startsWith(prefix) == true }
            return controls.singleOrNull() ?: error("Expected one original legacy control in $group")
        }
        val task = control("aufgaben", "icsImportUid", "native-files-task-")
        val legacyToken = Regex("native-files-task-([0-9a-f]{8})").matchEntire(task.opt("icsImportUid") as? String ?: "")
            ?.groupValues?.get(1) ?: error("Invalid original legacy task UID")
        val legacy = NativeCalendarFileFixture(legacyToken)
        fun identity(row: JSONObject) {
            check((row.opt("id") as? String)?.isNotBlank() == true &&
                (row.opt("uid") as? String)?.isNotBlank() == true) { "Missing original legacy local identity" }
            check(row.opt("icsQuelleId") == legacy.sourceId && row.opt("icsQuelleName") == legacy.calendarName) {
                "Changed original legacy source identity"
            }
        }
        identity(task)
        val priority = task.opt("prio")
        check(task.opt("titel") == "Synthetic calendar files task" && task.opt("faellig") == "2030-04-06" &&
            task.opt("faelligZeit") == "" && task.opt("startDatum") == "" && task.opt("startZeit") == "" &&
            (priority is Int || priority is Long) && (priority as Number).toLong() == 1L &&
            task.opt("sync") == false && task.opt("erledigt") == false && task.opt("icsSerienUid") == "") {
            "Changed original legacy task fields"
        }
        check(BookRestore.canonical(task.opt("icsRoundtrip")) ==
            BookRestore.canonical(JSONArray().put("DUE;VALUE=DATE:20300406"))) { "Changed original legacy task DUE" }
        val changed = task.opt("geaendert")
        check(changed is Number && changed.toDouble().isFinite() && changed.toDouble() > 0) {
            "Original legacy task requires its positive persisted modification time"
        }
        fun missingDefaults(row: JSONObject, defaults: Map<String, Any>) {
            for ((key, value) in defaults) {
                if (row.has(key)) check(BookRestore.canonical(row.get(key)) == BookRestore.canonical(value)) {
                    "Conflicting original legacy default $key"
                } else row.put(key, value)
            }
        }
        missingDefaults(task, linkedMapOf(
            "angelegt" to changed, "personalGeaendert" to changed,
            "personen" to JSONArray(), "icsZusatzTermine" to JSONArray(),
            "ursprungApp" to "", "vorlaufTage" to 0, "erinnerungsMinute" to 0,
            "vonTermin" to "", "kontaktId" to "", "herkunft" to "", "vonZweig" to "", "fremdId" to "", "delegiertAn" to ""
        ))

        val annual = control("jahrestage", "uid", "native-files-anniversary-")
        identity(annual)
        check(annual.opt("uid") == legacy.anniversaryUid && annual.opt("icsSerienUid") == legacy.anniversaryUid &&
            annual.opt("name") == "Synthetic calendar files anniversary" && annual.opt("datum") == "1980-02-29" &&
            annual.opt("typ") == "birthday" && annual.opt("jahrUnbekannt") == false) { "Changed original legacy annual control" }
        check(BookRestore.canonical(annual.opt("icsRoundtrip")) == BookRestore.canonical(JSONArray()
            .put("DTSTART;VALUE=DATE:19800229").put("RRULE:FREQ=YEARLY").put("X-MAGNOLIE-TYPE-ID:birthday"))) {
            "Changed original legacy annual date or type"
        }
        missingDefaults(annual, linkedMapOf("akzentFarbe" to "", "kontaktId" to ""))
        return expected
    }

    private val note = "Ausnahme für Änne – synthetischer Test"
    private val roles = listOf("master", "moved", "cancelled")

    val source: String = buildList {
        addAll(listOf("BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Magnolie Native Issue 947//EN",
            "X-WR-CALNAME:$calendarName", "X-ISSUE947-CALENDAR:preserve"))
        for (variant in series) {
            val components = listOf(
                listOf("BEGIN:VEVENT", "UID:${variant.uid}", "DTSTAMP:20261201T120000Z",
                    "DTSTART;VALUE=DATE:20261205", "DTEND;VALUE=DATE:20261206", "RRULE:FREQ=YEARLY",
                    "SUMMARY:Issue 947 ${variant.number} master", "CATEGORIES:ANNIVERSARY", "${variant.marker}:birthday",
                    "X-ISSUE947-OPAQUE;X-ROLE=master:preserve-master", "END:VEVENT"),
                listOf("BEGIN:VEVENT", "UID:${variant.uid}", "DTSTAMP:20261201T120000Z",
                    "RECURRENCE-ID;VALUE=DATE:20271205", "DTSTART;VALUE=DATE:20271207", "DTEND;VALUE=DATE:20271208",
                    "SUMMARY:Issue 947 ${variant.number} moved", "DESCRIPTION:Ausnahme für Änne – synthetischer Test",
                    "CATEGORIES:ANNIVERSARY", "${variant.marker}:birthday", "X-ISSUE947-OPAQUE;X-ROLE=moved:preserve-moved",
                    "BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER:-P1D", "DESCRIPTION:Synthetic issue 947 alarm", "END:VALARM", "END:VEVENT"),
                listOf("BEGIN:VEVENT", "UID:${variant.uid}", "DTSTAMP:20261201T120000Z",
                    "RECURRENCE-ID;VALUE=DATE:20281205", "DTSTART;VALUE=DATE:20281205", "DTEND;VALUE=DATE:20281206",
                    "SUMMARY:Issue 947 ${variant.number} cancelled", "STATUS:CANCELLED", "CATEGORIES:ANNIVERSARY",
                    "${variant.marker}:birthday", "X-ISSUE947-OPAQUE;X-ROLE=cancelled:preserve-cancelled", "END:VEVENT")
            )
            for (component in if (variant.reversed) components.reversed() else components) addAll(component)
        }
        addAll(listOf("BEGIN:VEVENT", "UID:$annualUid", "DTSTAMP:20261201T120000Z", "DTSTART;VALUE=DATE:19800229",
            "RRULE:FREQ=YEARLY", "SUMMARY:Issue 947 independent annual control", "X-MAGNOLIE-TYPE-ID:birthday",
            "X-ISSUE947-ANNUAL:preserve-annual", "END:VEVENT", "END:VCALENDAR"))
    }.joinToString("\r\n", postfix = "\r\n")
    val sourceSHA256 = sha256(source.toByteArray(Charsets.UTF_8))
    val sourceId = "ics:" + sha256("$fileName\n$calendarName".toByteArray(Charsets.UTF_8))

    // Independent SHA-256 golden suffixes for the literal identity keys
    // [{"VALUE":"DATE"},"20271205"] and [{"VALUE":"DATE"},"20281205"].
    // Do not call CalendarIdentity or the importer to calculate expectations.
    private fun expectedUID(variant: Series, role: String) = variant.uid + when (role) {
        "master" -> ""
        "moved" -> "-magnolie-instanz-5de2ecc82aea1c39"
        "cancelled" -> "-magnolie-instanz-d36b22ca5bca5e80"
        else -> error("Unknown fixture role")
    }

    private fun records(book: JSONObject, group: String): List<JSONObject> =
        book.getJSONArray(group).let { array -> (0 until array.length()).map { array.getJSONObject(it) } }
    private fun strings(array: JSONArray) = (0 until array.length()).map { array.getString(it) }
    private fun ownedSeries(row: JSONObject) = row.optString("icsSerienUid") in seriesUIDs ||
        series.any { variant -> roles.any { row.optString("uid") == expectedUID(variant, it) } }
    private fun ownedAnnual(row: JSONObject) = row.optString("uid") == annualUid || row.optString("icsSerienUid") == annualUid
    private fun propertyName(line: String) = line.substringBefore(':').substringBefore(';').uppercase(Locale.ROOT)

    /** Top-level properties and nested alarms are checked separately. */
    private fun topLevel(lines: List<String>): List<String> {
        val result = mutableListOf<String>()
        var alarm = false
        for (line in lines) when (line) {
            "BEGIN:VALARM" -> { check(!alarm) { "Nested or repeated open alarm" }; alarm = true }
            "END:VALARM" -> { check(alarm) { "Unmatched alarm ending" }; alarm = false }
            else -> {
                check(!line.startsWith("BEGIN:") && !line.startsWith("END:")) { "Unexpected nested component: $line" }
                if (!alarm) result.add(line)
            }
        }
        check(!alarm) { "Unclosed alarm" }
        return result
    }

    private fun assertProperties(lines: List<String>, variant: Series, role: String, wire: Boolean) {
        val label = "${variant.marker}/${variant.reversed}/$role"
        val top = topLevel(lines)
        fun exactly(name: String, expected: List<String>) {
            check(top.filter { propertyName(it) == name }.sorted() == expected.sorted()) { "$label: changed $name" }
        }
        if (wire) exactly("UID", listOf("UID:${variant.uid}"))
        exactly("RECURRENCE-ID", when (role) {
            "master" -> emptyList()
            "moved" -> listOf("RECURRENCE-ID;VALUE=DATE:20271205")
            else -> listOf("RECURRENCE-ID;VALUE=DATE:20281205")
        })
        exactly("DTSTART", listOf("DTSTART;VALUE=DATE:" + when (role) {
            "master" -> "20261205"; "moved" -> "20271207"; else -> "20281205"
        }))
        exactly("DTEND", listOf("DTEND;VALUE=DATE:" + when (role) {
            "master" -> "20261206"; "moved" -> "20271208"; else -> "20281206"
        }))
        exactly("RRULE", if (role == "master") listOf("RRULE:FREQ=YEARLY") else emptyList())
        exactly("EXDATE", if (role == "master") listOf("EXDATE;VALUE=DATE:20271205", "EXDATE;VALUE=DATE:20281205") else emptyList())
        exactly("RDATE", emptyList()); exactly("EXRULE", emptyList())
        exactly("STATUS", if (role == "cancelled") listOf("STATUS:CANCELLED") else emptyList())
        check(top.filter { propertyName(it) in markers } == listOf("${variant.marker}:birthday")) { "$label: changed anniversary marker" }
        exactly("X-ISSUE947-OPAQUE", listOf("X-ISSUE947-OPAQUE;X-ROLE=$role:preserve-$role"))
        if (wire || role != "master") exactly("SUMMARY", listOf("SUMMARY:Issue 947 ${variant.number} $role"))
        if (role == "moved") exactly("DESCRIPTION", listOf("DESCRIPTION:$note"))
        val alarmLines = mutableListOf<String>()
        var inAlarm = false
        for (line in lines) {
            if (line == "BEGIN:VALARM") inAlarm = true
            if (inAlarm) alarmLines.add(line)
            if (line == "END:VALARM") inAlarm = false
        }
        check(alarmLines == if (role == "moved") listOf("BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER:-P1D",
            "DESCRIPTION:Synthetic issue 947 alarm", "END:VALARM") else emptyList<String>()) { "$label: changed alarm body" }
    }

    private fun assertCollections(book: JSONObject, annualPresent: Boolean): JSONObject {
        val appointments = records(book, "termine").filter(::ownedSeries)
        check(appointments.size == appointmentCount) { "Expected $appointmentCount detached-series appointments, got ${appointments.size}" }
        check(appointments.map { it.getString("uid") }.toSet().size == appointmentCount) { "Duplicate internal series UID" }
        check(records(book, "jahrestage").none(::ownedSeries)) { "A detached series was converted into annual entries" }
        check(records(book, "aufgaben").none(::ownedSeries)) { "A detached series was converted into tasks" }
        for (variant in series) for (role in roles) {
            val row = checkNotNull(appointments.singleOrNull { it.getString("uid") == expectedUID(variant, role) }) {
                "Missing fixed ${variant.marker}/${variant.reversed}/$role instance identity"
            }
            check(row.getString("icsSerienUid") == variant.uid && row.getBoolean("icsKomplex")) { "Changed series binding" }
            check(row.getString("titel") == "Issue 947 ${variant.number} $role") { "Changed role title" }
            check(row.getString("datum") == when (role) {
                "master" -> "2026-12-05"; "moved" -> "2027-12-07"; else -> "2028-12-05"
            }) { "Changed projected civil date" }
            check(row.getString("zeit").isEmpty() && row.getString("endZeit").isEmpty() && row.getString("endDatum").isEmpty()) { "Changed all-day duration" }
            if (role == "moved") check(row.getString("notiz") == note) { "Changed Unicode note" }
            assertProperties(strings(row.getJSONArray("icsRoundtrip")), variant, role, wire = false)
        }
        check(records(book, "termine").none(::ownedAnnual) && records(book, "aufgaben").none(::ownedAnnual)) { "Ordinary annual control left the annual collection" }
        val controls = records(book, "jahrestage").filter(::ownedAnnual)
        check(controls.size == if (annualPresent) 1 else 0) { "Unexpected annual control count" }
        if (annualPresent) {
            val control = controls.single()
            check(control.getString("uid") == annualUid && control.getString("datum") == "1980-02-29" &&
                control.getString("typ") == "birthday" && control.getString("name") == "Issue 947 independent annual control") { "Changed annual control fields" }
            val raw = topLevel(strings(control.getJSONArray("icsRoundtrip")))
            for ((name, expected) in mapOf("DTSTART" to "DTSTART;VALUE=DATE:19800229", "RRULE" to "RRULE:FREQ=YEARLY",
                "X-MAGNOLIE-TYPE-ID" to "X-MAGNOLIE-TYPE-ID:birthday", "X-ISSUE947-ANNUAL" to "X-ISSUE947-ANNUAL:preserve-annual")) {
                check(raw.filter { propertyName(it) == name } == listOf(expected)) { "Changed annual control property $name" }
            }
            check(raw.none { propertyName(it) in setOf("RECURRENCE-ID", "EXDATE", "RDATE", "EXRULE") }) { "Series exceptions leaked into the annual control" }
        }
        return JSONObject().put("series", series.size).put("appointments", appointmentCount)
            .put("annualControls", controls.size).put("markerVariants", markers.size).put("componentOrders", 2)
            .put("stableUIDs", true).put("unicodeAlarmAndOpaque", true)
    }

    /** Compare persisted/UI local IDs within one book, not across a JSON reset. */
    fun bookIds(book: JSONObject): Map<String, String> {
        val rows = records(book, "termine").filter(::ownedSeries) + records(book, "jahrestage").filter(::ownedAnnual)
        val ids = rows.associate { it.getString("uid") to it.getString("id") }
        check(ids.size == rows.size && ids.values.all { it.isNotBlank() } && ids.values.toSet().size == rows.size) { "Missing or duplicated book identity" }
        return ids
    }

    fun assertBook(book: JSONObject, annualPresent: Boolean, expectedIds: Map<String, String>? = null): JSONObject {
        // The native runner establishes its observed empty-calendar baseline before
        // every import. Extra rows with entirely corrupted identities must fail,
        // rather than disappearing from the fixture-owned subset below.
        check(records(book, "termine").size == appointmentCount && records(book, "aufgaben").isEmpty() &&
            records(book, "jahrestage").size == if (annualPresent) 1 else 0) { "Unexpected saved calendar collections" }
        val proof = assertCollections(book, annualPresent)
        val ids = bookIds(book)
        if (expectedIds != null) check(ids == expectedIds) { "Local IDs changed inside the saved book" }
        return proof.put("uniqueBookIds", ids.size)
    }

    fun assertDecoded(result: ICalendarImport.Result, annualPresent: Boolean): JSONObject {
        check(result.appointments.size == appointmentCount && result.tasks.isEmpty() &&
            result.anniversaries.size == if (annualPresent) 1 else 0) { "Unexpected decoded collections" }
        return assertCollections(result.document, annualPresent)
    }

    /** Inspect actual wire bytes without ICalendarImport/ICalendarExport helpers. */
    fun assertExport(bytes: ByteArray): JSONObject {
        val text = Charsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT)
            .onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(bytes)).toString()
        check(text.startsWith("BEGIN:VCALENDAR\r\n") && text.endsWith("END:VCALENDAR\r\n")) { "Incomplete VCALENDAR wire envelope" }
        check(!Regex("(?<!\\r)\\n|\\r(?!\\n)").containsMatchIn(text)) { "Export lost CRLF wire endings" }
        val physical = text.split("\r\n").dropLast(1)
        check(physical.all { it.isNotEmpty() && it.toByteArray(Charsets.UTF_8).size <= 75 }) { "Invalid physical ICS line or folding" }
        val lines = mutableListOf<String>()
        for (line in physical) {
            if (line.startsWith(" ") || line.startsWith("\t")) {
                check(lines.isNotEmpty()) { "Orphan folded line" }
                lines[lines.lastIndex] += line.substring(1)
            } else lines.add(line)
        }
        check(lines.count { it == "BEGIN:VCALENDAR" } == 1 && lines.count { it == "END:VCALENDAR" } == 1) { "Repeated VCALENDAR envelope" }
        val components = mutableListOf<List<String>>()
        var active: MutableList<String>? = null
        for (line in lines.drop(1).dropLast(1)) when (line) {
            "BEGIN:VEVENT" -> { check(active == null) { "Nested VEVENT" }; active = mutableListOf() }
            "END:VEVENT" -> { components.add(requireNotNull(active) { "Orphan VEVENT end" }); active = null }
            else -> if (active != null) active.add(line) else check(!line.startsWith("BEGIN:") && !line.startsWith("END:")) { "Unexpected calendar component" }
        }
        check(active == null && components.size == appointmentCount) { "Missing, extra or unfinished exported VEVENT" }
        val byIdentity = linkedMapOf<Pair<String, String>, List<String>>()
        for (component in components) {
            val top = topLevel(component)
            val uid = checkNotNull(top.filter { propertyName(it) == "UID" }.singleOrNull()) {
                "Missing or repeated wire UID"
            }.substringAfter(':')
            val recurrence = top.filter { propertyName(it) == "RECURRENCE-ID" }
            check(recurrence.size <= 1) { "Duplicate RECURRENCE-ID" }
            check(byIdentity.put(uid to recurrence.singleOrNull().orEmpty(), component) == null) { "Duplicate wire component identity" }
        }
        for (variant in series) for (role in roles) {
            val recurrence = when (role) { "master" -> ""; "moved" -> "RECURRENCE-ID;VALUE=DATE:20271205"; else -> "RECURRENCE-ID;VALUE=DATE:20281205" }
            val component = requireNotNull(byIdentity[variant.uid to recurrence]) { "Missing expected wire series/instance" }
            assertProperties(component, variant, role, wire = true)
        }
        return JSONObject().put("bytes", bytes.size).put("sha256", sha256(bytes)).put("wireEvents", components.size)
            .put("wireSeries", series.size).put("recurrenceIDs", 12).put("masterRules", 6).put("masterExclusions", 12)
            .put("independentWireOracle", true)
    }

    private fun sha256(bytes: ByteArray) = MessageDigest.getInstance("SHA-256").digest(bytes)
        .joinToString("") { "%02x".format(Locale.ROOT, it.toInt() and 255) }
}
