package io.gitlab.maik3531.magnolietabletbeta

import android.database.Cursor
import android.provider.DocumentsContract

/** Use the same strict projection for the directory, its children and a single
 * document. Missing columns also invalidate an otherwise empty cursor. */
internal class AndroidDavSafRows(private val cursor: Cursor) : DavSafRows {
    private val indices = columns.map(cursor::getColumnIndexOrThrow)

    override fun requireComplete() {
        val extras = cursor.extras
        // INFO may mean that some documents are unavailable. Do not infer
        // completeness by interpreting the provider's localized message.
        @Suppress("DEPRECATION")
        val loading = if (extras.containsKey(DocumentsContract.EXTRA_LOADING))
            extras.get(DocumentsContract.EXTRA_LOADING) else false
        if (loading != false || extras.containsKey(DocumentsContract.EXTRA_ERROR) ||
            extras.containsKey(DocumentsContract.EXTRA_INFO))
            throw DavAccountException("dav_original_target_unavailable")
    }

    override fun next(): Boolean = cursor.moveToNext()

    override fun row(): DavSafRow {
        fun text(index: Int): String? = if (cursor.getType(index) == Cursor.FIELD_TYPE_STRING) cursor.getString(index) else null
        val flags = indices[3]
        return DavSafRow(text(indices[0]), text(indices[1]), text(indices[2]),
            if (cursor.getType(flags) == Cursor.FIELD_TYPE_INTEGER) cursor.getLong(flags) else null)
    }

    companion object {
        val columns get() = arrayOf(DocumentsContract.Document.COLUMN_DOCUMENT_ID,
            DocumentsContract.Document.COLUMN_DISPLAY_NAME, DocumentsContract.Document.COLUMN_MIME_TYPE,
            DocumentsContract.Document.COLUMN_FLAGS)
    }
}
