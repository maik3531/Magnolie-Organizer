// Isolated #785 XCTest probe. The workflow compiles this together with an
// exact temporary copy of production FileImportProcess.swift, not a mock.
#if os(macOS)
import AppKit
import Foundation
import WebKit
import XCTest
@testable import BetaCore

@MainActor final class ArchiveNativeIntegration785Tests: XCTestCase, WKScriptMessageHandler {
    private var web: WKWebView!
    private var ready: XCTestExpectation?
    private var transportError: Error?

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        do {
            guard message.frameInfo.isMainFrame, let raw = message.body as? String else { return }
            let request = try Request(raw)
            if request.command == .bereit {
                web.callAsyncJavaScript("window.MacBeta.receive('init', {daten:{termine:[],aufgaben:[],kontakte:[],notizen:[],futureRoot:{keep:'live'},einstellungen:{allgemein:{handbuchHinweisGezeigt:true}}},neu:false,regional:{language:'en',timeZone:'UTC'}}); return true;",
                    arguments: [:], in: nil, in: .page) { (result: Result<Any, Error>) in
                    if case .failure(let error) = result { self.transportError = error }
                    self.ready?.fulfill(); self.ready = nil
                }
            } else if request.command == .speichern {
                // Initialization bridge only; do not pretend this is a native SaveACK.
                // The real bundled Host will execute normal SaveACK on the restored
                // seed in a separate LaunchServices process/reopen probe.
                web.callAsyncJavaScript("window.MacBeta.receive('gespeichert', {ok:true,id:id}); return true;",
                    arguments: ["id": request.fields["id"]!], in: nil, in: .page) { (_: Result<Any, Error>) in }
            }
        } catch { transportError = error; ready?.fulfill(); ready = nil }
    }
    private func js(_ source: String, _ arguments: [String: Any] = [:]) async throws -> Any {
        try await withCheckedThrowingContinuation { continuation in
            var finished = false
            let timer = DispatchWorkItem {
                guard !finished else { return }; finished = true
                continuation.resume(throwing: BetaError("Archive WebKit probe timed out"))
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 15, execute: timer)
            web.callAsyncJavaScript(source, arguments: arguments, in: nil, in: .page) { (result: Result<Any, Error>) in
                guard !finished else { return }; finished = true; timer.cancel()
                continuation.resume(with: result)
            }
        }
    }

    func testRealHelperEncryptedExactBookRestoreAndReopen() async throws {
        let env = ProcessInfo.processInfo.environment
        let bundle = URL(fileURLWithPath: try XCTUnwrap(env["MACOS_BETA_ARCHIVE_BUNDLE"]))
        let fixture = URL(fileURLWithPath: try XCTUnwrap(env["MACOS_BETA_ARCHIVE_FIXTURES"]))
        let seed = URL(fileURLWithPath: try XCTUnwrap(env["MACOS_BETA_ARCHIVE_SEED"]))
        let oracle = try Document.object(String(contentsOf: fixture.appendingPathComponent("oracle.json"), encoding: .utf8))
        let exactSHA = try XCTUnwrap(oracle["exactSHA"] as? String)
        let ordinarySHA = try XCTUnwrap(oracle["ordinarySHA"] as? String)
        let unicode = String(repeating: "😀", count: 65537) + "ä東京<&e\u{0301}"
        let manifest = try Data(contentsOf: bundle.appendingPathComponent("Contents/Resources/ImportHelper/manifest.json"))
        let manifestSHA = FileImportProtocol.digest(manifest)
        let read: (URL) throws -> Data = FileImportProcess.readSelected
        func open(_ name: String, password: String? = nil) throws -> ArchiveImportSelection.Checked {
            let selected = try ArchiveImportSelection(url: fixture.appendingPathComponent(name), read: read)
            return try selected.check(password: password, language: "en", timeZone: "Europe/Berlin",
                                      homeCountry: "DE", read: read,
                                      run: { try FileImportProcess.runArchive($0, bundle: bundle) })
        }
        let ordinary = try open("ordinary.magnolie")
        XCTAssertEqual(ordinary.receipt.kind, .ordinary)
        XCTAssertEqual(ordinary.receipt.archiveSHA256, ordinarySHA)
        XCTAssertEqual(ordinary.receipt.parserManifestSHA256, manifestSHA)
        let plain = try open("exact.magnolie")
        XCTAssertEqual(plain.receipt.kind, .exactBook)
        XCTAssertEqual(plain.receipt.archiveSHA256, exactSHA)
        XCTAssertEqual(plain.receipt.parserManifestSHA256, manifestSHA)
        XCTAssertThrowsError(try open("tampered.magnolie"))
        XCTAssertThrowsError(try open("token.magnolie"))
        XCTAssertThrowsError(try open("encrypted.magnolie", password: "wrong-archive-password"))
        let checked = try open("encrypted.magnolie", password: "synthetic-archive-password")
        XCTAssertEqual(checked.payload, plain.payload)
        XCTAssertEqual(checked.receipt.archiveSHA256, exactSHA)
        XCTAssertEqual(checked.receipt.parserManifestSHA256, manifestSHA)
        XCTAssertEqual(checked.originalSHA256, FileImportProtocol.digest(try read(fixture.appendingPathComponent("encrypted.magnolie"))))
        XCTAssertEqual(checked.receipt.sourceSHA256, FileImportProtocol.digest(plain.payload))
        print("785 real bundled Helper: ordinary/exact/encrypted receipts and three negative inputs passed")

        _ = NSApplication.shared
        let config = WKWebViewConfiguration(); config.websiteDataStore = .nonPersistent()
        config.userContentController.add(self, name: "restoreValidationTest")
        config.userContentController.addUserScript(WKUserScript(source: "window.__MAGNOLIE_BRUECKE__='restoreValidationTest';", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: 1200, height: 850), configuration: config)
        defer { web.stopLoading(); config.userContentController.removeScriptMessageHandler(forName: "restoreValidationTest"); web = nil }
        let initialized = expectation(description: "Real packaged projection initialized")
        ready = initialized
        let ui = bundle.appendingPathComponent("Contents/Resources/UI")
        web.loadFileURL(ui.appendingPathComponent("web/index.html"), allowingReadAccessTo: ui)
        await fulfillment(of: [initialized], timeout: 30)
        if let error = transportError { throw error }
        let beforeResult = try await js("return JSON.stringify(window.OrganizerTest.daten());")
        let before = try XCTUnwrap(beforeResult as? String)
        let directory = FileManager.default.temporaryDirectory.resolvingSymlinksInPath().appendingPathComponent(UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: directory) }
        var store: AtomicStore? = try AtomicStore(directory: directory)
        XCTAssertNil(try store!.load()); try store!.commit(before)
        var disk = Data(), expectedPlain = ""
        do {
            let accounts = DAVAccountService(configuration: try DAVAccountFileStore(directory: directory))
            let transition = try accounts.suspendBookAdmission()
            try await accounts.awaitBookSuspension(transition)
            let candidate = try NativeBookRestore.prepareArchive(store: store!, transition: transition, checked: checked,
                loadedPlain: before, currentEncryption: nil, authenticatedOrigin: nil, read: read)
            XCTAssertThrowsError(try NativeBookRestore.commit(candidate, store: store!))
            XCTAssertFalse(candidate.publicationAttempted)
            let accepted = try await js("return window.MacBeta.validateRestore(text);", ["text": candidate.plain])
            XCTAssertEqual(accepted as? Bool, true)
            let validation = try await NativeBookRestore.validateUI(candidate, in: web)
            let beforeCommit = try await js("return JSON.stringify(window.OrganizerTest.daten());")
            XCTAssertEqual(beforeCommit as? String, before)
            let committed = try NativeBookRestore.commit(candidate, store: store!)
            XCTAssertFalse(committed.evidence.encrypted, "Archive password must not encrypt local profile")
            XCTAssertEqual(committed.evidence.epoch, candidate.epoch)
            let handoff = try await NativeBookRestore.applyUI(validation, committed: committed, in: web)
            try await accounts.completeRestoredBookTransition(transition, handoff: handoff)
            _ = try accounts.captureBookSession()
            let locked = try await js("return document.body.inert === true;")
            XCTAssertEqual(locked as? Bool, true)
            try await NativeBookRestore.finishUI(validation, committed: committed, in: web)
            let unlocked = try await js("return document.body.inert === false;")
            XCTAssertEqual(unlocked as? Bool, true)
            let actual = try await js("return JSON.stringify(window.OrganizerTest.daten());")
            XCTAssertEqual(Data((actual as? String ?? "").utf8), Data(validation.snapshot.utf8))
            let model = try Document.plain(try XCTUnwrap(actual as? String))
            let preserved = try XCTUnwrap((model["futureRoot"] as? [String: Any])?["unicode"] as? String)
            XCTAssertEqual(Data(preserved.utf8), Data(unicode.utf8))
            XCTAssertEqual(try DAVBookRestore.persistedEpoch(model), candidate.epoch)
            let recovery = directory.appendingPathComponent("Recovery-macOS-Beta")
            let files = try FileManager.default.contentsOfDirectory(at: recovery, includingPropertiesForKeys: nil)
            XCTAssertEqual(files.count, 1)
            XCTAssertEqual(try Data(contentsOf: XCTUnwrap(files.first)), Data(before.utf8))
            disk = try Data(contentsOf: store!.file)
            expectedPlain = candidate.plain
            XCTAssertEqual(disk, Data(expectedPlain.utf8))
        } // Release Prepared/Committed/Handoff and their retained AtomicStore lease.
        store = nil
        var reopened: AtomicStore? = try AtomicStore(directory: directory)
        XCTAssertEqual(try reopened!.load(), expectedPlain)
        reopened = nil
        try disk.write(to: seed, options: .withoutOverwriting)
        print("785 native restore: validated, durable, operation-bound WK receipt, admission, recovery, Unicode and reopened profile passed")
    }
}
#endif
