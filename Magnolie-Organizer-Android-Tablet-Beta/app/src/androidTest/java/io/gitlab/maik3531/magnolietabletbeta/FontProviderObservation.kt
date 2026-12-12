package io.gitlab.maik3531.magnolietabletbeta

/** Test-only, deliberately conservative interpretation of ActivityManager's provider records. */
internal object FontProviderObservation {
    const val LIMIT = 262144
    private const val provider = "com.google.android.gms/.fonts.provider.FontsProvider"
    private const val fullProvider = "com.google.android.gms/com.google.android.gms.fonts.provider.FontsProvider"
    private const val target = "io.gitlab.maik3531.magnolieorganizer.tablet.beta"
    private const val header = "ACTIVITY MANAGER CONTENT PROVIDERS (dumpsys activity providers)"
    private const val end = "MAGNOLIE_DUMP_EXIT=0"
    private val record = Regex("""\* ContentProviderRecord\{[0-9a-fA-F]+ u\d+ ([^\s}]+)}""")
    private val host = Regex("""proc=ProcessRecord\{[0-9a-fA-F]+ ([1-9]\d*):([^/\s]+)/[^\s}]+}""")
    private val client = Regex("""->\s+([1-9]\d*):([^/\s]+)/\S+ s(\d+)/\d+ u(\d+)/\d+( WAITING)?( DEAD)? \S+""")
    data class Link(val stable: Int, val unstable: Int, val waiting: Boolean, val dead: Boolean)
    data class Snapshot(val status: String, val providerPid: Int? = null, val links: List<Link> = emptyList())
    private fun unavailable() = Snapshot("unavailable")

    fun parse(output: String, targetPid: Int): Snapshot {
        if (targetPid <= 0 || output.length > LIMIT || output.contains("DUMP TIMEOUT", true) ||
            output.contains("Permission Denial", true)) return unavailable()
        val lines = output.trimEnd().lines()
        if (lines.lastOrNull() != end || lines.none { it.trim() == header }) return unavailable()
        var published = false
        var sawPublished = false
        var found = false
        var active = false
        var sawHost = false
        var providerPid: Int? = null
        val links = mutableListOf<Link>()
        for (line in lines) {
            val row = line.trim()
            if (row.startsWith("Published ") && row.endsWith("content providers (by class):")) {
                published = true; sawPublished = true; active = false; continue
            }
            if (row.endsWith("authority to provider mappings:") || row == "Launching content providers:" ||
                row == end) { published = false; active = false; continue }
            if (row.endsWith(":") && row != "Connections:") {
                if (active) return unavailable()
                published = false; continue
            }
            if (row.startsWith("* ")) {
                active = false
                if (!published) continue
                val component = record.matchEntire(row)?.groupValues?.get(1) ?: return unavailable()
                if (component == provider || component == fullProvider) {
                    if (found) return unavailable()
                    found = true; active = true
                }
                continue
            }
            if (!active) continue
            if (row.startsWith("*** WRONG PROVIDER")) return unavailable()
            if (row.startsWith("proc=")) {
                if (sawHost) return unavailable()
                sawHost = true
                if (row != "proc=null") {
                    val match = host.matchEntire(row) ?: return unavailable()
                    providerPid = match.groupValues[1].toIntOrNull() ?: return unavailable()
                }
            }
            if (row.startsWith("->")) {
                val match = client.matchEntire(row) ?: return unavailable()
                val pid = match.groupValues[1].toIntOrNull() ?: return unavailable()
                if (pid != targetPid || match.groupValues[2] != target) continue
                val stable = match.groupValues[3].toIntOrNull() ?: return unavailable()
                val unstable = match.groupValues[4].toIntOrNull() ?: return unavailable()
                if (links.size >= 8) return unavailable()
                links.add(Link(stable, unstable, match.groupValues[5].isNotEmpty(), match.groupValues[6].isNotEmpty()))
            }
        }
        if (!sawPublished) return unavailable()
        if (!found) return Snapshot("provider_not_listed")
        if (!sawHost) return unavailable()
        return Snapshot(if (links.isEmpty()) "not_observed" else "observed", providerPid, links.toList())
    }
}
