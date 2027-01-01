package io.gitlab.maik3531.magnolienotes.telefon

import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test
import java.io.File
import java.util.concurrent.TimeUnit

/** CI only. Standard streams isolate the desktop protocol test peer from
 * Android storage and make each chunk depend on its actual Notes request. */
class DesktopPipe1411Test {
    @Test(timeout = 60000) fun desktopBytesToNotes() {
        val p = SingleFileReceiveTest.Probe()
        val root = File(requireNotNull(System.getenv("GITHUB_WORKSPACE")))
        val windows = File.separatorChar == '\\'
        val command = if (windows) listOf("dotnet", File(root, "magnolie-organizer-windows/tests/bin/Release/net8.0/CoreTests.dll").path, "--pipe1411")
            else listOf("/usr/bin/python3", "-B", File(root, "pruefungen/1411/peer.py").path)
        val process = ProcessBuilder(command).directory(root).redirectError(ProcessBuilder.Redirect.INHERIT).start()
        try {
            val reader = process.inputStream.bufferedReader()
            val writer = process.outputStream.bufferedWriter()
            fun emit(value: JsonObject) { writer.write(value.toString()); writer.newLine(); writer.flush() }
            fun next() = Json.parseToJsonElement(requireNotNull(reader.readLine())).jsonObject
            emit(p.offer)
            val offer = next()
            val manifest = DeviceFileOfferEnvelope.validate(offer, p.pc.deviceId, p.phone.deviceId, p.now)
            assertNotEquals(p.offer.string("message_id"), offer.string("message_id"))
            assertEquals(p.manifest.fingerprint, manifest.fingerprint)
            val binding = requireNotNull(p.sink.operationBinding(p.destination))
            var chunks = 0
            lateinit var transfer: SingleFileReceive
            transfer = SingleFileReceive(p.channel, offer, manifest, binding, { p.sink.operationBinding(p.destination) },
                { frame, current ->
                    current()
                    emit(frame)
                    if (frame["kind"] == JsonPrimitive(DeviceFileChunkEnvelope.REQUEST)) {
                        assertTrue(transfer.chunk(p.channel, next()))
                        chunks++
                    }
                }, { p.now }, { p.tick })
            assertTrue(transfer.run { transfer.pick() && transfer.choose { p } })
            writer.close()
            assertTrue(process.waitFor(10, TimeUnit.SECONDS))
            assertEquals(0, process.exitValue())
            assertEquals("SAVED 65540", reader.readLine())
            assertEquals(2, chunks)
            assertTrue(p.verified && p.recorded && p.closed)
            assertArrayEquals(p.bytes, p.written.toByteArray())
            println("PASS 1411 desktop to Notes, 65540 bytes, 2 requests, saved, SHA-256 " + fileHash(p.written.toByteArray()))
        } finally { process.destroyForcibly() }
    }
}
