package io.gitlab.maik3531.magnolietabletbeta

import java.io.InputStream

/** Observations only: none of these states authorizes a SAF mutation. */
internal enum class DavDownloadTargetState {
    ABSENT, MATCHED, CONFLICT;

    val publicationBlock: DavSafPublicationBlock get() = when (this) {
        ABSENT -> DavSafPublicationBlock.NO_REPLACE_UNPROVEN
        MATCHED -> DavSafPublicationBlock.EXISTING_READ_ONLY
        CONFLICT -> DavSafPublicationBlock.TARGET_CONFLICT
    }
}

/** Ordinary SAF create/write/rename flags do not prove an exact-name, atomic
 * no-replace operation. There is deliberately no publishable result here. */
internal enum class DavSafPublicationBlock { NO_REPLACE_UNPROVEN, EXISTING_READ_ONLY, TARGET_CONFLICT }

/** Raw nullable values, before validating a provider row. IDs remain opaque. */
internal data class DavSafRow(val id: String?, val name: String?, val mime: String?, val flags: Long?)

/** The Android adapter resolves every required column before iteration. */
internal interface DavSafRows {
    fun requireComplete()
    fun next(): Boolean
    fun row(): DavSafRow
}

/** Consume the whole cursor, including rows outside the requested name. A late
 * provider warning or malformed unrelated row invalidates an absence result. */
internal fun readDavSafRows(rows: DavSafRows?, parentId: String?, requireCurrent: () -> Unit,
                           include: (String, String) -> Boolean = { _, _ -> true },
                           limit: Int = DavClient.LIST_LIMIT): List<DavOriginalDocumentEntry> {
    fun unavailable(): Nothing = throw DavAccountException("dav_original_target_unavailable")
    requireCurrent()
    val source = rows ?: unavailable()
    source.requireComplete()
    val ids = mutableSetOf<String>()
    val result = mutableListOf<DavOriginalDocumentEntry>()
    while (true) {
        requireCurrent()
        if (!source.next()) break
        requireCurrent()
        if (ids.size >= limit) unavailable()
        val raw = source.row()
        val id = raw.id?.takeIf { it.isNotEmpty() } ?: unavailable()
        val name = raw.name?.takeIf { it.isNotEmpty() } ?: unavailable()
        val mime = raw.mime?.takeIf { it.isNotEmpty() } ?: unavailable()
        val flags = raw.flags?.takeIf { it in 0..Int.MAX_VALUE.toLong() }?.toInt() ?: unavailable()
        if (!ids.add(id) || id == parentId) unavailable()
        if (include(id, name)) result.add(DavOriginalDocumentEntry(id, name, mime, flags))
    }
    source.requireComplete()
    requireCurrent()
    return result
}

/** A read-only port; there is no create, rename, delete, or writable stream. */
internal interface DavSafTargetAccess {
    fun children(): List<DavOriginalDocumentEntry>
    fun document(id: String): DavOriginalDocumentEntry?
    fun read(id: String, consume: (InputStream) -> Boolean): Boolean
}

/** Check the current tree around each native operation, but keep the streaming
 * loop on the lightweight account/permission guard. No observation is a lock. */
internal fun inspectDavSafTarget(name: String, receipt: DavOriginalDownloadStage.Verified,
                                access: DavSafTargetAccess, requireCurrent: () -> Unit,
                                requireSameTree: () -> Unit): DavDownloadTargetState {
    DavClient.encodedFileFolder(listOf(name))
    if (receipt.size <= 0 || !receipt.sha256.matches(Regex("[a-f0-9]{64}")))
        throw DavAccountException("dav_original_target_unavailable")
    fun current() {
        requireCurrent()
        requireSameTree()
        requireCurrent()
    }
    fun <T> observe(read: () -> T): T {
        current()
        val value = read()
        current()
        return value
    }
    fun siblings() = observe { access.children().filter { it.name.equals(name, ignoreCase = true) } }

    val first = siblings()
    if (first.isEmpty()) {
        // A second observation detects changes during the check. It still
        // cannot promise an empty name at the time of a later publication.
        return if (siblings().isEmpty()) DavDownloadTargetState.ABSENT else DavDownloadTargetState.CONFLICT
    }
    val child = first.singleOrNull()?.takeIf { it.name == name && it.directFile }
        ?: return DavDownloadTargetState.CONFLICT
    if (observe { access.document(child.id) } != child) return DavDownloadTargetState.CONFLICT
    val matches = observe {
        access.read(child.id) { input -> matchesDavOriginal(input, receipt.size, receipt.sha256, requireCurrent) }
    }
    if (!matches || observe { access.document(child.id) } != child) return DavDownloadTargetState.CONFLICT
    return if (siblings() == first) DavDownloadTargetState.MATCHED else DavDownloadTargetState.CONFLICT
}
