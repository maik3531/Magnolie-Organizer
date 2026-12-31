import XCTest
import BetaCore

final class EmptyGrantPollTests: XCTestCase {
    func testLastGrantRemovedThenManualRequest() throws {
        var scheduler = SystemAccountSyncScheduler()
        scheduler.request(now: 0)
        let first = try XCTUnwrap(scheduler.beginPass(now: 2, available: true))
        scheduler.retainGrants(["a"])
        scheduler.finishSource(passID: first, grantID: "a", outcome: .failed, now: 3)
        scheduler.finishPass(id: first, now: 3)
        scheduler.request(now: 4)
        let refresh = try XCTUnwrap(scheduler.beginPass(now: 6, available: true))
        scheduler.retainGrants([])
        scheduler.finishPass(id: refresh, now: 7)
        XCTAssertNil(scheduler.nextWake(now: 7, available: true))

        scheduler.request(now: 8)
        let manual = try XCTUnwrap(scheduler.beginPass(now: 10, available: true))
        scheduler.retainGrants(["b"])
        XCTAssertTrue(scheduler.canRunSource(passID: manual, grantID: "b", now: 10))
        scheduler.finishSource(passID: manual, grantID: "b", outcome: .success, now: 11)
        scheduler.finishPass(id: manual, now: 11)
        XCTAssertEqual(scheduler.nextWake(now: 11, available: true), 311)

        // A failed first ledger read supplies no snapshot.
        var fresh = SystemAccountSyncScheduler()
        fresh.request(now: 0)
        let poll = try XCTUnwrap(fresh.beginPass(now: 2, available: true))
        fresh.finishPass(id: poll, now: 3)
        XCTAssertEqual(fresh.nextWake(now: 3, available: true), 303)
    }

    func testRequestDuringEmptySnapshotSurvives() throws {
        var s = SystemAccountSyncScheduler()
        s.request(now: 0)
        let scan = try XCTUnwrap(s.beginPass(now: 2, available: true))
        s.retainGrants([])
        s.request(now: 3)
        s.finishPass(id: scan, now: 4)
        XCTAssertEqual(s.nextWake(now: 4, available: true), 6)
        let again = try XCTUnwrap(s.beginPass(now: 6, available: true))
        s.retainGrants([])
        s.finishPass(id: again, now: 7)
        XCTAssertNil(s.nextWake(now: 1000, available: true))
    }

    func testDelayedSeedDoesNotTriggerImmediateRetry() throws {
        var s = SystemAccountSyncScheduler()
        s.request(now: 0)
        let scan = try XCTUnwrap(s.beginPass(now: 2, available: true))
        s.retainGrants([])
        s.ensurePoll(now: 3)
        s.finishPass(id: scan, now: 4)
        XCTAssertEqual(s.nextWake(now: 4, available: true), 304)
        let again = try XCTUnwrap(s.beginPass(now: 304, available: true))
        s.retainGrants([])
        s.finishPass(id: again, now: 305)
        XCTAssertNil(s.nextWake(now: 305, available: true))
        s.ensurePoll(now: 309)
        XCTAssertEqual(s.nextWake(now: 309, available: true), 609)
    }
}
