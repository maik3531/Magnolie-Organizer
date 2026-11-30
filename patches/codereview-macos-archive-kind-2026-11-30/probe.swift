import Foundation

enum FileImportProtocol {
    static let maximumInputBytes = 32 * 1024 * 1024
    static let maximumHeaderBytes = 8192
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
enum Encryption {
    static var opened = Data()
    static func openArchivePayload(_ text: String, password: String) throws -> Data {
        guard password == "correct" else { throw BetaError("wrong password") }
        return opened
    }
}
@main struct Probe {
    static func main() throws {
        let dir = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: dir) }
        let url = dir.appendingPathComponent("same-name.json")
        let manifest = String(repeating: "a", count: 64), archiveHash = String(repeating: "b", count: 64)
        let cipher = Data(#"{"magnolie":"magnolie-verschluesselt","exactBook":true}"#.utf8)
        func payload(_ suffix: String = "", platform: String = "windows") -> Data {
            Data(("{\"magnolie\":\"magnolie-gesamtarchiv\",\"plattform\":\"" + platform + "\",\"daten\":{}" + suffix + "}").utf8)
        }
        let ordinary = payload(), exact = payload(",\"exactBook\":true")
        var calls = 0, successes = 0, failures = 0
        func require(_ ok: Bool) throws { if !ok { throw BetaError("assertion failed") } }
        func run(_ input: ArchiveImportProtocol.Input) throws -> ArchiveImportProtocol.Receipt {
            let header = try Document.object(String(decoding: input.header, as: UTF8.self))
            try require(header["format"] as? String == input.kind.rawValue)
            var wire = try JSONSerialization.data(withJSONObject: ["schema":1,"ok":true,"format":input.kind.rawValue,"name":input.name,"sourceSHA256":input.sourceSHA256,"parserManifestSHA256":manifest,"archive":["fassung":1,"datenschema":3,"sha256":archiveHash]])
            wire.append(10)
            return try ArchiveImportProtocol.response(wire, input: input, manifestSHA256: manifest)
        }
        func check(_ bytes: Data, decrypted: Data? = nil, runner: ((ArchiveImportProtocol.Input) throws -> ArchiveImportProtocol.Receipt)? = nil) throws -> ArchiveImportSelection.Checked {
            Encryption.opened = decrypted ?? Data()
            let selected = decrypted == nil ? bytes : cipher
            try selected.write(to: url, options: .atomic)
            let selection = try ArchiveImportSelection(url: url, read: { try Data(contentsOf: $0) })
            return try selection.check(password: decrypted == nil ? nil : "correct", language: "de", timeZone: "Europe/Berlin", homeCountry: "DE", read: { try Data(contentsOf: $0) }, run: { input in
                calls += 1
                try require(input.bytes == (decrypted ?? bytes))
                return try (runner ?? run)(input)
            })
        }
        func test(_ label: String, _ body: () throws -> Void) {
            calls = 0
            do { try body(); successes += 1; print("PASS \(label)") }
            catch { failures += 1; print("FAIL \(label): \(error.localizedDescription)") }
        }
        func accept(_ data: Data, _ kind: ArchiveImportProtocol.Kind, encrypted: Bool = false) throws {
            let checked = try check(data, decrypted: encrypted ? data : nil)
            try require(checked.receipt.kind == kind && checked.payload == data && checked.receipt.sourceSHA256 == FileImportProtocol.digest(data) && checked.originalSHA256 == FileImportProtocol.digest(encrypted ? cipher : data) && calls == 1)
        }
        func reject(_ body: () throws -> Void, calls expected: Int = 0) throws {
            do { try body() } catch { try require(calls == expected); return }
            throw BetaError("expected rejection")
        }
        test("legacy missing marker") { try accept(ordinary, .ordinary) }
        test("explicit false") { try accept(payload(",\"exactBook\":false"), .ordinary) }
        test("exact true") { try accept(exact, .exactBook) }
        test("encrypted exact") { try accept(exact, .exactBook, encrypted: true) }
        test("encrypted ordinary ignores envelope marker") { try accept(ordinary, .ordinary, encrypted: true) }
        test("nested marker is not root marker") { try accept(Data(#"{"magnolie":"magnolie-gesamtarchiv","daten":{"exactBook":true}}"#.utf8), .ordinary) }
        for invalid in ["1","0","1.0","\"true\"","null","[]","{}"] {
            test("invalid marker \(invalid)") { try reject { _ = try check(payload(",\"exactBook\":" + invalid)) } }
        }
        test("exact on linux") { try reject { _ = try check(payload(",\"exactBook\":true", platform: "linux")) } }
        test("duplicate escaped marker after decrypt") { try reject { _ = try check(exact, decrypted: payload(",\"exactBook\":true,\"exact\\u0042ook\":false")) } }
        test("invalid decrypted root") { try reject { _ = try check(exact, decrypted: Data("{}".utf8)) } }
        test("invalid decrypted UTF8") { try reject { _ = try check(exact, decrypted: Data([255])) } }
        test("oversize decrypted payload") { try reject { _ = try check(exact, decrypted: Data(repeating: 0, count: FileImportProtocol.maximumInputBytes + 1)) } }
        for (data, label) in [(ordinary,"ordinary"),(exact,"exact")] {
            test("same hash wrong kind \(label)") { try reject({ _ = try check(data, runner: { input in
                let receipt = try run(input)
                return .init(sourceSHA256: receipt.sourceSHA256, parserManifestSHA256: receipt.parserManifestSHA256, archiveSHA256: receipt.archiveSHA256, version: receipt.version, dataSchema: receipt.dataSchema, kind: input.kind == .ordinary ? .exactBook : .ordinary)
            }) }, calls: 1) }
        }
        test("helper rejection no fallback") { try reject({ _ = try check(exact, runner: { _ in throw BetaError("helper rejected") }) }, calls: 1) }
        test("file changed during exact check") { try reject({ _ = try check(exact, runner: { input in let receipt = try run(input); try ordinary.write(to: url, options: .atomic); return receipt }) }, calls: 1) }
        print("\(successes)/\(successes + failures) passed")
        if failures != 0 { exit(1) }
    }
}
