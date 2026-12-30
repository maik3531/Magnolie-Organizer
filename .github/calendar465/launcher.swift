// #465 — swift launcher.swift BUNDLE.app RESULT_DIRECTORY
// Only for a fresh disposable GitHub-hosted Mac and the observer-equipped test build.
// LaunchServices/event pump: tools/smoke_app.swift at a8ec1a67b.
import Foundation
#if os(macOS)
import AppKit
import CryptoKit
import Darwin

typealias Object = [String: Any]
let fm = FileManager.default
let bundleID = "io.gitlab.maik3531.MagnolieOrganizer.macOSBeta"
let deadline = ProcessInfo.processInfo.systemUptime + 90
var phase = "preflight"
struct Failure: Error { let reason: String }
func require(_ ok: Bool, _ reason: String) throws {
    if !ok { throw Failure(reason: reason) }
}
func json(_ value: Any) throws -> Data {
    try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys, .fragmentsAllowed])
}
func object(_ bytes: Data) throws -> Object {
    guard let value = try JSONSerialization.jsonObject(with: bytes) as? Object else {
        throw Failure(reason: "expected a JSON object")
    }
    return value
}

// CalendarPairRepairTests.book(), with the same Berlin fallback on a past Sunday.
let retained = "fixture-retained-appointment", removed = "fixture-removed-appointment"
let other = "fixture-second-exception", kept = "fixture-task-kept", moved = "fixture-task-moved"
let source = "fixture-source", sourceName = "fixture-465.ics", wire = "fixture:wire-series"
let rid = "RECURRENCE-ID;RANGE=THISANDFUTURE;TZID=Europe/Berlin;VALUE=DATE-TIME:20201025T023000"
let epoch = UUID().uuidString.lowercased()
let probe = "synthetic-calendar-pair-465"
func fixture(repaired: Bool) -> Object {
    // The UI derives kalenderQuelle.anbieter from icsQuelleName on ordinary save.
    // Keep the source explicitly local (ICS) through cancel and the next admission.
    let row: Object = [
        "id": retained, "uid": "stored-instance", "icsQuelleId": source, "icsQuelleName": sourceName,
        "icsSerienUid": wire, "titel": "Fixture appointment 465", "datum": "2020-10-25", "zeit": "02:30",
        "icsRoundtrip": [rid, "UID:" + wire, "DTSTART;TZID=Europe/Berlin:20201025T023000"],
        "aufgaben": repaired ? [kept, moved] : [kept], "alarme": [String](),
        "unknown": ["handed-over": "beibehalten"]
    ]
    var duplicate = row, independent = row
    duplicate["id"] = removed
    duplicate["aufgaben"] = [moved]
    independent["id"] = other
    independent["uid"] = "another-stored-instance"
    independent["icsRoundtrip"] = ["RECURRENCE-ID;VALUE=DATE-TIME;TZID=Europe/Berlin:20201024T023000",
                                    "UID:" + wire, "DTSTART;TZID=Europe/Berlin:20201025T023000"]
    independent["aufgaben"] = [String]()
    let tasks: [Object] = [
        ["id": kept, "vonTermin": retained, "titel": "Fixture kept", "angelegt": 1_600_000_000_000, "erinnern": false],
        ["id": moved, "vonTermin": repaired ? retained : removed, "extra": "keep",
         "titel": "Fixture moved", "angelegt": 1_600_000_000_000, "erinnern": false]
    ]
    let settings: Object = ["erinnerung": ["an": false, "verpasste": false],
                            "allgemein": ["handbuchHinweisGezeigt": true],
                            "regional": ["language": "en", "timeZone": "UTC"],
                            "sync": ["beimStart": false]]
    return ["termine": repaired ? [row, independent] : [row, duplicate, independent],
            "aufgaben": tasks, "kontakte": [], "notizen": [], "einstellungen": settings,
            "syncEpoch": epoch, "syncMetadaten": ["syncEpoch": epoch], "futureProbe465": probe]
}

func checkBook(_ bytes: Data, repaired: Bool, normalized: Bool) throws {
    let book = try object(bytes), expected = fixture(repaired: repaired)
    let settings = book["einstellungen"] as? Object
    guard book["magnolie"] == nil, book["futureProbe465"] as? String == probe,
          book["syncEpoch"] as? String == epoch, (book["syncMetadaten"] as? Object)?["syncEpoch"] as? String == epoch,
          let reminder = (settings?["erinnerung"] as? Object)?["an"],
          try json(reminder) == json(false), (book["kontakte"] as? [Any])?.isEmpty == true,
          (book["notizen"] as? [Any])?.isEmpty == true else { throw Failure(reason: "book identity/settings") }
    for key in ["termine", "aufgaben"] {
        guard let rows = book[key] as? [Object], let targets = expected[key] as? [Object],
              rows.count == targets.count else { throw Failure(reason: "unexpected \(key) count") }
        for (row, target) in zip(rows, targets) {
            for (name, value) in target {
                guard let actual = row[name], try json(actual) == json(value) else {
                    throw Failure(reason: "unexpected \(key).\(name)")
                }
            }
            if normalized && key == "termine" {
                let local = row["kalenderQuelle"] as? Object
                try require(local?["id"] as? String == source && local?["name"] as? String == sourceName &&
                            local?["anbieter"] as? String == "ICS" &&
                            row["sync"] as? Bool == false && row["syncKalenderUid"] as? String == "" &&
                            (row["syncQuellen"] as? Object)?.isEmpty == true, "source changed")
            }
        }
    }
    if repaired { try require(!String(decoding: bytes, as: UTF8.self).contains(removed), "obsolete reference") }
}

// OpaqueUTF8Identity(parts:) and CalendarReminderReceiptRequest.family/anchor.
func digest(_ parts: [String]) -> String {
    var data = Data()
    func length(_ n: Int) {
        var value = UInt64(n).bigEndian
        withUnsafeBytes(of: &value) { data.append(contentsOf: $0) }
    }
    length(parts.count)
    for part in parts { length(part.utf8.count); data.append(contentsOf: part.utf8) }
    return SHA256.hash(data: data).map { String(format: "%02x", $0) }.joined()
}
func expectedAliases() throws -> Data {
    let family = digest(["macos-calendar-family-v1", epoch, source, wire, rid])
    func anchor(_ id: String) -> String { digest(["macos-calendar-local-v1", family, id]) }
    return try json(["version": 1, "families": [family: [anchor(retained): [anchor(removed)]]]] as Object)
}

func absent(_ url: URL) throws -> Bool {
    var info = stat()
    if lstat(url.path, &info) == 0 { return false }
    try require(errno == ENOENT, "cannot establish absence")
    return true
}
struct PrivateDirectory {
    let url: URL
    let identity: stat
    init(_ url: URL, create: Bool = true) throws {
        self.url = url
        if create { try require(mkdir(url.path, 0o700) == 0, "exclusive directory creation refused") }
        var info = stat()
        try require(lstat(url.path, &info) == 0, "directory missing")
        identity = info
        try verify()
    }
    func verify() throws {
        var info = stat()
        try require(url.resolvingSymlinksInPath().path == url.path && lstat(url.path, &info) == 0 &&
                    info.st_dev == identity.st_dev && info.st_ino == identity.st_ino &&
                    info.st_uid == getuid() && info.st_mode & mode_t(S_IFMT) == mode_t(S_IFDIR) &&
                    info.st_mode & 0o777 == 0o700, "private directory changed")
    }
    func names() throws -> Set<String> {
        try verify()
        return Set(try fm.contentsOfDirectory(atPath: url.path))
    }
    func read(_ name: String, privateBook: Bool = true) throws -> (data: Data, inode: ino_t) {
        try verify()
        let fd = open(url.appendingPathComponent(name).path, O_RDONLY | O_NOFOLLOW | O_CLOEXEC | O_NONBLOCK)
        try require(fd >= 0, "missing or unsafe file")
        let handle = FileHandle(fileDescriptor: fd, closeOnDealloc: false)
        defer { close(fd) }
        var info = stat()
        try require(fstat(fd, &info) == 0 && info.st_mode & mode_t(S_IFMT) == mode_t(S_IFREG) && info.st_uid == getuid() &&
                    info.st_nlink == 1 && info.st_mode & 0o777 == 0o600 &&
                    info.st_size > 0 && info.st_size <= (privateBook ? 4_194_304 : 1024), "unsafe file")
        let data = try handle.readToEnd() ?? Data()
        try require(data.count == info.st_size, "file changed")
        return (data, info.st_ino)
    }
}

func checkRecovery(_ profile: PrivateDirectory, before: Data?, backupName: inout String?) throws {
    try profile.verify()
    let folder = profile.url.appendingPathComponent("Recovery-macOS-Beta")
    let aliases = "detached-calendar-repair-aliases.json"
    for name in [".detached-calendar-repair.json", "detached-calendar-reminders.json"] {
        try require(try absent(profile.url.appendingPathComponent(name)), "pending transition or reminder")
    }
    guard let before else {
        try require(try absent(folder) && absent(profile.url.appendingPathComponent(aliases)), "unexpected repair on cancel")
        return
    }
    let recovery = try PrivateDirectory(folder, create: false)
    let names = try recovery.names(), prefix = "Magnolie Organizer macOS Beta-"
    guard names.count == 1, let name = names.first, name.hasPrefix(prefix), name.hasSuffix(".json"),
          UUID(uuidString: String(name.dropFirst(prefix.count).dropLast(5))) != nil,
          backupName == nil || name == backupName else { throw Failure(reason: "unexpected recovery files") }
    try require(try recovery.read(name).data == before, "backup differs from post-cancel bytes")
    try require(try profile.read(aliases).data == expectedAliases(), "wrong repair identity")
    backupName = name
}

func running() -> [NSRunningApplication] {
    NSRunningApplication.runningApplications(withBundleIdentifier: bundleID)
}
func waitUntil(_ condition: () throws -> Bool) throws {
    while ProcessInfo.processInfo.systemUptime < deadline {
        if try condition() { return }
        // Service both AppKit and the run loop for LaunchServices and termination updates.
        if let event = NSApp.nextEvent(matching: .any, until: Date(), inMode: .default, dequeue: true) {
            NSApp.sendEvent(event)
        }
        RunLoop.current.run(until: Date(timeIntervalSinceNow: 0.05))
    }
    throw Failure(reason: "deadline exceeded")
}
func launch(_ bundle: URL, environment: [String: String]) throws -> NSRunningApplication {
    try require(ProcessInfo.processInfo.systemUptime < deadline, "deadline exceeded")
    try require(running().isEmpty, "existing application refused")
    let config = NSWorkspace.OpenConfiguration()
    config.createsNewApplicationInstance = true
    config.activates = true
    config.addsToRecentItems = false
    config.environment = environment
    var finished = false
    var launched: NSRunningApplication?
    NSWorkspace.shared.openApplication(at: bundle, configuration: config) { app, error in
        DispatchQueue.main.async {
            if error == nil { launched = app }
            finished = true
        }
    }
    try waitUntil { finished }
    guard let app = launched, app.processIdentifier > 0, app.bundleIdentifier == bundleID,
          app.bundleURL?.resolvingSymlinksInPath().path == bundle.path, !app.isTerminated else {
        throw Failure(reason: "LaunchServices identity")
    }
    return app
}

func run() throws {
    let env = ProcessInfo.processInfo.environment
    guard CommandLine.arguments.count == 3, env["GITHUB_ACTIONS"] == "true",
          env["RUNNER_ENVIRONMENT"] == "github-hosted", let temp = env["RUNNER_TEMP"], temp.hasPrefix("/")
    else { throw Failure(reason: "requires fresh GitHub-hosted Mac: swift launcher.swift BUNDLE.app RESULT_DIRECTORY") }
    let root = URL(fileURLWithPath: temp, isDirectory: true).resolvingSymlinksInPath()
    let bundle = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true).resolvingSymlinksInPath()
    let target = URL(fileURLWithPath: CommandLine.arguments[2], isDirectory: true)
    let output = target.deletingLastPathComponent().resolvingSymlinksInPath().appendingPathComponent(target.lastPathComponent)
    try require(root.path != "/" && bundle.path.hasPrefix(root.path + "/") && bundle.pathExtension == "app" &&
                output.path.hasPrefix(root.path + "/") && !output.path.hasPrefix(bundle.path + "/") &&
                !["", ".", ".."].contains(target.lastPathComponent), "unsafe runner paths")
    guard let package = Bundle(url: bundle), package.bundleIdentifier == bundleID,
          let executable = package.executableURL?.resolvingSymlinksInPath(),
          executable.path.hasPrefix(bundle.path + "/Contents/MacOS/") else { throw Failure(reason: "unexpected bundle") }
    _ = NSApplication.shared
    NSApp.setActivationPolicy(.prohibited)
    NSApp.finishLaunching()
    let support = try fm.url(for: .applicationSupportDirectory, in: .userDomainMask, appropriateFor: nil, create: false)
    let path = support.appendingPathComponent(bundleID)
    try require(try absent(path) && running().isEmpty && support.resolvingSymlinksInPath().path == support.path,
                "existing or unsafe profile/process refused")
    let receipts = try PrivateDirectory(output)
    let profile = try PrivateDirectory(path)
    var launchPending = false, cleaned = false
    defer {
        // Never remove storage under a live or unaccounted-for process.
        if !cleaned && !launchPending && running().isEmpty, (try? profile.verify()) != nil {
            try? fm.removeItem(at: path)
        }
    }
    let primary = "organizer.json"
    let seed = try json(fixture(repaired: false))
    let fd = open(path.appendingPathComponent(primary).path, O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW | O_CLOEXEC, mode_t(0o600))
    try require(fd >= 0, "exclusive fixture creation failed")
    let handle = FileHandle(fileDescriptor: fd, closeOnDealloc: true)
    try handle.write(contentsOf: seed)
    try handle.close()
    var last = try profile.read(primary)
    try require(last.data == seed, "seed mismatch")
    var pids = Set<pid_t>(), proofs = [String: Data]()
    var postCancel: Data?, backupName: String?
    for action in ["cancel", "repair", "reopen"] {
        phase = action + "/launch"
        let repaired = action != "cancel"
        let name = action + ".json"
        try require(try receipts.names() == Set(proofs.keys), "unexpected receipt")
        try require(try profile.read(primary).data == last.data, "book changed between launches")
        launchPending = true
        let app = try launch(bundle, environment: [
            "GITHUB_ACTIONS": "true", "RUNNER_ENVIRONMENT": "github-hosted", "RUNNER_TEMP": temp,
            "MAGNOLIE_465_CASE": action, "MAGNOLIE_465_OUTPUT": output.path
        ])
        let pid = app.processIdentifier
        try require(pids.insert(pid).inserted && app.executableURL?.resolvingSymlinksInPath().path == executable.path,
                    "unexpected process")
        // Only a verified, ready, freshly launched application may receive a quit request.
        var confirmed = false, requested = false
        defer {
            if confirmed && !requested && !app.isTerminated {
                if app.terminate() { try? waitUntil { app.isTerminated } }
            }
            if app.isTerminated { launchPending = false }
        }
        phase = action + "/ready"
        let expected: Object = ["case": action, "pid": Int(pid), "clicks": action == "reopen" ? 0 : 1, "ready": true]
        try waitUntil {
            try require(!app.isTerminated, "early exit")
            // The observer publishes by linkat, then unlinks its temporary name.
            return try receipts.names() == Set(proofs.keys).union([name])
        }
        let receipt = try receipts.read(name, privateBook: false).data
        let canonical = try json(expected)
        // The observer uses compact JSONSerialization. Also reject duplicate keys.
        try require(try json(object(receipt)) == canonical && receipt.count == canonical.count, "observer mismatch")
        confirmed = true
        proofs[name] = receipt
        phase = action + "/before-quit"
        let ready = try profile.read(primary)
        try checkBook(ready.data, repaired: repaired, normalized: repaired)
        try checkRecovery(profile, before: postCancel, backupName: &backupName)
        if action == "repair" {
            try require(ready.inode != last.inode, "missing repair commit")
            // Compare the actual native commit with the complete normalized cancel
            // state. Only the duplicate and the two directions of its link may change.
            var expectedBook = try object(last.data)
            guard var rows = expectedBook["termine"] as? [Object], rows.count == 3,
                  var tasks = expectedBook["aufgaben"] as? [Object], tasks.count == 2 else {
                throw Failure(reason: "missing cancel source")
            }
            rows.remove(at: 1)
            rows[0]["aufgaben"] = [kept, moved]
            tasks[1]["vonTermin"] = retained
            expectedBook["termine"] = rows
            expectedBook["aufgaben"] = tasks
            try require(try json(object(ready.data)) == json(expectedBook), "unexpected repair changes")
        }
        phase = action + "/quit"
        requested = true
        try require(!app.isTerminated && app.terminate(), "Cocoa quit refused")
        try waitUntil { app.isTerminated && running().isEmpty }
        phase = action + "/disk"
        let saved = try profile.read(primary)
        try require(saved.inode != ready.inode, "normal quit did not atomically save")
        try checkBook(saved.data, repaired: repaired, normalized: true)
        try checkRecovery(profile, before: postCancel, backupName: &backupName)
        try require(try receipts.names() == Set(proofs.keys), "unexpected observer output")
        for (key, bytes) in proofs {
            try require(try receipts.read(key, privateBook: false).data == bytes, "receipt changed")
        }
        if action == "cancel" { postCancel = saved.data }
        if action == "reopen" {
            try require(try json(object(saved.data)) == json(object(last.data)), "reopen changed book")
        }
        last = saved
    }
    phase = "cleanup"
    try require(pids.count == 3 && backupName != nil && !launchPending && running().isEmpty, "incomplete run")
    try profile.verify()
    try fm.removeItem(at: path)
    cleaned = true
    try receipts.verify()
    for name in proofs.keys { try fm.removeItem(at: output.appendingPathComponent(name)) }
    try require(try receipts.names().isEmpty, "unexpected final output")
    let summary: Object = [
        "rawValueTZIDRange": true, "issue": 465, "success": true, "synthetic": true, "observerTestBuild": true,
        "distinctLaunchServicesProcesses": 3, "normalQuitAtomicSaves": 3,
        "clicks": ["cancel": 1, "repair": 1, "reopen": 0],
        "appointments": ["cancel": 3, "repair": 2, "reopen": 2],
        "exactPostCancelBackup": true, "sourceAndRecurrencePreserved": true,
        "savedICSProviderVerified": true, "icsQuelleName": sourceName,
        "unknownFieldsPreserved": true, "taskLinksRepaired": true,
        "repairAliasesVerified": true, "reopenUnchanged": true
    ]
    try json(summary).write(to: output.appendingPathComponent("result.json"), options: .withoutOverwriting)
}
do { try run() }
catch {
    let reason = (error as? Failure)?.reason ?? "I/O or JSON failure"
    fputs("#465 \(phase): \(reason)\n", stderr)
    exit(1)
}
#else
fputs("#465 requires a disposable GitHub-hosted Mac.\n", stderr)
exit(78)
#endif
