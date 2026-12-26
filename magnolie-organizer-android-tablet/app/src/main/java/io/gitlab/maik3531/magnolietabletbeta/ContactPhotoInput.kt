package io.gitlab.maik3531.magnolietabletbeta

import java.io.ByteArrayOutputStream
import java.io.InputStream

internal object ContactPhotoInput {
    val mimeTypes = arrayOf("image/jpeg", "image/png", "image/webp", "image/gif")
    const val maximumBytes = 8 * 1024 * 1024

    data class Photo(val mimeType: String, val base64: String)

    fun read(input: InputStream, declaredType: String?, checkCurrent: () -> Unit): Photo {
        val bytes = input.use {
            val output = ByteArrayOutputStream()
            val buffer = ByteArray(8192)
            while (true) {
                checkCurrent()
                val count = it.read(buffer)
                if (count < 0) break
                check(count > 0) { "Contact photo input stopped making progress" }
                require(count <= maximumBytes - output.size()) { "Contact photo is too large" }
                output.write(buffer, 0, count)
            }
            output.toByteArray()
        }
        fun hasSignature(offset: Int, signature: ByteArray) =
            bytes.size >= offset + signature.size && signature.indices.all { bytes[offset + it] == signature[it] }
        fun ascii(offset: Int, text: String) = hasSignature(offset, text.toByteArray(Charsets.US_ASCII))
        val mime = when {
            hasSignature(0, byteArrayOf(0xff.toByte(), 0xd8.toByte(), 0xff.toByte())) -> "image/jpeg"
            hasSignature(0, byteArrayOf(0x89.toByte(), 0x50, 0x4e, 0x47, 0x0d, 0x0a, 0x1a, 0x0a)) -> "image/png"
            ascii(0, "RIFF") && ascii(8, "WEBP") -> "image/webp"
            ascii(0, "GIF87a") || ascii(0, "GIF89a") -> "image/gif"
            else -> error("Unsupported contact photo")
        }
        val declared = declaredType?.trim()?.lowercase(java.util.Locale.ROOT)
        require(declared == null || declared == "application/octet-stream" || declared == mime)
        checkCurrent()
        return Photo(mime, StandardBase64.encode(bytes))
    }
}
