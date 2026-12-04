#if os(macOS)
import AppKit
import BetaCore
import CryptoKit
import Darwin
import UserNotifications

/// Refs #680. Opt-in observation of the real import, save and notification path.
/// No test clock, permission bypass, notification producer or presentation change.
final class ReminderDeliveryProbe {
    private struct Case: Decodable {
        let id: String, title: String, uid: String
        let dueAt: Double
        let expected: Bool
    }
    private struct Manifest: Decodable {
        let schema: Int
        let runID: String, fixtureSHA256: String, executableSHA256: String
        let bundleID: String, sourceCommit: String
        let createdAt: Double, firstDueAt: Double, secondDueAt: Double, observeUntil: Double
        let cases: [Case]
    }
    struct State { let unlocked: Bool, consent: Bool, active: Bool }

    let profileDirectory: URL
    private let manifest: Manifest
    private let descriptor: Int32
    private let lock = NSLock()
    private var sequence = 0
    private var failed = false
    private var closed = false
    private var finishing = false
    private var requests: [String: String] = [:]
    private var delivered: Set<String> = []
    private var timer: Timer?
    private var lastStateHash: String?

    /// An invalid explicit probe must not fall through to the user's real book.
    static func configured() throws -> ReminderDeliveryProbe? {
        guard let path = ProcessInfo.processInfo.environment["MAGNOLIE_REMINDER_PROBE_DIR"] else { return nil }
        return try ReminderDeliveryProbe(path: path)
    }

    private static func matches(_ text: String, _ pattern: String) -> Bool {
        guard let range = text.range(of: pattern, options: .regularExpression) else { return false }
        return range.lowerBound == text.startIndex && range.upperBound == text.endIndex
    }
    private static func hash(_ bytes: Data) -> String {
        SHA256.hash(data: bytes).map { String(format: "%02x", $0) }.joined()
    }
    private static func regularData(at directory: Int32, name: String, limit: Int) throws -> Data {
        let fd = openat(directory, name, O_RDONLY | O_NOFOLLOW | O_CLOEXEC)
        guard fd >= 0 else { throw BetaError("Reminder probe input is missing or unsafe.") }
        defer { close(fd) }
        var metadata = stat()
        guard fstat(fd, &metadata) == 0, metadata.st_mode & mode_t(S_IFMT) == mode_t(S_IFREG),
              metadata.st_uid == getuid(), metadata.st_nlink == 1, metadata.st_mode & 0o077 == 0,
              metadata.st_size > 0, metadata.st_size <= off_t(limit) else {
            throw BetaError("Reminder probe input is not a private bounded file.")
        }
        var data = Data(count: Int(metadata.st_size))
        let count = data.withUnsafeMutableBytes { raw -> Int in
            var offset = 0
            while offset < raw.count {
                let result = read(fd, raw.baseAddress!.advanced(by: offset), raw.count - offset)
                if result < 0 && errno == EINTR { continue }
                if result <= 0 { return -1 }
                offset += result
            }
            return offset
        }
        guard count == data.count else { throw BetaError("Reminder probe input could not be read completely.") }
        return data
    }

    private init(path: String) throws {
        let directory = URL(fileURLWithPath: path, isDirectory: true)
        guard path.hasPrefix("/"), !path.contains("\0"),
              directory.standardizedFileURL.path == directory.path,
              directory.resolvingSymlinksInPath().path == directory.path else {
            throw BetaError("Choose an absolute reminder probe directory without symlinks.")
        }
        let parent = open(path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        guard parent >= 0 else { throw BetaError("Reminder probe directory is unavailable.") }
        defer { close(parent) }
        var metadata = stat()
        guard fstat(parent, &metadata) == 0, metadata.st_uid == getuid(),
              metadata.st_mode & 0o777 == 0o700 else {
            throw BetaError("Reminder probe directory must be owned by this user with mode 0700.")
        }
        let input = try Self.regularData(at: parent, name: "manifest.json", limit: 65_536)
        let parsed = try JSONDecoder().decode(Manifest.self, from: input)
        let now = Date().timeIntervalSince1970
        let identifiers = Set(["utc-task", "recurring-event", "confidential-control"])
        guard parsed.schema == 1, Self.matches(parsed.runID, "^[0-9a-f]{32}$"),
              [parsed.fixtureSHA256, parsed.executableSHA256].allSatisfy({ Self.matches($0, "^[0-9a-f]{64}$") }),
              Self.matches(parsed.sourceCommit, "^[0-9a-f]{40}$"),
              [parsed.createdAt, parsed.firstDueAt, parsed.secondDueAt, parsed.observeUntil].allSatisfy({ $0.isFinite }),
              parsed.createdAt <= now + 5, parsed.createdAt >= now - 900,
              parsed.firstDueAt >= now + 15, parsed.secondDueAt > parsed.firstDueAt,
              parsed.observeUntil >= parsed.secondDueAt + 65, parsed.observeUntil <= now + 1200,
              parsed.cases.count == 3, Set(parsed.cases.map(\.id)) == identifiers,
              parsed.cases.allSatisfy({ item in
                  item.title == "M680-\(parsed.runID)-\(item.id)" && item.uid == item.title + "@magnolie.test" &&
                  item.expected == (item.id != "confidential-control") && item.dueAt.isFinite &&
                  item.dueAt == (item.id == "recurring-event" ? parsed.secondDueAt : parsed.firstDueAt)
              }), parsed.bundleID == Bundle.main.bundleIdentifier,
              let executable = Bundle.main.executableURL,
              Self.hash(try Data(contentsOf: executable, options: .mappedIfSafe)) == parsed.executableSHA256 else {
            throw BetaError("Reminder probe manifest, time window or running application does not match.")
        }
        // Exclusive creation rejects reuse even after a prior crash. No existing profile is opened.
        guard mkdirat(parent, "profile", mode_t(0o700)) == 0 else {
            throw BetaError("Reminder probe profile already exists or could not be created.")
        }
        let output = openat(parent, "events.jsonl", O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, mode_t(0o600))
        guard output >= 0 else { throw BetaError("Reminder probe trace already exists or could not be created.") }
        manifest = parsed
        descriptor = output
        profileDirectory = directory.appendingPathComponent("profile", isDirectory: true)
        #if arch(arm64)
        let architecture = "arm64"
        #elseif arch(x86_64)
        let architecture = "x86_64"
        #else
        let architecture = "unknown"
        #endif
        record("start", ["pid": Int(getpid()), "bundleID": parsed.bundleID,
                         "executableSHA256": parsed.executableSHA256, "sourceCommit": parsed.sourceCommit,
                         "osVersion": ProcessInfo.processInfo.operatingSystemVersionString,
                         "architecture": architecture, "platform": "macOS"])
    }

    deinit { close(descriptor) }

    private func recordLocked(_ event: String, _ fields: [String: Any]) {
        guard !closed, !failed else { return }
        guard sequence < 3000 else { failed = true; diagnosticFailure(); return }
        var row = fields
        row["schema"] = 1; row["runID"] = manifest.runID
        row["seq"] = sequence + 1; row["time"] = Date().timeIntervalSince1970; row["event"] = event
        do {
            var bytes = try JSONSerialization.data(withJSONObject: row, options: [.sortedKeys])
            bytes.append(0x0a)
            let success = bytes.withUnsafeBytes { raw -> Bool in
                var offset = 0
                while offset < raw.count {
                    let result = write(descriptor, raw.baseAddress!.advanced(by: offset), raw.count - offset)
                    if result < 0 && errno == EINTR { continue }
                    if result <= 0 { return false }
                    offset += result
                }
                return true
            }
            guard success else { failed = true; diagnosticFailure(); return }
            sequence += 1
        } catch { failed = true; diagnosticFailure() }
    }
    private func diagnosticFailure() {
        fputs("Reminder probe trace failed; this run cannot establish delivery.\n", stderr)
    }
    private func record(_ event: String, _ fields: [String: Any] = [:]) {
        lock.lock(); defer { lock.unlock() }; recordLocked(event, fields)
    }

    func begin(state: @escaping () -> State) {
        observeSettings(reason: "start")
        let timer = Timer(timeInterval: 5, repeats: true) { [weak self] _ in
            guard let self else { return }
            let value = state()
            self.record("heartbeat", ["unlocked": value.unlocked, "consent": value.consent, "active": value.active])
            if Date().timeIntervalSince1970 >= self.manifest.observeUntil { self.finish() }
            else { self.observeCenter() }
        }
        self.timer = timer
        RunLoop.main.add(timer, forMode: .common)
        let initial = state()
        record("heartbeat", ["unlocked": initial.unlocked, "consent": initial.consent, "active": initial.active])
    }

    func consentRequested() { record("consent-requested"); observeSettings(reason: "before-consent") }
    func consentResult(granted: Bool, error: Error?) {
        var fields: [String: Any] = ["granted": granted]
        if let error = error as NSError? { fields["errorDomain"] = error.domain; fields["errorCode"] = error.code }
        record("consent-result", fields); observeSettings(reason: "after-consent")
    }

    func selected(bytes: Data, format: String) {
        guard format == "ics", Self.hash(bytes) == manifest.fixtureSHA256 else {
            record("unexpected-import"); return
        }
        record("fixture-selected", ["format": "ics", "fixtureSHA256": manifest.fixtureSHA256])
    }
    func importCommitted() { record("import-committed") }

    /// The observed document is the one just committed by the original save path.
    /// Only known synthetic identities and fixed-format ICS fields leave memory.
    func saved(plain: String) {
        guard let root = try? Document.plain(plain) else { record("invalid-saved-state"); return }
        var records: [[String: Any]] = []
        for section in ["aufgaben", "termine"] {
            for record in root[section] as? [[String: Any]] ?? [] {
                for item in manifest.cases {
                    let uidMatch = record["uid"] as? String == item.uid
                    let seriesMatch = record["icsSerienUid"] as? String == item.uid
                    let titleMatch = record["titel"] as? String == item.title
                    guard uidMatch || seriesMatch || titleMatch else { continue }
                    let raw = (record["icsRoundtrip"] as? [String] ?? []).filter {
                        $0.utf8.count <= 256 && (Self.matches($0, "^CLASS:(PUBLIC|CONFIDENTIAL|PRIVATE)$") ||
                        Self.matches($0, "^RRULE:[A-Z0-9=;,]+$") ||
                        Self.matches($0, "^(DUE|DTSTART|TRIGGER)(;VALUE=DATE-TIME)?:[0-9]{8}T[0-9]{6}Z$"))
                    }
                    var value: [String: Any] = ["caseID": item.id, "section": section,
                        "uid": uidMatch || seriesMatch ? item.uid : "", "uidMatch": uidMatch,
                        "seriesUIDMatch": seriesMatch, "titleMatch": titleMatch, "icsRoundtrip": raw]
                    if let remind = record["erinnern"] as? Bool { value["remind"] = remind }
                    if let done = record["erledigt"] as? Bool { value["done"] = done }
                    if let confidential = record["vertraulich"] as? Bool { value["confidential"] = confidential }
                    records.append(value)
                }
            }
        }
        let settings = root["einstellungen"] as? [String: Any] ?? [:]
        let reminders = settings["erinnerung"] as? [String: Any] ?? [:]
        let regional = settings["regional"] as? [String: Any] ?? [:]
        let security = settings["sicherheit"] as? [String: Any] ?? [:]
        // The probe profile is new, so preferences are synthetic. Bound their output nonetheless.
        let zone = regional["timeZone"] as? String ?? "system"
        let payload: [String: Any] = ["records": records,
            "remindersEnabled": reminders["an"] as? Bool ?? false,
            "includeConfidential": security["vertraulicheErinnerungen"] as? Bool ?? false,
            "leadMinutes": reminders["vorlauf"] as? Int ?? -1,
            "displayTimeZone": Self.matches(zone, "^[A-Za-z0-9_+./-]{1,128}$") ? zone : "invalid"]
        record("fixture-saved", payload)
        if let bytes = try? JSONSerialization.data(withJSONObject: payload, options: [.sortedKeys]) {
            let digest = Self.hash(bytes)
            if digest != lastStateHash { record("fixture-state", payload); lastStateHash = digest }
        }
    }

    func bridgeReceived(body: String, mode: String, unlocked: Bool, consent: Bool) -> String? {
        let cases = manifest.cases.filter { body.contains($0.title) }
        guard cases.count == 1, let item = cases.first else { record("unexpected-notification"); return nil }
        record("bridge-received", ["caseID": item.id, "mode": ["notification", "sound", "both"].contains(mode) ? mode : "invalid",
                                    "unlocked": unlocked, "consent": consent])
        return item.id
    }
    func submitted(caseID: String?, requestID: String, mode: String) {
        guard let caseID else { return }
        lock.lock()
        // Keep ownership even when an add races with the observation deadline.
        // The transcript stays closed, but normal termination can still remove
        // every synthetic request this process actually submitted.
        requests[requestID] = caseID
        recordLocked("submitted", ["caseID": caseID, "requestID": requestID, "mode": mode])
        lock.unlock()
        observeSettings(reason: "submission")
    }
    func completed(requestID: String, error: Error?) {
        lock.lock(); defer { lock.unlock() }
        guard let caseID = requests[requestID] else { return }
        var fields: [String: Any] = ["caseID": caseID, "requestID": requestID]
        if let error = error as NSError? {
            fields["errorDomain"] = error.domain; fields["errorCode"] = error.code
            recordLocked("submission-error", fields)
        } else { recordLocked("accepted", fields) }
    }
    func willPresent(_ notification: UNNotification) {
        lock.lock(); defer { lock.unlock() }
        let id = notification.request.identifier
        guard let caseID = requests[id] else { return }
        recordLocked("will-present", ["caseID": caseID, "requestID": id,
            "notificationTime": notification.date.timeIntervalSince1970])
    }

    private func observeSettings(reason: String, completion: (() -> Void)? = nil) {
        UNUserNotificationCenter.current().getNotificationSettings { [weak self] settings in
            self?.record("settings", ["reason": reason,
                "authorizationStatus": settings.authorizationStatus.rawValue,
                "alertSetting": settings.alertSetting.rawValue, "soundSetting": settings.soundSetting.rawValue,
                "notificationCenterSetting": settings.notificationCenterSetting.rawValue,
                "alertStyle": settings.alertStyle.rawValue])
            completion?()
        }
    }
    private func observeCenter(completion: (() -> Void)? = nil) {
        let group = DispatchGroup(), center = UNUserNotificationCenter.current()
        group.enter()
        center.getPendingNotificationRequests { [weak self] pending in
            if let self {
                self.lock.lock()
                self.recordLocked("pending", ["requestIDs": pending.map(\.identifier).filter { self.requests[$0] != nil }.sorted()])
                self.lock.unlock()
            }
            group.leave()
        }
        group.enter()
        center.getDeliveredNotifications { [weak self] notifications in
            if let self {
                self.lock.lock()
                for notification in notifications {
                    let id = notification.request.identifier
                    if let caseID = self.requests[id], self.delivered.insert(id).inserted {
                        self.recordLocked("delivered", ["caseID": caseID, "requestID": id,
                            "notificationTime": notification.date.timeIntervalSince1970])
                    }
                }
                self.lock.unlock()
            }
            group.leave()
        }
        group.notify(queue: .main) { completion?() }
    }

    private func cleanup() {
        lock.lock(); let ids = requests.keys.sorted(); lock.unlock()
        let center = UNUserNotificationCenter.current()
        center.removePendingNotificationRequests(withIdentifiers: ids)
        center.removeDeliveredNotifications(withIdentifiers: ids)
        record("cleanup", ["requestIDs": ids])
    }
    private func finish() {
        lock.lock()
        guard !finishing, !closed else { lock.unlock(); return }
        finishing = true; lock.unlock()
        timer?.invalidate(); timer = nil
        let group = DispatchGroup()
        group.enter(); observeSettings(reason: "finish") { group.leave() }
        group.enter(); observeCenter { group.leave() }
        group.notify(queue: .main) { [weak self] in
            guard let self else { return }
            self.lock.lock(); let alreadyClosed = self.closed; self.lock.unlock()
            guard !alreadyClosed else { return }
            self.cleanup()
            self.lock.lock()
            // A successful transcript is written only after both native snapshots
            // completed and the observations preceding it reached the file.
            if fsync(self.descriptor) == 0 {
                self.recordLocked("finished", ["finalSnapshotsComplete": true,
                    "nativeEnd": Date().timeIntervalSince1970])
                if fsync(self.descriptor) != 0 {
                    self.recordLocked("trace-error", ["reason": "final-sync"])
                    self.failed = true; self.diagnosticFailure()
                }
            } else {
                self.recordLocked("trace-error", ["reason": "observation-sync"])
                self.failed = true; self.diagnosticFailure()
            }
            self.closed = true; self.lock.unlock()
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 5) { [weak self] in
            guard let self else { return }
            self.lock.lock(); let incomplete = !self.closed; self.lock.unlock()
            if incomplete {
                self.record("observation-timeout")
                self.cleanup()
                self.lock.lock(); self.closed = true; self.lock.unlock()
            }
        }
    }
    func terminate() {
        timer?.invalidate(); timer = nil
        lock.lock(); let alreadyClosed = closed; lock.unlock()
        if !alreadyClosed { record("terminated") }
        cleanup()
        if !alreadyClosed {
            lock.lock()
            if fsync(descriptor) != 0 { failed = true; diagnosticFailure() }
            closed = true; lock.unlock()
        }
    }
}
#endif
