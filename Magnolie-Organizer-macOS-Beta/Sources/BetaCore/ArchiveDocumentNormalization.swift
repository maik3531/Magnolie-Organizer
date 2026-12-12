import Foundation
import CoreFoundation

/// Migration of an already integrity-checked ordinary archive. This is not
/// restore authorization; no external source or book is changed here.
public enum ArchiveDocumentNormalization {
    public enum Invalid: Error { case envelope, number, field, date }

    // Compare decimal values, not spelling (1.0, 1e0 and 1 are equivalent).
    // Bounded before conversion, including adversarial exponents.
    private static func decimal(_ raw: String) -> String? {
        guard raw.utf8.count <= 128 else { return nil }
        let parts = raw.lowercased().split(separator: "e", omittingEmptySubsequences: false)
        guard parts.count == 1 || parts.count == 2 else { return nil }
        let exponent = parts.count == 2 ? Int(parts[1]) : 0
        guard let exponent = exponent, (-1024...1024).contains(exponent) else { return nil }
        var mantissa = String(parts[0]), sign = ""
        if mantissa.hasPrefix("-") { sign = "-"; mantissa.removeFirst() }
        let fields = mantissa.split(separator: ".", omittingEmptySubsequences: false)
        guard fields.count <= 2, !fields[0].isEmpty,
              fields.allSatisfy({ !$0.isEmpty && $0.utf8.allSatisfy { (48...57).contains($0) } }) else { return nil }
        var scale = exponent - (fields.count == 2 ? fields[1].utf8.count : 0)
        var digits = Array(fields.joined().utf8.drop(while: { $0 == 48 }))
        if digits.isEmpty { return "0" }
        while digits.last == 48 { digits.removeLast(); scale += 1 }
        return sign + String(decoding: digits, as: UTF8.self) + "e" + String(scale)
    }

    // Foundation can preserve a decimal that the shared JS document cannot,
    // or silently underflow it. Check the actual raw token before bridging.
    private static func checkNumber(_ raw: String, exactBook: Bool = false) throws {
        guard let exact = decimal(raw), let double = Double(raw), double.isFinite,
              decimal(String(double)) == exact,
              !(exactBook && double == 0 && raw.hasPrefix("-")),
              double.rounded() != double || abs(double) <= 9_007_199_254_740_991,
              let native = (try? JSONSerialization.jsonObject(with: Data(raw.utf8), options: [.fragmentsAllowed])) as? NSNumber,
              CFGetTypeID(native) != CFBooleanGetTypeID(), native.doubleValue == double,
              let encoded = try? JSONSerialization.data(withJSONObject: native, options: [.fragmentsAllowed]),
              // Darwin may emit 17 significant digits (0.1 -> 0.10000000000000001).
              // The raw decimal above must still equal the shortest Double spelling.
              // The native bridge must preserve that same finite JS numeric value.
              Double(String(decoding: encoded, as: UTF8.self)) == double else { throw Invalid.number }
    }

    // Syntax and duplicate/Swift-equivalent keys are checked by Document.object.
    // Here only numeric tokens outside strings are examined; no reordering or
    // matching by key is needed, and quoted digits/escaped quotes are skipped.
    private static func checkNumbers(_ bytes: Data, exactBook: Bool = false) throws {
        var quoted = false, escaped = false, start: Data.Index?
        for index in bytes.indices {
            let byte = bytes[index]
            if let first = start {
                guard index - first <= 128 else { throw Invalid.number }
                if (48...57).contains(byte) || [43, 45, 46, 69, 101].contains(byte) { continue }
                try checkNumber(String(decoding: bytes[first..<index], as: UTF8.self), exactBook: exactBook); start = nil
            }
            if quoted {
                if escaped { escaped = false }
                else if byte == 92 { escaped = true }
                else if byte == 34 { quoted = false }
            } else if byte == 34 { quoted = true }
            else if byte == 45 || (48...57).contains(byte) { start = index }
        }
        if let start = start { try checkNumber(String(decoding: bytes[start...], as: UTF8.self), exactBook: exactBook) }
    }

    private static func integer(_ value: Any?) -> Int? {
        guard let n = value as? NSNumber, CFGetTypeID(n) != CFBooleanGetTypeID(),
              let result = Int32(n.stringValue) else { return nil }
        return Int(result)
    }

    private static func boolean(_ value: Any?) throws -> Bool? {
        if value == nil || value is NSNull { return nil }
        guard let n = value as? NSNumber, CFGetTypeID(n) == CFBooleanGetTypeID() else { throw Invalid.field }
        return n.boolValue
    }

    private static func validDate(_ year: Int, _ month: Int, _ day: Int) -> Bool {
        guard (1...9999).contains(year), (1...12).contains(month), day >= 1 else { return false }
        let leap = year % 4 == 0 && (year % 100 != 0 || year % 400 == 0)
        return day <= [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][month - 1]
    }

    // Only explicit year-unknown flags authorize stripping a legacy year.
    // Do not infer a placeholder from a real year, locale, or appointment type.
    private static func date(_ row: inout [String: Any], _ key: String, _ flag: String, schema: Int) throws {
        guard let raw = row[key], !(raw is NSNull) else { return }
        guard let value = raw as? String else { throw Invalid.field }
        if value.isEmpty { return }
        let unknown = try boolean(row[flag])
        let partial = value.hasPrefix("--")
        let pattern = partial ? #"\A--[0-9]{2}-[0-9]{2}\z"# : #"\A[0-9]{4}-[0-9]{2}-[0-9]{2}\z"#
        guard value.range(of: pattern, options: .regularExpression) != nil else { throw Invalid.date }
        let suffix = String(value.suffix(5))
        let month = Int(suffix.prefix(2))!, day = Int(suffix.suffix(2))!
        if partial {
            guard validDate(2000, month, day), unknown != false || schema == 1 else { throw Invalid.date }
            row[flag] = true
        } else {
            let year = Int(value.prefix(4))!
            if unknown == true {
                guard schema == 1, (1...9999).contains(year), validDate(2000, month, day) else { throw Invalid.date }
                row[key] = "--" + suffix
            } else {
                guard validDate(year, month, day) else { throw Invalid.date }
            }
        }
    }

    private static func rows(_ data: inout [String: Any], _ key: String,
                             transform: (inout [String: Any]) throws -> Void) throws {
        guard let raw = data[key] else { return }
        guard var array = raw as? [Any] else { throw Invalid.field }
        for i in array.indices {
            guard var row = array[i] as? [String: Any] else { continue }
            try transform(&row); array[i] = row
        }
        data[key] = array
    }

    /// ExactBook has a different hash domain and must not pass through ordinary
    /// archive migration. Only accept the pinned, checked native selection here.
    /// This checks representability, not restore authority or byte-exact output.
    public static func exactBook(_ checked: ArchiveImportSelection.Checked) throws -> [String: Any] {
        let payload = checked.payload, receipt = checked.receipt
        guard receipt.kind == .exactBook, receipt.version == 1,
              (1...3).contains(receipt.dataSchema), !payload.isEmpty,
              payload.count <= Document.maximumBytes,
              FileImportProtocol.digest(payload) == receipt.sourceSHA256,
              let text = String(data: payload, encoding: .utf8) else { throw Invalid.envelope }
        try checkNumbers(payload, exactBook: true)
        let root = try Document.object(text)
        guard root["magnolie"] as? String == "magnolie-gesamtarchiv",
              root["plattform"] as? String == "windows",
              integer(root["fassung"]) == receipt.version,
              integer(root["datenschema"]) == receipt.dataSchema,
              try boolean(root["exactBook"]) == true,
              let archiveHash = root["sha256"] as? String,
              archiveHash.lowercased() == receipt.archiveSHA256,
              let data = root["daten"] as? [String: Any] else { throw Invalid.envelope }
        // Enforce the actual native book contract, rather than inventing missing
        // fields. Preserve schema, settings, record IDs and recurrence kinds here.
        // Any authorized recovery/epoch transformation belongs to a later stage.
        return try Document.plain(Document.encode(data))
    }

    /// Caller must supply the held original payload and schema from the native
    /// receipt, never renderer bytes. This method does not authenticate a hash.
    public static func normalize(payload: Data, checkedSchema: Int) throws -> [String: Any] {
        guard (1...3).contains(checkedSchema), !payload.isEmpty,
              payload.count <= Document.maximumBytes,
              let text = String(data: payload, encoding: .utf8) else { throw Invalid.envelope }
        try checkNumbers(payload)
        let root = try Document.object(text)
        guard root["magnolie"] as? String == "magnolie-gesamtarchiv",
              integer(root["fassung"]) == 1, integer(root["datenschema"]) == checkedSchema,
              try (root["exactBook"] == nil || boolean(root["exactBook"]) == false),
              var data = root["daten"] as? [String: Any] else { throw Invalid.envelope }
        let version: Int
        if data["version"] == nil || data["version"] is NSNull { version = 0 }
        else if let existing = integer(data["version"]) { version = existing }
        else { throw Invalid.field }
        data["version"] = max(7, version)
        try rows(&data, "termine") { row in
            if var recurrence = row["wiederholung"] as? [String: Any],
               let kind = recurrence["art"] as? String, kind.lowercased() == "monthly_weekday" {
                recurrence["art"] = "monthly"; row["wiederholung"] = recurrence
            }
        }
        if let raw = data["aufgaben"] {
            guard let tasks = raw as? [Any] else { throw Invalid.field }
            data["aufgaben"] = try ArchiveTaskGraph.normalize(tasks)
        }
        try rows(&data, "kontakte") { row in
            try date(&row, "geburtstag", "geburtstagJahrUnbekannt", schema: checkedSchema)
            try date(&row, "jubilaeum", "jubilaeumJahrUnbekannt", schema: checkedSchema)
        }
        try rows(&data, "jahrestage") { row in
            try date(&row, "datum", "jahrUnbekannt", schema: checkedSchema)
        }
        return data
    }
}
