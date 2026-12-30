package io.gitlab.maik3531.magnolienotes.ui

import android.app.Application
import android.os.Looper
import android.os.SystemClock
import androidx.lifecycle.Lifecycle
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.LifecycleRegistry
import java.time.Duration
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.LooperMode

@RunWith(RobolectricTestRunner::class)
@Config(application = Application::class, sdk = [34])
@LooperMode(LooperMode.Mode.PAUSED)
class MinutentaktTest {
    @Test
    fun sichtbarAuchNachPauseUndNachStoppSofortNeuAusgerichtet() {
        val owner = object : LifecycleOwner {
            override val lifecycle = LifecycleRegistry(this)
        }
        val registry = owner.lifecycle
        val main = shadowOf(Looper.getMainLooper())
        fun weiter(ms: Long) = main.idleFor(Duration.ofMillis(ms))
        val minuten = mutableListOf<Long>()
        var abfragen = 0
        val start = SystemClock.uptimeMillis()
        val job = CoroutineScope(Dispatchers.Main.immediate).launch {
            registry.minutentakt(uhr = {
                abfragen++
                59_999L + (SystemClock.uptimeMillis() - start)
            }) { minuten.add(it) }
        }
        try {
            registry.currentState = Lifecycle.State.CREATED
            assertEquals(0, abfragen)
            registry.currentState = Lifecycle.State.STARTED
            assertEquals(listOf(0L), minuten)
            registry.currentState = Lifecycle.State.RESUMED
            registry.currentState = Lifecycle.State.STARTED
            weiter(1)
            assertEquals(listOf(0L, 1L), minuten)
            registry.currentState = Lifecycle.State.CREATED
            weiter(125_000)
            assertEquals(2, abfragen)
            registry.currentState = Lifecycle.State.STARTED
            assertEquals(listOf(0L, 1L, 3L), minuten)
            weiter(54_999)
            assertEquals(3, abfragen)
            weiter(1)
            assertEquals(listOf(0L, 1L, 3L, 4L), minuten)
            assertEquals(4, abfragen)
            registry.currentState = Lifecycle.State.DESTROYED
            assertTrue(job.isCompleted)
        } finally {
            job.cancel()
        }
    }
}
