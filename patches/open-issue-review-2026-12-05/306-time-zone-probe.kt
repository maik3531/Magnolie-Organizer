package io.gitlab.maik3531.magnolienotes.daten
import java.time.Instant
import java.time.LocalDateTime
import java.util.Locale
private fun m(s: String) = Instant.parse(s).epochSecond / 60
fun main() {
    var passed=0
    fun test(name: String, body: () -> Boolean) {
        check(body()) { "FAIL $name" }; println("PASS $name"); passed++
    }
    val a = m("2026-10-25T00:30:00Z")
    val b = m("2026-10-25T01:30:00Z")
    val e = Zeiteintrag(startMinute=a, zone="Europe/Berlin", modifiedMs=a*60000).validate()
    val snapshot = e.copy()
    test("DST fold: repeated 02:30 remains same local clock") { e.displayTime(a,Locale.GERMANY,true)=="02:30" && e.displayTime(b,Locale.GERMANY,true)=="02:30" }
    test("DST fold: elapsed 60 real minutes") { e.grossMinutes(b)==60L && e.totalMinutes(b)==60L }
    test("DST fold: manual pause crosses repeated hour") { val p=e.pause(a+10,(a+10)*60000); p.pausedMinutes(b)==50L && p.totalMinutes(b)==10L }
    test("DST fold: pause then resume and finish") { val f=e.pause(a+10,(a+10)*60000).resume(b,b*60000).finish(b+15,(b+15)*60000); f.pauseMinutes==50L && f.totalMinutes(b+200)==25L && f.id==e.id }
    val spring=m("2026-03-29T00:30:00Z")
    val se=Zeiteintrag(startMinute=spring,zone="Europe/Berlin",modifiedMs=spring*60000).validate()
    test("DST gap: 01:30 to 03:30 is 60 minutes") { se.displayTime(spring,Locale.GERMANY,true)=="01:30" && se.displayTime(spring+60,Locale.GERMANY,true)=="03:30" && se.grossMinutes(spring+60)==60L }
    val utc=m("2026-12-06T18:30:00Z")
    val k=Zeiteintrag(startMinute=utc,zone="Asia/Kathmandu",modifiedMs=utc*60000).validate()
    test("45-minute offset and local date rollover") { k.localStart()==LocalDateTime.parse("2026-12-07T00:15:00") }
    test("12h format US") { k.displayTime(utc,Locale.US,false)=="12:15 AM" && k.displayTime(utc+12*60,Locale.US,false)=="12:15 PM" }
    test("24h format DE") { k.displayTime(utc,Locale.GERMANY,true)=="00:15" && k.displayTime(utc+12*60,Locale.GERMANY,true)=="12:15" }
    test("duration beyond 24h retains hours, no seconds") { Zeiteintrag.duration(1501,Locale.ROOT)=="25:01" }
    test("clock rollback does not render negative duration") { e.grossMinutes(a-1)==0L && e.totalMinutes(a-1)==0L }
    test("clock rollback rejects invalid pause without mutation") { runCatching { e.pause(a-1,(a-1)*60000) }.isFailure && e==snapshot }
    test("1440 minute projections leave original unchanged") { (0L..1439L).all { e.totalMinutes(a+it)==it } && e==snapshot }
    test("correction keeps original id and rejects negative interval") { val f=e.corrected(a,b,15,"Meeting","",b*60000); f.id==e.id && f.totalMinutes()==45L && runCatching { e.corrected(b,a,0,"Meeting","",b*60000) }.isFailure }
    println("$passed/13 passed")
}
