import Foundation
import CoreFoundation

enum FileImportProcess {
    private static func fixedFile(_ root: URL, _ relative: String) throws -> URL {
        let canonicalRoot = root.resolvingSymlinksInPath().standardizedFileURL
        let file = canonicalRoot.appendingPathComponent(relative).standardizedFileURL
        guard file.resolvingSymlinksInPath() == file, file.path.hasPrefix(canonicalRoot.path + "/"),
              (try file.resourceValues(forKeys: [.isRegularFileKey])).isRegularFile == true else {
            throw BetaError("The private import runtime is missing or linked outside the app.")
        }
        return file
    }

    static func runArchive(_ input: ArchiveImportProtocol.Input, bundle: URL) throws -> ArchiveImportProtocol.Receipt {
        let contents = bundle.resolvingSymlinksInPath().appendingPathComponent("Contents")
        let executable = try fixedFile(contents, "Helpers/ImportPython.app/Contents/MacOS/python3.15")
        let helper = try fixedFile(contents, "Resources/ImportHelper/helper.py")
        let manifest = try fixedFile(contents, "Resources/ImportHelper/manifest.json")
        let handle = try FileHandle(forReadingFrom: manifest)
        defer { try? handle.close() }
        let manifestBytes = try handle.read(upToCount: 512 * 1024 + 1) ?? Data()
        guard manifestBytes.count <= 512 * 1024,
              let manifestText = String(data: manifestBytes, encoding: .utf8),
              let fields = try? Document.object(manifestText),
              let version = fields["archivePayloadProtocol"] as? NSNumber,
              CFGetTypeID(version) != CFBooleanGetTypeID(), version.doubleValue == 1 else {
            throw BetaError("The private import runtime does not support complete archives.")
        }
        let manifestHash = FileImportProtocol.digest(manifestBytes)
        let response = try ArchiveImportPipe.run(executable: executable,
            arguments: ["-I", "-S", "-B", helper.path],
            environment: ["PATH": "/usr/bin:/bin:/usr/sbin:/sbin", "LANG": "C.UTF-8", "LC_ALL": "C.UTF-8"],
            directory: helper.deletingLastPathComponent(), header: input.header, payload: input.bytes,
            outputLimit: ArchiveImportProtocol.maximumReceiptBytes)
        return try ArchiveImportProtocol.response(response, input: input, manifestSHA256: manifestHash)
    }
}
