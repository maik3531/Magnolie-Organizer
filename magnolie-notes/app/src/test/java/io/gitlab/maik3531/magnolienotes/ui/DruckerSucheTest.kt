package io.gitlab.maik3531.magnolienotes.ui

import android.content.Context
import android.content.ContextWrapper
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Handler
import android.os.Looper
import androidx.test.core.app.ApplicationProvider
import kotlinx.coroutines.android.asCoroutineDispatcher
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.Implementation
import org.robolectric.annotation.Implements
import org.robolectric.annotation.LooperMode
import org.robolectric.shadow.api.Shadow
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.TimeUnit

/** Captures the real Android callback contracts; no mDNS or external printer is used. */
@Implements(NsdManager::class)
class PrinterNsdShadow {
    data class Discovery(val type: String, val protocol: Int, val listener: NsdManager.DiscoveryListener)
    data class Resolution(val service: NsdServiceInfo, val listener: NsdManager.ResolveListener)

    val discoveries = mutableListOf<Discovery>()
    val resolutions = mutableListOf<Resolution>()
    val stopped = mutableListOf<NsdManager.DiscoveryListener>()
    var nextResolveException: RuntimeException? = null

    @Implementation
    fun discoverServices(type: String, protocol: Int, listener: NsdManager.DiscoveryListener) {
        discoveries += Discovery(type, protocol, listener)
    }

    @Implementation
    fun resolveService(service: NsdServiceInfo, listener: NsdManager.ResolveListener) {
        resolutions += Resolution(service, listener)
        nextResolveException?.let { failure ->
            nextResolveException = null
            throw failure
        }
    }

    @Implementation
    fun stopServiceDiscovery(listener: NsdManager.DiscoveryListener) {
        stopped += listener
    }
}

/**
 * #956: normal release unit tests of the production discovery loop. Its 5 s
 * resolver timeout and 15 s retry remain unchanged. The injected Android
 * dispatcher puts both timers on Robolectric's paused clock, so no sleeps or
 * replacement retry implementation are needed. TCP probes use owned loopback
 * sockets; these tests do not claim native mDNS, IPP or physical printing.
 */
@RunWith(RobolectricTestRunner::class)
@Config(manifest = Config.NONE, shadows = [PrinterNsdShadow::class])
@LooperMode(LooperMode.Mode.PAUSED)
@Suppress("DEPRECATION") // Exercise the same supported legacy NSD API as the product.
class DruckerSucheTest {
    private lateinit var nsd: PrinterNsdShadow
    private lateinit var search: DruckerSuche
    private lateinit var searchHandler: Handler
    private val loopback = InetAddress.getByName("127.0.0.1")

    @Before fun setup() {
        // Avoid constructing a binder-backed manager; keep real Android types.
        val manager = Shadow.newInstanceOf(NsdManager::class.java)
        nsd = Shadow.extract(manager)
        val context = object : ContextWrapper(ApplicationProvider.getApplicationContext<Context>()) {
            override fun getApplicationContext(): Context = this
            override fun getSystemService(name: String): Any? =
                if (name == Context.NSD_SERVICE) manager else super.getSystemService(name)
        }
        searchHandler = Handler(Looper.getMainLooper())
        search = DruckerSuche(context, searchHandler.asCoroutineDispatcher("printer-test"))
        search.starten()
        idle()
    }

    @After fun cleanup() {
        if (::search.isInitialized) search.close()
        idle()
    }

    private fun idle() = shadowOf(Looper.getMainLooper()).idle()
    private fun advance(millis: Long) = shadowOf(Looper.getMainLooper()).idleFor(millis, TimeUnit.MILLISECONDS)
    private fun printer(name: String = "Owned printer", type: String = "_ipp._tcp.") = NsdServiceInfo().apply {
        serviceName = name
        serviceType = type
    }
    private fun discovery(info: NsdServiceInfo) = nsd.discoveries.single {
        it.type.trimEnd('.') == info.serviceType.trimEnd('.')
    }.listener
    private fun found(info: NsdServiceInfo) = discovery(info).onServiceFound(info)
    private fun lost(info: NsdServiceInfo) = discovery(info).onServiceLost(info)
    private fun fail(index: Int) {
        val request = nsd.resolutions[index]
        request.listener.onResolveFailed(request.service, NsdManager.FAILURE_INTERNAL_ERROR)
        idle()
    }
    private fun resolve(index: Int, host: InetAddress?, port: Int) {
        val request = nsd.resolutions[index]
        request.listener.onServiceResolved(printer(request.service.serviceName, request.service.serviceType).apply {
            if (host != null) setHost(host)
            setPort(port)
        })
        idle()
    }
    private fun resolve(index: Int, server: ServerSocket) = resolve(index, loopback, server.localPort)
    private fun listeningPrinter() = ServerSocket(0, 64, loopback)

    // Handler posts Runnables with what == 0. Drain immediate work and fail
    // the resolver first, so its 5 s timeout cannot masquerade as a retry.
    @Test fun emptyDiscoveryHasNoTimerAndFirstFoundStartsItsOwnRetryPeriod() {
        assertFalse(searchHandler.hasMessages(0))
        advance(37_000)
        assertFalse(searchHandler.hasMessages(0))
        found(printer())
        idle()
        assertEquals(1, nsd.resolutions.size)
        fail(0)
        assertTrue(searchHandler.hasMessages(0))
        advance(14_999)
        assertEquals(1, nsd.resolutions.size)
        advance(1)
        assertEquals(2, nsd.resolutions.size)
    }

    @Test fun lastLossDisarmsRetryAndRediscoveryRearmsItAfterIdle() {
        val info = printer()
        found(info)
        idle()
        fail(0)
        advance(4_000)
        assertTrue(searchHandler.hasMessages(0))
        lost(info)
        idle()
        assertFalse(searchHandler.hasMessages(0))
        advance(33_000)
        assertFalse(searchHandler.hasMessages(0))
        found(info)
        idle()
        assertEquals(2, nsd.resolutions.size)
        fail(1)
        advance(14_999)
        assertEquals(2, nsd.resolutions.size)
        advance(1)
        assertEquals(3, nsd.resolutions.size)
    }

    @Test fun discoversBothIppTypesWithoutTreatingAnAnnouncementAsReachability() {
        assertEquals(listOf("_ipp._tcp.", "_ipps._tcp."), nsd.discoveries.map { it.type })
        assertTrue(nsd.discoveries.all { it.protocol == NsdManager.PROTOCOL_DNS_SD })
        assertFalse(search.erreichbar.value)
        found(printer(type = "_ipps._tcp."))
        idle()
        assertEquals(1, nsd.resolutions.size)
        assertFalse(search.erreichbar.value)
        listeningPrinter().use { server ->
            resolve(0, server)
            assertTrue(search.erreichbar.value)
        }
    }

    @Test fun transientResolutionFailureRetriesAtFifteenSecondsWithoutAnotherAnnouncement() {
        listeningPrinter().use { server ->
            found(printer())
            idle()
            fail(0)
            assertFalse(search.erreichbar.value)
            advance(14_999)
            assertEquals("No immediate retry or busy loop", 1, nsd.resolutions.size)
            advance(1)
            assertEquals("Still announced services must be retried", 2, nsd.resolutions.size)
            assertFalse(search.erreichbar.value)
            resolve(1, server)
            assertTrue(search.erreichbar.value)
            advance(30_000)
            assertEquals("A resolved candidate must not be resolved again", 2, nsd.resolutions.size)
            assertTrue(search.erreichbar.value)
        }
    }

    @Test fun repeatedResolutionFailuresStayBoundedByThePeriodicRetry() {
        found(printer())
        idle()
        for (attempt in 0..2) {
            fail(attempt)
            advance(14_999)
            assertEquals(attempt + 1, nsd.resolutions.size)
            assertFalse(search.erreichbar.value)
            advance(1)
            assertEquals(attempt + 2, nsd.resolutions.size)
        }
    }

    @Test fun resolverTimeoutReleasesTheSerialQueueAndRejectsItsLateResult() {
        listeningPrinter().use { server ->
            found(printer("Silent resolver"))
            found(printer("Next printer"))
            idle()
            assertEquals(listOf("Silent resolver"), nsd.resolutions.map { it.service.serviceName })
            advance(4_999)
            assertEquals(1, nsd.resolutions.size)
            advance(1)
            assertEquals(listOf("Silent resolver", "Next printer"), nsd.resolutions.map { it.service.serviceName })
            resolve(0, server)
            assertFalse("A result after the actual timeout must be ignored", search.erreichbar.value)
            resolve(1, server)
            assertTrue(search.erreichbar.value)
        }
    }

    @Test fun timedOutCallbackCannotCompleteTheNewRetryOrClearItsSuccess() {
        listeningPrinter().use { server ->
            found(printer())
            idle()
            advance(15_000)
            assertEquals(2, nsd.resolutions.size)
            resolve(0, server)
            assertFalse(search.erreichbar.value)
            resolve(1, server)
            assertTrue(search.erreichbar.value)
            fail(0)
            assertTrue("An old failure must not clear the new result", search.erreichbar.value)
        }
    }

    @Test fun resolvedServiceWithoutAHostIsRetried() {
        listeningPrinter().use { server ->
            found(printer())
            idle()
            resolve(0, null, server.localPort)
            assertFalse(search.erreichbar.value)
            advance(15_000)
            assertEquals(2, nsd.resolutions.size)
            resolve(1, server)
            assertTrue(search.erreichbar.value)
        }
    }

    @Test fun invalidPortsDoNotBecomeCandidatesAndRemainEligibleForRetry() {
        listeningPrinter().use { server ->
            found(printer())
            idle()
            listOf(0, -1, 65_536).forEachIndexed { index, port ->
                resolve(index, loopback, port)
                assertFalse("Invalid port $port", search.erreichbar.value)
                advance(15_000)
                assertEquals(index + 2, nsd.resolutions.size)
            }
            resolve(3, server)
            assertTrue(search.erreichbar.value)
        }
    }

    @Test fun synchronousResolverExceptionDoesNotPreventTheNextPeriodicAttempt() {
        listeningPrinter().use { server ->
            nsd.nextResolveException = IllegalStateException("Synthetic NSD failure")
            found(printer())
            idle()
            assertEquals(1, nsd.resolutions.size)
            assertFalse(search.erreichbar.value)
            advance(15_000)
            assertEquals(2, nsd.resolutions.size)
            resolve(1, server)
            assertTrue(search.erreichbar.value)
        }
    }

    @Test fun duplicatesWhileQueuedInFlightAndResolvedDoNotAddResolverWork() {
        listeningPrinter().use { server ->
            // Cross a retry tick while this attempt is still within its own
            // five-second timeout, so the queued/in-flight guard is exercised.
            advance(14_000)
            repeat(8) { found(printer(type = if (it % 2 == 0) "_ipp._tcp." else "_ipp._tcp")) }
            idle()
            assertEquals(1, nsd.resolutions.size)
            repeat(8) { found(printer()) }
            idle()
            assertEquals(1, nsd.resolutions.size)
            advance(1_000)
            assertEquals(1, nsd.resolutions.size)
            resolve(0, server)
            assertEquals("The periodic tick must not queue a duplicate", 1, nsd.resolutions.size)
            repeat(8) { found(printer()) }
            advance(30_000)
            assertEquals(1, nsd.resolutions.size)
            assertTrue(search.erreichbar.value)
        }
    }

    @Test fun differentAnnouncementsAreResolvedOneAtATime() {
        for (name in listOf("First", "Second", "Third")) found(printer(name))
        idle()
        assertEquals(listOf("First"), nsd.resolutions.map { it.service.serviceName })
        fail(0)
        assertEquals(listOf("First", "Second"), nsd.resolutions.map { it.service.serviceName })
        fail(1)
        assertEquals(listOf("First", "Second", "Third"), nsd.resolutions.map { it.service.serviceName })
        fail(2)
        assertFalse(search.erreichbar.value)
    }

    @Test fun sixtyFourAnnouncementLimitIncludesFailuresAndLostFreesOneSlot() {
        val printers = (0..64).map { printer("Printer $it") }
        found(printers[0])
        repeat(8) { found(printer("Printer 0")) }
        printers.drop(1).forEach(::found)
        idle()
        repeat(64) { index ->
            assertEquals(index + 1, nsd.resolutions.size)
            fail(index)
        }
        assertEquals(printers.take(64).map { it.serviceName }, nsd.resolutions.map { it.service.serviceName })
        found(printers[64])
        idle()
        assertEquals("Failures still occupy their announcement slots", 64, nsd.resolutions.size)
        lost(printers[0])
        found(printers[64])
        idle()
        assertEquals(65, nsd.resolutions.size)
        assertEquals("Printer 64", nsd.resolutions.last().service.serviceName)
    }

    @Test fun lostQueuedAnnouncementIsSkippedAndItsReplacementIsResolved() {
        listeningPrinter().use { server ->
            found(printer("Blocking first request"))
            val old = printer("Queued printer")
            found(old)
            idle()
            lost(old)
            val replacement = printer("Queued printer", "_ipp._tcp")
            found(replacement)
            fail(0)
            assertEquals(2, nsd.resolutions.size)
            assertSame("Only the new announcement may reach NSD", replacement, nsd.resolutions[1].service)
            resolve(1, server)
            assertTrue(search.erreichbar.value)
        }
    }

    @Test fun aQueueFullOfLostAnnouncementsDoesNotStrandNewAnnouncements() {
        val blocker = printer("Held resolver")
        found(blocker)
        idle()
        lost(blocker)
        // Keep its callback outstanding so the worker cannot drain the channel
        // or consume its first element directly through a suspended receive.
        val old = (0 until 64).map { printer("Old $it") }
        old.forEach(::found)
        old.forEach(::lost)
        // The channel is full even though all announcement slots are free.
        // Failed trySend must remain retryable.
        val replacements = (0 until 64).map { printer("New $it") }
        replacements.forEach(::found)
        fail(0)
        assertEquals("Only lost announcements were queued", 1, nsd.resolutions.size)
        advance(15_000)
        repeat(64) { index ->
            assertEquals(index + 2, nsd.resolutions.size)
            assertEquals("New $index", nsd.resolutions[index + 1].service.serviceName)
            fail(index + 1)
        }
        assertEquals(65, nsd.resolutions.size)
    }

    @Test fun lostInFlightAnnouncementCannotPublishOrRetry() {
        listeningPrinter().use { server ->
            val service = printer()
            found(service)
            idle()
            lost(service)
            idle()
            resolve(0, server)
            assertFalse(search.erreichbar.value)
            advance(30_000)
            assertEquals(1, nsd.resolutions.size)
            assertFalse(search.erreichbar.value)
        }
    }

    @Test fun oldSuccessfulCallbackAfterLostAndFoundCannotSatisfyTheNewAnnouncement() {
        listeningPrinter().use { server ->
            val old = printer()
            found(old)
            idle()
            lost(old)
            val replacement = printer(type = "_ipp._tcp")
            found(replacement)
            resolve(0, server)
            assertFalse("ABA: old success must not attach to the same service name's new lifetime", search.erreichbar.value)
            assertEquals(2, nsd.resolutions.size)
            assertSame(replacement, nsd.resolutions[1].service)
            resolve(1, server)
            assertTrue(search.erreichbar.value)
            fail(0)
            assertTrue(search.erreichbar.value)
        }
    }

    @Test fun lostResolvedPrinterDisappearsAndIsNotRetried() {
        listeningPrinter().use { server ->
            val service = printer()
            found(service)
            idle()
            resolve(0, server)
            assertTrue(search.erreichbar.value)
            lost(service)
            idle()
            assertFalse(search.erreichbar.value)
            advance(30_000)
            assertEquals(1, nsd.resolutions.size)
        }
    }

    @Test fun losingOneServiceKeepsAnotherReachableServiceWithTheSameName() {
        listeningPrinter().use { server ->
            val ipp = printer()
            val ipps = printer(type = "_ipps._tcp.")
            found(ipp)
            found(ipps)
            idle()
            resolve(0, server)
            resolve(1, server)
            lost(ipp)
            idle()
            assertTrue("IPP and IPPS are separate announcements", search.erreichbar.value)
            lost(ipps)
            idle()
            assertFalse(search.erreichbar.value)
        }
    }

    @Test fun aResolvedButUnreachableEndpointStaysFalseAndTcpRecoveryNeedsNoResolve() {
        ServerSocket().use { server ->
            // A bound, unconnected Socket reserves the port without listening.
            // Starting the server later changes only TCP reachability.
            Socket().use { reservation ->
                reservation.bind(InetSocketAddress(loopback, 0))
                val port = reservation.localPort
                found(printer())
                idle()
                resolve(0, loopback, port)
                assertFalse(search.erreichbar.value)
                reservation.close()
                server.bind(InetSocketAddress(loopback, port))
                advance(15_000)
                assertTrue(search.erreichbar.value)
                assertEquals("Known endpoints are probed, not resolved again", 1, nsd.resolutions.size)
                server.close()
                advance(15_000)
                assertFalse(search.erreichbar.value)
                assertEquals(1, nsd.resolutions.size)
            }
        }
    }

    @Test fun closeStopsBothDiscoveriesAndRejectsPendingLateAndNewWork() {
        listeningPrinter().use { server ->
            found(printer("In flight"))
            found(printer("Queued"))
            idle()
            assertEquals(1, nsd.resolutions.size)
            search.close()
            idle()
            assertFalse(search.erreichbar.value)
            assertEquals(nsd.discoveries.map { it.listener }, nsd.stopped)
            resolve(0, server)
            fail(0)
            found(printer("After close"))
            lost(printer("In flight"))
            advance(30_000)
            assertEquals(1, nsd.resolutions.size)
            assertFalse(search.erreichbar.value)
            search.close()
            assertEquals("Close is idempotent", 2, nsd.stopped.size)
        }
    }

    @Test fun closeClearsAnAlreadyReachablePrinter() {
        listeningPrinter().use { server ->
            found(printer())
            idle()
            resolve(0, server)
            assertTrue(search.erreichbar.value)
            search.close()
            assertFalse(search.erreichbar.value)
            advance(30_000)
            assertEquals(1, nsd.resolutions.size)
            assertFalse(search.erreichbar.value)
        }
    }
}
