import Foundation

internal protocol DAVFileOriginalTransport {
    func stream(_ request: URLRequest, response: (BoundedHTTPResponse) async throws -> Void,
                receive: (Data) async throws -> Void) async throws
}

internal struct URLSessionDAVFileOriginalTransport: DAVFileOriginalTransport {
    private let inactivity: TimeInterval
    private let protocolClasses: [AnyClass]?

    init(inactivity: TimeInterval = 60, protocolClasses: [AnyClass]? = nil) {
        self.inactivity = inactivity
        self.protocolClasses = protocolClasses
    }

    func stream(_ request: URLRequest, response: (BoundedHTTPResponse) async throws -> Void,
                receive: (Data) async throws -> Void) async throws {
        guard inactivity.isFinite, inactivity > 0, inactivity <= 60 else { throw DAVError.invalidConfiguration }
        let configuration = URLSessionConfiguration.ephemeral
        configuration.timeoutIntervalForRequest = inactivity
        configuration.timeoutIntervalForResource = 0
        configuration.urlCache = nil
        configuration.httpCookieStorage = nil
        configuration.urlCredentialStorage = nil
        configuration.requestCachePolicy = .reloadIgnoringLocalCacheData
        if let protocolClasses { configuration.protocolClasses = protocolClasses }
        let session = URLSession(configuration: configuration, delegate: NoRedirect(), delegateQueue: nil)
        // Invalidate on every exit, including a rejected header or a revoked writer.
        defer { session.invalidateAndCancel() }
        var request = request
        request.timeoutInterval = inactivity
        do {
            let (bytes, urlResponse) = try await session.bytes(for: request)
            guard let http = urlResponse as? HTTPURLResponse else { throw DAVError.invalidResponse }
            let headers = http.allHeaderFields.reduce(into: [String: String]()) { fields, header in
                fields[String(describing: header.key)] = String(describing: header.value)
            }
            try await response(BoundedHTTPResponse(status: http.statusCode, headers: headers))
            let blockSize = 1024 * 1024
            var block = Data()
            block.reserveCapacity(blockSize)
            for try await byte in bytes {
                block.append(byte)
                if block.count == blockSize {
                    try await receive(block)
                    block.removeAll(keepingCapacity: true)
                }
            }
            if !block.isEmpty { try await receive(block) }
            try Task.checkCancellation()
        } catch let error as URLError where error.code == .timedOut {
            throw DAVError.timeout
        }
    }

    private final class NoRedirect: NSObject, URLSessionTaskDelegate {
        func urlSession(_ session: URLSession, task: URLSessionTask,
                        willPerformHTTPRedirection response: HTTPURLResponse, newRequest request: URLRequest,
                        completionHandler: @escaping (URLRequest?) -> Void) {
            completionHandler(nil)
        }
    }
}

internal struct DAVFileOriginalRead: Equatable, Sendable {
    let bytes: Int64
    let sha256: String
}
