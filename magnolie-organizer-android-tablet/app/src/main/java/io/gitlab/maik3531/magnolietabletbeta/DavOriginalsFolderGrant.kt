package io.gitlab.maik3531.magnolietabletbeta

import java.net.URI
import java.net.URISyntaxException
import java.util.Locale
import java.util.UUID
import org.json.JSONArray
import org.json.JSONObject

internal const val TREE_READ = 1
internal const val TREE_WRITE = 2

internal enum class DavOriginalsDirection(val wireName: String, val requiredRights: Int) {
    PHOTO_UPLOAD("photo_upload", TREE_READ),
    PHOTO_DOWNLOAD("photo_download", TREE_READ or TREE_WRITE),
    VIDEO_UPLOAD("video_upload", TREE_READ),
    VIDEO_DOWNLOAD("video_download", TREE_READ or TREE_WRITE);

    fun acceptsOriginal(name: String): Boolean {
        val lower = name.lowercase(Locale.ROOT)
        val extensions = when (this) {
            PHOTO_UPLOAD, PHOTO_DOWNLOAD -> photos
            VIDEO_UPLOAD, VIDEO_DOWNLOAD -> videos
        }
        return !lower.startsWith(".magnolie-") && lower.substringAfterLast('.', "") in extensions
    }

    companion object {
        private val photos = setOf("jpg", "jpeg", "png", "gif", "webp", "heic", "heif", "avif", "bmp", "tif", "tiff", "dng")
        private val videos = setOf("mp4", "mov", "mkv", "webm", "avi", "m4v", "mpeg", "mpg", "ogv", "wmv", "ts")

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
    val ownedRights: Int = 0,
) {
    val remote = remote.toList()

    init {
        if (!id.matches(Regex("[a-f0-9]{32}")) || tree.length !in 1..8192 || ownedRights !in 0..(TREE_READ or TREE_WRITE))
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

    fun withOwnedRights(rights: Int) = DavOriginalsFolderGrant(id, tree, remote, applyDeletions, rights)

    fun record(): Map<String, Any> = mapOf("id" to id, "tree" to tree, "remote" to remote, "delete" to applyDeletions,
        "ownedRights" to ownedRights)

    override fun equals(other: Any?): Boolean = other is DavOriginalsFolderGrant && record() == other.record()
    override fun hashCode(): Int = record().hashCode()

    companion object {
        fun select(tree: String, remote: List<String>, applyDeletions: Boolean, ownedRights: Int): DavOriginalsFolderGrant =
            DavOriginalsFolderGrant(UUID.randomUUID().toString().replace("-", ""), tree, remote, applyDeletions, ownedRights)

        fun parse(value: JSONObject): DavOriginalsFolderGrant {
            fun invalid(): Nothing = throw DavAccountException("invalid_originals_grant")
            val keys = value.keys().asSequence().toSet()
            if (keys - "ownedRights" != setOf("id", "tree", "remote", "delete")) invalid()
            val components = value.opt("remote") as? JSONArray ?: invalid()
            if (components.length() > 32) invalid()
            return DavOriginalsFolderGrant(value.opt("id") as? String ?: invalid(),
                value.opt("tree") as? String ?: invalid(),
                List(components.length()) { components.opt(it) as? String ?: invalid() },
                value.opt("delete") as? Boolean ?: invalid(),
                if (value.has("ownedRights")) value.opt("ownedRights") as? Int ?: invalid() else 0)
        }
    }
}
