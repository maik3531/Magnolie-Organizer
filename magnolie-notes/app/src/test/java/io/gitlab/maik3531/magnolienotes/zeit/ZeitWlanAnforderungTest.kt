package io.gitlab.maik3531.magnolienotes.zeit

import io.gitlab.maik3531.magnolienotes.daten.ZeitWlanAutomatik
import io.gitlab.maik3531.magnolienotes.daten.Zeiteintrag
import io.gitlab.maik3531.magnolienotes.daten.ZeiterfassungStand
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ZeitWlanAnforderungTest {
    private val now = 1_800_000_000_000L
    private val wifi = ZeitWlanAutomatik(enabled = true, ssid = "Synthetic A")
    private val state = ZeiterfassungStand(enabled = true, wifi = wifi)

    private fun request(vararg ages: Long, current: ZeiterfassungStand = state): Boolean =
        current.shouldRequestWifiScan(wifi.ssid, ages.mapIndexed { index, age ->
            ZeitWlanScan.Observation("Synthetic B$index", now - age)
        }, now)

    @Test fun recentResultsAvoidImmediateRequestEvenWithoutSelectedNetwork() {
        assertFalse(request(0))
        assertFalse(request(90_000, 5_000))
        assertTrue(request(5_001))
        assertTrue(request(120_000))
        assertTrue(request(-1))
        assertTrue(request())
    }

    @Test fun rechecksCurrentChoiceAndBothSwitches() {
        assertFalse(request(current = state.copy(enabled = false)))
        assertFalse(request(current = state.copy(wifi = wifi.copy(enabled = false))))
        assertFalse(request(current = state.copy(wifi = wifi.copy(ssid = "Synthetic C"))))
    }

    @Test fun runningEntryPreventsRequestEvenWithNoResults() {
        val entry = Zeiteintrag(id = "00000000-0000-4000-8000-000000000001",
            startMinute = now / 60_000, zone = "UTC", modifiedMs = now)
        assertFalse(request(current = state.copy(entries = listOf(entry))))
        assertTrue(request(current = state.copy(entries = listOf(entry.copy(endMinute = entry.startMinute)))))
    }

    @Test fun cooldownExcludesEarlierObservations() {
        assertFalse(request(current = state.copy(wifi = wifi.copy(blockedUntilMs = now + 1))))
        val unblocked = state.copy(wifi = wifi.copy(blockedUntilMs = now))
        assertTrue(request(1, current = unblocked))
        assertFalse(request(0, current = unblocked))
    }
}
