package io.gitlab.maik3531.magnolietabletbeta

import java.net.URI
import java.util.concurrent.CancellationException
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import okhttp3.OkHttpClient
import okhttp3.mockwebserver.MockResponse
import okhttp3.mockwebserver.MockWebServer
import okhttp3.mockwebserver.SocketPolicy
import okhttp3.tls.HandshakeCertificates
import okhttp3.tls.HeldCertificate
import org.junit.Assert.*
import org.junit.Test

private class DavScriptTransport(vararg responses: BoundedHttpResponse) : BoundedHttpTransport {
    val requests = mutableListOf<BoundedHttpRequest>()
    private val responses = responses.toMutableList()
    override fun send(request: BoundedHttpRequest, cancellation: DavCancellation): BoundedHttpResponse {
        cancellation.check()
        requests.add(request)
        if (responses.isEmpty()) throw DavException("unexpected_request")
        return responses.removeAt(0)
    }
}

class DAVTest {
    private val base = "https://cloud.example/nextcloud"
    private val collection = URI("https://cloud.example/calendars/person/personal/")
    private val item = collection.resolve("item.ics")
    private fun client(transport: BoundedHttpTransport, accountType: DavAccountType = DavAccountType.NEXTCLOUD) =
        DavClient(base, "person", "fixture-only", accountType, transport)
    private fun xml(content: String) = BoundedHttpResponse(207, body = ("<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\" xmlns:a=\"urn:ietf:params:xml:ns:carddav\">$content</d:multistatus>").toByteArray())
    private fun row(href: String, props: String, status: String = "200 OK") =
        "<d:response><d:href>$href</d:href><d:propstat><d:prop>$props</d:prop><d:status>HTTP/1.1 $status</d:status></d:propstat></d:response>"
    private fun expect(code: String, status: Int? = null, action: () -> Unit) {
        try { action(); fail("Expected $code") }
        catch (error: DavException) { assertEquals(code, error.code); if (status != null) assertEquals(status, error.status) }
    }

    @Test fun invalidConfigurationAndOriginNeverReachTransport() {
        val transport = DavScriptTransport()
        for (server in listOf("http://cloud.example", "https://user:secret@cloud.example", "https://cloud.example/?", "https://cloud.example/#", "https://cloud.example:0", "https://cloud.example:70000", "https://cloud.example\\evil")) {
            expect("invalid_configuration") { DavClient(server, "person", "fixture", transport = transport) }
        }
        for (user in listOf("", "person:other", "person\nother", "x".repeat(257))) {
            expect("invalid_configuration") { DavClient(base, user, "fixture", transport = transport) }
        }
        val client = client(transport)
        for (href in listOf("https://evil.example/item", "http://cloud.example/item", "//evil.example/item", "https://cloud.example:8443/item", "https://person@cloud.example/item", "/item?", "/item#", "/item\\evil", "/item\n")) {
            expect("dav_origin_rejected") { client.sameOrigin(href) }
        }
        assertEquals(item, client.sameOrigin("../personal/item.ics", collection))
        assertTrue(transport.requests.isEmpty())
    }

    @Test fun discoveryUsesPrincipalHomeCollectionsAndCanonicalSourceIdentity() {
        val transport = DavScriptTransport(
            xml(row("/.well-known/caldav", "<d:current-user-principal><d:href>/principals/person/</d:href></d:current-user-principal>")),
            xml(row("/principals/person/", "<c:calendar-home-set><d:href>/calendars/person/</d:href></c:calendar-home-set>")),
            xml(row("/calendars/person/", "<d:resourcetype><d:collection/></d:resourcetype>") +
                row(collection.toString(), "<d:displayname>Persönlich &amp; Familie</d:displayname><d:resourcetype><d:collection/><c:calendar/></d:resourcetype><d:sync-token>token-1</d:sync-token><c:supported-calendar-component-set><c:comp name=\"VEVENT\"/><c:comp name=\"VTODO\"/></c:supported-calendar-component-set>") +
                row("/calendars/person/events/", "<d:displayname>Ereignisse</d:displayname><d:resourcetype><c:calendar/></d:resourcetype><c:supported-calendar-component-set><c:comp name=\"VEVENT\"/></c:supported-calendar-component-set>"))
        )
        val collections = client(transport).collections(DavKind.CALENDAR)
        assertEquals(listOf("Ereignisse", "Persönlich & Familie"), collections.map { it.name })
        assertEquals(listOf(false, true), collections.map { it.supportsVtodo })
        assertEquals(collection, collections[1].href)
        assertEquals("token-1", collections[1].syncToken)
        assertEquals("nextcloud-calendar:6541706891c0a0615cbaad7ae060941cecf7aec6e453a3ed28f8785050229ae4", collections[1].uid)
        assertEquals(listOf("PROPFIND", "PROPFIND", "PROPFIND"), transport.requests.map { it.method })
        assertEquals(listOf("0", "0", "1"), transport.requests.map { it.headers["Depth"] })
        assertEquals("https://cloud.example/.well-known/caldav", transport.requests[0].uri.toString())
        assertEquals("https://cloud.example/principals/person/", transport.requests[1].uri.toString())
        assertTrue(transport.requests.all { it.headers["Authorization"] == "Basic cGVyc29uOmZpeHR1cmUtb25seQ==" })
    }

    @Test fun genericCardDavAndNextcloudFallback() {
        val home = "https://cloud.example/addressbooks/person/"
        val href = URI(home + "contacts/")
        val transport = DavScriptTransport(BoundedHttpResponse(404),
            xml(row("/nextcloud/", "<a:addressbook-home-set><d:href>$home</d:href></a:addressbook-home-set>")),
            xml(row(href.toString(), "<d:resourcetype><a:addressbook/></d:resourcetype><d:displayname>Kontakte</d:displayname>")))
        val collections = client(transport, DavAccountType.GENERIC_DAV).collections(DavKind.ADDRESSBOOK)
        assertEquals(1, collections.size)
        assertFalse(collections[0].supportsVtodo)
        assertTrue(collections[0].uid.startsWith("generic-dav-addressbook:"))
        assertNotEquals(collections[0].uid, DavClient.sourceId(DavKind.ADDRESSBOOK, href))
        assertEquals(base + "/", transport.requests[1].uri.toString())
        val fallback = DavScriptTransport(BoundedHttpResponse(404), BoundedHttpResponse(405))
        val userClient = DavClient(base, "a/b ä", "fixture", transport = fallback)
        assertTrue(userClient.home(DavKind.CALENDAR).toString().endsWith("/remote.php/dav/calendars/a%2Fb%20%C3%A4/"))
        assertTrue(fallback.requests[1].uri.toString().endsWith("/principals/users/a%2Fb%20%C3%A4/"))
    }

    @Test fun crossOriginRedirectNeverSendsAuthorizationToTarget() {
        val transport = DavScriptTransport(BoundedHttpResponse(307, mapOf("Location" to "https://evil.example/dav/")))
        expect("dav_origin_rejected") { client(transport).report(collection, DavKind.CALENDAR) }
        assertEquals(1, transport.requests.size)
        assertEquals("cloud.example", transport.requests[0].uri.host)
    }

    @Test fun rejectedDiscoveryReferenceFallsBackOnlyToConfiguredOrigin() {
        val transport = DavScriptTransport(
            xml(row("/.well-known/caldav", "<d:current-user-principal><d:href>https://evil.example/principal/</d:href></d:current-user-principal>")),
            xml(row("/principal/", "<c:calendar-home-set><d:href>/calendars/person/</d:href></c:calendar-home-set>")))
        assertEquals(URI("https://cloud.example/calendars/person/"), client(transport).home(DavKind.CALENDAR))
        assertTrue(transport.requests.all { it.uri.host == "cloud.example" })
        val malformed = DavScriptTransport(BoundedHttpResponse(207, body = "<not-xml".toByteArray()))
        expect("malformed_xml") { client(malformed).home(DavKind.CALENDAR) }
        assertEquals(1, malformed.requests.size)
    }

    @Test fun sameOriginRedirectRetainsMethodBodyAndBudget() {
        val transport = DavScriptTransport(BoundedHttpResponse(301, mapOf("Location" to collection.path)), xml(""))
        assertTrue(client(transport).report(collection, DavKind.CALENDAR).isEmpty())
        assertEquals(2, transport.requests.size)
        assertArrayEquals(transport.requests[0].body, transport.requests[1].body)
        assertEquals("REPORT", transport.requests[1].method)
        assertTrue(transport.requests[1].timeoutMillis <= transport.requests[0].timeoutMillis)
        val loop = DavScriptTransport(BoundedHttpResponse(302, mapOf("location" to "/again")), BoundedHttpResponse(302, mapOf("location" to "/again")))
        expect("http_302", 302) { client(loop).report(collection, DavKind.CALENDAR) }
        assertEquals(2, loop.requests.size)
    }

    @Test fun reportsPreserveRawRecurrenceExceptionsTasksAndVcards() {
        val ics = "BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:stable-uid\nRRULE:FREQ=WEEKLY;COUNT=8\nEXDATE:20261115T090000Z\nX-MAGNOLIE-UNKNOWN:retain\nEND:VEVENT\nBEGIN:VEVENT\nUID:stable-uid\nRECURRENCE-ID:20261122T090000Z\nDTSTART:20261122T100000Z\nEND:VEVENT\nBEGIN:VTODO\nUID:task-1\nSTATUS:NEEDS-ACTION\nEND:VTODO\nEND:VCALENDAR\n"
        val transport = DavScriptTransport(xml(row(item.toString(), "<d:getetag>&quot;v1&quot;</d:getetag><c:calendar-data><![CDATA[$ics]]></c:calendar-data>")))
        assertEquals(listOf(DavResource(item, "\"v1\"", ics)), client(transport).report(collection, DavKind.CALENDAR))
        assertTrue(String(transport.requests[0].body).contains("comp-filter name=\"VCALENDAR\""))
        assertEquals(DavClient.ITEM_LIMIT, transport.requests[0].maxResponseBytes)
        val href = URI("https://cloud.example/contacts/person/card.vcf")
        val card = "BEGIN:VCARD\nVERSION:4.0\nUID:contact-1\nFN:Änne & Team\nBDAY:20000102\nEND:VCARD"
        val cards = DavScriptTransport(xml(row(href.toString(), "<d:getetag>W/&quot;revision&quot;</d:getetag><a:address-data><![CDATA[$card]]></a:address-data>")))
        assertEquals(listOf(DavResource(href, "W/\"revision\"", card)), client(cards).report(URI("https://cloud.example/contacts/person/"), DavKind.ADDRESSBOOK))
    }

    @Test fun partialMissingAndOutOfCollectionReportsFailClosed() {
        for (response in listOf(xml(row(item.toString(), "<c:calendar-data>BEGIN:VCALENDAR</c:calendar-data>", "404 Not Found")),
            xml("<d:response><d:href>$item</d:href></d:response>"),
            BoundedHttpResponse(207, body = "<d:other xmlns:d=\"DAV:\"/>".toByteArray()))) {
            expect("partial_multistatus") { client(DavScriptTransport(response)).report(collection, DavKind.CALENDAR) }
        }
        expect("incomplete_report") { client(DavScriptTransport(xml(row(item.toString(), "<d:getetag>v1</d:getetag>")))).report(collection, DavKind.CALENDAR) }
        for (href in listOf("/calendars/person/other/item.ics", "/calendars/person/personal/../other/item.ics", "/calendars/person/personal/%2e%2e/other/item.ics", "/calendars/person/personalish/item.ics")) {
            expect("report_outside_collection") { client(DavScriptTransport(xml(row(href, "<c:calendar-data>BEGIN:VCALENDAR</c:calendar-data>")))).report(collection, DavKind.CALENDAR) }
        }
        val duplicate = row(item.toString(), "<c:calendar-data>BEGIN:VCALENDAR</c:calendar-data>")
        expect("report_outside_collection") { client(DavScriptTransport(xml(duplicate + duplicate))).report(collection, DavKind.CALENDAR) }
        expect("response_too_large") { client(DavScriptTransport(xml(duplicate.repeat(DavClient.LIST_LIMIT + 1)))).report(collection, DavKind.CALENDAR) }
    }

    @Test fun xmlEntitiesDoctypesMalformedEncodingsAndExcessiveDepthFailClosed() {
        val fixtures = listOf(
            "<!DOCTYPE x [<!ENTITY x SYSTEM 'file:///etc/passwd'>]><d:multistatus xmlns:d='DAV:'>&x;</d:multistatus>",
            "<!DOCTYPE x [<!ENTITY x 'amplify'>]><d:multistatus xmlns:d='DAV:'>&x;</d:multistatus>",
            "<d:multistatus xmlns:d='DAV:'><d:response></d:multistatus>",
            "<d:multistatus xmlns:d='DAV:'>" + "<d:x>".repeat(65) + "</d:x>".repeat(65) + "</d:multistatus>",
            "\u0000<d:multistatus xmlns:d='DAV:'/>")
        for (fixture in fixtures) expect("malformed_xml") { client(DavScriptTransport(BoundedHttpResponse(207, body = fixture.toByteArray()))).report(collection, DavKind.CALENDAR) }
        expect("malformed_xml") { client(DavScriptTransport(BoundedHttpResponse(207, body = byteArrayOf(0xff.toByte(), 0xfe.toByte())))).report(collection, DavKind.CALENDAR) }
    }

    @Test fun putCreateDeleteUseConditionalHeadersAndPreserveBody() {
        val transport = DavScriptTransport(BoundedHttpResponse(201, mapOf("ETag" to "\"created\"")), BoundedHttpResponse(204, mapOf("etag" to "\"changed\"")), BoundedHttpResponse(204), BoundedHttpResponse(404))
        val client = client(transport)
        val ics = "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:stable\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        val created = client.put(item, ics, create = true)
        val changed = client.put(item, ics, etag = created)
        assertTrue(client.delete(item, changed)); assertFalse(client.delete(item, changed))
        assertEquals("\"created\"", created); assertEquals("\"changed\"", changed)
        assertEquals(listOf("PUT", "PUT", "DELETE", "DELETE"), transport.requests.map { it.method })
        assertEquals("*", transport.requests[0].headers["If-None-Match"])
        assertNull(transport.requests[0].headers["If-Match"])
        assertEquals(created, transport.requests[1].headers["If-Match"])
        assertEquals(changed, transport.requests[2].headers["If-Match"])
        assertArrayEquals(ics.toByteArray(), transport.requests[0].body)
    }

    @Test fun missingEtagsWildcardAndLocalAttachmentsFailBeforeNetwork() {
        val transport = DavScriptTransport()
        val client = client(transport)
        expect("missing_etag") { client.put(item, "BEGIN:VCALENDAR") }
        for (etag in listOf(" ", "*", "v1\r\nInjected: header")) expect("missing_etag") { client.delete(item, etag) }
        for (attachment in listOf("ATTACH:file:///private/file", "ATTACH;FMTTYPE=\"image:png\":/private/file", "ATTACH;VALUE=URI:fi\r\n le:///private/file", "ATTACH:C:\\private\\file", "ATTACH:~/private/file")) {
            expect("local_attachment") { client.put(item, "BEGIN:VCALENDAR\r\n$attachment\r\nEND:VCALENDAR", create = true) }
        }
        assertTrue(transport.requests.isEmpty())
    }

    @Test fun wildcardEtagWhitespaceCannotWeakenPutOrDeletePreconditions() {
        val transport = DavScriptTransport()
        val client = client(transport)
        for (etag in listOf("*", " * ", "* ", " *", "  *  ", "\t*\t", " \t* \t", "\"v1\", \"v2\"", "\"v1\",\"v2\"", "W/\"v1\", \"v2\"", "\"v1\",", " ,\"v1\"", "v1,v2", "\"a,b\", \"v2\"")) {
            expect("missing_etag") { client.put(item, "BEGIN:VCALENDAR", etag = etag) }
            expect("missing_etag") { client.delete(item, etag) }
        }
        assertTrue(transport.requests.isEmpty())
    }

    @Test fun nonWildcardEtagsKeepOriginalBytesForPutAndDelete() {
        val etags = listOf("\"fixture-v1\"", " \"fixture-v1\" ", "W/\"fixture-v1\"", "\"a,b\"", "W/\"a,b\"", " \"a,b\" ")
        val transport = DavScriptTransport(*Array(etags.size * 2) { BoundedHttpResponse(204) })
        val client = client(transport)
        for (etag in etags) {
            client.put(item, "BEGIN:VCALENDAR", etag = etag)
            client.delete(item, etag)
        }
        assertEquals(etags.flatMap { listOf(it, it) }, transport.requests.map { it.headers["If-Match"] })
    }

    @Test fun authenticationPermissionAndConflictsNeverReturnSuccess() {
        for ((status, code) in listOf(401 to "unauthorized", 403 to "forbidden", 409 to "conflict", 412 to "conflict", 500 to "http_500")) {
            val transport = DavScriptTransport(BoundedHttpResponse(status))
            expect(code, status) { client(transport).put(item, "BEGIN:VCALENDAR", etag = "\"old\"") }
            assertEquals(1, transport.requests.size)
        }
        expect("conflict", 412) { client(DavScriptTransport(BoundedHttpResponse(412))).delete(item, "\"old\"") }
        expect("response_too_large") { client(DavScriptTransport(BoundedHttpResponse(201, body = ByteArray(DavClient.XML_LIMIT + 1)))).put(item, "BEGIN:VCALENDAR", create = true) }
    }

    @Test fun cancellationBeforeRequestNeverReachesTransport() {
        val transport = DavScriptTransport()
        val cancellation = DavCancellation().apply { cancel() }
        try { client(transport).report(collection, DavKind.CALENDAR, cancellation); fail("Expected cancellation") }
        catch (_: CancellationException) { }
        assertTrue(transport.requests.isEmpty())
    }

    internal class TlsFixture : AutoCloseable {
        val certificate = HeldCertificate.Builder().commonName("localhost").addSubjectAlternativeName("localhost").build()
        val serverCertificates = HandshakeCertificates.Builder().heldCertificate(certificate).build()
        val clientCertificates = HandshakeCertificates.Builder().addTrustedCertificate(certificate.certificate).build()
        val server = MockWebServer().apply { useHttps(serverCertificates.sslSocketFactory(), false); start() }
        fun transport(): OkHttpBoundedTransport {
            val client = OkHttpClient.Builder().sslSocketFactory(clientCertificates.sslSocketFactory(), clientCertificates.trustManager)
                .build()
            return OkHttpBoundedTransport(client)
        }
        fun uri(path: String = "/dav/") = server.url(path).toUri()
        override fun close() { server.close() }
    }

    @Test fun genericUploadUsesAConditionalNewStageThenReadsBackTheExactBytes() = TlsFixture().use { tls ->
        val transport = tls.transport()
        val client = DavClient(tls.uri("/account").toASCIIString(), "person", "fixture", DavAccountType.GENERIC_DAV, transport)
        val id = java.util.UUID.fromString("6d73065c-3df4-4a5d-82e8-d46d95239189")
        val stage = client.genericUploadStage(listOf("Photos"), id, transport) {}
        val bytes = ByteArray(170_381) { (it * 23).toByte() }
        val digest = java.security.MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it.toInt() and 255) }
        var sourceReads = 0
        val original = DavGenericUploadStage.Original.capture({}) { read ->
            sourceReads++
            bytes.inputStream().use(read)
        }
        assertEquals(1, sourceReads)
        assertEquals(bytes.size.toLong(), original.size)
        assertEquals(digest, original.sha256)
        val tag = "\"staged\""
        tls.server.enqueue(MockResponse().setResponseCode(201))
        tls.server.enqueue(MockResponse().setHeader("Content-Length", bytes.size).setHeader("ETag", tag))
        tls.server.enqueue(MockResponse().setHeader("ETag", tag).setBody(okio.Buffer().write(bytes)))
        assertEquals(tag, stage.put(original, DavCancellation()))
        assertEquals(2, sourceReads)
        val put = tls.server.takeRequest(2, TimeUnit.SECONDS)!!
        val head = tls.server.takeRequest(2, TimeUnit.SECONDS)!!
        val get = tls.server.takeRequest(2, TimeUnit.SECONDS)!!
        assertEquals("/account/Photos/.magnolie-upload-$id.part", put.path)
        assertEquals(listOf("PUT", "HEAD", "GET"), listOf(put.method, head.method, get.method))
        assertEquals(listOf(put.path, put.path), listOf(head.path, get.path))
        assertEquals("*", put.getHeader("If-None-Match"))
        assertEquals(bytes.size.toString(), put.getHeader("Content-Length"))
        assertArrayEquals(bytes, put.body.readByteArray())
        assertEquals(tag, get.getHeader("If-Match"))
        assertNull(get.getHeader("Range"))
    }

    @Test fun genericUploadLostReplyUsesReadbackInsteadOfRepeatingThePut() = TlsFixture().use { tls ->
        val transport = tls.transport()
        val client = DavClient(tls.uri().toASCIIString(), "person", "fixture", DavAccountType.GENERIC_DAV, transport)
        val stage = client.genericUploadStage(emptyList(), java.util.UUID.randomUUID(), transport) {}
        val bytes = "original".toByteArray()
        val digest = java.security.MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it.toInt() and 255) }
        val original = DavGenericUploadStage.Original(bytes.size.toLong(), digest) { read -> bytes.inputStream().use(read) }
        val tag = "\"already-saved\""
        tls.server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST))
        assertThrows(java.io.IOException::class.java) { stage.put(original, DavCancellation()) }
        assertEquals(1, tls.server.requestCount)
        assertArrayEquals(bytes, tls.server.takeRequest(2, TimeUnit.SECONDS)!!.body.readByteArray())
        tls.server.enqueue(MockResponse().setHeader("Content-Length", bytes.size).setHeader("ETag", tag))
        tls.server.enqueue(MockResponse().setHeader("ETag", tag).setBody("original"))
        assertEquals(tag, stage.verify(original, DavCancellation()))
        tls.server.enqueue(MockResponse().setHeader("Content-Length", bytes.size).setHeader("ETag", tag))
        tls.server.enqueue(MockResponse().setHeader("ETag", tag).setBody("modified"))
        expect("dav_original_changed") { stage.verify(original, DavCancellation()) }
        assertEquals(5, tls.server.requestCount)
    }

    @Test fun genericUploadDoesNotQualifyExistingStageOrCompleteAChangedSource() = TlsFixture().use { tls ->
        val transport = tls.transport()
        val client = DavClient(tls.uri().toASCIIString(), "person", "fixture", DavAccountType.GENERIC_DAV, transport)
        val stage = client.genericUploadStage(emptyList(), java.util.UUID.randomUUID(), transport) {}
        val bytes = "original".toByteArray()
        val digest = java.security.MessageDigest.getInstance("SHA-256").digest(bytes).joinToString("") { "%02x".format(it.toInt() and 255) }
        val original = DavGenericUploadStage.Original(bytes.size.toLong(), digest) { read -> bytes.inputStream().use(read) }
        tls.server.enqueue(MockResponse().setResponseCode(412))
        expect("dav_original_stage_put_rejected", 412) { stage.put(original, DavCancellation()) }
        val rejected = tls.server.takeRequest(2, TimeUnit.SECONDS)!!
        assertEquals("PUT", rejected.method)
        assertEquals(1, tls.server.requestCount)

        val changed = DavGenericUploadStage.Original(bytes.size.toLong(), digest) { read -> "modified".byteInputStream().use(read) }
        expect("dav_original_changed") { stage.put(changed, DavCancellation()) }

        val unavailable = DavGenericUploadStage.Original(bytes.size.toLong(), digest) { read ->
            bytes.inputStream().use(read)
            throw DavException("dav_original_source_changed")
        }
        expect("dav_original_source_changed") { stage.put(unavailable, DavCancellation()) }
    }

    @Test fun genericMoveUsesExactNewDestinationAndVerifiesItAfterTheStageDisappears() = TlsFixture().use { tls ->
        val transport = tls.transport()
        val client = DavClient(tls.uri("/account").toASCIIString(), "person", "fixture", DavAccountType.GENERIC_DAV, transport)
        val id = java.util.UUID.randomUUID()
        val stage = client.genericUploadStage(listOf("Photos"), id, transport) {}
        val original = DavGenericUploadStage.Original.capture({}) { read -> "original".byteInputStream().use(read) }
        val stageTag = "\"staged\""
        val destinationTag = "\"published\""
        fun queueReadback(tag: String) {
            tls.server.enqueue(MockResponse().setHeader("Content-Length", original.size).setHeader("ETag", tag))
            tls.server.enqueue(MockResponse().setHeader("ETag", tag).setBody("original"))
        }
        tls.server.enqueue(MockResponse().setResponseCode(404))
        queueReadback(stageTag)
        tls.server.enqueue(MockResponse().setResponseCode(201))
        tls.server.enqueue(MockResponse().setResponseCode(404))
        queueReadback(destinationTag)
        assertEquals(destinationTag, stage.publishNew("original copy.jpg", original, stageTag, DavCancellation()) {
            assertEquals(3, tls.server.requestCount)
        })
        val requests = List(7) { tls.server.takeRequest(2, TimeUnit.SECONDS)!! }
        assertEquals(listOf("HEAD", "HEAD", "GET", "MOVE", "HEAD", "HEAD", "GET"), requests.map { it.method })
        val move = requests[3]
        assertEquals("/account/Photos/.magnolie-upload-$id.part", move.path)
        assertEquals(tls.uri("/account/Photos/original%20copy.jpg").toASCIIString(), move.getHeader("Destination"))
        assertEquals("F", move.getHeader("Overwrite"))
        assertEquals(stageTag, move.getHeader("If-Match"))
        assertEquals(destinationTag, requests.last().getHeader("If-Match"))
    }

    @Test fun genericMoveDeniesRacedTargetAndLostReplyCanOnlyBeReadBack() = TlsFixture().use { tls ->
        val transport = tls.transport()
        val client = DavClient(tls.uri().toASCIIString(), "person", "fixture", DavAccountType.GENERIC_DAV, transport)
        val stage = client.genericUploadStage(emptyList(), java.util.UUID.randomUUID(), transport) {}
        val original = DavGenericUploadStage.Original.capture({}) { read -> "original".byteInputStream().use(read) }
        val tag = "\"current\""
        fun queueMove(method: MockResponse) {
            tls.server.enqueue(MockResponse().setResponseCode(404))
            tls.server.enqueue(MockResponse().setHeader("Content-Length", original.size).setHeader("ETag", tag))
            tls.server.enqueue(MockResponse().setHeader("ETag", tag).setBody("original"))
            tls.server.enqueue(method)
        }
        queueMove(MockResponse().setResponseCode(412))
        expect("dav_original_move_rejected", 412) { stage.publishNew("image.jpg", original, tag, DavCancellation()) {} }
        assertEquals(4, tls.server.requestCount)

        queueMove(MockResponse().setResponseCode(503).setHeader("Retry-After", "0"))
        expect("dav_original_move_rejected", 503) { stage.publishNew("image.jpg", original, tag, DavCancellation()) {} }
        assertEquals(8, tls.server.requestCount)

        queueMove(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST))
        assertThrows(java.io.IOException::class.java) { stage.publishNew("image.jpg", original, tag, DavCancellation()) {} }
        assertEquals(12, tls.server.requestCount)
        tls.server.enqueue(MockResponse().setResponseCode(404))
        tls.server.enqueue(MockResponse().setHeader("Content-Length", original.size).setHeader("ETag", tag))
        tls.server.enqueue(MockResponse().setHeader("ETag", tag).setBody("original"))
        assertEquals(tag, stage.readMoved("image.jpg", original, DavCancellation()))
        val methods = List(15) { tls.server.takeRequest(2, TimeUnit.SECONDS)!!.method }
        assertEquals(listOf("HEAD", "HEAD", "GET"), methods.takeLast(3))
        assertEquals(3, methods.count { it == "MOVE" })
    }

    @Test fun replacementUsesTaggedSourceAndDestinationAfterVerifyingBothOriginals() = TlsFixture().use { tls ->
        val transport = tls.transport()
        val client = DavClient(tls.uri("/account").toASCIIString(), "person", "fixture", DavAccountType.GENERIC_DAV, transport)
        val id = java.util.UUID.randomUUID()
        val stage = client.genericUploadStage(listOf("Photos"), id, transport) {}
        val name = "image proof.jpg"
        val old = DavGenericUploadStage.Original.capture({}) { read -> "original".byteInputStream().use(read) }
        val updated = DavGenericUploadStage.Original.capture({}) { read -> "modified".byteInputStream().use(read) }
        val previousTag = "\"prior\""
        val stageTag = "\"stage\""
        val resultTag = "\"updated\""
        val scope = DavUploadJournal.Scope("1".repeat(32), DavOriginalsDirection.PHOTO_UPLOAD, name,
            "content://fixture.provider/tree/chosen/document/image")
        val previous = DavUploadJournal.AcknowledgedVersion(scope, java.util.UUID.randomUUID(), old.size, old.sha256, previousTag)
        fun offer(tag: String, content: String) {
            tls.server.enqueue(MockResponse().setHeader("Content-Length", content.length).setHeader("ETag", tag))
            tls.server.enqueue(MockResponse().setHeader("ETag", tag).setBody(content))
        }
        offer(stageTag, "modified")
        offer(previousTag, "original")
        tls.server.enqueue(MockResponse().setResponseCode(204).setHeader("ETag", resultTag))
        tls.server.enqueue(MockResponse().setResponseCode(404))
        offer(resultTag, "modified")
        val actual = stage.replaceOwned(previous, updated, stageTag, DavCancellation(),
            moveAcknowledged = { assertEquals(resultTag, it); assertEquals(5, tls.server.requestCount) }) {
            assertEquals(4, tls.server.requestCount)
        }
        assertEquals(resultTag, actual)
        val requests = List(8) { tls.server.takeRequest(2, TimeUnit.SECONDS)!! }
        val source = tls.uri("/account/Photos/.magnolie-upload-$id.part").toASCIIString()
        val target = tls.uri("/account/Photos/image%20proof.jpg").toASCIIString()
        val move = requests.single { it.method == "MOVE" }
        assertEquals(URI(source).rawPath, move.path)
        assertEquals(target, move.getHeader("Destination"))
        assertEquals("T", move.getHeader("Overwrite"))
        assertEquals(stageTag, move.getHeader("If-Match"))
        assertEquals("<$source> ([$stageTag]) <$target> ([$previousTag])", move.getHeader("If"))
        assertEquals(listOf(stageTag, previousTag, resultTag), requests.filter { it.method == "GET" }.map { it.getHeader("If-Match") })
    }

    @Test fun replacementDoesNotSendMoveForAnUnusableTagOrDifferentSameLengthPredecessor() = TlsFixture().use { tls ->
        val transport = tls.transport()
        val client = DavClient(tls.uri().toASCIIString(), "person", "fixture", DavAccountType.GENERIC_DAV, transport)
        val stage = client.genericUploadStage(emptyList(), java.util.UUID.randomUUID(), transport) {}
        val old = DavGenericUploadStage.Original.capture({}) { read -> "original".byteInputStream().use(read) }
        val updated = DavGenericUploadStage.Original.capture({}) { read -> "modified".byteInputStream().use(read) }
        val scope = DavUploadJournal.Scope("1".repeat(32), DavOriginalsDirection.PHOTO_UPLOAD, "image.jpg",
            "content://fixture.provider/tree/chosen/document/image")
        val stageTag = "\"stage\""
        val priorTag = "\"prior\""
        fun replace(tag: String) = stage.replaceOwned(
            DavUploadJournal.AcknowledgedVersion(scope, java.util.UUID.randomUUID(), old.size, old.sha256, tag),
            updated, stageTag, DavCancellation(), moveAcknowledged = { fail("Unexpected MOVE reply") }) {
            fail("Unexpected write-ahead transition")
        }
        expect("dav_original_etag_unavailable") { replace("\"reject]tag\"") }
        assertEquals(0, tls.server.requestCount)
        tls.server.enqueue(MockResponse().setHeader("Content-Length", updated.size).setHeader("ETag", stageTag))
        tls.server.enqueue(MockResponse().setHeader("ETag", stageTag).setBody("modified"))
        tls.server.enqueue(MockResponse().setHeader("Content-Length", old.size).setHeader("ETag", priorTag))
        tls.server.enqueue(MockResponse().setHeader("ETag", priorTag).setBody("falsifie"))
        expect("dav_original_changed") { replace(priorTag) }
        assertEquals(4, tls.server.requestCount)
        assertEquals(listOf("HEAD", "GET", "HEAD", "GET"), List(4) { tls.server.takeRequest(2, TimeUnit.SECONDS)!!.method })
    }

    @Test fun replacementDoesNotRepeatMoveOrAcknowledgeARejectedPrecondition() = TlsFixture().use { tls ->
        val transport = tls.transport()
        val client = DavClient(tls.uri().toASCIIString(), "person", "fixture", DavAccountType.GENERIC_DAV, transport)
        val stage = client.genericUploadStage(emptyList(), java.util.UUID.randomUUID(), transport) {}
        val old = DavGenericUploadStage.Original.capture({}) { read -> "original".byteInputStream().use(read) }
        val update = DavGenericUploadStage.Original.capture({}) { read -> "modified".byteInputStream().use(read) }
        val scope = DavUploadJournal.Scope("1".repeat(32), DavOriginalsDirection.PHOTO_UPLOAD, "image.jpg",
            "content://fixture.provider/tree/chosen/document/image")
        val stageTag = "\"stage\""
        val priorTag = "\"prior\""
        for ((content, tag) in listOf("modified" to stageTag, "original" to priorTag)) {
            tls.server.enqueue(MockResponse().setHeader("Content-Length", content.length).setHeader("ETag", tag))
            tls.server.enqueue(MockResponse().setHeader("ETag", tag).setBody(content))
        }
        tls.server.enqueue(MockResponse().setResponseCode(412))
        val prior = DavUploadJournal.AcknowledgedVersion(scope, java.util.UUID.randomUUID(), old.size, old.sha256, priorTag)
        expect("dav_original_move_rejected", 412) {
            stage.replaceOwned(prior, update, stageTag, DavCancellation(), moveAcknowledged = { fail("Unexpected ACK") }) {
                assertEquals(4, tls.server.requestCount)
            }
        }
        val requests = List(5) { tls.server.takeRequest(2, TimeUnit.SECONDS)!! }
        assertEquals(listOf("HEAD", "GET", "HEAD", "GET", "MOVE"), requests.map { it.method })
        assertEquals(5, tls.server.requestCount)
    }

    @Test fun deletionRequiresItsOwnPermissionAndRechecksAbsenceBeforeAnExactConditionalDelete() = TlsFixture().use { tls ->
        val transport = tls.transport()
        val client = DavClient(tls.uri("/account").toASCIIString(), "person", "fixture", DavAccountType.GENERIC_DAV, transport)
        val stage = client.genericUploadStage(listOf("Photos"), java.util.UUID.randomUUID(), transport) {}
        val original = DavGenericUploadStage.Original.capture({}) { read -> "original".byteInputStream().use(read) }
        val tag = "\"owned\""
        fun witness(delete: Boolean): DavUploadJournal.AcknowledgedVersion {
            val scope = DavUploadJournal.Scope("1".repeat(32), DavOriginalsDirection.PHOTO_UPLOAD, "image proof.jpg",
                "content://fixture.provider/tree/chosen/document/image", applyDeletions = delete)
            return DavUploadJournal.AcknowledgedVersion(scope, java.util.UUID.randomUUID(), original.size, original.sha256, tag)
        }
        expect("dav_original_not_granted") {
            stage.deleteOwned(witness(false), DavCancellation(), { fail("Unexpected native check") }) { fail("Unexpected delete") }
        }
        assertEquals(0, tls.server.requestCount)

        fun offerHeadAndReadback() {
            tls.server.enqueue(MockResponse().setHeader("Content-Length", original.size).setHeader("ETag", tag))
            tls.server.enqueue(MockResponse().setHeader("ETag", tag).setBody("original"))
        }
        offerHeadAndReadback()
        var checks = 0
        expect("dav_original_source_present") {
            stage.deleteOwned(witness(true), DavCancellation(), {
                if (++checks == 2) throw DavException("dav_original_source_present")
            }) { fail("The source came back") }
        }
        assertEquals(2, tls.server.requestCount)
        offerHeadAndReadback()
        tls.server.enqueue(MockResponse().setResponseCode(204))
        checks = 0
        stage.deleteOwned(witness(true), DavCancellation(), { checks++ }) {
            assertEquals(2, checks)
            assertEquals(4, tls.server.requestCount)
        }
        val requests = List(5) { tls.server.takeRequest(2, TimeUnit.SECONDS)!! }
        assertEquals(listOf("HEAD", "GET", "HEAD", "GET", "DELETE"), requests.map { it.method })
        assertTrue(requests.all { it.path == "/account/Photos/image%20proof.jpg" })
        assertEquals(tag, requests.last().getHeader("If-Match"))
        assertEquals(0L, requests.last().bodySize)
    }

    @Test fun aDeleteReplyWithRetryAfterDoesNotProduceASecondDelete() = TlsFixture().use { tls ->
        val transport = tls.transport()
        val client = DavClient(tls.uri().toASCIIString(), "person", "fixture", DavAccountType.GENERIC_DAV, transport)
        val stage = client.genericUploadStage(emptyList(), java.util.UUID.randomUUID(), transport) {}
        val scope = DavUploadJournal.Scope("1".repeat(32), DavOriginalsDirection.PHOTO_UPLOAD, "image.jpg",
            "content://fixture.provider/tree/chosen/document/image", applyDeletions = true)
        val original = DavGenericUploadStage.Original.capture({}) { read -> "original".byteInputStream().use(read) }
        val tag = "\"owned\""
        val owned = DavUploadJournal.AcknowledgedVersion(scope, java.util.UUID.randomUUID(), original.size, original.sha256, tag)
        tls.server.enqueue(MockResponse().setHeader("Content-Length", original.size).setHeader("ETag", tag))
        tls.server.enqueue(MockResponse().setHeader("ETag", tag).setBody("original"))
        tls.server.enqueue(MockResponse().setResponseCode(503).setHeader("Retry-After", "0"))
        expect("dav_original_delete_rejected", 503) {
            stage.deleteOwned(owned, DavCancellation(), {}) { assertEquals(2, tls.server.requestCount) }
        }
        assertEquals(3, tls.server.requestCount)
        assertEquals(listOf("HEAD", "GET", "DELETE"), List(3) { tls.server.takeRequest(2, TimeUnit.SECONDS)!!.method })
    }

    @Test fun nextcloudChunkCollectionBindsSelectedAccountDestinationAndLongByteOffsets() {
        val transport = DavScriptTransport(BoundedHttpResponse(404), BoundedHttpResponse(201))
        val id = java.util.UUID.fromString("6d73065c-3df4-4a5d-82e8-d46d95239189")
        val size = 4_294_967_419L
        val upload = client(transport).nextcloudOriginalUpload(listOf("Video sets"), id, size) {}
        val uploadRoot = "$base/remote.php/dav/uploads/person/magnolie-original-$id/"
        val target = "$base/remote.php/dav/files/person/Video%20sets/.magnolie-upload-$id.stage"
        assertEquals(513, upload.chunkCount)
        assertEquals(DavClient.NextcloudChunk(URI(uploadRoot + "00001"), 0L, 8_388_608L), upload.chunk(1))
        assertEquals(DavClient.NextcloudChunk(URI(uploadRoot + "00513"), 4_294_967_296L, 123L), upload.chunk(513))
        expect("dav_chunk_changed") { upload.chunk(514) }
        upload.start(DavCancellation()) { assertEquals(listOf("HEAD"), transport.requests.map { it.method }) }
        val (head, create) = transport.requests
        assertEquals(target, head.uri.toASCIIString())
        assertEquals("MKCOL", create.method)
        assertEquals(uploadRoot, create.uri.toASCIIString())
        assertEquals(target, create.headers["Destination"])
        assertEquals(size.toString(), create.headers["OC-Total-Length"])
        assertEquals(head.headers["Authorization"], create.headers["Authorization"])
    }

    @Test fun nextcloudChunkCollectionDoesNotCreateAfterConflictOrCancellation() {
        val id = java.util.UUID.randomUUID()
        val occupied = DavScriptTransport(BoundedHttpResponse(200))
        expect("dav_original_target_exists", 412) {
            client(occupied).nextcloudOriginalUpload(emptyList(), id, 100) {}
                .start(DavCancellation()) { fail("Occupied stage must not start a new collection") }
        }
        assertEquals(listOf("HEAD"), occupied.requests.map { it.method })
        val canceled = DavScriptTransport(BoundedHttpResponse(404))
        val cancellation = DavCancellation()
        assertThrows(CancellationException::class.java) {
            client(canceled).nextcloudOriginalUpload(emptyList(), id, 100) {}
                .start(cancellation) { cancellation.cancel() }
        }
        assertEquals(listOf("HEAD"), canceled.requests.map { it.method })
        expect("invalid_configuration") {
            client(canceled, DavAccountType.GENERIC_DAV).nextcloudOriginalUpload(emptyList(), id, 100) {}
        }
        expect("dav_original_size_changed") {
            client(canceled).nextcloudOriginalUpload(emptyList(), id, Long.MAX_VALUE) {}
        }
        assertEquals(1, canceled.requests.size)
    }

    @Test fun nextcloudChunkProofSkipsOnlyMatchingRetainedReceipts() {
        val id = java.util.UUID.randomUUID()
        val root = "/nextcloud/remote.php/dav/uploads/person/magnolie-original-$id/"
        val collection = row(root, "<d:resourcetype><d:collection/></d:resourcetype>").replace("</d:response>",
            "<d:propstat><d:prop><d:getetag/><d:getcontentlength/></d:prop><d:status>HTTP/1.1 404 Not Found</d:status></d:propstat></d:response>")
        val first = "<d:resourcetype/><d:getetag>\"first\"</d:getetag><d:getcontentlength>8388608</d:getcontentlength>"
        val last = "<d:resourcetype/><d:getetag>\"last\"</d:getetag><d:getcontentlength>24</d:getcontentlength>"
        val transport = DavScriptTransport(
            xml(collection + row(".file", "<d:resourcetype/>") + row("00001", first)),
            xml(row(root + "00003", last)))
        val upload = client(transport).nextcloudOriginalUpload(listOf("Movies"), id, 16_777_240) {}
        val receipt = DavClient.NextcloudChunkReceipt(8_388_608, "\"first\"")
        assertEquals(listOf(2, 3), upload.missing(mapOf(1 to receipt), DavCancellation()))
        assertEquals(DavClient.NextcloudChunkReceipt(24, "\"last\""), upload.receipt(3, DavCancellation()))
        assertEquals(listOf("1", "0"), transport.requests.map { it.headers["Depth"] })
        assertEquals(listOf(root, root + "00003"), transport.requests.map { it.uri.rawPath })
        assertTrue(transport.requests.all { it.headers["Destination"] == upload.stage.toASCIIString() &&
            it.headers["OC-Total-Length"] == "16777240" })
    }

    @Test fun nextcloudChunkProofRejectsUnownedWeakOrOutOfScopeRows() {
        val id = java.util.UUID.randomUUID()
        val root = "/nextcloud/remote.php/dav/uploads/person/magnolie-original-$id/"
        val collection = row(root, "<d:resourcetype><d:collection/></d:resourcetype>")
        val member = "<d:resourcetype/><d:getetag>\"first\"</d:getetag><d:getcontentlength>24</d:getcontentlength>"
        val cases = listOf(
            "dav_chunk_changed" to (collection + row("00001", member)),
            "dav_chunk_changed" to (collection + row("00001", member.replace("\"first\"", "W/\"first\""))),
            "partial_multistatus" to (collection + row("00001", member) + row(root + "%300001", member)),
            "dav_folder_scope" to (collection + row("nested%2F00001", member)),
            "dav_folder_scope" to (collection + row("/nextcloud/different/00001", member)),
            "partial_multistatus" to row("00001", member)
        )
        for ((code, response) in cases) {
            val transport = DavScriptTransport(xml(response))
            val upload = client(transport).nextcloudOriginalUpload(emptyList(), id, 24) {}
            expect(code) { upload.missing(emptyMap(), DavCancellation()) }
        }
    }

    @Test fun nextcloudChunkPutRequiresOriginalBytesAndASeparateDepthZeroReceipt() = TlsFixture().use { tls ->
        val transport = tls.transport()
        val client = DavClient(tls.uri("/account").toASCIIString(), "person", "fixture", DavAccountType.NEXTCLOUD, transport)
        val id = java.util.UUID.randomUUID()
        val bytes = ByteArray(170_381) { (it * 31).toByte() }
        val source = DavGenericUploadStage.Original.capture({}) { read -> bytes.inputStream().use(read) }
        val upload = client.nextcloudOriginalUpload(listOf("Video sets"), id, 8_388_608 + source.size) {}
        val member = "/account/remote.php/dav/uploads/person/magnolie-original-$id/00002"
        val tag = "\"chunk-two\""
        val properties = "<d:resourcetype/><d:getetag>$tag</d:getetag><d:getcontentlength>${bytes.size}</d:getcontentlength>"
        tls.server.enqueue(MockResponse().setResponseCode(201).setHeader("ETag", tag))
        tls.server.enqueue(MockResponse().setResponseCode(207).setBody(xml(row(member, properties)).body.decodeToString()))
        var acknowledged = false
        val confirmed = upload.putChunk(2, source, DavCancellation(), beforePut = {
            assertEquals(0, tls.server.requestCount)
        }, putAcknowledged = {
            assertEquals(tag, it)
            assertEquals(1, tls.server.requestCount)
            acknowledged = true
        })
        assertTrue(acknowledged)
        assertEquals(DavClient.NextcloudChunkReceipt(source.size, tag), confirmed)
        val put = tls.server.takeRequest(2, TimeUnit.SECONDS)!!
        val proof = tls.server.takeRequest(2, TimeUnit.SECONDS)!!
        assertEquals(listOf("PUT", "PROPFIND"), listOf(put.method, proof.method))
        assertEquals(listOf(member, member), listOf(put.path, proof.path))
        assertArrayEquals(bytes, put.body.readByteArray())
        assertEquals("*", put.getHeader("If-None-Match"))
        assertEquals("0", proof.getHeader("Depth"))
        for (request in listOf(put, proof)) {
            assertEquals(upload.stage.toASCIIString(), request.getHeader("Destination"))
            assertEquals((8_388_608 + source.size).toString(), request.getHeader("OC-Total-Length"))
        }
    }

    @Test fun nextcloudChunkDoesNotReturnAReceiptAfterLostPutOrChangedProof() = TlsFixture().use { tls ->
        val transport = tls.transport()
        val client = DavClient(tls.uri().toASCIIString(), "person", "fixture", DavAccountType.NEXTCLOUD, transport)
        val source = DavGenericUploadStage.Original.capture({}) { read -> "original".byteInputStream().use(read) }
        val upload = client.nextcloudOriginalUpload(emptyList(), java.util.UUID.randomUUID(), source.size) {}
        tls.server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.DISCONNECT_AFTER_REQUEST))
        assertThrows(java.io.IOException::class.java) {
            upload.putChunk(1, source, DavCancellation(), {}, { fail("A lost PUT reply cannot acknowledge the bytes") })
        }
        assertEquals(1, tls.server.requestCount)

        val originalTag = "\"put-version\""
        val changedTag = "\"other-version\""
        val properties = "<d:resourcetype/><d:getetag>$changedTag</d:getetag><d:getcontentlength>${source.size}</d:getcontentlength>"
        tls.server.enqueue(MockResponse().setResponseCode(201).setHeader("ETag", originalTag))
        tls.server.enqueue(MockResponse().setResponseCode(207)
            .setBody(xml(row(upload.chunk(1).href.rawPath, properties)).body.decodeToString()))
        expect("dav_chunk_changed") {
            upload.putChunk(1, source, DavCancellation(), {}, { assertEquals(originalTag, it) })
        }
        assertEquals(3, tls.server.requestCount)
    }

    @Test fun originalListsSelectTypedDirectMembersUnderEitherDavRoot() {
        val collection = "<d:resourcetype><d:collection/></d:resourcetype>"
        val file = "<d:resourcetype/>"
        for (type in DavAccountType.entries) TlsFixture().use { tls ->
            val root = if (type == DavAccountType.NEXTCLOUD) "/account/remote.php/dav/files/person/" else "/account/"
            val path = root + "Camera/"
            val listing = xml(row(path, collection) + row(path + "a%20(1).JPG", file) +
                row("v.mp4", file) + row(path + "child/", collection) + row(".magnolie-upload-abc.JPG", file))
            val client = DavClient(tls.uri("/account").toASCIIString(), "person", "fixture", type, tls.transport())
            for ((direction, expected) in listOf(
                DavOriginalsDirection.PHOTO_DOWNLOAD to "a (1).JPG", DavOriginalsDirection.VIDEO_DOWNLOAD to "v.mp4"
            )) {
                tls.server.enqueue(MockResponse().setResponseCode(207).setBody(listing.body.decodeToString()))
                val member = client.listOriginals(listOf("Camera"), direction, DavCancellation()).single()
                assertEquals(expected, member.name)
                assertEquals(path + if (expected.endsWith(".mp4")) "v.mp4" else "a%20(1).JPG", member.href.rawPath)
                val request = tls.server.takeRequest(2, TimeUnit.SECONDS)!!
                assertEquals(path, request.path)
                assertEquals("1", request.getHeader("Depth"))
                assertEquals("PROPFIND", request.method)
            }
        }
    }

    @Test fun originalListsDoNotTurnScopeErrorsOrPartialMultistatusIntoAnEmptyFolder() {
        val root = "/nextcloud/Camera/"
        val folder = row(root, "<d:resourcetype><d:collection/></d:resourcetype>")
        val file = "<d:resourcetype/>"
        val malformed = listOf(
            "partial_multistatus" to row(root + "a.jpg", file),
            "partial_multistatus" to (folder + folder),
            "partial_multistatus" to (folder + row("a.jpg", file) + row("%61.jpg", file)),
            "partial_multistatus" to (folder + row("a.jpg", "")),
            "partial_multistatus" to (folder + row("a.jpg", file, "403 Forbidden")),
            "dav_folder_scope" to (folder + row(root + "nested/a.jpg", file)),
            "dav_folder_scope" to (folder + row(root + "nested%2Fa.jpg", file)),
            "dav_folder_scope" to (folder + row(root + "nested/../a.jpg", file)),
            "dav_folder_scope" to (folder + row(root + "nested/%2e%2e/a.jpg", file)),
            "dav_folder_scope" to (folder + row("/nextcloud/Camera2/a.jpg", file)),
            "dav_origin_rejected" to (folder + row("https://else.example$root" + "a.jpg", file))
        )
        val transport = DavScriptTransport(*malformed.map { xml(it.second) }.toTypedArray())
        val client = client(transport, DavAccountType.GENERIC_DAV)
        for ((code, _) in malformed) expect(code) {
            client.listOriginals(listOf("Camera"), DavOriginalsDirection.PHOTO_DOWNLOAD, DavCancellation())
        }
    }

    @Test fun tlsOriginalReadsJoinExactRangesForNextcloudAndGenericDav() {
        for (type in DavAccountType.entries) TlsFixture().use { tls ->
            val transport = tls.transport()
            val client = DavClient(tls.uri("/account").toASCIIString(), "person", "fixture", type, transport)
            val source = client.originalsDownload(listOf("Photo sets"), "original.jpg", transport) {}
            val tag = "\"fixture-etag\""
            val bytes = ByteArray(170_381) { (it * 31).toByte() }
            val offset = 67_821
            tls.server.enqueue(MockResponse().setHeader("Content-Length", bytes.size).setHeader("ETag", tag))
            val version = source.head(DavCancellation())
            assertEquals(bytes.size.toLong(), version.size)
            assertEquals(tag, version.strongETag)
            val head = tls.server.takeRequest(2, TimeUnit.SECONDS)!!
            val path = if (type == DavAccountType.NEXTCLOUD) "/account/remote.php/dav/files/person/" else "/account/"
            assertEquals(path + "Photo%20sets/original.jpg", head.path)
            assertEquals("HEAD", head.method)
            assertEquals("identity", head.getHeader("Accept-Encoding"))
            assertTrue(head.getHeader("Authorization")!!.startsWith("Basic "))

            tls.server.enqueue(MockResponse().setResponseCode(206).setHeader("ETag", tag)
                .setHeader("Content-Range", "bytes $offset-${bytes.lastIndex}/${bytes.size}")
                .setBody(okio.Buffer().write(bytes, offset, bytes.size - offset)))
            val stage = java.io.ByteArrayOutputStream().apply { write(bytes, 0, offset) }
            assertEquals((bytes.size - offset).toLong(), source.copy(version, offset.toLong(), stage, DavCancellation()))
            assertArrayEquals(bytes, stage.toByteArray())
            val request = tls.server.takeRequest(2, TimeUnit.SECONDS)!!
            assertEquals(head.path, request.path)
            assertEquals("bytes=$offset-", request.getHeader("Range"))
            assertEquals(tag, request.getHeader("If-Range"))
            assertEquals(tag, request.getHeader("If-Match"))
        }
    }

    @Test fun originalReadsRejectWeakResumeWrongRangeAndEncodingBeforeWritingAStage() = TlsFixture().use { tls ->
        val transport = tls.transport()
        val source = DavClient(tls.uri().toASCIIString(), "person", "fixture", DavAccountType.GENERIC_DAV, transport)
            .originalsDownload(emptyList(), "original.jpg", transport) {}
        val stage = java.io.ByteArrayOutputStream()
        tls.server.enqueue(MockResponse().setHeader("Content-Length", 5).setHeader("ETag", "W/\"weak\""))
        val weak = source.head(DavCancellation())
        assertNull(weak.strongETag)
        expect("dav_original_range_changed") { source.copy(weak, 2, stage, DavCancellation()) }
        assertEquals(1, tls.server.requestCount)

        tls.server.enqueue(MockResponse().setBody("abcde"))
        assertEquals(5L, source.copy(weak, 0, stage, DavCancellation()))
        assertArrayEquals("abcde".toByteArray(), stage.toByteArray())
        stage.reset()
        val tag = "\"current\""
        tls.server.enqueue(MockResponse().setHeader("Content-Length", 5).setHeader("ETag", tag))
        val current = source.head(DavCancellation())
        for ((code, reply) in listOf(
            "dav_original_range_changed" to MockResponse().setResponseCode(206).setBody("cde")
                .setHeader("ETag", tag).setHeader("Content-Range", "bytes 1-3/5"),
            "dav_original_encoding" to MockResponse().setResponseCode(206).setBody("cde")
                .setHeader("ETag", tag).setHeader("Content-Range", "bytes 2-4/5").setHeader("Content-Encoding", "gzip"),
            "dav_original_changed" to MockResponse().setResponseCode(206).setBody("cde")
                .setHeader("ETag", "\"changed\"").setHeader("Content-Range", "bytes 2-4/5"),
            "dav_original_range_changed" to MockResponse().setResponseCode(307).setHeader("Location", "https://evil.example/bytes")
        )) {
            tls.server.enqueue(reply)
            expect(code) { source.copy(current, 2, stage, DavCancellation()) }
            assertEquals(0, stage.size())
        }
        assertEquals(7, tls.server.requestCount)
    }

    @Test fun realTlsTransportSendsDavMethodsAndReturnsRedirectWithoutFollowing() {
        TlsFixture().use { tls ->
            tls.server.enqueue(MockResponse().setResponseCode(207).setBody("<multistatus/>"))
            val body = "<propfind/>".toByteArray()
            val response = tls.transport().send(BoundedHttpRequest(tls.uri(), "PROPFIND", mapOf("Depth" to "1"), body), DavCancellation())
            assertEquals(207, response.status)
            val request = tls.server.takeRequest(2, TimeUnit.SECONDS)!!
            assertEquals("PROPFIND", request.method); assertEquals("1", request.getHeader("Depth")); assertArrayEquals(body, request.body.readByteArray())
            tls.server.enqueue(MockResponse().setResponseCode(307).setHeader("Location", "https://evil.example/dav/"))
            val redirect = tls.transport().send(BoundedHttpRequest(tls.uri(), "REPORT", body = "<query/>".toByteArray()), DavCancellation())
            assertEquals(307, redirect.status)
            assertEquals(2, tls.server.requestCount)
            assertEquals("REPORT", tls.server.takeRequest(2, TimeUnit.SECONDS)!!.method)
        }
    }

    @Test fun realTlsTransportEnforcesStreamingLimitAndWallTimeout() {
        TlsFixture().use { tls ->
            tls.server.enqueue(MockResponse().setChunkedBody("123456789", 2))
            expect("response_too_large") { tls.transport().send(BoundedHttpRequest(tls.uri(), maxResponseBytes = 8), DavCancellation()) }
            tls.server.enqueue(MockResponse().setBody("123456789"))
            expect("response_too_large") { tls.transport().send(BoundedHttpRequest(tls.uri(), maxResponseBytes = 8), DavCancellation()) }
            tls.server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.NO_RESPONSE))
            val started = System.nanoTime()
            expect("timeout") { tls.transport().send(BoundedHttpRequest(tls.uri(), timeoutMillis = 200), DavCancellation()) }
            assertTrue(TimeUnit.NANOSECONDS.toMillis(System.nanoTime() - started) < 4000)
        }
    }

    @Test fun realTlsTransportRejectsUntrustedAndWrongHostnameCertificates() {
        TlsFixture().use { tls ->
            tls.server.enqueue(MockResponse().setBody("not accepted"))
            expect("transport_error") { OkHttpBoundedTransport().send(BoundedHttpRequest(tls.uri(), timeoutMillis = 2000), DavCancellation()) }
            tls.server.enqueue(MockResponse().setBody("not accepted"))
            val wrongHost = URI(tls.uri().toString().replace("localhost", "127.0.0.1"))
            expect("transport_error") { tls.transport().send(BoundedHttpRequest(wrongHost, timeoutMillis = 2000), DavCancellation()) }
            assertEquals(0, tls.server.requestCount)
        }
    }

    @Test fun realTlsCancellationAbortsBlockedRead() {
        TlsFixture().use { tls ->
            tls.server.enqueue(MockResponse().setSocketPolicy(SocketPolicy.NO_RESPONSE))
            val cancellation = DavCancellation()
            val executor = Executors.newSingleThreadExecutor()
            try {
                val result = executor.submit<Boolean> {
                    try { tls.transport().send(BoundedHttpRequest(tls.uri(), timeoutMillis = 5000), cancellation); false }
                    catch (_: CancellationException) { true }
                }
                assertNotNull(tls.server.takeRequest(3, TimeUnit.SECONDS))
                cancellation.cancel()
                assertTrue(result.get(3, TimeUnit.SECONDS))
            } finally { cancellation.cancel(); executor.shutdownNow() }
        }
    }
}
