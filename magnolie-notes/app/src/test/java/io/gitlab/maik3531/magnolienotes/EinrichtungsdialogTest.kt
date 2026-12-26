package io.gitlab.maik3531.magnolienotes

import android.Manifest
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
import androidx.compose.ui.geometry.Rect
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.platform.ViewRootForTest
import androidx.compose.ui.semantics.*
import androidx.test.core.app.ApplicationProvider
import io.gitlab.maik3531.magnolienotes.ui.MagnolieThema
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
class EinrichtungsdialogTest {
    private val app: Application get() = ApplicationProvider.getApplicationContext()
    private var questions = 0

    @Test fun unpairedDialogResumesScrollsAndFinishesOnlyOnLastClick() {
        shadowOf(app).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        withDialog {
            step(1)
            for (i in 2..4) {
                click(R.string.ok)
                step(i)
            }
        }
        withDialog {
            step(4)
            val before = actions(4)
            val scroll = body()
            val max = scroll.config[SemanticsProperties.VerticalScrollAxisRange].maxValue()
            assertTrue(diagnostic(4), max > 0f && max < Int.MAX_VALUE.toFloat())
            assertTrue(diagnostic(4), scroll.config[SemanticsActions.ScrollBy].action!!.invoke(0f, 100f))
            frames()
            assertTrue(diagnostic(4), body().config[SemanticsProperties.VerticalScrollAxisRange].value() > 0f)
            assertEquals(diagnostic(4), before, actions(4))
            click(R.string.ok)
            step(5)
            click(R.string.zurueck)
            step(4)
            click(R.string.ok)
            step(5)
        }
        withDialog {
            step(5)
            click(R.string.ok)
            assertFalse(ShadowDialog.getLatestDialog()?.isShowing == true)
            assertEquals(1, questions)
        }
        withDialog {
            assertEquals(-1, Ersteinrichtung.startschritt(app))
            assertFalse(ShadowDialog.getLatestDialog()?.isShowing == true)
            assertEquals(1, questions)
        }
    }

    // Jede Activity bekommt eine neue Composition; nur die Preferences bleiben erhalten.
    private fun withDialog(check: Host.() -> Unit) {
        val host = Host()
        try {
            host.launch()
            host.check()
        } finally {
            host.close()
        }
    }

    private inner class Host {
        private val controller = Robolectric.buildActivity(ComponentActivity::class.java).create()
        private val clock = BroadcastFrameClock()
        private val scope = CoroutineScope(Dispatchers.Main + clock + Job())
        private val recomposer = Recomposer(scope.coroutineContext)
        private val bitmap = Bitmap.createBitmap(320, 480, Bitmap.Config.ARGB_8888)
        private var nanos = 0L
        private var halfway = ""

        fun launch() {
            val activity = controller.get()
            val view = ComposeView(activity).apply { setParentCompositionContext(recomposer) }
            activity.setContentView(view)
            scope.launch { recomposer.runRecomposeAndApplyChanges() }
            view.setContent {
                MagnolieThema {
                    var index by remember { mutableStateOf(Ersteinrichtung.startschritt(activity)) }
                    if (index >= 0) Einrichtungsdialog(index, { index = it }) {
                        assertTrue(Ersteinrichtung.abgeschlossen(app))
                        questions++
                    }
                }
            }
            controller.start().resume().visible().windowFocusChanged(true)
            frames()
            // Die Fensterverwaltung soll auch nach einer Neuzusammensetzung dieselben
            // Constraints liefern. Kein zweites manuelles Layout neben ViewRootImpl.
            ShadowDialog.getLatestDialog()?.takeIf { it.isShowing }?.let {
                checkNotNull(it.window).setLayout(320, 480)
                frames()
            }
        }

        fun close() {
            controller.pause().stop().destroy()
            recomposer.cancel()
            scope.cancel()
            bitmap.recycle()
        }

        fun frames() {
            halfway = ""
            repeat(24) { frame ->
                Snapshot.sendApplyNotifications()
                shadowOf(Looper.getMainLooper()).idle()
                nanos += 16_000_000
                clock.sendFrame(nanos)
                shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(16))
                // Das Dialogfenster hat eine eigene DecorView. Auch bei unveränderter
                // Fenstergröße verarbeitet Compose ausstehendes Layout beim Zeichnen.
                ShadowDialog.getLatestDialog()?.takeIf { it.isShowing }?.let {
                    checkNotNull(it.window).decorView.draw(Canvas(bitmap))
                }
                if (frame == 11 && ShadowDialog.getLatestDialog()?.isShowing == true) {
                    halfway = geometry()
                }
            }
        }

        private fun nodes(): List<SemanticsNode> {
            fun walk(node: SemanticsNode): List<SemanticsNode> = listOf(node) + node.children.flatMap(::walk)
            fun roots(view: View): List<SemanticsNode> = when (view) {
                is ViewRootForTest -> walk(view.semanticsOwner.rootSemanticsNode)
                is ViewGroup -> (0 until view.childCount).flatMap { roots(view.getChildAt(it)) }
                else -> emptyList()
            }
            val dialog = checkNotNull(ShadowDialog.getLatestDialog())
            assertTrue(dialog.isShowing)
            return roots(checkNotNull(dialog.window).decorView)
        }

        private fun SemanticsNode.hasText(label: String) =
            config.getOrNull(SemanticsProperties.Text)?.any { it.text == label } == true

        fun body() = nodes().single { it.config.contains(SemanticsProperties.VerticalScrollAxisRange) }

        private fun decor() = checkNotNull(checkNotNull(ShadowDialog.getLatestDialog()).window).decorView

        fun diagnostic(number: Int) = "step=$number\n$halfway\n${geometry()}"

        private fun geometry() = buildString {
            append("frame=${nanos / 16_000_000}")
            fun describe(view: View) {
                val origin = IntArray(2)
                view.getLocationInWindow(origin)
                append("\n${view.javaClass.simpleName} at=${origin.contentToString()} ")
                append("measured=${view.measuredWidth}x${view.measuredHeight} actual=${view.width}x${view.height}")
                append(" shown=${view.isShown} alpha=${view.alpha} requested=${view.isLayoutRequested}")
                if (view is ViewGroup && view !is ViewRootForTest) {
                    for (i in 0 until view.childCount) describe(view.getChildAt(i))
                }
            }
            describe(decor())
            for (node in nodes()) {
                val kind = when {
                    node.hasText(app.getString(R.string.ok)) -> "OK"
                    node.hasText(app.getString(R.string.zurueck)) -> "Back"
                    else -> "node"
                }
                append("\n$kind#${node.id} pos=${node.positionInRoot} size=${node.size}")
                append(" root=${node.boundsInRoot} window=${node.boundsInWindow}")
                append(" click=${node.config.contains(SemanticsActions.OnClick)}")
                append(" disabled=${node.config.contains(SemanticsProperties.Disabled)}")
                node.config.getOrNull(SemanticsProperties.VerticalScrollAxisRange)?.let {
                    append(" scroll=${it.value()}/${it.maxValue()}")
                }
            }
        }

        fun actions(number: Int): Map<Int, Rect> {
            val info = diagnostic(number)
            val window = decor()
            assertTrue(info, window.isShown && window.alpha > 0f && window.width == 320 && window.height == 480)
            val viewport = body().boundsInWindow
            assertTrue(info, viewport.width > 0f && viewport.height > 0f)
            val buttons = nodes().filter { it.config.contains(SemanticsActions.OnClick) }
            val ids = if (number == 1) listOf(R.string.ok) else listOf(R.string.ok, R.string.zurueck)
            assertEquals(info, ids.size, buttons.size)
            val bounds = ids.associateWith { id ->
                val node = buttons.singleOrNull { it.hasText(app.getString(id)) }
                    ?: throw AssertionError(info)
                val rect = node.boundsInWindow
                assertTrue(info, !node.config.contains(SemanticsProperties.Disabled) &&
                    node.config[SemanticsActions.OnClick].action != null &&
                    rect.width > 0f && rect.height > 0f &&
                    rect.width == node.size.width.toFloat() && rect.height == node.size.height.toFloat() &&
                    rect.left >= 0f && rect.right <= 320f && rect.top >= viewport.bottom && rect.bottom <= 480f)
                rect
            }
            bounds[R.string.zurueck]?.let { back ->
                assertFalse(info, back.overlaps(bounds.getValue(R.string.ok)))
            }
            return bounds
        }

        fun click(id: Int) {
            val number = Ersteinrichtung.startschritt(app) + 1
            val center = actions(number).getValue(id).center
            val info = diagnostic(number)
            val view = decor()
            val down = SystemClock.uptimeMillis()
            for (action in listOf(MotionEvent.ACTION_DOWN, MotionEvent.ACTION_UP)) {
                val event = MotionEvent.obtain(down, SystemClock.uptimeMillis(), action, center.x, center.y, 0)
                try {
                    assertTrue(info, view.dispatchTouchEvent(event))
                } finally {
                    event.recycle()
                }
            }
            frames()
        }

        fun step(number: Int) {
            val title = app.getString(Ersteinrichtung.schritte[number - 1].titel)
            assertTrue(diagnostic(number), nodes().any { it.hasText("$title · $number/5") })
            assertEquals(number - 1, Ersteinrichtung.startschritt(app))
            assertEquals(0, questions)
            assertEquals(0f, body().config[SemanticsProperties.VerticalScrollAxisRange].value(), 0f)
            actions(number)
        }
    }
}
