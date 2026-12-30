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
import android.webkit.RenderProcessGoneDetail
import android.webkit.SslErrorHandler
import android.webkit.WebResourceError
import android.webkit.WebResourceRequest
import android.webkit.WebResourceResponse
import android.webkit.WebView
import android.webkit.WebViewClient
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
    private var calendarMetadataBinding:JSONObject?=null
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
    private val photoChoiceReceiptOnly get() = options.getString("stage") in
        listOf("contact-photo-choice-save", "contact-photo-choice-reopen")
    private val latePrintReceiptOnly get() = options.getString("stage") == "print-late-finish"
    private val printSafReceiptOnly get() = options.getString("stage") == "print-saf-readback"
    private val handbookPrintMemoryOnly get() =
        options.getString("stage") == "handbook" && android.os.Build.VERSION.SDK_INT >= 35
    private val calendarRepairReceiptOnly get() = options.getString("stage") in
        listOf("calendar-pair-repair", "calendar-same-uid-repair-save", "calendar-same-uid-repair-reopen")
    private val contactMergeReceiptOnly get() = options.getString("stage") in
        listOf("contact-merge-save", "contact-merge-reopen")
    private val contactPhotoReceiptOnly get() = options.getString("stage") in
        listOf("contact-photo-save", "contact-photo-reopen")
    private val contactPhotoDraftReceiptOnly get() = options.getString("stage") in
        listOf("contact-photo-draft-save", "contact-photo-draft-reopen")
    private val contactTrashReceiptOnly get() = options.getString("stage") in
        listOf("contact-trash-save", "contact-trash-restore", "contact-trash-reopen")
    private val calendarMetadataReceiptOnly get() = options.getString("stage") in
        listOf("calendar-metadata-save", "calendar-metadata-reopen")
    private val restoreReceiptOnly get() = when (options.getString("stage")) {
        "saf-restart", "fault-restart" -> true
        "saf", "fault" -> options.containsKey("restoreRunToken")
        else -> false
    }
    private var restoreCheckpointSha256: String? = null
    private val receiptOnly get() =
        restoreReceiptOnly || photoChoiceReceiptOnly || latePrintReceiptOnly || printSafReceiptOnly || handbookPrintMemoryOnly ||
            calendarRepairReceiptOnly || contactMergeReceiptOnly || contactPhotoReceiptOnly ||
            contactPhotoDraftReceiptOnly || contactTrashReceiptOnly || calendarMetadataReceiptOnly
    private var photoCheckpointSha256: String? = null
    private var calendarRepairCheckpointSha256: String? = null
    private var contactMergeCheckpointSha256: String? = null
    private var contactTrashCheckpointSha256: String? = null
    private var localPhotoSha256: String? = null
    private var latePrintEvents: JSONArray? = null
    private var latePrintCancelledAtNs: Long? = null
    private var printSafResult: JSONObject? = null
    private var handbookPrintResult: JSONObject? = null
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
            if (restoreReceiptOnly) {
                restoreToken()
                checkRestorePermissions()
            }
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
                "basics" -> basics()
                "restart" -> {launch(); assertPersisted()}
                "layout" -> {launch(); checkLayout(); navigation()}
                "time" -> customTimeKeyboard()
                "navigation" -> {launch(); navigation()}
                "saf" -> saf()
                "saf-restart" -> restoreAfterProcessRestart("saf", "Synthetic restored B")
                "fault-restart" -> restoreAfterProcessRestart("fault", "Synthetic fault B")
                "calendar-files" -> calendarFiles()
                "calendar-detached-files" -> calendarDetachedFiles(phase = 1)
                "calendar-detached-files-repeat" -> calendarDetachedFiles(phase = 2)
                "calendar-detached-files-reimport" -> calendarDetachedFiles(phase = 3)
                "calendar-watermarks" -> calendarWatermarks()
                "calendar-occurrence-save" -> calendarOccurrence(reopen = false)
                "calendar-occurrence-reopen" -> calendarOccurrence(reopen = true)
                "calendar-metadata-save" -> calendarMetadata(reopen = false)
                "calendar-metadata-reopen" -> calendarMetadata(reopen = true)
                "calendar-pair-repair" -> calendarPairRepair()
                "calendar-same-uid-repair-save" -> calendarPairRepair(sameUid = true)
                "calendar-same-uid-repair-reopen" -> reopenSameUidCalendarRepair()
                "contact-merge-save" -> contactMerge(reopen = false)
                "contact-merge-reopen" -> contactMerge(reopen = true)
                "contact-trash-save", "contact-trash-restore", "contact-trash-reopen" -> contactTrash(stage)
                "contact-photo-save" -> contactPhoto(reopen = false)
                "contact-photo-reopen" -> contactPhoto(reopen = true)
                "contact-photo-draft-save" -> contactPhotoDraft(reopen = false)
                "contact-photo-draft-reopen" -> contactPhotoDraft(reopen = true)
                "contact-photo-choice-save" -> contactPhotoChoice(reopen = false)
                "contact-photo-choice-reopen" -> contactPhotoChoice(reopen = true)
                "timezone-interop" -> timezoneInterop()
                "fault" -> fault()
                "handbook" -> handbook()
                "print" -> printPdf()
                "print-lifecycle", "print-saf-readback" -> printLifecycle()
                "print-renderer-loss" -> printRendererLoss()
                "print-late-finish" -> printRendererLoss(observeLateFinish = true)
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
                "lockscreen-notifications" -> lockscreenNotifications()
                "seed-reboot" -> notifications(true)
                "verify-reboot" -> verifyReboot()
                else -> error("Unknown stage")
            }
            if (restoreReceiptOnly) {
                checkRestorePermissions()
                check(checks.length() > 0 && restoreCheckpointSha256 != null)
            }
            if (!receiptOnly &&
                stage !in listOf("services", "system-records", "absolute-notifications", "lockscreen-notifications")) capture(stage)
        } catch(t: Throwable) {
            error=t
            if (receiptOnly || stage == "lockscreen-notifications") {
                android.util.Log.e("TabletNativeTest","FAIL $stage: ${t.javaClass.simpleName}")
            } else {
                android.util.Log.e("TabletNativeTest","FAIL $stage",t)
                try {dump("failure-"+stage); if(::activity.isInitialized) capture("failure-"+stage)} catch(_:Throwable) {}
            }
        }
        val proof=JSONObject().put("stage",stage).put("passed",error==null)
            .put("sourceHash",JSONObject(targetContext.assets.open("projection.json").bufferedReader().readText()).getString("sourceHash"))
        if (receiptOnly) {
            proof.put("process", android.os.Process.myPid()).put("checksCompleted", checks.length())
                .put("failureLine", error?.let { failureLine(it) } ?: JSONObject.NULL)
            if (restoreReceiptOnly) {
                if (error == null) proof.remove("failureLine")
                proof.put("restoreRunToken", options.getString("restoreRunToken") ?: JSONObject.NULL)
                    .put("checkpointSHA256", if (error == null) requireNotNull(restoreCheckpointSha256) else JSONObject.NULL)
            } else if (photoChoiceReceiptOnly) {
                proof.put("contactPhotoChoiceRunToken", options.getString("contactPhotoChoiceRunToken") ?: JSONObject.NULL)
                    .put("checkpointSHA256", photoCheckpointSha256 ?: JSONObject.NULL)
            } else if (calendarMetadataReceiptOnly) {
                proof.put("calendarMetadataRunToken", options.getString("calendarMetadataRunToken") ?: JSONObject.NULL)
                    .put("applicationId", targetContext.packageName)
                    .put("calendarMetadataBinding", calendarMetadataBinding ?: JSONObject.NULL)
            } else if (calendarRepairReceiptOnly) {
                proof.put("calendarRepairRunToken", options.getString("calendarRepairRunToken") ?: JSONObject.NULL)
                    .put("checkpointSHA256", calendarRepairCheckpointSha256 ?: JSONObject.NULL)
            } else if (contactMergeReceiptOnly) {
                proof.put("contactMergeRunToken", options.getString("contactMergeRunToken") ?: JSONObject.NULL)
                    .put("checkpointSHA256", contactMergeCheckpointSha256 ?: JSONObject.NULL)
            } else if (contactTrashReceiptOnly) {
                proof.put("contactTrashRunToken", options.getString("contactTrashRunToken") ?: JSONObject.NULL)
                    .put("checkpointSHA256", contactTrashCheckpointSha256 ?: JSONObject.NULL)
            } else if (contactPhotoReceiptOnly) {
                proof.put("contactPhotoRunToken", options.getString("contactPhotoRunToken") ?: JSONObject.NULL)
                    .put("checkpointSHA256", localPhotoSha256 ?: JSONObject.NULL)
            } else if (contactPhotoDraftReceiptOnly) {
                proof.put("contactPhotoDraftRunToken", options.getString("contactPhotoDraftRunToken") ?: JSONObject.NULL)
                    .put("draftPhotosSHA256", localPhotoSha256 ?: JSONObject.NULL)
            } else if (printSafReceiptOnly) {
                proof.put("printSafRunToken", options.getString("printSafRunToken") ?: JSONObject.NULL)
                if (error == null) proof.put("pdfReadback", requireNotNull(printSafResult))
            } else if (handbookPrintMemoryOnly) {
                proof.put("handbookPrintRunToken", options.getString("handbookPrintRunToken") ?: JSONObject.NULL)
                if (error == null) proof.put("handbookPdf", requireNotNull(handbookPrintResult))
            } else if (error == null) {
                proof.put("events", latePrintEvents).put("cancelledAtNs", latePrintCancelledAtNs)
            }
        } else {
            // An exception message can contain the reminder or the document picker label.
            val errorProof = if (stage == "lockscreen-notifications") error?.let {
                JSONObject().put("type", it.javaClass.simpleName).put("location", it.stackTrace.firstOrNull()?.toString())
            } else error?.stackTraceToString()
            proof.put("checks",checks).put("injector",injector).put("case",options.getString("case"))
                .put("sdk",android.os.Build.VERSION.SDK_INT).put("model",android.os.Build.MODEL)
                .put("brand",android.os.Build.BRAND).put("applicationId",targetContext.packageName)
                .put("applicationLabel",targetContext.applicationInfo.loadLabel(targetContext.packageManager).toString())
                .put("webview",androidx.webkit.WebViewCompat.getCurrentWebViewPackage(targetContext)?.versionName)
                .put("startup",startupState ?: JSONObject.NULL).put("error",errorProof ?: JSONObject.NULL)
            if (stage in listOf("calendar-detached-files", "calendar-detached-files-repeat", "calendar-detached-files-reimport")) {
                proof.put("fileRunToken", options.getString("fileRunToken") ?: JSONObject.NULL)
            }
            if (stage != "lockscreen-notifications") File(out,"$stage.json").writeText(proof.toString(2))
        }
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
        if (receiptOnly) return
        val stage=options.getString("stage")
        if(stage!="lockscreen-notifications") {
            File(out,"progress-$stage.json").writeText(JSONObject().put("complete",false).put("checks",checks).toString(2))
        }
        android.util.Log.i("TabletNativeTest","PASS $name")
        sendStatus(1,Bundle().apply {putString("stream","PASS $name\n")})
    }
    private fun waitFor(name:String,seconds:Long=25,condition:()->Boolean) {
        val end=SystemClock.elapsedRealtime()+seconds*1000
        while(SystemClock.elapsedRealtime()<end) {if(condition()) return; SystemClock.sleep(100)}
        error("Timeout: $name")
    }
    private fun launch(expectReady: Boolean = true, afterStart: () -> Unit = {}) {
        observedMainDestroyed=false
        val activityStartedAt=SystemClock.elapsedRealtime()
        activity=startActivitySync(Intent(targetContext,MainActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) as MainActivity
        val activityReturnedAt=SystemClock.elapsedRealtime()
        web=MainActivity::class.java.getDeclaredField("web").apply {isAccessible=true}.get(activity) as WebView
        afterStart()
        if (!expectReady) return
        try {
            observeNativeReadiness(activityReturnedAt-activityStartedAt)
        } catch (failure: IllegalStateException) {
            if (receiptOnly || options.getString("stage") == "lockscreen-notifications") throw failure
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
    private fun raw(script:String, source: WebView = web):String {
        val started=SystemClock.elapsedRealtime(); webEvaluations++
        val latch=CountDownLatch(1); var result="null"
        activity.runOnUiThread {source.evaluateJavascript(script){result=it; latch.countDown()}}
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
    private fun capture(name:String,rendererDiagnostics:Boolean=true) {
        if(options.getString("stage")=="domains") domainMark("capture.begin")
        File(out,"$name-navigation-proof.json").writeText(navigationProof.toString(2))
        File(out,"$name-rpc-metrics.json").writeText(JSONObject().put("evaluations",webEvaluations).put("evaluationMs",webEvaluationMs).toString(2))
        if(rendererDiagnostics && options.getString("stage")!="domains") File(out,"$name-diagnostics.json").writeText(value("window.__nativeDiagnosticSnapshot?.() || {}"))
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
        // Import failures must retain their pre-restore screen even when the
        // renderer cannot answer the four optional diagnostic RPCs below/above.
        if(!rendererDiagnostics) return
        if(name.startsWith("failure-") && startupTiming?.optBoolean("acceptedBeforeDeadline")==false) {
            // Retry only the technical observation after the original gate failed; never retry readiness.
            val timing=try {
                val script=context.assets.open("startup-diagnostics.js").bufferedReader().use {it.readText()}
                value("($script)").also {check(it.toByteArray(Charsets.UTF_8).size<=16384)}
            } catch(_:Exception) {"{\"unavailable\":true,\"reason\":\"startup-renderer-observation\"}"}
            try {File(out,"$name-startup-renderer.json").writeText(timing)} catch(_:Exception) {}
        }
        if(options.getString("stage")=="domains") {
            val snapshot=JSONObject(value("({diagnostics:window.__nativeDiagnosticSnapshot?.() || {},dom:({width:innerWidth,height:innerHeight,dpr:devicePixelRatio,section:OrganizerTest.zustand().sektion,status:document.querySelector('#tablet-status').textContent,body:document.body.innerText.slice(0,20000)}),input_events:window.__nativeInputTrace || [],fonts:({title:document.title,betaLabel:document.querySelector('#tablet-about-title')?.textContent || null,selected:OrganizerTest.daten().einstellungen.schrift,faces:[...document.fonts].map(f=>({family:f.family,status:f.status})),fields:[...document.querySelectorAll('input:not([type=password]),textarea,[contenteditable]')].slice(0,80).map(e=>({id:e.id,tag:e.tagName,readOnly:e.readOnly===true,disabled:e.disabled===true,contentEditable:e.contentEditable,fontFamily:getComputedStyle(e).fontFamily,fontStyle:getComputedStyle(e).fontStyle,fontSize:getComputedStyle(e).fontSize}))})})"))
            File(out,"$name-diagnostics.json").writeText(snapshot.get("diagnostics").toString())
            File(out,"$name-dom.json").writeText(snapshot.get("dom").toString())
            File(out,"$name-input-events.json").writeText(snapshot.get("input_events").toString())
            File(out,"$name-fonts.json").writeText(snapshot.get("fonts").toString())
        } else {
            File(out,"$name-dom.json").writeText(value("({width:innerWidth,height:innerHeight,dpr:devicePixelRatio,section:OrganizerTest.zustand().sektion,status:document.querySelector('#tablet-status').textContent,body:document.body.innerText.slice(0,20000)})"))
            File(out,"$name-input-events.json").writeText(value("window.__nativeInputTrace || []"))
            File(out,"$name-fonts.json").writeText(value("({title:document.title,betaLabel:document.querySelector('#tablet-about-title')?.textContent || null,selected:OrganizerTest.daten().einstellungen.schrift,faces:[...document.fonts].map(f=>({family:f.family,status:f.status})),fields:[...document.querySelectorAll('input:not([type=password]),textarea,[contenteditable]')].slice(0,80).map(e=>({id:e.id,tag:e.tagName,readOnly:e.readOnly===true,disabled:e.disabled===true,contentEditable:e.contentEditable,fontFamily:getComputedStyle(e).fontFamily,fontStyle:getComputedStyle(e).fontStyle,fontSize:getComputedStyle(e).fontSize}))})"))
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
        if (!receiptOnly) {
            val probe=JSONObject(value("(()=>{const e=$expression;return {node:__nativeProbeTarget(e),dpr:devicePixelRatio,viewport:{scale:visualViewport.scale,x:visualViewport.offsetLeft,y:visualViewport.offsetTop},rect:e.getBoundingClientRect().toJSON(),touchAction:getComputedStyle(e).touchAction}})()"))
            File(out,"last-touch.json").writeText(JSONObject().put("target",expression)
                .put("probe",probe)
                .put("css",rect).put("originX",location[0]).put("originY",location[1])
                .put("scale",scale).put("screenX",x).put("screenY",y).toString(2))
        }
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

    private fun calendarRepairBackup() = targetContext.noBackupFilesDir.listFiles()!!
        .single { it.name.startsWith("before-calendar-pair-repair-") }

    private fun calendarRepairReceipt() = File(targetContext.noBackupFilesDir, "calendar-same-uid-repair-receipt.json")

    private fun calendarRepairSource() = targetContext.assets.open("projection.json").bufferedReader().use {
        JSONObject(it.readText()).getString("sourceHash")
    }

    private fun reopenSameUidCalendarRepair() {
        val proof = JSONObject(calendarRepairReceipt().readText())
        val token = options.getString("calendarRepairRunToken")
        check(token != null && token.matches(Regex("[0-9a-f]{32}")) && token == proof.getString("runToken"))
        check(proof.getString("sourceHash") == calendarRepairSource() && proof.getInt("pid") != android.os.Process.myPid())
        val state = requireNotNull(vault().read())
        val digest = proof.getString("recordsHash")
        check(state.getString("revision") == proof.getString("revision") &&
            NativeDomainAcceptance.hash(calendarOccurrenceRows(state.getJSONObject("data"))) == digest)
        val backupSha256 = contactBackupHash(calendarRepairBackup())
        check(backupSha256 == proof.getString("backupSHA256"))
        launch()
        check(NativeDomainAcceptance.hash(calendarOccurrenceRows(data())) == digest)
        calendarRepairCheckpointSha256 = backupSha256
        pass("new process and normal WebView show the repaired same-UID row and relinked task")
    }

    private fun calendarPairRepair(sameUid: Boolean = false) {
        val runToken = options.getString("calendarRepairRunToken") ?: error("Missing calendar repair run token")
        check(runToken.matches(Regex("[0-9a-f]{32}")))
        check(vault().read() == null) { "A fresh disposable test book is required" }
        if (sameUid) check(!calendarRepairReceipt().exists())
        val ics = """
            BEGIN:VCALENDAR
            VERSION:2.0
            BEGIN:VEVENT
            UID:caldav-series-1
            RECURRENCE-ID;TZID=Europe/Berlin:20261102T100000
            DTSTART:20261102T110000Z
            SUMMARY:Synthetic duplicate repair
            END:VEVENT
            END:VCALENDAR
        """.trimIndent()
        val imported = ICalendarImport.decode(ics.toByteArray(), "UTC", sourceName = "repair-fixture.ics").appointments.single()
        val canonicalUid = "caldav-series-1-magnolie-instanz-1201680171431eb3"
        val legacyUid = "caldav-series-1-magnolie-instanz-7f5e24178d89f683"
        val originalId = "repair-original-appointment"
        val duplicateId = "repair-redundant-appointment"
        val taskId = "repair-confirmed-task"
        check(imported.getString("uid") == canonicalUid)
        val retainedUid = if (sameUid) canonicalUid else legacyUid
        imported.put("id", duplicateId).put("aufgaben", JSONArray(listOf(taskId)))
        if (sameUid) imported.put("futureCalendarRepair", JSONObject().put("keep", "synthetic opaque field"))
        launch()
        val prepared = JSONObject(value("""
            (() => {
                const T = OrganizerTest;
                const book = T.normalisiere(T.normalisiere({...T.leereDaten(), termine:[$imported], aufgaben:[{
                    id:'$taskId', titel:'Confirmed repair task', vonTermin:'$duplicateId', angelegt:100,
                }]}));
                book.einstellungen.allgemein.handbuchHinweisGezeigt = true;
                book.einstellungen.update.automatisch = false;
                book.einstellungen.erinnerung.an = false;
                book.einstellungen.regional.language = 'en';
                book.einstellungen.regional.timeZone = 'UTC';
                Tablet.validateImport(JSON.stringify(book));
                const retained = JSON.parse(JSON.stringify(book.termine[0]));
                retained.id = '$originalId';
                retained.uid = '$retainedUid';
                retained.aufgaben = [];
                if ($sameUid) book.termine.unshift(retained);
                else book.termine.push(retained);
                return book;
            })()
        """.trimIndent()))
        fun close() {
            sendKeyDownUpSync(KeyEvent.KEYCODE_BACK)
            waitFor("normal Back destroys the Tablet activity") { observedMainDestroyed }
        }
        close()
        val directory = targetContext.noBackupFilesDir
        val live = File(directory, "tablet-vault.enc")
        val originalRevision = AndroidStore.io.submit<String> {
            val storage = vault()
            val session = storage.openSession().session.also(storage::activate)
            storage.save(session, prepared.toString(), JSONArray()).getString("revision")
        }.get(15, TimeUnit.SECONDS)
        val originalBytes = live.readBytes()
        val original = vault().read()!!
        check(original.getString("revision") == originalRevision)
        NativeDomainAcceptance.requireSavedEqual(prepared, original.getJSONObject("data"), "Fixture save changed the book")
        val titleId = targetContext.resources.getIdentifier("calendar_pair_repair_title", "string", targetContext.packageName)
        val title = targetContext.getString(titleId)
        fun awaitDialog() = waitFor("actual calendar pair repair dialog") {
            nodes().any { it.isVisibleToUser && it.text?.toString() == title }
        }

        launch(expectReady = false) { awaitDialog(); clickNode("android:id/button2") }
        observeNativeReadiness(0L)
        waitFor("renderer accepted the declined session's ready reply") {
            value("window.Tablet.declinedRepairReady") == "true"
        }
        val declined = data()
        check(declined.getJSONArray("termine").length() == 2 &&
            declined.getJSONArray("aufgaben").getJSONObject(0).getString("vonTermin") == duplicateId)
        NativeDomainAcceptance.requireEqual(prepared, declined, "Decline changed the rendered book")
        check(directory.listFiles()!!.none { it.name.startsWith("before-calendar-pair-repair-") })
        check(value("MagnolieTabletActions.currentSave(1)") == "false")
        check(vault().read()!!.getString("revision") == originalRevision)
        check(originalBytes.contentEquals(live.readBytes()))
        pass("native decline keeps the original ciphertext and creates no backup")
        close()

        // Back performs the first ordinary save. Only the envelope revision may change.
        val beforeApproval = vault().read()!!
        val approvedRevision = beforeApproval.getString("revision")
        check(approvedRevision != originalRevision)
        NativeDomainAcceptance.requireEqual(original.put("revision", approvedRevision), beforeApproval,
            "Back changed the book or native state")
        check(directory.listFiles()!!.none { it.name.startsWith("before-calendar-pair-repair-") })
        val approvedOriginal = live.readBytes()
        launch {
            awaitDialog()
            check(approvedOriginal.contentEquals(live.readBytes()))
            clickNode("android:id/button1")
        }
        val backup = calendarRepairBackup()
        check(approvedOriginal.contentEquals(backup.readBytes()))
        check(vault().read()!!.getString("revision") != approvedRevision)
        val expected = JSONObject(prepared.toString())
        val appointments = expected.getJSONArray("termine")
        appointments.remove(if (sameUid) 1 else 0)
        appointments.getJSONObject(0).put("aufgaben", JSONArray(listOf(taskId)))
        expected.getJSONArray("aufgaben").getJSONObject(0).put("vonTermin", originalId)
        fun assertRepaired(book: JSONObject) {
            requireOccurrenceRows(calendarOccurrenceRows(expected), calendarOccurrenceRows(book), "Repair")
            val row = book.getJSONArray("termine").getJSONObject(0)
            check(book.getJSONArray("termine").length() == 1 && row.getString("id") == originalId && row.getString("uid") == retainedUid)
            check(row.getJSONArray("aufgaben").getString(0) == taskId)
            check(book.getJSONArray("aufgaben").getJSONObject(0).getString("vonTermin") == originalId)
            if (sameUid) check(row.getJSONObject("futureCalendarRepair").getString("keep") == "synthetic opaque field")
        }
        val repaired = data()
        assertRepaired(repaired)
        NativeDomainAcceptance.requireEqual(expected, repaired, "Approval changed unrelated book data")
        NativeDomainAcceptance.requireSavedEqual(expected, vault().read()!!.getJSONObject("data"), "Repaired save changed the book")
        pass("native approval loads the exact repaired occurrence and leaves a byte-identical backup")
        val beforeSave = vault().read()!!.getString("revision")
        scenario("NativeScenario.note()")
        saved()
        val afterSave = vault().read()!!
        check(afterSave.getString("revision") != beforeSave)
        assertRepaired(afterSave.getJSONObject("data"))
        if (sameUid) {
            check(approvedOriginal.contentEquals(backup.readBytes()))
            val backupSha256 = contactBackupHash(backup)
            calendarRepairReceipt().writeText(JSONObject().put("sourceHash", calendarRepairSource())
                .put("runToken", runToken).put("pid", android.os.Process.myPid())
                .put("revision", afterSave.getString("revision")).put("backupSHA256", backupSha256)
                .put("recordsHash", NativeDomainAcceptance.hash(calendarOccurrenceRows(afterSave.getJSONObject("data")))).toString())
            calendarRepairCheckpointSha256 = backupSha256
            pass("same-UID repair and SaveACK retain the known link, unknown field and exact encrypted original")
            return
        }
        close()
        launch()
        assertRepaired(data())
        val backupBytes = backup.readBytes()
        check(approvedOriginal.contentEquals(backupBytes))
        calendarRepairCheckpointSha256 = java.security.MessageDigest.getInstance("SHA-256")
            .digest(backupBytes).joinToString("") { "%02x".format(it) }
        pass("WebView SaveACK and fresh Activity preserve the legacy ID, linked task and original copy")
    }

    private fun requireOccurrenceRows(expected: JSONObject, actual: JSONObject, boundary: String) =
        NativeDomainAcceptance.requireEqual(expected, actual, "$boundary changed calendar or linked task rows")

    private fun contactRecordsHash(book: JSONObject) = NativeDomainAcceptance.hash(JSONObject()
        .put("kontakte", book.getJSONArray("kontakte"))
        .put("aufgaben", book.getJSONArray("aufgaben"))
        .put("papierkorb", book.getJSONArray("papierkorb")))

    private fun contactBackupHash(backup: File) = java.security.MessageDigest.getInstance("SHA-256")
        .digest(backup.readBytes()).joinToString("") { "%02x".format(it) }

    private fun contactTrash(stage: String) {
        val runToken = options.getString("contactTrashRunToken") ?: error("Missing contact Trash run token")
        check(runToken.matches(Regex("[0-9a-f]{32}")))
        val directory = targetContext.noBackupFilesDir
        val receipt = File(directory, "native-contact-trash-receipt.json")
        val live = File(directory, "tablet-vault.enc")
        val backup = File(directory, "before-contact-delete.enc")
        val pid = android.os.Process.myPid()
        val source = targetContext.assets.open("projection.json").bufferedReader().use {
            JSONObject(it.readText()).getString("sourceHash")
        }
        fun storeReceipt(proof: JSONObject, phase: String, persisted: JSONObject) {
            receipt.writeText(proof.put("phase", phase).put("pid", pid).put("runToken", runToken)
                .put("revision", persisted.getString("revision"))
                .put("recordsHash", contactRecordsHash(persisted.getJSONObject("data"))).toString())
        }
        if (stage == "contact-trash-save") {
            check(!receipt.exists() && !backup.exists() && vault().read() == null) {
                "A fresh disposable test book is required"
            }
            launch()
            val contact = scenario("NativeScenario.contact()")
            val id = JSONObject.quote(contact.getString("id"))
            scenario("""
                (() => {
                    const T = OrganizerTest, book = T.daten();
                    // The ordinary first reload fills optional contact defaults.
                    // Seed that stable form so the receipt checks exact user data.
                    book.kontakte = T.normalisiere(book).kontakte;
                    const linked = T.normalisiere({aufgaben: [{
                        id: 'native-trash-linked-task', uid: 'native-trash-linked-task-uid',
                        titel: 'Synthetic linked task', kontaktId: $id
                    }]}).aufgaben[0];
                    book.aufgaben.push(linked);
                    book.einstellungen.papierkorb.an = true;
                    book.einstellungen.papierkorb.kontaktNurEndgueltigFragen = false;
                    T.planeSpeichern();
                    return {};
                })()
            """.trimIndent())
            saved()
            val before = requireNotNull(vault().read())
            val originalBytes = live.readBytes()
            val originalTask = before.getJSONObject("data").getJSONArray("aufgaben").getJSONObject(0)
            check(originalTask.getString("id") == "native-trash-linked-task")
            check(originalTask.getString("kontaktId") == contact.getString("id"))
            val originalRecordsHash = contactRecordsHash(before.getJSONObject("data"))
            scenario("""
                (async () => {
                    await OrganizerTest.wechsel('adressen');
                    document.querySelector('[data-fokus="kontakt-register:T"]').click();
                    await new Promise(resolve => setTimeout(resolve, 0));
                    const row = [...document.querySelectorAll('#inhalt-links [data-fokus]')]
                        .find(node => node.dataset.fokus === 'kontakt:' + $id);
                    row.click();
                    await new Promise(resolve => setTimeout(resolve, 0));
                    NativeScenario.click('#inhalt-rechts .kontakt-karte button', 'Delete');
                    if (document.querySelector('#dialog-schleier').classList.contains('verborgen')) {
                        throw Error('Expected the ordinary confirmation');
                    }
                    document.querySelector('#dialog-ja').click();
                    return {};
                })()
            """.trimIndent())
            waitFor("confirmed card reaches Trash") {
                value("OrganizerTest.daten().kontakte.length === 0 && OrganizerTest.daten().papierkorb.length === 1") == "true"
            }
            saved()
            val after = requireNotNull(vault().read())
            check(before.getString("revision") != after.getString("revision"))
            val moved = after.getJSONObject("data")
            check(moved.getJSONArray("kontakte").length() == 0)
            val movedTask = moved.getJSONArray("aufgaben").getJSONObject(0)
            check(movedTask.getString("id") == originalTask.getString("id") && movedTask.getString("kontaktId").isEmpty())
            val archived = moved.getJSONArray("papierkorb").getJSONObject(0)
            check(archived.getJSONObject("eintrag").getString("id") == contact.getString("id"))
            check(originalBytes.contentEquals(backup.readBytes()))
            val backupSha256 = java.security.MessageDigest.getInstance("SHA-256")
                .digest(originalBytes).joinToString("") { "%02x".format(it) }
            storeReceipt(JSONObject().put("sourceHash", source).put("backupSHA256", backupSha256)
                .put("originalRecordsHash", originalRecordsHash), "moved", after)
            contactTrashCheckpointSha256 = backupSha256
            pass("native SaveACK moves the card to Trash after a byte-identical encrypted checkpoint")
            return
        }
        val proof = JSONObject(receipt.readText())
        check(proof.getString("sourceHash") == source && proof.getInt("pid") != pid)
        check(proof.getString("runToken") == runToken) { "Contact Trash receipt belongs to a different run" }
        val restoring = stage == "contact-trash-restore"
        check(proof.getString("phase") == if (restoring) "moved" else "restored")
        val before = requireNotNull(vault().read())
        check(before.getString("revision") == proof.getString("revision"))
        check(contactRecordsHash(before.getJSONObject("data")) == proof.getString("recordsHash"))
        check(contactBackupHash(backup) == proof.getString("backupSHA256"))
        launch()
        check(contactRecordsHash(data()) == proof.getString("recordsHash"))
        if (restoring) {
            scenario("""
                (() => {
                    OrganizerTest.oeffneEinstellungen();
                    document.querySelector('#einst-tab-sicherheit').click();
                    NativeScenario.click('#papierkorb-liste button', 'Restore');
                    return {};
                })()
            """.trimIndent())
            saved()
            val restored = requireNotNull(vault().read())
            check(restored.getString("revision") != proof.getString("revision"))
            check(contactRecordsHash(restored.getJSONObject("data")) == proof.getString("originalRecordsHash"))
            check(contactBackupHash(backup) == proof.getString("backupSHA256"))
            storeReceipt(proof, "restored", restored)
            pass("cold Tablet launch restores the card and task link through the regular Trash action")
        } else {
            check(contactRecordsHash(data()) == proof.getString("originalRecordsHash"))
            check(contactBackupHash(backup) == proof.getString("backupSHA256"))
            pass("a second cold Tablet launch preserves the recovered card, task link and original checkpoint")
        }
        contactTrashCheckpointSha256 = proof.getString("backupSHA256")
    }

    private fun contactMerge(reopen: Boolean) {
        val runToken = options.getString("contactMergeRunToken") ?: error("Missing contact merge run token")
        check(runToken.matches(Regex("[0-9a-f]{32}")))
        val directory = targetContext.noBackupFilesDir
        val receipt = File(directory, "native-contact-merge-receipt.json")
        val backup = File(directory, "before-contact-merge.enc")
        val pid = android.os.Process.myPid()
        val source = targetContext.assets.open("projection.json").bufferedReader().use {
            JSONObject(it.readText()).getString("sourceHash")
        }
        if (reopen) {
            val proof = JSONObject(receipt.readText())
            check(proof.getString("sourceHash") == source && proof.getInt("pid") != pid)
            check(proof.getString("runToken") == runToken) { "Contact merge receipt belongs to a different run" }
            val persisted = requireNotNull(vault().read())
            check(persisted.getString("revision") == proof.getString("revision"))
            val expected = proof.getString("recordsHash")
            check(contactRecordsHash(persisted.getJSONObject("data")) == expected)
            check(contactBackupHash(backup) == proof.getString("backupSHA256"))
            launch()
            check(contactRecordsHash(data()) == expected)
            contactMergeCheckpointSha256 = proof.getString("backupSHA256")
            pass("a cold Tablet process reads the merged contact, task link and archived duplicate")
            return
        }

        check(!receipt.exists() && !backup.exists() && vault().read() == null) {
            "A fresh disposable test book is required"
        }
        launch()
        scenario("""
            (() => {
                const T = OrganizerTest, book = T.daten();
                const fixture = T.normalisiere({
                    kontakte: [
                        {id:'duplicate-a', uid:'duplicate-a-uid', vorname:'Same', nachname:'Person',
                         notiz:'Local note', email:'same@example.test'},
                        {id:'duplicate-b', uid:'duplicate-b-uid', vorname:'Same', nachname:'Person',
                         notiz:'Other note', firma:'Source Office', email:'same@example.test'}
                    ],
                    aufgaben: [{id:'duplicate-task', uid:'duplicate-task-uid',
                               titel:'Keep the task link', kontaktId:'duplicate-b'}]
                });
                book.kontakte = fixture.kontakte;
                book.aufgaben = fixture.aufgaben;
                book.einstellungen.papierkorb.an = true;
                T.planeSpeichern();
                return {};
            })()
        """.trimIndent())
        saved()
        val originalRevision = requireNotNull(vault().read()).getString("revision")
        val originalBytes = File(directory, "tablet-vault.enc").readBytes()
        scenario("""
            (() => {
                OrganizerTest.oeffneEinstellungen();
                document.querySelector('#einst-tab-adressen').click();
                NativeScenario.click('button', 'Merge duplicate contact cards');
                return {};
            })()
        """.trimIndent())
        waitFor("true duplicate is offered in the review") {
            value("!!document.querySelector('[data-import-entscheidung]')") == "true"
        }
        scenario("""
            (() => {
                const choice = document.querySelector('[data-import-entscheidung]');
                choice.value = 'merge';
                choice.dispatchEvent(new Event('change'));
                document.querySelector('[data-import-anwenden]').click();
                return {};
            })()
        """.trimIndent())
        waitFor("confirmed duplicate merged after its checkpoint") {
            value("OrganizerTest.daten().kontakte.length === 1 && OrganizerTest.daten().papierkorb.length === 1") == "true"
        }
        saved()
        val persisted = requireNotNull(vault().read())
        val book = persisted.getJSONObject("data")
        val contacts = book.getJSONArray("kontakte")
        check(contacts.length() == 1 && book.getJSONArray("papierkorb").length() == 1)
        val contact = contacts.getJSONObject(0)
        val note = contact.getString("notiz")
        check(note.contains("Local note") && note.contains("Other note"))
        check(book.getJSONArray("aufgaben").getJSONObject(0).getString("kontaktId") == contact.getString("id"))
        val revision = persisted.getString("revision")
        check(revision != originalRevision && originalBytes.contentEquals(backup.readBytes()))
        check(!File(directory, "before-contact-delete.enc").exists())
        val backupSha256 = contactBackupHash(backup)
        receipt.writeText(JSONObject().put("sourceHash", source).put("runToken", runToken).put("pid", pid)
            .put("revision", revision).put("recordsHash", contactRecordsHash(book)).put("backupSHA256", backupSha256).toString())
        contactMergeCheckpointSha256 = backupSha256
        pass("native SaveACK preserves both notes, linked task and independent encrypted merge checkpoint")
    }

    private fun contactPhoto(reopen: Boolean) {
        val runToken = options.getString("contactPhotoRunToken") ?: error("Missing local photo run token")
        check(runToken.matches(Regex("[0-9a-f]{32}")))
        val directory = targetContext.noBackupFilesDir
        val receipt = File(directory, "native-contact-photo-receipt.json")
        val backup = File(directory, "before-contact-photo.enc")
        val pid = android.os.Process.myPid()
        val source = targetContext.assets.open("projection.json").bufferedReader().use {
            JSONObject(it.readText()).getString("sourceHash")
        }
        fun openPhotoDialog() {
            raw("OrganizerTest.wechsel('adressen')")
            waitFor("the address register is available") {
                value("!!document.querySelector('[data-fokus=\"kontakt-register:P\"]')") == "true"
            }
            raw("document.querySelector('[data-fokus=\"kontakt-register:P\"]').click()")
            waitFor("the synthetic contact appears in the address list") {
                value("!!document.querySelector('[data-fokus=\"kontakt:synthetic-photo\"]')") == "true"
            }
            raw("document.querySelector('[data-fokus=\"kontakt:synthetic-photo\"]').click()")
            waitFor("the synthetic contact card exposes its photo action") {
                value("!!document.querySelector('.kontakt-karte .kontakt-foto-auswahl')") == "true"
            }
            raw("document.querySelector('.kontakt-karte .kontakt-foto-auswahl').click()")
        }
        if (reopen) {
            val proof = JSONObject(receipt.readText())
            check(proof.getString("sourceHash") == source && proof.getInt("pid") != pid)
            check(proof.getString("runToken") == runToken) { "Local photo receipt belongs to a different run" }
            val page = requireNotNull(vault().read())
            check(page.getString("revision") == proof.getString("revision"))
            check(contactRecordsHash(page.getJSONObject("data")) == proof.getString("recordsHash"))
            check(contactBackupHash(backup) == proof.getString("backupSHA256"))
            launch()
            check(contactRecordsHash(data()) == proof.getString("recordsHash"))
            openPhotoDialog()
            waitFor("WebView actually displays the restored contact photo") {
                value("""
                    (() => {
                        const image = document.querySelector('.kontakt-karte .kontakt-foto-auswahl img');
                        return image?.getAttribute('src') === OrganizerTest.daten().kontakte[0].foto &&
                            image.naturalWidth === 48;
                    })()
                """.trimIndent()) == "true"
            }
            localPhotoSha256 = proof.getString("backupSHA256")
            pass("a cold Tablet process reads and displays the saved photo with its old alternative")
            return
        }

        check(!receipt.exists() && !backup.exists() && vault().read() == null) {
            "A fresh disposable test book is required"
        }
        val oldPhoto = "iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAIAAADYYG7QAAAARUlEQVR4nO3OsQEAEADAMPz/M7slI0NzQeYef1mvA7dCUkgKSSEpJIWkkBSSQlJICkkhKSSFpJAUkkJSSApJISkkhaSQHEnhAV+0eRpfAAAAAElFTkSuQmCC"
        val newPhoto = "iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAIAAADYYG7QAAAARklEQVR4nO3OsQEAEADAMFzudLulI0NyQebY4yvrdeAmVISKUBEqQkWoCBWhIlSEilARKkJFqAgVoSJUhIpQESpCRagIlQPMPgDgNw6LvQAAAABJRU5ErkJggg=="
        val imagePrefix = "data:image/png;base64,"
        val name = "synthetic-contact-photo.png"
        val damaged = "synthetic-damaged-photo.png"
        val validBytes = android.util.Base64.decode(newPhoto, android.util.Base64.DEFAULT)
        val invalidBytes = "not a PNG".toByteArray()
        try {
            check(documentControl(name, photo = validBytes).contentEquals(validBytes))
            check(documentControl(damaged, photo = invalidBytes).contentEquals(invalidBytes))
            launch()
            scenario("""
                (() => {
                    const T = OrganizerTest, book = T.daten();
                    book.kontakte = T.normalisiere({kontakte:[{
                        id:'synthetic-photo', uid:'synthetic-photo-uid', vorname:'Synthetic',
                        nachname:'Photo', foto:'$imagePrefix$oldPhoto'
                    }]}).kontakte;
                    book.einstellungen.adressen.foto = true;
                    T.planeSpeichern();
                    return {};
                })()
            """.trimIndent())
            saved()
            val original = requireNotNull(vault().read())
            val live = File(directory, "tablet-vault.enc")
            val originalBytes = live.readBytes()
            fun requireOriginal() {
                check(!backup.exists() && originalBytes.contentEquals(live.readBytes()))
                check(data().getJSONArray("kontakte").getJSONObject(0).getString("foto") == imagePrefix + oldPhoto)
            }
            fun pick() {
                raw("NativeScenario.click('.kontakt-foto-dialog button', 'Choose local image…')")
                waitFor("contact photo ACTION_OPEN_DOCUMENT") { nodes().any { it.packageName?.toString()?.contains("documentsui") == true } }
            }
            openPhotoDialog()
            waitFor("no unrestricted HTML file chooser") {
                value("document.querySelector('.kontakt-foto-dialog input[type=file]')?.disabled === true") == "true"
            }
            pick()
            check(uiAutomation.performGlobalAction(android.accessibilityservice.AccessibilityService.GLOBAL_ACTION_BACK))
            val busy = MainActivity::class.java.getDeclaredField("documentBusy").apply { isAccessible = true }
            waitFor("Android chooser cancellation completes") {
                var idle = false
                runOnMainSync { idle = !busy.getBoolean(activity) }
                idle
            }
            requireOriginal()
            pick()
            selectProvider(); clickNode(damaged)
            waitFor("the malformed selection is reported by the normal photo dialog") {
                value("document.querySelector('.kontakt-foto-dialog .einst-warnung')?.textContent.includes('The photo could not be read.')") == "true"
            }
            requireOriginal()
            pick()
            selectProvider(); clickNode(name)
            waitFor("photo choice has completed its save and closed the dialog") {
                value("document.querySelector('.kontakt-foto-dialog') === null") == "true"
            }
            saved()
            val persisted = requireNotNull(vault().read())
            val book = persisted.getJSONObject("data")
            val contact = book.getJSONArray("kontakte").getJSONObject(0)
            check(contact.getString("foto") == imagePrefix + newPhoto && contact.getBoolean("fotoManuell"))
            check(contact.getJSONArray("fotoAlternativen").getJSONObject(0).getString("foto") == imagePrefix + oldPhoto)
            check(book.getJSONArray("papierkorb").length() == 0)
            val revision = persisted.getString("revision")
            check(revision != original.getString("revision") && originalBytes.contentEquals(backup.readBytes()))
            val backupSha256 = contactBackupHash(backup)
            receipt.writeText(JSONObject().put("sourceHash", source).put("runToken", runToken).put("pid", pid)
                .put("revision", revision).put("recordsHash", contactRecordsHash(book)).put("backupSHA256", backupSha256).toString())
            localPhotoSha256 = backupSha256
            pass("DocumentsUI cancellation and an invalid file preserve the original; native SaveACK preserves the chosen PNG")
        } finally {
            documentControl(name, delete = true)
            documentControl(damaged, delete = true)
        }
    }

    private fun contactPhotoDraft(reopen: Boolean) {
        val runToken = options.getString("contactPhotoDraftRunToken") ?: error("Missing draft photo run token")
        check(runToken.matches(Regex("[0-9a-f]{32}")))
        val directory = targetContext.noBackupFilesDir
        val receipt = File(directory, "native-contact-photo-draft-receipt.json")
        val backup = File(directory, "before-contact-photo.enc")
        val source = targetContext.assets.open("projection.json").bufferedReader().use {
            JSONObject(it.readText()).getString("sourceHash")
        }
        val pid = android.os.Process.myPid()
        val contactPhoto = "OrganizerTest.daten().kontakte[0]?.foto"
        val profilePhoto = "OrganizerTest.daten().eigenesProfil?.data?.foto"
        fun photosHash(book: JSONObject): String {
            val contact = book.getJSONArray("kontakte").getJSONObject(0)
            val profile = book.getJSONObject("eigenesProfil")
            return NativeDomainAcceptance.hash(JSONObject()
                .put("contactId", contact.getString("id")).put("contactPhoto", contact.getString("foto"))
                .put("profileId", profile.getString("id")).put("profilePhoto", profile.getJSONObject("data").getString("foto")))
        }
        if (reopen) {
            val saved = JSONObject(receipt.readText())
            check(saved.getString("sourceHash") == source && saved.getInt("pid") != pid)
            check(saved.getString("runToken") == runToken) { "Draft photo receipt belongs to a different run" }
            val persisted = requireNotNull(vault().read())
            check(saved.getString("revision") == persisted.getString("revision"))
            check(saved.getString("photosHash") == photosHash(persisted.getJSONObject("data")))
            launch()
            check(saved.getString("photosHash") == photosHash(data()))
            check(value("$contactPhoto?.startsWith('data:image/jpeg;base64,') === true") == "true")
            check(value("$profilePhoto?.startsWith('data:image/jpeg;base64,') === true") == "true")
            check(!backup.exists())
            localPhotoSha256 = saved.getString("photosHash")
            pass("a cold process reloads both scaled draft photos from the durable book")
            return
        }

        check(!receipt.exists() && !backup.exists() && vault().read() == null) {
            "A fresh disposable test book is required"
        }
        val filename = "synthetic-contact-draft.png"
        val bitmap = Bitmap.createBitmap(1280, 720, Bitmap.Config.ARGB_8888)
        val bytes = try {
            bitmap.eraseColor(android.graphics.Color.rgb(50, 100, 160))
            java.io.ByteArrayOutputStream().use {
                check(bitmap.compress(Bitmap.CompressFormat.PNG, 100, it))
                it.toByteArray()
            }
        } finally { bitmap.recycle() }
        try {
            check(documentControl(filename, photo = bytes).contentEquals(bytes))
            launch()
            raw("OrganizerTest.daten().einstellungen.adressen.foto = true; OrganizerTest.speichereJetzt()")
            saved()
            val live = File(directory, "tablet-vault.enc")
            val original = live.readBytes()
            fun pick(selector: String, label: String) {
                raw("NativeScenario.click('$selector', '$label')")
                waitFor("DocumentsUI image picker for the draft") {
                    nodes().any { it.packageName?.toString()?.contains("documentsui") == true }
                }
                selectProvider()
                clickNode(filename)
                waitFor("draft WebView displays the resized image") {
                    value("""
                        (() => {
                            const photo = document.querySelector('.kontakt-formular img.kontakt-foto.vorschau');
                            return photo?.naturalWidth === 480 && photo.naturalHeight === 270;
                        })()
                    """.trimIndent()) == "true"
                }
            }

            raw("OrganizerTest.wechsel('adressen')")
            waitFor("New action appears in the address tab") {
                value("Array.from(document.querySelectorAll('#kopf-links button')).some(btn => btn.textContent.trim() === 'New')") == "true"
            }
            raw("NativeScenario.click('#kopf-links button', 'New')")
            waitFor("contact draft is visible") { value("!!document.querySelector('.kontakt-formular.neu')") == "true" }
            raw("NativeScenario.set('#kontakt-nachname', 'Abel')")
            pick(".kontakt-formular button", "Choose photo…")
            check(original.contentEquals(live.readBytes()) && !backup.exists())
            check(value("OrganizerTest.daten().kontakte.length === 0") == "true")
            raw("NativeScenario.click('.kontakt-formular button', 'Remove photo')")
            check(value("document.querySelector('.kontakt-formular img.kontakt-foto.vorschau').classList.contains('verborgen')") == "true")
            pick(".kontakt-formular button", "Choose photo…")
            raw("NativeScenario.click('.kontakt-formular button', 'Create contact')")
            saved()
            check(value("$contactPhoto?.startsWith('data:image/jpeg;base64,') === true") == "true")
            val withContact = live.readBytes()

            raw("NativeScenario.click('#kopf-links button', 'Own profile')")
            waitFor("own-profile draft is visible") { value("!!document.querySelector('.kontakt-formular.eigenes-profil')") == "true" }
            raw("NativeScenario.set('#kontakt-nachname', 'Synthetic'); NativeScenario.click('.kontakt-formular button', 'Choose photo…')")
            waitFor("the regular own-profile photo dialog is visible") {
                value("!!document.querySelector('.kontakt-foto-dialog')") == "true"
            }
            pick(".kontakt-foto-dialog button", "Choose local image…")
            check(withContact.contentEquals(live.readBytes()) && !backup.exists())
            raw("NativeScenario.click('.kontakt-formular button', 'Save')")
            saved()
            val persisted = requireNotNull(vault().read())
            val book = persisted.getJSONObject("data")
            val contact = book.getJSONArray("kontakte").getJSONObject(0).getString("foto")
            check(contact.startsWith("data:image/jpeg;base64,"))
            check(book.getJSONObject("eigenesProfil").getJSONObject("data").getString("foto").startsWith("data:image/jpeg;base64,"))
            check(book.getJSONArray("papierkorb").length() == 0 && !backup.exists())
            val savedPhotosHash = photosHash(book)
            receipt.writeText(JSONObject().put("sourceHash", source).put("runToken", runToken).put("pid", pid)
                .put("revision", persisted.getString("revision")).put("photosHash", savedPhotosHash).toString())
            localPhotoSha256 = savedPhotosHash
            pass("both contact and own-profile photos stay in the draft until its normal SaveACK")
        } finally { documentControl(filename, delete = true) }
    }

    private fun contactPhotoChoice(reopen: Boolean) {
        val token = options.getString("contactPhotoChoiceRunToken") ?: error("Missing photo-choice run token")
        check(token.matches(Regex("[0-9a-f]{32}")))
        val source = JSONObject(targetContext.assets.open("projection.json").bufferedReader().use { it.readText() })
            .getString("sourceHash")
        val directory = targetContext.noBackupFilesDir
        val receiptFile = File(directory, "native-contact-photo-choice-receipt.enc")
        val live = File(directory, "tablet-vault.enc")
        fun hash(bytes: ByteArray) = java.security.MessageDigest.getInstance("SHA-256").digest(bytes)
            .joinToString("") { "%02x".format(it.toInt() and 255) }
        fun key(): SecretKey = (KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
            .getKey("magnolie-organizer-tablet-beta-vault-v1", null) as SecretKey).also {
            check(it.encoded == null) { "Contact-photo test requires the real non-exportable Keystore key" }
        }
        val crypto = io.gitlab.maik3531.magnolienotes.daten.DatenDateiKrypto({ key() })
        fun plaintext(file: File): ByteArray = crypto.entschluesseln(file.readBytes(), live.name)
        fun inspect() = JSONObject(value("NativeContactPhotoChoice.inspect()"))
        fun load(fixture: JSONObject) {
            raw(context.assets.open("contact-photo-choice.js").bufferedReader().use { it.readText() })
            raw("NativeContactPhotoChoice.load($fixture)")
        }
        fun visible(foto: String) {
            waitFor("decoded saved contact photo") {
                val state = inspect()
                state.getString("contactFoto") == foto && state.getString("cardPhoto") == foto &&
                    state.getBoolean("cardDecoded") && state.getBoolean("cardVisible")
            }
        }
        fun gallery(fixture: JSONObject, selected: String) {
            waitFor("three distinct decoded native photo alternatives") {
                val state = inspect()
                val rows = state.getJSONArray("gallery")
                val expected = fixture.getJSONArray("variants")
                state.getBoolean("dialogOpen") && rows.length() == 3 && (0 until expected.length()).all { index ->
                    val foto = expected.getJSONObject(index).getString("foto")
                    val matches = (0 until rows.length()).map(rows::getJSONObject).filter { it.getString("foto") == foto }
                    matches.size == 1 && matches.single().getBoolean("decoded") && matches.single().getBoolean("visible") &&
                        matches.single().getBoolean("pressed") == (foto == selected)
                }
            }
        }
        fun commands(requireCheckpoint: Boolean) {
            val names = JSONArray(value("NativeContactPhotoChoice.commands()"))
            val nativeNames = JSONArray(value("NativeContactPhotoChoice.nativeCommands()"))
            val allowed = setOf("mutations_snapshot", "speichern", "erinnerung_einrichten")
            for (stream in listOf(names, nativeNames)) {
                check((0 until stream.length()).all { stream.getString(it) in allowed }) {
                    "Ordinary photo choice issued a provider command or another unrelated command: $stream"
                }
                check((0 until stream.length()).count { stream.getString(it) == "mutations_snapshot" } ==
                    if (requireCheckpoint) 1 else 0) {
                    "The direct contact dialog did not forward the expected checkpoint to Android"
                }
            }
        }
        fun stopObserving() { raw("NativeContactPhotoChoice.stopObservation()") }
        if (reopen) {
            val encrypted = requireNotNull(AndroidOsStorageFileOps.read(receiptFile, MAX_BYTES + 1024))
            val receiptBytes = crypto.entschluesseln(encrypted, receiptFile.name)
            val receipt = try { JSONObject(String(receiptBytes, Charsets.UTF_8)) } finally { receiptBytes.fill(0) }
            ContactPhotoChoiceEvidence.receipt(receipt, token, source, android.os.Process.myPid())
            val checkpoint = File(directory, receipt.getString("checkpoint"))
            check(hash(live.readBytes()) == receipt.getString("liveCipherSHA256")) { "Saved live bytes changed before cold startup" }
            check(hash(checkpoint.readBytes()) == receipt.getString("checkpointCipherSHA256"))
            val decoded = plaintext(checkpoint)
            try { check(hash(decoded) == receipt.getString("checkpointPlainSHA256")) } finally { decoded.fill(0) }
            ContactPhotoChoiceEvidence.equal(receipt.getJSONObject("saved"), vault().read()!!,
                "Cold native storage differs from the acknowledged photo save")
            launch()
            val fixture = receipt.getJSONObject("fixture")
            load(fixture)
            scenario("NativeContactPhotoChoice.showContact()")
            visible(fixture.getString("selectedFoto"))
            ContactPhotoChoiceEvidence.equal(receipt.getJSONObject("saved").getJSONObject("data"), data(),
                "Cold WebView changed the saved photo, variants or unrelated book data")
            ContactPhotoChoiceEvidence.equal(receipt.getJSONObject("saved").getJSONObject("data"),
                vault().read()!!.getJSONObject("data"), "Cold startup changed the persisted contact book")
            raw("NativeContactPhotoChoice.startObservation()")
            try {
                tapExpression("NativeContactPhotoChoice.photoButton()")
                gallery(fixture, fixture.getString("selectedFoto"))
                tapExpression("NativeContactPhotoChoice.cancelButton()")
                waitFor("reopened photo dialog closed") { !inspect().getBoolean("dialogOpen") }
                commands(requireCheckpoint = false)
            } finally { stopObserving() }
            check(hash(checkpoint.readBytes()) == receipt.getString("checkpointCipherSHA256"))
            photoCheckpointSha256 = receipt.getString("checkpointCipherSHA256")
            pass("cold Android process preserves the selected decoded photo, both alternatives and the entire saved book",
                JSONObject().put("previousProcess", receipt.getInt("process")).put("process", android.os.Process.myPid())
                    .put("runToken", token).put("checkpointSHA256", receipt.getString("checkpointCipherSHA256")))
            return
        }

        check(!receiptFile.exists() && vault().read() == null) { "A fresh disposable test book is required" }
        launch()
        raw(context.assets.open("contact-photo-choice.js").bufferedReader().use { it.readText() })
        val fixture = scenario("NativeContactPhotoChoice.seed(${JSONObject.quote(token)})")
        saved()
        val probe = NativeContactPhotoCheckpoint(targetContext.noBackupFilesDir)
        val nativeVault = Vault(targetContext.noBackupFilesDir, { key() }, fileOps = probe)
        AndroidStore.io.submit {
            AndroidStore::class.java.getDeclaredField("instance").apply { isAccessible = true }.set(AndroidStore, nativeVault)
        }.get(10, TimeUnit.SECONDS)
        fun reload() {
            reloadVerified()
            load(fixture)
            scenario("NativeContactPhotoChoice.showContact()")
            saved()
            ContactPhotoChoiceEvidence.original(data(), fixture)
            ContactPhotoChoiceEvidence.equal(data(), vault().read()!!.getJSONObject("data"), "Fixture was not saved natively")
        }
        // Establish the oracle only after ordinary startup normalization and the
        // real native activation of the instrumented Vault, never after the choice.
        reload()
        fun open() {
            scenario("NativeContactPhotoChoice.showContact()")
            saved()
            visible(fixture.getString("originalFoto"))
            tapExpression("NativeContactPhotoChoice.photoButton()")
            gallery(fixture, fixture.getString("originalFoto"))
            raw("NativeContactPhotoChoice.startObservation()")
        }
        fun unchanged(cipher: ByteArray, book: JSONObject, boundary: String) {
            check(live.readBytes().contentEquals(cipher)) { "$boundary changed the live ciphertext" }
            ContactPhotoChoiceEvidence.equal(book, data(), "$boundary changed the visible book")
            ContactPhotoChoiceEvidence.equal(book, vault().read()!!.getJSONObject("data"), "$boundary changed the native book")
            ContactPhotoChoiceEvidence.original(data(), fixture)
        }
        open()
        val cancelledCipher = live.readBytes()
        val cancelledBook = data()
        try {
            tapExpression("NativeContactPhotoChoice.cancelButton()")
            waitFor("cancelled direct photo dialog") { !inspect().getBoolean("dialogOpen") }
            unchanged(cancelledCipher, cancelledBook, "Dialog cancellation")
            commands(requireCheckpoint = false)
            pass("native direct-photo dialog cancellation preserves the encrypted and visible book")
        } finally { stopObserving() }

        fun rejected(name: String, mode: NativeContactPhotoCheckpoint.Failure, invalidate: () -> Unit = {}) {
            open()
            probe.reset(mode)
            invalidate()
            val cipher = live.readBytes()
            val book = data()
            try {
                tapExpression("NativeContactPhotoChoice.option()")
                waitFor("explicit contact-photo checkpoint rejection") {
                    val state = inspect()
                    state.getBoolean("dialogOpen") && state.getString("dialogError").isNotEmpty() &&
                        state.getBoolean("controlsEnabled")
                }
                unchanged(cipher, book, name)
                commands(requireCheckpoint = true)
                when (mode) {
                    NativeContactPhotoCheckpoint.Failure.WRITE -> check(probe.writeFailures.get() > 0) {
                        "A frontend refusal cannot stand in for the native checkpoint write failure"
                    }
                    NativeContactPhotoCheckpoint.Failure.READBACK -> check(probe.writes.get() > 0 && probe.readFailures.get() > 0) {
                        "The actual encrypted checkpoint was not read back before acknowledgement"
                    }
                    NativeContactPhotoCheckpoint.Failure.NONE -> check(probe.writes.get() == 0) {
                        "A stale session or revision still created a checkpoint"
                    }
                }
                pass(name, JSONObject().put("nativeCheckpointWrites", probe.writes.get()).put("nativeCheckpointReads", probe.reads.get())
                    .put("writeFailures", probe.writeFailures.get()).put("readFailures", probe.readFailures.get()))
            } finally {
                probe.failure = NativeContactPhotoCheckpoint.Failure.NONE
                stopObserving()
            }
            reload()
        }
        rejected("native checkpoint write failure preserves the previous contact photo", NativeContactPhotoCheckpoint.Failure.WRITE)
        rejected("native checkpoint readback failure preserves the previous contact photo", NativeContactPhotoCheckpoint.Failure.READBACK)
        rejected("stale native session cannot change the contact photo", NativeContactPhotoCheckpoint.Failure.NONE) {
            AndroidStore.io.submit { nativeVault.openSession() }.get(10, TimeUnit.SECONDS)
        }
        rejected("stale native disk revision cannot change the contact photo", NativeContactPhotoCheckpoint.Failure.NONE) {
            AndroidStore.io.submit {
                // A separate real writer changes only the native revision. The
                // Activity's Vault deliberately retains its old active session.
                val other = Vault(targetContext.noBackupFilesDir, { key() }, fileOps = AndroidOsStorageFileOps)
                val loaded = other.openSession()
                other.activate(loaded.session)
                val current = loaded.value!!
                other.save(loaded.session, VaultJson.encode(current.getJSONObject("data"), MAX_BYTES / 2), current.getJSONArray("alarms"))
            }.get(10, TimeUnit.SECONDS)
        }

        open()
        probe.reset()
        val beforeCipher = live.readBytes()
        val beforePlain = plaintext(live)
        val beforeEnvelope = JSONObject(String(beforePlain, Charsets.UTF_8))
        val previousFiles = targetContext.noBackupFilesDir.listFiles()!!.filter { it.isFile && it.name.endsWith(".enc") && it != live }
            .associate { it.name to hash(it.readBytes()) }
        try {
            tapExpression("NativeContactPhotoChoice.option()")
            waitFor("direct photo choice, dialog close and completed contact timestamp") {
                val state = inspect()
                !state.getBoolean("dialogOpen") && state.getString("contactFoto") == fixture.getString("selectedFoto") &&
                    state.getBoolean("contactTimestampReady")
            }
            // kontaktZeit is calculated asynchronously and queues another save.
            // Wait for that work, then demand a new native durable-save ACK.
            saved()
            scenario("""(async () => {
                const contact = OrganizerTest.daten().kontakte.find(row => row.id === ${JSONObject.quote(fixture.getString("contactId"))});
                if (await OrganizerTest.kontaktInhaltszeit(contact) !== contact.geaendert)
                    throw Error('Saved contact timestamp does not describe the selected image');
                return {contactTimestampVerified: true};
            })()""".trimIndent())
            visible(fixture.getString("selectedFoto"))
            AndroidStore.io.submit {}.get(10, TimeUnit.SECONDS)
            val saved = vault().read()!!
            ContactPhotoChoiceEvidence.nativeSave(beforeEnvelope, saved, fixture)
            ContactPhotoChoiceEvidence.equal(saved.getJSONObject("data"), data(), "The displayed choice differs from the native save")
            check(!live.readBytes().contentEquals(beforeCipher))
            check(probe.writes.get() > 0 && probe.reads.get() > 0)
            val checkpoint = probe.checkpoints().single()
            check(checkpoint.name == ContactCheckpoint.PHOTO.filename && checkpoint.readBytes().contentEquals(beforeCipher))
            val checkpointPlain = plaintext(checkpoint)
            try {
                check(checkpointPlain.contentEquals(beforePlain)) { "Photo checkpoint is not the exact native pre-change envelope" }
            } finally { checkpointPlain.fill(0) }
            val currentFiles = targetContext.noBackupFilesDir.listFiles()!!.filter { it.isFile && it.name.endsWith(".enc") && it != live }
                .associate { it.name to hash(it.readBytes()) }
            check(currentFiles.keys == previousFiles.keys + checkpoint.name)
            check(previousFiles.all { (name, digest) -> name == checkpoint.name || currentFiles[name] == digest })
            check(targetContext.noBackupFilesDir.listFiles()!!.none { it.name.endsWith(".pending") })
            commands(requireCheckpoint = true)
            val receipt = JSONObject().put("schema", 1).put("runToken", token).put("sourceHash", source)
                .put("process", android.os.Process.myPid()).put("fixture", fixture).put("before", beforeEnvelope).put("saved", saved)
                .put("liveCipherSHA256", hash(live.readBytes())).put("checkpoint", checkpoint.name)
                .put("checkpointCipherSHA256", hash(checkpoint.readBytes())).put("checkpointPlainSHA256", hash(beforePlain))
            val receiptBytes = VaultJson.encode(receipt, MAX_BYTES).toByteArray(Charsets.UTF_8)
            val encrypted = try { crypto.verschluesseln(receiptBytes, receiptFile.name) } finally { receiptBytes.fill(0) }
            AndroidOsStorageFileOps.writeAndSync(receiptFile, encrypted, MAX_BYTES + 1024, exclusive = true)
            AndroidOsStorageFileOps.syncDirectory(directory)
            check(requireNotNull(AndroidOsStorageFileOps.read(receiptFile, MAX_BYTES + 1024)).contentEquals(encrypted))
            photoCheckpointSha256 = receipt.getString("checkpointCipherSHA256")
            pass("real Android checkpoint, durable photo selection and unchanged alternatives, providers, trash and other fields",
                JSONObject().put("checkpoint", checkpoint.name).put("nativeCheckpointWrites", probe.writes.get())
                    .put("nativeCheckpointReads", probe.reads.get()).put("runToken", token))
        } finally {
            beforePlain.fill(0)
            probe.failure = NativeContactPhotoCheckpoint.Failure.NONE
            stopObserving()
        }
    }

    /** Refs #919: the oracle is read from the test APK, never from normalized output. */
    private fun calendarMetadata(reopen: Boolean) {
        val fixture = context.assets.open("calendar-metadata-919.json").bufferedReader().use { JSONObject(it.readText()) }
        check(fixture.getInt("schema") == 1)
        val seed = fixture.getJSONObject("book")
        val edit = fixture.getJSONObject("edit")
        val editId = edit.getString("id")
        val fixtureRows = seed.getJSONArray("termine")
        val fixtureIds = (0 until fixtureRows.length()).map { fixtureRows.getJSONObject(it).getString("id") }
        check(fixtureIds.size >= 3 && fixtureIds.toSet().size == fixtureIds.size && editId in fixtureIds)

        fun requireFixture(book: JSONObject, edited: Boolean, boundary: String) {
            val rows = book.getJSONArray("termine")
            val actual = (0 until rows.length()).map(rows::getJSONObject)
            check(actual.size == fixtureIds.size && actual.map { it.getString("id") }.toSet() == fixtureIds.toSet()) {
                "$boundary changed calendar identities or merged separate appointments"
            }
            for (index in 0 until fixtureRows.length()) {
                val expected = JSONObject(fixtureRows.getJSONObject(index).toString())
                if (edited && expected.getString("id") == editId) expected.put("titel", edit.getString("title"))
                val row = actual.single { it.getString("id") == expected.getString("id") }
                val selected = JSONObject()
                for (field in expected.keys()) selected.put(field, row.get(field))
                NativeDomainAcceptance.requireEqual(expected, selected,
                    "$boundary changed complete fixture values for ${expected.getString("id")}")
            }
        }
        fun unaffected(book: JSONObject): JSONObject = JSONObject().apply {
            val rows = book.getJSONArray("termine")
            put("termine", JSONArray((0 until rows.length()).map(rows::getJSONObject).filter { it.getString("id") != editId }))
            for (field in listOf("aufgaben", "kontakte", "notizen", "jahrestage")) put(field, book.getJSONArray(field))
        }
        fun apkDigest(path: String): String {
            val digest = java.security.MessageDigest.getInstance("SHA-256")
            File(path).inputStream().use { input ->
                val buffer = ByteArray(64 * 1024)
                while (true) {
                    val count = input.read(buffer)
                    if (count < 0) break
                    digest.update(buffer, 0, count)
                }
            }
            return digest.digest().joinToString("") { "%02x".format(it.toInt() and 255) }
        }
        val sourceHash = targetContext.assets.open("projection.json").bufferedReader().use {
            JSONObject(it.readText()).getString("sourceHash")
        }
        val runToken = options.getString("calendarMetadataRunToken") ?: error("Missing metadata run token")
        check(runToken.matches(Regex("[0-9a-f]{32}")))
        val binding = JSONObject().put("schema", 1).put("fixtureHash", NativeDomainAcceptance.hash(fixture))
            .put("sourceHash", sourceHash).put("applicationId", targetContext.packageName)
            .put("appSha256", apkDigest(targetContext.applicationInfo.sourceDir))
            .put("testApkSha256", apkDigest(context.applicationInfo.sourceDir))
            .put("case", options.getString("case") ?: "legacy").put("runToken", runToken)
        calendarMetadataBinding = binding
        val directory = targetContext.noBackupFilesDir
        val receipt = File(directory, "native-calendar-metadata-reopen.enc")
        val crypto = io.gitlab.maik3531.magnolienotes.daten.DatenDateiKrypto({
            (KeyStore.getInstance("AndroidKeyStore").apply { load(null) }
                .getKey("magnolie-organizer-tablet-beta-vault-v1", null) as SecretKey).also {
                check(it.encoded == null) { "Calendar metadata test requires a non-exportable Keystore key" }
            }
        })
        if (reopen) {
            val encrypted = requireNotNull(AndroidOsStorageFileOps.read(receipt, MAX_BYTES + 1024))
            val bytes = crypto.entschluesseln(encrypted, receipt.name)
            val previous = try { JSONObject(String(bytes, Charsets.UTF_8)) } finally { bytes.fill(0) }
            NativeDomainAcceptance.requireEqual(binding, previous.getJSONObject("binding"),
                "Metadata save receipt belongs to a different fixture, source or APK")
            check(previous.getBoolean("saveAck") && previous.getBoolean("normalClose"))
            check(previous.getInt("process") != android.os.Process.myPid()) { "Metadata reopen reused the save process" }
            val expected = previous.getJSONObject("book")
            // launch() itself requests a save. Inspect the disk BEFORE starting
            // the WebView, so initialization cannot conceal lost persisted data.
            val before = vault().read() ?: error("Metadata book is missing before reopen")
            check(before.getString("revision") == previous.getString("revision")) { "Saved metadata revision changed before reopen" }
            requireFixture(before.getJSONObject("data"), edited = true, "Before WebView startup")
            NativeDomainAcceptance.requireEqual(expected, before.getJSONObject("data"),
                "Cold native readback changed the complete saved book")
            pass("fresh process reads the complete saved metadata book before WebView startup")
            launch()
            requireFixture(data(), edited = true, "Reopened WebView")
            val persisted = vault().read()!!.getJSONObject("data")
            requireFixture(persisted, edited = true, "After WebView startup SaveACK")
            NativeDomainAcceptance.requireEqual(expected, persisted, "WebView startup changed the complete saved book")
            NativeDomainAcceptance.requireSavedEqual(data(), persisted, "Reopened WebView differs from the native saved book")
            pass("cold WebView preserves full provider and sync values on the same appointments", binding)
            return
        }

        check(!receipt.exists()) { "Metadata suite requires a fresh save receipt" }
        val initial = vault().openSession()
        check(initial.value == null) { "Metadata fixture requires an empty disposable book; existing data is never replaced" }
        vault().activate(initial.session)
        // Seed an already saved book through the real encrypted native store.
        // Passing it through normalisiere first would hide the original defect.
        val seeded = vault().save(initial.session, seed.toString(), JSONArray())
        requireFixture(seeded.getJSONObject("data"), edited = false, "Native fixture seed")
        requireFixture(vault().read()!!.getJSONObject("data"), edited = false, "Native fixture readback")
        launch()
        requireFixture(data(), edited = false, "Initial WebView load")
        requireFixture(vault().read()!!.getJSONObject("data"), edited = false, "Initial WebView SaveACK")
        val untouched = unaffected(data())
        scenario("""
            (async () => {
                const T = OrganizerTest;
                const entry = T.daten().termine.find(item => item.id === ${JSONObject.quote(editId)});
                if (!entry) throw Error('Missing metadata appointment');
                await T.wechsel('kalender');
                T.oeffneTerminBlatt(entry, entry.datum);
                NativeScenario.set('#tb-titel', ${JSONObject.quote(edit.getString("title"))});
                document.querySelector('#tb-fertig').click();
                if (entry.titel !== ${JSONObject.quote(edit.getString("title"))}) throw Error('Metadata editor did not apply the title');
                return {id: entry.id, title: entry.titel};
            })()
        """.trimIndent())
        saved()
        val renderer = data()
        val stored = vault().read()!!.getJSONObject("data")
        requireFixture(renderer, edited = true, "Edited WebView")
        requireFixture(stored, edited = true, "Edited native SaveACK")
        NativeDomainAcceptance.requireEqual(untouched, unaffected(stored), "Metadata edit changed another appointment or collection")
        NativeDomainAcceptance.requireSavedEqual(renderer, stored, "Metadata editor SaveACK does not match the saved book")
        sendKeyDownUpSync(KeyEvent.KEYCODE_BACK)
        waitFor("normal Back closes the metadata book after its save guard") { observedMainDestroyed }
        // callActivityOnDestroy marks entry into the callback. This queued
        // main-thread barrier also waits for the callback to finish.
        runOnMainSync { check(activity.isDestroyed) { "Metadata activity has not completed normal close" } }
        val closed = vault().read() ?: error("Metadata book disappeared after normal close")
        requireFixture(closed.getJSONObject("data"), edited = true, "After normal close")
        NativeDomainAcceptance.requireEqual(stored, closed.getJSONObject("data"), "Normal close changed the saved metadata book")
        val complete = JSONObject().put("binding", binding).put("process", android.os.Process.myPid())
            .put("saveAck", true).put("normalClose", true).put("revision", closed.getString("revision"))
            .put("book", closed.getJSONObject("data"))
        val bytes = VaultJson.encode(complete, MAX_BYTES).toByteArray(Charsets.UTF_8)
        val encrypted = try { crypto.verschluesseln(bytes, receipt.name) } finally { bytes.fill(0) }
        AndroidOsStorageFileOps.writeAndSync(receipt, encrypted, MAX_BYTES + 1024, exclusive = true)
        AndroidOsStorageFileOps.syncDirectory(directory)
        check(requireNotNull(AndroidOsStorageFileOps.read(receipt, MAX_BYTES + 1024)).contentEquals(encrypted))
        pass("editor SaveACK and normal Back preserve complete provider and sync metadata", binding)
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
    private fun documentControl(name:String,text:String?=null,delete:Boolean=false,seconds:Long=20,photo:ByteArray?=null):ByteArray {
        val done=CountDownLatch(1); var bytes:ByteArray?=null
        val intent=Intent().setComponent(android.content.ComponentName(context.packageName,SyntheticDocumentControl::class.java.name))
            .addFlags(Intent.FLAG_INCLUDE_STOPPED_PACKAGES or Intent.FLAG_RECEIVER_FOREGROUND)
            .putExtra("name",name).putExtra("delete",delete)
        if(text!=null) intent.putExtra("text",text)
        if(photo!=null) intent.putExtra("photo",photo)
        targetContext.sendOrderedBroadcast(intent,null,object:android.content.BroadcastReceiver() {
            override fun onReceive(c:android.content.Context,i:Intent) {
                if(resultCode==Activity.RESULT_OK) bytes=getResultExtras(false)?.getByteArray("bytes")
                done.countDown()
            }
        },null,Activity.RESULT_CANCELED,null,null)
        check(done.await(seconds,TimeUnit.SECONDS)) {"Synthetic provider fixture control timed out"}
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
                if (document.querySelector('#ort-motiv-bestaetigen')) throw new Error('Unnecessary motif confirmation');
                const country = document.querySelector('#ort-land');
                for (const value of ['DE', 'FR']) {
                    country.value = value;
                    country.dispatchEvent(new Event('change', {bubbles:true}));
                }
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
                    ['DE', '1994-02-14', 'valentine-carnival-streamers', ['first-heart', 'second-heart', 'streamers', 'confetti']],
                    ['DE', '2024-02-14', 'valentine-carnival-streamers', ['first-heart', 'second-heart', 'streamers', 'confetti']],
                    ['DE', '2040-02-14', 'valentine-carnival', ['first-heart', 'second-heart', 'mask-outline', 'eyeholes', 'mouth']],
                    ['DE', '2027-02-08', 'carnival-streamers', ['streamers', 'confetti']],
                    ['DE', '2027-02-09', 'carnival-mask', ['mask-outline', 'eyeholes', 'mouth']],
                    ['DE', '2027-02-10', 'carnival-streamers', ['streamers', 'confetti']],
                    ['DE', '2028-02-28', 'carnival-streamers', ['streamers', 'confetti']],
                    ['DE', '2028-02-29', 'carnival-mask', ['mask-outline', 'eyeholes', 'mouth']],
                    ['DE', '2028-03-01', 'carnival-streamers', ['streamers', 'confetti']],
                    ['DE', '2026-11-22', 'memorial-gravestone', ['headstone', 'memorial-cross', 'stone-base']],
                    ['DE', '2028-11-26', 'memorial-gravestone', ['headstone', 'memorial-cross', 'stone-base']],
                    ['DE', '2026-11-21', null],
                    ['DE', '2026-11-23', null],
                    ['FR', '2026-11-22', null],
                    ['AT', '2026-11-22', null],
                    ['', '2026-11-22', null],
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
                    if (expected?.includes('carnival-streamers') &&
                        document.querySelector('.wo-tag[data-appearance-date="' + date + '"] [data-motif-part="mask-outline"]'))
                        throw new Error('Mask shown on a carnival neighboring day: ' + date);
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
                    ['', '2026-12-06', 0, ['boots']]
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
        check(proof.getJSONArray("cases").length() == 44)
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
        val beforeInvalidSaved=vault().read()!!.getJSONObject("data")
        check(calendarComparable(beforeInvalidSaved)==calendarComparable(SavedBookEpochExpectation.nativeBook(beforeInvalid,beforeInvalidSaved))) {"Calendar book differs from the saved book before invalid import beyond empty epoch placeholders"}
        val invalid=source.replace("UID:","UID:invalid-").replace("DTSTART;VALUE=DATE:19800229","DTSTART;VALUE=DATE:19800230")
        seedDocument("native-calendar-invalid.ics",invalid)
        openCalendarPicker(); selectProvider(); clickNode("native-calendar-invalid.ics")
        waitFor("atomic invalid calendar rejection") {value("document.querySelector('#tablet-status').textContent.includes('Import failed.')")=="true"}
        saved()
        check(calendarComparable(data())==calendarComparable(beforeInvalid)) {"Invalid later ICS component changed the live book"}
        check(calendarComparable(vault().read()!!.getJSONObject("data"))==calendarComparable(beforeInvalidSaved)) {"Invalid later ICS component changed the native saved book"}
        pass("invalid later ICS component is rejected atomically through the real file picker")

        documentControl("native-calendar-export.ics",delete=true)
        raw("window.__nativeCalendarExportSaved=false;window.__nativeCalendarExportObserver=new MutationObserver(()=>{if(document.querySelector('#tablet-status').textContent.includes('Saved.'))window.__nativeCalendarExportSaved=true;});window.__nativeCalendarExportObserver.observe(document.querySelector('#tablet-status'),{childList:true,subtree:true,characterData:true});")
        try {
            raw("Tablet.exportCalendar('ics-termine')")
            waitFor("calendar ACTION_CREATE_DOCUMENT without password") {
                check(nodes().none {it.isVisibleToUser && it.isPassword && it.packageName?.toString()==targetContext.packageName}) {"ICS export unexpectedly requested a password"}
                check(value("document.querySelector('#tablet-status').textContent.includes('Export failed.')")!="true") {"ICS export failed before opening its native destination picker"}
                nodes().any {it.packageName?.toString()?.contains("documentsui")==true}
            }
            selectProvider(); setNativeText("native-calendar-export.ics")
            check(value("window.__nativeCalendarExportSaved")=="false") {"ICS export acknowledged success before destination selection"}
            confirmDocumentDestination("native-calendar-export.ics")
            waitFor("native calendar export completion ACK") {value("window.__nativeCalendarExportSaved")=="true"}
        } finally {raw("window.__nativeCalendarExportObserver.disconnect()")}
        val bytes=documentControl("native-calendar-export.ics")
        val exported=ICalendarImport.decode(bytes,"UTC").appointments.single {it.getString("uid")==eventUid}
        val exportedRaw=(0 until exported.getJSONArray("icsRoundtrip").length()).map {exported.getJSONArray("icsRoundtrip").getString(it)}
        check(exportedRaw.containsAll(listOf("RRULE:FREQ=DAILY;COUNT=3","BEGIN:VALARM","TRIGGER:-PT15M","X-NATIVE-CALENDAR-OPAQUE;X-PARAM=alpha:keep"))) {"Real calendar export lost source recurrence/alarm metadata"}
        check(bytes.toString(Charsets.UTF_8).startsWith("BEGIN:VCALENDAR\r\n"))
        check(calendarComparable(data())==calendarComparable(beforeInvalid)) {"Calendar export changed the live book"}
        check(calendarComparable(vault().read()!!.getJSONObject("data"))==calendarComparable(beforeInvalidSaved)) {"Calendar export changed the native saved book"}
        check(SystemClock.elapsedRealtime()-started<120000) {"Calendar file stage exceeded its existing 120-second budget"}
        pass("real ICS ACTION_CREATE_DOCUMENT bytes parse after native completion without a password",JSONObject().put("exportedBytes",bytes.size).put("rawRecurrence",true).put("rawAlarm",true).put("elapsedMs",SystemClock.elapsedRealtime()-started))
    }
    /** Refs #947: the actual picker, native streams, shared merge and durable book.
     * Before each cold start prepare only an empty calendar fixture. No imported
     * record is seeded; all records must arrive through the real ICS picker. */
    private fun calendarDetachedFiles(phase: Int) {
        val started = SystemClock.elapsedRealtime()
        check(phase in 1..3) { "Unknown detached calendar file phase" }
        val runToken = options.getString("fileRunToken") ?: error("Missing native file run token")
        check(runToken.matches(Regex("[0-9a-f]{32}"))) { "Invalid native file run token" }
        val projectionSourceHash = JSONObject(targetContext.assets.open("projection.json")
            .bufferedReader().use { it.readText() }).getString("sourceHash")
        check(projectionSourceHash.matches(Regex("[0-9a-f]{64}"))) { "Invalid packaged projection source" }
        fun stageName(number: Int) = when (number) {
            1 -> "calendar-detached-files"
            2 -> "calendar-detached-files-repeat"
            3 -> "calendar-detached-files-reimport"
            else -> error("Unknown detached calendar stage")
        }
        fun boundedEvidence(name: String, limit: Int): ByteArray {
            val file = File(out, name)
            check(file.isFile && file.length() in 1L..limit.toLong()) { "Missing or oversized predecessor evidence: $name" }
            return file.readBytes().also { check(it.size in 1..limit) { "Predecessor evidence size changed: $name" } }
        }
        // Validate the entire completed file chain before app launch, native
        // fixture setup or any provider mutation. Never reconstruct an export.
        var checkpointChain: NativeDetachedCalendarCheckpoint? = null
        for (previousPhase in 1 until phase) {
            val previousName = stageName(previousPhase)
            val checkpoint = NativeDetachedCalendarCheckpoint(
                JSONObject(boundedEvidence("$previousName-receipt.json", 524288).toString(Charsets.UTF_8)),
                JSONObject(boundedEvidence("$previousName.json", 524288).toString(Charsets.UTF_8)),
                projectionSourceHash, runToken, previousPhase, checkpointChain)
            checkpoint.verifyBytes(boundedEvidence(checkpoint.fileName, 749999))
            checkpointChain = checkpoint
        }
        val predecessor = checkpointChain
        val token = predecessor?.fixture?.token ?: java.util.UUID.randomUUID().toString().take(8)
        val fixture = predecessor?.fixture ?: NativeDetachedCalendarFileFixture(token)
        val inputName = predecessor?.fileName ?: fixture.fileName
        val inputBytes = if (predecessor != null) boundedEvidence(inputName, 749999).also {
            predecessor.verifyBytes(it)
        } else fixture.source.toByteArray(Charsets.UTF_8)
        val inputText = Charsets.UTF_8.newDecoder().decode(java.nio.ByteBuffer.wrap(inputBytes)).toString()
        // files begins with calendar-files, so an existing synthetic book must
        // already be present. Snapshot it before the first fixture mutation.
        val originalEnvelope = vault().read() ?: error("Detached file stages require the preceding synthetic calendar book")
        val original = BookRestore.copy(originalEnvelope.getJSONObject("data"))
        val restoredOriginalExpected = fixture.expectedOriginalAfterRestore(original)
        val baselineEnvelope = fixture.emptyCalendarEnvelope(originalEnvelope)
        val baseline = baselineEnvelope.getJSONObject("data")
        val originalName = "947-$token-original.json"
        val names = mutableListOf(originalName, inputName)
        val rounds = JSONArray()
        val receiptName = stageName(phase) + "-receipt.json"
        val receipt = JSONObject().put("issue", 947).put("schemaVersion", 2).put("variants", 6)
            .put("phase", phase).put("token", token)
            .put("projectionSourceHash", projectionSourceHash).put("fileRunToken", runToken)
            .put("sourceSHA256", fixture.sourceSHA256).put("rounds", rounds)
            .put("baselineSetup", "native-fixture-before-cold-launch")
            .put("transport", "DocumentsUI/ContentResolver").put("completed", false)
        if (predecessor != null) receipt.put("predecessor", JSONObject().put("stage", stageName(phase - 1))
            .put("file", inputName).put("verifiedWire", predecessor.verifyBytes(inputBytes)))
        fun evidence() { File(out, receiptName).writeText(receipt.toString(2)) }
        fun hash(bytes: ByteArray) = java.security.MessageDigest.getInstance("SHA-256").digest(bytes)
            .joinToString("") { "%02x".format(java.util.Locale.ROOT, it.toInt() and 255) }
        fun savedBook(ensureSaved: Boolean = true): JSONObject {
            if (ensureSaved) saved()
            val renderer = data()
            val persisted = vault().read()!!.getJSONObject("data")
            check(calendarComparable(persisted) == calendarComparable(SavedBookEpochExpectation.nativeBook(renderer, persisted))) {
                "Detached calendar live data and native saved book differ"
            }
            return persisted
        }
        fun restore(name: String, expected: JSONObject) {
            val generation = MainActivity::class.java.getDeclaredField("generation").apply { isAccessible = true }
            val ready = MainActivity::class.java.getDeclaredField("ready").apply { isAccessible = true }
            val before = generation.getInt(activity)
            val beforeEpoch = vault().read()!!.getJSONObject("data").optString("syncEpoch")
            importFile(name)
            clickNode("android:id/button1")
            waitFor("fresh native book after confirmed synthetic restore") {
                var complete = false
                runOnMainSync { complete = generation.getInt(activity) > before && ready.getBoolean(activity) }
                complete
            }
            val persisted = savedBook()
            // A real restore deliberately changes sync authority. Check that
            // transition explicitly; never erase it from a whole-book diff.
            val epoch = persisted.getString("syncEpoch")
            check(epoch.matches(Regex("[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")) &&
                epoch != beforeEpoch && epoch != expected.optString("syncEpoch")) { "Restore reused its old synchronization epoch" }
            val meta = persisted.getJSONObject("syncMetadaten")
            val sync = persisted.getJSONObject("einstellungen").getJSONObject("sync")
            check(meta.getString("syncEpoch") == epoch && sync.getString("syncEpoch") == epoch &&
                meta.getBoolean("ersteSyncLoeschungsfrei") && sync.getBoolean("ersteSyncLoeschungsfrei")) {
                "Restore did not consistently reset native synchronization authority"
            }
            val restored = persisted.getJSONObject("syncNachRestore")
            check(restored.getBoolean("additiv") && restored.getBoolean("loeschungsfrei")) { "Restore lost its non-deleting synchronization boundary" }
            val comparisonGroups = listOf("termine", "aufgaben", "jahrestage", "kontakte", "notizen", "customOrganizer", "icsImportSources")
            fun collections(book: JSONObject) = JSONObject().also { result ->
                for (group in comparisonGroups) result.put(group, book.opt(group) ?: JSONObject.NULL)
            }
            val comparisonName = stageName(phase) + "-restore-comparison.json"
            val comparison = JSONObject().put("issue", 947).put("phase", phase)
                .put("projectionSourceHash", projectionSourceHash).put("fileRunToken", runToken)
                .put("original", collections(original)).put("expected", collections(expected))
                .put("actual", collections(persisted))
            File(out, comparisonName).writeText(VaultJson.encode(comparison, 524288))
            receipt.put("originalRestoreComparisonFile", comparisonName); evidence()
            for (group in comparisonGroups) {
                check(calendarComparable(persisted.opt(group)) == calendarComparable(expected.opt(group))) {
                    "Confirmed synthetic restore changed the expected collection: $group"
                }
            }
            check(calendarComparable(persisted.getJSONObject("einstellungen").opt("regional")) ==
                calendarComparable(expected.getJSONObject("einstellungen").opt("regional"))) { "Restore changed calendar locale or time zone" }
        }
        fun importCalendar(name: String, bytes: ByteArray, annualPresent: Boolean): JSONObject {
            val sourceHash = hash(bytes)
            val observationStarted = SystemClock.elapsedRealtime()
            val observationName = stageName(phase) + "-import-observation.json"
            val changes = JSONArray()
            val diagnosticErrors = JSONArray()
            val observation = JSONObject().put("issue", 947).put("stage", stageName(phase)).put("phase", phase)
                .put("sourceHash", projectionSourceHash).put("fileRunToken", runToken)
                .put("requestedFile", name).put("expectedSHA256", sourceHash)
                .put("changes", changes).put("diagnosticErrors", diagnosticErrors).put("completed", false)
            var lastWeb = JSONObject().put("unavailable", true)
            var lastWebAt = -1L
            var lastSignature = ""
            var waitPolls = 0
            var droppedChanges = 0
            fun diagnosticError(point: String, problem: Throwable) {
                try {
                    if (diagnosticErrors.length() < 8) diagnosticErrors.put(JSONObject()
                        .put("point", point).put("type", problem.javaClass.simpleName))
                } catch (_: Throwable) { /* Optional evidence never changes the import outcome. */ }
            }
            fun writeObservation() {
                try {
                    observation.put("waitPolls", waitPolls).put("droppedChanges", droppedChanges)
                    var encoded = observation.toString().toByteArray(Charsets.UTF_8)
                    while (encoded.size > 262144 && changes.length() > 2) {
                        changes.remove(1); droppedChanges++
                        observation.put("droppedChanges", droppedChanges)
                        encoded = observation.toString().toByteArray(Charsets.UTF_8)
                    }
                    check(encoded.size <= 262144) { "Import observation exceeds its diagnostic bound" }
                    File(out, observationName).writeBytes(encoded)
                } catch (problem: Throwable) { diagnosticError("write-observation", problem) }
            }
            fun nativeObservation(): JSONObject {
                var result = JSONObject()
                runOnMainSync {
                    try {
                        fun field(key: String) = MainActivity::class.java.getDeclaredField(key).apply { isAccessible = true }.get(activity)
                        fun session(value: DocumentSession?) = value?.let { JSONObject()
                            .put("idSHA256", hash(it.id.toByteArray(Charsets.UTF_8)))
                            .put("revisionSHA256", hash(it.revision.toByteArray(Charsets.UTF_8))) } ?: JSONObject.NULL
                        val generation = field("generation") as Int
                        val current = field("documentSession") as? DocumentSession
                        val requests = field("documentRequests") as DocumentRequests
                        val request = requests.active()
                        result = JSONObject().put("generation", generation).put("ready", field("ready"))
                            .put("documentBusy", field("documentBusy")).put("documentSession", session(current))
                            .put("restoreFenced", field("restoreFenced")).put("activityResumed", observedMainResumed)
                            .put("windowFocused", activity.hasWindowFocus())
                            .put("activeRequest", request?.let { JSONObject().put("code", it.code)
                                .put("format", it.format.name).put("export", it.export).put("exportFormat", it.exportFormat.name)
                                .put("generation", it.generation).put("generationEqual", it.generation == generation)
                                .put("pendingMatches", requests.matches(it.code)).put("session", session(it.session))
                                .put("sessionIdEqual", it.session.id == current?.id).put("revisionEqual", it.session.revision == current?.revision)
                                .put("requestIdSHA256", it.requestId?.let { id -> hash(id.toByteArray(Charsets.UTF_8)) } ?: JSONObject.NULL)
                            } ?: JSONObject.NULL)
                    } catch (problem: Throwable) { result = JSONObject().put("diagnosticError", problem.javaClass.simpleName) }
                }
                return result
            }
            fun uiObservation(): JSONObject {
                val root = uiAutomation.rootInActiveWindow
                val pending = java.util.ArrayDeque<AccessibilityNodeInfo>()
                if (root != null) pending.add(root)
                val labels = JSONArray(); val selectedNames = JSONArray(); val alerts = JSONArray()
                var visited = 0; var documentsVisible = false; var requestedVisible = false
                while (pending.isNotEmpty() && visited < 160) {
                    val node = pending.removeFirst(); visited++
                    for (index in 0 until minOf(node.childCount, 32)) if (pending.size < 160) node.getChild(index)?.let { pending.add(it) }
                    if (!node.isVisibleToUser) continue
                    val text = node.text?.toString().orEmpty()
                    val description = node.contentDescription?.toString().orEmpty()
                    val resource = node.viewIdResourceName.orEmpty()
                    if (node.packageName?.toString()?.contains("documentsui") == true) {
                        documentsVisible = true
                        if (text == name || description == name) requestedVisible = true
                        if ((text.isNotEmpty() || description.isNotEmpty()) && labels.length() < 16) labels.put(JSONObject()
                            .put("text", text.take(160)).put("description", description.take(160)).put("resource", resource.take(160)))
                        if ((node.isSelected || node.isChecked || node.parent?.isSelected == true) && selectedNames.length() < 16 &&
                            (text.isNotEmpty() || description.isNotEmpty())) selectedNames.put(text.ifEmpty { description }.take(160))
                    }
                    if (resource == "android:id/message" && alerts.length() < 4) alerts.put(text.take(256))
                }
                return JSONObject().put("activeWindowPackage", root?.packageName?.toString()?.take(160) ?: JSONObject.NULL)
                    .put("documentsUIVisible", documentsVisible).put("requestedFileVisible", requestedVisible)
                    .put("visibleLabels", labels).put("selectedNames", selectedNames).put("nativeAlerts", alerts)
                    .put("nodesExamined", visited).put("truncated", pending.isNotEmpty())
            }
            val webObservation = """
                (()=>{const d=OrganizerTest.daten();
                  const result={source:!!d.icsImportSources?.[${JSONObject.quote(sourceHash)}],status:document.querySelector('#tablet-status').textContent};
                  try {const keys=Object.keys(d.icsImportSources||{});
                    result.counts=Object.fromEntries(['termine','aufgaben','jahrestage','kontakte','notizen'].map(k=>[k,Array.isArray(d[k])?d[k].length:null]));
                    result.sourceKeys=keys.slice(0,16).map(k=>k.slice(0,160));result.sourceKeyCount=keys.length;
                    result.notices=[...document.querySelectorAll('#zettel,[role="alert"],[role="alertdialog"]')]
                      .filter(e=>!e.hidden&&e.getClientRects().length).slice(0,4).map(e=>(e.textContent||'').slice(0,256));
                  } catch(error) {result.diagnosticError=String(error).slice(0,256);} return result;})()
            """.trimIndent()
            fun observe(point: String, suppliedWeb: JSONObject? = null, readWeb: Boolean = true) {
                try {
                    if (point == "waiting") waitPolls++
                    val webResult = suppliedWeb ?: if (readWeb) try { JSONObject(value(webObservation)) }
                        catch (problem: Throwable) { diagnosticError("web-$point", problem); null } else null
                    if (webResult != null) {
                        lastWeb = JSONObject(webResult.toString()).put("status", webResult.optString("status").take(512))
                            .put("expectedSourcePresent", webResult.opt("source") ?: JSONObject.NULL)
                        lastWebAt = SystemClock.elapsedRealtime() - observationStarted
                    }
                    val state = JSONObject().put("native", nativeObservation()).put("web", lastWeb)
                    val signature = BookRestore.canonical(state)
                    if (point == "waiting" && signature == lastSignature) return
                    lastSignature = signature
                    state.put("point", point).put("elapsedMs", SystemClock.elapsedRealtime() - observationStarted)
                        .put("webObservedAtMs", lastWebAt)
                        .put("ui", try { uiObservation() } catch (problem: Throwable) { JSONObject().put("diagnosticError", problem.javaClass.simpleName) })
                    if (changes.length() >= 16) { changes.remove(1); droppedChanges++ }
                    changes.put(state); observation.put("last", state)
                    writeObservation()
                } catch (problem: Throwable) { diagnosticError(point, problem); writeObservation() }
            }
            try {
                observe("before-open-picker")
                openCalendarPicker()
                observe("picker-visible")
                selectProvider()
                observe("before-file-selection", readWeb = false)
                clickNode(name)
                observe("after-file-click")
                waitFor("detached ICS source merged by the native file result") {
                    // This is the existing condition's single WebView RPC. The
                    // extra fields are reads; diagnostics never supply its result.
                    val result = JSONObject(value(webObservation))
                    observe("waiting", result)
                    check(!result.getString("status").contains("Import failed.")) { "Detached calendar picker import was rejected" }
                    result.getBoolean("source")
                }
                val persisted = savedBook()
                fixture.assertBook(persisted, annualPresent)
                check(persisted.getJSONArray("termine").length() == fixture.appointmentCount &&
                    persisted.getJSONArray("aufgaben").length() == 0 &&
                    persisted.getJSONArray("jahrestage").length() == if (annualPresent) 1 else 0) { "Detached import added unexpected records" }
                val sources = persisted.getJSONObject("icsImportSources")
                check(sources.length() == 1 && sources.getJSONObject(sourceHash).getString("sourceSHA256") == sourceHash) {
                    "The actual imported file did not supply the sole saved source receipt"
                }
                val expectedSource = if (annualPresent) fixture.sourceId else "ics:" + hash("$name\n".toByteArray(Charsets.UTF_8))
                val expectedSourceName = if (annualPresent) fixture.calendarName else name
                for (group in listOf("termine", "jahrestage")) {
                    val records = persisted.getJSONArray(group)
                    for (index in 0 until records.length()) {
                        val record = records.getJSONObject(index)
                        check(record.getString("icsQuelleId") == expectedSource && record.getString("icsQuelleName") == expectedSourceName) {
                            "Detached calendar row retained a different file's source identity"
                        }
                    }
                }
                for (group in listOf("notizen", "kontakte", "customOrganizer")) {
                    check(calendarComparable(persisted.opt(group)) == calendarComparable(baseline.opt(group))) {
                        "Detached calendar import changed an unrelated book collection: $group"
                    }
                }
                val input = JSONObject().put("file", name).put("sha256", sourceHash)
                    .put("appointments", persisted.getJSONArray("termine").length())
                    .put("anniversaries", persisted.getJSONArray("jahrestage").length())
                    .put("ids", JSONObject(fixture.bookIds(persisted)))
                rounds.put(JSONObject().put("input", input)); evidence()
                observation.put("completed", true); observe("saved")
                return persisted
            } catch (problem: Throwable) {
                // Preserve this state before the enclosing finally cancels the
                // picker or replaces the book. Never let diagnostics mask it.
                try {
                    observation.put("failure", problem.javaClass.simpleName).put("failureMessage", problem.message?.take(256) ?: "")
                    observe("failure", readWeb = false)
                    val failureName = stageName(phase) + "-import-failure"
                    val captureStarted = SystemClock.elapsedRealtime()
                    try { dump(failureName); observation.put("failureUiDump", "$failureName-accessibility.txt") }
                    catch (diagnostics: Throwable) { diagnosticError("failure-ui-dump", diagnostics) }
                    try { capture(failureName, rendererDiagnostics = false); observation.put("failureScreenshot", "$failureName.png") }
                    catch (diagnostics: Throwable) { diagnosticError("failure-capture", diagnostics) }
                    observation.put("failureCaptureElapsedMs", SystemClock.elapsedRealtime() - captureStarted)
                    writeObservation()
                } catch (_: Throwable) { /* Keep the original error, including if evidence storage fails. */ }
                throw problem
            }
        }
        fun exportCalendar(name: String, expected: JSONObject, annualPresent: Boolean): ByteArray {
            documentControl(name, delete = true)
            names.add(name)
            raw("window.__detachedExportSaved=false;window.__detachedExportObserver=new MutationObserver(()=>{if(document.querySelector('#tablet-status').textContent.includes('Saved.'))window.__detachedExportSaved=true;});window.__detachedExportObserver.observe(document.querySelector('#tablet-status'),{childList:true,subtree:true,characterData:true});")
            try {
                raw("Tablet.exportCalendar('ics-termine')")
                waitFor("detached calendar ACTION_CREATE_DOCUMENT") {
                    check(nodes().none { it.isVisibleToUser && it.isPassword && it.packageName?.toString() == targetContext.packageName }) {
                        "Detached ICS export unexpectedly requested a password"
                    }
                    check(value("document.querySelector('#tablet-status').textContent.includes('Export failed.')") != "true") {
                        "Detached calendar export failed before destination selection"
                    }
                    nodes().any { it.packageName?.toString()?.contains("documentsui") == true }
                }
                selectProvider(); setNativeText(name)
                check(value("window.__detachedExportSaved") == "false") { "Detached export acknowledged success before file selection" }
                confirmDocumentDestination(name)
                waitFor("detached export native completion ACK") { value("window.__detachedExportSaved") == "true" }
            } finally { raw("window.__detachedExportObserver.disconnect()") }
            val bytes = documentControl(name)
            val wireProof = fixture.assertExport(bytes)
            fixture.assertDecoded(ICalendarImport.decode(bytes, "UTC", sourceName = name), annualPresent = false)
            val persisted = savedBook()
            fixture.assertBook(persisted, annualPresent, fixture.bookIds(expected))
            check(calendarComparable(persisted) == calendarComparable(expected)) { "Detached ICS export changed the saved book" }
            File(out, name).writeBytes(bytes)
            rounds.getJSONObject(rounds.length() - 1).put("output", JSONObject()
                .put("file", name).put("bytes", bytes.size).put("sha256", hash(bytes)).put("wire", wireProof))
            evidence()
            return bytes
        }
        var failure: Throwable? = null
        try {
            seedDocument(originalName, VaultJson.encode(original, MAX_BYTES / 2))
            seedDocument(inputName, inputText)
            check(documentControl(inputName).contentEquals(inputBytes)) { "Synthetic provider changed the actual incoming file bytes" }
            if (phase == 1) File(out, inputName).writeBytes(inputBytes)
            // This is test setup before a cold activity exists, never an ICS
            // result or a substitute for its merge/save. Existing consent and
            // native envelope fields are preserved by the fixture helper.
            vault().write(baselineEnvelope)
            check(calendarComparable(vault().read()) == calendarComparable(baselineEnvelope)) {
                "Native empty-calendar fixture did not survive exact disk readback"
            }
            launch() // Includes the real native save ACK and alarm projection.
            val initial = savedBook(ensureSaved = false)
            for (group in listOf("termine", "aufgaben", "jahrestage", "kontakte", "notizen", "customOrganizer", "icsImportSources")) {
                check(calendarComparable(initial.opt(group)) == calendarComparable(baseline.opt(group))) {
                    "Cold native bootstrap changed the empty calendar fixture or an unrelated collection: $group"
                }
            }
            check(calendarComparable(initial.getJSONObject("einstellungen").opt("regional")) ==
                calendarComparable(baseline.getJSONObject("einstellungen").opt("regional"))) {
                "Cold native fixture bootstrap changed calendar locale or time zone"
            }
            receipt.put("emptyCalendarBaselineConfirmed", true); evidence()
            val imported = importCalendar(inputName, inputBytes, annualPresent = phase == 1)
            pass(when (phase) {
                1 -> "six detached anniversary variants and an independent annual control reach the native saved book"
                2 -> "actual first native export is reimported into an empty calendar book"
                else -> "actual second native export is reimported into an empty calendar book"
            }, JSONObject().put("variants", 6).put("appointments", 18).put("anniversaries", if (phase == 1) 1 else 0)
                .put("file", inputName).put("sourceSHA256", hash(inputBytes)))
            if (phase <= 2) {
                val name = "947-$token-round-$phase.ics"
                val exported = exportCalendar(name, imported, annualPresent = phase == 1)
                pass("detached calendar native export $phase preserves the complete wire and saved book", JSONObject()
                    .put("appointments", 18).put("wireBytes", exported.size).put("sourceSHA256", hash(exported)))
            } else {
                reloadVerified()
                val reopened = savedBook()
                fixture.assertBook(reopened, annualPresent = false, expectedIds = fixture.bookIds(imported))
                check(calendarComparable(reopened) == calendarComparable(imported)) { "Detached ICS book changed when reopened" }
                pass("detached instance identities and exceptions survive native book reopening")
            }
        } catch (problem: Throwable) {
            failure = problem
            throw problem
        } finally {
            try {
                // A fixture write or startup failure also reaches this block.
                // Only the real JSON SAF restore can produce successful cleanup.
                check(::activity.isInitialized && ::web.isInitialized) { "Cannot confirm native original-book restore before activity initialization" }
                if (nodes().any { it.packageName?.toString()?.contains("documentsui") == true }) sendKeyDownUpSync(KeyEvent.KEYCODE_BACK)
                restore(originalName, restoredOriginalExpected)
                for (name in names.distinct()) documentControl(name, delete = true)
                receipt.put("originalBookRecordsRestored", true).put("restoreCreatedFreshSyncAuthority", true)
                    .put("syntheticDocumentsRemoved", true)
                evidence()
            } catch (cleanup: Throwable) {
                receipt.put("cleanupError", cleanup.javaClass.simpleName); evidence()
                if (failure != null) failure.addSuppressed(cleanup) else throw cleanup
            }
        }
        val elapsed = SystemClock.elapsedRealtime() - started
        check(elapsed < 120000) { "Detached calendar file stage exceeded its existing 120-second budget" }
        receipt.put("completed", true).put("elapsedMs", elapsed); evidence()
        pass("original synthetic records restored with fresh sync authority and detached SAF documents removed", JSONObject().put("elapsedMs", elapsed))
    }
    // #454: only the disposable restore suite supplies a token. Keep the receipt in app-private
    // storage and return the digest of the actual file bytes, never the envelope or its fields.
    private fun restoreToken() = requireNotNull(options.getString("restoreRunToken")).also {
        check(it.matches(Regex("[0-9a-f]{32}")))
    }
    private fun checkRestorePermissions() {
        for (permission in listOf(android.Manifest.permission.READ_CONTACTS, android.Manifest.permission.WRITE_CONTACTS,
                android.Manifest.permission.READ_CALENDAR, android.Manifest.permission.WRITE_CALENDAR)) {
            check(targetContext.checkSelfPermission(permission) == android.content.pm.PackageManager.PERMISSION_DENIED)
        }
    }
    private fun restoreReceipt(stage: String) = File(targetContext.noBackupFilesDir, "native-$stage-restart.json")
    private fun restoreHash(bytes: ByteArray) = java.security.MessageDigest.getInstance("SHA-256").digest(bytes)
        .joinToString("") { "%02x".format(java.util.Locale.ROOT, it.toInt() and 255) }
    private fun restoreHash(value: JSONObject) = restoreHash(BookRestore.canonical(value).toByteArray(Charsets.UTF_8))
    private fun restoreBackupHash(): String? {
        val file = File(targetContext.noBackupFilesDir, "before-import.enc")
        if (!file.exists()) return null
        check(file.isFile && file.length() > 0)
        return restoreHash(file.readBytes())
    }
    private fun restoreFingerprint(envelope: JSONObject): String {
        val book = envelope.getJSONObject("data")
        val fields = JSONObject()
        for (key in listOf("termine", "aufgaben", "jahrestage", "kontakte", "notizen", "notizbuecher",
                "customOrganizer", "icsImportSources", "syncEpoch", "syncMetadaten", "syncNachRestore",
                "geloescht", "tombstones", "baumKontaktGeloescht")) {
            if (book.has(key)) fields.put(key, book.get(key))
        }
        fields.put("syncSettings", book.getJSONObject("einstellungen").opt("sync") ?: JSONObject.NULL)
        fields.put("enabled", envelope.get("enabled")).put("customEnabled", envelope.get("customEnabled"))
        return restoreHash(fields)
    }
    private fun restoredEpoch(envelope: JSONObject, title: String): String {
        val book = envelope.getJSONObject("data")
        val epoch = BookRestore.persistedEpoch(book).toString()
        check(book.getString("syncEpoch") == epoch && book.getJSONArray("notizen").getJSONObject(0).getString("titel") == title)
        val meta = book.getJSONObject("syncMetadaten")
        val sync = book.getJSONObject("einstellungen").getJSONObject("sync")
        for (settings in listOf(meta, sync)) {
            check(settings.getString("syncEpoch") == epoch && settings.get("ersteSyncLoeschungsfrei") == true)
        }
        val boundary = book.getJSONObject("syncNachRestore")
        check(boundary.get("additiv") == true && boundary.get("loeschungsfrei") == true)
        check(envelope.get("enabled") == false && envelope.get("customEnabled") == false)
        return epoch
    }
    private fun recordRestoreCheckpoint(stage: String, title: String, prior: JSONObject, oldBackup: String?) {
        val envelope = requireNotNull(vault().read())
        val epoch = restoredEpoch(envelope, title)
        val before = prior.getJSONObject("data")
        check(epoch != before.optString("syncEpoch") && epoch != before.optJSONObject("syncMetadaten")?.optString("syncEpoch") &&
            epoch != before.optJSONObject("einstellungen")?.optJSONObject("sync")?.optString("syncEpoch"))
        val backup = requireNotNull(restoreBackupHash())
        check(backup != oldBackup)
        val proof = JSONObject().put("stage", stage).put("runToken", restoreToken()).put("sourceHash", calendarRepairSource())
            .put("pid", android.os.Process.myPid()).put("epoch", epoch).put("backupHash", backup)
            .put("fingerprint", restoreFingerprint(envelope)).put("envelopeHash", restoreHash(envelope))
        val file = restoreReceipt(stage)
        val bytes = proof.toString().toByteArray(Charsets.UTF_8)
        check(file.createNewFile())
        file.outputStream().use { it.write(bytes); it.fd.sync() }
        val stored = file.readBytes()
        check(stored.contentEquals(bytes))
        restoreCheckpointSha256 = restoreHash(stored)
        pass("durable restore checkpoint with fresh synchronization epoch")
    }
    private fun restoreAfterProcessRestart(stage: String, title: String) {
        val bytes = restoreReceipt(stage).readBytes()
        val proof = JSONObject(String(bytes, Charsets.UTF_8))
        check(proof.getString("stage") == stage && proof.getString("runToken") == restoreToken())
        check(proof.getString("sourceHash") == calendarRepairSource())
        check(proof.getInt("pid") > 0 && proof.getInt("pid") != android.os.Process.myPid())
        fun verify(envelope: JSONObject) {
            check(restoredEpoch(envelope, title) == proof.getString("epoch"))
            check(restoreFingerprint(envelope) == proof.getString("fingerprint"))
            check(restoreBackupHash() == proof.getString("backupHash"))
        }
        // launch() itself performs a save. Check the entire native envelope first.
        val before = requireNotNull(vault().read())
        check(restoreHash(before) == proof.getString("envelopeHash"))
        verify(before)
        launch()
        check(data().getJSONArray("notizen").getJSONObject(0).getString("titel") == title)
        saved()
        val after = requireNotNull(vault().read())
        verify(after)
        val persisted = after.getJSONObject("data")
        check(calendarComparable(persisted) == calendarComparable(SavedBookEpochExpectation.nativeBook(data(), persisted)))
        check(restoreReceipt(stage).readBytes().contentEquals(bytes))
        restoreCheckpointSha256 = restoreHash(bytes)
        pass("cold process restart preserves restored records, epoch, deletion boundary and backup")
    }
    private fun saf() {
        if (restoreReceiptOnly) {
            check(!restoreReceipt("saf").exists() && !restoreReceipt("fault").exists() && restoreBackupHash() == null)
            val notes = requireNotNull(vault().read()).getJSONObject("data").getJSONArray("notizen")
            check(notes.toString().contains("Synthetic native note") && notes.toString().contains("Keyboard"))
        }
        launch(); saved(); val original=data()
        val prior = if (restoreReceiptOnly) requireNotNull(vault().read()) else null
        if (prior != null) {
            val cancelled = JSONObject(original.toString())
            val first = cancelled.getJSONArray("notizen").getJSONObject(0)
            check(first.getString("titel") !in listOf("Synthetic cancelled replacement", "Synthetic restored B"))
            first.put("titel", "Synthetic cancelled replacement")
            seedDocument("cancel-import.json", cancelled.toString())
        } else seedDocument("cancel-import.json",original.toString())
        importFile("cancel-import.json"); clickNode("android:id/button2"); saved()
        check(data().getJSONArray("notizen").length()==original.getJSONArray("notizen").length())
        if (prior != null) {
            check(data().getJSONArray("notizen").getJSONObject(0).getString("titel") ==
                original.getJSONArray("notizen").getJSONObject(0).getString("titel"))
            check(restoreFingerprint(requireNotNull(vault().read())) == restoreFingerprint(prior))
            check(restoreBackupHash() == null)
        }
        pass("SAF selection and native restore cancellation")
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
        if (prior != null) recordRestoreCheckpoint("saf", "Synthetic restored B", prior, null)
        else capture("saf-restored")
    }
    private fun fault() {
        val oldBackup = if (restoreReceiptOnly) {
            check(!restoreReceipt("fault").exists())
            val proof = JSONObject(restoreReceipt("saf").readText())
            check(proof.getString("runToken") == restoreToken() && proof.getString("stage") == "saf" &&
                proof.getString("sourceHash") == calendarRepairSource())
            val envelope = requireNotNull(vault().read())
            check(restoredEpoch(envelope, "Synthetic restored B") == proof.getString("epoch"))
            check(restoreFingerprint(envelope) == proof.getString("fingerprint"))
            proof.getString("backupHash").also { check(it == restoreBackupHash()) }
        } else null
        launch(); saved()
        val key=KeyStore.getInstance("AndroidKeyStore").apply {load(null)}.getKey("magnolie-organizer-tablet-beta-vault-v1",null) as SecretKey
        val armed=java.util.concurrent.atomic.AtomicBoolean(false)
        val faultVault=Vault(targetContext.noBackupFilesDir,{key},{if(it=="rename" && armed.compareAndSet(true,false)) throw java.io.IOException("INSTRUMENTATION_ONLY_POST_RENAME")},fileOps=AndroidOsStorageFileOps)
        AndroidStore.io.submit {AndroidStore::class.java.getDeclaredField("instance").apply {isAccessible=true}.set(AndroidStore,faultVault)}.get(10,TimeUnit.SECONDS)
        reloadVerified(); saved()
        val prior = if (restoreReceiptOnly) requireNotNull(faultVault.read()) else null
        val b=data(); b.getJSONArray("notizen").getJSONObject(0).put("titel","Synthetic fault B")
        seedDocument("fault-import.json",b.toString()); importFile("fault-import.json"); armed.set(true); clickNode("android:id/button1")
        waitFor("post-rename native fence") {value("document.querySelector('#schreibtisch').inert")=="true"}
        check(faultVault.read()!!.getJSONObject("data").getJSONArray("notizen").getJSONObject(0).getString("titel")=="Synthetic fault B")
        js("Tablet.receive({callback:'cancelled',payload:{}}); Tablet.receive({callback:'error',payload:'late cancellation'}); OrganizerTest.daten().notizen[0].titel='STALE A'; Tablet.flush(); OrganizerTest.speichereJetzt(); return true")
        SystemClock.sleep(700)
        check(faultVault.read()!!.getJSONObject("data").getJSONArray("notizen").getJSONObject(0).getString("titel")=="Synthetic fault B")
        if (restoreReceiptOnly) check(!armed.get()) else capture("a2-post-rename-fenced")
        pass("actual Android post-rename checkpoint, native host fence and stale UI rejection")
        reloadVerified(); check(value("OrganizerTest.daten().notizen[0].titel")==JSONObject.quote("Synthetic fault B"))
        saved(); pass("fresh generation/readback restores B, not A")
        if (prior != null) recordRestoreCheckpoint("fault", "Synthetic fault B", prior, oldBackup)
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
        openAreaPrint(section, expected, selection)
        savePrintedPdf(filename)
    }

    private fun openAreaPrint(section: String, expected: String, selection: String) {
        raw("OrganizerTest.oeffneDruckvorschau(null, '$section')")
        raw(selection)
        waitFor("print preview contains the saved $section fixture", 12) {
            value("document.querySelector('#druck-schleier .druck-vorschau')?.textContent.includes(${JSONObject.quote(expected)})") == "true"
        }
        raw("document.querySelector('#druck-schleier .druck-fuss button').click()")
    }

    private fun handbookProgress(code: Int) {
        if (handbookPrintMemoryOnly && android.os.Build.VERSION.SDK_INT == 35) sendStatus(code, Bundle())
    }

    private fun handbook() {
        launch()
        val organizerState = value("JSON.stringify(OrganizerTest.daten())")
        val originalOrientation = activity.requestedOrientation
        val ownerField = MainActivity::class.java.getDeclaredField("handbook").apply { isAccessible = true }
        val dialogField = TabletHandbook::class.java.getDeclaredField("dialog").apply { isAccessible = true }
        fun dialog() = dialogField.get(ownerField.get(activity)) as? android.app.Dialog
        fun webView(view: android.view.View): WebView? = when (view) {
            is WebView -> view
            is android.view.ViewGroup -> (0 until view.childCount).firstNotNullOfOrNull { webView(view.getChildAt(it)) }
            else -> null
        }
        var reader: WebView? = null
        fun evaluate(expression: String): String = raw(expression, requireNotNull(reader))
        // Closeable.use keeps the original failure if cleanup also fails.
        java.io.Closeable {
            runOnMainSync {
                dialog()?.dismiss()
                activity.requestedOrientation = originalOrientation
            }
        }.use {
            raw("MagnolieI18n.setLocale('ar'); OrganizerTest.oeffneEinstellungen(); document.querySelector('#einst-tab-ueber').click()")
            raw("window.__handbookClicks=0; document.getElementById('tablet-manual-open').addEventListener('click', event => { if (event.isTrusted) window.__handbookClicks++; })")
            tapExpression("document.getElementById('tablet-manual-open')")
            waitFor("trusted click on the visible handbook entry", 5) { raw("window.__handbookClicks") == "1" }
            waitFor("isolated native handbook WebView") {
                runOnMainSync { reader = dialog()?.window?.decorView?.let(::webView) }
                reader != null
            }
            waitFor("Arabic offline handbook") {
                evaluate("!!window.Handbuch && document.documentElement.lang === 'ar' && document.documentElement.dir === 'rtl'") == "true"
            }
            check(evaluate("location.origin === 'https://magnolie-handbuch.invalid' && !window.App && !window.TabletNative && !!window.HandbookPrint") == "true")
            handbookProgress(101)
            evaluate("""
                (() => {
                    window.assetProof = false;
                    Promise.all(['kaffee-qr.png','maik-walter.jpg'].map(name => {
                        const image = new Image(); image.src = name;
                        return image.decode().then(() => image.naturalWidth > 0);
                    })).then(ok => { window.assetProof = ok.every(Boolean); });
                    Handbuch.oeffneBuch();
                    return Handbuch.blaettereZuId('searching-with-ctrl-f');
                })()
            """.trimIndent()).also { check(it == "true") }
            waitFor("protected images loaded in the local reader") { evaluate("window.assetProof") == "true" }
            // Match the localized chapter itself, not a shortcut in a neighbouring page.
            // The shared reader can display one or two sheets depending on its edition.
            val searchVisible = """
                (() => {
                    const topic = Handbuch.seiten().find(page => page.id === 'searching-with-ctrl-f');
                    return document.documentElement.lang === 'ar' && document.documentElement.dir === 'rtl' &&
                        !document.getElementById('buch').classList.contains('groessenwechsel') &&
                        !!topic?.titel && Array.from(document.querySelectorAll('#seiten .seiten-kopf h2'))
                            .some(title => title.getClientRects().length > 0 && title.textContent === topic.titel);
                })()
            """.trimIndent()
            pass("Tablet About opens the offline Arabic handbook without access to the organizer bridge")
            runOnMainSync { activity.requestedOrientation = android.content.pm.ActivityInfo.SCREEN_ORIENTATION_PORTRAIT }
            waitFor("portrait search topic") {
                evaluate("innerHeight > innerWidth && $searchVisible") == "true"
            }
            handbookProgress(102)
            runOnMainSync { activity.requestedOrientation = android.content.pm.ActivityInfo.SCREEN_ORIENTATION_LANDSCAPE }
            waitFor("same topic in the landscape spread") {
                evaluate("innerWidth > innerHeight && !document.getElementById('buch').classList.contains('einzelseite') && $searchVisible") == "true" &&
                    (!handbookPrintMemoryOnly || android.os.Build.VERSION.SDK_INT != 35 || evaluate("""
                        (() => {
                            if (window.rotationAssetProof === undefined) {
                                window.rotationAssetProof = false;
                                Promise.all(['kaffee-qr.png','maik-walter.jpg'].map(name => {
                                    const image = new Image(); image.src = name;
                                    return image.decode().then(() => image.naturalWidth > 0);
                                })).then(ok => { window.rotationAssetProof = ok.every(Boolean); });
                            }
                            return window.rotationAssetProof === true;
                        })()
                    """.trimIndent()) == "true")
            }
            handbookProgress(103)
            pass("Android rotation preserves the Arabic reading location and both protected images")
            handbookProgress(104)
            evaluate("document.getElementById('knopf-drucken').click(); true")
            handbookProgress(105)
            waitFor("Android print spooler for the handbook", 40) {
                nodes().any { it.isVisibleToUser && it.packageName?.toString() == "com.android.printspooler" }
            }
            handbookProgress(106)
            sendKeyDownUpSync(KeyEvent.KEYCODE_BACK)
            waitFor("return to handbook from print") { observedMainResumed && evaluate(searchVisible) == "true" }
            handbookProgress(107)
            pass("Shared handbook print opens the Android print spooler and returns to the same topic")
            if (handbookPrintMemoryOnly) {
                waitForPrintRelease()
                handbookProgress(108)
                handbookPrintControl(HandbookOperation.RESET)
                java.io.Closeable { handbookPrintControl(HandbookOperation.RELEASE) }.use {
                    handbookProgress(109)
                    evaluate("document.getElementById('knopf-drucken').click(); true")
                    handbookProgress(110)
                    writePrintedPdf(HandbookPrintFixture.NAME)
                    handbookProgress(115)
                    waitForPrintRelease()
                    handbookProgress(116)
                    val receipt = handbookPrintControl(HandbookOperation.INSPECT)
                    handbookProgress(117)
                    val sha = requireNotNull(receipt.getString("sha256"))
                    val pages = receipt.getInt("pages")
                    val bytes = receipt.getLong("bytes")
                    check(sha.matches(Regex("[0-9a-f]{64}")) && pages > 0 && bytes > 0L)
                    check(evaluate(searchVisible) == "true")
                    handbookPrintResult = JSONObject().put("sha256", sha).put("pages", pages).put("bytes", bytes)
                    pass("Android handbook PDF uses landscape A4 with readable text on every sheet")
                    handbookProgress(118)
                }
                handbookProgress(119)
            }
            sendKeyDownUpSync(KeyEvent.KEYCODE_BACK)
            waitFor("back to the Organizer About pane") {
                var closed = false
                runOnMainSync { closed = dialog() == null }
                closed && value("!!document.querySelector('#tablet-manual-open')?.getClientRects().length") == "true"
            }
            handbookProgress(120)
            check(value("JSON.stringify(OrganizerTest.daten())") == organizerState)
            pass("Android Back returns to the unchanged organizer book")
        }
    }

    private enum class HandbookOperation { RESET, INSPECT, RELEASE }

    private fun handbookPrintControl(operation: HandbookOperation): Bundle {
        val done = CountDownLatch(1)
        var result: Bundle? = null
        var status = Activity.RESULT_CANCELED
        val request = Intent().setComponent(android.content.ComponentName(context.packageName, SyntheticDocumentControl::class.java.name))
            .addFlags(Intent.FLAG_INCLUDE_STOPPED_PACKAGES)
            .putExtra("name", HandbookPrintFixture.NAME)
            .putExtra("delete", operation != HandbookOperation.INSPECT)
        targetContext.sendOrderedBroadcast(request, null, object : android.content.BroadcastReceiver() {
            override fun onReceive(c: android.content.Context, i: Intent) {
                status = resultCode
                if (status == Activity.RESULT_OK) result = getResultExtras(false) ?: Bundle()
                done.countDown()
            }
        }, null, Activity.RESULT_CANCELED, null, null)
        // Separate throw sites are the only diagnostics in the existing failureLine field.
        if (!done.await(45, TimeUnit.SECONDS)) when (operation) {
            HandbookOperation.RESET -> throw IllegalStateException()
            HandbookOperation.INSPECT -> throw IllegalStateException()
            HandbookOperation.RELEASE -> throw IllegalStateException()
        }
        result?.let { return it }
        val fault = HandbookPrintFixture.Fault.values().firstOrNull { it.code == status }
        if (operation == HandbookOperation.RESET) {
            if (fault == HandbookPrintFixture.Fault.CONTROL) throw IllegalStateException()
            throw IllegalStateException()
        }
        if (operation == HandbookOperation.RELEASE) {
            if (fault == HandbookPrintFixture.Fault.CONTROL) throw IllegalStateException()
            throw IllegalStateException()
        }
        when (fault) {
            HandbookPrintFixture.Fault.ABSENT -> throw IllegalStateException()
            HandbookPrintFixture.Fault.EMPTY -> throw IllegalStateException()
            HandbookPrintFixture.Fault.SIZE -> throw IllegalStateException()
            HandbookPrintFixture.Fault.NO_PAGES -> throw IllegalStateException()
            HandbookPrintFixture.Fault.FORMAT -> throw IllegalStateException()
            HandbookPrintFixture.Fault.NO_TEXT -> throw IllegalStateException()
            HandbookPrintFixture.Fault.CHANGED -> throw IllegalStateException()
            HandbookPrintFixture.Fault.RENDERER -> throw IllegalStateException()
            HandbookPrintFixture.Fault.READBACK -> throw IllegalStateException()
            HandbookPrintFixture.Fault.CONTROL -> throw IllegalStateException()
            HandbookPrintFixture.Fault.NO_STREAM -> throw IllegalStateException()
            HandbookPrintFixture.Fault.PIPE -> throw IllegalStateException()
            HandbookPrintFixture.Fault.DUPLICATE -> throw IllegalStateException()
            HandbookPrintFixture.Fault.DEADLINE -> throw IllegalStateException()
            HandbookPrintFixture.Fault.RECEIVE -> throw IllegalStateException()
            HandbookPrintFixture.Fault.INCOMPLETE -> throw IllegalStateException()
            HandbookPrintFixture.Fault.MISMATCH -> throw IllegalStateException()
            HandbookPrintFixture.Fault.RENDER_FD -> throw IllegalStateException()
            HandbookPrintFixture.Fault.PAGE_COUNT -> throw IllegalStateException()
            HandbookPrintFixture.Fault.PAGE_OPEN -> throw IllegalStateException()
            HandbookPrintFixture.Fault.PAGE_SIZE -> throw IllegalStateException()
            HandbookPrintFixture.Fault.PAGE_TEXT -> throw IllegalStateException()
            HandbookPrintFixture.Fault.PAGE_CLOSE -> throw IllegalStateException()
            HandbookPrintFixture.Fault.RENDER_CLOSE -> throw IllegalStateException()
            null -> throw IllegalStateException()
        }
    }

    private fun waitForPrintRelease() {
        val printViews = MainActivity::class.java.getDeclaredField("printViews").apply { isAccessible = true }
        val printing = MainActivity::class.java.getDeclaredField("printing").apply { isAccessible = true }
        waitFor("Organizer resumes and releases its print WebView") {
            var released = false
            runOnMainSync { released = observedMainResumed && !printing.getBoolean(activity) &&
                (printViews.get(activity) as Collection<*>).isEmpty() }
            released
        }
    }

    private fun printLifecycle() {
        if (printSafReceiptOnly) {
            check(android.os.Build.VERSION.SDK_INT >= 35) { "PDF text inspection requires Android API 35" }
            check(options.getString("printSafRunToken")?.matches(Regex("[0-9a-f]{32}")) == true)
        }
        launch()
        val title = "Synthetic print lifecycle calendar"
        val displayedMonthDate = """(() => {
            const {jahr, monat} = OrganizerTest.zustand().kalender;
            return jahr + '-' + String(monat + 1).padStart(2, '0') + '-15';
        })()""".trimIndent()
        val appointment = scenario("NativeScenario.calendar($displayedMonthDate, ${JSONObject.quote(title)})")
        val id = appointment.getString("id")
        saved()
        fun storedAppointment(): JSONObject {
            val rows = requireNotNull(vault().read()).getJSONObject("data").getJSONArray("termine")
            return (0 until rows.length()).map(rows::getJSONObject).single { it.getString("id") == id }
        }
        val original = if (printSafReceiptOnly) {
            // Compare against a normally loaded and saved record, rather than a pre-normalization draft.
            reloadVerified()
            saved()
            BookRestore.canonical(storedAppointment())
        } else null
        val selection = "NativeScenario.click('#druck-schleier button', 'All')"
        openAreaPrint("kalender", title, selection)
        waitFor("Android print spooler before cancellation") {
            nodes().any { it.isVisibleToUser && it.packageName?.toString() == "com.android.printspooler" }
        }
        sendKeyDownUpSync(KeyEvent.KEYCODE_BACK)
        waitForPrintRelease()
        pass("Android print cancellation retires the print WebView")

        val filename = "tablet-print-lifecycle.pdf"
        documentControl(filename, delete = true)
        openAreaPrint("kalender", title, selection)
        val pdf = try {
            savePrintedPdf(filename) {
                if (printSafReceiptOnly) waitForPrintRelease()
            }
        } finally {
            if (printSafReceiptOnly) documentControl(filename, delete = true)
        }
        if (printSafReceiptOnly) {
            verifyPrintedAppointment(pdf, title)
            pass("the SAF PDF text layer contains the printed appointment")
        } else {
            waitForPrintRelease()
        }
        saved()
        val originalActivity = activity
        sendKeyDownUpSync(KeyEvent.KEYCODE_BACK)
        waitFor("normal Back destroys the original Organizer activity") { observedMainDestroyed }
        launch()
        check(activity !== originalActivity)
        val records = vault().read()!!.getJSONObject("data").getJSONArray("termine")
        check((0 until records.length()).count {
            val row = records.getJSONObject(it)
            row.optString("id") == id && row.optString("titel") == title
        } == 1) { "Print cancellation and PDF completion changed the stored calendar appointment" }
        check(value("OrganizerTest.daten().termine.some(t=>t.id===${JSONObject.quote(id)} && t.titel===${JSONObject.quote(title)})") == "true")
        if (printSafReceiptOnly) {
            saved()
            check(BookRestore.canonical(storedAppointment()) == original)
            val displayed = data().getJSONArray("termine")
            val row = (0 until displayed.length()).map(displayed::getJSONObject).single { it.getString("id") == id }
            check(BookRestore.canonical(row) == original)
            pass("SaveACK and the fresh Activity retain the entire normalized appointment")
            val webview = requireNotNull(androidx.webkit.WebViewCompat.getCurrentWebViewPackage(targetContext))
            val app = targetContext.packageManager.getPackageInfo(targetContext.packageName, 0)
            printSafResult = JSONObject()
                .put("pdfSHA256", java.security.MessageDigest.getInstance("SHA-256")
                    .digest(pdf).joinToString("") { "%02x".format(it) })
                .put("pdfBytes", pdf.size)
                .put("androidApi", android.os.Build.VERSION.SDK_INT)
                .put("webViewVersion", webview.versionName)
                .put("appVersion", app.versionName)
        }
        pass("the same calendar appointment is visible and stored after normal Back and reopen")
    }

    @androidx.annotation.RequiresApi(35)
    private fun verifyPrintedAppointment(pdf: ByteArray, title: String) {
        // PdfRenderer requires a seekable descriptor. The readback copy stays in memory.
        val fd = android.system.Os.memfd_create("tablet-print-proof", android.system.OsConstants.MFD_CLOEXEC)
        try {
            android.os.ParcelFileDescriptor.AutoCloseOutputStream(android.os.ParcelFileDescriptor.dup(fd))
                .use { it.write(pdf) }
            android.system.Os.lseek(fd, 0, android.system.OsConstants.SEEK_SET)
            android.os.ParcelFileDescriptor.dup(fd).use { reader ->
                android.graphics.pdf.PdfRenderer(reader).use { document ->
                    val whitespace = Regex("\\s+")
                    check((0 until document.pageCount).any { index ->
                        document.openPage(index).use { page ->
                            page.textContents.joinToString(" ") { it.text }.replace(whitespace, " ").contains(title)
                        }
                    }) { "The returned PDF does not contain the appointment title" }
                }
            }
        } finally {
            android.system.Os.close(fd)
        }
    }

    private fun printRendererLoss(observeLateFinish: Boolean = false) {
        check(android.os.Build.VERSION.SDK_INT >= 29) { "WebViewRenderProcess.terminate requires Android API 29" }
        launch()
        val title = "Synthetic print renderer calendar"
        val date = """(() => {const {jahr, monat} = OrganizerTest.zustand().kalender;
            return jahr + '-' + String(monat + 1).padStart(2, '0') + '-15';})()"""
        val editorRow = scenario("NativeScenario.calendar($date, ${JSONObject.quote(title)})")
        val id = editorRow.getString("id")
        saved()
        fun stored() = vault().read()!!.getJSONObject("data").getJSONArray("termine").let { rows ->
            (0 until rows.length()).map(rows::getJSONObject).single { it.getString("id") == id }
        }
        fun differences(expected: JSONObject, actual: JSONObject) =
            (expected.keys().asSequence().toSet() + actual.keys().asSequence().toSet()).sorted().filter { key ->
                expected.has(key) != actual.has(key) ||
                    BookRestore.canonical(expected.opt(key)) != BookRestore.canonical(actual.opt(key))
            }
        val justSaved = stored()
        reloadVerified()
        saved()
        val original = stored()
        val editorFields = listOf("id", "titel", "datum", "zeit", "endZeit", "ort")
        check(editorFields.all { original.optString(it) == editorRow.optString(it) }) {
            "The normal control reload already changed a calendar editor field"
        }
        pass("ordinary reload before printing", JSONArray(differences(justSaved, original)))
        fun requireOriginal(label: String) {
            val changed = differences(original, stored())
            check(changed.isEmpty()) { "$label changed saved calendar fields: ${changed.joinToString()}" }
            pass(label)
        }
        val oldActivity = activity
        val printViews = MainActivity::class.java.getDeclaredField("printViews").apply { isAccessible = true }
        val printing = MainActivity::class.java.getDeclaredField("printing").apply { isAccessible = true }
        val ready = MainActivity::class.java.getDeclaredField("ready").apply { isAccessible = true }
        fun spooler() = nodes().filter { it.isVisibleToUser && it.packageName?.toString() == "com.android.printspooler" }

        val spoolerId = "com.android.printspooler:id/"
        val printOpenedAt = SystemClock.elapsedRealtimeNanos()
        val printEvent = Regex("""job=([a-f0-9-]{36}) event=([a-z-]+) elapsedNs=(\d+)""")
        fun trace() = printEvent.findAll(shell("logcat -d -t 800 --pid ${android.os.Process.myPid()} -v raw MagnoliePrint:D '*:S'"))
            .map { result -> Triple(result.groupValues[1], result.groupValues[2], result.groupValues[3].toLong()) }
            .filter { it.third >= printOpenedAt }.toList()
        openAreaPrint("kalender", title, "NativeScenario.click('#druck-schleier button', 'All')")
        waitFor("Android print spooler before PDF destination selection") { spooler().isNotEmpty() }
        if (spooler().none { it.text?.toString() == "Save as PDF" }) {
            clickNode(spoolerId + "destination_spinner")
            clickNode("Save as PDF")
        }
        waitFor("active native print preview before renderer loss") {
            val visible = spooler()
            visible.any { it.viewIdResourceName == spoolerId + "page_number" && !it.text.isNullOrBlank() } &&
                visible.any { it.viewIdResourceName == spoolerId + "print_button" && it.isEnabled }
        }
        val callbacks = JSONObject()
        fun observe(name: String, previous: WebViewClient) = object : WebViewClient() {
            override fun shouldInterceptRequest(v: WebView, r: WebResourceRequest) = previous.shouldInterceptRequest(v, r)
            override fun shouldOverrideUrlLoading(v: WebView, r: WebResourceRequest) = previous.shouldOverrideUrlLoading(v, r)
            override fun onPageStarted(v: WebView, url: String, icon: Bitmap?) = previous.onPageStarted(v, url, icon)
            override fun onPageFinished(v: WebView, url: String) = previous.onPageFinished(v, url)
            override fun onPageCommitVisible(v: WebView, url: String) = previous.onPageCommitVisible(v, url)
            override fun onReceivedError(v: WebView, r: WebResourceRequest, error: WebResourceError) = previous.onReceivedError(v, r, error)
            override fun onReceivedHttpError(v: WebView, r: WebResourceRequest, error: WebResourceResponse) = previous.onReceivedHttpError(v, r, error)
            override fun onReceivedSslError(v: WebView, h: SslErrorHandler, e: android.net.http.SslError) = previous.onReceivedSslError(v, h, e)
            override fun onRenderProcessGone(v: WebView, detail: RenderProcessGoneDetail): Boolean {
                val crashed = detail.didCrash()
                val handled = previous.onRenderProcessGone(v, detail)
                callbacks.put(name, JSONObject().put("didCrash", crashed).put("handled", handled))
                return handled
            }
        }
        var sameHandle = false
        var requested = false
        var originalMainClient: WebViewClient? = null
        runOnMainSync {
            val print = (printViews.get(oldActivity) as Collection<*>).singleOrNull() as? WebView
                ?: return@runOnMainSync
            val renderer = print.webViewRenderProcess ?: return@runOnMainSync
            val mainRenderer = web.webViewRenderProcess ?: return@runOnMainSync
            sameHandle = renderer === mainRenderer
            originalMainClient = web.webViewClient
            web.webViewClient = observe("main", requireNotNull(originalMainClient))
            print.webViewClient = observe("print", print.webViewClient)
            requested = renderer.terminate()
        }
        check(requested) { "The active print renderer did not accept the termination request" }
        waitFor("native renderer callback and real print-owner release") {
            var released = false
            runOnMainSync {
                released = callbacks.optJSONObject("print")?.optBoolean("handled") == true &&
                    (!sameHandle || callbacks.optJSONObject("main")?.optBoolean("handled") == true) &&
                    !printing.getBoolean(oldActivity) && (printViews.get(oldActivity) as Collection<*>).isEmpty()
            }
            released
        }
        var observed = JSONObject()
        runOnMainSync {
            val mainGone = callbacks.has("main")
            observed = JSONObject().put("sameHandle", sameHandle).put("callbacks", callbacks)
                .put("mainReady", ready.getBoolean(oldActivity))
            if (!mainGone && !observedMainDestroyed) web.webViewClient = requireNotNull(originalMainClient)
        }
        check(observed.getBoolean("mainReady") == !observed.getJSONObject("callbacks").has("main"))
        pass("actual print renderer loss and owner retirement", observed)
        requireOriginal("renderer loss leaves the saved calendar row intact")
        if (observeLateFinish) {
            val before = trace()
            val renderer = before.single { it.second == "renderer-gone" }
            val owned = before.filter { it.first == renderer.first }
            val released = owned.single { it.second == "owner-released" }
            check(owned.any { it.second == "write-owned" && it.third < renderer.third })
            check(renderer.third < released.third)
            check(owned.none { it.second in setOf("finish-owned", "finish-retired", "submission-failed") })
            check(spooler().isNotEmpty()) { "The real PrintSpooler job closed before the test's native cancellation" }
            val cancelAt = SystemClock.elapsedRealtimeNanos()
            sendKeyDownUpSync(KeyEvent.KEYCODE_BACK)
            waitFor("PrintSpooler leaves after normal Back") { spooler().isEmpty() && (observedMainResumed || observedMainDestroyed) }
            var finished = emptyList<Triple<String, String, Long>>()
            waitFor("actual Android adapter Finish after cancellation and owner release", 15) {
                finished = trace().filter { it.first == renderer.first }
                finished.any { it.second == "finish-retired" }
            }
            val finish = finished.single { it.second == "finish-retired" }
            check(finished.count { it.second == "owner-released" } == 1)
            check(finished.none { it.second in setOf("finish-owned", "submission-failed") })
            check(released.third < cancelAt && cancelAt <= finish.third)
            val traceProof = JSONArray(finished.map {
                JSONObject().put("event", it.second).put("elapsedNs", it.third)
            })
            latePrintEvents = traceProof
            latePrintCancelledAtNs = cancelAt
            pass("late Android Finish entered the retired adapter after normal cancellation without releasing again", traceProof)
        } else {
            clickNode(spoolerId + "expand_collapse_handle", 6)
            clickNode(spoolerId + "orientation_spinner", 6)
            clickNode("Landscape", 6)
            waitFor("PrintSpooler rejects the layout after renderer loss", 12) {
                val visible = spooler()
                visible.any { it.viewIdResourceName == spoolerId + "action_button" } &&
                    visible.any { it.viewIdResourceName == spoolerId + "message" && !it.text.isNullOrBlank() }
            }
            pass("new native layout request after renderer loss fails without a PDF")
            dump("print-renderer-loss-spooler")
            if (spooler().any { it.viewIdResourceName == spoolerId + "orientation_spinner" }) {
                // Android PrintSpooler consumes the first Back to close its expanded options.
                sendKeyDownUpSync(KeyEvent.KEYCODE_BACK)
                waitFor("print options close before dismissing the failed job", 8) {
                    spooler().none { it.viewIdResourceName == spoolerId + "orientation_spinner" }
                }
            }
            if (spooler().isNotEmpty()) sendKeyDownUpSync(KeyEvent.KEYCODE_BACK)
            waitFor("normal dismissal of the failed print job") { observedMainResumed || observedMainDestroyed }
        }

        if (!observedMainDestroyed) sendKeyDownUpSync(KeyEvent.KEYCODE_BACK)
        waitFor("normal Back destroys the Activity after renderer loss") { observedMainDestroyed }
        requireOriginal("normal Back leaves the saved calendar row intact before reopen")
        launch()
        check(activity !== oldActivity) { "A fresh Activity was not opened" }
        requireOriginal("fresh Activity loads the original saved calendar row")
        saved()
        requireOriginal("fresh Activity and SaveACK retain the original calendar row")
        check(value("OrganizerTest.daten().termine.some(t=>t.id===${JSONObject.quote(id)} && t.titel===${JSONObject.quote(title)})") == "true")
        pass("the original calendar row survives renderer loss and normal reopen")
    }

    private fun savePrintedPdf(filename: String, beforeRead: () -> Unit = {}): ByteArray {
        writePrintedPdf(filename, capturePreview = !printSafReceiptOnly)
        beforeRead()
        val bytes=documentControl(filename)
        check(bytes.size >= 5 && String(bytes.copyOfRange(0,5))=="%PDF-") {"Invalid PDF output (${bytes.size} bytes)"}
        if (!printSafReceiptOnly) File(out,filename).writeBytes(bytes)
        pass("actual PrintManager/Print UI/SAF PDF file",bytes.size)
        return bytes
    }

    private fun writePrintedPdf(filename: String, capturePreview: Boolean = false) {
        waitFor("Android print spooler") {nodes().any {it.packageName?.toString()?.contains("printspooler")==true}}
        handbookProgress(111)
        if (capturePreview) {
            dump("print-spooler"); capture("print-spooler")
        }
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
        handbookProgress(112)
        check(save!!.performAction(AccessibilityNodeInfo.ACTION_CLICK))
        waitFor("Android document picker after generating PDF", 15) {
            val snapshot = nodes()
            checkPrintSpoolerError(snapshot)
            snapshot.any {
                it.packageName?.toString() in setOf("com.android.documentsui", "com.google.android.documentsui")
            }
        }
        handbookProgress(113)
        selectProvider(); setNativeText(filename)
        confirmDocumentDestination(filename)
        handbookProgress(114)
        waitFor("Android print flow returned to Organizer", 25) {
            uiAutomation.rootInActiveWindow?.packageName?.toString() == targetContext.packageName
        }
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
    private fun enableTestNotifications(launchApp:Boolean=true) {
        if(launchApp) launch()
        shell("pm grant ${targetContext.packageName} android.permission.POST_NOTIFICATIONS")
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
        val detached = "Synthetic stored exception"
        val confidential = "Synthetic confidential task"
        val titles = setOf(event, task, detached)
        val alarm = listOf("BEGIN:VALARM", "ACTION:DISPLAY", "DESCRIPTION:Reminder",
            "TRIGGER;VALUE=DATE-TIME:${utc.format(instant)}", "END:VALARM")
        val start = utc.format(instant.plusSeconds(86400L * 14))
        val file = "absolute-reminders.ics"
        val lines = listOf("BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Magnolie//Native test//EN",
            "BEGIN:VEVENT", "UID:absolute-event@example.test", "DTSTART:$start", "RRULE:FREQ=DAILY;COUNT=2",
            "SUMMARY:$event") + alarm + listOf("END:VEVENT",
            "BEGIN:VEVENT", "UID:absolute-exception@example.test",
            "RECURRENCE-ID:${utc.format(instant.plusSeconds(86400L * 13))}", "DTSTART:$start",
            "SUMMARY:$detached") + alarm + listOf("END:VEVENT",
            "BEGIN:VTODO", "UID:absolute-task@example.test", "SUMMARY:$task", "CLASS:PUBLIC",
            "DUE:${utc.format(instant)}", "X-MAGNOLIE-ERINNERUNG-AM-TAG:1") +
            alarm + listOf("END:VTODO",
            "BEGIN:VTODO", "UID:confidential-task@example.test", "SUMMARY:$confidential", "CLASS:CONFIDENTIAL") +
            alarm + listOf("END:VTODO", "END:VCALENDAR")
        seedDocument(file, lines.joinToString("\r\n", postfix = "\r\n"))
        openCalendarPicker(); selectProvider(); clickNode(file)
        waitFor("imported absolute event, detached exception, public task and confidential control") {
            value("['$event','$detached'].every(n=>OrganizerTest.daten().termine.some(x=>x.titel===n))&&['$task','$confidential'].every(n=>OrganizerTest.daten().aufgaben.some(x=>x.titel===n))") == "true"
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
        val beforeDuplicate = vault().read()!!.getString("revision")
        js("""
            const T = OrganizerTest, rows = T.daten().termine;
            const copy = JSON.parse(JSON.stringify(rows.find(row => row.titel === '$detached')));
            copy.id = 'synthetic-exception-second-local-id';
            rows.push(copy);
            T.speichereJetzt();
            return true;
        """.trimIndent())
        saved()
        val state = vault().read()!!
        check(state.getString("revision") != beforeDuplicate)
        val events = state.getJSONObject("data").getJSONArray("termine")
        val copies = (0 until events.length()).map(events::getJSONObject).filter { it.getString("titel") == detached }
        check(copies.size == 2 && copies.map { it.getString("id") }.distinct().size == 2)
        val tasks = state.getJSONObject("data").getJSONArray("aufgaben")
        check((0 until tasks.length()).map(tasks::getJSONObject).single { it.getString("titel") == confidential }
            .getJSONArray("icsRoundtrip").toString().contains("CLASS:CONFIDENTIAL"))
        val alarms = state.getJSONArray("alarms")
        val selected = (0 until alarms.length()).map(alarms::getJSONObject)
            .filter { it.getString("id").contains(":absolute:") }
        check(state.getBoolean("enabled") && selected.size == 3 &&
            selected.map { it.getString("title") }.toSet() == titles &&
            selected.all { it.getLong("at") == at })
        val exactCopy = selected.single { it.getString("title") == detached }
        check(isDetachedCopyAlarm(exactCopy) && exactCopy.getJSONArray("deliveryAliases").length() == 2)
        check(System.currentTimeMillis() < at)
        pass("ICS picker and durable save retained three second-precise alarms, including one for the stored pair",
            JSONObject().put("at", at))
        sendKeyDownUpSync(KeyEvent.KEYCODE_HOME)
        val manager = targetContext.getSystemService(NotificationManager::class.java)
        waitFor("absolute notifications while backgrounded", 85) {
            val delivered = manager.activeNotifications.filter {
                it.notification.extras.getCharSequence("android.text")?.toString() in titles
            }
            val receipts = vault().read()!!.getJSONObject("delivered")
            delivered.size == 3 && delivered.all { it.postTime >= at } &&
                 selected.all { receipts.has(alarmDeliveryKey(it)) }
        }
        check(manager.activeNotifications.none { it.notification.extras.getCharSequence("android.text")?.toString() == confidential })
        pass("native receiver posted once for the stored pair, preserved separate event and task notices, and left the confidential task silent")
    }
    private fun lockscreenNotifications() {
        var original:JSONObject?=null
        var document:String?=null
        NativeReminderLockscreenSmoke(this,::pass).run(seed={ marker ->
            launch(); saved()
            val before=requireNotNull(vault().read())
            check(before.getJSONArray("alarms").length()==0 &&
                before.getJSONObject("data").getJSONArray("termine").length()==0 &&
                before.getJSONObject("data").getJSONArray("aufgaben").length()==0) {
                "Lock-screen suite requires its fresh synthetic book"
            }
            original=JSONObject(before.toString())
            enableTestNotifications(launchApp=false)
            val at=(System.currentTimeMillis()/1000+25)*1000
            val instant=org.threeten.bp.Instant.ofEpochMilli(at)
            val utc=org.threeten.bp.format.DateTimeFormatter.ofPattern("uuuuMMdd'T'HHmmss'Z'",java.util.Locale.ROOT)
                .withZone(org.threeten.bp.ZoneOffset.UTC)
            val file="$marker.ics"
            document=file
            seedDocument(file,listOf("BEGIN:VCALENDAR","VERSION:2.0","PRODID:-//Magnolie//Lockscreen test//EN",
                "BEGIN:VEVENT","UID:$marker@example.test","DTSTART:${utc.format(instant.plusSeconds(86400))}",
                "SUMMARY:$marker","BEGIN:VALARM","ACTION:DISPLAY","DESCRIPTION:Reminder",
                "TRIGGER;VALUE=DATE-TIME:${utc.format(instant)}","END:VALARM","END:VEVENT","END:VCALENDAR")
                .joinToString("\r\n",postfix="\r\n"))
            openCalendarPicker(); selectProvider(); clickNode(file)
            waitFor("lock-screen fixture imported",10) {
                value("OrganizerTest.daten().termine.some(x=>x.titel==='$marker')")=="true"
            }
            saved()
            val state=requireNotNull(vault().read())
            val alarms=state.getJSONArray("alarms")
            check(state.getBoolean("enabled") && alarms.length()==1)
            val alarm=alarms.getJSONObject(0)
            check(alarm.getString("title")==marker && alarm.getLong("at")==at &&
                alarm.getString("id").contains(":absolute:"))
            val key=alarmDeliveryKey(alarm)
            val digest=java.security.MessageDigest.getInstance("SHA-256").digest(key.toByteArray())
            val id=java.nio.ByteBuffer.wrap(digest).int and Int.MAX_VALUE
            pass("regular ICS import and durable save scheduled one lock-screen reminder",JSONObject().put("at",at).put("id",id))
            NativeReminderLockscreenSmoke.Fixture(at,id) {
                vault().read()?.optJSONObject("delivered")?.has(key)==true
            }
        },cleanupFixture={
            // All writes were made to the new suite's empty synthetic book. Close
            // its page before restoring the original native state on the real I/O
            // queue, so no pending WebView save can rearm our test alarm afterwards.
            var failure:Throwable?=null
            fun cleanup(action:()->Unit) {
                try {action()} catch(t:Throwable) {if(failure==null) failure=t else failure!!.addSuppressed(t)}
            }
            cleanup {if(::activity.isInitialized) {
                runOnMainSync {activity.finish()}
                waitFor("lock-screen fixture activity destroyed before restoring its book",3) {
                    var destroyed=false
                    // This main-thread barrier is after onDestroy, not merely
                    // after the asynchronous finish request or callback entry.
                    runOnMainSync {destroyed=activity.isDestroyed && observedMainDestroyed}
                    destroyed
                }
            }}
            original?.let {before -> cleanup {
                AndroidStore.io.submit {
                    val current=requireNotNull(vault().read())
                    val restored=JSONObject(before.toString()).put("revision",current.getString("revision"))
                    vault().write(restored)
                    scheduleReminders(targetContext,restored)
                    check(requireNotNull(vault().read()).getJSONArray("alarms").length()==0)
                }.get(3,TimeUnit.SECONDS)
            }}
            document?.let {file -> cleanup {documentControl(file,delete=true,seconds=2)}}
            failure?.let {throw it}
        })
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

    private fun failureLine(error: Throwable): Int? {
        val frames = error.stackTrace
        val first = frames.firstOrNull() ?: return null
        val owner = NativeTabletInstrumentation::class.java.name
        if (!(restoreReceiptOnly || calendarRepairReceiptOnly) || first.className != owner || first.methodName != "waitFor") return first.lineNumber
        return frames.firstOrNull {
            it.className == owner && it.lineNumber > 0 &&
                it.methodName != "waitFor" && it.methodName != "waitFor\$default"
        }?.lineNumber ?: first.lineNumber
    }
}
