package io.gitlab.maik3531.magnolienotes.daten

import kotlinx.serialization.Serializable
import kotlinx.serialization.EncodeDefault
import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonNull
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.longOrNull
import java.security.MessageDigest
import java.util.UUID
import kotlinx.serialization.json.buildJsonObject

@Serializable
data class PersonalSyncClock(val actor_id: String, val counter: Long)

@Serializable
data class PersonalSyncEntity(
    val clock: List<PersonalSyncClock> = emptyList(),
    val hash: String = "",
    val modified_ms: Long = 0,
    val conflict: Boolean = false,
    val state: String = "live",
    val peer_device_id: String = "",
    val acknowledged_by_peer: Boolean = false,
    val prior_hash: String = "",
    val deleted_ms: Long = 0,
    val label: String = "",
    val parent_id: String = "",
    val proposal_id: String = "",
    val status: String = "live",
    @OptIn(ExperimentalSerializationApi::class)
    @EncodeDefault(EncodeDefault.Mode.NEVER)
    val ordinary_origin: String = ""
)

@Serializable
data class PersonalSyncState(
    val format: Int = 1,
    val actor_id: String = "",
    val counter: Long = 0,
    val entities: Map<String, PersonalSyncEntity> = emptyMap(),
    val applied_batches: List<String> = emptyList(),
    val last_reports: List<String> = emptyList(),
    val peer_device_id: String = "",
    val restoration_requests: List<String> = emptyList(),
    val pending_proposals: List<PersonalDeletionProposal> = emptyList(),
    val applied_decisions: List<String> = emptyList(),
    val applied_decision_proofs: List<AppliedPersonalDecision> = emptyList(),
    val pending_decisions: List<PendingPersonalDecision> = emptyList(),
    val note_ids: Map<String, String> = emptyMap(),
    val note_aliases: Map<String, String> = emptyMap(),
    val notebook_ids: Map<String, String> = emptyMap(),
    val notebook_aliases: Map<String, String> = emptyMap(),
    val attachment_aliases: Map<String, String> = emptyMap(),
    // Local positive receipts only. Losing a pending row is not an ACK.
    @OptIn(ExperimentalSerializationApi::class)
    @EncodeDefault(EncodeDefault.Mode.NEVER)
    val ordinary_restore_acks: List<AppliedPersonalDecision> = emptyList()
)

@Serializable
data class AppliedPersonalDecision(
    val proposal_id: String,
    val decision: String,
    val expected_clock: List<PersonalSyncClock>,
    val decision_id: String = "",
    @OptIn(ExperimentalSerializationApi::class)
    @EncodeDefault(EncodeDefault.Mode.NEVER)
    val ordinary_offer: PersonalDeletionProposal? = null
)

@Serializable
data class PendingPersonalDecision(
    val peer_device_id: String,
    val run_id: String,
    val decision_id: String,
    val proposal_id: String,
    val decision: String,
    val expected_clock: List<PersonalSyncClock>,
    val state: String = "pending",
    val kind: String = "",
    @OptIn(ExperimentalSerializationApi::class)
    @EncodeDefault(EncodeDefault.Mode.NEVER)
    val ordinary_origin: String = ""
)

@Serializable
data class PersonalDeletionProposal(
    val run_id: String,
    val proposal_id: String,
    val kind: String,
    val id: String,
    val parent_id: String = "",
    val clock: List<PersonalSyncClock>,
    val prior_hash: String,
    val deleted_ms: Long,
    val label: String = "",
    val source_device: String = "",
    @OptIn(ExperimentalSerializationApi::class)
    @EncodeDefault(EncodeDefault.Mode.NEVER)
    val ordinary_origin: String = "",
    @OptIn(ExperimentalSerializationApi::class)
    @EncodeDefault(EncodeDefault.Mode.NEVER)
    val ordinary_until: Long = 0
) {
    /** A renewed run may carry the identical offer only within the same
     * pairing and module grant. Reusing the run ID requires the original nonce. */
    internal fun sameOrdinaryOffer(next: PersonalDeletionProposal): Boolean {
        if (ordinary_origin.isNotEmpty() && (ordinary_until <= 0 ||
                ordinary_origin.split(':').let { parts -> parts.size != 3 || parts.any {
                    runCatching { UUID.fromString(it).toString() }.getOrNull() != it
                } })) return false
        if (ordinary_origin.substringBeforeLast(':') != next.ordinary_origin.substringBeforeLast(':') ||
            run_id == next.run_id && ordinary_origin != next.ordinary_origin) return false
        return copy(run_id = next.run_id, ordinary_origin = next.ordinary_origin, ordinary_until = next.ordinary_until) == next
    }
}

data class PersonalSyncRecord(
    val kind: String,
    val id: String,
    val clock: List<PersonalSyncClock>,
    val hash: String,
    val modifiedMs: Long,
    val value: JsonObject
)

data class PersonalSyncSnapshot(
    val records: List<PersonalSyncRecord>,
    val attachments: Map<String, PersonalSync.AttachmentSnapshot>
)

/** Wire identities selected before content/attachment materialization. */
data class PersonalContentSelection(val notes: Set<String>, val tasks: Set<String>)

data class PersonalSyncResult(
    val bestand: Bestand,
    val conflicts: Int = 0,
    val received: Int = 0,
    val attachmentsOmitted: Int = 0
)

/** Personal data only. This file deliberately has no phone or tree dependencies. */
object PersonalSync {
    internal fun revokeDeletionConsent(state: PersonalSyncState, peerId: String?, kinds: Set<String>? = null): PersonalSyncState {
        if (peerId.isNullOrBlank()) return state
        val removed = state.pending_proposals.filter { it.source_device == peerId && (kinds == null || it.kind in kinds) }
            .mapTo(mutableSetOf()) { it.proposal_id }
        state.entities.forEach { (key, value) ->
            if (value.peer_device_id == peerId && (kinds == null || key.substringBefore('\u0000') in kinds) && value.proposal_id.isNotEmpty())
                removed += value.proposal_id
        }
        return state.copy(
            ordinary_restore_acks = state.ordinary_restore_acks.filterNot {
                it.ordinary_offer?.let { offer -> offer.source_device == peerId && (kinds == null || offer.kind in kinds) } == true
            },
            pending_proposals = state.pending_proposals.filterNot { it.source_device == peerId && (kinds == null || it.kind in kinds) },
            pending_decisions = state.pending_decisions.filterNot { it.peer_device_id == peerId && (kinds == null || it.kind in kinds || it.proposal_id in removed) })
    }

    private val uuid4 = Regex("[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}")

    private fun validNoteId(id: String) = id.isNotEmpty() && id == id.trim() && '\u0000' !in id && id.toByteArray(Charsets.UTF_8).size <= 160

    fun noteId(state: PersonalSyncState, value: String, kind: String = "note"): String {
        val aliases = if (kind == "notebook") state.notebook_aliases else state.note_aliases
        var id = value
        val seen = mutableSetOf<String>()
        while (id in aliases) {
            val next = aliases.getValue(id)
            require(seen.add(id) && validNoteId(next) && compareUtf8(next, id) < 0) { "Invalid note identity mapping" }
            id = next
        }
        return id
    }

    fun noteWireId(state: PersonalSyncState, localId: String, kind: String = "note"): String {
        val mapped = (if (kind == "notebook") state.notebook_ids else state.note_ids)[localId]
        require(mapped == null || validNoteId(mapped)) { "Invalid note identity mapping" }
        return noteId(state, mapped ?: localId, kind)
    }

    fun noteLocalId(input: Bestand, wireId: String, kind: String = "note"): String {
        val canonical = noteId(input.personalSync, wireId, kind)
        val local = if (kind == "notebook") input.notizbuecher.firstOrNull {
            noteWireId(input.personalSync, it.id, kind) == canonical }?.id
        else input.notizen.firstOrNull { noteWireId(input.personalSync, it.id) == canonical }?.id
        val mappings = if (kind == "notebook") input.personalSync.notebook_ids else input.personalSync.note_ids
        return local ?: mappings.keys.firstOrNull { noteWireId(input.personalSync, it, kind) == canonical } ?: canonical
    }

    fun attachmentId(state: PersonalSyncState, parent: String, value: String): String {
        var id = value
        val canonicalParent = noteId(state, parent)
        val seen = mutableSetOf<String>()
        while (true) {
            val targets = state.attachment_aliases.filterKeys { key ->
                val parts = key.split('\u0000')
                parts.size == 2 && parts[1] == id && noteId(state, parts[0]) == canonicalParent
            }.values
            if (targets.isEmpty()) return id
            require(seen.add(id) && targets.all { validNoteId(it) && compareUtf8(it, id) < 0 })
            id = targets.minWithOrNull(::compareUtf8)!!
        }
    }

    fun attachmentLocalId(input: Bestand, parent: String, id: String): String {
        val canonical = attachmentId(input.personalSync, parent, id)
        val localParent = noteLocalId(input, parent)
        val note = input.notizen.firstOrNull { it.id == localParent }
        return note?.anhaenge?.firstOrNull { attachmentId(input.personalSync, parent, it.id) == canonical }?.id
            ?: input.papierkorb.lastOrNull { it.art == "attachment" &&
                noteWireId(input.personalSync, it.parent_id) == noteId(input.personalSync, parent) &&
                it.anhang?.let { a -> attachmentId(input.personalSync, parent, a.id) == canonical } == true }?.anhang?.id ?: canonical
    }

    private fun wireAttachment(state: PersonalSyncState, parent: String, attachment: Anhang): AttachmentSnapshot? {
        val snapshot = attachmentDescriptor(attachment) ?: return null
        return snapshot.copy(descriptor = JsonObject(snapshot.descriptor +
            ("attachment_id" to JsonPrimitive(attachmentId(state, parent, attachment.id)))))
    }

    private fun noteContent(value: JsonObject, state: PersonalSyncState? = null, ignoreAttachmentIds: Boolean = false, parent: String = ""): JsonObject {
        val content = value.filterKeys { it !in setOf("created_ms", "modified_ms") }.toMutableMap()
        if (state != null && parent.isNotEmpty() && content["attachments"] is JsonArray) content["attachments"] = JsonArray(
            (content["attachments"] as JsonArray).map { item -> val descriptor = item as JsonObject
                JsonObject(descriptor + ("attachment_id" to JsonPrimitive(attachmentId(state, parent, descriptor.text("attachment_id"))))) })
        if (ignoreAttachmentIds && content["attachments"] is JsonArray) content["attachments"] = JsonArray(
            (content["attachments"] as JsonArray).map { JsonObject((it as JsonObject).filterKeys { key -> key != "attachment_id" }) }
                .sortedBy { canonical(it).toString(Charsets.UTF_8) })
        if (content["attachments"] is JsonArray) content["attachments"] = JsonArray(
            (content["attachments"] as JsonArray).sortedBy { canonical(it).toString(Charsets.UTF_8) })
        if (state != null && "notebook_id" in content)
            content["notebook_id"] = JsonPrimitive(noteId(state, value.text("notebook_id"), "notebook"))
        if ("text" in content && "html" in content) {
            val text = value.text("text").replace("\r\n", "\n").replace("\r", "\n")
            val escaped = text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            if (value.text("html") in setOf("", escaped, escaped.replace("\n", "<br>"),
                    "<p>$escaped</p>", "<div>$escaped</div>", "<span>$escaped</span>")) {
                content["text"] = JsonPrimitive(text); content["html"] = JsonPrimitive("")
            }
        }
        val title = (value["title"] as? JsonPrimitive)?.content
        if (title != null && (content["html"] as? JsonPrimitive)?.content == "" &&
            (value["attachments"] as? JsonArray).orEmpty().isEmpty()) {
            content["text"] = JsonPrimitive(NotizVorlagen.vergleichsText(title, (value["text"] as? JsonPrimitive)?.content.orEmpty()))
        }
        return JsonObject(content)
    }

    fun canonical(value: kotlinx.serialization.json.JsonElement): ByteArray {
        val encoded = Charsets.UTF_8.newEncoder().onMalformedInput(java.nio.charset.CodingErrorAction.REPORT)
            .encode(java.nio.CharBuffer.wrap(canonicalText(value)))
        return ByteArray(encoded.remaining()).also { encoded.get(it) }
    }

    private fun canonicalText(value: kotlinx.serialization.json.JsonElement): String = when (value) {
        is JsonObject -> value.keys.sortedWith { a, b -> compareUtf8(a, b) }.joinToString(",", "{", "}") {
            canonicalText(JsonPrimitive(it)) + ":" + canonicalText(value.getValue(it))
        }
        is JsonArray -> value.joinToString(",", "[", "]", transform = ::canonicalText)
        is JsonPrimitive -> if (value.isString) {
            Charsets.UTF_8.newEncoder().onMalformedInput(java.nio.charset.CodingErrorAction.REPORT)
                .encode(java.nio.CharBuffer.wrap(value.content))
            value.toString()
        } else if (value == JsonNull || value.booleanOrNull != null) value.toString()
        else {
            require(Regex("-?(0|[1-9][0-9]*)").matches(value.content))
            (value.longOrNull ?: error("Invalid canonical integer")).toString()
        }
    }

    fun hash(value: JsonObject): String = MessageDigest.getInstance("SHA-256")
        .digest(canonical(value)).joinToString("") { "%02x".format(it) }

    fun recordsHash(records: List<PersonalSyncRecord>): String {
        val sorted = records.sortedWith { a, b -> compareUtf8(a.kind, b.kind).takeIf { it != 0 } ?: compareUtf8(a.id, b.id) }
        require(sorted == records && records.distinctBy { it.kind to it.id }.size == records.size)
        val wire = JsonArray(records.map { record -> buildJsonObject {
            put("kind", JsonPrimitive(record.kind)); put("id", JsonPrimitive(record.id)); put("state", JsonPrimitive("live"))
            put("clock", JsonArray(record.clock.map { buildJsonObject { put("actor_id", JsonPrimitive(it.actor_id)); put("counter", JsonPrimitive(it.counter)) } }))
            put("hash", JsonPrimitive(record.hash)); put("modified_ms", JsonPrimitive(record.modifiedMs)); put("value", record.value)
        } })
        return MessageDigest.getInstance("SHA-256").digest(canonical(wire)).joinToString("") { "%02x".format(it) }
    }

    data class AttachmentSnapshot(val descriptor: JsonObject, val bytes: ByteArray)

    fun attachmentDescriptor(value: Anhang): AttachmentSnapshot? {
        val content = AnhangPruefung.dataUrl(value.daten) ?: return null
        val id = value.id
        if (id.isEmpty() || id != id.trim() || id.toByteArray().size > 160 || '\u0000' in id) return null
        val name = value.name
        if (name.isEmpty() || name.toByteArray().size > 720 || name.any {
                it.code < 32 || it.code == 127 || it == '/' || it == '\\' }) return null
        val digest = MessageDigest.getInstance("SHA-256").digest(content.bytes).joinToString("") { "%02x".format(it) }
        return AttachmentSnapshot(buildJsonObject {
            put("attachment_id", JsonPrimitive(id)); put("name", JsonPrimitive(name))
            put("kind", JsonPrimitive(AnhangPruefung.arten.getValue(content.mime))); put("mime", JsonPrimitive(content.mime))
            put("size", JsonPrimitive(content.bytes.size)); put("sha256", JsonPrimitive(digest))
        }, content.bytes)
    }

    fun compare(left: List<PersonalSyncClock>, right: List<PersonalSyncClock>): String {
        validateClock(left); validateClock(right)
        val a = left.associate { it.actor_id to it.counter }
        val b = right.associate { it.actor_id to it.counter }
        val keys = a.keys + b.keys
        val greater = keys.any { (a[it] ?: 0) > (b[it] ?: 0) }
        val smaller = keys.any { (a[it] ?: 0) < (b[it] ?: 0) }
        return when { greater && smaller -> "concurrent"; greater -> "dominates"; smaller -> "dominated"; else -> "equal" }
    }

    fun merge(left: List<PersonalSyncClock>, right: List<PersonalSyncClock>): List<PersonalSyncClock> {
        validateClock(left); validateClock(right)
        return (left + right).groupBy { it.actor_id }.mapValues { it.value.maxOf(PersonalSyncClock::counter) }
            .entries.sortedWith { a, b -> compareUtf8(a.key, b.key) }
            .map { PersonalSyncClock(it.key, it.value) }.also { require(it.size <= 16) }
    }

    fun conflictId(kind: String, id: String, loserHash: String): String {
        val bytes = MessageDigest.getInstance("SHA-256")
            .digest("$kind\u0000$id\u0000$loserHash".toByteArray()).copyOf(16)
        bytes[6] = ((bytes[6].toInt() and 0x0f) or 0x40).toByte()
        bytes[8] = ((bytes[8].toInt() and 0x3f) or 0x80).toByte()
        return UUID(bytes.toLong(0), bytes.toLong(8)).toString()
    }

    fun proposalId(peerId: String, kind: String, id: String, parentId: String,
                   clock: List<PersonalSyncClock>, priorHash: String): String {
        require(uuid4.matches(peerId) && kind in setOf("note", "task", "notebook", "attachment"))
        require(id.isNotEmpty() && id == id.trim() && id.toByteArray().size <= 160 && '\u0000' !in id)
        require(parentId == parentId.trim() && parentId.toByteArray().size <= 160 && '\u0000' !in parentId)
        validateClock(clock)
        val material = JsonArray(listOf(JsonPrimitive(peerId), JsonPrimitive(kind), JsonPrimitive(id),
            JsonPrimitive(parentId), JsonArray(clock.map { buildJsonObject {
                put("actor_id", JsonPrimitive(it.actor_id)); put("counter", JsonPrimitive(it.counter))
            } }), JsonPrimitive(priorHash)))
        val bytes = MessageDigest.getInstance("SHA-256").digest("personal-deletion-v1\u0000".toByteArray() + canonical(material)).copyOf(16)
        bytes[6] = ((bytes[6].toInt() and 0x0f) or 0x40).toByte(); bytes[8] = ((bytes[8].toInt() and 0x3f) or 0x80).toByte()
        return UUID(bytes.toLong(0), bytes.toLong(8)).toString()
    }

    fun acknowledge(input: Bestand, peerId: String): Bestand {
        require(uuid4.matches(peerId))
        val samePeer = input.personalSync.peer_device_id == peerId
        val entities = input.personalSync.entities.mapValues { (_, value) ->
            if (value.state == "live") value.copy(peer_device_id = peerId, acknowledged_by_peer = true) else value
        }
        return input.copy(personalSync = input.personalSync.copy(peer_device_id = peerId,
            entities = entities, restoration_requests = if (samePeer) input.personalSync.restoration_requests else emptyList()))
    }

    fun proposals(input: Bestand, peerId: String): List<PersonalDeletionProposal> =
        input.personalSync.entities.mapNotNull { (key, meta) ->
            if (meta.state != "deleted" || meta.peer_device_id != peerId || meta.status == "resolved" ||
                meta.proposal_id.isBlank()) return@mapNotNull null
            val parts = key.split('\u0000')
            PersonalDeletionProposal("", meta.proposal_id, parts[0], parts.last(),
                if (parts[0] == "attachment") parts.getOrElse(1) { "" } else "", meta.clock,
                meta.prior_hash, meta.deleted_ms, meta.label)
        }.sortedWith { a, b -> compareUtf8(a.proposal_id, b.proposal_id) }

    private fun AppliedPersonalDecision.restorePending(): PendingPersonalDecision? {
        val original = ordinary_offer ?: return null
        if (decision != "restore" || !uuid4.matches(decision_id) || proposal_id != original.proposal_id ||
            expected_clock != original.clock || original.ordinary_origin.isEmpty() ||
            !original.sameOrdinaryOffer(original)) return null
        return PendingPersonalDecision(original.source_device, original.run_id, decision_id, proposal_id,
            decision, expected_clock, kind = original.kind, ordinary_origin = original.ordinary_origin)
    }

    internal fun decisionAccepted(state: PersonalSyncState, decisionId: String): PersonalSyncState {
        val rows = state.pending_decisions.filter { it.decision_id == decisionId }
        if (rows.isEmpty()) return state
        val remaining = state.pending_decisions.filterNot { it.decision_id == decisionId }
        if (rows.none { it.decision == "restore" && it.ordinary_origin.isNotEmpty() })
            return state.copy(pending_decisions = remaining)
        val row = rows.singleOrNull() ?: return state
        val proof = state.applied_decision_proofs.singleOrNull { it.decision_id == decisionId } ?: return state
        if (proof.restorePending() != row || (proof.ordinary_offer?.ordinary_until ?: 0L) <= System.currentTimeMillis() ||
            state.ordinary_restore_acks.any { it.decision_id == decisionId }) return state
        return state.copy(pending_decisions = remaining, ordinary_restore_acks = state.ordinary_restore_acks + proof)
    }

    /** Ordinary receipt only. null rejects the entire frame; the count excludes decisions. */
    internal fun stageOrdinaryProposals(input: Bestand, runId: String, source: String,
        proposals: List<PersonalDeletionProposal>, expired: (String) -> Boolean): Pair<Bestand, Int>? {
        val state = input.personalSync
        val pending = state.pending_proposals.associateBy { it.proposal_id }.toMutableMap()
        if (pending.size != state.pending_proposals.size) return null
        var reviews = 0
        val seen = mutableSetOf<String>()
        for (raw in proposals) {
            val id = raw.proposal_id
            if (!seen.add(id)) return null
            val offer = raw.copy(run_id = runId, source_device = source)
            val old = pending[id]
            if (old != null && !old.sameOrdinaryOffer(offer)) return null

            val decisions = state.pending_decisions.filter { it.proposal_id == id }
            val key = if (offer.kind == "attachment") "attachment\u0000${offer.parent_id}\u0000${offer.id}"
                else "${offer.kind}\u0000${offer.id}"
            val matches = state.entities.entries.filter { (_, meta) ->
                meta.state == "deleted" && meta.status == "resolved" && meta.peer_device_id == source && meta.proposal_id == id
            }
            if (matches.size > 1) return null
            val retained = matches.singleOrNull()
            if (retained != null && retained.key != key) return null
            if (offer.ordinary_origin.isNotEmpty()) {
                // A fresh run may change its nonce, never the pairing/module generation.
                // A reused proposal ID in another generation is not this review.
                fun relevant(proof: AppliedPersonalDecision): Boolean {
                    val original = proof.ordinary_offer ?: return false
                    return (proof.proposal_id == id || original.proposal_id == id) &&
                        original.ordinary_origin.substringBeforeLast(':') == offer.ordinary_origin.substringBeforeLast(':')
                }
                val proofs = state.applied_decision_proofs.filter(::relevant)
                val acks = state.ordinary_restore_acks.filter(::relevant)
                if (proofs.any { it.decision == "restore" } || acks.isNotEmpty()) {
                    val proof = proofs.singleOrNull() ?: return null
                    val expected = proof.restorePending() ?: return null
                    val original = proof.ordinary_offer ?: return null
                    val now = System.currentTimeMillis()
                    if (old != null || retained != null || raw != offer || !original.sameOrdinaryOffer(offer) ||
                        !offer.sameOrdinaryOffer(original) || offer.ordinary_until <= now ||
                        runId == original.run_id && offer.ordinary_until > original.ordinary_until ||
                        state.applied_decision_proofs.count { it.decision_id == proof.decision_id } != 1 ||
                        "$id:restore" !in state.applied_decisions) return null
                    val pendingById = state.pending_decisions.filter { it.decision_id == proof.decision_id }
                    val acceptedById = state.ordinary_restore_acks.filter { it.decision_id == proof.decision_id }
                    if (acks.isEmpty()) {
                        if (acceptedById.isNotEmpty() || decisions.singleOrNull() != expected ||
                            pendingById.singleOrNull() != expected || original.ordinary_until <= now) return null
                    } else if (acks.singleOrNull() != proof || acceptedById.singleOrNull() != proof ||
                        decisions.isNotEmpty() || pendingById.isNotEmpty()) return null
                    val target = state.entities[key] ?: return null
                    if (state.peer_device_id.isNotEmpty() && state.peer_device_id != source ||
                        target.peer_device_id.isNotEmpty() && target.peer_device_id != source ||
                        !offer.hasReviewTarget(input) ||
                        PersonalDeletionDecisions().prompt(input, offer) != PersonalDeletionPrompt.NORMAL) return null
                    continue
                }
            }
            // Local writers can recreate content before metadata is reconciled.
            val tombstone = retained?.value?.takeUnless { decisions.isEmpty() && targetPresent(input, offer) }
            // A delete proof alone cannot establish that the target is still absent.
            if (decisions.isNotEmpty() || tombstone != null) {
                if (old != null || decisions.size > 1) return null
                val sent = decisions.singleOrNull()
                if (sent != null && (sent.peer_device_id != source || sent.kind != offer.kind ||
                        sent.ordinary_origin.substringBeforeLast(':') != offer.ordinary_origin.substringBeforeLast(':') ||
                        sent.expected_clock != offer.clock || sent.decision != "delete")) return null
                // Deletes also need their resolved tombstone.
                if (tombstone == null || tombstone.clock != offer.clock || tombstone.prior_hash != offer.prior_hash ||
                    tombstone.parent_id != offer.parent_id || tombstone.deleted_ms != offer.deleted_ms ||
                    tombstone.label != offer.label || state.applied_decision_proofs.singleOrNull {
                        it.proposal_id == id && it.expected_clock == offer.clock && it.decision == "delete" &&
                            (if (offer.ordinary_origin.isEmpty()) it.ordinary_offer == null
                             else it.ordinary_offer?.let { original ->
                                 original.sameOrdinaryOffer(offer) && original.ordinary_origin == tombstone.ordinary_origin &&
                                     (sent == null || sent.run_id == original.run_id &&
                                         sent.ordinary_origin == original.ordinary_origin)
                             } == true) &&
                            (sent == null || it.decision_id == sent.decision_id)
                    } == null) return null
                continue
            }
            if (old == null || old.run_id != runId && expired(old.run_id)) pending[id] = offer
            reviews++
        }
        if (pending.size == state.pending_proposals.size && state.pending_proposals.all { pending[it.proposal_id] == it })
            return input to reviews
        return input.copy(personalSync = state.copy(pending_proposals =
            pending.values.sortedWith { a, b -> compareUtf8(a.proposal_id, b.proposal_id) })) to reviews
    }

    private fun targetPresent(input: Bestand, offer: PersonalDeletionProposal): Boolean = when (offer.kind) {
        "task" -> input.aufgaben.any { it.id == offer.id }
        "note" -> noteLocalId(input, offer.id).let { id -> input.notizen.any { it.id == id } }
        "notebook" -> noteLocalId(input, offer.id, "notebook").let { id -> input.notizbuecher.any { it.id == id } }
        "attachment" -> {
            val parent = noteLocalId(input, offer.parent_id)
            val id = attachmentLocalId(input, offer.parent_id, offer.id)
            input.notizen.firstOrNull { it.id == parent }?.anhaenge?.any { it.id == id } == true
        }
        else -> false
    }

    fun stageProposals(input: Bestand, runId: String, source: String,
                       proposals: List<PersonalDeletionProposal>): Bestand =
        requireNotNull(stageOrdinaryProposals(input, runId, source, proposals) { false }).first

    internal fun stageScopedProposals(input: Bestand, runId: String, source: String,
                       proposals: List<PersonalDeletionProposal>): Bestand {
        val existing = input.personalSync.pending_proposals.associateBy { it.proposal_id }.toMutableMap()
        proposals.forEach { existing.putIfAbsent(it.proposal_id, it.copy(run_id = runId, source_device = source)) }
        return input.copy(personalSync = input.personalSync.copy(
            pending_proposals = existing.values.sortedWith { a, b -> compareUtf8(a.proposal_id, b.proposal_id) }))
    }

    /** Existing GUI deletion/restore engine, prepared without writing a document.
     * A native caller can validate a complete scoped result before its one save. */
    internal fun decideDeletion(input: Bestand, peerId: String, proposalId: String, decisionId: String,
        decision: String, allowChanged: Boolean = false): Pair<Bestand, String> {
        require(decision in setOf("delete", "restore"))
        input.personalSync.applied_decision_proofs.filter { it.decision_id == decisionId }.takeIf { it.isNotEmpty() }?.let { previous ->
            return input to if (previous.size == 1 && previous.single().proposal_id == proposalId && previous.single().decision == decision) "applied" else "conflict"
        }
        val proposal = input.personalSync.pending_proposals.firstOrNull { it.proposal_id == proposalId } ?: return input to "missing"
        if (proposal.source_device != peerId) return input to "conflict"
        if (proposal.kind in setOf("note", "notebook") && noteId(input.personalSync, proposal.id, proposal.kind) != proposal.id ||
            proposal.kind == "attachment" && (noteId(input.personalSync, proposal.parent_id) != proposal.parent_id ||
                attachmentId(input.personalSync, proposal.parent_id, proposal.id) != proposal.id)) return input to "conflict"
        val reconciled = reconcile(input, setOf(if (proposal.kind == "task") "tasks" else "notes"), input.personalSync.format).first
        val key = if (proposal.kind == "attachment") "attachment\u0000${proposal.parent_id}\u0000${proposal.id}" else "${proposal.kind}\u0000${proposal.id}"
        val meta = reconciled.personalSync.entities[key]
        if (decision == "delete" && !allowChanged && (meta == null || meta.hash != proposal.prior_hash || meta.state != "live" ||
            !matchesCurrent(reconciled, proposal) || runCatching { compare(meta.clock, proposal.clock) != "dominated" }.getOrDefault(true)))
            return reconciled to "conflict"
        var next = reconciled
        if (decision == "delete") next = when (proposal.kind) {
            "note" -> PapierkorbLogik.loescheNotiz(next, noteLocalId(next, proposal.id), proposal.deleted_ms)
            "task" -> PapierkorbLogik.loescheAufgabe(next, proposal.id, proposal.deleted_ms)
            "attachment" -> PapierkorbLogik.loescheAnhang(next, noteLocalId(next, proposal.parent_id), attachmentLocalId(next, proposal.parent_id, proposal.id), proposal.deleted_ms)
            "notebook" -> PapierkorbLogik.loescheNotizbuch(next, noteLocalId(next, proposal.id, "notebook"), proposal.deleted_ms) ?: return reconciled to "blocked"
            else -> return reconciled to "missing"
        }
        if (decision == "restore" && meta?.state == "deleted") {
            val trash = next.papierkorb.lastOrNull { item -> item.art == proposal.kind && when (item.art) {
                "note" -> item.notiz?.id == noteLocalId(next, proposal.id)
                "task" -> item.aufgabe?.id == proposal.id
                "notebook" -> item.notizbuch?.id == noteLocalId(next, proposal.id, "notebook")
                "attachment" -> item.anhang?.id == attachmentLocalId(next, proposal.parent_id, proposal.id) && item.parent_id == noteLocalId(next, proposal.parent_id)
                else -> false } } ?: return reconciled to "restore_unavailable"
            next = PapierkorbLogik.wiederherstellen(next, trash.id) ?: return reconciled to "restore_unavailable"
        }
        // Trash restore may have issued fresh live metadata and a new causal clock.
        val resolved = if (decision == "delete") PersonalSyncEntity(clock = proposal.clock, state = "deleted", peer_device_id = proposal.source_device,
            prior_hash = proposal.prior_hash, deleted_ms = proposal.deleted_ms, label = proposal.label, parent_id = proposal.parent_id,
            proposal_id = proposal.proposal_id, status = "resolved", ordinary_origin = proposal.ordinary_origin)
            else next.personalSync.entities[key]
        next = next.copy(personalSync = next.personalSync.copy(
            entities = if (resolved == null) next.personalSync.entities else next.personalSync.entities + (key to resolved),
            pending_proposals = next.personalSync.pending_proposals.filterNot { it.proposal_id == proposalId },
            applied_decisions = next.personalSync.applied_decisions + "$proposalId:$decision",
            applied_decision_proofs = next.personalSync.applied_decision_proofs + AppliedPersonalDecision(proposalId, decision,
                proposal.clock, decisionId, proposal.takeIf { it.ordinary_origin.isNotEmpty() }),
            pending_decisions = (next.personalSync.pending_decisions + PendingPersonalDecision(peerId, proposal.run_id, decisionId,
                proposal.proposal_id, decision, proposal.clock, kind = proposal.kind,
                ordinary_origin = proposal.ordinary_origin)).distinctBy { it.decision_id }.takeLast(500)))
        return next to "applied"
    }

    /** Prepare the whole native actor review; a rejected later item discards
     * every earlier preview mutation instead of leaving a partial document. */
    internal fun prepareActorDeletion(input: Bestand, peerId: String, runId: String,
        proposals: List<PersonalDeletionProposal>, choices: List<AppliedPersonalDecision>,
        incomingDecisions: List<AppliedPersonalDecision>): Pair<Bestand, String> {
        if (!uuid4.matches(peerId) || !uuid4.matches(runId) || proposals.size > 256 || choices.size + incomingDecisions.size > 256 ||
            proposals.any { it.kind !in setOf("note", "task", "attachment") } ||
            proposals.map { it.proposal_id }.distinct().size != proposals.size ||
            choices.map { it.proposal_id }.distinct().size != choices.size ||
            choices.map { it.decision_id }.distinct().size != choices.size ||
            proposals.map { it.proposal_id }.toSet() != choices.map { it.proposal_id }.toSet() ||
            incomingDecisions.map { it.proposal_id }.distinct().size != incomingDecisions.size ||
            choices.any { it.decision_id.isBlank() || it.decision !in setOf("delete", "restore") } ||
            incomingDecisions.any { it.decision_id.isBlank() || it.decision !in setOf("delete", "restore") } ||
            incomingDecisions.any { incoming -> choices.any { it.proposal_id == incoming.proposal_id || it.decision_id == incoming.decision_id } }) return input to "conflict"
        val byId = proposals.associateBy { it.proposal_id }
        if (choices.any { it.expected_clock != byId.getValue(it.proposal_id).clock }) return input to "conflict"
        for (proposal in proposals) {
            val previous = input.personalSync.pending_proposals.firstOrNull { it.proposal_id == proposal.proposal_id } ?: continue
            if (previous.source_device != peerId || previous.copy(run_id = runId) != proposal.copy(run_id = runId, source_device = peerId))
                return input to "conflict"
        }
        val base = input.copy(personalSync = input.personalSync.copy(pending_proposals =
            input.personalSync.pending_proposals.filterNot { it.proposal_id in byId }))
        var prepared = stageScopedProposals(base, runId, peerId, proposals)
        for (choice in choices) {
            val result = decideDeletion(prepared, peerId, choice.proposal_id, choice.decision_id, choice.decision)
            if (result.second != "applied") return input to result.second
            prepared = result.first
        }
        for (decisions in incomingDecisions.groupBy { it.decision_id }.values) {
            val result = applyDeletionDecisions(prepared, decisions)
            if (result.second != "applied") return input to result.second
            prepared = result.first
        }
        return prepared to "applied"
    }

    internal fun applyDeletionDecisions(input: Bestand,
        decisions: List<AppliedPersonalDecision>): Pair<Bestand, String> {
        val decisionIds = decisions.map { it.decision_id }.filter { it.isNotEmpty() }.distinct()
        if (decisionIds.size > 1) return input to "conflict"
        if (decisionIds.size == 1) {
            val previous = input.personalSync.applied_decision_proofs.filter { it.decision_id == decisionIds.single() }
            if (previous.isNotEmpty()) return if (previous == decisions) input to "applied" else input to "conflict"
        }
        var next = input
        for (decision in decisions) {
            val proof = next.personalSync.applied_decision_proofs.firstOrNull {
                it.proposal_id == decision.proposal_id
            }
            if (proof != null) {
                if (proof.decision != decision.decision || proof.expected_clock != decision.expected_clock)
                    return input to "conflict"
                if (decision.decision_id.isNotEmpty()) next = next.copy(personalSync = next.personalSync.copy(
                    applied_decision_proofs = next.personalSync.applied_decision_proofs + decision))
                continue
            }
            if (next.personalSync.applied_decisions.any { it.substringBefore(':') == decision.proposal_id })
                return input to "conflict"
            val found = next.personalSync.entities.entries.firstOrNull {
                it.value.proposal_id == decision.proposal_id
            } ?: return input to "conflict"
            if (found.value.clock != decision.expected_clock) return input to "conflict"
            if (decision.decision == "restore") {
                val entityId = found.key.substringAfterLast('\u0000')
                val trash = next.papierkorb.lastOrNull { item -> item.art == found.key.substringBefore('\u0000') && when (item.art) {
                    "note" -> item.notiz?.id == noteLocalId(next, entityId)
                    "task" -> item.aufgabe?.id == entityId
                    "notebook" -> item.notizbuch?.id == noteLocalId(next, entityId, "notebook")
                    "attachment" -> item.anhang?.id == attachmentLocalId(next, found.value.parent_id, entityId) && item.parent_id == noteLocalId(next, found.value.parent_id)
                    else -> false
                } } ?: return input to "restore_unavailable"
                next = PapierkorbLogik.wiederherstellen(next, trash.id)
                    ?: return input to "restore_unavailable"
            } else {
                if (decision.decision != "delete") return input to "conflict"
                next = next.copy(personalSync = next.personalSync.copy(entities =
                    next.personalSync.entities + (found.key to found.value.copy(status = "resolved"))))
            }
            next = next.copy(personalSync = next.personalSync.copy(
                applied_decisions = (next.personalSync.applied_decisions +
                    "${decision.proposal_id}:${decision.decision}"),
                applied_decision_proofs = next.personalSync.applied_decision_proofs + decision))
        }
        return next to "applied"
    }

    private fun ByteArray.toLong(offset: Int): Long {
        var result = 0L
        repeat(8) { result = (result shl 8) or (this[offset + it].toLong() and 255) }
        return result
    }

    private fun validateClock(clock: List<PersonalSyncClock>) {
        require(clock.size in 1..16)
        require(clock == clock.sortedWith { a, b -> compareUtf8(a.actor_id, b.actor_id) })
        require(clock.distinctBy { it.actor_id }.size == clock.size)
        require(clock.all { uuid4.matches(it.actor_id) && it.counter in 1..9_007_199_254_740_991L })
    }

    fun reconcile(input: Bestand, modules: Set<String>, format: Int = 1,
                  peerId: String = input.personalSync.peer_device_id,
                  nowMs: Long = System.currentTimeMillis(), selection: PersonalContentSelection? = null,
                  independentRemovals: Boolean = false): Pair<Bestand, List<PersonalSyncRecord>> {
        require(format in setOf(1, 2, 3, EintragsUrsprung.FORMAT))
        var state = input.personalSync
        val actor = state.actor_id.takeIf(uuid4::matches) ?: UUID.randomUUID().toString()
        var counter = state.counter.coerceAtLeast(0)
        val entities = state.entities.toMutableMap()
        val projected = projections(input, modules, format, selection)
        val projectedAttachments = if (format >= 2 && "notes" in modules) input.notizen
            .filter { ownNote(it) && (selection == null || noteWireId(state, it.id) in selection.notes) }
            .flatMap { note -> note.anhaenge.mapNotNull { attachment ->
                wireAttachment(state, noteWireId(state, note.id), attachment)?.let { snapshot ->
                    "attachment\u0000${noteWireId(state, note.id)}\u0000${snapshot.descriptor.text("attachment_id")}" to Triple(note, attachment, snapshot)
                }
            } }.toMap() else emptyMap()
        if (peerId.isNotEmpty() && peerId != state.peer_device_id) {
            // A replacement phone receives an additive baseline. Old tombstones remain archived but cannot target it.
            state = state.copy(peer_device_id = peerId, restoration_requests = emptyList())
            entities.replaceAll { _, value -> value.copy(acknowledged_by_peer = false) }
        }
        val eligibleKinds = buildSet { if ("notes" in modules) addAll(listOf("note", "notebook")); if ("tasks" in modules) add("task") }
        val present = buildSet {
            input.notizen.forEach { note ->
                add("note\u0000${noteWireId(state, note.id)}")
                note.anhaenge.forEach { add("attachment\u0000${noteWireId(state, note.id)}\u0000${attachmentId(state, noteWireId(state, note.id), it.id)}") }
            }
            input.aufgaben.forEach { add("task\u0000${it.id}") }
            input.notizbuecher.forEach { add("notebook\u0000${noteWireId(state, it.id, "notebook")}") }
        }
        for ((key, old) in entities.toMap()) {
            val kind = key.substringBefore('\u0000')
            val attachmentGone = kind == "attachment" && format >= 2 && "notes" in modules && key !in projectedAttachments
            val parentGone = kind == "attachment" && key.split('\u0000').getOrElse(1) { "" }.let { parent ->
                "note\u0000$parent" !in projected
            }
            if ((kind in eligibleKinds && key !in projected || attachmentGone) && key !in present && !parentGone &&
                old.state == "live" && old.acknowledged_by_peer && old.peer_device_id == peerId && !independentRemovals) {
                counter++
                val clock = mergeOptional(old.clock, PersonalSyncClock(actor, counter))
                val parts = key.split('\u0000'); val id = parts.last()
                val parent = if (kind == "attachment") parts.getOrElse(1) { "" } else ""
                entities[key] = old.copy(clock = clock, state = "deleted", prior_hash = old.hash,
                    deleted_ms = nowMs, proposal_id = proposalId(peerId, kind, id, parent, clock, old.hash),
                    status = "local_pending", hash = "", acknowledged_by_peer = false)
            }
        }
        for ((key, triple) in projectedAttachments) {
            val descriptor = triple.third.descriptor
            val digest = hash(descriptor)
            val old = entities[key]
            if (old?.state == "deleted") continue
            if (old == null || old.hash != digest) {
                counter++
                entities[key] = PersonalSyncEntity(mergeOptional(old?.clock.orEmpty(),
                    PersonalSyncClock(actor, counter)), digest, triple.first.geaendert,
                    label = triple.second.name, parent_id = noteWireId(state, triple.first.id))
            }
        }
        for ((key, value) in projected) {
            val digest = hash(value)
            val old = entities[key]
            if (old?.state == "deleted") continue
            if (old != null && old.hash != digest && projectionOnlyChange(old.hash, value, key.substringBefore('\u0000'), format)) {
                entities[key] = old.copy(hash = digest)
            } else if (old == null || old.hash != digest) {
                counter++
                val clock = mergeOptional(old?.clock.orEmpty(), PersonalSyncClock(actor, counter))
                val label = when (key.substringBefore('\u0000')) {
                    "notebook" -> value.text("name")
                    else -> value.text("title")
                }.take(120)
                entities[key] = PersonalSyncEntity(clock, digest, value.longValue("modified_ms"), label = label)
            }
        }
        state = state.copy(format = format, actor_id = actor, counter = counter, entities = entities)
        val records = projected.mapNotNull { (key, value) ->
            val meta = entities[key]?.takeIf { it.state == "live" } ?: return@mapNotNull null
            val split = key.split('\u0000', limit = 2)
            PersonalSyncRecord(split[0], split[1], meta.clock, meta.hash, meta.modified_ms, value)
        }.sortedWith { a, b -> compareUtf8(a.kind, b.kind).takeIf { it != 0 } ?: compareUtf8(a.id, b.id) }
        return input.copy(personalSync = state) to records
    }

    private fun mergeOptional(clock: List<PersonalSyncClock>, item: PersonalSyncClock): List<PersonalSyncClock> =
        (clock + item).groupBy { it.actor_id }.mapValues { it.value.maxOf(PersonalSyncClock::counter) }
            .entries.sortedWith { a, b -> compareUtf8(a.key, b.key) }.map { PersonalSyncClock(it.key, it.value) }

    private fun projectionOnlyChange(previousHash: String, value: JsonObject, kind: String, format: Int): Boolean {
        if (kind !in setOf("note", "task")) return false
        val candidates = mutableListOf<JsonObject>()
        if (format == EintragsUrsprung.FORMAT) {
            val legacy = JsonObject(value - "origin_app"); candidates += legacy
            if (kind == "note" && (legacy["attachments"] as? JsonArray)?.isEmpty() == true)
                candidates += JsonObject(legacy - "attachments")
        } else if (format in 1..3) {
            val modern = if (kind == "note" && format == 1) JsonObject(value + ("attachments" to JsonArray(emptyList()))) else value
            for (origin in listOf("", "notes", "organizer")) candidates += JsonObject(modern + ("origin_app" to JsonPrimitive(origin)))
        }
        return candidates.any { hash(it) == previousHash }
    }

    fun livePersonalContent(input: Bestand): PersonalContentSelection = PersonalContentSelection(
        input.notizen.filter(::ownNote).mapTo(mutableSetOf()) { noteWireId(input.personalSync, it.id) },
        input.aufgaben.filter(::ownTask).mapTo(mutableSetOf()) { it.id })

    internal fun ownTask(task: Aufgabe) = task.vonZweig.isBlank() && task.fremdId.isBlank() && task.delegiertAn.isBlank() && task.herkunft.isBlank()

    /** Local validation projection only; never accepted-batch/peer/blob fallback. */
    internal fun historicalRestoreSourceHash(input: Bestand, source: PapierkorbEintrag, canonicalId: String): String? {
        val probe = when (source.art) {
            "note" -> source.notiz?.let { input.copy(notizen = input.notizen + it) }
            "task" -> source.aufgabe?.let { input.copy(aufgaben = input.aufgaben + it) }
            else -> null
        } ?: return null
        val value = projections(probe, setOf(if (source.art == "task") "tasks" else "notes"), input.personalSync.format)[source.art + "\u0000" + canonicalId]
            ?: return null
        return hash(value)
    }

    private fun projections(input: Bestand, modules: Set<String>, format: Int, selection: PersonalContentSelection? = null): Map<String, JsonObject> {
        val result = linkedMapOf<String, JsonObject>()
        if ("notes" in modules) {
            val notes = input.notizen.filter { ownNote(it) && (selection == null || noteWireId(input.personalSync, it.id) in selection.notes) }
            val books = notes.mapTo(mutableSetOf()) { it.notizbuchId }
            input.notizbuecher.filter { selection == null || it.id in books }
                .forEach { result["notebook\u0000${noteWireId(input.personalSync, it.id, "notebook")}"] = notebookValue(it) }
            notes.forEach { result["note\u0000${noteWireId(input.personalSync, it.id)}"] = noteValue(it, format, input.personalSync) }
        }
        if ("tasks" in modules) AufgabenHierarchie.normalisieren(input.aufgaben.filter(::ownTask))
            .filter { selection == null || it.id in selection.tasks }.forEach {
            result["task\u0000${it.id}"] = taskValue(it, format)
        }
        return result
    }

    fun ownNote(note: Notiz) = note.baumQuelle.isBlank() || note.persoenlichVerknuepft

    /** Pure operation inside a real sync transaction; never run during profile load or preview. */
    internal fun compactNotes(input: Bestand): Bestand {
        if (input.personalSync.pending_decisions.isNotEmpty()) return input
        var state = input.personalSync
        val replacements = mutableMapOf<String, Notiz>()
        val removed = mutableSetOf<String>()
        val groups = input.notizen.filter { note -> validNoteId(note.id) &&
            (noteValue(note, 2)["attachments"] as? JsonArray).orEmpty().size == note.anhaenge.size
        }.groupBy { noteContent(noteValue(it, 2, state), state, true) }
        for (group in groups.values) {
            if (group.size < 2 || group.map { it.id }.distinct().size != group.size ||
                group.map { it.einfuhrSchluessel }.filter { it.isNotBlank() }.distinct().size > 1) continue
            if (group.any { attachmentPairs(noteValue(group.first(), 2, state), noteValue(it, 2, state)) == null }) continue
            val wires = group.mapTo(mutableSetOf()) { noteWireId(state, it.id) }
            if (wires.any { !validNoteId(it) } || input.notizen.any { it !in group && noteWireId(state, it.id) in wires }) continue
            fun affected(key: String): Boolean {
                val parts = key.split('\u0000')
                return parts.size >= 2 && parts[0] in setOf("note", "attachment") && noteId(state, parts[1]) in wires
            }
            val metadata = state.entities.filterKeys(::affected)
            val attachmentIds = group.flatMap { note -> note.anhaenge.map { attachmentId(state, noteWireId(state, note.id), it.id) } }.toSet()
            if (metadata.any { (key, meta) -> meta.state == "deleted" || meta.conflict ||
                    key.startsWith("attachment\u0000") && key.substringAfterLast('\u0000') !in attachmentIds } ||
                state.restoration_requests.any(::affected) || state.pending_proposals.any {
                    affected(it.kind + "\u0000" + (if (it.kind == "attachment") it.parent_id + "\u0000" else "") + it.id)
                }) continue
            val keeper = group.first()
            val canonical = wires.minWithOrNull(::compareUtf8)!!
            val nextMeta = linkedMapOf<String, PersonalSyncEntity>()
            var safe = true
            for ((key, meta) in metadata) {
                val parts = key.split('\u0000')
                val target = parts[0] + "\u0000" + canonical +
                    (if (parts[0] == "attachment") "\u0000" + parts[2] else "")
                val old = nextMeta[target]
                val clock = runCatching {
                    if (old == null) { validateClock(meta.clock); meta.clock } else merge(old.clock, meta.clock)
                }.getOrNull()
                if (clock == null || old != null && parts[0] == "attachment" && old.hash != meta.hash) { safe = false; break }
                nextMeta[target] = (old ?: meta).copy(clock = clock, acknowledged_by_peer = false,
                    parent_id = if (parts[0] == "attachment") canonical else meta.parent_id)
            }
            if (!safe) continue
            val shared = group.filter { it.baumFreigabe != null }
            val sources = linkedMapOf<Pair<String, String>, NotizQuelle>()
            for (note in shared) {
                val share = note.baumFreigabe!!
                val known = share.quellen + share.partner.filter { partner ->
                    share.quellen.none { it.partner == partner }
                }.map { NotizQuelle(it, share.id, note.baumVersion, note.baumQuelle) }
                for (source in known) {
                    val key = source.partner to source.id
                    val previous = sources[key]
                    val current = previous == null || source.version > previous.version ||
                        source.version == previous.version && source.quelle > previous.quelle
                    val baseline = if (source.stand == note.baumInhaltVersion && (previous == null || previous.stand >= 0))
                        keeper.baumInhaltVersion else -1L
                    sources[key] = (if (current) source else previous!!).copy(stand = baseline)
                }
            }
            val partners = shared.flatMap { it.baumFreigabe!!.partner }.distinct()
            val share = shared.firstOrNull()?.baumFreigabe?.copy(partner = partners, quellen = sources.values.toList(),
                anhangPartner = partners.filter { partner -> shared.filter { partner in it.baumFreigabe!!.partner }
                    .all { partner in it.baumFreigabe!!.anhangPartner } })
            replacements[keeper.id] = keeper.copy(baumFreigabe = share,
                angelegt = group.map { it.angelegt }.filter { it > 0 }.minOrNull() ?: keeper.angelegt,
                baumVersion = group.maxOf { it.baumVersion }, baumGeaendert = group.maxOf { it.baumGeaendert },
                baumQuelle = keeper.baumQuelle.ifBlank { shared.firstOrNull()?.baumQuelle.orEmpty() },
                persoenlichVerknuepft = group.any(::ownNote),
                einfuhrSchluessel = keeper.einfuhrSchluessel.ifBlank { group.firstOrNull { it.einfuhrSchluessel.isNotBlank() }?.einfuhrSchluessel.orEmpty() })
            state = state.copy(note_ids = state.note_ids + group.associate { it.id to canonical },
                note_aliases = state.note_aliases + wires.filter { it != canonical }.associateWith { canonical },
                entities = (state.entities - metadata.keys) + nextMeta)
            for (other in group.drop(1)) state = bindAttachments(state, canonical,
                noteValue(keeper, 2, state), noteValue(other, 2, state))
            removed += group.drop(1).map { it.id }
        }
        return if (removed.isEmpty()) input else input.copy(personalSync = state,
            notizen = input.notizen.filterNot { it.id in removed }.map { replacements[it.id] ?: it })
    }

    private fun bindNotebooks(input: Bestand, records: List<PersonalSyncRecord>): Bestand {
        var state = input.personalSync
        if (state.pending_decisions.isNotEmpty()) return input
        for (record in records.filter { it.kind == "notebook" }) {
            val id = noteId(state, record.id, "notebook")
            if (!validNoteId(id) || "notebook\u0000$id" in state.entities) continue
            val candidates = input.notizbuecher.filter { it.name == record.value.text("name") }
            if (candidates.size != 1) continue
            val book = candidates.single()
            val previous = noteWireId(state, book.id, "notebook")
            val meta = state.entities["notebook\u0000$previous"] ?: continue
            val ids = setOf(previous, id)
            if (meta.state == "deleted" || meta.conflict || state.pending_proposals.any {
                    it.kind == "notebook" && noteId(state, it.id, "notebook") in ids } ||
                state.restoration_requests.any { it.startsWith("notebook\u0000") &&
                    noteId(state, it.substringAfter('\u0000'), "notebook") in ids }) continue
            val canonical = ids.minWithOrNull(::compareUtf8)!!
            val aliases = state.notebook_aliases.toMutableMap()
            val entities = state.entities.toMutableMap()
            if (previous != canonical) {
                aliases[previous] = canonical
                entities["notebook\u0000$canonical"] = meta.copy(acknowledged_by_peer = false)
                entities.remove("notebook\u0000$previous")
            }
            if (id != canonical) aliases[id] = canonical
            state = state.copy(notebook_ids = state.notebook_ids + (book.id to canonical),
                notebook_aliases = aliases, entities = entities)
        }
        return if (state == input.personalSync) input else input.copy(personalSync = state)
    }

    private fun attachmentPairs(left: JsonObject, right: JsonObject): List<Pair<JsonObject, JsonObject>>? {
        fun index(value: JsonObject): Map<String, JsonObject>? {
            val rows = (value["attachments"] as? JsonArray).orEmpty().map { it as JsonObject }
            val indexed = rows.associateBy { canonical(JsonObject(it.filterKeys { key -> key != "attachment_id" })).toString(Charsets.UTF_8) }
            return indexed.takeIf { it.size == rows.size }
        }
        val a = index(left) ?: return null; val b = index(right) ?: return null
        if (a.keys != b.keys) return null
        val owners = mutableMapOf<String, String>()
        for ((key, descriptor) in a.entries.map { it.key to it.value } + b.entries.map { it.key to it.value }) {
            val id = descriptor.text("attachment_id")
            if (owners.put(id, key)?.let { it != key } == true) return null
        }
        return a.map { (key, value) -> value to b.getValue(key) }
    }

    private fun bindAttachments(state: PersonalSyncState, parent: String, left: JsonObject, right: JsonObject): PersonalSyncState {
        if (noteContent(left, state, true) != noteContent(right, state, true)) return state
        val pairs = attachmentPairs(left, right) ?: return state
        if (pairs.all { (a, b) -> a.text("attachment_id") == b.text("attachment_id") }) return state
        val prefix = "attachment\u0000$parent\u0000"
        if (state.pending_decisions.isNotEmpty() || state.entities.any { (key, meta) ->
                (key == "note\u0000$parent" || key.startsWith(prefix)) && (meta.state == "deleted" || meta.conflict) } ||
            state.pending_proposals.any { it.kind == "attachment" && it.parent_id == parent || it.kind == "note" && it.id == parent } ||
            state.restoration_requests.any { it == "note\u0000$parent" || it.startsWith(prefix) }) return state
        val aliases = state.attachment_aliases.toMutableMap()
        for ((a, b) in pairs) {
            val ids = listOf(a.text("attachment_id"), b.text("attachment_id")).map { attachmentId(state, parent, it) }
            val canonical = ids.minWithOrNull(::compareUtf8)!!
            for (id in ids) if (id != canonical) aliases["$parent\u0000$id"] = canonical
        }
        val next = state.copy(attachment_aliases = aliases)
        val entities = state.entities.toMutableMap()
        for (descriptor in pairs.flatMap { listOf(it.first, it.second) }.distinctBy { it.text("attachment_id") }) {
            val previous = descriptor.text("attachment_id")
            val id = attachmentId(next, parent, previous)
            if (id == previous) continue
            val old = entities.remove(prefix + previous) ?: continue
            val target = entities[prefix + id]
            val clock = if (target == null) old.clock else merge(old.clock, target.clock)
            entities[prefix + id] = old.copy(clock = clock,
                hash = hash(JsonObject(descriptor + ("attachment_id" to JsonPrimitive(id)))), acknowledged_by_peer = false)
        }
        return next.copy(entities = entities)
    }

    /** Called inside the same storage lock as commit, after transport scope authorization. */
    internal fun applyScoped(original: Bestand, records: List<PersonalSyncRecord>,
                             expectedLive: PersonalContentSelection, peerId: String,
                             attachments: Map<String, Anhang> = emptyMap(), format: Int = 3): PersonalSyncResult {
        require(livePersonalContent(original) == expectedLive) { "Phone content scope changed before commit" }
        require(records.map { it.kind to it.id }.distinct().size == records.size)
        val books = records.filter { it.kind == "note" }.mapNotNull {
            it.value.text("notebook_id").takeIf(String::isNotEmpty)
        }.toSet()
        for (record in records) require(when (record.kind) {
            "note" -> record.id in expectedLive.notes
            "task" -> record.id in expectedLive.tasks
            "notebook" -> record.id in books
            else -> false
        }) { "Incoming record is outside the current phone content scope" }
        val local = reconcile(original, setOf("notes", "tasks"), format, peerId,
            selection = expectedLive, independentRemovals = true).first
        // Scope identity is authoritative: do not merge unrelated physical notes by
        // content while applying a selected update or widen the received selection.
        return apply(local, records, attachments, mergeNotes = false)
    }

    fun apply(original: Bestand, records: List<PersonalSyncRecord>,
              attachments: Map<String, Anhang> = emptyMap(),
              mergeNotes: Boolean = records.any { it.kind in setOf("note", "notebook") }): PersonalSyncResult {
        val compacted = if (mergeNotes) bindNotebooks(compactNotes(original), records) else original
        val input = if (compacted == original) original else reconcile(compacted, setOf("notes"),
            original.personalSync.format, original.personalSync.peer_device_id).first
        var notes = input.notizen
        var tasks = input.aufgaben
        var books = input.notizbuecher
        var identities = input.personalSync
        val entities = input.personalSync.entities.toMutableMap()
        var conflicts = 0
        var received = 0
        var omitted = 0
        fun localId(wire: String) = noteLocalId(input.copy(notizen = notes, personalSync = identities), wire)
        fun localBookId(wire: String) = noteLocalId(input.copy(notizbuecher = books, personalSync = identities), wire, "notebook")
        fun receiveNote(record: PersonalSyncRecord, old: Notiz?, additive: Boolean = true): Notiz {
            val value = record.value.toMutableMap()
            value["notebook_id"] = JsonPrimitive(localBookId(record.value.text("notebook_id")))
            if (value["attachments"] is JsonArray) value["attachments"] = JsonArray((value["attachments"] as JsonArray).map {
                val descriptor = it as JsonObject
                JsonObject(descriptor + ("attachment_id" to JsonPrimitive(attachmentLocalId(
                    input.copy(notizen = notes, personalSync = identities), noteWireId(identities, record.id), descriptor.text("attachment_id")))))
            })
            return remoteNote(record.copy(value = JsonObject(value)), old, attachments, additive)
        }
        for (incoming in records.sortedWith { a, b -> compareUtf8(a.kind, b.kind).takeIf { it != 0 } ?: compareUtf8(a.id, b.id) }) {
            var remote = incoming
            require(remote.kind in setOf("note", "task", "notebook") && remote.id.isNotEmpty() && remote.id == remote.id.trim() &&
                remote.id.toByteArray(Charsets.UTF_8).size <= 160 && '\u0000' !in remote.id)
            validateClock(remote.clock)
            require(hash(remote.value) == remote.hash && remote.modifiedMs == remote.value.longValue("modified_ms"))
            if (remote.kind == "notebook") remote = remote.copy(id = noteId(identities, remote.id, "notebook"))
            if (remote.kind == "note" && notes.any { !ownNote(it) &&
                (it.id == remote.id || noteWireId(identities, it.id) == noteId(identities, remote.id)) }) {
                conflicts++; continue
            }
            if (remote.kind == "note") {
                var id = noteId(identities, remote.id)
                if (mergeNotes && entities["note\u0000$id"] == null && entities.keys.none { it.startsWith("attachment\u0000$id\u0000") }) {
                    val format = if ("attachments" in remote.value) 2 else 1
                    val candidate = notes.filter { note ->
                        val meta = entities["note\u0000${noteWireId(identities, note.id)}"]
                        val wire = noteWireId(identities, note.id)
                        validNoteId(wire) && (note.baumFreigabe == null || note.persoenlichVerknuepft) && ownNote(note) &&
                            note.anhaenge.size == (remote.value["attachments"] as? JsonArray).orEmpty().size &&
                            meta != null && meta.state == "live" && !meta.conflict &&
                            noteContent(noteValue(note, format, identities), identities, true) == noteContent(remote.value, identities, true) &&
                            attachmentPairs(noteValue(note, format, identities), remote.value) != null &&
                            entities.none { (key, value) -> key.startsWith("attachment\u0000$wire\u0000") && value.state == "deleted" } &&
                            identities.pending_proposals.none { it.kind == "note" && it.id == wire || it.kind == "attachment" && it.parent_id == wire } &&
                            identities.restoration_requests.none { it == "note\u0000$wire" || it.startsWith("attachment\u0000$wire\u0000") } &&
                            identities.pending_decisions.isEmpty()
                    }.minWithOrNull { a, b -> compareUtf8(noteWireId(identities, a.id), noteWireId(identities, b.id)) }
                    if (candidate != null) {
                        val previous = noteWireId(identities, candidate.id)
                        val canonical = if (compareUtf8(previous, id) <= 0) previous else id
                        val aliases = identities.note_aliases.toMutableMap()
                        if (previous != canonical) {
                            aliases[previous] = canonical
                            entities["note\u0000$canonical"] = entities.getValue("note\u0000$previous").copy(acknowledged_by_peer = false)
                            entities.remove("note\u0000$previous")
                            val prefix = "attachment\u0000$previous\u0000"
                            for ((childKey, meta) in entities.toMap()) if (childKey.startsWith(prefix)) {
                                entities["attachment\u0000$canonical\u0000${childKey.removePrefix(prefix)}"] =
                                    meta.copy(parent_id = canonical, acknowledged_by_peer = false)
                                entities.remove(childKey)
                            }
                        }
                        if (id != canonical) aliases[id] = canonical
                        identities = identities.copy(note_ids = identities.note_ids + (candidate.id to canonical), note_aliases = aliases)
                        id = canonical
                    }
                }
                remote = remote.copy(id = id)
            }
            val key = "${remote.kind}\u0000${remote.id}"
            val localNoteId = if (remote.kind == "note") localId(remote.id) else remote.id
            if (remote.kind == "note" && notes.any { it.id == localNoteId && !ownNote(it) } ||
                remote.kind == "task" && tasks.any { it.id == remote.id &&
                    (it.vonZweig.isNotBlank() || it.fremdId.isNotBlank() || it.delegiertAn.isNotBlank() || it.herkunft.isNotBlank()) }) {
                conflicts++
                continue
            }
            if (remote.kind == "note") notes.firstOrNull { it.id == localNoteId }?.let { local ->
                val format = if ("attachments" in remote.value) 2 else 1
                identities = bindAttachments(identities.copy(entities = entities.toMap()), remote.id,
                    noteValue(local, format, identities), remote.value)
                entities.clear(); entities.putAll(identities.entities)
            }
            val localMeta = entities[key]
            if (localMeta?.state == "deleted") {
                // Stale records are restoration candidates only. They never recreate deleted content.
                continue
            }
            val localValue = if ("origin_app" in remote.value) when (remote.kind) {
                "note" -> notes.firstOrNull { it.id == localNoteId }?.let { noteValue(it, EintragsUrsprung.FORMAT, identities) }
                "task" -> tasks.firstOrNull { it.id == remote.id }?.let { taskValue(it, EintragsUrsprung.FORMAT) }
                else -> null
            } else null
            val localOrigin = EintragsUrsprung.bekannt(localValue?.optionalText("origin_app"))
            if (localOrigin.isNotEmpty() && remote.value.optionalText("origin_app") != localOrigin) {
                // Integrity of the original wire value was checked above. Store
                // the projection that actually retains immutable local provenance.
                val value = JsonObject(remote.value + ("origin_app" to JsonPrimitive(localOrigin)))
                remote = remote.copy(value = value, hash = hash(value))
            }
            if (localMeta == null) {
                require(when (remote.kind) {
                    "note" -> notes.none { it.id == localNoteId }
                    "task" -> tasks.none { it.id == remote.id }
                    else -> books.none { it.id == localBookId(remote.id) }
                }) { "Existing personal object requires reconciliation" }
                when (remote.kind) {
                    "note" -> notes = notes + receiveNote(remote.copy(id = localNoteId), null)
                    "task" -> tasks = tasks + remoteTask(remote, null)
                    else -> books = books + remoteBook(remote.copy(id = localBookId(remote.id)))
                }
                entities[key] = PersonalSyncEntity(remote.clock, remote.hash, remote.modifiedMs)
                received++
                continue
            }
            val comparison = compare(localMeta.clock, remote.clock)
            if (comparison in setOf("equal", "concurrent") && localValue != null && localOrigin.isEmpty() &&
                EintragsUrsprung.bekannt(remote.value.optionalText("origin_app")).isNotEmpty() &&
                hash(JsonObject(localValue + ("origin_app" to remote.value.getValue("origin_app")))) == remote.hash) {
                when (remote.kind) {
                    "note" -> { val old = notes.firstOrNull { it.id == localNoteId }
                        notes = notes.filterNot { it.id == localNoteId } + receiveNote(remote.copy(id = localNoteId), old) }
                    "task" -> { val old = tasks.firstOrNull { it.id == remote.id }
                        tasks = tasks.filterNot { it.id == remote.id } + remoteTask(remote, old) }
                }
                entities[key] = localMeta.copy(clock = merge(localMeta.clock, remote.clock), hash = remote.hash,
                    modified_ms = remote.modifiedMs, conflict = false)
                received++; continue
            }
            when (comparison) {
                "dominates" -> Unit
                "equal" -> require(localMeta.hash == remote.hash)
                "dominated" -> {
                    when (remote.kind) {
                        "note" -> { val id = localId(remote.id); val old = notes.firstOrNull { it.id == id }
                            notes = notes.filterNot { it.id == id } + receiveNote(remote.copy(id = id), old) }
                        "task" -> { val old = tasks.firstOrNull { it.id == remote.id }; tasks = tasks.filterNot { it.id == remote.id } + remoteTask(remote, old) }
                        else -> { val id = localBookId(remote.id); books = books.filterNot { it.id == id } + remoteBook(remote.copy(id = id)) }
                    }
                    entities[key] = PersonalSyncEntity(remote.clock, remote.hash, remote.modifiedMs); received++
                }
                else -> {
                    val merged = merge(localMeta.clock, remote.clock)
                    if (localMeta.hash == remote.hash) {
                        entities[key] = localMeta.copy(clock = merged,
                            modified_ms = maxOf(localMeta.modified_ms, remote.modifiedMs), conflict = false)
                        continue
                    }
                    val remoteWins = remote.hash < localMeta.hash
                    if (remote.kind == "notebook") {
                        val id = localBookId(remote.id)
                        val local = books.firstOrNull { it.id == id }
                        if (local != null && noteContent(notebookValue(local)) == noteContent(remote.value)) {
                            entities[key] = localMeta.copy(clock = merged,
                                hash = if (remoteWins) remote.hash else localMeta.hash,
                                modified_ms = if (remoteWins) remote.modifiedMs else localMeta.modified_ms, conflict = false)
                            continue
                        }
                    }
                    if (remote.kind == "note") {
                        val id = localId(remote.id)
                        val local = notes.firstOrNull { it.id == id }
                        val format = if ("attachments" in remote.value) 2 else 1
                        if (local != null && noteContent(noteValue(local, format, identities), identities, parent = remote.id) ==
                            noteContent(remote.value, identities, parent = remote.id)) {
                            // Keep wire hashes and clocks exact; only the conflict
                            // decision ignores timestamps and legacy template paths. Preserve local
                            // attachments not represented by this wire value.
                            val remoteCreated = remote.value.longValue("created_ms")
                            val sameContentRemoteWins = if (local.angelegt != remoteCreated && (local.angelegt > 0 || remoteCreated > 0))
                                remoteCreated > 0 && (local.angelegt <= 0 || remoteCreated < local.angelegt) else remoteWins
                            if (sameContentRemoteWins) notes = notes.filterNot { it.id == id } +
                                receiveNote(remote.copy(id = id), local, additive = true)
                            entities[key] = localMeta.copy(clock = merged,
                                hash = if (sameContentRemoteWins) remote.hash else localMeta.hash,
                                modified_ms = if (sameContentRemoteWins) remote.modifiedMs else localMeta.modified_ms, conflict = false)
                            continue
                        }
                    }
                    val loserHash = if (remoteWins) localMeta.hash else remote.hash
                    val conflictId = conflictId(remote.kind, remote.id, loserHash)
                    val conflictKey = "${remote.kind}\u0000$conflictId"
                    if (remote.kind == "note") {
                        val id = localId(remote.id)
                        val local = notes.firstOrNull { it.id == id }
                        if (remoteWins) {
                            if (local != null && notes.none { it.id == conflictId }) notes = notes + local.copy(id = conflictId,
                                baumFreigabe = null, baumQuelle = "", baumVersion = 0, baumGeaendert = 0,
                                baumInhaltVersion = 0, persoenlichVerknuepft = false)
                            notes = notes.filterNot { it.id == id } + receiveNote(remote.copy(id = id), local, additive = false)
                        } else if (notes.none { it.id == conflictId }) notes = notes + receiveNote(remote.copy(id = conflictId), null, additive = false)
                    } else if (remote.kind == "task") {
                        val local = tasks.firstOrNull { it.id == remote.id }
                        if (remoteWins) {
                            if (local != null && tasks.none { it.id == conflictId }) tasks = tasks + local.copy(id = conflictId,
                                uid = AufgabenHierarchie.stabileUid(conflictId), elternUid = "")
                            tasks = tasks.filterNot { it.id == remote.id } + remoteTask(remote, local)
                        } else if (tasks.none { it.id == conflictId }) tasks = tasks + remoteTask(remote.copy(id = conflictId), null).copy(
                            uid = AufgabenHierarchie.stabileUid(conflictId), elternUid = "")
                    } else {
                        val id = localBookId(remote.id)
                        val local = books.firstOrNull { it.id == id }
                        if (remoteWins) {
                            if (local != null && books.none { it.id == conflictId }) books = books + local.copy(id = conflictId)
                            books = books.filterNot { it.id == id } + remoteBook(remote.copy(id = id))
                        } else if (books.none { it.id == conflictId }) books = books + remoteBook(remote.copy(id = conflictId))
                    }
                    entities[key] = PersonalSyncEntity(merged, if (remoteWins) remote.hash else localMeta.hash,
                        if (remoteWins) remote.modifiedMs else localMeta.modified_ms, true)
                    entities[conflictKey] = PersonalSyncEntity(merged, loserHash,
                        if (remoteWins) localMeta.modified_ms else remote.modifiedMs, true)
                    conflicts++; received++
                }
            }
        }
        val result = input.copy(notizen = notes,
            aufgaben = AufgabenHierarchie.normalisieren(tasks), notizbuecher = books,
            personalSync = identities.copy(entities = entities))
        val compactedResult = if (mergeNotes) compactNotes(result) else result
        val durable = if (compactedResult == result) result else reconcile(compactedResult, setOf("notes"),
            result.personalSync.format, result.personalSync.peer_device_id).first
        return PersonalSyncResult(durable, conflicts, received, omitted)
    }

    /** Ordinary review deletes the entire note, including files omitted from the wire. */
    internal fun matchesReviewTarget(input: Bestand, proposal: PersonalDeletionProposal): Boolean {
        if (proposal.kind != "note") return matchesCurrent(input, proposal)
        val state = input.personalSync
        val note = input.notizen.singleOrNull { noteWireId(state, it.id) == proposal.id } ?: return false
        if (!ownNote(note) || note.anhaenge.size > 64) return false
        return listOf(1, 2, EintragsUrsprung.FORMAT).any { format ->
            // Formats 2 and 3 have the same note projection.
            if (format == 1 && note.anhaenge.isNotEmpty()) return@any false
            val value = noteValue(note, format, state)
            val files = (value["attachments"] as? JsonArray).orEmpty()
            if (files.size != note.anhaenge.size ||
                files.map { (it as JsonObject).text("attachment_id") }.toSet().size != files.size) return false
            hash(value) == proposal.prior_hash
        }
    }

    fun matchesCurrent(input: Bestand, proposal: PersonalDeletionProposal): Boolean {
        if (proposal.kind in setOf("note", "notebook") && noteId(input.personalSync, proposal.id, proposal.kind) != proposal.id ||
            proposal.kind == "attachment" && (noteId(input.personalSync, proposal.parent_id) != proposal.parent_id ||
                attachmentId(input.personalSync, proposal.parent_id, proposal.id) != proposal.id)) return false
        if (proposal.kind == "attachment") {
            val parent = noteLocalId(input, proposal.parent_id)
            val note = input.notizen.firstOrNull { it.id == parent && ownNote(it) }
            val attachment = note?.anhaenge?.firstOrNull { it.id == attachmentLocalId(input, proposal.parent_id, proposal.id) } ?: return false
            return wireAttachment(input.personalSync, proposal.parent_id, attachment)?.let { hash(it.descriptor) == proposal.prior_hash } == true
        }
        val local = if (proposal.kind in setOf("note", "notebook")) noteLocalId(input, proposal.id, proposal.kind) else proposal.id
        return listOf(1, 2, 3, EintragsUrsprung.FORMAT).any { format ->
            val value = when (proposal.kind) {
                "note" -> input.notizen.firstOrNull { it.id == local && ownNote(it) }
                    ?.let { noteValue(it, format, input.personalSync) }
                "notebook" -> input.notizbuecher.firstOrNull { it.id == local }?.let(::notebookValue)
                "task" -> projections(input, setOf("tasks"), format)["task\u0000${proposal.id}"]
                else -> null
            }
            value?.let { hash(it) == proposal.prior_hash } == true
        }
    }

    private fun noteValue(value: Notiz, format: Int, state: PersonalSyncState? = null) = JsonObject(linkedMapOf(
        "title" to JsonPrimitive(value.titel), "text" to JsonPrimitive(value.text), "html" to JsonPrimitive(value.html),
        "notebook_id" to JsonPrimitive(if (state == null) value.notizbuchId else noteWireId(state, value.notizbuchId, "notebook")), "symbol" to JsonPrimitive(value.symbol),
        "created_ms" to JsonPrimitive(value.angelegt.coerceAtLeast(0)), "modified_ms" to JsonPrimitive(value.geaendert.coerceAtLeast(0))) +
        (if (format >= 2) mapOf("attachments" to JsonArray(value.anhaenge.mapNotNull {
            if (state == null) attachmentDescriptor(it) else wireAttachment(state, noteWireId(state, value.id), it)
        }.take(64).map { it.descriptor })) else emptyMap()) +
        (if (format == EintragsUrsprung.FORMAT) mapOf("origin_app" to JsonPrimitive(EintragsUrsprung.bekannt(value.ursprungApp))) else emptyMap()))

    private fun taskValue(value: Aufgabe, format: Int) = JsonObject(linkedMapOf(
        "title" to JsonPrimitive(value.titel), "note" to JsonPrimitive(value.notiz), "due" to JsonPrimitive(value.faellig),
        "priority" to JsonPrimitive(value.prio), "completed" to JsonPrimitive(value.erledigt), "remind" to JsonPrimitive(value.erinnern),
        "lead_days" to JsonPrimitive(value.vorlaufTage), "reminder_minute" to JsonPrimitive(value.erinnerungsMinute),
        "created_ms" to JsonPrimitive(value.angelegt.coerceAtLeast(0)), "modified_ms" to JsonPrimitive(value.geaendert.coerceAtLeast(0))) +
        (if (format in setOf(3, EintragsUrsprung.FORMAT)) mapOf("uid" to JsonPrimitive(value.uid),
            "parent_uid" to JsonPrimitive(value.elternUid), "order" to JsonPrimitive(value.reihenfolge.coerceAtLeast(0)))
        else emptyMap()) +
        (if (format == EintragsUrsprung.FORMAT) mapOf("origin_app" to JsonPrimitive(EintragsUrsprung.bekannt(value.ursprungApp))) else emptyMap()))

    private fun notebookValue(value: Notizbuch) = JsonObject(linkedMapOf(
        "name" to JsonPrimitive(value.name), "modified_ms" to JsonPrimitive(0)))

    private fun remoteNote(record: PersonalSyncRecord, old: Notiz?, attachments: Map<String, Anhang>,
                           additive: Boolean = true): Notiz {
        val declared = (record.value["attachments"] as? JsonArray).orEmpty().map {
            val descriptor = it as JsonObject
            attachments.getValue(descriptor.text("sha256")).copy(
                id = descriptor.text("attachment_id"), name = descriptor.text("name"),
                art = descriptor.text("kind"))
        }
        val sameSet = old != null && old.anhaenge.size == declared.size && declared.all { incoming ->
            old.anhaenge.any { it.id == incoming.id && it.name == incoming.name && it.art == incoming.art && it.daten == incoming.daten } }
        val merged = if (!additive || sameSet) declared else mergeAttachments(old?.anhaenge.orEmpty(), declared)
        return io.gitlab.maik3531.magnolienotes.baum.NotizQuellen.lokaleAenderung(old, (old ?: Notiz(record.id)).copy(
            id = record.id, titel = record.value.text("title"), text = record.value.text("text"), html = record.value.text("html"),
            notizbuchId = record.value.text("notebook_id"), symbol = record.value.text("symbol"),
            angelegt = record.value.longValue("created_ms"), geaendert = record.modifiedMs, anhaenge = merged,
            ursprungApp = EintragsUrsprung.erhalten(old?.ursprungApp, record.value.optionalText("origin_app"))))
    }

    private fun mergeAttachments(local: List<Anhang>, remote: List<Anhang>): List<Anhang> {
        val result = local.toMutableList()
        for (item in remote) {
            val sameId = result.indexOfFirst { it.id == item.id }
            if (sameId < 0) result += item
            else if (result[sameId].daten == item.daten) result[sameId] = item
            else {
                val digest = MessageDigest.getInstance("SHA-256")
                    .digest((item.id + "\u0000" + item.daten).toByteArray()).joinToString("") { "%02x".format(it) }
                result += item.copy(id = conflictId("attachment", item.id, digest))
            }
        }
        return result.distinctBy { it.id to it.daten }
    }

    private fun remoteTask(record: PersonalSyncRecord, old: Aufgabe?) = (old ?: Aufgabe(record.id)).copy(
        id = record.id, titel = record.value.text("title"), notiz = record.value.text("note"), faellig = record.value.text("due"),
        prio = record.value.longValue("priority").toInt(), erledigt = record.value.bool("completed"),
        erinnern = record.value.bool("remind"), vorlaufTage = record.value.longValue("lead_days").toInt(),
        erinnerungsMinute = record.value.longValue("reminder_minute").toInt(), angelegt = record.value.longValue("created_ms"),
        geaendert = record.modifiedMs,
        ursprungApp = EintragsUrsprung.erhalten(old?.ursprungApp, record.value.optionalText("origin_app")),
        uid = record.value.optionalText("uid") ?: old?.uid.orEmpty(),
        elternUid = record.value.optionalText("parent_uid") ?: old?.elternUid.orEmpty(),
        reihenfolge = record.value.optionalLong("order")?.coerceAtMost(Int.MAX_VALUE.toLong())?.toInt()
            ?: old?.reihenfolge ?: 0)

    private fun remoteBook(record: PersonalSyncRecord) = Notizbuch(record.id, record.value.text("name"))
    private fun JsonObject.text(name: String) = (getValue(name) as JsonPrimitive).content
    private fun JsonObject.longValue(name: String) = (getValue(name) as JsonPrimitive).content.toLong()
    private fun JsonObject.bool(name: String) = (getValue(name) as JsonPrimitive).content.toBooleanStrict()
    private fun JsonObject.optionalText(name: String) = (get(name) as? JsonPrimitive)?.content
    private fun JsonObject.optionalLong(name: String) = (get(name) as? JsonPrimitive)?.content?.toLong()

    internal fun compareUtf8(left: String, right: String): Int {
        val a = left.toByteArray(Charsets.UTF_8); val b = right.toByteArray(Charsets.UTF_8)
        for (index in 0 until minOf(a.size, b.size)) {
            val difference = (a[index].toInt() and 255) - (b[index].toInt() and 255)
            if (difference != 0) return difference
        }
        return a.size - b.size
    }
}
