package io.gitlab.maik3531.magnolienotes.baum

import android.app.Application
import android.content.Context
import android.content.ContextWrapper
import androidx.test.core.app.ApplicationProvider
import io.gitlab.maik3531.magnolienotes.daten.*
import org.junit.Assert.*
import org.junit.Test
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.annotation.Config
import java.io.File
import javax.crypto.spec.SecretKeySpec

@RunWith(RobolectricTestRunner::class)
@Config(manifest = Config.NONE, application = Application::class, sdk = [34])
class AutoSyncStateTest {
    private val vorher = 1_700_000_000_000L
    private val jetzt = vorher + AutoSync.ABSTAND_MS

    // Nur den Laufzustand nachbilden: dienstStarten würde einen Server öffnen.
    private fun laufend(werk: Baumwerk, wert: Boolean) {
        Baumwerk::class.java.getDeclaredField("dienstLaeuft").apply {
            isAccessible = true
            setBoolean(werk, wert)
        }
    }

    private fun mitWerk(test: (Ablage, Baumwerk) -> Unit) {
        val dir = kotlin.io.path.createTempDirectory("auto-sync-").toFile()
        try {
            val context = object : ContextWrapper(ApplicationProvider.getApplicationContext<Context>()) {
                override fun getApplicationContext(): Context = this
                override fun getFilesDir(): File = dir
            }
            val ablage = Ablage.fuerTest(context) { SecretKeySpec(ByteArray(32), "AES") }
            val keys = Krypto.neuesSchluesselpaar()
            val ziele = listOf("eins", "zwei").map {
                Partner(it, oeffentlich = Krypto.b64(Krypto.neuesSchluesselpaar().second),
                    bestaetigt = true, vertraut = true, protokoll = "baum-fs1",
                    adresse = "", fernAdresse = "", bluetooth = "")
            }
            ablage.setzeBaum(Baumzustand(kennung = "lokal", name = "Test",
                geheim = Krypto.b64(keys.first), oeffentlich = Krypto.b64(keys.second),
                syncEpoch = "test", dienstAn = true, bluetoothAn = false, automatischWlan = true,
                letzteAutoSync = vorher, partner = ziele))
            check(ablage.baum.value.partner.all { Versand.wegeZu(it, false).isEmpty() })
            val werk = Baumwerk.fuerTest(ablage, context)
            laufend(werk, true)
            test(ablage, werk)
        } finally {
            dir.deleteRecursively()
        }
    }

    @Test fun widerrufBeiWlanAbfrageVerbrauchtKeinIntervall() = mitWerk { ablage, werk ->
        var abfragen = 0
        assertFalse(werk.automatischSynchronisierenWennFaellig({
            abfragen++
            ablage.aendereBaum { it.copy(automatischWlan = false) }
            true
        }, jetzt))
        assertEquals(1, abfragen)
        assertEquals(vorher, ablage.baum.value.letzteAutoSync)
        assertTrue(ablage.baum.value.postfach.isEmpty())
    }

    @Test fun dienstStoppBeiWlanAbfrageTrotzGespeichertemDienstAn() = mitWerk { ablage, werk ->
        assertFalse(werk.automatischSynchronisierenWennFaellig({
            laufend(werk, false)
            true
        }, jetzt))
        assertTrue(ablage.baum.value.dienstAn)
        assertFalse(werk.automatischSynchronisierenWennFaellig({ error("Dienst aus") }, jetzt))
        assertEquals(vorher, ablage.baum.value.letzteAutoSync)
        assertTrue(ablage.baum.value.postfach.isEmpty())
    }

    @Test fun widerrufDesErstenPartnersLaesstZweitenStarten() = mitWerk { ablage, werk ->
        assertTrue(werk.automatischSynchronisierenWennFaellig({
            ablage.aendereBaum { alt -> alt.copy(partner = alt.partner.map {
                if (it.kennung == "eins") it.copy(vertraut = false) else it
            }) }
            true
        }, jetzt))
        assertEquals(listOf("zwei"), ablage.baum.value.postfach.map { it.an })
        assertEquals(jetzt, ablage.baum.value.letzteAutoSync)
    }

    @Test fun beidePartnerGenauEinmalAmIntervallrand() = mitWerk { ablage, werk ->
        assertFalse(werk.automatischSynchronisierenWennFaellig({ error("Zu früh") }, jetzt - 1))
        assertTrue(werk.automatischSynchronisierenWennFaellig({ true }, jetzt))
        val start = ablage.baum.value
        assertEquals(jetzt, start.letzteAutoSync)
        assertEquals(listOf("eins", "zwei"), start.postfach.map { it.an }.sorted())
        assertTrue(start.postfach.all { it.art == "sync_anfrage" })
        assertFalse(werk.automatischSynchronisierenWennFaellig({ error("Doppelstart") }, jetzt + 1))
        assertEquals(start, ablage.baum.value)
    }
}
