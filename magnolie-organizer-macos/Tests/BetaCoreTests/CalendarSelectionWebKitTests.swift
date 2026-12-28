#if os(macOS)
import AppKit
import WebKit
import XCTest
@testable import BetaCore

// Refs #121, #1408. No EventKit, DAV, or account-service instance is created.
// The only provider input is a deterministic response to the current eds_status.
@MainActor final class CalendarSelectionWebKitTests: XCTestCase, WKScriptMessageHandler {
    private var web: WKWebView!
    private var messages: [Request] = []
    private var transportError: Error?
    private var root: URL!
    private var directory: URL!

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
        guard message.webView === web, message.frameInfo.isMainFrame, let raw = message.body as? String else { return }
        do {
            let request = try Request(raw)
            switch request.command {
            case .bereit, .speichern: messages.append(request)
            case .eds_status:
                // Opening Settings also emits a general, uncorrelated discovery.
                // Only the following request belongs to the Mac calendar section.
                if !request.text("requestId").isEmpty { messages.append(request) }
            case .contributor_pruefen, .baum_briefkasten_status, .dav_originale_freigaben_status, .feiertage: break
            default: throw BetaError("Unexpected native action: " + request.command.rawValue)
            }
        } catch { transportError = error }
    }

    private func take(_ command: Command) async throws -> Request {
        for _ in 0..<400 {
            if let error = transportError { throw error }
            if let i = messages.firstIndex(where: { $0.command == command }) { return messages.remove(at: i) }
            try await Task.sleep(nanoseconds: 50_000_000)
        }
        throw BetaError("Missing WebKit request: " + command.rawValue)
    }

    private func js(_ body: String, _ args: [String: Any] = [:]) async throws -> String {
        let value: Any = try await withCheckedThrowingContinuation { continuation in
            web.callAsyncJavaScript(body, arguments: args, in: nil, in: .page) { (result: Result<Any, Error>) in
                continuation.resume(with: result)
            }
        }
        return try XCTUnwrap(value as? String)
    }

    private func seed(_ ids: [String]?, _ primary: String) throws {
        directory = FileManager.default.temporaryDirectory.resolvingSymlinksInPath()
            .appendingPathComponent("Calendar1408-" + UUID().uuidString)
        let store = try AtomicStore(directory: directory)
        XCTAssertNil(try store.load())
        var sync: [String: Any] = ["kalenderUid": primary, "adressbuchUid": "book", "futureNative": ["keep":17]]
        if let ids { sync["kalenderUids"] = ids }
        let book: [String: Any] = ["termine": [], "kontakte": [], "notizen": [], "aufgaben": [],
            "einstellungen": ["sync": sync, "allgemein": ["handbuchHinweisGezeigt":true]]]
        try store.commit(Document.encode(book))
    }

    private func check(_ text: String, _ ids: [String], _ primary: String) throws {
        let settings = try XCTUnwrap(try Document.plain(text)["einstellungen"] as? [String: Any])
        let sync = try XCTUnwrap(settings["sync"] as? [String: Any])
        XCTAssertEqual(sync["kalenderUids"] as? [String], ids)
        XCTAssertEqual(sync["kalenderUid"] as? String, primary)
        XCTAssertEqual(sync["adressbuchUid"] as? String, "book")
        XCTAssertEqual((sync["futureNative"] as? [String: Any])?["keep"] as? Int, 17)
    }

    // One session owns exactly one profile lease and one nonpersistent WKWebView.
    // The following session can only obtain its book by reopening organizer.json.
    private func session(_ listed: [String], _ ids: [String], _ primary: String,
                         click: String? = nil, next: [String] = [], first: String = "",
                         previous: String? = nil) async throws -> String {
        let store = try AtomicStore(directory: directory)
        let plain = try XCTUnwrap(try store.load())
        if let previous {
            XCTAssertEqual(CalendarReminderReceiptRequest.revision(of: plain), previous)
            try check(plain, ids, primary)
        }
        let policy = try OrdinarySaveEpochPolicy(loadedPlain: plain)
        messages.removeAll()
        transportError = nil
        let config = WKWebViewConfiguration()
        config.websiteDataStore = .nonPersistent()
        config.userContentController.add(self, name: "calendarTest")
        config.userContentController.addUserScript(WKUserScript(source: "window.__MAGNOLIE_BRUECKE__='calendarTest';",
                                                               injectionTime: .atDocumentStart, forMainFrameOnly: true))
        web = WKWebView(frame: NSRect(x: 0, y: 0, width: 1200, height: 850), configuration: config)
        defer {
            config.userContentController.removeScriptMessageHandler(forName: "calendarTest")
            web.stopLoading()
            web = nil
        }
        web.loadFileURL(root.appendingPathComponent("web/index.html"), allowingReadAccessTo: root)
        _ = try await take(.bereit)
        let model = try await js("""
          MacBeta.receive('init', {daten: JSON.parse(book), neu:false, regional:{language:'en',timeZone:'UTC'},
            calendarDurableReceipts:true, calendarSavedRevision:revision});
          OrganizerTest.oeffneEinstellungen();
          document.getElementById('einst-tab-sync').click();
          return JSON.stringify(OrganizerTest.daten());
          """, ["book":plain, "revision":CalendarReminderReceiptRequest.revision(of: plain)])
        try check(model, ids, primary)
        let status = try await take(.eds_status)
        let requestID = status.text("requestId")
        XCTAssertFalse(requestID.isEmpty)
        let checked = try await js("""
          MacBeta.receive('edsStatus',{requestId:rid,macos:true,verfuegbar:true,
            permissions:{events:listed.length?'authorized':'denied'}, adressbuecher:[],
            kalender:listed.map(uid=>({uid,name:'Same name',art:'events',systemSyncFields:true}))});
          const boxes=[...document.querySelectorAll('#macos-system-calendars input[data-calendar-uid]')];
          if (boxes.length!==new Set([...listed,...expected]).size) throw Error('missing or duplicate calendar');
          return boxes.filter(x=>x.checked).map(x=>x.value).sort().join(',');
          """, ["rid":requestID, "listed":listed, "expected":ids])
        XCTAssertEqual(checked, ids.sorted().joined(separator:","))
        if let error = transportError { throw error }
        XCTAssertFalse(messages.contains { $0.command == .speichern })
        guard let click else {
            XCTAssertEqual(try store.durableSnapshotBytes(), Data(plain.utf8))
            return CalendarReminderReceiptRequest.revision(of: plain)
        }
        let changed = try await js("""
          const box=[...document.querySelectorAll('#macos-system-calendars input')].find(x=>x.value===uid);
          if (!box || box.disabled) throw Error('calendar cannot be toggled');
          box.click();
          window.calendarAck='pending';
          OrganizerTest.nachDauerhaftemSpeichern(()=>{window.calendarAck='ok'},()=>{window.calendarAck='error'});
          return JSON.stringify(OrganizerTest.daten());
          """, ["uid":click])
        try check(changed, next, first)
        let request = try await take(.speichern)
        let id = try XCTUnwrap(request.fields["id"] as? Int)
        try check(request.text("text"), next, first)
        let pending = try await js("MacBeta.receive('gespeichert',{id:id+1,ok:true}); return window.calendarAck;", ["id":id])
        XCTAssertEqual(pending, "pending")
        // Same unencrypted ordinary save path as Host.dispatch(.speichern).
        let text = try policy.prepare(candidate: request.text("text"))
        let candidate = try Document.plain(text)
        let recovery = (try? Document.assertNoLoss(Document.object(plain), candidate)) == nil
        try store.commit(text, preservingCurrent: recovery)
        let disk = try store.durableSnapshotBytes()
        XCTAssertEqual(disk, Data(text.utf8))
        try check(String(decoding:disk,as:UTF8.self), next, first)
        let revision = CalendarReminderReceiptRequest.revision(of: text)
        let acknowledged = try await js("""
          MacBeta.receive('gespeichert',{id,ok:true,standSha256:revision});
          return window.calendarAck;
          """, ["id":id,"revision":revision])
        XCTAssertEqual(acknowledged, "ok")
        if let error = transportError { throw error }
        XCTAssertFalse(messages.contains { $0.command == .speichern })
        print("1408 COMMIT click=\(click) selection=\(next) primary=\(first) checkpoint=\(recovery) hash=\(revision)")
        return revision
    }

    func testNativeCalendarSelection() async throws {
        _ = NSApplication.shared
        root = URL(fileURLWithPath: try XCTUnwrap(ProcessInfo.processInfo.environment["MACOS_BETA_UI_PATH"]))
        XCTAssertTrue(FileManager.default.fileExists(atPath:root.appendingPathComponent("web/index.html").path))
        typealias Step = ([String], String, [String], String)
        func run(_ label: String, _ seedIDs: [String]?, _ seedPrimary: String,
                 _ initial: [String], _ primary: String, _ steps: [Step]) async throws {
            try seed(seedIDs, seedPrimary)
            defer { try? FileManager.default.removeItem(at: directory) }
            var ids = initial, first = primary
            var previous: String?
            for (listed, uid, next, nextPrimary) in steps {
                previous = try await session(listed, ids, first, click: uid, next: next, first: nextPrimary, previous: previous)
                ids = next
                first = nextPrimary
            }
            _ = try await session(["b","a","off"], ids, first, previous: previous)
            print("1408 REOPEN \(label) cycles=\(steps.count) verified")
        }
        try await run("chain", ["off","a"], "off", ["off","a"], "off", [
            (["a","b"], "b", ["off","a","b"], "off"),
            (["b","a"], "a", ["off","b"], "off"),
            ([], "off", ["b"], "b"),
            (["off","a","b"], "a", ["b","a"], "b"),
            (["b","a"], "b", ["a"], "a"),
            ([], "a", [], ""),
            (["b","off","a"], "off", ["off"], "off"),
            (["b","a"], "b", ["off","b"], "off"),
            (["a","off"], "a", ["off","b","a"], "off"),
            (["a","off","b"], "off", ["b","a"], "b")
        ])
        try await run("legacy", nil, "off", ["off"], "off", [(["b"],"b",["off","b"],"off")])
        try await run("empty", [], "off", [], "", [(["off","b"],"b",["b"],"b")])
        try await run("secondary", ["a","off"], "off", ["a","off"], "off", [(["b","a"],"b",["a","off","b"],"off")])
        try await run("obsolete", ["b","a"], "off", ["b","a"], "b", [(["a","b","off"],"b",["a"],"a")])
    }
}
#endif
