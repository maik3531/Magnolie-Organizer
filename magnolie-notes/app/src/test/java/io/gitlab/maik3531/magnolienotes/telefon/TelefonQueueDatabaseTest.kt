package io.gitlab.maik3531.magnolienotes.telefon

import android.content.Context
import androidx.test.core.app.ApplicationProvider
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import org.junit.After
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.security.MessageDigest

@RunWith(RobolectricTestRunner::class)
@Config(manifest = Config.NONE)
class TelefonQueueDatabaseTest {
    @Test fun webcamControlsAndMalformedVersionAliasesNeverEnterOutboxInboxOrReplayHistory() {
        for (version in listOf(JsonPrimitive(24), JsonPrimitive("24"), JsonPrimitive(24.0), JsonPrimitive("24.0"))) {
            val body = buildJsonObject {
                put("version", version); put("request_id", JsonPrimitive("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa"))
                put("nonce", JsonPrimitive("b".repeat(64))); put("op", JsonPrimitive("offer"))
                put("session", JsonPrimitive("c".repeat(32))); put("secret", JsonPrimitive("d".repeat(64)))
                put("port", JsonPrimitive(24401)); put("muted", JsonPrimitive(false)); put("front", JsonPrimitive(false))
            }
            val message = TelefonNachrichten.message(PhoneWebcamControl.REPORT, body, 60_000)
            org.junit.Assert.assertThrows(IllegalArgumentException::class.java) { queue.queue("peer", PhoneWebcamControl.REPORT, body, 60_000) }
            org.junit.Assert.assertThrows(IllegalArgumentException::class.java) { queue.queuePrepared("peer", message) }
            org.junit.Assert.assertThrows(IllegalArgumentException::class.java) { queue.receive("peer", message) }
            org.junit.Assert.assertThrows(IllegalArgumentException::class.java) { queue.terminal("peer", message, "not_granted") }
        }
        context.openOrCreateDatabase("magnolie_phone.db", Context.MODE_PRIVATE, null).use { db ->
            for (table in listOf("outbox", "inbox", "dedupe")) db.rawQuery("SELECT COUNT(*) FROM $table", null).use {
                assertTrue(it.moveToFirst()); assertEquals(0, it.getInt(0))
            }
        }
    }
    private lateinit var context: Context
    private lateinit var queue: TelefonQueue
    private val storage = object : TelefonPayloadStorage {
        override fun encryptPayload(clear: ByteArray, type: String, id: String) = clear.copyOf()
        override fun decryptPayload(value: ByteArray, type: String, id: String) = value.copyOf()
    }

    @Before fun setUp() {
        context = ApplicationProvider.getApplicationContext()
        context.deleteDatabase("magnolie_phone.db")
        queue = TelefonQueue(context, storage)
    }

    @After fun tearDown() {
        context.deleteDatabase("magnolie_phone.db")
    }

    @Test fun `terminal decision ack is removed while temporary rejection keeps same message`() {
        val terminalErrors = listOf("conflict", "restore_unavailable", "invalid_schema", "permanent_failure")
        terminalErrors.forEachIndexed { index, error ->
            val runId = uuid(40 + index)
            queue.rememberPersonalRun("peer", request(runId), System.currentTimeMillis() + 86_400_000)
            val message = queue.queueDeletionDecision("peer", decisionBody(index, runId), "any")
            val ack = queue.acknowledge("peer", message.string("message_id"), "rejected", error)
            assertEquals("terminal:$error", ack?.state)
            assertFalse(queue.due("peer", TelefonTransportArt.WIFI).any { it.messageId == message.string("message_id") })
        }

        val temporaryRun = uuid(50)
        queue.rememberPersonalRun("peer", request(temporaryRun), System.currentTimeMillis() + 86_400_000)
        val temporary = queue.queueDeletionDecision("peer", decisionBody(10, temporaryRun), "any")
        val ack = queue.acknowledge("peer", temporary.string("message_id"), "rejected", "not_granted")
        assertEquals("temporary:not_granted", ack?.state)
        assertTrue(queue.due("peer", TelefonTransportArt.WIFI).any { it.messageId == temporary.string("message_id") })

        val expiredRun = uuid(51)
        queue.rememberPersonalRun("peer", request(expiredRun), System.currentTimeMillis() + 86_400_000)
        val expired = queue.queueDeletionDecision("peer", decisionBody(11, expiredRun), "any")
        assertEquals("expired", queue.acknowledge("peer", expired.string("message_id"), "rejected", "expired")?.state)
        assertFalse(queue.due("peer", TelefonTransportArt.WIFI).any { it.messageId == expired.string("message_id") })
    }

    @Test fun `stale personal rows are removed transactionally without blocking unrelated messages`() {
        val now = 1_000L
        val expiredRun = uuid(20)
        queue.rememberPersonalRun("peer", request(expiredRun), now + 100, now)
        queue.queue("peer", "personal_sync.deletion_decision", decisionBody(20, expiredRun), 86_400_000, now)

        val missingRun = uuid(21)
        queue.queue("peer", "personal_sync.deletion_decision", decisionBody(21, missingRun), 86_400_000, now)

        val tamperedRun = uuid(22)
        queue.rememberPersonalRun("peer", request(tamperedRun), now + 10_000, now)
        queue.queue("peer", "personal_sync.deletion_decision", decisionBody(22, tamperedRun), 86_400_000, now)
        context.openOrCreateDatabase("magnolie_phone.db", Context.MODE_PRIVATE, null).use {
            it.execSQL("UPDATE personal_run SET trigger='tampered' WHERE run_id=?", arrayOf(tamperedRun))
        }

        val unrelated = queue.queue("peer", "device_status.request", buildJsonObject {
            put("request_id", JsonPrimitive(uuid(30))); put("version", JsonPrimitive(1))
        }, 86_400_000, now)

        val due = queue.due("peer", TelefonTransportArt.WIFI, now + 200)
        assertEquals(listOf(unrelated.string("message_id")), due.map { it.messageId })
        assertEquals(listOf(unrelated.string("message_id")),
            queue.due("peer", TelefonTransportArt.WIFI, now + 200).map { it.messageId })
    }

    @Test fun `format 2 report is queued only after attachment completion`() {
        val runId = uuid(60)
        val recordsHash = "a".repeat(64)
        val bytes = byteArrayOf(0x89.toByte(), 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a)
        val hash = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it) }
        queue.rememberPersonalRun("peer", request(runId), System.currentTimeMillis() + 86_400_000)
        val batch = buildJsonObject { put("run_id", JsonPrimitive(runId)); put("sequence", JsonPrimitive(0)) }
        val report = buildJsonObject { put("format", JsonPrimitive(2)); put("run_id", JsonPrimitive(runId)) }

        assertTrue(queue.queuePersonalCompletion("peer", runId, listOf(batch), report, "any", recordsHash,
            listOf(Triple(hash, "image/png", bytes))))
        val before = queue.due("peer", TelefonTransportArt.WIFI)
        assertEquals(listOf("personal_sync.batch"), before.map { it.payload.string("kind") })
        before.forEach { queue.acknowledge("peer", it.messageId) }

        queue.completeOutgoingAttachment("peer", runId, true, recordsHash, hash)
        queue.releasePersonalReport("peer", runId, "any")
        assertEquals(listOf("personal_sync.report"),
            queue.due("peer", TelefonTransportArt.WIFI).map { it.payload.string("kind") })
    }

    private fun stageFrame(run: Int) = TelefonNachrichten.message("personal_sync.batch",
        PersonalSyncProtokoll.batch(uuid(run), emptyList(), 0, true, false), 3_600_000)

    private fun stageSnapshot() = context.openOrCreateDatabase("magnolie_phone.db", Context.MODE_PRIVATE, null).use { db ->
        listOf("personal_batch", "inbox", "dedupe").map { table ->
            db.rawQuery("SELECT rowid, * FROM $table ORDER BY rowid", null).use { cursor ->
                buildList {
                    while (cursor.moveToNext()) add((0 until cursor.columnCount).map { column ->
                        if (cursor.getType(column) == android.database.Cursor.FIELD_TYPE_BLOB)
                            cursor.getBlob(column).toList() else cursor.getString(column)
                    })
                }
            }
        }
    }

    @Test fun `ordinary fresh stage rolls back a conflicting final hash and accepts correction in both directions`() {
        val run = uuid(930)
        val hash = io.gitlab.maik3531.magnolienotes.daten.PersonalSync.recordsHash(emptyList())
        for (reply in listOf(false, true)) {
            fun frame(sequence: Int) = TelefonNachrichten.message("personal_sync.batch",
                PersonalSyncProtokoll.batch(run, emptyList(), sequence, sequence == 1, reply, 2, hash), 3_600_000)
            val first = frame(0)
            val last = frame(1)
            val id = last.string("message_id")
            val body = last.getValue("body") as JsonObject
            val wrongBody = JsonObject(body + ("records_hash" to JsonPrimitive("0".repeat(64))))
            val wrong = JsonObject(last + ("body" to wrongBody))
            PersonalSyncProtokoll.decodeBatch(wrongBody)
            org.junit.Assert.assertNull(queue.stageFreshPersonalBatch("peer", first))
            val before = stageSnapshot()
            repeat(2) {
                org.junit.Assert.assertThrows(TelefonProtokollFehler::class.java) {
                    queue.stageFreshPersonalBatch("peer", wrong)
                }
                assertEquals(before, stageSnapshot())
                org.junit.Assert.assertNull(queue.duplicateResult("peer", id))
                assertFalse(queue.receivedMatches("peer", wrong))
                assertTrue(queue.receivedMatches("peer", first))
            }
            assertEquals(listOf(first, last), queue.stageFreshPersonalBatch("peer", last))
            assertEquals(before.map { it.size + 1 }, stageSnapshot().map { it.size })
            assertEquals("duplicate" to "none", queue.duplicateResult("peer", id))
            assertTrue(queue.receivedMatches("peer", last))
            assertFalse(queue.receivedMatches("peer", wrong))
        }
    }

    @Test fun `ordinary fresh stage rejects reused identities and leaves replay proofs intact`() {
        val original = stageFrame(901)
        val other = stageFrame(902)
        val id = original.string("message_id")
        val body = other.getValue("body") as JsonObject
        val reusedBatch = JsonObject(body + ("batch_id" to (original.getValue("body") as JsonObject).getValue("batch_id")))
        val reusedMessage = JsonObject(other + ("message_id" to JsonPrimitive(id)))
        assertEquals(listOf(original), queue.stageFreshPersonalBatch("peer", original))
        val before = stageSnapshot()
        assertEquals(listOf(1, 1, 1), before.map { it.size })
        for (candidate in listOf(original, JsonObject(other + ("body" to reusedBatch)), reusedMessage)) {
            org.junit.Assert.assertThrows(TelefonQueue.PersonalStageConflict::class.java) {
                queue.stageFreshPersonalBatch("peer", candidate)
            }
            assertEquals(before, stageSnapshot())
        }
        assertEquals("duplicate" to "none", queue.duplicateResult("peer", id))
        assertTrue(queue.receivedMatches("peer", original))
        assertFalse(queue.receivedMatches("peer", reusedMessage))
        assertEquals(listOf(original), queue.stagePersonalBatch("peer", original))
    }

    @Test fun `ordinary fresh stage cannot adopt an existing inbox or dedupe row`() {
        for ((index, keep) in listOf("inbox", "dedupe").withIndex()) {
            val frame = stageFrame(910 + index)
            val id = frame.string("message_id")
            queue.stageFreshPersonalBatch("peer", frame)
            context.openOrCreateDatabase("magnolie_phone.db", Context.MODE_PRIVATE, null).use { db ->
                for (table in listOf("personal_batch", "inbox", "dedupe") - keep)
                    assertEquals(1, db.delete(table, "message_id=?", arrayOf(id)))
            }
            val before = stageSnapshot()
            val other = JsonObject(stageFrame(920 + index) + ("message_id" to JsonPrimitive(id)))
            org.junit.Assert.assertThrows(TelefonQueue.PersonalStageConflict::class.java) {
                queue.stageFreshPersonalBatch("peer", other)
            }
            assertEquals(keep, before, stageSnapshot())
        }
    }

    @Test fun `ordinary fresh stage rolls back each ignored insert and permits clean retry`() {
        queue.stageFreshPersonalBatch("peer", stageFrame(903))
        val before = stageSnapshot()
        val frame = stageFrame(904)
        for (table in listOf("personal_batch", "inbox", "dedupe")) {
            context.openOrCreateDatabase("magnolie_phone.db", Context.MODE_PRIVATE, null).use { db ->
                db.execSQL("CREATE TRIGGER skip_stage BEFORE INSERT ON $table BEGIN SELECT RAISE(IGNORE); END")
                try {
                    org.junit.Assert.assertThrows(TelefonQueue.PersonalStageConflict::class.java) {
                        queue.stageFreshPersonalBatch("peer", frame)
                    }
                } finally {
                    db.execSQL("DROP TRIGGER skip_stage")
                }
            }
            assertEquals(table, before, stageSnapshot())
        }
        assertEquals(listOf(frame), queue.stageFreshPersonalBatch("peer", frame))
        assertEquals(listOf(2, 2, 2), stageSnapshot().map { it.size })
    }

    @Test fun `failed initial automatic request or batch does not reserve the run`() {
        for ((format, failingKind) in listOf(1 to "personal_sync.batch", 2 to "personal_sync.request")) {
            val peer = "atomic-peer-$format"
            val runId = uuid(700 + format)
            val request = buildJsonObject {
                put("format", JsonPrimitive(format)); put("run_id", JsonPrimitive(runId))
                put("trigger", JsonPrimitive("auto_wifi"))
                put("modules", JsonArray(listOf(JsonPrimitive("notes"))))
            }
            val message = TelefonNachrichten.message("personal_sync.request", request, 3_600_000)
            val hash = io.gitlab.maik3531.magnolienotes.daten.PersonalSync.recordsHash(emptyList())
            val batch = PersonalSyncProtokoll.batch(runId, emptyList(), 0, true, false, format, hash)
            assertFalse(queue.hasActiveAutoRun(peer))
            val unrelated = queue.queue(peer, "device_status.request", buildJsonObject {
                put("request_id", JsonPrimitive(uuid(800 + format))); put("version", JsonPrimitive(1))
            }, 60_000)
            context.openOrCreateDatabase("magnolie_phone.db", Context.MODE_PRIVATE, null).use { db ->
                db.execSQL("CREATE TRIGGER fail_initial_auto BEFORE INSERT ON outbox WHEN NEW.kind='$failingKind' " +
                    "BEGIN SELECT RAISE(ABORT, 'injected'); END")
            }
            try {
                org.junit.Assert.assertThrows(android.database.sqlite.SQLiteException::class.java) {
                    queue.queueInitialAutoRun(peer, message, listOf(batch))
                }
            } finally {
                context.openOrCreateDatabase("magnolie_phone.db", Context.MODE_PRIVATE, null).use { db ->
                    db.execSQL("DROP TRIGGER fail_initial_auto")
                }
            }
            assertFalse(queue.hasActiveAutoRun(peer))
            assertEquals(null, queue.personalRun(peer, runId))
            assertEquals(listOf(unrelated.string("message_id")),
                queue.due(peer, TelefonTransportArt.WIFI).map { it.messageId })
            queue.queueInitialAutoRun(peer, message, listOf(batch))
            assertTrue(queue.hasActiveAutoRun(peer))
            assertEquals("wifi_only", queue.personalRunPolicy(peer, runId))
            assertEquals(setOf("device_status.request", "personal_sync.request", "personal_sync.batch"),
                queue.due(peer, TelefonTransportArt.WIFI).map { it.payload.string("kind") }.toSet())
            assertEquals(listOf(unrelated.string("message_id")),
                queue.due(peer, TelefonTransportArt.BLUETOOTH).map { it.messageId })
        }
    }

    private fun request(runId: String) = buildJsonObject {
        put("format", JsonPrimitive(1)); put("run_id", JsonPrimitive(runId)); put("trigger", JsonPrimitive("manual"))
        put("modules", JsonArray(listOf(JsonPrimitive("notes"))))
    }

    @Test fun `restore epoch invalidates old encrypted runs and queued payloads`() {
        var epoch = "before"
        val scoped = TelefonQueue(context, storage) { epoch }
        val runId = uuid(600)
        scoped.rememberPersonalRun("peer", request(runId), System.currentTimeMillis() + 60_000)
        scoped.queue("peer", "personal_sync.request", request(runId), 60_000)
        assertEquals(1, scoped.due("peer", TelefonTransportArt.WIFI).size)
        epoch = "after"
        assertEquals(null, scoped.personalRun("peer", runId))
        assertTrue(scoped.due("peer", TelefonTransportArt.WIFI).isEmpty())
        scoped.rememberPersonalRun("peer", request(uuid(601)), System.currentTimeMillis() + 60_000)
        assertTrue(scoped.personalRun("peer", uuid(601)) != null)
    }

    @Test fun `notification revocation removes only disallowed queued packages`() {
        for (name in listOf("allowed", "revoked")) queue.queue("peer", "selected_notifications_readonly.event",
            buildJsonObject { put("package", JsonPrimitive(name)) }, 60_000)
        queue.purgeNotifications(setOf("allowed"))
        assertEquals(listOf("allowed"), queue.due("peer", TelefonTransportArt.WIFI).map {
            (it.payload["body"] as kotlinx.serialization.json.JsonObject).string("package") })
    }

    @Test fun `control replay must match the durable original payload`() {
        val message = TelefonNachrichten.message("grants.update", TelefonNachrichten.grants(), 60_000)
        assertEquals("accepted", queue.receive("peer", message).first)
        assertTrue(queue.receivedMatches("peer", message))
        assertFalse(queue.receivedMatches("peer", kotlinx.serialization.json.JsonObject(message +
            ("body" to TelefonNachrichten.grants(2)))))
    }

    @Test fun `temporary failure retains legacy data and controls with their original message IDs`() {
        val now = System.currentTimeMillis()
        val run = uuid(60)
        queue.rememberPersonalRun("peer", request(run), now + 60000, now)
        val data = queue.queue("peer", "personal_sync.request", request(run), 60000, now)
        val control = queue.queue("peer", "grants.update", TelefonNachrichten.grants(), 60000, now)
        for (message in listOf(data, control)) {
            val id = message.string("message_id")
            queue.acknowledge("peer", id, "rejected", "temporary_failure")
            assertEquals(message, queue.due("peer", TelefonTransportArt.WIFI, now + 1).single { it.messageId == id }.payload)
            queue.acknowledge("peer", id, "accepted", "none")
            assertFalse(queue.due("peer", TelefonTransportArt.WIFI, now + 1).any { it.messageId == id })
        }
    }

    private fun decisionBody(index: Int, runId: String = uuid(40 + index)) = buildJsonObject {
        put("format", JsonPrimitive(1)); put("run_id", JsonPrimitive(runId)); put("decision_id", JsonPrimitive(uuid(80 + index)))
        put("decisions", JsonArray(listOf(buildJsonObject {
            put("proposal_id", JsonPrimitive(uuid(120 + index))); put("decision", JsonPrimitive("restore"))
            put("expected_clock", JsonArray(listOf(buildJsonObject {
                put("actor_id", JsonPrimitive(uuid(200 + index))); put("counter", JsonPrimitive(1))
            })))
        })))
    }

    private fun uuid(value: Int) = "%08x-0000-4000-8000-%012x".format(value, value)
}
