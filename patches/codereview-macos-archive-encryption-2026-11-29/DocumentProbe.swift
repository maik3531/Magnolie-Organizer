import Foundation
import CoreFoundation
public struct BetaError: LocalizedError {
    public let errorDescription: String?
    public init(_ message: String) { errorDescription = message }
}
struct OpaqueUTF8Identity: Hashable { let bytes: Data; init(_ raw: String) { bytes=Data(raw.utf8) } }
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
