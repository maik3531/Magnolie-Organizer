package io.gitlab.maik3531.magnolienotes.ui

import android.Manifest
import android.app.Activity
import android.app.Application
import android.app.NotificationChannel
import android.app.NotificationManager
import android.content.ActivityNotFoundException
import android.content.ContextWrapper
import android.provider.Settings
import androidx.test.core.app.ApplicationProvider
import io.gitlab.maik3531.magnolienotes.R
import io.gitlab.maik3531.magnolienotes.aufgaben.Erinnerung
import io.gitlab.maik3531.magnolienotes.zeit.ZeitWecker
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowToast

@RunWith(RobolectricTestRunner::class)
@Config(application = Application::class, sdk = [33])
class ErinnerungsFreigabeTest {
    private val app: Application get() = ApplicationProvider.getApplicationContext()
    private val manager get() = requireNotNull(app.getSystemService(NotificationManager::class.java))

    class TestActivity : Activity() {
        var erneut = false
        override fun shouldShowRequestPermissionRationale(permission: String) =
            permission == Manifest.permission.POST_NOTIFICATIONS && erneut
    }

    @Test fun anfrageUndAblehnungLesenDenAktuellenStandOhneEinstellungsstart() {
        val activity = Robolectric.buildActivity(TestActivity::class.java).setup().get()
        val context = ContextWrapper(activity)
        shadowOf(app).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        assertEquals(FreigabeWeg.FRAGEN, freigabeWeg(context, null, false))
        assertEquals(FreigabeWeg.APP, freigabeWeg(context, Erinnerung.KANAL, true))
        activity.erneut = true
        assertEquals(FreigabeWeg.FRAGEN, freigabeWeg(context, ZeitWecker.CHANNEL, true))
        shadowOf(app).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        assertNull(freigabeWeg(context, Erinnerung.KANAL, true))
        assertNull(shadowOf(app).nextStartedActivity)
    }

    @Test @Config(sdk = [28, 33])
    fun gesperrterKanalBetrifftNurDenPassendenWecker() {
        shadowOf(app).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        for (id in listOf(Erinnerung.KANAL, ZeitWecker.CHANNEL)) {
            assertNull(freigabeWeg(app, id, false))
            manager.createNotificationChannel(NotificationChannel(id, id, NotificationManager.IMPORTANCE_NONE))
            assertEquals(FreigabeWeg.KANAL, freigabeWeg(app, id, false))
            val intent = benachrichtigungsSeite(app, id)
            assertEquals(Settings.ACTION_CHANNEL_NOTIFICATION_SETTINGS, intent.action)
            assertEquals(id, intent.getStringExtra(Settings.EXTRA_CHANNEL_ID))
            assertEquals(app.packageName, intent.getStringExtra(Settings.EXTRA_APP_PACKAGE))
        }
        assertNull(freigabeWeg(app, null, false))
    }

    @Test @Config(sdk = [28, 33])
    fun globaleSperreOeffnetNurAufTippDieAppSeite() {
        shadowOf(app).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        shadowOf(manager).setNotificationsEnabled(false)
        assertEquals(FreigabeWeg.APP, freigabeWeg(app, Erinnerung.KANAL, false))
        val intent = benachrichtigungsSeite(app, null)
        assertEquals(Settings.ACTION_APP_NOTIFICATION_SETTINGS, intent.action)
        assertEquals(app.packageName, intent.getStringExtra(Settings.EXTRA_APP_PACKAGE))
        assertFalse(intent.hasExtra(Settings.EXTRA_CHANNEL_ID))
        assertNull(shadowOf(app).nextStartedActivity)
        shadowOf(manager).setNotificationsEnabled(true)
        assertNull(freigabeWeg(app, Erinnerung.KANAL, false))
    }

    @Test fun fehlendeSystemseiteZeigtHinweis() {
        oeffneBenachrichtigungen(app) { throw ActivityNotFoundException() }
        assertEquals(app.getString(R.string.reminder_permission_unavailable), ShadowToast.getTextOfLatestToast())
    }

    @Test fun anfrageVorKanalWennBeideFreigabenFehlen() {
        val activity = Robolectric.buildActivity(TestActivity::class.java).setup().get()
        manager.createNotificationChannel(NotificationChannel(Erinnerung.KANAL, "Tasks", NotificationManager.IMPORTANCE_NONE))
        shadowOf(app).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        assertEquals(FreigabeWeg.FRAGEN, freigabeWeg(activity, Erinnerung.KANAL, false))
        shadowOf(app).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        assertEquals(FreigabeWeg.KANAL, freigabeWeg(activity, Erinnerung.KANAL, true))
        assertNull(shadowOf(app).nextStartedActivity)
    }
}
