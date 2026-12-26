package io.gitlab.maik3531.magnolietabletbeta

import io.gitlab.maik3531.magnolienotes.daten.DatenDateiKrypto
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.File
import java.security.MessageDigest
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import javax.crypto.SecretKey

/** Durable authority for a private stage and one conditional publication attempt. */
internal class DavUploadJournal(directory: File, key: () -> SecretKey, private val files: StorageFileOps = NioStorageFileOps) {
    class Scope(val grantId: String, val direction: DavOriginalsDirection, val name: String, val document: String,
                val applyDeletions: Boolean = false) {
        init {
            DavClient.encodedFileFolder(listOf(name))
            if (!grantId.matches(GRANT_ID) || direction.requiredRights != TREE_READ ||
                !direction.acceptsOriginal(name) || !document.startsWith("content://") || document.toByteArray().size > 8192)
                throw DavException("invalid_originals_grant")
        }
    }

    class Staged internal constructor(val uploadId: UUID, val size: Long, val sha256: String, val etag: String)

    class AcknowledgedVersion internal constructor(
        val scope: Scope, val uploadId: UUID, val size: Long, val sha256: String, val etag: String,
    )

    class Publication internal constructor(
        val uploadId: UUID, val etag: String, val acknowledged: Boolean, val acknowledgedVersion: AcknowledgedVersion? = null,
    )

    enum class Deletion { ACKNOWLEDGED, ABSENT_WITHOUT_ACK }
    class DeletionCandidate internal constructor(val scope: Scope, val uploadId: UUID)

    // Stored by ordinal. Keep all existing values in place.
    private enum class Phase {
        READY, SENDING, STAGED, PUBLISHING, PUBLISHED, MATCHED, MOVE_ACKNOWLEDGED, MATCHED_AFTER_ACK, OBSERVED_OCCUPIED,
        PUBLISHED_ACK_BOUND, RETIRED_ACK,
        DELETING, DELETE_ACKNOWLEDGED, DELETED_ACK_BOUND, DELETED_READBACK, DELETE_CONFLICT
    }
    private data class Predecessor(val id: UUID, val size: Long, val sha: String, val etag: String)
    private data class Record(val id: UUID, val document: String, val size: Long, val sha: String, val phase: Phase,
                              val etag: String? = null, val predecessor: Predecessor? = null)

    private val root = files.ensurePrivateDirectory(directory, create = true)
    private val crypto = DatenDateiKrypto(key)

    fun stage(scope: Scope, original: DavGenericUploadStage.Original, cancellation: DavCancellation,
              requireCurrent: () -> Unit, remote: (UUID) -> DavGenericUploadStage): Staged =
        withJob(scope, original, cancellation, requireCurrent, remote) { job ->
            val saved = job.load()
            if (saved.predecessor != null) throw DavException("dav_original_move_uncertain")
            val record = job.stage(saved)
            Staged(record.id, record.size, record.sha, requireNotNull(record.etag))
        }

    fun publishNew(scope: Scope, original: DavGenericUploadStage.Original, cancellation: DavCancellation,
                   requireCurrent: () -> Unit, remote: (UUID) -> DavGenericUploadStage): Publication =
        withJob(scope, original, cancellation, requireCurrent, remote) { it.publishNew() }

    fun publishWithUpdates(scope: Scope, original: DavGenericUploadStage.Original, cancellation: DavCancellation,
                           requireCurrent: () -> Unit, requireWrite: () -> Unit,
                           remote: (UUID) -> DavGenericUploadStage): Publication =
        withJob(scope, original, cancellation, requireCurrent, remote) { it.publishNew(requireWrite, allowReplacement = true) }

    fun publishNextcloud(scope: Scope, original: DavGenericUploadStage.Original, cancellation: DavCancellation,
                         requireCurrent: () -> Unit, requireWrite: () -> Unit, chunks: DavNextcloudChunkJournal,
                         allowReplacement: Boolean = false,
                         upload: (UUID) -> DavClient.NextcloudOriginalUpload): Publication =
        withJob(scope, original, cancellation, requireCurrent, { upload(it).assemblyStage() }) { job ->
            job.publishNew(requireWrite, allowReplacement) { id ->
                chunks.assemble(scope, original, upload(id), cancellation, requireAcknowledgement = true,
                    requireWrite = requireWrite, requireCurrent = requireCurrent)
            }
        }

    fun deletionCandidates(grantId: String, direction: DavOriginalsDirection, cancellation: DavCancellation,
                           requireCurrent: () -> Unit): List<DeletionCandidate> {
        cancellation.check()
        requireCurrent()
        val directory = deletionIndex(grantId, direction, create = false) ?: return emptyList()
        val entries = files.children(directory)
        if (entries.size > DavClient.LIST_LIMIT) throw DavException("dav_original_target_unavailable")
        val candidates = mutableListOf<DeletionCandidate>()
        for (entry in entries.sortedBy { it.name }) {
            cancellation.check()
            requireCurrent()
            if (!INDEX_ENTRY.matches(entry.name)) continue
            try {
                val name = readDeletionName(entry) ?: continue
                val path = scopePath(grantId, direction, name)
                if (path.name != entry.name) held()
                val record = read(path) ?: continue
                if (record.phase in DELETE_CANDIDATE_PHASES) {
                    val scope = Scope(grantId, direction, name, record.document, applyDeletions = true)
                    candidates.add(DeletionCandidate(scope, record.id))
                }
            } catch (error: DavException) {
                if (error.code != "dav_original_stage_held") throw error
            }
        }
        cancellation.check()
        requireCurrent()
        return candidates
    }

    fun deletePublished(candidate: DeletionCandidate, cancellation: DavCancellation, requireCurrent: () -> Unit,
                        requireMissingSource: () -> Unit, remote: (UUID) -> DavGenericUploadStage): Deletion {
        val scope = candidate.scope
        if (!scope.applyDeletions) throw DavException("dav_original_not_granted")
        return withRecord(scope, cancellation, requireCurrent) { path, current ->
            val saved = read(path)?.takeIf { it.document == scope.document && it.id == candidate.uploadId }
                ?: throw DavException("dav_original_not_granted")
            if (saved.phase !in DELETE_READBACK_PHASES && saved.phase != Phase.PUBLISHED_ACK_BOUND)
                throw DavException("dav_original_not_granted")
            requireMissingSource()
            val stage = remote(saved.id)
            val record = if (saved.phase == Phase.PUBLISHED_ACK_BOUND) {
                val owned = AcknowledgedVersion(scope, saved.id, saved.size, saved.sha, requireNotNull(saved.etag))
                try {
                    stage.deleteOwned(owned, cancellation, requireMissingSource) {
                        write(path, saved.copy(phase = Phase.DELETING), current)
                    }
                } catch (error: DavException) {
                    if (changedPublishedVersion(error) ||
                        (error.code == "dav_original_delete_rejected" && error.status in setOf(404, 412)))
                        write(path, saved.copy(phase = Phase.DELETE_CONFLICT), current)
                    throw error
                }
                saved.copy(phase = Phase.DELETE_ACKNOWLEDGED).also { write(path, it, current) }
            } else saved
            stage.readDeletion(scope.name, cancellation)
            requireMissingSource()
            val acknowledged = record.phase == Phase.DELETE_ACKNOWLEDGED || record.phase == Phase.DELETED_ACK_BOUND
            val retired = record.copy(phase = if (acknowledged) Phase.DELETED_ACK_BOUND else Phase.DELETED_READBACK)
            if (retired != record) write(path, retired, current)
            current()
            if (acknowledged) Deletion.ACKNOWLEDGED else Deletion.ABSENT_WITHOUT_ACK
        }
    }

    private fun <T> withJob(scope: Scope, original: DavGenericUploadStage.Original, cancellation: DavCancellation,
                             requireCurrent: () -> Unit, remote: (UUID) -> DavGenericUploadStage, work: (Job) -> T): T =
        withRecord(scope, cancellation, requireCurrent) { path, current ->
            work(Job(path, scope, original, cancellation, current, remote))
        }

    private fun <T> withRecord(scope: Scope, cancellation: DavCancellation, requireCurrent: () -> Unit,
                               work: (File, () -> Unit) -> T): T {
        val path = scopePath(scope.grantId, scope.direction, scope.name)
        if (!owners.add(path.absolutePath)) throw DavException("dav_original_stage_busy")
        fun current() {
            cancellation.check()
            requireCurrent()
        }
        try {
            current()
            files.syncDirectory(root)
            return work(path, ::current)
        } finally { owners.remove(path.absolutePath) }
    }

    private inner class Job(val path: File, val scope: Scope, val original: DavGenericUploadStage.Original,
                            val cancellation: DavCancellation, val current: () -> Unit, val remote: (UUID) -> DavGenericUploadStage) {
        fun load(allowReplacement: Boolean = false, allowReadd: Boolean = false): Record {
            val saved = read(path)
            if (saved?.phase == Phase.DELETING || saved?.phase == Phase.DELETE_ACKNOWLEDGED)
                throw DavException("dav_original_delete_uncertain")
            if (allowReadd && scope.applyDeletions && saved?.phase == Phase.DELETED_ACK_BOUND) {
                // The native source was absent at a confirmed deletion. A
                // fresh original uses a new ID and the ordinary absent-name lane.
                preserve(path, saved, current)
                return newRecord(path, scope, original, current)
            }
            if (saved?.document == scope.document && saved.size == original.size && saved.sha == original.sha256) return saved
            if (saved?.predecessor != null && saved.phase in setOf(Phase.PUBLISHING, Phase.MOVE_ACKNOWLEDGED))
                throw DavException("dav_original_move_uncertain")
            val predecessor = if (allowReplacement && saved?.document == scope.document) {
                when (saved.phase) {
                    Phase.PUBLISHED_ACK_BOUND -> Predecessor(saved.id, saved.size, saved.sha, requireNotNull(saved.etag))
                    Phase.READY, Phase.SENDING, Phase.STAGED -> saved.predecessor
                    else -> null
                }
            } else null
            if (saved != null) preserve(path, saved, current)
            val heldName = saved != null && predecessor == null &&
                (saved.predecessor != null || saved.phase !in setOf(Phase.READY, Phase.SENDING, Phase.STAGED))
            val phase = if (heldName) Phase.OBSERVED_OCCUPIED else Phase.READY
            return newRecord(path, scope, original, current, phase, predecessor)
        }

        fun stage(record: Record, assemble: ((UUID) -> String)? = null): Record {
            if (record.phase !in setOf(Phase.READY, Phase.SENDING, Phase.STAGED))
                throw DavException("dav_original_move_uncertain")
            val etag = if (assemble != null && record.phase != Phase.STAGED) {
                if (record.phase == Phase.READY) write(path, record.copy(phase = Phase.SENDING), current)
                assemble(record.id)
            } else if (record.phase == Phase.READY) {
                write(path, record.copy(phase = Phase.SENDING), current)
                remote(record.id).put(original, cancellation)
            } else {
                try {
                    remote(record.id).verify(original, cancellation)
                } catch (error: DavException) {
                    // The old PUT might still have reached the server. Retain its
                    // own identity; any later PUT must use a different .part.
                    if (record.phase == Phase.SENDING && error.code == "dav_original_head_rejected" && error.status == 404) {
                        preserve(path, record, current)
                        newRecord(path, scope, original, current, predecessor = record.predecessor)
                    }
                    throw error
                }
            }
            val staged = record.copy(phase = Phase.STAGED, etag = etag)
            if (staged != record) write(path, staged, current)
            current()
            return staged
        }

        fun publishNew(requireWrite: () -> Unit = {}, allowReplacement: Boolean = false,
                       assemble: ((UUID) -> String)? = null): Publication {
            val record = load(allowReplacement, allowReadd = true)
            val previous = record.predecessor?.let { AcknowledgedVersion(scope, it.id, it.size, it.sha, it.etag) }
            if (previous != null && !allowReplacement) throw DavException("dav_original_move_uncertain")
            if (scope.applyDeletions) rememberDeletionName(scope, path.name, current)
            if (previous == null && (record.phase == Phase.READY || record.phase == Phase.OBSERVED_OCCUPIED)) {
                val matched = remote(record.id).matchExisting(scope.name, original, cancellation) {
                    if (record.phase == Phase.READY) write(path, record.copy(phase = Phase.OBSERVED_OCCUPIED), current)
                }
                current()
                if (matched != null) return Publication(record.id, matched, acknowledged = false)
                if (record.phase == Phase.OBSERVED_OCCUPIED) throw DavException("dav_original_head_rejected", 404)
            }
            val published = when (record.phase) {
                Phase.DELETING, Phase.DELETE_ACKNOWLEDGED, Phase.DELETED_ACK_BOUND, Phase.DELETED_READBACK,
                Phase.DELETE_CONFLICT -> throw DavException("dav_original_delete_uncertain")
                Phase.OBSERVED_OCCUPIED -> held()
                Phase.PUBLISHING, Phase.PUBLISHED, Phase.MATCHED, Phase.MOVE_ACKNOWLEDGED, Phase.MATCHED_AFTER_ACK,
                Phase.PUBLISHED_ACK_BOUND, Phase.RETIRED_ACK -> {
                    val actual = try {
                        remote(record.id).readMoved(scope.name, original, cancellation)
                    } catch (error: DavException) {
                        if (record.etag != null && record.phase in setOf(Phase.PUBLISHED_ACK_BOUND, Phase.MOVE_ACKNOWLEDGED) &&
                            changedPublishedVersion(error))
                            write(path, record.copy(phase = Phase.RETIRED_ACK), current)
                        throw error
                    }
                    // A readback without the original ACK, or with a different
                    // final ETag, establishes byte equality only.
                    val phase = when (record.phase) {
                        Phase.MOVE_ACKNOWLEDGED, Phase.PUBLISHED_ACK_BOUND ->
                            if (record.etag == actual) Phase.PUBLISHED_ACK_BOUND else Phase.MATCHED_AFTER_ACK
                        Phase.PUBLISHED ->
                            if (record.etag == actual) Phase.PUBLISHED else Phase.MATCHED_AFTER_ACK
                        Phase.MATCHED_AFTER_ACK, Phase.RETIRED_ACK -> Phase.MATCHED_AFTER_ACK
                        else -> Phase.MATCHED
                    }
                    record.copy(phase = phase, etag = actual, predecessor = null)
                }
                Phase.READY, Phase.SENDING, Phase.STAGED -> {
                    if (previous != null && record.phase == Phase.READY) {
                        try { remote(record.id).verifyOwnedPredecessor(previous, cancellation) } catch (error: DavException) {
                            if (changedPublishedVersion(error)) holdOccupied(record)
                            throw error
                        }
                    }
                    val staged = if (record.phase == Phase.STAGED) record else {
                        requireWrite()
                        stage(record, assemble)
                    }
                    var moveETag: String? = null
                    val actual = try {
                        val stage = remote(staged.id)
                        val stageTag = requireNotNull(staged.etag)
                        val acknowledge = { tag: String? ->
                            write(path, staged.copy(phase = Phase.MOVE_ACKNOWLEDGED, etag = tag), current)
                            moveETag = tag
                        }
                        val beforeMove = {
                            requireWrite()
                            if (previous != null) {
                                val latest = DavGenericUploadStage.Original.capture(current, original.read)
                                if (latest.size != original.size || latest.sha256 != original.sha256)
                                    throw DavAccountException("dav_original_source_changed")
                                requireWrite()
                            }
                            write(path, staged.copy(phase = Phase.PUBLISHING), current)
                        }
                        if (previous != null) stage.replaceOwned(previous, original, stageTag, cancellation, acknowledge, beforeMove)
                        else stage.publishNew(scope.name, original, stageTag, cancellation,
                            occupied = { holdOccupied(staged) }, moveAcknowledged = acknowledge, beforeMove = beforeMove)
                    } catch (error: DavException) {
                        // Only an actual negative precondition reply proves the
                        // MOVE did not run. Other failures remain readback-only.
                        val acknowledgedTag = moveETag
                        if (acknowledgedTag != null && changedPublishedVersion(error))
                            write(path, staged.copy(phase = Phase.RETIRED_ACK, etag = acknowledgedTag), current)
                        else if (error.code == "dav_original_move_rejected" && error.status == 412) {
                            if (previous != null) holdOccupied(staged) else write(path, staged, current)
                        } else if (previous != null && changedPublishedVersion(error) && read(path)?.phase == Phase.STAGED)
                            holdOccupied(staged)
                        throw error
                    }
                    val phase = if (moveETag == actual) Phase.PUBLISHED_ACK_BOUND else Phase.PUBLISHED
                    staged.copy(phase = phase, etag = actual, predecessor = null)
                }
            }
            if (published != record) write(path, published, current)
            current()
            val tag = requireNotNull(published.etag)
            val version = if (published.phase == Phase.PUBLISHED_ACK_BOUND)
                AcknowledgedVersion(scope, published.id, published.size, published.sha, tag) else null
            return Publication(published.id, tag, published.phase == Phase.PUBLISHED || version != null, version)
        }

        private fun holdOccupied(record: Record) =
            write(path, record.copy(phase = Phase.OBSERVED_OCCUPIED, etag = null, predecessor = null), current)
    }

    private fun newRecord(path: File, scope: Scope, original: DavGenericUploadStage.Original, current: () -> Unit,
                          phase: Phase = Phase.READY, predecessor: Predecessor? = null): Record =
        Record(UUID.randomUUID(), scope.document, original.size, original.sha256, phase, predecessor = predecessor)
            .also { write(path, it, current) }

    private fun preserve(path: File, record: Record, current: () -> Unit) {
        val archive = File(root, "${path.nameWithoutExtension}-${record.id}.enc")
        val saved = read(archive)
        if (saved == null) write(archive, record, current)
        else if (saved != record) held()
    }

    private fun scopePath(grantId: String, direction: DavOriginalsDirection, name: String) =
        File(root, "${hash("$grantId\u0000${direction.wireName}\u0000$name")}.enc")

    private fun deletionIndex(grantId: String, direction: DavOriginalsDirection, create: Boolean): File? {
        if (!GRANT_ID.matches(grantId) || direction.requiredRights != TREE_READ)
            throw DavException("invalid_originals_grant")
        val path = File(root, "delete-${hash("$grantId\u0000${direction.wireName}")}")
        if (!create && files.stat(path) == null) return null
        val directory = files.ensurePrivateDirectory(path, create = create)
        if (create) files.syncDirectory(root)
        return directory
    }

    private fun rememberDeletionName(scope: Scope, key: String, current: () -> Unit) {
        current()
        val directory = requireNotNull(deletionIndex(scope.grantId, scope.direction, create = true))
        val path = File(directory, key)
        val existing = readDeletionName(path)
        if (existing == scope.name) return
        if (existing != null) held()
        val plain = scope.name.toByteArray(Charsets.UTF_8)
        val encrypted = try { crypto.verschluesseln(plain, deletionNameContext(path)) } finally { plain.fill(0) }
        val temporary = pending(path)
        files.writeAndSync(temporary, encrypted, LIMIT, exclusive = true)
        files.atomicReplace(temporary, path)
        files.syncDirectory(directory)
        if (readDeletionName(path) != scope.name) held()
        current()
    }

    private fun readDeletionName(path: File): String? {
        if (files.stat(pending(path)) != null) held()
        val message = files.read(path, LIMIT) ?: return null
        val plain = try { crypto.entschluesseln(message, deletionNameContext(path)) } catch (_: Exception) { held() }
        return try { plain.toString(Charsets.UTF_8) } finally { plain.fill(0) }
    }

    private fun deletionNameContext(path: File) = "delete-index:${path.parentFile!!.name}:${path.name}"

    private fun pending(path: File) = File(path.parentFile, "${path.name}.pending")

    private fun read(path: File): Record? {
        // An interrupted local replacement is held for recovery, not taken as
        // evidence that a request could never have been sent.
        if (files.stat(pending(path)) != null) held()
        val bytes = files.read(path, LIMIT) ?: return null
        val plain = try { crypto.entschluesseln(bytes, path.name) } catch (_: Exception) { held() }
        return try {
            DataInputStream(ByteArrayInputStream(plain)).use { data ->
                val format = data.readInt()
                if (format != FORMAT && format != FORMAT_REPLACEMENT) held()
                val id = UUID(data.readLong(), data.readLong())
                val document = data.readUTF()
                val size = data.readLong()
                val sha = data.readUTF()
                val phase = Phase.entries.getOrNull(data.readUnsignedByte()) ?: held()
                val etag = data.readUTF().ifEmpty { null }
                val predecessor = if (format == FORMAT_REPLACEMENT) {
                    val previous = Predecessor(UUID(data.readLong(), data.readLong()), data.readLong(), data.readUTF(), data.readUTF())
                    if (previous.id == id || previous.size <= 0 || !SHA.matches(previous.sha) ||
                        !DavOriginalDownload.isStrongETag(previous.etag) || phase !in REPLACEMENT_PHASES) held()
                    previous
                } else null
                val validVersion = when (phase) {
                    Phase.READY, Phase.SENDING, Phase.OBSERVED_OCCUPIED -> etag == null
                    Phase.MOVE_ACKNOWLEDGED -> true
                    else -> etag != null
                }
                if (size <= 0 || !SHA.matches(sha) || !document.startsWith("content://") ||
                    document.toByteArray().size > 8192 || !validVersion ||
                    etag?.let { !DavOriginalDownload.isStrongETag(it) } == true || data.read() != -1) held()
                Record(id, document, size, sha, phase, etag, predecessor)
            }
        } catch (_: java.io.IOException) { held() }
        finally { plain.fill(0) }
    }

    private fun write(path: File, record: Record, current: () -> Unit) {
        current()
        val encoded = ByteArrayOutputStream()
        DataOutputStream(encoded).use { output ->
            output.writeInt(if (record.predecessor != null) FORMAT_REPLACEMENT else FORMAT)
            output.writeLong(record.id.mostSignificantBits)
            output.writeLong(record.id.leastSignificantBits)
            output.writeUTF(record.document)
            output.writeLong(record.size)
            output.writeUTF(record.sha)
            output.writeByte(record.phase.ordinal)
            output.writeUTF(record.etag.orEmpty())
            record.predecessor?.let {
                output.writeLong(it.id.mostSignificantBits)
                output.writeLong(it.id.leastSignificantBits)
                output.writeLong(it.size)
                output.writeUTF(it.sha)
                output.writeUTF(it.etag)
            }
        }
        val plain = encoded.toByteArray()
        val bytes = try { crypto.verschluesseln(plain, path.name) } finally { plain.fill(0) }
        val pending = pending(path)
        files.writeAndSync(pending, bytes, LIMIT, exclusive = true)
        files.atomicReplace(pending, path)
        files.syncDirectory(root)
        if (read(path) != record) held()
        current()
    }

    private companion object {
        fun changedPublishedVersion(error: DavException): Boolean = when (error.code) {
            "dav_original_changed", "dav_original_size_changed" -> true
            "dav_original_head_rejected" -> error.status == 404
            "dav_original_range_changed" -> error.status in setOf(404, 412)
            else -> false
        }

        const val FORMAT = 1
        const val FORMAT_REPLACEMENT = 2
        const val LIMIT = 32_768
        val REPLACEMENT_PHASES = setOf(Phase.READY, Phase.SENDING, Phase.STAGED, Phase.PUBLISHING,
            Phase.MOVE_ACKNOWLEDGED, Phase.RETIRED_ACK)
        val DELETE_READBACK_PHASES = setOf(Phase.DELETING, Phase.DELETE_ACKNOWLEDGED, Phase.DELETED_ACK_BOUND, Phase.DELETED_READBACK)
        val DELETE_CANDIDATE_PHASES = setOf(Phase.PUBLISHED_ACK_BOUND, Phase.DELETING, Phase.DELETE_ACKNOWLEDGED)
        val GRANT_ID = Regex("[0-9a-f]{32}")
        val SHA = Regex("[0-9a-f]{64}")
        val INDEX_ENTRY = Regex("[0-9a-f]{64}\\.enc")
        val owners = ConcurrentHashMap.newKeySet<String>()
        fun hash(value: String): String = MessageDigest.getInstance("SHA-256").digest(value.toByteArray())
            .joinToString("") { "%02x".format(it.toInt() and 0xff) }
        fun held(): Nothing = throw DavException("dav_original_stage_held")
    }
}
