package io.gitlab.maik3531.magnolienotes.zeit

import android.app.AlarmManager
import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.content.Context
import android.content.Intent
import android.net.Uri
import io.gitlab.maik3531.magnolienotes.MainActivity
import io.gitlab.maik3531.magnolienotes.R
import io.gitlab.maik3531.magnolienotes.aufgaben.Erinnerung
import io.gitlab.maik3531.magnolienotes.aufgaben.Wecker
import io.gitlab.maik3531.magnolienotes.daten.Ablage
import io.gitlab.maik3531.magnolienotes.daten.ZeiterfassungStand

/** Owned by one collector. Only consecutive successful empty checks can share a cancellation. */
internal class ZeitLeerstand {
    private var stand: ZeiterfassungStand? = null
    private var folge = 0L
    private var wall = 0L
    private var elapsed = 0L

    fun verwerfen() { stand = null }

    fun stornieren(state: ZeiterfassungStand, attempt: Long, now: Long, uptime: Long, cancel: () -> Unit) {
        val age = uptime - elapsed
        if (stand !== state || attempt != folge + 1 || age !in 0L until 300_000L || now - wall != age) {
            verwerfen()
            cancel()
            stand = state
            wall = now
            elapsed = uptime
        }
        folge = attempt
    }
}

internal fun ZeiterfassungStand.leerBeimWarten(observed: ZeiterfassungStand?): Boolean =
    this === observed && enabled && wifi.enabled && pauseRuns.isEmpty() &&
        entries.none { !it.deleted && it.endMinute == null }

/** Reuses the existing alarm receiver/worker and exact-alarm permission fallback. */
object ZeitWecker {
    const val AKTION = "io.gitlab.maik3531.magnolienotes.ZEIT_PAUSE"
    const val FEIERABEND = "io.gitlab.maik3531.magnolienotes.ZEIT_FEIERABEND"
    const val CHANNEL = "magnolie_time_alarms"

    private fun absicht(context: Context, id: String = "", expected: Long = -1,
                        alarmAction: String = AKTION): PendingIntent =
        PendingIntent.getBroadcast(context, 0, Intent(context, Wecker::class.java).apply {
            action = alarmAction
            data = Uri.parse("magnolie://time/" + if (alarmAction == AKTION) "pause-alarm" else "end-alarm")
            putExtra("aufgabe", id)
            putExtra("weckzeit", expected)
        }, PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)

    // Under SCHREIBSPERRE, count every attempt, including external restores and failed lookups.
    private var folge = 0L

    fun neuStellen(context: Context, now: Long = System.currentTimeMillis(), storage: Ablage = Ablage.hole(context)) =
        stellen(context, now, storage, null, null)

    internal fun beimWarten(context: Context, leerstand: ZeitLeerstand, observed: ZeiterfassungStand,
                            storage: Ablage = Ablage.hole(context)) =
        stellen(context, System.currentTimeMillis(), storage, leerstand, observed)

    private fun stellen(context: Context, now: Long, storage: Ablage, leerstand: ZeitLeerstand?,
                        observed: ZeiterfassungStand?) = synchronized(Ablage.SCHREIBSPERRE) {
        val attempt = ++folge
        val manager = context.getSystemService(AlarmManager::class.java) ?: return@synchronized
        val before = storage.bestand.value.zeiterfassung
        val state = if (before.evaluatePauses(now / 60000) == before) before
            else storage.aendereZeiterfassung { it.evaluatePauses(now / 60000) }
        if (leerstand != null && state.leerBeimWarten(observed)) {
            leerstand.stornieren(state, attempt, System.currentTimeMillis(), android.os.SystemClock.elapsedRealtime()) {
                manager.cancel(absicht(context))
                manager.cancel(absicht(context, alarmAction = FEIERABEND))
            }
            return@synchronized
        }
        val next = state.pauseRuns.mapNotNull { (id, run) -> run.alarm?.warningMs()?.let { id to it } }
            .minByOrNull { it.second }
        if (next == null) manager.cancel(absicht(context))
        else Erinnerung.stellen(manager, maxOf(now, next.second), absicht(context, next.first, next.second))
        val end = state.pauseRuns.mapNotNull { (id, run) ->
            run.nextEndAlarmMinute(state.entries.single { it.id == id }, now / 60000)?.let { id to it * 60000 }
        }.minByOrNull { it.second }
        if (end == null) manager.cancel(absicht(context, alarmAction = FEIERABEND))
        else Erinnerung.stellen(manager, maxOf(now, end.second), absicht(context, end.first, end.second, FEIERABEND))
    }

    fun melden(context: Context, id: String, expected: Long, now: Long = System.currentTimeMillis(),
               storage: Ablage = Ablage.hole(context)) =
        synchronized(Ablage.SCHREIBSPERRE) {
            if (expected < 0 || expected > now) return@synchronized
            var claimed = false
            storage.aendereZeiterfassung { old ->
                val state = old.evaluatePauses(now / 60000)
                val run = state.pauseRuns[id] ?: return@aendereZeiterfassung state
                val alarm = run.alarm ?: return@aendereZeiterfassung state
                if (alarm.warningMs() != expected) return@aendereZeiterfassung state
                val fired = alarm.markSignaled(alarm.minutes!!, now)
                if (fired == alarm) return@aendereZeiterfassung state
                claimed = true
                state.copy(pauseRuns = state.pauseRuns + (id to run.copy(alarm = fired)))
            }
            // The atomic encrypted save above must succeed before any audible notification.
            if (claimed) notify(context, "time-pause-$id", R.string.zeit_pause_wecksignal)
            neuStellen(context, now, storage)
        }

    fun meldenFeierabend(context: Context, id: String, expected: Long, now: Long = System.currentTimeMillis(),
                        storage: Ablage = Ablage.hole(context)) = synchronized(Ablage.SCHREIBSPERRE) {
        if (expected < 0 || expected > now) return@synchronized
        var claimed = false
        storage.aendereZeiterfassung { original ->
            val state = original.evaluatePauses(now / 60000)
            val next = state.claimEndAlarm(id, now)
            claimed = next != state
            next
        }
        if (claimed) notify(context, "time-end-$id", R.string.zeit_feierabend_signal)
        neuStellen(context, now, storage)
    }

    private fun notify(context: Context, tag: String, text: Int) {
        val manager = context.getSystemService(NotificationManager::class.java)
        if (manager.getNotificationChannel(CHANNEL) == null) manager.createNotificationChannel(
            NotificationChannel(CHANNEL, context.getString(R.string.zeit_titel), NotificationManager.IMPORTANCE_HIGH))
        val open = PendingIntent.getActivity(context, ZeitDienst.ID,
            Intent(context, MainActivity::class.java).putExtra(MainActivity.ZEIGE_ZEITERFASSUNG, true)
                .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK or Intent.FLAG_ACTIVITY_CLEAR_TOP),
            PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        manager.notify(tag, 0, Notification.Builder(context, CHANNEL)
            .setSmallIcon(R.drawable.ic_zeiterfassung)
            .setContentTitle(context.getString(R.string.zeit_titel))
            .setContentText(context.getString(text))
            .setContentIntent(open).setAutoCancel(true).setOnlyAlertOnce(true)
            .setVisibility(Notification.VISIBILITY_PRIVATE).setCategory(Notification.CATEGORY_ALARM).build())
    }
}
