import Foundation
import CryptoKit

/// A native, profile-owner-serialized restore. No remote writes or sync baseline authority.
public enum NativeBookRestore {
    /// Closed authenticated result: cannot be constructed from caller-selected plaintext.
    public struct AuthenticatedOrigin {
        public let plain: String
        public let encryption: Encryption
        fileprivate let ciphertext: Data
        fileprivate let owner: AtomicStore
        fileprivate init(plain: String, encryption: Encryption, ciphertext: Data, owner: AtomicStore) {
            self.plain = plain; self.encryption = encryption; self.ciphertext = ciphertext; self.owner = owner
        }
    }
    public static func unlockActual(store: AtomicStore, password: String) throws -> AuthenticatedOrigin {
        guard let bytes = try store.restoreSnapshotBytes(), let text = String(data: bytes, encoding: .utf8) else {
            throw BetaError("No actual encrypted profile is available.")
        }
        let (plain, encryption) = try Encryption.unlock(text, password: password)
        guard try store.restoreSnapshotBytes() == bytes else { throw BetaError("Encrypted profile changed during authentication.") }
        return AuthenticatedOrigin(plain: plain, encryption: encryption, ciphertext: bytes, owner: store)
    }
    /// Proof for the initial presentation of an existing local book. It has no
    /// restore epoch and can only open the native file-folder session.
    public struct InitialFileBook {
        public let presentationID: UUID
        fileprivate let store: AtomicStore
        fileprivate let bytes: Data
        fileprivate init(store: AtomicStore, bytes: Data, presentationID: UUID) {
            self.presentationID = presentationID
            self.store = store
            self.bytes = bytes
        }
    }
    @MainActor public static func prepareInitialFileBook(store: AtomicStore, loadedPlain: String, encryption: Encryption?,
                                                        presentationID: UUID) throws -> InitialFileBook {
        _ = try Document.plain(loadedPlain)
        guard let bytes = try store.restoreSnapshotBytes(), let saved = String(data: bytes, encoding: .utf8) else {
            throw DAVAccountLeaseError.bindingChanged
        }
        let actual = try encryption?.openSnapshot(saved) ?? saved
        guard Data(actual.utf8) == Data(loadedPlain.utf8) else { throw DAVAccountLeaseError.bindingChanged }
        return InitialFileBook(store: store, bytes: bytes, presentationID: presentationID)
    }
    internal static func verifyInitialFileBook(_ book: InitialFileBook, presentationID: UUID, directory: URL) throws {
        guard presentationID == book.presentationID,
              OpaqueUTF8Identity(book.store.file.deletingLastPathComponent().path) == OpaqueUTF8Identity(directory.path),
              try book.store.restoreSnapshotBytes() == book.bytes else { throw DAVAccountLeaseError.bindingChanged }
    }

    @MainActor public static func verifyCalendarReminderBook(store: AtomicStore, loadedPlain: String, encryption: Encryption?,
                                                            authenticatedOrigin: AuthenticatedOrigin?) throws -> String {
        let live = try liveBook(store: store, currentEncryption: encryption, authenticatedOrigin: authenticatedOrigin)
        guard let original = live.original, Data(live.text.utf8) == Data(loadedPlain.utf8),
              try store.restoreSnapshotBytes() == original else {
            throw BetaError("The saved calendar reminder book changed.")
        }
        return live.text
    }

    internal static func verifyCalendarRepairSource(store: AtomicStore, original: Data, plain: String,
                                                     encryption: Encryption?, authenticatedOrigin: AuthenticatedOrigin?) throws {
        let live = try liveBook(store: store, currentEncryption: encryption, authenticatedOrigin: authenticatedOrigin)
        guard live.original == original, Data(live.text.utf8) == Data(plain.utf8) else {
            throw BetaError("The saved calendar repair book changed.")
        }
    }

    public final class Prepared {
        public let operationID: String, plain: String, epoch: UUID
        public let encryption: Encryption?
        internal let transition: DAVBookTransitionTicket
        fileprivate var expectedSnapshot: String?
        fileprivate var handoffIssued = false
        fileprivate let original: Data?, output: String
        fileprivate let verifySource: () throws -> Void
        fileprivate let store: AtomicStore
        fileprivate var attempted = false
        public var publicationAttempted: Bool { attempted }
        fileprivate init(store: AtomicStore, plain: String, epoch: UUID, encryption: Encryption?,
                         transition: DAVBookTransitionTicket, original: Data?, verifySource: @escaping () throws -> Void) throws {
            self.store = store; self.operationID = UUID().uuidString.lowercased(); self.plain = plain; self.epoch = epoch
            self.encryption = encryption; self.transition = transition; self.original = original; self.verifySource = verifySource
            output = try encryption?.encrypt(plain) ?? plain
        }
    }
    public final class Committed {
        public let prepared: Prepared
        public let evidence: DAVBookDiskSnapshot.Evidence
        public var envelope: String? { prepared.encryption == nil ? nil : prepared.output }
        fileprivate init(prepared: Prepared, evidence: DAVBookDiskSnapshot.Evidence) {
            self.prepared = prepared; self.evidence = evidence
        }
    }
    private struct LiveBook {
        let original: Data?
        let text: String
        let data: [String: Any]
        let encryption: Encryption?
    }

    private static func liveBook(store: AtomicStore, currentEncryption: Encryption?,
                                 authenticatedOrigin: AuthenticatedOrigin?) throws -> LiveBook {
        let original = try store.restoreSnapshotBytes()
        var liveEncryption = currentEncryption
        let liveText: String
        if let original {
            guard let text = String(data: original, encoding: .utf8) else { throw BetaError("Invalid actual profile encoding.") }
            if try Document.object(text)["magnolie"] as? String == "magnolie-verschluesselt" {
                let decoded: String
                if let authenticatedOrigin, authenticatedOrigin.owner === store, authenticatedOrigin.ciphertext == original {
                    decoded = authenticatedOrigin.plain
                    liveEncryption = authenticatedOrigin.encryption
                } else {
                    guard let currentEncryption else { throw BetaError("Actual encrypted profile is not authenticated.") }
                    decoded = try currentEncryption.openSnapshot(text)
                }
                liveText = decoded
            } else {
                guard currentEncryption == nil else { throw BetaError("The live encryption policy changed.") }
                liveText = text
            }
        } else {
            guard currentEncryption == nil else { throw BetaError("Absent profile unexpectedly has encryption.") }
            return LiveBook(original: nil, text: "{}", data: ["termine": [], "aufgaben": [], "kontakte": [], "notizen": []],
                            encryption: nil)
        }
        return LiveBook(original: original, text: liveText, data: try Document.plain(liveText), encryption: liveEncryption)
    }

    public static func prepare(store: AtomicStore, transition: DAVBookTransitionTicket, selection: BackupSelection, path: String, password: String,
                               currentEncryption: Encryption?, authenticatedOrigin: AuthenticatedOrigin?) throws -> Prepared {
        guard selection.url.standardizedFileURL.path != store.file.standardizedFileURL.path else {
            throw BetaError("Choose a backup or recovery file, not the live profile.")
        }
        let live = try liveBook(store: store, currentEncryption: currentEncryption, authenticatedOrigin: authenticatedOrigin)
        let sourceText = try selection.confirmed(path: path)
        let incoming: String, importedEncryption: Encryption?
        if selection.encrypted {
            let unlocked = try Encryption.unlock(sourceText, password: password)
            incoming = unlocked.0; importedEncryption = unlocked.1
        } else { incoming = sourceText; importedEncryption = nil }
        return try prepare(store: store, transition: transition, live: live, incoming: Document.plain(incoming),
                           encryption: live.encryption ?? importedEncryption) {
            _ = try selection.confirmed(path: path)
        }
    }

    /// Only a native parser receipt can supply archive data. The current book,
    /// rather than the archive or its password, owns local settings and encryption.
    public static func prepareArchive(store: AtomicStore, transition: DAVBookTransitionTicket,
                                      checked: ArchiveImportSelection.Checked, loadedPlain: String,
                                      currentEncryption: Encryption?, authenticatedOrigin: AuthenticatedOrigin?,
                                      read: @escaping (URL) throws -> Data) throws -> Prepared {
        let live = try liveBook(store: store, currentEncryption: currentEncryption, authenticatedOrigin: authenticatedOrigin)
        guard Data(live.text.utf8) == Data(loadedPlain.utf8) else {
            throw BetaError("The current book changed. Start the file import again.")
        }
        try checked.confirm(notProfile: store.file, read: read)
        let incoming: [String: Any]
        switch checked.receipt.kind {
        case .ordinary:
            incoming = try ArchiveDocumentNormalization.normalize(payload: checked.payload, checkedSchema: checked.receipt.dataSchema)
        case .exactBook:
            incoming = try ArchiveDocumentNormalization.exactBook(checked)
        }
        // The epoch transform also reads the local sync container. Treat explicit
        // null as absent there too, without modifying the authenticated recovery bytes.
        let local = try ArchiveDeviceSettings.localForRestore(live.data)
        let restoreLive = LiveBook(original: live.original, text: live.text, data: local, encryption: live.encryption)
        return try prepare(store: store, transition: transition, live: restoreLive,
                           incoming: ArchiveDeviceSettings.preserve(incoming: incoming, live: local),
                           encryption: live.encryption) {
            try checked.confirm(notProfile: store.file, read: read)
        }
    }

    private static func prepare(store: AtomicStore, transition: DAVBookTransitionTicket, live: LiveBook,
                                incoming: [String: Any], encryption: Encryption?,
                                verifySource: @escaping () throws -> Void) throws -> Prepared {
        let epoch = UUID()
        let transformed = try DAVBookRestore.transform(incoming: incoming, live: live.data, newEpoch: epoch, restoredAt: Date())
        let plain = try Document.encode(transformed)
        _ = try Document.plain(plain)
        guard try store.restoreSnapshotBytes() == live.original else { throw BetaError("Live profile changed while preparing restore.") }
        try verifySource()
        return try Prepared(store: store, plain: plain, epoch: epoch, encryption: encryption, transition: transition,
                            original: live.original, verifySource: verifySource)
    }
    /// Only once; any thrown error after entering this function must leave admission closed.
    /// publicationAttempted distinguishes source/precondition rejection from a started write.
    public static func commit(_ prepared: Prepared, store: AtomicStore) throws -> Committed {
        try commit(prepared, store: store, writeCheckpoint: { _ in })
    }
    internal static func commit(_ prepared: Prepared, store: AtomicStore, writeCheckpoint: (String) throws -> Void) throws -> Committed {
        guard prepared.store === store, !prepared.attempted, prepared.expectedSnapshot != nil else { throw BetaError("Restore publication was already attempted.") }
        guard try store.restoreSnapshotBytes() == prepared.original else { throw BetaError("The live restore source changed.") }
        try prepared.verifySource()
        prepared.attempted = true
        try store.commit(prepared.output, preservingCurrent: prepared.original != nil, writeCheckpoint: writeCheckpoint)
        let evidence = try DAVBookDiskSnapshot.read(store: store, encryption: prepared.encryption)
        guard evidence.epoch == prepared.epoch,
              evidence.rawSHA256 == SHA256.hash(data: Data(prepared.output.utf8)).map({ String(format: "%02x", $0) }).joined() else {
            throw BetaError("Actual restored profile does not match its publication.")
        }
        return Committed(prepared: prepared, evidence: evidence)
    }
}

extension NativeBookRestore {
    /// Constructed only by validating the actual operation-bound WK callback result.
    /// It is not a generic Boolean confirmation or renderer-selected replacement book.
    public struct Handoff {
        internal let committed: Committed
        fileprivate init(committed: Committed) { self.committed = committed }
    }
    internal static func validatedExpectation(_ value: Any, for prepared: Prepared) throws -> String {
        guard let result = value as? [String: Any], result["operationID"] as? String == prepared.operationID,
              let snapshot = result["snapshot"] as? String,
              try DAVBookRestore.persistedEpoch(Document.plain(snapshot)) == prepared.epoch else {
            throw BetaError("Restore validation did not return the expected operation and epoch.")
        }
        guard !prepared.attempted, prepared.expectedSnapshot == nil else { throw BetaError("Restore validation was already consumed.") }
        prepared.expectedSnapshot = snapshot
        return snapshot
    }
    internal static func verifyApplied(_ value: Any, expectedSnapshot: String, committed: Committed) throws -> Handoff {
        let prepared = committed.prepared
        guard !prepared.handoffIssued, let validated = prepared.expectedSnapshot,
              Data(validated.utf8) == Data(expectedSnapshot.utf8),
              let result = value as? [String: Any], result["operationID"] as? String == prepared.operationID,
              let actual = result["snapshot"] as? String,
              try DAVBookRestore.persistedEpoch(Document.plain(actual)) == prepared.epoch,
              Data(actual.utf8) == Data(expectedSnapshot.utf8) else {
            throw BetaError("The actual restored UI model does not match its validated snapshot.")
        }
        let current = try DAVBookDiskSnapshot.read(store: prepared.store, encryption: prepared.encryption)
        guard current.rawSHA256 == committed.evidence.rawSHA256, current.epoch == prepared.epoch else {
            throw BetaError("The saved restore changed before its UI handoff completed.")
        }
        prepared.handoffIssued = true
        return Handoff(committed: committed)
    }
}

#if os(macOS)
import WebKit

extension NativeBookRestore {
    /// A closed receipt from the actual projected WK validator, bound to this view and candidate.
    public struct Validation {
        public let snapshot: String
        fileprivate let prepared: Prepared
        fileprivate let view: WKWebView
        fileprivate init(snapshot: String, prepared: Prepared, view: WKWebView) {
            self.snapshot = snapshot; self.prepared = prepared; self.view = view
        }
    }
    @MainActor private static func evaluate(_ body: String, arguments: [String: Any], web: WKWebView) async throws -> Any {
        try await withCheckedThrowingContinuation { continuation in
            var finished = false
            let timeout = DispatchWorkItem {
                guard !finished else { return }; finished = true
                continuation.resume(throwing: BetaError("Native restore WebKit transport exceeded 10 seconds."))
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 10, execute: timeout)
            web.callAsyncJavaScript(body, arguments: arguments, in: nil, in: .page) { (result: Result<Any, Error>) in
                guard !finished else { return }; finished = true; timeout.cancel(); continuation.resume(with: result)
            }
        }
    }

    @MainActor public static func validateCalendarRepair(_ candidate: CalendarPairRepair, web: WKWebView) async throws -> Bool {
        let result = try await evaluate("return window.App.macOSBetaValidateRestore(candidate)",
                                        arguments: ["candidate": candidate.candidatePlain], web: web)
        return result as? Bool == true
    }
    /// Executes real WebKit; no caller-provided dictionary/Boolean can issue Validation.
    @MainActor public static func validateUI(_ prepared: Prepared, in web: WKWebView) async throws -> Validation {
        let value = try await evaluate("return window.MacBeta.prepareNativeRestore(text, operationID);",
            arguments: ["text": prepared.plain, "operationID": prepared.operationID], web: web)
        let snapshot = try validatedExpectation(value, for: prepared)
        return Validation(snapshot: snapshot, prepared: prepared, view: web)
    }
    /// Release editors only after Main's final native admission/generation checks.
    @MainActor public static func finishUI(_ validation: Validation, committed: Committed, in web: WKWebView) async throws {
        guard validation.prepared === committed.prepared, validation.view === web, committed.prepared.handoffIssued else {
            throw BetaError("Restore completion has no verified model handoff.")
        }
        let value = try await evaluate("return window.MacBeta.finishNativeRestore(operationID);",
            arguments: ["operationID": committed.prepared.operationID], web: web)
        guard let result = value as? [String: Any], result["operationID"] as? String == committed.prepared.operationID,
              result["released"] as? Bool == true else { throw BetaError("Restore editor release was not acknowledged.") }
    }
    /// Executes the actual App callback and verifies its full model and fresh actual disk.
    /// The matching native Host generation must remain current before and after this await.
    @MainActor public static func applyUI(_ validation: Validation, committed: Committed, in web: WKWebView) async throws -> Handoff {
        guard validation.prepared === committed.prepared, validation.view === web else {
            throw BetaError("The restore WebKit view or candidate changed.")
        }
        let value = try await evaluate("return window.MacBeta.applyNativeRestore(operationID, encrypted);",
            arguments: ["operationID": committed.prepared.operationID, "encrypted": committed.prepared.encryption != nil], web: web)
        return try verifyApplied(value, expectedSnapshot: validation.snapshot, committed: committed)
    }
}
#endif
