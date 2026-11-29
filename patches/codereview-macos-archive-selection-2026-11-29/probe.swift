import Foundation

enum FileImportProtocol {
    static let maximumInputBytes = 32 * 1024 * 1024
    static let maximumHeaderBytes = 8192
    // Test adapter: real SHA-256 of the supplied bytes, no Apple CryptoKit claim.
    static func digest(_ data: Data) -> String {
        let p = Process(), stdin = Pipe(), stdout = Pipe()
        p.executableURL = URL(fileURLWithPath: "/usr/bin/sha256sum")
        p.standardInput = stdin; p.standardOutput = stdout
        try! p.run()
        try! stdin.fileHandleForWriting.write(contentsOf: data)
        try! stdin.fileHandleForWriting.close()
        let output = stdout.fileHandleForReading.readDataToEndOfFile()
        p.waitUntilExit(); precondition(p.terminationStatus == 0)
        return String(decoding: output, as: UTF8.self).components(separatedBy: " ")[0]
    }
}
let clear = Data(" {\"magnolie\":\"magnolie-gesamtarchiv\",\"daten\":{\"x\":1E03}}\n".utf8)
let cipher = Data("{\"magnolie\":\"magnolie-verschluesselt\",\"daten\":\"test-only\"}".utf8)
enum Encryption {
    static var calls = 0
    static func openArchivePayload(_ text: String, password: String) throws -> Data {
        calls += 1
        guard Data(text.utf8) == cipher, password == "correct" else { throw BetaError("secret parser detail") }
        return clear
    }
}
@main struct Probe {
    static func main() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: dir) }
        let url = dir.appendingPathComponent("selection.json")
        var successes = 0, failures = 0, calls = 0, reads = 0
        let manifest = String(repeating: "a", count: 64)
        let archiveHash = String(repeating: "b", count: 64)
        func read(_ file: URL) throws -> Data { reads += 1; return try Data(contentsOf: file) }
        func select(_ data: Data) throws -> ArchiveImportSelection {
            try data.write(to: url, options: .atomic)
            return try ArchiveImportSelection(url: url, read: read)
        }
        func run(_ input: ArchiveImportProtocol.Input) throws -> ArchiveImportProtocol.Receipt {
            calls += 1
            guard input.bytes == clear, input.name == "selection.json" else { throw BetaError("wrong payload") }
            var wire = try JSONSerialization.data(withJSONObject: ["schema": 1, "ok": true, "format": "archive_payload", "name": input.name,
                "sourceSHA256": input.sourceSHA256, "parserManifestSHA256": manifest,
                "archive": ["fassung": 1, "datenschema": 3, "sha256": archiveHash]])
            wire.append(10)
            return try ArchiveImportProtocol.response(wire, input: input, manifestSHA256: manifest)
        }
        func check(_ s: ArchiveImportSelection, _ password: String? = nil,
                   runner: ((ArchiveImportProtocol.Input) throws -> ArchiveImportProtocol.Receipt)? = nil) throws -> ArchiveImportSelection.Checked {
            try s.check(password: password, language: "de", timeZone: "Europe/Berlin", homeCountry: "DE", read: read, run: runner ?? run)
        }
        func require(_ ok: Bool) throws { if !ok { throw BetaError("assertion failed") } }
        func reject(_ expected: String, _ body: () throws -> Void) throws {
            do { try body() } catch { try require(error.localizedDescription == expected); return }
            throw BetaError("expected rejection")
        }
        func test(_ label: String, _ body: () throws -> Void) {
            calls = 0; reads = 0; Encryption.calls = 0
            do { try body(); successes += 1; print("PASS \(label)") }
            catch { failures += 1; print("FAIL \(label): \(error.localizedDescription)") }
        }
        test("plaintext exact bytes, original and receipt bound") {
            let s = try select(clear), c = try check(s)
            try require(!s.encrypted && c.payload == clear && c.originalSHA256 == FileImportProtocol.digest(clear) && c.receipt.sourceSHA256 == c.originalSHA256 && calls == 1 && reads == 3 && Encryption.calls == 0)
        }
        test("encrypted input uses original ciphertext and clear receipt") {
            let s = try select(cipher), c = try check(s, "correct")
            try require(s.encrypted && c.payload == clear && c.originalSHA256 == FileImportProtocol.digest(cipher) && c.receipt.sourceSHA256 == FileImportProtocol.digest(clear) && c.originalSHA256 != c.receipt.sourceSHA256 && calls == 1 && reads == 3 && Encryption.calls == 1)
        }
        test("wrong password sanitized, helper not run") {
            let s = try select(cipher)
            try reject("The complete archive could not be unlocked.") { _ = try check(s, "wrong") }
            try require(calls == 0 && Encryption.calls == 1)
        }
        test("missing password does not decrypt") {
            let s = try select(cipher)
            try reject("The complete archive could not be unlocked.") { _ = try check(s) }
            try require(calls == 0 && Encryption.calls == 0)
        }
        test("plaintext password rejected") {
            let s = try select(clear)
            try reject("Unexpected archive password.") { _ = try check(s, "correct") }
            try require(calls == 0 && Encryption.calls == 0)
        }
        test("ordinary book rejected before helper") {
            try reject("The selected file is not a complete archive.") { _ = try select(Data("{\"termine\":[]}".utf8)) }
            try require(calls == 0)
        }
        test("duplicate marker rejected by original parser") {
            try reject("The selected file is not a complete archive.") { _ = try select(Data("{\"magnolie\":\"magnolie-gesamtarchiv\",\"magnolie\":\"magnolie-verschluesselt\"}".utf8)) }
            try require(calls == 0)
        }
        test("non-UTF8 rejected") {
            try reject("The selected file is not a complete archive.") { _ = try select(Data([255])) }
        }
        test("remote URL never read") {
            try reject("A local selected archive is required.") { _ = try ArchiveImportSelection(url: URL(string: "https://example.invalid/a")!, read: read) }
            try require(reads == 0)
        }
        test("original changed before verification") {
            let s = try select(cipher); try clear.write(to: url, options: .atomic)
            try reject("The selected archive changed. Select it again.") { _ = try check(s, "correct") }
            try require(calls == 0 && Encryption.calls == 0)
        }
        test("original removed before verification") {
            let s = try select(clear); try FileManager.default.removeItem(at: url)
            try reject("The selected archive is unavailable or exceeds the import limit.") { _ = try check(s) }
            try require(calls == 0)
        }
        test("original changed during helper") {
            let s = try select(clear)
            try reject("The selected archive changed. Select it again.") {
                _ = try check(s, runner: { input in let receipt = try run(input); try cipher.write(to: url, options: .atomic); return receipt })
            }
            try require(calls == 1 && reads == 3)
        }
        test("foreign source receipt rejected") {
            let s = try select(clear)
            try reject("The complete archive check did not match the selected payload.") {
                _ = try check(s, runner: { input in
                    let c = try run(input)
                    return .init(sourceSHA256: String(repeating: "c", count: 64), parserManifestSHA256: c.parserManifestSHA256, archiveSHA256: c.archiveSHA256, version: c.version, dataSchema: c.dataSchema)
                })
            }
            try require(calls == 1)
        }
        test("helper failure never returns checked payload") {
            let s = try select(clear)
            try reject("test helper failed") { _ = try check(s, runner: { _ in throw BetaError("test helper failed") }) }
        }
        test("oversize selection rejected") {
            try reject("The selected archive is unavailable or exceeds the import limit.") {
                _ = try ArchiveImportSelection(url: url, read: { _ in Data(repeating: 0, count: FileImportProtocol.maximumInputBytes + 1) })
            }
        }
        print("\(successes)/\(successes + failures) passed")
        if failures != 0 { exit(1) }
    }
}
