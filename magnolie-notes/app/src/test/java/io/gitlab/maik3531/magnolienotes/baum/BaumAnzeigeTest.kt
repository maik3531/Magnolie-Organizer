package io.gitlab.maik3531.magnolienotes.baum

import org.junit.Assert.assertEquals
import org.junit.Assert.assertTrue
import org.junit.Test

class BaumAnzeigeTest {
    private var daten = BaumAnzeige.Angaben("Notes", "Läuft", "de")
    private val meldungen = mutableListOf<BaumAnzeige.Angaben>()
    private var fehler = false
    private val anzeige = BaumAnzeige({ daten.copy() }) {
        check(!fehler)
        meldungen.add(it)
    }

    @Test
    fun achtStundenUnveraendert() {
        anzeige.starten()
        repeat(8 * 60 * 60 / 30) { anzeige.abgleichen() }
        assertEquals(listOf(daten), meldungen)
    }

    @Test
    fun titelLanTextUndSpracheJeEinmal() {
        anzeige.starten()
        val folge = listOf(
            daten,
            daten.copy(titel = "Baum"),
            daten.copy(titel = "Baum", text = "Wartet auf LAN"),
            daten.copy(titel = "Baum", text = "Wartet auf LAN", sprachen = "de-AT")
        )
        for (neu in folge.drop(1)) {
            daten = neu
            repeat(2) { anzeige.abgleichen() }
        }
        assertEquals(folge, meldungen)
    }

    @Test
    fun jederStartMeldetSofortAuchNachStop() {
        anzeige.starten()
        anzeige.starten()
        assertEquals(listOf(daten, daten), meldungen)
        anzeige.anhalten()
        anzeige.starten()
        assertEquals(List(3) { daten }, meldungen)
    }

    @Test
    fun verspaeteterTaktNachStopBleibtStumm() {
        anzeige.starten()
        anzeige.anhalten()
        daten = daten.copy(text = "Wartet auf LAN")
        anzeige.abgleichen()
        assertEquals(1, meldungen.size)
    }

    @Test
    fun fehlgeschlagenerNeustartVerwirftAlteBestaetigung() {
        anzeige.starten()
        fehler = true
        assertTrue(runCatching { anzeige.starten() }.exceptionOrNull() is IllegalStateException)
        fehler = false
        anzeige.abgleichen()
        assertEquals(listOf(daten, daten), meldungen)
    }

    @Test
    fun fehlgeschlageneMeldungWirdWiederholt() {
        anzeige.starten()
        daten = daten.copy(text = "Wartet auf LAN")
        fehler = true
        assertTrue(runCatching { anzeige.abgleichen() }.exceptionOrNull() is IllegalStateException)
        fehler = false
        repeat(2) { anzeige.abgleichen() }
        assertEquals(2, meldungen.size)
        assertEquals(daten, meldungen.last())
    }
}
