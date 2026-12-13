#if os(macOS)
import Foundation
import SQLite3
import XCTest
@testable import BetaCore

final class ThunderbirdAddressBookTests: XCTestCase {
    private func selectedFile(_ name: String = "abook-2.sqlite") throws -> URL {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false)
        addTeardownBlock { try? FileManager.default.removeItem(at: directory) }
        return directory.appendingPathComponent(name)
    }

    private func open(_ file: URL) throws -> OpaquePointer {
        var db: OpaquePointer?
        guard sqlite3_open(file.path, &db) == SQLITE_OK, let db else {
            if let db { sqlite3_close(db) }
            throw BetaError("Cannot create synthetic Thunderbird source.")
        }
        addTeardownBlock { sqlite3_close(db) }
        return db
    }

    private func execute(_ db: OpaquePointer, _ sql: String) throws {
        guard sqlite3_exec(db, sql, nil, nil, nil) == SQLITE_OK else {
            throw BetaError("Cannot prepare synthetic Thunderbird source.")
        }
    }

    func testReadCurrentWALWithoutWritingTheSelectedFiles() throws {
        let file = try selectedFile()
        let db = try open(file)
        try execute(db, """
            CREATE TABLE properties (card TEXT, name TEXT, value TEXT);
            PRAGMA journal_mode = WAL;
            PRAGMA wal_autocheckpoint = 0;
            INSERT INTO properties VALUES ('one', 'FirstName', 'Änne');
            INSERT INTO properties VALUES ('one', '_vCard', 'BEGIN:VCARD');
            BEGIN;
            INSERT INTO properties VALUES ('two', 'FirstName', 'Uncommitted');
            """)
        let relatedFiles = ["", "-wal", "-shm"].map { URL(fileURLWithPath: file.path + $0) }
        let before = try relatedFiles.map { try Data(contentsOf: $0) }
        XCTAssertFalse(before[1].isEmpty)

        let wire = try ThunderbirdAddressBook.read(file)
        let snapshot = try Document.object(String(decoding: wire, as: UTF8.self))
        let expected = [["one", "FirstName", "Änne"], ["one", "_vCard", "BEGIN:VCARD"]]
        XCTAssertEqual(snapshot["properties"] as? [[String]], expected)
        XCTAssertEqual(snapshot["book"] as? String, String(FileImportProtocol.digest(Data(file.resolvingSymlinksInPath().path.utf8)).prefix(20)))
        XCTAssertEqual(try relatedFiles.map { try Data(contentsOf: $0) }, before)
        try execute(db, "ROLLBACK;")
    }

    func testRejectsActiveRollbackJournalAndLinkedWAL() throws {
        let file = try selectedFile()
        let db = try open(file)
        try execute(db, "CREATE TABLE properties (card TEXT, name TEXT, value TEXT); BEGIN IMMEDIATE; INSERT INTO properties VALUES ('one', 'FirstName', 'Held');")
        XCTAssertThrowsError(try ThunderbirdAddressBook.read(file)) {
            XCTAssertEqual($0.localizedDescription, "Close the Thunderbird address book and select it again.")
        }
        try execute(db, "ROLLBACK;")
        let decoy = file.deletingLastPathComponent().appendingPathComponent("not-the-selected-book")
        try Data([1]).write(to: decoy)
        let wal = URL(fileURLWithPath: file.path + "-wal")
        try FileManager.default.createSymbolicLink(at: wal, withDestinationURL: decoy)
        XCTAssertThrowsError(try ThunderbirdAddressBook.read(file))
        XCTAssertEqual(try Data(contentsOf: decoy), Data([1]))
    }

    func testRejectsAnUnrelatedDatabaseAndAPropertiesView() throws {
        let file = try selectedFile()
        let db = try open(file)
        try execute(db, "CREATE TABLE unrelated (card TEXT, name TEXT, value TEXT);")
        XCTAssertThrowsError(try ThunderbirdAddressBook.read(file))
        try execute(db, "CREATE VIEW properties AS SELECT * FROM unrelated;")
        XCTAssertThrowsError(try ThunderbirdAddressBook.read(file))
    }

    func testCalendarReadsTypedCommittedWALRowsWithoutChangingTheSource() throws {
        let file = try selectedFile("local.sqlite")
        let db = try open(file)
        try execute(db, """
            CREATE TABLE cal_calendar_schema_version (version INTEGER);
            INSERT INTO cal_calendar_schema_version VALUES (23);
            CREATE TABLE cal_events (cal_id TEXT, id TEXT, title TEXT, flags INTEGER,
                event_start INTEGER, event_end INTEGER, event_start_tz TEXT);
            CREATE TABLE cal_todos (cal_id TEXT, id TEXT, title TEXT, flags INTEGER, todo_due INTEGER);
            CREATE TABLE cal_properties (cal_id TEXT, item_id TEXT, "key" TEXT, value BLOB);
            PRAGMA journal_mode = WAL;
            PRAGMA wal_autocheckpoint = 0;
            INSERT INTO cal_events VALUES ('test', 'future', 'Sample', 0, 1792891800000001, 1792893600000000, 'UTC');
            INSERT INTO cal_todos VALUES ('test', 'undated', 'Sample task', 0, NULL);
            INSERT INTO cal_properties VALUES ('test', 'future', 'DESCRIPTION', x'616263');
            BEGIN;
            UPDATE cal_events SET title = 'Uncommitted';
            """)
        let files = ["", "-wal", "-shm"].map { URL(fileURLWithPath: file.path + $0) }
        let before = try files.map { try Data(contentsOf: $0) }
        let data = try ThunderbirdCalendar.read(file)
        let payload = try Document.object(String(decoding: data, as: UTF8.self))
        let tables = try XCTUnwrap(payload["tables"] as? [String: [String: Any]])
        func first(_ table: String) throws -> [String: Any] {
            let columns = try XCTUnwrap(tables[table]?["columns"] as? [String])
            let rows = try XCTUnwrap(tables[table]?["rows"] as? [[Any]])
            return Dictionary(uniqueKeysWithValues: zip(columns, try XCTUnwrap(rows.first)))
        }
        XCTAssertEqual(payload["version"] as? Int, 23)
        XCTAssertEqual(try first("cal_events")["event_start"] as? Int64, 1792891800000001)
        XCTAssertEqual(try first("cal_events")["title"] as? String, "Sample")
        XCTAssertTrue(try first("cal_todos")["todo_due"] is NSNull)
        XCTAssertEqual(try first("cal_properties")["value"] as? [String: String], ["blob": "YWJj"])
        XCTAssertEqual(try files.map { try Data(contentsOf: $0) }, before)
        try execute(db, "ROLLBACK;")
    }

    func testCalendarRejectsCacheSelectionUnsupportedVersionAndTableView() throws {
        let cache = try selectedFile("cache.sqlite")
        XCTAssertThrowsError(try ThunderbirdCalendar.read(cache))
        let file = try selectedFile("local.sqlite")
        let db = try open(file)
        try execute(db, """
            CREATE TABLE cal_calendar_schema_version (version INTEGER);
            INSERT INTO cal_calendar_schema_version VALUES (25);
            """)
        XCTAssertThrowsError(try ThunderbirdCalendar.read(file)) {
            XCTAssertEqual($0.localizedDescription, "The Thunderbird calendar schema is unsupported.")
        }
        try execute(db, "UPDATE cal_calendar_schema_version SET version = 24; CREATE VIEW cal_events AS SELECT 1;")
        XCTAssertThrowsError(try ThunderbirdCalendar.read(file)) {
            XCTAssertEqual($0.localizedDescription, "The selected file is not a readable Thunderbird local calendar.")
        }
    }
}
#endif
