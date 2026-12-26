package io.gitlab.maik3531.magnolienotes

import android.Manifest
import android.content.Context
import android.content.pm.PackageManager
import android.os.Build
import androidx.annotation.StringRes
import androidx.core.content.ContextCompat

data class Einrichtungsschritt(@StringRes val titel: Int, val texte: List<Int>)

object Ersteinrichtung {
    private const val ABLAGE = "magnolie_ui_settings"
    private const val ABGESCHLOSSEN = "onboarding_completed_v1"
    private const val SCHRITT = "onboarding_step_v1"
    internal enum class Aktion { Weiter, Zurueck }

    val schritte = listOf(
        Einrichtungsschritt(R.string.blatt_notizen, listOf(R.string.notiz_leer)),
        Einrichtungsschritt(R.string.blatt_aufgaben, listOf(R.string.aufgabe_leer)),
        Einrichtungsschritt(R.string.blatt_einfuhr, listOf(R.string.einfuhr_erklaerung)),
        Einrichtungsschritt(R.string.blatt_baum, listOf(
            R.string.telefon_hinweis, R.string.personal_sync_hinweis, R.string.baum_erklaerung)),
        Einrichtungsschritt(R.string.blatt_journal, listOf(
            R.string.papierkorb_hinweis, R.string.journal_hinweis))
    )

    fun abgeschlossen(context: Context): Boolean =
        context.getSharedPreferences(ABLAGE, Context.MODE_PRIVATE).getBoolean(ABGESCHLOSSEN, false)

    internal fun startschritt(context: Context): Int {
        if (abgeschlossen(context)) return -1
        val index = context.getSharedPreferences(ABLAGE, Context.MODE_PRIVATE).all[SCHRITT] as? Int
        return index?.takeIf { it in schritte.indices } ?: 0
    }

    internal fun navigieren(
        context: Context, angezeigt: Int, aktion: Aktion, anfragen: () -> Unit
    ): Int {
        val aktuell = startschritt(context)
        // Ein zweiter Klick auf den alten Dialog darf den nächsten Schritt nicht bestätigen.
        if (aktuell < 0 || aktuell != angezeigt) return aktuell
        val ziel = when (aktion) {
            Aktion.Zurueck -> if (aktuell == 0) return 0 else aktuell - 1
            Aktion.Weiter -> {
                if (aktuell == schritte.lastIndex) {
                    return if (abschliessenMitBenachrichtigungsfrage(context, anfragen)) -1 else aktuell
                }
                aktuell + 1
            }
        }
        return if (speichern(context, ziel)) ziel else aktuell
    }

    fun abschliessen(context: Context): Boolean = abgeschlossen(context) || speichern(context, null)

    private fun speichern(context: Context, ziel: Int?): Boolean {
        val prefs = context.getSharedPreferences(ABLAGE, Context.MODE_PRIVATE)
        val vorher = prefs.all[SCHRITT] as? Int
        val editor = prefs.edit()
        if (ziel == null) {
            editor.remove(SCHRITT)
            editor.putBoolean(ABGESCHLOSSEN, true)
        } else {
            editor.putInt(SCHRITT, ziel)
        }
        if (editor.commit()) return true

        // Auch bei false kann Android den Prozesscache bereits geändert haben.
        // Den offenen Stand wiederherstellen, bevor der nächste Klick ihn liest.
        val rollback = prefs.edit()
        if (ziel == null) rollback.remove(ABGESCHLOSSEN)
        if (vorher == null) rollback.remove(SCHRITT) else rollback.putInt(SCHRITT, vorher)
        rollback.commit()
        return false
    }

    /** Nur vom letzten Schritt der Ersteinrichtung, nie beim normalen Start. */
    internal fun abschliessenMitBenachrichtigungsfrage(context: Context, anfragen: () -> Unit): Boolean {
        if (abgeschlossen(context)) return true
        if (!abschliessen(context)) return false
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU &&
            ContextCompat.checkSelfPermission(context, Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED) {
            anfragen()
        }
        return true
    }
}
