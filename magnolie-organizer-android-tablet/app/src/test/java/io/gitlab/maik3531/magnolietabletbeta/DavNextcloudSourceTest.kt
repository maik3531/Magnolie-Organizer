package io.gitlab.maik3531.magnolietabletbeta

import java.io.ByteArrayInputStream
import java.io.IOException
import java.security.MessageDigest
import java.util.UUID
import org.junit.Assert.*
import org.junit.Test

class DavNextcloudSourceTest {
    private val chunkSize = 8 * 1024 * 1024

    private fun sha(bytes: ByteArray) = MessageDigest.getInstance("SHA-256").digest(bytes)
        .joinToString("") { "%02x".format(it.toInt() and 0xff) }

    private fun upload(size: Int) = DavClient("https://fixture.invalid/nextcloud", "person", "fixture", DavAccountType.NEXTCLOUD,
        BoundedHttpTransport { _, _ -> error("Source preparation must not use the network") })
        .nextcloudOriginalUpload(listOf("Videos"), UUID.randomUUID(), size.toLong()) {}

    @Test fun nonseekableSourceReopensAndOnlyMissingPartsAreEmitted() {
        val bytes = ByteArray(chunkSize + 123) { (it * 31).toByte() }
        var opens = 0
        val original = DavGenericUploadStage.Original(bytes.size.toLong(), sha(bytes)) { read ->
            opens++
            val sequential = object : ByteArrayInputStream(bytes) {
                override fun skip(count: Long): Long = error("No SEEK or skip")
                override fun reset() = error("Cannot rewind this descriptor")
                override fun markSupported() = false
                override fun read(buffer: ByteArray, offset: Int, length: Int): Int {
                    check(length <= 65_536) { "Read exceeded the bounded block" }
                    return super.read(buffer, offset, minOf(length, 417))
                }
            }
            sequential.use(read)
        }
        val plan = DavNextcloudSource.prepare(upload(bytes.size), original, DavCancellation()) {}
        val sent = mutableListOf<Int>()
        lateinit var expired: DavGenericUploadStage.Original
        plan.sendMissing(setOf(2), DavCancellation(), {}) { number, part ->
            sent.add(number)
            part.read { input -> assertArrayEquals(bytes.copyOfRange(chunkSize, bytes.size), input.readBytes()) }
            expired = part
        }
        assertEquals(2, opens)
        assertEquals(listOf(2), sent)
        assertThrows(DavException::class.java) { expired.read { fail("Escaped chunk reader stayed live") } }
    }

    @Test fun sameLengthMutationAndProviderCloseFailureCannotSendTheLastPart() {
        val bytes = ByteArray(chunkSize + 123) { (it * 13).toByte() }
        var closeFailure = false
        val original = DavGenericUploadStage.Original(bytes.size.toLong(), sha(bytes)) { read ->
            bytes.inputStream().use(read)
            if (closeFailure) throw IOException("Provider terminated before a trustworthy close")
        }
        val plan = DavNextcloudSource.prepare(upload(bytes.size), original, DavCancellation()) {}
        val index = bytes.lastIndex
        val before = bytes[index]
        bytes[index] = (before.toInt() xor 1).toByte()
        val changed = assertThrows(DavException::class.java) {
            plan.sendMissing(setOf(2), DavCancellation(), {}) { _, _ -> fail("Changed part was offered") }
        }
        assertEquals("dav_original_changed", changed.code)
        bytes[index] = before
        closeFailure = true
        assertThrows(IOException::class.java) {
            plan.sendMissing(setOf(2), DavCancellation(), {}) { _, _ -> fail("Final part was offered before provider close") }
        }
    }
}
