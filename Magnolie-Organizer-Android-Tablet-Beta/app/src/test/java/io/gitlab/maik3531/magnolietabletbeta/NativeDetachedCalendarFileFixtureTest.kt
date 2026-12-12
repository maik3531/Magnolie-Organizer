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

    private val legacy = NativeCalendarFileFixture("c0ffee47")
    private val originalTaskChanged = 1900000000123L
    private fun legacyOriginal(): JSONObject {
        val task = JSONObject().put("id", "retained-task-local-id").put("uid", "retained-source-qualified-task-uid")
            .put("icsImportUid", legacy.taskUid).put("icsQuelleId", legacy.sourceId).put("icsQuelleName", legacy.calendarName)
            .put("titel", "Synthetic calendar files task").put("faellig", "2030-04-06").put("faelligZeit", "")
            .put("startDatum", "").put("startZeit", "").put("prio", 1).put("sync", false).put("erledigt", false)
            .put("icsSerienUid", "").put("geaendert", originalTaskChanged)
            .put("icsRoundtrip", JSONArray().put("DUE;VALUE=DATE:20300406"))
            .put("future", JSONObject().put("largeInteger", 9007199254740993L).put("largeDouble", Math.scalb(1.0, 63)))
        val annual = JSONObject().put("id", "retained-annual-local-id").put("uid", legacy.anniversaryUid)
            .put("icsSerienUid", legacy.anniversaryUid).put("icsQuelleId", legacy.sourceId).put("icsQuelleName", legacy.calendarName)
            .put("name", "Synthetic calendar files anniversary").put("datum", "1980-02-29").put("typ", "birthday")
            .put("jahrUnbekannt", false).put("geaendert", originalTaskChanged + 1)
            .put("icsRoundtrip", JSONArray().put("DTSTART;VALUE=DATE:19800229").put("RRULE:FREQ=YEARLY").put("X-MAGNOLIE-TYPE-ID:birthday"))
        return nativeEnvelope().getJSONObject("data")
            .put("aufgaben", JSONArray().put(task).put(JSONObject().put("id", "unrelated-task").put("icsImportUid", "someone-else")
                .put("future", JSONArray().put(JSONObject().put("keep", true)))))
            .put("jahrestage", JSONArray().put(annual).put(JSONObject().put("id", "unrelated-annual").put("uid", "someone-else")))
    }

    private fun canonicalLegacyOriginal(): JSONObject = legacyOriginal().also { book ->
        book.getJSONArray("aufgaben").getJSONObject(0)
            .put("angelegt", originalTaskChanged).put("personalGeaendert", originalTaskChanged)
            .put("personen", JSONArray()).put("icsZusatzTermine", JSONArray())
            .put("ursprungApp", "").put("vorlaufTage", 0L).put("erinnerungsMinute", 0L)
            .put("vonTermin", "").put("kontaktId", "").put("herkunft", "").put("vonZweig", "").put("fremdId", "").put("delegiertAn", "")
        book.getJSONArray("jahrestage").getJSONObject(0).put("akzentFarbe", "").put("kontaktId", "")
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

    @Test fun originalRestoreExpectationAddsExactlyThirteenTaskAndTwoAnnualDefaults() {
        val original = legacyOriginal()
        val before = BookRestore.canonical(original)
        val expected = fixture.expectedOriginalAfterRestore(original)
        assertEquals(original.keys().asSequence().toSet(), expected.keys().asSequence().toSet())
        val added = mapOf(
            "aufgaben" to setOf("angelegt", "personalGeaendert", "personen", "icsZusatzTermine", "ursprungApp", "vorlaufTage",
                "erinnerungsMinute", "vonTermin", "kontaktId", "herkunft", "vonZweig", "fremdId", "delegiertAn"),
            "jahrestage" to setOf("akzentFarbe", "kontaktId")
        )
        assertEquals(13, added.getValue("aufgaben").size)
        assertEquals(2, added.getValue("jahrestage").size)
        for ((group, fields) in added) {
            val oldRows = original.getJSONArray(group)
            val newRows = expected.getJSONArray(group)
            assertEquals(oldRows.length(), newRows.length())
            val old = oldRows.getJSONObject(0)
            val row = newRows.getJSONObject(0)
            assertEquals(fields, row.keys().asSequence().toSet() - old.keys().asSequence().toSet())
            for (key in old.keys()) assertEquals("Changed original $group/$key", BookRestore.canonical(old.get(key)), BookRestore.canonical(row.get(key)))
            assertEquals("Changed unrelated $group row", BookRestore.canonical(oldRows.get(1)), BookRestore.canonical(newRows.get(1)))
        }
        val task = expected.getJSONArray("aufgaben").getJSONObject(0)
        for (field in listOf("angelegt", "personalGeaendert")) assertEquals(originalTaskChanged, task.get(field))
        for (field in listOf("personen", "icsZusatzTermine")) assertEquals(0, task.getJSONArray(field).length())
        for (field in listOf("vorlaufTage", "erinnerungsMinute")) assertEquals(0, task.get(field))
        for (field in listOf("ursprungApp", "vonTermin", "kontaktId", "herkunft", "vonZweig", "fremdId", "delegiertAn")) assertEquals("", task.get(field))
        val annual = expected.getJSONArray("jahrestage").getJSONObject(0)
        assertEquals("", annual.get("akzentFarbe"))
        assertEquals("", annual.get("kontaktId"))
        for (field in original.keys()) if (field !in added)
            assertEquals("Changed unrelated book field $field", BookRestore.canonical(original.get(field)), BookRestore.canonical(expected.get(field)))
        assertEquals("Expectation changed the actual recovery file", before, BookRestore.canonical(original))
    }

    @Test fun originalRestoreExpectationIsIdempotentAndPreservesCanonicalValuesAndLargeNumbers() {
        val original = canonicalLegacyOriginal()
        val before = BookRestore.canonical(original)
        val expected = fixture.expectedOriginalAfterRestore(original)
        assertEquals(before, BookRestore.canonical(expected))
        assertEquals(before, BookRestore.canonical(fixture.expectedOriginalAfterRestore(expected)))
        val task = expected.getJSONArray("aufgaben").getJSONObject(0)
        assertEquals("retained-task-local-id", task.get("id"))
        assertEquals("retained-source-qualified-task-uid", task.get("uid"))
        assertEquals(legacy.taskUid, task.get("icsImportUid"))
        assertEquals(originalTaskChanged, task.get("geaendert"))
        assertTrue("Existing zero must not be overwritten/narrowed", task.get("vorlaufTage") is Long)
        assertTrue(task.get("erinnerungsMinute") is Long)
        assertEquals(9007199254740993L, task.getJSONObject("future").get("largeInteger"))
        assertTrue(task.getJSONObject("future").get("largeDouble") is Double)
        assertEquals(Math.scalb(1.0, 63), task.getJSONObject("future").getDouble("largeDouble"), 0.0)
        assertEquals(9007199254740993L, expected.getJSONObject("syncMetadaten").getJSONArray("future").get(0))
        assertSame(JSONObject.NULL, expected.getJSONObject("future").get("explicitNull"))
        task.getJSONArray("personen").put("Changed")
        task.getJSONArray("icsRoundtrip").put("Changed")
        task.getJSONObject("future").put("largeInteger", 0)
        expected.getJSONArray("aufgaben").getJSONObject(1).getJSONArray("future").getJSONObject(0).put("keep", false)
        expected.getJSONArray("jahrestage").getJSONObject(0).put("kontaktId", "Changed")
        expected.getJSONArray("kontakte").getJSONObject(0).put("name", "Changed")
        assertEquals("Restore expectation aliases the original recovery book", before, BookRestore.canonical(original))
    }

    @Test fun originalRestoreExpectationRejectsUnknownOrContradictoryLegacyControls() {
        fun invalid(label: String, mutate: (JSONObject) -> Unit) {
            val original = legacyOriginal()
            mutate(original)
            val before = BookRestore.canonical(original)
            rejected(label) { fixture.expectedOriginalAfterRestore(original) }
            assertEquals("Rejected expectation changed $label", before, BookRestore.canonical(original))
        }
        fun task(label: String, mutate: (JSONObject) -> Unit) = invalid(label) { mutate(it.getJSONArray("aufgaben").getJSONObject(0)) }
        fun annual(label: String, mutate: (JSONObject) -> Unit) = invalid(label) { mutate(it.getJSONArray("jahrestage").getJSONObject(0)) }
        for (field in listOf("id", "uid", "icsImportUid", "icsQuelleId", "icsQuelleName", "titel", "faellig", "faelligZeit", "startDatum",
            "startZeit", "prio", "sync", "erledigt", "icsSerienUid", "icsRoundtrip", "geaendert")) task("missing original task $field") { it.remove(field) }
        for (uid in listOf("unknown-control", "native-files-task-C0FFEE47", "native-files-task-c0ffee4", "native-files-task-c0ffee47-extra"))
            task("invalid original task token") { it.put("icsImportUid", uid) }
        task("changed task source") { it.put("icsQuelleId", NativeCalendarFileFixture("deadbeef").sourceId) }
        task("changed task source name") { it.put("icsQuelleName", "Changed") }
        task("changed task title") { it.put("titel", "Changed") }
        task("changed task due date") { it.put("faellig", "2030-04-07") }
        task("changed task due time") { it.put("faelligZeit", "10:00") }
        task("changed task start") { it.put("startDatum", "2030-04-05") }
        task("changed raw task due") { it.put("icsRoundtrip", JSONArray().put("DUE;VALUE=DATE:20300407")) }
        task("additional raw task property") { it.getJSONArray("icsRoundtrip").put("RRULE:FREQ=YEARLY") }
        for (value in listOf(2, "1", true)) task("changed or coerced task priority") { it.put("prio", value) }
        for (value in listOf(true, "false", 0)) task("changed or coerced task sync") { it.put("sync", value) }
        for (value in listOf(0, -1, "1900000000123", JSONObject.NULL)) task("invalid original task timestamp") { it.put("geaendert", value) }
        task("blank local task identity") { it.put("id", " ") }
        invalid("duplicated original task control") { it.getJSONArray("aufgaben").put(BookRestore.copy(it.getJSONArray("aufgaben").getJSONObject(0))) }

        for (field in listOf("id", "uid", "icsSerienUid", "icsQuelleId", "icsQuelleName", "name", "datum", "typ", "jahrUnbekannt", "icsRoundtrip"))
            annual("missing original annual $field") { it.remove(field) }
        annual("annual control from another token") { it.put("uid", "native-files-anniversary-deadbeef") }
        annual("annual series from another token") { it.put("icsSerienUid", "native-files-anniversary-deadbeef") }
        annual("changed annual source") { it.put("icsQuelleId", NativeCalendarFileFixture("deadbeef").sourceId) }
        annual("changed annual source name") { it.put("icsQuelleName", "Changed") }
        annual("changed annual title") { it.put("name", "Changed") }
        annual("changed annual date") { it.put("datum", "--02-29") }
        annual("changed annual type") { it.put("typ", "anniversary") }
        for (value in listOf(true, "false", 0)) annual("changed or coerced year-known flag") { it.put("jahrUnbekannt", value) }
        annual("changed annual raw type") { it.getJSONArray("icsRoundtrip").put(2, "X-MAGNOLIE-TYPE-ID:anniversary") }
        invalid("duplicated original annual control") { it.getJSONArray("jahrestage").put(BookRestore.copy(it.getJSONArray("jahrestage").getJSONObject(0))) }
        for (group in listOf("aufgaben", "jahrestage")) {
            invalid("missing original $group") { it.remove(group) }
            invalid("malformed original $group") { it.put(group, JSONObject()) }
            invalid("invalid original $group row") { it.getJSONArray(group).put("invalid") }
        }
    }

    @Test fun originalRestoreExpectationRejectsEveryConflictingDefaultWithoutChangingOriginal() {
        val taskConflicts = linkedMapOf<String, Any>(
            "angelegt" to originalTaskChanged - 1, "personalGeaendert" to originalTaskChanged + 1,
            "personen" to JSONArray().put("Unexpected"), "icsZusatzTermine" to JSONArray().put("2030-04-07"),
            "ursprungApp" to "notes", "vorlaufTage" to 1, "erinnerungsMinute" to 1,
            "vonTermin" to "unexpected", "kontaktId" to "unexpected", "herkunft" to "unexpected",
            "vonZweig" to "unexpected", "fremdId" to "unexpected", "delegiertAn" to "unexpected"
        )
        assertEquals(13, taskConflicts.size)
        val conflicts = mapOf("aufgaben" to taskConflicts, "jahrestage" to mapOf("akzentFarbe" to "#123456", "kontaktId" to "unexpected"))
        for ((group, values) in conflicts) for ((field, wrong) in values) for (value in listOf(wrong, JSONObject.NULL)) {
            val original = legacyOriginal()
            original.getJSONArray(group).getJSONObject(0).put(field, value)
            val before = BookRestore.canonical(original)
            rejected("conflicting original $group/$field") { fixture.expectedOriginalAfterRestore(original) }
            assertEquals("Conflicting default was overwritten", before, BookRestore.canonical(original))
        }
        for (field in listOf("angelegt", "personalGeaendert", "vorlaufTage", "erinnerungsMinute")) {
            val original = canonicalLegacyOriginal()
            val task = original.getJSONArray("aufgaben").getJSONObject(0)
            task.put(field, task.get(field).toString())
            rejected("coerced original task default $field") { fixture.expectedOriginalAfterRestore(original) }
        }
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
