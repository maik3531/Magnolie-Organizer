import Foundation
import XCTest
@testable import BetaCore

/// Issue #258: the native request parser, production regional transaction and
/// actual AtomicStore are used together. These tests do not claim WKWebView UI.
final class RegionalSettingsResponseTests: XCTestCase {
    private let settings: [String: String] = [
        "language": "en", "formatLocale": "system", "hourCycle": "h23",
        "firstDayOfWeek": "monday", "weekRule": "iso", "temperatureUnit": "celsius",
        "timeZone": "Asia/Tokyo", "homeCountry": "DE"]
    private let seed = #"{"termine":[{"id":"local","datum":"2026-03-29","zeit":"09:00","tzid":"Europe/Berlin"},{"id":"utc","datum":"2026-03-29","zeit":"07:00","tzid":"UTC"}],"aufgaben":[{"id":"due","ical":["DUE;TZID=Europe/Berlin:20260329T090000"]}],"kontakte":[],"notizen":[],"futureRoot":{"opaque":"keep"},"einstellungen":{"futureSetting":true,"regional":{"timeZone":"Europe/Berlin","extension":"keep"}}}"#

    private func fields(identifier: Any = "regional-test-258") -> [String: Any] {
        ["cmd": "regional_einstellungen", "requestId": identifier, "regional": settings]
    }

    private func request(identifier: String = "regional-test-258") throws -> Request {
        try Request(Document.encode(fields(identifier: identifier)))
    }

    private func temporaryDirectory() -> URL {
        FileManager.default.temporaryDirectory.resolvingSymlinksInPath()
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
    }

    func testRegionalRequestRequiresItsOwnNonemptyBoundedStringIdentifier() throws {
        let identifier = "regional-258-\"-\\-ä"
        XCTAssertEqual(try request(identifier: identifier).text("requestId"), identifier)
        XCTAssertNoThrow(try request(identifier: String(repeating: "ä", count: 512)))
        var missing = fields(); missing.removeValue(forKey: "requestId")
        XCTAssertThrowsError(try Request(Document.encode(missing)))
        let invalid: [Any] = ["", String(repeating: "ä", count: 513), NSNull(), 1, true, [], ["id": "x"]]
        for identifier in invalid {
            XCTAssertThrowsError(try Request(Document.encode(fields(identifier: identifier))))
        }
        var unexpected = fields(); unexpected["unsupported"] = true
        XCTAssertThrowsError(try Request(Document.encode(unexpected)))
    }

    func testPositiveReplyFollowsActualCommitAndReopensWithoutChangingAnchors() throws {
        let directory = temporaryDirectory()
        var store: AtomicStore? = try AtomicStore(directory: directory)
        defer { store = nil; try? FileManager.default.removeItem(at: directory) }
        XCTAssertNil(try store!.load())
        try store!.commit(seed)
        let identifier = "regional-258-\"-\\-ä"
        let committed = try RegionalSettingsTransaction.commit(request: request(identifier: identifier),
                                                               plain: seed, store: store!)
        XCTAssertEqual(committed.response["ok"] as? Bool, true)
        XCTAssertEqual(committed.response["requestId"] as? String, identifier)
        XCTAssertEqual(committed.response["regional"] as? [String: String], settings)
        XCTAssertEqual(try AtomicStore.read(store!.file), Data(committed.storedText.utf8))
        XCTAssertEqual(committed.storedText, committed.plain)
        let before = try Document.plain(seed), after = try Document.plain(committed.plain)
        for key in ["termine", "aufgaben", "kontakte", "notizen", "futureRoot"] {
            XCTAssertEqual(try Document.encode(XCTUnwrap(after[key])),
                           try Document.encode(XCTUnwrap(before[key])))
        }
        let preferences = try XCTUnwrap(after["einstellungen"] as? [String: Any])
        XCTAssertEqual(preferences["futureSetting"] as? Bool, true)
        let actualRegional = try XCTUnwrap(preferences["regional"] as? [String: String])
        XCTAssertEqual(actualRegional["timeZone"], "Asia/Tokyo")
        XCTAssertEqual(actualRegional["extension"], "keep")
        store = nil
        store = try AtomicStore(directory: directory)
        XCTAssertEqual(try store!.load(), committed.plain)
    }

    func testValidationFailureReturnsOnlyTheMatchingNegativeReplyAndRetainsFile() throws {
        let directory = temporaryDirectory()
        var store: AtomicStore? = try AtomicStore(directory: directory)
        defer { store = nil; try? FileManager.default.removeItem(at: directory) }
        XCTAssertNil(try store!.load())
        try store!.commit(seed)
        var input = fields(identifier: "invalid-zone-258")
        var invalid = settings; invalid["timeZone"] = "Invalid/Zone"
        input["regional"] = invalid
        let parsed = try Request(Document.encode(input))
        do {
            _ = try RegionalSettingsTransaction.commit(request: parsed, plain: seed, store: store!)
            XCTFail("Invalid regional settings must not produce a successful commit.")
        } catch {
            let reply = try XCTUnwrap(RegionalSettingsTransaction.failure(requestFields: input,
                                                                          message: error.localizedDescription))
            XCTAssertEqual(reply["cmd"] as? String, "regional_einstellungen")
            XCTAssertEqual(reply["requestId"] as? String, "invalid-zone-258")
            XCTAssertEqual(reply["ok"] as? Bool, false)
            XCTAssertNil(reply["regional"])
            XCTAssertEqual(reply["fehler"] as? String, error.localizedDescription)
        }
        XCTAssertEqual(try AtomicStore.read(store!.file), Data(seed.utf8))
    }

    func testStorageConflictDoesNotProduceSuccessOrReplaceExternallyChangedBytes() throws {
        let directory = temporaryDirectory()
        var store: AtomicStore? = try AtomicStore(directory: directory)
        defer { store = nil; try? FileManager.default.removeItem(at: directory) }
        XCTAssertNil(try store!.load())
        try store!.commit(seed)
        let external = Data((seed + "\n").utf8)
        try AtomicStore.write(external, to: store!.file)
        let parsed = try request(identifier: "storage-conflict-258")
        do {
            _ = try RegionalSettingsTransaction.commit(request: parsed, plain: seed, store: store!)
            XCTFail("An external profile change must block the regional commit.")
        } catch {
            let reply = try XCTUnwrap(RegionalSettingsTransaction.failure(requestFields: parsed.fields,
                                                                          message: error.localizedDescription))
            XCTAssertEqual(reply["requestId"] as? String, "storage-conflict-258")
            XCTAssertEqual(reply["ok"] as? Bool, false)
            XCTAssertNil(reply["regional"])
        }
        XCTAssertEqual(try AtomicStore.read(store!.file), external)
    }

    func testRejectedRequestStillGetsItsValidIdentifierWithoutEchoingInputFields() throws {
        var input = fields(identifier: "bad-type-258")
        input["regional"] = "invalid object"
        XCTAssertThrowsError(try Request(Document.encode(input)))
        let reply = try XCTUnwrap(RegionalSettingsTransaction.failure(requestFields: input, message: "Rejected"))
        XCTAssertEqual(Set(reply.keys), Set(["cmd", "ok", "fehler", "requestId"]))
        XCTAssertEqual(reply["requestId"] as? String, "bad-type-258")
        let invalidIdentifiers: [Any] = ["", String(repeating: "ä", count: 513), 1, NSNull()]
        for identifier in invalidIdentifiers {
            let rejected = try XCTUnwrap(RegionalSettingsTransaction.failure(requestFields: fields(identifier: identifier),
                                                                            message: "Rejected"))
            XCTAssertNil(rejected["requestId"])
        }
        XCTAssertNil(RegionalSettingsTransaction.failure(requestFields: ["cmd": "speichern", "requestId": "foreign"],
                                                         message: "Not a regional request"))
        XCTAssertNil(RegionalSettingsTransaction.failure(requestFields: [:], message: "Missing command"))
    }

    func testUnrelatedValidatedCommandCannotCommitRegionalSettings() throws {
        let directory = temporaryDirectory()
        var store: AtomicStore? = try AtomicStore(directory: directory)
        defer { store = nil; try? FileManager.default.removeItem(at: directory) }
        XCTAssertNil(try store!.load())
        try store!.commit(seed)
        XCTAssertThrowsError(try RegionalSettingsTransaction.commit(request: Request(#"{"cmd":"bereit"}"#),
                                                                    plain: seed, store: store!))
        XCTAssertEqual(try AtomicStore.read(store!.file), Data(seed.utf8))
    }

    #if canImport(CryptoKit) && canImport(CommonCrypto)
    func testEncryptedCommitUsesTheExistingSessionAndReturnsTheCorrelatedReply() throws {
        let directory = temporaryDirectory()
        var store: AtomicStore? = try AtomicStore(directory: directory)
        defer { store = nil; try? FileManager.default.removeItem(at: directory) }
        XCTAssertNil(try store!.load())
        let password = "public synthetic regional test password"
        let encryption = try Encryption.create(password: password)
        let original = try encryption.encrypt(seed)
        try store!.commit(original)
        let committed = try RegionalSettingsTransaction.commit(request: request(identifier: "encrypted-258"),
                                                               plain: seed, store: store!, encryption: encryption)
        XCTAssertEqual(committed.response["requestId"] as? String, "encrypted-258")
        XCTAssertEqual(committed.response["ok"] as? Bool, true)
        XCTAssertEqual(try AtomicStore.read(store!.file), Data(committed.storedText.utf8))
        XCTAssertNotEqual(committed.storedText, committed.plain)
        XCTAssertFalse(committed.storedText.contains("Europe/Berlin"))
        let before = try Document.object(original), after = try Document.object(committed.storedText)
        XCTAssertEqual(before["dekDaten"] as? String, after["dekDaten"] as? String)
        store = nil
        store = try AtomicStore(directory: directory)
        let reopened = try XCTUnwrap(store!.load())
        XCTAssertEqual(try Encryption.unlock(reopened, password: password).0, committed.plain)
    }
    #endif
}
