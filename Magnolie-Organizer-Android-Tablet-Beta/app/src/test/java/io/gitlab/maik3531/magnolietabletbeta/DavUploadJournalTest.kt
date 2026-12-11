package io.gitlab.maik3531.magnolietabletbeta

import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.security.MessageDigest
import java.util.UUID
import java.util.concurrent.TimeUnit
import javax.crypto.spec.SecretKeySpec
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.SocketPolicy
import org.junit.Assert.*
import org.junit.Test

class DavUploadJournalTest {
    private val key = SecretKeySpec(ByteArray(32) { (it + 1).toByte() }, "AES")
    private val scope = DavUploadJournal.Scope("1".repeat(32), DavOriginalsDirection.PHOTO_UPLOAD, "image.jpg",
        "content://fixture.provider/tree/chosen/document/image")
    private val bytes = "first original"
    private val etag = "\"staged\""

    private fun original(value: String = bytes): DavGenericUploadStage.Original {
        val data = value.toByteArray()
        val digest = MessageDigest.getInstance("SHA-256").digest(data).joinToString("") { "%02x".format(it.toInt() and 255) }
        return DavGenericUploadStage.Original(data.size.toLong(), digest) { read -> data.inputStream().use(read) }
    }

    private fun withJournal(test: (File) -> Unit) {
        val directory = Files.createTempDirectory("dav-upload-journal").toFile()
        try { test(directory) } finally { directory.deleteRecursively() }
    }

    private fun DAVTest.TlsFixture.factory(): (UUID) -> DavGenericUploadStage {
        val transport = transport()
        val client = DavClient(uri("/account").toASCIIString(), "person", "fixture", DavAccountType.GENERIC_DAV, transport)
        return { id -> client.genericUploadStage(listOf("Photos"), id, transport) {} }
    }

    private fun DAVTest.TlsFixture.readback(value: String) {
        server.enqueue(MockResponse().setHeader("Content-Length", value.toByteArray().size).setHeader("ETag", etag))
        server.enqueue(MockResponse().setHeader("ETag", etag).setBody(value))
    }

    private fun DAVTest.TlsFixture.take() = requireNotNull(server.takeRequest(2, TimeUnit.SECONDS))

    @Test fun lostPutReplyReopensExactStageBeforeAnyNewWrite() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val remote = tls.factory()
            val source = original()
            tls.server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST))
            assertThrows(IOException::class.java) {
                DavUploadJournal(directory, { key }).stage(scope, source, DavCancellation(), {}, remote)
            }
            val put = tls.take()
            assertEquals("PUT", put.method)
            tls.readback(bytes)
            val proved = DavUploadJournal(directory, { key }).stage(scope, source, DavCancellation(), {}, remote)
            assertEquals(source.sha256, proved.sha256)
            assertEquals(etag, proved.etag)
            assertEquals("/account/Photos/.magnolie-upload-${proved.uploadId}.part", put.path)
            assertEquals("HEAD", tls.take().method)
            assertEquals("GET", tls.take().method)
            assertEquals(3, tls.server.requestCount)
        }
    }

    @Test fun missingUncertainStageAndRepeatedEarlierBytesNeverReuseAnUploadId() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val remote = tls.factory()
            tls.server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST))
            assertThrows(IOException::class.java) {
                DavUploadJournal(directory, { key }).stage(scope, original(), DavCancellation(), {}, remote)
            }
            val oldPath = tls.take().path
            tls.server.enqueue(MockResponse().setResponseCode(404))
            val missing = assertThrows(DavException::class.java) {
                DavUploadJournal(directory, { key }).stage(scope, original(), DavCancellation(), {}, remote)
            }
            assertEquals(404, missing.status)
            val check = tls.take()
            assertEquals("HEAD", check.method)
            assertEquals(oldPath, check.path)
            val ids = listOf(bytes, "another original", bytes).map { value ->
                tls.server.enqueue(MockResponse().setResponseCode(201))
                tls.readback(value)
                val stage = DavUploadJournal(directory, { key }).stage(scope, original(value), DavCancellation(), {}, remote)
                val put = tls.take()
                assertEquals("PUT", put.method)
                assertEquals("*", put.getHeader("If-None-Match"))
                assertNotEquals(oldPath, put.path)
                assertEquals("HEAD", tls.take().method)
                assertEquals("GET", tls.take().method)
                stage.uploadId
            }
            assertEquals(3, ids.toSet().size)
            assertEquals(4, directory.listFiles()!!.size)
        }
    }

    @Test fun interruptedLocalWriteAheadNeverOpensTheNetworkAndRecoveryHoldsTheRecord() = withJournal { directory ->
        var replaces = 0
        val storage = object : StorageFileOps by NioStorageFileOps {
            override fun atomicReplace(source: File, destination: File) {
                if (++replaces == 2) throw IOException("interrupted sending checkpoint")
                NioStorageFileOps.atomicReplace(source, destination)
            }
        }
        DAVTest.TlsFixture().use { tls ->
            val remote = tls.factory()
            assertThrows(IOException::class.java) {
                DavUploadJournal(directory, { key }, storage).stage(scope, original(), DavCancellation(), {}, remote)
            }
            val held = assertThrows(DavException::class.java) {
                DavUploadJournal(directory, { key }).stage(scope, original(), DavCancellation(), {}, remote)
            }
            assertEquals("dav_original_stage_held", held.code)
            assertEquals(0, tls.server.requestCount)
        }
    }
}
