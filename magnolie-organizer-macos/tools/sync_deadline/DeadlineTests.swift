// Refs #786. Appended to the existing fixture suite in the isolated test package.
// No Apple object, keychain, permission prompt, account or live UI is involved.
private final class SystemAccountStore {
    enum Reply { case success, lateSuccess, lateError }
    let queue: DispatchQueue
    let entered = XCTestExpectation(description: "save entered")
    let release = DispatchSemaphore(value: 0)
    var reply = Reply.success
    var snapshot: SystemAccountSync.Snapshot!
    private(set) var writes = 0
    private(set) var returns = 0
    init(queue: DispatchQueue) { self.queue = queue }

    func applySync(operation: SystemAccountSync.Operation, source: SystemAccountSync.Source,
                   context: CalendarTimeContext, control: SystemSourceReadControl) throws -> SystemAccountSync.Record {
        dispatchPrecondition(condition: .onQueue(queue))
        writes += 1
        guard writes == 1 else { throw BetaError("Duplicate provider invocation") }
        defer { returns += 1 }
        var fields = operation.before.nativeFields
        fields.merge(operation.nativePatch) { _, value in value }
        let record = try SystemAccountSyncProjection.reproject(record: operation.before,
            nativeFields: fields, source: source, context: context)
        try operation.validateReadback(record)
        // The provider committed. Its reply is still outstanding.
        snapshot = try .init(source: source, records: [record])
        if reply != .success {
            entered.fulfill()
            guard release.wait(timeout: .now() + 90) == .success else {
                XCTFail("Provider watchdog expired")
                throw BetaError("Watchdog")
            }
            XCTAssertThrowsError(try control.check()) { XCTAssertTrue($0 is CancellationError) }
            if reply == .lateError { throw BetaError("Save response lost") }
        }
        return record
    }
}

extension SystemAccounts {
    fileprivate func install(_ snapshot: SystemAccountSync.Snapshot) -> SystemAccountStore {
        queue.sync {
            let provider = worker()
            provider.snapshot = snapshot
            return provider
        }
    }

    func requestAccess(_ kind: SystemSourcePolicy.Kind) async throws {}

    func syncSnapshot(sourceUID: String, start: Date, end: Date, context: CalendarTimeContext,
                      displayTimeZone: String) async throws -> SystemAccountSync.Snapshot {
        // Independent synthetic read. Can reach the host's journal check during a blocked save.
        let snapshot = try XCTUnwrap(store?.snapshot)
        XCTAssertEqual(sourceUID, snapshot.source.sourceUID)
        return snapshot
    }

    fileprivate func probe(_ uid: String) -> Bool {
        guard beginSyncWrite(uid) else { return false }
        endSyncWrite(uid)
        return true
    }

    fileprivate func rejectionReason(_ operation: SystemAccountSync.Operation,
                                      _ source: SystemAccountSync.Source,
                                      _ context: CalendarTimeContext) async -> String? {
        do {
            _ = try await applySync(operation: operation, source: source, context: context)
            return nil
        } catch {
            return (error as? SystemAccountSync.RejectedBeforeWrite)?.reason
        }
    }

    fileprivate func drain() async {
        await withCheckedContinuation { done in queue.async { done.resume() } }
    }
}

extension SystemAccountSyncTests {
    @MainActor func testLateSuccess() async throws { try await exercise(.lateSuccess, events(), "titel") }
    @MainActor func testLateFailure() async throws { try await exercise(.lateError, contacts(), "vorname") }
    @MainActor func testLostLocalReceipt() async throws { try await exercise(.success, reminders(), "titel") }

    @MainActor private func exercise(_ reply: SystemAccountStore.Reply, _ snapshot: Sync.Snapshot,
                                      _ field: String) async throws {
        typealias Ledger = SystemAccountSyncLedger
        let root = FileManager.default.temporaryDirectory.resolvingSymlinksInPath()
            .appendingPathComponent("deadline-" + UUID().uuidString)
        try FileManager.default.createDirectory(at: root, withIntermediateDirectories: false,
                                                attributes: [.posixPermissions: 0o700])
        defer { try? FileManager.default.removeItem(at: root) }
        let file = root.appendingPathComponent("SystemAccounts-Sync/organizer.json")
        let keys = SystemSyncMemoryKeys(), epoch = UUID(), source = snapshot.source
        let uid = source.sourceUID, context = try context(), accounts = SystemAccounts()
        let provider = accounts.install(snapshot)
        provider.reply = reply
        defer { provider.release.signal() }
        let binding = try Ledger.Binding(epoch: epoch, sourceUID: uid, sourceFingerprint: source.fingerprint,
            scope: Document.encode(["scope": source.scope, "displayTimeZone": source.displayTimeZone,
                                    "contract": "system-account-fields-v1"]))
        let request = try SystemAccountSyncAutomaticRequest(binding: binding, epoch: epoch,
            displayTimeZone: source.displayTimeZone).request(id: "synthetic-deadline")
        let profile = try AtomicStore(directory: root)
        _ = try profile.load()
        var initial = book()
        initial["syncEpoch"] = epoch.uuidString
        initial["syncMetadaten"] = ["syncEpoch": epoch.uuidString]
        try profile.commit(Document.encode(initial))
        let marker = "Synthetic change " + UUID().uuidString
        var commits = 0
        @MainActor func run(_ journal: Ledger) async -> [String: Any] {
            await SystemAccountSyncHost(ledger: journal).begin(request: request, accounts: accounts,
                context: context, isCurrent: { true }, disk: { try DAVBookDiskSnapshot.read(store: profile) },
                candidateWrite: { _ in }, ui: { script, args in
                    var result = args
                    result["ok"] = true
                    if script.contains("macOSBetaAdmitSystemSync") { return result }
                    let text = try XCTUnwrap(args["candidate"] as? String)
                    result["text"] = text
                    if script.contains("macOSBetaCommitSystemSync") {
                        commits += 1
                        try profile.commit(text)
                        if commits == 2 { throw BetaError("Lost local receipt") }
                    } else { XCTAssertTrue(script.contains("macOSBetaPrepareSystemSync")) }
                    return result
                }, translate: { $0 })
        }
        var ledger: Ledger? = try Ledger(profileDirectory: root, keys: keys)
        try ledger!.authorize(binding)
        let first = await run(ledger!)
        XCTAssertEqual(first["ok"] as? Bool, true, "\(first)")
        XCTAssertEqual(commits, 1)
        let baseline = try XCTUnwrap(ledger!.grant(for: binding)?.baseline)
        let changed = try edit(DAVBookDiskSnapshot.read(store: profile).book, source: source, values: [field: marker])
        try profile.commit(Document.encode(changed))
        let before = try DAVBookDiskSnapshot.read(store: profile).rawSHA256

        @MainActor func assertNoRetry(_ journal: Ledger, _ id: String, _ bytes: Data) async throws {
            let result = await run(journal)
            XCTAssertEqual(result["ok"] as? Bool, false)
            XCTAssertTrue((result["fehler"] as? String)?.contains("uncertain writes") == true, "\(result)")
            let pending = try XCTUnwrap(journal.pending(binding))
            XCTAssertEqual(pending.id, id)
            XCTAssertTrue(pending.uncertain)
            XCTAssertTrue(pending.readbacks.isEmpty && pending.rejected.isEmpty)
            XCTAssertNil(pending.candidate)
            XCTAssertThrowsError(try journal.willApply(runID: id, operationID: XCTUnwrap(pending.started.first)))
            XCTAssertThrowsError(try journal.discardWithoutEffects(runID: id))
            XCTAssertEqual(try journal.grant(for: binding)?.baseline, baseline)
            XCTAssertEqual(try Data(contentsOf: file), bytes)
            XCTAssertEqual(try DAVBookDiskSnapshot.read(store: profile).rawSHA256, before)
            XCTAssertEqual(commits, 1)
        }

        if reply == .success {
            let lost = await run(ledger!)
            XCTAssertEqual(lost["ok"] as? Bool, false)
            XCTAssertEqual(lost["fehler"] as? String, "Lost local receipt")
            let pending = try XCTUnwrap(ledger!.pending(binding))
            XCTAssertTrue(pending.allAcknowledged)
            XCTAssertEqual(pending.readbacks.count, 1)
            XCTAssertNotNil(pending.candidate)
            XCTAssertEqual(try ledger!.grant(for: binding)?.baseline, baseline)
            ledger = nil
            let reopened = try Ledger(profileDirectory: root, keys: keys)
            let recovered = await run(reopened)
            XCTAssertEqual(recovered["ok"] as? Bool, true, "\(recovered)")
            XCTAssertNil(try reopened.pending(binding))
            XCTAssertEqual(try XCTUnwrap(reopened.grant(for: binding)?.baseline), try XCTUnwrap(pending.nextBaseline))
            XCTAssertEqual(commits, 2)
        } else {
            let earliestTimeout = DispatchTime.now() + .seconds(20)
            let task = Task { @MainActor in await run(ledger!) }
            await fulfillment(of: [provider.entered], timeout: 15)
            let pending = try XCTUnwrap(ledger!.pending(binding))
            let op = try XCTUnwrap(Sync.Plan(payload: Ledger.decoded(pending.plan)).operations.first)
            XCTAssertEqual(pending.started, [op.id])
            XCTAssertTrue(pending.uncertain)
            let bytes = try Data(contentsOf: file)
            let envelope = try Document.object(String(decoding: bytes, as: UTF8.self))
            XCTAssertEqual(envelope["format"] as? String, "magnolie-system-sync-v1")
            XCTAssertNotNil(envelope["ciphertext"] as? String)
            XCTAssertNil(bytes.range(of: Data(marker.utf8)))
            let changedSource = try Sync.Source(kind: source.kind, sourceUID: uid, title: "Renamed",
                metadata: source.metadata, scope: source.scope, displayTimeZone: source.displayTimeZone)
            XCTAssertNotEqual(changedSource.fingerprint, source.fingerprint)
            func checkBusy() async {
                XCTAssertTrue(accounts.probe(SystemSourcePolicy.uid(source.kind, "independent")))
                guard !accounts.probe(uid) else { return XCTFail("Source released before native completion") }
                let reason = await accounts.rejectionReason(op, changedSource, context)
                XCTAssertEqual(reason, "A previous native write for this source is still running.")
            }
            await checkBusy()
            let timedOut = await task.value
            XCTAssertGreaterThanOrEqual(DispatchTime.now(), earliestTimeout)
            XCTAssertEqual(timedOut["ok"] as? Bool, false)
            XCTAssertTrue((timedOut["fehler"] as? String)?.contains("exceeded 20 seconds") == true, "\(timedOut)")
            await checkBusy()
            try await assertNoRetry(ledger!, pending.id, bytes)
            provider.release.signal()
            await accounts.drain()
            XCTAssertTrue(accounts.probe(uid), "Native completion did not release this source")
            ledger = nil
            let reopened = try Ledger(profileDirectory: root, keys: keys)
            XCTAssertEqual(try reopened.pending(binding)?.started, [op.id])
            try await assertNoRetry(reopened, pending.id, bytes)
        }
        XCTAssertEqual(provider.returns, 1)
        XCTAssertEqual(provider.writes, 1)
    }
}
