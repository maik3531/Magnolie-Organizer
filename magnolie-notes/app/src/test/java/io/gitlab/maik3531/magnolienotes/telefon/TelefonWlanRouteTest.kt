package io.gitlab.maik3531.magnolienotes.telefon

import android.app.Application
import android.content.Context
import android.net.ConnectivityManager
import android.net.IpPrefix
import android.net.LinkAddress
import android.net.LinkProperties
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkInfo
import android.net.RouteInfo
import android.net.nsd.NsdServiceInfo
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.Implementation
import org.robolectric.annotation.Implements
import org.robolectric.shadows.ShadowNetwork
import org.robolectric.shadows.ShadowNetworkCapabilities
import org.robolectric.shadows.ShadowNetworkInfo
import org.robolectric.util.ReflectionHelpers
import java.io.IOException
import java.net.InetAddress
import java.net.Socket

@Implements(Network::class)
class TelefonWlanNetworkShadow : ShadowNetwork() {
    val lookups = mutableListOf<String>()

    @Implementation
    protected fun getAllByName(host: String): Array<InetAddress> {
        lookups.add(host)
        // The JVM has no Android netd. Use only a documentation address from this fixture.
        check(host == "192.0.2.8")
        return arrayOf(InetAddress.getByAddress(byteArrayOf(192.toByte(), 0, 2, 8)))
    }
}

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], manifest = Config.NONE, application = Application::class, shadows = [TelefonWlanNetworkShadow::class])
class TelefonWlanRouteTest {
    private val context = ApplicationProvider.getApplicationContext<Context>()
    private val connectivity = context.getSystemService(ConnectivityManager::class.java)
    private val state = shadowOf(connectivity)
    private val wifi = ShadowNetwork.newInstance(237)
    private val address = "192.0.2.8"
    private val local = address("192.0.2.4")
    private val direct = route("192.0.2.0", 24)
    private val defaultGateway = route("0.0.0.0", 0, "192.0.2.1")

    @Test fun socketBindsToTheLocalWifiInsteadOfTheCellularDefaultAndClosesOnRouteLoss() {
        state.setActiveNetworkInfo(info(ConnectivityManager.TYPE_MOBILE))
        val cellular = checkNotNull(connectivity.activeNetwork)
        state.setNetworkCapabilities(cellular, capabilities(NetworkCapabilities.TRANSPORT_CELLULAR))
        state.setLinkProperties(cellular, link(direct))
        addWifi(link(direct, defaultGateway))

        val route = TelefonWlanRoute.find(context, address, local)
        assertEquals(wifi, route.network)
        assertEquals(address(address), route.address)
        assertEquals(listOf(address), (shadowOf(wifi) as TelefonWlanNetworkShadow).lookups)
        assertTrue((shadowOf(cellular) as TelefonWlanNetworkShadow).lookups.isEmpty())
        Socket().use { socket ->
            val watch = route.bind(socket)
            assertTrue(shadowOf(wifi).isSocketBound(socket))
            assertFalse(shadowOf(cellular).isSocketBound(socket))
            val callback = state.networkCallbacks.single()
            callback.onLost(cellular)
            assertFalse(socket.isClosed)
            callback.onLinkPropertiesChanged(wifi, link(defaultGateway))
            assertTrue(socket.isClosed)
            watch.close()
            watch.close()
            assertTrue(state.networkCallbacks.isEmpty())
        }
    }

    @Test fun wifiDefaultAndGatewayRoutesDoNotAuthorizeAPhoneTransport() {
        addWifi(link(defaultGateway))
        assertThrows(IOException::class.java) { TelefonWlanRoute.find(context, address, null) }
        state.setLinkProperties(wifi, link(direct, route(address, 32, "192.0.2.1")))
        assertThrows(IOException::class.java) { TelefonWlanRoute.find(context, address, null) }
        state.setLinkProperties(wifi, link(direct))
        assertThrows(IOException::class.java) { TelefonWlanRoute.find(context, address, address("192.0.2.5")) }
    }

    @Test fun aChangedOrVpnNetworkCannotReuseTheWifiRoute() {
        addWifi(link(direct))
        val route = TelefonWlanRoute.find(context, address, null)
        state.setNetworkCapabilities(wifi, capabilities(NetworkCapabilities.TRANSPORT_VPN, NetworkCapabilities.TRANSPORT_WIFI))
        assertThrows(IOException::class.java) { TelefonWlanRoute.find(context, address, null) }
        Socket().use { socket ->
            assertThrows(IOException::class.java) { route.bind(socket) }
            assertFalse(socket.isConnected)
        }
        assertTrue(state.networkCallbacks.isEmpty())
    }

    @Suppress("DEPRECATION")
    @Test fun aResolvedDesktopKeepsItsOwnWifiEvenWhenAnotherWifiHasTheSameRoute() {
        state.setActiveNetworkInfo(info(ConnectivityManager.TYPE_WIFI))
        val preferred = checkNotNull(connectivity.activeNetwork)
        assertNotEquals(wifi, preferred)
        state.setNetworkCapabilities(preferred, capabilities(NetworkCapabilities.TRANSPORT_WIFI))
        state.setLinkProperties(preferred, link(direct))
        addWifi(link(direct))
        val peer = "11111111-1111-4111-8111-111111111111"
        fun service(on: Network?) = NsdServiceInfo().apply {
            host = address(address)
            port = TelefonParameter.PORT
            network = on
            setAttribute("v", "1")
            setAttribute("role", "desktop")
            setAttribute("id", peer)
        }
        val announcement = service(wifi)
        val desktop = requireNotNull(TelefonEntdeckung.resolvedDesktop(announcement, service(wifi), peer))
        assertEquals(wifi, desktop.network)
        assertEquals(wifi, TelefonEntdeckung.resolvedDesktop(announcement, service(null), peer)?.network)
        assertNull(TelefonEntdeckung.resolvedDesktop(announcement, service(preferred), peer))
        assertNull(TelefonEntdeckung.resolvedDesktop(announcement, service(wifi), "other"))

        assertEquals(preferred, TelefonWlanRoute.find(context, desktop.host, null).network)
        val discovered = TelefonWlanRoute.find(context, desktop.host, null, desktop.network)
        assertEquals(wifi, discovered.network)
        Socket().use { socket ->
            discovered.bind(socket).use {
                assertTrue(shadowOf(wifi).isSocketBound(socket))
                assertFalse(shadowOf(preferred).isSocketBound(socket))
            }
        }
        state.setLinkProperties(wifi, link(defaultGateway))
        assertThrows(IOException::class.java) { TelefonWlanRoute.find(context, desktop.host, null, desktop.network) }
        assertEquals(preferred, TelefonWlanRoute.find(context, desktop.host, null).network)
    }

    private fun addWifi(link: LinkProperties) {
        state.addNetwork(wifi, info(ConnectivityManager.TYPE_WIFI))
        state.setNetworkCapabilities(wifi, capabilities(NetworkCapabilities.TRANSPORT_WIFI))
        state.setLinkProperties(wifi, link)
    }

    private fun address(value: String) = InetAddress.getByName(value)

    private fun info(type: Int) = ShadowNetworkInfo.newInstance(NetworkInfo.DetailedState.CONNECTED, type, 0, true, true)

    private fun capabilities(vararg types: Int) = ShadowNetworkCapabilities.newInstance().also { caps ->
        types.forEach { shadowOf(caps).addTransportType(it) }
    }

    private fun link(vararg routes: RouteInfo) = LinkProperties().apply {
        interfaceName = "wlan0"
        setLinkAddresses(listOf(ReflectionHelpers.callConstructor(LinkAddress::class.java,
            ReflectionHelpers.ClassParameter.from(String::class.java, "192.0.2.4/24"))))
        routes.forEach { addRoute(it) }
    }

    private fun route(prefix: String, bits: Int, gateway: String? = null): RouteInfo {
        val destination = IpPrefix(address(prefix), bits)
        return ReflectionHelpers.callConstructor(RouteInfo::class.java,
            ReflectionHelpers.ClassParameter.from(IpPrefix::class.java, destination),
            ReflectionHelpers.ClassParameter.from(InetAddress::class.java, gateway?.let(::address)),
            ReflectionHelpers.ClassParameter.from(String::class.java, "wlan0"))
    }
}
