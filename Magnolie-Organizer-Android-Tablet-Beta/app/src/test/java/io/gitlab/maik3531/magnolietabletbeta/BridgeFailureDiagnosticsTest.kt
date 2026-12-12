package io.gitlab.maik3531.magnolietabletbeta

import org.junit.Assert.*
import org.junit.Test

class BridgeFailureDiagnosticsTest {
    private fun record(d: BridgeFailureDiagnostics, enabled: Boolean = true,
                       phase: BridgeFailureDiagnostics.Phase = BridgeFailureDiagnostics.Phase.DISPATCH,
                       command: String? = "bereit", error: Exception = IllegalStateException("private")) =
        d.record(enabled,phase,command,error,2,false,true)

    @Test fun nonDebugBuildNeverRecordsOrConsumesBudget() {
        val d = BridgeFailureDiagnostics()
        repeat(40) { assertNull(record(d,enabled=false)) }
        assertTrue(record(d)!!.endsWith("sequence=1"))
    }
    @Test fun knownCommandAndStateAreTechnicalOnly() {
        assertEquals("phase=DISPATCH command=bereit kind=illegal_state generation=2 ready=false restoreFenced=true sequence=1",
            record(BridgeFailureDiagnostics()))
    }
    @Test fun untrustedCommandsAndExceptionMessagesAreNeverCopied() {
        for (command in listOf("user@example.test", "bereit\nsecret", "x".repeat(4096), "", "other token")) {
            val line = record(BridgeFailureDiagnostics(),command=command,error=Exception("private payload\nsecret"))!!
            assertEquals("phase=DISPATCH command=other kind=other generation=2 ready=false restoreFenced=true sequence=1",line)
        }
    }
    @Test fun parseAndWorkerFailureRemainDistinct() {
        val d = BridgeFailureDiagnostics()
        assertTrue(record(d,phase=BridgeFailureDiagnostics.Phase.PARSE,command=null,error=IllegalArgumentException())!!.startsWith("phase=PARSE command=unparsed kind=illegal_argument"))
        assertTrue(record(d,phase=BridgeFailureDiagnostics.Phase.WORK,command="erinnerung_einrichten",error=java.io.IOException())!!.startsWith("phase=WORK command=erinnerung_einrichten kind=io"))
        assertTrue(record(d,phase=BridgeFailureDiagnostics.Phase.WORK,command="notification_permission_result",error=SecurityException())!!.startsWith("phase=WORK command=notification_permission_result kind=security"))
    }
    @Test fun budgetIsBoundedPerInstance() {
        val d = BridgeFailureDiagnostics()
        repeat(32) { assertTrue(record(d)!!.endsWith("sequence=${it+1}")) }
        repeat(40) { assertNull(record(d)) }
        assertTrue(record(BridgeFailureDiagnostics())!!.endsWith("sequence=1"))
    }
}
