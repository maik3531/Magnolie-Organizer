package io.gitlab.maik3531.magnolietabletbeta

import java.io.ByteArrayInputStream
import java.security.MessageDigest

/** Reopens a native original sequentially; no seek/skip assumption about SAF. */
internal class DavNextcloudSource private constructor(
    private val upload: DavClient.NextcloudOriginalUpload,
    private val original: DavGenericUploadStage.Original,
    private val digests: List<String>,
) {
    fun matches(number: Int, sha256: String): Boolean = digests.getOrNull(number - 1) == sha256

    fun sendMissing(missing: Set<Int>, cancellation: DavCancellation, requireCurrent: () -> Unit,
                    send: (Int, DavGenericUploadStage.Original) -> Unit) {
        if (missing.any { it !in 1..upload.chunkCount }) throw DavException("dav_chunk_changed")
        var finalBytes: ByteArray? = null
        try {
            scan(upload, original, cancellation, requireCurrent) { number, buffer, length, sha ->
                if (sha != digests[number - 1]) throw DavException("dav_original_changed")
                if (number in missing) {
                    if (number == upload.chunkCount) finalBytes = buffer.copyOf(length)
                    else sendPart(number, buffer, length, sha, send)
                }
            }
            // The final part cannot leave the device before exact EOF, the full
            // SHA, and the native reader's closing checks have all succeeded.
            cancellation.check()
            requireCurrent()
            finalBytes?.let { sendPart(upload.chunkCount, it, it.size, digests.last(), send) }
            cancellation.check()
            requireCurrent()
        } finally { finalBytes?.fill(0) }
    }

    companion object {
        fun prepare(upload: DavClient.NextcloudOriginalUpload, original: DavGenericUploadStage.Original,
                    cancellation: DavCancellation, requireCurrent: () -> Unit): DavNextcloudSource {
            val digests = ArrayList<String>(upload.chunkCount)
            scan(upload, original, cancellation, requireCurrent) { _, _, _, sha -> digests.add(sha) }
            return DavNextcloudSource(upload, original, digests)
        }

        private fun scan(upload: DavClient.NextcloudOriginalUpload, original: DavGenericUploadStage.Original,
                         cancellation: DavCancellation, requireCurrent: () -> Unit,
                         visit: (Int, ByteArray, Int, String) -> Unit) {
            val last = upload.chunk(upload.chunkCount)
            if (last.offset + last.size != original.size) throw DavException("dav_original_size_changed")
            fun current() {
                cancellation.check()
                requireCurrent()
            }
            val total = MessageDigest.getInstance("SHA-256")
            val chunkSha = MessageDigest.getInstance("SHA-256")
            val buffer = ByteArray(upload.chunk(1).size.toInt())
            try {
                var opened = false
                current()
                original.read { input ->
                    if (opened) throw DavException("dav_original_changed")
                    opened = true
                    for (number in 1..upload.chunkCount) {
                        val length = upload.chunk(number).size.toInt()
                        var read = 0
                        while (read < length) {
                            current()
                            val count = input.read(buffer, read, minOf(length - read, 65_536))
                            if (count <= 0) throw DavException("dav_original_size_changed")
                            read += count
                        }
                        current()
                        total.update(buffer, 0, length)
                        chunkSha.update(buffer, 0, length)
                        visit(number, buffer, length, hex(chunkSha.digest()))
                    }
                    current()
                    if (input.read() != -1) throw DavException("dav_original_size_changed")
                }
                current()
                if (!opened || hex(total.digest()) != original.sha256) throw DavException("dav_original_changed")
            } finally { buffer.fill(0) }
        }

        private fun sendPart(number: Int, buffer: ByteArray, length: Int, sha: String,
                             send: (Int, DavGenericUploadStage.Original) -> Unit) {
            var live = true
            val part = DavGenericUploadStage.Original(length.toLong(), sha) { consume ->
                if (!live) throw DavException("dav_original_changed")
                ByteArrayInputStream(buffer, 0, length).use(consume)
            }
            try { send(number, part) }
            finally { live = false }
        }

        private fun hex(bytes: ByteArray) = bytes.joinToString("") { "%02x".format(it.toInt() and 0xff) }
    }
}
