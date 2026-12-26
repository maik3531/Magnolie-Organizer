package io.gitlab.maik3531.magnolietabletbeta

import java.io.IOException
import java.util.concurrent.CancellationException
import javax.net.ssl.SSLPeerUnverifiedException
import org.junit.Assert.*
import org.junit.Test

class DavUploadJobTest {
    private val tree = "content://fixture.provider/tree/chosen"
    private val photo = DavOriginalsFolderGrant.select(tree, listOf("Photos"), false, TREE_READ)
    private val video = DavOriginalsFolderGrant.select(tree, listOf("Videos"), false, TREE_READ)
    private val download = DavOriginalsFolderGrant.select(tree, listOf("Remote"), false, TREE_READ or TREE_WRITE)

    private fun status(enabled: Boolean, credentials: Boolean?, grants: Map<DavOriginalsDirection, DavOriginalsFolderGrant>) =
        DavAccountStatus(DavAccountConfiguration(DavAccountType.NEXTCLOUD, enabled,
            server = "https://fixture.invalid", user = "person").withOriginals(grants),
            credentials, "revision", "bereit", "none")

    @Test fun onlyCurrentUploadSelectionsWithNativePermissionGetTheirOwnJobs() {
        val grants = mapOf(DavOriginalsDirection.PHOTO_UPLOAD to photo, DavOriginalsDirection.VIDEO_UPLOAD to video,
            DavOriginalsDirection.PHOTO_DOWNLOAD to download)
        val ready = status(true, true, grants)
        assertEquals(photo.id, DavUploadJob.PHOTO.wantedGrant(ready) { lane, grant ->
            lane == DavOriginalsDirection.PHOTO_UPLOAD && grant === photo
        })
        assertEquals(video.id, DavUploadJob.VIDEO.wantedGrant(ready) { _, _ -> true })
        assertNull(DavUploadJob.VIDEO.wantedGrant(ready) { _, _ -> false })

        val photoRevoked = status(true, true, grants - DavOriginalsDirection.PHOTO_UPLOAD)
        assertNull(DavUploadJob.PHOTO.wantedGrant(photoRevoked) { _, _ -> fail("Download cannot authorize upload"); false })
        assertEquals(video.id, DavUploadJob.VIDEO.wantedGrant(photoRevoked) { _, _ -> true })
        assertNull(DavUploadJob.VIDEO.wantedGrant(status(false, true, emptyMap())) { _, _ -> true })
        assertNull(DavUploadJob.VIDEO.wantedGrant(status(true, null, grants)) { _, _ -> true })
    }

    @Test fun persistedJobRequiresAKnownSlotAndAValidGrantId() {
        assertEquals(DavUploadJob.PHOTO, DavUploadJob.forGrant(DavUploadJob.PHOTO.id, photo.id))
        assertEquals(DavUploadJob.VIDEO, DavUploadJob.forGrant(DavUploadJob.VIDEO.id, video.id))
        assertNull(DavUploadJob.forGrant(0, photo.id))
        assertNull(DavUploadJob.forGrant(DavUploadJob.PHOTO.id, null))
        assertNull(DavUploadJob.forGrant(DavUploadJob.PHOTO.id, tree))
    }

    @Test fun retriesTransportFailuresButNotRevocationCredentialsOrCancellation() {
        assertTrue(retryDavUploadJob(IOException("offline")))
        assertTrue(retryDavUploadJob(DavException("transport_error")))
        assertTrue(retryDavUploadJob(DavException("dav_original_move_rejected", 503)))
        assertTrue(retryDavUploadJob(DavException("http_429", 429)))
        assertFalse(retryDavUploadJob(SSLPeerUnverifiedException("fixture")))
        assertFalse(retryDavUploadJob(DavException("dav_original_head_rejected", 401)))
        assertFalse(retryDavUploadJob(DavAccountException("file_tree_permission_missing")))
        assertFalse(retryDavUploadJob(DavAccountException("conflict")))
        assertFalse(retryDavUploadJob(CancellationException()))
    }
}
