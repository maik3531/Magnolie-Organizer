import Foundation
import XCTest
@testable import BetaCore

final class SystemAccountSyncAutomaticRequestTests: XCTestCase {
    private let epoch = UUID()
    private let zone = "Europe/Berlin"
    private func binding(kind: SystemSourcePolicy.Kind = .events, scope: [String: Any]? = nil,
                         zone: String = "Europe/Berlin", contract: String = "system-account-fields-v1") throws -> SystemAccountSyncLedger.Binding {
        let scope = scope ?? (kind == .events ? ["start": 1_767_225_600, "end": 1_798_761_600] : ["kind": "full-source"])
        return try .init(epoch: epoch, sourceUID: SystemSourcePolicy.uid(kind, "synthetic-native-source"),
            sourceFingerprint: String(repeating: "a", count: 64), scope: Document.encode([
                "scope": scope, "displayTimeZone": zone, "contract": contract]))
    }

    func testCalendarUsesExactAuthorizedUTCWindowNotCurrentDateOrLocalMidnight() throws {
        let approved = try binding()
        let automatic = try SystemAccountSyncAutomaticRequest(binding: approved, epoch: epoch, displayTimeZone: zone)
        let request = try automatic.request(id: "synthetic-automatic-request")
        XCTAssertEqual(automatic.binding, approved)
        XCTAssertEqual(request.command, .macos_system_sync)
        XCTAssertEqual(request.text("start"), "2026-01-01")
        XCTAssertEqual(request.text("end"), "2027-01-01")
        XCTAssertEqual(request.text("timeZone"), zone)
        XCTAssertEqual(request.text("action"), "run")
        XCTAssertEqual(request.text("sourceUID"), approved.sourceUID)
        XCTAssertNil(request.fields["automatic"])
    }

    func testContactsAndRemindersKeepFullSourceScopeAndKind() throws {
        for kind in [SystemSourcePolicy.Kind.contacts, .reminders] {
            let approved = try binding(kind: kind)
            let request = try SystemAccountSyncAutomaticRequest(binding: approved, epoch: epoch, displayTimeZone: zone)
                .request(id: "synthetic-" + kind.rawValue)
            XCTAssertEqual(request.text("kind"), kind.rawValue)
            XCTAssertEqual(request.text("sourceUID"), approved.sourceUID)
            XCTAssertEqual(request.text("start"), ""); XCTAssertEqual(request.text("end"), "")
        }
    }

    func testDifferentBookOrTimezoneNeverReinterpretsPermission() throws {
        let approved = try binding()
        XCTAssertThrowsError(try SystemAccountSyncAutomaticRequest(binding: approved, epoch: UUID(), displayTimeZone: zone))
        XCTAssertThrowsError(try SystemAccountSyncAutomaticRequest(binding: approved, epoch: epoch, displayTimeZone: "UTC"))
        XCTAssertThrowsError(try SystemAccountSyncAutomaticRequest(binding: binding(zone: "system"), epoch: epoch, displayTimeZone: "system"))
    }

    func testUnknownContractAndUnexpectedScopeFieldsAreRejected() throws {
        let invalid = [try binding(contract: "future-contract"),
                       try binding(scope: ["start": 1_767_225_600, "end": 1_798_761_600, "rolling": true]),
                       try binding(kind: .contacts, scope: ["kind": "full-source", "writeAll": true]),
                       try binding(kind: .reminders, scope: ["kind": "selected-items"])]
        for approved in invalid {
            XCTAssertThrowsError(try SystemAccountSyncAutomaticRequest(binding: approved, epoch: epoch, displayTimeZone: zone))
        }
    }

    func testBooleanFractionalAndNonMidnightDatesCannotBeRoundedIntoPermission() throws {
        let starts: [Any] = [true, "1767225600", 1_767_225_600.5, 1_767_229_200]
        for start in starts {
            let approved = try binding(scope: ["start": start, "end": 1_798_761_600])
            XCTAssertThrowsError(try SystemAccountSyncAutomaticRequest(binding: approved, epoch: epoch, displayTimeZone: zone))
        }
    }

    func testEmptyReversedAndTooWideWindowsStayRejected() throws {
        for end in [1_767_225_600, 1_767_139_200, 1_940_025_600] {
            let approved = try binding(scope: ["start": 1_767_225_600, "end": end])
            XCTAssertThrowsError(try SystemAccountSyncAutomaticRequest(binding: approved, epoch: epoch, displayTimeZone: zone))
        }
    }
}
