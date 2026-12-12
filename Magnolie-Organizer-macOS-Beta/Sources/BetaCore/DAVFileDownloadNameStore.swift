import CryptoKit
import Foundation
import Security

internal struct DAVAcknowledgedFileDownload: Codable, Equatable {
    let stageID: UUID
    let href: String
    let strongETag: String?
    let bytes: Int64
    let sha256: String
    let target: DAVFileOriginalTargetWitness

    static func == (left: Self, right: Self) -> Bool {
        left.stageID == right.stageID && left.bytes == right.bytes && left.sha256 == right.sha256 && left.target == right.target &&
            OpaqueUTF8Identity(left.href) == OpaqueUTF8Identity(right.href) &&
            left.strongETag.map { OpaqueUTF8Identity($0) } == right.strongETag.map { OpaqueUTF8Identity($0) }
    }
}

/// Only a native, confirmed publication can claim the first version of a download name.
internal final class DAVFileDownloadNameStore {
    struct Name {
        let profile: String
        let directory: URL
        let grantID: UUID
        let direction: DAVFileFolderDirection
        let leaf: String
    }

    private struct Record: Codable {
        let format: Int
        let scope: String
        let proof: DAVAcknowledgedFileDownload
    }

    private let operations: any DAVKeychainOperations
    private let service: String

    init(operations: any DAVKeychainOperations = SystemDAVKeychainOperations(),
         service: String = "io.gitlab.maik3531.MagnolieOrganizer.macOSBeta.file-dav-download-names.v1") {
        self.operations = operations
        self.service = service
    }

    func recordFirst(_ proof: DAVAcknowledgedFileDownload, name: Name) throws {
        let scope = try scope(of: name)
        if try read(scope) != nil { return }
        let data = try JSONEncoder().encode(Record(format: 1, scope: scope, proof: proof))
        guard data.count <= 16_384 else { throw DAVSyncJournalError.capacity }
        var attributes = query(scope)
        attributes[kSecValueData as String] = data
        attributes[kSecAttrLabel as String] = "Magnolie Organizer published WebDAV download"
        let result = operations.add(attributes)
        guard result == errSecSuccess || result == errSecDuplicateItem else { throw DAVSyncJournalError.keychain(result) }
        guard let saved = try read(scope), result == errSecDuplicateItem || saved == proof else {
            throw DAVSyncJournalError.externalChange
        }
    }

    func acknowledged(name: Name) throws -> DAVAcknowledgedFileDownload? {
        try read(scope(of: name))
    }

    private func read(_ scope: String) throws -> DAVAcknowledgedFileDownload? {
        var lookup = query(scope)
        lookup[kSecReturnData as String] = true
        lookup[kSecMatchLimit as String] = kSecMatchLimitOne
        let (status, data) = operations.copy(lookup)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess else { throw DAVSyncJournalError.keychain(status) }
        guard let data, data.count <= 16_384, let record = try? JSONDecoder().decode(Record.self, from: data),
              record.format == 1, record.scope == scope, record.proof.bytes >= 0, record.proof.target.bytes == record.proof.bytes,
              record.proof.sha256.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil,
              record.proof.strongETag == nil || DAVClient.strongFileTag(record.proof.strongETag) != nil else {
            throw DAVSyncJournalError.corrupt
        }
        return record.proof
    }

    private func scope(of name: Name) throws -> String {
        guard !name.profile.isEmpty, name.directory.isFileURL, !name.direction.isUpload, !name.leaf.isEmpty else {
            throw DAVError.resourceScopeRejected
        }
        let identity = OpaqueUTF8Identity(parts: ["Magnolie-DAV-download-name-v1", name.profile, name.directory.path,
            name.grantID.uuidString, name.direction.rawValue, name.leaf])
        return SHA256.hash(data: identity.bytes).map { String(format: "%02x", $0) }.joined()
    }

    private func query(_ scope: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service, kSecAttrAccount as String: scope,
         kSecAttrSynchronizable as String: false, kSecUseAuthenticationUI as String: kSecUseAuthenticationUIFail]
    }
}
