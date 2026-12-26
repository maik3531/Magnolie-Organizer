package io.gitlab.maik3531.magnolietabletbeta

import io.gitlab.maik3531.magnolienotes.daten.DatenDateiKrypto
import java.io.ByteArrayInputStream
import java.io.ByteArrayOutputStream
import java.io.DataInputStream
import java.io.DataOutputStream
import java.io.File
import java.io.OutputStream
import java.security.MessageDigest
import java.util.UUID
import java.util.concurrent.ConcurrentHashMap
import javax.crypto.SecretKey

/** Unpublished storage. The authenticated head commits only durable blocks.
 * A complete head also binds the SHA of the accepted byte stream, which must
 * match a separate, full read of the stored bytes. */
internal class DavOriginalDownloadStage(
    directory: File, key: () -> SecretKey, private val files: StorageFileOps = NioStorageFileOps,
    private val checkpoint: (String) -> Unit = {},
) {
    private val root = files.ensurePrivateDirectory(directory, create = true)
    private val crypto = DatenDateiKrypto(key)

    class Verified internal constructor(val stageId: String, val size: Long, val sha256: String)

    data class TargetName(val tree: String, val directory: String, val name: String)

    private data class Head(
        val generation: String, val size: Long, val tag: String?, val bytes: Long = 0,
        val expectedSha: String? = null, val retiring: Boolean = false,
    )

    fun prepare(source: DavOriginalDownload, cancellation: DavCancellation): Verified = withJob(source, cancellation, create = true) { job ->
        job.matchedName()
        val version = source.head(cancellation)
        val head = job.prepare(version)
        val completed = if (head.bytes != head.size) {
            val receivedSha = sha256()
            job.readPrefix(head, receivedSha)
            val sink = job.writer(head, receivedSha)
            try {
                source.copy(version, head.bytes, sink, cancellation)
                sink.finish()
            } finally { sink.clear() }
        } else head
        job.verified(completed)
    }

    /** A verified match is a persistent hold on an otherwise absent name.
     * The record never grants permission to replace or recreate a document. */
    fun inspectTarget(source: DavOriginalDownload, receipt: Verified, target: TargetName, cancellation: DavCancellation,
                      inspect: () -> DavDownloadTargetState): DavDownloadTargetState = withJob(source, cancellation) { job ->
        if (receipt.stageId != job.id) fail()
        job.completedHead(receipt)
        val matched = job.matchedName()
        if (matched != null && matched != target) fail()
        job.current()
        val result = inspect()
        job.current()
        if (result == DavDownloadTargetState.MATCHED && matched == null) job.recordMatch(target, receipt)
        if (result == DavDownloadTargetState.ABSENT && matched != null) DavDownloadTargetState.CONFLICT else result
    }

    /** Expected to write only into another unpublished stage, never the final
     * document. The caller must separately read back that destination. */
    fun copyVerified(source: DavOriginalDownload, receipt: Verified,
                     targetStage: OutputStream, cancellation: DavCancellation) = withJob(source, cancellation) { job ->
        if (receipt.stageId != job.id) fail()
        val head = job.completedHead(receipt)
        job.verified(head)
        val copied = sha256()
        job.readPrefix(head, copied) { block ->
            job.current()
            targetStage.write(block)
        }
        if (hex(copied.digest()) != receipt.sha256) fail()
        job.current()
    }

    private fun <T> withJob(source: DavOriginalDownload, cancellation: DavCancellation, create: Boolean = false, work: (Job) -> T): T {
        val jobPath = File(root, source.stageId)
        // Tablet owns one process and shares the storage directory across
        // activities. A reopened instance cannot acquire the same live stage.
        if (!owners.add(jobPath.absolutePath)) throw DavException("dav_original_stage_busy")
        try {
            fun current() {
                cancellation.check()
                source.checkCurrent()
            }
            current()
            val directory = files.ensurePrivateDirectory(jobPath, create = create)
            return work(Job(jobPath.name, directory, ::current))
        } finally { owners.remove(jobPath.absolutePath) }
    }

    private inner class Job(val id: String, val directory: File, val current: () -> Unit) {
        private val headFile = File(directory, "head.enc")
        private val pendingHead = File(directory, "head.pending")
        private val matchIntent = File(directory, "target-match.intent")
        private val matchFile = File(directory, "target-match.enc")
        private val headName = "$id-head"

        fun matchedName(): TargetName? {
            val hasIntent = files.stat(matchIntent) != null
            val hasMatch = files.stat(matchFile) != null
            if (hasIntent != hasMatch) fail()
            if (!hasMatch) return null
            val plain = decrypt(matchFile, "$id-target-match", HEAD_LIMIT)
            try {
                return DataInputStream(ByteArrayInputStream(plain)).use { data ->
                    if (data.readInt() != FORMAT) fail()
                    val target = TargetName(data.readUTF(), data.readUTF(), data.readUTF())
                    if (data.readLong() <= 0 || !shaPattern.matches(data.readUTF()) || data.read() != -1) fail()
                    target
                }
            } catch (_: java.io.IOException) { fail() }
            finally { plain.fill(0) }
        }

        fun recordMatch(target: TargetName, receipt: Verified) {
            val encoded = ByteArrayOutputStream()
            DataOutputStream(encoded).use { output ->
                output.writeInt(FORMAT)
                output.writeUTF(target.tree)
                output.writeUTF(target.directory)
                output.writeUTF(target.name)
                output.writeLong(receipt.size)
                output.writeUTF(receipt.sha256)
            }
            val plain = encoded.toByteArray()
            val ciphertext = try { crypto.verschluesseln(plain, "$id-target-match") } finally { plain.fill(0) }
            current()
            // A missing or partial receipt after this intent holds the name.
            files.writeAndSync(matchIntent, byteArrayOf(1), 1, exclusive = true)
            files.syncDirectory(directory)
            current()
            files.writeAndSync(matchFile, ciphertext, HEAD_LIMIT, exclusive = true)
            files.syncDirectory(directory)
            current()
        }

        fun prepare(version: DavOriginalDownload.Version): Head {
            current()
            val old = readHead(headFile)
            val unpublished = readHead(pendingHead)
            if (unpublished != null) {
                if (old == null && (unpublished.bytes != 0L || unpublished.retiring)) fail()
                current()
                if (!files.delete(pendingHead)) fail()
                files.syncDirectory(directory)
            }
            if (old != null && !old.retiring && old.size == version.size &&
                old.tag == version.strongETag && old.tag != null) {
                removeUncommittedBlock(old)
                return old
            }
            if (old != null) retire(old)
            else if (files.children(directory).isNotEmpty()) fail()
            return Head(UUID.randomUUID().toString(), version.size, version.strongETag).also(::storeHead)
        }

        fun completedHead(receipt: Verified): Head {
            val head = readHead(headFile) ?: fail()
            if (head.retiring || head.size != receipt.size || head.bytes != receipt.size ||
                head.expectedSha != receipt.sha256) fail()
            return head
        }

        fun verified(head: Head): Verified {
            if (head.retiring || head.bytes != head.size || head.expectedSha == null) fail()
            val digest = sha256()
            readPrefix(head, digest)
            val actual = hex(digest.digest())
            if (actual != head.expectedSha) fail()
            current()
            return Verified(id, head.size, actual)
        }

        fun readPrefix(head: Head, digest: MessageDigest, accept: ((ByteArray) -> Unit)? = null) {
            var offset = 0L
            while (offset < head.bytes) {
                current()
                val count = minOf(BLOCK_BYTES.toLong(), head.bytes - offset).toInt()
                val block = readBlock(head, offset, count)
                try {
                    digest.update(block)
                    accept?.invoke(block)
                }
                finally { block.fill(0) }
                offset += count
            }
        }

        fun writer(head: Head, digest: MessageDigest) = Writer(this, head, digest)

        private fun retire(head: Head) {
            if (!head.retiring) storeHead(head.copy(retiring = true))
            val lastPossibleBlock = if (head.bytes == head.size) (head.size - 1) / BLOCK_BYTES else head.bytes / BLOCK_BYTES
            for (file in files.children(directory)) {
                if (file == headFile || file == matchFile || file == matchIntent) continue
                val part = blockName.matchEntire(file.name)?.groupValues?.get(1)?.toLongOrNull() ?: fail()
                if (part > lastPossibleBlock) fail()
                current()
                val offset = part * BLOCK_BYTES
                val length = minOf(BLOCK_BYTES.toLong(), head.size - offset).toInt()
                readBlock(head, offset, length).fill(0)
                if (!files.delete(file)) fail()
            }
            files.syncDirectory(directory)
        }

        private fun removeUncommittedBlock(head: Head) {
            if (head.bytes == head.size) return
            val file = blockFile(head.bytes)
            if (files.stat(file) == null) return
            // The one possible orphan was written but its head did not commit.
            // A bad or unrelated object is held instead of treated as progress.
            val count = minOf(BLOCK_BYTES.toLong(), head.size - head.bytes).toInt()
            readBlock(head, head.bytes, count).fill(0)
            current()
            if (!files.delete(file)) fail()
            files.syncDirectory(directory)
        }

        private fun blockFile(offset: Long) = File(directory, "block-${offset / BLOCK_BYTES}.enc")
        private fun blockID(head: Head, offset: Long) = "$id-${head.generation}-${offset / BLOCK_BYTES}"
        private fun readBlock(head: Head, offset: Long, count: Int): ByteArray =
            decrypt(blockFile(offset), blockID(head, offset), BLOCK_BYTES + SEAL_OVERHEAD).also {
                if (it.size != count) { it.fill(0); fail() }
            }

        fun append(head: Head, bytes: ByteArray, expectedSha: String?): Head {
            current()
            val updated = head.copy(bytes = head.bytes + bytes.size, expectedSha = expectedSha)
            validate(updated)
            val record = blockFile(head.bytes)
            val ciphertext = crypto.verschluesseln(bytes, blockID(head, head.bytes))
            files.writeAndSync(record, ciphertext, BLOCK_BYTES + SEAL_OVERHEAD, exclusive = true)
            files.syncDirectory(directory)
            checkpoint("block-durable")
            storeHead(updated)
            return updated
        }

        private fun readHead(file: File): Head? {
            if (files.stat(file) == null) return null
            val plain = decrypt(file, headName, HEAD_LIMIT)
            try {
                return DataInputStream(ByteArrayInputStream(plain)).use { data ->
                    if (data.readInt() != FORMAT) fail()
                    val generation = data.readUTF()
                    val size = data.readLong()
                    val tag = data.readUTF().ifEmpty { null }
                    val bytes = data.readLong()
                    val sha = data.readUTF().ifEmpty { null }
                    val retiring = data.readBoolean()
                    if (data.read() != -1) fail()
                    Head(generation, size, tag, bytes, sha, retiring).also(::validate)
                }
            } catch (error: java.io.IOException) { fail() }
            finally { plain.fill(0) }
        }

        private fun storeHead(head: Head) {
            validate(head)
            current()
            val encoded = ByteArrayOutputStream()
            DataOutputStream(encoded).use { output ->
                output.writeInt(FORMAT)
                output.writeUTF(head.generation)
                output.writeLong(head.size)
                output.writeUTF(head.tag.orEmpty())
                output.writeLong(head.bytes)
                output.writeUTF(head.expectedSha.orEmpty())
                output.writeBoolean(head.retiring)
            }
            val plain = encoded.toByteArray()
            val ciphertext = try { crypto.verschluesseln(plain, headName) } finally { plain.fill(0) }
            files.writeAndSync(pendingHead, ciphertext, HEAD_LIMIT, exclusive = true)
            current()
            files.atomicReplace(pendingHead, headFile)
            files.syncDirectory(directory)
            checkpoint("head-durable")
        }
    }

    private class Writer(private val job: Job, private var head: Head, private val digest: MessageDigest) : OutputStream() {
        private val buffer = ByteArray(BLOCK_BYTES)
        private var used = 0

        override fun write(value: Int) { write(byteArrayOf(value.toByte()), 0, 1) }

        override fun write(bytes: ByteArray, offset: Int, length: Int) {
            if (offset < 0 || length < 0 || offset > bytes.size - length ||
                length.toLong() > head.size - head.bytes - used) fail()
            var from = offset
            val end = offset + length
            while (from < end) {
                val count = minOf(end - from, buffer.size - used)
                bytes.copyInto(buffer, used, from, from + count)
                digest.update(bytes, from, count)
                used += count
                from += count
                // The last block is not durable progress until HTTP proved
                // exact EOF, even if it happens to contain a full block.
                if (used == buffer.size && head.size - head.bytes > used) {
                    head = job.append(head, buffer, null)
                    used = 0
                }
            }
        }

        fun finish(): Head {
            if (used == 0 || head.size - head.bytes != used.toLong()) fail()
            val last = buffer.copyOf(used)
            return try { job.append(head, last, hex(digest.digest())) }
            finally { last.fill(0) }
        }

        fun clear() { buffer.fill(0) }
    }

    private fun decrypt(file: File, associatedData: String, maximum: Int): ByteArray {
        val bytes = files.read(file, maximum) ?: fail()
        return try { crypto.entschluesseln(bytes, associatedData) }
        catch (_: Exception) { fail() }
    }

    private companion object {
        const val FORMAT = 1
        const val BLOCK_BYTES = 1_048_576
        const val HEAD_LIMIT = 16_384
        const val SEAL_OVERHEAD = 512
        val blockName = Regex("block-(0|[1-9][0-9]{0,18})\\.enc")
        val uuid = Regex("[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}")
        val shaPattern = Regex("[0-9a-f]{64}")
        val owners = ConcurrentHashMap.newKeySet<String>()
        fun sha256(): MessageDigest = MessageDigest.getInstance("SHA-256")
        fun hex(bytes: ByteArray): String = bytes.joinToString("") { "%02x".format(it.toInt() and 0xff) }
        fun fail(): Nothing = throw DavException("dav_original_stage_held")
        fun validate(head: Head) {
            if (!uuid.matches(head.generation) || head.size <= 0 || head.bytes !in 0..head.size ||
                (head.bytes == head.size) != (head.expectedSha != null) ||
                head.expectedSha?.let { !shaPattern.matches(it) } == true ||
                head.bytes < head.size && head.bytes % BLOCK_BYTES != 0L ||
                head.tag?.let { it.length > 8192 || !DavOriginalDownload.isStrongETag(it) } == true)
                fail()
        }
    }
}
