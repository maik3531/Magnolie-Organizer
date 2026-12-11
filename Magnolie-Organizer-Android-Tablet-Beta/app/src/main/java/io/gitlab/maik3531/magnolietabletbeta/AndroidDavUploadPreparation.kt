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
    fun runOnce(context: Context, direction: DavOriginalsDirection, grantId: String,
                cancellation: DavCancellation): DavUploadPassResult {
        val candidates = listCandidates(context, direction, grantId, cancellation)
        return runDavUploadPass(candidates, cancellation) { candidate -> publish(context, candidate, cancellation) }
    }

    fun runDeletionOnce(context: Context, direction: DavOriginalsDirection, grantId: String,
                        cancellation: DavCancellation): DavDeletionPassResult {
        cancellation.check()
        val trees = AndroidDavOriginalsTrees(context.contentResolver)
        val selection = AndroidDavAccounts.service(context).uploadSelection(direction, grantId) { grant ->
            trees.hasPermission(direction, grant)
        }
        if (!selection.grant.applyDeletions) return DavDeletionPassResult(0, 0, 0)
        val candidates = publicationJournal(context, selection.type)
            .deletionCandidates(grantId, direction, cancellation, selection.requireCurrent)
        if (candidates.isEmpty()) return DavDeletionPassResult(0, 0, 0)
        val folder = trees.directoryWitness(direction, selection.grant, cancellation)
        val missing = AndroidDavOriginalsDocuments(context.contentResolver)
            .missingUploads(folder, candidates, cancellation, selection.requireCurrent)
        requireSameFolder(trees, direction, selection.grant, folder, cancellation, selection.requireCurrent)
        return runDavDeletionPass(missing, cancellation) { deleteCandidate(context, it, cancellation) }
    }

    fun deleteCandidate(context: Context, candidate: DavUploadJournal.DeletionCandidate,
                        cancellation: DavCancellation): DavUploadJournal.Deletion {
        cancellation.check()
        val scope = candidate.scope
        if (!scope.applyDeletions) throw DavAccountException("dav_original_not_granted")
        val trees = AndroidDavOriginalsTrees(context.contentResolver)
        val account = AndroidDavAccounts.service(context)
        fun hasPermission(grant: DavOriginalsFolderGrant) = trees.hasPermission(scope.direction, grant)
        val selection = account.uploadSelection(scope.direction, scope.grantId, ::hasPermission)
        if (!selection.grant.applyDeletions) throw DavAccountException("dav_original_not_granted")
        val folder by lazy(LazyThreadSafetyMode.NONE) { trees.directoryWitness(scope.direction, selection.grant, cancellation) }
        return publicationJournal(context, selection.type).deletePublished(candidate, cancellation, selection.requireCurrent,
            requireMissingSource = { requireMissingSource(context, scope, trees, selection, folder, cancellation) }) { id ->
            account.originalsDeletionStage(scope, id, cancellation, ::hasPermission)
        }
    }

    private fun requireMissingSource(context: Context, scope: DavUploadJournal.Scope, trees: AndroidDavOriginalsTrees,
                                     selection: DavAccountService.UploadSelection, folder: AndroidDavOriginalsTrees.DirectoryWitness,
                                     cancellation: DavCancellation) {
        cancellation.check()
        requireSameFolder(trees, scope.direction, selection.grant, folder, cancellation, selection.requireCurrent)
        AndroidDavOriginalsDocuments(context.contentResolver).requireAbsentUpload(folder, scope, cancellation, selection.requireCurrent)
        requireSameFolder(trees, scope.direction, selection.grant, folder, cancellation, selection.requireCurrent)
    }

    private class Candidate(
        val direction: DavOriginalsDirection,
        val selection: DavAccountService.UploadSelection,
        val folder: AndroidDavOriginalsTrees.DirectoryWitness,
        val file: AndroidDavOriginalsDocuments.UploadCandidate,
    ) {
        val name get() = file.name
    }

    private fun listCandidates(context: Context, direction: DavOriginalsDirection, grantId: String,
                               cancellation: DavCancellation): List<Candidate> {
        val trees = AndroidDavOriginalsTrees(context.contentResolver)
        cancellation.check()
        val selection = AndroidDavAccounts.service(context).uploadSelection(direction, grantId) { grant ->
            trees.hasPermission(direction, grant)
        }
        val folder = trees.directoryWitness(direction, selection.grant, cancellation)
        val files = AndroidDavOriginalsDocuments(context.contentResolver)
            .listUploads(folder, direction, cancellation, selection.requireCurrent)
        requireSameFolder(trees, direction, selection.grant, folder, cancellation, selection.requireCurrent)
        return files.map { Candidate(direction, selection, folder, it) }
    }

    private fun publish(context: Context, candidate: Candidate, cancellation: DavCancellation): DavUploadJournal.Publication {
        cancellation.check()
        candidate.selection.requireCurrent()
        val trees = AndroidDavOriginalsTrees(context.contentResolver)
        val account = AndroidDavAccounts.service(context)
        val direction = candidate.direction
        val grantId = candidate.selection.grant.id
        fun hasPermission(grant: DavOriginalsFolderGrant) = trees.hasPermission(direction, grant)
        return when (candidate.selection.type) {
            DavAccountType.GENERIC_DAV -> {
                val selected = account.genericOriginalsUpload(direction, candidate.name, cancellation, grantId, ::hasPermission)
                val source = source(context, trees, candidate, cancellation, selected.requireCurrent)
                journal(context).publishWithUpdates(source.scope, source.original, cancellation, selected.requireCurrent,
                    source.requireWrite, selected.stage)
            }
            DavAccountType.NEXTCLOUD -> {
                val selected = account.nextcloudOriginalsUpload(direction, candidate.name, cancellation, grantId, ::hasPermission)
                val source = source(context, trees, candidate, cancellation, selected.requireCurrent)
                val journals = nextcloudJournals(context)
                journals.publication.publishNextcloud(source.scope, source.original, cancellation, selected.requireCurrent,
                    source.requireWrite, journals.chunks, allowReplacement = true) { id -> selected.upload(id, source.original.size) }
            }
        }
    }

    private class Source(val scope: DavUploadJournal.Scope, val original: DavGenericUploadStage.Original,
                         val requireWrite: () -> Unit)

    private fun source(context: Context, trees: AndroidDavOriginalsTrees, candidate: Candidate, cancellation: DavCancellation,
                       requireCurrent: () -> Unit): Source {
        fun requireWrite() {
            requireSameFolder(trees, candidate.direction, candidate.selection.grant, candidate.folder, cancellation, requireCurrent)
        }
        requireWrite()
        val source = AndroidDavOriginalsDocuments(context.contentResolver).captureUpload(candidate.folder, candidate.name, cancellation,
            requireCurrent, expectedDocument = candidate.file.document)
        val scope = DavUploadJournal.Scope(candidate.selection.grant.id, candidate.direction, candidate.name, source.document.toString(),
            candidate.selection.grant.applyDeletions)
        return Source(scope, source.original, ::requireWrite)
    }

    private fun requireSameFolder(trees: AndroidDavOriginalsTrees, direction: DavOriginalsDirection, grant: DavOriginalsFolderGrant,
                                  folder: AndroidDavOriginalsTrees.DirectoryWitness, cancellation: DavCancellation,
                                  requireCurrent: () -> Unit) {
        if (trees.directoryWitness(direction, grant, cancellation) != folder)
            throw DavAccountException("file_tree_permission_missing")
        requireCurrent()
    }

    private class NextcloudJournals(val publication: DavUploadJournal, val chunks: DavNextcloudChunkJournal)

    private fun publicationJournal(context: Context, type: DavAccountType): DavUploadJournal = when (type) {
        DavAccountType.GENERIC_DAV -> journal(context)
        DavAccountType.NEXTCLOUD -> nextcloudJournals(context).publication
    }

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
            if (files.children(directory).isNotEmpty()) throw DavAccountException("dav_original_stage_held")
            KeyGenerator.getInstance(KeyProperties.KEY_ALGORITHM_AES, "AndroidKeyStore").apply {
                init(KeyGenParameterSpec.Builder(alias, KeyProperties.PURPOSE_ENCRYPT or KeyProperties.PURPOSE_DECRYPT)
                    .setBlockModes(KeyProperties.BLOCK_MODE_GCM).setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_NONE)
                    .setKeySize(256).setRandomizedEncryptionRequired(true).build())
            }.generateKey()
        }
        return directory to key
    }
}
