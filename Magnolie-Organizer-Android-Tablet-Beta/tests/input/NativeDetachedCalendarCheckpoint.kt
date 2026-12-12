package io.gitlab.maik3531.magnolietabletbeta

import org.json.JSONArray
import org.json.JSONObject
import java.security.MessageDigest
import java.util.Locale

/** Refs #947: accept only this run's completed first native file round.
 * Receipts authorize a test continuation, never product data or a caller path.
 * Actual bytes still have to pass the independent fixed-series wire oracle.
 */
internal class NativeDetachedCalendarCheckpoint(
    receipt: JSONObject,
    stageProof: JSONObject,
    expectedSourceHash: String,
    expectedRunToken: String
) {
    val fixture: NativeDetachedCalendarFileFixture
    val fileName: String
    private val byteCount: Long
    private val byteHash: String

    init {
        check(expectedSourceHash.matches(Regex("[0-9a-f]{64}"))) { "Invalid expected projection source" }
        check(expectedRunToken.matches(Regex("[0-9a-f]{32}"))) { "Invalid expected native file run" }
        check(integer(receipt, "issue") == 947L && integer(receipt, "round") == 1L &&
            integer(receipt, "variants") == 6L) { "Unexpected checkpoint issue, phase or variant count" }
        val token = string(receipt, "token")
        check(token.matches(Regex("[0-9a-f]{8}"))) { "Invalid native fixture token" }
        fixture = NativeDetachedCalendarFileFixture(token)
        fileName = "947-$token-round-1.ics"
        check(string(receipt, "projectionSourceHash") == expectedSourceHash &&
            string(stageProof, "sourceHash") == expectedSourceHash) { "Checkpoint belongs to another projection source" }
        check(string(receipt, "fileRunToken") == expectedRunToken &&
            string(stageProof, "fileRunToken") == expectedRunToken) { "Checkpoint belongs to another native file run" }
        check(string(receipt, "sourceSHA256") == fixture.sourceSHA256) { "Checkpoint fixture source changed" }
        check(string(stageProof, "stage") == "calendar-detached-files") { "Wrong native checkpoint stage" }
        success(stageProof, "passed")
        check(stageProof.has("error") && stageProof.opt("error") === JSONObject.NULL) { "Native checkpoint stage has no explicit error-free result" }
        for (field in listOf("completed", "originalBookRecordsRestored", "restoreCreatedFreshSyncAuthority", "syntheticDocumentsRemoved")) {
            success(receipt, field)
        }
        check(!receipt.has("cleanupError")) { "Checkpoint cleanup reported a failure" }
        check(integer(receipt, "elapsedMs") in 1L until 120000L) { "Checkpoint exceeded its native stage budget" }
        val rounds = receipt.opt("rounds") as? JSONArray ?: error("Missing native file rounds")
        check(rounds.length() == 2) { "Checkpoint must contain exactly the first export and its reimport" }
        val first = rounds.opt(0) as? JSONObject ?: error("Missing first file round")
        val second = rounds.opt(1) as? JSONObject ?: error("Missing first file reimport")
        check(first.length() == 2 && first.has("input") && first.has("output") &&
            second.length() == 1 && second.has("input")) { "Incomplete or additional checkpoint file operations" }
        val output = objectValue(first, "output")
        check(string(output, "file") == fileName) { "Unexpected checkpoint output filename" }
        byteCount = integer(output, "bytes")
        // The standalone synthetic provider permits fewer than 750000 bytes.
        check(byteCount in 1L until 750000L) { "Invalid checkpoint file length" }
        byteHash = string(output, "sha256")
        check(byteHash.matches(Regex("[0-9a-f]{64}"))) { "Invalid checkpoint file hash" }
        checkInput(objectValue(first, "input"), fixture.fileName, fixture.sourceSHA256, annualPresent = true)
        checkInput(objectValue(second, "input"), fileName, byteHash, annualPresent = false)
        checkWire(objectValue(output, "wire"))
    }

    private fun objectValue(value: JSONObject, field: String) = value.opt(field) as? JSONObject
        ?: error("Missing checkpoint object $field")

    private fun string(value: JSONObject, field: String) = value.opt(field) as? String
        ?: error("Missing checkpoint string $field")

    private fun integer(value: JSONObject, field: String): Long {
        val number = value.opt(field)
        check(number is Int || number is Long) { "Checkpoint $field must be an integer" }
        return (number as Number).toLong()
    }

    private fun success(value: JSONObject, field: String) {
        check(value.opt(field) == true) { "Missing successful checkpoint $field" }
    }

    private fun checkInput(input: JSONObject, name: String, hash: String, annualPresent: Boolean) {
        check(string(input, "file") == name && string(input, "sha256") == hash) { "Checkpoint input does not match the actual file chain" }
        check(integer(input, "appointments") == 18L && integer(input, "anniversaries") == if (annualPresent) 1L else 0L) {
            "Checkpoint input has incorrect calendar collections"
        }
        // Same fixed DATE identity goldens as the fixture, independent of the
        // product decoder. Local IDs may change after the confirmed JSON reset.
        val expectedUIDs = fixture.seriesUIDs.flatMap { uid -> listOf(uid,
            "$uid-magnolie-instanz-5de2ecc82aea1c39", "$uid-magnolie-instanz-d36b22ca5bca5e80") }.toMutableSet()
        if (annualPresent) expectedUIDs.add(fixture.annualUid)
        val ids = objectValue(input, "ids")
        check(ids.keys().asSequence().toSet() == expectedUIDs) { "Checkpoint input lost its fixed instance identities" }
        val localIds = expectedUIDs.map { string(ids, it) }
        check(localIds.all { it.isNotBlank() } && localIds.toSet().size == expectedUIDs.size) { "Checkpoint has missing or repeated local IDs" }
    }

    private fun checkWire(wire: JSONObject) {
        check(integer(wire, "bytes") == byteCount && string(wire, "sha256") == byteHash) { "Wire proof belongs to different file bytes" }
        for ((field, count) in mapOf("wireEvents" to 18L, "wireSeries" to 6L, "recurrenceIDs" to 12L,
            "masterRules" to 6L, "masterExclusions" to 12L)) {
            check(integer(wire, field) == count) { "Incorrect checkpoint wire proof $field" }
        }
        success(wire, "independentWireOracle")
    }

    fun verifyBytes(bytes: ByteArray): JSONObject {
        check(bytes.size.toLong() == byteCount) { "Checkpoint file length changed" }
        val hash = MessageDigest.getInstance("SHA-256").digest(bytes)
            .joinToString("") { "%02x".format(Locale.ROOT, it.toInt() and 255) }
        check(hash == byteHash) { "Checkpoint file bytes changed" }
        val proof = fixture.assertExport(bytes)
        checkWire(proof)
        return proof
    }
}
