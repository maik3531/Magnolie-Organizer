package io.gitlab.maik3531.magnolietabletbeta

import io.gitlab.maik3531.magnolienotes.daten.DatenDateiKrypto
import java.nio.file.Files
import javax.crypto.KeyGenerator
import org.json.JSONArray
import org.json.JSONException
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test

/** Host counterexamples for the native evidence oracle; no Android execution is claimed here. */
class ContactPhotoChoiceEvidenceTest {
    private val token = "0123456789abcdef0123456789abcdef"
    private val sourceHash = "a".repeat(64)
    private val savedProcess = 137
    private val reopenedProcess = 241
    private val oldTime = 1_700_000_000_000L
    private val newTime = oldTime + 1_000
    // Symbolic image-byte identities. Actual PNG decoding belongs to the Android stage.
    private val oldPhoto = "data:image/png;base64,T1JJR0lOQUw="
    private val selectedPhoto = "data:image/png;base64,U0VMRUNURUQ="
    private val thirdPhoto = "data:image/png;base64,UkVUQUlORUQ="

    private data class Choice(val fixture: JSONObject, val before: JSONObject, val after: JSONObject)
    private fun copy(value: JSONObject) = JSONObject(value.toString())
    private fun strings(vararg values: String) = JSONArray(values.toList())
    private fun image(photo: String, vararg sources: String) = JSONObject()
        .put("foto", photo).put("quellen", strings(*sources))
    private fun target(book: JSONObject) = book.getJSONArray("kontakte").getJSONObject(0)

    private fun choice(): Choice {
        val original = image(oldPhoto, "import", "Original source")
        val selected = image(selectedPhoto, "system", "Selected source")
        val retained = image(thirdPhoto, "local", "Retained source")
        val fixture = JSONObject().put("runToken", token).put("contactId", "photo-choice-contact")
            .put("originalFoto", oldPhoto).put("selectedFoto", selectedPhoto).put("otherFoto", thirdPhoto)
            .put("variants", JSONArray().put(copy(original)).put(copy(selected)).put(copy(retained)))
        val row = JSONObject().put("id", "photo-choice-contact").put("uid", "stable-contact-uid")
            .put("vorname", "Synthetic").put("nachname", "Photo choice")
            .put("notiz", "Unrelated contact fields must survive")
            .put("foto", oldPhoto).put("fotoManuell", false)
            .put("fotoQuellen", strings("import", "Original source"))
            .put("fotoAlternativen", JSONArray().put(copy(selected)).put(copy(retained)))
            .put("fotoQuelle", JSONObject().put("deviceId", "fixture-device").put("uid", "fixture-photo"))
            .put("geaendert", oldTime)
            .put("kontaktZeit", JSONObject().put("zeit", oldTime).put("hash", "b".repeat(64)))
            .put("sync", true).put("syncQuellen", JSONObject().put("fixture-addressbook", JSONObject()
                .put("uid", "provider-contact-uid").put("etag", "retained-etag")))
            .put("telefonWerteAenderung", JSONObject.NULL)
            .put("futureContactField", JSONObject().put("nested", strings("first", "second")))
        val before = JSONObject().put("version", 6)
            .put("kontakte", JSONArray().put(row).put(JSONObject()
                .put("id", "untouched-contact").put("foto", thirdPhoto).put("notiz", "Keep this contact")))
            .put("termine", JSONArray().put(JSONObject().put("id", "untouched-event").put("titel", "Keep this event")))
            .put("aufgaben", JSONArray()).put("notizen", JSONArray())
            .put("papierkorb", JSONArray().put(JSONObject().put("id", "existing-trash-record")))
            .put("baumKontaktGeloescht", JSONArray())
            .put("geloescht", JSONObject().put("kontakte", JSONArray()))
            .put("einstellungen", JSONObject().put("sync", JSONObject().put("enabled", false)))
            .put("futureBookField", JSONObject().put("preciseValue", "0.000000000000000001"))
        val after = copy(before)
        target(after).put("foto", selectedPhoto).put("fotoManuell", true)
            .put("fotoQuellen", strings("system", "Selected source"))
            .put("fotoAlternativen", JSONArray().put(copy(original)).put(copy(retained)))
            .put("geaendert", newTime)
            .put("kontaktZeit", JSONObject().put("zeit", newTime).put("hash", "c".repeat(64)))
        target(after).remove("fotoQuelle")
        return Choice(fixture, before, after)
    }

    private fun envelope(book: JSONObject, revision: String) = JSONObject()
        .put("format", 1).put("data", copy(book)).put("revision", revision)
        .put("enabled", false).put("customEnabled", false)
        .put("alarms", JSONArray().put(JSONObject().put("id", "retained-alarm").put("at", oldTime)))
        .put("delivered", JSONObject().put("retained-receipt", oldTime))
        .put("futureNativeField", JSONObject().put("opaque", strings("retain", "order")))

    private fun receipt(): JSONObject {
        val sample = choice()
        return JSONObject().put("schema", 1).put("runToken", token).put("sourceHash", sourceHash)
            .put("process", savedProcess).put("fixture", sample.fixture)
            .put("before", envelope(sample.before, "native-before-revision"))
            .put("saved", envelope(sample.after, "native-saved-revision"))
            .put("checkpoint", "contact-choice-checkpoint.enc")
            .put("liveCipherSHA256", "d".repeat(64))
            .put("checkpointCipherSHA256", "e".repeat(64))
            .put("checkpointPlainSHA256", "f".repeat(64))
    }

    @Test fun exactPhotoCheckpointRetainsTheLiveVaultNameWhileTheReceiptHasItsOwnName() {
        val directory = Files.createTempDirectory("photo-choice-names").toFile()
        try {
            val key = KeyGenerator.getInstance("AES").generateKey()
            val vault = Vault(directory, { key })
            val session = vault.openSession().session.also(vault::activate)
            val saved = vault.save(session, choice().before.toString(), JSONArray())
            vault.checkpointContacts(session.copy(revision = saved.getString("revision")), ContactCheckpoint.PHOTO)

            val live = directory.resolve("tablet-vault.enc")
            val backup = directory.resolve(ContactCheckpoint.PHOTO.filename)
            val crypto = DatenDateiKrypto({ key })
            val ciphertext = backup.readBytes()
            assertArrayEquals(live.readBytes(), ciphertext)
            assertThrows(IllegalArgumentException::class.java) { crypto.entschluesseln(ciphertext, backup.name) }
            val preimage = JSONObject(String(crypto.entschluesseln(ciphertext, live.name), Charsets.UTF_8))
            ContactPhotoChoiceEvidence.equal(saved, preimage, "Named vault preimage differs")

            val name = "native-contact-photo-choice-receipt.enc"
            val plainReceipt = receipt()
            val sealed = crypto.verschluesseln(plainReceipt.toString().toByteArray(), name)
            assertThrows(IllegalArgumentException::class.java) { crypto.entschluesseln(sealed, live.name) }
            val reopened = JSONObject(String(crypto.entschluesseln(sealed, name), Charsets.UTF_8))
            ContactPhotoChoiceEvidence.receipt(reopened, token, sourceHash, reopenedProcess)
        } finally { directory.deleteRecursively() }
    }

    private fun rejected(label: String, action: () -> Unit) {
        try { action() }
        catch (_: IllegalStateException) { return }
        catch (_: IllegalArgumentException) { return }
        catch (_: NoSuchElementException) { return }
        catch (_: JSONException) { return }
        fail("Contact photo evidence accepted $label")
    }

    private fun changedBook(label: String, mutation: (JSONObject) -> Unit) {
        val sample = choice()
        mutation(sample.after)
        rejected(label) { ContactPhotoChoiceEvidence.selected(sample.before, sample.after, sample.fixture) }
    }

    private fun changedReceipt(label: String, mutation: (JSONObject) -> Unit) {
        val proof = receipt()
        mutation(proof)
        rejected(label) { ContactPhotoChoiceEvidence.receipt(proof, token, sourceHash, reopenedProcess) }
    }

    @Test fun directChoicePreservesOriginalBytesSourcesUnrelatedDataAndNativeEnvelope() {
        val sample = choice()
        val untouchedBefore = sample.before.toString()
        val untouchedAfter = sample.after.toString()
        ContactPhotoChoiceEvidence.original(sample.before, sample.fixture)
        ContactPhotoChoiceEvidence.selected(sample.before, sample.after, sample.fixture)
        ContactPhotoChoiceEvidence.nativeSave(envelope(sample.before, "old-revision"),
            envelope(sample.after, "new-revision"), sample.fixture)
        ContactPhotoChoiceEvidence.receipt(receipt(), token, sourceHash, reopenedProcess)
        assertEquals("The oracle mutated the original book", untouchedBefore, sample.before.toString())
        assertEquals("The oracle mutated the saved book", untouchedAfter, sample.after.toString())
        assertEquals(oldPhoto, target(sample.after).getJSONArray("fotoAlternativen").getJSONObject(0).getString("foto"))
        assertEquals(thirdPhoto, target(sample.after).getJSONArray("fotoAlternativen").getJSONObject(1).getString("foto"))
    }

    @Test fun originalPhotoAndBothOriginalAlternativesMustAlreadyExist() {
        for ((label, mutation) in listOf<Pair<String, (JSONObject) -> Unit>>(
            "already switched before snapshot" to { book -> target(book).put("foto", selectedPhoto) },
            "lost original source" to { book -> target(book).put("fotoQuellen", JSONArray()) },
            "missing alternative" to { book -> target(book).getJSONArray("fotoAlternativen").remove(1) },
            "changed alternative bytes" to { book -> target(book).getJSONArray("fotoAlternativen").getJSONObject(0).put("foto", "other bytes") }
        )) {
            val sample = choice()
            mutation(sample.before)
            rejected(label) { ContactPhotoChoiceEvidence.original(sample.before, sample.fixture) }
        }
    }

    @Test fun selectedPhotoMustBeTheRequestedVariantWithAnExplicitManualChoice() {
        for (photo in listOf(oldPhoto, thirdPhoto, "", "data:image/png;base64,VU5LTk9XTg=="))
            changedBook("wrong active photo $photo") { target(it).put("foto", photo) }
        for (flag in listOf(false, "true", 1, JSONObject.NULL))
            changedBook("non-true manual flag $flag") { target(it).put("fotoManuell", flag) }
        changedBook("missing manual-choice marker") { target(it).remove("fotoManuell") }
        changedBook("automatic provider photo binding retained") {
            target(it).put("fotoQuelle", JSONObject().put("uid", "still-bound-provider-photo"))
        }
        val sample = choice()
        sample.fixture.put("selectedFoto", oldPhoto)
        rejected("selecting the original claimed as a change") {
            ContactPhotoChoiceEvidence.selected(sample.before, sample.after, sample.fixture)
        }
    }

    @Test fun everyAlternativeAndItsSourcesKeepTheirExactOrderAndBytes() {
        changedBook("old active photo discarded") { target(it).getJSONArray("fotoAlternativen").remove(0) }
        changedBook("unselected third photo discarded") { target(it).getJSONArray("fotoAlternativen").remove(1) }
        changedBook("active photo duplicated into alternatives") {
            target(it).getJSONArray("fotoAlternativen").put(image(selectedPhoto, "system", "Selected source"))
        }
        changedBook("alternatives reordered") {
            val rows = target(it).getJSONArray("fotoAlternativen")
            target(it).put("fotoAlternativen", JSONArray().put(rows.getJSONObject(1)).put(rows.getJSONObject(0)))
        }
        changedBook("retained photo bytes changed") {
            target(it).getJSONArray("fotoAlternativen").getJSONObject(1).put("foto", "recompressed bytes")
        }
        changedBook("selected source reordered") { target(it).put("fotoQuellen", strings("Selected source", "system")) }
        changedBook("selected source lost") { target(it).put("fotoQuellen", strings("system")) }
        changedBook("old photo source changed") {
            target(it).getJSONArray("fotoAlternativen").getJSONObject(0).put("quellen", strings("local"))
        }
        changedBook("third photo source reordered") {
            target(it).getJSONArray("fotoAlternativen").getJSONObject(1).put("quellen", strings("Retained source", "local"))
        }
    }

    @Test fun missingOrDuplicateTargetContactsCannotPassByMatchingOneGoodRow() {
        changedBook("missing target") { it.getJSONArray("kontakte").remove(0) }
        changedBook("duplicate target") { it.getJSONArray("kontakte").put(copy(target(it))) }
        changedBook("renamed target identity") { target(it).put("id", "wrong-contact") }
        changedBook("selected picture applied to another contact") {
            val rows = it.getJSONArray("kontakte")
            rows.getJSONObject(1).put("foto", selectedPhoto)
            target(it).put("foto", oldPhoto)
        }
    }

    @Test fun asynchronousContactTimestampMustBeCompleteAndBelongToThisChange() {
        changedBook("hash computation still pending") { target(it).remove("kontaktZeit") }
        changedBook("empty contact timestamp") { target(it).put("kontaktZeit", JSONObject()) }
        changedBook("old modification time") { target(it).put("geaendert", oldTime) }
        changedBook("backwards modification time") { target(it).put("geaendert", oldTime - 1) }
        changedBook("timestamp from an earlier photo") { target(it).getJSONObject("kontaktZeit").put("zeit", oldTime) }
        changedBook("timestamp from a later unrelated edit") { target(it).getJSONObject("kontaktZeit").put("zeit", newTime + 1) }
        for (hash in listOf("", "c".repeat(63), "c".repeat(65), "C".repeat(64), "z".repeat(64)))
            changedBook("unfinished content hash") { target(it).getJSONObject("kontaktZeit").put("hash", hash) }
        changedBook("extra incomplete timestamp field") { target(it).getJSONObject("kontaktZeit").put("pending", true) }
    }

    @Test fun providerBindingsAndPendingWritesCannotChangeWithThePhoto() {
        changedBook("provider baseline replaced") {
            target(it).getJSONObject("syncQuellen").getJSONObject("fixture-addressbook").put("etag", "new-etag")
        }
        changedBook("provider bindings removed") { target(it).remove("syncQuellen") }
        changedBook("contact synchronization flag enabled or disabled") { target(it).put("sync", false) }
        changedBook("provider write queued") {
            target(it).put("telefonWerteAenderung", JSONObject().put("request", "unexpected-provider-write"))
        }
        changedBook("tree deletion queued") {
            it.getJSONArray("baumKontaktGeloescht").put(JSONObject().put("freigabeId", "unexpected-delete"))
        }
        changedBook("provider tombstone created") {
            it.getJSONObject("geloescht").getJSONArray("kontakte").put(JSONObject().put("id", "photo-choice-contact"))
        }
    }

    @Test fun trashUnrelatedRecordsAndUnknownFieldsAreComparedAsAWholeBook() {
        changedBook("new trash entry") { it.getJSONArray("papierkorb").put(JSONObject().put("id", "new-trash")) }
        changedBook("existing trash entry removed") { it.getJSONArray("papierkorb").remove(0) }
        changedBook("another contact changed") { it.getJSONArray("kontakte").getJSONObject(1).put("notiz", "lost") }
        changedBook("unrelated event changed") { it.getJSONArray("termine").getJSONObject(0).put("titel", "changed") }
        changedBook("unrelated setting changed") { it.getJSONObject("einstellungen").getJSONObject("sync").put("enabled", true) }
        changedBook("ordinary contact field changed") { target(it).put("notiz", "overwritten") }
        changedBook("unknown contact field dropped") { target(it).remove("futureContactField") }
        changedBook("nested unknown contact array reordered") {
            target(it).getJSONObject("futureContactField").put("nested", strings("second", "first"))
        }
        changedBook("unknown book field dropped") { it.remove("futureBookField") }
        changedBook("extra unrelated book field") { it.put("unexpectedMutation", true) }
    }

    @Test fun nativeSaveRequiresANewRevisionAndPreservesTheEntireEnvelope() {
        for ((label, mutation) in listOf<Pair<String, (JSONObject) -> Unit>>(
            "same native revision" to { saved -> saved.put("revision", "native-before-revision") },
            "missing native revision" to { saved -> saved.remove("revision") },
            "changed native format" to { saved -> saved.put("format", 2) },
            "reminders enabled" to { saved -> saved.put("enabled", true) },
            "custom reminder consent enabled" to { saved -> saved.put("customEnabled", true) },
            "existing alarm removed" to { saved -> saved.put("alarms", JSONArray()) },
            "existing alarm changed" to { saved -> saved.getJSONArray("alarms").getJSONObject(0).put("at", newTime) },
            "delivered receipt removed" to { saved -> saved.put("delivered", JSONObject()) },
            "unknown native field dropped" to { saved -> saved.remove("futureNativeField") },
            "unknown native field added" to { saved -> saved.put("newNativeField", true) }
        )) changedReceipt(label) { mutation(it.getJSONObject("saved")) }
        changedReceipt("wrong pre-save format") { it.getJSONObject("before").put("format", 2) }
        changedReceipt("changed book hidden inside a valid native revision") {
            it.getJSONObject("saved").getJSONObject("data").getJSONArray("notizen").put(JSONObject().put("id", "unexpected-note"))
        }
    }

    @Test fun receiptMustBelongToThisSourceRunFixtureAndANewProcess() {
        changedReceipt("old run token") { it.put("runToken", "0".repeat(32)) }
        changedReceipt("old projection source") { it.put("sourceHash", "0".repeat(64)) }
        changedReceipt("fixture from another run") { it.getJSONObject("fixture").put("runToken", "0".repeat(32)) }
        changedReceipt("same process used for reopen") { it.put("process", reopenedProcess) }
        changedReceipt("missing predecessor PID") { it.remove("process") }
        for (pid in listOf(0, -1)) changedReceipt("invalid predecessor PID $pid") { it.put("process", pid) }
        changedReceipt("wrong receipt schema") { it.put("schema", 2) }
        for (field in listOf("schema", "runToken", "sourceHash", "fixture", "before", "saved"))
            changedReceipt("missing $field") { it.remove(field) }
        changedReceipt("fixture no longer identifies the saved contact") { it.getJSONObject("fixture").put("contactId", "different-contact") }
        changedReceipt("saved photo no longer matches the original receipt") {
            target(it.getJSONObject("saved").getJSONObject("data")).put("foto", oldPhoto)
        }
    }

    @Test fun receiptCannotUseTheLiveFileCallerPathsOrMalformedFileDigests() {
        for (name in listOf("", "tablet-vault.enc", "../checkpoint.enc", "/tmp/checkpoint.enc",
            "subdir/checkpoint.enc", "subdir\\checkpoint.enc", "checkpoint.pending", "checkpoint.enc\n",
            "bad\u0000name.enc", "bad\tname.enc", "x".repeat(253) + ".enc"))
            changedReceipt("invalid checkpoint name") { it.put("checkpoint", name) }
        changedReceipt("missing checkpoint name") { it.remove("checkpoint") }
        for (field in listOf("liveCipherSHA256", "checkpointCipherSHA256", "checkpointPlainSHA256")) {
            changedReceipt("missing $field") { it.remove(field) }
            for (hash in listOf("", "x".repeat(64), "0".repeat(63), "0".repeat(65), "A".repeat(64)))
                changedReceipt("malformed $field") { it.put(field, hash) }
        }
    }

    @Test fun expectedSourceAndRunInputsCannotDisableReceiptBinding() {
        for (wrongToken in listOf("", "x".repeat(32), "A".repeat(32), token.dropLast(1)))
            rejected("malformed expected run token") {
                ContactPhotoChoiceEvidence.receipt(receipt(), wrongToken, sourceHash, reopenedProcess)
            }
        for (wrongHash in listOf("", "x".repeat(64), "A".repeat(64), sourceHash.dropLast(1)))
            rejected("malformed expected source hash") {
                ContactPhotoChoiceEvidence.receipt(receipt(), token, wrongHash, reopenedProcess)
            }
    }

    @Test fun numericReceiptFieldsCannotCoerceStringsFractionsOrInvalidProcessIdentities() {
        for (invalid in listOf("1", 1.5, true, JSONObject.NULL, 0, -1)) {
            changedReceipt("non-integral or coerced schema $invalid") { it.put("schema", invalid) }
            for (side in listOf("before", "saved"))
                changedReceipt("non-integral or coerced $side format $invalid") {
                    it.getJSONObject(side).put("format", invalid)
                }
        }
        for (invalid in listOf(savedProcess.toString(), savedProcess + 0.5, true, JSONObject.NULL,
            0, -1, Int.MAX_VALUE.toLong() + 1, 9_007_199_254_740_992L))
            changedReceipt("invalid predecessor process $invalid") { it.put("process", invalid) }
        for (invalidCurrent in listOf(0, -1, Int.MIN_VALUE))
            rejected("invalid current process $invalidCurrent") {
                ContactPhotoChoiceEvidence.receipt(receipt(), token, sourceHash, invalidCurrent)
            }
    }

    @Test fun modificationAndContentTimesRequireActualSafeIntegers() {
        for (invalid in listOf(newTime.toString(), newTime + 0.5, true, JSONObject.NULL,
            0, -1, 9_007_199_254_740_992L)) {
            // Both fields agree: coercion must not turn a malformed pair into proof.
            changedBook("invalid but matching modification/content time $invalid") {
                target(it).put("geaendert", invalid).getJSONObject("kontaktZeit").put("zeit", invalid)
            }
            changedBook("invalid content time $invalid") {
                target(it).getJSONObject("kontaktZeit").put("zeit", invalid)
            }
        }
        for (invalidBefore in listOf(oldTime.toString(), oldTime + 0.5, true, JSONObject.NULL, 0, -1)) {
            val sample = choice()
            target(sample.before).put("geaendert", invalidBefore)
            rejected("coerced original modification time $invalidBefore") {
                ContactPhotoChoiceEvidence.selected(sample.before, sample.after, sample.fixture)
            }
        }
    }

    @Test fun objectSerializationOrderIsIrrelevantButArrayOrderAndFieldPresenceAreNot() {
        val expected = JSONObject().put("first", 1).put("second", JSONObject().put("a", true).put("b", strings("one", "two")))
        val reordered = JSONObject().put("second", JSONObject().put("b", strings("one", "two")).put("a", true)).put("first", 1)
        ContactPhotoChoiceEvidence.equal(expected, reordered, "JSON object order should not matter")
        rejected("nested array order changed") {
            ContactPhotoChoiceEvidence.equal(expected,
                copy(reordered).apply { getJSONObject("second").put("b", strings("two", "one")) }, "Changed array")
        }
        rejected("missing field silently replaced by null") {
            ContactPhotoChoiceEvidence.equal(JSONObject(), JSONObject().put("missing", JSONObject.NULL), "Missing is not null")
        }
    }
}
