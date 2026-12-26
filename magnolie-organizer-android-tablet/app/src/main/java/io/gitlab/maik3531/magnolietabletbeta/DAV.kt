package io.gitlab.maik3531.magnolietabletbeta

import java.io.ByteArrayOutputStream
import java.net.URI
import java.nio.ByteBuffer
import java.nio.charset.CodingErrorAction
import java.security.MessageDigest
import java.util.Locale
import java.util.concurrent.CancellationException
import java.util.concurrent.TimeUnit
import javax.xml.parsers.SAXParserFactory
import org.xml.sax.Attributes
import org.xml.sax.InputSource
import org.xml.sax.SAXException
import org.xml.sax.XMLReader
import org.xml.sax.helpers.DefaultHandler
import okhttp3.RequestBody.Companion.toRequestBody

/** Safe error codes contain neither account secrets nor remote record contents. */
class DavException(val code: String, val status: Int? = null) : Exception(code)

/** Cancellation disconnects an active socket, including a blocked upload or read. */
class DavCancellation {
    private val lock = Any()
    private var cancelled = false
    private val callbacks = mutableSetOf<() -> Unit>()
    fun cancel() {
        val current = synchronized(lock) {
            if (cancelled) return
            cancelled = true
            callbacks.toList().also { callbacks.clear() }
        }
        current.forEach { it() }
    }
    fun check() {
        if (synchronized(lock) { cancelled } || Thread.currentThread().isInterrupted) throw CancellationException()
    }
    internal fun register(callback: () -> Unit): () -> Unit {
        val invoke = synchronized(lock) { if (cancelled) true else { callbacks.add(callback); false } }
        if (invoke) callback()
        return { synchronized(lock) { callbacks.remove(callback) }; Unit }
    }
}

class BoundedHttpRequest(
    val uri: URI,
    val method: String = "GET",
    val headers: Map<String, String> = emptyMap(),
    val body: ByteArray = byteArrayOf(),
    val timeoutMillis: Long = 30_000,
    val maxResponseBytes: Int = DavClient.XML_LIMIT
)
class BoundedHttpResponse(val status: Int, headers: Map<String, String> = emptyMap(), val body: ByteArray = byteArrayOf()) {
    val headers: Map<String, String> = headers.mapKeys { it.key.lowercase(Locale.ROOT) }
}
fun interface BoundedHttpTransport {
    /** Blocking operation. Invoke on a background executor, never Android's main thread. */
    fun send(request: BoundedHttpRequest, cancellation: DavCancellation): BoundedHttpResponse
}

/** OkHttp supports real PROPFIND/REPORT without reflection or method-override headers.
 * Its default TLS trust and hostname verification remain intact. Redirects, cookies and cache
 * are disabled; cancellation aborts the complete call, including DNS/connect/upload/read.
 */
class OkHttpBoundedTransport internal constructor(client: okhttp3.OkHttpClient) : BoundedHttpTransport {
    constructor() : this(okhttp3.OkHttpClient())
    private val client = client.newBuilder()
        .followRedirects(false).followSslRedirects(false).retryOnConnectionFailure(false)
        .cookieJar(okhttp3.CookieJar.NO_COOKIES).cache(null)
        .connectTimeout(60, TimeUnit.SECONDS).readTimeout(60, TimeUnit.SECONDS)
        .writeTimeout(60, TimeUnit.SECONDS).callTimeout(60, TimeUnit.SECONDS)
        .build()

    internal fun <T> originalResponse(uri: URI, method: String, headers: Map<String, String>,
        cancellation: DavCancellation, requireCurrent: () -> Unit,
        body: okhttp3.RequestBody? = null, consume: (okhttp3.Response) -> T): T {
        cancellation.check()
        requireCurrent()
        requireHttps(uri, allowQuery = false)
        require(if (body == null) method in setOf("HEAD", "GET", "MOVE", "DELETE") else method == "PUT" && body.isOneShot())
        // A one-shot empty body prevents OkHttp from replaying a MOVE or DELETE on
        // HTTP replies such as 503 with Retry-After: 0.
        val originalBody = if (method == "MOVE" || method == "DELETE") object : okhttp3.RequestBody() {
            override fun contentType(): okhttp3.MediaType? = null
            override fun contentLength() = 0L
            override fun isOneShot() = true
            override fun writeTo(sink: okio.BufferedSink) = Unit
        } else body
        val request = okhttp3.Request.Builder().url(uri.toASCIIString()).method(method, originalBody)
        for ((key, value) in headers) request.header(key, value)
        request.header("Accept-Encoding", "identity")
        val original = request.build()
        val call = client.newCall(original)
        // Progressing original bytes are not bound to the metadata deadline.
        // Connect, read and write inactivity and explicit cancellation remain bounded.
        if (method == "GET" || method == "PUT") call.timeout().clearTimeout()
        val unregister = cancellation.register { call.cancel() }
        try {
            return call.execute().use { response ->
                cancellation.check()
                requireCurrent()
                if (response.request.url != original.url) throw DavException("dav_origin_rejected")
                val result = consume(response)
                cancellation.check()
                requireCurrent()
                result
            }
        } catch (error: java.io.InterruptedIOException) {
            cancellation.check()
            throw DavException("timeout")
        } catch (error: java.net.ProtocolException) {
            cancellation.check()
            throw DavException("incomplete_response")
        } catch (error: Exception) {
            // A guard or input/output failure may stop streaming before OkHttp
            // sees the declared body end. Abort that call as well.
            call.cancel()
            cancellation.check()
            throw error
        } finally { unregister() }
    }

    override fun send(request: BoundedHttpRequest, cancellation: DavCancellation): BoundedHttpResponse {
        cancellation.check()
        requireHttps(request.uri, allowQuery = true)
        if (request.timeoutMillis !in 1..60_000 || request.maxResponseBytes !in 1..DavClient.ITEM_LIMIT ||
            request.body.size > DavClient.ITEM_LIMIT) throw DavException("invalid_configuration")
        val builder = okhttp3.Request.Builder().url(request.uri.toASCIIString())
        for ((name, value) in request.headers) {
            if (name.any { it <= ' ' || it == ':' || it == '\u007f' } || value.any { it == '\r' || it == '\n' }) throw DavException("invalid_header")
            builder.header(name, value)
        }
        // Avoid transparent compression: the byte limit applies to the actual returned payload.
        builder.header("Accept-Encoding", "identity")
        val needsBody = request.body.isNotEmpty() || request.method in setOf("POST", "PUT", "PATCH", "PROPPATCH", "REPORT", "PROPFIND")
        val body = if (needsBody) request.body.toRequestBody(null) else null
        val call = client.newCall(builder.method(request.method, body).build())
        call.timeout().timeout(request.timeoutMillis, TimeUnit.MILLISECONDS)
        val unregister = cancellation.register { call.cancel() }
        try {
            call.execute().use { response ->
                cancellation.check()
                val responseBody = response.body
                if ((responseBody?.contentLength() ?: -1) > request.maxResponseBytes) throw DavException("response_too_large")
                val output = ByteArrayOutputStream()
                responseBody?.byteStream()?.use { stream ->
                    val buffer = ByteArray(65_536)
                    while (true) {
                        cancellation.check()
                        val count = stream.read(buffer, 0, minOf(buffer.size, request.maxResponseBytes + 1 - output.size()))
                        if (count < 0) break
                        if (count == 0) continue
                        if (count > request.maxResponseBytes - output.size()) throw DavException("response_too_large")
                        output.write(buffer, 0, count)
                    }
                }
                cancellation.check()
                val headers = response.headers.names().associateWith { response.header(it).orEmpty() }
                return BoundedHttpResponse(response.code, headers, output.toByteArray())
            }
        } catch (error: Exception) {
            cancellation.check()
            if (error is DavException) throw error
            if (error is java.io.InterruptedIOException) throw DavException("timeout")
            // Platform exceptions can contain request details; expose a bounded safe code instead.
            throw DavException("transport_error")
        } finally { unregister() }
    }

}

enum class DavKind(val wireName: String) { CALENDAR("calendar"), ADDRESSBOOK("addressbook") }
enum class DavAccountType(val wireName: String) { NEXTCLOUD("nextcloud"), GENERIC_DAV("generic-dav") }
data class DavCollection(val uid: String, val name: String, val href: URI, val kind: DavKind, val supportsVtodo: Boolean, val syncToken: String?)
data class DavResource(val href: URI, val etag: String, val data: String)

/** Resource transfer is not a sync coordinator: local merge/deletion/save acknowledgement is separate. */
class DavClient(
    server: String, username: String, private val password: String,
    val accountType: DavAccountType = DavAccountType.NEXTCLOUD,
    private val transport: BoundedHttpTransport = OkHttpBoundedTransport(),
    timeoutMillis: Long = 60_000
) {
    val server: URI = canonicalServer(server)
    val username: String = username.trim().also { user ->
        if (user.isEmpty() || user.codePointCount(0, user.length) > 256 || user.contains(':') || user.any { it < ' ' || it == '\u007f' }) throw DavException("invalid_configuration")
    }
    private val timeoutMillis = timeoutMillis.coerceAtMost(60_000).also { if (it <= 0) throw DavException("invalid_configuration") }

    fun sameOrigin(value: String, relativeTo: URI = URI(server.toASCIIString() + "/")): URI {
        try {
            if (value.contains('\\') || value.any { it < ' ' }) throw DavException("dav_origin_rejected")
            val target = relativeTo.resolve(value)
            requireHttps(target, allowQuery = false)
            if (!target.host.equals(server.host, ignoreCase = true) || effectivePort(target) != effectivePort(server)) throw DavException("dav_origin_rejected")
            val authority = authority(server)
            val path = target.rawPath.orEmpty()
            return URI("https://$authority$path").normalize()
        } catch (error: DavException) {
            throw DavException("dav_origin_rejected")
        } catch (error: IllegalArgumentException) { throw DavException("dav_origin_rejected") }
    }

    private fun request(method: String, uri: URI, body: ByteArray = byteArrayOf(), headers: Map<String, String> = emptyMap(),
                         limit: Int = XML_LIMIT, expected: Set<Int>, cancellation: DavCancellation,
                         allowRedirect: Boolean = true): Pair<BoundedHttpResponse, URI> {
        var target = sameOrigin(uri.toASCIIString())
        val authenticated = headers + mapOf("Authorization" to "Basic " + StandardBase64.encode("$username:$password".toByteArray(Charsets.UTF_8)), "User-Agent" to "Magnolie-Organizer-Tablet/2.0.30")
        val started = System.nanoTime()
        repeat(2) { attempt ->
            cancellation.check()
            val remaining = timeoutMillis - TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started)
            if (remaining <= 0) throw DavException("timeout")
            val response = transport.send(BoundedHttpRequest(target, method, authenticated, body, remaining, limit), cancellation)
            cancellation.check()
            if (TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started) >= timeoutMillis) throw DavException("timeout")
            if (response.body.size > limit) throw DavException("response_too_large")
            if (response.status in 300..399) {
                val location = response.headers["location"]
                if (!allowRedirect || attempt != 0 || location == null) throw DavException("http_${response.status}", response.status)
                target = sameOrigin(location, target)
            } else {
                when (response.status) {
                    401 -> throw DavException("unauthorized", 401)
                    403 -> throw DavException("forbidden", 403)
                    409, 412 -> throw DavException("conflict", response.status)
                }
                if (response.status !in expected) throw DavException("http_${response.status}", response.status)
                return response to target
            }
        }
        throw DavException("invalid_response")
    }

    private fun propfind(uri: URI, properties: String, depth: String = "0", cancellation: DavCancellation): Pair<List<DavRow>, URI> {
        val body = "<d:propfind xmlns:d=\"DAV:\" xmlns:c=\"$CAL\" xmlns:a=\"$CARD\"><d:prop>$properties</d:prop></d:propfind>"
        val (response, finalUri) = request("PROPFIND", uri, body.toByteArray(Charsets.UTF_8), mapOf("Depth" to depth, "Content-Type" to "application/xml; charset=utf-8"), expected = setOf(207), cancellation = cancellation)
        return DavXml.rows(response.body, strict = false) to finalUri
    }

    private fun fileCollectionUri(components: List<String>): URI {
        val relative = encodedFileFolder(components)
        val path = if (accountType == DavAccountType.NEXTCLOUD) {
            if (username in setOf(".", "..") || username.any { it == '/' || it == '\\' })
                throw DavException("invalid_configuration")
            "/remote.php/dav/files/${encodeSegment(username)}/"
        } else "/"
        return sameOrigin(server.toASCIIString() + path + if (relative.isEmpty()) "" else "$relative/")
    }

    internal fun originalsDownload(components: List<String>, name: String, streaming: OkHttpBoundedTransport,
        selectionId: String? = null, requireCurrent: () -> Unit): DavOriginalDownload {
        val path = encodedFileFolder(listOf(name))
        return originalsDownload(sameOrigin(fileCollectionUri(components).toASCIIString() + path), streaming,
            selectionId, requireCurrent)
    }

    internal fun originalsDownload(uri: URI, streaming: OkHttpBoundedTransport,
        selectionId: String?, requireCurrent: () -> Unit): DavOriginalDownload {
        val authorization = "Basic " + StandardBase64.encode("$username:$password".toByteArray(Charsets.UTF_8))
        return DavOriginalDownload(sameOrigin(uri.toASCIIString()), authorization, streaming, requireCurrent, selectionId)
    }

    internal fun genericUploadStage(components: List<String>, uploadId: java.util.UUID, streaming: OkHttpBoundedTransport,
                                    requireCurrent: () -> Unit): DavGenericUploadStage {
        if (accountType != DavAccountType.GENERIC_DAV) throw DavException("invalid_configuration")
        return originalUploadStage(components, uploadId, streaming, requireCurrent)
    }

    internal fun originalUploadStage(components: List<String>, uploadId: java.util.UUID, streaming: OkHttpBoundedTransport,
                                     requireCurrent: () -> Unit): DavGenericUploadStage {
        val uri = originalUploadStageUri(components, uploadId)
        val authorization = "Basic " + StandardBase64.encode("$username:$password".toByteArray(Charsets.UTF_8))
        return DavGenericUploadStage(uri, authorization, streaming, requireCurrent)
    }

    private fun originalUploadStageUri(components: List<String>, uploadId: java.util.UUID): URI {
        val suffix = if (accountType == DavAccountType.NEXTCLOUD) "stage" else "part"
        return sameOrigin(fileCollectionUri(components).toASCIIString() + ".magnolie-upload-$uploadId.$suffix")
    }

    internal fun nextcloudOriginalUpload(components: List<String>, uploadId: java.util.UUID, size: Long,
                                         requireCurrent: () -> Unit): NextcloudOriginalUpload {
        if (accountType != DavAccountType.NEXTCLOUD) throw DavException("invalid_configuration")
        if (size !in 1..NEXTCLOUD_CHUNK_BYTES * (LIST_LIMIT - 3L)) throw DavException("dav_original_size_changed")
        val stage = originalUploadStageUri(components, uploadId)
        val collection = sameOrigin(server.toASCIIString() +
            "/remote.php/dav/uploads/${encodeSegment(username)}/magnolie-original-$uploadId/")
        return NextcloudOriginalUpload(collection, stage, size, requireCurrent)
    }

    internal data class NextcloudChunk(val href: URI, val offset: Long, val size: Long)
    internal data class NextcloudChunkReceipt(val size: Long, val etag: String)

    internal inner class NextcloudOriginalUpload(
        private val collection: URI, val stage: URI, private val size: Long, private val requireCurrent: () -> Unit,
    ) {
        private val headers = mapOf("Destination" to stage.toASCIIString(), "OC-Total-Length" to size.toString())
        private val authorization get() = "Basic " + StandardBase64.encode("$username:$password".toByteArray(Charsets.UTF_8))
        val chunkCount = ((size - 1) / NEXTCLOUD_CHUNK_BYTES + 1).toInt()

        fun chunk(number: Int): NextcloudChunk {
            if (number !in 1..chunkCount) throw DavException("dav_chunk_changed")
            val offset = (number - 1) * NEXTCLOUD_CHUNK_BYTES
            return NextcloudChunk(collection.resolve(number.toString().padStart(5, '0')), offset,
                minOf(NEXTCLOUD_CHUNK_BYTES, size - offset))
        }

        fun start(cancellation: DavCancellation, beforeCreate: () -> Unit) {
            cancellation.check()
            requireCurrent()
            val existing = request("HEAD", stage, expected = setOf(200, 404),
                cancellation = cancellation, allowRedirect = false).first
            if (existing.status != 404) throw DavException("dav_original_target_exists", 412)
            requireCurrent()
            beforeCreate()
            cancellation.check()
            requireCurrent()
            request("MKCOL", collection, headers = headers, expected = setOf(201),
                cancellation = cancellation, allowRedirect = false)
            requireCurrent()
        }

        fun receipt(number: Int, cancellation: DavCancellation): NextcloudChunkReceipt =
            observe(number, cancellation).getValue(number)

        fun putChunk(number: Int, original: DavGenericUploadStage.Original, cancellation: DavCancellation,
                     beforePut: () -> Unit, putAcknowledged: (String?) -> Unit): NextcloudChunkReceipt {
            val chunk = chunk(number)
            if (original.size != chunk.size) throw DavException("dav_original_size_changed")
            val streaming = transport as? OkHttpBoundedTransport ?: throw DavException("dav_stream_unavailable")
            cancellation.check()
            requireCurrent()
            beforePut()
            val tag = streaming.originalResponse(chunk.href, "PUT",
                headers + mapOf("Authorization" to authorization, "If-None-Match" to "*"), cancellation, requireCurrent,
                original.requestBody(cancellation, requireCurrent)) { response ->
                if (response.code != 201) throw DavException("dav_chunk_put_rejected", response.code)
                response.headers.values("ETag").singleOrNull()?.takeIf(DavOriginalDownload::isStrongETag)
            }
            putAcknowledged(tag)
            val confirmed = receipt(number, cancellation)
            if (tag != null && confirmed.etag != tag) throw DavException("dav_chunk_changed")
            return confirmed
        }

        fun missing(retained: Map<Int, NextcloudChunkReceipt>, cancellation: DavCancellation): List<Int> {
            for ((number, receipt) in retained) {
                if (chunk(number).size != receipt.size || !DavOriginalDownload.isStrongETag(receipt.etag))
                    throw DavException("dav_chunk_changed")
            }
            val observed = observe(null, cancellation)
            if (observed.any { (number, receipt) -> retained[number] != receipt }) throw DavException("dav_chunk_changed")
            return (1..chunkCount).filterNot(observed::containsKey)
        }

        fun assemble(retained: Map<Int, NextcloudChunkReceipt>, original: DavGenericUploadStage.Original,
                     cancellation: DavCancellation, beforeMove: () -> Unit, moveAcknowledged: () -> Unit): String {
            if (original.size != size) throw DavException("dav_original_size_changed")
            val streaming = transport as? OkHttpBoundedTransport ?: throw DavException("dav_stream_unavailable")
            cancellation.check()
            requireCurrent()
            val target = request("HEAD", stage, expected = setOf(200, 404),
                cancellation = cancellation, allowRedirect = false).first
            if (target.status != 404) throw DavException("dav_original_target_exists", 412)
            if (missing(retained, cancellation).isNotEmpty()) throw DavException("dav_chunk_incomplete")
            cancellation.check()
            requireCurrent()
            beforeMove()
            streaming.originalResponse(collection.resolve(".file"), "MOVE",
                headers + mapOf("Authorization" to authorization, "Overwrite" to "F"), cancellation, requireCurrent) { response ->
                if (response.code != 201) throw DavException("dav_original_move_rejected", response.code)
            }
            moveAcknowledged()
            return assemblyStage().verify(original, cancellation)
        }

        fun readAssembly(original: DavGenericUploadStage.Original, cancellation: DavCancellation): String {
            if (original.size != size) throw DavException("dav_original_size_changed")
            return assemblyStage().verify(original, cancellation)
        }

        fun assemblyStage(): DavGenericUploadStage {
            val streaming = transport as? OkHttpBoundedTransport ?: throw DavException("dav_stream_unavailable")
            return DavGenericUploadStage(stage, authorization, streaming, requireCurrent)
        }

        private fun observe(number: Int?, cancellation: DavCancellation): Map<Int, NextcloudChunkReceipt> {
            cancellation.check()
            requireCurrent()
            val href = number?.let { chunk(it).href } ?: collection
            val body = "<d:propfind xmlns:d=\"DAV:\"><d:prop><d:resourcetype/><d:getcontentlength/><d:getetag/></d:prop></d:propfind>"
            val (response, _) = request("PROPFIND", href, body.toByteArray(Charsets.UTF_8), headers + mapOf(
                "Depth" to if (number == null) "1" else "0", "Content-Type" to "application/xml; charset=utf-8"),
                limit = NEXTCLOUD_CHUNK_LIST_LIMIT, expected = setOf(207), cancellation = cancellation, allowRedirect = false)
            val root = normalizeFileEscapes(collection.rawPath)
            val seen = mutableSetOf<String>()
            val confirmed = mutableMapOf<Int, NextcloudChunkReceipt>()
            for (row in DavXml.rows(response.body, strict = true, exactFileRows = true, allowMissingProperties = true)) {
                cancellation.check()
                val target = normalizeFileEscapes(scopedFileHref(row.href, collection).rawPath)
                val type = row.properties["$DAV|resourcetype"]
                if (target == root || target == root.removeSuffix("/")) {
                    if (number != null || !seen.add("") || type?.child(DAV, "collection") == null)
                        throw DavException("partial_multistatus")
                    continue
                }
                if (!target.startsWith(root)) throw DavException("dav_folder_scope")
                val member = target.removePrefix(root)
                if (!seen.add(member)) throw DavException("partial_multistatus")
                if (number == null && member in setOf(".file", ".target")) continue
                val index = member.takeIf { it.matches(Regex("[0-9]{5}")) }?.toInt()
                    ?: throw DavException("dav_folder_scope")
                if (number != null && number != index) throw DavException("partial_multistatus")
                val expected = chunk(index).size
                if (type?.children?.isEmpty() != true || row.properties["$DAV|getcontentlength"]?.text != expected.toString())
                    throw DavException("dav_chunk_changed")
                val tag = row.properties["$DAV|getetag"]?.text?.takeIf(DavOriginalDownload::isStrongETag)
                    ?: throw DavException("dav_chunk_changed")
                confirmed[index] = NextcloudChunkReceipt(expected, tag)
            }
            if (number == null && "" !in seen || number != null && confirmed.keys != setOf(number))
                throw DavException("partial_multistatus")
            requireCurrent()
            return confirmed
        }
    }

    internal fun verifyFileCollection(components: List<String>, cancellation: DavCancellation): URI {
        val folder = fileCollectionUri(components)
        val row = fileCollectionRows(folder, "0", cancellation).singleOrNull() ?: throw DavException("invalid_response")
        val href = sameOrigin(row.href, folder).toASCIIString()
        val type = row.properties["$DAV|resourcetype"]
        if (href !in setOf(folder.toASCIIString(), folder.toASCIIString().removeSuffix("/")) ||
            type?.children?.singleOrNull()?.key != "$DAV|collection")
            throw DavException("invalid_response")
        return folder
    }

    internal data class OriginalMember(val name: String, val href: URI)

    internal fun listOriginals(components: List<String>, direction: DavOriginalsDirection,
                               cancellation: DavCancellation): List<OriginalMember> {
        val folder = fileCollectionUri(components)
        val root = normalizeFileEscapes(folder.rawPath)
        val entries = mutableSetOf<String>()
        val originals = mutableListOf<OriginalMember>()
        var rootSeen = false
        for (row in fileCollectionRows(folder, "1", cancellation)) {
            cancellation.check()
            val href = scopedFileHref(row.href, folder)
            val scopedPath = normalizeFileEscapes(href.rawPath)
            val type = row.properties["$DAV|resourcetype"] ?: throw DavException("partial_multistatus")
            val isCollection = type.child(DAV, "collection") != null
            if (scopedPath == root || scopedPath == root.removeSuffix("/")) {
                if (!isCollection || rootSeen) throw DavException("partial_multistatus")
                rootSeen = true
                continue
            }
            if (!scopedPath.startsWith(root) || !href.path.startsWith(folder.path)) throw DavException("dav_folder_scope")
            val tail = href.path.removePrefix(folder.path)
            val name = if (isCollection) tail.removeSuffix("/") else tail
            if (name.isEmpty() || '/' in name) throw DavException("dav_folder_scope")
            if (!entries.add(name)) throw DavException("partial_multistatus")
            if (!isCollection && type.children.isEmpty() && direction.acceptsOriginal(name)) {
                encodedFileFolder(listOf(name))
                originals.add(OriginalMember(name, href))
            }
        }
        if (!rootSeen) throw DavException("partial_multistatus")
        return originals.sortedBy { it.name }
    }

    private fun scopedFileHref(value: String, folder: URI): URI {
        val parsed = try { URI(value) } catch (_: java.net.URISyntaxException) {
            throw DavException("dav_folder_scope")
        }
        val path = parsed.path ?: throw DavException("dav_folder_scope")
        if ("//" in path || path.count { it == '/' } != parsed.rawPath.count { it == '/' } ||
            path.any { it == '\\' || it == '\uFFFD' || it < ' ' || it == '\u007f' } ||
            path.split('/').any { it == "." || it == ".." })
            throw DavException("dav_folder_scope")
        return sameOrigin(value, folder)
    }

    private fun normalizeFileEscapes(path: String): String = fileEscape.replace(path) { escape ->
        val code = escape.value.substring(1).toInt(16)
        if (code in 65..90 || code in 97..122 || code in 48..57 || code.toChar() in "-._~") code.toChar().toString()
        else escape.value.uppercase(Locale.ROOT)
    }

    private fun fileCollectionRows(folder: URI, depth: String, cancellation: DavCancellation): List<DavRow> {
        val body = "<d:propfind xmlns:d=\"DAV:\"><d:prop><d:resourcetype/></d:prop></d:propfind>"
        val (response, _) = request("PROPFIND", folder, body.toByteArray(Charsets.UTF_8),
            mapOf("Depth" to depth, "Content-Type" to "application/xml; charset=utf-8"),
            expected = setOf(207), cancellation = cancellation, allowRedirect = false)
        return DavXml.rows(response.body, strict = true, exactFileRows = true)
    }

    fun home(kind: DavKind, cancellation: DavCancellation = DavCancellation()): URI {
        val calendar = kind == DavKind.CALENDAR
        val tag = if (calendar) "c:calendar-home-set" else "a:addressbook-home-set"
        val homeKey = (if (calendar) CAL else CARD) + "|" + (if (calendar) "calendar-home-set" else "addressbook-home-set")
        val known = URI("https://${authority(server)}/.well-known/" + if (calendar) "caldav" else "carddav")
        val user = encodeSegment(username)
        val fallback = if (accountType == DavAccountType.NEXTCLOUD) sameOrigin(server.toASCIIString() + "/remote.php/dav/principals/users/$user/") else URI(server.toASCIIString() + "/")
        for (target in listOf(known, fallback)) {
            try {
                val (rows, finalUri) = propfind(target, "<d:current-user-principal/><$tag/>", cancellation = cancellation)
                val row = rows.firstOrNull() ?: throw DavException("partial_multistatus")
                row.properties[homeKey]?.child(DAV, "href")?.text?.takeIf { it.isNotEmpty() }?.let { return sameOrigin(it, finalUri) }
                row.properties["$DAV|current-user-principal"]?.child(DAV, "href")?.text?.takeIf { it.isNotEmpty() }?.let {
                    val principal = sameOrigin(it, finalUri)
                    val (principalRows, principalUri) = propfind(principal, "<$tag/>", cancellation = cancellation)
                    principalRows.firstOrNull()?.properties?.get(homeKey)?.child(DAV, "href")?.text?.takeIf { it.isNotEmpty() }?.let { home -> return sameOrigin(home, principalUri) }
                }
            } catch (error: DavException) {
                if (error.code != "dav_origin_rejected" && error.status !in setOf(301, 302, 303, 307, 308, 404, 405)) throw error
            }
        }
        if (accountType != DavAccountType.NEXTCLOUD) throw DavException("dav_home_missing")
        val suffix = if (calendar) "/remote.php/dav/calendars/" else "/remote.php/dav/addressbooks/users/"
        return sameOrigin(server.toASCIIString() + suffix + user + "/")
    }

    fun collections(kind: DavKind, cancellation: DavCancellation = DavCancellation()): List<DavCollection> {
        val home = home(kind, cancellation)
        val calendar = kind == DavKind.CALENDAR
        val extra = if (calendar) "<c:supported-calendar-component-set/>" else ""
        val (rows, finalUri) = propfind(home, "<d:displayname/><d:resourcetype/><d:sync-token/>$extra", "1", cancellation)
        return rows.mapNotNull { row ->
            if (row.properties["$DAV|resourcetype"]?.child(if (calendar) CAL else CARD, kind.wireName) == null) return@mapNotNull null
            val href = sameOrigin(row.href, finalUri)
            val name = row.properties["$DAV|displayname"]?.text?.trim().orEmpty().ifEmpty { href.path.trimEnd('/').substringAfterLast('/') }
            val supported = row.properties["$CAL|supported-calendar-component-set"]
            val vtodo = supported == null || supported.children.any { it.attributes["name"].equals("VTODO", ignoreCase = true) }
            DavCollection(sourceId(kind, href, accountType), name, href, kind, calendar && vtodo, row.properties["$DAV|sync-token"]?.text)
        }.sortedWith(compareBy<DavCollection> { it.name.lowercase(Locale.ROOT) }.thenBy { it.uid })
    }

    fun report(collection: URI, kind: DavKind, cancellation: DavCancellation = DavCancellation()): List<DavResource> {
        val calendar = kind == DavKind.CALENDAR
        val namespace = if (calendar) CAL else CARD
        val query = if (calendar) "calendar-query" else "addressbook-query"
        val dataTag = if (calendar) "calendar-data" else "address-data"
        val filter = if (calendar) "<x:filter><x:comp-filter name=\"VCALENDAR\"/></x:filter>" else "<x:filter/>"
        val body = "<x:$query xmlns:d=\"DAV:\" xmlns:x=\"$namespace\"><d:prop><d:getetag/><x:$dataTag/></d:prop>$filter</x:$query>"
        val (response, finalUri) = request("REPORT", sameOrigin(collection.toASCIIString()), body.toByteArray(Charsets.UTF_8), mapOf("Depth" to "1", "Content-Type" to "application/xml; charset=utf-8"), ITEM_LIMIT, setOf(207), cancellation)
        val prefix = decodedNormalizedPath(finalUri).trimEnd('/') + "/"
        val seen = mutableSetOf<String>()
        return DavXml.rows(response.body, strict = true).map { row ->
            val raw = row.properties["$namespace|$dataTag"]?.text?.takeIf { it.isNotBlank() } ?: throw DavException("incomplete_report")
            val href = sameOrigin(row.href, finalUri)
            val decoded = decodedNormalizedPath(href)
            if (!decoded.startsWith(prefix) || !seen.add(href.toASCIIString())) throw DavException("report_outside_collection")
            DavResource(href, row.properties["$DAV|getetag"]?.text.orEmpty(), raw)
        }
    }

    fun put(href: URI, data: String, etag: String? = null, create: Boolean = false, cancellation: DavCancellation = DavCancellation()): String {
        if (!create && !validEtag(etag)) throw DavException("missing_etag")
        val body = data.toByteArray(Charsets.UTF_8)
        if (body.size > ITEM_LIMIT) throw DavException("response_too_large")
        val calendar = data.trimStart().startsWith("BEGIN:VCALENDAR", ignoreCase = true)
        if (calendar) rejectLocalAttachments(data)
        val headers = mapOf("Content-Type" to if (calendar) "text/calendar; charset=utf-8" else "text/vcard; charset=utf-8",
            (if (create) "If-None-Match" else "If-Match") to if (create) "*" else etag!!)
        return request("PUT", href, body, headers, expected = setOf(200, 201, 204), cancellation = cancellation).first.headers["etag"].orEmpty()
    }

    fun delete(href: URI, etag: String, cancellation: DavCancellation = DavCancellation()): Boolean {
        if (!validEtag(etag)) throw DavException("missing_etag")
        return request("DELETE", href, headers = mapOf("If-Match" to etag), expected = setOf(200, 204, 404), cancellation = cancellation).first.status != 404
    }

    companion object {
        const val XML_LIMIT = 2 * 1024 * 1024
        const val ITEM_LIMIT = 42 * 1024 * 1024
        const val LIST_LIMIT = 10_000
        private const val NEXTCLOUD_CHUNK_BYTES = 8L * 1024 * 1024
        private const val NEXTCLOUD_CHUNK_LIST_LIMIT = 8 * 1024 * 1024
        private const val DAV = "DAV:"
        private const val CAL = "urn:ietf:params:xml:ns:caldav"
        private const val CARD = "urn:ietf:params:xml:ns:carddav"
        private val fileEscape = Regex("%[0-9a-fA-F]{2}")
        fun sourceId(kind: DavKind, href: URI, accountType: DavAccountType = DavAccountType.NEXTCLOUD): String {
            val hash = MessageDigest.getInstance("SHA-256").digest(href.toASCIIString().toByteArray(Charsets.UTF_8)).joinToString("") { "%02x".format(it.toInt() and 0xff) }
            return "${accountType.wireName}-${kind.wireName}:$hash"
        }
        private fun validEtag(etag: String?): Boolean {
            if (etag.isNullOrBlank() || etag.trim() == "*" || etag.any { it < ' ' || it == '\u007f' }) return false
            val tag = etag.trim()
            if (!tag.contains(',')) return true
            val quoted = tag.removePrefix("W/")
            return quoted.length >= 2 && quoted.first() == '"' && quoted.last() == '"' && quoted.count { it == '"' } == 2
        }
        private fun canonicalServer(value: String): URI {
            try {
                val trimmed = value.trim()
                if (trimmed.contains('\\') || trimmed.any { it < ' ' }) throw DavException("invalid_configuration")
                val uri = URI(trimmed)
                requireHttps(uri, allowQuery = false)
                val path = uri.rawPath.orEmpty().trimEnd('/')
                return URI("https://${authority(uri)}$path")
            } catch (error: Exception) { throw DavException("invalid_configuration") }
        }
        internal fun encodedFileFolder(components: List<String>): String {
            if (components.size > 32 || components.any { name ->
                    name.isEmpty() || name.length > 4096 || name == "." || name == ".." || name.startsWith(".magnolie-upload-") ||
                        name.any { it == '/' || it == '\\' || it < ' ' || it == '\u007f' } ||
                        name.toByteArray(Charsets.UTF_8).toString(Charsets.UTF_8) != name
                }) throw DavException("invalid_file_folder")
            return components.joinToString("/") { encodeSegment(it) }.also {
                if (it.length > 4096) throw DavException("invalid_file_folder")
            }
        }

        private fun encodeSegment(value: String): String = value.toByteArray(Charsets.UTF_8).joinToString("") { byte ->
            val int = byte.toInt() and 0xff
            if (int in 65..90 || int in 97..122 || int in 48..57 || int in listOf(45, 46, 95, 126)) int.toChar().toString() else "%%%02X".format(int)
        }
        private fun decodedNormalizedPath(uri: URI): String {
            // Normalize AFTER percent-decoding too, so encoded separators/dot segments cannot escape a collection.
            val segments = mutableListOf<String>()
            for (segment in uri.path.split('/')) {
                when (segment) {
                    "", "." -> Unit
                    ".." -> if (segments.isNotEmpty()) { segments.removeAt(segments.lastIndex) }
                    else -> segments.add(segment)
                }
            }
            return "/" + segments.joinToString("/")
        }
        private fun rejectLocalAttachments(text: String) {
            val unfolded = mutableListOf<String>()
            for (line in text.replace("\r\n", "\n").replace('\r', '\n').split('\n')) {
                if ((line.startsWith(' ') || line.startsWith('\t')) && unfolded.isNotEmpty()) unfolded[unfolded.lastIndex] += line.drop(1) else unfolded.add(line)
            }
            for (line in unfolded) {
                if (!line.startsWith("ATTACH:", true) && !line.startsWith("ATTACH;", true)) continue
                var quoted = false
                for (index in line.indices) {
                    if (line[index] == '"') quoted = !quoted
                    if (line[index] == ':' && !quoted) {
                        val value = line.substring(index + 1).trim()
                        if (value.startsWith("file:", true) || value.startsWith('/') || value.startsWith("\\\\") || value.startsWith("~/") || value.startsWith("~\\") || Regex("^[A-Za-z]:[\\\\/]").containsMatchIn(value)) throw DavException("local_attachment")
                        break
                    }
                }
            }
        }
    }
}

private fun effectivePort(uri: URI): Int = if (uri.port == -1) 443 else uri.port
private fun authority(uri: URI): String {
    val host = uri.host.lowercase(Locale.ROOT)
    return host + if (effectivePort(uri) == 443) "" else ":${uri.port}"
}
private fun requireHttps(uri: URI, allowQuery: Boolean) {
    if (!uri.isAbsolute || !uri.scheme.equals("https", true) || uri.host.isNullOrEmpty() || uri.rawUserInfo != null ||
        (!allowQuery && uri.rawQuery != null) || uri.rawFragment != null || effectivePort(uri) !in 1..65535) throw DavException("invalid_configuration")
}
private class DavNode(val key: String, val attributes: Map<String, String>) {
    val children = mutableListOf<DavNode>()
    val content = StringBuilder()
    val text: String get() = content.toString()
    fun child(namespace: String, name: String): DavNode? = children.firstOrNull { it.key == "$namespace|$name" }
}
private class DavRow(val href: String, val properties: Map<String, DavNode>)
private object DavXml {
    fun rows(data: ByteArray, strict: Boolean, exactFileRows: Boolean = false,
             allowMissingProperties: Boolean = false): List<DavRow> {
        if (data.size > DavClient.ITEM_LIMIT) throw DavException("response_too_large")
        val text = try {
            Charsets.UTF_8.newDecoder().onMalformedInput(CodingErrorAction.REPORT).onUnmappableCharacter(CodingErrorAction.REPORT).decode(ByteBuffer.wrap(data)).toString()
        } catch (error: Exception) { throw DavException("malformed_xml") }
        if (text.contains('\u0000') || text.contains("<!DOCTYPE", true) || text.contains("<!ENTITY", true)) throw DavException("malformed_xml")
        val handler = TreeHandler()
        try {
            val factory = SAXParserFactory.newInstance()
            factory.isNamespaceAware = true
            factory.isValidating = false
            val reader = factory.newSAXParser().xmlReader
            // Android Expat and JVM Xerces have different optional feature sets. UTF-8/DTD rejection
            // above plus the mandatory rejecting EntityResolver are independent of these switches.
            disableOptional(reader, "http://xml.org/sax/features/external-general-entities")
            disableOptional(reader, "http://xml.org/sax/features/external-parameter-entities")
            disableOptional(reader, "http://apache.org/xml/features/nonvalidating/load-external-dtd")
            reader.entityResolver = org.xml.sax.EntityResolver { _, _ -> throw SAXException("external_entity_rejected") }
            reader.contentHandler = handler
            reader.errorHandler = handler
            // Parse the validated UTF-8 character stream: a conflicting XML encoding declaration
            // cannot reinterpret bytes and bypass the declaration rejection above.
            reader.parse(InputSource(java.io.StringReader(text)))
        } catch (error: Exception) { throw DavException("malformed_xml") }
        val root = handler.root ?: throw DavException("malformed_xml")
        if (root.key != "DAV:|multistatus") throw DavException("partial_multistatus")
        val responses = root.children.filter { it.key == "DAV:|response" }
        if (responses.size > DavClient.LIST_LIMIT) throw DavException("response_too_large")
        return responses.map { response ->
            if (exactFileRows && response.children.count { it.key == "DAV:|href" } != 1)
                throw DavException("invalid_response")
            val href = response.child("DAV:", "href")?.text.orEmpty()
            val status = response.child("DAV:", "status")?.text
            val propstats = response.children.filter { it.key == "DAV:|propstat" }
            if (strict && (href.isEmpty() || (status == null && propstats.isEmpty()) || (status != null && !success(status)))) throw DavException("partial_multistatus")
            val props = mutableMapOf<String, DavNode>()
            val seen = if (exactFileRows) mutableSetOf<String>() else null
            for (propstat in propstats) {
                val propStatus = propstat.child("DAV:", "status")?.text.orEmpty()
                val prop = propstat.child("DAV:", "prop")
                if (prop == null) { if (strict) throw DavException("partial_multistatus"); continue }
                if (seen != null && prop.children.any { !seen.add(it.key) }) throw DavException("invalid_response")
                if (!success(propStatus)) {
                    if (strict && !(allowMissingProperties && statusCode(propStatus) == "404"))
                        throw DavException("partial_multistatus")
                    continue
                }
                for (child in prop.children) {
                    props[child.key] = child
                }
            }
            DavRow(href, props)
        }
    }
    private fun disableOptional(reader: XMLReader, name: String) {
        try { reader.setFeature(name, false) } catch (_: org.xml.sax.SAXNotRecognizedException) { } catch (_: org.xml.sax.SAXNotSupportedException) { }
    }
    private fun success(status: String): Boolean = statusCode(status) == "200"
    private fun statusCode(status: String): String? {
        val parts = status.trim().split(Regex("\\s+"))
        return if (parts.size >= 2 && parts[0].startsWith("HTTP/")) parts[1] else null
    }
    private class TreeHandler : DefaultHandler() {
        var root: DavNode? = null
        private val stack = mutableListOf<DavNode>()
        private var nodes = 0
        private var chars = 0
        override fun startElement(uri: String, localName: String, qName: String, attributes: Attributes) {
            if (++nodes > 100_000 || stack.size >= 64) throw SAXException("xml_limit")
            val attrs = (0 until attributes.length).associate { attributes.getLocalName(it) to attributes.getValue(it) }
            val node = DavNode("$uri|$localName", attrs)
            if (stack.isNotEmpty()) stack.last().children.add(node) else { if (root != null) throw SAXException("xml_root"); root = node }
            stack.add(node)
        }
        override fun characters(ch: CharArray, start: Int, length: Int) {
            chars += length
            if (chars > DavClient.ITEM_LIMIT) throw SAXException("xml_limit")
            stack.lastOrNull()?.content?.append(ch, start, length)
        }
        override fun endElement(uri: String, localName: String, qName: String) { if (stack.isNotEmpty()) stack.removeAt(stack.lastIndex) }
        override fun error(exception: org.xml.sax.SAXParseException) { throw exception }
        override fun fatalError(exception: org.xml.sax.SAXParseException) { throw exception }
    }
}
