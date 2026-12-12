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

    private fun DAVTest.TlsFixture.readback(value: String, tag: String = etag) {
        server.enqueue(MockResponse().setHeader("Content-Length", value.toByteArray().size).setHeader("ETag", tag))
        server.enqueue(MockResponse().setHeader("ETag", tag).setBody(value))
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

    @Test fun publishedReceiptNeedsAnActualMoveReplyAndTheSameReadBackVersion() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val remote = tls.factory()
            val finalTag = "\"published\""
            fun publish() = DavUploadJournal(directory, { key }).publishNew(scope, original(), DavCancellation(), {}, remote)
            tls.queueFirstMove(MockResponse().setResponseCode(201))
            tls.server.enqueue(MockResponse().setResponseCode(404))
            tls.readback(bytes, finalTag)
            val acknowledged = publish()
            assertTrue(acknowledged.acknowledged)
            assertEquals(finalTag, acknowledged.etag)
            assertNull(acknowledged.acknowledgedVersion)

            tls.server.enqueue(MockResponse().setResponseCode(404))
            tls.readback(bytes, finalTag)
            assertEquals(acknowledged.uploadId, publish().also {
                assertTrue(it.acknowledged)
                assertNull(it.acknowledgedVersion)
            }.uploadId)

            tls.server.enqueue(MockResponse().setResponseCode(404))
            tls.readback(bytes, "\"same-bytes-new-version\"")
            assertFalse(publish().acknowledged)
            val methods = List(17) { tls.take().method }
            assertEquals(1, methods.count { it == "PUT" })
            assertEquals(1, methods.count { it == "MOVE" })
            assertEquals(listOf("HEAD", "HEAD", "GET", "HEAD", "HEAD", "GET"), methods.takeLast(6))
        }
    }

    @Test fun lostMoveReplyOnlyReadsTheStageAndFinalWithoutRestoringAcknowledgement() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val remote = tls.factory()
            val finalTag = "\"published\""
            fun publish() = DavUploadJournal(directory, { key }).publishNew(scope, original(), DavCancellation(), {}, remote)
            tls.queueFirstMove(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST))
            assertThrows(IOException::class.java) { publish() }

            tls.server.enqueue(MockResponse().setHeader("Content-Length", bytes.toByteArray().size).setHeader("ETag", etag))
            val pending = assertThrows(DavException::class.java) { publish() }
            assertEquals("dav_original_move_uncertain", pending.code)
            assertEquals(9, tls.server.requestCount)

            tls.server.enqueue(MockResponse().setResponseCode(404))
            tls.readback(bytes, finalTag)
            val matched = publish()
            assertFalse(matched.acknowledged)
            assertEquals(finalTag, matched.etag)
            assertNull(matched.acknowledgedVersion)
            val requests = List(12) { tls.take() }
            assertEquals(1, requests.count { it.method == "PUT" })
            val move = requests.single { it.method == "MOVE" }
            assertEquals("/account/Photos/.magnolie-upload-${matched.uploadId}.part", move.path)
            assertEquals(listOf("HEAD", "HEAD", "HEAD", "GET"), requests.takeLast(4).map { it.method })
        }
    }

    @Test fun weakEtagsKeepTheSameStageAndLateReadbackNeedsAnAckBoundFinalVersion() {
        val finalTag = "\"published\""
        for (ackTag in listOf(finalTag, null)) withJournal { directory ->
            DAVTest.TlsFixture().use { tls ->
                val remote = tls.factory()
                fun publish() = DavUploadJournal(directory, { key }).publishNew(scope, original(), DavCancellation(), {}, remote)
                fun weak(tag: String) = MockResponse().setHeader("Content-Length", bytes.toByteArray().size)
                    .setHeader("ETag", "W/$tag")
                tls.server.enqueue(MockResponse().setResponseCode(404)) // final name before staging
                tls.server.enqueue(MockResponse().setResponseCode(201))
                tls.server.enqueue(weak(etag))
                assertEquals("dav_original_etag_pending", assertThrows(DavException::class.java) { publish() }.code)
                assertEquals(3, tls.server.requestCount)

                tls.readback(bytes)
                tls.server.enqueue(MockResponse().setResponseCode(404))
                tls.readback(bytes)
                val ack = MockResponse().setResponseCode(201)
                ackTag?.let { ack.setHeader("ETag", it) }
                tls.server.enqueue(ack)
                tls.server.enqueue(MockResponse().setResponseCode(404))
                tls.server.enqueue(weak(finalTag))
                assertEquals("dav_original_etag_pending", assertThrows(DavException::class.java) { publish() }.code)
                assertEquals(11, tls.server.requestCount)

                tls.server.enqueue(MockResponse().setResponseCode(404))
                tls.readback(bytes, finalTag)
                val proved = publish()
                assertEquals(ackTag != null, proved.acknowledged)
                assertEquals(ackTag, proved.acknowledgedVersion?.etag)
                val requests = List(14) { tls.take() }
                val put = requests.single { it.method == "PUT" }
                val move = requests.single { it.method == "MOVE" }
                assertEquals(put.path, move.path)
                assertEquals(etag, move.getHeader("If-Match"))
                assertEquals(listOf("HEAD", "HEAD", "GET"), requests.takeLast(3).map { it.method })
            }
        }
    }

    private fun DAVTest.TlsFixture.queueFirstMove(reply: MockResponse) {
        server.enqueue(MockResponse().setResponseCode(404)) // final name before staging
        server.enqueue(MockResponse().setResponseCode(201))
        readback(bytes)
        server.enqueue(MockResponse().setResponseCode(404))
        readback(bytes)
        server.enqueue(reply)
    }

    @Test fun strongMoveAckBindsTheExactBaselineAndANewVersionIrreversiblyRetiresIt() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val remote = tls.factory()
            val original = original()
            val tag = "\"acknowledged\""
            fun publish() = DavUploadJournal(directory, { key }).publishNew(scope, original, DavCancellation(), {}, remote)
            fun offerFinal(visibleTag: String, data: String = bytes) {
                tls.server.enqueue(MockResponse().setResponseCode(404))
                tls.readback(data, visibleTag)
            }
            tls.queueFirstMove(MockResponse().setResponseCode(201).setHeader("ETag", tag))
            offerFinal(tag)
            val published = publish()
            val version = requireNotNull(published.acknowledgedVersion)
            assertSame(scope, version.scope)
            assertEquals(published.uploadId, version.uploadId)
            assertEquals(original.size, version.size)
            assertEquals(original.sha256, version.sha256)
            assertEquals(tag, version.etag)

            offerFinal(tag)
            assertEquals(tag, publish().acknowledgedVersion?.etag)
            offerFinal("\"new-version\"", "x".repeat(bytes.length))
            assertEquals("dav_original_changed", assertThrows(DavException::class.java) { publish() }.code)
            offerFinal(tag)
            val retired = publish()
            assertFalse(retired.acknowledged)
            assertNull(retired.acknowledgedVersion)
            val methods = List(20) { tls.take().method }
            assertEquals(1, methods.count { it == "PUT" })
            assertEquals(1, methods.count { it == "MOVE" })
        }
    }

    @Test fun anImmediateConflictingReadbackAlsoRetiresTheStrongAck() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val remote = tls.factory()
            val tag = "\"acknowledged\""
            fun publish() = DavUploadJournal(directory, { key }).publishNew(scope, original(), DavCancellation(), {}, remote)
            tls.queueFirstMove(MockResponse().setResponseCode(201).setHeader("ETag", tag))
            tls.server.enqueue(MockResponse().setResponseCode(404))
            tls.readback(bytes, "\"other-version\"")
            assertEquals("dav_original_changed", assertThrows(DavException::class.java) { publish() }.code)
            tls.server.enqueue(MockResponse().setResponseCode(404))
            tls.readback(bytes, tag)
            val proof = publish()
            assertFalse(proof.acknowledged)
            assertNull(proof.acknowledgedVersion)
            assertEquals(14, tls.server.requestCount)
        }
    }

    @Test fun preexistingBytesAreMatchedOnlyAndDoNotResurrectAfterDeletion() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val remote = tls.factory()
            fun publish(value: String = bytes) =
                DavUploadJournal(directory, { key }).publishNew(scope, original(value), DavCancellation(), {}, remote)
            tls.readback(bytes, "\"foreign-version\"")
            val matched = publish()
            assertFalse(matched.acknowledged)
            assertEquals("\"foreign-version\"", matched.etag)
            tls.server.enqueue(MockResponse().setResponseCode(404))
            assertEquals(404, assertThrows(DavException::class.java) { publish() }.status)
            tls.server.enqueue(MockResponse().setResponseCode(404))
            assertEquals(404, assertThrows(DavException::class.java) { publish("edited local original") }.status)
            val requests = List(4) { tls.take() }
            assertEquals(listOf("HEAD", "GET", "HEAD", "HEAD"), requests.map { it.method })
            assertTrue(requests.all { it.path == "/account/Photos/image.jpg" })
            assertEquals("\"foreign-version\"", requests[1].getHeader("If-Match"))
        }
    }

    @Test fun differentSameLengthBytesAndRacedNameAreHeldWithoutReplacingAnything() {
        for (raced in listOf(false, true)) withJournal { directory ->
            DAVTest.TlsFixture().use { tls ->
                val remote = tls.factory()
                fun publish() = DavUploadJournal(directory, { key }).publishNew(scope, original(), DavCancellation(), {}, remote)
                if (raced) {
                    tls.server.enqueue(MockResponse().setResponseCode(404))
                    tls.server.enqueue(MockResponse().setResponseCode(201))
                    tls.readback(bytes)
                    tls.server.enqueue(MockResponse().setHeader("Content-Length", bytes.length).setHeader("ETag", "\"foreign\""))
                } else {
                    tls.readback("x".repeat(bytes.length), "\"foreign\"")
                }
                val conflict = assertThrows(DavException::class.java) { publish() }
                assertEquals(if (raced) "dav_original_target_exists" else "dav_original_changed", conflict.code)
                tls.server.enqueue(MockResponse().setResponseCode(404))
                assertEquals(404, assertThrows(DavException::class.java) { publish() }.status)
                val expected = if (raced) listOf("HEAD", "PUT", "HEAD", "GET", "HEAD", "HEAD") else listOf("HEAD", "GET", "HEAD")
                val requests = List(expected.size) { tls.take() }
                assertEquals(expected, requests.map { it.method })
                assertEquals("/account/Photos/image.jpg", requests.last().path)
            }
        }
    }

    @Test fun anUncertainReplacementKeepsItsOwnIdentityAndReopensWithoutAnotherMove() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val remote = tls.factory()
            val changed = "other original"
            val priorTag = "\"prior\""
            val finalTag = "\"updated\""
            fun publish(value: String) = DavUploadJournal(directory, { key }).publishWithUpdates(scope, original(value),
                DavCancellation(), {}, {}, remote)
            tls.queueFirstMove(MockResponse().setResponseCode(201).setHeader("ETag", priorTag))
            tls.server.enqueue(MockResponse().setResponseCode(404))
            tls.readback(bytes, priorTag)
            val first = publish(bytes)
            assertNotNull(first.acknowledgedVersion)

            tls.queueReplacement(changed, priorTag)
            tls.server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST))
            assertThrows(IOException::class.java) { publish(changed) }
            val afterMove = tls.server.requestCount
            assertEquals("dav_original_move_uncertain", assertThrows(DavException::class.java) { publish("local again") }.code)
            assertEquals(afterMove, tls.server.requestCount)

            tls.server.enqueue(MockResponse().setResponseCode(404))
            tls.readback(changed, finalTag)
            val recovered = publish(changed)
            assertFalse(recovered.acknowledged)
            assertNull(recovered.acknowledgedVersion)
            assertNotEquals(first.uploadId, recovered.uploadId)
            val requests = List(afterMove + 3) { tls.take() }
            val updates = requests.filter { it.method == "MOVE" }
            assertEquals(listOf("F", "T"), updates.map { it.getHeader("Overwrite") })
            assertTrue(updates.last().path!!.contains(recovered.uploadId.toString()))
            assertTrue(updates.last().getHeader("If")!!.contains("([$priorTag])"))
            assertEquals(listOf("HEAD", "HEAD", "GET"), requests.takeLast(3).map { it.method })
        }
    }

    @Test fun a412ReplacementRemainsHeldEvenIfItsOldContentReturns() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val remote = tls.factory()
            val priorTag = "\"prior\""
            val changed = "other original"
            fun publish(value: String) = DavUploadJournal(directory, { key }).publishWithUpdates(scope, original(value),
                DavCancellation(), {}, {}, remote)
            tls.queueFirstMove(MockResponse().setResponseCode(201).setHeader("ETag", priorTag))
            tls.server.enqueue(MockResponse().setResponseCode(404))
            tls.readback(bytes, priorTag)
            assertNotNull(publish(bytes).acknowledgedVersion)

            tls.queueReplacement(changed, priorTag)
            tls.server.enqueue(MockResponse().setResponseCode(412))
            assertEquals(412, assertThrows(DavException::class.java) { publish(changed) }.status)
            val afterConflict = tls.server.requestCount
            tls.readback(bytes, priorTag)
            assertEquals("dav_original_changed", assertThrows(DavException::class.java) { publish(changed) }.code)
            val requests = List(afterConflict + 2) { tls.take() }
            assertEquals(2, requests.count { it.method == "MOVE" })
            assertEquals(listOf("HEAD", "GET"), requests.takeLast(2).map { it.method })
        }
    }

    @Test fun aNativeSourceEditAfterStagingDoesNotOpenTheReplacementMove() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val remote = tls.factory()
            val reader = DavUploadJournal(directory, { key })
            val priorTag = "\"prior\""
            val changed = "other original"
            tls.queueFirstMove(MockResponse().setResponseCode(201).setHeader("ETag", priorTag))
            tls.server.enqueue(MockResponse().setResponseCode(404))
            tls.readback(bytes, priorTag)
            assertNotNull(reader.publishWithUpdates(scope, original(), DavCancellation(), {}, {}, remote).acknowledgedVersion)

            var value = changed
            val source = DavGenericUploadStage.Original.capture({}) { read -> value.byteInputStream().use(read) }
            tls.queueReplacement(changed, priorTag)
            var writeChecks = 0
            val error = assertThrows(DavAccountException::class.java) {
                reader.publishWithUpdates(scope, source, DavCancellation(), {},
                    { if (++writeChecks == 2) value = "later original" }, remote)
            }
            assertEquals("dav_original_source_changed", error.code)
            val requests = List(20) { tls.take() }
            assertEquals(20, tls.server.requestCount)
            assertEquals(listOf("F"), requests.filter { it.method == "MOVE" }.map { it.getHeader("Overwrite") })
        }
    }

    private fun DAVTest.TlsFixture.queueReplacement(changed: String, priorTag: String) {
        readback(bytes, priorTag)
        server.enqueue(MockResponse().setResponseCode(201))
        readback(changed)
        readback(changed)
        readback(bytes, priorTag)
    }

    @Test fun anAcknowledgedDeleteReopensAfterAFailedHeadAndNeverErasesAReturnedName() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val remote = tls.factory()
            val grant = deletableScope()
            val published = "\"published\""
            val candidate = tls.offerOwnedOriginal(directory, grant, remote, published)
            fun delete() = DavUploadJournal(directory, { key }).deletePublished(candidate, DavCancellation(), {}, {}, remote)
            tls.readback(bytes, published)
            tls.server.enqueue(MockResponse().setResponseCode(204))
            tls.server.enqueue(MockResponse().setResponseCode(503))
            assertEquals(503, assertThrows(DavException::class.java) { delete() }.status)

            tls.server.enqueue(MockResponse().setResponseCode(404))
            assertEquals(DavUploadJournal.Deletion.ACKNOWLEDGED, delete())
            assertTrue(DavUploadJournal(directory, { key })
                .deletionCandidates(grant.grantId, grant.direction, DavCancellation()) {}.isEmpty())
            tls.server.enqueue(MockResponse().setHeader("Content-Length", bytes.length).setHeader("ETag", "\"foreign\""))
            assertEquals("dav_original_delete_uncertain", assertThrows(DavException::class.java) { delete() }.code)
            val requests = List(17) { tls.take() }
            val erase = requests.single { it.method == "DELETE" }
            assertEquals("/account/Photos/image.jpg", erase.path)
            assertEquals(published, erase.getHeader("If-Match"))
            assertEquals(listOf("DELETE", "HEAD", "HEAD", "HEAD"), requests.takeLast(4).map { it.method })
        }
    }

    @Test fun lostDeleteReplyCanOnlyEstablishAbsenceAndDoesNotReleasePendingPublication() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val remote = tls.factory()
            val grant = deletableScope()
            val published = "\"published\""
            val candidate = tls.offerOwnedOriginal(directory, grant, remote, published)
            fun delete() = DavUploadJournal(directory, { key }).deletePublished(candidate, DavCancellation(), {}, {}, remote)
            tls.readback(bytes, published)
            tls.server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST))
            assertThrows(IOException::class.java) { delete() }
            val sent = tls.server.requestCount
            assertEquals("dav_original_delete_uncertain", assertThrows(DavException::class.java) {
                DavUploadJournal(directory, { key }).publishNew(grant, original("returned original"), DavCancellation(), {}, remote)
            }.code)
            assertEquals(sent, tls.server.requestCount)

            tls.server.enqueue(MockResponse().setResponseCode(404))
            assertEquals(DavUploadJournal.Deletion.ABSENT_WITHOUT_ACK, delete())
            val afterAbsence = tls.server.requestCount
            assertEquals("dav_original_delete_uncertain", assertThrows(DavException::class.java) {
                DavUploadJournal(directory, { key }).publishNew(grant, original(), DavCancellation(), {}, remote)
            }.code)
            assertEquals(afterAbsence, tls.server.requestCount)
            tls.server.enqueue(MockResponse().setResponseCode(404))
            assertEquals(DavUploadJournal.Deletion.ABSENT_WITHOUT_ACK, delete())
            val requests = List(sent + 2) { tls.take() }
            assertEquals(1, requests.count { it.method == "DELETE" })
            assertEquals(listOf("DELETE", "HEAD", "HEAD"), requests.takeLast(3).map { it.method })
        }
    }

    @Test fun anObservedForeignVersionPermanentlyBlocksDeletingTheOldPublication() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val remote = tls.factory()
            val grant = deletableScope()
            val published = "\"published\""
            val candidate = tls.offerOwnedOriginal(directory, grant, remote, published)
            fun delete() = DavUploadJournal(directory, { key }).deletePublished(candidate, DavCancellation(), {}, {}, remote)
            tls.server.enqueue(MockResponse().setHeader("Content-Length", bytes.length).setHeader("ETag", "\"foreign\""))
            assertEquals("dav_original_changed", assertThrows(DavException::class.java) { delete() }.code)
            val checked = tls.server.requestCount
            assertEquals("dav_original_not_granted", assertThrows(DavException::class.java) { delete() }.code)
            assertEquals(checked, tls.server.requestCount)
            assertTrue(List(checked) { tls.take() }.none { it.method == "DELETE" })
        }
    }

    private fun deletableScope() =
        DavUploadJournal.Scope(scope.grantId, scope.direction, scope.name, scope.document, applyDeletions = true)

    private fun DAVTest.TlsFixture.offerOwnedOriginal(
        directory: File, grant: DavUploadJournal.Scope, remote: (UUID) -> DavGenericUploadStage, tag: String,
    ): DavUploadJournal.DeletionCandidate {
        queueFirstMove(MockResponse().setResponseCode(201).setHeader("ETag", tag))
        server.enqueue(MockResponse().setResponseCode(404))
        readback(bytes, tag)
        val publication = DavUploadJournal(directory, { key }).publishNew(grant, original(), DavCancellation(), {}, remote)
        assertEquals(tag, publication.acknowledgedVersion?.etag)
        val candidate = DavUploadJournal(directory, { key })
            .deletionCandidates(grant.grantId, grant.direction, DavCancellation()) {}.single()
        assertEquals(publication.uploadId, candidate.uploadId)
        assertEquals(grant.document, candidate.scope.document)
        return candidate
    }

    @Test fun deletionIndexKeepsItsGrantAndRejectsAnOlderCandidateAfterAReplacement() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val remote = tls.factory()
            val grant = deletableScope()
            val priorTag = "\"prior\""
            val old = tls.offerOwnedOriginal(directory, grant, remote, priorTag)
            assertEquals(grant.name, old.scope.name)
            assertTrue(old.scope.applyDeletions)
            val reader = DavUploadJournal(directory, { key })
            assertTrue(reader.deletionCandidates("2".repeat(32), grant.direction, DavCancellation()) {}.isEmpty())
            assertTrue(reader.deletionCandidates(grant.grantId, DavOriginalsDirection.VIDEO_UPLOAD, DavCancellation()) {}.isEmpty())

            val changed = "other original"
            val newTag = "\"new\""
            tls.queueReplacement(changed, priorTag)
            tls.server.enqueue(MockResponse().setResponseCode(204).setHeader("ETag", newTag))
            tls.server.enqueue(MockResponse().setResponseCode(404))
            tls.readback(changed, newTag)
            val replacement = reader.publishWithUpdates(grant, original(changed), DavCancellation(), {}, {}, remote)
            val next = reader.deletionCandidates(grant.grantId, grant.direction, DavCancellation()) {}.single()
            assertEquals(replacement.uploadId, next.uploadId)
            assertNotEquals(old.uploadId, next.uploadId)
            val requests = tls.server.requestCount
            assertEquals("dav_original_not_granted", assertThrows(DavException::class.java) {
                reader.deletePublished(old, DavCancellation(), {}, { fail("The old candidate is stale") }, remote)
            }.code)
            assertEquals(requests, tls.server.requestCount)
        }
    }

    @Test fun indexedByteEqualityDoesNotMakeADeletionCandidate() = withJournal { directory ->
        DAVTest.TlsFixture().use { tls ->
            val grant = deletableScope()
            val reader = DavUploadJournal(directory, { key })
            tls.readback(bytes, "\"external\"")
            val publication = reader.publishNew(grant, original(), DavCancellation(), {}, tls.factory())
            assertFalse(publication.acknowledged)
            assertTrue(reader.deletionCandidates(grant.grantId, grant.direction, DavCancellation()) {}.isEmpty())
            assertEquals(2, tls.server.requestCount)
        }
    }

    @Test fun confirmedDeletionAllowsOnlyAFreshUploadToAnActuallyAbsentName() {
        for (occupied in listOf(false, true)) withJournal { directory ->
            DAVTest.TlsFixture().use { tls ->
                val remote = tls.factory()
                val grant = deletableScope()
                val tag = "\"first\""
                val fresh = "\"reappeared\""
                val old = tls.offerOwnedOriginal(directory, grant, remote, tag)
                tls.readback(bytes, tag)
                tls.server.enqueue(MockResponse().setResponseCode(204))
                tls.server.enqueue(MockResponse().setResponseCode(404))
                val journal = DavUploadJournal(directory, { key })
                assertEquals(DavUploadJournal.Deletion.ACKNOWLEDGED,
                    journal.deletePublished(old, DavCancellation(), {}, {}, remote))

                if (occupied) {
                    tls.readback(bytes, "\"external\"")
                } else {
                    tls.queueFirstMove(MockResponse().setResponseCode(201).setHeader("ETag", fresh))
                    tls.server.enqueue(MockResponse().setResponseCode(404))
                    tls.readback(bytes, fresh)
                }
                val readded = journal.publishNew(grant, original(), DavCancellation(), {}, remote)
                assertNotEquals(old.uploadId, readded.uploadId)
                assertEquals(!occupied, readded.acknowledged)
                assertEquals(if (occupied) null else fresh, readded.acknowledgedVersion?.etag)
                val sent = tls.server.requestCount
                assertEquals("dav_original_not_granted", assertThrows(DavException::class.java) {
                    journal.deletePublished(old, DavCancellation(), {}, {}, remote)
                }.code)
                assertEquals(sent, tls.server.requestCount)
                val observed = List(sent) { tls.take() }
                assertEquals(1, observed.count { it.method == "DELETE" })
                assertEquals(if (occupied) 1 else 2, observed.count { it.method == "PUT" })
                assertEquals(if (occupied) listOf("F") else listOf("F", "F"),
                    observed.filter { it.method == "MOVE" }.map { it.getHeader("Overwrite") })
            }
        }
    }
}
