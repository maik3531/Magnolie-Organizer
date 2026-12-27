#if os(macOS)
import AppKit
import WebKit
import XCTest
@testable import BetaCore

/// Issue #898. Parse the repository's real VCF/LDIF files with the staged helper.
/// Use the offline desktop request fixture; the Beta has no native updater. The test supplies
/// the selected paths in place of NSOpenPanel and uses a temporary unencrypted profile.
@MainActor final class ContactFileImportWebKitTests: XCTestCase, WKScriptMessageHandler {
    private var store: AtomicStore!
    private var web: WKWebView!
    private var initialSave: XCTestExpectation?
    private var savePolicy: OrdinarySaveEpochPolicy!
    private var acknowledgedText: String?
    private var checkpointReasons: [String] = []

    private func send(_ method: String, _ payload: [String: Any], before: String = "") {
        web.callAsyncJavaScript(before + """
            window.MacBeta.receive(method, payload);
            if (method === 'init') window.OrganizerTest.speichereJetzt();
            return true;
            """, arguments: ["method": method, "payload": payload], in: nil, in: .page) { result in
                if case let .failure(error) = result { XCTFail("Contact import callback: \(error)") }
            }
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        do {
            guard message.frameInfo.isMainFrame, let raw = message.body as? String else { return }
            let request = try Request(raw)
            switch request.command {
            case .bereit:
                let seed = try Document.plain(XCTUnwrap(acknowledgedText))
                send("init", ["daten": seed, "neu": false, "regional": ["language": "en", "timeZone": "UTC"]])
            case .speichern:
                let text = try savePolicy.prepare(candidate: request.text("text"))
                let candidate = try Document.plain(text)
                let previous = try Document.plain(XCTUnwrap(acknowledgedText))
                let needsRecovery = (try? Document.assertNoLoss(previous, candidate)) == nil
                try store.commit(text, preservingCurrent: needsRecovery)
                acknowledgedText = text
                send("gespeichert", ["id": try XCTUnwrap(request.fields["id"]), "ok": true])
                initialSave?.fulfill()
                initialSave = nil
            case .mutations_snapshot:
                let reason = request.text("reason")
                _ = try store.checkpoint()
                checkpointReasons.append(reason)
                let update = reason == "pre-contact-import"
                    ? "window.snapshotUpdateReply({ok:true, version:'2.0.34', sha256:'f'.repeat(64)}); delete window.snapshotUpdateReply;"
                    : ""
                send("mutationsSnapshot", ["token": request.text("token"), "ok": true], before: update)
            default: break
            }
        } catch { XCTFail("Contact import test transport: \(error)") }
    }

    private func runInPage(_ body: String, arguments: [String: Any] = [:]) async throws -> Any {
        let bounded = """
            let timer;
            try {
                return await Promise.race([(async () => { \(body) })(), new Promise((_, reject) => {
                    timer = setTimeout(() => reject(new Error('Contact import timed out')), 20000);
                })]);
            } finally { clearTimeout(timer); }
            """
        return try await withCheckedThrowingContinuation { continuation in
            web.callAsyncJavaScript(bounded, arguments: arguments, in: nil, in: .page) { (result: Result<Any, Error>) in
                continuation.resume(with: result)
            }
        }
    }

    private func parseContactFixture(format: String, ui: URL) throws -> [String: Any] {
        let repository = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let file = repository.appendingPathComponent("magnolie-organizer/pruefungen/fixtures/golden-kontakt." + format)
        let input = try FileImportProtocol.Input(bytes: Data(contentsOf: file), format: format,
            name: file.lastPathComponent, language: "en", timeZone: "Europe/Berlin", homeCountry: "DE")
        let helper = ui.appendingPathComponent("ImportHelper")
        let manifest = try Data(contentsOf: helper.appendingPathComponent("manifest.json"))
        let process = Process()
        let python = ProcessInfo.processInfo.environment["MACOS_BETA_IMPORT_PYTHON"]
        process.executableURL = URL(fileURLWithPath: python ?? "/usr/bin/env")
        process.arguments = (python == nil ? ["python3"] : []) +
            ["-I", "-S", "-B", helper.appendingPathComponent("helper.py").path]
        process.currentDirectoryURL = helper
        let request = Pipe(), reply = Pipe()
        process.standardInput = request
        process.standardOutput = reply
        try process.run()
        // These two regression fixtures are 377 and 854 bytes. Read the response
        // before waiting so stdout remains drainable even for the longer LDIF record.
        try request.fileHandleForWriting.write(contentsOf: input.header + input.bytes)
        try request.fileHandleForWriting.close()
        let output = try reply.fileHandleForReading.readToEnd() ?? Data()
        process.waitUntilExit()
        XCTAssertEqual(process.terminationReason, .exit)
        XCTAssertEqual(process.terminationStatus, 0)
        return try FileImportProtocol.response(output, input: input, manifestSHA256: FileImportProtocol.digest(manifest))
    }

    func testDelayedUpdateThroughoutContactImportAndDurableReadback() async throws {
        guard let path = ProcessInfo.processInfo.environment["MACOS_BETA_UI_PATH"] else {
            throw XCTSkip("Set MACOS_BETA_UI_PATH to the generated Mac UI.")
        }
        _ = NSApplication.shared
        let profile = FileManager.default.temporaryDirectory.resolvingSymlinksInPath()
            .appendingPathComponent(UUID().uuidString, isDirectory: true)
        store = try AtomicStore(directory: profile)
        XCTAssertNil(try store.load())
        let seed = #"{"termine":[],"aufgaben":[],"kontakte":[],"notizen":[],"futureRoot":{"keep":"opaque"},"einstellungen":{"allgemein":{"handbuchHinweisGezeigt":true}}}"#
        try store.commit(seed)
        savePolicy = try OrdinarySaveEpochPolicy(loadedPlain: seed)
        acknowledgedText = seed
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        let fixture = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("tests/desktop_update_fixture.cjs")
        configuration.userContentController.addUserScript(WKUserScript(
            source: try String(contentsOf: fixture, encoding: .utf8),
            injectionTime: .atDocumentStart, forMainFrameOnly: true))
        configuration.userContentController.add(self, name: "contactFileTest")
        configuration.userContentController.addUserScript(WKUserScript(
            source: "window.__MAGNOLIE_BRUECKE__='contactFileTest';",
            injectionTime: .atDocumentStart, forMainFrameOnly: true))
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: 1200, height: 850), configuration: configuration)
        defer {
            web.stopLoading()
            configuration.userContentController.removeScriptMessageHandler(forName: "contactFileTest")
            web = nil
            store = nil
            try? FileManager.default.removeItem(at: profile)
        }
        let ready = expectation(description: "Initial profile saved")
        initialSave = ready
        let root = URL(fileURLWithPath: path)
        web.loadFileURL(root.appendingPathComponent("web/index.html"), allowingReadAccessTo: root)
        await fulfillment(of: [ready], timeout: 30)

        // A genuine book edit while the picker is open must invalidate the token.
        let stale = try await runInPage("""
            const {token} = await App.macOSBetaPrepareFileImport('vcf');
            OrganizerTest.daten().futureRoot.keep = 'edited';
            try {
                await App.macOSBetaCommitFileImport({art:'vcf', kontakte:[]}, token);
                return 'accepted';
            } catch (error) { return String(error.message); }
            finally { App.macOSBetaCancelFileImport(token); }
            """)
        XCTAssertEqual(stale as? String, "Conflict")

        for format in ["vcf", "ldif"] {
            let payload = try parseContactFixture(format: format, ui: root)
            try await importWithDelayedUpdates(format: format, payload: payload)
        }
        XCTAssertEqual(checkpointReasons, ["pre-file-import", "pre-file-import", "pre-contact-import",
                                           "pre-file-import", "pre-contact-import"])

        let bytes = try Data(contentsOf: store.file)
        XCTAssertEqual(bytes, Data(try XCTUnwrap(acknowledgedText).utf8))
        store = nil
        store = try AtomicStore(directory: profile)
        let text = try XCTUnwrap(store.load())
        XCTAssertEqual(bytes, Data(text.utf8))
        let book = try Document.object(text)
        let contacts = try XCTUnwrap(book["kontakte"] as? [[String: Any]])
        XCTAssertEqual(contacts.count, 2)
        for (name, family, email, birthday) in [("Jörg", "Müller", "joerg@example.org", "--02-29"),
                                               ("Änne", "Bei,spiel", "aenne@example.org", "1980-04-03")] {
            let contact = try XCTUnwrap(contacts.first { $0["email"] as? String == email })
            XCTAssertEqual(contact["vorname"] as? String, name)
            XCTAssertEqual(contact["nachname"] as? String, family)
            XCTAssertEqual(contact["geburtstag"] as? String, birthday)
        }
        XCTAssertEqual((book["futureRoot"] as? [String: String])?["keep"], "edited")
        let settings = try XCTUnwrap(book["einstellungen"] as? [String: Any])
        let update = try XCTUnwrap(settings["update"] as? [String: Any])
        XCTAssertEqual(update["letzteVersion"] as? String, "2.0.34")
        XCTAssertEqual(update["letztePruefsumme"] as? String, String(repeating: "f", count: 64))
    }

    private func importWithDelayedUpdates(format: String, payload: [String: Any]) async throws {
        let receipt = try await runInPage("""
            const pickerReply = requestDesktopUpdate(window);
            const {token} = await App.macOSBetaPrepareFileImport(format);
            pickerReply({ok:true, version:'2.0.32'});
            const previewReply = requestDesktopUpdate(window);
            const pending = App.macOSBetaCommitFileImport(payload, token);
            const clickPreview = async () => {
                for (let i = 0; i < 500; i++) {
                    const button = document.querySelector('[data-import-anwenden]');
                    if (button && !button.disabled && button.closest('[role="dialog"]').getAttribute('aria-busy') !== 'true') {
                        previewReply({ok:true, version:'2.0.33'});
                        window.snapshotUpdateReply = requestDesktopUpdate(window);
                        const choice = document.querySelector('[data-import-entscheidung]');
                        choice.value = 'new';
                        choice.dispatchEvent(new Event('change'));
                        button.click();
                        return;
                    }
                    await new Promise(resolve => setTimeout(resolve, 20));
                }
                throw new Error('Contact review did not become ready');
            };
            const [result] = await Promise.all([pending, clickPreview()]);
            return result;
            """, arguments: ["format": format, "payload": payload])
        let result = try XCTUnwrap(receipt as? [String: Any])
        XCTAssertEqual(result["changed"] as? Bool, true)
        XCTAssertEqual(result["saveConfirmed"] as? Bool, true)
    }
}
#endif
