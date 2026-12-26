package io.gitlab.maik3531.magnolietabletbeta

import io.gitlab.maik3531.magnolienotes.daten.DatenDateiKrypto
import java.io.ByteArrayOutputStream
import java.io.DataOutputStream
import java.io.File
import java.security.MessageDigest
import java.util.concurrent.ConcurrentHashMap
import javax.crypto.SecretKey

/** Separate, authenticated receipts for one original and one Nextcloud upload collection. */
internal class DavNextcloudChunkJournal(directory: File, key: () -> SecretKey, private val files: StorageFileOps = NioStorageFileOps) {
    private enum class Phase { PUTTING, ACKNOWLEDGED, CONFIRMED }
    private data class Part(val phase: Phase, val sha: String, val tag: String? = null)
    private val root = files.ensurePrivateDirectory(directory, create = true)
    private val crypto = DatenDateiKrypto(key)

    fun send(scope: DavUploadJournal.Scope, original: DavGenericUploadStage.Original, upload: DavClient.NextcloudOriginalUpload,
             cancellation: DavCancellation, requireCurrent: () -> Unit): Map<Int, DavClient.NextcloudChunkReceipt> =
        withJob(scope, original, upload, cancellation, requireCurrent) { it.completeParts() }

    fun assemble(scope: DavUploadJournal.Scope, original: DavGenericUploadStage.Original, upload: DavClient.NextcloudOriginalUpload,
                 cancellation: DavCancellation, requireAcknowledgement: Boolean = false,
                 requireWrite: () -> Unit = {}, requireCurrent: () -> Unit): String =
        withJob(scope, original, upload, cancellation, requireCurrent, requireWrite) { it.assemble(requireAcknowledgement) }

    private fun <T> withJob(scope: DavUploadJournal.Scope, original: DavGenericUploadStage.Original,
                            upload: DavClient.NextcloudOriginalUpload, cancellation: DavCancellation,
                            requireCurrent: () -> Unit, requireWrite: () -> Unit = {}, work: (Job) -> T): T {
        val id = jobId(scope, original, upload)
        val path = File(root, id)
        if (!owners.add(path.absolutePath)) throw DavException("dav_original_stage_busy")
        fun current() {
            cancellation.check()
            requireCurrent()
        }
        try {
            current()
            val directory = files.ensurePrivateDirectory(path, create = true)
            files.syncDirectory(root)
            files.syncDirectory(directory)
            return work(Job(id, directory, upload, original, cancellation, ::current, requireWrite))
        } finally { owners.remove(path.absolutePath) }
    }

    private inner class Job(val id: String, val directory: File, val upload: DavClient.NextcloudOriginalUpload,
                            val original: DavGenericUploadStage.Original, val cancellation: DavCancellation,
                            val current: () -> Unit, val requireWrite: () -> Unit) {
        private val head = File(directory, "collection.enc")

        fun completeParts(): Map<Int, DavClient.NextcloudChunkReceipt> {
            val plan = DavNextcloudSource.prepare(upload, original, cancellation, current)
            create()
            val retained = retained(plan)
            val missing = upload.missing(retained, cancellation)
            plan.sendMissing(missing.toSet(), cancellation, current) { number, part ->
                retained[number] = send(number, part)
            }
            if (upload.missing(retained, cancellation).isNotEmpty()) throw DavException("dav_chunk_incomplete")
            current()
            return retained.toMap()
        }

        fun assemble(requireAcknowledgement: Boolean): String {
            val state = read(head)
            val tag = when (state) {
                "assembling", "assembled", "assembly-acknowledged" -> upload.readAssembly(original, cancellation)
                else -> try {
                    upload.assemble(completeParts(), original, cancellation,
                        beforeMove = { requireWrite(); write(head, "assembling") },
                        moveAcknowledged = { write(head, "assembly-acknowledged") })
                } catch (error: DavException) {
                    if (error.code == "dav_original_move_rejected" && error.status == 412) write(head, "assembly-conflict")
                    throw error
                }
            }
            // After a lost reply the matching bytes can be read, but cannot
            // give us write authority over a stage whose creation was not acknowledged.
            if (state in setOf("assembling", "assembled") && requireAcknowledgement)
                throw DavException("dav_original_move_uncertain")
            current()
            return tag
        }

        private fun create() {
            when (read(head)) {
                null -> {
                    if (files.children(directory).isNotEmpty()) held()
                    upload.start(cancellation) { requireWrite(); write(head, "creating") }
                    write(head, "active")
                }
                "active" -> Unit
                // A public root with an unobserved MKCOL reply does not
                // establish the original authorization for this collection.
                else -> held()
            }
        }

        private fun retained(plan: DavNextcloudSource): MutableMap<Int, DavClient.NextcloudChunkReceipt> {
            val result = mutableMapOf<Int, DavClient.NextcloudChunkReceipt>()
            for (file in files.children(directory)) {
                current()
                if (file == head) continue
                val part = PART_FILE.matchEntire(file.name)?.groupValues?.get(1)?.toIntOrNull() ?: held()
                val record = parse(read(file) ?: held())
                if (!plan.matches(part, record.sha)) held()
                val tag = record.tag ?: continue
                val expected = DavClient.NextcloudChunkReceipt(upload.chunk(part).size, tag)
                if (record.phase == Phase.ACKNOWLEDGED) {
                    val actual = try { upload.receipt(part, cancellation) } catch (error: DavException) {
                        if (error.code == "http_404" && error.status == 404) continue
                        throw error
                    }
                    if (actual != expected) throw DavException("dav_chunk_changed")
                    writePart(file, record.copy(phase = Phase.CONFIRMED))
                }
                result[part] = expected
            }
            return result
        }

        private fun send(number: Int, part: DavGenericUploadStage.Original): DavClient.NextcloudChunkReceipt {
            val file = File(directory, "chunk-$number.enc")
            var acknowledged = false
            val receipt = upload.putChunk(number, part, cancellation, beforePut = {
                requireWrite()
                writePart(file, Part(Phase.PUTTING, part.sha256))
            }, putAcknowledged = { tag ->
                writePart(file, Part(Phase.ACKNOWLEDGED, part.sha256, tag))
                acknowledged = true
            })
            if (!acknowledged) held()
            writePart(file, Part(Phase.CONFIRMED, part.sha256, receipt.etag))
            return receipt
        }

        private fun writePart(path: File, part: Part) = write(path, "${part.phase.name}\n${part.sha}\n${part.tag.orEmpty()}")

        private fun read(path: File): String? {
            if (files.stat(pending(path)) != null) held()
            val bytes = files.read(path, LIMIT) ?: return null
            val plain = try { crypto.entschluesseln(bytes, "$id-${path.name}") } catch (_: Exception) { held() }
            return try { plain.toString(Charsets.UTF_8) } finally { plain.fill(0) }
        }

        private fun write(path: File, text: String) {
            current()
            val plain = text.toByteArray(Charsets.UTF_8)
            val bytes = try { crypto.verschluesseln(plain, "$id-${path.name}") } finally { plain.fill(0) }
            val temporary = pending(path)
            files.writeAndSync(temporary, bytes, LIMIT, exclusive = true)
            files.atomicReplace(temporary, path)
            files.syncDirectory(directory)
            if (read(path) != text) held()
            current()
        }

        private fun pending(path: File) = File(directory, "${path.name}.pending")
    }

    private fun jobId(scope: DavUploadJournal.Scope, original: DavGenericUploadStage.Original,
                      upload: DavClient.NextcloudOriginalUpload): String {
        val data = ByteArrayOutputStream()
        DataOutputStream(data).use { output ->
            output.writeUTF(scope.grantId)
            output.writeUTF(scope.direction.wireName)
            output.writeUTF(scope.name)
            output.writeUTF(scope.document)
            output.writeUTF(upload.stage.toASCIIString())
            output.writeLong(original.size)
            output.writeUTF(original.sha256)
        }
        return MessageDigest.getInstance("SHA-256").digest(data.toByteArray()).joinToString("") { "%02x".format(it.toInt() and 0xff) }
    }

    private companion object {
        const val LIMIT = 16_384
        val PART_FILE = Regex("chunk-([1-9][0-9]{0,3})\\.enc")
        val SHA = Regex("[0-9a-f]{64}")
        val owners = ConcurrentHashMap.newKeySet<String>()
        fun held(): Nothing = throw DavException("dav_chunk_journal_held")
        fun parse(text: String): Part {
            val fields = text.split('\n')
            if (fields.size != 3 || !SHA.matches(fields[1])) held()
            val phase = Phase.entries.firstOrNull { it.name == fields[0] } ?: held()
            val tag = fields[2].ifEmpty { null }
            if (tag != null && !DavOriginalDownload.isStrongETag(tag) ||
                phase == Phase.PUTTING && tag != null || phase == Phase.CONFIRMED && tag == null) held()
            return Part(phase, fields[1], tag)
        }
    }
}
