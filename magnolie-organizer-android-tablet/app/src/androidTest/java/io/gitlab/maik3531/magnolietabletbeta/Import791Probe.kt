package io.gitlab.maik3531.magnolietabletbeta

import android.app.Instrumentation
import android.content.*
import android.content.pm.PackageManager
import android.database.Cursor
import android.net.Uri
import android.os.*
import android.provider.CalendarContract
import android.provider.ContactsContract
import org.json.JSONObject
import java.util.concurrent.*
import java.util.concurrent.atomic.AtomicInteger

// Standalone androidTest proposal, API 34. No Activity launch or registered provider.
class Import791Probe : Instrumentation() {
    override fun onCreate(arguments: Bundle?) = start()

    override fun onStart() {
        val outcome = runCatching {
            check(Build.VERSION.SDK_INT == 34 && Looper.myLooper() != Looper.getMainLooper())
            probe("contacts", ContactsContract.Settings.CONTENT_URI)
            probe("events", CalendarContract.Calendars.CONTENT_URI)
        }
        finish(if (outcome.isSuccess) android.app.Activity.RESULT_OK else android.app.Activity.RESULT_CANCELED,
            Bundle().apply {
                putString("import791", outcome.exceptionOrNull()?.stackTraceToString() ?: "PASS contacts,events")
            })
    }

    private fun <T> main(block: () -> T): T {
        val task = FutureTask(Callable { block() })
        check(Handler(Looper.getMainLooper()).post(task))
        try { return task.get(2, TimeUnit.SECONDS) } finally { task.cancel(false) }
    }

    private fun probe(kind: String, uri: Uri) {
        val fixture = BlockingQuery(uri)
        val local = ContentResolver.wrap(fixture)
        val isolated = object : ContextWrapper(null) {
            override fun getApplicationContext(): Context = this
            override fun getContentResolver() = local
            override fun checkSelfPermission(permission: String): Int {
                check(permission == if (kind == "contacts") android.Manifest.permission.READ_CONTACTS
                                    else android.Manifest.permission.READ_CALENDAR)
                return PackageManager.PERMISSION_GRANTED // fixture only, no OS permission call
            }
        }
        val type = MainActivity::class.java
        fun field(name: String) = type.getDeclaredField(name).apply { isAccessible = true }
        val active = field("importRead")
        val dispatch = type.getDeclaredMethod("dispatch", JSONObject::class.java).apply { isAccessible = true }
        val host = main {
            val activity = MainActivity()
            ContextWrapper::class.java.getDeclaredMethod("attachBaseContext", Context::class.java)
                .apply { isAccessible = true }.invoke(activity, isolated)
            check(activity.applicationContext === isolated && activity.applicationContext.contentResolver === local)
            field("documentSession").set(activity, DocumentSession("page", "r1"))
            field("ready").setBoolean(activity, true)
            activity
        }
        val worker = field("systemSourceWorker").get(host) as ExecutorService
        val request = JSONObject().put("cmd", "android_systemimport").put("art", kind)
            .put("sourceUid", "android-$kind:" + "a".repeat(64)).put("requestId", kind)
            .put("session", "page").put("revision", "r1")
        if (kind == "events") request.put("from", 0L).put("to", 86400000L)
            .put("dateFrom", "1970-01-01").put("dateTo", "1970-01-01")
        fun cancel(id: String) = JSONObject().put("cmd", "android_systemimport_cancel")
            .put("session", "page").put("revision", "r1").put("readRevision", "r1").put("requestId", id)
        try {
            val started = SystemClock.elapsedRealtime()
            main { dispatch.invoke(host, request) }
            check(fixture.entered.await(2, TimeUnit.SECONDS)) { "$kind: query not entered" }
            main {
                val read = checkNotNull(active.get(host))
                dispatch.invoke(host, cancel("unrelated"))
                check(active.get(host) === read && !fixture.signal.isCanceled && !fixture.exited)
                dispatch.invoke(host, cancel(kind))
                check(active.get(host) == null && fixture.signal.isCanceled && fixture.onMain)
            }
            // FIFO barrier after the production read, then after its UI delivery runnable.
            worker.submit(Runnable {}).get(2, TimeUnit.SECONDS)
            main { check(active.get(host) == null) }
            check(fixture.calls.get() == 1 && fixture.exited && fixture.threwOnCancel)
            check(SystemClock.elapsedRealtime() - started < 8000) { "$kind: deadline is not a user cancel" }
        } finally {
            fixture.release.countDown()
            worker.shutdownNow()
            check(worker.awaitTermination(2, TimeUnit.SECONDS))
        }
    }

    private class BlockingQuery(val expected: Uri) : ContentProvider() {
        val entered = CountDownLatch(1)
        val release = CountDownLatch(1)
        val calls = AtomicInteger()
        lateinit var signal: CancellationSignal
        @Volatile var onMain = false
        @Volatile var exited = false
        @Volatile var threwOnCancel = false

        override fun query(uri: Uri, projection: Array<out String>?, queryArgs: Bundle?,
                           cancellationSignal: CancellationSignal?): Cursor {
            check(calls.incrementAndGet() == 1 && uri == expected && Looper.myLooper() != Looper.getMainLooper())
            signal = checkNotNull(cancellationSignal)
            check(!signal.isCanceled)
            signal.setOnCancelListener {
                onMain = Looper.myLooper() == Looper.getMainLooper()
                release.countDown()
            }
            try {
                entered.countDown()
                check(release.await(5, TimeUnit.SECONDS))
                signal.throwIfCanceled()
                error("released without cancellation")
            } catch (e: OperationCanceledException) {
                threwOnCancel = true
                throw e
            } finally {
                exited = true
                signal.setOnCancelListener(null)
            }
        }
        override fun onCreate() = true
        override fun query(uri: Uri, projection: Array<out String>?, selection: String?,
                           selectionArgs: Array<out String>?, sortOrder: String?): Cursor = error("no signal")
        override fun getType(uri: Uri): String = error("unexpected type lookup")
        override fun insert(uri: Uri, values: ContentValues?): Uri = error("write")
        override fun update(uri: Uri, values: ContentValues?, selection: String?, selectionArgs: Array<out String>?): Int = error("write")
        override fun delete(uri: Uri, selection: String?, selectionArgs: Array<out String>?): Int = error("write")
    }
}
