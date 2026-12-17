#if os(macOS)
import Foundation
import SQLite3

/// Read the explicitly chosen local store. Network caches need separate
/// authority for their calendar IDs and are never a file-picker source.
public enum ThunderbirdCalendar {
    private static let invalid = BetaError("The selected file is not a readable Thunderbird local calendar.")
    private static let itemKey = ["cal_id", "recurrence_id", "recurrence_id_tz"]
    private static let common = itemKey + ["id", "title", "flags", "last_modified", "ical_status", "offline_journal"]
    private static let tables: [(name: String, required: [String], optional: [String])] = [
        ("cal_events", ["cal_id", "id", "title", "flags", "event_start", "event_end"],
            common + ["privacy", "event_start_tz", "event_end_tz"]),
        ("cal_todos", ["cal_id", "id", "title", "flags"],
            common + ["todo_due", "todo_due_tz", "todo_entry", "todo_entry_tz", "priority", "percent_complete", "todo_complete"]),
        ("cal_properties", ["item_id", "key", "value"], itemKey + ["icalStringList"]),
        ("cal_parameters", ["item_id", "key1", "key2", "value"], itemKey),
        ("cal_recurrence", ["item_id", "icalString"], itemKey),
        ("cal_alarms", ["item_id", "icalString"], itemKey),
        ("cal_attendees", ["item_id", "icalString"], itemKey),
        ("cal_attachments", ["item_id", "icalString"], itemKey),
        ("cal_relations", ["item_id", "icalString"], itemKey),
    ]

    public static func read(_ selected: URL) throws -> Data {
        guard selected.isFileURL, selected.host == nil || selected.host == "",
              selected.lastPathComponent == "local.sqlite" else {
            throw BetaError("Select Thunderbird's local.sqlite calendar file.")
        }
        return try ThunderbirdSQLite.read(selected, invalid: invalid, unavailable: invalid,
            journalActive: BetaError("Close the Thunderbird calendar and select it again."),
            changed: BetaError("The selected calendar changed. Select it again.")) { db, namespace in
            var remaining = FileImportProtocol.maximumInputBytes
            let schema = "cal_calendar_schema_version"
            guard try ThunderbirdSQLite.hasTable(schema, db: db, invalid: invalid) else { throw invalid }
            let schemaData = try readTable(db, schema, required: ["version"], optional: [], remaining: &remaining)
            guard let versions = schemaData["rows"] as? [[Int64]], versions.count == 1,
                  let version = versions[0].first, version == 23 || version == 24 else {
                throw BetaError("The Thunderbird calendar schema is unsupported.")
            }
            var contents = [String: [String: Any]]()
            for table in tables {
                guard try ThunderbirdSQLite.hasTable(table.name, db: db, invalid: invalid) else { continue }
                contents[table.name] = try readTable(db, table.name, required: table.required,
                    optional: table.optional, remaining: &remaining)
            }
            guard contents["cal_events"] != nil, contents["cal_todos"] != nil else { throw invalid }
            let data = try JSONSerialization.data(withJSONObject: [
                "namespace": namespace, "version": version, "tables": contents,
            ], options: [.sortedKeys])
            guard data.count <= FileImportProtocol.maximumInputBytes else { throw tooLarge }
            return data
        }
    }

    private static let tooLarge = BetaError("The import file is larger than 32 megabytes.")

    private static func columns(_ db: OpaquePointer, _ table: String) throws -> Set<String> {
        var statement: OpaquePointer?
        defer { sqlite3_finalize(statement) }
        guard sqlite3_prepare_v2(db, "PRAGMA main.table_info(\"\(table)\")", -1, &statement, nil) == SQLITE_OK else {
            throw invalid
        }
        var names = Set<String>()
        var status = sqlite3_step(statement)
        while status == SQLITE_ROW {
            guard let name = ThunderbirdSQLite.text(statement, 1) else { throw invalid }
            names.insert(name)
            status = sqlite3_step(statement)
        }
        guard status == SQLITE_DONE else { throw invalid }
        return names
    }

    private static func readTable(_ db: OpaquePointer, _ table: String, required: [String],
                                  optional: [String], remaining: inout Int) throws -> [String: Any] {
        let available = try columns(db, table)
        guard Set(required).isSubset(of: available),
              !(table == "cal_events" || table == "cal_todos") || !available.contains("icalString") else { throw invalid }
        let selected = Set(required + optional).intersection(available).sorted()
        let fields = selected.map { "\"\($0)\"" }.joined(separator: ", ")
        var statement: OpaquePointer?
        defer { sqlite3_finalize(statement) }
        guard sqlite3_prepare_v2(db, "SELECT \(fields) FROM main.\"\(table)\"", -1, &statement, nil) == SQLITE_OK else {
            throw invalid
        }
        var rows = [[Any]]()
        var status = sqlite3_step(statement)
        while status == SQLITE_ROW {
            // Include cell storage even for NULL and tiny values.
            remaining -= 2 + selected.count * 16
            guard remaining >= 0 else { throw tooLarge }
            var row = [Any]()
            for index in selected.indices {
                row.append(try value(statement, Int32(index), remaining: &remaining))
            }
            rows.append(row)
            status = sqlite3_step(statement)
        }
        guard status == SQLITE_DONE else { throw invalid }
        return ["columns": selected, "rows": rows]
    }

    private static func value(_ row: OpaquePointer?, _ index: Int32, remaining: inout Int) throws -> Any {
        switch sqlite3_column_type(row, index) {
        case SQLITE_NULL: return NSNull()
        case SQLITE_INTEGER: return sqlite3_column_int64(row, index)
        case SQLITE_FLOAT:
            let value = sqlite3_column_double(row, index)
            guard value.isFinite else { throw invalid }
            return value
        case SQLITE_TEXT:
            guard let text = ThunderbirdSQLite.text(row, index) else { throw invalid }
            remaining -= text.utf8.count
            guard remaining >= 0 else { throw tooLarge }
            return text
        case SQLITE_BLOB:
            let count = Int(sqlite3_column_bytes(row, index))
            remaining -= ((count + 2) / 3) * 4
            guard remaining >= 0 else { throw tooLarge }
            if count == 0 { return ["blob": ""] }
            guard let bytes = sqlite3_column_blob(row, index) else { throw invalid }
            return ["blob": Data(bytes: bytes, count: count).base64EncodedString()]
        default: throw invalid
        }
    }
}
#endif
