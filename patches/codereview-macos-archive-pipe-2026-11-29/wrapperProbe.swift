import Foundation
struct BetaError: LocalizedError { let message: String; init(_ message: String) { self.message = message }; var errorDescription: String? { message } }
enum Document { static func object(_ text: String) throws -> [String: Any] { try JSONSerialization.jsonObject(with: Data(text.utf8)) as! [String: Any] } }
enum FileImportProtocol { static func digest(_ bytes: Data) -> String { bytes.base64EncodedString() } }
enum ArchiveImportProtocol {
    static let maximumReceiptBytes = 32768
    struct Input { let header, bytes: Data }
    struct Receipt { let response, manifestHash: String }
    static func response(_ data: Data, input: Input, manifestSHA256: String) throws -> Receipt {
        Receipt(response: String(decoding: data, as: UTF8.self), manifestHash: manifestSHA256)
    }
}
@main struct Probe {
    static func main() throws {
        let fm = FileManager.default, bundle = fm.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        defer { try? fm.removeItem(at: bundle) }
        let contents = bundle.appendingPathComponent("Contents")
        let bin = contents.appendingPathComponent("Helpers/ImportPython.app/Contents/MacOS")
        let res = contents.appendingPathComponent("Resources/ImportHelper")
        try fm.createDirectory(at: bin, withIntermediateDirectories: true)
        try fm.createDirectory(at: res, withIntermediateDirectories: true)
        try fm.copyItem(at: URL(fileURLWithPath: "/usr/bin/python3").resolvingSymlinksInPath(), to: bin.appendingPathComponent("python3.15"))
        try Data("import sys; assert sys.stdin.buffer.read()==b'header\\npayload'; print('ok')\n".utf8).write(to: res.appendingPathComponent("helper.py"))
        let manifest = res.appendingPathComponent("manifest.json")
        let input = ArchiveImportProtocol.Input(header: Data("header\n".utf8), bytes: Data("payload".utf8))
        let values = ["{\"archivePayloadProtocol\":1}", "{}", "{\"archivePayloadProtocol\":true}", "{\"archivePayloadProtocol\":2}", "{\"archivePayloadProtocol\":\"1\"}", String(repeating:"x",count:524289)]
        for (i, value) in values.enumerated() {
            let bytes = Data(value.utf8); try bytes.write(to: manifest)
            do {
                let result = try FileImportProcess.runArchive(input, bundle: bundle)
                guard i == 0, result.response == "ok\n", result.manifestHash == bytes.base64EncodedString() else { throw NSError(domain:"wrong receipt",code:1) }
            } catch let error as BetaError {
                guard i != 0, error.localizedDescription == "The private import runtime does not support complete archives." else { throw error }
            }
            print("PASS manifest case \(i)")
        }
        print("6/6 manifest dispatch cases passed (controlled parser/hash/receipt doubles)")
    }
}
