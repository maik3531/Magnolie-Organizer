package io.gitlab.maik3531.magnolienotes.telefon

import android.app.Application
import android.content.Context
import android.os.Looper
import androidx.test.core.app.ApplicationProvider
import io.gitlab.maik3531.magnolienotes.R
import io.gitlab.maik3531.magnolienotes.daten.Ablage
import io.gitlab.maik3531.magnolienotes.daten.Anhang
import io.gitlab.maik3531.magnolienotes.daten.Notiz
import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows
import org.robolectric.annotation.Config
import org.robolectric.annotation.LooperMode
import java.awt.image.BufferedImage
import java.io.BufferedReader
import java.io.ByteArrayOutputStream
import java.io.File
import java.security.MessageDigest
import java.security.Provider
import java.security.Security
import java.util.Base64
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import javax.crypto.spec.SecretKeySpec
import javax.imageio.ImageIO

/** Actual readers with disposable, pre-pinned identities on loopback; no installed APK or radio. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], application = Application::class)
@LooperMode(LooperMode.Mode.PAUSED)
class PersonalConnectionDaemonTransportTest {
    @Test fun organizerStartsWlanAndNotesRepliesWithOriginal() =
        exchange(notesStarts = false, transport = TelefonTransportArt.WIFI)

    @Test fun notesStartsWlanAndOrganizerRepliesWithEmptyBatch() =
        exchange(notesStarts = true, transport = TelefonTransportArt.WIFI)

    @Test fun organizerStartsBluetoothImportAndNotesRepliesWithOriginal() =
        exchange(notesStarts = false, transport = TelefonTransportArt.BLUETOOTH)

    @Test fun notesStartsBluetoothImportAndOrganizerRepliesWithEmptyBatch() =
        exchange(notesStarts = true, transport = TelefonTransportArt.BLUETOOTH)

    private fun field(type: Class<*>, name: String) = type.getDeclaredField(name).apply { isAccessible = true }

    private fun exchange(notesStarts: Boolean, transport: TelefonTransportArt) {
        val context = ApplicationProvider.getApplicationContext<Context>()
        val transportName = if (transport == TelefonTransportArt.WIFI) "wifi" else "bluetooth"
        val expectedFormat = if (transport == TelefonTransportArt.WIFI) 14 else 3
        val provider = object : Provider("ConnectionDaemonFixture", 1.0, "Disposable FS1 test keys") {
            init { put("KeyStore.AndroidKeyStore", InvitationTestKeyStore::class.java.name) }
        }
        assertEquals(1, Security.insertProviderAt(provider, 1))
        val documentsField = field(Ablage::class.java, "einzig")
        val previousDocuments = documentsField.get(null)
        val tasks = Executors.newFixedThreadPool(2)
        var process: Process? = null
        var hostOutput: BufferedReader? = null
        var work: TelefonWerk? = null
        try {
            val key = SecretKeySpec(ByteArray(32) { 19 }, "AES")
            val documents = Ablage.fuerTest(context) { key }
            documentsField.set(null, documents)
            val original = ByteArrayOutputStream().use { buffer ->
                assertTrue(ImageIO.write(BufferedImage(1, 1, BufferedImage.TYPE_INT_RGB), "png", buffer))
                buffer.toByteArray()
            }
            val originalData = "data:image/png;base64,${Base64.getEncoder().encodeToString(original)}"
            val digest = MessageDigest.getInstance("SHA-256").digest(original).joinToString("") { "%02x".format(it) }
            val notebook = documents.legeNotizbuchAn("Field notes")
            documents.setzeNotiz(Notiz("phone-note", "Original on Notes", "Saved on the phone",
                notizbuchId = notebook.id, ursprungApp = "notes", angelegt = 1, geaendert = 2,
                anhaenge = listOf(Anhang("original", "Fixture.png", "image", originalData))))
            val storage = TelefonAblage::class.java.getDeclaredConstructor(Context::class.java)
                .apply { isAccessible = true }.newInstance(context)
            val (identity, secret) = storage.identity("Disposable Notes")
            secret.fill(0)
            storage.setEnabled(true)
            storage.setPersonalSync(true, true, false, false, false)
            val script = File("../magnolie-organizer/pruefungen/personal_connection_daemon_host.py").canonicalFile
            assertTrue(script.isFile)
            val host = ProcessBuilder(System.getenv("MAGNOLIE_PYTHON") ?: "/usr/bin/python3",
                "-B", script.path, if (notesStarts) "notes" else "organizer", transportName).redirectErrorStream(true).start()
            process = host
            val output = host.inputStream.bufferedReader().also { hostOutput = it }
            val (port, desktopId, publicKey) = tasks.submit<String> { checkNotNull(output.readLine()) }
                .get(20, TimeUnit.SECONDS).split(' ')
            val peer = TelefonPeer(desktopId, "Disposable Organizer", publicKey, own_device = true,
                remote_own_device = true, personal_notes_sync_granted = true,
                capabilities_revision = 2, grants_revision = 1)
            storage.savePeer(peer)
            host.outputStream.bufferedWriter().use { it.write("${identity.device_id} ${identity.static_public} $digest\n") }
            val reader = TelefonWerk::class.java.getDeclaredConstructor(Context::class.java, TelefonAblage::class.java)
                .apply { isAccessible = true }.newInstance(context, storage)
            work = reader
            reader.sharedLocalCapabilities = {
                TelefonCapabilities.phase1().mapValues { (name, item) ->
                    if (name != "personal_notes_sync") item else item.copy(versions = (item.versions + listOf(
                        PersonalAutoSync.VERSION, 14,
                        PersonalSyncProtokoll.CONNECTION_CONTENT_VERSION)).distinct().sorted())
                }
            }
            // Only this paired test endpoint sends the private feature markers.
            val queue = field(TelefonWerk::class.java, "queue").get(reader) as TelefonQueue
            queue.queue(peer.device_id, "capabilities.update",
                TelefonNachrichten.capabilities(peer.capabilities_revision, reader.sharedLocalCapabilities()), 60_000)
            field(TelefonWerk::class.java, "serviceRunning").setBoolean(reader, true)
            (field(TelefonWerk::class.java, "connecting").get(reader) as AtomicBoolean).set(true)
            val runSession = TelefonWerk::class.java.getDeclaredMethod("session", TelefonPeer::class.java,
                TelefonTransportArt::class.java, TelefonRoehre::class.java, String::class.java, String::class.java,
                Boolean::class.javaPrimitiveType, kotlin.jvm.functions.Function0::class.java).apply { isAccessible = true }
            TelefonTcpRoehre("127.0.0.1", port = port.toInt()).use { pipe ->
                pipe.setReadTimeout(40_000)
                val session = tasks.submit { runSession.invoke(reader, peer, transport, pipe, "", "", false, {}) }
                val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(70)
                while (!session.isDone && System.nanoTime() < deadline) {
                    // Keep Android's retry clock moving while the Python peer uses real time.
                    Shadows.shadowOf(Looper.getMainLooper()).idleFor(10, TimeUnit.MILLISECONDS)
                    Thread.sleep(10)
                }
                session.get(0, TimeUnit.SECONDS)
            }
            assertTrue(host.waitFor(5, TimeUnit.SECONDS))
            val result = output.readText()
            assertEquals(result, 0, host.exitValue())
            assertTrue(result, "report-acked $transportName $expectedFormat $digest" in result.lineSequence())
            assertEquals(context.getString(R.string.personal_sync_vollstaendig), storage.personalSyncReport())
            assertEquals(originalData, Ablage.fuerTest(context) { key }.notiz("phone-note")?.anhaenge?.single()?.daten)
            println(result.trimEnd())
        } catch (failure: Exception) {
            val host = process
            val result = if (host != null && host.waitFor(4, TimeUnit.SECONDS)) {
                "exit ${host.exitValue()}: ${hostOutput?.readText()?.takeLast(4000)}"
            } else "still running"
            throw AssertionError("Organizer host $result", failure)
        } finally {
            process?.destroyForcibly()?.waitFor(5, TimeUnit.SECONDS)
            work?.serviceStopped()
            tasks.shutdownNow()
            documentsField.set(null, previousDocuments)
            Security.removeProvider(provider.name)
        }
    }
}
