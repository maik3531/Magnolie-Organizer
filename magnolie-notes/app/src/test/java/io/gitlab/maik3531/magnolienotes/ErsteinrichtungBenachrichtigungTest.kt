package io.gitlab.maik3531.magnolienotes

import android.Manifest
import android.app.Application
import android.content.Context
import android.content.ContextWrapper
import android.content.SharedPreferences
import androidx.test.core.app.ApplicationProvider
import io.gitlab.maik3531.magnolienotes.Ersteinrichtung.Aktion
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(application = Application::class, sdk = [34])
class ErsteinrichtungBenachrichtigungTest {
    private val app: Application get() = ApplicationProvider.getApplicationContext()
    private val prefs get() = app.getSharedPreferences("magnolie_ui_settings", Context.MODE_PRIVATE)

    @Test fun failedCommitWithUpdatedCacheCannotAdvanceFinishOrPrompt() {
        shadowOf(app).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        assertTrue(prefs.edit().putInt("onboarding_step_v1", 3).commit())
        val backing = prefs
        val failing = object : SharedPreferences by backing {
            override fun edit(): SharedPreferences.Editor {
                val delegate = backing.edit()
                return object : SharedPreferences.Editor by delegate {
                    override fun commit(): Boolean {
                        delegate.apply() // Der neue Wert ist trotz Fehlermeldung im Prozess sichtbar.
                        return false
                    }
                }
            }
        }
        val context = object : ContextWrapper(app) {
            override fun getSharedPreferences(name: String, mode: Int): SharedPreferences = failing
        }
        fun failedClick(index: Int) {
            assertEquals(index, Ersteinrichtung.navigieren(context, index, Aktion.Weiter) { fail("Early prompt") })
            assertFalse(Ersteinrichtung.abgeschlossen(app))
            assertEquals(index, Ersteinrichtung.startschritt(app))
        }
        failedClick(3)
        assertEquals(4, Ersteinrichtung.navigieren(app, 3, Aktion.Weiter) { fail("Early prompt") })
        repeat(2) { failedClick(4) }
        var questions = 0
        assertEquals(-1, Ersteinrichtung.navigieren(app, 4, Aktion.Weiter) { questions++ })
        assertEquals(1, questions)
    }

    @Test @Config(sdk = [33])
    fun unpairedNavigationResumesBothWaysAndOnlyExplicitLastOkFinishes() {
        shadowOf(app).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        assertEquals(0, Ersteinrichtung.startschritt(app))
        fun navigate(from: Int, action: Aktion, expected: Int) {
            assertEquals(expected, Ersteinrichtung.navigieren(app, from, action) { fail("Early prompt") })
            assertFalse(Ersteinrichtung.abgeschlossen(app))
            assertEquals(expected, prefs.getInt("onboarding_step_v1", 0))
            assertEquals(expected, Ersteinrichtung.startschritt(app))
        }
        navigate(0, Aktion.Zurueck, 0)
        for (i in 0..2) navigate(i, Aktion.Weiter, i + 1)
        navigate(3, Aktion.Zurueck, 2)
        navigate(2, Aktion.Zurueck, 1)
        for (i in 1..3) navigate(i, Aktion.Weiter, i + 1)
        navigate(3, Aktion.Weiter, 4) // verspäteter Klick aus 4/5
        navigate(4, Aktion.Zurueck, 3)
        navigate(3, Aktion.Weiter, 4)

        var questions = 0
        assertEquals(-1, Ersteinrichtung.navigieren(app, 4, Aktion.Weiter) {
            assertTrue(Ersteinrichtung.abgeschlossen(app))
            assertFalse(prefs.contains("onboarding_step_v1"))
            questions++
        })
        assertEquals(-1, Ersteinrichtung.startschritt(app))
        assertEquals(-1, Ersteinrichtung.navigieren(app, 4, Aktion.Weiter) { questions++ })
        assertEquals(1, questions)
    }

    @Test fun invalidProgressNeverCompletesAndLegacyCompletionTakesPrecedence() {
        for (invalid in listOf(-1, 5, Int.MAX_VALUE)) {
            assertTrue(prefs.edit().putInt("onboarding_step_v1", invalid).commit())
            assertEquals(0, Ersteinrichtung.startschritt(app))
            assertEquals(0, Ersteinrichtung.navigieren(app, invalid, Aktion.Weiter) { fail("Unexpected prompt") })
        }
        assertTrue(prefs.edit().putString("onboarding_step_v1", "4").commit())
        assertEquals(0, Ersteinrichtung.startschritt(app))
        assertFalse(Ersteinrichtung.abgeschlossen(app))
        assertTrue(prefs.edit().putInt("onboarding_step_v1", 3)
            .putBoolean("onboarding_completed_v1", true).commit())
        assertEquals(-1, Ersteinrichtung.startschritt(app))
        assertEquals(-1, Ersteinrichtung.navigieren(app, 3, Aktion.Zurueck) { fail("Unexpected prompt") })
    }

    @Test fun firstExplicitCompletionRequestsOnlyOnceAndOnlyAfterSaving() {
        assertFalse(Ersteinrichtung.abgeschlossen(app))
        shadowOf(app).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        var questions = 0
        assertTrue(Ersteinrichtung.abschliessenMitBenachrichtigungsfrage(app) {
            assertTrue(Ersteinrichtung.abgeschlossen(app))
            questions++
        })
        assertTrue(Ersteinrichtung.abschliessenMitBenachrichtigungsfrage(app) { questions++ })
        assertEquals(1, questions)
    }

    @Test fun setupAlreadyCompletedByAnOlderVersionNeverReasksAnExistingDenial() {
        assertTrue(Ersteinrichtung.abschliessen(app))
        shadowOf(app).denyPermissions(Manifest.permission.POST_NOTIFICATIONS)
        assertTrue(Ersteinrichtung.abgeschlossen(app))
        assertTrue(Ersteinrichtung.abschliessenMitBenachrichtigungsfrage(app) { fail("Unexpected prompt") })
    }

    @Test fun permissionAlreadyGrantedDoesNotRequestItAgainAtFirstSetup() {
        shadowOf(app).grantPermissions(Manifest.permission.POST_NOTIFICATIONS)
        assertTrue(Ersteinrichtung.abschliessenMitBenachrichtigungsfrage(app) { fail("Unexpected prompt") })
    }

    @Test @Config(sdk = [28])
    fun preTiramisuDoesNotRequestAnUnavailablePermission() {
        assertTrue(Ersteinrichtung.abschliessenMitBenachrichtigungsfrage(app) { fail("Unexpected prompt") })
    }
}
