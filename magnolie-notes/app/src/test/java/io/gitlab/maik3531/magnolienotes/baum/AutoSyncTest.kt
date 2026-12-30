package io.gitlab.maik3531.magnolienotes.baum

import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class AutoSyncTest {
    @Test
    fun `nur WLAN im laufenden Dienst und nach sechs Stunden synchronisiert`() {
        val jetzt = AutoSync.ABSTAND_MS * 2
        assertTrue(AutoSync.sollLaufen(true, true, true, 0, jetzt, true))
        assertFalse(AutoSync.sollLaufen(true, true, false, 0, jetzt, true))
        assertFalse(AutoSync.sollLaufen(true, false, true, 0, jetzt, true))
        assertFalse(AutoSync.sollLaufen(true, true, true, jetzt - 1_000, jetzt, true))
        assertFalse(AutoSync.sollLaufen(false, true, true, 0, jetzt, true))
    }

    @Test
    fun `WLAN erst nach Faelligkeit LAN-Recht und Partner pruefen`() {
        val faellig = AutoSync.ABSTAND_MS
        fun pruefe(
            erwartet: String, an: Boolean = true, dienst: Boolean = true,
            jetzt: Long = faellig, lan: Boolean = true, partner: Boolean = true,
            wlan: Boolean = true
        ) {
            val aufrufe = StringBuilder()
            val laeuft = AutoSync.sollLaufenMitAbfragen(
                an, dienst, 0L, jetzt,
                lanErlaubt = { aufrufe.append('L'); lan },
                hatPartner = { aufrufe.append('P'); partner },
                istWlan = { aufrufe.append('W'); wlan }
            )
            assertEquals(erwartet, aufrufe.toString())
            assertEquals(lan && AutoSync.sollLaufen(an, dienst, wlan, 0L, jetzt, partner), laeuft)
            assertEquals(erwartet == "LPW" && wlan, laeuft)
        }
        pruefe("", an = false)
        pruefe("", dienst = false)
        pruefe("", jetzt = faellig - 1)
        pruefe("L", lan = false)
        pruefe("LP", partner = false)
        pruefe("LPW", wlan = false)
        pruefe("LPW")
    }

    @Test
    fun `720 Takte bis eine Millisekunde vor Faelligkeit ohne Abfragen`() {
        var lan = 0
        var partner = 0
        var wlan = 0
        val zuletzt = 1234L
        repeat(720) { takt ->
            assertFalse(AutoSync.sollLaufenMitAbfragen(
                true, true, zuletzt, zuletzt + (takt + 1) * 30_000L - 1,
                { lan++; true }, { partner++; true }, { wlan++; true }
            ))
        }
        assertEquals(0, lan)
        assertEquals(0, partner)
        assertEquals(0, wlan)
    }
}
