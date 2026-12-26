import Foundation
import XCTest
@testable import BetaCore

private final class DAVScriptTransport: BoundedHTTPTransport {
    var requests: [BoundedHTTPRequest] = []
    var replies: [BoundedHTTPResponse]
    init(_ replies: [BoundedHTTPResponse]) { self.replies = replies }
    func send(_ request: BoundedHTTPRequest) async throws -> BoundedHTTPResponse {
        requests.append(request)
        guard !replies.isEmpty else { throw DAVError.invalidResponse }
        return replies.removeFirst()
    }
}

private final class FileMetadataURLProtocol: URLProtocol {
    override class func canInit(with request: URLRequest) -> Bool { request.url?.host == "dav-file-metadata-fixture.invalid" }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }
    override func startLoading() {
        guard let url = request.url, let response = HTTPURLResponse(url: url, statusCode: 200, httpVersion: "HTTP/1.1",
            headerFields: ["Content-Length": "4294967297", "ETag": "\"file-1\""]) else {
            client?.urlProtocol(self, didFailWithError: DAVError.invalidResponse)
            return
        }
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocolDidFinishLoading(self)
    }
    override func stopLoading() {}
}

final class DAVTests: XCTestCase {
    private let base = "https://cloud.example/nextcloud"
    private let calendarURL = URL(string: "https://cloud.example/calendars/person/personal/")!
    private let itemURL = URL(string: "https://cloud.example/calendars/person/personal/item.ics")!

    private func client(_ transport: DAVScriptTransport, type: DAVAccountType = .nextcloud) throws -> DAVClient {
        try DAVClient(server: base, username: "person", password: "fixture-only", accountType: type, transport: transport)
    }
    private func xml(_ content: String) -> BoundedHTTPResponse {
        BoundedHTTPResponse(status: 207, body: Data("<d:multistatus xmlns:d=\"DAV:\" xmlns:c=\"urn:ietf:params:xml:ns:caldav\" xmlns:a=\"urn:ietf:params:xml:ns:carddav\">\(content)</d:multistatus>".utf8))
    }
    private func row(_ href: String, _ properties: String, status: String = "200 OK") -> String {
        "<d:response><d:href>\(href)</d:href><d:propstat><d:prop>\(properties)</d:prop><d:status>HTTP/1.1 \(status)</d:status></d:propstat></d:response>"
    }
    private func expect(_ expected: DAVError, operation: () async throws -> Void, file: StaticString = #filePath, line: UInt = #line) async {
        do { try await operation(); XCTFail("Expected \(expected)", file: file, line: line) }
        catch let error as DAVError { XCTAssertEqual(error, expected, file: file, line: line) }
        catch { XCTFail("Unexpected error type: \(type(of: error))", file: file, line: line) }
    }

    func testInvalidConfigurationAndOriginReferencesNeverReachTransport() throws {
        let transport = DAVScriptTransport([])
        for server in ["http://cloud.example", "https://user:secret@cloud.example", "https://cloud.example/?", "https://cloud.example/#", "https://cloud.example:0", "https://cloud.example:70000", "https://cloud.example\\evil"] {
            XCTAssertThrowsError(try DAVClient(server: server, username: "person", password: "fixture", transport: transport))
        }
        for user in ["", "person:other", "person\nother", String(repeating: "x", count: 257)] {
            XCTAssertThrowsError(try DAVClient(server: base, username: user, password: "fixture", transport: transport))
        }
        let client = try client(transport)
        for href in ["https://evil.example/item", "http://cloud.example/item", "//evil.example/item", "https://cloud.example:8443/item", "https://person@cloud.example/item", "/item?", "/item#", "/item\\evil", "/item\n"] {
            XCTAssertThrowsError(try client.sameOriginURL(href))
        }
        XCTAssertEqual(try client.sameOriginURL("../personal/item.ics", relativeTo: calendarURL).absoluteString,
                       "https://cloud.example/calendars/person/personal/item.ics")
        XCTAssertTrue(transport.requests.isEmpty)
    }

    func testDiscoveryUsesPrincipalHomeAndCollectionProperties() async throws {
        let transport = DAVScriptTransport([
            xml(row("/.well-known/caldav", "<d:current-user-principal><d:href>/principals/person/</d:href></d:current-user-principal>")),
            xml(row("/principals/person/", "<c:calendar-home-set><d:href>/calendars/person/</d:href></c:calendar-home-set>")),
            xml(row("/calendars/person/", "<d:resourcetype><d:collection/></d:resourcetype>") +
                row("/calendars/person/personal/", "<d:displayname>Persönlich &amp; Familie</d:displayname><d:resourcetype><d:collection/><c:calendar/></d:resourcetype><d:sync-token>token-1</d:sync-token><c:supported-calendar-component-set><c:comp name=\"VEVENT\"/><c:comp name=\"VTODO\"/></c:supported-calendar-component-set>") +
                row("/calendars/person/events/", "<d:displayname>Ereignisse</d:displayname><d:resourcetype><c:calendar/></d:resourcetype><c:supported-calendar-component-set><c:comp name=\"VEVENT\"/></c:supported-calendar-component-set>"))
        ])
        let collections = try await client(transport).collections(for: .calendar)
        XCTAssertEqual(collections.map(\.name), ["Ereignisse", "Persönlich & Familie"])
        XCTAssertEqual(collections.map(\.supportsVtodo), [false, true])
        XCTAssertEqual(collections[1].href, calendarURL)
        XCTAssertEqual(collections[1].syncToken, "token-1")
        XCTAssertEqual(collections[1].uid, "nextcloud-calendar:6541706891c0a0615cbaad7ae060941cecf7aec6e453a3ed28f8785050229ae4")
        XCTAssertEqual(transport.requests.map(\.method), ["PROPFIND", "PROPFIND", "PROPFIND"])
        XCTAssertEqual(transport.requests.map { $0.headers["Depth"] }, ["0", "0", "1"])
        XCTAssertEqual(transport.requests[0].url.absoluteString, "https://cloud.example/.well-known/caldav")
        XCTAssertEqual(transport.requests[1].url.absoluteString, "https://cloud.example/principals/person/")
        XCTAssertEqual(transport.requests[2].url.absoluteString, "https://cloud.example/calendars/person/")
        XCTAssertTrue(transport.requests.allSatisfy { $0.headers["Authorization"] == "Basic cGVyc29uOmZpeHR1cmUtb25seQ==" })
    }

    func testGenericCardDAVDiscoveryAndSourceIdentity() async throws {
        let home = "https://cloud.example/addressbooks/person/"
        let href = URL(string: home + "contacts/")!
        let transport = DAVScriptTransport([
            BoundedHTTPResponse(status: 404),
            xml(row("/nextcloud/", "<a:addressbook-home-set><d:href>\(home)</d:href></a:addressbook-home-set>")),
            xml(row(href.absoluteString, "<d:resourcetype><a:addressbook/></d:resourcetype><d:displayname>Kontakte</d:displayname>"))
        ])
        let collections = try await client(transport, type: .genericDAV).collections(for: .addressbook)
        XCTAssertEqual(collections.count, 1)
        XCTAssertEqual(collections[0].kind, .addressbook)
        XCTAssertFalse(collections[0].supportsVtodo)
        XCTAssertTrue(collections[0].uid.hasPrefix("generic-dav-addressbook:"))
        XCTAssertNotEqual(collections[0].uid, DAVClient.sourceID(kind: .addressbook, href: href))
        XCTAssertEqual(transport.requests[1].url.absoluteString, base + "/")
    }

    func testTypedFileDownloadListingRetainsLargeSizesAndOnlyStrongTags() async throws {
        for provider in [DAVAccountType.nextcloud, .genericDAV] {
            let folder = provider == .nextcloud ? "/nextcloud/remote.php/dav/files/person/Bilder/" : "/nextcloud/Bilder/"
            let collection = "<d:resourcetype>\n<d:collection/>\n</d:resourcetype>"
            let original = "<d:resourcetype/><d:getcontentlength>4294967297</d:getcontentlength>"
            let noTag = "<d:propstat><d:prop><d:getetag/></d:prop><d:status>HTTP/1.1 404 Not Found</d:status></d:propstat>"
            let photos = row(folder, collection) + row(folder + "Unterordner/", collection)
                + row(folder + "Caf%C3%A9.JPG", original + "<d:getetag>\"photo-1\"</d:getetag>")
                + row(folder + "second.png", original).replacingOccurrences(of: "</d:response>", with: noTag + "</d:response>")
                + row(folder + "third.heic", original + "<d:getetag>W/\"weak\"</d:getetag>")
                + row(folder + "clip.mp4", original) + row(folder + ".magnolie-stage.jpg", original)
            let transport = DAVScriptTransport([xml(photos), xml(photos)])
            let account = try client(transport, type: provider)
            let files = try await account.listFileDownloadOriginals(["Bilder"], direction: .photoDownload)
            XCTAssertEqual(files.map(\.name), ["Café.JPG", "second.png", "third.heic"])
            XCTAssertEqual(files.map(\.size), [4_294_967_297, 4_294_967_297, 4_294_967_297])
            XCTAssertEqual(files.map(\.strongETag), ["\"photo-1\"", nil, nil])
            XCTAssertEqual(files.first?.href.absoluteString, "https://cloud.example" + folder + "Caf%C3%A9.JPG")
            let videos = try await account.listFileDownloadOriginals(["Bilder"], direction: .videoDownload)
            XCTAssertEqual(videos.map(\.name), ["clip.mp4"])
            XCTAssertTrue(transport.requests.allSatisfy {
                $0.method == "PROPFIND" && $0.headers["Depth"] == "1" && $0.url.absoluteString == "https://cloud.example" + folder
            })
        }
    }

    func testFileDownloadListingRejectsAmbiguousOrForeignMembership() async throws {
        let folder = "/nextcloud/Bilder/"
        let root = row(folder, "<d:resourcetype><d:collection/></d:resourcetype>")
        let photo = "<d:resourcetype/><d:getcontentlength>7</d:getcontentlength>"
        let cases: [(String, DAVError)] = [
            (row(folder + "missing-root.jpg", photo), .invalidResponse),
            (root + root, .invalidResponse),
            (root + row("/nextcloud/Andere/photo.jpg", photo), .resourceScopeRejected),
            (root + row(folder + "sub/photo.jpg", photo), .resourceScopeRejected),
            (root + row(folder + "sub%2Fphoto.jpg", photo), .resourceScopeRejected),
            (root + row("https://other.example" + folder + "photo.jpg", photo), .originRejected),
            (root + row(folder + "Caf%C3%A9.JPG", photo) + row(folder + "Cafe%CC%81.jpg", photo), .resourceScopeRejected),
            (root + row(folder + "photo.jpg", photo + "<d:getcontentlength>7</d:getcontentlength>"), .invalidResponse),
            (root + row(folder + "empty.jpg", "<d:resourcetype/>"), .invalidResponse),
            (root + row(folder + "huge.jpg", "<d:resourcetype/><d:getcontentlength>9223372036854775808</d:getcontentlength>"), .invalidResponse)
        ]
        for (body, error) in cases {
            let transport = DAVScriptTransport([xml(body)])
            await expect(error) {
                _ = try await self.client(transport, type: .genericDAV).listFileDownloadOriginals(["Bilder"], direction: .photoDownload)
            }
            XCTAssertEqual(transport.requests.count, 1)
        }
        let redirect = DAVScriptTransport([BoundedHTTPResponse(status: 307, headers: ["Location": folder + "sub/"])])
        await expect(.httpStatus(307)) {
            _ = try await self.client(redirect, type: .genericDAV).listFileDownloadOriginals(["Bilder"], direction: .photoDownload)
        }
        XCTAssertEqual(redirect.requests.count, 1)
    }

    func testFileDownloadHEADRequiresExactStrongTagAndWholeLength() async throws {
        let target = URL(string: base + "/Bilder/photo.jpg")!
        let original = DAVFileDownloadOriginal(name: "photo.jpg", href: target, size: 4_294_967_297, strongETag: "\"file-1\"")
        let headers = ["Content-Length": "4294967297", "ETag": "\"file-1\"", "Content-Encoding": "identity"]
        let transport = DAVScriptTransport([BoundedHTTPResponse(status: 200, headers: headers)])
        try await client(transport, type: .genericDAV).confirmFileDownloadVersion(original, under: ["Bilder"], direction: .photoDownload)
        XCTAssertEqual(transport.requests.count, 1)
        let head = try XCTUnwrap(transport.requests.first)
        XCTAssertEqual(head.method, "HEAD")
        XCTAssertEqual(head.url, target)
        XCTAssertEqual(head.headers["If-Match"], "\"file-1\"")
        XCTAssertEqual(head.headers["Accept-Encoding"], "identity")
        XCTAssertNil(head.headers["Range"])

        let wrongHeaders: [([String: String], DAVError)] = [
            (["Content-Length": "4294967296"], .invalidResponse),
            (["Content-Range": "bytes 0-7/4294967297"], .invalidResponse),
            (["ETag": "\"file-2\""], .invalidResponse),
            (["ETag": "W/\"file-1\""], .missingETag),
            (["Content-Encoding": "gzip"], .unexpectedContentEncoding)
        ]
        for (replacement, error) in wrongHeaders {
            let attempt = DAVScriptTransport([BoundedHTTPResponse(status: 200, headers: headers.merging(replacement) { _, value in value })])
            await expect(error) {
                try await self.client(attempt, type: .genericDAV).confirmFileDownloadVersion(original, under: ["Bilder"], direction: .photoDownload)
            }
            XCTAssertEqual(attempt.requests.count, 1)
        }
        let wrongStatuses: [(Int, DAVError)] = [(307, .httpStatus(307)), (412, .conflict(status: 412)), (206, .httpStatus(206))]
        for (status, error) in wrongStatuses {
            let attempt = DAVScriptTransport([BoundedHTTPResponse(status: status, headers: ["Location": target.absoluteString])])
            await expect(error) {
                try await self.client(attempt, type: .genericDAV).confirmFileDownloadVersion(original, under: ["Bilder"], direction: .photoDownload)
            }
            XCTAssertEqual(attempt.requests.count, 1)
        }
        let blocked = DAVScriptTransport([])
        let noTag = DAVFileDownloadOriginal(name: original.name, href: target, size: original.size, strongETag: nil)
        await expect(.missingETag) {
            try await self.client(blocked, type: .genericDAV).confirmFileDownloadVersion(noTag, under: ["Bilder"], direction: .photoDownload)
        }
        for path in ["/Bilder/Sibling/photo.jpg", "/Andere/photo.jpg", "/Bilder/different.jpg"] {
            let wrong = DAVFileDownloadOriginal(name: original.name, href: URL(string: base + path)!,
                                                size: original.size, strongETag: original.strongETag)
            await expect(.resourceScopeRejected) {
                try await self.client(blocked, type: .genericDAV).confirmFileDownloadVersion(wrong, under: ["Bilder"], direction: .photoDownload)
            }
        }
        await expect(.resourceScopeRejected) {
            try await self.client(blocked, type: .genericDAV).confirmFileDownloadVersion(original, under: ["Bilder"], direction: .videoDownload)
        }
        XCTAssertTrue(blocked.requests.isEmpty)
    }

    func testNativeHEADTransportAllowsLargeRepresentationWithoutRaisingBodyLimit() async throws {
        let server = "https://dav-file-metadata-fixture.invalid/files"
        let url = URL(string: server + "/Pictures/photo.jpg")!
        let transport = URLSessionBoundedTransport(startProbe: nil, protocolClasses: [FileMetadataURLProtocol.self])
        let original = DAVFileDownloadOriginal(name: "photo.jpg", href: url, size: 4_294_967_297, strongETag: "\"file-1\"")
        let account = try DAVClient(server: server, username: "person", password: "fixture", accountType: .genericDAV, transport: transport)
        try await account.confirmFileDownloadVersion(original, under: ["Pictures"], direction: .photoDownload)
        await expect(.responseTooLarge) {
            _ = try await transport.send(BoundedHTTPRequest(url: url, method: "GET", maximumResponseBytes: 1))
        }
    }

    func testNextcloudOriginalUploadBindsExactCollectionStageAnd64BitChunks() throws {
        let server = "https://cloud.example/cloud%20one"
        let account = try DAVClient(server: server, username: "anna+ä", password: "fixture", accountType: .nextcloud)
        let generic = try DAVClient(server: server, username: "anna+ä", password: "fixture", accountType: .genericDAV)
        let id = try XCTUnwrap(UUID(uuidString: "12345678-9abc-4def-8123-aabbccddeeff"))
        let size: Int64 = 4_294_967_419
        let targets = try account.nextcloudFileUploadIntent(name: "clip %.mp4", under: ["Geteilt", "Mai ä"],
            direction: .videoUpload, id: id, bytes: size)
        let upload = server + "/remote.php/dav/uploads/anna%2B%C3%A4/magnolie-original-12345678-9abc-4def-8123-aabbccddeeff/"
        let folder = server + "/remote.php/dav/files/anna%2B%C3%A4/Geteilt/Mai%20%C3%A4/"
        XCTAssertEqual(targets.id, id)
        XCTAssertEqual(targets.collection.absoluteString, upload)
        XCTAssertEqual(targets.assemblySource.absoluteString, upload + ".file")
        XCTAssertEqual(targets.stage.absoluteString, folder + ".magnolie-upload-12345678-9abc-4def-8123-aabbccddeeff.stage")
        XCTAssertEqual(targets.final.absoluteString, folder + "clip%20%25.mp4")
        XCTAssertEqual(targets.chunkCount, 513)
        let first = try targets.chunk(1)
        XCTAssertEqual(first.url.absoluteString, upload + "00001")
        XCTAssertEqual(first.offset, 0)
        XCTAssertEqual(first.bytes, 8_388_608)
        let last = try targets.chunk(513)
        XCTAssertEqual(last.url.absoluteString, upload + "00513")
        XCTAssertEqual(last.offset, 4_294_967_296)
        XCTAssertEqual(last.bytes, 123)
        XCTAssertThrowsError(try targets.chunk(0))
        XCTAssertThrowsError(try targets.chunk(514))

        XCTAssertThrowsError(try account.genericFileUploadIntent(name: "x.mp4", under: [], direction: .videoUpload, id: id))
        XCTAssertThrowsError(try generic.nextcloudFileUploadIntent(name: "x.mp4", under: [], direction: .videoUpload, id: id, bytes: size))
        XCTAssertThrowsError(try account.nextcloudFileUploadIntent(name: "x.mp4", under: [], direction: .videoDownload, id: id, bytes: size))
        XCTAssertThrowsError(try account.nextcloudFileUploadIntent(name: "x.mp4", under: [".."], direction: .videoUpload, id: id, bytes: size))
        XCTAssertThrowsError(try account.nextcloudFileUploadIntent(name: ".magnolie-x.mp4", under: [], direction: .videoUpload, id: id, bytes: size))
        XCTAssertThrowsError(try account.nextcloudFileUploadIntent(name: "x.mp4", under: [], direction: .videoUpload, id: id, bytes: Int64.max))
        let invalidUser = try DAVClient(server: server, username: "anna/other", password: "fixture", accountType: .nextcloud)
        XCTAssertThrowsError(try invalidUser.nextcloudFileUploadIntent(name: "x.mp4", under: [], direction: .videoUpload, id: id, bytes: size))
    }

    func testNextcloudChunkListingOnlyAdmitsMissingPartsFromRetainedReceipts() async throws {
        let transport = DAVScriptTransport([])
        let account = try client(transport)
        let partBytes = DAVNextcloudFileUploadIntent.chunkBytes
        let transfer = try account.nextcloudFileUploadIntent(name: "original.mp4", under: ["Videos"],
            direction: .videoUpload, id: UUID(), bytes: 2 * partBytes + 123)
        let tag = "\"part-\u{00e4}\""
        let changedTag = "\"part-a\u{0308}\""
        let first = DAVNextcloudChunkReceipt(bytes: partBytes, strongETag: "\"part-1\"")
        let second = DAVNextcloudChunkReceipt(bytes: partBytes, strongETag: "\"part-2\"")
        let last = DAVNextcloudChunkReceipt(bytes: 123, strongETag: tag)
        let retained = [1: first, 2: second, 3: last]
        let collection = row(transfer.collection.absoluteString, "<d:resourcetype><d:collection/></d:resourcetype>")
        func part(_ name: String, _ bytes: Int64, _ etag: String) -> String {
            row(name, "<d:resourcetype/><d:getcontentlength>\(bytes)</d:getcontentlength><d:getetag>\(etag)</d:getetag>")
        }
        let observedFirst = part("00001", partBytes, first.strongETag)
        let observedLast = part("00003", last.bytes, tag)
        let listing = xml(collection + observedFirst + observedLast + row(".file", "<d:resourcetype/>"))
        transport.replies = [
            xml(observedLast), listing, listing,
            xml(collection + observedFirst + part("00003", last.bytes, changedTag)),
            xml(collection + part("foreign/00003", last.bytes, tag)),
            xml(collection + observedLast + observedLast),
        ]
        let verified = try await account.nextcloudChunkReceipt(transfer, number: 3, requireCurrent: {})
        XCTAssertEqual(verified, last)
        let missing = try await account.missingNextcloudChunks(transfer, retained: retained, requireCurrent: {})
        XCTAssertEqual(missing, [2])
        await expect(.invalidResponse) {
            _ = try await account.missingNextcloudChunks(transfer, retained: [1: first], requireCurrent: {})
        }
        await expect(.invalidResponse) {
            _ = try await account.missingNextcloudChunks(transfer, retained: retained, requireCurrent: {})
        }
        await expect(.resourceScopeRejected) {
            _ = try await account.missingNextcloudChunks(transfer, retained: retained, requireCurrent: {})
        }
        await expect(.invalidResponse) {
            _ = try await account.missingNextcloudChunks(transfer, retained: retained, requireCurrent: {})
        }
        let otherUser = try DAVClient(server: base, username: "other", password: "fixture", transport: transport)
        await expect(.resourceScopeRejected) {
            _ = try await otherUser.nextcloudChunkReceipt(transfer, number: 3, requireCurrent: {})
        }
        XCTAssertEqual(transport.requests.map(\.method), Array(repeating: "PROPFIND", count: 6))
        XCTAssertEqual(transport.requests.map { $0.headers["Depth"] }, ["0", "1", "1", "1", "1", "1"])
        XCTAssertEqual(transport.requests.first?.url, try transfer.chunk(3).url)
        XCTAssertTrue(transport.requests.allSatisfy {
            $0.headers["Destination"] == transfer.stage.absoluteString && $0.headers["OC-Total-Length"] == String(transfer.bytes)
        })
    }

    func testNextcloudReplacementBindsBothTagsAndChecksPredecessorBytes() async throws {
        let oldTag = "\"prior\""
        let stageTag = "\"assembled\""
        let newTag = "\"replacement\""
        let head = BoundedHTTPResponse(status: 200, headers: ["ETag": oldTag, "Content-Length": "3"])
        let transport = DAVScriptTransport([head, head, .init(status: 204, headers: ["ETag": newTag]),
            .init(status: 412), .init(status: 201)])
        let account = try client(transport)
        let intent = try account.nextcloudFileUploadIntent(name: "Mai ä.mp4", under: ["Videos"], direction: .videoUpload, id: UUID(), bytes: 7)
        func storedProof(final: URL, id: UUID) throws -> DAVAcknowledgedFileUpload {
            let fields: [String: Any] = ["stageID": id.uuidString, "finalURL": final.absoluteString, "strongETag": oldTag,
                "bytes": 3, "sha256": "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"]
            return try JSONDecoder().decode(DAVAcknowledgedFileUpload.self, from: JSONSerialization.data(withJSONObject: fields))
        }
        let predecessor = try storedProof(final: intent.final, id: UUID())
        try await account.verifyNextcloudFileUploadPredecessor(predecessor, for: intent,
            stream: ScriptedDAVOriginalStream(response: head, blocks: [Data("abc".utf8)]), requireCurrent: {})
        await expect(.conflict(status: 412)) {
            try await account.verifyNextcloudFileUploadPredecessor(predecessor, for: intent,
                stream: ScriptedDAVOriginalStream(response: head, blocks: [Data("abd".utf8)]), requireCurrent: {})
        }
        let tag = try await account.moveNextcloudUploadStage(intent, stageTag: stageTag, replacing: predecessor, requireCurrent: {})
        XCTAssertEqual(tag, newTag)
        await expect(.conflict(status: 412)) {
            _ = try await account.moveNextcloudUploadStage(intent, stageTag: stageTag, replacing: predecessor, requireCurrent: {})
        }
        await expect(.httpStatus(201)) {
            _ = try await account.moveNextcloudUploadStage(intent, stageTag: stageTag, replacing: predecessor, requireCurrent: {})
        }
        let selfProof = try storedProof(final: intent.final, id: intent.id)
        let otherName = try storedProof(final: intent.stage, id: UUID())
        let generic = try client(transport, type: .genericDAV)
        for invalid in [selfProof, otherName] {
            await expect(.resourceScopeRejected) {
                _ = try await account.moveNextcloudUploadStage(intent, stageTag: stageTag, replacing: invalid, requireCurrent: {})
            }
        }
        await expect(.resourceScopeRejected) {
            _ = try await generic.moveNextcloudUploadStage(intent, stageTag: stageTag, replacing: predecessor, requireCurrent: {})
        }
        XCTAssertEqual(transport.requests.map(\.method), ["HEAD", "HEAD", "MOVE", "MOVE", "MOVE"])
        XCTAssertTrue(transport.requests.prefix(2).allSatisfy { $0.url == intent.final && $0.headers["If-Match"] == oldTag })
        let condition = "<\(intent.stage.absoluteString)> ([\(stageTag)]) <\(intent.final.absoluteString)> ([\(oldTag)])"
        XCTAssertTrue(transport.requests.suffix(3).allSatisfy {
            $0.url == intent.stage && $0.headers["Destination"] == intent.final.absoluteString &&
                $0.headers["Overwrite"] == "T" && $0.headers["If-Match"] == stageTag && $0.headers["If"] == condition
        })
    }

    func testNextcloudFallbackUsesEncodedUsername() async throws {
        let transport = DAVScriptTransport([BoundedHTTPResponse(status: 404), BoundedHTTPResponse(status: 405)])
        let client = try DAVClient(server: base, username: "a/b ä", password: "fixture", transport: transport)
        let home = try await client.home(for: .calendar)
        XCTAssertTrue(home.absoluteString.hasSuffix("/remote.php/dav/calendars/a%2Fb%20%C3%A4/"))
        XCTAssertTrue(transport.requests[1].url.absoluteString.hasSuffix("/principals/users/a%2Fb%20%C3%A4/"))
    }

    func testCrossOriginRedirectCannotSendAuthorization() async throws {
        let transport = DAVScriptTransport([BoundedHTTPResponse(status: 307, headers: ["Location": "https://evil.example/dav/"])])
        await expect(.originRejected) { _ = try await self.client(transport).report(collection: self.calendarURL, kind: .calendar) }
        XCTAssertEqual(transport.requests.count, 1)
        XCTAssertEqual(transport.requests.first?.url.host, "cloud.example")
    }

    func testRejectedDiscoveryReferenceFallsBackOnlyToConfiguredOrigin() async throws {
        let transport = DAVScriptTransport([
            xml(row("/.well-known/caldav", "<d:current-user-principal><d:href>https://evil.example/principal/</d:href></d:current-user-principal>")),
            xml(row("/nextcloud/remote.php/dav/principals/users/person/", "<c:calendar-home-set><d:href>/calendars/person/</d:href></c:calendar-home-set>"))
        ])
        let home = try await client(transport).home(for: .calendar)
        XCTAssertEqual(home.absoluteString, "https://cloud.example/calendars/person/")
        XCTAssertEqual(transport.requests.count, 2)
        XCTAssertTrue(transport.requests.allSatisfy { $0.url.host == "cloud.example" })
        let malformed = DAVScriptTransport([BoundedHTTPResponse(status: 207, body: Data("<not-xml".utf8))])
        await expect(.malformedXML) { _ = try await self.client(malformed).home(for: .calendar) }
        XCTAssertEqual(malformed.requests.count, 1)
    }

    func testOverfullResourceListingFailsInsteadOfTruncating() async throws {
        let content = row(itemURL.absoluteString, "<c:calendar-data>BEGIN:VCALENDAR</c:calendar-data>")
        let transport = DAVScriptTransport([xml(String(repeating: content, count: DAVClient.listLimit + 1))])
        await expect(.responseTooLarge) { _ = try await self.client(transport).report(collection: self.calendarURL, kind: .calendar) }
    }

    func testSameOriginRedirectRetainsMethodBodyAndHasBoundedBudget() async throws {
        let transport = DAVScriptTransport([
            BoundedHTTPResponse(status: 301, headers: ["Location": "/calendars/person/personal/"]), xml("")
        ])
        let resources = try await client(transport).report(collection: calendarURL, kind: .calendar)
        XCTAssertTrue(resources.isEmpty)
        XCTAssertEqual(transport.requests.count, 2)
        XCTAssertEqual(transport.requests[0].body, transport.requests[1].body)
        XCTAssertEqual(transport.requests[1].method, "REPORT")
        XCTAssertLessThanOrEqual(transport.requests[1].timeout, transport.requests[0].timeout)
        let loop = DAVScriptTransport([BoundedHTTPResponse(status: 302, headers: ["location": "/again"]), BoundedHTTPResponse(status: 302, headers: ["location": "/again"])])
        await expect(.httpStatus(302)) { _ = try await self.client(loop).report(collection: self.calendarURL, kind: .calendar) }
        XCTAssertEqual(loop.requests.count, 2)
    }

    func testReportPreservesRawRecurrenceTasksAndUnknownProperties() async throws {
        let ics = "BEGIN:VCALENDAR\nBEGIN:VEVENT\nUID:stable-uid\nRRULE:FREQ=WEEKLY;COUNT=8\nEXDATE:20261115T090000Z\nX-MAGNOLIE-UNKNOWN:retain\nEND:VEVENT\nBEGIN:VEVENT\nUID:stable-uid\nRECURRENCE-ID:20261122T090000Z\nDTSTART:20261122T100000Z\nEND:VEVENT\nBEGIN:VTODO\nUID:task-1\nSTATUS:NEEDS-ACTION\nEND:VTODO\nEND:VCALENDAR\n"
        let transport = DAVScriptTransport([xml(row(itemURL.absoluteString, "<d:getetag>&quot;v1&quot;</d:getetag><c:calendar-data><![CDATA[\(ics)]]></c:calendar-data>"))])
        let resources = try await client(transport).report(collection: calendarURL, kind: .calendar)
        XCTAssertEqual(resources, [DAVResource(href: itemURL, etag: "\"v1\"", data: ics)])
        let requestBody = String(data: transport.requests[0].body, encoding: .utf8)!
        XCTAssertTrue(requestBody.contains("comp-filter name=\"VCALENDAR\""))
        XCTAssertEqual(transport.requests[0].maximumResponseBytes, DAVClient.itemLimit)
    }

    func testCardDAVReportPreservesVCardAndETag() async throws {
        let href = URL(string: "https://cloud.example/contacts/person/card.vcf")!
        let card = "BEGIN:VCARD\nVERSION:4.0\nUID:contact-1\nFN:Änne &amp; Team\nBDAY:20000102\nEND:VCARD"
        let transport = DAVScriptTransport([xml(row(href.absoluteString, "<d:getetag>W/&quot;revision&quot;</d:getetag><a:address-data><![CDATA[\(card)]]></a:address-data>"))])
        let resources = try await client(transport).report(collection: URL(string: "https://cloud.example/contacts/person/")!, kind: .addressbook)
        XCTAssertEqual(resources.first?.data, card)
        XCTAssertEqual(resources.first?.etag, "W/\"revision\"")
        XCTAssertTrue(String(data: transport.requests[0].body, encoding: .utf8)!.contains("addressbook-query"))
    }

    func testPartialReportsAndMissingDataAreRejected() async throws {
        for response in [
            xml(row(itemURL.absoluteString, "<c:calendar-data>BEGIN:VCALENDAR</c:calendar-data>", status: "404 Not Found")),
            xml("<d:response><d:href>\(itemURL.absoluteString)</d:href></d:response>"),
            BoundedHTTPResponse(status: 207, body: Data("<d:other xmlns:d=\"DAV:\"/>".utf8))
        ] {
            let transport = DAVScriptTransport([response])
            await expect(.partialMultistatus) { _ = try await self.client(transport).report(collection: self.calendarURL, kind: .calendar) }
        }
        let missing = DAVScriptTransport([xml(row(itemURL.absoluteString, "<d:getetag>v1</d:getetag>"))])
        await expect(.incompleteReport) { _ = try await self.client(missing).report(collection: self.calendarURL, kind: .calendar) }
    }

    func testReportRejectsOutsideCollectionTraversalAndDuplicates() async throws {
        let data = "<c:calendar-data>BEGIN:VCALENDAR</c:calendar-data>"
        for href in ["/calendars/person/other/item.ics", "/calendars/person/personal/../other/item.ics", "/calendars/person/personal/%2e%2e/other/item.ics", "/calendars/person/personalish/item.ics"] {
            let transport = DAVScriptTransport([xml(row(href, data))])
            await expect(.reportOutsideCollection) { _ = try await self.client(transport).report(collection: self.calendarURL, kind: .calendar) }
        }
        let duplicate = DAVScriptTransport([xml(row(itemURL.absoluteString, data) + row(itemURL.absoluteString, data))])
        await expect(.reportOutsideCollection) { _ = try await self.client(duplicate).report(collection: self.calendarURL, kind: .calendar) }
    }

    func testXMLRejectsEntitiesDTDsMalformedAndExcessiveDepth() async throws {
        let fixtures = [
            "<!DOCTYPE x [<!ENTITY x SYSTEM 'file:///etc/passwd'>]><d:multistatus xmlns:d='DAV:'>&x;</d:multistatus>",
            "<!DOCTYPE x [<!ENTITY x 'amplify'>]><d:multistatus xmlns:d='DAV:'>&x;</d:multistatus>",
            "<d:multistatus xmlns:d='DAV:'><d:response></d:multistatus>",
            "<d:multistatus xmlns:d='DAV:'>" + String(repeating: "<d:x>", count: 65) + String(repeating: "</d:x>", count: 65) + "</d:multistatus>",
            "\0<d:multistatus xmlns:d='DAV:'/>"
        ]
        for fixture in fixtures {
            let transport = DAVScriptTransport([BoundedHTTPResponse(status: 207, body: Data(fixture.utf8))])
            await expect(.malformedXML) { _ = try await self.client(transport).report(collection: self.calendarURL, kind: .calendar) }
        }
    }

    func testPutCreateAndDeleteSendConditionalHeadersAndPreserveBodies() async throws {
        let transport = DAVScriptTransport([
            BoundedHTTPResponse(status: 201, headers: ["ETag": "\"created\""]),
            BoundedHTTPResponse(status: 204, headers: ["etag": "\"changed\""]),
            BoundedHTTPResponse(status: 204), BoundedHTTPResponse(status: 404)
        ])
        let client = try client(transport)
        let ics = "BEGIN:VCALENDAR\r\nBEGIN:VEVENT\r\nUID:stable\r\nEND:VEVENT\r\nEND:VCALENDAR\r\n"
        let created = try await client.put(href: itemURL, data: ics, create: true)
        let changed = try await client.put(href: itemURL, data: ics, etag: created)
        let deleted = try await client.delete(href: itemURL, etag: changed)
        let missing = try await client.delete(href: itemURL, etag: changed)
        XCTAssertEqual(created, "\"created\""); XCTAssertEqual(changed, "\"changed\"")
        XCTAssertTrue(deleted); XCTAssertFalse(missing)
        XCTAssertEqual(transport.requests.map(\.method), ["PUT", "PUT", "DELETE", "DELETE"])
        XCTAssertEqual(transport.requests[0].headers["If-None-Match"], "*")
        XCTAssertNil(transport.requests[0].headers["If-Match"])
        XCTAssertEqual(transport.requests[1].headers["If-Match"], created)
        XCTAssertEqual(transport.requests[2].headers["If-Match"], changed)
        XCTAssertEqual(transport.requests[0].body, Data(ics.utf8))
        XCTAssertEqual(transport.requests[0].headers["Content-Type"], "text/calendar; charset=utf-8")
    }

    func testMissingETagsHeaderInjectionAndLocalAttachmentsFailBeforeNetwork() async throws {
        let transport = DAVScriptTransport([])
        let client = try client(transport)
        await expect(.missingETag) { _ = try await client.put(href: self.itemURL, data: "BEGIN:VCALENDAR") }
        await expect(.missingETag) { _ = try await client.delete(href: self.itemURL, etag: " ") }
        await expect(.missingETag) { _ = try await client.put(href: self.itemURL, data: "BEGIN:VCALENDAR", etag: "*") }
        await expect(.missingETag) { _ = try await client.delete(href: self.itemURL, etag: "v1\r\nInjected: header") }
        for attachment in ["ATTACH:file:///private/file", "ATTACH;FMTTYPE=\"image:png\":/private/file", "ATTACH;VALUE=URI:fi\r\n le:///private/file", "ATTACH:C:\\private\\file", "ATTACH:~/private/file"] {
            await expect(.localAttachment) { _ = try await client.put(href: self.itemURL, data: "BEGIN:VCALENDAR\r\n\(attachment)\r\nEND:VCALENDAR", create: true) }
        }
        XCTAssertTrue(transport.requests.isEmpty)
    }

    func testWildcardETagWhitespaceCannotWeakenPutOrDeletePreconditions() async throws {
        let transport = DAVScriptTransport([])
        let client = try client(transport)
        for etag in ["*", " * ", "* ", " *", "  *  ", "\t*\t", " \t* \t", "\"v1\", \"v2\"", "\"v1\",\"v2\"", "W/\"v1\", \"v2\"", "\"v1\",", " ,\"v1\"", "v1,v2", "\"a,b\", \"v2\""] {
            await expect(.missingETag) { _ = try await client.put(href: self.itemURL, data: "BEGIN:VCALENDAR", etag: etag) }
            await expect(.missingETag) { _ = try await client.delete(href: self.itemURL, etag: etag) }
        }
        XCTAssertTrue(transport.requests.isEmpty)
    }

    func testNonWildcardETagsKeepOriginalBytesForPutAndDelete() async throws {
        let etags = ["\"fixture-v1\"", " \"fixture-v1\" ", "W/\"fixture-v1\"", "\"a,b\"", "W/\"a,b\"", " \"a,b\" "]
        let transport = DAVScriptTransport(Array(repeating: BoundedHTTPResponse(status: 204), count: etags.count * 2))
        let client = try client(transport)
        for etag in etags {
            _ = try await client.put(href: itemURL, data: "BEGIN:VCALENDAR", etag: etag)
            _ = try await client.delete(href: itemURL, etag: etag)
        }
        XCTAssertEqual(transport.requests.compactMap { $0.headers["If-Match"] }, etags.flatMap { [$0, $0] })
    }

    func testAuthenticationPermissionAndConflictErrorsNeverReturnSuccess() async throws {
        for (status, expected) in [(401, DAVError.unauthorized), (403, .forbidden), (409, .conflict(status: 409)), (412, .conflict(status: 412)), (500, .httpStatus(500))] {
            let transport = DAVScriptTransport([BoundedHTTPResponse(status: status)])
            await expect(expected) { _ = try await self.client(transport).put(href: self.itemURL, data: "BEGIN:VCALENDAR", etag: "\"old\"") }
            XCTAssertEqual(transport.requests.count, 1)
        }
        let deletion = DAVScriptTransport([BoundedHTTPResponse(status: 412)])
        await expect(.conflict(status: 412)) { _ = try await self.client(deletion).delete(href: self.itemURL, etag: "\"old\"") }
    }

    func testInjectedTransportCannotBypassResponseSizeBound() async throws {
        let transport = DAVScriptTransport([BoundedHTTPResponse(status: 201, body: Data(repeating: 0x20, count: DAVClient.xmlLimit + 1))])
        await expect(.responseTooLarge) { _ = try await self.client(transport).put(href: self.itemURL, data: "BEGIN:VCALENDAR", create: true) }
    }

    func testURLSessionTransportRejectsNonHTTPSBeforeAnyConnection() async {
        let transport = URLSessionBoundedTransport()
        for url in ["http://localhost", "file:///tmp/no-read", "https://person:password@localhost"] {
            await expect(.invalidConfiguration) { _ = try await transport.send(BoundedHTTPRequest(url: URL(string: url)!)) }
        }
        await expect(.invalidConfiguration) { _ = try await transport.send(BoundedHTTPRequest(url: self.itemURL, timeout: 0)) }
        await expect(.invalidConfiguration) { _ = try await transport.send(BoundedHTTPRequest(url: self.itemURL, maximumResponseBytes: 0)) }
    }
}
