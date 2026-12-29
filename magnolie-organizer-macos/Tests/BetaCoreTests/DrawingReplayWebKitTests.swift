#if os(macOS)
import AppKit
import WebKit
import XCTest

/// Isolated synthetic Canvas measurements, not an input or package acceptance test.
@MainActor final class DrawingReplayWebKitTests: XCTestCase, WKNavigationDelegate {
    private var ready: XCTestExpectation?

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        ready?.fulfill()
        ready = nil
    }

    func testIsolatedDrawingReplay() async throws {
        let path = try XCTUnwrap(ProcessInfo.processInfo.environment["MACOS_BETA_UI_PATH"])
        let source = URL(fileURLWithPath: path).appendingPathComponent("web/zeichenblatt.js")
        let fixture = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("tests/drawing-replay.js")
        let code = try String(contentsOf: source, encoding: .utf8) + "\n" + String(contentsOf: fixture, encoding: .utf8)
        _ = NSApplication.shared
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let web = WKWebView(frame: NSRect(x: 0, y: 0, width: 540, height: 236), configuration: config)
        defer { web.navigationDelegate = nil; web.stopLoading(); ready = nil }
        let loaded = expectation(description: "Empty synthetic document ready")
        ready = loaded
        web.navigationDelegate = self
        web.loadHTMLString("<!doctype html><meta charset=utf-8><title>Canvas</title>", baseURL: nil)
        await fulfillment(of: [loaded], timeout: 10)
        let finished = expectation(description: "All synthetic drawing cases complete")
        web.callAsyncJavaScript(code, arguments: [:], in: nil, in: .page) { (result: Result<Any, Error>) in
            defer { finished.fulfill() }
            do {
                let value = try result.get()
                let data = try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys, .fragmentsAllowed])
                XCTAssertLessThan(data.count, 4096)
                guard data.count < 4096 else { return }
                print("ISOLATED458 " + String(decoding: data, as: UTF8.self))
            } catch {
                let failure = error as NSError
                let reason = failure.userInfo["WKJavaScriptExceptionMessage"] as? String ?? failure.localizedDescription
                XCTFail("Isolated drawing replay: \(reason.prefix(320))")
            }
        }
        await fulfillment(of: [finished], timeout: 45)
    }
}
#endif
