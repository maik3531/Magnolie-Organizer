package io.gitlab.maik3531.magnolienotes.ui

import android.app.Application
import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import android.view.KeyEvent
import android.view.View
import android.view.ViewGroup
import android.view.inputmethod.EditorInfo
import androidx.activity.ComponentActivity
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.width
import androidx.compose.runtime.BroadcastFrameClock
import androidx.compose.runtime.Recomposer
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.runtime.snapshots.Snapshot
import androidx.compose.ui.Modifier
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.semantics.*
import androidx.compose.ui.text.AnnotatedString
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
    private class Editor {
        val clock = BroadcastFrameClock()
        val scope = CoroutineScope(Dispatchers.Main + clock + Job())
        val recomposer = Recomposer(scope.coroutineContext)
        val controller = Robolectric.buildActivity(ComponentActivity::class.java).create()
        val compose = ComposeView(controller.get()).apply { setParentCompositionContext(recomposer) }
        init { controller.get().setContentView(compose) }
        var viewport by mutableStateOf(900.dp)
        var nanos = 0L
        val image = Bitmap.createBitmap(480, 1000, Bitmap.Config.ARGB_8888)
        fun frames() {
            repeat(20) {
                Snapshot.sendApplyNotifications(); shadowOf(Looper.getMainLooper()).idle()
                nanos += 16_000_000; clock.sendFrame(nanos)
                shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(16))
                controller.get().window.decorView.apply {
                    measure(View.MeasureSpec.makeMeasureSpec(480, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(1000, View.MeasureSpec.EXACTLY))
                    layout(0, 0, 480, 1000); draw(Canvas(image))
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
                MagnolieThema {
                    Box(Modifier.width(480.dp).height(viewport)) {
                        NotizEditor(note, emptyList(), beiSichern = onSave, beiEntwurf = onDraft, speichert = false,
                            beiLoeschen = {}, beiTeilen = {}, beiAnhangOeffnen = {}, beiAnhangSpeichern = {}, beiAnhangHinzufuegen = {},
                            anhangEreignis = null, beiAnhangEreignisVerbraucht = {}, beiAnhaengeAenderung = {})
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

    private fun withEditor(test: Editor.() -> Unit) {
        val editor = Editor()
        try { editor.test() } finally { editor.close() }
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
