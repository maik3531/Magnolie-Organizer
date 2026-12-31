import Foundation
import XCTest
@testable import BetaCore

final class SystemAccountSyncSchedulerTests: XCTestCase {
    typealias Scheduler = SystemAccountSyncScheduler

    private func requested(_ ids: Set<String> = ["grant-a"], at now: TimeInterval = 0) -> Scheduler {
        var scheduler = Scheduler()
        scheduler.retainGrants(ids)
        scheduler.request(now: now)
        return scheduler
    }

    private func start(_ scheduler: inout Scheduler, at now: TimeInterval) throws -> UUID {
        try XCTUnwrap(scheduler.beginPass(now: now, available: true))
    }

    func testWakeIdleFallbackAndFirstRequest() throws {
        var s = Scheduler()
        XCTAssertNil(s.nextWake(now: 0, available: true))
        s.ensurePoll(now: 10)
        s.ensurePoll(now: 20)
        XCTAssertEqual(s.nextWake(now: 20, available: true), 310)
        s.request(now: 21)
        s.request(now: 22)
        XCTAssertEqual(s.nextWake(now: 22, available: true), 23)
        let pass = try start(&s, at: 23)
        s.finishPass(id: pass, now: 24)
        XCTAssertEqual(s.nextWake(now: 24, available: true), 324)
        XCTAssertNil(s.nextWake(now: .nan, available: true))
    }

    func testWakeBlockedDoesNotConsumeOrReplay() throws {
        var s = requested([])
        XCTAssertEqual(s.nextWake(now: 1, available: false), 2)
        XCTAssertNil(s.beginPass(now: 2, available: false))
        XCTAssertEqual(s.nextWake(now: 2, available: false), 17)
        XCTAssertEqual(s.nextWake(now: 17, available: true), 19)
        XCTAssertNil(s.beginPass(now: 900, available: false))
        let pass = try start(&s, at: 915)
        s.finishPass(id: pass, now: 916)
        XCTAssertEqual(s.nextWake(now: 916, available: true), 1216)
    }

    func testWakeRetryTargetsAndPollSurviveGrantRemoval() throws {
        var s = requested(["a", "b", "c"])
        let pass = try start(&s, at: 2)
        s.finishSource(passID: pass, grantID: "a", outcome: .success, now: 3)
        s.finishSource(passID: pass, grantID: "b", outcome: .failed, now: 4)
        s.finishSource(passID: pass, grantID: "c", outcome: .deferred, now: 5)
        s.finishPass(id: pass, now: 6)
        XCTAssertEqual(s.nextWake(now: 6, available: true), 20)
        let retry = try start(&s, at: 20)
        XCTAssertFalse(s.canRunSource(passID: retry, grantID: "a", now: 20))
        s.finishSource(passID: retry, grantID: "c", outcome: .success, now: 21)
        s.finishPass(id: retry, now: 22)
        XCTAssertEqual(s.nextWake(now: 22, available: true), 34)
        s.retainGrants(["a", "c"])
        XCTAssertEqual(s.nextWake(now: 23, available: true), 306)
    }

    func testWakeWaitsForCompletionAcrossRevocationAndSleep() throws {
        var s = requested([])
        let pass = try start(&s, at: 2)
        s.request(now: 3)
        XCTAssertNil(s.nextWake(now: 6, available: true))
        s.finishPass(id: pass, now: 7)
        XCTAssertEqual(s.nextWake(now: 7, available: true), 9)
        let retiring = try start(&s, at: 9)
        s.invalidateActivePass()
        s.request(now: 10)
        XCTAssertNil(s.nextWake(now: 10, available: true))
        s.finishPass(id: retiring, now: 11)
        XCTAssertEqual(s.nextWake(now: 11, available: true), 12)
        let sleeping = try start(&s, at: 12)
        s.invalidate()
        s.request(now: 50)
        XCTAssertNil(s.nextWake(now: 50, available: true))
        s.finishPass(id: sleeping, now: 51)
        XCTAssertEqual(s.nextWake(now: 51, available: true), 52)
        s.invalidate()
        XCTAssertNil(s.nextWake(now: 52, available: true))
    }

    func testBurstKeepsFirstDeadlineWithoutStarvation() throws {
        var scheduler = requested(at: 10)
        for now in stride(from: 10.1, through: 11.9, by: 0.1) { scheduler.request(now: now) }
        XCTAssertNil(scheduler.beginPass(now: 11.99, available: true))
        let pass = try start(&scheduler, at: 12)
        XCTAssertTrue(scheduler.canRunSource(passID: pass, grantID: "grant-a", now: 12))
    }

    func testPeriodicFallbackWithoutNotifications() throws {
        var scheduler = Scheduler()
        scheduler.retainGrants(["grant-a"])
        XCTAssertNil(scheduler.beginPass(now: 100, available: true))
        XCTAssertNil(scheduler.beginPass(now: 399.99, available: true))
        let pass = try start(&scheduler, at: 400)
        scheduler.finishSource(passID: pass, grantID: "grant-a", outcome: .success, now: 401)
        scheduler.finishPass(id: pass, now: 401)
        XCTAssertNil(scheduler.beginPass(now: 700.99, available: true))
        XCTAssertNotNil(scheduler.beginPass(now: 701, available: true))
    }

    func testUnavailableBookRetainsRequestAndCannotStart() throws {
        var scheduler = requested()
        for now in [2, 20, 600] as [TimeInterval] {
            XCTAssertNil(scheduler.beginPass(now: now, available: false))
        }
        _ = try start(&scheduler, at: 601)
    }

    func testInFlightNotificationsProduceOneDebouncedFollowUp() throws {
        var scheduler = requested()
        let pass = try start(&scheduler, at: 2)
        for now in [3, 4, 8, 20] as [TimeInterval] {
            scheduler.request(now: now)
            XCTAssertNil(scheduler.beginPass(now: now, available: true))
        }
        scheduler.finishSource(passID: pass, grantID: "grant-a", outcome: .success, now: 20)
        scheduler.finishPass(id: pass, now: 20)
        XCTAssertNil(scheduler.beginPass(now: 21.99, available: true))
        let followUp = try start(&scheduler, at: 22)
        XCTAssertNotEqual(pass, followUp)
        XCTAssertNil(scheduler.beginPass(now: 100, available: true))
    }

    func testStalePassCannotReleaseAnActivePass() throws {
        var scheduler = requested()
        let pass = try start(&scheduler, at: 2)
        scheduler.finishPass(id: UUID(), now: 3)
        scheduler.request(now: 4)
        XCTAssertNil(scheduler.beginPass(now: 6, available: true))
        XCTAssertTrue(scheduler.canRunSource(passID: pass, grantID: "grant-a", now: 6))
    }

    func testInvalidationWaitsForActualCompletionAndPreservesNewRequest() throws {
        var scheduler = requested()
        let old = try start(&scheduler, at: 2)
        scheduler.invalidate()
        scheduler.retainGrants(["grant-a"])
        scheduler.request(now: 3)
        XCTAssertFalse(scheduler.canRunSource(passID: old, grantID: "grant-a", now: 4))
        scheduler.finishSource(passID: old, grantID: "grant-a", outcome: .failed, now: 4)
        XCTAssertNil(scheduler.beginPass(now: 5, available: true))
        scheduler.finishPass(id: old, now: 6)
        let current = try start(&scheduler, at: 6)
        XCTAssertTrue(scheduler.canRunSource(passID: current, grantID: "grant-a", now: 6))
        scheduler.finishSource(passID: old, grantID: "grant-a", outcome: .failed, now: 7)
        scheduler.finishPass(id: old, now: 7)
        XCTAssertTrue(scheduler.canRunSource(passID: current, grantID: "grant-a", now: 7))
        XCTAssertNil(scheduler.beginPass(now: 100, available: true))
    }

    func testSuccessCooldownRetainsAnInterveningChange() throws {
        var scheduler = requested()
        let first = try start(&scheduler, at: 2)
        scheduler.finishSource(passID: first, grantID: "grant-a", outcome: .success, now: 3)
        scheduler.finishPass(id: first, now: 3)
        scheduler.request(now: 4)
        let skipped = try start(&scheduler, at: 6)
        XCTAssertFalse(scheduler.canRunSource(passID: skipped, grantID: "grant-a", now: 6))
        scheduler.finishPass(id: skipped, now: 6)
        XCTAssertNil(scheduler.beginPass(now: 7.99, available: true))
        let retry = try start(&scheduler, at: 8)
        XCTAssertTrue(scheduler.canRunSource(passID: retry, grantID: "grant-a", now: 8))
    }

    func testBusySourceRetriesAfterFifteenSecondsWithoutAnotherEvent() throws {
        var scheduler = requested()
        let first = try start(&scheduler, at: 2)
        scheduler.finishSource(passID: first, grantID: "grant-a", outcome: .deferred, now: 3)
        scheduler.finishPass(id: first, now: 3)
        XCTAssertNil(scheduler.beginPass(now: 17.99, available: true))
        let retry = try start(&scheduler, at: 18)
        XCTAssertTrue(scheduler.canRunSource(passID: retry, grantID: "grant-a", now: 18))
    }

    func testFailureBackoffDoublesAndStopsAtFiveMinutes() throws {
        var scheduler = requested()
        var now: TimeInterval = 2
        for delay in [30, 60, 120, 240, 300, 300, 300] as [TimeInterval] {
            let pass = try start(&scheduler, at: now)
            XCTAssertTrue(scheduler.canRunSource(passID: pass, grantID: "grant-a", now: now))
            scheduler.finishSource(passID: pass, grantID: "grant-a", outcome: .failed, now: now)
            scheduler.finishPass(id: pass, now: now)
            let beforeDeadline = now + delay - 0.01
            if let periodic = scheduler.beginPass(now: beforeDeadline, available: true) {
                XCTAssertFalse(scheduler.canRunSource(passID: periodic, grantID: "grant-a", now: beforeDeadline))
                scheduler.finishPass(id: periodic, now: beforeDeadline)
            }
            now += delay
        }
    }

    func testNotificationsDoNotBypassSourceBackoff() throws {
        var scheduler = requested()
        let failed = try start(&scheduler, at: 2)
        scheduler.finishSource(passID: failed, grantID: "grant-a", outcome: .failed, now: 3)
        scheduler.finishPass(id: failed, now: 3)
        for now in [6, 12, 20] as [TimeInterval] {
            scheduler.request(now: now - 2)
            let pass = try start(&scheduler, at: now)
            XCTAssertFalse(scheduler.canRunSource(passID: pass, grantID: "grant-a", now: now))
            scheduler.finishPass(id: pass, now: now)
        }
        XCTAssertNil(scheduler.beginPass(now: 32.99, available: true))
        let retry = try start(&scheduler, at: 33)
        XCTAssertTrue(scheduler.canRunSource(passID: retry, grantID: "grant-a", now: 33))
    }

    func testRetryPassDoesNotRereadHealthySources() throws {
        var scheduler = requested(["healthy", "unavailable"])
        let first = try start(&scheduler, at: 2)
        scheduler.finishSource(passID: first, grantID: "healthy", outcome: .success, now: 3)
        scheduler.finishSource(passID: first, grantID: "unavailable", outcome: .failed, now: 3)
        scheduler.finishPass(id: first, now: 3)
        let retry = try start(&scheduler, at: 33)
        XCTAssertFalse(scheduler.canRunSource(passID: retry, grantID: "healthy", now: 33))
        XCTAssertTrue(scheduler.canRunSource(passID: retry, grantID: "unavailable", now: 33))
        scheduler.finishSource(passID: retry, grantID: "unavailable", outcome: .failed, now: 33)
        scheduler.finishPass(id: retry, now: 33)
        scheduler.request(now: 34)
        let changed = try start(&scheduler, at: 36)
        XCTAssertTrue(scheduler.canRunSource(passID: changed, grantID: "healthy", now: 36))
        XCTAssertFalse(scheduler.canRunSource(passID: changed, grantID: "unavailable", now: 36))
    }

    func testEarlierRetryDoesNotConsumeAnEventWhoseDebounceIsPending() throws {
        var scheduler = requested(["healthy", "unavailable"])
        let first = try start(&scheduler, at: 2)
        scheduler.finishSource(passID: first, grantID: "healthy", outcome: .success, now: 3)
        scheduler.finishSource(passID: first, grantID: "unavailable", outcome: .failed, now: 3)
        scheduler.finishPass(id: first, now: 3)
        scheduler.request(now: 32)
        let retry = try start(&scheduler, at: 33)
        scheduler.finishSource(passID: retry, grantID: "unavailable", outcome: .failed, now: 33)
        scheduler.finishPass(id: retry, now: 33)
        XCTAssertNil(scheduler.beginPass(now: 33.99, available: true))
        let event = try start(&scheduler, at: 34)
        XCTAssertTrue(scheduler.canRunSource(passID: event, grantID: "healthy", now: 34))
    }

    func testStaggeredRetryCompletionsCannotStarveAPendingAllSourceEvent() throws {
        var scheduler = requested(["healthy", "unavailable-a", "unavailable-b"])
        let first = try start(&scheduler, at: 2)
        scheduler.finishSource(passID: first, grantID: "healthy", outcome: .success, now: 3)
        scheduler.finishSource(passID: first, grantID: "unavailable-a", outcome: .failed, now: 3)
        scheduler.finishSource(passID: first, grantID: "unavailable-b", outcome: .failed, now: 4)
        scheduler.finishPass(id: first, now: 4)
        scheduler.request(now: 32)
        let retry = try start(&scheduler, at: 33)
        scheduler.finishSource(passID: retry, grantID: "unavailable-a", outcome: .failed, now: 33.8)
        scheduler.finishPass(id: retry, now: 33.8)
        let event = try start(&scheduler, at: 34)
        XCTAssertTrue(scheduler.canRunSource(passID: event, grantID: "healthy", now: 34))
        XCTAssertTrue(scheduler.canRunSource(passID: event, grantID: "unavailable-b", now: 34))
        XCTAssertFalse(scheduler.canRunSource(passID: event, grantID: "unavailable-a", now: 34))
    }

    func testRetryTrafficDoesNotPostponePeriodicScanOfHealthySources() throws {
        var scheduler = requested(["healthy", "busy"])
        let first = try start(&scheduler, at: 2)
        scheduler.finishSource(passID: first, grantID: "healthy", outcome: .success, now: 3)
        scheduler.finishSource(passID: first, grantID: "busy", outcome: .deferred, now: 3)
        scheduler.finishPass(id: first, now: 3)
        for now in stride(from: TimeInterval(18), through: 288, by: 15) {
            let retry = try start(&scheduler, at: now)
            XCTAssertFalse(scheduler.canRunSource(passID: retry, grantID: "healthy", now: now))
            scheduler.finishSource(passID: retry, grantID: "busy", outcome: .deferred, now: now)
            scheduler.finishPass(id: retry, now: now)
        }
        let periodic = try start(&scheduler, at: 303)
        XCTAssertTrue(scheduler.canRunSource(passID: periodic, grantID: "healthy", now: 303))
        XCTAssertTrue(scheduler.canRunSource(passID: periodic, grantID: "busy", now: 303))
    }

    func testSuccessResetsFailureBackoff() throws {
        var scheduler = requested()
        let first = try start(&scheduler, at: 2)
        scheduler.finishSource(passID: first, grantID: "grant-a", outcome: .failed, now: 3)
        scheduler.finishPass(id: first, now: 3)
        let second = try start(&scheduler, at: 33)
        scheduler.finishSource(passID: second, grantID: "grant-a", outcome: .success, now: 34)
        scheduler.finishPass(id: second, now: 34)
        scheduler.request(now: 40)
        let third = try start(&scheduler, at: 42)
        scheduler.finishSource(passID: third, grantID: "grant-a", outcome: .failed, now: 43)
        scheduler.finishPass(id: third, now: 43)
        XCTAssertNil(scheduler.beginPass(now: 72.99, available: true))
        XCTAssertNotNil(scheduler.beginPass(now: 73, available: true))
    }

    func testRemovedGrantsLoseRetryStateAndLateResultsAreIgnored() throws {
        var scheduler = requested()
        let first = try start(&scheduler, at: 2)
        scheduler.retainGrants([])
        scheduler.finishSource(passID: first, grantID: "grant-a", outcome: .failed, now: 3)
        scheduler.finishPass(id: first, now: 3)
        XCTAssertNil(scheduler.beginPass(now: 33, available: true))
        scheduler.retainGrants(["grant-a"])
        scheduler.request(now: 40)
        let next = try start(&scheduler, at: 42)
        XCTAssertTrue(scheduler.canRunSource(passID: next, grantID: "grant-a", now: 42))
    }

    func testPruningAnExistingRetryDoesNotLeavePhantomWork() throws {
        var scheduler = requested()
        let first = try start(&scheduler, at: 2)
        scheduler.finishSource(passID: first, grantID: "grant-a", outcome: .failed, now: 3)
        scheduler.finishPass(id: first, now: 3)
        scheduler.retainGrants(["grant-b"])
        XCTAssertNil(scheduler.beginPass(now: 33, available: true))
        scheduler.request(now: 34)
        let next = try start(&scheduler, at: 36)
        XCTAssertFalse(scheduler.canRunSource(passID: next, grantID: "grant-a", now: 36))
        XCTAssertTrue(scheduler.canRunSource(passID: next, grantID: "grant-b", now: 36))
    }

    func testUnattemptedWorkDoesNotSpinOrDisappear() throws {
        var scheduler = requested()
        let first = try start(&scheduler, at: 2)
        scheduler.finishPass(id: first, now: 3)
        XCTAssertNil(scheduler.beginPass(now: 3, available: true))
        XCTAssertNil(scheduler.beginPass(now: 17.99, available: true))
        let retry = try start(&scheduler, at: 18)
        XCTAssertTrue(scheduler.canRunSource(passID: retry, grantID: "grant-a", now: 18))
    }

    func testDuplicateSourceResultDoesNotScheduleAnotherRetry() throws {
        var scheduler = requested()
        let first = try start(&scheduler, at: 2)
        scheduler.finishSource(passID: first, grantID: "grant-a", outcome: .success, now: 3)
        scheduler.finishSource(passID: first, grantID: "grant-a", outcome: .failed, now: 20)
        scheduler.finishPass(id: first, now: 20)
        XCTAssertNil(scheduler.beginPass(now: 50, available: true))
    }

    func testUnknownGrantCannotAcquireSchedulingEligibility() throws {
        var scheduler = requested()
        let pass = try start(&scheduler, at: 2)
        XCTAssertFalse(scheduler.canRunSource(passID: pass, grantID: "imported-auto-flag", now: 2))
        scheduler.finishSource(passID: pass, grantID: "imported-auto-flag", outcome: .failed, now: 2)
        scheduler.finishSource(passID: pass, grantID: "grant-a", outcome: .success, now: 3)
        scheduler.finishPass(id: pass, now: 3)
        XCTAssertNil(scheduler.beginPass(now: 32, available: true))
    }

    func testInvalidClockSamplesCannotStartOrRescheduleWork() throws {
        var scheduler = requested()
        for invalid in [TimeInterval.nan, .infinity, -.infinity, -1] {
            scheduler.request(now: invalid)
            XCTAssertNil(scheduler.beginPass(now: invalid, available: true))
        }
        let pass = try start(&scheduler, at: 2)
        scheduler.finishSource(passID: pass, grantID: "grant-a", outcome: .failed, now: .nan)
        scheduler.finishPass(id: pass, now: .infinity)
        XCTAssertTrue(scheduler.canRunSource(passID: pass, grantID: "grant-a", now: 3))
        scheduler.finishSource(passID: pass, grantID: "grant-a", outcome: .success, now: 3)
        scheduler.finishPass(id: pass, now: 3)
        XCTAssertNil(scheduler.beginPass(now: 33, available: true))
    }
}
