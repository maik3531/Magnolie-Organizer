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

    fun put(original: Original, cancellation: DavCancellation): String {
        val request = original.requestBody(cancellation, requireCurrent)
        transport.originalResponse(uri, "PUT", mapOf("Authorization" to authorization, "If-None-Match" to "*"),
            cancellation, requireCurrent, request) { response ->
            if (response.code != 201) throw DavException("dav_original_stage_put_rejected", response.code)
        }
        return verify(original, cancellation)
    }

    fun verify(original: Original, cancellation: DavCancellation): String =
        verify(reader(uri), original.size, original.sha256, cancellation)

    /** An occupied final name can only be read here. Absence is an exact HEAD 404. */
    fun matchExisting(name: String, original: Original, cancellation: DavCancellation, occupied: () -> Unit): String? {
        val target = reader(destination(name))
        val version = try { target.head(cancellation, occupied) } catch (error: DavException) {
            if (error.code == "dav_original_head_rejected" && error.status == 404) return null
            throw error
        }
        return verify(target, original.size, original.sha256, cancellation, version)
    }

    fun publishNew(name: String, original: Original, stagedETag: String, cancellation: DavCancellation,
                   occupied: () -> Unit = {}, moveAcknowledged: (String?) -> Unit = {}, beforeMove: () -> Unit): String {
        val destination = destination(name)
        if (!missing(reader(destination), cancellation, occupied)) throw DavException("dav_original_target_exists", 412)
        if (verify(original, cancellation) != stagedETag) throw DavException("dav_original_changed")
        val headers = mapOf("Overwrite" to "F", "If-Match" to stagedETag)
        return move(destination, original, cancellation, headers, 201, moveAcknowledged, beforeMove)
    }

    /** The journal must bind this ACK-backed predecessor and the new stage to the same selection. */
    fun replaceOwned(previous: DavUploadJournal.AcknowledgedVersion, original: Original, stagedETag: String,
                     cancellation: DavCancellation, moveAcknowledged: (String?) -> Unit,
                     beforeMove: () -> Unit): String {
        val name = previous.scope.name
        val destination = destination(name)
        val condition = "<${uri.toASCIIString()}> (${taggedVersion(stagedETag)}) " +
            "<${destination.toASCIIString()}> (${taggedVersion(previous.etag)})"
        if (verify(original, cancellation) != stagedETag) throw DavException("dav_original_changed")
        verifyOwnedPredecessor(previous, cancellation)
        val headers = mapOf("Overwrite" to "T", "If-Match" to stagedETag, "If" to condition)
        return move(destination, original, cancellation, headers, 204, moveAcknowledged, beforeMove)
    }

    fun verifyOwnedPredecessor(previous: DavUploadJournal.AcknowledgedVersion, cancellation: DavCancellation) {
        taggedVersion(previous.etag)
        val target = reader(destination(previous.scope.name))
        val version = target.head(cancellation)
        if (version.strongETag != previous.etag) throw DavException("dav_original_changed")
        verify(target, previous.size, previous.sha256, cancellation, version)
    }

    /** A delete caller must protect the intent before supplying its exact conditional write. */
    fun deleteOwned(previous: DavUploadJournal.AcknowledgedVersion, cancellation: DavCancellation,
                    requireMissingSource: () -> Unit, beforeDelete: () -> Unit) {
        if (!previous.scope.applyDeletions) throw DavException("dav_original_not_granted")
        cancellation.check()
        requireCurrent()
        requireMissingSource()
        val target = destination(previous.scope.name)
        verifyOwnedPredecessor(previous, cancellation)
        requireMissingSource()
        cancellation.check()
        requireCurrent()
        beforeDelete()
        transport.originalResponse(target, "DELETE", mapOf("Authorization" to authorization, "If-Match" to previous.etag),
            cancellation, requireCurrent) { response ->
            if (response.code != 204) throw DavException("dav_original_delete_rejected", response.code)
        }
    }

    fun readDeletion(name: String, cancellation: DavCancellation) {
        if (!missing(reader(destination(name)), cancellation)) throw DavException("dav_original_delete_uncertain")
    }

    private fun taggedVersion(etag: String): String {
        if (!DavOriginalDownload.isStrongETag(etag) || etag.any { it in "[]" || it.code > 0x7e })
            throw DavException("dav_original_etag_unavailable")
        return "[$etag]"
    }

    private fun move(destination: URI, original: Original, cancellation: DavCancellation,
                     headers: Map<String, String>, expected: Int, moveAcknowledged: (String?) -> Unit,
                     beforeMove: () -> Unit): String {
        cancellation.check()
        requireCurrent()
        beforeMove()
        val acknowledgedETag = transport.originalResponse(uri, "MOVE", mapOf("Authorization" to authorization,
            "Destination" to destination.toASCIIString()) + headers,
            cancellation, requireCurrent) { response ->
            if (response.code != expected) throw DavException("dav_original_move_rejected", response.code)
            response.headers.values("ETag").singleOrNull()?.takeIf(DavOriginalDownload::isStrongETag)
        }
        moveAcknowledged(acknowledgedETag)
        val finalETag = readMoved(destination, original, cancellation)
        if (acknowledgedETag != null && acknowledgedETag != finalETag) throw DavException("dav_original_changed")
        return finalETag
    }

    /** A lost response can establish equality, but this alone conveys no ownership. */
    fun readMoved(name: String, original: Original, cancellation: DavCancellation): String =
        readMoved(destination(name), original, cancellation)

    private fun readMoved(destination: URI, original: Original, cancellation: DavCancellation): String {
        if (!missing(reader(uri), cancellation)) throw DavException("dav_original_move_uncertain")
        return verify(reader(destination), original.size, original.sha256, cancellation)
    }

    private fun destination(name: String): URI {
        if (name.startsWith(".magnolie-", ignoreCase = true)) throw DavException("invalid_file_folder")
        return uri.resolve(DavClient.encodedFileFolder(listOf(name)))
    }

    private fun reader(target: URI) = DavOriginalDownload(target, authorization, transport, requireCurrent, null)

    private fun missing(reader: DavOriginalDownload, cancellation: DavCancellation, occupied: () -> Unit = {}): Boolean = try {
        reader.head(cancellation, occupied)
        false
    } catch (error: DavException) {
        if (error.code == "dav_original_head_rejected" && error.status == 404) true else throw error
    }

    private fun verify(reader: DavOriginalDownload, size: Long, sha256: String, cancellation: DavCancellation,
                       version: DavOriginalDownload.Version = reader.head(cancellation)): String {
        if (version.size != size) throw DavException("dav_original_size_changed")
        val etag = version.strongETag ?: throw DavException(
            if (version.weakETag) "dav_original_etag_pending" else "dav_original_etag_unavailable")
        val digest = MessageDigest.getInstance("SHA-256")
        val output = object : OutputStream() {
            override fun write(value: Int) { digest.update(value.toByte()) }
            override fun write(bytes: ByteArray, offset: Int, length: Int) { digest.update(bytes, offset, length) }
        }
        reader.copy(version, 0, output, cancellation)
        if (hex(digest.digest()) != sha256) throw DavException("dav_original_changed")
        return etag
    }

}

internal fun DavGenericUploadStage.Original.requestBody(cancellation: DavCancellation, requireCurrent: () -> Unit): RequestBody {
    val original = this
    fun current() {
        cancellation.check()
        requireCurrent()
    }
    return object : RequestBody() {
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
}

private fun hex(bytes: ByteArray) = bytes.joinToString("") { "%02x".format(it.toInt() and 0xff) }
