import Foundation
import XCTest
@testable import BetaCore

final class ContributorBrandingTests: XCTestCase {
    func testNativeDigestAndBridgeShape() throws {
        let hash = "BA7816BF8F01CFEA414140DE5DAE2223B00361A396177A9CB410FF61F20015AD"
        let branding = try XCTUnwrap(ContributorBranding(digest: hash))
        XCTAssertTrue(branding.verifies(key: "abc"))
        for invalid in ["", "abc ", "aBc", String(repeating: "a", count: 1025)] {
            XCTAssertFalse(branding.verifies(key: invalid))
        }
        XCTAssertNil(ContributorBranding(digest: ""))
        XCTAssertNil(ContributorBranding(digest: String(repeating: "G", count: 64)))
        XCTAssertEqual(try Request(#"{"cmd":"contributor_pruefen","key":"abc"}"#).command, .contributor_pruefen)
        XCTAssertThrowsError(try Request(#"{"cmd":"contributor_pruefen","key":true}"#))

        let folder = FileManager.default.temporaryDirectory.appendingPathComponent(UUID().uuidString)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: folder) }
        let file = folder.appendingPathComponent("build-config.json")
        XCTAssertNil(ContributorBranding.load(from: folder))
        let config = try JSONSerialization.data(withJSONObject: ["contributorHash": hash])
        try config.write(to: file)
        XCTAssertTrue(try XCTUnwrap(ContributorBranding.load(from: folder)).verifies(key: "abc"))
        try (config + Data(repeating: 32, count: 4096)).write(to: file)
        XCTAssertNil(ContributorBranding.load(from: folder))
    }
}
