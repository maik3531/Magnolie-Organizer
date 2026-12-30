package io.gitlab.maik3531.magnolienotes.telefon

import android.app.Application
import android.net.ConnectivityManager
import android.net.NetworkCapabilities.*
import android.net.NetworkInfo
import android.net.NetworkRequest
import android.os.Build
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
@Config(sdk = [26, 30, 31, 35], manifest = Config.NONE, application = Application::class)
class TelefonWlanCallbackTest {
    private val required = listOf(NET_CAPABILITY_NOT_RESTRICTED, NET_CAPABILITY_TRUSTED, NET_CAPABILITY_NOT_VPN)

    private fun caps(vararg types: Int) = ShadowNetworkCapabilities.newInstance().also { c ->
        val shadow = shadowOf(c)
        types.forEach { shadow.addTransportType(it) }
        val defaults = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) {
            NetworkRequest.Builder().addTransportType(TRANSPORT_WIFI).build().capabilities
        } else required.toIntArray()
        defaults.forEach { shadow.addCapability(it) }
        shadow.removeCapability(NET_CAPABILITY_INTERNET)
    }

    @Test fun unmatchedNetworksNeverKeepWifiOnline() {
        val app = ApplicationProvider.getApplicationContext<Application>()
        val manager = checkNotNull(app.getSystemService(ConnectivityManager::class.java))
        val state = shadowOf(manager)
        state.clearAllNetworks()
        val events = mutableListOf<Boolean>()
        val listener = TelefonWlanCallback(manager) { events.add(it) }
        val excluded = required.mapIndexed { index, missing ->
            val network = ShadowNetwork.newInstance(240 + index)
            val incomplete = caps(TRANSPORT_WIFI)
            shadowOf(incomplete).removeCapability(missing)
            state.addNetwork(network, ShadowNetworkInfo.newInstance(NetworkInfo.DetailedState.CONNECTED,
                ConnectivityManager.TYPE_WIFI, 0, true, true))
            state.setNetworkCapabilities(network, incomplete)
            network to incomplete
        }
        listener.start()
        try {
            assertEquals(listOf(false), events)
            excluded.forEach { (network, incomplete) -> listener.onCapabilitiesChanged(network, incomplete) }
            assertEquals(listOf(false), events)
            val valid = ShadowNetwork.newInstance(250)
            listener.onAvailable(valid)
            listener.onCapabilitiesChanged(valid, caps(TRANSPORT_WIFI))
            listener.onLost(valid)
            assertEquals(listOf(false, true, false), events)
            excluded.forEach { (network, incomplete) ->
                events.clear()
                listener.onAvailable(network)
                listener.onCapabilitiesChanged(network, caps(TRANSPORT_WIFI))
                listener.onCapabilitiesChanged(network, incomplete)
                assertEquals(listOf(true, false), events)
                listener.onLost(network)
                assertEquals(listOf(true, false), events)
            }
        } finally {
            listener.close()
        }
    }

    @Test fun onlyPureWifiAndNoDeliveryAfterClose() {
        val app = ApplicationProvider.getApplicationContext<Application>()
        val manager = checkNotNull(app.getSystemService(ConnectivityManager::class.java))
        val network = ShadowNetwork.newInstance(237)
        val events = mutableListOf<Boolean>()
        val listener = TelefonWlanCallback(manager) { events.add(it) }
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
