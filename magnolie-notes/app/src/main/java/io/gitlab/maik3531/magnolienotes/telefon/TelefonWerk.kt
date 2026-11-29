package io.gitlab.maik3531.magnolienotes.telefon

import io.gitlab.maik3531.magnolienotes.netz.LanFreigabe

import android.Manifest
import android.content.Context
import android.content.ComponentName
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.telecom.TelecomManager
import androidx.activity.ComponentActivity
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.serialization.json.JsonArray
import kotlinx.serialization.json.JsonElement
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.booleanOrNull
import kotlinx.serialization.json.buildJsonObject
import kotlinx.serialization.json.buildJsonArray
import kotlinx.serialization.json.put
import java.net.InetSocketAddress
import java.net.Socket
import java.util.UUID
import java.util.Base64
import java.io.ByteArrayOutputStream
import java.io.IOException
import java.util.concurrent.atomic.AtomicReference
import java.util.concurrent.atomic.AtomicBoolean
import io.gitlab.maik3531.magnolienotes.BuildConfig
import io.gitlab.maik3531.magnolienotes.daten.Ablage
import io.gitlab.maik3531.magnolienotes.daten.Anhang
import io.gitlab.maik3531.magnolienotes.daten.Bestand
import io.gitlab.maik3531.magnolienotes.daten.PersonalSync
import io.gitlab.maik3531.magnolienotes.daten.PersonalCustom
import io.gitlab.maik3531.magnolienotes.daten.PersonalCustomState
import kotlinx.serialization.json.jsonPrimitive
import kotlinx.serialization.json.jsonObject
import kotlinx.serialization.json.jsonArray
import kotlinx.serialization.json.long
import io.gitlab.maik3531.magnolienotes.daten.AnhangPruefung
import io.gitlab.maik3531.magnolienotes.daten.PersonalDeletionProposal
import io.gitlab.maik3531.magnolienotes.daten.AppliedPersonalDecision
import io.gitlab.maik3531.magnolienotes.daten.PersonalContentSelection
import io.gitlab.maik3531.magnolienotes.daten.PersonalHistoricalRestoreClaim
import io.gitlab.maik3531.magnolienotes.aufgaben.Erinnerung
import kotlin.concurrent.thread

internal fun personalSyncTransmissionAllowed(peer: TelefonPeer, kind: String, body: JsonObject): Boolean {
    if (kind == "personal_sync.settings") return true
    if (!peer.own_device || !peer.remote_own_device) return false
    if (kind in setOf("personal_sync.deletion_proposals", "personal_sync.deletion_decision"))
        return peer.personal_deletions_sync_granted && peer.remote_personal_deletions_sync_granted
    var notes = false
    var tasks = false
    if (kind in setOf("personal_sync.attachment_request", "personal_sync.attachment_chunk", "personal_sync.attachment_result")) {
        notes = true
    } else if (kind == "personal_sync.batch") {
        (body["records"] as? JsonArray).orEmpty().forEach { element ->
            when (((element as? JsonObject)?.get("kind") as? JsonPrimitive)?.content) {
                "note", "notebook" -> notes = true
                "task" -> tasks = true
            }
        }
    } else if (kind == "personal_sync.request") {
        (body["modules"] as? JsonArray).orEmpty().forEach {
            when ((it as? JsonPrimitive)?.content) { "notes" -> notes = true; "tasks" -> tasks = true }
        }
    } else if (kind == "personal_sync.report") {
        listOf("sent", "received").mapNotNull { body[it] as? JsonObject }.forEach { counts ->
            notes = notes || listOf("notes", "notebooks").any {
                ((counts[it] as? JsonPrimitive)?.content?.toLongOrNull() ?: 0L) > 0
            }
            tasks = tasks || (((counts["tasks"] as? JsonPrimitive)?.content?.toLongOrNull() ?: 0L) > 0)
        }
    }
    val notesAllowed = peer.personal_notes_sync_granted && peer.remote_personal_notes_sync_granted
    val tasksAllowed = peer.personal_tasks_sync_granted && peer.remote_personal_tasks_sync_granted
    return if (!notes && !tasks) notesAllowed || tasksAllowed
        else (!notes || notesAllowed) && (!tasks || tasksAllowed)
}

internal fun <T> replayPendingPersonalDeletions(
    pending: List<T>, policyFor: (T) -> String?, enqueue: (T, String) -> Unit
) {
    pending.forEach { decision ->
        runCatching {
            val policy = policyFor(decision) ?: return@runCatching
            enqueue(decision, policy)
        }
    }
}

internal fun organizerPairingAllowed(current: TelefonPeer?, deviceId: String): Boolean =
    current == null || current.device_id == deviceId

internal fun knownReconnectTarget(current: TelefonPeer, saved: List<TelefonPeer>, found: List<GefundenerDesktop>, explicitSelection: String? = null): GefundenerDesktop? {
    val known = found.filter { desktop -> (explicitSelection == null || desktop.deviceId == explicitSelection) &&
        saved.any { it.device_id == desktop.deviceId && it.state == "paired" } }
    return known.firstOrNull { it.deviceId == current.device_id } ?: known.firstOrNull()
}

internal fun negotiatedPersonalNotesFormat(peer: TelefonPeer): Int =
    when { 14 in peer.remote_personal_notes_sync_versions -> 14
        3 in peer.remote_personal_notes_sync_versions -> 3
        2 in peer.remote_personal_notes_sync_versions -> 2
        else -> 1 }

internal fun negotiatedPersonalFormat(peer: TelefonPeer, modules: Collection<String>): Int {
    val supported = modules.map { module -> if (module == "tasks")
        peer.remote_personal_tasks_sync_versions else peer.remote_personal_notes_sync_versions }
    return listOf(1, 2, 3, 14).lastOrNull { format -> supported.all { format in it } } ?: 1
}

internal fun shouldStartPersonalSyncOnSecureWifi(
    transport: TelefonTransportArt,
    authenticatedTransition: Boolean,
    autoWifi: Boolean,
    ownDevice: Boolean,
    remoteOwnDevice: Boolean,
    bilateralModuleGrant: Boolean,
    activeAutoRun: Boolean,
    nowMs: Long,
    lastAutoMs: Long,
    currentCounter: Long,
    lastAutoCounter: Long
): Boolean {
    if (transport != TelefonTransportArt.WIFI || !authenticatedTransition || !autoWifi ||
        !ownDevice || !remoteOwnDevice || !bilateralModuleGrant || activeAutoRun) return false
    val remoteUnknown = lastAutoMs <= 0
    val localDirty = lastAutoCounter >= 0 && currentCounter != lastAutoCounter
    return remoteUnknown || localDirty || nowMs - lastAutoMs >= 15 * 60_000L
}

class TelefonWerk private constructor(private val context: Context, private val storage: TelefonAblage) {
    private val developerDiagnostics = io.gitlab.maik3531.magnolienotes.Entwicklermodus(context)
    private val noteSessions = java.util.WeakHashMap<TelefonSecureChannel, PersonalNoteSession>()
    private val sessionPipes = java.util.WeakHashMap<TelefonSecureChannel, TelefonRoehre>()
    private val receiveLifetime = ThreadLocal<() -> Unit>()
    private class WebcamDiscovery(val channel: TelefonSecureChannel, val pipe: TelefonTcpRoehre,
        val generation: Long, val body: JsonObject)
    private class WebcamAck(val id: String, val token: Any, var seen: Boolean = false)
    @Volatile private var webcamDiscovery: WebcamDiscovery? = null
    @Volatile private var webcamRuntime: PhoneWebcamNotesRuntime? = null
    private val webcamAckLock = Any()
    private val screenDispatch = PhoneScreenNotesDispatch(context)
    private val desktopScreenDraftDispatch = DesktopScreenDraftNotesDispatch()

    internal fun desktopScreenDraftCandidate(deviceId: String, publicKey: String) =
        desktopScreenDraftDispatch.candidate(deviceId, publicKey)

    internal fun beginDesktopScreenDraft(activity: ComponentActivity,
        original: DesktopScreenDraftNotesDispatch.Original, mode: Int) =
        desktopScreenDraftDispatch.begin(activity, original, mode)
    private val webcamAcks = java.util.WeakHashMap<TelefonSecureChannel, java.util.ArrayDeque<WebcamAck>>()
    private val fileChannelIdentities = java.util.IdentityHashMap<TelefonSecureChannel, NativeFileControlIdentity>()
    private var galleryFileConnection: NativeGalleryFileConnection? = null
    // Compiled native source handlers. Availability is not a data grant: explicit
    // desktop activation, own-peer control echoes, saved source policy and real
    // foreground OS READ remain mandatory. Video policy still starts disabled.
    // Notes always ships these implementations, independently of ContributorKey.
    @Volatile private var nativeGalleryHandlersReady = true
    @Volatile private var nativeGalleryVideoHandlersReady = true
    private data class NativeFileOwnDecision(val own: Boolean, val message: JsonObject)
    private val nativeFileOwnDecisions = java.util.WeakHashMap<TelefonSecureChannel, NativeFileOwnDecision>()
    private val galleryPermissionCommands = NativeGalleryPermissionCommands()
    private val galleryRunCommands = NativeGalleryRunCommands()
    private val galleryResumeCommands = NativeGalleryResumeCommands()
    private val actorSourceKey = ByteArray(32).also { java.security.SecureRandom().nextBytes(it) }
    private val timePolicyFailed = mutableSetOf<String>()

    private fun retireWebcam(channel: TelefonSecureChannel? = null) {
        if (Build.VERSION.SDK_INT < 30) return
        val previous = synchronized(this) {
            if (channel != null && webcamDiscovery?.channel !== channel) return
            webcamDiscovery = null
            webcamRuntime.also { webcamRuntime = null }
        }
        previous?.close() // Signals only; never join native/IO workers under Werk.
    }

    private fun observeWebcamDiscovery(channel: TelefonSecureChannel, generation: Long, body: JsonObject) {
        if (Build.VERSION.SDK_INT < 30) return
        val previous = synchronized(this) {
            val pipe = activeTransport?.second as? TelefonTcpRoehre ?: return
            if (generation != pairingGeneration || !serviceRunning || activeTransport?.first != TelefonTransportArt.WIFI) return
            if (webcamDiscovery?.let { it.channel === channel && it.generation == generation && it.body == body } == true) return
            val status = (body["items"] as? JsonObject)?.get("device_status") as? JsonObject
            val supported = status != null && status["available"] == JsonPrimitive(true) &&
                (status["versions"] as? JsonArray)?.contains(JsonPrimitive(PhoneWebcamControl.DISCOVERY_VERSION)) == true
            webcamDiscovery = if (supported) WebcamDiscovery(channel, pipe, generation, body) else null
            webcamRuntime.also { webcamRuntime = null }
        }
        previous?.close()
        maybeStartWebcam()
    }

    private fun maybeStartWebcam() {
        if (Build.VERSION.SDK_INT < 30) return
        val runtime = synchronized(this) {
            val source = webcamDiscovery ?: return
            if (webcamRuntime != null || activeChannel !== source.channel || activeTransport?.second !== source.pipe ||
                source.generation != pairingGeneration || !serviceRunning) return
            val holder = java.util.concurrent.atomic.AtomicReference<PhoneWebcamNotesRuntime?>()
            val nativeCurrent = {
                // Also used under the crypto writer lock and native capture:
                // ONLY volatile/atomic live-source identity, no Werk/storage IO.
                check(serviceRunning && pairingGeneration == source.generation && activeChannel === source.channel &&
                    activeTransport?.second === source.pipe && webcamDiscovery === source && webcamRuntime === holder.get()) {
                    "webcam_original_native_parent_retired"
                }
            }
            PhoneWebcamNotesRuntime(context, source.channel, source.pipe, nativeCurrent, { message, current ->
                current()
                synchronized(webcamAckLock) {
                    val runtime = checkNotNull(holder.get())
                    val history = webcamAcks.getOrPut(source.channel) { java.util.ArrayDeque() }
                    if (history.size >= 16) history.removeFirst()
                    history.addLast(WebcamAck(message.string("message_id"), runtime.token))
                }
                source.channel.sendEphemeral(message, source.pipe, current)
            }).also { holder.set(it); webcamRuntime = it }
        }
        runtime.start()
    }

    private fun receiveWebcamControl(message: JsonObject, channel: TelefonSecureChannel, generation: Long) {
        val result = try {
            PhoneWebcamControl.validateMessage(message)
            val accepted = if (Build.VERSION.SDK_INT >= 30) {
                val runtime = synchronized(this) {
                    webcamRuntime?.takeIf { generation == pairingGeneration && activeChannel === channel && webcamDiscovery?.channel === channel }
                }
                runtime?.receive(message) == true
            } else false
            if (accepted) "accepted" to "none" else "rejected" to "not_granted"
        } catch (_: IllegalArgumentException) { "rejected" to "invalid_schema" }
        catch (_: Exception) { "rejected" to "not_granted" }
        channel.send(TelefonNachrichten.ack(message.string("message_id"), result.first, result.second))
    }

    private fun consumeWebcamAck(channel: TelefonSecureChannel, payload: JsonObject): Boolean {
        if (Build.VERSION.SDK_INT < 30) return false
        val original = synchronized(webcamAckLock) {
            val entry = webcamAcks[channel]?.firstOrNull { it.id == payload.string("message_id") } ?: return false
            if (entry.seen) return true
            entry.seen = true
            if (payload.string("status") == "rejected") webcamRuntime?.takeIf { it.token === entry.token } else null
        }
        if (Build.VERSION.SDK_INT >= 30) original?.close()
        return true
    }

    private fun noteModeSupported(peer: TelefonPeer) = peer.remote_personal_notes_sync_available &&
        PersonalNoteMode.VERSION in peer.remote_personal_notes_sync_versions &&
        PersonalNoteMode.VERSION in TelefonCapabilities.phase1().getValue("personal_notes_sync").versions

    private fun noteModeReady(peer: TelefonPeer, session: PersonalNoteSession?): Boolean {
        (if (peer.state == "paired" && usesCommonPreferences(peer)) sharedPreferences.read(sharedBinding(peer)) else null)?.let { current ->
            return sharedControlsReady(peer, session) && session?.sharedSent == current && session.sharedReceived == current
        }
        return if (!noteModeSupported(peer)) !PersonalNoteMode.importing(peer.personal_note_policy, peer.remote_personal_note_policy)
            else session?.ready(peer.personal_note_policy, peer.remote_personal_note_policy) == true
    }

    private fun noteDecisionKinds(peer: TelefonPeer, body: JsonObject, outgoing: Boolean): List<String>? =
        PersonalNoteMode.decisionKinds(Ablage.hole(context).bestand.value.personalSync, peer.device_id, body, outgoing)

    private fun noteDirectionAllowed(peer: TelefonPeer, outgoing: Boolean, kind: String, body: JsonObject,
                                     session: PersonalNoteSession? = null): Boolean {
        if (usesScopedContent(peer) && kind in setOf("personal_sync.deletion_proposals", "personal_sync.deletion_decision")) {
            if (!contentScopeControlsReady(peer, session) || commonValues(peer)?.get("skip_deletions") != JsonPrimitive(false) ||
                queue.scopedRunReference(sharedBinding(peer), sharedPreferences, body.string("run_id")) == null) return false
            return if (kind == "personal_sync.deletion_proposals") !outgoing else outgoing &&
                (body["decisions"] as JsonArray).all { (it as JsonObject)["decision"] == JsonPrimitive("delete") }
        }
        if (singleItemRun(peer, kind, body)) return contentScopeControlsReady(peer, session) &&
            (kind != "personal_sync.request" || !outgoing ||
                body["format"] == JsonPrimitive(14) && scopedDataManifest(peer, kind, body, session) != null)
        if (scopedDataManifest(peer, kind, body, session) != null) return true
        (if (usesCommonPreferences(peer)) sharedPreferences.read(sharedBinding(peer)) else null)?.let { current ->
            if (!noteModeReady(peer, session)) return false
            val mode = SharedSyncSettings.effective(current).getValue("content_mode").jsonPrimitive.content
            if (mode == "phone_scope") return false
            return PersonalNoteMode.allowed("phone", outgoing, kind, body, mode == "phone_import",
                if (kind == "personal_sync.deletion_decision") noteDecisionKinds(peer, body, outgoing) else null)
        }
        if (!PersonalNoteMode.importing(peer.personal_note_policy, peer.remote_personal_note_policy)) return true
        return PersonalNoteMode.allowed("phone", outgoing, kind, body, true,
            if (kind == "personal_sync.deletion_decision") noteDecisionKinds(peer, body, outgoing) else null)
    }

    private fun queueNoteSettings(peer: TelefonPeer, force: Boolean = false, session: PersonalNoteSession? = null): TelefonPeer {
        if (!noteModeSupported(peer) || session?.capabilitiesReceived != true) return peer
        if (SharedSyncSettings.supported(peer, sharedLocalCapabilities())) return peer
        val local = peer.personal_note_policy ?: PersonalNoteMode.create()
        val body = PersonalNoteMode.echo(local, peer.remote_personal_note_policy)
        val updated = peer.copy(personal_note_policy = body)
        if (updated != peer) storage.savePeer(updated)
        if (force || session?.sent != body) {
            queue.removeKind(peer.device_id, PersonalNoteMode.KIND)
            queue.queue(peer.device_id, PersonalNoteMode.KIND, body, 86_400_000)
        }
        return updated
    }
    private val _state = MutableStateFlow(TelefonUiZustand(enabled = storage.enabled(),
        bluetoothEnabled = storage.bluetoothEnabled(), peer = safePeer(), pairedComputers = savedComputers(),
        dialRequestEnabled = storage.dialRequestEnabled(), dialAvailable = TelefonModulStatus.dialResolvable(context),
        callsEnabled = storage.callsEnabled(), callPermissionsMissing = TelefonModulStatus.missingCallPermissions(context).isNotEmpty(),
        notificationsEnabled = storage.notificationsEnabled(), selectedPackages = storage.selectedPackages(),
        notificationAccess = TelefonModulStatus.notificationAccess(context),
        incomingCallsEnabled = storage.incomingCallsEnabled(), incomingNumberEnabled = storage.incomingNumberEnabled(),
        answerCallsEnabled = storage.answerCallsEnabled()))
    val state = _state.asStateFlow()
    private val pending = AtomicReference<PendingPairing?>()
    private var confirmingPairing: PendingPairing? = null
    private val pairing = AtomicBoolean(false)
    private val discovering = AtomicBoolean(false)
    private val connecting = AtomicBoolean(false)
    private val queue = TelefonQueue(context, storage) { Ablage.hole(context).baum.value.syncEpoch }
    internal val personalActorJournal by lazy {
        queue.actorJournal(this, Ablage.SCHREIBSPERRE) { peer, key ->
            activeChannel?.let { channel -> currentActorSource(peer, key, channel, pairingGeneration) }
        }
    }
    private val personalActorHandles = mutableMapOf<String, PersonalActorHandle>()
    private val personalActorWork = mutableSetOf<String>()
    private val personalActorKeys = mutableMapOf<String, String>()
    private val personalActorTransports = mutableMapOf<String, TelefonSecureChannel>()
    private val personalActorDispatches = mutableSetOf<String>()
    private val personalActorReportReceipts = mutableMapOf<String, String>()
    private class ActorDeletionCompletion(val choices: Map<String, String>, val intents: List<JsonObject>,
        val savedBook: JsonObject, val expectedMembers: JsonObject, val guard: PersonalActorDecisionCompletion) {
        var ledgerReady = false
        var completed = false
        val acknowledgments = linkedMapOf<String, DeletionDecisionAck>()
        var ownAcknowledgments: List<JsonObject> = emptyList()
        var ownAckAttempts = 0
        var nextOwnAckAttempt = 0L
    }
    private val personalActorCompletions = mutableMapOf<String, ActorDeletionCompletion>()
    private val personalActorBooks = mutableMapOf<String, Bestand>()
    private val personalActorTargetOrigins = mutableMapOf<String, PersonalActorIncomingTargetOrigin>()
    /** Post-writer metadata only. Never a retained pre-save book/provider. */
    private class ActorHistoricalSavedHandoff(val handle: PersonalActorHandle, val publicKey: String,
        val channel: TelefonSecureChannel, val generation: Long, val beforeScope: JsonObject,
        val beforeLive: PersonalContentSelection, val afterLive: PersonalContentSelection, val savedBook: JsonObject,
        val authority: String, val reviewRevision: String, val choiceHash: String, val choiceRevision: String,
        val originalFrameHashes: Map<String, String>)
    private val personalActorHistoricalHandoffs = mutableMapOf<String, ActorHistoricalSavedHandoff>()

    @Synchronized internal fun preparePersonalActor(peerId: String, publicKey: String, runId: String,
        startWire: JsonObject? = null): PersonalActorHandle =
        synchronized(Ablage.SCHREIBSPERRE) {
            val channel = checkNotNull(activeChannel) { "actor_source_changed" }
            val revision = checkNotNull(currentActorSource(peerId, publicKey, channel, pairingGeneration)) { "actor_source_changed" }
            reapPersonalActors()
            check(pendingScopedSync == null && !queue.hasActiveScopedRun(peerId)) { "actor_busy" }
            val peer = checkNotNull(safePeer()?.takeIf { it.device_id == peerId && it.static_public == publicKey })
            val handle = personalActorJournal.create(peerId, publicKey, revision, runId)
            personalActorHandles[runId] = handle
            personalActorWork.add(runId)
            personalActorKeys[runId] = publicKey
            try {
                personalActorJournal.withActive(handle) {
                    if (startWire != null) personalActorJournal.putWire(handle, startWire)
                    check(enqueuePersonalSync(peer, "manual", runId, true)) { "actor_busy" }
                }
                handle
            } catch (error: Exception) {
                try { stopPersonalActor(handle) } catch (cleanup: Exception) { error.addSuppressed(cleanup) }
                throw error
            }
        }

    @Synchronized internal fun stopPersonalActor(handle: PersonalActorHandle) = synchronized(Ablage.SCHREIBSPERRE) {
        personalActorJournal.retire(handle) { stopActorRunAndPrivateStaging(handle.peerId, handle.runId) }
        personalActorWork.remove(handle.runId)
        personalActorReportReceipts.remove(handle.runId)
        personalActorCompletions.remove(handle.runId)
        personalActorTransports.remove(handle.runId)
        personalActorBooks.remove(handle.runId)
        personalActorTargetOrigins.remove(handle.runId)?.clear()
        personalActorHistoricalHandoffs.remove(handle.runId)
        if (pendingScopedSync?.let { it.actorRun && it.deviceId == handle.peerId && it.correlatedRunId == handle.runId } == true)
            pendingScopedSync = null
    }

    @Synchronized private fun retireInvalidPersonalActors() {
        personalActorWork.toList().forEach { run ->
            val handle = personalActorHandles[run] ?: return@forEach
            if (runCatching { personalActorJournal.withActive(handle) {} }.isFailure) {
                // A lost source already prevents work. Retain the owner for maintenance retry on I/O failure.
                runCatching { stopPersonalActor(handle) }
            }
        }
        // An ordinary completion has retired data ownership but still needs its original channel.
        personalActorCompletions.toMap().forEach { (run, completion) ->
            if (!completion.completed && run !in personalActorHistoricalHandoffs &&
                personalActorTransports[run] !== activeChannel)
                personalActorHandles[run]?.let { handle -> runCatching { stopPersonalActor(handle) } }
        }
        personalActorHistoricalHandoffs.values.toList().forEach { saved ->
            if (personalActorCompletions[saved.handle.runId]?.completed != true &&
                currentActorCompletionAuthority(saved.handle.peerId, saved.publicKey, saved.channel, saved.generation) == null)
                runCatching { stopPersonalActor(saved.handle) }
        }
    }

    @Synchronized private fun reapPersonalActors() {
        personalActorJournal.reapInactive { peer, run -> stopActorRunAndPrivateStaging(peer, run) }.forEach { (peer, run) ->
            personalActorWork.remove(run); personalActorHandles.remove(run)
            personalActorReportReceipts.remove(run)
            personalActorCompletions.remove(run)
            personalActorKeys.remove(run); personalActorTransports.remove(run)
            personalActorBooks.remove(run)
            personalActorTargetOrigins.remove(run)?.clear()
            personalActorHistoricalHandoffs.remove(run)
            if (pendingScopedSync?.let { it.actorRun && it.deviceId == peer && it.correlatedRunId == run } == true)
                pendingScopedSync = null
        }
    }
    private fun stopActorRunAndPrivateStaging(peer: String, run: String) {
        queue.stopCurrentActorRun(peer, run)
        queue.purgePersonal(PersonalSyncActor.storagePeer(run))
    }

    /** Native review only. Public tools/producers remain disabled. Data ownership
     * is retired before the actual one-save, outside any outer withActive block. */
    @Synchronized internal fun commitPersonalActorDeletionReview(handle: PersonalActorHandle, choices: Map<String, String>): String =
        synchronized(Ablage.SCHREIBSPERRE) {
            require(personalActorHandles[handle.runId] === handle)
            val run = handle.runId
            val documents = Ablage.hole(context)
            personalActorCompletions[run]?.let { pending ->
                require(pending.choices == choices && !pending.completed) { "actor_completion_review_changed" }
                require(documents.personalActorSavedBookState() == pending.savedBook) { "actor_phone_book_changed" }
                if (!pending.ledgerReady) {
                    require(pending.guard.validator("read", null) == true) { "actor_completion_not_ready" }
                    require(queue.commitActorDeletionIntents(run, pending.intents)) { "actor_intent_ledger_changed" }
                    pending.ledgerReady = true
                }
                return@synchronized "completion"
            }
            val receipt = requireNotNull(actorDataReportReceipt(handle)) { "actor_data_report_ack_required" }
            val channel = requireNotNull(personalActorTransports[run])
            val publicKey = requireNotNull(personalActorKeys[run])
            val generation = pairingGeneration
            val peer = requireNotNull(safePeer()).also {
                require(it.device_id == handle.peerId && it.static_public == publicKey &&
                    it.personal_deletions_sync_granted && it.remote_personal_deletions_sync_granted &&
                    commonValues(it)?.get("skip_deletions") == JsonPrimitive(false) &&
                    commonValues(it)?.get("content_mode") != JsonPrimitive("phone_import")) { "actor_deletions_not_granted" }
            }
            val session = requireNotNull(noteSessions[channel])
            val before = requireNotNull(session.localContentScope)
            val authority = requireNotNull(currentActorCompletionAuthority(peer.device_id, publicKey, channel, generation))
            val retained = documents.bestand.value
            val intents = queue.actorDeletionIntents(run)
            require(intents.isNotEmpty() && intents.all { it.string("kind") in setOf("personal_sync.deletion_proposals", "personal_sync.deletion_decision") }) {
                "actor_deletion_intent_required"
            }
            val incomingProposalIntents = intents.filter { it.string("kind") == "personal_sync.deletion_proposals" }
            val incomingDecisionIntents = intents.filter { it.string("kind") == "personal_sync.deletion_decision" }
            val outgoing = if (incomingDecisionIntents.isNotEmpty()) queue.actorDeletionIntents(run, true) else emptyList()
            require(incomingDecisionIntents.isEmpty() || outgoing.isNotEmpty()) { "actor_outgoing_target_proof_required" }
            val proposalIntents = incomingProposalIntents + outgoing
            require(proposalIntents.isNotEmpty() && proposalIntents.all { it.string("kind") == "personal_sync.deletion_proposals" }) {
                "actor_outgoing_target_proof_required"
            }
            val decoded = proposalIntents.flatMap { PersonalSyncProtokoll.decodeDeletionProposals(it.getValue("body") as JsonObject) }
            val localReview = incomingProposalIntents.flatMap { PersonalSyncProtokoll.decodeDeletionProposals(it.getValue("body").jsonObject) }
            val nativeOutgoing = outgoing.flatMap { PersonalSyncProtokoll.decodeDeletionProposals(it.getValue("body").jsonObject) }
            for (batch in proposalIntents.groupBy { it.getValue("body").jsonObject.string("proposal_batch_id") }.values) {
                val bodies = batch.map { it.getValue("body").jsonObject }.sortedBy { it.long("sequence") }
                require(bodies.map { it.long("sequence") } == bodies.indices.map { it.toLong() } &&
                    bodies.map { it["last"] == JsonPrimitive(true) } == bodies.indices.map { it == bodies.lastIndex }) { "actor_deletion_batch_incomplete" }
            }
            require(decoded.size in 1..256 && decoded.map { it.proposalId }.distinct().size == decoded.size &&
                decoded.map { Triple(it.kind, it.id, it.parentId) }.distinct().size == decoded.size &&
                choices.keys == localReview.map { it.proposalId }.toSet() &&
                choices.values.all { it in setOf("delete", "restore") }) {
                "actor_deletion_review_required"
            }
            val incoming = incomingDecisionIntents.flatMap { wire ->
                val body = wire.getValue("body").jsonObject
                PersonalSyncProtokoll.decodeDeletionDecisions(body).map {
                    AppliedPersonalDecision(it.proposalId, it.decision, it.expectedClock, body.string("decision_id"))
                }
            }
            if (incomingDecisionIntents.isNotEmpty()) {
                val native = nativeOutgoing.associateBy { it.proposalId }
                require(incoming.size == native.size && incoming.map { it.proposal_id }.toSet() == native.keys &&
                    incoming.map { it.proposal_id }.distinct().size == incoming.size &&
                    incoming.all { native[it.proposal_id]?.clock == it.expected_clock }) { "actor_decision_clock_changed" }
                // Retain the actual encrypted received frames before retiring
                // data ownership. Their semantic envelope must match the ledger.
                for (intent in incomingDecisionIntents) {
                    val actual = personalActorJournal.readWire(handle, intent.string("message_id"))
                    var semantic = PersonalSyncActor.unwrap(actual.getValue("body").jsonObject)
                    if (semantic.first == PhoneContentScope.DATA_KIND) semantic = PhoneContentScope.unwrap(semantic.second, before)
                    require(semantic.first == "personal_sync.deletion_decision" && semantic.second == intent["body"]) { "actor_decision_envelope_changed" }
                }
            }
            val proposals = localReview.map { value -> PersonalDeletionProposal(run, value.proposalId, value.kind, value.id,
                value.parentId, value.clock, value.priorHash, value.deletedMs, value.label, peer.device_id) }
            val decisions = proposals.map { AppliedPersonalDecision(it.proposal_id, choices.getValue(it.proposal_id), it.clock, UUID.randomUUID().toString()) }
            val targets = JsonArray(proposalIntents.flatMap { (it.getValue("body") as JsonObject).getValue("proposals").jsonArray }
                .map { JsonObject(it.jsonObject.filterKeys { key -> key !in setOf("deleted_ms", "label") }) })
            val localDecisionBodies = decisions.map { value -> buildJsonObject {
                put("format", 1); put("run_id", run); put("decision_id", value.decision_id)
                put("decisions", buildJsonArray { add(buildJsonObject {
                    put("proposal_id", value.proposal_id); put("decision", value.decision)
                    put("expected_clock", JsonArray(value.expected_clock.map { buildJsonObject {
                        put("actor_id", it.actor_id); put("counter", it.counter) } }))
                }) })
            } }
            val decisionBodies = localDecisionBodies + incomingDecisionIntents.map { it.getValue("body").jsonObject }
            val allDecisions = JsonArray(decisionBodies.flatMap { it.getValue("decisions").jsonArray })
            val members = PersonalSyncActor.completionMembers(run, before, targets, allDecisions)
            fun selection(value: JsonObject) = PersonalContentSelection(
                value.getValue("notes").jsonArray.map { it.jsonPrimitive.content }.toSet(),
                value.getValue("tasks").jsonArray.map { it.jsonPrimitive.content }.toSet())
            val beforeSelection = selection(before.getValue("members").jsonObject)
            val afterSelection = selection(members)
            val preview = PersonalSync.prepareActorDeletion(retained, peer.device_id, run, proposals, decisions, incoming)
            require(preview.second == "applied" && PersonalSync.livePersonalContent(preview.first) == afterSelection) { "actor_deletion_conflict" }
            val policy = requireNotNull(queue.personalRunPolicy(peer.device_id, run))
            var terminal: ActorDeletionCompletion? = null
            val nativeGuard: (String, JsonObject?) -> Boolean? = { operation, wire ->
                val saved = terminal
                if (saved != null) {
                    if (saved.ledgerReady) saved.guard.validator(operation, wire) else null
                } else if (operation == "begin") {
                    documents.bestand.value === retained && documents.personalActorSavedBookState() == receipt["saved_book"] &&
                        currentActorCompletionAuthority(peer.device_id, publicKey, channel, generation) == authority &&
                        noteSessions[channel]?.localContentScope == before
                } else null
            }
            try {
                val frames = localDecisionBodies.map { queue.queueDeletionDecision(peer.device_id, it, policy) } +
                    incomingDecisionIntents.map { PersonalSyncActor.wireMessage(it, run) }
                val ownAcknowledgments = incomingDecisionIntents.map { TelefonNachrichten.message(PersonalSyncActor.ACK_KIND,
                    PersonalSyncActor.ack(run, it.string("message_id")), 60000) }
                personalActorJournal.beginCompletion(handle, nativeGuard)
                personalActorWork.remove(run)
                io.gitlab.maik3531.magnolienotes.journal.AndroidJournal.hole(context).appSnapshot("pre-sync-note")
                require(documents.personalSyncApplyActorDeletionOnce(peer.device_id, run, "${peer.device_id}:$run:actor-deletions",
                    retained, beforeSelection, afterSelection, proposals, decisions, incoming) == "applied") { "actor_deletion_conflict" }
                personalActorBooks[run] = documents.bestand.value
                val witness = requireNotNull(documents.personalActorSavedBookState())
                val guard = PersonalActorDecisionCompletion(run, targets, frames,
                    { currentActorCompletionAuthority(peer.device_id, publicKey, channel, generation) },
                    { if (currentActorCompletionAuthority(peer.device_id, publicKey, channel, generation) == null) null else noteSessions[channel]?.localContentScope },
                    { Ablage.hole(context).personalActorSavedBookState() }, { personalActorJournal.readCompletionControls(handle) }, before, authority,
                    nativeSentAcknowledgments = ownAcknowledgments)
                val saved = ActorDeletionCompletion(choices.toMap(), intents, witness, members, guard)
                saved.ownAcknowledgments = ownAcknowledgments
                terminal = saved
                personalActorCompletions[run] = saved
                // A failed ledger transaction keeps the saved native ticket but
                // cannot dispatch metadata. Exact retry never repeats the save.
                saved.ledgerReady = runCatching { queue.commitActorDeletionIntents(run, intents) }.getOrDefault(false)
                queueContentScope(peer, session)
                if (saved.ledgerReady) "completion" else "metadata_pending"
            } catch (error: Exception) {
                if (terminal == null) stopPersonalActor(handle)
                throw error
            }
        }
    /** First private historical save lane: exact locally available own pending
     * note/task restores only. No public tool/wire entry or mixed readiness. */
    @Synchronized internal fun commitHistoricalActorTargetReview(handle: PersonalActorHandle,
        expectedRevision: String, choices: List<JsonObject>): String = synchronized(Ablage.SCHREIBSPERRE) {
        require(Regex("[a-f0-9]{64}").matches(expectedRevision))
        val copied = choices.map { TelefonKanonisch.json.parseToJsonElement(it.toString()).jsonObject }
        val choiceHash = PersonalSync.hash(buildJsonObject { put("choices", JsonArray(copied.sortedBy { it.string("proposal_id") })) })
        val run = handle.runId; val documents = Ablage.hole(context)
        personalActorHistoricalHandoffs[run]?.let { saved ->
            val pending = checkNotNull(personalActorCompletions[run])
            check(saved.handle === handle && saved.reviewRevision == expectedRevision && saved.choiceHash == choiceHash && !pending.completed) {
                "actor_completion_review_changed"
            }
            personalActorJournal.readCompletionControls(handle)
            return@synchronized "completion"
        }
        val view = reviewPersonalActorIncomingTargets(handle)
        check(view.string("revision") == expectedRevision) { "actor_target_review_revision_changed" }
        val draft = reviewPersonalActorIncomingTargets(handle, expectedRevision, copied)
        val frames = readPersonalActorIncomingTargetFrames(handle)
        check(queue.actorDeletionIntents(run).isEmpty() && queue.actorDeletionIntents(run, true).isEmpty()) {
            "actor_historical_mixed_group_not_ready"
        }
        val (dataSource, scope) = personalActorTargetOriginCurrent(handle)
        val channel = checkNotNull(personalActorTransports[run]); val publicKey = checkNotNull(personalActorKeys[run]); val generation = pairingGeneration
        val peer = checkNotNull(safePeer())
        check(commonValues(peer)?.get("content_mode") != JsonPrimitive("phone_import")) { "actor_deletions_not_granted" }
        val session = checkNotNull(noteSessions[channel])
        val authority = checkNotNull(currentActorCompletionAuthority(peer.device_id, publicKey, channel, generation))
        val savedBefore = checkNotNull(documents.personalActorSavedBookState())
        var retainedBefore: Bestand? = documents.bestand.value
        var retainedDocuments: Ablage? = documents
        val proposals = frames.flatMap { wire -> PersonalSyncProtokoll.decodeDeletionProposals(PersonalSyncActor.unwrap(wire.getValue("body").jsonObject).second) }
            .map { PersonalDeletionProposal(run, it.proposalId, it.kind, it.id, it.parentId, it.clock, it.priorHash, it.deletedMs, it.label, peer.device_id) }
        val decisions = draft.getValue("decisions").jsonArray.map { raw ->
            val decision = raw.jsonObject; val proposal = proposals.single { it.proposal_id == decision.string("proposal_id") }
            AppliedPersonalDecision(proposal.proposal_id, decision.string("decision"), proposal.clock, UUID.randomUUID().toString())
        }
        val beforeSelection = PersonalContentSelection(scope.getValue("members").jsonObject.getValue("notes").jsonArray.map { it.jsonPrimitive.content }.toSet(),
            scope.getValue("members").jsonObject.getValue("tasks").jsonArray.map { it.jsonPrimitive.content }.toSet())
        val claim = PersonalHistoricalRestoreClaim.prepare(peer.device_id, run, checkNotNull(retainedBefore), savedBefore, beforeSelection, proposals, decisions)
        val targets = view.getValue("targets").jsonArray
        val decisionBodies = decisions.map { decision -> buildJsonObject {
            put("format", 1); put("run_id", run); put("decision_id", decision.decision_id)
            put("decisions", JsonArray(listOf(buildJsonObject {
                put("proposal_id", decision.proposal_id); put("decision", decision.decision)
                put("expected_clock", JsonArray(decision.expected_clock.map { buildJsonObject { put("actor_id", it.actor_id); put("counter", it.counter) } }))
            })))
        } }
        val expectedMembers = PersonalSyncActor.historicalCompletionMembers(run, scope, targets,
            JsonArray(decisionBodies.flatMap { it.getValue("decisions").jsonArray }), targets)
        check(expectedMembers == scope["members"])
        val originalHashes = frames.associate { it.string("message_id") to PersonalSync.hash(it) }
        val origin = checkNotNull(personalActorTargetOrigins[run])
        var terminal: ActorDeletionCompletion? = null
        val nativeGuard: (String, JsonObject?) -> Boolean? = { operation, wire ->
            val completedSave = terminal
            if (completedSave != null) {
                if (operation == "save") false else completedSave.guard.validator(operation, wire)
            } else if (operation in setOf("begin", "save")) {
                val actual = retainedDocuments
                actual != null && Ablage.hole(context) === actual && actual.bestand.value === retainedBefore && actual.personalActorSavedBookState() == savedBefore &&
                    currentActorCompletionAuthority(peer.device_id, publicKey, channel, generation) == authority &&
                    noteSessions[channel]?.localContentScope == scope && personalActorTargetOrigins[run] === origin &&
                    origin.read(dataSource, scope, System.currentTimeMillis(), android.os.SystemClock.elapsedRealtime())
                        .associate { it.string("message_id") to PersonalSync.hash(it) } == originalHashes
            } else null
        }
        try {
            val policy = checkNotNull(queue.personalRunPolicy(peer.device_id, run))
            val queued = decisionBodies.map { queue.queueDeletionDecision(peer.device_id, it, policy) }
            personalActorJournal.beginCompletion(handle, nativeGuard)
            personalActorWork.remove(run)
            io.gitlab.maik3531.magnolienotes.journal.AndroidJournal.hole(context).appSnapshot("pre-sync-note")
            check(documents.personalSyncApplyHistoricalRestoreClaim(claim) { personalActorJournal.checkHistoricalSave(handle) } == "applied") {
                "actor_historical_save_changed"
            }
            val witness = checkNotNull(documents.personalActorSavedBookState())
            check(Ablage.hole(context) === documents && witness["book_source"] == savedBefore["book_source"] && witness.getValue("sequence").jsonPrimitive.long ==
                savedBefore.getValue("sequence").jsonPrimitive.long + 1 && PersonalSync.livePersonalContent(documents.bestand.value) == claim.afterLive) {
                "actor_historical_saved_live_delta_changed"
            }
            personalActorHistoricalHandoffs[run] = ActorHistoricalSavedHandoff(handle, publicKey, channel, generation, scope,
                claim.beforeLive, claim.afterLive, witness, authority, expectedRevision, choiceHash, draft.string("choice_revision"), originalHashes)
            retainedBefore = null // No captured pre-save book survives the native handoff.
            retainedDocuments = null
            personalActorBooks[run] = documents.bestand.value
            val guard = PersonalActorDecisionCompletion(run, targets, queued,
                { currentActorCompletionAuthority(peer.device_id, publicKey, channel, generation) },
                { if (currentActorCompletionAuthority(peer.device_id, publicKey, channel, generation) == null) null else noteSessions[channel]?.localContentScope },
                { Ablage.hole(context).personalActorSavedBookState() }, { personalActorJournal.readCompletionControls(handle) }, scope, authority,
                nativeHistoricalTargets = targets)
            val pending = ActorDeletionCompletion(decisions.associate { it.proposal_id to it.decision }, emptyList(), witness, expectedMembers, guard)
            pending.ledgerReady = true
            terminal = pending; personalActorCompletions[run] = pending
            personalActorTargetOrigins.remove(run)?.clear()
            personalActorJournal.readCompletionControls(handle)
            "completion"
        } catch (error: Exception) {
            if (terminal == null) runCatching { stopPersonalActor(handle) }.exceptionOrNull()?.let(error::addSuppressed)
            // A real save with a later failure is never reported as rollback or
            // repeated blindly. The closed owner cannot send success metadata.
            throw error
        }
    }

    private val sharedActor by lazy { storage.identity(Build.MODEL.orEmpty()).let { (identity, secret) ->
        secret.fill(0); identity.device_id } }
    internal var sharedLocalCapabilities: () -> Map<String, TelefonCapability> = {
        TelefonCapabilities.phase1(fileHandlersReady = nativeGalleryHandlersReady, videoHandlersReady = nativeGalleryVideoHandlersReady)
    }
    private val sharedPreferences by lazy { queue.sharedSettingsStorage({
        safePeer()?.takeIf { it.state == "paired" }?.let { SharedSettingsBinding(sharedActor, it.device_id, it.static_public) }
    }, { !Ablage.hole(context).synchronisationsSchreibbar() }) }
    private data class ScopedSyncIntent(val deviceId: String, val publicKey: String, val trigger: String, val deadline: Long,
                                      val correlatedRunId: String? = null, val actorRun: Boolean = false,
                                      val connectionChannel: TelefonSecureChannel? = null)
    private var pendingScopedSync: ScopedSyncIntent? = null
    private val scopedWakeup = AtomicBoolean(false)

    private fun sharedBinding(peer: TelefonPeer) = SharedSettingsBinding(sharedActor, peer.device_id, peer.static_public)

    private val mediaSessions = java.util.IdentityHashMap<TelefonSecureChannel, MediaSyncTransport>()
    private val nativePcVideoReceiveChecked = BuildConfig.PRIVATE_PC_VIDEO_RECEIVE
    private val nativePcImageBatchChecked = BuildConfig.PRIVATE_PC_IMAGE_BATCH_RECEIVE
    private val nativePcMixedChecked = BuildConfig.PRIVATE_PC_MIXED_PREFLIGHT
    private val privatePcReceiveChecked get() = nativePcVideoReceiveChecked || nativePcImageBatchChecked
    @Volatile private var nativeMediaSupportChecked = privatePcReceiveChecked
    private val mediaSupportReaders = java.util.IdentityHashMap<TelefonSecureChannel, MediaSupportReader>()
    private val mediaSupportControls = setOf("capabilities.update", "grants.update", "personal_sync.settings")

    private class MediaSupportReader(val pipe: TelefonTcpRoehre, val generation: Long, val peerId: String,
        val publicKey: String) {
        val controls = mutableMapOf<String, JsonObject>() // Werk monitor; only successfully written ACKs.
        val equivalentPending = mutableMapOf<String, JsonObject>() // Validated, but ACK output is not confirmed.
        var epoch: String? = null
        var attempt: NativeMediaSupportAttempt? = null
        @Volatile var imageBatch: NativeMediaSupportAttempt? = null
        var settings: NativeMediaSettingsLane? = null

        fun retire() {
            imageBatch?.close()
            attempt?.close()
        }
    }

    @Synchronized private fun observeMediaSupportControl(sessionPeer: TelefonPeer, message: JsonObject, reply: JsonObject,
        channel: TelefonSecureChannel, generation: Long, written: Boolean) {
        if (!nativeMediaSupportChecked || !nativeGalleryHandlersReady) return
        val kind = (message["kind"] as? JsonPrimitive)?.content ?: return
        if (kind !in mediaSupportControls || reply["type"] != JsonPrimitive("ack") ||
            reply["message_id"] != message["message_id"] || reply["error"] != JsonPrimitive("none") ||
            reply["status"] !in setOf(JsonPrimitive("accepted"), JsonPrimitive("duplicate"))) return
        val (transport, original) = activeTransport ?: return
        val pipe = original as? TelefonTcpRoehre ?: return
        if (transport != TelefonTransportArt.WIFI || !sessionTransportAktuell(channel, generation, establishedOnly = false) ||
            System.currentTimeMillis() >= message.long("expires_ms") || !queue.receivedMatches(sessionPeer.device_id, message)) return
        val peer = safePeer()?.takeIf { it.device_id == sessionPeer.device_id && it.static_public == sessionPeer.static_public } ?: return
        val body = message["body"] as? JsonObject ?: return
        val reader = mediaSupportReaders.getOrPut(channel) { MediaSupportReader(pipe, generation, peer.device_id, peer.static_public) }
        if (reader.pipe !== pipe || reader.generation != generation || reader.peerId != peer.device_id ||
            reader.publicKey != peer.static_public) { reader.retire(); return }
        val previous = reader.controls[kind]
        val current = when (kind) {
            "capabilities.update" -> body.long("revision") == peer.remote_capabilities_revision
            "grants.update" -> body.long("revision") == peer.remote_grants_revision
            // Legacy personal sync retains remote_own_device after pairing.
            // A validated false on the wire still withdraws this separate lane.
            else -> body["own_device"] == JsonPrimitive(false) ||
                body["own_device"] == JsonPrimitive(true) && peer.remote_own_device &&
                (reply["status"] != JsonPrimitive("duplicate") || previous == null || previous == message)
        }
        if (!current) return // A replay of a superseded control is not a new witness.
        val previousBody = previous?.get("body") as? JsonObject
        val equivalentRefresh = (kind == "capabilities.update" || kind == "grants.update") && previousBody != null &&
            previousBody.long("revision") < body.long("revision") && (previousBody - "revision") == (body - "revision")
        if (!written && equivalentRefresh) reader.equivalentPending[kind] = message
        else if (written || previous != message) reader.equivalentPending.remove(kind)
        if (previous != message && !equivalentRefresh) {
            reader.controls.remove(kind)
            reader.retire() // Sticky, before the acknowledgement can fail or block.
        }
        if (written) reader.controls[kind] = message
    }

    private fun MediaSupportReader.hasAcknowledgedMediaControl(kind: String, revision: Long): Boolean {
        val acknowledged = controls[kind]?.get("body")?.jsonObject?.long("revision") ?: return false
        if (acknowledged == revision) return true
        val pending = equivalentPending[kind] ?: return false
        return acknowledged < revision && pending["body"]?.jsonObject?.long("revision") == revision &&
            System.currentTimeMillis() < pending.long("expires_ms")
    }

    @Synchronized private fun mediaSupportReaderCurrent(reader: MediaSupportReader, channel: TelefonSecureChannel,
        peer: TelefonPeer): Boolean = nativeMediaSupportChecked && nativeGalleryHandlersReady &&
        sessionTransportAktuell(channel, reader.generation) && activeTransport?.first == TelefonTransportArt.WIFI &&
        activeTransport?.second === reader.pipe && fileChannelIdentities.containsKey(channel) &&
        peer.device_id == reader.peerId && peer.static_public == reader.publicKey && storage.personalOwnDevice() &&
        peer.remote_device_status_available && DeviceFileControl.DISCOVERY_VERSION in peer.remote_device_status_versions &&
        reader.hasAcknowledgedMediaControl("capabilities.update", peer.remote_capabilities_revision) &&
        reader.hasAcknowledgedMediaControl("grants.update", peer.remote_grants_revision) &&
        reader.controls["personal_sync.settings"]?.get("body")?.jsonObject?.get("own_device") == JsonPrimitive(true) &&
        NativeFilePairingAuthority.currentEpoch(peer)?.let { reader.epoch == null || it == reader.epoch } == true

    private fun beginMediaSupport(sessionPeer: TelefonPeer, channel: TelefonSecureChannel, generation: Long,
        feature: String = NativeMediaSupportAttempt.SHARED_SETTINGS): NativeMediaSupportAttempt? {
        val attempt = synchronized(this) {
            val reader = mediaSupportReaders[channel] ?: return null
            val peer = safePeer() ?: return null
            if (reader.generation != generation || sessionPeer.device_id != peer.device_id || sessionPeer.static_public != peer.static_public ||
                !mediaSupportReaderCurrent(reader, channel, peer)) { reader.retire(); return null }
            val settings = if (feature == NativeMediaSupportAttempt.PC_IMAGE_BATCH) {
                if (!nativePcImageBatchChecked || Build.VERSION.SDK_INT < 30 ||
                    MediaSyncSettings.DISCOVERY_VERSION in peer.remote_device_status_versions) return null
                reader.attempt?.takeIf { it.supports(channel) } ?: return null
            } else null
            (if (settings == null) reader.attempt else reader.imageBatch)?.let { return it } // Never renew on the original parent.
            reader.epoch = NativeFilePairingAuthority.currentEpoch(peer)
            NativeMediaSupportAttempt(channel, reader.pipe, {
                // The writer gate must not acquire Werk or access storage. The
                // reader retires before changed controls are written; teardown
                // and original pipe/generation checks also guard the write.
                nativeMediaSupportChecked && nativeGalleryHandlersReady && serviceRunning && pairingGeneration == generation &&
                    activeChannel === channel && activeTransport?.second === reader.pipe &&
                    (settings == null || nativePcImageBatchChecked && settings.supports(channel))
            }, feature = feature).also {
                if (settings == null) reader.attempt = it else reader.imageBatch = it
            }
        }
        attempt.send()
        return attempt
    }

    internal fun receiveMediaSupportAck(sessionPeer: TelefonPeer, channel: TelefonSecureChannel, generation: Long,
        payload: JsonObject): Boolean {
        val attempt = synchronized(this) {
            val reader = mediaSupportReaders[channel] ?: return false
            listOfNotNull(reader.attempt, reader.imageBatch).firstOrNull { it.ownsAck(channel, payload) }
        } ?: return false
        if (beginMediaSupport(sessionPeer, channel, generation, attempt.feature) === attempt)
            receiveMediaSupportFrame(sessionPeer, channel, generation, attempt, payload)
        return true
    }

    private fun receiveMediaSupportFrame(sessionPeer: TelefonPeer, channel: TelefonSecureChannel, generation: Long,
        attempt: NativeMediaSupportAttempt, payload: JsonObject) {
        if (!attempt.receive(channel, payload) || !attempt.supports(channel)) return
        if (attempt.feature == NativeMediaSupportAttempt.SHARED_SETTINGS && nativePcImageBatchChecked)
            beginMediaSupport(sessionPeer, channel, generation, NativeMediaSupportAttempt.PC_IMAGE_BATCH)
        if (privatePcReceiveChecked) refreshMediaPreferenceState()
    }

    @Synchronized private fun privateMediaSettings(channel: TelefonSecureChannel): NativeMediaSettingsLane? {
        val reader = mediaSupportReaders[channel] ?: return null
        val attempt = reader.attempt ?: return null
        val binding = currentMediaBinding() ?: return null
        // An existing legacy composition must never be replaced by discovery.
        val peer = safePeer() ?: return null
        if (MediaSyncSettings.DISCOVERY_VERSION in peer.remote_device_status_versions) return null
        if (!privateMediaSettingsCurrent(reader, attempt, channel, binding)) return null
        return reader.settings ?: NativeMediaSettingsLane(binding, mediaPreferences,
            ready = { privateMediaSettingsCurrent(reader, attempt, channel, binding) },
            originalLive = { attempt.supports(channel) },
            write = { frame -> channel.sendEphemeral(frame, reader.pipe, {
                check(attempt.supports(channel)) { "media_shared_original_reader_retired" }
            }) }).also { reader.settings = it }
    }

    @Synchronized private fun privateMediaSettingsCurrent(reader: MediaSupportReader, attempt: NativeMediaSupportAttempt,
        channel: TelefonSecureChannel, binding: MediaSettingsBinding): Boolean {
        val peer = safePeer() ?: return false
        if (!mediaSupportReaderCurrent(reader, channel, peer) || currentMediaBinding() != binding) {
            attempt.close()
            return false
        }
        return attempt.supports(channel) && Ablage.hole(context).synchronisationsSchreibbar()
    }

    internal fun receivePrivateMediaSettingsAck(channel: TelefonSecureChannel, payload: JsonObject): Boolean {
        val settings = synchronized(this) { mediaSupportReaders[channel]?.settings }
        val handled = settings?.receiveAck(payload) == true
        if (handled && privatePcReceiveChecked) {
            retireChangedPrivatePcReceive(channel)
            refreshMediaPreferenceState()
        }
        return handled
    }

    private fun retireChangedPrivatePcReceive(channel: TelefonSecureChannel) {
        if (!privatePcReceiveChecked) return
        val owner = synchronized(this) { galleryFileConnection?.takeIf { it.channel === channel } }
        owner?.retireChangedPrivatePcReceive()
    }

    @Synchronized private fun currentMediaBinding(): MediaSettingsBinding? {
        val channel = activeChannel ?: return null
        val identity = fileChannelIdentities[channel] ?: return null
        val peer = safePeer() ?: return null
        if (currentNativeFileTransportPeer(peer.device_id, peer.static_public, channel, pairingGeneration) == null) return null
        val epoch = NativeFilePairingAuthority.currentEpoch(peer) ?: return null
        val peerKey = java.security.MessageDigest.getInstance("SHA-256").digest(TelefonKrypto.b64(peer.static_public, 32))
            .joinToString("") { "%02x".format(java.util.Locale.ROOT, it.toInt() and 255) }
        return MediaSettingsBinding(identity.deviceId, identity.identitySha256, peer.device_id, peerKey, epoch)
    }

    private val mediaPreferences by lazy { queue.mediaSettingsStorage(::currentMediaBinding,
        { !Ablage.hole(context).synchronisationsSchreibbar() }, ::legacyMediaProjection) }

    // No runtime, permission prompt or folder creation for a settings preview.
    // An existing protected source policy must be imported, never replaced by a
    // convenient fresh default merely because its old channel is closed.
    private fun legacyMediaProjection(binding: MediaSettingsBinding): JsonObject {
        val name = DeviceFileControl.digest("magnolie-native-gallery-directory-v1\u0000", JsonArray(listOf(
            JsonPrimitive(binding.localActor), JsonPrimitive(binding.localKey), JsonPrimitive(binding.peerActor), JsonPrimitive(binding.peerKey))))
        val root = context.filesDir.toPath()
        check(root.toFile().canonicalFile.toPath() == root)
        val parent = root.resolve("native-file-sources-v1")
        val directory = parent.resolve(name)
        fun exists(path: java.nio.file.Path) = java.nio.file.Files.exists(path, java.nio.file.LinkOption.NOFOLLOW_LINKS)
        var result = MediaSyncSettings.create(binding.localActor)
        if (!exists(parent)) return result
        check(parent.toFile().canonicalFile.toPath() == parent && java.nio.file.Files.isDirectory(parent, java.nio.file.LinkOption.NOFOLLOW_LINKS))
        if (!exists(directory)) return result
        val saved = PhotoSourceJobIndex.openExisting(directory.toFile(), DeviceTransferProtection.fromExistingAndroidPhoneKey()).use { it.galleryPolicy() }
        check(!saved.repairPending) { "media_shared_legacy_policy_pending" }
        val policy = saved.policy ?: return result
        check(policy.receiverId == binding.peerActor && policy.receiverIdentitySha256 == binding.peerKey &&
            policy.pairingEpoch == binding.pairingEpoch) { "media_shared_legacy_binding_changed" }
        for ((field, value) in mapOf("enabled" to (policy.enabled || policy.videos?.enabled == true),
            "photos_enabled" to policy.enabled, "videos_enabled" to (policy.videos?.enabled == true)))
            result = MediaSyncSettings.change(result, binding.localActor, binding.peerActor, field, JsonPrimitive(value))
        return result
    }

    @Synchronized private fun mediaTransport(channel: TelefonSecureChannel): MediaSyncTransport? {
        val binding = currentMediaBinding() ?: return null
        if (activeChannel !== channel) return null
        return mediaSessions.getOrPut(channel) { MediaSyncTransport(binding, mediaPreferences, queue,
            changed = ::refreshMediaPreferenceState) { mediaSharedControlsReady(channel, binding) } }
    }

    @Synchronized private fun mediaSharedControlsReady(channel: TelefonSecureChannel, binding: MediaSettingsBinding): Boolean {
        val peer = safePeer()
        val session = noteSessions[channel]
        return currentMediaBinding() == binding && activeChannel === channel &&
            nativeFileOwnDecisions[channel]?.own == true &&
            session?.capabilitiesReceived == true && session.grantsReceived &&
            peer?.remote_device_status_available == true && MediaSyncSettings.DISCOVERY_VERSION in peer.remote_device_status_versions &&
            MediaSyncSettings.DISCOVERY_VERSION in sharedLocalCapabilities().getValue("device_status").versions &&
            Ablage.hole(context).synchronisationsSchreibbar()
    }

    // Called outside the Werk monitor: storage projection may inspect an
    // existing protected gallery index, whose native owners call back into Werk.
    internal fun refreshMediaPreferenceState() {
        val snapshot = synchronized(this) { activeChannel?.let { channel -> currentMediaBinding()?.let { channel to it } } }
        val privateSettings = if (privatePcReceiveChecked) snapshot?.let { privateMediaSettings(it.first) } else null
        if (snapshot == null || privateSettings == null && !mediaSharedControlsReady(snapshot.first, snapshot.second)) {
            synchronized(this) { clearMediaPreferenceState() }
            return
        }
        val (channel, binding) = snapshot
        val view = runCatching { mediaPreferences.view(binding) }
        val legacy = if (privateSettings == null) mediaTransport(channel) else null
        val matched = view.isSuccess && runCatching {
            (privateSettings ?: legacy)?.matched(view.getOrThrow().third) == true
        }.getOrDefault(false)
        val manual = legacy?.manualStatus()
        val owner = if (privateSettings != null && matched)
            synchronized(this) { galleryFileConnection?.takeIf { it.channel === channel } } else null
        val imageIntent = owner?.privatePcImageReceiveIntent()
        val videoIntent = owner?.privatePcVideoReceiveIntent()
        val receiveReady = owner != null && (imageIntent != null || videoIntent != null) &&
            runCatching { owner.runtime.receiveSetupReady() }.getOrDefault(false)
        synchronized(this) {
            if (currentMediaBinding() != binding ||
                (if (privateSettings == null) !mediaSharedControlsReady(channel, binding)
                else privateMediaSettings(channel) !== privateSettings)) return
            val current = view.getOrNull()
            _state.value = _state.value.copy(mediaPreferencesSupported = current != null, mediaPreferencesReady = matched,
                mediaPreferencesSettingsOnly = privateSettings != null,
                privatePcVideoReceiveReady = receiveReady && videoIntent != null && galleryFileConnection === owner &&
                    owner?.privatePcVideoReceiveIntent() === videoIntent,
                privatePcImageReceiveReady = receiveReady && imageIntent != null && galleryFileConnection === owner &&
                    owner?.privatePcImageReceiveIntent() === imageIntent,
                mediaPreferencesValues = current?.first, mediaPreferencesVersions = current?.second ?: emptyMap(),
                mediaManualBusy = manual?.first == true, mediaManualState = manual?.second.orEmpty(),
                error = view.exceptionOrNull()?.message ?: _state.value.error)
        }
    }

    internal fun changeMediaPreference(field: String, value: JsonElement, expectedVersion: String) {
        val snapshot = synchronized(this) { activeChannel?.let { channel -> currentMediaBinding()?.let { channel to it } } }
            ?: error("media_shared_peer_unavailable")
        val (channel, binding) = snapshot
        if (privatePcReceiveChecked) privateMediaSettings(channel)?.let { settings ->
            try { settings.change(field, value, expectedVersion) }
            finally {
                retireChangedPrivatePcReceive(channel)
                refreshMediaPreferenceState()
            }
            return
        }
        check(mediaSharedControlsReady(channel, binding)) { "media_shared_controls_unavailable" }
        val transport = mediaTransport(channel) ?: error("media_shared_peer_changed")
        transport.invalidate()
        try {
            mediaPreferences.change(binding, field, value, expectedVersion)
            check(mediaSharedControlsReady(channel, binding)) { "media_shared_peer_changed" }
            queue.removeKind(binding.peerActor, MediaSyncSettings.KIND)
            transport.queueSettings()
            // Only a control ping, never a personal-sync request or media job.
            synchronized(this) { safePeer() }?.let(::wakeScopedSync)
        } finally { refreshMediaPreferenceState() }
    }

    internal fun mediaSyncNow() {
        val channel = synchronized(this) { activeChannel } ?: error("media_shared_peer_unavailable")
        val transport = mediaTransport(channel) ?: error("media_shared_peer_unavailable")
        transport.startManual(channel::send)
    }

    internal suspend fun allowMediaReceiving(activity: androidx.activity.ComponentActivity,
        kind: GalleryMediaType): GalleryPhotoPolicySnapshot {
        val (connection, label, media) = synchronized(this) {
            val peer = safePeer() ?: DeviceFileControl.fail("gallery_incoming_current_owner_required")
            val current = galleryFileConnection?.takeUnless { it.isEnded }
                ?: DeviceFileControl.fail("file_control_native_handler_unavailable")
            if (activeChannel !== current.channel) DeviceFileControl.fail("gallery_incoming_foreign_connection")
            Triple(current, peer.display_name, current.mediaAgreement
                ?: DeviceFileControl.fail("gallery_incoming_current_intent_required"))
        }
        val documents = Ablage.hole(context)
        val privateIntent = if (media is NativeMediaSettingsLane) {
            connection.privatePcReceiveIntent(kind) ?: DeviceFileControl.fail("gallery_incoming_current_intent_required")
        } else null
        val book = NativeGalleryReceiveBookPermit.capture({ Ablage.hole(context) }) {
            Ablage.hole(context) === documents && documents.synchronisationsSchreibbar()
        }
        return NativeGalleryReceiveAction.request(activity, connection, label, kind, book) {
            if (!media.matched() || media.incomingIntentFor(kind) == null ||
                privateIntent != null && connection.privatePcReceiveIntent(kind) !== privateIntent)
                DeviceFileControl.fail("gallery_incoming_current_intent_required")
        }
    }

    internal suspend fun archivePublishedPcMedia(activity: androidx.activity.ComponentActivity,
        kind: GalleryMediaType): NativeGalleryArchiveEntry {
        val connection = synchronized(this) {
            val current = galleryFileConnection?.takeUnless { it.isEnded }
                ?: DeviceFileControl.fail("file_control_native_handler_unavailable")
            if (activeChannel !== current.channel) DeviceFileControl.fail("gallery_incoming_foreign_connection")
            current
        }
        val documents = Ablage.hole(context)
        fun unlocked() = Ablage.hole(context) === documents && documents.synchronisationsSchreibbar()
        val book = NativeGalleryReceiveBookPermit.capture({ Ablage.hole(context) }, ::unlocked)
        val archiveBook = NativeGalleryTrashBookPermit.capture(documents, ::unlocked)
        return NativeGalleryPcArchiveUiAction.request(activity, connection, kind, book, archiveBook)
    }

    private fun usesScopedContent(peer: TelefonPeer): Boolean =
        commonValues(peer)?.get("content_mode") == JsonPrimitive("phone_scope")

    private fun singleItemRun(peer: TelefonPeer, kind: String, body: JsonObject): Boolean {
        val request = if (kind == "personal_sync.request") body else
            (body["run_id"] as? JsonPrimitive)?.content?.let { queue.personalRun(peer.device_id, it) }
        return request?.get("send_item") is JsonObject
    }

    private fun usesCommonPreferences(peer: TelefonPeer) =
        peer.own_device && (SharedSyncSettings.supported(peer, sharedLocalCapabilities()) || queue.hasSharedSettings(peer.device_id))

    private fun commonValues(peer: TelefonPeer) = if (peer.state == "paired" && usesCommonPreferences(peer))
        sharedPreferences.read(sharedBinding(peer))?.let(SharedSyncSettings::effective) else null

    private fun automaticWifi(peer: TelefonPeer): Boolean = commonValues(peer)?.let {
        it["auto_mode"] == JsonPrimitive("wifi")
    } ?: storage.personalAutoWifi()

    private fun bilateralContentModules(peer: TelefonPeer): Set<String> = buildSet {
        if (peer.personal_notes_sync_granted && peer.remote_personal_notes_sync_granted) add("notes")
        if (peer.personal_tasks_sync_granted && peer.remote_personal_tasks_sync_granted) add("tasks")
    }

    private fun startAutomaticWifiRunIfDue(peer: TelefonPeer, documents: Ablage) {
        if (shouldStartPersonalSyncOnSecureWifi(TelefonTransportArt.WIFI, true, true, true, true, true,
                queue.hasActiveAutoRun(peer.device_id), System.currentTimeMillis(), storage.personalSyncLastAuto(),
                documents.personalSyncCounter(), storage.personalSyncLastCounter()))
            runCatching { enqueuePersonalSync(peer, "auto_wifi") }
    }

    private fun startPersonalSyncOnSecureWifi(expected: TelefonPeer, channel: TelefonSecureChannel, generation: Long) =
        peerEffect(expected, generation) { peer ->
            val session = noteSessions[channel] ?: return@peerEffect
            if (!sessionTransportAktuell(channel, generation) || activeTransport?.first != TelefonTransportArt.WIFI ||
                !automaticWifi(peer) || !peer.own_device || !peer.remote_own_device) return@peerEffect
            val modules = bilateralContentModules(peer)
            if (modules.isEmpty()) return@peerEffect
            val documents = Ablage.hole(context)
            val common = commonValues(peer)
            if (common != null) {
                val contentMode = common["content_mode"]?.jsonPrimitive?.content ?: return@peerEffect
                if (contentMode == "phone_scope" && modules != setOf("notes", "tasks")) return@peerEffect
                session.pendingSharedWifiStart = PersonalNoteSession.SharedWifiStart(contentMode, modules, documents.baum.value.syncEpoch)
            } else {
                documents.personalSyncSnapshot(modules, negotiatedPersonalFormat(peer, modules))
                startAutomaticWifiRunIfDue(peer, documents)
            }
        }

    private fun queueAutomaticSharedWifiSync(peer: TelefonPeer, channel: TelefonSecureChannel, generation: Long) {
        val session = noteSessions[channel] ?: return
        val start = session.pendingSharedWifiStart ?: return
        val common = commonValues(peer)
        val scoped = start.contentMode == "phone_scope"
        if (!sessionTransportAktuell(channel, generation) || activeTransport?.first != TelefonTransportArt.WIFI ||
            common?.get("auto_mode") != JsonPrimitive("wifi") || common["content_mode"] != JsonPrimitive(start.contentMode) ||
            !peer.own_device || !peer.remote_own_device || bilateralContentModules(peer) != start.modules ||
            scoped && session.contentScopeFailed) {
            session.pendingSharedWifiStart = null
            return
        }
        if (!noteModeReady(peer, session)) return
        if (scoped && (!contentScopeControlsReady(peer, session) || session.localContentScope == null)) return
        synchronized(Ablage.SCHREIBSPERRE) {
            val documents = Ablage.hole(context)
            if (documents.baum.value.syncEpoch != start.restoreEpoch) {
                session.pendingSharedWifiStart = null
                return
            }
            val format = negotiatedPersonalFormat(peer, start.modules)
            if (scoped) {
                val live = PersonalSync.livePersonalContent(documents.bestand.value)
                val parts = maxOf(1, (live.notes.size + live.tasks.size + 255) / 256)
                if (session.contentScopeSelection != live || session.contentScopeRestoreEpoch != documents.baum.value.syncEpoch ||
                    session.contentScopeAccepted != (0 until parts).toSet()) return
                documents.personalSyncScopedSnapshot(live, peer.device_id, format)
            } else {
                documents.personalSyncSnapshot(start.modules, format)
            }
            // A valid existing run continues. Heartbeats cannot repeat this
            // transition's decision after completion or after an unchanged sync.
            session.pendingSharedWifiStart = null
            startAutomaticWifiRunIfDue(peer, documents)
        }
    }

    private fun queueAutomaticConnectionSync(peer: TelefonPeer, channel: TelefonSecureChannel, generation: Long) {
        val session = noteSessions[channel] ?: return
        // The Organizer orders the same authenticated UUIDs. A tie has no owner.
        if (sharedActor >= peer.device_id || session.connectionAutoCommitted || pendingScopedSync != null ||
            activeChannel !== channel || !sessionTransportAktuell(channel, generation) ||
            !PersonalAutoSync.supported(peer, sharedLocalCapabilities()) ||
            !contentScopeControlsReady(peer, session) ||
            commonValues(peer)?.get("auto_mode") != JsonPrimitive("connection")) return
        val advertised = connectionAdvertisement(peer, session) ?: return
        if (connectionFormats(peer, listOf("notes", "tasks"), sharedLocalCapabilities(), advertised).isEmpty()) return
        val selection = session.contentScopeSelection ?: return
        val parts = maxOf(1, (selection.notes.size + selection.tasks.size + 255) / 256)
        if (session.contentScopeAccepted != (0 until parts).toSet()) return
        enqueuePersonalSync(peer, PersonalAutoSync.CONNECTION)
    }

    private fun sharedControlsReady(peer: TelefonPeer, session: PersonalNoteSession?) =
        SharedSyncSettings.controlsReady(peer, sharedLocalCapabilities(), session) &&
            Ablage.hole(context).synchronisationsSchreibbar()

    private fun queueSharedSettings(peer: TelefonPeer, session: PersonalNoteSession?) {
        if (!sharedControlsReady(peer, session)) return
        val body = sharedPreferences.read(sharedBinding(peer)) ?:
            sharedPreferences.initialize(sharedBinding(peer), initialCommonPreferences(peer))
        if (session?.sharedSent == body || queue.hasKind(peer.device_id, SharedSyncSettings.KIND)) return
        queue.queue(peer.device_id, SharedSyncSettings.KIND, body, 86_400_000)
    }

    private fun contentScopeControlsAuthorized(peer: TelefonPeer, session: PersonalNoteSession?): Boolean {
        if (session?.contentScopeFailed == true || !sharedControlsReady(peer, session) || !PhoneContentScope.supported(peer, sharedLocalCapabilities()) ||
            !peer.personal_notes_sync_granted || !peer.remote_personal_notes_sync_granted ||
            !peer.personal_tasks_sync_granted || !peer.remote_personal_tasks_sync_granted) return false
        return true
    }

    private fun contentScopeControlsReady(peer: TelefonPeer, session: PersonalNoteSession?): Boolean {
        if (!contentScopeControlsAuthorized(peer, session)) return false
        val settings = sharedPreferences.read(sharedBinding(peer)) ?: return false
        return session?.sharedSent == settings && session.sharedReceived == settings &&
            SharedSyncSettings.effective(settings)["content_mode"] == JsonPrimitive("phone_scope")
    }

    private fun connectionAdvertisement(peer: TelefonPeer, session: PersonalNoteSession): JsonObject? =
        session.connectionCapabilitiesSent?.takeIf { it.long("revision") == peer.capabilities_revision }

    private fun connectionFormats(peer: TelefonPeer, modules: List<String>, local: Map<String, TelefonCapability>,
                                  advertised: JsonObject): List<Int> {
        val items = advertised.getValue("items").jsonObject
        return listOf(3, 14).filter { format ->
            modules.all { module ->
                val kind = "personal_${module}_sync"
                val remote = if (module == "tasks") peer.remote_personal_tasks_sync_versions else peer.remote_personal_notes_sync_versions
                format in remote && local[kind]?.versions?.contains(format) == true &&
                    JsonPrimitive(format) in items.getValue(kind).jsonObject.getValue("versions").jsonArray
            }
        }
    }

    private fun fullConnectionRequestAuthority(peer: TelefonPeer, session: PersonalNoteSession, frame: JsonObject,
        outgoing: Boolean = false): String {
        pruefeEmpfang()
        val channel = checkNotNull(activeChannel)
        val transport = checkNotNull(activeTransport?.first)
        val now = System.currentTimeMillis()
        check(noteSessions[channel] === session && sessionTransportAktuell(channel, pairingGeneration) &&
            transport in setOf(TelefonTransportArt.WIFI, TelefonTransportArt.BLUETOOTH) &&
            sharedControlsReady(peer, session) && (if (outgoing) sharedActor < peer.device_id else peer.device_id < sharedActor))
        check(frame.string("kind") == PersonalSyncProtokoll.CONNECTION_DATA_KIND &&
            frame.long("created_ms") <= now && now < frame.long("expires_ms") &&
            frame.long("expires_ms") - frame.long("created_ms") <= 3_600_000L)
        val envelope = frame.getValue("body").jsonObject
        check(envelope.string("kind") == "personal_sync.request")
        val body = envelope.getValue("body").jsonObject
        val local = sharedLocalCapabilities()
        val advertised = checkNotNull(session.fullConnectionCapabilitiesSent?.takeIf { it.long("revision") == peer.capabilities_revision })
        val grants = checkNotNull(session.connectionGrantsSent?.takeIf { it.long("revision") == peer.grants_revision })
        check(personalSyncTransmissionAllowed(peer, "personal_sync.request", body))
        val modules = body.getValue("modules").jsonArray.map { it.jsonPrimitive.content }
        val required = setOf(PersonalAutoSync.VERSION, PersonalSyncProtokoll.CONNECTION_CONTENT_VERSION, body.long("format").toInt())
        val items = advertised.getValue("items").jsonObject
        val granted = grants.getValue("grants").jsonObject
        for (module in modules) {
            val name = "personal_${module}_sync"
            val wire = checkNotNull(items[name]).jsonObject
            val remote = if (module == "tasks") peer.remote_personal_tasks_sync_versions else peer.remote_personal_notes_sync_versions
            val available = if (module == "tasks") peer.remote_personal_tasks_sync_available else peer.remote_personal_notes_sync_available
            check(available && remote.containsAll(required) && local[name]?.available == true &&
                local[name]?.versions?.containsAll(required) == true && wire["available"] == JsonPrimitive(true) &&
                required.all { JsonPrimitive(it) in wire.getValue("versions").jsonArray } && granted[name] == JsonPrimitive(true))
        }
        val settings = checkNotNull(sharedPreferences.read(sharedBinding(peer)))
        val effective = SharedSyncSettings.effective(settings)
        val digest = envelope.string("settings_sha256")
        check(effective["auto_mode"] == JsonPrimitive("connection") && effective["content_mode"] == envelope["content_mode"] &&
            session.acknowledgedContentSettings == digest &&
            listOf(settings, session.sharedSent, session.sharedReceived).all {
                it != null && SharedSyncSettings.connectionContentHash(it) == digest
            })
        val restore = Ablage.hole(context).baum.value.syncEpoch
        return PersonalSync.hash(buildJsonObject {
            put("frame", JsonPrimitive(PersonalSync.hash(frame))); put("session", JsonPrimitive(session.actorSourceEpoch))
            put("peer", JsonPrimitive(peer.device_id)); put("peer_key", JsonPrimitive(peer.static_public))
            put("transport", JsonPrimitive(transport.name)); put("restore", JsonPrimitive(restore)); put("outgoing", JsonPrimitive(outgoing))
            put("revisions", JsonArray(listOf(pairingGeneration, lifecycleGeneration, peer.capabilities_revision,
                peer.grants_revision, peer.remote_capabilities_revision, peer.remote_grants_revision).map(::JsonPrimitive)))
        })
    }

    @Synchronized internal fun sendFullConnectionStart(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, frame: JsonObject) {
        TelefonNachrichten.validateHeader(frame, System.currentTimeMillis())
        PersonalSyncProtokoll.validateConnectionData(frame.getValue("body").jsonObject)
        peerEffect(expected, generation) { peer ->
            val session = checkNotNull(noteSessions[channel])
            check(activeChannel === channel)
            val authority = fullConnectionRequestAuthority(peer, session, frame, outgoing = true)
            val previous = session.outgoingContentStart
            check(if (previous == null) !session.connectionAutoCommitted else previous.frame == frame && previous.authority == authority)

            fun requireCurrent() {
                check(activeChannel === channel && fullConnectionRequestAuthority(peer, session, frame, outgoing = true) == authority)
            }

            empfangSchreiben {
                queue.stageConnectionContentRequest(sharedBinding(peer), sharedPreferences, frame, authority,
                    outgoing = true, requireCurrent = ::requireCurrent)
                session.connectionAutoCommitted = true
                if (previous == null) session.outgoingContentStart = PersonalNoteSession.OutgoingContentStart(frame, authority)
            }
            requireCurrent()
            channel.send(frame)
            checkNotNull(session.outgoingContentStart).written = true
        }
    }

    @Synchronized internal fun startAutomaticFullConnectionContent(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long): JsonObject? = peerEffect(expected, generation) { peer ->
        val session = noteSessions[channel] ?: return@peerEffect null
        val previous = session.outgoingContentStart
        if (sharedActor >= peer.device_id || activeChannel !== channel || !sessionTransportAktuell(channel, generation) ||
            pendingScopedSync != null || previous == null && session.connectionAutoCommitted) {
            return@peerEffect null
        }
        try {
            val elapsed = android.os.SystemClock.elapsedRealtime()
            if (previous?.written == true) {
                if (elapsed < session.automaticContentStartRetryAfterMs) return@peerEffect null
                val runId = previous.frame.getValue("body").jsonObject.getValue("body").jsonObject.string("run_id")
                val marker = queue.readConnectionContentStart(peer.device_id, runId) ?: return@peerEffect null
                if (marker["ack_received"] == JsonPrimitive(true)) return@peerEffect null
            }
            val frame = previous?.frame ?: run {
                if (!sharedControlsReady(peer, session)) return@peerEffect null
                val settings = sharedPreferences.read(sharedBinding(peer)) ?: return@peerEffect null
                val effective = SharedSyncSettings.effective(settings)
                val mode = effective.getValue("content_mode").jsonPrimitive.content
                if (mode !in setOf("two_way", "phone_import") || effective["auto_mode"] != JsonPrimitive("connection"))
                    return@peerEffect null
                val digest = SharedSyncSettings.connectionContentHash(settings)
                if (session.acknowledgedContentSettings != digest) return@peerEffect null
                val local = sharedLocalCapabilities()
                val sent = session.fullConnectionCapabilitiesSent?.takeIf { it.long("revision") == peer.capabilities_revision }
                    ?: return@peerEffect null
                val items = sent.getValue("items").jsonObject
                val version = PersonalSyncProtokoll.CONNECTION_CONTENT_VERSION
                val modules = bilateralContentModules(peer).filter { module ->
                    val name = "personal_${module}_sync"
                    val wire = items[name] as? JsonObject ?: return@filter false
                    val remote = if (module == "tasks") peer.remote_personal_tasks_sync_versions else peer.remote_personal_notes_sync_versions
                    version in remote && local[name]?.available == true && wire["available"] == JsonPrimitive(true) &&
                        local[name]?.versions?.contains(version) == true &&
                        JsonPrimitive(version) in wire.getValue("versions").jsonArray
                }.sorted()
                if (modules.isEmpty()) return@peerEffect null
                val format = connectionFormats(peer, modules, local, sent).lastOrNull() ?: return@peerEffect null
                val request = buildJsonObject {
                    put("format", JsonPrimitive(format))
                    put("run_id", JsonPrimitive(java.util.UUID.randomUUID().toString()))
                    put("trigger", JsonPrimitive(PersonalAutoSync.CONNECTION))
                    put("modules", JsonArray(modules.map(::JsonPrimitive)))
                }
                TelefonNachrichten.message(PersonalSyncProtokoll.CONNECTION_DATA_KIND, buildJsonObject {
                    put("format", JsonPrimitive(1)); put("content_mode", JsonPrimitive(mode))
                    put("settings_sha256", JsonPrimitive(digest))
                    put("kind", JsonPrimitive("personal_sync.request")); put("body", request)
                }, 3_600_000L)
            }
            sendFullConnectionStart(peer, channel, generation, frame)
            session.automaticContentStartRetryAfterMs = elapsed + 10_000L
            frame
        } catch (_: IllegalStateException) {
            null
        } catch (_: TelefonProtokollFehler) {
            null
        } catch (_: android.database.sqlite.SQLiteException) {
            null
        }
    }

    internal fun advanceFullConnectionContent(expected: TelefonPeer, channel: TelefonSecureChannel, generation: Long) {
        peerEffect(expected, generation) { peer ->
            val session = noteSessions[channel] ?: return@peerEffect
            if (activeChannel !== channel || !sessionTransportAktuell(channel, generation) || session.contentRunCompleted)
                return@peerEffect
            val outgoing = session.outgoingContentStart
            val startedLocally = outgoing != null
            val runId = if (outgoing == null) session.incomingContentRunId ?: return@peerEffect
                else outgoing.frame.getValue("body").jsonObject.getValue("body").jsonObject.string("run_id")
            try {
                var start = queue.readConnectionContentStart(peer.device_id, runId) ?: return@peerEffect
                val requestAck = if (startedLocally) "ack_received" else "ack_written"
                if (start[requestAck] != JsonPrimitive(true) || queue.personalRunExpiry(peer.device_id, runId) == null)
                    return@peerEffect
                if (startedLocally && advanceOutgoingConnectionFrames(peer, channel, generation, runId, start, reply = false))
                    return@peerEffect

                val saveKey = if (startedLocally) "reply_save" else "initial_save"
                if (saveKey !in start) {
                    val saved = try {
                        saveReceivedConnectionContent(peer, channel, generation, runId, reply = startedLocally)
                    } catch (_: IOException) {
                        // A local book write failure must not tear down the original reader.
                        return@peerEffect
                    }
                    if (saved == null) {
                        sendInitialConnectionOriginalWindow(peer, channel, generation, runId, reply = startedLocally, automatic = true)
                        return@peerEffect
                    }
                    start = checkNotNull(queue.readConnectionContentStart(peer.device_id, runId))
                }
                if (startedLocally || !queue.outgoingConnectionLegReady(start, reply = true))
                    sendInitialConnectionOriginalResult(peer, channel, generation, runId, reply = startedLocally, automatic = true)
                else if (!advanceOutgoingConnectionFrames(peer, channel, generation, runId, start, reply = true))
                    sendOutgoingConnectionContentReport(peer, channel, generation, runId, automatic = true)
            } catch (_: IllegalStateException) {
                // The original authority or book is no longer usable.
            } catch (_: TelefonProtokollFehler) {
                // An invalid staged frame cannot advance the run.
            } catch (_: android.database.sqlite.SQLiteException) {
                // No successor is released without its durable receipt.
            }
        }
    }

    /** True while a batch or a requested original window still needs its receipts. */
    private fun advanceOutgoingConnectionFrames(peer: TelefonPeer, channel: TelefonSecureChannel, generation: Long,
        runId: String, start: JsonObject, reply: Boolean): Boolean {
        val batches = start["outgoing_batches"] as? JsonObject
        if (batches == null && stageOutgoingConnectionContentBatches(peer, channel, generation, runId, reply) == null)
            return true
        if (batches == null || !allFramesAcknowledged(batches)) {
            sendNextOutgoingInitialConnectionFrame(peer, channel, generation, runId,
                originalPieces = false, reply = reply, automatic = true)
            return true
        }
        val pieces = start["outgoing_original_pieces"] as? JsonObject
        if ("outgoing_original_window" in start && (pieces == null || !allFramesAcknowledged(pieces))) {
            sendNextOutgoingInitialConnectionFrame(peer, channel, generation, runId,
                originalPieces = true, reply = reply, automatic = true)
            return true
        }
        return false
    }

    private fun allFramesAcknowledged(frames: JsonObject): Boolean =
        frames["acknowledged_count"] == JsonPrimitive(frames.getValue("messages").jsonArray.size)

    @Synchronized internal fun stageOutgoingInitialConnectionContentBatches(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, runId: String): List<JsonObject>? =
        stageOutgoingConnectionContentBatches(expected, channel, generation, runId, reply = false)

    @Synchronized internal fun stageOutgoingReplyConnectionContentBatches(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, runId: String): List<JsonObject>? =
        stageOutgoingConnectionContentBatches(expected, channel, generation, runId, reply = true)

    private fun stageOutgoingConnectionContentBatches(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, runId: String, reply: Boolean): List<JsonObject>? = peerEffect(expected, generation) { peer ->
        val session = checkNotNull(noteSessions[channel])
        check(activeChannel === channel)
        val start = queue.readConnectionContentStart(peer.device_id, runId) ?: return@peerEffect null
        if (!queue.outgoingConnectionLegReady(start, reply)) return@peerEffect null
        val requestFrame = start.getValue("frame").jsonObject
        val request = requestFrame.getValue("body").jsonObject.getValue("body").jsonObject
        val authority = start.string("authority")
        val outgoing = if (reply) null else session.outgoingContentStart ?: return@peerEffect null
        val binding = sharedBinding(peer)
        val documents = Ablage.hole(context)
        fun requireCurrent() {
            val current = checkNotNull(safePeer())
            if (outgoing == null) {
                requireOutgoingReplyConnectionBatch(current, channel, session, runId, start)
            } else {
                check(activeChannel === channel && session.outgoingContentStart === outgoing && outgoing.written &&
                    outgoing.frame == requestFrame && outgoing.authority == authority &&
                    fullConnectionRequestAuthority(current, session, requestFrame, outgoing = true) == authority &&
                    queue.personalRunExpiry(peer.device_id, runId) != null)
            }
        }

        empfangSchreiben {
            requireCurrent()
            val prepared = start["outgoing_batches"] as? JsonObject
            if (prepared != null) {
                val sourceBook = if (reply) session.outgoingReplyBook?.first else session.outgoingContentBook
                check(documents.bestand.value === sourceBook &&
                    (documents.personalActorSavedBookState() ?: kotlinx.serialization.json.JsonNull) == prepared["saved_book"])
                val frames = prepared.getValue("messages").jsonArray.map {
                    checkNotNull(queue.outboxWireMessage(peer.device_id, it.jsonPrimitive.content))
                }
                requireCurrent()
                return@empfangSchreiben frames
            }
            val modules = request.getValue("modules").jsonArray.map { it.jsonPrimitive.content }.toSet()
            val format = request.long("format").toInt()
            val snapshot = documents.personalSyncConnectionSnapshot(modules, format, ::requireCurrent)
            val book = documents.bestand.value
            val saved = documents.personalActorSavedBookState()
            check(snapshot.records.isEmpty() || saved != null)
            if (reply) session.outgoingReplyBook = book to saved
            try {
                check(snapshot.records.size <= 100_000)
                val (batches, oversized) = buildSnapshotBatches(runId, snapshot.records, reply, format)
                check(oversized == 0)
                val descriptors = personalAttachmentDescriptors(snapshot.records)
                val originals = descriptors.groupBy { it.string("sha256") }.map { (hash, matches) ->
                    val original = snapshot.attachments.getValue(hash)
                    val mime = original.descriptor.string("mime")
                    check(matches.all { it["mime"] == JsonPrimitive(mime) && it.long("size") == original.bytes.size.toLong() })
                    Triple(hash, mime, original.bytes)
                }
                queue.stageOutgoingInitialConnectionContentBatches(binding, sharedPreferences, requestFrame, authority,
                    batches, originals, saved, reply) {
                    requireCurrent()
                    check(documents.bestand.value === book && documents.personalActorSavedBookState() == saved)
                }.also { if (!reply) session.outgoingContentBook = book }
            } finally {
                snapshot.attachments.values.forEach { it.bytes.fill(0) }
            }
        }
    }

    private fun requireOutgoingReplyConnectionBatch(peer: TelefonPeer, channel: TelefonSecureChannel,
        session: PersonalNoteSession, runId: String, start: JsonObject) {
        val request = start.getValue("frame").jsonObject
        check(activeChannel === channel && session.receivedConnectionRequestHash == PersonalSync.hash(request) &&
            fullConnectionRequestAuthority(peer, session, request) == start.string("authority") &&
            queue.personalRunExpiry(peer.device_id, runId) != null)
        val source = session.outgoingReplyBook
        if (source != null) {
            val documents = Ablage.hole(context)
            check(documents.bestand.value === source.first && documents.personalActorSavedBookState() == source.second)
            val batches = start["outgoing_batches"] as? JsonObject
            if (batches != null)
                check(batches["saved_book"] == (source.second ?: kotlinx.serialization.json.JsonNull))
        } else {
            val initialSave = start.getValue("initial_save").jsonObject
            if (initialSave["saved_book"] != kotlinx.serialization.json.JsonNull)
                requireInitialOriginalResultBook(peer.device_id, runId, session, initialSave, reply = false)
        }
    }

    private fun requireOutgoingInitialConnectionBatch(peer: TelefonPeer, channel: TelefonSecureChannel,
        session: PersonalNoteSession, runId: String, outgoing: PersonalNoteSession.OutgoingContentStart, receivingReply: Boolean = false) {
        check(activeChannel === channel && session.outgoingContentStart === outgoing && outgoing.written &&
            outgoing.frame.getValue("body").jsonObject.getValue("body").jsonObject.string("run_id") == runId &&
            fullConnectionRequestAuthority(peer, session, outgoing.frame, outgoing = true) == outgoing.authority &&
            queue.personalRunExpiry(peer.device_id, runId) != null)
        val documents = Ablage.hole(context)
        val savedReply = session.replyContentBookSave
        if (receivingReply && savedReply != null) {
            check(documents.personalActorSavedBookState() == savedReply.state &&
                "${peer.device_id}:$runId:true" in documents.bestand.value.personalSync.applied_batches)
            return
        }
        val staged = checkNotNull(queue.readConnectionContentStart(peer.device_id, runId)?.get("outgoing_batches")).jsonObject
        check(documents.bestand.value === session.outgoingContentBook &&
            (documents.personalActorSavedBookState() ?: kotlinx.serialization.json.JsonNull) == staged["saved_book"])
    }

    @Synchronized internal fun sendNextOutgoingInitialConnectionBatch(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, runId: String): JsonObject? =
        sendNextOutgoingInitialConnectionFrame(expected, channel, generation, runId, originalPieces = false)

    @Synchronized internal fun sendNextOutgoingInitialOriginalPiece(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, runId: String, reply: Boolean = false): JsonObject? =
        sendNextOutgoingInitialConnectionFrame(expected, channel, generation, runId, originalPieces = true, reply = reply)

    @Synchronized internal fun sendNextOutgoingReplyConnectionBatch(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, runId: String): JsonObject? =
        sendNextOutgoingInitialConnectionFrame(expected, channel, generation, runId, originalPieces = false, reply = true)

    @Synchronized internal fun sendOutgoingConnectionContentReport(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, runId: String, automatic: Boolean = false): JsonObject? = peerEffect(expected, generation) { peer ->
        val session = checkNotNull(noteSessions[channel])
        if (session.outgoingReplyBook == null) return@peerEffect null
        val start = queue.readConnectionContentStart(peer.device_id, runId) ?: return@peerEffect null
        val authority = start.string("authority")
        val binding = sharedBinding(peer)
        val transport = if (activeTransport?.first == TelefonTransportArt.BLUETOOTH) "bluetooth" else "wifi"
        fun requireCurrent() {
            requireOutgoingReplyConnectionBatch(checkNotNull(safePeer()), channel, session, runId, start)
        }
        val frame = empfangSchreiben {
            queue.stageOutgoingConnectionContentReport(binding, sharedPreferences, runId, authority, transport, ::requireCurrent)
        } ?: return@peerEffect null
        requireCurrent()
        val id = frame.string("message_id")
        if (automatic && !session.claimAutomaticContentWrite(id)) return@peerEffect null
        session.outgoingContentReport = runId to id
        channel.send(frame)
        empfangSchreiben {
            queue.recordOutgoingConnectionContentReportState(binding, sharedPreferences, runId, authority, id,
                acknowledged = false, requireCurrent = ::requireCurrent)
        }
        frame
    }

    private fun sendNextOutgoingInitialConnectionFrame(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, runId: String, originalPieces: Boolean, reply: Boolean = false,
        automatic: Boolean = false): JsonObject? = peerEffect(expected, generation) { peer ->
        val session = checkNotNull(noteSessions[channel])
        val start = queue.readConnectionContentStart(peer.device_id, runId) ?: return@peerEffect null
        val outgoing = if (reply) null else session.outgoingContentStart ?: return@peerEffect null
        if ((if (reply) session.outgoingReplyBook?.first else session.outgoingContentBook) == null) return@peerEffect null
        val authority = start.string("authority")
        val binding = sharedBinding(peer)
        fun requireCurrent() {
            val current = checkNotNull(safePeer())
            if (outgoing == null) requireOutgoingReplyConnectionBatch(current, channel, session, runId, start)
            else requireOutgoingInitialConnectionBatch(current, channel, session, runId, outgoing)
        }

        val frame = empfangSchreiben {
            if (originalPieces)
                queue.nextOutgoingInitialOriginalPiece(binding, sharedPreferences, runId, authority, reply, ::requireCurrent)
            else queue.nextOutgoingInitialConnectionBatch(binding, sharedPreferences, runId, authority, reply, ::requireCurrent)
        } ?: return@peerEffect null
        requireCurrent()
        val id = frame.string("message_id")
        if (automatic && !session.claimAutomaticContentWrite(id)) return@peerEffect null
        if (originalPieces) session.outgoingContentPieceId = id else session.outgoingContentBatchId = id
        channel.send(frame)
        empfangSchreiben {
            queue.recordOutgoingInitialConnectionFrameState(binding, sharedPreferences, runId, authority, id,
                acknowledged = false, originalPieces = originalPieces, reply = reply, requireCurrent = ::requireCurrent)
        }
        frame
    }

    private fun receiveOutgoingConnectionOriginalControl(peer: TelefonPeer, session: PersonalNoteSession, frame: JsonObject,
        replyWrites: MutableMap<JsonObject, (() -> Unit) -> Unit>): JsonObject {
        val channel = checkNotNull(activeChannel)
        val body = frame.getValue("body").jsonObject.getValue("body").jsonObject
        val runId = body.string("run_id")
        val reply = body["reply"] == JsonPrimitive(true)
        val start = checkNotNull(queue.readConnectionContentStart(peer.device_id, runId))
        val outgoing = if (reply) null else checkNotNull(session.outgoingContentStart)
        if (reply) checkNotNull(session.outgoingReplyBook)
        val authority = start.string("authority")
        val binding = sharedBinding(peer)
        fun requireCurrent(current: TelefonPeer) {
            if (outgoing == null) requireOutgoingReplyConnectionBatch(current, channel, session, runId, start)
            else requireOutgoingInitialConnectionBatch(current, channel, session, runId, outgoing)
            check(frame.long("expires_ms") > System.currentTimeMillis())
        }
        val status = empfangSchreiben {
            requireCurrent(peer)
            queue.stageOutgoingInitialOriginalControl(binding, sharedPreferences, frame, authority) { requireCurrent(peer) }
        }
        return connectionContentReceiptAck(peer, frame, status, replyWrites, ::requireCurrent)
    }

    @Synchronized internal fun readOutgoingInitialOriginalPieces(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, runId: String, reply: Boolean = false): List<Triple<String, Int, ByteArray>>? = peerEffect(expected, generation) { peer ->
        val session = checkNotNull(noteSessions[channel])
        val start = queue.readConnectionContentStart(peer.device_id, runId) ?: return@peerEffect null
        val outgoing = if (reply) null else session.outgoingContentStart ?: return@peerEffect null
        if ((if (reply) session.outgoingReplyBook?.first else session.outgoingContentBook) == null) return@peerEffect null
        empfangSchreiben {
            queue.readOutgoingInitialOriginalPieces(sharedBinding(peer), sharedPreferences, runId, start.string("authority"), reply) {
                val current = checkNotNull(safePeer())
                if (outgoing == null) requireOutgoingReplyConnectionBatch(current, channel, session, runId, start)
                else requireOutgoingInitialConnectionBatch(current, channel, session, runId, outgoing)
            }
        }
    }

    private fun receiveConnectionContentBatch(peer: TelefonPeer, session: PersonalNoteSession, frame: JsonObject,
        replyWrites: MutableMap<JsonObject, (() -> Unit) -> Unit>): JsonObject {
        val wrapped = frame.getValue("body").jsonObject
        val batch = wrapped.getValue("body").jsonObject
        val runId = batch.string("run_id")
        val start = checkNotNull(queue.readConnectionContentStart(peer.device_id, runId))
        val requestFrame = start.getValue("frame").jsonObject
        val request = requestFrame.getValue("body").jsonObject
        val reply = batch["reply"] == JsonPrimitive(true)
        val channel = checkNotNull(activeChannel)
        val outgoing = if (reply) checkNotNull(session.outgoingContentStart) else null
        val authority = fullConnectionRequestAuthority(peer, session, requestFrame, outgoing = reply)
        check(start["authority"] == JsonPrimitive(authority) &&
            wrapped["content_mode"] == request["content_mode"] && wrapped["settings_sha256"] == request["settings_sha256"])
        val records = PersonalSyncProtokoll.validateBatchForRequest(request.getValue("body").jsonObject, batch)
        check(wrapped["content_mode"] != JsonPrimitive("phone_import") || records.all { it.kind == "task" })
        if (records.isEmpty() && (batch.long("sequence") != 0L || batch["last"] != JsonPrimitive(true) ||
                batch.string("records_hash") != PersonalSync.recordsHash(emptyList())))
            throw TelefonProtokollFehler("Ein leerer Lauf braucht ein finales Paket mit Sequenz null.")

        val binding = sharedBinding(peer)
        fun requireCurrent(current: TelefonPeer) {
            if (outgoing == null) {
                check(session.receivedConnectionRequestHash == PersonalSync.hash(requestFrame) &&
                    fullConnectionRequestAuthority(current, session, requestFrame) == authority)
            } else {
                check(outgoing.frame == requestFrame)
                requireOutgoingInitialConnectionBatch(current, channel, session, runId, outgoing, receivingReply = true)
            }
            check(System.currentTimeMillis() < minOf(frame.long("expires_ms"),
                    checkNotNull(queue.personalRunExpiry(peer.device_id, runId))))
        }

        val status = empfangSchreiben {
            queue.stageInitialConnectionContentBatch(binding, sharedPreferences, frame, authority) { requireCurrent(peer) }
        }
        return connectionContentReceiptAck(peer, frame, status, replyWrites, ::requireCurrent)
    }

    private fun receiveConnectionContentReport(peer: TelefonPeer, session: PersonalNoteSession, frame: JsonObject,
        replyWrites: MutableMap<JsonObject, (() -> Unit) -> Unit>): JsonObject {
        val channel = checkNotNull(activeChannel)
        val outgoing = checkNotNull(session.outgoingContentStart)
        val report = frame.getValue("body").jsonObject.getValue("body").jsonObject
        val runId = report.string("run_id")
        val start = checkNotNull(queue.readConnectionContentStart(peer.device_id, runId))
        val save = checkNotNull(start["reply_save"]).jsonObject
        val deletions = report.getValue("deletions").jsonObject
        val transport = if (activeTransport?.first == TelefonTransportArt.BLUETOOTH) "bluetooth" else "wifi"
        check(report.string("transport") == transport && report.string("state") == "complete" && report.string("error") == "none" &&
            deletions.filterKeys { it != "trash" }.values.all { it == JsonPrimitive(0) } &&
            deletions.getValue("trash").jsonObject.values.all { it == JsonPrimitive(0) })
        val binding = sharedBinding(peer)
        val generation = pairingGeneration
        fun requireCurrent(current: TelefonPeer) {
            requireOutgoingInitialConnectionBatch(current, channel, session, runId, outgoing, receivingReply = true)
            check(System.currentTimeMillis() < frame.long("expires_ms"))
            if (save["saved_book"] != kotlinx.serialization.json.JsonNull)
                requireInitialOriginalResultBook(peer.device_id, runId, session, save, reply = true)
        }

        val status = empfangSchreiben {
            queue.receiveConnectionContentReport(binding, sharedPreferences, frame, outgoing.authority) { requireCurrent(peer) }
        }
        val ack = TelefonNachrichten.ack(frame.string("message_id"), status, "none")
        replyWrites[ack] = { write ->
            peerEffect(peer, generation) { current ->
                empfangSchreiben { requireCurrent(current) }
                write()
                val completed = try {
                    empfangSchreiben {
                        queue.confirmConnectionContentReportAckWritten(binding, sharedPreferences, frame, outgoing.authority) {
                            requireCurrent(current)
                        }
                    }
                } catch (_: android.database.sqlite.SQLiteException) { false }
                if (completed) {
                    session.contentRunCompleted = true
                    storage.setPersonalSyncReport(context.getString(io.gitlab.maik3531.magnolienotes.R.string.personal_sync_vollstaendig))
                    refreshModules()
                }
            }
        }
        return ack
    }

    private fun connectionContentReceiptAck(peer: TelefonPeer, frame: JsonObject, status: String,
        replyWrites: MutableMap<JsonObject, (() -> Unit) -> Unit>, requireCurrent: (TelefonPeer) -> Unit): JsonObject {
        val binding = sharedBinding(peer)
        val generation = pairingGeneration
        val ack = TelefonNachrichten.ack(frame.string("message_id"), status, "none")
        replyWrites[ack] = { write ->
            peerEffect(peer, generation) { current ->
                empfangSchreiben { requireCurrent(current) }
                write()
                try {
                    empfangSchreiben {
                        queue.confirmConnectionContentAckWritten(binding, sharedPreferences, frame) { requireCurrent(current) }
                    }
                } catch (_: android.database.sqlite.SQLiteException) {
                    // Only an exact replay on this reader can recover the receipt.
                }
            }
        }
        return ack
    }

    private fun receiveInitialConnectionOriginalChunk(peer: TelefonPeer, session: PersonalNoteSession, frame: JsonObject,
        replyWrites: MutableMap<JsonObject, (() -> Unit) -> Unit>): JsonObject {
        val body = frame.getValue("body").jsonObject.getValue("body").jsonObject
        val runId = body.string("run_id")
        val localWindow = checkNotNull(session.initialContentOriginalWindow)
        check(localWindow.first == runId)
        val start = checkNotNull(queue.readConnectionContentStart(peer.device_id, runId))
        val requestFrame = start.getValue("frame").jsonObject
        val reply = start["ack_received"] == JsonPrimitive(true)
        val channel = checkNotNull(activeChannel)
        val authority = fullConnectionRequestAuthority(peer, session, requestFrame, outgoing = reply)
        val binding = sharedBinding(peer)
        fun requireCurrent(current: TelefonPeer) {
            requireIncomingConnectionOriginalAuthority(current, channel, session, requestFrame, runId, authority, reply)
            check(session.initialContentOriginalWindow == localWindow &&
                System.currentTimeMillis() < minOf(frame.long("expires_ms"),
                    checkNotNull(queue.personalRunExpiry(peer.device_id, runId))))
        }
        val status = empfangSchreiben {
            queue.stageInitialConnectionOriginalChunk(binding, sharedPreferences, frame, authority) { requireCurrent(peer) }
        }
        return connectionContentReceiptAck(peer, frame, status, replyWrites, ::requireCurrent)
    }

    @Synchronized internal fun readInitialConnectionContentBatches(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, runId: String): List<JsonObject>? = peerEffect(expected, generation) { peer ->
        val session = checkNotNull(noteSessions[channel])
        check(activeChannel === channel)
        val start = checkNotNull(queue.readConnectionContentStart(peer.device_id, runId))
        val requestFrame = start.getValue("frame").jsonObject
        val authority = fullConnectionRequestAuthority(peer, session, requestFrame)
        check(session.receivedConnectionRequestHash == PersonalSync.hash(requestFrame))
        empfangSchreiben {
            queue.readInitialConnectionContentBatches(sharedBinding(peer), sharedPreferences, requestFrame, authority) {
                check(activeChannel === channel && fullConnectionRequestAuthority(peer, session, requestFrame) == authority)
            }
        }
    }

    @Synchronized internal fun readReplyConnectionContentBatches(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, runId: String): List<JsonObject>? = peerEffect(expected, generation) { peer ->
        val session = checkNotNull(noteSessions[channel])
        val outgoing = session.outgoingContentStart ?: return@peerEffect null
        if (session.outgoingContentBook == null) return@peerEffect null
        empfangSchreiben {
            queue.readInitialConnectionContentBatches(sharedBinding(peer), sharedPreferences, outgoing.frame,
                outgoing.authority, reply = true) {
                requireOutgoingInitialConnectionBatch(checkNotNull(safePeer()), channel, session, runId, outgoing, receivingReply = true)
            }
        }
    }

    @Synchronized internal fun saveInitialConnectionContent(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, runId: String): JsonObject? = saveReceivedConnectionContent(expected, channel, generation, runId, reply = false)

    @Synchronized internal fun saveReplyConnectionContent(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, runId: String): JsonObject? = saveReceivedConnectionContent(expected, channel, generation, runId, reply = true)

    private fun saveReceivedConnectionContent(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, runId: String, reply: Boolean): JsonObject? = peerEffect(expected, generation) { peer ->
        empfangSchreiben {
            val staged = (if (reply) readReplyConnectionContentBatches(peer, channel, generation, runId)
                else readInitialConnectionContentBatches(peer, channel, generation, runId)) ?: return@empfangSchreiben null
            val start = checkNotNull(queue.readConnectionContentStart(peer.device_id, runId))
            val requestFrame = start.getValue("frame").jsonObject
            val session = checkNotNull(noteSessions[channel])
            val outgoing = if (reply) checkNotNull(session.outgoingContentStart) else null
            val authority = fullConnectionRequestAuthority(peer, session, requestFrame, outgoing = reply)
            val deadline = checkNotNull(queue.personalRunExpiry(peer.device_id, runId))
            val records = staged.flatMap { PersonalSyncProtokoll.decodeBatch(it.getValue("body").jsonObject) }
            val descriptors = personalAttachmentDescriptors(records).distinctBy { it.string("sha256") }
            val originals = if (descriptors.isEmpty()) emptyMap() else {
                val bytes = readInitialConnectionOriginals(peer, channel, generation, runId, reply) ?: return@empfangSchreiben null
                try {
                    descriptors.associate { descriptor ->
                        val hash = descriptor.string("sha256")
                        val data = Base64.getEncoder().encodeToString(bytes.getValue(hash))
                        hash to Anhang("", "", descriptor.string("kind"), "data:${descriptor.string("mime")};base64,$data")
                    }
                } finally { bytes.values.forEach { it.fill(0) } }
            }
            val final = staged.last()
            val id = final.string("message_id")
            val batch = final.getValue("body").jsonObject
            val documents = Ablage.hole(context)
            val batchKey = "${peer.device_id}:$runId:$reply"

            fun requireCurrent() {
                val current = checkNotNull(safePeer())
                if (outgoing != null) requireOutgoingInitialConnectionBatch(current, channel, session, runId, outgoing, receivingReply = true)
                else check(activeChannel === channel && fullConnectionRequestAuthority(current, session, requestFrame) == authority)
                check(System.currentTimeMillis() < deadline)
            }

            requireCurrent()
            val saved = if (records.isEmpty()) null else {
                val pending = if (reply) session.replyContentBookSave else session.initialContentBookSave
                if (pending != null) {
                    check(pending.messageId == id && documents.personalActorSavedBookState() == pending.state)
                    pending
                } else {
                    val (state, conflicts) = documents.personalSyncSaveInitialConnectionContent(records, originals, batchKey,
                        batch.long("format").toInt(), ::requireCurrent) { prepared ->
                        requireInitialConnectionOriginalsInBook(prepared, records, originals)
                    }
                    val savedBook = PersonalNoteSession.ContentBookSave(id, state, conflicts)
                    if (reply) session.replyContentBookSave = savedBook else session.initialContentBookSave = savedBook
                    if (records.any { it.kind == "task" }) Erinnerung.allesNeuStellen(context)
                    savedBook
                }
            }
            val receipt = buildJsonObject {
                put("final_message_id", JsonPrimitive(id))
                put("records_hash", batch.getValue("records_hash"))
                put("saved_book", saved?.state ?: kotlinx.serialization.json.JsonNull)
                put("conflicts", JsonPrimitive(saved?.conflicts ?: 0))
                if (originals.isNotEmpty()) put("originals", JsonArray(originals.keys.sorted().map(::JsonPrimitive)))
            }
            queue.recordInitialConnectionContentSave(sharedBinding(peer), sharedPreferences, runId, authority, receipt, reply) {
                requireCurrent()
                if (saved != null) check(documents.personalActorSavedBookState() == saved.state &&
                    batchKey in documents.bestand.value.personalSync.applied_batches)
            }
            receipt
        }
    }

    private fun requireInitialConnectionOriginalsInBook(book: Bestand,
        records: List<io.gitlab.maik3531.magnolienotes.daten.PersonalSyncRecord>, originals: Map<String, Anhang>) {
        if (originals.isEmpty()) return
        val notes = book.notizen.associateBy { it.id }
        for (record in records.filter { it.kind == "note" }) {
            val descriptors = (record.value["attachments"] as? JsonArray).orEmpty()
            if (descriptors.isEmpty()) continue
            val note = checkNotNull(notes[PersonalSync.noteLocalId(book, record.id)])
            val wireId = PersonalSync.noteWireId(book.personalSync, note.id)
            val attachments = note.anhaenge.associateBy { it.id }
            for (value in descriptors) {
                val descriptor = value.jsonObject
                val id = PersonalSync.attachmentLocalId(book, wireId, descriptor.string("attachment_id"))
                val saved = checkNotNull(attachments[id])
                check(saved.name == descriptor.string("name") && saved.art == descriptor.string("kind") &&
                    saved.daten == originals.getValue(descriptor.string("sha256")).daten)
            }
        }
    }

    private fun requireIncomingConnectionOriginalAuthority(peer: TelefonPeer, channel: TelefonSecureChannel,
        session: PersonalNoteSession, request: JsonObject, runId: String, authority: String, reply: Boolean) {
        if (reply) {
            val outgoing = checkNotNull(session.outgoingContentStart)
            check(outgoing.frame == request && outgoing.authority == authority)
            requireOutgoingInitialConnectionBatch(peer, channel, session, runId, outgoing, receivingReply = true)
        } else {
            check(activeChannel === channel && fullConnectionRequestAuthority(peer, session, request) == authority)
        }
    }

    @Synchronized internal fun sendInitialConnectionOriginalWindow(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, runId: String, reply: Boolean = false, automatic: Boolean = false): JsonObject? = peerEffect(expected, generation) { peer ->
        val session = checkNotNull(noteSessions[channel])
        check(activeChannel === channel)
        val start = queue.readConnectionContentStart(peer.device_id, runId) ?: return@peerEffect null
        val requestFrame = start.getValue("frame").jsonObject
        val authority = fullConnectionRequestAuthority(peer, session, requestFrame, outgoing = reply)
        if (requestFrame.getValue("body").jsonObject["content_mode"] != JsonPrimitive("two_way")) return@peerEffect null
        val deadline = checkNotNull(queue.personalRunExpiry(peer.device_id, runId))
        val binding = sharedBinding(peer)
        fun requireCurrent() {
            val current = checkNotNull(safePeer())
            requireIncomingConnectionOriginalAuthority(current, channel, session, requestFrame, runId, authority, reply)
            check(System.currentTimeMillis() < deadline)
        }

        val frame = empfangSchreiben {
            val staged = (if (reply) readReplyConnectionContentBatches(peer, channel, generation, runId)
                else readInitialConnectionContentBatches(peer, channel, generation, runId)) ?: return@empfangSchreiben null
            val records = staged.flatMap { PersonalSyncProtokoll.decodeBatch(it.getValue("body").jsonObject) }
            val originals = personalAttachmentDescriptors(records)
            if (originals.isEmpty()) return@empfangSchreiben null
            queue.stageInitialConnectionOriginalWindow(binding, sharedPreferences, staged.last(), originals, authority, ::requireCurrent)
        } ?: return@peerEffect null
        requireCurrent()
        val id = frame.string("message_id")
        if (automatic && !session.claimAutomaticContentWrite(id)) return@peerEffect null
        session.initialContentOriginalWindow = runId to id
        channel.send(frame)
        empfangSchreiben {
            queue.recordInitialConnectionOriginalWindowState(binding, sharedPreferences, runId, authority, id,
                acknowledged = false, requireCurrent = ::requireCurrent)
        }
        frame
    }

    @Synchronized internal fun readInitialConnectionOriginals(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, runId: String, reply: Boolean = false): Map<String, ByteArray>? = peerEffect(expected, generation) { peer ->
        val session = checkNotNull(noteSessions[channel])
        check(activeChannel === channel)
        val start = checkNotNull(queue.readConnectionContentStart(peer.device_id, runId))
        val requestFrame = start.getValue("frame").jsonObject
        val authority = fullConnectionRequestAuthority(peer, session, requestFrame, outgoing = reply)
        if (requestFrame.getValue("body").jsonObject["content_mode"] != JsonPrimitive("two_way")) return@peerEffect null
        val window = session.initialContentOriginalWindow ?: return@peerEffect null
        check(window.first == runId)
        val deadline = checkNotNull(queue.personalRunExpiry(peer.device_id, runId))
        empfangSchreiben {
            val staged = (if (reply) readReplyConnectionContentBatches(peer, channel, generation, runId)
                else readInitialConnectionContentBatches(peer, channel, generation, runId)) ?: return@empfangSchreiben null
            val records = staged.flatMap { PersonalSyncProtokoll.decodeBatch(it.getValue("body").jsonObject) }
            val descriptors = personalAttachmentDescriptors(records)
            if (descriptors.isEmpty()) return@empfangSchreiben null
            queue.readInitialConnectionOriginals(sharedBinding(peer), sharedPreferences, staged.last(), descriptors, authority, window.second) {
                val current = checkNotNull(safePeer())
                requireIncomingConnectionOriginalAuthority(current, channel, session, requestFrame, runId, authority, reply)
                check(session.initialContentOriginalWindow == window && System.currentTimeMillis() < deadline)
            }
        }
    }

    private fun requireInitialOriginalResultBook(peerId: String, runId: String, session: PersonalNoteSession,
        save: JsonObject, reply: Boolean) {
        val recorded = save.getValue("saved_book").jsonObject
        val documents = Ablage.hole(context)
        val live = if (reply) session.replyContentBookSave else session.initialContentBookSave
        check(live?.messageId == save.string("final_message_id") && live.state == recorded &&
            documents.personalActorSavedBookState() == recorded &&
            "$peerId:$runId:$reply" in documents.bestand.value.personalSync.applied_batches)
    }

    @Synchronized internal fun sendInitialConnectionOriginalResult(expected: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long, runId: String, reply: Boolean = false, automatic: Boolean = false): JsonObject? = peerEffect(expected, generation) { peer ->
        val session = checkNotNull(noteSessions[channel])
        check(activeChannel === channel)
        val start = queue.readConnectionContentStart(peer.device_id, runId) ?: return@peerEffect null
        val request = start.getValue("frame").jsonObject
        val authority = fullConnectionRequestAuthority(peer, session, request, outgoing = reply)
        val save = start[if (reply) "reply_save" else "initial_save"] as? JsonObject ?: return@peerEffect null
        if ("originals" !in save) return@peerEffect null
        val binding = sharedBinding(peer)
        fun requireSaved() {
            val current = checkNotNull(safePeer())
            requireIncomingConnectionOriginalAuthority(current, channel, session, request, runId, authority, reply)
            check(queue.personalRunExpiry(peer.device_id, runId) != null)
            requireInitialOriginalResultBook(peer.device_id, runId, session, save, reply)
        }

        val frame = empfangSchreiben {
            queue.stageInitialConnectionOriginalResult(binding, sharedPreferences, runId, authority, reply, ::requireSaved)
        } ?: return@peerEffect null
        requireSaved()
        val id = frame.string("message_id")
        if (automatic && !session.claimAutomaticContentWrite(id)) return@peerEffect null
        session.initialContentOriginalResult = runId to id
        channel.send(frame)
        empfangSchreiben {
            queue.recordInitialConnectionOriginalResultState(binding, sharedPreferences, runId, authority, id, reply,
                acknowledged = false, requireSaved = ::requireSaved)
        }
        frame
    }

    private fun connectionRequestAuthority(peer: TelefonPeer, session: PersonalNoteSession?, body: JsonObject): String {
        val channel = checkNotNull(activeChannel)
        val transport = checkNotNull(activeTransport?.first)
        check(session != null && noteSessions[channel] === session && sessionTransportAktuell(channel, pairingGeneration))
        val localCapabilities = sharedLocalCapabilities()
        check(PersonalAutoSync.supported(peer, localCapabilities) && contentScopeControlsReady(peer, session))
        check(personalSyncTransmissionAllowed(peer, "personal_sync.request", body))
        val settings = checkNotNull(sharedPreferences.read(sharedBinding(peer)))
        check(SharedSyncSettings.effective(settings)["auto_mode"] == JsonPrimitive("connection"))
        val advertised = connectionAdvertisement(peer, session)
            ?: throw java.io.IOException("Connection automation has not been advertised on this reader.")
        val modules = (body.getValue("modules") as JsonArray).map { it.jsonPrimitive.content }
        check(body.long("format").toInt() in connectionFormats(peer, modules, localCapabilities, advertised)) {
            "Personal-Sync-Format wurde nicht ausgehandelt."
        }
        return PersonalSync.hash(buildJsonObject {
            put("session", JsonPrimitive(session.actorSourceEpoch)); put("transport", JsonPrimitive(transport.name))
            put("peer", JsonPrimitive(peer.device_id)); put("peer_key", JsonPrimitive(peer.static_public))
            put("generation", JsonPrimitive(pairingGeneration)); put("lifecycle", JsonPrimitive(lifecycleGeneration))
            val fields = settings.getValue("settings") as JsonObject
            put("content_mode", fields.getValue("content_mode")); put("auto_mode", fields.getValue("auto_mode"))
            val items = advertised.getValue("items").jsonObject
            put("advertised_content", JsonArray(listOf(items.getValue("personal_notes_sync"), items.getValue("personal_tasks_sync"))))
            put("controls", JsonArray(listOf(peer.capabilities_revision, peer.grants_revision,
                peer.remote_capabilities_revision, peer.remote_grants_revision).map(::JsonPrimitive)))
        })
    }

    private fun requireConnectionRunAuthority(peer: TelefonPeer, session: PersonalNoteSession?, request: JsonObject): String {
        pruefeEmpfang()
        val authority = connectionRequestAuthority(peer, session, request)
        check(request.string("trigger") == PersonalAutoSync.CONNECTION &&
            queue.scopedConnectionAuthority(sharedBinding(peer), sharedPreferences, request.string("run_id")) ==
            authority)
        return authority
    }

    private fun connectionBatchAllowed(peer: TelefonPeer, session: PersonalNoteSession?, batch: JsonObject): Boolean =
        runCatching {
            val runId = batch.string("run_id")
            val request = checkNotNull(queue.personalRun(peer.device_id, runId))
            requireConnectionRunAuthority(peer, session, request)
            PersonalSyncProtokoll.validateBatchForRequest(request, batch)
            val reply = batch["reply"] == JsonPrimitive(true)
            queue.connectionAllowsIncomingBatch(peer.device_id, runId, reply) &&
                scopedDataManifest(peer, "personal_sync.batch", batch, session) != null &&
                personalSyncTransmissionAllowed(peer, "personal_sync.batch", batch) &&
                noteDirectionAllowed(peer, false, "personal_sync.batch", batch, session)
        }.getOrDefault(false)

    private fun connectionScopedFrame(peer: TelefonPeer, session: PersonalNoteSession?, message: JsonObject,
        outgoing: Boolean = true): JsonObject =
        synchronized(Ablage.SCHREIBSPERRE) {
            val currentSession = checkNotNull(session)
            val body = message.getValue("body") as JsonObject
            val kind = message.string("kind")
            check(message.long("expires_ms") > System.currentTimeMillis())
            when (kind) {
                "personal_sync.request" -> check(outgoing && body["trigger"] == JsonPrimitive(PersonalAutoSync.CONNECTION))
                "personal_sync.batch" -> check(outgoing && (body["reply"] == JsonPrimitive(true) ||
                    queue.scopedRequestAccepted(peer.device_id, body.string("run_id"))))
                "personal_sync.report" -> check(body["trigger"] == JsonPrimitive(PersonalAutoSync.CONNECTION) &&
                    body["transport"] == JsonPrimitive(checkNotNull(activeTransport?.first).name.lowercase(java.util.Locale.ROOT)) &&
                    queue.connectionReceivesDirection(peer.device_id, body.string("run_id"), reply = !outgoing))
                "personal_sync.attachment_request", "personal_sync.attachment_result", "personal_sync.attachment_chunk" -> {
                    val reply = body["reply"] == JsonPrimitive(true)
                    val incoming = (kind == "personal_sync.attachment_chunk") != outgoing
                    check(queue.connectionReceivesDirection(peer.device_id, body.string("run_id"), if (incoming) reply else !reply))
                }
                else -> error("Invalid connection completion kind")
            }
            val request = checkNotNull(queue.personalRun(peer.device_id, body.string("run_id")))
            requireConnectionRunAuthority(peer, session, request)
            if (kind == "personal_sync.request") check(body == request)
            val manifest = checkNotNull(scopedDataManifest(peer, kind, body, session))
            val selection = checkNotNull(currentSession.contentScopeSelection)
            val parts = maxOf(1, (selection.notes.size + selection.tasks.size + 255) / 256)
            check(currentSession.contentScopeAccepted == (0 until parts).toSet() &&
                personalSyncTransmissionAllowed(peer, kind, body) &&
                noteDirectionAllowed(peer, outgoing, kind, body, session))
            manifest
        }

    /** Native-only snapshot. An externally supplied revision is never an authorization input. */
    @Synchronized internal fun currentActorSource(peerId: String, publicKey: String,
        channel: TelefonSecureChannel, generation: Long): String? =
        actorSourceRevision(peerId, publicKey, channel, generation, false)

    /** Native terminal receipt correlation, never a substitute for content admission.
     * Fresh accepted scope evidence is still required; the receipt must separately
     * match its saved native claim and exact resulting scope. */
    @Synchronized internal fun currentActorCompletionAuthority(peerId: String, publicKey: String,
        channel: TelefonSecureChannel, generation: Long): String? =
        actorSourceRevision(peerId, publicKey, channel, generation, true)

    /** Current authenticated transport owner only, deliberately independent of
     * Notes/contacts/content grants. File handlers still remain unregistered.
     */
    @Synchronized internal fun currentNativeFilePeer(peerId: String, publicKey: String,
        channel: TelefonSecureChannel, generation: Long, handlersReady: Boolean): NativeFileControlPeer? {
        val peer = currentNativeFileTransportPeer(peerId, publicKey, channel, generation) ?: return null
        return NativeFilePairingAuthority.controlPeer(peer, channel, true, handlersReady)
    }

    @Synchronized internal fun currentNativeFileIdentity(peerId: String, publicKey: String,
        channel: TelefonSecureChannel, generation: Long): NativeFileControlIdentity? {
        val peer = currentNativeFileTransportPeer(peerId, publicKey, channel, generation) ?: return null
        if (peer.state != "paired" || !peer.own_device || !peer.remote_own_device) return null
        return fileChannelIdentities[channel]
    }

    /** Explicit native controller entry, not a registered remote handler. Never
     * construct/close a runtime while holding this Werk's monitor: its native
     * authority callbacks acquire that same monitor from runtime/session locks.
     */
    internal fun openNativeGalleryFileConnection(peerId: String, publicKey: String,
        channel: TelefonSecureChannel, generation: Long, handlersReady: () -> Boolean): NativeGalleryFileConnection {
        if (android.os.Looper.myLooper() != android.os.Looper.getMainLooper())
            DeviceFileControl.fail("gallery_permission_ui_thread_required")
        val identity: NativeFileControlIdentity
        val peer: NativeFileControlPeer
        val connection: NativeGalleryFileConnection
        synchronized(this) {
            if (galleryFileConnection != null) DeviceFileControl.fail("gallery_file_connection_busy")
            identity = currentNativeFileIdentity(peerId, publicKey, channel, generation)
                ?: DeviceFileControl.fail("file_control_native_identity_unavailable")
            peer = currentNativeFilePeer(peerId, publicKey, channel, generation, handlersReady())
                ?: DeviceFileControl.fail("file_control_native_channel_changed")
            val legacyAdvertised = safePeer()?.let { current -> current.device_id == peerId &&
                MediaSyncSettings.DISCOVERY_VERSION in current.remote_device_status_versions &&
                MediaSyncSettings.DISCOVERY_VERSION in sharedLocalCapabilities().getValue("device_status").versions } == true
            val privateAgreement = if (legacyAdvertised) null else privateMediaSettings(channel)
            val batchReader = mediaSupportReaders[channel]?.takeIf { nativePcImageBatchChecked && privateAgreement != null }
            val media = privateAgreement ?: when {
                legacyAdvertised || queue.hasMediaSettings(peerId) -> mediaTransport(channel)
                else -> null
            }
            connection = NativeGalleryFileConnection(channel, requireIncomingAgreement = {
                if (activeChannel !== channel || media?.matched() != true)
                    DeviceFileControl.fail("gallery_incoming_current_intent_required")
            }, requestPcReplacement = { original, offer ->
                NativeGalleryPcReplacementForeground.request(original) { activity, host ->
                    val documents = Ablage.hole(context)
                    fun unlocked() = Ablage.hole(context) === documents && documents.synchronisationsSchreibbar()
                    val book = NativeGalleryReceiveBookPermit.capture({ Ablage.hole(context) }, ::unlocked)
                    val archiveBook = NativeGalleryTrashBookPermit.capture(documents, ::unlocked)
                    NativeGalleryPcReplacementUiAction.request(activity, host, original, offer, book, archiveBook)
                }
            }, mediaAgreement = media,
                privatePcVideoIntent = privateAgreement?.takeIf {
                    nativePcVideoReceiveChecked && peer.videoSupported && android.os.Build.VERSION.SDK_INT >= 30
                }?.let { agreement ->
                    { agreement.incomingIntentFor(GalleryMediaType.VIDEO)?.takeIf { nativeGalleryVideoHandlersReady } }
                },
                privatePcImageBatchIntent = privateAgreement?.let { agreement ->
                    batchReader?.let { reader ->
                        {
                            if (reader.imageBatch?.supports(channel) == true) agreement.incomingIntentFor(GalleryMediaType.IMAGES)
                            else null
                        }
                    }
                },
                privatePcMixedIntent = privateAgreement?.let { agreement ->
                    batchReader?.takeIf { nativePcMixedChecked && peer.videoSupported && Build.VERSION.SDK_INT >= 30 }?.let { reader ->
                        {
                            if (nativeGalleryVideoHandlersReady && reader.imageBatch?.supports(channel) == true)
                                agreement.incomingIntentFor(GalleryMediaType.IMAGES)?.takeIf {
                                    it.privatePcMixed() && agreement.incomingIntentFor(GalleryMediaType.VIDEO) === it
                                }
                            else null
                        }
                    }
                }) { released ->
                synchronized(this) { if (galleryFileConnection === released) galleryFileConnection = null }
            }
            galleryFileConnection = connection
        }
        try {
            val protection = DeviceTransferProtection.fromExistingAndroidPhoneKey()
            // Prove existing-key availability before creating dedicated paths.
            protection.seal(byteArrayOf(1), "native-gallery-runtime-preflight-v1").fill(0)
            val name = DeviceFileControl.digest("magnolie-native-gallery-directory-v1\u0000",
                kotlinx.serialization.json.JsonArray(listOf(JsonPrimitive(identity.deviceId), JsonPrimitive(identity.identitySha256),
                    JsonPrimitive(peer.peerId), JsonPrimitive(peer.identitySha256))))
            val root = context.filesDir.toPath()
            if (root.toFile().canonicalFile.toPath() != root) DeviceFileControl.fail("gallery_file_unsafe_native_directory")
            fun directory(parent: java.nio.file.Path, child: String): java.nio.file.Path {
                val path = parent.resolve(child)
                try { java.nio.file.Files.createDirectory(path, java.nio.file.attribute.PosixFilePermissions.asFileAttribute(
                    java.nio.file.attribute.PosixFilePermissions.fromString("rwx------"))) }
                catch (_: java.nio.file.FileAlreadyExistsException) { }
                val attributes = java.nio.file.Files.readAttributes(path, java.nio.file.attribute.BasicFileAttributes::class.java,
                    java.nio.file.LinkOption.NOFOLLOW_LINKS)
                if (!attributes.isDirectory || attributes.fileKey() == null || path.toFile().canonicalFile.toPath() != path)
                    DeviceFileControl.fail("gallery_file_unsafe_native_directory")
                return path
            }
            val directory = directory(directory(root, "native-file-sources-v1"), name).toFile()
            val media = connection.mediaAgreement
            val currentPeer = { if (connection.isEnded) null else currentNativeFilePeer(peerId, publicKey, channel, generation, handlersReady()) }
            val runtime = if (media != null) {
                val incoming = { type: GalleryMediaType ->
                    if (media is NativeMediaSettingsLane) connection.privatePcReceiveIntent(type)
                    else media.incomingIntentFor(type)
                }
                NativeGalleryFileRuntime.withIncomingMedia(context, directory, identity, protection, channel,
                    currentPeer, handlersReady, { nativeGalleryVideoHandlersReady }, { type -> media.intentFor(type) },
                    incoming, {
                     android.os.Build.VERSION.SDK_INT >= 30 && handlersReady() &&
                         GalleryMediaType.entries.any { incoming(it) != null }
                    })
            }
            else NativeGalleryFileRuntime.withSharedMediaIntent(context, directory, identity, protection, channel,
                currentPeer, handlersReady, { nativeGalleryVideoHandlersReady }, null)
            connection.bind(runtime)
            if (currentNativeFileIdentity(peerId, publicKey, channel, generation) != identity ||
                currentNativeFilePeer(peerId, publicKey, channel, generation, handlersReady()) != peer)
                DeviceFileControl.fail("file_control_native_channel_changed")
            developerDiagnostics.medienEreignis(io.gitlab.maik3531.magnolienotes.Entwicklermodus.Medienphase.FOTO_DATEIKANAL_BEREIT)
            return connection
        } catch (error: Exception) {
            developerDiagnostics.medienEreignis(io.gitlab.maik3531.magnolienotes.Entwicklermodus.Medienphase.FOTO_DATEIKANAL_FEHLER)
            connection.close()
            throw error
        }
    }

    internal fun nativeGalleryFileTransportEnded(channel: TelefonSecureChannel) {
        val connection = synchronized(this) { galleryFileConnection?.takeIf { it.channel === channel } }
        connection?.transportEnded() // Deliberately outside the Werk monitor.
    }

    /** The first authenticated file control can open a closed local owner.
     * A desktop with only SEND also needs a matched incoming media choice on
     * this original reader and an existing pairing. This never grants rights.
     * The socket lane never holds Werk while waiting for native UI.
     */
    private fun nativeGalleryConnectionForMessage(sessionPeer: TelefonPeer, message: JsonObject,
        channel: TelefonSecureChannel, generation: Long): NativeGalleryFileConnection {
        val receiveIntent = synchronized(this) {
            if (currentNativeFileTransportPeer(sessionPeer.device_id, sessionPeer.static_public, channel, generation) == null)
                DeviceFileControl.fail("file_control_native_channel_changed")
            galleryFileConnection?.let {
                if (it.channel !== channel || it.isEnded) DeviceFileControl.fail("gallery_file_connection_busy")
                return it
            }
            if (!nativeGalleryHandlersReady || message["kind"] != JsonPrimitive(DeviceFileControl.KIND))
                DeviceFileControl.fail("file_control_native_handler_unavailable")
            val packet = DeviceFileControlEnvelope.validate(message)
            if (currentNativeFileIdentity(sessionPeer.device_id, sessionPeer.static_public, channel, generation) == null)
                DeviceFileControl.fail("file_control_native_activation_required")
            when {
                packet.grants.receiveFiles -> null
                packet.grants.sendFiles -> currentPrivatePcReceiveActivation(sessionPeer, channel, generation)
                    ?: DeviceFileControl.fail("file_control_native_activation_required")
                else -> DeviceFileControl.fail("file_control_native_activation_required")
            }
        }
        val canceled = java.util.concurrent.atomic.AtomicBoolean(false)
        val candidate = java.util.concurrent.atomic.AtomicReference<NativeGalleryFileConnection?>()
        fun create(): NativeGalleryFileConnection {
            fun live() = !canceled.get() && nativeGalleryHandlersReady
            fun activationLive() = live() && System.currentTimeMillis() < message.long("expires_ms") &&
                (receiveIntent == null || currentPrivatePcReceiveActivation(sessionPeer, channel, generation) === receiveIntent)
            if (!activationLive()) DeviceFileControl.fail("file_control_native_activation_expired")
            DeviceFileControlEnvelope.validate(message)
            if (receiveIntent == null)
                prepareNativeFileRelationshipForExplicitActivation(sessionPeer.device_id, sessionPeer.static_public,
                    channel, generation, ::activationLive)
            val connection = openNativeGalleryFileConnection(sessionPeer.device_id, sessionPeer.static_public,
                channel, generation, ::live)
            candidate.set(connection)
            try {
                if (!activationLive()) DeviceFileControl.fail("file_control_native_activation_expired")
                DeviceFileControlEnvelope.validate(message)
                return connection
            } catch (error: Exception) { connection.close(); throw error }
        }
        if (android.os.Looper.myLooper() == android.os.Looper.getMainLooper()) return create()
        val ui = android.os.Handler(android.os.Looper.getMainLooper())
        val task = java.util.concurrent.FutureTask<NativeGalleryFileConnection> { create() }
        val remaining = minOf(5_000L, message.long("expires_ms") - System.currentTimeMillis())
        if (remaining <= 0 || !ui.post(task)) DeviceFileControl.fail("gallery_permission_foreground_required")
        try {
            return task.get(remaining, java.util.concurrent.TimeUnit.MILLISECONDS)
        } catch (error: Exception) {
            canceled.set(true) // Revoke even a running/late factory before UI cleanup.
            task.cancel(false)
            ui.post { candidate.get()?.close() }
            if (error is InterruptedException) Thread.currentThread().interrupt()
            val cause = (error as? java.util.concurrent.ExecutionException)?.cause
            if (cause is RuntimeException) throw cause
            DeviceFileControl.fail("file_control_native_activation_interrupted")
        }
    }

    private fun currentPrivatePcReceiveActivation(peer: TelefonPeer, channel: TelefonSecureChannel,
        generation: Long): MediaSyncTransport.IntentToken? {
        if (!privatePcReceiveChecked || !nativeGalleryHandlersReady || Build.VERSION.SDK_INT < 30) return null
        val current = currentNativeFilePeer(peer.device_id, peer.static_public, channel, generation, nativeGalleryHandlersReady)
            ?: return null
        val settings = privateMediaSettings(channel) ?: return null
        if (nativePcImageBatchChecked && synchronized(this) { mediaSupportReaders[channel]?.imageBatch }?.supports(channel) == true) {
            val images = settings.incomingIntentFor(GalleryMediaType.IMAGES)
            if (images?.privatePcImageBatchOnly() == true) return images
            if (nativePcMixedChecked && nativeGalleryVideoHandlersReady && current.videoSupported &&
                images?.privatePcMixed() == true && settings.incomingIntentFor(GalleryMediaType.VIDEO) === images) return images
        }
        if (!nativePcVideoReceiveChecked || !nativeGalleryVideoHandlersReady || !current.videoSupported) return null
        return settings.incomingIntentFor(GalleryMediaType.VIDEO)?.takeIf { it.privatePcVideoOnly() }
    }

    private fun currentNativeFileTransportPeer(peerId: String, publicKey: String,
        channel: TelefonSecureChannel, generation: Long): TelefonPeer? {
        if (!sessionTransportAktuell(channel, generation) || nativeFileOwnDecisions[channel]?.own == false) return null
        return runCatching { storage.fileAuthorityPeers().peer }.getOrNull()?.takeIf { it.device_id == peerId && it.static_public == publicKey }
    }

    @Synchronized private fun observeNativeFileOwnDecision(sessionPeer: TelefonPeer, message: JsonObject,
        reply: JsonObject, channel: TelefonSecureChannel, generation: Long, sent: Boolean) {
        if (message["kind"] != JsonPrimitive("personal_sync.settings") ||
            activeChannel !== channel || generation != pairingGeneration || !serviceRunning || !storage.enabled() ||
            reply["type"] != JsonPrimitive("ack") || reply["message_id"] != message["message_id"] ||
            reply["status"] !in setOf(JsonPrimitive("accepted"), JsonPrimitive("duplicate")) ||
            System.currentTimeMillis() >= message.long("expires_ms") || !queue.receivedMatches(sessionPeer.device_id, message)) return
        val peer = runCatching { storage.fileAuthorityPeers().peer }.getOrNull() ?: return
        if (peer.device_id != sessionPeer.device_id || peer.static_public != sessionPeer.static_public) return
        val own = (message["body"] as? JsonObject)?.get("own_device") as? JsonPrimitive ?: return
        val value = own.content.toBooleanStrictOrNull() ?: return
        if (value && !sent) return // Failed secure writes never create positive evidence.
        val previous = nativeFileOwnDecisions[channel]
        // Exact retry of the current receipt is harmless. An older positive
        // receipt must never undo a later withdrawal on the same channel.
        if (value && reply["status"] == JsonPrimitive("duplicate") && previous != null && previous.message != message) return
        nativeFileOwnDecisions[channel] = NativeFileOwnDecision(value, message)
    }

    /** Only the explicit native own-PC activation command may initialize a
     * legacy relationship's CLOSED file metadata. It must then perform a fresh
     * file-control handshake before any policy configuration or source access.
     */
    @Synchronized internal fun prepareNativeFileRelationshipForExplicitActivation(peerId: String, publicKey: String,
        channel: TelefonSecureChannel, generation: Long, handlersReady: () -> Boolean): TelefonPeer {
        val peer = currentNativeFileTransportPeer(peerId, publicKey, channel, generation)
            ?: DeviceFileControl.fail("file_pairing_native_channel_changed")
        fun permitted(): Boolean {
            val live = currentNativeFileTransportPeer(peerId, publicKey, channel, generation) ?: return false
            return handlersReady() && live.state == "paired" && live.own_device && live.remote_own_device &&
                live.remote_device_status_available && DeviceFileControl.DISCOVERY_VERSION in live.remote_device_status_versions &&
                live.copy(file_pairing_epoch = peer.file_pairing_epoch) == peer
        }
        if (!permitted()) DeviceFileControl.fail("file_pairing_native_activation_revoked")
        return storage.initializeFilePairingEpoch(peer, ::permitted)
    }

    private fun actorSourceRevision(peerId: String, publicKey: String,
        channel: TelefonSecureChannel, generation: Long, completionOnly: Boolean): String? {
        if (!sessionTransportAktuell(channel, generation)) return null
        val peer = safePeer()?.takeIf { it.device_id == peerId && it.static_public == publicKey } ?: return null
        val session = noteSessions[channel] ?: return null
        val capabilities = sharedLocalCapabilities()
        if (session.actorOwnDecision != true || !PersonalSyncActor.supported(peer, capabilities) || !contentScopeControlsReady(peer, session)) return null
        val historicalContext = personalActorHistoricalHandoffs.values.filter { saved ->
            saved.handle.peerId == peerId && saved.publicKey == publicKey && saved.channel === channel && saved.generation == generation &&
                personalActorHandles[saved.handle.runId] === saved.handle && personalActorTransports[saved.handle.runId] === channel
        }
        if (!completionOnly && historicalContext.any { personalActorCompletions[it.handle.runId]?.completed != true }) return null
        return synchronized(Ablage.SCHREIBSPERRE) {
            if (!sessionTransportAktuell(channel, generation)) return@synchronized null
            val documents = Ablage.hole(context)
            if (!documents.synchronisationsSchreibbar()) return@synchronized null
            val live = PersonalSync.livePersonalContent(documents.bestand.value)
            val epoch = documents.baum.value.syncEpoch
            val manifest = session.localContentScope ?: return@synchronized null
            val settings = sharedPreferences.read(sharedBinding(peer)) ?: return@synchronized null
            val preference = (settings.getValue("settings") as JsonObject).getValue("content_mode")
            // Only a private actual-save handoff may bridge this exact live
            // delta for TERMINAL METADATA. Normal data/source remains closed.
            val historical = if (completionOnly && historicalContext.isNotEmpty()) {
                val saved = historicalContext.singleOrNull() ?: return@synchronized null
                if (saved.beforeScope != manifest || saved.savedBook != documents.personalActorSavedBookState() ||
                    saved.afterLive != live || session.contentScopeSelection != saved.beforeLive) return@synchronized null
                saved
            } else null
            val acceptedLive = historical?.beforeLive ?: live
            val parts = maxOf(1, (acceptedLive.notes.size + acceptedLive.tasks.size + 255) / 256)
            if (session.contentScopeSelection != acceptedLive || session.contentScopeRestoreEpoch != epoch ||
                session.contentScopePreference != preference || session.contentScopeMessages.isNotEmpty() ||
                session.contentScopeAccepted != (0 until parts).toSet()) return@synchronized null
            val snapshot = buildJsonObject {
                put("profile", JsonPrimitive(sharedActor)); put("peer_id", JsonPrimitive(peerId))
                put("public_key", JsonPrimitive(publicKey)); put("connection", JsonPrimitive(session.actorSourceEpoch))
                put("remote_own_revision", JsonPrimitive(session.actorOwnRevision))
                put("pairing_generation", JsonPrimitive(generation)); put("lifecycle_generation", JsonPrimitive(lifecycleGeneration))
                put("transport", JsonPrimitive(requireNotNull(activeTransport).first.name))
                put("restore_epoch", JsonPrimitive(epoch))
                if (completionOnly) put("purpose", JsonPrimitive("actor_terminal_receipt_only"))
                else put("scope", PhoneContentScope.reference(manifest))
                put("settings", settings)
                put("local_capabilities", JsonObject(listOf("personal_notes_sync", "personal_tasks_sync").associateWith { name ->
                    val value = capabilities.getValue(name)
                    buildJsonObject { put("available", JsonPrimitive(value.available)); put("versions", JsonArray(value.versions.map(::JsonPrimitive))) }
                }))
                put("controls", JsonArray(listOf(peer.capabilities_revision, peer.grants_revision,
                    peer.remote_capabilities_revision, peer.remote_grants_revision).map(::JsonPrimitive)))
                put("deletions", JsonArray(listOf(peer.personal_deletions_sync_granted, peer.remote_personal_deletions_sync_granted).map(::JsonPrimitive)))
                put("remote_notes_versions", JsonArray(peer.remote_personal_notes_sync_versions.map(::JsonPrimitive)))
                put("remote_tasks_versions", JsonArray(peer.remote_personal_tasks_sync_versions.map(::JsonPrimitive)))
            }
            val clear = TelefonKanonisch.bytes(snapshot)
            try {
                val mac = javax.crypto.Mac.getInstance("HmacSHA256")
                mac.init(javax.crypto.spec.SecretKeySpec(actorSourceKey, "HmacSHA256"))
                val revision = mac.doFinal(clear).joinToString("") { "%02x".format(it) }
                if (historical != null && revision != historical.authority) null else revision
            } finally { clear.fill(0) }
        }
    }

    private fun queueContentScope(peer: TelefonPeer, session: PersonalNoteSession?) {
        val historical = personalActorHistoricalHandoffs.filter { (_, saved) -> saved.handle.peerId == peer.device_id &&
            saved.publicKey == peer.static_public && noteSessions[saved.channel] === session }
        if (historical.any { (run, _) -> personalActorCompletions[run]?.completed != true }) return
        historical.keys.forEach { personalActorHistoricalHandoffs.remove(it) }
        if (session != null && sharedControlsReady(peer, session)) {
            val settings = sharedPreferences.read(sharedBinding(peer))
            if (settings != null && session.sharedSent == settings && session.sharedReceived == settings &&
                SharedSyncSettings.effective(settings)["content_mode"] != JsonPrimitive("phone_scope")) {
                pendingScopedSync = null
                val preference = (settings.getValue("settings") as JsonObject).getValue("content_mode") as JsonObject
                if (session.localContentScope != null || session.contentScopePreference != preference) {
                    queue.purgeStaleScopedRuns(sharedBinding(peer), sharedPreferences, null)
                    queue.removeKind(peer.device_id, PhoneContentScope.KIND)
                    session.localContentScope = null; session.contentScopeSelection = null
                    session.contentScopeMessages.clear(); session.contentScopeAccepted.clear()
                    session.contentScopePreference = preference
                }
                return
            }
        }
        if (!contentScopeControlsReady(peer, session) || session == null) return
        val live = PersonalSync.livePersonalContent(Ablage.hole(context).bestand.value)
        val restoreEpoch = Ablage.hole(context).baum.value.syncEpoch
        val binding = sharedBinding(peer)
        val preferences = requireNotNull(sharedPreferences.read(binding)).getValue("settings") as JsonObject
        val preference = preferences.getValue("content_mode") as JsonObject
        val previous = session.localContentScope
        val current = if (previous != null && session.contentScopeSelection == live && session.contentScopeRestoreEpoch == restoreEpoch) previous
            else sharedPreferences.localContentScope(binding, restoreEpoch, live.notes, live.tasks)
        session.contentScopeSelection = live
        session.contentScopeRestoreEpoch = restoreEpoch
        if (current != previous || session.contentScopePreference != preference) {
            val documents = Ablage.hole(context)
            val saved = documents.personalActorSavedBookState()
            val terminalRuns = personalActorCompletions.filter { (run, completion) ->
                personalActorHandles[run]?.peerId == peer.device_id && personalActorTransports[run]?.let { noteSessions[it] === session } == true &&
                    personalActorKeys[run] == peer.static_public && personalActorBooks[run] === documents.bestand.value &&
                    !completion.completed && completion.savedBook == saved && completion.expectedMembers == current["members"]
            }.keys
            queue.purgeStaleScopedRuns(binding, sharedPreferences, PhoneContentScope.reference(current), terminalRuns)
            queue.removeKind(peer.device_id, PhoneContentScope.KIND)
            session.localContentScope = current
            session.contentScopePreference = preference
            session.contentScopeMessages.clear(); session.contentScopeAccepted.clear()
        }
        if (queue.hasKind(peer.device_id, PhoneContentScope.KIND)) return
        val partCount = maxOf(1, (live.notes.size + live.tasks.size + 255) / 256)
        if (session.contentScopeAccepted.size == partCount) return
        val parts = PhoneContentScope.chunks(current)
        session.contentScopeMessages.clear()
        for ((index, part) in parts.withIndex()) if (index !in session.contentScopeAccepted) {
            val message = queue.queue(peer.device_id, PhoneContentScope.KIND, part, 60_000)
            session.contentScopeMessages[message.string("message_id")] = index
        }
    }

    private fun scopedDataManifest(peer: TelefonPeer, kind: String, body: JsonObject, session: PersonalNoteSession?): JsonObject? {
        if (kind == "personal_sync.deletion_decision") return null;
        val runId = (body["run_id"] as? JsonPrimitive)?.content ?: return null
        if (!queue.containsScopedRun(peer.device_id, runId)) return null
        check(contentScopeControlsReady(peer, session))
        val reference = requireNotNull(queue.scopedRunReference(sharedBinding(peer), sharedPreferences, runId))
        synchronized(Ablage.SCHREIBSPERRE) {
            queueContentScope(peer, session)
            val manifest = requireNotNull(session?.localContentScope)
            PhoneContentScope.requireCurrent(reference, manifest)
            check(kind in setOf("personal_sync.request", "personal_sync.batch", "personal_sync.report",
                "personal_sync.attachment_request", "personal_sync.attachment_chunk", "personal_sync.attachment_result", "personal_sync.deletion_proposals"))
            if (kind == "personal_sync.batch") {
                val members = manifest.getValue("members") as JsonObject
                val notes = (members.getValue("notes") as JsonArray).map { (it as JsonPrimitive).content }.toSet()
                val tasks = (members.getValue("tasks") as JsonArray).map { (it as JsonPrimitive).content }.toSet()
                for (raw in body.getValue("records") as JsonArray) {
                    val record = raw as JsonObject
                    check(when (record.string("kind")) { "note" -> record.string("id") in notes; "task" -> record.string("id") in tasks; else -> true })
                }
            }
            return manifest
        }
    }

    private fun queueScopedContentRun(peer: TelefonPeer, session: PersonalNoteSession?) {
        val intent = pendingScopedSync ?: return
        if (intent.deviceId != peer.device_id || intent.publicKey != peer.static_public ||
            android.os.SystemClock.elapsedRealtime() >= intent.deadline) {
            if (intent.actorRun) personalActorHandles[intent.correlatedRunId]?.let(::stopPersonalActor)
            pendingScopedSync = null; return
        }
        val connectionChannel = intent.connectionChannel
        if (connectionChannel != null && (activeChannel !== connectionChannel || noteSessions[connectionChannel] !== session ||
                !sessionTransportAktuell(connectionChannel, pairingGeneration) ||
                commonValues(peer)?.get("auto_mode") != JsonPrimitive("connection"))) {
            pendingScopedSync = null; return
        }
        if (intent.actorRun) {
            val handle = personalActorHandles[intent.correlatedRunId]
            if (handle == null) { pendingScopedSync = null; return }
            if (runCatching { personalActorJournal.withActive(handle) {} }.isFailure) {
                stopPersonalActor(handle); return
            }
        }
        if (!contentScopeControlsReady(peer, session) || session == null) return
        val manifest = session.localContentScope ?: return
        val members = manifest.getValue("members") as JsonObject
        val notes = (members.getValue("notes") as JsonArray).map { (it as JsonPrimitive).content }.toSet()
        val tasks = (members.getValue("tasks") as JsonArray).map { (it as JsonPrimitive).content }.toSet()
        val partCount = maxOf(1, (notes.size + tasks.size + 255) / 256)
        if (session.contentScopeAccepted.size != partCount) return
        if (queue.hasActiveScopedRun(peer.device_id)) return
        if (intent.trigger == "auto_wifi" && activeTransport?.first != TelefonTransportArt.WIFI) return
        synchronized(Ablage.SCHREIBSPERRE) {
            val prepareSnapshot = {
                val selection = io.gitlab.maik3531.magnolienotes.daten.PersonalContentSelection(notes, tasks)
                val modules = listOf("notes", "tasks")
                val format = if (connectionChannel == null) negotiatedPersonalFormat(peer, modules) else {
                    val advertised = connectionAdvertisement(peer, session)
                        ?: throw java.io.IOException("Connection automation has not been advertised on this reader.")
                    checkNotNull(connectionFormats(peer, modules, sharedLocalCapabilities(), advertised).lastOrNull())
                }
                val runId = intent.correlatedRunId ?: UUID.randomUUID().toString()
                val request = buildJsonObject {
                    put("format", JsonPrimitive(format)); put("run_id", JsonPrimitive(runId)); put("trigger", JsonPrimitive(intent.trigger))
                    put("modules", JsonArray(modules.map(::JsonPrimitive)))
                }
                val documents = Ablage.hole(context)
                val authority = connectionChannel?.let { connectionRequestAuthority(peer, session, request) }
                val requireCurrent: (() -> Unit)? = authority?.let { captured ->
                    {
                        val current = checkNotNull(safePeer())
                        check(activeChannel === connectionChannel && session.localContentScope == manifest &&
                            session.contentScopeRestoreEpoch == documents.baum.value.syncEpoch &&
                            session.contentScopeAccepted == (0 until partCount).toSet() &&
                            PersonalSync.livePersonalContent(documents.bestand.value) == selection &&
                            connectionRequestAuthority(current, session, request) == captured)
                    }
                }
                requireCurrent?.invoke()
                // Reconcile is a separate encrypted document write; never queue an unwritten snapshot.
                val snapshot = documents.personalSyncScopedSnapshot(selection, peer.device_id, format, requireCurrent)
                val saved = if (connectionChannel == null) null else checkNotNull(documents.personalActorSavedBookState())
                val requestMessage = TelefonNachrichten.message("personal_sync.request", request, 3_600_000)
                val batches = buildSnapshotBatches(runId, snapshot.records, false, format).first
                val advertised = batches.flatMap(PersonalSyncProtokoll::decodeBatch).filter { it.kind == "note" }
                    .flatMap { (it.value["attachments"] as? JsonArray).orEmpty() }.map { (it as JsonObject).string("sha256") }.toSet()
                val attachments = snapshot.attachments.filterKeys(advertised::contains).map { (hash, value) ->
                    Triple(hash, (value.descriptor["mime"] as JsonPrimitive).content, value.bytes) }
                val nativeProposals = if (intent.actorRun) nativeActorDeletionProposals(peer, requestMessage, selection) else emptyList()
                val requireSaved: (() -> Unit)? = requireCurrent?.let { current ->
                    { current(); check(documents.personalActorSavedBookState() == saved) }
                }
                val enqueue = { queue.queueScopedRequest(sharedBinding(peer), sharedPreferences, requestMessage,
                    PhoneContentScope.reference(manifest), batches, attachments, actorRun = intent.actorRun,
                    nativeActorProposals = nativeProposals, connectionAuthority = authority, requireCurrent = requireSaved) }
                val queued = if (intent.actorRun) personalActorJournal.withActive(checkNotNull(personalActorHandles[runId])) { enqueue() }
                    else enqueue()
                if (queued) {
                    // An expired intent without a committed request does not consume the reader's start.
                    if (connectionChannel != null) session.connectionAutoCommitted = true
                    if (intent.actorRun) personalActorBooks[runId] = Ablage.hole(context).bestand.value
                    pendingScopedSync = null
                }
            }
            if (intent.actorRun) {
                val handle = personalActorHandles[intent.correlatedRunId]
                if (handle == null) { pendingScopedSync = null; return }
                try { personalActorJournal.withActive(handle) {}; prepareSnapshot() }
                catch (error: Exception) { stopPersonalActor(handle); return }
            } else if (connectionChannel != null) {
                try { prepareSnapshot() }
                catch (_: java.io.IOException) { return }
                catch (_: android.database.sqlite.SQLiteException) { return }
                catch (_: IllegalStateException) { pendingScopedSync = null }
            } else prepareSnapshot()
        }
    }

    /** Native observation only. Never called by wire admission/public tools and
     * never retained as action/data/ACK authority after this locked operation. */
    @Synchronized internal fun observePersonalActorIncomingTargets(handle: PersonalActorHandle,
        targets: List<JsonObject>): List<JsonObject> = synchronized(Ablage.SCHREIBSPERRE) {
        require(targets.size in 1..256) { "actor_target_capacity" }
        require(personalActorHandles[handle.runId] === handle) { "actor_target_owner_changed" }
        val channel = requireNotNull(personalActorTransports[handle.runId])
        val publicKey = requireNotNull(personalActorKeys[handle.runId])
        val generation = pairingGeneration
        val documents = Ablage.hole(context)
        val current = {
            personalActorJournal.withActive(handle) {}
            val peer = requireNotNull(safePeer())
            check(peer.device_id == handle.peerId && peer.static_public == publicKey &&
                peer.personal_deletions_sync_granted && peer.remote_personal_deletions_sync_granted &&
                commonValues(peer)?.get("skip_deletions") == JsonPrimitive(false)) { "actor_deletions_not_granted" }
            currentActorSource(handle.peerId, publicKey, channel, generation)
        }
        val observation = PersonalActorIncomingTargetObservation(handle.peerId, handle.runId,
            { current() != null }, current, { documents.bestand.value },
            { documents.personalActorSavedBookState() }, { noteSessions[channel]?.localContentScope })
        observation.observeMany(handle.runId, targets)
    }

    private fun personalActorTargetOriginCurrent(handle: PersonalActorHandle): Pair<String, JsonObject> {
        require(personalActorHandles[handle.runId] === handle) { "actor_target_owner_changed" }
        personalActorJournal.withActive(handle) {}
        val channel = requireNotNull(personalActorTransports[handle.runId])
        val publicKey = requireNotNull(personalActorKeys[handle.runId])
        val peer = requireNotNull(safePeer())
        check(peer.device_id == handle.peerId && peer.static_public == publicKey &&
            peer.personal_deletions_sync_granted && peer.remote_personal_deletions_sync_granted &&
            commonValues(peer)?.get("skip_deletions") == JsonPrimitive(false)) { "actor_deletions_not_granted" }
        val request = queue.personalRun(peer.device_id, handle.runId)
        check(queue.isActorRun(peer.device_id, handle.runId) && request?.string("trigger") == "manual" &&
            !queue.personalDirectionApplied(peer.device_id, handle.runId, true)) { "actor_target_origin_run_retired" }
        val source = checkNotNull(currentActorSource(peer.device_id, publicKey, channel, pairingGeneration)) { "actor_source_changed" }
        val scope = checkNotNull(noteSessions[channel]?.localContentScope)
        return source to scope
    }

    /** Authenticated receive ONLY. Never invoked by raw journal storage or caller JSON. */
    private fun quarantinePersonalActorIncomingTargets(handle: PersonalActorHandle, wire: JsonObject) {
        personalActorJournal.validateIncomingTargetWire(handle, wire)
        val (source, scope) = personalActorTargetOriginCurrent(handle)
        val now = System.currentTimeMillis(); val elapsed = android.os.SystemClock.elapsedRealtime()
        val origin = personalActorTargetOrigins.getOrPut(handle.runId) {
            PersonalActorIncomingTargetOrigin(handle.runId, source, scope, now, elapsed)
        }
        origin.capture(wire, source, scope, now, elapsed)
        val after = personalActorTargetOriginCurrent(handle)
        origin.current(after.first, after.second, System.currentTimeMillis(), android.os.SystemClock.elapsedRealtime())
    }

    /** Native-only provenance handoff, no public tool/wire route, data/save or ACK rights. */
    @Synchronized internal fun readPersonalActorIncomingTargetFrames(handle: PersonalActorHandle): List<JsonObject> =
        synchronized(Ablage.SCHREIBSPERRE) {
            val (source, scope) = personalActorTargetOriginCurrent(handle)
            val origin = checkNotNull(personalActorTargetOrigins[handle.runId]) { "actor_target_origin_missing" }
            val frames = origin.read(source, scope, System.currentTimeMillis(), android.os.SystemClock.elapsedRealtime())
            frames.forEach { personalActorJournal.validateIncomingTargetWire(handle, it) }
            val after = personalActorTargetOriginCurrent(handle)
            origin.current(after.first, after.second, System.currentTimeMillis(), android.os.SystemClock.elapsedRealtime())
            frames
        }

    /** Operation-local native review; no book closures/review object retained after return.
     * In particular, the existing current-live-selection/source guard is NOT relaxed. */
    @Synchronized internal fun reviewPersonalActorIncomingTargets(handle: PersonalActorHandle,
        expectedRevision: String? = null, choices: List<JsonObject>? = null): JsonObject = synchronized(Ablage.SCHREIBSPERRE) {
        require((choices == null) == (expectedRevision == null) &&
            (expectedRevision == null || Regex("[a-f0-9]{64}").matches(expectedRevision)))
        val copied = choices?.map { TelefonKanonisch.json.parseToJsonElement(it.toString()).jsonObject }
        val documents = Ablage.hole(context)
        val review = PersonalActorIncomingTargetChoiceReview(handle.runId,
            { readPersonalActorIncomingTargetFrames(handle) }, { observePersonalActorIncomingTargets(handle, it) },
            { personalActorTargetOriginCurrent(handle).first }, { personalActorTargetOriginCurrent(handle).second },
            { documents.personalActorSavedBookState() })
        if (copied == null) review.review() else review.draftChoices(requireNotNull(expectedRevision), copied)
    }

    /** Called only while preparing the actual native scoped snapshot under the
     * book lock. No preview/wire target can become an outgoing native proposal.
     * Removed note/task memberships outside this scope are intentionally denied;
     * this does not widen a data owner to historical scope membership. */
    private fun nativeActorDeletionProposals(peer: TelefonPeer, request: JsonObject,
        selection: PersonalContentSelection): List<JsonObject> {
        if (!peer.personal_deletions_sync_granted || !peer.remote_personal_deletions_sync_granted ||
            commonValues(peer)?.get("skip_deletions") != JsonPrimitive(false)) return emptyList()
        val documents = Ablage.hole(context)
        requireNotNull(documents.personalActorSavedBookState()) { "native_book_not_saved" }
        val proposals = PersonalSync.proposals(documents.bestand.value, peer.device_id).filter { when (it.kind) {
            "note" -> it.id in selection.notes
            "task" -> it.id in selection.tasks
            "attachment" -> it.parent_id in selection.notes
            else -> false
        } }
        require(proposals.size <= 256) { "actor_capacity" }
        val chunks = proposals.chunked(32)
        val batch = UUID.randomUUID().toString()
        return chunks.mapIndexed { index, chunk ->
            TelefonNachrichten.message("personal_sync.deletion_proposals", buildJsonObject {
                put("format", 1); put("run_id", request.getValue("body").jsonObject.string("run_id"))
                put("proposal_batch_id", batch); put("sequence", index); put("last", index == chunks.lastIndex)
                put("proposals", JsonArray(chunk.map { proposal -> buildJsonObject {
                    put("proposal_id", proposal.proposal_id); put("kind", proposal.kind); put("id", proposal.id); put("parent_id", proposal.parent_id)
                    put("clock", JsonArray(proposal.clock.map { buildJsonObject { put("actor_id", it.actor_id); put("counter", it.counter) } }))
                    put("prior_hash", proposal.prior_hash); put("deleted_ms", proposal.deleted_ms)
                    put("label", proposal.label.replace(Regex("[\\x00-\\x1f\\x7f]"), " ").take(120))
                } }))
            }, request.long("expires_ms") - request.long("created_ms"), request.long("created_ms"))
        }
    }

    @Synchronized internal fun changeSharedSetting(deviceId: String, publicKey: String, field: String,
                                                  value: JsonElement, initial: Map<String, JsonElement> = emptyMap()): JsonObject =
        synchronized(Ablage.SCHREIBSPERRE) {
            val peer = safePeer()?.takeIf { it.device_id == deviceId && it.static_public == publicKey && it.own_device }
                ?: throw TelefonProtokollFehler("Unbekannte Gegenstelle.")
            check(SharedSyncSettings.supported(peer, sharedLocalCapabilities()))
            val result = sharedPreferences.change(sharedBinding(peer), field, value, initial)
            queue.removeKind(peer.device_id, SharedSyncSettings.KIND)
            // Reconnect uses the existing authenticated-control exchange before sending.
            activeTransport?.second?.let { runCatching { it.close() } } ?: reconnect()
            refreshSharedPreferenceState()
            result
        }

    @Synchronized internal fun configureCommonPreferences(deviceId: String, publicKey: String,
        initial: Map<String, JsonElement>, field: String? = null, value: JsonElement? = null): JsonObject =
        synchronized(Ablage.SCHREIBSPERRE) {
            val peer = safePeer()?.takeIf { it.device_id == deviceId && it.static_public == publicKey && it.own_device }
                ?: throw TelefonProtokollFehler("Unbekannte Gegenstelle.")
            check(SharedSyncSettings.supported(peer, sharedLocalCapabilities()))
            val seed = SharedSyncSettings.create(sharedActor, initial)
            require(initial.keys == SharedSyncSettings.effective(seed).keys)
            val result = if (field == null) {
                require(value == null)
                sharedPreferences.initialize(sharedBinding(peer), initial)
            } else sharedPreferences.change(sharedBinding(peer), field, requireNotNull(value), initial)
            queue.removeKind(peer.device_id, SharedSyncSettings.KIND)
            applyCommonPreferences()
            refreshModules()
            if (activeTransport == null) reconnect() else wakeScopedSync(peer)
            result
        }

    @Synchronized private fun refreshSharedPreferenceState() {
        val selected = safePeer()
        val peer = selected?.takeIf { it.state == "paired" && it.own_device && SharedSyncSettings.supported(it, sharedLocalCapabilities()) }
        val body = peer?.let { sharedPreferences.read(sharedBinding(it)) }
        val session = activeChannel?.let { noteSessions[it] }
        _state.value = _state.value.copy(
            sharedPreferencesSupported = peer != null && SharedSyncSettings.supported(peer, sharedLocalCapabilities()),
            sharedPreferencesReady = peer != null && body != null && sharedControlsReady(peer, session) &&
                session?.sharedSent == body && session.sharedReceived == body,
            sharedPreferencesValues = body?.let { JsonObject(SharedSyncSettings.effective(it)) },
            sharedPreferencesInitial = peer?.let { JsonObject(initialCommonPreferences(it)) })
        refreshPersonalHeaderSync(selected)
    }

    private fun initialCommonPreferences(peer: TelefonPeer): Map<String, JsonElement> = mapOf(
        "content_mode" to JsonPrimitive(if (peer.personal_note_policy == null)
            "phone_scope" else peer.personal_note_policy.string("mode")),
        "auto_mode" to JsonPrimitive(if (storage.personalAutoWifi()) "wifi" else "manual"),
        "skip_deletions" to JsonPrimitive(storage.personalDeletionsConfigured() && !storage.personalDeletionsEnabled()),
        "custom_enabled" to JsonPrimitive(Ablage.hole(context).bestand.value.personalCustom.local?.get("enabled") == JsonPrimitive(true)),
        "time_enabled" to JsonPrimitive(TimeSyncProtokoll.initialEnabled(peer.personal_time_policy)),
        "time_mode" to JsonPrimitive("two_way"))

    private fun applyCommonPreferences() {
        val peer = safePeer()?.takeIf { it.own_device } ?: return
        val values = commonValues(peer) ?: return
        val deletions = values["skip_deletions"] == JsonPrimitive(false)
        val autoWifi = values["auto_mode"] == JsonPrimitive("wifi")
        noteSessions.values.forEach { session ->
            val start = session.pendingSharedWifiStart
            if (start != null && (!autoWifi || values["content_mode"] != JsonPrimitive(start.contentMode)))
                session.pendingSharedWifiStart = null
        }
        if (peer.personal_deletions_sync_granted != deletions || storage.personalAutoWifi() != autoWifi)
            setPersonalSync(true, peer.personal_notes_sync_granted, peer.personal_tasks_sync_granted, autoWifi, deletions, false)
    }
    private val bluetooth = TelefonBluetooth(context)
    internal var bluetoothListenerFactory: () -> TelefonRfcommListener = bluetooth::listen
    internal val bluetoothPairingRequest = MutableStateFlow<TelefonBluetoothAnfrage?>(null)
    @Volatile private var bluetoothListener: TelefonRfcommListener? = null
    @Volatile private var bluetoothSetupUntil = 0L
    private var bluetoothSetupTimer: java.util.Timer? = null
    private var bluetoothFinishRetried = ""
    @Volatile private var bluetoothBindingAddress = ""
    @Volatile private var bluetoothBindingUntil = 0L
    @Volatile private var bluetoothFirstSessionUntil = 0L
    private val bluetoothRecoveryHandler = android.os.Handler(android.os.Looper.getMainLooper())
    private val bluetoothRecoveryPoll = Runnable { reconnect() }
    private val incoming = EingehendeAnrufe(context)
    @Volatile private var activeTransport: Pair<TelefonTransportArt, TelefonRoehre>? = null
    @Volatile private var activeChannel: TelefonSecureChannel? = null
    @Volatile private var wifiAvailable = false
    @Volatile private var serviceRunning = false
    private var callPermissionSnapshot = TelefonModulStatus.missingCallPermissions(context).toSet()
    @Volatile private var lifecycleGeneration = 0L
    private val captureLock = Any()
    // Runtime only. dial_request v2 reuses client_ref as the exact outgoing call token.
    private data class OutgoingScope(val peerId: String, val identity: String, val callRef: String,
        val deadline: Long, val ended: Boolean = false)
    private var outgoingScope: OutgoingScope? = null // captureLock; never acquire the tracker lock inside it
    @Volatile private var pairingGeneration = 0L

    /** Bind all native source checks to the original pipe, including the
     * authentication/control phase before activeChannel is published. */
    @Synchronized internal fun sessionTransportAktuell(channel: TelefonSecureChannel, generation: Long,
        establishedOnly: Boolean = true): Boolean {
        if (!serviceRunning || !storage.enabled() || generation != pairingGeneration) return false
        val pipe = activeTransport?.second ?: return false
        if (!pipe.aktuell()) return false
        val original = sessionPipes[channel]
        if (original !== pipe) return false
        return activeChannel === channel || (!establishedOnly && activeChannel == null)
    }

    private fun pruefeSitzungsTransport(pipe: TelefonRoehre, generation: Long) = synchronized(this) {
        if (!serviceRunning || !storage.enabled() || generation != pairingGeneration || activeTransport?.second !== pipe)
            throw TelefonProtokollFehler("Die Verbindung ist nicht mehr aktuell.")
        pipe.pruefen()
    }

    private fun pruefeEmpfang() { receiveLifetime.get()?.invoke() }

    /** Recheck the receive source after waiting for the actual native writer. */
    private inline fun <T> empfangSchreiben(aktion: () -> T): T = synchronized(Ablage.SCHREIBSPERRE) {
        pruefeEmpfang()
        aktion()
    }

    internal fun <T> peerEffect(expected: TelefonPeer, generation: Long, effect: (TelefonPeer) -> T): T = synchronized(this) {
        // Only an active receive/session scope installs this check. Independent
        // local configuration stays usable while a network permission is absent.
        pruefeEmpfang()
        val current = safePeer()?.takeIf { generation == pairingGeneration &&
            it.device_id == expected.device_id && it.static_public == expected.static_public }
            ?: throw TelefonProtokollFehler("Unbekannte Gegenstelle.")
        effect(current)
    }

    fun serviceStarted() {
        val generation = synchronized(this) {
            if (serviceRunning || !storage.enabled()) return
            serviceRunning = true
            ++lifecycleGeneration
        }
        TelefonDatenbank(context).writableDatabase.close()
        runCatching { maintenance() }
        replayPendingDeletionDecisions()
        safePeer()?.let { peer ->
            // Runtime permissions may have changed while the service was stopped.
            queue.removeKind(peer.device_id, "capabilities.update")
            queue.removeKind(peer.device_id, "grants.update")
            queue.readyPersonalBatches().filter { it.first == peer.device_id }.forEach {
                synchronized(this) {
                    if (generation != lifecycleGeneration || !storage.enabled()) return
                    runCatching { completePersonalBatch(peer, it.second) }
                }
            }
        }
        refreshModules()
        synchronized(this) {
            if (generation != lifecycleGeneration || !serviceRunning || !storage.enabled()) return
            incoming.serviceStarted(storage.incomingCallsEnabled())
            _state.value = _state.value.copy(enabled = true, connection = TelefonVerbindungsstatus.OFFLINE, error = "")
            if (safePeer() == null) thread(name = "magnolie-phone-discovery", isDaemon = true) {
                runCatching { discover() }
            } else reconnect()
            runCatching { ensureBluetoothListener() }
        }
    }

    internal var contactReadSource: ContactReadSource = ContactReadAndroid(context)
    private val contactGroupWriter = ContactGroupWriteAndroid(context)
    private val contactValueWriter = ContactValueWriteAndroid(context)
    private val contactGroupTitleWriter = ContactGroupTitleWriteAndroid(context)
    internal var contactValueWritesEnabled = ContactValueWrite.RUNTIME_ENABLED
    internal var contactGroupTitleWritesEnabled = ContactGroupTitleWrite.RUNTIME_ENABLED
    private var contactGroupPermissionTicket: Triple<String, Pair<String, String>, Long>? = null
    @Synchronized fun beginContactGroupWritePermission(deviceId: String, publicKey: String): String? {
        val peer = safePeer()?.takeIf { it.own_device && it.state == "paired" && it.contacts_read_enabled } ?: return null
        if (peer.device_id != deviceId || peer.static_public != publicKey) return null
        val token = UUID.randomUUID().toString()
        contactGroupPermissionTicket = Triple(token, peer.device_id to peer.static_public, pairingGeneration)
        return token
    }
    @Synchronized fun completeContactGroupWritePermission(token: String, granted: Boolean) {
        val ticket = contactGroupPermissionTicket; contactGroupPermissionTicket = null
        val peer = safePeer() ?: return
        if (granted && peer.own_device && peer.state == "paired" && peer.contacts_read_enabled && contactGroupWriter.permission() &&
            ticket?.first == token && ticket.second == (peer.device_id to peer.static_public) && ticket.third == pairingGeneration)
            setContactGroupWriteEnabled(true, peer.device_id, peer.static_public)
    }
    @Synchronized fun setContactGroupWriteEnabled(enabled: Boolean, deviceId: String, publicKey: String) {
        setContactWriteEnabled(enabled, deviceId, publicKey)
    }
    @Synchronized fun setContactWriteEnabled(enabled: Boolean, deviceId: String, publicKey: String) {
        val peer = safePeer() ?: return
        if (peer.device_id != deviceId || peer.static_public != publicKey) return
        check(!enabled || peer.own_device && peer.state == "paired" && peer.contacts_read_enabled && contactGroupWriter.permission())
        contactGroupPermissionTicket = null; contactGroupWriter.clear(); contactValueWriter.clear(); contactGroupTitleWriter.clear()
        storage.rememberContactWriteChoice(deviceId, publicKey, enabled)
        storage.savePeer(peer.copy(contact_groups_write_enabled = enabled, contacts_write_enabled = enabled))
        closeTransport(); modulesChanged()
    }
    private var contactPermissionTicket: Triple<String, Pair<String, String>, Long>? = null
    @Synchronized fun beginContactReadPermission(deviceId: String, publicKey: String): String? {
        val peer = safePeer()?.takeIf { it.own_device && it.state == "paired" } ?: return null
        if (peer.device_id != deviceId || peer.static_public != publicKey) return null
        val token = UUID.randomUUID().toString()
        contactPermissionTicket = Triple(token, peer.device_id to peer.static_public, pairingGeneration)
        return token
    }
    @Synchronized fun completeContactReadPermission(token: String, granted: Boolean) {
        val ticket = contactPermissionTicket; contactPermissionTicket = null
        val peer = safePeer() ?: return
        if (granted && peer.own_device && peer.state == "paired" && ContactReadAndroid(context).permission() &&
            ticket?.first == token && ticket.second == (peer.device_id to peer.static_public) &&
            ticket.third == pairingGeneration) setContactReadEnabled(true, peer.device_id, peer.static_public)
    }
    @Synchronized fun setContactReadEnabled(enabled: Boolean, deviceId: String, publicKey: String) {
        val peer = safePeer() ?: return
        if (peer.device_id != deviceId || peer.static_public != publicKey) return
        contactPermissionTicket = null
        check(!enabled || peer.own_device && peer.state == "paired" && ContactReadAndroid(context).permission())
        storage.rememberContactReadChoice(deviceId, publicKey, enabled)
        if (!enabled) { contactGroupPermissionTicket = null; contactGroupWriter.clear(); contactValueWriter.clear(); contactGroupTitleWriter.clear() }
        storage.savePeer(peer.copy(contacts_read_enabled = enabled))
        closeTransport(); modulesChanged()
    }

    private var identifierEpoch = 0L
    private var identifierPermissionTicket: Triple<String, String, Long>? = null
    private var identifierPermissions = identifierPermissionMask()
    private val identifierRequests = mutableMapOf<String, Long>()
    private fun identifierPermissionMask(): Int = AndroidDeviceIdentifierSource(context).let {
        (if (it.phonePermission) 1 else 0) or (if (it.statePermission) 2 else 0)
    }
    private fun identifiersAllowed(peer: TelefonPeer): Boolean = peer.state == "paired" &&
        peer.own_device && peer.remote_own_device && peer.identifier_sharing_enabled &&
        identifierPermissionMask() and 1 != 0 && identifierPermissionMask() and peer.identifier_permission_mask == peer.identifier_permission_mask &&
        peer.device_status_granted && peer.remote_device_status_granted && peer.remote_device_status_available &&
        4 in peer.remote_device_status_versions

    @Synchronized fun beginIdentifierPermission(): String? {
        val peer = safePeer()?.takeIf { it.own_device && it.state == "paired" } ?: return null
        val token = UUID.randomUUID().toString()
        identifierPermissionTicket = Triple(token, peer.static_public, identifierEpoch)
        return token
    }
    @Synchronized fun completeIdentifierPermission(token: String, granted: Boolean) {
        val ticket = identifierPermissionTicket
        identifierPermissionTicket = null
        if (granted && ticket?.first == token && ticket.third == identifierEpoch &&
            safePeer()?.static_public == ticket.second) setIdentifierSharingEnabled(true)
    }
    @Synchronized fun setIdentifierSharingEnabled(enabled: Boolean) {
        identifierEpoch++; identifierPermissionTicket = null; identifierRequests.clear()
        val peer = safePeer() ?: return
        identifierPermissions = identifierPermissionMask()
        storage.savePeer(peer.copy(identifier_sharing_enabled = enabled && peer.own_device && identifierPermissions and 1 != 0,
            identifier_permission_mask = if (enabled) identifierPermissions else 0))
        closeTransport(); modulesChanged()
    }

    @Synchronized private fun refreshOwnIdentifierPermission(): Boolean {
        val peer = safePeer() ?: return false
        val mask = identifierPermissionMask()
        val enabled = peer.state == "paired" && peer.own_device && mask and 1 != 0
        val sharedMask = if (enabled) mask else 0
        if (peer.identifier_sharing_enabled == enabled && peer.identifier_permission_mask == sharedMask) return false
        storage.savePeer(peer.copy(identifier_sharing_enabled = enabled, identifier_permission_mask = sharedMask))
        identifierPermissions = mask
        identifierEpoch++; identifierPermissionTicket = null; identifierRequests.clear()
        return true
    }

    @Synchronized fun refreshModules() {
        if (refreshOwnIdentifierPermission()) controlStateChanged(reconnectAfterChange = false)
        refreshCustomAuthorization()
        val launcher = Intent(Intent.ACTION_MAIN).addCategory(Intent.CATEGORY_LAUNCHER)
        val apps = runCatching { @Suppress("DEPRECATION") context.packageManager.queryIntentActivities(launcher, 0)
            .filter { it.activityInfo.packageName != context.packageName }
            .distinctBy { it.activityInfo.packageName }
            .map { TelefonApp(it.activityInfo.packageName, it.loadLabel(context.packageManager).toString()) }
            .sortedBy { it.label.lowercase() } }.getOrDefault(emptyList())
        _state.value = _state.value.copy(peer = safePeer(), pairedComputers = savedComputers(), dialRequestEnabled = storage.dialRequestEnabled(),
            callsEnabled = storage.callsEnabled(), callPermissionsMissing = TelefonModulStatus.missingCallPermissions(context).isNotEmpty(),
            dialAvailable = TelefonModulStatus.dialResolvable(context), notificationsEnabled = storage.notificationsEnabled(),
            selectedPackages = storage.selectedPackages(), notificationApps = apps,
            notificationAccess = TelefonModulStatus.notificationAccess(context),
            incomingCallsEnabled = storage.incomingCallsEnabled(), incomingNumberEnabled = storage.incomingNumberEnabled(),
            answerCallsEnabled = storage.answerCallsEnabled(), personalOwnDevice = storage.personalOwnDevice(),
            personalNotesEnabled = storage.personalNotesEnabled(), personalTasksEnabled = storage.personalTasksEnabled(),
            personalAutoWifi = storage.personalAutoWifi(), personalDeletionsEnabled = storage.personalDeletionsEnabled(),
            personalNotesMode = safePeer()?.personal_note_policy?.string("mode") ?: PersonalNoteMode.IMPORT,
            personalSyncReport = storage.personalSyncReport())
        refreshSharedPreferenceState()
    }

    @Synchronized fun runtimePermissionsChanged() {
        screenDispatch.refresh()
        galleryFileConnection?.takeUnless { it.isEnded }?.let { owner ->
            runCatching { owner.runtime.nativeReadAccessChanged() }
        }
        val callPermissions = TelefonModulStatus.missingCallPermissions(context).toSet()
        val callsChanged = callPermissions != callPermissionSnapshot
        callPermissionSnapshot = callPermissions
        if (!TelefonModulStatus.dialPermissions(context)) synchronized(captureLock) { outgoingScope = null }
        val permissions = identifierPermissionMask()
        if (identifierPermissions and permissions != identifierPermissions) {
            identifierEpoch++; identifierPermissionTicket = null; identifierRequests.clear()
            closeTransport()
        }
        identifierPermissions = permissions
        if (context.checkSelfPermission(Manifest.permission.READ_PHONE_STATE) != PackageManager.PERMISSION_GRANTED ||
            storage.incomingNumberEnabled() && context.checkSelfPermission(Manifest.permission.READ_CALL_LOG) != PackageManager.PERMISSION_GRANTED) {
            closeTransport()
            queue.removeCallEvents()
        }
        if (_state.value.notificationAccess && !TelefonModulStatus.notificationAccess(context)) closeTransport()
        val previous = TelefonModulStatus.notifications(
            _state.value.selectedPackages, _state.value.notificationAccess)
        refreshModules()
        incoming.runtimePermissionsChanged()
        val current = TelefonModulStatus.notifications(
            _state.value.selectedPackages, _state.value.notificationAccess)
        if (!_state.value.notificationAccess) queue.purgeNotifications(emptySet())
        if (previous != current || callsChanged) controlStateChanged()
    }

    @Synchronized fun setCallsEnabled(value: Boolean) {
        val enabled = value && TelefonModulStatus.dialResolvable(context)
        if (!enabled) closeTransport()
        synchronized(captureLock) {
            storage.setCallsEnabled(enabled)
            if (!enabled) { outgoingScope = null; queue.removeCallEvents() }
        }
        incoming.setIncomingListening(enabled)
        modulesChanged()
    }

    @Synchronized fun setDialRequestEnabled(value: Boolean) {
        if (value && !TelefonModulStatus.dialResolvable(context))
            throw TelefonProtokollFehler("Kein Systemwähler verfügbar.")
        synchronized(captureLock) {
            storage.setDialRequestEnabled(value)
            if (!value) { outgoingScope = null; queue.removeCallEvents() }
        }
        if (!value) closeTransport()
        modulesChanged()
    }
    @Synchronized fun setIncomingCallsEnabled(value: Boolean) {
        if (!value) closeTransport()
        synchronized(captureLock) {
            storage.setIncomingCallsEnabled(value)
            if (!value) queue.removeCallEvents()
        }
        incoming.setIncomingListening(value); modulesChanged()
    }
    @Synchronized fun setIncomingNumberEnabled(value: Boolean) {
        if (!value) closeTransport()
        synchronized(captureLock) {
            storage.setIncomingNumberEnabled(value)
            if (!value) queue.removeCallEvents()
        }
        modulesChanged()
    }
    fun setAnswerCallsEnabled(value: Boolean) { storage.setAnswerCallsEnabled(value); modulesChanged() }
    @Synchronized fun initializePersonalDefaults(reconnectAfterChange: Boolean = true) {
        val peer = safePeer()?.takeIf { it.state == "paired" } ?: return
        val own = true // The authenticated, completed pairing confirms this relationship.
        val notes = own && storage.personalNotesEnabled()
        val tasks = own && storage.personalTasksEnabled()
        val deletions = own && storage.personalDeletionsEnabled()
        val contacts = own && ContactReadAndroid(context).permission() &&
            storage.rememberedContactReadChoice(peer.device_id, peer.static_public)
        val contactWrite = storage.rememberedContactWriteChoice(peer.device_id, peer.static_public)
        val groupWrite = contactWrite && storage.rememberedContactGroupWriteChoice(peer.device_id, peer.static_public)
        val contactsChanged = peer.contacts_read_enabled != contacts || peer.contact_groups_write_enabled != groupWrite || peer.contacts_write_enabled != contactWrite
        if (contactsChanged) storage.savePeer(peer.copy(contacts_read_enabled = contacts, contact_groups_write_enabled = groupWrite, contacts_write_enabled = contactWrite))
        if (peer.own_device == own && peer.personal_notes_sync_granted == notes &&
            peer.personal_tasks_sync_granted == tasks && peer.personal_deletions_sync_granted == deletions) {
            if (contactsChanged) modulesChanged(reconnectAfterChange)
            return
        }
        setPersonalSync(own, notes, tasks, storage.personalAutoWifi(), deletions, reconnectAfterChange, rememberDeletions = false)
    }

    @Synchronized fun setPersonalSyncMode(autoWifi: Boolean, skipDeletions: Boolean, reconnectAfterChange: Boolean = true) {
        check(safePeer()?.state == "paired")
        setPersonalSync(true, true, true, autoWifi, !skipDeletions, reconnectAfterChange)
    }

    @Synchronized fun setPersonalSync(own: Boolean, notes: Boolean, tasks: Boolean, autoWifi: Boolean,
                         deletions: Boolean = storage.personalDeletionsEnabled(), reconnectAfterChange: Boolean = true,
                         rememberDeletions: Boolean = true) {
        require(own) { "Zum Trennen die Kopplung aufheben; Inhalte über ihre Freigaben steuern." }
        noteSessions.values.forEach { session ->
            val start = session.pendingSharedWifiStart
            if (start != null && (!autoWifi || !notes && "notes" in start.modules || !tasks && "tasks" in start.modules))
                session.pendingSharedWifiStart = null
        }
        val peer = safePeer()
        if (peer != null) queue.purgePersonalModules(peer.device_id,
            buildSet { if (!notes) add("notes"); if (!tasks) add("tasks") })
        Ablage.hole(context).personalSyncRevokeModules(
            buildSet { if (!notes) add("notes"); if (!tasks) add("tasks") }, peer?.device_id)
        if (peer != null && !deletions) {
            queue.purgePersonalDeletionWire(peer.device_id)
            Ablage.hole(context).personalSyncRevokeDeletions(peer.device_id)
        }
        storage.setPersonalSync(own, notes, tasks, autoWifi, deletions, rememberDeletions)
        if (peer != null) {
            storage.savePeer(peer.copy(own_device = own, identifier_sharing_enabled = own && peer.identifier_sharing_enabled, personal_notes_sync_granted = own && notes,
                contacts_read_enabled = own && peer.contacts_read_enabled,
                contact_groups_write_enabled = peer.contact_groups_write_enabled,
                personal_tasks_sync_granted = own && tasks, personal_deletions_sync_granted = own && deletions))
            queue.removeKind(peer.device_id, "personal_sync.settings")
            queue.queue(peer.device_id, "personal_sync.settings", buildJsonObject {
                put("format", JsonPrimitive(1)); put("own_device", JsonPrimitive(own))
            }, 86_400_000)
        }
        modulesChanged(reconnectAfterChange)
    }

    @Synchronized fun setPersonalNotesMode(mode: String) {
        require(mode in setOf(PersonalNoteMode.TWO_WAY, PersonalNoteMode.IMPORT))
        val peer = safePeer() ?: throw TelefonProtokollFehler("Kein eigener Rechner gekoppelt.")
        require(noteModeSupported(peer) || mode == PersonalNoteMode.TWO_WAY)
        val previous = peer.personal_note_policy
        if ((previous?.string("mode") ?: PersonalNoteMode.IMPORT) == mode) return
        val policy = PersonalNoteMode.create(mode, (previous?.long("revision") ?: 0) + 1,
            peer.remote_personal_note_policy?.string("epoch").orEmpty())
        storage.savePeer(peer.copy(personal_note_policy = policy))
        queue.purgePersonalModules(peer.device_id, setOf("notes"))
        Ablage.hole(context).personalSyncRevokeModules(setOf("notes"), peer.device_id)
        queue.removeKind(peer.device_id, PersonalNoteMode.KIND)
        modulesChanged()
    }

    @Synchronized fun personalSyncNow(trigger: String = "manual") {
        val peer = safePeer() ?: throw TelefonProtokollFehler("Kein eigener Rechner gekoppelt.")
        val time = requestTimeSync(trigger)
        val custom = requestCustom(trigger)
        if ((custom || time) && !(peer.personal_notes_sync_granted && peer.remote_personal_notes_sync_granted) &&
            !(peer.personal_tasks_sync_granted && peer.remote_personal_tasks_sync_granted)) {
            activeTransport?.second?.let { runCatching { it.close() } } ?: reconnect()
            return
        }
        if (!peer.own_device || !peer.remote_own_device) throw TelefonProtokollFehler("Eigenes Gerät ist nicht beidseitig bestätigt.")
        if (trigger == "auto_wifi" && activeTransport?.first != TelefonTransportArt.WIFI)
            throw TelefonProtokollFehler("Automatischer persönlicher Sync läuft nur im WLAN.")
        enqueuePersonalSync(peer, trigger)
        if (!usesScopedContent(peer)) activeTransport?.second?.let { runCatching { it.close() } } ?: reconnect()
        else if (activeTransport == null) reconnect()
        else wakeScopedSync(peer)
    }

    private data class HeaderSync(val content: Boolean, val time: Boolean, val custom: JsonObject?) {
        val ready get() = content || time || custom != null
    }

    private fun personalHeaderSync(peer: TelefonPeer, checkCurrentScope: Boolean = false): HeaderSync? {
        val channel = activeChannel ?: return null
        val session = noteSessions[channel] ?: return null
        if (!sessionTransportAktuell(channel, pairingGeneration) || peer.state != "paired" ||
            !peer.own_device || !peer.remote_own_device ||
            !session.capabilitiesReceived || !session.grantsReceived || !session.ownSettingsReceived) return null
        val documents = Ablage.hole(context)
        if (!documents.synchronisationsSchreibbar()) return null
        val common = if (usesCommonPreferences(peer)) {
            val settings = sharedPreferences.read(sharedBinding(peer)) ?: return null
            if (!sharedControlsReady(peer, session) || session.sharedSent != settings || session.sharedReceived != settings) return null
            SharedSyncSettings.effective(settings)
        } else null
        if (common?.let { it["auto_mode"] != JsonPrimitive("manual") } ?: storage.personalAutoWifi()) return null
        val notes = peer.personal_notes_sync_granted && peer.remote_personal_notes_sync_granted
        val tasks = peer.personal_tasks_sync_granted && peer.remote_personal_tasks_sync_granted
        val content = if (common?.get("content_mode") == JsonPrimitive("phone_scope")) {
            val selection = session.contentScopeSelection
            selection != null && session.localContentScope != null && contentScopeControlsReady(peer, session) &&
                session.contentScopeRestoreEpoch == documents.baum.value.syncEpoch &&
                session.contentScopeAccepted.size == maxOf(1, (selection.notes.size + selection.tasks.size + 255) / 256) &&
                (!checkCurrentScope || selection == PersonalSync.livePersonalContent(documents.bestand.value))
        } else {
            (notes || tasks) && (!notes || peer.remote_personal_notes_sync_available && noteModeReady(peer, session)) &&
                (!tasks || peer.remote_personal_tasks_sync_available)
        }
        val localTime = peer.personal_time_policy
        val remoteTime = peer.remote_personal_time_policy
        val time = localTime != null && remoteTime != null &&
            timeTransmissionAllowed(peer, TimeSyncProtokoll.request(localTime, remoteTime, "manual"), session, outgoing = true)
        val custom = customRequest(peer, "manual")?.takeUnless { queue.hasKind(peer.device_id, "personal_sync.custom_settings") }
        return HeaderSync(content, time, custom)
    }

    private fun refreshPersonalHeaderSync(peer: TelefonPeer?) {
        val ready = runCatching { peer?.let { personalHeaderSync(it)?.ready } == true }.getOrDefault(false)
        if (_state.value.personalHeaderSyncReady != ready) _state.value = _state.value.copy(personalHeaderSyncReady = ready)
    }

    @Synchronized internal fun personalHeaderSyncNow(expected: TelefonPeer) {
        val peer = safePeer()?.takeIf { it.device_id == expected.device_id && it.static_public == expected.static_public } ?: return
        val available = personalHeaderSync(peer, checkCurrentScope = true)
        if (available?.ready != true) {
            _state.value = _state.value.copy(personalHeaderSyncReady = false)
            return
        }
        if (available.time) requestTimeSync("manual")
        available.custom?.let { queueCustomRequest(peer, "manual", it) }
        if (available.content) enqueuePersonalSync(peer, "manual")
        wakeScopedSync(peer)
    }

    @Synchronized internal fun personalItemSyncAvailable(kind: String, localId: String? = null): Boolean = runCatching {
        if (kind !in setOf("note", "task")) return@runCatching false
        val peer = safePeer() ?: return@runCatching false
        val channel = activeChannel ?: return@runCatching false
        val session = noteSessions[channel] ?: return@runCatching false
        val documents = Ablage.hole(context)
        val book = documents.bestand.value
        if (session.contentScopeSelection != PersonalSync.livePersonalContent(book) ||
            session.contentScopeRestoreEpoch != documents.baum.value.syncEpoch) return@runCatching false
        if (localId != null && when (kind) {
                "note" -> book.notizen.firstOrNull { it.id == localId }?.let(PersonalSync::ownNote) != true
                else -> book.aufgaben.firstOrNull { it.id == localId }?.let(PersonalSync::ownTask) != true
            }) return@runCatching false
        val members = session.localContentScope?.getValue("members")?.jsonObject ?: return@runCatching false
        val parts = maxOf(1, (members.getValue("notes").jsonArray.size + members.getValue("tasks").jsonArray.size + 255) / 256)
        serviceRunning && storage.enabled() && activeTransport?.first == TelefonTransportArt.WIFI &&
            peer.own_device && peer.remote_own_device && contentScopeControlsReady(peer, session) &&
            session.contentScopeAccepted == (0 until parts).toSet() &&
            negotiatedPersonalFormat(peer, listOf(if (kind == "note") "notes" else "tasks")) == 14
    }.getOrDefault(false)

    @Synchronized internal fun personalItemSyncIfAvailable(kind: String, localId: String): String? =
        if (personalItemSyncAvailable(kind, localId)) personalItemSyncNow(kind, localId) else null

    /** Queue exactly one current personal entry; this never starts time/custom or a full content run. */
    @Synchronized fun personalItemSyncNow(kind: String, localId: String): String = synchronized(Ablage.SCHREIBSPERRE) {
        require(kind in setOf("note", "task"))
        val peer = safePeer() ?: error("personal_item_peer_unavailable")
        val channel = activeChannel ?: error("personal_item_offline")
        val session = noteSessions[channel] ?: error("personal_item_controls_pending")
        check(serviceRunning && storage.enabled() && activeTransport != null && peer.own_device && peer.remote_own_device)
        check(contentScopeControlsReady(peer, session)) { "personal_item_controls_pending" }
        val modules = listOf(if (kind == "note") "notes" else "tasks")
        check(negotiatedPersonalFormat(peer, modules) == 14) { "personal_item_version_unavailable" }
        queueContentScope(peer, session)
        val manifest = checkNotNull(session.localContentScope)
        val members = manifest.getValue("members").jsonObject
        val parts = maxOf(1, (members.getValue("notes").jsonArray.size + members.getValue("tasks").jsonArray.size + 255) / 256)
        check(session.contentScopeAccepted.size == parts) { "personal_item_controls_pending" }
        val snapshot = Ablage.hole(context).personalSyncSingleSnapshot(kind, localId, peer.device_id, 14)
        val selected = snapshot.records.single { it.kind == kind }
        check(selected.id in members.getValue(if (kind == "note") "notes" else "tasks").jsonArray.map { it.jsonPrimitive.content })
        val run = UUID.randomUUID().toString()
        val request = buildJsonObject {
            put("format", 14); put("run_id", run); put("trigger", "manual")
            put("modules", JsonArray(modules.map(::JsonPrimitive)))
            put("send_item", buildJsonObject { put("kind", kind); put("id", selected.id) })
        }
        val batches = buildSnapshotBatches(run, snapshot.records, false, 14)
        check(batches.second == 0) { "personal_item_too_large" }
        val advertised = snapshot.records.filter { it.kind == "note" }.flatMap { it.value.getValue("attachments").jsonArray }
            .map { it.jsonObject.string("sha256") }.toSet()
        if (kind == "note") check(snapshot.records.single { it.kind == "note" }.value.getValue("attachments").jsonArray.size ==
            Ablage.hole(context).notiz(localId)!!.anhaenge.size) { "personal_item_attachments_unavailable" }
        val attachments = snapshot.attachments.filterKeys(advertised::contains).map { (hash, value) ->
            Triple(hash, value.descriptor.string("mime"), value.bytes) }
        check(queue.queueScopedRequest(sharedBinding(peer), sharedPreferences,
            TelefonNachrichten.message("personal_sync.request", request, 3_600_000), PhoneContentScope.reference(manifest),
            batches.first, attachments)) { "personal_item_sync_busy" }
        wakeScopedSync(peer)
        run
    }

    private fun wakeScopedSync(peer: TelefonPeer) {
        val channel = activeChannel ?: return
        val pipe = activeTransport?.second ?: return
        val generation = pairingGeneration
        if (!scopedWakeup.compareAndSet(false, true)) return
        thread(name = "magnolie-phone-scope-wakeup", isDaemon = true) {
            try {
                val current = peerEffect(peer, generation) {
                    serviceRunning && storage.enabled() && activeChannel === channel && activeTransport?.second === pipe
                }
                if (!current) return@thread
                val deadline = TelefonPaarungsRoehre(pipe, 5_000)
                try {
                    // No user content is written here. Pong wakes the established
                    // receiver, which performs all current grants/scope checks.
                    channel.send(buildJsonObject { put("type", JsonPrimitive("ping"))
                        put("ping_id", JsonPrimitive(UUID.randomUUID().toString()))
                        put("sent_ms", JsonPrimitive(System.currentTimeMillis())) })
                } catch (_: Exception) { runCatching { pipe.close() } }
                finally { deadline.disarm() }
            } catch (_: Exception) { /* A replaced peer/session needs no wake-up. */ }
            finally { scopedWakeup.set(false) }
        }
    }

    @Synchronized fun personalDeletionDecision(proposalId: String, decision: String): String = resolvePersonalDeletion(proposalId, decision, true)

    private fun resolvePersonalDeletion(proposalId: String, decision: String, reconnectAfter: Boolean): String = synchronized(Ablage.SCHREIBSPERRE) {
        require(decision in setOf("delete", "restore", "delete_changed"))
        val peer = safePeer() ?: return "missing"
        val proposal = Ablage.hole(context).bestand.value.personalSync.pending_proposals
            .firstOrNull { it.proposal_id == proposalId } ?: return "missing"
        if (proposal.kind != "task" && (commonValues(peer)?.get("content_mode") == JsonPrimitive("phone_import") ||
            commonValues(peer) == null && PersonalNoteMode.importing(peer.personal_note_policy, peer.remote_personal_note_policy))) return "blocked"
        if (!peer.own_device || !peer.remote_own_device || !peer.personal_deletions_sync_granted ||
            !peer.remote_personal_deletions_sync_granted) return "blocked"
        val moduleAllowed = if (proposal.kind == "task") peer.personal_tasks_sync_granted && peer.remote_personal_tasks_sync_granted
            else peer.personal_notes_sync_granted && peer.remote_personal_notes_sync_granted
        if (!moduleAllowed) return "blocked"
        val policy = runCatching { queue.personalRunPolicy(peer.device_id, proposal.run_id) }.getOrNull() ?: return "missing"
        val wireDecision = if (decision == "delete_changed") "delete" else decision
        val decisionId = UUID.randomUUID().toString()
        val result = Ablage.hole(context).personalSyncDecide(peer.device_id, proposalId, decisionId, wireDecision,
            allowChanged = decision == "delete_changed")
        if (result == "applied") {
            queue.queueDeletionDecision(peer.device_id, buildJsonObject {
                put("format", JsonPrimitive(1)); put("run_id", JsonPrimitive(proposal.run_id))
                put("decision_id", JsonPrimitive(decisionId))
                put("decisions", JsonArray(listOf(buildJsonObject {
                    put("proposal_id", JsonPrimitive(proposal.proposal_id)); put("decision", JsonPrimitive(wireDecision))
                    put("expected_clock", JsonArray(proposal.clock.map { buildJsonObject {
                        put("actor_id", JsonPrimitive(it.actor_id)); put("counter", JsonPrimitive(it.counter)) } }))
                })))
            }, policy)
            if (reconnectAfter) activeTransport?.second?.let { runCatching { it.close() } } ?: reconnect()
        }
        return result
    }

    private fun autoResolveCommonDeletes(peer: TelefonPeer, runId: String) {
        val values = commonValues(peer) ?: return
        if (values["skip_deletions"] != JsonPrimitive(false) || values["content_mode"] == JsonPrimitive("phone_import") ||
            !queue.personalRunMarked(peer.device_id, runId, "reported")) return
        for (proposal in Ablage.hole(context).bestand.value.personalSync.pending_proposals.filter {
            it.source_device == peer.device_id && it.run_id == runId && it.kind in setOf("note", "task", "attachment") })
            resolvePersonalDeletion(proposal.proposal_id, "delete", false)
    }

    @Synchronized private fun replayPendingDeletionDecisions() {
        replayPendingPersonalDeletions(Ablage.hole(context).personalSyncPendingDecisions().filter { it.state == "pending" }, { pending ->
            queue.personalRunPolicy(pending.peer_device_id, pending.run_id)
        }) { pending, policy ->
                if (safePeer()?.device_id != pending.peer_device_id) return@replayPendingPersonalDeletions
                queue.queueDeletionDecision(pending.peer_device_id, buildJsonObject {
                    put("format", JsonPrimitive(1)); put("run_id", JsonPrimitive(pending.run_id))
                    put("decision_id", JsonPrimitive(pending.decision_id)); put("decisions", JsonArray(listOf(buildJsonObject {
                        put("proposal_id", JsonPrimitive(pending.proposal_id)); put("decision", JsonPrimitive(pending.decision))
                        put("expected_clock", JsonArray(pending.expected_clock.map { buildJsonObject {
                            put("actor_id", JsonPrimitive(it.actor_id)); put("counter", JsonPrimitive(it.counter)) } }))
                    })))
                }, policy)
        }
    }
    @Synchronized fun toggleNotificationPackage(packageName: String) {
        if (packageName !in _state.value.notificationApps.map { it.packageName }) throw TelefonProtokollFehler("Unbekannte App.")
        val selected = storage.selectedPackages().toMutableSet().apply { if (!add(packageName)) remove(packageName) }
        closeTransport()
        synchronized(captureLock) {
            storage.setSelectedPackages(selected)
            queue.purgeNotifications(selected)
        }
        modulesChanged()
    }

    fun publish(kind: String, body: JsonObject, ttlMs: Long) {
        synchronized(captureLock) {
            if (!serviceRunning || !storage.enabled()) return
            val peer = safePeer()?.takeIf { it.state == "paired" } ?: return
            val allowed = when (kind) {
                "selected_notifications_readonly.event" -> TelefonModulStatus.notifications(context) &&
                    body.string("package") in storage.selectedPackages()
                "incoming_call_state.event" -> callStateAllowed(peer, body)
                else -> false
            }
            if (!allowed) return
            if (kind == "incoming_call_state.event" && body.string("number").isNotEmpty() &&
                (!storage.incomingNumberEnabled() || !peer.remote_incoming_call_number_granted ||
                    context.checkSelfPermission(Manifest.permission.READ_CALL_LOG) != PackageManager.PERMISSION_GRANTED)) return
            queue.queue(peer.device_id, kind, body, ttlMs)
            if (kind == "incoming_call_state.event" && scopedOutgoing(peer, body.string("call_ref")) &&
                body.string("state") == "idle") outgoingScope = outgoingScope?.copy(
                    ended = true, deadline = System.nanoTime() + 60_000_000_000L)
        }
        // Telephony callbacks can hold their tracker lock. Reconnect only after returning.
        bluetoothRecoveryHandler.post {
            if (serviceRunning && storage.enabled()) {
                activeTransport?.second?.let { runCatching { it.close() } } ?: reconnect()
            }
        }
    }

    private fun scopedOutgoing(peer: TelefonPeer, callRef: String, active: Boolean = false): Boolean =
        synchronized(captureLock) {
            val scope = outgoingScope ?: return@synchronized false
            serviceRunning && storage.enabled() && TelefonModulStatus.dialRequest(context) &&
                peer.state == "paired" && peer.remote_dial_request_granted && peer.remote_dial_request_available &&
                2 in peer.remote_dial_request_versions && scope.peerId == peer.device_id &&
                scope.identity == peer.static_public && scope.callRef == callRef &&
                System.nanoTime() < scope.deadline && (!active || !scope.ended)
        }

    private fun callStateAllowed(peer: TelefonPeer, body: JsonObject): Boolean =
        context.checkSelfPermission(Manifest.permission.READ_PHONE_STATE) == PackageManager.PERMISSION_GRANTED &&
            (body.string("direction") == "outgoing" && body.string("control_origin") == "desktop" &&
                scopedOutgoing(peer, body.string("call_ref")) ||
                peer.remote_incoming_call_state_granted && (storage.incomingCallsEnabled() ||
                    storage.dialRequestEnabled() && body.string("direction") == "outgoing"))

    @Synchronized fun placeOutgoing(number: String, clientRef: String): Pair<String, String> {
        if (!serviceRunning || !storage.enabled()) return "failed" to "os_restricted"
        return runCatching {
            incoming.beginOutgoing(number, clientRef)
            if (!serviceRunning ||
                context.checkSelfPermission(Manifest.permission.CALL_PHONE) != PackageManager.PERMISSION_GRANTED ||
                context.checkSelfPermission(Manifest.permission.READ_PHONE_STATE) != PackageManager.PERMISSION_GRANTED)
                return failOutgoing(clientRef, if (serviceRunning) "permission_missing" else "os_restricted")
            context.getSystemService(TelecomManager::class.java)
                ?.placeCall(Uri.fromParts("tel", number, null), android.os.Bundle())
                ?: return failOutgoing(clientRef, "dial_unavailable")
            "submitted" to "none"
        }.getOrElse { error -> failOutgoing(clientRef,
            if (error is SecurityException) "permission_missing" else "os_restricted") }
    }
    fun failOutgoing(clientRef: String, error: String): Pair<String, String> {
        incoming.failOutgoing(clientRef)
        return "failed" to error
    }

    private fun modulesChanged(reconnectAfterChange: Boolean = true) {
        refreshModules()
        controlStateChanged(reconnectAfterChange)
    }

    @Synchronized private fun controlStateChanged(reconnectAfterChange: Boolean = true) {
        safePeer()?.let { peer ->
            queue.removeKind(peer.device_id, "capabilities.update"); queue.removeKind(peer.device_id, "grants.update")
            val changed = peer.copy(capabilities_revision = peer.capabilities_revision + 1, grants_revision = peer.grants_revision + 1)
            storage.savePeer(changed); ensureControlMessages(changed)
            if (reconnectAfterChange) activeTransport?.second?.let { runCatching { it.close() } } ?: reconnect()
        }
    }

    @Synchronized fun serviceStopped() {
        identifierEpoch++; identifierPermissionTicket = null; identifierRequests.clear()
        pairingGeneration++
        lifecycleGeneration++
        serviceRunning = false
        pendingScopedSync = null
        closeTransport()
        synchronized(captureLock) { outgoingScope = null; runCatching { queue.purgeNotifications(emptySet()); queue.removeCallEvents() } }
        bluetoothBindingAddress = ""; bluetoothBindingUntil = 0
        bluetoothFirstSessionUntil = 0
        bluetoothRecoveryHandler.removeCallbacks(bluetoothRecoveryPoll)
        stopBluetoothSetup()
        runCatching { bluetoothListener?.close() }; bluetoothListener = null
        pending.getAndSet(null)?.close()
        runCatching { confirmingPairing?.socket?.close() }
        incoming.shutdown()
        pairing.set(false)
        _state.value = _state.value.copy(enabled = false, connection = TelefonVerbindungsstatus.STOPPED,
            found = emptyList(), pairingCode = "", pairingFingerprint = "", pairingName = "")
    }

    // Never wait for a graceful network write from a lifecycle/consent callback.
    @Synchronized private fun closeTransport() {
        retireWebcam()
        screenDispatch.retire()
        desktopScreenDraftDispatch.retire()
        contactGroupWriter.clear(); contactValueWriter.clear(); contactGroupTitleWriter.clear()
        val pipe = activeTransport?.second
        activeChannel?.let { mediaSupportReaders[it]?.retire() }
        activeTransport = null
        activeChannel = null
        _state.value = _state.value.copy(personalHeaderSyncReady = false)
        clearMediaPreferenceState()
        runCatching { pipe?.close() }
        retireInvalidPersonalActors()
    }

    private fun clearMediaPreferenceState() {
        _state.value = _state.value.copy(mediaPreferencesSupported = false, mediaPreferencesReady = false,
            mediaPreferencesSettingsOnly = false, privatePcVideoReceiveReady = false, privatePcImageReceiveReady = false,
            mediaPreferencesValues = null, mediaPreferencesVersions = emptyMap(), mediaManualBusy = false, mediaManualState = "")
    }

    private var lanZuletzt = LanFreigabe.erlaubt()
    internal fun maintenance() {
        val erlaubt = LanFreigabe.erlaubt()
        if (erlaubt != lanZuletzt) {
            lanZuletzt = erlaubt
            wifiChanged(wifiAvailable)
        }
        retireInvalidPersonalActors()
        reapPersonalActors()
        val pendingRuns = Ablage.hole(context).personalSyncPendingDecisions()
            .filter { it.state == "pending" }
            .map { it.peer_device_id to it.run_id }.toSet()
        queue.cleanup(protectedRuns = pendingRuns)
    }

    fun wifiChanged(available: Boolean) {
        wifiAvailable = available
        val nutzbar = available && LanFreigabe.erlaubt()
        if (!nutzbar) safePeer()?.takeIf { queue.hasActiveAutoRun(it.device_id) }?.let {
            storage.setPersonalSyncReport(context.getString(
                io.gitlab.maik3531.magnolienotes.R.string.personal_sync_wlan_pause))
            refreshModules()
        }
        if (activeTransport?.first == TelefonTransportArt.BLUETOOTH &&
            (!nutzbar || System.nanoTime() < bluetoothFirstSessionUntil)) return
        if (nutzbar && activeTransport?.first == TelefonTransportArt.BLUETOOTH) {
            closeTransport()
        }
        if (!nutzbar && activeTransport?.first == TelefonTransportArt.WIFI) {
            closeTransport()
        }
        if (!serviceRunning || !storage.enabled() || _state.value.connection == TelefonVerbindungsstatus.CODE_PENDING) return
        _state.value = _state.value.copy(connection = when {
            !nutzbar -> TelefonVerbindungsstatus.OFFLINE
            _state.value.peer?.state == "paired" -> TelefonVerbindungsstatus.PAIRED
            else -> TelefonVerbindungsstatus.OFFLINE
        })
        reconnect()
    }

    @Synchronized internal fun startBluetoothSetup() {
        check(serviceRunning && storage.enabled() && storage.peers().peer == null)
        if (!bluetooth.erlaubt()) throw SecurityException("Bluetooth permission missing")
        bluetoothSetupUntil = System.nanoTime() + 120_000_000_000L
        bluetoothSetupTimer?.cancel()
        bluetoothSetupTimer = java.util.Timer("magnolie-bt-setup", true).apply {
            schedule(object : java.util.TimerTask() { override fun run() = stopBluetoothSetup() }, 120_000)
        }
        ensureBluetoothListener()
    }

    @Synchronized internal fun stopBluetoothSetup() {
        bluetoothSetupUntil = 0
        bluetoothSetupTimer?.cancel(); bluetoothSetupTimer = null
        bluetoothPairingRequest.value?.close(); bluetoothPairingRequest.value = null
        if (!serviceRunning || !storage.bluetoothEnabled() || storage.peers().peer == null) {
            runCatching { bluetoothListener?.close() }; bluetoothListener = null
        }
    }

    @Synchronized private fun ensureBluetoothListener() {
        val peer = storage.peers().peer
        val recovery = peer?.bluetooth_inbound == true && peer.state == "paired_unverified" &&
            peer.pending_finish_expires_ms > System.currentTimeMillis()
        if (!serviceRunning || !storage.enabled() || !bluetooth.erlaubt() || bluetoothListener != null ||
            !(bluetoothSetupUntil > System.nanoTime() || storage.bluetoothEnabled() && peer != null || recovery)) return
        val listener = bluetoothListenerFactory()
        bluetoothListener = listener
        thread(name = "magnolie-phone-rfcomm-listener", isDaemon = true) {
            var attempts = 0
            try {
                while (serviceRunning && storage.enabled()) {
                    val link = listener.accept()
                    try {
                        if (storage.peers().peer != null) acceptBluetoothSession(link)
                        else if (bluetoothSetupUntil > System.nanoTime() && attempts++ < 8 && !pairing.get()) {
                            val (identity, secret) = storage.identity(Build.MODEL.orEmpty()); secret.fill(0)
                            val request = TelefonBluetoothAnfrage(identity.device_id)
                            bluetoothPairingRequest.value = request
                            try {
                                request.receive(link) { desktop, pipe, address ->
                                    check(beginPairing(desktop, address) { pipe })
                                }
                            } finally { request.close(); bluetoothPairingRequest.value = null }
                        } else {
                            link.pipe.close()
                            if (storage.peers().peer == null && attempts >= 8) stopBluetoothSetup()
                        }
                    } catch (error: Exception) {
                        runCatching { link.pipe.close() }
                        if (serviceRunning && storage.peers().peer != null) _state.value = _state.value.copy(error = error.message.orEmpty())
                    }
                }
            } catch (_: Exception) {
            } finally {
                runCatching { listener.close() }
                synchronized(this) { if (bluetoothListener === listener) bluetoothListener = null }
            }
        }
    }

    internal fun acceptBluetoothSession(link: TelefonBluetoothLink) {
        val peer = storage.peers().peer
        val selectedBinding = bluetoothBindingAddress == link.address && System.nanoTime() < bluetoothBindingUntil
        if (!serviceRunning || !storage.enabled() || !bluetooth.erlaubt() || peer == null ||
            !(peer.bluetooth_address == link.address || selectedBinding) ||
            !(storage.bluetoothEnabled() || peer.state == "paired_unverified" && peer.bluetooth_inbound &&
                peer.pending_finish_expires_ms > System.currentTimeMillis()) || !connecting.compareAndSet(false, true)) {
            link.pipe.close(); return
        }
        val deadline = java.util.Timer("magnolie-bt-authentication", true)
        var proved = false
        deadline.schedule(object : java.util.TimerTask() { override fun run() { runCatching { link.pipe.close() } } }, 15_000)
        try {
            if (peer.state == "paired_unverified" && bluetoothFinishRetried != peer.pending_finish) {
                bluetoothFinishRetried = peer.pending_finish
                val sent = TelefonKanonisch.json.parseToJsonElement(peer.pending_finish) as JsonObject
                TelefonRahmen.schreiben(link.pipe.output, sent)
                val reply = TelefonRahmen.lesen(link.pipe.input)
                requireExact(reply, setOf("p", "type", "side", "transcript", "proof"))
                check(reply.string("p") == TelefonParameter.PROTOKOLL && reply.string("type") == "pair_finish" &&
                    reply.string("side") == "desktop" && reply.string("transcript") == sent.string("transcript"))
                TelefonKrypto.b64(reply.string("proof"), 32)
            } else try {
                session(peer, TelefonTransportArt.BLUETOOTH, link.pipe, bluetoothAddress = link.address,
                    bluetoothInbound = true, authenticated = { deadline.cancel(); proved = true })
            } catch (error: Exception) {
                if (peer.state == "paired_unverified") bluetoothFinishRetried = ""
                throw error
            }
        } finally {
            deadline.cancel(); runCatching { link.pipe.close() }
            activeTransport = null; connecting.set(false)
            if (proved) bluetoothFirstSessionUntil = 0
            if (wifiAvailable && System.nanoTime() >= bluetoothFirstSessionUntil || storage.peers().peer?.state == "paired_unverified") reconnect()
        }
    }

    fun setBluetoothEnabled(enabled: Boolean) {
        if (enabled && (!storage.enabled() || safePeer()?.state != "paired"))
            throw TelefonProtokollFehler("Bluetooth erfordert eine aktive, bereits per WLAN gekoppelte Telefonverbindung.")
        if (enabled && !bluetooth.erlaubt()) throw SecurityException("Bluetooth permission missing")
        storage.setBluetoothEnabled(enabled)
        if (!enabled) {
            bluetoothBindingAddress = ""; bluetoothBindingUntil = 0
            bluetoothFirstSessionUntil = 0
            runCatching { bluetoothListener?.close() }; bluetoothListener = null
        }
        else ensureBluetoothListener()
        if (!enabled && activeTransport?.first == TelefonTransportArt.BLUETOOTH)
            activeTransport?.second?.let { runCatching { it.close() } }
        _state.value = _state.value.copy(bluetoothEnabled = enabled, bluetoothSelecting = false,
            bluetoothDevices = emptyList())
        reconnect()
    }

    fun pairedBluetoothDevices(): List<TelefonBluetoothZiel> {
        if (!storage.enabled() || safePeer()?.state != "paired") return emptyList()
        return bluetooth.gekoppelteGeraete().also {
            _state.value = _state.value.copy(bluetoothSelecting = true, bluetoothDevices = it, error = "")
        }
    }

    fun assignBluetooth(address: String) {
        if (!storage.enabled() || !storage.bluetoothEnabled()) throw TelefonProtokollFehler("Bluetooth-Fallback ist ausgeschaltet.")
        val peer = safePeer()?.takeIf { it.state == "paired" }
            ?: throw TelefonProtokollFehler("Die Telefonverbindung ist noch nicht sicher per WLAN gekoppelt.")
        if (!bluetooth.erlaubt()) throw SecurityException("Bluetooth permission missing")
        require(bluetooth.gekoppelteGeraete().any { it.address == address })
        bluetoothBindingAddress = address
        bluetoothBindingUntil = System.nanoTime() + 120_000_000_000L
        ensureBluetoothListener()
        if (!connecting.compareAndSet(false, true)) return
        thread(name = "magnolie-phone-bluetooth-verify", isDaemon = true) {
            try {
                val pipe = bluetooth.verbinden(address)
                session(peer, TelefonTransportArt.BLUETOOTH, pipe, bluetoothAddress = address)
            } catch (error: Exception) {
                if (serviceRunning && storage.enabled()) _state.value = _state.value.copy(connection = TelefonVerbindungsstatus.OFFLINE,
                    error = error.message.orEmpty())
            } finally { connecting.set(false); reconnect() }
        }
    }

    fun discover(): List<GefundenerDesktop> {
        check(storage.enabled())
        if (!discovering.compareAndSet(false, true)) return _state.value.found
        _state.value = _state.value.copy(connection = TelefonVerbindungsstatus.DISCOVERING, error = "")
        return try {
            TelefonEntdeckung.suchen(context).also { found ->
                _state.value = _state.value.copy(connection = TelefonVerbindungsstatus.OFFLINE, found = found)
            }
        } catch (error: Exception) {
            _state.value = _state.value.copy(connection = TelefonVerbindungsstatus.OFFLINE,
                error = error.message.orEmpty())
            emptyList()
        } finally {
            discovering.set(false)
        }
    }

    fun beginPairing(desktop: GefundenerDesktop) {
        LanFreigabe.pruefen()
        if (savedComputers().any { it.device_id == desktop.deviceId }) {
            selectComputer(desktop.deviceId)
            if (desktop.token.isBlank()) return
        }
        beginPairing(desktop) { TelefonTcpRoehre(desktop.host, localAddress = desktop.localAddress) }
    }

    internal fun beginPairing(desktop: GefundenerDesktop, bluetoothAddress: String = "", open: () -> TelefonRoehre): Boolean {
        check(storage.enabled())
        val current = safePeer()
        if (!organizerPairingAllowed(current, desktop.deviceId))
            throw TelefonProtokollFehler(context.getString(io.gitlab.maik3531.magnolienotes.R.string.telefon_rechner_hinzufuegen))
        if (current != null && desktop.token.isBlank())
            throw TelefonProtokollFehler("Dieser Organizer ist bereits kryptografisch gekoppelt.")
        if (!pairing.compareAndSet(false, true)) return false
        val generation = synchronized(this) {
            if (current != null) { pairingGeneration++; lifecycleGeneration++; closeTransport() }
            pairingGeneration
        }
        var staticPrivate: ByteArray? = null
        var ephemeralPrivate: ByteArray? = null
        var socket: TelefonRoehre? = null
        val expiryLock = Any()
        var attempt: PendingPairing? = null
        try {
            val (identity, privateKey) = storage.identity(Build.MODEL.orEmpty())
            staticPrivate = privateKey
            val (ephemeralKey, ephemeralPublic) = TelefonKrypto.schluesselpaar()
            ephemeralPrivate = ephemeralKey
            val init = buildJsonObject {
                put("p", JsonPrimitive(TelefonParameter.PROTOKOLL)); put("type", JsonPrimitive("pair_init"))
                put("pairing_token", JsonPrimitive(desktop.token)); put("device_id", JsonPrimitive(identity.device_id))
                put("role", JsonPrimitive("phone")); put("display_name", JsonPrimitive(identity.display_name))
                put("static_public", JsonPrimitive(identity.static_public)); put("ephemeral_public", JsonPrimitive(TelefonKrypto.b64(ephemeralPublic)))
                put("nonce", JsonPrimitive(TelefonKrypto.b64(TelefonKrypto.zufall(32)))); put("versions", JsonArray(listOf(JsonPrimitive(1))))
            }
            val connection = TelefonPaarungsRoehre(open(), onExpired = {
                synchronized(expiryLock) {
                    val expired = attempt
                    if (expired != null && pending.compareAndSet(expired, null)) {
                        expired.close()
                        synchronized(this) {
                            if (serviceRunning && storage.enabled()) _state.value = _state.value.copy(
                                connection = TelefonVerbindungsstatus.OFFLINE, pairingCode = "", pairingFingerprint = "", pairingName = "")
                            pairing.set(false)
                        }
                    }
                }
            })
            socket = connection
            if (bluetoothAddress.isNotBlank()) bluetoothFirstSessionUntil = connection.expiresAtNanos
            connection.setReadTimeout(10_000)
            TelefonRahmen.schreiben(connection.output, init)
            val response = TelefonRahmen.lesen(connection.input)
            connection.setReadTimeout(120_000)
            requireExact(response, setOf("p", "type", "device_id", "role", "display_name", "static_public", "ephemeral_public", "nonce", "version"))
            if (response.string("p") != TelefonParameter.PROTOKOLL || response.string("type") != "pair_response" ||
                response.string("role") != "desktop" || response.string("device_id") != desktop.deviceId ||
                response.number("version") != 1) throw TelefonProtokollFehler("Ungültige Pairing-Antwort.")
            val responseName = response.string("display_name")
            if (responseName.codePointCount(0, responseName.length) !in 1..60 || responseName.any { it.isISOControl() })
                throw TelefonProtokollFehler("Ungültiger Anzeigename.")
            TelefonKrypto.b64(response.string("nonce"), 32)
            val material = TelefonKrypto.paarung(init, response, ephemeralKey, privateKey)
            synchronized(expiryLock) {
                if (System.nanoTime() >= connection.expiresAtNanos) {
                    material.schluessel.fill(0)
                    throw java.io.IOException(context.getString(io.gitlab.maik3531.magnolienotes.R.string.telefon_status_getrennt))
                }
                synchronized(this) {
                    connection.pruefen()
                    check(generation == pairingGeneration && samePairingPeer(safePeer(), current))
                    attempt = PendingPairing(connection, response, material, privateKey, ephemeralKey, desktop.host, bluetoothAddress, generation, current)
                    pending.getAndSet(attempt)?.close()
                    _state.value = _state.value.copy(connection = TelefonVerbindungsstatus.CODE_PENDING,
                        pairingCode = material.code, pairingName = responseName, pairingConfirmationRequired = desktop.confirmationAtPhone,
                        pairingFingerprint = TelefonKrypto.fingerabdruck(TelefonKrypto.b64(response.string("static_public"), 32)))
                }
            }
            // The device initiating the request displays the code. Only its counterpart
            // asks the user to compare it; the existing proof/finish exchange is unchanged.
            if (!desktop.confirmationAtPhone) confirmPairing(true)
            return true
        } catch (error: Exception) {
            runCatching { socket?.close() }; staticPrivate?.fill(0); ephemeralPrivate?.fill(0)
            if (generation == pairingGeneration) {
                pairing.set(false)
                _state.value = _state.value.copy(connection = TelefonVerbindungsstatus.ERROR, error = error.message.orEmpty())
            }
            throw error
        }
    }

    fun confirmPairing(matches: Boolean) {
        val pair = synchronized(this) {
            val waiting = pending.getAndSet(null)
            if (waiting == null) {
                if (!matches && confirmingPairing != null) {
                    pairingGeneration++; lifecycleGeneration++
                    runCatching { confirmingPairing?.socket?.close() }
                    _state.value = _state.value.copy(connection = TelefonVerbindungsstatus.OFFLINE,
                        pairingCode = "", pairingFingerprint = "", pairingName = "")
                    pairing.set(false)
                }
                return
            }
            waiting.also { confirmingPairing = it }
        }
        try {
            if (!matches) {
                TelefonRahmen.schreiben(pair.socket.output, buildJsonObject {
                    put("p", JsonPrimitive(TelefonParameter.PROTOKOLL)); put("type", JsonPrimitive("pair_abort")); put("reason", JsonPrimitive("code_mismatch"))
                })
                _state.value = _state.value.copy(connection = TelefonVerbindungsstatus.OFFLINE, pairingCode = "")
                return
            }
            val transcript = TelefonKrypto.b64(pair.material.transcript)
            TelefonRahmen.schreiben(pair.socket.output, proofObject("pair_confirm", "phone", transcript,
                TelefonKrypto.beweis(pair.material, "magnolie-phone-pair-v1/confirm\u0000", "phone")))
            val desktopConfirm = TelefonRahmen.lesen(pair.socket.input)
            checkProof(desktopConfirm, "pair_confirm", "desktop", pair.material, "magnolie-phone-pair-v1/confirm\u0000")
            val phoneFinish = proofObject("pair_finish", "phone", transcript,
                TelefonKrypto.beweis(pair.material, "magnolie-phone-pair-v1/finish\u0000", "phone"))
            val peer = TelefonPeer(pair.response.string("device_id"), pair.response.string("display_name"),
                pair.response.string("static_public"), state = "paired_unverified", last_host = pair.host,
                bluetooth_address = pair.bluetoothAddress, bluetooth_inbound = pair.bluetoothAddress.isNotBlank(),
                pending_finish = TelefonKanonisch.text(phoneFinish), pending_finish_expires_ms = System.currentTimeMillis() + 600_000,
                file_pairing_epoch = NativeFilePairingAuthority.epochForConfirmedTranscript(transcript))
            synchronized(this) {
                pair.socket.pruefen()
                if (pair.generation != pairingGeneration || !samePairingPeer(safePeer(), pair.previousPeer))
                    throw TelefonProtokollFehler("Ein Organizer ist bereits kryptografisch gekoppelt.")
                if (pair.previousPeer == null) storage.savePeer(peer)
                else storage.replaceConfirmedPeer(pair.previousPeer, peer)
                pair.previousPeer?.let {
                    queue.deletePeer(it.device_id)
                    Ablage.hole(context).personalSyncRevokeDeletions(it.device_id)
                }
            }
            TelefonRahmen.schreiben(pair.socket.output, phoneFinish)
            val finish = TelefonRahmen.lesen(pair.socket.input)
            checkProof(finish, "pair_finish", "desktop", pair.material, "magnolie-phone-pair-v1/finish\u0000")
            val complete = peer.copy(state = "paired", last_contact_ms = System.currentTimeMillis(), pending_finish = "", pending_finish_expires_ms = 0)
            peerEffect(peer, pair.generation) {
                pair.socket.pruefen()
                storage.savePeer(complete)
                initializePersonalDefaults(reconnectAfterChange = false)
                if (complete.bluetooth_inbound) {
                    storage.setBluetoothEnabled(true)
                    bluetoothFirstSessionUntil = System.nanoTime() + 120_000_000_000L
                }
                val withControls = ensureControlMessages(complete)
                _state.value = _state.value.copy(connection = TelefonVerbindungsstatus.PAIRED, peer = withControls, pairedComputers = savedComputers(), bluetoothEnabled = storage.bluetoothEnabled(),
                    pairingCode = "", pairingFingerprint = "", pairingName = "", error = "")
            }
        } catch (error: Exception) {
            if (pair.generation == pairingGeneration)
                _state.value = _state.value.copy(connection = TelefonVerbindungsstatus.ERROR, error = error.message.orEmpty())
            throw error
        } finally {
            pair.close()
            synchronized(this) {
                if (confirmingPairing === pair) confirmingPairing = null
                if (pair.generation == pairingGeneration) pairing.set(false)
            }
            if (safePeer() != null) { runCatching { ensureBluetoothListener() }; reconnect() }
        }
    }

    @Synchronized fun unpairComputer(expected: TelefonPeer?) {
        val current = safePeer()
        if (expected != null && current != null && current.device_id == expected.device_id && current.static_public == expected.static_public) unpair()
    }

    @Synchronized fun unpair() {
        identifierEpoch++; identifierPermissionTicket = null; identifierRequests.clear()
        Ablage.hole(context).personalCustomChange { PersonalCustomState(items = it.items, firedHighWater = it.firedHighWater) }
        Erinnerung.customNeuStellen(context)
        pairingGeneration++
        lifecycleGeneration++
        bluetoothBindingAddress = ""; bluetoothBindingUntil = 0
        bluetoothFirstSessionUntil = 0
        pending.getAndSet(null)?.close(); closeTransport()
        runCatching { confirmingPairing?.socket?.close() }
        pairing.set(false)
        synchronized(captureLock) {
            outgoingScope = null
            safePeer()?.let {
                // The effective flag may be false only because Android permission is
                // missing. Explicit choices are already persisted by the setter.
                Ablage.hole(context).personalSyncRevokeDeletions(it.device_id)
                queue.deletePeer(it.device_id)
            }; storage.savePeer(null)
            // Unpair removes the peer and its runtime grants, not the user's
            // saved synchronization choices (including a manual disable).
        }
        _state.value = _state.value.copy(peer = null, pairedComputers = savedComputers(), connection = TelefonVerbindungsstatus.OFFLINE)
    }

    @Volatile private var explicitlySelectedComputer: String? = null

    @Synchronized internal fun disconnectComputer(expected: TelefonPeer) {
        val current = safePeer() ?: return
        if (current.device_id == expected.device_id && current.static_public == expected.static_public)
            selectComputer(null)
    }

    @Synchronized fun selectComputer(id: String?, explicit: Boolean = true) {
        val target = id?.let { wanted -> storage.peers().all().firstOrNull { it.device_id == wanted } }
        if (id != null && target == null) return
        if (explicit) explicitlySelectedComputer = id
        val current = safePeer()
        if (current?.device_id == id && pending.get() == null) return
        pairingGeneration++; lifecycleGeneration++; identifierEpoch++
        identifierPermissionTicket = null; identifierRequests.clear()
        bluetoothBindingAddress = ""; bluetoothBindingUntil = 0; bluetoothFirstSessionUntil = 0
        stopBluetoothSetup()
        pending.getAndSet(null)?.close(); runCatching { confirmingPairing?.socket?.close() }
        closeTransport(); pairing.set(false)
        runCatching { bluetoothListener?.close() }; bluetoothListener = null
        synchronized(captureLock) {
            outgoingScope = null
            current?.let { storage.savePeer(it.copy(saved_auto_wifi = storage.personalAutoWifi(),
                saved_bluetooth = storage.bluetoothEnabled())) }
            storage.selectPeer(id)
        }
        _state.value = _state.value.copy(peer = target, pairedComputers = savedComputers(),
            connection = TelefonVerbindungsstatus.OFFLINE, bluetoothEnabled = storage.bluetoothEnabled(),
            pairingCode = "", pairingFingerprint = "", pairingName = "", found = emptyList(),
            bluetoothSelecting = false, bluetoothDevices = emptyList(), error = "")
        refreshModules()
        runCatching { ensureBluetoothListener() }
        reconnect()
    }

    private fun reconnect() {
        val passive = safePeer()
        if (serviceRunning && storage.enabled() && passive?.state == "paired_unverified" && passive.bluetooth_inbound &&
            passive.pending_finish_expires_ms > System.currentTimeMillis()) {
            runCatching { ensureBluetoothListener() }
            bluetoothRecoveryHandler.removeCallbacks(bluetoothRecoveryPoll)
            bluetoothRecoveryHandler.postDelayed(bluetoothRecoveryPoll, 1000)
            return
        }
        if (serviceRunning && storage.enabled() && passive?.state == "paired" && passive.bluetooth_inbound &&
            (!wifiAvailable || !LanFreigabe.erlaubt() || System.nanoTime() < bluetoothFirstSessionUntil)) {
            runCatching { ensureBluetoothListener() }
            return
        }
        if (!serviceRunning || !storage.enabled() || !connecting.compareAndSet(false, true)) return
        val generation = pairingGeneration
        thread(name = "magnolie-phone-reconnect", isDaemon = true) {
            var authenticated = false
            try {
                var peer = safePeer() ?: return@thread
                runCatching { ensureBluetoothListener() }
                if (peer.state == "paired_unverified" && peer.pending_finish_expires_ms < System.currentTimeMillis()) {
                    synchronized(this) { if (safePeer() == peer) unpair() }
                    stopBluetoothSetup()
                    return@thread
                }
                var host = peer.last_host
                if (peer.state == "paired_unverified" && !peer.bluetooth_inbound && retryFinish(peer, host)) peer = safePeer() ?: return@thread
                if (peer.bluetooth_inbound && (peer.state == "paired_unverified" || !wifiAvailable || !LanFreigabe.erlaubt() || System.nanoTime() < bluetoothFirstSessionUntil)) return@thread
                var direct: TelefonRoehre? = null
                if (wifiAvailable && LanFreigabe.erlaubt() && host.isNotBlank()) direct = runCatching { TelefonTcpRoehre(host, 1_200) }.getOrNull()
                if (direct == null && wifiAvailable && LanFreigabe.erlaubt()) {
                    val saved = if (peer.state == "paired" && explicitlySelectedComputer != peer.device_id) savedComputers() else listOf(peer)
                    val found = TelefonEntdeckung.suchen(context, peerId = peer.device_id,
                        pairedIds = saved.filter { it.state == "paired" }.map { it.device_id }.toSet())
                    val target = knownReconnectTarget(peer, saved, found, explicitlySelectedComputer)
                        ?: found.firstOrNull { it.deviceId == peer.device_id }
                    if (target != null && target.deviceId != peer.device_id) {
                        synchronized(this) {
                            if (generation == pairingGeneration && safePeer()?.device_id == peer.device_id)
                                selectComputer(target.deviceId, explicit = false)
                        }
                        return@thread
                    }
                    host = target?.host.orEmpty()
                }
                if (generation != pairingGeneration) { direct?.close(); return@thread }
                val selected = if (direct != null) TelefonTransportArt.WIFI to direct else
                    TelefonTransportwahl.oeffnen(wifiAvailable && LanFreigabe.erlaubt() && host.isNotBlank(), peer.bluetooth_address,
                        !peer.bluetooth_inbound && storage.bluetoothEnabled() && bluetooth.erlaubt(),
                        wifi = { TelefonTcpRoehre(host) }, bluetooth = bluetooth::verbinden)
                session(peer, selected.first, selected.second,
                    wifiHost = if (selected.first == TelefonTransportArt.WIFI) host else "",
                    authenticated = { authenticated = true })
            } catch (error: Exception) {
                synchronized(this) {
                    if (LanFreigabe.erlaubt() && !authenticated && generation == pairingGeneration && activeTransport?.first == TelefonTransportArt.WIFI)
                        safePeer()?.takeIf { it.device_id == passive?.device_id && it.last_host.isNotBlank() }
                            ?.let { storage.savePeer(it.copy(last_host = "")) }
                }
                if (generation == pairingGeneration && serviceRunning && storage.enabled()) _state.value = _state.value.copy(connection = TelefonVerbindungsstatus.OFFLINE, error = error.message.orEmpty())
            } finally {
                activeTransport = null; connecting.set(false)
                if (serviceRunning && storage.enabled() && safePeer() != null) {
                    Thread.sleep(1_000)
                    reconnect()
                }
            }
        }
    }

    private fun retryFinish(peer: TelefonPeer, host: String): Boolean = runCatching {
        if (peer.pending_finish.isBlank()) return@runCatching false
        val sent = TelefonKanonisch.json.parseToJsonElement(peer.pending_finish) as JsonObject
        LanFreigabe.pruefen()
        Socket().use { socket ->
            LanFreigabe.beobachten(socket).use {
            socket.connect(InetSocketAddress(host, TelefonParameter.PORT), 10_000); socket.soTimeout = 10_000
            TelefonRahmen.schreiben(socket.getOutputStream(), sent)
            val finish = TelefonRahmen.lesen(socket.getInputStream())
            requireExact(finish, setOf("p", "type", "side", "transcript", "proof"))
            if (finish.string("p") != TelefonParameter.PROTOKOLL || finish.string("type") != "pair_finish" ||
                finish.string("side") != "desktop" || finish.string("transcript") != sent.string("transcript"))
                throw TelefonProtokollFehler("Ungültiger Pairing-Abschluss.")
            TelefonKrypto.b64(finish.string("proof"), 32)
            LanFreigabe.pruefen()
            }
        }
        // Erst der anschließende gepinnte FS-Reconnect bestätigt den Abschluss lokal.
        true
    }.getOrDefault(false)

    private fun session(initialPeer: TelefonPeer, transport: TelefonTransportArt, pipe: TelefonRoehre,
                        bluetoothAddress: String = "", wifiHost: String = "", bluetoothInbound: Boolean = false, authenticated: () -> Unit = {}) {
        val generation = pairingGeneration
        var peer = try { peerEffect(initialPeer, generation) { it } }
            catch (error: Exception) { pipe.close(); throw error }
        val (identity, staticPrivate) = storage.identity(Build.MODEL.orEmpty())
        synchronized(this) {
            if (!serviceRunning || !storage.enabled() || generation != pairingGeneration || safePeer() != peer) {
                pipe.close(); staticPrivate.fill(0); return
            }
            activeTransport = transport to pipe
        }
        val authenticationDeadline = if (transport == TelefonTransportArt.BLUETOOTH)
            TelefonPaarungsRoehre(pipe, 15_000) else null
        _state.value = _state.value.copy(connection = TelefonVerbindungsstatus.AUTHENTICATING, error = "")
        developerDiagnostics.ereignis("authenticating", if (transport == TelefonTransportArt.WIFI) "wifi" else "bluetooth")
        var fileCleanupChannel: TelefonSecureChannel? = null
        val previousLifetime = receiveLifetime.get()
        receiveLifetime.set { pruefeSitzungsTransport(pipe, generation) }
        try {
            val secrets = TelefonSession.start(identity, peer, staticPrivate)
            TelefonRahmen.schreiben(pipe.output, secrets.start)
            TelefonSession.finish(secrets, TelefonRahmen.lesen(pipe.input), identity, peer,
                 pipe.input, pipe.output).also { fileCleanupChannel = it }.use { channel ->
                val noteSession = PersonalNoteSession()
                synchronized(this) { noteSessions[channel] = noteSession; sessionPipes[channel] = pipe }
                try {
                channel.send(buildJsonObject {
                    put("type", JsonPrimitive("session_ready")); put("connection_id", JsonPrimitive(UUID.randomUUID().toString()))
                    put("capabilities_revision", JsonPrimitive(maxOf(1, peer.capabilities_revision))); put("last_received_seq", JsonPrimitive(-1))
                })
                val ready = channel.receive()
                pruefeSitzungsTransport(pipe, generation)
                TelefonNachrichten.validateReady(ready)
                developerDiagnostics.ereignis("secure_ready", if (transport == TelefonTransportArt.WIFI) "wifi" else "bluetooth")
                authenticationDeadline?.disarm()
                authenticated()
                peerEffect(peer, generation) { current ->
                    peer = current
                    if (peer.state == "paired_unverified") {
                        peer = peer.copy(state = "paired", pending_finish = "", pending_finish_expires_ms = 0)
                        storage.savePeer(peer)
                        initializePersonalDefaults(reconnectAfterChange = false)
                        if (transport == TelefonTransportArt.BLUETOOTH && peer.bluetooth_inbound) storage.setBluetoothEnabled(true)
                    }
                    peer = ensureControlMessages(peer)
                    queue.removeKind(peer.device_id, "personal_sync.settings")
                    queue.queue(peer.device_id, "personal_sync.settings", buildJsonObject {
                        put("format", JsonPrimitive(1)); put("own_device", JsonPrimitive(peer.own_device && storage.personalOwnDevice()))
                    }, 86_400_000)
                    peer = queueNoteSettings(peer, force = true, session = noteSession)
                }
                val controlDeadline = TelefonPaarungsRoehre(pipe, 15_000)
                val controls = sendDue(peer, channel, generation, true).toMutableSet()
                try { while (controls.isNotEmpty() || peerEffect(peer, generation) {
                        // Common preferences may await the desktop controller's
                        // complete local snapshot while its UI is in the tray.
                        // Their convergence gates content, not FS1 connectivity.
                        !usesCommonPreferences(it) && noteModeSupported(it) &&
                            it.personal_notes_sync_granted && it.remote_personal_notes_sync_granted && !noteModeReady(it, noteSession)
                    }) {
                    val payload = channel.receive()
                    pruefeSitzungsTransport(pipe, generation)
                    when (payload.string("type")) {
                        "ack" -> {
                            TelefonNachrichten.validateAck(payload)
                            val id = payload.string("message_id")
                            mediaTransport(channel)?.acknowledge(payload)
                            handleSessionAck(peer, payload, noteSession, generation, transport, channel)
                            if (id in controls) {
                                if (payload.string("status") !in setOf("accepted", "duplicate"))
                                    throw TelefonProtokollFehler("Magnolie Notes hat die Sitzung beendet. App und Organizer müssen denselben Protokollstand verwenden.")
                                controls.remove(id)
                            }
                        }
                         "message" -> receiveMessage(peer, payload, channel, generation)
                         DesktopScreenDraftPhoneChannel.TYPE -> Unit // Not established; never queue or ACK.
                        "ping" -> {
                            TelefonNachrichten.validateHeartbeat(payload)
                            channel.send(buildJsonObject { put("type", JsonPrimitive("pong")); put("ping_id", payload.getValue("ping_id")); put("sent_ms", payload.getValue("sent_ms")) })
                        }
                        "close" -> { handleSessionClose(peer, payload, generation); return }
                        else -> throw TelefonProtokollFehler("Unbekannter sicherer Inhalt.")
                    }
                    controls.addAll(sendDue(peer, channel, generation, true))
                } } finally { controlDeadline.disarm() }
                peer = sessionEstablished(peer, generation, transport, wifiHost, bluetoothAddress, bluetoothInbound)
                 val desktopScreenDraftSource = peerEffect(peer, generation) { current ->
                     activeChannel = channel
                    runCatching { NativeFilePairingAuthority.fromAuthenticatedIdentity(identity) }.getOrNull()?.let {
                        fileChannelIdentities[channel] = it
                    } // Unavailable file projection never creates/reloads identity or changes other modules.
                     refreshSharedPreferenceState()
                     if (transport == TelefonTransportArt.WIFI && pipe is TelefonTcpRoehre)
                         desktopScreenDraftDispatch.bind(DesktopScreenDraftNotesDispatch.Original(
                             current.device_id, current.static_public, current.display_name, channel, pipe) {
                             val liveTransport = activeTransport
                             check(serviceRunning && pairingGeneration == generation && activeChannel === channel &&
                                 liveTransport?.first == TelefonTransportArt.WIFI && liveTransport.second === pipe)
                         })
                     else null
                }
                maybeStartWebcam()
                screenDispatch.refresh()
                peerEffect(peer, generation) { current ->
                    queue.readyPersonalBatches().filter { it.first == current.device_id }.forEach {
                        completePersonalBatch(current, it.second, noteSession)
                    }
                }
                synchronized(this) {
                    refreshCustomAuthorization()
                    if (customSupported(peer)) Ablage.hole(context).bestand.value.personalCustom.local?.let {
                        queue.removeKind(peer.device_id, "personal_sync.custom_settings")
                        queue.queue(peer.device_id, "personal_sync.custom_settings", it, 86_400_000)
                    }
                    if (transport == TelefonTransportArt.WIFI && !usesCommonPreferences(peer) && automaticWifi(peer))
                        requestCustom("auto_wifi")
                }
                startPersonalSyncOnSecureWifi(peer, channel, generation)
                 beginMediaSupport(peer, channel, generation)
                 sendReadySessionWork(peer, channel, generation)
                 while (serviceRunning && storage.enabled()) {
                    val payload = channel.receive()
                    pruefeSitzungsTransport(pipe, generation)
                    when (payload.string("type")) {
                        "ping" -> {
                            TelefonNachrichten.validateHeartbeat(payload)
                            channel.send(buildJsonObject { put("type", JsonPrimitive("pong")); put("ping_id", payload.getValue("ping_id")); put("sent_ms", payload.getValue("sent_ms")) })
                        }
                        "pong" -> TelefonNachrichten.validateHeartbeat(payload)
                        "ack" -> {
                            if (receiveMediaSupportAck(peer, channel, generation, payload)) continue
                            if (receivePrivateMediaSettingsAck(channel, payload)) continue
                            mediaTransport(channel)?.acknowledge(payload)
                             handleSessionAck(peer, payload, noteSession, generation, transport, channel)
                        }
                        "message" -> receiveMessage(peer, payload, channel, generation)
                         DesktopScreenDraftPhoneChannel.TYPE -> {
                             desktopScreenDraftSource?.let { desktopScreenDraftDispatch.receive(it, payload) }
                             continue // Draft-only receipt; never sends durable work in response.
                         }
                         "close" -> { handleSessionClose(peer, payload, generation); return }
                        else -> throw TelefonProtokollFehler("Unbekannter sicherer Inhalt.")
                    }
                     sendReadySessionWork(peer, channel, generation)
                }
                } finally {
                    retireWebcam(channel)
                     screenDispatch.retire(channel)
                     desktopScreenDraftDispatch.retire(channel)
                    synchronized(this) {
                        if (activeChannel === channel) {
                            activeChannel = null
                            clearMediaPreferenceState()
                        }
                        fileChannelIdentities.remove(channel)
                        noteSessions.remove(channel)
                        sessionPipes.remove(channel)
                        mediaSupportReaders.remove(channel)?.retire()
                        mediaSessions.remove(channel)
                        contactGroupWriter.clear(channel); contactValueWriter.clear(channel); contactGroupTitleWriter.clear(channel)
                        retireInvalidPersonalActors()
                        refreshSharedPreferenceState()
                    }
                }
            }
        } catch (error: Exception) {
            if (serviceRunning && storage.enabled() && generation == pairingGeneration)
                developerDiagnostics.ereignis("failed", if (transport == TelefonTransportArt.WIFI) "wifi" else "bluetooth", true)
            throw error
        } finally {
            if (previousLifetime == null) receiveLifetime.remove() else receiveLifetime.set(previousLifetime)
            authenticationDeadline?.close()
            developerDiagnostics.ereignis("closed", if (transport == TelefonTransportArt.WIFI) "wifi" else "bluetooth")
            staticPrivate.fill(0); runCatching { pipe.close() }
            fileCleanupChannel?.let { nativeGalleryFileTransportEnded(it) }
            if (generation == pairingGeneration && serviceRunning && storage.enabled()) _state.value = _state.value.copy(connection = TelefonVerbindungsstatus.OFFLINE)
        }
    }

    // Called only for a frame received through the authenticated session channel.
    @Synchronized internal fun handleSessionClose(expected: TelefonPeer, payload: JsonObject, generation: Long) {
        TelefonNachrichten.exact(payload, setOf("type", "reason"))
        require(payload.string("type") == "close" && payload.string("reason") in
            setOf("normal", "shutdown", "better_transport", "unpaired", "protocol_upgrade"))
        peerEffect(expected, generation) { if (payload.string("reason") == "unpaired") unpair() }
    }

    internal fun sessionEstablished(expected: TelefonPeer, generation: Long, transport: TelefonTransportArt,
                                    wifiHost: String = "", bluetoothAddress: String = "", bluetoothInbound: Boolean = false): TelefonPeer =
        peerEffect(expected, generation) { current ->
            val peer = current.copy(last_contact_ms = System.currentTimeMillis(),
                last_host = wifiHost.ifBlank { current.last_host },
                bluetooth_address = bluetoothAddress.ifBlank { current.bluetooth_address },
                bluetooth_inbound = if (bluetoothAddress.isNotBlank()) bluetoothInbound else current.bluetooth_inbound)
            if (bluetoothAddress.isNotBlank()) { bluetoothBindingAddress = ""; bluetoothBindingUntil = 0 }
            storage.savePeer(peer)
            _state.value = _state.value.copy(peer = peer, pairedComputers = savedComputers(), bluetoothSelecting = false, bluetoothEnabled = storage.bluetoothEnabled(),
                bluetoothDevices = emptyList(), error = "", connection = if (transport == TelefonTransportArt.WIFI)
                    TelefonVerbindungsstatus.ONLINE_WIFI else TelefonVerbindungsstatus.ONLINE_BLUETOOTH)
            developerDiagnostics.ereignis("online", if (transport == TelefonTransportArt.WIFI) "wifi" else "bluetooth")
            peer
        }

    private fun unwrappedActorRun(peer: TelefonPeer, message: JsonObject): Boolean {
        val kind = (message["kind"] as? JsonPrimitive)?.takeIf { it.isString }?.content ?: return false
        if (kind !in PERSONAL_SYNC_DATA_KINDS && kind != PhoneContentScope.DATA_KIND) return false
        val wrapped = message["body"] as? JsonObject ?: return false
        val body = if (kind == PhoneContentScope.DATA_KIND) {
            wrapped["body"] as? JsonObject ?: return false
        } else wrapped
        val run = (body["run_id"] as? JsonPrimitive)?.takeIf { it.isString }?.content ?: return false
        return queue.isActorRun(peer.device_id, run)
    }

    internal fun receiveMessage(sessionPeer: TelefonPeer, message: JsonObject, channel: TelefonSecureChannel,
                                generation: Long) {
        if (!sessionTransportAktuell(channel, generation, establishedOnly = false)) return
        val pipe = activeTransport?.second ?: return
        val previousLifetime = receiveLifetime.get()
        receiveLifetime.set {
            pruefeSitzungsTransport(pipe, generation)
            if (!sessionTransportAktuell(channel, generation, establishedOnly = false))
                throw TelefonProtokollFehler("Die empfangene Sitzung ist nicht mehr aktuell.")
        }
        try { receiveMessageCurrent(sessionPeer, message, channel, generation) }
        finally { if (previousLifetime == null) receiveLifetime.remove() else receiveLifetime.set(previousLifetime) }
    }

    private fun receiveMessageCurrent(sessionPeer: TelefonPeer, message: JsonObject, channel: TelefonSecureChannel,
                                      generation: Long) {
        if (nativeMediaSupportChecked && message["kind"] == JsonPrimitive(NativeMediaSupportAttempt.KIND)) {
            val feature = ((message["body"] as? JsonObject)?.get("feature") as? JsonPrimitive)?.content
            if (feature != null && NativeMediaSupportAttempt.valid(message, System.currentTimeMillis(), feature)) {
                beginMediaSupport(sessionPeer, channel, generation, feature)?.let {
                    receiveMediaSupportFrame(sessionPeer, channel, generation, it, message)
                }
            }
            return // Never store, replay, or share the private probe with other dispatchers.
        }
        if (PhoneScreenControl.reserved(message)) {
            screenDispatch.receive(channel, message)
            return
        }
        if (PhoneWebcamControl.reserved(message)) {
            receiveWebcamControl(message, channel, generation)
            return // Never enter ordinary replay/identifier/personal-store routing.
        }
        val media = mediaTransport(channel)
        if (message["kind"] in setOf(JsonPrimitive("capabilities.update"), JsonPrimitive("grants.update"), JsonPrimitive("personal_sync.settings")))
            media?.invalidate()
        if (message["kind"] == JsonPrimitive(MediaSyncSettings.KIND)) {
            val settings = privateMediaSettings(channel)
            if (settings != null) {
                settings.receive(message)
                retireChangedPrivatePcReceive(channel)
                if (privatePcReceiveChecked) refreshMediaPreferenceState()
                return // This settings-only lane never enters legacy media workers or the personal outbox.
            }
            if (media == null) {
                TelefonNachrichten.validate(message)
                channel.send(TelefonNachrichten.ack(message.string("message_id"), "rejected", "not_granted"))
            } else media.receive(message, channel::send)
            return
        }
        if (message["kind"] == JsonPrimitive(MediaSyncSettings.RESULT_KIND)) {
            if (media == null) {
                TelefonNachrichten.validate(message)
                channel.send(TelefonNachrichten.ack(message.string("message_id"), "rejected", "not_granted"))
            } else media.receiveManualResult(message, channel::send)
            return
        }
        if (message["kind"] == JsonPrimitive(MediaSyncSettings.START_KIND)) {
            TelefonNachrichten.validate(message)
            channel.send(TelefonNachrichten.ack(message.string("message_id"), "rejected", "not_granted"))
            return // Phone requests are never a desktop-to-phone legacy command.
        }
        if (message["kind"] == JsonPrimitive(NativeGallerySavedReadbackRequest.KIND)) {
            if (!privatePcReceiveChecked) return
            val route = synchronized(this) {
                val owner = galleryFileConnection?.takeIf { it.channel === channel && !it.isEnded }
                val transport = activeTransport?.takeIf { it.first == TelefonTransportArt.WIFI }
                if (owner == null || transport == null || !sessionTransportAktuell(channel, generation)) null
                else owner to transport.second
            } ?: return
            val (connection, pipe) = route
            val documents = Ablage.hole(context)
            fun live() = activeChannel === channel && pairingGeneration == generation &&
                activeTransport?.second === pipe && !connection.isEnded && nativeGalleryHandlersReady
            try {
                val book = NativeGalleryReceiveBookPermit.capture({ Ablage.hole(context) }) {
                    Ablage.hole(context) === documents && documents.synchronisationsSchreibbar()
                }
                connection.receiveSavedPcReadback(channel, message, book, ::live)
            } catch (_: PhotoFolderScopeError) {
                // An unaffiliated or revoked historical request does not open an incoming run.
            }
            return
        }
        if (message["kind"] == JsonPrimitive(MediaMixedPreflight.REQUEST)) {
            if (!nativePcMixedChecked) return
            val route = synchronized(this) {
                val owner = galleryFileConnection?.takeIf { it.channel === channel && !it.isEnded }
                val transport = activeTransport?.takeIf { it.first == TelefonTransportArt.WIFI }
                if (owner == null || transport == null || !sessionTransportAktuell(channel, generation)) null
                else owner to transport.second
            } ?: return
            val (connection, pipe) = route
            val documents = Ablage.hole(context)
            fun live() = activeChannel === channel && pairingGeneration == generation &&
                activeTransport?.second === pipe && !connection.isEnded && nativeGalleryVideoHandlersReady
            try {
                val book = NativeGalleryReceiveBookPermit.capture({ Ablage.hole(context) }) {
                    Ablage.hole(context) === documents && documents.synchronisationsSchreibbar()
                }
                connection.answerMixedPcPreflight(channel, message, book, ::live) { reply, requireCurrent ->
                    requireCurrent()
                    channel.sendEphemeral(reply, pipe, {
                        if (!live() || System.currentTimeMillis() >= reply.long("expires_ms"))
                            DeviceFileControl.fail("media_mixed_preflight_current_owner_required")
                    })
                }
            } catch (_: PhotoFolderScopeError) {
                // No positive proof. Leave the original reader available for the local consent choice.
            }
            return
        }
        if (message["kind"] in setOf(JsonPrimitive(DeviceFileControl.KIND), JsonPrimitive(MediaOfferEnvelope.KIND), JsonPrimitive(DeviceFileAcceptanceEnvelope.KIND),
                JsonPrimitive(DeviceFileChunkEnvelope.REQUEST), JsonPrimitive(DeviceFileChunkEnvelope.RESULT),
                JsonPrimitive(DeviceFileSavedEnvelope.KIND), JsonPrimitive(DeviceFileSourceCommand.REQUEST),
                JsonPrimitive(DeviceFileSourceCommand.RESULT), JsonPrimitive(DeviceFileSourceCommand.CATALOG),
                JsonPrimitive(DeviceFileSourceCommand.PERMISSION_RESULT), JsonPrimitive(DeviceFileSourceCommand.RUN_RESULT))) {
            val connection = nativeGalleryConnectionForMessage(sessionPeer, message, channel, generation)
            // Runtime/session callbacks acquire Werk: never dispatch under its monitor.
            val runtime = connection.runtime
            val sourceCommand = if (message["kind"] == JsonPrimitive(DeviceFileSourceCommand.REQUEST))
                DeviceFileSourceCommand.parse(message) else null
            if (sourceCommand?.operation == "request_read") {
                var prepared: JsonObject? = null
                val replyCompleted = connection.enqueuePermissionCommand({ active ->
                    prepared = active.preparePermissionReply(message, galleryPermissionCommands)
                }, { active ->
                    active.sendPreparedPermissionReply(message, prepared ?: DeviceFileControl.fail("file_sources_invalid_command"), channel::send)
                    active.sendControls()
                })
                // Actual receive loops run off the UI. The UI dispatch entry
                // itself stays nonblocking, even while the socket cannot write.
                if (android.os.Looper.myLooper() != android.os.Looper.getMainLooper())
                    connection.awaitPermissionReplyOnSocket(replyCompleted, sourceCommand.expires)
                return
            }
            if (message["kind"] in setOf(JsonPrimitive(MediaOfferEnvelope.KIND), JsonPrimitive(DeviceFileChunkEnvelope.RESULT))) {
                connection.receiveIncomingMedia(channel, message) {
                    val documents = Ablage.hole(context)
                    NativeGalleryReceiveBookPermit.capture({ Ablage.hole(context) }) {
                        Ablage.hole(context) === documents && documents.synchronisationsSchreibbar()
                    }
                }
            }
            else if (message["kind"] == JsonPrimitive(DeviceFileControl.KIND)) runtime.observeControls(message)
            else if (message["kind"] in setOf(JsonPrimitive(DeviceFileAcceptanceEnvelope.KIND), JsonPrimitive(DeviceFileChunkEnvelope.REQUEST),
                JsonPrimitive(DeviceFileSavedEnvelope.KIND))) runtime.receiveTransferMessage(message, channel::send)
            else if (message["kind"] == JsonPrimitive(DeviceFileSourceCommand.REQUEST))
                runtime.receiveSourceCommand(message, channel::send, runCommands = galleryRunCommands, resumeCommands = galleryResumeCommands)
            else DeviceFileControl.fail("file_sources_unexpected_result")
            runtime.sendControls()
            if (privatePcReceiveChecked && message["kind"] == JsonPrimitive(DeviceFileControl.KIND))
                refreshMediaPreferenceState()
            return // Reserved file frames never enter personal-store staging/ACKs.
        }
        // Reserved frames never fall through to ordinary receive/staging.
        if (PersonalSyncActor.isReservedMessage(message)) {
            receiveActorMessage(sessionPeer, message, channel, generation)
            return
        }
        if (message["kind"] == JsonPrimitive(TimeControlProtokoll.REQUEST)) {
            receiveTimeControl(sessionPeer, message, channel, generation)
            return
        }
        if (message["kind"] == JsonPrimitive(TimeControlProtokoll.REPORT)) return
        if (unwrappedActorRun(sessionPeer, message)) return
        if (message["kind"] == JsonPrimitive("device_status.request") &&
            (message["body"] as? JsonObject)?.get("version") == JsonPrimitive(ContactGroupTitleWrite.VERSION)) {
            receiveContactGroupTitleWrite(sessionPeer, message, channel, generation)
            return
        }
        if (message["kind"] == JsonPrimitive("device_status.request") &&
            (message["body"] as? JsonObject)?.get("version") == JsonPrimitive(ContactValueWrite.VERSION)) {
            receiveContactValueWrite(sessionPeer, message, channel, generation)
            return
        }
        if (message["kind"] == JsonPrimitive("device_status.request") &&
            (message["body"] as? JsonObject)?.get("version") in setOf(JsonPrimitive(ContactGroupWrite.VERSION), JsonPrimitive(ContactGroupProbe.VERSION))) {
            receiveContactGroupWrite(sessionPeer, message, channel, generation)
            return
        }
        if (message["kind"] == JsonPrimitive("device_status.request") &&
            (message["body"] as? JsonObject)?.get("version") == JsonPrimitive(PhoneTimeZone.VERSION)) {
            receiveTimeZoneRead(sessionPeer, message, channel, generation)
            return
        }
        if (message["kind"] == JsonPrimitive("device_status.request") &&
            (message["body"] as? JsonObject)?.get("version") in setOf(JsonPrimitive(11), JsonPrimitive(io.gitlab.maik3531.magnolienotes.Entwicklermodus.ABSTURZ_DIAGNOSE_VERSION))) {
            receiveDeveloperRead(sessionPeer, message, channel, generation)
            return
        }
        if (message["kind"] == JsonPrimitive("device_status.request") &&
            (message["body"] as? JsonObject)?.get("version") in setOf(JsonPrimitive(ContactRead.VERSION), JsonPrimitive(ContactRead.PROFILE_VERSION), JsonPrimitive(ContactRead.PROFILE_DIAGNOSTIC_VERSION))) {
            receiveContactRead(sessionPeer, message, channel, generation)
            return
        }
        val replies = mutableListOf<JsonObject>()
        val reportWrites = mutableMapOf<JsonObject, (() -> Unit) -> Unit>()
        val customSettingsSession = if (message["kind"] == JsonPrimitive("personal_sync.custom_settings"))
            synchronized(this) { noteSessions[channel] } else null
        val epoch = identifierEpoch
        val permissions = identifierPermissionMask()
        peerEffect(sessionPeer, generation) {
            receiveMessageBound(it, message, replies::add, noteSessions[channel], null, reportWrites)
            // Publish equivalent pending metadata atomically with peer persistence.
            replies.forEach { reply -> observeMediaSupportControl(sessionPeer, message, reply, channel, generation, false) }
        }
        replies.forEach { reply ->
            observeNativeFileOwnDecision(sessionPeer, message, reply, channel, generation, false)
            if ((reply["body"] as? JsonObject)?.containsKey("identifiers") == true) {
                peerEffect(sessionPeer, generation) { current ->
                    if (epoch == identifierEpoch && permissions == identifierPermissionMask() && identifiersAllowed(current) &&
                        System.currentTimeMillis() < message.long("expires_ms")) channel.send(reply)
                }
            } else {
                val reportWrite = reportWrites[reply]
                if (reportWrite == null) channel.send(reply)
                else reportWrite { channel.send(reply) }
            }
            if (customSettingsSession != null && reply["type"] == JsonPrimitive("ack") &&
                reply["status"]?.jsonPrimitive?.content in setOf("accepted", "duplicate")) {
                peerEffect(sessionPeer, generation) {
                    if (noteSessions[channel] === customSettingsSession &&
                        sessionTransportAktuell(channel, generation, establishedOnly = false))
                        customSettingsSession.customSettingsReceived = message.getValue("body").jsonObject
                }
            }
            observeMediaSupportControl(sessionPeer, message, reply, channel, generation, true)
            observeNativeFileOwnDecision(sessionPeer, message, reply, channel, generation, true)
        }
        if (nativeMediaSupportChecked && activeChannel === channel && message["kind"].let {
                it is JsonPrimitive && it.content in mediaSupportControls
            }) {
            beginMediaSupport(sessionPeer, channel, generation)
            retireChangedPrivatePcReceive(channel)
        }
        if (message["kind"] == JsonPrimitive("capabilities.update") && replies.any {
                it["type"] == JsonPrimitive("ack") && it["status"] == JsonPrimitive("accepted") }) {
            observeWebcamDiscovery(channel, generation, message["body"] as JsonObject)
            val original = activeTransport
            val pipe = original?.second as? TelefonTcpRoehre
            if (original?.first == TelefonTransportArt.WIFI && generation == pairingGeneration && serviceRunning) {
                screenDispatch.observe(channel, pipe, message["body"] as JsonObject) {
                    check(serviceRunning && generation == pairingGeneration && activeChannel === channel &&
                        activeTransport === original) { "screen_original_wlan_parent_retired" }
                }
            }
        }
        if (message["kind"] in setOf(JsonPrimitive("capabilities.update"), JsonPrimitive("grants.update"), JsonPrimitive("personal_sync.settings")))
            refreshMediaPreferenceState()
    }

    private fun queueRequestedPersonalAttachments(peerId: String, body: JsonObject) {
        val runId = body.string("run_id")
        val policy = queue.personalRunPolicy(peerId, runId) ?: throw TelefonProtokollFehler("Personal-Sync-Policy fehlt.")
        val reply = (body["reply"] as JsonPrimitive).content.toBooleanStrict()
        val wants = (body["wants"] as JsonArray).map { raw ->
            val want = raw as JsonObject
            want.string("sha256") to (want["ranges"] as JsonArray).map { range ->
                (range as JsonArray).map { (it as JsonPrimitive).content.toInt() }
            }
        }
        queue.requestedAttachmentChunks(peerId, runId, reply, body.string("records_hash"), wants,
            activeTransport?.first ?: TelefonTransportArt.WIFI).forEach { (hash, index, bytes) ->
            try {
                queue.queue(peerId, "personal_sync.attachment_chunk", buildJsonObject {
                    put("format", JsonPrimitive(2)); put("run_id", JsonPrimitive(runId)); put("reply", JsonPrimitive(reply))
                    put("records_hash", body.getValue("records_hash")); put("sha256", JsonPrimitive(hash))
                    put("index", JsonPrimitive(index)); put("data", JsonPrimitive(Base64.getEncoder().encodeToString(bytes)))
                }, 86_400_000, transportPolicy = policy)
            } finally { bytes.fill(0) }
        }
    }

    private fun actorAttachmentManifest(batches: List<JsonObject>, manifest: JsonObject): Map<String, JsonObject> {
        val records = batches.flatMap { PersonalSyncProtokoll.decodeBatch(it.getValue("body") as JsonObject) }
        val rawRecords = batches.flatMap { ((it.getValue("body") as JsonObject).getValue("records") as JsonArray).map { value -> value as JsonObject } }
        require(PhoneContentScope.filterRecords(rawRecords, manifest) == rawRecords) { "actor_record_outside_scope" }
        val descriptors = records.filter { it.kind == "note" }.flatMap {
            (it.value["attachments"] as? JsonArray).orEmpty().map { value -> value as JsonObject }
        }.groupBy { it.string("sha256") }.mapValues { (_, values) ->
            values.first().also { first -> require(values.all { it["size"] == first["size"] && it["mime"] == first["mime"] }) }
        }
        require(descriptors.size <= 256 && descriptors.values.sumOf { it.long("size") } <= 50L * 1024 * 1024)
        return descriptors
    }

    private fun requestActorIncomingAttachments(peerId: String, run: String, batches: List<JsonObject>, manifest: JsonObject) {
        val body = batches.last().getValue("body") as JsonObject
        val aggregate = body.string("records_hash")
        val policy = queue.personalRunPolicy(peerId, run) ?: throw TelefonProtokollFehler("Personal-Sync-Policy fehlt.")
        val privatePeer = PersonalSyncActor.storagePeer(run)
        actorAttachmentManifest(batches, manifest).toSortedMap().forEach { (hash, descriptor) ->
            val size = descriptor.long("size").toInt()
            queue.registerIncomingAttachment(privatePeer, run, true, aggregate, hash, size, descriptor.string("mime"), policy, batches.last().long("expires_ms"))
            val total = (size + PersonalSyncProtokoll.CHUNK_RAW - 1) / PersonalSyncProtokoll.CHUNK_RAW
            for (start in 0 until total step 8) {
                queue.queue(peerId, "personal_sync.attachment_request", buildJsonObject {
                    put("format", 2); put("run_id", run); put("reply", true); put("records_hash", aggregate)
                    put("wants", buildJsonArray { add(buildJsonObject {
                        put("sha256", hash); put("ranges", buildJsonArray { add(JsonArray(listOf(JsonPrimitive(start), JsonPrimitive(minOf(start + 8, total))))) })
                    }) })
                }, 60000, transportPolicy = policy)
            }
        }
    }

    private fun receiveActorMessage(sessionPeer: TelefonPeer, message: JsonObject, channel: TelefonSecureChannel, generation: Long) {
        var savedReportRun: String? = null
        val reply = synchronized(this) {
            if (!sessionTransportAktuell(channel, generation)) return@synchronized null
            val peer = safePeer()?.takeIf { it.device_id == sessionPeer.device_id && it.static_public == sessionPeer.static_public }
                ?: return@synchronized null
            try {
                val now = System.currentTimeMillis()
                TelefonNachrichten.validateHeader(message, now)
                require(message.long("expires_ms") > now && (message.string("kind") == PersonalSyncActor.DATA_KIND ||
                    message.long("expires_ms") - message.long("created_ms") <= 60000))
                val body = message.getValue("body") as JsonObject
                when (message.string("kind")) {
                    PersonalSyncActor.START_KIND -> {
                        PersonalSyncActor.validateStart(body)
                        if (currentActorSource(peer.device_id, peer.static_public, channel, generation) == null) return@synchronized null
                        val run = body.string("run_id")
                        val existing = personalActorHandles[run]
                        val status = if (existing != null) {
                            require(existing.peerId == peer.device_id && personalActorKeys[run] == peer.static_public)
                            require(personalActorJournal.readWire(existing, message.string("message_id")) == message)
                            "duplicate"
                        } else {
                            preparePersonalActor(peer.device_id, peer.static_public, run, message)
                            "accepted"
                        }
                        personalActorTransports[run] = channel
                        TelefonNachrichten.message(PersonalSyncActor.ACK_KIND,
                            PersonalSyncActor.ack(run, message.string("message_id"), status), 60000)
                    }
                    PersonalSyncActor.DATA_KIND -> {
                        val run = body.string("run_id")
                        val handle = personalActorHandles[run] ?: return@synchronized null
                        if (handle.peerId != peer.device_id || personalActorKeys[run] != peer.static_public || personalActorTransports[run] !== channel) return@synchronized null
                        var (kind, content) = PersonalSyncActor.unwrap(body)
                        val manifest = noteSessions[channel]?.localContentScope ?: return@synchronized null
                        if (kind == PhoneContentScope.DATA_KIND) {
                            val unwrapped = PhoneContentScope.unwrap(content, manifest)
                            kind = unwrapped.first; content = unwrapped.second
                        }
                        val deletionIntent = kind in setOf("personal_sync.deletion_proposals", "personal_sync.deletion_decision")
                        if (!deletionIntent && kind !in setOf("personal_sync.attachment_request", "personal_sync.attachment_result", "personal_sync.attachment_chunk", "personal_sync.batch", "personal_sync.report")) return@synchronized null
                        personalActorJournal.withActive(handle) {
                            require(kind == "personal_sync.report" || !queue.personalDirectionApplied(peer.device_id, run, true)) { "actor_already_committed" }
                            val privatePeer = PersonalSyncActor.storagePeer(run)
                            if (deletionIntent) {
                                require(peer.personal_deletions_sync_granted && peer.remote_personal_deletions_sync_granted &&
                                    commonValues(peer)?.get("skip_deletions") == JsonPrimitive(false)) { "actor_deletions_not_granted" }
                                require(queue.isActorRun(peer.device_id, run) && queue.personalRun(peer.device_id, run) != null)
                                val proposals = if (kind == "personal_sync.deletion_proposals") PersonalSyncProtokoll.decodeDeletionProposals(content)
                                else {
                                    val prior = queue.actorDeletionIntents(run, true).filter { it.string("kind") == "personal_sync.deletion_proposals" }
                                        .flatMap { PersonalSyncProtokoll.decodeDeletionProposals(it.getValue("body") as JsonObject) }.associateBy { it.proposalId }
                                    PersonalSyncProtokoll.decodeDeletionDecisions(content).map { decision ->
                                        requireNotNull(prior[decision.proposalId]).also { require(it.clock == decision.expectedClock) { "actor_decision_clock_changed" } }
                                    }
                                }
                                val members = manifest.getValue("members") as JsonObject
                                val notes = (members.getValue("notes") as JsonArray).map { (it as JsonPrimitive).content }.toSet()
                                val tasks = (members.getValue("tasks") as JsonArray).map { (it as JsonPrimitive).content }.toSet()
                                if (!proposals.all { when (it.kind) {
                                    "note" -> it.id in notes; "task" -> it.id in tasks; "attachment" -> it.parentId in notes; else -> false
                                } }) {
                                    if (kind == "personal_sync.deletion_proposals") quarantinePersonalActorIncomingTargets(handle, message)
                                    else error("actor_record_outside_scope")
                                    return@withActive // No journal/data staging or successful ACK.
                                }
                            }
                            val incomingBatches = if (kind == "personal_sync.attachment_chunk") {
                                require(content["reply"] == JsonPrimitive(true)) { "actor_reply_required" }
                                queue.readyPersonalBatches().singleOrNull { it.first == privatePeer &&
                                    (it.second.last().getValue("body") as JsonObject).let { staged ->
                                        staged["reply"] == JsonPrimitive(true) && staged["records_hash"] == content["records_hash"] && staged.string("run_id") == run
                                    } }?.second ?: throw TelefonProtokollFehler("Attachment ist nicht im Manifest.")
                            } else null
                            val descriptor = incomingBatches?.let { actorAttachmentManifest(it, manifest)[content.string("sha256")]
                                ?: throw TelefonProtokollFehler("Attachment ist nicht im Manifest.") }
                            if (kind == "personal_sync.batch") {
                                val request = queue.personalRun(peer.device_id, run) ?: throw TelefonProtokollFehler("Personal-Sync-Request fehlt.")
                                require(queue.isActorRun(peer.device_id, run))
                                require(content["reply"] == JsonPrimitive(true)) { "actor_reply_required" }
                                PersonalSyncProtokoll.validateBatchForRequest(request, content)
                                val records = (content.getValue("records") as JsonArray).map { it as JsonObject }
                                require(PhoneContentScope.filterRecords(records, manifest) == records) { "actor_record_outside_scope" }
                            }
                            if (!personalActorJournal.putWire(handle, message)) {
                                if (kind == "personal_sync.report") require(queue.personalDirectionApplied(peer.device_id, run, true)) { "actor_book_commit_missing" }
                                return@withActive
                            }
                            if (kind == "personal_sync.report") {
                                applyActorCompletionReport(peer, run, content, manifest)
                            }
                            else if (deletionIntent) {
                                queue.stageActorDeletionIntent(run, JsonObject(message + mapOf("kind" to JsonPrimitive(kind), "body" to content)))
                            }
                            else if (kind == "personal_sync.batch") {
                                val semantic = JsonObject(message + mapOf("kind" to JsonPrimitive(kind), "body" to content))
                                queue.stagePersonalBatch(privatePeer, semantic)?.let { requestActorIncomingAttachments(peer.device_id, run, it, manifest) }
                            }
                            else if (kind == "personal_sync.attachment_request") queueRequestedPersonalAttachments(peer.device_id, content)
                            else if (kind == "personal_sync.attachment_chunk") {
                                val policy = queue.personalRunPolicy(peer.device_id, run) ?: throw TelefonProtokollFehler("Personal-Sync-Policy fehlt.")
                                val hash = content.string("sha256"); val aggregate = content.string("records_hash")
                                val raw = Base64.getDecoder().decode(content.string("data"))
                                try {
                                    queue.stageIncomingAttachmentChunk(privatePeer, run, true, aggregate, hash,
                                        requireNotNull(descriptor).long("size").toInt(), descriptor.string("mime"), content.long("index").toInt(), raw,
                                        policy, message.long("expires_ms"))
                                } finally { raw.fill(0) }
                                if (!queue.incomingAttachmentComplete(privatePeer, run, true, aggregate, hash) &&
                                    queue.missingAttachmentRanges(privatePeer, run, true, aggregate, hash).isEmpty()) {
                                    val sink = object : java.io.OutputStream() {
                                        override fun write(value: Int) {}
                                        override fun write(bytes: ByteArray, offset: Int, length: Int) {}
                                    }
                                    require(queue.verifyIncomingAttachment(privatePeer, run, true, aggregate, hash, sink)) { "actor_attachment_invalid" }
                                    queue.queue(peer.device_id, "personal_sync.attachment_result", buildJsonObject {
                                        put("format", 2); put("run_id", run); put("reply", true); put("records_hash", aggregate)
                                        put("sha256", hash); put("state", "complete"); put("error", "none")
                                    }, 86_400_000, transportPolicy = policy)
                                }
                            }
                            else {
                                if (content.string("state") == "complete") queue.completeOutgoingAttachment(peer.device_id, run,
                                    (content["reply"] as JsonPrimitive).content.toBooleanStrict(), content.string("records_hash"), content.string("sha256"))
                                queue.releasePersonalReport(peer.device_id, run, queue.personalRunPolicy(peer.device_id, run)
                                    ?: throw TelefonProtokollFehler("Personal-Sync-Policy fehlt."))
                            }
                        }
                        if (deletionIntent) return@synchronized null // No successful deletion receipt before native book commit.
                        if (kind == "personal_sync.report") savedReportRun = run
                        TelefonNachrichten.message(PersonalSyncActor.ACK_KIND,
                            PersonalSyncActor.ack(run, message.string("message_id")), 60000)
                    }
                    PersonalSyncActor.ACK_KIND -> {
                        PersonalSyncActor.validateAck(body)
                        val run = body.string("run_id")
                        val handle = personalActorHandles[run] ?: return@synchronized null
                        if (handle.peerId != peer.device_id || personalActorKeys[run] != peer.static_public || personalActorTransports[run] !== channel) return@synchronized null
                        personalActorCompletions[run]?.let { completion ->
                            if (completion.completed) return@synchronized null
                            // A peer ACK can never substitute for an ACK which
                            // this native endpoint must actually send itself.
                            if (completion.guard.expectsNativeAcknowledgment(body.string("message_id"))) return@synchronized null
                            personalActorJournal.putCompletionControl(handle, message)
                            completion.guard.recordPersisted(message)
                            queue.acknowledge(peer.device_id, body.string("message_id"), body.string("status"), body.string("error"))?.let {
                                completion.acknowledgments[it.decisionId] = it
                            }
                            val rejected = body.string("status") == "rejected" && body.string("error") != "temporary_failure"
                            val summary = completion.guard.summary()
                            if (!rejected && summary["saved"] == summary["expected"]) {
                                personalActorJournal.finishCompletion(handle)
                                completion.completed = true
                                queue.stopActorRun(peer.device_id, run)
                                completion.acknowledgments.values.forEach(::applyDecisionAck)
                            } else if (rejected) {
                                completion.acknowledgments.values.forEach(::applyDecisionAck)
                                stopPersonalActor(handle)
                            }
                            return@synchronized null
                        }
                        var terminal = false
                        var decisionAck: DeletionDecisionAck? = null
                        personalActorJournal.withActive(handle) {
                            val queued = queue.outboxWireMessage(peer.device_id, body.string("message_id")) ?: return@withActive
                            require(queued["kind"] == JsonPrimitive(PersonalSyncActor.DATA_KIND) &&
                                (queued["body"] as JsonObject)["run_id"] == JsonPrimitive(run))
                            personalActorJournal.putWire(handle, message)
                            val status = body.string("status"); val error = body.string("error")
                            if (status == "rejected" && error != "temporary_failure") terminal = true
                            else if (!queue.acknowledgeScopedRequest(peer.device_id, body.string("message_id"), status, error))
                                decisionAck = queue.acknowledge(peer.device_id, body.string("message_id"), status, error)
                        }
                        if (terminal) stopPersonalActor(handle)
                        else if (decisionAck != null) synchronized(Ablage.SCHREIBSPERRE) {
                            personalActorJournal.withActive(handle) {}
                            applyDecisionAck(decisionAck)
                        }
                        null
                    }
                    PersonalSyncActor.CANCEL_KIND -> {
                        PersonalSyncActor.validateCancel(body)
                        val run = body.string("run_id")
                        val handle = personalActorHandles[run] ?: return@synchronized null
                        if (handle.peerId != peer.device_id || personalActorKeys[run] != peer.static_public) return@synchronized null
                        stopPersonalActor(handle)
                        TelefonNachrichten.message(PersonalSyncActor.ACK_KIND,
                            PersonalSyncActor.ack(run, message.string("message_id")), 60000)
                    }
                    else -> null
                }
            } catch (_: Exception) { null }
        }
        // An authorized dispatch claim precedes I/O; lifecycle cancellation can close the pipe.
        // Never hold service/book/SQLite guards while waiting for a network write.
        if (reply != null) {
            channel.send(reply)
            // A queued reply, a successful book save, or a failed/unknown network
            // write is not this receipt. Record only after the real send returned.
            savedReportRun?.let { run -> synchronized(this) {
                val handle = personalActorHandles[run] ?: return@synchronized
                if (generation != pairingGeneration || activeChannel !== channel ||
                    personalActorTransports[run] !== channel || handle.peerId != sessionPeer.device_id ||
                    personalActorKeys[run] != sessionPeer.static_public) return@synchronized
                runCatching {
                    personalActorJournal.withActive(handle) {
                        check(queue.personalDirectionApplied(handle.peerId, run, true) &&
                            personalActorBooks[run] === Ablage.hole(context).bestand.value)
                        if (run !in personalActorReportReceipts) personalActorJournal.putWire(handle, reply)
                    }
                    personalActorReportReceipts.putIfAbsent(run, reply.string("message_id"))
                }
            } }
        }
    }

    /** Native terminal-start prerequisite, not peer receipt of our ACK or deletion completion.
     * Reads back exact encrypted report/ACK evidence and checks the retained saved book. */
    @Synchronized internal fun actorDataReportReceipt(handle: PersonalActorHandle): JsonObject? = runCatching {
        val receiptId = personalActorReportReceipts[handle.runId] ?: return@runCatching null
        require(personalActorHandles[handle.runId] === handle)
        personalActorJournal.withActive(handle) {
            require(queue.personalDirectionApplied(handle.peerId, handle.runId, true) &&
                personalActorBooks[handle.runId] === Ablage.hole(context).bestand.value)
            val ack = personalActorJournal.readWire(handle, receiptId)
            require(ack["kind"] == JsonPrimitive(PersonalSyncActor.ACK_KIND))
            val body = PersonalSyncActor.validateAck(ack.getValue("body") as JsonObject)
            require(body.string("status") == "accepted" && body.string("error") == "none")
            val report = personalActorJournal.readWire(handle, body.string("message_id"))
            var semantic = PersonalSyncActor.unwrap(report.getValue("body") as JsonObject)
            if (semantic.first == PhoneContentScope.DATA_KIND) {
                val manifest = requireNotNull(noteSessions[personalActorTransports[handle.runId]]?.localContentScope)
                semantic = PhoneContentScope.unwrap(semantic.second, manifest)
            }
            require(semantic.first == "personal_sync.report" && semantic.second["state"] == JsonPrimitive("complete"))
            val saved = requireNotNull(Ablage.hole(context).personalActorSavedBookState()) { "native_book_not_saved" }
            buildJsonObject { put("report", report); put("sent_ack", ack); put("saved_book", saved) }
        }
    }.getOrNull()

    private fun applyActorCompletionReport(peer: TelefonPeer, run: String, report: JsonObject, manifest: JsonObject) {
        val request = queue.personalRun(peer.device_id, run) ?: throw TelefonProtokollFehler("Personal-Sync-Request fehlt.")
        require(report["format"] == request["format"] && report["state"] == JsonPrimitive("complete") &&
            report["trigger"] == JsonPrimitive("manual") && report["error"] == JsonPrimitive("none")) { "actor_completion_report_required" }
        if (queue.personalDirectionApplied(peer.device_id, run, true)) return
        require(queue.isActorRun(peer.device_id, run))
        val privatePeer = PersonalSyncActor.storagePeer(run)
        val staged = queue.readyPersonalBatches().singleOrNull { it.first == privatePeer &&
            (it.second.last().getValue("body") as JsonObject).let { body -> body.string("run_id") == run && body["reply"] == JsonPrimitive(true) } }?.second
            ?: throw TelefonProtokollFehler("Personal-Sync-Reply fehlt.")
        val body = staged.last().getValue("body") as JsonObject
        val records = staged.flatMap { PersonalSyncProtokoll.validateBatchForRequest(request, it.getValue("body") as JsonObject) }
        val descriptors = actorAttachmentManifest(staged, manifest)
        val sent = report.getValue("sent") as JsonObject
        require(listOf("note" to "notes", "task" to "tasks", "notebook" to "notebooks").all { (kind, count) ->
            sent.long(count) == records.count { it.kind == kind }.toLong() }) { "actor_completion_counts_changed" }
        val attachments = descriptors.mapValues { (_, descriptor) -> readPreparedPersonalAttachment(privatePeer, run, true, body.string("records_hash"), descriptor) }
        val documents = Ablage.hole(context)
        val appliedKey = "${peer.device_id}:$run:true"
        val members = manifest.getValue("members") as JsonObject
        val selection = io.gitlab.maik3531.magnolienotes.daten.PersonalContentSelection(
            (members.getValue("notes") as JsonArray).map { (it as JsonPrimitive).content }.toSet(),
            (members.getValue("tasks") as JsonArray).map { (it as JsonPrimitive).content }.toSet())
        if (appliedKey !in documents.bestand.value.personalSync.applied_batches) {
            require(personalActorBooks[run] === documents.bestand.value) { "actor_phone_book_changed" }
            val preview = PersonalSync.applyScoped(documents.bestand.value, records, selection, peer.device_id, attachments, request.long("format").toInt())
            require(PersonalSync.livePersonalContent(preview.bestand) == selection) { "actor_scope_changes_require_review" }
            io.gitlab.maik3531.magnolienotes.journal.AndroidJournal.hole(context).appSnapshot("pre-sync-note")
            documents.personalSyncApplyScopedOnce(records, attachments, appliedKey, selection, peer.device_id, request.long("format").toInt())
        }
        require(appliedKey in documents.bestand.value.personalSync.applied_batches && PersonalSync.livePersonalContent(documents.bestand.value) == selection)
        queue.markPersonalDirectionApplied(peer.device_id, run, true)
        if (queue.actorDeletionIntents(run).isEmpty()) queue.stopActorRun(peer.device_id, run)
        queue.finishPersonalBatch(privatePeer, run, true)
        personalActorBooks[run] = documents.bestand.value
        if (records.any { it.kind == "task" }) Erinnerung.allesNeuStellen(context)
    }

    private fun readPreparedPersonalAttachment(storagePeer: String, run: String, reply: Boolean, aggregate: String, descriptor: JsonObject): Anhang {
        val output = ByteArrayOutputStream(descriptor.long("size").toInt())
        if (!queue.verifyIncomingAttachment(storagePeer, run, reply, aggregate, descriptor.string("sha256"), output))
            throw TelefonProtokollFehler("Ungültiger Attachment-Inhalt.")
        val bytes = output.toByteArray()
        return try { Anhang("", "", descriptor.string("kind"), "data:${descriptor.string("mime")};base64,${Base64.getEncoder().encodeToString(bytes)}") }
            finally { bytes.fill(0) }
    }

    private fun receiveTimeControl(sessionPeer: TelefonPeer, message: JsonObject, channel: TelefonSecureChannel, generation: Long) {
        val body = message["body"] as? JsonObject ?: return
        try { TelefonNachrichten.validate(message) } catch (_: Exception) { return }
        val requestId = body.string("request_id"); val operation = body.string("operation_id")
        val response = synchronized(this) {
            synchronized(Ablage.SCHREIBSPERRE) book@{
                val peer = safePeer()?.takeIf { it.device_id == sessionPeer.device_id && it.static_public == sessionPeer.static_public }
                val session = noteSessions[channel]
                if (peer == null || !sessionTransportAktuell(channel, generation) ||
                    !timeControlsReady(peer, session)) return@book null
                val local = sharedLocalCapabilities()[TimeControlProtokoll.CAPABILITY]
                if (local?.available != true || TimeControlProtokoll.VERSION !in local.versions ||
                    !peer.remote_personal_tasks_sync_available || TimeControlProtokoll.VERSION !in peer.remote_personal_tasks_sync_versions)
                    return@book TimeControlProtokoll.rejected(requestId, operation, "unsupported_feature")
                if (session?.timeReady(peer.personal_time_policy, peer.remote_personal_time_policy) != true ||
                    peer.personal_time_policy?.get("enabled") != JsonPrimitive(true) || peer.remote_personal_time_policy?.get("enabled") != JsonPrimitive(true) ||
                    operation.isNotEmpty() && commonValues(peer)?.get("time_mode") == JsonPrimitive("phone_import"))
                    return@book TimeControlProtokoll.rejected(requestId, operation, "not_granted")
                try {
                    val documents = Ablage.hole(context)
                    check(documents.synchronisationsSchreibbar())
                    val now = System.currentTimeMillis()
                    val epoch = documents.baum.value.syncEpoch
                    if (body.string("action") == "read") {
                        TimeControlProtokoll.report(requestId, documents.bestand.value.zeiterfassung.purgeExpired(), epoch, now)
                    } else {
                        val keyHash = java.security.MessageDigest.getInstance("SHA-256").digest(TelefonKrypto.b64(peer.static_public, 32))
                            .joinToString("") { "%02x".format(it) }
                        val result = documents.steuereZeiterfassung(TimeControlProtokoll.command(body), keyHash, body.string("restore_epoch"), now)
                        // These are the existing Notes timer-runtime hooks, not remote shell actions.
                        val runtime = runCatching {
                            io.gitlab.maik3531.magnolienotes.zeit.ZeitWecker.neuStellen(context)
                            io.gitlab.maik3531.magnolienotes.zeit.ZeitDienst.refresh(context, result.state)
                        }.fold({ "requested" }, { "failed" })
                        val currentState = documents.bestand.value.zeiterfassung
                        TimeControlProtokoll.report(requestId, currentState, epoch, now, result.copy(state = currentState), runtime)
                    }
                } catch (error: Exception) {
                    val code = when {
                        error is java.io.IOException || error is android.database.sqlite.SQLiteException -> "save_failed"
                        error.message == "timer_already_running" -> "already_running"
                        error.message == "timer_not_running" -> "no_running_entry"
                        error is IllegalStateException -> "conflict"
                        else -> "protocol"
                    }
                    TimeControlProtokoll.rejected(requestId, operation, code)
                }
            }
        }
        if (response != null) channel.send(TelefonNachrichten.message(TimeControlProtokoll.REPORT, response, 60000))
    }

    private fun receiveTimeZoneRead(sessionPeer: TelefonPeer, message: JsonObject, channel: TelefonSecureChannel, generation: Long) {
        val messageId = runCatching { message.string("message_id") }.getOrDefault("00000000-0000-0000-0000-000000000000")
        try { TelefonNachrichten.validate(message) } catch (_: Exception) {
            channel.send(TelefonNachrichten.ack(messageId, "rejected", "invalid_schema")); return
        }
        var error = "not_granted"
        try {
            peerEffect(sessionPeer, generation) { current ->
                val session = noteSessions[channel]
                if (session == null || !session.capabilitiesReceived || !session.grantsReceived || !session.ownSettingsReceived || !PhoneTimeZone.allowed(current))
                    throw SecurityException("time_zone_not_granted")
                error = "expired"
                if (System.currentTimeMillis() >= message.long("expires_ms")) throw SecurityException("time_zone_expired")
                val report = PhoneTimeZone.report((message["body"] as JsonObject).string("request_id"))
                error = "not_granted"
                if (noteSessions[channel] !== session || !PhoneTimeZone.allowed(current)) throw SecurityException("time_zone_not_granted")
                channel.send(TelefonNachrichten.message("device_status.report", report, 60_000))
                channel.send(TelefonNachrichten.ack(messageId, "accepted", "none"))
            }
        } catch (_: SecurityException) { channel.send(TelefonNachrichten.ack(messageId, "rejected", error)) }
        catch (_: IllegalStateException) { channel.send(TelefonNachrichten.ack(messageId, "rejected", "not_granted")) }
        catch (_: TelefonProtokollFehler) { channel.send(TelefonNachrichten.ack(messageId, "rejected", "not_granted")) }
    }

    private fun receiveDeveloperRead(sessionPeer: TelefonPeer, message: JsonObject, channel: TelefonSecureChannel, generation: Long) {
        val messageId = runCatching { message.string("message_id") }.getOrDefault("00000000-0000-0000-0000-000000000000")
        try { TelefonNachrichten.validate(message) } catch (_: Exception) {
            channel.send(TelefonNachrichten.ack(messageId, "rejected", "invalid_schema")); return
        }
        var error = "not_granted"
        try {
            peerEffect(sessionPeer, generation) { current ->
                val session = noteSessions[channel]
                if (session == null || !session.capabilitiesReceived || !session.grantsReceived || !session.ownSettingsReceived ||
                    !current.own_device || !current.remote_own_device || !current.device_status_granted ||
                    !current.remote_device_status_granted || !current.remote_device_status_available ||
                    activeTransport?.first != TelefonTransportArt.WIFI || !developerDiagnostics.wlan)
                    throw SecurityException("developer_diagnostics_not_granted")
                error = "expired"
                if (System.currentTimeMillis() >= message.long("expires_ms")) throw SecurityException("developer_diagnostics_expired")
                val requestId = (message["body"] as JsonObject).string("request_id")
                val version = (message["body"] as JsonObject).long("version").toInt()
                val report = JsonObject(developerDiagnostics.bericht(mitAbsturz = version == io.gitlab.maik3531.magnolienotes.Entwicklermodus.ABSTURZ_DIAGNOSE_VERSION) +
                    mapOf("version" to JsonPrimitive(version), "request_id" to JsonPrimitive(requestId)))
                error = "not_granted"
                if (!developerDiagnostics.wlan || noteSessions[channel] !== session || activeTransport?.first != TelefonTransportArt.WIFI)
                    throw SecurityException("developer_diagnostics_not_granted")
                channel.send(TelefonNachrichten.message("device_status.report", report, 60_000))
                channel.send(TelefonNachrichten.ack(messageId, "accepted", "none"))
            }
        } catch (_: SecurityException) {
            channel.send(TelefonNachrichten.ack(messageId, "rejected", error))
        } catch (_: IllegalStateException) {
            channel.send(TelefonNachrichten.ack(messageId, "rejected", "not_granted"))
        }
    }

    private fun receiveContactRead(sessionPeer: TelefonPeer, message: JsonObject, channel: TelefonSecureChannel, generation: Long) {
        val messageId = runCatching { message.string("message_id") }.getOrDefault("00000000-0000-0000-0000-000000000000")
        try { TelefonNachrichten.validate(message) } catch (_: Exception) {
            channel.send(TelefonNachrichten.ack(messageId, "rejected", "invalid_schema")); return
        }
        val reader = contactReadSource
        fun authorized(current: TelefonPeer, expected: PersonalNoteSession? = null): PersonalNoteSession {
            val session = noteSessions[channel]
            if (session == null || expected != null && session !== expected || !session.capabilitiesReceived ||
                !session.grantsReceived || !session.ownSettingsReceived || !ContactRead.allowed(current, reader.permission(), (message["body"] as JsonObject).long("version").toInt()) ||
                System.currentTimeMillis() >= message.long("expires_ms")) throw SecurityException("contacts_not_granted")
            return session
        }
        try {
            val session = peerEffect(sessionPeer, generation) { authorized(it) }
            val response = reader.read(message["body"] as JsonObject)
            peerEffect(sessionPeer, generation) { current ->
                authorized(current, session)
                val receipt = queue.receive(current.device_id, message)
                if (receipt.first in setOf("accepted", "duplicate"))
                    channel.send(TelefonNachrichten.message("device_status.report", response, 60_000))
                channel.send(TelefonNachrichten.ack(messageId, receipt.first, receipt.second))
            }
        } catch (error: Exception) {
            channel.send(TelefonNachrichten.ack(messageId, "rejected", if (error is SecurityException || !reader.permission()) "not_granted" else "temporary_failure"))
        }
    }

    private fun receiveContactGroupTitleWrite(sessionPeer: TelefonPeer, message: JsonObject, channel: TelefonSecureChannel, generation: Long) {
        val messageId = runCatching { message.string("message_id") }.getOrDefault("00000000-0000-0000-0000-000000000000")
        try { TelefonNachrichten.validate(message) } catch (_: Exception) {
            channel.send(TelefonNachrichten.ack(messageId, "rejected", "invalid_schema")); return
        }
        try {
            peerEffect(sessionPeer, generation) { current ->
                val session = noteSessions[channel]
                fun authorized() {
                    if (!contactGroupTitleWritesEnabled || session == null || noteSessions[channel] !== session ||
                        !session.capabilitiesReceived || !session.grantsReceived || !session.ownSettingsReceived ||
                        activeTransport?.first != TelefonTransportArt.WIFI ||
                        !ContactGroupTitleWrite.allowed(current, contactGroupTitleWriter.permission()) ||
                        System.currentTimeMillis() >= message.long("expires_ms")) throw SecurityException("contact_group_title_not_granted")
                }
                authorized()
                val report = contactGroupTitleWriter.execute(message["body"] as JsonObject, channel)
                authorized()
                channel.send(TelefonNachrichten.message("device_status.report", report, 60_000))
                channel.send(TelefonNachrichten.ack(messageId, "accepted", "none"))
            }
        } catch (error: Exception) {
            channel.send(TelefonNachrichten.ack(messageId, "rejected", if (error is SecurityException || !contactGroupTitleWriter.permission()) "not_granted" else "temporary_failure"))
        }
    }

    private fun receiveContactValueWrite(sessionPeer: TelefonPeer, message: JsonObject, channel: TelefonSecureChannel, generation: Long) {
        val messageId = runCatching { message.string("message_id") }.getOrDefault("00000000-0000-0000-0000-000000000000")
        try { TelefonNachrichten.validate(message) } catch (_: Exception) {
            channel.send(TelefonNachrichten.ack(messageId, "rejected", "invalid_schema")); return
        }
        try {
            peerEffect(sessionPeer, generation) { current ->
                val session = noteSessions[channel]
                fun authorized() {
                    if (!contactValueWritesEnabled || session == null || noteSessions[channel] !== session ||
                        !session.capabilitiesReceived || !session.grantsReceived || !session.ownSettingsReceived ||
                        activeTransport?.first != TelefonTransportArt.WIFI ||
                        !ContactValueWrite.allowed(current, contactValueWriter.permission()) ||
                        System.currentTimeMillis() >= message.long("expires_ms")) throw SecurityException("contact_values_not_granted")
                }
                authorized()
                val report = contactValueWriter.execute(message["body"] as JsonObject, channel)
                authorized()
                channel.send(TelefonNachrichten.message("device_status.report", report, 60_000))
                channel.send(TelefonNachrichten.ack(messageId, "accepted", "none"))
            }
        } catch (error: Exception) {
            channel.send(TelefonNachrichten.ack(messageId, "rejected", if (error is SecurityException || !contactValueWriter.permission()) "not_granted" else "temporary_failure"))
        }
    }

    private fun receiveContactGroupWrite(sessionPeer: TelefonPeer, message: JsonObject, channel: TelefonSecureChannel, generation: Long) {
        val probe = (message["body"] as? JsonObject)?.get("version") == JsonPrimitive(ContactGroupProbe.VERSION)
        val messageId = runCatching { message.string("message_id") }.getOrDefault("00000000-0000-0000-0000-000000000000")
        try { TelefonNachrichten.validate(message) } catch (_: Exception) {
            channel.send(TelefonNachrichten.ack(messageId, "rejected", "invalid_schema")); return
        }
        try {
            peerEffect(sessionPeer, generation) { current ->
                val session = noteSessions[channel]
                fun authorized() {
                    if (session == null || noteSessions[channel] !== session || !session.capabilitiesReceived ||
                        !session.grantsReceived || !session.ownSettingsReceived ||
                        !ContactGroupWrite.allowed(current, contactGroupWriter.permission()) ||
                        probe && (activeTransport?.first != TelefonTransportArt.WIFI || !developerDiagnostics.wlan) ||
                        System.currentTimeMillis() >= message.long("expires_ms")) throw SecurityException("contact_groups_not_granted")
                }
                authorized()
                val report = if (probe) contactGroupWriter.diagnose(message["body"] as JsonObject)
                    else contactGroupWriter.execute(message["body"] as JsonObject, channel)
                authorized()
                channel.send(TelefonNachrichten.message("device_status.report", report, 60_000))
                channel.send(TelefonNachrichten.ack(messageId, "accepted", "none"))
            }
        } catch (error: Exception) {
            channel.send(TelefonNachrichten.ack(messageId, "rejected", if (error is SecurityException || !contactGroupWriter.permission()) "not_granted" else "temporary_failure"))
        }
    }

    @Synchronized private fun receiveMessage(sessionPeer: TelefonPeer, message: JsonObject, send: (JsonObject) -> Unit) =
        receiveMessage(sessionPeer, message, send, null)

    @Synchronized private fun receiveMessage(sessionPeer: TelefonPeer, message: JsonObject, send: (JsonObject) -> Unit,
                                              noteSession: PersonalNoteSession?) =
        receiveMessageBound(sessionPeer, message, send, noteSession, null)

    @Synchronized private fun receiveMessageBound(sessionPeer: TelefonPeer, message: JsonObject, send: (JsonObject) -> Unit,
                                                  noteSession: PersonalNoteSession?, scopedReference: JsonObject?,
                                                  reportWrites: MutableMap<JsonObject, (() -> Unit) -> Unit>? = null) {
        if (PersonalSyncActor.isReservedMessage(message)) return
        if (unwrappedActorRun(sessionPeer, message)) return
        val peer = safePeer()?.takeIf { it.device_id == sessionPeer.device_id && it.static_public == sessionPeer.static_public }
            ?: throw TelefonProtokollFehler("Unbekannte Gegenstelle.")
        val kind = runCatching { message.string("kind") }.getOrDefault("")
        if (kind == PersonalSyncProtokoll.CONNECTION_DATA_KIND) {
            val id = message.string("message_id").also(TelefonNachrichten::uuid4)
            val now = System.currentTimeMillis()
            val error = try {
                TelefonNachrichten.validateHeader(message, now)
                val envelope = message.getValue("body").jsonObject
                PersonalSyncProtokoll.validateConnectionData(envelope)
                val expires = message.long("expires_ms")
                val ttl = if (envelope.string("kind") == "personal_sync.request") 3_600_000L else 86_400_000L
                when {
                    expires <= now -> "expired"
                    message.long("created_ms") > now || expires - message.long("created_ms") > ttl -> "invalid_schema"
                    envelope.string("kind") == "personal_sync.batch" && noteSession != null && reportWrites != null -> {
                        send(receiveConnectionContentBatch(peer, noteSession, message, reportWrites))
                        return
                    }
                    envelope.string("kind") == "personal_sync.attachment_chunk" && noteSession != null && reportWrites != null -> {
                        send(receiveInitialConnectionOriginalChunk(peer, noteSession, message, reportWrites))
                        return
                    }
                    envelope.string("kind") == "personal_sync.report" && noteSession != null && reportWrites != null -> {
                        send(receiveConnectionContentReport(peer, noteSession, message, reportWrites))
                        return
                    }
                    envelope.string("kind") in setOf("personal_sync.attachment_request", "personal_sync.attachment_result") &&
                        noteSession != null && reportWrites != null -> {
                        send(receiveOutgoingConnectionOriginalControl(peer, noteSession, message, reportWrites))
                        return
                    }
                    envelope.string("kind") == "personal_sync.request" && noteSession != null && reportWrites != null -> {
                        val authority = fullConnectionRequestAuthority(peer, noteSession, message)
                        val binding = sharedBinding(peer)
                        val hash = PersonalSync.hash(message)
                        val requireCurrent: () -> Unit = {
                            check(fullConnectionRequestAuthority(peer, noteSession, message) == authority)
                        }
                        val status = empfangSchreiben {
                            val previous = noteSession.receivedConnectionRequestHash
                            check(previous == null || previous == hash)
                            queue.stageConnectionContentRequest(binding, sharedPreferences, message, authority,
                                requireCurrent = requireCurrent).also {
                                noteSession.receivedConnectionRequestHash = hash
                                noteSession.incomingContentRunId = envelope.getValue("body").jsonObject.string("run_id")
                            }
                        }
                        val ack = TelefonNachrichten.ack(id, status, "none")
                        reportWrites[ack] = { write ->
                            empfangSchreiben { requireCurrent() }
                            write()
                            try {
                                empfangSchreiben {
                                    queue.stageConnectionContentRequest(binding, sharedPreferences, message, authority,
                                        acknowledged = true, requireCurrent = requireCurrent)
                                }
                            } catch (_: android.database.sqlite.SQLiteException) {
                                // The exact request can recover the ACK witness on this pipe.
                            }
                        }
                        send(ack)
                        return
                    }
                    else -> "not_granted"
                }
            } catch (_: TelefonProtokollFehler) { "invalid_schema" }
            catch (_: NoSuchElementException) { "invalid_schema" }
            catch (_: android.database.sqlite.SQLiteException) { "temporary_failure" }
            catch (_: IllegalStateException) { "not_granted" }
            send(TelefonNachrichten.ack(id, "rejected", error))
            return
        }
        if (kind == PhoneContentScope.DATA_KIND) {
            var reportAck: Pair<JsonObject, (() -> Unit) -> Unit>? = null
            try {
                TelefonNachrichten.validate(message)
                check(message.long("expires_ms") > System.currentTimeMillis() && contentScopeControlsAuthorized(peer, noteSession))
                val settings = sharedPreferences.read(sharedBinding(peer))
                    ?: throw java.io.IOException("Shared preferences are pending")
                check(SharedSyncSettings.effective(settings)["content_mode"] == JsonPrimitive("phone_scope"))
                if (!contentScopeControlsReady(peer, noteSession)) throw java.io.IOException("Shared preference agreement is pending")
                val wrapped = message["body"] as JsonObject
                val (inner, connectionReceipt) = empfangSchreiben {
                    queueContentScope(peer, noteSession)
                    val manifest = requireNotNull(noteSession?.localContentScope)
                    val (innerKind, body) = PhoneContentScope.unwrap(wrapped, manifest)
                    val decoded = JsonObject(message + mapOf("kind" to JsonPrimitive(innerKind), "body" to body))
                    val duplicate = queue.duplicateResult(peer.device_id, message.string("message_id"))
                    if (duplicate != null)
                        require(queue.receivedMatches(peer.device_id, decoded))
                    val reference = wrapped.getValue("scope") as JsonObject
                    if (innerKind == "personal_sync.request") {
                        if (body.string("trigger") == "auto_wifi" && activeTransport?.first != TelefonTransportArt.WIFI)
                            throw TelefonProtokollFehler("Auto-Sync-Request außerhalb des WLANs.")
                        val authority = if (body.string("trigger") == PersonalAutoSync.CONNECTION) {
                            check(peer.device_id < sharedActor) { "The peer is not the elected connection initiator." }
                            connectionRequestAuthority(peer, noteSession, body)
                        } else null
                        if (authority != null) {
                            val session = checkNotNull(noteSession)
                            val requestHash = PersonalSync.hash(message)
                            val previousHash = session.receivedConnectionRequestHash
                            check(previousHash == null || previousHash == requestHash) {
                                "This reader already admitted an automatic request."
                            }
                            val receipt = queue.receiveScopedConnectionRequest(sharedBinding(peer), sharedPreferences, decoded,
                                reference, authority) {
                                check(connectionRequestAuthority(peer, noteSession, body) == authority &&
                                    noteDirectionAllowed(peer, false, innerKind, body, noteSession))
                            }
                            session.receivedConnectionRequestHash = requestHash
                            return@empfangSchreiben decoded to receipt
                        }
                        queue.rememberScopedRun(sharedBinding(peer), sharedPreferences, body, reference, message.long("expires_ms"))
                    } else {
                        val runId = body.string("run_id")
                        check(queue.scopedRunReference(sharedBinding(peer), sharedPreferences, runId) == reference)
                        val connectionBound = queue.personalRunPolicy(peer.device_id, runId) == "connection_only"
                        if (connectionBound && innerKind == "personal_sync.report") {
                            checkNotNull(reportWrites) { "Connection report requires its native writer" }
                            val request = checkNotNull(queue.personalRun(peer.device_id, runId))
                            val authority = requireConnectionRunAuthority(peer, noteSession, request)
                            val requireCurrent: () -> Unit = {
                                pruefeEmpfang()
                                requireConnectionRunAuthority(peer, noteSession, request)
                                connectionScopedFrame(peer, noteSession, decoded, outgoing = false)
                            }
                            val binding = sharedBinding(peer)
                            val receipt = queue.receiveConnectionReport(binding, sharedPreferences, decoded, authority, requireCurrent)
                            reportAck = TelefonNachrichten.ack(message.string("message_id"), receipt.first, receipt.second) to { write ->
                                empfangSchreiben { requireCurrent() }
                                write()
                                empfangSchreiben {
                                    if (queue.confirmConnectionReportSent(binding, sharedPreferences, decoded, authority, requireCurrent)) {
                                        storage.setPersonalSyncReport(context.getString(io.gitlab.maik3531.magnolienotes.R.string.personal_sync_vollstaendig))
                                        refreshModules()
                                    }
                                }
                            }
                            return@empfangSchreiben decoded to receipt
                        }
                        if (connectionBound && innerKind in setOf("personal_sync.attachment_request", "personal_sync.attachment_result")) {
                            val request = checkNotNull(queue.personalRun(peer.device_id, runId))
                            val authority = requireConnectionRunAuthority(peer, noteSession, request)
                            connectionScopedFrame(peer, noteSession, decoded, outgoing = false)
                            if (duplicate != null) return@empfangSchreiben decoded to duplicate
                            val binding = sharedBinding(peer)
                            val requireCurrent: () -> Unit = {
                                requireConnectionRunAuthority(peer, noteSession, request)
                            }
                            if (innerKind == "personal_sync.attachment_request")
                                queue.receiveConnectionOutgoingWindow(binding, sharedPreferences, decoded, authority, requireCurrent)
                            else queue.receiveConnectionAttachmentResult(binding, sharedPreferences, decoded, authority, requireCurrent)
                            return@empfangSchreiben decoded to ("accepted" to "none")
                        }
                        if (connectionBound && innerKind == "personal_sync.attachment_chunk") {
                            val request = checkNotNull(queue.personalRun(peer.device_id, runId))
                            val authority = requireConnectionRunAuthority(peer, noteSession, request)
                            connectionScopedFrame(peer, noteSession, decoded, outgoing = false)
                            var saveAfterStaging: List<JsonObject>? = null
                            if (duplicate == null) {
                                queue.stageConnectionAttachmentChunk(sharedBinding(peer), sharedPreferences, decoded, authority,
                                    requireCurrent = { requireConnectionRunAuthority(peer, noteSession, request) },
                                    advanceWindow = {
                                        val staged = queue.readyPersonalBatches(peer.device_id, runId).single().second
                                        val descriptors = personalAttachmentDescriptors(staged.flatMap {
                                            PersonalSyncProtokoll.validateBatchForRequest(request, it.getValue("body") as JsonObject)
                                        })
                                        queueConnectionAttachmentWindow(peer, noteSession, request, staged, descriptors)
                                        saveAfterStaging = staged
                                    })
                            } else if (duplicate.first == "duplicate" && (if (body["reply"] == JsonPrimitive(true))
                                    !queue.personalDirectionApplied(peer.device_id, runId, true)
                                else !queue.personalRunMarked(peer.device_id, runId, "responded"))) {
                                saveAfterStaging = queue.readyPersonalBatches(peer.device_id, runId).singleOrNull()?.second
                            }
                            // Never mutate the book while the original-byte transaction can still roll back.
                            saveAfterStaging?.let { completePersonalBatch(peer, it, noteSession); refreshModules() }
                            return@empfangSchreiben decoded to (duplicate ?: ("accepted" to "none"))
                        }
                        if (connectionBound && innerKind == "personal_sync.batch") {
                            if (!connectionBatchAllowed(peer, noteSession, body))
                                return@empfangSchreiben decoded to ("rejected" to "not_granted")
                            if (duplicate != null && duplicate.first != "duplicate") return@empfangSchreiben decoded to duplicate
                            val reply = body["reply"] == JsonPrimitive(true)
                            if (if (reply) queue.personalDirectionApplied(peer.device_id, runId, true)
                                else queue.personalRunMarked(peer.device_id, runId, "responded"))
                                return@empfangSchreiben decoded to (duplicate ?: ("rejected" to "not_granted"))
                            // A staged receipt can outlive a failed file write. Retransmission of
                            // this exact frame on its own reader retries the idempotent save.
                            val staged = sharedPreferences.withWriteTransaction(sharedBinding(peer)) {
                                queue.stagePersonalBatch(peer.device_id, decoded).also { pruefeEmpfang() }
                            }
                            if (staged != null) {
                                completePersonalBatch(peer, staged, noteSession)
                                refreshModules()
                            }
                            pruefeEmpfang()
                            return@empfangSchreiben decoded to (duplicate ?: ("accepted" to "none"))
                        }
                        if (connectionBound) return@empfangSchreiben decoded to ("rejected" to "not_granted")
                    }
                    decoded to null
                }
                if (connectionReceipt != null) {
                    if (reportAck == null)
                        send(TelefonNachrichten.ack(message.string("message_id"), connectionReceipt.first, connectionReceipt.second))
                } else {
                    receiveMessageBound(peer, inner, send, noteSession, wrapped["scope"] as JsonObject)
                }
            } catch (error: Exception) {
                reportAck = null
                send(TelefonNachrichten.ack(message.string("message_id"), "rejected", when (error) {
                    is java.io.IOException, is android.database.sqlite.SQLiteException -> "temporary_failure"
                    is IllegalArgumentException, is TelefonProtokollFehler -> "invalid_schema"
                    else -> "not_granted"
                }))
            }
            reportAck?.let { (ack, write) ->
                checkNotNull(reportWrites)[ack] = write
                send(ack)
            }
            return
        }
        if (kind == SharedSyncSettings.START_KIND) {
            val result = runCatching {
                TelefonNachrichten.validate(message)
                check(sharedControlsReady(peer, noteSession))
                val current = sharedPreferences.read(sharedBinding(peer)) ?: throw java.io.IOException("Shared preferences are pending")
                if (noteSession?.sharedSent != current || noteSession.sharedReceived != current)
                    throw java.io.IOException("Shared preference agreement is pending")
                check(message.long("expires_ms") > System.currentTimeMillis())
                queue.duplicateResult(peer.device_id, message.string("message_id"))?.let {
                    require(queue.receivedMatches(peer.device_id, message)); return@runCatching it
                }
                val time = requestTimeSync("manual"); val custom = requestCustom("manual")
                val content = peer.personal_notes_sync_granted && peer.remote_personal_notes_sync_granted &&
                    peer.personal_tasks_sync_granted && peer.remote_personal_tasks_sync_granted
                check(content || time || custom)
                if (content) enqueuePersonalSync(peer, "manual")
                queue.receive(peer.device_id, message)
            }.getOrElse { "rejected" to when (it) {
                is java.io.IOException, is android.database.sqlite.SQLiteException -> "temporary_failure"
                is IllegalArgumentException, is TelefonProtokollFehler -> "invalid_schema"
                else -> "not_granted"
            } }
            send(TelefonNachrichten.ack(message.string("message_id"), result.first, result.second)); return
        }
        if (kind == SharedSyncSettings.KIND) {
            val result = runCatching {
                TelefonNachrichten.validate(message)
                check(sharedControlsReady(peer, noteSession))
                val body = message["body"] as JsonObject
                if (queue.duplicateResult(peer.device_id, message.string("message_id")) != null)
                    require(queue.receivedMatches(peer.device_id, message))
                empfangSchreiben {
                    val binding = sharedBinding(peer)
                    if (sharedPreferences.read(binding) == null)
                        sharedPreferences.initialize(binding, initialCommonPreferences(peer))
                    sharedPreferences.merge(binding, body)
                    applyCommonPreferences()
                    queue.removeKind(peer.device_id, SharedSyncSettings.KIND)
                    noteSession!!.sharedReceived = body
                    queue.receive(peer.device_id, message)
                }
            }.getOrElse { "rejected" to when (it) {
                is java.io.IOException, is android.database.sqlite.SQLiteException -> "temporary_failure"
                is IllegalArgumentException, is TelefonProtokollFehler -> "invalid_schema"
                else -> "not_granted"
            } }
            send(TelefonNachrichten.ack(message.string("message_id"), result.first, result.second))
            refreshModules(); return
        }
        if (kind in TimeSyncProtokoll.KINDS) {
            val result = runCatching {
                TelefonNachrichten.validate(message)
                check(timeControlsReady(peer, noteSession))
                val body = message["body"] as JsonObject
                TimeSyncProtokoll.validate(kind, body, fromOrganizer = true)
                val previous = queue.duplicateResult(peer.device_id, message.string("message_id"))
                if (previous != null) check(queue.receivedMatches(peer.device_id, message))
                if (kind == TimeSyncProtokoll.SETTINGS) {
                    val remote = TimeSyncProtokoll.acceptSettings(peer.remote_personal_time_policy, body)
                    saveTimePolicy(peer, peer.personal_time_policy, remote)
                    noteSession!!.timeReceived = body
                } else {
                    check(timeTransmissionAllowed(peer, body, noteSession, outgoing = false))
                    if (previous != null) return@runCatching previous
                    if (kind == TimeSyncProtokoll.REQUEST) check(queueTimeSnapshot(peer, body.string("trigger")))
                    else {
                        val records = TimeSyncProtokoll.decodeRecords(body, fromOrganizer = true)
                        check(records.isEmpty() || commonValues(peer)?.get("time_mode") != JsonPrimitive("phone_import"))
                        val calendar = (body["calendar"] as? JsonObject)?.let(TimeSyncProtokoll::decodeCalendar)
                        val updated = Ablage.hole(context).aendereZeiterfassung { state ->
                            pruefeEmpfang()
                            val merged = io.gitlab.maik3531.magnolienotes.daten.ZeiterfassungAbgleich.merge(
                                state, records, fromOrganizer = true).state
                            if (calendar == null) merged else merged.copy(calendar = calendar)
                        }
                        runCatching {
                            io.gitlab.maik3531.magnolienotes.zeit.ZeitWecker.neuStellen(context)
                            io.gitlab.maik3531.magnolienotes.zeit.ZeitDienst.refresh(context, updated)
                        }.onFailure { _state.value = _state.value.copy(error = it.message.orEmpty()) }
                    }
                }
                // Ablage's encrypted atomic write must return before accepting the receipt.
                queue.receive(peer.device_id, message)
            }.getOrElse { "rejected" to when (it) {
                is java.io.IOException, is android.database.sqlite.SQLiteException -> "temporary_failure"
                is IllegalArgumentException, is TelefonProtokollFehler -> "invalid_schema"
                else -> "not_granted"
            } }
            send(TelefonNachrichten.ack(message.string("message_id"), result.first, result.second))
            refreshModules(); return
        }
        if (kind == PersonalDesktopFeatures.KIND) {
            var featuresChanged = false
            val result = runCatching {
                TelefonNachrichten.validate(message)
                require(noteSession?.capabilitiesReceived == true && peer.own_device && peer.remote_own_device &&
                    peer.remote_personal_tasks_sync_available && PersonalDesktopFeatures.VERSION in peer.remote_personal_tasks_sync_versions &&
                    PersonalDesktopFeatures.VERSION in TelefonCapabilities.phase1().getValue("personal_tasks_sync").versions)
                if (queue.duplicateResult(peer.device_id, message.string("message_id")) != null)
                    check(queue.receivedMatches(peer.device_id, message))
                val body = PersonalDesktopFeatures.accept(peer.remote_desktop_features, message["body"] as JsonObject)
                storage.savePeer(peer.copy(remote_desktop_features = body))
                featuresChanged = peer.remote_desktop_features != body
                queue.receive(peer.device_id, message)
            }.getOrElse { "rejected" to if (it is java.io.IOException || it is android.database.sqlite.SQLiteException)
                "temporary_failure" else "invalid_schema" }
            refreshModules()
            if (featuresChanged) Erinnerung.customNeuStellen(context)
            send(TelefonNachrichten.ack(message.string("message_id"), result.first, result.second)); return
        }
        if (kind == PersonalNoteMode.KIND) {
            val result = runCatching {
                TelefonNachrichten.validate(message)
                require(noteModeSupported(peer) && noteSession != null)
                val body = message["body"] as JsonObject
                queue.duplicateResult(peer.device_id, message.string("message_id"))?.let { duplicate ->
                    check(queue.receivedMatches(peer.device_id, message))
                    if (PersonalNoteMode.samePolicy(peer.remote_personal_note_policy, body)) {
                        noteSession.received = body
                        queueNoteSettings(peer, session = noteSession)
                    }
                    return@runCatching duplicate
                }
                val before = PersonalNoteMode.importing(peer.personal_note_policy, peer.remote_personal_note_policy)
                val updated = peer.copy(remote_personal_note_policy = PersonalNoteMode.accept(peer.remote_personal_note_policy, body))
                storage.savePeer(updated)
                noteSession.received = body
                if (before != PersonalNoteMode.importing(updated.personal_note_policy, updated.remote_personal_note_policy)) {
                    queue.purgePersonalModules(peer.device_id, setOf("notes"))
                    Ablage.hole(context).personalSyncRevokeModules(setOf("notes"), peer.device_id)
                }
                queueNoteSettings(updated, session = noteSession)
                queue.receive(peer.device_id, message)
            }.getOrElse { "rejected" to when (it) {
                is java.io.IOException, is android.database.sqlite.SQLiteException -> "temporary_failure"
                is TelefonProtokollFehler -> "invalid_schema"
                else -> "not_granted"
            } }
            send(TelefonNachrichten.ack(message.string("message_id"), result.first, result.second))
            refreshModules(); return
        }
        if (kind in setOf("personal_sync.custom_settings", "personal_sync.custom_batch")) {
            val result = runCatching {
                TelefonNachrichten.validate(message)
                if (queue.duplicateResult(peer.device_id, message.string("message_id")) != null &&
                    !queue.receivedMatches(peer.device_id, message)) throw TelefonProtokollFehler("Conflicting custom message identity.")
                check(customSupported(peer))
                val body = message["body"] as JsonObject
                if (body["trigger"]?.jsonPrimitive?.content == "auto_wifi") check(activeTransport?.first == TelefonTransportArt.WIFI)
                refreshCustomAuthorization()
                val ablage = Ablage.hole(context)
                val changed = kind == "personal_sync.custom_settings" && ablage.bestand.value.personalCustom.remote != body
                ablage.personalCustomChange { state ->
                    pruefeEmpfang()
                    if (kind == "personal_sync.custom_settings") state.copy(remote = PersonalSyncProtokoll.acceptCustomSettings(state.remote, body))
                    else PersonalCustom.apply(state, body)
                }
                if (changed) queue.removeKind(peer.device_id, "personal_sync.custom_request")
                Erinnerung.customNeuStellen(context)
                queue.receive(peer.device_id, message)
            }.getOrElse { "rejected" to when (it) {
                is java.io.IOException, is android.database.sqlite.SQLiteException -> "temporary_failure"
                is TelefonProtokollFehler -> "invalid_schema"
                else -> "not_granted"
            } }
            send(TelefonNachrichten.ack(message.string("message_id"), result.first, result.second))
            refreshModules()
            return
        }
        if (kind !in setOf("device_status.request", "dial_request.command", "answer_call.command", "end_call.command",
                "capabilities.update", "grants.update", "personal_sync.settings", "personal_sync.request",
                "personal_sync.batch", "personal_sync.report", "personal_sync.attachment_request",
                "personal_sync.attachment_chunk", "personal_sync.attachment_result",
                "personal_sync.deletion_proposals", "personal_sync.deletion_decision")) {
            val result = runCatching { queue.terminal(peer.device_id, message, "unsupported") }.getOrElse {
                "rejected" to "invalid_schema"
            }
            send(TelefonNachrichten.ack(message.string("message_id"), result.first, result.second)); return
        }
        if (kind.startsWith("personal_sync.")) {
            val current = peer
            if (kind != "personal_sync.settings") {
                val body = message["body"] as? JsonObject
                    ?: throw TelefonProtokollFehler("Personal-Sync-Inhalt fehlt.")
                PersonalSyncProtokoll.validate(kind, body)
                val hasScope = queue.containsScopedRun(peer.device_id, body.string("run_id"))
                if (hasScope && scopedReference == null || !hasScope && scopedReference != null ||
                    scopedReference == null && usesScopedContent(current) && !singleItemRun(current, kind, body)) {
                    send(TelefonNachrichten.ack(message.string("message_id"), "rejected", "not_granted")); return
                }
                if (hasScope) check(queue.scopedRunReference(sharedBinding(current), sharedPreferences, body.string("run_id")) == scopedReference)
                if (!noteDirectionAllowed(current, false, kind, body, noteSession)) {
                    send(TelefonNachrichten.ack(message.string("message_id"), "rejected", "not_granted")); return
                }
                if (PersonalNoteMode.usesNotes(kind, body, if (kind == "personal_sync.deletion_decision") noteDecisionKinds(current, body, false) else null) &&
                    !hasScope && !noteModeReady(current, noteSession)) {
                    send(TelefonNachrichten.ack(message.string("message_id"), "rejected", "temporary_failure")); return
                }
                val runId = body.string("run_id")
                val advertised = if (kind == "personal_sync.request") PersonalAutoSync.policy(body.string("trigger")) else null
                val durable = queue.personalRunPolicy(peer.device_id, runId)
                if (durable != null && advertised != null && durable != advertised)
                    throw TelefonProtokollFehler("Widersprüchliche Personal-Sync-Policy.")
                val policy = durable ?: advertised ?: throw TelefonProtokollFehler("Personal-Sync-Request fehlt.")
                if (policy == "connection_only") {
                    send(TelefonNachrichten.ack(message.string("message_id"), "rejected", "not_granted")); return
                }
                if (policy == "wifi_only" && activeTransport?.first != TelefonTransportArt.WIFI)
                    throw TelefonProtokollFehler("WLAN-gebundener Lauf über Bluetooth.")
            }
            queue.duplicateResult(peer.device_id, message.string("message_id"))?.let { duplicate ->
                val duplicateBody = message["body"] as? JsonObject
                val stillAllowed = runCatching {
                    TelefonNachrichten.validate(message)
                    duplicateBody != null && personalSyncTransmissionAllowed(current, kind, duplicateBody)
                }.getOrDefault(false)
                if (!stillAllowed) {
                    send(TelefonNachrichten.ack(message.string("message_id"), "rejected", "not_granted")); return
                }
                if (kind == "personal_sync.settings" && duplicate.first in setOf("accepted", "duplicate") &&
                    queue.receivedMatches(peer.device_id, message))
                    noteSession?.observeActorOwnDecision(true)
                if (kind == "personal_sync.attachment_result" && duplicateBody!!.string("state") == "complete") {
                    val runId = duplicateBody.string("run_id")
                    queue.completeOutgoingAttachment(peer.device_id, runId,
                        (duplicateBody["reply"] as JsonPrimitive).content.toBooleanStrict(),
                        duplicateBody.string("records_hash"), duplicateBody.string("sha256"))
                    queue.releasePersonalReport(peer.device_id, runId,
                        queue.personalRunPolicy(peer.device_id, runId)
                            ?: throw TelefonProtokollFehler("Personal-Sync-Policy fehlt."))
                }
                send(TelefonNachrichten.ack(message.string("message_id"), duplicate.first, duplicate.second)); return
            }
            val result = runCatching {
                TelefonNachrichten.validate(message)
                val body = message["body"] as JsonObject
                val personalFormat = (body["format"] as? JsonPrimitive)?.content?.toIntOrNull()
                val requestedModules = if (kind == "personal_sync.request")
                    (body["modules"] as? JsonArray).orEmpty().map { (it as JsonPrimitive).content }
                else (body["run_id"] as? JsonPrimitive)?.content?.let { runId ->
                    queue.personalRun(peer.device_id, runId)?.get("modules") as? JsonArray
                }.orEmpty().map { (it as JsonPrimitive).content }
                if (personalFormat != null && personalFormat >= 2 &&
                    negotiatedPersonalFormat(current, requestedModules.ifEmpty { listOf("notes", "tasks") }) < personalFormat)
                    throw TelefonProtokollFehler("Personal-Sync-Format wurde nicht ausgehandelt.")
                if (kind == "personal_sync.settings") {
                    // Keep the fresh control-frame requirement; legacy own flags are
                    // no longer a second confirmation after authenticated pairing.
                    storage.savePeer(current.copy(remote_own_device = true))
                    return@runCatching queue.receive(peer.device_id, message)
                }
                if (!personalSyncTransmissionAllowed(current, kind, body))
                    return@runCatching queue.terminal(peer.device_id, message, "not_granted")
                if (kind == "personal_sync.request") {
                    if (body.string("trigger") == "auto_wifi" && activeTransport?.first != TelefonTransportArt.WIFI)
                        throw TelefonProtokollFehler("Auto-Sync-Request außerhalb des WLANs.")
                    queue.rememberPersonalRun(peer.device_id, body, message.long("expires_ms"))
                    val accepted = queue.receive(peer.device_id, message)
                    send(TelefonNachrichten.ack(message.string("message_id"), accepted.first, accepted.second))
                    return
                }
                if (kind == "personal_sync.batch") {
                    val request = queue.personalRun(peer.device_id, body.string("run_id"))
                        ?: throw TelefonProtokollFehler("Personal-Sync-Request fehlt.")
                    PersonalSyncProtokoll.validateBatchForRequest(request, body)
                    if (request.string("trigger") == "auto_wifi" && activeTransport?.first != TelefonTransportArt.WIFI)
                        throw TelefonProtokollFehler("Auto-Sync-Batch außerhalb des WLANs.")
                    val staged = queue.stagePersonalBatch(peer.device_id, message)
                    send(TelefonNachrichten.ack(message.string("message_id"), "accepted", "none"))
                    if (staged == null) return
                    completePersonalBatch(current, staged, noteSession)
                    refreshModules(); return
                }
                if (kind == "personal_sync.attachment_request") {
                    val runId = body.string("run_id")
                    val request = queue.personalRun(peer.device_id, runId)
                        ?: throw TelefonProtokollFehler("Personal-Sync-Request fehlt.")
                    if (request.string("trigger") == "auto_wifi" && activeTransport?.first != TelefonTransportArt.WIFI)
                        throw TelefonProtokollFehler("Auto-Sync-Anhänge außerhalb des WLANs.")
                    val accepted = queue.receive(peer.device_id, message)
                    queueRequestedPersonalAttachments(peer.device_id, body)
                    return@runCatching accepted
                }
                if (kind == "personal_sync.attachment_chunk") {
                    val runId = body.string("run_id")
                    val policy = queue.personalRunPolicy(peer.device_id, runId)
                        ?: throw TelefonProtokollFehler("Personal-Sync-Request fehlt.")
                    if (policy == "wifi_only" && activeTransport?.first != TelefonTransportArt.WIFI)
                        throw TelefonProtokollFehler("Auto-Sync-Anhänge außerhalb des WLANs.")
                    val reply = (body["reply"] as JsonPrimitive).content.toBooleanStrict()
                    val hash = body.string("sha256"); val aggregate = body.string("records_hash")
                    val descriptor = queue.readyPersonalBatches().asSequence().filter { it.first == peer.device_id }
                        .flatMap { it.second.asSequence() }.map { it["body"] as JsonObject }
                        .filter { it.string("run_id") == runId && (it["reply"] as JsonPrimitive).content.toBooleanStrict() == reply &&
                            it.string("records_hash") == aggregate }
                        .flatMap { PersonalSyncProtokoll.decodeBatch(it).asSequence() }
                        .filter { it.kind == "note" }.flatMap { (it.value["attachments"] as JsonArray).asSequence() }
                        .map { it as JsonObject }.firstOrNull { (it["sha256"] as JsonPrimitive).content == hash }
                        ?: throw TelefonProtokollFehler("Attachment ist nicht im Manifest.")
                    val raw = Base64.getDecoder().decode(body.string("data"))
                    queue.stageIncomingAttachmentChunk(peer.device_id, runId, reply, aggregate, hash,
                        (descriptor["size"] as JsonPrimitive).content.toInt(), (descriptor["mime"] as JsonPrimitive).content,
                        body.long("index").toInt(), raw, policy, message.long("expires_ms")); raw.fill(0)
                    val accepted = queue.receive(peer.device_id, message)
                    send(TelefonNachrichten.ack(message.string("message_id"), accepted.first, accepted.second))
                    queue.readyPersonalBatches().firstOrNull { it.first == peer.device_id &&
                        (it.second.last()["body"] as JsonObject).string("run_id") == runId }?.let {
                        runCatching { completePersonalBatch(current, it.second, noteSession) }.onFailure {
                            queue.queue(peer.device_id, "personal_sync.attachment_result", buildJsonObject {
                                put("format", JsonPrimitive(2)); put("run_id", JsonPrimitive(runId)); put("reply", JsonPrimitive(reply))
                                put("records_hash", JsonPrimitive(aggregate)); put("sha256", JsonPrimitive(hash))
                                put("state", JsonPrimitive("failed")); put("error", JsonPrimitive("invalid"))
                            }, 86_400_000, transportPolicy = policy)
                            storage.setPersonalSyncReport(context.getString(
                                io.gitlab.maik3531.magnolienotes.R.string.personal_sync_teilweise, "invalid"))
                        }
                    }
                    refreshModules(); return
                }
                if (kind == "personal_sync.attachment_result") {
                    val accepted = queue.receive(peer.device_id, message)
                    if (body.string("state") == "complete") queue.completeOutgoingAttachment(peer.device_id,
                        body.string("run_id"), (body["reply"] as JsonPrimitive).content.toBooleanStrict(),
                        body.string("records_hash"), body.string("sha256"))
                    queue.releasePersonalReport(peer.device_id, body.string("run_id"),
                        queue.personalRunPolicy(peer.device_id, body.string("run_id"))
                            ?: throw TelefonProtokollFehler("Personal-Sync-Policy fehlt."))
                    return@runCatching accepted
                }
                if (kind == "personal_sync.report") {
                    val request = queue.personalRun(peer.device_id, body.string("run_id"))
                        ?: throw TelefonProtokollFehler("Personal-Sync-Request fehlt.")
                    if (request.string("trigger") != body.string("trigger")) throw TelefonProtokollFehler("Widersprüchlicher Trigger.")
                    val pendingDeletions = ((body["deletions"] as JsonObject)["pending"] as JsonPrimitive).content.toInt()
                    val stateText = if (body.string("trigger") == "auto_wifi" && pendingDeletions > 0)
                        context.resources.getQuantityString(
                            io.gitlab.maik3531.magnolienotes.R.plurals.personal_sync_auto_offen,
                            pendingDeletions, pendingDeletions
                        )
                    else if (body.string("state") == "complete")
                        context.getString(io.gitlab.maik3531.magnolienotes.R.string.personal_sync_vollstaendig)
                    else context.getString(io.gitlab.maik3531.magnolienotes.R.string.personal_sync_teilweise, body.string("error"))
                    storage.setPersonalSyncReport(stateText)
                    if (body.string("state") == "complete" && body.string("trigger") == "auto_wifi") {
                        storage.setPersonalSyncLastAuto(System.currentTimeMillis())
                        storage.setPersonalSyncLastCounter(Ablage.hole(context).personalSyncCounter())
                    }
                    queue.markPersonalRun(peer.device_id, body.string("run_id"), "reported")
                    autoResolveCommonDeletes(peer, body.string("run_id"))
                }
                if (kind == "personal_sync.deletion_proposals") {
                    val proposals = PersonalSyncProtokoll.decodeDeletionProposals(body).map { value ->
                        PersonalDeletionProposal(body.string("run_id"), value.proposalId, value.kind, value.id,
                            value.parentId, value.clock, value.priorHash, value.deletedMs, value.label, peer.device_id)
                    }
                    empfangSchreiben {
                        checkNotNull(queue.personalRun(peer.device_id, body.string("run_id")))
                        Ablage.hole(context).personalSyncStageProposals(body.string("run_id"), peer.device_id, proposals)
                    }
                    storage.setPersonalSyncReport("${proposals.size} Löschungen warten auf manuelle Bestätigung.")
                    autoResolveCommonDeletes(peer, body.string("run_id"))
                }
                if (kind == "personal_sync.deletion_decision") {
                    val decisions = PersonalSyncProtokoll.decodeDeletionDecisions(body)
                    val applied = empfangSchreiben {
                        checkNotNull(queue.personalRun(peer.device_id, body.string("run_id")))
                        Ablage.hole(context).personalSyncApplyDecisions(body.string("decision_id"), decisions.map {
                            Triple(it.proposalId, it.decision, it.expectedClock) })
                    }
                    if (applied != "applied") return@runCatching queue.terminal(peer.device_id, message, applied)
                }
                val accepted = queue.receive(peer.device_id, message)
                accepted
            }.getOrElse { runCatching { queue.terminal(peer.device_id, message, "invalid_schema") }
                .getOrDefault("rejected" to "invalid_schema") }
            if (kind == "personal_sync.settings" && result.first in setOf("accepted", "duplicate"))
                noteSession?.observeActorOwnDecision(true)
            refreshModules()
            send(TelefonNachrichten.ack(message.string("message_id"), result.first, result.second)); return
        }
        if (kind == "dial_request.command" && (!TelefonModulStatus.dialRequest(context) ||
                !peer.remote_dial_request_granted || !peer.remote_dial_request_available)) {
            val denied = queue.terminal(peer.device_id, message, "not_granted")
            send(TelefonNachrichten.ack(message.string("message_id"), denied.first, denied.second)); return
        }
        if (kind == "device_status.request" && (message["body"] as? JsonObject)?.get("version") == JsonPrimitive(4)) {
            val result = runCatching {
                TelefonNachrichten.validate(message)
                if (System.currentTimeMillis() >= message.long("expires_ms")) return@runCatching "rejected" to "expired"
                if (!identifiersAllowed(peer)) return@runCatching "rejected" to "not_granted"
                val now = System.currentTimeMillis()
                identifierRequests.entries.removeAll { it.value <= now }
                val requestId = (message["body"] as JsonObject).string("request_id")
                val accepted = if (identifierRequests.containsKey(requestId)) "duplicate" to "none" else "accepted" to "none"
                if (identifierRequests.size >= 32) return@runCatching "rejected" to "temporary_failure"
                identifierRequests[requestId] = message.long("expires_ms")
                if (accepted.first == "accepted") {
                    val body = message["body"] as JsonObject
                    val report = DeviceStatusCollector.body(DeviceStatusCollector.collect(context, body.string("request_id")), 3)
                    val identifiers = DeviceIdentifiers.collect(AndroidDeviceIdentifierSource(context),
                        (body["include_identifiers"] as JsonPrimitive).booleanOrNull == true)
                    send(TelefonNachrichten.message("device_status.report", JsonObject(report + mapOf(
                        "version" to JsonPrimitive(4), "identifiers" to identifiers)), 60_000))
                }
                accepted
            }.getOrElse { "rejected" to "invalid_schema" }
            send(TelefonNachrichten.ack(message.string("message_id"), result.first, result.second)); return
        }
        if (kind == "device_status.request" && (message["body"] as? JsonObject)?.get("version") in setOf(JsonPrimitive(11), JsonPrimitive(PhoneTimeZone.VERSION), JsonPrimitive(io.gitlab.maik3531.magnolienotes.Entwicklermodus.ABSTURZ_DIAGNOSE_VERSION))) {
            // Scoped device reads require the actual channel's fresh controls, not a cached peer alone.
            send(TelefonNachrichten.ack(message.string("message_id"), "rejected", "not_granted")); return
        }
        val response = if (kind == "device_status.request" && peer.device_status_granted && peer.remote_device_status_granted &&
            peer.remote_device_status_available) runCatching {
            TelefonNachrichten.validate(message)
            val body = message["body"] as JsonObject
            val requestId = body.string("request_id")
            val version = (body["version"] as? JsonPrimitive)?.content?.toIntOrNull() ?: 1
            TelefonNachrichten.message("device_status.report",
                DeviceStatusCollector.body(DeviceStatusCollector.collect(context, requestId), version), 300_000)
        }.getOrNull() else null
        if (kind == "dial_request.command") {
            val result = runCatching {
                TelefonNachrichten.validate(message)
                if (message.long("expires_ms") < System.currentTimeMillis())
                    throw TelefonProtokollFehler("Abgelaufen.")
                val body = message["body"] as JsonObject
                queue.duplicateResult(peer.device_id, message.string("message_id"))?.let { return@runCatching it }
                // Only a freshly executed command can create scope; a durable effect marker cannot.
                val ref = body.string("client_ref")
                val status = if (2 in peer.remote_dial_request_versions) {
                    if (!TelefonEffekte(context).firstEvent("dial:$ref")) "failed" to "os_restricted"
                    else {
                        synchronized(captureLock) {
                            check(outgoingScope?.let { !it.ended && System.nanoTime() < it.deadline } != true)
                            outgoingScope = OutgoingScope(peer.device_id, peer.static_public, ref,
                                System.nanoTime() + 4L * 60 * 60 * 1_000_000_000)
                        }
                        placeOutgoing(body.string("to"), ref).also { if (it.first == "failed")
                            synchronized(captureLock) { outgoingScope = outgoingScope?.copy(ended = true,
                                deadline = System.nanoTime() + 60_000_000_000L) } }
                    }
                } else Waehlauftrag.submit(context, body)
                val response = TelefonNachrichten.message("dial_request.result", buildJsonObject {
                    put("client_ref", JsonPrimitive(body.string("client_ref")))
                    put("state", JsonPrimitive(status.first)); put("error", JsonPrimitive(status.second))
                    put("occurred_ms", JsonPrimitive(System.currentTimeMillis()))
                }, 60_000)
                queue.receive(peer.device_id, message, response)
            }.getOrElse { runCatching { queue.terminal(peer.device_id, message, "permanent_failure") }
                .getOrDefault("rejected" to "invalid_schema") }
            send(TelefonNachrichten.ack(message.string("message_id"), result.first, result.second)); return
        }
        if (kind == "answer_call.command") {
            val result = runCatching {
                TelefonNachrichten.validate(message)
                val body = message["body"] as JsonObject
                if (message.long("expires_ms") < System.currentTimeMillis()) {
                    incoming.rejectAnswer(body.string("call_ref"), body.string("command_ref"))
                    throw TelefonProtokollFehler("Abgelaufen.")
                }
                if (!storage.answerCallsEnabled() || !peer.remote_answer_call_granted ||
                    !peer.remote_answer_call_available) {
                    incoming.rejectAnswer(body.string("call_ref"), body.string("command_ref"))
                    return@runCatching queue.terminal(peer.device_id, message, "not_granted")
                }
                val status = incoming.answer(body.string("command_ref"), body.string("call_ref"))
                val response = TelefonNachrichten.message("answer_call.result", buildJsonObject {
                    put("command_ref", body.getValue("command_ref")); put("call_ref", body.getValue("call_ref"))
                    put("state", JsonPrimitive(status.first)); put("error", JsonPrimitive(status.second))
                    put("occurred_ms", JsonPrimitive(System.currentTimeMillis()))
                }, 60_000)
                queue.receive(peer.device_id, message, response)
            }.getOrElse { runCatching { queue.terminal(peer.device_id, message, "permanent_failure") }
                .getOrDefault("rejected" to "invalid_schema") }
            send(TelefonNachrichten.ack(message.string("message_id"), result.first, result.second)); return
        }
        if (kind == "end_call.command") {
            val result = runCatching {
                TelefonNachrichten.validate(message)
                val body = message["body"] as JsonObject
                val scoped = body.string("expected_state") == "offhook" && scopedOutgoing(peer, body.string("call_ref"), active = true)
                val status = if (message.long("expires_ms") < System.currentTimeMillis()) "failed" to "expired"
                    else if (!scoped && (!storage.answerCallsEnabled() || !peer.remote_end_call_granted || !peer.remote_end_call_available))
                        "failed" to "not_granted"
                    else if (body.string("expected_state") == "ringing" && !peer.remote_answer_call_granted)
                        "failed" to "not_granted"
                    else incoming.end(body.string("command_ref"), body.string("call_ref"),
                        body.long("expected_revision").toInt(), body.string("expected_state"), scoped)
                val response = TelefonNachrichten.message("end_call.result", buildJsonObject {
                    put("command_ref", body.getValue("command_ref")); put("call_ref", body.getValue("call_ref"))
                    put("state", JsonPrimitive(status.first)); put("error", JsonPrimitive(status.second))
                    put("occurred_ms", JsonPrimitive(System.currentTimeMillis()))
                }, 60_000)
                queue.receive(peer.device_id, message, response)
            }.getOrElse { runCatching { queue.terminal(peer.device_id, message, "permanent_failure") }
                .getOrDefault("rejected" to "invalid_schema") }
            send(TelefonNachrichten.ack(message.string("message_id"), result.first, result.second)); return
        }
        val result = if (kind == "device_status.request" && (!peer.device_status_granted || !peer.remote_device_status_granted ||
                !peer.remote_device_status_available))
            queue.terminal(peer.device_id, message, "not_granted")
            else queue.receive(peer.device_id, message, response, validateExtra = {
                if (kind in setOf("capabilities.update", "grants.update")) {
                    val revision = (message["body"] as JsonObject).long("revision")
                    val current = safePeer() ?: throw TelefonProtokollFehler("Unbekannte Gegenstelle.")
                    if (kind == "capabilities.update" && revision <= current.remote_capabilities_revision ||
                        kind == "grants.update" && revision <= current.remote_grants_revision) throw TelefonProtokollFehler("Veraltete Revision.")
                }
            })
        if (result.first in setOf("accepted", "duplicate") && kind in setOf("capabilities.update", "grants.update")) {
            identifierEpoch++; identifierRequests.clear()
            check(queue.receivedMatches(peer.device_id, message))
            // A durably accepted control effect remains replayable after its wire TTL.
            TelefonNachrichten.validate(message, message.long("created_ms"))
            val revision = (message["body"] as JsonObject).long("revision")
            val current = peer
            val savedRevision = if (kind == "capabilities.update") current.remote_capabilities_revision else current.remote_grants_revision
            if (revision <= savedRevision) {
                if (revision == savedRevision) {
                    if (kind == "capabilities.update") noteSession?.capabilitiesReceived = true
                    else noteSession?.grantsReceived = true
                    if (kind == "capabilities.update" && noteSession != null) queueNoteSettings(current, session = noteSession)
                }
                queue.controlApplied(peer.device_id, message.string("message_id"))
                send(TelefonNachrichten.ack(message.string("message_id"), result.first, result.second))
                return
            }
            val body = message["body"] as JsonObject
            val updated = if (kind == "capabilities.update") {
                val items = body["items"] as JsonObject
                current.copy(remote_capabilities_revision = revision,
                    remote_device_status_available = ((items["device_status"] as JsonObject)["available"] as JsonPrimitive).content.toBooleanStrict(),
                    remote_device_status_versions = ((items["device_status"] as JsonObject)["versions"] as JsonArray).map { (it as JsonPrimitive).content.toInt() },
                    remote_dial_request_available = ((items["dial_request"] as JsonObject)["available"] as JsonPrimitive).content.toBooleanStrict(),
                    remote_dial_request_versions = ((items["dial_request"] as JsonObject)["versions"] as JsonArray)
                        .map { (it as JsonPrimitive).content.toInt() },
                    remote_answer_call_available = ((items["answer_call"] as JsonObject)["available"] as JsonPrimitive).content.toBooleanStrict(),
                    remote_end_call_available = ((items["end_call"] as JsonObject)["available"] as JsonPrimitive).content.toBooleanStrict(),
                    remote_personal_notes_sync_versions = ((items["personal_notes_sync"] as JsonObject)["versions"] as JsonArray)
                         .map { (it as JsonPrimitive).content.toInt() }.filter {
                              it in 1..3 || it == 14 || it == PersonalNoteMode.VERSION || it == PersonalAutoSync.VERSION ||
                                  it == SharedSyncSettings.VERSION || it == PhoneContentScope.VERSION || it == PersonalSyncActor.VERSION ||
                                  it == PersonalSyncProtokoll.CONNECTION_CONTENT_VERSION
                         }.distinct().sorted(),
                    remote_personal_notes_sync_available = ((items["personal_notes_sync"] as JsonObject)["available"] as JsonPrimitive).booleanOrNull == true,
                    remote_personal_tasks_sync_versions = ((items["personal_tasks_sync"] as JsonObject)["versions"] as JsonArray)
                        .map { (it as JsonPrimitive).content.toInt() }.filter {
                              it in 1..4 || it == 14 || it == PersonalDesktopFeatures.VERSION || it == TimeSyncProtokoll.VERSION ||
                                  it == PersonalAutoSync.VERSION || it == SharedSyncSettings.VERSION || it == PhoneContentScope.VERSION ||
                                  it == PersonalSyncActor.VERSION || it == TimeControlProtokoll.VERSION ||
                                  it == PersonalSyncProtokoll.CONNECTION_CONTENT_VERSION
                         }.distinct().sorted(),
                    remote_personal_tasks_sync_available = ((items["personal_tasks_sync"] as JsonObject)["available"] as JsonPrimitive).booleanOrNull == true)
            } else {
                val grants = body["grants"] as JsonObject
                current.copy(remote_grants_revision = revision,
                    remote_device_status_granted = (grants["device_status"] as JsonPrimitive).content.toBooleanStrict(),
                    remote_dial_request_granted = (grants["dial_request"] as JsonPrimitive).content.toBooleanStrict(),
                    remote_answer_call_granted = (grants["answer_call"] as JsonPrimitive).content.toBooleanStrict(),
                    remote_incoming_call_state_granted = (grants["incoming_call_state"] as JsonPrimitive).content.toBooleanStrict(),
                    remote_incoming_call_number_granted = (grants["incoming_call_number"] as JsonPrimitive).content.toBooleanStrict(),
                    remote_end_call_granted = (grants["end_call"] as JsonPrimitive).content.toBooleanStrict())
                    .copy(remote_personal_notes_sync_granted = (grants["personal_notes_sync"] as JsonPrimitive).content.toBooleanStrict(),
                        remote_personal_tasks_sync_granted = (grants["personal_tasks_sync"] as JsonPrimitive).content.toBooleanStrict(),
                        remote_personal_deletions_sync_granted = (grants["personal_deletions_sync"] as JsonPrimitive).content.toBooleanStrict())
            }
            if (kind == "grants.update") {
                if (current.remote_incoming_call_state_granted && !updated.remote_incoming_call_state_granted ||
                    current.remote_incoming_call_number_granted && !updated.remote_incoming_call_number_granted)
                    queue.removeCallEvents()
                val revoked = buildSet {
                    if (!updated.remote_personal_notes_sync_granted) add("notes")
                    if (!updated.remote_personal_tasks_sync_granted) add("tasks")
                }
                if (noteSession?.pendingSharedWifiStart?.modules?.any { it in revoked } == true)
                    noteSession.pendingSharedWifiStart = null
                queue.purgePersonalModules(peer.device_id, revoked)
                Ablage.hole(context).personalSyncRevokeModules(revoked, peer.device_id)
            }
            if (kind == "grants.update" && !updated.remote_personal_deletions_sync_granted)
                queue.purgePersonalDeletionWire(peer.device_id).also {
                    Ablage.hole(context).personalSyncRevokeDeletions(peer.device_id)
                }
            synchronized(captureLock) {
                if (!updated.remote_dial_request_granted || !updated.remote_dial_request_available ||
                    2 !in updated.remote_dial_request_versions) outgoingScope = null
                storage.savePeer(updated)
            }
            if (kind == "capabilities.update") noteSession?.capabilitiesReceived = true
            else noteSession?.grantsReceived = true
            if (noteSession != null && noteModeSupported(updated)) queueNoteSettings(updated, session = noteSession)
            queue.controlApplied(peer.device_id, message.string("message_id"))
        }
        refreshModules()
        send(TelefonNachrichten.ack(message.string("message_id"), result.first, result.second))
    }

    @Synchronized private fun completePersonalBatch(peer: TelefonPeer, staged: List<JsonObject>, noteSession: PersonalNoteSession? = null): Unit = synchronized(Ablage.SCHREIBSPERRE) {
        val current = peerEffect(peer, pairingGeneration) { it }
        val body = staged.last()["body"] as JsonObject
        val runId = body.string("run_id")
        val request = queue.personalRun(peer.device_id, runId)
        val connectionBound = request?.string("trigger") == PersonalAutoSync.CONNECTION
        if (connectionBound && staged.any { !connectionBatchAllowed(current, noteSession, it.getValue("body") as JsonObject) })
            return@synchronized
        val scopeManifest = scopedDataManifest(current, "personal_sync.batch", body, noteSession)
        if (staged.any { PersonalNoteMode.usesNotes("personal_sync.batch", it["body"] as JsonObject) } &&
            scopeManifest == null && !noteModeReady(current, noteSession)) return@synchronized
        check(personalSyncTransmissionAllowed(current, "personal_sync.batch", body))
        check(staged.all { noteDirectionAllowed(current, false, "personal_sync.batch", it["body"] as JsonObject, noteSession) })
        if (request == null) throw TelefonProtokollFehler("Personal-Sync-Request fehlt.")
        if (connectionBound) check(scopeManifest != null)
        val records = staged.flatMap {
            PersonalSyncProtokoll.validateBatchForRequest(request, it["body"] as JsonObject)
        }
        val connectionAttachments = if (connectionBound) personalAttachmentDescriptors(records) else emptyList()
        val reply = (body["reply"] as JsonPrimitive).content.toBooleanStrict()
        if (connectionBound) {
            val expectedHash = body.string("records_hash")
            check(staged.all { (it["body"] as JsonObject).string("records_hash") == expectedHash } &&
                PersonalSync.recordsHash(records) == expectedHash)
            if (connectionAttachments.any {
                    !queue.incomingAttachmentComplete(peer.device_id, runId, reply, expectedHash, it.string("sha256"))
                }) {
                queueConnectionAttachmentWindow(current, noteSession, request, staged, connectionAttachments)
                return@synchronized
            }
        }
        val format = body.long("format").toInt()
        val modules = (request["modules"] as JsonArray).map { (it as JsonPrimitive).content }.toSet()
        val sendItem = (request["send_item"] as? JsonObject)?.let { it.string("kind") to it.string("id") }
        val prepared = if (connectionAttachments.isNotEmpty()) {
            val aggregate = body.string("records_hash")
            val unique = connectionAttachments.associateBy { it.string("sha256") }
            PreparedAttachments(unique.mapValues { (_, descriptor) ->
                readPreparedPersonalAttachment(peer.device_id, runId, reply, aggregate, descriptor)
            }, reused = 0, received = unique.size, bytes = unique.values.sumOf { it.long("size") })
        } else if (format >= 2 && !connectionBound) prepareIncomingAttachments(peer, body, records, reply) ?: return else null
        val attachmentValues = prepared?.values ?: emptyMap()
        val scopeSelection = scopeManifest?.let { manifest ->
            val members = manifest.getValue("members") as JsonObject
            io.gitlab.maik3531.magnolienotes.daten.PersonalContentSelection(
                (members.getValue("notes") as JsonArray).map { (it as JsonPrimitive).content }.toSet(),
                (members.getValue("tasks") as JsonArray).map { (it as JsonPrimitive).content }.toSet())
        }
        val beforeReplace: (() -> Unit)? = if (connectionBound) {
            {
                requireConnectionRunAuthority(current, noteSession, request)
                val now = System.currentTimeMillis()
                check(staged.all {
                    it.long("expires_ms") > now && (if (reply)
                        connectionBatchAllowed(current, noteSession, it.getValue("body").jsonObject) else true)
                })
            }
        } else null
        val documents = Ablage.hole(context)
        val batchKey = "${peer.device_id}:$runId:$reply"
        val applied = if (scopeSelection != null) documents.personalSyncApplyScopedOnce(records, attachmentValues,
            batchKey, scopeSelection, peer.device_id, format, beforeReplace)
             else documents.personalSyncApplyOnce(records, attachmentValues,
                 "${peer.device_id}:$runId:$reply", modules, format, sendItem)
        val connectionConflicts = if (connectionBound) checkNotNull(noteSession).connectionSaveConflicts else null
        if (connectionConflicts != null && applied != null) {
            connectionConflicts[runId] = applied.conflicts
            if (connectionConflicts.size > 128) connectionConflicts.remove(connectionConflicts.keys.first())
        }
        if (connectionAttachments.isNotEmpty() && !queue.personalDirectionApplied(peer.device_id, runId, reply)) {
            val saved = documents.bestand.value
            check(batchKey in saved.personalSync.applied_batches && documents.personalActorSavedBookState() != null)
            val notesById = saved.notizen.associateBy { it.id }
            for (record in records.filter { it.kind == "note" }) {
                val descriptors = (record.value["attachments"] as? JsonArray).orEmpty()
                if (descriptors.isEmpty()) continue
                val attachments = checkNotNull(notesById[PersonalSync.noteLocalId(saved, record.id)]).anhaenge.associateBy { it.id }
                for (raw in descriptors) {
                    val descriptor = raw as JsonObject
                    val id = PersonalSync.attachmentLocalId(saved, PersonalSync.noteWireId(saved.personalSync, record.id),
                        descriptor.string("attachment_id"))
                    val actual = checkNotNull(attachments[id])
                    check(actual.name == descriptor.string("name") && actual.art == descriptor.string("kind") &&
                        actual.daten == attachmentValues.getValue(descriptor.string("sha256")).daten)
                }
            }
            if (!reply) {
                val authority = requireConnectionRunAuthority(current, noteSession, request)
                queue.queueConnectionAttachmentResults(sharedBinding(current), sharedPreferences, request, authority,
                    body.string("records_hash"), attachmentValues.keys) {
                    check(documents.bestand.value === saved)
                    requireConnectionRunAuthority(current, noteSession, request)
                }
            }
        }
        if (connectionBound && reply) {
            val saved = checkNotNull(documents.personalActorSavedBookState())
            val authority = requireConnectionRunAuthority(current, noteSession, request)
            queue.recordConnectionReplySaved(sharedBinding(current), sharedPreferences, request, authority, staged, attachmentValues.keys) {
                check(batchKey in documents.bestand.value.personalSync.applied_batches &&
                    documents.personalActorSavedBookState() == saved)
                beforeReplace?.invoke()
            }
            if (applied != null && records.any { it.kind == "task" }) Erinnerung.allesNeuStellen(context)
            return@synchronized
        }
        if (format >= 2 && !connectionBound) {
            val policy = queue.personalRunPolicy(peer.device_id, runId)
                ?: throw TelefonProtokollFehler("Personal-Sync-Policy fehlt.")
            attachmentValues.keys.forEach { hash -> queue.queue(peer.device_id, "personal_sync.attachment_result",
                buildJsonObject {
                    put("format", JsonPrimitive(2)); put("run_id", JsonPrimitive(runId)); put("reply", JsonPrimitive(reply))
                    put("records_hash", body.getValue("records_hash")); put("sha256", JsonPrimitive(hash))
                    put("state", JsonPrimitive("complete")); put("error", JsonPrimitive("none"))
                }, 86_400_000, transportPolicy = policy) }
        }
        if (!connectionBound) queue.markPersonalDirectionApplied(peer.device_id, runId, reply)
        if ((!connectionBound || applied != null) && records.any { it.kind == "task" }) Erinnerung.allesNeuStellen(context)
        if (!reply && !queue.personalRunMarked(peer.device_id, runId, "responded")) {
            val format = request.long("format").toInt()
            val responseSnapshot = if (sendItem != null) io.gitlab.maik3531.magnolienotes.daten.PersonalSyncSnapshot(emptyList(), emptyMap())
                else if (scopeSelection != null) documents.personalSyncScopedSnapshot(scopeSelection, peer.device_id, format, beforeReplace)
                else if (format >= 2) Ablage.hole(context).personalSyncSnapshotMitAnhaengen(modules, format)
                else io.gitlab.maik3531.magnolienotes.daten.PersonalSyncSnapshot(
                    Ablage.hole(context).personalSyncSnapshot(modules), emptyMap())
            val responseRecords = if (connectionBound)
                responseSnapshot.records.filter { if (it.kind == "task") "tasks" in modules else "notes" in modules }
            else responseSnapshot.records
            val snapshot = buildSnapshotBatches(runId, responseRecords, true, format)
            val sentRecords = snapshot.first.flatMap(PersonalSyncProtokoll::decodeBatch)
            val aggregate = if (format >= 2) snapshot.first.first().string("records_hash") else ""
            val oversizedSkipped = snapshot.second
            val sentNoteIds = sentRecords.filter { it.kind == "note" }.map { it.id }.toSet()
            val localAttachments = Ablage.hole(context).notizen()
                .filter { it.id in sentNoteIds }.sumOf { it.anhaenge.size }
            val advertisedHashes = sentRecords.filter { it.kind == "note" }.flatMap {
                (it.value["attachments"] as? JsonArray).orEmpty().map { value -> (value as JsonObject).string("sha256") }
            }.toSet()
            val advertisedAttachments = sentRecords.filter { it.kind == "note" }.sumOf {
                (it.value["attachments"] as? JsonArray).orEmpty().size }
            val outgoingAttachments = responseSnapshot.attachments.filterKeys(advertisedHashes::contains)
            val attachmentsOmitted = (localAttachments - advertisedAttachments).coerceAtLeast(0)
            val count = { recordKind: String -> records.count { it.kind == recordKind } }
            val trigger = request.string("trigger")
            val conflicts = if (connectionConflicts == null) applied?.conflicts ?: 0 else checkNotNull(connectionConflicts[runId])
            val report = buildJsonObject {
                put("format", JsonPrimitive(format)); put("run_id", JsonPrimitive(runId)); put("state", JsonPrimitive("complete"))
                put("trigger", JsonPrimitive(trigger)); put("transport", JsonPrimitive(if (activeTransport?.first == TelefonTransportArt.BLUETOOTH) "bluetooth" else "wifi"))
                put("sent", buildJsonObject { put("notes", JsonPrimitive(sentRecords.count { it.kind == "note" })); put("tasks", JsonPrimitive(sentRecords.count { it.kind == "task" })); put("notebooks", JsonPrimitive(sentRecords.count { it.kind == "notebook" })) })
                put("received", buildJsonObject { put("notes", JsonPrimitive(count("note"))); put("tasks", JsonPrimitive(count("task"))); put("notebooks", JsonPrimitive(count("notebook"))) })
                put("conflicts", JsonPrimitive(conflicts)); put("attachments_omitted", JsonPrimitive(attachmentsOmitted))
                put("oversized_skipped", JsonPrimitive(oversizedSkipped)); put("started_ms", JsonPrimitive(System.currentTimeMillis()))
                put("finished_ms", JsonPrimitive(System.currentTimeMillis())); put("error", JsonPrimitive("none"))
                val current = Ablage.hole(context).bestand.value
                val pending = current.personalSync.pending_proposals
                put("deletions", buildJsonObject {
                    put("pending", JsonPrimitive(pending.size))
                    put("deleted", JsonPrimitive(current.personalSync.entities.values.count { it.state == "deleted" && it.status == "resolved" }))
                    put("restored", JsonPrimitive(current.personalSync.applied_decisions.count { it.endsWith(":restore") }))
                    put("conflicts", JsonPrimitive(pending.count { proposal ->
                        val key = if (proposal.kind == "attachment") "attachment\u0000${proposal.parent_id}\u0000${proposal.id}" else "${proposal.kind}\u0000${proposal.id}"
                        current.personalSync.entities[key]?.hash != proposal.prior_hash }))
                    put("blocked", JsonPrimitive(pending.count { proposal -> proposal.kind == "notebook" &&
                        current.notizen.any { it.notizbuchId == PersonalSync.noteLocalId(current, proposal.id, "notebook") } }))
                    put("trash", buildJsonObject {
                        put("notes", JsonPrimitive(current.papierkorb.count { it.art == "note" }))
                        put("tasks", JsonPrimitive(current.papierkorb.count { it.art == "task" }))
                        put("notebooks", JsonPrimitive(current.papierkorb.count { it.art == "notebook" }))
                        put("attachments", JsonPrimitive(current.papierkorb.count { it.art == "attachment" }))
                    })
                })
                if (format >= 2) put("attachments", buildJsonObject {
                    put("declared", JsonPrimitive(outgoingAttachments.size)); put("requested", JsonPrimitive(prepared?.received ?: 0))
                    put("sent", JsonPrimitive(outgoingAttachments.size)); put("received", JsonPrimitive(prepared?.received ?: 0))
                    put("reused", JsonPrimitive(prepared?.reused ?: 0)); put("preserved", JsonPrimitive(localAttachments))
                    put("failed", JsonPrimitive(0)); put("bytes", JsonPrimitive(prepared?.bytes ?: 0L))
                })
            }
            if (connectionBound) {
                check(batchKey in documents.bestand.value.personalSync.applied_batches)
                val authority = requireConnectionRunAuthority(current, noteSession, request)
                val saved = documents.bestand.value
                checkNotNull(documents.personalActorSavedBookState())
                queue.queueConnectionCompletion(sharedBinding(current), sharedPreferences, request, authority,
                    snapshot.first, report, outgoingAttachments) {
                    check(documents.bestand.value === saved)
                    requireConnectionRunAuthority(current, noteSession, request)
                }
                connectionConflicts?.remove(runId)
                return@synchronized
            }
            queue.queuePersonalCompletion(peer.device_id, runId, snapshot.first, report,
                queue.personalRunPolicy(peer.device_id, runId)
                    ?: throw TelefonProtokollFehler("Personal-Sync-Policy fehlt."), aggregate,
                if (format >= 2) outgoingAttachments.map { (hash, attachment) -> Triple(hash,
                    (attachment.descriptor["mime"] as JsonPrimitive).content, attachment.bytes) } else emptyList())
        }
        if (connectionBound) return@synchronized
        queue.finishPersonalBatch(peer.device_id, runId, reply)
        Ablage.hole(context).personalSyncAcknowledge(peer.device_id)
        storage.setPersonalSyncReport(context.getString(io.gitlab.maik3531.magnolienotes.R.string.personal_sync_vollstaendig))
    }

    private data class PreparedAttachments(val values: Map<String, Anhang>, val reused: Int,
                                           val received: Int, val bytes: Long)

    private fun personalAttachmentDescriptors(records: List<io.gitlab.maik3531.magnolienotes.daten.PersonalSyncRecord>): List<JsonObject> =
        records.filter { it.kind == "note" }.flatMap { record ->
            (record.value["attachments"] as? JsonArray).orEmpty().map { it as JsonObject }
        }

    private fun queueConnectionAttachmentWindow(peer: TelefonPeer, session: PersonalNoteSession?, request: JsonObject,
        staged: List<JsonObject>, descriptors: List<JsonObject>) {
        val authority = requireConnectionRunAuthority(peer, session, request)
        val body = staged.last().getValue("body") as JsonObject
        queue.queueConnectionAttachmentWindow(sharedBinding(peer), sharedPreferences, request, authority,
            body["reply"] == JsonPrimitive(true), body.string("records_hash"), descriptors, staged.minOf { it.long("expires_ms") }) {
            requireConnectionRunAuthority(peer, session, request)
        }
    }

    private fun prepareIncomingAttachments(peer: TelefonPeer, body: JsonObject,
                                           records: List<io.gitlab.maik3531.magnolienotes.daten.PersonalSyncRecord>,
                                           reply: Boolean): PreparedAttachments? {
        val runId = body.string("run_id"); val aggregate = body.string("records_hash")
        val policy = queue.personalRunPolicy(peer.device_id, runId)
            ?: throw TelefonProtokollFehler("Personal-Sync-Policy fehlt.")
        val descriptors = records.filter { it.kind == "note" }.flatMap {
            (it.value["attachments"] as? JsonArray).orEmpty().map { value -> value as JsonObject }
        }.associateBy { (it["sha256"] as JsonPrimitive).content }
        if (descriptors.size > 256 || descriptors.values.sumOf { (it["size"] as JsonPrimitive).content.toLong() } > 50L * 1024 * 1024)
            throw TelefonProtokollFehler("Attachment-Lauf ist zu groß.")
        val expires = System.currentTimeMillis() + 86_400_000
        var reused = 0
        val reusedHashes = mutableSetOf<String>()
        descriptors.forEach { (hash, descriptor) ->
            val size = (descriptor["size"] as JsonPrimitive).content.toInt()
            val mime = (descriptor["mime"] as JsonPrimitive).content
            queue.registerIncomingAttachment(peer.device_id, runId, reply, aggregate, hash, size, mime, policy, expires)
            val bytes = Ablage.hole(context).notizen().asSequence().flatMap { it.anhaenge.asSequence() }
                .mapNotNull { AnhangPruefung.dataUrl(it.daten)?.bytes }
                .firstOrNull { bytes -> java.security.MessageDigest.getInstance("SHA-256").digest(bytes)
                    .joinToString("") { "%02x".format(it) } == hash }
            if (bytes != null && bytes.size == size && AnhangPruefung.mime(bytes) == mime &&
                queue.missingAttachmentRanges(peer.device_id, runId, reply, aggregate, hash).isNotEmpty()) {
                reused++
                reusedHashes += hash
                var offset = 0
                while (offset < bytes.size) {
                    val index = offset / PersonalSyncProtokoll.CHUNK_RAW
                    queue.stageIncomingAttachmentChunk(peer.device_id, runId, reply, aggregate, hash, size, mime,
                        index, bytes.copyOfRange(offset, minOf(bytes.size, offset + PersonalSyncProtokoll.CHUNK_RAW)), policy, expires)
                    offset += PersonalSyncProtokoll.CHUNK_RAW
                }
            }
        }
        val wants = descriptors.keys.sortedWith(PersonalSync::compareUtf8).mapNotNull { hash ->
            queue.missingAttachmentRanges(peer.device_id, runId, reply, aggregate, hash).takeIf { it.isNotEmpty() }?.let { hash to it }
        }
        if (wants.isNotEmpty()) {
            queue.queue(peer.device_id, "personal_sync.attachment_request", buildJsonObject {
                put("format", JsonPrimitive(2)); put("run_id", JsonPrimitive(runId)); put("reply", JsonPrimitive(reply))
                put("records_hash", JsonPrimitive(aggregate)); put("wants", JsonArray(wants.map { (hash, ranges) -> buildJsonObject {
                    put("sha256", JsonPrimitive(hash)); put("ranges", JsonArray(ranges.map { range ->
                        JsonArray(range.map { number -> JsonPrimitive(number) }) }))
                } }))
            }, 86_400_000, transportPolicy = policy)
            storage.setPersonalSyncReport(context.getString(
                io.gitlab.maik3531.magnolienotes.R.string.personal_sync_anhaenge_fortschritt,
                descriptors.size - wants.size, descriptors.size))
            return null
        }
        val result = mutableMapOf<String, Anhang>()
        descriptors.forEach { (hash, descriptor) ->
            result[hash] = readPreparedPersonalAttachment(peer.device_id, runId, reply, aggregate, descriptor)
        }
        val received = descriptors.size - reused
        val transferredBytes = descriptors.filterKeys { hash -> hash !in reusedHashes }
            .values.sumOf { (it["size"] as JsonPrimitive).content.toLong() }
        return PreparedAttachments(result, reused, received, transferredBytes)
    }

    internal fun sendReadySessionWork(peer: TelefonPeer, channel: TelefonSecureChannel, generation: Long) {
        sendDue(peer, channel, generation)
        startAutomaticFullConnectionContent(peer, channel, generation)
        advanceFullConnectionContent(peer, channel, generation)
    }

    private fun sendDue(peer: TelefonPeer, channel: TelefonSecureChannel): Set<String> = sendDue(peer, channel, pairingGeneration)

    private fun sendDue(peer: TelefonPeer, channel: TelefonSecureChannel, generation: Long): Set<String> {
        return sendDue(peer, channel, generation, false)
    }

    private fun sendDue(peer: TelefonPeer, channel: TelefonSecureChannel, generation: Long, controlsOnly: Boolean): Set<String> {
        val controls = mutableSetOf<String>()
        val transport = activeTransport?.first ?: throw TelefonProtokollFehler("Keine aktive Transportart.")
        peerEffect(peer, generation) { current -> queueTimeSettings(current, noteSessions[channel]) }
        mediaTransport(channel)?.queueSettings()
        peerEffect(peer, generation) { current -> queueSharedSettings(current, noteSessions[channel]) }
        peerEffect(peer, generation) { current -> queueContentScope(current, noteSessions[channel]) }
        peerEffect(peer, generation) { current -> queueAutomaticSharedWifiSync(current, channel, generation) }
        if (!controlsOnly) peerEffect(peer, generation) { current ->
            queueAutomaticConnectionSync(current, channel, generation)
            queueAutomaticCustomWifi(current, channel, generation)
        }
        peerEffect(peer, generation) { current -> queueScopedContentRun(current, noteSessions[channel]) }
        queue.due(peer.device_id, transport).forEach { entry ->
            if (entry.payload["kind"] == JsonPrimitive(MediaSyncSettings.KIND)) {
                mediaTransport(channel)?.send(entry.payload, channel::send)
                return@forEach
            }
            synchronized(this) {
                val current = peerEffect(peer, generation) { it }
                if (!serviceRunning || !storage.enabled()) return controls
                val kind = entry.payload.string("kind")
                // Reserved actors require their own authorized route, never a legacy fallback.
                if (PersonalSyncActor.isReservedKind(kind) || kind == PersonalSyncProtokoll.CONNECTION_DATA_KIND) return@forEach
                if (controlsOnly && kind !in setOf("capabilities.update", "grants.update", "personal_sync.settings", PersonalNoteMode.KIND, TimeSyncProtokoll.SETTINGS, SharedSyncSettings.KIND, PhoneContentScope.KIND)) return@forEach
                if (kind == PhoneContentScope.KIND) {
                    val session = noteSessions[channel]
                    if (!contentScopeControlsReady(current, session)) return@forEach
                    val manifest = session?.localContentScope ?: return@forEach
                    val body = entry.payload["body"] as JsonObject
                    if (listOf("epoch", "revision", "scope_hash").any { body[it] != manifest[it] } ||
                        entry.messageId !in session.contentScopeMessages) {
                        queue.acknowledge(peer.device_id, entry.messageId); return@forEach
                    }
                    PhoneContentScope.validatePart(body)
                    channel.send(entry.payload); queue.sent(entry.messageId, queue.attempts(entry.messageId)); return@forEach
                }
                if (kind == SharedSyncSettings.KIND) {
                    val session = noteSessions[channel]
                    if (!sharedControlsReady(current, session)) return@forEach
                    val body = entry.payload["body"] as JsonObject
                    if (body != sharedPreferences.read(sharedBinding(current))) {
                        queue.acknowledge(peer.device_id, entry.messageId); return@forEach
                    }
                    val digest = SharedSyncSettings.connectionContentHash(body)
                    channel.send(entry.payload)
                    session!!.sharedSent = body
                    session.sharedSentReceipt = entry.messageId to digest
                    if (session.acknowledgedContentSettings != digest) session.acknowledgedContentSettings = null
                    refreshSharedPreferenceState()
                    queue.sent(entry.messageId, queue.attempts(entry.messageId)); return@forEach
                }
                if (kind in TimeSyncProtokoll.KINDS) {
                    val session = noteSessions[channel]
                    if (!timeControlsReady(current, session)) return@forEach
                    val body = entry.payload["body"] as JsonObject
                    if (kind == TimeSyncProtokoll.SETTINGS) {
                        if (body != current.personal_time_policy) { queue.acknowledge(peer.device_id, entry.messageId); return@forEach }
                    } else if (!timeTransmissionAllowed(current, body, session, outgoing = true)) return@forEach
                    TimeSyncProtokoll.validate(kind, body, fromOrganizer = false)
                    channel.send(entry.payload)
                    if (kind == TimeSyncProtokoll.SETTINGS) session!!.timeSent = body
                    queue.sent(entry.messageId, queue.attempts(entry.messageId)); return@forEach
                }
                if (kind == PersonalNoteMode.KIND) {
                    if (noteSessions[channel]?.capabilitiesReceived != true) return@forEach
                    val body = entry.payload["body"] as JsonObject
                    if (!noteModeSupported(current) || current.personal_note_policy != body) {
                        queue.acknowledge(peer.device_id, entry.messageId); return@forEach
                    }
                    channel.send(entry.payload)
                    noteSessions.getOrPut(channel) { PersonalNoteSession() }.sent = body
                    queue.sent(entry.messageId, queue.attempts(entry.messageId)); return@forEach
                }
                if (kind == "incoming_call_state.event") {
                    val body = entry.payload["body"] as JsonObject
                    val stateAllowed = callStateAllowed(current, body)
                    val numberAllowed = body.string("number").isEmpty() ||
                        current.remote_incoming_call_number_granted && storage.incomingNumberEnabled() &&
                        context.checkSelfPermission(Manifest.permission.READ_CALL_LOG) == PackageManager.PERMISSION_GRANTED
                    if (!stateAllowed || !numberAllowed) {
                        queue.acknowledge(peer.device_id, entry.messageId)
                        return@forEach
                    }
                    // Keep the final permission/scope check and write ordered with revocation/unpair.
                    channel.send(entry.payload)
                    queue.sent(entry.messageId, queue.attempts(entry.messageId))
                    return@forEach
                }
                if (kind == "selected_notifications_readonly.event") {
                    val body = entry.payload["body"] as JsonObject
                    if (!TelefonModulStatus.notifications(context) || body.string("package") !in storage.selectedPackages()) {
                        queue.acknowledge(peer.device_id, entry.messageId)
                        return@forEach
                    }
                }
                val policy = queue.outboxPolicy(peer.device_id, entry.messageId)
                if (policy == "invalid" || transport == TelefonTransportArt.BLUETOOTH && policy == "wifi_only")
                    return@forEach
                if (kind == "personal_sync.settings") {
                    // Ownership is a control message, not a content run.
                    channel.send(entry.payload)
                    queue.sent(entry.messageId, queue.attempts(entry.messageId))
                    return@forEach
                }
                if (kind.startsWith("personal_sync.")) {
                    val body = entry.payload["body"] as JsonObject
                    if (kind.startsWith("personal_sync.custom_")) {
                        val session = noteSessions[channel]
                        if (kind == "personal_sync.custom_request" && queue.hasKind(peer.device_id, "personal_sync.custom_settings")) return@forEach
                        if (kind == "personal_sync.custom_request" && body["trigger"] == JsonPrimitive("auto_wifi") &&
                            usesCommonPreferences(current) &&
                            (session?.automaticCustomRequestId != entry.messageId ||
                                automaticCustomWifiBody(current, channel, generation) != body)) {
                            queue.acknowledge(peer.device_id, entry.messageId); return@forEach
                        }
                        if (!customTransmissionAllowed(current, kind, body)) {
                            queue.acknowledge(peer.device_id, entry.messageId); return@forEach
                        }
                        // Keep the final authorization check and socket write ordered with revocation.
                        channel.send(entry.payload)
                        if (kind == "personal_sync.custom_settings") session?.customSettingsSent = entry.payload
                        queue.sent(entry.messageId, queue.attempts(entry.messageId))
                        return@forEach
                    }
                    val decisionKinds = if (kind == "personal_sync.deletion_decision") noteDecisionKinds(current, body, true) else null
                    if (queue.containsScopedRun(current.device_id, body.string("run_id")) && !contentScopeControlsReady(current, noteSessions[channel])) return@forEach
                    val scopeManifest = scopedDataManifest(current, kind, body, noteSessions[channel])
                    val deletionReceipt = kind == "personal_sync.deletion_decision" && noteDirectionAllowed(current, true, kind, body, noteSessions[channel])
                    if (scopeManifest == null && usesScopedContent(current) && !singleItemRun(current, kind, body) && !deletionReceipt) {
                        queue.acknowledge(peer.device_id, entry.messageId); return@forEach
                    }
                    if (scopeManifest != null) {
                        val members = scopeManifest.getValue("members") as JsonObject
                        val parts = maxOf(1, ((members.getValue("notes") as JsonArray).size + (members.getValue("tasks") as JsonArray).size + 255) / 256)
                        if (noteSessions[channel]?.contentScopeAccepted?.size != parts) return@forEach
                        if (kind != "personal_sync.request" && !queue.scopedRequestAccepted(current.device_id, body.string("run_id"))) return@forEach
                    }
                    if (PersonalNoteMode.usesNotes(kind, body, decisionKinds) && scopeManifest == null && !noteModeReady(current, noteSessions[channel])) return@forEach
                    if (!personalSyncTransmissionAllowed(current, kind, body) || !noteDirectionAllowed(current, true, kind, body, noteSessions[channel])) {
                        queue.acknowledge(peer.device_id, entry.messageId); return@forEach
                    }
                    val wire = if (scopeManifest == null) entry.payload else JsonObject(entry.payload + mapOf(
                        "kind" to JsonPrimitive(PhoneContentScope.DATA_KIND), "body" to PhoneContentScope.wrap(kind, body, scopeManifest)))
                    channel.send(wire)
                    queue.sent(entry.messageId, queue.attempts(entry.messageId)); return@forEach
                }
            }
            channel.send(entry.payload)
            peerEffect(peer, generation) {
                if (entry.payload.string("kind") == "capabilities.update") {
                    val body = entry.payload.getValue("body").jsonObject
                    val items = body.getValue("items").jsonObject
                    val supportsConnection = listOf("personal_notes_sync", "personal_tasks_sync").all { name ->
                        val capability = items.getValue(name).jsonObject
                        capability["available"] == JsonPrimitive(true) &&
                            JsonPrimitive(PersonalAutoSync.VERSION) in capability.getValue("versions").jsonArray
                    }
                    noteSessions[channel]?.let { session ->
                        session.connectionCapabilitiesSent = body.takeIf { supportsConnection }
                        session.fullConnectionCapabilitiesSent = body
                    }
                }
                if (entry.payload.string("kind") == "grants.update")
                    noteSessions[channel]?.connectionGrantsSent = entry.payload.getValue("body").jsonObject
                queue.sent(entry.messageId, queue.attempts(entry.messageId))
            }
            if (entry.payload.string("kind") in setOf("capabilities.update", "grants.update")) controls += entry.messageId
        }
        if (!controlsOnly) peerEffect(peer, generation) { current ->
            queue.due(peer.device_id, transport, connectionOnly = true).forEach { entry ->
                if (activeChannel !== channel) return@peerEffect
                val manifest = runCatching { connectionScopedFrame(current, noteSessions[channel], entry.payload) }
                    .getOrNull() ?: return@forEach
                val kind = entry.payload.string("kind")
                val body = entry.payload.getValue("body") as JsonObject
                channel.send(JsonObject(entry.payload + mapOf("kind" to JsonPrimitive(PhoneContentScope.DATA_KIND),
                    "body" to PhoneContentScope.wrap(kind, body, manifest))))
                queue.sent(entry.messageId, queue.attempts(entry.messageId))
            }
        }
        if (!controlsOnly) {
            peerEffect(peer, generation) { current ->
                queueAutomaticTime(current, noteSessions[channel])
                if (activeChannel === channel) refreshPersonalHeaderSync(current)
            }
            sendActorDue(peer, channel, generation)
        }
        return controls
    }

    private fun prepareActorTerminalWork(expected: TelefonPeer, channel: TelefonSecureChannel, generation: Long) = synchronized(this) {
        if (!serviceRunning || !storage.enabled() || activeChannel !== channel || generation != pairingGeneration) return@synchronized
        val peer = safePeer()?.takeIf { it.device_id == expected.device_id && it.static_public == expected.static_public } ?: return@synchronized
        // Existing explicitly agreed auto-delete policy only; the commit method
        // repeats native grants, ownership, scope, writer and exact-review checks.
        for (run in personalActorWork.toList()) runCatching {
            val handle = personalActorHandles[run] ?: return@runCatching
            if (handle.peerId != peer.device_id || personalActorKeys[run] != peer.static_public || personalActorTransports[run] !== channel ||
                actorDataReportReceipt(handle) == null) return@runCatching
            val intents = queue.actorDeletionIntents(run)
            if (intents.isEmpty()) return@runCatching
            if (intents.all { it.string("kind") in setOf("personal_sync.deletion_proposals", "personal_sync.deletion_decision") }) {
                val proposals = intents.filter { it.string("kind") == "personal_sync.deletion_proposals" }
                    .flatMap { PersonalSyncProtokoll.decodeDeletionProposals(it.getValue("body").jsonObject) }
                commitPersonalActorDeletionReview(handle, proposals.associate { it.proposalId to "delete" })
            }
        }
        // A durable book plus failed metadata transaction is not another save.
        // Wait for fresh native authority/scope before retrying only that ledger.
        for ((run, pending) in personalActorCompletions.toMap()) runCatching {
            val handle = personalActorHandles[run] ?: return@runCatching
            if (!pending.ledgerReady && !pending.completed && handle.peerId == peer.device_id &&
                personalActorKeys[run] == peer.static_public && personalActorTransports[run] === channel &&
                pending.guard.validator("read", null) == true) commitPersonalActorDeletionReview(handle, pending.choices)
        }
    }

    private fun sendActorNativeAcknowledgments(expected: TelefonPeer, channel: TelefonSecureChannel, generation: Long) {
        val runs = synchronized(this) { personalActorCompletions.keys.toList() }
        for (run in runs) {
            val claim = synchronized(this) {
                val peer = safePeer()?.takeIf { it.device_id == expected.device_id && it.static_public == expected.static_public }
                val handle = personalActorHandles[run]
                val completion = personalActorCompletions[run]
                val now = android.os.SystemClock.elapsedRealtime()
                if (!serviceRunning || !storage.enabled() || peer == null || handle == null || handle.peerId != peer.device_id ||
                    completion == null || completion.completed || !completion.ledgerReady || completion.nextOwnAckAttempt > now ||
                    activeChannel !== channel || generation != pairingGeneration || personalActorTransports[run] !== channel ||
                    personalActorKeys[run] != peer.static_public) return@synchronized null
                val pending = completion.ownAcknowledgments.filter { it.string("message_id") !in personalActorDispatches }.take(32)
                if (pending.isEmpty()) return@synchronized null
                try {
                    for (wire in pending) personalActorJournal.checkCompletionSend(handle, wire)
                } catch (error: Exception) {
                    if (error.message != "actor_completion_not_ready") stopPersonalActor(handle)
                    return@synchronized null
                }
                completion.nextOwnAckAttempt = now + (1000L shl completion.ownAckAttempts.coerceAtMost(5)).coerceAtMost(30000L)
                completion.ownAckAttempts++
                personalActorDispatches.addAll(pending.map { it.string("message_id") })
                Triple(handle, completion, pending)
            } ?: continue
            val (handle, completion, frames) = claim
            try {
                for (wire in frames) {
                    // Actual encrypted I/O is outside service/book/SQLite guards.
                    // A failed/unknown flush leaves this frame uncounted, even
                    // if earlier frames in this bounded claim already succeeded.
                    channel.send(wire)
                    synchronized(this) {
                        synchronized(Ablage.SCHREIBSPERRE) {
                            check(personalActorCompletions[run] === completion && personalActorHandles[run] === handle &&
                                activeChannel === channel && generation == pairingGeneration)
                            personalActorJournal.checkCompletionSend(handle, wire)
                            completion.guard.recordSuccessfulAcknowledgmentSend(wire)
                            personalActorJournal.putCompletionControl(handle, wire)
                            completion.guard.recordPersisted(wire)
                            completion.ownAcknowledgments = completion.ownAcknowledgments.filterNot { it == wire }
                            val summary = completion.guard.summary()
                            if (summary["saved"] == summary["expected"]) {
                                personalActorJournal.finishCompletion(handle)
                                completion.completed = true
                                queue.stopActorRun(expected.device_id, run)
                            }
                        }
                    }
                }
            } finally {
                synchronized(this) { frames.forEach { personalActorDispatches.remove(it.string("message_id")) } }
            }
        }
    }

    private fun sendActorDue(expected: TelefonPeer, channel: TelefonSecureChannel, generation: Long) {
        prepareActorTerminalWork(expected, channel, generation)
        sendActorNativeAcknowledgments(expected, channel, generation)
        val entries = synchronized(this) {
            if (!serviceRunning || !storage.enabled() || activeChannel !== channel || generation != pairingGeneration ||
                personalActorTransports.values.none { it === channel }) return
            val transport = activeTransport?.first ?: return
            queue.due(expected.device_id, transport).filter { it.payload["kind"] == JsonPrimitive(PersonalSyncActor.DATA_KIND) }
        }
        for (entry in entries) {
            val run = (entry.payload["body"] as JsonObject).string("run_id")
            val handle = synchronized(this) {
                val peer = safePeer()?.takeIf { it.device_id == expected.device_id && it.static_public == expected.static_public }
                val owner = personalActorHandles[run]
                if (peer == null || owner == null || activeChannel !== channel || generation != pairingGeneration ||
                    personalActorTransports[run] !== channel || personalActorKeys[run] != peer.static_public ||
                    entry.messageId in personalActorDispatches) return@synchronized null
                val semantic = PersonalSyncActor.semanticMessage(entry.payload)
                if (semantic.string("kind") != "personal_sync.request" && !queue.scopedRequestAccepted(peer.device_id, run))
                    return@synchronized null
                val current = runCatching {
                    val completion = personalActorCompletions[run]
                    fun requireQueuedFrame() {
                        check(queue.outboxWireMessage(peer.device_id, entry.messageId) == entry.payload)
                        val policy = queue.outboxPolicy(peer.device_id, entry.messageId)
                        check(policy == "any" || policy == "wifi_only" && activeTransport?.first == TelefonTransportArt.WIFI)
                    }
                    if (completion == null) personalActorJournal.withActive(owner) { requireQueuedFrame() }
                    else {
                        check(!completion.completed)
                        requireQueuedFrame()
                        personalActorJournal.checkCompletionSend(owner, entry.payload)
                    }
                }.isSuccess
                if (!current) return@synchronized null
                personalActorDispatches.add(entry.messageId)
                owner
            } ?: continue
            try {
                // The claim is source-bound; an already claimed write can have an unknown outcome on cancel.
                channel.send(entry.payload)
                synchronized(this) {
                    runCatching {
                        if (personalActorCompletions[run] == null) personalActorJournal.withActive(handle) { queue.sent(entry.messageId, queue.attempts(entry.messageId)) }
                        else {
                            personalActorJournal.checkCompletionSend(handle, entry.payload)
                            queue.sent(entry.messageId, queue.attempts(entry.messageId))
                        }
                    }
                }
            } finally { synchronized(this) { personalActorDispatches.remove(entry.messageId) } }
        }
    }

    @Synchronized internal fun handleSessionAck(expected: TelefonPeer, payload: JsonObject, session: PersonalNoteSession,
        generation: Long, transport: TelefonTransportArt, channel: TelefonSecureChannel? = null) {
        TelefonNachrichten.validateAck(payload)
        val originalChannel = channel ?: noteSessions.entries.firstOrNull { it.value === session }?.key
        if (originalChannel != null && screenDispatch.consumeAck(originalChannel, payload)) return
        if (originalChannel != null && consumeWebcamAck(originalChannel, payload)) return
        val id = payload.string("message_id")
        val contentReport = session.outgoingContentReport
        if (contentReport?.second == id) {
            if (originalChannel == null || originalChannel !== activeChannel || noteSessions[originalChannel] !== session ||
                transport != activeTransport?.first || !sessionTransportAktuell(originalChannel, generation) ||
                payload.string("status") !in setOf("accepted", "duplicate") || payload.string("error") != "none") return
            peerEffect(expected, generation) { peer ->
                val runId = contentReport.first
                val start = queue.readConnectionContentStart(peer.device_id, runId) ?: return@peerEffect
                val completed = try {
                    empfangSchreiben {
                        queue.recordOutgoingConnectionContentReportState(sharedBinding(peer), sharedPreferences, runId, start.string("authority"), id,
                            acknowledged = true) {
                            check(session.outgoingContentReport == contentReport)
                            requireOutgoingReplyConnectionBatch(peer, originalChannel, session, runId, start)
                        }
                    }
                } catch (_: IllegalStateException) { false }
                catch (_: android.database.sqlite.SQLiteException) { false }
                if (completed) {
                    session.contentRunCompleted = true
                    storage.setPersonalSyncReport(context.getString(io.gitlab.maik3531.magnolienotes.R.string.personal_sync_vollstaendig))
                    refreshModules()
                }
            }
            return
        }
        val originalPieceAck = session.outgoingContentPieceId == id
        if (originalPieceAck || session.outgoingContentBatchId == id) {
            if (originalChannel == null || transport != activeTransport?.first || !sessionTransportAktuell(originalChannel, generation) ||
                payload.string("status") !in setOf("accepted", "duplicate") || payload.string("error") != "none") return
            peerEffect(expected, generation) { peer ->
                val frame = queue.outboxWireMessage(peer.device_id, id) ?: return@peerEffect
                val body = frame.getValue("body").jsonObject.getValue("body").jsonObject
                val runId = body.string("run_id")
                val reply = body["reply"] == JsonPrimitive(true)
                val start = queue.readConnectionContentStart(peer.device_id, runId) ?: return@peerEffect
                fun requireCurrent() {
                    val writtenId = if (originalPieceAck) session.outgoingContentPieceId else session.outgoingContentBatchId
                    check(writtenId == id)
                    if (reply) requireOutgoingReplyConnectionBatch(peer, originalChannel, session, runId, start)
                    else requireOutgoingInitialConnectionBatch(peer, originalChannel, session, runId, checkNotNull(session.outgoingContentStart))
                }
                try {
                    empfangSchreiben {
                        queue.recordOutgoingInitialConnectionFrameState(sharedBinding(peer), sharedPreferences, runId, start.string("authority"), id,
                            acknowledged = true, originalPieces = originalPieceAck, reply = reply, requireCurrent = ::requireCurrent)
                    }
                } catch (_: IllegalStateException) { }
                catch (_: android.database.sqlite.SQLiteException) { }
            }
            return
        }
        val originalWindow = session.initialContentOriginalWindow
        val originalResult = session.initialContentOriginalResult
        val resultAck = originalResult?.second == id
        val originalControl = if (resultAck) originalResult else originalWindow
        if (originalControl?.second == id) {
            if (originalChannel == null || originalChannel !== activeChannel || noteSessions[originalChannel] !== session ||
                transport != activeTransport?.first || !sessionTransportAktuell(originalChannel, generation) ||
                payload.string("status") !in setOf("accepted", "duplicate") || payload.string("error") != "none") return
            peerEffect(expected, generation) { peer ->
                val runId = originalControl.first
                val start = queue.readConnectionContentStart(peer.device_id, runId) ?: return@peerEffect
                val requestFrame = start.getValue("frame").jsonObject
                val authority = start.string("authority")
                val reply = start["ack_received"] == JsonPrimitive(true)
                fun requireCurrent() {
                    val currentControl = if (resultAck) session.initialContentOriginalResult else session.initialContentOriginalWindow
                    check(activeChannel === originalChannel && currentControl == originalControl &&
                        queue.personalRunExpiry(peer.device_id, runId) != null)
                    requireIncomingConnectionOriginalAuthority(peer, originalChannel, session, requestFrame, runId, authority, reply)
                    if (resultAck) {
                        val save = start.getValue(if (reply) "reply_save" else "initial_save").jsonObject
                        requireInitialOriginalResultBook(peer.device_id, runId, session, save, reply)
                    }
                }
                try {
                    empfangSchreiben {
                        val binding = sharedBinding(peer)
                        if (resultAck) queue.recordInitialConnectionOriginalResultState(binding, sharedPreferences, runId, authority, id, reply,
                            acknowledged = true, requireSaved = ::requireCurrent)
                        else queue.recordInitialConnectionOriginalWindowState(binding, sharedPreferences, runId, authority, id,
                            acknowledged = true, requireCurrent = ::requireCurrent)
                    }
                } catch (_: IllegalStateException) { }
                catch (_: android.database.sqlite.SQLiteException) { }
            }
            return
        }
        val contentStart = session.outgoingContentStart
        if (contentStart?.frame?.get("message_id") == JsonPrimitive(id)) {
            if (!contentStart.written || originalChannel == null || originalChannel !== activeChannel ||
                noteSessions[originalChannel] !== session || transport != activeTransport?.first ||
                !sessionTransportAktuell(originalChannel, generation) ||
                payload.string("status") !in setOf("accepted", "duplicate") || payload.string("error") != "none") return
            peerEffect(expected, generation) { peer ->
                fun requireCurrent() {
                    check(fullConnectionRequestAuthority(peer, session, contentStart.frame, outgoing = true) == contentStart.authority)
                }
                try {
                    empfangSchreiben {
                        queue.stageConnectionContentRequest(sharedBinding(peer), sharedPreferences, contentStart.frame,
                            contentStart.authority, outgoing = true, acknowledged = true, requireCurrent = ::requireCurrent)
                    }
                } catch (_: IllegalStateException) { }
                catch (_: android.database.sqlite.SQLiteException) { }
            }
            return
        }
        val queuedWire = queue.outboxWireMessage(expected.device_id, id)
        if (queuedWire?.get("kind") == JsonPrimitive(PersonalSyncProtokoll.CONNECTION_DATA_KIND)) return
        if (queuedWire?.let(PersonalSyncActor::isReservedMessage) == true) return
        if (queuedWire?.get("kind") == JsonPrimitive(SharedSyncSettings.KIND)) {
            val receipt = session.sharedSentReceipt
            if (receipt?.first != id || queuedWire["body"] != session.sharedSent ||
                originalChannel == null || noteSessions[originalChannel] !== session ||
                transport != activeTransport?.first || !sessionTransportAktuell(originalChannel, generation, establishedOnly = false)) return
            peerEffect(expected, generation) { peer ->
                val status = payload.string("status")
                val error = payload.string("error")
                if (queuedWire.long("expires_ms") <= System.currentTimeMillis()) return@peerEffect
                if (status in setOf("accepted", "duplicate") && error == "none") {
                    session.acknowledgedContentSettings = receipt.second
                }
                handleAck(peer.device_id, id, status, error)
            }
            return
        }
        val queuedReply = queue.outboxPersonalMessage(expected.device_id, id)
        val runId = (queuedReply?.get("body") as? JsonObject)?.get("run_id") as? JsonPrimitive
        if (queuedReply != null && runId != null &&
            runCatching { queue.personalRunPolicy(expected.device_id, runId.content) }.getOrNull() == "connection_only") {
            if (originalChannel == null || originalChannel !== activeChannel || noteSessions[originalChannel] !== session ||
                transport != activeTransport?.first || !sessionTransportAktuell(originalChannel, generation)) return
            peerEffect(expected, generation) { peer ->
                synchronized(Ablage.SCHREIBSPERRE) {
                    if (runCatching { connectionScopedFrame(peer, session, queuedReply) }.isFailure) return@synchronized
                    val status = payload.string("status"); val error = payload.string("error")
                    if (queue.acknowledgeConnectionInitial(peer.device_id, queuedReply, status, error)) return@synchronized
                    if (queue.acknowledgeConnectionCompletion(peer.device_id, queuedReply, status, error)) {
                        storage.setPersonalSyncReport(context.getString(io.gitlab.maik3531.magnolienotes.R.string.personal_sync_vollstaendig))
                        refreshModules()
                    }
                }
            }
            return
        }
        val policy = queue.outboxPolicy(expected.device_id, id)
        if (policy == "invalid" || transport == TelefonTransportArt.BLUETOOTH && policy == "wifi_only")
            throw TelefonProtokollFehler("WLAN-gebundene Bestätigung über Bluetooth.")
        peerEffect(expected, generation) { peer ->
            val status = payload.string("status"); val error = payload.string("error")
            queue.outboxPersonalMessage(peer.device_id, id)?.let { queued ->
                val runId = ((queued.getValue("body") as JsonObject)["run_id"] as? JsonPrimitive)?.content
                if (runId != null && queue.containsScopedRun(peer.device_id, runId)) {
                    if (queue.acknowledgeScopedRequest(peer.device_id, id, status, error)) return@peerEffect
                    if (status == "rejected" && error == "temporary_failure") return@peerEffect
                }
            }
            if (!session.acknowledgeContentScope(id, status, error)) return@peerEffect
            handleAck(peer.device_id, id, status, error)
            val sent = session.customSettingsSent
            if (sent?.get("message_id") == JsonPrimitive(id) && status in setOf("accepted", "duplicate") &&
                originalChannel != null && noteSessions[originalChannel] === session &&
                sessionTransportAktuell(originalChannel, generation))
                session.customSettingsAcknowledged = sent.getValue("body").jsonObject
        }
    }

    private fun handleAck(peerId: String, messageId: String, status: String, error: String) {
        applyDecisionAck(queue.acknowledge(peerId, messageId, status, error))
    }

    private fun applyDecisionAck(decisionAck: DeletionDecisionAck?) {
        decisionAck?.let { ack ->
            empfangSchreiben {
                when {
                    ack.state == "accepted" -> Ablage.hole(context).personalSyncDecisionAccepted(ack.decisionId)
                    ack.state == "expired" || ack.state.startsWith("terminal:") ->
                        Ablage.hole(context).personalSyncDecisionStopped(ack.decisionId, ack.state)
                }
            }
        }
    }

    private fun timeSupported(peer: TelefonPeer) = peer.remote_personal_tasks_sync_available &&
        TimeSyncProtokoll.VERSION in peer.remote_personal_tasks_sync_versions &&
        TimeSyncProtokoll.VERSION in TelefonCapabilities.phase1().getValue("personal_tasks_sync").versions

    private fun timeControlsReady(peer: TelefonPeer, session: PersonalNoteSession?) =
        peer.device_id !in timePolicyFailed && timeSupported(peer) && peer.own_device && peer.remote_own_device &&
            session?.capabilitiesReceived == true && session.grantsReceived && session.ownSettingsReceived

    private fun timeTransmissionAllowed(peer: TelefonPeer, body: JsonObject, session: PersonalNoteSession?, outgoing: Boolean): Boolean {
        if (!timeControlsReady(peer, session) || !Ablage.hole(context).bestand.value.zeiterfassung.enabled ||
            session?.timeReady(peer.personal_time_policy, peer.remote_personal_time_policy) != true) return false
        if (body["trigger"] == JsonPrimitive("auto_wifi")) {
            if (activeTransport?.first != TelefonTransportArt.WIFI) return false
            val common = commonValues(peer)
            if (common != null) {
                val channel = activeChannel ?: return false
                if (noteSessions[channel] !== session || !sessionTransportAktuell(channel, pairingGeneration) ||
                    common["auto_mode"] != JsonPrimitive("wifi") || common["time_enabled"] != JsonPrimitive(true) ||
                    !noteModeReady(peer, session)) return false
            }
        }
        return TimeSyncProtokoll.allowed(body, if (outgoing) peer.remote_personal_time_policy else peer.personal_time_policy,
            if (outgoing) peer.personal_time_policy else peer.remote_personal_time_policy,
            true, true, true, listOf(7), listOf(7))
    }

    private fun saveTimePolicy(peer: TelefonPeer, local: JsonObject?, remote: JsonObject?): TelefonPeer {
        local?.let(TimeSyncProtokoll::settings); remote?.let(TimeSyncProtokoll::settings)
        val next = peer.copy(personal_time_policy = local, remote_personal_time_policy = remote)
        try {
            storage.savePeer(next)
            if (local != peer.personal_time_policy || remote != peer.remote_personal_time_policy ||
                local?.get("enabled") == JsonPrimitive(false) || remote?.get("enabled") == JsonPrimitive(false)) {
                queue.removeKind(peer.device_id, TimeSyncProtokoll.REQUEST)
                queue.removeKind(peer.device_id, TimeSyncProtokoll.BATCH)
            }
            if (local != peer.personal_time_policy) queue.removeKind(peer.device_id, TimeSyncProtokoll.SETTINGS)
            timePolicyFailed.remove(peer.device_id)
        } catch (error: Exception) { timePolicyFailed.add(peer.device_id); throw error }
        return next
    }

    private fun queueTimeSettings(peer: TelefonPeer, session: PersonalNoteSession?) {
        if (!timeControlsReady(peer, session)) return
        commonValues(peer)?.let { values ->
            val enabled = values["time_enabled"] == JsonPrimitive(true) && Ablage.hole(context).bestand.value.zeiterfassung.enabled
            if (peer.personal_time_policy?.get("enabled") != JsonPrimitive(enabled)) {
                val updated = saveTimePolicy(peer, TimeSyncProtokoll.newSettings(enabled,
                    (peer.personal_time_policy?.long("revision") ?: 0) + 1), peer.remote_personal_time_policy)
                return queueTimeSettings(updated, session)
            }
        }
        val current = if (peer.personal_time_policy == null) saveTimePolicy(peer,
            TimeSyncProtokoll.newSettings(peer.own_device && Ablage.hole(context).bestand.value.zeiterfassung.enabled), peer.remote_personal_time_policy) else peer
        val local = current.personal_time_policy!!
        if (session?.timeSent != local && !queue.hasKind(peer.device_id, TimeSyncProtokoll.SETTINGS))
            queue.queue(peer.device_id, TimeSyncProtokoll.SETTINGS, local, 86_400_000)
    }

    private fun pauseTime(peer: TelefonPeer): TelefonPeer {
        val local = peer.personal_time_policy
        val next = if (local == null) peer else saveTimePolicy(peer,
            TimeSyncProtokoll.newSettings(false, local.long("revision") + 1), peer.remote_personal_time_policy)
        TimeSyncProtokoll.KINDS.forEach { queue.removeKind(peer.device_id, it) }
        return next
    }

    @Synchronized fun setTimeSync(enabled: Boolean) {
        val peer = safePeer() ?: throw TelefonProtokollFehler("Kein eigener Rechner gekoppelt.")
        check(!enabled || timeSupported(peer) && peer.own_device && Ablage.hole(context).bestand.value.zeiterfassung.enabled)
        val local = peer.personal_time_policy
        if (local?.get("enabled") == JsonPrimitive(enabled) && peer.device_id !in timePolicyFailed) return
        saveTimePolicy(peer, TimeSyncProtokoll.newSettings(enabled, (local?.long("revision") ?: 0) + 1), peer.remote_personal_time_policy)
        modulesChanged()
    }

    @Synchronized fun pauseTimeSync() {
        val peers = storage.peers().all()
        if (peers.none { it.personal_time_policy != null }) return
        closeTransport()
        val ids = peers.map { it.device_id }
        timePolicyFailed.addAll(ids)
        storage.revokeTimeSync()
        for (id in ids) TimeSyncProtokoll.KINDS.forEach { queue.removeKind(id, it) }
        noteSessions.values.forEach { it.timeSent = null; it.timeReceived = null; it.timeSnapshot = null }
        timePolicyFailed.removeAll(ids.toSet())
        refreshModules()
    }

    @Synchronized fun enableOwnDeviceTimeSync() {
        if (!Ablage.hole(context).bestand.value.zeiterfassung.enabled) return
        val ids = storage.enableOwnDeviceTimeSync()
        for (id in ids) {
            TimeSyncProtokoll.KINDS.forEach { queue.removeKind(id, it) }
            timePolicyFailed.remove(id)
        }
        noteSessions.values.forEach { it.timeSent = null; it.timeSnapshot = null }
        modulesChanged()
    }

    private fun queueTimeSnapshot(peer: TelefonPeer, trigger: String): Boolean {
        val local = peer.personal_time_policy ?: return false
        val remote = peer.remote_personal_time_policy ?: return false
        if (!timeSupported(peer) || !peer.own_device || !peer.remote_own_device ||
            local["enabled"] != JsonPrimitive(true) || remote["enabled"] != JsonPrimitive(true)) return false
        if (trigger == "auto_wifi" && activeTransport?.first != TelefonTransportArt.WIFI) return false
        val state = Ablage.hole(context).bestand.value.zeiterfassung
        if (!state.enabled) return false
        val packets = TimeSyncProtokoll.batches(local, remote, state.entries.filterNot { it.deleted }, trigger)
        for (body in packets) queue.queue(peer.device_id, TimeSyncProtokoll.BATCH, body, 86_400_000,
            transportPolicy = if (trigger == "auto_wifi") "wifi_only" else "any")
        return true
    }

    private fun requestTimeSync(trigger: String): Boolean {
        val peer = safePeer() ?: return false
        if (!queueTimeSnapshot(peer, trigger)) return false
        queue.removeKind(peer.device_id, TimeSyncProtokoll.REQUEST)
        queue.queue(peer.device_id, TimeSyncProtokoll.REQUEST,
            TimeSyncProtokoll.request(peer.personal_time_policy!!, peer.remote_personal_time_policy!!, trigger), 86_400_000,
            transportPolicy = if (trigger == "auto_wifi") "wifi_only" else "any")
        return true
    }

    private fun queueAutomaticTime(peer: TelefonPeer, session: PersonalNoteSession?) {
        if (!automaticWifi(peer) || activeTransport?.first != TelefonTransportArt.WIFI || session == null) return
        val local = peer.personal_time_policy ?: return
        val remote = peer.remote_personal_time_policy ?: return
        val header = TimeSyncProtokoll.request(local, remote, "auto_wifi")
        if (!timeTransmissionAllowed(peer, header, session, outgoing = true)) return
        runCatching {
            val entries = Ablage.hole(context).bestand.value.zeiterfassung.entries.filterNot { it.deleted }
            val snapshot = JsonObject(header + ("entries" to TimeSyncProtokoll.encodeRecords(entries)))
            val digest = java.util.Base64.getEncoder().encodeToString(java.security.MessageDigest.getInstance("SHA-256")
                .digest(TelefonKanonisch.bytes(snapshot)))
            if (digest != session.timeSnapshot && requestTimeSync("auto_wifi")) session.timeSnapshot = digest
        }.onFailure { _state.value = _state.value.copy(error = it.message.orEmpty()) }
    }

    private fun customSupported(peer: TelefonPeer) = peer.remote_personal_tasks_sync_available && 4 in peer.remote_personal_tasks_sync_versions &&
        4 in TelefonCapabilities.phase1().getValue("personal_tasks_sync").versions

    @Synchronized private fun refreshCustomAuthorization() {
        val ablage = Ablage.hole(context)
        val peer = safePeer() ?: run {
            ablage.personalCustomChange { pruefeEmpfang(); it.copy(active = false) }
            Erinnerung.customNeuStellen(context)
            return
        }
        var initial = false
        ablage.personalCustomChange { old ->
            pruefeEmpfang()
            var state = PersonalCustom.bind(old, peer.device_id + ":" + peer.static_public)
            if (customSupported(peer) && state.local == null) {
                initial = true
                state = state.copy(local = customSettings(false, 1))
            }
            commonValues(peer)?.let { values ->
                val enabled = values["custom_enabled"] == JsonPrimitive(true)
                if (customSupported(peer) && state.local?.get("enabled") != JsonPrimitive(enabled)) {
                    initial = true
                    state = state.copy(local = customSettings(enabled, (state.local?.long("revision") ?: 0) + 1))
                }
            }
            state.copy(active = customSupported(peer) && PersonalDesktopFeatures.customAvailable(peer) && peer.own_device && peer.remote_own_device)
        }
        if (initial) queue.queue(peer.device_id, "personal_sync.custom_settings", ablage.bestand.value.personalCustom.local!!, 86_400_000)
        Erinnerung.customNeuStellen(context)
    }

    private fun customSettings(enabled: Boolean, revision: Long): JsonObject {
        check(revision in 1..9_007_199_254_740_991L)
        return buildJsonObject {
            put("format", JsonPrimitive(4)); put("scope", JsonPrimitive("custom")); put("enabled", JsonPrimitive(enabled))
            put("revision", JsonPrimitive(revision)); put("epoch", JsonPrimitive(UUID.randomUUID().toString()))
        }
    }

    @Synchronized fun setCustomSync(enabled: Boolean) {
        val peer = safePeer() ?: return
        check(customSupported(peer))
        refreshCustomAuthorization()
        val ablage = Ablage.hole(context)
        ablage.personalCustomChange { state -> state.copy(local = customSettings(enabled,
            (state.local?.get("revision")?.jsonPrimitive?.long ?: 0) + 1)) }
        queue.removeKind(peer.device_id, "personal_sync.custom_request")
        queue.removeKind(peer.device_id, "personal_sync.custom_settings")
        queue.queue(peer.device_id, "personal_sync.custom_settings", ablage.bestand.value.personalCustom.local!!, 86_400_000)
        Erinnerung.customNeuStellen(context)
        refreshModules()
    }

    @Synchronized private fun pauseCustom() {
        Ablage.hole(context).personalCustomChange { state -> state.copy(active = false,
            local = state.local?.let { customSettings(false, it.getValue("revision").jsonPrimitive.long + 1) }) }
        safePeer()?.let { peer ->
            queue.removeKind(peer.device_id, "personal_sync.custom_request")
            queue.removeKind(peer.device_id, "personal_sync.custom_settings")
            if (customSupported(peer)) Ablage.hole(context).bestand.value.personalCustom.local?.let {
                queue.queue(peer.device_id, "personal_sync.custom_settings", it, 86_400_000) }
        }
        Erinnerung.customNeuStellen(context)
    }

    private fun customTransmissionAllowed(peer: TelefonPeer, kind: String, body: JsonObject): Boolean {
        if (!customSupported(peer)) return false
        val state = Ablage.hole(context).bestand.value.personalCustom
        if (state.owner != peer.device_id + ":" + peer.static_public) return false
        if (kind == "personal_sync.custom_settings") return state.local == body
        return state.active && PersonalSyncProtokoll.customScopeAllowed(state.remote, state.local,
            listOf(4), listOf(4), peer.remote_own_device, peer.own_device,
            body.string("sender_epoch"), body.string("receiver_epoch"), body.long("sender_revision"), body.long("receiver_revision"))
    }

    private fun customRequest(peer: TelefonPeer, trigger: String): JsonObject? {
        val state = Ablage.hole(context).bestand.value.personalCustom
        val local = state.local ?: return null
        val remote = state.remote ?: return null
        val body = buildJsonObject {
            put("format", JsonPrimitive(4)); put("trigger", JsonPrimitive(trigger))
            put("sender_epoch", local.getValue("epoch")); put("receiver_epoch", remote.getValue("epoch"))
            put("sender_revision", local.getValue("revision")); put("receiver_revision", remote.getValue("revision"))
        }
        return body.takeIf { customTransmissionAllowed(peer, "personal_sync.custom_request", it) }
    }

    private fun queueCustomRequest(peer: TelefonPeer, trigger: String, body: JsonObject): JsonObject {
        queue.removeKind(peer.device_id, "personal_sync.custom_request")
        return queue.queue(peer.device_id, "personal_sync.custom_request", body, 86_400_000,
            transportPolicy = if (trigger == "auto_wifi") "wifi_only" else "any")
    }

    private fun automaticCustomWifiBody(peer: TelefonPeer, channel: TelefonSecureChannel, generation: Long): JsonObject? {
        val session = noteSessions[channel] ?: return null
        if (!sessionTransportAktuell(channel, generation) || activeTransport?.first != TelefonTransportArt.WIFI ||
            !noteModeReady(peer, session)) return null
        val common = commonValues(peer) ?: return null
        if (common["auto_mode"] != JsonPrimitive("wifi") || common["custom_enabled"] != JsonPrimitive(true) ||
            !PersonalDesktopFeatures.customAvailable(peer)) return null
        val scope = Ablage.hole(context).bestand.value.personalCustom
        if (scope.local == null || scope.local != session.customSettingsAcknowledged ||
            scope.remote == null || scope.remote != session.customSettingsReceived) return null
        return customRequest(peer, "auto_wifi")
    }

    private fun queueAutomaticCustomWifi(peer: TelefonPeer, channel: TelefonSecureChannel, generation: Long) {
        val session = noteSessions[channel] ?: return
        if (session.automaticCustomRequestId != null || queue.hasKind(peer.device_id, "personal_sync.custom_settings")) return
        val body = automaticCustomWifiBody(peer, channel, generation) ?: return
        session.automaticCustomRequestId = queueCustomRequest(peer, "auto_wifi", body).string("message_id")
    }

    @Synchronized private fun requestCustom(trigger: String): Boolean {
        val peer = safePeer() ?: return false
        refreshCustomAuthorization()
        val body = customRequest(peer, trigger) ?: return false
        queueCustomRequest(peer, trigger, body)
        return true
    }

    @Synchronized fun customDeletionDecision(id: String, revision: Long, delete: Boolean) {
        refreshCustomAuthorization()
        Ablage.hole(context).personalCustomChange { PersonalCustom.decide(it, id, revision, delete) }
        Erinnerung.customNeuStellen(context)
    }

    @Synchronized private fun ensureControlMessages(initial: TelefonPeer): TelefonPeer {
        var peer = peerEffect(initial, pairingGeneration) { it }
        if (!queue.hasKind(peer.device_id, "capabilities.update")) {
            peer = peer.copy(capabilities_revision = peer.capabilities_revision + 1); storage.savePeer(peer)
            val notifications = TelefonModulStatus.notifications(context)
            val dialRequest = TelefonModulStatus.dialRequest(context)
            val dialPermission = TelefonModulStatus.dialPermissions(context)
            val incomingCalls = TelefonModulStatus.dialResolvable(context) && storage.incomingCallsEnabled() && context.checkSelfPermission(
                android.Manifest.permission.READ_PHONE_STATE) == android.content.pm.PackageManager.PERMISSION_GRANTED
            val callState = incomingCalls || dialRequest
            val incomingNumber = incomingCalls && storage.incomingNumberEnabled() && context.checkSelfPermission(
                android.Manifest.permission.READ_CALL_LOG) == android.content.pm.PackageManager.PERMISSION_GRANTED
            val answerCalls = incomingCalls && storage.answerCallsEnabled() && context.checkSelfPermission(
                android.Manifest.permission.ANSWER_PHONE_CALLS) == android.content.pm.PackageManager.PERMISSION_GRANTED &&
                TelefonModulStatus.telephony(context) && context.getSystemService(android.telecom.TelecomManager::class.java) != null
            val endCalls = callState && (storage.answerCallsEnabled() || dialRequest) && context.checkSelfPermission(
                android.Manifest.permission.ANSWER_PHONE_CALLS) == android.content.pm.PackageManager.PERMISSION_GRANTED &&
                Build.VERSION.SDK_INT >= 28 && TelefonModulStatus.telephony(context) &&
                context.getSystemService(android.telecom.TelecomManager::class.java) != null
            queue.queue(peer.device_id, "capabilities.update", TelefonNachrichten.capabilities(peer.capabilities_revision,
                TelefonCapabilities.phase1(notifications, dialRequest, TelefonModulStatus.dialResolvable(context),
                    dialPermission, callState, incomingNumber, answerCalls, endCalls,
                    identifiers = peer.own_device && peer.identifier_sharing_enabled && identifierPermissionMask() and 1 != 0,
                    contactRead = peer.own_device && peer.remote_own_device && peer.contacts_read_enabled && ContactReadAndroid(context).permission(),
                    contactGroupsWrite = peer.contact_groups_write_enabled && contactGroupWriter.permission(),
                    contactValuesWrite = contactValueWritesEnabled && peer.contacts_write_enabled && contactValueWriter.permission(),
                     contactGroupTitlesWrite = contactGroupTitleWritesEnabled && peer.contacts_write_enabled && contactGroupTitleWriter.permission(),
                      fileHandlersReady = nativeGalleryHandlersReady, videoHandlersReady = nativeGalleryVideoHandlersReady)), 86_400_000)
        }
        if (!queue.hasKind(peer.device_id, "grants.update")) {
            peer = peer.copy(grants_revision = peer.grants_revision + 1); storage.savePeer(peer)
            queue.queue(peer.device_id, "grants.update", TelefonNachrichten.grants(peer.grants_revision,
                TelefonModulStatus.notifications(context), TelefonModulStatus.dialRequest(context),
                storage.incomingCallsEnabled() || storage.dialRequestEnabled(), storage.incomingNumberEnabled(), storage.answerCallsEnabled(),
                storage.answerCallsEnabled(), storage.personalOwnDevice() && storage.personalNotesEnabled(),
                storage.personalOwnDevice() && storage.personalTasksEnabled(),
                storage.personalOwnDevice() && storage.personalDeletionsEnabled()), 86_400_000)
        }
        return peer
    }

    @Synchronized private fun enqueuePersonalSync(expected: TelefonPeer, trigger: String, correlatedRunId: String? = null,
                                                actorRun: Boolean = false): Boolean {
        if (actorRun) require(correlatedRunId != null && trigger == "manual") { "Actor content requires a correlated manual run" }
        if (correlatedRunId != null) {
            require(trigger == "manual")
            PersonalSyncActor.start(correlatedRunId)
        }
        val peer = peerEffect(expected, pairingGeneration) { it }
        if (!peer.own_device || !peer.remote_own_device) throw TelefonProtokollFehler("Eigenes Gerät ist nicht beidseitig bestätigt.")
        val connection = trigger == PersonalAutoSync.CONNECTION
        if (usesScopedContent(peer)) {
            require(trigger in PersonalAutoSync.TRIGGERS)
            check(peer.personal_notes_sync_granted && peer.remote_personal_notes_sync_granted &&
                peer.personal_tasks_sync_granted && peer.remote_personal_tasks_sync_granted)
            val channel = if (connection) checkNotNull(activeChannel).also {
                check(sessionTransportAktuell(it, pairingGeneration) &&
                    PersonalAutoSync.supported(peer, sharedLocalCapabilities()) &&
                    commonValues(peer)?.get("auto_mode") == JsonPrimitive("connection"))
            } else null
            if (pendingScopedSync?.let { it.deviceId == peer.device_id && it.publicKey == peer.static_public &&
                    android.os.SystemClock.elapsedRealtime() < it.deadline } == true) return false
            pendingScopedSync = ScopedSyncIntent(peer.device_id, peer.static_public, trigger,
                android.os.SystemClock.elapsedRealtime() + 60000, correlatedRunId, actorRun, channel)
            return true
        }
        require(!connection) { "Connection synchronization requires an agreed phone collection." }
        val modules = buildList { if (peer.personal_notes_sync_granted && peer.remote_personal_notes_sync_granted) add("notes")
            if (peer.personal_tasks_sync_granted && peer.remote_personal_tasks_sync_granted) add("tasks") }
        if (modules.isEmpty()) throw TelefonProtokollFehler("Keine beidseitige Personal-Sync-Freigabe.")
        if (trigger == "auto_wifi" && queue.hasActiveAutoRun(peer.device_id)) return false
        val runId = correlatedRunId ?: UUID.randomUUID().toString()
        val format = negotiatedPersonalFormat(peer, modules)
        val request = buildJsonObject {
            put("format", JsonPrimitive(format)); put("run_id", JsonPrimitive(runId)); put("trigger", JsonPrimitive(trigger))
            put("modules", JsonArray(modules.map(::JsonPrimitive)))
        }
        val requestMessage = TelefonNachrichten.message("personal_sync.request", request, 3_600_000)
        val automatic = trigger == "auto_wifi"
        if (!automatic) queue.rememberPersonalRun(peer.device_id, request, requestMessage.long("expires_ms"), actorRun = actorRun)
        if (format >= 2) {
            val snapshot = Ablage.hole(context).personalSyncSnapshotMitAnhaengen(modules.toSet(), format)
            val batches = buildSnapshotBatches(runId, snapshot.records, false, format).first
            val aggregate = batches.first().string("records_hash")
            val advertised = batches.flatMap(PersonalSyncProtokoll::decodeBatch).filter { it.kind == "note" }
                .flatMap { (it.value["attachments"] as? JsonArray).orEmpty() }
                .map { (it as JsonObject).string("sha256") }.toSet()
            val attachments = snapshot.attachments.filterKeys(advertised::contains).map { (hash, attachment) -> Triple(hash,
                (attachment.descriptor["mime"] as JsonPrimitive).content, attachment.bytes) }
            val attachmentExpiresMs = System.currentTimeMillis() + 86_400_000
            if (automatic) {
                queue.queueInitialAutoRun(peer.device_id, requestMessage, batches, attachments, attachmentExpiresMs)
            } else {
                val policy = queue.personalRunPolicy(peer.device_id, runId)
                    ?: throw TelefonProtokollFehler("Personal-Sync-Policy fehlt.")
                queue.queueFormat2Direction(peer.device_id, runId, false, aggregate, null, batches,
                    attachments, policy, attachmentExpiresMs)
                queue.queuePrepared(peer.device_id, requestMessage, policy)
            }
        } else if (automatic) {
            val records = Ablage.hole(context).personalSyncSnapshot(modules.toSet())
            queue.queueInitialAutoRun(peer.device_id, requestMessage, buildSnapshotBatches(runId, records, false, 1).first)
        } else {
            queue.queuePrepared(peer.device_id, requestMessage, queue.personalRunPolicy(peer.device_id, runId)
                ?: throw TelefonProtokollFehler("Personal-Sync-Policy fehlt."))
            val records = Ablage.hole(context).personalSyncSnapshot(modules.toSet())
            queueSnapshotRecords(peer, runId, records, false, 1)
        }
        if (peer.personal_deletions_sync_granted && peer.remote_personal_deletions_sync_granted) {
            val proposals = PersonalSync.proposals(Ablage.hole(context).bestand.value, peer.device_id).filter {
                it.kind == "task" || !PersonalNoteMode.importing(peer.personal_note_policy, peer.remote_personal_note_policy)
            }
            proposals.chunked(32).forEachIndexed { index, chunk ->
                queue.queue(peer.device_id, "personal_sync.deletion_proposals", buildJsonObject {
                    put("format", JsonPrimitive(1)); put("run_id", JsonPrimitive(runId))
                    put("proposal_batch_id", JsonPrimitive(UUID.randomUUID().toString())); put("sequence", JsonPrimitive(index))
                    put("last", JsonPrimitive(index == proposals.chunked(32).lastIndex))
                    put("proposals", JsonArray(chunk.map { proposal -> buildJsonObject {
                        put("proposal_id", JsonPrimitive(proposal.proposal_id)); put("kind", JsonPrimitive(proposal.kind))
                        put("id", JsonPrimitive(proposal.id)); put("parent_id", JsonPrimitive(proposal.parent_id))
                        put("clock", JsonArray(proposal.clock.map { buildJsonObject {
                            put("actor_id", JsonPrimitive(it.actor_id)); put("counter", JsonPrimitive(it.counter)) } }))
                        put("prior_hash", JsonPrimitive(proposal.prior_hash)); put("deleted_ms", JsonPrimitive(proposal.deleted_ms))
                        put("label", JsonPrimitive(proposal.label.replace(Regex("[\\x00-\\x1f\\x7f]"), " ").take(120)))
                    } }))
                }, 86_400_000, transportPolicy = queue.personalRunPolicy(peer.device_id, runId)
                    ?: throw TelefonProtokollFehler("Personal-Sync-Policy fehlt."))
            }
        }
        return true
    }

    private fun queueSnapshotRecords(peer: TelefonPeer, runId: String,
                                     records: List<io.gitlab.maik3531.magnolienotes.daten.PersonalSyncRecord>, reply: Boolean,
                                     format: Int = 1): Int {
        val result = buildSnapshotBatches(runId, records, reply, format)
        result.first.forEach { body ->
            queue.queue(peer.device_id, "personal_sync.batch", body, 86_400_000,
                transportPolicy = queue.personalRunPolicy(peer.device_id, runId)
                    ?: throw TelefonProtokollFehler("Personal-Sync-Policy fehlt."))
        }
        return result.second
    }

    private fun buildSnapshotBatches(runId: String,
                                     records: List<io.gitlab.maik3531.magnolienotes.daten.PersonalSyncRecord>,
                                     reply: Boolean, format: Int = 1): Pair<List<JsonObject>, Int> {
        val placeholder = "0".repeat(64)
        val chunks = mutableListOf<List<io.gitlab.maik3531.magnolienotes.daten.PersonalSyncRecord>>()
        var current = mutableListOf<io.gitlab.maik3531.magnolienotes.daten.PersonalSyncRecord>()
        var oversized = 0
        for (record in records) {
            if (runCatching { PersonalSyncProtokoll.decodeBatch(PersonalSyncProtokoll.batch(
                    runId, listOf(record), 0, true, reply, format, placeholder)) }.isFailure) {
                oversized++
                continue
            }
            val candidate = current + record
            if (candidate.size > 32 || TelefonKanonisch.bytes(PersonalSyncProtokoll.batch(
                    runId, candidate, chunks.size, false, reply, format, placeholder)).size > 192 * 1024) {
                if (current.isNotEmpty()) chunks += current.toList()
                current = mutableListOf(record)
                if (TelefonKanonisch.bytes(PersonalSyncProtokoll.batch(
                        runId, current, chunks.size, false, reply, format, placeholder)).size > 192 * 1024) {
                    current.clear(); oversized++
                }
            } else current.add(record)
        }
        if (current.isNotEmpty()) chunks += current
        if (chunks.isEmpty()) chunks.add(emptyList())
        val aggregate = if (format >= 2) PersonalSync.recordsHash(chunks.flatten()) else ""
        return chunks.mapIndexed { index, chunk ->
            PersonalSyncProtokoll.batch(runId, chunk, index, index == chunks.lastIndex, reply, format, aggregate)
        } to oversized
    }

    private fun proofObject(type: String, side: String, transcript: String, proof: ByteArray) = buildJsonObject {
        put("p", JsonPrimitive(TelefonParameter.PROTOKOLL)); put("type", JsonPrimitive(type)); put("side", JsonPrimitive(side))
        put("transcript", JsonPrimitive(transcript)); put("proof", JsonPrimitive(TelefonKrypto.b64(proof)))
    }

    private fun checkProof(objectValue: JsonObject, type: String, side: String, material: PaarungsMaterial, label: String) {
        requireExact(objectValue, setOf("p", "type", "side", "transcript", "proof"))
        val expected = TelefonKrypto.beweis(material, label, side)
        if (objectValue.string("p") != TelefonParameter.PROTOKOLL || objectValue.string("type") != type ||
            objectValue.string("side") != side || objectValue.string("transcript") != TelefonKrypto.b64(material.transcript) ||
            !java.security.MessageDigest.isEqual(expected, TelefonKrypto.b64(objectValue.string("proof"), 32)))
            throw TelefonProtokollFehler("Ungültiger Pairing-Beweis.")
    }

    private fun requireExact(objectValue: JsonObject, fields: Set<String>) {
        if (objectValue.keys != fields) throw TelefonProtokollFehler("Unerwartetes Pairing-Schema.")
    }
    private fun JsonObject.number(name: String) = (getValue(name) as? JsonPrimitive)?.takeIf { !it.isString }?.content?.toIntOrNull()
        ?: throw TelefonProtokollFehler("Falscher Feldtyp: $name")
    private fun safePeer() = runCatching { storage.peers().peer }.getOrNull()
    private fun samePairingPeer(actual: TelefonPeer?, expected: TelefonPeer?) =
        if (expected == null) actual == null else actual?.device_id == expected.device_id && actual.static_public == expected.static_public
    private fun savedComputers() = runCatching { storage.peers().all() }.getOrDefault(emptyList())

    private data class PendingPairing(val socket: TelefonRoehre, val response: JsonObject, val material: PaarungsMaterial,
        val staticPrivate: ByteArray, val ephemeralPrivate: ByteArray, val host: String, val bluetoothAddress: String = "",
        val generation: Long = 0, val previousPeer: TelefonPeer? = null) {
        fun close() { runCatching { socket.close() }; material.schluessel.fill(0); staticPrivate.fill(0); ephemeralPrivate.fill(0) }
    }

    companion object {
        @Volatile private var instance: TelefonWerk? = null
        fun get(context: Context) = instance ?: synchronized(this) {
            instance ?: TelefonWerk(context.applicationContext, TelefonAblage.get(context)).also { instance = it }
        }
    }
}
