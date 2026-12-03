#if os(macOS)
import AppKit
import WebKit
import XCTest
@testable import BetaCore

/// Issue #898. Exercise the projected file transaction with an already parsed
/// contact. The Beta has no native updater; inject the shared result handler.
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
                    ? "window.App.updateErgebnis({ok:true, version:'2.0.34', sha256:'f'.repeat(64)});"
                    : ""
                send("mutationsSnapshot", ["token": request.text("token"), "ok": true], before: update)
            default: break
            }
        } catch { XCTFail("Contact import test transport: \(error)") }
    }

    private func runInPage(_ body: String) async throws -> Any {
        let bounded = """
            let timer;
            try {
                return await Promise.race([(async () => { \(body) })(), new Promise((_, reject) => {
                    timer = setTimeout(() => reject(new Error('Contact import timed out')), 20000);
                })]);
            } finally { clearTimeout(timer); }
            """
        return try await withCheckedThrowingContinuation { continuation in
            web.callAsyncJavaScript(bounded, arguments: [:], in: nil, in: .page) { (result: Result<Any, Error>) in
                continuation.resume(with: result)
            }
        }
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

        let receipt = try await runInPage("""
            const {token} = await App.macOSBetaPrepareFileImport('vcf');
            App.updateErgebnis({ok:true, version:'2.0.32'});
            const pending = App.macOSBetaCommitFileImport({
                art:'vcf', datei:'sample.vcf', kontakte:[{vorname:'Ada', nachname:'Beispiel'}]
            }, token);
            const clickPreview = async () => {
                for (let i = 0; i < 500; i++) {
                    const button = document.querySelector('[data-import-anwenden]');
                    if (button && !button.disabled && button.closest('[role="dialog"]').getAttribute('aria-busy') !== 'true') {
                        App.updateErgebnis({ok:true, version:'2.0.33'});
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
            """)
        let result = try XCTUnwrap(receipt as? [String: Any])
        XCTAssertEqual(result["changed"] as? Bool, true)
        XCTAssertEqual(result["saveConfirmed"] as? Bool, true)
        XCTAssertEqual(checkpointReasons, ["pre-file-import", "pre-file-import", "pre-contact-import"])

        let bytes = try Data(contentsOf: store.file)
        XCTAssertEqual(bytes, Data(try XCTUnwrap(acknowledgedText).utf8))
        store = nil
        store = try AtomicStore(directory: profile)
        let text = try XCTUnwrap(store.load())
        XCTAssertEqual(bytes, Data(text.utf8))
        let book = try Document.object(text)
        let contacts = try XCTUnwrap(book["kontakte"] as? [[String: Any]])
        XCTAssertEqual(contacts.count, 1)
        XCTAssertEqual(contacts.first?["vorname"] as? String, "Ada")
        XCTAssertEqual(contacts.first?["nachname"] as? String, "Beispiel")
        XCTAssertEqual((book["futureRoot"] as? [String: String])?["keep"], "edited")
        let settings = try XCTUnwrap(book["einstellungen"] as? [String: Any])
        let update = try XCTUnwrap(settings["update"] as? [String: Any])
        XCTAssertEqual(update["letzteVersion"] as? String, "2.0.34")
        XCTAssertEqual(update["letztePruefsumme"] as? String, String(repeating: "f", count: 64))
    }
}
#endif
