package io.gitlab.maik3531.magnolietabletbeta

import org.junit.Assert.assertEquals
import org.junit.Test

class ReminderAccessTest {
    @Test fun missingRuntimePermissionOnlyOffersARequestFromAndroid13() {
        for (api in listOf(26, 30, 32, 33, 34, 35, 37)) {
            assertEquals(if (api < 33) ReminderAccess.APP_SETTINGS else ReminderAccess.ASK,
                ReminderAccess.decide(api, false, false, false, false, false))
        }
    }

    @Test fun denialDoesNotLoopOrHideAnAvailableRetry() {
        assertEquals(ReminderAccess.APP_SETTINGS, ReminderAccess.decide(35, false, false, false, true, false))
        assertEquals(ReminderAccess.ASK, ReminderAccess.decide(35, false, false, false, true, true))
        assertEquals(ReminderAccess.READY, ReminderAccess.decide(35, true, true, false, true, false))
    }

    @Test fun blockedChannelAndBlockedAppAreSeparate() {
        for (api in listOf(26, 32, 33, 35)) {
            assertEquals(ReminderAccess.READY, ReminderAccess.decide(api, true, true, false, false, false))
            assertEquals(ReminderAccess.APP_SETTINGS, ReminderAccess.decide(api, true, false, true, false, false))
            assertEquals(ReminderAccess.CHANNEL_SETTINGS, ReminderAccess.decide(api, true, true, true, false, false))
        }
    }

    @Test fun noActionWhenDisabledStaleOrTheShownActionChanged() {
        for (seen in ReminderAccess.entries) for (actual in ReminderAccess.entries)
            for (enabled in listOf(false, true)) for (current in listOf(false, true)) {
                val allowed = when {
                    !enabled || !current || seen != actual -> false
                    else -> seen != ReminderAccess.READY
                }
                assertEquals(allowed, actual.confirmedBy(seen, enabled, current))
            }
    }
}
