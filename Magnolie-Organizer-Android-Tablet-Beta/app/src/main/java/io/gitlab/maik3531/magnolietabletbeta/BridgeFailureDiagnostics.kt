package io.gitlab.maik3531.magnolietabletbeta

/** Debug-only, bounded bridge metadata. Never include a payload, identifier or exception message. */
internal class BridgeFailureDiagnostics {
    enum class Phase { PARSE, DISPATCH, WORK }
    private var count = 0

    @Synchronized fun record(enabled: Boolean, phase: Phase, command: String?, error: Exception,
                             generation: Int, ready: Boolean, restoreFenced: Boolean): String? {
        if (!enabled || count >= 32) return null
        count++
        val safeCommand = when (command) {
            null -> "unparsed"
            "bereit", "tablet_loaded", "speichern", "erinnerung_einrichten", "notification_permission_result",
            "feiertage", "eds_status", "android_systemzugriff", "android_systemimport", "sozial",
            "baum_briefkasten_status", "baum_briefkasten_speichern", "baum_briefkasten_pruefen", "baum_dav_pruefen",
            "dav_originale_ordner_pruefen", "dav_originale_freigabe", "tablet_notifications", "tablet_about",
            "tablet_import", "tablet_export", "tablet_export_ics", "tablet_replace", "tablet_import_cancel",
            "tablet_calendar_import_done", "drucken", "ablage_kopieren", "ablage_holen",
            "beenden_bereit", "beenden_abgebrochen" -> command
            else -> "other"
        }
        val kind = when (error) {
            is IllegalStateException -> "illegal_state"
            is IllegalArgumentException -> "illegal_argument"
            is SecurityException -> "security"
            is java.io.IOException -> "io"
            else -> "other"
        }
        return "phase=${phase.name} command=$safeCommand kind=$kind generation=$generation ready=$ready restoreFenced=$restoreFenced sequence=$count"
    }
}
