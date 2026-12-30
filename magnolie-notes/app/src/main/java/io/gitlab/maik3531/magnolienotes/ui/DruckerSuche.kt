package io.gitlab.maik3531.magnolienotes.ui

import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import kotlinx.coroutines.*
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.sync.Mutex
import kotlinx.coroutines.sync.withLock
import java.net.InetAddress
import java.net.InetSocketAddress
import java.net.Socket
import kotlin.coroutines.resume

internal object DruckerEinstellungen {
    private fun prefs(context: Context) = context.applicationContext.getSharedPreferences("magnolie_print_view", Context.MODE_PRIVATE)
    fun automatisch(context: Context) = prefs(context).getBoolean("only_available_wifi_printer", true)
    fun automatisch(context: Context, value: Boolean) { check(prefs(context).edit().putBoolean("only_available_wifi_printer", value).commit()) }
}

/** Foreground-only IPP discovery. An announcement alone is not a reachability result. */
@Suppress("DEPRECATION") // Legacy resolver is needed on supported Android 8–12 devices.
internal class DruckerSuche(
    context: Context,
    dispatcher: CoroutineDispatcher = Dispatchers.IO,
) : AutoCloseable {
    private val manager = context.applicationContext.getSystemService(NsdManager::class.java)
    private val scope = CoroutineScope(SupervisorJob() + dispatcher)
    // Announcement identity fences queued and late results across Lost/Found.
    // All mutable announcement state is protected by stateLock.
    private class Announcement(val info: NsdServiceInfo) {
        var queued = false
        var endpoint: Pair<InetAddress, Int>? = null
    }
    private val pending = Channel<Announcement>(64)
    private val announced = linkedMapOf<String, Announcement>()
    private var retryJob: Job? = null // Guarded by stateLock, like announced.
    private val listeners = mutableListOf<NsdManager.DiscoveryListener>()
    private val found = MutableStateFlow(false)
    private val probeLock = Mutex()
    private val stateLock = Any()
    val erreichbar: StateFlow<Boolean> = found
    @Volatile private var closed = false
    private fun key(info: NsdServiceInfo) = info.serviceType.trimEnd('.') + "\u0000" + info.serviceName

    // Called with stateLock held; at most one queued or in-flight resolve per announcement.
    private fun queueResolution(announcement: Announcement) {
        if (!closed && !announcement.queued && announcement.endpoint == null &&
            announced[key(announcement.info)] === announcement) {
            announcement.queued = pending.trySend(announcement).isSuccess
        }
    }

    // Arm the first delay at Found, even when the resolver dispatcher is busy.
    private fun startRetries() = scope.launch(start = CoroutineStart.UNDISPATCHED) {
        while (isActive) {
            delay(15_000)
            synchronized(stateLock) {
                if (!isActive) return@launch
                announced.values.forEach(::queueResolution)
            }
            pruefen()
        }
    }

    fun starten() {
        val nsd = manager ?: return
        scope.launch {
            for (announcement in pending) {
                val info = announcement.info
                if (!synchronized(stateLock) { !closed && announced[key(info)] === announcement }) continue
                val endpoint = withTimeoutOrNull(5_000) {
                    suspendCancellableCoroutine<Pair<InetAddress, Int>?> { continuation ->
                        try {
                            nsd.resolveService(info, object : NsdManager.ResolveListener {
                                override fun onResolveFailed(service: NsdServiceInfo, code: Int) { if (continuation.isActive) continuation.resume(null) }
                                override fun onServiceResolved(service: NsdServiceInfo) {
                                    if (continuation.isActive) continuation.resume(service.host?.let { it to service.port })
                                }
                            })
                        } catch (_: RuntimeException) { if (continuation.isActive) continuation.resume(null) }
                    }
                }
                synchronized(stateLock) {
                    announcement.queued = false
                    if (!closed && announced[key(info)] === announcement && endpoint != null && endpoint.second in 1..65535) {
                        announcement.endpoint = endpoint
                    }
                }
                pruefen()
            }
        }
        for (type in listOf("_ipp._tcp.", "_ipps._tcp.")) {
            val listener = object : NsdManager.DiscoveryListener {
                override fun onDiscoveryStarted(serviceType: String) {}
                override fun onDiscoveryStopped(serviceType: String) {}
                override fun onStartDiscoveryFailed(serviceType: String, errorCode: Int) { runCatching { nsd.stopServiceDiscovery(this) } }
                override fun onStopDiscoveryFailed(serviceType: String, errorCode: Int) {}
                override fun onServiceFound(info: NsdServiceInfo) {
                    synchronized(stateLock) {
                        if (!closed && announced.size < 64 && key(info) !in announced) {
                            val announcement = Announcement(info)
                            announced[key(info)] = announcement
                            queueResolution(announcement)
                            if (announced.size == 1) retryJob = startRetries()
                        }
                    }
                }
                override fun onServiceLost(info: NsdServiceInfo) {
                    synchronized(stateLock) {
                        if (announced.remove(key(info)) != null && announced.isEmpty()) {
                            retryJob?.cancel()
                            retryJob = null
                        }
                    }
                    scope.launch { pruefen() }
                }
            }
            listeners += listener
            runCatching { nsd.discoverServices(type, NsdManager.PROTOCOL_DNS_SD, listener) }
        }
    }

    private suspend fun pruefen() = probeLock.withLock {
        val candidates = synchronized(stateLock) {
            announced.values.mapNotNull { announcement -> announcement.endpoint?.let { announcement to it } }
        }
        var reachable: Pair<Announcement, Pair<InetAddress, Int>>? = null
        for ((announcement, endpoint) in candidates) {
            currentCoroutineContext().ensureActive()
            val available = runCatching { Socket().use { it.connect(InetSocketAddress(endpoint.first, endpoint.second), 1000) }; true }.getOrDefault(false)
            if (available && synchronized(stateLock) { announced[key(announcement.info)] === announcement }) {
                reachable = announcement to endpoint
                break
            }
        }
        currentCoroutineContext().ensureActive()
        synchronized(stateLock) {
            if (!closed) found.value = reachable?.let { (announcement, endpoint) ->
                announced[key(announcement.info)] === announcement && announcement.endpoint == endpoint
            } == true
        }
    }

    override fun close() {
        synchronized(stateLock) { closed = true; announced.clear(); found.value = false }
        listeners.forEach { listener -> runCatching { manager?.stopServiceDiscovery(listener) } }
        listeners.clear(); pending.close(); scope.cancel(); found.value = false
    }
}
