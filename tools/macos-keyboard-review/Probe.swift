import AppKit
import Carbon
import WebKit

struct ReviewFailure: LocalizedError {
    let message: String
    init(_ message: String) { self.message = message }
    var errorDescription: String? { message }
}

@MainActor
final class KeyboardReview: NSObject, NSApplicationDelegate, WKNavigationDelegate, WKScriptMessageHandler {
    private let root: URL
    private var web: WKWebView!
    private var window: NSWindow!
    private var started = false

    init(root: URL) { self.root = root }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.userContentController.add(self, name: "keyboardReview")
        config.userContentController.addUserScript(WKUserScript(
            source: "window.__MAGNOLIE_BRUECKE__ = 'keyboardReview';",
            injectionTime: .atDocumentStart, forMainFrameOnly: true))
        web = WKWebView(frame: .zero, configuration: config)
        web.navigationDelegate = self
        let bounds = NSRect(x: 0, y: 0, width: 1200, height: 850)
        window = NSWindow(contentRect: bounds, styleMask: [.titled, .closable, .resizable],
                          backing: .buffered, defer: false)
        window.contentView = web
        window.center()
        window.makeKeyAndOrderFront(nil)
        web.loadFileURL(root.appendingPathComponent("web/index.html"), allowingReadAccessTo: root)
        NSApp.activate(ignoringOtherApps: true)
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigation: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        decisionHandler(navigation.request.url?.isFileURL == true ? .allow : .cancel)
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        // Acknowledge fixture saves in memory only. Do not start system actions.
        guard let raw = message.body as? String,
              let request = try? JSONSerialization.jsonObject(with: Data(raw.utf8)) as? [String: Any],
              request["cmd"] as? String == "speichern", let identifier = request["id"],
              let data = try? JSONSerialization.data(withJSONObject: ["id": identifier, "ok": true]) else { return }
        let reply = String(decoding: data, as: UTF8.self)
        web.evaluateJavaScript("MacBeta.receive('gespeichert', \(reply)); true", completionHandler: nil)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard !started else { return }
        started = true
        Task {
            do {
                try await verify()
                print("PASS native Mac organizer keyboard review")
                NSApp.terminate(nil)
            } catch {
                FileHandle.standardError.write(Data("Mac keyboard review failed: \(error.localizedDescription)\n".utf8))
                exit(1)
            }
        }
    }

    private func waitFor(_ label: String, _ predicate: String) async throws {
        let deadline = ProcessInfo.processInfo.systemUptime + 12
        repeat {
            if try await web.evaluateJavaScript("Boolean(\(predicate))") as? Bool == true { return }
            try await Task.sleep(nanoseconds: 80_000_000)
        } while ProcessInfo.processInfo.systemUptime < deadline
        throw ReviewFailure("Timed out: \(label)")
    }

    private func press(_ label: String, keyCode: Int, key: String, modifiers: NSEvent.ModifierFlags,
                       handled: Bool, condition: String) async throws {
        guard NSApp.isActive, window.isKeyWindow else { throw ReviewFailure("The organizer window lost focus") }
        _ = try await web.evaluateJavaScript("window.reviewKey = null; true")
        for type in [NSEvent.EventType.keyDown, .keyUp] {
            guard let event = NSEvent.keyEvent(with: type, location: .zero, modifierFlags: modifiers,
                timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: window.windowNumber,
                context: nil, characters: key, charactersIgnoringModifiers: key,
                isARepeat: false, keyCode: UInt16(keyCode)) else { throw ReviewFailure("Could not create \(label)") }
            NSApp.postEvent(event, atStart: false)
            try await Task.sleep(nanoseconds: 60_000_000)
        }
        do {
            try await waitFor(label, """
                window.reviewKey?.trusted && window.reviewKey.handled === \(handled) &&
                window.reviewKey.command === \(modifiers.contains(.command)) &&
                window.reviewKey.control === \(modifiers.contains(.control)) &&
                window.reviewKey.option === \(modifiers.contains(.option)) &&
                window.reviewKey.shift === \(modifiers.contains(.shift)) && (\(condition))
                """)
        } catch {
            let observation = try await web.evaluateJavaScript("JSON.stringify(window.reviewKey)")
            throw ReviewFailure("\(label): \(observation as? String ?? "no WebKit key event")")
        }
        print("PASS \(label)")
    }

    private func verify() async throws {
        try await waitFor("organizer initialization", "window.App && window.MacBeta && window.OrganizerTest")
        _ = window.makeFirstResponder(web)
        _ = try await web.evaluateJavaScript("""
            MacBeta.receive('init', {daten:{einstellungen:{allgemein:{handbuchHinweisGezeigt:true}}},
                neu:false, echterErststart:false, gesperrt:false, kennwort:false,
                regional:{language:'en',timeZone:'UTC'}});
            OrganizerTest.oeffneBuch();
            OrganizerTest.wechsel('kalender');
            document.body.tabIndex = -1;
            document.body.focus();
            window.addEventListener('keydown', event => {
                setTimeout(() => {
                    window.reviewKey = {key:event.key, trusted:event.isTrusted, handled:event.defaultPrevented,
                        command:event.metaKey, control:event.ctrlKey, option:event.altKey, shift:event.shiftKey};
                }, 0);
            }, true);
            window.expectedFocusFrame = OrganizerTest.daten().einstellungen.allgemein.hilfsrahmen;
            true
            """)
        try await waitFor("book opens in active window", "document.querySelector('#buch.offen #deckel.weg')")
        try await press("Control+2 remains unhandled", keyCode: kVK_ANSI_2, key: "2", modifiers: [.control],
                        handled: false, condition: "OrganizerTest.zustand().sektion === 'kalender'")
        try await press("Command+2 opens Tasks", keyCode: kVK_ANSI_2, key: "2", modifiers: [.command],
                        handled: true, condition: "OrganizerTest.zustand().sektion === 'aufgaben'")
        try await press("Control+Option+H remains unhandled", keyCode: kVK_ANSI_H, key: "h", modifiers: [.control, .option],
                        handled: false, condition: "OrganizerTest.daten().einstellungen.allgemein.hilfsrahmen === expectedFocusFrame")
        try await press("Command+Shift+H toggles the focus frame", keyCode: kVK_ANSI_H, key: "H", modifiers: [.command, .shift],
                        handled: true, condition: "OrganizerTest.daten().einstellungen.allgemein.hilfsrahmen !== expectedFocusFrame")
        try await press("Command+comma opens settings", keyCode: kVK_ANSI_Comma, key: ",", modifiers: [.command],
                        handled: true, condition: "!document.getElementById('einstellungen-schleier').classList.contains('verborgen')")
        _ = try await web.evaluateJavaScript("document.getElementById('einstellungen-zu').click(); true")
        try await press("Command+F opens search", keyCode: kVK_ANSI_F, key: "f", modifiers: [.command],
                        handled: true, condition: "document.getElementById('such-schleier')")
        try await press("Escape closes search", keyCode: kVK_Escape, key: "\u{1B}", modifiers: [],
                        handled: true, condition: "!document.getElementById('such-schleier')")
        try await press("Command+P opens the print choice", keyCode: kVK_ANSI_P, key: "p", modifiers: [.command],
                        handled: true, condition: "document.getElementById('druck-schleier')")
    }
}

@main
struct MacKeyboardReview {
    @MainActor static func main() {
        guard CommandLine.arguments.count == 2 else { exit(64) }
        let host = KeyboardReview(root: URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true))
        let application = NSApplication.shared
        application.setActivationPolicy(.regular)
        application.delegate = host
        withExtendedLifetime(host) { application.run() }
    }
}
