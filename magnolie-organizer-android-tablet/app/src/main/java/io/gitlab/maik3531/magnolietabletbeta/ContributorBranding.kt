package io.gitlab.maik3531.magnolietabletbeta

import java.security.MessageDigest

internal class ContributorBranding(digest: String) {
    private val expected = digest.takeIf { it.matches(Regex("[0-9a-fA-F]{64}")) }
        ?.chunked(2)?.map { it.toInt(16).toByte() }?.toByteArray()
    val enabled: Boolean get() = expected != null

    fun verifies(key: String?): Boolean {
        val hash = expected ?: return false
        if (key.isNullOrEmpty() || key.length > 2048 || key.codePointCount(0, key.length) > 1024) return false
        return MessageDigest.isEqual(hash, MessageDigest.getInstance("SHA-256").digest(key.toByteArray(Charsets.UTF_8)))
    }
}
