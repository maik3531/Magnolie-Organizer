package io.gitlab.maik3531.magnolietabletbeta

/** Test-runner diagnosis only. Missing accessibility evidence is not a proven foreign blocker. Refs #463. */
internal object NativeWindowOwnershipPolicy {
    data class Evidence(val nativeReady: Boolean, val targetWindow: Int, val activeWindow: Int,
                        val activePackage: String, val expectedPackage: String,
                        val activeRootPresent: Boolean, val activeReadFailed: Boolean = false,
                        val targetReadFailed: Boolean = false, val serviceReady: Boolean = false)

    private fun Evidence.missingRoot() = nativeReady && targetWindow >= 0 && serviceReady &&
        !activeReadFailed && !targetReadFailed && !activeRootPresent &&
        activeWindow == -1 && activePackage.isEmpty()

    fun awaitInitial(phase: String, now: () -> Long, pause: (Long) -> Unit, observe: () -> Evidence): Evidence {
        if (phase != "beforeReadiness") return observe()
        val start = now()
        val first = observe()
        if (!first.missingRoot()) return first
        repeat(5) {
            val elapsed = now() - start
            if (elapsed !in 0L until 1000L) return first
            pause(minOf(180L, 1000L - elapsed))
            if (now() - start !in 0L until 1000L) return first
            val next = observe()
            val inTime = now() - start in 0L..1000L
            val stable = next.targetWindow == first.targetWindow && next.expectedPackage == first.expectedPackage
            if (inTime && stable && next.missingRoot()) return@repeat
            // Preserve terminal failures. A rejected positive cannot itself serve as proof.
            if (!assess(next).owned) return next
            return if (inTime && stable && next.serviceReady && next.activeRootPresent &&
                !next.activeReadFailed && !next.targetReadFailed) next else first
        }
        return first
    }

    enum class Result(val classification: String?, val failureCode: String?) {
        OWNED(null, null),
        READ_FAILED("input-ownership-read-failed", "INPUT_OWNERSHIP_READ_FAILED"),
        UNVERIFIED("input-ownership-unverified", "INPUT_OWNERSHIP_UNVERIFIED"),
        FOREIGN_PACKAGE("environment-input-blocked", "ENVIRONMENT_INPUT_BLOCKED"),
        DIFFERENT_WINDOW("environment-input-blocked", "ENVIRONMENT_INPUT_BLOCKED"),
        APP_NOT_READY("app-window-not-ready", "APP_WINDOW_NOT_READY");

        val owned: Boolean get() = this == OWNED
    }

    fun assess(evidence: Evidence): Result = with(evidence) {
        // Exactly the existing ownership predicate; diagnostic metadata cannot relax it.
        val owned = nativeReady && targetWindow >= 0 && activeWindow == targetWindow && activePackage == expectedPackage
        if (owned) return@with Result.OWNED
        if (activeReadFailed || targetReadFailed) return@with Result.READ_FAILED
        if (activeRootPresent && activeWindow >= 0) {
            if (activePackage.isNotEmpty() && activePackage != expectedPackage) return@with Result.FOREIGN_PACKAGE
            if (targetWindow >= 0 && activeWindow != targetWindow) return@with Result.DIFFERENT_WINDOW
        }
        if (!activeRootPresent || targetWindow < 0 || activeWindow < 0 || activePackage.isEmpty()) return@with Result.UNVERIFIED
        Result.APP_NOT_READY
    }
}
