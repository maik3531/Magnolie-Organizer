package io.gitlab.maik3531.magnolienotes.journal

import android.app.Application
import androidx.test.core.app.ApplicationProvider
import androidx.work.Configuration
import androidx.work.ExistingPeriodicWorkPolicy
import androidx.work.PeriodicWorkRequestBuilder
import androidx.work.WorkInfo
import androidx.work.WorkManager
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.util.concurrent.TimeUnit

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [26, 35], manifest = Config.NONE, application = Application::class)
class JournalMigrationTest {
    @Test fun alterAuftragWirdOhneDuplikatUmgeplant() {
        val app = ApplicationProvider.getApplicationContext<Application>()
        val prefs = app.getSharedPreferences("wiederherstellungsjournal", 0)
        val name = "magnolie-journal-due"
        val vorher = System.currentTimeMillis() - TimeUnit.HOURS.toMillis(2)
        assertTrue(prefs.edit().putLong("last", vorher).commit())
        if (!WorkManager.isInitialized()) WorkManager.initialize(app, Configuration.Builder().build())
        val work = WorkManager.getInstance(app)
        fun liste() = work.getWorkInfosForUniqueWork(name).get(10, TimeUnit.SECONDS)
        assertTrue(liste().isEmpty())
        // Der alte Kurzauftrag steht noch aus, ohne den Worker im Test selbst zu starten.
        val alt = PeriodicWorkRequestBuilder<JournalWorker>(15, TimeUnit.MINUTES)
            .setInitialDelay(15, TimeUnit.MINUTES).build()
        work.enqueueUniquePeriodicWork(name, ExistingPeriodicWorkPolicy.UPDATE, alt)
            .result.get(10, TimeUnit.SECONDS)
        val start = liste().single()
        assertEquals(alt.id, start.id)
        assertEquals(900_000L, requireNotNull(start.periodicityInfo).repeatIntervalMillis)
        val journal = AndroidJournal.hole(app)
        fun pruefen(generation: Int, stunden: Long, seit: Long) {
            val info = liste().single()
            val dauer = TimeUnit.HOURS.toMillis(stunden)
            assertEquals(alt.id, info.id)
            assertEquals(WorkInfo.State.ENQUEUED, info.state)
            assertEquals(start.generation + generation, info.generation)
            assertEquals(dauer, requireNotNull(info.periodicityInfo).repeatIntervalMillis)
            assertEquals(seit + dauer, info.nextScheduleTimeMillis)
            assertEquals(0, info.runAttemptCount)
        }
        try {
            journal.aktivieren()
            pruefen(1, 168, vorher)
            journal.intervalSetzen(JournalIntervall.ZWOELF_STUNDEN)
            pruefen(2, 12, vorher)
            journal.intervalSetzen(JournalIntervall.SECHS_STUNDEN)
            pruefen(3, 6, vorher)
            // Nur den Zeitstempel einer zwischenzeitlichen Sicherung nachstellen.
            val neuerStand = vorher + 3_600_000L
            assertTrue(prefs.edit().putLong("last", neuerStand).commit())
            journal.workerLauf()
            pruefen(4, 6, neuerStand)
            journal.intervalSetzen(JournalIntervall.TAEGLICH)
            pruefen(5, 24, neuerStand)
            journal.intervalSetzen(JournalIntervall.AUS)
            assertEquals(WorkInfo.State.CANCELLED, liste().single().state)
            journal.workerLauf()
            assertTrue(liste().none { !it.state.isFinished })
            assertEquals(neuerStand, prefs.getLong("last", -1L))
            assertTrue(journal.state.value.entries.isEmpty())
        } finally {
            work.cancelUniqueWork(name).result.get(10, TimeUnit.SECONDS)
        }
    }
}
