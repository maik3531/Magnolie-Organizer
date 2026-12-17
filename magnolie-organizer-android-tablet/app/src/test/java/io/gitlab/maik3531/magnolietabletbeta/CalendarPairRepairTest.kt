package io.gitlab.maik3531.magnolietabletbeta

import io.gitlab.maik3531.magnolienotes.daten.DatenDateiKrypto
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import java.nio.file.Files
import java.util.UUID
import javax.crypto.KeyGenerator

class CalendarPairRepairTest {
    private val canonicalUid = "caldav-series-1-magnolie-instanz-1201680171431eb3"
    private val legacyUid = "caldav-series-1-magnolie-instanz-7f5e24178d89f683"
    private val keptId = "fixture-original-appointment"
    private val removedId = "fixture-duplicate-appointment"
    private val at = 1_900_000_000_000L
    private val epoch = UUID.fromString("12345678-1234-1234-1234-123456789abc")

    private fun book(): JSONObject {
        val fixture = javaClass.getResourceAsStream("/calendar-import-v2.0.30.json")!!
            .bufferedReader().use { JSONObject(it.readText()) }.getJSONArray("cases")
        val source = (0 until fixture.length()).map(fixture::getJSONObject)
            .single { it.getString("name") == "caldav-series-resource" }.getString("importSource")
        val records = ICalendarImport.decode(source.toByteArray(), "UTC", sourceName = "qualified-series.ics").appointments
        val canonical = records.single { it.getString("uid") == canonicalUid }
            .put("id", removedId).put("aufgaben", JSONArray(listOf("fixture-task")))
        val legacy = JSONObject(canonical.toString()).put("id", keptId).put("uid", legacyUid).put("aufgaben", JSONArray())
        val master = records.first().put("id", "fixture-series-master")
        return JSONObject().put("version", 6).put("termine", JSONArray().put(master).put(canonical).put(legacy))
            .put("aufgaben", JSONArray().put(JSONObject().put("id", "fixture-task").put("vonTermin", removedId)))
            .put("notizen", JSONArray().put(JSONObject().put("text", "Separate note")))
            .put("kontakte", JSONArray()).put("einstellungen", JSONObject().put("language", "en"))
    }

    @Test fun exactHistoricalPairRetainsOriginalIdAndMovesOnlyConfirmedBacklink() {
        val book = book()
        val before = book.toString()
        val proposal = proposeCalendarPairRepair(book, JSONArray(), JSONObject())!!
        assertEquals(keptId, proposal.retainedId)
        assertEquals(removedId, proposal.removedId)
        val rows = proposal.book.getJSONArray("termine")
        assertEquals(2, rows.length())
        assertEquals(legacyUid, rows.getJSONObject(1).getString("uid"))
        assertEquals("fixture-task", rows.getJSONObject(1).getJSONArray("aufgaben").getString(0))
        assertEquals(keptId, proposal.book.getJSONArray("aufgaben").getJSONObject(0).getString("vonTermin"))
        assertEquals(BookRestore.canonical(book.getJSONArray("termine").getJSONObject(0)), BookRestore.canonical(rows.getJSONObject(0)))
        assertEquals(book.getJSONArray("notizen").toString(), proposal.book.getJSONArray("notizen").toString())
        assertEquals(before, book.toString())
        assertNull(proposeCalendarPairRepair(proposal.book, JSONArray(), JSONObject()))
    }

    @Test fun sameStoredUidTransfersKnownLinksButLeavesDifferentExceptionsAndUnknownReferencesAlone() {
        val original = book()
        val rows = original.getJSONArray("termine")
        val kept = rows.getJSONObject(1)
        val other = rows.getJSONObject(2)
        other.put("uid", canonicalUid)
        kept.put("unknownMetadata", JSONObject().put("wireLink", canonicalUid))
        other.put("unknownMetadata", kept.getJSONObject("unknownMetadata"))
        kept.put("aufgaben", JSONArray())
        other.put("aufgaben", JSONArray().put("fixture-task"))
        original.getJSONArray("aufgaben").getJSONObject(0).put("vonTermin", keptId)
        // The first same-UID row stays, irrespective of how a historical alias would be ordered.
        val proposal = proposeCalendarPairRepair(original, JSONArray(), JSONObject())!!
        assertEquals(removedId, proposal.retainedId)
        assertEquals(keptId, proposal.removedId)
        assertEquals(canonicalUid, proposal.book.getJSONArray("termine").getJSONObject(1)
            .getJSONObject("unknownMetadata").getString("wireLink"))
        assertEquals(removedId, proposal.book.getJSONArray("aufgaben").getJSONObject(0).getString("vonTermin"))
        val independent = JSONObject(original.toString())
        val raw = independent.getJSONArray("termine").getJSONObject(2).getJSONArray("icsRoundtrip")
        for (index in 0 until raw.length()) {
            val line = raw.getString(index)
            if (line.startsWith("RECURRENCE-ID")) raw.put(index, line.substringBefore(':') + ":20261103T100000")
        }
        assertNull(proposeCalendarPairRepair(independent, JSONArray(), JSONObject()))
        val unknownLink = JSONObject(original.toString()).put("unknownReference", keptId)
        assertNull(proposeCalendarPairRepair(unknownLink, JSONArray(), JSONObject()))
        val changed = JSONObject(original.toString())
        changed.getJSONArray("termine").getJSONObject(2).getJSONObject("unknownMetadata").put("wireLink", "different")
        assertNull(proposeCalendarPairRepair(changed, JSONArray(), JSONObject()))
        val third = JSONObject(other.toString()).put("id", "third-appointment")
        rows.put(third)
        assertNull(proposeCalendarPairRepair(original, JSONArray(), JSONObject()))
    }

    @Test fun confirmedSameUidRepairPreservesEncryptedOriginalAndModeSpecificGroupReceipts() {
        val directory = Files.createTempDirectory("same-uid-calendar-pair-repair").toFile()
        try {
            val identity = KeyGenerator.getInstance("AES").generateKey()
            val vault = Vault(directory, { identity })
            val book = book()
            val rows = book.getJSONArray("termine")
            val kept = rows.getJSONObject(1).put("aufgaben", JSONArray())
            val other = rows.getJSONObject(2).put("uid", canonicalUid)
            book.put("aufgaben", JSONArray())
            val source = kept.getString("icsQuelleId")
            val active = JSONArray()
            for (id in listOf(other.getString("id"), kept.getString("id"))) {
                for (mode in listOf("standard", "alarm-end-60")) {
                    active.put(JSONObject().put("id", "kalender:$id:$mode:$at").put("at", at)
                        .put("section", "kalender").put("title", "Test reminder").put("custom", false)
                        .put("deliveryKey", alarmKey("kalender", source, id, at, mode)))
                }
            }
            val initial = vault.openSession().session.also(vault::activate)
            val current = vault.save(initial, book.toString(), active)
            val grouped = current.getJSONArray("alarms")
            assertEquals(2, grouped.length())
            val delivered = (0 until grouped.length()).map(grouped::getJSONObject).single {
                JSONArray(alarmDeliveryKey(it)).getString(4) == "standard"
            }
            current.put("enabled", true).getJSONObject("delivered").put(alarmDeliveryKey(delivered), at)
            vault.write(current)
            val live = directory.resolve("tablet-vault.enc")
            val before = live.readBytes()
            val first = vault.openSession(offerCalendarRepair = true)
            vault.cancelCalendarPairRepair(first.session, first.calendarRepair!!.token)
            assertArrayEquals(before, live.readBytes())
            val next = vault.openSession(offerCalendarRepair = true)
            vault.repairCalendarPair(next.session, next.calendarRepair!!.token)
            assertThrows(IllegalStateException::class.java) { vault.repairCalendarPair(next.session, next.calendarRepair.token) }
            val backup = directory.listFiles()!!.single { it.name.startsWith("before-calendar-pair-repair-") }
            assertArrayEquals(before, backup.readBytes())
            val reopened = Vault(directory, { identity }).openSession(offerCalendarRepair = true)
            val value = reopened.value!!
            assertNull(reopened.calendarRepair)
            assertEquals(2, value.getJSONObject("data").getJSONArray("termine").length())
            assertEquals(at, value.getJSONObject("delivered").getLong(alarmKey("kalender", source, removedId, at, "standard")))
            assertEquals(listOf(alarmKey("kalender", source, removedId, at, "alarm-end-60")),
                eligibleAlarms(value, at).map(::alarmDeliveryKey))
        } finally { directory.deleteRecursively() }
    }

    @Test fun changedIdentityDataAndUnexplainedReferencesStopTheProposal() {
        val changes: List<(JSONObject, JSONArray, JSONObject) -> Unit> = listOf(
            { _, _, drop -> drop.put("uid", "$canonicalUid-other") },
            { _, _, drop -> drop.put("notiz", "Edited independently") },
            { _, _, drop -> drop.put("icsQuelleId", "other-feed") },
            { _, _, drop -> drop.put("syncKalenderUid", "other-account") },
            { _, _, drop -> drop.remove("aufgaben") },
            { _, _, drop -> drop.getJSONArray("icsRoundtrip").put("RECURRENCE-ID;TZID=Europe/Berlin:20261102T100000") },
            { _, rows, drop -> rows.put(JSONObject(drop.toString()).put("uid", "third-alias").put("id", "third-row")) },
            { _, rows, drop ->
                val alternate = JSONObject(drop.toString()).put("uid", "third-alias").put("id", "third-row")
                val raw = alternate.getJSONArray("icsRoundtrip")
                for (i in 0 until raw.length()) {
                    val line = raw.getString(i)
                    if (line.startsWith("RECURRENCE-ID;")) raw.put(i, line.replace("TZID=", "tzid="))
                }
                rows.put(alternate)
            },
            { _, rows, _ -> rows.put(JSONObject().put("id", "other-row").put("uid", canonicalUid)) },
            { book, _, _ -> book.put("unknownReference", JSONObject().put(removedId, "opaque")) },
            { book, _, _ -> book.getJSONArray("aufgaben").getJSONObject(0).put("vonTermin", "third-appointment") },
        )
        for ((index, change) in changes.withIndex()) {
            val book = book()
            val rows = book.getJSONArray("termine")
            change(book, rows, rows.getJSONObject(1))
            val before = book.toString()
            assertNull("Change $index was accepted", proposeCalendarPairRepair(book, JSONArray(), JSONObject()))
            assertEquals(before, book.toString())
        }
    }

    private fun seed(vault: Vault): String {
        val book = book()
        val source = book.getJSONArray("termine").getJSONObject(1).getString("icsQuelleId")
        val receipt = "[\"kalender\",${CalendarIdentity.quote(source)},\"$removedId\",$at]"
        val alarm = JSONObject().put("id", "kalender:$removedId:absolute:$at")
            .put("deliveryKey", receipt).put("at", at).put("section", "kalender")
            .put("title", "Test reminder").put("custom", false)
        val session = vault.openSession().session.also(vault::activate)
        val state = vault.save(session, book.toString(), JSONArray().put(alarm))
        val saved = state.getJSONObject("data")
        saved.put("syncEpoch", epoch.toString()).put("syncMetadaten", JSONObject().put("syncEpoch", epoch.toString()))
        saved.getJSONObject("einstellungen").put("sync", JSONObject().put("syncEpoch", epoch.toString()))
        state.put("enabled", true).put("customEnabled", true).getJSONObject("delivered").put(receipt, at)
        vault.write(state)
        return receipt
    }

    @Test fun approvedVaultRepairKeepsExactOriginalReceiptsAndEpochThroughNextSave() {
        val directory = Files.createTempDirectory("calendar-pair-repair").toFile()
        try {
            val key = KeyGenerator.getInstance("AES").generateKey()
            val vault = Vault(directory, { key })
            val oldKey = seed(vault)
            val live = directory.resolve("tablet-vault.enc")
            val original = live.readBytes()
            val offered = vault.openSession(offerCalendarRepair = true)
            val session = offered.session
            val offer = offered.calendarRepair!!
            val token = offer.token
            assertEquals(2, offer.preview.getJSONArray("termine").length())
            assertEquals(keptId, offer.retainedId)
            assertArrayEquals(original, live.readBytes())
            assertEquals(listOf(live.name), directory.list()!!.toList())
            val repaired = vault.repairCalendarPair(session, token)
            assertEquals(session.id, repaired.session.id)
            assertNotEquals(session.revision, repaired.session.revision)
            assertThrows(IllegalStateException::class.java) { vault.repairCalendarPair(session, token) }
            val backup = directory.listFiles()!!.single { it.name.startsWith("before-calendar-pair-repair-") }
            assertArrayEquals(original, backup.readBytes())
            val encryptedOriginal = DatenDateiKrypto({ key }).entschluesseln(backup.readBytes(), live.name)
            assertEquals(3, parseObject(decodeUtf8(encryptedOriginal)).getJSONObject("data").getJSONArray("termine").length())

            val recovered = Vault(directory, { key })
            val fresh = recovered.openSession(offerCalendarRepair = true)
            assertEquals(repaired.session.revision, fresh.session.revision)
            val value = fresh.value!!
            val data = value.getJSONObject("data")
            assertEquals(2, data.getJSONArray("termine").length())
            assertEquals(epoch, BookRestore.persistedEpoch(data))
            assertTrue(value.getBoolean("enabled"))
            assertTrue(value.getBoolean("customEnabled"))
            val receipts = value.getJSONObject("delivered")
            val alarms = value.getJSONArray("alarms")
            val rebased = alarmDeliveryKey(alarms.getJSONObject(0))
            assertEquals(at, receipts.getLong(rebased))
            assertFalse(receipts.has(oldKey))
            assertTrue(eligibleAlarms(value, at).isEmpty())
            assertNull(fresh.calendarRepair)
            recovered.activate(fresh.session)
            val saved = recovered.save(fresh.session, data.toString(), alarms)
            assertNotEquals(fresh.session.revision, saved.getString("revision"))
            val afterSave = Vault(directory, { key }).openSession().value!!
            assertEquals(at, afterSave.getJSONObject("delivered").getLong(rebased))
            assertEquals(keptId, afterSave.getJSONObject("data").getJSONArray("aufgaben").getJSONObject(0).getString("vonTermin"))
            assertEquals(epoch, BookRestore.persistedEpoch(afterSave.getJSONObject("data")))
        } finally { directory.deleteRecursively() }
    }

    @Test fun contactAndCalendarRecoveryCopiesKeepTheirOwnEncryptedPreimages() {
        val directory = Files.createTempDirectory("tablet-independent-recovery").toFile()
        try {
            val key = KeyGenerator.getInstance("AES").generateKey()
            val vault = Vault(directory, { key })
            seed(vault)
            val live = directory.resolve("tablet-vault.enc")
            val session = vault.openSession().session.also(vault::activate)
            val beforeMerge = live.readBytes()
            vault.checkpointContacts(session, ContactCheckpoint.MERGE)
            vault.write(vault.read()!!.put("enabled", false))
            val beforePhoto = live.readBytes()
            vault.checkpointContacts(session, ContactCheckpoint.PHOTO)
            val next = vault.read()!!
            next.getJSONObject("data").getJSONArray("notizen").getJSONObject(0).put("text", "Edited independently")
            vault.write(next)
            val beforeCalendar = live.readBytes()
            assertFalse(beforeMerge.contentEquals(beforePhoto))
            assertFalse(beforePhoto.contentEquals(beforeCalendar))
            val offered = vault.openSession(offerCalendarRepair = true)
            vault.repairCalendarPair(offered.session, offered.calendarRepair!!.token)
            val mergeBackup = directory.resolve("before-contact-merge.enc")
            val photoBackup = directory.resolve("before-contact-photo.enc")
            val calendarBackup = directory.listFiles()!!.single { it.name.startsWith("before-calendar-pair-repair-") }
            assertArrayEquals(beforeMerge, mergeBackup.readBytes())
            assertArrayEquals(beforePhoto, photoBackup.readBytes())
            assertArrayEquals(beforeCalendar, calendarBackup.readBytes())

            assertTrue(live.delete())
            assertThrows(IllegalStateException::class.java) { Vault(directory, { key }).openSession() }
            assertTrue(mergeBackup.delete())
            assertThrows(IllegalStateException::class.java) { Vault(directory, { key }).openSession() }
            assertTrue(photoBackup.delete())
            assertThrows(IllegalStateException::class.java) { Vault(directory, { key }).openSession() }
            assertFalse(live.exists())
        } finally { directory.deleteRecursively() }
    }

    @Test fun cancelledAndStaleApprovalsCannotWriteAndBackupFailureIsRetryable() {
        val directory = Files.createTempDirectory("calendar-pair-repair-fence").toFile()
        try {
            val key = KeyGenerator.getInstance("AES").generateKey()
            val vault = Vault(directory, { key })
            seed(vault)
            val declined = vault.openSession(offerCalendarRepair = true)
            val cancelled = declined.calendarRepair!!.token
            vault.cancelCalendarPairRepair(declined.session, cancelled)
            assertThrows(IllegalStateException::class.java) { vault.repairCalendarPair(declined.session, cancelled) }
            val offered = vault.openSession(offerCalendarRepair = true)
            val session = offered.session
            val stale = offered.calendarRepair!!.token
            val latest = vault.read()!!.put("customEnabled", false)
            vault.write(latest)
            val live = directory.resolve("tablet-vault.enc")
            val updated = live.readBytes()
            assertEquals(session.revision, latest.getString("revision"))
            assertThrows(IllegalStateException::class.java) { vault.repairCalendarPair(session, stale) }
            assertArrayEquals(updated, live.readBytes())
            assertEquals(listOf(live.name), directory.list()!!.toList())

            val failing = Vault(directory, { key }, { mark ->
                if (mark == "calendar-repair-backup-sync") error("Synthetic failure before live commit")
            })
            val loaded = failing.openSession(offerCalendarRepair = true)
            val token = loaded.calendarRepair!!.token
            assertThrows(IllegalStateException::class.java) { failing.repairCalendarPair(loaded.session, token) }
            assertArrayEquals(updated, live.readBytes())
            val backup = directory.listFiles()!!.single { it.name.startsWith("before-calendar-pair-repair-") }
            assertArrayEquals(updated, backup.readBytes())

            val retry = vault.openSession(offerCalendarRepair = true)
            assertThrows(IllegalStateException::class.java) { vault.repairCalendarPair(retry.session, token) }
            val result = vault.repairCalendarPair(retry.session, retry.calendarRepair!!.token).value!!
            assertFalse(result.getBoolean("customEnabled"))
            assertArrayEquals(updated, backup.readBytes())
            assertEquals(2, directory.listFiles()!!.size)
        } finally { directory.deleteRecursively() }
    }
}
