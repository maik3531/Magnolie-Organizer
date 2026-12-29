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

    func testContextControls() async throws { try await measure("CONTEXT458") }
    func testDetachedReset() async throws { try await measure("RESET458") }
    func testReadFrequencyHint() async throws { try await measure("HINT458") }

    private func measure(_ label: String) async throws {
        let path = try XCTUnwrap(ProcessInfo.processInfo.environment["MACOS_BETA_UI_PATH"])
        let scripts = URL(fileURLWithPath: #filePath).deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent().appendingPathComponent("tests")
        let source = label == "CONTEXT458" ? URL(fileURLWithPath: path).appendingPathComponent("web/zeichenblatt.js")
                                           : scripts.appendingPathComponent(label + ".js")
        let fixture = scripts.appendingPathComponent(label == "CONTEXT458" ? "context-controls.js" : "drawing-replay.js")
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
                let summary = try XCTUnwrap(result.get() as? [String: Any])
                XCTAssertEqual(summary["width"] as? Int, 540)
                XCTAssertEqual(summary["height"] as? Int, 236)
                if label == "CONTEXT458" {
                    XCTAssertEqual(summary["points"] as? Int, 9991)
                    let variants = try XCTUnwrap(summary["variants"] as? [String: [String: Any]])
                    let names = ["standard", "willReadFrequently", "noReadback", "getImageDataOnly", "pngOnly"]
                    XCTAssertEqual(Set(variants.keys), Set(names))
                    for name in names {
                        let variant = try XCTUnwrap(variants[name])
                        let data = try JSONSerialization.data(withJSONObject: variant, options: [.sortedKeys])
                        XCTAssertLessThan(data.count, 2048)
                        if data.count < 2048 {
                            FileHandle.standardOutput.write(Data(("CONTEXT458 " + name + " " + String(decoding: data, as: UTF8.self) + "\n").utf8))
                        }
                        XCTAssertEqual(variant["modelEqual"] as? Bool, true, name)
                        if variant["error"] != nil { XCTFail("No measurements: \(name)"); continue }
                        for relation in ["firstSecond", "firstThird", "secondThird", "refFirst", "refSecond", "refThird"] {
                            let first = ["firstSecond", "firstThird", "refFirst"].contains(relation)
                            let result = variant[relation] as? [String: Any]
                            let location = "\(name) \(relation)"
                            if first && ["noReadback", "pngOnly"].contains(name) {
                                XCTAssertTrue(result?["changedChannels"] is NSNull && result?["maxDelta"] is NSNull, location)
                            } else {
                                XCTAssertEqual(result?["changedChannels"] as? Int, 0, location)
                                XCTAssertEqual(result?["maxDelta"] as? Int, 0, location)
                            }
                            if first && ["noReadback", "getImageDataOnly"].contains(name) {
                                XCTAssertTrue(result?["pngEqual"] is NSNull, location)
                            } else {
                                XCTAssertEqual(result?["pngEqual"] as? Bool, true, location)
                            }
                        }
                    }
                    return
                }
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
    }
}
#endif
