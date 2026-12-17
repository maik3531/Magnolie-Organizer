import CryptoKit
import Darwin
import Foundation

internal enum DAVFileOriginalStageError: Error, Equatable {
    case unsafeStorage, busy, corrupt, held, incomplete, sizeMismatch, digestMismatch
}

internal struct DAVFileOriginalStageScope {
    fileprivate enum Purpose: Equatable {
        case download, upload

        var directoryPrefix: String {
            switch self {
            case .download: return "DAVOriginal-"
            case .upload: return "DAVUploadOriginal-"
            }
        }

        var keyDomain: String {
            switch self {
            case .download: return "Magnolie-file-DAV-original-stage-v1"
            case .upload: return "Magnolie-file-DAV-upload-original-stage-v1"
            }
        }
    }

    let size: Int64
    fileprivate let identity: Data
    fileprivate let version: Data
    fileprivate let hasTag: Bool
    fileprivate let purpose: Purpose

    init(profile: String, grant: UUID, direction: DAVFileFolderDirection, original: DAVFileDownloadOriginal) throws {
        guard !profile.isEmpty, (direction == .photoDownload || direction == .videoDownload), original.size >= 0 else {
            throw DAVFileOriginalStageError.corrupt
        }
        size = original.size
        let fields = Self.versionFields(of: original, direction: direction)
        version = OpaqueUTF8Identity(parts: fields).bytes
        hasTag = original.strongETag != nil
        identity = OpaqueUTF8Identity(parts: [profile, grant.uuidString] + fields).bytes
        purpose = .download
    }

    init(profile: String, selection: DAVFileUploadSelection, original: DAVFileUploadOriginal) throws {
        let direction = selection.authority.direction
        guard !profile.isEmpty, direction.isUpload else { throw DAVFileOriginalStageError.corrupt }
        let fields = [direction.rawValue, String(selection.remote.count)] + selection.remote + original.stageVersion
        size = original.bytes
        version = OpaqueUTF8Identity(parts: fields).bytes
        identity = OpaqueUTF8Identity(parts: [profile, selection.grantID.uuidString] + fields).bytes
        hasTag = false
        purpose = .upload
    }

    fileprivate static func versionFields(of original: DAVFileDownloadOriginal, direction: DAVFileFolderDirection) -> [String] {
        [direction.rawValue, original.href.absoluteString, String(original.size), original.strongETag ?? ""]
    }
}

internal struct DAVFileOriginalPrefix: Equatable {
    let bytes: Int64
    let sha256: String
}

internal struct DAVFileDownloadStageLookup: Equatable, Sendable {
    let id: UUID
    let reserved: Bool
}

internal enum DAVFileDownloadStageState: Equatable, Sendable {
    case empty, receiving, verified, targetPrepared
}

internal enum DAVFileOriginalJobResult: Equatable, Sendable {
    case matched, occupied, published
}

internal enum DAVNextcloudAssemblyResult: Equatable {
    case matched
    case acknowledged(strongStageETag: String)
}

internal struct DAVFileOriginalTargetReservation {
    let intent: DAVFileOriginalTargetIntent
    fileprivate init(intent: DAVFileOriginalTargetIntent) { self.intent = intent }
}

internal struct DAVGenericFileUploadIntent: Equatable, Sendable {
    let id: UUID
    let final: URL
    let stage: URL

    fileprivate var binding: Data {
        Data(SHA256.hash(data: OpaqueUTF8Identity(parts: [final.absoluteString, stage.absoluteString]).bytes))
    }
}

internal enum DAVGenericFileUploadObservation: Equatable, Sendable {
    case missing
    case verified(strongETag: String)
}

internal enum DAVGenericFileUploadPublication: Equatable, Sendable {
    case published(acknowledgedStrongETag: String?)
    case matched
}

internal struct DAVAcknowledgedFileUpload: Codable, Equatable {
    let stageID: UUID
    let finalURL: String
    let strongETag: String
    let bytes: Int64
    let sha256: String
    let localOriginal: DAVFileUploadWitness?

    fileprivate init(stageID: UUID, final: URL, strongETag: String, original: DAVFileOriginalRead, localOriginal: DAVFileUploadWitness?) {
        self.stageID = stageID
        self.finalURL = final.absoluteString
        self.strongETag = strongETag
        self.bytes = original.bytes
        self.sha256 = original.sha256
        self.localOriginal = localOriginal
    }

    static func == (lhs: Self, rhs: Self) -> Bool {
        lhs.stageID == rhs.stageID && lhs.bytes == rhs.bytes && lhs.sha256 == rhs.sha256 && lhs.localOriginal == rhs.localOriginal
            && OpaqueUTF8Identity(lhs.finalURL) == OpaqueUTF8Identity(rhs.finalURL)
            && OpaqueUTF8Identity(lhs.strongETag) == OpaqueUTF8Identity(rhs.strongETag)
    }
}

internal typealias DAVOriginalUploadBody = (_ write: (Data) async throws -> Void) async throws -> Void

internal protocol DAVGenericFileUploadTransport {
    func put(_ request: URLRequest, body: DAVOriginalUploadBody) async throws -> BoundedHTTPResponse
}

/// One unpublished original. Encrypted blocks are immutable and synced before
/// the authenticated head advances. An unacknowledged block never extends it.
internal final class DAVFileOriginalStage {
    static let blockBytes = 1024 * 1024
    internal struct Continuation {
        fileprivate let owner: UUID
        fileprivate let head: Data
        fileprivate let version: Data
        let bytes: Int64
        let hash: SHA256

        func matches(_ original: DAVFileDownloadOriginal, direction: DAVFileFolderDirection) -> Bool {
            version == OpaqueUTF8Identity(parts: DAVFileOriginalStageScope.versionFields(of: original, direction: direction)).bytes
        }
    }

    private struct RetiredBlocks: Codable {
        let generation: UUID?
        let bytes: Int64
    }

    private struct GenericUploadReservation: Codable {
        let id: UUID
        let binding: Data
        var started: Bool?
        var publicationBlocked: Bool?
        var publication: UploadPublication?
    }

    private struct UploadPublication: Codable {
        let stageTag: Data
        var ack: UploadMoveAcknowledgement?
    }

    private struct UploadMoveAcknowledgement: Codable {
        let tag: Data?
        let localOriginal: DAVFileUploadWitness?
    }

    private final class UploadBodyUse {
        private let lock = NSLock()
        private var started = false
        private var completed = false
        private var repeated = false

        func begin() throws {
            try lock.withLock {
                guard !started else {
                    repeated = true
                    throw DAVFileOriginalStageError.held
                }
                started = true
            }
        }

        func complete() {
            lock.withLock { completed = true }
        }

        var didComplete: Bool { lock.withLock { completed && !repeated } }
    }

    private struct Head: Codable {
        var format = 1
        var bytes: Int64 = 0
        var sha256: String?
        var target: DAVFileOriginalTargetIntent?
        var matchedTarget: MatchedTarget?
        var generation: UUID?
        var retired: RetiredBlocks?
        var genericUpload: GenericUploadReservation?
        var genericUploadMatch: Data?
        var nextcloudUpload: NextcloudUploadReservation?
        var nextcloudUploadMatch: Data?
    }

    private struct NextcloudUploadReservation: Codable {
        let binding: Data
        var predecessorDigest: Data?
        var acknowledged = false
        var assembly: NextcloudAssembly?
        var publication: UploadPublication?
    }

    private struct NextcloudAssembly: Codable {
        struct Acknowledgement: Codable { let tagDigest: Data? }
        var acknowledgement: Acknowledgement?
    }

    private struct NextcloudPart: Codable, Equatable {
        enum Phase: String, Codable { case sending, acknowledged, confirmed }
        let phase: Phase
        let tag: Data?
    }

    private struct MatchedTarget: Codable {
        let folder: DAVFileLocalFolder
        let name: String
    }

    private let scope: DAVFileOriginalStageScope
    let id: UUID
    private let folder: URL
    private let key: DAVSyncJournalKey
    private let domain: Data
    private let directoryFD: Int32
    private let lockFD: Int32
    private let directoryIdentity: stat
    private let lockIdentity: stat
    private let owner = UUID()
    private var writerEnabled: Bool
    private var head = Head()
    private var expected: Data?
    private var tail = Data()
    private var held = false

    static func nativeKeys() -> any DAVSyncJournalKeyStore {
        KeychainDAVSyncJournalKeyStore(operations: SystemDAVKeychainOperations(),
            service: "io.gitlab.maik3531.MagnolieOrganizer.macOSBeta.file-dav-stage.v1")
    }

    static func lookupDownload(profileDirectory: URL, scope: DAVFileOriginalStageScope,
                               keys: any DAVSyncJournalKeyStore) throws -> DAVFileDownloadStageLookup {
        guard scope.purpose == .download else { throw DAVFileOriginalStageError.held }
        let path = try checkedProfilePath(profileDirectory)
        let id = downloadStageID(profilePath: path, scope: scope)
        let identity = stageIdentity(purpose: scope.purpose, profilePath: path, id: id)
        do {
            _ = try keys.load(namespace: hex(SHA256.hash(data: identity)), allowCreate: false)
            // The key still reserves the identity even if the directory has
            // vanished. The native open must verify the sealed stage separately.
            return DAVFileDownloadStageLookup(id: id, reserved: true)
        } catch DAVSyncJournalError.missingKey {
            return DAVFileDownloadStageLookup(id: id, reserved: false)
        }
    }

    static func isStableDownloadID(_ id: UUID) -> Bool {
        id.uuid.6 >> 4 == 8
    }

    private static func downloadStageID(profilePath: String, scope: DAVFileOriginalStageScope) -> UUID {
        let name = OpaqueUTF8Identity(parts: ["Magnolie-DAV-download-stage-id-v1", profilePath]).bytes + scope.identity
        var bytes = Array(SHA256.hash(data: name).prefix(16))
        // A custom UUID separates this stable address from existing v4 stage IDs.
        bytes[6] = (bytes[6] & 0x0f) | 0x80
        bytes[8] = (bytes[8] & 0x3f) | 0x80
        return UUID(uuid: (bytes[0], bytes[1], bytes[2], bytes[3], bytes[4], bytes[5], bytes[6], bytes[7],
                           bytes[8], bytes[9], bytes[10], bytes[11], bytes[12], bytes[13], bytes[14], bytes[15]))
    }

    private static func stageIdentity(purpose: DAVFileOriginalStageScope.Purpose, profilePath: String, id: UUID) -> Data {
        OpaqueUTF8Identity(parts: [purpose.keyDomain, profilePath, id.uuidString]).bytes
    }

    private static func checkedProfilePath(_ profileDirectory: URL) throws -> String {
        // Foundation standardization can turn /private/var into the /var
        // symlink. Preserve the native path before the kernel checks it.
        let path = profileDirectory.path
        guard profileDirectory.isFileURL, path.hasPrefix("/"), !path.contains("\0"), !path.contains("//"),
              profileDirectory.host.map({ $0.isEmpty || $0.lowercased() == "localhost" }) ?? true,
              !path.split(separator: "/").contains(where: { $0 == "." || $0 == ".." }) else {
            throw DAVFileOriginalStageError.unsafeStorage
        }
        return path
    }

    init(profileDirectory: URL, id: UUID, scope: DAVFileOriginalStageScope, create: Bool,
         keys: any DAVSyncJournalKeyStore = DAVFileOriginalStage.nativeKeys()) throws {
        self.scope = scope
        self.id = id
        writerEnabled = create
        let profilePath = try Self.checkedProfilePath(profileDirectory)
        let profileFD = open(profilePath, O_RDONLY | O_DIRECTORY | O_NOFOLLOW_ANY | O_CLOEXEC)
        guard profileFD >= 0 else { throw DAVFileOriginalStageError.unsafeStorage }
        defer { close(profileFD) }
        var profileInfo = stat()
        guard fstat(profileFD, &profileInfo) == 0, Self.privateDirectory(profileInfo) else { throw DAVFileOriginalStageError.unsafeStorage }

        let stageIdentity = Self.stageIdentity(purpose: scope.purpose, profilePath: profilePath, id: id)
        let namespace = Self.hex(SHA256.hash(data: stageIdentity))
        let stableDownload = scope.purpose == .download && Self.isStableDownloadID(id)
        if stableDownload {
            guard id == Self.downloadStageID(profilePath: profilePath, scope: scope) else { throw DAVFileOriginalStageError.held }
        }
        let reservedKey: DAVSyncJournalKey?
        if stableDownload && create {
            // A stale free lookup cannot reuse another writer's reservation.
            // Keep the new key even if mkdir or the first head write fails.
            let newKey = try keys.load(namespace: namespace, allowCreate: true)
            guard newKey.newlyCreated else { throw DAVFileOriginalStageError.held }
            reservedKey = newKey
        } else {
            reservedKey = nil
        }
        let name = scope.purpose.directoryPrefix + id.uuidString
        folder = profileDirectory.appendingPathComponent(name, isDirectory: true)
        if create {
            guard mkdirat(profileFD, name, mode_t(0o700)) == 0 else { throw DAVFileOriginalStageError.held }
            guard fsync(profileFD) == 0 else { throw DAVFileOriginalStageError.unsafeStorage }
        }
        let directory = openat(profileFD, name, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        guard directory >= 0 else { throw DAVFileOriginalStageError.unsafeStorage }
        var transferred = false
        defer { if !transferred { close(directory) } }
        var directoryInfo = stat()
        guard fstat(directory, &directoryInfo) == 0, Self.privateDirectory(directoryInfo) else { throw DAVFileOriginalStageError.unsafeStorage }
        let lockFlags = O_RDWR | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK
        let lease = openat(directory, "stage.lock", create ? lockFlags | O_CREAT | O_EXCL : lockFlags, mode_t(0o600))
        guard lease >= 0 else { throw DAVFileOriginalStageError.unsafeStorage }
        defer { if !transferred { close(lease) } }
        var lockInfo = stat()
        guard fstat(lease, &lockInfo) == 0, Self.privateFile(lockInfo) else { throw DAVFileOriginalStageError.unsafeStorage }
        guard flock(lease, LOCK_EX | LOCK_NB) == 0 else { throw DAVFileOriginalStageError.busy }
        guard !create || fsync(directory) == 0 else { throw DAVFileOriginalStageError.unsafeStorage }
        key = try reservedKey ?? keys.load(namespace: namespace, allowCreate: create)
        domain = stageIdentity + key.id + Data(SHA256.hash(data: scope.identity))
        directoryFD = directory
        lockFD = lease
        directoryIdentity = directoryInfo
        lockIdentity = lockInfo
        transferred = true
        try checkLease()
        if create {
            try persist(head)
        } else {
            try reopen()
        }
    }

    deinit { close(lockFD); close(directoryFD) }

    private static func privateDirectory(_ info: stat) -> Bool {
        info.st_uid == getuid() && info.st_mode & mode_t(S_IFMT) == mode_t(S_IFDIR) && info.st_mode & 0o077 == 0
    }

    private static func privateFile(_ info: stat) -> Bool {
        info.st_uid == getuid() && info.st_nlink == 1 && info.st_mode & mode_t(S_IFMT) == mode_t(S_IFREG) && info.st_mode & 0o077 == 0
    }

    private static func sameFile(_ first: stat, _ second: stat) -> Bool {
        first.st_dev == second.st_dev && first.st_ino == second.st_ino &&
            first.st_birthtimespec.tv_sec == second.st_birthtimespec.tv_sec && first.st_birthtimespec.tv_nsec == second.st_birthtimespec.tv_nsec
    }

    private func checkLease() throws {
        guard !held else { throw DAVFileOriginalStageError.held }
        let named = open(folder.path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW_ANY | O_CLOEXEC)
        guard named >= 0 else { throw DAVFileOriginalStageError.unsafeStorage }
        defer { close(named) }
        var directory = stat(), lock = stat()
        guard fstat(named, &directory) == 0, Self.privateDirectory(directory), Self.sameFile(directory, directoryIdentity),
              fstatat(directoryFD, "stage.lock", &lock, AT_SYMLINK_NOFOLLOW) == 0,
              Self.privateFile(lock), Self.sameFile(lock, lockIdentity) else { throw DAVFileOriginalStageError.unsafeStorage }
    }

    private var headURL: URL { folder.appendingPathComponent("head.enc") }

    private func readCiphertext(_ file: URL, maximum: Int) throws -> Data? {
        try checkLease()
        let bytes = try AtomicStore.read(file, maximumBytes: maximum)
        try checkLease()
        return bytes
    }

    private func reopen() throws {
        guard let bytes = try readCiphertext(headURL, maximum: 4096) else { throw DAVFileOriginalStageError.corrupt }
        let decoded = try JSONDecoder().decode(Head.self, from: decrypt(bytes, field: "head"))
        guard (decoded.format == 1 && decoded.generation == nil && decoded.retired == nil)
                || (decoded.format == 2 && scope.purpose == .download && !scope.hasTag && decoded.generation != nil) else {
            throw DAVFileOriginalStageError.corrupt
        }
        guard (0...scope.size).contains(decoded.bytes),
              decoded.target == nil || (scope.purpose == .download && decoded.sha256 != nil),
              decoded.matchedTarget == nil || (scope.purpose == .download && decoded.sha256 != nil && decoded.target == nil),
              decoded.genericUploadMatch == nil || (scope.purpose == .upload && decoded.sha256 != nil &&
                  decoded.genericUploadMatch?.count == 32 && decoded.genericUpload?.started != true),
              (decoded.nextcloudUpload == nil && decoded.nextcloudUploadMatch == nil) ||
                  (scope.purpose == .upload && decoded.sha256 != nil && decoded.genericUpload == nil && decoded.genericUploadMatch == nil),
              decoded.nextcloudUpload == nil || (decoded.nextcloudUpload?.binding.count == 32 && decoded.nextcloudUploadMatch == nil),
              decoded.nextcloudUploadMatch == nil || decoded.nextcloudUploadMatch?.count == 32,
              decoded.genericUpload == nil || (scope.purpose == .upload && decoded.sha256 != nil
                                                && decoded.genericUpload?.binding.count == 32) else {
            throw DAVFileOriginalStageError.corrupt
        }
        if let assembly = decoded.nextcloudUpload?.assembly {
            guard decoded.nextcloudUpload?.acknowledged == true,
                  assembly.acknowledgement?.tagDigest == nil || assembly.acknowledgement?.tagDigest?.count == 32 else {
                throw DAVFileOriginalStageError.corrupt
            }
        }
        if let predecessor = decoded.nextcloudUpload?.predecessorDigest, predecessor.count != 32 {
            throw DAVFileOriginalStageError.corrupt
        }
        if let publication = decoded.nextcloudUpload?.publication {
            guard decoded.nextcloudUpload?.assembly?.acknowledgement != nil, publication.stageTag.count == 32,
                  publication.ack?.tag == nil || publication.ack?.tag?.count == 32,
                  publication.ack?.localOriginal == nil || publication.ack?.tag != nil else {
                throw DAVFileOriginalStageError.corrupt
            }
        }
        if let upload = decoded.genericUpload {
            guard upload.publicationBlocked != true || (upload.started == true && upload.publication == nil) else {
                throw DAVFileOriginalStageError.corrupt
            }
            if let publication = upload.publication {
                guard upload.started == true, publication.stageTag.count == 32,
                      publication.ack?.tag == nil || publication.ack?.tag?.count == 32,
                      publication.ack?.localOriginal == nil || publication.ack?.tag != nil else {
                    throw DAVFileOriginalStageError.corrupt
                }
            }
        }
        if let retired = decoded.retired {
            guard decoded.bytes == 0, decoded.sha256 == nil, decoded.target == nil, retired.generation != decoded.generation,
                  (0...scope.size).contains(retired.bytes), retired.bytes % Int64(Self.blockBytes) == 0 else {
                throw DAVFileOriginalStageError.corrupt
            }
        }
        if let target = decoded.target {
            guard target.hasPrivateName, target.publication == nil || target.file != nil else {
                throw DAVFileOriginalStageError.corrupt
            }
            if let predecessor = target.predecessor {
                guard predecessor.stageID != id, predecessor.target.bytes == predecessor.bytes, predecessor.bytes >= 0 else {
                    throw DAVFileOriginalStageError.corrupt
                }
            }
        }
        if let sha = decoded.sha256 {
            guard decoded.bytes == scope.size, sha.utf8.count == 64,
                  sha.utf8.allSatisfy({ (48...57).contains($0) || (97...102).contains($0) }) else {
                throw DAVFileOriginalStageError.corrupt
            }
        } else if decoded.bytes % Int64(Self.blockBytes) != 0 {
            throw DAVFileOriginalStageError.corrupt
        }
        let descriptor = openat(directoryFD, "head.enc", O_RDWR | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK)
        guard descriptor >= 0 else { throw DAVFileOriginalStageError.unsafeStorage }
        defer { close(descriptor) }
        var info = stat()
        guard fstat(descriptor, &info) == 0, Self.privateFile(info), fsync(descriptor) == 0,
              fcntl(descriptor, F_FULLFSYNC) == 0, fsync(directoryFD) == 0,
              try readCiphertext(headURL, maximum: 4096) == bytes else {
            throw DAVFileOriginalStageError.unsafeStorage
        }
        head = decoded
        expected = bytes
    }

    private func encrypt(_ data: Data, field: String) throws -> Data {
        let sealed = try AES.GCM.seal(data, using: SymmetricKey(data: key.bytes), authenticating: domain + Data(field.utf8))
        guard let bytes = sealed.combined else { throw DAVFileOriginalStageError.corrupt }
        return bytes
    }

    private func decrypt(_ data: Data, field: String) throws -> Data {
        do {
            let sealed = try AES.GCM.SealedBox(combined: data)
            return try AES.GCM.open(sealed, using: SymmetricKey(data: key.bytes), authenticating: domain + Data(field.utf8))
        } catch { throw DAVFileOriginalStageError.corrupt }
    }

    private func requireCurrentHead() throws {
        guard try readCiphertext(headURL, maximum: 4096) == expected else { throw DAVFileOriginalStageError.held }
    }

    private func persist(_ next: Head) throws {
        try requireCurrentHead()
        let encrypted = try encrypt(JSONEncoder().encode(next), field: "head")
        try AtomicStore.write(encrypted, to: headURL) { point in
            try self.checkLease()
            if point == "before-rename" { try self.requireCurrentHead() }
        }
        guard try readCiphertext(headURL, maximum: 4096) == encrypted else { throw DAVFileOriginalStageError.held }
        expected = encrypted
        head = next
    }

    private static func blockField(_ offset: Int64, generation: UUID?) -> String {
        if let generation { return "generation-\(generation.uuidString)-block-\(offset)" }
        return "block-\(offset)"
    }

    private func writeBlock(_ data: Data, offset: Int64) throws {
        try requireCurrentHead()
        let field = Self.blockField(offset, generation: head.generation)
        let ciphertext = try encrypt(data, field: field)
        let name = field + ".enc"
        let fd = openat(directoryFD, name, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, mode_t(0o600))
        guard fd >= 0 else { throw DAVFileOriginalStageError.held }
        defer { close(fd) }
        try FileHandle(fileDescriptor: fd, closeOnDealloc: false).write(contentsOf: ciphertext)
        guard fsync(fd) == 0, fcntl(fd, F_FULLFSYNC) == 0, fsync(directoryFD) == 0,
              try readCiphertext(folder.appendingPathComponent(name), maximum: Self.blockBytes + 28) == ciphertext else {
            throw DAVFileOriginalStageError.unsafeStorage
        }
    }

    func append(_ bytes: Data) throws {
        guard writerEnabled, head.sha256 == nil else { throw DAVFileOriginalStageError.held }
        guard !bytes.isEmpty, bytes.count <= Self.blockBytes,
              Int64(bytes.count) <= scope.size - head.bytes - Int64(tail.count) else { throw DAVFileOriginalStageError.sizeMismatch }
        try checkLease()
        tail.append(bytes)
        guard tail.count >= Self.blockBytes else { return }
        if scope.purpose == .download, Self.isStableDownloadID(id),
           Int64(Self.blockBytes) == scope.size - head.bytes {
            // Until EOF is admitted, the last block remains outstanding even
            // when the original ends exactly on a block boundary.
            return
        }
        do {
            try writeBlock(Data(tail.prefix(Self.blockBytes)), offset: head.bytes)
            var next = head
            next.bytes += Int64(Self.blockBytes)
            try persist(next)
            tail = Data(tail.dropFirst(Self.blockBytes))
        } catch {
            held = true
            throw error
        }
    }

    func complete(_ receipt: DAVFileOriginalRead, requireCurrent: () async throws -> Void) async throws {
        guard writerEnabled, head.sha256 == nil else { throw DAVFileOriginalStageError.held }
        guard receipt.bytes == scope.size, Int64(tail.count) == scope.size - head.bytes else {
            throw DAVFileOriginalStageError.incomplete
        }
        do {
            try await requireCurrent()
            if !tail.isEmpty { try writeBlock(tail, offset: head.bytes) }
            let readback = try await digest(bytes: receipt.bytes, requireCurrent: requireCurrent)
            guard readback == receipt.sha256 else { throw DAVFileOriginalStageError.digestMismatch }
            var completed = head
            completed.bytes = receipt.bytes
            completed.sha256 = readback
            try persist(completed)
            tail.removeAll()
        } catch {
            held = true
            throw error
        }
    }

    func durablePrefix(requireCurrent: () async throws -> Void) async throws -> DAVFileOriginalPrefix {
        let bytes = head.bytes
        let hash = try await digest(bytes: bytes, requireCurrent: requireCurrent)
        return DAVFileOriginalPrefix(bytes: bytes, sha256: hash)
    }

    func restartUnversioned(requireCurrent: () async throws -> Void) async throws {
        try await requireCurrent()
        guard scope.purpose == .download, !scope.hasTag, !writerEnabled, head.sha256 == nil, head.target == nil else {
            throw DAVFileOriginalStageError.held
        }
        do {
            if head.retired == nil {
                let retired = RetiredBlocks(generation: head.generation, bytes: head.bytes)
                // Zero progress and a fresh block domain become durable before
                // any cleanup. Previously sealed bytes cannot enter the new GET.
                try persist(Head(format: 2, generation: UUID(), retired: retired))
            }
            guard let retired = head.retired else { throw DAVFileOriginalStageError.held }
            var offset: Int64 = 0
            while offset <= retired.bytes, offset < scope.size {
                try await requireCurrent()
                let count = Int(min(Int64(Self.blockBytes), scope.size - offset))
                try discardRetiredBlock(offset: offset, count: count, generation: retired.generation)
                offset += Int64(count)
            }
            try await requireCurrent()
            guard fsync(directoryFD) == 0 else { throw DAVFileOriginalStageError.unsafeStorage }
            var empty = head
            empty.retired = nil
            try persist(empty)
            writerEnabled = true
        } catch {
            held = true
            throw error
        }
    }

    private func discardRetiredBlock(offset: Int64, count: Int, generation: UUID?) throws {
        try requireCurrentHead()
        let field = Self.blockField(offset, generation: generation)
        let name = field + ".enc"
        let fd = openat(directoryFD, name, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC)
        if fd < 0, errno == ENOENT { return }
        guard fd >= 0 else { throw DAVFileOriginalStageError.unsafeStorage }
        defer { close(fd) }
        var opened = stat()
        guard fstat(fd, &opened) == 0, Self.privateFile(opened), opened.st_size == Int64(count + 28) else {
            throw DAVFileOriginalStageError.corrupt
        }
        let file = FileHandle(fileDescriptor: fd, closeOnDealloc: false)
        guard let ciphertext = try file.read(upToCount: count + 28), ciphertext.count == count + 28,
              try file.read(upToCount: 1)?.isEmpty != false, try decrypt(ciphertext, field: field).count == count else {
            throw DAVFileOriginalStageError.corrupt
        }
        try requireCurrentHead()
        var named = stat()
        guard fstatat(directoryFD, name, &named, AT_SYMLINK_NOFOLLOW) == 0, Self.privateFile(named), Self.sameFile(opened, named),
              opened.st_size == named.st_size,
              opened.st_ctimespec.tv_sec == named.st_ctimespec.tv_sec, opened.st_ctimespec.tv_nsec == named.st_ctimespec.tv_nsec,
              unlinkat(directoryFD, name, 0) == 0 else { throw DAVFileOriginalStageError.unsafeStorage }
    }

    // The returned SHA state was formed from exactly the sealed prefix. It
    // cannot by itself open a writer or authorize a network range.
    func prepareContinuation(requireCurrent: () async throws -> Void) async throws -> Continuation {
        guard !writerEnabled, scope.hasTag, head.sha256 == nil, head.bytes > 0, head.bytes < scope.size,
              let expected else { throw DAVFileOriginalStageError.held }
        let bytes = head.bytes
        let hash = try await readHash(bytes: bytes, requireCurrent: requireCurrent)
        guard self.expected == expected, !writerEnabled else { throw DAVFileOriginalStageError.held }
        return Continuation(owner: owner, head: expected, version: scope.version, bytes: bytes, hash: hash)
    }

    func enableContinuation(_ proof: Continuation) throws {
        try requireCurrentHead()
        guard !writerEnabled, proof.owner == owner, proof.head == expected, proof.bytes == head.bytes else {
            throw DAVFileOriginalStageError.held
        }
        writerEnabled = true
    }

    func verifiedOriginal(requireCurrent: () async throws -> Void) async throws -> DAVFileOriginalRead {
        guard let expectedDigest = head.sha256 else { throw DAVFileOriginalStageError.incomplete }
        let result = try await durablePrefix(requireCurrent: requireCurrent)
        guard result.sha256 == expectedDigest else { throw DAVFileOriginalStageError.digestMismatch }
        return DAVFileOriginalRead(bytes: result.bytes, sha256: result.sha256)
    }

    func downloadJobState() throws -> DAVFileDownloadStageState {
        try requireCurrentHead()
        guard scope.purpose == .download else { throw DAVFileOriginalStageError.held }
        if head.sha256 == nil { return head.bytes == 0 ? .empty : .receiving }
        guard let target = head.target else { return .verified }
        guard target.file != nil else { throw DAVFileOriginalStageError.held }
        return .targetPrepared
    }

    func enableEmptyDownload() throws {
        guard try downloadJobState() == .empty, scope.hasTag, !writerEnabled else { throw DAVFileOriginalStageError.held }
        // No discarded bytes or new durable rights: the caller still needs
        // the actual full conditional response before any append.
        writerEnabled = true
    }

    // The HEAD proves absence at one instant. This record only reserves a
    // private stage identity; it cannot authorize writing the final name.
    func prepareNextcloudUpload(_ intent: DAVNextcloudFileUploadIntent, client: DAVClient, replacing predecessor: DAVAcknowledgedFileUpload? = nil,
                                requireCurrent: () async throws -> Void) async throws {
        guard scope.purpose == .upload, head.genericUpload == nil, head.genericUploadMatch == nil, head.nextcloudUploadMatch == nil else {
            throw DAVFileOriginalStageError.held
        }
        let receipt = try await verifiedOriginal(requireCurrent: requireCurrent)
        guard intent.id == id, intent.bytes == receipt.bytes else { throw DAVFileOriginalStageError.held }
        let binding = nextcloudBinding(intent, sha256: receipt.sha256)
        let predecessorDigest = predecessor.map { version in
            let identity = OpaqueUTF8Identity(parts: ["Magnolie-DAV-Nextcloud-predecessor-v1",
                version.stageID.uuidString, version.finalURL, version.strongETag, String(version.bytes), version.sha256])
            return Data(SHA256.hash(data: identity.bytes))
        }
        if let saved = head.nextcloudUpload {
            // After promotion a same-version pass resolves the new current name,
            // rather than the old predecessor. That path can only read the final.
            guard saved.binding == binding, saved.acknowledged,
                  saved.predecessorDigest == predecessorDigest || (predecessor == nil && saved.publication?.ack?.tag != nil) else {
                throw DAVFileOriginalStageError.held
            }
            return
        }
        try await client.requireAvailableNextcloudUploadNames(intent, replacing: predecessor, requireCurrent: requireCurrent)
        try await requireCurrent()
        guard head.nextcloudUpload == nil, head.nextcloudUploadMatch == nil, head.genericUpload == nil, head.genericUploadMatch == nil else {
            throw DAVFileOriginalStageError.held
        }
        var starting = head
        starting.nextcloudUpload = NextcloudUploadReservation(binding: binding, predecessorDigest: predecessorDigest)
        do {
            try persist(starting)
            try await requireCurrent()
            try await client.createNextcloudUploadCollection(intent, requireCurrent: requireCurrent)
            try await requireCurrent()
            var ready = head
            ready.nextcloudUpload?.acknowledged = true
            try persist(ready)
        } catch {
            held = true
            throw error
        }
    }

    private func nextcloudBinding(_ intent: DAVNextcloudFileUploadIntent, sha256: String) -> Data {
        let identity = OpaqueUTF8Identity(parts: ["Magnolie-DAV-Nextcloud-collection-v1", id.uuidString,
            String(intent.bytes), sha256, intent.collection.absoluteString, intent.assemblySource.absoluteString,
            intent.stage.absoluteString, intent.final.absoluteString])
        return Data(SHA256.hash(data: identity.bytes))
    }

    private func nextcloudUploadOriginal(_ intent: DAVNextcloudFileUploadIntent) throws -> DAVFileOriginalRead {
        try requireCurrentHead()
        guard intent.id == id, intent.bytes == head.bytes, let sha256 = head.sha256,
              head.nextcloudUpload?.acknowledged == true, head.nextcloudUpload?.binding == nextcloudBinding(intent, sha256: sha256) else {
            throw DAVFileOriginalStageError.held
        }
        return DAVFileOriginalRead(bytes: intent.bytes, sha256: sha256)
    }

    func assembleNextcloudParts(_ intent: DAVNextcloudFileUploadIntent, client: DAVClient,
        writer: any DAVGenericFileUploadTransport, stream: any DAVFileOriginalTransport, replacing predecessor: DAVAcknowledgedFileUpload? = nil,
        requireCurrent: () async throws -> Void) async throws -> DAVNextcloudAssemblyResult {
        let original = try nextcloudUploadOriginal(intent)
        guard head.nextcloudUpload?.publication == nil else { throw DAVFileOriginalStageError.held }
        if head.nextcloudUpload?.assembly == nil {
            _ = try await sendNextcloudParts(intent, client: client, writer: writer, requireCurrent: requireCurrent)
            try await client.requireAvailableNextcloudUploadNames(intent, replacing: predecessor, requireCurrent: requireCurrent)
            try await requireCurrent()
            guard head.nextcloudUpload?.assembly == nil else { throw DAVFileOriginalStageError.held }
            var sending = head
            sending.nextcloudUpload?.assembly = NextcloudAssembly()
            try persist(sending)
            let tag = try await client.assembleNextcloudUpload(intent, requireCurrent: requireCurrent)
            var acknowledged = head
            acknowledged.nextcloudUpload?.assembly?.acknowledgement = .init(tagDigest: tag.map(Self.tagDigest))
            try persist(acknowledged)
        }
        let observed = try await client.inspectNextcloudAssembly(intent, original: original, stream: stream, requireCurrent: requireCurrent)
        try await requireCurrent()
        try requireCurrentHead()
        guard case .verified(let stageTag) = observed else { throw DAVFileOriginalStageError.held }
        // A byte-identical stage with an unanswered MOVE confers no write rights.
        guard let acknowledgement = head.nextcloudUpload?.assembly?.acknowledgement else { return .matched }
        guard acknowledgement.tagDigest == nil || acknowledgement.tagDigest == Self.tagDigest(stageTag) else {
            throw DAVFileOriginalStageError.held
        }
        return .acknowledged(strongStageETag: stageTag)
    }

    func publishNextcloudOriginal(_ intent: DAVNextcloudFileUploadIntent, client: DAVClient,
        writer: any DAVGenericFileUploadTransport, stream: any DAVFileOriginalTransport,
        replacing predecessor: DAVAcknowledgedFileUpload? = nil, allowExistingMatch: Bool,
        localOriginal: DAVFileUploadWitness, requireCurrent: () async throws -> Void,
        verifySource: (DAVFileOriginalRead) async throws -> Void, requireReservedName: () throws -> Void,
        recordAcknowledged: (DAVAcknowledgedFileUpload) throws -> Void) async throws -> DAVFileOriginalJobResult {
        if head.nextcloudUploadMatch != nil {
            guard allowExistingMatch, predecessor == nil else { throw DAVFileOriginalStageError.held }
            return try await matchNextcloudOriginal(intent, client: client, stream: stream,
                requireCurrent: requireCurrent, verifySource: verifySource)
        }
        do {
            try await prepareNextcloudUpload(intent, client: client, replacing: predecessor, requireCurrent: requireCurrent)
        } catch DAVError.conflict(status: 412) where allowExistingMatch && predecessor == nil && head.nextcloudUpload == nil {
            return try await matchNextcloudOriginal(intent, client: client, stream: stream,
                requireCurrent: requireCurrent, verifySource: verifySource)
        }
        let original = try nextcloudUploadOriginal(intent)
        var acknowledgedHere = false
        if head.nextcloudUpload?.publication == nil {
            let assembly = try await assembleNextcloudParts(intent, client: client, writer: writer,
                stream: stream, replacing: predecessor, requireCurrent: requireCurrent)
            guard case .acknowledged(let stageTag) = assembly else { throw DAVFileOriginalStageError.held }
            try await verifySource(original)
            if let predecessor {
                try DAVClient.requireTaggedFileUploadETag(stageTag)
                try await client.verifyNextcloudFileUploadPredecessor(predecessor, for: intent, stream: stream, requireCurrent: requireCurrent)
            } else {
                try await client.requireAvailableNextcloudFinal(intent, requireCurrent: requireCurrent)
            }
            try await requireCurrent()
            try requireReservedName()
            guard head.nextcloudUpload?.publication == nil else { throw DAVFileOriginalStageError.held }
            var sending = head
            sending.nextcloudUpload?.publication = UploadPublication(stageTag: Self.tagDigest(stageTag))
            try persist(sending)
            let tag = try await client.moveNextcloudUploadStage(intent, stageTag: stageTag, replacing: predecessor, requireCurrent: {
                try await requireCurrent()
                try requireReservedName()
            })
            var acknowledged = head
            acknowledged.nextcloudUpload?.publication?.ack = .init(tag: tag.map(Self.tagDigest),
                localOriginal: tag == nil ? nil : localOriginal)
            try persist(acknowledged)
            acknowledgedHere = true
        }
        let observation = try await client.inspectNextcloudFinal(intent, original: original, stream: stream, requireCurrent: requireCurrent)
        try await requireCurrent()
        try requireCurrentHead()
        guard case .verified(let finalTag) = observation else { throw DAVFileOriginalStageError.held }
        if let ack = head.nextcloudUpload?.publication?.ack, let tag = ack.tag {
            guard tag == Self.tagDigest(finalTag) else { return .matched }
            try recordAcknowledged(.init(stageID: id, final: intent.final, strongETag: finalTag, original: original, localOriginal: ack.localOriginal))
            return .published
        }
        return acknowledgedHere ? .published : .matched
    }

    private func matchNextcloudOriginal(_ intent: DAVNextcloudFileUploadIntent, client: DAVClient,
        stream: any DAVFileOriginalTransport, requireCurrent: () async throws -> Void,
        verifySource: (DAVFileOriginalRead) async throws -> Void) async throws -> DAVFileOriginalJobResult {
        guard scope.purpose == .upload, head.nextcloudUpload == nil, head.genericUpload == nil, head.genericUploadMatch == nil else {
            throw DAVFileOriginalStageError.held
        }
        let original = try await verifiedOriginal(requireCurrent: requireCurrent)
        guard intent.id == id, intent.bytes == original.bytes else { throw DAVFileOriginalStageError.held }
        let binding = nextcloudBinding(intent, sha256: original.sha256)
        let saved = head.nextcloudUploadMatch
        guard saved == nil || saved == binding else { throw DAVFileOriginalStageError.held }
        try await verifySource(original)
        let observed = try await client.inspectNextcloudFinal(intent, original: original, stream: stream, requireCurrent: requireCurrent)
        try await requireCurrent()
        try requireCurrentHead()
        guard case .verified = observed, head.nextcloudUpload == nil,
              head.nextcloudUploadMatch == saved, head.genericUpload == nil, head.genericUploadMatch == nil else {
            throw DAVFileOriginalStageError.held
        }
        if saved == nil {
            var matched = head
            matched.nextcloudUploadMatch = binding
            try persist(matched)
        }
        return .matched
    }

    func sendNextcloudParts(_ intent: DAVNextcloudFileUploadIntent, client: DAVClient, writer: any DAVGenericFileUploadTransport,
                            requireCurrent: () async throws -> Void) async throws -> [Int: DAVNextcloudChunkReceipt] {
        _ = try nextcloudUploadOriginal(intent)
        guard head.nextcloudUpload?.assembly == nil else { throw DAVFileOriginalStageError.held }
        var retained: [Int: DAVNextcloudChunkReceipt] = [:]
        for number in 1...intent.chunkCount {
            try Task.checkCancellation()
            guard let part = try readNextcloudPart(number) else { continue }
            switch part.phase {
            case .sending: break
            case .acknowledged:
                // A failed readback can be retried under the original 201.
                // A genuine absence still has to appear in the Depth-1 list.
                do {
                    retained[number] = try await confirmNextcloudPart(intent, number: number, part: part,
                        client: client, requireCurrent: requireCurrent)
                } catch DAVError.httpStatus(404) {
                    continue
                }
            case .confirmed:
                guard let tag = part.tag.flatMap({ String(data: $0, encoding: .utf8) }) else {
                    throw DAVFileOriginalStageError.corrupt
                }
                retained[number] = DAVNextcloudChunkReceipt(bytes: try intent.chunk(number).bytes, strongETag: tag)
            }
        }
        let missing = try await client.missingNextcloudChunks(intent, retained: retained, requireCurrent: requireCurrent)
        for number in missing {
            let chunk = try intent.chunk(number)
            let request = try client.nextcloudChunkUploadRequest(intent, number: number)
            let previous = try readNextcloudPart(number)
            let sending = NextcloudPart(phase: .sending, tag: nil)
            try await requireCurrent()
            try persistNextcloudPart(sending, number: number, replacing: previous)
            try await requireCurrent()
            let use = UploadBodyUse()
            let response = try await writer.put(request) { write in
                try use.begin()
                _ = try await self.readHash(bytes: chunk.offset + chunk.bytes, from: chunk.offset,
                    requireCurrent: requireCurrent, receive: write)
                use.complete()
            }
            try await requireCurrent()
            guard response.body.count <= 8192 else { throw DAVError.responseTooLarge }
            guard response.status == 201 else {
                if response.status == 412 { throw DAVError.conflict(status: 412) }
                throw DAVError.httpStatus(response.status)
            }
            guard use.didComplete else { throw DAVFileOriginalStageError.incomplete }
            let tag = DAVClient.strongFileTag(response.headers["etag"]).map { Data($0.utf8) }
            let acknowledged = NextcloudPart(phase: .acknowledged, tag: tag)
            try persistNextcloudPart(acknowledged, number: number, replacing: sending)
            retained[number] = try await confirmNextcloudPart(intent, number: number, part: acknowledged,
                client: client, requireCurrent: requireCurrent)
        }
        guard try await client.missingNextcloudChunks(intent, retained: retained, requireCurrent: requireCurrent).isEmpty else {
            throw DAVFileOriginalStageError.incomplete
        }
        try requireCurrentHead()
        return retained
    }

    private func confirmNextcloudPart(_ intent: DAVNextcloudFileUploadIntent, number: Int, part: NextcloudPart,
        client: DAVClient, requireCurrent: () async throws -> Void) async throws -> DAVNextcloudChunkReceipt {
        let receipt = try await client.nextcloudChunkReceipt(intent, number: number, requireCurrent: requireCurrent)
        let tag = Data(receipt.strongETag.utf8)
        guard part.tag == nil || part.tag == tag else { throw DAVError.invalidResponse }
        try persistNextcloudPart(NextcloudPart(phase: .confirmed, tag: tag), number: number, replacing: part)
        return receipt
    }

    private func readNextcloudPart(_ number: Int) throws -> NextcloudPart? {
        let field = "nextcloud-chunk-\(number)"
        let path = folder.appendingPathComponent(field + ".enc")
        guard let raw = try readCiphertext(path, maximum: 4096) else { return nil }
        let part = try JSONDecoder().decode(NextcloudPart.self, from: decrypt(raw, field: field))
        guard part.phase != .sending || part.tag == nil,
              part.phase != .confirmed || part.tag != nil,
              part.tag == nil || DAVClient.strongFileTag(part.tag.flatMap { String(data: $0, encoding: .utf8) }) != nil else {
            throw DAVFileOriginalStageError.corrupt
        }
        return part
    }

    private func persistNextcloudPart(_ part: NextcloudPart, number: Int, replacing previous: NextcloudPart?) throws {
        try requireCurrentHead()
        let field = "nextcloud-chunk-\(number)"
        let path = folder.appendingPathComponent(field + ".enc")
        let encrypted = try encrypt(JSONEncoder().encode(part), field: field)
        guard encrypted.count <= 4096 else { throw DAVError.responseTooLarge }
        try AtomicStore.write(encrypted, to: path) { point in
            try self.requireCurrentHead()
            if point == "before-rename", try self.readNextcloudPart(number) != previous {
                throw DAVFileOriginalStageError.held
            }
        }
        guard try readCiphertext(path, maximum: 4096) == encrypted else { throw DAVFileOriginalStageError.held }
    }

    func prepareGenericUpload(requireCurrent: () async throws -> Void,
        makeIntent: (UUID) throws -> DAVGenericFileUploadIntent,
        requireAvailable: (DAVGenericFileUploadIntent) async throws -> Void) async throws -> DAVGenericFileUploadIntent {
        guard scope.purpose == .upload, head.genericUploadMatch == nil,
              head.nextcloudUpload == nil, head.nextcloudUploadMatch == nil else {
            throw DAVFileOriginalStageError.held
        }
        _ = try await verifiedOriginal(requireCurrent: requireCurrent)
        if let saved = head.genericUpload {
            let restored = try makeIntent(saved.id)
            guard restored.binding == saved.binding else { throw DAVFileOriginalStageError.held }
            return restored
        }
        let intent = try makeIntent(UUID())
        try await requireAvailable(intent)
        try await requireCurrent()
        guard head.genericUpload == nil else { throw DAVFileOriginalStageError.held }
        var next = head
        next.genericUpload = GenericUploadReservation(id: intent.id, binding: intent.binding)
        do {
            try persist(next)
        } catch {
            held = true
            throw error
        }
        return intent
    }

    func sendGenericUpload(requireCurrent: @escaping @Sendable () async throws -> Void, makeIntent: (UUID) throws -> DAVGenericFileUploadIntent,
        requireAvailable: (DAVGenericFileUploadIntent) async throws -> Void,
        dispatch: (DAVGenericFileUploadIntent, Int64, DAVOriginalUploadBody) async throws -> BoundedHTTPResponse) async throws {
        guard scope.purpose == .upload, head.genericUploadMatch == nil, let saved = head.genericUpload, saved.started != true else {
            throw DAVFileOriginalStageError.held
        }
        let intent = try makeIntent(saved.id)
        guard intent.binding == saved.binding else { throw DAVFileOriginalStageError.held }
        let receipt = try await verifiedOriginal(requireCurrent: requireCurrent)
        try await requireAvailable(intent)
        try await requireCurrent()
        guard head.genericUpload?.started != true else { throw DAVFileOriginalStageError.held }
        var sending = head
        sending.genericUpload?.started = true
        do {
            try persist(sending)
            try await requireCurrent()
            let use = UploadBodyUse()
            let response = try await dispatch(intent, receipt.bytes) { write in
                try use.begin()
                try await self.streamUploadBody(receipt, requireCurrent: requireCurrent, write: write)
                use.complete()
            }
            try await requireCurrent()
            try requireCurrentHead()
            guard response.body.count <= 8192 else { throw DAVError.responseTooLarge }
            guard response.status == 201 else {
                if response.status == 412 { throw DAVError.conflict(status: 412) }
                throw DAVError.httpStatus(response.status)
            }
            guard use.didComplete else { throw DAVFileOriginalStageError.incomplete }
        } catch {
            held = true
            throw error
        }
    }

    func needsGenericUploadSend() throws -> Bool {
        try requireCurrentHead()
        guard scope.purpose == .upload else { throw DAVFileOriginalStageError.held }
        return head.genericUpload?.started != true
    }

    var hasGenericUploadMatch: Bool { head.genericUploadMatch != nil }

    func matchGenericUploadFinal(requireCurrent: () async throws -> Void, makeIntent: (UUID) throws -> DAVGenericFileUploadIntent,
        inspect: (DAVGenericFileUploadIntent, DAVFileOriginalRead) async throws -> DAVGenericFileUploadObservation
    ) async throws -> DAVGenericFileUploadPublication {
        guard scope.purpose == .upload, head.genericUpload?.started != true,
              head.nextcloudUpload == nil, head.nextcloudUploadMatch == nil else {
            throw DAVFileOriginalStageError.held
        }
        let intent = try makeIntent(head.genericUpload?.id ?? id)
        if let saved = head.genericUpload, saved.binding != intent.binding { throw DAVFileOriginalStageError.held }
        let binding = Self.tagDigest(intent.final.absoluteString)
        guard head.genericUploadMatch == nil || head.genericUploadMatch == binding else { throw DAVFileOriginalStageError.held }
        let receipt = try await verifiedOriginal(requireCurrent: requireCurrent)
        guard case .verified = try await inspect(intent, receipt) else { throw DAVFileOriginalStageError.held }
        try await requireCurrent()
        try requireCurrentHead()
        if head.genericUploadMatch == nil {
            var matched = head
            // Protected read-only evidence is intentionally unsuitable as a
            // MOVE acknowledgement, a predecessor or a deletion candidate.
            matched.genericUploadMatch = binding
            try persist(matched)
        }
        return .matched
    }

    func inspectStartedGenericUpload(requireCurrent: () async throws -> Void, makeIntent: (UUID) throws -> DAVGenericFileUploadIntent,
        inspect: (DAVGenericFileUploadIntent, DAVFileOriginalRead) async throws -> DAVGenericFileUploadObservation
    ) async throws -> DAVGenericFileUploadObservation {
        guard scope.purpose == .upload, let saved = head.genericUpload, saved.started == true else {
            throw DAVFileOriginalStageError.held
        }
        let intent = try makeIntent(saved.id)
        guard intent.binding == saved.binding else { throw DAVFileOriginalStageError.held }
        let receipt = try await verifiedOriginal(requireCurrent: requireCurrent)
        let observation = try await inspect(intent, receipt)
        try await requireCurrent()
        try requireCurrentHead()
        return observation
    }

    func publishGenericUpload(requireCurrent: () async throws -> Void, makeIntent: (UUID) throws -> DAVGenericFileUploadIntent,
        localOriginal: DAVFileUploadWitness? = nil,
        verifySourceAndStage: (DAVGenericFileUploadIntent, DAVFileOriginalRead) async throws -> String,
        requireAvailable: (DAVGenericFileUploadIntent) async throws -> Void,
        move: (DAVGenericFileUploadIntent, String) async throws -> String?,
        inspectFinal: (DAVGenericFileUploadIntent, DAVFileOriginalRead) async throws -> DAVGenericFileUploadObservation,
        recordAcknowledged: (DAVAcknowledgedFileUpload) throws -> Void
    ) async throws -> DAVGenericFileUploadPublication {
        guard scope.purpose == .upload, let saved = head.genericUpload, saved.started == true,
              saved.publicationBlocked != true else { throw DAVFileOriginalStageError.held }
        let intent = try makeIntent(saved.id)
        guard intent.binding == saved.binding else { throw DAVFileOriginalStageError.held }
        let receipt = try await verifiedOriginal(requireCurrent: requireCurrent)
        var acknowledgedHere = false
        if saved.publication == nil {
            let stageTag = try await verifySourceAndStage(intent, receipt)
            do {
                try await requireAvailable(intent)
            } catch DAVError.conflict(status: 412) {
                try await requireCurrent()
                guard head.genericUpload?.publication == nil else { throw DAVFileOriginalStageError.held }
                var blocked = head
                blocked.genericUpload?.publicationBlocked = true
                try persist(blocked)
                throw DAVError.conflict(status: 412)
            }
            try await requireCurrent()
            guard head.genericUpload?.publication == nil, head.genericUpload?.publicationBlocked != true else {
                throw DAVFileOriginalStageError.held
            }
            var sending = head
            sending.genericUpload?.publication = UploadPublication(stageTag: Self.tagDigest(stageTag))
            do {
                try persist(sending)
                try await requireCurrent()
                let tag = try await move(intent, stageTag)
                try await requireCurrent()
                var confirmed = head
                confirmed.genericUpload?.publication?.ack = UploadMoveAcknowledgement(tag: tag.map(Self.tagDigest),
                    localOriginal: tag == nil ? nil : localOriginal)
                try persist(confirmed)
                acknowledgedHere = true
            } catch {
                held = true
                throw error
            }
        }

        let observation = try await inspectFinal(intent, receipt)
        try await requireCurrent()
        try requireCurrentHead()
        guard case .verified(let finalTag) = observation else { throw DAVFileOriginalStageError.held }
        // Equality alone cannot distinguish a lost MOVE from a preexisting
        // original. A later ETag cannot replace a missing MOVE response ETag.
        if let ack = head.genericUpload?.publication?.ack, let tag = ack.tag {
            guard tag == Self.tagDigest(finalTag) else { return .matched }
            try recordAcknowledged(.init(stageID: id, final: intent.final, strongETag: finalTag, original: receipt, localOriginal: ack.localOriginal))
            return .published(acknowledgedStrongETag: finalTag)
        }
        return acknowledgedHere ? .published(acknowledgedStrongETag: nil) : .matched
    }

    private static func tagDigest(_ tag: String) -> Data {
        Data(SHA256.hash(data: Data(tag.utf8)))
    }

    private func streamUploadBody(_ receipt: DAVFileOriginalRead, requireCurrent: () async throws -> Void,
                                  write: (Data) async throws -> Void) async throws {
        var remaining = receipt.bytes
        var last: Data?
        let hash = try await readHash(bytes: receipt.bytes, requireCurrent: requireCurrent) { data in
            remaining -= Int64(data.count)
            if remaining == 0 { last = data }
            else { try await write(data) }
        }
        guard remaining == 0, Self.hex(hash.finalize()) == receipt.sha256 else { throw DAVFileOriginalStageError.digestMismatch }
        try await requireCurrent()
        try requireCurrentHead()
        if let last { try await write(last) }
        try await requireCurrent()
        try requireCurrentHead()
    }

    func prepareTarget(in folder: DAVFileLocalFolder, name: String, rememberMatching: Bool = false,
                       predecessor: DAVAcknowledgedFileDownload? = nil,
                       requireCurrent: () async throws -> Void) async throws -> DAVFileOriginalPreparation {
        guard scope.purpose == .download, head.target == nil else { throw DAVFileOriginalStageError.held }
        let savedMatch = head.matchedTarget
        if let savedMatch {
            guard savedMatch.folder == folder, OpaqueUTF8Identity(savedMatch.name) == OpaqueUTF8Identity(name) else {
                throw DAVFileOriginalStageError.held
            }
        }
        let receipt = try await verifiedOriginal(requireCurrent: requireCurrent)
        let observed = try await folder.inspectOriginalTarget(name, verified: receipt, requireCurrent: requireCurrent)
        if savedMatch != nil {
            try requireCurrentHead()
            guard observed == .matched else { throw DAVFileOriginalStageError.held }
            return .matched
        }
        switch observed {
        case .matched:
            if rememberMatching {
                try await requireCurrent()
                guard head.target == nil, head.matchedTarget == nil else { throw DAVFileOriginalStageError.held }
                var matching = head
                matching.matchedTarget = MatchedTarget(folder: folder, name: name)
                try persist(matching)
            }
            return .matched
        case .occupied:
            guard let predecessor, predecessor.stageID != id else { return .occupied }
            do {
                try await folder.verifyDownloadPredecessor(predecessor, name: name, requireCurrent: requireCurrent)
            } catch DAVFileOriginalStageError.held {
                return .occupied
            }
        case .available:
            // A changed DAV version has a different stage ID. An absent
            // previously published name is still reserved by its old proof.
            guard predecessor == nil else { throw DAVFileOriginalStageError.held }
        }
        try await requireCurrent()
        guard head.target == nil, head.matchedTarget == nil else { throw DAVFileOriginalStageError.held }
        var next = head
        let intent = DAVFileOriginalTargetIntent(folder: folder, finalName: name, predecessor: predecessor)
        next.target = intent
        do {
            // Reserve in the protected head before touching the destination.
            try persist(next)
            let reservation = DAVFileOriginalTargetReservation(intent: intent)
            let witness = try await folder.writePrivateOriginalTarget(reservation, verified: receipt, requireCurrent: requireCurrent) { file in
                let hash = try await self.readHash(bytes: receipt.bytes, requireCurrent: requireCurrent) { block in
                    try file.write(contentsOf: block)
                }
                guard Self.hex(hash.finalize()) == receipt.sha256 else { throw DAVFileOriginalStageError.digestMismatch }
            }
            try await requireCurrent()
            next.target?.file = witness
            try persist(next)
            return .prepared
        } catch {
            held = true
            throw error
        }
    }

    func publishTarget(in folder: DAVFileLocalFolder, name: String,
                       requireCurrentPredecessor: (DAVAcknowledgedFileDownload) throws -> Void = { _ in throw DAVFileOriginalStageError.held },
                       beforeReplacementExchange: () throws -> Void = {}, requireCurrent: () async throws -> Void
    ) async throws -> DAVFileOriginalPublication {
        guard scope.purpose == .download, let intent = head.target, intent.folder == folder, intent.file != nil,
              OpaqueUTF8Identity(intent.finalName) == OpaqueUTF8Identity(name) else { throw DAVFileOriginalStageError.held }
        let receipt = try await verifiedOriginal(requireCurrent: requireCurrent)
        do {
            if let previous = intent.predecessor { try requireCurrentPredecessor(previous) }
            if intent.publication == nil {
                let result = try await folder.publishPrivateOriginalTarget(intent, verified: receipt, requireCurrent: requireCurrent,
                    recordPublication: {
                        guard self.head.target?.publication == nil else { throw DAVFileOriginalStageError.held }
                        var started = self.head
                        started.target?.publication = .started
                        try self.persist(started)
                     }, requireCurrentPublication: {
                         try self.requireCurrentHead()
                         if let previous = intent.predecessor { try requireCurrentPredecessor(previous) }
                     }, beforeReplacementExchange: beforeReplacementExchange)
                if result == .occupied { return .occupied }
            } else {
                try await folder.recoverPublishedOriginalTarget(intent, verified: receipt, requireCurrent: requireCurrent)
            }
            if let previous = intent.predecessor { try requireCurrentPredecessor(previous) }
            if head.target?.publication != .confirmed {
                var confirmed = head
                confirmed.target?.publication = .confirmed
                try persist(confirmed)
            }
            try requireCurrentHead()
            return .published
        } catch {
            held = true
            throw error
        }
    }

    func downloadReplacementPredecessor() throws -> DAVAcknowledgedFileDownload? {
        try requireCurrentHead()
        return head.target?.predecessor
    }

    func confirmedDownload(_ original: DAVFileDownloadOriginal, direction: DAVFileFolderDirection) throws -> DAVAcknowledgedFileDownload {
        try requireCurrentHead()
        let version = OpaqueUTF8Identity(parts: DAVFileOriginalStageScope.versionFields(of: original, direction: direction)).bytes
        guard scope.purpose == .download, scope.version == version, head.bytes == original.size,
              let intent = head.target, intent.publication == .confirmed, let target = intent.file, let sha256 = head.sha256,
              OpaqueUTF8Identity(intent.finalName) == OpaqueUTF8Identity(original.name) else {
            throw DAVFileOriginalStageError.held
        }
        return DAVAcknowledgedFileDownload(stageID: id, href: original.href.absoluteString, strongETag: original.strongETag,
            bytes: original.size, sha256: sha256, target: target)
    }

    private func digest(bytes: Int64, requireCurrent: () async throws -> Void) async throws -> String {
        let hash = try await readHash(bytes: bytes, requireCurrent: requireCurrent)
        return Self.hex(hash.finalize())
    }

    private func readHash(bytes: Int64, from start: Int64 = 0, requireCurrent: () async throws -> Void,
                          receive: (Data) async throws -> Void = { _ in }) async throws -> SHA256 {
        try requireCurrentHead()
        var hash = SHA256()
        var offset = start
        while offset < bytes {
            try Task.checkCancellation()
            try await requireCurrent()
            let count = Int(min(Int64(Self.blockBytes), bytes - offset))
            let field = Self.blockField(offset, generation: head.generation)
            guard let ciphertext = try readCiphertext(folder.appendingPathComponent(field + ".enc"), maximum: count + 28) else {
                throw DAVFileOriginalStageError.corrupt
            }
            let block = try decrypt(ciphertext, field: field)
            guard block.count == count else { throw DAVFileOriginalStageError.corrupt }
            try await receive(block)
            hash.update(data: block)
            offset += Int64(count)
        }
        try await requireCurrent()
        try requireCurrentHead()
        return hash
    }

    private static func hex<D: Digest>(_ digest: D) -> String {
        digest.map { String(format: "%02x", $0) }.joined()
    }
}
