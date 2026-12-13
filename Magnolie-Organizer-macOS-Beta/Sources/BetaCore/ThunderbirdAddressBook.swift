#if os(macOS)
import Foundation
import SQLite3

/// Open SQLite only in an owned temporary directory. Thunderbird may be using
/// WAL; neither SQLite connection nor shared-memory lock may open or write a
/// file in the user's profile. An active rollback journal requires a retry.
enum ThunderbirdSQLite {
    private struct Snapshot: Equatable {
        let database: Data
        let wal: Data?

        init(_ file: URL, unavailable: BetaError, journalActive: BetaError) throws {
            let limit = FileImportProtocol.maximumInputBytes
            guard let database = try AtomicStore.read(file, requirePrivate: false, maximumBytes: limit) else {
                throw unavailable
            }
            self.database = database
            wal = try AtomicStore.read(URL(fileURLWithPath: file.path + "-wal"), requirePrivate: false,
                                       maximumBytes: limit, allowEmpty: true)
            let journal = try AtomicStore.read(URL(fileURLWithPath: file.path + "-journal"), requirePrivate: false,
                                               maximumBytes: limit, allowEmpty: true)
            // A rollback journal can contain a super-journal path. Never let a
            // copied journal trigger recovery against paths outside this copy.
            guard journal?.isEmpty != false else {
                throw journalActive
            }
            guard database.count + (wal?.count ?? 0) <= limit else {
                throw BetaError("The import file is larger than 32 megabytes.")
            }
        }
    }

    static func read(_ selected: URL, invalid: BetaError, unavailable: BetaError,
                     journalActive: BetaError, changed: BetaError,
                     query: (OpaquePointer, String) throws -> Data) throws -> Data {
        let source = selected.standardizedFileURL
        let identity = source.resolvingSymlinksInPath().path
        let captured = try Snapshot(source, unavailable: unavailable, journalActive: journalActive)
        // A live checkpoint can update both files while they are being read.
        // Re-read the complete set rather than mixing a new DB with an old WAL.
        guard try Snapshot(source, unavailable: unavailable, journalActive: journalActive) == captured,
              source.resolvingSymlinksInPath().path == identity else {
            throw changed
        }
        let temporary = FileManager.default.temporaryDirectory.resolvingSymlinksInPath()
            .appendingPathComponent("magnolie-thunderbird-" + UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: temporary, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        defer { try? FileManager.default.removeItem(at: temporary) }
        let file = temporary.appendingPathComponent("selected.sqlite")
        try AtomicStore.write(captured.database, to: file)
        if let wal = captured.wal, !wal.isEmpty {
            try AtomicStore.write(wal, to: URL(fileURLWithPath: file.path + "-wal"))
        }
        var db: OpaquePointer?
        defer { if let db { sqlite3_close(db) } }
        guard sqlite3_open_v2(file.path, &db, SQLITE_OPEN_READONLY | SQLITE_OPEN_PRIVATECACHE, nil) == SQLITE_OK,
              let db,
              sqlite3_exec(db, "PRAGMA query_only = ON; PRAGMA trusted_schema = OFF;", nil, nil, nil) == SQLITE_OK else {
            throw invalid
        }
        sqlite3_limit(db, SQLITE_LIMIT_ATTACHED, 0)
        sqlite3_limit(db, SQLITE_LIMIT_LENGTH, Int32(FileImportProtocol.maximumInputBytes))
        let namespace = String(FileImportProtocol.digest(Data(identity.utf8)).prefix(20))
        return try query(db, namespace)
    }

    // Callers supply only internal schema names here, never names from the file.
    static func hasTable(_ table: String, db: OpaquePointer, invalid: BetaError) throws -> Bool {
        var schema: OpaquePointer?
        defer { sqlite3_finalize(schema) }
        guard sqlite3_prepare_v2(db, "SELECT type, sql FROM main.sqlite_master WHERE name = '\(table)'", -1, &schema, nil) == SQLITE_OK else {
            throw invalid
        }
        let state = sqlite3_step(schema)
        if state == SQLITE_DONE { return false }
        guard state == SQLITE_ROW, text(schema, 0) == "table", let definition = text(schema, 1),
              definition.uppercased().hasPrefix("CREATE TABLE "), sqlite3_step(schema) == SQLITE_DONE else { throw invalid }
        return true
    }

    static func text(_ statement: OpaquePointer?, _ index: Int32) -> String? {
        guard sqlite3_column_type(statement, index) == SQLITE_TEXT,
              let value = sqlite3_column_text(statement, index) else { return nil }
        return String(bytes: UnsafeBufferPointer(start: value, count: Int(sqlite3_column_bytes(statement, index))), encoding: .utf8)
    }
}

public enum ThunderbirdAddressBook {
    public static func read(_ selected: URL) throws -> Data {
        guard selected.isFileURL, selected.host == nil || selected.host == "",
              selected.pathExtension.lowercased() == "sqlite" else {
            throw BetaError("Select a Thunderbird SQLite address book.")
        }
        let invalid = BetaError("The selected file is not a readable Thunderbird address book.")
        return try ThunderbirdSQLite.read(selected, invalid: invalid,
            unavailable: BetaError("The selected Thunderbird address book is unavailable."),
            journalActive: BetaError("Close the Thunderbird address book and select it again."),
            changed: BetaError("The selected address book changed. Select it again.")) { db, book in
            try readProperties(db, book: book, invalid: invalid)
        }
    }

    private static func readProperties(_ db: OpaquePointer, book: String, invalid: BetaError) throws -> Data {
        guard try ThunderbirdSQLite.hasTable("properties", db: db, invalid: invalid) else { throw invalid }
        var rows: OpaquePointer?
        defer { sqlite3_finalize(rows) }
        guard sqlite3_prepare_v2(db, "SELECT card, name, value FROM main.properties", -1, &rows, nil) == SQLITE_OK else {
            throw invalid
        }
        var properties = [[String]](), total = 0
        while true {
            let state = sqlite3_step(rows)
            if state == SQLITE_DONE { break }
            guard state == SQLITE_ROW else { throw invalid }
            if sqlite3_column_type(rows, 2) != SQLITE_TEXT { continue }
            guard let value = ThunderbirdSQLite.text(rows, 2) else { throw invalid }
            if value.isEmpty { continue }
            guard let card = ThunderbirdSQLite.text(rows, 0), !card.isEmpty,
                  let name = ThunderbirdSQLite.text(rows, 1), !name.isEmpty else { throw invalid }
            // Count framing overhead as well so tiny records cannot exhaust memory.
            total += card.utf8.count + name.utf8.count + value.utf8.count + 10
            guard total <= FileImportProtocol.maximumInputBytes else {
                throw BetaError("The import file is larger than 32 megabytes.")
            }
            properties.append([card, name, value])
        }
        let data = try JSONSerialization.data(withJSONObject: ["book": book, "properties": properties])
        guard data.count <= FileImportProtocol.maximumInputBytes else {
            throw BetaError("The import file is larger than 32 megabytes.")
        }
        return data
    }
}
#endif
