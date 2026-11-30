import Foundation
struct BetaError: Error { let message: String; init(_ message:String) { self.message=message } }
struct OpaqueUTF8Identity: Hashable { let bytes: [UInt8]; init(_ value:String) { bytes=Array(value.utf8) } }
public enum ArchiveTaskGraph { static func normalize(_ tasks:[Any]) throws -> [Any] { fatalError("ordinary graph not in this probe") } }
public enum ArchiveImportProtocol {
    public enum Kind: String { case ordinary = "archive_payload"; case exactBook = "archive_exact_book" }
    public struct Receipt {
        public let sourceSHA256: String, parserManifestSHA256: String, archiveSHA256: String
        public let version: Int, dataSchema: Int
        public let kind: Kind
    }
}
public struct ArchiveImportSelection {
    public struct Checked {
        public let payload: Data
        public let originalSHA256: String
        public let receipt: ArchiveImportProtocol.Receipt
    }
}
enum FileImportProtocol {
    static func digest(_ data: Data) -> String {
        let p = Process(), input = Pipe(), output = Pipe()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/sha256sum")
        p.standardInput = input; p.standardOutput = output
        try! p.run()
        try! input.fileHandleForWriting.write(contentsOf: data)
        try! input.fileHandleForWriting.close()
        let result = output.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit(); precondition(p.terminationStatus == 0)
        return String(decoding: result, as: UTF8.self).components(separatedBy: " ")[0]
    }
}
