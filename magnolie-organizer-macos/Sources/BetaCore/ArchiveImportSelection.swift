import Foundation
import CoreFoundation

/// Native picker selection; never construct from a renderer-provided path.
/// The checked payload is not permission to restore or replace a book.
public struct ArchiveImportSelection {
    private let url: URL
    private let original: Data
    public let encrypted: Bool
    public let name: String

    public init(url: URL, read: (URL) throws -> Data) throws {
        guard url.isFileURL, url.host == nil || url.host == "" else {
            throw BetaError("A local selected archive is required.")
        }
        let bytes = try Self.readBounded(url, read: read)
        guard let text = String(data: bytes, encoding: .utf8),
              let root = try? Document.object(text),
              let marker = root["magnolie"] as? String,
              marker == "magnolie-gesamtarchiv" || marker == "magnolie-verschluesselt" else {
            throw BetaError("The selected file is not a complete archive.")
        }
        self.url = url
        original = bytes
        encrypted = marker == "magnolie-verschluesselt"
        name = url.lastPathComponent
    }

    private static func readBounded(_ url: URL, read: (URL) throws -> Data) throws -> Data {
        guard let data = try? read(url), !data.isEmpty, data.count <= FileImportProtocol.maximumInputBytes else {
            throw BetaError("The selected archive is unavailable or exceeds the import limit.")
        }
        return data
    }

    private func confirm(read: (URL) throws -> Data) throws {
        guard try Self.readBounded(url, read: read) == original else {
            throw BetaError("The selected archive changed. Select it again.")
        }
    }

    /// Dispatch solely from the held clear bytes, not the outer envelope,
    /// filename, settings, or a failed validation in another hash domain.
    private static func payloadKind(_ payload: Data) throws -> ArchiveImportProtocol.Kind {
        guard !payload.isEmpty, payload.count <= FileImportProtocol.maximumInputBytes,
              let text = String(data: payload, encoding: .utf8),
              let root = try? Document.object(text),
              root["magnolie"] as? String == "magnolie-gesamtarchiv" else {
            throw BetaError("The selected payload is not a complete archive.")
        }
        guard let marker = root["exactBook"] else { return .ordinary }
        guard let flag = marker as? NSNumber, CFGetTypeID(flag) == CFBooleanGetTypeID() else {
            throw BetaError("Invalid complete archive format marker.")
        }
        if !flag.boolValue { return .ordinary }
        guard root["plattform"] as? String == "windows" else {
            throw BetaError("Invalid complete archive format marker.")
        }
        return .exactBook
    }

    public struct Checked {
        public let payload: Data
        public let originalSHA256: String
        public let receipt: ArchiveImportProtocol.Receipt
        fileprivate let selection: ArchiveImportSelection

        internal func confirm(notProfile profile: URL, read: (URL) throws -> Data) throws {
            guard selection.url.standardizedFileURL.resolvingSymlinksInPath() !=
                    profile.standardizedFileURL.resolvingSymlinksInPath() else {
                throw BetaError("Choose a backup or recovery file, not the live profile.")
            }
            try selection.confirm(read: read)
        }

        public func preview() throws -> Preview {
            guard let text = String(data: payload, encoding: .utf8) else {
                throw BetaError("Invalid complete archive encoding.")
            }
            let root = try Document.object(text)
            guard let book = root["daten"] as? [String: Any] else { throw BetaError("The complete archive has no book data.") }
            let names = ["termine", "aufgaben", "kontakte", "notizen", "notizgruppen", "notizbuecher", "jahrestage",
                         "feiertage", "urlaube", "muelltermine", "personen", "schichten", "zyklusmarker", "tagmarken",
                         "papierkorb", "tombstones"]
            let entries = names.reduce(0) { $0 + ((book[$1] as? [Any])?.count ?? 0) }
            var photos = 0, attachments = 0
            func countDataURLs(_ value: Any) {
                if let object = value as? [String: Any] {
                    if (object["foto"] as? String)?.prefix(5).lowercased() == "data:" { photos += 1 }
                    if (object["daten"] as? String)?.prefix(5).lowercased() == "data:" { attachments += 1 }
                    object.values.forEach(countDataURLs)
                } else if let list = value as? [Any] {
                    list.forEach(countDataURLs)
                }
            }
            countDataURLs(book)
            // Metadata outside the data hash is display text only. Bound it and
            // show no control characters or translated placeholder syntax.
            func label(_ name: String, allowed pattern: String) -> String {
                guard let value = root[name] as? String, value.utf8.count <= 64,
                      value.range(of: pattern, options: .regularExpression) != nil else { return "?" }
                return value
            }
            let platform = label("plattform", allowed: #"\A(?:linux|windows)\z"#)
            let version = label("appversion", allowed: #"\A[0-9A-Za-z._+-]+\z"#)
            let created = label("erstellt", allowed: #"\A[0-9T Z:.,+-]+\z"#)
            return Preview(source: platform + " / " + version, created: created, entries: entries,
                           photos: photos, attachments: attachments)
        }
    }

    public struct Preview {
        public let source: String, created: String
        public let entries: Int, photos: Int, attachments: Int
    }

    /// Worker only: use the pinned original bytes, not any later file contents.
    /// Neither a successful AEAD opening nor this receipt authorizes restoration.
    public func check(password: String?, language: String, timeZone: String, homeCountry: String,
                      read: (URL) throws -> Data,
                      run: (ArchiveImportProtocol.Input) throws -> ArchiveImportProtocol.Receipt) throws -> Checked {
        try confirm(read: read)
        let payload: Data
        if encrypted {
            guard let password = password, !password.isEmpty,
                  let text = String(data: original, encoding: .utf8),
                  let opened = try? Encryption.openArchivePayload(text, password: password) else {
                throw BetaError("The complete archive could not be unlocked.")
            }
            payload = opened
        } else {
            guard password == nil else { throw BetaError("Unexpected archive password.") }
            payload = original
        }
        let kind = try Self.payloadKind(payload)
        let input = try ArchiveImportProtocol.Input(bytes: payload, name: name, language: language,
                                                      timeZone: timeZone, homeCountry: homeCountry, kind: kind)
        let receipt = try run(input)
        guard receipt.kind == input.kind, receipt.sourceSHA256 == input.sourceSHA256 else {
            throw BetaError("The complete archive check did not match the selected payload.")
        }
        try confirm(read: read)
        return Checked(payload: payload, originalSHA256: FileImportProtocol.digest(original), receipt: receipt,
                       selection: self)
    }
}
