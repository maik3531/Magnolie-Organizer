package io.gitlab.maik3531.magnolienotes.telefon

import android.os.Build
import io.gitlab.maik3531.magnolienotes.BuildConfig
import kotlinx.serialization.EncodeDefault
import kotlinx.serialization.ExperimentalSerializationApi
import kotlinx.serialization.Serializable
import kotlinx.serialization.json.JsonObject

@Serializable
data class TelefonIdentitaet(
    val storage_version: Int = 1,
    val device_id: String,
    val role: String = "phone",
    val display_name: String,
    val static_public: String,
    val wrapped_private: String
)

@Serializable
data class TelefonPeer(
    val device_id: String,
    val display_name: String,
    val static_public: String,
    val state: String = "paired",
    val capabilities_revision: Long = 0,
    val grants_revision: Long = 0,
    val remote_capabilities_revision: Long = 0,
    val remote_grants_revision: Long = 0,
    val device_status_granted: Boolean = true,
    val remote_device_status_granted: Boolean = true,
    val remote_device_status_available: Boolean = false,
    val remote_device_status_versions: List<Int> = listOf(1),
    val identifier_sharing_enabled: Boolean = false,
    val identifier_permission_mask: Int = 0,
    val contacts_read_enabled: Boolean = false,
    val contact_groups_write_enabled: Boolean = false,
    val remote_dial_request_granted: Boolean = false,
    val remote_dial_request_available: Boolean = false,
    val remote_dial_request_versions: List<Int> = listOf(1),
    val remote_answer_call_granted: Boolean = false,
    val remote_answer_call_available: Boolean = false,
    val remote_incoming_call_state_granted: Boolean = false,
    val remote_incoming_call_number_granted: Boolean = false,
    val remote_end_call_granted: Boolean = false,
    val remote_end_call_available: Boolean = false,
    val own_device: Boolean = false,
    val remote_own_device: Boolean = false,
    val personal_notes_sync_granted: Boolean = false,
    val personal_tasks_sync_granted: Boolean = false,
    val personal_deletions_sync_granted: Boolean = false,
    val remote_personal_notes_sync_granted: Boolean = false,
    val remote_personal_notes_sync_versions: List<Int> = listOf(1),
    val remote_personal_notes_sync_available: Boolean = false,
    val remote_personal_tasks_sync_granted: Boolean = false,
    val remote_personal_tasks_sync_versions: List<Int> = listOf(1),
    val remote_personal_tasks_sync_available: Boolean = false,
    val remote_personal_deletions_sync_granted: Boolean = false,
    val last_host: String = "",
    val last_contact_ms: Long = 0,
    val bluetooth_address: String = "",
    val bluetooth_inbound: Boolean = false,
    val pending_finish: String = "",
    val pending_finish_expires_ms: Long = 0,
    val saved_auto_wifi: Boolean = false,
    val saved_bluetooth: Boolean = false,
    val personal_note_policy: JsonObject? = null,
    val remote_personal_note_policy: JsonObject? = null,
    val remote_desktop_features: JsonObject? = null,
    val personal_time_policy: JsonObject? = null,
    val remote_personal_time_policy: JsonObject? = null,
    val contacts_write_enabled: Boolean = contact_groups_write_enabled,
    // Local protected relationship generation, never wire consent or OS READ.
    // Legacy records stay empty; loading them must not create/revive file grants.
    val file_pairing_epoch: String = "",
    @OptIn(ExperimentalSerializationApi::class)
    @EncodeDefault(EncodeDefault.Mode.NEVER)
    val pending_finish_clock: TelefonPairFinishClock? = null,
) {
    init { require(file_pairing_epoch.isEmpty() || Regex("[0-9a-f]{64}").matches(file_pairing_epoch)) }

    internal fun pendingFinishCurrent(boot: String, elapsed: Long, wall: Long): Boolean =
        state == "paired_unverified" && (pending_finish_clock?.let {
            it.boot == boot && elapsed >= it.started_ms && elapsed - it.started_ms < TelefonPairFinishClock.WINDOW_MS
        } ?: (wall < pending_finish_expires_ms))

    internal fun completePairing(): TelefonPeer =
        copy(state = "paired", pending_finish = "", pending_finish_expires_ms = 0, pending_finish_clock = null)
}

@Serializable
data class TelefonPairFinishClock(val boot: String, val started_ms: Long) {
    init { require(boot.isNotBlank() && started_ms >= 0) }
    internal companion object { const val WINDOW_MS = 600_000L }
}

/** Local only. No defaults on persisted identifiers: decoding must never mint authority. */
@Serializable
data class OrdinaryGeneration(val key: String, val pairing: String, val notes: String, val tasks: String) {
    init {
        listOf(pairing, notes, tasks).forEach { TelefonNachrichten.uuid4(it) }
        require(setOf(pairing, notes, tasks).size == 3)
    }

    fun prefix(task: Boolean) = "$pairing:${if (task) tasks else notes}:"
    fun invalidate(dropNotes: Boolean, dropTasks: Boolean) = copy(
        notes = if (dropNotes) fresh() else notes, tasks = if (dropTasks) fresh() else tasks)

    companion object {
        private fun fresh() = java.util.UUID.randomUUID().toString()
        fun create(peer: TelefonPeer) = OrdinaryGeneration(peer.static_public, fresh(), fresh(), fresh())
    }
}

@Serializable
data class TelefonBestand(val storage_version: Int = 1, val peer: TelefonPeer? = null,
                         val other_peers: List<TelefonPeer> = emptyList(),
                         @OptIn(ExperimentalSerializationApi::class)
                         @EncodeDefault(EncodeDefault.Mode.NEVER)
                         val deletion_generations: Map<String, OrdinaryGeneration> = emptyMap()) {
    fun all(): List<TelefonPeer> = listOfNotNull(peer) + other_peers

    fun validated(): TelefonBestand = also {
        require(storage_version == 1 && all().map { it.device_id }.distinct().size == all().size)
    }

    fun remember(value: TelefonPeer?): TelefonBestand {
        validated()
        val previous = value?.let { next -> all().firstOrNull { it.device_id == next.device_id } }
        require(previous == null || previous.static_public == value?.static_public)
        val saved = if (value == null) other_peers else all().filterNot { it.device_id == value.device_id }
        val generations = deletion_generations.toMutableMap()
        if (value == null) peer?.let { generations.remove(it.device_id) }
        else if (previous == null || value.state != "paired" || previous.state != "paired" ||
            previous.file_pairing_epoch != value.file_pairing_epoch) {
            generations.remove(value.device_id)
        } else generations[value.device_id]?.let { old ->
            val both = previous.own_device && !value.own_device || previous.remote_own_device && !value.remote_own_device ||
                previous.personal_deletions_sync_granted && !value.personal_deletions_sync_granted ||
                previous.remote_personal_deletions_sync_granted && !value.remote_personal_deletions_sync_granted
            generations[value.device_id] = old.invalidate(
                both || previous.personal_notes_sync_granted && !value.personal_notes_sync_granted ||
                    previous.remote_personal_notes_sync_granted && !value.remote_personal_notes_sync_granted ||
                    PersonalNoteMode.importing(previous.personal_note_policy, previous.remote_personal_note_policy) !=
                    PersonalNoteMode.importing(value.personal_note_policy, value.remote_personal_note_policy),
                both || previous.personal_tasks_sync_granted && !value.personal_tasks_sync_granted ||
                    previous.remote_personal_tasks_sync_granted && !value.remote_personal_tasks_sync_granted)
        }
        return copy(peer = value, other_peers = saved, deletion_generations = generations).validated()
    }

    fun select(id: String?): TelefonBestand {
        validated()
        val selected = id?.let { wanted -> all().first { it.device_id == wanted } }
        return copy(peer = selected, other_peers = all().filterNot { it.device_id == id }).validated()
    }
}

data class GefundenerDesktop(
    val deviceId: String,
    val name: String,
    val host: String,
    val token: String,
    val port: Int = TelefonParameter.PORT,
    val localAddress: java.net.InetAddress? = null,
    val confirmationAtPhone: Boolean = false,
    val network: android.net.Network? = null,
)

enum class TelefonVerbindungsstatus {
    STOPPED, OFFLINE, DISCOVERING, HANDSHAKING, CODE_PENDING, PAIRED, AUTHENTICATING, ONLINE_WIFI, ONLINE_BLUETOOTH, ERROR
}

data class TelefonBluetoothZiel(val name: String, val address: String)
data class TelefonApp(val packageName: String, val label: String)

data class TelefonUiZustand(
    val enabled: Boolean = false,
    val bluetoothEnabled: Boolean = false,
    val connection: TelefonVerbindungsstatus = TelefonVerbindungsstatus.STOPPED,
    val peer: TelefonPeer? = null,
    val pairedComputers: List<TelefonPeer> = emptyList(),
    val found: List<GefundenerDesktop> = emptyList(),
    val pairingCode: String = "",
    val pairingConfirmationRequired: Boolean = true,
    val pairingFingerprint: String = "",
    val pairingName: String = "",
    val bluetoothSelecting: Boolean = false,
    val bluetoothDevices: List<TelefonBluetoothZiel> = emptyList(),
    val dialRequestEnabled: Boolean = false,
    val callsEnabled: Boolean = false,
    val callPermissionsMissing: Boolean = false,
    val dialAvailable: Boolean = false,
    val notificationsEnabled: Boolean = false,
    val incomingCallsEnabled: Boolean = false,
    val incomingNumberEnabled: Boolean = false,
    val answerCallsEnabled: Boolean = false,
    val personalOwnDevice: Boolean = false,
    val personalNotesEnabled: Boolean = false,
    val personalTasksEnabled: Boolean = false,
    val personalAutoWifi: Boolean = false,
    val personalHeaderSyncReady: Boolean = false,
    val personalDeletionsEnabled: Boolean = false,
    val personalNotesMode: String = PersonalNoteMode.IMPORT,
    val sharedPreferencesSupported: Boolean = false,
    val sharedPreferencesReady: Boolean = false,
    val sharedPreferencesValues: JsonObject? = null,
    val sharedPreferencesInitial: JsonObject? = null,
    val mediaPreferencesSupported: Boolean = false,
    val mediaPreferencesSettingsOnly: Boolean = false,
    val privatePcVideoReceiveReady: Boolean = false,
    val privatePcImageReceiveReady: Boolean = false,
    val mediaPreferencesReady: Boolean = false,
    val mediaPreferencesValues: JsonObject? = null,
    val mediaPreferencesVersions: Map<String, String> = emptyMap(),
    val mediaManualBusy: Boolean = false,
    val mediaManualState: String = "",
    val personalSyncReport: String = "",
    val selectedPackages: Set<String> = emptySet(),
    val notificationApps: List<TelefonApp> = emptyList(),
    val notificationAccess: Boolean = false,
    val error: String = "",
    val ordinaryGeneration: OrdinaryGeneration? = null
)

data class DeviceStatus(
    val requestId: String,
    val model: String,
    val manufacturer: String,
    val osName: String = "Android",
    val osVersion: String,
    val batteryPercent: Int,
    val charging: String,
    val capturedMs: Long,
    val sdkInt: Int = Build.VERSION.SDK_INT,
    val batteryTemperatureDeciC: Int = -1,
    val powerSource: String = "unknown",
    val storageTotalBytes: Long = -1,
    val storageAvailableBytes: Long = -1,
    val memoryTotalBytes: Long = -1,
    val memoryAvailableBytes: Long = -1,
    val uptimeMs: Long = -1,
    val networkTransport: String = "none",
    val networkValidated: Boolean = false,
    val networkMetered: Boolean = false,
    val appVersion: String = BuildConfig.VERSION_NAME
)

data class TelefonCapability(val available: Boolean, val reason: String, val versions: List<Int> = listOf(1))

object TelefonCapabilities {
    fun phase1(notifications: Boolean = false, dialRequest: Boolean = false,
               dialResolvable: Boolean = false, dialPermission: Boolean = false,
               incomingCalls: Boolean = false,
               incomingNumber: Boolean = false, answerCalls: Boolean = false,
                  endCalls: Boolean = false, identifiers: Boolean = false, contactRead: Boolean = false,
                   contactGroupsWrite: Boolean = false, contactValuesWrite: Boolean = false,
                     contactGroupTitlesWrite: Boolean = false, fileHandlersReady: Boolean = false,
                     videoHandlersReady: Boolean = false) = linkedMapOf(
        "device_status" to TelefonCapability(true, "available", (listOf(1, 2, 3, 11, PhoneTimeZone.VERSION, io.gitlab.maik3531.magnolienotes.Entwicklermodus.ABSTURZ_DIAGNOSE_VERSION) +
              (if (identifiers) listOf(4) else emptyList()) + (if (contactRead) listOf(ContactRead.VERSION, ContactRead.PROFILE_VERSION, ContactRead.PROFILE_DIAGNOSTIC_VERSION) else emptyList()) +
              (if (contactRead && contactGroupsWrite) listOf(ContactGroupWrite.VERSION, ContactGroupProbe.VERSION) else emptyList()) +
              (if (contactRead && contactValuesWrite) listOf(ContactValueWrite.VERSION) else emptyList()) +
               (if (contactRead && contactGroupTitlesWrite) listOf(ContactGroupTitleWrite.VERSION) else emptyList()) +
                (if (fileHandlersReady) listOf(DeviceFileControl.DISCOVERY_VERSION) else emptyList()) +
                (if (fileHandlersReady && videoHandlersReady) listOf(DeviceFileControl.VIDEO_DISCOVERY_VERSION) else emptyList())).sorted()),
        "selected_notifications_readonly" to TelefonCapability(notifications, if (notifications) "available" else "disabled"),
        "dial_request" to TelefonCapability(dialRequest && dialResolvable && dialPermission,
            if (dialRequest && dialResolvable && dialPermission) "available" else if (!dialResolvable) "os_restricted"
            else if (!dialPermission) "permission_missing" else "disabled", listOf(1, 2)),
        "incoming_call_state" to TelefonCapability(incomingCalls, if (incomingCalls) "available" else "disabled", listOf(2)),
        "incoming_call_number" to TelefonCapability(incomingNumber, if (incomingNumber) "available" else "disabled"),
        "answer_call" to TelefonCapability(answerCalls, if (answerCalls) "available" else "disabled"),
        "end_call" to TelefonCapability(endCalls, if (endCalls) "available" else if (Build.VERSION.SDK_INT < 28) "os_restricted" else "disabled", listOf(1, 2)),
        "personal_notes_sync" to TelefonCapability(true, "available", listOf(1, 2, 3, 5, 9, 10, 14)),
        "personal_tasks_sync" to TelefonCapability(true, "available", listOf(1, 2, 3, 4, 6, 7, 9, 10, 13, 14)),
        "personal_deletions_sync" to TelefonCapability(true, "available"),
        "transport.bluetooth_rfcomm" to TelefonCapability(true, "available")
    )
}
