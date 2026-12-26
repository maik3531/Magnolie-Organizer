import Foundation
import CryptoKit
#if canImport(FoundationNetworking)
import FoundationNetworking
#endif
#if canImport(FoundationXML)
import FoundationXML
#endif

/// The transport never follows redirects. Callers must validate a new target before retrying.
public struct BoundedHTTPRequest {
    public let url: URL
    public let method: String
    public let headers: [String: String]
    public let body: Data
    public let timeout: TimeInterval
    public let maximumResponseBytes: Int

    public init(url: URL, method: String = "GET", headers: [String: String] = [:],
                body: Data = Data(), timeout: TimeInterval = 30,
                maximumResponseBytes: Int = 2 * 1024 * 1024) {
        self.url = url; self.method = method; self.headers = headers; self.body = body
        self.timeout = timeout; self.maximumResponseBytes = maximumResponseBytes
    }
}

public struct BoundedHTTPResponse {
    public let status: Int
    /// Header names are case insensitive; the initializer normalizes them to lowercase.
    public let headers: [String: String]
    public let body: Data
    public init(status: Int, headers: [String: String] = [:], body: Data = Data()) {
        self.status = status
        self.headers = headers.reduce(into: [:]) { $0[$1.key.lowercased()] = $1.value }
        self.body = body
    }
}

public protocol BoundedHTTPTransport {
    func send(_ request: BoundedHTTPRequest) async throws -> BoundedHTTPResponse
}

public enum DAVError: Error, Equatable {
    case invalidConfiguration
    case originRejected
    case responseTooLarge
    case timeout
    case malformedXML
    case partialMultistatus
    case incompleteReport
    case reportOutsideCollection
    case homeMissing
    case missingETag
    case weakETag
    case unexpectedContentEncoding
    case resourceScopeRejected
    case localAttachment
    case unauthorized
    case forbidden
    case conflict(status: Int)
    case httpStatus(Int)
    case invalidResponse
}

/// Uses the operating system's HTTPS trust evaluation, without a trust challenge override.
/// An ephemeral session avoids persisting credentials, DAV payloads or HTTP cookies to disk.
public struct URLSessionBoundedTransport: BoundedHTTPTransport, DispatchFencedHTTPTransport {
    private let startProbe: DAVHTTPStartProbe?
    private let protocolClasses: [AnyClass]?
    public init() { startProbe = nil; protocolClasses = nil }
    internal init(startProbe: DAVHTTPStartProbe?, protocolClasses: [AnyClass]? = nil) {
        self.startProbe = startProbe; self.protocolClasses = protocolClasses
    }
    public func send(_ request: BoundedHTTPRequest) async throws -> BoundedHTTPResponse {
        try await perform(request, authorization: nil)
    }
    internal func send(_ request: BoundedHTTPRequest, authorization: DAVReadDispatchAuthorization) async throws -> BoundedHTTPResponse {
        try await perform(request, authorization: authorization)
    }
    private func perform(_ request: BoundedHTTPRequest, authorization: DAVReadDispatchAuthorization?) async throws -> BoundedHTTPResponse {
        let operation = BoundedHTTPOperation(request, authorization: authorization, probe: startProbe, protocolClasses: protocolClasses)
        return try await withTaskCancellationHandler(operation: {
            try await withCheckedThrowingContinuation { operation.start($0) }
        }, onCancel: { operation.cancel() })
    }
}

private final class BoundedHTTPOperation: NSObject, URLSessionDataDelegate, DAVReadOperationCancellation, @unchecked Sendable {
    private let input: BoundedHTTPRequest
    private let authorization: DAVReadDispatchAuthorization?
    private let probe: DAVHTTPStartProbe?
    private let protocolClasses: [AnyClass]?
    private var registration: UUID?
    private let lock = NSLock()
    private var continuation: CheckedContinuation<BoundedHTTPResponse, Error>?
    private var finished = false
    private var cancelled = false
    private var session: URLSession?
    private var task: URLSessionDataTask?
    private var deadline: DispatchWorkItem?
    private var response: HTTPURLResponse?
    private var data = Data()
    init(_ request: BoundedHTTPRequest, authorization: DAVReadDispatchAuthorization?, probe: DAVHTTPStartProbe?, protocolClasses: [AnyClass]?) {
        input = request; self.authorization = authorization; self.probe = probe; self.protocolClasses = protocolClasses
    }

    func start(_ continuation: CheckedContinuation<BoundedHTTPResponse, Error>) {
        lock.lock()
        self.continuation = continuation
        if cancelled { lock.unlock(); finish(.failure(CancellationError())); return }
        guard let parts = URLComponents(url: input.url, resolvingAgainstBaseURL: false),
              parts.scheme?.lowercased() == "https", parts.host?.isEmpty == false,
              parts.user == nil, parts.password == nil, parts.fragment == nil,
              input.timeout.isFinite, input.timeout > 0, input.timeout <= 60,
              input.maximumResponseBytes > 0, input.maximumResponseBytes <= DAVClient.itemLimit else {
            lock.unlock(); finish(.failure(DAVError.invalidConfiguration)); return
        }
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = input.timeout
        configuration.timeoutIntervalForResource = input.timeout
        configuration.urlCache = nil
        configuration.httpCookieStorage = nil
        configuration.urlCredentialStorage = nil
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        if let protocolClasses { configuration.protocolClasses = protocolClasses }
        let session = URLSession(configuration: configuration, delegate: self, delegateQueue: nil)
        self.session = session
        var request = URLRequest(url: input.url, timeoutInterval: input.timeout)
        request.httpMethod = input.method
        request.httpBody = input.body.isEmpty ? nil : input.body
        for (name, value) in input.headers { request.setValue(value, forHTTPHeaderField: name) }
        let task = session.dataTask(with: request)
        self.task = task
        let deadline = DispatchWorkItem { [weak self] in self?.finish(.failure(DAVError.timeout)) }
        self.deadline = deadline
        let remaining = authorization.map { min(input.timeout, min($0.deadline, $0.gate.expires) - $0.gate.clock.now()) } ?? input.timeout
        guard remaining > 0 else { lock.unlock(); finish(.failure(DAVError.timeout)); return }
        DispatchQueue.global().asyncAfter(deadline: .now() + remaining, execute: deadline)
        lock.unlock()
        // The operation lock must be released BEFORE entering signer -> lease gates.
        guard probe?.beforeAuthorization() ?? true else { finish(.failure(DAVError.timeout)); return }
        do {
            if let authorization {
                let token = try authorization.gate.register(self)
                lock.lock(); let live = !finished
                if live { registration = token }; lock.unlock()
                if !live { authorization.gate.unregister(token); return }
            }
            func resume() throws {
                lock.lock(); defer { lock.unlock() }
                guard !finished, !cancelled, self.task === task else { throw CancellationError() }
                try authorization?.checkDeadlineAtResume()
                task.resume(); probe?.recordResume()
            }
            if let authorization { try authorization.start(input, resume) }
            else { try resume() }
        } catch { finish(.failure(error)) }
    }

    func cancel() {
        lock.lock(); cancelled = true; let started = continuation != nil; lock.unlock()
        if started { finish(.failure(CancellationError())) }
    }

    private func finish(_ result: Result<BoundedHTTPResponse, Error>) {
        lock.lock()
        guard !finished, let continuation else { lock.unlock(); return }
        finished = true; self.continuation = nil
        let session = self.session; self.session = nil
        let task = self.task; self.task = nil
        let registration = self.registration; self.registration = nil
        deadline?.cancel(); deadline = nil
        lock.unlock()
        if let registration { authorization?.gate.unregister(registration) }
        task?.cancel(); session?.invalidateAndCancel()
        continuation.resume(with: result)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask,
                    willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                    completionHandler: @escaping (URLRequest?) -> Void) {
        completionHandler(nil)
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive response: URLResponse,
                    completionHandler: @escaping (URLSession.ResponseDisposition) -> Void) {
        guard let http = response as? HTTPURLResponse else {
            completionHandler(.cancel); finish(.failure(DAVError.invalidResponse)); return
        }
        // A HEAD Content-Length describes the representation, not a received body.
        guard input.method == "HEAD" || response.expectedContentLength <= Int64(input.maximumResponseBytes) else {
            completionHandler(.cancel); finish(.failure(DAVError.responseTooLarge)); return
        }
        self.response = http
        completionHandler(.allow)
    }

    func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        guard input.method != "HEAD" || data.isEmpty else { finish(.failure(DAVError.invalidResponse)); return }
        guard data.count <= input.maximumResponseBytes - self.data.count else {
            finish(.failure(DAVError.responseTooLarge)); return
        }
        self.data.append(data)
    }

    func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        if let error {
            finish(.failure((error as? URLError)?.code == .timedOut ? DAVError.timeout : error))
        } else if let response {
            var headers: [String: String] = [:]
            for (key, value) in response.allHeaderFields {
                headers[String(describing: key).lowercased()] = String(describing: value)
            }
            finish(.success(BoundedHTTPResponse(status: response.statusCode, headers: headers, body: data)))
        } else { finish(.failure(DAVError.invalidResponse)) }
    }
}

public enum DAVKind: String { case calendar, addressbook }
public enum DAVAccountType: String { case nextcloud; case genericDAV = "generic-dav" }

public struct DAVCollection: Equatable {
    /// Compatible with the canonical v2.0.30 source_id: provider/kind + SHA256(absolute href).
    public let uid: String
    public let name: String
    public let href: URL
    public let kind: DAVKind
    public let supportsVtodo: Bool
    public let syncToken: String?
}

public struct DAVResource: Equatable {
    public let href: URL
    public let etag: String
    /// Raw server ICS/vCard is preserved, including unknown properties and recurrence exceptions.
    public let data: String
}

/// Exact identity-encoded resource read, not a recovered-write or durable-book acknowledgement.
/// GET never interprets byte equality or HTTP404 as successful journal resolution on its own.
public enum DAVResourceRead {
    public struct Binding {
        public let sourceUID: String, requestedHref: URL, finalHref: URL
        /// Decoded escaped-path UTF8 bytes, with no Unicode normalization-equivalent comparison.
        public let resourcePathBytes: Data
    }
    public struct Present {
        public let binding: Binding, etag: String, bytes: Data
        /// Only a syntactically strong specific HTTP ETag can construct this result.
    }
    case present(Present)
    case absent(Binding)
}

/// DAV resource transfer only. Scheduling, local merge/deletion journals and atomic profile saves
/// belong to the sync coordinator, which must not report sync success on transfer alone.
public final class DAVClient {
    public static let xmlLimit = 2 * 1024 * 1024
    public static let itemLimit = 42 * 1024 * 1024
    public static let listLimit = 10_000
    public let server: URL
    public let username: String
    public let accountType: DAVAccountType
    private let password: String
    private let transport: any BoundedHTTPTransport
    private let timeout: TimeInterval
    private static let dav = "DAV:"
    private static let cal = "urn:ietf:params:xml:ns:caldav"
    private static let card = "urn:ietf:params:xml:ns:carddav"

    public init(server: String, username: String, password: String,
                accountType: DAVAccountType = .nextcloud,
                transport: any BoundedHTTPTransport = URLSessionBoundedTransport(),
                timeout: TimeInterval = 60) throws {
        let trimmed = server.trimmingCharacters(in: .whitespacesAndNewlines)
        guard var parts = URLComponents(string: trimmed),
              parts.scheme?.lowercased() == "https", let host = parts.host, !host.isEmpty,
              parts.user == nil, parts.password == nil, parts.query == nil, parts.fragment == nil,
              parts.port.map({ (1...65535).contains($0) }) ?? true,
              !trimmed.contains("\\"), !trimmed.unicodeScalars.contains(where: { $0.value < 32 }),
              timeout.isFinite, timeout > 0 else { throw DAVError.invalidConfiguration }
        let user = username.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !user.isEmpty, user.count <= 256, !user.contains(":"),
              !user.unicodeScalars.contains(where: { $0.value < 32 || $0.value == 127 }) else {
            throw DAVError.invalidConfiguration
        }
        parts.scheme = "https"; parts.host = host.lowercased()
        if parts.port == 443 { parts.port = nil }
        parts.percentEncodedPath = parts.percentEncodedPath == "/" ? "" : parts.percentEncodedPath
        while parts.percentEncodedPath.hasSuffix("/") { parts.percentEncodedPath.removeLast() }
        guard let url = parts.url else { throw DAVError.invalidConfiguration }
        self.server = url; self.username = user; self.password = password
        self.accountType = accountType; self.transport = transport; self.timeout = min(timeout, 60)
    }

    public func sameOriginURL(_ value: String, relativeTo base: URL? = nil) throws -> URL {
        guard !value.contains("\\"), !value.unicodeScalars.contains(where: { $0.value < 32 }),
              let url = URL(string: value, relativeTo: base ?? URL(string: server.absoluteString + "/"))?.absoluteURL,
              var parts = URLComponents(url: url, resolvingAgainstBaseURL: true),
              parts.scheme?.lowercased() == "https", parts.host?.lowercased() == server.host?.lowercased(),
              (parts.port ?? 443) == (server.port ?? 443), parts.user == nil, parts.password == nil,
              parts.query == nil, parts.fragment == nil else { throw DAVError.originRejected }
        parts.scheme = "https"; parts.host = server.host; parts.port = server.port
        guard let safe = parts.url else { throw DAVError.originRejected }
        return safe.standardized
    }

    public static func sourceID(kind: DAVKind, href: URL, accountType: DAVAccountType = .nextcloud) -> String {
        let hash = SHA256.hash(data: Data(href.absoluteString.utf8)).map { String(format: "%02x", $0) }.joined()
        return "\(accountType.rawValue)-\(kind.rawValue):\(hash)"
    }

    private func request(_ method: String, url: URL, body: Data = Data(), headers: [String: String] = [:],
                         limit: Int = DAVClient.xmlLimit, expected: Set<Int>,
                         validateDestination: ((String, URL?) throws -> Void)? = nil,
                         allowRedirect: Bool = true) async throws -> (BoundedHTTPResponse, URL) {
        try validateDestination?(url.absoluteString, nil)
        var target = try sameOriginURL(url.absoluteString)
        let headers = authenticatedHeaders(headers)
        let started = ProcessInfo.processInfo.systemUptime
        for attempt in 0...1 {
            try Task.checkCancellation()
            let remaining = timeout - (ProcessInfo.processInfo.systemUptime - started)
            guard remaining > 0 else { throw DAVError.timeout }
            let response = try await transport.send(BoundedHTTPRequest(url: target, method: method,
                headers: headers, body: body, timeout: remaining, maximumResponseBytes: limit))
            try Task.checkCancellation()
            guard (ProcessInfo.processInfo.systemUptime - started) <= timeout else { throw DAVError.timeout }
            guard response.body.count <= limit else { throw DAVError.responseTooLarge }
            if (300..<400).contains(response.status) {
                guard allowRedirect, attempt == 0, let location = response.headers["location"] else {
                    throw DAVError.httpStatus(response.status)
                }
                try validateDestination?(location, target)
                target = try sameOriginURL(location, relativeTo: target)
                continue
            }
            switch response.status {
            case 401: throw DAVError.unauthorized
            case 403: throw DAVError.forbidden
            case 409, 412: throw DAVError.conflict(status: response.status)
            default: break
            }
            guard expected.contains(response.status) else { throw DAVError.httpStatus(response.status) }
            return (response, target)
        }
        throw DAVError.invalidResponse
    }

    private func authenticatedHeaders(_ headers: [String: String]) -> [String: String] {
        var headers = headers
        headers["Authorization"] = "Basic " + Data("\(username):\(password)".utf8).base64EncodedString()
        headers["User-Agent"] = "Magnolie-Organizer-macOS/2.0.30"
        return headers
    }

    private func propfind(_ url: URL, properties: String, depth: String = "0") async throws -> ([DAVRow], URL) {
        let body = "<d:propfind xmlns:d=\"DAV:\" xmlns:c=\"\(Self.cal)\" xmlns:a=\"\(Self.card)\"><d:prop>\(properties)</d:prop></d:propfind>"
        let (response, target) = try await request("PROPFIND", url: url, body: Data(body.utf8),
            headers: ["Depth": depth, "Content-Type": "application/xml; charset=utf-8"], expected: [207])
        return (try DAVXML.rows(response.body, strict: false), target)
    }

    func verifyFileRoot() async throws {
        try await verifyFileCollection([])
    }

    private static let filePathSegment = CharacterSet(charactersIn: "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-._~")
    static func encodedFileFolder(_ components: [String]) throws -> String {
        guard components.count <= 32 else { throw DAVError.resourceScopeRejected }
        let suffix = try components.map { component -> String in
            guard !component.isEmpty, component != ".", component != "..", component.utf8.count <= 4096,
                  !component.contains("/"), !component.contains("\\"),
                  !component.unicodeScalars.contains(where: { $0.value < 32 || $0.value == 127 }),
                   let encoded = component.addingPercentEncoding(withAllowedCharacters: filePathSegment) else {
                throw DAVError.resourceScopeRejected
            }
            return encoded + "/"
        }.joined()
        guard suffix.utf8.count <= 4096 else { throw DAVError.resourceScopeRejected }
        return suffix
    }

    private func nextcloudFileUserSegment() throws -> String {
        guard username != ".", username != "..", !username.contains("/"), !username.contains("\\"),
              let user = username.addingPercentEncoding(withAllowedCharacters: Self.filePathSegment) else {
            throw DAVError.invalidConfiguration
        }
        return user
    }

    private func exactFileTarget(_ requested: String) throws -> (url: URL, path: Data) {
        let requestedPath = try Self.recoveryPath(requested)
        let target = try sameOriginURL(requested)
        guard try Self.recoveryPath(target.absoluteString) == requestedPath else { throw DAVError.resourceScopeRejected }
        return (target, requestedPath)
    }

    private func fileCollectionTarget(_ components: [String]) throws -> (url: URL, path: Data) {
        let suffix = try Self.encodedFileFolder(components)
        let rootPath = try accountType == .nextcloud ? "/remote.php/dav/files/\(nextcloudFileUserSegment())/" : "/"
        return try exactFileTarget(server.absoluteString + rootPath + suffix)
    }

    func verifyFileCollection(_ components: [String]) async throws {
        let (target, requestedPath) = try fileCollectionTarget(components)
        let query = "<d:propfind xmlns:d=\"DAV:\"><d:prop><d:resourcetype/></d:prop></d:propfind>"
        let (response, _) = try await request("PROPFIND", url: target, body: Data(query.utf8),
            headers: ["Depth": "0", "Content-Type": "application/xml; charset=utf-8"], expected: [207], allowRedirect: false)
        guard let row = try DAVXML.rows(response.body, strict: true, exactFileRoot: true).first,
              let type = row.properties[Self.dav + "|resourcetype"], type.children.count == 1,
              type.children.first?.key == Self.dav + "|collection" else {
            throw DAVError.invalidResponse
        }
        let returnedPath = try Self.rawResolvedRecoveryPath(row.href, relativeTo: target)
        _ = try sameOriginURL(row.href, relativeTo: target)
        guard returnedPath == requestedPath || returnedPath == Data(requestedPath.dropLast()) else {
            throw DAVError.invalidResponse
        }
    }

    func genericFileUploadIntent(name: String, under components: [String], direction: DAVFileFolderDirection,
                                 id: UUID) throws -> DAVGenericFileUploadIntent {
        guard accountType == .genericDAV else { throw DAVError.resourceScopeRejected }
        let token = id.uuidString.lowercased().replacingOccurrences(of: "-", with: "")
        let targets = try fileUploadTargets(name: name, under: components, direction: direction, stageName: ".magnolie-upload-\(token).part")
        return try DAVGenericFileUploadIntent(id: id, final: targets.final, stage: targets.stage)
    }

    func nextcloudFileUploadIntent(name: String, under components: [String], direction: DAVFileFolderDirection,
                                   id: UUID, bytes: Int64) throws -> DAVNextcloudFileUploadIntent {
        guard accountType == .nextcloud, bytes > 0, bytes <= DAVNextcloudFileUploadIntent.maximumBytes else {
            throw DAVError.resourceScopeRejected
        }
        let token = id.uuidString.lowercased()
        let targets = try fileUploadTargets(name: name, under: components, direction: direction, stageName: ".magnolie-upload-\(token).stage")
        let collection = try nextcloudUploadCollection(id)
        let assemblySource = try exactFileTarget(collection.absoluteString + ".file").url
        return DAVNextcloudFileUploadIntent(id: id, bytes: bytes, final: targets.final, stage: targets.stage,
            collection: collection, assemblySource: assemblySource)
    }

    private func nextcloudUploadCollection(_ id: UUID) throws -> URL {
        guard accountType == .nextcloud else { throw DAVError.resourceScopeRejected }
        let user = try nextcloudFileUserSegment()
        return try exactFileTarget(server.absoluteString + "/remote.php/dav/uploads/\(user)/magnolie-original-\(id.uuidString.lowercased())/").url
    }

    private func requireCurrentNextcloudCollection(_ intent: DAVNextcloudFileUploadIntent) throws -> URL {
        let collection = try nextcloudUploadCollection(intent.id)
        guard OpaqueUTF8Identity(collection.absoluteString) == OpaqueUTF8Identity(intent.collection.absoluteString) else {
            throw DAVError.resourceScopeRejected
        }
        return collection
    }

    func requireAvailableNextcloudUploadNames(_ intent: DAVNextcloudFileUploadIntent,
                                              replacing predecessor: DAVAcknowledgedFileUpload? = nil,
                                              requireCurrent: () async throws -> Void) async throws {
        _ = try requireCurrentNextcloudCollection(intent)
        if let predecessor {
            try requireNextcloudPredecessorIdentity(predecessor, for: intent)
            try await requireCurrent()
            _ = try await fileUploadPredecessorHead(predecessor, final: intent.final)
            try await requireCurrent()
        } else {
            try await requireAvailableFileUploadTarget(intent.final, requireCurrent: requireCurrent)
        }
        try await requireAvailableFileUploadTarget(intent.stage, requireCurrent: requireCurrent)
    }

    func requireAvailableNextcloudFinal(_ intent: DAVNextcloudFileUploadIntent,
                                       requireCurrent: () async throws -> Void) async throws {
        _ = try requireCurrentNextcloudCollection(intent)
        try await requireAvailableFileUploadTarget(intent.final, requireCurrent: requireCurrent)
    }

    private func requireAvailableFileUploadTarget(_ target: URL, requireCurrent: () async throws -> Void) async throws {
        try await requireCurrent()
        let (response, _) = try await request("HEAD", url: target, headers: ["Accept-Encoding": "identity"],
            limit: 1, expected: [200, 404], allowRedirect: false)
        try await requireCurrent()
        guard response.body.isEmpty else { throw DAVError.invalidResponse }
        guard response.status == 404 else { throw DAVError.conflict(status: 412) }
    }

    func createNextcloudUploadCollection(_ intent: DAVNextcloudFileUploadIntent,
                                         requireCurrent: () async throws -> Void) async throws {
        let collection = try requireCurrentNextcloudCollection(intent)
        try await requireCurrent()
        _ = try await request("MKCOL", url: collection,
            headers: ["Destination": intent.stage.absoluteString, "OC-Total-Length": String(intent.bytes)],
            expected: [201], allowRedirect: false)
        try await requireCurrent()
    }

    func nextcloudChunkReceipt(_ intent: DAVNextcloudFileUploadIntent, number: Int,
                               requireCurrent: () async throws -> Void) async throws -> DAVNextcloudChunkReceipt {
        let observed = try await observeNextcloudChunks(intent, number: number, requireCurrent: requireCurrent)
        guard let receipt = observed[number] else { throw DAVError.invalidResponse }
        return receipt
    }

    func nextcloudChunkUploadRequest(_ intent: DAVNextcloudFileUploadIntent, number: Int) throws -> URLRequest {
        _ = try requireCurrentNextcloudCollection(intent)
        let chunk = try intent.chunk(number)
        var request = URLRequest(url: chunk.url)
        request.httpMethod = "PUT"
        request.allHTTPHeaderFields = authenticatedHeaders(nextcloudUploadHeaders(intent).merging([
            "Content-Length": String(chunk.bytes), "Content-Type": "application/octet-stream", "If-None-Match": "*"
        ]) { _, value in value })
        return request
    }

    func assembleNextcloudUpload(_ intent: DAVNextcloudFileUploadIntent,
                                 requireCurrent: () async throws -> Void) async throws -> String? {
        let collection = try requireCurrentNextcloudCollection(intent)
        let source = try exactFileTarget(collection.absoluteString + ".file").url
        guard OpaqueUTF8Identity(source.absoluteString) == OpaqueUTF8Identity(intent.assemblySource.absoluteString) else {
            throw DAVError.resourceScopeRejected
        }
        try await requireCurrent()
        var headers = nextcloudUploadHeaders(intent)
        headers["Overwrite"] = "F"
        let (response, _) = try await request("MOVE", url: source, headers: headers, limit: 8192, expected: [201], allowRedirect: false)
        try await requireCurrent()
        return Self.strongFileTag(response.headers["etag"])
    }

    func inspectNextcloudAssembly(_ intent: DAVNextcloudFileUploadIntent, original: DAVFileOriginalRead,
        stream: any DAVFileOriginalTransport, requireCurrent: () async throws -> Void) async throws -> DAVGenericFileUploadObservation {
        _ = try requireCurrentNextcloudCollection(intent)
        guard intent.bytes == original.bytes else { throw DAVError.resourceScopeRejected }
        return try await inspectFileUploadResource(intent.stage, original: original, stream: stream, requireCurrent: requireCurrent)
    }

    func verifyNextcloudFileUploadPredecessor(_ previous: DAVAcknowledgedFileUpload, for intent: DAVNextcloudFileUploadIntent,
        stream: any DAVFileOriginalTransport, requireCurrent: () async throws -> Void) async throws {
        _ = try requireCurrentNextcloudCollection(intent)
        try requireNextcloudPredecessorIdentity(previous, for: intent)
        try await verifyFileUploadPredecessor(previous, final: intent.final, stream: stream, requireCurrent: requireCurrent)
    }

    private func requireNextcloudPredecessorIdentity(_ previous: DAVAcknowledgedFileUpload, for intent: DAVNextcloudFileUploadIntent) throws {
        guard previous.stageID != intent.id else { throw DAVError.resourceScopeRejected }
        try Self.requireTaggedFileUploadETag(previous.strongETag)
    }

    func moveNextcloudUploadStage(_ intent: DAVNextcloudFileUploadIntent, stageTag: String,
                                  replacing predecessor: DAVAcknowledgedFileUpload? = nil,
                                  requireCurrent: () async throws -> Void) async throws -> String? {
        _ = try requireCurrentNextcloudCollection(intent)
        guard Self.strongFileTag(stageTag) != nil else { throw DAVError.missingETag }
        guard predecessor?.stageID != intent.id else { throw DAVError.resourceScopeRejected }
        try await requireCurrent()
        let tag = try await moveFileUploadStage(intent.stage, final: intent.final, stageTag: stageTag, replacing: predecessor)
        try await requireCurrent()
        return tag
    }

    func inspectNextcloudFinal(_ intent: DAVNextcloudFileUploadIntent, original: DAVFileOriginalRead,
        stream: any DAVFileOriginalTransport, requireCurrent: () async throws -> Void) async throws -> DAVGenericFileUploadObservation {
        _ = try requireCurrentNextcloudCollection(intent)
        guard intent.bytes == original.bytes else { throw DAVError.resourceScopeRejected }
        return try await inspectFileUploadResource(intent.final, original: original, stream: stream, requireCurrent: requireCurrent)
    }

    private func nextcloudUploadHeaders(_ intent: DAVNextcloudFileUploadIntent) -> [String: String] {
        ["Destination": intent.stage.absoluteString, "OC-Total-Length": String(intent.bytes)]
    }

    func missingNextcloudChunks(_ intent: DAVNextcloudFileUploadIntent, retained: [Int: DAVNextcloudChunkReceipt],
                                requireCurrent: () async throws -> Void) async throws -> [Int] {
        for (number, receipt) in retained {
            guard try intent.chunk(number).bytes == receipt.bytes, Self.strongFileTag(receipt.strongETag) != nil else {
                throw DAVError.invalidResponse
            }
        }
        let observed = try await observeNextcloudChunks(intent, number: nil, requireCurrent: requireCurrent)
        // A visible part without the original PUT and readback receipt is not ours.
        guard observed.allSatisfy({ retained[$0.key] == $0.value }) else { throw DAVError.invalidResponse }
        return (1...intent.chunkCount).filter { observed[$0] == nil }
    }

    private func observeNextcloudChunks(_ intent: DAVNextcloudFileUploadIntent, number: Int?,
        requireCurrent: () async throws -> Void) async throws -> [Int: DAVNextcloudChunkReceipt] {
        let collection = try requireCurrentNextcloudCollection(intent)
        let target = try number.map { try intent.chunk($0).url } ?? collection
        let root = try Self.recoveryPath(collection.absoluteString)
        let rootWithoutSlash = Data(root.dropLast())
        let query = "<d:propfind xmlns:d=\"DAV:\"><d:prop><d:resourcetype/><d:getcontentlength/><d:getetag/></d:prop></d:propfind>"
        try await requireCurrent()
        let (response, _) = try await request("PROPFIND", url: target, body: Data(query.utf8),
            headers: nextcloudUploadHeaders(intent).merging([
                "Depth": number == nil ? "1" : "0", "Content-Type": "application/xml; charset=utf-8"
            ]) { _, value in value },
            limit: 8 * 1024 * 1024, expected: [207], allowRedirect: false)
        try await requireCurrent()
        var observed: [Int: DAVNextcloudChunkReceipt] = [:]
        var members = Set<Data>()
        var sawCollection = false
        for row in try DAVXML.rows(response.body, strict: true, fileListing: true) {
            try Task.checkCancellation()
            let path = try Self.rawResolvedRecoveryPath(row.href, relativeTo: collection)
            let href = try sameOriginURL(row.href, relativeTo: collection)
            guard try Self.recoveryPath(href.absoluteString) == path else { throw DAVError.resourceScopeRejected }
            let type = row.properties[Self.dav + "|resourcetype"]
            if path == root || path == rootWithoutSlash {
                guard number == nil, !sawCollection, type?.children.count == 1, type?.children.first?.key == Self.dav + "|collection" else {
                    throw DAVError.invalidResponse
                }
                sawCollection = true
                continue
            }
            guard path.starts(with: root) else { throw DAVError.resourceScopeRejected }
            let member = Data(path.dropFirst(root.count))
            guard members.insert(member).inserted else { throw DAVError.invalidResponse }
            if number == nil && (member == Data(".file".utf8) || member == Data(".target".utf8)) { continue }
            guard member.count == 5, member.allSatisfy({ (48...57).contains($0) }),
                  let index = Int(String(decoding: member, as: UTF8.self)), number == nil || index == number else {
                throw DAVError.resourceScopeRejected
            }
            let chunk = try intent.chunk(index)
            let length = row.properties[Self.dav + "|getcontentlength"]
            let etag = row.properties[Self.dav + "|getetag"]
            guard type?.children.isEmpty == true, length?.children.isEmpty == true, etag?.children.isEmpty == true,
                  length?.text.trimmingCharacters(in: .whitespacesAndNewlines) == String(chunk.bytes),
                  let tag = Self.strongFileTag(etag?.text.trimmingCharacters(in: .whitespacesAndNewlines)) else {
                throw DAVError.invalidResponse
            }
            observed[index] = DAVNextcloudChunkReceipt(bytes: chunk.bytes, strongETag: tag)
        }
        guard number == nil ? sawCollection : observed.count == 1 else { throw DAVError.invalidResponse }
        try await requireCurrent()
        return observed
    }

    private func fileUploadTargets(name: String, under components: [String], direction: DAVFileFolderDirection,
                                   stageName: String) throws -> (final: URL, stage: URL) {
        guard direction.isUpload, !name.lowercased().hasPrefix(".magnolie-"),
              direction.originalExtensions.contains((name as NSString).pathExtension.lowercased()) else {
            throw DAVError.resourceScopeRejected
        }
        let (collection, path) = try fileCollectionTarget(components)
        func member(_ leaf: String) throws -> URL {
            let encodedLeaf = String(try Self.encodedFileFolder([leaf]).dropLast())
            let target = try sameOriginURL(collection.absoluteString + encodedLeaf)
            guard try Self.recoveryPath(target.absoluteString) == path + Data(leaf.utf8) else { throw DAVError.resourceScopeRejected }
            return target
        }
        return try (member(name), member(stageName))
    }

    func requireAvailableGenericFileUploadName(_ intent: DAVGenericFileUploadIntent) async throws {
        let (response, _) = try await request("HEAD", url: intent.final, headers: ["Accept-Encoding": "identity"],
                                             limit: 1, expected: [200, 404], allowRedirect: false)
        guard response.status == 404 else { throw DAVError.conflict(status: 412) }
    }

    func requireGenericFileUploadPredecessor(_ previous: DAVAcknowledgedFileUpload, for intent: DAVGenericFileUploadIntent) async throws {
        // A tag which cannot be represented in a tagged DAV If list cannot
        // authorize a later replacement, even if ordinary HEAD accepts it.
        guard accountType == .genericDAV else { throw DAVError.resourceScopeRejected }
        try Self.requireTaggedFileUploadETag(previous.strongETag)
        _ = try await fileUploadPredecessorHead(previous, final: intent.final)
    }

    func verifyGenericFileUploadPredecessor(_ previous: DAVAcknowledgedFileUpload, for intent: DAVGenericFileUploadIntent,
        stream: any DAVFileOriginalTransport, requireCurrent: () async throws -> Void) async throws {
        guard accountType == .genericDAV else { throw DAVError.resourceScopeRejected }
        try await verifyFileUploadPredecessor(previous, final: intent.final, stream: stream, requireCurrent: requireCurrent)
    }

    private func verifyFileUploadPredecessor(_ previous: DAVAcknowledgedFileUpload, final: URL,
        stream: any DAVFileOriginalTransport, requireCurrent: () async throws -> Void) async throws {
        try await requireCurrent()
        let tag = try await fileUploadPredecessorHead(previous, final: final)
        let result = try await readOriginalFileRepresentation(final, length: previous.bytes, tag: tag,
            stream: stream, requireCurrent: requireCurrent, receive: { _ in })
        guard result.sha256 == previous.sha256 else { throw DAVError.conflict(status: 412) }
    }

    private func fileUploadPredecessorHead(_ previous: DAVAcknowledgedFileUpload, final: URL) async throws -> String {
        let expected = try fileUploadPredecessorTag(previous, final: final)
        let (head, _) = try await request("HEAD", url: final,
            headers: ["Accept-Encoding": "identity", "If-Match": expected],
            limit: 1, expected: [200, 404], allowRedirect: false)
        guard head.status == 200, let tag = Self.strongFileTag(head.headers["etag"]),
              OpaqueUTF8Identity(tag) == OpaqueUTF8Identity(expected) else { throw DAVError.conflict(status: 412) }
        guard head.body.isEmpty else { throw DAVError.invalidResponse }
        try Self.checkOriginalFileResponse(head, status: 200, length: previous.bytes, range: nil, tag: tag, requireLength: true)
        return tag
    }

    private func fileUploadPredecessorTag(_ previous: DAVAcknowledgedFileUpload, final: URL) throws -> String {
        guard OpaqueUTF8Identity(previous.finalURL) == OpaqueUTF8Identity(final.absoluteString),
              try sameOriginURL(final.absoluteString) == final else { throw DAVError.resourceScopeRejected }
        guard let tag = Self.strongFileTag(previous.strongETag) else { throw DAVError.missingETag }
        return tag
    }

    func publishedFileDeletionIntent(_ proof: DAVAcknowledgedFileUpload, name: String, under components: [String],
                                     direction: DAVFileFolderDirection) throws -> DAVPublishedFileDeletionIntent {
        let final: URL
        switch accountType {
        case .genericDAV:
            final = try genericFileUploadIntent(name: name, under: components, direction: direction, id: proof.stageID).final
        case .nextcloud:
            final = try nextcloudFileUploadIntent(name: name, under: components, direction: direction, id: proof.stageID, bytes: proof.bytes).final
        }
        _ = try fileUploadPredecessorTag(proof, final: final)
        return DAVPublishedFileDeletionIntent(account: fileDeletionAccount, final: final, proof: proof)
    }

    func verifyPublishedFileBeforeDeletion(_ intent: DAVPublishedFileDeletionIntent, stream: any DAVFileOriginalTransport,
                                           requireCurrent: () async throws -> Void) async throws {
        guard intent.account == fileDeletionAccount else { throw DAVError.resourceScopeRejected }
        try await verifyFileUploadPredecessor(intent.proof, final: intent.final, stream: stream, requireCurrent: requireCurrent)
    }

    func deletePublishedFile(_ intent: DAVPublishedFileDeletionIntent) async throws {
        guard intent.account == fileDeletionAccount else { throw DAVError.resourceScopeRejected }
        let tag = try fileUploadPredecessorTag(intent.proof, final: intent.final)
        _ = try await request("DELETE", url: intent.final, headers: ["If-Match": tag],
                              limit: 0, expected: [204], allowRedirect: false)
    }

    func requirePublishedFileAbsent(_ intent: DAVPublishedFileDeletionIntent, requireCurrent: () async throws -> Void) async throws {
        guard intent.account == fileDeletionAccount else { throw DAVError.resourceScopeRejected }
        _ = try fileUploadPredecessorTag(intent.proof, final: intent.final)
        try await requireAvailableFileUploadTarget(intent.final, requireCurrent: requireCurrent)
    }

    private var fileDeletionAccount: OpaqueUTF8Identity {
        OpaqueUTF8Identity(parts: [accountType.rawValue, server.absoluteString, username])
    }

    static func requireTaggedFileUploadETag(_ tag: String) throws {
        guard strongFileTag(tag) != nil,
              tag.utf8.allSatisfy({ $0 <= 0x7e && $0 != 0x5b && $0 != 0x5d }) else { throw DAVError.missingETag }
    }

    func genericFileUploadRequest(_ intent: DAVGenericFileUploadIntent, bytes: Int64) throws -> URLRequest {
        guard accountType == .genericDAV, bytes >= 0, try sameOriginURL(intent.stage.absoluteString) == intent.stage else {
            throw DAVError.resourceScopeRejected
        }
        var request = URLRequest(url: intent.stage)
        request.httpMethod = "PUT"
        request.allHTTPHeaderFields = authenticatedHeaders([
            "Content-Length": String(bytes), "Content-Type": "application/octet-stream", "If-None-Match": "*"
        ])
        return request
    }

    func inspectGenericFileUploadStage(_ intent: DAVGenericFileUploadIntent, original: DAVFileOriginalRead,
        stream: any DAVFileOriginalTransport, requireCurrent: () async throws -> Void) async throws -> DAVGenericFileUploadObservation {
        guard accountType == .genericDAV else { throw DAVError.resourceScopeRejected }
        return try await inspectFileUploadResource(intent.stage, original: original, stream: stream, requireCurrent: requireCurrent)
    }

    func inspectGenericFileUploadFinal(_ intent: DAVGenericFileUploadIntent, original: DAVFileOriginalRead,
        stream: any DAVFileOriginalTransport, requireCurrent: () async throws -> Void) async throws -> DAVGenericFileUploadObservation {
        guard accountType == .genericDAV else { throw DAVError.resourceScopeRejected }
        return try await inspectFileUploadResource(intent.final, original: original, stream: stream, requireCurrent: requireCurrent)
    }

    func moveGenericFileUploadStage(_ intent: DAVGenericFileUploadIntent, stageTag: String,
                                    replacing predecessor: DAVAcknowledgedFileUpload? = nil) async throws -> String? {
        guard accountType == .genericDAV, Self.strongFileTag(stageTag) != nil else { throw DAVError.resourceScopeRejected }
        return try await moveFileUploadStage(intent.stage, final: intent.final, stageTag: stageTag, replacing: predecessor)
    }

    private func moveFileUploadStage(_ stage: URL, final: URL, stageTag: String,
                                     replacing predecessor: DAVAcknowledgedFileUpload?) async throws -> String? {
        guard try sameOriginURL(stage.absoluteString) == stage, try sameOriginURL(final.absoluteString) == final else {
            throw DAVError.resourceScopeRejected
        }
        var headers = [
            "Destination": final.absoluteString, "Overwrite": "F", "If-Match": stageTag
        ]
        let expected: Int
        if let predecessor {
            try Self.requireTaggedFileUploadETag(stageTag)
            let previousTag = try fileUploadPredecessorTag(predecessor, final: final)
            try Self.requireTaggedFileUploadETag(previousTag)
            headers["Overwrite"] = "T"
            headers["If"] = "<\(stage.absoluteString)> ([\(stageTag)]) <\(final.absoluteString)> ([\(previousTag)])"
            expected = 204
        } else {
            expected = 201
        }
        let (response, _) = try await request("MOVE", url: stage, headers: headers, limit: 8192,
                                              expected: [expected], allowRedirect: false)
        return Self.strongFileTag(response.headers["etag"])
    }

    private func inspectFileUploadResource(_ href: URL, original: DAVFileOriginalRead,
        stream: any DAVFileOriginalTransport, requireCurrent: () async throws -> Void) async throws -> DAVGenericFileUploadObservation {
        guard try sameOriginURL(href.absoluteString) == href else { throw DAVError.resourceScopeRejected }
        try await requireCurrent()
        let (head, _) = try await request("HEAD", url: href, headers: ["Accept-Encoding": "identity"],
                                          limit: 1, expected: [200, 404], allowRedirect: false)
        try await requireCurrent()
        guard head.body.isEmpty else { throw DAVError.invalidResponse }
        if head.status == 404 { return .missing }
        guard let tag = Self.strongFileTag(head.headers["etag"]) else { throw DAVError.missingETag }
        try Self.checkOriginalFileResponse(head, status: 200, length: original.bytes, range: nil, tag: tag, requireLength: true)
        let readBack = try await readOriginalFileRepresentation(href, length: original.bytes, tag: tag,
                                                                stream: stream, requireCurrent: requireCurrent, receive: { _ in })
        guard readBack == original else { throw DAVFileOriginalStageError.digestMismatch }
        return .verified(strongETag: tag)
    }

    private static func fileDownloadExtensions(_ direction: DAVFileFolderDirection) throws -> Set<String> {
        guard !direction.isUpload else { throw DAVError.resourceScopeRejected }
        return direction.originalExtensions
    }

    // This view provides read candidates only. A missing or filtered row carries no deletion authority.
    func listFileDownloadOriginals(_ components: [String], direction: DAVFileFolderDirection) async throws -> [DAVFileDownloadOriginal] {
        let extensions = try Self.fileDownloadExtensions(direction)
        let (target, requestedPath) = try fileCollectionTarget(components)
        let query = "<d:propfind xmlns:d=\"DAV:\"><d:prop><d:resourcetype/><d:getcontentlength/><d:getetag/></d:prop></d:propfind>"
        let (response, _) = try await request("PROPFIND", url: target, body: Data(query.utf8),
            headers: ["Depth": "1", "Content-Type": "application/xml; charset=utf-8"], expected: [207], allowRedirect: false)
        let rows = try DAVXML.rows(response.body, strict: true, fileListing: true)
        let folderWithoutSlash = Data(requestedPath.dropLast())
        var sawFolder = false
        var names = Set<String>()
        var originals: [DAVFileDownloadOriginal] = []
        for row in rows {
            try Task.checkCancellation()
            let path = try Self.rawResolvedRecoveryPath(row.href, relativeTo: target)
            let href = try sameOriginURL(row.href, relativeTo: target)
            guard try Self.recoveryPath(href.absoluteString) == path,
                  let type = row.properties[Self.dav + "|resourcetype"],
                  type.text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { throw DAVError.invalidResponse }
            let collection = type.children.count == 1 && type.children.first?.key == Self.dav + "|collection"
            if path == requestedPath || path == folderWithoutSlash {
                guard collection, !sawFolder else { throw DAVError.invalidResponse }
                sawFolder = true
                continue
            }
            guard path.starts(with: requestedPath), collection || type.children.isEmpty else { throw DAVError.resourceScopeRejected }
            var leaf = path.dropFirst(requestedPath.count)
            if collection && leaf.last == 47 { leaf = leaf.dropLast() }
            guard !leaf.isEmpty, !leaf.contains(47), let name = String(data: Data(leaf), encoding: .utf8),
                  names.insert(name.precomposedStringWithCanonicalMapping.lowercased()).inserted else {
                throw DAVError.resourceScopeRejected
            }
            guard !collection, !name.lowercased().hasPrefix(".magnolie-"),
                  extensions.contains((name as NSString).pathExtension.lowercased()) else { continue }
            guard let length = row.properties[Self.dav + "|getcontentlength"], length.children.isEmpty else { throw DAVError.invalidResponse }
            let digits = length.text.trimmingCharacters(in: .whitespacesAndNewlines)
            guard !digits.isEmpty, digits.utf8.allSatisfy({ (48...57).contains($0) }),
                  let size = Int64(digits) else { throw DAVError.invalidResponse }
            let etag = row.properties[Self.dav + "|getetag"]
            guard etag?.children.isEmpty != false else { throw DAVError.invalidResponse }
            let tag = etag?.text.trimmingCharacters(in: .whitespacesAndNewlines)
            originals.append(DAVFileDownloadOriginal(name: name, href: href, size: size, strongETag: Self.strongFileTag(tag)))
        }
        guard sawFolder else { throw DAVError.invalidResponse }
        return originals
    }

    // A server-side version check only. Local prefix integrity and the actual
    // GET response still need their own proofs before any bytes may be appended.
    func confirmFileDownloadVersion(_ original: DAVFileDownloadOriginal, under components: [String],
                                    direction: DAVFileFolderDirection) async throws {
        guard original.size > 0 else { throw DAVError.invalidResponse }
        guard let tag = Self.strongFileTag(original.strongETag) else { throw DAVError.missingETag }
        let href = try fileDownloadMember(original, under: components, direction: direction)
        let (response, _) = try await request("HEAD", url: href, headers: ["Accept-Encoding": "identity", "If-Match": tag],
                                              limit: 1, expected: [200], allowRedirect: false)
        try Self.checkOriginalFileResponse(response, status: 200, length: original.size, range: nil, tag: tag,
                                           requireLength: true)
    }

    func fileDownloadMember(_ original: DAVFileDownloadOriginal, under components: [String],
                            direction: DAVFileFolderDirection) throws -> URL {
        let extensions = try Self.fileDownloadExtensions(direction)
        let (_, folderPath) = try fileCollectionTarget(components)
        let rawHref = original.href.absoluteString
        let rawPath = try Self.recoveryPath(rawHref)
        let href = try sameOriginURL(rawHref)
        let member = original.name
        guard !member.isEmpty, !member.contains("/"), !member.contains("\\"),
              !member.lowercased().hasPrefix(".magnolie-"),
              extensions.contains((member as NSString).pathExtension.lowercased()),
              rawPath == folderPath + Data(member.utf8), try Self.recoveryPath(href.absoluteString) == rawPath else {
            throw DAVError.resourceScopeRejected
        }
        return href
    }

    private static func checkOriginalFileResponse(_ response: BoundedHTTPResponse, status: Int, length: Int64,
                                                  range: String?, tag: String?, requireLength: Bool) throws {
        guard response.status == status else {
            if response.status == 412 { throw DAVError.conflict(status: 412) }
            throw DAVError.httpStatus(response.status)
        }
        guard response.body.isEmpty, response.headers["content-range"] == range else {
            throw DAVError.invalidResponse
        }
        if let header = response.headers["content-length"] {
            guard !header.isEmpty, header.utf8.allSatisfy({ (48...57).contains($0) }), Int64(header) == length else {
                throw DAVError.invalidResponse
            }
        } else if requireLength {
            throw DAVError.invalidResponse
        }
        if let encoding = response.headers["content-encoding"], encoding.lowercased() != "identity" {
            throw DAVError.unexpectedContentEncoding
        }
        if let tag {
            guard let current = Self.strongFileTag(response.headers["etag"]) else { throw DAVError.missingETag }
            guard Data(current.utf8) == Data(tag.utf8) else { throw DAVError.invalidResponse }
        }
    }

    // The receiver owns private staging. It cannot infer completion from an
    // accepted block, even a block containing the last expected bytes.
    func readFileDownloadOriginal(_ original: DAVFileDownloadOriginal, under components: [String], direction: DAVFileFolderDirection,
        continuation: DAVFileOriginalStage.Continuation? = nil, stream: any DAVFileOriginalTransport, requireCurrent: () async throws -> Void,
        receive: (Data) async throws -> Void) async throws -> DAVFileOriginalRead {
        guard original.size >= 0 else { throw DAVError.invalidResponse }
        let href = try fileDownloadMember(original, under: components, direction: direction)
        let tag = Self.strongFileTag(original.strongETag)
        if original.strongETag != nil && tag == nil { throw DAVError.missingETag }
        if let continuation {
            guard tag != nil else { throw DAVError.missingETag }
            guard continuation.matches(original, direction: direction),
                  continuation.bytes > 0, continuation.bytes < original.size else { throw DAVError.invalidResponse }
        }
        return try await readOriginalFileRepresentation(href, length: original.size, tag: tag, offset: continuation?.bytes ?? 0,
            prefixHash: continuation?.hash ?? SHA256(), stream: stream, requireCurrent: requireCurrent, receive: receive)
    }

    // Both callers supply an exact member resolved inside the stored account.
    // Only the download lane can supply an authenticated prefix.
    private func readOriginalFileRepresentation(_ href: URL, length: Int64, tag: String?, offset: Int64 = 0,
         prefixHash: SHA256 = SHA256(), stream: any DAVFileOriginalTransport, requireCurrent: () async throws -> Void,
         receive: (Data) async throws -> Void) async throws -> DAVFileOriginalRead {
        var headers = authenticatedHeaders(["Accept-Encoding": "identity"])
        headers["If-Match"] = tag
        let contentRange: String?
        if offset > 0 {
            let range = "\(offset)-\(length - 1)"
            contentRange = "bytes \(range)/\(length)"
            headers["Range"] = "bytes=\(range)"
            headers["If-Range"] = tag
        } else {
            contentRange = nil
        }
        var request = URLRequest(url: href)
        request.httpMethod = "GET"
        request.allHTTPHeaderFields = headers

        var admitted = false
        var bytes = offset
        var hash = prefixHash
        try await requireCurrent()
        try await stream.stream(request, response: { response in
            try await requireCurrent()
            guard !admitted else { throw DAVError.invalidResponse }
            try Self.checkOriginalFileResponse(response, status: contentRange == nil ? 200 : 206, length: length - offset,
                                               range: contentRange, tag: tag, requireLength: contentRange != nil)
            admitted = true
        }, receive: { block in
            guard admitted, !block.isEmpty, Int64(block.count) <= length - bytes else { throw DAVError.invalidResponse }
            try await requireCurrent()
            try await receive(block)
            try await requireCurrent()
            hash.update(data: block)
            bytes += Int64(block.count)
        })
        try await requireCurrent()
        guard admitted, bytes == length else { throw DAVError.invalidResponse }
        let digest = hash.finalize().map { String(format: "%02x", $0) }.joined()
        return DAVFileOriginalRead(bytes: bytes, sha256: digest)
    }

    static func strongFileTag(_ tag: String?) -> String? {
        guard let tag else { return nil }
        let bytes = tag.utf8
        guard bytes.count >= 2, bytes.first == 34, bytes.last == 34,
              bytes.dropFirst().dropLast().allSatisfy({ $0 == 33 || (35...126).contains($0) || $0 >= 128 }) else { return nil }
        return tag
    }

    public func home(for kind: DAVKind) async throws -> URL {
        let tag = kind == .calendar ? "c:calendar-home-set" : "a:addressbook-home-set"
        let homeKey = kind == .calendar ? Self.cal + "|calendar-home-set" : Self.card + "|addressbook-home-set"
        var origin = URLComponents(url: server, resolvingAgainstBaseURL: false)!
        origin.path = ""
        let known = origin.url!.appendingPathComponent(".well-known").appendingPathComponent(kind == .calendar ? "caldav" : "carddav")
        let encodedUser = username.addingPercentEncoding(withAllowedCharacters: .alphanumerics)!
        let fallback = try sameOriginURL(server.absoluteString + "/remote.php/dav/principals/users/" + encodedUser + "/")
        let targets = [known, accountType == .nextcloud ? fallback : URL(string: server.absoluteString + "/")!]
        for target in targets {
            do {
                let (rows, finalURL) = try await propfind(target, properties: "<d:current-user-principal/><\(tag)/>")
                guard let row = rows.first else { throw DAVError.partialMultistatus }
                if let href = row.properties[homeKey]?.child(Self.dav, "href")?.text, !href.isEmpty {
                    return try sameOriginURL(href, relativeTo: finalURL)
                }
                if let href = row.properties[Self.dav + "|current-user-principal"]?.child(Self.dav, "href")?.text, !href.isEmpty {
                    let principal = try sameOriginURL(href, relativeTo: finalURL)
                    let (principalRows, principalURL) = try await propfind(principal, properties: "<\(tag)/>")
                    if let home = principalRows.first?.properties[homeKey]?.child(Self.dav, "href")?.text, !home.isEmpty {
                        return try sameOriginURL(home, relativeTo: principalURL)
                    }
                }
            } catch DAVError.httpStatus(let status) where [301, 302, 303, 307, 308, 404, 405].contains(status) {
                continue
            } catch DAVError.originRejected { continue }
        }
        guard accountType == .nextcloud else { throw DAVError.homeMissing }
        let suffix = kind == .calendar ? "/remote.php/dav/calendars/" : "/remote.php/dav/addressbooks/users/"
        return try sameOriginURL(server.absoluteString + suffix + encodedUser + "/")
    }

    public func collections(for kind: DAVKind) async throws -> [DAVCollection] {
        let homeURL = try await home(for: kind)
        let components = kind == .calendar ? "<c:supported-calendar-component-set/>" : ""
        let (rows, finalURL) = try await propfind(homeURL,
            properties: "<d:displayname/><d:resourcetype/><d:sync-token/>" + components, depth: "1")
        let namespace = kind == .calendar ? Self.cal : Self.card
        var result: [DAVCollection] = []
        for row in rows {
            guard row.properties[Self.dav + "|resourcetype"]?.child(namespace, kind.rawValue) != nil else { continue }
            let href = try sameOriginURL(row.href, relativeTo: finalURL)
            let name = row.properties[Self.dav + "|displayname"]?.text.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            let supported = row.properties[Self.cal + "|supported-calendar-component-set"]
            let vtodo = supported == nil || supported!.children.contains { $0.attributes["name"]?.uppercased() == "VTODO" }
            result.append(DAVCollection(uid: Self.sourceID(kind: kind, href: href, accountType: accountType),
                name: name.isEmpty ? href.lastPathComponent : name, href: href, kind: kind,
                supportsVtodo: kind == .calendar && vtodo, syncToken: row.properties[Self.dav + "|sync-token"]?.text))
        }
        return result.sorted { ($0.name.lowercased(), $0.uid) < ($1.name.lowercased(), $1.uid) }
    }

    public func report(collection: URL, kind: DAVKind) async throws -> [DAVResource] {
        try await report(collection: collection, kind: kind, validateDestination: nil, validateResource: nil)
    }
    internal func reportScoped(in source: DAVCollection) async throws -> [DAVResource] {
        let sourcePath = try Self.recoveryPath(source.href.absoluteString)
        var rawResourcePaths = Set<Data>()
        let resources = try await report(collection: source.href, kind: source.kind, validateDestination: { reference, base in
            guard try Self.rawResolvedRecoveryPath(reference, relativeTo: base) == sourcePath,
                  try Self.recoveryPath(self.sameOriginURL(reference, relativeTo: base).absoluteString) == sourcePath else { throw DAVError.resourceScopeRejected }
        }, validateResource: { reference, base in
            let path = try Self.rawResolvedRecoveryPath(reference, relativeTo: base)
            guard path.count > sourcePath.count, path.starts(with: sourcePath), rawResourcePaths.insert(path).inserted else { throw DAVError.resourceScopeRejected }
            return path
        })
        var seen = Set<Data>()
        for resource in resources {
            let path = try Self.recoveryPath(resource.href.absoluteString)
            guard path.count > sourcePath.count, path.starts(with: sourcePath), seen.insert(path).inserted else { throw DAVError.resourceScopeRejected }
        }
        return resources
    }
    private func report(collection: URL, kind: DAVKind, validateDestination: ((String, URL?) throws -> Void)?,
                        validateResource: ((String, URL) throws -> Data)?) async throws -> [DAVResource] {
        let collection = try sameOriginURL(collection.absoluteString)
        let calendar = kind == .calendar
        let namespace = calendar ? Self.cal : Self.card
        let query = calendar ? "calendar-query" : "addressbook-query"
        let dataTag = calendar ? "calendar-data" : "address-data"
        let filter = calendar ? "<x:filter><x:comp-filter name=\"VCALENDAR\"/></x:filter>" : "<x:filter/>"
        let body = "<x:\(query) xmlns:d=\"DAV:\" xmlns:x=\"\(namespace)\"><d:prop><d:getetag/><x:\(dataTag)/></d:prop>\(filter)</x:\(query)>"
        let (response, finalURL) = try await request("REPORT", url: collection, body: Data(body.utf8),
            headers: ["Depth": "1", "Content-Type": "application/xml; charset=utf-8"], limit: Self.itemLimit, expected: [207], validateDestination: validateDestination)
        let rows = try DAVXML.rows(response.body, strict: true)
        var result: [DAVResource] = []
        var seen = Set<URL>()
        let prefix = (finalURL.path as NSString).standardizingPath.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        let collectionPrefix = prefix.isEmpty ? "/" : "/" + prefix + "/"
        for row in rows {
            guard let raw = row.properties[namespace + "|" + dataTag]?.text,
                  !raw.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty else { throw DAVError.incompleteReport }
            let rawPath = try validateResource?(row.href, finalURL)
            let href = try sameOriginURL(row.href, relativeTo: finalURL)
            if let rawPath, try Self.recoveryPath(href.absoluteString) != rawPath { throw DAVError.resourceScopeRejected }
            if rawPath == nil {
                let path = (href.path as NSString).standardizingPath
                guard path.hasPrefix(collectionPrefix), seen.insert(href).inserted else { throw DAVError.reportOutsideCollection }
            }
            result.append(DAVResource(href: href, etag: row.properties[Self.dav + "|getetag"]?.text ?? "", data: raw))
        }
        return result
    }

    /// Bounded exact-byte GET for future recovery verification. Does not resolve a journal or
    /// authorize a write. Redirects must retain both collection scope and byte-exact path identity.
    public func getResource(href: URL, in collection: DAVCollection, maximumBytes: Int = DAVClient.itemLimit) async throws -> DAVResourceRead {
        guard maximumBytes > 0, maximumBytes <= Self.itemLimit else { throw DAVError.invalidConfiguration }
        let sourcePath = try Self.recoveryPath(collection.href.absoluteString)
        guard collection.uid.utf8.count <= 1024,
              Data(collection.uid.utf8) == Data(Self.sourceID(kind: collection.kind, href: collection.href, accountType: accountType).utf8) else { throw DAVError.resourceScopeRejected }
        guard sourcePath.last == 47 else { throw DAVError.resourceScopeRejected }
        _ = try sameOriginURL(collection.href.absoluteString)
        let requestedPath = try Self.recoveryPath(href.absoluteString)
        func validate(_ reference: String, relativeTo base: URL?) throws {
            // Inspect raw redirect syntax before URL resolution/standardization can remove dots.
            let absoluteRawPath = try Self.rawResolvedRecoveryPath(reference, relativeTo: base)
            // Compare raw resolved bytes BEFORE Foundation may standardize Unicode or escapes.
            guard absoluteRawPath == requestedPath else { throw DAVError.resourceScopeRejected }
            let resolved = try sameOriginURL(reference, relativeTo: base)
            let path = try Self.recoveryPath(resolved.absoluteString)
            guard path.count > sourcePath.count, path.starts(with: sourcePath), path == requestedPath else { throw DAVError.resourceScopeRejected }
        }
        try validate(href.absoluteString, relativeTo: nil)
        let (response, final) = try await request("GET", url: href,
            headers: ["Accept-Encoding": "identity", "Cache-Control": "no-cache, no-store", "Pragma": "no-cache"],
            limit: maximumBytes, expected: [200, 404], validateDestination: { reference, base in try validate(reference, relativeTo: base) })
        if let encoding = response.headers["content-encoding"], encoding.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() != "identity" {
            throw DAVError.unexpectedContentEncoding
        }
        let binding = DAVResourceRead.Binding(sourceUID: collection.uid, requestedHref: href, finalHref: final, resourcePathBytes: requestedPath)
        if response.status == 404 { return .absent(binding) }
        guard let etag = response.headers["etag"], etag.utf8.count <= 8192, Self.validETag(etag) else { throw DAVError.missingETag }
        let tag = etag.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !tag.hasPrefix("W/") else { throw DAVError.weakETag }
        let bytes = Array(tag.utf8)
        guard bytes.count >= 2, bytes.first == 34, bytes.last == 34,
              bytes.dropFirst().dropLast().allSatisfy({ $0 == 33 || (35...126).contains($0) || $0 >= 128 }) else { throw DAVError.missingETag }
        return .present(DAVResourceRead.Present(binding: binding, etag: etag, bytes: response.body))
    }
    internal static func rawResolvedRecoveryPath(_ reference: String, relativeTo base: URL?) throws -> Data {
        let rawPath = try recoveryPath(reference)
        if rawPath.first == 47 { return rawPath }
        guard let base else { return rawPath }
        let basePath = try recoveryPath(base.absoluteString)
        if rawPath.isEmpty { return basePath }
        guard let slash = basePath.lastIndex(of: 47) else { throw DAVError.resourceScopeRejected }
        return Data(basePath.prefix(through: slash)) + rawPath
    }
    /// Percent-decode into bytes, never Swift String equality (NFC and NFD filenames differ).
    /// Encoded separators, backslashes, dot segments, controls and URI credentials/query are unsafe.
    internal static func recoveryPath(_ reference: String) throws -> Data {
        guard reference.utf8.count <= 16_384,
              !reference.contains("\\"), !reference.unicodeScalars.contains(where: { $0.value < 32 || $0.value == 127 }),
              let parts = URLComponents(string: reference), parts.user == nil, parts.password == nil,
              parts.query == nil, parts.fragment == nil else { throw DAVError.resourceScopeRejected }
        func hex(_ value: UInt8) -> UInt8? {
            if (48...57).contains(value) { return value - 48 }
            if (65...70).contains(value) { return value - 65 + 10 }
            if (97...102).contains(value) { return value - 97 + 10 }
            return nil
        }
        var path = Data()
        for (offset, segment) in parts.percentEncodedPath.split(separator: "/", omittingEmptySubsequences: false).enumerated() {
            if offset > 0 { path.append(47) }
            let encoded = Array(segment.utf8)
            var decoded = Data(), index = 0
            while index < encoded.count {
                let value: UInt8
                if encoded[index] == 37 {
                    guard index + 2 < encoded.count, let high = hex(encoded[index + 1]), let low = hex(encoded[index + 2]) else { throw DAVError.resourceScopeRejected }
                    value = high * 16 + low; index += 3
                } else { value = encoded[index]; index += 1 }
                guard value >= 32, value != 127, value != 47, value != 92 else { throw DAVError.resourceScopeRejected }
                decoded.append(value)
            }
            guard decoded != Data([46]), decoded != Data([46, 46]) else { throw DAVError.resourceScopeRejected }
            path.append(decoded)
        }
        return path
    }

    /// A 412 remains an explicit conflict: callers may compare/refetch without overwriting local data.
    public func put(href: URL, data: String, etag: String? = nil, create: Bool = false) async throws -> String {
        guard create || Self.validMutationETag(etag) else { throw DAVError.missingETag }
        let bytes = Data(data.utf8)
        guard bytes.count <= Self.itemLimit else { throw DAVError.responseTooLarge }
        let calendar = data.trimmingCharacters(in: .whitespacesAndNewlines).uppercased().hasPrefix("BEGIN:VCALENDAR")
        if calendar { try Self.rejectLocalAttachments(data) }
        let headers = ["Content-Type": calendar ? "text/calendar; charset=utf-8" : "text/vcard; charset=utf-8",
                       (create ? "If-None-Match" : "If-Match"): create ? "*" : etag!]
        let (response, _) = try await request("PUT", url: href, body: bytes, headers: headers, expected: [200, 201, 204])
        return response.headers["etag"] ?? ""
    }

    @discardableResult public func delete(href: URL, etag: String) async throws -> Bool {
        guard Self.validMutationETag(etag) else { throw DAVError.missingETag }
        let (response, _) = try await request("DELETE", url: href, headers: ["If-Match": etag], expected: [200, 204, 404])
        return response.status != 404
    }

    // Only the comma/list ambiguity is tightened here; other legacy values
    // retain their existing contract, and the original header is never rewritten.
    static func singleObservedETagValue(_ value: String) -> Bool {
        guard value.utf8.contains(44) else { return true }
        let tag = value.trimmingCharacters(in: .whitespacesAndNewlines)
        let bytes = tag.utf8.dropFirst(tag.hasPrefix("W/") ? 2 : 0)
        return bytes.first == 34 && bytes.last == 34 && !bytes.dropFirst().dropLast().contains(34)
    }

    private static func validMutationETag(_ etag: String?) -> Bool {
        guard let etag else { return false }
        return validETag(etag) && singleObservedETagValue(etag)
    }

    private static func validETag(_ etag: String?) -> Bool {
        guard let etag else { return false }
        let trimmed = etag.trimmingCharacters(in: .whitespacesAndNewlines)
        return !trimmed.isEmpty && trimmed != "*" &&
            !etag.unicodeScalars.contains(where: { $0.value < 32 || $0.value == 127 })
    }

    private static func rejectLocalAttachments(_ text: String) throws {
        var unfolded: [String] = []
        for line in text.replacingOccurrences(of: "\r\n", with: "\n").replacingOccurrences(of: "\r", with: "\n").components(separatedBy: "\n") {
            if (line.hasPrefix(" ") || line.hasPrefix("\t")), !unfolded.isEmpty { unfolded[unfolded.count - 1] += line.dropFirst() }
            else { unfolded.append(line) }
        }
        for line in unfolded where line.uppercased().hasPrefix("ATTACH:") || line.uppercased().hasPrefix("ATTACH;") {
            var quoted = false
            for index in line.indices {
                if line[index] == "\"" { quoted.toggle() }
                if line[index] == ":", !quoted {
                    let value = String(line[line.index(after: index)...]).trimmingCharacters(in: .whitespacesAndNewlines)
                    if value.lowercased().hasPrefix("file:") || value.hasPrefix("/") || value.hasPrefix("\\\\") ||
                        value.hasPrefix("~/") || value.hasPrefix("~\\") || value.range(of: "^[A-Za-z]:[\\\\/]", options: .regularExpression) != nil {
                        throw DAVError.localAttachment
                    }
                    break
                }
            }
        }
    }
}

private final class DAVXMLNode {
    let key: String
    let attributes: [String: String]
    var text = ""
    var children: [DAVXMLNode] = []
    init(key: String, attributes: [String: String]) { self.key = key; self.attributes = attributes }
    func child(_ namespace: String, _ name: String) -> DAVXMLNode? { children.first { $0.key == namespace + "|" + name } }
}
internal struct DAVPublishedFileDeletionIntent {
    fileprivate let account: OpaqueUTF8Identity
    fileprivate let final: URL
    fileprivate let proof: DAVAcknowledgedFileUpload

    fileprivate init(account: OpaqueUTF8Identity, final: URL, proof: DAVAcknowledgedFileUpload) {
        self.account = account
        self.final = final
        self.proof = proof
    }
}

internal struct DAVNextcloudChunkReceipt: Equatable, Sendable {
    let bytes: Int64
    let strongETag: String

    static func == (left: Self, right: Self) -> Bool {
        left.bytes == right.bytes && OpaqueUTF8Identity(left.strongETag) == OpaqueUTF8Identity(right.strongETag)
    }
}

internal struct DAVNextcloudFileUploadIntent: Equatable, Sendable {
    static let chunkBytes: Int64 = 8 * 1024 * 1024
    // Reserve room in a strict listing for the collection and assembly rows.
    static let maximumBytes = Int64(DAVClient.listLimit - 3) * chunkBytes

    struct Chunk: Equatable, Sendable {
        let url: URL
        let offset: Int64
        let bytes: Int64
    }

    let id: UUID
    let bytes: Int64
    let final: URL
    let stage: URL
    let collection: URL
    let assemblySource: URL

    fileprivate init(id: UUID, bytes: Int64, final: URL, stage: URL, collection: URL, assemblySource: URL) {
        self.id = id
        self.bytes = bytes
        self.final = final
        self.stage = stage
        self.collection = collection
        self.assemblySource = assemblySource
    }

    var chunkCount: Int { Int((bytes - 1) / Self.chunkBytes + 1) }

    func chunk(_ number: Int) throws -> Chunk {
        guard (1...chunkCount).contains(number) else { throw DAVError.resourceScopeRejected }
        let offset = Int64(number - 1) * Self.chunkBytes
        let name = String(format: "%05d", number)
        return Chunk(url: collection.appendingPathComponent(name, isDirectory: false), offset: offset,
                     bytes: min(Self.chunkBytes, bytes - offset))
    }
}

internal struct DAVFileDownloadOriginal: Equatable, Sendable {
    let name: String
    let href: URL
    let size: Int64
    let strongETag: String?
}

private struct DAVRow { let href: String; let properties: [String: DAVXMLNode] }

private final class DAVXML: NSObject, XMLParserDelegate {
    private var stack: [DAVXMLNode] = []
    private var root: DAVXMLNode?
    private var failed = false
    private var nodes = 0
    private var textBytes = 0
    static func rows(_ data: Data, strict: Bool, exactFileRoot: Bool = false, fileListing: Bool = false) throws -> [DAVRow] {
        guard data.count <= DAVClient.itemLimit else { throw DAVError.responseTooLarge }
        // Only UTF-8 DAV XML is accepted. This also prevents alternate-encoding DTD bypasses.
        guard let text = String(data: data, encoding: .utf8), !text.contains("\0"),
              text.range(of: "<!DOCTYPE", options: .caseInsensitive) == nil,
              text.range(of: "<!ENTITY", options: .caseInsensitive) == nil else { throw DAVError.malformedXML }
        let delegate = DAVXML()
        let parser = XMLParser(data: data)
        parser.shouldProcessNamespaces = true
        parser.shouldResolveExternalEntities = false
        parser.delegate = delegate
        guard parser.parse(), !delegate.failed, let root = delegate.root else { throw DAVError.malformedXML }
        guard root.key == "DAV:|multistatus" else { throw DAVError.partialMultistatus }
        let responses = root.children.filter { $0.key == "DAV:|response" }
        guard responses.count <= DAVClient.listLimit else { throw DAVError.responseTooLarge }
        if exactFileRoot && responses.count != 1 { throw DAVError.invalidResponse }
        let exactFileFields = exactFileRoot || fileListing
        let optionalListingFields: Set<String> = ["DAV:|getetag", "DAV:|getcontentlength"]
        var rows: [DAVRow] = []
        for response in responses {
            let hrefs = response.children.filter { $0.key == "DAV:|href" }
            if exactFileFields && (hrefs.count != 1 || hrefs.first?.children.isEmpty != true) {
                throw DAVError.invalidResponse
            }
            let href = response.child("DAV:", "href")?.text ?? ""
            let status = response.child("DAV:", "status")?.text
            let propstats = response.children.filter { $0.key == "DAV:|propstat" }
            if fileListing && response.children.filter({ $0.key == "DAV:|status" }).count > 1 { throw DAVError.invalidResponse }
            if strict && (href.isEmpty || (status == nil && propstats.isEmpty) || (status != nil && !success(status!))) {
                throw DAVError.partialMultistatus
            }
            var properties: [String: DAVXMLNode] = [:]
            var seenFileFields = Set<String>()
            for propstat in propstats {
                if fileListing && (propstat.children.filter({ $0.key == "DAV:|status" }).count != 1 ||
                    propstat.children.filter({ $0.key == "DAV:|prop" }).count != 1) { throw DAVError.invalidResponse }
                let propertyStatus = propstat.child("DAV:", "status")?.text ?? ""
                let accepted = success(propertyStatus)
                guard accepted || (fileListing && code(propertyStatus) == "404") else {
                    if strict { throw DAVError.partialMultistatus }; continue
                }
                guard let prop = propstat.child("DAV:", "prop") else {
                    if strict { throw DAVError.partialMultistatus }; continue
                }
                for child in prop.children {
                    if exactFileFields && !seenFileFields.insert(child.key).inserted { throw DAVError.invalidResponse }
                    if accepted {
                        properties[child.key] = child
                    } else if !optionalListingFields.contains(child.key) {
                        throw DAVError.partialMultistatus
                    }
                }
            }
            rows.append(DAVRow(href: href, properties: properties))
        }
        return rows
    }
    private static func success(_ status: String) -> Bool {
        code(status) == "200"
    }
    private static func code(_ status: String) -> Substring? {
        let parts = status.split(whereSeparator: { $0.isWhitespace })
        guard parts.count >= 2, parts[0].hasPrefix("HTTP/") else { return nil }
        return parts[1]
    }
    func parser(_ parser: XMLParser, didStartElement elementName: String, namespaceURI: String?, qualifiedName qName: String?, attributes attributeDict: [String: String]) {
        nodes += 1
        guard stack.count < 64, nodes <= 100_000 else { failed = true; parser.abortParsing(); return }
        let node = DAVXMLNode(key: (namespaceURI ?? "") + "|" + elementName, attributes: attributeDict)
        if let parent = stack.last { parent.children.append(node) }
        else if root == nil { root = node } else { failed = true; parser.abortParsing(); return }
        stack.append(node)
    }
    func parser(_ parser: XMLParser, foundCharacters string: String) { append(string, parser: parser) }
    func parser(_ parser: XMLParser, foundCDATA CDATABlock: Data) {
        guard let text = String(data: CDATABlock, encoding: .utf8) else { failed = true; parser.abortParsing(); return }
        append(text, parser: parser)
    }
    private func append(_ text: String, parser: XMLParser) {
        textBytes += text.utf8.count
        guard textBytes <= DAVClient.itemLimit else { failed = true; parser.abortParsing(); return }
        stack.last?.text += text
    }
    func parser(_ parser: XMLParser, didEndElement elementName: String, namespaceURI: String?, qualifiedName qName: String?) { if !stack.isEmpty { stack.removeLast() } }
    func parser(_ parser: XMLParser, foundInternalEntityDeclarationWithName name: String, value: String?) { failed = true; parser.abortParsing() }
    func parser(_ parser: XMLParser, foundExternalEntityDeclarationWithName name: String, publicID: String?, systemID: String?) { failed = true; parser.abortParsing() }
    func parser(_ parser: XMLParser, resolveExternalEntityName name: String, systemID: String?) -> Data? { failed = true; parser.abortParsing(); return nil }
}
