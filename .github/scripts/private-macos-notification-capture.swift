import AppKit
import ApplicationServices
import AudioToolbox
import CoreImage
import CoreGraphics
import CoreMedia
import Foundation
import ScreenCaptureKit
import Vision

// A hosted-user capability check: retain only frame/sample counts and signal
// levels from a stock system sound. Never retain the runner's desktop or audio.
final class Capture: NSObject, SCStreamOutput, @unchecked Sendable {
    let queue = DispatchQueue(label: "notification-capture-preflight")
    private var frames = 0
    private var audioBuffers = 0
    private var peak: Float = 0
    private let watch: NotificationWatch?
    private let consent: ConsentWatch?

    init(watch: NotificationWatch? = nil, consent: ConsentWatch? = nil) {
        self.watch = watch
        self.consent = consent
    }

    func stream(_ stream: SCStream, didOutputSampleBuffer sample: CMSampleBuffer, of type: SCStreamOutputType) {
        guard sample.isValid else { return }
        if type == .screen {
            if let image = sample.imageBuffer {
                frames += 1
                watch?.inspect(image)
                consent?.inspect(image)
            }
        } else if type == .audio, let format = sample.formatDescription,
                  let spec = CMAudioFormatDescriptionGetStreamBasicDescription(format),
                  spec.pointee.mFormatFlags & kAudioFormatFlagIsFloat != 0, spec.pointee.mBitsPerChannel == 32,
                  let block = sample.dataBuffer {
            let size = CMBlockBufferGetDataLength(block)
            guard size > 0, size <= 1_048_576, size.isMultiple(of: MemoryLayout<Float>.size) else { return }
            var floats = [Float](repeating: 0, count: size / MemoryLayout<Float>.size)
            let status = floats.withUnsafeMutableBytes { raw in
                guard let address = raw.baseAddress else { return OSStatus(-1) }
                return CMBlockBufferCopyDataBytes(block, atOffset: 0, dataLength: size, destination: address)
            }
            guard status == noErr else { return }
            audioBuffers += 1
            let level = floats.reduce(Float(0)) { $1.isFinite ? max($0, abs($1)) : $0 }
            peak = max(peak, level)
            watch?.recordAudio(level)
        }
    }

    func statistics() -> (frames: Int, buffers: Int, peak: Float) {
        queue.sync { (frames, audioBuffers, peak) }
    }
}

final class ConsentWatch {
    private var lastScan = 0.0
    private(set) var scanCount = 0
    private(set) var matchedPrompt = false

    func inspect(_ bitmap: CVImageBuffer) {
        let now = Date().timeIntervalSince1970
        guard !matchedPrompt, now - lastScan >= 0.75 else { return }
        lastScan = now
        let request = VNRecognizeTextRequest()
        request.recognitionLevel = .accurate
        request.usesLanguageCorrection = false
        guard (try? VNImageRequestHandler(cvPixelBuffer: bitmap).perform([request])) != nil else { return }
        scanCount += 1
        let lines = (request.results ?? []).compactMap { $0.topCandidates(1).first?.string.lowercased() }
        let text = lines.joined(separator: " ")
        matchedPrompt = text.contains("magnolie organizer") &&
            text.contains("would like to send you notifications") &&
            lines.contains("allow") && lines.contains(where: { $0.contains("don’t allow") || $0.contains("don't allow") })
    }
}

final class NotificationWatch: @unchecked Sendable {
    struct Reminder: Decodable {
        let label: String
        let due: Int
        let expected: Bool
    }

    let reminders: [Reminder]
    let directory: URL
    private let context = CIContext()
    private var lastScan = 0.0
    private var appearances: [String: [Double]] = [:]
    private var visible = Set<String>()
    private var audio: [Int: Float] = [:]

    init(file: String, directory: String) throws {
        reminders = try JSONDecoder().decode([Reminder].self, from: Data(contentsOf: URL(fileURLWithPath: file)))
        self.directory = URL(fileURLWithPath: directory)
    }

    func inspect(_ bitmap: CVImageBuffer) {
        let now = Date().timeIntervalSince1970
        guard now - lastScan >= 0.5 else { return }
        lastScan = now
        let image = CIImage(cvImageBuffer: bitmap)
        // The Organizer is on its unrelated Notes pane; inspect only the upper
        // right of the actual display, where macOS presents notification banners.
        let width = min(520, image.extent.width)
        let height = min(460, image.extent.height)
        let area = CGRect(x: image.extent.maxX - width, y: image.extent.maxY - height, width: width, height: height)
        guard let crop = context.createCGImage(image, from: area) else { return }
        let recognition = VNRecognizeTextRequest()
        recognition.recognitionLevel = .accurate
        recognition.usesLanguageCorrection = false
        guard (try? VNImageRequestHandler(cgImage: crop).perform([recognition])) != nil else { return }
        let strings = (recognition.results ?? []).compactMap { $0.topCandidates(1).first?.string }
        let foreground = NSWorkspace.shared.frontmostApplication?.bundleIdentifier ==
            "io.gitlab.maik3531.MagnolieOrganizer.macOSBeta"
        let present = Set(reminders.filter { reminder in
            strings.contains { $0.localizedCaseInsensitiveContains(reminder.label) }
        }.map(\.label))
        for label in present.subtracting(visible) where foreground {
            appearances[label, default: []].append(now)
            let name = "banner-\(label)-\(appearances[label]!.count).png"
            let contents = NSBitmapImageRep(cgImage: crop).representation(using: .png, properties: [:])
            try? contents?.write(to: directory.appendingPathComponent(name))
        }
        visible = present
    }

    func recordAudio(_ level: Float) {
        let second = Int(Date().timeIntervalSince1970)
        audio[second] = max(audio[second] ?? 0, level)
    }

    func result() -> [String: Any] {
        var cases: [[String: Any]] = []
        for reminder in reminders {
            let times: [Double] = appearances[reminder.label] ?? []
            let window = reminder.due...(reminder.due + 36)
            var peak: Float = 0
            if reminder.expected {
                for time in times {
                    let second = Int(time)
                    for moment in (second - 2)...(second + 2) {
                        peak = max(peak, audio[moment] ?? 0)
                    }
                }
            } else {
                for moment in window { peak = max(peak, audio[moment] ?? 0) }
            }
            let count = window.filter { audio[$0] != nil }.count
            let row: [String: Any] = ["label": reminder.label, "due": reminder.due, "expected": reminder.expected,
                                     "bannerTimes": times, "audioPeak": peak, "audioSeconds": count]
            cases.append(row)
        }
        let peaks = Dictionary(uniqueKeysWithValues: audio.map { (String($0.key), $0.value) })
        return ["cases": cases, "audioPeaks": peaks]
    }
}

@main struct CheckCapture {
    static func report(_ result: [String: Any]) throws {
        let data = try JSONSerialization.data(withJSONObject: result, options: [.sortedKeys])
        print(String(decoding: data, as: UTF8.self))
    }

    static func clickConsentMenuItem(_ pid: pid_t) throws {
        let expectedBundle = "io.gitlab.maik3531.MagnolieOrganizer.macOSBeta"
        let labels = ["Enable in-app notifications...", "Enable in-app notifications…"]
        func foregroundMatches() -> Bool {
            let front = NSWorkspace.shared.frontmostApplication
            return front?.processIdentifier == pid && front?.bundleIdentifier == expectedBundle
        }
        func attribute(_ node: AXUIElement, _ name: String) -> CFTypeRef? {
            var value: CFTypeRef?
            guard AXUIElementCopyAttributeValue(node, name as CFString, &value) == .success else { return nil }
            return value
        }
        func children(_ node: AXUIElement) -> [AXUIElement] {
            attribute(node, kAXChildrenAttribute) as? [AXUIElement] ?? []
        }
        let app = AXUIElementCreateApplication(pid)
        let system = AXUIElementCreateSystemWide()
        let deadline = Date().addingTimeInterval(4)
        while Date() < deadline {
            guard AXIsProcessTrusted(), foregroundMatches() else { break }
            if let rawBar = attribute(app, kAXMenuBarAttribute), CFGetTypeID(rawBar) == AXUIElementGetTypeID() {
                let bar = rawBar as! AXUIElement
                let menus = children(bar).filter {
                    (attribute($0, kAXTitleAttribute) as? String)?.hasPrefix("Magnolie Organizer") == true
                }
                let items = menus.flatMap(children).flatMap(children).filter {
                    (attribute($0, kAXRoleAttribute) as? String) == kAXMenuItemRole &&
                    labels.contains(attribute($0, kAXTitleAttribute) as? String ?? "")
                }
                if items.count == 1, let position = attribute(items[0], kAXPositionAttribute),
                   let size = attribute(items[0], kAXSizeAttribute), CFGetTypeID(position) == AXValueGetTypeID(),
                   CFGetTypeID(size) == AXValueGetTypeID() {
                    var origin = CGPoint.zero
                    var extent = CGSize.zero
                    if AXValueGetValue(position as! AXValue, .cgPoint, &origin),
                       AXValueGetValue(size as! AXValue, .cgSize, &extent), extent.width > 0, extent.height > 0 {
                        let point = CGPoint(x: origin.x + extent.width / 2, y: origin.y + extent.height / 2)
                        var hit: AXUIElement?
                        if AXUIElementCopyElementAtPosition(system, Float(point.x), Float(point.y), &hit) == .success,
                           let hit, CFEqual(hit, items[0]), foregroundMatches(),
                           let down = CGEvent(mouseEventSource: nil, mouseType: .leftMouseDown, mouseCursorPosition: point, mouseButton: .left),
                           let up = CGEvent(mouseEventSource: nil, mouseType: .leftMouseUp, mouseCursorPosition: point, mouseButton: .left) {
                            down.post(tap: .cghidEventTap)
                            up.post(tap: .cghidEventTap)
                            try report(["organizerMenuHitVerified": true, "mouseClickSent": true])
                            return
                        }
                    }
                }
            }
            Thread.sleep(forTimeInterval: 0.15)
        }
        throw NSError(domain: "MagnolieMacConsent", code: 1,
                      userInfo: [NSLocalizedDescriptionKey: "The open Organizer consent item was not the native mouse target"])
    }

    static func main() async throws {
        let args = CommandLine.arguments
        if args.count > 1, args[1] == "--click-consent-menu-item" {
            guard args.count == 3, let pid = pid_t(args[2]), pid > 0 else {
                throw NSError(domain: "MagnolieMacConsent", code: 2,
                              userInfo: [NSLocalizedDescriptionKey: "Expected the exact Organizer process ID"])
            }
            try clickConsentMenuItem(pid)
            return
        }
        guard CGPreflightScreenCaptureAccess() else {
            try report(["status": "blocked", "reason": "Screen and system audio recording permission unavailable"])
            return
        }
        do {
            let content = try await SCShareableContent.excludingDesktopWindows(false, onScreenWindowsOnly: true)
            guard let display = content.displays.first(where: { $0.displayID == CGMainDisplayID() }) else {
                try report(["status": "blocked", "reason": "No capturable main display"])
                return
            }
            let filter = SCContentFilter(display: display, excludingWindows: [])
            let configuration = SCStreamConfiguration()
            let consent = args.count == 2 && args[1] == "--inspect-consent" ? ConsentWatch() : nil
            let watch = args.count == 3 ? try NotificationWatch(file: args[1], directory: args[2]) : nil
            configuration.width = watch == nil && consent == nil ? 320 : display.width
            configuration.height = watch == nil && consent == nil ? 180 : display.height
            configuration.minimumFrameInterval = CMTime(value: 1, timescale: 10)
            configuration.capturesAudio = consent == nil
            configuration.excludesCurrentProcessAudio = false
            let capture = Capture(watch: watch, consent: consent)
            let stream = SCStream(filter: filter, configuration: configuration, delegate: nil)
            try stream.addStreamOutput(capture, type: .screen, sampleHandlerQueue: capture.queue)
            if consent == nil {
                try stream.addStreamOutput(capture, type: .audio, sampleHandlerQueue: capture.queue)
            }
            try await stream.startCapture()
            if let consent {
                print("READY")
                fflush(stdout)
                try await Task.sleep(nanoseconds: 32_000_000_000)
                try await stream.stopCapture()
                let result: [String: Any] = capture.queue.sync {
                    ["scans": consent.scanCount, "matchedSystemPrompt": consent.matchedPrompt]
                }
                try report(result)
                return
            }
            if let watch, let final = watch.reminders.map(\.due).max() {
                while Date().timeIntervalSince1970 < Double(final + 37) {
                    try await Task.sleep(nanoseconds: 500_000_000)
                }
                try await stream.stopCapture()
                var result = capture.queue.sync { watch.result() }
                let statistics = capture.statistics()
                result["screenFrames"] = statistics.frames
                result["audioBuffers"] = statistics.buffers
                try report(result)
                return
            }
            try await Task.sleep(nanoseconds: 1_000_000_000)
            let baseline = capture.statistics()
            let sound = Process()
            sound.executableURL = URL(fileURLWithPath: "/usr/bin/afplay")
            sound.arguments = ["/System/Library/Sounds/Glass.aiff"]
            try sound.run()
            sound.waitUntilExit()
            try await Task.sleep(nanoseconds: 500_000_000)
            try await stream.stopCapture()
            let played = capture.statistics()
            let audible = sound.terminationStatus == 0 && played.buffers > baseline.buffers &&
                played.peak >= 0.01 && played.peak > baseline.peak * 4
            try report(["status": played.frames > 0 && audible ? "available" : "blocked",
                        "screenFrames": played.frames, "audioBuffers": played.buffers,
                        "stockSoundDistinct": audible, "baselinePeak": baseline.peak, "peak": played.peak])
        } catch {
            try report(["status": "blocked", "reason": String(describing: error)])
        }
    }
}
