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

/** Durable authority for the private .part stage only. No final-name or deletion receipt. */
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

    private enum class Phase { READY, SENDING, STAGED }
    private data class Record(val id: UUID, val document: String, val size: Long, val sha: String, val phase: Phase,
                              val etag: String? = null)

    private val root = files.ensurePrivateDirectory(directory, create = true)
    private val crypto = DatenDateiKrypto(key)

    fun stage(scope: Scope, original: DavGenericUploadStage.Original, cancellation: DavCancellation,
              requireCurrent: () -> Unit, remote: (UUID) -> DavGenericUploadStage): Staged {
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
            val saved = read(path)
            val record = if (saved?.document == scope.document && saved.size == original.size && saved.sha == original.sha256)
                saved
            else {
                if (saved != null) preserve(path, saved, ::current)
                newRecord(path, scope, original, ::current)
            }
            val stage = remote(record.id)
            val etag = if (record.phase == Phase.READY) {
                write(path, record.copy(phase = Phase.SENDING), ::current)
                stage.put(original, cancellation)
            } else {
                try {
                    stage.verify(original, cancellation)
                } catch (error: DavException) {
                    // The old PUT might still have reached the server. Retain its
                    // own identity; any later PUT must use a different .part.
                    if (record.phase == Phase.SENDING && error.code == "dav_original_head_rejected" && error.status == 404) {
                        preserve(path, record, ::current)
                        newRecord(path, scope, original, ::current)
                    }
                    throw error
                }
            }
            val staged = record.copy(phase = Phase.STAGED, etag = etag)
            if (staged != record) write(path, staged, ::current)
            current()
            return Staged(record.id, record.size, record.sha, etag)
        } finally { owners.remove(path.absolutePath) }
    }

    private fun newRecord(path: File, scope: Scope, original: DavGenericUploadStage.Original, current: () -> Unit): Record =
        Record(UUID.randomUUID(), scope.document, original.size, original.sha256, Phase.READY).also { write(path, it, current) }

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
                if (size <= 0 || !SHA.matches(sha) || !document.startsWith("content://") ||
                    document.toByteArray().size > 8192 || (phase == Phase.STAGED) != (etag != null) ||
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
