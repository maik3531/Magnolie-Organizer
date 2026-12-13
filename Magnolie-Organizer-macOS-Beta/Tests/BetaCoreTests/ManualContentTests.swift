import Foundation
import XCTest
@testable import BetaCore

final class ManualContentTests: XCTestCase {
    func testManualPathsAndCommandAreNarrow() throws {
        let root = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: true)
        defer { try? FileManager.default.removeItem(at: root) }
        try Data("<html></html>".utf8).write(to: root.appendingPathComponent("index.html"))
        let versionFile = root.appendingPathComponent("version.json")
        XCTAssertThrowsError(try ManualContent(root: root))
        try Data(#"{"version":"2.0.30"}"#.utf8).write(to: versionFile)
        let manual = try ManualContent(root: root)
        XCTAssertEqual(manual.version, "2.0.30")
        XCTAssertTrue(manual.permits(try manual.entry(fragment: "calendar")))
        for value in ["../organizer.json", "%2e%2e", "javascript:alert(1)", "de?x=y"] { XCTAssertThrowsError(try manual.entry(fragment: value)) }
        XCTAssertFalse(manual.permits(root.appendingPathComponent("../organizer.json")))
        XCTAssertFalse(manual.permits(URL(string: "https://example.invalid/index.html")!))
        XCTAssertFalse(manual.permits(URL(string: try manual.entry().absoluteString + "?lang=../de")!))
        XCTAssertTrue(ManualContent.external(URL(string: "https://example.invalid/help")!, userInitiated: true))
        XCTAssertFalse(ManualContent.external(URL(string: "https://example.invalid/help")!, userInitiated: false))
        XCTAssertFalse(ManualContent.external(URL(string: "file:///etc/passwd")!, userInitiated: true))
        XCTAssertNoThrow(try Request(#"{"cmd":"handbuch_oeffnen"}"#))
        XCTAssertThrowsError(try Request(#"{"cmd":"handbuch_oeffnen","pfad":"/etc/passwd"}"#))
        XCTAssertThrowsError(try Request(#"{"cmd":"handbuch_oeffnen","sprache":"de;alert(1)"}"#))
        try Data(#"{"version":"2.0.31"}"#.utf8).write(to: versionFile)
        XCTAssertEqual(try ManualContent(root: root).version, "2.0.31")
        for invalid in [#"{"version":"2.0.31-beta.1"}"#, #"{"version":"2.0.31\n"}"#, #"{"version":31}"#, "{}"] {
            try Data(invalid.utf8).write(to: versionFile)
            XCTAssertThrowsError(try ManualContent(root: root))
        }
    }
}

#if os(macOS)
import AppKit
import WebKit

@MainActor final class ManualWebKitTests: XCTestCase {
    func testProtectedCoffeeQRDecodesInNativeManualWindow() async throws {
        guard let path = ProcessInfo.processInfo.environment["MACOS_BETA_UI_PATH"] else {
            throw XCTSkip("Supply the generated bundled UI on a real Mac.")
        }
        let application = NSApplication.shared
        application.setActivationPolicy(.regular)
        let content = try ManualContent(root: URL(fileURLWithPath: path).appendingPathComponent("manual"))
        XCTAssertTrue(FileManager.default.fileExists(atPath: content.root.appendingPathComponent("kaffee-qr.mga").path))
        XCTAssertFalse(FileManager.default.fileExists(atPath: content.root.appendingPathComponent("kaffee-qr.png").path))
        var external: [URL] = []
        let browser = try ManualBrowser(content: content, language: "en", external: { external.append($0) })
        let web = browser.webView
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1200, height: 840),
                              styleMask: [.titled, .closable, .resizable], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = web
        window.makeKeyAndOrderFront(nil)
        application.activate(ignoringOtherApps: true)
        defer { web.stopLoading(); window.close() }
        try await browser.load()

        var ready = false
        for _ in 0..<200 {
            if (try? await web.evaluateJavaScript("document.readyState === 'complete' && !!window.Handbuch")) as? Bool == true {
                ready = true
                break
            }
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        XCTAssertTrue(ready, "The native handbook must initialize before opening the QR page")
        guard ready else { return }
        let opened = try await web.evaluateJavaScript("""
            (() => {
              const page = Handbuch.anzeige().findIndex(sheet =>
                sheet.quellId === 'support-with-a-coffee' && sheet.inhalt.includes('kaffee-qr.png'));
              if (page < 0) return false;
              Handbuch.oeffneBuch();
              Handbuch.blaettereZu(page);
              return true;
            })()
            """)
        XCTAssertEqual(opened as? Bool, true)
        var point: [Double]?
        for _ in 0..<100 {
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
                """)) as? [Double]
            if point?.count == 2 { break }
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        guard let point, point.count == 2 else {
            XCTFail("The authenticated image must be visible and hit-testable in the native window")
            return
        }
        _ = try await web.evaluateJavaScript("""
            window.manualQrEvents = [];
            for (const type of ['mousedown', 'mouseup', 'click']) {
              document.addEventListener(type, event => {
                window.manualQrEvents.push({type, trusted:event.isTrusted,
                  hit:event.target.matches?.('img.kaffee-qr') === true});
              }, true);
            }
            true
            """)
        window.makeKeyAndOrderFront(nil)
        _ = window.makeFirstResponder(web)
        let viewPoint = NSPoint(x: point[0], y: web.isFlipped ? point[1] : web.bounds.height - point[1])
        let location = web.convert(viewPoint, to: nil)
        for (index, type) in [NSEvent.EventType.leftMouseDown, .leftMouseUp].enumerated() {
            let event = try XCTUnwrap(NSEvent.mouseEvent(with: type, location: location, modifierFlags: [],
                timestamp: ProcessInfo.processInfo.systemUptime, windowNumber: window.windowNumber,
                context: nil, eventNumber: index + 1, clickCount: 1, pressure: type == .leftMouseDown ? 1 : 0))
            application.sendEvent(event)
            try await Task.sleep(nanoseconds: 60_000_000)
        }
        var decoded = false
        for _ in 0..<100 {
            if (try? await web.evaluateJavaScript("""
                (() => {
                  const dialog = document.querySelector('.magnolie-qr-dialog');
                  return Boolean(dialog?.querySelector('.magnolie-qr-coffee-hint') &&
                    dialog.querySelector('.magnolie-qr-text')?.textContent.trim().length);
                })()
                """)) as? Bool == true {
                decoded = true
                break
            }
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        let diagnostics = try await web.evaluateJavaScript("""
            JSON.stringify({events:window.manualQrEvents,
              dialog:!!document.querySelector('.magnolie-qr-dialog'),
              coffee:!!document.querySelector('.magnolie-qr-coffee-hint')})
            """)
        let clicked = try await web.evaluateJavaScript(
            "window.manualQrEvents.some(event => event.type === 'click' && event.trusted && event.hit)")
        XCTAssertEqual(clicked as? Bool, true,
                       "Trusted AppKit input must reach the QR image (key window: \(window.isKeyWindow)): \(diagnostics as? String ?? "")")
        XCTAssertTrue(decoded, "A native window click must decode the protected image without handing it to a browser")
        let localOnly = try await web.evaluateJavaScript("""
            performance.getEntriesByType('resource').every(entry => /^(file|data):/.test(entry.name))
            """)
        XCTAssertEqual(localOnly as? Bool, true)
        XCTAssertTrue(external.isEmpty)
    }

    func testBundledCanonicalManualLoadsSearchesAndHasNoNativeBridge() async throws {
        guard let path = ProcessInfo.processInfo.environment["MACOS_BETA_UI_PATH"] else { throw XCTSkip("Supply the generated bundled UI on a real Mac.") }
        _ = NSApplication.shared
        let content = try ManualContent(root: URL(fileURLWithPath: path).appendingPathComponent("manual"))
        var external: [URL] = []
        let browser = try ManualBrowser(content: content, language: "en", external: { external.append($0) })
        XCTAssertThrowsError(try ManualBrowser(content: content, language: "../de", external: { _ in }))
        let web = browser.webView
        defer { web.stopLoading() }
        XCTAssertFalse(web.configuration.websiteDataStore.isPersistent)
        try await browser.load()
        var loaded = false
        for _ in 0..<200 {
            if let ready = try? await web.evaluateJavaScript("!!document.getElementById('knopf-suche') && !!window.HANDBUCH_SEITEN && document.readyState === 'complete'"), ready as? Bool == true { loaded = true; break }
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        XCTAssertTrue(loaded, "Actual bundled handbook scripts must initialize")
        guard loaded else { return }
        let language = try await web.evaluateJavaScript("document.documentElement.lang")
        XCTAssertEqual(language as? String, "en")
        let bridges = try await web.evaluateJavaScript("typeof window.MacBeta + ':' + typeof window.TabletNative + ':' + typeof window.webkit?.messageHandlers?.bruecke")
        XCTAssertEqual(bridges as? String, "undefined:undefined:undefined")
        let found = try await web.evaluateJavaScript("""
            document.getElementById('knopf-suche').click();
            const field = document.getElementById('handbuch-suchfeld');
            field.value = 'calendar'; field.dispatchEvent(new Event('input', {bubbles:true}));
            document.querySelectorAll('.handbuch-suchtreffer').length;
            """)
        XCTAssertGreaterThan(found as? Int ?? 0, 0)
        let selected = try await web.evaluateJavaScript("document.querySelector('.handbuch-suchtreffer').click(); document.getElementById('handbuch-suche').hidden")
        XCTAssertEqual(selected as? Bool, true)
        XCTAssertTrue(content.permits(try XCTUnwrap(web.url)))
        // Use the explicit completion overload, as in WebKitTests: some SDKs
        // otherwise select the default-handler Void method even with try/await.
        let blocked: Any = try await withCheckedThrowingContinuation { continuation in
            web.callAsyncJavaScript("""
                return await new Promise(resolve => {
                  const script = document.createElement('script');
                  script.src = 'https://example.invalid/forbidden-native-bridge.js';
                  script.onload = () => resolve(false); script.onerror = () => resolve(true);
                  document.head.append(script); setTimeout(() => resolve(false), 3000);
                });
                """, arguments: [:], in: nil, in: .page) { result in
                    continuation.resume(with: result)
                }
        }
        XCTAssertEqual(blocked as? Bool, true, "External script must be blocked")
        _ = try await web.evaluateJavaScript("const link = document.createElement('a'); link.href='https://example.invalid/programmatic'; document.body.append(link); link.click();")
        try await Task.sleep(nanoseconds: 100_000_000)
        XCTAssertTrue(external.isEmpty, "No programmatic external browsing")
    }
}
#endif
