package io.gitlab.maik3531.magnolietabletbeta

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.nio.file.Files

/** Host validation of the native test oracle; this is not SAF/device evidence. */
class NativeDetachedCalendarFileFixtureTest {
    private val fixture = NativeDetachedCalendarFileFixture("contract-v1")
    private fun decode(bytes: ByteArray, name: String = fixture.fileName) = ICalendarImport.decode(bytes, "UTC", sourceName = name)
    private fun initial() = decode(fixture.source.toByteArray(Charsets.UTF_8))
    private fun rejected(label: String, action: () -> Unit) {
        var failed = false
        try { action() } catch (_: IllegalStateException) { failed = true } catch (_: IllegalArgumentException) { failed = true }
        assertTrue("Oracle accepted $label", failed)
    }

    private fun nativeEnvelope(): JSONObject {
        val book = JSONObject().put("version", 6)
            .put("termine", JSONArray().put(JSONObject().put("id", "old-event")))
            .put("aufgaben", JSONArray().put(JSONObject().put("id", "old-task")))
            .put("jahrestage", JSONArray().put(JSONObject().put("id", "old-annual")))
            .put("icsImportSources", JSONObject().put("old-source", JSONObject().put("version", 1)))
            .put("kontakte", JSONArray().put(JSONObject().put("id", "retained-contact").put("name", "Änne")))
            .put("notizen", JSONArray().put(JSONObject().put("id", "retained-note").put("title", "Unchanged")))
            .put("customOrganizer", JSONObject().put("unknown", JSONArray().put(JSONObject().put("value", "retained"))))
            .put("einstellungen", JSONObject().put("regional", JSONObject().put("language", "en").put("timeZone", "UTC"))
                .put("sync", JSONObject().put("syncEpoch", "11111111-2222-4333-8444-555555555555")))
            .put("syncEpoch", "11111111-2222-4333-8444-555555555555")
            .put("syncMetadaten", JSONObject().put("syncEpoch", "11111111-2222-4333-8444-555555555555")
                .put("future", JSONArray().put(9007199254740993L)))
            .put("future", JSONObject().put("largeDouble", Math.scalb(1.0, 63)).put("explicitNull", JSONObject.NULL))
        return JSONObject().put("format", 1).put("revision", "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee")
            .put("enabled", false).put("customEnabled", false)
            .put("alarms", JSONArray().put(JSONObject().put("id", "dormant-original-alarm")
                .put("at", 1900000000000L).put("section", "kalender").put("title", "Retained").put("custom", false)))
            .put("delivered", JSONObject().put("existing-receipt", 1900000000000L))
            .put("data", book).put("futureEnvelope", JSONObject().put("nested", JSONArray().put("retained")))
    }

    @Test fun emptyNativeFixtureChangesOnlyFourBookFieldsAndDeepCopiesTheWholeEnvelope() {
        val original = nativeEnvelope()
        val originalText = VaultJson.encode(original, MAX_BYTES)
        val empty = fixture.emptyCalendarEnvelope(original)
        assertEquals(original.keys().asSequence().toSet(), empty.keys().asSequence().toSet())
        val emptyBook = empty.getJSONObject("data")
        val originalBook = original.getJSONObject("data")
        val changedFields = setOf("termine", "aufgaben", "jahrestage", "icsImportSources")
        for (group in listOf("termine", "aufgaben", "jahrestage")) {
            assertEquals(0, emptyBook.getJSONArray(group).length())
            assertEquals(1, originalBook.getJSONArray(group).length())
        }
        assertEquals(0, emptyBook.getJSONObject("icsImportSources").length())
        assertEquals(1, originalBook.getJSONObject("icsImportSources").length())
        for (field in original.keys()) if (field != "data")
            assertEquals("Changed envelope field $field", BookRestore.canonical(original.get(field)), BookRestore.canonical(empty.get(field)))
        for (field in originalBook.keys()) if (field !in changedFields)
            assertEquals("Changed unrelated book field $field", BookRestore.canonical(originalBook.get(field)), BookRestore.canonical(emptyBook.get(field)))
        assertEquals(9007199254740993L, emptyBook.getJSONObject("syncMetadaten").getJSONArray("future").get(0))
        assertTrue(emptyBook.getJSONObject("future").get("largeDouble") is Double)
        assertEquals(Math.scalb(1.0, 63), emptyBook.getJSONObject("future").getDouble("largeDouble"), 0.0)
        assertTrue(emptyBook.getJSONObject("future").has("explicitNull"))
        assertSame(JSONObject.NULL, emptyBook.getJSONObject("future").get("explicitNull"))
        // A later consumer may mutate any nested fixture value. Neither the
        // original recovery book nor dormant alarm/receipt objects may alias it.
        emptyBook.getJSONArray("kontakte").getJSONObject(0).put("name", "Changed")
        emptyBook.getJSONObject("customOrganizer").getJSONArray("unknown").getJSONObject(0).put("value", "Changed")
        empty.getJSONArray("alarms").getJSONObject(0).put("title", "Changed")
        empty.getJSONObject("delivered").put("existing-receipt", 0)
        empty.getJSONObject("futureEnvelope").getJSONArray("nested").put(0, "Changed")
        assertEquals("Fixture mutated the original recovery envelope", originalText, VaultJson.encode(original, MAX_BYTES))

        val legacy = nativeEnvelope()
        legacy.getJSONObject("data").remove("jahrestage")
        legacy.getJSONObject("data").remove("icsImportSources")
        val withEmptyOptionalCollections = fixture.emptyCalendarEnvelope(legacy).getJSONObject("data")
        assertEquals(0, withEmptyOptionalCollections.getJSONArray("jahrestage").length())
        assertEquals(0, withEmptyOptionalCollections.getJSONObject("icsImportSources").length())
        assertFalse(legacy.getJSONObject("data").has("jahrestage"))
        assertFalse(legacy.getJSONObject("data").has("icsImportSources"))
    }

    @Test fun nativeFixtureRejectsMissingAuthorityConsentAndMalformedOriginalBooks() {
        fun invalid(label: String, mutate: (JSONObject) -> Unit) {
            val original = nativeEnvelope()
            mutate(original)
            rejected(label) { fixture.emptyCalendarEnvelope(original) }
        }
        for (field in listOf("format", "revision", "enabled", "customEnabled", "alarms", "delivered", "data")) {
            invalid("missing native $field") { it.remove(field) }
        }
        invalid("unknown envelope format") { it.put("format", 2) }
        invalid("string envelope format") { it.put("format", "1") }
        for (revision in listOf("", " ", 42, JSONObject.NULL)) {
            invalid("invalid existing revision") { it.put("revision", revision) }
        }
        for (field in listOf("enabled", "customEnabled")) {
            invalid("enabled $field") { it.put(field, true) }
            invalid("coerced $field consent") { it.put(field, "false") }
        }
        invalid("malformed dormant alarms") { it.put("alarms", JSONObject()) }
        invalid("malformed existing alarm receipts") { it.put("delivered", JSONArray()) }
        invalid("wrong native book version") { it.getJSONObject("data").put("version", 5) }
        invalid("coerced native book version") { it.getJSONObject("data").put("version", "6") }
        for (group in listOf("termine", "aufgaben", "kontakte", "notizen")) {
            invalid("missing original $group") { it.getJSONObject("data").remove(group) }
            invalid("malformed original $group") { it.getJSONObject("data").put(group, JSONObject()) }
            invalid("invalid original row in $group") { it.getJSONObject("data").getJSONArray(group).put("invalid-row") }
        }
        invalid("empty native settings") { it.getJSONObject("data").put("einstellungen", JSONObject()) }
        invalid("malformed native anniversaries") { it.getJSONObject("data").put("jahrestage", JSONObject()) }
        invalid("malformed source map") { it.getJSONObject("data").put("icsImportSources", JSONArray()) }
        invalid("invalid Unicode in unrelated data") { it.getJSONObject("data").put("future", "\uD800") }
        invalid("cycle in unrelated envelope") { it.put("futureEnvelope", it) }
    }

    @Test fun allMarkerOrdersAndIndependentAnnualControlDecodeWithFixedIdentityGoldens() {
        val result = initial()
        fixture.assertDecoded(result, annualPresent = true)
        assertEquals(fixture.sourceSHA256, result.sourceSHA256)
        assertEquals(setOf(fixture.sourceId), (result.appointments + result.anniversaries).map { it.getString("icsQuelleId") }.toSet())
        // The builder must not seed the master's exclusions: siblings alone
        // establish the complex series before the importer adds the two slots.
        assertFalse(fixture.source.contains("EXDATE"))
        assertEquals(19, Regex("BEGIN:VEVENT").findAll(fixture.source).count())
        val components = Regex("(?s)BEGIN:VEVENT\\r\\n.*?END:VEVENT\\r\\n").findAll(fixture.source).map { it.value }.toList()
        val markers = listOf("X-MAGNOLIE-JAHRESTAG-TYP", "X-MAGNOLIE-TYP", "X-MAGNOLIE-TYPE-ID")
        for ((index, uid) in fixture.seriesUIDs.withIndex()) {
            val own = components.filter { "\r\nUID:$uid\r\n" in it }
            assertEquals(3, own.size)
            val expected = listOf("", "RECURRENCE-ID;VALUE=DATE:20271205", "RECURRENCE-ID;VALUE=DATE:20281205")
            assertEquals(if (index % 2 == 0) expected else expected.reversed(), own.map { component ->
                component.split("\r\n").singleOrNull { it.startsWith("RECURRENCE-ID;") }.orEmpty()
            })
            for (component in own) assertTrue("Missing marker/order case", "\r\n${markers[index / 2]}:birthday\r\n" in component)
        }
    }

    @Test fun twoRealFileCyclesRetainWireIdentitiesAndExactExceptionBodies() {
        val directory = Files.createTempDirectory("native-947-fixture-").toFile()
        try {
            var result = initial()
            val expectedUIDs = result.appointments.map { it.getString("uid") }.toSet()
            repeat(2) { cycle ->
                val before = result.document.toString()
                val output = ICalendarExport.encode(result.appointments, "ics-termine", "UTC")
                assertEquals("Export mutated the source document", before, result.document.toString())
                val file = java.io.File(directory, "native-roundtrip-$cycle.ics")
                CalendarExportRequest.write(file.outputStream(), output)
                val bytes = file.readBytes()
                fixture.assertExport(bytes)
                result = decode(bytes, file.name)
                fixture.assertDecoded(result, annualPresent = false)
                assertEquals(expectedUIDs, result.appointments.map { it.getString("uid") }.toSet())
            }
        } finally { assertTrue("Temporary native fixture directory remained", directory.deleteRecursively()) }
    }

    @Test fun independentWireOracleRejectsChangedSeriesSlotsNotesAlarmsAndDuplicateComponents() {
        val output = ICalendarExport.encode(initial().appointments, "ics-termine", "UTC")
        val uid = fixture.seriesUIDs.first()
        val mutations = linkedMapOf(
            "external UID" to output.replaceFirst("UID:$uid", "UID:$uid-magnolie-instanz-bad"),
            "recurrence slot" to output.replaceFirst("RECURRENCE-ID;VALUE=DATE:20271205", "RECURRENCE-ID;VALUE=DATE:20271206"),
            "moved date" to output.replaceFirst("DTSTART;VALUE=DATE:20271207", "DTSTART;VALUE=DATE:20271208"),
            "missing cancellation" to output.replaceFirst("STATUS:CANCELLED\r\n", ""),
            "duplicate exclusion" to output.replaceFirst("EXDATE;VALUE=DATE:20271205", "EXDATE;VALUE=DATE:20271205\r\nEXDATE;VALUE=DATE:20271205"),
            "Unicode note" to output.replaceFirst("Änne", "Anne"),
            "alarm" to output.replaceFirst("TRIGGER:-P1D", "TRIGGER:-P2D"),
            "opaque parameter" to output.replaceFirst("X-ROLE=moved", "X-ROLE=wrong"),
            "wire ending" to output.replaceFirst("\r\n", "\n")
        )
        val firstEvent = Regex("(?s)BEGIN:VEVENT\\r\\n.*?END:VEVENT\\r\\n").find(output)!!.value
        mutations["duplicate component"] = output.replace("END:VCALENDAR", firstEvent + "END:VCALENDAR")
        mutations["missing component"] = output.replaceFirst(firstEvent, "")
        for ((label, text) in mutations) {
            assertNotEquals("Mutation did not change $label", output, text)
            rejected(label) { fixture.assertExport(text.toByteArray(Charsets.UTF_8)) }
        }
    }

    @Test fun persistedBookOracleRejectsMisclassificationChangedUIDsAndRepeatedLocalIDs() {
        val original = initial().document
        var index = 0
        for (group in listOf("termine", "jahrestage")) {
            val rows = original.getJSONArray(group)
            for (i in 0 until rows.length()) rows.getJSONObject(i).put("id", "synthetic-book-${index++}")
        }
        fixture.assertBook(original, annualPresent = true)
        val ids = fixture.bookIds(original)
        fun checkMutation(label: String, mutate: (JSONObject) -> Unit) {
            val copy = JSONObject(original.toString()); mutate(copy)
            rejected(label) { fixture.assertBook(copy, annualPresent = true, expectedIds = ids) }
        }
        checkMutation("annual misclassification") { book ->
            val appointments = book.getJSONArray("termine")
            book.getJSONArray("jahrestage").put(appointments.remove(0))
        }
        checkMutation("changed internal UID") { it.getJSONArray("termine").getJSONObject(0).put("uid", "wrong-instance") }
        checkMutation("repeated local ID") { book ->
            val rows = book.getJSONArray("termine"); rows.getJSONObject(1).put("id", rows.getJSONObject(0).getString("id"))
        }
        checkMutation("changed local ID") { it.getJSONArray("termine").getJSONObject(0).put("id", "another-nonempty-id") }
        checkMutation("additional row with corrupted identities") { book ->
            val extra = JSONObject(book.getJSONArray("termine").getJSONObject(0).toString())
                .put("uid", "unexpected-wire-uid").put("icsSerienUid", "unexpected-series").put("id", "unexpected-local-id")
            book.getJSONArray("termine").put(extra)
        }
        checkMutation("annual control property") { book ->
            val raw = book.getJSONArray("jahrestage").getJSONObject(0).getJSONArray("icsRoundtrip")
            raw.put("EXDATE;VALUE=DATE:20280229")
        }
    }
}
