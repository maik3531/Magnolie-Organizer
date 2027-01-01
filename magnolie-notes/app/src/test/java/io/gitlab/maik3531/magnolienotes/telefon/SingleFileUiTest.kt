package io.gitlab.maik3531.magnolienotes.telefon

import android.Manifest
import android.app.Application
import android.app.KeyguardManager
import android.app.NotificationManager
import android.content.Intent
import android.os.Looper
import androidx.test.core.app.ApplicationProvider
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowToast

@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], application = Application::class)
class SingleFileUiTest {
    private val app = ApplicationProvider.getApplicationContext<Application>()
    private val manager get() = requireNotNull(app.getSystemService(NotificationManager::class.java))
    private fun idle() = shadowOf(Looper.getMainLooper()).idle()

    private fun present(permission: Boolean = true, test: (SingleFileReceiveTest.Probe) -> Unit) {
        val p = SingleFileReceiveTest.Probe()
        if (permission) shadowOf(app).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        else shadowOf(app).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        try {
            SingleFileUi.present(app, p.transfer)
            idle()
            test(p)
        } finally {
            p.transfer.cancel()
            SingleFileUi.hide(app, p.transfer)
            idle()
        }
    }

    @Test fun noNotificationPermissionDeclinesWithVisibleReason() = present(false) { p ->
        assertFalse(p.transfer.pending())
        assertTrue(manager.activeNotifications.isEmpty())
        assertNotNull(ShadowToast.getTextOfLatestToast())
        assertTrue(p.frames.isEmpty())
    }

    @Test fun lockedDeviceDoesNotShowOrGrant() {
        val keyguard = shadowOf(requireNotNull(app.getSystemService(KeyguardManager::class.java)))
        keyguard.setIsKeyguardLocked(true)
        try {
            present { p ->
                assertFalse(p.transfer.pick())
                assertTrue(manager.activeNotifications.isEmpty())
            }
        } finally { keyguard.setIsKeyguardLocked(false) }
    }

    @Test fun declineFromNotificationIsFinalAndBoundToOneOffer() = present { p ->
        val note = manager.activeNotifications.single().notification
        assertEquals(2, note.actions.size)
        assertEquals(SingleFilePicker::class.java.name, shadowOf(note.actions[0].actionIntent).savedIntent.component?.className)
        assertEquals(SingleFileDecline::class.java.name, shadowOf(note.actions[1].actionIntent).savedIntent.component?.className)
        assertNull(SingleFileUi.lookup(SingleFileUi.action(app, "old", true)))
        note.actions[1].actionIntent.send()
        idle()
        assertFalse(p.transfer.pick())
        assertTrue(p.frames.isEmpty())
    }

    @Test fun acceptActionOpensSystemPickerAndCancelDoesNotAdmitData() = present { p ->
        val note = manager.activeNotifications.single().notification
        val intent = shadowOf(note.actions[0].actionIntent).savedIntent
        assertEquals(SingleFilePicker::class.java.name, intent.component?.className)
        val controller = Robolectric.buildActivity(SingleFilePicker::class.java, intent).setup()
        val activity = controller.get()
        val next = shadowOf(activity).nextStartedActivityForResult
        assertEquals(Intent.ACTION_CREATE_DOCUMENT, next.intent.action)
        assertTrue(next.intent.hasCategory(Intent.CATEGORY_OPENABLE))
        assertEquals("synthetic.bin", next.intent.getStringExtra(Intent.EXTRA_TITLE))
        assertTrue(p.frames.isEmpty())
        shadowOf(activity).receiveResult(next.intent, android.app.Activity.RESULT_CANCELED, Intent())
        idle()
        assertFalse(p.transfer.active())
        assertFalse(p.transfer.choose { p })
        controller.pause().stop().destroy()
    }

    @Test fun foregroundDialogWorksEvenWithNotificationsDenied() {
        val front = Robolectric.buildActivity(android.app.Activity::class.java).setup()
        SingleFileUi.resume(front.get())
        try {
            present(false) { p ->
                val dialog = org.robolectric.shadows.ShadowAlertDialog.getLatestAlertDialog()
                assertTrue(dialog.isShowing)
                assertTrue(manager.activeNotifications.isEmpty())
                dialog.cancel()
                idle()
                assertFalse(p.transfer.pick())
            }
        } finally {
            SingleFileUi.pause(front.get())
            front.pause().stop().destroy()
        }
    }
}
