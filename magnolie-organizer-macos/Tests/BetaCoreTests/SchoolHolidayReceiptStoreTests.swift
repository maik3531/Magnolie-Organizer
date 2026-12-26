import Foundation
import XCTest
@testable import BetaCore

final class SchoolHolidayReceiptStoreTests: XCTestCase {
    private let key = "school-holiday-once:" + String(repeating: "a", count: 64)
    private func directory() throws -> URL {
        let value = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: value, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        addTeardownBlock { try? FileManager.default.removeItem(at: value) }
        return value
    }
    func testRestartAndRepeatedRequestsKeepOneReceipt() throws {
        let path = try directory(), first = SchoolHolidayReceiptStore(directory: path)
        XCTAssertNotNil(try first.reserve(key: key, book: "saved-book"))
        XCTAssertNil(try first.reserve(key: key, book: "saved-book"))
        XCTAssertNil(try SchoolHolidayReceiptStore(directory: path).reserve(key: key, book: "saved-book"))
        let text = try String(contentsOf: path.appendingPathComponent("school-holiday-once.json"))
        XCTAssertFalse(text.contains(key)); XCTAssertFalse(text.contains("saved-book"))
    }
    func testSeparateBookAndPeriodHaveIndependentReceipts() throws {
        let store = SchoolHolidayReceiptStore(directory: try directory())
        let first = try XCTUnwrap(store.reserve(key: key, book: "book-a"))
        XCTAssertNotEqual(first, try store.reserve(key: key, book: "book-b"))
        XCTAssertNotEqual(first, try store.reserve(key: "school-holiday-once:" + String(repeating: "b", count: 64), book: "book-a"))
        XCTAssertNil(try store.reserve(key: key, book: "book-a"))
    }
    func testDamagedReceiptFileIsRetainedAndNeverReset() throws {
        let path = try directory(), file = path.appendingPathComponent("school-holiday-once.json")
        for text in ["{", "{}", "[]", "{\"version\":true,\"reported\":[]}",
                     "{\"version\":1,\"reported\":[\"invalid\"]}", "{\"version\":1,\"reported\":{}}"] {
            let original = Data(text.utf8); try AtomicStore.write(original, to: file)
            XCTAssertThrowsError(try SchoolHolidayReceiptStore(directory: path).reserve(key: key, book: "book"))
            XCTAssertEqual(try AtomicStore.read(file), original)
        }
    }
    func testUncertainCommitRemainsConsumedAfterRestart() throws {
        let path = try directory()
        let store = SchoolHolidayReceiptStore(directory: path, write: { data, file in
            try AtomicStore.write(data, to: file)
            throw BetaError("injected lost acknowledgement")
        })
        XCTAssertThrowsError(try store.reserve(key: key, book: "book"))
        XCTAssertThrowsError(try store.reserve(key: key, book: "book"))
        XCTAssertNil(try SchoolHolidayReceiptStore(directory: path).reserve(key: key, book: "book"))
    }
    func testFailureBeforeCommitDoesNotCreateReceiptAndBlocksInSessionRetry() throws {
        let path = try directory()
        let store = SchoolHolidayReceiptStore(directory: path, write: { _, _ in throw BetaError("injected write failure") })
        XCTAssertThrowsError(try store.reserve(key: key, book: "book"))
        XCTAssertThrowsError(try store.reserve(key: key, book: "book"))
        XCTAssertNil(try AtomicStore.read(path.appendingPathComponent("school-holiday-once.json")))
    }
    func testNotificationBridgeRequiresMatchingOneTimeFields() throws {
        let base: [String: Any] = ["cmd": "erinnerung_zeigen", "kopf": "School", "rumpf": "Period", "art": "both", "stil": "system"]
        func request(_ extra: [String: Any]) throws -> Request {
            let value = base.merging(extra) { _, rhs in rhs }
            return try Request(String(data: JSONSerialization.data(withJSONObject: value), encoding: .utf8)!)
        }
        XCTAssertNoThrow(try request([:]))
        XCTAssertNoThrow(try request(["einmalSchluessel": key, "einmalBuch": "book"]))
        XCTAssertThrowsError(try request(["einmalSchluessel": key]))
        XCTAssertThrowsError(try request(["einmalBuch": "book"]))
        XCTAssertThrowsError(try request(["einmalSchluessel": "arbitrary", "einmalBuch": "book"]))
    }
    func testMalformedAndOversizedKeysAreRefused() throws {
        let store = SchoolHolidayReceiptStore(directory: try directory())
        for invalid in ["", key + "a", key.uppercased(), "school-holiday-once:" + String(repeating: "g", count: 64)] {
            XCTAssertThrowsError(try store.reserve(key: invalid, book: "book"))
        }
        XCTAssertThrowsError(try store.reserve(key: key, book: String(repeating: "a", count: 2049)))
    }
}
