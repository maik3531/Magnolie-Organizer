import CryptoKit
import Foundation
import Security

internal struct DAVFileNamedUploadStage: Equatable, Sendable {
    let id: UUID
    let receipt: DAVFileOriginalRead
}

internal final class DAVFileUploadNameStore {
    internal struct Reservation {
        let id: UUID
        let newlyReserved: Bool
    }

    private struct Record: Codable {
        let format: Int
        let scope: String
        let version: Data
        let stage: UUID
    }

    private let operations: any DAVKeychainOperations
    private let service: String

    init(operations: any DAVKeychainOperations = SystemDAVKeychainOperations(),
         service: String = "io.gitlab.maik3531.MagnolieOrganizer.macOSBeta.file-dav-upload-names.v1") {
        self.operations = operations
        self.service = service
    }

    func reservation(profile: String, directory: URL, selection: DAVFileUploadSelection, original: DAVFileUploadOriginal,
                     allowCreate: Bool) throws -> Reservation {
        guard !profile.isEmpty, directory.isFileURL, selection.authority.direction.isUpload else {
            throw DAVError.resourceScopeRejected
        }
        try selection.requireCurrentOriginal(original)
        let scope = Self.hash([
            "Magnolie-DAV-upload-name-v1", profile, directory.path, selection.grantID.uuidString,
            selection.authority.direction.rawValue, String(selection.remote.count)
        ] + selection.remote + [original.name]).map { String(format: "%02x", $0) }.joined()
        let version = Self.hash(original.stageVersion)
        let query: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service, kSecAttrAccount as String: scope,
            kSecAttrSynchronizable as String: false, kSecUseAuthenticationUI as String: kSecUseAuthenticationUIFail
        ]
        func read() throws -> Record? {
            var lookup = query
            lookup[kSecReturnData as String] = true
            lookup[kSecMatchLimit as String] = kSecMatchLimitOne
            let (status, data) = operations.copy(lookup)
            if status == errSecItemNotFound { return nil }
            guard status == errSecSuccess else { throw DAVSyncJournalError.keychain(status) }
            guard let data, data.count <= 512,
                  let record = try? JSONDecoder().decode(Record.self, from: data),
                  record.format == 1, record.scope == scope, record.version.count == 32 else {
                throw DAVSyncJournalError.corrupt
            }
            guard record.version == version else { throw DAVFileOriginalStageError.held }
            return record
        }
        if let record = try read() { return Reservation(id: record.stage, newlyReserved: false) }
        guard allowCreate else { throw DAVFileOriginalStageError.held }

        let proposed = Record(format: 1, scope: scope, version: version, stage: UUID())
        var attributes = query
        attributes[kSecValueData as String] = try JSONEncoder().encode(proposed)
        attributes[kSecAttrLabel as String] = "Magnolie Organizer WebDAV original upload"
        let status = operations.add(attributes)
        guard status == errSecSuccess || status == errSecDuplicateItem else { throw DAVSyncJournalError.keychain(status) }
        guard let persisted = try read(), status == errSecDuplicateItem || persisted.stage == proposed.stage else {
            throw DAVSyncJournalError.externalChange
        }
        // Only the writer that created the binding can initialize the stage.
        // Reopening never guesses whether a missing stage had sent bytes.
        return Reservation(id: persisted.stage, newlyReserved: status == errSecSuccess)
    }

    private static func hash(_ fields: [String]) -> Data {
        Data(SHA256.hash(data: OpaqueUTF8Identity(parts: fields).bytes))
    }
}
