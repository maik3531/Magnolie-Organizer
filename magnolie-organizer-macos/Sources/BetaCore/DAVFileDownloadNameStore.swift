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
        let scope = try scope(of: name)
        return try read(scope, account: "current." + scope) ?? read(scope)
    }

    func promote(_ proof: DAVAcknowledgedFileDownload, replacing previous: DAVAcknowledgedFileDownload, name: Name) throws {
        let scope = try scope(of: name)
        let account = "current." + scope
        let current = try read(scope, account: account)
        if current == proof { return }
        guard proof.stageID != previous.stageID, OpaqueUTF8Identity(proof.href) == OpaqueUTF8Identity(previous.href),
              try (current ?? read(scope)) == previous else { throw DAVSyncJournalError.bindingChanged }
        let data = try JSONEncoder().encode(Record(format: 1, scope: scope, proof: proof))
        guard data.count <= 16_384 else { throw DAVSyncJournalError.capacity }
        let newRevision = Data(proof.stageID.uuidString.utf8)
        if current == nil {
            var attributes = query(account)
            attributes[kSecValueData as String] = data
            attributes[kSecAttrGeneric as String] = newRevision
            attributes[kSecAttrLabel as String] = "Magnolie Organizer current WebDAV download"
            let status = operations.add(attributes)
            guard status == errSecSuccess || status == errSecDuplicateItem else { throw DAVSyncJournalError.keychain(status) }
        } else {
            var lookup = query(account)
            lookup[kSecAttrGeneric as String] = Data(previous.stageID.uuidString.utf8)
            let attributes: [String: Any] = [kSecValueData as String: data, kSecAttrGeneric as String: newRevision]
            let status = operations.update(lookup, attributes: attributes)
            guard status == errSecSuccess || status == errSecItemNotFound else { throw DAVSyncJournalError.keychain(status) }
        }
        guard try read(scope, account: account) == proof else { throw DAVSyncJournalError.externalChange }
    }

    private func read(_ scope: String, account: String? = nil) throws -> DAVAcknowledgedFileDownload? {
        var lookup = query(account ?? scope)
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
