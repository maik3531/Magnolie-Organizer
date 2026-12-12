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
        let predecessor: DAVAcknowledgedFileUpload?
        fileprivate let scope: String

        fileprivate var acknowledgementAccount: String {
            "published.\(scope).\(id.uuidString)"
        }
    }

    private struct Record: Codable, Equatable {
        let format: Int
        let scope: String
        let version: Data
        let stage: UUID
        let predecessor: UUID?
    }

    private struct Acknowledgement: Codable {
        let format: Int
        let scope: String
        let proof: DAVAcknowledgedFileUpload
    }

    private let operations: any DAVKeychainOperations
    private let service: String

    init(operations: any DAVKeychainOperations = SystemDAVKeychainOperations(),
         service: String = "io.gitlab.maik3531.MagnolieOrganizer.macOSBeta.file-dav-upload-names.v1") {
        self.operations = operations
        self.service = service
    }

    func reservation(profile: String, directory: URL, selection: DAVFileUploadSelection, original: DAVFileUploadOriginal,
                     allowCreate: Bool, forReplacement: Bool = false) throws -> Reservation {
        guard !profile.isEmpty, directory.isFileURL, selection.authority.direction.isUpload else {
            throw DAVError.resourceScopeRejected
        }
        try selection.requireCurrentOriginal(original)
        let scope = Self.hash([
            "Magnolie-DAV-upload-name-v1", profile, directory.path, selection.grantID.uuidString,
            selection.authority.direction.rawValue, String(selection.remote.count)
        ] + selection.remote + [original.name]).map { String(format: "%02x", $0) }.joined()
        let version = Self.hash(original.stageVersion)
        let current = try currentRecord(scope: scope)
        let account: String
        let predecessor: DAVAcknowledgedFileUpload?
        if forReplacement {
            guard let current else { throw DAVFileOriginalStageError.held }
            if current.version == version {
                guard let previousID = current.predecessor, let previous = try acknowledged(stage: previousID, scope: scope) else {
                    throw DAVFileOriginalStageError.held
                }
                return Reservation(id: current.stage, newlyReserved: false, predecessor: previous, scope: scope)
            }
            guard let proof = try acknowledged(stage: current.stage, scope: scope) else {
                throw DAVFileOriginalStageError.held
            }
            account = pendingAccount(after: current)
            predecessor = proof
        } else {
            if let current {
                guard current.version == version else { throw DAVFileOriginalStageError.held }
                return Reservation(id: current.stage, newlyReserved: false, predecessor: nil, scope: scope)
            }
            account = scope
            predecessor = nil
        }

        func readSelected() throws -> Record? {
            guard let record = try readRecord(account, scope: scope) else { return nil }
            guard record.predecessor == predecessor?.stageID, record.version == version else {
                throw DAVFileOriginalStageError.held
            }
            return record
        }
        if let record = try readSelected() {
            return Reservation(id: record.stage, newlyReserved: false, predecessor: predecessor, scope: scope)
        }
        guard allowCreate else { throw DAVFileOriginalStageError.held }
        if !forReplacement, try readRecord("pending.\(scope)", scope: scope) != nil {
            throw DAVFileOriginalStageError.held
        }

        let proposed = Record(format: 1, scope: scope, version: version, stage: UUID(), predecessor: predecessor?.stageID)
        let status = try addValue(try JSONEncoder().encode(proposed), account: account,
            label: "Magnolie Organizer WebDAV original upload", revision: forReplacement ? proposed.stage : nil)
        guard let persisted = try readSelected(), status == errSecDuplicateItem || persisted.stage == proposed.stage else {
            throw DAVSyncJournalError.externalChange
        }
        if forReplacement {
            guard try currentRecord(scope: scope) == current else { throw DAVSyncJournalError.externalChange }
        }
        // Only the writer that created the binding can initialize the stage.
        // Reopening never guesses whether a missing stage had sent bytes.
        return Reservation(id: persisted.stage, newlyReserved: status == errSecSuccess, predecessor: predecessor, scope: scope)
    }

    func recordAcknowledged(_ proof: DAVAcknowledgedFileUpload, matching reservation: Reservation) throws {
        guard proof.stageID == reservation.id else { throw DAVSyncJournalError.bindingChanged }
        if let saved = try acknowledged(matching: reservation) {
            guard saved == proof else { throw DAVSyncJournalError.externalChange }
            return
        }
        let record = Acknowledgement(format: 1, scope: reservation.scope, proof: proof)
        let data = try JSONEncoder().encode(record)
        guard data.count <= 16_384 else { throw DAVSyncJournalError.capacity }
        // The acknowledgement cannot replace the reservation. A duplicate
        // write on readback is valid only for the identical prior proof.
        let account = reservation.acknowledgementAccount
        _ = try addValue(data, account: account, label: "Magnolie Organizer WebDAV upload acknowledgement")
        guard try acknowledged(matching: reservation) == proof else { throw DAVSyncJournalError.externalChange }
    }

    func acknowledged(matching reservation: Reservation) throws -> DAVAcknowledgedFileUpload? {
        try acknowledged(stage: reservation.id, scope: reservation.scope)
    }

    func promoteAcknowledgedReplacement(_ proof: DAVAcknowledgedFileUpload, matching reservation: Reservation) throws {
        let scope = reservation.scope
        let account = "current.\(scope)"
        guard let predecessor = reservation.predecessor, proof.stageID == reservation.id,
              OpaqueUTF8Identity(predecessor.finalURL) == OpaqueUTF8Identity(proof.finalURL),
              try acknowledged(matching: reservation) == proof,
              let current = try currentRecord(scope: scope) else { throw DAVSyncJournalError.bindingChanged }

        if current.stage == reservation.id, current.predecessor == predecessor.stageID { return }
        guard current.stage == predecessor.stageID, try acknowledged(stage: current.stage, scope: scope) == predecessor,
              let pending = try readRecord(pendingAccount(after: current), scope: scope), pending.stage == reservation.id,
              pending.predecessor == current.stage else { throw DAVSyncJournalError.bindingChanged }

        let data = try JSONEncoder().encode(pending)
        if current.predecessor == nil {
            _ = try addValue(data, account: account, label: "Magnolie Organizer current WebDAV upload", revision: pending.stage)
        } else {
            var lookup = query(account)
            lookup[kSecAttrGeneric as String] = Data(current.stage.uuidString.utf8)
            let attributes: [String: Any] = [kSecValueData as String: data,
                                            kSecAttrGeneric as String: Data(pending.stage.uuidString.utf8)]
            let status = operations.update(lookup, attributes: attributes)
            guard status == errSecSuccess || status == errSecItemNotFound else { throw DAVSyncJournalError.keychain(status) }
        }
        // The current pointer changes in a single native operation. The old
        // reservation and both acknowledgements remain independently readable.
        guard try currentRecord(scope: scope) == pending else { throw DAVSyncJournalError.externalChange }
    }

    private func pendingAccount(after current: Record) -> String {
        // Keep the first pending record written by older sources readable.
        let base = "pending.\(current.scope)"
        guard current.predecessor != nil else { return base }
        return "\(base).\(current.stage.uuidString)"
    }

    private func currentRecord(scope: String) throws -> Record? {
        if let promoted = try readRecord("current.\(scope)", scope: scope) {
            guard promoted.predecessor != nil, try acknowledged(stage: promoted.stage, scope: scope) != nil else {
                throw DAVSyncJournalError.corrupt
            }
            return promoted
        }
        let initial = try readRecord(scope, scope: scope)
        guard initial?.predecessor == nil else { throw DAVSyncJournalError.corrupt }
        return initial
    }

    private func readRecord(_ account: String, scope: String) throws -> Record? {
        guard let data = try readValue(account, limit: 512) else { return nil }
        guard let record = try? JSONDecoder().decode(Record.self, from: data),
              record.format == 1, record.scope == scope, record.version.count == 32 else { throw DAVSyncJournalError.corrupt }
        if record.predecessor != nil {
            guard try readValue(account, limit: 512, revision: record.stage) == data else { throw DAVSyncJournalError.externalChange }
        }
        return record
    }

    private func acknowledged(stage: UUID, scope: String) throws -> DAVAcknowledgedFileUpload? {
        let reservation = Reservation(id: stage, newlyReserved: false, predecessor: nil, scope: scope)
        guard let data = try readValue(reservation.acknowledgementAccount, limit: 16_384) else { return nil }
        guard let record = try? JSONDecoder().decode(Acknowledgement.self, from: data),
              record.format == 1, record.scope == scope, record.proof.stageID == stage,
              record.proof.bytes >= 0, record.proof.sha256.range(of: "^[a-f0-9]{64}$", options: .regularExpression) != nil,
              DAVClient.strongFileTag(record.proof.strongETag) != nil else { throw DAVSyncJournalError.corrupt }
        return record.proof
    }

    private func query(_ account: String) -> [String: Any] {
        [kSecClass as String: kSecClassGenericPassword,
         kSecAttrService as String: service, kSecAttrAccount as String: account,
         kSecAttrSynchronizable as String: false, kSecUseAuthenticationUI as String: kSecUseAuthenticationUIFail]
    }

    private func readValue(_ account: String, limit: Int, revision: UUID? = nil) throws -> Data? {
        var lookup = query(account)
        if let revision { lookup[kSecAttrGeneric as String] = Data(revision.uuidString.utf8) }
        lookup[kSecReturnData as String] = true
        lookup[kSecMatchLimit as String] = kSecMatchLimitOne
        let (status, data) = operations.copy(lookup)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess else { throw DAVSyncJournalError.keychain(status) }
        guard let data, data.count <= limit else { throw DAVSyncJournalError.corrupt }
        return data
    }

    private func addValue(_ data: Data, account: String, label: String, revision: UUID? = nil) throws -> OSStatus {
        var attributes = query(account)
        attributes[kSecValueData as String] = data
        attributes[kSecAttrLabel as String] = label
        if let revision { attributes[kSecAttrGeneric as String] = Data(revision.uuidString.utf8) }
        let status = operations.add(attributes)
        guard status == errSecSuccess || status == errSecDuplicateItem else { throw DAVSyncJournalError.keychain(status) }
        return status
    }

    private static func hash(_ fields: [String]) -> Data {
        Data(SHA256.hash(data: OpaqueUTF8Identity(parts: fields).bytes))
    }
}
