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
    private let mapOnly: Bool
    private var web: WKWebView!
    private var window: NSWindow!
    private var started = false
    private var mapRequests: [Result<CommunicationLaunchPolicy.Target, Error>] = []

    init(root: URL, mapOnly: Bool) {
        self.root = root
        self.mapOnly = mapOnly
    }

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
        guard let raw = message.body as? String,
              let request = try? Request(raw) else { return }
        if mapOnly && request.command == .karte {
            mapRequests.append(Result {
                try CommunicationLaunchPolicy.target(command: request.command.rawValue, fields: request.fields)
            })
        }
        // Acknowledge fixture saves in memory only. Do not start system actions.
        guard request.command == .speichern, let identifier = request.fields["id"],
              let data = try? JSONSerialization.data(withJSONObject: ["id": identifier, "ok": true]) else { return }
        let reply = String(decoding: data, as: UTF8.self)
        web.evaluateJavaScript("MacBeta.receive('gespeichert', \(reply)); true", completionHandler: nil)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard !started else { return }
        started = true
        Task {
            do {
                if mapOnly {
                    try await verifyPostalAddresses()
                    print("PASS native Mac Organizer address reproduction")
                } else {
                    try await verify()
                    print("PASS native Mac organizer keyboard review")
                }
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

    private func click(_ label: String, selector: String) async throws {
        let query = String(decoding: try JSONEncoder().encode(selector), as: UTF8.self)
        let target = """
            (() => {
                const element = document.querySelector(\(query));
                if (!element) return null;
                element.scrollIntoView({block:'nearest',behavior:'instant'});
                const rect = element.getBoundingClientRect();
                const x = rect.x + rect.width / 2, y = rect.y + rect.height / 2;
                return element.contains(document.elementFromPoint(x,y)) ? [x,y] : null;
            })()
            """
        try await waitFor(label, target)
        guard NSApp.isActive, window.isKeyWindow,
              let point = try await web.evaluateJavaScript(target) as? [Double], point.count == 2 else {
            throw ReviewFailure("No active window/hit target for \(label)")
        }
        let whereInView = NSPoint(x: point[0], y: web.isFlipped ? point[1] : web.bounds.height - point[1])
        let location = web.convert(whereInView, to: nil)
        for (index, type) in [NSEvent.EventType.leftMouseDown, .leftMouseUp].enumerated() {
            guard let event = NSEvent.mouseEvent(with: type, location: location, modifierFlags: [],
                timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: window.windowNumber,
                context: nil, eventNumber: index + 1, clickCount: 1, pressure: index == 0 ? 0.5 : 0) else {
                throw ReviewFailure("Could not create \(label) mouse event")
            }
            NSApp.postEvent(event, atStart: false)
            try await Task.sleep(nanoseconds: 80_000_000)
        }
    }

    private func verifyPostalAddresses() async throws {
        try await waitFor("organizer initialization", "window.App && window.MacBeta && window.OrganizerTest")
        _ = try await web.evaluateJavaScript("""
            MacBeta.receive('init', {daten:{
                einstellungen:{allgemein:{handbuchHinweisGezeigt:true},
                    adressen:{karte:true, route:false, karten:'auto'}},
                kontakte:[{id:'map-fixture', vorname:'Synthetic', nachname:'Address', anschriften:[
                    {strasse:'Fixture Street 42',plz:'00000',ort:'Sample City',land:'Germany',typen:['WORK']},
                    {strasse:'Fixture House\\nSecond Line',land:'Germany',typen:['HOME']}
                ]}]}, neu:false, echterErststart:false, gesperrt:false, kennwort:false,
                regional:{language:'en',timeZone:'UTC'}});
            OrganizerTest.oeffneBuch();
            const contacts = OrganizerTest.zustand().adressen;
            contacts.auswahlId = 'map-fixture';
            contacts.modus = 'ansehen';
            OrganizerTest.wechsel('adressen');
            window.reviewMapClicks = [];
            document.addEventListener('click', event => {
                const choice = event.target.closest('[data-karten-ziel]');
                if (choice && event.isTrusted) window.reviewMapClicks.push(choice.dataset.kartenZiel);
            }, true);
            true
            """)
        try await waitFor("open contact book", "document.querySelector('#buch.offen #deckel.weg')")
        for index in 0..<2 {
            try await click("Map button", selector: ".k-wege button[title='Show this address on the map']")
            try await click("address row \(index)", selector: "[data-karten-ziel='kontakt:\(index)']")
            try await waitFor("trusted address selection", "window.reviewMapClicks[\(index)] === 'kontakt:\(index)'")
            let deadline = ProcessInfo.processInfo.systemUptime + 8
            while mapRequests.count <= index && ProcessInfo.processInfo.systemUptime < deadline {
                try await Task.sleep(nanoseconds: 80_000_000)
            }
            guard mapRequests.count == index + 1 else { throw ReviewFailure("The address did not reach the native request policy") }
        }
        let structured = try mapRequests[0].get()
        let query = URLComponents(url: structured.url, resolvingAgainstBaseURL: false)?.queryItems
        guard structured.service == "apple-maps", structured.url.host == "maps.apple.com",
              query?.first(where: { $0.name == "q" })?.value == "Fixture Street 42, 00000 Sample City, Germany" else {
            throw ReviewFailure("The structured address did not produce the expected native Maps target")
        }
        print("PASS structured address produces the Apple Maps target")
        guard case let .failure(error) = mapRequests[1], error.localizedDescription == "Invalid communication text." else {
            throw ReviewFailure("Could not reproduce rejection of the formatted multiline address")
        }
        print("REPRODUCED formatted multiline address is rejected by the native Mac map policy")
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
        let args = CommandLine.arguments
        guard args.count == 2 || (args.count == 3 && args[2] == "--map-only") else { exit(64) }
        let host = KeyboardReview(root: URL(fileURLWithPath: args[1], isDirectory: true), mapOnly: args.count == 3)
        let application = NSApplication.shared
        application.setActivationPolicy(.regular)
        application.delegate = host
        withExtendedLifetime(host) { application.run() }
    }
}
