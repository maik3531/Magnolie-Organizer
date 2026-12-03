import io.gitlab.maik3531.magnolienotes.daten.*
import java.time.LocalDate
import java.io.File

fun main(args: Array<String>) {
    val date = LocalDate.parse("2026-06-15")
    var passed = 0
    fun checkCase(label: String, actual: List<String>, expected: List<String>) {
        check(actual == expected) { "$label: $actual != $expected" }
        println("PASS $label: $actual")
        passed++
    }
    fun split(s: String) = if (s.isEmpty()) emptyList() else s.split("|")
    for (line in File(args[0]).readLines()) {
        val v = line.split("\t")
        require(v.size == 8)
        val rows = split(v[5]).map { name ->
            if (name == "World Cup bank holiday") ZeitFeiertag(date.toString(), name, "GB", false, setOf("GB-SCT", "GB-SCT-EDINBURGH"))
            else ZeitFeiertag(date.toString(), name, "GB", true)
        }
        val cal = ZeitKalender(v[2].toBooleanStrict(), v[3], split(v[4]).toSet(), rows).validate()
        checkCase("${v[0]}/${v[1]}", cal.names(date), split(v[6]))
        checkCase("${v[0]}/${v[1]}/other-day", cal.names(date.plusDays(1)), emptyList())
    }
    val regional = ZeitFeiertag(date.toString(), "legacy", "GB", false, setOf("GB-SCT"))
    val legacy = ZeitKalender(true, "GB", emptySet(), listOf(regional)).validate()
    checkCase("legacy empty region", legacy.names(date), listOf("legacy"))
    checkCase("legacy incompatible region", legacy.copy(regions=setOf("GB-ENG")).names(date), emptyList())
    checkCase("legacy normalized region", legacy.copy(regions=setOf("sct")).names(date), listOf("legacy"))
    checkCase("legacy off", legacy.copy(enabled=false).names(date), emptyList())
    println("TOTAL $passed")
}
