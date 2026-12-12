import Foundation
import CoreFoundation
import CryptoKit
#if canImport(Darwin)
import Darwin
#else
import Glibc
#endif

public enum DAVAccountError: Error, Equatable {
    case invalidConfiguration, missingPassword, conflict, notActive, unsupportedFeature
    case verificationFailed, storageUnavailable, credentialUnavailable
}

/// The canonical native account configuration, shared by GUI and correlated bridge operations.
/// The organizer document, source bindings and records are never changed by this service.
public struct DAVAccountConfiguration: Equatable {
    public let kontoArt: DAVAccountType
    public let davAktiv: Bool
    public let briefkastenAktiv: Bool
    public let server: String
    public let benutzer: String
    public init(kontoArt: DAVAccountType = .nextcloud, davAktiv: Bool,
                briefkastenAktiv: Bool = false, server: String, benutzer: String) throws {
        guard !(kontoArt == .genericDAV && briefkastenAktiv), server.utf8.count <= 4096 else {
            throw DAVAccountError.invalidConfiguration
        }
        let identity = try DAVCredentialIdentity(server: server, username: benutzer, accountType: kontoArt)
        self.kontoArt = kontoArt; self.davAktiv = davAktiv; self.briefkastenAktiv = briefkastenAktiv
        self.server = identity.server.absoluteString; self.benutzer = identity.username
    }
    public var identity: DAVCredentialIdentity {
        // Construction above has already validated these immutable fields.
        get throws { try DAVCredentialIdentity(server: server, username: benutzer, accountType: kontoArt) }
    }
    public var dictionary: [String: Any] {
        ["kontoArt": kontoArt.rawValue, "davAktiv": davAktiv, "briefkastenAktiv": briefkastenAktiv,
         "server": server, "benutzer": benutzer]
    }
    public init(dictionary value: [String: Any]) throws {
        let keys = Set(value.keys)
        guard keys == ["aktiv", "server", "benutzer"] ||
                keys == ["davAktiv", "briefkastenAktiv", "server", "benutzer"] ||
                keys == ["kontoArt", "davAktiv", "briefkastenAktiv", "server", "benutzer"],
              let server = value["server"] as? String, let user = value["benutzer"] as? String,
              (!keys.contains("kontoArt") || value["kontoArt"] is String),
              let kind = DAVAccountType(rawValue: value["kontoArt"] as? String ?? "nextcloud") else {
            throw DAVAccountError.invalidConfiguration
        }
        func bool(_ key: String) throws -> Bool {
            guard let number = value[key] as? NSNumber, CFGetTypeID(number) == CFBooleanGetTypeID() else {
                throw DAVAccountError.invalidConfiguration
            }
            return number.boolValue
        }
        let legacy = keys.contains("aktiv")
        try self.init(kontoArt: kind, davAktiv: bool(legacy ? "aktiv" : "davAktiv"),
            briefkastenAktiv: bool(legacy ? "aktiv" : "briefkastenAktiv"), server: server, benutzer: user)
    }
}

public protocol DAVAccountConfigurationStore {
    /// Stable store namespace prevents revisions from crossing profile/store contexts.
    var revisionNamespace: String { get }
    func read() throws -> DAVAccountConfiguration?
    /// nil is used solely to roll back a failed initial setup, not to erase organizer records.
    func replace(_ configuration: DAVAccountConfiguration?) throws
}

public final class DAVAccountFileStore: DAVAccountConfigurationStore {
    public let file: URL
    private let directory: URL
    public var revisionNamespace: String { file.path }
    public init(directory: URL) throws {
        self.directory = directory.standardizedFileURL
        self.file = self.directory.appendingPathComponent("nextcloud.json")
        try validateDirectory()
    }
    private func validateDirectory() throws {
        var info = stat()
        guard directory.path == directory.resolvingSymlinksInPath().path,
              lstat(directory.path, &info) == 0, info.st_uid == getuid(),
              info.st_mode & mode_t(S_IFMT) == mode_t(S_IFDIR), info.st_mode & 0o077 == 0 else {
            throw DAVAccountError.storageUnavailable
        }
    }
    public func read() throws -> DAVAccountConfiguration? {
        try validateDirectory()
        var info = stat()
        if lstat(file.path, &info) != 0 {
            if errno == ENOENT { return nil }
            throw DAVAccountError.storageUnavailable
        }
        guard info.st_size > 0, info.st_size <= 16_384 else { throw DAVAccountError.invalidConfiguration }
        guard let data = try AtomicStore.read(file, maximumBytes: 16_384), let text = String(data: data, encoding: .utf8) else {
            throw DAVAccountError.invalidConfiguration
        }
        do { return try DAVAccountConfiguration(dictionary: Document.object(text)) }
        catch { throw DAVAccountError.invalidConfiguration }
    }
    public func replace(_ configuration: DAVAccountConfiguration?) throws {
        try validateDirectory()
        if let configuration {
            let bytes = try JSONSerialization.data(withJSONObject: configuration.dictionary, options: [.sortedKeys])
            guard bytes.count <= 16_384 else { throw DAVAccountError.invalidConfiguration }
            try AtomicStore.write(bytes, to: file)
        } else {
            // Validate owner/type/link count before deleting a file created by this transaction.
            guard try AtomicStore.read(file) != nil else { return }
            guard unlink(file.path) == 0 else { throw DAVAccountError.storageUnavailable }
            let fd = open(directory.path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
            guard fd >= 0 else { throw DAVAccountError.storageUnavailable }
            defer { close(fd) }
            guard fsync(fd) == 0 else { throw DAVAccountError.storageUnavailable }
        }
        guard try read() == configuration else { throw DAVAccountError.verificationFailed }
    }
}

public struct DAVAccountStatus {
    public let configuration: DAVAccountConfiguration?
    public let credentialPresent: Bool?
    public let revision: String?
    public let state: String
    public let errorCode: String
    public let calendars: [DAVCollection]
    public let addressBooks: [DAVCollection]
    public let connectivityChecked: Bool
    public func payload(requestID: String? = nil, persisted: Bool? = nil) -> [String: Any] {
        var value: [String: Any] = ["verfuegbar": true, "aktiv": configuration?.briefkastenAktiv ?? false,
            "kontoArt": configuration?.kontoArt.rawValue ?? "nextcloud", "davAktiv": configuration?.davAktiv ?? false,
            "briefkastenAktiv": configuration?.briefkastenAktiv ?? false,
            "server": configuration?.server ?? "", "url": configuration?.server ?? "", "benutzer": configuration?.benutzer ?? "",
            "kennwortVorhanden": credentialPresent ?? false, "revision": revision as Any? ?? NSNull(),
            "zustand": state, "fehlerCode": errorCode,
            "fehler": errorCode == "none" ? "" : Self.message(errorCode),
            "kalender": calendars.map(Self.collectionPayload), "adressbuecher": addressBooks.map(Self.collectionPayload),
            "connectivityChecked": connectivityChecked]
        if let requestID { value["requestId"] = requestID; value["ok"] = true }
        if let persisted { value["persisted"] = persisted; value["verified"] = persisted }
        return value
    }
    private static func collectionPayload(_ source: DAVCollection) -> [String: Any] {
        var value: [String: Any] = ["uid": source.uid, "name": source.name, "href": source.href.absoluteString, "art": source.kind.rawValue]
        if source.kind == .calendar { value["supportsVtodo"] = source.supportsVtodo }
        return value
    }
    private static func message(_ code: String) -> String {
        switch code {
        case "http_401": return "DAV authentication failed (HTTP 401)."
        case "http_403": return "DAV access was denied (HTTP 403)."
        case "conflict": return "The account changed. Read its current state before retrying."
        case "app_password_missing": return "The account application password is missing."
        case "secret_service_unavailable": return "The macOS Keychain credential is unavailable."
        case "unsupported_feature": return "The Nextcloud mailbox is not implemented on this platform."
        case "timeout": return "DAV discovery exceeded its time limit."
        case "verification_failed": return "The account change could not be verified. Reload before retrying."
        default: return "The DAV account operation failed."
        }
    }
}

public struct DAVAccountDiscovery {
    public let status: DAVAccountStatus
    public let reachable: Bool
    public let partial: Bool
    public func connectionTestPayload(requestID: String) -> [String: Any] {
        ["requestId": requestID, "ok": true, "revision": status.revision as Any? ?? NSNull(),
         "reachable": reachable, "partial": partial, "errorCode": status.errorCode,
         "calendars": status.calendars.count, "addressBooks": status.addressBooks.count]
    }
}

/// One actor owns all account mutations. A discovery suspension never grants permission to
/// publish results for credentials/configuration that changed while the request was running.
public actor DAVAccountService {
    private let configurationStore: any DAVAccountConfigurationStore
    private let credentials: any DAVCredentialStore
    private let transport: any BoundedHTTPTransport
    nonisolated private let fileBookDirectory: URL?
    private let revisionKey = SymmetricKey(size: .bits256)
    private var epoch: UInt64 = 0
    private var poisoned = false
    private var cachedDiscovery: DAVAccountDiscovery?
    private let leaseOwner = UUID()
    nonisolated private let bookAdmission = DAVBookAdmission()
    private let leaseClock: () -> TimeInterval
    private let readClock: DAVReadClock?
    private var activeReads: [UUID: UUID] = [:]
    private var activeFileDeletions = Set<UUID>()
    private var activeFilePass = false
    private var activeFileCycle = false
    private var leaseGeneration: UInt64 = 0
    private var discoveryGeneration: UInt64 = 0
    private struct ActiveLease {
        let binding: DAVSyncAccountLeaseBinding, signer: DAVAccountBindingSigner
        let generation: UInt64, discoveryGeneration: UInt64, expires: TimeInterval
        let gate: DAVReadLeaseGate?
        let bookSession: DAVBookSessionTicket
    }
    private var leases: [UUID: ActiveLease] = [:]
    private struct Snapshot {
        let configuration: DAVAccountConfiguration?
        let credential: DAVStoredCredential?
        let revision: String
        var secret: String? { credential?.secret }
    }
    public init(configuration: any DAVAccountConfigurationStore,
                credentials: any DAVCredentialStore = KeychainDAVCredentialStore(),
                transport: any BoundedHTTPTransport = URLSessionBoundedTransport(),
                monotonicTime: (() -> TimeInterval)? = nil) {
        self.configurationStore = configuration; self.credentials = credentials; self.transport = transport
        self.fileBookDirectory = (configuration as? DAVAccountFileStore)?.file.deletingLastPathComponent()
        if let monotonicTime { self.leaseClock = monotonicTime; self.readClock = nil }
        else { self.leaseClock = { DAVReadClock.system.now() }; self.readClock = .system }
    }
    internal init(configuration: any DAVAccountConfigurationStore, credentials: any DAVCredentialStore,
                   transport: any BoundedHTTPTransport, readClock: DAVReadClock) {
        self.configurationStore = configuration; self.credentials = credentials; self.transport = transport
        self.fileBookDirectory = (configuration as? DAVAccountFileStore)?.file.deletingLastPathComponent()
        self.leaseClock = { readClock.now() }; self.readClock = readClock
    }
    deinit { for active in leases.values { active.gate?.revoke() } }
    private func snapshot() throws -> Snapshot {
        guard !poisoned else { throw DAVAccountError.verificationFailed }
        let configuration = try configurationStore.read()
        let credential = try configuration.flatMap { configuration -> DAVStoredCredential? in
            let identity = try configuration.identity
            if let versioned = credentials as? any DAVVersionedCredentialStore {
                return try versioned.readVersioned(for: identity)
            }
            return try credentials.read(for: identity).map { DAVStoredCredential(secret: $0, generation: nil) }
        }
        let material: [String: Any] = ["store": configurationStore.revisionNamespace,
            "settings": configuration?.dictionary as Any? ?? NSNull(),
            "credential": credential?.secret as Any? ?? NSNull(),
            "credentialGeneration": credential?.generation?.uuidString as Any? ?? NSNull(),
            "epoch": String(epoch)]
        let data = try JSONSerialization.data(withJSONObject: material, options: [.sortedKeys])
        let revision = HMAC<SHA256>.authenticationCode(for: data, using: revisionKey).map { String(format: "%02x", $0) }.joined()
        return Snapshot(configuration: configuration, credential: credential, revision: revision)
    }
    private func status(_ snapshot: Snapshot, calendars: [DAVCollection] = [], books: [DAVCollection] = [],
                        checked: Bool = false, error: String = "none") -> DAVAccountStatus {
        let config = snapshot.configuration
        let state: String
        if error != "none" { state = "fehler" }
        else if config == nil { state = "nicht_eingerichtet" }
        else if !(config!.davAktiv || config!.briefkastenAktiv) { state = "aus" }
        else if snapshot.secret?.isEmpty != false { state = "unvollstaendig" }
        else if config!.briefkastenAktiv { state = "fehler" }
        else { state = "bereit" }
        return DAVAccountStatus(configuration: config, credentialPresent: snapshot.secret?.isEmpty == false,
            revision: snapshot.revision, state: state,
            errorCode: error == "none" && config?.briefkastenAktiv == true ? "unsupported_feature" : error,
            calendars: calendars, addressBooks: books, connectivityChecked: checked)
    }
    /// Local metadata only: this does not contact a server or claim a completed synchronization.
    public func status() -> DAVAccountStatus {
        do {
            let current = try snapshot()
            if let cachedDiscovery, cachedDiscovery.status.revision == current.revision {
                return cachedDiscovery.status
            }
            cachedDiscovery = nil
            return status(current)
        }
        catch {
            cachedDiscovery = nil
            return DAVAccountStatus(configuration: try? configurationStore.read(), credentialPresent: nil,
                revision: nil, state: "fehler", errorCode: Self.code(error), calendars: [], addressBooks: [], connectivityChecked: false)
        }
    }
    public func save(expectedRevision: String, configuration wanted: DAVAccountConfiguration,
                     applicationPassword: String = "", clearPassword: Bool = false) throws -> DAVAccountStatus {
        let previous = try snapshot()
        guard previous.revision == expectedRevision else { throw DAVAccountError.conflict }
        guard !wanted.briefkastenAktiv else { throw DAVAccountError.unsupportedFeature }
        guard !(clearPassword && (!applicationPassword.isEmpty || wanted.davAktiv)),
              applicationPassword.utf8.count <= 16_384 else { throw DAVAccountError.invalidConfiguration }
        let target = try wanted.identity
        let oldIdentity = try previous.configuration?.identity
        let priorTarget = try credentials.read(for: target)
        guard try snapshot().revision == previous.revision, target != oldIdentity || priorTarget == previous.secret else {
            throw DAVAccountError.conflict
        }
        let replacement = !applicationPassword.isEmpty ? applicationPassword : clearPassword ? nil : priorTarget
        if wanted.davAktiv && (replacement?.isEmpty != false || (target != oldIdentity && applicationPassword.isEmpty)) {
            throw DAVAccountError.missingPassword
        }
        // Only a validated request reaching its first actual mutation revokes active leases.
        revokeLeases()
        do {
            if !applicationPassword.isEmpty { try credentials.write(applicationPassword, for: target) }
            else if clearPassword { try credentials.delete(for: target) }
            try configurationStore.replace(wanted)
            let readback = try snapshot()
            guard readback.configuration == wanted, readback.secret == replacement else { throw DAVAccountError.verificationFailed }
            if let oldIdentity, oldIdentity != target {
                try credentials.delete(for: oldIdentity)
                guard try credentials.read(for: oldIdentity) == nil else { throw DAVAccountError.verificationFailed }
            }
            let final = try snapshot()
            guard final.configuration == wanted, final.secret == replacement else { throw DAVAccountError.verificationFailed }
            epoch &+= 1
            cachedDiscovery = nil
            return status(try snapshot())
        } catch {
            // Both stores can fail after committing. Restore the complete old context and verify it;
            // an unknown third-party change is never overwritten during rollback.
            do {
                let actual = try configurationStore.read()
                guard actual == previous.configuration || actual == wanted else { throw DAVAccountError.verificationFailed }
                let currentTarget = try credentials.read(for: target)
                guard currentTarget == priorTarget || currentTarget == replacement else { throw DAVAccountError.verificationFailed }
                if let oldIdentity, oldIdentity != target {
                    let currentOld = try credentials.read(for: oldIdentity)
                    guard currentOld == nil || currentOld == previous.secret else { throw DAVAccountError.verificationFailed }
                    try restore(previous.secret, for: oldIdentity)
                }
                try restore(priorTarget, for: target)
                try configurationStore.replace(previous.configuration)
                let restored = try snapshot()
                guard restored.configuration == previous.configuration, restored.secret == previous.secret,
                      try credentials.read(for: target) == priorTarget else { throw DAVAccountError.verificationFailed }
            } catch {
                poisoned = true
                cachedDiscovery = nil
                throw DAVAccountError.verificationFailed
            }
            throw error
        }
    }
    private func restore(_ secret: String?, for identity: DAVCredentialIdentity) throws {
        if let secret {
            let current = try credentials.read(for: identity)
            if current.map({ Data($0.utf8) }) != Data(secret.utf8) { try credentials.write(secret, for: identity) }
        }
        else { try credentials.delete(for: identity) }
    }

    // Account-relative collection admission for native file-folder setup.
    // This verifies the server only; it does not select or persist a local folder.
    func verifyFileCollection(_ components: [String], expectedRevision: String) async throws {
        let before = try snapshot()
        guard before.revision == expectedRevision else { throw DAVAccountError.conflict }
        guard let configuration = before.configuration, configuration.davAktiv else { throw DAVAccountError.notActive }
        guard let secret = before.secret, !secret.isEmpty else { throw DAVAccountError.missingPassword }
        let client = try DAVClient(server: configuration.server, username: configuration.benutzer, password: secret,
            accountType: configuration.kontoArt, transport: transport)
        try await client.verifyFileCollection(components)
        try Task.checkCancellation()
        guard try snapshot().revision == expectedRevision else { throw DAVAccountError.conflict }
    }

    public func prepareFileFolderSelection(_ components: [String], direction: DAVFileFolderDirection,
        expectedRevision: String, bookSession: DAVBookSessionTicket,
        select: @MainActor @Sendable () async throws -> URL?) async throws -> DAVFileFolderSelection? {
        try await prepareFileFolderSelection(components, direction: direction, expectedRevision: expectedRevision,
            bookSession: bookSession, validateEditor: {}, select: select)
    }

    private func prepareFileFolderSelection(_ components: [String], direction: DAVFileFolderDirection,
        expectedRevision: String, bookSession: DAVBookSessionTicket, validateEditor: () throws -> Void,
        select: @MainActor @Sendable () async throws -> URL?) async throws -> DAVFileFolderSelection? {
        try bookAdmission.validate(bookSession, fileFolders: true)
        try await verifyFileCollection(components, expectedRevision: expectedRevision)
        try validateFileFolderSelection(expectedRevision: expectedRevision, bookSession: bookSession)
        try validateEditor()

        let selected = try await select()
        try validateFileFolderSelection(expectedRevision: expectedRevision, bookSession: bookSession)
        guard let selected else { return nil }
        let local = try DAVFileLocalFolder(selectedURL: selected, direction: direction)
        try validateFileFolderSelection(expectedRevision: expectedRevision, bookSession: bookSession)
        return DAVFileFolderSelection(direction: direction, remoteComponents: components, localFolder: local,
            accountRevision: expectedRevision, bookSession: bookSession)
    }

    private func validateFileFolderSelection(expectedRevision: String, bookSession: DAVBookSessionTicket) throws {
        try Task.checkCancellation()
        try bookAdmission.validate(bookSession, fileFolders: true)
        guard try snapshot().revision == expectedRevision else { throw DAVAccountError.conflict }
    }

    private func fileFolderAccount(_ snapshot: Snapshot) throws -> DAVFileFolderAccount? {
        guard let configuration = snapshot.configuration, configuration.davAktiv,
              credentials is any DAVVersionedCredentialStore, let credential = snapshot.credential else { return nil }
        return DAVFileFolderAccount(identity: try configuration.identity.storageKey, credential: credential)
    }

    public func fileFolderStatus(_ direction: DAVFileFolderDirection, folders: DAVFileFolderGrantStore,
                                 bookSession: DAVBookSessionTicket) throws -> DAVFileFolderGrantStatus {
        try bookAdmission.validate(bookSession, fileFolders: true)
        let before = try snapshot()
        let status = try folders.status(namespace: configurationStore.revisionNamespace, direction: direction,
                                        account: fileFolderAccount(before))
        try validateFileFolderSelection(expectedRevision: before.revision, bookSession: bookSession)
        return status
    }

    public func fileFolderStatuses(expectedRevision: String, bookSession: DAVBookSessionTicket,
                                   folders: DAVFileFolderGrantStore) throws -> [DAVFileFolderDirection: DAVFileFolderGrantStatus] {
        try bookAdmission.validate(bookSession, fileFolders: true)
        let before = try snapshot()
        guard before.revision == expectedRevision, let account = try fileFolderAccount(before) else { throw DAVAccountError.conflict }
        var result: [DAVFileFolderDirection: DAVFileFolderGrantStatus] = [:]
        for direction in DAVFileFolderDirection.allCases {
            // A damaged or locked item holds only its own direction.
            result[direction] = try? folders.status(namespace: configurationStore.revisionNamespace,
                                                    direction: direction, account: account)
        }
        try validateFileFolderSelection(expectedRevision: expectedRevision, bookSession: bookSession)
        return result
    }

    struct FilePassResult: Equatable, Sendable {
        var published = 0
        var matched = 0
        var occupied = 0
        var held = 0
        var folderUnavailable = false
    }

    /// Host-only entry: a captured native book session and saved grants supply
    /// all transfer authority; timer invocations carry no server paths or credentials.
    public func syncFileFolders(bookSession: DAVBookSessionTicket, folders: DAVFileFolderGrantStore,
                                profileDirectory: URL) async throws {
        try Task.checkCancellation()
        try bookAdmission.validate(bookSession, fileFolders: true)
        try requireFileTransferProfile(profileDirectory)
        guard !activeFileCycle else { throw DAVFileOriginalStageError.busy }
        let current = try snapshot()
        guard current.configuration != nil, try fileFolderAccount(current) != nil else { return }
        activeFileCycle = true
        defer { activeFileCycle = false }
        _ = try await runFileDownloadPass(expectedRevision: current.revision, bookSession: bookSession,
            folders: folders, profileDirectory: profileDirectory)
        _ = try await runFileUploadPass(expectedRevision: current.revision, bookSession: bookSession,
            folders: folders, profileDirectory: profileDirectory)
    }

    func runFileDownloadPass(expectedRevision: String, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL,
        names: DAVFileDownloadNameStore = DAVFileDownloadNameStore(),
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys(),
        stream: any DAVFileOriginalTransport = URLSessionDAVFileOriginalTransport()
    ) async throws -> [DAVFileFolderDirection: FilePassResult] {
        try await runFileFolderPass(upload: false, expectedRevision: expectedRevision, bookSession: bookSession,
            folders: folders, profileDirectory: profileDirectory, list: { direction, editor in
                try await listFileDownloadOriginals(direction, expectedRevision: expectedRevision, expectedFolderRevision: editor,
                    bookSession: bookSession, folders: folders)
            }, transfer: { original, direction, editor in
                try await runFileDownloadOriginal(original, direction: direction, expectedRevision: expectedRevision,
                    expectedFolderRevision: editor, bookSession: bookSession, folders: folders,
                     profileDirectory: profileDirectory, names: names, keys: keys, stream: stream)
            })
    }

    func runFileUploadPass(expectedRevision: String, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL,
        names: DAVFileUploadNameStore = DAVFileUploadNameStore(),
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys(),
        writer: any DAVGenericFileUploadTransport = URLSessionDAVGenericFileUploadTransport(),
        stream: any DAVFileOriginalTransport = URLSessionDAVFileOriginalTransport()
    ) async throws -> [DAVFileFolderDirection: FilePassResult] {
        try validateFileFolderSelection(expectedRevision: expectedRevision, bookSession: bookSession)
        guard let provider = try snapshot().configuration?.kontoArt else { throw DAVError.resourceScopeRejected }
        return try await runFileFolderPass(upload: true, expectedRevision: expectedRevision, bookSession: bookSession,
            folders: folders, profileDirectory: profileDirectory, list: { direction, editor in
                try await listFileUploadOriginals(direction, expectedRevision: expectedRevision, expectedFolderRevision: editor,
                    bookSession: bookSession, folders: folders)
            }, transfer: { original, direction, editor in
                if provider == .nextcloud {
                    return try await publishNextcloudFileUploadOriginal(original, direction: direction, expectedRevision: expectedRevision,
                        expectedFolderRevision: editor, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
                        names: names, keys: keys, writer: writer, stream: stream)
                }
                switch try await runGenericFileUploadOriginal(original, direction: direction, expectedRevision: expectedRevision,
                    expectedFolderRevision: editor, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
                    names: names, keys: keys, writer: writer, stream: stream) {
                case .matched: return .matched
                case .published: return .published
                }
            })
    }

    private func runFileFolderPass<Original>(upload: Bool, expectedRevision: String, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL,
        list: (DAVFileFolderDirection, UUID) async throws -> [Original],
        transfer: (Original, DAVFileFolderDirection, UUID) async throws -> DAVFileOriginalJobResult
    ) async throws -> [DAVFileFolderDirection: FilePassResult] {
        try requireFileTransferProfile(profileDirectory)
        guard !activeFilePass else { throw DAVFileOriginalStageError.busy }
        let statuses = try fileFolderStatuses(expectedRevision: expectedRevision, bookSession: bookSession, folders: folders)
        activeFilePass = true
        defer { activeFilePass = false }

        var results: [DAVFileFolderDirection: FilePassResult] = [:]
        for direction in DAVFileFolderDirection.allCases where direction.isUpload == upload {
            guard let status = statuses[direction], status.configured, let editor = status.revision else { continue }
            var result = FilePassResult()
            let originals: [Original]
            do {
                guard status.folderAvailable else { throw DAVFileFolderError.unsafeDirectory }
                originals = try await list(direction, editor)
            } catch {
                // A failed folder is independent; a revoked book or account ends the pass.
                try validateFileFolderSelection(expectedRevision: expectedRevision, bookSession: bookSession)
                result.folderUnavailable = true
                results[direction] = result
                continue
            }
            for original in originals {
                try validateFileFolderSelection(expectedRevision: expectedRevision, bookSession: bookSession)
                do {
                    switch try await transfer(original, direction, editor) {
                    case .published: result.published += 1
                    case .matched: result.matched += 1
                    case .occupied: result.occupied += 1
                    }
                } catch {
                    try validateFileFolderSelection(expectedRevision: expectedRevision, bookSession: bookSession)
                    result.held += 1
                }
            }
            results[direction] = result
        }
        try validateFileFolderSelection(expectedRevision: expectedRevision, bookSession: bookSession)
        return results
    }

    func listFileDownloadOriginals(_ direction: DAVFileFolderDirection, expectedRevision: String, expectedFolderRevision: UUID,
                                   bookSession: DAVBookSessionTicket,
                                   folders: DAVFileFolderGrantStore) async throws -> [DAVFileDownloadOriginal] {
        try await withFileDownloadFolder(direction, expectedRevision: expectedRevision, expectedFolderRevision: expectedFolderRevision,
            bookSession: bookSession, folders: folders) { client, folder, _ in
            try await client.listFileDownloadOriginals(folder.remote, direction: direction)
        }
    }

    func confirmFileDownloadVersion(_ original: DAVFileDownloadOriginal, direction: DAVFileFolderDirection,
                                    expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
                                    folders: DAVFileFolderGrantStore) async throws {
        try await withFileDownloadFolder(direction, expectedRevision: expectedRevision, expectedFolderRevision: expectedFolderRevision,
            bookSession: bookSession, folders: folders) { client, folder, _ in
            try await client.confirmFileDownloadVersion(original, under: folder.remote, direction: direction)
        }
    }

    func readFileDownloadOriginal(_ original: DAVFileDownloadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, stream: any DAVFileOriginalTransport = URLSessionDAVFileOriginalTransport(),
        receive: (Data) async throws -> Void) async throws -> DAVFileOriginalRead {
        try await withFileDownloadFolder(direction, expectedRevision: expectedRevision, expectedFolderRevision: expectedFolderRevision,
            bookSession: bookSession, folders: folders) { client, folder, requireCurrent in
            try await client.readFileDownloadOriginal(original, under: folder.remote, direction: direction,
                stream: stream, requireCurrent: requireCurrent, receive: receive)
        }
    }

    func lookupFileDownloadStage(_ original: DAVFileDownloadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL,
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys()) async throws -> DAVFileDownloadStageLookup {
        try requireFileTransferProfile(profileDirectory)
        let profile = configurationStore.revisionNamespace
        return try await withFileDownloadFolder(direction, expectedRevision: expectedRevision, expectedFolderRevision: expectedFolderRevision,
            bookSession: bookSession, folders: folders) { client, folder, _ in
            _ = try client.fileDownloadMember(original, under: folder.remote, direction: direction)
            let scope = try DAVFileOriginalStageScope(profile: profile, grant: folder.grantID, direction: direction, original: original)
            return try DAVFileOriginalStage.lookupDownload(profileDirectory: profileDirectory, scope: scope, keys: keys)
        }
    }

    func stageFileDownloadOriginal(_ original: DAVFileDownloadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL, stageID: UUID,
        restartUnversioned: Bool = false,
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys(),
        stream: any DAVFileOriginalTransport = URLSessionDAVFileOriginalTransport()) async throws -> DAVFileOriginalRead {
        try await writeFileDownloadOriginal(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
            stageID: stageID, mode: restartUnversioned ? .restartUnversioned : .create, keys: keys, stream: stream)
    }

    private enum FileDownloadWriteMode: Equatable {
        case create, restartUnversioned, emptyReserved
    }

    private func writeFileDownloadOriginal(_ original: DAVFileDownloadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL, stageID: UUID, mode: FileDownloadWriteMode,
        keys: any DAVSyncJournalKeyStore, stream: any DAVFileOriginalTransport) async throws -> DAVFileOriginalRead {
        try requireFileTransferProfile(profileDirectory)
        let profile = configurationStore.revisionNamespace
        return try await withFileDownloadFolder(direction, expectedRevision: expectedRevision, expectedFolderRevision: expectedFolderRevision,
            bookSession: bookSession, folders: folders) { client, folder, requireCurrent in
            let scope = try DAVFileOriginalStageScope(profile: profile, grant: folder.grantID, direction: direction, original: original)
            var stage: DAVFileOriginalStage?
            if mode != .create {
                _ = try client.fileDownloadMember(original, under: folder.remote, direction: direction)
                let reopened = try DAVFileOriginalStage(profileDirectory: profileDirectory, id: stageID, scope: scope, create: false, keys: keys)
                switch mode {
                case .restartUnversioned: try await reopened.restartUnversioned(requireCurrent: requireCurrent)
                case .emptyReserved: try reopened.enableEmptyDownload()
                case .create: break
                }
                stage = reopened
            }
            func openStage() throws -> DAVFileOriginalStage {
                if let stage { return stage }
                let opened = try DAVFileOriginalStage(profileDirectory: profileDirectory, id: stageID, scope: scope, create: true, keys: keys)
                stage = opened
                return opened
            }
            if stage == nil, DAVFileOriginalStage.isStableDownloadID(stageID) {
                _ = try client.fileDownloadMember(original, under: folder.remote, direction: direction)
                guard original.strongETag == nil || DAVClient.strongFileTag(original.strongETag) != nil else {
                    throw DAVError.missingETag
                }
                try await requireCurrent()
                // Reserve the empty stage before GET. Only the admitted response
                // can feed its body into the existing writer.
                _ = try openStage()
            }
            let receipt = try await client.readFileDownloadOriginal(original, under: folder.remote, direction: direction,
                stream: stream, requireCurrent: requireCurrent) { data in
                try openStage().append(data)
            }
            try await requireCurrent()
            let completed = try openStage()
            try await completed.complete(receipt, requireCurrent: requireCurrent)
            return receipt
        }
    }

    func runFileDownloadOriginal(_ original: DAVFileDownloadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL,
        names: DAVFileDownloadNameStore = DAVFileDownloadNameStore(),
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys(),
        stream: any DAVFileOriginalTransport = URLSessionDAVFileOriginalTransport()) async throws -> DAVFileOriginalJobResult {
        let lookup = try await lookupFileDownloadStage(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory, keys: keys)
        let stageID = lookup.id
        let state: DAVFileDownloadStageState?
        if lookup.reserved {
            let profile = configurationStore.revisionNamespace
            state = try await withFileDownloadFolder(direction, expectedRevision: expectedRevision, expectedFolderRevision: expectedFolderRevision,
                bookSession: bookSession, folders: folders) { client, folder, requireCurrent in
                let scope = try DAVFileOriginalStageScope(profile: profile, grant: folder.grantID, direction: direction, original: original)
                let stage = try DAVFileOriginalStage(profileDirectory: profileDirectory, id: stageID, scope: scope, create: false, keys: keys)
                let state = try stage.downloadJobState()
                if original.strongETag == nil, state == .verified || state == .targetPrepared {
                    // A matching URI and length do not identify unversioned bytes.
                    let verified = try await stage.verifiedOriginal(requireCurrent: requireCurrent)
                    let current = try await client.readFileDownloadOriginal(original, under: folder.remote, direction: direction,
                        stream: stream, requireCurrent: requireCurrent, receive: { _ in })
                    guard current == verified else { throw DAVFileOriginalStageError.digestMismatch }
                }
                return state
            }
        } else {
            state = nil
        }

        switch state {
        case .some(.receiving) where original.strongETag != nil:
            _ = try await continueFileDownloadOriginal(original, direction: direction, expectedRevision: expectedRevision,
                expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
                stageID: stageID, keys: keys, stream: stream)
        case .some(.empty), .some(.receiving), .none:
            let mode: FileDownloadWriteMode
            if !lookup.reserved { mode = .create }
            else if original.strongETag == nil { mode = .restartUnversioned }
            else { mode = .emptyReserved }
            _ = try await writeFileDownloadOriginal(original, direction: direction, expectedRevision: expectedRevision,
                expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
                stageID: stageID, mode: mode, keys: keys, stream: stream)
        case .some(.verified), .some(.targetPrepared):
            break
        }
        if state != .targetPrepared {
            switch try await prepareFileDownloadTarget(original, direction: direction, expectedRevision: expectedRevision,
                expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
                stageID: stageID, rememberMatching: true, names: names, keys: keys) {
            case .matched: return .matched
            case .occupied: return .occupied
            case .prepared: break
            }
        }
        let result = try await publishFileDownloadTarget(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
            stageID: stageID, names: names, keys: keys)
        return result == .published ? .published : .occupied
    }

    func continueFileDownloadOriginal(_ original: DAVFileDownloadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL, stageID: UUID,
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys(),
        stream: any DAVFileOriginalTransport = URLSessionDAVFileOriginalTransport()) async throws -> DAVFileOriginalRead {
        guard original.strongETag != nil else { throw DAVError.missingETag }
        try requireFileTransferProfile(profileDirectory)
        let profile = configurationStore.revisionNamespace
        return try await withFileDownloadFolder(direction, expectedRevision: expectedRevision, expectedFolderRevision: expectedFolderRevision,
            bookSession: bookSession, folders: folders) { client, folder, requireCurrent in
            let scope = try DAVFileOriginalStageScope(profile: profile, grant: folder.grantID, direction: direction, original: original)
            let stage = try DAVFileOriginalStage(profileDirectory: profileDirectory, id: stageID, scope: scope, create: false, keys: keys)
            let prefix = try await stage.prepareContinuation(requireCurrent: requireCurrent)
            try await client.confirmFileDownloadVersion(original, under: folder.remote, direction: direction)
            var admittedWriter = false
            let receipt = try await client.readFileDownloadOriginal(original, under: folder.remote, direction: direction,
                continuation: prefix, stream: stream, requireCurrent: requireCurrent) { data in
                // This callback runs only after a fully admitted 206 response.
                if !admittedWriter {
                    try stage.enableContinuation(prefix)
                    admittedWriter = true
                }
                try stage.append(data)
            }
            try await stage.complete(receipt, requireCurrent: requireCurrent)
            return receipt
        }
    }

    func inspectFileDownloadTarget(_ original: DAVFileDownloadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL, stageID: UUID,
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys()) async throws -> DAVFileOriginalTarget {
        try requireFileTransferProfile(profileDirectory)
        let profile = configurationStore.revisionNamespace
        return try await withFileDownloadFolder(direction, expectedRevision: expectedRevision, expectedFolderRevision: expectedFolderRevision,
            bookSession: bookSession, folders: folders) { client, folder, requireCurrent in
            _ = try client.fileDownloadMember(original, under: folder.remote, direction: direction)
            let scope = try DAVFileOriginalStageScope(profile: profile, grant: folder.grantID, direction: direction, original: original)
            let stage = try DAVFileOriginalStage(profileDirectory: profileDirectory, id: stageID, scope: scope, create: false, keys: keys)
            let receipt = try await stage.verifiedOriginal(requireCurrent: requireCurrent)
            return try await folder.local.inspectOriginalTarget(original.name, verified: receipt, requireCurrent: requireCurrent)
        }
    }

    func prepareFileDownloadTarget(_ original: DAVFileDownloadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL, stageID: UUID, rememberMatching: Bool = false,
        names: DAVFileDownloadNameStore? = nil,
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys()) async throws -> DAVFileOriginalPreparation {
        try requireFileTransferProfile(profileDirectory)
        let profile = configurationStore.revisionNamespace
        return try await withFileDownloadFolder(direction, expectedRevision: expectedRevision, expectedFolderRevision: expectedFolderRevision,
            bookSession: bookSession, folders: folders) { client, folder, requireCurrent in
            _ = try client.fileDownloadMember(original, under: folder.remote, direction: direction)
            let scope = try DAVFileOriginalStageScope(profile: profile, grant: folder.grantID, direction: direction, original: original)
            let stage = try DAVFileOriginalStage(profileDirectory: profileDirectory, id: stageID, scope: scope, create: false, keys: keys)
            let name = DAVFileDownloadNameStore.Name(profile: profile, directory: profileDirectory, grantID: folder.grantID,
                direction: direction, leaf: original.name)
            let previous = try names?.acknowledged(name: name)
            if let previous, OpaqueUTF8Identity(previous.href) != OpaqueUTF8Identity(original.href.absoluteString) {
                return .occupied
            }
            return try await stage.prepareTarget(in: folder.local, name: original.name, rememberMatching: rememberMatching,
                predecessor: previous, requireCurrent: requireCurrent)
        }
    }

    func publishFileDownloadTarget(_ original: DAVFileDownloadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL, stageID: UUID,
        names: DAVFileDownloadNameStore? = nil,
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys()) async throws -> DAVFileOriginalPublication {
        try requireFileTransferProfile(profileDirectory)
        let profile = configurationStore.revisionNamespace
        return try await withFileDownloadFolder(direction, expectedRevision: expectedRevision, expectedFolderRevision: expectedFolderRevision,
            bookSession: bookSession, folders: folders) { client, folder, requireCurrent in
            _ = try client.fileDownloadMember(original, under: folder.remote, direction: direction)
            let scope = try DAVFileOriginalStageScope(profile: profile, grant: folder.grantID, direction: direction, original: original)
            let stage = try DAVFileOriginalStage(profileDirectory: profileDirectory, id: stageID, scope: scope, create: false, keys: keys)
            let name = DAVFileDownloadNameStore.Name(profile: profile, directory: profileDirectory, grantID: folder.grantID,
                direction: direction, leaf: original.name)
            let predecessor = try stage.downloadReplacementPredecessor()
            if predecessor == nil, let previous = try names?.acknowledged(name: name), previous.stageID != stageID {
                return .occupied
            }
            if let predecessor, OpaqueUTF8Identity(predecessor.href) != OpaqueUTF8Identity(original.href.absoluteString) {
                throw DAVError.resourceScopeRejected
            }
            let result = try await stage.publishTarget(in: folder.local, name: original.name,
                requireCurrentPredecessor: { expected in
                    guard let current = try names?.acknowledged(name: name) else { throw DAVFileOriginalStageError.held }
                    if current == expected { return }
                    guard current.stageID == stageID, try current == stage.confirmedDownload(original, direction: direction) else {
                        throw DAVFileOriginalStageError.held
                    }
                }, requireCurrent: requireCurrent)
            if result == .published, let names {
                try await requireCurrent()
                let proof = try stage.confirmedDownload(original, direction: direction)
                if let predecessor {
                    try names.promote(proof, replacing: predecessor, name: name)
                } else {
                    try names.recordFirst(proof, name: name)
                }
            }
            return result
        }
    }

    private func requireFileTransferProfile(_ profileDirectory: URL) throws {
        if let native = configurationStore as? DAVAccountFileStore,
           OpaqueUTF8Identity(native.file.deletingLastPathComponent().path) != OpaqueUTF8Identity(profileDirectory.standardizedFileURL.path) {
            throw DAVFileOriginalStageError.unsafeStorage
        }
    }

    func listFileUploadOriginals(_ direction: DAVFileFolderDirection, expectedRevision: String, expectedFolderRevision: UUID,
                                 bookSession: DAVBookSessionTicket, folders: DAVFileFolderGrantStore) async throws -> [DAVFileUploadOriginal] {
        let selection = try fileUploadSelection(direction, expectedRevision: expectedRevision, expectedFolderRevision: expectedFolderRevision,
                                                bookSession: bookSession, folders: folders)
        return try await selection.originals(requireCurrent: {
            _ = try await self.fileFolderContext(selection.authority, folders: folders)
        })
    }

    func readFileUploadOriginal(_ original: DAVFileUploadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, receive: (Data) async throws -> Void) async throws -> DAVFileOriginalRead {
        let selection = try fileUploadSelection(direction, expectedRevision: expectedRevision, expectedFolderRevision: expectedFolderRevision,
                                                bookSession: bookSession, folders: folders)
        return try await selection.read(original, requireCurrent: {
            _ = try await self.fileFolderContext(selection.authority, folders: folders)
        }, receive: receive)
    }

    func stageFileUploadOriginal(_ original: DAVFileUploadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL, stageID: UUID,
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys()) async throws -> DAVFileOriginalRead {
        try await withFileUploadStage(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
            resolveStage: { _ in stageID }, create: true, keys: keys) { stage, selection, requireCurrent in
            let receipt = try await selection.read(original, requireCurrent: requireCurrent) { data in
                try stage.append(data)
            }
            try await stage.complete(receipt, requireCurrent: requireCurrent)
            return receipt
        }
    }

    func verifyStagedFileUploadOriginal(_ original: DAVFileUploadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL, stageID: UUID,
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys()) async throws -> DAVFileOriginalRead {
        try await withFileUploadStage(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
            resolveStage: { _ in stageID }, create: false, keys: keys) { stage, _, requireCurrent in
            try await stage.verifiedOriginal(requireCurrent: requireCurrent)
        }
    }

    func stageNamedFileUploadOriginal(_ original: DAVFileUploadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL, mode: DAVFileUploadMode = .newName,
        names: DAVFileUploadNameStore = DAVFileUploadNameStore(),
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys()) async throws -> DAVFileNamedUploadStage {
        try requireFileTransferProfile(profileDirectory)
        let selection = try fileUploadSelection(direction, expectedRevision: expectedRevision, expectedFolderRevision: expectedFolderRevision,
                                                bookSession: bookSession, folders: folders)
        if mode == .recreate {
            let (_, _, folder) = try fileFolderContext(selection.authority, folders: folders)
            guard folder.applyDeletions else { throw DAVError.resourceScopeRejected }
        }
        let reserved = try names.reservation(profile: configurationStore.revisionNamespace, directory: profileDirectory,
                                             selection: selection, original: original, allowCreate: true, mode: mode)
        let receipt: DAVFileOriginalRead
        if reserved.newlyReserved {
            receipt = try await stageFileUploadOriginal(original, direction: direction, expectedRevision: expectedRevision,
                expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
                stageID: reserved.id, keys: keys)
        } else {
            receipt = try await verifyStagedFileUploadOriginal(original, direction: direction, expectedRevision: expectedRevision,
                expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
                stageID: reserved.id, keys: keys)
        }
        return DAVFileNamedUploadStage(id: reserved.id, receipt: receipt)
    }

    func prepareNextcloudFileUploadOriginal(_ original: DAVFileUploadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL,
        names: DAVFileUploadNameStore = DAVFileUploadNameStore(),
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys()) async throws -> DAVNextcloudFileUploadIntent {
        try await withNextcloudFileUploadStage(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
            names: names, keys: keys) { stage, _, client, intent, requireCurrent in
                try await stage.prepareNextcloudUpload(intent, client: client, requireCurrent: requireCurrent)
                return intent
            }
    }

    func sendNextcloudFileUploadOriginal(_ original: DAVFileUploadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL,
        names: DAVFileUploadNameStore = DAVFileUploadNameStore(),
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys(),
        writer: any DAVGenericFileUploadTransport = URLSessionDAVGenericFileUploadTransport()) async throws -> [Int: DAVNextcloudChunkReceipt] {
        try await withNextcloudFileUploadStage(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
            names: names, keys: keys) { stage, _, client, intent, requireCurrent in
                try await stage.prepareNextcloudUpload(intent, client: client, requireCurrent: requireCurrent)
                return try await stage.sendNextcloudParts(intent, client: client, writer: writer, requireCurrent: requireCurrent)
            }
    }

    func assembleNextcloudFileUploadOriginal(_ original: DAVFileUploadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL,
        names: DAVFileUploadNameStore = DAVFileUploadNameStore(),
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys(),
        writer: any DAVGenericFileUploadTransport = URLSessionDAVGenericFileUploadTransport(),
        stream: any DAVFileOriginalTransport = URLSessionDAVFileOriginalTransport()) async throws -> DAVNextcloudAssemblyResult {
        try await withNextcloudFileUploadStage(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
            names: names, keys: keys) { stage, _, client, intent, requireCurrent in
                try await stage.prepareNextcloudUpload(intent, client: client, requireCurrent: requireCurrent)
                return try await stage.assembleNextcloudParts(intent, client: client, writer: writer, stream: stream, requireCurrent: requireCurrent)
            }
    }

    func publishNextcloudFileUploadOriginal(_ original: DAVFileUploadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL,
        names: DAVFileUploadNameStore = DAVFileUploadNameStore(),
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys(),
        writer: any DAVGenericFileUploadTransport = URLSessionDAVGenericFileUploadTransport(),
        stream: any DAVFileOriginalTransport = URLSessionDAVFileOriginalTransport()) async throws -> DAVFileOriginalJobResult {
        try requireFileTransferProfile(profileDirectory)
        let selection = try fileUploadSelection(direction, expectedRevision: expectedRevision, expectedFolderRevision: expectedFolderRevision,
            bookSession: bookSession, folders: folders)
        let (_, _, folder) = try fileFolderContext(selection.authority, folders: folders)
        let mode = try names.automaticMode(profile: configurationStore.revisionNamespace, directory: profileDirectory,
            selection: selection, original: original, applyDeletions: folder.applyDeletions)
        return try await withNextcloudFileUploadStage(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
            names: names, keys: keys, mode: mode) { stage, selection, client, intent, requireCurrent in
                func currentReservation() throws -> DAVFileUploadNameStore.Reservation {
                    let current = try names.reservation(profile: self.configurationStore.revisionNamespace, directory: profileDirectory,
                        selection: selection, original: original, allowCreate: false, mode: mode)
                    guard current.id == stage.id, mode == .newName || current.predecessor != nil else {
                        throw DAVFileOriginalStageError.held
                    }
                    return current
                }
                let admitted = try currentReservation()
                return try await stage.publishNextcloudOriginal(intent, client: client, writer: writer, stream: stream,
                    replacing: mode == .replace ? admitted.predecessor : nil, allowExistingMatch: mode == .newName,
                    localOriginal: original.deletionWitness, requireCurrent: requireCurrent, verifySource: { receipt in
                        let source = try await selection.read(original, requireCurrent: requireCurrent, receive: { _ in })
                        guard source == receipt else { throw DAVFileOriginalStageError.digestMismatch }
                    }, requireReservedName: {
                        guard try currentReservation().predecessor == admitted.predecessor else { throw DAVFileOriginalStageError.held }
                    }, recordAcknowledged: { proof in
                        _ = try self.fileFolderContext(selection.authority, folders: folders)
                        let current = try currentReservation()
                        guard current.predecessor == admitted.predecessor else { throw DAVFileOriginalStageError.held }
                        try names.recordAcknowledged(proof, matching: current)
                        if mode != .newName { try names.promoteAcknowledgedUpload(proof, matching: current, mode: mode) }
                    })
            }
    }

    private func withNextcloudFileUploadStage<Result>(_ original: DAVFileUploadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL, names: DAVFileUploadNameStore, keys: any DAVSyncJournalKeyStore,
        mode: DAVFileUploadMode = .newName,
        operation: (DAVFileOriginalStage, DAVFileUploadSelection, DAVClient, DAVNextcloudFileUploadIntent,
                    @escaping @Sendable () async throws -> Void) async throws -> Result
    ) async throws -> Result {
        try requireFileTransferProfile(profileDirectory)
        let authority = DAVFileFolderAuthority(direction: direction, accountRevision: expectedRevision,
            folderRevision: expectedFolderRevision, bookSession: bookSession)
        let (configuration, _, folder) = try fileFolderContext(authority, folders: folders)
        guard direction.isUpload, configuration.kontoArt == .nextcloud, mode != .recreate || folder.applyDeletions, original.bytes > 0,
              original.bytes <= DAVNextcloudFileUploadIntent.maximumBytes else {
            throw DAVError.resourceScopeRejected
        }
        let named = try await stageNamedFileUploadOriginal(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders,
            profileDirectory: profileDirectory, mode: mode, names: names, keys: keys)
        return try await withFileUploadStage(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
            resolveStage: { selection in
                let current = try names.reservation(profile: configurationStore.revisionNamespace, directory: profileDirectory,
                    selection: selection, original: original, allowCreate: false, mode: mode)
                guard current.id == named.id else { throw DAVFileOriginalStageError.held }
                return current.id
            }, create: false, keys: keys) { stage, selection, requireCurrent in
                let (configuration, account, _) = try self.fileFolderContext(selection.authority, folders: folders)
                let client = try DAVClient(server: configuration.server, username: configuration.benutzer, password: account.credential.secret,
                    accountType: configuration.kontoArt, transport: self.transport)
                let intent = try client.nextcloudFileUploadIntent(name: original.name, under: selection.remote,
                    direction: direction, id: stage.id, bytes: original.bytes)
                return try await operation(stage, selection, client, intent, requireCurrent)
        }
    }

    func prepareGenericFileUploadOriginal(_ original: DAVFileUploadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL, mode: DAVFileUploadMode = .newName,
        names: DAVFileUploadNameStore = DAVFileUploadNameStore(),
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys()) async throws -> DAVGenericFileUploadIntent {
        try await withGenericFileUploadStage(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
            names: names, keys: keys, mode: mode) { stage, _, _, requireCurrent, makeIntent, requireAvailable in
            try await stage.prepareGenericUpload(requireCurrent: requireCurrent, makeIntent: makeIntent, requireAvailable: requireAvailable)
        }
    }

    func sendGenericFileUploadOriginal(_ original: DAVFileUploadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL, mode: DAVFileUploadMode = .newName,
        names: DAVFileUploadNameStore = DAVFileUploadNameStore(),
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys(),
        writer: any DAVGenericFileUploadTransport = URLSessionDAVGenericFileUploadTransport()) async throws {
        try await withGenericFileUploadStage(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
            names: names, keys: keys, mode: mode) { stage, _, client, requireCurrent, makeIntent, requireAvailable in
            try await stage.sendGenericUpload(requireCurrent: requireCurrent, makeIntent: makeIntent, requireAvailable: requireAvailable) { intent, count, body in
                try await writer.put(client.genericFileUploadRequest(intent, bytes: count), body: body)
            }
        }
    }

    func inspectStartedGenericFileUploadOriginal(_ original: DAVFileUploadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL, mode: DAVFileUploadMode = .newName,
        names: DAVFileUploadNameStore = DAVFileUploadNameStore(),
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys(),
        stream: any DAVFileOriginalTransport = URLSessionDAVFileOriginalTransport()) async throws -> DAVGenericFileUploadObservation {
        try await withGenericFileUploadStage(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
            names: names, keys: keys, mode: mode) { stage, _, client, requireCurrent, makeIntent, _ in
            try await stage.inspectStartedGenericUpload(requireCurrent: requireCurrent, makeIntent: makeIntent) { intent, receipt in
                try await client.inspectGenericFileUploadStage(intent, original: receipt, stream: stream, requireCurrent: requireCurrent)
            }
        }
    }

    func runGenericFileUploadOriginal(_ original: DAVFileUploadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL, mode explicitMode: DAVFileUploadMode? = nil,
        names: DAVFileUploadNameStore = DAVFileUploadNameStore(),
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys(),
        writer: any DAVGenericFileUploadTransport = URLSessionDAVGenericFileUploadTransport(),
        stream: any DAVFileOriginalTransport = URLSessionDAVFileOriginalTransport()) async throws -> DAVGenericFileUploadPublication {
        // Check the saved provider before any local upload reservation.
        try requireFileTransferProfile(profileDirectory)
        let authority = DAVFileFolderAuthority(direction: direction, accountRevision: expectedRevision,
            folderRevision: expectedFolderRevision, bookSession: bookSession)
        let (configuration, _, folder) = try fileFolderContext(authority, folders: folders)
        guard direction.isUpload, configuration.kontoArt == .genericDAV else { throw DAVError.resourceScopeRejected }
        let selection = DAVFileUploadSelection(folder: folder.local, grantID: folder.grantID, authority: authority, remote: folder.remote)
        let mode = try explicitMode ?? names.automaticMode(profile: configurationStore.revisionNamespace, directory: profileDirectory,
            selection: selection, original: original, applyDeletions: folder.applyDeletions)
        _ = try await stageNamedFileUploadOriginal(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
            mode: mode, names: names, keys: keys)
        return try await publishGenericFileUploadOriginal(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
            mode: mode, names: names, keys: keys, stream: stream, prepareAndSendWith: writer)
    }

    func publishGenericFileUploadOriginal(_ original: DAVFileUploadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL, mode: DAVFileUploadMode = .newName,
        names: DAVFileUploadNameStore = DAVFileUploadNameStore(),
        keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys(),
        stream: any DAVFileOriginalTransport = URLSessionDAVFileOriginalTransport(),
        prepareAndSendWith writer: (any DAVGenericFileUploadTransport)? = nil) async throws -> DAVGenericFileUploadPublication {
        try await withGenericFileUploadStage(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
            names: names, keys: keys, mode: mode) { stage, selection, client, requireCurrent, makeIntent, requireAvailable in
            func currentReservation() throws -> DAVFileUploadNameStore.Reservation {
                let reserved = try names.reservation(profile: self.configurationStore.revisionNamespace, directory: profileDirectory,
                    selection: selection, original: original, allowCreate: false, mode: mode)
                guard reserved.id == stage.id, mode == .newName || reserved.predecessor != nil else { throw DAVFileOriginalStageError.held }
                return reserved
            }
            let selected = try currentReservation()
            func matchExistingFinal() async throws -> DAVGenericFileUploadPublication {
                try await stage.matchGenericUploadFinal(requireCurrent: requireCurrent, makeIntent: makeIntent) { intent, receipt in
                    let current = try await selection.read(original, requireCurrent: requireCurrent, receive: { _ in })
                    guard current == receipt else { throw DAVFileOriginalStageError.digestMismatch }
                    return try await client.inspectGenericFileUploadFinal(intent, original: receipt, stream: stream,
                                                                          requireCurrent: requireCurrent)
                }
            }
            if writer != nil, mode == .newName, stage.hasGenericUploadMatch {
                return try await matchExistingFinal()
            }
            if let writer, try stage.needsGenericUploadSend() {
                do {
                    _ = try await stage.prepareGenericUpload(requireCurrent: requireCurrent, makeIntent: makeIntent,
                                                              requireAvailable: requireAvailable)
                } catch DAVError.conflict(status: 412) where mode == .newName {
                    return try await matchExistingFinal()
                }
                try await stage.sendGenericUpload(requireCurrent: requireCurrent, makeIntent: makeIntent,
                                                   requireAvailable: requireAvailable) { intent, count, body in
                    try await writer.put(client.genericFileUploadRequest(intent, bytes: count), body: body)
                }
            }
            return try await stage.publishGenericUpload(requireCurrent: requireCurrent, makeIntent: makeIntent,
                localOriginal: original.deletionWitness, verifySourceAndStage: { intent, receipt in
                let current = try await self.readFileUploadOriginal(original, direction: direction, expectedRevision: expectedRevision,
                    expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, receive: { _ in })
                guard current == receipt else { throw DAVFileOriginalStageError.digestMismatch }
                let observation = try await client.inspectGenericFileUploadStage(intent, original: receipt, stream: stream, requireCurrent: requireCurrent)
                guard case .verified(let stageTag) = observation else { throw DAVFileOriginalStageError.held }
                if mode == .replace { try DAVClient.requireTaggedFileUploadETag(stageTag) }
                return stageTag
            }, requireAvailable: { intent in
                if mode == .replace, let predecessor = selected.predecessor {
                    try DAVClient.requireTaggedFileUploadETag(predecessor.strongETag)
                    try await client.verifyGenericFileUploadPredecessor(predecessor, for: intent, stream: stream, requireCurrent: requireCurrent)
                } else {
                    try await requireAvailable(intent)
                }
            }, move: { intent, stageTag in
                try await requireCurrent()
                guard try currentReservation().predecessor == selected.predecessor else { throw DAVFileOriginalStageError.held }
                return try await client.moveGenericFileUploadStage(intent, stageTag: stageTag,
                    replacing: mode == .replace ? selected.predecessor : nil)
            }, inspectFinal: { intent, receipt in
                try await client.inspectGenericFileUploadFinal(intent, original: receipt, stream: stream, requireCurrent: requireCurrent)
            }, recordAcknowledged: { proof in
                _ = try self.fileFolderContext(selection.authority, folders: folders)
                let reserved = try currentReservation()
                guard reserved.predecessor == selected.predecessor else { throw DAVFileOriginalStageError.held }
                try names.recordAcknowledged(proof, matching: reserved)
                if mode != .newName { try names.promoteAcknowledgedUpload(proof, matching: reserved, mode: mode) }
            })
        }
    }

    func deletePublishedGenericFileUploadOriginal(named name: String, expectedStageID: UUID, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL,
        names: DAVFileUploadNameStore = DAVFileUploadNameStore(),
        stream: any DAVFileOriginalTransport = URLSessionDAVFileOriginalTransport()) async throws -> DAVFileUploadNameStore.DeletionPhase {
        try await deletePublishedFileUploadOriginal(named: name, expectedStageID: expectedStageID, direction: direction,
            expectedRevision: expectedRevision, expectedFolderRevision: expectedFolderRevision, bookSession: bookSession,
            folders: folders, profileDirectory: profileDirectory, provider: .genericDAV, names: names, stream: stream)
    }

    func deletePublishedNextcloudFileUploadOriginal(named name: String, expectedStageID: UUID, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL,
        names: DAVFileUploadNameStore = DAVFileUploadNameStore(),
        stream: any DAVFileOriginalTransport = URLSessionDAVFileOriginalTransport()) async throws -> DAVFileUploadNameStore.DeletionPhase {
        try await deletePublishedFileUploadOriginal(named: name, expectedStageID: expectedStageID, direction: direction,
            expectedRevision: expectedRevision, expectedFolderRevision: expectedFolderRevision, bookSession: bookSession,
            folders: folders, profileDirectory: profileDirectory, provider: .nextcloud, names: names, stream: stream)
    }

    private func deletePublishedFileUploadOriginal(named name: String, expectedStageID: UUID, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL, provider: DAVAccountType,
        names: DAVFileUploadNameStore, stream: any DAVFileOriginalTransport) async throws -> DAVFileUploadNameStore.DeletionPhase {
        try requireFileTransferProfile(profileDirectory)
        guard direction.isUpload else { throw DAVError.resourceScopeRejected }
        let authority = DAVFileFolderAuthority(direction: direction, accountRevision: expectedRevision,
            folderRevision: expectedFolderRevision, bookSession: bookSession)
        let (configuration, account, folder) = try fileFolderContext(authority, folders: folders)
        guard configuration.kontoArt == provider, folder.applyDeletions else { throw DAVError.resourceScopeRejected }
        let selection = DAVFileUploadSelection(folder: folder.local, grantID: folder.grantID, authority: authority, remote: folder.remote)
        let profile = configurationStore.revisionNamespace
        func currentDeletion() throws -> DAVFileUploadNameStore.Deletion {
            let (_, _, current) = try fileFolderContext(authority, folders: folders)
            guard current.applyDeletions, current.grantID == folder.grantID else { throw DAVError.resourceScopeRejected }
            return try names.deletion(profile: profile, directory: profileDirectory, selection: selection, name: name)
        }
        let deletion = try currentDeletion()
        let proof = deletion.proof
        guard proof.stageID == expectedStageID else { throw DAVFileOriginalStageError.held }
        guard let witness = proof.localOriginal else { throw DAVFileOriginalStageError.held }
        guard activeFileDeletions.insert(proof.stageID).inserted else { throw DAVFileOriginalStageError.busy }
        defer { activeFileDeletions.remove(proof.stageID) }
        func requireCurrent() throws {
            try Task.checkCancellation()
            guard try currentDeletion().proof == proof else { throw DAVFileOriginalStageError.held }
        }
        let client = try DAVClient(server: configuration.server, username: configuration.benutzer, password: account.credential.secret,
                                    accountType: configuration.kontoArt, transport: transport)
        // Only the canonical final member selected by the native grant is used.
        let intent = try client.publishedFileDeletionIntent(proof, name: name, under: folder.remote, direction: direction)
        if deletion.phase == nil {
            try await selection.requireOriginalMissing(witness, requireCurrent: requireCurrent)
            try await client.verifyPublishedFileBeforeDeletion(intent, stream: stream, requireCurrent: requireCurrent)
            try requireCurrent()
            let begin = try names.beginDeletion(deletion)
            if begin.newlyStarted {
                try await selection.requireOriginalMissing(witness, requireCurrent: requireCurrent)
                let active = try currentDeletion()
                guard active.proof == proof, active.phase == .attempting else { throw DAVFileOriginalStageError.held }
                try await client.deletePublishedFile(intent)
                try requireCurrent()
                _ = try names.acknowledgeDeletion(begin.operation)
            }
        }
        try requireCurrent()
        try await client.requirePublishedFileAbsent(intent, requireCurrent: requireCurrent)
        try requireCurrent()
        let observed = try names.observeDeletionAbsence(try currentDeletion())
        guard let phase = observed.phase else { throw DAVSyncJournalError.invalidTransition }
        return phase
    }

    private func withGenericFileUploadStage<Result>(_ original: DAVFileUploadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket, folders: DAVFileFolderGrantStore,
        profileDirectory: URL, names: DAVFileUploadNameStore, keys: any DAVSyncJournalKeyStore, mode: DAVFileUploadMode = .newName,
        operation: (DAVFileOriginalStage, DAVFileUploadSelection, DAVClient, @escaping @Sendable () async throws -> Void, (UUID) throws -> DAVGenericFileUploadIntent,
                    (DAVGenericFileUploadIntent) async throws -> Void) async throws -> Result
    ) async throws -> Result {
        func lookup(_ selection: DAVFileUploadSelection) throws -> DAVFileUploadNameStore.Reservation {
            try names.reservation(profile: configurationStore.revisionNamespace, directory: profileDirectory,
                                  selection: selection, original: original, allowCreate: false, mode: mode)
        }
        return try await withFileUploadStage(original, direction: direction, expectedRevision: expectedRevision,
            expectedFolderRevision: expectedFolderRevision, bookSession: bookSession, folders: folders, profileDirectory: profileDirectory,
            resolveStage: { selection in
                try lookup(selection).id
            }, create: false, keys: keys) { stage, selection, requireCurrent in
            let (configuration, account, folder) = try self.fileFolderContext(selection.authority, folders: folders)
            guard configuration.kontoArt == .genericDAV, mode != .recreate || folder.applyDeletions else { throw DAVError.resourceScopeRejected }
            let client = try DAVClient(server: configuration.server, username: configuration.benutzer, password: account.credential.secret,
                                       accountType: configuration.kontoArt, transport: self.transport)
            return try await operation(stage, selection, client, requireCurrent, { id in
                try client.genericFileUploadIntent(name: original.name, under: selection.remote, direction: direction, id: id)
            }, { intent in
                try await requireCurrent()
                if mode == .replace {
                    guard let predecessor = try lookup(selection).predecessor else { throw DAVFileOriginalStageError.held }
                    try await client.requireGenericFileUploadPredecessor(predecessor, for: intent)
                } else {
                    try await client.requireAvailableGenericFileUploadName(intent)
                }
            })
        }
    }

    private func withFileUploadStage<Result>(_ original: DAVFileUploadOriginal, direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, profileDirectory: URL, resolveStage: (DAVFileUploadSelection) throws -> UUID,
        create: Bool, keys: any DAVSyncJournalKeyStore,
        operation: (DAVFileOriginalStage, DAVFileUploadSelection, @escaping @Sendable () async throws -> Void) async throws -> Result
    ) async throws -> Result {
        try requireFileTransferProfile(profileDirectory)
        let selection = try fileUploadSelection(direction, expectedRevision: expectedRevision, expectedFolderRevision: expectedFolderRevision,
                                                bookSession: bookSession, folders: folders)
        let requireCurrent: @Sendable () async throws -> Void = {
            _ = try await self.fileFolderContext(selection.authority, folders: folders)
            try selection.requireCurrentOriginal(original)
        }
        try await requireCurrent()
        let scope = try DAVFileOriginalStageScope(profile: configurationStore.revisionNamespace, selection: selection, original: original)
        let stageID = try resolveStage(selection)
        let stage = try DAVFileOriginalStage(profileDirectory: profileDirectory, id: stageID, scope: scope, create: create, keys: keys)
        return try await operation(stage, selection, requireCurrent)
    }

    private func fileUploadSelection(_ direction: DAVFileFolderDirection, expectedRevision: String, expectedFolderRevision: UUID,
                                     bookSession: DAVBookSessionTicket, folders: DAVFileFolderGrantStore) throws -> DAVFileUploadSelection {
        guard direction.isUpload else { throw DAVError.resourceScopeRejected }
        let authority = DAVFileFolderAuthority(direction: direction, accountRevision: expectedRevision,
                                               folderRevision: expectedFolderRevision, bookSession: bookSession)
        let (_, _, folder) = try fileFolderContext(authority, folders: folders)
        return DAVFileUploadSelection(folder: folder.local, grantID: folder.grantID, authority: authority, remote: folder.remote)
    }

    private struct FileFolder {
        let remote: [String]
        let grantID: UUID
        let local: DAVFileLocalFolder
        let applyDeletions: Bool
    }

    private func withFileDownloadFolder<Result>(_ direction: DAVFileFolderDirection, expectedRevision: String,
        expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket, folders: DAVFileFolderGrantStore,
        operation: (DAVClient, FileFolder, @Sendable () async throws -> Void) async throws -> Result) async throws -> Result {
        guard !direction.isUpload else { throw DAVError.resourceScopeRejected }
        let authority = DAVFileFolderAuthority(direction: direction, accountRevision: expectedRevision,
                                               folderRevision: expectedFolderRevision, bookSession: bookSession)
        let (configuration, account, folder) = try fileFolderContext(authority, folders: folders)
        let client = try DAVClient(server: configuration.server, username: configuration.benutzer, password: account.credential.secret,
            accountType: configuration.kontoArt, transport: transport)
        let result = try await operation(client, folder, { _ = try await self.fileFolderContext(authority, folders: folders) })
        _ = try fileFolderContext(authority, folders: folders)
        return result
    }

    private func fileFolderContext(_ authority: DAVFileFolderAuthority, folders: DAVFileFolderGrantStore)
        throws -> (DAVAccountConfiguration, DAVFileFolderAccount, FileFolder) {
        let direction = authority.direction
        try Task.checkCancellation()
        try bookAdmission.validate(authority.bookSession, fileFolders: true)
        let current = try snapshot()
        guard current.revision == authority.accountRevision, let configuration = current.configuration,
              let account = try fileFolderAccount(current) else { throw DAVAccountError.conflict }
        let status = try folders.status(namespace: configurationStore.revisionNamespace, direction: direction, account: account)
        guard status.revision == authority.folderRevision, status.configured,
              let components = status.remoteComponents, let grant = status.grantID, let local = status.localFolder else {
            throw DAVFileFolderGrantError.staleEditor
        }
        guard status.folderAvailable else { throw DAVFileFolderError.directoryChanged }
        try validateFileFolderSelection(expectedRevision: authority.accountRevision, bookSession: authority.bookSession)
        return (configuration, account, FileFolder(remote: components, grantID: grant, local: local, applyDeletions: status.applyDeletions))
    }

    public func chooseAndSaveFileFolder(_ components: [String], direction: DAVFileFolderDirection,
        expectedRevision: String, expectedFolderRevision: UUID?, bookSession: DAVBookSessionTicket,
        folders: DAVFileFolderGrantStore, select: @MainActor @Sendable () async throws -> URL?) async throws -> DAVFileFolderGrantStatus? {
        try validateFileFolderSelection(expectedRevision: expectedRevision, bookSession: bookSession)
        let namespace = configurationStore.revisionNamespace
        let validateEditor = { try folders.requireEditor(namespace: namespace, direction: direction, revision: expectedFolderRevision) }
        try validateEditor()
        guard let selection = try await prepareFileFolderSelection(components, direction: direction,
            expectedRevision: expectedRevision, bookSession: bookSession, validateEditor: validateEditor, select: select) else { return nil }

        let current = try snapshot()
        guard current.revision == selection.accountRevision,
              let account = try fileFolderAccount(current) else { throw DAVAccountError.conflict }
        let result = try bookAdmission.withCurrent(selection.bookSession, fileFolders: true) {
            try folders.save(selection, namespace: namespace, account: account, expectedRevision: expectedFolderRevision)
        }
        try validateFileFolderSelection(expectedRevision: expectedRevision, bookSession: bookSession)
        return result
    }

    public func setFileFolderApplyDeletions(_ enabled: Bool, direction: DAVFileFolderDirection, expectedRevision: String,
        expectedFolderRevision: UUID, bookSession: DAVBookSessionTicket, folders: DAVFileFolderGrantStore) throws -> DAVFileFolderGrantStatus {
        try validateFileFolderSelection(expectedRevision: expectedRevision, bookSession: bookSession)
        let current = try snapshot()
        guard current.revision == expectedRevision, let account = try fileFolderAccount(current) else { throw DAVAccountError.conflict }
        let result = try bookAdmission.withCurrent(bookSession, fileFolders: true) {
            try folders.setApplyDeletions(enabled, namespace: configurationStore.revisionNamespace, direction: direction,
                                          account: account, expectedRevision: expectedFolderRevision)
        }
        try validateFileFolderSelection(expectedRevision: expectedRevision, bookSession: bookSession)
        return result
    }

    public func revokeFileFolder(_ direction: DAVFileFolderDirection, expectedRevision: String, expectedFolderRevision: UUID,
        bookSession: DAVBookSessionTicket, folders: DAVFileFolderGrantStore) throws -> DAVFileFolderGrantStatus {
        try validateFileFolderSelection(expectedRevision: expectedRevision, bookSession: bookSession)
        let result = try bookAdmission.withCurrent(bookSession, fileFolders: true) {
            try folders.revoke(namespace: configurationStore.revisionNamespace, direction: direction, expectedRevision: expectedFolderRevision)
        }
        try validateFileFolderSelection(expectedRevision: expectedRevision, bookSession: bookSession)
        return result
    }

    public func discover(expectedRevision: String) async throws -> DAVAccountDiscovery {
        let before = try snapshot()
        guard before.revision == expectedRevision else { throw DAVAccountError.conflict }
        guard let configuration = before.configuration, configuration.davAktiv else { throw DAVAccountError.notActive }
        guard let secret = before.secret, !secret.isEmpty else { throw DAVAccountError.missingPassword }
        // A refresh cannot leave old capabilities authorized while its network work suspends.
        revokeLeases(); discoveryGeneration &+= 1; cachedDiscovery = nil
        let refreshGeneration = discoveryGeneration
        let client = try DAVClient(server: configuration.server, username: configuration.benutzer,
            password: secret, accountType: configuration.kontoArt,
            transport: DAVAccountDeadlineTransport(base: transport, deadline: ProcessInfo.processInfo.systemUptime + 60))
        var calendars: [DAVCollection] = [], books: [DAVCollection] = []
        var code = "none"
        func collectionsOrUnavailable(_ kind: DAVKind) async throws -> ([DAVCollection], DAVError?) {
            do { return (try await client.collections(for: kind), nil) }
            catch let error as DAVError where [.homeMissing, .httpStatus(404), .httpStatus(405)].contains(error) {
                return ([], error)
            }
        }
        do {
            let calendar = try await collectionsOrUnavailable(.calendar)
            calendars = calendar.0
            // Check between service discovery calls as well as after the final await.
            guard refreshGeneration == discoveryGeneration, try snapshot().revision == before.revision else { throw DAVAccountError.conflict }
            let addressbook = try await collectionsOrUnavailable(.addressbook)
            books = addressbook.0
            guard refreshGeneration == discoveryGeneration, try snapshot().revision == before.revision else { throw DAVAccountError.conflict }
            if let unavailable = calendar.1 ?? addressbook.1 {
                if calendars.isEmpty && books.isEmpty { try await client.verifyFileRoot() }
                else { code = Self.code(unavailable) }
            }
        } catch is CancellationError { throw CancellationError() }
        catch { code = Self.code(error) }
        guard refreshGeneration == discoveryGeneration, try snapshot().revision == before.revision else { throw DAVAccountError.conflict }
        let partial = code != "none" && (!calendars.isEmpty || !books.isEmpty)
        let result = status(before, calendars: calendars, books: books, checked: true, error: code)
        let discovery = DAVAccountDiscovery(status: result, reachable: code == "none" || partial, partial: partial)
        cachedDiscovery = discovery
        return discovery
    }
    private func revokeLeases() {
        leaseGeneration &+= 1
        for active in leases.values { active.gate?.revoke() }
        leases.removeAll()
    }
    private func stableLeaseSnapshot() throws -> Snapshot {
        let first = try snapshot(), second = try snapshot()
        guard first.revision == second.revision else { throw DAVAccountLeaseError.bindingChanged }
        return second
    }
    private func selectedLeaseSources(_ requested: [String], snapshot: Snapshot) throws -> [DAVCollection] {
        guard let cached = cachedDiscovery, cached.status.revision == snapshot.revision,
              cached.status.connectivityChecked, cached.status.errorCode == "none", cached.reachable, !cached.partial else {
            throw DAVAccountLeaseError.discoveryRequired
        }
        guard (1...100).contains(requested.count) else { throw DAVAccountLeaseError.invalidSelection }
        var available: [OpaqueUTF8Identity: DAVCollection] = [:], selected = Set<OpaqueUTF8Identity>()
        guard let configuration = snapshot.configuration else { throw DAVAccountError.notActive }
        let validator = try DAVClient(server: configuration.server, username: configuration.benutzer, password: "", accountType: configuration.kontoArt)
        for source in cached.status.calendars {
            let path: Data, canonical: URL
            do {
                path = try DAVClient.recoveryPath(source.href.absoluteString)
                canonical = try validator.sameOriginURL(source.href.absoluteString)
            } catch { throw DAVAccountLeaseError.invalidSelection }
            guard source.uid.utf8.count <= 1024, source.kind == .calendar, path.last == 47,
                  OpaqueUTF8Identity(source.uid) == OpaqueUTF8Identity(DAVClient.sourceID(kind: source.kind, href: source.href, accountType: configuration.kontoArt)),
                  OpaqueUTF8Identity(canonical.absoluteString) == OpaqueUTF8Identity(source.href.absoluteString),
                  available.updateValue(source, forKey: OpaqueUTF8Identity(source.uid)) == nil else { throw DAVAccountLeaseError.invalidSelection }
        }
        return try requested.map { uid in
            guard uid.utf8.count <= 1024, selected.insert(OpaqueUTF8Identity(uid)).inserted, let source = available[OpaqueUTF8Identity(uid)] else { throw DAVAccountLeaseError.invalidSelection }
            return source
        }
    }
    private func fingerprint(_ sources: [DAVCollection]) -> String {
        let fields = sources.flatMap { [$0.uid, $0.href.absoluteString, $0.kind.rawValue, $0.supportsVtodo ? "vtodo-on" : "vtodo-off"] }
        return SHA256.hash(data: OpaqueUTF8Identity(parts: fields).bytes).map { String(format: "%02x", $0) }.joined()
    }
    private func leaseContext(_ snapshot: Snapshot) throws -> (DAVAccountConfiguration, String) {
        guard let configuration = snapshot.configuration, configuration.davAktiv else { throw DAVAccountError.notActive }
        guard !configuration.briefkastenAktiv else { throw DAVAccountError.unsupportedFeature }
        guard let secret = snapshot.secret, !secret.isEmpty, secret.utf8.count <= 16_384 else { throw DAVAccountError.missingPassword }
        return (configuration, secret)
    }
    /// Must be called synchronously BEFORE native work is enqueued. Initially closed; account
    /// setup/status/discovery remain available without granting any integrated book admission.
    public nonisolated func captureBookSession() throws -> DAVBookSessionTicket { try bookAdmission.capture() }
    public nonisolated func captureFileBookSession() throws -> DAVBookSessionTicket { try bookAdmission.capture(fileFolders: true) }

    // AtomicStore is serialized by its native host on the main actor.
    @MainActor public func completeInitialFileBook(_ book: NativeBookRestore.InitialFileBook, presentationID: UUID) throws {
        try Task.checkCancellation()
        guard let fileBookDirectory else { throw DAVAccountLeaseError.bindingChanged }
        try NativeBookRestore.verifyInitialFileBook(book, presentationID: presentationID, directory: fileBookDirectory)
        try Task.checkCancellation()
        try bookAdmission.openInitialFileBook()
    }
    /// Closes synchronously and revokes starts before any actor await. Caller then awaits the
    /// registry barrier before restore preparation/publication under its existing storage owner.
    public nonisolated func suspendBookAdmission() throws -> DAVBookTransitionTicket { try bookAdmission.suspend() }
    public func awaitBookSuspension(_ transition: DAVBookTransitionTicket) throws {
        try bookAdmission.validateSuspended(transition); revokeLeases()
    }
    /// Closed native restore proof only: the helper binds actual saved evidence and verified
    /// operation-specific UI handoff to this exact transition. Namespace never leaves the service.
    public func completeRestoredBookTransition(_ transition: DAVBookTransitionTicket, handoff: NativeBookRestore.Handoff) throws {
        guard handoff.committed.prepared.transition == transition else { throw DAVAccountLeaseError.bindingChanged }
        let confirmation = try DAVBookHandoffConfirmation(transition: transition, savedEvidence: handoff.committed.evidence,
            accountStoreNamespace: configurationStore.revisionNamespace)
        try completeBookTransition(transition, confirmation: confirmation)
    }
    /// No public proof constructor/decoder. NativeBookRestore's closed handoff is the only
    /// production issuer; actual saved bytes/epoch and successful UI apply are prerequisites.
    public func completeBookTransition(_ transition: DAVBookTransitionTicket, confirmation: DAVBookHandoffConfirmation) throws {
        try bookAdmission.validateSuspended(transition)
        guard OpaqueUTF8Identity(confirmation.accountStoreNamespace) == OpaqueUTF8Identity(configurationStore.revisionNamespace) else { throw DAVAccountLeaseError.bindingChanged }
        revokeLeases()
        try bookAdmission.reopen(transition, confirmation: confirmation)
    }
    /// Current WK/session loss must close synchronously BEFORE any actor work is queued.
    /// Terminal in every phase; a previously queued handoff cannot reopen this instance.
    public nonisolated func invalidateBookAdmission() { bookAdmission.invalidateAnyState() }
    /// Uncertain publication/UI outcome never reopens this instance, even with an old proof.
    public nonisolated func blockBookAdmission(_ transition: DAVBookTransitionTicket) throws { try bookAdmission.block(transition) }

    /// Native metadata/session pin. Captured book ticket is mandatory; no implicit recapture.
    public func pinForSync(expectedRevision: String, orderedCalendarUIDs: [String], signer: DAVAccountBindingSigner, bookSession: DAVBookSessionTicket) async throws -> DAVSyncAccountLease {
        try bookAdmission.validate(bookSession)
        // Reject stale/invalid UI input before an await can alter any lease registry state.
        let before = try stableLeaseSnapshot()
        guard before.revision == expectedRevision else { throw DAVAccountError.conflict }
        _ = try leaseContext(before)
        _ = try selectedLeaseSources(orderedCalendarUIDs, snapshot: before)
        let generation = leaseGeneration, discovery = discoveryGeneration
        try await signer.ensureCurrent()
        try bookAdmission.validate(bookSession)
        guard generation == leaseGeneration, discovery == discoveryGeneration else { throw DAVAccountLeaseError.bindingChanged }
        let current = try stableLeaseSnapshot()
        guard current.revision == expectedRevision else { throw DAVAccountError.conflict }
        let (configuration, secret) = try leaseContext(current)
        let sources = try selectedLeaseSources(orderedCalendarUIDs, snapshot: current)
        let now = leaseClock()
        guard now.isFinite, now >= 0, (now + 300).isFinite else { throw DAVAccountLeaseError.expired }
        for active in leases.values where active.expires <= now { active.gate?.revoke() }
        leases = leases.filter { $0.value.expires > now }
        guard leases.count < 16 else { throw DAVAccountLeaseError.capacity }
        let stable = try signer.bind(configuration: configuration, secret: secret, storeNamespace: configurationStore.revisionNamespace)
        let binding = DAVSyncAccountLeaseBinding(calendars: sources, accountIdentity: try configuration.identity.storageKey,
            persistentAccountBinding: stable, sessionRevision: current.revision, discoveryFingerprint: fingerprint(sources))
        let handle = DAVSyncAccountLease(owner: leaseOwner, id: UUID())
        let gate = readClock.map { DAVReadLeaseGate(signer: signer, expires: now + 300, clock: $0, admission: bookAdmission, bookSession: bookSession) }
        if let gate { try signer.registerReadGate(gate); try bookAdmission.register(gate, ticket: bookSession) }
        try bookAdmission.withCurrent(bookSession) {
            leases[handle.id] = ActiveLease(binding: binding, signer: signer, generation: generation, discoveryGeneration: discovery, expires: now + 300, gate: gate, bookSession: bookSession)
        }
        return handle
    }
    public func revalidate(_ handle: DAVSyncAccountLease) async throws {
        guard handle.owner == leaseOwner, let active = leases[handle.id] else { throw DAVAccountLeaseError.invalidLease }
        do {
            try bookAdmission.validate(active.bookSession)
            try await active.signer.ensureCurrent()
            try bookAdmission.validate(active.bookSession)
            guard let present = leases[handle.id], present.generation == active.generation,
                  present.discoveryGeneration == active.discoveryGeneration, leaseGeneration == active.generation,
                  discoveryGeneration == active.discoveryGeneration else { throw DAVAccountLeaseError.invalidLease }
            let now = leaseClock()
            guard now.isFinite, now >= 0, now < active.expires else { throw DAVAccountLeaseError.expired }
            try active.gate?.checkState()
            let current = try stableLeaseSnapshot(), (configuration, secret) = try leaseContext(current)
            guard current.revision == active.binding.sessionRevision else { throw DAVAccountLeaseError.bindingChanged }
            let sources = try selectedLeaseSources(active.binding.calendars.map(\.uid), snapshot: current)
            guard fingerprint(sources) == active.binding.discoveryFingerprint,
                  try active.signer.bind(configuration: configuration, secret: secret, storeNamespace: configurationStore.revisionNamespace) == active.binding.persistentAccountBinding else {
                throw DAVAccountLeaseError.bindingChanged
            }
            try bookAdmission.validate(active.bookSession)
        } catch { leases[handle.id]?.gate?.revoke(); leases.removeValue(forKey: handle.id); throw error }
    }
    public func binding(_ handle: DAVSyncAccountLease) async throws -> DAVSyncAccountLeaseBinding {
        try await revalidate(handle)
        guard let active = leases[handle.id] else { throw DAVAccountLeaseError.invalidLease }; return active.binding
    }
    public func release(_ handle: DAVSyncAccountLease) {
        guard handle.owner == leaseOwner else { return }
        leases[handle.id]?.gate?.revoke(); leases.removeValue(forKey: handle.id)
    }

    public struct LeaseReport {
        public let source: DAVCollection, resources: [DAVResource]
    }
    private func reserveRead(_ handle: DAVSyncAccountLease) throws -> (ActiveLease, UUID) {
        guard readClock != nil else { throw DAVAccountLeaseError.unsupportedClock }
        guard handle.owner == leaseOwner, let active = leases[handle.id], active.gate != nil else { throw DAVAccountLeaseError.invalidLease }
        guard transport is any DispatchFencedHTTPTransport else { throw DAVAccountLeaseError.unsupportedTransport }
        guard activeReads.count < 4, activeReads[handle.id] == nil else { throw DAVAccountLeaseError.capacity }
        let token = UUID(); activeReads[handle.id] = token; return (active, token)
    }
    private func readClient(_ handle: DAVSyncAccountLease, sourceUID: String, token: UUID, deadline: TimeInterval) throws -> (DAVClient, DAVCollection) {
        guard activeReads[handle.id] == token, let active = leases[handle.id], let base = transport as? any DispatchFencedHTTPTransport,
              let source = active.binding.calendars.first(where: { OpaqueUTF8Identity($0.uid) == OpaqueUTF8Identity(sourceUID) }) else { throw DAVAccountLeaseError.invalidSelection }
        let current = try stableLeaseSnapshot(), (configuration, secret) = try leaseContext(current)
        guard current.revision == active.binding.sessionRevision,
              try active.signer.bind(configuration: configuration, secret: secret, storeNamespace: configurationStore.revisionNamespace) == active.binding.persistentAccountBinding else { throw DAVAccountLeaseError.bindingChanged }
        let wrapper = DAVLeaseReadTransport(service: self, lease: handle, sourceUID: sourceUID, token: token, deadline: deadline, base: base)
        let client = try DAVClient(server: configuration.server, username: configuration.benutzer, password: secret,
            accountType: configuration.kontoArt, transport: wrapper)
        return (client, source)
    }
    /// Native read-only foundations; not a sync result, write permit or journal resolution.
    public func readReport(_ handle: DAVSyncAccountLease, sourceUID: String) async throws -> LeaseReport {
        guard !sourceUID.isEmpty, sourceUID.utf8.count <= 1024 else { throw DAVAccountLeaseError.invalidSelection }
        try Task.checkCancellation()
        guard let readClock else { throw DAVAccountLeaseError.unsupportedClock }
        let deadline = readClock.now() + 60
        try await revalidate(handle)
        let (_, token) = try reserveRead(handle)
        defer { activeReads.removeValue(forKey: handle.id) }
        let (client, source) = try readClient(handle, sourceUID: sourceUID, token: token, deadline: deadline)
        let resources = try await client.reportScoped(in: source)
        try Task.checkCancellation(); try await revalidate(handle)
        guard activeReads[handle.id] == token else { throw DAVAccountLeaseError.invalidLease }
        guard readClock.now() < deadline else { throw DAVError.timeout }
        return LeaseReport(source: source, resources: resources)
    }
    public func readResource(_ handle: DAVSyncAccountLease, sourceUID: String, href: URL, maximumBytes: Int = DAVClient.itemLimit) async throws -> DAVResourceRead {
        guard !sourceUID.isEmpty, sourceUID.utf8.count <= 1024 else { throw DAVAccountLeaseError.invalidSelection }
        try Task.checkCancellation()
        guard let readClock else { throw DAVAccountLeaseError.unsupportedClock }
        let deadline = readClock.now() + 60
        try await revalidate(handle)
        let (_, token) = try reserveRead(handle)
        defer { activeReads.removeValue(forKey: handle.id) }
        let (client, source) = try readClient(handle, sourceUID: sourceUID, token: token, deadline: deadline)
        let result = try await client.getResource(href: href, in: source, maximumBytes: maximumBytes)
        try Task.checkCancellation(); try await revalidate(handle)
        guard activeReads[handle.id] == token else { throw DAVAccountLeaseError.invalidLease }
        guard readClock.now() < deadline else { throw DAVError.timeout }
        return result
    }
    internal func authorizeRead(_ handle: DAVSyncAccountLease, sourceUID: String, token: UUID, deadline: TimeInterval, request: BoundedHTTPRequest) async throws -> (BoundedHTTPRequest, DAVReadDispatchAuthorization) {
        guard !sourceUID.isEmpty, sourceUID.utf8.count <= 1024 else { throw DAVAccountLeaseError.invalidSelection }
        try Task.checkCancellation(); try await revalidate(handle)
        guard activeReads[handle.id] == token, let active = leases[handle.id], let gate = active.gate,
              let source = active.binding.calendars.first(where: { OpaqueUTF8Identity($0.uid) == OpaqueUTF8Identity(sourceUID) }) else { throw DAVAccountLeaseError.invalidLease }
        let path = try DAVClient.recoveryPath(request.url.absoluteString), sourcePath = try DAVClient.recoveryPath(source.href.absoluteString)
        guard request.method == "REPORT" ? path == sourcePath : request.method == "GET" && path.count > sourcePath.count && path.starts(with: sourcePath) else { throw DAVAccountLeaseError.invalidSelection }
        let current = try stableLeaseSnapshot()
        guard current.revision == active.binding.sessionRevision else {
            gate.revoke(); leases.removeValue(forKey: handle.id); throw DAVAccountLeaseError.bindingChanged
        }
        let configuration = try leaseContext(current).0
        let validator = try DAVClient(server: configuration.server, username: configuration.benutzer, password: "", accountType: configuration.kontoArt)
        _ = try validator.sameOriginURL(request.url.absoluteString)
        let remaining = min(deadline, active.expires) - gate.clock.now()
        guard remaining > 0 else { throw DAVError.timeout }
        let bounded = BoundedHTTPRequest(url: request.url, method: request.method, headers: request.headers, body: request.body,
            timeout: min(request.timeout, remaining), maximumResponseBytes: request.maximumResponseBytes)
        return (bounded, try DAVReadDispatchAuthorization(gate: gate, deadline: deadline, request: bounded))
    }
    internal func finishReadResponse(_ handle: DAVSyncAccountLease, token: UUID) async throws {
        try Task.checkCancellation(); try await revalidate(handle)
        guard activeReads[handle.id] == token else { throw DAVAccountLeaseError.invalidLease }
    }

    public static func code(_ error: Error) -> String {
        if let error = error as? DAVAccountError {
            switch error {
            case .invalidConfiguration: return "invalid_config"
            case .missingPassword: return "app_password_missing"
            case .conflict: return "conflict"
            case .notActive: return "not_active"
            case .unsupportedFeature: return "unsupported_feature"
            case .verificationFailed: return "verification_failed"
            case .storageUnavailable: return "native_operation_failed"
            case .credentialUnavailable: return "secret_service_unavailable"
            }
        }
        if error is DAVCredentialError { return "secret_service_unavailable" }
        if let error = error as? DAVError {
            switch error {
            case .unauthorized: return "http_401"
            case .forbidden: return "http_403"
            case .conflict(let status), .httpStatus(let status): return "http_\(status)"
            case .timeout: return "timeout"
            case .invalidConfiguration: return "invalid_config"
            case .originRejected, .malformedXML, .partialMultistatus, .incompleteReport,
                 .reportOutsideCollection, .invalidResponse, .responseTooLarge: return "invalid_response"
            default: return "nextcloud_error"
            }
        }
        if let error = error as? URLError { return error.code == .timedOut ? "timeout" : "network_error" }
        return "native_operation_failed"
    }
}

/// A single discovery deadline covers redirects, principal/home fallbacks and both DAV kinds.
private struct DAVAccountDeadlineTransport: BoundedHTTPTransport {
    let base: any BoundedHTTPTransport
    let deadline: TimeInterval
    func send(_ request: BoundedHTTPRequest) async throws -> BoundedHTTPResponse {
        try Task.checkCancellation()
        let remaining = deadline - ProcessInfo.processInfo.systemUptime
        guard remaining > 0 else { throw DAVError.timeout }
        let bounded = BoundedHTTPRequest(url: request.url, method: request.method, headers: request.headers,
            body: request.body, timeout: min(remaining, request.timeout), maximumResponseBytes: request.maximumResponseBytes)
        let response = try await base.send(bounded)
        try Task.checkCancellation()
        guard ProcessInfo.processInfo.systemUptime <= deadline else { throw DAVError.timeout }
        return response
    }
}

/// The wrapper never rewrites auth: every redirect uses the same local immutable DAVClient.
private struct DAVLeaseReadTransport: BoundedHTTPTransport {
    let service: DAVAccountService, lease: DAVSyncAccountLease, sourceUID: String, token: UUID, deadline: TimeInterval
    let base: any DispatchFencedHTTPTransport
    func send(_ request: BoundedHTTPRequest) async throws -> BoundedHTTPResponse {
        let (bounded, authorization) = try await service.authorizeRead(lease, sourceUID: sourceUID, token: token, deadline: deadline, request: request)
        let response = try await base.send(bounded, authorization: authorization)
        try authorization.checkResponseDeadline()
        try await service.finishReadResponse(lease, token: token)
        try authorization.checkResponseDeadline()
        return response
    }
}
