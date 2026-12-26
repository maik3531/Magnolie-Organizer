package io.gitlab.maik3531.magnolietabletbeta

import android.database.Cursor
import android.provider.DocumentsContract.Document
import java.lang.reflect.Proxy
import org.junit.Assert.*
import org.junit.Test

/** Execute the real Android column mapper against Cursor's public interface.
 * Bundle/IPC completeness belongs to native adapter tests and is not simulated
 * here. No Android classes are replaced and no stub constructor is invoked. */
class AndroidDavSafRowsTest {
    private fun values(): LinkedHashMap<String, Any?> = linkedMapOf(
        // Deliberately different from the requested projection order.
        Document.COLUMN_FLAGS to 0L,
        Document.COLUMN_MIME_TYPE to "image/jpeg",
        Document.COLUMN_DOCUMENT_ID to "opaque:child/01",
        Document.COLUMN_DISPLAY_NAME to "photo.jpg",
    )

    private class Columns(private val values: LinkedHashMap<String, Any?>, private val hasRow: Boolean = true) {
        var nextCalls = 0
        var integerReads = 0
        private val names = values.keys.toList()
        val cursor = Proxy.newProxyInstance(Cursor::class.java.classLoader, arrayOf(Cursor::class.java)) { _, method, args ->
            fun value(): Any? = values.getValue(names[(args!![0] as Int)])
            when (method.name) {
                "getColumnIndexOrThrow" -> names.indexOf(args!![0] as String).also {
                    if (it < 0) throw IllegalArgumentException("Missing required column")
                }
                "moveToNext" -> ++nextCalls == 1 && hasRow
                "getType" -> when (value()) {
                    null -> Cursor.FIELD_TYPE_NULL
                    is String -> Cursor.FIELD_TYPE_STRING
                    is Float, is Double -> Cursor.FIELD_TYPE_FLOAT
                    is Number -> Cursor.FIELD_TYPE_INTEGER
                    is ByteArray -> Cursor.FIELD_TYPE_BLOB
                    else -> error("Unsupported fixture value")
                }
                "getString" -> value() as String
                "getLong" -> { integerReads++; (value() as Number).toLong() }
                "getInt" -> error("getInt could silently coerce absent provider flags to zero")
                else -> error("Unexpected cursor method: ${method.name}")
            }
        } as Cursor

        fun mappedRows(): DavSafRows = object : DavSafRows by AndroidDavSafRows(cursor) {
            override fun requireComplete() = Unit // This suite tests projection and field types only.
        }
    }

    @Test fun nullTextFloatAndBlobFlagsCannotBecomeZeroFlags() {
        for (invalid in listOf(null, "0", 0.0, byteArrayOf(0))) {
            val columns = Columns(values().apply { put(Document.COLUMN_FLAGS, invalid) })
            assertEquals("dav_original_target_unavailable", assertThrows(DavAccountException::class.java) {
                readDavSafRows(columns.mappedRows(), "parent", {})
            }.code)
            assertEquals(0, columns.integerReads)
        }
        val valid = Columns(values())
        assertEquals(0, readDavSafRows(valid.mappedRows(), "parent", {}).single().flags)
        assertEquals(1, valid.integerReads)
    }

    @Test fun allRequiredColumnsAreResolvedEvenForAnEmptyCursor() {
        for (missing in AndroidDavSafRows.columns) {
            val columns = Columns(values().apply { remove(missing) }, hasRow = false)
            assertThrows(IllegalArgumentException::class.java) { columns.mappedRows() }
            assertEquals(0, columns.nextCalls)
        }
        assertTrue(readDavSafRows(Columns(values(), hasRow = false).mappedRows(), "parent", {}).isEmpty())
    }

    @Test fun identityColumnsAreTypedAndMappedByNameBeforeFiltering() {
        val valid = readDavSafRows(Columns(values()).mappedRows(), "parent", {}).single()
        assertEquals(DavOriginalDocumentEntry("opaque:child/01", "photo.jpg", "image/jpeg", 0), valid)
        for (column in listOf(Document.COLUMN_DOCUMENT_ID, Document.COLUMN_DISPLAY_NAME, Document.COLUMN_MIME_TYPE)) {
            for (invalid in listOf(null, 123L)) {
                val columns = Columns(values().apply { put(column, invalid) })
                assertEquals("dav_original_target_unavailable", assertThrows(DavAccountException::class.java) {
                    readDavSafRows(columns.mappedRows(), "parent", {}, { _, _ -> false })
                }.code)
            }
        }
    }
}
