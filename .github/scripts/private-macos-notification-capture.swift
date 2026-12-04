import AudioToolbox
import CoreGraphics
import CoreMedia
import Foundation
import ScreenCaptureKit

// A hosted-user capability check: retain only frame/sample counts and signal
// levels from a stock system sound. Never retain the runner's desktop or audio.
final class Capture: NSObject, SCStreamOutput, @unchecked Sendable {
    let queue = DispatchQueue(label: "notification-capture-preflight")
    private var frames = 0
    private var audioBuffers = 0
    private var peak: Float = 0

    func stream(_ stream: SCStream, didOutputSampleBuffer sample: CMSampleBuffer, of type: SCStreamOutputType) {
        guard sample.isValid else { return }
        if type == .screen {
            if sample.imageBuffer != nil { frames += 1 }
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
            for value in floats where value.isFinite {
                peak = max(peak, abs(value))
            }
        }
    }

    func statistics() -> (frames: Int, buffers: Int, peak: Float) {
        queue.sync { (frames, audioBuffers, peak) }
    }
}

@main struct CheckCapture {
    static func report(_ result: [String: Any]) throws {
        let data = try JSONSerialization.data(withJSONObject: result, options: [.sortedKeys])
        print(String(decoding: data, as: UTF8.self))
    }

    static func main() async throws {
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
            configuration.width = 320
            configuration.height = 180
            configuration.minimumFrameInterval = CMTime(value: 1, timescale: 10)
            configuration.capturesAudio = true
            configuration.excludesCurrentProcessAudio = false
            let capture = Capture()
            let stream = SCStream(filter: filter, configuration: configuration, delegate: nil)
            try stream.addStreamOutput(capture, type: .screen, sampleHandlerQueue: capture.queue)
            try stream.addStreamOutput(capture, type: .audio, sampleHandlerQueue: capture.queue)
            try await stream.startCapture()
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
