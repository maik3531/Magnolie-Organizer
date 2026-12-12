package io.gitlab.maik3531.magnolietabletbeta

fun main() {
    val header = "ACTIVITY MANAGER CONTENT PROVIDERS (dumpsys activity providers)\n Published user 0 content providers (by class):\n"
    val record = " * ContentProviderRecord{ab12 u0 com.google.android.gms/.fonts.provider.FontsProvider}\n"
    val host = " proc=ProcessRecord{abc 123:com.google.android.gms.persistent/u0a10}\n"
    val target = "io.gitlab.maik3531.magnolieorganizer.tablet.beta"
    val link = "  -> 456:$target/u0a20 s2/3 u1/4 +20ms\n"
    val other = " * ContentProviderRecord{cd12 u0 other/.Provider}\n proc=null\n"
    val end = "MAGNOLIE_DUMP_EXIT=0\n"
    var count = 0
    fun test(label: String, body: () -> Boolean) {
        check(body()) { label }; count++; println("PASS $label")
    }
    fun parse(text: String, pid: Int = 456) = FontProviderObservation.parse(text, pid)
    test("exact target provider and process") {
        val s = parse(header + record + host + link + end)
        s.status == "observed" && s.providerPid == 123 && s.links == listOf(FontProviderObservation.Link(2, 1, false, false))
    }
    test("full component form") { parse(header + record.replace("/.fonts", "/com.google.android.gms.fonts") + host + link + end).status == "observed" }
    test("no live client row is not a proof of absence") { parse(header + record + host + end).status == "not_observed" }
    test("provider not listed is distinct") { parse(header + other + link + end).status == "provider_not_listed" }
    test("no provider list unavailable") { parse(header.substringBefore(" Published") + "\n" + end).status == "unavailable" }
    test("wrong pid") { parse(header + record + host + link + end, 457).status == "not_observed" }
    test("wrong package suffix") { parse(header + record + host + link.replace(target, "$target.test") + end).status == "not_observed" }
    test("adjacent provider cannot supply links") { parse(header + record + host + other + link + end).status == "not_observed" }
    test("authority mapping cannot supply links") { parse(header + record + host + " User 0 authority to provider mappings:\n" + link + end).status == "not_observed" }
    test("unknown section cannot supply target links") { parse(header + record + host + " Unknown section:\n" + link + end).status == "unavailable" }
    test("waiting and dead retained without live-connection claim") {
        val s = parse(header + record + " proc=null\n" + link.replace("+20ms", "WAITING DEAD +20ms") + end)
        s.status == "observed" && s.providerPid == null && s.links.single().waiting && s.links.single().dead
    }
    test("missing end marker") { parse(header + record + host + link).status == "unavailable" }
    test("nonzero exit") { parse(header + record + host + link + end.replace("=0", "=1")).status == "unavailable" }
    test("permission failure") { parse(header + "Permission Denial\n" + record + host + link + end).status == "unavailable" }
    test("dump timeout") { parse(header + record + host + "DUMP TIMEOUT\n" + end).status == "unavailable" }
    test("truncated provider record") { parse(header + record + link + end).status == "unavailable" }
    test("unknown connection format") { parse(header + record + host + " -> unknown\n" + end).status == "unavailable" }
    test("duplicate provider") { parse(header + record + host + record + host + end).status == "unavailable" }
    test("wrong provider marker") { parse(header + record + host + link + " *** WRONG PROVIDER: foo\n" + end).status == "unavailable" }
    test("overflow reference count") { parse(header + record + host + link.replace("s2/3", "s99999999999999/3") + end).status == "unavailable" }
    test("too many target rows") { parse(header + record + host + link.repeat(9) + end).status == "unavailable" }
    test("output cap") { parse(header + record + host + "x".repeat(FontProviderObservation.LIMIT) + end).status == "unavailable" }
    test("invalid target pid") { parse(header + record + host + link + end, 0).status == "unavailable" }
    test("unrelated output is not retained") { !parse(header + record + host + " secret=test-content\n" + link + end).toString().contains("test-content") }
    println("$count diagnostic parser cases passed")
}
