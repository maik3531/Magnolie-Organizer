package io.gitlab.maik3531.magnolietabletbeta

import java.io.InputStream
import java.io.OutputStream
import java.net.URI
import java.security.MessageDigest
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody
import okio.BufferedSink

/** Unpublished generic DAV stage. The worker must journal the stage ID before
 * sending bytes. A lost PUT reply can be resolved by a separate verify call. */
internal class DavGenericUploadStage(
    private val uri: URI,
    private val authorization: String,
    private val transport: OkHttpBoundedTransport,
    private val requireCurrent: () -> Unit,
) {
    class Original(val size: Long, val sha256: String, val read: ((InputStream) -> Unit) -> Unit) {
        init {
            if (size <= 0 || !sha256.matches(Regex("[0-9a-f]{64}"))) throw DavException("dav_original_changed")
        }

        companion object {
            fun capture(current: () -> Unit, read: ((InputStream) -> Unit) -> Unit): Original {
                var size = 0L
                val sha256 = MessageDigest.getInstance("SHA-256")
                val buffer = ByteArray(65_536)
                try {
                    current()
                    read { input ->
                        while (true) {
                            current()
                            val count = input.read(buffer)
                            current()
                            if (count < 0) break
                            if (count == 0 || size > Long.MAX_VALUE - count) throw DavException("dav_original_size_changed")
                            sha256.update(buffer, 0, count)
                            size += count
                        }
                    }
                    current()
                    return Original(size, hex(sha256.digest()), read)
                } finally { buffer.fill(0) }
            }
        }
    }

    internal fun checkCurrent() = requireCurrent()

    fun put(original: Original, cancellation: DavCancellation): String {
        fun current() {
            cancellation.check()
            requireCurrent()
        }
        val request = object : RequestBody() {
            override fun contentType() = "application/octet-stream".toMediaType()
            override fun contentLength() = original.size
            override fun isOneShot() = true

            override fun writeTo(sink: BufferedSink) {
                current()
                val digest = MessageDigest.getInstance("SHA-256")
                val buffer = ByteArray(65_536)
                try {
                    var last = 0
                    original.read { input ->
                        if (last != 0) throw DavException("dav_original_changed")
                        var remaining = original.size
                        while (remaining > 0) {
                            current()
                            val count = input.read(buffer, 0, minOf(remaining, buffer.size.toLong()).toInt())
                            current()
                            if (count <= 0) throw DavException("dav_original_size_changed")
                            digest.update(buffer, 0, count)
                            remaining -= count
                            if (remaining == 0L) {
                                if (input.read() != -1 || hex(digest.digest()) != original.sha256)
                                    throw DavException("dav_original_changed")
                                last = count
                            } else {
                                current()
                                sink.write(buffer, 0, count)
                            }
                        }
                    }
                    // The native reader also checks provider errors and rechecks
                    // the document entry before the request can send its last block.
                    if (last == 0) throw DavException("dav_original_size_changed")
                    current()
                    sink.write(buffer, 0, last)
                } finally { buffer.fill(0) }
            }
        }
        transport.originalResponse(uri, "PUT", mapOf("Authorization" to authorization, "If-None-Match" to "*"),
            cancellation, requireCurrent, request) { response ->
            if (response.code != 201) throw DavException("dav_original_stage_put_rejected", response.code)
        }
        return verify(original, cancellation)
    }

    fun verify(original: Original, cancellation: DavCancellation): String {
        val reader = DavOriginalDownload(uri, authorization, transport, requireCurrent, null)
        val version = reader.head(cancellation)
        val etag = version.strongETag ?: throw DavException("dav_original_changed")
        if (version.size != original.size) throw DavException("dav_original_size_changed")
        val digest = MessageDigest.getInstance("SHA-256")
        val output = object : OutputStream() {
            override fun write(value: Int) { digest.update(value.toByte()) }
            override fun write(bytes: ByteArray, offset: Int, length: Int) { digest.update(bytes, offset, length) }
        }
        reader.copy(version, 0, output, cancellation)
        if (hex(digest.digest()) != original.sha256) throw DavException("dav_original_changed")
        return etag
    }

    private companion object {
        fun hex(bytes: ByteArray) = bytes.joinToString("") { "%02x".format(it.toInt() and 0xff) }
    }
}
