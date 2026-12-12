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
    let folder: DAVFileLocalFolder
    let finalName: String
    let privateName: String
    var file: DAVFileOriginalTargetWitness?

    init(folder: DAVFileLocalFolder, finalName: String) {
        self.folder = folder
        self.finalName = finalName
        privateName = ".magnolie-dav-" + UUID().uuidString + ".pending"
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
        guard intent.folder == self, intent.file == nil else { throw DAVFileOriginalStageError.held }
        try await requireCurrent()
        let directory = try openCurrent()
        defer { close(directory) }
        try requireFinalName(intent.finalName, in: directory)
        guard fpathconf(directory, Int32(_PC_NAME_MAX)) >= intent.privateName.utf8.count else { throw DAVFileOriginalStageError.held }
        var existing = stat()
        guard fstatat(directory, intent.finalName, &existing, AT_SYMLINK_NOFOLLOW) != 0, errno == ENOENT else {
            throw DAVFileOriginalStageError.held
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
        var opened = stat()
        guard fstat(fd, &opened) == 0, Self.sameVersion(named, opened, size: verified.bytes) else { return false }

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
