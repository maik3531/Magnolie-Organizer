package io.gitlab.maik3531.magnolienotes

import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import android.view.View
import android.view.ViewGroup
import androidx.compose.runtime.BroadcastFrameClock
import androidx.compose.runtime.Recomposer
import androidx.compose.runtime.snapshots.Snapshot
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.AnnotatedString
import androidx.test.core.app.ApplicationProvider
import io.gitlab.maik3531.magnolienotes.baum.Baumwerk
import io.gitlab.maik3531.magnolienotes.daten.Ablage
import io.gitlab.maik3531.magnolienotes.daten.EditorEntwurf
import io.gitlab.maik3531.magnolienotes.daten.Notiz
import io.gitlab.maik3531.magnolienotes.journal.AndroidJournal
import io.gitlab.maik3531.magnolienotes.sicherung.AndroidAutoSicherung
import io.gitlab.maik3531.magnolienotes.telefon.InvitationTestKeyStore
import io.gitlab.maik3531.magnolienotes.telefon.TelefonAblage
import io.gitlab.maik3531.magnolienotes.telefon.TelefonWerk
import java.security.Provider
import java.security.Security
import java.time.Duration
import java.util.concurrent.ConcurrentLinkedQueue
import java.util.concurrent.TimeUnit
import javax.crypto.spec.SecretKeySpec
import kotlinx.coroutines.*
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** Two MainActivity lifecycles in one Robolectric sandbox, reopening encrypted storage in between. */
@RunWith(RobolectricTestRunner::class)
@Config(application = MagnolieApp::class, shadows = [CustomNavigationAppShadow::class],
    sdk = [33], qualifiers = "en-mdpi")
class NotizActivitySaveTest {
    private val app: MagnolieApp = ApplicationProvider.getApplicationContext()
    private val key = SecretKeySpec(ByteArray(32) { 29 }, "AES")
    private val provider = object : Provider("NotizActivityTestKeys", 1.0, "Synthetic keys only") {
        init { put("KeyStore.AndroidKeyStore", InvitationTestKeyStore::class.java.name) }
    }
    private val fields = listOf(Ablage::class.java to "einzig", Baumwerk::class.java to "einzig",
        TelefonAblage::class.java to "instance", TelefonWerk::class.java to "instance",
        AndroidJournal::class.java to "instance", AndroidAutoSicherung::class.java to "instanz")
        .map { (type, name) -> type.getDeclaredField(name).apply { isAccessible = true } }

    private fun openStorage(): Ablage {
        fields.forEach { it.set(null, null) }
        val storage = Ablage.fuerTest(app) { key }
        fields.first().set(null, storage)
        assertTrue(TelefonAblage.get(app).peers().all().isEmpty())
        assertEquals(EditorEntwurf(), storage.entwurf.value)
        return storage
    }

    @Test fun saveTwoNotesWithoutPeersAndReopenTheirList() = saveAndReopen(useHeader = false)

    @Test fun saveBothNotesFromHeaderAndReopenTheirList() = saveAndReopen(useHeader = true)

    private fun saveAndReopen(useHeader: Boolean) {
        val previous = fields.map { it.get(null) }
        check(Security.insertProviderAt(provider, 1) > 0)
        try {
            shadowOf(app).grantPermissions(app.packageName + ".DYNAMIC_RECEIVER_NOT_EXPORTED_PERMISSION")
            val initial = openStorage()
            assertTrue(initial.notizen().isEmpty())
            Ersteinrichtung.abschliessen(app)
            app.startZustandFuerInstrumentation(StartZustand.Bereit)
            val saved = Screen(initial).use { screen ->
                screen.awaitList(emptyList())
                val first = screen.save("Einkaufsliste", "", emptyList(), useHeader)
                screen.save("Wochenmarkt", "Milch\nBrot", first, useHeader)
            }

            val reopened = openStorage()
            assertNotSame(initial, reopened)
            assertEquals(saved.sortedBy { it.id }, reopened.notizen().sortedBy { it.id })
            Screen(reopened).use { it.awaitList(saved) }
        } finally {
            fields.zip(previous).forEach { (field, value) -> field.set(null, value) }
            Security.removeProvider(provider.name)
        }
    }

    private inner class Screen(private val storage: Ablage) : java.io.Closeable {
        private val clock = BroadcastFrameClock()
        private val errors = ConcurrentLinkedQueue<Throwable>()
        private val scope = CoroutineScope(Dispatchers.Main + clock + Job() +
            CoroutineExceptionHandler { _, error -> errors.add(error) })
        private val recomposer = Recomposer(scope.coroutineContext)
        private val bitmap = Bitmap.createBitmap(480, 800, Bitmap.Config.ARGB_8888)
        private val canvas = Canvas(bitmap)
        private var nanos = 0L
        private val controller = Robolectric.buildActivity(MainActivity::class.java).create()
        private val content = controller.get().findViewById<ViewGroup>(android.R.id.content)
            .getChildAt(0) as ComposeView

        init {
            content.setParentCompositionContext(recomposer)
            scope.launch { recomposer.runRecomposeAndApplyChanges() }
            controller.start().resume().visible().windowFocusChanged(true)
        }

        override fun close() {
            try {
                controller.pause().stop().destroy()
            } finally {
                recomposer.cancel()
                scope.cancel()
                shadowOf(Looper.getMainLooper()).idle()
                bitmap.recycle()
            }
        }

        private fun frames() {
            val view = controller.get().window.decorView
            repeat(20) {
                Snapshot.sendApplyNotifications()
                shadowOf(Looper.getMainLooper()).idle()
                nanos += 16_000_000
                clock.sendFrame(nanos)
                shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(16))
                view.measure(View.MeasureSpec.makeMeasureSpec(480, View.MeasureSpec.EXACTLY),
                    View.MeasureSpec.makeMeasureSpec(800, View.MeasureSpec.EXACTLY))
                view.layout(0, 0, 480, 800)
                view.draw(canvas)
            }
            errors.poll()?.let { throw AssertionError("MainActivity composition failed", it) }
        }

        private fun nodes(merged: Boolean = true): List<SemanticsNode> {
            fun owner(view: View): SemanticsOwner? {
                view.javaClass.methods.firstOrNull { it.name == "getSemanticsOwner" && it.parameterCount == 0 }
                    ?.let { return it.invoke(view) as SemanticsOwner }
                if (view is ViewGroup) for (i in 0 until view.childCount) owner(view.getChildAt(i))?.let { return it }
                return null
            }
            fun walk(node: SemanticsNode): List<SemanticsNode> = listOf(node) + node.children.flatMap(::walk)
            val tree = requireNotNull(owner(content))
            return walk(if (merged) tree.rootSemanticsNode else tree.unmergedRootSemanticsNode)
        }

        private fun SemanticsNode.clickableText(label: String) =
            boundsInRoot.height > 0f && config.contains(SemanticsActions.OnClick) &&
                config.getOrNull(SemanticsProperties.Text)?.any { it.text == label } == true

        private fun click(resource: Int, icon: Boolean = false) {
            val label = app.getString(resource)
            val button = nodes().single {
                if (!icon) it.clickableText(label)
                else it.boundsInRoot.height > 0f && it.config.contains(SemanticsActions.OnClick) &&
                    it.config.getOrNull(SemanticsProperties.ContentDescription)?.contains(label) == true
            }
            assertFalse(label, button.config.contains(SemanticsProperties.Disabled))
            assertTrue(label, button.config[SemanticsActions.OnClick].action!!.invoke())
        }

        fun awaitList(expected: List<Notiz>) {
            // Virtual frames alone cannot guarantee completion of MainActivity's IO coroutine.
            val deadline = System.nanoTime() + TimeUnit.SECONDS.toNanos(10)
            do {
                frames()
                val tree = nodes()
                if (storage.entwurf.value == EditorEntwurf() &&
                    tree.any { it.clickableText(app.getString(R.string.notiz_neu)) } &&
                    expected.all { note -> tree.count { it.clickableText(note.titel) } == 1 }) return
                Thread.sleep(5)
            } while (System.nanoTime() < deadline)
            fail("Expected notes list ${expected.map { it.titel }}, stored ${storage.notizen().map { it.titel }}, " +
                "draft ${storage.entwurf.value.notiz?.titel}")
        }

        fun save(title: String, body: String, previous: List<Notiz>, useHeader: Boolean): List<Notiz> {
            click(R.string.notiz_neu)
            frames()
            val id = requireNotNull(storage.entwurf.value.notiz).id
            assertTrue(previous.none { it.id == id })
            fun edit(index: Int, text: String) {
                val inputs = nodes(merged = false).filter { it.config.contains(SemanticsActions.SetText) }
                    .sortedBy { it.boundsInRoot.top }
                assertEquals(2, inputs.size)
                assertTrue(inputs[index].config[SemanticsActions.SetText].action!!.invoke(AnnotatedString(text)))
                frames()
            }
            edit(0, title.take(7))
            edit(0, title)
            if (body.isNotEmpty()) edit(1, body)
            val draft = requireNotNull(storage.entwurf.value.notiz)
            assertEquals(id, draft.id)
            assertEquals(title, draft.titel)
            assertEquals(body, draft.text)
            assertEquals(previous, storage.notizen())
            click(R.string.sichern, icon = useHeader)
            awaitList(previous + draft)
            val saved = storage.notizen()
            assertEquals(previous.size + 1, saved.size)
            assertTrue(saved.containsAll(previous))
            val note = saved.single { it.id == id }
            assertEquals(title, note.titel)
            assertEquals(body, note.text)
            return saved
        }
    }
}
