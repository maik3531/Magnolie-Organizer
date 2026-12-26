import CryptoKit
import Foundation
import XCTest
@testable import BetaCore

struct ScriptedDAVOriginalStream: DAVFileOriginalTransport {
    let response: BoundedHTTPResponse
    let blocks: [Data]
    var terminalError: DAVError? = nil
    var inspect: (URLRequest) -> Void = { _ in }

    func stream(_ request: URLRequest, response: (BoundedHTTPResponse) async throws -> Void,
                receive: (Data) async throws -> Void) async throws {
        inspect(request)
        try await response(self.response)
        for block in blocks { try await receive(block) }
        if let terminalError { throw terminalError }
    }
}

private final class FileBodyURLProtocol: URLProtocol {
    static let unit = Data(repeating: 0x6d, count: 576 * 1024)
    private let state = NSLock()
    private var stopped = false

    override class func canInit(with request: URLRequest) -> Bool { request.url?.host == "dav-file-body-fixture.invalid" }
    override class func canonicalRequest(for request: URLRequest) -> URLRequest { request }

    override func startLoading() {
        guard let url = request.url, let response = HTTPURLResponse(url: url, statusCode: 200, httpVersion: "HTTP/1.1",
            headerFields: ["Content-Length": String(Self.unit.count * 3), "ETag": "\"body-1\""]) else {
            client?.urlProtocol(self, didFailWithError: DAVError.invalidResponse)
            return
        }
        client?.urlProtocol(self, didReceive: response, cacheStoragePolicy: .notAllowed)
        client?.urlProtocol(self, didLoad: Self.unit)
        let queue = DispatchQueue(label: "dav-file-body-fixture")
        for index in 1...2 {
            queue.asyncAfter(deadline: .now() + Double(index) * 0.65) { [weak self] in
                guard let self, self.isRunning() else { return }
                self.client?.urlProtocol(self, didLoad: Self.unit)
                if index == 2 { self.client?.urlProtocolDidFinishLoading(self) }
            }
        }
    }

    private func isRunning() -> Bool {
        state.lock(); defer { state.unlock() }
        return !stopped
    }

    override func stopLoading() {
        state.lock(); stopped = true; state.unlock()
    }
}

final class DAVFileOriginalStreamTests: XCTestCase {
    private let server = "https://dav-file-body-fixture.invalid/files"

    private func read(_ original: DAVFileDownloadOriginal, transport: any DAVFileOriginalTransport,
                      receive: (Data) async throws -> Void) async throws -> DAVFileOriginalRead {
        let client = try DAVClient(server: server, username: "person", password: "fixture", accountType: .genericDAV)
        return try await client.readFileDownloadOriginal(original, under: ["Pictures"], direction: .photoDownload,
            stream: transport, requireCurrent: { try Task.checkCancellation() }, receive: receive)
    }

    private func original(size: Int, tag: String? = "\"body-1\"") -> DAVFileDownloadOriginal {
        DAVFileDownloadOriginal(name: "original.jpg", href: URL(string: server + "/Pictures/original.jpg")!,
                                size: Int64(size), strongETag: tag)
    }

    func testNativeOriginalStreamKeepsProgressBeyondRequestInactivityAndChecksFullDigest() async throws {
        var delivered = Data(), blocks: [Int] = []
        let clock = ContinuousClock()
        let start = clock.now
        let result = try await read(original(size: FileBodyURLProtocol.unit.count * 3),
            transport: URLSessionDAVFileOriginalTransport(inactivity: 1.0, protocolClasses: [FileBodyURLProtocol.self])) { block in
            blocks.append(block.count)
            delivered.append(block)
        }
        let expected = FileBodyURLProtocol.unit + FileBodyURLProtocol.unit + FileBodyURLProtocol.unit
        let digest = SHA256.hash(data: expected).map { String(format: "%02x", $0) }.joined()
        XCTAssertGreaterThan(start.duration(to: clock.now), .seconds(1))
        XCTAssertEqual(delivered, expected)
        XCTAssertEqual(blocks, [1024 * 1024, expected.count - 1024 * 1024])
        XCTAssertEqual(result, DAVFileOriginalRead(bytes: Int64(expected.count), sha256: digest))
    }

    func testOriginalStreamRejectsHeadersBeforeDeliveringAnyBytes() async throws {
        let failures: [(BoundedHTTPResponse, DAVError)] = [
            (.init(status: 307), .httpStatus(307)),
            (.init(status: 412), .conflict(status: 412)),
            (.init(status: 206), .httpStatus(206)),
            (.init(status: 200, headers: ["ETag": "\"changed\""]), .invalidResponse),
            (.init(status: 200, headers: ["ETag": "W/\"body-1\""]), .missingETag),
            (.init(status: 200, headers: ["ETag": "\"body-1\"", "Content-Encoding": "gzip"]), .unexpectedContentEncoding),
            (.init(status: 200, headers: ["ETag": "\"body-1\"", "Content-Range": "bytes 0-2/3"]), .invalidResponse),
            (.init(status: 200, headers: ["ETag": "\"body-1\"", "Content-Length": "2"]), .invalidResponse)
        ]
        for (response, expected) in failures {
            let transport = ScriptedDAVOriginalStream(response: response, blocks: [Data("abc".utf8)])
            do {
                _ = try await read(original(size: 3), transport: transport) { _ in
                    XCTFail("Unadmitted body reached the receiver")
                }
                XCTFail("Unadmitted headers produced a receipt")
            } catch {
                XCTAssertEqual(error as? DAVError, expected)
            }
        }
    }

    func testOriginalStreamNeedsExactBytesAndCleanEOFForReceipt() async throws {
        let response = BoundedHTTPResponse(status: 200)
        let attempts: [(String, DAVError?)] = [("ab", nil), ("abcd", nil), ("abc", .timeout)]
        for (block, endError) in attempts {
            let transport = ScriptedDAVOriginalStream(response: response, blocks: [Data(block.utf8)], terminalError: endError) { request in
                XCTAssertEqual(request.httpMethod, "GET")
                XCTAssertEqual(request.value(forHTTPHeaderField: "Accept-Encoding"), "identity")
                XCTAssertNil(request.value(forHTTPHeaderField: "Range"))
                XCTAssertNil(request.value(forHTTPHeaderField: "If-Match"))
            }
            var received = Data()
            do {
                _ = try await read(original(size: 3, tag: nil), transport: transport) { received.append($0) }
                XCTFail("Stream without exact EOF produced a receipt")
            } catch {
                XCTAssertEqual(error as? DAVError, endError ?? .invalidResponse)
            }
            XCTAssertEqual(received, block.count <= 3 ? Data(block.utf8) : Data())
        }
    }
}
