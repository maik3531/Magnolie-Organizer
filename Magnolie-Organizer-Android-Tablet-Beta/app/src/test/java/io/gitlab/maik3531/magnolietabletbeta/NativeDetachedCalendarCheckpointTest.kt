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
    private val fixture = NativeDetachedCalendarFileFixture("0123abcd")
    private val name = "947-0123abcd-round-1.ics"
    private data class Evidence(val receipt: JSONObject, val stage: JSONObject, val bytes: ByteArray)

    private fun evidence(): Evidence {
        val imported = ICalendarImport.decode(fixture.source.toByteArray(Charsets.UTF_8), "UTC", sourceName = fixture.fileName)
        val bytes = ICalendarExport.encode(imported.appointments, "ics-termine", "UTC").toByteArray(Charsets.UTF_8)
        val wire = fixture.assertExport(bytes)
        fun ids(annual: Boolean) = JSONObject().apply {
            val rows = imported.appointments + if (annual) imported.anniversaries else emptyList()
            rows.forEachIndexed { index, row -> put(row.getString("uid"), "synthetic-local-${if (annual) "original" else "reimport"}-$index") }
        }
        val input = JSONObject().put("file", fixture.fileName).put("sha256", fixture.sourceSHA256)
            .put("appointments", 18).put("anniversaries", 1).put("ids", ids(true))
        val output = JSONObject().put("file", name).put("bytes", bytes.size).put("sha256", wire.getString("sha256")).put("wire", wire)
        val reimport = JSONObject().put("file", name).put("sha256", wire.getString("sha256"))
            .put("appointments", 18).put("anniversaries", 0).put("ids", ids(false))
        val receipt = JSONObject().put("issue", 947).put("round", 1).put("token", "0123abcd")
            .put("projectionSourceHash", sourceHash).put("fileRunToken", runToken).put("variants", 6)
            .put("sourceSHA256", fixture.sourceSHA256).put("completed", true).put("elapsedMs", 42000L)
            .put("originalBookRecordsRestored", true).put("restoreCreatedFreshSyncAuthority", true).put("syntheticDocumentsRemoved", true)
            .put("rounds", JSONArray().put(JSONObject().put("input", input).put("output", output)).put(JSONObject().put("input", reimport)))
        val stage = JSONObject().put("stage", "calendar-detached-files").put("passed", true).put("error", JSONObject.NULL)
            .put("sourceHash", sourceHash).put("fileRunToken", runToken)
        return Evidence(receipt, stage, bytes)
    }

    private fun checkpoint(value: Evidence) = NativeDetachedCalendarCheckpoint(value.receipt, value.stage, sourceHash, runToken)
    private fun rejected(label: String, action: () -> Unit) {
        var failed = false
        try { action() } catch (_: IllegalStateException) { failed = true } catch (_: IllegalArgumentException) { failed = true }
        assertTrue("Checkpoint accepted $label", failed)
    }
    private fun changed(original: Evidence, label: String, mutate: (JSONObject, JSONObject) -> Unit) {
        val copy = Evidence(JSONObject(original.receipt.toString()), JSONObject(original.stage.toString()), original.bytes)
        mutate(copy.receipt, copy.stage)
        rejected(label) { checkpoint(copy).verifyBytes(copy.bytes) }
    }
    private fun output(receipt: JSONObject) = receipt.getJSONArray("rounds").getJSONObject(0).getJSONObject("output")
    private fun input(receipt: JSONObject, index: Int) = receipt.getJSONArray("rounds").getJSONObject(index).getJSONObject("input")

    @Test fun completeSameRunCheckpointVerifiesActualExportAndDerivesItsFilename() {
        val value = evidence()
        val resumed = checkpoint(value)
        assertEquals(name, resumed.fileName)
        assertEquals(fixture.sourceSHA256, resumed.fixture.sourceSHA256)
        assertEquals(18, resumed.verifyBytes(value.bytes).getInt("wireEvents"))
    }

    @Test fun missingFailedTimedOutOrWrongNativePhasesCannotContinue() {
        val value = evidence()
        for (field in listOf("completed", "originalBookRecordsRestored", "restoreCreatedFreshSyncAuthority", "syntheticDocumentsRemoved")) {
            changed(value, "missing $field") { r, _ -> r.remove(field) }
            changed(value, "failed $field") { r, _ -> r.put(field, false) }
            changed(value, "string success $field") { r, _ -> r.put(field, "true") }
        }
        for ((field, wrong) in listOf("issue" to 946, "round" to 2, "variants" to 5, "elapsedMs" to 0,
            "elapsedMs" to 120000, "elapsedMs" to -1, "elapsedMs" to 2.5)) {
            changed(value, "$field=$wrong") { r, _ -> r.put(field, wrong) }
        }
        changed(value, "cleanup failure") { r, _ -> r.put("cleanupError", "Timeout") }
        changed(value, "failed stage") { _, s -> s.put("passed", false) }
        changed(value, "string stage success") { _, s -> s.put("passed", "true") }
        changed(value, "missing stage error result") { _, s -> s.remove("error") }
        changed(value, "non-null stage error") { _, s -> s.put("error", "Timed out") }
        changed(value, "another stage") { _, s -> s.put("stage", "calendar-detached-files-round2") }
        changed(value, "missing rounds") { r, _ -> r.remove("rounds") }
        changed(value, "unfinished reimport") { r, _ -> r.getJSONArray("rounds").remove(1) }
        changed(value, "already continued round") { r, _ -> r.getJSONArray("rounds").getJSONObject(1).put("output", JSONObject(output(r).toString())) }
    }

    @Test fun oldSourcesRunsAndCallerControlledFilenamesAreRejected() {
        val value = evidence()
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
        for (wrongName in listOf("../$name", "/tmp/$name", "947-0123abcd-round-2.ics", "947-8765abcd-round-1.ics")) {
            changed(value, "wrong output $wrongName") { r, _ -> output(r).put("file", wrongName) }
        }
        changed(value, "wrong original input") { r, _ -> input(r, 0).put("file", "../${fixture.fileName}") }
        changed(value, "wrong reimport file") { r, _ -> input(r, 1).put("file", fixture.fileName) }
        changed(value, "wrong reimport hash") { r, _ -> input(r, 1).put("sha256", fixture.sourceSHA256) }
        rejected("invalid current source hash") { NativeDetachedCalendarCheckpoint(value.receipt, value.stage, "a", runToken) }
        rejected("invalid current run token") { NativeDetachedCalendarCheckpoint(value.receipt, value.stage, sourceHash, "b") }
    }

    @Test fun incorrectCollectionsIdentitiesWireCountsAndByteReceiptsFailClosed() {
        val value = evidence()
        changed(value, "string appointment count") { r, _ -> input(r, 0).put("appointments", "18") }
        changed(value, "missing appointment") { r, _ -> input(r, 1).put("appointments", 17) }
        changed(value, "leaked annual control") { r, _ -> input(r, 1).put("anniversaries", 1) }
        changed(value, "missing original annual control") { r, _ -> input(r, 0).put("anniversaries", 0) }
        changed(value, "missing instance identity") { r, _ ->
            val ids = input(r, 1).getJSONObject("ids"); ids.remove(ids.keys().next())
        }
        changed(value, "extra identity") { r, _ -> input(r, 1).getJSONObject("ids").put("unexpected", "new-id") }
        changed(value, "duplicate local identity") { r, _ ->
            val ids = input(r, 1).getJSONObject("ids"); val keys = ids.keys().asSequence().toList()
            ids.put(keys[1], ids.getString(keys[0]))
        }
        changed(value, "empty local identity") { r, _ ->
            val ids = input(r, 1).getJSONObject("ids"); ids.put(ids.keys().next(), " ")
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

    @Test fun actualBytesNeedBothMatchingHashAndIndependentSeriesSemantics() {
        val value = evidence()
        val resumed = checkpoint(value)
        rejected("truncated file") { resumed.verifyBytes(value.bytes.copyOf(value.bytes.size - 1)) }
        val changed = value.bytes.toString(Charsets.UTF_8).replaceFirst("DTSTART;VALUE=DATE:20271207", "DTSTART;VALUE=DATE:20271208").toByteArray(Charsets.UTF_8)
        assertEquals(value.bytes.size, changed.size)
        assertFalse(value.bytes.contentEquals(changed))
        rejected("same-size changed file") { resumed.verifyBytes(changed) }
        // Even self-consistent recorded hashes cannot bless a different moved
        // date. This is why continuation also invokes the independent wire oracle.
        val hash = MessageDigest.getInstance("SHA-256").digest(changed).joinToString("") { "%02x".format(it.toInt() and 255) }
        val forged = JSONObject(value.receipt.toString())
        output(forged).put("sha256", hash).getJSONObject("wire").put("sha256", hash)
        input(forged, 1).put("sha256", hash)
        rejected("consistent hash with wrong series semantics") {
            NativeDetachedCalendarCheckpoint(forged, value.stage, sourceHash, runToken).verifyBytes(changed)
        }
    }
}
