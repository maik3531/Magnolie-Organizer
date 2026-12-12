package io.gitlab.maik3531.magnolietabletbeta

import android.content.ContentResolver
import android.net.Uri
import android.os.CancellationSignal
import android.os.ParcelFileDescriptor
import android.provider.DocumentsContract
import java.io.IOException
import java.io.InputStream
import java.security.MessageDigest

internal data class DavOriginalDocumentEntry(val id: String, val name: String, val mime: String, val flags: Int) {
    val directFile get() = mime != DocumentsContract.Document.MIME_TYPE_DIR &&
        flags and (DocumentsContract.Document.FLAG_VIRTUAL_DOCUMENT or DocumentsContract.Document.FLAG_PARTIAL) == 0
}

internal fun matchesDavUploadEntry(id: String, name: String, previousId: String, previousName: String): Boolean =
    id == previousId || name.equals(previousName, ignoreCase = true)

/** Unreadable rows still occupy their name. Only a sole, directly readable row is a candidate. */
internal fun davUploadCandidates(entries: List<DavOriginalDocumentEntry>, direction: DavOriginalsDirection): List<DavOriginalDocumentEntry> {
    if (direction.requiredRights != TREE_READ) throw DavAccountException("invalid_originals_grant")
    val byName = sortedMapOf<String, MutableList<DavOriginalDocumentEntry>>(String.CASE_INSENSITIVE_ORDER)
    for (entry in entries) byName.getOrPut(entry.name) { mutableListOf() }.add(entry)
    return byName.values.mapNotNull { rows ->
        val candidate = rows.singleOrNull()?.takeIf { it.directFile && direction.acceptsOriginal(it.name) }
            ?: return@mapNotNull null
        try {
            DavClient.encodedFileFolder(listOf(candidate.name))
            candidate
        } catch (_: DavException) { null }
    }
}

internal class AndroidDavOriginalsDocuments(private val resolver: ContentResolver) {
    class UploadOriginal(val document: Uri, val original: DavGenericUploadStage.Original)
    data class UploadCandidate(val name: String, val document: Uri)

    fun listUploads(folder: AndroidDavOriginalsTrees.DirectoryWitness, direction: DavOriginalsDirection,
                    cancellation: DavCancellation, requireCurrent: () -> Unit): List<UploadCandidate> {
        if (direction.requiredRights != TREE_READ) throw DavAccountException("invalid_originals_grant")
        val rows = children(folder, cancellation, requireCurrent) { _, _ -> true }
        return davUploadCandidates(rows, direction).map { row ->
            UploadCandidate(row.name, DocumentsContract.buildDocumentUriUsingTree(folder.tree, row.id))
        }
    }

    fun requireAbsentUpload(folder: AndroidDavOriginalsTrees.DirectoryWitness, scope: DavUploadJournal.Scope,
                            cancellation: DavCancellation, requireCurrent: () -> Unit) {
        if (!scope.applyDeletions) throw DavAccountException("dav_original_not_granted")
        val previousId = recordedUploadId(folder, scope) ?: throw DavAccountException("dav_original_source_changed")
        val matches = children(folder, cancellation, requireCurrent) { id, name ->
            matchesDavUploadEntry(id, name, previousId, scope.name)
        }
        if (matches.isNotEmpty()) throw DavAccountException("dav_original_source_present")
    }

    fun missingUploads(folder: AndroidDavOriginalsTrees.DirectoryWitness, candidates: List<DavUploadJournal.DeletionCandidate>,
                       cancellation: DavCancellation, requireCurrent: () -> Unit): List<DavUploadJournal.DeletionCandidate> {
        val children = children(folder, cancellation, requireCurrent) { _, _ -> true }
        val ids = children.mapTo(mutableSetOf()) { it.id }
        val names = children.mapTo(sortedSetOf(String.CASE_INSENSITIVE_ORDER)) { it.name }
        return candidates.filter {
            cancellation.check()
            val id = recordedUploadId(folder, it.scope)
            id != null && id !in ids && it.scope.name !in names
        }.also { requireCurrent() }
    }

    private fun recordedUploadId(folder: AndroidDavOriginalsTrees.DirectoryWitness, scope: DavUploadJournal.Scope): String? {
        val recorded = Uri.parse(scope.document)
        val id = try { DocumentsContract.getDocumentId(recorded) } catch (_: IllegalArgumentException) { return null }
        return id.takeIf { it.isNotEmpty() && recorded != folder.document &&
            DocumentsContract.buildDocumentUriUsingTree(folder.tree, it) == recorded }
    }

    fun inspect(folder: AndroidDavOriginalsTrees.DirectoryWitness, name: String, receipt: DavOriginalDownloadStage.Verified,
                cancellation: DavCancellation, requireCurrent: () -> Unit,
                requireSameTree: () -> Unit): DavDownloadTargetState {
        fun current() {
            cancellation.check()
            requireCurrent()
        }
        val access = object : DavSafTargetAccess {
            // Validate every raw row, but retain only the requested siblings
            // instead of allocating the whole directory for each original.
            override fun children() = this@AndroidDavOriginalsDocuments.children(folder, cancellation, ::current) { _, displayName ->
                displayName.equals(name, ignoreCase = true)
            }

            override fun document(id: String): DavOriginalDocumentEntry? =
                queryRows(DocumentsContract.buildDocumentUriUsingTree(folder.tree, id), null,
                    cancellation, ::current, { _, _ -> true }, limit = 1).singleOrNull()

            override fun read(id: String, consume: (InputStream) -> Boolean): Boolean =
                readDocument(DocumentsContract.buildDocumentUriUsingTree(folder.tree, id), cancellation, ::current, consume)
        }
        return inspectDavSafTarget(name, receipt, access, ::current, requireSameTree)
    }

    fun captureUpload(folder: AndroidDavOriginalsTrees.DirectoryWitness, name: String, cancellation: DavCancellation,
                      requireCurrent: () -> Unit, expectedDocument: Uri? = null): UploadOriginal {
        fun current() {
            cancellation.check()
            requireCurrent()
        }
        val child = exactFile(siblings(folder, name, cancellation, ::current), name)
            ?: throw DavAccountException("dav_original_source_changed")
        val document = DocumentsContract.buildDocumentUriUsingTree(folder.tree, child.id)
        if (expectedDocument != null && expectedDocument != document) throw DavAccountException("dav_original_source_changed")
        fun requireSameDocument() {
            if (exactFile(siblings(folder, name, cancellation, ::current), name) != child)
                throw DavAccountException("dav_original_source_changed")
        }
        val original = DavGenericUploadStage.Original.capture(::current) { read ->
            requireSameDocument()
            readDocument(document, cancellation, ::current, read)
            requireSameDocument()
        }
        return UploadOriginal(document, original)
    }

    private fun exactFile(entries: List<DavOriginalDocumentEntry>, name: String): DavOriginalDocumentEntry? =
        entries.singleOrNull()?.takeIf { it.name == name && it.directFile }

    private fun siblings(folder: AndroidDavOriginalsTrees.DirectoryWitness, name: String,
                         cancellation: DavCancellation, current: () -> Unit): List<DavOriginalDocumentEntry> =
        children(folder, cancellation, current) { _, displayName -> displayName.equals(name, ignoreCase = true) }

    private fun children(folder: AndroidDavOriginalsTrees.DirectoryWitness, cancellation: DavCancellation,
                         current: () -> Unit, include: (String, String) -> Boolean): List<DavOriginalDocumentEntry> {
        val parentId = DocumentsContract.getDocumentId(folder.document)
        val uri = DocumentsContract.buildChildDocumentsUriUsingTree(folder.tree, parentId)
        return queryRows(uri, parentId, cancellation, current, include)
    }

    private fun queryRows(uri: Uri, parentId: String?, cancellation: DavCancellation, current: () -> Unit,
                          include: (String, String) -> Boolean, limit: Int = DavClient.LIST_LIMIT): List<DavOriginalDocumentEntry> {
        cancellation.check()
        current()
        val signal = CancellationSignal()
        val unregister = cancellation.register(signal::cancel)
        try {
            val result = resolver.query(uri, AndroidDavSafRows.columns, null, null, null, signal)?.use { cursor ->
                readDavSafRows(AndroidDavSafRows(cursor), parentId, {
                    cancellation.check()
                }, include, limit)
            } ?: throw DavAccountException("dav_original_target_unavailable")
            cancellation.check()
            current()
            return result
        } catch (error: RuntimeException) {
            cancellation.check()
            if (error is java.util.concurrent.CancellationException) throw error
            throw DavAccountException("dav_original_target_unavailable")
        } finally { unregister() }
    }

    private fun <T> readDocument(document: Uri, cancellation: DavCancellation, current: () -> Unit,
                                 read: (InputStream) -> T): T {
        current()
        val signal = CancellationSignal()
        val unregister = cancellation.register(signal::cancel)
        try {
            val descriptor = resolver.openFileDescriptor(document, "r", signal)
                ?: throw DavAccountException("dav_original_target_unavailable")
            return ParcelFileDescriptor.AutoCloseInputStream(descriptor).use { input ->
                val closeOnCancel = cancellation.register { runCatching { input.close() } }
                try {
                    val result = read(input)
                    if (descriptor.canDetectErrors()) descriptor.checkError()
                    current()
                    result
                } finally { closeOnCancel() }
            }
        } catch (_: IOException) {
            cancellation.check()
            throw DavAccountException("dav_original_target_unavailable")
        } catch (error: RuntimeException) {
            cancellation.check()
            if (error is java.util.concurrent.CancellationException) throw error
            throw DavAccountException("dav_original_target_unavailable")
        } finally { unregister() }
    }
}

internal fun matchesDavOriginal(input: InputStream, size: Long, sha256: String, current: () -> Unit): Boolean {
    val digest = MessageDigest.getInstance("SHA-256")
    val buffer = ByteArray(65_536)
    var remaining = size
    try {
        while (remaining > 0) {
            current()
            val count = input.read(buffer, 0, minOf(remaining, buffer.size.toLong()).toInt())
            current()
            if (count < 0) return false
            if (count == 0) throw IOException("Missing document read progress")
            digest.update(buffer, 0, count)
            remaining -= count
        }
        current()
        val extra = input.read()
        current()
        return extra == -1 && digest.digest().joinToString("") { "%02x".format(it.toInt() and 0xff) } == sha256
    } finally { buffer.fill(0) }
}
