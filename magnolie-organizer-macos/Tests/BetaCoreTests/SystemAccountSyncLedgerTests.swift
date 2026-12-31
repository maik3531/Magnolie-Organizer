import Foundation
import XCTest
@testable import BetaCore

private final class SystemSyncMemoryKeys: DAVSyncJournalKeyStore {
    var values: [String: DAVSyncJournalKey] = [:]
    var loadRequests: [Bool] = []
    func load(namespace: String, allowCreate: Bool) throws -> DAVSyncJournalKey {
        loadRequests.append(allowCreate)
        if let key = values[namespace] { return key }
        guard allowCreate else { throw DAVSyncJournalError.missingKey }
        let key = try DAVSyncJournalKey(id: Data(repeating: 13, count: 32), bytes: Data(repeating: 29, count: 32))
        values[namespace] = key
        return try DAVSyncJournalKey(id: key.id, bytes: key.bytes, newlyCreated: true)
    }
}

final class SystemAccountSyncLedgerTests: XCTestCase {
    typealias Ledger = SystemAccountSyncLedger
    private func directory() throws -> URL {
        let path = FileManager.default.temporaryDirectory.resolvingSymlinksInPath().appendingPathComponent("system-sync-" + UUID().uuidString)
        try FileManager.default.createDirectory(at: path, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        addTeardownBlock { try? FileManager.default.removeItem(at: path) }; return path
    }
    private func binding(_ epoch: UUID, source: String = "synthetic-source", scope: String = "window-v1") throws -> Ledger.Binding {
        try Ledger.Binding(epoch: epoch, sourceUID: SystemSourcePolicy.uid(.events, source),
                           sourceFingerprint: String(repeating: "a", count: 64), scope: scope)
    }
    private func book(_ epoch: UUID, title: String = "Original synthetic title") -> [String: Any] {
        ["termine": [["id": "synthetic-local-id", "titel": title, "future": ["keep": true]]],
         "aufgaben": [], "kontakte": [], "notizen": [], "futureRoot": ["keep": true],
         "syncEpoch": epoch.uuidString, "syncMetadaten": ["syncEpoch": epoch.uuidString]]
    }
    private func staged(_ ledger: Ledger, binding: Ledger.Binding, before: [String: Any], candidate: [String: Any]) throws -> Ledger.Run {
        try ledger.authorize(binding)
        let operation = try Ledger.Operation(id: "synthetic-op", payload: Ledger.encoded(["desired": "Private synthetic contact value"]))
        let run = try ledger.begin(binding: binding, input: Ledger.encoded(before), plan: Ledger.encoded(["syntheticPlan": true]), operations: [operation])
        try ledger.reserve(runID: run.id, readbacks: [operation.id: 4096], candidate: 65536, baseline: 4096)
        try ledger.willApply(runID: run.id, operationID: operation.id)
        try ledger.acknowledge(runID: run.id, operationID: operation.id, readback: Ledger.encoded(["actualReadback": true]))
        try ledger.stage(runID: run.id, candidate: Ledger.encoded(candidate), baseline: Ledger.encoded(["syntheticBaseline": "after-readback"]))
        return run
    }

    func testImportedMetadataCannotAuthorizeAProviderWrite() throws {
        let root = try directory(), ledger = try Ledger(profileDirectory: root, keys: SystemSyncMemoryKeys())
        let epoch = UUID(), bound = try binding(epoch)
        var imported = book(epoch)
        imported["nativeContactImport"] = ["version": 1, "sourceUID": bound.sourceUID, "syncAllowed": true]
        XCTAssertNil(try ledger.grant(for: bound))
        XCTAssertThrowsError(try ledger.begin(binding: bound, input: Ledger.encoded(imported), plan: Ledger.encoded([:]), operations: []))
        XCTAssertNil(try ledger.pending(bound))
    }

    func testAutomaticOpenLeavesUnusedProfileAndKeyStoreUntouched() throws {
        let root = try directory(), keys = SystemSyncMemoryKeys()
        let profile = try AtomicStore(directory: root)
        _ = try profile.load()
        let before = try FileManager.default.contentsOfDirectory(atPath: root.path)
        for _ in 0..<3 {
            XCTAssertNil(try Ledger.openForAutomaticSync(profile: profile, keys: keys))
        }
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: root.path), before)
        XCTAssertTrue(keys.loadRequests.isEmpty)
        XCTAssertTrue(keys.values.isEmpty)
    }

    func testAutomaticOpenReadsManualAndAutomaticGrantsWithoutCreatingAnything() throws {
        let root = try directory(), keys = SystemSyncMemoryKeys(), epoch = UUID()
        let manual = try binding(epoch), approved = try binding(epoch, source: "approved")
        let profile = try AtomicStore(directory: root)
        _ = try profile.load()
        try profile.commit(Document.encode(book(epoch)))
        let file = root.appendingPathComponent("SystemAccounts-Sync/organizer.json")
        let scheduledID: String
        do {
            let first = try Ledger(profileDirectory: root, keys: keys)
            try first.authorize(manual)
            scheduledID = try first.authorize(approved, automatic: true).id
        }
        let original = try Data(contentsOf: file)
        keys.loadRequests.removeAll()
        do {
            let ledger = try XCTUnwrap(Ledger.openForAutomaticSync(profile: profile, keys: keys))
            XCTAssertEqual(try ledger.enabledGrants(epoch: epoch).count, 2)
            XCTAssertEqual(try ledger.automaticGrants(epoch: epoch).map(\.id), [scheduledID])
            XCTAssertTrue(try ledger.automaticGrants(epoch: UUID()).isEmpty)
        }
        XCTAssertFalse(keys.loadRequests.isEmpty)
        XCTAssertFalse(keys.loadRequests.contains(true))
        XCTAssertEqual(try Data(contentsOf: file), original)
        keys.values.removeAll()
        XCTAssertThrowsError(try Ledger.openForAutomaticSync(profile: profile, keys: keys))
        XCTAssertFalse(keys.loadRequests.contains(true))
        XCTAssertTrue(keys.values.isEmpty)
        XCTAssertEqual(try Data(contentsOf: file), original)
    }

    func testAutomaticOpenNeverRepairsOrIgnoresMissingJournal() throws {
        let root = try directory(), keys = SystemSyncMemoryKeys()
        let profile = try AtomicStore(directory: root)
        _ = try profile.load()
        let file = root.appendingPathComponent("SystemAccounts-Sync/organizer.json")
        do {
            let first = try Ledger(profileDirectory: root, keys: keys)
            try first.authorize(binding(UUID()), automatic: true)
        }
        try FileManager.default.removeItem(at: file)
        keys.loadRequests.removeAll()
        for _ in 0..<2 {
            XCTAssertThrowsError(try Ledger.openForAutomaticSync(profile: profile, keys: keys))
            XCTAssertFalse(FileManager.default.fileExists(atPath: file.path))
            keys.values.removeAll()
        }
        XCTAssertTrue(keys.loadRequests.isEmpty)
    }

    func testAutomaticOpenRejectsInvalidRootOrRedirectedFolder() throws {
        let root = try directory(), target = try directory(), keys = SystemSyncMemoryKeys()
        let profile = try AtomicStore(directory: root)
        XCTAssertThrowsError(try Ledger.openForAutomaticSync(profile: profile, keys: keys))
        _ = try profile.load()
        let folder = root.appendingPathComponent("SystemAccounts-Sync")
        try FileManager.default.createSymbolicLink(at: folder, withDestinationURL: target)
        XCTAssertThrowsError(try Ledger.openForAutomaticSync(profile: profile, keys: keys))
        XCTAssertEqual(try FileManager.default.contentsOfDirectory(atPath: target.path), [])
        try FileManager.default.removeItem(at: folder)
        try FileManager.default.removeItem(at: root.appendingPathComponent("profile.lock"))
        XCTAssertThrowsError(try Ledger.openForAutomaticSync(profile: profile, keys: keys))
        XCTAssertTrue(keys.loadRequests.isEmpty)
    }

    func testManualConsentCannotBecomeAutomaticThroughReuseOrRestart() throws {
        let root = try directory(), keys = SystemSyncMemoryKeys(), epoch = UUID()
        let manual = try binding(epoch), automatic = try binding(epoch, source: "second-source")
        var ledger: Ledger? = try Ledger(profileDirectory: root, keys: keys)
        let original = try ledger!.authorize(manual)
        XCTAssertFalse(original.allowsAutomatic)
        XCTAssertFalse(try ledger!.authorize(manual, automatic: true).allowsAutomatic)
        let second = try ledger!.authorize(automatic, automatic: true)
        XCTAssertTrue(second.allowsAutomatic)
        ledger = nil
        let reopened = try Ledger(profileDirectory: root, keys: keys)
        XCTAssertEqual(try reopened.enabledGrants(epoch: epoch).map(\.id), [original.id, second.id])
        XCTAssertEqual(try reopened.automaticGrants(epoch: epoch).map(\.id), [second.id])
        XCTAssertNil(try reopened.grant(for: manual, requiringAutomatic: true))
        XCTAssertEqual(try reopened.grant(for: automatic, requiringAutomatic: true)?.id, second.id)
        XCTAssertTrue(try reopened.automaticGrants(epoch: UUID()).isEmpty)
        try reopened.revoke(automatic)
        XCTAssertNil(try reopened.grant(for: automatic, requiringAutomatic: true))
        XCTAssertFalse(try reopened.authorize(automatic).allowsAutomatic)
        XCTAssertTrue(try reopened.automaticGrants(epoch: epoch).isEmpty)
    }

    func testManualBaselineSurvivesFreshAutomaticConsentAndSourceRevocation() throws {
        let root = try directory(), keys = SystemSyncMemoryKeys(), epoch = UUID(), bound = try binding(epoch)
        let store = try AtomicStore(directory: root)
        _ = try store.load()
        let before = book(epoch), after = book(epoch, title: "Verified change")
        try store.commit(Document.encode(before))
        let ledger = try Ledger(profileDirectory: root, keys: keys)
        let run = try staged(ledger, binding: bound, before: before, candidate: after)
        try store.commit(Document.encode(after))
        try ledger.complete(runID: run.id, evidence: DAVBookDiskSnapshot.read(store: store))
        let manual = try XCTUnwrap(ledger.grant(for: bound))
        XCTAssertNotNil(manual.baseline)
        XCTAssertFalse(manual.allowsAutomatic)
        try ledger.revokeSource(epoch: epoch, sourceUID: bound.sourceUID)
        let approved = try ledger.authorize(bound, automatic: true)
        XCTAssertEqual(approved.id, manual.id)
        XCTAssertEqual(approved.baseline, manual.baseline)
        XCTAssertTrue(approved.allowsAutomatic)
        let candidate = SystemAccountSyncAdmission.Candidate(text: "{}") {
            (try? ledger.grant(for: bound, requiringAutomatic: true)) != nil
        }
        XCTAssertTrue(try candidate.accepts("{}"))
        try ledger.revokeSource(epoch: epoch, sourceUID: bound.sourceUID)
        let renewed = try ledger.authorize(bound)
        XCTAssertEqual(renewed.baseline, manual.baseline)
        XCTAssertEqual(renewed.id, approved.id)
        XCTAssertFalse(try candidate.accepts("{}"))
        XCTAssertTrue(try ledger.automaticGrants(epoch: epoch).isEmpty)
    }

    func testSchedulerOnlyEnumeratesEnabledGrantsForTheActualBookAfterRestart() throws {
        let root = try directory(), keys = SystemSyncMemoryKeys(), epoch = UUID()
        let first = try binding(epoch, source: "first-source"), revoked = try binding(epoch, source: "revoked-source")
        let otherBook = try binding(UUID(), source: "other-book-source")
        var ledger: Ledger? = try Ledger(profileDirectory: root, keys: keys)
        XCTAssertTrue(try ledger!.automaticGrants(epoch: epoch).isEmpty)
        let granted = try ledger!.authorize(first, automatic: true)
        try ledger!.authorize(revoked, automatic: true); try ledger!.authorize(otherBook, automatic: true)
        try ledger!.revokeSource(epoch: epoch, sourceUID: revoked.sourceUID)
        ledger = nil
        ledger = try Ledger(profileDirectory: root, keys: keys)
        XCTAssertEqual(try ledger!.automaticGrants(epoch: epoch).map(\.id), [granted.id])
        XCTAssertEqual(try ledger!.automaticGrants(epoch: epoch).first?.binding, first)
        XCTAssertTrue(try ledger!.automaticGrants(epoch: UUID()).isEmpty)
        try ledger!.revokeSource(epoch: epoch, sourceUID: first.sourceUID)
        XCTAssertTrue(try ledger!.automaticGrants(epoch: epoch).isEmpty)
    }

    func testSchedulerEnumerationRechecksNativeKeyAuthority() throws {
        let root = try directory(), keys = SystemSyncMemoryKeys(), epoch = UUID()
        let ledger = try Ledger(profileDirectory: root, keys: keys)
        try ledger.authorize(binding(epoch), automatic: true)
        keys.values.removeAll()
        XCTAssertThrowsError(try ledger.automaticGrants(epoch: epoch))
    }

    func testNativeGrantIsSourceScopeEpochBoundAndPersistedEncrypted() throws {
        let root = try directory(), keys = SystemSyncMemoryKeys(), epoch = UUID(), bound = try binding(epoch)
        var ledger: Ledger? = try Ledger(profileDirectory: root, keys: keys)
        let grant = try ledger!.authorize(bound)
        _ = try staged(ledger!, binding: bound, before: book(epoch), candidate: book(epoch, title: "Changed"))
        let encrypted = try AtomicStore.read(root.appendingPathComponent("SystemAccounts-Sync/organizer.json"))!
        XCTAssertNil(encrypted.range(of: Data("Private synthetic contact value".utf8)))
        XCTAssertNil(encrypted.range(of: Data("synthetic-local-id".utf8)))
        ledger = nil
        ledger = try Ledger(profileDirectory: root, keys: keys)
        XCTAssertEqual(try ledger!.grant(for: bound)?.id, grant.id)
        XCTAssertNil(try ledger!.grant(for: binding(UUID())))
        XCTAssertNil(try ledger!.grant(for: binding(epoch, source: "other-source")))
        XCTAssertNil(try ledger!.grant(for: binding(epoch, scope: "changed-window")))
        XCTAssertThrowsError(try ledger!.authorize(binding(epoch, scope: "changed-window")))
    }

    func testAttemptIsDurableBeforeProviderAndUncertainRestartNeverRetries() throws {
        let root = try directory(), keys = SystemSyncMemoryKeys(), epoch = UUID(), bound = try binding(epoch)
        var ledger: Ledger? = try Ledger(profileDirectory: root, keys: keys)
        try ledger!.authorize(bound)
        let operation = try Ledger.Operation(id: "uncertain-operation", payload: Ledger.encoded(["write": "value"]))
        let run = try ledger!.begin(binding: bound, input: Ledger.encoded(book(epoch)), plan: Ledger.encoded([:]), operations: [operation])
        try ledger!.reserve(runID: run.id, readbacks: [operation.id: 4096], candidate: 65536, baseline: 4096)
        try ledger!.willApply(runID: run.id, operationID: operation.id)
        ledger = nil
        ledger = try Ledger(profileDirectory: root, keys: keys)
        XCTAssertTrue(try XCTUnwrap(ledger!.pending(bound)).uncertain)
        XCTAssertThrowsError(try ledger!.willApply(runID: run.id, operationID: operation.id))
        XCTAssertThrowsError(try ledger!.stage(runID: run.id, candidate: Ledger.encoded(book(epoch)), baseline: Ledger.encoded([:])))
        XCTAssertThrowsError(try ledger!.revokeSource(epoch: epoch, sourceUID: bound.sourceUID))
        XCTAssertNil(try ledger!.grant(for: bound)?.baseline)
    }

    func testOnlyIndependentActualDiskCandidateAdvancesBaseline() throws {
        for encrypted in [false, true] {
            let root = try directory(), store = try AtomicStore(directory: root)
            _ = try store.load()
            let epoch = UUID(), before = book(epoch), candidate = book(epoch, title: "Acknowledged native result"), bound = try binding(epoch)
            let encryption: Encryption? = try (encrypted ? Encryption.create(password: "synthetic-test-only-password") : nil)
            func save(_ book: [String: Any]) throws {
                let plain = try Document.encode(book); try store.commit(encryption?.encrypt(plain) ?? plain)
            }
            try save(before)
            let ledger = try Ledger(profileDirectory: root, keys: SystemSyncMemoryKeys())
            let run = try staged(ledger, binding: bound, before: before, candidate: candidate)
            // Neither a completed provider call nor staging is a local save receipt.
            XCTAssertNil(try ledger.grant(for: bound)?.baseline)
            XCTAssertThrowsError(try ledger.complete(runID: run.id, evidence: DAVBookDiskSnapshot.read(store: store, encryption: encryption)))
            XCTAssertNotNil(try ledger.pending(bound))
            try save(candidate) // Simulate lost WebView ACK: only the actual file exists.
            try ledger.complete(runID: run.id, evidence: DAVBookDiskSnapshot.read(store: store, encryption: encryption))
            XCTAssertNil(try ledger.pending(bound))
            XCTAssertTrue(try Ledger.equal(XCTUnwrap(ledger.grant(for: bound)?.baseline), Ledger.encoded(["syntheticBaseline": "after-readback"])))
            try ledger.revokeSource(epoch: epoch, sourceUID: bound.sourceUID)
            XCTAssertNil(try ledger.grant(for: bound))
            let renewed = try ledger.authorize(bound)
            XCTAssertTrue(try Ledger.equal(XCTUnwrap(renewed.baseline), Ledger.encoded(["syntheticBaseline": "after-readback"])))
        }
    }

    func testWrongEpochAndCandidateRetainStagedEvidence() throws {
        let root = try directory(), store = try AtomicStore(directory: root); _ = try store.load()
        let epoch = UUID(), bound = try binding(epoch), ledger = try Ledger(profileDirectory: root, keys: SystemSyncMemoryKeys())
        let candidate = book(epoch, title: "Planned result")
        let run = try staged(ledger, binding: bound, before: book(epoch), candidate: candidate)
        try store.commit(Document.encode(book(epoch, title: "Concurrent different value")))
        XCTAssertThrowsError(try ledger.complete(runID: run.id, evidence: DAVBookDiskSnapshot.read(store: store)))
        try store.commit(Document.encode(book(UUID(), title: "Planned result")))
        XCTAssertThrowsError(try ledger.complete(runID: run.id, evidence: DAVBookDiskSnapshot.read(store: store)))
        XCTAssertNotNil(try ledger.pending(bound)); XCTAssertNil(try ledger.grant(for: bound)?.baseline)
    }

    func testNativePrewriteRejectionIsDistinctFromUncertainWrite() throws {
        let root = try directory(), epoch = UUID(), bound = try binding(epoch), ledger = try Ledger(profileDirectory: root, keys: SystemSyncMemoryKeys())
        try ledger.authorize(bound)
        let operation = try Ledger.Operation(id: "rejected", payload: Ledger.encoded(["write": true]))
        let run = try ledger.begin(binding: bound, input: Ledger.encoded(book(epoch)), plan: Ledger.encoded([:]), operations: [operation])
        try ledger.reserve(runID: run.id, readbacks: [operation.id: 4096], candidate: 65536, baseline: 4096)
        try ledger.willApply(runID: run.id, operationID: operation.id)
        try ledger.rejectBeforeWrite(runID: run.id, operationID: operation.id)
        let pending = try XCTUnwrap(ledger.pending(bound))
        XCTAssertFalse(pending.uncertain); XCTAssertEqual(pending.rejected, [operation.id])
        XCTAssertThrowsError(try ledger.acknowledge(runID: run.id, operationID: operation.id, readback: Ledger.encoded([:])))
        XCTAssertThrowsError(try ledger.willApply(runID: run.id, operationID: operation.id))
        XCTAssertNil(try ledger.grant(for: bound)?.baseline)
        try ledger.discardWithoutEffects(runID: run.id)
        XCTAssertNil(try ledger.pending(bound))
        XCTAssertNotNil(try ledger.grant(for: bound))
    }

    func testCapacityIsReservedBeforeAnyNativeWrite() throws {
        let root = try directory(), epoch = UUID(), bound = try binding(epoch), ledger = try Ledger(profileDirectory: root, keys: SystemSyncMemoryKeys())
        try ledger.authorize(bound)
        let operation = try Ledger.Operation(id: "capacity", payload: Ledger.encoded(["write": true]))
        let run = try ledger.begin(binding: bound, input: Ledger.encoded(book(epoch)), plan: Ledger.encoded([:]), operations: [operation])
        XCTAssertThrowsError(try ledger.willApply(runID: run.id, operationID: operation.id))
        XCTAssertThrowsError(try ledger.reserve(runID: run.id, readbacks: [operation.id: Ledger.maximumBytes], candidate: Ledger.maximumBytes, baseline: Ledger.maximumBytes))
        XCTAssertTrue(try XCTUnwrap(ledger.pending(bound)).withoutEffects)
        try ledger.discardWithoutEffects(runID: run.id)
        XCTAssertNil(try ledger.pending(bound))
    }

    func testOversizedReadbackRemainsUncertainAndDoesNotConsumeUnreservedSpace() throws {
        let root = try directory(), epoch = UUID(), bound = try binding(epoch), ledger = try Ledger(profileDirectory: root, keys: SystemSyncMemoryKeys())
        try ledger.authorize(bound)
        let operation = try Ledger.Operation(id: "bounded-readback", payload: Ledger.encoded(["write": true]))
        let run = try ledger.begin(binding: bound, input: Ledger.encoded(book(epoch)), plan: Ledger.encoded([:]), operations: [operation])
        try ledger.reserve(runID: run.id, readbacks: [operation.id: 128], candidate: 65536, baseline: 4096)
        try ledger.willApply(runID: run.id, operationID: operation.id)
        XCTAssertThrowsError(try ledger.acknowledge(runID: run.id, operationID: operation.id, readback: Ledger.encoded(["unexpected": String(repeating: "x", count: 1024)])))
        XCTAssertTrue(try XCTUnwrap(ledger.pending(bound)).uncertain)
        XCTAssertThrowsError(try ledger.discardWithoutEffects(runID: run.id))
        XCTAssertNil(try ledger.grant(for: bound)?.baseline)
    }

    func testCandidateProbeAllowsDefaultsButRejectsLossOrValueChanges() throws {
        let required: [String: Any] = ["rows": [["id": "one", "title": "Native result", "privateFuture": ["keep": true]]]]
        let defaults: [String: Any] = ["rows": [["id": "one", "title": "Native result", "privateFuture": ["keep": true], "ordinaryDefault": ""]]]
        XCTAssertNoThrow(try Ledger.verifyNormalizedCandidate(required: Ledger.encoded(required), proposed: Ledger.encoded(defaults)))
        let alterations: [[String: Any]] = [["rows": [["id": "one", "title": "Different"]]], ["rows": []], ["rows": [["id": "renamed", "title": "Native result"]]]]
        for altered in alterations {
            XCTAssertThrowsError(try Ledger.verifyNormalizedCandidate(required: Ledger.encoded(required), proposed: Ledger.encoded(altered)))
        }
        let nfd = try Ledger.encoded(["opaque": "cafe\u{301}"]), nfc = try Ledger.encoded(["opaque": "caf\u{e9}"])
        XCTAssertFalse(try Ledger.equal(nfd, nfc))
        XCTAssertThrowsError(try Ledger.verifyNormalizedCandidate(required: nfd, proposed: nfc))
    }

    func testUnavailableSourceRevocationRequiresCurrentBookGrantAfterReopen() throws {
        for kind in SystemSourcePolicy.Kind.allCases {
            let root = try directory(), keys = SystemSyncMemoryKeys(), epoch = UUID(), other = UUID()
            let profile = try AtomicStore(directory: root)
            _ = try profile.load()
            let uid = SystemSourcePolicy.uid(kind, "unavailable")
            func entry(_ book: UUID, _ id: String) throws -> Ledger.Binding {
                try .init(epoch: book, sourceUID: id, sourceFingerprint: String(repeating: "b", count: 64), scope: "synthetic")
            }
            let target = try entry(epoch, uid), unrelated = try entry(other, uid)
            let manual = try entry(epoch, SystemSourcePolicy.uid(kind, "different-source"))
            do {
                let writer = try Ledger(profileDirectory: root, keys: keys)
                try writer.authorize(unrelated, automatic: true)
                try writer.authorize(manual)
                XCTAssertThrowsError(try writer.revokeSource(epoch: epoch, sourceUID: uid))
                try writer.authorize(target, automatic: true)
            }
            do {
                let reader = try XCTUnwrap(Ledger.openForAutomaticSync(profile: profile, keys: keys))
                XCTAssertEqual(try reader.enabledGrants(epoch: epoch).map(\.binding), [manual, target])
                try reader.revokeSource(epoch: epoch, sourceUID: uid)
            }
            let reopened = try XCTUnwrap(Ledger.openForAutomaticSync(profile: profile, keys: keys))
            XCTAssertThrowsError(try reopened.revokeSource(epoch: epoch, sourceUID: uid))
            XCTAssertNil(try reopened.grant(for: target))
            XCTAssertEqual(try reopened.enabledGrants(epoch: epoch).map(\.binding), [manual])
            XCTAssertTrue(try reopened.automaticGrants(epoch: epoch).isEmpty)
            XCTAssertEqual(try reopened.automaticGrants(epoch: other).map(\.binding), [unrelated])
        }
    }

    func testRevocationRemovesNativeAuthorityAndMissingJournalDoesNotRecreateIt() throws {
        let root = try directory(), keys = SystemSyncMemoryKeys(), epoch = UUID(), bound = try binding(epoch)
        var ledger: Ledger? = try Ledger(profileDirectory: root, keys: keys)
        try ledger!.authorize(bound); try ledger!.revokeSource(epoch: epoch, sourceUID: bound.sourceUID)
        XCTAssertNil(try ledger!.grant(for: bound))
        ledger = nil
        try FileManager.default.removeItem(at: root.appendingPathComponent("SystemAccounts-Sync/organizer.json"))
        XCTAssertThrowsError(try Ledger(profileDirectory: root, keys: keys))
    }
}
