import AppKit
import BetaCore

@MainActor
final class MailSystemReview: NSObject, NSApplicationDelegate {
    private let system = CommunicationSystemLauncher()
    private lazy var broker = CommunicationLaunchBroker(system: system)

    func applicationDidFinishLaunching(_ notification: Notification) {
        Task {
            do {
                try await verifyMail()
                NSApp.terminate(nil)
            } catch {
                FileHandle.standardError.write(Data("Mac Mail launch review failed: \(error.localizedDescription)\n".utf8))
                exit(1)
            }
        }
    }

    private func launch(_ target: CommunicationLaunchPolicy.Target) async -> [String: Any] {
        await withCheckedContinuation { continuation in
            broker.begin(target, isCurrent: { true }) { response in
                continuation.resume(returning: response)
            }
        }
    }

    private func verifyMail() async throws {
        let request = try Request(#"{"cmd":"mail","email":"organizer-review@example.invalid","name":"Synthetic"}"#)
        let target = try CommunicationLaunchPolicy.target(command: request.command.rawValue, fields: request.fields)
        guard target.kind == .mail, target.url.absoluteString == "mailto:organizer-review@example.invalid" else {
            throw BetaError("The review request did not produce the expected reserved mailto address.")
        }
        guard let application = system.application(for: target) else {
            let response = await launch(target)
            guard response["ok"] as? Bool == false,
                  response["fehler"] as? String == "No application was found to open this address." else {
                throw BetaError("The missing Mail handler did not produce the expected native result.")
            }
            print("PASS no Mail handler: organizer receives the native unavailable response")
            return
        }
        guard let bundleIdentifier = Bundle(url: application)?.bundleIdentifier else {
            throw BetaError("The resolved Mail handler has no identifiable application bundle.")
        }
        guard NSRunningApplication.runningApplications(withBundleIdentifier: bundleIdentifier).isEmpty else {
            throw BetaError("The Mail handler was already running before the isolated review.")
        }
        defer {
            for app in NSRunningApplication.runningApplications(withBundleIdentifier: bundleIdentifier)
                where app.bundleURL?.standardizedFileURL.resolvingSymlinksInPath() ==
                    application.standardizedFileURL.resolvingSymlinksInPath() {
                app.terminate()
            }
        }
        let response = await launch(target)
        guard response["ok"] as? Bool == true, response["womit"] as? String == "mail" else {
            throw BetaError(response["fehler"] as? String ?? "Missing Mac Mail launch receipt.")
        }
        let deadline = ProcessInfo.processInfo.systemUptime + 12
        repeat {
            if NSWorkspace.shared.frontmostApplication?.bundleIdentifier == bundleIdentifier {
                print("PASS NSWorkspace opened the configured Mail handler in the foreground: \(bundleIdentifier)")
                return
            }
            try await Task.sleep(nanoseconds: 100_000_000)
        } while ProcessInfo.processInfo.systemUptime < deadline
        throw BetaError("NSWorkspace confirmed open, but the Mail handler did not become the foreground application.")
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
struct MailReviewMain {
    @MainActor static func main() { MailSystemReview.run() }
}
