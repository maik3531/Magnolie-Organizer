package io.gitlab.maik3531.magnolienotes.telefon

import android.Manifest
import android.app.*
import android.content.*
import android.content.pm.PackageManager
import android.net.Uri
import android.os.*
import android.widget.Toast
import io.gitlab.maik3531.magnolienotes.R
import java.lang.ref.WeakReference

internal object SingleFileUi {
    private const val CHANNEL = "single-file-v1"
    private const val ID = 1411
    private val main = Handler(Looper.getMainLooper())
    private var foreground = WeakReference<Activity>(null)
    private var picker = WeakReference<Activity>(null)
    private var dialog: AlertDialog? = null
    private var shown: SingleFileReceive? = null
    private var watcher: BroadcastReceiver? = null

    fun resume(activity: Activity) { foreground = WeakReference(activity) }
    fun pause(activity: Activity) {
        if (foreground.get() === activity) foreground.clear()
    }

    fun unlocked(app: Context) =
        app.getSystemService(KeyguardManager::class.java)?.isDeviceLocked == false &&
            app.getSystemService(KeyguardManager::class.java)?.isKeyguardLocked == false &&
            app.getSystemService(PowerManager::class.java)?.isInteractive == true

    private fun manager(app: Context) = requireNotNull(app.getSystemService(NotificationManager::class.java))

    fun available(app: Context): Boolean {
        val service = manager(app)
        if (Build.VERSION.SDK_INT >= 33 && app.checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) !=
            PackageManager.PERMISSION_GRANTED) return false
        if (!service.areNotificationsEnabled()) return false
        service.createNotificationChannel(NotificationChannel(CHANNEL, app.getString(R.string.single_file),
            NotificationManager.IMPORTANCE_HIGH))
        return service.getNotificationChannel(CHANNEL)?.importance?.let { it > NotificationManager.IMPORTANCE_NONE } == true
    }

    fun action(app: Context, token: String, accept: Boolean): Intent =
        Intent(app, if (accept) SingleFilePicker::class.java else SingleFileDecline::class.java)
            .setData(Uri.Builder().scheme("magnolie-file").authority("local").appendPath(token).build())

    fun lookup(intent: Intent): SingleFileReceive? = shown?.takeIf {
        it.pending() && intent.data == Uri.parse("magnolie-file://local/" + it.token)
    }

    fun present(app: Context, transfer: SingleFileReceive): Boolean = main.post {
        if (!transfer.pending()) return@post
        if (!unlocked(app) || shown != null) { transfer.cancel(); return@post }
        shown = transfer
        try {
            val receiver = object : BroadcastReceiver() {
                override fun onReceive(context: Context, intent: Intent) { transfer.cancel() }
            }
            val filter = IntentFilter(Intent.ACTION_SCREEN_OFF)
            if (Build.VERSION.SDK_INT >= 33) app.registerReceiver(receiver, filter, Context.RECEIVER_NOT_EXPORTED)
            else app.registerReceiver(receiver, filter)
            watcher = receiver
            val front = foreground.get()?.takeUnless { it.isFinishing || it.isDestroyed }
            val accept = action(app, transfer.token, true)
            if (front != null) {
                dialog = AlertDialog.Builder(front).setTitle(R.string.single_file)
                    .setMessage(app.getString(R.string.single_offer, transfer.file.path, transfer.file.size))
                    .setPositiveButton(R.string.single_accept) { _, _ ->
                        runCatching { front.startActivity(accept) }.onFailure { transfer.cancel() }
                    }
                    .setNegativeButton(R.string.single_decline) { _, _ -> transfer.decline() }
                    .setOnCancelListener { transfer.decline() }.show()
            } else if (available(app)) {
                val flags = PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_ONE_SHOT
                val yes = PendingIntent.getActivity(app, ID, accept, flags)
                val no = PendingIntent.getBroadcast(app, ID, action(app, transfer.token, false), flags)
                val note = Notification.Builder(app, CHANNEL)
                    .setSmallIcon(android.R.drawable.stat_sys_download)
                    .setContentTitle(app.getString(R.string.single_file))
                    .setContentText(app.getString(R.string.single_offer, transfer.file.path, transfer.file.size))
                    .setVisibility(Notification.VISIBILITY_SECRET)
                    .setTimeoutAfter(transfer.remaining().coerceAtLeast(1L))
                    .setDeleteIntent(no)
                    .addAction(Notification.Action.Builder(null, app.getString(R.string.single_accept), yes).build())
                    .addAction(Notification.Action.Builder(null, app.getString(R.string.single_decline), no).build())
                    .build()
                manager(app).notify(transfer.token, ID, note)
            } else {
                Toast.makeText(app, R.string.single_permission, Toast.LENGTH_LONG).show()
                transfer.decline()
            }
        } catch (_: Exception) { transfer.cancel() }
    }

    fun hide(app: Context, transfer: SingleFileReceive) {
        runCatching { manager(app).cancel(transfer.token, ID) }
        if (shown === transfer) {
            shown = null
            picker.get()?.finish()
            picker.clear()
            watcher?.let { runCatching { app.unregisterReceiver(it) } }
            watcher = null
            runCatching { dialog?.dismiss() }
            dialog = null
        }
    }

    fun end(app: Context, transfer: SingleFileReceive) { main.post { hide(app, transfer) } }
    fun selecting(app: Activity, transfer: SingleFileReceive) {
        picker = WeakReference(app)
        runCatching { manager(app).cancel(transfer.token, ID) }
    }
}

class SingleFileDecline : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        SingleFileUi.lookup(intent)?.decline()
    }
}

/** No restored result may authorize a new operation after recreation. */
class SingleFilePicker : Activity() {
    private var original: SingleFileReceive? = null
    override fun onCreate(state: Bundle?) {
        super.onCreate(state)
        val offer = SingleFileUi.lookup(intent)
        if (state != null || offer == null || !SingleFileUi.unlocked(this) || !offer.pick()) {
            finish()
            return
        }
        original = offer
        SingleFileUi.selecting(this, offer)
        try {
            startActivityForResult(Intent(Intent.ACTION_CREATE_DOCUMENT).apply {
                addCategory(Intent.CATEGORY_OPENABLE)
                type = "application/octet-stream"
                putExtra(Intent.EXTRA_TITLE, offer.file.path)
                putExtra(Intent.EXTRA_LOCAL_ONLY, true)
            }, 1411)
        } catch (_: Exception) { offer.cancel(); finish() }
    }

    override fun onActivityResult(requestCode: Int, resultCode: Int, data: Intent?) {
        super.onActivityResult(requestCode, resultCode, data)
        val offer = original ?: return
        val uri = data?.data
        val app = applicationContext
        if (requestCode != 1411 || resultCode != RESULT_OK || uri == null ||
            uri.scheme != "content" || !SingleFileUi.unlocked(this) ||
            !offer.choose { SingleFileDocument(app, uri) }) {
            offer.cancel()
            finish()
        } else {
            // Keep the temporary SAF grant alive through the independent readback.
            moveTaskToBack(false)
        }
    }

    override fun onDestroy() {
        original?.cancel()
        super.onDestroy()
    }
}
