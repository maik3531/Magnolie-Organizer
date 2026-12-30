package io.gitlab.maik3531.magnolienotes.telefon

import android.app.Application
import android.net.ConnectivityManager
import android.net.NetworkCapabilities.*
import android.net.NetworkInfo
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.assertEquals
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowNetwork
import org.robolectric.shadows.ShadowNetworkCapabilities
import org.robolectric.shadows.ShadowNetworkInfo

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], manifest = Config.NONE, application = Application::class)
class TelefonWlanCallbackTest {
    @Test fun onlyPureWifiAndNoDeliveryAfterClose() {
        val app = ApplicationProvider.getApplicationContext<Application>()
        val manager = checkNotNull(app.getSystemService(ConnectivityManager::class.java))
        val network = ShadowNetwork.newInstance(237)
        val events = mutableListOf<Boolean>()
        val listener = TelefonWlanCallback(manager) { events.add(it) }
        fun caps(vararg types: Int) = ShadowNetworkCapabilities.newInstance().also { c ->
            types.forEach { shadowOf(c).addTransportType(it) }
        }
        val state = shadowOf(manager)
        state.clearAllNetworks()
        state.addNetwork(network, ShadowNetworkInfo.newInstance(NetworkInfo.DetailedState.CONNECTED,
            ConnectivityManager.TYPE_WIFI, 0, true, true))
        state.setNetworkCapabilities(network, caps(TRANSPORT_WIFI))
        listener.start()
        assertEquals(listOf(true), events)
        listener.onAvailable(ShadowNetwork.newInstance(239))
        listener.onCapabilitiesChanged(network, caps(TRANSPORT_WIFI, TRANSPORT_VPN))
        listener.onCapabilitiesChanged(network, caps(TRANSPORT_WIFI))
        listener.onCapabilitiesChanged(network, caps(TRANSPORT_WIFI, TRANSPORT_CELLULAR))
        listener.onCapabilitiesChanged(network, caps(TRANSPORT_WIFI))
        listener.close()
        listener.onLost(network)
        listener.onCapabilitiesChanged(ShadowNetwork.newInstance(238), caps(TRANSPORT_WIFI))
        assertEquals(listOf(true, false, true, false, true), events)
    }
}
