package io.gitlab.maik3531.magnolietabletbeta

import android.content.Context
import android.security.keystore.KeyGenParameterSpec
import android.security.keystore.KeyProperties
import java.io.File
import java.security.KeyStore
import javax.crypto.KeyGenerator
import javax.crypto.SecretKey

/** Reads the native source in the background, then journals the stage and conditional MOVE. */
internal object AndroidDavUploadPreparation {
    fun publishNew(context: Context, direction: DavOriginalsDirection, name: String,
                   cancellation: DavCancellation): DavUploadJournal.Publication {
        val resolver = context.contentResolver
        val trees = AndroidDavOriginalsTrees(resolver)
        val selected = AndroidDavAccounts.service(context).genericOriginalsUpload(direction, name, cancellation) { grant ->
            trees.hasPermission(direction, grant)
        }
        val grant = selected.grant
        val folder = trees.directoryWitness(direction, grant, cancellation)
        val source = AndroidDavOriginalsDocuments(resolver).captureUpload(folder, name, cancellation, selected.requireCurrent)
        fun current() {
            if (trees.directoryWitness(direction, grant, cancellation) != folder)
                throw DavAccountException("file_tree_permission_missing")
            selected.requireCurrent()
        }
        val scope = DavUploadJournal.Scope(grant.id, direction, name, source.document.toString())
        return journal(context).publishNew(scope, source.original, cancellation, ::current, selected.stage)
    }

    private var instance: DavUploadJournal? = null

    @Synchronized private fun journal(context: Context): DavUploadJournal {
        instance?.let { return it }
        val files = AndroidOsStorageFileOps
        val root = files.ensurePrivateDirectory(context.noBackupFilesDir)
        val directory = files.ensurePrivateDirectory(File(root, "dav-original-uploads-v1"), create = true)
        files.syncDirectory(root)
        val alias = "magnolie-organizer-tablet-dav-uploads-v1"
        val keyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        val key = (keyStore.getKey(alias, null) as? SecretKey) ?: run {
            if (files.children(directory).isNotEmpty()) throw DavException("dav_original_stage_held")
            KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
                init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setKeySize(256).setRandomizedEncryptionRequired(true).build())
            }.generateKey()
        }
        return DavUploadJournal(directory, { key }, files).also { instance = it }
    }
}
