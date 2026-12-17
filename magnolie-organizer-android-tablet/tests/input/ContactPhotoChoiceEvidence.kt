package io.gitlab.maik3531.magnolietabletbeta

import org.json.JSONArray
import org.json.JSONObject

/** Test-only oracle shared by JVM checks and the installed Android test APK. */
internal object ContactPhotoChoiceEvidence {
    private fun integer(value: Any): Long {
        check(value is Number && value.toDouble().isFinite() &&
            value.toDouble() == value.toLong().toDouble() && value.toDouble() in 1.0..9007199254740991.0) {
            "Expected a positive safe integer"
        }
        return value.toLong()
    }
    fun equal(expected: JSONObject, actual: JSONObject, boundary: String) {
        check(BookRestore.canonical(expected) == BookRestore.canonical(actual)) { boundary }
    }

    private fun contact(book: JSONObject, id: String): JSONObject {
        val rows = book.getJSONArray("kontakte")
        return (0 until rows.length()).map(rows::getJSONObject).single { it.getString("id") == id }
    }

    fun original(book: JSONObject, fixture: JSONObject) {
        val row = contact(book, fixture.getString("contactId"))
        check(row.getString("foto") == fixture.getString("originalFoto")) { "Original photo changed" }
        variants(row, fixture, fixture.getString("originalFoto"))
    }

    private fun variants(row: JSONObject, fixture: JSONObject, selected: String) {
        val variants = fixture.getJSONArray("variants")
        check(variants.length() == 3)
        val expected = JSONArray()
        var sources: JSONArray? = null
        for (index in 0 until variants.length()) {
            val variant = variants.getJSONObject(index)
            if (variant.getString("foto") == selected) {
                check(sources == null) { "Duplicate selected variant in fixture" }
                sources = variant.getJSONArray("quellen")
            } else expected.put(variant)
        }
        check(sources != null && expected.length() == 2)
        equal(JSONObject().put("sources", sources).put("alternatives", expected),
            JSONObject().put("sources", row.getJSONArray("fotoQuellen"))
                .put("alternatives", row.getJSONArray("fotoAlternativen")),
            "Photo alternatives, order or sources changed")
    }

    fun selected(before: JSONObject, actual: JSONObject, fixture: JSONObject) {
        original(before, fixture)
        val id = fixture.getString("contactId")
        val previous = contact(before, id)
        val changed = contact(actual, id)
        val selected = fixture.getString("selectedFoto")
        check(selected != fixture.getString("originalFoto") && selected != fixture.getString("otherFoto"))
        check(changed.getString("foto") == selected && changed.get("fotoManuell") == true && !changed.has("fotoQuelle")) {
            "The direct photo choice was not applied"
        }
        variants(changed, fixture, selected)
        val time = integer(changed.get("geaendert"))
        val stamp = changed.getJSONObject("kontaktZeit")
        check(time > integer(previous.get("geaendert")) && stamp.length() == 2 &&
            integer(stamp.get("zeit")) == time && stamp.getString("hash").matches(Regex("[0-9a-f]{64}"))) {
            "The asynchronous contact timestamp has not settled"
        }
        val expected = JSONObject(before.toString())
        val expectedContact = contact(expected, id)
        for (field in listOf("foto", "fotoManuell", "fotoQuellen", "fotoAlternativen", "geaendert", "kontaktZeit"))
            expectedContact.put(field, changed.get(field))
        expectedContact.remove("fotoQuelle")
        equal(expected, actual, "Photo choice changed unrelated contact fields, providers, trash or book data")
    }

    fun nativeSave(before: JSONObject, after: JSONObject, fixture: JSONObject) {
        check(integer(before.get("format")) == 1L && integer(after.get("format")) == 1L)
        check(before.getString("revision") != after.getString("revision")) { "No new native save revision" }
        selected(before.getJSONObject("data"), after.getJSONObject("data"), fixture)
        val expected = JSONObject(before.toString()).put("revision", after.getString("revision"))
            .put("data", after.getJSONObject("data"))
        equal(expected, after, "Photo save changed native consent, alarms or other envelope fields")
    }

    fun receipt(receipt: JSONObject, token: String, sourceHash: String, currentProcess: Int) {
        check(token.matches(Regex("[0-9a-f]{32}")) && sourceHash.matches(Regex("[0-9a-f]{64}")))
        check(currentProcess > 0 && integer(receipt.get("schema")) == 1L && receipt.getString("runToken") == token &&
            receipt.getString("sourceHash") == sourceHash && integer(receipt.get("process")) <= Int.MAX_VALUE &&
            integer(receipt.get("process")) != currentProcess.toLong() && receipt.getJSONObject("fixture").getString("runToken") == token) {
            "Photo reopen receipt does not belong to this cold run"
        }
        for (field in listOf("liveCipherSHA256", "checkpointCipherSHA256", "checkpointPlainSHA256"))
            check(receipt.getString(field).matches(Regex("[0-9a-f]{64}"))) { "Missing native file digest" }
        val name = receipt.getString("checkpoint")
        check(name.isNotEmpty() && name.length <= 256 && name.endsWith(".enc") &&
            name != "tablet-vault.enc" && '/' !in name && '\\' !in name && name.none { it.code < 32 }) {
            "Invalid separate photo-checkpoint filename"
        }
        nativeSave(receipt.getJSONObject("before"), receipt.getJSONObject("saved"), receipt.getJSONObject("fixture"))
    }
}
