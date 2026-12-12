import Darwin
import Foundation

public enum DAVFileFolderDirection: String, CaseIterable, Codable, Sendable {
    case photoUpload = "photo_upload", photoDownload = "photo_download"
    case videoUpload = "video_upload", videoDownload = "video_download"

    internal var isUpload: Bool {
        switch self {
        case .photoUpload, .videoUpload: return true
        case .photoDownload, .videoDownload: return false
        }
    }

    internal var originalExtensions: Set<String> {
        switch self {
        case .photoUpload, .photoDownload: return Self.photoOriginals
        case .videoUpload, .videoDownload: return Self.videoOriginals
        }
    }

    private static let photoOriginals: Set<String> = ["jpg", "jpeg", "png", "gif", "webp", "heic", "heif", "avif", "bmp", "tif", "tiff", "dng"]
    private static let videoOriginals: Set<String> = ["mp4", "mov", "mkv", "webm", "avi", "m4v", "mpeg", "mpg", "ogv", "wmv", "ts"]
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

internal struct DAVFileLocalFolder: Codable, Equatable, Sendable {
    private struct Identity: Codable, Equatable, Sendable {
        let device: Int64, inode: UInt64, birthSeconds: Int64, birthNanoseconds: Int64
    }

    internal let path: String
    internal let direction: DAVFileFolderDirection
    private let identity: Identity

    init(selectedURL: URL, direction: DAVFileFolderDirection) throws {
        guard selectedURL.isFileURL, selectedURL.query == nil, selectedURL.fragment == nil,
              selectedURL.user == nil, selectedURL.password == nil, selectedURL.port == nil,
              selectedURL.host.map({ $0.isEmpty || $0.lowercased() == "localhost" }) ?? true else {
            throw DAVFileFolderError.unsafeDirectory
        }
        path = selectedURL.path
        self.direction = direction
        let directory = try Self.openDirectory(at: path)
        defer { close(directory) }
        identity = try Self.readIdentity(directory, direction: direction)
    }

    func validate() throws {
        let directory = try openCurrent()
        close(directory)
    }

    // The caller owns this descriptor; subsequent leaf operations can stay
    // relative to the exact folder selected and verified by the native picker.
    func openCurrent() throws -> Int32 {
        let directory = try Self.openDirectory(at: path)
        do {
            guard try Self.readIdentity(directory, direction: direction) == identity else {
                throw DAVFileFolderError.directoryChanged
            }
            return directory
        } catch {
            close(directory)
            throw error
        }
    }

    static func == (left: Self, right: Self) -> Bool {
        OpaqueUTF8Identity(left.path) == OpaqueUTF8Identity(right.path)
            && left.direction == right.direction && left.identity == right.identity
    }

    private static func openDirectory(at path: String) throws -> Int32 {
        guard path.hasPrefix("/"), !path.contains("\0"),
              !path.split(separator: "/").contains(where: { $0 == "." || $0 == ".." }) else {
            throw DAVFileFolderError.unsafeDirectory
        }
        // Darwin rejects symlinks in the entire path in one open. Ancestors
        // need search permission, but only the selected directory needs read.
        let directory = open(path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW_ANY | O_CLOEXEC)
        guard directory >= 0 else { throw DAVFileFolderError.unsafeDirectory }
        return directory
    }

    private static func readIdentity(_ directory: Int32, direction: DAVFileFolderDirection) throws -> Identity {
        var info = stat()
        guard fstat(directory, &info) == 0, info.st_mode & mode_t(S_IFMT) == mode_t(S_IFDIR),
              info.st_ino != 0 else { throw DAVFileFolderError.unsafeDirectory }
        let mode = R_OK | X_OK | (direction.isUpload ? 0 : W_OK)
        guard faccessat(directory, ".", mode, AT_EACCESS) == 0 else { throw DAVFileFolderError.insufficientAccess }
        return Identity(device: Int64(info.st_dev), inode: UInt64(info.st_ino),
                        birthSeconds: Int64(info.st_birthtimespec.tv_sec), birthNanoseconds: Int64(info.st_birthtimespec.tv_nsec))
    }
}
