package io.gitlab.maik3531.magnolienotes.ui

import android.app.Application
import android.content.Context
import android.content.ContextWrapper
import android.net.ConnectivityManager
import android.net.ConnectivityManager.NetworkCallback
import android.net.Network
import android.net.NetworkCapabilities.*
import android.net.NetworkInfo
import android.net.NetworkRequest
import android.net.nsd.NsdManager
import android.os.Build
import android.os.Looper
import androidx.compose.runtime.mutableStateOf
import androidx.lifecycle.Lifecycle.State
import androidx.lifecycle.LifecycleOwner
import androidx.lifecycle.LifecycleRegistry
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.Implementation
import org.robolectric.annotation.Implements
import org.robolectric.annotation.LooperMode
import org.robolectric.shadow.api.Shadow
import org.robolectric.shadows.ShadowNetwork
import org.robolectric.shadows.ShadowNetworkCapabilities
import org.robolectric.shadows.ShadowNetworkInfo

@Implements(ConnectivityManager::class)
class DruckSnapshotFailure {
    val registered = mutableListOf<NetworkCallback>()
    val removed = mutableListOf<NetworkCallback>()

    @Implementation
    fun registerNetworkCallback(request: NetworkRequest, callback: NetworkCallback) {
        registered += callback
    }

    @Implementation
    fun getAllNetworks(): Array<Network> = throw SecurityException("snapshot")

    @Implementation
    fun unregisterNetworkCallback(callback: NetworkCallback) {
        removed += callback
    }
}

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [26, 30, 31, 35], manifest = Config.NONE, application = Application::class,
    shadows = [PrinterNsdShadow::class])
@LooperMode(LooperMode.Mode.PAUSED)
@Suppress("DEPRECATION")
class DruckWlanIntegrationTest {
    private val app = ApplicationProvider.getApplicationContext<Application>()
    private val manager = checkNotNull(app.getSystemService(ConnectivityManager::class.java))
    private val service = Shadow.newInstanceOf(NsdManager::class.java)
    private val nsd: PrinterNsdShadow = Shadow.extract(service)
    private val context = object : ContextWrapper(app) {
        override fun getApplicationContext(): Context = this
        override fun getSystemService(name: String): Any? = when (name) {
            Context.NSD_SERVICE -> service
            Context.CONNECTIVITY_SERVICE -> manager
            else -> super.getSystemService(name)
        }
    }
    private val owner = object : LifecycleOwner {
        override val lifecycle = LifecycleRegistry(this)
    }
    private val visible = mutableStateOf(false)
    private fun idle() = shadowOf(Looper.getMainLooper()).idle()
    private fun move(state: State) {
        owner.lifecycle.currentState = state
        idle()
    }

    private fun observe(block: () -> Unit) {
        move(State.STARTED)
        val job = CoroutineScope(Dispatchers.Main.immediate).launch {
            owner.lifecycle.beobachteDrucker(context, visible)
        }
        try {
            idle()
            block()
        } finally {
            job.cancel()
            idle()
            assertTrue(job.isCompleted)
        }
    }

    private fun wifi(vararg extra: Int) = ShadowNetworkCapabilities.newInstance().also { caps ->
        val shadow = shadowOf(caps)
        shadow.addTransportType(TRANSPORT_WIFI)
        extra.forEach { shadow.addTransportType(it) }
        val required = if (Build.VERSION.SDK_INT >= 31) {
            NetworkRequest.Builder().addTransportType(TRANSPORT_WIFI).build().capabilities
        } else intArrayOf(NET_CAPABILITY_NOT_RESTRICTED, NET_CAPABILITY_TRUSTED, NET_CAPABILITY_NOT_VPN)
        required.forEach { shadow.addCapability(it) }
        shadow.removeCapability(NET_CAPABILITY_INTERNET)
    }

    @Test fun existingLocalWifiPauseResumeAndDisposal() {
        val state = shadowOf(manager)
        state.clearAllNetworks()
        val a = ShadowNetwork.newInstance(211)
        state.addNetwork(a, ShadowNetworkInfo.newInstance(NetworkInfo.DetailedState.CONNECTED,
            ConnectivityManager.TYPE_WIFI, 0, true, true))
        state.setNetworkCapabilities(a, wifi())
        observe {
            assertTrue(state.networkCallbacks.isEmpty())
            move(State.RESUMED)
            val old = state.networkCallbacks.single()
            assertEquals(2, nsd.discoveries.size)
            visible.value = true // Simulate the displayed result without resolving or probing.
            move(State.STARTED)
            assertFalse(visible.value)
            assertTrue(state.networkCallbacks.isEmpty())
            assertEquals(nsd.discoveries.map { it.listener }, nsd.stopped)
            move(State.RESUMED)
            val next = state.networkCallbacks.single()
            assertNotSame(old, next)
            old.onLost(a)
            old.onCapabilitiesChanged(a, wifi())
            idle()
            assertEquals(4, nsd.discoveries.size)
            assertEquals(2, nsd.stopped.size)
        }
        assertTrue(state.networkCallbacks.isEmpty())
        assertEquals(nsd.discoveries.map { it.listener }, nsd.stopped)
    }

    @Test fun capabilitiesGateOneSearchAcrossTwoNetworksAndRestartAfterLastLoss() {
        val state = shadowOf(manager)
        state.clearAllNetworks()
        val a = ShadowNetwork.newInstance(212)
        val b = ShadowNetwork.newInstance(213)
        observe {
            move(State.RESUMED)
            val cb = state.networkCallbacks.single()
            cb.onAvailable(a)
            idle()
            assertTrue(nsd.discoveries.isEmpty())
            for (other in listOf(TRANSPORT_CELLULAR, TRANSPORT_VPN)) {
                cb.onCapabilitiesChanged(a, wifi(other))
                idle()
                assertTrue(nsd.discoveries.isEmpty())
            }
            cb.onCapabilitiesChanged(a, wifi())
            idle()
            assertEquals(2, nsd.discoveries.size)
            cb.onCapabilitiesChanged(b, wifi())
            idle()
            cb.onLost(a)
            idle()
            assertEquals(2, nsd.discoveries.size)
            assertTrue(nsd.stopped.isEmpty())
            visible.value = true
            cb.onCapabilitiesChanged(b, wifi(TRANSPORT_CELLULAR))
            idle()
            assertFalse(visible.value)
            assertEquals(nsd.discoveries.map { it.listener }, nsd.stopped)
            cb.onCapabilitiesChanged(b, wifi())
            idle()
            assertEquals(4, nsd.discoveries.size)
            val local = wifi()
            // Both reports arrive before the main looper can collect either one.
            kotlin.concurrent.thread {
                cb.onLost(b)
                cb.onCapabilitiesChanged(b, local)
            }.join()
            assertEquals(2, nsd.stopped.size)
            assertEquals(4, nsd.discoveries.size)
            idle()
            assertEquals(4, nsd.stopped.size)
            assertEquals(6, nsd.discoveries.size)
        }
        assertTrue(state.networkCallbacks.isEmpty())
        assertEquals(nsd.discoveries.map { it.listener }, nsd.stopped)
    }

    @Test
    @Config(shadows = [PrinterNsdShadow::class, DruckSnapshotFailure::class])
    fun snapshotFailureAfterRegistrationUnregistersImmediately() {
        val failure: DruckSnapshotFailure = Shadow.extract(manager)
        observe {
            move(State.RESUMED)
            assertEquals(1, failure.registered.size)
            assertEquals(failure.registered, failure.removed)
            failure.registered.single().onCapabilitiesChanged(ShadowNetwork.newInstance(214), wifi())
            idle()
            assertTrue(nsd.discoveries.isEmpty())
            assertFalse(visible.value)
        }
        assertEquals(failure.registered, failure.removed)
    }
}
