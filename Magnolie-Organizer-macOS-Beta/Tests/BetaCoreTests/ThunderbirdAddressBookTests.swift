#if os(macOS)
import Foundation
import SQLite3
import XCTest
@testable import BetaCore

final class ThunderbirdAddressBookTests: XCTestCase {
    private func selectedFile() throws -> URL {
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false)
        addTeardownBlock { try? FileManager.default.removeItem(at: directory) }
        return directory.appendingPathComponent("abook-2.sqlite")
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
}
#endif
