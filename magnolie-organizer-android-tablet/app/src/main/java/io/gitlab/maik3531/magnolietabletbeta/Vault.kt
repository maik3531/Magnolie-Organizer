package io.gitlab.maik3531.magnolietabletbeta

import io.gitlab.maik3531.magnolienotes.daten.DatenDateiKrypto
import org.json.JSONArray
import org.json.JSONObject
import org.json.JSONTokener
import java.io.File
import java.nio.ByteBuffer
import java.nio.charset.CodingErrorAction
import java.security.MessageDigest
import java.security.SecureRandom
import java.util.UUID
import javax.crypto.SecretKey
import javax.crypto.spec.SecretKeySpec

internal const val MAX_BYTES = 32 * 1024 * 1024
private const val CALENDAR_REPAIR_BACKUP_PREFIX = "before-calendar-pair-repair-"

internal fun trustedOrigin(value: String): Boolean = try {
    val uri = java.net.URI(value)
    uri.scheme == "https" && uri.host == "appassets.androidplatform.net" &&
        uri.rawUserInfo == null && uri.port in setOf(-1,443)
} catch (_: Exception) { false }

internal fun parseObject(text: String): JSONObject {
    require(text.toByteArray(Charsets.UTF_8).size <= MAX_BYTES)
    var depth = 0
    var quoted = false
    var escaped = false
    for (c in text) {
        if (quoted) {
            if (escaped) escaped = false else if (c == '\\') escaped = true else if (c == '"') quoted = false
        } else when (c) {
            '"' -> quoted = true
            '{', '[' -> { depth++; require(depth <= 64) }
            '}', ']' -> { depth--; require(depth >= 0) }
        }
    }
    require(depth == 0 && !quoted)
    val tokener = JSONTokener(text)
    val result = tokener.nextValue() as? JSONObject ?: error("JSON object required")
    require(tokener.nextClean() == '\u0000')
    return result
}

internal fun decodeUtf8(bytes: ByteArray): String = Charsets.UTF_8.newDecoder()
    .onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT)
    .decode(ByteBuffer.wrap(bytes)).toString()

internal fun validateData(data: JSONObject) {
    VaultJson.encode(data,16 * 1024 * 1024)
    require(data.getInt("version") == 6)
    for (key in listOf("termine", "aufgaben", "kontakte", "notizen")) {
        val array = data.getJSONArray(key)
        require(array.length() <= 100000)
        for (i in 0 until array.length()) require(array.get(i) is JSONObject)
    }
    require(data.getJSONObject("einstellungen").length() > 0)
}

internal data class DocumentSession(val id: String, val revision: String)
internal data class CalendarPairRepairOffer(val token: String, val preview: JSONObject, val retainedId: String)
internal data class LoadedDocument(
    val session: DocumentSession, val value: JSONObject?, val calendarRepair: CalendarPairRepairOffer? = null
)
internal class CommitFailure(val outcome: String, cause: Exception) : Exception(outcome, cause)

internal enum class ContactCheckpoint(val reason: String, val filename: String) {
    MERGE("pre-contact-merge", "before-contact-merge.enc"),
    PHOTO("pre-contact", "before-contact-photo.enc"),
    DELETE("pre-contact-delete", "before-contact-delete.enc")
}

internal class Vault(directory: File, key: () -> SecretKey,
    private val checkpoint: (String) -> Unit = {},
    syncDirectory: ((File) -> Unit)? = null,
    private val fileOps: StorageFileOps = NioStorageFileOps) {
    private val directory = fileOps.ensurePrivateDirectory(directory)
    private val syncDirectory = syncDirectory ?: fileOps::syncDirectory
    private val crypto = DatenDateiKrypto(key)
    private val file = File(directory, "tablet-vault.enc")
    private var currentSession: DocumentSession? = null
    private var activated = false
    private var poisoned = false
    private var newDocument = false
    private data class Import(val token: String, val session: DocumentSession, val text: String)
    private var pendingImport: Import? = null
    private data class CalendarRepairApproval(val token: String, val session: DocumentSession, val originalDigest: ByteArray)
    private var pendingCalendarRepair: CalendarRepairApproval? = null

    @Synchronized @JvmOverloads fun openSession(offerCalendarRepair: Boolean = false): LoadedDocument {
        currentSession = null; activated = false; pendingImport = null; pendingCalendarRepair = null
        // A new page must verify the actual disk outcome, not reuse the old in-memory snapshot.
        syncDirectory(directory)
        checkpoint("load-readback")
        val snapshot = readSnapshot()
        snapshot?.plaintext?.fill(0)
        val value = snapshot?.value
        newDocument = value == null
        poisoned = false
        val originalRevision = value?.optString("revision")?.takeIf { it.isNotEmpty() }
        val revision = originalRevision ?: UUID.randomUUID().toString()
        // Existing debug-beta format-1 vaults predate native revisions.
        if (value != null && !value.has("revision")) commit(value.put("revision", revision))
        val session = DocumentSession(UUID.randomUUID().toString(), revision)
        currentSession = session
        val offer = if (offerCalendarRepair && snapshot != null && originalRevision != null)
            prepareCalendarPairRepair(session, snapshot) else null
        return LoadedDocument(session, value, offer)
    }

    @Synchronized fun activate(session: DocumentSession) {
        check(!poisoned && session == currentSession)
        check(read()?.getString("revision")?.let { it == session.revision } ?: newDocument)
        pendingCalendarRepair = null
        activated = true
    }

    @Synchronized fun isWritable(session: DocumentSession): Boolean =
        !poisoned && activated && currentSession == session

    @Synchronized fun requireSession(session: DocumentSession) {
        check(isWritable(session)) { "Stale or unacknowledged document session" }
        check(read()?.getString("revision")?.let { it == session.revision } ?: newDocument) { "Stale document revision" }
    }

    private data class Snapshot(val value: JSONObject, val plaintext: ByteArray, val ciphertext: ByteArray)
    @Synchronized fun read(): JSONObject? {
        val snapshot=readSnapshot() ?: return null
        return snapshot.value.also {snapshot.plaintext.fill(0)}
    }
    private fun readSnapshot(): Snapshot? {
        val encrypted = fileOps.read(file, MAX_BYTES + 1024)
        if (encrypted == null) {
            check(fileOps.stat(File(directory, "tablet-vault.enc.pending")) == null &&
                fileOps.stat(File(directory, "before-import.enc")) == null &&
                ContactCheckpoint.entries.none { fileOps.stat(File(directory, it.filename)) != null } &&
                fileOps.children(directory).none { it.name.startsWith(CALENDAR_REPAIR_BACKUP_PREFIX) }) {
                "Incomplete vault; recovery required"
            }
            return null
        }
        val plaintext=crypto.entschluesseln(encrypted,file.name)
        try {
            val value=parseObject(decodeUtf8(plaintext))
            require(value.getInt("format")==1)
            validateData(value.getJSONObject("data"))
            validateAlarmReceipts(value)
            return Snapshot(value,plaintext,encrypted)
        } catch(error:Exception) {plaintext.fill(0);throw error}
    }

    @Synchronized fun checkpointContacts(session: DocumentSession, kind: ContactCheckpoint) {
        check(isWritable(session)) { "Stale or unacknowledged document session" }
        val original = readSnapshot() ?: error("Initial state not saved")
        original.plaintext.fill(0)
        check(original.value.getString("revision") == session.revision) { "Stale document revision" }
        // Keep the exact encrypted preimage under the original vault's authentication context.
        val backup = File(directory, kind.filename)
        val pending = fileOps.temporary(directory, kind.reason + "-")
        try {
            fileOps.writeAndSync(pending, original.ciphertext, MAX_BYTES + 1024)
            fileOps.atomicReplace(pending, backup)
            syncDirectory(directory)
            checkpoint("contact-backup-sync")
            check(fileOps.read(backup, MAX_BYTES + 1024)?.contentEquals(original.ciphertext) == true) {
                "Contact backup failed readback"
            }
            check(fileOps.read(file, MAX_BYTES + 1024)?.contentEquals(original.ciphertext) == true) {
                "Live vault changed during contact checkpoint"
            }
        } finally { fileOps.delete(pending) }
    }

    @Synchronized fun write(value: JSONObject) {
        check(!poisoned) { "Uncertain commit; reload required" }
        val current = read() ?: error("Native update requires an existing document")
        check(value.getString("revision") == current.getString("revision")) { "Stale native snapshot" }
        commit(value)
    }

    private fun commit(value: JSONObject) {
        require(value.getInt("format") == 1)
        validateData(value.getJSONObject("data"))
        validateAlarmReceipts(value)
        val text = VaultJson.encode(value,MAX_BYTES).toByteArray(Charsets.UTF_8)
        require(text.size <= MAX_BYTES)
        val encrypted = crypto.verschluesseln(text, file.name)
        val pending = File(directory, file.name + ".pending")
        var attempted = false
        var durable = false
        try {
            fileOps.writeAndSync(pending, encrypted, MAX_BYTES + 1024)
            checkpoint("file-sync")
            attempted = true
            fileOps.atomicReplace(pending, file)
            checkpoint("rename")
            syncDirectory(directory)
            durable = true
            checkpoint("directory-sync")
            checkpoint("commit-readback")
            check(fileOps.read(file, MAX_BYTES + 1024)?.contentEquals(encrypted) == true) { "Committed bytes differ on readback" }
            read() ?: error("Committed vault missing")
        } catch (error: Exception) {
            if (attempted) { poisoned = true; activated = false; currentSession = null; pendingImport = null }
            throw CommitFailure(if (durable) "committed" else if (attempted) "uncertain" else "before-commit", error)
        }
    }

    @Synchronized fun save(session: DocumentSession, text: String, alarms: JSONArray): JSONObject {
        requireSession(session)
        val current=read()
        check(current?.getString("revision")?.let {it==session.revision} ?: newDocument) {"Stale document revision"}
        val loaded=current?.getJSONObject("data")?.let {VaultJson.encode(it,16 * 1024 * 1024)}
        val data = parseObject(OrdinarySaveEpochPolicy(loaded).prepare(text))
        validateData(data)
        require(alarms.length() <= 100000)
        var aliasCount = 0
        for (i in 0 until alarms.length()) {
            val a = alarms.getJSONObject(i)
            require(a.getString("id").length <= 1024 && a.getLong("at") > 0)
            require(a.getString("section") in setOf("kalender", "aufgaben"))
            require(a.getString("title").length <= 300)
            a.getBoolean("custom")
            fun keyParts(key: String, allowDetachedMode: Boolean): JSONArray {
                require(key.length in 1..4096)
                val parts = JSONArray(key)
                require(parts.length() in 4..5 && parts.getString(0) == a.getString("section") &&
                    parts.get(1) is String && parts.getString(2).isNotEmpty() && parts.getLong(3) == a.getLong("at"))
                if (parts.length() == 5) {
                    val mode = parts.getString(4)
                    require(allowDetachedMode && parts.getString(0) == "kalender" && !a.getBoolean("custom") &&
                        parts.getString(1).isNotEmpty() && isDetachedRelativeMode(mode) &&
                        a.getString("id") == "kalender:${parts.getString(2)}:$mode:${parts.getLong(3)}")
                }
                return parts
            }
            val deliveryKey = if (a.has("deliveryKey")) a.getString("deliveryKey") else ""
            val once = isSchoolHolidayAlarmKey(deliveryKey)
            if (once) {
                val reminders = data.getJSONObject("einstellungen").getJSONObject("erinnerung")
                require(a.getString("section") == "kalender" && !a.getBoolean("custom") &&
                    a.getString("id") == deliveryKey && !a.has("deliveryAliases") &&
                    reminders.opt("an") == true && reminders.opt("schulferienEinmal") == true)
            }
            val deliverySource = if (a.has("deliveryKey") && !once) keyParts(deliveryKey, !a.has("deliveryAliases")).getString(1) else null
            require(deliverySource != DETACHED_COPY_ALARM_SOURCE)
            if (a.has("deliveryAliases")) {
                require(deliverySource == CALENDAR_COPY_ALARM_SOURCE && a.getString("section") == "kalender" &&
                    !a.getBoolean("custom"))
                val aliases = a.getJSONArray("deliveryAliases")
                require(aliases.length() in 1..(100000 - aliasCount))
                aliasCount += aliases.length()
                for (j in 0 until aliases.length()) {
                    val alias = aliases.getString(j)
                    require(keyParts(alias, false).getString(1) != DETACHED_COPY_ALARM_SOURCE)
                    require(alias != a.getString("deliveryKey"))
                }
            }
        }
        val value = current ?: JSONObject().put("format", 1).put("enabled", false)
            .put("customEnabled", false).put("delivered", JSONObject())
        val activeAlarms = coalesceDetachedAlarms(data, alarms, 100000 - aliasCount)
        // Match physical delivery across changes to the triggering alarm,
        // keeping receipts only for still-live item/source/instant groups.
        val retained = retainAlarmReceipts(value.optJSONArray("alarms") ?: JSONArray(),
            value.optJSONObject("data"), activeAlarms, value.optJSONObject("delivered") ?: JSONObject(), data)
        value.put("data", data).put("alarms", activeAlarms).put("revision", UUID.randomUUID().toString())
        value.put("delivered", retained)
        commit(value)
        newDocument = false
        currentSession = DocumentSession(session.id, value.getString("revision"))
        pendingImport = null
        return value
    }

    private fun prepareCalendarPairRepair(session: DocumentSession, original: Snapshot): CalendarPairRepairOffer? {
        val repair = calendarPairRepair(original.value) ?: return null
        val token = UUID.randomUUID().toString()
        val digest = MessageDigest.getInstance("SHA-256").digest(original.ciphertext)
        pendingCalendarRepair = CalendarRepairApproval(token, session, digest)
        return CalendarPairRepairOffer(token, repair.book, repair.retainedId)
    }

    @Synchronized fun cancelCalendarPairRepair(session: DocumentSession, token: String) {
        check(pendingCalendarRepair?.let { it.session == session && it.token == token } == true)
        pendingCalendarRepair = null
    }

    @Synchronized fun repairCalendarPair(session: DocumentSession, token: String): LoadedDocument {
        check(!poisoned && !activated && currentSession == session)
        val approval = pendingCalendarRepair
        check(approval != null && approval.session == session && approval.token == token)
        pendingCalendarRepair = null
        val original = readSnapshot() ?: error("Original vault is missing")
        original.plaintext.fill(0)
        val current = original.value
        val digest = MessageDigest.getInstance("SHA-256").digest(original.ciphertext)
        check(current.getString("revision") == session.revision && MessageDigest.isEqual(digest, approval.originalDigest)) {
            "The original book or its native state changed"
        }
        val repair = calendarPairRepair(current) ?: error("The pair is no longer qualified")
        val next = DocumentSession(session.id, UUID.randomUUID().toString())
        current.put("data", repair.book).put("revision", next.revision)
        if (current.has("alarms") || repair.alarmState.alarms.length() > 0) current.put("alarms", repair.alarmState.alarms)
        if (current.has("delivered") || repair.alarmState.delivered.length() > 0) current.put("delivered", repair.alarmState.delivered)
        validateData(repair.book)
        VaultJson.encode(current, MAX_BYTES)
        preserveCalendarRepairOriginal(original.ciphertext, digest)
        commit(current)
        currentSession = next
        return LoadedDocument(next, current)
    }

    private fun calendarPairRepair(value: JSONObject): CalendarPairRepair? {
        if (value.has("alarms") && value.optJSONArray("alarms") == null ||
            value.has("delivered") && value.optJSONObject("delivered") == null) return null
        return proposeCalendarPairRepair(value.getJSONObject("data"),
            value.optJSONArray("alarms") ?: JSONArray(), value.optJSONObject("delivered") ?: JSONObject())
    }

    private fun preserveCalendarRepairOriginal(ciphertext: ByteArray, digest: ByteArray) {
        val hash = digest.joinToString("") { "%02x".format(it.toInt() and 255) }
        // Keep the exact encrypted preimage, authenticated under the original vault filename.
        val backup = File(directory, "$CALENDAR_REPAIR_BACKUP_PREFIX$hash.enc")
        if (fileOps.stat(backup) == null) {
            val pending = fileOps.temporary(directory, "${CALENDAR_REPAIR_BACKUP_PREFIX}pending-")
            try {
                fileOps.writeAndSync(pending, ciphertext, MAX_BYTES + 1024)
                fileOps.atomicReplace(pending, backup)
            } finally { fileOps.delete(pending) }
        }
        syncDirectory(directory)
        check(fileOps.read(backup, MAX_BYTES + 1024)?.contentEquals(ciphertext) == true) {
            "Calendar repair backup failed readback"
        }
        checkpoint("calendar-repair-backup-sync")
    }

    @Synchronized fun prepareImport(session: DocumentSession, text: String): String {
        requireSession(session)
        validateData(parseObject(text))
        val token = UUID.randomUUID().toString()
        pendingImport = Import(token, session, text)
        return token
    }

    @Synchronized fun cancelImport(session: DocumentSession, token: String) {
        requireSession(session)
        check(pendingImport?.let { it.token == token && it.session == session } == true)
        pendingImport = null
    }

    @Synchronized fun replace(session: DocumentSession, token: String): JSONObject {
        requireSession(session)
        val candidate = pendingImport ?: error("No native import authorization")
        check(candidate.session == session && candidate.token == token) { "Stale import authorization" }
        pendingImport = null; currentSession = null; activated = false
        try {
            val incoming = parseObject(candidate.text)
            validateData(incoming)
            val before = readSnapshot() ?: error("Initial state not saved")
            try {
                // The epoch and quarantine are native, once per authenticated selected import.
                val data=BookRestore.transform(incoming,before.value.getJSONObject("data"),UUID.randomUUID(),System.currentTimeMillis())
                validateData(data)
                check(OrdinarySaveEpochPolicy(VaultJson.encode(data,16 * 1024 * 1024)).classification==OrdinarySaveEpochPolicy.Classification.PROTECTED)
                val replacement = JSONObject().put("format", 1).put("data", data).put("alarms", JSONArray())
                    .put("enabled", false).put("customEnabled", false).put("delivered", JSONObject())
                    .put("revision", UUID.randomUUID().toString())
                VaultJson.encode(replacement,MAX_BYTES) // Reject the full output before changing any recovery file.
                val backup = File(directory, "before-import.enc")
                val pending = File(directory, "before-import.pending")
                val bytes = crypto.verschluesseln(before.plaintext,"before-import.enc")
                fileOps.writeAndSync(pending, bytes, MAX_BYTES + 1024)
                fileOps.atomicReplace(pending, backup)
                syncDirectory(directory)
                checkpoint("backup-sync")
                commit(replacement)
                return replacement
            } finally {before.plaintext.fill(0)}
        } catch (error: CommitFailure) { throw error }
        catch (error: Exception) { throw CommitFailure("before-commit", error) }
    }
}

internal object Portable {
    private const val FORMAT = "Magnolie-Organizer-Android-Tablet-Beta-1"
    private const val ITERATIONS = 210000
    private fun key(password: CharArray, salt: ByteArray): SecretKey {
        require(password.size in 8..1024 && salt.size == 32)
        val bytes=Pbkdf2Sha256.derive(password,salt,ITERATIONS)
        return try { SecretKeySpec(bytes,"AES") } finally { bytes.fill(0) }
    }
    fun seal(text: String, password: CharArray): String {
        validateData(parseObject(text))
        val salt = ByteArray(32).also { SecureRandom().nextBytes(it) }
        val key = key(password, salt)
        val bytes = DatenDateiKrypto({ key }).verschluesseln(text.toByteArray(Charsets.UTF_8), "tablet-export.json")
        return JSONObject().put("format", FORMAT).put("iterations", ITERATIONS)
            .put("salt", StandardBase64.encode(salt))
            .put("ciphertext", StandardBase64.encode(bytes)).toString()
    }
    fun open(text: String, password: CharArray): String {
        val obj = parseObject(text)
        require(obj.getString("format") == FORMAT && obj.getInt("iterations") == ITERATIONS)
        val salt = StandardBase64.decode(obj.getString("salt"))
        val key = key(password, salt)
        val bytes = StandardBase64.decode(obj.getString("ciphertext"))
        val plain = decodeUtf8(DatenDateiKrypto({ key }).entschluesseln(bytes, "tablet-export.json"))
        validateData(parseObject(plain))
        return plain
    }
}
