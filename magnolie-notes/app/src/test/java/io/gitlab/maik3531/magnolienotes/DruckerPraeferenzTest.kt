package io.gitlab.maik3531.magnolienotes

import android.app.Application
import android.content.Context
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], application = Application::class, manifest = Config.NONE)
class DruckerPraeferenzTest {
    @Test fun erfolg() = verify(null, null)
    @Test fun fehler() = verify(IllegalStateException("probe"), null)
    @Test fun aufraeumenUnterbrochen() = verify(null, InterruptedException("cleanup"))

    private fun verify(probeError: Throwable?, cleanupError: Throwable?) {
        val key = "only_available_wifi_printer"
        for (initial in listOf(null, true, false)) {
            val prefs = RuntimeEnvironment.getApplication()
                .getSharedPreferences("private_322_$initial", Context.MODE_PRIVATE)
            val seed = prefs.edit().putString("other", "untouched")
            if (initial == null) seed.remove(key) else seed.putBoolean(key, initial)
            assertTrue(seed.commit())
            val before = prefs.all.toMap()
            var cleaned = false
            val outcome = runCatching {
                withWifiPrinterPreference(prefs, {
                    assertEquals(true, prefs.all[key])
                    assertEquals("untouched", prefs.all["other"])
                    if (probeError != null) throw probeError
                }) {
                    cleaned = true
                    if (cleanupError != null) throw cleanupError
                }
            }
            assertTrue(cleaned)
            assertSame(probeError ?: cleanupError, outcome.exceptionOrNull())
            assertEquals(initial != null, prefs.contains(key))
            assertEquals(before, prefs.all)
        }
    }
}

private fun withWifiPrinterPreference(
    prefs: android.content.SharedPreferences, probe: () -> Unit, cleanup: () -> Unit
) {
    val key = "only_available_wifi_printer"
    fun read(): Boolean? = if (prefs.contains(key)) prefs.getBoolean(key, true) else null
    val previous = runCatching { read() }
    fun write(value: Boolean?) {
        val edit = prefs.edit()
        if (value == null) edit.remove(key) else edit.putBoolean(key, value)
        check(edit.commit()) { "Printer preference commit failed" }
        check(read() == value) { "Printer preference readback failed" }
    }
    try {
        previous.getOrThrow()
        write(true)
        probe()
    } finally {
        try {
            cleanup()
        } finally {
            val interrupted = Thread.interrupted()
            try {
                previous.onSuccess { write(it) }
            } finally {
                if (interrupted) Thread.currentThread().interrupt()
            }
        }
    }
}
