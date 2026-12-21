package io.gitlab.maik3531.magnolietabletbeta

import java.nio.ByteBuffer
import java.security.MessageDigest
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

/** Reads the authenticated MGA1 images from the shared desktop sources. */
internal object ProtectedCoffeeQr {
    private const val HEADER_SIZE = 24
    private const val TAG_SIZE = 16
    private const val MAX_CONTAINER_SIZE = HEADER_SIZE + (1024 * 1024) + TAG_SIZE
    private val pngPrefix = byteArrayOf(0x89.toByte(), 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a)
    private val jpegPrefix = byteArrayOf(0xff.toByte(), 0xd8.toByte(), 0xff.toByte())

    fun decode(container: ByteArray): ByteArray = decode(container, 1, 1, pngPrefix)
    fun decodePortrait(container: ByteArray): ByteArray = decode(container, 2, 2, jpegPrefix)

    private fun decode(container: ByteArray, image: Byte, mime: Byte, signature: ByteArray): ByteArray {
        val headerPrefix = byteArrayOf(0x4d, 0x47, 0x41, 0x31, 1, image, mime, 0)
        require(container.size in (HEADER_SIZE + TAG_SIZE)..MAX_CONTAINER_SIZE)
        require(container.copyOfRange(0, headerPrefix.size).contentEquals(headerPrefix))
        require(ByteBuffer.wrap(container, 20, 4).int == container.size - HEADER_SIZE)
        val key = MessageDigest.getInstance("SHA-256")
            .digest("Magnolie/native-personal-assets/2026/MGA-v1".toByteArray(Charsets.UTF_8))
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(Cipher.DECRYPT_MODE, SecretKeySpec(key, "AES"),
            GCMParameterSpec(TAG_SIZE * 8, container.copyOfRange(8, 20)))
        cipher.updateAAD(container, 0, HEADER_SIZE)
        val decoded = cipher.doFinal(container, HEADER_SIZE, container.size - HEADER_SIZE)
        require(decoded.size >= signature.size && decoded.copyOfRange(0, signature.size).contentEquals(signature))
        return decoded
    }
}
