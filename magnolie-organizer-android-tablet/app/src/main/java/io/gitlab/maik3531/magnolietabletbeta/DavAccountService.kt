package io.gitlab.maik3531.magnolietabletbeta

import java.io.ByteArrayOutputStream
import java.io.DataOutputStream
import java.io.File
import java.nio.ByteBuffer
import java.nio.charset.CodingErrorAction
import java.security.SecureRandom
import java.util.UUID
import java.util.concurrent.CancellationException
import java.util.concurrent.TimeUnit
import javax.crypto.Mac
import javax.crypto.spec.SecretKeySpec
import org.json.JSONObject
import org.json.JSONTokener

class DavAccountException(val code: String) : Exception(code)

/** Canonical native nextcloud.json metadata; no organizer records or passwords. */
class DavAccountConfiguration private constructor(
    val accountType: DavAccountType,
    val davEnabled: Boolean,
    val mailboxEnabled: Boolean,
    server: String,
    user: String,
    originals: Map<DavOriginalsDirection, DavOriginalsFolderGrant>
) {
    constructor(accountType: DavAccountType = DavAccountType.NEXTCLOUD, davEnabled: Boolean,
                mailboxEnabled: Boolean = false, server: String, user: String) :
        this(accountType, davEnabled, mailboxEnabled, server, user, emptyMap())

    val identity: DavCredentialIdentity
    val server: String
    val user: String
    internal val originals = originals.toMap()
    init {
        if (server.toByteArray(Charsets.UTF_8).size > 4096 || accountType == DavAccountType.GENERIC_DAV && mailboxEnabled ||
            !davEnabled && originals.isNotEmpty() ||
            originals.any { (direction, grant) -> grant.ownedRights and direction.requiredRights != grant.ownedRights })
            invalidConfiguration()
        identity = DavCredentialIdentity(server, user, accountType)
        this.server = identity.server.toASCIIString(); this.user = identity.username
    }
    fun toCanonicalMap(): Map<String, Any> = linkedMapOf<String, Any>("kontoArt" to accountType.wireName,
        "davAktiv" to davEnabled, "briefkastenAktiv" to mailboxEnabled, "server" to server, "benutzer" to user).apply {
        if (originals.isNotEmpty()) {
            put("originals", DavOriginalsDirection.entries.mapNotNull { direction ->
                originals[direction]?.let { direction.wireName to it.record() }
            }.toMap())
        }
    }

    internal fun withOriginals(grants: Map<DavOriginalsDirection, DavOriginalsFolderGrant>) =
        DavAccountConfiguration(accountType, davEnabled, mailboxEnabled, server, user, grants)
    override fun equals(other: Any?): Boolean = other is DavAccountConfiguration && toCanonicalMap() == other.toCanonicalMap()
    override fun hashCode(): Int = toCanonicalMap().hashCode()
    companion object {
        fun fromCanonicalMap(value: Map<String, Any?>): DavAccountConfiguration {
            val keys = value.keys - "originals"
            if (keys != setOf("aktiv", "server", "benutzer") &&
                keys != setOf("davAktiv", "briefkastenAktiv", "server", "benutzer") &&
                keys != setOf("kontoArt", "davAktiv", "briefkastenAktiv", "server", "benutzer")) invalidConfiguration()
            val type = if ("kontoArt" !in keys) DavAccountType.NEXTCLOUD else
                DavAccountType.entries.firstOrNull { it.wireName == value["kontoArt"] } ?: invalidConfiguration()
            val legacy = "aktiv" in keys
            val account = DavAccountConfiguration(type,
                value[if (legacy) "aktiv" else "davAktiv"] as? Boolean ?: invalidConfiguration(),
                value[if (legacy) "aktiv" else "briefkastenAktiv"] as? Boolean ?: invalidConfiguration(),
                value["server"] as? String ?: invalidConfiguration(), value["benutzer"] as? String ?: invalidConfiguration())
            if (!value.containsKey("originals")) return account
            if ("kontoArt" !in keys) invalidConfiguration()
            val raw = when (val input = value["originals"]) {
                is JSONObject -> input
                is Map<*, *> -> JSONObject(input)
                else -> invalidConfiguration()
            }
            return account.withOriginals(raw.keys().asSequence().associate { name ->
                DavOriginalsDirection.parse(name) to DavOriginalsFolderGrant.parse(raw.optJSONObject(name) ?: invalidConfiguration())
            })
        }
        private fun invalidConfiguration(): Nothing = throw DavAccountException("invalid_config")
    }
}

interface DavAccountConfigurationStore {
    val revisionNamespace: String
    fun read(): DavAccountConfiguration?
    /** null is reserved for rollback of a failed initial setup. */
    fun replace(configuration: DavAccountConfiguration?)
}
interface DavAccountCredentials {
    fun read(identity: DavCredentialIdentity): String?
    fun write(identity: DavCredentialIdentity, secret: String)
    fun delete(identity: DavCredentialIdentity): Boolean
}
internal class DavStoredAccountCredentials(private val store: DavCredentialStore) : DavAccountCredentials {
    override fun read(identity: DavCredentialIdentity) = store.read(identity)
    override fun write(identity: DavCredentialIdentity, secret: String) = store.write(identity, secret)
    override fun delete(identity: DavCredentialIdentity) = store.delete(identity)
}

/** Shares the same no-backup directory as the native app but never touches its vault/export files. */
class DavAccountFileStore(
    directory: File,
    syncDirectory: ((File) -> Unit)? = null,
    private val checkpoint: (String) -> Unit = {},
    private val fileOps: StorageFileOps = NioStorageFileOps
) : DavAccountConfigurationStore {
    private val maximumBytes = 65_536
    private val directory = fileOps.ensurePrivateDirectory(directory)
    private val syncDirectory = syncDirectory ?: fileOps::syncDirectory
    private val owner = fileOps.stat(this.directory)!!.owner
    val file = File(this.directory, "nextcloud.json")
    override val revisionNamespace: String get() = file.absolutePath
    private fun validateDirectory() {
        val info = fileOps.stat(directory) ?: throw DavAccountException("native_operation_failed")
        if (!info.isDirectory || info.owner != owner || info.mode and 0x3f != 0) throw DavAccountException("native_operation_failed")
    }
    private fun validateFile() {
        val info = fileOps.stat(file) ?: throw DavAccountException("invalid_config")
        if (!info.isRegular || info.owner != owner || info.links != 1L || info.mode and 0x3f != 0 ||
            info.size !in 1..maximumBytes.toLong()) throw DavAccountException("invalid_config")
    }
    @Synchronized override fun read(): DavAccountConfiguration? {
        validateDirectory()
        if (fileOps.stat(file) == null) return null
        validateFile()
        try {
            val data = fileOps.read(file, maximumBytes) ?: throw DavAccountException("invalid_config")
            val text = Charsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(data)).toString()
            val tokener = JSONTokener(text)
            val parsed = tokener.nextValue() as? JSONObject ?: throw DavAccountException("invalid_config")
            if (tokener.nextClean() != '\u0000') throw DavAccountException("invalid_config")
            val value = parsed.keys().asSequence().associateWith { parsed.get(it) }
            return DavAccountConfiguration.fromCanonicalMap(value)
        } catch (error: Exception) { throw DavAccountException("invalid_config") }
    }
    @Synchronized override fun replace(configuration: DavAccountConfiguration?) {
        validateDirectory()
        if (fileOps.stat(file) != null) validateFile()
        if (configuration == null) {
            if (fileOps.stat(file) == null) return
            if (!fileOps.delete(file)) throw DavAccountException("verification_failed")
            syncDirectory(directory)
        } else {
            val bytes = JSONObject(configuration.toCanonicalMap()).toString().toByteArray(Charsets.UTF_8)
            if (bytes.size > maximumBytes) throw DavAccountException("invalid_config")
            val temporary = fileOps.temporary(directory, ".nextcloud-")
            try {
                fileOps.writeAndSync(temporary, bytes, maximumBytes)
                checkpoint("file-sync")
                fileOps.atomicReplace(temporary, file)
                checkpoint("rename")
                syncDirectory(directory)
                checkpoint("directory-sync")
            } finally { fileOps.delete(temporary) }
        }
        if (read() != configuration) throw DavAccountException("verification_failed")
    }
}

class DavAccountStatus internal constructor(
    val configuration: DavAccountConfiguration?, val credentialPresent: Boolean?, val revision: String?,
    val state: String, val errorCode: String, val calendars: List<DavCollection> = emptyList(),
    val addressBooks: List<DavCollection> = emptyList(), val connectivityChecked: Boolean = false
) {
    fun payload(requestId: String? = null, persisted: Boolean? = null): Map<String, Any> {
        val config = configuration
        val value = linkedMapOf<String, Any>("verfuegbar" to true, "aktiv" to (config?.mailboxEnabled ?: false),
            "kontoArt" to (config?.accountType?.wireName ?: "nextcloud"), "davAktiv" to (config?.davEnabled ?: false),
            "briefkastenAktiv" to (config?.mailboxEnabled ?: false), "server" to (config?.server ?: ""),
            "url" to (config?.server ?: ""), "benutzer" to (config?.user ?: ""),
            "kennwortVorhanden" to (credentialPresent ?: false), "revision" to (revision ?: JSONObject.NULL),
            "zustand" to state, "fehlerCode" to errorCode, "fehler" to message(errorCode),
            "kalender" to calendars.map(::collectionPayload), "adressbuecher" to addressBooks.map(::collectionPayload),
            "connectivityChecked" to connectivityChecked)
        if (requestId != null) { value["requestId"] = requestId; value["ok"] = true }
        if (persisted != null) { value["persisted"] = persisted; value["verified"] = persisted }
        return value
    }
    private fun collectionPayload(collection: DavCollection): Map<String, Any> {
        val value = linkedMapOf<String, Any>("uid" to collection.uid, "name" to collection.name, "href" to collection.href.toASCIIString(), "art" to collection.kind.wireName)
        if (collection.kind == DavKind.CALENDAR) value["supportsVtodo"] = collection.supportsVtodo
        return value
    }
    private fun message(code: String): String = when (code) {
        "none" -> ""
        "http_401" -> "DAV authentication failed (HTTP 401)."
        "http_403" -> "DAV access was denied (HTTP 403)."
        "conflict" -> "The account changed. Read its current state before retrying."
        "app_password_missing" -> "The account application password is missing."
        "secret_service_unavailable" -> "The protected account credential is unavailable."
        "unsupported_feature" -> "The Nextcloud mailbox is not implemented on this platform."
        "timeout" -> "DAV discovery exceeded its time limit."
        "verification_failed" -> "The account change could not be verified. Reload before retrying."
        else -> "The DAV account operation failed."
    }
}
class DavAccountDiscovery internal constructor(val status: DavAccountStatus, val reachable: Boolean, val partial: Boolean) {
    fun connectionTestPayload(requestId: String): Map<String, Any> = linkedMapOf("requestId" to requestId,
        "ok" to true, "revision" to (status.revision ?: JSONObject.NULL), "reachable" to reachable,
        "partial" to partial, "errorCode" to status.errorCode, "calendars" to status.calendars.size, "addressBooks" to status.addressBooks.size)
}

/** Account mutations are synchronous under one monitor; network discovery releases that monitor.
 * Call from a background executor. This service never modifies records or claims a completed sync.
 */
class DavAccountService(
    private val configuration: DavAccountConfigurationStore,
    private val credentials: DavAccountCredentials,
    private val transport: BoundedHttpTransport = OkHttpBoundedTransport(),
    private val monotonicNanos: () -> Long = System::nanoTime
) {
    private val revisionKey = ByteArray(32).also { SecureRandom().nextBytes(it) }
    private var epoch = 0L
    private var poisoned = false
    private var cachedDiscovery: DavAccountDiscovery? = null
    private var discoveryGeneration = 0L
    private class Snapshot(val configuration: DavAccountConfiguration?, val secret: String?, val revision: String)
    private fun snapshot(): Snapshot {
        if (poisoned) throw DavAccountException("verification_failed")
        val config = configuration.read()
        val secret = config?.let { credentials.read(it.identity) }
        val output = ByteArrayOutputStream()
        DataOutputStream(output).use { stream ->
            fun field(value: String?) {
                if (value == null) stream.writeInt(-1) else {
                    val bytes = value.toByteArray(Charsets.UTF_8)
                    try { stream.writeInt(bytes.size); stream.write(bytes) } finally { bytes.fill(0) }
                }
            }
            field("Magnolie-DAV-account-revision-v1"); field(configuration.revisionNamespace)
            stream.writeLong(epoch)
            if (config == null) stream.writeBoolean(false) else {
                stream.writeBoolean(true); field(config.accountType.wireName); stream.writeBoolean(config.davEnabled)
                stream.writeBoolean(config.mailboxEnabled); field(config.server); field(config.user)
                for (direction in DavOriginalsDirection.entries) {
                    val grant = config.originals[direction]
                    stream.writeBoolean(grant != null)
                    if (grant != null) {
                        field(grant.id); field(grant.tree); stream.writeBoolean(grant.applyDeletions)
                        stream.writeInt(grant.ownedRights)
                        stream.writeInt(grant.remote.size)
                        for (component in grant.remote) field(component)
                    }
                }
            }
            field(secret)
        }
        val material = output.toByteArray()
        try {
            val hmac = Mac.getInstance("HmacSHA256").apply { init(SecretKeySpec(revisionKey, "HmacSHA256")) }.doFinal(material)
            return Snapshot(config, secret, hmac.joinToString("") { "%02x".format(it.toInt() and 0xff) })
        } finally { material.fill(0) }
    }
    private fun status(snapshot: Snapshot, calendars: List<DavCollection> = emptyList(), books: List<DavCollection> = emptyList(), checked: Boolean = false, error: String = "none"): DavAccountStatus {
        val config = snapshot.configuration
        val state = when {
            error != "none" -> "fehler"
            config == null -> "nicht_eingerichtet"
            !config.davEnabled && !config.mailboxEnabled -> "aus"
            snapshot.secret.isNullOrEmpty() -> "unvollstaendig"
            config.mailboxEnabled -> "fehler"
            else -> "bereit"
        }
        return DavAccountStatus(config, !snapshot.secret.isNullOrEmpty(), snapshot.revision, state,
            if (error == "none" && config?.mailboxEnabled == true) "unsupported_feature" else error, calendars.toList(), books.toList(), checked)
    }
    @Synchronized fun status(): DavAccountStatus {
        try {
            val current = snapshot()
            cachedDiscovery?.takeIf { it.status.revision == current.revision }?.let { return it.status }
            cachedDiscovery = null
            return status(current)
        } catch (error: Exception) {
            cachedDiscovery = null
            return DavAccountStatus(try { configuration.read() } catch (_: Exception) { null }, null, null,
                "fehler", errorCode(error))
        }
    }
    @Synchronized fun save(expectedRevision: String, configuration: DavAccountConfiguration,
                           applicationPassword: String = "", clearPassword: Boolean = false): DavAccountStatus {
        val previous = snapshot()
        if (previous.revision != expectedRevision) throw DavAccountException("conflict")
        if (configuration.mailboxEnabled) throw DavAccountException("unsupported_feature")
        if (clearPassword && (applicationPassword.isNotEmpty() || configuration.davEnabled) || applicationPassword.toByteArray(Charsets.UTF_8).size > 16_384) throw DavAccountException("invalid_config")
        val target = configuration.identity
        val oldIdentity = previous.configuration?.identity
        val sameIdentity = target.storageKey == oldIdentity?.storageKey
        val priorTarget = credentials.read(target)
        if (snapshot().revision != previous.revision || sameIdentity && priorTarget != previous.secret) throw DavAccountException("conflict")
        val replacement = if (applicationPassword.isNotEmpty()) applicationPassword else if (clearPassword) null else priorTarget
        if (configuration.davEnabled && (replacement.isNullOrEmpty() || !sameIdentity && applicationPassword.isEmpty())) throw DavAccountException("app_password_missing")
        val savedConfiguration = configuration.withOriginals(
            if (configuration.davEnabled && sameIdentity && replacement == previous.secret)
                previous.configuration.originals else emptyMap()
        )
        try {
            if (applicationPassword.isNotEmpty()) credentials.write(target, applicationPassword)
            else if (clearPassword) credentials.delete(target)
            this.configuration.replace(savedConfiguration)
            val readback = snapshot()
            if (readback.configuration != savedConfiguration || readback.secret != replacement) throw DavAccountException("verification_failed")
            if (oldIdentity != null && !sameIdentity) {
                credentials.delete(oldIdentity)
                if (credentials.read(oldIdentity) != null) throw DavAccountException("verification_failed")
            }
            val final = snapshot()
            if (final.configuration != savedConfiguration || final.secret != replacement) throw DavAccountException("verification_failed")
            epoch++
            cachedDiscovery = null
            return status(snapshot())
        } catch (error: Exception) {
            try {
                val actual = this.configuration.read()
                if (actual != previous.configuration && actual != savedConfiguration) throw DavAccountException("verification_failed")
                val currentTarget = credentials.read(target)
                if (currentTarget != priorTarget && currentTarget != replacement) throw DavAccountException("verification_failed")
                if (oldIdentity != null && !sameIdentity) {
                    val currentOld = credentials.read(oldIdentity)
                    if (currentOld != null && currentOld != previous.secret) throw DavAccountException("verification_failed")
                    restore(previous.secret, oldIdentity)
                }
                restore(priorTarget, target)
                this.configuration.replace(previous.configuration)
                val restored = snapshot()
                if (restored.configuration != previous.configuration || restored.secret != previous.secret || credentials.read(target) != priorTarget) throw DavAccountException("verification_failed")
            } catch (rollback: Exception) {
                poisoned = true; cachedDiscovery = null
                throw DavAccountException("verification_failed")
            }
            throw error
        }
    }
    private fun restore(secret: String?, identity: DavCredentialIdentity) {
        if (secret != null) credentials.write(identity, secret) else credentials.delete(identity)
    }
    // Both account discovery and folder selection use the saved credentials,
    // one local elapsed-time budget, and a fresh account check around each call.
    private fun checkedClient(snapshot: Snapshot, requireCurrent: () -> Unit): DavClient {
        val config = snapshot.configuration ?: throw DavAccountException("not_active")
        val deadline = monotonicNanos() + TimeUnit.SECONDS.toNanos(60)
        val bounded = BoundedHttpTransport { request, token ->
            token.check()
            val remaining = deadline - monotonicNanos()
            if (remaining <= 0) throw DavException("timeout")
            requireCurrent()
            val response = transport.send(BoundedHttpRequest(request.uri, request.method, request.headers, request.body,
                minOf(request.timeoutMillis, TimeUnit.NANOSECONDS.toMillis(remaining).coerceAtLeast(1)), request.maxResponseBytes), token)
            token.check()
            if (monotonicNanos() > deadline) throw DavException("timeout")
            requireCurrent()
            response
        }
        return DavClient(config.server, config.user, snapshot.secret ?: throw DavAccountException("app_password_missing"),
            config.accountType, bounded)
    }

    internal class VerifiedOriginalsFolder internal constructor(
        internal val owner: DavAccountService,
        internal val revision: String,
        components: List<String>,
        val uri: java.net.URI,
    ) {
        internal val components = components.toList()
    }

    internal fun verifyOriginalsFolder(expectedRevision: String, components: List<String>, cancellation: DavCancellation): java.net.URI =
        captureOriginalsFolder(expectedRevision, components, cancellation).uri

    internal fun captureOriginalsFolder(expectedRevision: String, components: List<String>, cancellation: DavCancellation): VerifiedOriginalsFolder {
        cancellation.check()
        val selected = components.toList()
        val before = synchronized(this) {
            val current = snapshot()
            if (current.revision != expectedRevision) throw DavAccountException("conflict")
            if (current.configuration?.davEnabled != true) throw DavAccountException("not_active")
            if (current.secret.isNullOrEmpty()) throw DavAccountException("app_password_missing")
            current
        }
        fun requireCurrent() {
            synchronized(this) {
                if (snapshot().revision != before.revision) throw DavAccountException("conflict")
            }
        }
        val folder = checkedClient(before, ::requireCurrent).verifyFileCollection(selected, cancellation)
        cancellation.check()
        requireCurrent()
        return VerifiedOriginalsFolder(this, expectedRevision, selected, folder)
    }

    @Synchronized internal fun saveOriginalsFolder(folder: VerifiedOriginalsFolder, direction: DavOriginalsDirection,
        tree: String, applyDeletions: Boolean, acquiredRights: Int = 0, permissionCurrent: () -> Boolean): DavAccountStatus {
        val before = snapshot()
        if (folder.owner !== this || folder.revision != before.revision) throw DavAccountException("conflict")
        val account = before.configuration?.takeIf { it.davEnabled && !before.secret.isNullOrEmpty() }
            ?: throw DavAccountException("not_active")
        fun requirePermission() {
            if (!permissionCurrent()) throw DavAccountException("file_tree_permission_missing")
        }
        requirePermission()
        val old = account.originals[direction]
        val owned = acquiredRights or (old?.takeIf { it.tree == tree }?.ownedRights ?: 0)
        val selection = if (old?.matches(tree, folder.components, applyDeletions) == true)
            old.withOwnedRights(owned) else DavOriginalsFolderGrant.select(tree, folder.components, applyDeletions, owned)
        val grants = updateOriginals(account.originals, direction, selection)
        if (grants == account.originals) return status(before)
        return replaceOriginals(before, account.withOriginals(grants), ::requirePermission)
    }

    @Synchronized internal fun revokeOriginalsFolder(expectedRevision: String, direction: DavOriginalsDirection): DavAccountStatus {
        val before = snapshot()
        if (before.revision != expectedRevision) throw DavAccountException("conflict")
        val account = before.configuration ?: throw DavAccountException("not_active")
        if (direction !in account.originals) return status(before)
        return replaceOriginals(before, account.withOriginals(updateOriginals(account.originals, direction, null))) {}
    }

    internal fun originalsDownload(
        direction: DavOriginalsDirection, name: String, cancellation: DavCancellation,
        hasPermission: (DavOriginalsFolderGrant) -> Boolean,
    ): DavOriginalDownload {
        if (direction.requiredRights and TREE_WRITE == 0) throw DavAccountException("invalid_originals_grant")
        if (!direction.acceptsOriginal(name)) throw DavAccountException("dav_original_type")
        DavClient.encodedFileFolder(listOf(name))
        return downloadSelection(direction, hasPermission = hasPermission).list(cancellation)
            .singleOrNull { it.name == name }?.source ?: throw DavAccountException("dav_original_missing")
    }

    internal class DownloadCandidate(val name: String, val source: DavOriginalDownload)

    internal class DownloadSelection(
        val grant: DavOriginalsFolderGrant,
        val requireCurrent: () -> Unit,
        val list: (DavCancellation) -> List<DownloadCandidate>,
    )

    internal fun downloadSelection(direction: DavOriginalsDirection, expectedGrantId: String? = null,
                                   hasPermission: (DavOriginalsFolderGrant) -> Boolean): DownloadSelection {
        if (direction.requiredRights and TREE_WRITE == 0) throw DavAccountException("invalid_originals_grant")
        val access = originalsAccess(direction, null, hasPermission, expectedGrantId)
        return DownloadSelection(access.grant, access.requireCurrent) { cancellation ->
            cancellation.check()
            access.requireCurrent()
            val members = checkedClient(access.snapshot, access.requireCurrent)
                .listOriginals(access.grant.remote, direction, cancellation)
            cancellation.check()
            access.requireCurrent()
            members.map { member ->
                DownloadCandidate(member.name, access.client.originalsDownload(
                    member.href, access.streaming, access.grant.id, access.requireCurrent))
            }
        }
    }

    internal class GenericUploadFolder(
        val grant: DavOriginalsFolderGrant, val requireCurrent: () -> Unit, val stage: (UUID) -> DavGenericUploadStage,
    )

    internal class UploadSelection(val grant: DavOriginalsFolderGrant, val type: DavAccountType, val requireCurrent: () -> Unit)

    internal fun uploadSelection(direction: DavOriginalsDirection, expectedGrantId: String? = null,
                                 hasPermission: (DavOriginalsFolderGrant) -> Boolean): UploadSelection {
        if (direction.requiredRights != TREE_READ) throw DavAccountException("invalid_originals_grant")
        val access = originalsAccess(direction, null, hasPermission, expectedGrantId)
        return UploadSelection(access.grant, access.client.accountType, access.requireCurrent)
    }

    internal fun genericOriginalsUpload(
        direction: DavOriginalsDirection, name: String, cancellation: DavCancellation,
        expectedGrantId: String? = null,
        hasPermission: (DavOriginalsFolderGrant) -> Boolean,
    ): GenericUploadFolder {
        if (direction.requiredRights != TREE_READ) throw DavAccountException("invalid_originals_grant")
        val access = originalsAccess(direction, name, hasPermission, expectedGrantId)
        if (access.client.accountType != DavAccountType.GENERIC_DAV) throw DavAccountException("invalid_config")
        checkedClient(access.snapshot, access.requireCurrent).verifyFileCollection(access.grant.remote, cancellation)
        cancellation.check()
        access.requireCurrent()
        return GenericUploadFolder(access.grant, access.requireCurrent) { uploadId ->
            access.client.genericUploadStage(access.grant.remote, uploadId, access.streaming, access.requireCurrent)
        }
    }

    internal class NextcloudUploadFolder(
        val grant: DavOriginalsFolderGrant, val requireCurrent: () -> Unit,
        val upload: (UUID, Long) -> DavClient.NextcloudOriginalUpload,
    )

    internal fun nextcloudOriginalsUpload(
        direction: DavOriginalsDirection, name: String, cancellation: DavCancellation,
        expectedGrantId: String? = null,
        hasPermission: (DavOriginalsFolderGrant) -> Boolean,
    ): NextcloudUploadFolder {
        if (direction.requiredRights != TREE_READ) throw DavAccountException("invalid_originals_grant")
        val access = originalsAccess(direction, name, hasPermission, expectedGrantId)
        if (access.client.accountType != DavAccountType.NEXTCLOUD) throw DavAccountException("invalid_config")
        checkedClient(access.snapshot, access.requireCurrent).verifyFileCollection(access.grant.remote, cancellation)
        cancellation.check()
        access.requireCurrent()
        return NextcloudUploadFolder(access.grant, access.requireCurrent) { uploadId, size ->
            access.client.nextcloudOriginalUpload(access.grant.remote, uploadId, size, access.requireCurrent)
        }
    }

    internal fun originalsDeletionStage(
        scope: DavUploadJournal.Scope, uploadId: UUID, cancellation: DavCancellation,
        hasPermission: (DavOriginalsFolderGrant) -> Boolean,
    ): DavGenericUploadStage {
        if (!scope.applyDeletions) throw DavAccountException("dav_original_not_granted")
        val access = originalsAccess(scope.direction, scope.name, hasPermission, scope.grantId)
        if (!access.grant.applyDeletions) throw DavAccountException("dav_original_not_granted")
        checkedClient(access.snapshot, access.requireCurrent).verifyFileCollection(access.grant.remote, cancellation)
        cancellation.check()
        access.requireCurrent()
        return access.client.originalUploadStage(access.grant.remote, uploadId, access.streaming, access.requireCurrent)
    }

    private class OriginalsAccess(
        val snapshot: Snapshot, val grant: DavOriginalsFolderGrant, val client: DavClient,
        val streaming: OkHttpBoundedTransport, val requireCurrent: () -> Unit,
    )

    private fun originalsAccess(
        direction: DavOriginalsDirection, name: String?, hasPermission: (DavOriginalsFolderGrant) -> Boolean,
        expectedGrantId: String? = null,
    ): OriginalsAccess {
        if (name != null) {
            if (!direction.acceptsOriginal(name)) throw DavAccountException("dav_original_type")
            DavClient.encodedFileFolder(listOf(name))
        }
        val before = synchronized(this) { snapshot() }
        val account = before.configuration?.takeIf { it.davEnabled } ?: throw DavAccountException("not_active")
        val credential = before.secret?.takeIf { it.isNotEmpty() } ?: throw DavAccountException("app_password_missing")
        val grant = account.originals[direction] ?: throw DavAccountException("invalid_originals_grant")
        if (expectedGrantId != null && grant.id != expectedGrantId) throw DavAccountException("conflict")
        val streaming = transport as? OkHttpBoundedTransport ?: throw DavAccountException("dav_stream_unavailable")
        fun requireCurrent() {
            synchronized(this) {
                val current = snapshot()
                val selected = current.configuration?.originals?.get(direction)
                // Changes to another direction or bookkeeping of shared SAF
                // bits do not replace this selection or the authenticated account.
                if (current.configuration?.identity?.storageKey != account.identity.storageKey || !current.configuration.davEnabled ||
                    current.secret != credential || selected?.id != grant.id ||
                    !selected.matches(grant.tree, grant.remote, grant.applyDeletions)) throw DavAccountException("conflict")
                if (!hasPermission(grant)) throw DavAccountException("file_tree_permission_missing")
            }
        }
        requireCurrent()
        val client = DavClient(account.server, account.user, credential, account.accountType, streaming)
        return OriginalsAccess(before, grant, client, streaming, ::requireCurrent)
    }

    private fun updateOriginals(
        previous: Map<DavOriginalsDirection, DavOriginalsFolderGrant>, direction: DavOriginalsDirection,
        selection: DavOriginalsFolderGrant?,
    ): Map<DavOriginalsDirection, DavOriginalsFolderGrant> {
        val grants = previous.toMutableMap()
        val removed = if (selection == null) grants.remove(direction) else grants.put(direction, selection)
        if (removed == null || removed.tree == selection?.tree) return grants
        var owned = removed.ownedRights
        for ((key, remaining) in grants.toMap()) {
            if (remaining.tree != removed.tree) continue
            val shared = owned and key.requiredRights
            grants[key] = remaining.withOwnedRights(remaining.ownedRights or shared)
            owned = owned and shared.inv()
        }
        return grants
    }

    private fun replaceOriginals(before: Snapshot, wanted: DavAccountConfiguration, requireCurrent: () -> Unit): DavAccountStatus {
        if (snapshot().revision != before.revision) throw DavAccountException("conflict")
        requireCurrent()
        try {
            configuration.replace(wanted)
            val after = snapshot()
            if (after.configuration != wanted || after.secret != before.secret) throw DavAccountException("verification_failed")
            requireCurrent()
            epoch++
            cachedDiscovery = null
            return status(snapshot())
        } catch (error: Exception) {
            try {
                val actual = snapshot()
                if (actual.secret != before.secret || actual.configuration !in listOf(before.configuration, wanted))
                    throw DavAccountException("verification_failed")
                if (actual.configuration == wanted) configuration.replace(before.configuration)
                val restored = snapshot()
                if (restored.configuration != before.configuration || restored.secret != before.secret)
                    throw DavAccountException("verification_failed")
            } catch (_: Exception) {
                poisoned = true; cachedDiscovery = null
                throw DavAccountException("verification_failed")
            }
            throw error
        }
    }

    fun discover(expectedRevision: String, cancellation: DavCancellation = DavCancellation()): DavAccountDiscovery {
        cancellation.check()
        val (before,generation) = synchronized(this) {
            val current=snapshot()
            if (current.revision != expectedRevision) throw DavAccountException("conflict")
            if (current.configuration?.davEnabled != true) throw DavAccountException("not_active")
            if (current.secret.isNullOrEmpty()) throw DavAccountException("app_password_missing")
            cancellation.check()
            discoveryGeneration++
            cachedDiscovery=null
            current to discoveryGeneration
        }
        fun requireCurrent() {
            synchronized(this) {
                val current=snapshot()
                if (discoveryGeneration != generation || current.revision != before.revision)
                    throw DavAccountException("conflict")
            }
        }
        val client = checkedClient(before, ::requireCurrent)
        var calendars = emptyList<DavCollection>(); var books = emptyList<DavCollection>(); var code = "none"
        var unavailable: DavException? = null
        fun collections(kind: DavKind): List<DavCollection> = try {
            client.collections(kind, cancellation)
        } catch (error: DavException) {
            if (error.code != "dav_home_missing" && error.status !in setOf(404, 405)) throw error
            unavailable = unavailable ?: error
            emptyList()
        }
        try {
            calendars = collections(DavKind.CALENDAR)
            requireCurrent()
            books = collections(DavKind.ADDRESSBOOK)
            requireCurrent()
            unavailable?.let { failure ->
                if (calendars.isEmpty() && books.isEmpty()) client.verifyFileCollection(emptyList(), cancellation)
                else code = errorCode(failure)
            }
            requireCurrent()
        } catch (error: CancellationException) { throw error }
        catch (error: Exception) { code = errorCode(error) }
        cancellation.check()
        return synchronized(this) {
            requireCurrent()
            val partial = code != "none" && (calendars.isNotEmpty() || books.isNotEmpty())
            val result = DavAccountDiscovery(status(before, calendars, books, true, code), code == "none" || partial, partial)
            cachedDiscovery = result
            result
        }
    }
    companion object {
        fun errorCode(error: Throwable): String = when (error) {
            is DavAccountException -> error.code
            is DavCredentialException -> "secret_service_unavailable"
            is DavException -> when (error.code) {
                "unauthorized" -> "http_401"
                "forbidden" -> "http_403"
                "conflict" -> error.status?.let { "http_$it" } ?: "conflict"
                 "invalid_configuration" -> "invalid_config"
                 "invalid_file_folder" -> "invalid_file_folder"
                "transport_error" -> "network_error"
                "dav_origin_rejected", "malformed_xml", "partial_multistatus", "incomplete_report", "report_outside_collection", "invalid_response", "response_too_large", "incomplete_response" -> "invalid_response"
                "timeout" -> "timeout"
                else -> if (error.status != null) "http_${error.status}" else "nextcloud_error"
            }
            else -> "native_operation_failed"
        }
    }
}
