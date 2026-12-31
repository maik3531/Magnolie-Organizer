import XCTest
@testable import BetaCore

final class SystemAccountSyncRevocationTests: XCTestCase {
    func testRevocationKeepsEarlierEventAndRejectsLateFailureUntilDrain() throws {
        var s = SystemAccountSyncScheduler()
        s.request(now: 0)
        let old = try XCTUnwrap(s.beginPass(now: 2, available: true))
        s.retainGrants(["a", "b"])
        s.request(now: 3) // due at 5
        s.invalidateActivePass() // manual revoke of b
        s.request(now: 4) // due at 6, must not replace 5
        XCTAssertFalse(s.canRunSource(passID: old, grantID: "b", now: 5))
        XCTAssertNil(s.beginPass(now: 5, available: true))
        s.finishSource(passID: old, grantID: "a", outcome: .failed, now: 5)
        s.finishPass(id: old, now: 5)
        let fresh = try XCTUnwrap(s.beginPass(now: 5, available: true))
        s.retainGrants(["a"])
        XCTAssertTrue(s.canRunSource(passID: fresh, grantID: "a", now: 5))
        XCTAssertFalse(s.canRunSource(passID: fresh, grantID: "b", now: 5))
    }

    func testRevocationPreservesOtherSourcesCooldownAndFailureCount() throws {
        var s = SystemAccountSyncScheduler()
        s.request(now: 0)
        let old = try XCTUnwrap(s.beginPass(now: 2, available: true))
        s.retainGrants(["healthy", "failed", "revoked"])
        s.finishSource(passID: old, grantID: "healthy", outcome: .success, now: 3)
        s.finishSource(passID: old, grantID: "failed", outcome: .failed, now: 3)
        s.invalidateActivePass()
        s.request(now: 4)
        s.finishPass(id: old, now: 4)
        let fresh = try XCTUnwrap(s.beginPass(now: 6, available: true))
        s.retainGrants(["healthy", "failed"])
        XCTAssertFalse(s.canRunSource(passID: fresh, grantID: "healthy", now: 6))
        XCTAssertFalse(s.canRunSource(passID: fresh, grantID: "failed", now: 6))
        s.finishPass(id: fresh, now: 6)
        let cooldown = try XCTUnwrap(s.beginPass(now: 8, available: true))
        s.finishSource(passID: cooldown, grantID: "healthy", outcome: .success, now: 8)
        s.finishPass(id: cooldown, now: 8)
        XCTAssertNil(s.beginPass(now: 32, available: true))
        let retry = try XCTUnwrap(s.beginPass(now: 33, available: true))
        s.finishSource(passID: retry, grantID: "failed", outcome: .failed, now: 33)
        s.finishPass(id: retry, now: 33)
        XCTAssertNil(s.beginPass(now: 92, available: true))
        XCTAssertNotNil(s.beginPass(now: 93, available: true))
    }

    func testLateSuccessCannotReplacePreservedRetryOrPostponePoll() throws {
        var s = SystemAccountSyncScheduler()
        s.request(now: 0)
        let first = try XCTUnwrap(s.beginPass(now: 2, available: true))
        s.retainGrants(["a", "b"])
        s.finishSource(passID: first, grantID: "a", outcome: .deferred, now: 3)
        s.finishSource(passID: first, grantID: "b", outcome: .success, now: 3)
        s.finishPass(id: first, now: 3) // poll due at 303
        let old = try XCTUnwrap(s.beginPass(now: 18, available: true))
        s.invalidateActivePass()
        // Isolate invalidation from the host's additional event request.
        s.finishSource(passID: old, grantID: "a", outcome: .success, now: 19)
        s.finishPass(id: old, now: 19)
        let retry = try XCTUnwrap(s.beginPass(now: 19, available: true))
        s.retainGrants(["a"])
        XCTAssertTrue(s.canRunSource(passID: retry, grantID: "a", now: 19))
        s.finishSource(passID: retry, grantID: "a", outcome: .success, now: 19)
        s.finishPass(id: retry, now: 19)
        XCTAssertNil(s.beginPass(now: 302, available: true))
        XCTAssertNotNil(s.beginPass(now: 303, available: true))
    }
}
