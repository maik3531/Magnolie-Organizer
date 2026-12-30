package io.gitlab.maik3531.magnolienotes.ui

import android.Manifest
import android.app.AlarmManager
import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.ActivityNotFoundException
import android.content.ContextWrapper
import android.content.Intent
import android.os.Build
import android.provider.Settings
import android.os.Looper
import android.view.View
import androidx.activity.ComponentActivity
import androidx.compose.runtime.*
import androidx.compose.runtime.snapshots.Snapshot
import androidx.compose.ui.InternalComposeUiApi
import androidx.compose.ui.platform.ComposeView
import androidx.compose.ui.platform.ViewRootForTest
import androidx.compose.ui.semantics.*
import androidx.compose.ui.platform.LocalContext
import io.gitlab.maik3531.magnolienotes.zeit.ZeitWecker
import org.robolectric.shadows.ShadowToast
import io.gitlab.maik3531.magnolienotes.R
import io.gitlab.maik3531.magnolienotes.daten.ZeiterfassungStand
import kotlinx.coroutines.*
import org.junit.After
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.android.controller.ActivityController
import org.robolectric.annotation.Config
import java.time.Duration

@OptIn(InternalComposeUiApi::class)
@RunWith(RobolectricTestRunner::class)
@Config(application = Application::class, sdk = [28, 31, 35], qualifiers = "de")
class WeckerFreigabeUiTest {
    private val clock = BroadcastFrameClock()
    private val scope = CoroutineScope(Dispatchers.Main + clock + Job())
    private val recomposer = Recomposer(scope.coroutineContext)
    private var controller: ActivityController<ComponentActivity>? = null
    private lateinit var view: ComposeView
    private val state = mutableStateOf(ZeiterfassungStand())
    private val busy = mutableStateOf(false)
    private var frame = 0L
    private var saves = 0

    private val starts = mutableListOf<Intent>()
    private var failure: RuntimeException? = null
    private val exact = R.string.aufgabe_wecker_erlauben
    private val activity get() = controller!!.get()
    private val alarms get() = shadowOf(requireNotNull(activity.getSystemService(AlarmManager::class.java)))

    private fun launch(enabled: Boolean = true, blockedChannel: Boolean = false) {
        controller = Robolectric.buildActivity(ComponentActivity::class.java).create()
        if (Build.VERSION.SDK_INT >= 31) org.robolectric.shadows.ShadowAlarmManager.setCanScheduleExactAlarms(false)
        if (Build.VERSION.SDK_INT >= 33) shadowOf(activity.application).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        if (blockedChannel) {
            requireNotNull(activity.getSystemService(NotificationManager::class.java)).createNotificationChannel(
                NotificationChannel(ZeitWecker.CHANNEL, "Zeit", NotificationManager.IMPORTANCE_NONE))
        }
        if (enabled) state.value = state.value.copy(endAlarm = state.value.endAlarm.copy(clockMinute = 960))
        val context = object : ContextWrapper(activity) {
            override fun startActivity(intent: Intent) {
                starts.add(intent)
                failure?.let { throw it }
            }
        }
        view = ComposeView(activity)
        view.setParentCompositionContext(recomposer)
        activity.setContentView(view)
        scope.launch { recomposer.runRecomposeAndApplyChanges() }
        view.setContent {
            CompositionLocalProvider(LocalContext provides context) {
                MagnolieThema {
                    ZeitFeierabendOptionen(state.value, busy.value) { _, _ -> saves++ }
                }
            }
        }
        controller!!.start().resume().visible().windowFocusChanged(true)
        frames()
    }

    private fun frames() {
        repeat(12) {
            Snapshot.sendApplyNotifications(); shadowOf(Looper.getMainLooper()).idle()
            frame += 16_000_000; clock.sendFrame(frame)
            shadowOf(Looper.getMainLooper()).idleFor(Duration.ofMillis(16))
            view.measure(View.MeasureSpec.makeMeasureSpec(480, View.MeasureSpec.EXACTLY), View.MeasureSpec.makeMeasureSpec(1600, View.MeasureSpec.EXACTLY))
            view.layout(0, 0, 480, 1600)
        }
    }
    private fun nodes(): List<SemanticsNode> {
        fun collect(node: SemanticsNode): List<SemanticsNode> = listOf(node) + node.children.flatMap(::collect)
        return collect((view.getChildAt(0) as ViewRootForTest).semanticsOwner.rootSemanticsNode)
    }
    private fun buttons(label: Int) = nodes().filter { node ->
        node.config.getOrNull(SemanticsActions.OnClick) != null &&
            node.config.getOrNull(SemanticsProperties.Text)?.any { it.text == controller!!.get().getString(label) } == true
    }
    private fun click(label: Int) { assertTrue(buttons(label).single().config[SemanticsActions.OnClick].action!!.invoke()); frames() }

    @Test fun feierabendZeigtErstNachAktivierungDenZeitkanal() {
        launch(enabled = false, blockedChannel = true)
        assertTrue(buttons(exact).isEmpty())
        assertTrue(buttons(R.string.reminder_permission_settings).isEmpty())
        val toggle = nodes().single { node ->
            node.config.getOrNull(SemanticsProperties.ContentDescription)?.contains(activity.getString(R.string.aufgabe_erinnern)) == true
        }
        toggle.config[SemanticsActions.OnClick].action!!.invoke()
        frames()
        assertEquals(if (Build.VERSION.SDK_INT >= 31) 1 else 0, buttons(exact).size)
        assertTrue(starts.isEmpty())
        click(R.string.reminder_permission_settings)
        assertEquals(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS, starts.single().action)
        assertEquals(ZeitWecker.CHANNEL, starts.single().getStringExtra(Settings.EXTRA_CHANNEL_ID))
        assertEquals(0, saves)
    }

    @Test @Config(sdk = [35])
    fun benachrichtigungsrechtWirdBeiRueckkehrNurGelesen() {
        launch()
        val app = shadowOf(activity.application)
        controller!!.pause()
        app.denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        controller!!.resume()
        frames()
        assertEquals(1, buttons(R.string.reminder_permission_allow).size)
        assertNull(shadowOf(activity).lastRequestedPermission)
        controller!!.pause()
        app.grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        controller!!.resume()
        frames()
        assertTrue(buttons(R.string.reminder_permission_allow).isEmpty())
        assertEquals(1, buttons(exact).size)
        assertTrue(starts.isEmpty())
        assertEquals(0, saves)
    }

    @Test @Config(sdk = [31, 35])
    fun rueckkehrAktualisiertBeideRichtungenOhneErneutenStart() {
        launch()
        click(exact)
        assertEquals(Settings.ACTION_REQUEST_SCHEDULE_EXACT_ALARM, starts.single().action)
        assertEquals("package:" + activity.packageName, starts.single().dataString)
        for (allowed in listOf(false, true, false)) {
            controller!!.pause()
            org.robolectric.shadows.ShadowAlarmManager.setCanScheduleExactAlarms(allowed)
            controller!!.resume()
            frames()
            assertEquals(if (allowed) 0 else 1, buttons(exact).size)
        }
        assertEquals(1, starts.size)
        assertEquals(0, saves)
        assertTrue(alarms.scheduledAlarms.isEmpty())
    }

    @Test @Config(sdk = [31, 35])
    fun pausiertBeschaeftigtOderSchonErlaubtBleibtDieSeiteGeschlossen() {
        launch()
        busy.value = true
        frames()
        assertNotNull(buttons(exact).single().config.getOrNull(SemanticsProperties.Disabled))
        busy.value = false
        frames()
        val action = buttons(exact).single().config[SemanticsActions.OnClick].action!!
        controller!!.pause()
        action.invoke()
        controller!!.resume()
        frames()
        org.robolectric.shadows.ShadowAlarmManager.setCanScheduleExactAlarms(true)
        click(exact)
        assertTrue(buttons(exact).isEmpty())
        assertTrue(starts.isEmpty())
        assertEquals(0, saves)
    }

    @Test @Config(sdk = [31, 35])
    fun fehlendeUndGesperrteSeiteZeigenJeEinenHinweis() {
        launch()
        for (error in listOf(ActivityNotFoundException(), SecurityException())) {
            failure = error
            val before = ShadowToast.shownToastCount()
            click(exact)
            assertEquals(before + 1, ShadowToast.shownToastCount())
            assertEquals(activity.getString(R.string.reminder_permission_unavailable), ShadowToast.getTextOfLatestToast())
        }
        assertEquals(2, starts.size)
        assertEquals(0, saves)
    }

    @After fun close() { controller?.pause()?.stop()?.destroy(); recomposer.cancel(); scope.cancel() }
}
