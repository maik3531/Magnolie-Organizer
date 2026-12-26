package io.gitlab.maik3531.magnolietabletbeta

import java.util.concurrent.CancellationException
import org.junit.Assert.*
import org.junit.Test

/** Tests the production whole-cursor validation through a controlled local cursor. */
class DavSafRowsTest {
    private val first = DavSafRow("opaque:first", "photo.jpg", "image/jpeg", 0)
    private val other = DavSafRow("opaque:other/02", "unrelated.bin", "application/octet-stream", 0)

    private class Rows(private val values: List<DavSafRow>) : DavSafRows {
        var position = -1
        var completenessChecks = 0
        var onComplete: (Int) -> Unit = {}
        var onNext: (Int) -> Unit = {}
        var onRow: (Int) -> Unit = {}

        override fun requireComplete() { onComplete(++completenessChecks) }
        override fun next(): Boolean {
            onNext(++position)
            return position < values.size
        }
        override fun row(): DavSafRow {
            onRow(position)
            return values[position]
        }
    }

    private fun unavailable(work: () -> Unit) {
        assertEquals("dav_original_target_unavailable", assertThrows(DavAccountException::class.java, work).code)
    }

    @Test fun filteringStillConsumesAndValidatesTheWholeCursor() {
        val rows = Rows(listOf(first, other))
        val result = readDavSafRows(rows, "parent", {}, { _, name -> name == "photo.jpg" })
        assertEquals(listOf(DavOriginalDocumentEntry(first.id!!, first.name!!, first.mime!!, 0)), result)
        assertEquals(2, rows.position)
        assertEquals(2, rows.completenessChecks)
    }

    @Test fun nullCursorIsUnavailableRatherThanEmpty() {
        unavailable { readDavSafRows(null, "parent", {}) }
    }

    @Test fun malformedFieldsInvalidateEvenAnUnselectedRow() {
        val malformed = listOf(
            other.copy(id = null), other.copy(id = ""),
            other.copy(name = null), other.copy(name = ""),
            other.copy(mime = null), other.copy(mime = ""),
            other.copy(flags = null), other.copy(flags = -1),
            other.copy(flags = Int.MAX_VALUE.toLong() + 1),
        )
        for (bad in malformed) {
            for (values in listOf(listOf(first, bad), listOf(bad, first))) {
                unavailable {
                    readDavSafRows(Rows(values), "parent", {}, { _, name -> name == "photo.jpg" })
                }
            }
        }
    }

    @Test fun duplicateIdsAndTheParentDocumentCannotBeChildren() {
        for (values in listOf(listOf(first, other.copy(id = first.id)), listOf(first.copy(id = "parent")))) {
            unavailable { readDavSafRows(Rows(values), "parent", {}) }
        }
    }

    @Test fun rowLimitIncludesAllFilteredOutNames() {
        val valid = listOf(first, other)
        assertTrue(readDavSafRows(Rows(valid), "parent", {}, { _, _ -> false }, limit = 2).isEmpty())
        unavailable {
            readDavSafRows(Rows(valid + first.copy(id = "third")), "parent", {}, { _, _ -> false }, limit = 2)
        }
    }

    @Test fun initialAndLateIncompleteResultsNeverProduceAnObservation() {
        for (values in listOf(emptyList(), listOf(first, other))) {
            for (failureAt in listOf(1, 2)) {
                val rows = Rows(values).apply {
                    onComplete = { count ->
                        if (count == failureAt) throw DavAccountException("dav_original_target_unavailable")
                    }
                }
                unavailable { readDavSafRows(rows, "parent", {}) }
                assertEquals(failureAt, rows.completenessChecks)
            }
        }
    }

    @Test fun iterationAndRowFailuresDoNotReturnAPartialResult() {
        for (failDuringNext in listOf(false, true)) {
            val rows = Rows(listOf(first, other)).apply {
                val failAtSecond: (Int) -> Unit = { index ->
                    if (index == 1) throw IllegalStateException("controlled cursor failure")
                }
                if (failDuringNext) onNext = failAtSecond else onRow = failAtSecond
            }
            assertThrows(IllegalStateException::class.java) { readDavSafRows(rows, "parent", {}) }
            assertEquals(1, rows.completenessChecks)
        }
    }

    @Test fun cancellationAtEndOfIterationStillPreventsAnAbsenceResult() {
        val cancellation = DavCancellation()
        val rows = Rows(listOf(first)).apply { onNext = { if (it == 1) cancellation.cancel() } }
        assertThrows(CancellationException::class.java) {
            readDavSafRows(rows, "parent", cancellation::check, { _, _ -> false })
        }
        val neverStarted = Rows(emptyList())
        assertThrows(CancellationException::class.java) {
            readDavSafRows(neverStarted, "parent", cancellation::check)
        }
        assertEquals(-1, neverStarted.position)
    }
}
