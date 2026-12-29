#if os(macOS)
import Foundation
import XCTest
import Darwin
@testable import BetaCore

private struct DomainProbeResult { let status: Int32; let timedOut: Bool; let cleanupFinished: Bool }

/// The actual domain checks run under NSApplication.run() in an owned child,
/// rather than injecting native input into XCTest's nonrunning NSApplication.
final class NativeDomainAcceptanceTests: XCTestCase {
    func testActualHealthCustomDrawingDurableSaveAndReopen() async throws {
        guard let path = ProcessInfo.processInfo.environment["MACOS_BETA_UI_PATH"] else { throw XCTSkip("Supply generated UI on a real Mac.") }
        let helper = Bundle(for: NativeDomainAcceptanceTests.self).bundleURL.deletingLastPathComponent().appendingPathComponent("DomainsNativeProbe")
        XCTAssertTrue(FileManager.default.isExecutableFile(atPath: helper.path))
        let package = URL(fileURLWithPath: #filePath).deletingLastPathComponent().deletingLastPathComponent().deletingLastPathComponent()
        let harness = package.deletingLastPathComponent().appendingPathComponent("port-adapters/tests/domain-scenarios.js")
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString, isDirectory: true)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false, attributes: [.posixPermissions: 0o700])
        defer { try? FileManager.default.removeItem(at: directory) }
        let logURL = directory.appendingPathComponent("probe.log")
        XCTAssertTrue(FileManager.default.createFile(atPath: logURL.path, contents: nil))
        let log = try FileHandle(forWritingTo: logURL)
        defer { try? log.close() }
        let result: DomainProbeResult = try await withCheckedThrowingContinuation { continuation in
            DispatchQueue.global(qos: .utility).async {
                let child = Process(); child.executableURL = helper
                child.arguments = [path, harness.path, directory.path]
                child.standardOutput = log; child.standardError = log
                let terminated = DispatchSemaphore(value: 0)
                child.terminationHandler = { _ in terminated.signal() }
                do { try child.run() } catch { continuation.resume(throwing: error); return }
                let timeout = terminated.wait(timeout: .now() + 58) == .timedOut
                if timeout && child.isRunning {
                    child.terminate()
                    if terminated.wait(timeout: .now() + 1) == .timedOut && child.isRunning {
                        _ = Darwin.kill(child.processIdentifier, SIGKILL)
                        _ = terminated.wait(timeout: .now() + 1)
                    }
                }
                let cleaned = !child.isRunning
                if cleaned { child.waitUntilExit() }
                continuation.resume(returning: DomainProbeResult(status: cleaned ? child.terminationStatus : -1,
                    timedOut: timeout, cleanupFinished: cleaned))
            }
        }
        let logReader = try FileHandle(forReadingFrom: logURL)
        defer { try? logReader.close() }
        let logBytes = try logReader.read(upToCount: 131072) ?? Data()
        print("Mac domain owned-probe output: " + String(decoding: logBytes.prefix(131072), as: UTF8.self))
        XCTAssertTrue(result.cleanupFinished, "Owned domain probe must terminate and reap")
        XCTAssertFalse(result.timedOut, "Domain probe exceeded its60-second total deadline including cleanup")
        let proofURL = directory.appendingPathComponent("proof.json")
        guard FileManager.default.fileExists(atPath: proofURL.path) else { return XCTFail("Domain probe produced no proof; exit=\(result.status)") }
        let proofReader = try FileHandle(forReadingFrom: proofURL)
        defer { try? proofReader.close() }
        let data = try proofReader.read(upToCount: 131073) ?? Data()
        XCTAssertLessThanOrEqual(data.count, 131072)
        guard data.count <= 131072 else { return }
        let proof = try Document.object(String(decoding: data, as: UTF8.self))
        print("Mac domain owned-probe proof: " + (try Document.encode(proof)))
        XCTAssertEqual(result.status, 0, "Native domain phase: \(proof["phase"] as? String ?? "unknown"); \(proof["error"] as? String ?? "")")
        XCTAssertEqual(proof["ok"] as? Bool, true)
        for key in ["healthForms", "customDesignerForms", "strictReopen"] { XCTAssertEqual(proof[key] as? Bool, true, key) }
        XCTAssertEqual(proof["productionHostDialogsTested"] as? Bool, false)
        let lifecycle = try XCTUnwrap(proof["applicationLifecycle"] as? [String: Any])
        for key in ["running", "active", "keyWindow", "visible"] { XCTAssertEqual(lifecycle[key] as? Bool, true, key) }
        XCTAssertGreaterThan(proof["nativeDurableSaves"] as? Int ?? 0, 0)
        let opening = try XCTUnwrap(proof["bookOpening"] as? [String: Any])
        XCTAssertEqual(opening["trustedCoverClick"] as? Bool, true)
        XCTAssertEqual(opening["coverRemoved"] as? Bool, true)
        XCTAssertGreaterThanOrEqual(opening["stableFrames"] as? Int ?? 0, 2)
        let input = try XCTUnwrap(proof["drawingTarget"] as? [String: Any])
        XCTAssertEqual(input["canvasHit"] as? Bool, true)
        XCTAssertEqual(input["checkedPoints"] as? Int, 18)
        XCTAssertGreaterThanOrEqual(input["stableFrames"] as? Int ?? 0, 4)
        XCTAssertGreaterThanOrEqual(input["stableMilliseconds"] as? Double ?? 0, 150)
        let drawing = try XCTUnwrap(proof["drawing"] as? [String: Any])
        XCTAssertEqual(drawing["strokeCount"] as? Int, 1)
        XCTAssertGreaterThanOrEqual(drawing["distinctPoints"] as? Int ?? 0, 3)
        let intendedExtent = try XCTUnwrap(drawing["intendedExtent"] as? Double)
        XCTAssertGreaterThan(intendedExtent, 0)
        XCTAssertGreaterThanOrEqual(drawing["strokeExtent"] as? Double ?? 0, intendedExtent * 0.5)
        XCTAssertEqual(drawing["pixelChange"] as? Bool, true)
        XCTAssertEqual(drawing["undoRedo"] as? Bool, true)
        let comparison = try XCTUnwrap(drawing["replay458"] as? [String: Any])
        let points = try XCTUnwrap(drawing["pointCount"] as? Int)
        XCTAssertEqual(comparison["pointCount"] as? Int, points)
        for phase in ["redo", "freshRedo"] {
            let result = try XCTUnwrap(comparison[phase] as? [String: Any])
            for key in ["bitmapEqual", "modelEqual", "pngEqual", "rgbaEqual"] {
                XCTAssertEqual(result[key] as? Bool, true, phase + " " + key)
            }
        }
        let summary: [String: Any] = ["comparison": comparison, "points": points,
            "saves": try XCTUnwrap(proof["nativeDurableSaves"] as? Int),
            "strictReopen": try XCTUnwrap(proof["strictReopen"] as? Bool)]
        let receipt = try Document.encode(summary)
        print("APP458 " + receipt)
        let pointer = try XCTUnwrap(drawing["pointer"] as? [String: Any])
        for key in ["down", "move", "up"] { XCTAssertGreaterThan(pointer[key] as? Int ?? 0, 0, key) }
        XCTAssertEqual(pointer["untrusted"] as? Int, 0)
        XCTAssertGreaterThan(pointer["pressedMove"] as? Int ?? 0, 0)
        let capture = try XCTUnwrap(drawing["capture"] as? [String: Any])
        for key in ["down", "got", "up", "lost"] { XCTAssertEqual(capture[key] as? Int, 1, key) }
        XCTAssertEqual(capture["invalid"] as? Int, 0)
        let captured = try XCTUnwrap(capture["pressed"] as? Int)
        let prelude = try XCTUnwrap(drawing["prelude458"] as? Int)
        let pressed = try XCTUnwrap(pointer["pressedMove"] as? Int)
        guard (0...1).contains(prelude), (1...95).contains(captured) else {
            return XCTFail("No captured move or invalid native event count")
        }
        XCTAssertEqual(captured + prelude, pressed)
        // The document-level recorder is independent from the canvas listeners.
        // WKWebView can deliver a pressed move at the exact down location before down.
        let diagnostics = try XCTUnwrap(proof["drawing-after-native-input"] as? [String: Any])
        XCTAssertEqual(diagnostics["phase"] as? String, "after-native-input")
        let counts = try XCTUnwrap(diagnostics["pointerCounts"] as? [String: Any])
        XCTAssertEqual(counts["pressedMove"] as? Int, pressed)
        let events = try XCTUnwrap(diagnostics["receipts"] as? [[String: Any]])
        var types: [String] = prelude == 1 ? ["pointermove", "mousemove"] : []
        types += ["pointerdown", "gotpointercapture"]
        types += Array(repeating: "pointermove", count: captured)
        types += ["pointerup", "lostpointercapture"]
        guard events.count == types.count, events.count < 100 else {
            return XCTFail("Unexpected or truncated document event list")
        }
        let down = events[2 * prelude]
        let ownerID = try XCTUnwrap(down["pointerId"] as? Int)
        for (i, event) in events.enumerated() {
            let type = types[i]
            XCTAssertEqual(event["type"] as? String, type)
            XCTAssertEqual(event["trusted"] as? Bool, true)
            let target = try XCTUnwrap(event["target"] as? [String: Any])
            XCTAssertEqual(target["tag"] as? String, "CANVAS")
            XCTAssertEqual(target["className"] as? String, "custom-zeichenblatt")
            if type != "mousemove" {
                XCTAssertEqual(event["pointerId"] as? Int, ownerID)
                XCTAssertEqual(event["pointerType"] as? String, "mouse")
            }
            if type == "pointermove" || type == "mousemove" || type == "pointerdown" {
                XCTAssertEqual(event["buttons"] as? Int, 1)
                XCTAssertEqual(event["button"] as? Int, type == "pointermove" ? -1 : 0)
            }
            if i < 2 * prelude {
                for axis in ["x", "y"] {
                    let value = try XCTUnwrap(event[axis] as? Double)
                    XCTAssertTrue(value.isFinite)
                    XCTAssertEqual(value, try XCTUnwrap(down[axis] as? Double))
                }
            }
        }
        print("PRELUDE458 \(prelude) \(pressed) \(events.count)")
        print("CAPTURE458 " + (try Document.encode(capture)))

        let environment = ProcessInfo.processInfo.environment
        if let target = environment["MAGNOLIE_458_PROOF"] {
            let run = try XCTUnwrap(testRun)
            guard run.totalFailureCount == 0 else { return }
            guard let temp = environment["RUNNER_TEMP"], temp.hasPrefix("/"),
                  !temp.hasSuffix("/"), !temp.split(separator: "/").contains(".."),
                  target.utf8.elementsEqual((temp + "/app458.json").utf8) else {
                return XCTFail("Invalid APP458 proof destination")
            }
            let bytes = Data(receipt.utf8)
            guard bytes.count <= 4096 else { return XCTFail("APP458 proof exceeds 4096 bytes") }
            try bytes.write(to: URL(fileURLWithPath: target), options: .withoutOverwriting)
        }
    }
}
#endif
