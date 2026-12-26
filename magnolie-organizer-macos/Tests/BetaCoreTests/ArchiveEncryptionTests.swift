#if canImport(CryptoKit) && canImport(CommonCrypto)
import Foundation
import XCTest
@testable import BetaCore

final class ArchiveEncryptionTests: XCTestCase {
    private let password = "prüf-Passwort"

    private func vectors() throws -> [String: String] {
        let url = try XCTUnwrap(Bundle.module.url(forResource: "archive-encryption-vectors", withExtension: "json", subdirectory: "Fixtures"))
        return try XCTUnwrap(JSONSerialization.jsonObject(with: Data(contentsOf: url)) as? [String: String])
    }

    private func changed(_ text: String, _ field: String, _ value: Any) throws -> String {
        var root = try Document.object(text)
        root[field] = value
        return try Document.encode(root)
    }

    private func flipped(_ text: String, _ field: String) throws -> String {
        let root = try Document.object(text)
        let encoded = try XCTUnwrap(root[field] as? String)
        var bytes = try XCTUnwrap(Data(base64Encoded: encoded))
        bytes[0] ^= 1
        return try changed(text, field, bytes.base64EncodedString())
    }

    func testArchiveOpeningPreservesBytesAndProfileBoundary() throws {
        let v = try vectors()
        let expected = try XCTUnwrap(Data(base64Encoded: XCTUnwrap(v["archiveBytes"])))
        let book = try XCTUnwrap(Data(base64Encoded: XCTUnwrap(v["bookBytes"])))
        for version in [1, 2] {
            let archive = try XCTUnwrap(v["archive\(version)"])
            let profile = try XCTUnwrap(v["book\(version)"])
            XCTAssertEqual(try Encryption.openArchivePayload(archive, password: password), expected)
            XCTAssertThrowsError(try Encryption.unlock(archive, password: password))
            XCTAssertThrowsError(try Encryption.openArchivePayload(profile, password: password))
            let (text, session) = try Encryption.unlock(profile, password: password)
            XCTAssertEqual(Data(text.utf8), book)
            let saved = try session.encrypt(text)
            XCTAssertEqual(try session.openSnapshot(saved), text)
            XCTAssertEqual(try Document.object(saved)["extension"] as? String, "keep")
        }
        let plaintext = try XCTUnwrap(String(data: expected, encoding: .utf8))
        XCTAssertThrowsError(try Encryption.openArchivePayload(plaintext, password: password))
    }

    func testArchiveOpeningRejectsInvalidEnvelopesAndPayloads() throws {
        let v = try vectors()
        for version in [1, 2] {
            let archive = try XCTUnwrap(v["archive\(version)"])
            XCTAssertThrowsError(try Encryption.openArchivePayload(archive, password: "wrong"))
            for field in ["daten", version == 1 ? "nonce" : "datenNonce"] + (version == 2 ? ["dekKennung", "dekNonce", "dekDaten"] : []) {
                let bad = try flipped(archive, field)
                XCTAssertThrowsError(try Encryption.openArchivePayload(bad, password: password), field)
            }
            for name in ["unknown", "invalidUTF8", "duplicate"] {
                let bad = try XCTUnwrap(v[name + String(version)])
                XCTAssertThrowsError(try Encryption.openArchivePayload(bad, password: password), name)
            }
            let invalid: [(String, Any)] = [("runden", true), ("runden", 49_999), ("fassung", true), ("verfahren", "other"), ("salz", "AA==")]
            for (field, value) in invalid {
                let bad = try changed(archive, field, value)
                XCTAssertThrowsError(try Encryption.openArchivePayload(bad, password: password), field)
            }
        }
    }
}
#endif
