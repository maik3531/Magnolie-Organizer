import Foundation
import XCTest
@testable import BetaCore

final class ArchiveImportProtocolTests: XCTestCase {
    let manifest = String(repeating: "a", count: 64)
    let archiveHash = String(repeating: "b", count: 64)
    func input(bytes: Data = Data("abc".utf8), name: String = "caf\u{00e9}.magnolie",
               language: String = "de-de", country: String = "DE", zone: String = "Europe/Berlin") throws -> ArchiveImportProtocol.Input {
        try .init(bytes: bytes, name: name, language: language, timeZone: zone, homeCountry: country)
    }
    func envelope(_ source: ArchiveImportProtocol.Input) -> [String: Any] {
        ["schema": 1, "ok": true, "format": "archive_payload", "name": source.name,
         "sourceSHA256": source.sourceSHA256, "parserManifestSHA256": manifest,
         "archive": ["fassung": 1, "datenschema": 3, "sha256": archiveHash]]
    }
    func wire(_ value: [String: Any]) throws -> Data {
        var bytes = try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys]); bytes.append(10); return bytes
    }
    func testOriginalBytesAndValidReceipts() throws {
        let source = try input()
        XCTAssertEqual(source.bytes, Data("abc".utf8))
        XCTAssertEqual(source.sourceSHA256, "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad")
        XCTAssertEqual(source.header.last, 10)
        let fields = try XCTUnwrap(JSONSerialization.jsonObject(with: source.header) as? [String: Any])
        XCTAssertEqual(Set(fields.keys), Set(["schema", "format", "name", "language", "timeZone", "homeCountry", "byteLength", "sha256"]))
        XCTAssertEqual(fields["format"] as? String, "archive_payload")
        XCTAssertEqual(fields["name"] as? String, source.name)
        XCTAssertEqual(fields["byteLength"] as? Int, 3)
        XCTAssertEqual(fields["sha256"] as? String, source.sourceSHA256)
        XCTAssertEqual(fields["language"] as? String, "de-de")
        XCTAssertEqual(fields["timeZone"] as? String, "Europe/Berlin")
        XCTAssertEqual(fields["homeCountry"] as? String, "DE")
        for schema in 1...3 {
            var value = envelope(source)
            value["archive"] = ["fassung": 1, "datenschema": schema, "sha256": archiveHash]
            let receipt = try ArchiveImportProtocol.response(wire(value), input: source, manifestSHA256: manifest)
            XCTAssertEqual(receipt.version, 1)
            XCTAssertEqual(receipt.dataSchema, schema)
            XCTAssertEqual(receipt.archiveSHA256, archiveHash)
            XCTAssertEqual(receipt.sourceSHA256, source.sourceSHA256)
            XCTAssertEqual(receipt.parserManifestSHA256, manifest)
        }
    }
    func testInvalidInput() throws {
        for name in ["", ".", "..", "../a", "a/b", "a\\b", "a\n", "a\u{0}", String(repeating: "x", count: 1025)] {
            XCTAssertThrowsError(try input(name: name), name)
        }
        for bytes in [Data(), Data(repeating: 0, count: FileImportProtocol.maximumInputBytes + 1)] {
            XCTAssertThrowsError(try input(bytes: bytes))
        }
        for lang in ["DE", "de\n", "de-", "", String(repeating: "de-", count: 22)] {
            XCTAssertThrowsError(try input(language: lang))
        }
        for country in ["de", "DE\n", "DEU", ""] { XCTAssertThrowsError(try input(country: country)) }
        for zone in ["", String(repeating: "a", count: 129)] { XCTAssertThrowsError(try input(zone: zone)) }
    }
    func testRejectForeignAndMalformedReceipts() throws {
        let source = try input(), valid = envelope(try input())
        let changes: [(String, Any)] = [("schema", true), ("schema", 2), ("schema", 1.5), ("ok", 1), ("ok", false),
            ("format", "lotus"), ("name", "cafe\u{0301}.magnolie"), ("name", "other.magnolie"),
            ("sourceSHA256", String(repeating: "c", count: 64)), ("parserManifestSHA256", String(repeating: "c", count: 64)),
            ("result", [:] as [String: Any]), ("extra", true), ("archive", NSNull())]
        for (key, bad) in changes {
            var value = valid; value[key] = bad
            XCTAssertThrowsError(try ArchiveImportProtocol.response(wire(value), input: source, manifestSHA256: manifest), key)
        }
        for key in valid.keys {
            var value = valid; value.removeValue(forKey: key)
            XCTAssertThrowsError(try ArchiveImportProtocol.response(wire(value), input: source, manifestSHA256: manifest), key)
        }
        for (key, bad) in [("fassung", true as Any), ("fassung", 2), ("datenschema", false), ("datenschema", 0),
                           ("datenschema", 4), ("datenschema", 1.5), ("sha256", "wrong"), ("sha256", archiveHash + "\n"),
                           ("sha256", archiveHash.uppercased()), ("daten", [:] as [String: Any])] {
            var value = valid, archive = valid["archive"] as! [String: Any]
            archive[key] = bad; value["archive"] = archive
            XCTAssertThrowsError(try ArchiveImportProtocol.response(wire(value), input: source, manifestSHA256: manifest), key)
        }
        for badManifest in ["", manifest + "\n", manifest.uppercased()] {
            XCTAssertThrowsError(try ArchiveImportProtocol.response(wire(valid), input: source, manifestSHA256: badManifest))
        }
        let other = try input(bytes: Data("changed".utf8))
        XCTAssertThrowsError(try ArchiveImportProtocol.response(wire(valid), input: other, manifestSHA256: manifest))
    }
    func testFramingErrorsAndClassicSeparation() throws {
        let source = try input(), valid = try wire(envelope(try input()))
        var truncated = valid; truncated.removeLast()
        let text = String(decoding: valid, as: UTF8.self)
        let duplicate = Data(text.replacingOccurrences(of: "\"schema\":1", with: "\"schema\":1,\"schema\":1").utf8)
        let nestedDuplicate = Data(text.replacingOccurrences(of: "\"fassung\":1", with: "\"fassung\":1,\"fassung\":1").utf8)
        for bad in [Data(), truncated, valid + valid, valid + Data([10]), Data([255, 10]), duplicate, nestedDuplicate,
                    Data(repeating: 32, count: ArchiveImportProtocol.maximumReceiptBytes) + Data([10])] {
            XCTAssertThrowsError(try ArchiveImportProtocol.response(bad, input: source, manifestSHA256: manifest))
        }
        let failure: [String: Any] = ["schema": 1, "ok": false, "sourceSHA256": source.sourceSHA256,
            "parserManifestSHA256": manifest, "error": ["code": "invalid", "message": "PRIVATE_ARCHIVE_DATA"]]
        XCTAssertThrowsError(try ArchiveImportProtocol.response(wire(failure), input: source, manifestSHA256: manifest)) {
            XCTAssertFalse($0.localizedDescription.contains("PRIVATE_ARCHIVE_DATA"))
        }
        XCTAssertEqual(FileImportProtocol.formats, Set([
            "ics", "lotus", "vcf", "claws", "ldif", "muell", "thunderbird_contacts", "thunderbird_calendar",
        ]))
        XCTAssertThrowsError(try FileImportProtocol.Input(bytes: source.bytes, format: "archive_payload", name: source.name,
            language: "de", timeZone: "Europe/Berlin", homeCountry: "DE"))
        for format in FileImportProtocol.formats {
            let classic = try FileImportProtocol.Input(bytes: source.bytes, format: format, name: source.name,
                language: "de", timeZone: "Europe/Berlin", homeCountry: "DE")
            XCTAssertThrowsError(try FileImportProtocol.response(valid, input: classic, manifestSHA256: manifest))
            let classicResponse: [String: Any] = ["schema": 1, "ok": true, "format": format, "name": source.name,
                "sourceSHA256": source.sourceSHA256, "parserManifestSHA256": manifest, "result": ["notizen": []]]
            XCTAssertNoThrow(try FileImportProtocol.response(wire(classicResponse), input: classic, manifestSHA256: manifest))
            XCTAssertThrowsError(try ArchiveImportProtocol.response(wire(classicResponse), input: source, manifestSHA256: manifest))
        }
    }
}
