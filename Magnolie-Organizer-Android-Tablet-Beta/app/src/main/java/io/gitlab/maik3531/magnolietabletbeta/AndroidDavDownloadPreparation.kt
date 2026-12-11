package io.gitlab.maik3531.magnolietabletbeta

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.io.File
import java.security.KeyStore
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey

/** Bridges a current, selected native direction to private encrypted staging.
 * No provider file is created by this operation. Call on the background worker. */
internal object AndroidDavDownloadPreparation {
    class Prepared internal constructor(val folder: AndroidDavOriginalsTrees.DirectoryWitness,
        val receipt: DavOriginalDownloadStage.Verified, val target: DavDownloadTargetState)

    fun prepare(context: Context, direction: DavOriginalsDirection, name: String, cancellation: DavCancellation): Prepared {
        val trees = AndroidDavOriginalsTrees(context.contentResolver)
        var selection: DavOriginalsFolderGrant? = null
        val source = AndroidDavAccounts.service(context).originalsDownload(direction, name, cancellation) { grant ->
            selection = grant
            trees.hasPermission(direction, grant)
        }
        val grant = requireNotNull(selection)
        val witness = trees.directoryWitness(direction, grant, cancellation)
        val receipt = stage(context).prepare(source, cancellation)
        val target = AndroidDavOriginalsDocuments(context.contentResolver)
            .inspect(witness, name, receipt, cancellation, source::checkCurrent)
        if (trees.directoryWitness(direction, grant, cancellation) != witness)
            throw DavAccountException("file_tree_permission_missing")
        source.checkCurrent()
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
