import AppKit
import BetaCore
import WebKit

@MainActor final class ManualLanguageProbe: NSObject, NSApplicationDelegate {
    let root: URL
    let baseline: Bool

    init(root: URL, baseline: Bool) {
        self.root = root
        self.baseline = baseline
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        Task {
            do {
                try await verify()
                NSApp.terminate(nil)
            } catch {
                FileHandle.standardError.write(Data("Manual language probe: \(error.localizedDescription)\n".utf8))
                exit(1)
            }
        }
    }

    private func ready(_ web: WKWebView) async throws {
        let deadline = ProcessInfo.processInfo.systemUptime + 20
        repeat {
            if (try? await web.evaluateJavaScript("document.readyState === 'complete' && !!window.Handbuch")) as? Bool == true { return }
            try await Task.sleep(nanoseconds: 80_000_000)
        } while ProcessInfo.processInfo.systemUptime < deadline
        throw BetaError("The bundled handbook did not finish loading.")
    }

    private func headings(_ web: WKWebView) async throws -> [String] {
        let result = try await web.evaluateJavaScript("[...document.querySelectorAll('#seiten h2')].map(heading => heading.textContent)")
        return result as? [String] ?? []
    }

    private func selectLetters(_ web: WKWebView, locale: String, title: String) async throws {
        try await ready(web)
        let actual = try await web.evaluateJavaScript("document.documentElement.lang")
        guard actual as? String == locale else { throw BetaError("The handbook did not apply \(locale).") }
        let selected = try await web.evaluateJavaScript("Handbuch.oeffneBuch(); Handbuch.blaettereZuId('writing-letters')")
        let rendered = try await headings(web)
        guard selected as? Bool == true, rendered.contains(title) else {
            throw BetaError("The handbook did not render the expected letters chapter in \(locale).")
        }
    }

    private func verify() async throws {
        let host = ManualHost()
        try await host.show(root: root, language: "en")
        guard let window = NSApp.windows.first(where: { $0.isVisible && $0.contentView is WKWebView }),
              let english = window.contentView as? WKWebView else {
            throw BetaError("The handbook window did not appear.")
        }
        try await selectLetters(english, locale: "en", title: "Writing letters")
        let position = window.frame
        try await host.show(root: root, language: "en")
        let unchangedHeadings = try await headings(english)
        guard window.contentView === english, window.frame == position, unchangedHeadings.contains("Writing letters") else {
            throw BetaError("Reopening in the same language reset the window or passage.")
        }
        try await host.show(root: root, language: "de")
        if baseline {
            let actual = try await english.evaluateJavaScript("document.documentElement.lang")
            guard window.contentView === english, actual as? String == "en" else {
                throw BetaError("The original host did not reproduce the cached-language failure.")
            }
            print("BEFORE: the original host ignored the changed language and kept English")
            return
        }
        guard window.isVisible, window.frame == position,
              let german = window.contentView as? WKWebView, german !== english else {
            throw BetaError("Changing language did not replace the reader in the same window.")
        }
        try await selectLetters(german, locale: "de", title: "Briefe schreiben")
        window.close()
        try await host.show(root: root, language: "en")
        guard window.isVisible, window.frame == position,
              let reopened = window.contentView as? WKWebView, reopened !== german else {
            throw BetaError("Reopening the closed window did not apply the new language.")
        }
        try await selectLetters(reopened, locale: "en", title: "Writing letters")
        print("PASS: same-language passage retained; translated headings after reopening in German and English")
    }
}

@main struct ManualLanguageNativeProbe {
    @MainActor static func main() {
        guard (2...3).contains(CommandLine.arguments.count) else { exit(64) }
        let probe = ManualLanguageProbe(
            root: URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true),
            baseline: CommandLine.arguments.last == "--baseline")
        let app = NSApplication.shared
        app.setActivationPolicy(.regular)
        app.delegate = probe
        withExtendedLifetime(probe) { app.run() }
    }
}
