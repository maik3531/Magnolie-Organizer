package io.gitlab.maik3531.magnolienotes.daten

import kotlin.math.floor

internal fun PersonalDeletionProposal.reviewedFor(book: Bestand, peerId: String, decision: String): Boolean {
    val pending = book.personalSync.pending_proposals
    if (source_device != peerId || pending.singleOrNull { it.proposal_id == proposal_id } != this) return false
    if (decision == "restore") return true
    return hasReviewTarget(book)
}

internal fun PersonalDeletionProposal.hasReviewTarget(book: Bestand): Boolean {
    val pending = book.personalSync.pending_proposals
    // Removing a parent must not implicitly settle a pending child, even in a group.
    return when (kind) {
        "note" -> {
            val local = PersonalSync.noteLocalId(book, id)
            book.notizen.singleOrNull { PersonalSync.noteWireId(book.personalSync, it.id) == id }
                ?.let { it.id == local && PersonalSync.ownNote(it) } == true &&
                pending.none { it.kind == "attachment" && PersonalSync.noteLocalId(book, it.parent_id) == local }
        }
        "attachment" -> {
            val parent = PersonalSync.noteLocalId(book, parent_id)
            val note = book.notizen.singleOrNull { PersonalSync.noteWireId(book.personalSync, it.id) == parent_id }
                ?: return false
            val local = PersonalSync.attachmentLocalId(book, parent_id, id)
            note.id == parent && PersonalSync.ownNote(note) &&
                note.anhaenge.singleOrNull { PersonalSync.attachmentId(book.personalSync, parent_id, it.id) == id }?.id == local
        }
        "task" -> book.aufgaben.singleOrNull { it.id == id }?.let(PersonalSync::ownTask) == true
        "notebook" -> {
            val local = PersonalSync.noteLocalId(book, id, "notebook")
            book.notizbuecher.singleOrNull { PersonalSync.noteWireId(book.personalSync, it.id, "notebook") == id }?.id == local &&
                book.notizen.none { it.notizbuchId == local }
        }
        else -> false
    }
}

enum class PersonalDeletionPrompt { NORMAL, REMEMBERED, CONFLICT, BLOCKED }

/** Run-scoped, deliberately volatile deletion consent. */
class PersonalDeletionDecisions {
    private var rememberedRun = ""
    private var rememberedDecision = ""

    fun remember(runId: String, decision: String) {
        require(runId.isNotBlank() && decision in setOf("delete", "restore"))
        rememberedRun = runId
        rememberedDecision = decision
    }

    fun resolveRun(runId: String) {
        if (rememberedRun == runId) {
            rememberedRun = ""
            rememberedDecision = ""
        }
    }

    fun remembered(runId: String): String? =
        rememberedDecision.takeIf { rememberedRun == runId && it.isNotBlank() }

    fun prompt(input: Bestand, proposal: PersonalDeletionProposal): PersonalDeletionPrompt {
        if (proposal.kind == "notebook" && input.notizen.any {
                it.notizbuchId == PersonalSync.noteLocalId(input, proposal.id, "notebook") })
            return PersonalDeletionPrompt.BLOCKED
        val key = if (proposal.kind == "attachment")
            "attachment\u0000${proposal.parent_id}\u0000${proposal.id}" else "${proposal.kind}\u0000${proposal.id}"
        val meta = input.personalSync.entities[key]
        val unchanged = meta != null && !meta.conflict && meta.state == "live" && meta.hash == proposal.prior_hash &&
            PersonalSync.matchesReviewTarget(input, proposal) &&
            runCatching { PersonalSync.compare(meta.clock, proposal.clock) == "dominated" }.getOrDefault(false)
        if (!unchanged) return PersonalDeletionPrompt.CONFLICT
        return if (remembered(proposal.run_id) != null) PersonalDeletionPrompt.REMEMBERED
        else PersonalDeletionPrompt.NORMAL
    }

    fun threshold(syncedLive: Int): Int = minOf(10, maxOf(1, floor(syncedLive * 0.1).toInt()))

    fun needsMassConfirmation(count: Int, syncedLive: Int): Boolean = count > threshold(syncedLive)

    fun typeCounts(proposals: List<PersonalDeletionProposal>): Map<String, Int> =
        listOf("note", "notebook", "task", "attachment").associateWith { kind ->
            proposals.count { it.kind == kind }
        }
}
