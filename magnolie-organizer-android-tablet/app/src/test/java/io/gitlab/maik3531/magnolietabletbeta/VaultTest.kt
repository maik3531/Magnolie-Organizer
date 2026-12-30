package io.gitlab.maik3531.magnolietabletbeta

import io.gitlab.maik3531.magnolienotes.daten.DatenDateiKrypto
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.Rule
import org.junit.rules.Timeout
import java.nio.file.Files
import javax.crypto.KeyGenerator

class VaultTest {
    @get:Rule val deadline: Timeout = Timeout.seconds(30)
    private fun key() = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
    private fun data(title: String = "Test") = JSONObject().put("version",6)
        .put("termine",JSONArray().put(JSONObject().put("id","one").put("titel",title)))
        .put("aufgaben",JSONArray()).put("kontakte",JSONArray()).put("notizen",JSONArray())
        .put("einstellungen",JSONObject().put("regional",JSONObject().put("language","en")))
    private fun alarm(custom: Boolean = false) = JSONObject().put("id","a").put("at",100000L)
        .put("title","Private task").put("section","aufgaben").put("custom",custom)
    private fun reject(block: () -> Unit) { try { block(); fail("Must reject") } catch (_: Exception) {} }
    private fun restoredPayload(expected:JSONObject,actual:JSONObject) {
        for(key in expected.keys().asSequence()) {
            if(key=="einstellungen") {
                val source=expected.getJSONObject(key);val target=actual.getJSONObject(key)
                for(setting in source.keys().asSequence()) assertTrue(setting,jsonValuesEqual(source.get(setting),target.get(setting)))
            } else assertTrue(key,jsonValuesEqual(expected.get(key),actual.get(key)))
        }
        assertEquals(expected.keys().asSequence().toSet()+setOf("syncEpoch","syncMetadaten","geloescht","tombstones","baumKontaktGeloescht","syncNachRestore","personalSync"),actual.keys().asSequence().toSet())
        val epoch=actual.getString("syncEpoch");java.util.UUID.fromString(epoch)
        assertEquals(epoch,actual.getJSONObject("syncMetadaten").getString("syncEpoch"))
        assertEquals(epoch,actual.getJSONObject("einstellungen").getJSONObject("sync").getString("syncEpoch"))
        assertTrue(actual.getJSONObject("syncNachRestore").getBoolean("additiv"))
    }
    private fun Vault.session(): DocumentSession = openSession().session.also { activate(it) }
    // Unrelated primitive tests explicitly start a new loaded/acknowledged page per operation.
    private fun Vault.save(text: String, alarms: JSONArray): JSONObject = save(session(),text,alarms)
    private fun Vault.replace(text: String) { val page=session(); replace(page,prepareImport(page,text)) }

    @Test fun contributorFlagSurvivesReopenOnlyInSelectedBook() {
        val root = Files.createTempDirectory("tablet-contributor").toFile()
        try {
            val dirA = Files.createDirectory(root.toPath().resolve("A")).toFile()
            val dirB = Files.createDirectory(root.toPath().resolve("B")).toFile()
            val keyA = key()
            val keyB = key()
            fun openA() = Vault(dirA, { keyA })
            fun openB() = Vault(dirB, { keyB })
            val flag = "contributorFreigeschaltet"
            fun book(title: String, enabled: Boolean) = data(title).also {
                it.getJSONObject("einstellungen").put("allgemein", JSONObject().put(flag, enabled))
            }
            fun verify(loaded: LoadedDocument, title: String, enabled: Boolean): JSONObject {
                val actual = requireNotNull(loaded.value).getJSONObject("data")
                validateData(actual)
                assertEquals(enabled, actual.getJSONObject("einstellungen").getJSONObject("allgemein").get(flag))
                assertTrue(jsonValuesEqual(book(title, enabled), actual))
                return actual
            }
            openA().save(book("A", false).toString(), JSONArray())
            openB().save(book("B", false).toString(), JSONArray())
            val fileB = dirB.resolve("tablet-vault.enc")
            val originalB = fileB.readBytes()
            verify(openB().openSession(), "B", false)
            val writer = openA()
            val loaded = writer.openSession()
            val edited = verify(loaded, "A", false)
            edited.getJSONObject("einstellungen").getJSONObject("allgemein").put(flag, true)
            writer.activate(loaded.session)
            writer.save(loaded.session, edited.toString(), JSONArray())
            verify(openA().openSession(), "A", true)
            verify(openB().openSession(), "B", false)
            assertArrayEquals(originalB, fileB.readBytes())
        } finally { root.deleteRecursively() }
    }

    @Test fun schoolHolidayReceiptsSurviveOptOutDateChangeAndRestart() {
        val directory = Files.createTempDirectory("tablet-holiday-once").toFile()
        try {
            val identity = key(); val vault = Vault(directory, { identity })
            val book = data().also { it.getJSONObject("einstellungen").put("erinnerung",
                JSONObject().put("an", true).put("schulferienEinmal", true)) }
            val key = "school-holiday-once:" + "a".repeat(64)
            fun row(at: Long = 100000L) = alarm().put("id", key).put("deliveryKey", key)
                .put("section", "kalender").put("at", at)
            val current = vault.save(book.toString(), JSONArray().put(row()))
            current.put("enabled", true).getJSONObject("delivered").put(key, 100000L)
            vault.write(current)
            book.getJSONObject("einstellungen").getJSONObject("erinnerung").put("schulferienEinmal", false)
            val disabled = vault.save(book.toString(), JSONArray())
            assertTrue(disabled.getJSONObject("delivered").has(key))
            book.getJSONObject("einstellungen").getJSONObject("erinnerung").put("schulferienEinmal", true)
            val later = 100000L + 100L * 86400000L
            val enabled = Vault(directory, { identity }).save(book.toString(), JSONArray().put(row(later)))
            assertTrue(enabled.getJSONObject("delivered").has(key))
            assertTrue(eligibleAlarms(enabled, later).isEmpty())
            assertTrue(Vault(directory, { identity }).read()!!.getJSONObject("delivered").has(key))
        } finally { directory.deleteRecursively() }
    }

    @Test fun schoolHolidayProjectionRequiresOptInAndCalendarKey() {
        val directory = Files.createTempDirectory("tablet-holiday-once-invalid").toFile()
        try {
            val identity = key(); val vault = Vault(directory, { identity })
            val book = data()
            val key = "school-holiday-once:" + "a".repeat(64)
            val row = alarm().put("id", key).put("deliveryKey", key).put("section", "kalender")
            reject { vault.save(book.toString(), JSONArray().put(row)) }
            book.getJSONObject("einstellungen").put("erinnerung", JSONObject().put("an", true).put("schulferienEinmal", true))
            vault.save(book.toString(), JSONArray().put(row))
            reject { vault.save(book.toString(), JSONArray().put(JSONObject(row.toString()).put("custom", true))) }
            reject { vault.save(book.toString(), JSONArray().put(JSONObject(row.toString()).put("id", "changed"))) }
            reject { vault.save(book.toString(), JSONArray().put(JSONObject(row.toString()).put("deliveryAliases", JSONArray()))) }
        } finally { directory.deleteRecursively() }
    }

    @Test fun damagedHolidayLedgerIsNotNormalizedIntoEmptyReceipts() {
        val directory = Files.createTempDirectory("tablet-holiday-once-ledger").toFile()
        try {
            val identity = key(); val vault = Vault(directory, { identity })
            val saved = vault.save(data().toString(), JSONArray())
            val file = java.io.File(directory, "tablet-vault.enc")
            val original = file.readBytes()
            for (bad in listOf(JSONObject.NULL, JSONArray(), JSONObject().put("school-holiday-once:broken", 1L),
                    JSONObject().put("school-holiday-once:" + "a".repeat(64), "1"))) {
                val changed = JSONObject(saved.toString()).put("delivered", bad)
                reject { vault.write(changed) }
                assertEquals(0, Vault(directory, { identity }).read()!!.getJSONObject("delivered").length())
                val damaged = DatenDateiKrypto(key = { identity })
                    .verschluesseln(changed.toString().toByteArray(Charsets.UTF_8), file.name)
                file.writeBytes(damaged)
                reject { Vault(directory, { identity }).read() }
                reject { Vault(directory, { identity }).save(data().toString(), JSONArray()) }
                assertArrayEquals(damaged, file.readBytes())
                file.writeBytes(original)
            }
        } finally { directory.deleteRecursively() }
    }

    @Test fun encryptedRoundtripAndFreshNonce() {
        val dir=Files.createTempDirectory("tablet-test").toFile()
        try {
            val key=key(); val vault=Vault(dir,{key})
            assertNull(vault.read())
            vault.save(data("private-calendar-title").toString(),JSONArray())
            val first=dir.resolve("tablet-vault.enc").readBytes()
            assertFalse(String(first).contains("private-calendar-title"))
            assertEquals("private-calendar-title",vault.read()!!.getJSONObject("data").getJSONArray("termine").getJSONObject(0).getString("titel"))
            vault.save(data("private-calendar-title").toString(),JSONArray())
            assertFalse(first.contentEquals(dir.resolve("tablet-vault.enc").readBytes()))
        } finally { dir.deleteRecursively() }
    }
    @Test fun corruptionAndMissingKeyNeverProduceEmptyState() {
        val dir=Files.createTempDirectory("tablet-test").toFile()
        try {
            val key=key(); val vault=Vault(dir,{key}); vault.save(data().toString(),JSONArray())
            reject { Vault(dir,{key()}).read() }
            val file=dir.resolve("tablet-vault.enc")
            file.writeBytes(file.readBytes().also {it[it.lastIndex]=(it.last().toInt() xor 1).toByte()})
            reject { vault.read() }
        } finally { dir.deleteRecursively() }
    }
    @Test fun everyDurabilityFailureWithholdsSuccessAndLeavesACompleteVersion() {
        for (boundary in listOf("file-sync","rename","directory-sync")) {
            val dir=Files.createTempDirectory("tablet-test").toFile()
            try {
                val key=key(); val vault=Vault(dir,{key}); vault.save(data("old").toString(),JSONArray())
                reject { Vault(dir,{key},{if(it==boundary) error("injected I/O failure")})
                    .save(data("new").toString(),JSONArray()) }
                val actual=vault.read()!!.getJSONObject("data").getJSONArray("termine").getJSONObject(0).getString("titel")
                assertEquals(if(boundary=="file-sync") "old" else "new",actual)
            } finally {dir.deleteRecursively()}
        }
    }
    @Test fun interruptedFirstWriteIsNotTreatedAsFirstLaunch() {
        val dir=Files.createTempDirectory("tablet-test").toFile()
        try {
            val key=key()
            reject {Vault(dir,{key},{if(it=="file-sync") error("crash")}).save(data().toString(),JSONArray())}
            reject {Vault(dir,{key}).read()}
        } finally {dir.deleteRecursively()}
    }

    @Test fun contactCheckpointsKeepSeparateExactEncryptedRevisions() {
        val directory = Files.createTempDirectory("tablet-contact-checkpoint").toFile()
        try {
            val identity = key()
            val vault = Vault(directory, { identity })
            val first = vault.session()
            val merge = directory.resolve("before-contact-merge.enc")
            val photo = directory.resolve("before-contact-photo.enc")
            val deletion = directory.resolve("before-contact-delete.enc")
            reject { vault.checkpointContacts(first, ContactCheckpoint.MERGE) }
            reject { vault.checkpointContacts(first, ContactCheckpoint.DELETE) }
            val saved = vault.save(first, data("Original record").toString(), JSONArray())
            val current = first.copy(revision = saved.getString("revision"))
            reject { vault.checkpointContacts(first, ContactCheckpoint.MERGE) }
            assertFalse(merge.exists())

            val live = directory.resolve("tablet-vault.enc")
            val original = live.readBytes()
            vault.checkpointContacts(current, ContactCheckpoint.MERGE)
            assertArrayEquals(original, merge.readBytes())
            assertArrayEquals(original, live.readBytes())
            val updated = vault.save(current, data("Later revision").toString(), JSONArray())
            val later = current.copy(revision = updated.getString("revision"))
            reject { vault.checkpointContacts(current, ContactCheckpoint.PHOTO) }
            assertFalse(photo.exists())
            val updatedBytes = live.readBytes()
            assertFalse(original.contentEquals(updatedBytes))
            vault.checkpointContacts(later, ContactCheckpoint.PHOTO)
            assertArrayEquals(original, merge.readBytes())
            assertArrayEquals(updatedBytes, photo.readBytes())
            assertArrayEquals(updatedBytes, live.readBytes())

            val final = vault.save(later, data("Before deletion").toString(), JSONArray())
            val deleting = later.copy(revision = final.getString("revision"))
            reject { vault.checkpointContacts(later, ContactCheckpoint.DELETE) }
            assertFalse(deletion.exists())
            val deletionBytes = live.readBytes()
            vault.checkpointContacts(deleting, ContactCheckpoint.DELETE)
            assertArrayEquals(original, merge.readBytes())
            assertArrayEquals(updatedBytes, photo.readBytes())
            assertArrayEquals(deletionBytes, deletion.readBytes())
            vault.save(deleting, data("After deletion").toString(), JSONArray())
            assertArrayEquals(deletionBytes, deletion.readBytes())

            assertTrue(live.delete())
            val fresh = Vault(directory, { identity })
            reject { fresh.openSession() }
            assertTrue(merge.delete())
            reject { fresh.openSession() }
            assertTrue(photo.delete())
            reject { fresh.openSession() }
            NioStorageFileOps.writeAndSync(live, deletion.readBytes(), MAX_BYTES + 1024)
            assertEquals(deleting.revision, fresh.openSession().session.revision)
        } finally { directory.deleteRecursively() }
    }

    @Test fun contactCheckpointFailureLeavesTheLiveBookWritable() {
        val directory = Files.createTempDirectory("tablet-contact-checkpoint-failure").toFile()
        try {
            var failCheckpoint = true
            val identity = key()
            val vault = Vault(directory, { identity }, { step ->
                if (failCheckpoint && step == "contact-backup-sync") error("snapshot readback interrupted")
            })
            val first = vault.session()
            val saved = vault.save(first, data().toString(), JSONArray())
            val current = first.copy(revision = saved.getString("revision"))
            val live = directory.resolve("tablet-vault.enc")
            val original = live.readBytes()
            reject { vault.checkpointContacts(current, ContactCheckpoint.PHOTO) }
            reject { vault.checkpointContacts(current, ContactCheckpoint.DELETE) }
            assertArrayEquals(original, live.readBytes())
            assertTrue(vault.isWritable(current))
            failCheckpoint = false
            vault.checkpointContacts(current, ContactCheckpoint.PHOTO)
            assertArrayEquals(original, directory.resolve("before-contact-photo.enc").readBytes())
            vault.checkpointContacts(current, ContactCheckpoint.DELETE)
            assertArrayEquals(original, directory.resolve("before-contact-delete.enc").readBytes())
        } finally { directory.deleteRecursively() }
    }

    @Test fun importKeepsEncryptedBackupAndRevokesAllNotificationConsent() {
        val dir=Files.createTempDirectory("tablet-test").toFile()
        try {
            val key=key(); val vault=Vault(dir,{key}); val state=vault.save(data("old").toString(),JSONArray().put(alarm(true)))
            state.put("enabled",true).put("customEnabled",true); vault.write(state)
            vault.replace(data("new").toString())
            assertTrue(dir.resolve("before-import.enc").length()>0)
            assertFalse(String(dir.resolve("before-import.enc").readBytes()).contains("old"))
            assertFalse(vault.read()!!.getBoolean("enabled")); assertFalse(vault.read()!!.getBoolean("customEnabled"))
            assertEquals(0,vault.read()!!.getJSONArray("alarms").length())
        } finally {dir.deleteRecursively()}
    }
    @Test fun portablePasswordRoundtripRejectsWrongPasswordAndTampering() {
        val clear=data("Export beta").toString()
        val sealed=Portable.seal(clear,"a-good-password".toCharArray())
        assertFalse(sealed.contains("Export beta"))
        assertEquals(clear,Portable.open(sealed,"a-good-password".toCharArray()))
        reject {Portable.open(sealed,"a-wrong-password".toCharArray())}
        val obj=JSONObject(sealed); obj.put("iterations",1)
        reject {Portable.open(obj.toString(),"a-good-password".toCharArray())}
        reject {Portable.seal(clear,"short".toCharArray())}
    }
    @Test fun validationBoundsDepthAndRejectsInvalidEncoding() {
        reject {parseObject("{\"a\":"+"[".repeat(65)+"0"+"]".repeat(65)+"}")}
        reject {parseObject("{} trailing")}
        reject {decodeUtf8(byteArrayOf(0xc3.toByte(),0x28))}
        reject {validateData(JSONObject("{\"version\":6,\"termine\":[]}"))}
        assertEquals(6,parseObject(data().toString()).getInt("version"))
    }
    @Test fun backgroundAlarmConsentDeletionReceiptAndExpiry() {
        val state=JSONObject().put("enabled",false).put("customEnabled",false)
            .put("alarms",JSONArray().put(alarm(true))).put("delivered",JSONObject())
        assertTrue(eligibleAlarms(state,100000L).isEmpty())
        state.put("enabled",true)
        assertTrue(eligibleAlarms(state,100000L).isEmpty())
        state.put("customEnabled",true)
        assertEquals(1,eligibleAlarms(state,100000L).size)
        assertTrue(eligibleAlarms(state,100000L+86400001L).isEmpty())
        state.getJSONObject("delivered").put("a",100000L)
        assertTrue(eligibleAlarms(state,100000L).isEmpty())
        state.put("alarms",JSONArray())
        assertTrue(eligibleAlarms(state,100000L).isEmpty())
    }
    @Test fun coincidentAlarmReceiptSurvivesReopenAndRemovingEitherTrigger() {
        val directory = Files.createTempDirectory("tablet-coincident-alarm").toFile()
        try {
            val identity = key()
            val instant = 100000L
            val base = "aufgaben:one"
            val key = """["aufgaben","source/a","one",100000]"""
            val legacyAbsolute = alarm().put("id", "$base:absolute:$instant")
            val legacyDue = alarm().put("id", "$base:$instant")
            fun book(source: String) = data().put("aufgaben", JSONArray().put(
                JSONObject().put("id", "one").put("icsQuelleId", source)))
            fun seedLegacy(target: java.io.File) {
                val vault = Vault(target, { identity })
                val legacy = vault.save(book("source/a").toString(), JSONArray().put(legacyAbsolute).put(legacyDue))
                legacy.put("enabled", true)
                assertEquals(listOf(key), eligibleAlarms(legacy, instant).map(::alarmDeliveryKey))
                legacy.getJSONObject("delivered").put(legacyAbsolute.getString("id"), instant)
                vault.write(legacy)
                assertTrue(eligibleAlarms(Vault(target, { identity }).read()!!, instant).isEmpty())
            }
            fun grouped(alarm: JSONObject) = JSONObject(alarm.toString()).put("deliveryKey", key)
            val otherSource = grouped(legacyDue).put("deliveryKey", """["aufgaben","source-b","one",100000]""")
            val movedDirectory = directory.resolve("changed-source").apply { check(mkdir()) }
            seedLegacy(movedDirectory)
            val moved = Vault(movedDirectory, { identity }).save(book("source-b").toString(), JSONArray().put(otherSource))
            assertEquals(listOf(alarmDeliveryKey(otherSource)), eligibleAlarms(moved, instant).map(::alarmDeliveryKey))

            seedLegacy(directory)
            val reopened = Vault(directory, { identity })
            val dueOnly = reopened.save(book("source/a").toString(), JSONArray().put(grouped(legacyDue)))
            assertTrue(dueOnly.getJSONObject("delivered").has(key))
            assertTrue(eligibleAlarms(dueOnly, instant).isEmpty())
            val afterRestart = Vault(directory, { identity })
            val changed = afterRestart.save(book("source/a").toString(), JSONArray().put(grouped(legacyAbsolute)).put(otherSource))
            assertEquals(listOf(alarmDeliveryKey(otherSource)), eligibleAlarms(changed, instant).map(::alarmDeliveryKey))
            assertTrue(Vault(directory, { identity }).read()!!.getJSONObject("delivered").has(key))
        } finally { directory.deleteRecursively() }
    }
    @Test fun originAllowlistRejectsRemoteFilesCredentialsAndLookalikes() {
        assertTrue(trustedOrigin("https://appassets.androidplatform.net/assets/web/index.html"))
        assertTrue(trustedOrigin("https://appassets.androidplatform.net:443"))
        for (url in listOf("http://appassets.androidplatform.net", "https://appassets.androidplatform.net.evil.test",
            "https://evil.test", "https://appassets.androidplatform.net:444", "file:///android_asset/index.html",
            "content://provider/doc", "javascript:alert(1)", "https://user@appassets.androidplatform.net",
            "https://appassets.androidplatform.net@evil.test", "https://appassets.androidplatform.net\\@evil.test")) {
            assertFalse(url,trustedOrigin(url))
        }
    }

    @Test fun calendarCopyReceiptMigratesFromEitherSourceAndSurvivesItsRemoval() {
        val directory = Files.createTempDirectory("tablet-calendar-copy-alarm").toFile()
        try {
            val identity = key()
            val instant = 100000L
            fun key(source: String, id: String, at: Long = instant) =
                JSONArray().put("kalender").put(source).put(id).put(at).toString()
            val fromSystem = key("system", "first")
            val fromImport = key("import", "second")
            val oldCopy = key(CALENDAR_COPY_ALARM_SOURCE, "old-name-qualified-date-and-uid")
            val grouped = key(CALENDAR_COPY_ALARM_SOURCE, "same-qualified-date-and-uid")
            fun row(id: String, deliveryKey: String, at: Long = instant) = alarm()
                .put("section", "kalender").put("id", "kalender:$id:$at").put("at", at).put("deliveryKey", deliveryKey)
            fun copy(id: String, vararg aliases: String) = row(id, grouped).put("deliveryAliases", JSONArray(aliases.toList()))

            for ((index, deliveredKey) in listOf(fromImport, oldCopy).withIndex()) {
                val location = directory.resolve(index.toString()).apply { mkdir() }
                val vault = Vault(location, { identity })
                val previous = vault.save(data().toString(), JSONArray().put(row("first", fromSystem)).put(row("second", deliveredKey)))
                previous.put("enabled", true).getJSONObject("delivered").put(deliveredKey, instant)
                vault.write(previous)
                val reopened = Vault(location, { identity })
                val upgraded = reopened.save(data().toString(), JSONArray().put(copy("first", fromSystem, fromImport, oldCopy)))
                assertTrue(upgraded.getJSONObject("delivered").has(grouped))
                assertTrue(eligibleAlarms(upgraded, instant).isEmpty())

                val additional = key("system", "first", instant + 60000L)
                val changed = reopened.save(data().toString(), JSONArray().put(copy("first", fromSystem))
                    .put(row("first", additional, instant + 60000L)))
                assertEquals(listOf(additional), eligibleAlarms(changed, instant).map(::alarmDeliveryKey))
            }
        } finally { directory.deleteRecursively() }
    }
    @Test fun detachedAbsoluteReceiptsSurviveRestartAndAChangedSurvivor() {
        val directory = Files.createTempDirectory("tablet-detached-copy-alarm").toFile()
        try {
            val identity = key()
            val instant = 1_904_639_417_000L
            fun appointment(id: String) = JSONObject().put("id", id).put("uid", "stored-detached")
                .put("icsQuelleId", "ics:fixture").put("icsSerienUid", "wire-series")
                .put("datum", "2030-05-10").put("zeit", "12:00")
                .put("icsRoundtrip", JSONArray(listOf("RECURRENCE-ID:20300507T100000Z", "DTSTART:20300510T120000Z",
                    "BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER;VALUE=DATE-TIME:20300510T103017Z", "END:VALARM")))
            fun localKey(id: String, at: Long = instant) =
                JSONArray().put("kalender").put("ics:fixture").put(id).put(at).toString()
            fun row(id: String, at: Long = instant) = alarm().put("section", "kalender")
                .put("id", "kalender:$id:absolute:$at").put("at", at).put("deliveryKey", localKey(id, at))

            for ((index, firstDelivered) in listOf("first", "second").withIndex()) {
                val location = directory.resolve(index.toString()).apply { mkdir() }
                val pair = data().put("termine", JSONArray().put(appointment("first")).put(appointment("second")))
                val legacy = JSONObject(pair.toString())
                for (i in 0..1) legacy.getJSONArray("termine").getJSONObject(i).remove("icsSerienUid")
                val alarms = JSONArray().put(row("first")).put(row("second"))
                val vault = Vault(location, { identity })
                val previous = vault.save(legacy.toString(), alarms)
                previous.put("enabled", true).getJSONObject("delivered").put(localKey(firstDelivered), instant)
                vault.write(previous)

                val reopened = Vault(location, { identity })
                val upgraded = reopened.save(pair.toString(), alarms)
                val grouped = upgraded.getJSONArray("alarms")
                assertEquals(1, grouped.length())
                assertEquals(2, grouped.getJSONObject(0).getJSONArray("deliveryAliases").length())
                assertTrue(isDetachedCopyAlarm(grouped.getJSONObject(0)))
                assertFalse(isDetachedCopyAlarm(alarms.getJSONObject(0)))
                assertTrue(eligibleAlarms(upgraded, instant).isEmpty())
                assertTrue(jsonValuesEqual(pair.getJSONArray("termine"), upgraded.getJSONObject("data").getJSONArray("termine")))
                val forged = JSONArray().put(row("first").put("deliveryKey", alarmDeliveryKey(grouped.getJSONObject(0))))
                reject { reopened.save(reopened.session(), pair.toString(), forged) }

                val other = if (firstDelivered == "first") "second" else "first"
                val changed = data().put("termine", JSONArray().put(appointment(other).put("notiz", "Edited local note")))
                val cold = Vault(location, { identity })
                val next = cold.save(changed.toString(), JSONArray().put(row(other)).put(row(other, instant + 25_000L)))
                assertEquals(listOf(instant + 25_000L), eligibleAlarms(next, instant).map { it.getLong("at") })
                assertEquals(2, pair.getJSONArray("termine").length())
            }
        } finally { directory.deleteRecursively() }
    }

    @Test fun restorePostRenameFailureMustFenceOldSnapshot() {
        val dir=Files.createTempDirectory("tablet-a2").toFile()
        try {
            val key=key(); var armed=false
            val vault=Vault(dir,{key},{if(armed && it=="rename") {armed=false; error("post-rename failure")}})
            vault.save(data("A").toString(),JSONArray())
            val oldPage=vault.session()
            val token=vault.prepareImport(oldPage,data("B").toString())
            armed=true
            reject {vault.replace(oldPage,token)}
            assertEquals("B",vault.read()!!.getJSONObject("data").getJSONArray("termine").getJSONObject(0).getString("titel"))
            reject {vault.save(oldPage,data("A").toString(),JSONArray())}
            assertEquals("B",vault.read()!!.getJSONObject("data").getJSONArray("termine").getJSONObject(0).getString("titel"))
        } finally {dir.deleteRecursively()}
    }
    @Test fun restoreOutcomesFenceEveryCheckpointAndRequireVerifiedReload() {
        for ((boundary,outcome,title) in listOf(Triple("backup-sync","before-commit","A"),
            Triple("file-sync","before-commit","A"),Triple("rename","uncertain","B"),
            Triple("directory-sync","committed","B"),Triple("commit-readback","committed","B"))) {
            val dir=Files.createTempDirectory("tablet-a2-boundary").toFile()
            try {
                val key=key(); var armed=false
                val vault=Vault(dir,{key},{if(armed && it==boundary) {armed=false; error("injected $boundary")}})
                vault.save(data("A").toString(),JSONArray())
                val page=vault.session()
                val token=vault.prepareImport(page,data("B").toString())
                armed=true
                try {vault.replace(page,token); fail("Must fail at $boundary")}
                catch(e: CommitFailure) {assertEquals(outcome,e.outcome)}
                reject {vault.save(page,data("A").toString(),JSONArray())}
                reject {vault.cancelImport(page,token)}
                val loaded=vault.openSession()
                assertEquals(title,loaded.value!!.getJSONObject("data").getJSONArray("termine").getJSONObject(0).getString("titel"))
                reject {vault.save(loaded.session,data("A").toString(),JSONArray())}
                vault.activate(loaded.session)
                assertTrue(vault.isWritable(loaded.session))
                assertNotEquals(page.id,loaded.session.id)
                reject {vault.save(page,data("A").toString(),JSONArray())}
            } finally {dir.deleteRecursively()}
        }
    }
    @Test fun closedFileChannelAtDirectorySyncPoisonsPublishedRestoreOnHostJvm() {
        val dir=Files.createTempDirectory("tablet-a2-channel").toFile()
        try {
            val key=key(); var armed=false
            val vault=Vault(dir,{key},checkpoint={if(it=="backup-sync") armed=true},syncDirectory={directory ->
                val channel=java.nio.channels.FileChannel.open(directory.toPath(),java.nio.file.StandardOpenOption.READ)
                channel.use {if(armed) {armed=false; it.close()}; it.force(true)}
            })
            vault.save(data("A").toString(),JSONArray()); val page=vault.session()
            val token=vault.prepareImport(page,data("B").toString())
            try {vault.replace(page,token); fail("Expected channel failure")}
            catch(e: CommitFailure) {assertEquals("uncertain",e.outcome); assertTrue(e.cause is java.nio.channels.ClosedChannelException)}
            reject {vault.save(page,data("A").toString(),JSONArray())}
            assertEquals("B",vault.read()!!.getJSONObject("data").getJSONArray("termine").getJSONObject(0).getString("titel"))
        } finally {dir.deleteRecursively()}
    }
    @Test fun closedFileChannelAtBackupDirectorySyncKeepsPrimaryAndFencesRestore() {
        val dir=Files.createTempDirectory("tablet-a2-backup-channel").toFile()
        try {
            val key=key(); var armed=false
            val vault=Vault(dir,{key},syncDirectory={directory ->
                val channel=java.nio.channels.FileChannel.open(directory.toPath(),java.nio.file.StandardOpenOption.READ)
                channel.use {if(armed) {armed=false; it.close()}; it.force(true)}
            })
            vault.save(data("A").toString(),JSONArray()); val page=vault.session()
            val token=vault.prepareImport(page,data("B").toString()); armed=true
            try {vault.replace(page,token); fail("Expected backup directory barrier failure")}
            catch(e: CommitFailure) {assertEquals("before-commit",e.outcome); assertTrue(e.cause is java.nio.channels.ClosedChannelException)}
            assertFalse(vault.isWritable(page))
            reject {vault.save(page,data("B").toString(),JSONArray())}
            assertEquals("A",vault.read()!!.getJSONObject("data").getJSONArray("termine").getJSONObject(0).getString("titel"))
            val loaded=vault.openSession(); vault.activate(loaded.session)
            assertTrue(vault.isWritable(loaded.session)); assertNotEquals(page.id,loaded.session.id)
            reject {vault.replace(loaded.session,token)}
        } finally {dir.deleteRecursively()}
    }
    @Test fun nativeImportTokenBindsSelectedBytesSessionAndLatestRevision() {
        val dir=Files.createTempDirectory("tablet-a2-authorization").toFile()
        try {
            val key=key(); val vault=Vault(dir,{key}); vault.save(data("A").toString(),JSONArray())
            val page=vault.session()
            val imported=data("B").put("session",page.id).put("revision",page.revision)
                .put("token","file-supplied-token")
                .put("unknownScalar","retain me").put("nested",JSONObject("{\"rows\":[[1,null,false],{\"children\":[{\"label\":\"leaf\",\"values\":[\"x\",2]}]}]}"))
            val token=vault.prepareImport(page,imported.toString())
            reject {vault.replace(page,"file-supplied-token")}
            val stale=page
            vault.save(page,data("A2").toString(),JSONArray())
            reject {vault.replace(stale,token)}
            val current=vault.session(); val currentToken=vault.prepareImport(current,imported.toString())
            reject {vault.replace(DocumentSession("another-activity",current.revision),currentToken)}
            val result=vault.replace(current,currentToken)
            restoredPayload(imported,result.getJSONObject("data"))
            restoredPayload(imported,vault.read()!!.getJSONObject("data"))
            assertNotEquals(current.revision,result.getString("revision"))
            reject {vault.save(current,data("A").toString(),JSONArray())}
            reject {vault.replace(current,currentToken)}
            val recreated=Vault(dir,{key}); val loaded=recreated.openSession()
            assertNotEquals(current.id,loaded.session.id)
            reject {recreated.activate(current)}
            recreated.activate(loaded.session)
            restoredPayload(imported,loaded.value!!.getJSONObject("data"))
            assertFalse(loaded.value.getBoolean("enabled")); assertFalse(loaded.value.getBoolean("customEnabled"))
        } finally {dir.deleteRecursively()}
    }
    @Test fun cancellationBeforeCommitKeepsOldPageButCannotAuthorizeRestore() {
        val dir=Files.createTempDirectory("tablet-a2-cancel").toFile()
        try {
            val key=key(); val vault=Vault(dir,{key}); vault.save(data("A").toString(),JSONArray())
            val page=vault.session(); val token=vault.prepareImport(page,data("B").toString())
            vault.cancelImport(page,token)
            assertTrue(vault.isWritable(page)); reject {vault.replace(page,token)}
            vault.save(page,data("A edited").toString(),JSONArray())
        } finally {dir.deleteRecursively()}
    }
    @Test fun successfulRestoreFollowupFailureNeverRestoresOldSaveAuthority() {
        val dir=Files.createTempDirectory("tablet-a2-followup").toFile()
        try {
            val key=key(); val vault=Vault(dir,{key}); vault.save(data("A").toString(),JSONArray())
            val page=vault.session(); val token=vault.prepareImport(page,data("B").toString())
            val result=vault.replace(page,token)
            reject {error("simulated notification scheduler unavailable")}
            reject {vault.save(page,data("A").toString(),JSONArray())}
            assertTrue(jsonValuesEqual(result.getJSONObject("data"),vault.openSession().value!!.getJSONObject("data")))
        } finally {dir.deleteRecursively()}
    }
    @Test fun actualEditorAlarmVectorsReachNativeConsentAndReceiptGate() {
        val root=java.io.File(requireNotNull(System.getProperty("tablet.root")))
        val proof=JSONObject(root.resolve("artifacts/a3-editor-vectors.json").readText())
        val projection=JSONObject(root.resolve("app/build/generated/projection/assets/projection.json").readText())
        assertEquals(projection.getString("sourceHash"),proof.getString("sourceHash"))
        val cases=proof.getJSONArray("cases")
        for(i in 0 until cases.length()) {
            val case=cases.getJSONObject(i)
            val supplied=case.getJSONArray("alarms")
            val alarms = if (case.has("expectedNativeCount")) {
                val location = Files.createTempDirectory("tablet-native-alarm-vector").toFile()
                try {
                    val identity = key()
                    val vault = Vault(location, { identity })
                    val book = case.getJSONObject("book")
                    val committed = vault.save(book.toString(), supplied)
                    val group = (0 until committed.getJSONArray("alarms").length())
                        .map(committed.getJSONArray("alarms")::getJSONObject).single { row ->
                            row.has("deliveryAliases") && JSONArray(alarmDeliveryKey(row)).optString(4) == "standard"
                        }
                    val at = group.getLong("at")
                    committed.put("enabled", true).getJSONObject("delivered").put(alarmDeliveryKey(group), at)
                    vault.write(committed)
                    val reopened = Vault(location, { identity })
                    val repeated = reopened.openSession().value!!
                    assertEquals(7, eligibleAlarms(repeated, at).size)
                    val survivor = book.getJSONArray("termine").getJSONObject(1)
                    book.put("termine", JSONArray().put(survivor))
                    val active = JSONArray()
                    for (index in 0 until supplied.length()) {
                        val row = supplied.getJSONObject(index)
                        if (JSONArray(alarmDeliveryKey(row)).getString(2) == survivor.getString("id")) active.put(row)
                    }
                    val next = reopened.save(reopened.session(), book.toString(), active)
                    assertEquals(setOf("", "alarm-start-15", "alarm-end-960"),
                        eligibleAlarms(next, at).map { JSONArray(alarmDeliveryKey(it)).optString(4) }.toSet())
                    repeated.getJSONArray("alarms").also {
                        assertEquals(case.getString("name"), case.getInt("expectedNativeCount"), it.length())
                    }
                } finally { location.deleteRecursively() }
            } else supplied
            if(alarms.length()==0) continue
            val time=alarms.getJSONObject(0).getLong("at")
            val value=JSONObject().put("enabled",true).put("customEnabled",true)
                .put("delivered",JSONObject()).put("alarms",alarms)
            assertEquals(case.getString("name"),alarms.length(),eligibleAlarms(value,time).size)
            value.put("enabled",false); assertTrue(eligibleAlarms(value,time).isEmpty())
            value.put("enabled",true).put("customEnabled",false)
            if(alarms.getJSONObject(0).getBoolean("custom")) assertTrue(eligibleAlarms(value,time).isEmpty())
            else assertEquals(alarms.length(),eligibleAlarms(value,time).size)
            value.put("customEnabled",true)
            val first=alarmDeliveryKey(alarms.getJSONObject(0))
            value.getJSONObject("delivered").put(first,time)
            assertEquals(alarms.length()-1,eligibleAlarms(value,time).size)
        }
    }
}
