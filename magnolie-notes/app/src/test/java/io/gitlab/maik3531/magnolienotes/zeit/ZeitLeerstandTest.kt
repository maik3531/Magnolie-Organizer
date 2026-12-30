package io.gitlab.maik3531.magnolienotes.zeit

import io.gitlab.maik3531.magnolienotes.daten.*
import org.junit.Assert.*
import org.junit.Test
import java.io.IOException

class ZeitLeerstandTest {
    private val state = ZeiterfassungStand(enabled = true, wifi = ZeitWlanAutomatik(enabled = true, ssid = "A"))
    private val job = ZeitLeerstand()
    private var calls = 0

    private fun tick(n: Long, ms: Long, wall: Long = ms, current: ZeiterfassungStand = state) =
        job.stornieren(current, n, wall, ms) { calls++ }

    @Test fun onlyCurrentIdleSnapshotQualifies() {
        assertTrue(state.leerBeimWarten(state))
        assertFalse(state.leerBeimWarten(state.copy()))
        assertFalse(state.leerBeimWarten(null))
        val entry = Zeiteintrag(id = "00000000-0000-4000-8000-000000000001",
            startMinute = 1, zone = "UTC", modifiedMs = 60000L)
        val active = state.copy(entries = listOf(entry))
        assertFalse(active.leerBeimWarten(active))
        val runs = state.copy(pauseRuns = mapOf(entry.id to ZeitPausenlauf()))
        assertFalse(runs.leerBeimWarten(runs))
    }

    @Test fun scansAndMinutesDoNotExtendDeadline() {
        tick(1, 0); tick(2, 10); tick(3, 60_000); tick(4, 299_999)
        assertEquals(1, calls)
        tick(5, 300_000)
        assertEquals(2, calls)
        ZeitLeerstand().stornieren(state, 6, 300_001, 300_001) { calls++ }
        assertEquals(3, calls)
    }

    @Test fun interveningAttemptNewSnapshotAndClockStepsForceCancellation() {
        tick(1, 100)
        tick(3, 101) // external schedule, active path or missing manager at attempt 2
        tick(4, 102, 90)
        tick(5, 103, 200)
        tick(6, 104, 201, state.copy())
        assertEquals(5, calls)
    }

    @Test fun failedCancellationAndIoRetry() {
        tick(1, 0)
        try {
            job.stornieren(state, 3, 1, 1) { throw IOException() }
            fail()
        } catch (_: IOException) { }
        tick(4, 2)
        job.verwerfen()
        tick(5, 3)
        assertEquals(3, calls)
    }
}
