package io.gitlab.maik3531.magnolietabletbeta

import java.net.URI
import java.net.URISyntaxException
import java.util.UUID
import org.json.JSONArray
import org.json.JSONObject

internal enum class DavOriginalsDirection(val wireName: String, val requiresWrite: Boolean) {
    PHOTO_UPLOAD("photo_upload", false),
    PHOTO_DOWNLOAD("photo_download", true),
    VIDEO_UPLOAD("video_upload", false),
    VIDEO_DOWNLOAD("video_download", true);

    companion object {
        fun parse(wireName: String): DavOriginalsDirection =
            entries.firstOrNull { it.wireName == wireName } ?: throw DavAccountException("invalid_originals_grant")
    }
}

/** Persistent selection only. The Android tree permission must be checked at use. */
internal class DavOriginalsFolderGrant(
    val id: String,
    val tree: String,
    remote: List<String>,
    val applyDeletions: Boolean,
) {
    val remote = remote.toList()

    init {
        if (!id.matches(Regex("[a-f0-9]{32}")) || tree.length !in 1..8192)
            throw DavAccountException("invalid_originals_grant")
        val uri = try { URI(tree) } catch (_: URISyntaxException) {
            throw DavAccountException("invalid_originals_grant")
        }
        val path = uri.rawPath.orEmpty()
        if (uri.scheme != "content" || uri.rawAuthority.isNullOrEmpty() || uri.rawUserInfo != null ||
            uri.rawQuery != null || uri.rawFragment != null || !path.startsWith("/tree/") ||
            path.length == "/tree/".length || '/' in path.removePrefix("/tree/"))
            throw DavAccountException("invalid_originals_grant")
        DavClient.encodedFileFolder(this.remote)
    }

    fun matches(tree: String, remote: List<String>, applyDeletions: Boolean): Boolean =
        this.tree == tree && this.remote == remote && this.applyDeletions == applyDeletions

    fun record(): Map<String, Any> = mapOf("id" to id, "tree" to tree, "remote" to remote, "delete" to applyDeletions)

    override fun equals(other: Any?): Boolean = other is DavOriginalsFolderGrant && record() == other.record()
    override fun hashCode(): Int = record().hashCode()

    companion object {
        fun select(tree: String, remote: List<String>, applyDeletions: Boolean): DavOriginalsFolderGrant =
            DavOriginalsFolderGrant(UUID.randomUUID().toString().replace("-", ""), tree, remote, applyDeletions)

        fun parse(value: JSONObject): DavOriginalsFolderGrant {
            fun invalid(): Nothing = throw DavAccountException("invalid_originals_grant")
            if (value.keys().asSequence().toSet() != setOf("id", "tree", "remote", "delete")) invalid()
            val components = value.opt("remote") as? JSONArray ?: invalid()
            if (components.length() > 32) invalid()
            return DavOriginalsFolderGrant(value.opt("id") as? String ?: invalid(),
                value.opt("tree") as? String ?: invalid(),
                List(components.length()) { components.opt(it) as? String ?: invalid() },
                value.opt("delete") as? Boolean ?: invalid())
        }
    }
}
