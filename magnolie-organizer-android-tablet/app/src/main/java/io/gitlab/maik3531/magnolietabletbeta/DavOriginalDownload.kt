package io.gitlab.maik3531.magnolietabletbeta

import java.io.OutputStream
import java.net.URI
import java.security.MessageDigest
import okhttp3.Response

/** Network boundary only. The caller owns an unpublished stage and must verify
 * the full staged file before any final publication. */
internal class DavOriginalDownload(
    private val uri: URI,
    private val authorization: String,
    private val transport: OkHttpBoundedTransport,
    private val requireCurrent: () -> Unit,
    private val selectionId: String?,
) {
    class Version internal constructor(internal val source: DavOriginalDownload, val size: Long, val strongETag: String?,
                                       val weakETag: Boolean)

    fun head(cancellation: DavCancellation, observed: () -> Unit = {}): Version =
        transport.originalResponse(uri, "HEAD", mapOf("Authorization" to authorization), cancellation, requireCurrent) { response ->
            if (response.code != 200) throw DavException("dav_original_head_rejected", response.code)
            observed()
            identity(response)
            val length = response.headers.values("Content-Length").singleOrNull()
                ?.takeIf { it.matches(Regex("[0-9]{1,19}")) }?.toLongOrNull()?.takeIf { it > 0 }
                ?: throw DavException("dav_original_size_changed")
            val tags = response.headers.values("ETag")
            if (tags.size > 1) throw DavException("dav_original_changed")
            val tag = tags.singleOrNull()
            Version(this, length, tag?.takeIf(::isStrongETag),
                tag != null && tag.startsWith("W/") && isStrongETag(tag.removePrefix("W/")))
        }

    fun copy(version: Version, offset: Long, stage: OutputStream, cancellation: DavCancellation): Long {
        if (version.source !== this || offset !in 0 until version.size || offset != 0L && version.strongETag == null)
            throw DavException("dav_original_range_changed")
        val headers = mutableMapOf("Authorization" to authorization)
        version.strongETag?.let { headers["If-Match"] = it }
        if (offset > 0) {
            headers["Range"] = "bytes=$offset-"
            headers["If-Range"] = requireNotNull(version.strongETag)
        }
        return transport.originalResponse(uri, "GET", headers, cancellation, requireCurrent) { response ->
            if (response.code != (if (offset == 0L) 200 else 206))
                throw DavException("dav_original_range_changed", response.code)
            identity(response)
            if (version.strongETag != null && response.headers.values("ETag") != listOf(version.strongETag))
                throw DavException("dav_original_changed")
            val range = if (offset == 0L) emptyList() else listOf("bytes $offset-${version.size - 1}/${version.size}")
            if (response.headers.values("Content-Range") != range) throw DavException("dav_original_range_changed")
            val expected = version.size - offset
            val length = response.headers.values("Content-Length")
            if (length.isNotEmpty() && length != listOf(expected.toString())) throw DavException("dav_original_size_changed")
            val input = response.body?.byteStream() ?: throw DavException("incomplete_response")
            val block = ByteArray(65_536)
            var remaining = expected
            while (remaining > 0) {
                cancellation.check()
                requireCurrent()
                val count = input.read(block, 0, minOf(remaining, block.size.toLong()).toInt())
                if (count <= 0) throw DavException("incomplete_response")
                cancellation.check()
                requireCurrent()
                stage.write(block, 0, count)
                remaining -= count
            }
            if (input.read() != -1) throw DavException("dav_original_size_changed")
            expected
        }
    }

    internal fun checkCurrent() = requireCurrent()

    internal val stageId: String get() {
        val scope = selectionId?.takeIf { it.matches(Regex("[a-f0-9]{32}")) }
            ?: throw DavException("invalid_originals_grant")
        val bytes = "magnolie-tablet-original-download-v1\u0000$scope\u0000${uri.toASCIIString()}".toByteArray(Charsets.UTF_8)
        return MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it.toInt() and 0xff) }
    }

    private fun identity(response: Response) {
        val values = response.headers.values("Content-Encoding")
        if (values.isNotEmpty() && (values.size != 1 || !values.single().equals("identity", ignoreCase = true)))
            throw DavException("dav_original_encoding")
    }

    companion object {
        private val strongETag = Regex("\"[\\x21\\x23-\\x7e\\x80-\\xff]*\"")
        internal fun isStrongETag(tag: String) = tag.length <= 8192 && strongETag.matches(tag)
    }
}
