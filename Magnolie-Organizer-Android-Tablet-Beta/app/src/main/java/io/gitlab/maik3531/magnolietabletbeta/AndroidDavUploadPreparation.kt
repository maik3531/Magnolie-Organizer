package io.gitlab.maik3531.magnolietabletbeta

import android.content.Context
import java.util.UUID

/** Reads the native source in the background. The worker must journal the
 * selected source and upload ID before it can send anything. */
internal object AndroidDavUploadPreparation {
    class Prepared internal constructor(val stage: DavGenericUploadStage, val original: AndroidDavOriginalsDocuments.UploadOriginal)

    fun prepare(context: Context, direction: DavOriginalsDirection, name: String, uploadId: UUID,
                cancellation: DavCancellation): Prepared {
        val resolver = context.contentResolver
        val trees = AndroidDavOriginalsTrees(resolver)
        var selection: DavOriginalsFolderGrant? = null
        val stage = AndroidDavAccounts.service(context).genericOriginalsUpload(direction, name, uploadId, cancellation) { grant ->
            selection = grant
            trees.hasPermission(direction, grant)
        }
        val grant = requireNotNull(selection)
        val folder = trees.directoryWitness(direction, grant, cancellation)
        val original = AndroidDavOriginalsDocuments(resolver).captureUpload(folder, name, cancellation, stage::checkCurrent)
        if (trees.directoryWitness(direction, grant, cancellation) != folder)
            throw DavAccountException("file_tree_permission_missing")
        stage.checkCurrent()
        return Prepared(stage, original)
    }
}
