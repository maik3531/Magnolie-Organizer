import Foundation
import CoreFoundation

/// #785: native-only validation of the original complete archive payload.
/// This receipt is not a restore authorization or a classic import result.
public enum ArchiveImportProtocol {
    public enum Kind: String {
        case ordinary = "archive_payload"
        case exactBook = "archive_exact_book"
    }
    public static let format = Kind.ordinary.rawValue
    public static let maximumReceiptBytes = 32 * 1024

    public struct Input {
        public let bytes: Data, header: Data
        public let name: String, sourceSHA256: String
        public let kind: Kind

        public init(bytes: Data, name: String, language: String, timeZone: String, homeCountry: String, kind: Kind = .ordinary) throws {
            guard !bytes.isEmpty, bytes.count <= FileImportProtocol.maximumInputBytes,
                  !name.isEmpty, name.utf8.count <= 1024, name != ".", name != "..",
                  !name.contains("/"), !name.contains("\\"),
                  name.unicodeScalars.allSatisfy({ $0.value >= 32 && $0.value != 127 }),
                  language.utf8.count <= 64,
                  language.range(of: #"\A[a-z]{2,3}(?:-[a-z0-9]{2,8})*\z"#, options: .regularExpression) != nil,
                  !timeZone.isEmpty, timeZone.utf8.count <= 128,
                  homeCountry.range(of: #"\A[A-Z]{2}\z"#, options: .regularExpression) != nil else {
                throw BetaError("Invalid complete archive request.")
            }
            self.bytes = bytes; self.name = name; self.kind = kind
            sourceSHA256 = FileImportProtocol.digest(bytes)
            let fields: [String: Any] = ["schema": 1, "format": kind.rawValue, "name": name,
                "language": language, "timeZone": timeZone, "homeCountry": homeCountry,
                "byteLength": bytes.count, "sha256": sourceSHA256]
            var encoded = try JSONSerialization.data(withJSONObject: fields, options: [.sortedKeys])
            encoded.append(10)
            guard encoded.count <= FileImportProtocol.maximumHeaderBytes else {
                throw BetaError("Complete archive header is too large.")
            }
            header = encoded
        }
    }

    public struct Receipt {
        public let sourceSHA256: String, parserManifestSHA256: String, archiveSHA256: String
        public let version: Int, dataSchema: Int
        public let kind: Kind

        init(sourceSHA256: String, parserManifestSHA256: String, archiveSHA256: String,
             version: Int, dataSchema: Int, kind: Kind = .ordinary) {
            self.sourceSHA256 = sourceSHA256; self.parserManifestSHA256 = parserManifestSHA256
            self.archiveSHA256 = archiveSHA256; self.version = version; self.dataSchema = dataSchema
            self.kind = kind
        }
    }

    private static func hash(_ value: Any?) -> String? {
        guard let value = value as? String, value.utf8.count == 64,
              value.utf8.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) }) else { return nil }
        return value
    }

    private static func integer(_ value: Any?, allowed: ClosedRange<Int>) -> Int? {
        guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID(),
              let exact = allowed.first(where: { number.doubleValue == Double($0) }) else { return nil }
        return exact
    }

    /// Both capability markers are exact integers, not JSON booleans.
    public static func supports(_ kind: Kind, manifest: [String: Any]) -> Bool {
        guard integer(manifest["archivePayloadProtocol"], allowed: 1...1) != nil else { return false }
        if kind == .exactBook {
            return integer(manifest["archiveExactBookProtocol"], allowed: 1...1) != nil
        }
        return true
    }

    public static func response(_ bytes: Data, input: Input, manifestSHA256: String) throws -> Receipt {
        // The helper emits one compact JSON line. Reject partial/multiple frames
        // and bound the small receipt independently of classic merge responses.
        guard !bytes.isEmpty, bytes.count <= maximumReceiptBytes, bytes.last == 10,
              !bytes.dropLast().contains(10), hash(manifestSHA256) != nil,
              let text = String(data: bytes, encoding: .utf8) else {
            throw BetaError("The complete archive helper returned an invalid response.")
        }
        let value: [String: Any]
        do { value = try Document.object(text) }
        catch { throw BetaError("The complete archive helper returned an invalid response.") }
        // Never surface helper-provided error strings or partial archive data.
        guard integer(value["schema"], allowed: 1...1) != nil,
              let ok = value["ok"] as? NSNumber, CFGetTypeID(ok) == CFBooleanGetTypeID(), ok.boolValue,
              Set(value.keys) == Set(["schema", "ok", "format", "name", "sourceSHA256", "parserManifestSHA256", "archive"]),
              value["format"] as? String == input.kind.rawValue,
              let name = value["name"] as? String, name.utf8.elementsEqual(input.name.utf8),
              hash(value["sourceSHA256"]) == input.sourceSHA256,
              hash(value["parserManifestSHA256"]) == manifestSHA256,
              let archive = value["archive"] as? [String: Any],
              Set(archive.keys) == Set(["fassung", "datenschema", "sha256"]),
              let version = integer(archive["fassung"], allowed: 1...1),
              let dataSchema = integer(archive["datenschema"], allowed: 1...3),
              let archiveHash = hash(archive["sha256"]) else {
            throw BetaError("The complete archive is invalid, unsupported or does not match the selected payload.")
        }
        return Receipt(sourceSHA256: input.sourceSHA256, parserManifestSHA256: manifestSHA256,
                       archiveSHA256: archiveHash, version: version, dataSchema: dataSchema, kind: input.kind)
    }
}
