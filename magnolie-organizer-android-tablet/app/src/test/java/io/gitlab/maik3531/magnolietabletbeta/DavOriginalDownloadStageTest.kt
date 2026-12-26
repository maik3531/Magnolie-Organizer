package io.gitlab.maik3531.magnolietabletbeta

import java.io.File
import java.io.IOException
import java.io.ByteArrayOutputStream
import java.nio.file.Files
import java.security.MessageDigest
import java.util.concurrent.TimeUnit
import javax.crypto.spec.SecretKeySpec
import okhttp3.mockwebserver.MockResponse
import okio.Buffer
import org.junit.Assert.*
import org.junit.Test

class DavOriginalDownloadStageTest {
    private val block = 1_048_576
    private val etag = "\"fixture-etag\""
    private val selection = "1".repeat(32)
    private val key = SecretKeySpec(ByteArray(32) { (it + 1).toByte() }, "AES")

    private fun body(bytes: ByteArray, offset: Int = 0) = Buffer().write(bytes, offset, bytes.size - offset)

    private fun DAVTest.TlsFixture.source(scope: String = selection): DavOriginalDownload {
        val transport = transport()
        return DavClient(uri("/account").toASCIIString(), "person", "fixture", DavAccountType.GENERIC_DAV, transport)
            .originalsDownload(listOf("Photos"), "original.jpg", transport, scope) {}
    }

    private fun DAVTest.TlsFixture.head(size: Int, tag: String = etag) {
        server.enqueue(MockResponse().setHeader("Content-Length", size).setHeader("ETag", tag))
    }

    private fun DAVTest.TlsFixture.get(bytes: ByteArray, offset: Int = 0, tag: String = etag) {
        val response = MockResponse().setHeader("ETag", tag).setBody(body(bytes, offset))
        if (offset > 0) response.setResponseCode(206).setHeader("Content-Range", "bytes $offset-${bytes.lastIndex}/${bytes.size}")
        server.enqueue(response)
    }

    private fun DAVTest.TlsFixture.take() = requireNotNull(server.takeRequest(2, TimeUnit.SECONDS))
    private fun sha(bytes: ByteArray) = MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it.toInt() and 255) }
    private fun withStage(test: (File) -> Unit) {
        val directory = Files.createTempDirectory("dav-original-stage").toFile()
        try { test(directory) } finally { directory.deleteRecursively() }
    }

    @Test fun rememberedTargetMatchHoldsAbsentNameAcrossVersionAndRestart() = withStage { directory ->
        DAVTest.TlsFixture().use { tls ->
            val name = DavOriginalDownloadStage.TargetName("content://fixture/tree/Photos",
                "content://fixture/tree/Photos/document/Photos", "original.jpg")
            val token = DavCancellation()
            val original = byteArrayOf(1, 2, 3)
            tls.head(original.size)
            tls.get(original)
            val first = DavOriginalDownloadStage(directory, { key })
            val source = tls.source()
            val verified = first.prepare(source, token)
            assertEquals(DavDownloadTargetState.MATCHED, first.inspectTarget(source, verified, name, token) {
                assertTrue(matchesDavOriginal(original.inputStream(), verified.size, verified.sha256) {})
                DavDownloadTargetState.MATCHED
            })

            val changed = byteArrayOf(3, 2, 1)
            val changedTag = "\"next-version\""
            tls.head(changed.size, changedTag)
            tls.get(changed, tag = changedTag)
            val reopened = DavOriginalDownloadStage(directory, { key })
            val changedSource = tls.source()
            val current = reopened.prepare(changedSource, token)
            assertEquals(verified.stageId, current.stageId)
            assertEquals(sha(changed), current.sha256)
            assertEquals(DavDownloadTargetState.CONFLICT, reopened.inspectTarget(changedSource, current, name, token) {
                DavDownloadTargetState.ABSENT
            })
            assertEquals("dav_original_stage_held", assertThrows(DavException::class.java) {
                reopened.inspectTarget(changedSource, current, name.copy(name = "other.jpg"), token) {
                    error("Wrong target name reached the local check")
                }
            }.code)

            tls.head(changed.size, changedTag)
            tls.get(changed, tag = changedTag)
            val newSource = tls.source("2".repeat(32))
            val separate = reopened.prepare(newSource, token)
            assertNotEquals(current.stageId, separate.stageId)
            assertEquals(DavDownloadTargetState.ABSENT, reopened.inspectTarget(newSource, separate, name, token) {
                DavDownloadTargetState.ABSENT
            })
            assertTrue(directory.resolve(current.stageId).resolve("target-match.enc").delete())
            assertEquals("dav_original_stage_held", assertThrows(DavException::class.java) {
                reopened.prepare(changedSource, token)
            }.code)
            assertEquals(6, tls.server.requestCount)
        }
    }

    @Test fun strongResumeUsesOnlyTheDurablePrefixAndReadsTheFullShaAgain() = withStage { directory ->
        DAVTest.TlsFixture().use { tls ->
            val bytes = ByteArray(2 * block + 789) { ((it / 123) xor (it * 31)).toByte() }
            tls.head(bytes.size)
            tls.get(bytes)
            var headUpdates = 0
            val interruptedFiles = object : StorageFileOps by NioStorageFileOps {
                override fun atomicReplace(source: File, destination: File) {
                    if (destination.name == "head.enc" && ++headUpdates == 3)
                        throw IOException("stop before second block's head commit")
                    NioStorageFileOps.atomicReplace(source, destination)
                }
            }
            val first = DavOriginalDownloadStage(directory, { key }, interruptedFiles)
            assertThrows(IOException::class.java) { first.prepare(tls.source(), DavCancellation()) }
            assertEquals("HEAD", tls.take().method)
            assertNull(tls.take().getHeader("Range"))
            val interruptedJob = requireNotNull(directory.listFiles()).single()
            assertTrue(interruptedJob.resolve("head.pending").isFile)
            assertTrue(interruptedJob.resolve("block-1.enc").isFile)
            val firstCiphertext = interruptedJob.resolve("block-0.enc").readBytes()
            assertFalse(firstCiphertext.contentEquals(bytes.copyOf(block)))

            tls.head(bytes.size)
            tls.get(bytes, block)
            val recovered = DavOriginalDownloadStage(directory, { key }).prepare(tls.source(), DavCancellation())
            assertEquals(bytes.size.toLong(), recovered.size)
            assertEquals(sha(bytes), recovered.sha256)
            assertEquals("HEAD", tls.take().method)
            assertEquals("bytes=$block-", tls.take().getHeader("Range"))
            val job = directory.resolve(recovered.stageId)
            assertEquals(4, job.listFiles()!!.size) // Encrypted head plus three blocks, no public file.

            tls.head(bytes.size)
            val reread = DavOriginalDownloadStage(directory, { key }).prepare(tls.source(), DavCancellation())
            assertEquals(recovered.stageId, reread.stageId)
            assertEquals(recovered.size, reread.size)
            assertEquals(recovered.sha256, reread.sha256)
            assertEquals("HEAD", tls.take().method)
            assertEquals(5, tls.server.requestCount)
            val downstreamStage = ByteArrayOutputStream()
            DavOriginalDownloadStage(directory, { key }).copyVerified(tls.source(), reread, downstreamStage, DavCancellation())
            assertArrayEquals(bytes, downstreamStage.toByteArray())

            val damaged = job.resolve("block-1.enc")
            val ciphertext = damaged.readBytes()
            ciphertext[ciphertext.lastIndex] = (ciphertext.last().toInt() xor 1).toByte()
            damaged.writeBytes(ciphertext)
            val rejectedStage = ByteArrayOutputStream()
            assertThrows(DavException::class.java) {
                DavOriginalDownloadStage(directory, { key }).copyVerified(tls.source(), reread, rejectedStage, DavCancellation())
            }
            assertEquals(0, rejectedStage.size())
            tls.head(bytes.size)
            val failure = assertThrows(DavException::class.java) {
                DavOriginalDownloadStage(directory, { key }).prepare(tls.source(), DavCancellation())
            }
            assertEquals("dav_original_stage_held", failure.code)
            assertEquals(6, tls.server.requestCount)
        }
    }

    @Test fun weakResumeStartsOverAndAnUnterminatedLastBlockDoesNotBecomeAReceipt() = withStage { directory ->
        DAVTest.TlsFixture().use { tls ->
            val old = ByteArray(block + 100) { 17 }
            val bytes = ByteArray(block + 100) { 29 }
            val weak = "W/\"weak\""
            tls.head(old.size, weak)
            tls.get(old, tag = weak)
            var heads = 0
            val interrupted = DavOriginalDownloadStage(directory, { key }, checkpoint = {
                if (it == "head-durable" && ++heads == 2) throw IOException("stop after first committed block")
            })
            assertThrows(IOException::class.java) { interrupted.prepare(tls.source(), DavCancellation()) }
            tls.take()
            tls.take()
            tls.head(bytes.size, weak)
            tls.server.enqueue(MockResponse().setHeader("ETag", weak)
                .setChunkedBody(body(bytes).writeByte(0), 65_536))
            val sizeFailure = assertThrows(DavException::class.java) {
                DavOriginalDownloadStage(directory, { key }).prepare(tls.source(), DavCancellation())
            }
            assertEquals("dav_original_size_changed", sizeFailure.code)
            tls.take()
            assertNull(tls.take().getHeader("Range"))
            assertFalse(directory.listFiles()!!.single().resolve("block-1.enc").exists())

            tls.head(bytes.size, weak)
            tls.get(bytes, tag = weak)
            val complete = DavOriginalDownloadStage(directory, { key }).prepare(tls.source(), DavCancellation())
            assertEquals(sha(bytes), complete.sha256)
            tls.take()
            assertNull(tls.take().getHeader("Range"))
        }
    }

    @Test fun targetMatchUsesAllOriginalBytesAndRejectsSameLengthEdits() {
        val original = ByteArray(170_381) { (it * 31).toByte() }
        val changed = original.copyOf().apply { this[lastIndex] = (last().toInt() xor 1).toByte() }
        val size = original.size.toLong()
        val digest = sha(original)
        assertTrue(matchesDavOriginal(original.inputStream(), size, digest) {})
        assertFalse(matchesDavOriginal(changed.inputStream(), size, digest) {})
        assertFalse(matchesDavOriginal(original.copyOf(original.size - 1).inputStream(), size, digest) {})
        assertFalse(matchesDavOriginal(original.copyOf(original.size + 1).inputStream(), size, digest) {})
        val cancellation = DavCancellation()
        var checks = 0
        assertThrows(java.util.concurrent.CancellationException::class.java) {
            matchesDavOriginal(original.inputStream(), size, digest) {
                if (++checks == 4) cancellation.cancel()
                cancellation.check()
            }
        }
    }
}
