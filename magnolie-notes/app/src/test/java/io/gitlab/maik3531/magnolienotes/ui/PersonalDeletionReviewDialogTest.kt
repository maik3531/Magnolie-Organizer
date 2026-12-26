package io.gitlab.maik3531.magnolienotes.ui

import android.app.Application
import android.graphics.Bitmap
import android.graphics.Canvas
import android.os.Looper
import android.os.SystemClock
import android.view.MotionEvent
import android.view.View
import android.view.ViewGroup
import androidx.activity.ComponentActivity
import androidx.compose.runtime.*
import androidx.compose.runtime.snapshots.Snapshot
import androidx.compose.ui.InternalComposeUiApi
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.platform.ViewRootForTest
import androidx.compose.ui.semantics.*
import androidx.compose.ui.state.ToggleableState
import io.gitlab.maik3531.magnolienotes.R
import io.gitlab.maik3531.magnolienotes.daten.Aufgabe
import io.gitlab.maik3531.magnolienotes.daten.Bestand
import io.gitlab.maik3531.magnolienotes.daten.PersonalDeletionProposal
import java.time.Duration
import kotlinx.coroutines.*
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.annotation.GraphicsMode
import org.robolectric.shadows.ShadowDialog

@OptIn(InternalComposeUiApi::class)
@RunWith(RobolectricTestRunner::class)
@Config(application = Application::class, sdk = [33], qualifiers = "en-w320dp-h480dp-mdpi")
@GraphicsMode(GraphicsMode.Mode.NATIVE)
class PersonalDeletionReviewDialogTest {
    @Test fun cancelKeepsAllCopiesAndConfirmationReturnsOnlyTheDisplayedSelection() {
        val controller = Robolectric.buildActivity(ComponentActivity::class.java).create()
        val activity = controller.get()
        val clock = BroadcastFrameClock()
        val scope = CoroutineScope(Dispatchers.Main + clock + Job())
        val recomposer = Recomposer(scope.coroutineContext)
        val bitmap = Bitmap.createBitmap(320, 480, Bitmap.Config.ARGB_8888)
        var nanos = 0L
        val tasks = List(33) { Aufgabe("task-$it", "Local $it") }
        val book = Bestand(aufgaben = tasks)
        val items = tasks.map { PersonalDeletionProposal("run", "p-${it.id}", "task", it.id,
            clock = emptyList(), prior_hash = "", deleted_ms = 1, label = "Remote title") }
        var open by mutableStateOf(true)
        val submitted = mutableListOf<List<PersonalDeletionProposal>>()
        fun decor() = checkNotNull(checkNotNull(ShadowDialog.getLatestDialog()).window).decorView
        fun frames() {
            repeat(20) {
                Snapshot.sendApplyNotifications()
                shadowOf(Looper.getMainLooper()).idle()
                nanos += 16_000_000
                clock.sendFrame(nanos)
                shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(16))
                if (ShadowDialog.getLatestDialog()?.isShowing == true) decor().draw(Canvas(bitmap))
            }
        }
        fun walk(node: SemanticsNode): List<SemanticsNode> = listOf(node) + node.children.flatMap(::walk)
        fun nodes(view: View = decor()): List<SemanticsNode> = when (view) {
            is ViewRootForTest -> walk(view.semanticsOwner.rootSemanticsNode)
            is ViewGroup -> (0 until view.childCount).flatMap { nodes(view.getChildAt(it)) }
            else -> emptyList()
        }
        fun tap(node: SemanticsNode) {
            val rect = node.boundsInRoot
            assertTrue(rect.width > 0 && rect.height > 0)
            val point = rect.center
            val down = SystemClock.uptimeMillis()
            for (action in listOf(MotionEvent.ACTION_DOWN, MotionEvent.ACTION_UP)) {
                val event = MotionEvent.obtain(down, SystemClock.uptimeMillis(), action, point.x, point.y, 0)
                try { assertTrue(decor().dispatchTouchEvent(event)) } finally { event.recycle() }
            }
            frames()
        }
        fun button(id: Int) = nodes().single { node -> node.config.contains(SemanticsActions.OnClick) &&
            node.config.getOrNull(SemanticsProperties.Text)?.any { it.text == activity.getString(id) } == true }
        fun first() = nodes().single { node -> node.config.contains(SemanticsProperties.ToggleableState) &&
            node.config.getOrNull(SemanticsProperties.ContentDescription)?.any { it.endsWith(": Local 0") } == true }
        fun checkSelection(count: Int) {
            val visibleCount = activity.resources.getQuantityString(R.plurals.personal_sync_massen_hinweis,
                count, count, 0, 0, count, 0)
            val semantics = nodes()
            assertEquals(1, semantics.count { node ->
                node.config.getOrNull(SemanticsProperties.Text)?.any { it.text == visibleCount } == true
            })
            assertEquals(count, semantics.count {
                it.config.getOrNull(SemanticsProperties.ToggleableState) == ToggleableState.On
            })
        }
        try {
            val view = ComposeView(activity).apply { setParentCompositionContext(recomposer) }
            activity.setContentView(view)
            scope.launch { recomposer.runRecomposeAndApplyChanges() }
            view.setContent {
                MagnolieThema {
                    if (open) PersonalDeletionReviewDialog(book, "delete", items, { open = false }) {
                        submitted.add(it); open = false
                    }
                }
            }
            controller.start().resume().visible().windowFocusChanged(true)
            repeat(2) { pass ->
                open = true
                frames()
                checkNotNull(checkNotNull(ShadowDialog.getLatestDialog()).window).setLayout(320, 480)
                frames()
                assertEquals(33, nodes().count { it.config.contains(SemanticsProperties.ToggleableState) })
                assertTrue(nodes().any { (it.config.getOrNull(SemanticsProperties.VerticalScrollAxisRange)?.maxValue() ?: 0f) > 0f })
                assertEquals(ToggleableState.On, first().config[SemanticsProperties.ToggleableState])
                checkSelection(33)
                tap(first())
                assertEquals(ToggleableState.Off, first().config[SemanticsProperties.ToggleableState])
                checkSelection(32)
                assertTrue(submitted.isEmpty())
                tap(button(if (pass == 0) R.string.abbrechen else R.string.loeschen))
                assertFalse(open)
                if (pass == 0) assertTrue(submitted.isEmpty())
            }
            assertEquals(items.drop(1), submitted.single())
        } finally {
            controller.pause().stop().destroy()
            recomposer.cancel()
            scope.cancel()
            bitmap.recycle()
        }
    }
}
