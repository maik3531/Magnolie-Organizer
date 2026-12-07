package android.net.nsd
import java.net.InetAddress
import java.util.concurrent.ConcurrentHashMap
import java.util.concurrent.LinkedBlockingQueue
import java.util.concurrent.atomic.AtomicInteger
class NsdServiceInfo(val serviceName: String, val serviceType: String, val host: InetAddress?, val port: Int)
class NsdManager {
    companion object { const val PROTOCOL_DNS_SD = 1 }
    interface DiscoveryListener {
        fun onDiscoveryStarted(serviceType: String)
        fun onDiscoveryStopped(serviceType: String)
        fun onStartDiscoveryFailed(serviceType: String, errorCode: Int)
        fun onStopDiscoveryFailed(serviceType: String, errorCode: Int)
        fun onServiceFound(info: NsdServiceInfo)
        fun onServiceLost(info: NsdServiceInfo)
    }
    interface ResolveListener {
        fun onResolveFailed(service: NsdServiceInfo, code: Int)
        fun onServiceResolved(service: NsdServiceInfo)
    }
    val listeners = ConcurrentHashMap<String, DiscoveryListener>()
    val calls = AtomicInteger()
    @Volatile var fail = true
    @Volatile var defer = false
    val callbacks = LinkedBlockingQueue<Pair<NsdServiceInfo, ResolveListener>>()
    fun discoverServices(type: String, protocol: Int, listener: DiscoveryListener) { listeners[type] = listener; listener.onDiscoveryStarted(type) }
    fun stopServiceDiscovery(listener: DiscoveryListener) { listeners.entries.removeIf { it.value == listener } }
    fun resolveService(info: NsdServiceInfo, listener: ResolveListener) {
        val fails = fail
        calls.incrementAndGet()
        if (defer) callbacks.add(info to listener)
        else if (fails) listener.onResolveFailed(info, 0) else listener.onServiceResolved(info)
    }
    fun found(info: NsdServiceInfo) { listeners.getValue(info.serviceType).onServiceFound(info) }
    fun lost(info: NsdServiceInfo) { listeners.getValue(info.serviceType).onServiceLost(info) }
}
