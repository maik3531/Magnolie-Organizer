package io.gitlab.maik3531.magnolietabletbeta

import io.gitlab.maik3531.magnolietabletbeta.NativeWindowOwnershipPolicy.Evidence
import org.junit.Assert.*
import org.junit.Test

class NativeWindowOwnershipPolicyTest {
    private val ready = NativeWindowOwnershipPolicy.Evidence(true, 7, 7, "app", "app", true)
    private fun result(value: NativeWindowOwnershipPolicy.Evidence) = NativeWindowOwnershipPolicy.assess(value)

    private val window = ready.copy(targetWindow = 4, activeWindow = 4, serviceReady = true)
    private val gap = window.copy(activeWindow = -1, activePackage = "", activeRootPresent = false)

    private class Probe(private val pauseElapsed: (Long) -> Long = { it }) {
        var elapsed = 0L
        var reads = 0
        var pauses = 0

        fun await(phase: String = "beforeReadiness", read: (Int) -> Evidence): Evidence =
            NativeWindowOwnershipPolicy.awaitInitial(phase, now = { 42_000L + elapsed }, pause = { ms ->
                assertTrue("pause outside remaining budget: $ms at $elapsed", ms in 1L..(1_000L - elapsed))
                pauses++
                assertTrue("unexpected pause", pauses <= reads && pauses <= 5)
                elapsed += pauseElapsed(ms)
            }, observe = {
                reads++
                assertTrue("more than six observations", reads <= 6)
                read(reads)
            })
    }

    @Test fun initialMissingRootCanResolveOnTheSameTarget() {
        val probe = Probe()
        val actual = probe.await { if (it == 1) gap else window }
        assertEquals(window, actual)
        assertTrue(result(actual).owned)
        assertEquals(2, probe.reads)
        assertEquals(1, probe.pauses)
    }

    @Test fun anAlreadyOwnedWindowNeedsNoWait() {
        val probe = Probe()
        assertEquals(window, probe.await { window })
        assertEquals(1, probe.reads)
        assertEquals(0, probe.pauses)
    }

    @Test fun gestureChecksNeverRetryAMissingRoot() {
        for (phase in listOf("beforeInjection", "afterInjection")) {
            val probe = Probe()
            assertEquals(phase, gap, probe.await(phase) { if (it == 1) gap else window })
            assertEquals(phase, 1, probe.reads)
            assertEquals(phase, 0, probe.pauses)
        }
    }

    @Test fun onlyTheExactMissingRootMayStartOrContinueWaiting() {
        val terminal = listOf(
            gap.copy(nativeReady = false), gap.copy(serviceReady = false), gap.copy(targetWindow = -1),
            gap.copy(activeReadFailed = true), gap.copy(targetReadFailed = true),
            gap.copy(activeRootPresent = true), gap.copy(activeWindow = 4), gap.copy(activeWindow = -2),
            gap.copy(activePackage = "app"), gap.copy(activePackage = "other.app"),
            window.copy(activeWindow = -1), window.copy(activePackage = ""),
            window.copy(activePackage = "other.app"), window.copy(activeWindow = 9),
            window.copy(nativeReady = false)
        )
        for (stop in terminal) for (position in 1..2) {
            val probe = Probe()
            val actual = probe.await {
                when {
                    it < position -> gap
                    it == position -> stop
                    else -> window
                }
            }
            val label = "observation $position: $stop"
            assertEquals(label, position, probe.reads)
            assertEquals(label, position - 1, probe.pauses)
            assertEquals(label, result(stop), result(actual))
            assertFalse(label, result(actual).owned)
        }
    }

    @Test fun matchingIdsCannotMaskAnInvalidReadAfterTheGap() {
        for (invalid in listOf(window.copy(activeReadFailed = true), window.copy(targetReadFailed = true),
                window.copy(activeRootPresent = false), window.copy(serviceReady = false))) {
            val probe = Probe()
            val actual = probe.await { when (it) { 1 -> gap; 2 -> invalid; else -> window } }
            assertFalse(invalid.toString(), result(actual).owned)
            assertEquals(2, probe.reads)
            assertEquals(1, probe.pauses)
        }
    }

    @Test fun targetChangeStopsEvenWhenTheNewWindowMatches() {
        val moved = window.copy(targetWindow = 9, activeWindow = 9)
        for (change in listOf(gap.copy(targetWindow = 9), moved)) {
            val probe = Probe()
            val actual = probe.await { when (it) { 1 -> gap; 2 -> change; else -> moved } }
            assertFalse(change.toString(), result(actual).owned)
            assertEquals(2, probe.reads)
            assertEquals(1, probe.pauses)
        }
    }

    @Test fun persistentGapIsBoundedEvenWithAStoppedClock() {
        val probe = Probe { 0L }
        assertFalse(result(probe.await { gap }).owned)
        assertTrue(probe.reads in 2..6)
        assertEquals(probe.reads - 1, probe.pauses)
    }

    @Test fun persistentGapNeverRequestsMoreThanOneSecond() {
        val probe = Probe()
        assertFalse(result(probe.await { gap }).owned)
        assertTrue(probe.elapsed in 1L..1_000L)
        assertEquals(probe.reads - 1, probe.pauses)
    }

    @Test fun initialObservationCanExhaustTheBudgetBeforeAnyPause() {
        val probe = Probe()
        val actual = probe.await {
            probe.elapsed += 1_001L
            if (it == 1) gap else window
        }
        assertFalse(result(actual).owned)
        assertEquals(1, probe.reads)
        assertEquals(0, probe.pauses)
    }

    @Test fun oversleepStopsBeforeReadingALaterSuccess() {
        val probe = Probe { 1_001L }
        val actual = probe.await { if (it == 1) gap else window }
        assertFalse(result(actual).owned)
        assertEquals(1, probe.reads)
        assertEquals(1, probe.pauses)
    }

    @Test fun bothObservationDurationsCountAgainstTheDeadline() {
        val probe = Probe { 1L }
        val actual = probe.await {
            probe.elapsed += 500L
            if (it == 1) gap else window
        }
        assertFalse(result(actual).owned)
        assertEquals(2, probe.reads)
        assertEquals(1, probe.pauses)
    }

    @Test fun focusedAppWithUnboundWindowsIsUnverifiedNotEnvironmentBlocked() {
        val actual = result(ready.copy(targetWindow = -1, activeWindow = -1, activePackage = "", activeRootPresent = false))
        assertEquals(NativeWindowOwnershipPolicy.Result.UNVERIFIED, actual)
        assertEquals("input-ownership-unverified", actual.classification)
        assertFalse(actual.owned)
    }

    @Test fun missingRootOrIncompleteBindingDoesNotNameAForeignCause() {
        for (value in listOf(ready.copy(targetWindow = -1), ready.copy(activeWindow = -1),
                ready.copy(activePackage = ""), ready.copy(activeWindow = -1, activeRootPresent = false))) {
            assertEquals(NativeWindowOwnershipPolicy.Result.UNVERIFIED, result(value))
        }
    }

    @Test fun rootAndTargetReadFailuresRemainFailuresWithoutInventingAnEnvironmentBlocker() {
        for (value in listOf(ready.copy(activeWindow = -1, activeReadFailed = true),
                ready.copy(targetWindow = -1, targetReadFailed = true))) {
            val actual = result(value)
            assertEquals(NativeWindowOwnershipPolicy.Result.READ_FAILED, actual)
            assertEquals("INPUT_OWNERSHIP_READ_FAILED", actual.failureCode)
            assertFalse(actual.owned)
        }
    }

    @Test fun positivelyObservedForeignPackageIsDistinguishedEvenWithoutTargetBinding() {
        val actual = result(ready.copy(targetWindow = -1, activePackage = "other.app"))
        assertEquals(NativeWindowOwnershipPolicy.Result.FOREIGN_PACKAGE, actual)
        assertEquals("environment-input-blocked", actual.classification)
        assertFalse(actual.owned)
    }

    @Test fun aDifferentKnownWindowIsNotAMissingObservation() {
        val actual = result(ready.copy(activeWindow = 9))
        assertEquals(NativeWindowOwnershipPolicy.Result.DIFFERENT_WINDOW, actual)
        assertFalse(actual.owned)
    }

    @Test fun foreignPackageWithoutAValidRootWindowRemainsUnverified() {
        for (value in listOf(ready.copy(activeWindow = -1, activePackage = "other.app"),
                ready.copy(activeRootPresent = false, activePackage = "other.app"))) {
            assertEquals(NativeWindowOwnershipPolicy.Result.UNVERIFIED, result(value))
        }
    }

    @Test fun observedOwnWindowWithoutNativeReadinessIsAnAppStateFailure() {
        val actual = result(ready.copy(nativeReady = false))
        assertEquals(NativeWindowOwnershipPolicy.Result.APP_NOT_READY, actual)
        assertEquals("app-window-not-ready", actual.classification)
        assertFalse(actual.owned)
    }

    @Test fun readFailureTakesPrecedenceOverPartialContradictoryMetadata() {
        assertEquals(NativeWindowOwnershipPolicy.Result.READ_FAILED,
            result(ready.copy(activePackage = "other.app", activeReadFailed = true)))
    }

    @Test fun theExistingOwnershipTruthTableIsUnchangedByEveryDiagnosticField() {
        // Preserve accepted IDs including zero. Metadata neither grants nor removes ownership.
        for (nativeReady in listOf(false, true)) for (target in listOf(-1, 0, 7))
        for (active in listOf(-1, 0, 7)) for (pkg in listOf("", "app", "other.app"))
        for (root in listOf(false, true)) for (rootFailure in listOf(false, true))
        for (targetFailure in listOf(false, true)) {
            val value = NativeWindowOwnershipPolicy.Evidence(nativeReady, target, active, pkg, "app", root, rootFailure, targetFailure)
            val accepted = nativeReady && pkg == "app" && (target == 0 && active == 0 || target == 7 && active == 7)
            assertEquals(value.toString(), accepted, result(value).owned)
        }
    }
}
