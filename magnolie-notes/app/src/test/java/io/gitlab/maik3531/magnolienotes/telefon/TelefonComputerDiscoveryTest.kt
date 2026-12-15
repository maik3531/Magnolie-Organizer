package io.gitlab.maik3531.magnolienotes.telefon

import android.app.Application
import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.Implementation
import org.robolectric.annotation.Implements
import java.net.InetAddress

@Implements(NsdManager::class)
class ComputerDiscoveryShadow {
    companion object {
        var services = emptyList<NsdServiceInfo>()
        var lostBeforeResolution = emptySet<NsdServiceInfo>()
        var lostAfterResolution = emptySet<NsdServiceInfo>()
        var stops = 0
    }
    private lateinit var discovery: NsdManager.DiscoveryListener
    @Implementation fun discoverServices(type: String, protocol: Int, listener: NsdManager.DiscoveryListener) {
        discovery = listener
        services.forEach { listener.onServiceFound(it) }
    }
    @Implementation fun resolveService(service: NsdServiceInfo, listener: NsdManager.ResolveListener) {
        if (service in lostBeforeResolution) discovery.onServiceLost(service)
        listener.onServiceResolved(service)
        if (service in lostAfterResolution) discovery.onServiceLost(service)
    }
    @Implementation fun stopServiceDiscovery(listener: NsdManager.DiscoveryListener) { stops++ }
}

@RunWith(RobolectricTestRunner::class)
@Config(manifest = Config.NONE, application = Application::class, shadows = [ComputerDiscoveryShadow::class])
class TelefonComputerDiscoveryTest {
    @Test fun reconnectDiscoveryOnlyFindsTheSelectedComputerAndKeepsInvitationsSeparate() {
        val home = "11111111-1111-4111-8111-111111111111"
        val office = "22222222-2222-4222-8222-222222222222"
        val unknown = "33333333-3333-4333-8333-333333333333"
        ComputerDiscoveryShadow.services = listOf(service(office, false), service(unknown, true), service(home, false))
        ComputerDiscoveryShadow.stops = 0
        try {
            val context = ApplicationProvider.getApplicationContext<Context>()
            assertEquals(listOf(home), TelefonEntdeckung.suchen(context, waitMs = 1, peerId = home).map { it.deviceId })
            assertEquals(listOf(unknown), TelefonEntdeckung.suchen(context, waitMs = 1).map { it.deviceId })
            ComputerDiscoveryShadow.services = listOf(service(office, false), service(unknown, true))
            assertTrue(TelefonEntdeckung.suchen(context, waitMs = 1, peerId = home).isEmpty())
            assertEquals(listOf(office), TelefonEntdeckung.suchen(context, waitMs = 1, peerId = office).map { it.deviceId })
            assertEquals(4, ComputerDiscoveryShadow.stops)
        } finally { ComputerDiscoveryShadow.services = emptyList() }
    }

    @Test fun lostAnnouncementsCannotSupplyAnAddressBeforeOrAfterResolution() {
        val peer = "11111111-1111-4111-8111-111111111111"
        val lostBefore = service(peer, false, "192.0.2.1")
        val lostAfter = service(peer, false, "192.0.2.2")
        val replacement = service(peer, false, "192.0.2.3")
        val context = ApplicationProvider.getApplicationContext<Context>()
        ComputerDiscoveryShadow.lostBeforeResolution = setOf(lostBefore)
        ComputerDiscoveryShadow.lostAfterResolution = setOf(lostAfter)
        try {
            ComputerDiscoveryShadow.services = listOf(lostBefore)
            assertTrue(TelefonEntdeckung.suchen(context, waitMs = 1, peerId = peer).isEmpty())
            ComputerDiscoveryShadow.services = listOf(lostAfter)
            assertTrue(TelefonEntdeckung.suchen(context, waitMs = 1, peerId = peer).isEmpty())
            ComputerDiscoveryShadow.services = listOf(lostBefore, lostAfter, replacement)
            assertEquals(listOf("192.0.2.3"), TelefonEntdeckung.suchen(context, waitMs = 1, peerId = peer).map { it.host })
        } finally {
            ComputerDiscoveryShadow.services = emptyList()
            ComputerDiscoveryShadow.lostBeforeResolution = emptySet()
            ComputerDiscoveryShadow.lostAfterResolution = emptySet()
        }
    }

    private fun service(id: String, pairing: Boolean, address: String = "192.0.2.1") = NsdServiceInfo().apply {
        serviceName = "Computer-$id"; serviceType = TelefonParameter.NSD_TYP
        host = InetAddress.getByName(address); port = TelefonParameter.PORT
        setAttribute("id", id); setAttribute("name", "Computer"); setAttribute("role", "desktop"); setAttribute("v", "1")
        setAttribute("pair", if (pairing) "1" else "0")
        if (pairing) setAttribute("token", TelefonKrypto.b64(ByteArray(16)))
    }
}
