import Foundation
import CryptoKit
import XCTest
@testable import BetaCore

final class ICalendarImportTests: XCTestCase {
    func testNativeImportCommandIsASelectedFileCapability() throws {
        XCTAssertNoThrow(try Request(#"{"cmd":"import","art":"ics"}"#))
        XCTAssertThrowsError(try Request(#"{"cmd":"import","art":"ics","pfad":"/unselected.ics"}"#))
        XCTAssertThrowsError(try Request(#"{"cmd":"import","art":"ics","daten":"arbitrary"}"#))
        XCTAssertThrowsError(try Request(#"{"cmd":"import","art":true}"#))
    }
    private func data(_ body: String) -> Data { Data(("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n" + body + "END:VCALENDAR\r\n").utf8) }
    private let event = "BEGIN:VEVENT\r\nUID:public\r\nDTSTART:20260328T100000Z\r\nDTEND:20260328T110000Z\r\nSUMMARY:Public item\r\nEND:VEVENT\r\n"
    func testMarkedAnniversaryDoesNotOverrideRecurrenceDates() throws {
        let context = try CalendarTestContext.make()
        for (fields, marked, expected) in [
            ("", false, false), ("", true, true),
            ("RRULE:FREQ=YEARLY\r\n", true, true),
            ("RDATE;VALUE=DATE:20270103\r\n", true, false),
            ("RRULE:FREQ=YEARLY\r\nRDATE;VALUE=DATE:20270103\r\n", true, false),
            ("EXDATE;VALUE=DATE:20271205\r\n", true, false),
            ("EXRULE:FREQ=YEARLY\r\n", true, false),
            ("RECURRENCE-ID;VALUE=DATE:20261205\r\n", true, false)
        ] {
            let body = "BEGIN:VEVENT\r\nUID:issue947\r\nDTSTART;VALUE=DATE:20261205\r\nSUMMARY:Fixture\r\nCATEGORIES:ANNIVERSARY\r\n" +
                (marked ? "X-MAGNOLIE-JAHRESTAG-TYP:birthday\r\n" : "") + fields + "END:VEVENT\r\n"
            let result = try ICalendarImport.decode(data(body), context: context, displayTimeZone: "UTC")
            XCTAssertEqual(result.anniversaries.count, expected ? 1 : 0, fields)
            XCTAssertEqual(result.appointments.count, expected ? 0 : 1, fields)
            if !expected {
                let raw = try XCTUnwrap(result.appointments.first?["icsRoundtrip"] as? [String])
                for line in fields.components(separatedBy: "\r\n") where line.hasPrefix("RDATE") || line.hasPrefix("EXDATE") || line.hasPrefix("EXRULE") || line.hasPrefix("RECURRENCE-ID") {
                    XCTAssertTrue(raw.contains(line), line)
                }
            }
        }
    }

    func testMarkedDetachedAnniversariesSurviveFileRoundtrips() throws {
        let fixture = URL(fileURLWithPath: #filePath)
            .deletingLastPathComponent().deletingLastPathComponent()
            .deletingLastPathComponent().deletingLastPathComponent()
            .appendingPathComponent("magnolie-organizer/pruefungen/fixtures/ics-anniversary-detached.ics")
        let source = try String(contentsOf: fixture, encoding: .utf8)
            .replacingOccurrences(of: "\r\n", with: "\n")
        let components = source.components(separatedBy: "BEGIN:VEVENT\n")
        XCTAssertEqual(components.count, 4, "Fixture must contain the master and both detached instances")
        let events = try components.dropFirst().map { part -> String in
            let ending = try XCTUnwrap(part.range(of: "END:VEVENT\n"))
            return "BEGIN:VEVENT\n" + String(part[..<ending.upperBound])
        }
        let directory = FileManager.default.temporaryDirectory.appendingPathComponent("issue947-" + UUID().uuidString)
        try FileManager.default.createDirectory(at: directory, withIntermediateDirectories: false)
        defer { try? FileManager.default.removeItem(at: directory) }
        let context = try CalendarTestContext.make()
        let wireUID = "issue947-anniversary-series@example.test"
        let expected = [
            "": (date: "2026-12-05", end: "20261206", role: "master"),
            "RECURRENCE-ID;VALUE=DATE:20271205": (date: "2027-12-07", end: "20271208", role: "moved"),
            "RECURRENCE-ID;VALUE=DATE:20281205": (date: "2028-12-05", end: "20281206", role: "cancelled")
        ]
        // A master without EXDATE must still remain an appointment when its
        // detached siblings appear before it in the file.
        for marker in ["X-MAGNOLIE-JAHRESTAG-TYP", "X-MAGNOLIE-TYP", "X-MAGNOLIE-TYPE-ID"] {
            for (order, orderedEvents) in [("master-first", events), ("exceptions-first", Array(events.reversed()))] {
                let input = (components[0] + orderedEvents.joined() + "END:VCALENDAR\n")
                    .replacingOccurrences(of: "X-MAGNOLIE-JAHRESTAG-TYP", with: marker)
                let sourceFile = directory.appendingPathComponent(marker + "-" + order + ".ics")
                try Data(input.utf8).write(to: sourceFile, options: [.atomic])
                var imported = try ICalendarImport.decode(Data(contentsOf: sourceFile), context: context, displayTimeZone: "UTC")
                var identities: [String: String] = [:]
                for pass in 0...2 {
                    let label = marker + "/" + order + "/pass-" + String(pass)
                    XCTAssertEqual(imported.appointments.count, 3, label)
                    XCTAssertTrue(imported.anniversaries.isEmpty, label + ": no detached anniversary may become an annual entry")
                    XCTAssertTrue(imported.tasks.isEmpty, label)
                    XCTAssertEqual(Set(imported.appointments.compactMap { $0["uid"] as? String }).count, 3, label)
                    var seen: Set<String> = []
                    for record in imported.appointments {
                        let raw = try XCTUnwrap(record["icsRoundtrip"] as? [String])
                        let recurrenceLines = raw.filter { $0.hasPrefix("RECURRENCE-ID;") }
                        XCTAssertLessThanOrEqual(recurrenceLines.count, 1, label)
                        let recurrence = recurrenceLines.first ?? ""
                        XCTAssertTrue(seen.insert(recurrence).inserted, label + ": duplicate component")
                        let item = try XCTUnwrap(expected[recurrence])
                        let uid = try XCTUnwrap(record["uid"] as? String)
                        if pass == 0 { identities[recurrence] = uid }
                        else { XCTAssertEqual(uid, identities[recurrence], label + ": stable detached identity") }
                        XCTAssertEqual(record["icsSerienUid"] as? String, wireUID, label)
                        XCTAssertEqual(record["icsKomplex"] as? Bool, true, label)
                        XCTAssertEqual(record["datum"] as? String, item.date, label)
                        XCTAssertEqual(record["zeit"] as? String, "", label)
                        XCTAssertEqual(record["endDatum"] as? String, "", label)
                        XCTAssertEqual(record["endZeit"] as? String, "", label)
                        XCTAssertTrue(raw.contains("DTSTART;VALUE=DATE:" + item.date.replacingOccurrences(of: "-", with: "")), label)
                        XCTAssertTrue(raw.contains("DTEND;VALUE=DATE:" + item.end), label)
                        XCTAssertTrue(raw.contains(marker + ":birthday"), label)
                        XCTAssertTrue(raw.contains("X-ISSUE947-OPAQUE;X-ROLE=" + item.role + ":preserve-" + item.role), label)
                        if recurrence.isEmpty {
                            XCTAssertEqual(uid, wireUID, label)
                            XCTAssertEqual(raw.filter { $0.hasPrefix("RRULE:") }, ["RRULE:FREQ=YEARLY"], label)
                            XCTAssertEqual(raw.filter { $0.hasPrefix("EXDATE;") }.sorted(), [
                                "EXDATE;VALUE=DATE:20271205", "EXDATE;VALUE=DATE:20281205"
                            ], label + ": exclude the original slots, not the moved date")
                        } else {
                            XCTAssertTrue(uid.hasPrefix(wireUID + "-magnolie-instanz-"), label)
                            XCTAssertFalse(raw.contains { $0.hasPrefix("RRULE:") }, label + ": detached instance must not acquire a recurrence rule")
                        }
                        XCTAssertEqual(raw.contains("STATUS:CANCELLED"), item.role == "cancelled", label)
                        if item.role == "moved" {
                            XCTAssertEqual(record["notiz"] as? String, "Ausnahme für Änne – synthetischer Test", label)
                            XCTAssertEqual(raw.filter { $0 == "BEGIN:VALARM" }.count, 1, label)
                            XCTAssertTrue(raw.contains("TRIGGER:-P1D"), label)
                            XCTAssertTrue(raw.contains("DESCRIPTION:Issue 947 moved reminder"), label)
                        }
                    }
                    XCTAssertEqual(seen, Set(expected.keys), label)
                    guard pass < 2 else { continue }
                    let output = try ICalendarExport.encode(imported.appointments, context: context, kind: .appointments, defaultTimeZone: "UTC")
                    let lines = output.components(separatedBy: "\r\n")
                    XCTAssertEqual(lines.filter { $0 == "BEGIN:VEVENT" }.count, 3, label)
                    XCTAssertEqual(lines.filter { $0 == "UID:" + wireUID }.count, 3, label)
                    XCTAssertEqual(lines.filter { $0.hasPrefix("RECURRENCE-ID;") }.count, 2, label)
                    XCTAssertEqual(lines.filter { $0 == "RRULE:FREQ=YEARLY" }.count, 1, label)
                    XCTAssertFalse(output.contains("-magnolie-instanz-"), label + ": local IDs must not replace the series wire UID")
                    let exportedFile = directory.appendingPathComponent(marker + "-" + order + "-export-" + String(pass) + ".ics")
                    try Data(output.utf8).write(to: exportedFile, options: [.atomic])
                    imported = try ICalendarImport.decode(Data(contentsOf: exportedFile), context: context, displayTimeZone: "UTC")
                }
            }
        }
    }

    func testCalendarColorPrefersStandardHeaderAndIgnoresAlarmColor() throws {
        let context = try CalendarTestContext.make()
        let alarm = "BEGIN:VALARM\r\nACTION:DISPLAY\r\nTRIGGER:-PT10M\r\nCOLOR:Coral\r\nEND:VALARM\r\n"
        let body = event.replacingOccurrences(of: "END:VEVENT", with: alarm + "END:VEVENT")
        let invalid = "COLOR;X-SOURCE=test:red\r\nX-APPLE-CALENDAR-COLOR:#12345680\r\n"
        let apple = "X-APPLE-CALENDAR-COLOR:#AB12CDFF"
        let standard = "color:DarkGrey"
        for (headers, expectedLine, expectedAccent) in [
            (invalid, "", ""),
            (invalid + apple + "\r\n", apple, "#ab12cd"),
            (apple + "\r\n" + standard + "\r\nCOLOR:red\r\n", standard, "#a9a9a9")
        ] {
            let decoded = try ICalendarImport.decode(data(headers + body), context: context, displayTimeZone: "UTC")
            let record = try XCTUnwrap(decoded.appointments.first)
            XCTAssertEqual(record["icsCalendarColor"] as? String, expectedLine)
            XCTAssertEqual(record["akzentFarbe"] as? String, expectedAccent)
            let encoded = try ICalendarExport.encode([record], context: context, kind: .appointments, defaultTimeZone: "UTC")
            XCTAssertTrue(encoded.contains(alarm))
        }
    }

    func testInvalidStoredHeaderCannotBecomeACalendarProperty() throws {
        let context = try CalendarTestContext.make()
        let decoded = try ICalendarImport.decode(data(event), context: context, displayTimeZone: "UTC")
        var record = try XCTUnwrap(decoded.appointments.first)
        record["akzentFarbe"] = "#112233"
        for invalid in ["COLOR:future-color", "COLOR;X-SOURCE=test:red", "X-APPLE-CALENDAR-COLOR:#12345600",
                        "COLOR:red\r\nX-UNRELATED:injected"] {
            record["icsCalendarColor"] = invalid
            let encoded = try ICalendarExport.encode([record], context: context, kind: .appointments, defaultTimeZone: "UTC")
            let imported = try ICalendarImport.decode(Data(encoded.utf8), context: context, displayTimeZone: "UTC")
            XCTAssertFalse(imported.calendarProperties.contains("X-UNRELATED:injected"))
            XCTAssertFalse(encoded.contains(invalid))
            XCTAssertEqual(imported.appointments.first?["icsCalendarColor"] as? String, "")
            XCTAssertEqual(imported.appointments.first?["akzentFarbe"] as? String, "#112233")
        }
    }

    func testLegacySourceColorSurvivesUntilExplicitlyCleared() throws {
        let context = try CalendarTestContext.make()
        let body = event.replacingOccurrences(of: "END:VEVENT", with: "COLOR:Coral\r\nEND:VEVENT")
        let decoded = try ICalendarImport.decode(data(body), context: context, displayTimeZone: "UTC")
        var record = try XCTUnwrap(decoded.appointments.first)
        record.removeValue(forKey: "icsCalendarColor")
        record["akzentFarbe"] = ""
        let legacy = try ICalendarExport.encode([record], context: context, kind: .appointments, defaultTimeZone: "UTC")
        XCTAssertTrue(legacy.contains("\r\nCOLOR:Coral\r\n"))
        record["icsCalendarColor"] = ""
        let cleared = try ICalendarExport.encode([record], context: context, kind: .appointments, defaultTimeZone: "UTC")
        XCTAssertFalse(cleared.contains("\r\nCOLOR:Coral\r\n"))
        let imported = try ICalendarImport.decode(Data(cleared.utf8), context: context, displayTimeZone: "UTC")
        XCTAssertEqual(imported.appointments.first?["akzentFarbe"] as? String, "")
    }

    func testUnfoldingUnknownFieldsAndWrapperMetadataArePreserved() throws {
        let body = "X-PROVIDER-CALENDAR;X-PARAM=opaque:keep\r\nBEGIN:VEVENT\r\nUID:folded\r\nDTSTART;VALUE=DATE:20260328\r\nSUMMARY:Long \\nlabel\r\nDESCRIPTION:First\\nSecond\\, item\r\nX-OPAQUE;X-TOKEN=alpha:part-\r\n two\r\nBEGIN:VALARM\r\nACTION:DISPLAY\r\nTRIGGER:-PT15M\r\nEND:VALARM\r\nEND:VEVENT\r\n"
        let result = try ICalendarImport.decode(data(body), context: try CalendarTestContext.make(), displayTimeZone: "UTC")
        XCTAssertEqual(result.appointments.count, 1)
        XCTAssertEqual(result.appointments[0]["notiz"] as? String, "First\nSecond, item")
        let raw = try XCTUnwrap(result.appointments[0]["icsRoundtrip"] as? [String])
        XCTAssertTrue(raw.contains("X-OPAQUE;X-TOKEN=alpha:part-two"))
        XCTAssertTrue(raw.contains("BEGIN:VALARM")); XCTAssertTrue(raw.contains("TRIGGER:-PT15M"))
        XCTAssertTrue(result.calendarProperties.contains("X-PROVIDER-CALENDAR;X-PARAM=opaque:keep"))
        XCTAssertNotNil(result.document["icsImportMetadata"])
        XCTAssertEqual(result.sourceSHA256.count, 64)
    }
    func testDealiasedTaskUIDsRemainQualifiedByOriginalSource() throws {
        func task(_ wire: String, source: String, uid: String, parent: String = "") throws -> String {
            let identity = try Document.encode(["v": 1, "source": source, "uid": uid, "parent": parent, "parentSource": source])
                .replacingOccurrences(of: "\\", with: "\\\\")
                .replacingOccurrences(of: ",", with: "\\,")
                .replacingOccurrences(of: ";", with: "\\;")
            let digest = SHA256.hash(data: Data((source + "\0" + uid).utf8)).map { String(format: "%02x", $0) }.joined()
            let wireUID = "urn:magnolie:task:" + digest + (wire == "other-wire-alias" ? "-1" : "")
            let relationship = parent.isEmpty ? "" : "RELATED-TO;RELTYPE=PARENT:" + parent + "\r\n"
            return "BEGIN:VTODO\r\nUID:\(wireUID)\r\nSUMMARY:Task\r\n\(relationship)X-MAGNOLIE-TASK-IDENTITY:\(identity)\r\nEND:VTODO\r\n"
        }
        let first = try task("alias-a", source: "source-a", uid: "same-parent")
        let second = try task("alias-b", source: "source-b", uid: "same-parent")
        let childA = try task("child-a", source: "source-a", uid: "same-child", parent: "same-parent")
        let childB = try task("child-b", source: "source-b", uid: "same-child", parent: "same-parent")
        let result = try ICalendarImport.decode(data(first + second + childA + childB), context: try CalendarTestContext.make(), displayTimeZone: "UTC", sourceID: "outer-import")
        XCTAssertEqual(result.tasks.count, 4)
        for source in ["source-a", "source-b"] {
            let tasks = result.tasks.filter { $0["icsQuelleId"] as? String == source }
            XCTAssertEqual(tasks.count, 2)
            let child = try XCTUnwrap(tasks.first { $0["uid"] as? String == "same-child" })
            XCTAssertEqual(child["icsElternUid"] as? String, "same-parent")
            XCTAssertEqual(child["icsElternQuelleId"] as? String, source)
            // Each source separately remains representable by the current exporter.
            let encoded = try ICalendarExport.encode(tasks, context: try CalendarTestContext.make(), kind: .tasks)
            let roundtrip = try ICalendarImport.decode(Data(encoded.utf8), context: try CalendarTestContext.make(), displayTimeZone: "UTC")
            XCTAssertEqual(roundtrip.tasks.count, 2)
            XCTAssertTrue(roundtrip.tasks.allSatisfy { $0["icsQuelleId"] as? String == source })
        }
        let duplicate = try task("other-wire-alias", source: "source-a", uid: "same-parent")
        XCTAssertThrowsError(try ICalendarImport.decode(data(first + duplicate), context: try CalendarTestContext.make(), displayTimeZone: "UTC"))
        XCTAssertThrowsError(try ICalendarImport.decode(data(first + second + duplicate), context: try CalendarTestContext.make(), displayTimeZone: "UTC"))
    }
    func testPhysicalLineBudgetAndUnfoldedSizeAreRejectedBeforeExpansion() throws {
        let newlineFlood = Data(repeating: 10, count: 250_000)
        XCTAssertThrowsError(try ICalendarImport.decode(newlineFlood, context: try CalendarTestContext.make(), displayTimeZone: "UTC")) { error in
            XCTAssertTrue(error.localizedDescription.contains("too many lines"))
        }
        let tinyLines = String(repeating: "X:A\r\n", count: 250_000)
        XCTAssertThrowsError(try ICalendarImport.decode(data(tinyLines), context: try CalendarTestContext.make(), displayTimeZone: "UTC")) { error in
            XCTAssertTrue(error.localizedDescription.contains("too many lines"))
        }
        let hugeFold = "DESCRIPTION:" + String(repeating: "a", count: 512 * 1024) + "\r\n\t" +
            String(repeating: "b", count: 512 * 1024) + "\r\n"
        let oversizedEvent = event.replacingOccurrences(of: "END:VEVENT\r\n", with: hugeFold + "END:VEVENT\r\n")
        XCTAssertThrowsError(try ICalendarImport.decode(data(oversizedEvent), context: try CalendarTestContext.make(), displayTimeZone: "UTC")) { error in
            XCTAssertTrue(error.localizedDescription.contains("content line is too large"))
        }
        let validFold = "DESCRIPTION:first\r\n\tsecond\r\n"
        let validEvent = event.replacingOccurrences(of: "END:VEVENT\r\n", with: validFold + "END:VEVENT\r\n")
        let result = try ICalendarImport.decode(data(validEvent), context: try CalendarTestContext.make(), displayTimeZone: "UTC")
        XCTAssertEqual(result.appointments.first?["notiz"] as? String, "firstsecond")
    }
    func testCRLFLFAndMixedTerminatorsUnfoldTabsWithoutAcceptingBareCR() throws {
        let body = event.replacingOccurrences(of: "SUMMARY:Public item\r\n", with:
            "SUMMARY:Public item\r\nDESCRIPTION:Folded \r\n\tsecond piece\r\nX-OPAQUE:part-\r\n\ttwo\r\n")
        let crlf = String(decoding: data(body), as: UTF8.self)
        let lf = crlf.replacingOccurrences(of: "\r\n", with: "\n")
        let mixed = crlf.replacingOccurrences(of: "VERSION:2.0\r\n", with: "VERSION:2.0\n")
        var first: [String: Any]?
        for source in [crlf, lf, mixed] {
            let result = try ICalendarImport.decode(Data(source.utf8), context: try CalendarTestContext.make(), displayTimeZone: "UTC")
            XCTAssertEqual(result.appointments.count, 1)
            let record = result.appointments[0]
            XCTAssertEqual(record["notiz"] as? String, "Folded second piece")
            XCTAssertTrue((record["icsRoundtrip"] as? [String] ?? []).contains("X-OPAQUE:part-two"))
            if let expected = first { XCTAssertTrue(NSDictionary(dictionary: record).isEqual(NSDictionary(dictionary: expected))) }
            else { first = record }
        }
        let embeddedCR = crlf.replacingOccurrences(of: "SUMMARY:Public item", with: "SUMMARY:Public\ritem")
        XCTAssertThrowsError(try ICalendarImport.decode(Data(embeddedCR.utf8), context: try CalendarTestContext.make(), displayTimeZone: "UTC"))
        let trailingCR = crlf.replacingOccurrences(of: "END:VCALENDAR\r\n", with: "END:VCALENDAR\r")
        XCTAssertThrowsError(try ICalendarImport.decode(Data(trailingCR.utf8), context: try CalendarTestContext.make(), displayTimeZone: "UTC"))
    }
    func testInvalidComponentAfterAValidItemThrowsInsteadOfReturningAPrefix() throws {
        for invalid in [
            "BEGIN:VEVENT\r\nUID:bad\r\nDTSTART:20260230T100000Z\r\nSUMMARY:Bad date\r\nEND:VEVENT\r\n",
            "BEGIN:VEVENT\r\nUID:bad\r\nUID:other\r\nDTSTART:20260328T100000Z\r\nEND:VEVENT\r\n",
            "BEGIN:VEVENT\r\nUID:bad\r\nDTSTART:20260328T100000Z\r\nRRULE:FREQ=DAILY;COUNT=0\r\nEND:VEVENT\r\n",
            "BEGIN:VEVENT\r\nUID:bad\r\nDTSTART:20260328T100000Z\r\nEND:VTODO\r\n",
            "BEGIN:VJOURNAL\r\nUID:unsupported\r\nEND:VJOURNAL\r\n"] {
            XCTAssertThrowsError(try ICalendarImport.decode(data(event + invalid), context: try CalendarTestContext.make(), displayTimeZone: "UTC"), invalid)
        }
        XCTAssertThrowsError(try ICalendarImport.decode(Data([0xff, 0xfe, 0xff]), context: try CalendarTestContext.make()))
        XCTAssertThrowsError(try ICalendarImport.decode(Data(repeating: 32, count: ICalendarImport.maximumBytes + 1), context: try CalendarTestContext.make()))
        XCTAssertThrowsError(try ICalendarImport.decode(data(event + event), context: try CalendarTestContext.make()))
    }
    func testCustomEmbeddedZoneProjectsCorrectlyWithoutTheOSKnowingItsTZID() throws {
        let zone = "BEGIN:VTIMEZONE\r\nTZID:Private/Test\r\nBEGIN:STANDARD\r\nDTSTART:19700101T000000\r\nTZOFFSETFROM:+0530\r\nTZOFFSETTO:+0530\r\nEND:STANDARD\r\nEND:VTIMEZONE\r\n"
        let body = "BEGIN:VEVENT\r\nUID:private-zone\r\nDTSTART;TZID=Private/Test:20260328T100000\r\nDTEND;TZID=Private/Test:20260328T110000\r\nSUMMARY:Custom source zone\r\nEND:VEVENT\r\n"
        let result = try ICalendarImport.decode(data(zone + body), context: try CalendarTestContext.make(), displayTimeZone: "UTC")
        XCTAssertEqual(result.appointments[0]["zeit"] as? String, "04:30")
        XCTAssertEqual(result.appointments[0]["endZeit"] as? String, "05:30")
        XCTAssertEqual((result.appointments[0]["icsTimezones"] as? [[String]])?.first?.first, "BEGIN:VTIMEZONE")
        let conflict = zone.replacingOccurrences(of: "+0530", with: "+0630")
        XCTAssertThrowsError(try ICalendarImport.decode(data(zone + conflict + body), context: try CalendarTestContext.make(), displayTimeZone: "UTC"))
        for rule in ["FREQ=YEARLY;INTERVAL=2", "FREQ=YEARLY;BYDAY=-1SU"] {
            let unsupported = zone.replacingOccurrences(of: "TZOFFSETTO:+0530\r\n", with: "TZOFFSETTO:+0530\r\nRRULE:" + rule + "\r\n")
            XCTAssertThrowsError(try ICalendarImport.decode(data(event + unsupported + body), context: try CalendarTestContext.make(), displayTimeZone: "UTC"), "A valid first item must not escape a later unsupported zone: " + rule)
        }
    }
    func testMasterAndExceptionShareTheWireUIDAndKeepRangeSourceBodies() throws {
        let master = "BEGIN:VEVENT\r\nUID:series\r\nDTSTART:20260328T100000Z\r\nDTEND:20260328T110000Z\r\nRRULE:FREQ=DAILY;COUNT=5\r\nSUMMARY:Master\r\nEND:VEVENT\r\n"
        let exception = "BEGIN:VEVENT\r\nUID:series\r\nRECURRENCE-ID;RANGE=THISANDFUTURE:20260330T100000Z\r\nDTSTART:20260330T120000Z\r\nDTEND:20260330T130000Z\r\nSUMMARY:Moved\r\nX-OPAQUE:keep\r\nEND:VEVENT\r\n"
        let result = try ICalendarImport.decode(data(master + exception), context: try CalendarTestContext.make(), displayTimeZone: "UTC")
        XCTAssertEqual(result.appointments.count, 2)
        XCTAssertEqual(result.appointments[0]["icsSerienUid"] as? String, "series")
        XCTAssertTrue((result.appointments[1]["uid"] as? String ?? "").hasPrefix("series-magnolie-instanz-"))
        XCTAssertEqual((result.appointments[0]["icsRangeOverrides"] as? [[String]])?.count, 1)
        XCTAssertTrue((result.appointments[0]["icsRoundtrip"] as? [String] ?? []).contains("EXDATE:20260330T100000Z"))
        let output = try ICalendarExport.encode(result.appointments, context: try CalendarTestContext.make(), kind: .appointments, defaultTimeZone: "UTC")
        XCTAssertEqual(output.components(separatedBy: "UID:series\r\n").count - 1, 2)
        XCTAssertTrue(output.contains("RECURRENCE-ID;RANGE=THISANDFUTURE:20260330T100000Z\r\n"))
    }
    func testLiveCanonicalImportAndReexportProduceIndependentOracleFiles() throws {
        guard let fixture = ProcessInfo.processInfo.environment["MACOS_BETA_CALENDAR_FIXTURES"],
              let output = ProcessInfo.processInfo.environment["MACOS_BETA_CALENDAR_OUTPUT"] else {
            throw XCTSkip("Run tools/check_calendar.py --swift to execute the actual canonical parser oracle.")
        }
        let cases = try XCTUnwrap(try JSONSerialization.jsonObject(with: Data(contentsOf: URL(fileURLWithPath: fixture))) as? [[String: Any]])
        for item in cases {
            let name = try XCTUnwrap(item["name"] as? String), source = try XCTUnwrap(item["importSource"] as? String)
            let result = try ICalendarImport.decode(Data(source.utf8), context: try CalendarTestContext.make(), displayTimeZone: "UTC")
            let target = URL(fileURLWithPath: output).appendingPathComponent(name + "-imported.json")
            try JSONSerialization.data(withJSONObject: result.document, options: [.sortedKeys]).write(to: target, options: [.atomic])
            let groups: [(String, [[String: Any]], ICalendarExport.Kind)] = [
                ("termine", result.appointments, .appointments), ("aufgaben", result.tasks, .tasks), ("jahrestage", result.anniversaries, .anniversaries)]
            for (group, records, kind) in groups where !records.isEmpty {
                let text = try ICalendarExport.encode(records, context: try CalendarTestContext.make(), kind: kind, defaultTimeZone: "UTC")
                let file = URL(fileURLWithPath: output).appendingPathComponent(name + "-reimport-" + group + ".ics")
                try Data(text.utf8).write(to: file, options: [.atomic])
            }
        }
    }
}
