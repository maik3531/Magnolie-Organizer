#!/usr/bin/env python3
"""Multi-run isolation probe of exact TelefonWerk methods; JVM doubles, not Android."""
import hashlib, pathlib, subprocess, sys, tempfile
source = pathlib.Path(sys.argv[1]).read_text()
a = source.index('    @Synchronized internal fun stopPersonalActor(')
b = source.index('    @Synchronized private fun reapPersonalActors()', a)
methods = source[a:b]
print('method excerpt SHA256:', hashlib.sha256(methods.encode()).hexdigest(), flush=True)
pre = r'''
object Ablage { val SCHREIBSPERRE = Any() }
class PersonalActorHandle(val runId:String, val peerId:String)
class Channel
class Completion(val completed:Boolean)
class Saved(val handle:PersonalActorHandle, val publicKey:String, val channel:Channel, val generation:Long)
class Intent(val actorRun:Boolean, val deviceId:String, val correlatedRunId:String)
class Origin { var cleared=false; fun clear(){ cleared=true } }
class Journal {
    val invalid=mutableSetOf<String>(); val faults=mutableSetOf<String>()
    val stops=mutableListOf<String>()
    fun withActive(handle:PersonalActorHandle, action:()->Unit) { check(handle.runId !in invalid); action() }
    fun retire(handle:PersonalActorHandle, action:()->Unit) {
        check(handle.runId !in faults); action(); stops.add(handle.runId)
    }
}
class Harness {
    val personalActorJournal=Journal()
    val personalActorWork=linkedSetOf<String>()
    val personalActorHandles=linkedMapOf<String,PersonalActorHandle>()
    val personalActorReportReceipts=linkedMapOf<String,String>()
    val personalActorCompletions=linkedMapOf<String,Completion>()
    val personalActorTransports=linkedMapOf<String,Channel>()
    val personalActorBooks=linkedMapOf<String,String>()
    val personalActorTargetOrigins=linkedMapOf<String,Origin>()
    val personalActorHistoricalHandoffs=linkedMapOf<String,Saved>()
    val durableBooks=linkedMapOf<String,String>()
    val purges=mutableListOf<Pair<String,String>>()
    val origins=linkedMapOf<String,Origin>()
    var pendingScopedSync:Intent?=null
    val old=Channel(); val fresh=Channel(); var activeChannel:Channel?=fresh
    val denied=mutableSetOf<String>()
    fun currentActorCompletionAuthority(peer:String,key:String,channel:Channel,generation:Long):String? =
        if(channel===activeChannel && peer !in denied) "valid" else null
    fun stopActorRunAndPrivateStaging(peer:String,run:String) { purges.add(peer to run) }
    fun add(run:String, peer:String, channel:Channel, complete:Boolean=false, historical:Boolean=false, active:Boolean=false) {
        val h=PersonalActorHandle(run,peer); personalActorHandles[run]=h
        personalActorTransports[run]=channel; personalActorReportReceipts[run]="receipt-$run"
        personalActorBooks[run]="book-$run"; durableBooks[run]="book-$run"
        val origin=Origin(); origins[run]=origin; personalActorTargetOrigins[run]=origin
        if(active) personalActorWork.add(run) else personalActorCompletions[run]=Completion(complete)
        if(historical) personalActorHistoricalHandoffs[run]=Saved(h,"key",channel,1)
    }
    fun tick()=retireInvalidPersonalActors()
    fun stopped(run:String,peer:String) {
        check(personalActorJournal.stops.count{it==run}==1)
        check(purges.count{it==peer to run}==1)
        check(run !in personalActorWork && run !in personalActorCompletions && run !in personalActorTransports)
        check(run !in personalActorBooks && run !in personalActorReportReceipts && run !in personalActorTargetOrigins && run !in personalActorHistoricalHandoffs)
        check(origins.getValue(run).cleared && durableBooks[run]=="book-$run")
    }
    fun kept(run:String) {
        check(run !in personalActorJournal.stops && purges.none{it.second==run})
        check(run in personalActorTransports && run in personalActorReportReceipts && run in personalActorBooks && run in personalActorTargetOrigins)
        check(!origins.getValue(run).cleared && durableBooks[run]=="book-$run")
    }
'''
post = r'''
}
fun main() {
    var failed=0
    fun test(name:String, block:()->Unit){try{block();println("PASS $name")}catch(e:Throwable){failed++;println("FAIL $name: $e")}}
    test("lost completion does not retire current or completed siblings") {
        val h=Harness(); h.add("lost","p1",h.old); h.add("current","p1",h.fresh); h.add("finished","p1",h.old,complete=true)
        h.pendingScopedSync=Intent(true,"p1","current"); h.tick(); h.stopped("lost","p1"); h.kept("current"); h.kept("finished")
        check(h.pendingScopedSync?.correlatedRunId=="current"); h.tick(); h.stopped("lost","p1")
    }
    test("first failing completion does not prevent second retirement") {
        val h=Harness(); h.add("fault","p1",h.old); h.add("other","p2",h.old); h.add("current","p2",h.fresh)
        h.personalActorJournal.faults.add("fault"); h.tick(); h.kept("fault"); h.stopped("other","p2"); h.kept("current")
        h.personalActorJournal.faults.clear(); h.tick(); h.stopped("fault","p1"); h.stopped("other","p2"); h.kept("current")
    }
    test("mixed active ordinary historical and completed owners") {
        val h=Harness(); h.add("activeLost","p1",h.old,active=true); h.personalActorJournal.invalid.add("activeLost")
        h.add("ordinary","p1",h.old); h.add("historicLost","p2",h.fresh,historical=true); h.denied.add("p2")
        h.add("historicCurrent","p3",h.fresh,historical=true); h.add("historicFinished","p2",h.old,complete=true,historical=true)
        h.tick(); h.stopped("activeLost","p1"); h.stopped("ordinary","p1"); h.stopped("historicLost","p2")
        h.kept("historicCurrent"); h.kept("historicFinished")
    }
    test("matching pending intent removed; unrelated durable book and receipt retained") {
        val h=Harness(); h.add("lost","p1",h.old); h.add("other","p2",h.fresh)
        h.pendingScopedSync=Intent(true,"p1","lost"); h.tick(); check(h.pendingScopedSync==null)
        h.stopped("lost","p1"); h.kept("other"); check(h.personalActorReportReceipts["other"]=="receipt-other")
    }
    test("different peer pending intent not cleared even with same run ID") {
        val h=Harness(); h.add("lost","p1",h.old); h.pendingScopedSync=Intent(true,"p2","lost")
        h.tick(); h.stopped("lost","p1"); check(h.pendingScopedSync?.deviceId=="p2")
    }
    test("nonactor pending intent remains unchanged") {
        val h=Harness(); h.add("lost","p1",h.old); h.pendingScopedSync=Intent(false,"p1","lost")
        h.tick(); h.stopped("lost","p1"); check(h.pendingScopedSync?.actorRun==false)
    }
    println("FAILURES=$failed"); if(failed!=0) kotlin.system.exitProcess(1)
}
'''
with tempfile.TemporaryDirectory() as td:
    kt=pathlib.Path(td)/'Probe.kt'; jar=pathlib.Path(td)/'probe.jar'
    kt.write_text(pre+methods+post)
    subprocess.run(['kotlinc',str(kt),'-nowarn','-include-runtime','-d',str(jar)],check=True)
    subprocess.run(['java','-jar',str(jar)],check=True)
