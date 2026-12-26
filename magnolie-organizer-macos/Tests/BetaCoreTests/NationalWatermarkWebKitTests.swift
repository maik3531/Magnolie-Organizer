#if os(macOS)
import AppKit
import WebKit
import XCTest

/// Real WKWebView and the current projection, with a synthetic profile/transport.
/// This is not installed-app, physical printing or full native acceptance.
@MainActor final class NationalWatermarkWebKitTests: XCTestCase, WKScriptMessageHandler {
    private var ready: XCTestExpectation?
    private var commands: [String] = []

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, let raw = message.body as? String,
              let data = raw.data(using: .utf8),
              let request = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let command = request["cmd"] as? String else { return }
        commands.append(command)
        if command == "bereit" { ready?.fulfill(); ready = nil }
    }

    private func javascript(_ source: String, in web: WKWebView) async throws -> Any {
        try await withCheckedThrowingContinuation { continuation in
            var finished = false
            let timeout = DispatchWorkItem {
                guard !finished else { return }; finished = true
                continuation.resume(throwing: NSError(domain: "NationalWatermarkWebKitTests", code: 1,
                    userInfo: [NSLocalizedDescriptionKey: "National watermark matrix exceeded 120 seconds."]))
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 120, execute: timeout)
            // Explicit completion handler avoids the synchronous Void overload
            // selected by some SDKs for an unqualified try-await call.
            web.callAsyncJavaScript(source, arguments: [:], in: nil, in: .page) { (result: Result<Any, Error>) in
                guard !finished else { return }; finished = true; timeout.cancel()
                continuation.resume(with: result)
            }
        }
    }

    func testTwelveNationalMotifsInCurrentWeekProjection() async throws {
        guard let path = ProcessInfo.processInfo.environment["MACOS_BETA_UI_PATH"] else {
            throw XCTSkip("Supply MACOS_BETA_UI_PATH with the current generated projection on a real Mac.")
        }
        _ = NSApplication.shared
        let root = URL(fileURLWithPath: path), entry = root.appendingPathComponent("web/index.html")
        XCTAssertTrue(FileManager.default.fileExists(atPath: entry.path))
        let probeURL = try XCTUnwrap(Bundle.module.url(forResource: "national-watermarks", withExtension: "js", subdirectory: "Fixtures"))
        let probe = try String(contentsOf: probeURL, encoding: .utf8)
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        configuration.userContentController.add(self, name: "nationalWatermarkTest")
        configuration.userContentController.addUserScript(WKUserScript(
            source: "window.__MAGNOLIE_BRUECKE__='nationalWatermarkTest';", injectionTime: .atDocumentStart, forMainFrameOnly: true))
        let frame = NSRect(x: 0, y: 0, width: 1200, height: 850)
        let web = WKWebView(frame: frame, configuration: configuration)
        let window = NSWindow(contentRect: frame, styleMask: .borderless, backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.contentView = web
        let loaded = expectation(description: "Current projected UI reaches the WK message handler")
        ready = loaded
        commands = []
        defer {
            ready = nil
            web.stopLoading()
            configuration.userContentController.removeScriptMessageHandler(forName: "nationalWatermarkTest")
            window.close()
        }
        web.loadFileURL(entry, allowingReadAccessTo: root)
        await fulfillment(of: [loaded], timeout: 30)
        let value = try await javascript(probe + "\nawait document.fonts.ready; return await window.MacNationalWatermarkProbe(true);", in: web)
        let result = try XCTUnwrap(value as? [String: Any])
        XCTAssertEqual(result["countries"] as? Int, 12)
        XCTAssertEqual(result["cases"] as? Int, 102)
        XCTAssertEqual(result["festiveCases"] as? Int, 20)
        XCTAssertEqual(result["geometry"] as? Bool, true)
        XCTAssertGreaterThanOrEqual(result["measuredCases"] as? Int ?? 0, 12)
        XCTAssertFalse(commands.contains("feiertage"))
        XCTAssertFalse(commands.contains { $0.contains("tray_darstellung_test") })
    }
}
#endif
