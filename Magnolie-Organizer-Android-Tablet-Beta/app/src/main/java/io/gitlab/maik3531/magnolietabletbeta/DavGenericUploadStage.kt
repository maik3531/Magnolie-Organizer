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
    class Original(val size: Long, val sha256: String, val open: () -> InputStream) {
        init {
            if (size <= 0 || !sha256.matches(Regex("[0-9a-f]{64}"))) throw DavException("dav_original_changed")
        }
    }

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
                    original.open().use { input ->
                        var remaining = original.size
                        while (remaining > 0) {
                            current()
                            val count = input.read(buffer, 0, minOf(remaining, buffer.size.toLong()).toInt())
                            current()
                            if (count <= 0) throw DavException("dav_original_size_changed")
                            digest.update(buffer, 0, count)
                            remaining -= count
                            if (remaining == 0L && (input.read() != -1 || hex(digest.digest()) != original.sha256))
                                throw DavException("dav_original_changed")
                            current()
                            sink.write(buffer, 0, count)
                        }
                    }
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

    private fun hex(bytes: ByteArray) = bytes.joinToString("") { "%02x".format(it.toInt() and 0xff) }
}
