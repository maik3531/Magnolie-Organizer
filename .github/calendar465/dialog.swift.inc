// #465: disposable hosted runner only. Insert immediately before application.run().
import Darwin

private final class Probe465 {
    let mode: String
    let directory: Int32
    let profile: URL
    let original: Data
    let deadline = ProcessInfo.processInfo.systemUptime + 45
    var clicks = 0
    var evaluating = false
    var filename: String { mode + ".json" }
    var inTime: Bool { ProcessInfo.processInfo.systemUptime < deadline }

    static func fail(_ reason: String) -> Never {
        fputs("465: \(reason)\n", stderr)
        Darwin._exit(78)
    }

    init() {
        let env = ProcessInfo.processInfo.environment
        guard env["GITHUB_ACTIONS"] == "true", env["RUNNER_ENVIRONMENT"] == "github-hosted",
              let name = env["MAGNOLIE_465_CASE"], ["cancel", "repair", "reopen"].contains(name),
              let temp = env["RUNNER_TEMP"], temp.hasPrefix("/"),
              let output = env["MAGNOLIE_465_OUTPUT"], output.hasPrefix("/") else { Self.fail("environment") }
        mode = name
        let root = URL(fileURLWithPath: temp, isDirectory: true).resolvingSymlinksInPath()
        let out = URL(fileURLWithPath: output, isDirectory: true).resolvingSymlinksInPath()
        guard root.path != "/", out.path.hasPrefix(root.path + "/") else { Self.fail("output location") }
        directory = open(output, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        var info = stat(), resolved = stat()
        guard directory >= 0, fstat(directory, &info) == 0, lstat(out.path, &resolved) == 0,
              info.st_dev == resolved.st_dev, info.st_ino == resolved.st_ino,
              info.st_uid == getuid(), info.st_mode & 0o077 == 0,
              flock(directory, LOCK_EX | LOCK_NB) == 0 else { Self.fail("private output directory") }
        let support = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask)
        guard support.count == 1 else { Self.fail("profile location") }
        profile = support[0].appendingPathComponent("io.gitlab.maik3531.MagnolieOrganizer.macOSBeta/organizer.json")
        guard profile.path == profile.resolvingSymlinksInPath().path,
              let bytes = try? AtomicStore.read(profile),
              Self.matches(bytes, repaired: name == "reopen") else { Self.fail("fixture") }
        original = bytes
        guard vacant() else { Self.fail("existing result") }
    }

    func vacant() -> Bool {
        var info = stat()
        return fstatat(directory, filename, &info, AT_SYMLINK_NOFOLLOW) == -1 && errno == ENOENT
    }

    static func matches(_ bytes: Data, repaired: Bool) -> Bool {
        typealias Row = [String: Any]
        let first = "fixture-retained-appointment", second = "fixture-removed-appointment"
        let other = "fixture-second-exception", kept = "fixture-task-kept", moved = "fixture-task-moved"
        guard let book = (try? JSONSerialization.jsonObject(with: bytes)) as? Row,
              book["futureProbe465"] as? String == "synthetic-calendar-pair-465",
              let rows = book["termine"] as? [Row], let tasks = book["aufgaben"] as? [Row],
              rows.count == (repaired ? 2 : 3), tasks.count == 2,
              Set(rows.compactMap { $0["id"] as? String }) == Set(repaired ? [first, other] : [first, second, other]),
              Set(tasks.compactMap { $0["id"] as? String }) == Set([kept, moved]) else { return false }
        for task in tasks {
            let owner = repaired || task["id"] as? String == kept ? first : second
            guard task["vonTermin"] as? String == owner else { return false }
        }
        for row in rows {
            guard let id = row["id"] as? String else { return false }
            if id != other && row["titel"] as? String != "Fixture appointment 465" { return false }
            let expected = tasks.filter { $0["vonTermin"] as? String == id }.compactMap { $0["id"] as? String }
            guard let links = (row["aufgaben"] ?? [String]()) as? [String],
                  links.sorted() == expected.sorted() else { return false }
        }
        return true
    }

    func publish() throws {
        let result: [String: Any] = ["case": mode, "pid": Int(getpid()), "clicks": clicks, "ready": true]
        let bytes = try JSONSerialization.data(withJSONObject: result)
        let tmp = "." + UUID().uuidString
        let fd = openat(directory, tmp, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, mode_t(0o600))
        guard fd >= 0 else { Self.fail("result staging") }
        defer { _ = unlinkat(directory, tmp, 0) }
        let handle = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
        try handle.write(contentsOf: bytes)
        try handle.synchronize()
        try handle.close()
        guard inTime, linkat(directory, tmp, directory, filename, 0) == 0 else {
            _ = unlinkat(directory, tmp, 0)
            Self.fail("exclusive publication")
        }
    }
}

extension Host {
    @MainActor private func button465(_ panel: NSWindow, repair: Bool) -> NSButton? {
        guard let root = panel.contentView, panel.isVisible, panel !== window else { return nil }
        func views(_ view: NSView) -> [NSView] {
            [view] + view.subviews.flatMap { views($0) }
        }
        let contents = views(root)
        let fields = contents.compactMap { $0 as? NSTextField }.filter { !$0.isHiddenOrHasHiddenAncestor }
        let buttons = contents.compactMap { $0 as? NSButton }
        let cancel = tr("Cancel"), confirm = tr("Back up and repair")
        guard fields.filter({ $0.stringValue == tr("Repair a duplicate appointment?") }).count == 1,
              fields.filter({ $0.stringValue.components(separatedBy: "\n").contains {
                  $0.components(separatedBy: " · ").first == "Fixture appointment 465"
              } }).count == 1,
              buttons.count == 2, cancel != confirm,
              buttons.allSatisfy({ $0.window === panel && $0.isEnabled && !$0.isHiddenOrHasHiddenAncestor }),
              let first = buttons.first(where: { $0.title == cancel }),
              let second = buttons.first(where: { $0.title == confirm }) else { return nil }
        // AppKit may stack or mirror the controls. Never infer order from subviews.
        if let alert = (first.target as? NSAlert) ?? (panel.delegate as? NSAlert) {
            guard alert.window === panel, alert.buttons.count == 2,
                  alert.buttons[0] === first, alert.buttons[1] === second else { return nil }
        } else if first.tag == 0 && second.tag == 0 {
            // This two-button alert leaves AppKit's first-button default unchanged.
            guard let cell = panel.defaultButtonCell, cell === first.cell,
                  first.keyEquivalent == "\r", second.keyEquivalent != "\r" else { return nil }
        } else {
            guard first.tag == NSApplication.ModalResponse.alertFirstButtonReturn.rawValue,
                  second.tag == NSApplication.ModalResponse.alertSecondButtonReturn.rawValue else { return nil }
        }
        return repair ? second : first
    }

    @MainActor @objc fileprivate func tick465(_ timer: Timer) {
        guard let p = timer.userInfo as? Probe465, p.inTime else { Probe465.fail("timeout") }
        if let panel = NSApp.modalWindow {
            guard p.mode != "reopen", p.clicks == 0, !p.evaluating, initialized,
                  calendarRepairPromptActive, canOfferCalendarRepair, store?.file.path == p.profile.path,
                  RunLoop.current.currentMode == .modalPanel,
                  let button = button465(panel, repair: p.mode == "repair"),
                  (try? AtomicStore.read(p.profile)) == p.original, p.vacant(),
                  NSApp.modalWindow === panel, p.inTime else { Probe465.fail("unexpected modal") }
            p.clicks = 1
            button.performClick(nil)
            return
        }
        guard !p.evaluating, initialized, !calendarRepairPromptActive, !restoring,
              let page = web, !page.isLoading, page.url?.standardizedFileURL == entry.standardizedFileURL,
              let text = plain else { return }
        let repaired = p.mode != "cancel"
        guard p.clicks == (p.mode == "reopen" ? 0 : 1), store?.file.path == p.profile.path,
              Probe465.matches(Data(text.utf8), repaired: repaired) else { Probe465.fail("host state") }
        let generation = documentGeneration
        p.evaluating = true
        // MacBeta.ready is set only after App.init returns. Also require no pending
        // native restore, restart or system sync. Read the actual normalized model.
        page.callAsyncJavaScript("""
            if (document.readyState !== 'complete' || window.MacBeta.calendarImportBlocked() !== false)
                return '';
            const d = window.OrganizerTest.daten();
            if (d.termine.some(t => t.alarme?.length) || d.aufgaben.some(a => a.erinnern))
                throw new Error('Unexpected fixture alarm');
            return JSON.stringify({futureProbe465:d.futureProbe465, termine:d.termine, aufgaben:d.aufgaben});
            """, arguments: [:], in: nil, in: .page) { result in
            guard p.inTime, NSApp.modalWindow == nil, !self.calendarRepairPromptActive,
                  !self.restoring, self.documentGeneration == generation, self.web === page,
                  page.url?.standardizedFileURL == self.entry.standardizedFileURL,
                  !page.isLoading, self.plain == text,
                  case .success(let value) = result, let json = value as? String else {
                Probe465.fail("WebKit state")
            }
            if json.isEmpty { p.evaluating = false; return }
            guard Probe465.matches(Data(json.utf8), repaired: repaired) else { Probe465.fail("live model") }
            timer.invalidate()
            do { try p.publish() } catch { Probe465.fail("result write") }
        }
    }
}

private let timer465 = Timer(timeInterval: 0.1, target: host, selector: #selector(Host.tick465(_:)),
                             userInfo: Probe465(), repeats: true)
RunLoop.main.add(timer465, forMode: .default)
RunLoop.main.add(timer465, forMode: .modalPanel)
