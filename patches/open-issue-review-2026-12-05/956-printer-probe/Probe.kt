package io.gitlab.maik3531.magnolienotes.ui
import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import java.net.InetAddress
import java.net.ServerSocket
import kotlinx.coroutines.*

suspend fun waitFor(predicate: () -> Boolean) = withTimeout(3_000) { while (!predicate()) delay(10) }
fun main() = runBlocking {
    val nsd = NsdManager()
    val loop = InetAddress.getLoopbackAddress()
    ServerSocket(0, 20, loop).use { server ->
        val info = NsdServiceInfo("Owned test endpoint", "_ipp._tcp.", loop, server.localPort)
        DruckerSuche(Context(nsd)).use { search ->
            search.starten()
            check(!search.erreichbar.value)
            nsd.found(info)
            waitFor { nsd.calls.get() == 1 }
            check(!search.erreichbar.value)
            nsd.fail = false
            // Give the unchanged product's real 15-second periodic task a chance to retry.
            delay(16_200)
            println("AFTER_TRANSIENT_RESOLVE_FAILURE calls=${nsd.calls.get()} reachable=${search.erreichbar.value}")
            val recovered = search.erreichbar.value
            nsd.lost(info); nsd.found(info)
            waitFor { search.erreichbar.value }
            println("AFTER_LOST_FOUND calls=${nsd.calls.get()} reachable=${search.erreichbar.value}")
            nsd.lost(info)
            waitFor { !search.erreichbar.value }
            println("AFTER_LOST reachable=${search.erreichbar.value}")
            check(recovered) { "A continuously announced reachable endpoint must recover after a transient resolver failure" }
        }
    }
}
