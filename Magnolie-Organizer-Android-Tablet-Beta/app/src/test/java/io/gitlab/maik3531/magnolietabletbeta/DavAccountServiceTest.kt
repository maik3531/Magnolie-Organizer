package io.gitlab.maik3531.magnolietabletbeta

import java.io.File
import java.nio.file.Files
import java.nio.file.attribute.PosixFilePermissions
import java.util.concurrent.CountDownLatch
import java.util.concurrent.Executors
import java.util.concurrent.TimeUnit
import javax.crypto.KeyGenerator
import org.json.JSONObject
import org.junit.Assert.*
import org.junit.Rule
import org.junit.Test
import org.junit.rules.Timeout

private class AccountConfigurationMemory : DavAccountConfigurationStore {
    override val revisionNamespace = "fixture-store"
    var value: DavAccountConfiguration? = null
    var failAfterReplaceOnce = false
    var failEveryReplace = false
    override fun read() = value
    override fun replace(configuration: DavAccountConfiguration?) {
        if (failEveryReplace) throw DavAccountException("native_operation_failed")
        value = configuration
        if (failAfterReplaceOnce) { failAfterReplaceOnce = false; throw DavAccountException("native_operation_failed") }
    }
}
private class AccountCredentialMemory : DavAccountCredentials {
    val items = mutableMapOf<String, String>()
    var failAfterWriteOnce = false
    var failAfterDeleteOnce = false
    var locked = false
    override fun read(identity: DavCredentialIdentity): String? {
        if (locked) throw DavCredentialException("credential_unavailable")
        return items[identity.storageKey]
    }
    override fun write(identity: DavCredentialIdentity, secret: String) {
        if (locked) throw DavCredentialException("credential_unavailable")
        items[identity.storageKey] = secret
        if (failAfterWriteOnce) { failAfterWriteOnce = false; throw DavCredentialException("credential_unavailable") }
    }
    override fun delete(identity: DavCredentialIdentity): Boolean {
        if (locked) throw DavCredentialException("credential_unavailable")
        val existed = items.remove(identity.storageKey) != null
        if (failAfterDeleteOnce) { failAfterDeleteOnce = false; throw DavCredentialException("credential_unavailable") }
        return existed
    }
}
private class AccountTransportScript(vararg responses: BoundedHttpResponse) : BoundedHttpTransport {
    val requests = mutableListOf<BoundedHttpRequest>()
    private val responses = responses.toMutableList()
    override fun send(request: BoundedHttpRequest, cancellation: DavCancellation): BoundedHttpResponse {
        requests.add(request)
        if (responses.isEmpty()) throw DavException("invalid_response")
        return responses.removeAt(0)
    }
}

class DavAccountServiceTest {
    @get:Rule val deadline: Timeout = Timeout.seconds(15)
    private fun config(server: String = "https://cloud.example/nextcloud", user: String = "person", active: Boolean = true) =
        DavAccountConfiguration(davEnabled = active, server = server, user = user)
    private fun expect(code: String, action: () -> Unit) {
        try { action(); fail("Expected account failure") }
        catch (error: DavAccountException) { assertEquals(code, error.code) }
    }
    private fun xml(content: String) = BoundedHttpResponse(207, body = ("<d:multistatus xmlns:d='DAV:' xmlns:c='urn:ietf:params:xml:ns:caldav' xmlns:a='urn:ietf:params:xml:ns:carddav'>$content</d:multistatus>").toByteArray())
    private fun row(href: String, props: String) = "<d:response><d:href>$href</d:href><d:propstat><d:prop>$props</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"
    private fun replies() = listOf(
        xml(row("/.well-known/caldav", "<c:calendar-home-set><d:href>/calendars/person/</d:href></c:calendar-home-set>")),
        xml(row("/calendars/person/personal/", "<d:resourcetype><c:calendar/></d:resourcetype><d:displayname>Personal</d:displayname>")),
        xml(row("/.well-known/carddav", "<a:addressbook-home-set><d:href>/addressbooks/person/</d:href></a:addressbook-home-set>")),
        xml(row("/addressbooks/person/contacts/", "<d:resourcetype><a:addressbook/></d:resourcetype><d:displayname>Contacts</d:displayname>")))
    private fun unavailableServices(type: DavAccountType): List<BoundedHttpResponse> =
        List(if (type == DavAccountType.NEXTCLOUD) 6 else 4) { BoundedHttpResponse(404) }

    @Test fun connectionTestAcceptsTheConfiguredFileCollectionWithoutCalendarOrContacts() {
        val collection = "<d:resourcetype><d:collection/></d:resourcetype>"
        for ((type, path) in listOf(
            DavAccountType.NEXTCLOUD to "/nextcloud/remote.php/dav/files/file%20owner/",
            DavAccountType.GENERIC_DAV to "/nextcloud/"
        )) {
            val store = AccountConfigurationMemory().apply {
                value = DavAccountConfiguration(type, true, server = "https://cloud.example/nextcloud", user = "file owner")
            }
            val credentials = AccountCredentialMemory().apply { items[store.value!!.identity.storageKey] = "fixture-secret" }
            val transport = AccountTransportScript(*(unavailableServices(type) + xml(row(path, collection))).toTypedArray())
            val service = DavAccountService(store, credentials, transport)
            val revision = service.status().revision!!
            val result = service.discover(revision)
            assertTrue(result.reachable)
            assertFalse(result.partial)
            assertEquals("none", result.status.errorCode)
            assertEquals(revision, result.status.revision)
            assertTrue(result.status.calendars.isEmpty() && result.status.addressBooks.isEmpty())
            val requests = transport.requests
            assertEquals(unavailableServices(type).size + 1, requests.size)
            assertTrue(requests.all { it.method == "PROPFIND" })
            assertEquals("https://cloud.example$path", requests.last().uri.toASCIIString())
            assertEquals("0", requests.last().headers["Depth"])
            assertTrue(requests.last().body.toString(Charsets.UTF_8).contains("<d:resourcetype/>"))
        }
    }

    @Test fun fileRootRejectsRedirectsWrongResourcesAndChangedAccounts() {
        val type = DavAccountType.GENERIC_DAV
        val store = AccountConfigurationMemory().apply {
            value = DavAccountConfiguration(type, true, server = "https://cloud.example/nextcloud", user = "person")
        }
        val credentials = AccountCredentialMemory().apply { items[store.value!!.identity.storageKey] = "fixture-secret" }
        val collection = "<d:resourcetype><d:collection/></d:resourcetype>"
        val valid = row("/nextcloud/", collection)
        val invalidResponses = listOf(
            BoundedHttpResponse(200, body = xml(valid).body),
            BoundedHttpResponse(307, mapOf("Location" to "/different/")),
            xml(row("/different/", collection)),
            xml(row("https://other.example/nextcloud/", collection)),
            xml(row("/nextcloud/", "<d:resourcetype/>")),
            xml(valid + row("/different/", collection)),
            xml(valid.replace("</d:href>", "</d:href><d:href>/different/</d:href>")),
            xml(row("/nextcloud/", collection + collection))
        )
        for (invalid in invalidResponses) {
            val transport = AccountTransportScript(*(unavailableServices(type) + invalid).toTypedArray())
            val service = DavAccountService(store, credentials, transport)
            assertFalse(service.discover(service.status().revision!!).reachable)
            assertEquals(5, transport.requests.size)
        }
        val source = AccountTransportScript(*(unavailableServices(type) + xml(valid)).toTypedArray())
        val service = DavAccountService(store, credentials, BoundedHttpTransport { request, cancellation ->
            source.send(request, cancellation).also {
                if (source.requests.size == 5)
                    store.value = DavAccountConfiguration(type, true, server = "https://other.example", user = "person")
            }
        })
        val before = service.status().revision!!
        expect("conflict") { service.discover(before) }
        assertFalse(service.status().connectivityChecked)
    }

    @Test fun selectedOriginalsFolderUsesTheSavedFilesRootAndNoDiscoveryOrWrite() {
        val collection = "<d:resourcetype><d:collection/></d:resourcetype>"
        for ((type, base) in listOf(
            DavAccountType.NEXTCLOUD to "/cloud/remote.php/dav/files/file%20owner/",
            DavAccountType.GENERIC_DAV to "/cloud/"
        )) {
            val store = AccountConfigurationMemory().apply {
                value = DavAccountConfiguration(type, true, server = "https://cloud.example/cloud", user = "file owner")
            }
            val credentials = AccountCredentialMemory().apply { items[store.value!!.identity.storageKey] = "fixture-secret" }
            val path = base + "K%C3%B6ln%20%25/Camera/"
            val transport = AccountTransportScript(xml(row(path.removeSuffix("/"), collection)))
            val service = DavAccountService(store, credentials, transport)
            val revision = service.status().revision!!
            val selected = service.verifyOriginalsFolder(revision, listOf("Köln %", "Camera"), DavCancellation())
            assertEquals("https://cloud.example$path", selected.toASCIIString())
            val request = transport.requests.single()
            assertEquals(selected, request.uri)
            assertEquals("PROPFIND", request.method)
            assertEquals("0", request.headers["Depth"])
            assertNotNull(request.headers["Authorization"])
            assertEquals(revision, service.status().revision)
            assertFalse(service.status().connectivityChecked)
        }
    }

    @Test fun folderSelectionRejectsEscapesRedirectsAliasesAndCredentialChanges() {
        val config = DavAccountConfiguration(DavAccountType.GENERIC_DAV, true, server = "https://cloud.example/cloud", user = "person")
        val store = AccountConfigurationMemory().apply { value = config }
        val credentials = AccountCredentialMemory().apply { items[config.identity.storageKey] = "fixture-secret" }
        val collection = "<d:resourcetype><d:collection/></d:resourcetype>"
        val selected = listOf("Camera")
        val transport = AccountTransportScript()
        val service = DavAccountService(store, credentials, transport)
        for (invalid in listOf(
            listOf("."), listOf(".."), listOf(""), listOf("a/b"), listOf("a\\b"),
            listOf(".magnolie-upload-abcd"), listOf("\u007f"), listOf("\ud800"), List(33) { "a" }, listOf("ä".repeat(700))
        )) {
            val error = assertThrows(DavException::class.java) {
                service.verifyOriginalsFolder(service.status().revision!!, invalid, DavCancellation())
            }
            assertEquals("invalid_file_folder", error.code)
        }
        assertTrue(transport.requests.isEmpty())
        val matching = row("/cloud/Camera/", collection)
        for (wrong in listOf(
            BoundedHttpResponse(307, mapOf("location" to "/cloud/Camera/")),
            xml(row("/cloud/", collection)), xml(row("/cloud/camera/", collection)),
            xml(row("https://other.example/cloud/Camera/", collection)),
            xml(row("/cloud/Camera/", "<d:resourcetype><c:calendar/></d:resourcetype>")),
            xml(matching + row("/cloud/Camera/child/", collection))
        )) {
            val script = AccountTransportScript(wrong)
            val check = DavAccountService(store, credentials, script)
            assertThrows(DavException::class.java) {
                check.verifyOriginalsFolder(check.status().revision!!, selected, DavCancellation())
            }
            assertEquals(1, script.requests.size)
        }
        val changed = DavAccountService(store, credentials, BoundedHttpTransport { _, _ ->
            credentials.items[config.identity.storageKey] = "replaced-secret"
            xml(matching)
        })
        val previous = changed.status().revision!!
        expect("conflict") { changed.verifyOriginalsFolder(previous, selected, DavCancellation()) }
        assertNotEquals(previous, changed.status().revision)
        assertFalse(changed.status().connectivityChecked)
    }

    @Test fun originalsSelectionsAreIndependentDurableAndInvalidatedByCredentialReplacement() = directory { dir ->
        val store = DavAccountFileStore(dir)
        val credentials = AccountCredentialMemory()
        val account = DavAccountConfiguration(DavAccountType.GENERIC_DAV, true, server = "https://cloud.example/cloud", user = "person")
        val remote = listOf("Camera")
        val reply = xml(row("/cloud/Camera/", "<d:resourcetype><d:collection/></d:resourcetype>"))
        var service = DavAccountService(store, credentials, BoundedHttpTransport { _, _ -> reply })
        val configured = service.save(service.status().revision!!, account, "fixture-secret")
        val proof = service.captureOriginalsFolder(configured.revision!!, remote, DavCancellation())
        val upload = DavOriginalsDirection.PHOTO_UPLOAD
        val download = DavOriginalsDirection.VIDEO_DOWNLOAD
        val tree = "content://fixture.provider/tree/primary%3AMedia"
        expect("file_tree_permission_missing") { service.saveOriginalsFolder(proof, upload, tree, true) { false } }
        assertTrue(store.read()!!.originals.isEmpty())
        val allowed = service.saveOriginalsFolder(proof, upload, tree, true, acquiredRights = TREE_READ) { true }
        expect("conflict") { service.saveOriginalsFolder(proof, download, tree, false) { true } }
        val fresh = service.captureOriginalsFolder(allowed.revision!!, remote, DavCancellation())
        val dual = service.saveOriginalsFolder(fresh, download, tree, false, acquiredRights = TREE_WRITE) { true }
        val originals = store.read()!!.originals
        assertEquals(setOf(upload, download), originals.keys)
        assertTrue(originals.getValue(upload).applyDeletions)
        assertEquals(TREE_READ, originals.getValue(upload).ownedRights)
        assertFalse(originals.getValue(download).applyDeletions)
        assertEquals(TREE_WRITE, originals.getValue(download).ownedRights)
        assertNotEquals(originals.getValue(upload).id, originals.getValue(download).id)
        assertFalse(dual.payload().values.any { it.toString().contains(tree) })

        service = DavAccountService(DavAccountFileStore(dir), credentials)
        assertEquals(originals, service.status().configuration!!.originals)
        val saved = service.save(service.status().revision!!, account)
        assertEquals(originals, saved.configuration!!.originals)
        val single = service.revokeOriginalsFolder(saved.revision!!, upload)
        // Ownership of Android's READ bit follows the surviving lane without
        // changing its transfer identity (the native layer releases only unused bits).
        val retained = originals.getValue(download).withOwnedRights(TREE_READ or TREE_WRITE)
        assertEquals(mapOf(download to retained), single.configuration!!.originals)
        val rotated = service.save(single.revision!!, account, "different-secret")
        assertTrue(rotated.configuration!!.originals.isEmpty())
        assertTrue(store.read()!!.originals.isEmpty())
    }

    @Test fun permissionLostDuringGrantCommitRollsBackWithoutRevokingAnotherDirection() {
        val store = AccountConfigurationMemory()
        val reply = xml(row("/nextcloud/remote.php/dav/files/person/Camera/", "<d:resourcetype><d:collection/></d:resourcetype>"))
        val service = DavAccountService(store, AccountCredentialMemory(), BoundedHttpTransport { _, _ -> reply })
        val initial = service.save(service.status().revision!!, config(), "fixture-secret")
        val remote = listOf("Camera")
        val tree = "content://fixture.provider/tree/primary%3ACamera"
        val first = service.captureOriginalsFolder(initial.revision!!, remote, DavCancellation())
        val saved = service.saveOriginalsFolder(first, DavOriginalsDirection.PHOTO_UPLOAD, tree, false) { true }
        val second = service.captureOriginalsFolder(saved.revision!!, remote, DavCancellation())
        var checks = 0
        expect("file_tree_permission_missing") {
            service.saveOriginalsFolder(second, DavOriginalsDirection.VIDEO_DOWNLOAD, tree, true) { ++checks < 3 }
        }
        assertEquals(3, checks)
        assertEquals(saved.revision, service.status().revision)
        assertEquals(saved.configuration!!.originals, store.value!!.originals)
    }

    @Test fun originalReadsAndWritesKeepSeparateDirectionsAndRejectLostRights() = DAVTest.TlsFixture().use { tls ->
        val store = AccountConfigurationMemory()
        val service = DavAccountService(store, AccountCredentialMemory(), tls.transport())
        val config = DavAccountConfiguration(DavAccountType.GENERIC_DAV, true, server = tls.uri("/account").toASCIIString(), user = "person")
        val saved = service.save(service.status().revision!!, config, "fixture-secret")
        val remote = listOf("Camera")
        fun folder(revision: String): DavAccountService.VerifiedOriginalsFolder {
            val response = xml(row("/account/Camera/", "<d:resourcetype><d:collection/></d:resourcetype>"))
            tls.server.enqueue(okhttp3.mockwebserver.MockResponse().setResponseCode(207).setBody(response.body.decodeToString()))
            return service.captureOriginalsFolder(revision, remote, DavCancellation())
        }
        val tree = "content://fixture.provider/tree/primary%3ACamera"
        val download = DavOriginalsDirection.PHOTO_DOWNLOAD
        val upload = DavOriginalsDirection.VIDEO_UPLOAD
        val first = service.saveOriginalsFolder(folder(saved.revision!!), download, tree, false) { true }
        val both = service.saveOriginalsFolder(folder(first.revision!!), upload, tree, false) { true }
        var permission = true
        expect("dav_original_type") {
            service.originalsDownload(download, "video.mp4", DavCancellation()) { true }
        }
        val uploadId = java.util.UUID.randomUUID()
        expect("invalid_originals_grant") {
            service.genericOriginalsUpload(download, "photo.jpg", DavCancellation()) { true }
        }
        expect("dav_original_type") {
            service.genericOriginalsUpload(upload, "photo.jpg", DavCancellation()) { true }
        }
        var uploadPermission = true
        val folderReply = xml(row("/account/Camera/", "<d:resourcetype><d:collection/></d:resourcetype>"))
        tls.server.enqueue(okhttp3.mockwebserver.MockResponse().setResponseCode(207).setBody(folderReply.body.decodeToString()))
        val selected = service.genericOriginalsUpload(upload, "video.mp4", DavCancellation()) { grant ->
            grant.tree == tree && uploadPermission
        }
        val writer = selected.stage(uploadId)
        val original = DavGenericUploadStage.Original(5, "36bbe50ed96841d10443bcb670d6554f0a34b761be67ec9c4a8ad2c0c44ca42c") { read ->
            "abcde".byteInputStream().use(read)
        }
        uploadPermission = false
        expect("file_tree_permission_missing") { writer.put(original, DavCancellation()) }
        uploadPermission = true
        val listing = xml(row("/account/Camera/", "<d:resourcetype><d:collection/></d:resourcetype>") +
            row("/account/Camera/photo.jpg", "<d:resourcetype/>"))
        tls.server.enqueue(okhttp3.mockwebserver.MockResponse().setResponseCode(207).setBody(listing.body.decodeToString()))
        val reader = service.originalsDownload(download, "photo.jpg", DavCancellation()) { grant ->
            grant.tree == tree && permission
        }
        tls.server.enqueue(okhttp3.mockwebserver.MockResponse().setHeader("Content-Length", 5))
        val version = reader.head(DavCancellation())
        val afterSibling = service.revokeOriginalsFolder(both.revision!!, upload)
        expect("conflict") { writer.verify(original, DavCancellation()) }
        tls.server.enqueue(okhttp3.mockwebserver.MockResponse().setBody("abcde"))
        val stage = java.io.ByteArrayOutputStream()
        assertEquals(5L, reader.copy(version, 0, stage, DavCancellation()))
        assertArrayEquals("abcde".toByteArray(), stage.toByteArray())
        permission = false
        expect("file_tree_permission_missing") { reader.head(DavCancellation()) }
        permission = true
        service.revokeOriginalsFolder(afterSibling.revision!!, download)
        expect("conflict") { reader.copy(version, 0, stage, DavCancellation()) }
        assertEquals(6, tls.server.requestCount)
    }

    @Test fun downloadSelectionStagesOtherOriginalsAfterOneListedVersionDisappears() = DAVTest.TlsFixture().use { tls ->
        val service = DavAccountService(AccountConfigurationMemory(), AccountCredentialMemory(), tls.transport())
        val config = DavAccountConfiguration(DavAccountType.GENERIC_DAV, true, server = tls.uri("/account").toASCIIString(), user = "person")
        val saved = service.save(service.status().revision!!, config, "fixture-secret")
        val direction = DavOriginalsDirection.PHOTO_DOWNLOAD
        val tree = "content://fixture.provider/tree/primary%3ACamera"
        val path = "/account/Camera/"
        val collection = row(path, "<d:resourcetype><d:collection/></d:resourcetype>")
        fun offerListing(rows: String) {
            tls.server.enqueue(okhttp3.mockwebserver.MockResponse().setResponseCode(207).setBody(xml(rows).body.decodeToString()))
        }
        offerListing(collection)
        val folder = service.captureOriginalsFolder(saved.revision!!, listOf("Camera"), DavCancellation())
        val selected = service.saveOriginalsFolder(folder, direction, tree, false) { true }
        val grant = selected.configuration!!.originals.getValue(direction)
        var permission = true
        expect("conflict") { service.downloadSelection(direction, "1".repeat(32)) { true } }
        val selection = service.downloadSelection(direction, grant.id) { it.tree == tree && permission }
        permission = false
        expect("file_tree_permission_missing") { selection.list(DavCancellation()) }
        permission = true
        assertEquals(1, tls.server.requestCount)

        offerListing(collection + row(path + "a-gone.jpg", "<d:resourcetype/>") +
            row(path + "b-K%C3%B6ln.jpg", "<d:resourcetype/>") + row(path + "not-a-photo.mp4", "<d:resourcetype/>"))
        val token = DavCancellation()
        val candidates = selection.list(token)
        assertEquals(listOf("a-gone.jpg", "b-Köln.jpg"), candidates.map { it.name })
        assertNotEquals(candidates[0].source.stageId, candidates[1].source.stageId)
        tls.server.enqueue(okhttp3.mockwebserver.MockResponse().setResponseCode(404))
        tls.server.enqueue(okhttp3.mockwebserver.MockResponse().setHeader("Content-Length", 5).setHeader("ETag", "\"saved\""))
        tls.server.enqueue(okhttp3.mockwebserver.MockResponse().setBody("abcde").setHeader("ETag", "\"saved\""))
        val directory = Files.createTempDirectory("tablet-download-pass-").toFile()
        try {
            val key = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
            val stage = DavOriginalDownloadStage(directory, { key })
            assertEquals(DavDownloadPassResult(1, 0, 1),
                runDavDownloadPass(candidates, selection.requireCurrent) { candidate ->
                    val receipt = stage.prepare(candidate.source, token)
                    assertEquals(5L, receipt.size)
                    assertEquals("36bbe50ed96841d10443bcb670d6554f0a34b761be67ec9c4a8ad2c0c44ca42c", receipt.sha256)
                    DavDownloadTargetState.ABSENT
                })
            assertEquals(5, tls.server.requestCount)
            assertEquals(listOf("0", "1", null, null, null), List(5) {
                val request = tls.server.takeRequest(1, TimeUnit.SECONDS)!!
                if (it >= 2) {
                    val expected = if (it == 2) "a-gone.jpg" else "b-K%C3%B6ln.jpg"
                    assertEquals(path + expected, request.path)
                    assertEquals(if (it == 4) "GET" else "HEAD", request.method)
                    if (it == 4) assertEquals("\"saved\"", request.getHeader("If-Match"))
                }
                request.getHeader("Depth")
            })
            service.revokeOriginalsFolder(selected.revision!!, direction)
            expect("conflict") { candidates.last().source.head(token) }
            assertEquals(5, tls.server.requestCount)
        } finally { directory.deleteRecursively() }
    }

    @Test fun nextcloudOriginalUploadUsesTheSavedTypedSelectionAndRetiresOnRevocation() = DAVTest.TlsFixture().use { tls ->
        val service = DavAccountService(AccountConfigurationMemory(), AccountCredentialMemory(), tls.transport())
        val config = DavAccountConfiguration(DavAccountType.NEXTCLOUD, true, server = tls.uri("/account").toASCIIString(), user = "person")
        val saved = service.save(service.status().revision!!, config, "fixture-secret")
        val tree = "content://fixture.provider/tree/primary%3ACamera"
        val remote = listOf("Camera")
        val path = "/account/remote.php/dav/files/person/Camera/"
        val collection = xml(row(path, "<d:resourcetype><d:collection/></d:resourcetype>")).body.decodeToString()
        fun offerCollection() {
            tls.server.enqueue(okhttp3.mockwebserver.MockResponse().setResponseCode(207).setBody(collection))
        }
        offerCollection()
        val verified = service.captureOriginalsFolder(saved.revision!!, remote, DavCancellation())
        val direction = DavOriginalsDirection.VIDEO_UPLOAD
        val granted = service.saveOriginalsFolder(verified, direction, tree, false) { true }
        expect("invalid_originals_grant") {
            service.nextcloudOriginalsUpload(DavOriginalsDirection.VIDEO_DOWNLOAD, "movie.mp4", DavCancellation()) { true }
        }
        expect("dav_original_type") {
            service.nextcloudOriginalsUpload(direction, "photo.jpg", DavCancellation()) { true }
        }
        expect("invalid_config") {
            service.genericOriginalsUpload(direction, "movie.mp4", DavCancellation()) { true }
        }
        var permission = true
        val candidateSelection = service.uploadSelection(direction) { permission && it.tree == tree }
        assertEquals(DavAccountType.NEXTCLOUD, candidateSelection.type)
        assertEquals(1, tls.server.requestCount)
        offerCollection()
        val selected = service.nextcloudOriginalsUpload(direction, "movie.mp4", DavCancellation(), candidateSelection.grant.id) {
            permission && it.tree == tree && it.remote == remote
        }
        val id = java.util.UUID.randomUUID()
        val upload = selected.upload(id, 17)
        assertEquals("$path.magnolie-upload-$id.stage", upload.stage.rawPath)
        permission = false
        expect("file_tree_permission_missing") { upload.start(DavCancellation()) { fail("Missing READ still permits MKCOL") } }
        permission = true
        val revoked = service.revokeOriginalsFolder(granted.revision!!, direction)
        expect("conflict") { upload.start(DavCancellation()) { fail("Revoked grant still permits MKCOL") } }
        assertEquals(2, tls.server.requestCount)
        offerCollection()
        val replacement = service.captureOriginalsFolder(revoked.revision!!, remote, DavCancellation())
        service.saveOriginalsFolder(replacement, direction, tree, false) { true }
        expect("conflict") { candidateSelection.requireCurrent() }
        expect("conflict") { service.uploadSelection(direction, candidateSelection.grant.id) { true } }
        expect("conflict") {
            service.nextcloudOriginalsUpload(direction, "movie.mp4", DavCancellation(), candidateSelection.grant.id) { true }
        }
        assertEquals(3, tls.server.requestCount)
    }

    @Test fun deletionUsesOnlyTheSavedOptInAndExactFileRootForEitherProvider() {
        for (type in DavAccountType.entries) DAVTest.TlsFixture().use { tls ->
            val service = DavAccountService(AccountConfigurationMemory(), AccountCredentialMemory(), tls.transport())
            val account = DavAccountConfiguration(type, true, server = tls.uri("/account").toASCIIString(), user = "person")
            val saved = service.save(service.status().revision!!, account, "fixture-secret")
            val direction = DavOriginalsDirection.PHOTO_UPLOAD
            val tree = "content://fixture.provider/tree/chosen"
            val remote = listOf("Camera")
            val path = if (type == DavAccountType.NEXTCLOUD) "/account/remote.php/dav/files/person/Camera/" else "/account/Camera/"
            val collection = xml(row(path, "<d:resourcetype><d:collection/></d:resourcetype>")).body.decodeToString()
            fun offerCollection() {
                tls.server.enqueue(okhttp3.mockwebserver.MockResponse().setResponseCode(207).setBody(collection))
            }
            fun captured(revision: String): DavAccountService.VerifiedOriginalsFolder {
                offerCollection()
                return service.captureOriginalsFolder(revision, remote, DavCancellation())
            }
            fun scope(status: DavAccountStatus) = DavUploadJournal.Scope(status.configuration!!.originals.getValue(direction).id,
                direction, "image.jpg", "$tree/document/source", applyDeletions = true)
            val upload = java.util.UUID.randomUUID()
            val without = service.saveOriginalsFolder(captured(saved.revision!!), direction, tree, false) { true }
            expect("dav_original_not_granted") {
                service.originalsDeletionStage(scope(without), upload, DavCancellation()) { true }
            }
            assertEquals(1, tls.server.requestCount)
            val withDeletion = service.saveOriginalsFolder(captured(without.revision!!), direction, tree, true) { true }
            offerCollection()
            val stage = service.originalsDeletionStage(scope(withDeletion), upload, DavCancellation()) { it.tree == tree }
            tls.server.enqueue(okhttp3.mockwebserver.MockResponse().setResponseCode(404))
            stage.readDeletion("image.jpg", DavCancellation())

            service.revokeOriginalsFolder(withDeletion.revision!!, direction)
            expect("conflict") { stage.readDeletion("image.jpg", DavCancellation()) }
            assertEquals(4, tls.server.requestCount)
            val requests = List(4) { requireNotNull(tls.server.takeRequest(2, java.util.concurrent.TimeUnit.SECONDS)) }
            assertEquals(listOf("PROPFIND", "PROPFIND", "PROPFIND", "HEAD"), requests.map { it.method })
            assertEquals(listOf(path, path, path, path + "image.jpg"), requests.map { it.path })
        }
    }

    private fun directory(action: (File) -> Unit) {
        val dir = Files.createTempDirectory("dav-account-test").toFile()
        try { action(dir) } finally { dir.deleteRecursively() }
    }
    @Test fun canonicalAndLegacyShapesRejectSecretsWrongTypesAndMailboxMismatch() {
        val wanted = config()
        assertEquals(wanted, DavAccountConfiguration.fromCanonicalMap(wanted.toCanonicalMap()))
        val legacy = DavAccountConfiguration.fromCanonicalMap(mapOf("aktiv" to false, "server" to "https://CLOUD.example:443/nextcloud/", "benutzer" to " person "))
        assertEquals(wanted.server, legacy.server); assertFalse(legacy.davEnabled)
        for (changes in listOf(mapOf("appKennwort" to "never-persist"), mapOf("davAktiv" to 1), mapOf("kontoArt" to 1), mapOf("kontoArt" to "unknown"))) {
            expect("invalid_config") { DavAccountConfiguration.fromCanonicalMap(wanted.toCanonicalMap() + changes) }
        }
        expect("invalid_config") { DavAccountConfiguration(DavAccountType.GENERIC_DAV, true, true, wanted.server, wanted.user) }
    }
    @Test fun metadataAndSaveReceiptContainNoSecretAndDoNotClaimConnectivity() {
        val config = AccountConfigurationMemory(); val secrets = AccountCredentialMemory()
        val service = DavAccountService(config, secrets)
        val initial = service.status()
        assertEquals("nicht_eingerichtet", initial.state); assertTrue(initial.revision!!.matches(Regex("^[a-f0-9]{64}$")))
        val wanted = config()
        val saved = service.save(initial.revision, wanted, "fixture-app-password")
        assertEquals(wanted, config.value); assertEquals(true, saved.credentialPresent)
        assertNotEquals(initial.revision, saved.revision); assertFalse(saved.connectivityChecked)
        val payload = saved.payload("request-1", true)
        assertEquals(true, payload["persisted"]); assertEquals(true, payload["verified"])
        assertEquals("request-1", payload["requestId"])
        val publicJSON = JSONObject(payload).toString()
        assertFalse(publicJSON.contains("fixture-app-password")); assertFalse(publicJSON.contains("Authorization"))
        assertFalse(publicJSON.contains("synced")); assertFalse(wanted.toCanonicalMap().containsKey("password"))
    }
    @Test fun keyedRevisionsFenceExternalCredentialChangesAndDifferAcrossSessions() {
        val config = AccountConfigurationMemory().apply { value = config() }; val secrets = AccountCredentialMemory()
        secrets.items[config.value!!.identity.storageKey] = "first-fixture-secret"
        val first = DavAccountService(config, secrets); val second = DavAccountService(config, secrets)
        val one = first.status(); assertNotEquals(one.revision, second.status().revision)
        secrets.items[config.value!!.identity.storageKey] = "externally-replaced-fixture-secret"
        assertNotEquals(one.revision, first.status().revision)
        expect("conflict") { first.save(one.revision!!, config.value!!) }
    }
    @Test fun activeEndpointChangeRequiresExplicitPasswordAndPreservesPreviousContext() {
        val store = AccountConfigurationMemory().apply { value = config() }; val secrets = AccountCredentialMemory()
        val old = store.value!!; secrets.items[old.identity.storageKey] = "old-fixture-secret"
        val service = DavAccountService(store, secrets); val before = service.status()
        val wanted = config(server = "https://other.example")
        expect("app_password_missing") { service.save(before.revision!!, wanted) }
        assertEquals(old, store.value); assertEquals(mapOf(old.identity.storageKey to "old-fixture-secret"), secrets.items)
        val saved = service.save(before.revision!!, wanted, "new-fixture-secret")
        assertEquals(wanted, saved.configuration); assertNull(secrets.items[old.identity.storageKey])
        assertEquals("new-fixture-secret", secrets.read(wanted.identity))
    }
    @Test fun clearPasswordRequiresDisabledServicesAndKeepsConfiguration() {
        val store = AccountConfigurationMemory().apply { value = config() }; val secrets = AccountCredentialMemory()
        secrets.items[store.value!!.identity.storageKey] = "fixture-secret"
        val service = DavAccountService(store, secrets); val before = service.status()
        expect("invalid_config") { service.save(before.revision!!, store.value!!, clearPassword = true) }
        expect("invalid_config") { service.save(before.revision!!, config(active = false), applicationPassword = "new", clearPassword = true) }
        val disabled = config(active = false)
        val saved = service.save(before.revision!!, disabled, clearPassword = true)
        assertEquals(disabled, store.value); assertEquals(false, saved.credentialPresent); assertEquals("aus", saved.state)
        assertTrue(secrets.items.isEmpty())
    }
    @Test fun failedCredentialAndConfigurationWritesRollBackCompletePreviousContext() {
        for (credentialFailure in listOf(false, true)) {
            val store = AccountConfigurationMemory().apply { value = config() }; val secrets = AccountCredentialMemory()
            val old = store.value!!; secrets.items[old.identity.storageKey] = "old-fixture-secret"
            val service = DavAccountService(store, secrets); val before = service.status()
            store.failAfterReplaceOnce = !credentialFailure; secrets.failAfterWriteOnce = credentialFailure
            try { service.save(before.revision!!, config(server = "https://other.example"), "new-fixture-secret"); fail("Expected injected failure") }
            catch (_: DavAccountException) { } catch (_: DavCredentialException) { }
            assertEquals(old, store.value); assertEquals(mapOf(old.identity.storageKey to "old-fixture-secret"), secrets.items)
            assertEquals(before.revision, service.status().revision); assertEquals("none", service.status().errorCode)
        }
    }
    @Test fun failedOldCredentialDeletionRestoresOldConfigurationAndBothCredentialStates() {
        val store = AccountConfigurationMemory().apply { value = config() }; val secrets = AccountCredentialMemory()
        val old = store.value!!; secrets.items[old.identity.storageKey] = "old-fixture-secret"
        val service = DavAccountService(store, secrets); val before = service.status()
        secrets.failAfterDeleteOnce = true
        try { service.save(before.revision!!, config(server = "https://other.example"), "new-fixture-secret"); fail("Expected delete failure") }
        catch (_: DavCredentialException) { }
        assertEquals(old, store.value); assertEquals(mapOf(old.identity.storageKey to "old-fixture-secret"), secrets.items)
    }
    @Test fun failedInitialSetupRestoresAbsentConfigurationAndNoCredential() {
        val store = AccountConfigurationMemory(); val secrets = AccountCredentialMemory()
        val service = DavAccountService(store, secrets); val before = service.status()
        store.failAfterReplaceOnce = true
        expect("native_operation_failed") { service.save(before.revision!!, config(), "fixture-secret") }
        assertNull(store.value); assertTrue(secrets.items.isEmpty())
    }
    @Test fun unverifiableRollbackPoisonsFurtherMutationsAndDoesNotPublishRevision() {
        val store = AccountConfigurationMemory(); val secrets = AccountCredentialMemory()
        val service = DavAccountService(store, secrets); val before = service.status()
        store.failEveryReplace = true
        expect("verification_failed") { service.save(before.revision!!, config(), "fixture-secret") }
        val after = service.status()
        assertNull(after.revision); assertNull(after.credentialPresent); assertEquals("verification_failed", after.errorCode)
        expect("verification_failed") { service.save(before.revision!!, config(), "fixture-secret") }
    }
    @Test fun lockedCredentialsAndUnsupportedMailboxCannotPretendToBeSuccessful() {
        val store = AccountConfigurationMemory().apply { value = config() }; val secrets = AccountCredentialMemory()
        val service = DavAccountService(store, secrets)
        secrets.locked = true
        val locked = service.status()
        assertNull(locked.revision); assertNull(locked.credentialPresent); assertEquals("secret_service_unavailable", locked.errorCode)
        secrets.locked = false
        val before = service.status()
        val mailbox = DavAccountConfiguration(davEnabled = true, mailboxEnabled = true, server = "https://cloud.example", user = "person")
        expect("unsupported_feature") { service.save(before.revision!!, mailbox, "fixture-secret") }
        assertTrue(secrets.items.isEmpty())
    }
    @Test fun realDiscoveryHasStableSourceBindingsAndPassiveStatusUsesExactRevisionCache() {
        val store = AccountConfigurationMemory().apply { value = config() }; val secrets = AccountCredentialMemory()
        secrets.items[store.value!!.identity.storageKey] = "fixture-secret"
        val transport = AccountTransportScript(*replies().toTypedArray())
        val service = DavAccountService(store, secrets, transport); val before = service.status()
        val result = service.discover(before.revision!!)
        assertTrue(result.reachable); assertFalse(result.partial); assertEquals("none", result.status.errorCode)
        assertEquals("nextcloud-calendar:6541706891c0a0615cbaad7ae060941cecf7aec6e453a3ed28f8785050229ae4", result.status.calendars.single().uid)
        assertEquals(1, result.status.addressBooks.size); assertTrue(result.status.connectivityChecked)
        val receipt = result.connectionTestPayload("request-1")
        assertEquals(before.revision, receipt["revision"]); assertEquals(1, receipt["calendars"]); assertFalse(receipt.containsKey("synced"))
        assertEquals(result.status.calendars, service.status().calendars); assertEquals(4, transport.requests.size)
        service.save(before.revision, config(active = false))
        assertTrue(service.status().calendars.isEmpty()); assertFalse(service.status().connectivityChecked)
    }
    @Test fun externalConfigurationCredentialAndLockedStorageChangesInvalidateCache() {
        for (kind in listOf("configuration", "credential", "locked")) {
            val store = AccountConfigurationMemory().apply { value = config() }; val secrets = AccountCredentialMemory()
            val identity = store.value!!.identity; secrets.items[identity.storageKey] = "fixture-secret"
            val service = DavAccountService(store, secrets, AccountTransportScript(*replies().toTypedArray()))
            val before = service.status(); service.discover(before.revision!!)
            when (kind) {
                "configuration" -> store.value = config(active = false)
                "credential" -> secrets.items[identity.storageKey] = "external-secret"
                "locked" -> secrets.locked = true
            }
            val changed = service.status()
            assertTrue(changed.calendars.isEmpty()); assertTrue(changed.addressBooks.isEmpty()); assertFalse(changed.connectivityChecked)
            if (kind == "locked") {
                assertNull(changed.revision); secrets.locked = false
                assertEquals(before.revision, service.status().revision); assertTrue(service.status().calendars.isEmpty())
            } else assertNotEquals(before.revision, changed.revision)
        }
    }
    @Test fun failedPartialDiscoveryRemainsHonestInPassiveStatusAndNeverChangesConfiguration() {
        for (partial in listOf(false, true)) {
            val store = AccountConfigurationMemory().apply { value = config() }; val secrets = AccountCredentialMemory()
            secrets.items[store.value!!.identity.storageKey] = "fixture-secret"
            val replies = (if (partial) replies().take(2) else emptyList()) + BoundedHttpResponse(401)
            val service = DavAccountService(store, secrets, AccountTransportScript(*replies.toTypedArray()))
            val before = service.status(); val result = service.discover(before.revision!!)
            assertEquals(partial, result.partial); assertEquals(partial, result.reachable)
            val status = service.status()
            assertEquals("http_401", status.errorCode); assertEquals("fehler", status.state)
            assertEquals(if (partial) 1 else 0, status.calendars.size); assertEquals(before.revision, status.revision)
        }
    }
    /** A real old calendar capability is parsed before its last response is held.
     * New success/error then owns the cache at the unchanged account revision. */
    private fun overlappingDiscovery(oldFailure: String? = null, newerFailure: String? = null) {
        val store=AccountConfigurationMemory().apply {value=config()};val secrets=AccountCredentialMemory()
        secrets.items[store.value!!.identity.storageKey]="fixture-secret"
        fun capabilities(todo:Boolean)=replies().toMutableList().apply {
            this[1]=xml(row("/calendars/person/personal/","<d:resourcetype><c:calendar/></d:resourcetype><d:displayname>Personal</d:displayname><c:supported-calendar-component-set><c:comp name='VEVENT'/>"+
                (if(todo)"<c:comp name='VTODO'/>" else "")+"</c:supported-calendar-component-set>"))
        }
        val oldEntered=CountDownLatch(1);val oldRelease=CountDownLatch(1)
        val role=ThreadLocal<String>()
        val initial=AccountTransportScript(*capabilities(true).toTypedArray())
        val older=AccountTransportScript(*capabilities(true).toTypedArray())
        val newer=AccountTransportScript(*capabilities(false).toTypedArray())
        var oldCalls=0;var newCalls=0
        val transport=BoundedHttpTransport {request,cancellation ->
            check(request.uri.host=="cloud.example" && request.method=="PROPFIND")
            when(role.get()) {
                "old" -> {
                    val index=oldCalls++
                    val held=if(oldFailure=="empty")0 else if(oldFailure=="partial")2 else 3
                    if(index==held) {
                        oldEntered.countDown();check(oldRelease.await(3,TimeUnit.SECONDS))
                        if(oldFailure!=null) throw DavException("unauthorized")
                    }
                    older.send(request,cancellation)
                }
                "new" -> {
                    val index=newCalls++
                    if(newerFailure=="empty" && index==0 || newerFailure=="partial" && index==2) throw DavException("unauthorized")
                    newer.send(request,cancellation)
                }
                else -> initial.send(request,cancellation)
            }
        }
        val service=DavAccountService(store,secrets,transport);val revision=service.status().revision!!
        check(service.discover(revision).status.calendars.single().supportsVtodo)
        val executor=Executors.newFixedThreadPool(2)
        try {
            val old=executor.submit<String> {
                role.set("old")
                try {service.discover(revision);"unexpected_success"} catch(error:DavAccountException) {error.code}
            }
            assertTrue(oldEntered.await(3,TimeUnit.SECONDS))
            // Accepted refresh clears the old connectivity result before network completion.
            assertFalse(service.status().connectivityChecked);assertTrue(service.status().calendars.isEmpty())
            val current=executor.submit<DavAccountDiscovery> {role.set("new");service.discover(revision)}.get(3,TimeUnit.SECONDS)
            assertEquals(revision,current.status.revision)
            assertEquals(if(newerFailure==null)"none" else "http_401",current.status.errorCode)
            assertEquals(newerFailure=="partial",current.partial)
            if(newerFailure!="empty") assertFalse(current.status.calendars.single().supportsVtodo)
            val expected=service.status().payload()
            oldRelease.countDown()
            assertEquals("conflict",old.get(3,TimeUnit.SECONDS))
            assertEquals(expected,service.status().payload())
            assertEquals(revision,service.status().revision)
            assertTrue(service.status().connectivityChecked)
        } finally {oldRelease.countDown();executor.shutdownNow();assertTrue(executor.awaitTermination(2,TimeUnit.SECONDS))}
    }
    @Test fun olderSuccessCannotOverwriteNewerSameRevisionCapabilities() = overlappingDiscovery()
    @Test fun olderFailureOrPartialResultCannotOverwriteNewerSuccess() {
        overlappingDiscovery(oldFailure="empty");overlappingDiscovery(oldFailure="partial")
    }
    @Test fun olderSuccessCannotHideNewerFailureOrPartialStatus() {
        overlappingDiscovery(newerFailure="empty");overlappingDiscovery(newerFailure="partial")
    }

    @Test fun accountChangeDuringNetworkDiscoveryRejectsLateResults() {
        val store = AccountConfigurationMemory().apply { value = config() }; val secrets = AccountCredentialMemory()
        secrets.items[store.value!!.identity.storageKey] = "fixture-secret"
        val entered = CountDownLatch(1); val release = CountDownLatch(1)
        val script = AccountTransportScript(*replies().toTypedArray())
        val gated = BoundedHttpTransport { request, cancellation ->
            if (script.requests.isEmpty()) { entered.countDown(); check(release.await(3, TimeUnit.SECONDS)) }
            script.send(request, cancellation)
        }
        val service = DavAccountService(store, secrets, gated); val before = service.status()
        val executor = Executors.newSingleThreadExecutor()
        try {
            val outcome = executor.submit<String> {
                try { service.discover(before.revision!!); "unexpected_success" }
                catch (error: DavAccountException) { error.code }
            }
            assertTrue(entered.await(3, TimeUnit.SECONDS))
            service.save(before.revision!!, config(active = false))
            release.countDown()
            assertEquals("conflict", outcome.get(3, TimeUnit.SECONDS))
            assertFalse(store.value!!.davEnabled)
        } finally { release.countDown(); executor.shutdownNow() }
    }
    @Test fun cancelledDiscoveryDoesNotSendRequestsOrPublishConnectivity() {
        val store = AccountConfigurationMemory().apply { value = config() }; val secrets = AccountCredentialMemory()
        secrets.items[store.value!!.identity.storageKey] = "fixture-secret"
        val transport = AccountTransportScript(*replies().toTypedArray())
        val service = DavAccountService(store, secrets, transport)
        val before = service.status()
        val cancellation = DavCancellation().apply { cancel() }
        try { service.discover(before.revision!!, cancellation); fail("Expected cancellation") }
        catch (_: java.util.concurrent.CancellationException) { }
        assertTrue(transport.requests.isEmpty()); assertEquals(before.revision, service.status().revision)
        assertFalse(service.status().connectivityChecked); assertTrue(service.status().calendars.isEmpty())
    }
    @Test fun sixtySecondDeadlineCoversAllDiscoveryRequestsTogether() {
        val store = AccountConfigurationMemory().apply { value = config() }; val secrets = AccountCredentialMemory()
        secrets.items[store.value!!.identity.storageKey] = "fixture-secret"
        var now = 0L
        val script = AccountTransportScript(*replies().toTypedArray())
        val transport = BoundedHttpTransport { request, cancellation ->
            now += TimeUnit.SECONDS.toNanos(31)
            script.send(request, cancellation)
        }
        val service = DavAccountService(store, secrets, transport, monotonicNanos = { now })
        val result = service.discover(service.status().revision!!)
        assertFalse(result.reachable); assertEquals("timeout", result.status.errorCode)
        assertEquals(2, script.requests.size); assertTrue(script.requests[1].timeoutMillis <= 29_000)
    }
    @Test fun realConfigurationStoreIsPrivateCanonicalAndLeavesOrganizerBytesUntouched() = directory { dir ->
        val organizer = dir.resolve("tablet-vault.enc"); val original = byteArrayOf(4, 5, 6, 7); organizer.writeBytes(original)
        val store = DavAccountFileStore(dir)
        assertNull(store.read()); store.replace(config()); assertEquals(config(), store.read())
        assertEquals(setOf("kontoArt", "davAktiv", "briefkastenAktiv", "server", "benutzer"), JSONObject(store.file.readText()).keys().asSequence().toSet())
        assertEquals("rw-------", PosixFilePermissions.toString(Files.getPosixFilePermissions(store.file.toPath())))
        assertArrayEquals(original, organizer.readBytes())
        store.replace(null); assertNull(store.read()); assertArrayEquals(original, organizer.readBytes())
    }
    @Test fun allFourValidLongFolderPathsSurviveAStoreReopen() = directory { dir ->
        val store = DavAccountFileStore(dir)
        val remote = List(16) { "a".repeat(255) }
        val grants = DavOriginalsDirection.entries.associateWith { direction ->
            DavOriginalsFolderGrant.select("content://fixture.provider/tree/primary%3A${direction.wireName}",
                remote, false, direction.requiredRights)
        }
        val account = config().withOriginals(grants)
        store.replace(account)
        assertTrue(store.file.length() > 16_384)
        assertEquals(account, DavAccountFileStore(dir).read())
    }
    @Test fun realEncryptedCredentialAndConfigStoresRollBackAfterRenameDirectorySyncFailure() = directory { dir ->
        val key = KeyGenerator.getInstance("AES").apply { init(256) }.generateKey()
        val secretDirectory = dir.resolve("credentials")
        val secrets = DavStoredAccountCredentials(DavCredentialStore(secretDirectory, { key }))
        var injected = false; var failStorage = false
        val store = DavAccountFileStore(dir, syncDirectory = {
            if (failStorage && !injected) { injected = true; throw java.io.IOException("synthetic directory fsync error") }
            io.gitlab.maik3531.magnolienotes.daten.synchronisiereOrdner(it)
        })
        val service = DavAccountService(store, secrets)
        val old = config(); val before = service.save(service.status().revision!!, old, "old-fixture-secret")
        failStorage = true
        try { service.save(before.revision!!, config(server = "https://new.example"), "new-fixture-secret"); fail("Expected I/O failure") }
        catch (_: java.io.IOException) { }
        assertTrue(injected); assertEquals(old, store.read()); assertEquals("old-fixture-secret", secrets.read(old.identity))
        assertNull(secrets.read(config(server = "https://new.example").identity)); assertEquals(before.revision, service.status().revision)
    }
}
