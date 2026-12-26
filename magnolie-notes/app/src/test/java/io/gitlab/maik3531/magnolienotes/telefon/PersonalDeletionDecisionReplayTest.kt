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
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.security.Provider
import java.security.Security
import java.util.UUID
import java.util.concurrent.Callable
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference
import java.util.concurrent.locks.ReentrantLock
import javax.crypto.spec.SecretKeySpec

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], application = Application::class)
class PersonalDeletionDecisionReplayTest {
    @Test fun anAlteredDecisionCannotReuseTheOriginalAcknowledgment() = exercise(false)
    @Test fun aBatchCannotReuseAnotherDirectionsAck() = exercise(true)

    @Test fun aReportAfterTheProposalCannotConfirmAnUnchangedTask() = exercise(false, reportFirst = false)
    @Test fun aProposalAfterTheReportCannotConfirmAnUnchangedTask() = exercise(false, reportFirst = true)
    @Test fun aVersionOneProposalRemainsReviewableWithoutSharedPreferences() =
        exercise(false, reportFirst = false, legacy = true)

    @Test fun freshMessagesCannotChangeOrReopenAnOrdinaryOffer() =
        exercise(false, reportFirst = false, legacy = true, repeats = true)

    @Test fun pendingRestoreRemembersOnlyTheExactOrdinaryOffer() =
        exercise(false, reportFirst = false, legacy = true, repeats = true, restored = false)

    @Test fun acceptedRestoreCannotReopenOnFreshMessageOrFollowingRun() =
        exercise(false, reportFirst = false, legacy = true, repeats = true, restored = true)

    private enum class RestoreRun { EXPIRED, MISSING, INVALID, ACKED }

    private fun restoreRun(change: RestoreRun) =
        exercise(false, reportFirst = false, legacy = true, repeats = true, originChange = change)

    @Test fun pendingRestoreRequiresUnexpiredOriginalRunOnFreshAndDuplicateFrames() = restoreRun(RestoreRun.EXPIRED)
    @Test fun pendingRestoreRequiresExistingOriginalRunOnFreshAndDuplicateFrames() = restoreRun(RestoreRun.MISSING)
    @Test fun pendingRestoreRequiresAuthenticatedOriginalRunOnFreshAndDuplicateFrames() = restoreRun(RestoreRun.INVALID)
    @Test fun acknowledgedRestoreSurvivesOriginalRunExpiryOnFreshAndDuplicateFrames() = restoreRun(RestoreRun.ACKED)

    private enum class Boundary { LIVE, HISTORICAL, MISSING_RUN, PROOF, REPLAY, WIRE, CONTROL, REVOKE, SHARED, UNPAIR,
        ORPHAN, ACK, FRESH, UNBOUND, REUSED, BEFORE, DUPLICATE, OTHER_SEND, OTHER_ACK, LOST, FAILED,
        EARLY, REVOKE_WRITER, REVOKE_READY, ALTERED, RETRY, SESSION, GENERATION, REPLACED_ACK, PIPE,
        WAIT_REVOKE, WAIT_TIMEOUT, ADMITTED_REVOKE, IO_ACK, IO_TIMEOUT, LATE_RETURN, STALE_SHARED, STALE_GRANT }

    @Test fun queuedWriterLetsTaskRevocationFinishBeforeRelease() = boundary(Boundary.WAIT_REVOKE)
    @Test fun occupiedWriterTimesOutWithoutRetiringThePipe() = boundary(Boundary.WAIT_TIMEOUT)
    @Test fun concurrentGrantLossAfterWriterAuthorizationPreventsFirstByte() = boundary(Boundary.ADMITTED_REVOKE)
    @Test fun concurrentAckDuringPartialWriteCannotConfirmUntilAfterFlush() = boundary(Boundary.IO_ACK)
    @Test fun watchdogInterruptsOnlyOriginalPartialWriteAfterWifiReplacement() = boundary(Boundary.IO_TIMEOUT)
    @Test fun blockedOutputReturningNormallyAfterWatchdogCannotPublish() = boundary(Boundary.LATE_RETURN)
    @Test fun missingSharedEchoDoesNotAcknowledgeAnAlreadySelectedTaskDecision() = boundary(Boundary.STALE_SHARED)
    @Test fun grantLossAfterDueSelectionDoesNotForgeAnAck() = boundary(Boundary.STALE_GRANT)

    @Test fun queuedAloneCannotConfirm() = boundary(Boundary.BEFORE)
    @Test fun originalDuplicateConfirms() = boundary(Boundary.DUPLICATE)
    @Test fun otherWifiChannelCannotSend() = boundary(Boundary.OTHER_SEND)
    @Test fun otherWifiChannelCannotConfirm() = boundary(Boundary.OTHER_ACK)
    @Test fun lostPipeCannotConfirm() = boundary(Boundary.LOST)
    @Test fun failedFlushCannotConfirm() = boundary(Boundary.FAILED)
    @Test fun ackInsideFlushCannotConfirm() = boundary(Boundary.EARLY)
    @Test fun revokedAtWriterCannotStartFrame() = boundary(Boundary.REVOKE_WRITER)
    @Test fun revokedAfterAuthorizationCannotStartFrame() = boundary(Boundary.REVOKE_READY)
    @Test fun changedEnvelopeCannotUseReceipt() = boundary(Boundary.ALTERED)
    @Test fun bookFailureRequiresNewFrameAndNewAck() = boundary(Boundary.RETRY)
    @Test fun replacedSessionCannotConfirm() = boundary(Boundary.SESSION)
    @Test fun newGenerationCannotConfirm() = boundary(Boundary.GENERATION)
    @Test fun replacementAfterWriteCannotConfirm() = boundary(Boundary.REPLACED_ACK)
    @Test fun reassignedPipeCannotConfirm() = boundary(Boundary.PIPE)

    @Test fun replacementWithSameKeyCannotUseOpenReview() = boundary(Boundary.LIVE)
    @Test fun replacementWithNewKeyCannotUseReopenedReview() = boundary(Boundary.HISTORICAL)
    @Test fun missingOldRunCannotAdoptHistoricalOfferAcrossPairings() = boundary(Boundary.MISSING_RUN)
    @Test fun completedUnpairCannotAuthenticateRepeatWithHistoricalProof() = boundary(Boundary.PROOF)
    @Test fun startupCannotRequeueForReplacement() = boundary(Boundary.REPLAY)
    @Test fun replacementCannotReceivePreviouslyQueuedDecision() = boundary(Boundary.WIRE)
    @Test fun originalPairCanReceiveItsDecision() = boundary(Boundary.CONTROL)
    @Test fun taskRevocationInvalidatesAlreadyReadDueList() = boundary(Boundary.REVOKE)
    @Test fun enablingSharedDeletesAgainCannotReviveOpenReview() = boundary(Boundary.SHARED)
    @Test fun completedUnpairInvalidatesOpenReview() = boundary(Boundary.UNPAIR)
    @Test fun ackFromReplacementCannotConsumeOldDecision() = boundary(Boundary.ACK)
    @Test fun outboxWithoutBookDecisionCannotSend() = boundary(Boundary.ORPHAN)
    @Test fun sameKeyFreshV1ReviewAfterUnpairWorks() = boundary(Boundary.FRESH)
    @Test fun unboundRunCannotGainAuthorityFromRequestRetry() = boundary(Boundary.UNBOUND)
    @Test fun reusedRunIdCannotAuthorizeOldReview() = boundary(Boundary.REUSED)

    private fun boundary(step: Boundary) = exercise(false, reportFirst = false,
        legacy = step != Boundary.SHARED && step != Boundary.STALE_SHARED, step = step)

    private fun writerLimit(step: Boundary, work: TelefonWerk, storage: TelefonAblage, queue: TelefonQueue,
        owner: TelefonPeer, documents: Ablage, session: PersonalNoteSession, entry: TelefonOutboxEintrag) {
        fun field(name: String) = TelefonWerk::class.java.getDeclaredField(name).apply { isAccessible = true }
        val active = field("activeChannel")
        val transport = field("activeTransport")
        val running = field("serviceRunning")
        val epoch = field("pairingGeneration").getLong(work)
        @Suppress("UNCHECKED_CAST")
        val sessions = field("noteSessions").get(work) as MutableMap<TelefonSecureChannel, PersonalNoteSession>
        @Suppress("UNCHECKED_CAST")
        val pipes = field("sessionPipes").get(work) as MutableMap<TelefonSecureChannel, TelefonRoehre>
        val wifi = TelefonTransportArt.WIFI
        val decision = documents.personalSyncPendingDecisions().single()
        val db = (TelefonQueue::class.java.getDeclaredField("helper").apply { isAccessible = true }
            .get(queue) as TelefonDatenbank).writableDatabase
        val waiting = step == Boundary.WAIT_REVOKE || step == Boundary.WAIT_TIMEOUT
        val stale = step == Boundary.STALE_SHARED || step == Boundary.STALE_GRANT
        val entered = CountDownLatch(1)
        val release = CountDownLatch(1)
        val closed = CountDownLatch(1)
        val replacedClosed = CountDownLatch(1)
        val sender = AtomicReference<Thread>()
        lateinit var writer: ReentrantLock
        val echo = session.sharedReceived
        var controlBytes = 0
        fun removeGrant() {
            storage.savePeer(owner.copy(remote_personal_deletions_sync_granted = false))
            assertFalse(checkNotNull(storage.peers().peer).remote_personal_deletions_sync_granted)
        }
        val bytes = object : ByteArrayOutputStream() {
            override fun flush() {
                super.flush()
                if (stale && controlBytes == 0) {
                    // This control and the decision came from the same due() snapshot.
                    controlBytes = size()
                    if (step == Boundary.STALE_SHARED) session.sharedReceived = null else removeGrant()
                }
            }
            override fun write(b: ByteArray, off: Int, len: Int) {
                if (step != Boundary.IO_ACK && step != Boundary.IO_TIMEOUT && step != Boundary.LATE_RETURN)
                    return super.write(b, off, len)
                check(writer.isHeldByCurrentThread && len > 1)
                check(!Thread.holdsLock(work) && !Thread.holdsLock(storage) &&
                    !Thread.holdsLock(Ablage.SCHREIBSPERRE) && !db.inTransaction())
                if (step != Boundary.LATE_RETURN) super.write(b, off, 1)
                entered.countDown()
                check(release.await(5, TimeUnit.SECONDS)) { "test output was never released" }
                if (step == Boundary.LATE_RETURN) return // Simulate a stream swallowing close without an exception.
                if (closed.count == 0L) throw java.io.IOException("original pipe closed during frame")
                super.write(b, off + 1, len - 1)
            }
        }
        val pipe = object : TelefonRoehre {
            override val input = ByteArrayInputStream(byteArrayOf())
            override val output = bytes
            override fun aktuell() = step == Boundary.LATE_RETURN || closed.count != 0L
            override val expiresAtNanos: Long get() {
                if (step == Boundary.ADMITTED_REVOKE) {
                    // The real watchdog samples this after DB authorization, still owning writer.
                    check(writer.isHeldByCurrentThread && !Thread.holdsLock(storage) &&
                        !Thread.holdsLock(Ablage.SCHREIBSPERRE) && !db.inTransaction())
                    entered.countDown()
                    check(release.await(4, TimeUnit.SECONDS))
                }
                return Long.MAX_VALUE
            }
            override fun close() {
                closed.countDown()
                release.countDown()
            }
        }
        val replacement = object : TelefonRoehre {
            override val input = ByteArrayInputStream(byteArrayOf())
            override val output = ByteArrayOutputStream()
            override fun close() = replacedClosed.countDown()
        }
        fun channel(p: TelefonRoehre) = TelefonSecureChannel(p.input, p.output, ByteArray(16), ByteArray(32),
            ByteArray(4), ByteArray(32), ByteArray(4))
        val original = channel(pipe)
        val other = channel(replacement)
        writer = TelefonSecureChannel::class.java.getDeclaredField("writer").apply { isAccessible = true }
            .get(original) as ReentrantLock
        val send = TelefonWerk::class.java.getDeclaredMethod("sendDue", TelefonPeer::class.java,
            TelefonSecureChannel::class.java).apply { isAccessible = true }
        fun due() {
            try { send.invoke(work, owner, original) }
            catch (e: java.lang.reflect.InvocationTargetException) { throw e.targetException }
        }
        fun ack(source: TelefonSecureChannel = original) = work.handleSessionAck(owner,
            TelefonNachrichten.ack(entry.messageId, "accepted", "none"), checkNotNull(sessions[source]),
            epoch, wifi, source)
        fun pending() {
            assertEquals(entry.payload, queue.outboxWireMessage(owner.device_id, entry.messageId))
            assertEquals(0, queue.attempts(entry.messageId))
            assertEquals(decision, documents.personalSyncPendingDecisions().single())
        }
        val pool = Executors.newFixedThreadPool(2) { task -> Thread(task, "decision-limit").apply { isDaemon = true } }
        try {
            sessions[original] = session
            pipes[original] = pipe
            active.set(work, original)
            transport.set(work, wifi to pipe)
            running.setBoolean(work, true)
            assertEquals(listOf(entry), queue.due(owner.device_id, wifi))
            if (stale) queue.queue(owner.device_id, "personal_sync.settings",
                buildJsonObject { put("format", 1); put("own_device", true) }, 60_000)
            if (waiting) writer.lock()
            val started = CountDownLatch(1)
            val finished = CountDownLatch(1)
            val sending = pool.submit(Callable {
                sender.set(Thread.currentThread())
                started.countDown()
                try { due() } finally { finished.countDown() }
            })
            assertTrue(started.await(2, TimeUnit.SECONDS))
            if (waiting) {
                // Observe actual contention on this channel's existing ReentrantLock.
                // The bounded waits only cap observation; success requires the queued thread.
                for (i in 1..2000) {
                    if (writer.hasQueuedThread(sender.get()) || finished.await(1, TimeUnit.MILLISECONDS)) break
                }
                assertTrue(writer.hasQueuedThread(sender.get()))
                if (step == Boundary.WAIT_REVOKE) {
                    pool.submit(Callable {
                        work.setPersonalSync(true, false, false, false, true, reconnectAfterChange = false)
                    }).get(1500, TimeUnit.MILLISECONDS)
                    assertTrue(writer.hasQueuedThread(sender.get()))
                    writer.unlock()
                }
                sending.get(3500, TimeUnit.MILLISECONDS)
                if (writer.isHeldByCurrentThread) writer.unlock()
                assertEquals(0, bytes.size())
                assertEquals(1L, closed.count)
                if (step == Boundary.WAIT_REVOKE) {
                    assertNull(queue.outboxWireMessage(owner.device_id, entry.messageId))
                    assertTrue(documents.personalSyncPendingDecisions().isEmpty())
                    return
                }
                ack()
                pending()
                pool.submit(Callable { due() }).get(4, TimeUnit.SECONDS)
            } else if (step == Boundary.ADMITTED_REVOKE) {
                assertTrue(entered.await(3, TimeUnit.SECONDS))
                pool.submit(Callable { removeGrant() }).get(1200, TimeUnit.MILLISECONDS)
                release.countDown()
                sending.get(3, TimeUnit.SECONDS)
                assertEquals(0, bytes.size())
                assertEquals(1L, closed.count)
                pending()
                return
            } else if (stale) {
                sending.get(4, TimeUnit.SECONDS)
                assertTrue(controlBytes > 0)
                assertEquals(controlBytes, bytes.size())
                pending()
                if (step == Boundary.STALE_GRANT) {
                    storage.savePeer(owner)
                    pool.submit(Callable { due() }).get(4, TimeUnit.SECONDS)
                    assertEquals(controlBytes, bytes.size())
                    pending()
                    return
                }
                session.sharedReceived = checkNotNull(echo)
                pool.submit(Callable { due() }).get(4, TimeUnit.SECONDS)
            } else {
                assertTrue(entered.await(3, TimeUnit.SECONDS))
                val prefix = if (step == Boundary.LATE_RETURN) 0 else 1
                assertEquals(prefix, bytes.size())
                pool.submit(Callable {
                    ack()
                    pending()
                    if (step == Boundary.IO_TIMEOUT) synchronized(work) {
                        sessions[other] = PersonalNoteSession()
                        pipes[other] = replacement
                        active.set(work, other)
                        transport.set(work, wifi to replacement)
                    }
                    Unit
                }).get(1500, TimeUnit.MILLISECONDS)
                assertFalse(sending.isDone)
                if (step == Boundary.IO_TIMEOUT || step == Boundary.LATE_RETURN) {
                    // Only close() can release this write before the fixture backstop.
                    assertTrue(closed.await(3500, TimeUnit.MILLISECONDS))
                    val error = runCatching { sending.get(2, TimeUnit.SECONDS) }.exceptionOrNull()
                    assertTrue(error is java.util.concurrent.ExecutionException && error.cause is java.io.IOException)
                    if (step == Boundary.IO_TIMEOUT)
                        assertEquals("original pipe closed during frame", error?.cause?.message)
                    assertEquals(prefix, bytes.size())
                    assertEquals(1L, replacedClosed.count)
                    assertEquals(0, replacement.output.size())
                    assertFalse(writer.isLocked)
                    ack()
                    if (step == Boundary.IO_TIMEOUT) ack(other)
                    pending()
                    return
                }
                release.countDown()
                sending.get(3, TimeUnit.SECONDS)
            }
            assertEquals(1L, closed.count)
            assertEquals(1, queue.attempts(entry.messageId))
            assertEquals(decision, documents.personalSyncPendingDecisions().single())
            val input = ByteArrayInputStream(bytes.toByteArray().drop(controlBytes).toByteArray())
            val frame = TelefonRahmen.lesen(input, TelefonParameter.VERSCHLUESSELT_RAHMEN_MAX)
            assertEquals(if (stale) 1L else 0L, frame.long("seq"))
            val header = JsonObject(frame.filterKeys { it != "ciphertext" })
            val clear = TelefonKrypto.entschluesseln(ByteArray(32), TelefonKrypto.nonce(ByteArray(4), frame.long("seq")),
                java.util.Base64.getDecoder().decode(frame.string("ciphertext")), TelefonKanonisch.bytes(header))
            assertEquals(entry.payload, TelefonKanonisch.json.parseToJsonElement(clear.decodeToString()))
            assertEquals(0, input.available())
            ack()
            assertNull(queue.outboxWireMessage(owner.device_id, entry.messageId))
            assertTrue(documents.personalSyncPendingDecisions().isEmpty())
        } finally {
            release.countDown()
            if (writer.isHeldByCurrentThread) writer.unlock()
            pool.shutdownNow()
            assertTrue("writer or ACK blocked", pool.awaitTermination(4, TimeUnit.SECONDS))
            running.setBoolean(work, false)
            transport.set(work, null)
            active.set(work, null)
            sessions.clear()
            pipes.clear()
            assertFalse("writer leaked after sender termination", writer.isLocked)
            original.close()
            other.close()
        }
    }

    private fun exercise(batchOnly: Boolean, reportFirst: Boolean? = null, legacy: Boolean = false,
                         repeats: Boolean = false, step: Boundary? = null, restored: Boolean? = null,
                         originChange: RestoreRun? = null) {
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
            val shared = reportFirst != null && !legacy
            val peer = TelefonPeer(peerId, "Synthetic Organizer", TelefonKrypto.b64(ByteArray(32) { 23 }),
                file_pairing_epoch = if (step == null) "" else "a".repeat(64),
                own_device = true, remote_own_device = true, personal_tasks_sync_granted = true,
                remote_personal_tasks_sync_granted = true, personal_deletions_sync_granted = true,
                remote_personal_deletions_sync_granted = true, remote_personal_tasks_sync_available = true,
                remote_personal_tasks_sync_versions = if (shared) listOf(1, SharedSyncSettings.VERSION) else listOf(1),
                remote_personal_notes_sync_available = shared,
                remote_personal_notes_sync_versions = if (shared) listOf(1, SharedSyncSettings.VERSION) else listOf(1))
            storage.savePeer(peer)
            val work = TelefonWerk.get(context)
            val queue = field(TelefonWerk::class.java, "queue").get(work) as TelefonQueue
            val receive = TelefonWerk::class.java.getDeclaredMethod("receiveMessage", TelefonPeer::class.java, JsonObject::class.java,
                kotlin.jvm.functions.Function1::class.java, PersonalNoteSession::class.java).apply { isAccessible = true }
            val session = PersonalNoteSession()
            if (shared) {
                work.changeSharedSetting(peerId, peer.static_public, "content_mode", JsonPrimitive("two_way"))
                val settings = work.changeSharedSetting(peerId, peer.static_public, "skip_deletions", JsonPrimitive(false))
                val effective = SharedSyncSettings.effective(settings)
                assertEquals(JsonPrimitive("two_way"), effective["content_mode"])
                assertEquals(JsonPrimitive(false), effective["skip_deletions"])
                session.capabilitiesReceived = true
                session.grantsReceived = true
                session.ownSettingsReceived = true
                session.sharedSent = settings
                session.sharedReceived = settings
            }
            fun send(frame: JsonObject, sender: TelefonPeer = peer): JsonObject {
                val replies = mutableListOf<JsonObject>()
                receive.invoke(work, sender, frame, { reply: JsonObject -> replies.add(reply); Unit },
                    if (reportFirst == null) PersonalNoteSession() else session)
                return replies.single()
            }
            val run = UUID.randomUUID().toString()
            val request = buildJsonObject {
                put("format", 1); put("run_id", run); put("trigger", "manual")
                put("modules", JsonArray(listOf(JsonPrimitive("tasks"))))
            }
            val start = System.currentTimeMillis()
            if (step == Boundary.UNBOUND) {
                storage.savePeer(peer.copy(remote_personal_deletions_sync_granted = false))
                queue.rememberPersonalRun(peerId, request, start + 60_000)
                storage.savePeer(peer)
            }
            queue.rememberPersonalRun(peerId, request, start + 60_000, now = if (repeats) start - 10_000 else start)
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
            if (reportFirst != null) {
                documents.setzeAufgabe(Aufgabe(task, "Keep until explicitly confirmed"))
                documents.personalSyncSnapshot(setOf("tasks"), 1)
                documents.personalSyncAcknowledge(peerId)
                val meta = documents.bestand.value.personalSync.entities.getValue("task\u0000$task")
                val proposalId = if (repeats) "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee" else UUID.randomUUID().toString()
                val now = System.currentTimeMillis()
                val proposal = buildJsonObject {
                    put("proposal_id", proposalId); put("kind", "task"); put("id", task); put("parent_id", "")
                    put("prior_hash", meta.hash); put("deleted_ms", now); put("label", "Desktop task")
                    val clock = meta.clock.associate { it.actor_id to it.counter } + (peerId to 1L)
                    put("clock", JsonArray(clock.toSortedMap().map { (actor, count) ->
                        buildJsonObject { put("actor_id", actor); put("counter", count) }
                    }))
                }
                val frame = TelefonNachrichten.message("personal_sync.deletion_proposals", buildJsonObject {
                    put("format", 1); put("run_id", run); put("proposal_batch_id", UUID.randomUUID().toString())
                    put("sequence", 0); put("last", true); put("proposals", JsonArray(listOf(proposal)))
                }, 60_000)
                if (step != null) {
                    if (step == Boundary.UNBOUND) {
                        assertEquals("rejected", send(frame).string("status"))
                        assertTrue(documents.bestand.value.personalSync.pending_proposals.isEmpty())
                        assertEquals(task, documents.bestand.value.aufgaben.single().id)
                        return
                    }
                    assertEquals("accepted", send(frame).string("status"))
                    val reviewed = documents.bestand.value
                    val selected = reviewed.personalSync.pending_proposals
                    assertEquals(proposalId, selected.single().proposal_id)
                    val kind = "personal_sync.deletion_decision"
                    fun reopen() = Ablage.fuerTest(context) { SecretKeySpec(ByteArray(32) { 19 }, "AES") }
                        .also { documentsField.set(null, it) }
                    fun replace(sameKey: Boolean, cleanedQueue: Boolean = false): TelefonPeer {
                        val key = if (sameKey) peer.static_public else TelefonKrypto.b64(ByteArray(32) { 24 })
                        val pending = TelefonPeer(peerId, "Replacement", key, state = "paired_unverified",
                            file_pairing_epoch = "b".repeat(64))
                        storage.replaceConfirmedPeer(peer, pending)
                        // Persistent cut in confirmPairing: before queue cleanup or before book cleanup.
                        if (cleanedQueue) queue.deletePeer(peerId)
                        // Model successful finish recovery and subsequent, explicit grants on both sides.
                        storage.savePeer(pending.completePairing())
                        work.initializePersonalDefaults(reconnectAfterChange = false)
                        val current = checkNotNull(storage.peers().peer)
                        assertTrue(current.personal_tasks_sync_granted && current.personal_deletions_sync_granted)
                        storage.savePeer(current.copy(remote_personal_tasks_sync_available = true,
                            remote_personal_tasks_sync_granted = true, remote_personal_deletions_sync_granted = true))
                        return checkNotNull(storage.peers().peer).also {
                            assertEquals(key, it.static_public)
                            assertEquals(pending.file_pairing_epoch, it.file_pairing_epoch)
                        }
                    }
                    when (step) {
                        Boundary.FRESH, Boundary.REUSED -> {
                            if (step == Boundary.FRESH) {
                                work.unpair()
                                storage.savePeer(peer.copy(file_pairing_epoch = "b".repeat(64)))
                            } else queue.deletePeer(peerId)
                            queue.rememberPersonalRun(peerId, request, now + 60_000)
                            val current = checkNotNull(storage.peers().peer)
                            val retry = TelefonNachrichten.message(frame.string("kind"), frame.getValue("body").jsonObject, 60_000)
                            val reply = send(retry, current)
                            val latest = documents.bestand.value
                            assertFalse(work.personalDeletionDecision(latest, current.static_public, selected, "delete"))
                            if (step == Boundary.REUSED) {
                                assertEquals("rejected", reply.string("status"))
                                assertSame(reviewed, latest)
                            } else {
                                assertEquals("accepted", reply.string("status"))
                                val fresh = latest.personalSync.pending_proposals
                                assertNotEquals(selected.single().ordinary_origin, fresh.single().ordinary_origin)
                                assertTrue(work.personalDeletionDecision(latest, current.static_public, fresh, "delete"))
                                assertEquals(fresh.single().ordinary_origin, documents.personalSyncPendingDecisions().single().ordinary_origin)
                            }
                        }
                        Boundary.LIVE, Boundary.HISTORICAL, Boundary.SHARED, Boundary.UNPAIR -> {
                            when (step) {
                                Boundary.SHARED -> for (skip in listOf(true, false))
                                    work.changeSharedSetting(peerId, peer.static_public, "skip_deletions", JsonPrimitive(skip))
                                Boundary.UNPAIR -> {
                                    work.unpair()
                                    assertTrue(documents.bestand.value.personalSync.pending_proposals.isEmpty())
                                    assertNull(queue.personalRun(peerId, run))
                                    storage.savePeer(peer.copy(file_pairing_epoch = "b".repeat(64)))
                                    queue.rememberPersonalRun(peerId, request, now + 60_000)
                                }
                                else -> replace(step == Boundary.LIVE)
                            }
                            val book = if (step == Boundary.HISTORICAL) reopen() else documents
                            val snapshot = if (step == Boundary.HISTORICAL) book.bestand.value else reviewed
                            val key = checkNotNull(storage.peers().peer).static_public
                            assertFalse(work.personalDeletionDecision(snapshot, key, selected, "delete"))
                            assertEquals(task, book.bestand.value.aufgaben.single().id)
                            assertTrue(book.personalSyncPendingDecisions().isEmpty())
                            assertFalse(queue.hasKind(peerId, kind))
                        }
                        Boundary.MISSING_RUN, Boundary.PROOF -> {
                            val other = if (step == Boundary.PROOF) {
                                assertTrue(work.personalDeletionDecision(reviewed, peer.static_public, selected, "delete"))
                                work.unpair()
                                assertTrue(documents.personalSyncPendingDecisions().isEmpty())
                                assertEquals(proposalId, documents.bestand.value.personalSync.applied_decision_proofs.single().proposal_id)
                                peer.copy(file_pairing_epoch = "b".repeat(64)).also { storage.savePeer(it) }
                            } else replace(true, cleanedQueue = true)
                            val book = reopen()
                            work.refreshModules() // normal Custom owner binding after unpair, before the baseline
                            val before = book.bestand.value
                            assertEquals(other.device_id + ":" + other.static_public, before.personalCustom.owner)
                            val bytes = File(context.filesDir, "notizen.json").readBytes()
                            if (step == Boundary.MISSING_RUN) assertEquals(selected, before.personalSync.pending_proposals)
                            val fresh = UUID.randomUUID().toString()
                            queue.rememberPersonalRun(peerId, JsonObject(request + ("run_id" to JsonPrimitive(fresh))), now + 60_000)
                            val body = JsonObject(frame.getValue("body").jsonObject + mapOf(
                                "run_id" to JsonPrimitive(fresh), "proposal_batch_id" to JsonPrimitive(UUID.randomUUID().toString())))
                            val reply = send(TelefonNachrichten.message(frame.string("kind"), body, 60_000), other)
                            assertEquals(reply.toString(), "rejected", reply.string("status"))
                            assertEquals("conflict", reply.string("error"))
                            assertSame(before, book.bestand.value)
                            assertArrayEquals(bytes, File(context.filesDir, "notizen.json").readBytes())
                            assertFalse(queue.hasKind(peerId, kind))
                        }
                        else -> {
                            assertTrue(work.personalDeletionDecision(reviewed, peer.static_public, selected, "delete"))
                            val decision = documents.personalSyncPendingDecisions().single()
                            assertTrue(queue.hasKind(peerId, kind))
                            if (step == Boundary.ACK) {
                                val id = queue.due(peerId, TelefonTransportArt.WIFI).single { it.payload.string("kind") == kind }.messageId
                                replace(true)
                                TelefonWerk::class.java.getDeclaredMethod("handleAck", String::class.java, String::class.java,
                                    String::class.java, String::class.java).apply { isAccessible = true }
                                    .invoke(work, peerId, id, "accepted", "none")
                                assertEquals(decision, reopen().personalSyncPendingDecisions().single())
                                assertNotNull(queue.outboxWireMessage(peerId, id))
                                return
                            }
                            if (step == Boundary.ORPHAN) documents.personalSyncDecisionAccepted(decision.decision_id)
                            if (step == Boundary.REPLAY) {
                                queue.removeKind(peerId, kind)
                                replace(true)
                                assertEquals(decision, reopen().personalSyncPendingDecisions().single())
                                TelefonWerk::class.java.getDeclaredMethod("replayPendingDeletionDecisions")
                                    .apply { isAccessible = true }.invoke(work)
                                assertFalse(queue.hasKind(peerId, kind))
                                return
                            }
                            if (step == Boundary.WIRE) replace(false)
                            if (step == Boundary.REVOKE) queue.queue(peerId, "personal_sync.settings",
                                buildJsonObject { put("format", 1); put("own_device", true) }, 60_000)
                            assertTrue(queue.due(peerId, TelefonTransportArt.WIFI).any { it.payload.string("kind") == kind })
                            val entry = queue.due(peerId, TelefonTransportArt.WIFI).single { it.payload.string("kind") == kind }
                            val owner = checkNotNull(storage.peers().peer)
                            if (step in setOf(Boundary.WAIT_REVOKE, Boundary.WAIT_TIMEOUT, Boundary.ADMITTED_REVOKE,
                                    Boundary.IO_ACK, Boundary.IO_TIMEOUT, Boundary.LATE_RETURN, Boundary.STALE_SHARED, Boundary.STALE_GRANT)) {
                                writerLimit(step, work, storage, queue, owner, documents, session, entry)
                                return
                            }
                            val id = entry.messageId
                            val active = field(TelefonWerk::class.java, "activeChannel")
                            val generation = field(TelefonWerk::class.java, "pairingGeneration")
                            val epoch = generation.getLong(work)
                            @Suppress("UNCHECKED_CAST")
                            val sessions = field(TelefonWerk::class.java, "noteSessions").get(work)
                                as MutableMap<TelefonSecureChannel, PersonalNoteSession>
                            @Suppress("UNCHECKED_CAST")
                            val pipes = field(TelefonWerk::class.java, "sessionPipes").get(work)
                                as MutableMap<TelefonSecureChannel, TelefonRoehre>
                            lateinit var channel: TelefonSecureChannel
                            lateinit var writer: java.util.concurrent.locks.ReentrantLock
                            fun ack(message: String = id, status: String = "accepted", source: TelefonSecureChannel = channel,
                                    notes: PersonalNoteSession = session, current: Long = epoch) =
                                work.handleSessionAck(owner, TelefonNachrichten.ack(message, status, "none"),
                                    notes, current, TelefonTransportArt.WIFI, source)
                            fun pending(message: String = id) {
                                assertNotNull(queue.outboxWireMessage(peerId, message))
                                assertEquals(decision, documents.personalSyncPendingDecisions().single())
                            }
                            var revoked = false
                            var live = true
                            var writing = false
                            var flushed = false
                            var atRevocation = -1
                            val bytes = object : ByteArrayOutputStream() {
                                override fun flush() {
                                    super.flush()
                                    if (writing) {
                                        writing = false
                                        flushed = true
                                        assertFalse(Thread.holdsLock(work))
                                        assertFalse(Thread.holdsLock(storage))
                                        assertFalse(Thread.holdsLock(Ablage.SCHREIBSPERRE))
                                        if (step == Boundary.FAILED) throw java.io.IOException("synthetic flush")
                                        if (step == Boundary.EARLY) {
                                            ack()
                                            pending()
                                        }
                                    }
                                    // The first control precedes decisions in due(). Re-enter the monitor
                                    // to force the same ordering as a setter between two sendDue entries.
                                    if (step == Boundary.REVOKE && !revoked) {
                                        revoked = true
                                        work.setPersonalSync(true, false, false, false, true, reconnectAfterChange = false)
                                        assertFalse(queue.hasKind(peerId, kind))
                                    }
                                }
                            }
                            val pipe = object : TelefonRoehre {
                                override val input = ByteArrayInputStream(byteArrayOf())
                                override fun aktuell() = live
                                override val expiresAtNanos: Long get() {
                                    // The original-pipe watchdog samples this after final DB authorization.
                                    if (step == Boundary.REVOKE_READY && writing && !revoked) {
                                        revoked = true
                                        atRevocation = bytes.size()
                                        work.setPersonalSync(true, false, false, false, true, reconnectAfterChange = false)
                                    }
                                    return Long.MAX_VALUE
                                }
                                override val output: ByteArrayOutputStream get() {
                                    if (writer.isHeldByCurrentThread) {
                                        writing = true
                                        if (step == Boundary.REVOKE_WRITER && !revoked) {
                                            revoked = true
                                            atRevocation = bytes.size()
                                            work.setPersonalSync(true, false, false, false, true, reconnectAfterChange = false)
                                        }
                                    }
                                    return bytes
                                }
                                override fun close() = Unit
                            }
                            val transport = field(TelefonWerk::class.java, "activeTransport")
                            val running = field(TelefonWerk::class.java, "serviceRunning")
                            channel = TelefonSecureChannel(pipe.input, bytes, ByteArray(16), ByteArray(32),
                                ByteArray(4), ByteArray(32), ByteArray(4))
                            writer = field(TelefonSecureChannel::class.java, "writer").get(channel)
                                as java.util.concurrent.locks.ReentrantLock
                            val other = TelefonSecureChannel(pipe.input, bytes, ByteArray(16), ByteArray(32),
                                ByteArray(4), ByteArray(32), ByteArray(4))
                            sessions[channel] = session
                            sessions[other] = session
                            pipes[channel] = pipe
                            pipes[other] = pipe
                            active.set(work, if (step == Boundary.OTHER_SEND) other else channel)
                            transport.set(work, TelefonTransportArt.WIFI to pipe)
                            running.setBoolean(work, true)
                            fun due() {
                                TelefonWerk::class.java.getDeclaredMethod("sendDue", TelefonPeer::class.java,
                                    TelefonSecureChannel::class.java).apply { isAccessible = true }
                                    .invoke(work, owner, channel)
                            }
                            try {
                                if (step == Boundary.BEFORE) {
                                    ack()
                                    pending()
                                    return
                                }
                                if (step == Boundary.FAILED) {
                                    val failure = runCatching { due() }.exceptionOrNull()
                                    assertEquals("synthetic flush", failure?.cause?.message)
                                    assertTrue(flushed)
                                    ack()
                                    pending()
                                    return
                                }
                                due()
                                if (step == Boundary.REVOKE_WRITER || step == Boundary.REVOKE_READY) {
                                    assertTrue(revoked)
                                    assertFalse(queue.hasKind(peerId, kind))
                                    assertEquals(atRevocation, bytes.size())
                                }
                                if (step !in setOf(Boundary.WIRE, Boundary.REVOKE, Boundary.ORPHAN,
                                        Boundary.OTHER_SEND, Boundary.REVOKE_WRITER, Boundary.REVOKE_READY)) {
                                    assertTrue(flushed)
                                    pending()
                                    when (step) {
                                        Boundary.OTHER_ACK -> { active.set(work, other); ack(source = other) }
                                        Boundary.LOST -> { live = false; ack() }
                                        Boundary.PIPE -> {
                                            val next = object : TelefonRoehre by pipe {}
                                            pipes[channel] = next
                                            transport.set(work, TelefonTransportArt.WIFI to next)
                                            ack()
                                        }
                                        Boundary.SESSION -> {
                                            val next = PersonalNoteSession()
                                            sessions[channel] = next
                                            ack(notes = next)
                                        }
                                        Boundary.GENERATION -> { generation.setLong(work, epoch + 1); ack(current = epoch + 1) }
                                        Boundary.REPLACED_ACK -> { replace(true); ack() }
                                        Boundary.ALTERED -> {
                                            val policy = checkNotNull(queue.outboxPolicy(peerId, id))
                                            queue.removeKind(peerId, kind)
                                            val changed = JsonObject(entry.payload + ("expires_ms" to
                                                JsonPrimitive(entry.payload.long("expires_ms") - 1)))
                                            queue.queuePrepared(peerId, changed, policy)
                                            assertEquals(policy, queue.outboxPolicy(peerId, id))
                                            ack(status = "duplicate")
                                        }
                                        Boundary.RETRY -> {
                                            val obstacle = File(context.filesDir, "notizen.json.neu")
                                            assertTrue(obstacle.mkdir())
                                            try {
                                                assertTrue(runCatching { ack() }.exceptionOrNull() is java.io.IOException)
                                            } finally { assertTrue(obstacle.delete()) }
                                            assertNull(queue.outboxWireMessage(peerId, id))
                                            assertEquals(decision, documents.personalSyncPendingDecisions().single())
                                            TelefonWerk::class.java.getDeclaredMethod("replayPendingDeletionDecisions")
                                                .apply { isAccessible = true }.invoke(work)
                                            val next = queue.due(peerId, TelefonTransportArt.WIFI)
                                                .single { it.payload.string("kind") == kind }.messageId
                                            assertNotEquals(id, next)
                                            ack(next)
                                            pending(next)
                                            flushed = false
                                            due()
                                            assertTrue(flushed)
                                            ack()
                                            pending(next)
                                            ack(next)
                                            assertNull(queue.outboxWireMessage(peerId, next))
                                            assertTrue(documents.personalSyncPendingDecisions().isEmpty())
                                        }
                                        Boundary.EARLY -> pending()
                                        else -> {
                                            ack(status = if (step == Boundary.DUPLICATE) "duplicate" else "accepted")
                                            assertNull(queue.outboxWireMessage(peerId, id))
                                            assertTrue(documents.personalSyncPendingDecisions().isEmpty())
                                        }
                                    }
                                    if (step !in setOf(Boundary.CONTROL, Boundary.DUPLICATE, Boundary.RETRY)) pending()
                                }
                            } finally {
                                generation.setLong(work, epoch)
                                active.set(work, null)
                                sessions.clear()
                                pipes.clear()
                                other.close()
                                running.setBoolean(work, false)
                                transport.set(work, null)
                                channel.close()
                            }
                            if (step == Boundary.REVOKE) assertTrue(revoked)
                            val input = ByteArrayInputStream(bytes.toByteArray())
                            val ids = mutableListOf<String>()
                            while (input.available() > 0) {
                                val envelope = TelefonRahmen.lesen(input, TelefonParameter.VERSCHLUESSELT_RAHMEN_MAX)
                                val header = JsonObject(envelope.filterKeys { it != "ciphertext" })
                                val cipher = java.util.Base64.getDecoder().decode(envelope.string("ciphertext"))
                                val clear = TelefonKrypto.entschluesseln(ByteArray(32),
                                    TelefonKrypto.nonce(ByteArray(4), envelope.long("seq")), cipher, TelefonKanonisch.bytes(header))
                                val sent = TelefonKanonisch.json.parseToJsonElement(clear.decodeToString()).jsonObject
                                if (sent.string("kind") == kind) ids += sent.getValue("body").jsonObject.string("decision_id")
                            }
                            val count = when (step) {
                                Boundary.RETRY -> 2
                                Boundary.REVOKE, Boundary.WIRE, Boundary.ORPHAN, Boundary.OTHER_SEND,
                                Boundary.REVOKE_WRITER, Boundary.REVOKE_READY -> 0
                                else -> 1
                            }
                            assertEquals(List(count) { decision.decision_id }, ids)
                        }
                    }
                    return
                }
                if (repeats) {
                    fun fresh(targetRun: String, vararg items: JsonObject): JsonObject =
                        TelefonNachrichten.message("personal_sync.deletion_proposals", JsonObject(
                            frame.getValue("body").jsonObject + mapOf(
                                "run_id" to JsonPrimitive(targetRun),
                                "proposal_batch_id" to JsonPrimitive(UUID.randomUUID().toString()),
                                "proposals" to JsonArray(items.toList()))), 60_000)
                    val file = File(context.filesDir, "notizen.json")
                    fun unchanged(message: JsonObject, conflict: Boolean = false, duplicate: Boolean = false) {
                        val before = documents.bestand.value
                        val bytes = file.readBytes()
                        val reply = send(message)
                        val expected = if (conflict) "rejected" else if (duplicate) "duplicate" else "accepted"
                        assertEquals(reply.toString(), expected, reply.string("status"))
                        if (conflict) assertEquals("conflict", reply.string("error"))
                        assertSame(before, documents.bestand.value)
                        assertArrayEquals(bytes, file.readBytes())
                    }
                    val second = UUID.randomUUID().toString()
                    queue.rememberPersonalRun(peerId, JsonObject(request + ("run_id" to JsonPrimitive(second))), now + 60_000)
                    assertEquals("accepted", send(frame).string("status"))
                    val changed = JsonObject(proposal + ("label" to JsonPrimitive("Other label")))
                    val extra = JsonObject(proposal + mapOf("id" to JsonPrimitive("extra"),
                        "proposal_id" to JsonPrimitive("11111111-1111-4111-8111-111111111111")))
                    if (originChange != null) {
                        val reviewed = documents.bestand.value
                        val selected = reviewed.personalSync.pending_proposals
                        assertEquals(run, selected.single().run_id)
                        assertTrue(work.personalDeletionDecision(reviewed, peer.static_public, selected, "restore"))
                        val pending = documents.personalSyncPendingDecisions().single()
                        val proof = documents.bestand.value.personalSync.applied_decision_proofs.single()
                        assertEquals(selected.single(), proof.ordinary_offer)
                        assertEquals(pending.decision_id, proof.decision_id)
                        val replay = fresh(second, proposal)
                        unchanged(replay)
                        unchanged(replay, duplicate = true)
                        val acked = originChange == RestoreRun.ACKED
                        if (acked) {
                            documents.personalSyncDecisionAccepted(pending.decision_id)
                            assertEquals(listOf(proof), documents.bestand.value.personalSync.ordinary_restore_acks)
                        }
                        when (originChange) {
                            RestoreRun.EXPIRED, RestoreRun.ACKED -> {
                                queue.rememberPersonalRun(peerId, request, start - 1, now = start - 2)
                                assertTrue(queue.ordinaryRunExpired(peerId, run))
                            }
                            RestoreRun.MISSING, RestoreRun.INVALID -> {
                                val helper = field(TelefonQueue::class.java, "helper").get(queue)
                                    as android.database.sqlite.SQLiteOpenHelper
                                val db = helper.writableDatabase
                                val where = "peer_id=? AND run_id=?"
                                val args = arrayOf(peerId, run)
                                if (originChange == RestoreRun.MISSING) {
                                    assertEquals(1, db.delete("personal_run", where, args))
                                    assertNull(queue.ordinaryRun(peerId, run, true))
                                } else {
                                    // Change only the SQL deadline; the sealed envelope still has the old one.
                                    val values = android.content.ContentValues().apply { put("expires_ms", start + 59_999) }
                                    assertEquals(1, db.update("personal_run", values, where, args))
                                    assertTrue(runCatching { queue.ordinaryRun(peerId, run, true) }.isFailure)
                                }
                            }
                        }
                        assertTrue(selected.single().ordinary_until > System.currentTimeMillis())
                        assertNotNull(queue.ordinaryRun(peerId, second, true))
                        unchanged(replay, conflict = !acked, duplicate = true)
                        unchanged(fresh(second, proposal), conflict = !acked)
                        if (!acked) unchanged(fresh(second, extra, proposal), conflict = true)
                        unchanged(fresh(second, changed), conflict = true)
                        assertEquals(task, documents.bestand.value.aufgaben.single().id)
                        assertTrue(documents.bestand.value.personalSync.pending_proposals.isEmpty())
                        assertEquals(listOf(proof), documents.bestand.value.personalSync.applied_decision_proofs)
                        assertEquals(if (acked) emptyList() else listOf(pending), documents.personalSyncPendingDecisions())
                        return
                    }
                    for (target in listOf(run, second)) {
                        unchanged(fresh(target, proposal))
                        unchanged(fresh(target, changed), true)
                        unchanged(fresh(target, extra, changed), true)
                    }
                    assertEquals(run, documents.bestand.value.personalSync.pending_proposals.single().run_id)
                    // Shorten the authenticated run without sleeping or editing SQLite.
                    queue.rememberPersonalRun(peerId, request, start - 1, now = start - 2)
                    assertTrue(queue.ordinaryRunExpired(peerId, run))
                    unchanged(fresh(second, extra, changed), true)
                    assertEquals("accepted", send(fresh(second, proposal)).string("status"))
                    val reviewed = documents.bestand.value
                    val selected = reviewed.personalSync.pending_proposals
                    assertEquals(second, selected.single().run_id)
                    if (restored != null) {
                        assertTrue(work.personalDeletionDecision(reviewed, peer.static_public, selected, "restore"))
                        val pending = documents.personalSyncPendingDecisions().single()
                        assertEquals("restore", pending.decision)
                        val proof = documents.bestand.value.personalSync.applied_decision_proofs.single()
                        assertEquals(selected.single(), proof.ordinary_offer)
                        assertEquals(pending.decision_id, proof.decision_id)
                        if (restored) documents.personalSyncDecisionAccepted(pending.decision_id)
                        val third = UUID.randomUUID().toString()
                        queue.rememberPersonalRun(peerId, JsonObject(request + ("run_id" to JsonPrimitive(third))), now + 60_000)
                        for (target in listOf(second, third)) {
                            unchanged(fresh(target, proposal))
                            unchanged(fresh(target, changed), true)
                            unchanged(fresh(target, extra, changed), true)
                        }
                        assertEquals(task, documents.bestand.value.aufgaben.single().id)
                        assertEquals(listOf(proof), documents.bestand.value.personalSync.applied_decision_proofs)
                        assertEquals(if (restored) emptyList() else listOf(pending), documents.personalSyncPendingDecisions())
                        assertTrue(documents.bestand.value.personalSync.pending_proposals.isEmpty())
                        assertEquals("accepted", send(fresh(third, extra, proposal)).string("status"))
                        assertEquals("extra", documents.bestand.value.personalSync.pending_proposals.single().id)
                        return
                    }
                    work.personalDeletionDecision(reviewed, peer.static_public, selected, "delete")
                    val decision = documents.personalSyncPendingDecisions().single()
                    assertEquals(second, decision.run_id)
                    assertTrue(documents.bestand.value.aufgaben.isEmpty())
                    val third = UUID.randomUUID().toString()
                    queue.rememberPersonalRun(peerId, JsonObject(request + ("run_id" to JsonPrimitive(third))), now + 60_000)
                    for (target in listOf(second, third)) {
                        unchanged(fresh(target, proposal))
                        unchanged(fresh(target, extra, changed), true)
                    }
                    assertEquals(listOf(decision), documents.personalSyncPendingDecisions())
                    documents.personalSyncDecisionAccepted(decision.decision_id)
                    unchanged(fresh(third, proposal))
                    unchanged(fresh(third, extra, changed), true)
                    assertTrue(documents.personalSyncPendingDecisions().isEmpty())
                    assertEquals("accepted", send(fresh(third, extra, proposal)).string("status"))
                    assertEquals("extra", documents.bestand.value.personalSync.pending_proposals.single().id)
                    assertEquals(decision.decision_id, documents.bestand.value.personalSync.applied_decision_proofs.single().decision_id)
                    documents.personalSyncRevokeDeletions(peerId)
                    documents.setzeAufgabe(Aufgabe(task, "Recreated locally"))
                    val later = JsonObject(proposal + ("deleted_ms" to JsonPrimitive(now + 1)))
                    assertEquals("accepted", send(fresh(third, later)).string("status"))
                    assertEquals(now + 1, documents.bestand.value.personalSync.pending_proposals.single().deleted_ms)
                    assertEquals(task, documents.bestand.value.aufgaben.single().id)
                    assertTrue(documents.personalSyncPendingDecisions().isEmpty())
                    return
                }
                val counts = buildJsonObject { put("notes", 0); put("tasks", 0); put("notebooks", 0) }
                val report = TelefonNachrichten.message("personal_sync.report", buildJsonObject {
                    put("format", 1); put("run_id", run); put("trigger", "manual"); put("state", "complete")
                    put("transport", "wifi"); put("sent", counts); put("received", counts)
                    put("conflicts", 0); put("attachments_omitted", 0); put("oversized_skipped", 0)
                    put("started_ms", now); put("finished_ms", now); put("error", "none")
                    put("deletions", buildJsonObject {
                        put("pending", 1); put("deleted", 0); put("restored", 0); put("conflicts", 0); put("blocked", 0)
                        put("trash", JsonObject(counts + ("attachments" to JsonPrimitive(0))))
                    })
                }, 60_000)
                val frames = if (reportFirst) listOf(report, frame) else listOf(frame, report)
                for (incoming in frames) {
                    val receipt = send(incoming)
                    assertEquals(receipt.toString(), "accepted", receipt.string("status"))
                    assertEquals("unconfirmed task removed on ${incoming.string("kind")}", listOf(task),
                        documents.bestand.value.aufgaben.map { it.id })
                    assertTrue(documents.personalSyncPendingDecisions().isEmpty())
                }
                assertTrue(queue.personalRunMarked(peerId, run, "reported"))
                assertEquals(proposalId, documents.bestand.value.personalSync.pending_proposals.single().proposal_id)
                for (incoming in frames) assertEquals("duplicate", send(incoming).string("status"))
                assertEquals(listOf(task), documents.bestand.value.aufgaben.map { it.id })
                assertTrue(documents.personalSyncPendingDecisions().isEmpty())
                val reviewed = documents.bestand.value
                val selected = reviewed.personalSync.pending_proposals
                val changedProposal = JsonObject(proposal + ("id" to JsonPrimitive("other-task")))
                val altered = JsonObject(frame + ("body" to JsonObject(frame.getValue("body").jsonObject +
                    ("proposals" to JsonArray(listOf(changedProposal))))))
                val rejected = send(altered)
                assertEquals("rejected", rejected.string("status"))
                assertEquals("conflict", rejected.string("error"))
                assertEquals("duplicate", send(frame).string("status"))
                assertSame(reviewed, documents.bestand.value)
                work.personalDeletionDecision(reviewed.copy(), peer.static_public, selected, "delete")
                work.personalDeletionDecision(reviewed, TelefonKrypto.b64(ByteArray(32) { 24 }), selected, "delete")
                work.personalDeletionDecision(reviewed, peer.static_public, listOf(selected.single().copy(label = "changed")), "delete")
                assertSame(reviewed, documents.bestand.value)
                assertTrue(documents.personalSyncPendingDecisions().isEmpty())
                if (shared) {
                    work.changeSharedSetting(peerId, peer.static_public, "skip_deletions", JsonPrimitive(true))
                    val revoked = documents.bestand.value
                    assertEquals(reviewed.copy(personalSync = reviewed.personalSync.copy(pending_proposals = emptyList())), revoked)
                    assertFalse(work.personalDeletionDecision(reviewed, peer.static_public, selected, "delete"))
                    assertSame(revoked, documents.bestand.value)
                    val settings = work.changeSharedSetting(peerId, peer.static_public, "skip_deletions", JsonPrimitive(false))
                    session.sharedSent = settings
                    session.sharedReceived = settings
                    assertFalse(work.personalDeletionDecision(reviewed, peer.static_public, selected, "delete"))
                    assertEquals("rejected", send(frame).string("status"))
                    assertSame(revoked, documents.bestand.value)
                    val fresh = UUID.randomUUID().toString()
                    queue.rememberPersonalRun(peerId, JsonObject(request + ("run_id" to JsonPrimitive(fresh))), now + 60_000)
                    val renewed = TelefonNachrichten.message(frame.string("kind"), JsonObject(frame.getValue("body").jsonObject +
                        mapOf("run_id" to JsonPrimitive(fresh), "proposal_batch_id" to JsonPrimitive(UUID.randomUUID().toString()))), 60_000)
                    assertEquals("accepted", send(renewed).string("status"))
                    val latest = documents.bestand.value
                    val offers = latest.personalSync.pending_proposals
                    assertNotEquals(selected.single().ordinary_origin, offers.single().ordinary_origin)
                    assertFalse(work.personalDeletionDecision(latest, peer.static_public, selected, "delete"))
                    assertTrue(work.personalDeletionDecision(latest, peer.static_public, offers, "delete"))
                } else {
                    assertTrue(work.personalDeletionDecision(reviewed, peer.static_public, selected, "delete"))
                }
                assertTrue(documents.bestand.value.aufgaben.isEmpty())
                assertTrue(documents.bestand.value.personalSync.pending_proposals.isEmpty())
                assertEquals(proposalId, documents.personalSyncPendingDecisions().single().proposal_id)
                return
            }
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
