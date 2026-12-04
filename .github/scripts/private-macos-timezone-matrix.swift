import AppKit
import Foundation
import WebKit

@MainActor final class MatrixHost: NSObject, WKScriptMessageHandler, WKNavigationDelegate {
    private let web: WKWebView
    private let window: NSWindow
    private let script: String
    private let oracle: [String: Any]
    private let output: URL
    private var started = false

    init(script: String, oracle: [String: Any], output: URL) {
        self.script = script
        self.oracle = oracle
        self.output = output
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        configuration.userContentController.addUserScript(WKUserScript(
            source: "window.__MAGNOLIE_BRUECKE__ = 'matrixHost';",
            injectionTime: .atDocumentStart, forMainFrameOnly: true))
        let frame = NSRect(x: 0, y: 0, width: 1200, height: 800)
        web = WKWebView(frame: frame, configuration: configuration)
        window = NSWindow(contentRect: frame, styleMask: [.titled], backing: .buffered, defer: false)
        super.init()
        web.configuration.userContentController.add(self, name: "matrixHost")
        web.navigationDelegate = self
        window.contentView = web
    }

    func run(entry: URL) {
        window.orderFrontRegardless()
        web.loadFileURL(entry, allowingReadAccessTo: entry.deletingLastPathComponent().deletingLastPathComponent())
        DispatchQueue.main.asyncAfter(deadline: .now() + 150) { self.fail("Timed out waiting for packaged WebKit matrix") }
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard !started, message.frameInfo.isMainFrame, let text = message.body as? String,
              let data = text.data(using: .utf8),
              let request = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              request["cmd"] as? String == "bereit" else { return }
        started = true
        web.callAsyncJavaScript(script, arguments: [
            "oracle": oracle,
            "expectedHash": "2e6b1c9da8c9b2a98d8b9c9c6addb4b93b6de37a19e76120361eff245cc87e9c",
        ], in: nil, in: .page) { (result: Result<Any, Error>) in
            do {
                let data = try JSONSerialization.data(withJSONObject: result.get(), options: [.prettyPrinted, .sortedKeys])
                try data.write(to: self.output, options: .atomic)
                exit(0)
            } catch { self.fail(String(describing: error)) }
        }
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        fail("WebKit content process terminated")
    }

    private func fail(_ reason: String) -> Never {
        FileHandle.standardError.write(Data((reason + "\n").utf8))
        exit(1)
    }
}

@main struct RunMatrix {
    @MainActor static func main() throws {
        let args = CommandLine.arguments
        guard args.count == 5 else { exit(64) }
        let entry = URL(fileURLWithPath: args[1])
        let oracleData = try Data(contentsOf: URL(fileURLWithPath: args[3]))
        guard let oracle = try JSONSerialization.jsonObject(with: oracleData) as? [String: Any] else { exit(65) }
        let host = try MatrixHost(script: String(contentsOfFile: args[2], encoding: .utf8), oracle: oracle,
                                  output: URL(fileURLWithPath: args[4]))
        let app = NSApplication.shared
        withExtendedLifetime(host) {
            host.run(entry: entry)
            app.run()
        }
    }
}
