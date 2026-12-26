package io.gitlab.maik3531.magnolienotes.telefon

import android.app.Application
import android.content.Context
import androidx.test.core.app.ApplicationProvider
import io.gitlab.maik3531.magnolienotes.daten.Ablage
import io.gitlab.maik3531.magnolienotes.daten.Aufgabe
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File
import java.security.Provider
import java.security.Security
import java.util.UUID
import javax.crypto.spec.SecretKeySpec

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], application = Application::class)
class PersonalDeletionDecisionReplayTest {
    @Test fun anAlteredDecisionCannotReuseTheOriginalAcknowledgment() = exercise(false)
    @Test fun aBatchCannotReuseAnotherDirectionsAck() = exercise(true)

    private fun exercise(batchOnly: Boolean) {
        fun field(owner: Class<*>, name: String) = owner.getDeclaredField(name).apply { isAccessible = true }
        val context = ApplicationProvider.getApplicationContext<Context>()
        val provider = object : Provider("DeletionDecisionReplayFixture", 1.0, "Synthetic keys only") {
            init { put("KeyStore.AndroidKeyStore", InvitationTestKeyStore::class.java.name) }
        }
        val documentsField = field(Ablage::class.java, "einzig")
        val singletonFields = listOf(documentsField, field(TelefonAblage::class.java, "instance"),
            field(TelefonWerk::class.java, "instance"))
        val prior = singletonFields.associateWith { it.get(null) }
        Security.insertProviderAt(provider, 1)
        singletonFields.forEach { it.set(null, null) }
        try {
            val documents = Ablage.fuerTest(context) { SecretKeySpec(ByteArray(32) { 19 }, "AES") }
            documentsField.set(null, documents)
            val storage = TelefonAblage.get(context)
            storage.identity("Synthetic Notes").second.fill(0)
            storage.setEnabled(true)
            storage.setPersonalSync(true, false, true, false, true)
            val peerId = UUID.randomUUID().toString()
            val peer = TelefonPeer(peerId, "Synthetic Organizer", TelefonKrypto.b64(ByteArray(32) { 23 }),
                own_device = true, remote_own_device = true, personal_tasks_sync_granted = true,
                remote_personal_tasks_sync_granted = true, personal_deletions_sync_granted = true,
                remote_personal_deletions_sync_granted = true, remote_personal_tasks_sync_available = true,
                remote_personal_tasks_sync_versions = listOf(1))
            storage.savePeer(peer)
            val work = TelefonWerk.get(context)
            val queue = field(TelefonWerk::class.java, "queue").get(work) as TelefonQueue
            val receive = TelefonWerk::class.java.getDeclaredMethod("receiveMessage", TelefonPeer::class.java, JsonObject::class.java,
                kotlin.jvm.functions.Function1::class.java, PersonalNoteSession::class.java).apply { isAccessible = true }
            fun send(frame: JsonObject): JsonObject {
                val replies = mutableListOf<JsonObject>()
                receive.invoke(work, peer, frame, { reply: JsonObject -> replies.add(reply); Unit }, PersonalNoteSession())
                return replies.single()
            }
            val run = UUID.randomUUID().toString()
            queue.rememberPersonalRun(peerId, buildJsonObject {
                put("format", 1); put("run_id", run); put("trigger", "manual")
                put("modules", JsonArray(listOf(JsonPrimitive("tasks"))))
            }, System.currentTimeMillis() + 60_000)
            if (batchOnly) {
                val batch = PersonalSyncProtokoll.batch(run, emptyList(), 0, last = false, reply = false)
                val original = TelefonNachrichten.message("personal_sync.batch", batch, 60_000)
                assertEquals("accepted", send(original).string("status"))
                val id = original.string("message_id")
                val priorAck = checkNotNull(queue.duplicateResult(peerId, id))
                assertTrue(priorAck.first in setOf("accepted", "duplicate"))
                for (fieldChange in listOf("reply" to JsonPrimitive(true), "batch_id" to JsonPrimitive(UUID.randomUUID().toString()))) {
                    val other = JsonObject(original + ("body" to JsonObject(batch + fieldChange)))
                    val rejection = send(other)
                    assertEquals("rejected", rejection.string("status"))
                    assertEquals("conflict", rejection.string("error"))
                    assertTrue(queue.receivedMatches(peerId, original))
                }
                assertEquals(priorAck.first, send(original).string("status"))
                return
            }
            val task = "synthetic-task"
            documents.setzeAufgabe(Aufgabe(task, "Already removed on Notes"))
            documents.personalSyncSnapshot(setOf("tasks"), 1)
            documents.personalSyncAcknowledge(peerId)
            documents.loescheAufgabe(task)
            documents.personalSyncSnapshot(setOf("tasks"), 1)
            val tombstone = documents.bestand.value.personalSync.entities.getValue("task\u0000$task")
            assertEquals("local_pending", tombstone.status)
            val decision = buildJsonObject {
                put("proposal_id", tombstone.proposal_id); put("decision", "delete")
                put("expected_clock", JsonArray(tombstone.clock.map {
                    buildJsonObject { put("actor_id", it.actor_id); put("counter", it.counter) }
                }))
            }
            val body = buildJsonObject {
                put("format", 1); put("run_id", run); put("decision_id", UUID.randomUUID().toString())
                put("decisions", JsonArray(listOf(decision)))
            }
            val frame = TelefonNachrichten.message("personal_sync.deletion_decision", body, 60_000)
            assertEquals("accepted", send(frame).string("status"))
            val file = File(context.filesDir, "notizen.json")
            val durable = file.readBytes()
            val changed = JsonObject(decision + ("decision" to JsonPrimitive("restore")))
            val retry = JsonObject(frame + ("body" to JsonObject(body + ("decisions" to JsonArray(listOf(changed))))))
            assertEquals("conflict", send(retry).string("error"))
            assertEquals("duplicate", send(frame).string("status"))
            assertTrue(queue.receivedMatches(peerId, frame))
            assertFalse(queue.receivedMatches(peerId, retry))
            assertArrayEquals(durable, file.readBytes())
        } finally {
            prior.forEach { (field, value) -> field.set(null, value) }
            Security.removeProvider(provider.name)
        }
    }
}
