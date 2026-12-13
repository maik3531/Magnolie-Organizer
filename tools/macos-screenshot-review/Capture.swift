import AppKit
import Foundation
import WebKit

struct CaptureError: Error, CustomStringConvertible {
    let description: String
    init(_ description: String) { self.description = description }
}

struct ViewEntry: Codable {
    let id: String
    let title: String
}

struct CaptureEntry: Codable {
    let file: String
    let view: ViewEntry
    let mode: String
    let includesWindowFrame: Bool
    let scrollOffset: Int
    let pixelWidth: Int
    let pixelHeight: Int
}

@MainActor
final class CaptureHost: NSObject, NSApplicationDelegate, NSWindowDelegate, WKNavigationDelegate, WKScriptMessageHandler {
    let ui: URL
    let output: URL
    let demo: String
    let drawingOnly: Bool
    let motifsOnly: Bool
    var window: NSWindow!
    var web: WKWebView!
    var entries: [CaptureEntry] = []
    var started = false
    var enteredFullScreen = false

    init(ui: URL, output: URL, demo: String, drawingOnly: Bool, motifsOnly: Bool) {
        self.ui = ui
        self.output = output
        self.demo = demo
        self.drawingOnly = drawingOnly
        self.motifsOnly = motifsOnly
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        let bridge = configuration.userContentController
        let entry = ui.appendingPathComponent("web/index.html")
        do { try ProtectedCoffeeQR.install(in: bridge, entry: entry) }
        catch {
            FileHandle.standardError.write(Data("Bundled QR setup failed: \(error)\n".utf8))
            exit(1)
        }
        bridge.add(self, name: "captureReview")
        bridge.addUserScript(WKUserScript(
            source: "window.__MAGNOLIE_BRUECKE__ = 'captureReview';",
            injectionTime: .atDocumentStart, forMainFrameOnly: true))
        web = WKWebView(frame: .zero, configuration: configuration)
        web.navigationDelegate = self
        window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1200, height: 850),
                          styleMask: [.titled, .closable, .resizable], backing: .buffered, defer: false)
        window.title = "Magnolie Organizer macOS Beta"
        window.collectionBehavior.insert(.fullScreenPrimary)
        window.delegate = self
        window.contentView = web
        window.center()
        window.makeKeyAndOrderFront(nil)
        web.loadFileURL(entry, allowingReadAccessTo: ui)
        NSApp.activate(ignoringOtherApps: true)
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        // Only a canned read result. No system data, persistence or account operations.
        guard let raw = message.body as? String,
              let request = try? JSONSerialization.jsonObject(with: Data(raw.utf8)) as? [String: Any],
              request["cmd"] as? String == "eds_status",
              let requestID = request["requestId"] as? String,
              let encoded = try? JSONEncoder().encode(requestID) else { return }
        let id = String(decoding: encoded, as: UTF8.self)
        web.evaluateJavaScript("""
          window.MacBeta.receive('edsStatus', {requestId: \(id), verfuegbar: true,
            permissions: {events: 'authorized', reminders: 'not_determined', contacts: 'authorized'},
            kalender: [{uid: 'demo-calendar', name: 'Werkstattkalender (Beispiel)', art: 'events', systemSyncFields: true}],
            adressbuecher: [{uid: 'demo-contacts', name: 'Beispielkontakte', art: 'contacts', systemSyncFields: true}],
            systemAccountSyncImplemented: true}); true
          """, completionHandler: nil)
    }

    func windowDidEnterFullScreen(_ notification: Notification) {
        enteredFullScreen = true
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigation: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        decisionHandler(navigation.request.url?.isFileURL == true ? .allow : .cancel)
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        guard !started else { return }
        started = true
        Task {
            do {
                try await captureAll()
                let encoder = JSONEncoder()
                encoder.outputFormatting = [.prettyPrinted, .sortedKeys]
                try encoder.encode(entries).write(to: output.appendingPathComponent("Aufnahmen.json"))
                print("Captured \(entries.count) Mac WebKit images.")
                NSApp.terminate(nil)
            } catch {
                FileHandle.standardError.write(Data("Mac capture failed: \(error)\n".utf8))
                exit(1)
            }
        }
    }

    func evaluate(_ source: String) async throws -> Any? {
        try await web.evaluateJavaScript(source)
    }

    func waitUntil(_ condition: String) async throws {
        for _ in 0..<90 {
            if try await evaluate("Boolean(\(condition))") as? Bool == true { return }
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        throw CaptureError("View did not become ready: \(condition)")
    }

    func list(_ source: String) async throws -> [ViewEntry] {
        guard let json = try await evaluate("JSON.stringify(\(source))") as? String else {
            throw CaptureError("No visible view list")
        }
        let result = try JSONDecoder().decode([ViewEntry].self, from: Data(json.utf8))
        guard !result.isEmpty, Set(result.map(\.id)).count == result.count,
              result.allSatisfy({ $0.id.range(of: "^[a-z0-9-]+$", options: .regularExpression) != nil }) else {
            throw CaptureError("Incomplete or unexpected view list: \(result)")
        }
        return result
    }

    func captureAll() async throws {
        try await waitUntil("window.App && window.OrganizerTest && window.MagnolieI18n && window.MacBeta")
        _ = try await evaluate(demo)
        try await waitUntil("document.querySelectorAll('.registerknopf').length === 8")
        _ = try await evaluate("document.getElementById('deckel').click(); true")
        try await waitUntil("document.querySelector('#buch.offen #deckel.weg') !== null")
        _ = try await evaluate("""
          const reviewNotice = document.getElementById('macos-beta-capabilities');
          if (reviewNotice) reviewNotice.style.setProperty('display', 'none', 'important');
          true
          """)
        let tabs = try await list("""
          [...document.querySelectorAll('.registerknopf')].map(button => ({
            id: button.dataset.fokus.split(':').at(-1), title: button.title
          }))
          """)
        try await captureViews(tabs: tabs, fullscreen: false)
        window.toggleFullScreen(nil)
        for _ in 0..<90 {
            if enteredFullScreen { break }
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        guard enteredFullScreen, window.styleMask.contains(.fullScreen) else {
            throw CaptureError("macOS did not finish entering full screen")
        }
        try await captureViews(tabs: tabs, fullscreen: true)
    }

    func captureViews(tabs: [ViewEntry], fullscreen: Bool) async throws {
        if motifsOnly {
            try await captureMotifs(fullscreen: fullscreen)
            return
        }
        let visibleSamples = [
            "kalender": "Werkstattbesprechung", "aufgaben": "Materialliste ergänzen",
            "adressen": "Aster", "notizen": "Projektideen", "jahrestage": "Gründung der Werkstatt",
            "custom": "Werkstattskizze"
        ]
        for (index, tab) in tabs.enumerated() {
            if drawingOnly && tab.id != "custom" { continue }
            _ = try await evaluate("document.querySelector('.registerknopf[data-fokus=\"register:\(tab.id)\"]').click(); true")
            try await waitUntil("document.querySelector('.registerknopf[data-fokus=\"register:\(tab.id)\"]')?.getAttribute('aria-current') === 'page' && !document.querySelector('#seiten').matches('.blaettern-vor,.blaettern-zurueck')")
            try await waitUntil("!document.querySelector('#seiten progress,#seiten .planer-raster[aria-busy=\"true\"]')")
            if let sample = visibleSamples[tab.id] {
                try await waitUntil("document.querySelector('#seiten').textContent.includes('\(sample)')")
            }
            if tab.id == "gesundheit" {
                try await waitUntil("[...document.querySelectorAll('#seiten input.gesundheit-zellenfeld')].some(input => input.value === '119')")
            } else if tab.id == "custom" {
                try await waitUntil("""
                  (() => {
                    const canvas = document.querySelector('canvas.custom-zeichenblatt');
                    if (!canvas || canvas.clientWidth < 100) return false;
                    const paper = canvas.getBoundingClientRect();
                    const viewport = canvas.parentElement.getBoundingClientRect();
                    if (paper.left < viewport.left - 2 || paper.right > viewport.right + 2 ||
                        paper.top < viewport.top - 2 || paper.bottom > viewport.bottom + 2) return false;
                    const pixels = canvas.getContext('2d').getImageData(0, 0, canvas.width, canvas.height).data;
                    return pixels.some((channel, index) => index % 4 === 3 && channel !== 0);
                  })()
                  """)
                try await Task.sleep(nanoseconds: 650_000_000)
            }
            try await capture(folder: "01_Reiter", index: index + 1, entry: tab, page: 1, offset: 0, fullscreen: fullscreen)
        }
        if drawingOnly { return }
        _ = try await evaluate("window.OrganizerTest.oeffneEinstellungen(); true")
        try await waitUntil("document.querySelectorAll('[id^=\"einst-tab-\"]').length >= 13")
        let settings = try await list("""
          [...document.querySelectorAll('[id^="einst-tab-"]')].map(button => ({
            id: button.id.slice('einst-tab-'.length), title: button.textContent.trim()
          }))
          """)
        for (index, entry) in settings.enumerated() {
            guard ["sync", "adressen", "erinnerung", "ueber"].contains(entry.id) else { continue }
            let panel = "document.getElementById('einst-seite-\(entry.id)')"
            _ = try await evaluate("document.getElementById('einst-tab-\(entry.id)').click(); true")
            try await waitUntil("\(panel)?.clientHeight > 0 && document.getElementById('einst-tab-\(entry.id)').getAttribute('aria-selected') === 'true'")
            _ = try await evaluate("\(panel).querySelectorAll('details').forEach(section => section.open = true); true")
            if entry.id == "sync" {
                try await waitUntil("document.querySelector('#macos-system-calendars')?.textContent.includes('Werkstattkalender') && document.querySelector('#dav-konto-art')")
            } else if entry.id == "ueber" {
                try await waitUntil("document.querySelector('img.kaffee-qr')?.naturalWidth > 0")
                _ = try await evaluate("document.querySelector('img.kaffee-qr').click(); true")
                try await waitUntil("document.querySelector('.magnolie-qr-dialog .magnolie-qr-coffee-hint')")
                _ = try await evaluate("document.querySelector('.magnolie-qr-dialog button').click(); true")
            }
            try await Task.sleep(nanoseconds: 160_000_000)
            guard let dimensions = try await evaluate("[\(panel).clientHeight, \(panel).scrollHeight]") as? [Int],
                  dimensions.count == 2, dimensions[0] > 0 else {
                throw CaptureError("Missing settings geometry: \(entry.id)")
            }
            let lastOffset = max(0, dimensions[1] - dimensions[0])
            let step = max(1, dimensions[0] - 88)
            var offsets = Array(stride(from: 0, to: lastOffset, by: step))
            offsets.append(lastOffset)
            for (page, offset) in offsets.enumerated() {
                _ = try await evaluate("\(panel).scrollTop = \(offset); true")
                try await capture(folder: "02_Einstellungen", index: index + 1, entry: entry, page: page + 1,
                                  offset: offset, fullscreen: fullscreen)
            }
        }
        _ = try await evaluate("document.getElementById('einstellungen-zu').click(); true")
        try await waitUntil("document.getElementById('einstellungen-schleier').classList.contains('verborgen')")
    }

    func captureMotifs(fullscreen: Bool) async throws {
        _ = try await evaluate("""
          (() => {
            OrganizerTest.oeffneEinstellungen();
            document.getElementById('einst-tab-ort').click();
            const calendarCountry = document.getElementById('ort-land');
            calendarCountry.value = 'DE';
            calendarCountry.dispatchEvent(new Event('change', {bubbles:true}));
            document.getElementById('einstellungen-zu').click();
            return true;
          })()
          """)
        try await waitUntil("OrganizerTest.daten().einstellungen.ort.motivLand === 'DE' && document.getElementById('einstellungen-schleier').classList.contains('verborgen')")
        let weeks = [
            ("weihnachten", "Weihnachten", [("2026-12-24", "santa"), ("2026-12-25", "christmas-tree"), ("2026-12-26", "christmas-tree")]),
            ("fasching", "Fasching", [("2028-02-28", "carnival-streamers"), ("2028-02-29", "carnival-mask"), ("2028-03-01", "carnival-streamers")]),
            ("totensonntag", "Totensonntag", [("2026-11-22", "memorial-gravestone")]),
            ("advent", "Erster Advent", [("2026-11-29", "advent")])
        ]
        for (index, (id, title, days)) in weeks.enumerated() {
            _ = try await evaluate("""
              Object.assign(OrganizerTest.zustand().kalender, {ansicht:'week', tag:'\(days[0].0)'});
              OrganizerTest.wechsel('aufgaben').then(() => OrganizerTest.wechsel('kalender'));
              true
              """)
            for (day, motif) in days {
                try await waitUntil("""
                  (() => {
                    const svg = document.querySelector('.wo-tag[data-appearance-date="\(day)"] [data-appearance-watermark="\(motif)"]');
                    if (!svg || document.querySelector('#seiten').matches('.blaettern-vor,.blaettern-zurueck')) return false;
                    const box = svg.getBoundingClientRect(), style = getComputedStyle(svg);
                    return box.width > 0 && box.height > 0 && box.top >= 0 && box.bottom <= innerHeight &&
                           style.visibility === 'visible' && Number(style.opacity) > 0;
                  })()
                  """)
            }
            try await capture(folder: "03_Festtagsmotive", index: index + 1,
                              entry: ViewEntry(id: id, title: title), page: 1, offset: 0, fullscreen: fullscreen)
        }
    }

    func capture(folder: String, index: Int, entry: ViewEntry, page: Int, offset: Int, fullscreen: Bool) async throws {
        try await Task.sleep(nanoseconds: 160_000_000)
        let mode = fullscreen ? "Vollbild" : "Fenster"
        let folder = mode + "/" + folder
        let directory = output.appendingPathComponent(folder)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: true)
        let filename = String(format: "%02d", index) + "_" + entry.id + String(format: "_%02d.png", page)
        let file = directory.appendingPathComponent(filename)
        if !fullscreen {
            let process = Process()
            process.executableURL = URL(fileURLWithPath: "/usr/sbin/screencapture")
            process.arguments = ["-x", "-o", "-l", String(window.windowNumber), file.path]
            process.standardOutput = FileHandle.nullDevice
            process.standardError = FileHandle.nullDevice
            try process.run()
            process.waitUntilExit()
            if process.terminationStatus == 0, let data = try? Data(contentsOf: file), data.count >= 20_000,
               let bitmap = NSBitmapImageRep(data: data), bitmap.pixelsWide >= 850, bitmap.pixelsHigh >= 600 {
                record(folder: folder, filename: filename, entry: entry, mode: mode,
                       hasFrame: true, offset: offset, bitmap: bitmap)
                return
            }
        }
        let configuration = WKSnapshotConfiguration()
        configuration.rect = web.bounds
        configuration.afterScreenUpdates = true
        configuration.snapshotWidth = NSNumber(value: fullscreen ? 1440 : 1200)
        let image: NSImage = try await withCheckedThrowingContinuation { continuation in
            web.takeSnapshot(with: configuration) { image, error in
                if let image { continuation.resume(returning: image) }
                else { continuation.resume(throwing: error ?? CaptureError("WebKit returned no image")) }
            }
        }
        guard let tiff = image.tiffRepresentation, let bitmap = NSBitmapImageRep(data: tiff),
              let png = bitmap.representation(using: .png, properties: [:]),
              bitmap.pixelsWide >= 1000, bitmap.pixelsHigh >= 600, png.count >= 20_000 else {
            throw CaptureError("Incomplete image: \(entry.id)")
        }
        try png.write(to: file)
        record(folder: folder, filename: filename, entry: entry, mode: mode,
               hasFrame: false, offset: offset, bitmap: bitmap)
    }

    func record(folder: String, filename: String, entry: ViewEntry, mode: String, hasFrame: Bool, offset: Int, bitmap: NSBitmapImageRep) {
        entries.append(CaptureEntry(file: folder + "/" + filename, view: entry, mode: mode,
                                    includesWindowFrame: hasFrame, scrollOffset: offset,
                                    pixelWidth: bitmap.pixelsWide, pixelHeight: bitmap.pixelsHigh))
        print("Captured \(folder)/\(filename)")
    }
}

@main
struct MacCaptureReview {
    @MainActor static func main() {
        guard CommandLine.arguments.count == 4 || CommandLine.arguments.count == 5,
              let demo = try? String(contentsOfFile: CommandLine.arguments[3], encoding: .utf8) else { exit(64) }
        let host = CaptureHost(ui: URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true),
                               output: URL(fileURLWithPath: CommandLine.arguments[2], isDirectory: true),
                                demo: demo, drawingOnly: CommandLine.arguments.last == "--drawing-only",
                                motifsOnly: CommandLine.arguments.last == "--motifs-only")
        let app = NSApplication.shared
        app.setActivationPolicy(.regular)
        app.delegate = host
        withExtendedLifetime(host) { app.run() }
    }
}
