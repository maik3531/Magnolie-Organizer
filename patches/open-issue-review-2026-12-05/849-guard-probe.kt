data class TelefonPeer(val device_id: String, val static_public: String, val state: String = "paired")
data class GefundenerDesktop(val deviceId: String)
class TelefonProtokollFehler(message: String): RuntimeException(message)
class TelefonSecureChannel
class Pipe(var current: Boolean = true) { fun aktuell() = current }
class Storage(var on: Boolean = true) { fun enabled() = on }
internal fun knownReconnectTarget(current: TelefonPeer, saved: List<TelefonPeer>, found: List<GefundenerDesktop>, explicitSelection: String? = null): GefundenerDesktop? {
    val known = found.filter { desktop -> (explicitSelection == null || desktop.deviceId == explicitSelection) &&
        saved.any { it.device_id == desktop.deviceId && it.state == "paired" } }
    return known.firstOrNull { it.deviceId == current.device_id } ?: known.firstOrNull()
}
class GuardHost {
    var serviceRunning = true
    val storage = Storage()
    var pairingGeneration = 1L
    var peer: TelefonPeer? = null
    var activeTransport: Pair<String, Pipe>? = null
    val sessionPipes = mutableMapOf<TelefonSecureChannel, Pipe>()
    var activeChannel: TelefonSecureChannel? = null
    var receiveValid = true
    fun pruefeEmpfang() { if (!receiveValid) throw TelefonProtokollFehler("mock receive revoked") }
    fun safePeer() = peer
    @Synchronized internal fun sessionTransportAktuell(channel: TelefonSecureChannel, generation: Long,
        establishedOnly: Boolean = true): Boolean {
        if (!serviceRunning || !storage.enabled() || generation != pairingGeneration) return false
        val pipe = activeTransport?.second ?: return false
        if (!pipe.aktuell()) return false
        val original = sessionPipes[channel]
        if (original !== pipe) return false
        return activeChannel === channel || (!establishedOnly && activeChannel == null)
    }
    internal fun <T> peerEffect(expected: TelefonPeer, generation: Long, effect: (TelefonPeer) -> T): T = synchronized(this) {
        // Only an active receive/session scope installs this check. Independent
        // local configuration stays usable while a network permission is absent.
        pruefeEmpfang()
        val current = safePeer()?.takeIf { generation == pairingGeneration &&
            it.device_id == expected.device_id && it.static_public == expected.static_public }
            ?: throw TelefonProtokollFehler("Unbekannte Gegenstelle.")
        effect(current)
    }
}
fun main() {
    var total=0
    fun verify(name:String, result:Boolean) { check(result) { name }; total++; println("PASS $name") }
    val a=TelefonPeer("A","key-A"); val b=TelefonPeer("B","key-B"); val c=TelefonPeer("C","key-C"); val unverified=c.copy(state="paired_unverified")
    val da=GefundenerDesktop("A"); val db=GefundenerDesktop("B"); val dc=GefundenerDesktop("C"); val dx=GefundenerDesktop("X")
    verify("three saved identities: explicit B offline, C and unknown online, do not switch", knownReconnectTarget(b,listOf(a,b,c),listOf(dc,dx),"B")==null)
    verify("automatic fallback excludes unverified C and unknown X", knownReconnectTarget(a,listOf(a,b,unverified),listOf(dc,dx,db))==db)
    val h=GuardHost(); val pA=Pipe(); val chA=TelefonSecureChannel(); val pB=Pipe(); val chB=TelefonSecureChannel(); val pA2=Pipe(); val chA2=TelefonSecureChannel()
    h.peer=a; h.activeTransport="WIFI" to pA; h.activeChannel=chA; h.sessionPipes[chA]=pA
    var mutations=0
    fun effect(who:TelefonPeer, gen:Long):Boolean = runCatching { h.peerEffect(who,gen) { mutations++ } }.isSuccess
    verify("A initially accepted", h.sessionTransportAktuell(chA,1) && effect(a,1) && mutations==1)
    h.peer=b; h.pairingGeneration=2; h.activeTransport="BLUETOOTH" to pB; h.activeChannel=chB; h.sessionPipes[chB]=pB
    verify("A old channel and peer rejected after switch to B", !h.sessionTransportAktuell(chA,1) && !effect(a,1) && mutations==1)
    verify("B current channel and peer accepted", h.sessionTransportAktuell(chB,2) && effect(b,2) && mutations==2)
    h.peer=a; h.pairingGeneration=3; h.activeTransport="WIFI" to pA2; h.activeChannel=chA2; h.sessionPipes[chA2]=pA2
    verify("A-B-A old generation still rejected even with same key and ID", !effect(a,1) && !h.sessionTransportAktuell(chA,1) && mutations==2)
    verify("A-B-A old channel rejected even when current generation supplied", !h.sessionTransportAktuell(chA,3) && !h.sessionTransportAktuell(chB,3))
    verify("current A channel but wrong key peer rejected", h.sessionTransportAktuell(chA2,3) && !effect(a.copy(static_public="changed"),3) && mutations==2)
    h.receiveValid=false
    verify("receive scope revoked rejects side effect even with matching generation", !effect(a,3) && mutations==2)
    h.receiveValid=true; h.storage.on=false
    verify("disabled transport blocks same current channel", !h.sessionTransportAktuell(chA2,3))
    h.storage.on=true; pA2.current=false
    verify("retired pipe blocks same current channel", !h.sessionTransportAktuell(chA2,3))
    pA2.current=true; h.activeChannel=null
    verify("pre-establishment only explicit non-established path allowed", !h.sessionTransportAktuell(chA2,3) && h.sessionTransportAktuell(chA2,3,false) && !h.sessionTransportAktuell(chA,3,false))
    h.activeChannel=chA2
    verify("new A current accepted after restoration", h.sessionTransportAktuell(chA2,3) && effect(a,3) && mutations==3)
    println("TOTAL $total/$total")
}
