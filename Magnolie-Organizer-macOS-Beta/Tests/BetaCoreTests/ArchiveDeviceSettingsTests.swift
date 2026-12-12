import Foundation
import XCTest
@testable import BetaCore

final class ArchiveDeviceSettingsTests: XCTestCase {
    private func json(_ value: Any) throws -> Data {
        try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys, .fragmentsAllowed])
    }
    private func settings(_ book: [String: Any]) -> [String: Any]? {
        book["einstellungen"] as? [String: Any]
    }
    private func general(_ book: [String: Any]) -> [String: Any]? {
        settings(book)?["allgemein"] as? [String: Any]
    }

    func testLocalValuesAndUnknownFields() throws {
        let incoming: [String: Any] = ["termine": [["id": "x", "farbe": "#112233", "wiederholung": ["art": "monthly", "extra": 9]]], "future": ["a", NSNull()], "einstellungen": ["allgemein": ["tray": ["autostart": true], "sicherungsordner": "/foreign", "theme": "dark"], "sync": ["enabled": true], "future": ["x": 7]]]
        let live: [String: Any] = ["einstellungen": ["allgemein": ["tray": ["autostart": false], "sicherungsordner": ""], "sync": ["enabled": false, "unknown": [1, 2]]]]
        let before = try json(incoming), localBefore = try json(live)
        let result = try ArchiveDeviceSettings.preserve(incoming: incoming, live: live)
        XCTAssertEqual(try json(general(result)?["tray"] as Any), try json(general(live)?["tray"] as Any))
        XCTAssertEqual(general(result)?["sicherungsordner"] as? String, "")
        XCTAssertEqual(general(result)?["theme"] as? String, "dark")
        XCTAssertEqual(try json(settings(result)?["sync"] as Any), try json(settings(live)?["sync"] as Any))
        XCTAssertEqual(try json(settings(result)?["future"] as Any), try json(settings(incoming)?["future"] as Any))
        XCTAssertEqual(try json(result["termine"] as Any), try json(incoming["termine"] as Any))
        XCTAssertEqual(try json(result["future"] as Any), try json(incoming["future"] as Any))
        XCTAssertEqual(try json(incoming), before)
        XCTAssertEqual(try json(live), localBefore)
    }

    func testAbsentLocalValuesRemoveOnlyForeignPaths() throws {
        let incoming: [String: Any] = ["einstellungen": ["allgemein": ["tray": true, "sicherungsordner": "C:/foreign", "keep": 42], "sync": ["enabled": true], "keep": 3]]
        let result = try ArchiveDeviceSettings.preserve(incoming: incoming, live: [:])
        XCTAssertNil(general(result)?["tray"])
        XCTAssertNil(general(result)?["sicherungsordner"])
        XCTAssertNil(settings(result)?["sync"])
        XCTAssertEqual(general(result)?["keep"] as? Int, 42)
        XCTAssertEqual(settings(result)?["keep"] as? Int, 3)
    }

    func testAbsentIncomingContainersAndExplicitNull() throws {
        let live: [String: Any] = ["einstellungen": ["allgemein": ["tray": NSNull()], "sync": [String: Any]()]]
        let result = try ArchiveDeviceSettings.preserve(incoming: [:], live: live)
        XCTAssertTrue(general(result)?["tray"] is NSNull)
        XCTAssertNil(general(result)?["sicherungsordner"])
        XCTAssertEqual((settings(result)?["sync"] as? [String: Any])?.count, 0)
        XCTAssertTrue(try ArchiveDeviceSettings.preserve(incoming: [:], live: [:]).isEmpty)
    }

    func testMalformedContainersAreNotSilentlyOverwritten() throws {
        let malformed: [[String: Any]] = [["einstellungen": 7], ["einstellungen": ["allgemein": []]], ["einstellungen": NSNull()]]
        for bad in malformed {
            XCTAssertThrowsError(try ArchiveDeviceSettings.preserve(incoming: bad, live: [:]))
            XCTAssertThrowsError(try ArchiveDeviceSettings.preserve(incoming: [:], live: bad))
        }
        XCTAssertThrowsError(try ArchiveDeviceSettings.preserve(incoming: [:], live: ["einstellungen": ["sync": "invalid"]]))
    }
}
