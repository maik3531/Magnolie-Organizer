import CryptoKit
import Darwin
import Foundation

internal enum DAVFileOriginalTarget: Equatable {
    case available
    case matched
    case occupied
}

extension DAVFileLocalFolder {
    // A read-only observation. Even `.available` cannot reserve a name, and
    // `.matched` proves byte equality without conferring ownership.
    func inspectOriginalTarget(_ name: String, verified: DAVFileOriginalRead,
                               requireCurrent: () async throws -> Void) async throws -> DAVFileOriginalTarget {
        guard direction == .photoDownload || direction == .videoDownload,
              !name.isEmpty, name != ".", name != "..", !name.contains("/"), !name.contains("\\"),
              !name.lowercased().hasPrefix(".magnolie-"),
              !name.unicodeScalars.contains(where: { $0.value < 32 || $0.value == 127 }) else {
            throw DAVError.resourceScopeRejected
        }
        try await requireCurrent()
        let directory = try openCurrent()
        defer { close(directory) }
        let nameLimit = fpathconf(directory, Int32(_PC_NAME_MAX))
        guard nameLimit >= name.utf8.count else { throw DAVError.resourceScopeRejected }

        var named = stat()
        if fstatat(directory, name, &named, AT_SYMLINK_NOFOLLOW) != 0 {
            guard errno == ENOENT else { return .occupied }
            try await requireCurrent()
            try validate()
            return fstatat(directory, name, &named, AT_SYMLINK_NOFOLLOW) != 0 && errno == ENOENT ? .available : .occupied
        }
        guard Self.matchable(named, size: verified.bytes) else { return .occupied }
        let fd = openat(directory, name, O_RDONLY | O_NOFOLLOW | O_NONBLOCK | O_CLOEXEC)
        guard fd >= 0 else { return .occupied }
        defer { close(fd) }
        var opened = stat()
        guard fstat(fd, &opened) == 0, Self.sameVersion(named, opened, size: verified.bytes) else { return .occupied }

        let file = FileHandle(fileDescriptor: fd, closeOnDealloc: false)
        var hash = SHA256()
        var remaining = verified.bytes
        while remaining > 0 {
            try await requireCurrent()
            let limit = Int(min(remaining, 1024 * 1024))
            guard let block = try file.read(upToCount: limit), !block.isEmpty else { return .occupied }
            hash.update(data: block)
            remaining -= Int64(block.count)
        }
        guard try file.read(upToCount: 1)?.isEmpty != false else { return .occupied }
        try await requireCurrent()
        try validate()
        var current = stat(), finished = stat()
        guard fstat(fd, &finished) == 0, fstatat(directory, name, &current, AT_SYMLINK_NOFOLLOW) == 0,
              Self.sameVersion(opened, finished, size: verified.bytes),
              Self.sameVersion(opened, current, size: verified.bytes) else { return .occupied }
        return hash.finalize().map { String(format: "%02x", $0) }.joined() == verified.sha256 ? .matched : .occupied
    }

    private static func matchable(_ info: stat, size: Int64) -> Bool {
        info.st_mode & mode_t(S_IFMT) == mode_t(S_IFREG) && info.st_nlink == 1 && info.st_size == size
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
