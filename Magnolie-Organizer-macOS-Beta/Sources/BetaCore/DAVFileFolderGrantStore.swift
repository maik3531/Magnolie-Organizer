import CryptoKit
import Foundation
import Security

public enum DAVFileFolderGrantError: Error, Equatable {
    case staleEditor, corruptRecord, readbackMismatch, keychain(OSStatus)
}

public struct DAVFileFolderGrantStatus: Equatable, Sendable {
    public let revision: UUID?
    public let configured: Bool
    public let folderAvailable: Bool
    public let applyDeletions: Bool
    internal let grantID: UUID?
    public let remoteComponents: [String]?
    internal let localFolder: DAVFileLocalFolder?
}

internal struct DAVFileFolderAccount {
    let identity: String
    let credential: DAVStoredCredential
}

/// One private, non-synchronizing Keychain item per profile and typed direction.
/// The generic attribute carries the current revision for a conditional update.
public final class DAVFileFolderGrantStore: @unchecked Sendable {
    private struct Grant: Codable {
        let id: UUID
        let binding: Data
        let remote: [String]
        let local: DAVFileLocalFolder
        var applyDeletions: Bool?
    }

    private struct Record: Codable {
        let format: Int
        let slot: String
        let revision: UUID
        let key: Data
        let grant: Grant?
    }

    private let operations: any DAVKeychainOperations
    private let service: String
    private let lock = NSLock()
    private static let maximumRecordBytes = 64 * 1024

    public convenience init() {
        self.init(operations: SystemDAVKeychainOperations(),
                  service: "io.gitlab.maik3531.MagnolieOrganizer.macOSBeta.file-dav-folders.v1")
    }

    internal init(operations: any DAVKeychainOperations, service: String) {
        self.operations = operations
        self.service = service
    }

    internal static func identity(namespace: String, direction: DAVFileFolderDirection) -> String {
        let material = OpaqueUTF8Identity(parts: ["Magnolie-file-DAV-folder-v1", namespace, direction.rawValue]).bytes
        return SHA256.hash(data: material).map { String(format: "%02x", $0) }.joined()
    }

    private func query(_ slot: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: service, kSecAttrAccount as String: slot,
         kSecAttrSynchronizable as String: false, kSecUseAuthenticationUI as String: kSecUseAuthenticationUIFail]
    }

    private func readBytes(_ slot: String, revision: UUID? = nil) throws -> Data? {
        var lookup = query(slot)
        lookup[kSecReturnData as String] = true
        lookup[kSecMatchLimit as String] = kSecMatchLimitOne
        if let revision { lookup[kSecAttrGeneric as String] = Data(revision.uuidString.utf8) }
        let (result, data) = operations.copy(lookup)
        if result == errSecItemNotFound { return nil }
        guard result == errSecSuccess else { throw DAVFileFolderGrantError.keychain(result) }
        guard let data, data.count <= Self.maximumRecordBytes else { throw DAVFileFolderGrantError.corruptRecord }
        return data
    }

    private func read(_ slot: String, direction: DAVFileFolderDirection) throws -> Record? {
        guard let data = try readBytes(slot) else { return nil }
        guard let record = try? JSONDecoder().decode(Record.self, from: data),
              record.format == 1, record.slot == slot, record.key.count == 32,
              try readBytes(slot, revision: record.revision) == data else {
            throw DAVFileFolderGrantError.corruptRecord
        }
        if let grant = record.grant {
            guard grant.binding.count == 32, grant.local.direction == direction else { throw DAVFileFolderGrantError.corruptRecord }
        }
        return record
    }

    private func expected(_ revision: UUID?, in slot: String, direction: DAVFileFolderDirection) throws -> Record? {
        let current = try read(slot, direction: direction)
        guard current?.revision == revision else { throw DAVFileFolderGrantError.staleEditor }
        return current
    }

    private func binding(_ account: DAVFileFolderAccount, slot: String, key: Data) -> Data {
        let material = OpaqueUTF8Identity(parts: ["Magnolie-file-DAV-folder-credential-v2", slot, account.identity,
                                                account.credential.generation?.uuidString ?? "", account.credential.secret]).bytes
        return Data(HMAC<SHA256>.authenticationCode(for: material, using: SymmetricKey(data: key)))
    }

    private func write(_ record: Record, replacing old: Record?) throws {
        let data = try JSONEncoder().encode(record)
        guard data.count <= Self.maximumRecordBytes else { throw DAVFileFolderGrantError.corruptRecord }
        let value: [String: Any] = [kSecValueData as String: data,
                                    kSecAttrGeneric as String: Data(record.revision.uuidString.utf8)]
        var lookup = query(record.slot)
        let result: OSStatus
        if let old {
            lookup[kSecAttrGeneric as String] = Data(old.revision.uuidString.utf8)
            result = operations.update(lookup, attributes: value)
        } else {
            lookup.merge(value) { _, value in value }
            lookup[kSecAttrLabel as String] = "Magnolie Organizer file WebDAV folder"
            result = operations.add(lookup)
        }
        if result == errSecItemNotFound || result == errSecDuplicateItem { throw DAVFileFolderGrantError.staleEditor }
        guard result == errSecSuccess else { throw DAVFileFolderGrantError.keychain(result) }
        guard try readBytes(record.slot, revision: record.revision) == data else { throw DAVFileFolderGrantError.readbackMismatch }
    }

    internal func status(namespace: String, direction: DAVFileFolderDirection,
                         account: DAVFileFolderAccount?) throws -> DAVFileFolderGrantStatus {
        lock.lock(); defer { lock.unlock() }
        let slot = Self.identity(namespace: namespace, direction: direction)
        let record = try read(slot, direction: direction)
        guard let record, let grant = record.grant, let account,
              binding(account, slot: slot, key: record.key) == grant.binding else {
            return DAVFileFolderGrantStatus(revision: record?.revision, configured: false, folderAvailable: false, applyDeletions: false,
                                            grantID: nil, remoteComponents: nil, localFolder: nil)
        }
        let available = (try? grant.local.validate()) != nil
        return DAVFileFolderGrantStatus(revision: record.revision, configured: true, folderAvailable: available,
                                         applyDeletions: grant.applyDeletions == true, grantID: grant.id,
                                        remoteComponents: grant.remote, localFolder: grant.local)
    }

    internal func requireEditor(namespace: String, direction: DAVFileFolderDirection, revision: UUID?) throws {
        lock.lock(); defer { lock.unlock() }
        _ = try expected(revision, in: Self.identity(namespace: namespace, direction: direction), direction: direction)
    }

    internal func save(_ selection: DAVFileFolderSelection, namespace: String,
                       account: DAVFileFolderAccount, expectedRevision: UUID?) throws -> DAVFileFolderGrantStatus {
        lock.lock(); defer { lock.unlock() }
        let direction = selection.direction
        let slot = Self.identity(namespace: namespace, direction: direction)
        let old = try expected(expectedRevision, in: slot, direction: direction)
        try selection.localFolder.validate()
        let key = old?.key ?? SymmetricKey(size: .bits256).withUnsafeBytes { Data($0) }
        let tag = binding(account, slot: slot, key: key)
        if let old, let grant = old.grant, grant.binding == tag, grant.local == selection.localFolder,
           OpaqueUTF8Identity(parts: grant.remote) == OpaqueUTF8Identity(parts: selection.remoteComponents) {
            return DAVFileFolderGrantStatus(revision: old.revision, configured: true, folderAvailable: true,
                                             applyDeletions: grant.applyDeletions == true, grantID: grant.id,
                                            remoteComponents: grant.remote, localFolder: grant.local)
        }
        let grant = Grant(id: UUID(), binding: tag, remote: selection.remoteComponents, local: selection.localFolder, applyDeletions: nil)
        let record = Record(format: 1, slot: slot, revision: UUID(), key: key, grant: grant)
        try write(record, replacing: old)
        let available = (try? selection.localFolder.validate()) != nil
        return DAVFileFolderGrantStatus(revision: record.revision, configured: true, folderAvailable: available, applyDeletions: false, grantID: grant.id,
                                        remoteComponents: grant.remote, localFolder: grant.local)
    }

    internal func setApplyDeletions(_ enabled: Bool, namespace: String, direction: DAVFileFolderDirection,
                                    account: DAVFileFolderAccount, expectedRevision: UUID) throws -> DAVFileFolderGrantStatus {
        lock.lock(); defer { lock.unlock() }
        let slot = Self.identity(namespace: namespace, direction: direction)
        guard let old = try expected(expectedRevision, in: slot, direction: direction), var grant = old.grant,
              grant.binding == binding(account, slot: slot, key: old.key) else { throw DAVFileFolderGrantError.staleEditor }
        if enabled { try grant.local.validate() }
        let record: Record
        if (grant.applyDeletions == true) == enabled {
            record = old
        } else {
            grant.applyDeletions = enabled
            record = Record(format: 1, slot: old.slot, revision: UUID(), key: old.key, grant: grant)
            try write(record, replacing: old)
        }
        let available = (try? grant.local.validate()) != nil
        return DAVFileFolderGrantStatus(revision: record.revision, configured: true, folderAvailable: available, applyDeletions: enabled,
            grantID: grant.id, remoteComponents: grant.remote, localFolder: grant.local)
    }

    internal func revoke(namespace: String, direction: DAVFileFolderDirection, expectedRevision: UUID) throws -> DAVFileFolderGrantStatus {
        lock.lock(); defer { lock.unlock() }
        let slot = Self.identity(namespace: namespace, direction: direction)
        guard let old = try expected(expectedRevision, in: slot, direction: direction) else { throw DAVFileFolderGrantError.staleEditor }
        guard old.grant != nil else {
            return DAVFileFolderGrantStatus(revision: old.revision, configured: false, folderAvailable: false, applyDeletions: false,
                                             grantID: nil, remoteComponents: nil, localFolder: nil)
        }
        let removed = Record(format: 1, slot: slot, revision: UUID(), key: old.key, grant: nil)
        try write(removed, replacing: old)
        return DAVFileFolderGrantStatus(revision: removed.revision, configured: false, folderAvailable: false, applyDeletions: false,
                                         grantID: nil, remoteComponents: nil, localFolder: nil)
    }
}
