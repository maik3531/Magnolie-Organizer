import XCTest
@testable import BetaCore

/// Refs #682. Pure URL preparation only; never launches an external handler.
final class CalendarAttachmentURLBoundsTests: XCTestCase {
    private func fields(_ value: String, _ extra: [String: Any] = [:]) -> [String: Any] {
        ["cmd": "sozial", "dienst": "custom", "wert": value, "aktionArt": "url",
         "aktionZiel": value, "land": "Deutschland"].merging(extra) { _, new in new }
    }

    private func prepare(_ fields: [String: Any]) throws -> CommunicationLaunchPolicy.Target {
        try CommunicationLaunchPolicy.target(command: "sozial", fields: fields)
    }

    func testCalendarURIBoundsPreserveEscapesQueryAndFragment() throws {
        let prefix = "https://example.test/document%20name?token="
        let suffix = "&part=a%2Fb#page=2"
        for size in [499, 500, 501, 1000, 2048] {
            let url = prefix + String(repeating: "a", count: size - prefix.utf8.count - suffix.utf8.count) + suffix
            XCTAssertEqual(try prepare(fields(url)).url.absoluteString, url)
        }
        let url = "https://example.test/" + String(repeating: "%C3%A9", count: 100)
        XCTAssertEqual(try prepare(fields(url)).url.absoluteString, url)
    }

    func testUTF16BoundaryAndByteIdentity() throws {
        let prefix = "https://example.test/"
        let path = prefix + String(repeating: "a", count: 2048 - prefix.utf16.count - 2)
        let url = path + "\u{1F4CE}"
        XCTAssertEqual(url.utf16.count, 2048)
        // Foundation versions differ in whether they accept unescaped Unicode.
        if let expected = URL(string: url) {
            XCTAssertEqual(try prepare(fields(url)).url.absoluteString, expected.absoluteString)
        }
        XCTAssertThrowsError(try prepare(fields(url + "a")))
        XCTAssertThrowsError(try prepare(fields(path + "aaa")))
        let composed = path + "\u{E9}"
        let decomposed = path + "e\u{301}"
        XCTAssertEqual(composed, decomposed)
        XCTAssertThrowsError(try prepare(fields(composed, ["aktionZiel": decomposed])))
        XCTAssertThrowsError(try prepare(fields(path, ["aktionZiel": path + " "])))
    }

    func testOtherFieldBudgetsRemainAt500Bytes() throws {
        let prefix = "https://example.test/"
        let url = prefix + String(repeating: "a", count: 500 - prefix.utf8.count)
        XCTAssertEqual(try prepare(fields(url, ["aktionArt": "website"])).url.absoluteString, url)
        XCTAssertThrowsError(try prepare(fields(url + "a", ["aktionZiel": url])))
        XCTAssertThrowsError(try prepare(fields(url, ["aktionZiel": url + "a"])))
        XCTAssertThrowsError(try prepare(fields(url + "a", ["aktionArt": "webseite"])))
        XCTAssertThrowsError(try prepare(fields(url + "a", ["aktionArt": ""])))
        XCTAssertThrowsError(try prepare(fields(url + "a", ["dienst": "telegram"])))
    }

    func testLongDirectURLDoesNotRelaxOtherFieldsOrSchemeChecks() {
        let path = String(repeating: "a", count: 600)
        let valid = "https://example.test/" + path
        let bad = [fields("https://example.test/" + String(repeating: "a", count: 2100)),
                   fields(valid, ["aktionZiel": "https://other.test/"]), fields(valid, ["dienst": "telegram"]),
                   fields(valid, ["aktionArt": "website"]), fields(valid, ["aktionArt": "program"]),
                   fields(valid, ["process": "/bin/sh"]), fields(valid, ["nummer": "123"]),
                   fields("http://example.test/" + path), fields("https://user:pw@example.test/" + path),
                   fields(valid + "%0A"), fields(valid + "%GG"), fields(valid + "\\x")]
        for (index, request) in bad.enumerated() {
            XCTAssertThrowsError(try prepare(request), "Invalid request \(index)")
        }
    }

    func testExistingWebsiteTemplateAndSocialIdentityStillWork() throws {
        XCTAssertEqual(try prepare(fields("Ada & Bob", ["aktionArt": "website",
            "aktionZiel": "https://example.test/?q={wert}"])).url.absoluteString, "https://example.test/?q=Ada%20%26%20Bob")
        XCTAssertEqual(try prepare(fields("@example", ["dienst": "telegram", "aktionArt": "", "aktionZiel": ""])).url.absoluteString,
                       "https://t.me/example")
    }
}
