package io.gitlab.maik3531.magnolienotes.telefon

import android.content.Context
import android.os.SystemClock
import android.provider.Settings
import androidx.test.core.app.ApplicationProvider
import kotlinx.serialization.json.JsonObject
import kotlinx.serialization.json.JsonPrimitive
import kotlinx.serialization.json.buildJsonObject
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File
import java.net.InetAddress
import java.net.ServerSocket
import java.net.SocketTimeoutException
import java.security.KeyStoreSpi
import java.security.Provider
import java.security.Security
import java.security.cert.Certificate
import java.util.Collections
import java.util.Date
import java.util.UUID
import java.util.concurrent.CompletableFuture
import java.util.concurrent.TimeUnit
import javax.crypto.spec.SecretKeySpec
import kotlin.concurrent.thread

// JVM-only Keystore provider. The production TelefonAblage encryption, pairing
// client, queue and secure session execute unchanged against isolated test data.
class InvitationTestKeyStore : KeyStoreSpi() {
    override fun engineGetKey(alias: String?, password: CharArray?) = SecretKeySpec(ByteArray(32) { 37 }, "AES")
    override fun engineLoad(stream: java.io.InputStream?, password: CharArray?) = Unit
    override fun engineStore(stream: java.io.OutputStream?, password: CharArray?) = Unit
    override fun engineAliases() = Collections.enumeration(listOf(TelefonAblage.KEY_ALIAS))
    override fun engineContainsAlias(alias: String?) = true
    override fun engineSize() = 1
    override fun engineIsKeyEntry(alias: String?) = true
    override fun engineIsCertificateEntry(alias: String?) = false
    override fun engineGetCertificate(alias: String?): Certificate? = null
    override fun engineGetCertificateChain(alias: String?): Array<Certificate>? = null
    override fun engineGetCertificateAlias(cert: Certificate?): String? = null
    override fun engineGetCreationDate(alias: String?) = Date(0)
    override fun engineSetKeyEntry(alias: String?, key: java.security.Key?, password: CharArray?, chain: Array<out Certificate>?) = Unit
    override fun engineSetKeyEntry(alias: String?, key: ByteArray?, chain: Array<out Certificate>?) = Unit
    override fun engineSetCertificateEntry(alias: String?, cert: Certificate?) = Unit
    override fun engineDeleteEntry(alias: String?) = Unit
}

@RunWith(RobolectricTestRunner::class)
@Config(manifest = Config.NONE)
class TelefonWlanInvitationTest {
    private val target = "11111111-1111-4111-8111-111111111111"
    private val nonce = TelefonKrypto.b64(ByteArray(16) { 4 })
    private fun offer() = buildJsonObject {
        put("p", JsonPrimitive(TelefonEinladungsVertrag.PROTOCOL)); put("type", JsonPrimitive("offer"))
        put("target", JsonPrimitive(target)); put("nonce", JsonPrimitive(nonce))
        put("device_id", JsonPrimitive("22222222-2222-4222-8222-222222222222"))
        put("name", JsonPrimitive("Desktop <not markup>")); put("token", JsonPrimitive(TelefonKrypto.b64(ByteArray(16))))
        put("port", JsonPrimitive(8741)); put("ttl", JsonPrimitive(60))
    }
    @Test fun `invitations reject wrong target nonce callback URL loopback and ports`() {
        val source = InetAddress.getByName("192.168.1.2")
        val valid = offer()
        assertEquals("192.168.1.2", TelefonEinladungsVertrag.offer(valid, source, target, nonce).host)
        listOf("target" to JsonPrimitive(UUID.randomUUID().toString()), "nonce" to JsonPrimitive("replay"),
            "url" to JsonPrimitive("http://127.0.0.1/private"), "port" to JsonPrimitive(80),
            "port" to JsonPrimitive("8741"), "ttl" to JsonPrimitive(61), "ttl" to JsonPrimitive(0),
            "name" to JsonPrimitive("spoof\u202e"), "device_id" to JsonPrimitive(target)).forEach { (key, value) ->
            assertThrows(Exception::class.java) { TelefonEinladungsVertrag.offer(JsonObject(valid + (key to value)), source, target, nonce) }
        }
        listOf("127.0.0.1", "::1", "0.0.0.0", "224.0.0.251", "8.8.8.8").forEach {
            assertThrows(Exception::class.java) { TelefonEinladungsVertrag.offer(valid, InetAddress.getByName(it), target, nonce) }
        }
    }

    @Test fun `Linux setup NSD invitation full Android pairing and authenticated session over real TCP`() = live("linux")
    @Test fun `Linux daemon owns WLAN setup through UID guarded real Unix IPC`() = live("linux-daemon")
    @Test fun `Linux Finish persists consent and daemon restart resumes only the authenticated route`() = live("linux-daemon-startup")
    @Test fun `Windows setup NSD invitation full Android pairing and authenticated session over real TCP`() = live("windows")

    @Test fun `Notes initiated pairing is confirmed only at the Linux counterpart`() = phoneStarted(false, false)
    @Test fun `fresh invitation renews a saved Linux pairing only after the counterpart confirms`() = phoneStarted(true, false)
    @Test fun `cancelled renewal keeps the saved pairing and preferences`() = phoneStarted(true, true)
    @Test fun `Linux initiated pairing is confirmed only at the Notes counterpart`() = phoneStarted(false, false, true)

    @Test
    @Config(sdk = [35])
    fun `WLAN finish recovery writes only the current boot proof and waits for pinned reconnect`() {
        org.junit.Assume.assumeTrue(System.getenv("MAGNOLIE_WLAN_INTEGRATION") == "1")
        val context = ApplicationProvider.getApplicationContext<Context>()
        Settings.Global.putInt(context.contentResolver, Settings.Global.BOOT_COUNT, 42)
        val provider = object : Provider("WlanFinishClockFixture", 1.0, "Synthetic test keys") {
            init { put("KeyStore.AndroidKeyStore", InvitationTestKeyStore::class.java.name) }
        }
        Security.insertProviderAt(provider, 1)
        val storage = TelefonAblage::class.java.getDeclaredConstructor(Context::class.java)
            .apply { isAccessible = true }.newInstance(context)
        val work = TelefonWerk::class.java.getDeclaredConstructor(Context::class.java, TelefonAblage::class.java)
            .apply { isAccessible = true }.newInstance(context, storage)
        val retry = TelefonWerk::class.java.getDeclaredMethod("retryFinish", TelefonPeer::class.java, String::class.java)
            .apply { isAccessible = true }
        val phoneFinish = buildJsonObject {
            put("p", JsonPrimitive(TelefonParameter.PROTOKOLL))
            put("type", JsonPrimitive("pair_finish")); put("side", JsonPrimitive("phone"))
            put("transcript", JsonPrimitive(TelefonKrypto.b64(ByteArray(32) { 4 })))
            put("proof", JsonPrimitive(TelefonKrypto.b64(ByteArray(32) { 5 })))
        }
        val pending = TelefonPeer(UUID.randomUUID().toString(), "Desktop fixture", TelefonKrypto.b64(ByteArray(32) { 6 }),
            state = "paired_unverified", pending_finish = TelefonKanonisch.text(phoneFinish),
            pending_finish_expires_ms = System.currentTimeMillis() - 3_600_000,
            pending_finish_clock = TelefonPairFinishClock("boot:42", SystemClock.elapsedRealtime()))
        val loopback = InetAddress.getByName("127.0.0.1")
        try {
            storage.savePeer(pending)
            ServerSocket(TelefonParameter.PORT, 1, loopback).use { listener ->
                listener.soTimeout = 250
                val oldBoot = pending.copy(pending_finish_clock = TelefonPairFinishClock("boot:41", SystemClock.elapsedRealtime()))
                assertEquals(false, retry.invoke(work, oldBoot, loopback.hostAddress))
                assertThrows(SocketTimeoutException::class.java) { listener.accept().close() }

                listener.soTimeout = 3_000
                val received = CompletableFuture<JsonObject>()
                val desktop = thread(isDaemon = true) {
                    try {
                        listener.accept().use { socket ->
                            socket.soTimeout = 3_000
                            val actual = TelefonRahmen.lesen(socket.getInputStream())
                            received.complete(actual)
                            val finish = JsonObject(phoneFinish + mapOf("side" to JsonPrimitive("desktop"),
                                "proof" to JsonPrimitive(TelefonKrypto.b64(ByteArray(32) { 7 }))))
                            TelefonRahmen.schreiben(socket.getOutputStream(), finish)
                        }
                    } catch (error: Exception) {
                        received.completeExceptionally(error)
                    }
                }
                assertEquals(true, retry.invoke(work, pending, loopback.hostAddress))
                assertEquals(phoneFinish, received.get(3, TimeUnit.SECONDS))
                desktop.join(3_000)
                assertFalse(desktop.isAlive)
            }
            assertEquals(pending, storage.peers().peer)
            assertEquals("paired_unverified", storage.peers().peer?.state)
        } finally {
            work.serviceStopped()
            Security.removeProvider(provider.name)
        }
    }

    @Test fun `phone removal then search renews the retained desktop binding over real TCP`() {
        org.junit.Assume.assumeTrue(System.getenv("MAGNOLIE_WLAN_INTEGRATION") == "1")
        val context = ApplicationProvider.getApplicationContext<Context>()
        context.getSharedPreferences("magnolie_phone_settings", Context.MODE_PRIVATE).edit().clear().commit()
        File(context.filesDir, "telefon").deleteRecursively(); context.deleteDatabase("magnolie_phone.db")
        val provider = object : Provider("TwoRoundRenewalFixture", 1.0, "Synthetic test keys") {
            init { put("KeyStore.AndroidKeyStore", InvitationTestKeyStore::class.java.name) }
        }
        Security.insertProviderAt(provider, 1)
        val storage = TelefonAblage::class.java.getDeclaredConstructor(Context::class.java).apply { isAccessible = true }.newInstance(context)
        storage.setEnabled(true)
        val work = TelefonWerk::class.java.getDeclaredConstructor(Context::class.java, TelefonAblage::class.java)
            .apply { isAccessible = true }.newInstance(context, storage)
        val identity = storage.identity("Owned renewal phone").also { it.second.fill(0) }.first
        val script = File("../magnolie-organizer/pruefungen/phone_invitation_host.py").canonicalPath
        val process = ProcessBuilder("python3", "-u", script, "linux-renew-two-rounds", identity.device_id, nonce, "0", address())
            .redirectError(ProcessBuilder.Redirect.INHERIT).start()
        val lines = java.util.concurrent.LinkedBlockingQueue<String>()
        val reader = thread(isDaemon = true) { process.inputStream.bufferedReader().forEachLine { lines.put(it) } }
        val input = process.outputStream.bufferedWriter()
        try {
            for (round in 0..1) {
                val offerLine = lines.poll(10, TimeUnit.SECONDS) ?: error("Missing automatic renewal offer")
                assertTrue(offerLine.startsWith("OFFER "))
                val offer = TelefonKanonisch.json.parseToJsonElement(offerLine.removePrefix("OFFER ")) as JsonObject
                val desktop = GefundenerDesktop(offer.string("deviceId"), offer.string("name"), offer.string("host"),
                    offer.string("token"), offer.long("port").toInt())
                val result = CompletableFuture<Unit>()
                val worker = thread(isDaemon = true) {
                    try { work.beginPairing(desktop) { TelefonTcpRoehre(desktop.host, port = desktop.port) }; result.complete(Unit) }
                    catch (error: Throwable) { result.completeExceptionally(error) }
                }
                val code = lines.poll(10, TimeUnit.SECONDS) ?: error("Missing counterpart confirmation")
                val until = System.nanoTime() + TimeUnit.SECONDS.toNanos(3)
                while (work.state.value.pairingCode.isBlank() && System.nanoTime() < until) Thread.sleep(10)
                assertEquals("CODE " + work.state.value.pairingCode, code)
                input.write("ACCEPT\n"); input.flush(); result.get(10, TimeUnit.SECONDS)
                assertEquals("RESULT paired", lines.poll(10, TimeUnit.SECONDS))
                worker.join(3000); assertFalse(worker.isAlive)
                assertEquals("paired", storage.peers().peer?.state)
                assertTrue(storage.personalOwnDevice()); assertTrue(storage.personalAutoWifi())
                assertTrue(storage.peers().peer?.own_device == true)
                // Exercise the production control/receipt negotiation and ONLINE
                // transition, rather than ending after the low-level FS1 handshake.
                TelefonWerk::class.java.getDeclaredField("serviceRunning")
                    .apply { isAccessible = true }.setBoolean(work, true)
                val session = TelefonWerk::class.java.declaredMethods.single { it.name == "session" }
                    .apply { isAccessible = true }
                val sessionResult = CompletableFuture<Unit>()
                val sessionWorker = thread(isDaemon = true) {
                    try {
                        session.invoke(work, storage.peers().peer!!, TelefonTransportArt.WIFI,
                            TelefonTcpRoehre(desktop.host, port = desktop.port), "", desktop.host, false, { Unit })
                        sessionResult.complete(Unit)
                    } catch (error: Throwable) { sessionResult.completeExceptionally(error) }
                }
                try {
                    val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(18)
                    while (work.state.value.connection != TelefonVerbindungsstatus.ONLINE_WIFI &&
                        !sessionResult.isDone && System.nanoTime() < deadline) Thread.sleep(20)
                    if (sessionResult.isCompletedExceptionally) sessionResult.get(1, TimeUnit.SECONDS)
                    assertEquals("Round $round did not finish control negotiation: ${work.state.value.error}",
                        TelefonVerbindungsstatus.ONLINE_WIFI, work.state.value.connection)
                    assertTrue(storage.peers().peer!!.remote_own_device)
                    assertTrue(storage.peers().peer!!.remote_personal_notes_sync_granted)
                    // Simulate the real desktop controller supplying its whole
                    // snapshot after a tray-only connection has become online.
                    input.write("INITIALIZE\n"); input.flush()
                    assertEquals("INITIALIZED", lines.poll(10, TimeUnit.SECONDS))
                    val sharedDeadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(15)
                    while (!work.state.value.sharedPreferencesReady && !sessionResult.isDone &&
                        System.nanoTime() < sharedDeadline) Thread.sleep(20)
                    assertTrue("Round $round did not converge common preferences", work.state.value.sharedPreferencesReady)
                    assertEquals(JsonPrimitive(if (round == 0) "phone_scope" else "two_way"),
                        work.state.value.sharedPreferencesValues?.get("content_mode"))
                    if (round == 0) {
                        val peer = storage.peers().peer!!
                        work.configureCommonPreferences(peer.device_id, peer.static_public,
                            SharedSyncSettings.effective(SharedSyncSettings.create(identity.device_id)),
                            "content_mode", JsonPrimitive("two_way"))
                        val changedDeadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(15)
                        while (!work.state.value.sharedPreferencesReady && !sessionResult.isDone &&
                            System.nanoTime() < changedDeadline) Thread.sleep(20)
                        assertTrue("Manual direction did not converge", work.state.value.sharedPreferencesReady)
                    }
                } finally {
                    work.serviceStopped()
                    sessionWorker.join(4000)
                    assertFalse("Session worker survived cleanup", sessionWorker.isAlive)
                }
                if (round == 0) {
                    storage.setPersonalSync(true, true, true, true, false)
                    work.unpair()
                    assertNull(storage.peers().peer)
                    assertTrue(storage.personalOwnDevice()); assertTrue(storage.personalAutoWifi())
                    input.write("RENEW\n"); input.flush()
                }
            }
            input.write("STOP\n"); input.flush()
            assertTrue(process.waitFor(5, TimeUnit.SECONDS)); assertEquals(0, process.exitValue())
        } finally {
            work.serviceStopped()
            if (process.isAlive) { process.destroy(); if (!process.waitFor(3, TimeUnit.SECONDS)) process.destroyForcibly() }
            reader.join(3000); Security.removeProvider(provider.name)
        }
    }

    private fun phoneStarted(renew: Boolean, cancel: Boolean, desktopStarted: Boolean = false) {
        org.junit.Assume.assumeTrue(System.getenv("MAGNOLIE_WLAN_INTEGRATION") == "1")
        val context = ApplicationProvider.getApplicationContext<Context>()
        context.getSharedPreferences("magnolie_phone_settings", Context.MODE_PRIVATE).edit().clear().commit()
        File(context.filesDir, "telefon").deleteRecursively(); context.deleteDatabase("magnolie_phone.db")
        val provider = object : Provider("RenewalFixture", 1.0, "Synthetic keys only") {
            init { put("KeyStore.AndroidKeyStore", InvitationTestKeyStore::class.java.name) }
        }
        Security.insertProviderAt(provider, 1)
        val storage = TelefonAblage::class.java.getDeclaredConstructor(Context::class.java).apply { isAccessible = true }.newInstance(context)
        storage.setEnabled(true)
        val work = TelefonWerk::class.java.getDeclaredConstructor(Context::class.java, TelefonAblage::class.java)
            .apply { isAccessible = true }.newInstance(context, storage)
        val script = File("../magnolie-organizer/pruefungen/phone_invitation_host.py").canonicalPath
        val identity = storage.identity("Owned phone fixture").also { it.second.fill(0) }.first
        val process = ProcessBuilder("python3", "-u", script, if (desktopStarted) "linux-desktop-start" else "linux-phone-start", identity.device_id, nonce, "0", address())
            .redirectError(ProcessBuilder.Redirect.INHERIT).start()
        val lines = java.util.concurrent.LinkedBlockingQueue<String>()
        thread(isDaemon = true) { process.inputStream.bufferedReader().forEachLine { lines.put(it) } }
        val input = process.outputStream.bufferedWriter()
        var worker: Thread? = null
        try {
            val offer = lines.poll(8, TimeUnit.SECONDS) ?: error("No pairing offer")
            assertTrue(offer, offer.startsWith("OFFER "))
            val value = TelefonKanonisch.json.parseToJsonElement(offer.removePrefix("OFFER ")) as JsonObject
            val desktop = GefundenerDesktop(value.string("deviceId"), value.string("name"), value.string("host"), value.string("token"),
                value.long("port").toInt(), confirmationAtPhone = desktopStarted)
            val previous = if (renew) TelefonPeer(desktop.deviceId, "Saved computer", TelefonKrypto.b64(ByteArray(32) { 23 }),
                own_device = true, remote_own_device = true) else null
            previous?.let { storage.savePeer(it); storage.setPersonalSync(true, true, true, false, false) }
            val result = CompletableFuture<Unit>()
            worker = thread(isDaemon = true) {
                try { work.beginPairing(desktop) { TelefonTcpRoehre(desktop.host, port = desktop.port) }; result.complete(Unit) }
                catch (error: Throwable) { result.completeExceptionally(error) }
            }
            val code = lines.poll(8, TimeUnit.SECONDS) ?: error("No desktop code")
            val codeDeadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(3)
            while (work.state.value.pairingCode.isBlank() && !result.isDone && System.nanoTime() < codeDeadline) Thread.sleep(10)
            assertEquals("CODE " + work.state.value.pairingCode, code)
            assertEquals(desktopStarted, work.state.value.pairingConfirmationRequired)
            assertEquals(previous, storage.peers().peer)
            if (cancel) {
                work.confirmPairing(false)
                runCatching { result.get(5, TimeUnit.SECONDS) }
                assertEquals(previous, storage.peers().peer)
                assertTrue(storage.personalOwnDevice()); assertFalse(storage.personalAutoWifi())
                input.write("REJECT\n"); input.flush()
                assertEquals("REJECTED", lines.poll(8, TimeUnit.SECONDS))
                input.write("STOP\n"); input.flush()
                assertTrue(process.waitFor(5, TimeUnit.SECONDS))
            } else {
                if (desktopStarted) work.confirmPairing(true)
                else { input.write("ACCEPT\n"); input.flush() }
                result.get(8, TimeUnit.SECONDS)
                assertEquals("RESULT paired", lines.poll(8, TimeUnit.SECONDS))
                assertEquals("paired", storage.peers().peer?.state)
                assertEquals(desktop.deviceId, storage.peers().peer?.device_id)
                if (previous != null) assertNotEquals(previous.static_public, storage.peers().peer?.static_public)
                assertEquals(1, storage.peers().all().size)
                input.write("STOP\n"); input.flush()
                assertTrue(process.waitFor(5, TimeUnit.SECONDS)); assertEquals(0, process.exitValue())
            }
        } finally {
            work.serviceStopped()
            if (process.isAlive) { process.destroy(); if (!process.waitFor(3, TimeUnit.SECONDS)) process.destroyForcibly() }
            worker?.join(3000)
            Security.removeProvider(provider.name)
        }
    }

    private fun address(): String = java.net.DatagramSocket().use {
        it.connect(InetAddress.getByName("192.0.2.1"), 9)
        require(TelefonEinladungsVertrag.local(it.localAddress))
        it.localAddress.hostAddress!!
    }

    @Test fun `real TCP cancel disconnect and expiry consume invitation without callback`() {
        org.junit.Assume.assumeTrue(System.getenv("MAGNOLIE_WLAN_INTEGRATION") == "1")
        for (action in listOf("cancel", "disconnect", "expire")) {
            val clock = java.util.concurrent.atomic.AtomicLong(0)
            val callbacks = java.util.concurrent.atomic.AtomicInteger()
            val receiver = TelefonEinladungsEmpfang(target, "Phone", { callbacks.incrementAndGet() }, clock::get)
            val port = receiver.port
            val worker = receiver.start()
            try {
                java.net.Socket(address(), receiver.port).use { socket ->
                    socket.soTimeout = 3000
                    TelefonRahmen.schreiben(socket.getOutputStream(), JsonObject(offer() + ("nonce" to JsonPrimitive(receiver.nonce))))
                    val until = System.nanoTime() + TimeUnit.SECONDS.toNanos(2)
                    while (receiver.invitation.value == null && System.nanoTime() < until) Thread.sleep(10)
                    assertNotNull(receiver.invitation.value)
                    when (action) {
                        "cancel" -> receiver.decide(false)
                        "disconnect" -> socket.close()
                        else -> { clock.set(TimeUnit.SECONDS.toNanos(61)); receiver.decide(true) }
                    }
                    if (!socket.isClosed) assertEquals(-1, socket.getInputStream().read())
                }
                worker.join(3000)
                assertFalse(worker.isAlive)
                assertTrue(receiver.finished.value)
                assertNull(receiver.invitation.value)
                assertEquals(0, callbacks.get())
                assertThrows(java.io.IOException::class.java) { java.net.Socket(address(), port).close() }
            } finally { receiver.close() }
        }
    }

    @Test fun `unauthenticated frame budget rejects oversize and repeated spoofed offers`() {
        org.junit.Assume.assumeTrue(System.getenv("MAGNOLIE_WLAN_INTEGRATION") == "1")
        val callbacks = java.util.concurrent.atomic.AtomicInteger()
        val receiver = TelefonEinladungsEmpfang(target, "Phone", { callbacks.incrementAndGet() })
        val worker = receiver.start()
        try {
            repeat(8) { attempt ->
                java.net.Socket(address(), receiver.port).use { socket ->
                    socket.soTimeout = 3000
                    if (attempt == 0) java.io.DataOutputStream(socket.getOutputStream()).apply { writeInt(2049); flush() }
                    else TelefonRahmen.schreiben(socket.getOutputStream(), offer()) // wrong public nonce
                    assertEquals(-1, socket.getInputStream().read())
                    assertNull(receiver.invitation.value)
                }
            }
            worker.join(3000)
            assertFalse(worker.isAlive)
            assertEquals(0, callbacks.get())
        } finally { receiver.close() }
    }

    private fun live(platform: String) {
        org.junit.Assume.assumeTrue(System.getenv("MAGNOLIE_WLAN_INTEGRATION") == "1")
        val context = ApplicationProvider.getApplicationContext<Context>()
        context.getSharedPreferences("magnolie_phone_settings", Context.MODE_PRIVATE).edit().clear().commit()
        File(context.filesDir, "telefon").deleteRecursively()
        context.deleteDatabase("magnolie_phone.db")
        val provider = object : Provider("InvitationFixture", 1.0, "JVM fixture only") {
            init { put("KeyStore.AndroidKeyStore", InvitationTestKeyStore::class.java.name) }
        }
        Security.insertProviderAt(provider, 1)
        val storage = TelefonAblage::class.java.getDeclaredConstructor(Context::class.java).apply { isAccessible = true }.newInstance(context)
        storage.setEnabled(true)
        val work = TelefonWerk::class.java.getDeclaredConstructor(Context::class.java, TelefonAblage::class.java)
            .apply { isAccessible = true }.newInstance(context, storage)
        listOf("serviceRunning", "wifiAvailable").forEach {
            TelefonWerk::class.java.getDeclaredField(it).apply { isAccessible = true }.setBoolean(work, true)
        }
        val (identity, privateKey) = storage.identity("Owned phone fixture"); privateKey.fill(0)
        val accepted = CompletableFuture<Unit>()
        val receiver = TelefonEinladungsEmpfang(identity.device_id, identity.display_name, { desktop ->
            try { work.beginPairing(desktop); accepted.complete(Unit) }
            catch (error: Throwable) { accepted.completeExceptionally(error) }
        })
        receiver.start()
        val address = address()
        val script = File("../magnolie-organizer/pruefungen/phone_invitation_host.py").canonicalPath
        val process = ProcessBuilder("python3", "-u", script, platform, identity.device_id, receiver.nonce, receiver.port.toString(), address)
            .redirectError(ProcessBuilder.Redirect.INHERIT).start()
        val lines = java.util.concurrent.LinkedBlockingQueue<String>()
        thread(isDaemon = true) { process.inputStream.bufferedReader().forEachLine { lines.put(it) } }
        try {
            val until = System.nanoTime() + TimeUnit.SECONDS.toNanos(45)
            while (receiver.invitation.value == null && System.nanoTime() < until && process.isAlive) Thread.sleep(25)
            assertNotNull("No invitation: $lines", receiver.invitation.value)
            assertNull(storage.peers().peer)
            assertEquals("", work.state.value.pairingCode)
            receiver.decide(true)
            accepted.get(8, TimeUnit.SECONDS)
            val code = lines.poll(8, TimeUnit.SECONDS) ?: error("No desktop code")
            assertEquals("CODE " + work.state.value.pairingCode, code)
            val input = process.outputStream.bufferedWriter()
            work.confirmPairing(true)
            val result = lines.poll(12, TimeUnit.SECONDS) ?: error("No authenticated setup result; phone=${work.state.value}")
            assertTrue(result, result.startsWith("RESULT "))
            assertEquals("paired", storage.peers().peer?.state)
            assertTrue(storage.personalOwnDevice())
            assertTrue(storage.personalNotesEnabled()); assertTrue(storage.personalTasksEnabled()); assertTrue(storage.personalAutoWifi())
            assertFalse(storage.notificationsEnabled())
            assertFalse(storage.dialRequestEnabled())
            work.serviceStopped()
            input.write("STOP\n"); input.flush()
            assertTrue(process.waitFor(5, TimeUnit.SECONDS))
            assertEquals(0, process.exitValue())
        } finally {
            receiver.close(); work.serviceStopped()
            if (process.isAlive) { process.destroy(); process.waitFor(3, TimeUnit.SECONDS); if (process.isAlive) process.destroyForcibly() }
            Security.removeProvider(provider.name)
        }
    }
}
