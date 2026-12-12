import Foundation
import XCTest
@testable import BetaCore

private func archive(_ data: String, schema: Int = 1, exact: String = "") -> Data {
    Data("{\"magnolie\":\"magnolie-gesamtarchiv\",\"fassung\":1,\"datenschema\":\(schema),\"daten\":\(data)\(exact)}".utf8)
}
private func normalize(_ data: String, schema: Int = 1, exact: String = "") throws -> [String: Any] {
    try ArchiveDocumentNormalization.normalize(payload: archive(data, schema: schema, exact: exact), checkedSchema: schema)
}
private func rejected(_ f: () throws -> Any) -> Bool { do { _ = try f(); return false } catch { return true } }

final class ArchiveDocumentNormalizationTests: XCTestCase {
    func testSchema13AndActualSeriesFields() throws {
        func result() throws -> Bool {
            for schema in 1...3 {
                let x = try normalize(##"{"version":6,"termine":[{"id":"t1","datum":"2024-01-11","endDatum":"2024-01-12","zeit":"09:15","farbe":"#123abc","wiederholung":{"art":"MONTHLY_WEEKDAY","ordinal":2,"wochentag":"TH","rruleForm":"byday","bis":"2026-04-30","future":true}}],"aufgaben":[{"id":"ä-1","extra":[null,false,1.5]}],"unknown":{"unicode":"🪻","raw":[1,null,false]}}"##, schema:schema)
                guard x["version"] as? Int == 7, let event = (x["termine"] as? [[String:Any]])?.first, let series = event["wiederholung"] as? [String:Any], series["art"] as? String == "monthly", series["ordinal"] as? Int == 2, series["wochentag"] as? String == "TH", series["rruleForm"] as? String == "byday", series["bis"] as? String == "2026-04-30", series["future"] as? Bool == true, event["farbe"] as? String == "#123abc", event["zeit"] as? String == "09:15", event["endDatum"] as? String == "2024-01-12", let task = (x["aufgaben"] as? [[String:Any]])?.first, task["uid"] as? String == "mag-task-c841a738bc2a124a@magnolie-organizer", task["elternUid"] as? String == "", (task["extra"] as? [Any])?.count == 3, (x["unknown"] as? [String:Any])?["unicode"] as? String == "🪻" else { return false }
            }
            return true
        }
        XCTAssertTrue(try result())
    }
    func testFutureVersionAndUnchangedOtherRecurrence() throws {
        func result() throws -> Bool {
            let x = try normalize(##"{"version":8,"termine":[{"wiederholung":{"art":"weekly"}}]}"##)
            return x["version"] as? Int == 8 && ((x["termine"] as? [[String:Any]])?.first?["wiederholung"] as? [String:Any])?["art"] as? String == "weekly"
        }
        XCTAssertTrue(try result())
    }
    func testMissingVersionDefaultsWrongTypesReject() throws {
        func result() throws -> Bool {
            let empty = try normalize("{}")
            return empty["version"] as? Int == 7 && ["true","\"6\"","6.1","2147483648"].allSatisfy { v in rejected { try normalize("{\"version\":\(v)}") } }
        }
        XCTAssertTrue(try result())
    }
    func testLegacyBirthdayFlagNoInferenceFromYearsAnniversaryTypes() throws {
        func result() throws -> Bool {
            let x = try normalize(##"{"kontakte":[{"geburtstag":"1900-02-29","geburtstagJahrUnbekannt":true,"jubilaeum":"2000-02-29","jubilaeumJahrUnbekannt":false},{"geburtstag":"1604-02-29"}],"jahrestage":[{"typ":"Geburtstag","datum":"2000-02-29","jahrUnbekannt":true,"kontaktId":"c","farbe":"#123456"}],"termine":[{"datum":"2000-02-29","jahrUnbekannt":true}]}"##)
            let c = x["kontakte"] as! [[String:Any]], j = (x["jahrestage"] as! [[String:Any]])[0], t = (x["termine"] as! [[String:Any]])[0]
            return c[0]["geburtstag"] as? String == "--02-29" && c[0]["jubilaeum"] as? String == "2000-02-29" && c[1]["geburtstag"] as? String == "1604-02-29" && j["datum"] as? String == "--02-29" && j["typ"] as? String == "Geburtstag" && j["kontaktId"] as? String == "c" && j["farbe"] as? String == "#123456" && t["datum"] as? String == "2000-02-29"
        }
        XCTAssertTrue(try result())
    }
    func testSchema23CanonicalDatesLeapDay() throws {
        func result() throws -> Bool {
            for schema in 2...3 {
                let x = try normalize(##"{"kontakte":[{"geburtstag":"--02-29"},{"geburtstag":"2000-02-29"},{"geburtstag":""},{"geburtstag":null}],"jahrestage":[{"datum":"0001-01-01"}]}"##, schema:schema)
                let c = x["kontakte"] as! [[String:Any]]
                if c[0]["geburtstagJahrUnbekannt"] as? Bool != true || c[1]["geburtstag"] as? String != "2000-02-29" || c[2]["geburtstag"] as? String != "" || !(c[3]["geburtstag"] is NSNull) { return false }
            }; return true
        }
        XCTAssertTrue(try result())
    }
    func testInvalidAndContradictoryDatesFailClosed() throws {
        func result() throws -> Bool {
            let bad = [##"{"kontakte":[{"geburtstag":"--02-30"}]}"##,##"{"kontakte":[{"geburtstag":"1900-02-29"}]}"##,##"{"jahrestage":[{"datum":"2001-05-01","jahrUnbekannt":true}]}"##,##"{"jahrestage":[{"datum":"--05-01","jahrUnbekannt":false}]}"##,##"{"kontakte":[{"geburtstag":"--02-29","geburtstagJahrUnbekannt":1}]}"##,##"{"kontakte":[{"geburtstag":"02-03"}]}"##]
            return bad.allSatisfy { v in rejected { try normalize(v,schema:3) } }
        }
        XCTAssertTrue(try result())
    }
    func testSafeNumbersAndQuotedDigits() throws {
        func result() throws -> Bool {
            let x = try normalize(##"{"extra":[9007199254740991,-9007199254740991,0.1,1e-300,1e-22,1.0,1e0,0.000,1.2345678901234567,"9007199254740993","\"1e-324"]}"##)
            return (x["extra"] as? [Any])?.count == 11
        }
        XCTAssertTrue(try result())
    }
    func testLossyNumbersAndMalformedValuesRejected() throws {
        func result() throws -> Bool {
            let bad = ["9007199254740992","-9007199254740993","1.234567890123456789","1e-324","1e309","1e20","0.00000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000000001","true1","1e"]
            return bad.allSatisfy { v in rejected { try normalize("{\"nested\":[\(v)]}") } }
        }
        XCTAssertTrue(try result())
    }
    func testDuplicateAndCanonicallyEquivalentKeysRejected() throws {
        func result() throws -> Bool {
            [##"{"extra":{"x":1,"\u0078":2}}"##,##"{"extra":{"é":1,"e\u0301":2}}"##].allSatisfy { v in rejected { try normalize(v) } }
        }
        XCTAssertTrue(try result())
    }
    func testExactbookAndSchemaMismatchNotAuthorized() throws {
        func result() throws -> Bool {
            rejected { try normalize("{}",exact:",\"exactBook\":true") } && rejected { try normalize("{}",exact:",\"exactBook\":null") } && rejected { try ArchiveDocumentNormalization.normalize(payload:archive("{}",schema:2),checkedSchema:1) } && rejected { try normalize("{}",schema:4) }
        }
        XCTAssertTrue(try result())
    }
    func testInvalidCollectionsAndValidEmptyBook() throws {
        func result() throws -> Bool {
            let x = try normalize(##"{"termine":[],"aufgaben":[],"kontakte":[],"jahrestage":[],"notizen":[]}"##)
            return (x["termine"] as? [Any])?.isEmpty == true && rejected { try normalize(##"{"aufgaben":{}}"##) } && rejected { try normalize(##"{"kontakte":null}"##) }
        }
        XCTAssertTrue(try result())
    }
    func testWindowsOrdinalGoldenFixture() throws {
        // Desktop fixture windows-ordinal.magnolie, schema 1 (original body).
        let bytes = Data(##"{"appversion":"2.0.0","daten":{"einstellungen":{"erinnerung":{"verpasste":true,"vorlauf":15}},"termine":[{"datum":"2026-01-13","endDatum":"2026-01-14","endZeit":"10:45","id":"byday","standardErinnerung":true,"titel":"Zweiter Dienstag","wiederholung":{"art":"monthly","bis":"2026-04-30","ordinal":2,"rruleForm":"byday","wochentag":"TU"},"zeit":"09:15"},{"datum":"2026-01-30","endDatum":"","endZeit":"","id":"bysetpos","standardErinnerung":true,"titel":"Letzter Freitag","wiederholung":{"art":"monthly","bis":"","ordinal":-1,"rruleForm":"bysetpos","wochentag":"FR"},"zeit":""}],"version":6},"datenschema":1,"erstellt":"2026-08-17T12:00:00.0000000+00:00","fassung":1,"magnolie":"magnolie-gesamtarchiv","plattform":"windows","sha256":"c61304dac978d2a452e1b59a03beabb3a4e9a7f57c271d88883379cd62f0b179"}"##.utf8)
        let x = try ArchiveDocumentNormalization.normalize(payload: bytes, checkedSchema: 1)
        let events = try XCTUnwrap(x["termine"] as? [[String:Any]])
        XCTAssertEqual(x["version"] as? Int, 7)
        XCTAssertEqual(events.map { ($0["wiederholung"] as? [String:Any])?["rruleForm"] as? String }, ["byday", "bysetpos"])
        XCTAssertEqual(events[0]["zeit"] as? String, "09:15")
        XCTAssertEqual(events[0]["endDatum"] as? String, "2026-01-14")
        XCTAssertEqual(events[1]["zeit"] as? String, "")
    }
}
