import CryptoKit
import Darwin
import Foundation

internal enum DAVFileOriginalTarget: Equatable {
    case available
    case matched
    case occupied
}

internal enum DAVFileOriginalPreparation: Equatable {
    case prepared
    case matched
    case occupied
}

internal enum DAVFileOriginalPublication: Equatable {
    case published
    case occupied
}

internal struct DAVFileOriginalTargetWitness: Codable, Equatable {
    let device: Int64
    let inode: UInt64
    let birthSeconds: Int64
    let birthNanoseconds: Int64
    let bytes: Int64

    fileprivate init(_ info: stat) {
        device = Int64(info.st_dev)
        inode = UInt64(info.st_ino)
        birthSeconds = Int64(info.st_birthtimespec.tv_sec)
        birthNanoseconds = Int64(info.st_birthtimespec.tv_nsec)
        bytes = info.st_size
    }

    fileprivate func hasIdentity(_ info: stat) -> Bool {
        device == Int64(info.st_dev) && inode == UInt64(info.st_ino) &&
            birthSeconds == Int64(info.st_birthtimespec.tv_sec) && birthNanoseconds == Int64(info.st_birthtimespec.tv_nsec)
    }
}

internal struct DAVFileOriginalTargetIntent: Codable {
    enum Publication: String, Codable { case started, confirmed }

    let folder: DAVFileLocalFolder
    let finalName: String
    let privateName: String
    let predecessor: DAVAcknowledgedFileDownload?
    var file: DAVFileOriginalTargetWitness?
    var publication: Publication?

    init(folder: DAVFileLocalFolder, finalName: String, predecessor: DAVAcknowledgedFileDownload? = nil) {
        self.folder = folder
        self.finalName = finalName
        self.predecessor = predecessor
        privateName = ".magnolie-dav-" + UUID().uuidString + (predecessor == nil ? ".pending" : ".previous")
    }

    var hasPrivateName: Bool {
        let prefix = ".magnolie-dav-", suffix = predecessor == nil ? ".pending" : ".previous"
        guard privateName.hasPrefix(prefix), privateName.hasSuffix(suffix),
              let id = UUID(uuidString: String(privateName.dropFirst(prefix.count).dropLast(suffix.count))) else { return false }
        return privateName == prefix + id.uuidString + suffix
    }
}

extension DAVFileLocalFolder {
    // A read-only observation. Even `.available` cannot reserve a name, and
    // `.matched` proves byte equality without conferring ownership.
    func inspectOriginalTarget(_ name: String, verified: DAVFileOriginalRead,
                               requireCurrent: () async throws -> Void) async throws -> DAVFileOriginalTarget {
        try await requireCurrent()
        let directory = try openCurrent()
        defer { close(directory) }
        try requireFinalName(name, in: directory)

        var named = stat()
        if fstatat(directory, name, &named, AT_SYMLINK_NOFOLLOW) != 0 {
            guard errno == ENOENT else { return .occupied }
            try await requireCurrent()
            try validate()
            return fstatat(directory, name, &named, AT_SYMLINK_NOFOLLOW) != 0 && errno == ENOENT ? .available : .occupied
        }
        let matched = try await matchedOriginal(name, in: directory, named: named, verified: verified, requireCurrent: requireCurrent)
        return matched ? .matched : .occupied
    }

    func writePrivateOriginalTarget(_ reservation: DAVFileOriginalTargetReservation, verified: DAVFileOriginalRead,
        requireCurrent: () async throws -> Void, copy: (FileHandle) async throws -> Void) async throws -> DAVFileOriginalTargetWitness {
        let intent = reservation.intent
        guard intent.folder == self, intent.file == nil, intent.hasPrivateName else { throw DAVFileOriginalStageError.held }
        try await requireCurrent()
        let directory = try openCurrent()
        defer { close(directory) }
        try requireFinalName(intent.finalName, in: directory)
        guard fpathconf(directory, Int32(_PC_NAME_MAX)) >= intent.privateName.utf8.count else { throw DAVFileOriginalStageError.held }
        var existing = stat()
        if let predecessor = intent.predecessor {
            guard fstatat(directory, intent.finalName, &existing, AT_SYMLINK_NOFOLLOW) == 0,
                  Self.privateFile(existing, size: predecessor.bytes), predecessor.target.hasIdentity(existing) else {
                throw DAVFileOriginalStageError.held
            }
        } else {
            guard fstatat(directory, intent.finalName, &existing, AT_SYMLINK_NOFOLLOW) != 0, errno == ENOENT else {
                throw DAVFileOriginalStageError.held
            }
        }
        let fd = openat(directory, intent.privateName, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, mode_t(0o600))
        guard fd >= 0 else { throw DAVFileOriginalStageError.held }
        defer { close(fd) }
        var created = stat()
        guard fstat(fd, &created) == 0, Self.privateFile(created, size: 0) else { throw DAVFileOriginalStageError.unsafeStorage }
        let initial = DAVFileOriginalTargetWitness(created)
        try await requireCurrent()
        try await copy(FileHandle(fileDescriptor: fd, closeOnDealloc: false))
        try await requireCurrent()
        try validate()
        var finished = stat(), named = stat()
        guard fsync(fd) == 0, fcntl(fd, F_FULLFSYNC) == 0, fsync(directory) == 0,
              fstat(fd, &finished) == 0, Self.privateFile(finished, size: verified.bytes), initial.hasIdentity(finished),
              fstatat(directory, intent.privateName, &named, AT_SYMLINK_NOFOLLOW) == 0,
              Self.sameVersion(finished, named, size: verified.bytes) else {
            throw DAVFileOriginalStageError.unsafeStorage
        }
        guard try await matchedOriginal(intent.privateName, in: directory, named: finished, verified: verified, requireCurrent: requireCurrent) else {
            throw DAVFileOriginalStageError.digestMismatch
        }
        return DAVFileOriginalTargetWitness(finished)
    }

    func verifyDownloadPredecessor(_ predecessor: DAVAcknowledgedFileDownload, name: String,
                                  requireCurrent: () async throws -> Void) async throws {
        try await requireCurrent()
        let directory = try openCurrent()
        defer { close(directory) }
        try requireFinalName(name, in: directory)
        _ = try await requirePredecessor(predecessor, named: name, in: directory, requireCurrent: requireCurrent)
    }

    func publishPrivateOriginalTarget(_ intent: DAVFileOriginalTargetIntent, verified: DAVFileOriginalRead,
        requireCurrent: () async throws -> Void, recordPublication: () throws -> Void,
        requireCurrentPublication: () throws -> Void, beforeReplacementExchange: () throws -> Void) async throws -> DAVFileOriginalPublication {
        guard intent.folder == self, intent.hasPrivateName, let witness = intent.file, intent.publication == nil else {
            throw DAVFileOriginalStageError.held
        }
        try await requireCurrent()
        let directory = try openCurrent()
        defer { close(directory) }
        try requireFinalName(intent.finalName, in: directory)
        let oldTarget: stat?
        if let predecessor = intent.predecessor {
            oldTarget = try await requirePredecessor(predecessor, named: intent.finalName, in: directory, requireCurrent: requireCurrent)
        } else {
            var final = stat()
            guard fstatat(directory, intent.finalName, &final, AT_SYMLINK_NOFOLLOW) != 0, errno == ENOENT else { return .occupied }
            oldTarget = nil
        }
        var pending = stat()
        guard fstatat(directory, intent.privateName, &pending, AT_SYMLINK_NOFOLLOW) == 0,
              Self.privateFile(pending, size: verified.bytes), witness.hasIdentity(pending), witness.bytes == verified.bytes else {
            throw DAVFileOriginalStageError.held
        }
        let source = openat(directory, intent.privateName, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC)
        guard source >= 0 else { throw DAVFileOriginalStageError.held }
        defer { close(source) }
        guard try await originalMatches(source, named: intent.privateName, in: directory, expected: pending,
                                        verified: verified, requireCurrent: requireCurrent) else {
            throw DAVFileOriginalStageError.held
        }

        try await requireCurrent()
        try recordPublication()
        try await requireCurrent()
        try validate()
        try requireCurrentPublication()
        var current = stat(), opened = stat()
        guard fstat(source, &opened) == 0, Self.sameVersion(pending, opened, size: verified.bytes),
              fstatat(directory, intent.privateName, &current, AT_SYMLINK_NOFOLLOW) == 0,
              Self.privateFile(current, size: verified.bytes), Self.sameVersion(pending, current, size: verified.bytes) else {
            throw DAVFileOriginalStageError.held
        }
        if let oldTarget {
            var final = stat()
            guard fstatat(directory, intent.finalName, &final, AT_SYMLINK_NOFOLLOW) == 0,
                  Self.privateFile(final, size: oldTarget.st_size), Self.sameVersion(oldTarget, final, size: oldTarget.st_size) else {
                throw DAVFileOriginalStageError.held
            }
            try beforeReplacementExchange()
        }
        let renameMode = oldTarget == nil ? RENAME_EXCL : RENAME_SWAP
        guard renameatx_np(directory, intent.privateName, directory, intent.finalName, UInt32(renameMode | RENAME_NOFOLLOW_ANY)) == 0 else {
            if errno == EEXIST { return .occupied }
            throw DAVFileOriginalStageError.held
        }
        // A failed sync or readback leaves the durable attempt for read-only
        // recovery. Only a just-captured late conflict can be swapped back.
        try verifyPublicationDirectory(directory)
        do {
            try await verifyFinalOriginal(intent, in: directory, verified: verified, requireCurrent: requireCurrent)
        } catch DAVFileOriginalStageError.held where intent.predecessor != nil {
            try await restoreLateDownloadConflict(intent, in: directory, verified: verified,
                requireCurrent: requireCurrent, requireCurrentPublication: requireCurrentPublication)
            throw DAVFileOriginalStageError.held
        }
        return .published
    }

    func recoverPublishedOriginalTarget(_ intent: DAVFileOriginalTargetIntent, verified: DAVFileOriginalRead,
        requireCurrent: () async throws -> Void) async throws {
        guard intent.folder == self, intent.hasPrivateName, intent.publication != nil else { throw DAVFileOriginalStageError.held }
        try await requireCurrent()
        let directory = try openCurrent()
        defer { close(directory) }
        try requireFinalName(intent.finalName, in: directory)
        try await verifyFinalOriginal(intent, in: directory, verified: verified, requireCurrent: requireCurrent)
        try verifyPublicationDirectory(directory)
    }

    private func verifyFinalOriginal(_ intent: DAVFileOriginalTargetIntent, in directory: Int32, verified: DAVFileOriginalRead,
                                     requireCurrent: () async throws -> Void) async throws {
        try await requireCurrent()
        var final = stat()
        guard let witness = intent.file, witness.bytes == verified.bytes,
              fstatat(directory, intent.finalName, &final, AT_SYMLINK_NOFOLLOW) == 0,
              Self.privateFile(final, size: verified.bytes), witness.hasIdentity(final),
              try await matchedOriginal(intent.finalName, in: directory, named: final, verified: verified, requireCurrent: requireCurrent) else {
            throw DAVFileOriginalStageError.held
        }
        if let predecessor = intent.predecessor {
            // Before confirmation both files prove the exchange. Afterwards
            // the retained inode can still be edited through an open handle.
            if intent.publication != .confirmed {
                _ = try await requirePredecessor(predecessor, named: intent.privateName, in: directory, requireCurrent: requireCurrent)
            }
        } else {
            var pending = stat()
            guard fstatat(directory, intent.privateName, &pending, AT_SYMLINK_NOFOLLOW) != 0, errno == ENOENT else {
                throw DAVFileOriginalStageError.held
            }
        }
    }

    private func requirePredecessor(_ predecessor: DAVAcknowledgedFileDownload, named name: String, in directory: Int32,
                                    requireCurrent: () async throws -> Void) async throws -> stat {
        var current = stat()
        let expected = DAVFileOriginalRead(bytes: predecessor.bytes, sha256: predecessor.sha256)
        guard predecessor.target.bytes == predecessor.bytes, fstatat(directory, name, &current, AT_SYMLINK_NOFOLLOW) == 0,
              Self.privateFile(current, size: predecessor.bytes), predecessor.target.hasIdentity(current),
              try await matchedOriginal(name, in: directory, named: current, verified: expected, requireCurrent: requireCurrent) else {
            throw DAVFileOriginalStageError.held
        }
        return current
    }

    private func restoreLateDownloadConflict(_ intent: DAVFileOriginalTargetIntent, in directory: Int32, verified: DAVFileOriginalRead,
        requireCurrent: () async throws -> Void, requireCurrentPublication: () throws -> Void) async throws {
        var ours = stat(), captured = stat()
        guard let witness = intent.file, fstatat(directory, intent.finalName, &ours, AT_SYMLINK_NOFOLLOW) == 0,
              Self.privateFile(ours, size: verified.bytes), witness.hasIdentity(ours),
              fstatat(directory, intent.privateName, &captured, AT_SYMLINK_NOFOLLOW) == 0,
              captured.st_uid == getuid(), Self.matchable(captured, size: captured.st_size),
              try await matchedOriginal(intent.finalName, in: directory, named: ours, verified: verified,
                                       requireCurrent: requireCurrent) else { return }
        try await requireCurrent()
        try validate()
        try requireCurrentPublication()
        var current = stat(), retained = stat()
        guard fstatat(directory, intent.finalName, &current, AT_SYMLINK_NOFOLLOW) == 0,
              Self.sameVersion(ours, current, size: verified.bytes),
              fstatat(directory, intent.privateName, &retained, AT_SYMLINK_NOFOLLOW) == 0,
              Self.sameVersion(captured, retained, size: captured.st_size) else { return }
        guard renameatx_np(directory, intent.privateName, directory, intent.finalName, UInt32(RENAME_SWAP | RENAME_NOFOLLOW_ANY)) == 0 else {
            throw DAVFileOriginalStageError.held
        }
        try verifyPublicationDirectory(directory)
    }

    private func verifyPublicationDirectory(_ directory: Int32) throws {
        try validate()
        guard fsync(directory) == 0 else { throw DAVFileOriginalStageError.unsafeStorage }
    }

    private func requireFinalName(_ name: String, in directory: Int32) throws {
        guard direction == .photoDownload || direction == .videoDownload,
              !name.isEmpty, name != ".", name != "..", !name.contains("/"), !name.contains("\\"),
              !name.lowercased().hasPrefix(".magnolie-"),
              !name.unicodeScalars.contains(where: { $0.value < 32 || $0.value == 127 }),
              fpathconf(directory, Int32(_PC_NAME_MAX)) >= name.utf8.count else {
            throw DAVError.resourceScopeRejected
        }
    }

    private func matchedOriginal(_ name: String, in directory: Int32, named: stat, verified: DAVFileOriginalRead,
                                 requireCurrent: () async throws -> Void) async throws -> Bool {
        guard Self.matchable(named, size: verified.bytes) else { return false }
        let fd = openat(directory, name, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC)
        guard fd >= 0 else { return false }
        defer { close(fd) }
        return try await originalMatches(fd, named: name, in: directory, expected: named,
                                         verified: verified, requireCurrent: requireCurrent)
    }

    private func originalMatches(_ fd: Int32, named name: String, in directory: Int32, expected: stat,
                                 verified: DAVFileOriginalRead, requireCurrent: () async throws -> Void) async throws -> Bool {
        var opened = stat()
        guard fstat(fd, &opened) == 0, Self.sameVersion(expected, opened, size: verified.bytes) else { return false }

        let file = FileHandle(fileDescriptor: fd, closeOnDealloc: false)
        var hash = SHA256()
        var remaining = verified.bytes
        while remaining > 0 {
            try await requireCurrent()
            let limit = Int(min(remaining, 1024 * 1024))
            guard let block = try file.read(upToCount: limit), !block.isEmpty else { return false }
            hash.update(data: block)
            remaining -= Int64(block.count)
        }
        guard try file.read(upToCount: 1)?.isEmpty != false else { return false }
        try await requireCurrent()
        try validate()
        var current = stat(), finished = stat()
        guard fstat(fd, &finished) == 0, fstatat(directory, name, &current, AT_SYMLINK_NOFOLLOW) == 0,
              Self.sameVersion(opened, finished, size: verified.bytes),
              Self.sameVersion(opened, current, size: verified.bytes) else { return false }
        return hash.finalize().map { String(format: "%02x", $0) }.joined() == verified.sha256
    }

    private static func matchable(_ info: stat, size: Int64) -> Bool {
        info.st_mode & mode_t(S_IFMT) == mode_t(S_IFREG) && info.st_nlink == 1 && info.st_size == size
    }

    private static func privateFile(_ info: stat, size: Int64) -> Bool {
        matchable(info, size: size) && info.st_uid == getuid() && info.st_mode & 0o077 == 0
    }

    private static func sameVersion(_ first: stat, _ second: stat, size: Int64) -> Bool {
        matchable(second, size: size) && first.st_dev == second.st_dev && first.st_ino == second.st_ino &&
            first.st_birthtimespec.tv_sec == second.st_birthtimespec.tv_sec &&
            first.st_birthtimespec.tv_nsec == second.st_birthtimespec.tv_nsec &&
            first.st_mtimespec.tv_sec == second.st_mtimespec.tv_sec &&
            first.st_mtimespec.tv_nsec == second.st_mtimespec.tv_nsec &&
            first.st_ctimespec.tv_sec == second.st_ctimespec.tv_sec &&
            first.st_ctimespec.tv_nsec == second.st_ctimespec.tv_nsec
    }
}
