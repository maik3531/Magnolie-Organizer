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
        val trees = AndroidDavOriginalsTrees(context.contentResolver)
        val selected = AndroidDavAccounts.service(context).genericOriginalsUpload(direction, name, cancellation) { grant ->
            trees.hasPermission(direction, grant)
        }
        val source = source(context, trees, direction, name, cancellation, selected.grant, selected.requireCurrent)
        return journal(context).publishNew(source.scope, source.original, cancellation, source.requireWrite, selected.stage)
    }

    fun publishNextcloud(context: Context, direction: DavOriginalsDirection, name: String,
                         cancellation: DavCancellation): DavUploadJournal.Publication {
        val trees = AndroidDavOriginalsTrees(context.contentResolver)
        val selected = AndroidDavAccounts.service(context).nextcloudOriginalsUpload(direction, name, cancellation) { grant ->
            trees.hasPermission(direction, grant)
        }
        val source = source(context, trees, direction, name, cancellation, selected.grant, selected.requireCurrent)
        val journals = nextcloudJournals(context)
        return journals.publication.publishNextcloud(source.scope, source.original, cancellation, selected.requireCurrent,
            source.requireWrite, journals.chunks) { id -> selected.upload(id, source.original.size) }
    }

    private class Source(val scope: DavUploadJournal.Scope, val original: DavGenericUploadStage.Original,
                         val requireWrite: () -> Unit)

    private fun source(context: Context, trees: AndroidDavOriginalsTrees, direction: DavOriginalsDirection,
                       name: String, cancellation: DavCancellation, grant: DavOriginalsFolderGrant,
                       requireCurrent: () -> Unit): Source {
        val folder = trees.directoryWitness(direction, grant, cancellation)
        val source = AndroidDavOriginalsDocuments(context.contentResolver).captureUpload(folder, name, cancellation, requireCurrent)
        fun requireWrite() {
            if (trees.directoryWitness(direction, grant, cancellation) != folder)
                throw DavAccountException("file_tree_permission_missing")
            requireCurrent()
        }
        val scope = DavUploadJournal.Scope(grant.id, direction, name, source.document.toString())
        return Source(scope, source.original, ::requireWrite)
    }

    private class NextcloudJournals(val publication: DavUploadJournal, val chunks: DavNextcloudChunkJournal)

    private var instance: DavUploadJournal? = null
    private var nextcloud: NextcloudJournals? = null

    @Synchronized private fun journal(context: Context): DavUploadJournal {
        instance?.let { return it }
        val (directory, key) = storage(context, "dav-original-uploads-v1", "magnolie-organizer-tablet-dav-uploads-v1")
        return DavUploadJournal(directory, { key }, AndroidOsStorageFileOps).also { instance = it }
    }

    @Synchronized private fun nextcloudJournals(context: Context): NextcloudJournals {
        nextcloud?.let { return it }
        val (directory, key) = storage(context, "dav-nextcloud-uploads-v1", "magnolie-organizer-tablet-dav-nextcloud-v1")
        val files = AndroidOsStorageFileOps
        val publication = files.ensurePrivateDirectory(File(directory, "publication"), create = true)
        val chunks = files.ensurePrivateDirectory(File(directory, "chunks"), create = true)
        files.syncDirectory(directory)
        return NextcloudJournals(DavUploadJournal(publication, { key }, files), DavNextcloudChunkJournal(chunks, { key }, files))
            .also { nextcloud = it }
    }

    private fun storage(context: Context, name: String, alias: String): Pair<File, SecretKey> {
        val files = AndroidOsStorageFileOps
        val root = files.ensurePrivateDirectory(context.noBackupFilesDir)
        val directory = files.ensurePrivateDirectory(File(root, name), create = true)
        files.syncDirectory(root)
        val keyStore = KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
        val key = (keyStore.getKey(alias, null) as? SecretKey) ?: run {
            if (files.children(directory).isNotEmpty()) throw DavException("dav_original_stage_held")
            KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
                init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setKeySize(256).setRandomizedEncryptionRequired(true).build())
            }.generateKey()
        }
        return directory to key
    }
}
