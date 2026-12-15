package io.gitlab.maik3531.magnolienotes.telefon

import android.content.Context
import android.net.ConnectivityManager
import android.net.LinkProperties
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import java.io.IOException
import java.net.InetAddress
import java.net.Socket
import java.util.concurrent.atomic.AtomicBoolean

/** Network and destination of the actual local socket, independent of status reports. */
internal class TelefonWlanRoute private constructor(
    private val manager: ConnectivityManager,
    internal val network: Network,
    internal val address: InetAddress,
    private val localAddress: InetAddress?,
) {
    private fun current(): Boolean = runCatching {
        manager.localWifiRoute(network, address, localAddress)
    }.getOrDefault(false)

    internal fun bind(socket: Socket): AutoCloseable {
        val callback = object : ConnectivityManager.NetworkCallback() {
            override fun onLost(lost: Network) {
                if (lost == network) runCatching { socket.close() }
            }

            override fun onCapabilitiesChanged(changed: Network, capabilities: NetworkCapabilities) {
                if (changed == network && !capabilities.isWifi()) runCatching { socket.close() }
            }

            override fun onLinkPropertiesChanged(changed: Network, link: LinkProperties) {
                if (changed == network && !link.directRoute(address, localAddress)) runCatching { socket.close() }
            }
        }
        manager.registerNetworkCallback(NetworkRequest.Builder().addTransportType(NetworkCapabilities.TRANSPORT_WIFI).build(), callback)
        val closed = AtomicBoolean()
        val watch = AutoCloseable {
            if (closed.compareAndSet(false, true)) manager.unregisterNetworkCallback(callback)
        }
        try {
            network.bindSocket(socket)
            if (!current()) throw IOException(UNAVAILABLE)
            return watch
        } catch (error: Exception) {
            runCatching { watch.close() }
            throw error
        }
    }

    companion object {
        const val UNAVAILABLE = "Kein lokaler WLAN-Weg zum Organizer verfügbar."

        internal fun find(context: Context, host: String, localAddress: InetAddress?,
                          discoveredNetwork: Network? = null): TelefonWlanRoute {
            if (host.isBlank()) throw IOException(UNAVAILABLE)
            val manager = context.getSystemService(ConnectivityManager::class.java) ?: throw IOException(UNAVAILABLE)
            val preferred = manager.boundNetworkForProcess ?: manager.activeNetwork
            val networks = if (discoveredNetwork != null) listOf(discoveredNetwork)
                else (listOfNotNull(preferred) + manager.allNetworks).distinct()
            for (network in networks) {
                if (manager.getNetworkCapabilities(network)?.isWifi() != true) continue
                val addresses = runCatching { network.getAllByName(host) }.getOrNull() ?: continue
                val direct = addresses.firstOrNull { manager.localWifiRoute(network, it, localAddress) } ?: continue
                return TelefonWlanRoute(manager, network, direct, localAddress)
            }
            throw IOException(UNAVAILABLE)
        }

        private fun NetworkCapabilities.isWifi() = hasTransport(NetworkCapabilities.TRANSPORT_WIFI) &&
            !hasTransport(NetworkCapabilities.TRANSPORT_VPN) && !hasTransport(NetworkCapabilities.TRANSPORT_CELLULAR)

        private fun ConnectivityManager.localWifiRoute(network: Network, address: InetAddress,
            localAddress: InetAddress?) = getNetworkCapabilities(network)?.isWifi() == true &&
            getLinkProperties(network)?.directRoute(address, localAddress) == true

        private fun LinkProperties.directRoute(address: InetAddress, localAddress: InetAddress?): Boolean {
            if (address.isAnyLocalAddress || address.isLoopbackAddress || address.isMulticastAddress) return false
            if (localAddress != null && linkAddresses.none { it.address == localAddress }) return false
            val matching = routes.filter { it.matches(address) }
            val longest = matching.maxOfOrNull { it.destination.prefixLength } ?: return false
            return longest > 0 && matching.none { it.destination.prefixLength == longest && it.hasGateway() }
        }
    }
}
