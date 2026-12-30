package io.gitlab.maik3531.magnolienotes.baum

object AutoSync {
    const val ABSTAND_MS = 6L * 60 * 60 * 1000

    fun sollLaufen(
        eingeschaltet: Boolean,
        dienstLaeuft: Boolean,
        istWlan: Boolean,
        letzteAusfuehrung: Long,
        jetzt: Long,
        hatPartner: Boolean
    ): Boolean = sollLaufenMitAbfragen(
        eingeschaltet, dienstLaeuft, letzteAusfuehrung, jetzt,
        lanErlaubt = { true }, hatPartner = { hatPartner }, istWlan = { istWlan }
    )

    internal inline fun sollLaufenMitAbfragen(
        eingeschaltet: Boolean,
        dienstLaeuft: Boolean,
        letzteAusfuehrung: Long,
        jetzt: Long,
        lanErlaubt: () -> Boolean,
        hatPartner: () -> Boolean,
        istWlan: () -> Boolean
    ): Boolean = eingeschaltet && dienstLaeuft && jetzt - letzteAusfuehrung >= ABSTAND_MS &&
        lanErlaubt() && hatPartner() && istWlan()
}
