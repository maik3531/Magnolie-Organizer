package io.gitlab.maik3531.magnolienotes.telefon

import android.app.Application
import android.os.Looper
import kotlinx.serialization.json.*
import org.junit.Assert.*
import org.junit.Before
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowContentResolver
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.launch

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], application = Application::class, shadows = [NativeIncomingMediaInspectionTest.FixtureLinux::class,
    GalleryIncomingRowsTest.SameFileDescriptorDuplicate::class])
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class NativeGalleryIncomingRuntimeTest {
    @Before fun mountedVolume() { GalleryIncomingRowsTest().mountedPrimaryVolume() }

    @Test fun pcRuntimeOwnsOriginalArchiveOsRequestWorkerSavedAndExactPublishedReadbackWithoutPhoneReadOrPcReceive() {
        Harness().use { h ->
            h.completePcUpload(); val predecessor = h.published(); h.pcSendOnly(); h.f.documents.setzePapierkorb(true, 30)
            h.provider.allowWriteRequest = true; h.provider.allowRwTarget = true; h.provider.postWriteRevisionDelay = 0
            val connection = h.nativeConnection(); val offer = h.successorOffer()
            val preparation = h.f.io { connection.preparePcReplacement(offer, h.f.book(),
                NativeGalleryTrashBookPermit.capture(h.f.documents) { h.f.unlocked }) }
            assertTrue(preparation.awaitIoEnded(10000)); assertNull(preparation.nativeFailure())
            val request = preparation.actualPcWriteRequest()!!
            val controller = org.robolectric.Robolectric.buildActivity(GalleryIncomingRowsTest.PcWriteActivity::class.java).setup()
            val activity = controller.get().apply { writeAllowed = true }; val host = NativeGalleryPcWriteConsentHost(activity)
            var run: NativeGalleryPcReplacementRun? = null
            try {
                var grant: NativeGalleryPcWriteGrant? = null
                host.request(request) { grant = it.getOrThrow() }
                activity.activityResultRegistry.dispatchResult(Shadows.shadowOf(activity).lastIntentSenderRequest!!.requestCode,
                    android.app.Activity.RESULT_OK, android.content.Intent())
                Shadows.shadowOf(Looper.getMainLooper()).idle()
                run = h.f.io { connection.beginPcReplacement(preparation, grant!!) }
                assertTrue(run.awaitIoEnded(15000)); run.nativeFailure()?.let { throw AssertionError("PC runtime worker failed", it) }
                val saved = run.actualSavedOutput()!!; val publication = run.actualPublishedOutput()!!
                assertEquals(predecessor.fingerprint, publication.pcOrigin!!.previousPublication)
                assertEquals(predecessor.body, h.f.index.incomingPublication(predecessor.id)!!.body)
                assertEquals(publication.fingerprint, saved.getValue("body").jsonObject.getValue("receipts").jsonArray.single().jsonObject.string("receipt_sha256"))
                assertFalse(h.provider.lastRwDescriptor!!.valid()); assertFalse(h.provider.lastReadDescriptor!!.valid())
                assertArrayEquals(h.servingRaw, h.file.readBytes()); assertEquals(2, h.f.index.incomingPublications().size)
                assertEquals(listOf(publication.body), h.f.index.pcPublishedHeads().map { it.body })
                val proof = h.f.io { connection.beginCompletedPcReadback(run) }.also { h.inspection = it }
                assertTrue(proof.awaitIoEnded(10000)); proof.nativeFailure()?.let { throw AssertionError("PC readback failed", it) }
                assertNotNull(proof.actualReadbackOutput()); h.assertReceiveOnly()
                assertThrows(PhotoFolderScopeError::class.java) { h.f.io { connection.beginCompletedPcReadback(run) } }
            } finally { run?.cancel(); run?.let { assertTrue(it.awaitIoEnded(10000)) }; host.close(); controller.pause().stop().destroy(); preparation.cancel() }
        }
    }

    @Test fun pcRuntimePendingPreparationBlocksCompetingRunsAndCancellationCannotRefreshTheOriginalAdmission() {
        Harness().use { h ->
            h.completePcUpload(); h.f.documents.setzePapierkorb(true, 30); h.provider.allowWriteRequest = true
            val connection = h.nativeConnection(); val offer = h.successorOffer(); val retained = h.file.readBytes()
            val preparation = h.f.io { connection.preparePcReplacement(offer, h.f.book(),
                NativeGalleryTrashBookPermit.capture(h.f.documents) { h.f.unlocked }) }
            assertTrue(preparation.awaitIoEnded(10000)); assertNull(preparation.nativeFailure())
            assertThrows(PhotoFolderScopeError::class.java) { h.f.io { h.runtime.beginReceiveConfiguration() } }
            assertThrows(PhotoFolderScopeError::class.java) { h.f.io { connection.preparePcReplacement(offer, h.f.book(),
                NativeGalleryTrashBookPermit.capture(h.f.documents) { h.f.unlocked }) } }
            val request = preparation.actualPcWriteRequest()!!
            connection.cancelPcReplacement(preparation)
            assertThrows(PhotoFolderScopeError::class.java) { request.requireCurrent() }
            assertArrayEquals(retained, h.file.readBytes()); assertEquals(0, h.provider.rwOpens)
            assertEquals(1, h.f.index.incomingPublications().size)
        }
    }

    @Test fun pcNativeUiKeepsItsOwnOsDialogPauseButWaitsForActualResumeBeforeWritingAndCompletesOriginalReadback() {
        Harness().use { h ->
            h.completePcUpload(); h.pcSendOnly(); h.f.documents.setzePapierkorb(true, 30)
            h.provider.allowWriteRequest = true; h.provider.allowRwTarget = true; h.provider.postWriteRevisionDelay = 0
            val offer = h.successorOffer(); val connection = h.nativeConnection()
            val controller = org.robolectric.Robolectric.buildActivity(GalleryIncomingRowsTest.PcWriteActivity::class.java).setup()
            val activity = controller.get().apply { writeAllowed = true }; val host = NativeGalleryPcWriteConsentHost(activity)
            val outcome = java.util.concurrent.atomic.AtomicReference<Result<Unit>?>()
            val job = java.util.concurrent.atomic.AtomicReference<kotlinx.coroutines.Job?>()
            NativeGalleryPcReplacementForeground.register(activity, host)
            h.pcOfferUi = { original, message ->
                job.set(NativeGalleryPcReplacementForeground.request(original) { current, consent ->
                    outcome.set(runCatching { NativeGalleryPcReplacementUiAction.request(current, consent, original, message,
                        h.f.book(), NativeGalleryTrashBookPermit.capture(h.f.documents) { h.f.unlocked }) })
                })
            }
            assertNull(connection.receiveIncomingMedia(h.link.channel, offer) { error("PC successor must not enter ordinary new-row admission") })
            try {
                awaitUi { host.requestPending || job.get()?.isCompleted == true }
                outcome.get()?.getOrThrow(); assertTrue(host.requestPending)
                val code = Shadows.shadowOf(activity).lastIntentSenderRequest!!.requestCode
                controller.pause()
                assertTrue(host.requestPending); assertEquals(0, h.provider.rwOpens)
                assertTrue(activity.activityResultRegistry.dispatchResult(code, android.app.Activity.RESULT_OK, android.content.Intent()))
                awaitUi { !host.requestPending }
                assertFalse(job.get()!!.isCompleted); assertEquals(0, h.provider.rwOpens)
                controller.resume()
                awaitUi(15) { job.get()!!.isCompleted }; outcome.get()!!.getOrThrow()
                assertEquals(1, h.provider.rwOpens); assertEquals(2, h.f.index.incomingPublications().size)
                assertEquals(2, h.link.frames.count { it["kind"] == JsonPrimitive(DevicePublishedReadbackEnvelope.KIND) })
                assertArrayEquals(h.servingRaw, h.file.readBytes()); h.assertReceiveOnly()
            } finally { job.get()?.cancel(); awaitUi { job.get()?.isCompleted != false }; host.close(); controller.pause().stop().destroy() }
        }
    }

    @Test fun pcNativeUiCanceledOsDialogRetainsItsSlotAndLatePositiveResultCannotWriteOrStartANewRun() {
        Harness().use { h ->
            h.completePcUpload(); h.f.documents.setzePapierkorb(true, 30); h.provider.allowWriteRequest = true; h.provider.allowRwTarget = true
            val old = h.file.readBytes(); val offer = h.successorOffer(); val connection = h.nativeConnection()
            val controller = org.robolectric.Robolectric.buildActivity(GalleryIncomingRowsTest.PcWriteActivity::class.java).setup()
            val activity = controller.get().apply { writeAllowed = true }; val host = NativeGalleryPcWriteConsentHost(activity)
            val parent = SupervisorJob()
            val job = CoroutineScope(parent + Dispatchers.Main.immediate).launch {
                runCatching { NativeGalleryPcReplacementUiAction.request(activity, host, connection, offer,
                    h.f.book(), NativeGalleryTrashBookPermit.capture(h.f.documents) { h.f.unlocked }) }
            }
            try {
                awaitUi { host.requestPending || job.isCompleted }; assertTrue(host.requestPending)
                val code = Shadows.shadowOf(activity).lastIntentSenderRequest!!.requestCode
                job.cancel(); awaitUi { job.isCompleted }; assertTrue(host.requestPending)
                assertTrue(activity.activityResultRegistry.dispatchResult(code, android.app.Activity.RESULT_OK, android.content.Intent()))
                awaitUi { !host.requestPending }
                assertEquals(0, h.provider.rwOpens); assertEquals(1, h.f.index.incomingPublications().size)
                assertArrayEquals(old, h.file.readBytes())
                val probe = Any(); assertTrue(NativeGalleryMediaIoLane.acquire(probe)); NativeGalleryMediaIoLane.release(probe)
            } finally { parent.cancel(); awaitUi { job.isCompleted }; host.close(); controller.pause().stop().destroy() }
        }
    }

    @Test fun pcRuntimeAndCanceledUiKeepTheBorrowedLaneUntilActualBlockedSavedOutputAndArchiveOwnerDrain() {
        Harness().use { h ->
            h.completePcUpload(); h.f.documents.setzePapierkorb(true, 30)
            h.provider.allowWriteRequest = true; h.provider.allowRwTarget = true; h.provider.postWriteRevisionDelay = 0
            val offer = h.successorOffer(); val connection = h.nativeConnection()
            val entered = CountDownLatch(1); val release = CountDownLatch(1); val previousHandler = h.link.onMessage
            h.link.onMessage = { message ->
                previousHandler(message)
                if (message["kind"] == JsonPrimitive(DeviceFileSavedEnvelope.KIND)) {
                    entered.countDown(); assertTrue(release.await(15, TimeUnit.SECONDS))
                }
            }
            val controller = org.robolectric.Robolectric.buildActivity(GalleryIncomingRowsTest.PcWriteActivity::class.java).setup()
            val activity = controller.get().apply { writeAllowed = true }; val host = NativeGalleryPcWriteConsentHost(activity)
            val parent = SupervisorJob()
            val job = CoroutineScope(parent + Dispatchers.Main.immediate).launch {
                runCatching { NativeGalleryPcReplacementUiAction.request(activity, host, connection, offer,
                    h.f.book(), NativeGalleryTrashBookPermit.capture(h.f.documents) { h.f.unlocked }) }
            }
            try {
                awaitUi { host.requestPending || job.isCompleted }; assertTrue(host.requestPending)
                activity.activityResultRegistry.dispatchResult(Shadows.shadowOf(activity).lastIntentSenderRequest!!.requestCode,
                    android.app.Activity.RESULT_OK, android.content.Intent())
                awaitUi(15) { entered.count == 0L }
                job.cancel(); Shadows.shadowOf(Looper.getMainLooper()).idle()
                assertFalse(job.isCompleted); assertFalse(h.provider.lastReadDescriptor!!.valid()); assertFalse(h.provider.lastRwDescriptor!!.valid())
                val probe = Any(); assertFalse(NativeGalleryMediaIoLane.acquire(probe))
                assertEquals(2, h.f.index.incomingPublications().size)
                assertFalse(h.runtime.closeWhenQuiescent { })
            } finally { release.countDown(); parent.cancel(); awaitUi(15) { job.isCompleted }; host.close(); controller.pause().stop().destroy() }
            val probe = Any(); assertTrue(NativeGalleryMediaIoLane.acquire(probe)); NativeGalleryMediaIoLane.release(probe)
            assertArrayEquals(h.servingRaw, h.file.readBytes())
            assertEquals(1, h.link.frames.count { it["kind"] == JsonPrimitive(DevicePublishedReadbackEnvelope.KIND) })
        }
    }

    @Test fun actualRuntimeRejectsUnknownDefaultInventoryBeforeAcceptanceChunksOrProviderMutation() {
        Harness(collectionMode = "phone_inventory").use { h ->
            val run = h.start()
            assertTrue(run.awaitIoEnded(5000)); assertNull(run.actualSavedOutput())
            assertEquals(0, h.provider.inserts); assertEquals(0, h.provider.writeOpens); assertEquals(0, h.provider.publishes)
            assertTrue(h.link.frames.none { it["kind"] == JsonPrimitive(DeviceFileAcceptanceEnvelope.KIND) ||
                it["kind"] == JsonPrimitive(DeviceFileChunkEnvelope.REQUEST) })
        }
    }
    @Test fun queuedIncomingRunCannotAdoptALaterPositivelyAcknowledgedRemoteSessionBeforeOwnerCapture() {
        Harness().use { h ->
            val entered = CountDownLatch(1); val release = CountDownLatch(1); val original = h.operationBinding(); val before = h.f.rows()
            h.incomingHook = {
                if (Thread.currentThread().name == "magnolie-media-incoming") {
                    entered.countDown(); assertTrue(release.await(5, TimeUnit.SECONDS))
                }
            }
            val run = h.start()
            try {
                assertTrue(entered.await(5, TimeUnit.SECONDS)); h.rotatePcSession()
                assertEquals(original.binding, h.operationBinding().binding); assertNotEquals(original.session, h.operationBinding().session)
            } finally { release.countDown() }
            assertTrue(run.awaitIoEnded(5000)); assertNull(run.actualSavedOutput()); assertNotNull(run.nativeFailure())
            assertEquals(before, h.f.rows()); assertEquals(0, h.provider.inserts); assertEquals(0, h.provider.writeOpens); assertEquals(0, h.provider.publishes)
            assertTrue(h.link.frames.none { it["kind"] == JsonPrimitive(DeviceFileAcceptanceEnvelope.KIND) })
            h.incomingHook = {}
            val fresh = h.start(); assertTrue(fresh.awaitIoEnded(5000)); assertNull(fresh.nativeFailure()); assertNotNull(fresh.actualSavedOutput())
            assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.writeOpens); assertEquals(1, h.provider.publishes)
        }
    }

    @Test fun completedIncomingReadbackCannotCaptureALaterRemoteSessionAsReplacementForItsOriginalOperation() {
        Harness().use { h ->
            val run = h.start(); assertTrue(run.awaitIoEnded(5000)); assertNull(run.nativeFailure()); assertNotNull(run.actualSavedOutput())
            val original = h.operationBinding(); val reads = h.provider.readOpens; val before = h.f.rows()
            h.rotatePcSession(); assertEquals(original.binding, h.operationBinding().binding)
            val attempt = h.f.io { runCatching { run.beginPublishedReadback().also { h.inspection = it } } }
            attempt.getOrNull()?.let { assertTrue(it.awaitIoEnded(5000)) }
            assertTrue("A late remote ACK replaced the admitted receive operation's control session.", attempt.exceptionOrNull() is PhotoFolderScopeError)
            assertEquals(reads, h.provider.readOpens); assertEquals(before, h.f.rows())
            assertTrue(h.link.frames.none { it["kind"] == JsonPrimitive(DevicePublishedReadbackEnvelope.KIND) })
        }
    }

    @Test fun queuedOrdinaryIncomingRunCannotAdoptALaterFullIncomingIntentBeforeOwnerCapture() {
        Harness().use { h ->
            val entered = CountDownLatch(1); val release = CountDownLatch(1); val before = h.f.rows()
            h.incomingHook = {
                if (Thread.currentThread().name == "magnolie-media-incoming") {
                    entered.countDown(); assertTrue(release.await(5, TimeUnit.SECONDS))
                }
            }
            val run = h.start()
            try {
                assertTrue(entered.await(5, TimeUnit.SECONDS))
                h.incomingToken = MediaSyncTransport.IntentToken(MediaSyncSettings.change(h.token.body,
                    "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222", "auto_mode", JsonPrimitive("wifi")))
            } finally { release.countDown() }
            assertTrue(run.awaitIoEnded(5000)); assertNull(run.actualSavedOutput()); assertNotNull(run.nativeFailure())
            assertEquals(before, h.f.rows()); assertEquals(0, h.provider.inserts); assertEquals(0, h.provider.writeOpens)
            h.incomingHook = {}
            val fresh = h.start(); assertTrue(fresh.awaitIoEnded(5000)); assertNull(fresh.nativeFailure()); assertNotNull(fresh.actualSavedOutput())
        }
    }

    @Test fun completedReadbackWorkerCannotRecaptureAnotherSessionAfterItsOriginalAdmissionCheck() {
        Harness().use { h ->
            val incoming = h.start(); assertTrue(incoming.awaitIoEnded(5000)); assertNull(incoming.nativeFailure())
            val entered = CountDownLatch(1); val release = CountDownLatch(1); val reads = h.provider.readOpens; val before = h.f.rows()
            h.incomingHook = {
                if (Thread.currentThread().name == "magnolie-media-published-read") {
                    entered.countDown(); assertTrue(release.await(5, TimeUnit.SECONDS))
                }
            }
            val read = h.f.io { incoming.beginPublishedReadback().also { h.inspection = it } }
            try { assertTrue(entered.await(5, TimeUnit.SECONDS)); h.rotatePcSession() }
            finally { release.countDown() }
            assertTrue(read.awaitIoEnded(5000)); assertNotNull(read.nativeFailure()); assertNull(read.actualReadbackOutput())
            assertEquals(reads, h.provider.readOpens); assertEquals(before, h.f.rows())
            assertTrue(h.link.frames.none { it["kind"] == JsonPrimitive(DevicePublishedReadbackEnvelope.KIND) })
            h.incomingHook = {}
            val fresh = h.inspect(); assertTrue(fresh.awaitIoEnded(5000)); assertNull(fresh.nativeFailure()); assertNotNull(fresh.observation())
            assertEquals(before, h.f.rows())
        }
    }

    @Test fun normalNativeConnectionArchivesPcRowsWithoutPhoneReadOrPcReceiveAndKeepsRecoveryIndependent() {
        Harness().use { h ->
            h.pcSendOnly(); h.completePcUpload(); h.assertReceiveOnly()
            assertFalse(h.archiveRoot.exists())
            assertThrows(PhotoFolderScopeError::class.java) { h.archive() } // Local trash OFF, no implicit archive bootstrap.
            assertFalse(h.archiveRoot.exists())
            h.f.documents.setzePapierkorb(true, 30)
            val selected = h.published(); val local = NativeGalleryTrashBookPermit.capture(h.f.documents) { h.f.unlocked }
            assertThrows(PhotoFolderScopeError::class.java) {
                h.nativeConnection().archivePublishedPc(GalleryMediaType.IMAGES, selected.id, selected.fingerprint, h.f.book(), local)
            } // Protected admission must run off the UI thread.
            val controls = h.operationBinding(); val before = h.f.rows(); val frames = h.link.frames.toList()
            val run = h.archive(); assertTrue(run.awaitIoEnded(5000)); assertNull(run.nativeFailure())
            val saved = run.actualArchiveOutput()!!
            assertFalse(saved.grantsMutationAuthority); assertFalse(saved.isRemoteDeletionReceipt)
            assertNull(run.actualReadbackOutput()); assertNull(run.observation())
            assertEquals(controls, h.operationBinding()); assertEquals(frames, h.link.frames); assertEquals(before, h.f.rows()); h.assertReceiveOnly()
            assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.writeOpens); assertEquals(1, h.provider.publishes)
            NativeGalleryTrashArchive.openExistingForApplication(h.f.app, h.f.protection).use { archive ->
                assertEquals(listOf(saved), archive.entries(local)) // Store/OS lock already closed at actual run END.
            }
            h.nativeConnection().close(); h.f.index.close(); h.link.channel.close()
            assertTrue(h.file.renameTo(File(h.f.root, "retained-native-pc-source.png")))
            val offline = NativeGalleryTrashBookPermit.capture(h.f.documents) { h.f.unlocked }
            NativeGalleryTrashArchive.openExistingForApplication(h.f.app, h.f.protection).use { archive ->
                val restored = java.io.ByteArrayOutputStream(); archive.readContent(saved, offline) { restored.write(it) }
                assertArrayEquals(h.raw, restored.toByteArray())
            }
        }
    }

    @Test fun normalPcArchiveNeverAdoptsLaterControlIntentBookOrCancellationBeforeBackgroundCapture() {
        for (reason in listOf("control", "intent", "book", "cancel")) Harness().use { h ->
            h.completePcUpload(); h.f.documents.setzePapierkorb(true, 30)
            val before = h.f.rows(); val reads = h.provider.readOpens; val entered = CountDownLatch(1); val release = CountDownLatch(1)
            h.incomingHook = {
                if (Thread.currentThread().name == "magnolie-media-published-read") {
                    entered.countDown(); assertTrue(release.await(5, TimeUnit.SECONDS))
                }
            }
            val run = h.archive()
            try {
                assertTrue(entered.await(5, TimeUnit.SECONDS)); assertFalse(h.archiveRoot.exists())
                when (reason) {
                    "control" -> h.rotatePcSession()
                    "intent" -> h.incomingToken = MediaSyncTransport.IntentToken(MediaSyncSettings.change(h.token.body,
                        "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222", "auto_mode", JsonPrimitive("wifi")))
                    "book" -> h.f.unlocked = false
                    "cancel" -> run.cancel()
                }
            } finally { release.countDown() }
            assertTrue(run.awaitIoEnded(5000)); assertNull(run.actualArchiveOutput()); assertNotNull(run.nativeFailure())
            assertFalse(h.archiveRoot.exists()); assertEquals(reads, h.provider.readOpens); assertEquals(before, h.f.rows())
            assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.writeOpens); assertEquals(1, h.provider.publishes)
        }
    }

    @Test fun normalPcArchiveChecksExactSourceAndCurrentAgreementBeforeCreatingRecoveryStorage() {
        for (reason in listOf("agreement", "fingerprint", "bytes")) Harness().use { h ->
            h.completePcUpload(); h.f.documents.setzePapierkorb(true, 30); val before = h.f.rows()
            if (reason == "agreement") {
                h.incomingAgreement = false
                assertThrows(PhotoFolderScopeError::class.java) { h.archive() }
            } else {
                if (reason == "bytes") h.file.writeBytes(h.raw.copyOf().apply { this[lastIndex] = (this[lastIndex].toInt() xor 1).toByte() })
                val run = h.archive(fingerprint = if (reason == "fingerprint") "0".repeat(64) else h.published().fingerprint)
                assertTrue(run.awaitIoEnded(5000)); assertNotNull(run.nativeFailure()); assertNull(run.actualArchiveOutput())
            }
            assertFalse(h.archiveRoot.exists()); assertEquals(before, h.f.rows())
            assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.writeOpens); assertEquals(1, h.provider.publishes)
        }
    }

    @Test fun normalPcArchiveRetainsRuntimeAndMediaLaneUntilActualStoreAndProviderIoClose() {
        Harness().use { h ->
            h.completePcUpload(); h.f.documents.setzePapierkorb(true, 30); val before = h.f.rows()
            val entered = CountDownLatch(1); val release = CountDownLatch(1); var queries = 0
            h.provider.beforeQuery = {
                if (++queries == 4) { entered.countDown(); assertTrue(release.await(5, TimeUnit.SECONDS)) }
            }
            val run = h.archive(); var cleaned = false
            try {
                assertTrue(entered.await(5, TimeUnit.SECONDS)); assertFalse(h.runtime.closeWhenQuiescent { cleaned = true; h.runtime.close() })
                assertFalse(run.ioEnded); val probe = Any(); assertFalse(NativeGalleryMediaIoLane.acquire(probe)); assertFalse(cleaned)
            } finally { release.countDown(); h.provider.beforeQuery = {} }
            assertTrue(run.awaitIoEnded(5000)); assertNull(run.actualArchiveOutput()); assertNotNull(run.nativeFailure())
            Shadows.shadowOf(Looper.getMainLooper()).idle(); assertTrue(cleaned)
            val permit = NativeGalleryTrashBookPermit.capture(h.f.documents) { h.f.unlocked }
            NativeGalleryTrashArchive.openExistingForApplication(h.f.app, h.f.protection).use { archive -> assertTrue(archive.entries(permit).isEmpty()) }
            assertEquals(before, h.f.rows()); assertArrayEquals(h.raw, h.file.readBytes())
        }
    }

    @Test fun nativePcArchiveListAndRealPositiveDialogKeepTheOriginalAdmissionWithoutReadingMediaBeforeConfirmation() {
        Harness().use { h ->
            h.pcSendOnly(); h.completePcUpload(); h.f.documents.setzePapierkorb(true, 30)
            val reads = h.provider.readOpens; val before = h.f.rows(); val frames = h.link.frames.toList()
            val selection = h.archiveSelection()
            selection.use {
                assertEquals(listOf(NativeGalleryPcArchiveChoice(h.published().id, h.published().fingerprint, "original.png", h.raw.size.toLong())), selection.choices)
                assertThrows(UnsupportedOperationException::class.java) {
                    (selection.choices as MutableList<NativeGalleryPcArchiveChoice>).clear()
                }
                assertEquals(reads, h.provider.readOpens); assertFalse(h.archiveRoot.exists()); assertEquals(before, h.f.rows())
                val result = java.util.concurrent.atomic.AtomicReference<Result<Int>?>()
                NativeGalleryPcArchivePrompt.request(h.f.activity, selection) { result.set(it) }.use {
                    val dialog = org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog()
                    val positive = dialog.getButton(android.content.DialogInterface.BUTTON_POSITIVE)
                    assertFalse(positive.isEnabled); assertNull(result.get())
                    dialog.listView.performItemClick(null, 0, 0)
                    assertTrue(positive.isEnabled); assertNull(result.get()); assertEquals(reads, h.provider.readOpens)
                    positive.performClick(); Shadows.shadowOf(Looper.getMainLooper()).idle()
                    val run = h.f.io { selection.confirm(result.get()!!.getOrThrow()) }.also { h.inspection = it }
                    assertTrue(run.awaitIoEnded(5000)); assertNull(run.nativeFailure()); assertNotNull(run.actualArchiveOutput())
                    assertThrows(PhotoFolderScopeError::class.java) { h.f.io { selection.confirm(0) } }
                }
                assertEquals(before, h.f.rows()); assertEquals(frames, h.link.frames); h.assertReceiveOnly()
            }
        }
    }

    @Test fun nativePcArchiveDialogCancellationOrActivityPauseNeverCreatesRecoveryData() {
        for (reason in listOf("cancel", "pause")) Harness().use { h ->
            h.completePcUpload(); h.f.documents.setzePapierkorb(true, 30)
            val before = h.f.rows(); val reads = h.provider.readOpens
            h.archiveSelection().use { selection ->
                val result = java.util.concurrent.atomic.AtomicReference<Result<Int>?>()
                NativeGalleryPcArchivePrompt.request(h.f.activity, selection) { result.set(it) }.use {
                    val dialog = org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog()
                    dialog.listView.performItemClick(null, 0, 0)
                    if (reason == "cancel") dialog.getButton(android.content.DialogInterface.BUTTON_NEGATIVE).performClick()
                    else h.f.activityController.pause()
                    Shadows.shadowOf(Looper.getMainLooper()).idle()
                    assertNotNull(result.get()!!.exceptionOrNull())
                    assertThrows(PhotoFolderScopeError::class.java) { h.f.io { selection.confirm(0) } }
                }
            }
            assertFalse(h.archiveRoot.exists()); assertEquals(reads, h.provider.readOpens); assertEquals(before, h.f.rows())
        }
    }

    @Test fun nativePcArchiveConfirmationCannotRefreshItsListedControlIntentOrBookAdmission() {
        for (reason in listOf("control", "intent", "book")) Harness().use { h ->
            h.completePcUpload(); h.f.documents.setzePapierkorb(true, 30)
            val before = h.f.rows(); val reads = h.provider.readOpens
            h.archiveSelection().use { selection ->
                when (reason) {
                    "control" -> h.rotatePcSession()
                    "intent" -> h.incomingToken = MediaSyncTransport.IntentToken(MediaSyncSettings.change(h.token.body,
                        "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222", "auto_mode", JsonPrimitive("wifi")))
                    "book" -> h.f.unlocked = false
                }
                assertThrows(PhotoFolderScopeError::class.java) { h.f.io { selection.confirm(0) } }
            }
            assertFalse(h.archiveRoot.exists()); assertEquals(reads, h.provider.readOpens); assertEquals(before, h.f.rows())
        }
    }

    @Test fun nativePcArchiveMetadataListDoesNotRelabelLegacyRowsOrBootstrapAnEmptyArchive() {
        Harness().use { h ->
            val incoming = h.start(); assertTrue(incoming.awaitIoEnded(5000)); assertNull(incoming.nativeFailure())
            h.f.documents.setzePapierkorb(true, 30)
            val before = h.f.rows(); val reads = h.provider.readOpens
            h.archiveSelection().use { selection ->
                assertTrue(selection.choices.isEmpty())
                val result = java.util.concurrent.atomic.AtomicReference<Result<Int>?>()
                NativeGalleryPcArchivePrompt.request(h.f.activity, selection) { result.set(it) }.close()
                assertEquals("gallery_archive_no_published_pc_rows", result.get()!!.exceptionOrNull()!!.message)
                assertThrows(PhotoFolderScopeError::class.java) { h.f.io { selection.confirm(0) } }
            }
            assertFalse(h.archiveRoot.exists()); assertEquals(reads, h.provider.readOpens); assertEquals(before, h.f.rows())
        }
    }

    @Test fun nativeArchiveCompletionWaiterRunsExactlyOnceOnlyAfterRealDrainIncludingLateRegistration() {
        for (late in listOf(false, true)) {
            val run = NativeGalleryPublishedReadRun(Any()); var completions = 0
            if (!late) run.notifyWhenIoDrained { completions++ }
            run.finish(null, null); run.markIoEnded()
            assertEquals(0, completions); assertFalse(run.awaitIoEnded(0))
            run.ioDrained()
            if (late) run.notifyWhenIoDrained { completions++ }
            assertEquals(1, completions); assertTrue(run.awaitIoEnded(0))
            assertThrows(PhotoFolderScopeError::class.java) { run.notifyWhenIoDrained { completions++ } }
            assertEquals(1, completions)
        }
    }

    private fun awaitUi(seconds: Long = 5, condition: () -> Boolean) {
        val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(seconds)
        while (!condition() && System.nanoTime() < deadline) {
            Shadows.shadowOf(Looper.getMainLooper()).idle()
            Thread.sleep(5)
        }
        assertTrue(condition())
    }

    @Test fun actualNativeArchiveCoroutineUsesThePositiveDialogAndReturnsOnlyVerifiedLocalCopy() {
        Harness().use { h ->
            h.pcSendOnly(); h.completePcUpload(); h.f.documents.setzePapierkorb(true, 30)
            val result = java.util.concurrent.atomic.AtomicReference<Result<NativeGalleryArchiveEntry>?>()
            val oldDialog = org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog()
            val parent = SupervisorJob()
            val job = CoroutineScope(parent + Dispatchers.Main.immediate).launch {
                result.set(runCatching { NativeGalleryPcArchiveUiAction.request(h.f.activity, h.nativeConnection(), GalleryMediaType.IMAGES,
                    h.f.book(), NativeGalleryTrashBookPermit.capture(h.f.documents) { h.f.unlocked }) })
            }
            try {
                awaitUi { org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog().let { it !== oldDialog && it.isShowing } }
                val prompt = org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog()
                assertFalse(h.archiveRoot.exists()); assertNull(result.get())
                prompt.listView.performItemClick(null, 0, 0); prompt.getButton(android.content.DialogInterface.BUTTON_POSITIVE).performClick()
                awaitUi { job.isCompleted }
                val entry = result.get()!!.getOrThrow()
                NativeGalleryTrashArchive.openExistingForApplication(h.f.app, h.f.protection).use { archive ->
                    assertEquals(listOf(entry), archive.entries(NativeGalleryTrashBookPermit.capture(h.f.documents) { h.f.unlocked }))
                }
                assertFalse(entry.grantsMutationAuthority); h.assertReceiveOnly()
                assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.writeOpens); assertEquals(1, h.provider.publishes)
            } finally { parent.cancel(); awaitUi { job.isCompleted } }
        }
    }

    @Test fun canceledNativeArchiveCoroutineWaitsForActualProviderDrainInsteadOfAbandoningItsStore() {
        Harness().use { h ->
            h.completePcUpload(); h.f.documents.setzePapierkorb(true, 30)
            val entered = CountDownLatch(1); val release = CountDownLatch(1); var queries = 0
            h.provider.beforeQuery = { if (++queries == 4) { entered.countDown(); assertTrue(release.await(5, TimeUnit.SECONDS)) } }
            val oldDialog = org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog()
            val parent = SupervisorJob()
            val job = CoroutineScope(parent + Dispatchers.Main.immediate).launch {
                NativeGalleryPcArchiveUiAction.request(h.f.activity, h.nativeConnection(), GalleryMediaType.IMAGES,
                    h.f.book(), NativeGalleryTrashBookPermit.capture(h.f.documents) { h.f.unlocked })
            }
            try {
                awaitUi { org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog().let { it !== oldDialog && it.isShowing } }
                val prompt = org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog()
                prompt.listView.performItemClick(null, 0, 0); prompt.getButton(android.content.DialogInterface.BUTTON_POSITIVE).performClick()
                awaitUi { entered.count == 0L }
                job.cancel()
                assertFalse(job.isCompleted)
                val probe = Any(); assertFalse(NativeGalleryMediaIoLane.acquire(probe))
            } finally { release.countDown(); h.provider.beforeQuery = {}; parent.cancel(); awaitUi { job.isCompleted } }
            val probe = Any(); assertTrue(NativeGalleryMediaIoLane.acquire(probe)); NativeGalleryMediaIoLane.release(probe)
            NativeGalleryTrashArchive.openExistingForApplication(h.f.app, h.f.protection).use { archive ->
                assertTrue(archive.entries(NativeGalleryTrashBookPermit.capture(h.f.documents) { h.f.unlocked }).isEmpty())
            }
            assertArrayEquals(h.raw, h.file.readBytes())
        }
    }

    @Test fun mixedPcPreflightRequiresBothSavedNativeChoicesAndKeepsGalleryUntouched() {
        Harness(localConsent = false, videoBytes = originalMp4()).use { h ->
            h.pcSendOnly()
            val body = MediaSyncSettings.change(h.token.body,
                "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222",
                "photos_enabled", JsonPrimitive(true))
            h.incomingToken = MediaSyncTransport.IntentToken(body)
            fun grant(kind: GalleryMediaType) {
                val consent = h.positive(kind)
                h.f.io { h.runtime.grantReceiving(h.runtime.savedPolicy(), consent) }
                h.handshake()
            }
            fun request(): JsonObject {
                val now = System.currentTimeMillis()
                return buildJsonObject {
                    put("type", "message"); put("v", 1); put("message_id", java.util.UUID.randomUUID().toString())
                    put("kind", MediaMixedPreflight.REQUEST); put("created_ms", now); put("expires_ms", now + MediaMixedPreflight.TTL_MS)
                    put("body", buildJsonObject {
                        put("format", 1)
                        put("settings_sha256", DeviceFileControl.digest("magnolie-mixed-settings-v1\u0000", body))
                        put("binding_sha256", DeviceFileControl.digest("magnolie-mixed-control-v1\u0000",
                            h.readbackBinding("0".repeat(64)).snapshot()))
                    })
                }
            }
            fun answer(message: JsonObject, beforeWrite: () -> Unit = {}) = h.f.io {
                h.runtime.answerMixedPcPreflight(h.link.channel, h.link.receive(message), h.f.book(), { true }) { reply, require ->
                    beforeWrite(); require(); h.link.channel.send(reply)
                }
            }
            fun replies() = h.link.frames.filter { it.string("kind") == MediaMixedPreflight.RESULT }
            grant(GalleryMediaType.VIDEO)
            val video = h.pcOffer()
            val mixedOffer = JsonObject(video + ("body" to JsonObject(video.getValue("body").jsonObject +
                ("settings" to body))))
            fun beginMixed() = h.f.io {
                h.runtime.beginMixedPcMediaOffer(h.link.channel, h.link.receive(mixedOffer), h.f.book())
            }
            val missingPreflight = assertThrows(PhotoFolderScopeError::class.java) { beginMixed() }
            assertEquals("media_mixed_preflight_current_owner_required", missingPreflight.code)
            val videoOnly = request()
            val missing = assertThrows(PhotoFolderScopeError::class.java) { answer(videoOnly) }
            assertEquals("media_mixed_preflight_both_receive_choices_required", missing.code)
            assertTrue(replies().isEmpty())
            grant(GalleryMediaType.IMAGES)
            val frameCount = h.link.frames.size
            assertThrows(PhotoFolderScopeError::class.java) { answer(videoOnly) }
            val both = request()
            assertThrows(PhotoFolderScopeError::class.java) { answer(both) { h.f.unlocked = false } }
            h.f.unlocked = true
            assertTrue(replies().isEmpty())
            val replay = assertThrows(PhotoFolderScopeError::class.java) { answer(both) }
            assertEquals("media_mixed_preflight_replayed", replay.code)
            val fresh = request()
            val admitted = answer(fresh)
            assertEquals(fresh.long("expires_ms"), replies().single().long("expires_ms"))
            assertEquals(frameCount + 1, h.link.frames.size)
            assertTrue(h.f.io { admitted() })
            h.f.unlocked = false
            assertFalse(h.f.io { admitted() })
            h.f.unlocked = true
            assertFalse(h.f.io { admitted() })
            assertThrows(PhotoFolderScopeError::class.java) { beginMixed() }
            assertEquals(0, h.provider.inserts)
            assertEquals(0, h.provider.publishes)
            assertEquals(0, h.provider.rwOpens)
        }
    }

    internal class Harness(joined: Boolean = true, localConsent: Boolean = joined,
        collectionMode: String = "entire_collection", videoBytes: ByteArray? = null) : AutoCloseable {
        val helper = NativeGalleryIncomingTransferTest()
        val link = NativeGalleryIncomingTransferTest.Link()
        val f = GalleryReceiveConsentTest.Fixture(link.channel)
        val kind = if (videoBytes == null) GalleryMediaType.IMAGES else GalleryMediaType.VIDEO
        private val extension = if (kind == GalleryMediaType.IMAGES) "png" else "mp4"
        private val mime = if (kind == GalleryMediaType.IMAGES) "image/png" else "video/mp4"
        val raw = videoBytes ?: helper.png()
        var servingRaw = raw
        var servingMembers = emptyMap<String, ByteArray>()
        val manifest = helper.manifest(f.pc.deviceId, raw, "original.$extension")
        val token = helper.intent(collectionMode).let { initial ->
            if (videoBytes == null) initial else {
                val a = "11111111-1111-4111-8111-111111111111"
                val b = "22222222-2222-4222-8222-222222222222"
                val video = MediaSyncSettings.change(initial.body, a, b, "videos_enabled", JsonPrimitive(true))
                MediaSyncTransport.IntentToken(MediaSyncSettings.change(video, a, b, "photos_enabled", JsonPrimitive(false)))
            }
        }
        val file = File(f.root, "runtime-native.$extension")
        val provider = GalleryIncomingRowsTest.Provider(f.app, kind, file).apply { allowPublish = true }
        val identity = NativeFileControlIdentity("phone_fixture_0001", "a".repeat(64))
        private val pcPeer = NativeFileControlPeer(identity.deviceId, identity.identitySha256, Any(), true, true, true, true, true, "f".repeat(64))
        private var pcLocal = NativeLocalFileGrant(DeviceFileGrantState(3, "d".repeat(64), true, true), Any(), true)
        private val pc = NativeFileControlSession(f.pc, { pcPeer }, { pcLocal })
        val runtime: NativeGalleryFileRuntime
        var respond = true
        val requested = CountDownLatch(1)
        var held: JsonObject? = null
        var run: NativeGalleryIncomingRun? = null
        var inspection: NativeGalleryPublishedReadRun? = null
        var incomingAgreement = true
        @Volatile var imageBatchReady = false
        var pcOfferUi: ((NativeGalleryFileConnection, JsonObject) -> Unit)? = null
        @Volatile var incomingHook: () -> Unit = {}
        @Volatile var incomingToken: Any? = token
        private var connection: NativeGalleryFileConnection? = null
        init {
            if (joined && localConsent) helper.grant(f)
            if (videoBytes != null) f.peer = f.peer.copy(videoSupported = true)
            ShadowContentResolver.registerProviderInternal("media", provider)
            runtime = if (joined) NativeGalleryFileRuntime.withIncomingMedia(f.app, f.indexRoot, identity, f.protection, link.channel,
                { f.peer }, { true }, { true }, { token }, { incomingHook(); incomingToken }, { true })
            else NativeGalleryFileRuntime.withSharedMediaIntent(f.app, f.indexRoot, identity, f.protection, link.channel,
                { f.peer }, { true }, { true }, { token })
            link.onMessage = { message ->
                when (message.string("kind")) {
                    DeviceFileControl.KIND -> pc.observeRemote(DeviceFileControlEnvelope.validate(message), pcPeer)
                    DeviceFileChunkEnvelope.REQUEST -> if (respond) answer(message) else { held = message; requested.countDown() }
                }
            }
            handshake()
        }
        fun handshake() {
            sendPc(); runtime.sendControls()
            if (pc.needsPacket()) sendPc()
            runtime.sendControls()
        }
        fun positive(kind: GalleryMediaType = GalleryMediaType.IMAGES): NativeGalleryReceiveConsent {
            val configurer = f.io { runtime.beginReceiveConfiguration() }
            val result = java.util.concurrent.atomic.AtomicReference<Result<NativeGalleryReceiveConsent>?>()
            NativeGalleryReceiveConsent.request(f.activity, "Native own PC", kind, configurer, f.book()) { result.set(it) }
            org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog().getButton(android.content.DialogInterface.BUTTON_POSITIVE).performClick()
            Shadows.shadowOf(Looper.getMainLooper()).idle()
            return result.get()!!.getOrThrow()
        }
        fun sendPc() {
            val packet = pc.packet()
            runtime.observeControls(link.receive(DeviceFileControlEnvelope.create(packet)))
            pc.markSent(packet)
        }
        fun withdrawPcSend() {
            pcLocal = NativeLocalFileGrant(DeviceFileGrantState(4, "c".repeat(64), false, true), pcLocal.owner, true)
            sendPc()
        }
        fun pcSendOnly() {
            pcLocal = NativeLocalFileGrant(DeviceFileGrantState(4, "e".repeat(64), true, false), pcLocal.owner, true); handshake()
        }
        fun assertReceiveOnly() {
            val channel = NativeGalleryFileRuntime::class.java.getDeclaredField("controls").apply { isAccessible = true }.get(runtime) as NativeFileControlChannel
            val local = NativeFileControlSession::class.java.getDeclaredField("local").apply { isAccessible = true }.get(channel.session) as NativeLocalFileGrant
            assertFalse(local.grants.sendFiles); assertTrue(local.grants.receiveFiles)
            assertTrue(pcLocal.grants.sendFiles); assertFalse(pcLocal.grants.receiveFiles)
        }
        fun completePcUpload() {
            val incoming = startDispatched(pcOffer()); check(incoming.awaitIoEnded(5000)); check(incoming.nativeFailure() == null)
            check(incoming.actualSavedOutput() != null); check(incoming.awaitAutomaticReadbackStart(5000))
            val read = incoming.automaticReadbackRun()!!; check(read.awaitIoEnded(5000)); check(read.nativeFailure() == null); check(read.actualReadbackOutput() != null)
        }
        val archiveRoot: File get() = File(f.app.noBackupFilesDir, "native-media-recovery")
        fun archiveSelection(): NativeGalleryPcArchiveSelection {
            val original = nativeConnection() // Same native UI-thread binding as the normal connection owner.
            return f.io {
                original.preparePcArchiveSelection(GalleryMediaType.IMAGES, f.book(),
                    NativeGalleryTrashBookPermit.capture(f.documents) { f.unlocked })
            }
        }
        fun archive(fingerprint: String = published().fingerprint): NativeGalleryPublishedReadRun {
            val selected = published(); val permit = NativeGalleryTrashBookPermit.capture(f.documents) { f.unlocked }
            return f.io { nativeConnection().archivePublishedPc(GalleryMediaType.IMAGES, selected.id, fingerprint, f.book(), permit) }.also { inspection = it }
        }
        fun operationBinding(selected: DeviceFileManifest = manifest): NativeFileOperationBinding {
            val channel = NativeGalleryFileRuntime::class.java.getDeclaredField("controls").apply { isAccessible = true }.get(runtime) as NativeFileControlChannel
            return channel.session.operationBinding(selected.fingerprint)!!
        }
        fun rotatePcSession() {
            val own = DeviceFileControlEnvelope.validate(link.frames.last { it["kind"] == JsonPrimitive(DeviceFileControl.KIND) })
            val packet = pc.packet().copy(sessionEpoch = "a".repeat(64), sequence = 1, echo = own.challenge)
            assertTrue(runtime.observeControls(link.receive(DeviceFileControlEnvelope.create(packet))))
            runtime.sendControls()
        }
        fun answer(message: JsonObject) {
            val request = DeviceFileChunkEnvelope.parseRequest(message); val offset = request.chunkIndex * 65536
            val bytes = servingMembers[request.fileId] ?: servingRaw
            val response = DeviceFileChunkEnvelope.response(request, bytes.copyOfRange(offset, minOf(bytes.size, offset + 65536)))
            val current = connection
            if (current == null) assertTrue(runtime.observeIncomingChunk(link.channel, link.receive(response)))
            else assertNull(current.receiveIncomingMedia(link.channel, link.receive(response)) { error("Chunk dispatcher must not capture a new book") })
        }
        fun start(): NativeGalleryIncomingRun = runtime.beginIncoming(DeviceFileOfferEnvelope.create(manifest), GalleryMediaType.IMAGES,
            mapOf("1".repeat(32) to "image/png"), f.book()).also { run = it }
        fun mediaOffer(settings: JsonObject = token.body): JsonObject {
            val offer = DeviceFileOfferEnvelope.create(manifest)
            return JsonObject(offer + mapOf("kind" to JsonPrimitive(MediaOfferEnvelope.KIND), "body" to buildJsonObject {
                put("format", 1); put("offer", offer.getValue("body")); put("settings", settings); put("media_type", "images")
                put("mime_types", buildJsonObject { put("1".repeat(32), "image/png") }); put("originals", buildJsonObject {})
            }))
        }
        fun startMedia(offer: JsonObject = mediaOffer()) = runtime.beginIncomingMediaOffer(link.receive(offer), f.book()).also { run = it }
        fun pcOffer(selected: DeviceFileManifest = manifest, origin: String = "a".repeat(64), previous: String? = null): JsonObject {
            val offer = DeviceFileOfferEnvelope.create(selected)
            return JsonObject(offer + mapOf("kind" to JsonPrimitive(MediaOfferEnvelope.KIND), "body" to buildJsonObject {
                put("format", 2); put("offer", offer.getValue("body")); put("settings", token.body); put("media_type", kind.uriSegment)
                put("mime_types", buildJsonObject { put("1".repeat(32), mime) }); put("originals", buildJsonObject {})
                put("pc_origins", buildJsonObject { put("1".repeat(32), buildJsonObject {
                    put("format", 1); put("origin_sha256", origin); put("previous_publication_sha256", previous?.let(::JsonPrimitive) ?: JsonNull)
                }) })
            }))
        }
        fun forkManifest(): DeviceFileManifest {
            val raw = DeviceFileOfferEnvelope.create(manifest).getValue("body").jsonObject.getValue("manifest").jsonObject
            return DeviceFileManifest.parse(JsonObject(raw + mapOf("source_id" to JsonPrimitive(java.util.UUID.randomUUID().toString().replace("-", "")),
                "transfer_id" to JsonPrimitive(java.util.UUID.randomUUID().toString().replace("-", "")))))
        }
        fun successorOffer(): JsonObject {
            val previous = published()
            val bitmap = android.graphics.Bitmap.createBitmap(8, 8, android.graphics.Bitmap.Config.ARGB_8888).apply { eraseColor(0xff57a836.toInt()) }
            servingRaw = try { java.io.ByteArrayOutputStream().use { output ->
                check(bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, output)); output.toByteArray()
            } } finally { bitmap.recycle() }
            val old = DeviceFileOfferEnvelope.create(manifest).getValue("body").jsonObject.getValue("manifest").jsonObject
            val file = old.getValue("files").jsonArray.single().jsonObject
            val successor = DeviceFileManifest.parse(JsonObject(old + mapOf("transfer_id" to JsonPrimitive("9".repeat(32)),
                "source_id" to JsonPrimitive("8".repeat(32)), "total_bytes" to JsonPrimitive(servingRaw.size),
                "files" to JsonArray(listOf(JsonObject(file + mapOf("size" to JsonPrimitive(servingRaw.size),
                    "sha256" to JsonPrimitive(NativeHex.lower(java.security.MessageDigest.getInstance("SHA-256").digest(servingRaw))))))))))
            return link.receive(pcOffer(successor, previous = previous.fingerprint))
        }
        fun nativeConnection(): NativeGalleryFileConnection = connection ?: NativeGalleryFileConnection(link.channel, requireIncomingAgreement = {
            check(Looper.myLooper() != Looper.getMainLooper())
            if (!incomingAgreement) DeviceFileControl.fail("gallery_incoming_current_intent_required")
        }, requestPcReplacement = { connection, message ->
            (pcOfferUi ?: error("No PC replacement UI attached"))(connection, message)
        }, privatePcVideoIntent = if (kind == GalleryMediaType.VIDEO) ({ incomingToken as? MediaSyncTransport.IntentToken })
            else null, privatePcImageBatchIntent = { if (imageBatchReady) incomingToken as? MediaSyncTransport.IntentToken else null }) { }.also {
            it.bind(runtime); connection = it
        }
        fun startDispatched(offer: JsonObject = mediaOffer()) = checkNotNull(nativeConnection().receiveIncomingMedia(link.channel, link.receive(offer), f::book)).also { run = it }
        fun published(): GalleryIncomingPublication {
            val id = f.rows().keys.single { it.startsWith(GalleryIncomingPublication.PREFIX) }.removePrefix(GalleryIncomingPublication.PREFIX)
            return f.index.incomingPublication(id)!!
        }
        fun inspect(selected: GalleryIncomingPublication = published()) = runtime.beginPublishedInspection(selected.id, selected.fingerprint,
            f.book()).also { inspection = it }
        fun readbackOffer() = link.receive(DeviceFileOfferEnvelope.create(manifest))
        fun readback(selected: GalleryIncomingPublication = published(), offer: JsonObject = readbackOffer()) =
            runtime.beginPublishedReadback(link.channel, offer, selected.id, selected.fingerprint, f.book()).also { inspection = it }
        fun readbackBinding(token: String) = pc.binding(token, senderIsLocal = true)!!
        override fun close() {
            runtime.revokeControl()
            run?.let { check(it.awaitIoEnded(10000)) }
            run?.takeIf { it.automaticReadbackRequested }?.let {
                check(it.awaitAutomaticReadbackStart(5000))
                runCatching { it.automaticReadbackRun() }.getOrNull()?.let { read -> check(read.awaitIoEnded(10000)) }
            }
            inspection?.let { check(it.awaitIoEnded(10000)) }
            connection?.close(); runtime.close(); pc.close(); f.close(); link.close()
            Shadows.shadowOf(Looper.getMainLooper()).idle()
        }
    }

    @Test fun originalPcImageBatchSendsSavedThenOneCompleteV2Readback() = checkOriginalPcImageBatch(changeEarlierRow = false)

    @Test fun originalPcImageBatchNeverSendsReadbackAfterEarlierRowChanges() = checkOriginalPcImageBatch(changeEarlierRow = true)

    @Test fun originalPcImageBatchWithLaterCollisionLeavesNoNewReservations() =
        checkOriginalPcImageBatch(changeEarlierRow = false, collideWithPriorOrigin = true)

    private fun checkOriginalPcImageBatch(changeEarlierRow: Boolean, collideWithPriorOrigin: Boolean = false) {
        Harness().use { h ->
            if (collideWithPriorOrigin) h.completePcUpload()
            val priorPublications = h.f.index.incomingPublications().map { it.body }
            val secondName = "second.png"
            val secondId = "4".repeat(32)
            val bitmap = android.graphics.Bitmap.createBitmap(16, 16, android.graphics.Bitmap.Config.ARGB_8888)
            val secondBytes = try {
                bitmap.eraseColor(0xff25a426.toInt())
                java.io.ByteArrayOutputStream().use {
                    check(bitmap.compress(android.graphics.Bitmap.CompressFormat.PNG, 100, it))
                    it.toByteArray()
                }
            } finally { bitmap.recycle() }
            val first = h.manifest.files.single()
            val secondWire = h.helper.manifest(h.f.pc.deviceId, secondBytes, secondName).wire().getValue("files").jsonArray.single().jsonObject
            val joined = DeviceFileManifest.parse(JsonObject(h.manifest.wire() + mapOf(
                "transfer_id" to JsonPrimitive("5".repeat(32)), "source_id" to JsonPrimitive("6".repeat(32)),
                "total_bytes" to JsonPrimitive(h.raw.size + secondBytes.size),
                "files" to JsonArray(h.manifest.wire().getValue("files").jsonArray + JsonObject(secondWire + ("id" to JsonPrimitive(secondId)))))))
            h.servingMembers = mapOf(first.id to h.raw, secondId to secondBytes)
            val secondFile = File(h.f.root, secondName)
            val secondProvider = GalleryIncomingRowsTest.Provider(h.f.app, payload = secondFile, rowId = 100).apply { allowPublish = true }
            ShadowContentResolver.registerProviderInternal("media", GalleryIncomingRowsTest.BatchProvider(h.f.app,
                mapOf(first.path to h.provider, secondName to secondProvider), mapOf("99" to h.provider, "100" to secondProvider)))
            val standardOffer = DeviceFileOfferEnvelope.create(joined)
            val offer = JsonObject(standardOffer + mapOf("kind" to JsonPrimitive(MediaOfferEnvelope.KIND), "body" to buildJsonObject {
                put("format", 3); put("offer", standardOffer.getValue("body")); put("settings", h.token.body); put("media_type", "images")
                put("mime_types", buildJsonObject { for (id in h.servingMembers.keys) put(id, "image/png") })
                put("originals", buildJsonObject {})
                put("pc_origins", buildJsonObject {
                    for ((index, id) in h.servingMembers.keys.withIndex()) put(id, buildJsonObject {
                        val origin = if (collideWithPriorOrigin && id == secondId) "a" else (index + 1).toString()
                        put("format", 1); put("origin_sha256", origin.repeat(64)); put("previous_publication_sha256", JsonNull)
                    })
                })
            }))
            h.pcSendOnly(); h.nativeConnection()
            val framesBefore = h.link.frames.size
            assertThrows(PhotoFolderScopeError::class.java) { h.f.io { h.startDispatched(offer) } }
            assertEquals(framesBefore, h.link.frames.size)
            val priorInserts = if (collideWithPriorOrigin) 1 else 0
            assertEquals(priorInserts, h.provider.inserts + secondProvider.inserts)
            h.imageBatchReady = true
            val previous = h.link.onMessage
            h.link.onMessage = { message ->
                previous(message)
                if (message.string("kind") == DeviceFileSavedEnvelope.KIND) {
                    assertDurablePcSaved(h, joined, offer, message)
                    if (changeEarlierRow) secondProvider.afterReadOpen = { h.provider.generation++ }
                }
            }
            val run = h.f.io { h.startDispatched(offer) }
            assertTrue(run.awaitIoEnded(10000))
            if (collideWithPriorOrigin) {
                assertEquals("gallery_incoming_pc_origin_held", (run.nativeFailure() as PhotoFolderScopeError).code)
                assertNull(run.actualSavedOutput())
                assertEquals(framesBefore, h.link.frames.size)
                assertEquals(priorInserts, h.provider.inserts + secondProvider.inserts)
                assertEquals("A held batch must not reserve an unrelated new file", priorPublications,
                    h.f.index.incomingPublications().map { it.body })
                assertArrayEquals(h.raw, h.file.readBytes())
                return
            }
            run.nativeFailure()?.let { throw it }
            val savedMessage = run.actualSavedOutput()!!
            val saved = DeviceFileSavedEnvelope.parse(savedMessage, joined)
            assertTrue(run.awaitAutomaticReadbackStart(5000))
            val readback = run.automaticReadbackRun()!!.also { h.inspection = it }
            assertTrue(readback.awaitIoEnded(10000))
            val wireReadbacks = h.link.frames.drop(framesBefore).filter { it.string("kind") == DevicePublishedBatchReadbackEnvelope.KIND }
            if (changeEarlierRow) {
                assertNotNull(readback.nativeFailure()); assertNull(readback.actualReadbackOutput()); assertTrue(wireReadbacks.isEmpty())
            } else {
                readback.nativeFailure()?.let { throw it }
                val message = wireReadbacks.single()
                val body = message.getValue("body").jsonObject
                val report = DevicePublishedBatchReadbackEnvelope.parse(message, standardOffer,
                    h.readbackBinding(body.string("destination_token")), GalleryMediaType.IMAGES)
                assertEquals(message, readback.actualReadbackOutput())
                assertEquals(offer["message_id"], report.body["offer_id"])
                assertEquals(saved.members.associate { it.fileId to it.receiptSha256 },
                    body.getValue("members").jsonObject.mapValues { it.value.jsonObject.string("publication_sha256") })
                assertTrue(h.link.frames.indexOf(savedMessage) in 0 until h.link.frames.indexOf(message))
                assertTrue(message.long("expires_ms") <= saved.expires)
                assertFreshPcSavedReadback(h, offer, joined, savedMessage, GalleryMediaType.IMAGES, 2)
            }
            assertArrayEquals(h.raw, h.file.readBytes()); assertArrayEquals(secondBytes, secondFile.readBytes())
            assertEquals(2, h.provider.inserts + secondProvider.inserts)
            assertEquals(2, h.provider.publishes + secondProvider.publishes)
            assertEquals(0, h.provider.rwOpens + secondProvider.rwOpens)
        }
    }

    private fun assertDurablePcSaved(h: Harness, manifest: DeviceFileManifest, offer: JsonObject, saved: JsonObject) {
        val expected = DeviceFileSavedEnvelope.parse(saved, manifest).members.map { it.receiptSha256 }
        PhotoSourceJobIndex.openExisting(h.f.indexRoot, h.f.protection).use { reopened ->
            assertEquals(expected, reopened.incomingPcSaved(manifest, offer, saved)?.map { it.fingerprint })
            val differentId = JsonPrimitive(java.util.UUID.randomUUID().toString())
            val differentEnvelope = JsonObject(saved + ("message_id" to differentId))
            assertThrows(PhotoFolderScopeError::class.java) { reopened.incomingPcSaved(manifest, offer, differentEnvelope) }
            val outerBody = JsonObject(offer.getValue("body").jsonObject + ("settings" to JsonObject(emptyMap())))
            val differentOffer = JsonObject(offer + ("body" to outerBody))
            assertThrows(PhotoFolderScopeError::class.java) { reopened.incomingPcSaved(manifest, differentOffer, saved) }
        }
    }

    internal fun assertFreshPcSavedReadback(h: Harness, offer: JsonObject, manifest: DeviceFileManifest,
        saved: JsonObject, kind: GalleryMediaType, format: Int) {
        h.f.io { h.runtime.revokeReceiving(h.runtime.savedPolicy(), kind, h.f.book()) }
        h.handshake()
        val consent = h.positive(kind)
        h.f.io { h.runtime.grantReceiving(h.runtime.savedPolicy(), consent) }
        h.handshake()
        val current = h.operationBinding(manifest).binding
        val previous = DeviceFileSavedEnvelope.parse(saved, manifest, saved.long("created_ms"))
        assertNotEquals(previous.permissionEpoch, current.permissionEpoch)
        val nonce = "e".repeat(64)
        val request = TelefonNachrichten.message(NativeGallerySavedReadbackRequest.KIND, buildJsonObject {
            put("format", 1)
            put("offer", offer)
            put("saved", saved)
            put("nonce", nonce)
            put("binding_sha256", DeviceFileControl.digest(
                "magnolie-pc-saved-readback-control-v1\u0000", current.snapshot()))
        }, DeviceFileControl.MAX_TTL_MS, System.currentTimeMillis())
        val frames = h.link.frames.size
        val protectedRows = h.f.rows()
        val run = h.f.io {
            h.runtime.beginSavedPcReadback(h.link.channel, h.link.receive(request), h.f.book(), mixed = false) { h.token }
        }.also { h.inspection = it }
        assertTrue(run.awaitIoEnded(10000))
        run.nativeFailure()?.let { throw it }
        val response = run.actualReadbackOutput()!!
        assertEquals(listOf(response), h.link.frames.drop(frames))
        assertEquals(DevicePublishedReadbackEnvelope.KIND, response.string("kind"))
        val body = response.getValue("body").jsonObject
        assertEquals(JsonPrimitive(format), body["format"])
        assertEquals(JsonPrimitive(nonce), body["readback_nonce"])
        assertEquals(JsonPrimitive(current.permissionEpoch), body["permission_epoch"])
        assertEquals(offer["message_id"], body["offer_id"])
        assertEquals(protectedRows, h.f.rows())
        assertThrows(PhotoFolderScopeError::class.java) {
            h.f.io {
                h.runtime.beginSavedPcReadback(h.link.channel, h.link.receive(request), h.f.book(), mixed = false) { h.token }
            }
        }
    }

    internal fun originalMp4(): ByteArray = java.util.Base64.getMimeDecoder().decode("""
        AAAAIGZ0eXBpc29tAAACAGlzb21pc28yYXZjMW1wNDEAAAMVbW9vdgAAAGxtdmhkAAAAAAAAAAAAAAAAAAAD6AAAA+gAAQAAAQAAAAAA
        AAAAAAAAAAEAAAAAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAgAAAj90cmFr
        AAAAXHRraGQAAAADAAAAAAAAAAAAAAABAAAAAAAAA+gAAAAAAAAAAAAAAAAAAAAAAAEAAAAAAAAAAAAAAAAAAAABAAAAAAAAAAAAAAAA
        AABAAAAAABAAAAAQAAAAAAAkZWR0cwAAABxlbHN0AAAAAAAAAAEAAAPoAAAAAAABAAAAAAG3bWRpYQAAACBtZGhkAAAAAAAAAAAAAAAA
        AABAAAAAQABVxAAAAAAALWhkbHIAAAAAAAAAAHZpZGUAAAAAAAAAAAAAAABWaWRlb0hhbmRsZXIAAAABYm1pbmYAAAAUdm1oZAAAAAEA
        AAAAAAAAAAAAACRkaW5mAAAAHGRyZWYAAAAAAAAAAQAAAAx1cmwgAAAAAQAAASJzdGJsAAAAvnN0c2QAAAAAAAAAAQAAAK5hdmMxAAAA
        AAAAAAEAAAAAAAAAAAAAAAAAAAAAABAAEABIAAAASAAAAAAAAAABFUxhdmM2MC4zMS4xMDIgbGlieDI2NAAAAAAAAAAAAAAAGP//AAAA
        NGF2Y0MBZAAK/+EAF2dkAAqs2V7ARAAAAwAEAAADAAg8SJZYAQAGaOvjyyLA/fj4AAAAABBwYXNwAAAAAQAAAAEAAAAUYnRydAAAAAAA
        AADQAAAA0AAAABhzdHRzAAAAAAAAAAEAAAABAABAAAAAABxzdHNjAAAAAAAAAAEAAAABAAAAAQAAAAEAAAAUc3RzegAAAAAAAAAaAAAA
        AQAAABRzdGNvAAAAAAAAAAEAAANFAAAAYnVkdGEAAABabWV0YQAAAAAAAAAhaGRscgAAAAAAAAAAbWRpcmFwcGwAAAAAAAAAAAAAAAAt
        aWxzdAAAACWpdG9vAAAAHWRhdGEAAAABAAAAAExhdmY2MC4xNi4xMDAAAAAIZnJlZQAAACJtZGF0AAAAFmWIhAAV//7sz34FNyA8i/WU
        CHS1b4E=
    """.trimIndent())

    internal fun prepareVideoMetadata(provider: GalleryIncomingRowsTest.Provider, file: File) {
        provider.afterReadOpen = {
            val source = org.robolectric.shadows.util.DataSource.toDataSource(provider.lastReadDescriptor!!, 0, file.length())
            val metadata = android.media.MediaMetadataRetriever::class.java
            mapOf("MIMETYPE" to "video/mp4", "HAS_VIDEO" to "yes", "VIDEO_WIDTH" to "16",
                "VIDEO_HEIGHT" to "16", "DURATION" to "1000").forEach { (key, value) ->
                org.robolectric.shadows.ShadowMediaMetadataRetriever.addMetadata(source, metadata.getField("METADATA_KEY_$key").getInt(null), value)
            }
            org.robolectric.shadows.ShadowMediaExtractor.addTrack(source,
                android.media.MediaFormat.createVideoFormat("video/avc", 16, 16), byteArrayOf())
        }
    }

    @Test fun privateVideoDispatcherUsesSeparateReceiveThenOffersExactSavedAndReadback() {
        Harness(localConsent = false, videoBytes = originalMp4()).use { h ->
            h.pcSendOnly()
            h.nativeConnection()
            fun start(packet: JsonObject) = h.f.io { h.startDispatched(packet) }
            val before = h.link.frames.size
            val noReceive = start(h.pcOffer())
            assertTrue(noReceive.awaitIoEnded(10000))
            assertNotNull(noReceive.nativeFailure())
            assertNull(noReceive.actualSavedOutput())
            assertEquals(before, h.link.frames.size)
            assertEquals(0, h.provider.inserts)

            val consent = h.positive(GalleryMediaType.VIDEO)
            h.f.io { h.runtime.grantReceiving(h.runtime.savedPolicy(), consent) }
            h.handshake()
            h.assertReceiveOnly()
            prepareVideoMetadata(h.provider, h.file)
            val packet = h.pcOffer()
            val previous = h.link.onMessage
            h.link.onMessage = { message ->
                previous(message)
                if (message.string("kind") == DeviceFileSavedEnvelope.KIND) assertDurablePcSaved(h, h.manifest, packet, message)
            }
            val run = start(packet)
            assertTrue(run.awaitIoEnded(10000)); run.nativeFailure()?.let { throw it }
            val saved = DeviceFileSavedEnvelope.parse(run.actualSavedOutput()!!, h.manifest)
            assertTrue(run.awaitAutomaticReadbackStart(5000))
            val readback = run.automaticReadbackRun()!!.also { h.inspection = it }
            assertTrue(readback.awaitIoEnded(10000)); readback.nativeFailure()?.let { throw it }
            val response = readback.actualReadbackOutput()!!
            val body = response.getValue("body").jsonObject
            val offer = MediaOfferEnvelope.validatePrivatePcVideoOriginal(packet, h.f.pc.deviceId, h.identity.deviceId).offer
            DevicePublishedReadbackEnvelope.parse(response, offer,
                h.readbackBinding(body.string("destination_token")), GalleryMediaType.VIDEO)
            assertEquals(packet["message_id"], body["offer_id"])
            assertEquals(saved.members.single().receiptSha256, body.string("publication_sha256"))
            assertTrue(response.long("expires_ms") <= saved.expires && saved.expires <= packet.long("expires_ms"))
            assertFreshPcSavedReadback(h, packet, h.manifest, run.actualSavedOutput()!!, GalleryMediaType.VIDEO, 1)
            assertArrayEquals(h.raw, h.file.readBytes())
            assertEquals(1, h.provider.inserts)
            assertEquals(1, h.provider.publishes)
            assertEquals(0, h.provider.rwOpens)
        }
    }

    @Test fun privateVideoDispatcherWakesPendingChunkWhenTheOriginalIntentChanges() {
        Harness(localConsent = false, videoBytes = originalMp4()).use { h ->
            h.pcSendOnly()
            val connection = h.nativeConnection()
            val consent = h.positive(GalleryMediaType.VIDEO)
            h.f.io { h.runtime.grantReceiving(h.runtime.savedPolicy(), consent) }
            h.handshake()
            h.respond = false
            val run = h.f.io { h.startDispatched(h.pcOffer()) }
            assertTrue(h.requested.await(5000, TimeUnit.MILLISECONDS))
            h.incomingToken = MediaSyncTransport.IntentToken(h.token.body)
            h.f.io { connection.retireChangedPrivatePcReceive() }
            assertTrue(run.awaitIoEnded(5000))
            assertTrue(run.cancelRequested)
            assertNull(run.actualSavedOutput())
            assertEquals(0, h.provider.publishes)
            assertEquals(0, h.provider.rwOpens)
        }
    }

    @Test fun mediaOfferWrapperUsesActualEncryptedNativeIncomingAndPreservesOfferIdThroughSaved() {
        Harness().use { h ->
            val offer = h.mediaOffer(); val run = h.startMedia(offer)
            assertTrue(run.awaitIoEnded(10000)); assertNull(run.nativeFailure()); assertNotNull(run.actualSavedOutput())
            val acceptance = h.link.frames.single { it["kind"] == JsonPrimitive(DeviceFileAcceptanceEnvelope.KIND) }
            assertEquals(offer["message_id"], acceptance.getValue("body").jsonObject["offer_id"])
            assertArrayEquals(h.raw, h.file.readBytes()); assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.publishes)
            assertTrue(h.link.frames.any { it["kind"] == JsonPrimitive(DeviceFileChunkEnvelope.REQUEST) })
            assertEquals(JsonPrimitive(DeviceFileSavedEnvelope.KIND), run.actualSavedOutput()!!["kind"])
        }
    }

    @Test fun opaquePcOriginPublishesOnceAndForkedOrPredecessorVersionsCannotCreateAnotherGalleryRow() {
        Harness().use { h ->
            val first = h.startMedia(h.pcOffer())
            assertTrue(first.awaitIoEnded(10000)); assertNull(first.nativeFailure()); assertNotNull(first.actualSavedOutput())
            val selected = h.published()
            assertEquals(JsonPrimitive(3), selected.body["format"]); assertEquals("a".repeat(64), selected.pcOrigin!!.origin)
            assertNull(selected.pcOrigin!!.previousPublication); assertNull(selected.knownOriginalId)
            assertEquals(selected.fingerprint, first.actualSavedOutput()!!.getValue("body").jsonObject.getValue("receipts").jsonArray.single().jsonObject.string("receipt_sha256"))
            assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.publishes); assertArrayEquals(h.raw, h.file.readBytes())
            val rows = h.f.rows(); val reads = h.provider.readOpens; val frames = h.link.frames.size
            for (previous in listOf(null, "b".repeat(64), selected.fingerprint)) {
                val next = h.startMedia(h.pcOffer(h.forkManifest(), previous = previous))
                assertTrue(next.awaitIoEnded(10000)); assertNotNull(next.nativeFailure()); assertNull(next.actualSavedOutput())
                assertEquals(rows, h.f.rows()); assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.publishes)
                assertEquals(reads, h.provider.readOpens); assertArrayEquals(h.raw, h.file.readBytes())
            }
            val wrongOrigin = h.startMedia(h.pcOffer(h.forkManifest(), "c".repeat(64), selected.fingerprint))
            assertTrue(wrongOrigin.awaitIoEnded(10000)); assertNotNull(wrongOrigin.nativeFailure())
            assertEquals(rows, h.f.rows()); assertEquals(1, h.provider.inserts)
            assertTrue(h.link.frames.drop(frames).none { it["kind"] == JsonPrimitive(DeviceFileAcceptanceEnvelope.KIND) ||
                it["kind"] == JsonPrimitive(DeviceFileChunkEnvelope.REQUEST) || it["kind"] == JsonPrimitive(DeviceFileSavedEnvelope.KIND) })
        }
    }

    @Test fun pendingPcOriginIsRetainedAndNewTransferIdsCannotBypassItsJournalReservation() {
        Harness().use { h ->
            h.respond = false
            val first = h.startMedia(h.pcOffer()); assertTrue(h.requested.await(5, TimeUnit.SECONDS))
            first.cancel(); assertTrue(first.awaitIoEnded(10000)); assertNull(first.actualSavedOutput())
            val rows = h.f.rows(); val pending = h.published()
            assertNotEquals("published", pending.state); assertEquals("a".repeat(64), pending.pcOrigin!!.origin)
            val inserts = h.provider.inserts; val opens = h.provider.writeOpens
            val next = h.startMedia(h.pcOffer(h.forkManifest()))
            assertTrue(next.awaitIoEnded(10000)); assertNotNull(next.nativeFailure()); assertNull(next.actualSavedOutput())
            assertEquals(rows, h.f.rows()); assertEquals(inserts, h.provider.inserts); assertEquals(opens, h.provider.writeOpens)
            assertEquals(0, h.provider.publishes)
        }
    }

    @Test fun nativeConnectionDispatcherRoutesMediaOfferAndEncryptedChunksToExactNativeWorker() {
        Harness().use { h ->
            val offer = h.mediaOffer(); val run = h.startDispatched(offer)
            assertTrue(run.awaitIoEnded(10000)); assertNull(run.nativeFailure()); assertNotNull(run.actualSavedOutput())
            assertArrayEquals(h.raw, h.file.readBytes()); assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.publishes)
            val acceptance = h.link.frames.single { it["kind"] == JsonPrimitive(DeviceFileAcceptanceEnvelope.KIND) }
            assertEquals(offer["message_id"], acceptance.getValue("body").jsonObject["offer_id"])
            assertTrue(run.awaitAutomaticReadbackStart(5000))
            val read = run.automaticReadbackRun()!!; assertTrue(read.awaitIoEnded(10000)); assertNull(read.nativeFailure())
            assertEquals(offer["message_id"], read.actualReadbackOutput()!!.getValue("body").jsonObject["offer_id"])
        }
    }

    @Test fun completedIncomingOwnerReadbackKeepsOriginalOfferPublicationAndChannelWithoutCallerMetadata() {
        Harness().use { h ->
            val offer = h.mediaOffer(); val run = h.startMedia(offer)
            assertTrue(run.awaitIoEnded(10000)); assertNull(run.nativeFailure())
            val read = h.f.io { run.beginPublishedReadback() }.also { h.inspection = it }
            assertTrue(read.awaitIoEnded(10000)); assertNull(read.nativeFailure())
            val output = read.actualReadbackOutput()!!; val body = output.getValue("body").jsonObject
            assertEquals(offer["message_id"], body["offer_id"])
            assertEquals(JsonPrimitive(h.published().fingerprint), body["publication_sha256"])
            val binding = h.readbackBinding(body.string("destination_token"))
            val ordinaryOffer = MediaOfferEnvelope.validate(offer, h.f.pc.deviceId, h.identity.deviceId).offer
            val parsed = DevicePublishedReadbackEnvelope.parse(output, ordinaryOffer, binding, GalleryMediaType.IMAGES)
            assertFalse(parsed.grantsWriteAuthority); assertFalse(parsed.isSavedReceipt); assertFalse(parsed.allowsChunkOutput)
            assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.publishes)
            assertThrows(PhotoFolderScopeError::class.java) { h.f.io { run.beginPublishedReadback() } }
        }
    }

    @Test fun pendingCanceledOrMetadataOnlyIncomingCannotStartCompletedReadback() {
        Harness().use { h ->
            h.respond = false
            val run = h.startDispatched(); assertTrue(h.requested.await(5, TimeUnit.SECONDS))
            assertThrows(PhotoFolderScopeError::class.java) { h.f.io { run.beginPublishedReadback() } }
            run.cancel(); assertTrue(run.awaitIoEnded(10000))
            assertThrows(PhotoFolderScopeError::class.java) { h.f.io { run.beginPublishedReadback() } }
            assertTrue(h.link.frames.none { it["kind"] == JsonPrimitive(DevicePublishedReadbackEnvelope.KIND) })
        }
        val metadataOnly = NativeGalleryIncomingRun(Any())
        metadataOnly.finish(buildJsonObject { put("kind", DeviceFileSavedEnvelope.KIND) }, null)
        metadataOnly.markIoEnded(); metadataOnly.ioDrained()
        assertThrows(PhotoFolderScopeError::class.java) { metadataOnly.beginPublishedReadback() }
    }

    @Test fun completedIncomingReadbackCannotReplaceOriginalBookOrRevokedControlOwner() {
        for (withdrawBook in listOf(false, true)) Harness().use { h ->
            val run = h.startMedia(); assertTrue(run.awaitIoEnded(10000)); assertNull(run.nativeFailure())
            if (withdrawBook) h.f.currentDocuments = null else h.withdrawPcSend()
            assertThrows(PhotoFolderScopeError::class.java) { h.f.io { run.beginPublishedReadback() } }
            assertTrue(h.link.frames.none { it["kind"] == JsonPrimitive(DevicePublishedReadbackEnvelope.KIND) })
            assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.publishes)
        }
    }

    @Test fun automaticReadbackRechecksNativeAgreementAfterSavedWithoutChangingThePublishedFile() {
        Harness().use { h ->
            val observe = h.link.onMessage
            h.link.onMessage = { message ->
                observe(message)
                if (message.string("kind") == DeviceFileSavedEnvelope.KIND) h.incomingAgreement = false
            }
            val run = h.startDispatched(); assertTrue(run.awaitIoEnded(10000)); assertNotNull(run.actualSavedOutput())
            assertTrue(run.awaitAutomaticReadbackStart(5000))
            assertThrows(PhotoFolderScopeError::class.java) { run.automaticReadbackRun() }
            assertTrue(h.link.frames.none { it["kind"] == JsonPrimitive(DevicePublishedReadbackEnvelope.KIND) })
            assertArrayEquals(h.raw, h.file.readBytes()); assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.publishes)
        }
    }

    @Test fun automaticReadbackCancellationRetainsTheActualBlockedOutputOwnerUntilDrain() {
        Harness().use { h ->
            val entered = CountDownLatch(1); val release = CountDownLatch(1); val observe = h.link.onMessage
            h.link.onMessage = { message ->
                observe(message)
                if (message.string("kind") == DevicePublishedReadbackEnvelope.KIND) { entered.countDown(); check(release.await(8, TimeUnit.SECONDS)) }
            }
            val run = h.startDispatched()
            try {
                assertTrue(entered.await(5, TimeUnit.SECONDS)); assertTrue(run.awaitAutomaticReadbackStart(5000))
                val read = run.automaticReadbackRun()!!
                run.cancel(); assertTrue(read.cancelRequested); assertFalse(read.ioEnded)
                val probe = Any(); assertFalse(NativeGalleryMediaIoLane.acquire(probe))
            } finally { release.countDown() }
            val read = run.automaticReadbackRun()!!; assertTrue(read.awaitIoEnded(5000)); assertNull(read.actualReadbackOutput())
            assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.publishes); assertArrayEquals(h.raw, h.file.readBytes())
        }
    }

    @Test fun nativeIncomingDispatcherCannotCreateRightsFromForeignConnectionOrdinaryOfferOrSourceOnlyFactory() {
        Harness().use { h ->
            NativeGalleryIncomingTransferTest.Link().use { foreign ->
                assertThrows(PhotoFolderScopeError::class.java) {
                    h.nativeConnection().receiveIncomingMedia(foreign.channel, h.mediaOffer()) { error("Foreign channel reached native book capture") }
                }
            }
            assertThrows(PhotoFolderScopeError::class.java) {
                h.nativeConnection().receiveIncomingMedia(h.link.channel, DeviceFileOfferEnvelope.create(h.manifest)) { error("Ordinary offer reached media receiving") }
            }
            assertEquals(0, h.provider.inserts); assertEquals(0, h.provider.writeOpens)
        }
        Harness(joined = false).use { h ->
            assertThrows(PhotoFolderScopeError::class.java) { h.startDispatched() }
            assertEquals(0, h.provider.inserts); assertEquals(0, h.provider.publishes)
        }
    }

    @Test fun mediaOfferWrapperCannotSubstituteCurrentIntentInventoryProofOrNativeReceivingConsent() {
        Harness().use { h ->
            val changed = MediaSyncSettings.change(h.token.body, "11111111-1111-4111-8111-111111111111", "22222222-2222-4222-8222-222222222222",
                "photos_only", JsonPrimitive(true))
            assertThrows(PhotoFolderScopeError::class.java) { h.startMedia(h.mediaOffer(changed)) }
            assertEquals(0, h.provider.inserts); assertEquals(0, h.provider.writeOpens)
        }
        Harness(collectionMode = "phone_inventory").use { h ->
            assertThrows(PhotoFolderScopeError::class.java) { h.startMedia() }
            assertEquals(0, h.provider.inserts); assertEquals(0, h.provider.writeOpens)
        }
        Harness(localConsent = false).use { h ->
            val run = h.startMedia(); assertTrue(run.awaitIoEnded(5000)); assertNull(run.actualSavedOutput())
            assertEquals(0, h.provider.inserts); assertEquals(0, h.provider.publishes)
            assertTrue(h.link.frames.none { it["kind"] == JsonPrimitive(DeviceFileAcceptanceEnvelope.KIND) })
        }
    }

    @Test fun actualRuntimeInspectsPublishedOriginalAfterFreshReceiveBindingWithoutSavedOrJournalMutation() {
        Harness().use { h ->
            assertTrue(h.start().awaitIoEnded(10000)); val selected = h.published()
            h.f.io { h.runtime.revokeReceiving(h.runtime.savedPolicy(), GalleryMediaType.IMAGES, h.f.book()) }; h.handshake()
            val consent = h.positive()
            h.f.io { h.runtime.grantReceiving(h.runtime.savedPolicy(), consent) }; h.handshake()
            val before = h.f.rows(); val frames = h.link.frames.toList()
            val run = h.inspect(selected)
            assertTrue(run.awaitIoEnded(5000)); assertNull(run.nativeFailure())
            val result = run.observation()!!
            assertNull(run.actualReadbackOutput())
            assertEquals("image/png", result.mimeType); assertFalse(result.grantsWriteAuthority); assertFalse(result.isSavedReceipt)
            assertEquals(before, h.f.rows()); assertEquals(frames, h.link.frames)
            assertArrayEquals(h.raw, h.file.readBytes()); assertEquals(1, h.provider.inserts)
            assertEquals(1, h.provider.writeOpens); assertEquals(1, h.provider.publishes)
            assertThrows(PhotoFolderScopeError::class.java) { h.runtime.cancelPublishedInspection(NativeGalleryPublishedReadRun(Any())) }
        }
    }

    @Test fun publishedRuntimeRejectsStaleFingerprintMissingRightsAndSourceOnlyFactoryWithoutProviderIO() {
        Harness().use { h ->
            assertTrue(h.start().awaitIoEnded(10000)); val selected = h.published(); val reads = h.provider.readOpens
            val bad = h.runtime.beginPublishedInspection(selected.id, "f".repeat(64), h.f.book()).also { h.inspection = it }
            assertTrue(bad.awaitIoEnded(5000)); assertNull(bad.observation()); assertTrue(bad.nativeFailure() is PhotoFolderScopeError)
            h.f.io { h.runtime.revokeReceiving(h.runtime.savedPolicy(), GalleryMediaType.IMAGES, h.f.book()) }; h.handshake()
            val denied = h.inspect(selected); assertTrue(denied.awaitIoEnded(5000)); assertNull(denied.observation())
            assertTrue(denied.nativeFailure() is PhotoFolderScopeError); assertEquals(reads, h.provider.readOpens)
            assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.writeOpens); assertEquals(1, h.provider.publishes)
        }
        Harness(joined = false).use { h ->
            assertThrows(PhotoFolderScopeError::class.java) { h.runtime.beginPublishedInspection("a".repeat(64), "b".repeat(64), h.f.book()) }
            assertEquals(0, h.provider.inserts); assertEquals(0, h.provider.readOpens)
        }
    }

    @Test fun actualRuntimeReadbackModeOutputsOnlyFreshReadProofAfterPublishedRowAndRenewedControlAgreement() {
        Harness().use { h ->
            assertTrue(h.start().awaitIoEnded(10000)); val selected = h.published()
            h.f.io { h.runtime.revokeReceiving(h.runtime.savedPolicy(), GalleryMediaType.IMAGES, h.f.book()) }; h.handshake()
            val consent = h.positive(); h.f.io { h.runtime.grantReceiving(h.runtime.savedPolicy(), consent) }; h.handshake()
            val offer = h.readbackOffer(); val before = h.f.rows(); val frames = h.link.frames.toList()
            val run = h.readback(selected, offer)
            assertTrue(run.awaitIoEnded(5000)); assertNull(run.nativeFailure()); assertNull(run.observation())
            val output = run.actualReadbackOutput()!!; val body = output.getValue("body").jsonObject
            assertEquals(listOf(output), h.link.frames.drop(frames.size))
            assertEquals(DevicePublishedReadbackEnvelope.KIND, output.string("kind"))
            val parsed = DevicePublishedReadbackEnvelope.parse(output, offer, h.readbackBinding(body.string("destination_token")), GalleryMediaType.IMAGES)
            assertFalse(parsed.grantsWriteAuthority); assertFalse(parsed.isSavedReceipt); assertFalse(parsed.allowsChunkOutput)
            assertEquals(selected.fingerprint, body.string("publication_sha256"))
            assertNotEquals(selected.body.getValue("origin").jsonObject.getValue("binding").jsonObject.string("permission_epoch"), body.string("permission_epoch"))
            assertEquals(before, h.f.rows()); assertArrayEquals(h.raw, h.file.readBytes())
            assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.writeOpens); assertEquals(1, h.provider.publishes)
            assertEquals(1, h.link.frames.count { it.string("kind") == DeviceFileSavedEnvelope.KIND })
        }
    }

    @Test fun runtimeReadbackRejectsForeignChannelStaleSelectionExpiredOfferAndCurrentReceiveWithdrawal() {
        Harness().use { h ->
            assertTrue(h.start().awaitIoEnded(10000)); val selected = h.published(); val reads = h.provider.readOpens
            NativeGalleryIncomingTransferTest.Link().use { foreign ->
                assertThrows(PhotoFolderScopeError::class.java) {
                    h.runtime.beginPublishedReadback(foreign.channel, h.readbackOffer(), selected.id, selected.fingerprint, h.f.book())
                }
            }
            val stale = h.runtime.beginPublishedReadback(h.link.channel, h.readbackOffer(), selected.id, "f".repeat(64), h.f.book()).also { h.inspection = it }
            assertTrue(stale.awaitIoEnded(5000)); assertNull(stale.actualReadbackOutput()); assertTrue(stale.nativeFailure() is PhotoFolderScopeError)
            val expired = h.link.receive(DeviceFileOfferEnvelope.create(h.manifest, System.currentTimeMillis() - 70000))
            val old = h.readback(selected, expired); assertTrue(old.awaitIoEnded(5000)); assertNull(old.actualReadbackOutput())
            assertTrue(old.nativeFailure() is PhotoFolderScopeError)
            h.f.io { h.runtime.revokeReceiving(h.runtime.savedPolicy(), GalleryMediaType.IMAGES, h.f.book()) }; h.handshake()
            val denied = h.readback(selected); assertTrue(denied.awaitIoEnded(5000)); assertNull(denied.actualReadbackOutput())
            assertTrue(denied.nativeFailure() is PhotoFolderScopeError)
            assertEquals(reads, h.provider.readOpens); assertEquals(selected.body, h.f.index.incomingPublication(selected.id)!!.body)
            assertTrue(h.link.frames.none { it.string("kind") == DevicePublishedReadbackEnvelope.KIND })
        }
        Harness(joined = false).use { h ->
            assertThrows(PhotoFolderScopeError::class.java) { h.runtime.beginPublishedReadback(h.link.channel, h.readbackOffer(), "a".repeat(64), "b".repeat(64), h.f.book()) }
            assertEquals(0, h.provider.inserts); assertEquals(0, h.provider.readOpens)
        }
    }

    @Test fun runtimeReadbackCancelControlDecreaseAndCloseNeverReleaseActualBlockedEncryptedOutputEarly() {
        for (change in listOf("cancel", "control", "local", "close")) Harness().use { h ->
            assertTrue(h.start().awaitIoEnded(10000)); val selected = h.published()
            val entered = CountDownLatch(1); val release = CountDownLatch(1); val closed = java.util.concurrent.atomic.AtomicInteger()
            val observe = h.link.onMessage
            h.link.onMessage = { message ->
                observe(message)
                if (message.string("kind") == DevicePublishedReadbackEnvelope.KIND) { entered.countDown(); check(release.await(8, TimeUnit.SECONDS)) }
            }
            val run = h.readback(selected)
            try {
                assertTrue(entered.await(5, TimeUnit.SECONDS))
                assertThrows(PhotoFolderScopeError::class.java) { run.actualReadbackOutput() }
                assertThrows(PhotoFolderScopeError::class.java) { h.inspect(selected) }
                assertThrows(PhotoFolderScopeError::class.java) { h.start() }
                when (change) {
                    "cancel" -> h.runtime.cancelPublishedInspection(run)
                    "control" -> h.withdrawPcSend() // Actual independent encrypted incoming control.
                    "local" -> h.f.io { h.runtime.revokeReceiving(h.runtime.savedPolicy(), GalleryMediaType.IMAGES, h.f.book()) }
                    else -> assertFalse(h.runtime.closeWhenQuiescent { closed.incrementAndGet(); h.runtime.close() })
                }
                assertTrue(run.cancelRequested); assertFalse(run.ioEnded); assertEquals(0, closed.get())
                val probe = Any(); assertFalse(NativeGalleryMediaIoLane.acquire(probe))
            } finally { release.countDown() }
            assertTrue(run.awaitIoEnded(5000)); Shadows.shadowOf(Looper.getMainLooper()).idle(); h.link.onMessage = observe
            assertNull(run.actualReadbackOutput()); assertNull(run.observation()); assertNotNull(run.nativeFailure())
            if (change == "close") {
                assertEquals(1, closed.get()); assertThrows(PhotoFolderScopeError::class.java) { h.runtime.savedPolicy() }
            }
            assertEquals(selected.body, h.f.index.incomingPublication(selected.id)!!.body); assertArrayEquals(h.raw, h.file.readBytes())
            assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.writeOpens); assertEquals(1, h.provider.publishes)
            // The encrypted frame may already have arrived: no false 'unsent' claim.
            assertEquals(1, h.link.frames.count { it.string("kind") == DevicePublishedReadbackEnvelope.KIND })
            assertEquals(1, h.link.frames.count { it.string("kind") == DeviceFileSavedEnvelope.KIND })
        }
    }

    @Test fun runtimeReadbackBookAndDocumentWithdrawalCancelBeforeOutputWhileHoldingActualProviderLane() {
        for (change in listOf("book", "documents")) Harness().use { h ->
            assertTrue(h.start().awaitIoEnded(10000)); val selected = h.published(); val before = h.f.rows()
            val entered = CountDownLatch(1); val release = CountDownLatch(1)
            h.provider.beforeQuery = { entered.countDown(); check(release.await(8, TimeUnit.SECONDS)) }
            val run = h.readback(selected)
            try {
                assertTrue(entered.await(5, TimeUnit.SECONDS))
                if (change == "book") h.f.unlocked = false else h.f.currentDocuments = null
                h.runtime.incomingContextWithdrawn()
                assertTrue(run.cancelRequested); assertFalse(run.ioEnded)
                val probe = Any(); assertFalse(NativeGalleryMediaIoLane.acquire(probe))
            } finally { release.countDown() }
            assertTrue(run.awaitIoEnded(5000)); assertNull(run.actualReadbackOutput()); assertNull(run.observation()); assertNotNull(run.nativeFailure())
            assertTrue(h.link.frames.none { it.string("kind") == DevicePublishedReadbackEnvelope.KIND })
            assertEquals(before, h.f.rows()); assertArrayEquals(h.raw, h.file.readBytes())
            assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.writeOpens); assertEquals(1, h.provider.publishes)
        }
    }

    @Test fun actualRuntimeReadbackEncryptedOutputFailureCannotReportSuccessOrMutatePublication() {
        Harness().use { h ->
            assertTrue(h.start().awaitIoEnded(10000)); val selected = h.published(); val before = h.f.rows()
            h.link.failKind = DevicePublishedReadbackEnvelope.KIND
            val run = h.readback(selected)
            assertTrue(run.awaitIoEnded(5000)); assertNull(run.actualReadbackOutput()); assertNull(run.observation())
            assertTrue(run.nativeFailure() is java.io.IOException)
            assertTrue(h.link.frames.none { it.string("kind") == DevicePublishedReadbackEnvelope.KIND })
            assertEquals(before, h.f.rows()); assertArrayEquals(h.raw, h.file.readBytes())
            val probe = Any(); assertTrue(NativeGalleryMediaIoLane.acquire(probe)); NativeGalleryMediaIoLane.release(probe)
            assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.writeOpens); assertEquals(1, h.provider.publishes)
        }
    }

    @Test fun publishedRuntimeCancelOrControlWithdrawalRetainsBlockedReadLaneWhileControlsRemainIndependent() {
        for (withdraw in listOf(false, true)) Harness().use { h ->
            assertTrue(h.start().awaitIoEnded(10000)); val selected = h.published(); val before = h.f.rows()
            val entered = CountDownLatch(1); val release = CountDownLatch(1)
            h.provider.beforeQuery = { entered.countDown(); check(release.await(8, TimeUnit.SECONDS)) }
            val run = h.inspect(selected)
            try {
                assertTrue(entered.await(5, TimeUnit.SECONDS)); assertNull(run.observationOrPending())
                assertThrows(PhotoFolderScopeError::class.java) { h.start() }
                assertThrows(PhotoFolderScopeError::class.java) { h.inspect(selected) }
                assertThrows(PhotoFolderScopeError::class.java) { h.runtime.discoverSelectable() }
                h.runtime.sendControls()
                if (withdraw) h.withdrawPcSend() else h.runtime.cancelPublishedInspection(run)
                assertFalse(run.ioEnded)
                val probe = Any(); assertFalse(NativeGalleryMediaIoLane.acquire(probe))
            } finally { release.countDown() }
            assertTrue(run.awaitIoEnded(5000)); assertNull(run.observation()); assertTrue(run.cancelRequested)
            assertEquals(before, h.f.rows()); assertArrayEquals(h.raw, h.file.readBytes())
            assertEquals(1, h.provider.inserts); assertEquals(1, h.provider.writeOpens); assertEquals(1, h.provider.publishes)
            assertEquals(1, h.link.frames.count { it.string("kind") == DeviceFileSavedEnvelope.KIND })
        }
    }

    private fun NativeGalleryPublishedReadRun.observationOrPending(): NativeIncomingMediaObservation? {
        if (!ioEnded) { assertThrows(PhotoFolderScopeError::class.java) { observation() }; return null }
        return observation()
    }

    @Test fun localReceiveDecreaseAndBookWithdrawalCancelPublishedRuntimeReadWithoutLosingOriginal() {
        for (change in listOf("receive", "book")) Harness().use { h ->
            assertTrue(h.start().awaitIoEnded(10000)); val selected = h.published()
            val entered = CountDownLatch(1); val release = CountDownLatch(1)
            h.provider.beforeQuery = { entered.countDown(); check(release.await(8, TimeUnit.SECONDS)) }
            val run = h.inspect(selected)
            try {
                assertTrue(entered.await(5, TimeUnit.SECONDS))
                if (change == "receive") h.f.io { h.runtime.revokeReceiving(h.runtime.savedPolicy(), GalleryMediaType.IMAGES, h.f.book()) }
                else { h.f.unlocked = false; h.runtime.incomingContextWithdrawn() }
                assertTrue(run.cancelRequested); assertFalse(run.ioEnded)
                val probe = Any(); assertFalse(NativeGalleryMediaIoLane.acquire(probe))
            } finally { release.countDown() }
            assertTrue(run.awaitIoEnded(5000)); assertNull(run.observation())
            assertEquals(selected.body, h.f.index.incomingPublication(selected.id)!!.body)
            assertArrayEquals(h.raw, h.file.readBytes()); assertEquals(1, h.provider.inserts)
            assertEquals(1, h.provider.writeOpens); assertEquals(1, h.provider.publishes)
        }
    }

    @Test fun nativeCloseDuringPublishedInspectionDefersIndexCleanupUntilRealReadDrains() {
        Harness().use { h ->
            assertTrue(h.start().awaitIoEnded(10000)); val selected = h.published()
            val entered = CountDownLatch(1); val release = CountDownLatch(1); val closed = java.util.concurrent.atomic.AtomicInteger()
            h.provider.beforeQuery = { entered.countDown(); check(release.await(8, TimeUnit.SECONDS)) }
            val run = h.inspect(selected)
            try {
                assertTrue(entered.await(5, TimeUnit.SECONDS))
                assertFalse(h.runtime.closeWhenQuiescent { closed.incrementAndGet(); h.runtime.close() })
                assertEquals(0, closed.get()); assertFalse(run.ioEnded)
                val probe = Any(); assertFalse(NativeGalleryMediaIoLane.acquire(probe))
            } finally { release.countDown() }
            assertTrue(run.awaitIoEnded(5000)); Shadows.shadowOf(Looper.getMainLooper()).idle()
            assertEquals(1, closed.get()); assertNull(run.observation()); assertTrue(run.cancelRequested)
            assertThrows(PhotoFolderScopeError::class.java) { h.runtime.savedPolicy() }
            assertArrayEquals(h.raw, h.file.readBytes()); assertEquals(1, h.provider.publishes)
        }
    }

    @Test fun actualRuntimeReceivesOnOwnedWorkerWhileChunkDispatcherAndControlsRemainIndependent() {
        Harness().use { h ->
            h.respond = false; val run = h.start()
            assertTrue(h.requested.await(5, TimeUnit.SECONDS))
            assertEquals("gallery_incoming_worker_busy", assertThrows(PhotoFolderScopeError::class.java) {
                h.runtime.discoverSelectable()
            }.message)
            assertThrows(PhotoFolderScopeError::class.java) { h.start() }
            h.runtime.sendControls() // This lane must not be held behind the waiting receiver.
            h.respond = true; h.answer(h.held!!)
            assertTrue(run.awaitIoEnded(10000)); assertEquals("saved_output", run.phase)
            assertNotNull(run.actualSavedOutput()); assertNull(run.nativeFailure())
            assertArrayEquals(h.raw, h.file.readBytes()); assertEquals(1, h.provider.publishes)
            assertEquals(DeviceFileSavedEnvelope.KIND, h.link.frames.last().string("kind"))
        }
    }

    @Test fun actualControlWithdrawalCancelsPendingReceiverWithoutWaitingForChunkExpiry() {
        Harness().use { h ->
            h.respond = false; val run = h.start()
            assertTrue(h.requested.await(5, TimeUnit.SECONDS)); h.withdrawPcSend()
            assertTrue(run.awaitIoEnded(5000)); assertEquals("canceled_held", run.phase)
            assertNull(run.actualSavedOutput()); assertEquals(0, h.provider.publishes)
            assertTrue(h.link.frames.none { it.string("kind") == DeviceFileSavedEnvelope.KIND })
        }
    }

    @Test fun nativeCloseRetainsIoOwnershipAndDefersIndexCleanupUntilBlockedProviderActuallyReturns() {
        Harness().use { h ->
            val entered = CountDownLatch(1); val release = CountDownLatch(1)
            h.provider.beforeQuery = { entered.countDown(); check(release.await(8, TimeUnit.SECONDS)) }
            val run = h.start(); val closed = java.util.concurrent.atomic.AtomicInteger()
            try {
                assertTrue(entered.await(5, TimeUnit.SECONDS))
                assertFalse(h.runtime.closeWhenQuiescent { closed.incrementAndGet(); h.runtime.close() })
                assertFalse(run.ioEnded); assertEquals(0, closed.get())
                NativeGallerySourceWorker({ _, _ -> error("Unexpected source selection") }).use { source ->
                    assertThrows(PhotoFolderScopeError::class.java) { source.startLocalInspection { } }
                }
            } finally { release.countDown() }
            assertTrue(run.awaitIoEnded(10000)); Shadows.shadowOf(Looper.getMainLooper()).idle()
            assertEquals(1, closed.get()); assertNull(run.actualSavedOutput())
            assertThrows(PhotoFolderScopeError::class.java) { h.runtime.savedPolicy() }
            assertEquals(0, h.provider.publishes)
        }
    }

    @Test fun sourceOnlyRuntimeFactoryNeverGainsIncomingHandlersFromMatchedTwoWayIntent() {
        Harness(joined = false).use { h ->
            val before = h.f.index.galleryPolicy()
            assertEquals("gallery_incoming_handlers_unavailable", assertThrows(PhotoFolderScopeError::class.java) { h.start() }.message)
            assertEquals(before, h.f.index.galleryPolicy()); assertNull(before.policy)
            assertEquals(0, h.provider.inserts)
        }
    }

    @Test fun incomingVideoCannotFallBackToImageHandlersWithoutNativeVideoPeerCapability() {
        Harness().use { h ->
            assertEquals("gallery_video_wire_handlers_unavailable", assertThrows(PhotoFolderScopeError::class.java) {
                h.runtime.beginIncoming(DeviceFileOfferEnvelope.create(h.manifest), GalleryMediaType.VIDEO,
                    mapOf("1".repeat(32) to "video/mp4"), h.f.book())
            }.message)
            assertEquals(0, h.provider.inserts)
        }
    }

    @Test fun sharedProcessLaneSurvivesCancelUntilRealIncomingPreparationEndsAndThenAdmitsSource() {
        val entered = CountDownLatch(1); val release = CountDownLatch(1)
        NativeGalleryIncomingWorker().use { incoming ->
            NativeGallerySourceWorker({ _, _ -> error("Unexpected source selection") }).use { source ->
                val run = incoming.start { entered.countDown(); check(release.await(8, TimeUnit.SECONDS)); throw java.io.IOException("explicit native preparation end") }
                try {
                    assertTrue(entered.await(5, TimeUnit.SECONDS)); incoming.close()
                    assertFalse(incoming.isQuiescent); assertFalse(run.ioEnded)
                    assertThrows(PhotoFolderScopeError::class.java) { source.startLocalInspection { } }
                } finally { release.countDown() }
                assertTrue(run.awaitIoEnded(10000)); assertTrue(incoming.isQuiescent)
                assertEquals("canceled_held", run.phase)
                val sourceEnded = CountDownLatch(1)
                NativeGallerySourceWorker({ _, _ -> error("Unexpected source selection") }, { sourceEnded.countDown() }).use { next ->
                    next.startLocalInspection { }; assertTrue(sourceEnded.await(5, TimeUnit.SECONDS)); assertTrue(next.isQuiescent)
                }
            }
        }
    }

    @Test fun actualForegroundPositiveConsentCommitsThroughRuntimeAndStillNeedsFreshDataControlEcho() {
        Harness(localConsent = false).use { h ->
            val before = h.runtime.savedPolicy(); assertNull(before.policy)
            val selected = h.positive()
            assertThrows(PhotoFolderScopeError::class.java) { h.runtime.grantReceiving(before, selected) }
            assertNull(h.runtime.savedPolicy().policy)
            val saved = h.f.io { h.runtime.grantReceiving(before, selected) }
            assertTrue(saved.policy!!.receiving!!.photos); assertFalse(saved.policy.receiving.videos)
            assertFalse(saved.policy.enabled); assertFalse(saved.policy.videos!!.enabled)
            assertEquals(android.content.pm.PackageManager.PERMISSION_DENIED, h.f.app.checkSelfPermission(android.Manifest.permission.READ_MEDIA_IMAGES))
            assertThrows(PhotoFolderScopeError::class.java) { selected.requireCurrent() }
            val held = h.start(); assertTrue(held.awaitIoEnded(5000)); assertNull(held.actualSavedOutput())
            assertEquals(0, h.provider.inserts) // Local positive choice alone is not fresh data agreement.
            h.handshake()
            val run = h.start(); assertTrue(run.awaitIoEnded(10000)); assertNotNull(run.actualSavedOutput())
            assertArrayEquals(h.raw, h.file.readBytes()); assertEquals(1, h.provider.publishes)
        }
    }

    @Test fun canceledOrForeignReceiveConfigurationNeverPersistsRightsOrFinishesANewerTicket() {
        Harness(localConsent = false).use { h ->
            val before = h.f.rows(); val old = h.f.io { h.runtime.beginReceiveConfiguration() }
            val result = java.util.concurrent.atomic.AtomicReference<Result<NativeGalleryReceiveConsent>?>()
            NativeGalleryReceiveConsent.request(h.f.activity, "Native own PC", GalleryMediaType.IMAGES, old, h.f.book()) { result.set(it) }
            org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog().getButton(android.content.DialogInterface.BUTTON_NEGATIVE).performClick()
            Shadows.shadowOf(Looper.getMainLooper()).idle(); assertTrue(result.get()!!.isFailure)
            h.runtime.finishReceiveConfiguration(old)
            val current = h.f.io { h.runtime.beginReceiveConfiguration() }
            assertThrows(PhotoFolderScopeError::class.java) { h.runtime.finishReceiveConfiguration(old) }
            h.runtime.finishReceiveConfiguration(current)
            assertEquals(before, h.f.rows()); assertNull(h.runtime.savedPolicy().policy)
        }
    }

    @Test fun positiveReceiveConsentCannotCommitAcrossAnotherOwnedMediaIoAndFreshExplicitRetryWorks() {
        Harness(localConsent = false).use { h ->
            val before = h.runtime.savedPolicy(); val selected = h.positive()
            val entered = CountDownLatch(1); val release = CountDownLatch(1); val ended = CountDownLatch(1)
            NativeGallerySourceWorker({ _, _ -> error("Unexpected source selection") }, { ended.countDown() }).use { source ->
                source.startLocalInspection { entered.countDown(); check(release.await(8, TimeUnit.SECONDS)) }
                try {
                    assertTrue(entered.await(5, TimeUnit.SECONDS))
                    assertThrows(PhotoFolderScopeError::class.java) { h.f.io { h.runtime.grantReceiving(before, selected) } }
                    assertEquals(before, h.runtime.savedPolicy()); assertThrows(PhotoFolderScopeError::class.java) { selected.requireCurrent() }
                } finally { release.countDown() }
                assertTrue(ended.await(5000, TimeUnit.MILLISECONDS))
            }
            val fresh = h.positive()
            assertTrue(h.f.io { h.runtime.grantReceiving(before, fresh) }.policy!!.receiving!!.photos)
        }
    }

    @Test fun nativeLocalReceiveDecreaseWorksWithoutAnOnlinePcAndPreservesSourceEpochAndStoredHistory() {
        Harness().use { h ->
            val before = h.runtime.savedPolicy(); val epoch = before.policy!!.epoch
            h.f.peer = h.f.peer.copy(ready = false)
            val off = h.f.io { h.runtime.revokeReceiving(before, GalleryMediaType.IMAGES, h.f.book()) }
            assertFalse(off.policy!!.receiving!!.photos); assertEquals(epoch, off.policy.epoch)
            assertEquals(before.policy.enabled, off.policy.enabled); assertTrue(off.policy.fileGrantRevision > before.policy.fileGrantRevision)
            val rows = h.f.rows()
            assertEquals(off, h.f.io { h.runtime.revokeReceiving(off, GalleryMediaType.IMAGES, h.f.book()) }); assertEquals(rows, h.f.rows())
            assertThrows(PhotoFolderScopeError::class.java) { h.f.io { h.runtime.beginReceiveConfiguration() } }
            assertEquals(0, h.provider.inserts)
        }
    }

    @Test fun exhaustedReceiveRevisionHoldsTheRuntimeWithoutPretendingPositiveStoredConsentWasOff() {
        Harness().use { h ->
            val p = h.runtime.savedPolicy().policy!!
            val exhausted = h.f.seedPolicy(GalleryPhotoPolicy(p.receiverId, p.receiverIdentitySha256, p.epoch, p.enabled, p.kinds,
                DeviceFileControl.MAX_REVISION, 5, p.pairingEpoch, p.videos, DeviceFileControl.MAX_REVISION,
                p.receiving!!.copy(revision = DeviceFileControl.MAX_REVISION)))
            h.handshake(); val selected = h.positive(GalleryMediaType.VIDEO); val rows = h.f.rows()
            assertThrows(PhotoFolderScopeError::class.java) { h.f.io { h.runtime.grantReceiving(exhausted, selected) } }
            assertEquals(rows, h.f.rows()); assertTrue(h.runtime.savedPolicy().policy!!.receiving!!.photos)
            assertThrows(PhotoFolderScopeError::class.java) { h.start() }
            assertEquals(0, h.provider.inserts)
        }
    }
}
