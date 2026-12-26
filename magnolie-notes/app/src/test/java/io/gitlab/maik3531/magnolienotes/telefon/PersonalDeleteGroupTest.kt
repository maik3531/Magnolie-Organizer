package io.gitlab.maik3531.magnolienotes.telefon

import android.app.Application
import android.content.Context
import android.database.sqlite.SQLiteException
import androidx.test.core.app.ApplicationProvider
import io.gitlab.maik3531.magnolienotes.daten.*
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File
import java.io.IOException
import java.security.Provider
import java.security.Security
import java.util.UUID
import javax.crypto.spec.SecretKeySpec

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], application = Application::class)
class PersonalDeleteGroupTest {
    private fun uuid() = UUID.randomUUID().toString()
    private val context get() = ApplicationProvider.getApplicationContext<Context>()
    private fun open() = Ablage.fuerTest(context) { SecretKeySpec(ByteArray(32) { 47 }, "AES") }
    private val peer = TelefonPeer(uuid(), "Group fixture", TelefonKrypto.b64(ByteArray(32) { 17 }),
        own_device = true, remote_own_device = true, personal_notes_sync_granted = true,
        remote_personal_notes_sync_granted = true, remote_personal_notes_sync_available = true,
        personal_deletions_sync_granted = true, remote_personal_deletions_sync_granted = true)

    private fun stage(book: Ablage, count: Int, attachment: Anhang? = null,
        splitRuns: Boolean = false, queue: TelefonQueue? = null): List<PersonalDeletionProposal> {
        repeat(count) {
            val note = Notiz("item-$it", anhaenge = if (it == count - 1) listOfNotNull(attachment) else emptyList())
            if (book.notiz(note.id) == null) book.setzeNotiz(note)
        }
        book.personalSyncSnapshot(setOf("notes"), if (attachment == null) 1 else 2)
        book.personalSyncAcknowledge(peer.device_id)
        val runs = listOf(uuid(), uuid())
        val indexes = if (queue == null) emptyMap() else runs.associateWith { run ->
            queue.rememberPersonalRun(peer.device_id, buildJsonObject {
                put("format", 1); put("run_id", run); put("trigger", "manual")
                put("modules", JsonArray(listOf(JsonPrimitive("notes"))))
            }, System.currentTimeMillis() + 600_000)
            checkNotNull(queue.ordinaryRun(peer.device_id, run, false))
        }
        val selected = List(count) { i ->
            val id = "item-$i"
            val meta = book.bestand.value.personalSync.entities.getValue("note\u0000$id")
            val run = runs[if (splitRuns) i / 32 else 0]
            PersonalDeletionProposal(run, uuid(), "note", id,
                clock = (meta.clock + PersonalSyncClock(peer.device_id, 1)).sortedBy { it.actor_id },
                prior_hash = meta.hash, deleted_ms = System.currentTimeMillis(), source_device = peer.device_id,
                ordinary_origin = indexes[run]?.ordinary?.string("notes").orEmpty(),
                ordinary_until = indexes[run]?.expiresMs ?: 0)
        }
        selected.chunked(32).forEach { items ->
            book.personalSyncStageProposals(items.first().run_id, peer.device_id, items)
        }
        return selected
    }

    @Test fun oneReviewAcrossTwoBatchesOfTheSameRunCommitsOnce() {
        val book = open()
        val selected = stage(book, 33)
        val reviewed = book.bestand.value
        fun sequence() = checkNotNull(book.personalActorSavedBookState()).getValue("sequence").jsonPrimitive.long
        val start = sequence()
        val saved = book.personalSyncDeleteGroup(reviewed, peer.device_id, selected)
        assertEquals(33, saved.map { it.decision_id }.distinct().size)
        assertEquals(saved, open().personalSyncPendingDecisions())
        assertTrue(book.personalSyncDeleteGroup(reviewed, peer.device_id, selected).isEmpty())
        assertEquals(start + 1, sequence())
    }

    @Test fun conflictOrDuplicateDiscardsEvenTheValidPrefix() {
        val book = open()
        val items = stage(book, 2)
        fun rejected(selected: List<PersonalDeletionProposal>) {
            val before = book.bestand.value
            val bytes = File(context.filesDir, "notizen.json").readBytes()
            assertTrue(book.personalSyncDeleteGroup(before, peer.device_id, selected).isEmpty())
            assertSame(before, book.bestand.value)
            assertArrayEquals(bytes, File(context.filesDir, "notizen.json").readBytes())
        }
        rejected(listOf(items.first(), items.first()))
        book.setzeNotiz(Notiz(items.last().id, titel = "Changed locally"))
        rejected(items)
    }

    @Test fun parentAndChildRequireSeparateReviewEvenAcrossRuns() {
        val book = open()
        val items = stage(book, 2, Anhang("child", "image.png", daten = "data:image/png;base64,iVBORw0KGgo="))
        val parent = items.last()
        val meta = book.bestand.value.personalSync.entities.getValue("attachment\u0000${parent.id}\u0000child")
        val child = parent.copy(proposal_id = uuid(), run_id = uuid(), kind = "attachment", parent_id = parent.id,
            id = "child", prior_hash = meta.hash, clock = (meta.clock + PersonalSyncClock(peer.device_id, 1)).sortedBy { it.actor_id })
        book.personalSyncStageProposals(child.run_id, peer.device_id, listOf(child))
        val before = book.bestand.value
        assertEquals(PersonalDeletionPrompt.NORMAL, PersonalDeletionDecisions().prompt(before, child))
        for (selection in listOf(items, listOf(items.first(), child), listOf(child, parent), listOf(parent, child))) {
            assertTrue(book.personalSyncDeleteGroup(before, peer.device_id, selection).isEmpty())
            assertSame(before, book.bestand.value)
        }
    }

    @Test fun singleBookWriteAcrossRunsSurvivesActualWriterAndOutboxFailures() = exerciseGroup(checkDenials = true)

    @Test fun ackFailureAndReplayWithUninterruptedGrants() = exerciseGroup(checkDenials = false)

    private fun exerciseGroup(checkDenials: Boolean) {
        fun field(type: Class<*>, name: String) = type.getDeclaredField(name).apply { isAccessible = true }
        val documents = field(Ablage::class.java, "einzig")
        val fields = listOf(documents, field(TelefonAblage::class.java, "instance"), field(TelefonWerk::class.java, "instance"))
        val previous = fields.associateWith { it.get(null) }
        val provider = object : Provider("GroupFixture", 1.0, "Synthetic keys only") {
            init { put("KeyStore.AndroidKeyStore", InvitationTestKeyStore::class.java.name) }
        }
        Security.insertProviderAt(provider, 1)
        try {
            fields.forEach { it.set(null, null) }
            val book = open()
            documents.set(null, book)
            val storage = TelefonAblage.get(context)
            storage.identity("Notes group").second.fill(0)
            storage.setEnabled(true)
            storage.setPersonalSync(true, true, false, false, true)
            storage.savePeer(peer)
            val work = TelefonWerk.get(context)
            val queue = field(TelefonWerk::class.java, "queue").get(work) as TelefonQueue
            val db = (field(TelefonQueue::class.java, "helper").get(queue) as TelefonDatenbank).writableDatabase
            fun sequence() = checkNotNull(book.personalActorSavedBookState()).getValue("sequence").jsonPrimitive.long
            val legacy = stage(book, 2)
            queue.rememberPersonalRun(peer.device_id, buildJsonObject {
                put("format", 1); put("run_id", legacy.first().run_id); put("trigger", "manual")
                put("modules", JsonArray(listOf(JsonPrimitive("notes"))))
            }, System.currentTimeMillis() + 600_000)
            assertNotNull(queue.ordinaryRun(peer.device_id, legacy.first().run_id, false))
            assertFalse(work.personalDeletionDecision(book.bestand.value, peer.static_public, legacy, "delete"))
            book.personalSyncRevokeDeletions(peer.device_id)
            // Each denial starts from a newly authorized pair of runs.
            if (checkDenials) for ((index, current) in listOf(peer.copy(own_device = false), peer.copy(remote_own_device = false),
                peer.copy(personal_deletions_sync_granted = false), peer.copy(remote_personal_deletions_sync_granted = false),
                peer.copy(personal_notes_sync_granted = false), peer.copy(remote_personal_notes_sync_granted = false),
                null).withIndex()) {
                val selected = stage(book, 33, splitRuns = true, queue = queue)
                val reviewed = book.bestand.value
                val beforeDenials = File(context.filesDir, "notizen.json").readBytes()
                val start = sequence()
                fun submit() = work.personalDeletionDecision(reviewed, peer.static_public, selected, "delete")
                storage.savePeer(current)
                assertFalse("group denial $index", submit())
                assertFalse(work.personalDeletionDecision(reviewed, peer.static_public, selected.take(1), "delete"))
                storage.savePeer(peer)
                assertFalse("old group after reauthorization $index", submit())
                assertFalse(work.personalDeletionDecision(reviewed, peer.static_public, selected.take(1), "delete"))
                assertSame(reviewed, book.bestand.value)
                assertArrayEquals(beforeDenials, File(context.filesDir, "notizen.json").readBytes())
                assertEquals(start, sequence())
                book.personalSyncRevokeDeletions(peer.device_id)
            }
            val selected = stage(book, 33, splitRuns = true, queue = queue)
            val reviewed = book.bestand.value
            fun submit() = work.personalDeletionDecision(reviewed, peer.static_public, selected, "delete")
            val start = sequence()
            db.beginTransaction()
            try {
                assertEquals(1, db.delete("personal_run", "peer_id=? AND run_id=?",
                    arrayOf(peer.device_id, selected.last().run_id)))
                assertFalse(submit()) // no policy for the 33rd entry
                assertSame(reviewed, book.bestand.value)
            } finally { db.endTransaction() } // rollback restores the exact sealed run
            assertEquals(start, sequence())
            val temp = File(context.filesDir, "notizen.json.neu")
            assertTrue(temp.mkdir())
            try {
                try { submit(); fail("Expected the file write to fail") } catch (_: IOException) {}
            } finally { assertTrue(temp.delete()) }
            assertSame(reviewed, book.bestand.value)
            assertEquals(start, sequence())
            assertFalse(queue.hasKind(peer.device_id, "personal_sync.deletion_decision"))
            assertEquals(33, open().bestand.value.notizen.size)

            val kind = "personal_sync.deletion_decision"
            fun frames() = db.rawQuery("SELECT message_id FROM outbox WHERE kind=?", arrayOf(kind)).use { rows ->
                buildList<JsonObject> {
                    while (rows.moveToNext()) add(checkNotNull(queue.outboxWireMessage(peer.device_id, rows.getString(0))))
                }
            }
            fun bodies() = frames().map { it.getValue("body").jsonObject }
            db.execSQL("CREATE TRIGGER group_limit BEFORE INSERT ON outbox WHEN NEW.kind='$kind' AND " +
                "(SELECT COUNT(*) FROM outbox WHERE kind='$kind')=32 BEGIN SELECT RAISE(ABORT,'group limit'); END")
            try {
                try { submit(); fail("Expected the last enqueue to fail") }
                catch (failure: PersonalDeletionQueueFailure) { assertTrue(failure.cause is SQLiteException) }
            } finally { db.execSQL("DROP TRIGGER group_limit") }
            assertEquals(start + 1, sequence())
            assertEquals(32, bodies().size)
            assertFalse(submit())
            assertEquals(start + 1, sequence())
            val reopened = open()
            documents.set(null, reopened)
            val pending = reopened.personalSyncPendingDecisions()
            assertEquals(selected.map { it.proposal_id }, pending.map { it.proposal_id })
            assertEquals(selected.map { it.run_id }, pending.map { it.run_id })
            assertTrue(reopened.bestand.value.notizen.isEmpty())
            assertTrue(reopened.bestand.value.personalSync.pending_proposals.isEmpty())
            val durable = File(context.filesDir, "notizen.json").readBytes()
            val replay = TelefonWerk::class.java.getDeclaredMethod("replayPendingDeletionDecisions").apply { isAccessible = true }
            repeat(2) { replay.invoke(work) }
            val sent = bodies()
            assertEquals(33, sent.size)
            assertEquals(pending.map { it.decision_id }.toSet(), sent.map { it.string("decision_id") }.toSet())
            for (body in sent) {
                val entry = pending.single { it.decision_id == body.string("decision_id") }
                assertEquals(entry.run_id, body.string("run_id"))
                assertEquals(entry.proposal_id, body.getValue("decisions").jsonArray.single().jsonObject.string("proposal_id"))
            }
            assertArrayEquals(durable, File(context.filesDir, "notizen.json").readBytes())

            val pipe = object : TelefonRoehre {
                override val input = java.io.ByteArrayInputStream(byteArrayOf())
                override val output = java.io.ByteArrayOutputStream()
                override fun close() = Unit
            }
            val channel = TelefonSecureChannel(pipe.input, pipe.output, ByteArray(16), ByteArray(32),
                ByteArray(4), ByteArray(32), ByteArray(4))
            val session = PersonalNoteSession()
            val type = TelefonWerk::class.java
            val generation = field(type, "pairingGeneration").getLong(work)
            @Suppress("UNCHECKED_CAST")
            (field(type, "noteSessions").get(work) as MutableMap<TelefonSecureChannel, PersonalNoteSession>)[channel] = session
            @Suppress("UNCHECKED_CAST")
            (field(type, "sessionPipes").get(work) as MutableMap<TelefonSecureChannel, TelefonRoehre>)[channel] = pipe
            field(type, "activeTransport").set(work, TelefonTransportArt.WIFI to pipe)
            field(type, "activeChannel").set(work, channel)
            field(type, "serviceRunning").setBoolean(work, true)
            val due = type.getDeclaredMethod("sendDue", TelefonPeer::class.java, TelefonSecureChannel::class.java)
                .apply { isAccessible = true }
            fun sendPage() {
                due.invoke(work, peer, channel)
                // due() selects at most 32. Keep retries out of the next page even on a slow host.
                db.execSQL("UPDATE outbox SET next_attempt_ms=expires_ms WHERE attempts>0 AND kind=?", arrayOf(kind))
            }
            fun ack(frame: JsonObject, status: String, error: String = "none", from: String = peer.device_id) {
                work.handleSessionAck(peer.copy(device_id = from), TelefonNachrichten.ack(frame.string("message_id"), status, error),
                    session, generation, TelefonTransportArt.WIFI, channel)
            }
            val original = frames()
            val first = original.first()
            ack(first, "accepted")
            assertEquals(original.toSet(), frames().toSet())
            repeat(2) { sendPage() }
            assertTrue(original.all { queue.attempts(it.string("message_id")) > 0 })
            try { ack(first, "accepted", from = uuid()); fail("Expected foreign peer rejection") }
            catch (_: TelefonProtokollFehler) {}
            ack(first, "rejected", "temporary_failure")
            assertEquals(original.toSet(), frames().toSet())
            assertArrayEquals(durable, File(context.filesDir, "notizen.json").readBytes())

            // SQLite has consumed the ACK, but saving the updated book is interrupted.
            assertTrue(temp.mkdir())
            try {
                try { ack(first, "accepted"); fail("Expected the ACK write to fail") }
                catch (_: IOException) {}
            } finally { assertTrue(temp.delete()) }
            assertEquals(original.drop(1).toSet(), frames().toSet())
            assertArrayEquals(durable, File(context.filesDir, "notizen.json").readBytes())
            val recovered = open()
            documents.set(null, recovered)
            assertEquals(pending, recovered.personalSyncPendingDecisions())
            replay.invoke(work)
            val retries = frames()
            assertEquals(33, retries.size)
            assertEquals(sent.toSet(), bodies().toSet())
            assertEquals(original.drop(1).toSet(), retries.intersect(original.toSet()))
            val replacement = retries.single { it !in original }
            ack(replacement, "accepted")
            assertEquals(retries.toSet(), frames().toSet())
            sendPage()
            assertTrue(queue.attempts(replacement.string("message_id")) > 0)
            ack(first, "duplicate") // stale message ID must not consume the replacement
            assertEquals(retries.toSet(), frames().toSet())
            assertEquals(pending, recovered.personalSyncPendingDecisions())
            val remaining = pending.toMutableList()
            for ((i, frame) in retries.reversed().withIndex()) {
                val decision = frame.getValue("body").jsonObject.string("decision_id")
                assertTrue(remaining.removeAll { it.decision_id == decision })
                ack(frame, if (i % 2 == 0) "duplicate" else "accepted")
                assertEquals(remaining, recovered.personalSyncPendingDecisions())
                val savedBytes = File(context.filesDir, "notizen.json").readBytes()
                ack(frame, "accepted")
                assertArrayEquals(savedBytes, File(context.filesDir, "notizen.json").readBytes())
            }
            field(type, "serviceRunning").setBoolean(work, false)
            channel.close()
            assertTrue(remaining.isEmpty())
            documents.set(null, open())
            replay.invoke(work)
            assertTrue(frames().isEmpty())
            val end = open().bestand.value
            assertTrue(end.notizen.isEmpty())
            assertTrue(end.personalSync.pending_decisions.isEmpty())
            assertTrue(end.personalSync.pending_proposals.isEmpty())
            assertEquals(pending.map { it.decision_id }.toSet(), end.personalSync.applied_decision_proofs.map { it.decision_id }.toSet())
        } finally {
            previous.forEach { (field, value) -> field.set(null, value) }
            Security.removeProvider(provider.name)
        }
    }
}
