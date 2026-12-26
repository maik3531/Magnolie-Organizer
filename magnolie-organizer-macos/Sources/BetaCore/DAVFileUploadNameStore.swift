import CryptoKit
import Foundation
import Security

internal struct DAVFileNamedUploadStage: Equatable, Sendable {
    let id: UUID
    let receipt: DAVFileOriginalRead
}

internal enum DAVFileUploadMode: Equatable {
    case newName, replace, recreate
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

    internal enum DeletionPhase: String, Codable, Equatable, Sendable {
        case attempting
        case acknowledged
        case absentWithoutAcknowledgement
        case confirmed
    }

    internal struct Deletion {
        let proof: DAVAcknowledgedFileUpload
        let phase: DeletionPhase?
        fileprivate let scope: String
        fileprivate let recordID: UUID?
    }

    private struct Record: Codable, Equatable {
        let format: Int
        let scope: String
        let version: Data
        let stage: UUID
        let predecessor: UUID?
        var deletion: DeletionPhase? = nil
        var deletionRevision: UUID? = nil
        var recreated: Bool? = nil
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

    func automaticMode(profile: String, directory: URL, selection: DAVFileUploadSelection, original: DAVFileUploadOriginal,
                       applyDeletions: Bool) throws -> DAVFileUploadMode {
        guard !profile.isEmpty, directory.isFileURL, selection.authority.direction.isUpload else {
            throw DAVError.resourceScopeRejected
        }
        try selection.requireCurrentOriginal(original)
        let scope = Self.scope(profile: profile, directory: directory, selection: selection, name: original.name)
        guard let current = try currentRecord(scope: scope) else { return .newName }
        let proof = try acknowledged(stage: current.stage, scope: scope)
        if try readRecord(pendingAccount(after: current), scope: scope)?.deletion != nil {
            guard applyDeletions, proof != nil, try deletionRecord(after: current)?.deletion == .confirmed else {
                throw DAVFileOriginalStageError.held
            }
            return .recreate
        }
        guard current.version != Self.hash(original.stageVersion) else { return .newName }
        guard let proof else { throw DAVFileOriginalStageError.held }
        try DAVClient.requireTaggedFileUploadETag(proof.strongETag)
        return .replace
    }

    func reservation(profile: String, directory: URL, selection: DAVFileUploadSelection, original: DAVFileUploadOriginal,
                     allowCreate: Bool, mode: DAVFileUploadMode = .newName) throws -> Reservation {
        guard !profile.isEmpty, directory.isFileURL, selection.authority.direction.isUpload else {
            throw DAVError.resourceScopeRejected
        }
        try selection.requireCurrentOriginal(original)
        let scope = Self.scope(profile: profile, directory: directory, selection: selection, name: original.name)
        let version = Self.hash(original.stageVersion)
        let current = try currentRecord(scope: scope)
        let account: String
        let predecessor: DAVAcknowledgedFileUpload?
        let recreating = mode == .recreate
        if mode != .newName {
            guard let current else { throw DAVFileOriginalStageError.held }
            let removal = try (recreating ? deletionRecord(after: current) : nil)
            if let removal, removal.deletion != .confirmed { throw DAVFileOriginalStageError.held }
            let recreationAllowed = removal?.deletion == .confirmed
            if current.version == version, !recreationAllowed {
                guard (current.recreated == true) == recreating else { throw DAVFileOriginalStageError.held }
                guard let previousID = current.predecessor, let previous = try acknowledged(stage: previousID, scope: scope) else {
                    throw DAVFileOriginalStageError.held
                }
                return Reservation(id: current.stage, newlyReserved: false, predecessor: previous, scope: scope)
            }
            if recreating, !recreationAllowed { throw DAVFileOriginalStageError.held }
            guard let proof = try acknowledged(stage: current.stage, scope: scope) else {
                throw DAVFileOriginalStageError.held
            }
            account = pendingAccount(after: current, recreating: recreating)
            predecessor = proof
        } else {
            if let current {
                guard current.version == version else { throw DAVFileOriginalStageError.held }
                if try readRecord(pendingAccount(after: current), scope: scope)?.deletion != nil {
                    throw DAVFileOriginalStageError.held
                }
                return Reservation(id: current.stage, newlyReserved: false, predecessor: nil, scope: scope)
            }
            account = scope
            predecessor = nil
        }

        func readSelected() throws -> Record? {
            guard let record = try readRecord(account, scope: scope) else { return nil }
            guard record.predecessor == predecessor?.stageID, record.version == version, record.deletion == nil,
                  (record.recreated == true) == recreating else {
                throw DAVFileOriginalStageError.held
            }
            return record
        }
        if let record = try readSelected() {
            return Reservation(id: record.stage, newlyReserved: false, predecessor: predecessor, scope: scope)
        }
        guard allowCreate else { throw DAVFileOriginalStageError.held }
        if mode == .newName, try readRecord("pending.\(scope)", scope: scope) != nil {
            throw DAVFileOriginalStageError.held
        }

        let proposed = Record(format: 1, scope: scope, version: version, stage: UUID(), predecessor: predecessor?.stageID,
                              recreated: recreating ? true : nil)
        let status = try addValue(try JSONEncoder().encode(proposed), account: account,
            label: "Magnolie Organizer WebDAV original upload", revision: mode == .newName ? nil : proposed.stage)
        guard let persisted = try readSelected(), status == errSecDuplicateItem || persisted.stage == proposed.stage else {
            throw DAVSyncJournalError.externalChange
        }
        if mode != .newName {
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

    func promoteAcknowledgedUpload(_ proof: DAVAcknowledgedFileUpload, matching reservation: Reservation, mode: DAVFileUploadMode) throws {
        let scope = reservation.scope
        let account = "current.\(scope)"
        let recreating = mode == .recreate
        guard mode != .newName, let predecessor = reservation.predecessor, proof.stageID == reservation.id,
              OpaqueUTF8Identity(predecessor.finalURL) == OpaqueUTF8Identity(proof.finalURL),
              try acknowledged(matching: reservation) == proof,
              let current = try currentRecord(scope: scope) else { throw DAVSyncJournalError.bindingChanged }

        if current.stage == reservation.id, current.predecessor == predecessor.stageID, (current.recreated == true) == recreating { return }
        if recreating {
            guard try deletionRecord(after: current)?.deletion == .confirmed else { throw DAVSyncJournalError.bindingChanged }
        }
        guard current.stage == predecessor.stageID, try acknowledged(stage: current.stage, scope: scope) == predecessor,
              let pending = try readRecord(pendingAccount(after: current, recreating: recreating), scope: scope), pending.stage == reservation.id,
              pending.predecessor == current.stage, pending.deletion == nil,
              (pending.recreated == true) == recreating else { throw DAVSyncJournalError.bindingChanged }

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

    func deletion(profile: String, directory: URL, selection: DAVFileUploadSelection, name: String) throws -> Deletion {
        guard !profile.isEmpty, directory.isFileURL, selection.authority.direction.isUpload else { throw DAVError.resourceScopeRejected }
        let scope = Self.scope(profile: profile, directory: directory, selection: selection, name: name)
        guard let current = try currentRecord(scope: scope),
              let proof = try acknowledged(stage: current.stage, scope: scope), let witness = proof.localOriginal,
              witness.grantID == selection.grantID, OpaqueUTF8Identity(witness.name) == OpaqueUTF8Identity(name) else {
            throw DAVFileOriginalStageError.held
        }
        let pending = try deletionRecord(after: current)
        return Deletion(proof: proof, phase: pending?.deletion, scope: scope, recordID: pending?.stage)
    }

    func beginDeletion(_ deletion: Deletion) throws -> (operation: Deletion, newlyStarted: Bool) {
        let current = try deletionCurrent(deletion)
        if let saved = try deletionRecord(after: current) {
            return (Deletion(proof: deletion.proof, phase: saved.deletion, scope: deletion.scope, recordID: saved.stage), false)
        }
        guard deletion.phase == nil else { throw DAVSyncJournalError.externalChange }

        let id = UUID()
        let record = Record(format: 1, scope: deletion.scope, version: current.version, stage: id, predecessor: current.stage,
                            deletion: .attempting, deletionRevision: id)
        let status = try addValue(try JSONEncoder().encode(record), account: pendingAccount(after: current),
            label: "Magnolie Organizer WebDAV deletion attempt", revision: id)
        let readBackCurrent = try deletionCurrent(deletion)
        guard let saved = try deletionRecord(after: readBackCurrent),
              status == errSecDuplicateItem || saved == record else { throw DAVSyncJournalError.externalChange }
        return (Deletion(proof: deletion.proof, phase: saved.deletion, scope: deletion.scope, recordID: saved.stage), status == errSecSuccess)
    }

    func acknowledgeDeletion(_ deletion: Deletion) throws -> Deletion {
        guard deletion.phase == .attempting else { throw DAVSyncJournalError.invalidTransition }
        return try moveDeletion(deletion, to: .acknowledged)
    }

    func observeDeletionAbsence(_ deletion: Deletion) throws -> Deletion {
        switch deletion.phase {
        case .attempting: return try moveDeletion(deletion, to: .absentWithoutAcknowledgement)
        case .acknowledged: return try moveDeletion(deletion, to: .confirmed)
        case .confirmed, .absentWithoutAcknowledgement:
            let current = try deletionCurrent(deletion)
            guard let saved = try deletionRecord(after: current), saved.stage == deletion.recordID,
                  saved.deletion == deletion.phase else { throw DAVSyncJournalError.externalChange }
            return deletion
        case nil: throw DAVSyncJournalError.invalidTransition
        }
    }

    private func deletionCurrent(_ deletion: Deletion) throws -> Record {
        guard let current = try currentRecord(scope: deletion.scope), current.stage == deletion.proof.stageID,
              try acknowledged(stage: current.stage, scope: current.scope) == deletion.proof else {
            throw DAVSyncJournalError.bindingChanged
        }
        return current
    }

    private func deletionRecord(after current: Record) throws -> Record? {
        guard let record = try readRecord(pendingAccount(after: current), scope: current.scope) else { return nil }
        guard record.deletion != nil, record.predecessor == current.stage, record.version == current.version else {
            throw DAVFileOriginalStageError.held
        }
        return record
    }

    private func moveDeletion(_ deletion: Deletion, to phase: DeletionPhase) throws -> Deletion {
        let current = try deletionCurrent(deletion)
        guard var record = try deletionRecord(after: current), record.stage == deletion.recordID,
              record.deletion == deletion.phase, let revision = record.deletionRevision else { throw DAVSyncJournalError.externalChange }
        let next = UUID()
        record.deletion = phase
        record.deletionRevision = next
        var lookup = query(pendingAccount(after: current))
        lookup[kSecAttrGeneric as String] = Data(revision.uuidString.utf8)
        let attributes: [String: Any] = [kSecValueData as String: try JSONEncoder().encode(record),
                                        kSecAttrGeneric as String: Data(next.uuidString.utf8)]
        let status = operations.update(lookup, attributes: attributes)
        if status == errSecItemNotFound { throw DAVSyncJournalError.externalChange }
        guard status == errSecSuccess else { throw DAVSyncJournalError.keychain(status) }
        guard try deletionRecord(after: deletionCurrent(deletion)) == record else { throw DAVSyncJournalError.externalChange }
        return Deletion(proof: deletion.proof, phase: phase, scope: deletion.scope, recordID: record.stage)
    }

    private func pendingAccount(after current: Record, recreating: Bool = false) -> String {
        // A confirmed deletion stays in the old slot; recreation never
        // clears its evidence or reuses its private upload identifier.
        if recreating { return "recreate.\(current.scope).\(current.stage.uuidString)" }
        // Keep the first pending record written by older sources readable.
        let base = "pending.\(current.scope)"
        guard current.predecessor != nil else { return base }
        return "\(base).\(current.stage.uuidString)"
    }

    private func currentRecord(scope: String) throws -> Record? {
        if let promoted = try readRecord("current.\(scope)", scope: scope) {
            guard promoted.predecessor != nil, promoted.deletion == nil, try acknowledged(stage: promoted.stage, scope: scope) != nil else {
                throw DAVSyncJournalError.corrupt
            }
            return promoted
        }
        let initial = try readRecord(scope, scope: scope)
        guard initial?.predecessor == nil, initial?.deletion == nil else { throw DAVSyncJournalError.corrupt }
        return initial
    }

    private func readRecord(_ account: String, scope: String) throws -> Record? {
        guard let data = try readValue(account, limit: 512) else { return nil }
        guard let record = try? JSONDecoder().decode(Record.self, from: data),
              record.format == 1, record.scope == scope, record.version.count == 32,
              (record.deletion == nil) == (record.deletionRevision == nil),
              record.deletion == nil || record.predecessor != nil,
              record.recreated != true || (record.predecessor != nil && record.deletion == nil) else {
            throw DAVSyncJournalError.corrupt
        }
        if record.predecessor != nil {
            guard try readValue(account, limit: 512, revision: record.deletionRevision ?? record.stage) == data else {
                throw DAVSyncJournalError.externalChange
            }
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

    private static func scope(profile: String, directory: URL, selection: DAVFileUploadSelection, name: String) -> String {
        hash(["Magnolie-DAV-upload-name-v1", profile, directory.path, selection.grantID.uuidString,
              selection.authority.direction.rawValue, String(selection.remote.count)] + selection.remote + [name])
            .map { String(format: "%02x", $0) }.joined()
    }
}
