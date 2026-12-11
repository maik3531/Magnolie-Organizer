import Darwin
import Foundation

public enum DAVFileFolderDirection: String, CaseIterable, Sendable {
    case photoUpload = "photo_upload", photoDownload = "photo_download"
    case videoUpload = "video_upload", videoDownload = "video_download"

    fileprivate var requiresWrite: Bool {
        switch self {
        case .photoUpload, .videoUpload: return false
        case .photoDownload, .videoDownload: return true
        }
    }
}

public enum DAVFileFolderError: Error, Equatable {
    case unsafeDirectory, insufficientAccess, directoryChanged
}

/// Native setup proof only; it is not a stored grant or a transfer authorization.
public struct DAVFileFolderSelection: Sendable {
    public let direction: DAVFileFolderDirection
    internal let remoteComponents: [String]
    internal let localFolder: DAVFileLocalFolder
    internal let accountRevision: String
    internal let bookSession: DAVBookSessionTicket
}

internal struct DAVFileLocalFolder: Sendable {
    private struct Identity: Equatable, Sendable {
        let device: Int64, inode: UInt64, birthSeconds: Int64, birthNanoseconds: Int64
    }

    internal let path: String
    private let direction: DAVFileFolderDirection
    private let identity: Identity

    init(selectedURL: URL, direction: DAVFileFolderDirection) throws {
        guard selectedURL.isFileURL, selectedURL.query == nil, selectedURL.fragment == nil,
              selectedURL.user == nil, selectedURL.password == nil, selectedURL.port == nil,
              selectedURL.host.map({ $0.isEmpty || $0.lowercased() == "localhost" }) ?? true else {
            throw DAVFileFolderError.unsafeDirectory
        }
        path = selectedURL.path
        self.direction = direction
        identity = try Self.readIdentity(at: path, direction: direction)
    }

    func validate() throws {
        guard try Self.readIdentity(at: path, direction: direction) == identity else {
            throw DAVFileFolderError.directoryChanged
        }
    }

    private static func readIdentity(at path: String, direction: DAVFileFolderDirection) throws -> Identity {
        guard path.hasPrefix("/"), !path.contains("\0") else { throw DAVFileFolderError.unsafeDirectory }
        let flags = O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC
        var directory = open("/", flags)
        guard directory >= 0 else { throw DAVFileFolderError.unsafeDirectory }
        defer { close(directory) }

        // Walk from a held parent so an alias in an intermediate component
        // cannot redirect the selected directory.
        for component in path.split(separator: "/") {
            guard component != ".", component != ".." else { throw DAVFileFolderError.unsafeDirectory }
            let next = String(component).withCString { openat(directory, $0, flags) }
            guard next >= 0 else { throw DAVFileFolderError.unsafeDirectory }
            close(directory)
            directory = next
        }

        var info = stat()
        guard fstat(directory, &info) == 0, info.st_mode & mode_t(S_IFMT) == mode_t(S_IFDIR),
              info.st_ino != 0 else { throw DAVFileFolderError.unsafeDirectory }
        let mode = R_OK | X_OK | (direction.requiresWrite ? W_OK : 0)
        guard faccessat(directory, ".", mode, AT_EACCESS) == 0 else { throw DAVFileFolderError.insufficientAccess }
        return Identity(device: Int64(info.st_dev), inode: UInt64(info.st_ino),
                        birthSeconds: Int64(info.st_birthtimespec.tv_sec), birthNanoseconds: Int64(info.st_birthtimespec.tv_nsec))
    }
}
