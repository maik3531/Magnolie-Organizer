package io.gitlab.maik3531.magnolienotes.telefon

import io.gitlab.maik3531.magnolienotes.netz.LanFreigabe

import android.content.Context
import android.net.Network
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import android.os.Build
import java.util.UUID
import java.util.concurrent.CompletableFuture
import java.util.concurrent.Semaphore
import java.util.concurrent.TimeUnit
import java.util.concurrent.TimeoutException
import java.util.concurrent.atomic.AtomicBoolean
import java.util.concurrent.atomic.AtomicReference

object TelefonEntdeckung {
    private data class ServiceInstance(val name: String?, val type: String?, val network: Network?)
    private class Announcement(val service: NsdServiceInfo, val instance: ServiceInstance)

    private fun NsdServiceInfo.instance() = ServiceInstance(serviceName, serviceType,
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) network else null)

    fun suchen(context: Context, waitMs: Long = 3000, peerId: String? = null): List<GefundenerDesktop> {
        LanFreigabe.pruefen()
        val lanMarke = LanFreigabe.marke()
        val aktiv = AtomicBoolean(true)
        val nsd = context.applicationContext.getSystemService(Context.NSD_SERVICE) as? NsdManager ?: return emptyList()
        val found = linkedMapOf<ServiceInstance, GefundenerDesktop>()
        val seen = mutableMapOf<ServiceInstance, Announcement>()
        val pending = ArrayDeque<Announcement>()
        val changed = Semaphore(0)
        val inFlight = AtomicReference<CompletableFuture<NsdServiceInfo?>?>()
        fun result() = synchronized(found) {
            if (!LanFreigabe.aktuell(lanMarke)) throw java.io.IOException(LanFreigabe.WARTET)
            found.values.distinctBy { it.deviceId }
        }
        fun stop() {
            if (aktiv.compareAndSet(true, false)) {
                inFlight.get()?.complete(null)
                changed.release()
            }
        }
        val listener = object : NsdManager.DiscoveryListener {
            override fun onStartDiscoveryFailed(serviceType: String?, errorCode: Int) = stop()
            override fun onStopDiscoveryFailed(serviceType: String?, errorCode: Int) = stop()
            override fun onDiscoveryStarted(serviceType: String?) {
                if (!aktiv.get() || !LanFreigabe.aktuell(lanMarke)) runCatching { nsd.stopServiceDiscovery(this) }
            }
            override fun onDiscoveryStopped(serviceType: String?) = stop()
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
                    pending.removeAll { it.instance in instances }
                }
            }
            override fun onServiceFound(serviceInfo: NsdServiceInfo?) {
                if (!aktiv.get() || !LanFreigabe.aktuell(lanMarke)) return
                val service = serviceInfo ?: return
                val instance = service.instance()
                synchronized(found) {
                    val announcement = Announcement(service, instance)
                    seen[instance] = announcement
                    found.remove(instance)
                    pending.removeAll { it.instance == instance }
                    pending.addLast(announcement)
                }
                changed.release()
            }
        }
        var started = false
        var lanWache: AutoCloseable? = null
        return try {
            lanWache = LanFreigabe.beobachten(AutoCloseable {
                stop()
                runCatching { nsd.stopServiceDiscovery(listener) }
            })
            LanFreigabe.pruefen()
            val began = System.nanoTime()
            val grace = TimeUnit.SECONDS.toNanos(2)
            val discoveryNanos = TimeUnit.MILLISECONDS.toNanos(waitMs).coerceIn(0, Long.MAX_VALUE - grace)
            nsd.discoverServices(TelefonParameter.NSD_TYP, NsdManager.PROTOCOL_DNS_SD, listener)
            started = true
            while (aktiv.get() && LanFreigabe.aktuell(lanMarke)) {
                val announcement = synchronized(found) { pending.removeFirstOrNull() }
                if (announcement == null) {
                    if (synchronized(found) { found.isNotEmpty() }) break
                    val remaining = discoveryNanos - (System.nanoTime() - began)
                    if (remaining <= 0 || !changed.tryAcquire(remaining, TimeUnit.NANOSECONDS)) break
                    continue
                }
                val remaining = discoveryNanos + grace - (System.nanoTime() - began)
                if (remaining <= 0) break
                val instance = announcement.instance
                if (synchronized(found) { seen[instance] !== announcement }) continue

                // Older Android NSD rejects a second resolveService while one is already active.
                val reply = CompletableFuture<NsdServiceInfo?>()
                inFlight.set(reply)
                val resolved = try {
                    if (!aktiv.get() || !LanFreigabe.aktuell(lanMarke)) break
                    resolve(nsd, announcement.service, reply)
                    reply.get(remaining, TimeUnit.NANOSECONDS)
                } catch (_: TimeoutException) {
                    break // Do not open a second resolve if Android has not finished the first.
                } finally { inFlight.compareAndSet(reply, null) } ?: continue
                val desktop = resolvedDesktop(announcement.service, resolved, peerId) ?: continue
                if (desktop.network != null && runCatching {
                        TelefonWlanRoute.find(context, desktop.host, desktop.localAddress, desktop.network)
                    }.isFailure) continue
                synchronized(found) {
                    if (aktiv.get() && seen[instance] === announcement) found[instance] = desktop
                }
            }
            result()
        } catch (_: InterruptedException) {
            Thread.currentThread().interrupt()
            result()
        } catch (_: Exception) { result() }
        finally { stop(); lanWache?.close(); if (started) runCatching { nsd.stopServiceDiscovery(listener) } }
    }

    @Suppress("DEPRECATION")
    private fun resolve(nsd: NsdManager, service: NsdServiceInfo, reply: CompletableFuture<NsdServiceInfo?>) {
        runCatching {
            nsd.resolveService(service, object : NsdManager.ResolveListener {
                override fun onResolveFailed(serviceInfo: NsdServiceInfo?, errorCode: Int) { reply.complete(null) }
                override fun onServiceResolved(serviceInfo: NsdServiceInfo?) { reply.complete(serviceInfo) }
            })
        }.onFailure { reply.complete(null) }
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
