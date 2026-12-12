#if os(macOS)
import AppKit
import WebKit
import XCTest
@testable import BetaCore

/// Issue #258. The current complete projection talks through an actual WK bridge
/// to the same regional transaction/failure service as the production Host. Saves
/// use real private AtomicStore files. Only response delivery is delayed/replayed
/// deliberately; this is not an installed-app or production-window acceptance.
@MainActor final class RegionalSettingsWebKitTests: XCTestCase, WKScriptMessageHandler {
    private struct Reply {
        let method: String
        let payload: [String: Any]
    }
    private var web: WKWebView!
    private var store: AtomicStore!
    private var profile: URL!
    private var plain = ""
    private var savePolicy: OrdinarySaveEpochPolicy!
    private var initialized: XCTestExpectation?
    private var regionalArrived: XCTestExpectation?
    private var deferredSave: XCTestExpectation?
    private var closeReady: XCTestExpectation?
    private var transportError: Error?
    private var requests: [[String: Any]] = []
    private var replies: [Reply] = []
    private var preRegionalSnapshots: [String] = []
    private var ordinarySaves: [String] = []
    private var closeSnapshots: [String] = []
    private var conflictBeforeRegionalCommit = false
    private var externalBytes: Data?
    private let bridgeName = "regionalSettingsTest"

    private let seed = #"{"termine":[{"id":"local","titel":"Local","datum":"2026-07-01","zeit":"09:00","endDatum":"2026-07-01","endZeit":"10:00","icsRoundtrip":[]},{"id":"utc","titel":"UTC","datum":"2026-07-01","zeit":"07:00","endDatum":"2026-07-01","endZeit":"08:00","icsRoundtrip":["DTSTART:20260701T070000Z","DTEND:20260701T080000Z"]}],"aufgaben":[{"id":"due","titel":"Due","faellig":"2026-07-01","faelligZeit":"12:00","icsRoundtrip":[]}],"kontakte":[],"notizen":[{"id":"note","titel":"Note","text":"Before"}],"futureRoot":{"keep":"original"},"einstellungen":{"allgemein":{"handbuchHinweisGezeigt":true},"regional":{"language":"en","timeZone":"Europe/Berlin"}}}"#

    private func send(_ method: String, _ payload: [String: Any], initializing: Bool = false) {
        web.callAsyncJavaScript("""
            window.MacBeta.receive(method, payload);
            if (initializing) window.OrganizerTest.speichereJetzt();
            return true;
            """, arguments: ["method": method, "payload": payload, "initializing": initializing],
            in: nil, in: .page) { (result: Result<Any, Error>) in
                if case .failure(let error) = result { self.transportError = error }
                if method == "gespeichert" {
                    self.initialized?.fulfill()
                    self.initialized = nil
                }
            }
    }

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        do {
            guard message.frameInfo.isMainFrame, message.webView === web,
                  let raw = message.body as? String else { return }
            let request = try Request(raw)
            switch request.command {
            case .bereit:
                send("init", ["daten": try Document.plain(plain), "neu": false,
                              "regional": ["language": "en", "timeZone": "Europe/Berlin"]], initializing: true)
            case .speichern:
                let next = try savePolicy.prepare(candidate: request.text("text"))
                try store.commit(next)
                plain = next
                ordinarySaves.append(next)
                send("gespeichert", ["id": try XCTUnwrap(request.fields["id"]), "ok": true])
                deferredSave?.fulfill(); deferredSave = nil
            case .mutations_snapshot:
                _ = try store.checkpoint()
                send("mutationsSnapshot", ["token": request.text("token"), "ok": true])
            case .regional_einstellungen:
                requests.append(request.fields)
                preRegionalSnapshots.append(plain)
                do {
                    if conflictBeforeRegionalCommit {
                        conflictBeforeRegionalCommit = false
                        var external = try Document.plain(plain)
                        external["futureRoot"] = ["keep": "external change"]
                        let bytes = Data(try Document.encode(external).utf8)
                        try AtomicStore.write(bytes, to: store.file)
                        externalBytes = bytes
                    }
                    let committed = try RegionalSettingsTransaction.commit(request: request, plain: plain, store: store)
                    plain = committed.plain
                    XCTAssertEqual(try Data(contentsOf: store.file), Data(committed.storedText.utf8))
                    replies.append(Reply(method: "regionalErgebnis", payload: committed.response))
                } catch {
                    let failure = try XCTUnwrap(RegionalSettingsTransaction.failure(
                        requestFields: request.fields, message: error.localizedDescription))
                    replies.append(Reply(method: "failure", payload: failure))
                }
                // Hold the real result. The test controls only its delivery time.
                regionalArrived?.fulfill()
                regionalArrived = nil
            case .beenden_bereit:
                closeSnapshots.append(plain)
                closeReady?.fulfill(); closeReady = nil
            default: break
            }
        } catch {
            transportError = error
            initialized?.fulfill(); initialized = nil
            regionalArrived?.fulfill(); regionalArrived = nil
        }
    }

    private func javascript(_ source: String, arguments: [String: Any] = [:]) async throws -> Any {
        try await withCheckedThrowingContinuation { continuation in
            var finished = false
            let timeout = DispatchWorkItem {
                guard !finished else { return }
                finished = true
                continuation.resume(throwing: BetaError("Regional WKWebView evaluation exceeded 15 seconds."))
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 15, execute: timeout)
            web.callAsyncJavaScript(source, arguments: arguments, in: nil, in: .page) { (result: Result<Any, Error>) in
                guard !finished else { return }
                finished = true
                timeout.cancel()
                continuation.resume(with: result)
            }
        }
    }

    private func start() async throws {
        let path = try XCTUnwrap(ProcessInfo.processInfo.environment["MACOS_BETA_UI_PATH"],
                                "Native regional tests require the current generated Mac UI; absence is not a pass.")
        let root = URL(fileURLWithPath: path)
        XCTAssertTrue(FileManager.default.fileExists(atPath: root.appendingPathComponent("web/index.html").path))
        _ = NSApplication.shared
        profile = FileManager.default.temporaryDirectory.resolvingSymlinksInPath()
            .appendingPathComponent("regional-258-" + UUID().uuidString, isDirectory: true)
        store = try AtomicStore(directory: profile)
        XCTAssertNil(try store.load())
        try store.commit(seed)
        plain = seed
        savePolicy = try OrdinarySaveEpochPolicy(loadedPlain: seed)
        let configuration = WKWebViewConfiguration()
        configuration.websiteDataStore = .nonPersistent()
        configuration.userContentController.add(self, name: bridgeName)
        configuration.userContentController.addUserScript(WKUserScript(
            source: "window.__MAGNOLIE_BRUECKE__='regionalSettingsTest';",
            injectionTime: .atDocumentStart, forMainFrameOnly: true))
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: 1200, height: 850), configuration: configuration)
        let loaded = expectation(description: "The actual projection initializes and its native save is acknowledged")
        initialized = loaded
        web.loadFileURL(root.appendingPathComponent("web/index.html"), allowingReadAccessTo: root)
        await fulfillment(of: [loaded], timeout: 25)
        if let transportError { throw transportError }
    }

    private func stopWeb() {
        if let web {
            web.stopLoading()
            web.configuration.userContentController.removeScriptMessageHandler(forName: bridgeName)
        }
        web = nil
    }

    private func cleanup() {
        stopWeb()
        store = nil
        if let profile { try? FileManager.default.removeItem(at: profile) }
    }

    private func requestChange(to zone: String) async throws {
        let before = requests.count
        let arrived = expectation(description: "The regional request follows a real durable ordinary SaveACK")
        regionalArrived = arrived
        _ = try await javascript("""
            document.getElementById('knopf-einstellungen').click();
            document.getElementById('einst-tab-regional').click();
            const field = document.getElementById('regional-zeitzone');
            field.value = zone;
            if (field.value !== zone) throw new Error('Regional zone unavailable');
            OrganizerTest.daten().notizen[0].text = 'Dirty before ' + zone;
            document.getElementById('regional-speichern').click();
            return true;
            """, arguments: ["zone": zone])
        await fulfillment(of: [arrived], timeout: 20)
        if let transportError { throw transportError }
        XCTAssertEqual(requests.count, before + 1)
        XCTAssertEqual(replies.count, requests.count)
    }

    private func deliver(_ reply: Reply) async throws {
        _ = try await javascript("window.MacBeta.receive(method, payload); return true;",
                                 arguments: ["method": reply.method, "payload": reply.payload])
    }

    private func state() async throws -> [String: Any] {
        let value = try await javascript("""
            OrganizerTest.baueEinstellungen();
            document.getElementById('einst-tab-regional').click();
            return {disabled: document.getElementById('regional-speichern').disabled,
                    zone: OrganizerTest.daten().einstellungen.regional.timeZone};
            """)
        return try XCTUnwrap(value as? [String: Any])
    }

    private func record(_ text: String, collection: String, id: String) throws -> [String: Any] {
        let root = try Document.plain(text)
        let records = try XCTUnwrap(root[collection] as? [[String: Any]])
        return try XCTUnwrap(records.first { $0["id"] as? String == id })
    }

    private func assertOldZoneAnchors(_ text: String, utc: String) throws {
        let event = try record(text, collection: "termine", id: "local")
        let task = try record(text, collection: "aufgaben", id: "due")
        let eventLines = try XCTUnwrap(event["icsRoundtrip"] as? [String])
        XCTAssertTrue(eventLines.contains("DTSTART;TZID=Europe/Berlin:20260701T090000"))
        XCTAssertTrue(eventLines.contains("DTEND;TZID=Europe/Berlin:20260701T100000"))
        XCTAssertTrue((task["icsRoundtrip"] as? [String] ?? []).contains("DUE;TZID=Europe/Berlin:20260701T120000"))
        XCTAssertEqual(try Document.encode(record(text, collection: "termine", id: "utc")), utc)
    }

    func testRealRegionalRepliesAreCorrelatedWhileMissingAndOldRepliesKeepTheFence() async throws {
        defer { cleanup() }
        try await start()
        let utc = try Document.encode(record(plain, collection: "termine", id: "utc"))
        try await requestChange(to: "Asia/Tokyo")
        let first = try XCTUnwrap(replies.first)
        XCTAssertEqual(first.method, "regionalErgebnis")
        XCTAssertEqual(first.payload["ok"] as? Bool, true)
        let firstID = try XCTUnwrap(first.payload["requestId"] as? String)
        XCTAssertFalse(firstID.isEmpty)
        XCTAssertEqual(firstID, requests[0]["requestId"] as? String)
        try assertOldZoneAnchors(XCTUnwrap(preRegionalSnapshots.first), utc: utc)
        var current = try await state()
        XCTAssertEqual(current["disabled"] as? Bool, true)
        XCTAssertEqual(current["zone"] as? String, "Europe/Berlin")

        // A completed native disk write is not a UI receipt. In the actual WK
        // event loop the missing response must survive a newly built form.
        _ = try await javascript("""
            await new Promise(resolve => setTimeout(resolve, 300));
            for (let i = 0; i < 3; i++) {
                OrganizerTest.baueEinstellungen();
                document.getElementById('einst-tab-regional').click();
                document.getElementById('regional-zeitzone').value = 'UTC';
                document.getElementById('regional-speichern').click();
            }
            await new Promise(resolve => setTimeout(resolve, 100));
            return true;
            """)
        XCTAssertEqual(requests.count, 1, "No second native write while the first reply is missing")
        for id in [nil, "unrelated-regional-operation"] as [String?] {
            var unrelated = first.payload
            if let id { unrelated["requestId"] = id }
            else { unrelated.removeValue(forKey: "requestId") }
            try await deliver(Reply(method: first.method, payload: unrelated))
            current = try await state()
            XCTAssertEqual(current["disabled"] as? Bool, true)
            XCTAssertEqual(current["zone"] as? String, "Europe/Berlin")
        }
        var malformed = first.payload
        malformed["ok"] = "true"
        try await deliver(Reply(method: first.method, payload: malformed))
        current = try await state()
        XCTAssertEqual(current["disabled"] as? Bool, true, "A truthy string is not a native success receipt")
        var noSettings = first.payload
        noSettings.removeValue(forKey: "regional")
        var wrongSettings = first.payload
        var changed = try XCTUnwrap(first.payload["regional"] as? [String: String])
        changed["timeZone"] = "UTC"
        wrongSettings["regional"] = changed
        var extraSettings = first.payload
        changed = try XCTUnwrap(first.payload["regional"] as? [String: String])
        changed["unrequested"] = "value"
        extraSettings["regional"] = changed
        for invalid in [noSettings, wrongSettings, extraSettings] {
            try await deliver(Reply(method: first.method, payload: invalid))
            current = try await state()
            XCTAssertEqual(current["disabled"] as? Bool, true, "The native receipt must confirm exactly the requested settings")
            XCTAssertEqual(current["zone"] as? String, "Europe/Berlin")
        }

        try await deliver(first)
        current = try await state()
        XCTAssertEqual(current["disabled"] as? Bool, false)
        XCTAssertEqual(current["zone"] as? String, "Asia/Tokyo")
        try await requestChange(to: "UTC")
        let second = try XCTUnwrap(replies.last)
        XCTAssertEqual(second.method, "regionalErgebnis")
        XCTAssertNotEqual(second.payload["requestId"] as? String, firstID)
        try await deliver(first)
        current = try await state()
        XCTAssertEqual(current["disabled"] as? Bool, true, "An old success cannot acknowledge the next operation")
        XCTAssertEqual(current["zone"] as? String, "Asia/Tokyo")

        // A held reply leaves the native file ahead of the displayed settings.
        // Editing or quitting here must not overwrite UTC with the old Tokyo
        // settings while still claiming a successful native regional change.
        let writesBeforeReply = ordinarySaves.count
        let committedBeforeReply = try Data(contentsOf: store.file)
        let deferredNote = "Deferred edit while regional reply is pending"
        _ = try await javascript("""
            OrganizerTest.daten().notizen[0].text = note;
            OrganizerTest.speichereJetzt();
            window.MacBeta.receive('vorBeenden', {});
            await new Promise(resolve => setTimeout(resolve, 150));
            return true;
            """, arguments: ["note": deferredNote])
        XCTAssertEqual(ordinarySaves.count, writesBeforeReply, "Ordinary saves await the outstanding regional reply")
        XCTAssertTrue(closeSnapshots.isEmpty, "The app cannot acknowledge quitting before regional reconciliation")
        XCTAssertEqual(try Data(contentsOf: store.file), committedBeforeReply)
        try await deliver(first)
        XCTAssertEqual(ordinarySaves.count, writesBeforeReply, "An old reply cannot release a deferred save")
        XCTAssertTrue(closeSnapshots.isEmpty)
        let saved = expectation(description: "The deferred note is durably saved with the confirmed regional values")
        let closed = expectation(description: "Quitting is acknowledged only after the reconciled save is confirmed")
        deferredSave = saved
        closeReady = closed
        try await deliver(second)
        await fulfillment(of: [saved, closed], timeout: 10)
        if let transportError { throw transportError }
        XCTAssertEqual(ordinarySaves.count, writesBeforeReply + 1)
        let resumed = try XCTUnwrap(ordinarySaves.last)
        let resumedRoot = try Document.plain(resumed)
        let resumedSettings = try XCTUnwrap(resumedRoot["einstellungen"] as? [String: Any])
        XCTAssertEqual((resumedSettings["regional"] as? [String: Any])?["timeZone"] as? String, "UTC")
        XCTAssertEqual(try record(resumed, collection: "notizen", id: "note")["text"] as? String, deferredNote)
        XCTAssertFalse(closeSnapshots.isEmpty)
        XCTAssertTrue(closeSnapshots.allSatisfy { $0 == resumed }, "Close acknowledges the post-reply durable snapshot")
        current = try await state()
        XCTAssertEqual(current["disabled"] as? Bool, false)
        XCTAssertEqual(current["zone"] as? String, "UTC")
        try await deliver(first)
        current = try await state()
        XCTAssertEqual(current["zone"] as? String, "UTC", "Duplicate old replies cannot revert accepted settings")
        XCTAssertEqual(requests.count, 2)
        try assertOldZoneAnchors(plain, utc: utc)
        let exact = try Data(contentsOf: store.file)
        XCTAssertEqual(exact, Data(plain.utf8))
        stopWeb()
        store = nil
        let reopened = try AtomicStore(directory: profile)
        XCTAssertEqual(Data(try XCTUnwrap(reopened.load()).utf8), exact)
    }

    func testNativeStorageConflictReturnsCorrelatedFailureWithoutReplacingBook() async throws {
        defer { cleanup() }
        try await start()
        conflictBeforeRegionalCommit = true
        try await requestChange(to: "Asia/Tokyo")
        let failure = try XCTUnwrap(replies.first)
        XCTAssertEqual(failure.method, "failure")
        XCTAssertEqual(failure.payload["cmd"] as? String, "regional_einstellungen")
        XCTAssertEqual(failure.payload["ok"] as? Bool, false)
        XCTAssertEqual(failure.payload["requestId"] as? String, requests[0]["requestId"] as? String)
        XCTAssertTrue((failure.payload["fehler"] as? String ?? "").contains("changed externally"))
        let external = try XCTUnwrap(externalBytes)
        XCTAssertEqual(try Data(contentsOf: store.file), external)
        var unrelated = failure.payload
        unrelated["requestId"] = "old-failed-operation"
        try await deliver(Reply(method: failure.method, payload: unrelated))
        var current = try await state()
        XCTAssertEqual(current["disabled"] as? Bool, true)
        XCTAssertEqual(current["zone"] as? String, "Europe/Berlin")
        try await deliver(failure)
        current = try await state()
        XCTAssertEqual(current["disabled"] as? Bool, false, "Only the matching native failure releases retry")
        XCTAssertEqual(current["zone"] as? String, "Europe/Berlin")
        XCTAssertEqual(try Data(contentsOf: store.file), external)
        XCTAssertEqual(requests.count, 1)
        stopWeb()
        store = nil
        let reopened = try AtomicStore(directory: profile)
        XCTAssertEqual(Data(try XCTUnwrap(reopened.load()).utf8), external)
    }
}
#endif
