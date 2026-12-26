#if os(macOS)
import AppKit
import BetaCore

@MainActor final class ManualHost {
    private var window: NSWindow?
    private var browser: ManualBrowser?
    private var displayedLanguage: String?
    private var latestRequest = UUID()

    func show(root: URL, language: String) async throws {
        let request = UUID()
        latestRequest = request
        if let window, displayedLanguage == language {
            window.makeKeyAndOrderFront(nil)
            return
        }

        let browser = try ManualBrowser(content: ManualContent(root: root), language: language, external: { NSWorkspace.shared.open($0) })
        do {
            try await browser.load()
        } catch {
            if request == latestRequest { throw error }
            return
        }
        guard request == latestRequest else { return }

        let window = self.window ?? NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1100, height: 800),
                                              styleMask: [.titled, .closable, .miniaturizable, .resizable],
                                              backing: .buffered, defer: false)
        window.title = "Magnolie Organizer — Handbook \(browser.content.version)"
        window.isReleasedWhenClosed = false
        window.contentView = browser.webView
        self.browser = browser
        self.window = window
        displayedLanguage = language
        window.makeKeyAndOrderFront(nil)
    }
}
#endif
