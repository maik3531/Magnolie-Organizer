package io.gitlab.maik3531.magnolienotes.baum

import io.gitlab.maik3531.magnolienotes.daten.Partner
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.jsonObject
import java.io.BufferedInputStream
import java.io.ByteArrayOutputStream
import java.io.Closeable
import java.io.EOFException
import java.net.InetAddress
import java.net.ServerSocket
import java.net.Socket
import java.net.SocketException
import java.util.Locale
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference
import kotlin.concurrent.thread

/**
 * An isolated HTTP endpoint for #849. Only the HTTP framing and application sink
 * are test code: the real [Server] verifies and opens FS1 messages and issues the
 * signed receipts. No UDP listener, fixed port, external address or pairing UI.
 * The sink records authenticated receipt; it does not claim a desktop book save.
 */
internal class FernMehrpartnerHost(
    val identity: EigeneIdentitaet,
    sender: EigeneIdentitaet
) : Closeable {
    data class Request(val path: String, val body: JsonObject)
    data class Received(val sender: String, val body: JsonObject, val transportId: String)

    private val open = AtomicBoolean(true)
    private val listener = ServerSocket(0, 16, InetAddress.getByName("127.0.0.1"))
    private val activeSocket = AtomicReference<Socket?>()
    private val errors = ConcurrentLinkedQueue<Throwable>()
    private val requestLog = ConcurrentLinkedQueue<Request>()
    private val receivedLog = ConcurrentLinkedQueue<Received>()
    private val seen = ConcurrentHashMap.newKeySet<String>()
    private val pinnedSender = Partner(sender.kennung, name = sender.name,
        oeffentlich = sender.oeffentlich, bestaetigt = true, vertraut = true)

    val port: Int = listener.localPort
    val partner: Partner get() = Partner(identity.kennung, name = identity.name,
        oeffentlich = identity.oeffentlich, fernAdresse = "127.0.0.1", fernPort = port,
        bestaetigt = true, vertraut = true)
    val requests: List<Request> get() = requestLog.toList()
    val received: List<Received> get() = receivedLog.toList()

    /** Read the complete request, then let the real client timeout close its socket. */
    @Volatile var blockResponses = false
    /** Runs after a successful real handshake, before its HTTP reply is written. */
    @Volatile var afterHandshake: (() -> Unit)? = null
    /** Deliberate response corruption, e.g. an invalid receipt; never decodes FS1. */
    @Volatile var responseTransform: ((String, JsonObject) -> JsonObject)? = null

    private val server = Server(object : Server.Handlung {
        override fun eigen() = identity.copy(port = port)
        override fun istAn() = open.get()
        override fun partner(kennung: String) = pinnedSender.takeIf { it.kennung == kennung }
        override fun einladungen(): List<Einladung> = emptyList()
        override fun dateiPaarungAnnehmen(eigen: EigeneIdentitaet, anfrage: JsonObject,
                                         adresse: String): JsonObject =
            error("The isolated remote fixture must use its existing pairing")
        override fun codeAnfrage(name: String, kennung: String, oeffentlich: String,
                                 adresse: String, port: Int) =
            error("The isolated remote fixture must not request pairing")
        override fun nachricht(vonKennung: String, inhalt: JsonObject) =
            error("The fixture accepts only authenticated FS1 messages with transport IDs")
        override fun merkeZaehler(vonKennung: String, zaehler: Long) = Unit
        override fun schonGesehen(vonKennung: String, transportId: String) =
            "$vonKennung:$transportId" in seen
        override fun merkeTransportId(vonKennung: String, transportId: String) {
            seen += "$vonKennung:$transportId"
        }
        override fun adresseGesehen(vonKennung: String, adresse: String) = Unit

        // Server.Handlung's native FsEmpfang validation runs before this sink.
        @Synchronized override fun verarbeiteNachricht(vonKennung: String, inhalt: JsonObject,
            zaehler: Long?, transportId: String?, umschlagHash: String?): Boolean {
            val id = requireNotNull(transportId) { "FS1 transport ID missing" }
            if (!seen.add("$vonKennung:$id")) return false
            receivedLog += Received(vonKennung, inhalt, id)
            return true
        }
    })

    private val worker = thread(name = "notes-849-http-${identity.kennung}", isDaemon = true) {
        while (open.get()) {
            val socket = try {
                listener.accept()
            } catch (error: Throwable) {
                if (open.get()) errors += error
                break
            }
            activeSocket.set(socket)
            try {
                socket.use {
                    if (!open.get()) return@use
                    socket.soTimeout = 5_000
                    val input = BufferedInputStream(socket.getInputStream())
                    val request = readRequest(input)
                    requestLog += request
                    if (blockResponses) {
                        // A 1,500 ms probe must close itself, without a fake clock.
                        try {
                            check(input.read() == -1) { "Unexpected bytes after the stalled request" }
                        } catch (_: SocketException) {
                            // A timeout may close the client with a TCP reset.
                        }
                        return@use
                    }
                    val (status, response) = server.behandeln(request.path, request.body,
                        "127.0.0.1") { open.get() }
                    check(status < 500) { "The real FS1 server returned HTTP $status" }
                    if (status in 200..299 && request.path == "/magnolie/v2/sitzung")
                        afterHandshake?.invoke()
                    val body = responseTransform?.invoke(request.path, response) ?: response
                    val bytes = Kanonisch.json.encodeToString(JsonObject.serializer(), body)
                        .toByteArray(Charsets.UTF_8)
                    val header = "HTTP/1.1 $status Fixture\r\nContent-Type: application/json\r\n" +
                        "Content-Length: ${bytes.size}\r\nConnection: close\r\n\r\n"
                    socket.getOutputStream().apply {
                        write(header.toByteArray(Charsets.US_ASCII))
                        write(bytes)
                        flush()
                    }
                }
            } catch (error: Throwable) {
                if (open.get() || (error !is SocketException && error !is EOFException)) errors += error
            } finally {
                activeSocket.compareAndSet(socket, null)
                runCatching { socket.close() }
            }
        }
    }

    private fun readRequest(input: BufferedInputStream): Request {
        val header = ByteArrayOutputStream()
        var tail = 0
        while (tail != 0x0d0a0d0a) {
            check(header.size() < 64 * 1024) { "HTTP request header exceeds fixture limit" }
            val byte = input.read()
            if (byte < 0) throw EOFException("Incomplete HTTP request header")
            check(byte in 0..127) { "HTTP request header is not ASCII" }
            header.write(byte)
            tail = (tail shl 8) or byte
        }
        val lines = header.toString("US-ASCII").removeSuffix("\r\n\r\n").split("\r\n")
        val first = lines.first().split(' ')
        check(first.size == 3 && first[0] == "POST" && first[2] == "HTTP/1.1") {
            "Unexpected HTTP request line"
        }
        val fields = mutableMapOf<String, String>()
        for (line in lines.drop(1)) {
            val colon = line.indexOf(':')
            check(colon > 0) { "Malformed HTTP request header" }
            val key = line.substring(0, colon).lowercase(Locale.ROOT)
            check(fields.put(key, line.substring(colon + 1).trim()) == null) {
                "Duplicate HTTP request header"
            }
        }
        check("transfer-encoding" !in fields && "expect" !in fields) {
            "Unexpected streaming HTTP request"
        }
        val length = fields["content-length"]?.toIntOrNull()
        check(length != null && length in 1..1024 * 1024) { "Invalid HTTP request body length" }
        val body = ByteArray(length)
        var offset = 0
        while (offset < body.size) {
            val count = input.read(body, offset, body.size - offset)
            if (count < 0) throw EOFException("Incomplete HTTP request body")
            offset += count
        }
        return Request(first[1], Kanonisch.json.parseToJsonElement(body.toString(Charsets.UTF_8)).jsonObject)
    }

    fun verifyHealthy() {
        val failures = errors.toList()
        if (failures.isNotEmpty()) {
            val failure = AssertionError("Remote fixture ${identity.kennung} failed (${failures.size} errors)")
            failures.forEach(failure::addSuppressed)
            throw failure
        }
    }

    override fun close() {
        if (open.getAndSet(false)) {
            runCatching { listener.close() }.onFailure { errors += it }
            runCatching { activeSocket.get()?.close() }.onFailure { errors += it }
            try {
                worker.join(3_000)
            } catch (interrupted: InterruptedException) {
                errors += interrupted
                Thread.currentThread().interrupt()
            } finally {
                runCatching { server.anhalten() }.onFailure { errors += it }
            }
            if (worker.isAlive) errors += AssertionError("Remote fixture worker did not stop")
        }
        verifyHealthy()
    }
}
