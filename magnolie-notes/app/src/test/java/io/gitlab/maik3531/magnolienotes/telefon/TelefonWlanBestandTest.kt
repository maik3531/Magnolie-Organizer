package io.gitlab.maik3531.magnolienotes.telefon

import org.junit.Assert.*
import org.junit.Test

class TelefonWlanBestandTest {
    private val state = TelefonWlanBestand<String>()

    @Test fun startupAndOverlappingHandover() {
        assertTrue(state.seed(listOf("A")))
        assertNull(state.update("A", true))
        assertEquals(true, state.update("B", true))
        assertNull(state.update("A", false))
        assertNull(state.update("B", true))
        assertEquals(false, state.update("B", false))
        assertNull(state.update("B", false))
    }

    @Test fun eligibilityCanReturnOnTheSameNetwork() {
        assertFalse(state.seed(emptyList()))
        assertNull(state.update("A", false))
        assertEquals(true, state.update("A", true))
        assertEquals(false, state.update("A", false))
        assertEquals(true, state.update("A", true))
    }

    @Test fun startupRemembersEveryNetwork() {
        assertTrue(state.seed(listOf("A", "B")))
        assertNull(state.update("A", false))
        assertNull(state.update("B", true))
    }
}
