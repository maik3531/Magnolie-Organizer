import CryptoKit
import Darwin
import Foundation

internal struct DAVFileFolderAuthority: Equatable, Sendable {
    let direction: DAVFileFolderDirection
    let accountRevision: String
    let folderRevision: UUID
    let bookSession: DAVBookSessionTicket
}

internal struct DAVFileUploadOriginal: Sendable {
    let name: String
    var bytes: Int64 { version.bytes }
    fileprivate let selection: DAVFileUploadSelection
    fileprivate let version: Version

    var stageVersion: [String] {
        [name, String(bytes), String(version.device), String(version.inode), String(version.birthSeconds),
         String(version.birthNanoseconds), String(version.modifiedSeconds), String(version.modifiedNanoseconds),
         String(version.changedSeconds), String(version.changedNanoseconds)]
    }

    fileprivate struct Version: Equatable, Sendable {
        let device: Int64
        let inode: UInt64
        let bytes: Int64
        let birthSeconds: Int64
        let birthNanoseconds: Int64
        let modifiedSeconds: Int64
        let modifiedNanoseconds: Int64
        let changedSeconds: Int64
        let changedNanoseconds: Int64

        init?(_ info: stat) {
            guard info.st_mode & mode_t(S_IFMT) == mode_t(S_IFREG), info.st_nlink == 1, info.st_size >= 0 else { return nil }
            device = Int64(info.st_dev)
            inode = UInt64(info.st_ino)
            bytes = info.st_size
            birthSeconds = Int64(info.st_birthtimespec.tv_sec)
            birthNanoseconds = Int64(info.st_birthtimespec.tv_nsec)
            modifiedSeconds = Int64(info.st_mtimespec.tv_sec)
            modifiedNanoseconds = Int64(info.st_mtimespec.tv_nsec)
            changedSeconds = Int64(info.st_ctimespec.tv_sec)
            changedNanoseconds = Int64(info.st_ctimespec.tv_nsec)
        }
    }
}

internal struct DAVFileUploadSelection: Equatable, Sendable {
    let folder: DAVFileLocalFolder
    let grantID: UUID
    let authority: DAVFileFolderAuthority
    let remote: [String]

    func originals(requireCurrent: @Sendable () async throws -> Void) async throws -> [DAVFileUploadOriginal] {
        try requireUploadDirection()
        try await requireCurrent()
        let directory = try folder.openCurrent()
        guard let entries = fdopendir(directory) else {
            close(directory)
            throw DAVFileFolderError.unsafeDirectory
        }
        defer { closedir(entries) }
        var candidates: [DAVFileUploadOriginal] = []
        var counts: [String: Int] = [:]
        var scanned = 0
        while true {
            if scanned.isMultiple(of: 128) { try await requireCurrent() }
            errno = 0
            guard let entry = readdir(entries) else {
                if errno != 0 { throw DAVFileFolderError.unsafeDirectory }
                break
            }
            scanned += 1
            let length = Int(entry.pointee.d_namlen)
            let name = withUnsafeBytes(of: &entry.pointee.d_name) { String(bytes: $0.prefix(length), encoding: .utf8) }
            guard let name, allowed(name) else { continue }
            counts[Self.comparisonName(name), default: 0] += 1
            var info = stat()
            guard fstatat(directory, name, &info, AT_SYMLINK_NOFOLLOW) == 0,
                  let version = DAVFileUploadOriginal.Version(info) else { continue }
            candidates.append(.init(name: name, selection: self, version: version))
        }
        try await requireCurrent()
        try folder.validate()
        return candidates.filter { counts[Self.comparisonName($0.name)] == 1 }
            .sorted { $0.name.utf8.lexicographicallyPrecedes($1.name.utf8) }
    }

    func read(_ original: DAVFileUploadOriginal, requireCurrent: @Sendable () async throws -> Void,
              receive: (Data) async throws -> Void) async throws -> DAVFileOriginalRead {
        try requireUploadDirection()
        try await requireCurrent()
        let directory = try folder.openCurrent()
        defer { close(directory) }
        try requireNamedOriginal(original, in: directory)
        let fd = openat(directory, original.name, O_RDONLY | O_NONBLOCK | O_NOFOLLOW | O_CLOEXEC)
        guard fd >= 0 else { throw DAVError.resourceScopeRejected }
        defer { close(fd) }
        let file = FileHandle(fileDescriptor: fd, closeOnDealloc: false)
        var hash = SHA256()
        var remaining = original.bytes
        while remaining > 0 {
            try await requireCurrent()
            try requireVersion(original, fd: fd, directory: directory)
            let limit = Int(min(remaining, 1024 * 1024))
            guard let block = try file.read(upToCount: limit), !block.isEmpty else { throw DAVError.invalidResponse }
            try requireVersion(original, fd: fd, directory: directory)
            try await receive(block)
            hash.update(data: block)
            remaining -= Int64(block.count)
        }
        try await requireCurrent()
        try folder.validate()
        try requireVersion(original, fd: fd, directory: directory)
        guard try file.read(upToCount: 1)?.isEmpty != false else { throw DAVError.invalidResponse }
        try requireVersion(original, fd: fd, directory: directory)
        return DAVFileOriginalRead(bytes: original.bytes, sha256: hash.finalize().map { String(format: "%02x", $0) }.joined())
    }

    func requireCurrentOriginal(_ original: DAVFileUploadOriginal) throws {
        try requireUploadDirection()
        let directory = try folder.openCurrent()
        defer { close(directory) }
        try requireNamedOriginal(original, in: directory)
    }

    private func requireNamedOriginal(_ original: DAVFileUploadOriginal, in directory: Int32) throws {
        var named = stat()
        guard original.selection == self, allowed(original.name),
              fstatat(directory, original.name, &named, AT_SYMLINK_NOFOLLOW) == 0,
              DAVFileUploadOriginal.Version(named) == original.version else { throw DAVError.resourceScopeRejected }
    }

    private func requireVersion(_ original: DAVFileUploadOriginal, fd: Int32, directory: Int32) throws {
        var opened = stat(), named = stat()
        guard fstat(fd, &opened) == 0, DAVFileUploadOriginal.Version(opened) == original.version,
              fstatat(directory, original.name, &named, AT_SYMLINK_NOFOLLOW) == 0,
              DAVFileUploadOriginal.Version(named) == original.version else { throw DAVError.resourceScopeRejected }
    }

    private func requireUploadDirection() throws {
        guard folder.direction == authority.direction, authority.direction.isUpload else { throw DAVError.resourceScopeRejected }
    }

    private func allowed(_ name: String) -> Bool {
        !name.isEmpty && !name.contains("/") && !name.contains("\\") && !name.lowercased().hasPrefix(".magnolie-")
            && !name.unicodeScalars.contains(where: { $0.value < 32 || $0.value == 127 })
            && authority.direction.originalExtensions.contains((name as NSString).pathExtension.lowercased())
    }

    private static func comparisonName(_ name: String) -> String {
        name.precomposedStringWithCanonicalMapping.lowercased()
    }
}
