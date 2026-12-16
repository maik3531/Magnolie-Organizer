package io.gitlab.maik3531.magnolietabletbeta

import android.provider.DocumentsContract.Document
import java.io.ByteArrayInputStream
import java.io.IOException
import java.io.InputStream
import java.security.MessageDigest
import java.util.concurrent.CancellationException
import org.junit.Assert.*
import org.junit.Test

/** Local read-only ports exercise the production decision logic, not Android IPC. */
class DavSafTargetCheckTest {
    private val name = "photo.jpg"
    private val original = ByteArray(170_381) { (it * 31).toByte() }
    private val entry = DavOriginalDocumentEntry("opaque:document/01", name, "image/jpeg", 0)
    private val receipt = DavOriginalDownloadStage.Verified("1".repeat(64), original.size.toLong(),
        MessageDigest.getInstance("SHA-256").digest(original).joinToString("") { "%02x".format(it.toInt() and 255) })

    private inner class Access : DavSafTargetAccess {
        var listed = listOf(entry)
        var metadata: DavOriginalDocumentEntry? = entry
        var bytes = original
        var childrenCalls = 0
        var documentCalls = 0
        var readCalls = 0
        var bytesRead = 0
        var reachedEof = false
        var streamClosed = false
        var onChildren: (Int) -> Unit = {}
        var onDocument: (Int) -> Unit = {}
        var onBytes: () -> Unit = {}
        var afterRead: () -> Unit = {}
        var readFailure = false
        var closeFailure = false
        val events = mutableListOf<String>()
        val requestedIds = mutableListOf<String>()

        override fun children(): List<DavOriginalDocumentEntry> {
            events.add("children")
            onChildren(++childrenCalls)
            return listed.toList()
        }

        override fun document(id: String): DavOriginalDocumentEntry? {
            events.add("document")
            requestedIds.add(id)
            onDocument(++documentCalls)
            return metadata
        }

        override fun read(id: String, consume: (InputStream) -> Boolean): Boolean {
            events.add("read")
            requestedIds.add(id)
            readCalls++
            val stream = object : ByteArrayInputStream(bytes) {
                override fun read(destination: ByteArray, offset: Int, length: Int): Int {
                    if (readFailure) throw IOException("controlled read failure")
                    val count = super.read(destination, offset, length)
                    if (count > 0) bytesRead += count
                    onBytes()
                    return count
                }

                override fun read(): Int {
                    val value = super.read()
                    if (value == -1) reachedEof = true else bytesRead++
                    return value
                }

                override fun close() {
                    streamClosed = true
                    super.close()
                    if (closeFailure) throw IOException("controlled close failure")
                }
            }
            return stream.use { input -> consume(input).also { afterRead() } }
        }
    }

    private fun inspect(access: Access, current: () -> Unit = {}, sameTree: () -> Unit = {}) =
        inspectDavSafTarget(name, receipt, access, current, sameTree)

    private fun unavailable(work: () -> Unit) {
        assertEquals("dav_original_target_unavailable", assertThrows(DavAccountException::class.java, work).code)
    }

    @Test fun twoEmptyObservationsNeverGrantPublication() {
        val access = Access().apply { listed = emptyList() }
        val state = inspect(access)
        assertEquals(DavDownloadTargetState.ABSENT, state)
        assertEquals(DavSafPublicationBlock.NO_REPLACE_UNPROVEN, state.publicationBlock)
        assertEquals(listOf("children", "children"), access.events)
        assertEquals(0, access.readCalls)
    }

    @Test fun anExactDocumentIsIndependentlyReadAndRecheckedWithoutOwnership() {
        val access = Access()
        val state = inspect(access)
        assertEquals(DavDownloadTargetState.MATCHED, state)
        assertEquals(DavSafPublicationBlock.EXISTING_READ_ONLY, state.publicationBlock)
        assertEquals(2, access.childrenCalls)
        assertEquals(2, access.documentCalls)
        assertEquals(1, access.readCalls)
        assertEquals(original.size, access.bytesRead)
        assertTrue(access.reachedEof)
        assertTrue(access.streamClosed)
        // The returned opaque ID, including its slash, is used unchanged.
        assertEquals(listOf(entry.id, entry.id, entry.id), access.requestedIds)
    }

    @Test fun ordinaryWriteCreateAndRenameFlagsCannotAuthorizePublication() {
        val capabilities = listOf(0, Document.FLAG_SUPPORTS_WRITE, Document.FLAG_SUPPORTS_RENAME,
            Document.FLAG_DIR_SUPPORTS_CREATE,
            Document.FLAG_SUPPORTS_WRITE or Document.FLAG_SUPPORTS_RENAME or Document.FLAG_DIR_SUPPORTS_CREATE)
        for (flags in capabilities) {
            val access = Access().apply {
                listed = listOf(entry.copy(flags = flags))
                metadata = listed.single()
            }
            val state = inspect(access)
            assertEquals(DavDownloadTargetState.MATCHED, state)
            assertEquals(DavSafPublicationBlock.EXISTING_READ_ONLY, state.publicationBlock)
        }
    }

    @Test fun ambiguousCaseOnlyAndIndirectTargetsAreHeldWithoutReadingBytes() {
        val alternatives = listOf(
            listOf(entry.copy(name = "PHOTO.JPG")),
            listOf(entry, entry.copy(id = "other")),
            listOf(entry, entry.copy(id = "other", name = "PHOTO.JPG")),
            listOf(entry.copy(mime = Document.MIME_TYPE_DIR)),
            listOf(entry.copy(flags = Document.FLAG_PARTIAL)),
            listOf(entry.copy(flags = Document.FLAG_VIRTUAL_DOCUMENT)),
        )
        for (rows in alternatives) {
            val access = Access().apply { listed = rows }
            val state = inspect(access)
            assertEquals(rows.toString(), DavDownloadTargetState.CONFLICT, state)
            assertEquals(DavSafPublicationBlock.TARGET_CONFLICT, state.publicationBlock)
            assertEquals(0, access.documentCalls)
            assertEquals(0, access.readCalls)
        }
    }

    @Test fun directMetadataMustAgreeBeforeTheDocumentIsOpened() {
        val alternatives = listOf(null, entry.copy(id = "different"), entry.copy(name = "renamed.jpg"),
            entry.copy(mime = "application/octet-stream"), entry.copy(flags = Document.FLAG_PARTIAL))
        for (observed in alternatives) {
            val access = Access().apply { metadata = observed }
            assertEquals(DavDownloadTargetState.CONFLICT, inspect(access))
            assertEquals(0, access.readCalls)
        }
    }

    @Test fun changedMetadataAfterReadbackCannotBeReportedAsAMatch() {
        val alternatives = listOf(null, entry.copy(id = "replacement"), entry.copy(name = "renamed.jpg"),
            entry.copy(mime = Document.MIME_TYPE_DIR), entry.copy(flags = Document.FLAG_PARTIAL))
        for (changed in alternatives) {
            val access = Access().apply { afterRead = { metadata = changed } }
            assertEquals(DavDownloadTargetState.CONFLICT, inspect(access))
            assertEquals(original.size, access.bytesRead)
            assertTrue(access.streamClosed)
        }
    }

    @Test fun aChangedNameListingInvalidatesAnOtherwiseExactReadback() {
        val alternatives = listOf(emptyList(), listOf(entry.copy(id = "replacement")),
            listOf(entry, entry.copy(id = "new-case-alias", name = "PHOTO.JPG")))
        for (changed in alternatives) {
            val access = Access().apply { onChildren = { count -> if (count == 2) listed = changed } }
            assertEquals(DavDownloadTargetState.CONFLICT, inspect(access))
            assertEquals(1, access.readCalls)
        }
    }

    @Test fun aNameAppearingDuringTheAbsenceCheckIsHeld() {
        val access = Access().apply {
            listed = emptyList()
            onChildren = { count -> if (count == 2) listed = listOf(entry) }
        }
        assertEquals(DavDownloadTargetState.CONFLICT, inspect(access))
        assertEquals(2, access.childrenCalls)
        assertEquals(0, access.readCalls)
    }

    @Test fun fullLengthAndFullDigestMustMatch() {
        val changed = original.copyOf().apply { this[lastIndex] = (last().toInt() xor 1).toByte() }
        for (actual in listOf(original.copyOf(original.size - 1), original + byteArrayOf(1), changed)) {
            val access = Access().apply { bytes = actual }
            assertEquals(DavDownloadTargetState.CONFLICT, inspect(access))
            assertEquals(1, access.readCalls)
            assertTrue(access.streamClosed)
        }
    }

    @Test fun readAndCloseFailuresDoNotEscapeAsVerifiedMatches() {
        for (failOnClose in listOf(false, true)) {
            val access = Access().apply {
                readFailure = !failOnClose
                closeFailure = failOnClose
            }
            assertThrows(IOException::class.java) { inspect(access) }
            assertTrue(access.streamClosed)
            assertEquals(1, access.documentCalls)
        }
    }

    @Test fun staleAccountRightsOrTreePreventAnyProviderAccess() {
        for (failure in listOf("conflict", "file_tree_permission_missing")) {
            val access = Access()
            assertEquals(failure, assertThrows(DavAccountException::class.java) {
                inspect(access, current = { throw DavAccountException(failure) })
            }.code)
            assertTrue(access.events.isEmpty())
        }
        val access = Access()
        assertEquals("file_tree_permission_missing", assertThrows(DavAccountException::class.java) {
            inspect(access, sameTree = { throw DavAccountException("file_tree_permission_missing") })
        }.code)
        assertTrue(access.events.isEmpty())
    }

    @Test fun nativeTreeChangesAreCheckedAfterEveryProviderOperation() {
        for (operation in listOf("children", "document", "read")) {
            var sameTree = true
            val access = Access().apply {
                when (operation) {
                    "children" -> onChildren = { sameTree = false }
                    "document" -> onDocument = { sameTree = false }
                    "read" -> afterRead = { sameTree = false }
                }
            }
            assertEquals("file_tree_permission_missing", assertThrows(DavAccountException::class.java) {
                inspect(access, sameTree = {
                    if (!sameTree) throw DavAccountException("file_tree_permission_missing")
                })
            }.code)
            assertEquals(operation, access.events.last())
            assertEquals(if (operation == "read") 1 else 0, access.readCalls)
        }
    }

    @Test fun permissionLossDuringStreamingStopsTheReadAndClosesIt() {
        var permission = true
        val access = Access().apply { onBytes = { permission = false } }
        assertEquals("file_tree_permission_missing", assertThrows(DavAccountException::class.java) {
            inspect(access, current = {
                if (!permission) throw DavAccountException("file_tree_permission_missing")
            })
        }.code)
        assertTrue(access.bytesRead in 1 until original.size)
        assertTrue(access.streamClosed)
        assertEquals(1, access.documentCalls)
    }

    @Test fun cancellationDuringStreamingIsNotConvertedToConflictOrAbsence() {
        val cancellation = DavCancellation()
        val access = Access().apply { onBytes = cancellation::cancel }
        assertThrows(CancellationException::class.java) { inspect(access, current = cancellation::check) }
        assertTrue(access.bytesRead in 1 until original.size)
        assertTrue(access.streamClosed)
    }

    @Test fun invalidExpectedBytesAndNonComponentNamesNeverReachTheProvider() {
        val invalidReceipts = listOf(
            DavOriginalDownloadStage.Verified(receipt.stageId, 0, receipt.sha256),
            DavOriginalDownloadStage.Verified(receipt.stageId, -1, receipt.sha256),
            DavOriginalDownloadStage.Verified(receipt.stageId, receipt.size, "not-a-sha"),
        )
        for (invalid in invalidReceipts) {
            val access = Access()
            unavailable { inspectDavSafTarget(name, invalid, access, {}, {}) }
            assertTrue(access.events.isEmpty())
        }
        val access = Access()
        assertThrows(DavException::class.java) { inspectDavSafTarget("folder/photo.jpg", receipt, access, {}, {}) }
        assertTrue(access.events.isEmpty())
    }

    @Test fun providerUnavailabilityNeverBecomesAnEmptyTarget() {
        val access = Access().apply {
            listed = emptyList()
            onChildren = { throw DavAccountException("dav_original_target_unavailable") }
        }
        unavailable { inspect(access) }
        assertEquals(1, access.childrenCalls)
        assertEquals(0, access.readCalls)
    }
}
