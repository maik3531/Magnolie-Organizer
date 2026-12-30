    // Diagnostic only: PreviousLedger is the pre-scheduler production writer, renamed in CI.
    func testLegacyProductionWriterPreservesManualGrantAndPendingWrite() throws {
        let root = try directory(), keys = SystemSyncMemoryKeys(), epoch = UUID()
        let selected = try binding(epoch, source: "manual-source")
        let prior = try PreviousLedger.Binding(epoch: epoch, sourceUID: selected.sourceUID,
            sourceFingerprint: selected.sourceFingerprint, scope: selected.scope)
        let oldID: String, runID: String
        do {
            let old = try PreviousLedger(profileDirectory: root, keys: keys)
            let grant = try old.authorize(prior)
            oldID = grant.id
            let op = try PreviousLedger.Operation(id: "legacy-operation",
                payload: PreviousLedger.encoded(["change": "synthetic"]))
            let run = try old.begin(binding: prior, input: PreviousLedger.encoded(book(epoch)),
                plan: PreviousLedger.encoded(["test": true]), operations: [op])
            runID = run.id
            try old.reserve(runID: run.id, readbacks: [op.id: 4096], candidate: 65536, baseline: 4096)
            try old.willApply(runID: run.id, operationID: op.id)
        }
        let upgraded = try Ledger(profileDirectory: root, keys: keys)
        XCTAssertEqual(try upgraded.grant(for: selected)?.id, oldID)
        XCTAssertEqual(try upgraded.enabledGrants(epoch: epoch).map(\.id), [oldID])
        XCTAssertTrue(try upgraded.automaticGrants(epoch: epoch).isEmpty)
        XCTAssertNil(try upgraded.grant(for: selected, requiringAutomatic: true))
        let pending = try XCTUnwrap(upgraded.pending(selected))
        XCTAssertEqual(pending.id, runID)
        XCTAssertEqual(pending.grantID, oldID)
        XCTAssertTrue(pending.uncertain)
        XCTAssertThrowsError(try upgraded.willApply(runID: runID, operationID: "legacy-operation"))
        XCTAssertThrowsError(try upgraded.revokeSource(epoch: epoch, sourceUID: selected.sourceUID))
        XCTAssertEqual(try upgraded.pending(selected)?.id, runID)
    }
