package io.gitlab.maik3531.magnolienotes.ui

import android.Manifest
import android.app.Activity
import android.app.Application
import android.content.ContextWrapper
import android.provider.Settings
import androidx.test.core.app.ApplicationProvider
import io.gitlab.maik3531.magnolienotes.zeit.ZeitWlanScan
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.Robolectric
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config

@RunWith(RobolectricTestRunner::class)
@Config(application = Application::class, sdk = [33])
class ZeitWlanFreigabeTest {
    private val app: Application get() = ApplicationProvider.getApplicationContext()
    private val bereit = WlanVoraussetzungen(genau = true, rationale = null, wlan = true, ort = true)

    class TestActivity : Activity() {
        var erneut = false
        override fun shouldShowRequestPermissionRationale(permission: String) =
            erneut && permission == Manifest.permission.ACCESS_FINE_LOCATION
    }

    @Test @Config(sdk = [28, 33, 35])
    fun teilfreigabeUndEntzugBrauchenDenAktuellenStandDesGenauenRechts() {
        val activity = Robolectric.buildActivity(TestActivity::class.java).setup().get()
        val context = ContextWrapper(activity)
        fun stand() = bereit.copy(genau = ZeitWlanScan.permissionGranted(context), rationale = context.wlanRationale())

        shadowOf(app).grantPermissions(Manifest.permission.ACCESS_COARSE_LOCATION)
        shadowOf(app).denyPermissions(Manifest.permission.ACCESS_FINE_LOCATION)
        assertNull(stand().weg(aktiv = false, abgelehnt = false))
        assertEquals(WlanRechteWeg.FRAGEN, stand().weg(true, false))
        assertEquals(WlanRechteWeg.APP, stand().weg(false, true))
        assertEquals(WlanRechteWeg.APP, stand().weg(true, true))
        activity.erneut = true
        assertEquals(WlanRechteWeg.FRAGEN, stand().weg(true, true))
        assertEquals(WlanRechteWeg.FRAGEN, stand().weg(false, true))
        shadowOf(app).grantPermissions(Manifest.permission.ACCESS_FINE_LOCATION)
        assertNull(stand().weg(true, true))
        assertTrue(stand().bereit)
        activity.erneut = false
        shadowOf(app).denyPermissions(Manifest.permission.ACCESS_FINE_LOCATION)
        assertEquals(WlanRechteWeg.FRAGEN, stand().weg(true, false))
        assertNull(shadowOf(app).nextStartedActivity)
    }

    @Test fun systemdiensteUndAppRechtSindUnabhaengig() {
        for (wlan in listOf(false, true)) for (ort in listOf(false, true)) {
            val stand = bereit.copy(wlan = wlan, ort = ort)
            assertEquals(wlan && ort, stand.bereit)
            assertNull(stand.weg(true, false))
            val fehlt = stand.copy(genau = false, rationale = false)
            assertFalse(fehlt.bereit)
            assertEquals(WlanRechteWeg.FRAGEN, fehlt.weg(true, false))
            assertEquals(WlanRechteWeg.APP, fehlt.weg(true, true))
        }
    }

    @Test fun nurDieAusdruecklichGewaehlteAktionWirdFortgesetzt() {
        fun aktionen(stand: WlanVoraussetzungen, anlass: WlanAnlass?) = buildList<String> {
            stand.nachAntwort(anlass, { add("an") }, { add("suche") })
        }
        assertEquals(listOf("an", "suche"), aktionen(bereit, WlanAnlass.EINSCHALTEN))
        assertEquals(listOf("suche"), aktionen(bereit, WlanAnlass.SUCHEN))
        assertTrue(aktionen(bereit, WlanAnlass.FREIGABE).isEmpty())
        assertTrue(aktionen(bereit, null).isEmpty())
        for (anlass in WlanAnlass.values()) {
            assertTrue(aktionen(bereit.copy(genau = false), anlass).isEmpty())
        }
        for (stand in listOf(bereit.copy(wlan = false), bereit.copy(ort = false))) {
            assertEquals(listOf("an"), aktionen(stand, WlanAnlass.EINSCHALTEN))
            assertTrue(aktionen(stand, WlanAnlass.SUCHEN).isEmpty())
            assertTrue(aktionen(stand, WlanAnlass.FREIGABE).isEmpty())
        }
    }

    @Test fun appSeiteZieltNurAufDasEigenePaketUndStartetNichtSelbst() {
        val intent = wlanAppSeite(app)
        assertEquals(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, intent.action)
        assertEquals("package:${app.packageName}", intent.dataString)
        assertNull(intent.extras)
        assertNull(shadowOf(app).nextStartedActivity)
    }
}
