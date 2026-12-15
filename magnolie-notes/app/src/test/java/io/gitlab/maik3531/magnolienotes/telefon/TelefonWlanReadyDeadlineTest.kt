package io.gitlab.maik3531.magnolienotes.telefon

import android.app.Application
import android.content.Context
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.IOException
import java.lang.reflect.InvocationTargetException
import java.net.InetAddress
import java.net.ServerSocket
import java.security.Provider
import java.security.Security
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import kotlin.concurrent.thread

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], application = Application::class)
class TelefonWlanReadyDeadlineTest {
    @Test fun anOldWlanAddressCannotHoldTheSavedSessionOpenWithoutProvingThePeer() = withSavedSession { saved ->
        val authenticated = AtomicBoolean(false)
        ServerSocket(0, 1, InetAddress.getLoopbackAddress()).use { listener ->
            val tcp = TelefonTcpRoehre(requireNotNull(listener.inetAddress.hostAddress), port = listener.localPort)
            val pipe = object : TelefonRoehre by tcp {
                override val expiresAtNanos = System.nanoTime() + TimeUnit.SECONDS.toNanos(1)
            }
            listener.accept().use { staleEndpoint ->
                staleEndpoint.soTimeout = 3_000
                val start = CompletableFuture<String>()
                val staleReply = CompletableFuture<Int>()
                val worker = thread(name = "silent WLAN endpoint", isDaemon = true) {
                    try {
                        start.complete(TelefonRahmen.lesen(staleEndpoint.getInputStream()).string("type"))
                        staleReply.complete(staleEndpoint.getInputStream().read())
                    } catch (error: Exception) {
                        start.completeExceptionally(error)
                        staleReply.completeExceptionally(error)
                        staleEndpoint.close()
                    }
                }
                try {
                    val failure = assertThrows(InvocationTargetException::class.java) {
                        saved.connect(pipe) { authenticated.set(true) }
                    }
                    assertTrue("Unexpected production failure: ${failure.cause}", failure.cause is IOException)
                    assertEquals("session_start", start.get(2, TimeUnit.SECONDS))
                    assertEquals(-1, staleReply.get(2, TimeUnit.SECONDS))
                    assertFalse(authenticated.get())
                    saved.assertPeerUnchanged()
                } finally {
                    pipe.close()
                    worker.join(3_000)
                    assertFalse(worker.isAlive)
                }
            }
        }
    }

    @Test fun aMissingLocalIdentityClosesTheConnectedSocketWithoutSending() = withSavedSession(loadIdentity = false) { saved ->
        ServerSocket(0, 1, InetAddress.getLoopbackAddress()).use { listener ->
            TelefonTcpRoehre(requireNotNull(listener.inetAddress.hostAddress), port = listener.localPort).use { pipe ->
                listener.accept().use { endpoint ->
                    endpoint.soTimeout = 2_000
                    val failure = assertThrows(InvocationTargetException::class.java) {
                        saved.connect(pipe) { fail("Authenticated without a local identity") }
                    }
                    assertTrue("Unexpected production failure: ${failure.cause}", failure.cause is TelefonProtokollFehler)
                    assertEquals(-1, endpoint.getInputStream().read())
                    saved.assertPeerUnchanged()
                }
            }
        }
    }

    private class SavedSession(val storage: TelefonAblage, val peer: TelefonPeer, val work: TelefonWerk) {
        private val session = TelefonWerk::class.java.getDeclaredMethod("session", TelefonPeer::class.java,
            TelefonTransportArt::class.java, TelefonRoehre::class.java, String::class.java, String::class.java,
            Boolean::class.javaPrimitiveType, kotlin.jvm.functions.Function0::class.java).apply { isAccessible = true }

        fun connect(pipe: TelefonRoehre, authenticated: () -> Unit) {
            session.invoke(work, peer, TelefonTransportArt.WIFI, pipe, "", "192.0.2.2", false, authenticated)
        }

        fun assertPeerUnchanged() = assertEquals(peer, storage.peers().peer)
    }

    private fun withSavedSession(loadIdentity: Boolean = true, test: (SavedSession) -> Unit) {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val provider = object : Provider("WlanReadyDeadlineFixture", 1.0, "Synthetic keys only") {
            init { put("KeyStore.AndroidKeyStore", InvitationTestKeyStore::class.java.name) }
        }
        Security.insertProviderAt(provider, 1)
        try {
            val storage = TelefonAblage::class.java.getDeclaredConstructor(Context::class.java)
                .apply { isAccessible = true }.newInstance(context)
            if (loadIdentity) storage.identity("Synthetic Notes").second.fill(0)
            storage.setEnabled(true)
            val (privateKey, publicKey) = TelefonKrypto.schluesselpaar()
            privateKey.fill(0)
            storage.savePeer(TelefonPeer("11111111-1111-4111-8111-111111111111", "Synthetic organizer",
                TelefonKrypto.b64(publicKey), last_host = "192.0.2.1"))
            val peer = requireNotNull(storage.peers().peer)
            val work = TelefonWerk::class.java.getDeclaredConstructor(Context::class.java, TelefonAblage::class.java)
                .apply { isAccessible = true }.newInstance(context, storage)
            TelefonWerk::class.java.getDeclaredField("serviceRunning").apply { isAccessible = true }.setBoolean(work, true)
            try {
                test(SavedSession(storage, peer, work))
            } finally { work.serviceStopped() }
        } finally { Security.removeProvider(provider.name) }
    }
}
