#if os(macOS)
import Foundation
import XCTest
@testable import BetaCore

final class NativeBookRestoreTests: XCTestCase {
    private let transition = DAVBookTransitionTicket(owner: UUID(), transition: UUID())
    private let base: [String: Any] = ["termine": [], "aufgaben": [], "kontakte": [], "notizen": [], "futureRoot": ["keep": 7]]
    private func temporary() throws -> URL {
        let url = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: false)
        addTeardownBlock { try? FileManager.default.removeItem(at: url) }; return url
    }

    private func checkedArchive(_ book: [String: Any], at source: URL, exact: Bool) throws -> ArchiveImportSelection.Checked {
        let archiveHash = String(repeating: "a", count: 64)
        var archive: [String: Any] = ["magnolie": "magnolie-gesamtarchiv", "fassung": 1, "datenschema": 3,
                                      "daten": book, "sha256": archiveHash, "erstellt": "2026-12-13T10:00:00Z",
                                      "plattform": exact ? "windows" : "linux", "appversion": "2.0.34"]
        if exact { archive["exactBook"] = true }
        try Data(Document.encode(archive).utf8).write(to: source)
        let read: (URL) throws -> Data = { try Data(contentsOf: $0) }
        let selection = try ArchiveImportSelection(url: source, read: read)
        return try selection.check(password: nil, language: "de", timeZone: "Europe/Berlin", homeCountry: "DE", read: read) { input in
            // Fixture for the native parser boundary, not a second archive hash implementation.
            XCTAssertEqual(input.kind, exact ? .exactBook : .ordinary)
            return ArchiveImportProtocol.Receipt(sourceSHA256: input.sourceSHA256, parserManifestSHA256: archiveHash,
                                               archiveSHA256: archiveHash, version: 1, dataSchema: 3, kind: input.kind)
        }
    }

    func testArchiveRequestNeverSuppliesNativeAuthority() throws {
        XCTAssertEqual(try Request(#"{"cmd":"macos_gesamtarchiv_importieren"}"#).command, .macos_gesamtarchiv_importieren)
        for field in ["pfad", "kennwort", "confirmed", "receipt", "data"] {
            let request = try Document.encode(["cmd": "macos_gesamtarchiv_importieren", field: "foreign"])
            XCTAssertThrowsError(try Request(request), field)
        }
    }

    func testArchiveRestoreUsesLocalSettingsAndEncryptionAndRetainsRecovery() throws {
        for exact in [false, true] {
            let directory = try temporary(), profile = directory.appendingPathComponent("profile")
            let store = try AtomicStore(directory: profile); XCTAssertNil(try store.load())
            var local = base
            local["einstellungen"] = ["allgemein": ["tray": false], "sync": ["localSetting": true]]
            let old = try Document.encode(local)
            let encryption = exact ? try Encryption.create(password: "local-book-password") : nil
            let saved = try encryption?.encrypt(old) ?? old
            try store.commit(saved)
            var incoming = base
            incoming["futureRoot"] = ["imported": 42, "nested": [["foto": "data:image/png;base64,eA==", "daten": "data:text/plain;base64,eA=="]]]
            incoming["feiertage"] = [["titel": "Fixture day"]]
            incoming["einstellungen"] = ["allgemein": ["tray": true, "sicherungsordner": "/foreign"], "sync": ["foreignSetting": true]]
            let source = directory.appendingPathComponent("backup.magnolie")
            let checked = try checkedArchive(incoming, at: source, exact: exact)
            let preview = try checked.preview()
            XCTAssertEqual(preview.source, exact ? "windows / 2.0.34" : "linux / 2.0.34")
            XCTAssertEqual(preview.created, "2026-12-13T10:00:00Z")
            XCTAssertEqual(preview.entries, 1)
            XCTAssertEqual(preview.photos, 1)
            XCTAssertEqual(preview.attachments, 1)
            let read: (URL) throws -> Data = { try Data(contentsOf: $0) }
            let prepared = try NativeBookRestore.prepareArchive(store: store, transition: transition, checked: checked, loadedPlain: old,
                currentEncryption: encryption, authenticatedOrigin: nil, read: read)
            XCTAssertThrowsError(try NativeBookRestore.commit(prepared, store: store))
            XCTAssertFalse(prepared.publicationAttempted)
            let receipt: [String: Any] = ["operationID": prepared.operationID, "snapshot": prepared.plain]
            let expected = try NativeBookRestore.validatedExpectation(receipt, for: prepared)
            let committed = try NativeBookRestore.commit(prepared, store: store)
            _ = try NativeBookRestore.verifyApplied(receipt, expectedSnapshot: expected, committed: committed)
            XCTAssertEqual(committed.evidence.epoch, prepared.epoch)
            XCTAssertEqual(committed.evidence.encrypted, exact)
            XCTAssertEqual((committed.evidence.book["futureRoot"] as? [String: Any])?["imported"] as? Int, 42)
            let settings = try XCTUnwrap(committed.evidence.book["einstellungen"] as? [String: Any])
            let general = try XCTUnwrap(settings["allgemein"] as? [String: Any])
            XCTAssertEqual(general["tray"] as? Bool, false)
            XCTAssertNil(general["sicherungsordner"])
            let sync = try XCTUnwrap(settings["sync"] as? [String: Any])
            XCTAssertEqual(sync["localSetting"] as? Bool, true)
            XCTAssertNil(sync["foreignSetting"])
            let recovery = profile.appendingPathComponent("Recovery-macOS-Beta")
            let recoveryFiles = try FileManager.default.contentsOfDirectory(at: recovery, includingPropertiesForKeys: nil)
            XCTAssertEqual(recoveryFiles.count, 1)
            XCTAssertEqual(try Data(contentsOf: XCTUnwrap(recoveryFiles.first)), Data(saved.utf8))
            XCTAssertEqual(FileImportProtocol.digest(try read(source)), checked.originalSHA256)
        }
    }

    func testArchiveRestoreNullLocalPathsKeepRecoveryAndDeletionGuard() throws {
        for exact in [false, true] {
            let localVariants: [[String: Any]] = [
                ["allgemein": ["tray": NSNull(), "sicherungsordner": NSNull()], "sync": NSNull()],
                ["allgemein": NSNull(), "sync": NSNull()],
                ["allgemein": ["tray": false, "sicherungsordner": ""], "sync": NSNull()]]
            for (index, localSettings) in localVariants.enumerated() {
                let directory = try temporary(), profile = directory.appendingPathComponent("profile")
                let store = try AtomicStore(directory: profile)
                XCTAssertNil(try store.load())
                var local = base; local["einstellungen"] = localSettings
                let old = try Document.encode(local)
                let encryption = exact ? try Encryption.create(password: "fixture-local") : nil
                let saved = try encryption?.encrypt(old) ?? old
                try store.commit(saved)
                var incoming = base
                incoming["einstellungen"] = ["allgemein": ["tray": true, "sicherungsordner": "/foreign", "theme": "dark"],
                                                "sync": ["kalenderUids": ["foreign"]], "future": ["keep": 42]]
                incoming["tombstones"] = [["id": "removed"]]
                let source = directory.appendingPathComponent("backup.magnolie")
                let checked = try checkedArchive(incoming, at: source, exact: exact)
                let read: (URL) throws -> Data = { try Data(contentsOf: $0) }
                let prepared = try NativeBookRestore.prepareArchive(store: store, transition: transition,
                    checked: checked, loadedPlain: old, currentEncryption: encryption, authenticatedOrigin: nil, read: read)
                let receipt: [String: Any] = ["operationID": prepared.operationID, "snapshot": prepared.plain]
                let expected = try NativeBookRestore.validatedExpectation(receipt, for: prepared)
                let committed = try NativeBookRestore.commit(prepared, store: store)
                _ = try NativeBookRestore.verifyApplied(receipt, expectedSnapshot: expected, committed: committed)
                let book = committed.evidence.book
                let settings = try XCTUnwrap(book["einstellungen"] as? [String: Any])
                let general = try XCTUnwrap(settings["allgemein"] as? [String: Any])
                if index == 2 {
                    XCTAssertEqual(general["tray"] as? Bool, false)
                    XCTAssertEqual(general["sicherungsordner"] as? String, "")
                } else {
                    XCTAssertNil(general["tray"]); XCTAssertNil(general["sicherungsordner"])
                }
                XCTAssertEqual(general["theme"] as? String, "dark")
                XCTAssertEqual((settings["future"] as? [String: Any])?["keep"] as? Int, 42)
                let sync = try XCTUnwrap(settings["sync"] as? [String: Any])
                XCTAssertEqual(Set(sync.keys), Set(["syncEpoch", "ersteSyncLoeschungsfrei"]))
                XCTAssertEqual(sync["ersteSyncLoeschungsfrei"] as? Bool, true)
                XCTAssertEqual(try DAVBookRestore.persistedEpoch(book), prepared.epoch)
                XCTAssertEqual((book["syncNachRestore"] as? [String: Any])?["loeschungsfrei"] as? Bool, true)
                XCTAssertEqual((book["tombstones"] as? [Any])?.count, 0)
                let meta = try XCTUnwrap(book["syncMetadaten"] as? [String: Any])
                let quarantined = try XCTUnwrap(meta["quarantinedDeletes"] as? [String: Any])
                XCTAssertEqual((quarantined["tombstones"] as? [[String: Any]])?.first?["id"] as? String, "removed")
                XCTAssertEqual(committed.evidence.encrypted, exact)
                let recovery = profile.appendingPathComponent("Recovery-macOS-Beta")
                let recoveryFiles = try FileManager.default.contentsOfDirectory(at: recovery, includingPropertiesForKeys: nil)
                XCTAssertEqual(recoveryFiles.count, 1)
                XCTAssertEqual(try Data(contentsOf: XCTUnwrap(recoveryFiles.first)), Data(saved.utf8))
                XCTAssertEqual(FileImportProtocol.digest(try read(source)), checked.originalSHA256)
            }
        }
    }

    func testArchiveRestoreRejectsStaleBookAndChangedArchiveBeforePublication() throws {
        let directory = try temporary(), profile = directory.appendingPathComponent("profile")
        let store = try AtomicStore(directory: profile); XCTAssertNil(try store.load())
        let old = try Document.encode(base)
        try store.commit(old)
        let source = directory.appendingPathComponent("backup.magnolie")
        let checked = try checkedArchive(base, at: source, exact: false)
        let read: (URL) throws -> Data = { try Data(contentsOf: $0) }
        XCTAssertThrowsError(try NativeBookRestore.prepareArchive(store: store, transition: transition, checked: checked, loadedPlain: old + " ",
            currentEncryption: nil, authenticatedOrigin: nil, read: read))
        let prepared = try NativeBookRestore.prepareArchive(store: store, transition: transition, checked: checked, loadedPlain: old,
            currentEncryption: nil, authenticatedOrigin: nil, read: read)
        _ = try NativeBookRestore.validatedExpectation(["operationID": prepared.operationID, "snapshot": prepared.plain], for: prepared)
        try (read(source) + Data(" ".utf8)).write(to: source)
        XCTAssertThrowsError(try NativeBookRestore.commit(prepared, store: store))
        XCTAssertFalse(prepared.publicationAttempted)
        XCTAssertEqual(try store.restoreSnapshotBytes(), Data(old.utf8))
        XCTAssertFalse(FileManager.default.fileExists(atPath: profile.appendingPathComponent("Recovery-macOS-Beta").path))
    }

    func testAbsentAndSavedRestorePublishNewEpochAndRetainRecoverySource() throws {
        for saved in [false, true] {
            let directory = try temporary(), profile = directory.appendingPathComponent("profile")
            let store = try AtomicStore(directory: profile); XCTAssertNil(try store.load())
            let old = try Document.encode(base)
            if saved { try store.commit(old) }
            var incoming = base
            incoming["syncEpoch"] = OrdinarySaveEpochPolicyTests.epoch
            incoming["syncMetadaten"] = ["syncEpoch": OrdinarySaveEpochPolicyTests.epoch]
            incoming["geloescht"] = ["termine": [["uid": "deleted"]], "aufgaben": [], "kontakte": []]
            let source = directory.appendingPathComponent("recovery.json")
            try AtomicStore.write(Data(Document.encode(incoming).utf8), to: source)
            let selection = try BackupSelection(url: source)
            let prepared = try NativeBookRestore.prepare(store: store, transition: transition, selection: selection, path: source.path, password: "", currentEncryption: nil, authenticatedOrigin: nil)
            XCTAssertNotEqual(prepared.epoch, UUID(uuidString: OrdinarySaveEpochPolicyTests.epoch))
            let expected = prepared.plain
            _ = try NativeBookRestore.validatedExpectation(["operationID": prepared.operationID, "snapshot": expected], for: prepared)
            let committed = try NativeBookRestore.commit(prepared, store: store)
            XCTAssertEqual(committed.evidence.epoch, prepared.epoch)
            XCTAssertEqual(try String(contentsOf: store.file, encoding: .utf8), prepared.plain)
            XCTAssertEqual(try selection.confirmed(path: source.path), try Document.encode(incoming))
            let book = committed.evidence.book
            XCTAssertEqual((book["syncNachRestore"] as? [String: Any])?["additiv"] as? Bool, true)
            XCTAssertNil(book["syncAbgleichBasis"])
            XCTAssertThrowsError(try NativeBookRestore.commit(prepared, store: store))
            let recovery = profile.appendingPathComponent("Recovery-macOS-Beta")
            if saved {
                let files = try FileManager.default.contentsOfDirectory(at: recovery, includingPropertiesForKeys: nil)
                XCTAssertEqual(files.count, 1)
                XCTAssertEqual(try String(contentsOf: XCTUnwrap(files.first), encoding: .utf8), old)
                // A retained recovery file is itself a valid pinned restore source.
                let recoverySelection = try BackupSelection(url: XCTUnwrap(files.first))
                let another = try NativeBookRestore.prepare(store: store, transition: transition, selection: recoverySelection, path: recoverySelection.url.path, password: "", currentEncryption: nil, authenticatedOrigin: nil)
                XCTAssertNotEqual(another.epoch, prepared.epoch)
            } else { XCTAssertFalse(FileManager.default.fileExists(atPath: recovery.path)) }
            let receipt: [String: Any] = ["operationID": prepared.operationID, "snapshot": expected]
            XCTAssertThrowsError(try NativeBookRestore.verifyApplied(["operationID": "stale", "snapshot": expected], expectedSnapshot: expected, committed: committed))
            XCTAssertThrowsError(try NativeBookRestore.verifyApplied(receipt, expectedSnapshot: expected + " ", committed: committed))
            _ = try NativeBookRestore.verifyApplied(receipt, expectedSnapshot: expected, committed: committed)
            XCTAssertThrowsError(try NativeBookRestore.verifyApplied(receipt, expectedSnapshot: expected, committed: committed))
        }
    }
    func testChangedSelectionAndLiveDiskNeverPublish() throws {
        for changeLive in [false, true] {
            let directory = try temporary(), store = try AtomicStore(directory: directory.appendingPathComponent("profile"))
            XCTAssertNil(try store.load()); let old = try Document.encode(base); try store.commit(old)
            let source = directory.appendingPathComponent("backup.json"); try AtomicStore.write(Data(old.utf8), to: source)
            let selection = try BackupSelection(url: source)
            let prepared = try NativeBookRestore.prepare(store: store, transition: transition, selection: selection, path: source.path, password: "", currentEncryption: nil, authenticatedOrigin: nil)
            _ = try NativeBookRestore.validatedExpectation(["operationID": prepared.operationID, "snapshot": prepared.plain], for: prepared)
            let changed = old + " "
            try AtomicStore.write(Data(changed.utf8), to: changeLive ? store.file : source)
            XCTAssertThrowsError(try NativeBookRestore.commit(prepared, store: store))
            XCTAssertFalse(prepared.publicationAttempted)
            XCTAssertEqual(try String(contentsOf: store.file, encoding: .utf8), changeLive ? changed : old)
        }
    }
    func testAuthenticatedV1OriginAndCurrentPasswordPolicy() throws {
        let fixture = try Document.object(String(contentsOf: XCTUnwrap(Bundle.module.url(forResource: "desktop-envelopes", withExtension: "json", subdirectory: "Fixtures")), encoding: .utf8))
        let password = try XCTUnwrap(fixture["password"] as? String)
        for version in ["v1", "v2"] {
            let directory = try temporary(), store = try AtomicStore(directory: directory.appendingPathComponent("profile"))
            XCTAssertNil(try store.load()); let original = try XCTUnwrap(fixture[version] as? String); try store.commit(original)
            let origin = try NativeBookRestore.unlockActual(store: store, password: password)
            if version == "v1" { XCTAssertThrowsError(try origin.encryption.openSnapshot(original)) }
            let source = directory.appendingPathComponent("plain.json")
            try AtomicStore.write(Data(Document.encode(base).utf8), to: source)
            let selection = try BackupSelection(url: source)
            let prepared = try NativeBookRestore.prepare(store: store, transition: transition, selection: selection, path: source.path, password: "", currentEncryption: origin.encryption, authenticatedOrigin: origin)
            let expected = prepared.plain
            _ = try NativeBookRestore.validatedExpectation(["operationID": prepared.operationID, "snapshot": expected], for: prepared)
            let committed = try NativeBookRestore.commit(prepared, store: store)
            XCTAssertTrue(committed.evidence.encrypted)
            let envelope = try XCTUnwrap(committed.envelope)
            XCTAssertEqual(try Encryption.unlock(envelope, password: password).0, prepared.plain)
            XCTAssertThrowsError(try Encryption.unlock(envelope, password: "wrong-password"))
        }
    }
    func testWriteFailuresRemainUnacknowledgedAndPoisonSession() throws {
        for phase in ["before-rename", "renamed"] {
            let directory = try temporary(), store = try AtomicStore(directory: directory.appendingPathComponent("profile"))
            XCTAssertNil(try store.load()); let old = try Document.encode(base); try store.commit(old)
            let source = directory.appendingPathComponent("backup.json"); try AtomicStore.write(Data(old.utf8), to: source)
            let prepared = try NativeBookRestore.prepare(store: store, transition: transition, selection: BackupSelection(url: source), path: source.path, password: "", currentEncryption: nil, authenticatedOrigin: nil)
            _ = try NativeBookRestore.validatedExpectation(["operationID": prepared.operationID, "snapshot": prepared.plain], for: prepared)
            XCTAssertThrowsError(try NativeBookRestore.commit(prepared, store: store, writeCheckpoint: { if $0 == phase { throw BetaError("Injected owned write failure") } }))
            XCTAssertTrue(prepared.publicationAttempted)
            XCTAssertEqual(try String(contentsOf: store.file, encoding: .utf8), phase == "renamed" ? prepared.plain : old)
            XCTAssertThrowsError(try store.commit(old))
            XCTAssertThrowsError(try store.restoreSnapshotBytes())
            XCTAssertTrue(FileManager.default.fileExists(atPath: source.path))
        }
    }
    func testClosedHandoffCannotAdmitAnotherOrConsumedTransition() async throws {
        let directory = try temporary(), store = try AtomicStore(directory: directory.appendingPathComponent("profile"))
        XCTAssertNil(try store.load())
        let configuration = try DAVAccountFileStore(directory: store.file.deletingLastPathComponent())
        let first = DAVAccountService(configuration: configuration), second = DAVAccountService(configuration: configuration)
        let one = try first.suspendBookAdmission(), two = try second.suspendBookAdmission()
        try await first.awaitBookSuspension(one); try await second.awaitBookSuspension(two)
        let source = directory.appendingPathComponent("backup.json"); try AtomicStore.write(Data(Document.encode(base).utf8), to: source)
        let prepared = try NativeBookRestore.prepare(store: store, transition: one, selection: BackupSelection(url: source), path: source.path, password: "", currentEncryption: nil, authenticatedOrigin: nil)
        let receipt: [String: Any] = ["operationID": prepared.operationID, "snapshot": prepared.plain]
        let expected = try NativeBookRestore.validatedExpectation(receipt, for: prepared)
        let saved = try NativeBookRestore.commit(prepared, store: store)
        // Synthetic handoff fixture only; actual WK callback is exercised separately.
        let handoff = try NativeBookRestore.verifyApplied(receipt, expectedSnapshot: expected, committed: saved)
        do { try await second.completeRestoredBookTransition(two, handoff: handoff); XCTFail("Foreign transition admitted") } catch {}
        XCTAssertThrowsError(try second.captureBookSession())
        try await first.completeRestoredBookTransition(one, handoff: handoff)
        _ = try first.captureBookSession()
        do { try await first.completeRestoredBookTransition(one, handoff: handoff); XCTFail("Consumed transition admitted") } catch {}
        let next = try first.suspendBookAdmission()
        do { try await first.completeRestoredBookTransition(next, handoff: handoff); XCTFail("Old handoff admitted a later transition") } catch {}
        XCTAssertThrowsError(try first.captureBookSession())
    }

    func testLegacyOneSidedAndConflictingEpochsRemainRestorable() throws {
        for slots in [
            ["syncEpoch": OrdinarySaveEpochPolicyTests.epoch],
            ["syncMetadaten": ["syncEpoch": OrdinarySaveEpochPolicyTests.epoch]],
            ["syncEpoch": OrdinarySaveEpochPolicyTests.epoch, "syncMetadaten": ["syncEpoch": OrdinarySaveEpochPolicyTests.other]]
        ] as [[String: Any]] {
            let directory = try temporary(), store = try AtomicStore(directory: directory.appendingPathComponent("profile"))
            XCTAssertNil(try store.load())
            var legacy = base; for (key, value) in slots { legacy[key] = value }
            let old = try Document.encode(legacy); try store.commit(old)
            let source = directory.appendingPathComponent("legacy.json"); try AtomicStore.write(Data(old.utf8), to: source)
            let prepared = try NativeBookRestore.prepare(store: store, transition: transition, selection: BackupSelection(url: source), path: source.path, password: "", currentEncryption: nil, authenticatedOrigin: nil)
            _ = try NativeBookRestore.validatedExpectation(["operationID": prepared.operationID, "snapshot": prepared.plain], for: prepared)
            let saved = try NativeBookRestore.commit(prepared, store: store)
            XCTAssertEqual(try DAVBookRestore.persistedEpoch(saved.evidence.book), prepared.epoch)
            XCTAssertNotEqual(prepared.epoch, UUID(uuidString: OrdinarySaveEpochPolicyTests.epoch))
            XCTAssertNotEqual(prepared.epoch, UUID(uuidString: OrdinarySaveEpochPolicyTests.other))
        }
    }

    func testEncryptedImportIntoAbsentProfileRetainsPasswordAndRejectsBadPasswordWithoutWrite() throws {
        let fixture = try Document.object(String(contentsOf: XCTUnwrap(Bundle.module.url(forResource: "desktop-envelopes", withExtension: "json", subdirectory: "Fixtures")), encoding: .utf8))
        let directory = try temporary(), store = try AtomicStore(directory: directory.appendingPathComponent("profile"))
        XCTAssertNil(try store.load())
        let source = directory.appendingPathComponent("encrypted-backup.json")
        try AtomicStore.write(Data(try XCTUnwrap(fixture["v1"] as? String).utf8), to: source)
        let selection = try BackupSelection(url: source), password = try XCTUnwrap(fixture["password"] as? String)
        XCTAssertThrowsError(try NativeBookRestore.prepare(store: store, transition: transition, selection: selection, path: source.path, password: "wrong-password", currentEncryption: nil, authenticatedOrigin: nil))
        XCTAssertNil(try store.restoreSnapshotBytes())
        let prepared = try NativeBookRestore.prepare(store: store, transition: transition, selection: selection, path: source.path, password: password, currentEncryption: nil, authenticatedOrigin: nil)
        _ = try NativeBookRestore.validatedExpectation(["operationID": prepared.operationID, "snapshot": prepared.plain], for: prepared)
        let saved = try NativeBookRestore.commit(prepared, store: store)
        XCTAssertTrue(saved.evidence.encrypted)
        XCTAssertEqual(try Encryption.unlock(XCTUnwrap(saved.envelope), password: password).0, prepared.plain)
        XCTAssertTrue(FileManager.default.fileExists(atPath: source.path))
    }

    func testPostAuthenticationCipherChangeCannotReuseV1Origin() throws {
        let fixture = try Document.object(String(contentsOf: XCTUnwrap(Bundle.module.url(forResource: "desktop-envelopes", withExtension: "json", subdirectory: "Fixtures")), encoding: .utf8))
        let directory = try temporary(), store = try AtomicStore(directory: directory.appendingPathComponent("profile"))
        XCTAssertNil(try store.load())
        let original = try XCTUnwrap(fixture["v1"] as? String); try store.commit(original)
        let origin = try NativeBookRestore.unlockActual(store: store, password: XCTUnwrap(fixture["password"] as? String))
        let source = directory.appendingPathComponent("backup.json"); try AtomicStore.write(Data(Document.encode(base).utf8), to: source)
        let changedCipher = original + " "
        try AtomicStore.write(Data(changedCipher.utf8), to: store.file)
        XCTAssertThrowsError(try NativeBookRestore.prepare(store: store, transition: transition, selection: BackupSelection(url: source), path: source.path, password: "", currentEncryption: origin.encryption, authenticatedOrigin: origin))
        XCTAssertEqual(try String(contentsOf: store.file, encoding: .utf8), changedCipher)
    }
    func testCurrentUIInvalidationWinsBeforeOrAfterQueuedHandoff() async throws {
        for invalidateBefore in [true, false] {
            let directory = try temporary(), store = try AtomicStore(directory: directory.appendingPathComponent("profile"))
            XCTAssertNil(try store.load())
            let service = DAVAccountService(configuration: try DAVAccountFileStore(directory: store.file.deletingLastPathComponent()))
            let transition = try service.suspendBookAdmission(); try await service.awaitBookSuspension(transition)
            let source = directory.appendingPathComponent("backup.json"); try AtomicStore.write(Data(Document.encode(base).utf8), to: source)
            let prepared = try NativeBookRestore.prepare(store: store, transition: transition, selection: BackupSelection(url: source), path: source.path, password: "", currentEncryption: nil, authenticatedOrigin: nil)
            let receipt: [String: Any] = ["operationID": prepared.operationID, "snapshot": prepared.plain]
            let expected = try NativeBookRestore.validatedExpectation(receipt, for: prepared)
            let committed = try NativeBookRestore.commit(prepared, store: store)
            let handoff = try NativeBookRestore.verifyApplied(receipt, expectedSnapshot: expected, committed: committed) // Explicit synthetic UI fixture.
            if invalidateBefore {
                service.invalidateBookAdmission()
                do { try await service.completeRestoredBookTransition(transition, handoff: handoff); XCTFail("Invalidated UI reopened queued admission") } catch {}
            } else {
                try await service.completeRestoredBookTransition(transition, handoff: handoff)
                _ = try service.captureBookSession()
                service.invalidateBookAdmission()
            }
            XCTAssertThrowsError(try service.captureBookSession())
            XCTAssertThrowsError(try service.suspendBookAdmission())
            XCTAssertEqual(try String(contentsOf: store.file, encoding: .utf8), prepared.plain)
        }
    }

}
#endif
