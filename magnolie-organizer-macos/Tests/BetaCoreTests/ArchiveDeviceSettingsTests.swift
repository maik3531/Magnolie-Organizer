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
        XCTAssertNil(general(result)?["tray"])
        XCTAssertNil(general(result)?["sicherungsordner"])
        XCTAssertEqual((settings(result)?["sync"] as? [String: Any])?.count, 0)
        XCTAssertTrue(try ArchiveDeviceSettings.preserve(incoming: [:], live: [:]).isEmpty)
    }

    func testCrossPlatformMissingNullAndLocalValueMatrix() throws {
        let foreign: [String: Any] = [
            "einstellungen": ["allgemein": ["tray": ["autostart": true], "sicherungsordner": "C:/foreign",
                                             "theme": "dark"], "sync": ["kalenderUids": ["foreign"]],
                             "future": ["keep": 42]],
            "future": [1, NSNull(), false] as [Any]]
        let states: [[Any?]] = [[nil, NSNull(), false], [nil, NSNull(), ""], [nil, NSNull(), [String: Any]()]]
        let before = try json(foreign)
        for tray in states[0] {
            for folder in states[1] {
                for sync in states[2] {
                    var localGeneral: [String: Any] = [:]
                    localGeneral["tray"] = tray; localGeneral["sicherungsordner"] = folder
                    var localSettings: [String: Any] = ["allgemein": localGeneral]
                    localSettings["sync"] = sync
                    let live: [String: Any] = ["einstellungen": localSettings]
                    let liveBefore = try json(live)
                    let result = try ArchiveDeviceSettings.preserve(incoming: foreign, live: live)
                    let expectedTray = tray is NSNull ? nil : tray
                    let expectedFolder = folder is NSNull ? nil : folder
                    let expectedSync = sync is NSNull ? nil : sync
                    for (actual, expected) in [(general(result)?["tray"], expectedTray),
                                               (general(result)?["sicherungsordner"], expectedFolder),
                                               (settings(result)?["sync"], expectedSync)] {
                        if let expected {
                            XCTAssertEqual(try json(XCTUnwrap(actual)), try json(expected))
                        } else { XCTAssertNil(actual) }
                    }
                    XCTAssertEqual(general(result)?["theme"] as? String, "dark")
                    XCTAssertEqual(try json(XCTUnwrap(settings(result)?["future"])), try json(["keep": 42]))
                    XCTAssertEqual(try json(XCTUnwrap(result["future"])), try json(XCTUnwrap(foreign["future"])))
                    let epoch = UUID()
                    let restored = try DAVBookRestore.transform(incoming: result,
                        live: ArchiveDeviceSettings.localForRestore(live), newEpoch: epoch, restoredAt: Date(timeIntervalSince1970: 1))
                    let restoredSync = try XCTUnwrap(settings(restored)?["sync"] as? [String: Any])
                    XCTAssertEqual(Set(restoredSync.keys), Set(["syncEpoch", "ersteSyncLoeschungsfrei"]))
                    XCTAssertEqual(try DAVBookRestore.persistedEpoch(restored), epoch)
                    XCTAssertEqual(restoredSync["ersteSyncLoeschungsfrei"] as? Bool, true)
                    let guardState = try XCTUnwrap(restored["syncNachRestore"] as? [String: Any])
                    XCTAssertEqual(guardState["loeschungsfrei"] as? Bool, true)
                    XCTAssertEqual(guardState["additiv"] as? Bool, true)
                    XCTAssertEqual(try json(live), liveBefore)
                    XCTAssertEqual(try json(foreign), before)
                }
            }
        }
        let missingContainers: [[String: Any]] = [
            [:], ["einstellungen": [String: Any]()],
            ["einstellungen": ["allgemein": NSNull()]]]
        for live in missingContainers {
            let result = try ArchiveDeviceSettings.preserve(incoming: foreign, live: live)
            XCTAssertEqual(try json(XCTUnwrap(general(result))), try json(["theme": "dark"]))
            XCTAssertNil(settings(result)?["sync"])
        }
        let live: [String: Any] = ["einstellungen": ["allgemein": ["tray": ["autostart": false],
                                                                   "sicherungsordner": "/local"],
                                                         "sync": ["kalenderUids": ["local"], "unknown": [1, 2]]]]
        let result = try ArchiveDeviceSettings.preserve(incoming: foreign, live: live)
        let restored = try DAVBookRestore.transform(incoming: result, live: live,
            newEpoch: UUID(), restoredAt: Date(timeIntervalSince1970: 1))
        let restoredSync = try XCTUnwrap(settings(restored)?["sync"] as? [String: Any])
        XCTAssertEqual(restoredSync["kalenderUids"] as? [String], ["local"])
        XCTAssertEqual(restoredSync["unknown"] as? [Int], [1, 2])
        XCTAssertEqual((general(restored)?["tray"] as? [String: Any])?["autostart"] as? Bool, false)
        XCTAssertEqual(general(restored)?["sicherungsordner"] as? String, "/local")
        let emptyIncoming = try ArchiveDeviceSettings.preserve(incoming: [:], live: live)
        XCTAssertEqual(try json(XCTUnwrap(settings(emptyIncoming))), try json(XCTUnwrap(settings(live))))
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
