package io.gitlab.maik3531.magnolienotes.telefon

import android.app.Application
import android.content.Context
import android.os.Looper
import androidx.test.core.app.ApplicationProvider
import io.gitlab.maik3531.magnolienotes.daten.Ablage
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows
import org.robolectric.annotation.Config
import java.net.ServerSocket
import java.net.SocketTimeoutException
import java.security.Provider
import java.security.Security
import java.util.UUID
import java.util.concurrent.FutureTask
import java.util.concurrent.TimeUnit
import java.util.concurrent.locks.ReentrantLock
import javax.crypto.spec.SecretKeySpec

/** Actual Werk routing with an admitted encrypted TCP parent. Admission is a
 * controlled native fixture; full signed handshake vectors are checked separately.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], application = Application::class)
class PhoneWebcamWerkDispatchTest {
    private fun field(type: Class<*>, name: String) = type.getDeclaredField(name).apply { isAccessible = true }
    private inner class Fixture : AutoCloseable {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val provider = object : Provider("WebcamWerkFixture", 1.0, "Controlled AndroidKeyStore") {
            init { put("KeyStore.AndroidKeyStore", InvitationTestKeyStore::class.java.name) }
        }
        val oldDocuments = field(Ablage::class.java, "einzig").get(null)
        val storage: TelefonAblage
        val work: TelefonWerk
        val listener = ServerSocket(0, 1, java.net.InetAddress.getByName("127.0.0.1"))
        val pipe = TelefonTcpRoehre("127.0.0.1", port = listener.localPort)
        val desktop = listener.accept().also { it.soTimeout = 3_000 }
        val parent = TelefonSecureChannel(pipe.input, pipe.output, ByteArray(16) { 3 }, ByteArray(32) { 1 },
            ByteArray(4) { 4 }, ByteArray(32) { 2 }, ByteArray(4) { 5 })
        val session = PersonalNoteSession()
        val peer = TelefonPeer(UUID.randomUUID().toString(), "Controlled desktop", TelefonKrypto.b64(ByteArray(32) { 7 }),
            capabilities_revision = 5, remote_device_status_available = true, remote_device_status_versions = listOf(1, 24))
        var sent = 0L
        var received = 0L
        init {
            Security.insertProviderAt(provider, 1)
            context.getSharedPreferences("magnolie_phone_settings", Context.MODE_PRIVATE).edit().clear().commit()
            context.deleteDatabase("magnolie_phone.db")
            field(Ablage::class.java, "einzig").set(null, Ablage.fuerTest(context) { SecretKeySpec(ByteArray(32) { 19 }, "AES") })
            storage = TelefonAblage::class.java.getDeclaredConstructor(Context::class.java).apply { isAccessible = true }.newInstance(context)
            storage.identity("Controlled phone").second.fill(0)
            storage.setEnabled(true); storage.savePeer(peer)
            work = TelefonWerk::class.java.getDeclaredConstructor(Context::class.java, TelefonAblage::class.java)
                .apply { isAccessible = true }.newInstance(context, storage)
            field(TelefonWerk::class.java, "serviceRunning").setBoolean(work, true)
            field(TelefonWerk::class.java, "activeTransport").set(work, TelefonTransportArt.WIFI to pipe)
            field(TelefonWerk::class.java, "activeChannel").set(work, parent)
            bindSyntheticPhoneSession(work, parent)
            @Suppress("UNCHECKED_CAST")
            (field(TelefonWerk::class.java, "noteSessions").get(work) as MutableMap<TelefonSecureChannel, PersonalNoteSession>)[parent] = session
        }
        fun receive(): JsonObject {
            val wire = TelefonRahmen.lesen(desktop.getInputStream(), TelefonParameter.VERSCHLUESSELT_RAHMEN_MAX)
            assertEquals(JsonPrimitive(received), wire["seq"])
            val cipher = java.util.Base64.getDecoder().decode(wire.string("ciphertext"))
            val clear = TelefonKrypto.entschluesseln(ByteArray(32) { 1 }, TelefonKrypto.nonce(ByteArray(4) { 4 }, received++),
                cipher, TelefonKanonisch.bytes(JsonObject(wire - "ciphertext")))
            return TelefonKanonisch.json.parseToJsonElement(clear.decodeToString()).jsonObject
        }
        fun deliver(payload: JsonObject) {
            val header = buildJsonObject {
                put("p", TelefonParameter.PROTOKOLL); put("sid", TelefonKrypto.b64(ByteArray(16) { 3 }))
                put("seq", sent); put("dir", "desktop_to_phone")
            }
            val encrypted = TelefonKrypto.verschluesseln(ByteArray(32) { 2 }, TelefonKrypto.nonce(ByteArray(4) { 5 }, sent++),
                TelefonKanonisch.bytes(payload), TelefonKanonisch.bytes(header))
            TelefonRahmen.schreiben(desktop.getOutputStream(), JsonObject(header + ("ciphertext" to JsonPrimitive(TelefonKrypto.b64(encrypted)))))
            val message = parent.receive()
            if (message["type"] == JsonPrimitive("ack")) {
                if (!work.receiveMediaSupportAck(peer, parent, 0, message) && !work.receivePrivateMediaSettingsAck(parent, message))
                    work.handleSessionAck(peer, message, session, 0, TelefonTransportArt.WIFI, parent)
            }
            else work.receiveMessage(peer, message, parent, 0)
        }
        fun enablePrivateMediaSupport() {
            field(TelefonWerk::class.java, "nativeMediaSupportChecked").setBoolean(work, true)
            storage.setPersonalSync(true, false, false, false)
            storage.savePeer(peer.copy(state = "paired", own_device = true, remote_own_device = true,
                file_pairing_epoch = "a".repeat(64)))
            val (identity, privateKey) = storage.identity("Controlled phone")
            privateKey.fill(0)
            @Suppress("UNCHECKED_CAST")
            val identities = field(TelefonWerk::class.java, "fileChannelIdentities").get(work) as MutableMap<TelefonSecureChannel, NativeFileControlIdentity>
            identities[parent] = NativeFilePairingAuthority.fromAuthenticatedIdentity(identity)
        }
        fun supportedMedia(): Boolean {
            val readers = field(TelefonWerk::class.java, "mediaSupportReaders").get(work) as Map<*, *>
            val reader = readers[parent] ?: return false
            val attempt = field(reader.javaClass, "attempt").get(reader) as NativeMediaSupportAttempt?
            return attempt?.supports(parent) == true
        }
        fun privateMediaSettings(): NativeMediaSettingsLane? {
            val readers = field(TelefonWerk::class.java, "mediaSupportReaders").get(work) as Map<*, *>
            val reader = readers[parent] ?: return null
            return field(reader.javaClass, "settings").get(reader) as NativeMediaSettingsLane?
        }
        fun capabilities(revision: Long, supported: Boolean, marker: Int = 24): JsonObject {
            val items = TelefonCapabilities.phase1().toMutableMap()
            items["device_status"] = TelefonCapability(true, "available", if (supported) listOf(1, marker) else listOf(1))
            return TelefonNachrichten.message("capabilities.update", TelefonNachrichten.capabilities(revision, items), 60_000)
        }
        fun runtime() = field(TelefonWerk::class.java, "webcamRuntime").get(work) as PhoneWebcamNotesRuntime?
        fun idleUntil(predicate: () -> Boolean) {
            val deadline = System.nanoTime() + 3_000_000_000L
            while (!predicate() && System.nanoTime() < deadline) { Shadows.shadowOf(Looper.getMainLooper()).idle(); Thread.sleep(5) }
            assertTrue(predicate())
        }
        override fun close() {
            val runtime = runtime()
            work.serviceStopped()
            if (runtime != null) idleUntil { runtime.isCompletelyStopped() }
            parent.close(); pipe.close(); desktop.close(); listener.close()
            field(Ablage::class.java, "einzig").set(null, oldDocuments)
            Security.removeProvider(provider.name)
        }
    }

    @Test fun savedV24CapabilityNeverStartsProbeOrPermissionWithoutFreshParentControl() {
        Fixture().use { f ->
            TelefonWerk::class.java.getDeclaredMethod("maybeStartWebcam").apply { isAccessible = true }.invoke(f.work)
            assertNull(f.runtime())
            f.desktop.soTimeout = 100
            assertThrows(SocketTimeoutException::class.java) { f.receive() }
        }
    }

    // Diagnostic for #1411 on ff0e0eb. Replace the unsupported expectation
    // when an actual general-file receiver is negotiated on this route.
    @Test fun genericFileOfferOnCurrentWifiRouteReturnsUnsupportedInsteadOfAcceptance() {
        Fixture().use { f ->
            f.enablePrivateMediaSupport()
            val (identity, secret) = f.storage.identity("Controlled phone")
            secret.fill(0)
            val bytes = "1411".toByteArray()
            val digest = java.security.MessageDigest.getInstance("SHA-256").digest(bytes)
                .joinToString("") { "%02x".format(java.util.Locale.ROOT, it.toInt() and 255) }
            val manifest = DeviceFileManifest.parse(buildJsonObject {
                put("format", 1)
                put("transfer_id", "a".repeat(32))
                put("source_id", "b".repeat(32))
                put("sender_id", f.peer.device_id)
                put("receiver_id", identity.device_id)
                put("chunk_bytes", DeviceFileManifest.CHUNK_BYTES)
                put("total_bytes", bytes.size)
                put("files", buildJsonArray {
                    add(buildJsonObject {
                        put("id", "c".repeat(32))
                        put("path", "synthetic.txt")
                        put("size", bytes.size)
                        put("sha256", digest)
                    })
                })
            })
            val offer = DeviceFileOfferEnvelope.create(manifest)
            val expected = TelefonNachrichten.ack(offer.string("message_id"), "rejected", "unsupported")
            f.deliver(offer)
            assertEquals(expected, f.receive())
            f.deliver(offer)
            assertEquals(expected, f.receive())
        }
    }

    @Test fun unknownMediaSupportDraftLeavesLegacyParentAndPeerIntact() {
        Fixture().use { f ->
            val before = f.storage.fileAuthorityPeers().peer
            val beforeBook = Ablage.hole(f.context).bestand.value
            val hello = TelefonNachrichten.message("media_support.hello", buildJsonObject {
                put("format", 1)
                put("feature", "shared_settings")
            }, 10_000)
            f.deliver(hello)
            assertEquals(TelefonNachrichten.ack(hello.string("message_id"), "rejected", "unsupported"), f.receive())
            assertEquals(before, f.storage.fileAuthorityPeers().peer)
            assertSame(beforeBook, Ablage.hole(f.context).bestand.value)
            assertNull(f.runtime())
            assertFalse(f.work.state.value.mediaPreferencesSupported)
            val next = f.capabilities(6, false)
            f.deliver(next)
            assertEquals(TelefonNachrichten.ack(next.string("message_id"), "accepted", "none"), f.receive())
            assertFalse(f.pipe.isClosed)
        }
    }

    @Test fun mediaDiscoveryRequiresFreshWrittenControlsAndRetiresWithoutReplay() {
        verifyMediaDiscoveryRefresh(withdrawGrants = false)
    }

    @Test fun changedGrantRetiresMediaEvenWhileItsAckOutputIsWaiting() {
        verifyMediaDiscoveryRefresh(withdrawGrants = true)
    }

    private fun verifyMediaDiscoveryRefresh(withdrawGrants: Boolean) {
        Fixture().use { f ->
            f.enablePrivateMediaSupport()
            fun remoteProbe() = NativeMediaSupportAttempt.offer(System.currentTimeMillis())
            fun own(value: Boolean) = TelefonNachrichten.message("personal_sync.settings", buildJsonObject {
                put("format", 1); put("own_device", value)
            }, 60_000)
            fun control(message: JsonObject) {
                f.deliver(message)
                assertEquals(TelefonNachrichten.ack(message.string("message_id"), "accepted", "none"), f.receive())
            }
            fun controlWithWaitingAck(message: JsonObject, verifyBeforeWrite: () -> Unit) {
                val writer = field(TelefonSecureChannel::class.java, "writer").get(f.parent) as ReentrantLock
                val delivery = FutureTask { f.deliver(message) }
                val reader = Thread(delivery, "test-original-wlan-reader")
                writer.lock()
                try {
                    reader.start()
                    f.idleUntil { writer.hasQueuedThread(reader) }
                    verifyBeforeWrite()
                } finally {
                    writer.unlock()
                    delivery.get(3, TimeUnit.SECONDS)
                }
                assertEquals(TelefonNachrichten.ack(message.string("message_id"), "accepted", "none"), f.receive())
            }
            f.session.capabilitiesReceived = true
            f.session.grantsReceived = true // Pre-write flags or saved state alone are insufficient.
            f.desktop.soTimeout = 150
            f.deliver(remoteProbe())
            assertThrows(SocketTimeoutException::class.java) { f.receive() }
            f.desktop.soTimeout = 3_000
            val capabilities = TelefonCapabilities.phase1(fileHandlersReady = true, videoHandlersReady = true)
            fun capabilityRevision(revision: Long) = TelefonNachrichten.message("capabilities.update",
                TelefonNachrichten.capabilities(revision, capabilities), 60_000)
            fun grantRevision(revision: Long) =
                TelefonNachrichten.message("grants.update", TelefonNachrichten.grants(revision), 60_000)
            val firstCapabilities = capabilityRevision(6)
            val firstGrants = grantRevision(6)
            control(firstCapabilities)
            control(firstGrants)
            assertFalse(f.supportedMedia())
            val ownOn = own(true)
            control(ownOn)
            val local = f.receive()
            assertTrue(NativeMediaSupportAttempt.valid(local, System.currentTimeMillis()))
            val remote = remoteProbe()
            f.deliver(remote)
            assertEquals(NativeMediaSupportAttempt.ack(remote), f.receive())
            assertFalse(f.supportedMedia())
            f.deliver(NativeMediaSupportAttempt.ack(local))
            assertTrue(f.supportedMedia())
            assertNull(f.privateMediaSettings()) // Support alone may not create settings or a file owner.
            val (identity, secret) = f.storage.identity("Controlled phone"); secret.fill(0)
            var chosen = MediaSyncSettings.create(f.peer.device_id)
            for ((field, value) in mapOf("enabled" to JsonPrimitive(true), "photos_enabled" to JsonPrimitive(true),
                "direction" to JsonPrimitive("pc_to_phone"), "collection_mode" to JsonPrimitive("entire_collection"))) {
                chosen = MediaSyncSettings.change(chosen, f.peer.device_id, identity.device_id, field, value)
            }
            fun settings(body: JsonObject) = TelefonNachrichten.message(MediaSyncSettings.KIND, body, 60_000)
            val proposal = settings(chosen)
            control(proposal)
            val echo = f.receive()
            assertEquals(JsonPrimitive(MediaSyncSettings.KIND), echo["kind"])
            val lane = checkNotNull(f.privateMediaSettings())
            f.deliver(TelefonNachrichten.ack(echo.string("message_id"), "accepted", "none"))
            assertFalse(lane.matched()) // An ACK alone is not agreement on the merged settings.
            assertNull(lane.incomingIntentFor(GalleryMediaType.IMAGES))
            val confirmation = settings(echo.getValue("body").jsonObject)
            control(confirmation)
            assertTrue(lane.matched())
            val originalIntent = checkNotNull(lane.incomingIntentFor(GalleryMediaType.IMAGES))
            for ((previous, refresh) in listOf(firstCapabilities to capabilityRevision(7), firstGrants to grantRevision(7))) {
                controlWithWaitingAck(refresh) {
                    assertTrue(f.supportedMedia())
                    assertTrue(lane.matched())
                    assertSame(originalIntent, lane.incomingIntentFor(GalleryMediaType.IMAGES))
                }
                assertTrue("Unchanged ${refresh.string("kind")} must retain the acknowledged lane", f.supportedMedia())
                f.deliver(previous)
                assertEquals(TelefonNachrichten.ack(previous.string("message_id"), "duplicate", "none"), f.receive())
                assertSame(lane, f.privateMediaSettings())
                assertTrue(lane.matched())
                assertSame(originalIntent, lane.incomingIntentFor(GalleryMediaType.IMAGES))
            }
            val status = capabilities.getValue("device_status")
            val webcam = PhoneWebcamControl.DISCOVERY_VERSION
            assertFalse(webcam in status.versions)
            val withWebcam = capabilities + ("device_status" to status.copy(
                versions = (status.versions + webcam).sorted()))
            val webcamStart = TelefonNachrichten.message("capabilities.update",
                TelefonNachrichten.capabilities(8, withWebcam), 60_000)
            fun retainMedia(update: JsonObject) {
                controlWithWaitingAck(update) {
                    assertTrue("A webcam-only update must retain the media lane before ACK", f.supportedMedia())
                    assertSame(originalIntent, lane.incomingIntentFor(GalleryMediaType.IMAGES))
                }
                assertSame(lane, f.privateMediaSettings())
                assertSame(originalIntent, lane.incomingIntentFor(GalleryMediaType.IMAGES))
            }
            retainMedia(webcamStart)
            val webcamProbe = f.receive()
            assertEquals(JsonPrimitive(PhoneWebcamControl.REQUEST), webcamProbe["kind"])
            assertEquals(JsonPrimitive("probe"), webcamProbe.getValue("body").jsonObject["op"])
            val webcamRuntime = checkNotNull(f.runtime())
            retainMedia(capabilityRevision(9))
            f.idleUntil { webcamRuntime.isCompletelyStopped() }
            f.deliver(webcamStart)
            assertEquals(TelefonNachrichten.ack(webcamStart.string("message_id"), "duplicate", "none"), f.receive())
            assertSame(originalIntent, lane.incomingIntentFor(GalleryMediaType.IMAGES))
            assertNull(field(TelefonWerk::class.java, "galleryFileConnection").get(f.work))
            f.work.openNativeGalleryFileConnection(f.peer.device_id, f.peer.static_public, f.parent, 0) { true }.use { file ->
                val token = checkNotNull(lane.incomingIntentFor(GalleryMediaType.IMAGES))
                assertSame(lane, file.mediaAgreement)
                assertSame(originalIntent, token)
                // The shared-settings Hello does not negotiate the separate photo transport.
                val rejected = assertThrows(PhotoFolderScopeError::class.java) {
                    file.runtime.receiveConsentIntent(GalleryMediaType.IMAGES)
                }
                assertEquals("gallery_incoming_handlers_unavailable", rejected.message)
                assertNull(lane.intentFor(GalleryMediaType.IMAGES))
                assertNull(lane.incomingIntentFor(GalleryMediaType.VIDEO))
                assertNull(file.runtime.currentRequest()) // No file-control grant or actual transfer.
                if (withdrawGrants) {
                    val changed = TelefonNachrichten.message("grants.update", TelefonNachrichten.grants(8, dialRequest = true), 60_000)
                    controlWithWaitingAck(changed) {
                        assertFalse(f.supportedMedia())
                        assertNull(lane.incomingIntentFor(GalleryMediaType.IMAGES))
                    }
                } else control(own(false))
                assertFalse(f.supportedMedia())
                assertFalse(lane.matched())
                assertNull(lane.incomingIntentFor(GalleryMediaType.IMAGES))
                assertThrows(PhotoFolderScopeError::class.java) { file.runtime.receiveConsentIntent(GalleryMediaType.IMAGES) }
            }
            control(own(true))
            f.deliver(NativeMediaSupportAttempt.ack(local))
            f.deliver(remoteProbe())
            assertFalse(f.supportedMedia())
            f.desktop.soTimeout = 150
            assertThrows(SocketTimeoutException::class.java) { f.receive() }
            assertFalse(f.pipe.isClosed)
            assertFalse(f.work.state.value.mediaPreferencesSupported)
            f.context.openOrCreateDatabase("magnolie_phone.db", Context.MODE_PRIVATE, null).use { db ->
                db.rawQuery("SELECT COUNT(*) FROM native_media_shared_settings", null).use {
                    assertTrue(it.moveToFirst()); assertEquals(1, it.getInt(0))
                }
                for (message in listOf(local, remote, proposal, echo, confirmation)) for (table in listOf("outbox", "inbox", "dedupe")) {
                    db.rawQuery("SELECT COUNT(*) FROM $table WHERE message_id=?", arrayOf(message.string("message_id"))).use {
                        assertTrue(it.moveToFirst()); assertEquals(0, it.getInt(0))
                    }
                }
            }
        }
    }

    @Test fun freshEncryptedCapabilityUsesActualWerkDispatcherButBackgroundOfferCannotStartCapture() {
        Fixture().use { f ->
            f.deliver(f.capabilities(6, true))
            assertEquals(JsonPrimitive("accepted"), f.receive()["status"])
            val probeMessage = f.receive()
            val probe = probeMessage["body"] as JsonObject
            assertEquals(JsonPrimitive("probe"), probe["op"])
            val offer = JsonObject(probe + mapOf("op" to JsonPrimitive("offer"), "session" to JsonPrimitive("a".repeat(32)),
                "secret" to JsonPrimitive("b".repeat(64)), "port" to JsonPrimitive(24401), "muted" to JsonPrimitive(false), "front" to JsonPrimitive(false)))
            val offerMessage = TelefonNachrichten.message(PhoneWebcamControl.REPORT, offer, 60_000)
            f.deliver(offerMessage)
            assertEquals(JsonPrimitive("accepted"), f.receive()["status"])
            val runtime = checkNotNull(f.runtime())
            f.idleUntil { runtime.terminalFailure != null }
            val errorMessage = f.receive()
            assertEquals(JsonPrimitive("foreground_required"), (errorMessage["body"] as JsonObject)["reason"])
            f.deliver(TelefonNachrichten.ack(errorMessage.string("message_id"), "accepted", "none"))
            f.idleUntil { runtime.isCompletelyStopped() }
            assertFalse(f.pipe.isClosed)
            f.context.openOrCreateDatabase("magnolie_phone.db", Context.MODE_PRIVATE, null).use { db ->
                for (message in listOf(probeMessage, offerMessage, errorMessage)) for (table in listOf("outbox", "inbox", "dedupe")) {
                    db.rawQuery("SELECT COUNT(*) FROM $table WHERE message_id=?", arrayOf(message.string("message_id"))).use {
                        assertTrue(it.moveToFirst()); assertEquals(0, it.getInt(0))
                    }
                }
            }
        }
    }

    @Test fun actualCapabilityWithdrawalRetiresOriginalProbeWithoutClosingHealthyParent() {
        Fixture().use { f ->
            f.deliver(f.capabilities(6, true)); f.receive()
            val probe = f.receive()
            val original = checkNotNull(f.runtime())
            f.deliver(f.capabilities(7, false))
            assertEquals(JsonPrimitive("accepted"), f.receive()["status"])
            f.idleUntil { original.isCompletelyStopped() }
            assertNull(f.runtime()); assertFalse(f.pipe.isClosed)
            f.deliver(TelefonNachrichten.ack(probe.string("message_id"), "rejected", "not_granted"))
            assertFalse(f.pipe.isClosed)
        }
    }

    @Test fun originalProbeWriterDoesNotAcquireWerkMonitorOrProtectedStorageDuringIo() {
        Fixture().use { f ->
            synchronized(f.work) {
                f.deliver(f.capabilities(6, true))
                assertEquals(JsonPrimitive("accepted"), f.receive()["status"])
                // The real control worker must publish its encrypted probe even
                // while this unrelated native caller retains Werk's monitor.
                assertEquals(JsonPrimitive("probe"), (f.receive()["body"] as JsonObject)["op"])
            }
            assertFalse(f.pipe.isClosed)
        }
    }

    @Test fun screenControlThroughWerkIsOriginalAndNeverEntersTheDurableQueue() {
        Fixture().use { f ->
            val activity = org.robolectric.Robolectric.buildActivity(androidx.activity.ComponentActivity::class.java).setup()
            val host = PhoneScreenConsentHost(activity.get()) { false }
            PhoneScreenForeground.register(host)
            try {
                f.deliver(f.capabilities(6, true, 26))
                assertEquals(JsonPrimitive("accepted"), f.receive()["status"])
                Shadows.shadowOf(Looper.getMainLooper()).idle()
                val probeMessage = f.receive()
                val probe = PhoneScreenControl.validateMessage(probeMessage)
                assertEquals("probe", probe.string("op"))
                assertNull(Shadows.shadowOf(activity.get()).nextStartedActivityForResult)
                f.deliver(TelefonNachrichten.ack(probeMessage.string("message_id"), "rejected", "not_granted"))
                val offer = JsonObject(probe + mapOf("op" to JsonPrimitive("offer"), "session" to JsonPrimitive("a".repeat(32)),
                    "secret" to JsonPrimitive("b".repeat(64)), "port" to JsonPrimitive(24401), "width" to JsonPrimitive(720),
                    "height" to JsonPrimitive(1600), "density" to JsonPrimitive(160)))
                val offerMessage = TelefonNachrichten.message(PhoneScreenControl.REPORT, offer, 60_000)
                f.deliver(offerMessage)
                assertEquals(JsonPrimitive("rejected"), f.receive()["status"])
                Shadows.shadowOf(Looper.getMainLooper()).idle()
                assertNull(Shadows.shadowOf(activity.get()).nextStartedActivityForResult)
                assertFalse(f.pipe.isClosed)
                f.context.openOrCreateDatabase("magnolie_phone.db", Context.MODE_PRIVATE, null).use { db ->
                    for (message in listOf(probeMessage, offerMessage)) for (table in listOf("outbox", "inbox", "dedupe")) {
                        db.rawQuery("SELECT COUNT(*) FROM $table WHERE message_id=?", arrayOf(message.string("message_id"))).use {
                            assertTrue(it.moveToFirst()); assertEquals(0, it.getInt(0))
                        }
                    }
                }
                Shadows.shadowOf(Looper.getMainLooper()).idleFor(java.time.Duration.ofSeconds(61))
                val freshProbe = PhoneScreenControl.validateMessage(f.receive())
                assertNotEquals(probe.string("request_id"), freshProbe.string("request_id"))
                f.deliver(offerMessage)
                assertEquals(JsonPrimitive("rejected"), f.receive()["status"])
                assertNull(Shadows.shadowOf(activity.get()).nextStartedActivityForResult)
            } finally {
                PhoneScreenForeground.unregister(host)
                host.close()
                activity.pause().stop().destroy()
            }
        }
    }
}
