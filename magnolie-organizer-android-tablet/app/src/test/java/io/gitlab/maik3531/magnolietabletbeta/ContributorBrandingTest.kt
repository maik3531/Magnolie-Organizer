package io.gitlab.maik3531.magnolietabletbeta

import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

class ContributorBrandingTest {
    @Test
    fun onlyAConfiguredDigestAndExactKeyMatch() {
        val branding = ContributorBranding("BA7816BF8F01CFEA414140DE5DAE2223B00361A396177A9CB410FF61F20015AD")
        assertTrue(branding.enabled)
        assertTrue(branding.verifies("abc"))
        for (invalid in listOf(null, "", "abc ", "aBc", "a".repeat(1025))) {
            assertFalse(branding.verifies(invalid))
        }
        for (invalid in listOf("", "garbage", "G".repeat(64))) {
            val disabled = ContributorBranding(invalid)
            assertFalse(disabled.enabled)
            assertFalse(disabled.verifies("abc"))
        }
    }
}
