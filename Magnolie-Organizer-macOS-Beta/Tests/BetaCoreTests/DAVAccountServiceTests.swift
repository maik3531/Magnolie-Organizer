import CryptoKit
import Darwin
import Security
import XCTest
@testable import BetaCore

private final class AccountMemoryConfiguration: DAVAccountConfigurationStore {
    let revisionNamespace = "fixture-store"
    var value: DAVAccountConfiguration?
    var failAfterReplaceOnce = false
    var failEveryReplace = false
    func read() throws -> DAVAccountConfiguration? { value }
    func replace(_ configuration: DAVAccountConfiguration?) throws {
        if failEveryReplace { throw DAVAccountError.storageUnavailable }
        value = configuration
        if failAfterReplaceOnce { failAfterReplaceOnce = false; throw DAVAccountError.storageUnavailable }
    }
}
private final class AccountMemoryCredentials: DAVCredentialStore {
    var items: [String: String] = [:]
    var failAfterWriteOnce = false
    var failAfterDeleteOnce = false
    var locked = false
    func read(for identity: DAVCredentialIdentity) throws -> String? {
        if locked { throw DAVAccountError.credentialUnavailable }
        return items[identity.storageKey]
    }
    func write(_ secret: String, for identity: DAVCredentialIdentity) throws {
        if locked { throw DAVAccountError.credentialUnavailable }
        items[identity.storageKey] = secret
        if failAfterWriteOnce { failAfterWriteOnce = false; throw DAVAccountError.credentialUnavailable }
    }
    @discardableResult func delete(for identity: DAVCredentialIdentity) throws -> Bool {
        if locked { throw DAVAccountError.credentialUnavailable }
        let existed = items.removeValue(forKey: identity.storageKey) != nil
        if failAfterDeleteOnce { failAfterDeleteOnce = false; throw DAVAccountError.credentialUnavailable }
        return existed
    }
}
private func accountXML(_ content: String) -> BoundedHTTPResponse {
    BoundedHTTPResponse(status: 207, body: Data("<d:multistatus xmlns:d='DAV:' xmlns:c='urn:ietf:params:xml:ns:caldav' xmlns:a='urn:ietf:params:xml:ns:carddav'>\(content)</d:multistatus>".utf8))
}
private func accountRow(_ href: String, _ properties: String) -> String {
    "<d:response><d:href>\(href)</d:href><d:propstat><d:prop>\(properties)</d:prop><d:status>HTTP/1.1 200 OK</d:status></d:propstat></d:response>"
}
private actor AccountScriptTransport: BoundedHTTPTransport {
    private var replies: [BoundedHTTPResponse]
    private var requests: [BoundedHTTPRequest] = []
    private let gate: Bool
    private var entered = false
    private var enteredWaiter: CheckedContinuation<Void, Never>?
    private var releaseWaiter: CheckedContinuation<Void, Never>?
    private var replyBarrier: (index: Int, action: @Sendable () async throws -> Void)?
    init(_ replies: [BoundedHTTPResponse], gate: Bool = false) { self.replies = replies; self.gate = gate }
    func send(_ request: BoundedHTTPRequest) async throws -> BoundedHTTPResponse {
        requests.append(request)
        if gate && requests.count == 1 {
            entered = true; enteredWaiter?.resume(); enteredWaiter = nil
            await withCheckedContinuation { releaseWaiter = $0 }
        }
        if let replyBarrier = replyBarrier, replyBarrier.index == requests.count {
            self.replyBarrier = nil
            try await replyBarrier.action()
        }
        guard !replies.isEmpty else { throw DAVError.invalidResponse }
        return replies.removeFirst()
    }
    func waitUntilEntered() async {
        if !entered { await withCheckedContinuation { enteredWaiter = $0 } }
    }
    func release() { releaseWaiter?.resume(); releaseWaiter = nil }
    func requestCount() -> Int { requests.count }
    func lastRequest() -> BoundedHTTPRequest? { requests.last }
    func enqueue(_ responses: [BoundedHTTPResponse]) { replies.append(contentsOf: responses) }
    func beforeReply(_ index: Int, _ action: @escaping @Sendable () async throws -> Void) { replyBarrier = (index, action) }
}

private actor AccountFolderPicker {
    let url: URL?
    private(set) var calls = 0
    init(_ url: URL?) { self.url = url }
    func select() -> URL? { calls += 1; return url }
}

final class DAVAccountServiceTests: XCTestCase {
    func testNativeGUIAccountCommandsRequireCurrentRevisionAndTypedFields() throws {
        let revision = String(repeating: "a", count: 64)
        var save: [String: Any] = ["cmd": "baum_briefkasten_speichern", "kontoArt": "nextcloud",
            "davAktiv": true, "briefkastenAktiv": false, "url": "https://cloud.example.test", "benutzer": "fixture-user",
            "anwendungskennwort": "fixture-only", "kennwortLoeschen": false, "expectedRevision": revision]
        XCTAssertNoThrow(try Request(Document.encode(save)))
        save.removeValue(forKey: "expectedRevision")
        XCTAssertThrowsError(try Request(Document.encode(save)))
        save["expectedRevision"] = revision; save["davAktiv"] = 1
        XCTAssertThrowsError(try Request(Document.encode(save)))
        save["davAktiv"] = true; save["pfad"] = "/unselected-config.json"
        XCTAssertThrowsError(try Request(Document.encode(save)))
        XCTAssertNoThrow(try Request(Document.encode(["cmd": "baum_briefkasten_pruefen", "expectedRevision": revision])))
        XCTAssertThrowsError(try Request(Document.encode(["cmd": "baum_dav_pruefen", "expectedRevision": revision])))
        XCTAssertNoThrow(try Request(Document.encode(["cmd": "baum_dav_pruefen", "expectedRevision": revision, "requestId": "fixture-request"])))
    }

    func testNativeFileFolderBridgeAcceptsOnlyScopedFolderActions() throws {
        let revision = String(repeating: "a", count: 64)
        var select: [String: Any] = ["cmd": "dav_originale_freigabe", "requestId": "fixture", "expectedRevision": revision,
            "expectedFolderRevision": NSNull(), "lane": "photo_download", "action": "select", "remote": ["Bilder", "2026"]]
        XCTAssertNoThrow(try Request(Document.encode(select)))
        for field in ["path", "endpoint", "password", "delete"] {
            var invalid = select
            invalid[field] = "fixture"
            XCTAssertThrowsError(try Request(Document.encode(invalid)), field)
        }
        let invalidFolders: [[Any]] = [[".."], ["a/b"], [true], ["https://cloud.example/files"]]
        for invalid in invalidFolders {
            select["remote"] = invalid
            XCTAssertThrowsError(try Request(Document.encode(select)))
        }
        select["remote"] = [String]()
        XCTAssertNoThrow(try Request(Document.encode(select)))
        select["action"] = "revoke"
        XCTAssertThrowsError(try Request(Document.encode(select)))
        select.removeValue(forKey: "remote")
        XCTAssertThrowsError(try Request(Document.encode(select)))
        select["expectedFolderRevision"] = UUID().uuidString
        XCTAssertNoThrow(try Request(Document.encode(select)))
        select["lane"] = "photos"
        XCTAssertThrowsError(try Request(Document.encode(select)))
        select["lane"] = "photo_upload"
        select["action"] = "deletions"
        XCTAssertThrowsError(try Request(Document.encode(select)))
        for invalid in [0, 1, "true"] as [Any] {
            select["applyDeletions"] = invalid
            XCTAssertThrowsError(try Request(Document.encode(select)))
        }
        for allowed in [true, false] {
            select["applyDeletions"] = allowed
            let request = try Request(Document.encode(select))
            XCTAssertEqual(request.fields["applyDeletions"] as? Bool, allowed)
        }
        for field in ["path", "endpoint", "password", "remote"] {
            var invalid = select
            invalid[field] = field == "remote" ? ["Photos"] as Any : "fixture" as Any
            XCTAssertThrowsError(try Request(Document.encode(invalid)), field)
        }
        select["expectedFolderRevision"] = NSNull()
        XCTAssertThrowsError(try Request(Document.encode(select)))
    }

    private func configuration(server: String = "https://cloud.example/nextcloud", user: String = "person", active: Bool = true) throws -> DAVAccountConfiguration {
        try DAVAccountConfiguration(davAktiv: active, server: server, benutzer: user)
    }
    private func expect(_ expected: DAVAccountError, action: () async throws -> Void, file: StaticString = #filePath, line: UInt = #line) async {
        do { try await action(); XCTFail("Expected account error", file: file, line: line) }
        catch let error as DAVAccountError { XCTAssertEqual(error, expected, file: file, line: line) }
        catch { XCTFail("Unexpected error type: \(type(of: error))", file: file, line: line) }
    }
    private func discoveryReplies() -> [BoundedHTTPResponse] {
        [accountXML(accountRow("/.well-known/caldav", "<c:calendar-home-set><d:href>/calendars/person/</d:href></c:calendar-home-set>")),
         accountXML(accountRow("/calendars/person/personal/", "<d:resourcetype><c:calendar/></d:resourcetype><d:displayname>Personal</d:displayname>")),
         accountXML(accountRow("/.well-known/carddav", "<a:addressbook-home-set><d:href>/addressbooks/person/</d:href></a:addressbook-home-set>")),
         accountXML(accountRow("/addressbooks/person/contacts/", "<d:resourcetype><a:addressbook/></d:resourcetype><d:displayname>Contacts</d:displayname>"))]
    }

    private func unavailableServices(_ type: DAVAccountType) -> [BoundedHTTPResponse] {
        Array(repeating: BoundedHTTPResponse(status: 404), count: type == .nextcloud ? 6 : 4)
    }

    func testConnectionRecognizesOnlyTheConfiguredFileCollection() async throws {
        let collection = "<d:resourcetype><d:collection/></d:resourcetype>"
        let roots: [(DAVAccountType, String)] = [
            (.nextcloud, "/nextcloud/remote.php/dav/files/file%20owner/"), (.genericDAV, "/nextcloud/")
        ]
        for (type, path) in roots {
            let config = try DAVAccountConfiguration(kontoArt: type, davAktiv: true, server: "https://cloud.example/nextcloud", benutzer: "file owner")
            let store = AccountMemoryConfiguration(), credentials = AccountMemoryCredentials()
            store.value = config
            credentials.items[try config.identity.storageKey] = "fixture-secret"
            let transport = AccountScriptTransport(unavailableServices(type) + [accountXML(accountRow(path, collection))])
            let service = DAVAccountService(configuration: store, credentials: credentials, transport: transport)
            let before = await service.status()
            let result = try await service.discover(expectedRevision: XCTUnwrap(before.revision))
            XCTAssertTrue(result.reachable); XCTAssertFalse(result.partial)
            XCTAssertEqual(result.status.errorCode, "none")
            XCTAssertEqual(result.status.revision, before.revision)
            XCTAssertTrue(result.status.calendars.isEmpty && result.status.addressBooks.isEmpty)
            let count = await transport.requestCount()
            let last = await transport.lastRequest()
            XCTAssertEqual(count, unavailableServices(type).count + 1)
            XCTAssertEqual(last?.url.absoluteString, "https://cloud.example" + path)
            XCTAssertEqual(last?.method, "PROPFIND")
            XCTAssertEqual(last?.headers["Depth"], "0")
        }
    }

    func testFileRootRejectsRedirectsWrongResourcesAndChangedAccounts() async throws {
        let type: DAVAccountType = .genericDAV
        let config = try DAVAccountConfiguration(kontoArt: type, davAktiv: true, server: "https://cloud.example/nextcloud", benutzer: "person")
        let store = AccountMemoryConfiguration(), credentials = AccountMemoryCredentials()
        store.value = config
        credentials.items[try config.identity.storageKey] = "fixture-secret"
        let collection = "<d:resourcetype><d:collection/></d:resourcetype>"
        let valid = accountRow("/nextcloud/", collection)
        let rejected = [
            BoundedHTTPResponse(status: 200, body: accountXML(valid).body),
            BoundedHTTPResponse(status: 307, headers: ["Location": "/different/"]),
            accountXML(accountRow("/different/", collection)),
            accountXML(accountRow("https://other.example/nextcloud/", collection)),
            accountXML(accountRow("/nextcloud/", "<d:resourcetype/>")),
            accountXML(valid + accountRow("/different/", collection)),
            accountXML(valid.replacingOccurrences(of: "</d:href>", with: "</d:href><d:href>/different/</d:href>")),
            accountXML(accountRow("/nextcloud/", collection + collection))
        ]
        for response in rejected {
            let transport = AccountScriptTransport(unavailableServices(type) + [response])
            let service = DAVAccountService(configuration: store, credentials: credentials, transport: transport)
            let before = await service.status()
            let result = try await service.discover(expectedRevision: XCTUnwrap(before.revision))
            let count = await transport.requestCount()
            XCTAssertFalse(result.reachable)
            XCTAssertEqual(count, 5)
        }
        let transport = AccountScriptTransport(unavailableServices(type) + [accountXML(valid)])
        let service = DAVAccountService(configuration: store, credentials: credentials, transport: transport)
        let before = await service.status()
        let revision = try XCTUnwrap(before.revision)
        await transport.beforeReply(5) {
            let replacement = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://other.example", benutzer: "person")
            _ = try await service.save(expectedRevision: revision, configuration: replacement, applicationPassword: "replacement-secret")
        }
        await expect(.conflict) { _ = try await service.discover(expectedRevision: revision) }
        let current = await service.status()
        XCTAssertFalse(current.connectivityChecked)
    }

    func testSelectedFileCollectionUsesOnlyTheSavedAccount() async throws {
        let paths: [(DAVAccountType, String)] = [
            (.nextcloud, "/nextcloud/remote.php/dav/files/file%20owner/Photos/K%C3%B6ln/"),
            (.genericDAV, "/nextcloud/Photos/K%C3%B6ln/")
        ]
        let collection = "<d:resourcetype><d:collection/></d:resourcetype>"
        for (type, path) in paths {
            let config = try DAVAccountConfiguration(kontoArt: type, davAktiv: true, server: "https://cloud.example/nextcloud", benutzer: "file owner")
            let store = AccountMemoryConfiguration(), credentials = AccountMemoryCredentials()
            store.value = config
            credentials.items[try config.identity.storageKey] = "fixture-secret"
            let transport = AccountScriptTransport([accountXML(accountRow(String(path.dropLast()), collection))])
            let service = DAVAccountService(configuration: store, credentials: credentials, transport: transport)
            let initial = await service.status()
            let revision = try XCTUnwrap(initial.revision)
            let selection = ["Photos", "Köln"]
            await expect(.conflict) { try await service.verifyFileCollection(selection, expectedRevision: "stale") }
            for invalid in [["Photos", ".."], ["https://other.example/"], ["Photos", ""]] {
                do {
                    try await service.verifyFileCollection(invalid, expectedRevision: revision)
                    XCTFail("Accepted invalid account-relative components")
                } catch let error as DAVError {
                    XCTAssertEqual(error, .resourceScopeRejected)
                }
            }
            try await service.verifyFileCollection(selection, expectedRevision: revision)
            let request = await transport.lastRequest()
            let count = await transport.requestCount()
            let current = await service.status()
            XCTAssertEqual(count, 1)
            XCTAssertEqual(request?.url.absoluteString, "https://cloud.example" + path)
            XCTAssertEqual(request?.method, "PROPFIND")
            XCTAssertEqual(request?.headers["Depth"], "0")
            XCTAssertEqual(current.revision, revision)
            XCTAssertFalse(current.connectivityChecked)
        }
    }

    func testSelectedFileCollectionRejectsAliasedRepliesAndLateAccountChanges() async throws {
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/nextcloud", benutzer: "person")
        let store = AccountMemoryConfiguration(), credentials = AccountMemoryCredentials()
        store.value = config
        credentials.items[try config.identity.storageKey] = "fixture-secret"
        let selection = ["Photos", "Köln"]
        let path = "/nextcloud/Photos/K%C3%B6ln/"
        let collection = "<d:resourcetype><d:collection/></d:resourcetype>"
        let valid = accountRow(path, collection)
        let rejected = [
            BoundedHTTPResponse(status: 307, headers: ["Location": path]),
            accountXML(accountRow("/nextcloud/Photos/Ko%CC%88ln/", collection)),
            accountXML(accountRow("/nextcloud/Photos/%2E%2E/Photos/K%C3%B6ln/", collection)),
            accountXML(accountRow("https://other.example" + path, collection)),
            accountXML(accountRow(path, "<d:resourcetype/>")),
            accountXML(valid + accountRow(path + "child/", collection))
        ]
        for response in rejected {
            let transport = AccountScriptTransport([response])
            let service = DAVAccountService(configuration: store, credentials: credentials, transport: transport)
            let initial = await service.status()
            do {
                try await service.verifyFileCollection(selection, expectedRevision: XCTUnwrap(initial.revision))
                XCTFail("Accepted a different or ambiguous file collection")
            } catch is DAVError {}
            let count = await transport.requestCount()
            XCTAssertEqual(count, 1)
        }

        let transport = AccountScriptTransport([accountXML(valid)])
        let service = DAVAccountService(configuration: store, credentials: credentials, transport: transport)
        let initial = await service.status()
        let revision = try XCTUnwrap(initial.revision)
        await transport.beforeReply(1) {
            let replacement = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://other.example", benutzer: "person")
            _ = try await service.save(expectedRevision: revision, configuration: replacement, applicationPassword: "replacement-secret")
        }
        await expect(.conflict) { try await service.verifyFileCollection(selection, expectedRevision: revision) }
        let count = await transport.requestCount()
        XCTAssertEqual(count, 1)
    }

    private func localFolderFixture() throws -> URL {
        // Foundation can shorten /private/var back to /var after resolving.
        // The positive fixture needs the actual alias-free Darwin path.
        let canonical = try XCTUnwrap(realpath(FileManager.default.temporaryDirectory.path, nil))
        defer { free(canonical) }
        let directory = URL(fileURLWithPath: String(cString: canonical), isDirectory: true)
            .appendingPathComponent("dav-folder-" + UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        addTeardownBlock { try? FileManager.default.removeItem(at: directory) }
        return directory
    }

    func testNativeFileFolderPickerFollowsVerifiedRemoteSelectionOnce() async throws {
        let store = AccountMemoryConfiguration(), credentials = AccountMemoryCredentials()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        store.value = config
        credentials.items[try config.identity.storageKey] = "fixture-secret"
        let collection = "<d:resourcetype><d:collection/></d:resourcetype>"
        let folder = accountXML(accountRow("/files/Photos/", collection))
        let transport = AccountScriptTransport([accountXML(accountRow("/files/Other/", collection)), folder, folder])
        let service = DAVAccountService(configuration: store, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: store.revisionNamespace)
        let session = try service.captureBookSession()
        let status = await service.status()
        let revision = try XCTUnwrap(status.revision)
        let picker = AccountFolderPicker(try localFolderFixture())
        await expect(.conflict) {
            _ = try await service.prepareFileFolderSelection(["Photos"], direction: .photoUpload, expectedRevision: "stale",
                bookSession: session, select: { await picker.select() })
        }
        let staleRequests = await transport.requestCount(), stalePicks = await picker.calls
        XCTAssertEqual(staleRequests, 0)
        XCTAssertEqual(stalePicks, 0)

        do {
            _ = try await service.prepareFileFolderSelection(["Photos"], direction: .photoUpload, expectedRevision: revision,
                bookSession: session, select: { await picker.select() })
            XCTFail("An unrelated server folder opened the native picker")
        } catch let error as DAVError {
            XCTAssertEqual(error, .invalidResponse)
        }
        let rejectedPicks = await picker.calls
        XCTAssertEqual(rejectedPicks, 0)

        let chosen = try await service.prepareFileFolderSelection(["Photos"], direction: .photoUpload, expectedRevision: revision,
            bookSession: session, select: {
                let requests = await transport.requestCount()
                XCTAssertEqual(requests, 2)
                return await picker.select()
            })
        let prepared = try XCTUnwrap(chosen)
        XCTAssertEqual(prepared.direction, .photoUpload)
        XCTAssertEqual(prepared.remoteComponents, ["Photos"])
        XCTAssertEqual(prepared.accountRevision, revision)
        XCTAssertEqual(prepared.bookSession, session)
        XCTAssertNoThrow(try prepared.localFolder.validate())
        let picks = await picker.calls
        XCTAssertEqual(picks, 1)

        let canceled = AccountFolderPicker(nil)
        let none = try await service.prepareFileFolderSelection(["Photos"], direction: .photoDownload, expectedRevision: revision,
            bookSession: session, select: { await canceled.select() })
        XCTAssertNil(none)
        let canceledPicks = await canceled.calls
        XCTAssertEqual(canceledPicks, 1)
    }

    func testNativeFileFolderPickerRejectsChangesDuringSelection() async throws {
        for closeBook in [false, true] {
            let store = AccountMemoryConfiguration(), credentials = AccountMemoryCredentials()
            let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
            store.value = config
            credentials.items[try config.identity.storageKey] = "fixture-secret"
            let folder = accountXML(accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>"))
            let transport = AccountScriptTransport([folder])
            let service = DAVAccountService(configuration: store, credentials: credentials, transport: transport)
            try await fixtureAdmitBook(service, namespace: store.revisionNamespace)
            let session = try service.captureBookSession()
            let status = await service.status()
            let revision = try XCTUnwrap(status.revision)
            let picker = AccountFolderPicker(try localFolderFixture())
            do {
                _ = try await service.prepareFileFolderSelection(["Photos"], direction: .videoDownload, expectedRevision: revision,
                    bookSession: session, select: {
                        if closeBook { service.invalidateBookAdmission() }
                        else {
                            let replacement = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true,
                                server: "https://other.example/files", benutzer: "person")
                            _ = try await service.save(expectedRevision: revision, configuration: replacement, applicationPassword: "replacement-secret")
                        }
                        return await picker.select()
                    })
                XCTFail("An expired picker result became native setup proof")
            } catch {
                if closeBook { XCTAssertEqual(error as? DAVAccountLeaseError, .bookAdmissionClosed) }
                else { XCTAssertEqual(error as? DAVAccountError, .conflict) }
            }
            let picks = await picker.calls
            XCTAssertEqual(picks, 1)
        }
    }

    func testNativeFileFolderWitnessRejectsAliasesReplacementAndWrongRights() throws {
        let root = try localFolderFixture()
        let folder = root.appendingPathComponent("chosen", isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o500])

        do {
            try FileManager.default.setAttributes([.posixPermissions: 0o100], ofItemAtPath: root.path)
            defer { try? FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: root.path) }
            let list = open(root.path, O_RDONLY | O_DIRECTORY | O_CLOEXEC)
            let failure = errno
            if list >= 0 { close(list) }
            XCTAssertEqual(list, -1)
            XCTAssertEqual(failure, EACCES)
            let traversed = try DAVFileLocalFolder(selectedURL: folder, direction: .photoUpload)
            XCTAssertNoThrow(try traversed.validate())
        }

        let upload = try DAVFileLocalFolder(selectedURL: folder, direction: .photoUpload)
        XCTAssertNoThrow(try upload.validate())
        for direction in [DAVFileFolderDirection.photoDownload, .videoDownload] {
            XCTAssertThrowsError(try DAVFileLocalFolder(selectedURL: folder, direction: direction)) {
                XCTAssertEqual($0 as? DAVFileFolderError, .insufficientAccess)
            }
        }
        try FileManager.default.setAttributes([.posixPermissions: 0o700], ofItemAtPath: folder.path)
        let download = try DAVFileLocalFolder(selectedURL: folder, direction: .videoDownload)
        let retained = root.appendingPathComponent("retained", isDirectory: true)
        try FileManager.default.moveItem(at: folder, to: retained)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        XCTAssertThrowsError(try download.validate()) { XCTAssertEqual($0 as? DAVFileFolderError, .directoryChanged) }

        let alias = root.appendingPathComponent("alias", isDirectory: true)
        try FileManager.default.createSymbolicLink(at: alias, withDestinationURL: root)
        XCTAssertThrowsError(try DAVFileLocalFolder(selectedURL: alias.appendingPathComponent("retained"), direction: .videoUpload)) {
            XCTAssertEqual($0 as? DAVFileFolderError, .unsafeDirectory)
        }
    }

    private func isolatedFolderKeychain() throws -> SecKeychain {
        let path = try localFolderFixture().appendingPathComponent("file-folders.keychain-db").path
        let password = Array("temporary-native-file-folder-fixture".utf8)
        var storage: SecKeychain?
        let result = path.withCString { path in
            password.withUnsafeBytes { bytes in
                SecKeychainCreate(path, UInt32(bytes.count), bytes.baseAddress, false, nil, &storage)
            }
        }
        XCTAssertEqual(result, errSecSuccess)
        let keychain = try XCTUnwrap(storage)
        addTeardownBlock { _ = SecKeychainDelete(keychain) }
        return keychain
    }

    func testNativeFileFolderGrantsReopenIndependentlyAndBindTheActualCredential() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let keychainService = "test.file-folders." + UUID().uuidString
        let folders = DAVFileFolderGrantStore(operations: operations, service: keychainService)
        let store = AccountMemoryConfiguration()
        let credentialService = "test.file-folder-credentials." + UUID().uuidString
        let credentials = KeychainDAVCredentialStore(operations: operations, service: credentialService)
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        store.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let reply = accountXML(accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>"))
        let transport = AccountScriptTransport(Array(repeating: reply, count: 6))
        let service = DAVAccountService(configuration: store, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: store.revisionNamespace)
        let ticket = try service.captureBookSession()
        let before = await service.status()
        let revision = try XCTUnwrap(before.revision)
        let picker = AccountFolderPicker(try localFolderFixture())

        for direction in DAVFileFolderDirection.allCases {
            let current = try await service.fileFolderStatus(direction, folders: folders, bookSession: ticket)
            XCTAssertNil(current.revision)
            XCTAssertFalse(current.configured)
            let slot = DAVFileFolderGrantStore.identity(namespace: store.revisionNamespace, direction: direction)
            let (result, _) = operations.copy([kSecClass as String: kSecClassGenericPassword,
                kSecAttrService as String: keychainService, kSecAttrAccount as String: slot, kSecReturnData as String: true])
            XCTAssertEqual(result, errSecItemNotFound)
        }
        let canceled = try await service.chooseAndSaveFileFolder(["Photos"], direction: .videoUpload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { nil })
        XCTAssertNil(canceled)
        let untouched = try await service.fileFolderStatus(.videoUpload, folders: folders, bookSession: ticket)
        XCTAssertNil(untouched.revision)

        let upload = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let download = try await service.chooseAndSaveFileFolder(["Photos"], direction: .videoDownload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let savedUpload = try XCTUnwrap(upload)
        let savedDownload = try XCTUnwrap(download)
        XCTAssertTrue(savedUpload.configured && savedUpload.folderAvailable && savedDownload.configured && savedDownload.folderAvailable)
        XCTAssertFalse(savedUpload.applyDeletions)
        XCTAssertFalse(savedDownload.applyDeletions)
        XCTAssertNotEqual(savedUpload.grantID, savedDownload.grantID)
        let repeatUpload = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: savedUpload.revision, bookSession: ticket, folders: folders, select: { await picker.select() })
        XCTAssertEqual(repeatUpload, savedUpload)
        let savedEditor = try XCTUnwrap(savedUpload.revision)
        let allowed = try await service.setFileFolderApplyDeletions(true, direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: savedEditor, bookSession: ticket, folders: folders)
        XCTAssertTrue(allowed.applyDeletions)
        XCTAssertEqual(allowed.grantID, savedUpload.grantID)
        XCTAssertNotEqual(allowed.revision, savedEditor)
        do {
            _ = try await service.setFileFolderApplyDeletions(false, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: savedEditor, bookSession: ticket, folders: folders)
            XCTFail("An older editor removed the current deletion consent")
        } catch { XCTAssertEqual(error as? DAVFileFolderGrantError, .staleEditor) }

        let reopened = DAVAccountService(configuration: store, credentials: credentials, transport: transport)
        let reopenedFolders = DAVFileFolderGrantStore(operations: operations, service: keychainService)
        try await fixtureAdmitBook(reopened, namespace: store.revisionNamespace)
        let reopenedTicket = try reopened.captureBookSession()
        let current = await reopened.status()
        let reopenedRevision = try XCTUnwrap(current.revision)
        XCTAssertNotEqual(reopenedRevision, revision)
        let reopenedUpload = try await reopened.fileFolderStatus(.photoUpload, folders: reopenedFolders, bookSession: reopenedTicket)
        let reopenedDownload = try await reopened.fileFolderStatus(.videoDownload, folders: reopenedFolders, bookSession: reopenedTicket)
        XCTAssertEqual(reopenedUpload, allowed)
        XCTAssertEqual(reopenedDownload, savedDownload)

        let newPath = try localFolderFixture()
        let newPicker = AccountFolderPicker(newPath)
        let changedFolder = try await reopened.chooseAndSaveFileFolder(["Photos"], direction: .photoUpload, expectedRevision: reopenedRevision,
            expectedFolderRevision: allowed.revision, bookSession: reopenedTicket, folders: reopenedFolders, select: { await newPicker.select() })
        let replacement = try XCTUnwrap(changedFolder)
        XCTAssertFalse(replacement.applyDeletions)
        XCTAssertNotEqual(replacement.grantID, allowed.grantID)
        let newAllowed = try await reopened.setFileFolderApplyDeletions(true, direction: .photoUpload, expectedRevision: reopenedRevision,
            expectedFolderRevision: XCTUnwrap(replacement.revision), bookSession: reopenedTicket, folders: reopenedFolders)
        let moved = newPath.deletingLastPathComponent().appendingPathComponent("moved-\(UUID())")
        try FileManager.default.moveItem(at: newPath, to: moved)
        defer { try? FileManager.default.removeItem(at: moved) }
        let disabled = try await reopened.setFileFolderApplyDeletions(false, direction: .photoUpload, expectedRevision: reopenedRevision,
            expectedFolderRevision: XCTUnwrap(newAllowed.revision), bookSession: reopenedTicket, folders: reopenedFolders)
        XCTAssertFalse(disabled.applyDeletions)
        XCTAssertFalse(disabled.folderAvailable)
        XCTAssertEqual(disabled.grantID, replacement.grantID)
        let previousEditor = try XCTUnwrap(disabled.revision)
        do {
            _ = try await reopened.chooseAndSaveFileFolder(["Photos"], direction: .photoUpload, expectedRevision: reopenedRevision,
                expectedFolderRevision: previousEditor, bookSession: reopenedTicket, folders: reopenedFolders, select: {
                    _ = try await reopened.revokeFileFolder(.photoUpload, expectedRevision: reopenedRevision,
                        expectedFolderRevision: previousEditor, bookSession: reopenedTicket, folders: reopenedFolders)
                    return await picker.select()
                })
            XCTFail("An older chooser revived a revoked grant")
        } catch let error as DAVFileFolderGrantError {
            XCTAssertEqual(error, .staleEditor)
        }
        let revoked = try await reopened.fileFolderStatus(.photoUpload, folders: reopenedFolders, bookSession: reopenedTicket)
        let independent = try await reopened.fileFolderStatus(.videoDownload, folders: reopenedFolders, bookSession: reopenedTicket)
        XCTAssertFalse(revoked.configured)
        XCTAssertNotEqual(revoked.revision, previousEditor)
        XCTAssertEqual(independent, savedDownload)

        let changed = try await reopened.save(expectedRevision: reopenedRevision, configuration: config, applicationPassword: "changed-fixture-secret")
        let staleCredential = try await reopened.fileFolderStatus(.videoDownload, folders: reopenedFolders, bookSession: reopenedTicket)
        XCTAssertFalse(staleCredential.configured)
        XCTAssertFalse(staleCredential.folderAvailable)
        XCTAssertEqual(staleCredential.revision, savedDownload.revision)
        XCTAssertNil(staleCredential.grantID)

        _ = try await reopened.save(expectedRevision: XCTUnwrap(changed.revision), configuration: config, applicationPassword: "fixture-secret")
        let restoredCredentials = KeychainDAVCredentialStore(operations: operations, service: credentialService)
        let restarted = DAVAccountService(configuration: store, credentials: restoredCredentials, transport: transport)
        try await fixtureAdmitBook(restarted, namespace: store.revisionNamespace)
        let restartedTicket = try restarted.captureBookSession()
        let restartedFolders = DAVFileFolderGrantStore(operations: operations, service: keychainService)
        XCTAssertEqual(try restoredCredentials.read(for: config.identity), "fixture-secret")
        let stillDenied = try await restarted.fileFolderStatus(.videoDownload, folders: restartedFolders, bookSession: restartedTicket)
        XCTAssertEqual(stillDenied, staleCredential, "Restoring the old password must not restore its grants")

        let corruptSlot = DAVFileFolderGrantStore.identity(namespace: store.revisionNamespace, direction: .photoUpload)
        let query: [String: Any] = [kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: keychainService, kSecAttrAccount as String: corruptSlot]
        XCTAssertEqual(operations.update(query, attributes: [kSecValueData as String: Data([0xff])]), errSecSuccess)
        do {
            _ = try await reopened.fileFolderStatus(.photoUpload, folders: reopenedFolders, bookSession: reopenedTicket)
            XCTFail("Corrupt slot appeared usable or empty")
        } catch let error as DAVFileFolderGrantError {
            XCTAssertEqual(error, .corruptRecord)
        }
        let stillIndependent = try await reopened.fileFolderStatus(.videoDownload, folders: reopenedFolders, bookSession: reopenedTicket)
        XCTAssertEqual(stillIndependent, staleCredential)
    }

    func testNativeFileFolderKeychainUpdateMatchesTheStoredEditorRevision() throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let query: [String: Any] = [kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: "test.file-folder-cas." + UUID().uuidString,
            kSecAttrAccount as String: "fixture-slot", kSecAttrSynchronizable as String: false,
            kSecUseAuthenticationUI as String: kSecUseAuthenticationUIFail]
        let old = Data("old-editor".utf8), current = Data("current-editor".utf8)
        var first = query
        first[kSecAttrGeneric as String] = old
        first[kSecValueData as String] = Data("first".utf8)
        XCTAssertEqual(operations.add(first), errSecSuccess)
        var stale = query
        stale[kSecAttrGeneric as String] = old
        let kept = Data("current-value".utf8)
        XCTAssertEqual(operations.update(stale, attributes: [kSecAttrGeneric as String: current, kSecValueData as String: kept]), errSecSuccess)
        XCTAssertEqual(operations.update(stale, attributes: [kSecValueData as String: Data("foreign".utf8)]), errSecItemNotFound)
        var readback = query
        readback[kSecAttrGeneric as String] = current
        readback[kSecReturnData as String] = true
        let (result, data) = operations.copy(readback)
        XCTAssertEqual(result, errSecSuccess)
        XCTAssertEqual(data, kept)
    }

    func testNativeFileFolderRevokedDuringServerProofNeverOpensPicker() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let reply = accountXML(accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>"))
        let transport = AccountScriptTransport([reply, reply])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let account = await service.status()
        let revision = try XCTUnwrap(account.revision)
        let picker = AccountFolderPicker(try localFolderFixture())
        let selected = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let editor = try XCTUnwrap(selected?.revision)
        await transport.beforeReply(2) {
            _ = try await service.revokeFileFolder(.photoUpload, expectedRevision: revision, expectedFolderRevision: editor,
                bookSession: ticket, folders: folders)
        }
        do {
            _ = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, select: { await picker.select() })
            XCTFail("An expired editor opened a second picker")
        } catch {
            XCTAssertEqual(error as? DAVFileFolderGrantError, .staleEditor)
        }
        let calls = await picker.calls
        let statuses = try await service.fileFolderStatuses(expectedRevision: revision, bookSession: ticket, folders: folders)
        XCTAssertEqual(calls, 1)
        XCTAssertEqual(statuses.count, 4)
        XCTAssertEqual(statuses[.photoUpload]?.configured, false)
        XCTAssertNotEqual(statuses[.photoUpload]?.revision, editor)
    }

    func testNativeFileDownloadListingRequiresCurrentGrantBeforeAndAfterDAV() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let collection = accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let photos = accountXML(collection + accountRow("/files/Photos/photo.jpg", "<d:resourcetype/><d:getcontentlength>1</d:getcontentlength>"))
        let transport = AccountScriptTransport([accountXML(collection), photos, photos])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let account = await service.status()
        let revision = try XCTUnwrap(account.revision)
        let picker = AccountFolderPicker(try localFolderFixture())
        let selected = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoDownload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let editor = try XCTUnwrap(selected?.revision)
        for direction in [DAVFileFolderDirection.photoDownload, .videoDownload, .photoUpload] {
            do {
                _ = try await service.listFileDownloadOriginals(direction, expectedRevision: revision,
                    expectedFolderRevision: direction == .photoDownload ? UUID() : editor, bookSession: ticket, folders: folders)
                XCTFail("Unbound or wrong-direction request succeeded: \(direction)")
            } catch {
                if direction == .photoUpload { XCTAssertEqual(error as? DAVError, .resourceScopeRejected) }
                else { XCTAssertEqual(error as? DAVFileFolderGrantError, .staleEditor) }
            }
        }
        let admitted = await transport.requestCount()
        XCTAssertEqual(admitted, 1)
        let originals = try await service.listFileDownloadOriginals(.photoDownload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders)
        XCTAssertEqual(originals.map(\.name), ["photo.jpg"])
        await transport.beforeReply(3) {
            _ = try await service.revokeFileFolder(.photoDownload, expectedRevision: revision, expectedFolderRevision: editor,
                bookSession: ticket, folders: folders)
        }
        do {
            _ = try await service.listFileDownloadOriginals(.photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders)
            XCTFail("Revocation during the response still exposed its members")
        } catch {
            XCTAssertEqual(error as? DAVFileFolderGrantError, .staleEditor)
        }
    }

    func testNativeFileDownloadHEADDropsProofWhenGrantIsRevoked() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let collection = accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let original = accountRow("/files/Photos/photo.jpg", "<d:resourcetype/><d:getcontentlength>4294967297</d:getcontentlength><d:getetag>\"photo-1\"</d:getetag>")
        let head = BoundedHTTPResponse(status: 200, headers: ["Content-Length": "4294967297", "ETag": "\"photo-1\""])
        let transport = AccountScriptTransport([accountXML(collection), accountXML(collection + original), head, head])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let account = await service.status()
        let revision = try XCTUnwrap(account.revision)
        let picker = AccountFolderPicker(try localFolderFixture())
        let selected = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoDownload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let editor = try XCTUnwrap(selected?.revision)
        let originals = try await service.listFileDownloadOriginals(.photoDownload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders)
        let candidate = try XCTUnwrap(originals.first)
        try await service.confirmFileDownloadVersion(candidate, direction: .photoDownload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders)
        await transport.beforeReply(4) {
            _ = try await service.revokeFileFolder(.photoDownload, expectedRevision: revision, expectedFolderRevision: editor,
                bookSession: ticket, folders: folders)
        }
        do {
            try await service.confirmFileDownloadVersion(candidate, direction: .photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders)
            XCTFail("HEAD after revocation conferred continuation authority")
        } catch {
            XCTAssertEqual(error as? DAVFileFolderGrantError, .staleEditor)
        }
        let lastRequest = await transport.lastRequest()
        XCTAssertEqual(lastRequest?.method, "HEAD")
        XCTAssertEqual(lastRequest?.headers["If-Match"], "\"photo-1\"")
    }

    func testNativeFileOriginalStreamDropsReceiptAndStopsDeliveringAfterRevocation() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let collection = accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let original = accountRow("/files/Photos/photo.jpg", "<d:resourcetype/><d:getcontentlength>6</d:getcontentlength><d:getetag>\"photo-1\"</d:getetag>")
        let transport = AccountScriptTransport([accountXML(collection), accountXML(collection + original)])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let account = await service.status()
        let revision = try XCTUnwrap(account.revision)
        let picker = AccountFolderPicker(try localFolderFixture())
        let selected = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoDownload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let editor = try XCTUnwrap(selected?.revision)
        let originals = try await service.listFileDownloadOriginals(.photoDownload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders)
        let candidate = try XCTUnwrap(originals.first)
        let stream = ScriptedDAVOriginalStream(response: .init(status: 200, headers: ["Content-Length": "6", "ETag": "\"photo-1\""]),
            blocks: [Data("abc".utf8), Data("def".utf8)]) { request in
            XCTAssertEqual(request.value(forHTTPHeaderField: "If-Match"), "\"photo-1\"")
            XCTAssertEqual(request.url, candidate.href)
        }
        var delivered = Data()
        do {
            _ = try await service.readFileDownloadOriginal(candidate, direction: .photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, stream: stream) { block in
                delivered.append(block)
                _ = try await service.revokeFileFolder(.photoDownload, expectedRevision: revision, expectedFolderRevision: editor,
                    bookSession: ticket, folders: folders)
            }
            XCTFail("A revoked grant produced a complete-read receipt")
        } catch {
            XCTAssertEqual(error as? DAVFileFolderGrantError, .staleEditor)
        }
        XCTAssertEqual(delivered, Data("abc".utf8))
    }

    func testNativeFileOriginalStageReopensAndReverifiesSealedBytes() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let stageService = "test.stage." + UUID().uuidString
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: stageService)
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let first = Data(repeating: 0x79, count: DAVFileOriginalStage.blockBytes)
        let tail = Data("private original fixture".utf8)
        let plain = first + tail
        let collection = accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let original = accountRow("/files/Photos/photo.jpg", "<d:resourcetype/><d:getcontentlength>\(plain.count)</d:getcontentlength><d:getetag>\"photo-1\"</d:getetag>")
        let transport = AccountScriptTransport([accountXML(collection), accountXML(collection + original)])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let account = await service.status()
        let revision = try XCTUnwrap(account.revision)
        let picker = AccountFolderPicker(try localFolderFixture())
        let selected = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoDownload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let editor = try XCTUnwrap(selected?.revision)
        let grant = try XCTUnwrap(selected?.grantID)
        let originals = try await service.listFileDownloadOriginals(.photoDownload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders)
        let candidate = try XCTUnwrap(originals.first)
        let stream = ScriptedDAVOriginalStream(response: .init(status: 200, headers: ["ETag": "\"photo-1\""]), blocks: [first, tail])
        let profile = try localFolderFixture()
        let id = UUID()
        let receipt = try await service.stageFileDownloadOriginal(candidate, direction: .photoDownload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: id, keys: keys, stream: stream)
        XCTAssertEqual(receipt, DAVFileOriginalRead(bytes: Int64(plain.count), sha256: Self.originalDigest(plain)))
        let root = profile.appendingPathComponent("DAVOriginal-" + id.uuidString)
        let block = root.appendingPathComponent("block-0.enc")
        let ciphertext = try Data(contentsOf: block)
        XCTAssertEqual(ciphertext.count, first.count + 28)
        XCTAssertFalse(ciphertext.starts(with: first.prefix(4096)))

        let scope = try DAVFileOriginalStageScope(profile: configuration.revisionNamespace, grant: grant, direction: .photoDownload, original: candidate)
        let reopenedKeys = KeychainDAVSyncJournalKeyStore(operations: operations, service: stageService)
        let reopened = try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: scope, create: false, keys: reopenedKeys)
        let readback = try await reopened.verifiedOriginal(requireCurrent: {})
        XCTAssertEqual(readback, receipt)
        XCTAssertThrowsError(try reopened.append(tail)) { XCTAssertEqual($0 as? DAVFileOriginalStageError, .held) }
        XCTAssertThrowsError(try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: scope, create: false, keys: keys)) {
            XCTAssertEqual($0 as? DAVFileOriginalStageError, .busy)
        }
        var damaged = ciphertext
        damaged[0] ^= 1
        try AtomicStore.write(damaged, to: block)
        do {
            _ = try await reopened.verifiedOriginal(requireCurrent: {})
            XCTFail("A damaged ciphertext was accepted on readback")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .corrupt) }
    }

    func testNativeFileOriginalStageHoldsUnfinishedBytesAndWrongScope() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let missingKeys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.absent." + UUID().uuidString)
        let id = UUID(), grant = UUID()
        let first = Data(repeating: 0x24, count: DAVFileOriginalStage.blockBytes), suffix = Data("tail".utf8)
        let whole = first + suffix
        let original = DAVFileDownloadOriginal(name: "photo.jpg", href: URL(string: "https://cloud.example/Photos/photo.jpg")!,
                                               size: Int64(whole.count), strongETag: "\"photo-1\"")
        let scope = try DAVFileOriginalStageScope(profile: "fixture", grant: grant, direction: .photoDownload, original: original)
        let wrong = try DAVFileOriginalStageScope(profile: "fixture", grant: UUID(), direction: .photoDownload, original: original)
        let profile = try localFolderFixture()
        let alias = try localFolderFixture().appendingPathComponent("profile-alias", isDirectory: true)
        try FileManager.default.createSymbolicLink(at: alias, withDestinationURL: profile)
        XCTAssertThrowsError(try DAVFileOriginalStage(profileDirectory: alias, id: id, scope: scope, create: true, keys: keys)) {
            XCTAssertEqual($0 as? DAVFileOriginalStageError, .unsafeStorage)
        }
        XCTAssertFalse(FileManager.default.fileExists(atPath: profile.appendingPathComponent("DAVOriginal-" + id.uuidString).path))
        var writer: DAVFileOriginalStage? = try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: scope, create: true, keys: keys)
        try XCTUnwrap(writer).append(first)
        try XCTUnwrap(writer).append(suffix)
        do {
            let wrongReceipt = DAVFileOriginalRead(bytes: Int64(whole.count), sha256: Self.originalDigest(Data()))
            try await XCTUnwrap(writer).complete(wrongReceipt, requireCurrent: {})
            XCTFail("A different network digest created a complete stage")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .digestMismatch) }
        writer = nil
        let folder = profile.appendingPathComponent("DAVOriginal-" + id.uuidString)
        let orphan = folder.appendingPathComponent("block-\(first.count).enc")
        let previousTail = try Data(contentsOf: orphan)
        XCTAssertThrowsError(try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: scope, create: false, keys: missingKeys)) {
            XCTAssertEqual($0 as? DAVSyncJournalError, .missingKey)
        }
        XCTAssertThrowsError(try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: wrong, create: false, keys: keys)) {
            XCTAssertEqual($0 as? DAVFileOriginalStageError, .corrupt)
        }
        let reopened = try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: scope, create: false, keys: keys)
        let prefix = try await reopened.durablePrefix(requireCurrent: {})
        XCTAssertEqual(prefix, DAVFileOriginalPrefix(bytes: Int64(first.count), sha256: Self.originalDigest(first)))
        do {
            _ = try await reopened.verifiedOriginal(requireCurrent: {})
            XCTFail("An unpublished tail was treated as a finished original")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .incomplete) }
        XCTAssertEqual(try Data(contentsOf: orphan), previousTail)
        let firstBlock = folder.appendingPathComponent("block-0.enc")
        var damaged = try Data(contentsOf: firstBlock)
        damaged[0] ^= 1
        try AtomicStore.write(damaged, to: firstBlock)
        do {
            _ = try await reopened.prepareContinuation(requireCurrent: {})
            XCTFail("A damaged prefix was accepted for continuation")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .corrupt) }
    }

    private struct FilePassStream: DAVFileOriginalTransport {
        let responseFor: (URLRequest) throws -> ScriptedDAVOriginalStream

        func stream(_ request: URLRequest, response: (BoundedHTTPResponse) async throws -> Void,
                    receive: (Data) async throws -> Void) async throws {
            try await responseFor(request).stream(request, response: response, receive: receive)
        }
    }

    func testNativeDownloadPassContinuesPastIndividualConflicts() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let photos = accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let videos = accountRow("/files/Videos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let outgoing = accountRow("/files/Outgoing/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let bytes = Data("exact source bytes".utf8)
        let foreign = Data("foreign local content".utf8)
        func item(_ path: String) -> String {
            accountRow("/files/" + path, "<d:resourcetype/><d:getcontentlength>\(bytes.count)</d:getcontentlength>")
        }
        let transport = AccountScriptTransport([accountXML(photos), accountXML(videos), accountXML(outgoing),
            accountXML(photos + item("Photos/occupied.jpg") + item("Photos/matched.jpg") + item("Photos/unavailable.jpg") + item("Photos/available.jpg")),
            accountXML(videos + item("Videos/available.mp4"))])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let status = await service.status()
        let revision = try XCTUnwrap(status.revision)
        let photoTarget = try localFolderFixture()
        let videoTarget = try localFolderFixture()
        let uploadSource = try localFolderFixture()
        let occupied = photoTarget.appendingPathComponent("occupied.jpg")
        try AtomicStore.write(foreign, to: occupied)
        try AtomicStore.write(bytes, to: photoTarget.appendingPathComponent("matched.jpg"))
        for (collection, direction, folder) in [("Photos", DAVFileFolderDirection.photoDownload, photoTarget),
                                                ("Videos", .videoDownload, videoTarget), ("Outgoing", .photoUpload, uploadSource)] {
            let picker = AccountFolderPicker(folder)
            _ = try await service.chooseAndSaveFileFolder([collection], direction: direction, expectedRevision: revision,
                expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        }
        let profile = try localFolderFixture()
        let names = DAVFileDownloadNameStore(operations: operations, service: "test.download-names." + UUID().uuidString)
        var reads: [String] = []
        let result = try await service.runFileDownloadPass(expectedRevision: revision, bookSession: ticket,
            folders: folders, profileDirectory: profile, names: names, keys: keys, stream: FilePassStream { request in
                XCTAssertEqual(request.httpMethod, "GET")
                let path = try XCTUnwrap(request.url?.path)
                reads.append(path)
                if path == "/files/Photos/unavailable.jpg" { throw DAVError.timeout }
                return ScriptedDAVOriginalStream(response: .init(status: 200), blocks: [bytes])
            })
        XCTAssertEqual(reads, ["/files/Photos/occupied.jpg", "/files/Photos/matched.jpg", "/files/Photos/unavailable.jpg",
                               "/files/Photos/available.jpg", "/files/Videos/available.mp4"])
        XCTAssertEqual(result, [.photoDownload: .init(published: 1, matched: 1, occupied: 1, held: 1), .videoDownload: .init(published: 1)])
        XCTAssertEqual(try Data(contentsOf: occupied), foreign)
        XCTAssertFalse(FileManager.default.fileExists(atPath: photoTarget.appendingPathComponent("unavailable.jpg").path))
        XCTAssertEqual(try Data(contentsOf: photoTarget.appendingPathComponent("available.jpg")), bytes)
        XCTAssertEqual(try Data(contentsOf: videoTarget.appendingPathComponent("available.mp4")), bytes)
        let photoGrant = try await service.fileFolderStatus(.photoDownload, folders: folders, bookSession: ticket)
        let grant = try XCTUnwrap(photoGrant.grantID)
        func recorded(_ leaf: String, grantID: UUID) throws -> DAVAcknowledgedFileDownload? {
            try names.acknowledged(name: .init(profile: configuration.revisionNamespace, directory: profile, grantID: grantID,
                direction: .photoDownload, leaf: leaf))
        }
        let own = try XCTUnwrap(recorded("available.jpg", grantID: grant))
        XCTAssertEqual(own.href, "https://cloud.example/files/Photos/available.jpg")
        XCTAssertEqual(own.bytes, Int64(bytes.count))
        XCTAssertEqual(own.sha256, Self.originalDigest(bytes))
        XCTAssertNil(try recorded("available.jpg", grantID: UUID()))
        XCTAssertNil(try recorded("matched.jpg", grantID: grant))
        XCTAssertNil(try recorded("occupied.jpg", grantID: grant))
        XCTAssertNil(try recorded("unavailable.jpg", grantID: grant))
        let metadataRequests = await transport.requestCount()
        XCTAssertEqual(metadataRequests, 5)
    }

    private struct UploadPassWriter: DAVGenericFileUploadTransport {
        let expected: Data
        let inspect: (URLRequest) throws -> Void

        func put(_ request: URLRequest, body: DAVOriginalUploadBody) async throws -> BoundedHTTPResponse {
            try inspect(request)
            var received = Data()
            try await body { received.append($0) }
            XCTAssertEqual(received, expected)
            return .init(status: 201)
        }
    }

    func testNativeFileCycleStopsWhenBookIsSuspendedDuringListing() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let collection = accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let candidate = accountRow("/files/Photos/late.jpg", "<d:resourcetype/><d:getcontentlength>4</d:getcontentlength>")
        let transport = AccountScriptTransport([accountXML(collection), accountXML(collection + candidate)])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureFileBookSession()
        let status = await service.status()
        let revision = try XCTUnwrap(status.revision)
        let destination = try localFolderFixture()
        let profile = try localFolderFixture()
        let picker = AccountFolderPicker(destination)
        _ = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoDownload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        await transport.beforeReply(2) {
            let request = await transport.lastRequest()
            XCTAssertEqual(request?.method, "PROPFIND")
            XCTAssertEqual(request?.headers["Depth"], "1")
            _ = try service.suspendBookAdmission()
        }
        do {
            try await service.syncFileFolders(bookSession: ticket, folders: folders, profileDirectory: profile)
            XCTFail("A folder listing arriving after suspension kept the cycle running")
        } catch { XCTAssertEqual(error as? DAVAccountLeaseError, .bookAdmissionClosed) }
        let metadataRequests = await transport.requestCount()
        XCTAssertEqual(metadataRequests, 2)
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: profile.path), [])
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: destination.path), [])
    }

    func testNativeUploadPassUsesOnlyAdmittedSendGrantsAndContinuesPastConflict() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let names = DAVFileUploadNameStore(operations: operations, service: "test.names." + UUID().uuidString)
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let bytes = Data("exact upload bytes".utf8)
        let foreign = Data(repeating: 0x58, count: bytes.count)
        let tag = "\"fixture-exact\""
        let found = BoundedHTTPResponse(status: 200, headers: ["Content-Length": String(bytes.count), "ETag": tag])
        let free = BoundedHTTPResponse(status: 404)
        func collection(_ name: String) -> BoundedHTTPResponse {
            accountXML(accountRow("/files/\(name)/", "<d:resourcetype><d:collection/></d:resourcetype>"))
        }
        let transport = AccountScriptTransport([collection("Photos"), collection("Videos"), collection("Incoming"),
            found, found, free, free, found, free, .init(status: 201, headers: ["ETag": tag]), found, found, found])
        await transport.beforeReply(10) {
            let request = await transport.lastRequest()
            XCTAssertEqual(request?.method, "MOVE")
            XCTAssertEqual(request?.headers["Destination"], "https://cloud.example/files/Photos/new.jpg")
            XCTAssertEqual(request?.headers["Overwrite"], "F")
            XCTAssertEqual(request?.headers["If-Match"], tag)
        }
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let status = await service.status()
        let revision = try XCTUnwrap(status.revision)
        let photoSource = try localFolderFixture()
        let videoSource = try localFolderFixture()
        let downloadTarget = try localFolderFixture()
        for (collection, direction, folder) in [("Photos", DAVFileFolderDirection.photoUpload, photoSource),
                                                ("Videos", .videoUpload, videoSource), ("Incoming", .photoDownload, downloadTarget)] {
            let picker = AccountFolderPicker(folder)
            _ = try await service.chooseAndSaveFileFolder([collection], direction: direction, expectedRevision: revision,
                expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        }
        try AtomicStore.write(bytes, to: photoSource.appendingPathComponent("held.jpg"))
        try AtomicStore.write(bytes, to: photoSource.appendingPathComponent("new.jpg"))
        try AtomicStore.write(bytes, to: videoSource.appendingPathComponent("ready.mp4"))
        var sends: [String] = []
        var reads: [String] = []
        let profile = try localFolderFixture()
        let result = try await service.runFileUploadPass(expectedRevision: revision, bookSession: ticket,
            folders: folders, profileDirectory: profile, names: names, keys: keys, writer: UploadPassWriter(expected: bytes) { request in
                XCTAssertEqual(request.httpMethod, "PUT")
                XCTAssertEqual(request.value(forHTTPHeaderField: "If-None-Match"), "*")
                let path = try XCTUnwrap(request.url?.path)
                XCTAssertTrue(path.hasPrefix("/files/Photos/.magnolie-upload-"))
                XCTAssertTrue(path.hasSuffix(".part"))
                sends.append(path)
            }, stream: FilePassStream { request in
                XCTAssertEqual(request.httpMethod, "GET")
                XCTAssertEqual(request.value(forHTTPHeaderField: "If-Match"), tag)
                let path = try XCTUnwrap(request.url?.path)
                reads.append(path)
                return ScriptedDAVOriginalStream(response: found, blocks: [path == "/files/Photos/held.jpg" ? foreign : bytes])
            })
        let stage = try XCTUnwrap(sends.first)
        XCTAssertEqual(sends, [stage])
        XCTAssertEqual(reads, ["/files/Photos/held.jpg", stage, "/files/Photos/new.jpg", "/files/Videos/ready.mp4"])
        XCTAssertEqual(result, [.photoUpload: .init(published: 1, held: 1), .videoUpload: .init(matched: 1)])
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: downloadTarget.path), [])
        let metadataRequests = await transport.requestCount()
        XCTAssertEqual(metadataRequests, 13)
    }

    func testNativeNextcloudUploadPassContinuesPastConflictAndReopensWithoutWriting() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let names = DAVFileUploadNameStore(operations: operations, service: "test.names." + UUID().uuidString)
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .nextcloud, davAktiv: true, server: "https://cloud.example/cloud", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let bytes = Data([0, 0x81, 0xf0])
        let tag = "\"fixture-exact\""
        let found = BoundedHTTPResponse(status: 200, headers: ["Content-Length": "3", "ETag": tag])
        let free = BoundedHTTPResponse(status: 404)
        let collectionType = "<d:resourcetype><d:collection/></d:resourcetype>"
        let davFiles = "/cloud/remote.php/dav/files/person/"
        let collectionReplies = ["Photos", "Videos", "Incoming"].map { accountXML(accountRow(davFiles + $0 + "/", collectionType)) }
        let created = BoundedHTTPResponse(status: 201, headers: ["ETag": tag])
        let transport = AccountScriptTransport(collectionReplies + [found, found, found, found, free, free, created])
        await transport.beforeReply(10) {
            let request = await transport.lastRequest()
            XCTAssertEqual(request?.method, "MKCOL")
            let href = try XCTUnwrap(request?.url.absoluteString)
            XCTAssertTrue(href.hasPrefix("https://cloud.example/cloud/remote.php/dav/uploads/person/"))
            let root = accountRow(href, collectionType)
            let part = accountRow("00001", "<d:resourcetype/><d:getcontentlength>3</d:getcontentlength><d:getetag>\(tag)</d:getetag>")
            await transport.enqueue([accountXML(root), accountXML(part), accountXML(root + part), free, free,
                created, found, free, created, found, found, found, found, found, found, found, free, found])
        }
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let status = await service.status()
        let revision = try XCTUnwrap(status.revision)
        let photoSource = try localFolderFixture()
        let videoSource = try localFolderFixture()
        let downloadTarget = try localFolderFixture()
        for (collection, direction, folder) in [("Photos", DAVFileFolderDirection.photoUpload, photoSource),
                                                ("Videos", .videoUpload, videoSource), ("Incoming", .photoDownload, downloadTarget)] {
            let picker = AccountFolderPicker(folder)
            _ = try await service.chooseAndSaveFileFolder([collection], direction: direction, expectedRevision: revision,
                expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        }
        try AtomicStore.write(bytes, to: photoSource.appendingPathComponent("held.jpg"))
        try AtomicStore.write(bytes, to: photoSource.appendingPathComponent("same.jpg"))
        try AtomicStore.write(bytes, to: videoSource.appendingPathComponent("ready.mp4"))
        let profile = try localFolderFixture()
        var sends: [String] = []
        var reads: [String] = []
        func run() async throws -> [DAVFileFolderDirection: DAVAccountService.FilePassResult] {
            try await service.runFileUploadPass(expectedRevision: revision, bookSession: ticket, folders: folders,
                profileDirectory: profile, names: names, keys: keys, writer: NextcloudPartWriter { request, data in
                    XCTAssertEqual(data, bytes)
                    XCTAssertEqual(request.httpMethod, "PUT")
                    XCTAssertEqual(request.value(forHTTPHeaderField: "If-None-Match"), "*")
                    sends.append(try XCTUnwrap(request.url?.lastPathComponent))
                    return created
                }, stream: FilePassStream { request in
                    XCTAssertEqual(request.httpMethod, "GET")
                    XCTAssertEqual(request.value(forHTTPHeaderField: "If-Match"), tag)
                    let path = try XCTUnwrap(request.url?.path)
                    reads.append(path)
                    let readback = path.hasSuffix("/held.jpg") ? Data([0, 0x81, 0xf1]) : bytes
                    return ScriptedDAVOriginalStream(response: found, blocks: [readback])
                })
        }
        let result = try await run()
        XCTAssertEqual(result, [.photoUpload: .init(matched: 1, held: 1), .videoUpload: .init(published: 1)])
        let reopened = try await run()
        XCTAssertEqual(reopened, result)
        let afterRemoval = try await run()
        XCTAssertEqual(afterRemoval, [.photoUpload: .init(held: 2), .videoUpload: .init(published: 1)])
        XCTAssertEqual(sends, ["00001"])
        let stage = try XCTUnwrap(reads.first(where: { $0.hasSuffix(".stage") }))
        XCTAssertTrue(stage.hasPrefix(davFiles + "Videos/.magnolie-upload-"))
        let foreign = davFiles + "Photos/held.jpg"
        let equal = davFiles + "Photos/same.jpg"
        let published = davFiles + "Videos/ready.mp4"
        XCTAssertEqual(reads, [foreign, equal, stage, published, foreign, equal, published, foreign, published])
        let photoStatus = try await service.fileFolderStatus(.photoUpload, folders: folders, bookSession: ticket)
        let photoEditor = try XCTUnwrap(photoStatus.revision)
        let originals = try await service.listFileUploadOriginals(.photoUpload, expectedRevision: revision,
            expectedFolderRevision: photoEditor, bookSession: ticket, folders: folders)
        let same = try XCTUnwrap(originals.first(where: { $0.name == "same.jpg" }))
        let photoSelection = DAVFileUploadSelection(folder: try XCTUnwrap(photoStatus.localFolder), grantID: try XCTUnwrap(photoStatus.grantID),
            authority: DAVFileFolderAuthority(direction: .photoUpload, accountRevision: revision, folderRevision: photoEditor,
                bookSession: ticket), remote: ["Photos"])
        let reservation = try names.reservation(profile: configuration.revisionNamespace, directory: profile,
            selection: photoSelection, original: same, allowCreate: false)
        XCTAssertNil(try names.acknowledged(matching: reservation))
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: downloadTarget.path), [])
        let metadataRequests = await transport.requestCount()
        XCTAssertEqual(metadataRequests, 28)
    }

    func testNativeOriginalStageResumesOnlyFromExactHEADAnd206() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let prefix = Data(repeating: 0x4d, count: DAVFileOriginalStage.blockBytes)
        let tail = Data("exact original remainder".utf8)
        let whole = prefix + tail
        let tag = "\"same-original\""
        let collection = accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let original = accountRow("/files/Photos/photo.jpg", "<d:resourcetype/><d:getcontentlength>\(whole.count)</d:getcontentlength><d:getetag>\(tag)</d:getetag>")
        let exactHead = BoundedHTTPResponse(status: 200, headers: ["Content-Length": String(whole.count), "ETag": tag])
        let changedHead = BoundedHTTPResponse(status: 200, headers: ["Content-Length": String(whole.count), "ETag": "\"changed\""])
        let transport = AccountScriptTransport([accountXML(collection), accountXML(collection + original), changedHead, exactHead, exactHead, exactHead])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let account = await service.status()
        let revision = try XCTUnwrap(account.revision)
        let destination = try localFolderFixture()
        let picker = AccountFolderPicker(destination)
        let selection = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoDownload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let editor = try XCTUnwrap(selection?.revision)
        let grant = try XCTUnwrap(selection?.grantID)
        let originals = try await service.listFileDownloadOriginals(.photoDownload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders)
        let candidate = try XCTUnwrap(originals.first)
        let profile = try localFolderFixture()
        func lookup(_ original: DAVFileDownloadOriginal) async throws -> DAVFileDownloadStageLookup {
            try await service.lookupFileDownloadStage(original, direction: .photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, keys: keys)
        }
        let fresh = try await lookup(candidate)
        XCTAssertFalse(fresh.reserved)
        let id = fresh.id
        let stable = try await lookup(candidate)
        XCTAssertEqual(stable, fresh)
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: profile.path), [])
        let interrupted = ScriptedDAVOriginalStream(response: exactHead, blocks: [prefix], terminalError: .timeout)
        do {
            _ = try await service.stageFileDownloadOriginal(candidate, direction: .photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: id,
                keys: keys, stream: interrupted)
            XCTFail("Interrupted stream became complete")
        } catch { XCTAssertEqual(error as? DAVError, .timeout) }
        let reserved = try await lookup(candidate)
        XCTAssertEqual(reserved, DAVFileDownloadStageLookup(id: id, reserved: true))
        let differentVersion = DAVFileDownloadOriginal(name: candidate.name, href: candidate.href, size: candidate.size, strongETag: "\"changed\"")
        let different = try await lookup(differentVersion)
        XCTAssertNotEqual(different.id, id)
        XCTAssertFalse(different.reserved)
        do {
            _ = try await service.stageFileDownloadOriginal(differentVersion, direction: .photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: different.id,
                keys: keys, stream: ScriptedDAVOriginalStream(response: exactHead, blocks: [whole]))
            XCTFail("An invalid response entered a newly reserved stage")
        } catch { XCTAssertEqual(error as? DAVError, .invalidResponse) }
        let emptyStage = profile.appendingPathComponent("DAVOriginal-" + different.id.uuidString)
        XCTAssertEqual(Set(try FileManager.default.contentsOfDirectory(atPath: emptyStage.path)), Set(["head.enc", "stage.lock"]))

        func resume(_ stream: ScriptedDAVOriginalStream) async throws -> DAVFileOriginalRead {
            try await service.continueFileDownloadOriginal(candidate, direction: .photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: id,
                keys: keys, stream: stream)
        }
        do {
            let unversioned = DAVFileDownloadOriginal(name: candidate.name, href: candidate.href, size: candidate.size, strongETag: nil)
            _ = try await service.continueFileDownloadOriginal(unversioned, direction: .photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: id,
                keys: keys, stream: ScriptedDAVOriginalStream(response: exactHead, blocks: [tail]) { _ in
                    XCTFail("Unversioned stage reached GET")
                })
            XCTFail("Missing validator permitted append")
        } catch { XCTAssertEqual(error as? DAVError, .missingETag) }
        do {
            _ = try await resume(ScriptedDAVOriginalStream(response: exactHead, blocks: [tail]) { _ in
                XCTFail("Changed HEAD reached GET")
            })
            XCTFail("Changed HEAD permitted append")
        } catch { XCTAssertEqual(error as? DAVError, .invalidResponse) }
        let wrongRange = BoundedHTTPResponse(status: 206, headers: ["Content-Length": String(tail.count), "ETag": tag,
            "Content-Range": "bytes \(prefix.count - 1)-\(whole.count - 2)/\(whole.count)"])
        for (response, expected) in [(exactHead, DAVError.httpStatus(200)), (wrongRange, DAVError.invalidResponse)] {
            do {
                _ = try await resume(ScriptedDAVOriginalStream(response: response, blocks: [tail]))
                XCTFail("Unbound GET response permitted append")
            } catch { XCTAssertEqual(error as? DAVError, expected) }
        }

        let stage = profile.appendingPathComponent("DAVOriginal-" + id.uuidString)
        let first = stage.appendingPathComponent("block-0.enc")
        let suffix = stage.appendingPathComponent("block-\(prefix.count).enc")
        let originalCiphertext = try Data(contentsOf: first)
        XCTAssertFalse(FileManager.default.fileExists(atPath: suffix.path))
        let partial = BoundedHTTPResponse(status: 206, headers: ["Content-Length": String(tail.count), "ETag": tag,
            "Content-Range": "bytes \(prefix.count)-\(whole.count - 1)/\(whole.count)"])
        let final = destination.appendingPathComponent(candidate.name)
        try AtomicStore.write(whole, to: final)
        let names = DAVFileDownloadNameStore(operations: operations, service: "test.download-names." + UUID().uuidString)
        func run(_ stream: ScriptedDAVOriginalStream) async throws -> DAVFileOriginalJobResult {
            try await service.runFileDownloadOriginal(candidate, direction: .photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, names: names, keys: keys, stream: stream)
        }
        let result = try await run(ScriptedDAVOriginalStream(response: partial, blocks: [tail]) { request in
            XCTAssertEqual(request.httpMethod, "GET")
            XCTAssertEqual(request.url, candidate.href)
            XCTAssertEqual(request.value(forHTTPHeaderField: "Range"), "bytes=\(prefix.count)-\(whole.count - 1)")
            XCTAssertEqual(request.value(forHTTPHeaderField: "If-Match"), tag)
            XCTAssertEqual(request.value(forHTTPHeaderField: "If-Range"), tag)
        })
        XCTAssertEqual(result, .matched)
        let receipt = DAVFileOriginalRead(bytes: Int64(whole.count), sha256: Self.originalDigest(whole))
        XCTAssertEqual(try Data(contentsOf: first), originalCiphertext)
        let scope = try DAVFileOriginalStageScope(profile: configuration.revisionNamespace, grant: grant, direction: .photoDownload, original: candidate)
        do {
            let stageReadback = try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: scope, create: false, keys: keys)
            let verified = try await stageReadback.verifiedOriginal(requireCurrent: {})
            XCTAssertEqual(verified, receipt)
        }
        try FileManager.default.removeItem(at: final)
        do {
            _ = try await run(ScriptedDAVOriginalStream(response: exactHead, blocks: [whole]) { _ in
                XCTFail("A remembered match restarted network I/O")
            })
            XCTFail("The automatic download recreated a manually removed match")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        XCTAssertFalse(FileManager.default.fileExists(atPath: final.path))
        try FileManager.default.moveItem(at: stage, to: profile.appendingPathComponent("held-stage"))
        let lostDirectory = try await lookup(candidate)
        XCTAssertEqual(lostDirectory, reserved)
        do {
            _ = try await service.inspectFileDownloadTarget(candidate, direction: .photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: lostDirectory.id, keys: keys)
            XCTFail("A missing but reserved stage opened a new target")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .unsafeStorage) }
        do {
            _ = try await service.stageFileDownloadOriginal(candidate, direction: .photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: fresh.id,
                keys: keys, stream: ScriptedDAVOriginalStream(response: exactHead, blocks: [whole]) { _ in
                    XCTFail("An obsolete free lookup reached GET")
                })
            XCTFail("An obsolete free lookup recreated a reserved stage")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        XCTAssertFalse(FileManager.default.fileExists(atPath: stage.path))
        let aligned = DAVFileDownloadOriginal(name: "aligned.jpg",
            href: candidate.href.deletingLastPathComponent().appendingPathComponent("aligned.jpg"),
            size: Int64(prefix.count), strongETag: tag)
        let alignedStage = try await lookup(aligned)
        let alignedResponse = BoundedHTTPResponse(status: 200, headers: ["Content-Length": String(prefix.count), "ETag": tag])
        let alignedFinal = destination.appendingPathComponent(aligned.name)
        func runAligned(_ stream: ScriptedDAVOriginalStream) async throws -> DAVFileOriginalJobResult {
            try await service.runFileDownloadOriginal(aligned, direction: .photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, names: names, keys: keys, stream: stream)
        }
        do {
            _ = try await runAligned(ScriptedDAVOriginalStream(response: alignedResponse, blocks: [prefix], terminalError: .timeout))
            XCTFail("Block-aligned body without EOF was published")
        } catch { XCTAssertEqual(error as? DAVError, .timeout) }
        let alignedDirectory = profile.appendingPathComponent("DAVOriginal-" + alignedStage.id.uuidString)
        XCTAssertEqual(Set(try FileManager.default.contentsOfDirectory(atPath: alignedDirectory.path)), Set(["head.enc", "stage.lock"]))
        XCTAssertFalse(FileManager.default.fileExists(atPath: alignedFinal.path))
        let alignedResult = try await runAligned(ScriptedDAVOriginalStream(response: alignedResponse, blocks: [prefix]) { request in
            XCTAssertEqual(request.url, aligned.href)
            XCTAssertEqual(request.value(forHTTPHeaderField: "If-Match"), tag)
            XCTAssertNil(request.value(forHTTPHeaderField: "Range"))
        })
        XCTAssertEqual(alignedResult, .published)
        XCTAssertEqual(try Data(contentsOf: alignedFinal), prefix)
        let last = await transport.lastRequest()
        XCTAssertEqual(last?.method, "HEAD")
        XCTAssertEqual(last?.headers["If-Match"], tag)
        let requestCount = await transport.requestCount()
        XCTAssertEqual(requestCount, 6)
        let ownedName = DAVFileDownloadNameStore.Name(profile: configuration.revisionNamespace, directory: profile, grantID: grant,
            direction: .photoDownload, leaf: aligned.name)
        let previous = try XCTUnwrap(names.acknowledged(name: ownedName))
        let newTag = "\"new-aligned-version\""
        let revised = DAVFileDownloadOriginal(name: aligned.name, href: aligned.href, size: aligned.size, strongETag: newTag)
        var newBytes = prefix
        newBytes[0] ^= 0xff
        let revisionResponse = BoundedHTTPResponse(status: 200, headers: ["Content-Length": String(newBytes.count), "ETag": newTag])
        func runRevision(_ version: DAVFileDownloadOriginal, stream: ScriptedDAVOriginalStream) async throws -> DAVFileOriginalJobResult {
            try await service.runFileDownloadOriginal(version, direction: .photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, names: names, keys: keys, stream: stream)
        }
        func writeThroughExistingFile(_ data: Data) throws {
            let handle = try FileHandle(forWritingTo: alignedFinal)
            defer { try? handle.close() }
            try handle.write(contentsOf: data)
        }
        var foreignBytes = prefix
        foreignBytes[0] ^= 0x01
        try writeThroughExistingFile(foreignBytes)
        let occupied = try await runRevision(revised, stream: ScriptedDAVOriginalStream(response: revisionResponse, blocks: [newBytes]))
        XCTAssertEqual(occupied, .occupied)
        XCTAssertEqual(try Data(contentsOf: alignedFinal), foreignBytes)
        XCTAssertEqual(try names.acknowledged(name: ownedName), previous)

        try writeThroughExistingFile(prefix)
        let noAdditionalRead = ScriptedDAVOriginalStream(response: revisionResponse, blocks: [newBytes]) { _ in
            XCTFail("Already verified replacement triggered another GET")
        }
        let replaced = try await runRevision(revised, stream: noAdditionalRead)
        XCTAssertEqual(replaced, .published)
        XCTAssertEqual(try Data(contentsOf: alignedFinal), newBytes)
        let successor = try XCTUnwrap(names.acknowledged(name: ownedName))
        XCTAssertNotEqual(successor.stageID, previous.stageID)
        XCTAssertEqual(successor.sha256, Self.originalDigest(newBytes))
        let retained = try XCTUnwrap(FileManager.default.contentsOfDirectory(atPath: destination.path).first { $0.hasSuffix(".previous") })
        XCTAssertEqual(try Data(contentsOf: destination.appendingPathComponent(retained)), prefix)
        let reopenedReplacement = try await runRevision(revised, stream: noAdditionalRead)
        XCTAssertEqual(reopenedReplacement, .published)
        XCTAssertEqual(try names.acknowledged(name: ownedName), successor)
        XCTAssertEqual(try Data(contentsOf: destination.appendingPathComponent(retained)), prefix)

        try FileManager.default.removeItem(at: alignedFinal)
        let laterTag = "\"later-aligned-version\""
        let later = DAVFileDownloadOriginal(name: aligned.name, href: aligned.href, size: aligned.size, strongETag: laterTag)
        let laterResponse = BoundedHTTPResponse(status: 200, headers: ["Content-Length": String(prefix.count), "ETag": laterTag])
        do {
            _ = try await runRevision(later, stream: ScriptedDAVOriginalStream(response: laterResponse, blocks: [prefix]) { request in
                XCTAssertEqual(request.value(forHTTPHeaderField: "If-Match"), laterTag)
            })
            XCTFail("A revised DAV version recreated a removed owned download")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        XCTAssertFalse(FileManager.default.fileExists(atPath: alignedFinal.path))
        XCTAssertEqual(try names.acknowledged(name: ownedName), successor)
    }

    func testNativeUploadOriginalsUseTypedReadOnlyGrantAndRejectSameMetadataEdit() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let collection = accountRow("/files/Media/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let transport = AccountScriptTransport([accountXML(collection), accountXML(collection)])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let account = await service.status()
        let revision = try XCTUnwrap(account.revision)
        let source = try localFolderFixture()
        let photo = source.appendingPathComponent("photo.jpg")
        let video = source.appendingPathComponent("video.mp4")
        let linked = source.appendingPathComponent("linked.jpg")
        let linkedCopy = source.appendingPathComponent("linked-copy.jpg")
        let alias = source.appendingPathComponent("alias.jpg")
        let nested = source.appendingPathComponent("sub", isDirectory: true)
        let data = Data(repeating: 0x37, count: 1_048_589)
        let changed = Data(repeating: 0x51, count: data.count)
        try AtomicStore.write(data, to: photo)
        try AtomicStore.write(Data("video".utf8), to: video)
        try AtomicStore.write(data, to: linked)
        XCTAssertEqual(link(linked.path, linkedCopy.path), 0)
        try FileManager.default.createSymbolicLink(atPath: alias.path, withDestinationPath: photo.path)
        try FileManager.default.createDirectory(at: nested, withIntermediateDirectories: false)
        try AtomicStore.write(data, to: nested.appendingPathComponent("nested.jpg"))
        try AtomicStore.write(data, to: source.appendingPathComponent(".magnolie-stage.jpg"))
        let timestamp = Date(timeIntervalSince1970: 1_700_000_000)
        try FileManager.default.setAttributes([.modificationDate: timestamp], ofItemAtPath: photo.path)
        let picker = AccountFolderPicker(source)
        let photoGrant = try await service.chooseAndSaveFileFolder(["Media"], direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let videoGrant = try await service.chooseAndSaveFileFolder(["Media"], direction: .videoUpload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let photoRevision = try XCTUnwrap(photoGrant?.revision)
        let videoRevision = try XCTUnwrap(videoGrant?.revision)

        func photos() async throws -> [DAVFileUploadOriginal] {
            try await service.listFileUploadOriginals(.photoUpload, expectedRevision: revision, expectedFolderRevision: photoRevision,
                bookSession: ticket, folders: folders)
        }
        let listed = try await photos()
        XCTAssertEqual(listed.map(\.name), ["photo.jpg"])
        let original = try XCTUnwrap(listed.first)
        XCTAssertEqual(original.bytes, Int64(data.count))
        var delivered = Data()
        let first = try await service.readFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: photoRevision, bookSession: ticket, folders: folders) { bytes in
            XCTAssertLessThanOrEqual(bytes.count, 1_048_576)
            delivered.append(bytes)
        }
        XCTAssertEqual(delivered, data)
        XCTAssertEqual(first.sha256, Self.originalDigest(data))
        var before = stat(), after = stat()
        XCTAssertEqual(lstat(photo.path, &before), 0)
        let writer = try FileHandle(forWritingTo: photo)
        try writer.write(contentsOf: changed)
        try writer.close()
        try FileManager.default.setAttributes([.modificationDate: timestamp], ofItemAtPath: photo.path)
        XCTAssertEqual(lstat(photo.path, &after), 0)
        XCTAssertEqual(after.st_ino, before.st_ino)
        XCTAssertEqual(after.st_size, before.st_size)
        XCTAssertEqual(after.st_mtimespec.tv_sec, before.st_mtimespec.tv_sec)
        XCTAssertEqual(after.st_mtimespec.tv_nsec, before.st_mtimespec.tv_nsec)
        do {
            _ = try await service.readFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: photoRevision, bookSession: ticket, folders: folders) { _ in
                XCTFail("Stale original delivered bytes")
            }
            XCTFail("Same-size, same-mtime changes did not invalidate the original")
        } catch { XCTAssertEqual(error as? DAVError, .resourceScopeRejected) }
        let refreshed = try await photos()
        let current = try XCTUnwrap(refreshed.first)
        let newRead = try await service.readFileUploadOriginal(current, direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: photoRevision, bookSession: ticket, folders: folders, receive: { _ in })
        XCTAssertEqual(newRead.sha256, Self.originalDigest(changed))

        var blocks = 0
        do {
            _ = try await service.readFileUploadOriginal(current, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: photoRevision, bookSession: ticket, folders: folders) { _ in
                blocks += 1
                _ = try await service.revokeFileFolder(.photoUpload, expectedRevision: revision, expectedFolderRevision: photoRevision,
                    bookSession: ticket, folders: folders)
            }
            XCTFail("Revoked upload source completed")
        } catch { XCTAssertEqual(error as? DAVFileFolderGrantError, .staleEditor) }
        XCTAssertEqual(blocks, 1)
        let videos = try await service.listFileUploadOriginals(.videoUpload, expectedRevision: revision, expectedFolderRevision: videoRevision,
            bookSession: ticket, folders: folders)
        XCTAssertEqual(videos.map(\.name), ["video.mp4"])
        let requests = await transport.requestCount()
        XCTAssertEqual(requests, 2, "Only the original folder grants used WebDAV")
    }

    func testNativeUploadNameReusesExactReservationAndHoldsMissingOrChangedStage() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let namesService = "test.names." + UUID().uuidString
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let collection = accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let transport = AccountScriptTransport([accountXML(collection)])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let account = await service.status()
        let revision = try XCTUnwrap(account.revision)
        let source = try localFolderFixture()
        let first = source.appendingPathComponent("one.jpg")
        let data = Data("original upload bytes".utf8)
        try AtomicStore.write(data, to: first)
        try AtomicStore.write(data, to: source.appendingPathComponent("two.jpg"))
        let picker = AccountFolderPicker(source)
        let grant = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let editor = try XCTUnwrap(grant?.revision)
        let profile = try localFolderFixture()
        func candidates() async throws -> [DAVFileUploadOriginal] {
            try await service.listFileUploadOriginals(.photoUpload, expectedRevision: revision, expectedFolderRevision: editor,
                bookSession: ticket, folders: folders)
        }
        func capture(_ original: DAVFileUploadOriginal) async throws -> DAVFileNamedUploadStage {
            try await service.stageNamedFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile,
                names: DAVFileUploadNameStore(operations: operations, service: namesService), keys: keys)
        }
        let originals = try await candidates()
        XCTAssertEqual(originals.map(\.name), ["one.jpg", "two.jpg"])
        let original = try XCTUnwrap(originals.first)
        let staged = try await capture(original)
        XCTAssertEqual(staged.receipt, DAVFileOriginalRead(bytes: Int64(data.count), sha256: Self.originalDigest(data)))
        let reopened = try await capture(original)
        XCTAssertEqual(reopened, staged)

        let distinct = try await capture(XCTUnwrap(originals.last))
        XCTAssertNotEqual(distinct.id, staged.id)
        XCTAssertEqual(distinct.receipt, staged.receipt)
        let path = profile.appendingPathComponent("DAVUploadOriginal-\(staged.id.uuidString)")
        let moved = profile.appendingPathComponent("held-stage")
        try FileManager.default.moveItem(at: path, to: moved)
        do {
            _ = try await capture(original)
            XCTFail("Missing reserved stage was recreated")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .unsafeStorage) }
        XCTAssertFalse(FileManager.default.fileExists(atPath: path.path))
        try FileManager.default.moveItem(at: moved, to: path)
        try AtomicStore.write(Data(repeating: 0x53, count: data.count), to: first)
        let changed = try await candidates()
        do {
            _ = try await capture(XCTUnwrap(changed.first))
            XCTFail("Changed local contents discarded the reserved name")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        XCTAssertEqual(Set(try FileManager.default.contentsOfDirectory(atPath: profile.path)),
                       Set(["DAVUploadOriginal-\(staged.id.uuidString)", "DAVUploadOriginal-\(distinct.id.uuidString)"]))
        let requests = await transport.requestCount()
        XCTAssertEqual(requests, 1)
    }

    func testNativeUploadStageReopensVerifiedBytesOnlyUnderItsOwnScope() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let collection = accountRow("/files/Media/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let transport = AccountScriptTransport([accountXML(collection), accountXML(collection)])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let account = await service.status()
        let revision = try XCTUnwrap(account.revision)
        let source = try localFolderFixture()
        let photo = source.appendingPathComponent("photo.jpg")
        let data = Data(repeating: 0x64, count: DAVFileOriginalStage.blockBytes + 33)
        try AtomicStore.write(data, to: photo)
        try AtomicStore.write(data, to: source.appendingPathComponent("video.mp4"))
        let picker = AccountFolderPicker(source)
        let photoGrant = try await service.chooseAndSaveFileFolder(["Media"], direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let videoGrant = try await service.chooseAndSaveFileFolder(["Media"], direction: .videoUpload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let photoRevision = try XCTUnwrap(photoGrant?.revision)
        let videoRevision = try XCTUnwrap(videoGrant?.revision)
        let listed = try await service.listFileUploadOriginals(.photoUpload, expectedRevision: revision, expectedFolderRevision: photoRevision,
            bookSession: ticket, folders: folders)
        let original = try XCTUnwrap(listed.first)
        let profile = try localFolderFixture()
        let id = UUID()
        let receipt = try await service.stageFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: photoRevision, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: id, keys: keys)
        XCTAssertEqual(receipt, DAVFileOriginalRead(bytes: Int64(data.count), sha256: Self.originalDigest(data)))
        func verify() async throws -> DAVFileOriginalRead {
            try await service.verifyStagedFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: photoRevision, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: id, keys: keys)
        }
        let verified = try await verify()
        XCTAssertEqual(verified, receipt)
        let uploadDirectory = profile.appendingPathComponent("DAVUploadOriginal-\(id.uuidString)")
        let block = uploadDirectory.appendingPathComponent("block-0.enc")
        let ciphertext = try Data(contentsOf: block)
        XCTAssertEqual(ciphertext.count, DAVFileOriginalStage.blockBytes + 28)
        XCTAssertNotEqual(Data(ciphertext.prefix(DAVFileOriginalStage.blockBytes)), Data(data.prefix(DAVFileOriginalStage.blockBytes)))

        let videos = try await service.listFileUploadOriginals(.videoUpload, expectedRevision: revision, expectedFolderRevision: videoRevision,
            bookSession: ticket, folders: folders)
        do {
            _ = try await service.verifyStagedFileUploadOriginal(XCTUnwrap(videos.first), direction: .videoUpload, expectedRevision: revision,
                expectedFolderRevision: videoRevision, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: id, keys: keys)
            XCTFail("Byte-identical video reused a photo upload stage")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .corrupt) }

        let remote = DAVFileDownloadOriginal(name: original.name, href: URL(string: "https://cloud.example/files/Media/photo.jpg")!,
                                             size: original.bytes, strongETag: nil)
        let downloadScope = try DAVFileOriginalStageScope(profile: configuration.revisionNamespace, grant: XCTUnwrap(photoGrant?.grantID),
                                                         direction: .photoDownload, original: remote)
        XCTAssertThrowsError(try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: downloadScope, create: false, keys: keys))
        let download = try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: downloadScope, create: true, keys: keys)
        try download.append(Data(data.prefix(DAVFileOriginalStage.blockBytes)))
        try download.append(Data(data.suffix(33)))
        try await download.complete(receipt, requireCurrent: {})
        let downloadBlock = profile.appendingPathComponent("DAVOriginal-\(id.uuidString)/block-0.enc")
        try AtomicStore.write(Data(contentsOf: downloadBlock), to: block)
        do {
            _ = try await verify()
            XCTFail("A download block authenticated as an upload block")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .corrupt) }
        try AtomicStore.write(ciphertext, to: block)
        try AtomicStore.write(Data(repeating: 0x71, count: data.count), to: photo)
        do {
            _ = try await verify()
            XCTFail("Stale native source reopened a staged upload")
        } catch { XCTAssertEqual(error as? DAVError, .resourceScopeRejected) }
        let requests = await transport.requestCount()
        XCTAssertEqual(requests, 2)
    }

    private struct UnansweredGenericDAVPut: DAVGenericFileUploadTransport {
        let intent: DAVGenericFileUploadIntent
        let original: Data
        let head: URL
        let preparedHead: Data
        let didOpen: () -> Void

        func put(_ request: URLRequest, body: DAVOriginalUploadBody) async throws -> BoundedHTTPResponse {
            didOpen()
            XCTAssertEqual(request.httpMethod, "PUT")
            XCTAssertEqual(request.url, intent.stage)
            XCTAssertEqual(request.value(forHTTPHeaderField: "Content-Length"), String(original.count))
            XCTAssertEqual(request.value(forHTTPHeaderField: "If-None-Match"), "*")
            XCTAssertNotEqual(try Data(contentsOf: head), preparedHead)
            var received = Data()
            try await body { block in
                XCTAssertLessThanOrEqual(block.count, DAVFileOriginalStage.blockBytes)
                received.append(block)
            }
            XCTAssertEqual(received, original)
            do {
                try await body { _ in XCTFail("The transport was given the body twice") }
                XCTFail("A replacement body was opened")
            } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
            throw DAVError.timeout
        }
    }

    func testNativeGenericUploadPreservesLostMOVEAndRecoversOnlyByReadingExactFinal() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let collection = accountRow("/files/Media/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let originalBytes = Data(repeating: 0x57, count: DAVFileOriginalStage.blockBytes + 9)
        let tag = "\"same-stage\""
        let currentStage = BoundedHTTPResponse(status: 200, headers: ["Content-Length": String(originalBytes.count), "ETag": tag])
        let transport = AccountScriptTransport([accountXML(collection), .init(status: 200),
            .init(status: 302, headers: ["Location": "/files/Other/photo.jpg"]), .init(status: 404),
            .init(status: 200), .init(status: 404),
            .init(status: 404), .init(status: 302, headers: ["Location": "/files/Other/photo.jpg"]),
            .init(status: 200, headers: ["Content-Length": String(originalBytes.count), "ETag": "W/\(tag)"]),
            .init(status: 200, headers: ["Content-Length": "1", "ETag": tag]),
            currentStage, currentStage, currentStage, currentStage,
            currentStage, .init(status: 404), currentStage])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let account = await service.status()
        let revision = try XCTUnwrap(account.revision)
        let source = try localFolderFixture()
        let photo = source.appendingPathComponent("Straße #1.jpg")
        try AtomicStore.write(originalBytes, to: photo)
        let picker = AccountFolderPicker(source)
        let grant = try await service.chooseAndSaveFileFolder(["Media"], direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let editor = try XCTUnwrap(grant?.revision)
        let originals = try await service.listFileUploadOriginals(.photoUpload, expectedRevision: revision, expectedFolderRevision: editor,
            bookSession: ticket, folders: folders)
        let original = try XCTUnwrap(originals.first)
        let profile = try localFolderFixture()
        let names = DAVFileUploadNameStore(operations: operations, service: "test.names." + UUID().uuidString)
        func prepare() async throws -> DAVGenericFileUploadIntent {
            try await service.prepareGenericFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, names: names, keys: keys)
        }
        let standaloneID = UUID()
        let standalone = try await service.stageFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: standaloneID, keys: keys)
        do {
            _ = try await prepare()
            XCTFail("An original staged without a name reservation reached the server")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        let requestsBeforeReservation = await transport.requestCount()
        XCTAssertEqual(requestsBeforeReservation, 1)

        let staged = try await service.stageNamedFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, names: names, keys: keys)
        XCTAssertNotEqual(staged.id, standaloneID)
        XCTAssertEqual(staged.receipt, standalone)
        XCTAssertEqual(staged.receipt.sha256, Self.originalDigest(originalBytes))
        let head = profile.appendingPathComponent("DAVUploadOriginal-\(staged.id.uuidString)/head.enc")
        let before = try Data(contentsOf: head)
        for error in [DAVError.conflict(status: 412), .httpStatus(302)] {
            do {
                _ = try await prepare()
                XCTFail("Occupied or redirected name created an upload intent")
            } catch let actual {
                XCTAssertEqual(actual as? DAVError, error)
            }
            XCTAssertEqual(try Data(contentsOf: head), before)
        }
        let prepared = try await prepare()
        XCTAssertEqual(prepared.final.absoluteString, "https://cloud.example/files/Media/Stra%C3%9Fe%20%231.jpg")
        let token = prepared.id.uuidString.lowercased().replacingOccurrences(of: "-", with: "")
        XCTAssertEqual(prepared.stage.absoluteString, "https://cloud.example/files/Media/.magnolie-upload-\(token).part")
        let committed = try Data(contentsOf: head)
        XCTAssertNotEqual(committed, before)
        let reopened = try await prepare()
        XCTAssertEqual(reopened, prepared)
        XCTAssertEqual(try Data(contentsOf: head), committed)
        let request = await transport.lastRequest()
        XCTAssertEqual(request?.method, "HEAD")
        XCTAssertEqual(request?.url, prepared.final)
        XCTAssertEqual(request?.headers["Accept-Encoding"], "identity")
        let requests = await transport.requestCount()
        XCTAssertEqual(requests, 4)
        XCTAssertEqual(try Data(contentsOf: photo), originalBytes)

        var sends = 0
        let writer = UnansweredGenericDAVPut(intent: prepared, original: originalBytes, head: head, preparedHead: committed) { sends += 1 }
        func send() async throws {
            try await service.sendGenericFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, names: names, keys: keys, writer: writer)
        }
        func inspect(_ stream: ScriptedDAVOriginalStream) async throws -> DAVGenericFileUploadObservation {
            try await service.inspectStartedGenericFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, names: names, keys: keys, stream: stream)
        }
        let noGET = ScriptedDAVOriginalStream(response: currentStage, blocks: []) { _ in
            XCTFail("Unproved HEAD opened the remote body")
        }
        do {
            _ = try await inspect(noGET)
            XCTFail("A merely prepared stage admitted upload recovery")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        do {
            try await send()
            XCTFail("A now-occupied target started a PUT")
        } catch { XCTAssertEqual(error as? DAVError, .conflict(status: 412)) }
        XCTAssertEqual(sends, 0)
        XCTAssertEqual(try Data(contentsOf: head), committed)
        do {
            try await send()
            XCTFail("A lost PUT reply became an acknowledgement")
        } catch { XCTAssertEqual(error as? DAVError, .timeout) }
        XCTAssertEqual(sends, 1)
        let sending = try Data(contentsOf: head)
        XCTAssertNotEqual(sending, committed)
        let pending = try await prepare()
        XCTAssertEqual(pending, prepared)
        do {
            try await send()
            XCTFail("A reopened uncertain intent repeated the PUT")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        XCTAssertEqual(sends, 1)
        XCTAssertEqual(try Data(contentsOf: head), sending)
        let finalRequests = await transport.requestCount()
        XCTAssertEqual(finalRequests, 6)

        let absent = try await inspect(noGET)
        XCTAssertEqual(absent, .missing)
        do {
            try await send()
            XCTFail("A HEAD 404 authorized a repeated PUT against the old private name")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        for error in [DAVError.httpStatus(302), .missingETag, .invalidResponse] {
            do {
                _ = try await inspect(noGET)
                XCTFail("Redirect, weak tag or wrong HEAD length verified a remote stage")
            } catch let actual {
                XCTAssertEqual(actual as? DAVError, error)
            }
        }
        let wrongTag = BoundedHTTPResponse(status: 200, headers: ["Content-Length": String(originalBytes.count), "ETag": "\"changed\""])
        for (response, error) in [(BoundedHTTPResponse(status: 412), DAVError.conflict(status: 412)), (wrongTag, .invalidResponse)] {
            do {
                _ = try await inspect(ScriptedDAVOriginalStream(response: response, blocks: []))
                XCTFail("An unbound stage response verified")
            } catch let actual {
                XCTAssertEqual(actual as? DAVError, error)
            }
        }
        let first = Data(originalBytes.prefix(DAVFileOriginalStage.blockBytes))
        let tail = Data(originalBytes.suffix(9))
        do {
            _ = try await inspect(ScriptedDAVOriginalStream(response: currentStage, blocks: [first, Data(repeating: 0, count: tail.count)]))
            XCTFail("Matching ETag and length alone verified a different original")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .digestMismatch) }
        let verified = try await inspect(ScriptedDAVOriginalStream(response: currentStage, blocks: [first, tail]) { request in
            XCTAssertEqual(request.httpMethod, "GET")
            XCTAssertEqual(request.url, prepared.stage)
            XCTAssertEqual(request.value(forHTTPHeaderField: "If-Match"), tag)
            XCTAssertEqual(request.value(forHTTPHeaderField: "Accept-Encoding"), "identity")
            XCTAssertNil(request.value(forHTTPHeaderField: "Range"))
        })
        XCTAssertEqual(verified, .verified(strongETag: tag))
        let recoveryHead = await transport.lastRequest()
        XCTAssertEqual(recoveryHead?.method, "HEAD")
        XCTAssertEqual(recoveryHead?.url, prepared.stage)
        XCTAssertEqual(try Data(contentsOf: head), sending)
        XCTAssertEqual(sends, 1)
        let readRequests = await transport.requestCount()
        XCTAssertEqual(readRequests, 14)

        await transport.beforeReply(17) {
            XCTAssertNotEqual(try Data(contentsOf: head), sending)
            throw DAVError.timeout
        }
        func publish(_ stream: ScriptedDAVOriginalStream) async throws -> DAVGenericFileUploadPublication {
            try await service.publishGenericFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, names: names, keys: keys, stream: stream)
        }
        do {
            _ = try await publish(ScriptedDAVOriginalStream(response: currentStage, blocks: [first, tail]) { request in
                XCTAssertEqual(request.url, prepared.stage)
                XCTAssertEqual(request.value(forHTTPHeaderField: "If-Match"), tag)
            })
            XCTFail("An unanswered MOVE was acknowledged")
        } catch { XCTAssertEqual(error as? DAVError, .timeout) }
        let move = await transport.lastRequest()
        XCTAssertEqual(move?.method, "MOVE")
        XCTAssertEqual(move?.url, prepared.stage)
        XCTAssertEqual(move?.headers["Destination"], prepared.final.absoluteString)
        XCTAssertEqual(move?.headers["Overwrite"], "F")
        XCTAssertEqual(move?.headers["If-Match"], tag)
        let attempting = try Data(contentsOf: head)
        XCTAssertNotEqual(attempting, sending)
        let found = try await publish(ScriptedDAVOriginalStream(response: currentStage, blocks: [first, tail]) { request in
            XCTAssertEqual(request.httpMethod, "GET")
            XCTAssertEqual(request.url, prepared.final)
            XCTAssertEqual(request.value(forHTTPHeaderField: "If-Match"), tag)
        })
        XCTAssertEqual(found, .matched)
        let observed = await transport.lastRequest()
        XCTAssertEqual(observed?.method, "HEAD")
        XCTAssertEqual(observed?.url, prepared.final)
        XCTAssertEqual(try Data(contentsOf: head), attempting)
        let allRequests = await transport.requestCount()
        XCTAssertEqual(allRequests, 18)
    }

    func testNativeGenericUploadRecordsPredecessorOnlyForMatchingStrongMOVEAcknowledgement() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let namesService = "test.names." + UUID().uuidString
        let names = DAVFileUploadNameStore(operations: operations, service: namesService)
        let configuration = AccountMemoryConfiguration()
        let service = DAVAccountService(configuration: configuration)
        let namespace = configuration.revisionNamespace
        try await fixtureAdmitBook(service, namespace: namespace)
        let source = try localFolderFixture()
        let profile = try localFolderFixture()
        let folder = try DAVFileLocalFolder(selectedURL: source, direction: .photoUpload)
        let ticket = try service.captureBookSession()
        let authority = DAVFileFolderAuthority(direction: .photoUpload, accountRevision: "fixture", folderRevision: UUID(), bookSession: ticket)
        let selection = DAVFileUploadSelection(folder: folder, grantID: UUID(), authority: authority, remote: ["Photos"])
        let client = try DAVClient(server: "https://cloud.example/files", username: "person", password: "fixture", accountType: .genericDAV)
        let bytes = Data("published original".utf8)
        let full = DAVFileOriginalRead(bytes: Int64(bytes.count), sha256: Self.originalDigest(bytes))
        let strong = "\"final-tag\""
        let variants: [(name: String, actual: String?, expected: DAVGenericFileUploadPublication)] = [
            ("ack.jpg", strong, .published(acknowledgedStrongETag: strong)),
            ("delete-ack.jpg", strong, .published(acknowledgedStrongETag: strong)),
            ("delete-lost.jpg", strong, .published(acknowledgedStrongETag: strong)),
            ("legacy-ack.jpg", strong, .published(acknowledgedStrongETag: strong)),
            ("no-tag.jpg", nil, .published(acknowledgedStrongETag: nil)),
            ("other-tag.jpg", "\"earlier-tag\"", .matched)
        ]
        for variant in variants {
            try AtomicStore.write(bytes, to: source.appendingPathComponent(variant.name))
        }
        let originals = try await selection.originals(requireCurrent: {})
        for variant in variants {
            let original = try XCTUnwrap(originals.first { $0.name == variant.name })
            let localWitness = variant.name == "legacy-ack.jpg" ? nil : original.deletionWitness
            func jobMode(_ candidate: DAVFileUploadOriginal, applyDeletions: Bool = false) throws -> DAVFileUploadMode {
                try names.automaticMode(profile: namespace, directory: profile, selection: selection, original: candidate,
                    applyDeletions: applyDeletions)
            }
            XCTAssertEqual(try jobMode(original), .newName)
            let reserved = try names.reservation(profile: namespace, directory: profile, selection: selection, original: original, allowCreate: true)
            let scope = try DAVFileOriginalStageScope(profile: namespace, selection: selection, original: original)
            let stage = try DAVFileOriginalStage(profileDirectory: profile, id: reserved.id, scope: scope, create: true, keys: keys)
            try stage.append(bytes)
            try await stage.complete(full, requireCurrent: {})
            func intent(_ id: UUID) throws -> DAVGenericFileUploadIntent {
                try client.genericFileUploadIntent(name: original.name, under: selection.remote, direction: .photoUpload, id: id)
            }
            let prepared = try await stage.prepareGenericUpload(requireCurrent: {}, makeIntent: intent, requireAvailable: { _ in })
            try await stage.sendGenericUpload(requireCurrent: {}, makeIntent: intent, requireAvailable: { _ in }) { _, count, body in
                XCTAssertEqual(count, full.bytes)
                try await body { XCTAssertEqual($0, bytes) }
                return .init(status: 201)
            }
            XCTAssertNil(try names.acknowledged(matching: reserved))
            var moves = 0
            var finalReads = 0
            func publish() async throws -> DAVGenericFileUploadPublication {
                try await stage.publishGenericUpload(requireCurrent: {}, makeIntent: intent, localOriginal: localWitness,
                    verifySourceAndStage: { _, receipt in
                    XCTAssertEqual(receipt, full)
                    return "\"stage-tag\""
                }, requireAvailable: { _ in }, move: { _, _ in
                    moves += 1
                    return variant.actual
                }, inspectFinal: { _, receipt in
                    XCTAssertEqual(receipt, full)
                    finalReads += 1
                    if variant.actual == strong, finalReads == 1 {
                        throw DAVFileOriginalStageError.digestMismatch
                    }
                    return .verified(strongETag: strong)
                }, recordAcknowledged: { proof in
                    try names.recordAcknowledged(proof, matching: reserved)
                })
            }
            if variant.actual == strong {
                do {
                    _ = try await publish()
                    XCTFail("Strong MOVE ACK alone created a predecessor")
                } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .digestMismatch) }
                XCTAssertNil(try names.acknowledged(matching: reserved))
            }
            let first = try await publish()
            XCTAssertEqual(first, variant.expected)
            let reopenedNames = DAVFileUploadNameStore(operations: operations, service: namesService)
            let restored = try reopenedNames.reservation(profile: namespace, directory: profile, selection: selection, original: original, allowCreate: false)
            let proof = try reopenedNames.acknowledged(matching: restored)
            if variant.actual == strong {
                XCTAssertEqual(proof?.stageID, reserved.id)
                XCTAssertEqual(proof?.finalURL, prepared.final.absoluteString)
                XCTAssertEqual(proof?.bytes, full.bytes)
                XCTAssertEqual(proof?.sha256, full.sha256)
                XCTAssertEqual(proof?.strongETag, strong)
                XCTAssertEqual(proof?.localOriginal, localWitness)
            } else {
                XCTAssertNil(proof)
            }
            let repeated = try await publish()
            XCTAssertEqual(repeated, variant.actual == strong ? variant.expected : .matched)
            XCTAssertEqual(moves, 1)
            XCTAssertEqual(try reopenedNames.acknowledged(matching: restored), proof)
            XCTAssertEqual(try jobMode(original), .newName)

            let sourceFile = source.appendingPathComponent(variant.name)
            func deletion() throws -> DAVFileUploadNameStore.Deletion {
                try reopenedNames.deletion(profile: namespace, directory: profile, selection: selection, name: variant.name)
            }
            if variant.name.hasPrefix("delete-") {
                try FileManager.default.removeItem(at: sourceFile)
                try await selection.requireOriginalMissing(original.deletionWitness, requireCurrent: {})
                let ready = try deletion()
                let first = try names.beginDeletion(ready)
                XCTAssertTrue(first.newlyStarted)
                XCTAssertEqual(first.operation.phase, .attempting)
                let reopened = try reopenedNames.beginDeletion(deletion())
                XCTAssertFalse(reopened.newlyStarted)
                XCTAssertEqual(reopened.operation.phase, .attempting)
                if variant.name == "delete-ack.jpg" {
                    let acknowledged = try names.acknowledgeDeletion(first.operation)
                    XCTAssertEqual(acknowledged.phase, .acknowledged)
                    XCTAssertEqual(try deletion().phase, .acknowledged)
                    XCTAssertEqual(try reopenedNames.observeDeletionAbsence(acknowledged).phase, .confirmed)
                    XCTAssertEqual(try deletion().phase, .confirmed)
                } else {
                    XCTAssertEqual(try reopenedNames.observeDeletionAbsence(reopened.operation).phase, .absentWithoutAcknowledgement)
                    XCTAssertThrowsError(try names.acknowledgeDeletion(first.operation))
                    XCTAssertEqual(try deletion().phase, .absentWithoutAcknowledgement)
                }
                let repeated = try reopenedNames.beginDeletion(deletion())
                XCTAssertFalse(repeated.newlyStarted)
                XCTAssertEqual(try reopenedNames.acknowledged(matching: restored), proof)
                try AtomicStore.write(Data(repeating: 0x58, count: bytes.count), to: sourceFile)
                let updated = try await selection.originals(requireCurrent: {})
                let changed = try XCTUnwrap(updated.first { $0.name == variant.name })
                XCTAssertThrowsError(try namedReplacement(changed)) { XCTAssertEqual($0 as? DAVFileOriginalStageError, .held) }
                XCTAssertThrowsError(try jobMode(changed)) { XCTAssertEqual($0 as? DAVFileOriginalStageError, .held) }
                if variant.name == "delete-ack.jpg" {
                    XCTAssertEqual(try jobMode(changed, applyDeletions: true), .recreate)
                } else {
                    XCTAssertThrowsError(try jobMode(changed, applyDeletions: true)) {
                        XCTAssertEqual($0 as? DAVFileOriginalStageError, .held)
                    }
                }
                continue
            }
            if localWitness == nil || variant.actual != strong {
                XCTAssertThrowsError(try deletion()) { XCTAssertEqual($0 as? DAVFileOriginalStageError, .held) }
            }
            try AtomicStore.write(Data(repeating: 0x58, count: bytes.count), to: sourceFile)
            func changedOriginal() async throws -> DAVFileUploadOriginal {
                let updated = try await selection.originals(requireCurrent: {})
                return try XCTUnwrap(updated.first { $0.name == variant.name })
            }
            let changed = try await changedOriginal()
            if variant.actual == strong {
                XCTAssertEqual(try jobMode(changed), .replace)
                XCTAssertThrowsError(try names.reservation(profile: namespace, directory: profile, selection: selection, original: changed,
                    allowCreate: false, mode: .replace)) { XCTAssertEqual($0 as? DAVFileOriginalStageError, .held) }
                let pending = try names.reservation(profile: namespace, directory: profile, selection: selection, original: changed,
                    allowCreate: true, mode: .replace)
                XCTAssertTrue(pending.newlyReserved)
                XCTAssertNotEqual(pending.id, restored.id)
                XCTAssertNil(try names.acknowledged(matching: pending))
                XCTAssertEqual(try jobMode(changed), .replace)
                let resumed = try namedReplacement(changed)
                XCTAssertEqual(resumed.id, pending.id)
                XCTAssertFalse(resumed.newlyReserved)
                XCTAssertThrowsError(try deletion()) { XCTAssertEqual($0 as? DAVFileOriginalStageError, .held) }
                XCTAssertThrowsError(try names.reservation(profile: namespace, directory: profile, selection: selection, original: changed,
                    allowCreate: true)) { XCTAssertEqual($0 as? DAVFileOriginalStageError, .held) }

                try AtomicStore.write(Data(repeating: 0x59, count: bytes.count), to: sourceFile)
                let another = try await changedOriginal()
                XCTAssertThrowsError(try namedReplacement(another)) { XCTAssertEqual($0 as? DAVFileOriginalStageError, .held) }
                XCTAssertEqual(try reopenedNames.acknowledged(matching: restored), proof)
            } else {
                XCTAssertThrowsError(try jobMode(changed)) { XCTAssertEqual($0 as? DAVFileOriginalStageError, .held) }
                XCTAssertThrowsError(try namedReplacement(changed)) { XCTAssertEqual($0 as? DAVFileOriginalStageError, .held) }
            }

            func namedReplacement(_ candidate: DAVFileUploadOriginal) throws -> DAVFileUploadNameStore.Reservation {
                try reopenedNames.reservation(profile: namespace, directory: profile, selection: selection, original: candidate,
                    allowCreate: true, mode: .replace)
            }
        }
    }

    func testNativeUploadAbsenceRequiresBothLeafAndOriginalIdentityToBeMissing() async throws {
        let configuration = AccountMemoryConfiguration()
        let service = DAVAccountService(configuration: configuration)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let source = try localFolderFixture()
        let folder = try DAVFileLocalFolder(selectedURL: source, direction: .photoUpload)
        let ticket = try service.captureBookSession()
        let authority = DAVFileFolderAuthority(direction: .photoUpload, accountRevision: "fixture", folderRevision: UUID(), bookSession: ticket)
        let selection = DAVFileUploadSelection(folder: folder, grantID: UUID(), authority: authority, remote: ["Photos"])
        let photo = source.appendingPathComponent("original.jpg")
        try AtomicStore.write(Data("native original".utf8), to: photo)
        let candidates = try await selection.originals(requireCurrent: {})
        let original = try XCTUnwrap(candidates.first)
        let witness = original.deletionWitness
        func requirePresent() async throws {
            do {
                try await selection.requireOriginalMissing(witness, requireCurrent: {})
                XCTFail("An original or a replacement at its name was reported missing")
            } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        }

        try await requirePresent()
        let renamed = source.appendingPathComponent(".renamed-without-media-extension")
        try FileManager.default.moveItem(at: photo, to: renamed)
        try await requirePresent()
        try AtomicStore.write(Data("other contents".utf8), to: photo)
        try FileManager.default.removeItem(at: renamed)
        try await requirePresent()
        try FileManager.default.removeItem(at: photo)
        try await selection.requireOriginalMissing(witness, requireCurrent: {})

        let otherGrant = DAVFileUploadSelection(folder: folder, grantID: UUID(), authority: authority, remote: ["Photos"])
        do {
            try await otherGrant.requireOriginalMissing(witness, requireCurrent: {})
            XCTFail("A different grant accepted the old local witness")
        } catch { XCTAssertEqual(error as? DAVError, .resourceScopeRejected) }
    }

    private struct TaggedGenericDAVRead: DAVFileOriginalTransport {
        let streams: [String: ScriptedDAVOriginalStream]

        func stream(_ request: URLRequest, response: (BoundedHTTPResponse) async throws -> Void,
                    receive: (Data) async throws -> Void) async throws {
            let tag = try XCTUnwrap(request.value(forHTTPHeaderField: "If-Match"))
            let selected = try XCTUnwrap(streams[tag])
            try await selected.stream(request, response: response, receive: receive)
        }
    }

    func testNativePendingUploadChecksPredecessorAndRecoversOnlyFromItsPrivateStage() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let names = DAVFileUploadNameStore(operations: operations, service: "test.names." + UUID().uuidString)
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let collection = accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let first = Data("original-A".utf8)
        let second = Data("original-B".utf8)
        let third = Data("original-C".utf8)
        let previousTag = "\"prior-ack\""
        let pendingTag = "\"pending-bytes\""
        let replacementTag = "\"replacement-ack\""
        let nextStageTag = "\"next-stage\""
        let nextFinalTag = "\"next-ack\""
        func version(_ tag: String) -> BoundedHTTPResponse {
            .init(status: 200, headers: ["Content-Length": String(first.count), "ETag": tag])
        }
        let prior = version(previousTag)
        let pendingVersion = version(pendingTag)
        let replacementVersion = version(replacementTag)
        let nextStageVersion = version(nextStageTag)
        let nextFinalVersion = version(nextFinalTag)
        let missing = BoundedHTTPResponse(status: 404)
        let transport = AccountScriptTransport([accountXML(collection), missing, missing, prior, missing,
            .init(status: 201, headers: ["ETag": previousTag]), prior,
            prior, version("\"foreign-edit\""), prior, pendingVersion,
            pendingVersion, prior, .init(status: 204, headers: ["ETag": replacementTag]),
            replacementVersion, replacementVersion, replacementVersion, replacementVersion,
            nextStageVersion, replacementVersion, .init(status: 204, headers: ["ETag": nextFinalTag]), nextFinalVersion])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let status = await service.status()
        let revision = try XCTUnwrap(status.revision)
        let source = try localFolderFixture()
        let profile = try localFolderFixture()
        let photo = source.appendingPathComponent("same.jpg")
        try AtomicStore.write(first, to: photo)
        let picker = AccountFolderPicker(source)
        let grant = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let editor = try XCTUnwrap(grant?.revision)

        func candidate() async throws -> DAVFileUploadOriginal {
            let originals = try await service.listFileUploadOriginals(.photoUpload, expectedRevision: revision, expectedFolderRevision: editor,
                bookSession: ticket, folders: folders)
            return try XCTUnwrap(originals.first)
        }
        func stage(_ original: DAVFileUploadOriginal, replacing: Bool) async throws -> DAVFileNamedUploadStage {
            try await service.stageNamedFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision, expectedFolderRevision: editor,
                bookSession: ticket, folders: folders, profileDirectory: profile, mode: replacing ? .replace : .newName, names: names, keys: keys)
        }
        func prepare(_ original: DAVFileUploadOriginal, replacing: Bool) async throws -> DAVGenericFileUploadIntent {
            try await service.prepareGenericFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision, expectedFolderRevision: editor,
                bookSession: ticket, folders: folders, profileDirectory: profile, mode: replacing ? .replace : .newName, names: names, keys: keys)
        }
        func send(_ original: DAVFileUploadOriginal, replacing: Bool, writer: UnansweredGenericDAVPut) async throws {
            try await service.sendGenericFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision, expectedFolderRevision: editor,
                bookSession: ticket, folders: folders, profileDirectory: profile, mode: replacing ? .replace : .newName, names: names, keys: keys, writer: writer)
        }
        func stageHead(_ stage: DAVFileNamedUploadStage) -> URL {
            profile.appendingPathComponent("DAVUploadOriginal-\(stage.id.uuidString)/head.enc")
        }

        let initial = try await candidate()
        let initialHead = stageHead(try await stage(initial, replacing: false))
        let initialIntent = try await prepare(initial, replacing: false)
        let initialWriter = UnansweredGenericDAVPut(intent: initialIntent, original: first, head: initialHead,
            preparedHead: try Data(contentsOf: initialHead), didOpen: {})
        do {
            try await send(initial, replacing: false, writer: initialWriter)
            XCTFail("An unanswered PUT became acknowledged")
        } catch { XCTAssertEqual(error as? DAVError, .timeout) }
        let published = try await service.publishGenericFileUploadOriginal(initial, direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile,
            names: names, keys: keys, stream: ScriptedDAVOriginalStream(response: prior, blocks: [first]))
        XCTAssertEqual(published, .published(acknowledgedStrongETag: previousTag))
        let savedInitialHead = try Data(contentsOf: initialHead)

        try AtomicStore.write(second, to: photo)
        let changed = try await candidate()
        let pendingStage = try await stage(changed, replacing: true)
        let pendingHead = stageHead(pendingStage)
        do {
            _ = try await prepare(changed, replacing: false)
            XCTFail("The pending local version was admitted as a new name")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        let pending = try await prepare(changed, replacing: true)
        XCTAssertEqual(pending.final, initialIntent.final)
        XCTAssertNotEqual(pending.stage, initialIntent.stage)
        let prepareHead = await transport.lastRequest()
        XCTAssertEqual(prepareHead?.url, pending.final)
        XCTAssertEqual(prepareHead?.headers["If-Match"], previousTag)
        var sends = 0
        let pendingWriter = UnansweredGenericDAVPut(intent: pending, original: second, head: pendingHead,
            preparedHead: try Data(contentsOf: pendingHead), didOpen: { sends += 1 })
        do {
            try await send(changed, replacing: true, writer: pendingWriter)
            XCTFail("A foreign predecessor allowed a pending PUT")
        } catch { XCTAssertEqual(error as? DAVError, .conflict(status: 412)) }
        XCTAssertEqual(sends, 0)
        do {
            try await send(changed, replacing: true, writer: pendingWriter)
            XCTFail("A pending PUT returned an ACK despite the lost reply")
        } catch { XCTAssertEqual(error as? DAVError, .timeout) }
        do {
            try await send(changed, replacing: true, writer: pendingWriter)
            XCTFail("A pending PUT opened the same private body twice")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        XCTAssertEqual(sends, 1)
        let observed = try await service.inspectStartedGenericFileUploadOriginal(changed, direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, mode: .replace, names: names, keys: keys,
            stream: ScriptedDAVOriginalStream(response: pendingVersion, blocks: [second]) { request in
                XCTAssertEqual(request.url, pending.stage)
                XCTAssertEqual(request.value(forHTTPHeaderField: "If-Match"), pendingTag)
            })
        XCTAssertEqual(observed, .verified(strongETag: pendingTag))
        XCTAssertEqual(try Data(contentsOf: initialHead), savedInitialHead)
        let requests = await transport.requestCount()
        XCTAssertEqual(requests, 11)

        let putStarted = try Data(contentsOf: pendingHead)
        await transport.beforeReply(14) {
            let request = await transport.lastRequest()
            XCTAssertNotEqual(try Data(contentsOf: pendingHead), putStarted)
            XCTAssertEqual(request?.method, "MOVE")
            XCTAssertEqual(request?.url, pending.stage)
            XCTAssertEqual(request?.headers["Destination"], pending.final.absoluteString)
            XCTAssertEqual(request?.headers["Overwrite"], "T")
            XCTAssertEqual(request?.headers["If-Match"], pendingTag)
            XCTAssertEqual(request?.headers["If"],
                "<\(pending.stage.absoluteString)> ([\(pendingTag)]) <\(pending.final.absoluteString)> ([\(previousTag)])")
        }
        var fullReads: [URL] = []
        func read(_ response: BoundedHTTPResponse, bytes: Data, from expected: URL) -> ScriptedDAVOriginalStream {
            ScriptedDAVOriginalStream(response: response, blocks: [bytes]) { request in
                XCTAssertEqual(request.url, expected)
                fullReads.append(expected)
            }
        }
        func replace() async throws -> DAVGenericFileUploadPublication {
            try await service.publishGenericFileUploadOriginal(changed, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, mode: .replace, names: names, keys: keys,
                stream: TaggedGenericDAVRead(streams: [
                    pendingTag: read(pendingVersion, bytes: second, from: pending.stage),
                    previousTag: read(prior, bytes: first, from: pending.final),
                    replacementTag: read(replacementVersion, bytes: second, from: pending.final)
                ]))
        }
        let replacement = try await replace()
        XCTAssertEqual(replacement, .published(acknowledgedStrongETag: replacementTag))
        XCTAssertEqual(fullReads, [pending.stage, pending.final, pending.final])
        let reopened = try await replace()
        XCTAssertEqual(reopened, replacement)
        XCTAssertEqual(fullReads, [pending.stage, pending.final, pending.final, pending.final])
        XCTAssertEqual(try Data(contentsOf: initialHead), savedInitialHead)
        let firstUpdateRequests = await transport.requestCount()
        XCTAssertEqual(firstUpdateRequests, 16)
        let current = try await stage(changed, replacing: false)
        XCTAssertEqual(current, pendingStage)
        let savedCurrentHead = try Data(contentsOf: pendingHead)

        try AtomicStore.write(third, to: photo)
        let next = try await candidate()
        let nextStage = try await stage(next, replacing: true)
        XCTAssertNotEqual(nextStage.id, current.id)
        let nextIntent = try await prepare(next, replacing: true)
        let nextPrepare = await transport.lastRequest()
        XCTAssertEqual(nextPrepare?.headers["If-Match"], replacementTag)
        let nextHead = stageHead(nextStage)
        do {
            try await send(next, replacing: true, writer: UnansweredGenericDAVPut(intent: nextIntent, original: third, head: nextHead,
                preparedHead: try Data(contentsOf: nextHead), didOpen: {}))
            XCTFail("An unanswered PUT became acknowledged")
        } catch { XCTAssertEqual(error as? DAVError, .timeout) }
        await transport.beforeReply(21) {
            let request = await transport.lastRequest()
            XCTAssertEqual(request?.method, "MOVE")
            XCTAssertEqual(request?.headers["If"],
                "<\(nextIntent.stage.absoluteString)> ([\(nextStageTag)]) <\(nextIntent.final.absoluteString)> ([\(replacementTag)])")
        }
        let nextPublished = try await service.publishGenericFileUploadOriginal(next, direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, mode: .replace, names: names, keys: keys,
            stream: TaggedGenericDAVRead(streams: [
                nextStageTag: read(nextStageVersion, bytes: third, from: nextIntent.stage),
                replacementTag: read(replacementVersion, bytes: second, from: nextIntent.final),
                nextFinalTag: read(nextFinalVersion, bytes: third, from: nextIntent.final)
            ]))
        XCTAssertEqual(nextPublished, .published(acknowledgedStrongETag: nextFinalTag))
        let nextCurrent = try await stage(next, replacing: false)
        XCTAssertEqual(nextCurrent, nextStage)
        XCTAssertEqual(try Data(contentsOf: pendingHead), savedCurrentHead)
        XCTAssertEqual(try Data(contentsOf: initialHead), savedInitialHead)
        let allRequests = await transport.requestCount()
        XCTAssertEqual(allRequests, 22)
    }

    func testNativePublishedDAVDeletionDispatchesOnceAndSeparatesLostAcknowledgement() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let bytes = Data("uploaded original".utf8)
        let tag = "\"published-ack\""
        let recreatedTag = "\"recreated-ack\""
        let found = BoundedHTTPResponse(status: 200, headers: ["Content-Length": String(bytes.count), "ETag": tag])
        let recreated = BoundedHTTPResponse(status: 200, headers: ["Content-Length": String(bytes.count), "ETag": recreatedTag])
        let missing = BoundedHTTPResponse(status: 404)
        let collection = accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        for loseReply in [false, true] {
            let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
            let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
            let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
            let namesService = "test.names." + UUID().uuidString
            let names = DAVFileUploadNameStore(operations: operations, service: namesService)
            let configuration = AccountMemoryConfiguration()
            let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
            configuration.value = config
            try credentials.write("fixture-secret", for: config.identity)
            var replies = [accountXML(collection), missing, missing, found, missing, .init(status: 201, headers: ["ETag": tag]), found, found]
            if !loseReply { replies.append(.init(status: 204)) }
            replies.append(contentsOf: [missing, missing])
            if !loseReply {
                replies.append(contentsOf: [found, missing, missing, recreated, missing, .init(status: 201, headers: ["ETag": recreatedTag]), recreated])
            }
            let transport = AccountScriptTransport(replies)
            let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
            let profile = try localFolderFixture()
            let source = try localFolderFixture()
            let name = "photo.jpg"
            let file = source.appendingPathComponent(name)
            try AtomicStore.write(bytes, to: file)
            try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
            let ticket = try service.captureBookSession()
            let account = await service.status()
            let revision = try XCTUnwrap(account.revision)
            let picker = AccountFolderPicker(source)
            let grant = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
            let initialEditor = try XCTUnwrap(grant?.revision)
            let originals = try await service.listFileUploadOriginals(.photoUpload, expectedRevision: revision, expectedFolderRevision: initialEditor,
                bookSession: ticket, folders: folders)
            let original = try XCTUnwrap(originals.first)
            let staged = try await service.stageNamedFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: initialEditor, bookSession: ticket, folders: folders, profileDirectory: profile, names: names, keys: keys)
            let intent = try await service.prepareGenericFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: initialEditor, bookSession: ticket, folders: folders, profileDirectory: profile, names: names, keys: keys)
            let head = profile.appendingPathComponent("DAVUploadOriginal-\(staged.id.uuidString)/head.enc")
            let writer = UnansweredGenericDAVPut(intent: intent, original: bytes, head: head, preparedHead: try Data(contentsOf: head), didOpen: {})
            do {
                try await service.sendGenericFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
                    expectedFolderRevision: initialEditor, bookSession: ticket, folders: folders, profileDirectory: profile, names: names, keys: keys, writer: writer)
                XCTFail("Unanswered PUT returned an acknowledgement")
            } catch { XCTAssertEqual(error as? DAVError, .timeout) }
            _ = try await service.publishGenericFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: initialEditor, bookSession: ticket, folders: folders, profileDirectory: profile,
                names: names, keys: keys, stream: ScriptedDAVOriginalStream(response: found, blocks: [bytes]))

            func delete(editor: UUID, names: DAVFileUploadNameStore) async throws -> DAVFileUploadNameStore.DeletionPhase {
                try await service.deletePublishedGenericFileUploadOriginal(named: name, expectedStageID: staged.id, direction: .photoUpload, expectedRevision: revision,
                    expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, names: names,
                    stream: ScriptedDAVOriginalStream(response: found, blocks: [bytes]) { request in
                        XCTAssertEqual(request.url, intent.final)
                        XCTAssertEqual(request.value(forHTTPHeaderField: "If-Match"), tag)
                    })
            }
            do {
                _ = try await delete(editor: initialEditor, names: names)
                XCTFail("Default policy allowed a DELETE")
            } catch { XCTAssertEqual(error as? DAVError, .resourceScopeRejected) }
            let consent = try await service.setFileFolderApplyDeletions(true, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: initialEditor, bookSession: ticket, folders: folders)
            let editor = try XCTUnwrap(consent.revision)
            do {
                _ = try await delete(editor: editor, names: names)
                XCTFail("A local original that still exists allowed a DELETE")
            } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
            let beforeDelete = await transport.requestCount()
            XCTAssertEqual(beforeDelete, 7)
            try FileManager.default.removeItem(at: file)

            let namespace = configuration.revisionNamespace
            let authority = DAVFileFolderAuthority(direction: .photoUpload, accountRevision: revision, folderRevision: editor, bookSession: ticket)
            let selection = DAVFileUploadSelection(folder: try XCTUnwrap(consent.localFolder), grantID: try XCTUnwrap(consent.grantID),
                authority: authority, remote: ["Photos"])
            await transport.beforeReply(9) {
                let request = await transport.lastRequest()
                let saved = DAVFileUploadNameStore(operations: operations, service: namesService)
                XCTAssertEqual(try saved.deletion(profile: namespace, directory: profile, selection: selection, name: name).phase, .attempting)
                XCTAssertEqual(request?.method, "DELETE")
                XCTAssertEqual(request?.url, intent.final)
                XCTAssertEqual(request?.headers["If-Match"], tag)
                do {
                    _ = try await service.deletePublishedGenericFileUploadOriginal(named: name, expectedStageID: staged.id, direction: .photoUpload, expectedRevision: revision,
                        expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, names: saved)
                    XCTFail("Recovery joined a still-active DELETE")
                } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .busy) }
                if loseReply { throw DAVError.timeout }
                await transport.beforeReply(10) {
                    let request = await transport.lastRequest()
                    XCTAssertEqual(request?.method, "HEAD")
                    XCTAssertEqual(request?.url, intent.final)
                    let stored = DAVFileUploadNameStore(operations: operations, service: namesService)
                    XCTAssertEqual(try stored.deletion(profile: namespace, directory: profile, selection: selection, name: name).phase, .acknowledged)
                }
            }
            if loseReply {
                do {
                    _ = try await delete(editor: editor, names: names)
                    XCTFail("An unanswered DELETE became acknowledged")
                } catch { XCTAssertEqual(error as? DAVError, .timeout) }
                XCTAssertEqual(try names.deletion(profile: namespace, directory: profile, selection: selection, name: name).phase, .attempting)
                let recovered = try await delete(editor: editor, names: DAVFileUploadNameStore(operations: operations, service: namesService))
                XCTAssertEqual(recovered, .absentWithoutAcknowledgement)
            } else {
                let confirmed = try await delete(editor: editor, names: names)
                XCTAssertEqual(confirmed, .confirmed)
            }
            let repeated = try await delete(editor: editor, names: names)
            XCTAssertEqual(repeated, loseReply ? .absentWithoutAcknowledgement : .confirmed)
            let last = await transport.lastRequest()
            XCTAssertEqual(last?.method, "HEAD")
            XCTAssertEqual(last?.url, intent.final)
            let total = await transport.requestCount()
            XCTAssertEqual(total, 11)

            try AtomicStore.write(bytes, to: file)
            let added = try await service.listFileUploadOriginals(.photoUpload, expectedRevision: revision, expectedFolderRevision: editor,
                bookSession: ticket, folders: folders)
            let fresh = try XCTUnwrap(added.first)
            func recreateStage() async throws -> DAVFileNamedUploadStage {
                try await service.stageNamedFileUploadOriginal(fresh, direction: .photoUpload, expectedRevision: revision,
                    expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, mode: .recreate, names: names, keys: keys)
            }
            if loseReply {
                do {
                    _ = try await recreateStage()
                    XCTFail("Unacknowledged deletion authorized a new stage")
                } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
                let unchanged = await transport.requestCount()
                XCTAssertEqual(unchanged, 11)
                continue
            }
            let freshStage = try await recreateStage()
            XCTAssertNotEqual(freshStage.id, staged.id)
            XCTAssertEqual(freshStage.receipt, staged.receipt)
            func prepareRecreation() async throws -> DAVGenericFileUploadIntent {
                try await service.prepareGenericFileUploadOriginal(fresh, direction: .photoUpload, expectedRevision: revision,
                    expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, mode: .recreate, names: names, keys: keys)
            }
            do {
                _ = try await prepareRecreation()
                XCTFail("Recreation admitted an occupied final name")
            } catch { XCTAssertEqual(error as? DAVError, .conflict(status: 412)) }
            let freshIntent = try await prepareRecreation()
            XCTAssertEqual(freshIntent.final, intent.final)
            XCTAssertNotEqual(freshIntent.stage, intent.stage)
            let freshHead = profile.appendingPathComponent("DAVUploadOriginal-\(freshStage.id.uuidString)/head.enc")
            let freshWriter = UnansweredGenericDAVPut(intent: freshIntent, original: bytes, head: freshHead,
                preparedHead: try Data(contentsOf: freshHead), didOpen: {})
            do {
                try await service.sendGenericFileUploadOriginal(fresh, direction: .photoUpload, expectedRevision: revision,
                    expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, mode: .recreate,
                    names: names, keys: keys, writer: freshWriter)
                XCTFail("Unanswered recreation PUT returned an acknowledgement")
            } catch { XCTAssertEqual(error as? DAVError, .timeout) }
            await transport.beforeReply(17) {
                let request = await transport.lastRequest()
                XCTAssertEqual(request?.method, "MOVE")
                XCTAssertEqual(request?.url, freshIntent.stage)
                XCTAssertEqual(request?.headers["Destination"], freshIntent.final.absoluteString)
                XCTAssertEqual(request?.headers["Overwrite"], "F")
                XCTAssertEqual(request?.headers["If-Match"], recreatedTag)
                XCTAssertNil(request?.headers["If"])
            }
            let published = try await service.publishGenericFileUploadOriginal(fresh, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, mode: .recreate,
                names: names, keys: keys, stream: ScriptedDAVOriginalStream(response: recreated, blocks: [bytes]))
            XCTAssertEqual(published, .published(acknowledgedStrongETag: recreatedTag))
            try FileManager.default.removeItem(at: file)
            do {
                _ = try await delete(editor: editor, names: names)
                XCTFail("The old DELETE was applied to the recreated original")
            } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
            let finalRequests = await transport.requestCount()
            XCTAssertEqual(finalRequests, 18)
        }
    }

    private struct UnansweredGenericUploadJobPut: DAVGenericFileUploadTransport {
        let expected: Data
        let opened: (URL) -> Void

        func put(_ request: URLRequest, body: DAVOriginalUploadBody) async throws -> BoundedHTTPResponse {
            let url = try XCTUnwrap(request.url)
            XCTAssertEqual(request.httpMethod, "PUT")
            XCTAssertEqual(request.value(forHTTPHeaderField: "If-None-Match"), "*")
            XCTAssertTrue(url.path.hasPrefix("/files/Photos/.magnolie-upload-"))
            XCTAssertTrue(url.path.hasSuffix(".part"))
            opened(url)
            var received = Data()
            try await body { received.append($0) }
            XCTAssertEqual(received, expected)
            throw DAVError.timeout
        }
    }

    func testNativeNextcloudCollectionRequiresCreationAcknowledgementWithoutRepeatingMKCOL() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let collection = accountRow("/cloud/remote.php/dav/files/person/Videos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let bytes = Data("Nextcloud original upload".utf8)
        let free = BoundedHTTPResponse(status: 404)
        for loseAcknowledgement in [false, true] {
            let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
            let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
            let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
            let namesService = "test.names." + UUID().uuidString
            let configuration = AccountMemoryConfiguration()
            let config = try DAVAccountConfiguration(kontoArt: .nextcloud, davAktiv: true, server: "https://cloud.example/cloud", benutzer: "person")
            configuration.value = config
            try credentials.write("fixture-secret", for: config.identity)
            let transport = AccountScriptTransport([accountXML(collection), free, free, .init(status: 201)])
            let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
            try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
            let ticket = try service.captureBookSession()
            let status = await service.status()
            let revision = try XCTUnwrap(status.revision)
            let source = try localFolderFixture()
            let profile = try localFolderFixture()
            try AtomicStore.write(bytes, to: source.appendingPathComponent("clip.mp4"))
            let picker = AccountFolderPicker(source)
            let grant = try await service.chooseAndSaveFileFolder(["Videos"], direction: .videoUpload, expectedRevision: revision,
                expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
            let editor = try XCTUnwrap(grant?.revision)
            let originals = try await service.listFileUploadOriginals(.videoUpload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders)
            let original = try XCTUnwrap(originals.first)
            await transport.beforeReply(4) {
                let request = await transport.lastRequest()
                XCTAssertEqual(request?.method, "MKCOL")
                XCTAssertTrue(request?.url.absoluteString.hasPrefix("https://cloud.example/cloud/remote.php/dav/uploads/person/magnolie-original-") == true)
                XCTAssertTrue(request?.headers["Destination"]?.hasSuffix(".stage") == true)
                XCTAssertEqual(request?.headers["OC-Total-Length"], String(bytes.count))
                if loseAcknowledgement { throw DAVError.timeout }
            }
            func prepare() async throws -> DAVNextcloudFileUploadIntent {
                try await service.prepareNextcloudFileUploadOriginal(original, direction: .videoUpload,
                    expectedRevision: revision, expectedFolderRevision: editor, bookSession: ticket,
                    folders: folders, profileDirectory: profile,
                    names: DAVFileUploadNameStore(operations: operations, service: namesService), keys: keys)
            }
            if loseAcknowledgement {
                do {
                    _ = try await prepare()
                    XCTFail("Unanswered MKCOL opened the upload collection")
                } catch { XCTAssertEqual(error as? DAVError, .timeout) }
                do {
                    _ = try await prepare()
                    XCTFail("The reopened collection repeated an unacknowledged MKCOL")
                } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
            } else {
                let admitted = try await prepare()
                let reopened = try await prepare()
                XCTAssertEqual(reopened, admitted)
                XCTAssertEqual(reopened.bytes, Int64(bytes.count))
                XCTAssertEqual(reopened.final.lastPathComponent, "clip.mp4")
            }
            let requests = await transport.requestCount()
            XCTAssertEqual(requests, 4)
        }
    }

    private struct NextcloudPartWriter: DAVGenericFileUploadTransport {
        let reply: (URLRequest, Data) throws -> BoundedHTTPResponse

        func put(_ request: URLRequest, body: DAVOriginalUploadBody) async throws -> BoundedHTTPResponse {
            var bytes = Data()
            try await body { bytes.append($0) }
            return try reply(request, bytes)
        }
    }

    func testNativeNextcloudPartsRecoverReadbackAndOnlySendProvenMissingBytes() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let namesService = "test.names." + UUID().uuidString
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .nextcloud, davAktiv: true, server: "https://cloud.example/cloud", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let videos = accountRow("/cloud/remote.php/dav/files/person/Videos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let transport = AccountScriptTransport([accountXML(videos), .init(status: 404), .init(status: 404), .init(status: 201)])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let status = await service.status()
        let revision = try XCTUnwrap(status.revision)
        let source = try localFolderFixture()
        let profile = try localFolderFixture()
        let first = Data(repeating: 0x54, count: Int(DAVNextcloudFileUploadIntent.chunkBytes))
        let tail = Data([0, 0x24, 0xf0])
        try AtomicStore.write(first + tail, to: source.appendingPathComponent("clip.mp4"))
        let picker = AccountFolderPicker(source)
        let grant = try await service.chooseAndSaveFileFolder(["Videos"], direction: .videoUpload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let editor = try XCTUnwrap(grant?.revision)
        let originals = try await service.listFileUploadOriginals(.videoUpload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders)
        let original = try XCTUnwrap(originals.first)
        let intent = try await service.prepareNextcloudFileUploadOriginal(original, direction: .videoUpload,
            expectedRevision: revision, expectedFolderRevision: editor, bookSession: ticket, folders: folders,
            profileDirectory: profile, names: DAVFileUploadNameStore(operations: operations, service: namesService), keys: keys)
        let root = accountRow(intent.collection.absoluteString, "<d:resourcetype><d:collection/></d:resourcetype>")
        let firstRow = accountRow("00001", "<d:resourcetype/><d:getcontentlength>\(first.count)</d:getcontentlength><d:getetag>\"one\"</d:getetag>")
        let tailRow = accountRow("00002", "<d:resourcetype/><d:getcontentlength>\(tail.count)</d:getcontentlength><d:getetag>\"two\"</d:getetag>")
        var sent: [String] = []
        func send(_ reply: @escaping (URLRequest, Data) throws -> BoundedHTTPResponse) async throws -> [Int: DAVNextcloudChunkReceipt] {
            try await service.sendNextcloudFileUploadOriginal(original, direction: .videoUpload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile,
                names: DAVFileUploadNameStore(operations: operations, service: namesService), keys: keys,
                writer: NextcloudPartWriter { request, bytes in
                    sent.append(try XCTUnwrap(request.url?.lastPathComponent))
                    XCTAssertEqual(request.httpMethod, "PUT")
                    XCTAssertEqual(request.value(forHTTPHeaderField: "If-None-Match"), "*")
                    XCTAssertEqual(request.value(forHTTPHeaderField: "Destination"), intent.stage.absoluteString)
                    XCTAssertEqual(request.value(forHTTPHeaderField: "Content-Length"), String(bytes.count))
                    return try reply(request, bytes)
                })
        }
        await transport.enqueue([accountXML(root), .init(status: 503)])
        do {
            _ = try await send { _, bytes in
                XCTAssertEqual(bytes, first)
                return .init(status: 201, headers: ["ETag": "\"one\""])
            }
            XCTFail("Failed readback completed the upload")
        } catch { XCTAssertEqual(error as? DAVError, .httpStatus(503)) }

        await transport.enqueue([accountXML(firstRow), accountXML(root + firstRow)])
        do {
            _ = try await send { _, bytes in
                XCTAssertEqual(bytes, tail)
                throw DAVError.timeout
            }
            XCTFail("A lost PUT reply completed the upload")
        } catch { XCTAssertEqual(error as? DAVError, .timeout) }

        await transport.enqueue([accountXML(root + firstRow + tailRow)])
        do {
            _ = try await send { _, _ in
                XCTFail("A visible unacknowledged part was resent")
                return .init(status: 412)
            }
            XCTFail("A visible unacknowledged part was accepted")
        } catch { XCTAssertEqual(error as? DAVError, .invalidResponse) }

        await transport.enqueue([accountXML(root + firstRow), accountXML(tailRow), accountXML(root + firstRow + tailRow)])
        let receipts = try await send { _, bytes in
            XCTAssertEqual(bytes, tail)
            return .init(status: 201)
        }
        XCTAssertEqual(receipts, [1: .init(bytes: Int64(first.count), strongETag: "\"one\""),
                                  2: .init(bytes: Int64(tail.count), strongETag: "\"two\"")])
        XCTAssertEqual(sent, ["00001", "00002", "00002"])
        let requests = await transport.requestCount()
        XCTAssertEqual(requests, 12)
    }

    func testNativeNextcloudAssemblyNeverRepeatsMOVEAndRequiresFullStageReadback() async throws {
        try await exerciseNextcloudPublication([(false, nil), (true, nil)])
    }

    func testNativeNextcloudFinalRecordsOnlyAcknowledgedOriginalAndNeverRepeatsMOVE() async throws {
        try await exerciseNextcloudPublication([(false, false), (false, true)])
    }

    func testNativeNextcloudReplacementPromotesOnlyTheConfirmedPendingVersion() async throws {
        try await exerciseNextcloudPublication([(false, false)], replaceWithConflict: false)
        try await exerciseNextcloudPublication([(false, false)], replaceWithConflict: true)
    }

    func testNativeNextcloudDeletionRequiresOptInAndOwnReplyBeforeReadding() async throws {
        try await exerciseNextcloudPublication([(false, false)], deleteWithLostReply: false)
        try await exerciseNextcloudPublication([(false, false)], deleteWithLostReply: true)
    }

    private func exerciseNextcloudPublication(_ scenarios: [(loseAssembly: Bool, loseFinal: Bool?)],
        replaceWithConflict: Bool? = nil, deleteWithLostReply: Bool? = nil) async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let config = try DAVAccountConfiguration(kontoArt: .nextcloud, davAktiv: true, server: "https://cloud.example/cloud", benutzer: "person")
        let videos = accountRow("/cloud/remote.php/dav/files/person/Videos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let originalBytes = Data([0, 0x81, 0x2a])
        let free = BoundedHTTPResponse(status: 404)
        let tag = "\"assembled\""
        let found = BoundedHTTPResponse(status: 200, headers: ["Content-Length": "3", "ETag": tag])
        for (loseAcknowledgement, loseFinal) in scenarios {
            let configuration = AccountMemoryConfiguration()
            configuration.value = config
            let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
            let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
            let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
            let namesService = "test.names." + UUID().uuidString
            try credentials.write("fixture-secret", for: config.identity)
            let transport = AccountScriptTransport([accountXML(videos), free, free, .init(status: 201)])
            let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
            try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
            let ticket = try service.captureBookSession()
            let status = await service.status()
            let revision = try XCTUnwrap(status.revision)
            let source = try localFolderFixture()
            let profile = try localFolderFixture()
            try AtomicStore.write(originalBytes, to: source.appendingPathComponent("clip.mp4"))
            let picker = AccountFolderPicker(source)
            let grant = try await service.chooseAndSaveFileFolder(["Videos"], direction: .videoUpload, expectedRevision: revision,
                expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
            let editor = try XCTUnwrap(grant?.revision)
            let originals = try await service.listFileUploadOriginals(.videoUpload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders)
            let original = try XCTUnwrap(originals.first)
            let intent = try await service.prepareNextcloudFileUploadOriginal(original, direction: .videoUpload,
                expectedRevision: revision, expectedFolderRevision: editor, bookSession: ticket, folders: folders,
                profileDirectory: profile, names: DAVFileUploadNameStore(operations: operations, service: namesService), keys: keys)
            let root = accountRow(intent.collection.absoluteString, "<d:resourcetype><d:collection/></d:resourcetype>")
            let part = accountRow("00001", "<d:resourcetype/><d:getcontentlength>3</d:getcontentlength><d:getetag>\"part\"</d:getetag>")
            let moveReply = loseAcknowledgement ? BoundedHTTPResponse(status: 503) : .init(status: 201, headers: ["ETag": tag])
            await transport.enqueue([accountXML(root), accountXML(part), accountXML(root + part), free, free, moveReply, found, found])
            await transport.beforeReply(10) {
                let request = await transport.lastRequest()
                XCTAssertEqual(request?.method, "MOVE")
                XCTAssertEqual(request?.url.absoluteString, intent.assemblySource.absoluteString)
                XCTAssertEqual(request?.headers["Overwrite"], "F")
                XCTAssertEqual(request?.headers["Destination"], intent.stage.absoluteString)
                XCTAssertEqual(request?.headers["OC-Total-Length"], "3")
            }
            var puts = 0
            func assemble(readback: Data) async throws -> DAVNextcloudAssemblyResult {
                try await service.assembleNextcloudFileUploadOriginal(original, direction: .videoUpload, expectedRevision: revision,
                    expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile,
                    names: DAVFileUploadNameStore(operations: operations, service: namesService), keys: keys,
                    writer: NextcloudPartWriter { _, bytes in
                        puts += 1
                        XCTAssertEqual(bytes, originalBytes)
                        return .init(status: 201)
                    },
                    stream: ScriptedDAVOriginalStream(response: found, blocks: [readback]))
            }
            if loseAcknowledgement {
                do {
                    _ = try await assemble(readback: originalBytes)
                    XCTFail("An unanswered assembly MOVE was acknowledged")
                } catch { XCTAssertEqual(error as? DAVError, .httpStatus(503)) }
            }
            let result = try await assemble(readback: originalBytes)
            XCTAssertEqual(result, loseAcknowledgement ? .matched : .acknowledged(strongStageETag: tag))
            do {
                _ = try await assemble(readback: Data([0, 0x81, 0x2b]))
                XCTFail("Different bytes with the same ETag passed assembly readback")
            } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .digestMismatch) }
            XCTAssertEqual(puts, 1)
            let requests = await transport.requestCount()
            XCTAssertEqual(requests, 12)
            let last = await transport.lastRequest()
            XCTAssertEqual(last?.method, "HEAD")
            XCTAssertEqual(last?.url.absoluteString, intent.stage.absoluteString)
            guard let loseFinal else { continue }
            let destinationReply = loseFinal ? BoundedHTTPResponse(status: 503) : .init(status: 201, headers: ["ETag": tag])
            await transport.enqueue([found, free, destinationReply, found, found])
            await transport.beforeReply(15) {
                let request = await transport.lastRequest()
                XCTAssertEqual(request?.method, "MOVE")
                XCTAssertEqual(request?.url.absoluteString, intent.stage.absoluteString)
                XCTAssertEqual(request?.headers["Overwrite"], "F")
                XCTAssertEqual(request?.headers["Destination"], intent.final.absoluteString)
                XCTAssertEqual(request?.headers["If-Match"], tag)
            }
            let names = DAVFileUploadNameStore(operations: operations, service: namesService)
            func publish(readback: Data) async throws -> DAVFileOriginalJobResult {
                try await service.publishNextcloudFileUploadOriginal(original, direction: .videoUpload, expectedRevision: revision,
                    expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, names: names, keys: keys,
                    writer: NextcloudPartWriter { _, _ in
                        XCTFail("Publishing an assembled original repeated PUT")
                        return .init(status: 412)
                    }, stream: ScriptedDAVOriginalStream(response: found, blocks: [readback]))
            }
            if loseFinal {
                do {
                    _ = try await publish(readback: originalBytes)
                    XCTFail("A lost final MOVE was acknowledged")
                } catch { XCTAssertEqual(error as? DAVError, .httpStatus(503)) }
            }
            let published = try await publish(readback: originalBytes)
            XCTAssertEqual(published, loseFinal ? .matched : .published)
            let authority = DAVFileFolderAuthority(direction: .videoUpload, accountRevision: revision, folderRevision: editor, bookSession: ticket)
            let selection = DAVFileUploadSelection(folder: try XCTUnwrap(grant?.localFolder), grantID: try XCTUnwrap(grant?.grantID),
                authority: authority, remote: ["Videos"])
            let reservation = try names.reservation(profile: configuration.revisionNamespace, directory: profile,
                selection: selection, original: original, allowCreate: false)
            let proof = try names.acknowledged(matching: reservation)
            if loseFinal {
                XCTAssertNil(proof)
            } else {
                XCTAssertEqual(proof?.stageID, intent.id)
                XCTAssertEqual(proof?.finalURL, intent.final.absoluteString)
                XCTAssertEqual(proof?.strongETag, tag)
                XCTAssertEqual(proof?.localOriginal, original.deletionWitness)
            }
            do {
                _ = try await publish(readback: Data([0, 0x81, 0x2b]))
                XCTFail("Same tag without exact final bytes passed readback")
            } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .digestMismatch) }
            let finalRequests = await transport.requestCount()
            XCTAssertEqual(finalRequests, 17)
            let lastFinal = await transport.lastRequest()
            XCTAssertEqual(lastFinal?.method, "HEAD")
            XCTAssertEqual(lastFinal?.url.absoluteString, intent.final.absoluteString)
            if let deleteWithLostReply {
                let oldProof = try XCTUnwrap(proof)
                func remove(using folderEditor: UUID) async throws -> DAVFileUploadNameStore.DeletionPhase {
                    try await service.deletePublishedNextcloudFileUploadOriginal(named: original.name, expectedStageID: oldProof.stageID,
                        direction: .videoUpload, expectedRevision: revision, expectedFolderRevision: folderEditor, bookSession: ticket,
                        folders: folders, profileDirectory: profile, names: names,
                        stream: ScriptedDAVOriginalStream(response: found, blocks: [originalBytes]))
                }
                do {
                    _ = try await remove(using: editor)
                    XCTFail("The disabled deletion grant admitted a DELETE")
                } catch { XCTAssertEqual(error as? DAVError, .resourceScopeRejected) }
                let enabled = try await service.setFileFolderApplyDeletions(true, direction: .videoUpload, expectedRevision: revision,
                    expectedFolderRevision: editor, bookSession: ticket, folders: folders)
                let deletionEditor = try XCTUnwrap(enabled.revision)
                do {
                    _ = try await remove(using: deletionEditor)
                    XCTFail("The original was still present in the native folder")
                } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
                let file = source.appendingPathComponent(original.name)
                try FileManager.default.removeItem(at: file)
                await transport.enqueue([found, .init(status: deleteWithLostReply ? 503 : 204), free])
                await transport.beforeReply(19) {
                    let request = await transport.lastRequest()
                    XCTAssertEqual(request?.method, "DELETE")
                    XCTAssertEqual(request?.url.absoluteString, intent.final.absoluteString)
                    XCTAssertEqual(request?.headers["If-Match"], tag)
                }
                if deleteWithLostReply {
                    do {
                        _ = try await remove(using: deletionEditor)
                        XCTFail("An unanswered DELETE gained re-add rights")
                    } catch { XCTAssertEqual(error as? DAVError, .httpStatus(503)) }
                }
                let phase = try await remove(using: deletionEditor)
                XCTAssertEqual(phase, deleteWithLostReply ? .absentWithoutAcknowledgement : .confirmed)
                try AtomicStore.write(originalBytes, to: file)
                let reappeared = try await service.listFileUploadOriginals(.videoUpload, expectedRevision: revision,
                    expectedFolderRevision: deletionEditor, bookSession: ticket, folders: folders)
                let fresh = try XCTUnwrap(reappeared.first)
                var recreatedPuts = 0
                func readd() async throws -> DAVFileOriginalJobResult {
                    try await service.publishNextcloudFileUploadOriginal(fresh, direction: .videoUpload, expectedRevision: revision,
                        expectedFolderRevision: deletionEditor, bookSession: ticket, folders: folders, profileDirectory: profile,
                        names: names, keys: keys, writer: NextcloudPartWriter { _, bytes in
                            recreatedPuts += 1
                            XCTAssertEqual(bytes, originalBytes)
                            return .init(status: 201)
                        }, stream: ScriptedDAVOriginalStream(response: found, blocks: [originalBytes]))
                }
                if deleteWithLostReply {
                    do {
                        _ = try await readd()
                        XCTFail("HEAD 404 stood in for the missing DELETE acknowledgement")
                    } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
                } else {
                    await transport.enqueue([found, free, free, .init(status: 201)])
                    do {
                        _ = try await readd()
                        XCTFail("An occupied file was adopted as the confirmed re-add")
                    } catch { XCTAssertEqual(error as? DAVError, .conflict(status: 412)) }
                    await transport.beforeReply(24) {
                        let request = await transport.lastRequest()
                        let collection = try XCTUnwrap(request?.url)
                        XCTAssertEqual(request?.method, "MKCOL")
                        XCTAssertNotEqual(collection, intent.collection)
                        let root = accountRow(collection.absoluteString, "<d:resourcetype><d:collection/></d:resourcetype>")
                        await transport.enqueue([accountXML(root), accountXML(part), accountXML(root + part), free, free,
                            .init(status: 201, headers: ["ETag": tag]), found, free, .init(status: 201, headers: ["ETag": tag]), found])
                    }
                    let result = try await readd()
                    XCTAssertEqual(result, .published)
                    XCTAssertThrowsError(try names.reservation(profile: configuration.revisionNamespace, directory: profile,
                        selection: selection, original: fresh, allowCreate: false)) { error in
                        XCTAssertEqual(error as? DAVError, .resourceScopeRejected)
                    }
                    let activeAuthority = DAVFileFolderAuthority(direction: .videoUpload, accountRevision: revision,
                        folderRevision: deletionEditor, bookSession: ticket)
                    let activeSelection = DAVFileUploadSelection(folder: try XCTUnwrap(enabled.localFolder),
                        grantID: try XCTUnwrap(enabled.grantID), authority: activeAuthority, remote: ["Videos"])
                    let current = try names.reservation(profile: configuration.revisionNamespace, directory: profile,
                        selection: activeSelection, original: fresh, allowCreate: false)
                    XCTAssertNotEqual(current.id, oldProof.stageID)
                    XCTAssertEqual(try names.acknowledged(matching: current)?.finalURL, intent.final.absoluteString)
                }
                XCTAssertEqual(recreatedPuts, deleteWithLostReply ? 0 : 1)
                let deletionRequests = await transport.requestCount()
                XCTAssertEqual(deletionRequests, deleteWithLostReply ? 20 : 34)
                continue
            }
            guard let replaceWithConflict else { continue }
            let oldProof = try XCTUnwrap(proof)
            let replacementBytes = Data([0, 0x81, 0x6a])
            try AtomicStore.write(replacementBytes, to: source.appendingPathComponent("clip.mp4"))
            let edited = try await service.listFileUploadOriginals(.videoUpload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders)
            let replacement = try XCTUnwrap(edited.first)
            let stageTag = "\"next-stage\""
            let replacementTag = "\"edited\""
            let stageFound = BoundedHTTPResponse(status: 200, headers: ["ETag": stageTag, "Content-Length": "3"])
            let replacementFound = BoundedHTTPResponse(status: 200, headers: ["ETag": replacementTag, "Content-Length": "3"])
            let update = replaceWithConflict ? BoundedHTTPResponse(status: 412) : .init(status: 204, headers: ["ETag": replacementTag])
            await transport.enqueue([found, free, .init(status: 201)])
            await transport.beforeReply(20) {
                let request = await transport.lastRequest()
                let collection = try XCTUnwrap(request?.url)
                XCTAssertEqual(request?.method, "MKCOL")
                XCTAssertNotEqual(collection, intent.collection)
                let stage = try XCTUnwrap(request?.headers["Destination"])
                XCTAssertNotEqual(stage, intent.stage.absoluteString)
                let root = accountRow(collection.absoluteString, "<d:resourcetype><d:collection/></d:resourcetype>")
                await transport.enqueue([accountXML(root), accountXML(part), accountXML(root + part), found, free,
                    .init(status: 201, headers: ["ETag": stageTag]), stageFound, found, update])
                await transport.enqueue(replaceWithConflict ? [found] : [replacementFound, replacementFound])
                await transport.beforeReply(29) {
                    let request = await transport.lastRequest()
                    XCTAssertEqual(request?.method, "MOVE")
                    XCTAssertEqual(request?.url.absoluteString, stage)
                    XCTAssertEqual(request?.headers["Destination"], intent.final.absoluteString)
                    XCTAssertEqual(request?.headers["Overwrite"], "T")
                    XCTAssertEqual(request?.headers["If-Match"], stageTag)
                    XCTAssertEqual(request?.headers["If"], "<\(stage)> ([\(stageTag)]) <\(intent.final.absoluteString)> ([\(tag)])")
                }
            }
            var editedPuts = 0
            func replace() async throws -> DAVFileOriginalJobResult {
                try await service.publishNextcloudFileUploadOriginal(replacement, direction: .videoUpload, expectedRevision: revision,
                    expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, names: names, keys: keys,
                    writer: NextcloudPartWriter { _, bytes in
                        editedPuts += 1
                        XCTAssertEqual(bytes, replacementBytes)
                        return .init(status: 201)
                    }, stream: FilePassStream { request in
                        switch try XCTUnwrap(request.value(forHTTPHeaderField: "If-Match")) {
                        case tag: return ScriptedDAVOriginalStream(response: found, blocks: [originalBytes])
                        case stageTag: return ScriptedDAVOriginalStream(response: stageFound, blocks: [replacementBytes])
                        case replacementTag: return ScriptedDAVOriginalStream(response: replacementFound, blocks: [replacementBytes])
                        default: throw DAVError.invalidResponse
                        }
                    })
            }
            if replaceWithConflict {
                do {
                    _ = try await replace()
                    XCTFail("A late collision was promoted")
                } catch { XCTAssertEqual(error as? DAVError, .conflict(status: 412)) }
                do {
                    _ = try await replace()
                    XCTFail("The unchanged predecessor matched the pending bytes")
                } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .digestMismatch) }
                let pending = try names.reservation(profile: configuration.revisionNamespace, directory: profile,
                    selection: selection, original: replacement, allowCreate: false, mode: .replace)
                XCTAssertEqual(pending.predecessor, oldProof)
                XCTAssertNil(try names.acknowledged(matching: pending))
            } else {
                let updated = try await replace()
                let opened = try await replace()
                XCTAssertEqual(updated, .published)
                XCTAssertEqual(opened, .published)
                let current = try names.reservation(profile: configuration.revisionNamespace, directory: profile,
                    selection: selection, original: replacement, allowCreate: false)
                XCTAssertNotEqual(current.id, oldProof.stageID)
                XCTAssertEqual(try names.acknowledged(matching: current)?.strongETag, replacementTag)
            }
            XCTAssertEqual(editedPuts, 1)
            let updatedRequests = await transport.requestCount()
            XCTAssertEqual(updatedRequests, replaceWithConflict ? 30 : 31)
        }
    }

    func testNativeGenericUploadJobDoesNotRepeatUnansweredPUTOrMOVE() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let namesService = "test.names." + UUID().uuidString
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let collection = accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let bytes = Data("original upload job".utf8)
        let tag = "\"fixture-original\""
        let found = BoundedHTTPResponse(status: 200, headers: ["Content-Length": String(bytes.count), "ETag": tag])
        let free = BoundedHTTPResponse(status: 404)
        let transport = AccountScriptTransport([accountXML(collection), free, free, found, free, found])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let status = await service.status()
        let revision = try XCTUnwrap(status.revision)
        let source = try localFolderFixture()
        let profile = try localFolderFixture()
        try AtomicStore.write(bytes, to: source.appendingPathComponent("photo.jpg"))
        let picker = AccountFolderPicker(source)
        let grant = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let editor = try XCTUnwrap(grant?.revision)
        let originals = try await service.listFileUploadOriginals(.photoUpload, expectedRevision: revision, expectedFolderRevision: editor,
            bookSession: ticket, folders: folders)
        let original = try XCTUnwrap(originals.first)
        let final = try XCTUnwrap(URL(string: "https://cloud.example/files/Photos/photo.jpg"))
        var sends: [URL] = []
        var reads: [URL] = []
        let writer = UnansweredGenericUploadJobPut(expected: bytes) { sends.append($0) }
        func run() async throws -> DAVGenericFileUploadPublication {
            try await service.runGenericFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile,
                names: DAVFileUploadNameStore(operations: operations, service: namesService), keys: keys, writer: writer,
                stream: ScriptedDAVOriginalStream(response: found, blocks: [bytes]) { request in
                    XCTAssertEqual(request.value(forHTTPHeaderField: "If-Match"), tag)
                    if let url = request.url { reads.append(url) }
                })
        }
        do {
            _ = try await run()
            XCTFail("Unanswered PUT completed")
        } catch { XCTAssertEqual(error as? DAVError, .timeout) }
        let uploaded = try XCTUnwrap(sends.first)
        await transport.beforeReply(6) {
            let request = await transport.lastRequest()
            XCTAssertEqual(request?.method, "MOVE")
            XCTAssertEqual(request?.url, uploaded)
            XCTAssertEqual(request?.headers["Destination"], final.absoluteString)
            throw DAVError.timeout
        }
        do {
            _ = try await run()
            XCTFail("Unanswered MOVE completed")
        } catch { XCTAssertEqual(error as? DAVError, .timeout) }
        XCTAssertEqual(reads, [uploaded])
        let recovered = try await run()
        XCTAssertEqual(recovered, .matched)
        XCTAssertEqual(sends, [uploaded])
        XCTAssertEqual(reads, [uploaded, final])
        let requests = await transport.requestCount()
        XCTAssertEqual(requests, 7)
    }

    func testNativeGenericUploadJobRemembersEqualFinalWithoutMutationAuthority() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let namesService = "test.names." + UUID().uuidString
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let collection = accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let bytes = Data("existing equal original".utf8)
        let tag = "\"foreign-original\""
        let found = BoundedHTTPResponse(status: 200, headers: ["Content-Length": String(bytes.count), "ETag": tag])
        let transport = AccountScriptTransport([accountXML(collection), found, found, found, .init(status: 404)])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let status = await service.status()
        let revision = try XCTUnwrap(status.revision)
        let source = try localFolderFixture()
        let profile = try localFolderFixture()
        try AtomicStore.write(bytes, to: source.appendingPathComponent("photo.jpg"))
        let picker = AccountFolderPicker(source)
        let grant = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoUpload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let editor = try XCTUnwrap(grant?.revision)
        let originals = try await service.listFileUploadOriginals(.photoUpload, expectedRevision: revision, expectedFolderRevision: editor,
            bookSession: ticket, folders: folders)
        let original = try XCTUnwrap(originals.first)
        let final = try XCTUnwrap(URL(string: "https://cloud.example/files/Photos/photo.jpg"))
        let writer = UnansweredGenericUploadJobPut(expected: bytes) { _ in XCTFail("An equal final admitted PUT") }
        var reads: [URL] = []
        func run() async throws -> DAVGenericFileUploadPublication {
            try await service.runGenericFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile,
                names: DAVFileUploadNameStore(operations: operations, service: namesService), keys: keys, writer: writer,
                stream: ScriptedDAVOriginalStream(response: found, blocks: [bytes]) { request in
                    XCTAssertEqual(request.httpMethod, "GET")
                    XCTAssertEqual(request.value(forHTTPHeaderField: "If-Match"), tag)
                    if let url = request.url { reads.append(url) }
                })
        }
        let initial = try await run()
        let reopening = try await run()
        XCTAssertEqual(initial, .matched)
        XCTAssertEqual(reopening, .matched)
        do {
            _ = try await run()
            XCTFail("A remembered match recreated a missing final")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        do {
            _ = try await service.prepareGenericFileUploadOriginal(original, direction: .photoUpload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile,
                names: DAVFileUploadNameStore(operations: operations, service: namesService), keys: keys)
            XCTFail("A remembered match admitted an upload reservation")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        XCTAssertEqual(reads, [final, final])
        let lastRequest = await transport.lastRequest()
        XCTAssertEqual(lastRequest?.method, "HEAD")
        XCTAssertEqual(lastRequest?.url, final)
        let requests = await transport.requestCount()
        XCTAssertEqual(requests, 5)
    }

    func testNativeGenericUploadDoesNotHandOffDamagedFinalBlock() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let configuration = AccountMemoryConfiguration()
        let service = DAVAccountService(configuration: configuration)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let source = try localFolderFixture()
        let folder = try DAVFileLocalFolder(selectedURL: source, direction: .photoUpload)
        let data = Data(repeating: 0x32, count: DAVFileOriginalStage.blockBytes)
        let last = Data("verified last block".utf8)
        try AtomicStore.write(data + last, to: source.appendingPathComponent("original.jpg"))
        let authority = DAVFileFolderAuthority(direction: .photoUpload, accountRevision: "fixture", folderRevision: UUID(), bookSession: ticket)
        let selection = DAVFileUploadSelection(folder: folder, grantID: UUID(), authority: authority, remote: ["Photos"])
        let candidates = try await selection.originals(requireCurrent: {})
        let original = try XCTUnwrap(candidates.first)
        let scope = try DAVFileOriginalStageScope(profile: configuration.revisionNamespace, selection: selection, original: original)
        let profile = try localFolderFixture()
        let id = UUID()
        let stage = try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: scope, create: true, keys: keys)
        try stage.append(data)
        try stage.append(last)
        try await stage.complete(DAVFileOriginalRead(bytes: original.bytes, sha256: Self.originalDigest(data + last)), requireCurrent: {})
        let client = try DAVClient(server: "https://cloud.example/files", username: "person", password: "fixture", accountType: .genericDAV)
        func intent(_ id: UUID) throws -> DAVGenericFileUploadIntent {
            try client.genericFileUploadIntent(name: original.name, under: selection.remote, direction: .photoUpload, id: id)
        }
        _ = try await stage.prepareGenericUpload(requireCurrent: {}, makeIntent: intent, requireAvailable: { _ in })
        let tail = profile.appendingPathComponent("DAVUploadOriginal-\(id.uuidString)/block-\(data.count).enc")
        var delivered = Data()
        do {
            try await stage.sendGenericUpload(requireCurrent: {}, makeIntent: intent, requireAvailable: { _ in }) { _, count, body in
                XCTAssertEqual(count, original.bytes)
                try await body { block in
                    delivered.append(block)
                    if delivered.count == data.count {
                        var ciphertext = try Data(contentsOf: tail)
                        ciphertext[ciphertext.startIndex] ^= 1
                        try AtomicStore.write(ciphertext, to: tail)
                    }
                }
                XCTFail("Damaged final block was accepted")
                return .init(status: 201)
            }
            XCTFail("Damaged upload became acknowledged")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .corrupt) }
        XCTAssertEqual(delivered, data)
    }

    func testNativeUnversionedOriginalRestartsWithFullGETAndFreshBytes() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let old = Data(repeating: 0x21, count: DAVFileOriginalStage.blockBytes)
        let fresh = Data(repeating: 0x42, count: old.count)
        let tail = Data("restarted original".utf8)
        let bytes = fresh + tail
        let tag = "W/\"photo\""
        let collection = accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let item = accountRow("/files/Photos/photo.jpg", "<d:resourcetype/><d:getcontentlength>\(bytes.count)</d:getcontentlength><d:getetag>\(tag)</d:getetag>")
        let transport = AccountScriptTransport([accountXML(collection), accountXML(collection + item)])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let account = await service.status()
        let revision = try XCTUnwrap(account.revision)
        let destination = try localFolderFixture()
        let picker = AccountFolderPicker(destination)
        let selection = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoDownload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let editor = try XCTUnwrap(selection?.revision)
        let grant = try XCTUnwrap(selection?.grantID)
        let originals = try await service.listFileDownloadOriginals(.photoDownload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders)
        let original = try XCTUnwrap(originals.first)
        XCTAssertNil(original.strongETag)
        let profile = try localFolderFixture()
        let lookup = try await service.lookupFileDownloadStage(original, direction: .photoDownload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, keys: keys)
        let id = lookup.id
        let directory = profile.appendingPathComponent("DAVOriginal-\(id.uuidString)")
        let oldBlock = directory.appendingPathComponent("block-0.enc")
        let full = BoundedHTTPResponse(status: 200, headers: ["Content-Length": String(bytes.count), "ETag": tag])
        func download(restart: Bool, stream: ScriptedDAVOriginalStream) async throws -> DAVFileOriginalRead {
            try await service.stageFileDownloadOriginal(original, direction: .photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: id,
                restartUnversioned: restart, keys: keys, stream: stream)
        }
        do {
            _ = try await download(restart: false, stream: ScriptedDAVOriginalStream(response: full, blocks: [old], terminalError: .timeout))
            XCTFail("Interrupted download became complete")
        } catch { XCTAssertEqual(error as? DAVError, .timeout) }
        let oldCiphertext = try Data(contentsOf: oldBlock)
        let result = try await download(restart: true, stream: ScriptedDAVOriginalStream(response: full, blocks: [fresh, tail]) { request in
            XCTAssertEqual(request.httpMethod, "GET")
            XCTAssertEqual(request.url, original.href)
            XCTAssertEqual(request.value(forHTTPHeaderField: "Accept-Encoding"), "identity")
            XCTAssertNil(request.value(forHTTPHeaderField: "Range"))
            XCTAssertNil(request.value(forHTTPHeaderField: "If-Match"))
            XCTAssertNil(request.value(forHTTPHeaderField: "If-Range"))
            XCTAssertFalse(FileManager.default.fileExists(atPath: oldBlock.path))
        })
        XCTAssertEqual(result, DAVFileOriginalRead(bytes: Int64(bytes.count), sha256: Self.originalDigest(bytes)))
        do {
            _ = try await download(restart: true, stream: ScriptedDAVOriginalStream(response: full, blocks: [fresh, tail]) { _ in
                XCTFail("A complete stage issued another GET")
            })
            XCTFail("Complete stage was reset")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        let names = DAVFileDownloadNameStore(operations: operations, service: "test.download-names." + UUID().uuidString)
        func runJob(_ first: Data) async throws -> DAVFileOriginalJobResult {
            try await service.runFileDownloadOriginal(original, direction: .photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, names: names, keys: keys,
                stream: ScriptedDAVOriginalStream(response: full, blocks: [first, tail]) { request in
                    XCTAssertEqual(request.httpMethod, "GET")
                    XCTAssertEqual(request.url, original.href)
                    XCTAssertNil(request.value(forHTTPHeaderField: "Range"))
                    XCTAssertNil(request.value(forHTTPHeaderField: "If-Match"))
                })
        }
        do {
            _ = try await runJob(old)
            XCTFail("Changed unversioned bytes admitted a stale stage for publication")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .digestMismatch) }
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: destination.path), [])
        let published = try await runJob(fresh)
        XCTAssertEqual(published, .published)
        let final = destination.appendingPathComponent(original.name)
        XCTAssertEqual(try Data(contentsOf: final), bytes)
        do {
            _ = try await runJob(old)
            XCTFail("Changed unversioned bytes were reported as already published")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .digestMismatch) }
        XCTAssertEqual(try Data(contentsOf: final), bytes)
        let requests = await transport.requestCount()
        XCTAssertEqual(requests, 2, "Only the collection verification and listing use the metadata transport")
        let scope = try DAVFileOriginalStageScope(profile: configuration.revisionNamespace, grant: grant, direction: .photoDownload, original: original)
        let reopened = try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: scope, create: false, keys: keys)
        let verified = try await reopened.verifiedOriginal(requireCurrent: {})
        XCTAssertEqual(verified, result)
        let files = try FileManager.default.contentsOfDirectory(atPath: directory.path)
        let current = try XCTUnwrap(files.first { $0.hasPrefix("generation-") && $0.hasSuffix("-block-0.enc") })
        try AtomicStore.write(oldCiphertext, to: directory.appendingPathComponent(current))
        do {
            _ = try await reopened.verifiedOriginal(requireCurrent: {})
            XCTFail("Retired-generation ciphertext authenticated at the new offset")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .corrupt) }
    }

    func testNativeUnversionedResetReopensWithZeroProgressAndNoWriter() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let profile = try localFolderFixture()
        let block = Data(repeating: 0x67, count: DAVFileOriginalStage.blockBytes)
        let tail = Data("last".utf8)
        let original = DAVFileDownloadOriginal(name: "photo.jpg", href: URL(string: "https://cloud.example/Photos/photo.jpg")!,
                                               size: Int64(block.count * 2 + tail.count), strongETag: nil)
        let scope = try DAVFileOriginalStageScope(profile: "fixture", grant: UUID(), direction: .photoDownload, original: original)
        let id = UUID()
        let directory = profile.appendingPathComponent("DAVOriginal-\(id.uuidString)")
        let first = directory.appendingPathComponent("block-0.enc")
        let second = directory.appendingPathComponent("block-\(block.count).enc")
        let unrelated = directory.appendingPathComponent("unrelated.enc")
        do {
            let stage = try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: scope, create: true, keys: keys)
            try stage.append(block)
            try stage.append(block)
            try AtomicStore.write(tail, to: unrelated)
        }
        do {
            let stage = try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: scope, create: false, keys: keys)
            do {
                try await stage.restartUnversioned {
                    if !FileManager.default.fileExists(atPath: first.path) { throw CancellationError() }
                }
                XCTFail("Interrupted cleanup opened a writer")
            } catch is CancellationError {}
        }
        XCTAssertFalse(FileManager.default.fileExists(atPath: first.path))
        XCTAssertTrue(FileManager.default.fileExists(atPath: second.path))
        let stage = try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: scope, create: false, keys: keys)
        let reset = try await stage.durablePrefix(requireCurrent: {})
        XCTAssertEqual(reset.bytes, 0)
        XCTAssertThrowsError(try stage.append(block)) { XCTAssertEqual($0 as? DAVFileOriginalStageError, .held) }
        try await stage.restartUnversioned(requireCurrent: {})
        XCTAssertFalse(FileManager.default.fileExists(atPath: second.path))
        XCTAssertEqual(try Data(contentsOf: unrelated), tail)
        try stage.append(block)
        try stage.append(block)
        try stage.append(tail)
        let receipt = DAVFileOriginalRead(bytes: original.size, sha256: Self.originalDigest(block + block + tail))
        try await stage.complete(receipt, requireCurrent: {})
        let verified = try await stage.verifiedOriginal(requireCurrent: {})
        XCTAssertEqual(verified, receipt)
    }

    func testNativeFileOriginalTargetReportsAvailableMatchedAndOccupiedWithoutWrites() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let collection = accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let payload = Data("fixture original".utf8)
        let original = accountRow("/files/Photos/photo.jpg", "<d:resourcetype/><d:getcontentlength>\(payload.count)</d:getcontentlength>")
        let transport = AccountScriptTransport([accountXML(collection), accountXML(collection + original)])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let account = await service.status()
        let revision = try XCTUnwrap(account.revision)
        let destination = try localFolderFixture()
        let picker = AccountFolderPicker(destination)
        let selection = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoDownload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let editor = try XCTUnwrap(selection?.revision)
        let originals = try await service.listFileDownloadOriginals(.photoDownload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders)
        let candidate = try XCTUnwrap(originals.first)
        let profile = try localFolderFixture()
        let stage = UUID()
        _ = try await service.stageFileDownloadOriginal(candidate, direction: .photoDownload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: stage, keys: keys,
            stream: ScriptedDAVOriginalStream(response: .init(status: 200), blocks: [payload]))
        func inspect() async throws -> DAVFileOriginalTarget {
            try await service.inspectFileDownloadTarget(candidate, direction: .photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: stage, keys: keys)
        }
        let file = destination.appendingPathComponent("photo.jpg")
        let available = try await inspect()
        XCTAssertEqual(available, .available)
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: destination.path), [])
        try AtomicStore.write(payload, to: file)
        var existing = stat(), after = stat()
        XCTAssertEqual(lstat(file.path, &existing), 0)
        let matched = try await inspect()
        XCTAssertEqual(matched, .matched)
        XCTAssertEqual(lstat(file.path, &after), 0)
        XCTAssertEqual(existing.st_ino, after.st_ino)
        XCTAssertEqual(try Data(contentsOf: file), payload)
        let changed = Data(repeating: 0x31, count: payload.count)
        try AtomicStore.write(changed, to: file)
        let occupied = try await inspect()
        XCTAssertEqual(occupied, .occupied)
        XCTAssertEqual(try Data(contentsOf: file), changed)
        let requests = await transport.requestCount()
        XCTAssertEqual(requests, 2)
    }

    func testNativeFileOriginalTargetRejectsRacedNamesAndAliases() async throws {
        let destination = try localFolderFixture()
        let local = try DAVFileLocalFolder(selectedURL: destination, direction: .photoDownload)
        let payload = Data("fixture original".utf8)
        let receipt = DAVFileOriginalRead(bytes: Int64(payload.count), sha256: Self.originalDigest(payload))
        let name = "photo.jpg"
        let target = destination.appendingPathComponent(name)
        let outside = try localFolderFixture().appendingPathComponent(name)
        try AtomicStore.write(payload, to: outside)
        try FileManager.default.createSymbolicLink(atPath: target.path, withDestinationPath: outside.path)
        let alias = try await local.inspectOriginalTarget(name, verified: receipt, requireCurrent: {})
        XCTAssertEqual(alias, .occupied)
        XCTAssertEqual(try FileManager.default.destinationOfSymbolicLink(atPath: target.path), outside.path)
        try FileManager.default.removeItem(at: target)

        var absentChecks = 0
        let racedName = try await local.inspectOriginalTarget(name, verified: receipt) {
            absentChecks += 1
            if absentChecks == 2 { try AtomicStore.write(payload, to: target) }
        }
        XCTAssertEqual(racedName, .occupied, "A new file must not be reported as a free name")
        let changed = Data(repeating: 0x75, count: payload.count)
        var versionChecks = 0
        let racedBytes = try await local.inspectOriginalTarget(name, verified: receipt) {
            versionChecks += 1
            if versionChecks == 2 { try AtomicStore.write(changed, to: target) }
        }
        XCTAssertEqual(racedBytes, .occupied, "Reading the old inode cannot prove equality of a replacement file")
        XCTAssertEqual(try Data(contentsOf: target), changed)
        XCTAssertEqual(try Data(contentsOf: outside), payload)
    }

    func testNativeFileOriginalStageSealsPreparedTargetWithoutClaimingFinalName() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let folders = DAVFileFolderGrantStore(operations: operations, service: "test.folder." + UUID().uuidString)
        let credentials = KeychainDAVCredentialStore(operations: operations, service: "test.password." + UUID().uuidString)
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let configuration = AccountMemoryConfiguration()
        let config = try DAVAccountConfiguration(kontoArt: .genericDAV, davAktiv: true, server: "https://cloud.example/files", benutzer: "person")
        configuration.value = config
        try credentials.write("fixture-secret", for: config.identity)
        let first = Data(repeating: 0x4b, count: DAVFileOriginalStage.blockBytes)
        let last = Data("private output remainder".utf8)
        let original = first + last
        let collection = accountRow("/files/Photos/", "<d:resourcetype><d:collection/></d:resourcetype>")
        let item = accountRow("/files/Photos/photo.jpg", "<d:resourcetype/><d:getcontentlength>\(original.count)</d:getcontentlength>")
        let transport = AccountScriptTransport([accountXML(collection), accountXML(collection + item)])
        let service = DAVAccountService(configuration: configuration, credentials: credentials, transport: transport)
        try await fixtureAdmitBook(service, namespace: configuration.revisionNamespace)
        let ticket = try service.captureBookSession()
        let account = await service.status()
        let revision = try XCTUnwrap(account.revision)
        let destination = try localFolderFixture()
        let picker = AccountFolderPicker(destination)
        let grant = try await service.chooseAndSaveFileFolder(["Photos"], direction: .photoDownload, expectedRevision: revision,
            expectedFolderRevision: nil, bookSession: ticket, folders: folders, select: { await picker.select() })
        let editor = try XCTUnwrap(grant?.revision)
        let originals = try await service.listFileDownloadOriginals(.photoDownload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders)
        let candidate = try XCTUnwrap(originals.first)
        let profile = try localFolderFixture()
        let id = UUID()
        let verified = try await service.stageFileDownloadOriginal(candidate, direction: .photoDownload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: id, keys: keys,
            stream: ScriptedDAVOriginalStream(response: .init(status: 200), blocks: [first, last]))
        let automaticID = UUID()
        _ = try await service.stageFileDownloadOriginal(candidate, direction: .photoDownload, expectedRevision: revision,
            expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: automaticID, keys: keys,
            stream: ScriptedDAVOriginalStream(response: .init(status: 200), blocks: [first, last]))
        func prepare(stageID: UUID? = nil, rememberMatching: Bool = false) async throws -> DAVFileOriginalPreparation {
            try await service.prepareFileDownloadTarget(candidate, direction: .photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: stageID ?? id,
                rememberMatching: rememberMatching, keys: keys)
        }
        let final = destination.appendingPathComponent("photo.jpg")
        try AtomicStore.write(original, to: final)
        let matched = try await prepare()
        XCTAssertEqual(matched, .matched)
        let remembered = try await prepare(stageID: automaticID, rememberMatching: true)
        XCTAssertEqual(remembered, .matched)
        let stillMatched = try await prepare(stageID: automaticID)
        XCTAssertEqual(stillMatched, .matched)
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: destination.path), ["photo.jpg"])
        try FileManager.default.removeItem(at: final)
        do {
            _ = try await prepare(stageID: automaticID)
            XCTFail("A remembered match recreated a removed destination")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        do {
            _ = try await service.publishFileDownloadTarget(candidate, direction: .photoDownload, expectedRevision: revision,
                expectedFolderRevision: editor, bookSession: ticket, folders: folders, profileDirectory: profile, stageID: automaticID, keys: keys)
            XCTFail("A remembered match granted publication authority")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: destination.path), [])
        let prepared = try await prepare()
        XCTAssertEqual(prepared, .prepared)
        let names = try FileManager.default.contentsOfDirectory(atPath: destination.path)
        XCTAssertEqual(names.count, 1)
        let name = try XCTUnwrap(names.first)
        XCTAssertTrue(name.hasPrefix(".magnolie-dav-") && name.hasSuffix(".pending"))
        let pending = destination.appendingPathComponent(name)
        let copied = try Data(contentsOf: pending)
        XCTAssertEqual(copied, original)
        XCTAssertEqual(Self.originalDigest(copied), verified.sha256)
        var info = stat()
        XCTAssertEqual(lstat(pending.path, &info), 0)
        XCTAssertEqual(info.st_mode & 0o077, 0)
        XCTAssertFalse(FileManager.default.fileExists(atPath: final.path))
        do {
            _ = try await prepare()
            XCTFail("Reopening created another private target")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: destination.path), names)

        let publication = try await service.publishFileDownloadTarget(candidate, direction: .photoDownload,
            expectedRevision: revision, expectedFolderRevision: editor, bookSession: ticket, folders: folders,
            profileDirectory: profile, stageID: id, keys: keys)
        XCTAssertEqual(publication, .published)
        var publishedInfo = stat()
        XCTAssertEqual(lstat(final.path, &publishedInfo), 0)
        XCTAssertEqual(publishedInfo.st_ino, info.st_ino)
        XCTAssertEqual(try Data(contentsOf: final), original)
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: destination.path), ["photo.jpg"])
    }

    func testNativeFileOriginalStageHoldsInterruptedTargetReservationAfterReopen() async throws {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let profile = try localFolderFixture()
        let destination = try localFolderFixture()
        let folder = try DAVFileLocalFolder(selectedURL: destination, direction: .photoDownload)
        let data = Data("original bytes".utf8)
        let original = DAVFileDownloadOriginal(name: "photo.jpg", href: URL(string: "https://cloud.example/Photos/photo.jpg")!,
                                               size: Int64(data.count), strongETag: "\"photo-1\"")
        let scope = try DAVFileOriginalStageScope(profile: "fixture", grant: UUID(), direction: .photoDownload, original: original)
        let id = UUID()
        var stage: DAVFileOriginalStage? = try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: scope, create: true, keys: keys)
        try XCTUnwrap(stage).append(data)
        let receipt = DAVFileOriginalRead(bytes: Int64(data.count), sha256: Self.originalDigest(data))
        try await XCTUnwrap(stage).complete(receipt, requireCurrent: {})
        do {
            _ = try await XCTUnwrap(stage).prepareTarget(in: folder, name: "photo.jpg") {
                let entries = try FileManager.default.contentsOfDirectory(atPath: destination.path)
                if !entries.isEmpty { throw CancellationError() }
            }
            XCTFail("Cancellation after private creation produced a prepared target")
        } catch is CancellationError {}
        stage = nil
        let names = try FileManager.default.contentsOfDirectory(atPath: destination.path)
        XCTAssertEqual(names.count, 1)
        let pending = destination.appendingPathComponent(try XCTUnwrap(names.first))
        XCTAssertEqual(try Data(contentsOf: pending), Data())
        let reopened = try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: scope, create: false, keys: keys)
        do {
            _ = try await reopened.prepareTarget(in: folder, name: "photo.jpg", requireCurrent: {})
            XCTFail("An uncertain durable reservation was repeated")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: destination.path), names)
        XCTAssertFalse(FileManager.default.fileExists(atPath: destination.appendingPathComponent("photo.jpg").path))
    }

    func testNativeFileOriginalPublicationPreservesLateCollisionAndNeverRenamesAgain() async throws {
        let fixture = try await originalPublicationFixture()
        let head = fixture.profile.appendingPathComponent("DAVOriginal-\(fixture.id.uuidString)/head.enc")
        let prepared = try Data(contentsOf: head)
        let foreign = Data("foreign bytes".utf8)
        do {
            let stage = try fixture.reopen()
            let result = try await stage.publishTarget(in: fixture.folder, name: "photo.jpg") {
                if try Data(contentsOf: head) != prepared {
                    try AtomicStore.write(foreign, to: fixture.final)
                }
            }
            XCTAssertEqual(result, .occupied)
        }
        XCTAssertEqual(try Data(contentsOf: fixture.final), foreign)
        XCTAssertEqual(try Data(contentsOf: fixture.pending), fixture.data)
        try FileManager.default.removeItem(at: fixture.final)
        let reopened = try fixture.reopen()
        do {
            _ = try await reopened.publishTarget(in: fixture.folder, name: "photo.jpg", requireCurrent: {})
            XCTFail("Removing a collision authorized another attempt")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        XCTAssertEqual(try Data(contentsOf: fixture.pending), fixture.data)
        XCTAssertFalse(FileManager.default.fileExists(atPath: fixture.final.path))
    }

    func testNativeFileOriginalPublicationRecoversLostReplyOnlyFromExactFinalFile() async throws {
        let fixture = try await originalPublicationFixture()
        var before = stat(), after = stat()
        XCTAssertEqual(lstat(fixture.pending.path, &before), 0)
        do {
            let stage = try fixture.reopen()
            do {
                _ = try await stage.publishTarget(in: fixture.folder, name: "photo.jpg") {
                    if FileManager.default.fileExists(atPath: fixture.final.path) { throw CancellationError() }
                }
                XCTFail("The interrupted call returned publication evidence")
            } catch is CancellationError {}
        }
        XCTAssertFalse(FileManager.default.fileExists(atPath: fixture.pending.path))
        XCTAssertEqual(try Data(contentsOf: fixture.final), fixture.data)
        XCTAssertEqual(lstat(fixture.final.path, &after), 0)
        XCTAssertEqual(after.st_ino, before.st_ino)
        do {
            let reopened = try fixture.reopen()
            let recovered = try await reopened.publishTarget(in: fixture.folder, name: "photo.jpg", requireCurrent: {})
            XCTAssertEqual(recovered, .published)
        }

        // Keep the original inode alive while another file takes its place.
        let moved = fixture.final.deletingLastPathComponent().appendingPathComponent("moved.jpg")
        try FileManager.default.moveItem(at: fixture.final, to: moved)
        try AtomicStore.write(fixture.data, to: fixture.final)
        var replacement = stat()
        XCTAssertEqual(lstat(fixture.final.path, &replacement), 0)
        XCTAssertNotEqual(replacement.st_ino, before.st_ino)
        let reopened = try fixture.reopen()
        do {
            _ = try await reopened.publishTarget(in: fixture.folder, name: "photo.jpg", requireCurrent: {})
            XCTFail("Equal bytes of a replacement file recovered publication")
        } catch { XCTAssertEqual(error as? DAVFileOriginalStageError, .held) }
        XCTAssertEqual(try Data(contentsOf: moved), fixture.data)
        XCTAssertEqual(try Data(contentsOf: fixture.final), fixture.data)
    }

    func testNativeDownloadReplacementPreservesLateConflictAndRecoversLostCompletion() async throws {
        for loseCompletion in [false, true] {
            let fixture = try await originalPublicationFixture()
            let previous: DAVAcknowledgedFileDownload
            do {
                let stage = try fixture.reopen()
                let result = try await stage.publishTarget(in: fixture.folder, name: fixture.original.name, requireCurrent: {})
                XCTAssertEqual(result, .published)
                previous = try stage.confirmedDownload(fixture.original, direction: .photoDownload)
            }
            let foreign = Data("late independent edit".utf8)
            let replacement = Data("verified new remote bytes".utf8)
            let openPredecessor = loseCompletion ? try FileHandle(forWritingTo: fixture.final) : nil
            defer { try? openPredecessor?.close() }
            let revised = DAVFileDownloadOriginal(name: fixture.original.name, href: fixture.original.href,
                size: Int64(replacement.count), strongETag: "\"photo-2\"")
            let scope = try DAVFileOriginalStageScope(profile: "fixture", grant: fixture.grant, direction: .photoDownload, original: revised)
            let id = UUID()
            let witness = DAVFileOriginalRead(bytes: revised.size, sha256: Self.originalDigest(replacement))
            let parent = fixture.final.deletingLastPathComponent()
            var requestsToExchange = 0
            let retained: URL
            do {
                let stage = try DAVFileOriginalStage(profileDirectory: fixture.profile, id: id, scope: scope, create: true, keys: fixture.keys)
                try stage.append(replacement)
                try await stage.complete(witness, requireCurrent: {})
                let prepared = try await stage.prepareTarget(in: fixture.folder, name: revised.name, predecessor: previous, requireCurrent: {})
                XCTAssertEqual(prepared, .prepared)
                let names = try FileManager.default.contentsOfDirectory(atPath: parent.path)
                retained = parent.appendingPathComponent(try XCTUnwrap(names.first { $0.hasSuffix(".previous") }))
                do {
                    _ = try await stage.publishTarget(in: fixture.folder, name: revised.name, requireCurrentPredecessor: {
                        XCTAssertEqual($0, previous)
                    }, beforeReplacementExchange: {
                        requestsToExchange += 1
                        if !loseCompletion { try AtomicStore.write(foreign, to: fixture.final) }
                    }, requireCurrent: {
                        if loseCompletion, try Data(contentsOf: fixture.final) == replacement { throw CancellationError() }
                    })
                    XCTFail("An interrupted or conflicting exchange returned publication evidence")
                } catch is CancellationError {
                    XCTAssertTrue(loseCompletion)
                } catch {
                    XCTAssertFalse(loseCompletion)
                    XCTAssertEqual(error as? DAVFileOriginalStageError, .held)
                }
            }
            XCTAssertEqual(requestsToExchange, 1)
            XCTAssertEqual(try Data(contentsOf: fixture.final), loseCompletion ? replacement : foreign)
            XCTAssertEqual(try Data(contentsOf: retained), loseCompletion ? fixture.data : replacement)
            let reopened = try DAVFileOriginalStage(profileDirectory: fixture.profile, id: id, scope: scope, create: false, keys: fixture.keys)
            do {
                let recovered = try await reopened.publishTarget(in: fixture.folder, name: revised.name, requireCurrentPredecessor: {
                    XCTAssertEqual($0, previous)
                }, beforeReplacementExchange: {
                    XCTFail("A reopened exchange attempted another publication")
                }, requireCurrent: {})
                XCTAssertTrue(loseCompletion)
                XCTAssertEqual(recovered, .published)
                let proof = try reopened.confirmedDownload(revised, direction: .photoDownload)
                XCTAssertEqual(proof.sha256, witness.sha256)
            } catch {
                XCTAssertFalse(loseCompletion)
                XCTAssertEqual(error as? DAVFileOriginalStageError, .held)
            }
            XCTAssertEqual(try Data(contentsOf: fixture.final), loseCompletion ? replacement : foreign)
            XCTAssertEqual(try Data(contentsOf: retained), loseCompletion ? fixture.data : replacement)
            if let openPredecessor {
                let laterEdit = Data("edit through the original file descriptor".utf8)
                try openPredecessor.write(contentsOf: laterEdit)
                try openPredecessor.truncate(atOffset: UInt64(laterEdit.count))
                XCTAssertEqual(try Data(contentsOf: retained), laterEdit)
                let stillPublished = try await reopened.publishTarget(in: fixture.folder, name: revised.name, requireCurrentPredecessor: {
                    XCTAssertEqual($0, previous)
                }, beforeReplacementExchange: {
                    XCTFail("Editing retained predecessor bytes triggered another exchange")
                }, requireCurrent: {})
                XCTAssertEqual(stillPublished, .published)
                XCTAssertEqual(try Data(contentsOf: fixture.final), replacement)
                XCTAssertEqual(try Data(contentsOf: retained), laterEdit)
            }
        }
    }

    private struct OriginalPublicationFixture {
        let profile: URL
        let id: UUID
        let scope: DAVFileOriginalStageScope
        let keys: KeychainDAVSyncJournalKeyStore
        let folder: DAVFileLocalFolder
        let pending: URL
        let final: URL
        let data: Data
        let original: DAVFileDownloadOriginal
        let grant: UUID

        func reopen() throws -> DAVFileOriginalStage {
            try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: scope, create: false, keys: keys)
        }
    }

    private func originalPublicationFixture() async throws -> OriginalPublicationFixture {
        let operations = SystemDAVKeychainOperations(keychain: try isolatedFolderKeychain())
        let keys = KeychainDAVSyncJournalKeyStore(operations: operations, service: "test.stage." + UUID().uuidString)
        let profile = try localFolderFixture()
        let destination = try localFolderFixture()
        let folder = try DAVFileLocalFolder(selectedURL: destination, direction: .photoDownload)
        let data = Data("fixture original bytes".utf8)
        let original = DAVFileDownloadOriginal(name: "photo.jpg", href: URL(string: "https://cloud.example/Photos/photo.jpg")!,
                                               size: Int64(data.count), strongETag: "\"photo-1\"")
        let grant = UUID()
        let scope = try DAVFileOriginalStageScope(profile: "fixture", grant: grant, direction: .photoDownload, original: original)
        let id = UUID()
        let stage = try DAVFileOriginalStage(profileDirectory: profile, id: id, scope: scope, create: true, keys: keys)
        try stage.append(data)
        let receipt = DAVFileOriginalRead(bytes: Int64(data.count), sha256: Self.originalDigest(data))
        try await stage.complete(receipt, requireCurrent: {})
        let prepared = try await stage.prepareTarget(in: folder, name: "photo.jpg", requireCurrent: {})
        XCTAssertEqual(prepared, .prepared)
        let names = try FileManager.default.contentsOfDirectory(atPath: destination.path)
        XCTAssertEqual(names.count, 1)
        return OriginalPublicationFixture(profile: profile, id: id, scope: scope, keys: keys, folder: folder,
            pending: destination.appendingPathComponent(try XCTUnwrap(names.first)),
             final: destination.appendingPathComponent("photo.jpg"), data: data, original: original, grant: grant)
    }

    private static func originalDigest(_ bytes: Data) -> String {
        SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
    }

    func testCanonicalConfigurationAndLegacyShapesRejectSecretsAndWrongTypes() throws {
        let configuration = try configuration()
        XCTAssertEqual(try DAVAccountConfiguration(dictionary: configuration.dictionary), configuration)
        let legacy = try DAVAccountConfiguration(dictionary: ["aktiv": false, "server": "https://CLOUD.example:443/nextcloud/", "benutzer": " person "])
        XCTAssertEqual(legacy.server, configuration.server); XCTAssertFalse(legacy.davAktiv)
        let invalidChanges: [[String: Any]] = [["appKennwort": "never-persist"], ["davAktiv": 1], ["kontoArt": 1], ["kontoArt": "unknown"]]
        for changes in invalidChanges {
            var value = configuration.dictionary
            value.merge(changes) { _, value in value }
            XCTAssertThrowsError(try DAVAccountConfiguration(dictionary: value))
        }
    }
    func testLocalStatusAndSavedPayloadNeverExposeSecretOrClaimConnectivity() async throws {
        let config = AccountMemoryConfiguration(), secrets = AccountMemoryCredentials()
        let service = DAVAccountService(configuration: config, credentials: secrets)
        let initial = await service.status()
        XCTAssertEqual(initial.state, "nicht_eingerichtet"); XCTAssertEqual(initial.revision?.count, 64)
        let wanted = try configuration()
        let saved = try await service.save(expectedRevision: initial.revision!, configuration: wanted, applicationPassword: "fixture-app-password")
        XCTAssertEqual(config.value, wanted); XCTAssertTrue(saved.credentialPresent == true)
        XCTAssertNotEqual(saved.revision, initial.revision); XCTAssertFalse(saved.connectivityChecked)
        let payload = saved.payload(requestID: "request-1", persisted: true)
        XCTAssertEqual(payload["requestId"] as? String, "request-1")
        XCTAssertEqual(payload["persisted"] as? Bool, true)
        let publicJSON = String(data: try JSONSerialization.data(withJSONObject: payload), encoding: .utf8)!
        XCTAssertFalse(publicJSON.contains("fixture-app-password")); XCTAssertFalse(publicJSON.contains("Authorization"))
        XCTAssertFalse(publicJSON.contains("synced")); XCTAssertFalse(wanted.dictionary.keys.contains("password"))
    }
    func testKeyedRevisionsChangeForCredentialEditsAndCannotCrossServiceSessions() async throws {
        let config = AccountMemoryConfiguration(), secrets = AccountMemoryCredentials()
        config.value = try configuration()
        let identity = try config.value!.identity
        secrets.items[identity.storageKey] = "first-fixture-secret"
        let first = DAVAccountService(configuration: config, credentials: secrets)
        let second = DAVAccountService(configuration: config, credentials: secrets)
        let one = await first.status(), two = await second.status()
        XCTAssertNotEqual(one.revision, two.revision)
        secrets.items[identity.storageKey] = "externally-replaced-fixture-secret"
        let changed = await first.status()
        XCTAssertNotEqual(one.revision, changed.revision)
        await expect(.conflict) { _ = try await first.save(expectedRevision: one.revision!, configuration: config.value!) }
    }
    func testEndpointChangeRequiresExplicitPasswordAndPreservesOldContextOnRejection() async throws {
        let config = AccountMemoryConfiguration(), secrets = AccountMemoryCredentials()
        config.value = try configuration()
        let identity = try config.value!.identity
        secrets.items[identity.storageKey] = "old-fixture-secret"
        let service = DAVAccountService(configuration: config, credentials: secrets)
        let initial = await service.status()
        let new = try configuration(server: "https://other.example")
        await expect(.missingPassword) { _ = try await service.save(expectedRevision: initial.revision!, configuration: new) }
        XCTAssertEqual(config.value?.server, "https://cloud.example/nextcloud")
        XCTAssertEqual(secrets.items[identity.storageKey], "old-fixture-secret")
        let saved = try await service.save(expectedRevision: initial.revision!, configuration: new, applicationPassword: "new-fixture-secret")
        XCTAssertEqual(saved.configuration, new); XCTAssertNil(secrets.items[identity.storageKey])
        XCTAssertEqual(try secrets.read(for: new.identity), "new-fixture-secret")
    }
    func testExplicitPasswordDeletionRequiresDisabledServicesAndKeepsConfiguration() async throws {
        let config = AccountMemoryConfiguration(), secrets = AccountMemoryCredentials()
        config.value = try configuration()
        let identity = try config.value!.identity
        secrets.items[identity.storageKey] = "fixture-secret"
        let service = DAVAccountService(configuration: config, credentials: secrets)
        let initial = await service.status()
        await expect(.invalidConfiguration) { _ = try await service.save(expectedRevision: initial.revision!, configuration: config.value!, clearPassword: true) }
        let disabled = try configuration(active: false)
        let saved = try await service.save(expectedRevision: initial.revision!, configuration: disabled, clearPassword: true)
        XCTAssertEqual(saved.configuration, disabled); XCTAssertEqual(saved.credentialPresent, false); XCTAssertEqual(saved.state, "aus")
        XCTAssertTrue(secrets.items.isEmpty)
    }
    func testFailedConfigurationWriteAndCredentialWriteRollBackCompleteOldContext() async throws {
        for failCredential in [false, true] {
            let config = AccountMemoryConfiguration(), secrets = AccountMemoryCredentials()
            config.value = try configuration()
            let old = config.value!, identity = try old.identity
            secrets.items[identity.storageKey] = "old-fixture-secret"
            let service = DAVAccountService(configuration: config, credentials: secrets)
            let initial = await service.status()
            config.failAfterReplaceOnce = !failCredential; secrets.failAfterWriteOnce = failCredential
            do { _ = try await service.save(expectedRevision: initial.revision!, configuration: try configuration(server: "https://other.example"), applicationPassword: "new-fixture-secret"); XCTFail("Expected injected failure") }
            catch { }
            XCTAssertEqual(config.value, old)
            XCTAssertEqual(secrets.items, [identity.storageKey: "old-fixture-secret"])
            let actual = await service.status()
            XCTAssertEqual(actual.revision, initial.revision); XCTAssertEqual(actual.errorCode, "none")
        }
    }
    func testOldCredentialDeletionFailureRestoresBothCredentialsAndOldConfiguration() async throws {
        let config = AccountMemoryConfiguration(), secrets = AccountMemoryCredentials()
        config.value = try configuration()
        let old = config.value!, oldIdentity = try old.identity
        secrets.items[oldIdentity.storageKey] = "old-fixture-secret"
        let service = DAVAccountService(configuration: config, credentials: secrets)
        let initial = await service.status()
        secrets.failAfterDeleteOnce = true
        do { _ = try await service.save(expectedRevision: initial.revision!, configuration: try configuration(server: "https://other.example"), applicationPassword: "new-fixture-secret"); XCTFail("Expected delete failure") }
        catch { }
        XCTAssertEqual(config.value, old); XCTAssertEqual(secrets.items, [oldIdentity.storageKey: "old-fixture-secret"])
    }
    func testFailedInitialSetupRestoresAbsentConfigurationAndNoCredential() async throws {
        let config = AccountMemoryConfiguration(), secrets = AccountMemoryCredentials()
        let service = DAVAccountService(configuration: config, credentials: secrets)
        let initial = await service.status()
        config.failAfterReplaceOnce = true
        do { _ = try await service.save(expectedRevision: initial.revision!, configuration: try configuration(), applicationPassword: "new-fixture-secret"); XCTFail("Expected failure") }
        catch { }
        XCTAssertNil(config.value); XCTAssertTrue(secrets.items.isEmpty)
    }
    func testUnverifiableRollbackFencesFurtherMutationsAndReportsExplicitFailure() async throws {
        let config = AccountMemoryConfiguration(), secrets = AccountMemoryCredentials()
        let service = DAVAccountService(configuration: config, credentials: secrets)
        let initial = await service.status()
        config.failEveryReplace = true
        await expect(.verificationFailed) { _ = try await service.save(expectedRevision: initial.revision!, configuration: try self.configuration(), applicationPassword: "fixture-secret") }
        let failed = await service.status()
        XCTAssertNil(failed.revision); XCTAssertEqual(failed.errorCode, "verification_failed"); XCTAssertNil(failed.credentialPresent)
        await expect(.verificationFailed) { _ = try await service.save(expectedRevision: initial.revision!, configuration: try self.configuration(), applicationPassword: "fixture-secret") }
    }
    func testLockedCredentialAndUnsupportedMailboxNeverPretendToBeConfiguredSuccessfully() async throws {
        let config = AccountMemoryConfiguration(), secrets = AccountMemoryCredentials()
        config.value = try configuration()
        secrets.locked = true
        let service = DAVAccountService(configuration: config, credentials: secrets)
        let locked = await service.status()
        XCTAssertNil(locked.revision); XCTAssertNil(locked.credentialPresent); XCTAssertEqual(locked.errorCode, "secret_service_unavailable")
        secrets.locked = false
        let initial = await service.status()
        let mailbox = try DAVAccountConfiguration(davAktiv: true, briefkastenAktiv: true, server: "https://cloud.example", benutzer: "person")
        await expect(.unsupportedFeature) { _ = try await service.save(expectedRevision: initial.revision!, configuration: mailbox, applicationPassword: "fixture-secret") }
        XCTAssertTrue(secrets.items.isEmpty)
    }
    func testDiscoveryReturnsRealStableSourcesAndReadOnlyConnectionReceipt() async throws {
        let config = AccountMemoryConfiguration(), secrets = AccountMemoryCredentials()
        config.value = try configuration()
        secrets.items[try config.value!.identity.storageKey] = "fixture-secret"
        let transport = AccountScriptTransport(discoveryReplies())
        let service = DAVAccountService(configuration: config, credentials: secrets, transport: transport)
        let initial = await service.status()
        let result = try await service.discover(expectedRevision: initial.revision!)
        XCTAssertTrue(result.reachable); XCTAssertFalse(result.partial); XCTAssertEqual(result.status.errorCode, "none")
        XCTAssertTrue(result.status.connectivityChecked); XCTAssertEqual(result.status.calendars.count, 1); XCTAssertEqual(result.status.addressBooks.count, 1)
        XCTAssertEqual(result.status.calendars[0].uid, "nextcloud-calendar:6541706891c0a0615cbaad7ae060941cecf7aec6e453a3ed28f8785050229ae4")
        let receipt = result.connectionTestPayload(requestID: "request-1")
        XCTAssertEqual(receipt["revision"] as? String, initial.revision); XCTAssertEqual(receipt["calendars"] as? Int, 1)
        XCTAssertNil(receipt["synced"]); XCTAssertNil(receipt["persisted"])
        let count = await transport.requestCount(); XCTAssertEqual(count, 4)
    }
    func testDiscoveryAuthenticationFailureAndPartialResultsRemainExplicit() async throws {
        for partial in [false, true] {
            let config = AccountMemoryConfiguration(), secrets = AccountMemoryCredentials()
            config.value = try configuration(); secrets.items[try config.value!.identity.storageKey] = "fixture-secret"
            let replies = (partial ? Array(discoveryReplies().prefix(2)) : []) + [BoundedHTTPResponse(status: 401)]
            let service = DAVAccountService(configuration: config, credentials: secrets, transport: AccountScriptTransport(replies))
            let before = await service.status()
            let result = try await service.discover(expectedRevision: before.revision!)
            XCTAssertEqual(result.partial, partial); XCTAssertEqual(result.reachable, partial)
            XCTAssertEqual(result.status.errorCode, "http_401"); XCTAssertEqual(result.status.state, "fehler")
            XCTAssertEqual(result.status.calendars.count, partial ? 1 : 0)
            let after = await service.status(); XCTAssertEqual(before.revision, after.revision)
        }
    }
    func testAccountChangeDuringDiscoveryRejectsLateResultsWithoutTouchingSources() async throws {
        let config = AccountMemoryConfiguration(), secrets = AccountMemoryCredentials()
        config.value = try configuration(); secrets.items[try config.value!.identity.storageKey] = "fixture-secret"
        let transport = AccountScriptTransport(discoveryReplies(), gate: true)
        let service = DAVAccountService(configuration: config, credentials: secrets, transport: transport)
        let before = await service.status()
        let task = Task { try await service.discover(expectedRevision: before.revision!) }
        await transport.waitUntilEntered()
        _ = try await service.save(expectedRevision: before.revision!, configuration: try configuration(active: false))
        await transport.release()
        await expect(.conflict) { _ = try await task.value }
        XCTAssertEqual(config.value?.davAktiv, false)
    }
    func testStatusReusesOnlyDiscoveryForTheExactCurrentSnapshot() async throws {
        let config = AccountMemoryConfiguration(), secrets = AccountMemoryCredentials()
        config.value = try configuration(); secrets.items[try config.value!.identity.storageKey] = "fixture-secret"
        let transport = AccountScriptTransport(discoveryReplies())
        let service = DAVAccountService(configuration: config, credentials: secrets, transport: transport)
        let before = await service.status()
        _ = try await service.discover(expectedRevision: before.revision!)
        let cached = await service.status()
        XCTAssertEqual(cached.calendars.count, 1); XCTAssertEqual(cached.addressBooks.count, 1)
        XCTAssertTrue(cached.connectivityChecked); XCTAssertEqual(cached.revision, before.revision)
        let cachedAgain = await service.status()
        XCTAssertEqual(cachedAgain.calendars, cached.calendars)
        let count = await transport.requestCount(); XCTAssertEqual(count, 4)
        _ = try await service.save(expectedRevision: cached.revision!, configuration: try configuration(active: false))
        let disabled = await service.status()
        XCTAssertTrue(disabled.calendars.isEmpty); XCTAssertTrue(disabled.addressBooks.isEmpty)
        XCTAssertFalse(disabled.connectivityChecked); XCTAssertNotEqual(disabled.revision, cached.revision)
    }
    func testExternalCredentialAndConfigurationChangesInvalidateCachedDiscovery() async throws {
        for changeCredential in [false, true] {
            let config = AccountMemoryConfiguration(), secrets = AccountMemoryCredentials()
            config.value = try configuration(); let identity = try config.value!.identity
            secrets.items[identity.storageKey] = "fixture-secret"
            let service = DAVAccountService(configuration: config, credentials: secrets,
                transport: AccountScriptTransport(discoveryReplies()))
            let before = await service.status()
            _ = try await service.discover(expectedRevision: before.revision!)
            if changeCredential { secrets.items[identity.storageKey] = "externally-replaced-secret" }
            else { config.value = try configuration(active: false) }
            let changed = await service.status()
            XCTAssertNotEqual(changed.revision, before.revision)
            XCTAssertTrue(changed.calendars.isEmpty); XCTAssertTrue(changed.addressBooks.isEmpty)
            XCTAssertFalse(changed.connectivityChecked)
        }
    }
    func testFailedAndPartialDiscoveryRemainVisibleInPassiveStatus() async throws {
        for partial in [false, true] {
            let config = AccountMemoryConfiguration(), secrets = AccountMemoryCredentials()
            config.value = try configuration(); secrets.items[try config.value!.identity.storageKey] = "fixture-secret"
            let replies = (partial ? Array(discoveryReplies().prefix(2)) : []) + [BoundedHTTPResponse(status: 403)]
            let service = DAVAccountService(configuration: config, credentials: secrets, transport: AccountScriptTransport(replies))
            let before = await service.status()
            _ = try await service.discover(expectedRevision: before.revision!)
            let cached = await service.status()
            XCTAssertEqual(cached.errorCode, "http_403"); XCTAssertEqual(cached.state, "fehler")
            XCTAssertTrue(cached.connectivityChecked); XCTAssertEqual(cached.calendars.count, partial ? 1 : 0)
            XCTAssertTrue(cached.addressBooks.isEmpty)
            let payload = cached.payload()
            XCTAssertEqual((payload["kalender"] as? [[String: Any]])?.count, partial ? 1 : 0)
            XCTAssertFalse((payload["fehler"] as? String ?? "").isEmpty)
        }
    }
    func testLockedCredentialsDiscardPreviouslyCachedSourceMetadata() async throws {
        let config = AccountMemoryConfiguration(), secrets = AccountMemoryCredentials()
        config.value = try configuration(); secrets.items[try config.value!.identity.storageKey] = "fixture-secret"
        let service = DAVAccountService(configuration: config, credentials: secrets,
            transport: AccountScriptTransport(discoveryReplies()))
        let before = await service.status()
        _ = try await service.discover(expectedRevision: before.revision!)
        secrets.locked = true
        let locked = await service.status()
        XCTAssertNil(locked.revision); XCTAssertTrue(locked.calendars.isEmpty)
        XCTAssertEqual(locked.errorCode, "secret_service_unavailable")
        secrets.locked = false
        let unlocked = await service.status()
        XCTAssertEqual(unlocked.revision, before.revision)
        XCTAssertTrue(unlocked.calendars.isEmpty); XCTAssertFalse(unlocked.connectivityChecked)
    }
    func testNativeFileStoreKeepsCanonicalSettingsPrivateAndLeavesOrganizerBytesUntouched() throws {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        defer { try? FileManager.default.removeItem(at: directory) }
        let organizer = directory.appendingPathComponent("organizer.json")
        let original = Data("{\"termine\":[{\"sourceUid\":\"nextcloud-calendar:existing\"}],\"unknown\":true}".utf8)
        try original.write(to: organizer)
        let store = try DAVAccountFileStore(directory: directory)
        XCTAssertNil(try store.read())
        let wanted = try configuration()
        try store.replace(wanted)
        XCTAssertEqual(try store.read(), wanted)
        XCTAssertEqual(Set(try Document.object(String(contentsOf: store.file)).keys), ["kontoArt", "davAktiv", "briefkastenAktiv", "server", "benutzer"])
        let attributes = try FileManager.default.attributesOfItem(atPath: store.file.path)
        XCTAssertEqual((attributes[.posixPermissions] as! NSNumber).intValue & 0o777, 0o600)
        XCTAssertEqual(try Data(contentsOf: organizer), original)
        try store.replace(nil); XCTAssertNil(try store.read()); XCTAssertEqual(try Data(contentsOf: organizer), original)
    }
}
