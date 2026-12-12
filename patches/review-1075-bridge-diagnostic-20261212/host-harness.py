# Converts the exact checked-in JUnit method bodies to standalone Kotlin check assertions.
# Run with: python3 host-harness.py <path-to-BridgeFailureDiagnosticsTest.kt> > HostHarness.kt
import re,sys
from pathlib import Path
s=Path(sys.argv[1]).read_text().replace('import org.junit.Assert.*\nimport org.junit.Test\n','private fun assertNull(value: Any?) { check(value == null) }\nprivate fun assertTrue(value: Boolean) { check(value) }\nprivate fun assertEquals(expected: Any?, actual: Any?) { check(expected == actual) { "Expected $expected, got $actual" } }\n').replace('@Test fun ', 'fun ')
methods=re.findall(r'^    fun (\w+)\(',s,re.M)
assert len(methods)==5
s+='\nfun main() {\n    val tests=BridgeFailureDiagnosticsTest()\n'+''.join(f'    tests.{m}(); println("PASS {m}")\n' for m in methods)+f'    println("{len(methods)}/{len(methods)} host test methods passed")\n}}\n'
sys.stdout.write(s)
