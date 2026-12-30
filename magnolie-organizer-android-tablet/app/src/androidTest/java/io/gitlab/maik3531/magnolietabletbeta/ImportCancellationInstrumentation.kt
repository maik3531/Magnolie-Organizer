package io.gitlab.maik3531.magnolietabletbeta

import android.Manifest.permission
import android.app.Activity
import android.app.Application
import android.app.Instrumentation
import android.content.ContentProvider
import android.content.ContentResolver
import android.content.ContentValues
import android.content.Context
import android.content.Intent
import android.content.pm.PackageManager
import android.database.Cursor
import android.database.MatrixCursor
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.CancellationSignal
import android.os.SystemClock
import android.provider.CalendarContract.Calendars
import android.provider.CalendarContract.Events
import android.provider.CalendarContract.Instances
import android.provider.ContactsContract.Data
import android.provider.ContactsContract.RawContacts
import android.provider.ContactsContract.Settings
import android.provider.Settings.Secure
import android.webkit.WebView
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.util.concurrent.CountDownLatch
import java.util.concurrent.ExecutorService
import java.util.concurrent.TimeUnit

/** Only this test runner substitutes a resolver, only on the source worker.
 * No global provider registration, product hook or access to personal rows. Refs #791. */
class ImportFixtureApplication : Application() {
    val fixture = ThreadLocal<ContentResolver>()
    override fun getContentResolver(): ContentResolver = fixture.get() ?: super.getContentResolver()
}

private class QueryGate(val kind: SystemSourcePolicy.Kind) {
    val entered = CountDownLatch(1)
    val cancelled = CountDownLatch(1)
    val release = CountDownLatch(1)
    lateinit var signal: CancellationSignal
    lateinit var result: Cursor
    var started = 0L
    var observed = 0L
    var returningRow = false

    fun block(incoming: CancellationSignal, row: Cursor) {
        check(!incoming.isCanceled)
        signal = incoming
        result = row
        incoming.setOnCancelListener {
            observed = SystemClock.elapsedRealtime()
            cancelled.countDown()
        }
        try {
            started = SystemClock.elapsedRealtime()
            entered.countDown()
            check(release.await(9, TimeUnit.SECONDS))
            check(incoming.isCanceled && cancelled.count == 0L)
            // Deliberately ignore cancellation and return a non-empty cursor.
            returningRow = true
        } finally {
            incoming.setOnCancelListener(null)
        }
    }
}

private class ImportRows : ContentProvider() {
    val gates = ArrayDeque<QueryGate>()
    var bodyQueries = 0
    var writes = 0
    override fun onCreate() = true
    override fun getType(uri: Uri): String? = null
    private fun write(): Nothing { writes++; error("read only") }
    override fun insert(uri: Uri, values: ContentValues?): Uri = write()
    override fun delete(uri: Uri, selection: String?, args: Array<out String>?) = write()
    override fun update(uri: Uri, values: ContentValues?, selection: String?, args: Array<out String>?) = write()
    override fun query(uri: Uri, projection: Array<out String>?, selection: String?,
                       args: Array<out String>?, sort: String?): Cursor = error("missing cancellation")

    override fun query(uri: Uri, projection: Array<out String>?, queryArgs: Bundle?,
                       cancellationSignal: CancellationSignal?): Cursor {
        val signal = requireNotNull(cancellationSignal)
        val columns = requireNotNull(projection)
        val cursor = MatrixCursor(columns)
        val body = uri == Data.CONTENT_URI || uri.toString().startsWith(Instances.CONTENT_URI.toString() + "/")
        try {
            val row = when {
                uri == Settings.CONTENT_URI -> return cursor
                uri == RawContacts.CONTENT_URI -> mapOf(RawContacts._ID to "7", RawContacts.VERSION to "1",
                    RawContacts.DISPLAY_NAME_PRIMARY to "Fixture 791", RawContacts.SOURCE_ID to "contact-791")
                uri == Calendars.CONTENT_URI -> mapOf(Calendars._ID to "8", Calendars.CALENDAR_DISPLAY_NAME to "Fixture 791")
                uri == Data.CONTENT_URI -> mapOf(Data.RAW_CONTACT_ID to "7", Data.MIMETYPE to SystemImportPolicy.NAME,
                    Data.DATA1 to "Fixture 791", Data.DATA2 to "Fixture", Data.DATA3 to "791")
                body -> mapOf(Instances.EVENT_ID to "9", Events.CALENDAR_ID to "8",
                    Instances.BEGIN to "1901264400000", Instances.END to "1901268000000",
                    Events.ALL_DAY to "0", Events.TITLE to "Fixture 791")
                else -> error("unexpected provider")
            }
            cursor.addRow(columns.map { row[it] })
            if (body) {
                bodyQueries++
                val gate = gates.removeFirst()
                check((uri == Data.CONTENT_URI) == (gate.kind == SystemSourcePolicy.Kind.CONTACTS))
                gate.block(signal, cursor)
            }
            return cursor
        } catch (failure: Throwable) {
            cursor.close()
            throw failure
        }
    }
}

/** Real WebView, bridge, serial worker, Control and Android ContentResolver.wrap.
 * The in-process provider is synthetic. This does not measure Binder or OEM provider behaviour. */
class ImportCancellationInstrumentation : Instrumentation() {
    private lateinit var options: Bundle
    private lateinit var activity: MainActivity
    private lateinit var web: WebView
    private lateinit var worker: ExecutorService
    private val rows = ImportRows()
    private var step = "startup"
    private var webStatus = "idle"

    override fun newApplication(cl: ClassLoader, className: String, context: Context): Application {
        check(className == Application::class.java.name)
        return Instrumentation.newApplication(ImportFixtureApplication::class.java, context)
    }

    override fun onCreate(arguments: Bundle?) {
        super.onCreate(arguments)
        options = requireNotNull(arguments)
        start()
    }

    override fun onStart() {
        val proof = JSONObject().put("stage", "system-cancel").put("sdk", Build.VERSION.SDK_INT)
            .put("applicationId", targetContext.packageName).put("runToken", options.getString("runToken"))
        val code = try {
            check(options.getString("stage") == "system-cancel" && Build.VERSION.SDK_INT == 34)
            check(DisposableEmulatorPolicy.accepts(Build.FINGERPRINT, Build.MODEL, Build.BRAND))
            check(options.getString("runToken")?.matches(Regex("[0-9a-f]{32}")) == true)
            val source = targetContext.assets.open("projection.json").bufferedReader().use { JSONObject(it.readText()) }
            proof.put("sourceHash", source.getString("sourceHash"))
            runProbe(proof)
            proof.put("passed", true)
            Activity.RESULT_OK
        } catch (failure: Throwable) {
            proof.put("passed", false).put("error", failure.javaClass.simpleName)
                .put("line", failure.stackTrace.firstOrNull { it.fileName == "ImportCancellationInstrumentation.kt" }?.lineNumber)
            val lines = failure.stackTrace.filter { it.fileName == "ImportCancellationInstrumentation.kt" }
                .take(5).joinToString("-") { it.lineNumber.toString() }
            proof.put("probe", "$step:$webStatus:$lines:${rows.bodyQueries}")
            Activity.RESULT_CANCELED
        }
        finish(code, Bundle().apply { putString("stream", proof.toString() + "\n") })
    }

    private fun field(owner: Any, name: String) =
        owner.javaClass.getDeclaredField(name).apply { isAccessible = true }.get(owner)

    private fun await(seconds: Int, condition: () -> Boolean) {
        val end = SystemClock.elapsedRealtime() + seconds * 1000L
        while (!condition()) {
            check(SystemClock.elapsedRealtime() < end) { "deadline" }
            SystemClock.sleep(25)
        }
    }

    private fun js(expression: String): Boolean {
        var result = ""
        val done = CountDownLatch(1)
        // The cold settings editor renders the whole preferences dialog. Give
        // setup its own budget. No retries of clicks or changes to signal deadlines.
        val budget = if (step == "seed" || step == "settings") 15L else 3L
        webStatus = "timeout"
        val script = "(()=>{try{ $expression }catch(e){return String(e.name)}})()"
        activity.runOnUiThread { web.evaluateJavascript(script) { result = it; done.countDown() } }
        check(done.await(budget, TimeUnit.SECONDS))
        webStatus = when (result) {
            "true", "false" -> result
            "\"TypeError\"" -> "type"
            "\"ReferenceError\"" -> "reference"
            else -> "invalid"
        }
        check(result in listOf("true", "false"))
        return result == "true"
    }

    private fun runProbe(proof: JSONObject) {
        val app = targetContext.applicationContext as ImportFixtureApplication
        val vault = File(app.noBackupFilesDir, "tablet-vault.enc")
        check(!vault.exists())
        fun granted(p: String) = app.checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED
        fun noWrites() = !granted(permission.WRITE_CONTACTS) && !granted(permission.WRITE_CALENDAR)
        check(noWrites() && !granted(permission.READ_CONTACTS) && !granted(permission.READ_CALENDAR))
        // Prime Android 14's Settings holder with the original resolver before wrapping queries.
        check(!Secure.getString(app.contentResolver, Secure.ANDROID_ID).isNullOrEmpty())
        activity = startActivitySync(Intent(targetContext, MainActivity::class.java)
            .addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) as MainActivity
        await(25) { field(activity, "ready") == true }
        web = field(activity, "web") as WebView
        // The native ready flag precedes the renderer's initial flush.
        await(12) { vault.isFile }
        worker = field(activity, "systemSourceWorker") as ExecutorService
        val resolver = ContentResolver.wrap(rows)
        worker.submit { app.fixture.set(resolver) }.get(3, TimeUnit.SECONDS)
        try {
            for (p in listOf(permission.READ_CONTACTS, permission.READ_CALENDAR)) {
                uiAutomation.grantRuntimePermission(app.packageName, p)
                check(granted(p) && noWrites())
            }
            step = "seed"
            check(js("""
                window.MagnolieI18n.setLocale('en');
                const t = OrganizerTest, b = t.daten();
                b.einstellungen.regional.language='en';
                b.einstellungen.regional.timeZone='UTC';
                b.notizen.push({id:'fixture-791',titel:'Keep',text:'Unrelated',notizbuchId:b.notizbuecher[0].id,anhaenge:[]});
                t.speichereJetzt();
                window.ack791=false;
                MagnolieTabletActions.afterSave(()=>window.ack791=true);
                return true;
            """))
            await(12) { js("return window.ack791 && true;") && vault.isFile }
            step = "settings"
            check(js("OrganizerTest.oeffneEinstellungen(); return true;"))
            await(5) { js("return !!document.getElementById('einst-tab-sync');") }
            check(js("document.getElementById('einst-tab-sync').click(); return true;"))
            await(8) { js("""
                return ['contacts','events'].every(k=>document.querySelectorAll('#tablet-system-source-'+k+' input').length===1)
                    && document.getElementById('tablet-system-refresh').disabled===false;
            """) }
            check(js("""
                for(const key of ['from','to']){
                    const input=document.getElementById('tablet-system-'+key);
                    input.value='2030-04-01'; input.dispatchEvent(new Event('change',{bubbles:true}));
                }
                window.before791=JSON.stringify(OrganizerTest.daten());
                window.received791=[];
                window.refresh791=0;
                const receive=Tablet.receive;
                Tablet.receive=function(message){
                    const m=typeof message==='string'?JSON.parse(message):message;
                    if(m.callback==='edsStatus') refresh791++;
                    if(['androidSystemImport','gespeichert'].includes(m.callback)) received791.push(m.callback);
                    return receive.call(this,message);
                };
                return OrganizerTest.daten().notizen.some(n=>n.id==='fixture-791');
            """))
            step = "snapshot"
            val original = vault.readBytes()
            check(original.isNotEmpty())
            val cases = JSONArray()
            for (kind in listOf(SystemSourcePolicy.Kind.EVENTS, SystemSourcePolicy.Kind.CONTACTS)) {
                step = kind.wire
                val detail = exercise(kind)
                step = kind.wire + "Refresh"
                // Observe a later reply on the same bridge before accepting silence.
                check(js("refresh791=0; document.getElementById('tablet-system-refresh').click(); return true;"))
                await(6) { js("return refresh791===1 && !document.getElementById('tablet-system-refresh').disabled;") }
                AndroidStore.io.submit {}.get(3, TimeUnit.SECONDS)
                check(js("""
                    return before791===JSON.stringify(OrganizerTest.daten()) && received791.length===0 &&
                        !document.getElementById('tablet-system-import-cancel') &&
                        !document.getElementById('tablet-system-import-${kind.wire}').disabled;
                """))
                check(vault.readBytes().contentEquals(original) && noWrites())
                cases.put(detail.put("bookUnchanged", true).put("vaultUnchanged", true).put("callbacks", 0))
            }
            check(rows.writes == 0 && rows.bodyQueries == 4 && rows.gates.isEmpty())
            proof.put("cases", cases).put("providerWrites", rows.writes).put("inFlightCancellationTested", true)
                .put("provider", "synthetic-in-process").put("systemProviderCancellationTested", false)
                .put("importSaveAckTested", false).put("webView", true)
        } finally {
            worker.submit { app.fixture.remove() }.get(4, TimeUnit.SECONDS)
        }
        proof.put("resolverRestored", worker.submit<Boolean> { app.fixture.get() == null }.get(3, TimeUnit.SECONDS))
    }

    private fun exercise(kind: SystemSourcePolicy.Kind): JSONObject {
        val first = QueryGate(kind)
        val second = QueryGate(kind)
        val art = kind.wire
        val before = rows.bodyQueries
        val importButton = "document.getElementById('tablet-system-import-$art')"
        fun active() = field(activity, "importRead")
        fun request(read: Any) = field(read, "request") as SystemImportRequest
        fun verify(gate: QueryGate, read: Any) {
            check(gate.entered.await(4, TimeUnit.SECONDS))
            check(active() === read && request(read).kind == kind)
            check(gate.signal === (field(read, "control") as AndroidSystemSources.Control).signal)
            check(!gate.signal.isCanceled && gate.cancelled.count == 1L)
        }
        fun cancel(gate: QueryGate): Long {
            val click = SystemClock.elapsedRealtime()
            check(js("""
                const button=document.getElementById('tablet-system-import-cancel');
                if(!button || button.disabled) return false;
                button.click(); return !$importButton.disabled;
            """))
            check(gate.cancelled.await(2, TimeUnit.SECONDS) && gate.signal.isCanceled && active() == null)
            check(gate.observed - gate.started in 0..8000L && gate.observed - click in 0..2000L)
            return gate.observed - click
        }
        // Publish both gates before dispatch. A serial worker cannot enter the
        // replacement until the cancelled provider returns its late cursor.
        rows.gates.addLast(first)
        rows.gates.addLast(second)
        try {
            check(js("""
                document.querySelector('#tablet-system-source-$art input').click();
                if ($importButton.disabled) return false;
                $importButton.click(); return true;
            """))
            check(first.entered.await(5, TimeUnit.SECONDS))
            val old = requireNotNull(active())
            verify(first, old)
            val a = request(old)
            val firstMs = cancel(first)
            check(js("$importButton.click(); return true;"))
            await(3) { active() != null }
            val fresh = requireNotNull(active())
            val b = request(fresh)
            check(a.requestId != b.requestId && a.copy(requestId = b.requestId) == b)
            check(!first.result.isClosed && second.entered.count == 1L)
            first.release.countDown()
            verify(second, fresh)
            check(first.returningRow && first.result.isClosed && first.signal !== second.signal)

            // Re-deliver the old command synchronously to the real dispatcher.
            val stale = JSONObject().put("cmd", SystemImportRequest.CANCEL).put("session", a.session)
                .put("revision", a.revision).put("readRevision", a.revision).put("requestId", a.requestId)
            val dispatch = MainActivity::class.java.getDeclaredMethod("dispatch", JSONObject::class.java)
            dispatch.isAccessible = true
            runOnMainSync { dispatch.invoke(activity, stale) }
            verify(second, fresh)
            // Separately simulate a complete web reply that was already queued before cancel.
            val reply = JSONObject().put("callback", SystemImportRequest.CALLBACK).put("payload", lateResult(a))
            check(js("""
                if(received791.length!==0) return false;
                Tablet.receive($reply);
                return received791.shift()==='androidSystemImport' && received791.length===0 &&
                    before791===JSON.stringify(OrganizerTest.daten());
            """))
            verify(second, fresh)
            val nextMs = cancel(second)
            second.release.countDown()
            worker.submit {}.get(3, TimeUnit.SECONDS)
            runOnMainSync {} // Drain both completion callbacks before comparing the book.
            check(second.returningRow && second.result.isClosed && active() == null && rows.bodyQueries - before == 2)
            return JSONObject().put("kind", art).put("bodyQueries", rows.bodyQueries - before)
                .put("signalMatched", true).put("cancelMs", JSONArray().put(firstMs).put(nextMs))
                .put("restartBeforeReturn", true).put("staleCancelIgnored", true)
                .put("lateCursorsClosed", 2).put("lateWebReplyIgnored", true)
        } finally {
            first.release.countDown()
            second.release.countDown()
        }
    }

    private fun lateResult(a: SystemImportRequest): JSONObject {
        val batch = SystemImportPolicy.Batch(a)
        if (a.kind == SystemSourcePolicy.Kind.CONTACTS) {
            val row = SystemImportPolicy.RawContact("7", "1", "Fixture 791", "contact-791", null)
            val id = SystemImportPolicy.contactIdentity(a.sourceUid, row, "791")
            batch.add(id.recordId, SystemImportPolicy.contact(id, row.name, emptyList()), id)
        } else {
            val row = SystemImportPolicy.CalendarInstance("9", 1901264400000L, 1901268000000L, false, "Fixture 791", "", "")
            check(SystemImportWindow.of(a).contains(row.begin, row.end, false))
            val id = SystemImportPolicy.eventIdentity(a.sourceUid, row, "791")
            batch.add(id.recordId, SystemImportPolicy.calendar(id, row), id)
        }
        return batch.result()
    }
}
