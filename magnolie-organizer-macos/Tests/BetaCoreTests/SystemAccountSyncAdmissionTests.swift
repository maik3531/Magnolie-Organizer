import Foundation
import XCTest
@testable import BetaCore

final class SystemAccountSyncAdmissionTests: XCTestCase {
    func testQueuedAutomaticSaveCannotCrossSessionChangeWhileCommitAwaitsWebKit() throws {
        var admission = SystemAccountSyncAdmission()
        XCTAssertTrue(admission.offer(requestID: "auto"))
        XCTAssertTrue(admission.promote(requestID: "auto"))
        var lifecycle = UUID()
        let original = lifecycle
        let candidate = SystemAccountSyncAdmission.Candidate(text: "{}") {
            admission.owns(requestID: "auto") && lifecycle == original
        }
        XCTAssertTrue(try candidate.accepts("{}"))
        lifecycle = UUID() // session resigned and resumed before save delivery
        XCTAssertFalse(try candidate.accepts("{}"))
        XCTAssertEqual(admission.activeRequestID, "auto")
        XCTAssertFalse(admission.beginManual(requestID: "other"))
    }

    func testQueuedSaveRequiresMatchingTextAndActiveOwner() throws {
        var admission = SystemAccountSyncAdmission()
        XCTAssertTrue(admission.beginManual(requestID: "one"))
        let candidate = SystemAccountSyncAdmission.Candidate(text: #"{"value":1}"#) {
            admission.activeRequestID == "one"
        }
        XCTAssertFalse(try candidate.accepts(#"{"value":2}"#))
        XCTAssertTrue(try candidate.accepts(#"{ "value": 1 }"#))
        admission.finish(requestID: "one")
        XCTAssertTrue(admission.beginManual(requestID: "two"))
        XCTAssertFalse(try candidate.accepts(#"{"value":1}"#))
    }

    func testOfferReservesSchedulingWithoutBlockingOrdinarySaves() {
        var admission = SystemAccountSyncAdmission()
        XCTAssertTrue(admission.offer(requestID: "automatic"))
        XCTAssertEqual(admission.offeredRequestID, "automatic")
        XCTAssertNil(admission.activeRequestID, "Native dispatch must still allow ordinary saves before promotion")
        XCTAssertFalse(admission.offer(requestID: "second-offer"))
        XCTAssertEqual(admission.offeredRequestID, "automatic")
    }

    func testPromotionStartsOnlyTheAdmittedOffer() {
        var admission = SystemAccountSyncAdmission()
        XCTAssertTrue(admission.offer(requestID: "automatic"))
        XCTAssertFalse(admission.promote(requestID: "unrelated"))
        XCTAssertNil(admission.activeRequestID)
        XCTAssertTrue(admission.promote(requestID: "automatic"))
        XCTAssertNil(admission.offeredRequestID)
        XCTAssertEqual(admission.activeRequestID, "automatic")
        XCTAssertTrue(admission.owns(requestID: "automatic"))
        XCTAssertFalse(admission.offer(requestID: "second-offer"))
    }

    func testManualActionPreemptsOfferAndLatePromotionCannotTakeOver() {
        var admission = SystemAccountSyncAdmission()
        XCTAssertTrue(admission.offer(requestID: "automatic"))
        XCTAssertTrue(admission.beginManual(requestID: "manual"))
        XCTAssertNil(admission.offeredRequestID)
        XCTAssertEqual(admission.activeRequestID, "manual")
        XCTAssertFalse(admission.owns(requestID: "automatic"))
        XCTAssertFalse(admission.promote(requestID: "automatic"))
        admission.finish(requestID: "automatic")
        XCTAssertEqual(admission.activeRequestID, "manual")
        XCTAssertTrue(admission.owns(requestID: "manual"))
    }

    func testManualActionStartsWithoutAnOfferButCannotOverlapActiveWork() {
        var admission = SystemAccountSyncAdmission()
        XCTAssertTrue(admission.beginManual(requestID: "manual"))
        XCTAssertFalse(admission.beginManual(requestID: "another-manual"))
        XCTAssertFalse(admission.beginManual(requestID: "manual"))
        XCTAssertFalse(admission.offer(requestID: "automatic"))
        XCTAssertEqual(admission.activeRequestID, "manual")
    }

    func testPromotedAutomaticTransactionCannotBePreempted() {
        var admission = SystemAccountSyncAdmission()
        XCTAssertTrue(admission.offer(requestID: "automatic"))
        XCTAssertTrue(admission.promote(requestID: "automatic"))
        XCTAssertFalse(admission.beginManual(requestID: "manual"))
        XCTAssertEqual(admission.activeRequestID, "automatic")
        admission.finish(requestID: "manual")
        XCTAssertEqual(admission.activeRequestID, "automatic")
    }

    func testLateFinishDoesNotRemoveANewerOffer() {
        var admission = SystemAccountSyncAdmission()
        XCTAssertTrue(admission.offer(requestID: "old"))
        admission.finish(requestID: "old")
        XCTAssertTrue(admission.offer(requestID: "new"))
        admission.finish(requestID: "old")
        XCTAssertEqual(admission.offeredRequestID, "new")
        XCTAssertNil(admission.activeRequestID)
        XCTAssertTrue(admission.promote(requestID: "new"))
    }

    func testLateFinishDoesNotReleaseANewerActiveTransaction() {
        var admission = SystemAccountSyncAdmission()
        XCTAssertTrue(admission.beginManual(requestID: "old"))
        admission.finish(requestID: "old")
        XCTAssertTrue(admission.beginManual(requestID: "new"))
        admission.finish(requestID: "old")
        XCTAssertEqual(admission.activeRequestID, "new")
    }

    func testEmptyIdentifiersCannotAcquireOrReleaseAnything() {
        var admission = SystemAccountSyncAdmission()
        XCTAssertFalse(admission.offer(requestID: ""))
        XCTAssertFalse(admission.beginManual(requestID: ""))
        XCTAssertFalse(admission.promote(requestID: ""))
        XCTAssertFalse(admission.owns(requestID: ""))
        XCTAssertTrue(admission.offer(requestID: "automatic"))
        admission.finish(requestID: "")
        XCTAssertEqual(admission.offeredRequestID, "automatic")
        XCTAssertFalse(admission.beginManual(requestID: ""))
        XCTAssertTrue(admission.promote(requestID: "automatic"))
        admission.finish(requestID: "")
        XCTAssertEqual(admission.activeRequestID, "automatic")
    }

    func testRepeatedPromotionDoesNotChangeTheActiveOwner() {
        var admission = SystemAccountSyncAdmission()
        XCTAssertTrue(admission.offer(requestID: "automatic"))
        XCTAssertTrue(admission.promote(requestID: "automatic"))
        XCTAssertFalse(admission.promote(requestID: "automatic"))
        XCTAssertEqual(admission.activeRequestID, "automatic")
    }

    func testManualIdentifierCollisionCannotReuseAnOutstandingOffer() {
        var admission = SystemAccountSyncAdmission()
        XCTAssertTrue(admission.offer(requestID: "same-id"))
        XCTAssertFalse(admission.beginManual(requestID: "same-id"))
        XCTAssertNil(admission.activeRequestID)
        XCTAssertEqual(admission.offeredRequestID, "same-id")
        XCTAssertTrue(admission.beginManual(requestID: "different-manual-id"))
        admission.finish(requestID: "same-id")
        XCTAssertEqual(admission.activeRequestID, "different-manual-id")
    }

    func testIdentifiersAreComparedByTheirExactUTF8Bytes() {
        let composed = "caf\u{e9}", decomposed = "cafe\u{301}"
        var admission = SystemAccountSyncAdmission()
        XCTAssertTrue(admission.offer(requestID: composed))
        XCTAssertFalse(admission.owns(requestID: decomposed))
        XCTAssertFalse(admission.promote(requestID: decomposed))
        admission.finish(requestID: decomposed)
        XCTAssertEqual(admission.offeredRequestID?.utf8.map { $0 }, composed.utf8.map { $0 })
        XCTAssertTrue(admission.promote(requestID: composed))
        XCTAssertFalse(admission.owns(requestID: decomposed))
        admission.finish(requestID: decomposed)
        XCTAssertEqual(admission.activeRequestID?.utf8.map { $0 }, composed.utf8.map { $0 })
    }

    func testCorrelatedFinishReleasesTheTransactionForTheNextSource() {
        var admission = SystemAccountSyncAdmission()
        XCTAssertTrue(admission.offer(requestID: "first-source"))
        XCTAssertTrue(admission.promote(requestID: "first-source"))
        admission.finish(requestID: "first-source")
        XCTAssertNil(admission.activeRequestID)
        XCTAssertNil(admission.offeredRequestID)
        XCTAssertFalse(admission.owns(requestID: "first-source"))
        XCTAssertTrue(admission.offer(requestID: "second-source"))
        XCTAssertTrue(admission.promote(requestID: "second-source"))
    }
}
