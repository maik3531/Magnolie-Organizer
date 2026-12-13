import AppKit
import BetaCore

@MainActor
final class PrintSheetReview: NSObject, NSApplicationDelegate {
    private let host = PrintHost()
    private var response: [String: Any]?

    func applicationDidFinishLaunching(_ notification: Notification) {
        Task {
            do {
                try await verify()
                print("PASS native Mac print sheet opens once and cancels without printing")
                NSApp.terminate(nil)
            } catch {
                FileHandle.standardError.write(Data("Mac print sheet review failed: \(error.localizedDescription)\n".utf8))
                exit(1)
            }
        }
    }

    private func waitFor(_ description: String, _ condition: () -> Bool) async throws {
        let deadline = ProcessInfo.processInfo.systemUptime + 20
        repeat {
            if condition() { return }
            try await Task.sleep(nanoseconds: 80_000_000)
        } while ProcessInfo.processInfo.systemUptime < deadline
        throw BetaError(description)
    }

    private func cancelButton(in view: NSView) -> NSButton? {
        if let button = view as? NSButton, !button.isHiddenOrHasHiddenAncestor, button.isEnabled,
           button.title == "Cancel" || button.keyEquivalent == "\u{1B}" {
            return button
        }
        return view.subviews.lazy.compactMap { self.cancelButton(in: $0) }.first
    }

    private func verify() async throws {
        let window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 900, height: 720),
                              styleMask: [.titled, .closable], backing: .buffered, defer: false)
        window.isReleasedWhenClosed = false
        window.center()
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
        defer { window.close() }
        try await waitFor("The organizer parent window never became active.") { NSApp.isActive && window.isKeyWindow }

        let html = """
            <!doctype html><html lang="en"><head><meta charset="utf-8"><title>Print test</title></head>
            <body><h1>Synthetic Organizer test page</h1><p>Cancel this system print dialog.</p></body></html>
            """
        host.begin(html: html, parent: window) { self.response = $0 }
        try await waitFor("No native print sheet was attached to the organizer window.") {
            window.attachedSheet?.isVisible == true || self.response != nil
        }
        guard let sheet = window.attachedSheet, sheet.isVisible, response == nil else {
            throw BetaError("The print operation completed without showing its system sheet.")
        }
        var duplicate: [String: Any]?
        host.begin(html: html, parent: window) { duplicate = $0 }
        guard duplicate?["code"] as? String == "native_busy", window.attachedSheet === sheet else {
            throw BetaError("A second request did not preserve the one active print sheet.")
        }
        print("PASS real AppKit print sheet is visible; duplicate request reports native_busy")
        try await waitFor("The print sheet did not receive focus.") { NSApp.keyWindow === sheet }
        guard let content = sheet.contentView, let cancel = cancelButton(in: content) else {
            throw BetaError("The runner's system print sheet did not expose a native Cancel button.")
        }
        cancel.performClick(nil)
        do {
            try await waitFor("Cancel did not finish and close the system print sheet.") {
                window.attachedSheet == nil && self.response != nil
            }
        } catch {
            throw BetaError("\(error.localizedDescription) attached=\(window.attachedSheet != nil), callback=\(response != nil)")
        }
        guard response?["ok"] as? Bool == false, response?["code"] as? String == "native_operation_failed" else {
            throw BetaError("Cancel should not acknowledge printing or saving a file.")
        }
    }
}

@main
struct PrintSheetReviewMain {
    @MainActor static func main() {
        let host = PrintSheetReview()
        let application = NSApplication.shared
        application.setActivationPolicy(.regular)
        application.delegate = host
        withExtendedLifetime(host) { application.run() }
    }
}
