package io.gitlab.maik3531.magnolienotes.netz

import android.os.Looper
import androidx.activity.result.contract.ActivityResultContracts
import androidx.lifecycle.Lifecycle
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config

// Only the Activity's LAN prompt fragment is used. It runs with a synthetic
// launcher, foreground state and OS-grant reader; no native permission request.
private open class Shell691 {
    class State { var currentState = Lifecycle.State.RESUMED }
    val lifecycle = State()
    var isFinishing = false
    var isDestroyed = false
    var launches = 0
    var hints = 0
    var onLaunch: () -> Unit = {}
    lateinit var reply: (Boolean) -> Unit
    inner class Grant {
        val RECHT = "android.permission.ACCESS_LOCAL_NETWORK"
        val WARTET = "waiting"
        var permission = false
        var required = true
        fun erlaubt() = permission || !required
        fun erforderlich() = required
    }
    val LanFreigabe = Grant()
    inner class Toasts {
        val LENGTH_LONG = 1
        fun makeText(host: Shell691, message: String, duration: Int): Toasts {
            check(host === this@Shell691 && message == "waiting" && duration == LENGTH_LONG)
            return this
        }
        fun show() { hints++ }
    }
    val Toast = Toasts()
    inner class Registry {
        fun register(key: String, host: Shell691, contract: ActivityResultContracts.RequestPermission,
                     callback: (Boolean) -> Unit): Registry {
            check(host === this@Shell691 && key == "notes-lan-permission")
            reply = callback
            return this
        }
        fun launch(permission: String) {
            check(permission == LanFreigabe.RECHT)
            launches++
            onLaunch()
        }
    }
    val activityResultRegistry = Registry()
}

private class Earlier691 : Shell691() {
    private val lanAnfrage = LanAnfrage()
    // A stable explicit key does not change the other permission hosts' keys.
    // Registration before STARTED also drains restored OS results before a new
    // RESUMED user action. No request/consent/action is restored from a Bundle.
    private val lanFreigabe = activityResultRegistry.register(
        "notes-lan-permission", this, ActivityResultContracts.RequestPermission()
    ) { _ ->
        // Never trust the result Boolean or replay a captured peer/source action.
        if (lanAnfrage.antwort(lanSichtbar()) { LanFreigabe.erlaubt() }) {
            Toast.makeText(this, LanFreigabe.WARTET, Toast.LENGTH_LONG).show()
        }
    }

    private fun lanSichtbar(): Boolean =
        android.os.Looper.myLooper() == android.os.Looper.getMainLooper() &&
            !isFinishing && !isDestroyed &&
            lifecycle.currentState.isAtLeast(androidx.lifecycle.Lifecycle.State.RESUMED)

    internal fun lanEinrichten(): Boolean {
        val entscheidung = lanAnfrage.einrichten(lanSichtbar(), LanFreigabe.erforderlich()) {
            LanFreigabe.erlaubt()
        }
        if (entscheidung.art == LanAnfrage.Art.ERLAUBT) return true
        if (entscheidung.art == LanAnfrage.Art.ANFRAGEN) {
            try { lanFreigabe.launch(LanFreigabe.RECHT) }
            catch (_: RuntimeException) {
                // The Activity can stop or lose its launcher before dispatch.
                // A failed launch must not permanently poison the request slot.
                lanAnfrage.startFehlgeschlagen(entscheidung.ticket)
            }
        }
        if (lanSichtbar()) Toast.makeText(this, LanFreigabe.WARTET, Toast.LENGTH_LONG).show()
        return false
    }
}

private class Current691 : Shell691() {
    private val lanAnfrage = LanAnfrage()
    // A stable explicit key does not change the other permission hosts' keys.
    // Registration before STARTED also drains restored OS results before a new
    // RESUMED user action. No request/consent/action is restored from a Bundle.
    private val lanFreigabe = activityResultRegistry.register(
        "notes-lan-permission", this, ActivityResultContracts.RequestPermission()
    ) { _ ->
        // Never trust the result Boolean or replay a captured peer/source action.
        if (lanAnfrage.antwort(lanSichtbar()) { LanFreigabe.erlaubt() }) {
            Toast.makeText(this, LanFreigabe.WARTET, Toast.LENGTH_LONG).show()
        }
    }

    private fun lanSichtbar(): Boolean =
        android.os.Looper.myLooper() == android.os.Looper.getMainLooper() &&
            !isFinishing && !isDestroyed &&
            lifecycle.currentState.isAtLeast(androidx.lifecycle.Lifecycle.State.RESUMED)

    internal fun lanEinrichten(): Boolean {
        val entscheidung = lanAnfrage.einrichten(lanSichtbar(), LanFreigabe.erforderlich()) {
            LanFreigabe.erlaubt()
        }
        if (entscheidung.art == LanAnfrage.Art.ERLAUBT) return true
        if (entscheidung.art != LanAnfrage.Art.ANFRAGEN) return false
        try {
            lanFreigabe.launch(LanFreigabe.RECHT)
            return false
        } catch (_: RuntimeException) {
            // A synchronous result may already have consumed this ticket.
            if (lanAnfrage.startFehlgeschlagen(entscheidung.ticket) && lanSichtbar()) {
                Toast.makeText(this, LanFreigabe.WARTET, Toast.LENGTH_LONG).show()
            }
            return false
        }
    }
    fun stop() { lanAnfrage.unterbrechen() }
    fun close() { lanAnfrage.close() }
}

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35])
class LanPrompt691Test {
    @Test fun previousHintWasPrematureAndCouldBeDuplicated() {
        assertSame(Looper.getMainLooper(), Looper.myLooper())
        Earlier691().run {
            assertFalse(lanEinrichten())
            assertEquals(1, hints)
            reply(false)
            assertEquals(2, hints)
        }
        Earlier691().run {
            onLaunch = { reply(false) }
            assertFalse(lanEinrichten())
            assertEquals(2, hints)
        }
    }
    @Test fun pendingPromptIsSilentEvenAfterRepeatedTap() = Current691().run {
        repeat(3) { assertFalse(lanEinrichten()) }
        assertEquals(1, launches)
        assertEquals(0, hints)
        reply(true) // Boolean is not authority: grant is still absent.
        assertEquals(1, hints)
        assertFalse(lanEinrichten())
        assertEquals(2, launches)
        assertEquals(1, hints)
    }
    @Test fun grantedRequiresNewExplicitAction() = Current691().run {
        assertFalse(lanEinrichten())
        LanFreigabe.permission = true
        reply(false)
        assertEquals(0, hints)
        assertTrue(lanEinrichten())
        assertEquals(1, launches)
    }
    @Test fun synchronousDenialShowsOnlyOnce() = Current691().run {
        onLaunch = { reply(false) }
        assertFalse(lanEinrichten())
        assertEquals(1, hints)
        assertEquals(1, launches)
    }
    @Test fun synchronousGrantShowsNothing() = Current691().run {
        onLaunch = { LanFreigabe.permission = true; reply(true) }
        assertFalse(lanEinrichten())
        assertEquals(0, hints)
        assertTrue(lanEinrichten())
        assertEquals(1, launches)
    }
    @Test fun completedLaunchDoesNotAlsoReportFailure() {
        for (allowed in listOf(false, true)) Current691().run {
            onLaunch = {
                LanFreigabe.permission = allowed
                reply(allowed)
                throw IllegalStateException()
            }
            assertFalse(lanEinrichten())
            assertEquals(if (allowed) 0 else 1, hints)
            assertEquals(1, launches)
        }
    }
    @Test fun visibleFailedLaunchCanBeRetried() = Current691().run {
        onLaunch = { throw IllegalStateException() }
        assertFalse(lanEinrichten())
        assertEquals(1, hints)
        onLaunch = {}
        assertFalse(lanEinrichten())
        assertEquals(1, hints)
        assertEquals(2, launches)
    }
    @Test fun noPromptOrHintForExistingGrantOrOlderTarget() {
        for (required in listOf(false, true)) Current691().run {
            LanFreigabe.required = required
            LanFreigabe.permission = required
            assertTrue(lanEinrichten())
            assertEquals(0, launches)
            assertEquals(0, hints)
        }
    }
    @Test fun stopCloseOrHiddenStateSilenceLateDenial() {
        repeat(5) { mode ->
            Current691().run {
                assertFalse(lanEinrichten())
                when (mode) {
                    0 -> stop()
                    1 -> close()
                    2 -> isFinishing = true
                    3 -> isDestroyed = true
                    else -> lifecycle.currentState = Lifecycle.State.STARTED
                }
                reply(false)
                assertEquals(1, launches)
                assertEquals(0, hints)
            }
        }
    }
    @Test fun hiddenSetupDoesNotRequest() = Current691().run {
        lifecycle.currentState = Lifecycle.State.STARTED
        assertFalse(lanEinrichten())
        assertEquals(0, launches)
        assertEquals(0, hints)
    }
}
