package io.gitlab.maik3531.magnolienotes.daten

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class PersonalDeletionDecisionsTest {
    private fun freshId() = java.util.UUID.randomUUID().toString()

    private fun restored(): Pair<Bestand, PersonalDeletionProposal> {
        val peer = freshId()
        val (snapshot, records) = PersonalSync.reconcile(Bestand(aufgaben = listOf(Aufgabe("t", "Local"))), setOf("tasks"))
        val task = records.single()
        val offer = PersonalDeletionProposal(freshId(), freshId(), "task", task.id,
            clock = (task.clock + PersonalSyncClock(peer, 1)).sortedBy { it.actor_id },
            prior_hash = task.hash, deleted_ms = 1, source_device = peer,
            ordinary_origin = "${freshId()}:${freshId()}:${freshId()}", ordinary_until = Long.MAX_VALUE)
        val staged = PersonalSync.stageProposals(PersonalSync.acknowledge(snapshot, peer), offer.run_id, peer, listOf(offer))
        val (book, result) = PersonalSync.decideDeletion(staged, peer, offer.proposal_id, freshId(), "restore")
        assertEquals("applied", result)
        return book to offer
    }

    private fun repeatOffer(book: Bestand, offer: PersonalDeletionProposal) =
        PersonalSync.stageOrdinaryProposals(book, offer.run_id, offer.source_device, listOf(offer)) {
            error("a decided offer cannot replace an open review")
        }

    @Test fun `missing stopped and revoked rows cannot stand in for a positive restore ACK`() {
        val (book, offer) = restored()
        val state = book.personalSync
        val row = state.pending_decisions.single()
        assertTrue(repeatOffer(book, offer)?.first === book)
        for (status in listOf("expired", "terminal:conflict")) {
            val stopped = state.copy(pending_decisions = listOf(row.copy(state = status)))
            assertTrue(PersonalSync.decisionAccepted(stopped, row.decision_id) === stopped)
            assertEquals(null, repeatOffer(book.copy(personalSync = stopped), offer))
        }
        val accepted = PersonalSync.decisionAccepted(state, row.decision_id)
        val json = kotlinx.serialization.json.Json
        val saved = json.encodeToString(PersonalSyncState.serializer(), accepted)
        val reopened = book.copy(personalSync = json.decodeFromString(PersonalSyncState.serializer(), saved))
        assertTrue(repeatOffer(reopened, offer)?.first === reopened)
        for (revoked in listOf(state.copy(pending_decisions = emptyList()),
                PersonalSync.revokeDeletionConsent(state, offer.source_device),
                PersonalSync.revokeDeletionConsent(accepted, offer.source_device, setOf("task")))) {
            val after = book.copy(personalSync = revoked)
            assertEquals(null, repeatOffer(after, offer))
            val fresh = offer.copy(run_id = freshId(), ordinary_origin = "${freshId()}:${freshId()}:${freshId()}")
            assertEquals(listOf(fresh), repeatOffer(after, fresh)?.first?.personalSync?.pending_proposals)
        }
    }

    @Test fun `ordinary restore requires one complete proof and the unchanged local target`() {
        val (book, offer) = restored()
        val state = book.personalSync
        val proof = state.applied_decision_proofs.single()
        val row = state.pending_decisions.single()
        val accepted = PersonalSync.decisionAccepted(state, row.decision_id)
        val next = offer.copy(run_id = freshId(), ordinary_origin = offer.ordinary_origin.substringBeforeLast(':') + ":" + freshId())
        val task = book.aufgaben.single()
        for (bad in listOf(state.copy(pending_decisions = listOf(row.copy(decision_id = freshId()))),
                state.copy(applied_decision_proofs = listOf(proof.copy(ordinary_offer = offer.copy(ordinary_until = 1)))),
                accepted.copy(ordinary_restore_acks = listOf(proof, proof)),
                accepted.copy(applied_decision_proofs = listOf(proof.copy(decision_id = freshId()))),
                accepted.copy(pending_decisions = listOf(row)))) {
            assertEquals(null, repeatOffer(book.copy(personalSync = bad), next))
        }
        for (current in listOf(state, accepted)) {
            val live = book.copy(personalSync = current)
            assertTrue(repeatOffer(live, next)?.first === live)
            assertEquals(null, repeatOffer(live, next.copy(id = "different")))
            assertEquals(null, repeatOffer(live, next.copy(source_device = freshId())))
            assertEquals(null, repeatOffer(live.copy(personalSync = current.copy(peer_device_id = freshId())), next))
            assertEquals(null, repeatOffer(live, next.copy(run_id = offer.run_id)))
            assertEquals(null, repeatOffer(live.copy(aufgaben = listOf(task, task)), next))
            assertEquals(null, repeatOffer(live.copy(aufgaben = listOf(Aufgabe("t", "Changed"))), next))
            assertEquals(null, repeatOffer(live.copy(personalSync = current.copy(
                applied_decision_proofs = listOf(proof, proof.copy(decision_id = freshId())))), next))
        }
    }

    private val clock = listOf(PersonalSyncClock("11111111-1111-4111-8111-111111111111", 2))
    private val oldClock = listOf(PersonalSyncClock("11111111-1111-4111-8111-111111111111", 1))
    private val hash = PersonalSync.reconcile(Bestand(notizen = listOf(Notiz("n"))), setOf("notes"))
        .second.single().hash
    private val proposal = PersonalDeletionProposal("run-a", "proposal", "note", "n", clock = clock,
        prior_hash = hash, deleted_ms = 1)

    private fun state(meta: PersonalSyncEntity = PersonalSyncEntity(oldClock, hash, state = "live")) =
        Bestand(notizen = listOf(Notiz("n")), personalSync = PersonalSyncState(
            entities = mapOf("note\u0000n" to meta), pending_proposals = listOf(proposal)))

    @Test fun `review binds the entire proposal and rejects ambiguous or foreign ids`() {
        val item = proposal.copy(source_device = "peer")
        val book = state().copy(personalSync = PersonalSyncState(pending_proposals = listOf(item)))
        assertTrue(item.reviewedFor(book, "peer", "delete"))
        assertFalse(item.reviewedFor(book, "other", "restore"))
        assertFalse(item.copy(run_id = "other").reviewedFor(book, "peer", "delete"))
        assertFalse(item.copy(clock = oldClock).reviewedFor(book, "peer", "delete_changed"))
        val ambiguous = book.copy(personalSync = book.personalSync.copy(pending_proposals = listOf(item, proposal)))
        assertFalse(item.reviewedFor(ambiguous, "peer", "delete"))
    }

    @Test fun `changed deletion does not authorize a foreign task or an ambiguous note alias`() {
        val item = proposal.copy(source_device = "peer", kind = "task")
        val task = Aufgabe(item.id, "Local")
        val book = Bestand(aufgaben = listOf(task), personalSync = PersonalSyncState(pending_proposals = listOf(item)))
        assertTrue(item.reviewedFor(book, "peer", "delete_changed"))
        assertFalse(item.reviewedFor(book.copy(aufgaben = listOf(task.copy(fremdId = "foreign"))), "peer", "delete_changed"))
        val note = proposal.copy(source_device = "peer")
        val aliases = Bestand(notizen = listOf(Notiz("n"), Notiz("other")),
            personalSync = PersonalSyncState(note_ids = mapOf("other" to note.id), pending_proposals = listOf(note)))
        assertFalse(note.reviewedFor(aliases, "peer", "delete_changed"))
    }

    @Test fun `pending child blocks parent and missing attachment cannot be force deleted`() {
        val parent = proposal.copy(source_device = "peer")
        val child = parent.copy(proposal_id = "child", kind = "attachment", parent_id = parent.id, id = "a")
        val book = state().copy(personalSync = PersonalSyncState(pending_proposals = listOf(parent, child)))
        assertFalse(parent.reviewedFor(book, "peer", "delete"))
        assertFalse(child.reviewedFor(book, "peer", "delete_changed"))
        assertTrue(parent.reviewedFor(book, "peer", "restore"))
    }

    @Test fun `remember applies only to unchanged proposals in the same run`() {
        val decisions = PersonalDeletionDecisions()
        decisions.remember("run-a", "delete")
        assertEquals(PersonalDeletionPrompt.REMEMBERED, decisions.prompt(state(), proposal))
        assertEquals(PersonalDeletionPrompt.NORMAL, decisions.prompt(state(), proposal.copy(run_id = "run-b")))
        decisions.resolveRun("run-a")
        assertEquals(PersonalDeletionPrompt.NORMAL, decisions.prompt(state(), proposal))
    }

    @Test fun `ordinary note deletion needs a complete unambiguous wire projection`() {
        val file = Anhang("z", "image.png", daten = "data:image/png;base64,iVBORw0KGgo=")
        val aliases = PersonalSyncState(attachment_aliases = mapOf("n\u0000z" to "a"))
        fun check(format: Int, files: List<Anhang>, safe: Boolean, duplicateNote: Boolean = false) {
            val note = Notiz("n", anhaenge = files)
            val (book, records) = PersonalSync.reconcile(Bestand(notizen = listOf(note), personalSync = aliases),
                setOf("notes"), format)
            val wire = records.single { it.kind == "note" }
            val item = proposal.copy(id = wire.id, prior_hash = wire.hash,
                clock = wire.clock.map { it.copy(counter = it.counter + 1) })
            val reviewed = if (duplicateNote) book.copy(notizen = listOf(note, note)) else book
            val decisions = PersonalDeletionDecisions()
            assertEquals(if (safe) PersonalDeletionPrompt.NORMAL else PersonalDeletionPrompt.CONFLICT,
                decisions.prompt(reviewed, item))
            decisions.remember(item.run_id, "delete")
            assertEquals(if (safe) PersonalDeletionPrompt.REMEMBERED else PersonalDeletionPrompt.CONFLICT,
                decisions.prompt(reviewed, item))
        }
        check(1, listOf(file), false)
        check(2, listOf(file), true)
        check(2, listOf(file, file.copy(id = "b", daten = "")), false)
        check(2, listOf(file, file.copy(id = "a")), false)
        check(2, listOf(file), false, duplicateNote = true)
        val many = List(65) { file.copy(id = "file-$it") }
        check(2, many.take(64), true)
        check(2, many, false)
    }

    @Test fun `hash and vector conflicts bypass remembered consent`() {
        val decisions = PersonalDeletionDecisions().apply { remember("run-a", "delete") }
        assertEquals(PersonalDeletionPrompt.CONFLICT, decisions.prompt(state(
            PersonalSyncEntity(oldClock, hash, conflict = true)), proposal))
        assertEquals(PersonalDeletionPrompt.CONFLICT, decisions.prompt(state(
            PersonalSyncEntity(oldClock, "b".repeat(64), state = "live")), proposal))
        assertEquals(PersonalDeletionPrompt.CONFLICT, decisions.prompt(state(
            PersonalSyncEntity(clock, "a".repeat(64), state = "live")), proposal))
    }

    @Test fun `mass threshold and nonempty notebook are guarded`() {
        val decisions = PersonalDeletionDecisions()
        assertFalse(decisions.needsMassConfirmation(1, 5))
        assertTrue(decisions.needsMassConfirmation(2, 5))
        assertTrue(decisions.needsMassConfirmation(11, 500))
        val notebook = proposal.copy(kind = "notebook", id = "book")
        val input = Bestand(notizen = listOf(Notiz("n", notizbuchId = "book")))
        assertEquals(PersonalDeletionPrompt.BLOCKED, decisions.prompt(input, notebook))
    }
}
