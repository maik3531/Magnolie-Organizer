// Isolated AppKit test: no accounts, profile or TCC access. Only the test process's own modal.
import AppKit
import Darwin

struct BetaError: Error {
    let message: String
    init(_ message: String) { self.message = message }
}
enum SystemAccountSync {
    enum Kind { case events }
    struct Source {
        let kind: Kind = .events
        let scope: [String: Any] = ["start": NSNumber(value: 1704067200), "end": NSNumber(value: 1704153600)]
        let title = "Synthetic calendar", sourceUID = "synthetic-786", displayTimeZone = "UTC"
    }
}
@MainActor final class Modal {
    // INSERT UNCHANGED HOST METHOD
    func buttons(_ root: NSView) -> [NSButton] {
        if let button = root as? NSButton { return [button] }
        return root.subviews.flatMap { buttons($0) }
    }
    func explainsUpdate(_ view: NSView, text: String) -> Bool {
        if let field = view as? NSTextField, field.stringValue.contains(text) { return true }
        return view.subviews.contains { explainsUpdate($0, text: text) }
    }
    func exercise(_ labels: [String: String], select: Bool, cancel: Bool) throws {
        func tr(_ key: String) -> String { labels[key] ?? key }
        let title = tr("Later synchronization runs automatically while this book is open and unlocked.")
        let action = tr(cancel ? "Cancel" : "Enable field synchronization")
        let warning = tr("Existing copies and unrelated local entries are not exported. Magnolie asks macOS only to update existing entries. If another app deletes an event at the same time, macOS may recreate it. Recurring events and unsupported fields are excluded. Removing the permission stops future synchronization.")
        var handled = false
        let timer = Timer(timeInterval: 0.1, repeats: true) { [self] timer in
            MainActor.assumeIsolated {
                guard let window = NSApplication.shared.modalWindow, let root = window.contentView else { return }
                timer.invalidate()
                precondition(explainsUpdate(root, text: warning))
                let controls = buttons(root)
                let options = controls.filter { $0.title == title }
                let actions = controls.filter { $0.title == action }
                precondition(options.count == 1 && actions.count == 1)
                let option = options[0]
                precondition(option.state == .off && option.isEnabled && !option.isHiddenOrHasHiddenAncestor)
                precondition(option.bounds.height > 0 && option.bounds.width > 0)
                if select { option.performClick(nil) }
                precondition(option.state == (select ? .on : .off))
                handled = true
                actions[0].performClick(nil)
            }
        }
        defer { timer.invalidate() }
        RunLoop.main.add(timer, forMode: .modalPanel)
        do {
            let choice = try confirmSynchronization(SystemAccountSync.Source(), count: 2, excluded: 1, tr: tr)
            precondition(handled && !cancel && choice == select)
        } catch let error as BetaError {
            precondition(handled && cancel && error.message == "System synchronization permission was not granted.")
        }
    }
}
@main struct Probe {
    @MainActor static func main() throws {
        alarm(100)
        let application = NSApplication.shared
        application.setActivationPolicy(.accessory)
        application.finishLaunching()
        var labels = try JSONDecoder().decode([String:[String:String]].self,
            from: Data(contentsOf: URL(fileURLWithPath: CommandLine.arguments[1])))
        precondition(labels.count == 19 && labels["en"] == nil)
        labels["en"] = [:]
        for language in labels.keys.sorted() {
            let modal = Modal(), table = labels[language]!
            try modal.exercise(table, select: false, cancel: false)
            try modal.exercise(table, select: true, cancel: false)
            try modal.exercise(table, select: true, cancel: true)
            print("CHOICE786 \(language) manual automatic cancel")
        }
        alarm(0)
    }
}
