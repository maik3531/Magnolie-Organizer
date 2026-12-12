package io.gitlab.maik3531.magnolietabletbeta

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.io.File
import java.security.KeyStore
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey

internal data class DavDownloadPassResult(val prepared: Int, val matched: Int, val held: Int)

internal fun runDavDownloadPass(candidates: List<DavAccountService.DownloadCandidate>, requireCurrent: () -> Unit,
                                prepare: (DavAccountService.DownloadCandidate) -> DavDownloadTargetState): DavDownloadPassResult {
    var prepared = 0
    var matched = 0
    var held = 0
    for (candidate in candidates) {
        requireCurrent()
        val target = try {
            prepare(candidate)
        } catch (error: DavAccountException) {
            if (error.code != "dav_original_target_unavailable") throw error
            DavDownloadTargetState.CONFLICT
        } catch (error: DavException) {
            val changed = error.code in setOf("dav_original_changed", "dav_original_size_changed",
                "dav_original_stage_held", "dav_original_stage_busy")
            val rejected = error.code in setOf("dav_original_head_rejected", "dav_original_range_changed") &&
                error.status in setOf(404, 412)
            if (!changed && !rejected) throw error
            DavDownloadTargetState.CONFLICT
        }
        when (target) {
            DavDownloadTargetState.ABSENT -> prepared++
            DavDownloadTargetState.MATCHED -> matched++
            DavDownloadTargetState.CONFLICT -> held++
        }
    }
    requireCurrent()
    return DavDownloadPassResult(prepared, matched, held)
}

/** Bridges a current, selected native direction to private encrypted staging.
 * No provider file is created by this operation. Call on the background worker. */
internal object AndroidDavDownloadPreparation {
    class Prepared internal constructor(val folder: AndroidDavOriginalsTrees.DirectoryWitness,
        val receipt: DavOriginalDownloadStage.Verified, val target: DavDownloadTargetState) {
        val publicationBlock: DavSafPublicationBlock get() = target.publicationBlock
    }

    fun runOnce(context: Context, direction: DavOriginalsDirection, grantId: String,
                cancellation: DavCancellation): DavDownloadPassResult {
        cancellation.check()
        val trees = AndroidDavOriginalsTrees(context.contentResolver)
        val selection = AndroidDavAccounts.service(context).downloadSelection(direction, grantId) { grant ->
            trees.hasPermission(direction, grant)
        }
        val grant = selection.grant
        val folder = trees.directoryWitness(direction, grant, cancellation)
        fun requireCurrent() {
            cancellation.check()
            selection.requireCurrent()
            if (trees.directoryWitness(direction, grant, cancellation) != folder)
                throw DavAccountException("file_tree_permission_missing")
            selection.requireCurrent()
        }
        requireCurrent()
        val candidates = selection.list(cancellation)
        val documents = AndroidDavOriginalsDocuments(context.contentResolver)
        return runDavDownloadPass(candidates, ::requireCurrent) { candidate ->
            prepareOriginal(context, documents, folder, candidate.name, candidate.source, cancellation, ::requireCurrent).target
        }
    }

    fun prepare(context: Context, direction: DavOriginalsDirection, name: String, cancellation: DavCancellation): Prepared {
        val trees = AndroidDavOriginalsTrees(context.contentResolver)
        var selection: DavOriginalsFolderGrant? = null
        val source = AndroidDavAccounts.service(context).originalsDownload(direction, name, cancellation) { grant ->
            selection = grant
            trees.hasPermission(direction, grant)
        }
        val grant = requireNotNull(selection)
        val witness = trees.directoryWitness(direction, grant, cancellation)
        fun requireSameTree() {
            cancellation.check()
            source.checkCurrent()
            if (trees.directoryWitness(direction, grant, cancellation) != witness)
                throw DavAccountException("file_tree_permission_missing")
            source.checkCurrent()
        }
        val prepared = prepareOriginal(context, AndroidDavOriginalsDocuments(context.contentResolver),
            witness, name, source, cancellation, ::requireSameTree)
        requireSameTree()
        return prepared
    }

    private fun prepareOriginal(context: Context, documents: AndroidDavOriginalsDocuments,
                                witness: AndroidDavOriginalsTrees.DirectoryWitness, name: String,
                                source: DavOriginalDownload, cancellation: DavCancellation,
                                requireSameTree: () -> Unit): Prepared {
        requireSameTree()
        val staging = stage(context)
        val receipt = staging.prepare(source, cancellation)
        val targetName = DavOriginalDownloadStage.TargetName(witness.tree.toString(), witness.document.toString(), name)
        val target = staging.inspectTarget(source, receipt, targetName, cancellation) {
            documents.inspect(witness, name, receipt, cancellation, source::checkCurrent, requireSameTree)
        }
        return Prepared(witness, receipt, target)
    }

    private var instance: DavOriginalDownloadStage? = null

    @Synchronized private fun stage(context: Context): DavOriginalDownloadStage {
        instance?.let { return it }
        val files = AndroidOsStorageFileOps
        val root = files.ensurePrivateDirectory(context.noBackupFilesDir)
        val directory = files.ensurePrivateDirectory(File(root, "dav-original-downloads-v1"), create = true)
        val alias = "magnolie-organizer-tablet-dav-downloads-v1"
        val keyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        val key = (keyStore.getKey(alias, null) as? SecretKey) ?: run {
            if (files.children(directory).isNotEmpty()) throw DavException("dav_original_stage_held")
            KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
                init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setKeySize(256).setRandomizedEncryptionRequired(true).build())
            }.generateKey()
        }
        return DavOriginalDownloadStage(directory, { key }, files).also { instance = it }
    }
}
