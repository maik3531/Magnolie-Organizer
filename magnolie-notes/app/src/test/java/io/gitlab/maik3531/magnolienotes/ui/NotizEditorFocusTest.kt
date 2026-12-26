package io.gitlab.maik3531.magnolienotes.ui

import android.app.Application
import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import android.os.SystemClock
import android.view.KeyEvent
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.EditorInfo
import androidx.activity.ComponentActivity
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.width
import androidx.compose.runtime.BroadcastFrameClock
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Recomposer
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshots.Snapshot
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.unit.Density
import androidx.compose.ui.unit.dp
import io.gitlab.maik3531.magnolienotes.daten.Ablage
import io.gitlab.maik3531.magnolienotes.daten.EditorEntwurf
import io.gitlab.maik3531.magnolienotes.daten.Notiz
import io.gitlab.maik3531.magnolienotes.R
import java.time.Duration
import javax.crypto.spec.SecretKeySpec
import kotlinx.coroutines.*
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.RuntimeEnvironment
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

/** Real editor hierarchy with a manually driven Compose clock. */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], application = Application::class)
class NotizEditorFocusTest {
    private class Editor(private val compact: Boolean) {
        val clock = BroadcastFrameClock()
        val scope = CoroutineScope(Dispatchers.Main + clock + Job())
        val recomposer = Recomposer(scope.coroutineContext)
        val controller = Robolectric.buildActivity(ComponentActivity::class.java).create()
        val compose = ComposeView(controller.get()).apply { setParentCompositionContext(recomposer) }
        init { controller.get().setContentView(compose) }
        var viewport by mutableStateOf(if (compact) 320.dp else 900.dp)
        var saving by mutableStateOf(false)
        var nanos = 0L
        val image = Bitmap.createBitmap(if (compact) 640 else 480, if (compact) 960 else 1000, Bitmap.Config.ARGB_8888)
        fun frames() {
            repeat(20) {
                Snapshot.sendApplyNotifications(); shadowOf(Looper.getMainLooper()).idle()
                nanos += 16_000_000; clock.sendFrame(nanos)
                shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(16))
                controller.get().window.decorView.apply {
                    measure(View.MeasureSpec.makeMeasureSpec(image.width, View.MeasureSpec.EXACTLY),
                        View.MeasureSpec.makeMeasureSpec(image.height, View.MeasureSpec.EXACTLY))
                    layout(0, 0, image.width, image.height); draw(Canvas(image))
                }
            }
        }
        fun nodes(merged: Boolean = false): List<SemanticsNode> {
            fun owner(view: View): SemanticsOwner? {
                view.javaClass.methods.firstOrNull { it.name == "getSemanticsOwner" && it.parameterCount == 0 }?.let { return it.invoke(view) as SemanticsOwner }
                if (view is ViewGroup) for (index in 0 until view.childCount) owner(view.getChildAt(index))?.let { return it }
                return null
            }
            fun walk(node: SemanticsNode): List<SemanticsNode> = listOf(node) + node.children.flatMap(::walk)
            val tree = requireNotNull(owner(compose))
            return walk(if (merged) tree.rootSemanticsNode else tree.unmergedRootSemanticsNode)
        }
        fun clickField(text: String) {
            val node = nodes().first { it.config.getOrNull(SemanticsProperties.EditableText)?.text == text && it.config.getOrNull(SemanticsActions.OnClick) != null }
            assertTrue(node.config[SemanticsActions.OnClick].action!!.invoke())
            frames()
        }
        fun regularLayout(original: String) {
            val body = nodes().first { it.config.getOrNull(SemanticsProperties.EditableText)?.text == original }
            assertTrue("Regular note body lost its remaining viewport height", body.boundsInRoot.height > 240f)
            val save = controller.get().getString(R.string.sichern)
            val footer = nodes().first { it.config.getOrNull(SemanticsProperties.Text)?.any { value -> value.text == save } == true }
            assertTrue("Regular editor footer is clipped", footer.boundsInRoot.height > 0f && footer.boundsInRoot.bottom <= 900f)
        }
        fun inputView(view: View): View? {
            if (view.onCheckIsTextEditor()) return view
            if (view is ViewGroup) for (index in 0 until view.childCount) inputView(view.getChildAt(index))?.let { return it }
            return null
        }
        fun show(
            draft: StateFlow<EditorEntwurf>,
            onDraft: (Notiz) -> Unit,
            onSave: (Notiz) -> Unit
        ) {
            compose.setContent {
                val current by draft.collectAsState()
                val note = current.notiz ?: return@setContent
                val density = if (compact) Density(2f, 1.3f) else LocalDensity.current
                CompositionLocalProvider(LocalDensity provides density) {
                    MagnolieThema {
                        Box(Modifier.width(if (compact) 320.dp else 480.dp).height(viewport)) {
                            NotizEditor(note, emptyList(), beiSichern = onSave, beiEntwurf = onDraft, speichert = saving,
                                beiLoeschen = {}, beiTeilen = {}, beiAnhangOeffnen = {}, beiAnhangSpeichern = {}, beiAnhangHinzufuegen = {},
                                anhangEreignis = null, beiAnhangEreignisVerbraucht = {}, beiAnhaengeAenderung = {})
                        }
                    }
                }
            }
            scope.launch { recomposer.runRecomposeAndApplyChanges() }
            controller.start().resume().visible().windowFocusChanged(true); frames()
        }

        fun close() {
            controller.pause().stop().destroy(); recomposer.cancel(); scope.cancel(); image.recycle()
        }
    }

    private fun withEditor(compact: Boolean = false, test: Editor.() -> Unit) {
        val editor = Editor(compact)
        try { editor.test() } finally { editor.close() }
    }

    @Config(sdk = [33, 35])
    @Test fun compactTitleSavesByDirectHeaderTapOnlyOnce() = withEditor(compact = true) {
        val context = controller.get()
        val automatic = DruckerEinstellungen.automatisch(context)
        // Force both header actions to be present without starting printer discovery.
        DruckerEinstellungen.automatisch(context, false)
        try {
            val draft = MutableStateFlow(EditorEntwurf(notiz = Notiz("compact-title")))
            val submitted = mutableListOf<Notiz>()
            show(draft, { draft.value = EditorEntwurf(notiz = it) }, { submitted.add(it); saving = true })
            val title = nodes().filter { it.config.contains(SemanticsActions.SetText) }.minBy { it.boundsInRoot.top }
            assertTrue(title.config[SemanticsActions.OnClick].action!!.invoke()); frames()
            val input = requireNotNull(requireNotNull(inputView(compose)).onCreateInputConnection(EditorInfo()))
            val longTitle = "Einkaufsliste " + "für die nächste Woche 🍐 ".repeat(6).trimEnd()
            assertTrue(input.commitText(longTitle, 1)); frames()
            val latest = requireNotNull(draft.value.notiz)
            assertEquals(longTitle, latest.titel)
            assertEquals("", latest.text)
            assertTrue(submitted.isEmpty())

            val label = context.getString(R.string.sichern)
            fun icon(id: Int) = nodes(merged = true).single {
                it.config.getOrNull(SemanticsProperties.ContentDescription)?.contains(context.getString(id)) == true &&
                    it.config.contains(SemanticsActions.OnClick)
            }
            fun footer() = nodes(merged = true).single {
                it.config.getOrNull(SemanticsProperties.Text)?.any { text -> text.text == label } == true &&
                    it.config.contains(SemanticsActions.OnClick)
            }
            fun scroll() = nodes().filter { it.config.contains(SemanticsProperties.VerticalScrollAxisRange) }
                .maxBy { it.size.width }
            val range = scroll().config[SemanticsProperties.VerticalScrollAxisRange]
            assertTrue(range.maxValue() > 0f)
            assertTrue(scroll().boundsInRoot.height >= 240f)
            assertEquals(0f, range.value(), 0f)
            val save = icon(R.string.sichern)
            assertEquals(Role.Button, save.config[SemanticsProperties.Role])
            assertFalse(save.config.contains(SemanticsProperties.Disabled))
            assertFalse(footer().config.contains(SemanticsProperties.Disabled))
            val box = save.boundsInRoot
            assertTrue(box.width >= 96f && box.height >= 96f)
            assertTrue(box.left >= 0f && box.right <= 640f && box.top >= 0f && box.bottom <= scroll().boundsInRoot.top)
            val print = icon(R.string.zeit_drucken).boundsInRoot
            assertTrue(print.width > 0f && print.height > 0f && !print.overlaps(box))
            val heading = nodes().single { node ->
                node.config.getOrNull(SemanticsProperties.Text)?.any { it.text == latest.titel } == true &&
                    node.boundsInRoot.bottom <= scroll().boundsInRoot.top && node.boundsInRoot.height > 0f
            }.boundsInRoot
            assertTrue(heading.width > 0f && !heading.overlaps(print) && !heading.overlaps(box))

            fun tap() {
                val point = icon(R.string.sichern).boundsInRoot.center
                val down = SystemClock.uptimeMillis()
                for (action in listOf(MotionEvent.ACTION_DOWN, MotionEvent.ACTION_UP)) {
                    val event = MotionEvent.obtain(down, SystemClock.uptimeMillis(), action, point.x, point.y, 0)
                    try { compose.dispatchTouchEvent(event) } finally { event.recycle() }
                }
                frames()
            }
            tap()
            assertEquals(listOf(latest), submitted)
            assertTrue(icon(R.string.sichern).config.contains(SemanticsProperties.Disabled))
            assertTrue(footer().config.contains(SemanticsProperties.Disabled))
            assertTrue(icon(R.string.zeit_drucken).config.contains(SemanticsProperties.Disabled))
            tap()
            assertEquals(listOf(latest), submitted)
            assertEquals(0f, scroll().config[SemanticsProperties.VerticalScrollAxisRange].value(), 0f)
        } finally {
            DruckerEinstellungen.automatisch(context, automatic)
        }
    }

    @Test fun firstBodyFocusSurvivesKeyboardResizeBackspaceAndTitleFocus() =
        withEditor {
            val original = "Existing note text\n\n"
            val draft = MutableStateFlow(EditorEntwurf(notiz = Notiz("focus-fixture", titel = "Synthetic title", text = original)))
            show(draft, { draft.value = EditorEntwurf(notiz = it) }, {})
            regularLayout(original)
            clickField(original)
            viewport = 480.dp; frames()
            val view = requireNotNull(inputView(compose))
            val connection = requireNotNull(view.onCreateInputConnection(EditorInfo()))
            assertTrue(connection.setSelection(original.length, original.length))
            assertTrue(connection.setComposingText("aaa", 1)); frames()
            assertEquals(original + "aaa", draft.value.notiz!!.text)
            repeat(3) {
                view.dispatchKeyEvent(KeyEvent(KeyEvent.ACTION_DOWN, KeyEvent.KEYCODE_DEL))
                view.dispatchKeyEvent(KeyEvent(KeyEvent.ACTION_UP, KeyEvent.KEYCODE_DEL)); frames()
            }
            val afterDelete = draft.value.notiz!!.text
            val title = draft.value.notiz!!.titel
            clickField(title)
            assertTrue(nodes().any { it.config.getOrNull(SemanticsProperties.EditableText)?.text == title && it.config.getOrNull(SemanticsProperties.Focused) == true })
            assertEquals("Viewport reflow must retain a valid body focus for Backspace", original, afterDelete)
            viewport = 900.dp; frames()
            regularLayout(original)
            clickField(original)
            assertTrue(nodes().any { it.config.getOrNull(SemanticsProperties.EditableText)?.text == original && it.config.getOrNull(SemanticsProperties.Focused) == true })
        }

    @Config(sdk = [33, 35])
    @Test fun saveWithoutPartnersCommitsLatestTitleOnly() = checkSave("")

    @Config(sdk = [33, 35])
    @Test fun saveWithoutPartnersCommitsLatestTitleAndBody() = checkSave("Milch\nBrot")

    @Config(sdk = [33])
    @Test fun titleImeDoneKeepsTheDraftAvailableForExplicitSave() = withEditor {
        val draft = MutableStateFlow(EditorEntwurf(notiz = Notiz("ime-fixture")))
        val saves = mutableListOf<Notiz>()
        show(draft, { draft.value = EditorEntwurf(notiz = it) }, { saves.add(it) })
        val title = nodes().filter { it.config.contains(SemanticsActions.SetText) }
            .minBy { it.boundsInRoot.top }
        assertTrue(title.config[SemanticsActions.OnClick].action!!.invoke())
        frames()
        val info = EditorInfo()
        val input = requireNotNull(requireNotNull(inputView(compose)).onCreateInputConnection(info))
        assertEquals(EditorInfo.IME_ACTION_DONE, info.imeOptions and EditorInfo.IME_MASK_ACTION)
        assertTrue(input.commitText("Einkaufsliste", 1))
        frames()
        assertTrue(input.performEditorAction(EditorInfo.IME_ACTION_DONE))
        frames()
        assertEquals("Einkaufsliste", draft.value.notiz?.titel)
        assertTrue(saves.isEmpty())
        val label = controller.get().getString(R.string.sichern)
        val save = nodes(merged = true).single {
            it.config.getOrNull(SemanticsProperties.Text)?.any { text -> text.text == label } == true &&
                it.config.contains(SemanticsActions.OnClick)
        }
        assertTrue(save.config[SemanticsActions.OnClick].action!!.invoke())
        frames()
        assertEquals(listOf(requireNotNull(draft.value.notiz)), saves)
    }

    private fun checkSave(body: String) = withEditor {
        val context = RuntimeEnvironment.getApplication()
        val key = SecretKeySpec(ByteArray(32) { 19 }, "AES")
        fun reopen() = Ablage.fuerTest(context) { key }
        val storage = reopen()
        val initial = Notiz("save-fixture")
        storage.setzeNotizEntwurf(initial)
        val saves = mutableListOf<Notiz>()
        show(storage.entwurf, storage::setzeNotizEntwurf) { submitted ->
            val current = storage.entwurf.value
            assertEquals(current.notiz, submitted)
            saves.add(submitted)
            storage.sichereNotiz(submitted)
            assertTrue(storage.beendeEntwurf(current))
        }

        fun edit(index: Int, text: String) {
            val fields = nodes().filter { it.config.getOrNull(SemanticsActions.SetText) != null }
                .sortedBy { it.boundsInRoot.top }
            assertEquals(2, fields.size)
            assertTrue(fields[index].config[SemanticsActions.SetText].action!!.invoke(AnnotatedString(text)))
            frames()
        }
        edit(0, "Einkauf")
        storage.sichereEntwurf()
        assertEquals("Einkauf", reopen().entwurf.value.notiz?.titel)
        edit(0, "Einkaufsliste")
        if (body.isNotEmpty()) edit(1, body)
        val latest = requireNotNull(storage.entwurf.value.notiz)
        assertEquals(initial.id, latest.id)
        assertEquals("Einkaufsliste", latest.titel)
        assertEquals(body, latest.text)
        assertTrue(saves.isEmpty())
        assertTrue(storage.notizen().isEmpty())

        val label = context.getString(R.string.sichern)
        val save = nodes(merged = true).single {
            it.config.getOrNull(SemanticsProperties.Text)?.any { text -> text.text == label } == true &&
                it.config.getOrNull(SemanticsActions.OnClick) != null
        }
        assertTrue(save.boundsInRoot.height > 0f)
        assertTrue(save.config[SemanticsActions.OnClick].action!!.invoke())
        frames()
        assertEquals(listOf(latest), saves)
        val committed = storage.notizen().single()
        assertEquals(latest.id, committed.id)
        assertEquals(latest.titel, committed.titel)
        assertEquals(latest.text, committed.text)
        val reopened = reopen()
        assertEquals(listOf(committed), reopened.notizen())
        assertNull(reopened.entwurf.value.notiz)
    }
}
