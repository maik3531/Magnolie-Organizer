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

    func testEdgeDimensions() async throws { try await measure("EDGE458") }
    func testProjectedReplay() async throws { try await measure("PROJECT458") }

    private func measure(_ label: String) async throws {
        let path = try XCTUnwrap(ProcessInfo.processInfo.environment["MACOS_BETA_UI_PATH"])
        let scripts = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("tests")
        let source = URL(fileURLWithPath: path).appendingPathComponent("web/zeichenblatt.js")
        let reference = try String(contentsOf: scripts.appendingPathComponent("reference.js"), encoding: .utf8)
        let renderer = try String(contentsOf: source, encoding: .utf8)
        let name = label == "EDGE458" ? "drawing-edge.js" : "drawing-replay.js"
        let fixture = try String(contentsOf: scripts.appendingPathComponent(name), encoding: .utf8)
        let code = reference + "\nwindow.Reference458 = window.MagnolieZeichnen;\n" + renderer + "\n" + fixture
        _ = NSApplication.shared
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        let web = WKWebView(frame: NSRect(x: 0, y: 0, width: 540, height: 236), configuration: config)
        let host = NSWindow(contentRect: NSRect(x: 80, y: 80, width: 540, height: 300),
                            styleMask: [.titled], backing: .buffered, defer: false)
        host.isReleasedWhenClosed = false
        host.contentView = web
        host.orderFrontRegardless()
        defer {
            web.navigationDelegate = nil
            web.stopLoading()
            ready = nil
            host.orderOut(nil)
            host.close()
        }
        XCTAssertTrue(host.isVisible && web.window === host && !web.isHiddenOrHasHiddenAncestor)
        let loaded = expectation(description: "Empty synthetic document ready")
        ready = loaded
        web.navigationDelegate = self
        web.loadHTMLString("<!doctype html><meta charset=utf-8><title>Canvas</title>", baseURL: nil)
        await fulfillment(of: [loaded], timeout: 10)
        let finished = expectation(description: "All synthetic drawing cases complete")
        web.callAsyncJavaScript(code, arguments: [:], in: nil, in: .page) { (result: Result<Any, Error>) in
            defer { finished.fulfill() }
            do {
                let summary = try XCTUnwrap(result.get() as? [String: Any])
                if label == "EDGE458" {
                    XCTAssertEqual(summary["passed"] as? Bool, true)
                    let cases = try XCTUnwrap(summary["cases"] as? [[String: Any]])
                    let sizes = [(1,1),(1,17),(19,1),(300,150),(540,236),(540,236)]
                    XCTAssertEqual(cases.count, sizes.count)
                    for (i, row) in cases.prefix(sizes.count).enumerated() {
                        let (w,h) = sizes[i]
                        XCTAssertEqual(row["width"] as? Int, w)
                        XCTAssertEqual(row["height"] as? Int, h)
                        XCTAssertEqual(row["marker"] as? Bool, i == 5)
                        XCTAssertEqual(row["comparisons"] as? Int, 3)
                        XCTAssertEqual(row["channelsPerComparison"] as? Int, w*h*4)
                    }
                    let data = try JSONSerialization.data(withJSONObject: summary, options: [.sortedKeys])
                    guard data.count < 4096 else { return XCTFail("Edge receipt too large") }
                    FileHandle.standardOutput.write(Data(("EDGE458 " + String(decoding: data, as: UTF8.self) + "\n").utf8))
                    return
                }
                XCTAssertEqual(summary["width"] as? Int, 540)
                XCTAssertEqual(summary["height"] as? Int, 236)
                XCTAssertEqual(summary["strokePoints"] as? Int, 9)
                let runs = try XCTUnwrap(summary["runs"] as? [[String: Any]])
                XCTAssertEqual(runs.count, 4)
                let keys = [
                    "strokeOK", "canonical", "finishModel", "undoModel", "undoRGBA", "undoPNG",
                    "changedRGBA", "changedPNG", "redoModel", "redoRGBA", "redoPNG",
                    "replayModel", "replayRGBA", "replayPNG", "preModel", "preInitialRGBA",
                    "preInitialPNG", "preUndoRGBA", "preUndoPNG"
                ]
                for (points, row) in zip([25, 10000, 100000, 9991], runs) {
                    let data = try JSONSerialization.data(withJSONObject: row, options: [.sortedKeys])
                    XCTAssertLessThan(data.count, 4096)
                    if data.count < 4096 {
                        FileHandle.standardOutput.write(Data((label + " " + String(decoding: data, as: UTF8.self) + "\n").utf8))
                    }
                    XCTAssertEqual(row["points"] as? Int, points)
                    if let error = row["error"] {
                        XCTFail("Structural failure for \(points): \(error)")
                        continue
                    }
                    XCTAssertEqual(row["connectedStable"] as? Bool, true)
                    let control = points == 9991
                    let controlKeys = ["controlModel", "rereadRGBA", "rereadPNG", "directRGBA", "directPNG",
                                       "resetRGBA", "resetPNG", "copiedRGBA", "copiedPNG"]
                    for key in (control ? controlKeys : keys) {
                        XCTAssertEqual(row[key] as? Bool, true, "\(points) points: \(key)")
                    }
                    if !control {
                        let finish = row["finishMs"] as? Double ?? -1
                        let readback = row["finishReadbackMs"] as? Double ?? -1
                        XCTAssertTrue(finish.isFinite && readback.isFinite && readback >= finish && finish >= 0)
                    }
                    let diffs = row["diffs"] as? [String: [String: Any]]
                    let names = control ? ["reread", "direct", "reset", "copied"] : ["undo", "redo", "replay", "preInitial", "preUndo"]
                    for key in names {
                        let diff = diffs?[key]
                        XCTAssertEqual(diff?["changedChannels"] as? Int, 0, "\(points) points: \(key) RGBA")
                        XCTAssertEqual(diff?["maxDelta"] as? Int, 0)
                        XCTAssertTrue(diff?["bounds"] is NSNull)
                    }
                }
            } catch {
                let failure = error as NSError
                let reason = failure.userInfo["WKJavaScriptExceptionMessage"] as? String ?? failure.localizedDescription
                XCTFail("Isolated drawing replay: \(reason.prefix(320))")
            }
        }
        await fulfillment(of: [finished], timeout: 45)
        XCTAssertTrue(host.isVisible && web.window === host && !web.isHiddenOrHasHiddenAncestor)
    }
}
#endif
