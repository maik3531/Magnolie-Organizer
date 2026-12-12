package io.gitlab.maik3531.magnolietabletbeta

import java.io.File
import java.io.IOException
import java.nio.file.Files
import java.util.UUID
import java.util.concurrent.TimeUnit
import javax.crypto.spec.SecretKeySpec
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.SocketPolicy
import org.junit.Assert.*
import org.junit.Test

class DavNextcloudChunkJournalTest {
    private val key = SecretKeySpec(ByteArray(32) { (it + 1).toByte() }, "AES")
    private val scope = DavUploadJournal.Scope("1".repeat(32), DavOriginalsDirection.VIDEO_UPLOAD, "video.mp4",
        "content://fixture.provider/tree/chosen/document/movie")
    private val tag = "\"first\""
    private val bytes = ByteArray(170_381) { (it * 31).toByte() }
    private fun original() = DavGenericUploadStage.Original.capture({}) { read -> bytes.inputStream().use(read) }

    private fun DAVTest.TlsFixture.upload(): DavClient.NextcloudOriginalUpload =
        DavClient(uri("/account").toASCIIString(), "person", "fixture", DavAccountType.NEXTCLOUD, transport())
            .nextcloudOriginalUpload(listOf("Videos"), UUID.randomUUID(), bytes.size.toLong()) {}

    private fun DAVTest.TlsFixture.offerListing(upload: DavClient.NextcloudOriginalUpload, hasChunk: Boolean, depthOne: Boolean = true) {
        val path = upload.chunk(1).href.rawPath
        val root = if (depthOne) row(path.substringBeforeLast('/') + "/", "<d:resourcetype><d:collection/></d:resourcetype>") else ""
        val part = if (hasChunk) row(path,
            "<d:resourcetype/><d:getcontentlength>${bytes.size}</d:getcontentlength><d:getetag>$tag</d:getetag>") else ""
        server.enqueue(MockResponse().setResponseCode(207).setBody("<d:multistatus xmlns:d=\"DAV:\">$root$part</d:multistatus>"))
    }

    private fun row(href: String, properties: String) = "<d:response><d:href>$href</d:href><d:propstat>" +
        "<d:prop>$properties</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"

    private fun DAVTest.TlsFixture.begin(upload: DavClient.NextcloudOriginalUpload) {
        server.enqueue(MockResponse().setResponseCode(404))
        server.enqueue(MockResponse().setResponseCode(201))
        offerListing(upload, hasChunk = false)
    }

    private fun withJournal(test: (File) -> Unit) {
        val root = Files.createTempDirectory("nextcloud-chunk-journal").toFile()
        try { test(root) } finally { root.deleteRecursively() }
    }

    @Test fun lostPropfindAfterAckReopensOnlyThatReceiptAndCanRepairAnActuallyMissingPart() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val upload = tls.upload()
            fun send() = DavNextcloudChunkJournal(directory, { key }).send(scope, original(), upload, DavCancellation()) {}
            tls.begin(upload)
            tls.server.enqueue(MockResponse().setResponseCode(201).setHeader("ETag", tag))
            tls.server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST))
            assertThrows(DavException::class.java) { send() }
            assertEquals(5, tls.server.requestCount)

            tls.offerListing(upload, hasChunk = true, depthOne = false)
            tls.offerListing(upload, hasChunk = true)
            tls.offerListing(upload, hasChunk = true)
            val proved = mapOf(1 to DavClient.NextcloudChunkReceipt(bytes.size.toLong(), tag))
            assertEquals(proved, send())
            assertEquals(8, tls.server.requestCount)

            // Same original/collection, but the previously confirmed part really is missing.
            tls.offerListing(upload, hasChunk = false)
            tls.server.enqueue(MockResponse().setResponseCode(201).setHeader("ETag", tag))
            tls.offerListing(upload, hasChunk = true, depthOne = false)
            tls.offerListing(upload, hasChunk = true)
            assertEquals(proved, send())
            val requests = List(12) { requireNotNull(tls.server.takeRequest(2, TimeUnit.SECONDS)) }
            assertEquals(listOf("PROPFIND", "PROPFIND", "PROPFIND"), requests.subList(5, 8).map { it.method })
            assertEquals(1, requests.count { it.method == "MKCOL" })
            val writes = requests.filter { it.method == "PUT" }
            assertEquals(2, writes.size)
            assertTrue(writes.all { it.path == upload.chunk(1).href.rawPath && it.getHeader("If-None-Match") == "*" })
            assertTrue(writes.all { it.body.readByteArray().contentEquals(bytes) })
        }
    }

    @Test fun unexplainedServerPartAfterLostPutReplyIsHeldWithoutAnotherPut() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val upload = tls.upload()
            fun send() = DavNextcloudChunkJournal(directory, { key }).send(scope, original(), upload, DavCancellation()) {}
            tls.begin(upload)
            tls.server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST))
            assertThrows(IOException::class.java) { send() }
            tls.offerListing(upload, hasChunk = true)
            val error = assertThrows(DavException::class.java) { send() }
            assertEquals("dav_chunk_changed", error.code)
            assertEquals(5, tls.server.requestCount)
            val methods = List(5) { requireNotNull(tls.server.takeRequest(2, TimeUnit.SECONDS)).method }
            assertEquals(listOf("HEAD", "MKCOL", "PROPFIND", "PUT", "PROPFIND"), methods)
        }
    }

    @Test fun lostAssemblyReplyReadsTheExactStageAndDoesNotAssembleAgain() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val upload = tls.upload()
            fun assemble() = DavNextcloudChunkJournal(directory, { key }).assemble(scope, original(), upload, DavCancellation()) {}
            tls.offerAssembly(upload, MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST))
            assertThrows(IOException::class.java) { assemble() }
            assertEquals(9, tls.server.requestCount)

            val stageTag = "\"assembled\""
            tls.server.enqueue(MockResponse().setHeader("Content-Length", bytes.size).setHeader("ETag", stageTag))
            tls.server.enqueue(MockResponse().setHeader("ETag", stageTag).setBody(okio.Buffer().write(bytes)))
            assertEquals(stageTag, assemble())
            val requests = List(11) { requireNotNull(tls.server.takeRequest(2, TimeUnit.SECONDS)) }
            val move = requests.single { it.method == "MOVE" }
            assertEquals(upload.chunk(1).href.resolve(".file").rawPath, move.path)
            assertEquals(upload.stage.toASCIIString(), move.getHeader("Destination"))
            assertEquals(bytes.size.toString(), move.getHeader("OC-Total-Length"))
            assertEquals("F", move.getHeader("Overwrite"))
            assertEquals(listOf("HEAD", "GET"), requests.takeLast(2).map { it.method })
            assertTrue(requests.takeLast(2).all { it.path == upload.stage.rawPath })

            tls.offerStage(stageTag)
            val denied = assertThrows(DavException::class.java) {
                DavNextcloudChunkJournal(directory, { key }).assemble(scope, original(), upload, DavCancellation(),
                    requireAcknowledgement = true) {}
            }
            assertEquals("dav_original_move_uncertain", denied.code)
            assertEquals(13, tls.server.requestCount)
        }
    }

    @Test fun rejectedAssemblyCannotAdoptAnotherStageOnRestart() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val upload = tls.upload()
            fun assemble() = DavNextcloudChunkJournal(directory, { key }).assemble(scope, original(), upload, DavCancellation()) {}
            tls.offerAssembly(upload, MockResponse().setResponseCode(412))
            assertEquals(412, assertThrows(DavException::class.java) { assemble() }.status)
            assertEquals("dav_chunk_journal_held", assertThrows(DavException::class.java) { assemble() }.code)
            assertEquals(9, tls.server.requestCount)
        }
    }

    private fun DAVTest.TlsFixture.offerAssembly(upload: DavClient.NextcloudOriginalUpload, move: MockResponse) {
        begin(upload)
        server.enqueue(MockResponse().setResponseCode(201).setHeader("ETag", tag))
        offerListing(upload, hasChunk = true, depthOne = false)
        offerListing(upload, hasChunk = true)
        server.enqueue(MockResponse().setResponseCode(404))
        offerListing(upload, hasChunk = true)
        server.enqueue(move)
    }

    @Test fun publicationReopensDurableNextcloudIdAndAcknowledgedAssemblyAfterReadbackFailure() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val publication = File(directory, "publication").apply { check(mkdir()) }
            val parts = File(directory, "chunks").apply { check(mkdir()) }
            val client = DavClient(tls.uri("/account").toASCIIString(), "person", "fixture", DavAccountType.NEXTCLOUD, tls.transport())
            fun publish(factory: (UUID) -> DavClient.NextcloudOriginalUpload) =
                DavUploadJournal(publication, { key }).publishNextcloud(scope, original(), DavCancellation(), {}, {},
                    DavNextcloudChunkJournal(parts, { key }), upload = factory)

            lateinit var id: UUID
            assertThrows(IOException::class.java) {
                publish {
                    id = it
                    throw IOException("Stopped just before starting the remote upload")
                }
            }
            assertEquals(0, tls.server.requestCount)
            val upload = client.nextcloudOriginalUpload(listOf("Videos"), id, bytes.size.toLong()) {}
            fun resume() = publish { currentId -> assertEquals(id, currentId); upload }
            tls.server.enqueue(MockResponse().setResponseCode(404)) // final name before staging
            tls.offerAssembly(upload, MockResponse().setResponseCode(201))
            tls.server.enqueue(MockResponse().setResponseCode(503))
            assertThrows(DavException::class.java) { resume() }
            assertEquals(11, tls.server.requestCount)

            val stageTag = "\"stage\""
            val finalTag = "\"final\""
            tls.offerStage(stageTag)
            tls.server.enqueue(MockResponse().setResponseCode(404)) // final name before MOVE
            tls.offerStage(stageTag)
            tls.server.enqueue(MockResponse().setResponseCode(201).setHeader("ETag", finalTag))
            tls.server.enqueue(MockResponse().setResponseCode(404)) // stage after MOVE
            tls.offerStage(finalTag)
            val result = resume()
            assertEquals(id, result.uploadId)
            assertEquals(finalTag, result.etag)
            assertTrue(result.acknowledged)
            assertEquals(finalTag, result.acknowledgedVersion?.etag)
            val requests = List(20) { requireNotNull(tls.server.takeRequest(2, TimeUnit.SECONDS)) }
            assertEquals(1, requests.count { it.method == "PUT" })
            assertEquals(1, requests.count { it.method == "MKCOL" })
            val moves = requests.filter { it.method == "MOVE" }
            assertEquals(listOf(upload.chunk(1).href.resolve(".file").rawPath, upload.stage.rawPath), moves.map { it.path })
            assertEquals(stageTag, moves.last().getHeader("If-Match"))
            assertEquals("F", moves.last().getHeader("Overwrite"))
            assertEquals(upload.stage.resolve("video.mp4").toASCIIString(), moves.last().getHeader("Destination"))
        }
    }

    @Test fun nextcloudReplacementsAdvanceTheAcknowledgedVersionAndDoNotReuseTheFirstIdentity() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val publication = File(directory, "publication").apply { check(mkdir()) }
            val parts = File(directory, "parts").apply { check(mkdir()) }
            val client = DavClient(tls.uri("/account").toASCIIString(), "person", "fixture", DavAccountType.NEXTCLOUD, tls.transport())
            fun publish(data: ByteArray, allow: Boolean, factory: (UUID) -> DavClient.NextcloudOriginalUpload): DavUploadJournal.Publication {
                val original = DavGenericUploadStage.Original.capture({}) { read -> data.inputStream().use(read) }
                return DavUploadJournal(publication, { key }).publishNextcloud(scope, original, DavCancellation(), {}, {},
                    DavNextcloudChunkJournal(parts, { key }), allowReplacement = allow, upload = factory)
            }

            val localEdit = bytes.copyOf().apply { this[lastIndex] = (last().toInt() xor 1).toByte() }
            val variants = listOf(bytes, localEdit, bytes)
            val finalTags = listOf("\"version-a\"", "\"version-b\"", "\"version-a-new\"")
            val ids = mutableListOf<UUID>()
            for ((index, data) in variants.withIndex()) {
                lateinit var id: UUID
                assertThrows(IOException::class.java) {
                    publish(data, allow = true) { pendingId ->
                        id = pendingId
                        throw IOException("Stopped just before remote preflight")
                    }
                }
                ids.add(id)
                val upload = client.nextcloudOriginalUpload(listOf("Videos"), id, data.size.toLong()) {}
                if (index == 0) {
                    tls.server.enqueue(MockResponse().setResponseCode(404))
                } else {
                    val before = tls.server.requestCount
                    assertEquals("dav_original_move_uncertain", assertThrows(DavException::class.java) {
                        publish(data, allow = false) { fail("Default upload cannot touch a replacement"); upload }
                    }.code)
                    assertEquals(before, tls.server.requestCount)
                    tls.offerStage(finalTags[index - 1], variants[index - 1])
                }
                tls.offerAssembly(upload, MockResponse().setResponseCode(201))
                val stageTag = "\"stage-$index\""
                tls.offerStage(stageTag, data)
                if (index == 0) tls.server.enqueue(MockResponse().setResponseCode(404))
                tls.offerStage(stageTag, data)
                if (index != 0) tls.offerStage(finalTags[index - 1], variants[index - 1])
                tls.server.enqueue(MockResponse().setResponseCode(if (index == 0) 201 else 204).setHeader("ETag", finalTags[index]))
                tls.server.enqueue(MockResponse().setResponseCode(404))
                tls.offerStage(finalTags[index], data)

                val receipt = publish(data, allow = true) { currentId -> assertEquals(id, currentId); upload }
                assertEquals(id, receipt.uploadId)
                assertEquals(finalTags[index], receipt.acknowledgedVersion?.etag)
            }
            assertEquals(3, ids.toSet().size)
            val requests = List(tls.server.requestCount) { requireNotNull(tls.server.takeRequest(2, TimeUnit.SECONDS)) }
            assertEquals(3, requests.count { it.method == "PUT" })
            assertEquals(3, requests.count { it.method == "MOVE" && it.path!!.endsWith("/.file") })
            val publications = requests.filter { it.method == "MOVE" && it.path!!.endsWith(".stage") }
            assertEquals(listOf("F", "T", "T"), publications.map { it.getHeader("Overwrite") })
            assertTrue(publications[1].getHeader("If")!!.endsWith("([${finalTags[0]}])"))
            assertTrue(publications[2].getHeader("If")!!.endsWith("([${finalTags[1]}])"))
        }
    }

    private fun DAVTest.TlsFixture.offerStage(etag: String, data: ByteArray = bytes) {
        server.enqueue(MockResponse().setHeader("Content-Length", data.size).setHeader("ETag", etag))
        server.enqueue(MockResponse().setHeader("ETag", etag).setBody(okio.Buffer().write(data)))
    }
}
