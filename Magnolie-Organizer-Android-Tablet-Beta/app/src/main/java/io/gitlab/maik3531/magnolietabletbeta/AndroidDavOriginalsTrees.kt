package io.gitlab.maik3531.magnolietabletbeta

import android.content.ContentResolver
import android.content.Intent
import android.net.Uri
import android.os.CancellationSignal
import android.provider.DocumentsContract

/** Call permission and account mutations on the app's serial storage executor. */
internal class AndroidDavOriginalsTrees(private val resolver: ContentResolver) {
    data class DirectoryWitness(val tree: Uri, val document: Uri, val supportsCreate: Boolean)

    fun chooser(direction: DavOriginalsDirection): Intent =
        Intent(Intent.ACTION_OPEN_DOCUMENT_TREE)
            .addFlags(direction.requiredRights or Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION)

    fun persist(
        result: Intent, direction: DavOriginalsDirection, siblings: Map<DavOriginalsDirection, DavOriginalsFolderGrant>,
        cancellation: DavCancellation,
        commit: (String, Int, () -> Boolean) -> DavAccountStatus,
    ): DavAccountStatus {
        val uri = result.data?.takeIf { it.scheme == "content" && DocumentsContract.isTreeUri(it) } ?: fail()
        val provider = uri.authority ?: fail()
        if (DocumentsContract.buildTreeDocumentUri(provider, DocumentsContract.getTreeDocumentId(uri)) != uri) fail()
        val flags = direction.requiredRights
        val received = result.flags
        if (received and Intent.FLAG_GRANT_PERSISTABLE_URI_PERMISSION == 0 || received and flags != flags) fail()
        val existing = persistedRights(uri)
        val added = flags and existing.inv()
        // Re-selecting a tree must not silently restore a different lane whose
        // persisted access was externally revoked.
        if (siblings.any { (key, grant) -> key != direction && grant.tree == uri.toString() &&
                key.requiredRights and added != 0 }) fail()
        try {
            if (added != 0) resolver.takePersistableUriPermission(uri, flags)
            directoryWitness(uri, direction, cancellation)
            val current = { cancellation.check(); persistedRights(uri) and flags == flags }
            return commit(uri.toString(), added, current)
        } catch (error: Exception) {
            release(uri, added)
            throw error
        }
    }

    fun releaseRemoved(
        before: Map<DavOriginalsDirection, DavOriginalsFolderGrant>,
        after: Map<DavOriginalsDirection, DavOriginalsFolderGrant>,
    ) {
        for ((tree, records) in before.values.groupBy { it.tree }) {
            val owned = records.fold(0) { bits, grant -> bits or grant.ownedRights }
            val used = after.entries.filter { it.value.tree == tree }.fold(0) { bits, entry -> bits or entry.key.requiredRights }
            release(Uri.parse(tree), owned and used.inv())
        }
    }

    fun hasPermission(direction: DavOriginalsDirection, grant: DavOriginalsFolderGrant): Boolean {
        val uri = Uri.parse(grant.tree)
        return canonicalTreeId(uri) != null && persistedRights(uri) and direction.requiredRights == direction.requiredRights
    }

    fun directoryWitness(direction: DavOriginalsDirection, grant: DavOriginalsFolderGrant,
                         cancellation: DavCancellation): DirectoryWitness =
        directoryWitness(Uri.parse(grant.tree), direction, cancellation)

    private fun directoryWitness(uri: Uri, direction: DavOriginalsDirection, cancellation: DavCancellation): DirectoryWitness {
        cancellation.check()
        val required = direction.requiredRights
        val id = canonicalTreeId(uri) ?: fail()
        if (persistedRights(uri) and required != required) fail()
        val document = DocumentsContract.buildDocumentUriUsingTree(uri, id)
        val signal = CancellationSignal()
        val unregister = cancellation.register(signal::cancel)
        val supportsCreate = try {
            resolver.query(document, AndroidDavSafRows.columns, null, null, null, signal)?.use { cursor ->
                val row = readDavSafRows(AndroidDavSafRows(cursor), null, cancellation::check, limit = 1).singleOrNull() ?: fail()
                if (row.id != id || row.mime != DocumentsContract.Document.MIME_TYPE_DIR ||
                    row.flags and (DocumentsContract.Document.FLAG_VIRTUAL_DOCUMENT or DocumentsContract.Document.FLAG_PARTIAL) != 0) fail()
                row.flags and DocumentsContract.Document.FLAG_DIR_SUPPORTS_CREATE != 0
            } ?: fail()
        } catch (_: DavAccountException) {
            // An uncertain directory invalidates the whole selected lane,
            // rather than being treated as an isolated filename conflict.
            fail()
        } catch (error: RuntimeException) {
            cancellation.check()
            if (error is java.util.concurrent.CancellationException) throw error
            fail()
        } finally { unregister() }
        cancellation.check()
        if (persistedRights(uri) and required != required || required and TREE_WRITE != 0 && !supportsCreate) fail()
        return DirectoryWitness(uri, document, supportsCreate)
    }

    private fun canonicalTreeId(uri: Uri): String? = try {
        val authority = uri.authority
        if (uri.scheme != "content" || authority.isNullOrEmpty() || !DocumentsContract.isTreeUri(uri)) null
        else DocumentsContract.getTreeDocumentId(uri).takeIf { id ->
            id.isNotEmpty() && DocumentsContract.buildTreeDocumentUri(authority, id) == uri
        }
    } catch (_: IllegalArgumentException) { null }

    private fun persistedRights(uri: Uri): Int = resolver.persistedUriPermissions.filter { it.uri == uri }
        .fold(0) { bits, permission ->
            bits or (if (permission.isReadPermission) TREE_READ else 0) or (if (permission.isWritePermission) TREE_WRITE else 0)
        }

    private fun release(uri: Uri, rights: Int) {
        if (rights == 0) return
        val held = rights and persistedRights(uri)
        if (held != 0) {
            try { resolver.releasePersistableUriPermission(uri, held) }
            catch (_: SecurityException) {
                // A concurrent OS revocation can remove this permission first.
                if (persistedRights(uri) and held != 0) throw DavAccountException("file_tree_release_failed")
            }
        }
    }

    private fun fail(): Nothing = throw DavAccountException("file_tree_permission_missing")
}
