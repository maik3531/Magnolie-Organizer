package io.gitlab.maik3531.magnolietabletbeta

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
