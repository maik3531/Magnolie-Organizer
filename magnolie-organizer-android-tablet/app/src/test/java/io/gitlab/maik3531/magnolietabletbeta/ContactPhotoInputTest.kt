package io.gitlab.maik3531.magnolietabletbeta

import java.io.ByteArrayInputStream
import java.util.concurrent.CancellationException
import org.junit.Assert.*
import org.junit.Test

class ContactPhotoInputTest {
    private val png = byteArrayOf(0x89.toByte(), 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a, 1)

    @Test fun identifiesSupportedSignaturesAndPreservesSelectedBytes() {
        val cases = mapOf(
            "image/png" to png,
            "image/jpeg" to byteArrayOf(0xff.toByte(), 0xd8.toByte(), 0xff.toByte()),
            "image/gif" to "GIF89a".toByteArray(),
            "image/webp" to "RIFF0000WEBP".toByteArray()
        )
        for ((mime, bytes) in cases) {
            val photo = ContactPhotoInput.read(ByteArrayInputStream(bytes), null) {}
            assertEquals(mime, photo.mimeType)
            assertEquals(StandardBase64.encode(bytes), photo.base64)
        }
    }

    @Test fun rejectsWrongTypeUnsupportedContentAndBytesAboveLimit() {
        assertThrows(IllegalArgumentException::class.java) {
            ContactPhotoInput.read(ByteArrayInputStream(png), "image/jpeg") {}
        }
        assertThrows(IllegalStateException::class.java) {
            ContactPhotoInput.read(ByteArrayInputStream("<svg/>".toByteArray()), "image/png") {}
        }
        val tooLarge = ByteArray(ContactPhotoInput.maximumBytes + 1)
        png.copyInto(tooLarge)
        assertThrows(IllegalArgumentException::class.java) {
            ContactPhotoInput.read(ByteArrayInputStream(tooLarge), "image/png") {}
        }
    }

    @Test fun closesTheStreamWhenThePickerAuthorityChanges() {
        var closed = false
        val input = object : ByteArrayInputStream(png) {
            override fun close() { closed = true; super.close() }
        }
        var checks = 0
        assertThrows(CancellationException::class.java) {
            ContactPhotoInput.read(input, "image/png") {
                if (++checks > 1) throw CancellationException()
            }
        }
        assertTrue(closed)
    }
}
