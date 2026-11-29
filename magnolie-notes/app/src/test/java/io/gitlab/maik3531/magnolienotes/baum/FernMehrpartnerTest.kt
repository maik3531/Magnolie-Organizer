package io.gitlab.maik3531.magnolienotes.baum

import android.app.Application
import android.content.Context
import android.content.ContextWrapper
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.net.NetworkInfo
import androidx.test.core.app.ApplicationProvider
import io.gitlab.maik3531.magnolienotes.daten.*
import io.gitlab.maik3531.magnolienotes.netz.LanFreigabe
import kotlinx.serialization.json.JsonObject
import org.junit.After
import org.junit.Assert.*
import org.junit.Before
import org.junit.Rule
import org.junit.Test
import org.junit.rules.TemporaryFolder
import org.junit.runner.RunWith
import org.robolectric.RobolectricTestRunner
import org.robolectric.Shadows.shadowOf
import org.robolectric.annotation.Config
import org.robolectric.shadows.ShadowNetworkInfo
import java.io.File
import java.util.concurrent.atomic.AtomicReference
import javax.crypto.spec.SecretKeySpec

/** #849: real loopback HTTP and production FS1, with Android connectivity simulated.
 * No remote Transport double: Baumwerk's normal WlanTransport and its pre-write
 * authorization callback run for every request. This is not a radio/WAN test.
 */
@RunWith(RobolectricTestRunner::class)
@Config(sdk = [35], application = Application::class)
class FernMehrpartnerTest {
    @get:Rule val temporary = TemporaryFolder()
    private val hosts = mutableListOf<FernMehrpartnerHost>()
    private lateinit var context: Context
    private lateinit var connectivity: ConnectivityManager
    private lateinit var storage: Ablage
    private lateinit var work: Baumwerk
    private lateinit var own: EigeneIdentitaet
    private val key = SecretKeySpec(ByteArray(32) { 49 }, "AES")

    private fun identity(id: String): EigeneIdentitaet {
        val keys = Krypto.neuesSchluesselpaar()
        return EigeneIdentitaet(id, id, Krypto.b64(keys.second), Krypto.b64(keys.first), 0)
    }

    @Before fun setUp() {
        val directory = temporary.newFolder("sender")
        context = object : ContextWrapper(ApplicationProvider.getApplicationContext<Context>()) {
            override fun getApplicationContext(): Context = this
            override fun getFilesDir(): File = directory
        }
        connectivity = context.getSystemService(ConnectivityManager::class.java)
        shadowOf(connectivity).setActiveNetworkInfo(ShadowNetworkInfo.newInstance(
            NetworkInfo.DetailedState.CONNECTED, ConnectivityManager.TYPE_WIFI, 0, true, true))
        online(true)
        LanFreigabe.initialisieren(context)
        storage = load()
        own = identity("notes-fixture")
        work = Baumwerk.fuerTest(storage, context)
    }

    @After fun closeHosts() {
        val failures = hosts.asReversed().mapNotNull { runCatching { it.close() }.exceptionOrNull() }
        if (failures.isNotEmpty()) {
            failures.drop(1).forEach(failures.first()::addSuppressed)
            throw failures.first()
        }
    }

    private fun load() = Ablage.fuerTest(context) { key }
    private fun online(value: Boolean) {
        val capabilities = NetworkCapabilities()
        shadowOf(capabilities).addCapability(NetworkCapabilities.NET_CAPABILITY_INTERNET)
        if (value) shadowOf(capabilities).addCapability(NetworkCapabilities.NET_CAPABILITY_VALIDATED)
        shadowOf(connectivity).setNetworkCapabilities(requireNotNull(connectivity.activeNetwork), capabilities)
        assertEquals(value, FernAbgleich.internet(context))
    }
    private fun host(id: String) = FernMehrpartnerHost(identity(id), own).also(hosts::add)
    private fun install(vararg peers: Partner) {
        storage.setzeBaum(Baumzustand(kennung = own.kennung, name = own.name, geheim = own.geheim,
            oeffentlich = own.oeffentlich, syncEpoch = "owned-fixture-epoch", partner = peers.toList()))
    }
    private fun task(id: String, vararg peers: FernMehrpartnerHost): Aufgabe =
        Aufgabe(id, "PRIVATE-FIXTURE-$id", standPartner = peers.map { it.identity.kennung })
            .also(storage::setzeAufgabe)
    private fun note(id: String, vararg peers: FernMehrpartnerHost): Notiz =
        Notiz(id, "PRIVATE-FIXTURE-$id", baumFreigabe = Freigabe("share-$id",
            partner = peers.map { it.identity.kennung }, anhangPartner = peers.map { it.identity.kennung }))
            .also(storage::setzeNotiz)
    private fun probe(vararg expected: FernMehrpartnerHost): List<FernAbgleichVerbindung> =
        work.fernAbgleichVerbindungen().also { proofs ->
            assertEquals(expected.map { it.identity.kennung }.toSet(), proofs.map { it.partner.kennung }.toSet())
            assertEquals(expected.size, proofs.size)
            hosts.forEach { it.verifyHealthy() }
        }
    private fun paths(host: FernMehrpartnerHost) = host.requests.map { it.path }
    private fun titles(host: FernMehrpartnerHost) = host.received.map { text(it.body, "titel") }

    @Test(timeout = 45_000) fun timedOutEarlyPeersDoNotStarveTheLaterAuthenticatedPeer() {
        val offline = host("offline")
        val slow = (1..6).map { host("slow-$it").apply { blockResponses = true } }
        val reachable = host("reachable")
        install(offline.partner, *slow.map { it.partner }.toTypedArray(), reachable.partner)
        offline.close() // A real refused connection before the slow HTTP endpoints.
        val before = storage.baum.value
        // Stop further probing after the target answers; do not spend another
        // round's budget on the deliberately stalled endpoints behind it.
        reachable.afterHandshake = { online(false) }
        assertTrue(work.fernAbgleichVerbindungen().isEmpty())
        assertTrue(reachable.requests.isEmpty())
        var found = emptyList<FernAbgleichVerbindung>()
        // A heavily descheduled host may exhaust its budget before six attempts.
        // Assert progress by identity, not a brittle millisecond threshold.
        repeat(7) { if (found.isEmpty()) found = work.fernAbgleichVerbindungen() }
        assertEquals(listOf(reachable.identity.kennung), found.map { it.partner.kennung })
        slow.forEach { assertEquals(listOf("/magnolie/v2/sitzung"), paths(it)) }
        assertEquals(listOf("/magnolie/v2/sitzung"), paths(reachable))
        assertTrue(hosts.all { it.received.isEmpty() })
        assertEquals(before, storage.baum.value)
    }

    @Test fun multipleRealProbesAreContentFreeAndKeepPairingsAndQueuesUnchanged() {
        val a = host("a"); val b = host("b")
        install(a.partner, b.partner)
        note("note-a", a); task("task-b", b)
        val before = storage.baum.value
        val start = System.nanoTime()
        val proofs = probe(a, b)
        val end = System.nanoTime()
        assertNotEquals(a.identity.oeffentlich, b.identity.oeffentlich)
        proofs.forEach {
            assertTrue(it.gueltigBis >= start + 30_000_000_000L)
            assertTrue(it.gueltigBis <= end + 30_000_000_000L)
        }
        hosts.forEach {
            assertEquals(listOf("/magnolie/v2/sitzung"), paths(it))
            assertTrue(it.received.isEmpty())
            assertFalse(it.requests.single().body.toString().contains("PRIVATE-FIXTURE"))
        }
        assertEquals(before, storage.baum.value)
        assertEquals(before, load().baum.value)
    }

    @Test fun successiveNoteAndTaskSelectionsReachOnlyTheirGrantedRecipients() {
        val a = host("a"); val b = host("b")
        install(a.partner, b.partner)
        val selectedNote = note("note-a", a)
        val selectedTask = task("task-b", b)
        storage.setzeNotiz(Notiz("private-note", "NEVER-SEND-PRIVATE-NOTE"))
        storage.setzeAufgabe(Aufgabe("private-task", "NEVER-SEND-PRIVATE-TASK"))
        // Storage assigns the native task UID/order before any sync takes place.
        val taskBefore = requireNotNull(storage.aufgabe(selectedTask.id))
        val proofs = probe(a, b)
        assertEquals(1, work.fernEinzelAbgleichen("note", selectedNote.id, proofs))
        assertEquals(1, work.fernEinzelAbgleichen("task", selectedTask.id, proofs))
        assertEquals(listOf(selectedNote.titel), titles(a))
        assertEquals(listOf(selectedTask.titel), titles(b))
        assertEquals("notiz_sync", text(a.received.single().body, "art"))
        assertEquals("aufgabe", text(b.received.single().body, "art"))
        assertEquals(0, work.fernEinzelAbgleichen("note", "private-note", proofs))
        assertEquals(0, work.fernEinzelAbgleichen("task", "private-task", proofs))
        assertEquals(selectedNote.baumFreigabe, storage.notiz(selectedNote.id)!!.baumFreigabe)
        assertEquals(taskBefore, storage.aufgabe(selectedTask.id))
        assertEquals(listOf(a.partner, b.partner), load().baum.value.partner.map { it.copy(zuletzt = 0) })
        assertTrue(storage.baum.value.postfach.isEmpty())
        hosts.forEach { endpoint ->
            assertEquals(own.kennung, endpoint.received.single().sender)
            assertFalse(endpoint.received.single().body.toString().contains("NEVER-SEND-PRIVATE"))
            assertFalse(endpoint.requests.any { it.body.toString().contains("PRIVATE-FIXTURE") })
        }
        assertFalse(a.received.single().body.toString().contains(selectedTask.titel))
        assertFalse(b.received.single().body.toString().contains(selectedNote.titel))
    }

    @Test fun sharedEntrySendsOncePerAuthorizedPartnerEvenWithDuplicateEvidence() {
        val a = host("a"); val b = host("b")
        install(a.partner, b.partner)
        val selected = note("both", a, b)
        val proofs = probe(a, b)
        assertEquals(2, work.fernEinzelAbgleichen("note", selected.id, proofs + proofs.reversed()))
        assertEquals(listOf(selected.titel), titles(a))
        assertEquals(listOf(selected.titel), titles(b))
        val sessionIds = hosts.flatMap { endpoint -> endpoint.requests.filter { it.path.endsWith("/sitzung") }
            .map { text(it.body, "sid") } }
        assertEquals(4, sessionIds.size)
        assertEquals(4, sessionIds.toSet().size) // No reuse between probe, send, or partner.
        assertTrue(storage.baum.value.postfach.isEmpty())
    }

    @Test fun missingAttachmentGrantAndLaterRevocationDoNotAuthorizeAnotherPartner() {
        val a = host("a"); val b = host("b")
        install(a.partner, b.partner)
        val selected = note("restricted", a, b).let {
            it.copy(baumFreigabe = it.baumFreigabe!!.copy(anhangPartner = listOf("b")))
        }.also(storage::setzeNotiz)
        val proofs = probe(a, b)
        assertEquals(1, work.fernEinzelAbgleichen("note", selected.id, proofs))
        assertTrue(a.received.isEmpty())
        assertEquals(listOf(selected.titel), titles(b))
        val revoked = storage.notiz(selected.id)!!.let {
            it.copy(baumFreigabe = it.baumFreigabe!!.copy(partner = listOf("a")))
        }
        storage.setzeNotiz(revoked)
        val requests = hosts.map { it.requests }
        assertEquals(0, work.fernEinzelAbgleichen("note", selected.id, proofs))
        assertEquals(requests, hosts.map { it.requests })
        assertEquals(revoked, storage.notiz(selected.id))
        assertTrue(storage.baum.value.postfach.isEmpty())
    }

    @Test fun oldEvidenceCannotBeReboundToAChangedPartnerWhileItsSiblingStillWorks() {
        val a = host("a"); val b = host("b")
        install(a.partner, b.partner)
        val selected = task("both", a, b)
        val proofs = probe(a, b)
        val original = storage.baum.value
        val variants = listOf(a.partner.copy(vertraut = false), a.partner.copy(bestaetigt = false),
            a.partner.copy(oeffentlich = b.identity.oeffentlich), a.partner.copy(fernPort = b.port),
            a.partner.copy(fernAdresse = "127.0.0.2"), a.partner.copy(protokoll = "baum-1"))
        variants.forEachIndexed { index, changed ->
            storage.setzeBaum(original.copy(partner = listOf(changed, b.partner)))
            assertEquals("variant $index", 1, work.fernEinzelAbgleichen("task", selected.id, proofs))
            assertEquals(index + 1, b.received.size)
            assertTrue(a.received.isEmpty())
            assertEquals(listOf("/magnolie/v2/sitzung"), paths(a))
            assertTrue(storage.baum.value.postfach.isEmpty())
        }
        assertTrue(b.received.all { text(it.body, "titel") == selected.titel })
    }

    @Test fun expiredEvidenceSkipsOnlyItsPartnerAndARealRefreshRestoresEligibility() {
        val a = host("a"); val b = host("b")
        install(a.partner, b.partner)
        val selected = task("both", a, b)
        val proofs = probe(a, b)
        val old = proofs.first { it.partner.kennung == "a" }.copy(gueltigBis = System.nanoTime() - 1)
        assertFalse(old.passt(storage.baum.value, old.gueltigBis))
        assertEquals(1, work.fernEinzelAbgleichen("task", selected.id,
            listOf(old, proofs.first { it.partner.kennung == "b" })))
        assertTrue(a.received.isEmpty())
        assertEquals(listOf(selected.titel), titles(b))
        assertEquals(2, work.fernEinzelAbgleichen("task", selected.id, probe(a, b)))
        assertEquals(listOf(selected.titel), titles(a))
        assertEquals(listOf(selected.titel, selected.titel), titles(b))
    }

    @Test fun revocationDuringAHandshakeHoldsItsQueueButStillDeliversToB() {
        val a = host("a"); val b = host("b")
        install(a.partner, b.partner)
        val selected = task("both", a, b)
        val proofs = probe(a, b)
        a.afterHandshake = { storage.setzeAufgabe(selected.copy(standPartner = listOf("b"))) }
        assertEquals(2, work.fernEinzelAbgleichen("task", selected.id, proofs))
        assertTrue(a.received.isEmpty())
        assertEquals(listOf("/magnolie/v2/sitzung", "/magnolie/v2/sitzung"), paths(a))
        assertEquals(listOf(selected.titel), titles(b))
        val held = storage.baum.value.postfach.single()
        assertEquals("a", held.an)
        assertEquals(0, held.versuche)
        assertEquals(a.port, held.fern!!.port)
        val before = hosts.map { it.requests }
        assertEquals(0, work.postfachAbarbeiten())
        assertEquals(before, hosts.map { it.requests })
        assertEquals(listOf(held), load().baum.value.postfach)
    }

    @Test fun restoreEpochChangedDuringHandshakeStopsBothOldPartnerPayloads() {
        val a = host("a"); val b = host("b")
        install(a.partner, b.partner)
        val selected = task("both", a, b)
        val proofs = probe(a, b)
        assertEquals(2, work.fernEinzelAbgleichen("task", selected.id, proofs, false))
        val held = storage.baum.value.postfach
        a.afterHandshake = { storage.aendereBaum { it.copy(syncEpoch = "restored-epoch") } }
        assertEquals(0, work.postfachAbarbeiten())
        assertTrue(hosts.all { it.received.isEmpty() })
        assertEquals(listOf("/magnolie/v2/sitzung"), paths(b))
        assertEquals(held, storage.baum.value.postfach)
        assertEquals(0, work.fernEinzelAbgleichen("task", selected.id, proofs))
    }

    @Test fun selectedSendPreservesBothExistingQueuesAcrossStorageReload() {
        val a = host("a"); val b = host("b")
        install(a.partner, b.partner)
        val oldA = task("old-a", a); val oldB = task("old-b", b)
        val selected = task("new-b", b)
        val proofs = probe(a, b)
        assertEquals(1, work.fernEinzelAbgleichen("task", oldA.id, proofs, false))
        assertEquals(1, work.fernEinzelAbgleichen("task", oldB.id, proofs, false))
        storage.aendereBaum { state -> state.copy(postfach = state.postfach.map {
            if (it.an == "b") it.copy(versuche = 3, naechsterVersuch = System.currentTimeMillis() + 120_000) else it
        }) }
        val oldQueue = storage.baum.value.postfach
        storage = load()
        work = Baumwerk.fuerTest(storage, context)
        assertEquals(oldQueue, storage.baum.value.postfach)
        assertEquals(1, work.fernEinzelAbgleichen("task", selected.id, proofs))
        assertTrue(a.received.isEmpty())
        assertEquals(listOf(selected.titel), titles(b))
        assertEquals(oldQueue, storage.baum.value.postfach)
        assertEquals(oldQueue, load().baum.value.postfach)
        assertEquals(1, work.postfachAbarbeiten(1))
        assertEquals(listOf(oldA.titel), titles(a))
        assertEquals(listOf(oldQueue.single { it.an == "b" }), load().baum.value.postfach)
    }

    @Test fun offlineAndRefusedPeerKeepRetryBudgetsSeparateWithoutLanFallback() {
        val a = host("a"); val b = host("b")
        // A second reachable route with A's real identity is a fallback tripwire.
        val lan = FernMehrpartnerHost(a.identity, own).also(hosts::add)
        install(a.partner.copy(adresse = "127.0.0.1", port = lan.port), b.partner)
        val selected = task("both", a, b)
        val proofs = probe(a, b)
        assertEquals(2, work.fernEinzelAbgleichen("task", selected.id, proofs, false))
        val before = storage.baum.value.postfach
        online(false)
        assertEquals(0, work.postfachAbarbeiten())
        assertEquals(before, storage.baum.value.postfach)
        a.close()
        online(true)
        assertEquals(1, work.postfachAbarbeiten())
        val waiting = storage.baum.value.postfach.single()
        val initial = before.single { it.an == "a" }
        assertEquals(initial.transportId, waiting.transportId)
        assertEquals(initial.fern, waiting.fern)
        assertEquals(1, waiting.versuche)
        assertTrue(waiting.naechsterVersuch > initial.angelegt)
        assertEquals(listOf(selected.titel), titles(b))
        assertTrue(lan.requests.isEmpty())
        assertEquals(0, work.postfachAbarbeiten())
        assertEquals(waiting, storage.baum.value.postfach.single())
        assertEquals(1, b.received.size)
    }

    @Test fun receiptFromAnotherPartnerCannotRemovePendingDataAndRetryIsIdempotent() {
        val a = host("a"); val b = host("b")
        install(a.partner, b.partner)
        val selected = task("both", a, b)
        val proofs = probe(a, b)
        val receiptFromA = AtomicReference<JsonObject?>()
        a.responseTransform = { path, response ->
            if (path.endsWith("/nachricht")) receiptFromA.set(response)
            response
        }
        b.responseTransform = { path, response ->
            // Keep B's exact sid/mid. Only the authenticator comes from A,
            // so an ID-only receipt check cannot accidentally pass this test.
            if (path.endsWith("/nachricht")) JsonObject(response +
                ("mac" to requireNotNull(receiptFromA.get()).getValue("mac"))) else response
        }
        assertEquals(2, work.fernEinzelAbgleichen("task", selected.id, proofs))
        assertNotNull(receiptFromA.get())
        assertEquals(listOf(selected.titel), titles(a))
        assertEquals(listOf(selected.titel), titles(b))
        val pending = storage.baum.value.postfach.single()
        assertEquals("b", pending.an)
        assertEquals(b.received.single().transportId, pending.transportId)
        assertEquals(b.identity.oeffentlich, pending.fern!!.partnerSchluessel)
        b.responseTransform = null
        storage.aendereBaum { it.copy(postfach = it.postfach.map { row -> row.copy(naechsterVersuch = 0) }) }
        assertEquals(1, work.postfachAbarbeiten())
        assertEquals(1, a.received.size)
        assertEquals(1, b.received.size) // Same mid accepted once, new valid receipt on retry.
        assertEquals(2, paths(b).count { it.endsWith("/nachricht") })
        assertTrue(load().baum.value.postfach.isEmpty())
    }

    @Test fun reachableWrongKeyPeerIsUnavailableWithoutHidingItsValidSibling() {
        val a = host("a"); val b = host("b")
        install(a.partner.copy(oeffentlich = identity("wrong-key").oeffentlich), b.partner)
        val selected = task("both", a, b)
        val proofs = probe(b)
        assertEquals(listOf("/magnolie/v2/sitzung"), paths(a))
        assertEquals(1, work.fernEinzelAbgleichen("task", selected.id, proofs))
        assertTrue(a.received.isEmpty())
        assertEquals(listOf(selected.titel), titles(b))
        assertTrue(storage.baum.value.postfach.isEmpty())
    }
}
