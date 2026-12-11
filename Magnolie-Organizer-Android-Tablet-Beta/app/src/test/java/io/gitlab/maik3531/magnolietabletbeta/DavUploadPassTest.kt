package io.gitlab.maik3531.magnolietabletbeta

import java.io.IOException
import java.util.UUID
import java.util.concurrent.CancellationException
import org.junit.Assert.assertEquals
import org.junit.Assert.assertSame
import org.junit.Assert.assertThrows
import org.junit.Assert.fail
import org.junit.Test

class DavUploadPassTest {
    @Test fun holdsIndividualFilesAndCountsAcknowledgedAndMatchedSeparately() {
        val files = listOf("occupied", "mutated", "missing_after_move", "weak", "equal", "verified")
        val visited = mutableListOf<String>()
        val result = runDavUploadPass(files, DavCancellation()) { file ->
            visited.add(file)
            when (file) {
                "occupied" -> throw DavException("dav_original_move_rejected", 412)
                "mutated" -> throw DavAccountException("dav_original_source_changed")
                "missing_after_move" -> throw DavException("dav_original_head_rejected", 404)
                "weak" -> throw DavException("dav_original_etag_pending")
                else -> DavUploadJournal.Publication(UUID.randomUUID(), "\"version\"", file == "verified")
            }
        }
        assertEquals(files, visited)
        assertEquals(DavUploadPassResult(acknowledged = 1, matched = 1, held = 4), result)
    }

    @Test fun accountAndNetworkFailuresStopTheSelectionWithoutOpeningAnotherFile() {
        for (error in listOf(
            DavAccountException("file_tree_permission_missing"), DavAccountException("conflict"),
            DavException("dav_original_move_rejected", 503), DavException("dav_original_move_rejected", 401),
            IOException("connection dropped"),
        )) {
            val visited = mutableListOf<Int>()
            val actual = assertThrows(Exception::class.java) {
                runDavUploadPass(listOf(1, 2), DavCancellation()) { file ->
                    visited.add(file)
                    throw error
                }
            }
            assertSame(error, actual)
            assertEquals(listOf(1), visited)
        }
    }

    @Test fun cancelledEvenAfterAnIndividualConflictDoesNotAdvanceThePass() {
        val cancellation = DavCancellation()
        assertThrows(CancellationException::class.java) {
            runDavUploadPass(listOf(1, 2), cancellation) { file ->
                if (file != 1) fail("Opened a second file after cancellation")
                cancellation.cancel()
                throw DavException("dav_original_target_exists", 412)
            }
        }
        assertThrows(CancellationException::class.java) {
            runDavUploadPass(emptyList<Unit>(), cancellation) { error("Opened a file in an empty selection") }
        }
    }
}
