package io.gitlab.maik3531.magnolietabletbeta

import android.database.MatrixCursor
import android.os.Bundle
import android.provider.DocumentsContract
import org.junit.Assert.*
import org.junit.Test

/** Run separately with real Android framework Java classes. The ordinary Gradle
 * SDK-stub unit tests must not instantiate Bundle or MatrixCursor. This is a
 * host adapter probe, not an installed DocumentsProvider/Binder acceptance. */
class AndroidDavSafRowsHostTest {
    private val columns get() = AndroidDavSafRows.columns
    private fun row(id: String = "opaque-child", flags: Any? = 0L): Array<Any?> =
        arrayOf(id, "original.jpg", "image/jpeg", flags)

    private fun cursor(extras: Bundle = Bundle(), row: Boolean = false): MatrixCursor =
        MatrixCursor(columns).apply {
            this.extras = extras
            if (row) addRow(row())
        }

    private fun rejected(source: MatrixCursor) = source.use {
        assertEquals("dav_original_target_unavailable", assertThrows(DavAccountException::class.java) {
            readDavSafRows(AndroidDavSafRows(it), "parent", {})
        }.code)
    }

    @Test fun absentOrFalseLoadingAllowsCompletedEmptyAndNonemptyCursors() {
        cursor().use { assertTrue(readDavSafRows(AndroidDavSafRows(it), "parent", {}).isEmpty()) }
        cursor(Bundle().apply { putBoolean(DocumentsContract.EXTRA_LOADING, false) }, true).use {
            assertEquals("opaque-child", readDavSafRows(AndroidDavSafRows(it), "parent", {}).single().id)
        }
    }

    @Test fun loadingErrorsAndInformationalWarningsNeverMeanAbsent() {
        rejected(cursor(Bundle().apply { putBoolean(DocumentsContract.EXTRA_LOADING, true) }))
        for (message in listOf(null, "")) {
            rejected(cursor(Bundle().apply { putString(DocumentsContract.EXTRA_ERROR, message) }))
            rejected(cursor(Bundle().apply { putString(DocumentsContract.EXTRA_INFO, message) }))
        }
    }

    @Test fun wrongLoadingTypesCannotBeCoercedToFalse() {
        rejected(cursor(Bundle().apply { putString(DocumentsContract.EXTRA_LOADING, "false") }))
        rejected(cursor(Bundle().apply { putString(DocumentsContract.EXTRA_LOADING, null) }))
        rejected(cursor(Bundle().apply { putInt(DocumentsContract.EXTRA_LOADING, 0) }))
        rejected(cursor(Bundle().apply { putByteArray(DocumentsContract.EXTRA_LOADING, byteArrayOf(0)) }))
    }

    @Test fun allWarningsAreCheckedAgainAfterTheLastRow() {
        for (warning in listOf(DocumentsContract.EXTRA_LOADING, DocumentsContract.EXTRA_ERROR, DocumentsContract.EXTRA_INFO)) {
            val state = Bundle()
            val source = object : MatrixCursor(columns) {
                private var reads = 0
                override fun getExtras(): Bundle = state.apply {
                    if (++reads == 2) {
                        if (warning == DocumentsContract.EXTRA_LOADING) putBoolean(warning, true)
                        else putString(warning, "late warning")
                    }
                }
            }
            source.addRow(row())
            rejected(source)
        }
    }

    @Test fun everyRequiredColumnIsCheckedEvenForAnEmptyCursor() {
        for (missing in columns) {
            MatrixCursor(columns.filter { it != missing }.toTypedArray()).use {
                assertThrows(IllegalArgumentException::class.java) {
                    readDavSafRows(AndroidDavSafRows(it), "parent", {})
                }
            }
        }
    }

    @Test fun nativeCursorTypesDoNotCoerceMissingFlags() {
        for (invalid in listOf(null, "0", 0.0, byteArrayOf(0), -1L, Long.MAX_VALUE)) {
            rejected(cursor().apply { addRow(row(flags = invalid)) })
        }
    }

    @Test fun duplicateAndParentDocumentIdsRemainUnavailable() {
        rejected(cursor().apply { addRow(row()); addRow(row()) })
        rejected(cursor().apply { addRow(row(id = "parent")) })
    }

    @Test fun malformedUnrelatedRowsInvalidateAFilteredEmptyResult() {
        for (column in 0..2) {
            for (invalid in listOf(null, 123L, "")) {
                cursor().use {
                    it.addRow(row().also { values -> values[column] = invalid })
                    assertEquals("dav_original_target_unavailable", assertThrows(DavAccountException::class.java) {
                        readDavSafRows(AndroidDavSafRows(it), "parent", {}, { _, _ -> false })
                    }.code)
                }
            }
        }
    }
}
