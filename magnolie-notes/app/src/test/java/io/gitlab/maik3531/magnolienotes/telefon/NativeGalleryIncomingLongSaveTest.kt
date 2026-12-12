package io.gitlab.maik3531.magnolienotes.telefon

import android.app.Application
import android.os.OperationCanceledException
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import java.io.ByteArrayInputStream
import java.io.IOException
import java.security.MessageDigest
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean

/** #941 characterization of the existing short-admission protocol. A real short
 * offer expires while the actual runtime worker is finalizing original bytes.
 * These tests do not negotiate a new long-transfer capability, alter either
 * clock, extend legacy validity, or claim a native installed-APK acceptance. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], application = Application::class,
    shadows = [NativeIncomingMediaInspectionTest.FixtureLinux::class,
        GalleryIncomingRowsTest.SameFileDescriptorDuplicate::class])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class NativeGalleryIncomingLongSaveTest {
    @Before fun mountedVolume() { GalleryIncomingRowsTest().mountedPrimaryVolume() }

    @Test fun timelyPcBatchKeepsOneOriginalAndPersistsSavedBeforeIndependentReadback() = withBatch { h ->
        val offer = batchOffer(h, ttlMs = DeviceFileControl.MAX_TTL_MS)
        val observe = h.link.onMessage
        h.link.onMessage = { message ->
            observe(message)
            if (message.string("kind") == DeviceFileSavedEnvelope.KIND) {
                assertDurableSaved(h, offer, message)
            }
        }
        val run = start(h, offer)
        assertTrue(run.awaitIoEnded(DRAIN_MS)); assertTrue(run.ioEnded)
        assertNull(run.nativeFailure()); assertEquals("saved_output", run.phase)
        val savedMessage = run.actualSavedOutput()!!
        val saved = DeviceFileSavedEnvelope.parse(savedMessage, h.manifest, savedMessage.long("created_ms"))
        assertTrue(run.awaitAutomaticReadbackStart(DRAIN_MS))
        val readback = run.automaticReadbackRun()!!.also { h.inspection = it }
        assertTrue(readback.awaitIoEnded(DRAIN_MS)); assertNull(readback.nativeFailure())
        val output = readback.actualReadbackOutput()!!
        val body = output.getValue("body").jsonObject
        val standard = MediaOfferEnvelope.validateNewPcImageBatch(offer, h.manifest.senderId,
            h.manifest.receiverId, now = offer.long("created_ms")).offer
        DevicePublishedBatchReadbackEnvelope.parse(output, standard,
            h.readbackBinding(body.string("destination_token")), GalleryMediaType.IMAGES, now = output.long("created_ms"))
        val member = body.getValue("members").jsonObject.getValue(h.manifest.files.single().id).jsonObject
        assertEquals(JsonPrimitive(h.manifest.files.single().sha256), member["sha256"])
        assertEquals(JsonPrimitive(h.manifest.files.single().size), member["size"])
        assertEquals(JsonPrimitive(saved.members.single().receiptSha256), member["publication_sha256"])
        assertEquals(offer["message_id"], body["offer_id"])
        assertTrue(h.link.frames.indexOf(savedMessage) < h.link.frames.indexOf(output))
        assertEquals(1, countFrames(h, DeviceFileSavedEnvelope.KIND))
        assertEquals(1, countFrames(h, DevicePublishedBatchReadbackEnvelope.KIND))
        assertTrue(output.long("expires_ms") <= saved.expires && saved.expires <= offer.long("expires_ms"))
        assertPublishedOriginal(h); assertLaneFree()
    }

    @Test fun admissionExpiryBeforeVisibilityLeavesPublishedOriginalButNoProtectedSaved() =
        checkFinalizationExpiry(beforeVisibility = true)

    @Test fun admissionExpiryAfterVisibilityLeavesPublishedOriginalButNoProtectedSaved() =
        checkFinalizationExpiry(beforeVisibility = false)

    @Test fun failedSavedOutputKeepsProtectedReceiptWithoutInventingPeerKnowledge() = withBatch { h ->
        val offer = batchOffer(h, ttlMs = DeviceFileControl.MAX_TTL_MS)
        h.link.failKind = DeviceFileSavedEnvelope.KIND
        val run = start(h, offer)
        assertFailedAndDrained(run)
        val failure = run.nativeFailure()!!
        assertEquals(IOException::class.java, failure.javaClass)
        assertEquals("explicit secure output failure", failure.message)
        assertPublishedOriginal(h)
        assertEquals(0, countFrames(h, DeviceFileSavedEnvelope.KIND))
        assertEquals(0, countFrames(h, DevicePublishedBatchReadbackEnvelope.KIND))

        val acceptance = accepted(h)
        val name = PhotoSourceJobIndex.INCOMING_PC_SAVED_PREFIX + acceptance.acceptanceSha256
        val sealed = h.f.rows().filterKeys { it.startsWith(PhotoSourceJobIndex.INCOMING_PC_SAVED_PREFIX) }
        assertEquals(setOf(name), sealed.keys)
        val clear = h.f.protection.open(sealed.getValue(name).toByteArray(), "photo-source-jobs-v1/" + name)
        val record = try {
            ByteArrayInputStream(clear).use { input ->
                TelefonRahmen.lesen(input, DeviceTransferProtection.MAX_CLEAR_BYTES - 4).also {
                    assertEquals(-1, input.read())
                }
            }
        } finally { clear.fill(0) }
        assertEquals(setOf("offer_sha256", "saved_sha256", "publication_ids"), record.keys)
        assertEquals(DeviceFileControl.digest("magnolie-gallery-incoming-pc-offer-v1\u0000", offer), record.string("offer_sha256"))
        assertTrue(DeviceFileControl.hash(record.string("saved_sha256")))
        assertEquals(JsonArray(listOf(JsonPrimitive(h.published().id))), record["publication_ids"])
        // The sender has not observed SAVED. Its digest is not a reconstructible
        // message, so do not feed a fabricated positive recovery request here.
        assertLaneFree()
    }

    @Test fun lateSavedSendReturnCannotClaimSuccessButObservedSavedCanUseFreshReadback() = withBatch { h ->
        val offer = batchOffer(h)
        val observed = AtomicBoolean(false)
        val observe = h.link.onMessage
        h.link.onMessage = { message ->
            observe(message)
            if (message.string("kind") == DeviceFileSavedEnvelope.KIND) {
                assertTrue(observed.compareAndSet(false, true))
                assertDurableSaved(h, offer, message)
                // Link has already decrypted and recorded the actual outgoing
                // frame. Only the return from that output is delayed.
                assertTrue(h.link.frames.contains(message))
                awaitRealExpiry(message.long("expires_ms"))
            }
        }
        val run = start(h, offer)
        assertFailedAndDrained(run)
        assertTrue(observed.get())
        assertScopeFailure(run, "gallery_incoming_transfer_expired")
        val saved = h.link.frames.single { it["kind"] == JsonPrimitive(DeviceFileSavedEnvelope.KIND) }
        assertEquals(0, countFrames(h, DevicePublishedBatchReadbackEnvelope.KIND))
        assertDurableSaved(h, offer, saved); assertPublishedOriginal(h)
        h.link.onMessage = observe
        NativeGalleryIncomingRuntimeTest().assertFreshPcSavedReadback(h, offer, h.manifest,
            saved, GalleryMediaType.IMAGES, 2)
        assertEquals(1, countFrames(h, DeviceFileSavedEnvelope.KIND))
        assertEquals(1, countFrames(h, DevicePublishedBatchReadbackEnvelope.KIND))
        val recovered = h.inspection!!.actualReadbackOutput()!!.getValue("body").jsonObject
            .getValue("members").jsonObject.getValue(h.manifest.files.single().id).jsonObject
        assertEquals(JsonPrimitive(h.manifest.files.single().size), recovered["size"])
        assertEquals(JsonPrimitive(h.manifest.files.single().sha256), recovered["sha256"])
        assertEquals(JsonPrimitive(h.published().fingerprint), recovered["publication_sha256"])
        val savedMember = DeviceFileSavedEnvelope.parse(saved, h.manifest, saved.long("created_ms")).members.single()
        assertEquals(JsonPrimitive(savedMember.receiptSha256), recovered["publication_sha256"])
        assertPublishedOriginal(h); assertLaneFree()
    }

    @Test fun cancellationDuringPrepublicationReadbackHoldsPendingOriginalUntilIoDrains() = withBatch { h ->
        val entered = CountDownLatch(1); val release = CountDownLatch(1)
        h.provider.afterReadOpen = {
            // First read verifies the copy. Second read belongs to publication
            // preflight, after copy_verified but before a visibility update.
            if (h.provider.readOpens == 2) {
                entered.countDown(); check(release.await(8, TimeUnit.SECONDS))
            }
        }
        val run = start(h, batchOffer(h, ttlMs = DeviceFileControl.MAX_TTL_MS))
        try {
            assertTrue(entered.await(5, TimeUnit.SECONDS))
            h.runtime.cancelIncoming(run)
            assertTrue(run.cancelRequested); assertFalse(run.ioEnded); assertLaneBusy()
        } finally { release.countDown() }
        assertCanceledAndDrained(run)
        assertEquals("copy_verified", h.published().state)
        assertEquals(1L, h.provider.pending); assertEquals(0, h.provider.publishes)
        assertFalse(h.provider.lastReadDescriptor!!.valid())
        assertRetainedBytes(h); assertNoSavedOrReadback(h); assertLaneFree()
    }

    @Test fun receivingWithdrawalAfterVisibilityKeepsUncertainPublicationAndNeverSendsSaved() = withBatch { h ->
        val entered = CountDownLatch(1); val release = CountDownLatch(1)
        h.provider.afterPublish = { entered.countDown(); check(release.await(8, TimeUnit.SECONDS)) }
        val run = start(h, batchOffer(h, ttlMs = DeviceFileControl.MAX_TTL_MS))
        try {
            assertTrue(entered.await(5, TimeUnit.SECONDS))
            assertEquals(0L, h.provider.pending)
            h.f.io { h.runtime.revokeReceiving(h.runtime.savedPolicy(), GalleryMediaType.IMAGES, h.f.book()) }
            assertTrue(run.cancelRequested); assertFalse(run.ioEnded); assertLaneBusy()
        } finally { release.countDown() }
        assertCanceledAndDrained(run)
        assertEquals("publishing", h.published().state)
        assertEquals(0L, h.provider.pending); assertEquals(1, h.provider.publishes)
        assertRetainedBytes(h); assertNoSavedOrReadback(h); assertLaneFree()
    }

    @Test fun stalledChunkReachesOriginalDeadlineWithoutPublicationOrSaved() = withBatch { h ->
        h.respond = false
        val offer = batchOffer(h)
        val run = start(h, offer)
        assertTrue(h.requested.await(5, TimeUnit.SECONDS))
        assertFalse(run.ioEnded); assertLaneBusy()
        assertFailedAndDrained(run)
        assertScopeFailure(run, "gallery_incoming_chunk_timeout")
        assertEquals("copying", h.published().state)
        assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.writeOpens)
        assertEquals(0L, h.file.length()); assertEquals(1L, h.provider.pending)
        assertEquals(0, h.provider.publishes); assertNoSavedOrReadback(h)
        val held = h.held!!
        val response = DeviceFileChunkEnvelope.response(DeviceFileChunkEnvelope.parseRequest(held, held.long("created_ms")),
            h.raw.copyOfRange(0, minOf(h.raw.size, DeviceFileManifest.CHUNK_BYTES)), now = held.long("created_ms"))
        assertFalse(h.runtime.observeIncomingChunk(h.link.channel, h.link.receive(response)))
        assertEquals(0L, h.file.length()); assertLaneFree()
    }

    private fun checkFinalizationExpiry(beforeVisibility: Boolean) = withBatch { h ->
        val offer = batchOffer(h)
        val reached = AtomicBoolean(false)
        val delay = {
            assertTrue(reached.compareAndSet(false, true))
            val acceptance = accepted(h)
            assertEquals(offer.long("expires_ms"), acceptance.expires)
            assertEquals(if (beforeVisibility) 1L else 0L, h.provider.pending)
            awaitRealExpiry(acceptance.expires)
        }
        if (beforeVisibility) h.provider.beforePublish = delay else h.provider.afterPublish = delay
        val run = start(h, offer)
        assertFailedAndDrained(run); assertTrue("The intended provider boundary was not reached", reached.get())
        assertScopeFailure(run, "gallery_incoming_transfer_expired")
        assertPublishedOriginal(h); assertNoSavedOrReadback(h); assertLaneFree()
        h.provider.beforePublish = {}; h.provider.afterPublish = {}

        // An expired original cannot be revived as another ordinary receive.
        val frames = h.link.frames.size
        assertEquals("media_offer_invalid_envelope", assertThrows(PhotoFolderScopeError::class.java) {
            start(h, offer)
        }.code)
        assertEquals(frames, h.link.frames.size)
        val protectedBefore = h.f.rows()
        val retry = start(h, batchOffer(h, selected = h.forkManifest(), ttlMs = DeviceFileControl.MAX_TTL_MS))
        assertFailedAndDrained(retry)
        assertScopeFailure(retry, "gallery_incoming_pc_origin_held")
        assertEquals(protectedBefore, h.f.rows()); assertEquals(frames, h.link.frames.size)
        assertPublishedOriginal(h); assertNoSavedOrReadback(h)
        assertMissingReceiptCannotBeInvented(h, offer)
        assertLaneFree()
    }

    private fun assertMissingReceiptCannotBeInvented(h: NativeGalleryIncomingRuntimeTest.Harness, offer: JsonObject) {
        val acceptedMessage = h.link.frames.single { it["kind"] == JsonPrimitive(DeviceFileAcceptanceEnvelope.KIND) }
        val accepted = DeviceFileAcceptanceEnvelope.parse(acceptedMessage, acceptedMessage.long("created_ms"))
        val file = h.manifest.files.single()
        // Deliberately fabricated negative input, NOT evidence of a lost peer
        // message: correct public metadata cannot manufacture a protected SAVED.
        val madeUp = TelefonNachrichten.message(DeviceFileSavedEnvelope.KIND, buildJsonObject {
            put("format", 1); put("transfer_id", h.manifest.transferId); put("manifest_sha256", h.manifest.fingerprint)
            put("acceptance_sha256", accepted.acceptanceSha256); put("permission_epoch", accepted.permissionEpoch)
            put("destination_token", accepted.destinationToken)
            put("receipts", JsonArray(listOf(buildJsonObject {
                put("file_id", file.id); put("size", file.size); put("sha256", file.sha256)
                put("receipt_sha256", h.published().fingerprint)
            })))
        }, accepted.expires - acceptedMessage.long("created_ms"), acceptedMessage.long("created_ms"))
        val binding = h.operationBinding().binding
        val request = TelefonNachrichten.message(NativeGallerySavedReadbackRequest.KIND, buildJsonObject {
            put("format", 1); put("offer", offer); put("saved", madeUp); put("nonce", "9".repeat(64))
            put("binding_sha256", DeviceFileControl.digest("magnolie-pc-saved-readback-control-v1\u0000", binding.snapshot()))
        }, DeviceFileControl.MAX_TTL_MS)
        val reads = h.provider.readOpens; val before = h.f.rows(); val frames = h.link.frames.size
        assertEquals("gallery_saved_readback_current_owner_required", assertThrows(PhotoFolderScopeError::class.java) {
            h.f.io { h.runtime.beginSavedPcReadback(h.link.channel, h.link.receive(request), h.f.book(), mixed = false) { h.token } }
        }.code)
        assertEquals(reads, h.provider.readOpens); assertEquals(before, h.f.rows()); assertEquals(frames, h.link.frames.size)
    }

    private fun batchOffer(h: NativeGalleryIncomingRuntimeTest.Harness,
        selected: DeviceFileManifest = h.manifest, ttlMs: Long = SHORT_TTL_MS): JsonObject {
        val standard = DeviceFileOfferEnvelope.create(selected, ttlMs = ttlMs)
        val file = selected.files.single()
        return JsonObject(standard + mapOf("kind" to JsonPrimitive(MediaOfferEnvelope.KIND), "body" to buildJsonObject {
            put("format", 3); put("offer", standard.getValue("body")); put("settings", h.token.body); put("media_type", "images")
            put("mime_types", buildJsonObject { put(file.id, "image/png") }); put("originals", buildJsonObject {})
            put("pc_origins", buildJsonObject { put(file.id, buildJsonObject {
                put("format", 1); put("origin_sha256", "a".repeat(64)); put("previous_publication_sha256", JsonNull)
            }) })
        }))
    }

    private fun start(h: NativeGalleryIncomingRuntimeTest.Harness, offer: JsonObject): NativeGalleryIncomingRun =
        h.f.io { h.startDispatched(offer) }

    private fun accepted(h: NativeGalleryIncomingRuntimeTest.Harness): DeviceFileRemoteAcceptance {
        val message = h.link.frames.single { it["kind"] == JsonPrimitive(DeviceFileAcceptanceEnvelope.KIND) }
        return DeviceFileAcceptanceEnvelope.parse(message, message.long("created_ms"))
    }

    private fun assertDurableSaved(h: NativeGalleryIncomingRuntimeTest.Harness, offer: JsonObject, saved: JsonObject) {
        val confirmation = DeviceFileSavedEnvelope.parse(saved, h.manifest, saved.long("created_ms"))
        PhotoSourceJobIndex.openExisting(h.f.indexRoot, h.f.protection).use { reopened ->
            val published = reopened.incomingPcSaved(h.manifest, offer, saved)!!
            assertEquals(confirmation.members.map { it.receiptSha256 }, published.map { it.fingerprint })
            assertEquals(listOf(h.published().body), published.map { it.body })
            val differentSaved = JsonObject(saved + ("message_id" to JsonPrimitive(java.util.UUID.randomUUID().toString())))
            assertEquals("gallery_incoming_pc_saved_changed", assertThrows(PhotoFolderScopeError::class.java) {
                reopened.incomingPcSaved(h.manifest, offer, differentSaved)
            }.code)
            val differentOffer = JsonObject(offer + ("body" to JsonObject(offer.getValue("body").jsonObject +
                ("settings" to buildJsonObject {}))))
            assertEquals("gallery_incoming_pc_saved_changed", assertThrows(PhotoFolderScopeError::class.java) {
                reopened.incomingPcSaved(h.manifest, differentOffer, saved)
            }.code)
        }
    }

    private fun assertRetainedBytes(h: NativeGalleryIncomingRuntimeTest.Harness) {
        assertArrayEquals(h.raw, h.file.readBytes())
        assertEquals(h.manifest.files.single().sha256, NativeHex.lower(MessageDigest.getInstance("SHA-256").digest(h.file.readBytes())))
        assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.writeOpens)
        assertEquals(0, h.provider.rwOpens)
    }

    private fun assertPublishedOriginal(h: NativeGalleryIncomingRuntimeTest.Harness) {
        assertRetainedBytes(h)
        assertEquals(0L, h.provider.pending); assertEquals(1, h.provider.publishes)
        val selected = h.published(); assertEquals("published", selected.state)
        assertEquals(1, h.f.index.incomingPublications().size)
        PhotoSourceJobIndex.openExisting(h.f.indexRoot, h.f.protection).use { reopened ->
            assertEquals(selected.body, reopened.incomingPublication(selected.id)!!.body)
        }
    }

    private fun assertNoSavedOrReadback(h: NativeGalleryIncomingRuntimeTest.Harness) {
        assertEquals(0, countFrames(h, DeviceFileSavedEnvelope.KIND))
        assertEquals(0, countFrames(h, DevicePublishedBatchReadbackEnvelope.KIND))
        assertTrue(h.f.rows().keys.none { it.startsWith(PhotoSourceJobIndex.INCOMING_PC_SAVED_PREFIX) })
    }

    private fun assertFailedAndDrained(run: NativeGalleryIncomingRun) {
        assertTrue(run.awaitIoEnded(DRAIN_MS)); assertTrue(run.ioEnded)
        assertEquals("failed_held", run.phase); assertNull(run.actualSavedOutput()); assertNotNull(run.nativeFailure())
        assertEquals("gallery_incoming_completed_owner_required", assertThrows(PhotoFolderScopeError::class.java) {
            run.actualPublishedMembers()
        }.code)
        assertEquals("gallery_incoming_completed_owner_required", assertThrows(PhotoFolderScopeError::class.java) {
            run.beginPublishedReadback()
        }.code)
        assertTrue(run.awaitAutomaticReadbackStart(DRAIN_MS))
        assertEquals("gallery_incoming_completed_owner_required", assertThrows(PhotoFolderScopeError::class.java) {
            run.automaticReadbackRun()
        }.code)
    }

    private fun assertCanceledAndDrained(run: NativeGalleryIncomingRun) {
        assertTrue(run.awaitIoEnded(DRAIN_MS)); assertTrue(run.ioEnded)
        assertEquals("canceled_held", run.phase); assertNull(run.actualSavedOutput())
        assertTrue(run.nativeFailure() is OperationCanceledException)
        assertTrue(run.awaitAutomaticReadbackStart(DRAIN_MS))
        assertThrows(PhotoFolderScopeError::class.java) { run.automaticReadbackRun() }
    }

    private fun assertScopeFailure(run: NativeGalleryIncomingRun, code: String) {
        assertTrue(run.nativeFailure() is PhotoFolderScopeError)
        assertEquals(code, (run.nativeFailure() as PhotoFolderScopeError).code)
    }

    private fun countFrames(h: NativeGalleryIncomingRuntimeTest.Harness, kind: String): Int =
        h.link.frames.count { it["kind"] == JsonPrimitive(kind) }

    private fun awaitRealExpiry(expires: Long) {
        val remaining = expires - System.currentTimeMillis()
        assertTrue("Fixture must reach the selected boundary before expiry", remaining in 1..SHORT_TTL_MS)
        // A bounded actual wait, not a forged timestamp or a sleep-based race.
        assertFalse(CountDownLatch(1).await(remaining + 25, TimeUnit.MILLISECONDS))
        assertTrue("Wall-clock changed during the fixture wait", System.currentTimeMillis() >= expires)
    }

    private fun assertLaneBusy() {
        val probe = Any(); val acquired = NativeGalleryMediaIoLane.acquire(probe)
        if (acquired) NativeGalleryMediaIoLane.release(probe)
        assertFalse("An unfinished provider/chunk operation released its I/O lane", acquired)
    }

    private fun assertLaneFree() {
        val probe = Any(); val acquired = NativeGalleryMediaIoLane.acquire(probe)
        if (acquired) NativeGalleryMediaIoLane.release(probe)
        assertTrue("I/O END did not release the media lane", acquired)
    }

    private fun withBatch(check: (NativeGalleryIncomingRuntimeTest.Harness) -> Unit) {
        NativeGalleryIncomingRuntimeTest.Harness().use { h ->
            h.pcSendOnly(); h.nativeConnection(); h.imageBatchReady = true
            check(h)
        }
    }

    companion object {
        private const val SHORT_TTL_MS = 5_000L
        private const val DRAIN_MS = 12_000L
    }
}
