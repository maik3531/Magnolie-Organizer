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
    class Scope(val grantId: String, val direction: DavOriginalsDirection, val name: String, val document: String) {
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

    // Stored by ordinal in format 1. Keep all existing values in place.
    private enum class Phase {
        READY, SENDING, STAGED, PUBLISHING, PUBLISHED, MATCHED, MOVE_ACKNOWLEDGED, MATCHED_AFTER_ACK, OBSERVED_OCCUPIED,
        PUBLISHED_ACK_BOUND, RETIRED_ACK
    }
    private data class Record(val id: UUID, val document: String, val size: Long, val sha: String, val phase: Phase,
                              val etag: String? = null)

    private val root = files.ensurePrivateDirectory(directory, create = true)
    private val crypto = DatenDateiKrypto(key)

    fun stage(scope: Scope, original: DavGenericUploadStage.Original, cancellation: DavCancellation,
              requireCurrent: () -> Unit, remote: (UUID) -> DavGenericUploadStage): Staged =
        withJob(scope, original, cancellation, requireCurrent, remote) { job ->
            val record = job.stage(job.load())
            Staged(record.id, record.size, record.sha, requireNotNull(record.etag))
        }

    fun publishNew(scope: Scope, original: DavGenericUploadStage.Original, cancellation: DavCancellation,
                   requireCurrent: () -> Unit, remote: (UUID) -> DavGenericUploadStage): Publication =
        withJob(scope, original, cancellation, requireCurrent, remote) { it.publishNew() }

    fun publishNextcloud(scope: Scope, original: DavGenericUploadStage.Original, cancellation: DavCancellation,
                         requireCurrent: () -> Unit, requireWrite: () -> Unit, chunks: DavNextcloudChunkJournal,
                         upload: (UUID) -> DavClient.NextcloudOriginalUpload): Publication =
        withJob(scope, original, cancellation, requireCurrent, { upload(it).assemblyStage() }) { job ->
            job.publishNew(requireWrite) { id ->
                chunks.assemble(scope, original, upload(id), cancellation, requireAcknowledgement = true,
                    requireWrite = requireWrite, requireCurrent = requireCurrent)
            }
        }

    private fun <T> withJob(scope: Scope, original: DavGenericUploadStage.Original, cancellation: DavCancellation,
                            requireCurrent: () -> Unit, remote: (UUID) -> DavGenericUploadStage, work: (Job) -> T): T {
        val name = "${scope.grantId}\u0000${scope.direction.wireName}\u0000${scope.name}"
        val path = File(root, "${hash(name)}.enc")
        if (!owners.add(path.absolutePath)) throw DavException("dav_original_stage_busy")
        fun current() {
            cancellation.check()
            requireCurrent()
        }
        try {
            current()
            files.syncDirectory(root)
            return work(Job(path, scope, original, cancellation, ::current, remote))
        } finally { owners.remove(path.absolutePath) }
    }

    private inner class Job(val path: File, val scope: Scope, val original: DavGenericUploadStage.Original,
                            val cancellation: DavCancellation, val current: () -> Unit, val remote: (UUID) -> DavGenericUploadStage) {
        fun load(): Record {
            val saved = read(path)
            if (saved?.document == scope.document && saved.size == original.size && saved.sha == original.sha256) return saved
            if (saved != null) preserve(path, saved, current)
            val phase = if (saved != null && saved.phase !in setOf(Phase.READY, Phase.SENDING, Phase.STAGED))
                Phase.OBSERVED_OCCUPIED else Phase.READY
            return newRecord(path, scope, original, current, phase)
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
                        newRecord(path, scope, original, current)
                    }
                    throw error
                }
            }
            val staged = record.copy(phase = Phase.STAGED, etag = etag)
            if (staged != record) write(path, staged, current)
            current()
            return staged
        }

        fun publishNew(requireWrite: () -> Unit = {}, assemble: ((UUID) -> String)? = null): Publication {
            val record = load()
            if (record.phase == Phase.READY || record.phase == Phase.OBSERVED_OCCUPIED) {
                val matched = remote(record.id).matchExisting(scope.name, original, cancellation) {
                    if (record.phase == Phase.READY) write(path, record.copy(phase = Phase.OBSERVED_OCCUPIED), current)
                }
                current()
                if (matched != null) return Publication(record.id, matched, acknowledged = false)
                if (record.phase == Phase.OBSERVED_OCCUPIED) throw DavException("dav_original_head_rejected", 404)
            }
            val published = when (record.phase) {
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
                    record.copy(phase = phase, etag = actual)
                }
                Phase.READY, Phase.SENDING, Phase.STAGED -> {
                    val staged = if (record.phase == Phase.STAGED) record else stage(record, assemble)
                    var moveETag: String? = null
                    val actual = try {
                        remote(staged.id).publishNew(scope.name, original, requireNotNull(staged.etag), cancellation,
                            occupied = { write(path, staged.copy(phase = Phase.OBSERVED_OCCUPIED, etag = null), current) },
                            moveAcknowledged = { tag ->
                                write(path, staged.copy(phase = Phase.MOVE_ACKNOWLEDGED, etag = tag), current)
                                moveETag = tag
                            }) {
                            requireWrite()
                            write(path, staged.copy(phase = Phase.PUBLISHING), current)
                        }
                    } catch (error: DavException) {
                        // Only an actual negative precondition reply proves the
                        // MOVE did not run. Other failures remain readback-only.
                        val acknowledgedTag = moveETag
                        if (acknowledgedTag != null && changedPublishedVersion(error))
                            write(path, staged.copy(phase = Phase.RETIRED_ACK, etag = acknowledgedTag), current)
                        else if (error.code == "dav_original_move_rejected" && error.status == 412)
                            write(path, staged, current)
                        throw error
                    }
                    val phase = if (moveETag == actual) Phase.PUBLISHED_ACK_BOUND else Phase.PUBLISHED
                    staged.copy(phase = phase, etag = actual)
                }
            }
            if (published != record) write(path, published, current)
            current()
            val tag = requireNotNull(published.etag)
            val version = if (published.phase == Phase.PUBLISHED_ACK_BOUND)
                AcknowledgedVersion(scope, published.id, published.size, published.sha, tag) else null
            return Publication(published.id, tag, published.phase == Phase.PUBLISHED || version != null, version)
        }
    }

    private fun newRecord(path: File, scope: Scope, original: DavGenericUploadStage.Original, current: () -> Unit,
                          phase: Phase = Phase.READY): Record =
        Record(UUID.randomUUID(), scope.document, original.size, original.sha256, phase).also { write(path, it, current) }

    private fun preserve(path: File, record: Record, current: () -> Unit) {
        val archive = File(root, "${path.nameWithoutExtension}-${record.id}.enc")
        val saved = read(archive)
        if (saved == null) write(archive, record, current)
        else if (saved != record) held()
    }

    private fun pending(path: File) = File(root, "${path.name}.pending")

    private fun read(path: File): Record? {
        // An interrupted local replacement is held for recovery, not taken as
        // evidence that a request could never have been sent.
        if (files.stat(pending(path)) != null) held()
        val bytes = files.read(path, LIMIT) ?: return null
        val plain = try { crypto.entschluesseln(bytes, path.name) } catch (_: Exception) { held() }
        return try {
            DataInputStream(ByteArrayInputStream(plain)).use { data ->
                if (data.readInt() != FORMAT) held()
                val id = UUID(data.readLong(), data.readLong())
                val document = data.readUTF()
                val size = data.readLong()
                val sha = data.readUTF()
                val phase = Phase.entries.getOrNull(data.readUnsignedByte()) ?: held()
                val etag = data.readUTF().ifEmpty { null }
                val validVersion = when (phase) {
                    Phase.READY, Phase.SENDING, Phase.OBSERVED_OCCUPIED -> etag == null
                    Phase.MOVE_ACKNOWLEDGED -> true
                    else -> etag != null
                }
                if (size <= 0 || !SHA.matches(sha) || !document.startsWith("content://") ||
                    document.toByteArray().size > 8192 || !validVersion ||
                    etag?.let { !DavOriginalDownload.isStrongETag(it) } == true || data.read() != -1) held()
                Record(id, document, size, sha, phase, etag)
            }
        } catch (_: java.io.IOException) { held() }
        finally { plain.fill(0) }
    }

    private fun write(path: File, record: Record, current: () -> Unit) {
        current()
        val encoded = ByteArrayOutputStream()
        DataOutputStream(encoded).use { output ->
            output.writeInt(FORMAT)
            output.writeLong(record.id.mostSignificantBits)
            output.writeLong(record.id.leastSignificantBits)
            output.writeUTF(record.document)
            output.writeLong(record.size)
            output.writeUTF(record.sha)
            output.writeByte(record.phase.ordinal)
            output.writeUTF(record.etag.orEmpty())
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
        const val LIMIT = 32_768
        val GRANT_ID = Regex("[0-9a-f]{32}")
        val SHA = Regex("[0-9a-f]{64}")
        val owners = ConcurrentHashMap.newKeySet<String>()
        fun hash(value: String): String = MessageDigest.getInstance("SHA-256").digest(value.toByteArray())
            .joinToString("") { "%02x".format(it.toInt() and 0xff) }
        fun held(): Nothing = throw DavException("dav_original_stage_held")
    }
}
