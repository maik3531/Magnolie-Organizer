package io.gitlab.maik3531.magnolienotes.telefon

import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test
import java.io.ByteArrayOutputStream

class SingleFileReceiveTest {
    internal class Probe(val bytes: ByteArray = ByteArray(65540) { it.toByte() }) : SingleFileTarget {
        val channel = Any()
        val destination = "c".repeat(64)
        val pc = NativeFileControlIdentity("sender_fixture_01", "d".repeat(64))
        val phone = NativeFileControlIdentity("receiver_fixture_01", "e".repeat(64))
        private val sender = NativeFileControlPeer(pc.deviceId, pc.identitySha256, channel, true, true, true, true, true)
        private val receiver = NativeFileControlPeer(phone.deviceId, phone.identitySha256, Any(), true, true, true, true, true)
        private val sendGrant = NativeLocalFileGrant(DeviceFileGrantState(1, "a".repeat(64), true, false), Any(), true)
        private val receiveGrant = NativeLocalFileGrant(DeviceFileGrantState(1, "b".repeat(64), false, true), Any(), true)
        val source = NativeFileControlSession(pc, { receiver }, { sendGrant })
        val sink = NativeFileControlSession(phone, { sender }, { receiveGrant })
        init {
            fun exchange(a: NativeFileControlSession, b: NativeFileControlSession, peer: NativeFileControlPeer) {
                val packet = a.packet()
                a.markSent(packet)
                b.observeRemote(packet, peer)
            }
            exchange(source, sink, sender)
            exchange(sink, source, receiver)
            if (source.needsPacket()) exchange(source, sink, sender)
            if (sink.needsPacket()) exchange(sink, source, receiver)
            assertEquals(source.binding(destination, true), sink.binding(destination))
        }
        var now = 1_800_000_000_000L
        var tick = 0L
        val manifest = DeviceFileManifest.parse(buildJsonObject {
            put("format", 1)
            put("transfer_id", "1".repeat(32))
            put("source_id", "2".repeat(32))
            put("sender_id", pc.deviceId)
            put("receiver_id", phone.deviceId)
            put("chunk_bytes", DeviceFileManifest.CHUNK_BYTES)
            put("total_bytes", bytes.size)
            put("files", buildJsonArray {
                add(buildJsonObject {
                    put("id", "3".repeat(32))
                    put("path", "synthetic.bin")
                    put("size", bytes.size)
                    put("sha256", fileHash(bytes))
                })
            })
        })
        val offer = DeviceFileOfferEnvelope.create(manifest, now)
        val frames = mutableListOf<JsonObject>()
        val kinds get() = frames.mapNotNull { it["kind"]?.jsonPrimitive?.content }
        val written = ByteArrayOutputStream()
        var recorded = false
        var verified = false
        var unlocked = true
        var altered = false
        var changed = false
        var failAt = ""
        var closed = false
        private val grant = requireNotNull(sink.operationBinding(destination))
        val transfer: SingleFileReceive = SingleFileReceive(channel, offer, manifest, grant, {
            if (!unlocked) null else if (changed) grant.copy(session = "different") else sink.operationBinding(destination)
        }, ::output, { now }, { tick })
        private fun output(frame: JsonObject, current: () -> Unit) {
            current()
            if (frame["kind"] == JsonPrimitive(DeviceFileAcceptanceEnvelope.KIND)) check(failAt != "accept")
            frames.add(frame)
            if (frame["kind"] == JsonPrimitive(DeviceFileChunkEnvelope.REQUEST)) {
                val request = DeviceFileChunkEnvelope.parseRequest(frame, now)
                val start = request.chunkIndex * 65536
                val chunk = bytes.copyOfRange(start, minOf(start + 65536, bytes.size))
                if (altered) chunk[0] = 77
                val reply = DeviceFileChunkEnvelope.response(request, chunk, now)
                assertFalse(transfer.chunk(Any(), reply))
                if (failAt == "session") changed = true
                if (failAt == "lock") unlocked = false
                val received = if (failAt == "binding") JsonObject(reply + ("body" to
                    JsonObject(reply.getValue("body").jsonObject + ("destination_token" to JsonPrimitive("0".repeat(64)))))) else reply
                assertTrue(transfer.chunk(channel, received))
                if (failAt == "send") error("failed after early reply")
            }
        }
        fun pick() {
            assertTrue(transfer.pick())
            assertFalse(transfer.pick())
            assertTrue(transfer.choose { check(failAt != "open"); this })
            assertFalse(transfer.choose { error("duplicate selection") })
            assertTrue(frames.isEmpty())
        }
        override fun append(bytes: ByteArray, current: () -> Unit) {
            current()
            written.write(bytes)
        }
        override fun finish(file: DeviceManifestFile, current: () -> Unit) {
            current()
            check(failAt != "readback")
            check(fileHash(written.toByteArray()) == file.sha256)
            verified = true
        }
        override fun record(receipt: JsonObject, current: () -> Unit): String {
            current()
            check(verified && failAt != "record")
            if (failAt == "revoke") sink.close()
            recorded = true
            return fileHash(TelefonKanonisch.bytes(receipt))
        }
        override fun close() { closed = true }
    }

    @Test fun exactTwoChunkReceiptAfterSelectionAndReadback() {
        val p = Probe()
        assertTrue(p.transfer.run { p.pick(); true })
        assertEquals(listOf("file_transfer.accept", "file_transfer.chunk.request",
            "file_transfer.chunk.request", "file_transfer.saved"), p.kinds)
        val accepted = DeviceFileAcceptanceEnvelope.parse(p.frames.first(), p.now)
        val saved = DeviceFileSavedEnvelope.parse(p.frames.last(), p.manifest, p.now)
        assertEquals(p.offer.string("message_id"), accepted.offerId)
        assertEquals(accepted.acceptanceSha256, saved.acceptanceSha256)
        assertEquals(accepted.permissionEpoch, saved.permissionEpoch)
        assertEquals(p.destination, saved.destinationToken)
        assertTrue(p.closed && p.recorded && p.verified)
        assertArrayEquals(p.bytes, p.written.toByteArray())
        if (System.getenv("NOTES_1411_SYNTHETIC_PROOF") == "1") {
            val proof = java.io.File(System.getenv("GITHUB_WORKSPACE"), "magnolie-notes/app/build/notes-1411.json")
            proof.writeText(JsonArray(listOf(p.offer) + p.frames).toString())
        }
        assertFalse(p.transfer.pick())
    }

    @Test fun emptyFileStillRequiresReadback() {
        val p = Probe(byteArrayOf())
        assertTrue(p.transfer.run { p.pick(); true })
        assertEquals(listOf("file_transfer.accept", "file_transfer.saved"), p.kinds)
        assertTrue(p.verified && p.recorded)
    }

    @Test fun declineCancelExpirationAndMissingNotificationNeverAccept() {
        for (case in listOf("decline", "cancel", "wall", "elapsed", "denied", "unavailable", "lock")) {
            val p = Probe()
            assertFalse(case, p.transfer.run {
                when (case) {
                    "decline" -> p.transfer.decline()
                    "cancel" -> { p.transfer.pick(); p.transfer.cancel() }
                    "wall" -> p.now += 60_000
                    "elapsed" -> p.tick += 60_000
                    "lock" -> p.unlocked = false
                    "unavailable" -> { p.failAt = "open"; p.pick() }
                }
                case != "denied"
            })
            assertTrue(case, p.kinds.isEmpty())
            assertFalse(p.transfer.choose { p })
            assertFalse(p.transfer.pick())
            assertEquals(0, p.written.size())
        }
    }

    @Test fun earlyReplyAndTransportOrAuthorityChangesLeaveNoSuccess() {
        for (case in listOf("accept", "session", "lock", "binding", "send", "readback", "record", "revoke")) {
            val p = Probe()
            p.failAt = case
            assertFalse(case, p.transfer.run { p.pick(); true })
            assertFalse(case, "file_transfer.saved" in p.kinds)
            assertTrue(case, p.closed)
            if (case !in listOf("readback", "record", "revoke")) assertEquals(case, 0, p.written.size())
        }
    }

    @Test fun validChunkHashesCannotReplaceWholeFileVerification() {
        val p = Probe()
        p.altered = true
        assertFalse(p.transfer.run { p.pick(); true })
        assertFalse(p.recorded)
        assertFalse("file_transfer.saved" in p.kinds)
    }
}
