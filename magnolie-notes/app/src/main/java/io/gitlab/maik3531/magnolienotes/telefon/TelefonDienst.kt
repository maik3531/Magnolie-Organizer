package io.gitlab.maik3531.magnolienotes.telefon

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.Context
import android.content.Intent
import android.os.Build
import android.os.IBinder
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import io.gitlab.maik3531.magnolienotes.MainActivity
import io.gitlab.maik3531.magnolienotes.MagnolieApp
import io.gitlab.maik3531.magnolienotes.R
import io.gitlab.maik3531.magnolienotes.VerbindungsHinweis
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.flow.collectLatest
import kotlinx.coroutines.launch
import kotlinx.coroutines.Job
import kotlinx.coroutines.delay
import kotlinx.coroutines.isActive
import kotlinx.coroutines.withContext

class TelefonDienst : Service() {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private var wifiListener: TelefonWlanCallback? = null
    private var werk: TelefonWerk? = null
    private var startJob: Job? = null

    override fun onBind(intent: Intent?): IBinder? = null
    override fun onCreate() {
        super.onCreate(); channel()
    }
    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == STOP) {
            startJob?.cancel()
            stopListeningForWifi()
            TelefonAblage.get(this).setEnabled(false)
            TelefonWerk.get(this).serviceStopped()
            VerbindungsHinweis.entfernen(this); stopSelf(); return START_NOT_STICKY
        }
        if (!TelefonAblage.wasEnabled(this)) {
            // A queued foreground start can race a deliberate stop.
            startJob?.cancel()
            stopListeningForWifi()
            if (intent != null) foreground()
            VerbindungsHinweis.entfernen(this)
            stopSelf(startId)
            return START_NOT_STICKY
        }
        foreground()
        if (startJob?.isActive == true) return START_STICKY
        startJob = scope.launch {
            if (!(application as MagnolieApp).awaitReady() || !TelefonAblage.wasEnabled(this@TelefonDienst)) {
                VerbindungsHinweis.entfernen(this@TelefonDienst)
                // A duplicate start may have arrived while we waited.
                stopSelf()
                return@launch
            }
            val current = TelefonWerk.get(this@TelefonDienst)
            werk = current
            val started = runCatching { withContext(Dispatchers.IO) { current.serviceStarted() } }
            if (started.isFailure) {
                VerbindungsHinweis.entfernen(this@TelefonDienst); stopSelf(); return@launch
            }
            listenForWifi()
            launch(Dispatchers.IO) {
                while (isActive) {
                    delay(60_000)
                    runCatching { current.maintenance() }
                }
            }
            current.state.collectLatest { foreground(it) }
        }
        return START_STICKY
    }
    override fun onDestroy() {
        scope.cancel()
        stopListeningForWifi()
        werk?.serviceStopped()
        werk = null
        VerbindungsHinweis.entfernen(this)
        super.onDestroy()
    }

    private fun listenForWifi() {
        if (wifiListener != null || !TelefonAblage.wasEnabled(this)) return
        val manager = getSystemService(ConnectivityManager::class.java) ?: return
        val current = werk ?: return
        val listener = TelefonWlanCallback(manager) { available ->
            if (TelefonAblage.wasEnabled(this)) current.wifiChanged(available)
        }
        wifiListener = listener
        listener.start()
    }

    private fun stopListeningForWifi() {
        val listener = wifiListener ?: return
        wifiListener = null
        listener.close()
    }

    private fun foreground(state: TelefonUiZustand? = null) {
        val open = PendingIntent.getActivity(this, 0, Intent(this, MainActivity::class.java), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val stop = PendingIntent.getService(this, 1, Intent(this, TelefonDienst::class.java).setAction(STOP), PendingIntent.FLAG_IMMUTABLE or PendingIntent.FLAG_UPDATE_CURRENT)
        val peer = state?.peer?.display_name.orEmpty()
        val text = when (state?.connection) {
            TelefonVerbindungsstatus.DISCOVERING -> getString(R.string.telefon_dienst_sucht)
            TelefonVerbindungsstatus.HANDSHAKING, TelefonVerbindungsstatus.AUTHENTICATING,
            TelefonVerbindungsstatus.CODE_PENDING -> getString(R.string.telefon_dienst_verbindet,
                state?.pairingName.orEmpty().ifBlank { peer.ifBlank { getString(R.string.telefon_status_gepaart) } })
            TelefonVerbindungsstatus.ONLINE_WIFI -> getString(R.string.telefon_dienst_wlan, peer)
            TelefonVerbindungsstatus.ONLINE_BLUETOOTH -> getString(R.string.telefon_dienst_bluetooth, peer)
            TelefonVerbindungsstatus.ERROR -> getString(R.string.telefon_dienst_fehler)
            else -> getString(R.string.telefon_dienst_laeuft)
        }
        val notification = Notification.Builder(this, CHANNEL).setContentTitle(getString(R.string.telefon_titel))
            .setContentText(text).setSmallIcon(R.drawable.ic_baum).setContentIntent(open)
            .addAction(0, getString(R.string.telefon_trennen), stop).setOngoing(true).setOnlyAlertOnce(true).build()
        VerbindungsHinweis.aktualisieren(this, VerbindungsHinweis.Quelle.TELEFON, notification)
    }
    private fun channel() {
        val manager = getSystemService(NotificationManager::class.java) ?: return
        if (manager.getNotificationChannel(CHANNEL) == null) manager.createNotificationChannel(
            NotificationChannel(CHANNEL, getString(R.string.telefon_dienst_kanal), NotificationManager.IMPORTANCE_LOW).apply { setShowBadge(false) })
    }
    companion object {
        const val STOP = "io.gitlab.maik3531.magnolienotes.telefon.STOP"
        private const val CHANNEL = "magnolie_phone"
        fun start(context: Context) {
            TelefonAblage.get(context).setEnabled(true)
            resumeIfEnabled(context)
        }
        internal fun resumeIfEnabled(context: Context) {
            if (TelefonAblage.wasEnabled(context))
                context.startForegroundService(Intent(context, TelefonDienst::class.java))
        }
        fun stop(context: Context) {
            TelefonAblage.get(context).setEnabled(false)
            TelefonWerk.get(context).serviceStopped()
            context.stopService(Intent(context, TelefonDienst::class.java))
        }
    }
}

// Keep subsequent reports on the connectivity thread, not the UI thread.
internal class TelefonWlanCallback(
    private val manager: ConnectivityManager,
    report: (Boolean) -> Unit,
) : ConnectivityManager.NetworkCallback(), AutoCloseable {
    @Volatile private var report: ((Boolean) -> Unit)? = report
    private val networks = TelefonWlanBestand<Network>()
    private val request = NetworkRequest.Builder()
        .addTransportType(NetworkCapabilities.TRANSPORT_WIFI).build()

    @Synchronized
    fun start() {
        manager.registerNetworkCallback(request, this)
        // Seed once after registration, before queued callbacks can run.
        val initial = manager.allNetworks.filter { manager.getNetworkCapabilities(it)?.matchesWifi() == true }
        report?.invoke(networks.seed(initial))
    }

    // From API 26 Android supplies capabilities immediately after onAvailable.
    override fun onCapabilitiesChanged(network: Network, caps: NetworkCapabilities) {
        update(network, caps.matchesWifi())
    }

    override fun onLost(network: Network) = update(network, false)

    private fun update(network: Network, wifi: Boolean) {
        val next = synchronized(this) { networks.update(network, wifi) } ?: return
        report?.invoke(next)
    }

    override fun close() {
        if (report == null) return
        report = null
        runCatching { manager.unregisterNetworkCallback(this) }
    }

    // allNetworks also exposes networks for which this listener won't receive onLost.
    private fun NetworkCapabilities.matchesWifi(): Boolean {
        if (hasTransport(NetworkCapabilities.TRANSPORT_VPN) ||
            hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)) return false
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.S) return request.canBeSatisfiedBy(this)

        // API 26–30: Wi-Fi plus the default capabilities of NetworkRequest.Builder.
        return hasTransport(NetworkCapabilities.TRANSPORT_WIFI) &&
            hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_RESTRICTED) &&
            hasCapability(NetworkCapabilities.NET_CAPABILITY_TRUSTED) &&
            hasCapability(NetworkCapabilities.NET_CAPABILITY_NOT_VPN)
    }
}

internal class TelefonWlanBestand<T> {
    private val present = mutableSetOf<T>()

    fun seed(initial: Collection<T>): Boolean {
        present.addAll(initial)
        return present.isNotEmpty()
    }

    fun update(network: T, wifi: Boolean): Boolean? = when {
        wifi -> if (present.add(network)) true else null
        present.remove(network) && present.isEmpty() -> false
        else -> null
    }
}
