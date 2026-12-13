import AppKit
import BetaCore
import WebKit

@MainActor
final class ManualQRProbe: NSObject, NSApplicationDelegate {
    let root: URL

    init(root: URL) { self.root = root }

    func applicationDidFinishLaunching(_ notification: Notification) {
        Task {
            do {
                try await verify()
                print("PASS native Mac handbook QR: trusted click, local decode, no external request")
                NSApp.terminate(nil)
            } catch {
                FileHandle.standardError.write(Data("Mac handbook QR probe failed: \(error.localizedDescription)\n".utf8))
                exit(1)
            }
        }
    }

    private func waitFor(_ label: String, _ condition: () async throws -> Bool) async throws {
        let deadline = ProcessInfo.processInfo.systemUptime + 20
        repeat {
            if try await condition() { return }
            try await Task.sleep(nanoseconds: 80_000_000)
        } while ProcessInfo.processInfo.systemUptime < deadline
        throw BetaError("Timed out while waiting for \(label).")
    }

    private func verify() async throws {
        let files = FileManager.default
        guard files.fileExists(atPath: root.appendingPathComponent("kaffee-qr.mga").path),
              !files.fileExists(atPath: root.appendingPathComponent("kaffee-qr.png").path) else {
            throw BetaError("Expected the protected container without a standalone PNG.")
        }
        var external: [URL] = []
        let browser = try ManualBrowser(content: ManualContent(root: root), language: "en", external: { external.append($0) })
        let web = browser.webView
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1200, height: 840),
                              styleMask: [.titled, .closable, .resizable], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = web
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        defer { web.stopLoading(); window.close() }
        try await browser.load()
        try await waitFor("the local handbook and its active window") {
            guard NSApp.isActive, window.isKeyWindow, window.isVisible else { return false }
            return (try? await web.evaluateJavaScript("document.readyState === 'complete' && !!window.Handbuch")) as? Bool == true
        }
        let opened = try await web.evaluateJavaScript("""
            (() => {
              const page = Handbuch.anzeige().findIndex(sheet =>
                sheet.quellId === 'support-with-a-coffee' && sheet.inhalt.includes('kaffee-qr.png'));
              if (page < 0) return false;
              Handbuch.oeffneBuch();
              Handbuch.blaettereZu(page);
              window.manualQrEvents = [];
              for (const type of ['mousedown', 'mouseup', 'click']) {
                document.addEventListener(type, event => {
                  window.manualQrEvents.push({type, trusted:event.isTrusted,
                    hit:event.target.matches?.('img.kaffee-qr') === true});
                }, true);
              }
              return true;
            })()
            """)
        guard opened as? Bool == true else { throw BetaError("The QR handbook page did not open.") }
        var point: [Double] = []
        try await waitFor("the visible, authenticated QR target") {
            point = (try? await web.evaluateJavaScript("""
                (() => {
                  const image = document.querySelector('#seiten img.kaffee-qr');
                  if (!image?.naturalWidth || !image.src.startsWith('data:image/png;base64,') ||
                      image.dataset.qrInteractive !== 'true' ||
                      !document.getElementById('deckel').classList.contains('weg')) return null;
                  const rect = image.getBoundingClientRect();
                  const x = rect.x + rect.width / 2, y = rect.y + rect.height / 2;
                  return document.elementFromPoint(x, y) === image ? [x, y] : null;
                })()
                """)) as? [Double] ?? []
            return point.count == 2
        }
        guard NSApp.isActive, window.isKeyWindow, window.isVisible else {
            throw BetaError("The handbook lost its own active window before the click.")
        }
        let viewPoint = NSPoint(x: point[0], y: web.isFlipped ? point[1] : web.bounds.height - point[1])
        guard web.bounds.contains(viewPoint) else { throw BetaError("The QR point is outside the handbook window.") }
        let location = web.convert(viewPoint, to: nil)
        for (index, type) in [NSEvent.EventType.leftMouseDown, .leftMouseUp].enumerated() {
            guard let event = NSEvent.mouseEvent(with: type, location: location, modifierFlags: [],
                timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: window.windowNumber,
                context: nil, eventNumber: index + 1, clickCount: 1, pressure: index == 0 ? 0.5 : 0) else {
                throw BetaError("Could not create the AppKit mouse event.")
            }
            NSApp.postEvent(event, atStart: false)
            try await Task.sleep(nanoseconds: 60_000_000)
        }
        do {
            try await waitFor("a trusted click and local decode in the handbook") {
                try await web.evaluateJavaScript("""
                    (() => {
                      const dialog = document.querySelector('.magnolie-qr-dialog');
                      return Boolean(window.manualQrEvents.some(event => event.type === 'click' && event.trusted && event.hit) &&
                        dialog?.querySelector('.magnolie-qr-coffee-hint') &&
                        dialog.querySelector('.magnolie-qr-text')?.textContent.trim().length);
                    })()
                    """) as? Bool == true
            }
        } catch {
            let diagnostics = try await web.evaluateJavaScript("""
                JSON.stringify({events:window.manualQrEvents,
                  dialog:!!document.querySelector('.magnolie-qr-dialog'),
                  coffee:!!document.querySelector('.magnolie-qr-coffee-hint')})
                """)
            throw BetaError("\(error.localizedDescription) \(diagnostics as? String ?? "")")
        }
        let localOnly = try await web.evaluateJavaScript("""
            performance.getEntriesByType('resource').every(entry => /^(file|data):/.test(entry.name))
            """)
        guard localOnly as? Bool == true, external.isEmpty else {
            throw BetaError("A nonlocal resource or navigation was observed.")
        }
    }
}

@main
struct ManualQRNativeProbe {
    @MainActor static func main() {
        guard CommandLine.arguments.count == 2 else { exit(64) }
        let probe = ManualQRProbe(root: URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true))
        let application = NSApplication.shared
        application.setActivationPolicy(.regular)
        application.delegate = probe
        withExtendedLifetime(probe) { application.run() }
    }
}
