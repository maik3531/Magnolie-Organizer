package io.gitlab.maik3531.magnolietabletbeta

import android.provider.DocumentsContract.Document
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertThrows
import org.junit.Assert.assertTrue
import org.junit.Test

class DavUploadCandidatesTest {
    @Test fun eitherTheOriginalDocumentOrItsOccupiedNamePreventsDeletion() {
        val id = "document-A"
        val name = "image.jpg"
        assertTrue(matchesDavUploadEntry(id, "renamed.jpg", id, name))
        assertTrue(matchesDavUploadEntry("other-document", "IMAGE.JPG", id, name))
        assertFalse(matchesDavUploadEntry("other-document", "unrelated.jpg", id, name))
    }

    @Test fun onlyUniqueDirectReadableCandidatesOfTheSelectedTypeAreOffered() {
        fun entry(id: Int, name: String, mime: String = "image/jpeg", flags: Int = 0) =
            DavOriginalDocumentEntry(id.toString(), name, mime, flags)
        val entries = listOf(
            entry(1, "z.jpg"), entry(2, "A.JPEG"), entry(3, "movie.mp4", "video/mp4"),
            entry(4, "Duplicate.jpg"), entry(5, "duplicate.JPG", Document.MIME_TYPE_DIR),
            entry(6, "partial.jpg", flags = Document.FLAG_PARTIAL), entry(7, "virtual.jpg", flags = Document.FLAG_VIRTUAL_DOCUMENT),
            entry(8, "Folder.jpg", Document.MIME_TYPE_DIR), entry(9, ".magnolie-upload.jpg"),
            entry(10, "subdirectory/escape.jpg"), entry(11, "I.jpg"), entry(12, "ı.jpg"),
        )
        assertEquals(listOf(entries[1], entries[0]), davUploadCandidates(entries, DavOriginalsDirection.PHOTO_UPLOAD))
        assertEquals(listOf(entries[2]), davUploadCandidates(entries, DavOriginalsDirection.VIDEO_UPLOAD))
        assertEquals("invalid_originals_grant", assertThrows(DavAccountException::class.java) {
            davUploadCandidates(entries, DavOriginalsDirection.PHOTO_DOWNLOAD)
        }.code)
    }
}
