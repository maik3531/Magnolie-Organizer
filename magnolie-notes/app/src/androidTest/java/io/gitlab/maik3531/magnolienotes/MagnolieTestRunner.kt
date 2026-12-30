package io.gitlab.maik3531.magnolienotes

import android.app.Activity
import android.app.Instrumentation
import android.content.Context
import android.os.Bundle
import io.gitlab.maik3531.magnolienotes.daten.AndroidKeyStoreDatenTest
import org.junit.runner.Description
import org.junit.runner.JUnitCore
import org.junit.runner.notification.Failure
import org.junit.runner.notification.RunListener

/** Minimaler lokaler Runner, damit die Keystore-Instrumentation keine Netzabhaengigkeit einfuehrt. */
class MagnolieTestRunner : Instrumentation() {
    private var connected: ConnectedOutput? = null

    override fun onCreate(arguments: Bundle?) {
        super.onCreate(arguments)
        if (arguments != null && arguments.containsKey("magnolieConnectedId")) {
            connected = try {
                ConnectedOutput.prepare(targetContext, arguments)
            } catch (_: Exception) {
                finish(Activity.RESULT_CANCELED, Bundle().apply {
                    putString("stream", "")
                    putInt("numtests", 0)
                    putInt("failures", 1)
                    putInt("declaredtests", 0)
                })
                return
            }
        }
        testContext = targetContext
        expectUpgradeSentinel = connected == null && arguments?.getString("expect_upgrade_sentinel") == "true"
        printerProbe = connected == null && arguments?.getString("printer_probe") == "true"
        start()
    }

    override fun onStart() {
        instrumentation = this
        val classes = if (printerProbe) arrayOf(DruckerSucheInstrumentationTest::class.java) else arrayOf(
            StartupRecoveryInstrumentationTest::class.java,
            UpgradeMigrationInstrumentationTest::class.java,
            AndroidKeyStoreDatenTest::class.java
        )
        val tests = classes.flatMap { type ->
            type.methods.filter { it.isAnnotationPresent(org.junit.Test::class.java) }
                .map { type.name to it.name }
        }
        val expected = tests.size
        val listener = Einzelstatus(tests.toSet())
        val junit = JUnitCore()
        junit.addListener(listener)
        val ergebnis = junit.run(*classes)
        val complete = ergebnis.wasSuccessful() && ergebnis.runCount == expected && expected > 0 &&
            ergebnis.ignoreCount == 0 && ergebnis.assumptionFailureCount == 0 && listener.vollstaendig(expected)
        val fehlertext = StringBuilder()
        val output = connected
        if (output == null) {
            ergebnis.failures.forEach {
                if (fehlertext.isNotEmpty()) fehlertext.append('\n')
                fehlertext.append(it.toString())
            }
        }
        val meldung = Bundle().apply {
            putString("stream", fehlertext.toString())
            putInt("numtests", ergebnis.runCount)
            putInt("failures", if (complete) 0 else maxOf(1, ergebnis.failureCount))
            putInt("declaredtests", expected)
            output?.let { putString("magnolieConnectedId", it.id) }
        }
        val planned = if (complete) Activity.RESULT_OK else Activity.RESULT_CANCELED
        if (complete && output != null && !output.publish(planned, meldung)) {
            meldung.putInt("failures", 1)
            finish(Activity.RESULT_CANCELED, meldung)
            return
        }
        finish(planned, meldung)
    }

    // JUnitCore fuehrt die lokalen Klassen seriell aus. Nur deklarierte Namen
    // ausgeben, niemals displayName, Fehlermeldungen oder Parameterwerte.
    private inner class Einzelstatus(private val tests: Set<Pair<String, String>>) : RunListener() {
        private val gesehen = mutableSetOf<Pair<String, String>>()
        private var aktiv: Description? = null
        private var code = 0
        private var unvollstaendig = false
        private var beendet = 0

        fun vollstaendig(expected: Int) =
            !unvollstaendig && aktiv == null && beendet == expected && gesehen == tests

        private fun melden(test: Description, status: Int) {
            val output = connected
            val data = Bundle().apply {
                putString("class", test.className)
                putString("test", test.methodName)
                putInt("numtests", tests.size)
                putInt("current", gesehen.size)
                output?.let { putString("magnolieConnectedId", it.id) }
            }
            if (output == null) sendStatus(status, data)
            else output.send(status, data) { value, bundle -> sendStatus(value, bundle) }
        }

        private fun aufnehmen(test: Description): Boolean {
            val name = test.className to test.methodName
            if (aktiv != null || name !in tests || !gesehen.add(name)) {
                unvollstaendig = true
                code = -2
                return false
            }
            return true
        }

        override fun testStarted(description: Description) {
            if (!aufnehmen(description)) return
            aktiv = description
            code = -2
            melden(description, 1)
            code = 0
        }

        override fun testFailure(failure: Failure) {
            unvollstaendig = true
            code = -2
        }

        override fun testAssumptionFailure(failure: Failure) {
            unvollstaendig = true
            if (code == 0) code = -4
        }

        override fun testIgnored(description: Description) {
            unvollstaendig = true
            // Der Parser braucht auch fuer Ignore einen offenen Status.
            // Der JUnit-runCount bleibt unveraendert.
            if (aufnehmen(description)) {
                melden(description, 1)
                melden(description, -3)
            }
        }

        override fun testFinished(description: Description) {
            if (aktiv != description) {
                unvollstaendig = true
                code = -2
                return
            }
            melden(description, code)
            aktiv = null
            beendet++
        }
    }

    companion object {
        private var printerProbe = false
        var expectUpgradeSentinel: Boolean = false
            private set
        lateinit var testContext: Context
            private set
        lateinit var instrumentation: Instrumentation
            private set
    }
}
