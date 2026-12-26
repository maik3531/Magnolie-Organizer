package io.gitlab.maik3531.magnolienotes.telefon

import kotlinx.serialization.json.Json
import org.junit.Assert.*
import org.junit.Test

class TelefonPairFinishClockTest {
    private val format = Json { encodeDefaults = true; ignoreUnknownKeys = false }
    private val peer = TelefonPeer("desktop", "Desktop", "key", state = "paired_unverified",
        pending_finish = "original proof", pending_finish_expires_ms = 10_000_000L,
        pending_finish_clock = TelefonPairFinishClock("boot:42", 1_000L))

    @Test fun restartedReaderKeepsTheOriginalLocalWindow() {
        val saved = format.encodeToString(TelefonPeer.serializer(), peer)
        val restored = format.decodeFromString(TelefonPeer.serializer(), saved)
        assertEquals("original proof", restored.pending_finish)
        for (wall in listOf(6_400_000L, 13_600_000L)) {
            assertTrue(restored.pendingFinishCurrent("boot:42", 1_001L, wall))
            assertTrue(restored.pendingFinishCurrent("boot:42", 600_999L, wall))
            assertFalse(restored.pendingFinishCurrent("boot:42", 601_000L, wall))
            assertFalse(restored.pendingFinishCurrent("boot:42", 999L, wall))
            assertFalse(restored.pendingFinishCurrent("boot:43", 1_001L, wall))
        }
    }

    @Test fun legacyAndCompletedProfilesKeepTheirStorageShape() {
        val legacy = peer.copy(pending_finish_clock = null)
        val restored = format.decodeFromString(TelefonPeer.serializer(), format.encodeToString(TelefonPeer.serializer(), legacy))
        assertTrue(restored.pendingFinishCurrent("boot:42", 1_001L, 9_999_999L))
        assertFalse(restored.pendingFinishCurrent("boot:42", 1_001L, 10_000_000L))
        val completed = peer.completePairing()
        assertEquals("paired", completed.state)
        assertEquals("", completed.pending_finish)
        assertNull(completed.pending_finish_clock)
        assertFalse(format.encodeToString(TelefonPeer.serializer(), completed).contains("\"pending_finish_clock\""))
    }
}
