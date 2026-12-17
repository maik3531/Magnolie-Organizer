import Foundation
import CoreFoundation

public struct BetaError: LocalizedError {
    public let errorDescription: String?
    public init(_ message: String) { errorDescription = message }
}

public enum Command: String, CaseIterable {
    case baum_briefkasten_status, baum_briefkasten_speichern, baum_briefkasten_pruefen, baum_dav_pruefen
    case dav_originale_freigaben_status, dav_originale_freigabe
    case drucken
    case mail, karte, sozial
    case notiz_dateien_importieren
    case macos_kalender_importieren
    case macos_apple_notizen_importieren
    case macos_kontakte_importieren
    case macos_erinnerungen_importieren
    case macos_gesamtarchiv_importieren
    case macos_system_sync
    case handbuch_oeffnen
    case `import`
    case bereit, entsperren, speichern, kennwort_setzen, contributor_pruefen
    case beenden, beenden_bereit, beenden_abgebrochen
    case ablage_kopieren, ablage_holen, sicherung, export
    case erinnerung_zeigen, erinnerung_einrichten, notiz_anhang_datei
    case mutations_snapshot, sicherung_waehlen, sicherung_wiederherstellen, regional_einstellungen, feiertage, eds_status, macos_systemzugriff
}

public struct Request {
    public let command: Command
    public let fields: [String: Any]

    public init(_ text: String) throws {
        fields = try Document.object(text)
        guard let name = fields["cmd"] as? String, let command = Command(rawValue: name) else {
            throw BetaError("This action is unavailable on macOS. Nothing was changed.")
        }
        self.command = command
        var schema: [String: String] = ["cmd": "string"]
        var optional: Set<String> = []
        switch command {
        case .entsperren: schema["kennwort"] = "string"
        case .contributor_pruefen: schema["key"] = "string"
        case .speichern:
            // Canonical desktop saves include a null tree-sync context for
            // ordinary local writes. A real sync context is still unsupported.
            schema.merge(["id": "integer", "text": "string", "baumSyncLauf": "null"]) { _, b in b }
            optional = ["baumSyncLauf"]
        case .kennwort_setzen:
            schema.merge(["alt": "string", "neu": "string", "sicherungen": "bool",
                          "sicherungsordner": "string"]) { _, b in b }
            optional = ["sicherungen", "sicherungsordner"]
        case .ablage_kopieren: schema["text"] = "string"
        case .sicherung: schema.merge(["pfad": "string", "kennwort": "string"]) { _, b in b }
        case .mutations_snapshot: schema.merge(["token": "string", "reason": "string"]) { _, b in b }
        case .sicherung_wiederherstellen:
            schema.merge(["pfad": "string", "kennwort": "string", "sicherungsordner": "string"]) { _, b in b }
            optional = ["sicherungsordner"]
        case .feiertage:
            schema.merge(["land": "string", "region": "string", "regionen": "array", "jahre": "years",
                          "ferien": "bool", "regionErforderlich": "bool", "requestId": "string"]) { _, b in b }
            optional = ["region", "regionen", "ferien", "regionErforderlich", "requestId"]
        case .baum_briefkasten_status:
            schema["requestId"] = "string"; optional = ["requestId"]
        case .baum_briefkasten_speichern:
            schema.merge(["kontoArt": "string", "davAktiv": "bool", "briefkastenAktiv": "bool",
                          "url": "string", "benutzer": "string", "anwendungskennwort": "string",
                          "kennwortLoeschen": "bool", "expectedRevision": "string", "requestId": "string"]) { _, b in b }
            optional = ["requestId"]
        case .baum_dav_pruefen:
            schema.merge(["expectedRevision": "string", "requestId": "string"]) { _, b in b }
        case .dav_originale_freigaben_status:
            schema.merge(["expectedRevision": "string", "requestId": "string"]) { _, b in b }
        case .dav_originale_freigabe:
            schema.merge(["expectedRevision": "string", "requestId": "string", "lane": "string", "action": "string",
                          "expectedFolderRevision": "folderRevision"]) { _, b in b }
            if fields["action"] as? String == "select" { schema["remote"] = "array" }
            if fields["action"] as? String == "deletions" { schema["applyDeletions"] = "bool" }
        case .baum_briefkasten_pruefen:
            schema.merge(["expectedRevision": "string", "requestId": "string"]) { _, b in b }
            optional = ["requestId"]
        case .eds_status:
            schema["requestId"] = "string"; optional = ["requestId"]
        case .macos_systemzugriff:
            schema.merge(["art": "string", "requestId": "string"]) { _, b in b }
        case .macos_system_sync:
            schema.merge(["requestId": "string", "sourceUID": "string", "kind": "string", "action": "string",
                          "start": "string", "end": "string", "timeZone": "string"]) { _, b in b }
        case .regional_einstellungen:
            schema.merge(["regional": "object", "requestId": "string"]) { _, b in b }
        case .mail:
            schema.merge(["email": "string", "name": "string"]) { _, b in b }
        case .karte:
            schema.merge(["kontakt": "object", "land": "string", "dienst": "string", "route": "bool", "absender": "string"]) { _, b in b }
            optional = ["dienst", "route", "absender"]
        case .sozial:
            schema.merge(["dienst": "string", "wert": "string", "aktionArt": "string", "aktionZiel": "string", "land": "string", "nummer": "string"]) { _, b in b }
            optional = ["aktionArt", "aktionZiel", "land", "nummer"]
        case .drucken:
            schema.merge(["html": "string", "requestId": "string"]) { _, b in b }
            optional = ["requestId"]
        case .import:
            schema.merge(["art": "string", "muellToken": "string", "schulferienToken": "string"]) { _, b in b }
            optional = ["muellToken", "schulferienToken"]
        case .export: schema.merge(["art": "string", "daten": "array"]) { _, b in b }
        case .erinnerung_zeigen:
            for key in ["kopf", "rumpf", "art", "stil"] { schema[key] = "string" }
            schema["einmalSchluessel"] = "string"; schema["einmalBuch"] = "string"
            schema["calendarReceipt"] = "object"
            optional = ["einmalSchluessel", "einmalBuch", "calendarReceipt"]
        case .erinnerung_einrichten:
            schema.merge(["an": "bool", "wecken": "bool", "vorlauf": "minutes", "termine": "array"]) { _, b in b }
            optional = ["vorlauf", "termine"]
        case .notiz_anhang_datei:
            schema.merge(["id": "integer", "daten": "string", "name": "string", "aktion": "string"]) { _, b in b }
        default: break
        }
        guard Set(fields.keys).isSubset(of: Set(schema.keys)),
              Set(schema.keys).subtracting(optional).isSubset(of: Set(fields.keys)) else {
            throw BetaError("Invalid bridge fields.")
        }
        for (key, value) in fields {
            let number = value as? NSNumber
            let boolean = number.map { CFGetTypeID($0) == CFBooleanGetTypeID() } ?? false
            let integer = number.map { !boolean && $0.doubleValue.isFinite &&
                $0.doubleValue.rounded() == $0.doubleValue && abs($0.doubleValue) <= 9_007_199_254_740_991 } ?? false
            let valid: Bool
            switch schema[key] {
            case "string": valid = value is String
            case "array": valid = value is [Any]
            case "object": valid = value is [String: Any]
            case "null": valid = value is NSNull
            case "folderRevision":
                valid = value is NSNull || (value as? String).map { UUID(uuidString: $0)?.uuidString == $0 } == true
            case "bool": valid = boolean
            case "integer": valid = integer
            case "years":
                if let years = value as? [NSNumber], !years.isEmpty, years.count <= 3 {
                    valid = years.allSatisfy { CFGetTypeID($0) != CFBooleanGetTypeID() &&
                        $0.doubleValue.rounded() == $0.doubleValue && (1...9999).contains($0.intValue) }
                } else { valid = false }
            case "minutes": valid = value is String || integer
            default: valid = false
            }
            guard valid else { throw BetaError("Invalid bridge field type.") }
        }
        if command == .erinnerung_zeigen, fields["einmalSchluessel"] != nil || fields["einmalBuch"] != nil {
            guard fields["calendarReceipt"] == nil,
                  let key = fields["einmalSchluessel"] as? String, SchoolHolidayReceiptStore.validKey(key),
                  let book = fields["einmalBuch"] as? String, book.utf8.count <= 2048 else {
                throw BetaError("Invalid school holiday reminder identity.")
            }
        }
        if command == .erinnerung_zeigen, let receipt = fields["calendarReceipt"] as? [String: Any] {
            _ = try CalendarReminderReceiptRequest(receipt)
        }
        if let id = fields["requestId"] as? String {
            guard !id.isEmpty, id.utf8.count <= 1024 else { throw BetaError("Invalid request identifier.") }
        }
        if command == .dav_originale_freigabe {
            guard DAVFileFolderDirection(rawValue: self.text("lane")) != nil else { throw BetaError("Invalid WebDAV folder direction.") }
            switch self.text("action") {
            case "select":
                guard let remote = fields["remote"] as? [String] else { throw BetaError("Invalid WebDAV server folder.") }
                _ = try DAVClient.encodedFileFolder(remote)
            case "revoke", "deletions":
                guard fields["expectedFolderRevision"] is String else { throw BetaError("Invalid WebDAV folder revision.") }
            default:
                throw BetaError("Invalid WebDAV folder action.")
            }
        }
        if command == .macos_systemzugriff {
            guard SystemSourcePolicy.Kind(rawValue: fields["art"] as? String ?? "") != nil else { throw BetaError("Invalid macOS source kind.") }
        }
        if command == .import {
            guard FileImportProtocol.formats.contains(self.text("art")),
                  (self.text("art") == "muell" ? (!self.text("muellToken").isEmpty && self.text("muellToken").utf8.count <= 1024) : fields["muellToken"] == nil),
                  fields["schulferienToken"] == nil || self.text("art") == "ics" &&
                    !self.text("schulferienToken").isEmpty && self.text("schulferienToken").utf8.count <= 1024 &&
                    !self.text("schulferienToken").unicodeScalars.contains(where: { $0.value < 32 || $0.value == 127 }) else {
                throw BetaError("Invalid file import format or operation token.")
            }
        }
        if command == .macos_system_sync {
            guard let kind = SystemSourcePolicy.Kind(rawValue: fields["kind"] as? String ?? ""),
                  ["run", "revoke"].contains(fields["action"] as? String ?? ""),
                  let sourceUID = fields["sourceUID"] as? String,
                  !(fields["timeZone"] as? String ?? "").isEmpty,
                  (fields["timeZone"] as? String ?? "").utf8.count <= 256,
                  (fields["start"] as? String ?? "").utf8.count <= 10,
                  (fields["end"] as? String ?? "").utf8.count <= 10 else { throw BetaError("Invalid system synchronization request.") }
            _ = try SystemSourcePolicy.identifier(sourceUID, kind: kind)
        }
        if let revision = fields["expectedRevision"] as? String {
            guard revision.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil else {
                throw BetaError("Invalid account revision.")
            }
        }
        if command == .speichern, ((fields["id"] as? NSNumber)?.int64Value ?? 0) < 1 {
            throw BetaError("Invalid save identifier.")
        }
    }
    public func text(_ name: String) -> String { fields[name] as? String ?? "" }
}

public enum Document {
    public static let maximumBytes = 384 * 1024 * 1024

    public static func object(_ text: String) throws -> [String: Any] {
        let data = Data(text.utf8)
        guard !data.isEmpty, data.count <= maximumBytes else { throw BetaError("Invalid document size.") }
        // JSONSerialization accepts duplicate keys. Scan decoded key tokens first,
        // including escaped spellings. Distinct Unicode keys which Swift dictionaries
        // cannot represent together must still be rejected before that lossy bridge.
        var scanner = JSONKeys(bytes: Array(data))
        try scanner.scan()
        guard let value = try JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            throw BetaError("Expected a JSON object; original file was not changed.")
        }
        return value
    }

    public static func encode(_ value: Any) throws -> String {
        let data = try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys, .fragmentsAllowed])
        guard let text = String(data: data, encoding: .utf8) else { throw BetaError("Invalid UTF-8.") }
        return text
    }

    public static func plain(_ text: String) throws -> [String: Any] {
        let value = try object(text)
        guard !["magnolie", "verfahren", "salz", "dekDaten", "datenNonce", "nonce"].contains(where: { value[$0] != nil }) else {
            throw BetaError("Encrypted or unrecognized document; refusing plaintext fallback.")
        }
        // A new profile is initialized explicitly as {}. Existing files must be organizer documents.
        guard ["termine", "aufgaben", "kontakte", "notizen"].allSatisfy({ value[$0] is [Any] }) else {
            throw BetaError("Unrecognized organizer document; original file was not changed.")
        }
        return value
    }

    public static func assertNoLoss(_ old: Any, _ new: Any, depth: Int = 0) throws {
        guard depth < 64 else { throw BetaError("Document nesting limit exceeded.") }
        if let a = old as? [String: Any] {
            guard let b = new as? [String: Any] else {
                throw BetaError("Save would drop existing fields; a recovery checkpoint is required.")
            }
            // Refs #511: each document can be individually representable while a
            // changed NFC/NFD field name still denotes a different opaque JSON key.
            // Swift String lookup would wrongly let the new field stand in for the old.
            var byKey: [OpaqueUTF8Identity: Any] = [:]
            for (key, value) in b { byKey[OpaqueUTF8Identity(key)] = value }
            for (key, value) in a {
                guard let next = byKey[OpaqueUTF8Identity(key)] else {
                    throw BetaError("Save would drop existing fields; a recovery checkpoint is required.")
                }
                try assertNoLoss(value, next, depth: depth + 1)
            }
        } else if let a = old as? [Any] {
            guard let b = new as? [Any], b.count >= a.count else {
                throw BetaError("Save would shorten an existing array; a recovery checkpoint is required.")
            }
            let keyed = !a.isEmpty && a.allSatisfy { ($0 as? [String: Any])?["id"] is String }
            if keyed {
                var byID: [OpaqueUTF8Identity: Any] = [:]
                for value in b {
                    guard let id = (value as? [String: Any])?["id"] as? String,
                          byID[OpaqueUTF8Identity(id)] == nil else {
                        throw BetaError("Ambiguous record identifiers.")
                    }
                    byID[OpaqueUTF8Identity(id)] = value
                }
                for value in a {
                    let id = (value as! [String: Any])["id"] as! String
                    guard let next = byID[OpaqueUTF8Identity(id)] else { throw BetaError("Save would delete a record; a recovery checkpoint is required.") }
                    try assertNoLoss(value, next, depth: depth + 1)
                }
            } else {
                for (index, value) in a.enumerated() { try assertNoLoss(value, b[index], depth: depth + 1) }
            }
        }
    }
}

private struct JSONKeys {
    let bytes: [UInt8]
    var index = 0
    mutating func whitespace() { while index < bytes.count && [9, 10, 13, 32].contains(bytes[index]) { index += 1 } }
    mutating func scan() throws {
        try value(0); whitespace()
        guard index == bytes.count else { throw BetaError("Invalid JSON suffix.") }
    }
    mutating func string() throws -> String {
        let start = index
        guard index < bytes.count, bytes[index] == 34 else { throw BetaError("Invalid JSON string.") }
        index += 1
        while index < bytes.count {
            let char = bytes[index]; index += 1
            if char == 92 { index += 1 }
            else if char == 34 {
                let token = Data(bytes[start..<index])
                guard let result = try JSONSerialization.jsonObject(with: token, options: [.fragmentsAllowed]) as? String else {
                    throw BetaError("Invalid JSON string.")
                }
                return result
            }
        }
        throw BetaError("Unterminated JSON string.")
    }
    mutating func value(_ depth: Int) throws {
        whitespace()
        guard depth < 64, index < bytes.count else { throw BetaError("Invalid JSON depth or value.") }
        let first = bytes[index]
        if first == 34 { _ = try string(); return }
        if first == 123 || first == 91 {
            index += 1; whitespace()
            let end: UInt8 = first == 123 ? 125 : 93
            if index < bytes.count, bytes[index] == end { index += 1; return }
            var decodedKeys: Set<OpaqueUTF8Identity> = []
            var foundationKeys: Set<String> = []
            while true {
                if first == 123 {
                    whitespace(); let key = try string()
                    guard decodedKeys.insert(OpaqueUTF8Identity(key)).inserted else { throw BetaError("Duplicate JSON key.") }
                    // Keep the existing rejection set until the complete native
                    // parse/save/restore path has a lossless object representation.
                    // This is a platform limitation, not an invalid duplicate key.
                    guard foundationKeys.insert(key).inserted else {
                        throw BetaError("This macOS version cannot safely preserve distinct Unicode JSON keys. The original file was not changed.")
                    }
                    whitespace()
                    guard index < bytes.count, bytes[index] == 58 else { throw BetaError("Invalid JSON object.") }
                    index += 1
                }
                try value(depth + 1); whitespace()
                guard index < bytes.count else { throw BetaError("Truncated JSON.") }
                let separator = bytes[index]; index += 1
                if separator == end { return }
                guard separator == 44 else { throw BetaError("Invalid JSON separator.") }
            }
        }
        let start = index
        while index < bytes.count && ![9, 10, 13, 32, 44, 93, 125].contains(bytes[index]) { index += 1 }
        guard index > start else { throw BetaError("Invalid JSON token.") }
    }
}
