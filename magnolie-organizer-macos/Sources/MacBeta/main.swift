#if os(macOS)
import AppKit
import WebKit
import EventKit
import Contacts
import UserNotifications
import CoreFoundation
import BetaCore

final class Host: NSObject, NSApplicationDelegate, NSWindowDelegate, WKScriptMessageHandler,
                  WKNavigationDelegate, UNUserNotificationCenterDelegate {
    private let name = Bundle.main.object(forInfoDictionaryKey: "CFBundleDisplayName") as? String
        ?? "Magnolie Organizer macOS"
    private let printing = PrintHost()
    private let contributorBranding = ContributorBranding.load(from: Bundle.main.resourceURL)
    private lazy var communication = CommunicationLaunchBroker(system: CommunicationSystemLauncher())
    private var manual: ManualHost?
    private var noteFileImport: NoteFileImportHost?
    private var systemCalendarImport: SystemCalendarImportHost?
    private var appleNotesImport: AppleNotesImportHost?
    private var contactImport: SystemContactImportHost?
    private var reminderImport: SystemReminderImportHost?
    private var fileImport: FileImportHost?
    private var archivePickerActive = false
    private var systemSync: SystemAccountSyncHost?
    private var systemSyncAdmission = SystemAccountSyncAdmission()
    private var systemSyncBusy: Bool { systemSyncAdmission.activeRequestID != nil }
    private var systemSyncCandidate: SystemAccountSyncAdmission.Candidate?
    private var systemSyncRequestID: String? { systemSyncAdmission.activeRequestID }
    private var systemSyncScheduler = SystemAccountSyncScheduler()
    private var systemSyncTimer: Timer?
    private var systemSyncWakeAt: TimeInterval?
    private var systemSyncTerminating = false
    private var systemSyncSessionActive = true
    private var systemSyncSleeping = false
    private var systemSyncLifecycle = UUID()
    private var systemSyncBookEpoch: UUID?
    private var systemSyncAutomaticNotices: [String: String] = [:]
    private struct SystemSyncResult: Sendable {
        let ok: Bool, deferred: Bool, needsAttention: Bool
        let message: String?
        init(_ value: [String: Any]) {
            ok = value["ok"] as? Bool == true; deferred = value["deferred"] as? Bool == true
            needsAttention = value["needsAttention"] as? Bool == true
            message = value[ok ? "bericht" : "fehler"] as? String
        }
    }
    private var systemSyncFolderRequests = 0
    private var airPlay: AirPlayHost?
    private var window: NSWindow!
    private var menuBarItem: NSStatusItem?
    private static let menuBarPreference = "showOrganizerInMenuBar"
    private var web: WKWebView!
    private var store: AtomicStore!
    private var entry: URL!
    private var plain: String?
    private var ordinarySaveEpochPolicy: OrdinarySaveEpochPolicy?
    private var envelope: String?
    private var encryption: Encryption?
    private var initialized = false
    private var closePending = false
    private var closeApproved = false
    private var failureCount = 0
    private var unlockAfter = Date.distantPast
    private var notificationConsent = false
    private var schoolHolidayReceipts: SchoolHolidayReceiptStore?
    private var calendarReminderReceipts: CalendarReminderReceiptStore?
    private var calendarRepairPromptActive = false
    private var selection: BackupSelection?
    private enum RestoreState { case idle, activeIO, blockedRestartRequired }
    private var restoreState = RestoreState.idle
    private var restoring: Bool { restoreState != .idle }
    private var authenticatedOrigin: NativeBookRestore.AuthenticatedOrigin?
    private var documentGeneration = UUID()
    private var presentedFileBookGeneration: UUID?
    private var catalog: [String: String] = [:]
    private let systemAccounts = SystemAccounts()
    private var calendarDatabase: NormativeTimeZoneDatabase?
    private var davAccounts: DAVAccountService!
    private let davFileFolders = DAVFileFolderGrantStore()
    private var davFolderSelecting = false
    private var davFileCycle: Task<Void, Never>?

    func applicationWillFinishLaunching(_ notification: Notification) {
        // AppKit reports an initially inactive session before didFinishLaunching.
        let workspace = NSWorkspace.shared.notificationCenter
        for name in [NSWorkspace.willSleepNotification, NSWorkspace.didWakeNotification,
                     NSWorkspace.sessionDidResignActiveNotification, NSWorkspace.sessionDidBecomeActiveNotification] {
            workspace.addObserver(self, selector: #selector(systemSyncWorkspaceChanged(_:)), name: name, object: nil)
        }
        for name in [Notification.Name.EKEventStoreChanged, Notification.Name.CNContactStoreDidChange] {
            NotificationCenter.default.addObserver(self, selector: #selector(systemSyncSourceChanged(_:)), name: name, object: nil)
        }
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        do {
            guard let resources = Bundle.main.resourceURL else { throw BetaError("Application resources missing.") }
            calendarDatabase = try CalendarTimeContext.bundledDatabase(resources: resources)
            entry = resources.appendingPathComponent("UI/web/index.html")
            guard FileManager.default.fileExists(atPath: entry.path) else {
                throw BetaError("The application interface is missing.")
            }
            let support = try FileManager.default.url(for: .applicationSupportDirectory, in: .userDomainMask,
                                                     appropriateFor: nil, create: true)
            store = try AtomicStore(directory: support.appendingPathComponent("io.gitlab.maik3531.MagnolieOrganizer.macOSBeta"))
            davAccounts = DAVAccountService(configuration: try DAVAccountFileStore(directory: store.file.deletingLastPathComponent()))
            let configuration = WKWebViewConfiguration()
            configuration.websiteDataStore = .nonPersistent()
            do { try ProtectedCoffeeQR.install(in: configuration.userContentController, entry: entry) }
            catch { NSLog("Bundled Organizer QR unavailable: %@", error.localizedDescription) }
            let bridge = "macOSBeta" + UUID().uuidString.replacingOccurrences(of: "-", with: "")
            configuration.userContentController.add(self, name: bridge)
            configuration.userContentController.addUserScript(WKUserScript(
                source: "window.__MAGNOLIE_BRUECKE__ = '\(bridge)';",
                injectionTime: .atDocumentStart, forMainFrameOnly: true))
            web = WKWebView(frame: .zero, configuration: configuration)
            web.navigationDelegate = self
            window = NSWindow(contentRect: NSRect(x: 0, y: 0, width: 1200, height: 850),
                              styleMask: [.titled, .closable, .miniaturizable, .resizable], backing: .buffered, defer: false)
            window.title = name
            window.minSize = NSSize(width: 720, height: 550)
            window.contentView = web; window.delegate = self
            window.center(); window.makeKeyAndOrderFront(nil)
            menu()
            UNUserNotificationCenter.current().delegate = self
            web.loadFileURL(entry, allowingReadAccessTo: resources.appendingPathComponent("UI"))
            NSApp.activate(ignoringOtherApps: true)
        } catch { alert(error.localizedDescription); NSApp.terminate(nil) }
    }

    private func menu() {
        let root = NSMenu(), appItem = NSMenuItem(), appMenu = NSMenu()
        root.addItem(appItem); appItem.submenu = appMenu
        refreshMenuBarItem()
        appMenu.addItem(withTitle: tr("About") + " " + name,
                        action: #selector(NSApplication.orderFrontStandardAboutPanel(_:)), keyEquivalent: "").target = NSApp
        let menuBar = appMenu.addItem(withTitle: tr("Show in menu bar"), action: #selector(toggleMenuBar(_:)), keyEquivalent: "")
        menuBar.target = self
        menuBar.state = menuBarItem == nil ? .off : .on
        appMenu.addItem(withTitle: "Enable in-app notifications...", action: #selector(consent), keyEquivalent: "").target = self
        appMenu.addItem(withTitle: "List macOS calendars (read-only)...", action: #selector(calendars), keyEquivalent: "").target = self
        appMenu.addItem(withTitle: tr("Import macOS calendar appointments") + "…", action: #selector(startSystemCalendarImport), keyEquivalent: "").target = self
        appMenu.addItem(withTitle: "List macOS reminder lists (read-only)...", action: #selector(reminders), keyEquivalent: "").target = self
        appMenu.addItem(withTitle: tr("Copy macOS reminders") + "…", action: #selector(startReminderImport), keyEquivalent: "").target = self
        appMenu.addItem(withTitle: "macOS " + tr("Contacts") + "…", action: #selector(systemContacts), keyEquivalent: "").target = self
        appMenu.addItem(withTitle: tr("Copy macOS contacts") + "…", action: #selector(startContactImport), keyEquivalent: "").target = self
        appMenu.addItem(withTitle: "Import note files…", action: #selector(startNoteFileImport), keyEquivalent: "").target = self
        appMenu.addItem(withTitle: tr("Text copies from Apple Notes") + "…", action: #selector(startAppleNotesImport), keyEquivalent: "").target = self
        appMenu.addItem(withTitle: tr("iPhone screen mirroring") + "…", action: #selector(showAirPlay), keyEquivalent: "").target = self
        appMenu.addItem(.separator())
        appMenu.addItem(withTitle: tr("Quit") + " " + name, action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        let helpItem = NSMenuItem(), help = NSMenu(title: tr("Help"))
        root.addItem(helpItem); helpItem.submenu = help; NSApp.helpMenu = help
        help.addItem(withTitle: tr("Handbook"), action: #selector(openManual), keyEquivalent: "?").target = self
        let editItem = NSMenuItem(), edit = NSMenu(title: tr("Edit"))
        root.addItem(editItem); editItem.submenu = edit
        edit.addItem(withTitle: tr("Undo"), action: Selector(("undo:")), keyEquivalent: "z")
        let redo = edit.addItem(withTitle: tr("Redo"), action: Selector(("redo:")), keyEquivalent: "z")
        redo.keyEquivalentModifierMask = [.command, .shift]
        edit.addItem(withTitle: tr("Cut"), action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        edit.addItem(withTitle: tr("Copy"), action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        edit.addItem(withTitle: tr("Paste"), action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        edit.addItem(withTitle: tr("Select all"), action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        NSApp.mainMenu = root
    }

    @objc private func toggleMenuBar(_ sender: NSMenuItem) {
        UserDefaults.standard.set(menuBarItem == nil, forKey: Self.menuBarPreference)
        refreshMenuBarItem()
        sender.state = menuBarItem == nil ? .off : .on
    }

    private func refreshMenuBarItem() {
        guard UserDefaults.standard.bool(forKey: Self.menuBarPreference) else {
            if let item = menuBarItem { NSStatusBar.system.removeStatusItem(item) }
            menuBarItem = nil
            return
        }
        let item = menuBarItem ?? NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        item.button?.image = NSImage(systemSymbolName: "book.closed", accessibilityDescription: name)
        item.button?.toolTip = name
        let actions = NSMenu(title: name)
        actions.addItem(withTitle: tr("Open organizer"), action: #selector(showOrganizerFromMenuBar), keyEquivalent: "").target = self
        actions.addItem(.separator())
        actions.addItem(withTitle: tr("Quit") + " " + name, action: #selector(NSApplication.terminate(_:)), keyEquivalent: "").target = NSApp
        item.menu = actions
        menuBarItem = item
    }

    @objc private func showOrganizerFromMenuBar() {
        if window.isMiniaturized { window.deminiaturize(nil) }
        window.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    private func tr(_ text: String) -> String { catalog[text] ?? text }
    @objc private func showAirPlay() {
        guard plain != nil, !restoring, !closePending else { alert("Unlock first."); return }
        if airPlay == nil {
            airPlay = AirPlayHost(profileDirectory: store.file.deletingLastPathComponent(), mayStart: { [weak self] in
                guard let self else { return false }
                return self.plain != nil && !self.restoring && !self.closePending
            }, translate: { [weak self] in self?.tr($0) ?? $0 })
        }
        airPlay?.show()
    }
    private func regional(_ text: String?) -> [String: Any] {
        let root = text.flatMap { try? Document.plain($0) }
        return (root?["einstellungen"] as? [String: Any])?["regional"] as? [String: Any] ?? [:]
    }
    private func localize(_ preferences: [String: Any]) {
        var language = preferences["language"] as? String ?? "system"
        if language == "system" { language = Locale.preferredLanguages.first ?? "en" }
        language = language.replacingOccurrences(of: "_", with: "-").lowercased()
        if language.hasPrefix("zh") { language = "zh-cn" }
        let path = Bundle.main.resourceURL?.appendingPathComponent("UI/native-i18n.json")
        let all = path.flatMap { try? Data(contentsOf: $0) }.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: [String: String]]
        catalog = all?[language] ?? all?[String(language.split(separator: "-").first ?? "en")] ?? [:]
        menu()
    }
    private func alert(_ message: String) {
        let alert = NSAlert(); alert.messageText = name; alert.informativeText = tr(message)
        alert.runModal()
    }
    @objc private func consent() {
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { granted, _ in
            DispatchQueue.main.async {
                self.notificationConsent = granted
                self.alert(granted ? "Notifications enabled for this session, while the app is open and unlocked. " +
                           "Notification text can appear on the macOS lock screen. No wake or closed-app scheduling."
                           : "Notification permission was not granted. No system notifications will be sent.")
            }
        }
    }
    @objc private func calendars() { listSystemSources(.events) }
    @objc private func reminders() { listSystemSources(.reminders) }
    @objc private func systemContacts() { listSystemSources(.contacts) }
    private func listSystemSources(_ kind: SystemSourcePolicy.Kind) {
        guard plain != nil, !restoring else { alert("Unlock first."); return }
        let generation = documentGeneration
        Task {
            do {
                try await systemAccounts.requestAccess(kind)
                let status = try await systemAccounts.status()
                let key = kind == .contacts ? "adressbuecher" : "kalender"
                let sources = (status[key] as? [[String: Any]] ?? []).filter {
                    kind == .contacts || $0["art"] as? String == kind.rawValue
                }
                let names = sources.compactMap { $0["name"] as? String }.sorted()
                DispatchQueue.main.async {
                    guard self.plain != nil, !self.restoring, self.documentGeneration == generation else { return }
                    self.alert(names.isEmpty ? "No accessible sources in this macOS service." :
                        "macOS sources (discovery only; full synchronization is not yet enabled):\n\n" + names.joined(separator: "\n"))
                }
            } catch {
                DispatchQueue.main.async { self.alert(error.localizedDescription) }
            }
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor navigationAction: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let allowed = navigationAction.targetFrame?.isMainFrame == true &&
            navigationAction.request.url?.standardizedFileURL == entry.standardizedFileURL &&
            navigationAction.navigationType == .other && !initialized
        decisionHandler(allowed ? .allow : .cancel)
    }
    private func invalidateRestoreUI() {
        suspendAutomaticSystemSync()
        airPlay?.suspend()
        davAccounts?.invalidateBookAdmission()
        davFileCycle?.cancel()
        if restoreState != .activeIO { restoreState = .blockedRestartRequired }
    }
    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        invalidateRestoreUI()
        plain = nil; ordinarySaveEpochPolicy = nil; encryption = nil; authenticatedOrigin = nil; documentGeneration = UUID()
        alert("WebKit stopped. Unsaved changes may be lost. Disk data was not replaced with an empty document. Restart the application.")
    }
    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        alert("The generated UI could not load. No document was initialized.")
    }
    func userContentController(_ userContentController: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.frameInfo.isMainFrame, message.webView === web,
              message.frameInfo.request.url?.standardizedFileURL == entry.standardizedFileURL,
              web.url?.standardizedFileURL == entry.standardizedFileURL, let raw = message.body as? String else { return }
        do { try dispatch(Request(raw)) }
        catch {
            // Never interpolate or log raw payloads, passwords, keys or personal record values.
            let fields = (try? Document.object(raw)) ?? [:]
            let command = fields["cmd"] as? String ?? "invalid"
            let message = command == "entsperren" && restoreState != .blockedRestartRequired
                ? "Unlock failed: wrong password or damaged/unsupported data." : tr(error.localizedDescription)
            var result: [String: Any] = ["ok": false, "fehler": message, "cmd": command]
            if command == Command.sicherung_wiederherstellen.rawValue || command == Command.macos_gesamtarchiv_importieren.rawValue {
                if restoreState == .blockedRestartRequired { result["restartRequired"] = true }
                else if restoreState == .activeIO || archivePickerActive { result["restoreInProgress"] = true }
            }
            if let id = fields["id"] as? NSNumber { result["id"] = id }
            if let token = fields["token"] as? String { result["token"] = token }
            if let requestID = fields["requestId"] as? String, requestID.utf8.count <= 1024 { result["requestId"] = requestID }
            if command == "import", fields["art"] as? String == "ics",
               let token = fields["schulferienToken"] as? String, !token.isEmpty, token.utf8.count <= 1024,
               !token.unicodeScalars.contains(where: { $0.value < 32 || $0.value == 127 }) {
                result["art"] = "ics"; result["schulferienToken"] = token
            }
            if command == "entsperren" && restoreState != .blockedRestartRequired {
                failureCount += 1
                if failureCount >= 3 { unlockAfter = Date().addingTimeInterval(300); failureCount = 0 }
                result["wartet"] = max(0, Int(ceil(unlockAfter.timeIntervalSinceNow)))
            }
            if let regionalFailure = RegionalSettingsTransaction.failure(requestFields: fields, message: message) {
                send("failure", regionalFailure)
            } else if ["dav_originale_freigaben_status", "dav_originale_freigabe"].contains(command), plain != nil, !restoring {
                var payload: [String: Any] = ["ok": false, "errorCode": "invalid_request"]
                payload["requestId"] = result["requestId"]
                send("davOriginaleErgebnis", payload)
            } else if ["baum_briefkasten_status", "baum_briefkasten_speichern", "baum_briefkasten_pruefen", "baum_dav_pruefen"].contains(command), plain != nil {
                accountFailure(command: command, code: "invalid_request", message: message, requestID: result["requestId"] as? String)
            } else { send("failure", result) }
        }
    }
    private func send(_ method: String, _ payload: Any = [:], onReceive: ((Any) -> Void)? = nil) {
        let generation = documentGeneration
        let script = onReceive == nil ? "window.MacBeta.receive(method, payload)" : "return window.MacBeta.receive(method, payload)"
        web.callAsyncJavaScript(script,
                                 arguments: ["method": method, "payload": payload], in: nil, in: .page) { result in
            guard self.documentGeneration == generation else { return }
            if case .failure = result {
                self.invalidateRestoreUI()
                self.plain = nil; self.ordinarySaveEpochPolicy = nil; self.encryption = nil; self.authenticatedOrigin = nil; self.documentGeneration = UUID()
                self.alert("UI response failed. Further saves are blocked; restart and inspect the retained file.")
            } else if case .success(let value) = result {
                onReceive?(value)
            }
        }
    }
    private func accountCallback(_ command: String) -> String {
        ["baum_briefkasten_status": "baumBriefkastenStatus", "baum_briefkasten_speichern": "baumBriefkastenGespeichert",
         "baum_briefkasten_pruefen": "baumBriefkastenPruefung", "baum_dav_pruefen": "baumDavPruefung"][command]!
    }
    private func accountFailure(command: String, code: String, message: String, requestID: String?) {
        let generation = documentGeneration
        Task { @MainActor in
            let current = await self.davAccounts.status()
            var payload = current.payload(requestID: requestID, persisted: command == "baum_briefkasten_speichern" ? false : nil)
            payload["ok"] = false; payload["fehler"] = message; payload["fehlerCode"] = code
            if command == "baum_dav_pruefen" { payload["errorCode"] = code; payload["reachable"] = false; payload["partial"] = false }
            guard self.plain != nil, !self.restoring, self.documentGeneration == generation else { return }
            self.send(self.accountCallback(command), payload)
        }
    }

    @MainActor private func fileFolderRequest(_ request: Request) throws {
        guard plain != nil, !restoring, !closePending, !systemSyncBusy else { throw DAVAccountError.conflict }
        let bookSession = try davAccounts.captureFileBookSession()
        let generation = documentGeneration
        let revision = request.text("expectedRevision")
        let requestID = request.text("requestId")
        let selecting = request.text("action") == "select"
        if selecting {
            guard !davFolderSelecting else { throw DAVAccountError.conflict }
            davFolderSelecting = true
        }
        // Keep automatic admission from suppressing an outstanding folder reply.
        systemSyncFolderRequests += 1
        Task { @MainActor in
            defer { self.systemSyncFolderRequests -= 1 }
            defer { if selecting { self.davFolderSelecting = false } }
            var result: [String: Any] = ["requestId": requestID, "revision": revision]
            do {
                if request.command == .dav_originale_freigaben_status {
                    let statuses = try await self.davAccounts.fileFolderStatuses(expectedRevision: revision, bookSession: bookSession,
                                                                                folders: self.davFileFolders)
                    result["folders"] = Dictionary(uniqueKeysWithValues: statuses.map { ($0.key.rawValue, self.fileFolderPayload($0.value)) })
                } else {
                    let direction = DAVFileFolderDirection(rawValue: request.text("lane"))!
                    let editor = UUID(uuidString: request.text("expectedFolderRevision"))
                    let status: DAVFileFolderGrantStatus?
                    if selecting {
                        status = try await self.davAccounts.chooseAndSaveFileFolder(request.fields["remote"] as! [String], direction: direction,
                            expectedRevision: revision, expectedFolderRevision: editor, bookSession: bookSession, folders: self.davFileFolders,
                            select: { [weak self] in
                                guard let self else { throw DAVAccountError.conflict }
                                return try await self.chooseFileFolder(generation: generation, revision: revision, requestID: requestID)
                            })
                    } else if request.text("action") == "deletions" {
                        let enabled = request.fields["applyDeletions"] as! Bool
                        try await self.requireFileFolderDeletionEditor(generation: generation, revision: revision,
                            requestID: requestID, direction: direction, editor: editor!, enabled: enabled)
                        status = try await self.davAccounts.setFileFolderApplyDeletions(enabled, direction: direction,
                            expectedRevision: revision, expectedFolderRevision: editor!, bookSession: bookSession, folders: self.davFileFolders)
                    } else {
                        status = try await self.davAccounts.revokeFileFolder(direction, expectedRevision: revision, expectedFolderRevision: editor!,
                            bookSession: bookSession, folders: self.davFileFolders)
                    }
                    result["lane"] = direction.rawValue
                    if let status { result["folder"] = self.fileFolderPayload(status) }
                    else { result["cancelled"] = true }
                }
                result["ok"] = true
            } catch {
                result["ok"] = false
                result["errorCode"] = (error as? DAVFileFolderGrantError) == .staleEditor ? "conflict" : DAVAccountService.code(error)
            }
            guard self.fileFolderDocumentIsCurrent(generation) else { return }
            self.send("davOriginaleErgebnis", result)
        }
    }

    @MainActor private func fileFolderDocumentIsCurrent(_ generation: UUID) -> Bool {
        self.documentGeneration == generation && plain != nil && !restoring && !closePending && !systemSyncBusy
    }

    @MainActor private func chooseFileFolder(generation: UUID, revision: String, requestID: String) async throws -> URL? {
        try await requireFileFolderPicker(generation: generation, revision: revision, requestID: requestID)
        guard window.attachedSheet == nil else { throw DAVAccountError.conflict }
        let panel = NSOpenPanel()
        panel.title = tr("Choose folder …")
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.allowsMultipleSelection = false
        panel.resolvesAliases = false
        let selected: URL? = await withCheckedContinuation { continuation in
            panel.beginSheetModal(for: window) { response in
                continuation.resume(returning: response == .OK ? panel.url : nil)
            }
        }
        try await requireFileFolderPicker(generation: generation, revision: revision, requestID: requestID)
        return selected
    }

    @MainActor private func requireFileFolderPicker(generation: UUID, revision: String, requestID: String) async throws {
        guard fileFolderDocumentIsCurrent(generation) else { throw DAVAccountError.conflict }
        let current: Any = try await withCheckedThrowingContinuation { continuation in
            web.callAsyncJavaScript("return window.MacBeta.fileFolderPickerCurrent(requestID, revision)",
                arguments: ["requestID": requestID, "revision": revision], in: nil, in: .page) { (result: Result<Any, Error>) in
                    continuation.resume(with: result)
                }
        }
        guard current as? Bool == true, fileFolderDocumentIsCurrent(generation) else { throw DAVAccountError.conflict }
    }

    private func fileFolderPayload(_ status: DAVFileFolderGrantStatus) -> [String: Any] {
        ["revision": status.revision?.uuidString as Any? ?? NSNull(), "configured": status.configured,
         "available": status.folderAvailable, "remote": status.remoteComponents as Any? ?? NSNull(),
         "applyDeletions": status.applyDeletions]
    }

    @MainActor private func requireFileFolderDeletionEditor(generation: UUID, revision: String, requestID: String,
        direction: DAVFileFolderDirection, editor: UUID, enabled: Bool) async throws {
        guard fileFolderDocumentIsCurrent(generation) else { throw DAVAccountError.conflict }
        let current: Any = try await withCheckedThrowingContinuation { continuation in
            web.callAsyncJavaScript("return window.MacBeta.fileFolderDeletionCurrent(requestID, revision, lane, editor, enabled)",
                arguments: ["requestID": requestID, "revision": revision, "lane": direction.rawValue, "editor": editor.uuidString, "enabled": enabled],
                in: nil, in: .page) { (result: Result<Any, Error>) in continuation.resume(with: result) }
        }
        guard current as? Bool == true, fileFolderDocumentIsCurrent(generation) else { throw DAVAccountError.conflict }
    }
    private func initialize(_ text: String?, new: Bool = false, locked: Bool = false) throws {
        suspendAutomaticSystemSync()
        documentGeneration = UUID()
        presentedFileBookGeneration = nil
        let generation = documentGeneration
        let data: Any = try text.map { try Document.plain($0) } ?? [:]
        // Routing hint from native loaded bytes; begin() independently verifies
        // the actual saved epoch before any automatic provider read or write.
        systemSyncBookEpoch = ((data as? [String: Any])?["syncEpoch"] as? String).flatMap(UUID.init(uuidString:))
        systemSyncAutomaticNotices.removeAll()
        let preferences = regional(text)
        let manualVersion: String? = Bundle.main.resourceURL.flatMap {
            try? ManualContent(root: $0.appendingPathComponent("UI/manual")).version
        }
        let regionalPayload: [String: Any] = preferences.isEmpty ? ["language": "system"] : preferences
        localize(preferences)
        var payload: [String: Any] = [
            "neu": new, "echterErststart": new, "gesperrt": locked,
            "kennwort": encryption != nil, "trayVerfuegbar": false,
            "handbuchInstalliert": manualVersion != nil, "contributorAktiv": contributorBranding != nil
        ]
        payload["daten"] = data
        payload["regional"] = regionalPayload
        payload["datenPfad"] = store.file.path
        payload["handbuchVersion"] = manualVersion ?? ""
        guard !locked else { send("init", payload); return }
        systemSyncScheduler.ensurePoll(now: ProcessInfo.processInfo.systemUptime)
        planSystemSyncWake()
        payload["calendarDurableReceipts"] = true
        if let text { payload["calendarSavedRevision"] = CalendarReminderReceiptRequest.revision(of: text) }
        payload["davFileBookPresentation"] = generation.uuidString
        send("init", payload) { [weak self] value in
            Task { @MainActor in
                guard let self, value as? String == generation.uuidString, self.fileFolderDocumentIsCurrent(generation) else { return }
                self.presentedFileBookGeneration = generation
                self.admitPresentedFileBook()
                self.requestAutomaticSystemSync()
            }
        }
    }

    @MainActor private func admitPresentedFileBook() {
        guard let presentation = presentedFileBookGeneration, fileFolderDocumentIsCurrent(presentation), let plain else { return }
        do {
            let book = try NativeBookRestore.prepareInitialFileBook(store: store, loadedPlain: plain, encryption: encryption,
                presentationID: presentation)
            try davAccounts.completeInitialFileBook(book, presentationID: presentation)
            presentedFileBookGeneration = nil
            startDAVFileCycle()
        } catch {
            // A new book can be presented before its first confirmed native save.
            // File-folder access remains closed until there is durable evidence.
        }
    }

    @MainActor private func startDAVFileCycle() {
        let generation = documentGeneration
        guard davFileCycle == nil, !closeApproved, fileFolderDocumentIsCurrent(generation),
              let accounts = davAccounts, let book = try? accounts.captureFileBookSession() else { return }
        let directory = store.file.deletingLastPathComponent()
        let folders = davFileFolders
        davFileCycle = Task { @MainActor [weak self] in
            // Keep the task occupied until the current pass actually unwinds.
            defer {
                self?.davFileCycle = nil
                if Task.isCancelled { self?.startDAVFileCycle() }
            }
            while !Task.isCancelled, self?.fileFolderDocumentIsCurrent(generation) == true {
                do {
                    try await accounts.syncFileFolders(bookSession: book, folders: folders, profileDirectory: directory)
                } catch {
                    // A later wake retries only from persisted, admitted stages.
                }
                do { try await Task.sleep(nanoseconds: 300 * 1_000_000_000) }
                catch { return }
            }
        }
    }
    @objc private func startNoteFileImport() {
        web.evaluateJavaScript("window.App?.macOSBetaStartNoteImport()")
    }
    @objc private func startSystemCalendarImport() {
        guard plain != nil, !restoring, !closePending else { alert("Unlock first."); return }
        web.evaluateJavaScript("window.App?.macOSBetaStartCalendarImport()")
    }
    @objc private func startAppleNotesImport() {
        guard plain != nil, !restoring, !closePending else { alert("Unlock first."); return }
        web.evaluateJavaScript("window.App?.macOSBetaStartAppleNotesImport()")
    }
    @objc private func startContactImport() {
        guard plain != nil, !restoring, !closePending else { alert("Unlock first."); return }
        web.evaluateJavaScript("window.App?.macOSBetaStartContactImport()")
    }
    @objc private func startReminderImport() {
        guard plain != nil, !restoring, !closePending else { alert("Unlock first."); return }
        web.evaluateJavaScript("window.App?.macOSBetaStartReminderImport()")
    }
    private func importSettings(database: NormativeTimeZoneDatabase) throws -> [String: String] {
        let preferences = regional(plain)
        var language = preferences["language"] as? String ?? "system"
        if language == "system" { language = Locale.preferredLanguages.first ?? "en" }
        language = language.replacingOccurrences(of: "_", with: "-").lowercased()
        if language.hasPrefix("zh") { language = "zh-cn" }
        let requestedZone = preferences["timeZone"] as? String ?? "system"
        let zone = requestedZone == "system" || requestedZone.isEmpty ? TimeZone.current.identifier : requestedZone
        _ = try database.named(zone)
        let country = preferences["homeCountry"] as? String ?? "DE"
        guard Locale.isoRegionCodes.contains(country) else { throw BetaError("Invalid home country for import.") }
        return ["language": language, "timeZone": zone, "homeCountry": country]
    }

    private func importFile(_ request: Request) throws {
        guard plain != nil, !restoring, !closePending, !systemSyncBusy, let database = calendarDatabase else {
            throw BetaError("File import is not available while the document is locked or closing.")
        }
        let generation = documentGeneration, format = request.text("art")
        Task { @MainActor in
            // Release explicit source intent even when the host declines before
            // prepare (busy, locked, changed document). Successful cleanup is
            // idempotent; the callback cannot classify or import any records.
            defer {
                if self.documentGeneration == generation, format == "ics",
                   let token = request.fields["schulferienToken"] as? String {
                    self.send("importErgebnis", ["art": "ics", "abgebrochen": true, "schulferienToken": token])
                }
            }
            let current = { [weak self] in
                guard let self else { return false }
                return self.plain != nil && !self.restoring && !self.closePending && !self.systemSyncBusy && self.documentGeneration == generation
            }
            guard current() else { return }
            if self.fileImport == nil { self.fileImport = FileImportHost() }
            await self.fileImport!.begin(format: format, wasteToken: request.fields["muellToken"] as? String,
                bundle: Bundle.main.bundleURL, isCurrent: current, settings: {
                    guard current() else { throw BetaError("The document changed. Start the file import again.") }
                    return try self.importSettings(database: database)
                }, prepare: {
                    guard current() else { throw BetaError("The document changed. Start the file import again.") }
                    return try await self.fileImportUI("return await window.App.macOSBetaPrepareFileImport(format, schulferienToken);",
                        arguments: ["format": format, "schulferienToken": request.fields["schulferienToken"] as? String ?? ""])
                }, commit: { payload, token in
                    guard current() else { throw BetaError("The document changed. Start the file import again.") }
                    return try await self.fileImportUI("return await window.App.macOSBetaCommitFileImport(payload, token);", arguments: ["payload": payload, "token": token])
                }, cancel: { token in
                    guard self.documentGeneration == generation else { return }
                    _ = try? await self.fileImportUI("return window.App.macOSBetaCancelFileImport(token);", arguments: ["token": token])
                }, translate: { self.tr($0) })
        }
    }

    private func importArchive() throws {
        guard let loaded = plain, let database = calendarDatabase, !closePending, !davFolderSelecting,
              fileImport?.active != true, noteFileImport?.active != true, systemCalendarImport?.active != true,
              appleNotesImport?.active != true, contactImport?.active != true, reminderImport?.active != true else {
            throw BetaError("The complete archive import is not available while the book is locked, closing or busy.")
        }
        let generation = documentGeneration
        archivePickerActive = true
        Task { @MainActor in
            defer { self.archivePickerActive = false }
            let current = {
                self.documentGeneration == generation && !self.restoring && !self.closePending &&
                    self.plain.map { $0.utf8.elementsEqual(loaded.utf8) } == true
            }
            do {
                let host = ArchiveImportHost()
                let checked = try await host.begin(bundle: Bundle.main.bundleURL, isCurrent: current,
                    settings: { try self.importSettings(database: database) }, translate: { self.tr($0) })
                guard current() else { return }
                guard let checked else {
                    self.send("macOSBetaArchiveImportResult", ["cancelled": true]); return
                }
                try self.startBookRestore(command: .macos_gesamtarchiv_importieren) { transition in
                    try NativeBookRestore.prepareArchive(store: self.store, transition: transition, checked: checked,
                        loadedPlain: loaded, currentEncryption: self.encryption, authenticatedOrigin: self.authenticatedOrigin,
                        read: ArchiveImportHost.readSelected)
                }
            } catch {
                guard current() else { return }
                self.send("failure", ["cmd": Command.macos_gesamtarchiv_importieren.rawValue, "ok": false,
                                      "fehler": self.tr(error.localizedDescription)])
            }
        }
    }
    @MainActor private func fileImportUI(_ script: String, arguments: [String: Any]) async throws -> [String: Any] {
        let guarded = "try { " + script + " } catch (error) { return { fileImportError: String(error?.message || error).slice(0, 4096) }; }"
        let value: Any = try await withCheckedThrowingContinuation { continuation in
            web.callAsyncJavaScript(guarded, arguments: arguments, in: nil, in: .page) { (result: Result<Any, Error>) in
                continuation.resume(with: result)
            }
        }
        guard let result = value as? [String: Any] else { throw BetaError("Invalid file import response.") }
        if let message = result["fileImportError"] as? String { throw BetaError(message) }
        return result
    }
    private func importReminders() throws {
        guard plain != nil, !restoring, !closePending, !systemSyncBusy, let database = calendarDatabase else {
            throw BetaError("Reminder copying is not available while the document is locked or closing.")
        }
        let generation = documentGeneration
        let requestedZone = regional(plain)["timeZone"] as? String ?? "system"
        let systemZone = TimeZone.current.identifier
        let displayZone = requestedZone.isEmpty || requestedZone == "system" ? systemZone : requestedZone
        let context = try CalendarTimeContext(database: database, systemIdentifier: systemZone)
        Task { @MainActor in
            let current = { [weak self] in
                guard let self else { return false }
                return self.plain != nil && !self.restoring && !self.closePending && !self.systemSyncBusy && self.documentGeneration == generation &&
                    (self.regional(self.plain)["timeZone"] as? String ?? "system") == requestedZone && TimeZone.current.identifier == systemZone
            }
            guard current() else { return }
            if self.reminderImport == nil { self.reminderImport = SystemReminderImportHost() }
            await self.reminderImport!.begin(accounts: self.systemAccounts, context: context, displayTimeZone: displayZone,
                isCurrent: current, translate: { self.tr($0) },
                prepare: { payload in
                    guard current() else { throw BetaError("The document or timezone changed. Start the reminder copy again.") }
                    return try await self.reminderImportUI("return window.App.macOSBetaPrepareReminderImport(payload);", arguments: ["payload": payload])
                }, commit: { token in
                    guard current() else { throw BetaError("The document or timezone changed. Start the reminder copy again.") }
                    return try await self.reminderImportUI("return await window.App.macOSBetaCommitReminderImport(token);", arguments: ["token": token])
                }, cancel: { token in
                    guard self.documentGeneration == generation else { return }
                    _ = try? await self.reminderImportUI("return window.App.macOSBetaCancelReminderImport(token);", arguments: ["token": token])
                })
        }
    }
    @MainActor private func reminderImportUI(_ script: String, arguments: [String: Any]) async throws -> [String: Any] {
        let guarded = "try { " + script + " } catch (error) { return { reminderImportError: String(error?.message || error).slice(0, 2048) }; }"
        let value: Any = try await withCheckedThrowingContinuation { continuation in
            web.callAsyncJavaScript(guarded, arguments: arguments, in: nil, in: .page) { (result: Result<Any, Error>) in
                continuation.resume(with: result)
            }
        }
        guard let result = value as? [String: Any] else { throw BetaError("The reminder preview is invalid.") }
        if let message = result["reminderImportError"] as? String {
            if message.hasPrefix("Task copies were added, but saving was not confirmed.") {
                throw BetaError("Task copies were added, but saving was not confirmed. Check and save the pending changes before importing again.")
            }
            if message.hasPrefix("Imported tasks remain unsaved.") {
                throw BetaError("Imported tasks remain unsaved. Save the pending changes before importing again.")
            }
            throw BetaError(String(message.prefix(2048)))
        }
        return result
    }
    private func importContacts() throws {
        guard plain != nil, !restoring, !closePending, !systemSyncBusy else {
            throw BetaError("Contact copying is not available while the document is locked or closing.")
        }
        let generation = documentGeneration
        Task { @MainActor in
            let current = { [weak self] in
                guard let self else { return false }
                return self.plain != nil && !self.restoring && !self.closePending && !self.systemSyncBusy && self.documentGeneration == generation
            }
            guard current() else { return }
            if self.contactImport == nil { self.contactImport = SystemContactImportHost() }
            await self.contactImport!.begin(accounts: self.systemAccounts, isCurrent: current, translate: { self.tr($0) },
                prepare: { payload in
                    guard current() else { throw BetaError("The document changed. Start the contact copy again.") }
                    return try await self.contactImportUI("return window.App.macOSBetaPrepareContactImport(payload);", arguments: ["payload": payload])
                }, commit: { token in
                    guard current() else { throw BetaError("The document changed. Start the contact copy again.") }
                    return try await self.contactImportUI("return await window.App.macOSBetaCommitContactImport(token);", arguments: ["token": token])
                }, cancel: { token in
                    guard self.documentGeneration == generation else { return }
                    _ = try? await self.contactImportUI("return window.App.macOSBetaCancelContactImport(token);", arguments: ["token": token])
                })
        }
    }
    @MainActor private func contactImportUI(_ script: String, arguments: [String: Any]) async throws -> [String: Any] {
        let guarded = "try { " + script + " } catch (error) { return { contactImportError: String(error?.message || error).slice(0, 2048) }; }"
        let value: Any = try await withCheckedThrowingContinuation { continuation in
            web.callAsyncJavaScript(guarded, arguments: arguments, in: nil, in: .page) { (result: Result<Any, Error>) in
                continuation.resume(with: result)
            }
        }
        guard let result = value as? [String: Any] else { throw BetaError("The contact preview is invalid.") }
        if let message = result["contactImportError"] as? String {
            if message.hasPrefix("Contact copies were added, but saving was not confirmed.") {
                throw BetaError("Contact copies were added, but saving was not confirmed. Check and save the pending changes before importing again.")
            }
            if message.hasPrefix("Imported contacts remain unsaved.") {
                throw BetaError("Imported contacts remain unsaved. Save the pending changes before importing again.")
            }
            throw BetaError(String(message.prefix(2048)))
        }
        return result
    }
    private func importAppleNotes() throws {
        guard plain != nil, !restoring, !closePending, !systemSyncBusy else {
            throw BetaError("Apple Notes import is not available while the document is locked or closing.")
        }
        let generation = documentGeneration
        Task { @MainActor in
            let current = { [weak self] in
                guard let self else { return false }
                return self.plain != nil && !self.restoring && !self.closePending && !self.systemSyncBusy && self.documentGeneration == generation
            }
            guard current() else { return }
            if self.appleNotesImport == nil { self.appleNotesImport = AppleNotesImportHost() }
            await self.appleNotesImport!.begin(isCurrent: current, translate: { self.tr($0) },
                prepare: { payload in
                    guard current() else { throw BetaError("The document changed. Start the Apple Notes import again.") }
                    return try await self.appleNotesImportUI("return window.App.macOSBetaPrepareAppleNotesImport(payload);", arguments: ["payload": payload])
                }, commit: { token in
                    guard current() else { throw BetaError("The document changed. Start the Apple Notes import again.") }
                    return try await self.appleNotesImportUI("return await window.App.macOSBetaCommitAppleNotesImport(token);", arguments: ["token": token])
                }, cancel: { token in
                    guard self.documentGeneration == generation else { return }
                    _ = try? await self.appleNotesImportUI("return window.App.macOSBetaCancelAppleNotesImport(token);", arguments: ["token": token])
                })
        }
    }
    @MainActor private func appleNotesImportUI(_ script: String, arguments: [String: Any]) async throws -> [String: Any] {
        let guarded = "try { " + script + " } catch (error) { return { appleNotesImportError: String(error?.message || error).slice(0, 2048) }; }"
        let value: Any = try await withCheckedThrowingContinuation { continuation in
            web.callAsyncJavaScript(guarded, arguments: arguments, in: nil, in: .page) { (result: Result<Any, Error>) in
                continuation.resume(with: result)
            }
        }
        guard let result = value as? [String: Any] else { throw BetaError("The Apple Notes preview is invalid.") }
        if let message = result["appleNotesImportError"] as? String {
            if message.hasPrefix("Note copies were added, but saving was not confirmed.") {
                throw BetaError("Note copies were added, but saving was not confirmed. Check and save the pending changes before importing again.")
            }
            if message.hasPrefix("Imported notes remain unsaved.") {
                throw BetaError("Imported notes remain unsaved. Save the pending changes before importing again.")
            }
            throw BetaError(String(message.prefix(2048)))
        }
        return result
    }
    private func importSystemCalendar() throws {
        guard plain != nil, !restoring, !closePending, !systemSyncBusy, let database = calendarDatabase else {
            throw BetaError("Calendar import is not available while the document is locked or closing.")
        }
        let generation = documentGeneration
        let requestedZone = regional(plain)["timeZone"] as? String ?? "system"
        let systemZone = TimeZone.current.identifier
        let displayZone = requestedZone.isEmpty || requestedZone == "system" ? systemZone : requestedZone
        let context = try CalendarTimeContext(database: database, systemIdentifier: systemZone)
        Task { @MainActor in
            let current = { [weak self] in
                guard let self else { return false }
                return self.plain != nil && !self.restoring && !self.closePending && !self.systemSyncBusy && self.documentGeneration == generation &&
                    (self.regional(self.plain)["timeZone"] as? String ?? "system") == requestedZone && TimeZone.current.identifier == systemZone
            }
            guard current() else { return }
            if self.systemCalendarImport == nil { self.systemCalendarImport = SystemCalendarImportHost() }
            await self.systemCalendarImport!.begin(accounts: self.systemAccounts, context: context, displayTimeZone: displayZone,
                isCurrent: current, translate: { self.tr($0) },
                prepare: { payload in
                    guard current() else { throw BetaError("The document or timezone changed. Start the calendar import again.") }
                    return try await self.calendarImportUI("return window.App.macOSBetaPrepareCalendarImport(payload);", arguments: ["payload": payload])
                }, commit: { token in
                    guard current() else { throw BetaError("The document or timezone changed. Start the calendar import again.") }
                    return try await self.calendarImportUI("return await window.App.macOSBetaCommitCalendarImport(token);", arguments: ["token": token])
                }, cancel: { token in
                    // Never clear a proposal in another document generation.
                    guard self.documentGeneration == generation else { return }
                    _ = try? await self.calendarImportUI("return window.App.macOSBetaCancelCalendarImport(token);", arguments: ["token": token])
                })
        }
    }
    @MainActor private func calendarImportUI(_ script: String, arguments: [String: Any]) async throws -> [String: Any] {
        // Return the bounded, user-facing canonical error instead of WebKit's
        // generic "JavaScript exception" (especially after a failed final save).
        let guarded = "try { " + script + " } catch (error) { return { calendarImportError: String(error?.message || error).slice(0, 2048) }; }"
        let value: Any = try await withCheckedThrowingContinuation { continuation in
            web.callAsyncJavaScript(guarded, arguments: arguments, in: nil, in: .page) { (result: Result<Any, Error>) in
                continuation.resume(with: result)
            }
        }
        guard let result = value as? [String: Any] else { throw BetaError("The calendar preview is invalid.") }
        if let message = result["calendarImportError"] as? String {
            if message.hasPrefix("Appointment copies were added, but saving was not confirmed.") {
                throw BetaError("Appointment copies were added, but saving was not confirmed. Check and save the pending changes before importing again.")
            }
            if message.hasPrefix("Imported appointments remain unsaved.") {
                throw BetaError("Imported appointments remain unsaved. Save the pending changes before importing again.")
            }
            throw BetaError(String(message.prefix(2048)))
        }
        return result
    }
    private func importNoteFiles() {
        let generation = documentGeneration
        Task { @MainActor in
            guard self.plain != nil, !self.restoring, !self.systemSyncBusy else { return }
            if self.noteFileImport == nil { self.noteFileImport = NoteFileImportHost() }
            self.noteFileImport!.begin(parent: self.window, isCurrent: { self.plain != nil && !self.restoring && !self.systemSyncBusy && self.documentGeneration == generation }) { payload, finished in
                self.web.callAsyncJavaScript("""
                    try { return await window.App.macOSBetaImportNoteFiles(payload); }
                    catch (error) { return { noteFileImportError: String(error?.message || error).slice(0, 2048) }; }
                    """, arguments: ["payload": payload], in: nil, in: .page) { (result: Result<Any, Error>) in
                    defer { finished() }
                    guard self.documentGeneration == generation, !self.restoring else { return }
                    switch result {
                    case .success(let value):
                        if let result = value as? [String: Any], let message = result["noteFileImportError"] as? String {
                            self.alert(String(message.prefix(2048))); return
                        }
                        guard let result = value as? [String: Any], result["ok"] as? Bool == true else { self.alert("Note import did not receive a durable save acknowledgement."); return }
                        self.alert("New notes imported and saved: \(result["count"] as? Int ?? 0)")
                    case .failure(let error): self.alert(error.localizedDescription)
                    }
                }
            }
        }
    }
    @objc private func openManual() {
        Task { @MainActor in
            do {
                guard let resources = Bundle.main.resourceURL else { throw BetaError("Bundled manual missing.") }
                if self.manual == nil { self.manual = ManualHost() }
                let requested = (self.regional(self.plain)["language"] as? String ?? "system").replacingOccurrences(of: "_", with: "-").lowercased()
                let baseLanguage = String(requested.split(separator: "-").first ?? "")
                let language = ManualContent.languages.contains(requested) ? requested : ManualContent.languages.contains(baseLanguage) ? baseLanguage : "system"
                try await self.manual!.show(root: resources.appendingPathComponent("UI/manual"), language: language)
                self.send("handbuchGeoeffnet", ["ok": true])
            } catch { self.send("handbuchGeoeffnet", ["ok": false, "fehler": error.localizedDescription]); self.alert(error.localizedDescription) }
        }
    }
    private func savePanel(_ data: Data, suffix: String) throws -> String? {
        let panel = NSSavePanel()
        panel.title = name + " Export"
        panel.nameFieldStringValue = name + "-" + UUID().uuidString + suffix
        panel.canCreateDirectories = true
        guard panel.runModal() == .OK, let url = panel.url else { return nil }
        // A dialog never authorizes replacing the live profile or its lease.
        let profile = store.file.deletingLastPathComponent().path + "/"
        guard !url.standardizedFileURL.path.hasPrefix(profile) else { throw BetaError("Choose a destination outside the current Organizer profile.") }
        try AtomicStore.write(data, to: url)
        return url.path
    }
    private func validateRestoreCandidate(_ text: String) async throws {
        let result: Any = try await withCheckedThrowingContinuation { continuation in
            var finished = false
            let timeout = DispatchWorkItem {
                guard !finished else { return }; finished = true
                continuation.resume(throwing: BetaError("Restore validation exceeded 10 seconds."))
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 10, execute: timeout)
            web.callAsyncJavaScript("return window.MacBeta.validateRestore(text);", arguments: ["text": text], in: nil, in: .page) { (result: Result<Any, Error>) in
                guard !finished else { return }; finished = true; timeout.cancel(); continuation.resume(with: result)
            }
        }
        guard result as? Bool == true else { throw BetaError("Restore validation did not complete.") }
    }

    private func startBookRestore(command: Command, prepare: @escaping (DAVBookTransitionTicket) throws -> NativeBookRestore.Prepared) throws {
        // Close admission synchronously before enqueuing a task or awaiting IO.
        let transition = try davAccounts.suspendBookAdmission()
        davFileCycle?.cancel()
        airPlay?.suspend()
        suspendAutomaticSystemSync(); systemSyncBookEpoch = nil; systemSyncAutomaticNotices.removeAll()
        restoreState = .activeIO; documentGeneration = UUID()
        let generation = documentGeneration
        Task { @MainActor in
            var prepared: NativeBookRestore.Prepared?
            var committed = false
            do {
                try await self.davAccounts.awaitBookSuspension(transition)
                guard self.documentGeneration == generation, self.restoreState == .activeIO else { throw BetaError("Restore session changed.") }
                let candidate = try prepare(transition)
                prepared = candidate
                try await self.validateRestoreCandidate(candidate.plain)
                guard self.documentGeneration == generation, self.restoreState == .activeIO else { throw BetaError("Restore session changed.") }
                let validation = try await NativeBookRestore.validateUI(candidate, in: self.web)
                guard self.documentGeneration == generation, self.restoreState == .activeIO else { throw BetaError("Restore session changed.") }
                let saved = try NativeBookRestore.commit(candidate, store: self.store)
                committed = true
                self.plain = candidate.plain; self.encryption = candidate.encryption; self.envelope = saved.envelope
                self.systemSyncBookEpoch = saved.evidence.epoch
                self.authenticatedOrigin = nil
                self.ordinarySaveEpochPolicy = try OrdinarySaveEpochPolicy(loadedPlain: candidate.plain)
                self.selection = nil
                self.localize(self.regional(candidate.plain))
                let handoff = try await NativeBookRestore.applyUI(validation, committed: saved, in: self.web)
                guard self.documentGeneration == generation, self.restoreState == .activeIO else { throw BetaError("Restore session changed.") }
                try await self.davAccounts.completeRestoredBookTransition(transition, handoff: handoff)
                guard self.documentGeneration == generation, self.restoreState == .activeIO, self.plain != nil else {
                    self.invalidateRestoreUI(); throw BetaError("Restore UI session changed during admission handoff.")
                }
                try await NativeBookRestore.finishUI(validation, committed: saved, in: self.web)
                guard self.documentGeneration == generation, self.restoreState == .activeIO, self.plain != nil else {
                    self.invalidateRestoreUI(); throw BetaError("Restore UI session changed during editor release.")
                }
                self.restoreState = .idle
                self.requestAutomaticSystemSync()
                self.startDAVFileCycle()
                if command == .macos_gesamtarchiv_importieren {
                    self.send("macOSBetaArchiveImportResult", ["ok": true])
                }
            } catch {
                self.davAccounts.invalidateBookAdmission()
                self.restoreState = .blockedRestartRequired
                let outcome = committed ? "Restore was saved, but its UI handoff failed. Restart is required." :
                    (prepared?.publicationAttempted == true ? "Restore publication has an uncertain outcome. Restart and inspect the retained profile." : "Restore was not written. Restart is required before further editing.")
                self.send("failure", ["cmd": command.rawValue, "ok": false, "restartRequired": true, "fehler": self.tr(outcome)])
                self.alert(outcome + "\n" + error.localizedDescription)
            }
        }
    }

    private var systemSyncNativeAvailable: Bool {
        !systemSyncBusy && plain != nil && !restoring && !closePending && !closeApproved &&
        !archivePickerActive && !calendarRepairPromptActive &&
        fileImport?.active != true && noteFileImport?.active != true && systemCalendarImport?.active != true &&
        appleNotesImport?.active != true && contactImport?.active != true && reminderImport?.active != true
    }
    private var systemSyncCanOffer: Bool {
        initialized && systemSyncNativeAvailable && !davFolderSelecting && systemSyncFolderRequests == 0 &&
        NSApp.modalWindow == nil && window?.attachedSheet == nil
    }
    private var systemSyncAutomaticAvailable: Bool {
        systemSyncCanOffer && systemSyncAdmission.offeredRequestID == nil && systemSyncSessionActive && !systemSyncSleeping
    }
    private func requestAutomaticSystemSync() {
        guard !systemSyncTerminating else { return }
        systemSyncScheduler.request(now: ProcessInfo.processInfo.systemUptime)
        planSystemSyncWake()
    }
    private func cancelSystemSyncWake() {
        systemSyncTimer?.invalidate()
        systemSyncTimer = nil
        systemSyncWakeAt = nil
    }
    private func planSystemSyncWake() {
        let now = ProcessInfo.processInfo.systemUptime
        guard !systemSyncTerminating, initialized, plain != nil, !restoring,
              systemSyncSessionActive, !systemSyncSleeping,
              let due = systemSyncScheduler.nextWake(now: now, available: systemSyncAutomaticAvailable)
        else { cancelSystemSyncWake(); return }
        // Repeated notifications must never keep moving a blocked check out.
        if let armed = systemSyncWakeAt, armed <= due, systemSyncTimer?.isValid == true { return }
        cancelSystemSyncWake()
        let delay = max(0.1, due - now)
        let timer = Timer(fireAt: Date(timeIntervalSinceNow: delay), interval: 0, target: self,
                          selector: #selector(systemSyncTimerFired(_:)), userInfo: nil, repeats: false)
        timer.tolerance = min(1, delay / 4)
        systemSyncWakeAt = now + delay
        systemSyncTimer = timer
        RunLoop.main.add(timer, forMode: .common)
    }
    private func suspendAutomaticSystemSync() {
        cancelSystemSyncWake()
        systemSyncLifecycle = UUID(); systemSyncScheduler.invalidate()
    }
    private func cancelAutomaticSystemSyncOffer() {
        guard let requestID = systemSyncAdmission.offeredRequestID else { return }
        systemSyncAdmission.finish(requestID: requestID)
        // Queue the correlated release before any manual import's UI callbacks.
        // If an automatic UI admission was already queued, this removes only
        // that offer; a newer/manual request is never unlocked by this message.
        web.callAsyncJavaScript("window.App?.macOSBetaSystemSyncFinished({requestId, ok: false, deferred: true});",
            arguments: ["requestId": requestID], in: nil, in: .page) { _ in }
    }
    @objc private func systemSyncSourceChanged(_ notification: Notification) {
        // Provider notifications may arrive on their own queue. State and all
        // scheduling decisions are confined to the main actor.
        Task { @MainActor in self.requestAutomaticSystemSync() }
    }
    @objc private func systemSyncWorkspaceChanged(_ notification: Notification) {
        if !Thread.isMainThread {
            let name = notification.name
            DispatchQueue.main.async { self.systemSyncWorkspaceChanged(Notification(name: name)) }
            return
        }
        if notification.name == NSWorkspace.willSleepNotification {
            systemSyncSleeping = true; suspendAutomaticSystemSync()
        } else if notification.name == NSWorkspace.sessionDidResignActiveNotification {
            systemSyncSessionActive = false; suspendAutomaticSystemSync()
        } else {
            if notification.name == NSWorkspace.didWakeNotification { systemSyncSleeping = false }
            if notification.name == NSWorkspace.sessionDidBecomeActiveNotification { systemSyncSessionActive = true }
            requestAutomaticSystemSync()
        }
    }
    func applicationDidBecomeActive(_ notification: Notification) { requestAutomaticSystemSync() }
    @objc private func systemSyncTimerFired(_ timer: Timer) {
        guard timer === systemSyncTimer, !systemSyncTerminating else { return }
        cancelSystemSyncWake()
        guard let pass = systemSyncScheduler.beginPass(now: ProcessInfo.processInfo.systemUptime,
                                                       available: systemSyncAutomaticAvailable) else {
            planSystemSyncWake()
            return
        }
        let generation = documentGeneration, lifecycle = systemSyncLifecycle
        Task { @MainActor in
            defer {
                self.systemSyncScheduler.finishPass(id: pass, now: ProcessInfo.processInfo.systemUptime)
                self.planSystemSyncWake()
            }
            let hadNotices = !self.systemSyncAutomaticNotices.isEmpty
            do {
                guard self.systemSyncAutomaticAvailable, self.documentGeneration == generation,
                      self.systemSyncLifecycle == lifecycle else { return }
                guard let epoch = self.systemSyncBookEpoch else { return }
                if self.systemSync == nil { self.systemSync = try SystemAccountSyncHost(automaticProfile: self.store) }
                let grants = try self.systemSync?.automaticGrants(epoch: epoch) ?? [], ids = Set(grants.map(\.id))
                self.systemSyncScheduler.retainGrants(ids)
                self.systemSyncAutomaticNotices = self.systemSyncAutomaticNotices.filter { ids.contains($0.key) }
                for grant in grants {
                    guard self.systemSyncAutomaticAvailable, self.documentGeneration == generation,
                          self.systemSyncLifecycle == lifecycle else { break }
                    guard self.systemSyncScheduler.canRunSource(passID: pass, grantID: grant.id,
                        now: ProcessInfo.processInfo.systemUptime) else { continue }
                    var outcome = SystemAccountSyncScheduler.Outcome.failed
                    do {
                        let requestedZone = self.regional(self.plain)["timeZone"] as? String ?? "system"
                        let zone = requestedZone.isEmpty || requestedZone == "system" ? TimeZone.current.identifier : requestedZone
                        let automatic = try SystemAccountSyncAutomaticRequest(binding: grant.binding,
                            epoch: epoch, displayTimeZone: zone)
                        let request = try automatic.request(id: UUID().uuidString)
                        let task = try self.startSystemSync(request, automaticBinding: grant.binding)
                        let result = await task.value
                        guard self.documentGeneration == generation, self.systemSyncLifecycle == lifecycle else { return }
                        outcome = result.deferred ? .deferred : (result.ok ? .success : .failed)
                        if !result.deferred {
                            if !result.ok || result.needsAttention { self.systemSyncAutomaticNotices[grant.id] = result.message }
                            else { self.systemSyncAutomaticNotices.removeValue(forKey: grant.id) }
                        }
                    } catch {
                        guard self.documentGeneration == generation, self.systemSyncLifecycle == lifecycle else { return }
                        // A missing/changed grant affects only this source. This
                        // notification never asks for new native permissions.
                        self.systemSyncAutomaticNotices[grant.id] = self.tr(error.localizedDescription)
                    }
                    self.systemSyncScheduler.finishSource(passID: pass, grantID: grant.id, outcome: outcome,
                        now: ProcessInfo.processInfo.systemUptime)
                }
                if self.documentGeneration == generation, self.systemSyncLifecycle == lifecycle,
                   !self.systemSyncAutomaticNotices.isEmpty || hadNotices {
                    // A later successful source must not hide an earlier source
                    // that is still waiting for permissions/conflict recovery.
                    let message = self.systemSyncAutomaticNotices.isEmpty
                        ? self.tr(grants.isEmpty ? "System synchronization permission removed." : "Automatic system synchronization is ready.")
                        : Array(Set(self.systemSyncAutomaticNotices.values)).sorted().joined(separator: "\n")
                    _ = try? await self.systemSyncUI("window.MacBeta.systemSyncNotice(message); return {ok: true};",
                        arguments: ["message": message])
                }
            } catch {
                guard self.documentGeneration == generation, self.systemSyncLifecycle == lifecycle else { return }
                // Damaged journals or lost key authority must remain visible.
                // No recovery evidence is removed and no permission is invented.
                let message = self.tr(error.localizedDescription)
                self.systemSyncAutomaticNotices["native-ledger"] = message
                _ = try? await self.systemSyncUI("window.MacBeta.systemSyncNotice(message); return {ok: true};",
                    arguments: ["message": message])
            }
        }
    }

    @discardableResult
    private func startSystemSync(_ request: Request, automaticBinding: SystemAccountSyncLedger.Binding? = nil) throws -> Task<SystemSyncResult, Never> {
        guard systemSyncNativeAvailable,
              let plain, !restoring, !closePending, let database = calendarDatabase else {
            throw BetaError("System synchronization is not available while the book is locked, closing or busy.")
        }
        let requestedZone = regional(plain)["timeZone"] as? String ?? "system"
        let systemZone = TimeZone.current.identifier
        let displayZone = requestedZone.isEmpty || requestedZone == "system" ? systemZone : requestedZone
        guard request.text("timeZone") == displayZone else { throw BetaError("The synchronization timezone changed.") }
        let context = try CalendarTimeContext(database: database, systemIdentifier: systemZone)
        let generation = documentGeneration, lifecycle = systemSyncLifecycle
        let requestID = request.text("requestId")
        // An automatic offer only reserves the scheduler. In-flight ordinary
        // saves must still reach disk while the UI decides whether it is quiet.
        let reserved = automaticBinding == nil ? systemSyncAdmission.beginManual(requestID: requestID) :
            systemSyncAdmission.offer(requestID: requestID)
        guard reserved else { throw BetaError("Please wait for the current system synchronization.") }
        if automaticBinding == nil { davFileCycle?.cancel() }
        return Task { @MainActor in
            defer {
                let wasActive = self.systemSyncAdmission.activeRequestID == requestID
                if self.systemSyncAdmission.owns(requestID: requestID) { self.systemSyncCandidate = nil }
                self.systemSyncAdmission.finish(requestID: requestID)
                if wasActive, self.documentGeneration == generation { self.startDAVFileCycle() }
                self.planSystemSyncWake()
            }
            let current = { [weak self] in
                guard let self else { return false }
                return self.systemSyncAdmission.owns(requestID: requestID) && self.plain != nil && !self.restoring && !self.closePending &&
                    self.documentGeneration == generation && TimeZone.current.identifier == systemZone &&
                    (automaticBinding == nil || (self.systemSyncLifecycle == lifecycle && self.systemSyncSessionActive && !self.systemSyncSleeping)) &&
                    (self.regional(self.plain)["timeZone"] as? String ?? "system") == requestedZone
            }
            var result: [String: Any]
            do {
                guard current() else { throw BetaError("The current book changed; synchronization was not started.") }
                if self.systemSync == nil {
                    guard automaticBinding == nil else { throw BetaError("System synchronization permission is no longer available.") }
                    if request.text("action") == "revoke" {
                        guard let existing = try SystemAccountSyncHost(automaticProfile: self.store) else {
                            throw BetaError("System synchronization permission is no longer available.")
                        }
                        self.systemSync = existing
                    } else {
                        self.systemSync = try SystemAccountSyncHost(profileDirectory: self.store.file.deletingLastPathComponent())
                    }
                }
                result = await self.systemSync!.begin(request: request, automaticBinding: automaticBinding, accounts: self.systemAccounts, context: context,
                    isCurrent: current,
                    disk: {
                        guard current() else { throw BetaError("The current book changed; the synchronization journal was retained.") }
                        return try DAVBookDiskSnapshot.read(store: self.store, encryption: self.encryption)
                    }, canOfferAutomatic: { current() && self.systemSyncCanOffer }, promoteAutomatic: {
                        guard current(), self.systemSyncCanOffer,
                              self.systemSyncAdmission.promote(requestID: requestID) else {
                            throw BetaError("The current book changed; synchronization was not started.")
                        }
                        self.davFileCycle?.cancel()
                    }, candidateWrite: { value in
                        if self.systemSyncAdmission.activeRequestID == requestID {
                            self.systemSyncCandidate = value.map { text in
                                SystemAccountSyncAdmission.Candidate(text: text) { [weak self] in
                                    guard current() else { return false }
                                    guard let automaticBinding else { return true }
                                    return (try? self?.systemSync?.allowsAutomatic(automaticBinding)) == true
                                }
                            }
                        }
                    },
                    ui: { script, arguments in
                        guard current() else { throw BetaError("The current book changed; the synchronization journal was retained.") }
                        return try await self.systemSyncUI(script, arguments: arguments)
                    }, translate: { self.tr($0) })
            } catch { result = ["ok": false, "requestId": request.text("requestId"), "fehler": self.tr(error.localizedDescription)] }
            guard self.documentGeneration == generation, self.plain != nil, !self.restoring else { return SystemSyncResult(result) }
            if automaticBinding != nil {
                if !self.systemSyncAdmission.owns(requestID: requestID) {
                    // A manual action superseded the passive offer. This is
                    // ordinary deferral, not a provider/permission failure.
                    result["deferred"] = true
                }
                // Complete the correlated UI request before offering the next
                // source. A fire-and-forget callback races the next admission.
                do {
                    _ = try await self.systemSyncUI("window.App.macOSBetaSystemSyncFinished(result); return {ok: true};", arguments: ["result": result])
                } catch {
                    result = ["ok": false, "requestId": request.text("requestId"), "fehler": self.tr(error.localizedDescription)]
                }
            } else {
                if request.text("action") == "revoke", result["ok"] as? Bool == true,
                   result["revoked"] as? Bool == true {
                    // Retire old results before publishing the manual confirmation.
                    self.systemSyncLifecycle = UUID()
                    self.systemSyncScheduler.invalidateActivePass()
                }
                self.send("macOSBetaSystemSyncFinished", result)
                if result["ok"] as? Bool == true { self.requestAutomaticSystemSync() } else if self.systemSyncLifecycle == lifecycle {
                    // A grant can persist before a manual run fails. Preserve the delayed
                    // fallback without requesting an immediate pass after failure or cancel.
                    self.systemSyncScheduler.ensurePoll(now: ProcessInfo.processInfo.systemUptime)
                }
            }
            return SystemSyncResult(result)
        }
    }
    @MainActor private func systemSyncUI(_ script: String, arguments: [String: Any]) async throws -> [String: Any] {
        let guarded = "try { " + script + " } catch (error) { return { ok: false, uiError: String(error?.message || error).slice(0, 2000) }; }"
        return try await withCheckedThrowingContinuation { continuation in
            var settled = false
            let timeout = DispatchWorkItem {
                guard !settled else { return }; settled = true
                continuation.resume(throwing: BetaError("System synchronization UI acknowledgement timed out; its journal was retained."))
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 45, execute: timeout)
            web.callAsyncJavaScript(guarded, arguments: arguments, in: nil, in: .page) { (result: Result<Any, Error>) in
                guard !settled else { return }; settled = true; timeout.cancel()
                switch result {
                case .success(let value):
                    guard let response = value as? [String: Any] else {
                        continuation.resume(throwing: BetaError("Invalid system synchronization UI response.")); return
                    }
                    if let error = response["uiError"] as? String { continuation.resume(throwing: BetaError(error)); return }
                    continuation.resume(returning: response)
                case .failure(let error): continuation.resume(throwing: error)
                }
            }
        }
    }
    private var canOfferCalendarRepair: Bool {
        !restoring && !closePending && window?.isVisible == true && window?.isMiniaturized == false && !NSApp.isHidden
    }

    private func openCalendarBook(_ text: String, origin: NativeBookRestore.AuthenticatedOrigin? = nil) throws {
        guard canOfferCalendarRepair,
              let candidate = try CalendarPairRepair.prepare(store: store, loadedPlain: text, encryption: origin?.encryption,
                                                             authenticatedOrigin: origin) else {
            try presentCalendarBook(text, origin: origin, repaired: nil)
            return
        }
        let generation = documentGeneration
        calendarRepairPromptActive = true
        Task { @MainActor in
            defer { calendarRepairPromptActive = false }
            let valid = if let web {
                (try? await NativeBookRestore.validateCalendarRepair(candidate, web: web)) == true
            } else { false }
            guard generation == documentGeneration, !restoring else { return }
            do {
                var repaired: CalendarPairRepair.Committed?
                if valid, canOfferCalendarRepair, confirmCalendarRepair(candidate, in: text),
                   generation == documentGeneration, canOfferCalendarRepair {
                    repaired = try candidate.commit()
                }
                guard generation == documentGeneration, !restoring else { return }
                try presentCalendarBook(text, origin: origin, repaired: repaired)
            } catch {
                invalidateRestoreUI()
                send("failure", ["cmd": origin == nil ? "bereit" : "entsperren", "ok": false,
                    "fehler": tr("Calendar repair could not be verified. Restart Organizer before editing.")])
            }
        }
    }

    private func confirmCalendarRepair(_ candidate: CalendarPairRepair, in text: String) -> Bool {
        localize(regional(text))
        let dialog = NSAlert()
        dialog.messageText = tr("Repair a duplicate appointment?")
        let detail = [candidate.title, candidate.date, candidate.time].filter { !$0.isEmpty }.joined(separator: " · ")
        dialog.informativeText = tr("Before removing the duplicate, Organizer will back up the saved book. Task links and notification receipts are kept.")
        if !detail.isEmpty { dialog.informativeText += "\n\n" + detail }
        dialog.addButton(withTitle: tr("Cancel"))
        dialog.addButton(withTitle: tr("Back up and repair"))
        return dialog.runModal() == .alertSecondButtonReturn
    }

    private func presentCalendarBook(_ original: String, origin: NativeBookRestore.AuthenticatedOrigin?,
                                     repaired: CalendarPairRepair.Committed?) throws {
        let text = repaired?.plain ?? original
        ordinarySaveEpochPolicy = try OrdinarySaveEpochPolicy(loadedPlain: text)
        authenticatedOrigin = repaired == nil ? origin : nil
        if let repaired { envelope = repaired.envelope }
        plain = text; encryption = origin?.encryption; failureCount = 0
        try initialize(text)
    }

    private func dispatch(_ request: Request) throws {
        guard !calendarRepairPromptActive else { throw BetaError("Please wait.") }
        guard !restoring || request.command == .contributor_pruefen else { throw BetaError("Please wait.") }
        guard !archivePickerActive || request.command == .contributor_pruefen else { throw BetaError("Please wait.") }
        switch request.command {
        case .import, .notiz_dateien_importieren, .macos_kalender_importieren, .macos_apple_notizen_importieren,
             .macos_kontakte_importieren, .macos_erinnerungen_importieren, .sicherung_wiederherstellen,
             .macos_gesamtarchiv_importieren, .dav_originale_freigabe:
            cancelAutomaticSystemSyncOffer()
        default: break
        }
        if systemSyncBusy && request.command != .contributor_pruefen {
            // An exact transport duplicate must not settle the active UI request
            // with a failure while its native transaction is still running.
            if request.command == .macos_system_sync, request.text("requestId") == systemSyncRequestID { return }
            guard request.command == .speichern, let candidate = systemSyncCandidate,
                  try candidate.accepts(request.text("text")) else {
                throw BetaError("Please wait for the current system synchronization.")
            }
        }
        switch request.command {
        case .macos_system_sync: try startSystemSync(request)
        case .macos_gesamtarchiv_importieren: try importArchive()
        case .notiz_dateien_importieren:
            guard plain != nil, !restoring else { throw BetaError("Unlock first.") }
            importNoteFiles()
        case .macos_kalender_importieren:
            try importSystemCalendar()
        case .macos_apple_notizen_importieren:
            try importAppleNotes()
        case .macos_kontakte_importieren:
            try importContacts()
        case .macos_erinnerungen_importieren:
            try importReminders()
        case .handbuch_oeffnen: openManual()
        case .bereit:
            guard !initialized else { throw BetaError("Duplicate initialization refused.") }
            initialized = true
            let text = try store.load()
            do { try CalendarPairRepair.recover(store: store) }
            catch {
                invalidateRestoreUI()
                throw BetaError("Calendar repair could not be verified. Restart Organizer before editing.")
            }
            if let text {
                let root = try Document.object(text)
                if root["magnolie"] as? String == "magnolie-verschluesselt" {
                    envelope = text; try initialize(nil, locked: true)
                } else {
                    try openCalendarBook(text)
                }
            } else {
                // Only ENOENT from the private store can create a new profile.
                ordinarySaveEpochPolicy = try OrdinarySaveEpochPolicy(loadedPlain: nil)
                plain = "{}"; try initialize(nil, new: true)
            }
        case .entsperren:
            guard Date() >= unlockAfter, plain == nil, let envelope else { throw BetaError("Unlock is not available yet.") }
            let origin = try NativeBookRestore.unlockActual(store: store, password: request.text("kennwort"))
            try openCalendarBook(origin.plain, origin: origin)
        case .speichern:
            guard let plain else { throw BetaError("No successfully loaded, unlocked document. Save refused.") }
            guard let ordinarySaveEpochPolicy else { throw BetaError("Native save policy is unavailable.") }
            let text = try ordinarySaveEpochPolicy.prepare(candidate: request.text("text"))
            let next = try Document.plain(text)
            let needsRecovery = (try? Document.assertNoLoss(Document.object(plain), next)) == nil
            let output = try encryption?.encrypt(text) ?? text
            try store.commit(output, preservingCurrent: needsRecovery)
            self.plain = text; authenticatedOrigin = nil; envelope = encryption == nil ? nil : output
            systemSyncBookEpoch = (next["syncEpoch"] as? String).flatMap(UUID.init(uuidString:))
            admitPresentedFileBook()
            send("gespeichert", ["id": request.fields["id"]!, "ok": true,
                "standSha256": CalendarReminderReceiptRequest.revision(of: text)])
            // Candidate saves belong to the active transaction. Scheduling from
            // them would feed every automatic run back into another run.
            if !systemSyncBusy { requestAutomaticSystemSync() }
        case .kennwort_setzen:
            guard let plain, encryption == nil, envelope == nil,
                  request.text("alt").isEmpty, request.fields["sicherungen"] as? Bool != true,
                  request.text("sicherungsordner").isEmpty else {
                throw BetaError("Encryption can only be enabled for the current file. Password changes and backup rekeying are unavailable.")
            }
            let confirmation = NSAlert()
            confirmation.messageText = "Encrypt the current Organizer profile?"
            confirmation.informativeText = "Only this Organizer profile will be encrypted. Other files and backups are not changed. " +
                "This is not secure erasure of previous plaintext filesystem blocks. Keep the password; it cannot be changed or removed here."
            confirmation.addButton(withTitle: "Encrypt current profile")
            confirmation.addButton(withTitle: "Cancel")
            guard confirmation.runModal() == .alertFirstButtonReturn else { throw BetaError("Encryption cancelled; original file retained.") }
            let candidate = try Encryption.create(password: request.text("neu"))
            let output = try candidate.encrypt(plain)
            try store.commit(output); authenticatedOrigin = nil; encryption = candidate; envelope = output
            send("kennwortStand", ["ok": true, "an": true])
        case .beenden: NSApp.terminate(nil)
        case .beenden_bereit:
            guard closePending else { throw BetaError("Unexpected close acknowledgement.") }
            closeApproved = true; closePending = false; NSApp.reply(toApplicationShouldTerminate: true)
        case .beenden_abgebrochen:
            if closePending {
                closePending = false; NSApp.reply(toApplicationShouldTerminate: false)
                startDAVFileCycle()
            }
        case .contributor_pruefen:
            let available = plain != nil && !restoring && !systemSyncBusy && contributorBranding != nil
            send("contributorGeprueft", [
                "ok": available && contributorBranding?.verifies(key: request.text("key")) == true,
                "unavailable": !available
            ])
        case .ablage_kopieren:
            guard plain != nil else { throw BetaError("Unlock first.") }
            NSPasteboard.general.clearContents()
            guard NSPasteboard.general.setString(request.text("text"), forType: .string) else { throw BetaError("Clipboard write failed.") }
        case .ablage_holen:
            guard plain != nil else { throw BetaError("Unlock first.") }
            send("ablage", ["text": NSPasteboard.general.string(forType: .string) ?? ""])
        case .sicherung:
            guard let plain else { throw BetaError("Unlock first.") }
            guard request.text("pfad").isEmpty else { throw BetaError("Backups use the native Save dialog, not a stored path.") }
            let output: String
            if !request.text("kennwort").isEmpty {
                output = try Encryption.create(password: request.text("kennwort")).encrypt(plain)
            } else if let encryption { output = try encryption.encrypt(plain) }
            else {
                let prompt = NSAlert(); prompt.messageText = tr("Create encrypted backup")
                prompt.informativeText = tr("Enter at least four characters for the backup password.")
                let password = NSSecureTextField(frame: NSRect(x: 0, y: 0, width: 300, height: 24))
                password.setAccessibilityLabel(tr("New backup password")); prompt.accessoryView = password
                prompt.addButton(withTitle: tr("Create backup")); prompt.addButton(withTitle: tr("Cancel"))
                guard prompt.runModal() == .alertFirstButtonReturn else {
                    send("sicherungFertig", ["ok": false, "abgebrochen": true, "fehler": tr("Cancel")]); return
                }
                defer { password.stringValue = "" }
                output = try Encryption.create(password: password.stringValue).encrypt(plain)
            }
            let path = try savePanel(Data(output.utf8), suffix: ".json")
            send("sicherungFertig", ["ok": path != nil, "pfad": path ?? "", "fehler": path == nil ? "Export cancelled." : ""])
        case .mutations_snapshot:
            guard plain != nil else { throw BetaError("Unlock first.") }
            _ = try store.checkpoint()
            send("mutationsSnapshot", ["ok": true, "token": request.text("token")])
        case .sicherung_waehlen:
            guard plain != nil else { throw BetaError("Unlock first.") }
            selection = nil
            let panel = NSOpenPanel(); panel.title = tr("Restore backup")
            panel.canChooseDirectories = false; panel.allowsMultipleSelection = false
            panel.allowedFileTypes = ["json"]
            let recovery = store.file.deletingLastPathComponent().appendingPathComponent("Recovery-macOS-Beta")
            if FileManager.default.fileExists(atPath: recovery.path) { panel.directoryURL = recovery }
            guard panel.runModal() == .OK, let url = panel.url else {
                send("sicherungAusgewaehlt", ["ok": false, "abgebrochen": true]); return
            }
            let candidate = try BackupSelection(url: url)
            selection = candidate
            send("sicherungAusgewaehlt", ["ok": true, "pfad": candidate.url.path, "verschluesselt": candidate.encrypted])
        case .sicherung_wiederherstellen:
            guard plain != nil, let selection else { throw BetaError("This backup cannot be used.") }
            let path = request.text("pfad"), password = request.text("kennwort")
            try startBookRestore(command: request.command) { transition in
                try NativeBookRestore.prepare(store: self.store, transition: transition, selection: selection, path: path, password: password,
                                              currentEncryption: self.encryption, authenticatedOrigin: self.authenticatedOrigin)
            }
        case .baum_briefkasten_status, .baum_briefkasten_speichern, .baum_briefkasten_pruefen, .baum_dav_pruefen:
            guard plain != nil else { throw BetaError("Unlock first.") }
            let generation = documentGeneration
            let requestID = request.fields["requestId"] as? String
            let command = request.command.rawValue
            Task { @MainActor in
                do {
                    let payload: [String: Any]
                    switch request.command {
                    case .baum_briefkasten_status:
                        payload = await self.davAccounts.status().payload(requestID: requestID)
                    case .baum_briefkasten_speichern:
                        guard let kind = DAVAccountType(rawValue: request.text("kontoArt")) else { throw DAVAccountError.invalidConfiguration }
                        let configuration = try DAVAccountConfiguration(kontoArt: kind,
                            davAktiv: request.fields["davAktiv"] as! Bool,
                            briefkastenAktiv: request.fields["briefkastenAktiv"] as! Bool,
                            server: request.text("url"), benutzer: request.text("benutzer"))
                        let saved = try await self.davAccounts.save(expectedRevision: request.text("expectedRevision"),
                            configuration: configuration, applicationPassword: request.text("anwendungskennwort"),
                            clearPassword: request.fields["kennwortLoeschen"] as! Bool)
                        payload = saved.payload(requestID: requestID, persisted: true)
                    default:
                        let discovery = try await self.davAccounts.discover(expectedRevision: request.text("expectedRevision"))
                        if request.command == .baum_dav_pruefen {
                            guard let requestID else { throw BetaError("A connection test identifier is required.") }
                            payload = discovery.connectionTestPayload(requestID: requestID)
                        } else { payload = discovery.status.payload(requestID: requestID) }
                    }
                    guard self.plain != nil, !self.restoring, self.documentGeneration == generation else { return }
                    self.send(self.accountCallback(command), payload)
                } catch {
                    guard self.plain != nil, !self.restoring, self.documentGeneration == generation else { return }
                    self.accountFailure(command: command, code: DAVAccountService.code(error),
                        message: self.tr("The DAV account operation failed."), requestID: requestID)
                }
            }
        case .dav_originale_freigaben_status, .dav_originale_freigabe:
            try fileFolderRequest(request)
        case .eds_status, .macos_systemzugriff:
            guard plain != nil else { throw BetaError("Unlock first.") }
            let generation = documentGeneration
            let requestID = request.fields["requestId"] as? String
            let accessKind = request.command == .macos_systemzugriff
                ? SystemSourcePolicy.Kind(rawValue: request.text("art")) : nil
            Task { @MainActor in
                var response: [String: Any]
                do {
                    if let accessKind { try await self.systemAccounts.requestAccess(accessKind) }
                    response = try await self.systemAccounts.status(requestID: requestID)
                    let dav = await self.davAccounts.status().payload()
                    for key in ["kalender", "adressbuecher"] {
                        let combined = (response[key] as? [[String: Any]] ?? []) + (dav[key] as? [[String: Any]] ?? [])
                        response[key] = combined
                        response[key == "kalender" ? "alleKalender" : "alleAdressbuecher"] = combined
                    }
                    response["verfuegbar"] = !(response["kalender"] as? [[String: Any]] ?? []).isEmpty ||
                        !(response["adressbuecher"] as? [[String: Any]] ?? []).isEmpty
                } catch {
                    response = ["macos": true, "fehler": error.localizedDescription,
                                "systemAccountSyncImplemented": false]
                    if let requestID { response["requestId"] = requestID }
                }
                guard self.plain != nil, !self.restoring, self.documentGeneration == generation else { return }
                // Provider discovery can fail independently of native book permissions.
                if requestID?.hasPrefix("macos-settings:") == true, let epoch = self.systemSyncBookEpoch {
                    do {
                        if self.systemSync == nil { self.systemSync = try SystemAccountSyncHost(automaticProfile: self.store) }
                        response["systemSyncSourceUIDs"] = try self.systemSync?.enabledSourceUIDs(epoch: epoch) ?? []
                    } catch {
                        response["fehler"] = self.tr("System synchronization permission is no longer available.")
                    }
                }
                self.send("edsStatus", response)
            }
        case .feiertage:
            guard plain != nil else { throw BetaError("Unlock first.") }
            var regions: [HolidayService.Region] = []
            let selected = request.text("region")
            if !selected.isEmpty { regions = [.init(code: selected, name: "")] }
            else if let raw = request.fields["regionen"] as? [Any] {
                guard raw.count <= 26 else { throw BetaError("Too many holiday regions were selected.") }
                for item in raw {
                    if let pair = item as? [String], pair.count == 2 { regions.append(.init(code: pair[0], name: pair[1])) }
                    else if let item = item as? [String: String], let code = item["code"], let title = item["name"] {
                        regions.append(.init(code: code, name: title))
                    } else { throw BetaError("The selected holiday region is invalid.") }
                }
            }
            let selectedLanguage = regional(plain)["language"] as? String ?? "system"
            let holidayLanguage = selectedLanguage == "system" ? (Locale.preferredLanguages.first ?? "EN") : selectedLanguage
            let holidayGeneration = documentGeneration
            let holidayRequestID = request.fields["requestId"] as? String
            let holidayMessage = tr("The holidays were imported.")
            let query = try HolidayService.Query(country: request.text("land"), regions: regions,
                years: request.fields["jahre"] as? [Int] ?? [], includeSchool: request.fields["ferien"] as? Bool ?? true,
                regionRequired: request.fields["regionErforderlich"] as? Bool ?? false,
                language: holidayLanguage)
            Task {
                var response: [String: Any]
                do {
                    let result = try await HolidayService().fetchResult(query)
                    response = ["feiertage": result.entries.map { $0.organizerValue }, "jahre": query.years,
                                "abrufbereiche": result.coverage.map { $0.organizerValue },
                                "quellen": result.sources.map { $0.organizerValue },
                                "bericht": holidayMessage]
                } catch { response = ["fehler": error.localizedDescription] }
                if let id = holidayRequestID { response["requestId"] = id }
                let result = response
                DispatchQueue.main.async {
                    guard self.plain != nil, !self.restoring, self.documentGeneration == holidayGeneration else { return }
                    self.send("feiertageErgebnis", result)
                }
            }
        case .regional_einstellungen:
            guard let plain else { throw BetaError("Unlock first.") }
            let committed = try RegionalSettingsTransaction.commit(request: request, plain: plain,
                                                                   store: store, encryption: encryption)
            self.plain = committed.plain; authenticatedOrigin = nil
            envelope = encryption == nil ? nil : committed.storedText
            send("regionalErgebnis", committed.response)
        case .import:
            try importFile(request)
        case .mail, .karte, .sozial:
            guard plain != nil, !restoring else { throw BetaError("Unlock first.") }
            let target = try CommunicationLaunchPolicy.target(command: request.command.rawValue, fields: request.fields)
            let generation = documentGeneration
            communication.begin(target, isCurrent: { [weak self] in
                guard let self else { return false }
                return self.plain != nil && !self.restoring && self.documentGeneration == generation
            }) { [weak self] result in
                guard let self else { return }
                var payload = result
                if let error = payload["fehler"] as? String { payload["fehler"] = self.tr(error) }
                self.send("adressWeg", payload)
            }
        case .drucken:
            guard plain != nil, !restoring else { throw BetaError("Printing requires an unlocked document.") }
            _ = try PrintDocument.isolatedHTML(request.text("html"))
            let requestID = request.fields["requestId"] as? String
            printing.begin(html: request.text("html"), parent: window) { [weak self] result in
                var reply = result
                if let requestID { reply["requestId"] = requestID }
                self?.send("printErgebnis", reply)
            }
        case .export:
            guard plain != nil, let kind = ICalendarExport.Kind(rawValue: request.text("art")),
                  let records = request.fields["daten"] as? [[String: Any]] else {
                throw BetaError("Choose appointment, task or anniversary ICS export; use encrypted JSON backup for the whole document.")
            }
            guard let database = calendarDatabase else { throw BetaError("Verified calendar timezone data is unavailable.") }
            let timeContext = try CalendarTimeContext(database: database, systemIdentifier: TimeZone.current.identifier)
            let text = try ICalendarExport.encode(records, context: timeContext, kind: kind,
                defaultTimeZone: regional(plain)["timeZone"] as? String ?? "system")
            let path = try savePanel(Data(text.utf8), suffix: ".ics")
            send("exportErgebnis", ["ok": path != nil, "pfad": path ?? "", "abgebrochen": path == nil,
                                    "anzahl": records.count,
                                    "bericht": "Calendar export completed. Application metadata and global reminder preferences are not ICS fields; use JSON backup for a complete profile copy."])
        case .erinnerung_einrichten:
            send("erinnerungStand", ["fehler": "macOS: reminders only while open and unlocked; no wake or background scheduler. Enable notifications in the application menu."])
        case .erinnerung_zeigen:
            guard plain != nil, notificationConsent else { throw BetaError("Native notifications require explicit permission in the application menu.") }
            guard ["notification", "sound", "both"].contains(request.text("art")) else { throw BetaError("Unsupported notification mode.") }
            if let fields = request.fields["calendarReceipt"] as? [String: Any] {
                try sendDurableCalendarReminder(request, fields: fields)
                return
            }
            var notificationID = UUID().uuidString
            if request.fields["einmalSchluessel"] != nil {
                let root = try Document.plain(plain!)
                let settings = (root["einstellungen"] as? [String: Any])?["erinnerung"] as? [String: Any] ?? [:]
                guard let enabled = settings["an"] as? NSNumber, CFGetTypeID(enabled) == CFBooleanGetTypeID(), enabled.boolValue,
                      let once = settings["schulferienEinmal"] as? NSNumber, CFGetTypeID(once) == CFBooleanGetTypeID(), once.boolValue,
                      request.text("einmalBuch") == (root["syncEpoch"] as? String ?? "") else {
                    throw BetaError("The school holiday reminder was withdrawn or its book changed.")
                }
                if schoolHolidayReceipts == nil {
                    schoolHolidayReceipts = SchoolHolidayReceiptStore(directory: store.file.deletingLastPathComponent())
                }
                guard let reserved = try schoolHolidayReceipts!.reserve(key: request.text("einmalSchluessel"),
                        book: root["syncEpoch"] as? String ?? "legacy-profile") else { return }
                notificationID = "school-holiday-once:" + reserved
            }
            showOrganizerNotification(request, id: notificationID)
        case .notiz_anhang_datei:
            guard plain != nil, request.text("aktion") == "save" else {
                throw BetaError("Attachments can be saved but are not opened automatically.")
            }
            let text = request.text("daten")
            let types = ["application/pdf": ".pdf", "image/png": ".png", "image/jpeg": ".jpg", "image/gif": ".gif", "image/webp": ".webp"]
            guard text.utf8.count <= 12_000_000, let separator = text.firstIndex(of: ",") else { throw BetaError("Invalid attachment.") }
            let prefix = String(text[..<separator])
            guard let type = types.first(where: { prefix == "data:" + $0.key + ";base64" }),
                  let bytes = Data(base64Encoded: String(text[text.index(after: separator)...])) else { throw BetaError("Invalid attachment encoding.") }
            let path = try savePanel(bytes, suffix: type.value)
            send("notizAnhangDateiErgebnis", ["id": request.fields["id"]!, "aktion": "save", "ok": path != nil, "abgebrochen": path == nil])
        }
    }
    @MainActor private func sendDurableCalendarReminder(_ request: Request, fields: [String: Any]) throws {
        let proof = try CalendarReminderReceiptRequest(fields)
        let generation = documentGeneration
        guard fileFolderDocumentIsCurrent(generation), let plain,
              proof.revision == CalendarReminderReceiptRequest.revision(of: plain) else {
            throw BetaError("The saved calendar reminder book changed.")
        }
        Task { @MainActor in
            do {
                guard fileFolderDocumentIsCurrent(generation), let web else { return }
                let result: Any = try await withCheckedThrowingContinuation { continuation in
                    web.callAsyncJavaScript("return window.App.macCalendarReminderDue(proof)", arguments: ["proof": fields],
                        in: nil, in: .page) { (result: Result<Any, Error>) in continuation.resume(with: result) }
                }
                guard result as? Bool == true, fileFolderDocumentIsCurrent(generation), notificationConsent,
                      let current = self.plain else { return }
                let saved = try NativeBookRestore.verifyCalendarReminderBook(store: store, loadedPlain: current,
                    encryption: encryption, authenticatedOrigin: authenticatedOrigin)
                let reservation = try proof.reservation(in: saved)
                let now = Int64(Date().timeIntervalSince1970 * 1000)
                guard proof.at <= now, now - proof.at <= 8 * 86_400_000 else { return }
                if calendarReminderReceipts == nil {
                    calendarReminderReceipts = CalendarReminderReceiptStore(directory: store.file.deletingLastPathComponent())
                }
                guard let reserved = try calendarReminderReceipts?.reserve(reservation, now: now) else { return }
                showOrganizerNotification(request, id: "detached-calendar:" + reserved)
            } catch {
                send("failure", ["cmd": "erinnerung_zeigen", "ok": false, "fehler": "Calendar reminder delivery could not be verified."])
            }
        }
    }

    private func showOrganizerNotification(_ request: Request, id: String) {
        let content = UNMutableNotificationContent()
        if request.text("art") != "sound" {
            content.title = request.text("kopf"); content.body = request.text("rumpf")
        }
        if request.text("art") != "notification" { content.sound = .default }
        UNUserNotificationCenter.current().add(UNNotificationRequest(identifier: id, content: content, trigger: nil)) { error in
            if error != nil { DispatchQueue.main.async { self.send("failure", ["cmd": "erinnerung_zeigen", "ok": false, "fehler": "Notification delivery failed."]) } }
        }
    }

    func windowShouldClose(_ sender: NSWindow) -> Bool { NSApp.terminate(nil); return false }
    func applicationShouldTerminate(_ sender: NSApplication) -> NSApplication.TerminateReply {
        if fileImport?.active == true || archivePickerActive || calendarRepairPromptActive { return .terminateCancel }
        if systemSyncBusy { return .terminateCancel }
        if restoreState == .activeIO { return .terminateCancel }
        if restoreState == .blockedRestartRequired { return .terminateNow }
        if closeApproved || web == nil { return .terminateNow }
        if closePending { return .terminateCancel }
        airPlay?.stop()
        closePending = true
        davFileCycle?.cancel()
        send("vorBeenden")
        DispatchQueue.main.asyncAfter(deadline: .now() + 35) {
            if self.closePending {
                self.closePending = false; NSApp.reply(toApplicationShouldTerminate: false)
                self.alert("Close was not acknowledged. The app remains open to protect unsaved changes.")
                self.startDAVFileCycle()
            }
        }
        return .terminateLater
    }
    func applicationWillTerminate(_ notification: Notification) {
        systemSyncTerminating = true
        suspendAutomaticSystemSync()
        NSWorkspace.shared.notificationCenter.removeObserver(self)
        NotificationCenter.default.removeObserver(self)
        closeApproved = true
        davAccounts?.invalidateBookAdmission()
        davFileCycle?.cancel()
        airPlay?.suspend()
    }
    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .sound])
    }
}

let application = NSApplication.shared
let host = Host()
application.setActivationPolicy(.regular)
application.delegate = host
application.run()
#else
import Foundation
fputs("Magnolie Organizer macOS requires macOS and Apple's SDK. This is not an emulator.\n", stderr)
exit(78)
#endif
