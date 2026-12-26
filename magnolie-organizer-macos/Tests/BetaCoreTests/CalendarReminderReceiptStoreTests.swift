import Foundation
import XCTest
@testable import BetaCore

final class CalendarReminderReceiptStoreTests: XCTestCase {
    private let due: Int64 = 1_904_639_417_000

    private func directory() throws -> URL {
        let value = FileManager.default.temporaryDirectory.resolvingSymlinksInPath().appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: value, withIntermediateDirectories: false,
                                                 attributes: [.posixPermissions: 0o700])
        addTeardownBlock { try? FileManager.default.removeItem(at: value) }
        return value
    }

    private func book(ids: [String] = ["first", "second"], epoch: String = "fixture-book",
                      secondTitle: String? = nil, privateRows: Bool = false) throws -> String {
        let rows: [[String: Any]] = ids.enumerated().map { index, id in
            ["id": id, "uid": "stored-instance", "icsQuelleId": "fixture-source",
             "icsSerienUid": "wire-series", "titel": index == 1 ? secondTitle ?? "Test appointment" : "Test appointment",
             "vertraulich": privateRows, "datum": "2030-05-10",
             "icsRoundtrip": ["RECURRENCE-ID:20300507T100000Z", "DTSTART:20300510T120000Z"]]
        }
        return try Document.encode(["termine": rows, "aufgaben": [], "kontakte": [], "notizen": [],
             "syncEpoch": epoch, "einstellungen": ["erinnerung": ["an": true]]])
    }

    private func request(_ book: String, id: String = "first", at: Int64? = nil,
                         mode: String = "absolute") throws -> CalendarReminderReceiptRequest {
        try CalendarReminderReceiptRequest(["revision": CalendarReminderReceiptRequest.revision(of: book),
            "id": id, "at": at ?? due, "mode": mode])
    }

    func testExactCopiesAndSurvivorConsumeTheSameAlarmAcrossStores() throws {
        let folder = try directory(), source = try book()
        let first = try request(source).reservation(in: source)
        XCTAssertEqual(first.keys.count, 2)
        XCTAssertEqual(first.keys, try request(source, id: "second").reservation(in: source).keys)
        XCTAssertNotNil(try CalendarReminderReceiptStore(directory: folder).reserve(first, now: due))
        let survivor = try book(ids: ["second"])
        let left = try request(survivor, id: "second").reservation(in: survivor)
        XCTAssertEqual(left.keys.count, 1)
        XCTAssertNil(try CalendarReminderReceiptStore(directory: folder).reserve(left, now: due + 1000))
        let stored = try String(contentsOf: folder.appendingPathComponent("detached-calendar-reminders.json"))
        for value in ["Test appointment", "wire-series", "fixture-source", "fixture-book", "RECURRENCE-ID"] {
            XCTAssertFalse(stored.contains(value))
        }
        XCTAssertNil(try AtomicStore.read(folder.appendingPathComponent("school-holiday-once.json")))
    }

    func testChangedBookAndModesRemainIndependentAndStaleProofFails() throws {
        let source = try book()
        let mismatch = try book(secondTitle: "Different calendar entry")
        let otherBook = try book(epoch: "new-book")
        let proofs = try [
            request(source).reservation(in: source).keys,
            request(source, at: due + 1000).reservation(in: source).keys,
            request(source, mode: "standard").reservation(in: source).keys,
            request(source, mode: "alarm-end-60").reservation(in: source).keys,
            request(otherBook).reservation(in: otherBook).keys
        ]
        XCTAssertEqual(Set(proofs.flatMap { $0 }).count, 10)
        XCTAssertThrowsError(try request(source).reservation(in: mismatch))
        XCTAssertEqual(try request(mismatch).reservation(in: mismatch).keys.count, 1)
        XCTAssertEqual(try request(mismatch, id: "second").reservation(in: mismatch).keys.count, 1)
        let confidential = try book(privateRows: true)
        XCTAssertThrowsError(try request(confidential).reservation(in: confidential))
    }

    func testRelativeAlarmModesAcceptTheSharedCalendarOffsetRange() throws {
        let source = try book()
        for related in ["start", "end"] {
            for offset in [0, 10_081, 20_160, 525_600] {
                let mode = "alarm-\(related)-\(offset)"
                XCTAssertEqual(try request(source, mode: mode).mode, mode)
            }
            for offset in ["-1", "525601", "020160", "+20160"] {
                let mode = "alarm-\(related)-\(offset)"
                XCTAssertThrowsError(try request(source, mode: mode), mode)
            }
        }
    }

    func testLostWriteReplyAndDamagedStateNeverReauthorizeAnAttempt() throws {
        let folder = try directory(), source = try book(), keys = try request(source).reservation(in: source).keys
        let store = CalendarReminderReceiptStore(directory: folder, write: { data, file in
            try AtomicStore.write(data, to: file)
            throw BetaError("synthetic lost acknowledgement")
        })
        XCTAssertThrowsError(try store.reserve(keys: keys, now: due))
        XCTAssertThrowsError(try store.reserve(keys: keys, now: due))
        XCTAssertNil(try CalendarReminderReceiptStore(directory: folder).reserve(keys: keys, now: due))
        let file = folder.appendingPathComponent("detached-calendar-reminders.json")
        let broken = Data("{\"version\":1,\"version\":1,\"reported\":{}}".utf8)
        try AtomicStore.write(broken, to: file)
        XCTAssertThrowsError(try CalendarReminderReceiptStore(directory: folder).reserve(keys: keys, now: due))
        XCTAssertEqual(try AtomicStore.read(file), broken)
    }

    func testBridgeRejectsMixingCalendarAndSchoolHolidayReceipts() throws {
        let proof: [String: Any] = ["revision": String(repeating: "a", count: 64),
             "id": "local", "at": due, "mode": "absolute"]
        func notification(_ other: [String: Any]) throws -> Request {
            var fields: [String: Any] = ["cmd": "erinnerung_zeigen", "kopf": "Reminder", "rumpf": "Fixture",
                "art": "both", "stil": "system", "calendarReceipt": proof]
            fields.merge(other) { _, rhs in rhs }
            return try Request(Document.encode(fields))
        }
        XCTAssertNoThrow(try notification([:]))
        XCTAssertThrowsError(try notification(["einmalSchluessel": "school-holiday-once:" + String(repeating: "b", count: 64),
            "einmalBuch": "fixture-book"]))
        XCTAssertThrowsError(try notification(["calendarReceipt": proof.merging(["at": true]) { _, rhs in rhs }]))
    }
}
