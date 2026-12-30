package io.gitlab.maik3531.magnolienotes.journal

import org.junit.Assert.*
import org.junit.Test

class JournalPlanTest {
    private val stunde = 3_600_000L
    private val basis = 1_800_000_000_000L

    @Test fun `echte Periode und Start an der Faelligkeitsgrenze`() {
        for ((interval, stunden) in listOf(
            JournalIntervall.SECHS_STUNDEN to 6,
            JournalIntervall.ZWOELF_STUNDEN to 12,
            JournalIntervall.TAEGLICH to 24,
            JournalIntervall.WOECHENTLICH to 168
        )) {
            val dauer = stunden * stunde
            val termin = basis + dauer
            assertEquals(JournalPlan(dauer, basis), journalPlan(interval, null, basis))
            assertEquals(JournalPlan(dauer, termin), journalPlan(interval, basis, termin - 1))
            assertEquals(JournalPlan(dauer, termin), journalPlan(interval, basis, termin))
            assertEquals(JournalPlan(dauer, termin + 1), journalPlan(interval, basis, termin + 1))
            assertEquals(JournalPlan(dauer, termin), journalPlan(interval, basis, basis))
        }
    }

    @Test fun `manuelle Sicherung verschiebt den alten Lauf nur um die Restzeit`() {
        val interval = JournalIntervall.SECHS_STUNDEN
        val manuell = basis + 2 * stunde
        val alt = basis + 6 * stunde
        assertFalse(JournalRegeln.due(manuell, alt, interval))
        val neu = requireNotNull(journalPlan(interval, manuell, alt))
        assertEquals(basis + 8 * stunde, neu.naechsterStartMs)
        assertTrue(JournalRegeln.due(manuell, neu.naechsterStartMs, interval))
    }

    @Test fun `Wechsel und AUS verwenden nur aktuelle Einstellung und letzte Sicherung`() {
        val jetzt = basis + 9 * stunde
        assertEquals(JournalPlan(6 * stunde, jetzt), journalPlan(JournalIntervall.SECHS_STUNDEN, basis, jetzt))
        assertEquals(JournalPlan(24 * stunde, basis + 24 * stunde), journalPlan(JournalIntervall.TAEGLICH, basis, jetzt))
        assertNull(journalPlan(JournalIntervall.AUS, basis, jetzt))
        assertNull(journalPlan(JournalIntervall.AUS, null, jetzt))
    }

    @Test fun `Zeitgrenze bleibt ein gueltiger Override`() {
        assertEquals(Long.MAX_VALUE - 1,
            journalPlan(JournalIntervall.WOECHENTLICH, Long.MAX_VALUE, basis)!!.naechsterStartMs)
    }
}
