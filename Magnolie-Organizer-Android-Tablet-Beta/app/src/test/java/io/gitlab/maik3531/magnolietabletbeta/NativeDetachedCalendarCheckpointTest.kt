package io.gitlab.maik3531.magnolietabletbeta

import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.security.MessageDigest

/** Receipt/oracle checks on the host; only the separate native stages prove SAF. */
class NativeDetachedCalendarCheckpointTest {
    private val sourceHash = "a".repeat(64)
    private val runToken = "b".repeat(32)
    private data class Evidence(
        val receipt: JSONObject,
        val stage: JSONObject,
        val bytes: ByteArray,
        val phase: Int,
        val previous: Evidence? = null
    )

    private fun evidence(
        phase: Int = 1,
        previous: Evidence? = null,
        token: String = "0123abcd",
        source: String = sourceHash,
        run: String = runToken
    ): Evidence {
        require(phase in 1..2 && (phase == 1) == (previous == null))
        val fixture = NativeDetachedCalendarFileFixture(token)
        val inputName = previous?.let { output(it.receipt).getString("file") } ?: fixture.fileName
        val inputBytes = previous?.bytes ?: fixture.source.toByteArray(Charsets.UTF_8)
        val imported = ICalendarImport.decode(inputBytes, "UTC", sourceName = inputName)
        val bytes = ICalendarExport.encode(imported.appointments, "ics-termine", "UTC").toByteArray(Charsets.UTF_8)
        val wire = fixture.assertExport(bytes)
        val ids = JSONObject().apply {
            (imported.appointments + imported.anniversaries).forEachIndexed { index, row ->
                put(row.getString("uid"), "synthetic-local-phase-$phase-$index")
            }
        }
        val input = JSONObject().put("file", inputName)
            .put("sha256", previous?.let { output(it.receipt).getString("sha256") } ?: fixture.sourceSHA256)
            .put("appointments", 18).put("anniversaries", if (phase == 1) 1 else 0).put("ids", ids)
        val output = JSONObject().put("file", "947-$token-round-$phase.ics").put("bytes", bytes.size)
            .put("sha256", wire.getString("sha256")).put("wire", wire)
        val receipt = JSONObject().put("schemaVersion", 2).put("issue", 947).put("phase", phase).put("token", token)
            .put("projectionSourceHash", source).put("fileRunToken", run).put("variants", 6)
            .put("sourceSHA256", fixture.sourceSHA256).put("completed", true).put("elapsedMs", 42000L)
            .put("emptyCalendarBaselineConfirmed", true).put("baselineSetup", "native-fixture-before-cold-launch")
            .put("originalBookRecordsRestored", true).put("restoreCreatedFreshSyncAuthority", true)
            .put("syntheticDocumentsRemoved", true)
            .put("rounds", JSONArray().put(JSONObject().put("input", input).put("output", output)))
        val stage = JSONObject().put("stage", if (phase == 1) "calendar-detached-files" else "calendar-detached-files-repeat")
            .put("passed", true).put("error", JSONObject.NULL).put("sourceHash", source).put("fileRunToken", run)
        return Evidence(receipt, stage, bytes, phase, previous)
    }

    private fun checkpoint(
        value: Evidence,
        previous: NativeDetachedCalendarCheckpoint? = value.previous?.let { checkpoint(it) }
    ): NativeDetachedCalendarCheckpoint = NativeDetachedCalendarCheckpoint(value.receipt, value.stage, sourceHash, runToken, value.phase, previous)

    private fun phases(): List<Evidence> {
        val first = evidence()
        return listOf(first, evidence(phase = 2, previous = first))
    }

    private fun rejected(label: String, action: () -> Unit) {
        var failed = false
        try { action() } catch (_: IllegalStateException) { failed = true } catch (_: IllegalArgumentException) { failed = true }
        assertTrue("Checkpoint accepted $label", failed)
    }

    private fun changed(original: Evidence, label: String, mutate: (JSONObject, JSONObject) -> Unit) {
        val copy = original.copy(receipt = JSONObject(original.receipt.toString()), stage = JSONObject(original.stage.toString()))
        mutate(copy.receipt, copy.stage)
        rejected(label) { checkpoint(copy).verifyBytes(copy.bytes) }
    }

    private fun output(receipt: JSONObject) = receipt.getJSONArray("rounds").getJSONObject(0).getJSONObject("output")
    private fun input(receipt: JSONObject) = receipt.getJSONArray("rounds").getJSONObject(0).getJSONObject("input")

    @Test fun bothCompletedExportPhasesVerifyActualBytesAndDeriveTheirFilenames() {
        val values = phases()
        val first = checkpoint(values[0])
        assertEquals("947-0123abcd-round-1.ics", first.fileName)
        assertEquals(18, first.verifyBytes(values[0].bytes).getInt("wireEvents"))
        val second = checkpoint(values[1], first)
        assertEquals("947-0123abcd-round-2.ics", second.fileName)
        assertEquals(first.fixture.sourceSHA256, second.fixture.sourceSHA256)
        assertEquals(first.fileName, input(values[1].receipt).getString("file"))
        assertEquals(first.byteHash, input(values[1].receipt).getString("sha256"))
        assertEquals(18, second.verifyBytes(values[1].bytes).getInt("wireEvents"))
        assertEquals(1, first.phase)
        assertEquals(2, second.phase)
    }

    @Test fun missingFailedTimedOutOldOrWrongNativePhasesCannotContinue() {
        for (value in phases()) {
            for (field in listOf("completed", "emptyCalendarBaselineConfirmed", "originalBookRecordsRestored",
                "restoreCreatedFreshSyncAuthority", "syntheticDocumentsRemoved")) {
                changed(value, "missing $field") { r, _ -> r.remove(field) }
                changed(value, "failed $field") { r, _ -> r.put(field, false) }
                changed(value, "string success $field") { r, _ -> r.put(field, "true") }
            }
            for ((field, wrong) in listOf("schemaVersion" to 1, "schemaVersion" to "2", "issue" to 946,
                "phase" to 3, "phase" to 0, "phase" to 2.0, "variants" to 5, "elapsedMs" to 0,
                "elapsedMs" to 120000, "elapsedMs" to -1, "elapsedMs" to 2.5)) {
                changed(value, "$field=$wrong") { r, _ -> r.put(field, wrong) }
            }
            changed(value, "opposite export phase") { r, _ -> r.put("phase", 3 - value.phase) }
            changed(value, "missing schema version") { r, _ -> r.remove("schemaVersion") }
            changed(value, "legacy round instead of phase") { r, _ -> r.remove("phase"); r.put("round", value.phase) }
            changed(value, "ambiguous legacy round") { r, _ -> r.put("round", value.phase) }
            changed(value, "missing setup proof") { r, _ -> r.remove("baselineSetup") }
            changed(value, "another baseline setup") { r, _ -> r.put("baselineSetup", "renderer-assignment") }
            changed(value, "cleanup failure") { r, _ -> r.put("cleanupError", "Timeout") }
            changed(value, "failed stage") { _, s -> s.put("passed", false) }
            changed(value, "string stage success") { _, s -> s.put("passed", "true") }
            changed(value, "missing stage error result") { _, s -> s.remove("error") }
            changed(value, "non-null stage error") { _, s -> s.put("error", "Timed out") }
            changed(value, "wrong or final verification stage") { _, s -> s.put("stage", "calendar-detached-files-reopen") }
            changed(value, "missing rounds") { r, _ -> r.remove("rounds") }
            changed(value, "empty rounds") { r, _ -> r.put("rounds", JSONArray()) }
            changed(value, "unfinished export") { r, _ -> r.getJSONArray("rounds").getJSONObject(0).remove("output") }
            changed(value, "missing input") { r, _ -> r.getJSONArray("rounds").getJSONObject(0).remove("input") }
            changed(value, "additional operation") { r, _ -> r.getJSONArray("rounds").getJSONObject(0).put("extra", JSONObject()) }
            changed(value, "old in-stage reimport") { r, _ ->
                r.getJSONArray("rounds").put(JSONObject().put("input", JSONObject(input(r).toString())))
            }
            rejected("phase 3 cannot authorize another continuation") {
                NativeDetachedCalendarCheckpoint(value.receipt, value.stage, sourceHash, runToken, 3)
            }
        }
    }

    @Test fun oldSourcesRunsCallerPathsAndIncompletePredecessorChainsAreRejected() {
        val values = phases()
        for (value in values) {
            changed(value, "old receipt source") { r, _ -> r.put("projectionSourceHash", "c".repeat(64)) }
            changed(value, "old stage source") { _, s -> s.put("sourceHash", "c".repeat(64)) }
            changed(value, "old receipt run") { r, _ -> r.put("fileRunToken", "c".repeat(32)) }
            changed(value, "old stage run") { _, s -> s.put("fileRunToken", "c".repeat(32)) }
            changed(value, "missing run identity") { r, _ -> r.remove("fileRunToken") }
            changed(value, "changed fixture source") { r, _ -> r.put("sourceSHA256", "c".repeat(64)) }
            for (token in listOf("../a.ics", "0123ABCD", "0123abc", "0123abcde", "0123abcd/other")) {
                changed(value, "invalid token $token") { r, _ -> r.put("token", token) }
            }
            changed(value, "different valid fixture token") { r, _ -> r.put("token", "8765abcd") }
            val name = output(value.receipt).getString("file")
            for (wrongName in listOf("../$name", "/tmp/$name", "947-8765abcd-round-1.ics", "947-0123abcd-round-3.ics")) {
                changed(value, "wrong output $wrongName") { r, _ -> output(r).put("file", wrongName) }
            }
            changed(value, "wrong input path") { r, _ -> input(r).put("file", "../" + input(r).getString("file")) }
            changed(value, "wrong input hash") { r, _ -> input(r).put("sha256", "c".repeat(64)) }
            rejected("invalid current source hash") {
                NativeDetachedCalendarCheckpoint(value.receipt, value.stage, "a", runToken, value.phase)
            }
            rejected("invalid current run token") {
                NativeDetachedCalendarCheckpoint(value.receipt, value.stage, sourceHash, "b", value.phase)
            }
        }
        val first = checkpoint(values[0])
        rejected("first phase with a predecessor") { checkpoint(values[0], first) }
        rejected("second phase without first phase") { checkpoint(values[1], null) }
        val second = checkpoint(values[1], first)
        rejected("second phase substituted for first predecessor") { checkpoint(values[1], second) }
        for ((label, wrong) in listOf(
            "source" to evidence(source = "c".repeat(64)),
            "run" to evidence(run = "c".repeat(32)),
            "fixture" to evidence(token = "8765abcd")
        )) {
            val predecessor = NativeDetachedCalendarCheckpoint(wrong.receipt, wrong.stage,
                wrong.receipt.getString("projectionSourceHash"), wrong.receipt.getString("fileRunToken"), 1)
            rejected("predecessor with different $label") { checkpoint(values[1], predecessor) }
        }
        val unfinished = values[0].copy(receipt = JSONObject(values[0].receipt.toString()).put("completed", false))
        rejected("incomplete predecessor receipt in an otherwise valid second phase") {
            checkpoint(values[1], checkpoint(unfinished))
        }
        changed(values[1], "reimport claims the original fixture instead of predecessor output") { r, _ ->
            val fixture = first.fixture
            input(r).put("file", fixture.fileName).put("sha256", fixture.sourceSHA256)
        }
    }

    @Test fun incorrectCollectionsIdentitiesWireCountsAndByteReceiptsFailClosed() {
        for (value in phases()) {
            changed(value, "string appointment count") { r, _ -> input(r).put("appointments", "18") }
            changed(value, "missing appointment") { r, _ -> input(r).put("appointments", 17) }
            changed(value, "incorrect annual control count") { r, _ ->
                input(r).put("anniversaries", if (value.phase == 1) 0 else 1)
            }
            changed(value, "missing instance identity") { r, _ ->
                val ids = input(r).getJSONObject("ids"); ids.remove(ids.keys().next())
            }
            changed(value, "extra identity") { r, _ -> input(r).getJSONObject("ids").put("unexpected", "new-id") }
            changed(value, "duplicate local identity") { r, _ ->
                val ids = input(r).getJSONObject("ids"); val keys = ids.keys().asSequence().toList()
                ids.put(keys[1], ids.getString(keys[0]))
            }
            changed(value, "empty local identity") { r, _ ->
                val ids = input(r).getJSONObject("ids"); ids.put(ids.keys().next(), " ")
            }
            for (field in listOf("wireEvents", "wireSeries", "recurrenceIDs", "masterRules", "masterExclusions")) {
                changed(value, "wrong wire $field") { r, _ -> output(r).getJSONObject("wire").put(field, 0) }
            }
            changed(value, "absent independent wire proof") { r, _ -> output(r).getJSONObject("wire").remove("independentWireOracle") }
            changed(value, "contradictory wire length") { r, _ -> output(r).getJSONObject("wire").put("bytes", value.bytes.size + 1) }
            changed(value, "contradictory wire hash") { r, _ -> output(r).getJSONObject("wire").put("sha256", "c".repeat(64)) }
            for (length in listOf(0, -1, 750000, "1000", 2.5)) {
                changed(value, "invalid byte length $length") { r, _ -> output(r).put("bytes", length) }
            }
            changed(value, "malformed file hash") { r, _ -> output(r).put("sha256", "not-a-hash") }
        }
    }

    @Test fun actualBytesOfBothPhasesNeedMatchingHashAndIndependentSeriesSemantics() {
        for (value in phases()) {
            val resumed = checkpoint(value)
            rejected("truncated file") { resumed.verifyBytes(value.bytes.copyOf(value.bytes.size - 1)) }
            val changed = value.bytes.toString(Charsets.UTF_8)
                .replaceFirst("DTSTART;VALUE=DATE:20271207", "DTSTART;VALUE=DATE:20271208").toByteArray(Charsets.UTF_8)
            assertEquals(value.bytes.size, changed.size)
            assertFalse(value.bytes.contentEquals(changed))
            rejected("same-size changed file") { resumed.verifyBytes(changed) }
            // A self-consistent recorded hash cannot bless a different moved date.
            val hash = MessageDigest.getInstance("SHA-256").digest(changed).joinToString("") { "%02x".format(it.toInt() and 255) }
            val forged = value.copy(receipt = JSONObject(value.receipt.toString()))
            output(forged.receipt).put("sha256", hash).getJSONObject("wire").put("sha256", hash)
            rejected("consistent hash with wrong series semantics") { checkpoint(forged).verifyBytes(changed) }
        }
    }
}
