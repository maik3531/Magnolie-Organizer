package io.gitlab.maik3531.magnolienotes.telefon

import kotlinx.serialization.json.*
import java.io.Closeable
import java.security.MessageDigest
import java.util.Base64
import java.util.UUID
import java.util.concurrent.ArrayBlockingQueue
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference

/** The destination is opened and checked before any accept or chunk request.
 * finish closes the writer and independently reopens and verifies the document. */
internal interface SingleFileTarget : Closeable {
    fun append(bytes: ByteArray, current: () -> Unit)
    fun finish(file: DeviceManifestFile, current: () -> Unit)
    fun record(receipt: JsonObject, current: () -> Unit): String
}

internal fun fileHash(bytes: ByteArray) = NativeHex.lower(MessageDigest.getInstance("SHA-256").digest(bytes))

/** One authenticated offer, one local choice and at most one outstanding chunk.
 * The reader only delivers frames. All storage and socket output stay on a worker. */
internal class SingleFileReceive(
    val channel: Any,
    private val offer: JsonObject,
    val manifest: DeviceFileManifest,
    private val original: NativeFileOperationBinding,
    private val binding: () -> NativeFileOperationBinding?,
    private val output: (JsonObject, () -> Unit) -> Unit,
    private val wall: () -> Long = System::currentTimeMillis,
    private val elapsed: () -> Long = { android.os.SystemClock.elapsedRealtime() }
) {
    val token = UUID.randomUUID().toString()
    val file = manifest.files.single()
    val id = offer.string("message_id")
    private val expires = offer.long("expires_ms")
    private val born = elapsed()
    private val lifetime = expires - wall()
    private val cancelled = AtomicBoolean()
    private val started = AtomicBoolean()
    private enum class Phase { OFFER, PICKER, CHOSEN, TRANSFER, DONE }
    private val phase = AtomicReference(Phase.OFFER)
    private val target = ArrayBlockingQueue<() -> SingleFileTarget>(1)
    private val requested = AtomicReference<String?>()
    private val frames = ArrayBlockingQueue<JsonObject>(1)
    private val grant = original.binding

    init {
        require('/' !in file.path && lifetime in 1..DeviceFileControl.MAX_TTL_MS)
        require(offer.long("created_ms") <= wall())
        require(DeviceFileOfferEnvelope.validate(offer, grant.senderId, grant.receiverId, wall()).fingerprint == manifest.fingerprint)
    }

    fun remaining() = minOf(expires - wall(), lifetime - (elapsed() - born))
    fun active() = !cancelled.get() && remaining() > 0
    fun pending() = !cancelled.get() && remaining() > 0 && phase.get() == Phase.OFFER
    fun pick() = pending() && phase.compareAndSet(Phase.OFFER, Phase.PICKER)
    fun choose(open: () -> SingleFileTarget): Boolean {
        if (cancelled.get() || remaining() <= 0 || !phase.compareAndSet(Phase.PICKER, Phase.CHOSEN)) return false
        return target.offer(open)
    }
    fun decline() {
        if (phase.compareAndSet(Phase.OFFER, Phase.DONE)) cancel()
    }
    fun cancel() { cancelled.set(true) }

    fun chunk(source: Any, message: JsonObject): Boolean {
        if (source !== channel || message["kind"] != JsonPrimitive(DeviceFileChunkEnvelope.RESULT)) return false
        val body = message["body"] as? JsonObject ?: return false
        val expected = requested.get() ?: return false
        if (body["request_id"] != JsonPrimitive(expected)) return false
        if (!requested.compareAndSet(expected, null) || !frames.offer(message)) cancel()
        return true
    }

    private fun current() {
        check(!cancelled.get() && remaining() > 0 && elapsed() >= born && binding() == original)
        check(!cancelled.get() && remaining() > 0)
    }

    private fun <T> await(queue: ArrayBlockingQueue<T>): T {
        while (true) {
            current()
            val item = queue.poll(minOf(remaining(), 500L), TimeUnit.MILLISECONDS) ?: continue
            current()
            return item
        }
    }

    private fun frame(kind: String, body: JsonObject): JsonObject {
        current()
        val now = wall()
        return TelefonNachrichten.message(kind, body, expires - now, now)
    }

    private fun send(message: JsonObject) {
        current()
        output(message, ::current)
        current()
    }

    private fun receive(index: Int, common: JsonObject, count: Int): ByteArray {
        val request = frame(DeviceFileChunkEnvelope.REQUEST, buildJsonObject {
            common.forEach { (key, value) -> put(key, value) }
            put("file_id", file.id)
            put("chunk_index", index)
        })
        val expected = DeviceFileChunkEnvelope.parseRequest(request, wall())
        check(requested.compareAndSet(null, expected.requestId))
        send(request)
        val reply = await(frames)
        val now = wall()
        TelefonNachrichten.validateHeader(reply, now)
        check(reply.long("expires_ms") in (now + 1)..expected.expires)
        check(reply.long("expires_ms") - reply.long("created_ms") <= DeviceFileControl.MAX_TTL_MS)
        val encoded = reply.getValue("body").jsonObject.string("data_base64")
        check(encoded.length == 4 * ((count + 2) / 3))
        val data = Base64.getDecoder().decode(encoded)
        try {
            // Reuse the canonical encoder for every correlation field, size, base64 and hash.
            check(data.size == count && reply["body"] == DeviceFileChunkEnvelope.response(expected, data, now)["body"])
            current()
            return data
        } catch (e: Exception) { data.fill(0); throw e }
    }

    fun run(present: () -> Boolean): Boolean {
        check(started.compareAndSet(false, true))
        var savedSent = false
        var reason = "not_granted"
        try {
            current()
            if (!present()) return false
            val open = await(target)
            check(phase.compareAndSet(Phase.CHOSEN, Phase.TRANSFER))
            current()
            reason = "temporary_failure"
            open().use { destination ->
                current()
                val proof = DeviceFileControl.digest("magnolie-single-file-choice-v1\u0000", buildJsonObject {
                    put("offer_id", id)
                    put("manifest_sha256", manifest.fingerprint)
                    put("binding", grant.snapshot())
                    put("nonce", token)
                })
                val common = buildJsonObject {
                    put("format", 1)
                    put("transfer_id", manifest.transferId)
                    put("manifest_sha256", manifest.fingerprint)
                    put("permission_epoch", grant.permissionEpoch)
                    put("destination_token", grant.destinationToken)
                    put("acceptance_sha256", proof)
                }
                val accepted = frame(DeviceFileAcceptanceEnvelope.KIND, JsonObject(common + ("offer_id" to JsonPrimitive(id))))
                DeviceFileAcceptanceEnvelope.parse(accepted, wall())
                send(accepted)
                var left = file.size
                var index = 0
                val digest = MessageDigest.getInstance("SHA-256")
                while (left > 0) {
                    val count = minOf(left, DeviceFileManifest.CHUNK_BYTES.toLong()).toInt()
                    val data = receive(index++, common, count)
                    try {
                        digest.update(data)
                        destination.append(data, ::current)
                    } finally { data.fill(0) }
                    left -= count
                }
                check(NativeHex.lower(digest.digest()) == file.sha256)
                current()
                destination.finish(file, ::current)
                current()
                val member = buildJsonObject {
                    put("file_id", file.id)
                    put("size", file.size)
                    put("sha256", file.sha256)
                }
                val receipt = destination.record(JsonObject(common + member), ::current)
                current()
                val members = JsonArray(listOf(JsonObject(member + ("receipt_sha256" to JsonPrimitive(receipt)))))
                val saved = frame(DeviceFileSavedEnvelope.KIND, JsonObject(common + ("receipts" to members)))
                DeviceFileSavedEnvelope.parse(saved, manifest, wall())
                send(saved)
                savedSent = true
                return true
            }
        } catch (_: Exception) {
            return false
        } finally {
            // A decline or failure never becomes an accept or a successful save.
            phase.set(Phase.DONE)
            if (!savedSent) {
                runCatching {
                    val reject = TelefonNachrichten.ack(id, "rejected", if (remaining() <= 0) "expired" else reason)
                    output(reject) { check(binding() == original) }
                }
            }
            cancel()
            frames.clear()
            target.clear()
        }
    }
}
