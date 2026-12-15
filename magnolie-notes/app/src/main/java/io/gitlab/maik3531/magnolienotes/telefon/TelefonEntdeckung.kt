package io.gitlab.maik3531.magnolienotes.telefon

import io.gitlab.maik3531.magnolienotes.netz.LanFreigabe

import android.content.Context
import android.net.Network
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Build
import java.util.UUID
import java.util.concurrent.CountDownLatch
import java.util.concurrent.TimeUnit
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicInteger

object TelefonEntdeckung {
    private data class ServiceInstance(val name: String?, val type: String?, val network: Network?)

    private fun NsdServiceInfo.instance() = ServiceInstance(serviceName, serviceType,
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) network else null)

    fun suchen(context: Context, waitMs: Long = 3000, peerId: String? = null): List<GefundenerDesktop> {
        LanFreigabe.pruefen()
        val lanMarke = LanFreigabe.marke()
        val aktiv = AtomicBoolean(true)
        val nsd = context.applicationContext.getSystemService(Context.NSD_SERVICE) as? NsdManager ?: return emptyList()
        val found = linkedMapOf<ServiceInstance, GefundenerDesktop>()
        val seen = mutableMapOf<ServiceInstance, Any>()
        fun result() = synchronized(found) {
            if (!LanFreigabe.aktuell(lanMarke)) throw java.io.IOException(LanFreigabe.WARTET)
            found.values.distinctBy { it.deviceId }
        }
        val done = CountDownLatch(1)
        val resolving = AtomicInteger(0)
        val listener = object : NsdManager.DiscoveryListener {
            override fun onStartDiscoveryFailed(serviceType: String?, errorCode: Int) = done.countDown()
            override fun onStopDiscoveryFailed(serviceType: String?, errorCode: Int) = done.countDown()
            override fun onDiscoveryStarted(serviceType: String?) {
                if (!aktiv.get() || !LanFreigabe.aktuell(lanMarke)) runCatching { nsd.stopServiceDiscovery(this) }
            }
            override fun onDiscoveryStopped(serviceType: String?) = done.countDown()
            override fun onServiceLost(serviceInfo: NsdServiceInfo?) {
                val lost = serviceInfo?.instance() ?: return
                synchronized(found) {
                    val instances = seen.keys.filter {
                        it.name == lost.name && it.type == lost.type &&
                            (lost.network == null || it.network == null || it.network == lost.network)
                    }
                    for (instance in instances) {
                        seen.remove(instance)
                        found.remove(instance)
                    }
                }
            }
            override fun onServiceFound(serviceInfo: NsdServiceInfo?) {
                if (!aktiv.get() || !LanFreigabe.aktuell(lanMarke)) return
                val service = serviceInfo ?: return
                val instance = service.instance()
                val resolveOwner = Any()
                synchronized(found) {
                    seen[instance] = resolveOwner
                    found.remove(instance)
                }
                resolving.incrementAndGet()
                val ended = AtomicBoolean(false)
                fun finishResolve() { if (ended.compareAndSet(false, true)) resolving.decrementAndGet() }
                @Suppress("DEPRECATION")
                runCatching { nsd.resolveService(service, object : NsdManager.ResolveListener {
                    override fun onResolveFailed(serviceInfo: NsdServiceInfo?, errorCode: Int) = finishResolve()
                    override fun onServiceResolved(serviceInfo: NsdServiceInfo?) {
                        try {
                            if (!aktiv.get() || !LanFreigabe.aktuell(lanMarke) ||
                                synchronized(found) { seen[instance] !== resolveOwner }) return
                            val resolved = serviceInfo ?: return
                            val desktop = resolvedDesktop(service, resolved, peerId) ?: return
                            if (desktop.network != null && runCatching {
                                    TelefonWlanRoute.find(context, desktop.host, desktop.localAddress, desktop.network)
                                }.isFailure) return
                            synchronized(found) {
                                if (aktiv.get() && seen[instance] === resolveOwner) {
                                    found[instance] = desktop
                                    done.countDown()
                                }
                            }
                        } finally {
                            finishResolve()
                        }
                    }
                }) }.onFailure { finishResolve() }
            }
        }
        var started = false
        var lanWache: AutoCloseable? = null
        return try {
            lanWache = LanFreigabe.beobachten(AutoCloseable {
                aktiv.set(false)
                done.countDown()
                runCatching { nsd.stopServiceDiscovery(listener) }
            })
            LanFreigabe.pruefen()
            nsd.discoverServices(TelefonParameter.NSD_TYP, NsdManager.PROTOCOL_DNS_SD, listener)
            started = true
            done.await(waitMs, TimeUnit.MILLISECONDS)
            var waited = 0
            while (resolving.get() > 0 && waited < 2000) { Thread.sleep(50); waited += 50 }
            result()
        } catch (_: InterruptedException) {
            Thread.currentThread().interrupt()
            result()
        } catch (_: Exception) { result() }
        finally { aktiv.set(false); lanWache?.close(); if (started) runCatching { nsd.stopServiceDiscovery(listener) } }
    }

    @Suppress("DEPRECATION")
    internal fun resolvedDesktop(service: NsdServiceInfo, resolved: NsdServiceInfo, peerId: String?): GefundenerDesktop? {
        fun attribute(name: String) = resolved.attributes?.get(name)?.toString(Charsets.UTF_8).orEmpty()
        val id = attribute("id")
        val token = attribute("token")
        val pairing = peerId == null
        if (attribute("v") != "1" || attribute("role") != "desktop" ||
            (pairing && attribute("pair") != "1") || (!pairing && id != peerId) ||
            runCatching { UUID.fromString(id) }.isFailure || (pairing && runCatching { TelefonKrypto.b64(token, 16) }.isFailure) ||
            resolved.port != TelefonParameter.PORT) return null
        val host = resolved.host?.hostAddress ?: return null
        val network = if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
            val discovered = service.network
            val resolvedNetwork = resolved.network
            if (discovered != null && resolvedNetwork != null && discovered != resolvedNetwork) return null
            resolvedNetwork ?: discovered
        } else null
        return GefundenerDesktop(id.lowercase(), attribute("name").take(60), host, token, network = network)
    }
}
