package io.gitlab.maik3531.magnolienotes.telefon

import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test
import java.security.MessageDigest

class NativeImageAnimationTest {
    private fun hex(value: String) = value.chunked(2).map { it.toInt(16).toByte() }.toByteArray()
    internal fun gif(frames: Int = 1): ByteArray {
        val header = hex("47494638396101000100800000000000ffffff")
        val image = hex("2c0000000001000100000202440100")
        return header + (0 until frames).fold(ByteArray(0)) { data, _ -> data + image } + byteArrayOf(0x3B)
    }
    private fun manifest(data: ByteArray, path: String = "not-an-extension-hint.bin") = DeviceFileManifest.parse(buildJsonObject {
        put("format", 1); put("transfer_id", "1".repeat(32)); put("source_id", "2".repeat(32))
        put("sender_id", "sender_fixture_01"); put("receiver_id", "receiver_fixture_01")
        put("chunk_bytes", DeviceFileManifest.CHUNK_BYTES); put("total_bytes", data.size)
        put("files", JsonArray(listOf(buildJsonObject {
            put("id", "3".repeat(32)); put("path", path); put("size", data.size)
            put("sha256", MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02x".format(it.toInt() and 255) })
        })))
    })
    private fun inspect(data: ByteArray, path: String = "arbitrary.bin") = NativeImageAnimation.inspect(manifest(data, path), "3".repeat(32)) { index ->
        data.copyOfRange(index * DeviceFileManifest.CHUNK_BYTES, minOf(data.size, (index + 1) * DeviceFileManifest.CHUNK_BYTES))
    }

    @Test fun actualContainerFramesNotFilenameSelectStillOrAnimated() {
        assertEquals(NativeImageAnimationKind.STILL, inspect(gif(), "claims-animated.gif").kind)
        val observed = inspect(gif(2), "unrelated.jpg")
        assertEquals(NativeImageAnimationKind.ANIMATED, observed.kind)
        assertEquals(manifest(gif(2), "unrelated.jpg").fingerprint, observed.manifestSha256)
        assertFalse(observed.grantsWriteAuthority); assertFalse(observed.isSavedReceipt)
        assertEquals(NativeImageAnimationKind.UNKNOWN, inspect("not a GIF".toByteArray(), "animated.gif").kind)
    }

    @Test fun imageMarkersInsideCommentSubBlocksDoNotManufactureAnotherFrame() {
        val source = gif()
        val comment = byteArrayOf(0x21, 0xFE.toByte(), 3, 0x2C, 0x2C, 0x2C, 0)
        assertEquals(NativeImageAnimationKind.STILL, inspect(source.dropLast(1).toByteArray() + comment + byteArrayOf(0x3B)).kind)
    }

    @Test fun applicationHeaderStillCountsAgainstTheBlockBudget() {
        val prefix = gif().dropLast(1).toByteArray() + hex("21ff0b4e45545343415045322e30")
        // Image (3), application marker/header/terminator (3), trailer (1).
        fun source(count: Int) = prefix + ByteArray(2 * count) { 1 } + hex("003b")
        assertEquals(NativeImageAnimationKind.STILL, inspect(source(99_993)).kind)
        assertEquals(NativeImageAnimationKind.UNKNOWN, inspect(source(99_994)).kind)
    }

    @Test fun everyFrameMustFitTheCanvasAndUseOnlyDefinedDescriptorBits() {
        val pair = gif(2).also { it[6] = 2; it[8] = 2 }
        val second = pair.size - 16
        pair[second + 1] = 1; pair[second + 3] = 1 // exact bottom-right edge
        pair[second + 9] = 0x60 // interlace and sort
        assertEquals(NativeImageAnimationKind.ANIMATED, inspect(pair).kind)
        for (offset in listOf(1, 3, 5, 7, 9)) {
            val bad = pair.copyOf().also { it[second + offset] = if (offset == 9) 8 else 2 }
            assertEquals("descriptor $offset", NativeImageAnimationKind.UNKNOWN, inspect(bad).kind)
        }
        val large = gif(49).also { for (i in 6..9) it[i] = -1 }
        assertEquals(NativeImageAnimationKind.ANIMATED, inspect(large).kind)
    }

    @Test fun paletteAndTransparencyAreScopedToOneFrame() {
        val header = hex("47494638396101000100000000")
        val frame = hex("2c0000000001000100000202440100")
        val local = hex("2c000000000100010081000000ffffff1122334455660202440100")
        val control = hex("21f9040d00000300") // disposal 3, transparent index 3
        val end = hex("3b")
        assertEquals(NativeImageAnimationKind.STILL, inspect(header + control + local + end).kind)
        assertEquals(NativeImageAnimationKind.UNKNOWN, inspect(header + frame + end).kind)
        assertEquals(NativeImageAnimationKind.UNKNOWN, inspect(header + local + frame + end).kind)
        val global = gif(0).copyOf(19)
        assertEquals(NativeImageAnimationKind.ANIMATED, inspect(global + control + local + frame + end).kind)
        val small = hex("2c000000000100010080000000ffffff0202440100")
        val four = global.copyOf().also { it[10] = 0x81.toByte() } + hex("112233445566")
        assertEquals(NativeImageAnimationKind.UNKNOWN, inspect(four + control + small + end).kind)
    }

    @Test fun extensionsRequireKnownLabelsValidHeadersAndOneControlPerImage() {
        val prefix = gif().dropLast(1).toByteArray()
        val frame = hex("2c00000000010001000002024401003b")
        val control = hex("21f904000000ff00") // disabled transparency ignores index
        val comment = hex("21fe012c00")
        val app = hex("21ff0b4e45545343415045322e300301000000")
        assertEquals(NativeImageAnimationKind.ANIMATED, inspect(prefix + control + comment + app + frame).kind)
        assertEquals(NativeImageAnimationKind.UNKNOWN, inspect(prefix + control + comment + hex("3b")).kind)
        assertEquals(NativeImageAnimationKind.UNKNOWN, inspect(prefix + control + app + control + frame).kind)
        for (extension in listOf("21f9042000000000", "21f9041000000000", "21f9040100000200",
            "21f90300000000", "21f9040000000001", "21ff012c00", "21ee012c00", "210100")) {
            assertEquals(extension, NativeImageAnimationKind.UNKNOWN, inspect(prefix + hex(extension) + frame).kind)
        }
    }

    @Test fun truncatedMalformedOrTrailingContainersRemainUnknown() {
        val source = gif(2)
        for (end in source.indices) assertEquals("truncated at $end", NativeImageAnimationKind.UNKNOWN, inspect(source.copyOf(end)).kind)
        assertEquals(NativeImageAnimationKind.UNKNOWN, inspect(source + byteArrayOf(0)).kind)
        assertEquals(NativeImageAnimationKind.UNKNOWN, inspect(gif(0)).kind)
        val wrongCodeSize = gif(); wrongCodeSize[29] = 12
        assertEquals(NativeImageAnimationKind.UNKNOWN, inspect(wrongCodeSize).kind)
    }

    @Test fun fullByteHashAndExactChunkSizesAreRequiredEvenForUnknownFormats() {
        val data = gif(2); val manifest = manifest(data)
        assertThrows(PhotoFolderScopeError::class.java) {
            NativeImageAnimation.inspect(manifest, "3".repeat(32)) { data.copyOf().also { it[0] = 0 } }
        }
        assertThrows(PhotoFolderScopeError::class.java) { NativeImageAnimation.inspect(manifest, "3".repeat(32)) { data.copyOf(data.size - 1) } }
        assertThrows(PhotoFolderScopeError::class.java) { NativeImageAnimation.inspect(manifest, "f".repeat(32)) { data.copyOf() } }
    }

    @Test fun providerReadFailureIsNotDowngradedToUnknownAndAllReturnedPlaintextIsCleared() {
        val data = gif(2); val supplied = mutableListOf<ByteArray>()
        NativeImageAnimation.inspect(manifest(data), "3".repeat(32)) { data.copyOf().also { supplied += it } }
        assertTrue(supplied.isNotEmpty()); assertTrue(supplied.all { part -> part.all { it == 0.toByte() } })
        assertThrows(java.io.IOException::class.java) {
            NativeImageAnimation.inspect(manifest(data), "3".repeat(32)) { throw java.io.IOException("native read revoked") }
        }
    }

    @Test fun laterSameLengthAnimationCannotReplaceManifestBytes() {
        val later = gif(2)
        val first = later.copyOf().also { it[0] = 0 }
        val supplied = mutableListOf<ByteArray>()
        val observed = NativeImageAnimation.inspect(manifest(first), "3".repeat(32)) { index ->
            assertEquals(0, index)
            (if (supplied.isEmpty()) first else later).copyOf().also { supplied += it }
        }
        assertEquals(NativeImageAnimationKind.UNKNOWN, observed.kind)
        assertEquals(1, supplied.size)
        assertTrue(supplied.single().all { it == 0.toByte() })
    }

    @Test fun earlyExitStillChecksEveryRemainingChunkAndClearsBuffers() {
        val n = DeviceFileManifest.CHUNK_BYTES
        for (header in listOf("broken", "GIF89a")) {
            val source = ByteArray(2 * n + 3) { 1 }
            header.toByteArray().copyInto(source)
            source[6] = 0; source[7] = 0 // InvalidGif for a recognized header
            val manifest = manifest(source)
            fun readTail(tail: () -> ByteArray): NativeImageAnimationKind {
                val supplied = mutableListOf<ByteArray>()
                try {
                    return NativeImageAnimation.inspect(manifest, "3".repeat(32)) { index ->
                        assertEquals(supplied.size, index)
                        assertTrue(supplied.lastOrNull()?.all { it == 0.toByte() } ?: true)
                        val part = if (index < 2) source.copyOfRange(index * n, (index + 1) * n) else tail()
                        part.also { supplied += it }
                    }.kind
                } finally {
                    assertTrue(supplied.all { part -> part.all { it == 0.toByte() } })
                }
            }
            assertEquals(NativeImageAnimationKind.UNKNOWN, readTail { byteArrayOf(1, 1, 1) })
            assertEquals("image_animation_source_hash_changed", assertThrows(PhotoFolderScopeError::class.java) {
                readTail { byteArrayOf(1, 1, 2) }
            }.code)
            assertEquals("image_animation_source_chunk_changed", assertThrows(PhotoFolderScopeError::class.java) {
                readTail { byteArrayOf(1, 1) }
            }.code)
            val revoked = SecurityException("revoked")
            assertSame(revoked, assertThrows(SecurityException::class.java) { readTail { throw revoked } })
        }
    }

    @Test fun boundedChunkReaderParsesFramesAcrossChunkBoundaryWithoutWholeFileBuffer() {
        val prefix = gif().dropLast(1).toByteArray()
        val comments = (0 until 260).fold(ByteArray(0)) { bytes, _ -> bytes + byteArrayOf(0x21, 0xFE.toByte(), 255.toByte()) + ByteArray(255) { 0x2C } + byteArrayOf(0) }
        val image = hex("2c0000000001000100000202440100")
        val source = prefix + comments + image + byteArrayOf(0x3B)
        val manifest = manifest(source)
        val n = DeviceFileManifest.CHUNK_BYTES
        val supplied = mutableListOf<ByteArray>()
        val observed = NativeImageAnimation.inspect(manifest, "3".repeat(32)) { index ->
            assertEquals(supplied.size, index)
            source.copyOfRange(index * n, minOf(source.size, (index + 1) * n)).also { supplied += it }
        }
        assertEquals(NativeImageAnimationKind.ANIMATED, observed.kind)
        assertEquals(2, supplied.size)
        assertTrue(supplied.all { part -> part.all { it == 0.toByte() } })
        source[prefix.size + 3] = 0 // skipped comment payload
        assertEquals("image_animation_source_hash_changed", assertThrows(PhotoFolderScopeError::class.java) {
            NativeImageAnimation.inspect(manifest, "3".repeat(32)) { index ->
                source.copyOfRange(index * n, minOf(source.size, (index + 1) * n))
            }
        }.code)
    }
}
