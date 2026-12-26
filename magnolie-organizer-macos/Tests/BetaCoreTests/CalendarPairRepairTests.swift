import Foundation
import XCTest
@testable import BetaCore

final class CalendarPairRepairTests: XCTestCase {
    private let retained = "fixture-retained-appointment"
    private let removed = "fixture-removed-appointment"
    private let rid = "RECURRENCE-ID;TZID=Europe/Berlin:20261025T023000"
    private let wire = "fixture:wire-series"
    private let due: Int64 = 1_792_888_217_000

    private func directory() throws -> URL {
        let value = FileManager.default.temporaryDirectory.resolvingSymlinksInPath().appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: value, withIntermediateDirectories: false,
                                                 attributes: [.posixPermissions: 0o700])
        addTeardownBlock { try? FileManager.default.removeItem(at: value) }
        return value
    }

    private func book() throws -> [String: Any] {
        let row: [String: Any] = ["id": retained, "uid": "stored-instance", "icsQuelleId": "fixture-source",
            "icsSerienUid": wire, "titel": "Fixture appointment", "datum": "2026-10-25", "zeit": "02:30",
            "icsRoundtrip": [rid, "UID:" + wire, "DTSTART;TZID=Europe/Berlin:20261025T023000"],
            "aufgaben": ["fixture-task-kept"], "unknown": ["handed-over": "beibehalten"]]
        var duplicate = row, independent = row
        duplicate["id"] = removed
        duplicate["aufgaben"] = ["fixture-task-moved"]
        independent["id"] = "fixture-second-exception"
        independent["uid"] = "another-stored-instance"
        independent["icsRoundtrip"] = ["RECURRENCE-ID;TZID=Europe/Berlin:20261024T023000", "UID:" + wire,
                                       "DTSTART;TZID=Europe/Berlin:20261025T023000"]
        independent.removeValue(forKey: "aufgaben")
        return ["termine": [row, duplicate, independent],
                "aufgaben": [["id": "fixture-task-kept", "vonTermin": retained],
                             ["id": "fixture-task-moved", "vonTermin": removed, "extra": "keep"]],
                "kontakte": [], "notizen": [], "einstellungen": ["erinnerung": ["an": true]], "syncEpoch": "fixture-book"]
    }

    private func proof(_ text: String, id: String, at: Int64? = nil, mode: String = "standard") throws
        -> CalendarReminderReservation {
        try CalendarReminderReceiptRequest(["revision": CalendarReminderReceiptRequest.revision(of: text), "id": id,
            "at": at ?? due, "mode": mode]).reservation(in: text)
    }

    func testEncryptedConfirmationRetainsIndependentOccurrenceLinksUnknownFieldsAndExactAlarmReceipt() throws {
        let folder = try directory()
        let text = try Document.encode(book())
        let encryption = try Encryption.create(password: "fixture-password")
        let sealed = try encryption.encrypt(text)
        do {
            let store = try AtomicStore(directory: folder)
            XCTAssertNil(try store.load())
            try store.commit(sealed)
            let origin = try NativeBookRestore.unlockActual(store: store, password: "fixture-password")
            let candidate = try XCTUnwrap(CalendarPairRepair.prepare(store: store, loadedPlain: origin.plain,
                                      encryption: origin.encryption, authenticatedOrigin: origin))
            XCTAssertEqual(try AtomicStore.read(store.file), Data(sealed.utf8))
            let receiptStore = CalendarReminderReceiptStore(directory: folder)
            XCTAssertNotNil(try receiptStore.reserve(proof(text, id: removed), now: due))
            let committed = try candidate.commit()
            XCTAssertNotNil(committed.envelope)
            XCTAssertThrowsError(try candidate.commit())
            let backups = try FileManager.default.contentsOfDirectory(
                at: folder.appendingPathComponent("Recovery-macOS-Beta"), includingPropertiesForKeys: nil)
            XCTAssertEqual(backups.count, 1)
            XCTAssertEqual(try AtomicStore.read(XCTUnwrap(backups.first)), Data(sealed.utf8))
        }
        let restarted = try AtomicStore(directory: folder)
        XCTAssertNotNil(try restarted.load())
        try CalendarPairRepair.recover(store: restarted)
        let reopened = try NativeBookRestore.unlockActual(store: restarted, password: "fixture-password")
        let next = try Document.plain(reopened.plain)
        let rows = try XCTUnwrap(next["termine"] as? [[String: Any]])
        let tasks = try XCTUnwrap(next["aufgaben"] as? [[String: String]])
        XCTAssertEqual(rows.compactMap { $0["id"] as? String }, [retained, "fixture-second-exception"])
        XCTAssertEqual(rows[0]["aufgaben"] as? [String], ["fixture-task-kept", "fixture-task-moved"])
        XCTAssertEqual(rows[0]["unknown"] as? [String: String], ["handed-over": "beibehalten"])
        XCTAssertEqual(tasks[1], ["id": "fixture-task-moved", "vonTermin": retained, "extra": "keep"])
        let receiptStore = CalendarReminderReceiptStore(directory: folder)
        XCTAssertNil(try receiptStore.reserve(proof(reopened.plain, id: retained), now: due))
        XCTAssertNotNil(try receiptStore.reserve(proof(reopened.plain, id: retained, mode: "alarm-end-60"), now: due))
        XCTAssertNotNil(try receiptStore.reserve(proof(reopened.plain, id: retained, at: due + 3_600_000), now: due + 3_600_000))
        XCTAssertNotNil(try receiptStore.reserve(proof(reopened.plain, id: "fixture-second-exception"), now: due))
    }

    func testHoldsThirdCopyFieldConflictUnknownBacklinkAndStaleConsent() throws {
        let store = try AtomicStore(directory: directory())
        _ = try store.load()
        let original = try book()
        let originalRows = try XCTUnwrap(original["termine"] as? [[String: Any]])
        var conflict = original, conflictingRows = originalRows
        conflictingRows[1]["unknown"] = ["handed-over": "different"]
        conflict["termine"] = conflictingRows
        var third = original, thirdRow = originalRows[1]
        thirdRow["id"] = "fixture-third-copy"; third["termine"] = originalRows + [thirdRow]
        var backlink = original
        backlink["notizen"] = [["unknownReference": "support:" + removed]]
        for held in [conflict, third, backlink] {
            let text = try Document.encode(held)
            try store.commit(text)
            XCTAssertNil(try CalendarPairRepair.prepare(store: store, loadedPlain: text, encryption: nil, authenticatedOrigin: nil))
            XCTAssertEqual(try AtomicStore.read(store.file), Data(text.utf8))
        }
        let offered = try Document.encode(original)
        try store.commit(offered)
        let candidate = try XCTUnwrap(CalendarPairRepair.prepare(store: store, loadedPlain: offered, encryption: nil, authenticatedOrigin: nil))
        let changed = try Document.encode(backlink)
        try store.commit(changed)
        XCTAssertThrowsError(try candidate.commit())
        XCTAssertEqual(try AtomicStore.read(store.file), Data(changed.utf8))
    }

    func testHistoricalPairKeepsLegacyLocalIdentityOnlyWithBothProvenUIDs() throws {
        let store = try AtomicStore(directory: directory())
        _ = try store.load()
        var fixture = try book()
        var rows = try XCTUnwrap(fixture["termine"] as? [[String: Any]])
        let ids = try ICalendarImport.storedDetachedUIDs(wire: wire, rawRID: rid)
        XCTAssertNotEqual(ids.legacy, ids.canonical)
        rows[0]["uid"] = ids.canonical
        rows[1]["uid"] = "unproven-alias"
        fixture["termine"] = rows
        let unproven = try Document.encode(fixture)
        try store.commit(unproven)
        XCTAssertNil(try CalendarPairRepair.prepare(store: store, loadedPlain: unproven, encryption: nil, authenticatedOrigin: nil))
        rows[1]["uid"] = ids.legacy
        fixture["termine"] = rows
        let exact = try Document.encode(fixture)
        try store.commit(exact)
        let candidate = try XCTUnwrap(CalendarPairRepair.prepare(store: store, loadedPlain: exact, encryption: nil, authenticatedOrigin: nil))
        let committed = try candidate.commit()
        let result = try Document.plain(committed.plain)
        let repaired = try XCTUnwrap(result["termine"] as? [[String: Any]])
        XCTAssertEqual(repaired.first?["id"] as? String, removed)
        XCTAssertEqual(repaired.first?["uid"] as? String, ids.legacy)
        XCTAssertEqual(repaired.first?["aufgaben"] as? [String], ["fixture-task-moved", "fixture-task-kept"])
    }

    func testTransitionUsesOnlyExactPreimageOrPublishedBook() throws {
        for stage in ["before-rename", "directory-fsync", "foreign-primary", "damaged-aliases", "changed-aliases", "changed-receipts"] {
            let folder = try directory(), text = try Document.encode(book())
            let intent = folder.appendingPathComponent(".detached-calendar-repair.json")
            let aliasFile = folder.appendingPathComponent("detached-calendar-repair-aliases.json")
            do {
                let store = try AtomicStore(directory: folder)
                _ = try store.load()
                try store.commit(text)
                let candidate = try XCTUnwrap(CalendarPairRepair.prepare(store: store, loadedPlain: text, encryption: nil, authenticatedOrigin: nil))
                let interruption = ["before-rename", "foreign-primary"].contains(stage) ? "before-rename" : "directory-fsync"
                XCTAssertThrowsError(try candidate.commit { phase in
                    if phase == interruption { throw BetaError("fixture interrupted") }
                })
            }
            let pending = try XCTUnwrap(AtomicStore.read(intent))
            if stage == "foreign-primary" { try AtomicStore.write(Data((text + "\n").utf8), to: folder.appendingPathComponent("organizer.json")) }
            if stage == "damaged-aliases" { try AtomicStore.write(Data("{}".utf8), to: aliasFile) }
            if stage == "changed-aliases" {
                try AtomicStore.write(Data("{\"version\":1,\"families\":{}}".utf8), to: aliasFile)
            }
            if stage == "changed-receipts" {
                let receipts = folder.appendingPathComponent("detached-calendar-reminders.json")
                try AtomicStore.write(Data("{\"version\":1,\"reported\":{}}".utf8), to: receipts)
            }
            let restarted = try AtomicStore(directory: folder)
            XCTAssertNotNil(try restarted.load())
            if ["foreign-primary", "damaged-aliases", "changed-aliases", "changed-receipts"].contains(stage) {
                XCTAssertThrowsError(try CalendarPairRepair.recover(store: restarted))
                XCTAssertEqual(try AtomicStore.read(intent), pending)
            } else {
                try CalendarPairRepair.recover(store: restarted)
                let acceptedAliases = try AtomicStore.read(aliasFile)
                // Simulate stopping after the alias publication but before the
                // directory made retirement of the exact intent durable.
                try AtomicStore.write(pending, to: intent)
                try CalendarPairRepair.recover(store: restarted)
                XCTAssertNil(try AtomicStore.read(intent))
                XCTAssertEqual(try AtomicStore.read(aliasFile), acceptedAliases)
                XCTAssertEqual(acceptedAliases != nil, stage == "directory-fsync")
            }
        }
    }
}
