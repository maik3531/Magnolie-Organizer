package io.gitlab.maik3531.magnolienotes.ui
import android.content.Context
import android.net.nsd.NsdManager
import android.net.nsd.NsdServiceInfo
import java.net.InetAddress
import java.net.ServerSocket
import java.util.concurrent.TimeUnit
import kotlinx.coroutines.*

fun main() = runBlocking {
    val loop = InetAddress.getLoopbackAddress()
    ServerSocket(0, 20, loop).use { server ->
        val nsd = NsdManager().apply { defer = true }
        val info = NsdServiceInfo("Owned test endpoint", "_ipp._tcp.", loop, server.localPort)
        val search = DruckerSuche(Context(nsd))
        try {
            search.starten()
            nsd.found(info)
            val old = checkNotNull(nsd.callbacks.poll(2, TimeUnit.SECONDS))
            repeat(10) { nsd.found(info) }
            check(nsd.calls.get() == 1)
            println("PASS duplicate announcements during outstanding resolution")
            nsd.lost(info); nsd.found(info)
            old.second.onServiceResolved(old.first)
            val current = checkNotNull(nsd.callbacks.poll(2, TimeUnit.SECONDS))
            check(nsd.calls.get() == 2)
            check(!search.erreichbar.value) { "Previous announcement's late callback made replacement reachable" }
            println("PASS late resolution after lost/found rejected")
            current.second.onServiceResolved(current.first)
            waitFor { search.erreichbar.value }
            repeat(10) { nsd.found(info) }
            delay(100)
            check(nsd.calls.get() == 2)
            println("PASS new resolution and duplicate resolved announcements")
            nsd.lost(info)
            waitFor { !search.erreichbar.value }
            println("PASS service loss clears reachability")
            nsd.found(info)
            val closing = checkNotNull(nsd.callbacks.poll(2, TimeUnit.SECONDS))
            search.close()
            closing.second.onServiceResolved(closing.first)
            delay(150)
            check(!search.erreichbar.value && nsd.listeners.isEmpty())
            println("PASS late resolution after close rejected; listeners removed")
        } finally { search.close() }
    }
}
