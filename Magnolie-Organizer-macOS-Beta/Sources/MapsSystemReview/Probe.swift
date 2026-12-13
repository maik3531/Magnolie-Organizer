import AppKit
import BetaCore

@MainActor
final class MapsSystemReview: NSObject, NSApplicationDelegate {
    private let bundleIdentifier = "com.apple.Maps"
    private let system = CommunicationSystemLauncher()
    private lazy var broker = CommunicationLaunchBroker(system: system)

    func applicationDidFinishLaunching(_ notification: Notification) {
        Task {
            do {
                try await verify()
                print("PASS NSWorkspace opened Apple Maps for the native organizer request")
                NSApp.terminate(nil)
            } catch {
                FileHandle.standardError.write(Data("Mac Maps launch review failed: \(error.localizedDescription)\n".utf8))
                exit(1)
            }
        }
    }

    private func verify() async throws {
        guard NSRunningApplication.runningApplications(withBundleIdentifier: bundleIdentifier).isEmpty else {
            throw BetaError("Apple Maps was already running before the isolated review.")
        }
        let request = try Request(#"""
            {"cmd":"karte","kontakt":{"strasse":"Fixture House\nSecond Line"},"land":"Germany",
             "dienst":"auto","route":false,"absender":""}
            """#)
        let target = try CommunicationLaunchPolicy.target(command: request.command.rawValue, fields: request.fields)
        guard target.service == "apple-maps", let application = system.application(for: target),
              Bundle(url: application)?.bundleIdentifier == bundleIdentifier else {
            throw BetaError("The native launcher did not resolve Apple Maps on this runner.")
        }
        defer {
            for app in NSRunningApplication.runningApplications(withBundleIdentifier: bundleIdentifier)
                where app.bundleURL?.standardizedFileURL.resolvingSymlinksInPath() ==
                    application.standardizedFileURL.resolvingSymlinksInPath() {
                app.terminate()
            }
        }
        let response: [String: Any] = await withCheckedContinuation { continuation in
            broker.begin(target, isCurrent: { true }) { response in
                continuation.resume(returning: response)
            }
        }
        guard response["ok"] as? Bool == true, response["womit"] as? String == "apple-maps" else {
            throw BetaError(response["fehler"] as? String ?? "Missing Mac address launch receipt.")
        }
        let deadline = ProcessInfo.processInfo.systemUptime + 12
        repeat {
            if NSWorkspace.shared.frontmostApplication?.bundleIdentifier == bundleIdentifier { return }
            try await Task.sleep(nanoseconds: 100_000_000)
        } while ProcessInfo.processInfo.systemUptime < deadline
        throw BetaError("NSWorkspace confirmed open, but Apple Maps did not become the foreground application.")
    }

    @MainActor static func run() {
        let host = Self()
        let application = NSApplication.shared
        application.setActivationPolicy(.regular)
        application.delegate = host
        withExtendedLifetime(host) { application.run() }
    }
}

@main
struct MapsReviewMain {
    @MainActor static func main() { MapsSystemReview.run() }
}
