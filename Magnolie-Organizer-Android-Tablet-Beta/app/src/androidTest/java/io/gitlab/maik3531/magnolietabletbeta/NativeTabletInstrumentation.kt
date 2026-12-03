package io.gitlab.maik3531.magnolietabletbeta

import android.app.Activity
import android.app.Instrumentation
import android.app.NotificationManager
import android.content.Intent
import android.graphics.Bitmap
import android.graphics.Rect
import android.os.Bundle
import android.os.SystemClock
import android.provider.DocumentsContract
import android.view.KeyEvent
import android.view.accessibility.AccessibilityNodeInfo
import android.webkit.WebView
import org.json.JSONArray
import org.json.JSONObject
import org.json.JSONTokener
import java.io.File
import java.security.KeyStore
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicReference
import javax.crypto.SecretKey

/** No test entry points are added to the production/debug application's manifest. */
class NativeTabletInstrumentation : Instrumentation() {
    private lateinit var options: Bundle
    private lateinit var activity: MainActivity
    private lateinit var web: WebView
    private val checks=JSONArray()
    private var startupState:JSONObject?=null
    private var startupTiming:JSONObject?=null
    @Volatile private var observedMainResumed=false
    @Volatile private var observedMainDestroyed=false
    private var lastTouchTiming=JSONObject()
    private var lastIssuedTouch=emptyList<AsyncTouchPair.Delivery>()
    private var previousNativeDownTime=-1L
    private var nativeDomOffset:Double?=null
    private val nativeMotion=java.util.ArrayDeque<DoubleArray>()
    private val injector get()=options.getString("injector") ?: "async"
    private val navigationProof=JSONArray()
    private var webEvaluations=0
    private var webEvaluationMs=0L
    private var inputPort:android.webkit.WebMessagePort?=null
    private val inputToken=java.util.UUID.randomUUID().toString()
    @Volatile private var inputDocument=""
    @Volatile private var ackLatch=CountDownLatch(1)
    @Volatile private var incomingAck:JSONObject?=null
    @Volatile private var incomingPreparation:JSONObject?=null
    @Volatile private var preparationReplyAt=0L
    @Volatile private var preparationReplyUptime=0L
    private var preparationLatch=CountDownLatch(1)
    private var inputSource=""
    @Volatile private var expectedStep=0
    private var touchNumber=0
    private val provider="io.gitlab.maik3531.magnolieorganizer.tablet.beta.test.documents"
    private val out get()=File(targetContext.getExternalFilesDir(null),"native-evidence/"+(options.getString("case") ?: "legacy")).apply {mkdirs()}
    override fun onCreate(arguments: Bundle?) {super.onCreate(arguments); options=arguments ?: Bundle(); start()}
    override fun onStart() {
        val stage=options.getString("stage") ?: "basics"
        android.util.Log.i("TabletNativeTest","START $stage")
        val processLine="NATIVE_STAGE_PROCESS stage=$stage pid=${android.os.Process.myPid()} timestampMs=${System.currentTimeMillis()}"
        sendStatus(1,Bundle().apply {putString("stream",processLine+"\n")})
        var error: Throwable?=null
        try {
            check(injector in listOf("shell","async")) {"Unknown injector"}
            check(DisposableEmulatorPolicy.accepts(android.os.Build.FINGERPRINT, android.os.Build.MODEL, android.os.Build.BRAND)) {"Disposable emulator required"}
            when(stage) {
                "services" -> {
                    pass("native Android DAV parser and secure account transactions", NativeDavAccountSmoke.run(targetContext))
                    pass("native Android calendar codecs and system time zones", NativeCalendarSmoke.run(context,targetContext))
                }
                "system-records" -> pass("native Android system-provider smoke",
                    NativeSystemProviderSmoke.run(this, File(out,"system-records-receipt.json"), ::pass))
                "permissions" -> systemPermissions(revoked = false)
                "permissions-active-revoke" -> revokeDuringContactRead()
                "permissions-revoked" -> systemPermissions(revoked = true)
                "domains" -> domains()
                "note-layout-probe" -> noteLayoutProbe()
                "note-layout-reopen" -> noteLayoutReopen()
                "basics" -> basics()
                "restart" -> {launch(); assertPersisted()}
                "layout" -> {launch(); checkLayout(); navigation()}
                "time" -> customTimeKeyboard()
                "navigation" -> {launch(); navigation()}
                "saf" -> saf()
                "calendar-files" -> calendarFiles()
                "calendar-watermarks" -> calendarWatermarks()
                "calendar-occurrence-save" -> calendarOccurrence(reopen = false)
                "calendar-occurrence-reopen" -> calendarOccurrence(reopen = true)
                "timezone-interop" -> timezoneInterop()
                "fault" -> fault()
                "print" -> printPdf()
                "print-contacts" -> printAreaPdf("adressen", "contacts", "Tablet, Synthetic", "NativeScenario.contact()")
                "print-tasks" -> printAreaPdf("aufgaben", "tasks", "Synthetic PDF task",
                    "NativeScenario.task('Synthetic PDF task', OrganizerTest.isoHeute(), '11:00')")
                "print-calendar" -> printAreaPdf("kalender", "calendar", "Synthetic native calendar",
                    "NativeScenario.calendar(OrganizerTest.isoHeute())")
                "print-anniversaries" -> printAreaPdf("jahrestage", "anniversaries",
                    "Synthetic native anniversary", "NativeScenario.anniversary()")
                "print-planner-month" -> printAreaPdf("planer", "planner-month", "Planner fixture",
                    "NativeScenario.calendar(OrganizerTest.isoHeute(), 'Planner fixture')",
                    selection = "NativeScenario.set('#planer-druck-art', 'month'); " +
                        "NativeScenario.set('#planer-druck-monat', String(Number(OrganizerTest.isoHeute().slice(5,7)) - 1))")
                "notifications" -> notifications(false)
                "absolute-notifications" -> absoluteNotifications()
                "seed-reboot" -> notifications(true)
                "verify-reboot" -> verifyReboot()
                else -> error("Unknown stage")
            }
            if (stage !in listOf("services", "system-records", "absolute-notifications", "note-layout-probe", "note-layout-reopen")) capture(stage)
        } catch(t: Throwable) {
            error=t
            android.util.Log.e("TabletNativeTest","FAIL $stage",t)
            try {dump("failure-"+stage); if(::activity.isInitialized) capture("failure-"+stage)} catch(_:Throwable) {}
        }
        val proof=JSONObject().put("stage",stage).put("checks",checks).put("passed",error==null)
            .put("injector",injector).put("case",options.getString("case"))
            .put("sdk",android.os.Build.VERSION.SDK_INT).put("model",android.os.Build.MODEL)
            .put("brand",android.os.Build.BRAND).put("applicationId",targetContext.packageName)
            .put("applicationLabel",targetContext.applicationInfo.loadLabel(targetContext.packageManager).toString())
            .put("sourceHash",JSONObject(targetContext.assets.open("projection.json").bufferedReader().readText()).getString("sourceHash"))
            .put("webview",androidx.webkit.WebViewCompat.getCurrentWebViewPackage(targetContext)?.versionName).put("startup",startupState ?: JSONObject.NULL)
            .put("error",error?.stackTraceToString() ?: JSONObject.NULL)
        File(out,"$stage.json").writeText(proof.toString(2))
        if(inputPort!=null) runOnMainSync {inputPort?.close()}
        val result=Bundle().apply {putString("stream",proof.toString(2)+"\n")}
        finish(if(error==null) Activity.RESULT_OK else Activity.RESULT_CANCELED,result)
    }
    override fun callActivityOnDestroy(target: Activity) {
        if (target is MainActivity) observedMainDestroyed=true
        super.callActivityOnDestroy(target)
    }
    override fun callActivityOnResume(target: Activity) {
        super.callActivityOnResume(target)
        if (target is MainActivity) observedMainResumed=true
    }
    override fun callActivityOnPause(target: Activity) {
        if (target is MainActivity) observedMainResumed=false
        super.callActivityOnPause(target)
    }
    private fun pass(name:String,detail:Any=true) {
        checks.put(JSONObject().put("name",name).put("detail",detail))
        File(out,"progress-${options.getString("stage")}.json").writeText(JSONObject().put("complete",false).put("checks",checks).toString(2))
        android.util.Log.i("TabletNativeTest","PASS $name")
        sendStatus(1,Bundle().apply {putString("stream","PASS $name\n")})
    }
    private fun waitFor(name:String,seconds:Long=25,condition:()->Boolean) {
        val end=SystemClock.elapsedRealtime()+seconds*1000
        while(SystemClock.elapsedRealtime()<end) {if(condition()) return; SystemClock.sleep(100)}
        error("Timeout: $name")
    }
    private fun launch() {
        observedMainDestroyed=false
        val activityStartedAt=SystemClock.elapsedRealtime()
        activity=startActivitySync(Intent(targetContext,MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) as MainActivity
        val activityReturnedAt=SystemClock.elapsedRealtime()
        web=MainActivity::class.java.getDeclaredField("web").apply {isAccessible=true}.get(activity) as WebView
        try {
            observeNativeReadiness(activityReturnedAt-activityStartedAt)
        } catch (failure: IllegalStateException) {
            startupState=try {startupDiagnostics()} catch (diagnosticsFailure: Exception) {
                JSONObject().put("diagnosticError",diagnosticsFailure.javaClass.simpleName)
            }
            startupState?.put("timing",startupTiming ?: JSONObject.NULL)
            val line="STARTUP_DIAGNOSTICS "+startupState.toString()
            android.util.Log.e("TabletNativeTest",line)
            sendStatus(1,Bundle().apply {putString("stream",line+"\n")})
            throw failure
        }
        js("window.MagnolieI18n.setLocale('en'); OrganizerTest.daten().einstellungen.regional.language='en'; OrganizerTest.daten().einstellungen.regional.timeZone='UTC'; true")
        raw(context.assets.open("scenarios.js").bufferedReader().readText())
        raw(context.assets.open("touch-proof.js").bufferedReader().readText()+"\n"+
            context.assets.open("input-diagnostics.js").bufferedReader().readText())
        runOnMainSync {
            web.setOnTouchListener { _, event ->
                synchronized(nativeMotion) {
                if(nativeMotion.size==256) nativeMotion.removeFirst()
                nativeMotion.addLast(doubleArrayOf(event.actionMasked.toDouble(),event.eventTime.toDouble(),
                    event.downTime.toDouble(),SystemClock.uptimeMillis().toDouble(),event.x.toDouble(),
                    event.y.toDouble(),event.rawX.toDouble(),event.rawY.toDouble(),event.source.toDouble(),event.getToolType(0).toDouble()))
                }
                false
            }
        }
        saved()
    }
    private fun observeNativeReadiness(startActivityMs:Long) {
        val field=MainActivity::class.java.getDeclaredField("ready").apply {isAccessible=true}
        check(java.lang.reflect.Modifier.isVolatile(field.modifiers)) {"Readiness flag must be published as volatile"}
        val published=MainActivity::class.java.getDeclaredField("startupReadyAtElapsed").apply {isAccessible=true}
        val unsupported=MainActivity::class.java.getDeclaredField("startupUnsupportedWebView").apply {isAccessible=true}
        check(java.lang.reflect.Modifier.isVolatile(unsupported.modifiers)) {"Unsupported startup state must be published as volatile"}
        val started=SystemClock.elapsedRealtime()
        val gate=ReadinessObservation(started,25000)
        val mainThreadStacks=JSONArray()
        var polls=0; var maximumSchedulingDelay=0L; var nextDueAt=started; var nextSampleAt=started+5000
        var publishedReadyAt=0L; var observationError:String?=null
        try {
            while(SystemClock.elapsedRealtime()<=gate.deadline && !gate.finished) {
                val entered=SystemClock.elapsedRealtime()
                maximumSchedulingDelay=maxOf(maximumSchedulingDelay,maxOf(0,entered-nextDueAt))
                if(observedMainDestroyed) {observationError="ActivityDestroyed";break}
                if(unsupported.get(activity)!=null) {observationError=WebViewStartup.TERMINAL_REASON;break}
                // The same production ready flag is volatile because native account workers
                // also read it. No main-queue RPC or alternate success predicate is needed.
                val ready=field.getBoolean(activity)
                val observedAt=SystemClock.elapsedRealtime()
                publishedReadyAt=published.getLong(activity)
                polls++
                if(gate.observe(observedAt,ready)) break
                if(observedAt>=nextSampleAt && mainThreadStacks.length()<4) {
                    val frames=JSONArray(android.os.Looper.getMainLooper().thread.stackTrace.take(12).map {
                        JSONObject().put("class",it.className).put("method",it.methodName).put("line",it.lineNumber)
                    })
                    mainThreadStacks.put(JSONObject().put("afterMs",SystemClock.elapsedRealtime()-started).put("frames",frames))
                    nextSampleAt=observedAt+5000
                }
                nextDueAt=minOf(gate.deadline,observedAt+100)
                SystemClock.sleep(maxOf(0,nextDueAt-SystemClock.elapsedRealtime()))
            }
        } finally {
            gate.stop()
            startupTiming=JSONObject().put("observer","volatile-ready-flag").put("startActivityMs",startActivityMs)
                .put("observationStartedAtMs",started).put("deadlineAtMs",gate.deadline)
                .put("mainThreadStacks",mainThreadStacks).put("observationElapsedMs",SystemClock.elapsedRealtime()-started)
                .put("polls",polls).put("maxObserverSchedulingDelayMs",maximumSchedulingDelay)
                .put("publishedReadyAfterMs",if(publishedReadyAt>0) publishedReadyAt-started else JSONObject.NULL)
                .put("firstReadyAfterMs",gate.readyObservedAt?.minus(started) ?: JSONObject.NULL)
                .put("lastObservationAfterMs",gate.lastObservedAt?.minus(started) ?: JSONObject.NULL)
                .put("acceptedBeforeDeadline",gate.accepted).put("observationError",observationError ?: JSONObject.NULL)
            val line="STARTUP_TIMING "+startupTiming.toString()
            android.util.Log.i("TabletNativeTest",line)
            sendStatus(1,Bundle().apply {putString("stream",line+"\n")})
        }
        check(observationError!=WebViewStartup.TERMINAL_REASON) {"Unsupported WebView: required WEB_MESSAGE_LISTENER capability is unavailable; native update path selected"}
        check(gate.accepted && observationError==null) {"Timeout: native initialization acknowledged within 25 seconds"}
    }
    private fun startupDiagnostics():JSONObject {
        val started=SystemClock.elapsedRealtime()
        val native=AtomicReference<String?>(null)
        val renderer=AtomicReference<String?>(null)
        val problem=AtomicReference<String?>(null)
        val done=CountDownLatch(1)
        val script=context.assets.open("startup-diagnostics.js").bufferedReader().use {it.readText()}
        activity.runOnUiThread {
            try {
                fun field(name:String)=MainActivity::class.java.getDeclaredField(name).apply {isAccessible=true}.get(activity)
                val unsupported=field("startupUnsupportedWebView") as String?
                native.set(JSONObject().put("ready",field("ready"))
                    .put("webViewCapability",unsupported?.let {JSONObject(it)} ?: JSONObject.NULL)
                    .put("generation",field("generation")).put("bootstrapStarted",field("bootstrapStarted"))
                    .put("restoreFenced",field("restoreFenced")).put("pageSessionPresent",field("documentSession")!=null)
                    .put("entryUrlMatches",web.url==MainActivity.START)
                    .put("activityResumed",observedMainResumed).put("windowFocused",activity.hasWindowFocus())
                    .put("interactive",activity.getSystemService(android.os.PowerManager::class.java).isInteractive)
                    .put("keyguardLocked",activity.getSystemService(android.app.KeyguardManager::class.java).isKeyguardLocked)
                    .put("deviceLocked",activity.getSystemService(android.app.KeyguardManager::class.java).isDeviceLocked).toString())
                if(unsupported!=null) done.countDown()
                else web.evaluateJavascript(script) {result -> renderer.set(result); done.countDown()}
            } catch (failure: Exception) { problem.set(failure.javaClass.simpleName); done.countDown() }
        }
        val completed=done.await(2500,TimeUnit.MILLISECONDS)
        val result=JSONObject().put("completed",completed).put("elapsedMs",SystemClock.elapsedRealtime()-started)
        native.get()?.let {result.put("native",JSONObject(it))}
        renderer.get()?.let {
            try {result.put("web",JSONObject(it))}
            catch (failure: Exception) {result.put("webResultError",failure.javaClass.simpleName)}
        }
        problem.get()?.let {result.put("diagnosticError",it)}
        return result
    }
    private fun raw(script:String):String {
        val started=SystemClock.elapsedRealtime(); webEvaluations++
        val latch=CountDownLatch(1); var result="null"
        activity.runOnUiThread {web.evaluateJavascript(script){result=it; latch.countDown()}}
        check(latch.await(20,TimeUnit.SECONDS)) {"WebView evaluation timed out"}
        webEvaluationMs+=SystemClock.elapsedRealtime()-started
        return result
    }
    private fun js(expression:String):String {
        val raw=raw("JSON.stringify((()=>{$expression})())")
        return JSONTokener(raw).nextValue().toString()
    }
    private fun value(expression:String)=js("return ($expression)")
    private fun scenario(expression:String):JSONObject {
        raw("window.__nativeDone=false; window.__nativeError=''; Promise.resolve().then(()=>($expression)).then(v=>window.__nativeResult=v).catch(e=>window.__nativeError=String(e.stack||e)).finally(()=>window.__nativeDone=true)")
        waitFor("real editor action") {value("window.__nativeDone")=="true"}
        check(value("window.__nativeError")=="\"\"") {value("window.__nativeError")}
        return JSONObject(value("window.__nativeResult") )
    }
    private fun saved() {
        raw("window.__nativeSaved=false; MagnolieTabletActions.afterSave(()=>window.__nativeSaved=true)")
        waitFor("durable native save ACK") {value("window.__nativeSaved")=="true"}
        check(File(targetContext.noBackupFilesDir,"tablet-vault.enc").isFile)
    }
    private fun reloadVerified() {
        val generation=MainActivity::class.java.getDeclaredField("generation").apply {isAccessible=true}
        val ready=MainActivity::class.java.getDeclaredField("ready").apply {isAccessible=true}
        val before=generation.getInt(activity)
        runOnMainSync {web.reload()}
        waitFor("fresh page generation and native initialization",40) {
            var done=false; runOnMainSync {done=generation.getInt(activity)>before && ready.getBoolean(activity)}; done
        }
        raw(context.assets.open("scenarios.js").bufferedReader().readText())
    }
    private fun data()=JSONObject(value("OrganizerTest.daten()"))
    private fun vault()=AndroidStore.vault(targetContext)
    private fun capture(name:String) {
        if(options.getString("stage")=="domains") domainMark("capture.begin")
        File(out,"$name-navigation-proof.json").writeText(navigationProof.toString(2))
        File(out,"$name-rpc-metrics.json").writeText(JSONObject().put("evaluations",webEvaluations).put("evaluationMs",webEvaluationMs).toString(2))
        if(options.getString("stage")!="domains") File(out,"$name-diagnostics.json").writeText(value("window.__nativeDiagnosticSnapshot?.() || {}"))
        lateinit var motion:String
        synchronized(nativeMotion) {motion=JSONArray(nativeMotion.map {JSONArray(it.toList())}).toString()}
        File(out,"$name-native-motion.json").writeText(motion)
        if(options.getString("stage")=="domains" && name=="failure-domains") {
            // Existing synthetic replay receipts only; never read the book or image payloads here.
            val replay=try {
                val receipt=value("""
                    (()=>{const text=JSON.stringify(window.__domainReplayDiagnostics ?? null);
                      const bytes=new TextEncoder().encode(text).length;
                      return bytes<=65536?JSON.parse(text):{truncated:true,reason:'replay-diagnostics-byte-limit',bytes,limitBytes:65536};})()
                """.trimIndent())
                if(receipt.toByteArray(Charsets.UTF_8).size<=65536) receipt
                else "{\"unavailable\":true,\"reason\":\"native-replay-byte-limit\",\"limitBytes\":65536}"
            } catch(_:Exception) {
                "{\"unavailable\":true,\"reason\":\"replay-diagnostics-unavailable\"}"
            }
            // Optional evidence must never prevent the existing screenshot/DOM capture.
            try {File(out,"$name-drawing-replay.json").writeText(replay)} catch(_:Exception) {}
        }
        // Test-only screenshot exception; always restore the actual app's FLAG_SECURE.
        runOnMainSync {activity.window.clearFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE)}
        try {
            SystemClock.sleep(400)
            var screenshot:Bitmap?=null
            waitFor("compositor screenshot after secure flag transition",5) {screenshot=uiAutomation.takeScreenshot(); screenshot!=null}
            val bitmap=requireNotNull(screenshot)
            try {File(out,"$name.png").outputStream().use {check(bitmap.compress(Bitmap.CompressFormat.PNG,100,it))}}
            finally {bitmap.recycle()}
        }
        finally {runOnMainSync {activity.window.addFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE)}}
        if(name.startsWith("failure-") && startupTiming?.optBoolean("acceptedBeforeDeadline")==false) {
            // Retry only the technical observation after the original gate failed; never retry readiness.
            val timing=try {
                val script=context.assets.open("startup-diagnostics.js").bufferedReader().use {it.readText()}
                value("($script)").also {check(it.toByteArray(Charsets.UTF_8).size<=16384)}
            } catch(_:Exception) {"{\"unavailable\":true,\"reason\":\"startup-renderer-observation\"}"}
            try {File(out,"$name-startup-renderer.json").writeText(timing)} catch(_:Exception) {}
        }
        if(options.getString("stage")=="domains") {
            val snapshot=JSONObject(value("({diagnostics:window.__nativeDiagnosticSnapshot?.() || {},dom:({width:innerWidth,height:innerHeight,dpr:devicePixelRatio,section:OrganizerTest.zustand().sektion,status:document.querySelector('#tablet-status').textContent,body:document.body.innerText.slice(0,20000)}),input_events:window.__nativeInputTrace || [],fonts:({title:document.title,betaLabel:document.querySelector('#tablet-bar strong').textContent,selected:OrganizerTest.daten().einstellungen.schrift,faces:[...document.fonts].map(f=>({family:f.family,status:f.status})),fields:[...document.querySelectorAll('input:not([type=password]),textarea,[contenteditable]')].slice(0,80).map(e=>({id:e.id,tag:e.tagName,readOnly:e.readOnly===true,disabled:e.disabled===true,contentEditable:e.contentEditable,fontFamily:getComputedStyle(e).fontFamily,fontStyle:getComputedStyle(e).fontStyle,fontSize:getComputedStyle(e).fontSize}))})})"))
            File(out,"$name-diagnostics.json").writeText(snapshot.get("diagnostics").toString())
            File(out,"$name-dom.json").writeText(snapshot.get("dom").toString())
            File(out,"$name-input-events.json").writeText(snapshot.get("input_events").toString())
            File(out,"$name-fonts.json").writeText(snapshot.get("fonts").toString())
        } else {
            File(out,"$name-dom.json").writeText(value("({width:innerWidth,height:innerHeight,dpr:devicePixelRatio,section:OrganizerTest.zustand().sektion,status:document.querySelector('#tablet-status').textContent,body:document.body.innerText.slice(0,20000)})"))
            File(out,"$name-input-events.json").writeText(value("window.__nativeInputTrace || []"))
            File(out,"$name-fonts.json").writeText(value("({title:document.title,betaLabel:document.querySelector('#tablet-bar strong').textContent,selected:OrganizerTest.daten().einstellungen.schrift,faces:[...document.fonts].map(f=>({family:f.family,status:f.status})),fields:[...document.querySelectorAll('input:not([type=password]),textarea,[contenteditable]')].slice(0,80).map(e=>({id:e.id,tag:e.tagName,readOnly:e.readOnly===true,disabled:e.disabled===true,contentEditable:e.contentEditable,fontFamily:getComputedStyle(e).fontFamily,fontStyle:getComputedStyle(e).fontStyle,fontSize:getComputedStyle(e).fontSize}))})"))
        }
        if(options.getString("stage")=="domains") domainMark("capture.end")
    }
    private fun nodes():List<AccessibilityNodeInfo> {
        val result=mutableListOf<AccessibilityNodeInfo>()
        fun visit(n:AccessibilityNodeInfo?) {if(n==null) return; result.add(n); for(i in 0 until n.childCount) visit(n.getChild(i))}
        visit(uiAutomation.rootInActiveWindow); return result
    }
    private fun dump(name:String) {File(out,"$name-accessibility.txt").writeText(nodes().joinToString("\n") {it.toString()})}
    private fun clickNode(label:String,seconds:Long=15) {
        var match:AccessibilityNodeInfo?=null
        waitFor("native control $label",seconds) {match=nodes().firstOrNull {it.isVisibleToUser && (it.text?.toString()==label || it.contentDescription?.toString()==label || it.viewIdResourceName==label)}; match!=null}
        var n=match!!
        while(!n.isClickable && n.parent!=null) n=n.parent
        check(n.performAction(AccessibilityNodeInfo.ACTION_CLICK)) {"Cannot click $label"}
        SystemClock.sleep(250)
    }
    private fun setNativeText(text:String) {
        val field=nodes().firstOrNull {it.isVisibleToUser && it.className?.toString()=="android.widget.EditText"} ?: error("Native text field absent")
        check(field.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT,Bundle().apply {putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,text)}))
    }
    private fun tapExpression(expression:String) {
        touchNumber++
        val preparedAt=SystemClock.elapsedRealtime()
        lateinit var rect:JSONObject
        waitFor("stable unobscured touch target",5) {
            rect=JSONObject(value("(()=>{const e=$expression;if(!e)throw Error('Missing touch target');e.scrollIntoView({block:'nearest',behavior:'instant'});const r=e.getBoundingClientRect(),x=r.x+r.width/2,y=r.y+r.height/2,hit=document.elementFromPoint(x,y);let moving=false;for(let p=e;p;p=p.parentElement)moving ||= p.getAnimations().some(a=>a.playState==='running'&&a.effect?.getTiming().iterations!==Infinity);return{x,y,hit:!!hit&&(hit===e||e.contains(hit)),tab:e.classList.contains('registerknopf'),moving,disabled:!!e.disabled}})()"))
            rect.getBoolean("hit") && (rect.optBoolean("tab") || !rect.getBoolean("moving")) && !rect.getBoolean("disabled")
        }
        val location=IntArray(2); var scale=1f; runOnMainSync {web.getLocationOnScreen(location); scale=web.resources.displayMetrics.density}
        val x=location[0]+rect.getDouble("x").toFloat()*scale
        val y=location[1]+rect.getDouble("y").toFloat()*scale
        val probe=JSONObject(value("(()=>{const e=$expression;return {node:__nativeProbeTarget(e),dpr:devicePixelRatio,viewport:{scale:visualViewport.scale,x:visualViewport.offsetLeft,y:visualViewport.offsetTop},rect:e.getBoundingClientRect().toJSON(),touchAction:getComputedStyle(e).touchAction}})()"))
        File(out,"last-touch.json").writeText(JSONObject().put("target",expression)
            .put("probe",probe)
            .put("css",rect).put("originX",location[0]).put("originY",location[1])
            .put("scale",scale).put("screenX",x).put("screenY",y).toString(2))
        val injectionAt=SystemClock.elapsedRealtime()
        injectTouch(x,y)
        lastTouchTiming.put("prepareMs",injectionAt-preparedAt)
    }
    private fun injectTouch(x:Float,y:Float) {
        val injectionAt=SystemClock.elapsedRealtime()
        val injectionUptime=SystemClock.uptimeMillis()
        val deliveries=JSONArray()
        if(injector=="shell") {
            val inputOutput=shell("input touchscreen tap $x $y")
            check(inputOutput.isBlank()) {"Unexpected native input output: $inputOutput"}
        } else {
            val result=AsyncTouchPair.inject({SystemClock.uptimeMillis()},{SystemClock.sleep(it)}) { event,sync ->
                val properties=android.view.MotionEvent.PointerProperties().apply {
                    id=0; toolType=android.view.MotionEvent.TOOL_TYPE_FINGER
                }
                val coords=android.view.MotionEvent.PointerCoords().apply {
                    this.x=x; this.y=y; pressure=if(event.down) 1f else 0f; size=1f
                }
                val motion=android.view.MotionEvent.obtain(event.downTime,event.eventTime,
                    if(event.down) android.view.MotionEvent.ACTION_DOWN else android.view.MotionEvent.ACTION_UP,
                    1,arrayOf(properties),arrayOf(coords),0,0,1f,1f,0,0,
                    android.view.InputDevice.SOURCE_TOUCHSCREEN,0)
                try {uiAutomation.injectInputEvent(motion,sync)} finally {motion.recycle()}
            }
            lastIssuedTouch=result
            for(d in result) deliveries.put(JSONObject().put("action",if(d.event.down) "DOWN" else "UP")
                .put("downTime",d.event.downTime).put("eventTime",d.event.eventTime)
                .put("callAt",d.callAt).put("returnedAt",d.returnedAt).put("sync",false).put("accepted",d.accepted))
        }
        lastTouchTiming=JSONObject().put("injectionMs",SystemClock.elapsedRealtime()-injectionAt)
            .put("injector",injector).put("callUptime",injectionUptime)
            .put("returnedUptime",SystemClock.uptimeMillis()).put("deliveries",deliveries)
    }
    private fun checkLayout() {
        val geometry=JSONObject(value("(()=>{const l=document.querySelector('#seite-links').getBoundingClientRect(),r=document.querySelector('#seite-rechts').getBoundingClientRect();return{width:innerWidth,height:innerHeight,l:{x:l.x,y:l.y,w:l.width,h:l.height},r:{x:r.x,y:r.y,w:r.width,h:r.height}}})()"))
        val l=geometry.getJSONObject("l"); val r=geometry.getJSONObject("r")
        check(l.getDouble("w")>100 && r.getDouble("w")>100)
        if(geometry.getInt("width")>850 && geometry.getInt("width")>geometry.getInt("height")) check(r.getDouble("x")>l.getDouble("x"))
        else check(r.getDouble("y")>l.getDouble("y"))
        val tabs=JSONArray(value("[...document.querySelectorAll('.registerknopf')].map(e=>{const r=e.getBoundingClientRect();return {label:e.textContent,x:r.x,right:r.right,width:document.documentElement.clientWidth}})"))
        for(i in 0 until tabs.length()) {
            val tab=tabs.getJSONObject(i)
            check(tab.getDouble("x")>=-1 && tab.getDouble("right")<=tab.getDouble("width")+1) {"Clipped tab: $tab"}
        }
        lateinit var fontSettings: JSONObject
        runOnMainSync {
            fontSettings = JSONObject().put("fontScale", targetContext.resources.configuration.fontScale)
                .put("webTextZoom", web.settings.textZoom)
        }
        pass("native font/display settings", fontSettings)
        pass("real WebView responsive binder geometry",geometry)
    }
    /** Actual WebView civil-time paths, independent of the bundled native provider. */
    private fun timezoneInterop() {
        launch()
        val fixtureBytes=context.assets.open("timezone-interop-oracle.json").use {it.readBytes()}
        val fixtureHash=java.security.MessageDigest.getInstance("SHA-256").digest(fixtureBytes)
            .joinToString("") {"%02x".format(it.toInt() and 255)}
        check(fixtureHash=="03c3278c744c8e121c3cdb4d1b6f7b3518adebdb10bca36affb3b7a6def72238") {"Civil-time oracle changed"}
        val fixture=JSONObject(fixtureBytes.toString(Charsets.UTF_8))
        val providerIdentity=NativeCalendarSmoke.providerIdentity(targetContext)
        check(fixture.getString("expectedBundledTZDBVersion")==ProviderZoneDatabase.bundled.version)
        val clocks=fixture.getJSONArray("clocks"); check(clocks.length()==37)
        for(index in 0 until clocks.length()) {
            val row=clocks.getJSONObject(index)
            val wall=org.threeten.bp.LocalDateTime.parse(row.getString("wall"))
            val actual=ProviderZoneDatabase.bundled.zone(row.getString("identifier")).validInstants(wall).first()*1000
            check(actual==row.getLong("epochMs")) {"Bundled provider disagrees with external civil-time oracle"}
        }
        val before=data(); val savedBefore=vault().read()!!.getJSONObject("data")
        raw(context.assets.open("timezone-interop.js").bufferedReader().use {it.readText()})
        val proof=JSONObject(value("NativeTimezoneInterop.run("+fixture.toString()+")"))
            .put("oracleSHA256",fixtureHash).put("nativeProvider","normative-tzif-posix").put("nativeProviderIdentity",providerIdentity)
            .put("nativeTZDBVersion",ProviderZoneDatabase.bundled.version).put("referenceIANA",fixture.getString("ianaVersion"))
            .put("publishedVersion",fixture.getString("publishedVersion"))
        check(calendarComparable(data())==calendarComparable(before)) {"Civil-time audit changed the book"}
        check(calendarComparable(vault().read()!!.getJSONObject("data"))==calendarComparable(savedBefore)) {"Civil-time audit changed saved data"}
        File(out,"timezone-interop-comparison.json").writeText(proof.toString(2))
        check(proof.getJSONArray("failures").length()==0 && proof.getBoolean("appParity")) {"Actual App civil-time disagreement; see timezone-interop-comparison.json"}
        check(proof.getInt("checks")==148 && proof.getBoolean("bookUnchanged"))
        check(proof.getString("usedForPointRules")=="normative-tzif-posix")
        check(proof.getJSONObject("providerIdentity").getString("payloadSHA256")==providerIdentity.getString("payloadSHA256"))
        val os=proof.getJSONObject("osIntlDiagnostics")
        check(os.getInt("checks")==37 && !os.getBoolean("usedForPointRules"))
        // Raw OS-Intl disagreements remain visible. The App uses its verified
        // provider; this stage does not claim the OS timezone database was fixed.
        pass("actual App appointment task and datumText offset paths match37 external clocks; raw OS diagnostics retained",proof)
        raw("window.__nativeTZWorkerItem={uid:'public-native-timezone-worker',icsRoundtrip:['DTSTART;TZID=Asia/Gaza:20740715T123045','DURATION:PT1H','RRULE:FREQ=DAILY;COUNT=2']};window.__nativeTZWorkerArgs=[Date.parse('2074-07-14T00:00Z'),Date.parse('2074-07-17T00:00Z')];OrganizerTest.icsRuntime('expand',window.__nativeTZWorkerItem,window.__nativeTZWorkerArgs)")
        check(value("!!OrganizerTest.icsRuntime.state.worker")=="true") {"Actual WebView worker was not created"}
        waitFor("actual WebView normative worker result") {
            value("(()=>{const rows=OrganizerTest.icsRuntime('expand',window.__nativeTZWorkerItem,window.__nativeTZWorkerArgs);const job=[...OrganizerTest.icsRuntime.state.jobs.entries()].find(([key])=>key.includes('public-native-timezone-worker'));window.__nativeTZWorkerProof={workerPresent:!!OrganizerTest.icsRuntime.state.worker,status:job?.[1].status,errorCode:job?.[1].error||'',identity:job?JSON.parse(job[0])[0]:'',instants:Array.isArray(rows)?rows.map(row=>row.icsStartUtc):[]};return Array.isArray(rows)||job?.[1].status==='error';})()") == "true"
        }
        val worker=JSONObject(value("window.__nativeTZWorkerProof"))
        check(worker.getBoolean("workerPresent") && worker.getString("status")=="ready") {"Actual WebView normative worker failed: "+worker.optString("errorCode")}
        check(worker.getString("identity")==providerIdentity.getString("payloadSHA256")) {"Worker cache used another timezone identity"}
        val points=worker.getJSONArray("instants")
        check(points.length()==2 && points.getLong(0)==org.threeten.bp.Instant.parse("2074-07-15T09:30:45Z").toEpochMilli() &&
            points.getLong(1)==org.threeten.bp.Instant.parse("2074-07-16T09:30:45Z").toEpochMilli()) {"Actual WebView worker did not preserve normative Gaza seconds"}
        check(calendarComparable(data())==calendarComparable(before) && calendarComparable(vault().read()!!.getJSONObject("data"))==calendarComparable(savedBefore)) {"Worker timezone proof changed the book"}
        pass("actual isolated WebView worker preserves normative points and seconds",JSONObject().put("occurrences",2).put("identity",worker.getString("identity")).put("appParity",true).put("usedForPointRules","normative-tzif-posix").put("bookUnchanged",true))
    }
    private var domainStartedAt=0L
    private val domainTimings=JSONArray()
    private fun domainMark(phase: String) {
        if(domainStartedAt==0L) return
        val detail=JSONObject().put("phase",phase).put("elapsedMs",SystemClock.elapsedRealtime()-domainStartedAt)
            .put("evaluations",webEvaluations).put("evaluationMs",webEvaluationMs)
        domainTimings.put(detail)
        File(out,"domains-timing.json").writeText(domainTimings.toString(2))
        android.util.Log.i("TabletNativeTest","DOMAIN_TIMING $detail")
        sendStatus(1,Bundle().apply {putString("stream","DOMAIN_TIMING $detail\n")})
    }
    /** Two RPCs minimum: start the real async action, then read its complete
     * result/error envelope. Never poll error/result/book in separate calls. */
    private fun domainStep(expression: String, save: Boolean=false, capture: Boolean=false): JSONObject {
        val token=java.util.UUID.randomUUID().toString()
        val quoted=JSONObject.quote(token)
        val action=if(save) "NativeDomainBatch.afterSave(detail,$capture)" else "detail"
        raw("window.__nativeDomainStep={id:$quoted,done:false}; (async()=>{const detail=await ($expression); return await ($action);})().then(result=>{if(window.__nativeDomainStep.id===$quoted)window.__nativeDomainStep={id:$quoted,done:true,result};}).catch(error=>{if(window.__nativeDomainStep.id===$quoted)window.__nativeDomainStep={id:$quoted,done:true,error:String(error.stack||error)};})")
        var envelope=JSONObject()
        waitFor("real domain action and durable save ACK") {
            envelope=JSONObject(value("window.__nativeDomainStep"))
            envelope.optString("id")==token && envelope.optBoolean("done")
        }
        check(!envelope.has("error")) {envelope.optString("error")}
        return envelope.getJSONObject("result")
    }
    private fun domains() {
        domainStartedAt=SystemClock.elapsedRealtime()
        domainMark("launch.begin")
        launch()
        domainMark("launch.ready")
        raw(context.assets.open("domain-scenarios.js").bufferedReader().readText()+"\n"+
            context.assets.open("domain-batch.js").bufferedReader().readText())
        domainMark("settings.begin")
        pass("optional tabs and metric units configured through actual settings",domainStep("NativeDomains.prepare()",save=true))
        domainMark("settings.saved")
        pass("actual health tables validate and persist vital glucose medication entries",domainStep("NativeDomains.health()",save=true))
        domainMark("health.saved")
        pass("actual custom designer and appointment task text editors persist",domainStep("NativeDomains.custom()",save=true))
        domainMark("custom.saved")
        val inputReceipt=JSONObject()
        val inputArtifact=File(out,"domains-drawing-input.json")
        fun writeInputReceipt() {
            val encoded=inputReceipt.toString(2)
            check(encoded.length<=16384) {"Drawing input diagnostic exceeded its bound"}
            inputArtifact.writeText(encoded)
        }
        NativeDomainAcceptance.requireOwnership(this,activity,web,"beforeReadiness") { native ->
            inputReceipt.put("beforeReadiness",native);writeInputReceipt()
        }
        val target=try {domainStep("NativeDomains.drawing()")} finally {
            try {inputReceipt.put("readiness",JSONObject(value("window.__domainDrawingReadiness || {}")));writeInputReceipt()}
            catch(failure:Exception) {
                try {inputReceipt.put("readinessSnapshotError",failure.javaClass.simpleName);writeInputReceipt()} catch(_:Exception) {}
            }
        }
        domainMark("drawing.editor.ready")
        fun drawingSnapshot(phase: String) {
            inputReceipt.put(phase,JSONObject(value("""
                (()=>{const c=document.querySelector('.custom-zeichenblatt'),m=OrganizerTest.daten().customOrganizer.modules.find(x=>x.type==='drawing');
                if(!window.__nativeDomainInputCanvas){window.__nativeDomainInputCanvas=c;window.__nativeDomainInputModule=m;}
                const r=c?.getBoundingClientRect(),s=m?.drawing?.strokes||[],p=s[0]?.points||[],counts=window.__domainPointers||{};
                return {canvasConnected:c?.isConnected===true,sameCanvas:c===window.__nativeDomainInputCanvas,sameModule:m===window.__nativeDomainInputModule,
                  geometry:r?[r.left,r.top,r.width,r.height]:null,bitmap:c?[c.width,c.height]:null,
                  modelSize:m?.drawing?[m.drawing.width,m.drawing.height]:null,strokeCount:s.length,firstStrokePointCount:p.length,
                  distinctSampleLimit:64,distinctSamplePoints:new Set(p.slice(0,64).map(x=>JSON.stringify(x))).size,
                  pointers:Object.fromEntries(['down','move','up','untrusted','pressedMove'].map(k=>[k,Number(counts[k]||0)]))};})()
            """.trimIndent())))
            writeInputReceipt()
        }
        drawingSnapshot("before")
        val gesture=try {
            NativeDomainAcceptance.stroke(this,activity,web,target) { native ->
                inputReceipt.put("native",native);writeInputReceipt()
            }
        } finally {
            try {drawingSnapshot("after")} catch(failure:Exception) {
                inputReceipt.put("afterSnapshotError",failure.javaClass.simpleName);writeInputReceipt()
            }
        }
        domainMark("drawing.gesture.finished")
        waitFor("trusted native drawing stroke") {
            value("OrganizerTest.daten().customOrganizer.modules.find(module=>module.type==='drawing')?.drawing.strokes.length") == "1"
        }
        val drawing=domainStep("NativeDomains.drawingProof()",save=true,capture=true)
        drawing.getJSONObject("detail").put("gesture",gesture)
        pass("native canvas stroke pixels and vectors survive actual Undo Redo controls",drawing.getJSONObject("detail"))
        domainMark("drawing.saved")
        domainMark("vault.before-reopen.begin")
        val persisted=JSONObject(vault().read()!!.getJSONObject("data").toString())
        NativeDomainAcceptance.requireSavedEqual(drawing.getJSONObject("beforeSave"),persisted,"Native save changed or dropped original book values or fields beyond the declared empty epoch placeholders")
        NativeDomainAcceptance.requireSavedEqual(drawing.getJSONObject("afterSave"),persisted,"Native saved book differs from the actual UI domain data beyond the declared empty epoch placeholders")
        domainMark("vault.before-reopen.verified")
        domainMark("reopen.begin")
        reloadVerified()
        domainMark("reopen.ready")
        domainMark("renderer.snapshot.begin")
        // Read both graphs atomically in one renderer turn. Reuse the exact
        // pre-reload expected clone; permit only the declared oxygen-zero default.
        val reopened=JSONObject(js(context.assets.open("domain-scenarios.js").bufferedReader().readText()+"\n"+
            context.assets.open("domain-batch.js").bufferedReader().readText()+"\nreturn NativeDomainBatch.snapshot();"))
        domainMark("renderer.snapshot.ready")
        NativeDomainAcceptance.requireEqual(persisted,vault().read()!!.getJSONObject("data"),"Native domain book changed after reopen")
        NativeDomainAcceptance.requireEqual(drawing.getJSONObject("expectedBook"),reopened.getJSONObject("book"),"Reopened renderer changed or dropped persisted book fields beyond the declared optional-zero default")
        NativeDomainAcceptance.requireEqual(drawing.getJSONObject("expectedFeatures"),reopened.getJSONObject("features"),"Reopened health custom or drawing graph differs")
        domainMark("reopen.verified")
        pass("complete native book and feature graph preserve all fields through save and reopen",JSONObject()
            .put("bookSHA256",NativeDomainAcceptance.hash(persisted)).put("featureSHA256",NativeDomainAcceptance.hash(drawing.getJSONObject("expectedFeatures"))))
    }

    private fun calendarOccurrence(reopen: Boolean) {
        val fixture = context.assets.open("fixtures/distinct-rid-same-slot.json").bufferedReader().use {
            JSONObject(it.readText()).getJSONArray("cases").getJSONObject(0)
        }
        check(fixture.getString("name") == "distinct-rids")
        val document = fixture.getJSONObject("document")
        val receipt = File(out, "calendar-occurrence-saved.json")
        val expectedOnReopen = if (reopen) {
            val previous = JSONObject(receipt.readText())
            check(android.os.Process.myPid() != previous.getInt("process")) { "Occurrence reopen reused the save process" }
            previous.getJSONObject("rows").also { expected ->
                requireOccurrenceRows(expected, calendarOccurrenceRows(vault().read()!!.getJSONObject("data")), "Before WebView startup")
            }
        } else null
        launch()
        if (expectedOnReopen == null) {
            val expected = scenario("""
                (async () => {
                    await App.importErgebnis($document);
                    const book = OrganizerTest.daten();
                    const exceptions = book.termine.filter(entry => entry.datum === '2030-05-10');
                    if (book.termine.length !== 3 || exceptions.length !== 2 || book.aufgaben.length !== 0) {
                        throw Error('Unexpected imported rows');
                    }
                    const tasks = OrganizerTest.normalisiere({aufgaben: exceptions.map((entry, index) => ({
                        id: 'retained-task-local-' + index, uid: 'retained-task-uid-' + index,
                        titel: 'Retained linked task ' + index, faellig: '2030-05-10', vonTermin: entry.id,
                        angelegt: Date.UTC(2030, 4, 1), prio: 2
                    }))}).aufgaben;
                    book.aufgaben.push(...tasks);
                    exceptions.forEach((entry, index) => {
                        entry.aufgaben = [tasks[index].id];
                        entry.futureIdentity = { marker: 'retained-' + index };
                    });
                    OrganizerTest.planeSpeichern();
                    return {termine: book.termine, aufgaben: book.aufgaben};
                })()
            """.trimIndent())
            saved()
            val actual = vault().read()!!.getJSONObject("data")
            requireOccurrenceRows(expected, calendarOccurrenceRows(actual), "Native SaveACK")
            receipt.writeText(JSONObject().put("process", android.os.Process.myPid()).put("rows", expected).toString())
        } else {
            requireOccurrenceRows(expectedOnReopen, calendarOccurrenceRows(vault().read()!!.getJSONObject("data")), "After WebView startup")
            requireOccurrenceRows(expectedOnReopen, calendarOccurrenceRows(data()), "Strict WebView loaded rows")
        }
        val visible = JSONArray(value("OrganizerTest.termineAm('2030-05-10', true).map(entry => entry.id)"))
        val book = data()
        val rows = book.getJSONArray("termine")
        val tasks = book.getJSONArray("aufgaben")
        check(tasks.length() == 2)
        val sameSlot = (0 until rows.length()).map(rows::getJSONObject)
            .filter { it.getString("datum") == "2030-05-10" && it.getString("zeit") == "12:00" }
        check(visible.length() == 2 && sameSlot.size == 2 && (0 until visible.length()).map(visible::getString).toSet() ==
            sameSlot.map { it.getString("id") }.toSet())
        for (index in 1..2) {
            val source = document.getJSONArray("termine").getJSONObject(index)
            val row = sameSlot.single { it.getString("uid") == source.getString("uid") }
            for (field in listOf("icsQuelleId", "icsSerienUid")) check(row.getString(field) == source.getString(field))
            check(source.getJSONArray("icsRoundtrip").toString() == row.getJSONArray("icsRoundtrip").toString())
            val task = (0 until tasks.length()).map(tasks::getJSONObject).single {
                it.getString("vonTermin") == row.getString("id")
            }
            val references = row.getJSONArray("aufgaben")
            check(references.length() == 1 && references.getString(0) == task.getString("id"))
        }
        pass(if (reopen) "cold WebView and encrypted vault preserve separate same-slot calendar exceptions"
            else "native SaveACK preserves separate same-slot calendar exceptions",
            JSONObject().put("visibleOccurrenceCount", visible.length()).put("linkedTaskCount", tasks.length())
                .put("coldProcess", reopen))
    }

    private fun calendarOccurrenceRows(book: JSONObject) =
        JSONObject().put("termine", book.getJSONArray("termine")).put("aufgaben", book.getJSONArray("aufgaben"))

    private fun requireOccurrenceRows(expected: JSONObject, actual: JSONObject, boundary: String) =
        NativeDomainAcceptance.requireEqual(expected, actual, "$boundary changed calendar or linked task rows")

    /** Synthetic beta-only A/B capture. Use separate cold instrumentation processes. */
    private fun noteLayoutProbe() {
        check(android.os.Build.VERSION.SDK_INT == 35 && targetContext.packageName.endsWith(".tablet.beta"))
        check(options.getString("variant") == "packaged")
        val css = targetContext.assets.open("web/tablet.css").use { it.readBytes() }
        val cssHash = java.security.MessageDigest.getInstance("SHA-256").digest(css)
            .joinToString("") { "%02x".format(it.toInt() and 255) }
        pass("note surface: packaged CSS",cssHash)
        check(cssHash in setOf("39829ea0751308067a1cd44be6cd0772e76791d4573057830aa4427bea4c905d",
            "c932ee44fb416915cc7637ce2e8e9f42a5594a3341b2cc2597a219bae2d34305"))
        launch()
        val serviceInfo = uiAutomation.serviceInfo
        serviceInfo.flags = serviceInfo.flags or android.accessibilityservice.AccessibilityServiceInfo.FLAG_RETRIEVE_INTERACTIVE_WINDOWS
        uiAutomation.serviceInfo = serviceInfo
        val fixture = scenario("NativeScenario.note()")
        saved()
        val title = fixture.getString("titel")
        val originalBody = fixture.getString("text")
        raw("""
            (()=>{window.noteProbeTap=null;document.addEventListener('pointerdown',e=>{
            if(e.isTrusted && e.pointerType==='touch')window.noteProbeTap={id:e.target.id,body:!!document.getElementById('notiz-text')?.contains(e.target),x:e.clientX,y:e.clientY}},
            true);document.getElementById('notiz-titel').scrollIntoView({block:'center',behavior:'instant'})})()
        """.trimIndent())
        fun windowSample(): JSONObject {
            val result = JSONObject()
            runOnMainSync {
                val decor = activity.window.decorView
                val root = decor.rootWindowInsets
                val windowBounds = activity.windowManager.currentWindowMetrics.bounds
                val point = IntArray(2)
                web.getLocationOnScreen(point)
                val frame = Rect()
                web.getWindowVisibleDisplayFrame(frame)
                val mask = android.view.WindowInsets.Type.ime()
                val shown = root?.isVisible(mask) == true
                val bottom = root?.getInsets(mask)?.bottom ?: 0
                result.put("imeVisible",shown).put("imeInsetBottom",bottom)
                    .put("window",JSONArray(listOf(windowBounds.left,windowBounds.top,windowBounds.right,windowBounds.bottom)))
                    .put("visibleFrame",JSONArray(listOf(frame.left,frame.top,frame.right,frame.bottom)))
                    .put("web",JSONArray(listOf(point[0],point[1],point[0]+web.width,point[1]+web.height)))
                    .put("webPadding",JSONArray(listOf(web.paddingLeft,web.paddingTop,web.paddingRight,web.paddingBottom)))
                    .put("parent",web.parent.javaClass.simpleName)
                    .put("windowFocused",web.hasWindowFocus())
                val parent = web.parent as? android.view.View
                if (parent != null) result.put("parentPadding",JSONArray(listOf(parent.paddingLeft,parent.paddingTop,
                    parent.paddingRight,parent.paddingBottom)))
            }
            val keyboard = JSONArray()
            for (win in uiAutomation.windows) {
                if (win.type != android.view.accessibility.AccessibilityWindowInfo.TYPE_INPUT_METHOD) continue
                val rect = Rect().also { win.getBoundsInScreen(it) }
                if (!rect.isEmpty) keyboard.put(JSONArray(listOf(rect.left,rect.top,rect.right,rect.bottom)))
            }
            result.put("imeWindows",keyboard)
            return result
        }
        fun domSample(): JSONObject = JSONObject(value("""
            (()=>{const b=document.getElementById('notiz-text'),t=document.getElementById('notiz-titel'),
            e=b.closest('.notiz-editor'),v=visualViewport;
            function box(n){const r=n.getBoundingClientRect();let l=Math.max(0,r.left),h=Math.max(0,r.top),
              right=Math.min(innerWidth,r.right),bottom=Math.min(innerHeight,r.bottom);
              for(let p=n.parentElement;p;p=p.parentElement){const q=p.getBoundingClientRect(),s=getComputedStyle(p);
              if(s.overflowY!=='visible'){h=Math.max(h,q.top);bottom=Math.min(bottom,q.bottom)}
              if(s.overflowX!=='visible'){l=Math.max(l,q.left);right=Math.min(right,q.right)}}
              return [l,h,right,bottom]}
            return {width:innerWidth,height:innerHeight,visualWidth:v.width,visualHeight:v.height,
              visualX:v.offsetLeft,visualY:v.offsetTop,scale:devicePixelRatio*v.scale,focus:document.activeElement.id,
              title:box(t),body:box(b),editor:box(e),desk:box(document.getElementById('schreibtisch')),frameHeight:b.parentElement.clientHeight}})()
        """.trimIndent()))
        fun observe(stage:String):JSONObject {
            val state = windowSample().put("dom",domSample())
            pass("note surface: " + stage,state)
            return state
        }
        val manager = targetContext.getSystemService(android.content.Context.INPUT_METHOD_SERVICE) as android.view.inputmethod.InputMethodManager
        runOnMainSync {manager.hideSoftInputFromWindow(web.windowToken, 0)}
        SystemClock.sleep(350)
        observe("before keyboard stabilization")
        waitFor("IME hidden before title tap", 8) { !windowSample().getBoolean("imeVisible") }
        val before = observe("before title tap")
        // A virtual EditText can be absent from UiAutomation even while its DOM
        // input is visible. Measure the actual title target before injecting.
        val field = nodes().singleOrNull { n -> n.isVisibleToUser &&
            n.className?.toString() == "android.widget.EditText" && n.text?.toString() == title }
        val bounds = Rect()
        field?.getBoundsInScreen(bounds)
        val location = IntArray(2)
        runOnMainSync { web.getLocationOnScreen(location) }
        val scale = value("devicePixelRatio * visualViewport.scale").toDouble()
        val center = JSONObject(value("""(()=>{const r=document.querySelector('#notiz-titel').getBoundingClientRect();
            return {x:r.left+r.width/2,y:r.top+r.height/2}})()"""))
        val tx = if (!bounds.isEmpty) bounds.exactCenterX() else (location[0]+center.getDouble("x")*scale).toFloat()
        var ty = if (!bounds.isEmpty) bounds.exactCenterY() else (location[1]+center.getDouble("y")*scale).toFloat()
        injectTouch(tx, ty)
        SystemClock.sleep(350)
        observe("after first title tap")
        if (value("window.noteProbeTap?.id==='notiz-titel'") != "true") {
            // Use the observed pointer offset (including system bars), then
            // recompute the current title center after any viewport movement.
            val first = JSONObject(value("window.noteProbeTap || {}"))
            check(first.has("y")) {"Title coordinate calibration received no trusted touch"}
            val desired = value("(()=>{const r=document.querySelector('#notiz-titel').getBoundingClientRect();return r.top+r.height/2})()").toDouble()
            ty += ((desired - first.getDouble("y")) * scale).toFloat()
            injectTouch(tx, ty)
        }
        waitFor("trusted title touch opens IME", 8) {windowSample().getBoolean("imeVisible") && value(
            "window.noteProbeTap?.id==='notiz-titel' && document.activeElement.id==='notiz-titel'") == "true"}
        SystemClock.sleep(400)
        val titleTap = JSONObject(value("window.noteProbeTap"))
        val calibrateWeb = before.getJSONArray("web")
        val calibrateDom = before.getJSONObject("dom")
        val relativeX = tx - calibrateWeb.getDouble(0) - (titleTap.getDouble("x")-calibrateDom.getDouble("visualX"))*scale
        val relativeY = ty - calibrateWeb.getDouble(1) - (titleTap.getDouble("y")-calibrateDom.getDouble("visualY"))*scale
        fun point(state:JSONObject, box:String): JSONObject {
            val dom = state.getJSONObject("dom")
            val native = state.getJSONArray("web")
            val win = state.getJSONArray("window")
            val rect = dom.getJSONArray(box)
            val dpr = dom.getDouble("scale")
            val left = native.getDouble(0)+relativeX-dom.getDouble("visualX")*dpr
            val top = native.getDouble(1)+relativeY-dom.getDouble("visualY")*dpr
            val x0 = maxOf(native.getDouble(0),win.getDouble(0),left+maxOf(rect.getDouble(0),dom.getDouble("visualX"))*dpr)
            val x1 = minOf(native.getDouble(2),win.getDouble(2),left+minOf(rect.getDouble(2),dom.getDouble("visualX")+dom.getDouble("visualWidth"))*dpr)
            val x = (x0+x1)/2
            var y0 = maxOf(native.getDouble(1),win.getDouble(1),top+maxOf(rect.getDouble(1),dom.getDouble("visualY"))*dpr)
            var y1 = minOf(native.getDouble(3),win.getDouble(3),top+minOf(rect.getDouble(3),dom.getDouble("visualY")+dom.getDouble("visualHeight"))*dpr)
            val keyboards = state.getJSONArray("imeWindows")
            val bottomInset = state.getInt("imeInsetBottom")
            if (state.getBoolean("imeVisible") && bottomInset > 0) y1=minOf(y1,win.getDouble(3)-bottomInset)
            for (i in 0 until keyboards.length()) {
                val k = keyboards.getJSONArray(i)
                if (x < k.getDouble(0) || x >= k.getDouble(2) || k.getDouble(3)<=y0 || k.getDouble(1)>=y1) continue
                if (k.getDouble(1)-y0 >= y1-k.getDouble(3)) y1=minOf(y1,k.getDouble(1))
                else y0=maxOf(y0,k.getDouble(3))
            }
            val y = (y0+y1)/2
            val mapped = JSONObject().put("x",x.toInt()).put("y",y.toInt()).put("y0",y0).put("y1",y1)
            val cssX=(x-left)/dpr
            val cssY=(y-top)/dpr
            val hit=value("(()=>{const e=document.elementFromPoint($cssX,$cssY);return !!e && document.getElementById('notiz-text').contains(e)})()")=="true"
            val proved = state.getBoolean("imeVisible") && (keyboards.length()>0 || bottomInset>0) &&
                state.getBoolean("windowFocused") && x1-x0>=8 && y1-y0>=12
            return mapped.put("safe",proved).put("bodyHit",hit).put("cssX",cssX).put("cssY",cssY)
        }
        var state = observe("ime-open")
        var body = point(state,"body")
        for (attempt in 0 until 4) {
            pass("note surface: body candidate " + attempt,body)
            if (body.getBoolean("safe") && body.getBoolean("bodyHit")) break
            val editor = point(state,"editor")
            val strip = if (editor.getBoolean("safe") && editor.getDouble("y1")-editor.getDouble("y0")>=48) editor else point(state,"desk")
            if (!strip.getBoolean("safe")) break
            val x = strip.getInt("x")
            val from = strip.getDouble("y1").toInt()-4
            val to = maxOf(strip.getDouble("y0").toInt()+4,from-130)
            if (from-to < 24) break
            check(shell("input touchscreen swipe $x $from $x $to 440").isBlank())
            SystemClock.sleep(650)
            state=observe("after swipe " + (attempt+1))
            body=point(state,"body")
        }
        pass("note surface: final candidate",body)
        check(body.getBoolean("safe") && body.getBoolean("bodyHit")) {"No physically visible note body tap area"}
        check(state.getJSONObject("dom").getString("focus")=="notiz-titel") {"Note title lost focus before the tap"}
        raw("window.noteProbeTap=null")
        injectTouch(body.getInt("x").toFloat(),body.getInt("y").toFloat())
        SystemClock.sleep(350)
        val tapped=JSONObject(value("({focus:document.activeElement.id,touch:window.noteProbeTap})"))
        pass("actual body tap",tapped)
        check(tapped.optJSONObject("touch")?.optBoolean("body") == true && tapped.getString("focus") == "notiz-text") {
            "Physical tap failed to focus the note body"
        }
        sendStringSync("BodyProbe")
        saved()
        val stored = requireNotNull(vault().read()).getJSONObject("data").getJSONArray("notizen")
        val row = (0 until stored.length()).map(stored::getJSONObject).single { it.getString("id")==fixture.getString("id") }
        val text = row.getString("text")
        check(row.getString("titel")==title && text.contains("BodyProbe") && text.replaceFirst("BodyProbe","")==originalBody)
        pass("trusted focus then native keys and independent fields after SaveACK",true)
        val receipt = File(targetContext.filesDir, "note-layout-reopen.json")
        check(receipt.createNewFile()) {"Compact fixture receipt already exists"}
        receipt.writeText(JSONObject().put("id",row.getString("id")).put("titel",title)
            .put("text",text).put("pid",android.os.Process.myPid()).toString())
    }

    private fun noteLayoutReopen() {
        check(android.os.Build.VERSION.SDK_INT == 35 && targetContext.packageName.endsWith(".tablet.beta"))
        val receipt = File(targetContext.filesDir, "note-layout-reopen.json")
        val expected = JSONObject(receipt.readText())
        val oldPid = expected.getInt("pid")
        val newPid = android.os.Process.myPid()
        check(oldPid > 0 && newPid != oldPid) {"Compact fixture did not reopen in a new process"}
        pass("cold reopen: process changed",JSONObject().put("before",oldPid).put("after",newPid))
        launch()
        val id = JSONObject.quote(expected.getString("id"))
        val title = expected.getString("titel")
        val text = expected.getString("text")
        val tab = "document.querySelector('button[data-fokus=\"register:notizen\"]')"
        check(value("!!$tab") == "true") {"Notes register button missing"}
        raw("$tab.click()")
        val rows = "Array.from(document.querySelectorAll('[data-notiz-id]')).filter(n=>n.dataset.notizId===$id)"
        waitFor("saved compact note page button") {value("$rows.length===1 && !!$rows[0].querySelector('button.zeilen-aktion')") == "true"}
        raw("$rows[0].querySelector('button.zeilen-aktion').click()")
        waitFor("compact note row selected") {value("$rows[0]?.querySelector('button.zeilen-aktion')?.getAttribute('aria-current')==='true'") == "true"}
        val values = JSONObject(value("({title:document.querySelector('#notiz-titel').value,body:document.querySelector('#notiz-text').innerText})"))
        check(values.getString("title")==title && values.getString("body")==text) {"Reopened editor differs from compact fixture"}
        pass("cold reopen: same note ID and exact editor values",true)
        val notes = requireNotNull(vault().read()).getJSONObject("data").getJSONArray("notizen")
        val row = (0 until notes.length()).map(notes::getJSONObject).single {it.getString("id")==expected.getString("id")}
        check(row.getString("titel")==title && row.getString("text")==text) {"Reopened vault differs from compact fixture"}
        pass("cold reopen: exact vault values",true)
        check(receipt.delete())
    }

    private fun basics() {
        launch(); pass("real AssetLoader/WebMessage initialization")
        scenario("NativeScenario.calendar()"); saved(); pass("calendar editor to encrypted native store")
        scenario("NativeScenario.task('Synthetic native task','2030-05-10','11:00',1,true)"); saved(); pass("task editor early+due to native store")
        scenario("NativeScenario.contact()"); saved(); pass("contact editor to native store")
        scenario("NativeScenario.note()"); saved(); pass("note editor to native store")
        scenario("NativeScenario.custom()"); saved(); pass("custom designer and time editor to native store")
        checkLayout()
        raw("OrganizerTest.wechsel('notizen')"); SystemClock.sleep(300)
        tapExpression("document.querySelector('#notiz-titel')")
        waitFor("actual touch focuses note title",10) {value("document.activeElement===document.querySelector('#notiz-titel')")=="true"}
        sendKeySync(KeyEvent(KeyEvent.ACTION_DOWN,KeyEvent.KEYCODE_MOVE_END)); sendKeySync(KeyEvent(KeyEvent.ACTION_UP,KeyEvent.KEYCODE_MOVE_END))
        sendStringSync(" Keyboard"); SystemClock.sleep(300); saved()
        check(data().getJSONArray("notizen").toString().contains("Keyboard")); pass("hardware key input into real WebView note")
        assertPersisted()
        if(options.getString("fixture")=="capture") prepareNavigationFixture()
    }

    private fun systemPermissions(revoked: Boolean) {
        launch()
        val contacts = android.Manifest.permission.READ_CONTACTS
        val calendar = android.Manifest.permission.READ_CALENDAR
        fun granted(permission: String) =
            targetContext.checkSelfPermission(permission) == android.content.pm.PackageManager.PERMISSION_GRANTED
        fun policy(contactsAllowed: Boolean, calendarAllowed: Boolean) {
            check(granted(contacts) == contactsAllowed && granted(calendar) == calendarAllowed)
            check(!granted(android.Manifest.permission.WRITE_CONTACTS) && !granted(android.Manifest.permission.WRITE_CALENDAR))
            waitFor("WebView source permissions $contactsAllowed/$calendarAllowed", 12) {
                value("""
                    (()=> {
                        const contacts = document.getElementById('tablet-system-source-contacts');
                        const events = document.getElementById('tablet-system-source-events');
                        const refresh = document.getElementById('tablet-system-refresh');
                        return !!contacts && !!events && !!refresh && !refresh.disabled &&
                            contacts.disabled === ${!contactsAllowed} && events.disabled === ${!calendarAllowed} &&
                            (${contactsAllowed} || contacts.options.length === 1);
                    })()
                """.trimIndent()) == "true"
            }
        }
        fun consent(kind: String, allow: Boolean) {
            // Exercise the production button and bridge; trusted gesture
            // delivery is measured independently by the navigation suite.
            raw("document.getElementById('tablet-system-access-$kind').click()")
            val id = if (allow) "permission_allow_button" else "permission_deny_button"
            var action: AccessibilityNodeInfo? = null
            waitFor("Android permission controller $id", 12) {
                action = nodes().firstOrNull {
                    val authority = it.packageName?.toString().orEmpty()
                    // The Google variant runs the AOSP resources under a
                    // different application ID.
                    authority in setOf("com.android.permissioncontroller", "com.google.android.permissioncontroller") &&
                        it.isVisibleToUser && it.viewIdResourceName == "com.android.permissioncontroller:id/$id"
                }
                action != null
            }
            check(action!!.performAction(AccessibilityNodeInfo.ACTION_CLICK))
            waitFor("Android permission controller returned to Tablet", 12) {
                uiAutomation.rootInActiveWindow?.packageName?.toString() == targetContext.packageName
            }
        }

        raw("OrganizerTest.oeffneEinstellungen(); document.getElementById('einst-tab-sync').click()")
        if (revoked) {
            policy(contactsAllowed = false, calendarAllowed = true)
            val saved = File(out.parentFile, "permission-note.json")
            val expected = JSONObject(saved.readText())
            val id = JSONObject.quote(expected.getString("id"))
            val actual = JSONObject(value("OrganizerTest.daten().notizen.find(note=>note.id===$id)"))
            check(actual.getString("titel") == expected.getString("titel") && actual.getString("text") == expected.getString("text"))
            pass("Contact revocation leaves Calendar and the saved local note intact")
            return
        }

        policy(contactsAllowed = false, calendarAllowed = false)
        consent("contacts", allow = false)
        policy(contactsAllowed = false, calendarAllowed = false)
        pass("Real Android contact denial keeps both source lists closed")
        consent("contacts", allow = true)
        policy(contactsAllowed = true, calendarAllowed = false)
        pass("Contact permission opens only the contact source list")
        consent("events", allow = true)
        policy(contactsAllowed = true, calendarAllowed = true)
        pass("Calendar permission is a separate native dialog")
        raw("OrganizerTest.schliesseEinstellungen()")
        scenario("NativeScenario.note()")
        saved()
        File(out.parentFile, "permission-note.json").writeText(
            data().getJSONArray("notizen").getJSONObject(0).toString())
        pass("Local note saved with both independent READ choices")
    }
    private fun revokeDuringContactRead() {
        val context = targetContext
        val contact = android.Manifest.permission.READ_CONTACTS
        val write = android.Manifest.permission.WRITE_CONTACTS
        fun granted(permission: String) =
            context.checkSelfPermission(permission) == android.content.pm.PackageManager.PERMISSION_GRANTED
        check(android.os.Build.VERSION.SDK_INT == 35 && granted(contact))
        check(granted(android.Manifest.permission.READ_CALENDAR) && !granted(write) &&
            !granted(android.Manifest.permission.WRITE_CALENDAR))
        val raw = android.provider.ContactsContract.RawContacts.CONTENT_URI
        uiAutomation.adoptShellPermissionIdentity(write)
        try {
            // This synthetic row lives only in the fresh owned guest.
            checkNotNull(context.contentResolver.insert(raw, android.content.ContentValues()))
        } finally {
            uiAutomation.dropShellPermissionIdentity()
        }
        check(!granted(write))
        val kind = SystemSourcePolicy.Kind.CONTACTS
        val sources = AndroidSystemSources.Control().use {
            AndroidSystemSources(context).status(it, listOf(kind)).getValue(kind)
        }
        check(sources.state == "authorized")
        val source = SystemSourcePolicy.uid(kind, "contacts",
            android.provider.ContactsContract.RawContacts.getLocalAccountType(context),
            android.provider.ContactsContract.RawContacts.getLocalAccountName(context), null)
        check(sources.sources.orEmpty().any { it.uid == source })
        val request = SystemImportRequest(kind, source, "native-active-contact-read", "synthetic", "synthetic")
        val hash = context.assets.open("projection.json").bufferedReader().use {
            JSONObject(it.readText()).getString("sourceHash")
        }
        AndroidSystemSources.Control().use { control ->
            AndroidSystemRecords(context, contactCursorOpened = {
                check(granted(contact) && !granted(write))
                // The production query returned its real cursor and owns it here.
                // No row has yet reached the import caller.
                sendStatus(1, Bundle().apply {
                    putString("stream", "NATIVE_CONTACT_CURSOR_OPEN pid=${android.os.Process.myPid()} sourceHash=$hash\n")
                })
                val command = "pm revoke ${context.packageName} $contact"
                android.os.ParcelFileDescriptor.AutoCloseInputStream(uiAutomation.executeShellCommand(command)).use {
                    check(it.readBytes().isEmpty()) { "Native permission revocation reported output" }
                }
                // A live cursor alone must never satisfy the proof. Android
                // must end this process before the native import can return.
                android.os.SystemClock.sleep(5000)
                error("The app survived its own runtime permission revocation")
            }).read(request, control) { check(granted(contact) && !granted(write)) }
        }
        error("Contact import returned despite the active revocation probe")
    }

    private fun prepareNavigationFixture() {
        // Stress fixture retains actual editor structure; replace only this test's own series.
        val fixture=File(targetContext.getExternalFilesDir(null),"input-ab-fixture.json")
        if(options.getString("fixture")=="restore") {
            check(fixture.isFile) {"A/B fixture was not captured by basics"}
            scenario("NativeScenario.navigationFixture(JSON.parse(${JSONObject.quote(fixture.readText())}))")
        } else {
            scenario("NativeScenario.navigationFixture()")
            if(options.getString("fixture")=="capture") fixture.writeText(value("OrganizerTest.daten()"))
        }
        val fixtureText=value("OrganizerTest.daten()")
        if(options.getString("fixture")=="restore") check(fixtureText==fixture.readText()) {"A/B data fixture differs"}
        File(out,"fixture.json").writeText(fixtureText)
        raw("OrganizerTest.wechsel('kalender')")
        waitFor("fixture begins on Calendar") {value("OrganizerTest.zustand().sektion")==JSONObject.quote("kalender")}
        try {
            waitFor("17 real old-series occurrences and indexed worker results") {value("NativeScenario.recurrenceProof().active")=="true"}
        } catch (failure: IllegalStateException) {
            error("Recurrence fixture was not active: "+value("NativeScenario.recurrenceProof()"))
        }
        val recurrence=JSONObject(value("NativeScenario.recurrenceProof()"))
        check(recurrence.getBoolean("workerAvailable") && recurrence.getBoolean("workerActive") && recurrence.getInt("workerSeriesReady")==17) {"Real recurrence worker missing: $recurrence"}
        saved()
        pass("17 old recurrence series indexed with real dated occurrences",recurrence)
    }
    private fun phase(name:String) {
        val line="PHASE $name"
        android.util.Log.i("TabletNativeTest",line)
        sendStatus(1,Bundle().apply {putString("stream",line+"\n")})
    }
    private fun navigation() {
        phase("navigation-fixture-start")
        prepareNavigationFixture()
        phase("navigation-fixture-ready")
        connectInputProbe()
        phase("native-touch-probe-connected")
        val durations=JSONArray(); val labels=listOf("Planner","Tasks","Contacts","Notes","Calendar","Anniversaries","Health","Tablet custom")
        for(i in 0 until 40) {
            val label=labels[i%labels.size]; val started=SystemClock.elapsedRealtime()
            val section=mapOf("Planner" to "planer","Tasks" to "aufgaben","Contacts" to "adressen","Notes" to "notizen","Calendar" to "kalender",
                "Anniversaries" to "jahrestage","Health" to "gesundheit","Tablet custom" to "custom").getValue(label)
            ackLatch=CountDownLatch(1); incomingAck=null; expectedStep=i+1
            val prepared=prepareTouch(i+1,label,section)
            val preparedAt=SystemClock.elapsedRealtime()
            injectTouch(prepared.getDouble("screenX").toFloat(),prepared.getDouble("screenY").toFloat())
            val returnedAt=SystemClock.elapsedRealtime()
            check(ackLatch.await(10,TimeUnit.SECONDS)) {
                val diagnostic=touchFailureDiagnostics()
                sendStatus(1,Bundle().apply {putString("stream","TOUCH_TIMEOUT_DIAGNOSTICS $diagnostic\n")})
                "Timeout: trusted touch acknowledgement $section; technicalState=$diagnostic"
            }
            val acknowledgedAt=SystemClock.elapsedRealtime()
            val ack=requireNotNull(incomingAck)
            check(ack.optString("kind")=="ack" && ack.optBoolean("trusted") &&
                ack.getString("token")==inputToken && ack.getString("documentId")==inputDocument && ack.getInt("step")==i+1 &&
                ack.getString("label")==label && ack.getString("section")==section &&
                ack.getInt("node")==prepared.getInt("node") && ack.getString("before")!=section &&
                ack.getString("sourceHash")==prepared.getString("sourceHash") &&
                ack.getDouble("armedAt")==prepared.getDouble("armedAt") && ack.getInt("clockPrecisionMs")==1) {"Invalid touch acknowledgement: $ack"}
            val epoch=lastIssuedTouch.first().event.downTime
            val receipts=synchronized(nativeMotion) {
                nativeMotion.filter {it[2].toLong()==epoch}.map {
                    NativeGestureBinding.Receipt(it[0].toInt(),it[1].toLong(),it[2].toLong(),it[3].toLong(),
                        it[6],it[7],it[8].toInt(),it[9].toInt())
                }
            }
            val verifiedOffset=NativeGestureBinding.verify(prepared.getLong("nativeEvaluationStart"),prepared.getLong("nativeArmedUptime"),
                previousNativeDownTime,lastIssuedTouch,receipts,prepared.getDouble("screenX"),prepared.getDouble("screenY"),
                NativeGestureBinding.Browser(ack.getDouble("armedAt"),ack.getDouble("downStamp"),ack.getDouble("upStamp")),nativeDomOffset)
            if(nativeDomOffset==null) nativeDomOffset=verifiedOffset
            previousNativeDownTime=epoch
            ack.put("nativeGestureVerified",true).put("nativeDownTime",epoch).put("nativeDomOffset",verifiedOffset)
            if(section=="planer") check(ack.getInt("pendingJobs")==0) {"Planner has pending jobs"}
            val total=SystemClock.elapsedRealtime()-started
            durations.put(total)
            navigationProof.put(JSONObject().put("target",prepared).put("injection",lastTouchTiming)
                .put("ack",ack).put("prepareMs",preparedAt-started).put("ackWaitMs",acknowledgedAt-returnedAt)
                .put("totalMs",total))
            android.util.Log.i("TabletNativeTest","TOUCH_ACK "+JSONObject(ack.toString()).apply {remove("token")}.toString())
            val downCallMs=lastIssuedTouch.firstOrNull()?.let {it.returnedAt-it.callAt} ?: -1L
            val upCallMs=lastIssuedTouch.lastOrNull()?.let {it.returnedAt-it.callAt} ?: -1L
            val pairMs=if(lastIssuedTouch.size==2) lastIssuedTouch.last().event.eventTime-lastIssuedTouch.first().event.eventTime else -1L
            phase("trusted-tab-switch-${i+1} prepareMs=${preparedAt-started} injectionMs=${returnedAt-preparedAt} " +
                "ackWaitMs=${acknowledgedAt-returnedAt} totalMs=$total downCallMs=$downCallMs upCallMs=$upCallMs pairMs=$pairMs " +
                "prepareEvaluations=${prepared.getInt("evaluations")} uiQueueMs=${prepared.getLong("uiQueueMs")} callbackMs=${prepared.getLong("evaluationCallbackMs")} browserPrepareMs=${prepared.optDouble("asyncPrepareMs",-1.0)}")
        }
        pass("40 real touchscreen tab switches with 17 old series",durations)
        saved()
    }

    private fun connectInputProbe() {
        val source=JSONObject(targetContext.assets.open("projection.json").bufferedReader().readText()).getString("sourceHash")
        inputSource=source
        raw("NativeTouchProbe.connect(${JSONObject.quote(inputToken)},${JSONObject.quote(source)})")
        val ready=CountDownLatch(1)
        activity.runOnUiThread {
            val ports=web.createWebMessageChannel(); inputPort=ports[0]
            ports[0].setWebMessageCallback(object:android.webkit.WebMessagePort.WebMessageCallback() {
                override fun onMessage(port:android.webkit.WebMessagePort,message:android.webkit.WebMessage) {
                    val row=try {JSONObject(message.data ?: "{}")} catch(_:Exception) {return}
                    if(row.optString("token")!=inputToken) return
                    if(row.optString("kind")=="ready" && row.optString("sourceHash")==source) {
                        inputDocument=row.getString("documentId"); ready.countDown()
                    } else if(row.optString("documentId")==inputDocument && row.optInt("step")==expectedStep && row.optString("sourceHash")==inputSource) {
                        when(row.optString("kind")) {
                            "prepared", "prepareError" -> {incomingPreparation=row; preparationReplyAt=SystemClock.elapsedRealtime(); preparationReplyUptime=SystemClock.uptimeMillis(); preparationLatch.countDown()}
                            "ack", "error" -> {incomingAck=row; ackLatch.countDown()}
                        }
                    }
                }
            })
            web.postWebMessage(android.webkit.WebMessage(inputToken,arrayOf(ports[1])),android.net.Uri.parse(MainActivity.ORIGIN))
        }
        check(ready.await(5,TimeUnit.SECONDS)) {"Test-only WebMessagePort handshake failed"}
    }

    private fun touchFailureDiagnostics():String {
        val done=CountDownLatch(1); val result=AtomicReference<String?>(null)
        activity.runOnUiThread {
            try {web.evaluateJavascript("NativeTouchProbe.failure()") {value -> result.set(value); done.countDown()}}
            catch (failure:Exception) {result.set(JSONObject().put("diagnosticError",failure.javaClass.simpleName).toString()); done.countDown()}
        }
        done.await(2500,TimeUnit.MILLISECONDS)
        val snapshot=JSONObject()
        try {snapshot.put("web",JSONObject(result.get() ?: "{\"diagnosticTimeout\":true}"))}
        catch (_:Exception) {snapshot.put("webDiagnosticInvalid",true)}
        synchronized(nativeMotion) {snapshot.put("nativeMotion",JSONArray(nativeMotion.toList().takeLast(8).map {JSONArray(it.toList())}))}
        snapshot.put("injection",lastTouchTiming)
        return snapshot.toString().take(5000)
    }
    private fun prepareTouch(step:Int,label:String,section:String):JSONObject {
        val location=IntArray(2); var density=1f; var uiAt=0L
        var nativeEvaluationStart=0L; var nativeArmedUptime=0L
        val started=SystemClock.elapsedRealtime()
        preparationLatch=CountDownLatch(1); incomingPreparation=null; preparationReplyAt=0; preparationReplyUptime=0
        activity.runOnUiThread {
            uiAt=SystemClock.elapsedRealtime()
            web.getLocationOnScreen(location); density=web.resources.displayMetrics.density
            nativeEvaluationStart=SystemClock.uptimeMillis()
            val budget=5000-(uiAt-started)
            if(budget<=0) {
                incomingPreparation=JSONObject().put("error","Native UI readiness queue exceeded five seconds")
                preparationReplyAt=SystemClock.elapsedRealtime(); preparationLatch.countDown()
            } else {
                val request=JSONObject().put("kind","prepare").put("step",step).put("label",label).put("section",section)
                    .put("token",inputToken).put("documentId",inputDocument).put("sourceHash",inputSource).put("budgetMs",budget)
                try {requireNotNull(inputPort).postMessage(android.webkit.WebMessage(request.toString()))}
                catch (failure:Exception) {
                    incomingPreparation=JSONObject().put("error","Preparation port unavailable: "+failure.javaClass.simpleName)
                    preparationReplyAt=SystemClock.elapsedRealtime(); preparationLatch.countDown()
                }
            }
        }
        check(preparationLatch.await(5,TimeUnit.SECONDS)) {"Stable unobscured touch target readiness timed out"}
        nativeArmedUptime=preparationReplyUptime
        val prepared=requireNotNull(incomingPreparation)
        check(!prepared.has("error")) {prepared.optString("error")}
        check(prepared.optBoolean("ready") && prepared.getString("kind")=="prepared") {"Missing prepared target"}
        check(prepared.getString("documentId")==inputDocument && prepared.getString("sourceHash")==inputSource &&
            prepared.getInt("step")==step && prepared.getString("label")==label && prepared.getString("section")==section) {"Wrong prepared target identity"}
        check(prepared.getInt("stableFrames")==2) {"Touch target has not crossed two stable rendering frames"}
        check(prepared.getDouble("pageScale")==1.0 && prepared.getDouble("viewportX")==0.0 && prepared.getDouble("viewportY")==0.0) {"Unverified zoom conversion"}
        check(preparationReplyAt-started<=5000) {"Stable target readiness exceeded five seconds"}
        prepared.put("originX",location[0]).put("originY",location[1]).put("density",density)
            .put("nativeEvaluationStart",nativeEvaluationStart).put("nativeArmedUptime",nativeArmedUptime)
            .put("evaluations",0).put("uiQueueMs",uiAt-started)
            .put("evaluationCallbackMs",preparationReplyAt-uiAt).put("transport","bound-message-port")
            .put("screenX",location[0]+prepared.getDouble("x")*density)
            .put("screenY",location[1]+prepared.getDouble("y")*density)
        return prepared
    }
    private fun assertPersisted() {
        val state=vault().read() ?: error("Missing native vault")
        val d=state.getJSONObject("data")
        check(d.getJSONArray("termine").toString().contains("Synthetic native calendar"))
        check(d.getJSONArray("aufgaben").toString().contains("Synthetic native task"))
        check(d.getJSONArray("kontakte").toString().contains("Tablet"))
        check(d.getJSONArray("notizen").toString().contains("Keyboard"))
        check(d.getJSONObject("customOrganizer").toString().contains("12:35"))
        val encrypted=File(targetContext.noBackupFilesDir,"tablet-vault.enc").readBytes()
        check(!String(encrypted).contains("Synthetic native")); check(!String(encrypted).contains("Private synthetic"))
        val key=KeyStore.getInstance("AndroidKeyStore").apply {load(null)}.getKey("magnolie-organizer-tablet-beta-vault-v1",null) as SecretKey
        check(key.encoded==null)
        pass("real non-exportable Android Keystore key and encrypted profile restart",JSONObject().put("ciphertextBytes",encrypted.size).put("calendars",d.getJSONArray("termine").length()))
    }
    private fun documentControl(name:String,text:String?=null,delete:Boolean=false):ByteArray {
        val done=CountDownLatch(1); var bytes:ByteArray?=null
        val intent=Intent().setComponent(android.content.ComponentName(context.packageName,SyntheticDocumentControl::class.java.name))
            .addFlags(Intent.FLAG_INCLUDE_STOPPED_PACKAGES or Intent.FLAG_RECEIVER_FOREGROUND)
            .putExtra("name",name).putExtra("delete",delete)
        if(text!=null) intent.putExtra("text",text)
        targetContext.sendOrderedBroadcast(intent,null,object:android.content.BroadcastReceiver() {
            override fun onReceive(c:android.content.Context,i:Intent) {
                if(resultCode==Activity.RESULT_OK) bytes=getResultExtras(false)?.getByteArray("bytes")
                done.countDown()
            }
        },null,Activity.RESULT_CANCELED,null,null)
        check(done.await(20,TimeUnit.SECONDS)) {"Synthetic provider fixture control timed out"}
        return requireNotNull(bytes) {"Synthetic fixture control failed"}
    }
    private fun seedDocument(name:String,text:String) {documentControl(name,text)}
    private fun selectProvider() {
        val label="Tablet Beta Test Documents"
        fun documentsNode(node:AccessibilityNodeInfo)=node.isVisibleToUser && node.packageName?.toString() in setOf("com.android.documentsui","com.google.android.documentsui")
        fun rootRowTarget(node:AccessibilityNodeInfo):AccessibilityNodeInfo? {
            var cursor:AccessibilityNodeInfo?=node; var clickable:AccessibilityNodeInfo?=null
            while(cursor!=null) {
                if(clickable==null && cursor.isClickable && cursor.isEnabled && cursor.isVisibleToUser) clickable=cursor
                if(cursor.viewIdResourceName?.endsWith(":id/roots_list")==true) return clickable
                cursor=cursor.parent
            }
            return null
        }
        var drawerRequested=false; var rootRequested=false
        waitFor("selected synthetic DocumentsUI provider root",15) {
            val snapshot=nodes().filter(::documentsNode)
            val target=snapshot.asSequence().filter {it.text?.toString()==label}.mapNotNull(::rootRowTarget).firstOrNull()
            val state=NativeDocumentProviderState(
                snapshot.any {it.text?.toString()==label && it.viewIdResourceName?.endsWith(":id/breadcrumb_text")==true},
                snapshot.any {it.viewIdResourceName?.endsWith(":id/roots_list")==true},target!=null)
            when(state.action()) {
                NativeDocumentProviderState.Action.ALREADY_SELECTED -> true
                NativeDocumentProviderState.Action.SELECT_ROOT -> {
                    if(!rootRequested) {
                        check(target!!.performAction(AccessibilityNodeInfo.ACTION_CLICK)) {"Cannot select synthetic provider root row"}
                        rootRequested=true
                    }
                    false
                }
                NativeDocumentProviderState.Action.OPEN_ROOTS -> {
                    if(!drawerRequested && !rootRequested) {
                        val menu=snapshot.firstOrNull {it.isClickable && it.isEnabled && it.contentDescription?.toString() in listOf("Show roots","Open navigation drawer","Show navigation drawer")}
                        if(menu!=null) {
                            check(menu.performAction(AccessibilityNodeInfo.ACTION_CLICK)) {"Cannot open DocumentsUI roots drawer"}
                            drawerRequested=true
                        }
                    }
                    false
                }
                NativeDocumentProviderState.Action.WAIT_FOR_ROOT -> false
            }
        }
    }
    private fun confirmDocumentDestination(name:String) {
        var control:AccessibilityNodeInfo?=null
        waitFor("owned DocumentsUI destination Save control",15) {
            val snapshot=nodes().filter {it.isVisibleToUser && it.packageName?.toString() in setOf("com.android.documentsui","com.google.android.documentsui")}
            val expectedRoot=snapshot.any {it.viewIdResourceName?.endsWith(":id/breadcrumb_text")==true && it.text?.toString()=="Tablet Beta Test Documents"}
            val expectedName=snapshot.any {it.className?.toString()=="android.widget.EditText" && it.viewIdResourceName=="android:id/title" && it.text?.toString()==name}
            control=if(expectedRoot && expectedName) snapshot.filter {
                NativeDocumentProviderControls.isSaveButton(it.packageName?.toString(),it.viewIdResourceName,it.className?.toString(),it.isVisibleToUser,it.isEnabled,it.isClickable)
            }.singleOrNull() else null
            control!=null
        }
        check(control!!.performAction(AccessibilityNodeInfo.ACTION_CLICK)) {"Cannot confirm owned DocumentsUI destination"}
    }
    private fun importFile(name:String) {
        raw("Tablet.action('tablet_import')")
        waitFor("Android DocumentsUI") {nodes().any {it.packageName?.toString()?.contains("documentsui")==true}}
        selectProvider(); clickNode(name)
        waitFor("native restore confirmation") {nodes().any {it.text?.toString()?.contains("current data will be backed up")==true}}
    }
    private fun calendarComparable(value:Any?):Any? = when(value) {
        null,JSONObject.NULL -> null
        is JSONObject -> value.keys().asSequence().toList().sorted().associateWith {calendarComparable(value.get(it))}
        is JSONArray -> (0 until value.length()).map {calendarComparable(value.get(it))}
        is Number -> value.toDouble()
        else -> value
    }
    private fun openCalendarPicker() {
        raw("Tablet.action('tablet_import','ics')")
        waitFor("calendar ACTION_OPEN_DOCUMENT") {nodes().any {it.packageName?.toString()?.contains("documentsui")==true}}
    }
    private fun calendarWatermarks() {
        launch()
        raw("""
            OrganizerTest.uebernehmeSetupAbsichten({setupSelections:{addressChanged:true, schoolHolidays:false,
                address:{firstName:'Synthetic', street:'Example 2', postalCode:'75001', city:'Paris', country:'FR'}}});
        """.trimIndent())
        saved()
        fun savedLocation() = vault().read()!!.getJSONObject("data").getJSONObject("einstellungen").getJSONObject("ort")
        check(savedLocation().optString("land") == "FR" && savedLocation().optString("motivLand").isEmpty())
        reloadVerified()
        val choice = scenario("""
            (async () => {
                const organizer = OrganizerTest;
                organizer.zustand().kalender.tag = '2027-05-01';
                await organizer.wechsel('aufgaben');
                await organizer.wechsel('kalender');
                const cell = document.querySelector('.wo-tag[data-appearance-date="2027-05-01"]');
                if (!cell || cell.querySelector('[data-appearance-watermark]')) throw new Error('Address authorized a motif');
                organizer.oeffneEinstellungen();
                document.querySelector('#einst-tab-ort').click();
                document.querySelector('#ort-motiv-bestaetigen').click();
                return {country:organizer.daten().einstellungen.ort.motivLand};
            })()
        """.trimIndent())
        check(choice.getString("country") == "FR")
        saved()
        check(savedLocation().getString("motivLand") == "FR")
        reloadVerified()
        val proof = scenario("""
            (async () => {
                const organizer = OrganizerTest;
                const holidays = JSON.stringify(organizer.daten().feiertage);
                organizer.oeffneEinstellungen();
                document.querySelector('#einst-tab-ort').click();
                function locationChoice(selector, property, choice) {
                    const input = document.querySelector(selector);
                    input[property] = choice;
                    input.dispatchEvent(new Event('change', {bubbles: true}));
                }
                const cases = [];
                function check(date, expected, parts = [], bucket = cases) {
                    const cell = document.querySelector('.wo-tag[data-appearance-date="' + date + '"]');
                    if (!cell) throw new Error('Missing week cell for ' + date);
                    const motifs = [...cell.querySelectorAll('[data-appearance-watermark]')];
                    const svg = motifs[0];
                    if (motifs.length !== (expected ? 1 : 0) ||
                        (svg?.dataset.appearanceWatermark ?? null) !== expected) {
                        throw new Error('Unexpected watermark for ' + date + ': ' + svg?.dataset.appearanceWatermark);
                    }
                    if (svg) {
                        const rect = svg.getBoundingClientRect();
                        const style = getComputedStyle(svg);
                        if (rect.width <= 0 || rect.height <= 0 || Number(style.opacity) <= 0 ||
                            style.visibility !== 'visible' || svg.getAttribute('aria-hidden') !== 'true') {
                            throw new Error('Invisible or accessible decoration for ' + date);
                        }
                        for (const name of parts) {
                            const part = svg.querySelector('[data-motif-part="' + name + '"]');
                            if (!part || part.getTotalLength() <= 0) throw new Error('Missing path: ' + name);
                        }
                    }
                    bucket.push({country: organizer.daten().einstellungen.ort.motivLand || '', date, motif: expected, parts});
                }
                const memorialParts = ['grave-lantern', 'flame', 'lantern-glass', 'flower-stems', 'memorial-flowers'];
                const muguetParts = ['flower-stem', 'bell-flowers', 'leaves', 'ribbon'];
                if (organizer.daten().einstellungen.ort.motivLand !== 'FR') throw new Error('Saved calendar country was lost');
                organizer.zustand().kalender.tag = '2027-05-01';
                await organizer.wechsel('aufgaben');
                await organizer.wechsel('kalender');
                check('2027-05-01', 'may-lily-of-the-valley', muguetParts);
                // Independent fixed fixtures from contracts/appearance-v1.md,
                // not expectations generated by MagnolieAppearance itself.
                const nationalDays = [
                    ['DE','2027-10-03','unity-gate'], ['AT','2027-10-26','neutrality-parliament'],
                    ['CH','2027-08-01','swiss-lantern'], ['FR','2027-07-14','french-rosette'],
                    ['NL','2025-04-26','kings-crown'], ['BE','2027-07-21','belgian-banner'],
                    ['LU','2027-06-23','luxembourg-concert'], ['IT','2027-06-02','italian-ballot'],
                    ['PL','2027-11-11','polish-banner'], ['LI','2027-08-15','liechtenstein-lights'],
                    ['CZ','2027-10-28','czech-proclamation'], ['ES','2027-10-12','spanish-ribbon']
                ];
                const nationalBoundaries = [
                    ['DE','1989-10-03',null], ['DE','1990-10-03','unity-gate'],
                    ['AT','1964-10-26',null], ['AT','1965-10-26','neutrality-parliament'],
                    ['CH','1993-08-01',null], ['CH','1994-08-01','swiss-lantern'],
                    ['FR','1879-07-14',null], ['FR','1880-07-14','french-rosette'],
                    ['BE','1889-07-21',null], ['BE','1890-07-21','belgian-banner'],
                    ['LU','1963-06-23',null], ['LU','1964-06-23','luxembourg-concert'],
                    ['LI','1939-08-15',null], ['LI','1940-08-15','liechtenstein-lights'],
                    ['CZ','1992-10-28',null], ['CZ','1993-10-28','czech-proclamation'],
                    ['ES','1981-10-12',null], ['ES','1982-10-12','spanish-ribbon'],
                    ['NL','2013-04-27',null], ['NL','2014-04-26','kings-crown'],
                    ['NL','2014-04-27',null], ['NL','2026-04-26',null], ['NL','2026-04-27','kings-crown'],
                    ['IT','1946-06-02',null], ['IT','1947-06-02','italian-ballot'], ['IT','1948-06-02','italian-ballot'],
                    ['IT','1976-06-02','italian-ballot'], ['IT','1977-06-02',null], ['IT','1977-06-05','italian-ballot'],
                    ['IT','1986-06-01',null], ['IT','1986-06-02','italian-ballot'], ['IT','1987-06-07','italian-ballot'],
                    ['IT','2000-06-02',null], ['IT','2000-06-04','italian-ballot'],
                    ['IT','2001-06-02','italian-ballot'], ['IT','2001-06-03',null],
                    ['PL','1936-11-11',null], ['PL','1937-11-11','polish-banner'], ['PL','1938-11-11','polish-banner'],
                    ['PL','1939-11-11',null], ['PL','1988-11-11',null], ['PL','1989-11-11','polish-banner']
                ];
                const nationalCases = [];
                async function checkNational(country, date, expected) {
                    organizer.oeffneEinstellungen();
                    document.querySelector('#einst-tab-ort').click();
                    locationChoice('#ort-land', 'value', country);
                    document.querySelector('#einstellungen-zu').click();
                    if (!document.querySelector('#einstellungen-schleier').classList.contains('verborgen'))
                        throw new Error('Settings still obscure the national calendar');
                    organizer.zustand().kalender.tag = date;
                    await organizer.wechsel('aufgaben');
                    await organizer.wechsel('kalender');
                    const cell = document.querySelector('.wo-tag[data-appearance-date="' + date + '"]');
                    if (!cell) throw new Error('Missing national calendar cell for ' + date);
                    cell.scrollIntoView({block: 'center', inline: 'nearest'});
                    check(date, expected, [], nationalCases);
                    if (expected) {
                        const svg = cell.querySelector('[data-appearance-watermark]');
                        const paths = [...svg.querySelectorAll('path')];
                        if (svg.getAttribute('focusable') !== 'false' || paths.length === 0 ||
                            paths.some(part => part.getTotalLength() <= 0)) {
                            throw new Error('Empty or focusable national SVG for ' + country + ' ' + date);
                        }
                        const rect = svg.getBoundingClientRect();
                        const top = document.elementFromPoint(rect.left + rect.width / 2, rect.top + rect.height / 2);
                        if (!top || !cell.contains(top)) throw new Error('National SVG is outside the viewport or obscured');
                    }
                }
                // One unchanged language for all countries also covers DE/AT/CH/LI.
                MagnolieI18n.setLocale('de');
                if (document.documentElement.lang !== 'de') throw new Error('Missing German catalog for national matrix');
                for (const [country, date, expected] of nationalDays) {
                    await checkNational(country, date, expected);
                    for (const offset of [-1, 1]) {
                        const neighbor = new Date(Date.parse(date + 'T12:00:00Z') + offset * 86400000).toISOString().slice(0, 10);
                        await checkNational(country, neighbor, null);
                    }
                    await checkNational(country === 'FR' ? 'DE' : 'FR', date, null);
                    await checkNational('', date, null);
                }
                for (const vector of nationalBoundaries) await checkNational(...vector);
                MagnolieI18n.setLocale('en');
                organizer.oeffneEinstellungen();
                document.querySelector('#einst-tab-ort').click();
                for (const [country, date, expected, parts] of [
                    ['NL', '1999-12-05', null],
                    ['NL', '2000-12-05', 'pakjesavond-shoe', ['shoe', 'gift', 'poem']],
                    ['NL', '2027-12-05', 'pakjesavond-shoe', ['shoe', 'gift', 'poem']],
                    ['NL', '2027-12-06', 'boots'],
                    ['BE', '2027-12-05', null],
                    ['PL', '1950-11-01', null],
                    ['PL', '1951-11-01', 'polish-memorial-lights', memorialParts],
                    ['PL', '2027-11-01', 'polish-memorial-lights', memorialParts],
                    ['PL', '2027-11-02', null],
                    ['PL', '2027-11-11', 'polish-banner'],
                    ['CZ', '2027-11-01', null],
                    ['FR', '2001-05-01', null],
                    ['FR', '2002-05-01', 'may-lily-of-the-valley', muguetParts],
                    ['FR', '2027-04-30', null],
                    ['FR', '2027-05-02', null],
                    ['BE', '2027-05-01', null],
                    ['DE', '2027-05-09', 'mother-rose', ['rose-bloom', 'heart']],
                    ['DE', '2027-05-06', 'father-handcart', ['wheels', 'drawbar']],
                    ['DE', '2027-06-01', 'childrens-candies', ['first-wrapped-candy', 'second-wrapped-candy', 'third-wrapped-candy']],
                    ['DE', '2027-09-20', 'childrens-candies'],
                    ['DE', '2027-02-14', 'valentine-hearts', ['first-heart', 'second-heart']],
                    ['DE', '1994-02-14', 'valentine-carnival', ['first-heart', 'second-heart', 'mask-outline']],
                    ['DE', '2027-11-20', null],
                    ['DE', '2027-04-30', null]
                ]) {
                    if (organizer.daten().einstellungen.ort.land !== country) {
                        locationChoice('#ort-land', 'value', country);
                    }
                    organizer.zustand().kalender.tag = date;
                    await organizer.wechsel('aufgaben');
                    await organizer.wechsel('kalender');
                    check(date, expected, parts);
                }
                locationChoice('#ort-region', 'value', 'DE-SN');
                check('2027-04-30', 'walpurgis-broom');
                locationChoice('#ort-alle-regionen', 'checked', true);
                check('2027-04-30', null);
                locationChoice('#ort-alle-regionen', 'checked', false);
                check('2027-04-30', null);
                locationChoice('#ort-region', 'value', 'DE-SN');
                check('2027-04-30', 'walpurgis-broom');
                const advent = [];
                for (const [country, date, candles, expected] of [
                    ['DE', '2026-11-29', 1, ['advent']],
                    ['DE', '2026-12-06', 2, ['advent', 'boots']],
                    ['DE', '2026-12-13', 3, ['advent']],
                    ['DE', '2026-12-20', 4, ['advent']],
                    ['AT', '2028-12-24', 4, ['advent', 'santa']],
                    ['FR', '2026-12-06', 0, ['boots']],
                    ['', '2026-12-06', 0, []]
                ]) {
                    locationChoice('#ort-land', 'value', country);
                    organizer.zustand().kalender.tag = date;
                    await organizer.wechsel('aufgaben');
                    await organizer.wechsel('kalender');
                    const cell = document.querySelector('.wo-tag[data-appearance-date="' + date + '"]');
                    const icons = [...cell.querySelectorAll('[data-appearance-watermark]')];
                    const flames = [...cell.querySelectorAll('[data-motif-part="advent-flame"]')];
                    if (String(icons.map(icon => icon.dataset.appearanceWatermark)) !== String(expected) ||
                        flames.length !== candles || flames.some(flame => flame.getTotalLength() <= 0))
                        throw new Error('Wrong Advent motifs for ' + country + ' ' + date);
                    let gap = null;
                    if (icons.length === 2) {
                        const left = icons[0].getBoundingClientRect(), right = icons[1].getBoundingClientRect();
                        gap = right.left - left.right;
                        const style = getComputedStyle(icons[0].ownerSVGElement);
                        if (left.width <= 0 || right.width <= 0 || gap <= 0 ||
                            Number(style.opacity) <= 0 || style.visibility !== 'visible')
                            throw new Error('Advent and the other motif overlap or are invisible on ' + date);
                    }
                    advent.push({country, date, candles, motifs: expected, gap});
                }
                if (JSON.stringify(organizer.daten().feiertage) !== holidays) throw new Error('Holiday records changed');
                return {cases, advent, nationalCases, nationalCountries: nationalDays.map(([country]) => country),
                    holidayRecordsUnchanged: true};
            })()
        """.trimIndent())
        check(proof.getJSONArray("cases").length() == 29)
        check(proof.getJSONArray("advent").length() == 7)
        check(proof.getJSONArray("nationalCases").length() == 102)
        check(proof.getJSONArray("nationalCountries").length() == 12)
        proof.put("addressAloneSuppressed", true).put("nativeConfirmedSelectionReopened", true)
        pass("native WebView week watermarks and calendar scope", proof)
        czechSchoolCalendar()
    }

    private fun czechSchoolCalendar() {
        val submitted = scenario("""
            (() => {
                const organizer = OrganizerTest;
                organizer.oeffneEinstellungen();
                document.querySelector('#einst-tab-ort').click();
                function change(selector, property, value) {
                    const input = document.querySelector(selector);
                    input[property] = value;
                    input.dispatchEvent(new Event('change', {bubbles: true}));
                }
                change('#ort-land', 'value', 'CZ');
                change('#ort-ferien', 'checked', true);
                if (document.querySelector('#ort-region')?.value !== '' ||
                    [...document.querySelector('#ort-region').options].filter(option => option.value).length !== 78)
                    throw new Error('Missing concrete Czech district choices');
                function reply(feiertage, abrufbereiche = []) {
                    const period = document.querySelector('#ort-jahre');
                    const choice = [...period.options].find(option => {
                        const [year, extra = '0'] = option.value.split('+').map(Number);
                        return year <= 2027 && 2027 <= year + Number(extra);
                    });
                    if (!choice) throw new Error('No 2027 school holiday period');
                    period.value = choice.value;
                    const bridge = window.webkit.messageHandlers.bridge;
                    const post = bridge.postMessage;
                    let request;
                    bridge.postMessage = text => {
                        const message = JSON.parse(text);
                        if (message.cmd === 'feiertage') request = message;
                        else post(text);
                    };
                    try { document.querySelector('#ort-abrufen').click(); }
                    finally { bridge.postMessage = post; }
                    if (request?.land !== 'CZ' || request.region !== '' || request.ferien !== true || !request.jahre.includes(2027))
                        throw new Error('Missing Czech country request: ' + JSON.stringify(request));
                    Tablet.receive({callback:'feiertageErgebnis', payload:{jahre:request.jahre, feiertage, abrufbereiche}});
                }
                const holiday = (name, von, bis, art, nationwide, region = '') =>
                    ({name, von, bis, art, nationwide, region, regions:region ? [region] : [], country:'CZ'});
                reply([holiday('Saved district', '2027-02-08', '2027-02-14', 'school-holiday', false, 'CZ-PR')]);
                const scope = art => ({country:'CZ', region:'', art, von:'2027-01-01', bis:'2027-12-31'});
                reply([
                    holiday('Incoming district', '2027-02-22', '2027-02-28', 'school-holiday', false, 'CZ-PR'),
                    holiday('Summer break', '2027-07-01', '2027-08-31', 'school-holiday', true),
                    holiday('National holiday', '2027-10-28', '2027-10-28', 'public-holiday', true)
                ], [scope('public-holiday'), scope('school-holiday')]);
                return {country:organizer.daten().einstellungen.ort.land};
            })()
        """.trimIndent())
        check(submitted.getString("country") == "CZ")
        saved()
        val stored = vault().read()!!.getJSONObject("data").getJSONArray("feiertage")
        val districts = (0 until stored.length()).map { stored.getJSONObject(it) }.filter { it.optString("country") == "CZ" &&
            it.optJSONArray("regions")?.optString(0) == "CZ-PR" }
        check(districts.isEmpty()) // Unproved live school rows never acquire managed-source authority.
        reloadVerified()
        val proof = scenario("""
            (() => {
                const organizer = OrganizerTest;
                organizer.oeffneEinstellungen();
                document.querySelector('#einst-tab-ort').click();
                const names = iso => organizer.feiertageAm(iso, true).map(entry => entry.name);
                return {country:organizer.daten().einstellungen.ort.land,
                    districtSelector:!!document.querySelector('#ort-region'),
                    unconfirmed:/School holiday coverage could not be confirmed for [^.]*\b2027\b/.test(document.querySelector('#ort-stand').textContent),
                    first:names('2027-02-08'), second:names('2027-02-22'),
                    summer:names('2027-07-01'), statutory:names('2027-10-28')};
            })()
        """.trimIndent())
        check(proof.getString("country") == "CZ" && proof.getBoolean("districtSelector") && proof.getBoolean("unconfirmed"))
        check(proof.getJSONArray("first").length() == 0 && proof.getJSONArray("second").length() == 0)
        check(proof.getJSONArray("summer").length() == 0 &&
            proof.getJSONArray("statutory").getString(0) == "National holiday")
        pass("native WebView Czech country offers exact districts and rejects unproved school responses",
            proof.put("savedDistrictRows", districts.size))
    }

    private fun calendarFiles() {
        val started=SystemClock.elapsedRealtime()
        launch(); saved()
        val beforeCancel=data()
        val beforeCancelSaved=vault().read()!!.getJSONObject("data")
        check(calendarComparable(beforeCancelSaved)==calendarComparable(SavedBookEpochExpectation.nativeBook(beforeCancel,beforeCancelSaved))) {"Initial calendar book differs from the saved book beyond empty epoch placeholders"}
        openCalendarPicker()
        sendKeyDownUpSync(KeyEvent.KEYCODE_BACK)
        waitFor("calendar picker cancellation ACK") {value("document.querySelector('#tablet-status').textContent.includes('Cancel')")=="true"}
        saved()
        check(calendarComparable(data())==calendarComparable(beforeCancel)) {"Cancelled calendar picker changed the book"}
        check(calendarComparable(vault().read()!!.getJSONObject("data"))==calendarComparable(beforeCancelSaved)) {"Cancelled calendar picker changed native saved data"}
        pass("calendar SAF cancellation leaves the entire canonical and saved book unchanged")

        val fixture=NativeCalendarFileFixture(java.util.UUID.randomUUID().toString().take(8))
        val eventUid=fixture.eventUid;val taskUid=fixture.taskUid;val anniversaryUid=fixture.anniversaryUid
        val source=fixture.source;val hash=fixture.sourceSHA256
        seedDocument(fixture.fileName,source)
        // Use the existing canonical graph normalizer on an isolated value to
        // calculate its stable UID. Never duplicate the hash algorithm or seed DATEN.
        val prepared=JSONObject(js("const graph=[{id:"+JSONObject.quote(fixture.sourceId+"\u0000"+taskUid)+",uid:''}];OrganizerTest.normalisiereAufgabenGraph(graph);return {book:OrganizerTest.daten(),taskUid:graph[0].uid};"))
        val beforeImport=prepared.getJSONObject("book");val internalTaskUid=prepared.getString("taskUid")
        check(internalTaskUid!=taskUid && internalTaskUid.startsWith("mag-task-"))
        openCalendarPicker(); selectProvider(); clickNode(fixture.fileName)
        var mergeObservation=JSONObject()
        try {
            waitFor("canonical calendar merge and source metadata") {
                mergeObservation=JSONObject(value("(()=>{const d=OrganizerTest.daten(),task=d.aufgaben.find(x=>x.icsImportUid==='$taskUid');return {complete:d.termine.some(x=>x.uid==='$eventUid')&&!!task&&task.uid==='$internalTaskUid'&&task.icsQuelleId==='${fixture.sourceId}'&&d.jahrestage.some(x=>x.uid==='$anniversaryUid')&&!!d.icsImportSources?.['$hash'],counts:{termine:d.termine.length,aufgaben:d.aufgaben.length,jahrestage:d.jahrestage.length},task:task?{uid:task.uid,icsImportUid:task.icsImportUid,icsQuelleId:task.icsQuelleId}:null,sourceMetadata:!!d.icsImportSources?.['$hash'],status:document.querySelector('#tablet-status').textContent};})()"))
                check(!mergeObservation.getString("status").contains("Import failed.")) {"Calendar import reported rejection"}
                mergeObservation.getBoolean("complete")
            }
        } finally {File(out,"calendar-merge-observation.json").writeText(mergeObservation.toString(2))}
        saved()
        val merged=data(); val native=vault().read()!!.getJSONObject("data")
        check(calendarComparable(native)==calendarComparable(SavedBookEpochExpectation.nativeBook(merged,native))) {"Calendar records and source metadata did not reach the same native saved book beyond empty epoch placeholders"}
        for(group in listOf("termine","aufgaben","jahrestage")) check(merged.getJSONArray(group).length()==beforeImport.getJSONArray(group).length()+1) {"Canonical calendar merge did not add exactly one item per collection"}
        for(group in listOf("notizen","kontakte")) check(calendarComparable(merged.getJSONArray(group))==calendarComparable(beforeImport.getJSONArray(group))) {"Calendar merge changed an unrelated collection"}
        val importedTask=(0 until native.getJSONArray("aufgaben").length()).map {native.getJSONArray("aufgaben").getJSONObject(it)}.single {it.optString("icsImportUid")==taskUid}
        check(importedTask.getString("uid")==internalTaskUid && importedTask.getString("icsQuelleId")==fixture.sourceId) {"Imported task lost its canonical internal identity or external source binding"}
        check(importedTask.getString("titel")=="Synthetic calendar files task" && importedTask.getString("faellig")=="2030-04-06" &&
            importedTask.getString("faelligZeit").isEmpty() && importedTask.getInt("prio")==1 && !importedTask.getBoolean("erledigt")) {"Imported task fields changed"}
        val metadata=native.getJSONObject("icsImportSources").getJSONObject(hash)
        check(metadata.getString("sourceSHA256")==hash && metadata.getInt("version")==1)
        check((0 until metadata.getJSONArray("calendarProperties").length()).any {metadata.getJSONArray("calendarProperties").getString(it)=="X-NATIVE-CALENDAR-HEADER:preserve"})
        val appointment=(0 until native.getJSONArray("termine").length()).map {native.getJSONArray("termine").getJSONObject(it)}.single {it.getString("uid")==eventUid}
        val sourceProperties=(0 until appointment.getJSONArray("icsRoundtrip").length()).map {appointment.getJSONArray("icsRoundtrip").getString(it)}
        check(sourceProperties.containsAll(listOf("RRULE:FREQ=DAILY;COUNT=3","RDATE:20300405T100000Z","EXDATE:20300402T100000Z","BEGIN:VALARM","TRIGGER:-PT15M","X-NATIVE-CALENDAR-OPAQUE;X-PARAM=alpha:keep"))) {"Calendar merge lost authoritative source properties"}
        pass("real ICS ACTION_OPEN_DOCUMENT merges three collections and source SHA in one native saved book",JSONObject().put("collections",3).put("addedRecords",3).put("retainedAlarm",true))

        val beforeInvalid=data()
        val invalid=source.replace("UID:","UID:invalid-").replace("DTSTART;VALUE=DATE:19800229","DTSTART;VALUE=DATE:19800230")
        seedDocument("native-calendar-invalid.ics",invalid)
        openCalendarPicker(); selectProvider(); clickNode("native-calendar-invalid.ics")
        waitFor("atomic invalid calendar rejection") {value("document.querySelector('#tablet-status').textContent.includes('Import failed.')")=="true"}
        saved()
        check(calendarComparable(data())==calendarComparable(beforeInvalid) && calendarComparable(vault().read()!!.getJSONObject("data"))==calendarComparable(beforeInvalid)) {"Invalid later ICS component changed the book"}
        pass("invalid later ICS component is rejected atomically through the real file picker")

        documentControl("native-calendar-export.ics",delete=true)
        raw("Tablet.exportCalendar('ics-termine')")
        waitFor("calendar ACTION_CREATE_DOCUMENT without password") {
            check(nodes().none {it.isVisibleToUser && it.isPassword && it.packageName?.toString()==targetContext.packageName}) {"ICS export unexpectedly requested a password"}
            check(value("document.querySelector('#tablet-status').textContent.includes('Export failed.')")!="true") {"ICS export failed before opening its native destination picker"}
            nodes().any {it.packageName?.toString()?.contains("documentsui")==true}
        }
        raw("window.__nativeCalendarExportSaved=false;window.__nativeCalendarExportObserver=new MutationObserver(()=>{if(document.querySelector('#tablet-status').textContent.includes('Saved.'))window.__nativeCalendarExportSaved=true;});window.__nativeCalendarExportObserver.observe(document.querySelector('#tablet-status'),{childList:true,subtree:true,characterData:true});")
        selectProvider(); setNativeText("native-calendar-export.ics")
        check(value("window.__nativeCalendarExportSaved")=="false") {"ICS export acknowledged success before destination selection"}
        confirmDocumentDestination("native-calendar-export.ics")
        waitFor("native calendar export completion ACK") {value("window.__nativeCalendarExportSaved")=="true"}
        raw("window.__nativeCalendarExportObserver.disconnect()")
        val bytes=documentControl("native-calendar-export.ics")
        val exported=ICalendarImport.decode(bytes,"UTC").appointments.single {it.getString("uid")==eventUid}
        val exportedRaw=(0 until exported.getJSONArray("icsRoundtrip").length()).map {exported.getJSONArray("icsRoundtrip").getString(it)}
        check(exportedRaw.containsAll(listOf("RRULE:FREQ=DAILY;COUNT=3","BEGIN:VALARM","TRIGGER:-PT15M","X-NATIVE-CALENDAR-OPAQUE;X-PARAM=alpha:keep"))) {"Real calendar export lost source recurrence/alarm metadata"}
        check(bytes.toString(Charsets.UTF_8).startsWith("BEGIN:VCALENDAR\r\n"))
        check(calendarComparable(vault().read()!!.getJSONObject("data"))==calendarComparable(beforeInvalid)) {"Calendar export changed the saved book"}
        check(SystemClock.elapsedRealtime()-started<120000) {"Calendar file stage exceeded its existing 120-second budget"}
        pass("real ICS ACTION_CREATE_DOCUMENT bytes parse after native completion without a password",JSONObject().put("exportedBytes",bytes.size).put("rawRecurrence",true).put("rawAlarm",true).put("elapsedMs",SystemClock.elapsedRealtime()-started))
    }
    private fun saf() {
        launch(); saved(); val original=data()
        seedDocument("cancel-import.json",original.toString())
        importFile("cancel-import.json"); clickNode("android:id/button2"); saved()
        check(data().getJSONArray("notizen").length()==original.getJSONArray("notizen").length()); pass("SAF selection and native restore cancellation")
        documentControl("tablet-export.json",delete=true)
        raw("Tablet.action('tablet_export')"); waitFor("export password") {nodes().any {it.className?.toString()=="android.widget.EditText"}}
        setNativeText("synthetic-password-123"); clickNode("android:id/button1")
        waitFor("SAF create document") {nodes().any {it.packageName?.toString()?.contains("documentsui")==true}}
        selectProvider(); setNativeText("tablet-export.json")
        confirmDocumentDestination("tablet-export.json")
        waitFor("native export finished") {value("document.querySelector('#tablet-status').textContent.includes('Saved.')")=="true"}
        val exported=String(documentControl("tablet-export.json"))
        check(!exported.contains("Private synthetic")); check(JSONObject(Portable.open(exported,"synthetic-password-123".toCharArray())).getInt("version")==6)
        pass("real SAF encrypted export and password decryption")
        val replacement=JSONObject(original.toString()); replacement.getJSONArray("notizen").getJSONObject(0).put("titel","Synthetic restored B")
        seedDocument("confirmed-import.json",replacement.toString()); importFile("confirmed-import.json"); clickNode("android:id/button1")
        waitFor("confirmed import B reloaded") {value("OrganizerTest.daten().notizen.some(n=>n.titel==='Synthetic restored B')")=="true"}
        saved(); check(!vault().read()!!.getBoolean("enabled")); check(!vault().read()!!.getBoolean("customEnabled"))
        check(File(targetContext.noBackupFilesDir,"before-import.enc").isFile); pass("real SAF confirmed replacement, backup and consent reset")
        capture("saf-restored")
    }
    private fun fault() {
        launch(); saved()
        val key=KeyStore.getInstance("AndroidKeyStore").apply {load(null)}.getKey("magnolie-organizer-tablet-beta-vault-v1",null) as SecretKey
        val armed=java.util.concurrent.atomic.AtomicBoolean(false)
        val faultVault=Vault(targetContext.noBackupFilesDir,{key},{if(it=="rename" && armed.compareAndSet(true,false)) throw java.io.IOException("INSTRUMENTATION_ONLY_POST_RENAME")},fileOps=AndroidOsStorageFileOps)
        AndroidStore.io.submit {AndroidStore::class.java.getDeclaredField("instance").apply {isAccessible=true}.set(AndroidStore,faultVault)}.get(10,TimeUnit.SECONDS)
        reloadVerified(); saved()
        val b=data(); b.getJSONArray("notizen").getJSONObject(0).put("titel","Synthetic fault B")
        seedDocument("fault-import.json",b.toString()); importFile("fault-import.json"); armed.set(true); clickNode("android:id/button1")
        waitFor("post-rename native fence") {value("document.querySelector('#schreibtisch').inert")=="true"}
        check(faultVault.read()!!.getJSONObject("data").getJSONArray("notizen").getJSONObject(0).getString("titel")=="Synthetic fault B")
        js("Tablet.receive({callback:'cancelled',payload:{}}); Tablet.receive({callback:'error',payload:'late cancellation'}); OrganizerTest.daten().notizen[0].titel='STALE A'; Tablet.flush(); OrganizerTest.speichereJetzt(); return true")
        SystemClock.sleep(700)
        check(faultVault.read()!!.getJSONObject("data").getJSONArray("notizen").getJSONObject(0).getString("titel")=="Synthetic fault B")
        capture("a2-post-rename-fenced"); pass("actual Android post-rename checkpoint, native host fence and stale UI rejection")
        reloadVerified(); check(value("OrganizerTest.daten().notizen[0].titel")==JSONObject.quote("Synthetic fault B"))
        saved(); pass("fresh generation/readback restores B, not A")
    }
    private fun printPdf() {
        launch(); raw("OrganizerTest.wechsel('notizen')"); SystemClock.sleep(250)
        documentControl("tablet-print.pdf",delete=true)
        raw("OrganizerTest.oeffneDruckvorschau()")
        SystemClock.sleep(300); dump("print-selection")
        js("NativeScenario.click('#druck-schleier button','All'); return true")
        tapExpression("document.querySelector('#druck-schleier .druck-fuss button')")
        savePrintedPdf("tablet-print.pdf")
    }

    private fun printAreaPdf(section: String, name: String, expected: String, seed: String,
        selection: String = "NativeScenario.click('#druck-schleier button', 'All')") {
        launch()
        scenario(seed)
        saved()
        val filename = "tablet-$name.pdf"
        documentControl(filename, delete = true)
        raw("OrganizerTest.oeffneDruckvorschau(null, '$section')")
        raw(selection)
        waitFor("print preview contains the saved $name fixture", 12) {
            value("document.querySelector('#druck-schleier .druck-vorschau')?.textContent.includes(${JSONObject.quote(expected)})") == "true"
        }
        raw("document.querySelector('#druck-schleier .druck-fuss button').click()")
        savePrintedPdf(filename)
    }

    private fun savePrintedPdf(filename: String) {
        waitFor("Android print spooler") {nodes().any {it.packageName?.toString()?.contains("printspooler")==true}}
        dump("print-spooler"); capture("print-spooler")
        val printer=nodes().firstOrNull {it.text?.toString()?.contains("Save as PDF")==true}
        if(printer==null) {clickNode("Select a printer"); clickNode("Save as PDF")}
        var save: AccessibilityNodeInfo? = null
        waitFor("Android preview page and enabled Save to PDF action", 20) {
            val printNodes = nodes().filter { it.packageName?.toString() == "com.android.printspooler" && it.isVisibleToUser }
            checkPrintSpoolerError(printNodes)
            val page = printNodes.any { it.viewIdResourceName == "com.android.printspooler:id/page_number" && !it.text.isNullOrBlank() }
            save = printNodes.firstOrNull { it.isEnabled && it.viewIdResourceName == "com.android.printspooler:id/print_button" }
            page && save != null
        }
        check(save!!.performAction(AccessibilityNodeInfo.ACTION_CLICK))
        waitFor("Android document picker after generating PDF", 15) {
            val snapshot = nodes()
            checkPrintSpoolerError(snapshot)
            snapshot.any {
                it.packageName?.toString() in setOf("com.android.documentsui", "com.google.android.documentsui")
            }
        }
        selectProvider(); setNativeText(filename)
        confirmDocumentDestination(filename)
        waitFor("Android print flow returned to Organizer", 25) {
            uiAutomation.rootInActiveWindow?.packageName?.toString() == targetContext.packageName
        }
        val bytes=documentControl(filename)
        check(bytes.size >= 5 && String(bytes.copyOfRange(0,5))=="%PDF-") {"Invalid PDF output (${bytes.size} bytes)"}
        File(out,filename).writeBytes(bytes)
        pass("actual PrintManager/Print UI/SAF PDF file",bytes.size)
    }

    private fun checkPrintSpoolerError(snapshot: List<AccessibilityNodeInfo>) {
        val retry = snapshot.any { it.isVisibleToUser && it.viewIdResourceName == "com.android.printspooler:id/action_button" }
        val problem = snapshot.firstOrNull { it.isVisibleToUser && it.viewIdResourceName == "com.android.printspooler:id/message" }
        check(!retry || problem == null) { "Android PrintSpooler rejected PDF: ${problem?.text}" }
    }
    private fun customTimeKeyboard() {
        launch(); shell("settings put system time_12_24 24")
        raw("OrganizerTest.wechsel('custom')"); SystemClock.sleep(250)
        raw("document.querySelector('.custom-modul-appointments .custom-modul-kopf-aktionen button').click()")
        SystemClock.sleep(250)
        js("NativeScenario.set('.custom-titel-zeile input','Synthetic keyboard custom time');return true")
        tapExpression("document.querySelector('.custom-eintrag-formular input[type=time]')")
        waitFor("native Android time picker") {nodes().any {it.className?.toString()?.contains("TimePicker")==true}}
        val toggle=nodes().firstOrNull {it.viewIdResourceName=="android:id/toggle_mode" || it.contentDescription?.toString()?.contains("text input")==true}
        if(toggle!=null) {check(toggle.performAction(AccessibilityNodeInfo.ACTION_CLICK)); SystemClock.sleep(250)}
        val fields=nodes().filter {it.className?.toString()=="android.widget.EditText" && it.isVisibleToUser}
        check(fields.size>=2) {"Native keyboard time fields absent"}
        for((field,text) in fields.take(2).zip(listOf("13","45"))) {
            check(field.performAction(AccessibilityNodeInfo.ACTION_SET_TEXT,Bundle().apply {putCharSequence(AccessibilityNodeInfo.ACTION_ARGUMENT_SET_TEXT_CHARSEQUENCE,"")}))
            field.performAction(AccessibilityNodeInfo.ACTION_FOCUS); sendStringSync(text)
        }
        clickNode("android:id/button1")
        waitFor("time picker writes WebView input") {value("document.querySelector('.custom-eintrag-formular input[type=time]').value")==JSONObject.quote("13:45")}
        js("NativeScenario.click('.custom-eintrag-aktionen button','Add');return true"); saved()
        check(data().getJSONObject("customOrganizer").toString().contains("13:45"))
        pass("touchscreen native time picker plus real hardware key events; no wheel emulation")
    }
    private fun enableTestNotifications() {
        launch(); shell("pm grant ${targetContext.packageName} android.permission.POST_NOTIFICATIONS")
        raw("Tablet.action('tablet_notifications')"); waitFor("native notification consent") {nodes().any {it.className?.toString()=="android.widget.CheckBox"}}
        val boxes=nodes().filter {it.className?.toString()=="android.widget.CheckBox"}
        if(!boxes[0].isChecked) boxes[0].performAction(AccessibilityNodeInfo.ACTION_CLICK)
        if(boxes[1].isChecked) boxes[1].performAction(AccessibilityNodeInfo.ACTION_CLICK)
        clickNode("android:id/button1"); SystemClock.sleep(300)
    }
    private fun absoluteNotifications() {
        enableTestNotifications()
        val seconds = System.currentTimeMillis() / 1000 + 45
        val at = (if (seconds % 60 == 0L) seconds + 1 else seconds) * 1000
        val instant = org.threeten.bp.Instant.ofEpochMilli(at)
        val utc = org.threeten.bp.format.DateTimeFormatter.ofPattern("uuuuMMdd'T'HHmmss'Z'", java.util.Locale.ROOT)
            .withZone(org.threeten.bp.ZoneOffset.UTC)
        val event = "Synthetic absolute event"
        val task = "Synthetic absolute task"
        val confidential = "Synthetic confidential task"
        val titles = setOf(event, task)
        val alarm = listOf("BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:Reminder",
            "TRIGGER;VALUE=DATE-TIME:${utc.format(instant)}", "END:VALARM")
        val start = utc.format(instant.plusSeconds(86400L * 14))
        val file = "absolute-reminders.ics"
        val lines = listOf("BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Magnolie//Native test//EN",
            "BEGIN:VEVENT", "UID:absolute-event@example.test", "DTSTART:$start", "RRULE:FREQ=DAILY;COUNT=2",
            "SUMMARY:$event") + alarm + listOf("END:VEVENT",
            "BEGIN:VTODO", "UID:absolute-task@example.test", "SUMMARY:$task", "CLASS:PUBLIC",
            "DUE:${utc.format(instant)}", "X-MAGNOLIE-ERINNERUNG-AM-TAG:1") +
            alarm + listOf("END:VTODO",
            "BEGIN:VTODO", "UID:confidential-task@example.test", "SUMMARY:$confidential", "CLASS:CONFIDENTIAL") +
            alarm + listOf("END:VTODO", "END:VCALENDAR")
        seedDocument(file, lines.joinToString("\r\n", postfix = "\r\n"))
        openCalendarPicker(); selectProvider(); clickNode(file)
        waitFor("imported absolute event, public task and confidential control") {
            value("OrganizerTest.daten().termine.some(x=>x.titel==='$event')&&['$task','$confidential'].every(n=>OrganizerTest.daten().aufgaben.some(x=>x.titel===n))") == "true"
        }
        check(js("""
            const task = OrganizerTest.daten().aufgaben.find(item => item.titel === '$task');
            const original = task.icsRoundtrip;
            try {
                task.icsRoundtrip = original.filter(line => !line.startsWith('TRIGGER;VALUE=DATE-TIME:'));
                return Tablet.alarms().some(alarm => alarm.title === '$task' && alarm.at === $at);
            } finally { task.icsRoundtrip = original; }
        """.trimIndent()) == "true") { "The imported task must also have an ordinary alarm at the same instant" }
        saved()
        val state = vault().read()!!
        val tasks = state.getJSONObject("data").getJSONArray("aufgaben")
        check((0 until tasks.length()).map(tasks::getJSONObject).single { it.getString("titel") == confidential }
            .getJSONArray("icsRoundtrip").toString().contains("CLASS:CONFIDENTIAL"))
        val alarms = state.getJSONArray("alarms")
        val selected = (0 until alarms.length()).map(alarms::getJSONObject)
            .filter { it.getString("id").contains(":absolute:") }
        check(state.getBoolean("enabled") && alarms.length() == 2 && selected.size == 2 &&
            selected.map { it.getString("title") }.toSet() == titles &&
            selected.all { it.getLong("at") == at })
        check(System.currentTimeMillis() < at)
        pass("ICS picker and durable save retained two second-precise groups, including the coincident task",
            JSONObject().put("at", at))
        sendKeyDownUpSync(KeyEvent.KEYCODE_HOME)
        val manager = targetContext.getSystemService(NotificationManager::class.java)
        waitFor("absolute notifications while backgrounded", 85) {
            val delivered = manager.activeNotifications.filter {
                it.notification.extras.getCharSequence("android.text")?.toString() in titles
            }
            val receipts = vault().read()!!.getJSONObject("delivered")
            delivered.size == 2 && delivered.all { it.postTime >= at } &&
                 selected.all { receipts.has(alarmDeliveryKey(it)) }
        }
        check(manager.activeNotifications.none { it.notification.extras.getCharSequence("android.text")?.toString() == confidential })
        pass("native receiver posted both public reminders and stored both delivery receipts; confidential task stayed silent")
    }
    private fun notifications(reboot:Boolean) {
        enableTestNotifications()
        val at=((System.currentTimeMillis()/60000)+2)*60000
        val due=org.threeten.bp.Instant.ofEpochMilli(at).atZone(org.threeten.bp.ZoneOffset.UTC)
        val date=due.toLocalDate().toString(); val time=due.toLocalTime().toString().take(5)
        val prefix=(if(reboot) "Reboot-" else "Live-")+SystemClock.elapsedRealtime()
        val created=scenario("NativeScenario.task('$prefix due','$date','$time',0,true)")
        if(!reboot) {
            scenario("NativeScenario.task('$prefix early','${due.toLocalDate().plusDays(1)}','$time',1,false)")
            js("OrganizerTest.daten().einstellungen.erinnerung.vorlauf=0;return true")
            scenario("NativeScenario.custom('$prefix custom','$date','$time')")
        }
        saved(); val state=vault().read()!!
        check(state.getBoolean("enabled") && !state.getBoolean("customEnabled"))
        pass("native AlarmManager scheduled against real clock",JSONObject().put("now",System.currentTimeMillis()).put("at",at).put("alarms",state.getJSONArray("alarms")))
        File(out,"reboot-target.json").writeText(JSONObject().put("at",at).put("prefix",prefix).put("taskId",created.getString("id")).toString())
        sendKeyDownUpSync(KeyEvent.KEYCODE_HOME)
        if(reboot) return
        waitFor("actual background early and due notifications",125) {
            val names=targetContext.getSystemService(NotificationManager::class.java).activeNotifications.map {it.notification.extras.getCharSequence("android.text")?.toString()}
            names.contains("$prefix due") && names.contains("$prefix early")
        }
        check(targetContext.getSystemService(NotificationManager::class.java).activeNotifications.none {
            it.notification.extras.getCharSequence("android.text")?.toString()?.contains("$prefix custom")==true
        })
        pass("actual AlarmManager receiver posted early-only and due notifications while backgrounded")
        pass("future custom appointment not delivered with native custom consent off")
        check(vault().read()!!.getJSONObject("delivered").length()>=2); pass("native encrypted delivery receipts persisted")
    }
    private fun verifyReboot() {
        val target=JSONObject(File(out,"reboot-target.json").readText())
        waitFor("actual post-reboot reminder notification",125) {
            targetContext.getSystemService(NotificationManager::class.java).activeNotifications.any {it.notification.extras.getCharSequence("android.text")?.toString()==target.getString("prefix")+" due"}
        }
        check(!vault().read()!!.getBoolean("customEnabled")); pass("actual reboot receiver, Keystore reload, notification and custom consent off")
    }
    private fun shell(text:String):String = uiAutomation.executeShellCommand(text).use {android.os.ParcelFileDescriptor.AutoCloseInputStream(it).bufferedReader().readText()}
}
