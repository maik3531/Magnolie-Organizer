import Foundation
import XCTest
@testable import BetaCore

final class CalendarZonePersistenceTests: XCTestCase {
    private let custom = ["@utc", "@magnolie-utc-instant", "UTC"]
    private let named = ["Asia/Gaza", "Asia/Hebron"]
    private let fm = FileManager.default

    private func start(_ zone: String) -> String {
        zone.isEmpty ? "DTSTART:20740715T123045Z" : "DTSTART;TZID=\(zone):20740715T123045"
    }

    private var events: [(uid: String, zone: String)] {
        (custom + named + [""]).enumerated().map { ("fixture-\($0.offset)", $0.element) }
    }

    private func source() -> Data {
        var lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Test//Zone persistence//EN"]
        for zone in custom {
            lines += ["BEGIN:VTIMEZONE", "TZID:" + zone, "BEGIN:STANDARD",
                      "DTSTART:19700101T000000", "TZOFFSETFROM:+0300", "TZOFFSETTO:+0300",
                      "END:STANDARD", "END:VTIMEZONE"]
        }
        for event in events {
            lines += ["BEGIN:VEVENT", "UID:" + event.uid, "DTSTAMP:20260101T000000Z",
                      start(event.zone), "SUMMARY:" + event.uid, "END:VEVENT"]
        }
        return Data((lines + ["END:VCALENDAR", ""]).joined(separator: "\r\n").utf8)
    }

    private func check(_ rows: [[String: Any]], context: CalendarTimeContext) throws {
        XCTAssertEqual(rows.count, events.count)
        for (uid, zone) in events {
            let row = try XCTUnwrap(rows.first { $0["uid"] as? String == uid }, uid)
            XCTAssertEqual(row["icsAnzeigeZeitzone"] as? String, "UTC", uid)
            XCTAssertEqual(row["datum"] as? String, "2074-07-15", uid)
            // The importer's visible projection has minute precision.
            XCTAssertEqual(row["zeit"] as? String, zone.isEmpty ? "12:30" : "09:30", uid)
            let raw = try XCTUnwrap(row["icsRoundtrip"] as? [String])
            let starts = raw.filter { $0.hasPrefix("DTSTART") }
            XCTAssertEqual(starts, [start(zone)], uid)
            if named.contains(zone) {
                // 2026egtz reference: port-adapters/timezones/resolver.test.cjs.
                let line = try XCTUnwrap(starts.first)
                let wall = try CalendarCivil.parse(String(line.suffix(15)))
                let instant = try context.named(zone).instant(wall)
                XCTAssertEqual(try CalendarCivil.format(instant, "yyyyMMdd'T'HHmmss'Z'"),
                               "20740715T093045Z", zone)
            }
        }
    }

    private func seed(_ folder: URL) throws {
        let context = try CalendarTestContext.make(systemIdentifier: "UTC")
        let input = try ICalendarImport.decode(source(), context: context, displayTimeZone: "UTC")
        try check(input.appointments, context: context)
        var book = input.document
        book["kontakte"] = []
        book["notizen"] = []
        let store = try AtomicStore(directory: folder)
        XCTAssertNil(try store.load())
        try store.commit(Document.encode(book))
    }

    private func reopen(_ folder: URL) throws {
        let store = try AtomicStore(directory: folder)
        let book = try Document.plain(XCTUnwrap(store.load()))
        let rows = try XCTUnwrap(book["termine"] as? [[String: Any]])
        let context = try CalendarTestContext.make(systemIdentifier: "UTC")
        try check(rows, context: context)
        let output = try ICalendarExport.encode(rows, context: context, kind: .appointments,
                                                defaultTimeZone: "UTC")
        for zone in custom + named {
            XCTAssertTrue(output.contains("BEGIN:VTIMEZONE\r\nTZID:" + zone + "\r\n"), zone)
        }
        for event in events {
            XCTAssertTrue(output.contains("\r\n" + start(event.zone) + "\r\n"), event.uid)
        }
        let again = try ICalendarImport.decode(Data(output.utf8), context: context, displayTimeZone: "UTC")
        try check(again.appointments, context: context)
    }

    private func sharedRoot() throws -> URL? {
        let env = ProcessInfo.processInfo.environment
        guard let path = env["MAGNOLIE_680_ROOT"] else { return nil }
        let temp = try XCTUnwrap(env["RUNNER_TEMP"])
        let name = (path as NSString).lastPathComponent
        let prefix = "magnolie-680-"
        guard temp.hasPrefix("/"), temp != "/", name.hasPrefix(prefix),
              UUID(uuidString: String(name.dropFirst(prefix.count))) != nil,
              path == (temp as NSString).appendingPathComponent(name) else {
            throw BetaError("Expected a fresh magnolie-680-<UUID> directly under RUNNER_TEMP.")
        }
        let parent = URL(fileURLWithPath: temp, isDirectory: true).resolvingSymlinksInPath()
        return parent.appendingPathComponent(name, isDirectory: true)
    }

    private func create(_ root: URL) throws {
        try fm.createDirectory(at: root, withIntermediateDirectories: false,
                               attributes: [.posixPermissions: 0o700])
    }

    private func standalone() throws {
        let root = fm.temporaryDirectory.resolvingSymlinksInPath().appendingPathComponent(UUID().uuidString)
        try create(root)
        addTeardownBlock { try FileManager.default.removeItem(at: root) }
        try seed(root)
        try reopen(root)
    }

    func testSeedCalendarZones() throws {
        guard let root = try sharedRoot() else { return try standalone() }
        try create(root)
        try seed(root)
        let pid = ProcessInfo.processInfo.processIdentifier
        try create(root.appendingPathComponent("seed-\(pid)"))
    }

    func testReopenCalendarZones() throws {
        guard let root = try sharedRoot() else { return try standalone() }
        guard root.resolvingSymlinksInPath().path == root.path else {
            throw BetaError("Unexpected test directory symlink.")
        }
        let entries = try fm.contentsOfDirectory(atPath: root.path)
        let marker = try XCTUnwrap(entries.first { $0.hasPrefix("seed-") })
        let pid = try XCTUnwrap(Int32(marker.dropFirst(5)))
        guard pid != ProcessInfo.processInfo.processIdentifier,
              entries.sorted() == ["organizer.json", "profile.lock", "seed-\(pid)"] else {
            throw BetaError("Expected a completed synthetic seed from another process.")
        }
        try reopen(root)
        print("ZONE680_REOPEN \(pid) \(ProcessInfo.processInfo.processIdentifier)")
    }
}
