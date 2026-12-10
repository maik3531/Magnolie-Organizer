import Foundation
import XCTest
@testable import BetaCore

final class HolidayServiceTests: XCTestCase {
    private func sourceRouting(_ edit: (inout [String: Any]) throws -> Void = { _ in }) throws -> String {
        var root = try JSONSerialization.jsonObject(with: Data(OfficialHolidayCatalogData.routingJson.utf8)) as! [String: Any]
        try edit(&root)
        return String(data: try JSONSerialization.data(withJSONObject: root), encoding: .utf8)!
    }
    private func publicFixture(_ year: Int = 2026) throws -> Data {
        try body([["startDate": "\(year)-01-01", "endDate": "\(year)-01-01", "name": "Public fixture",
                   "type": "Public", "temporalScope": "FullDay", "nationwide": true, "subdivisions": []]])
    }
    private func czechQuery(_ region: String = "CZ-PR-1-5", year: Int = 2027, school: Bool = true) throws -> HolidayService.Query {
        try .init(country: "CZ", regions: region.isEmpty ? [] : [.init(code: region, name: region)],
                  years: [year], includeSchool: school)
    }
    func testNativeSchoolPeriodIdentityIsAdditiveAndIndependentOfDisplayGrouping() async throws {
        let rows: [[String: Any]] = ["stable-a", "stable-b"].map { id in
            ["id": id, "startDate": "2027-07-12", "endDate": "2027-07-25", "name": "School fixture",
             "type": "School", "temporalScope": "FullDay", "nationwide": true, "subdivisions": []]
        }
        let transport = Transport { request in
            BoundedHTTPResponse(status: 200, body: try self.body(request.url.path == "/SchoolHolidays" ? rows : []))
        }
        let result = try await HolidayService(transport: transport).fetchResult(.init(country: "DE", regions: [], years: [2027], includeSchool: true))
        XCTAssertEqual(Set(result.entries.map { $0.holidayPeriodId }), ["stable-a", "stable-b"])
        XCTAssertEqual(Set(result.entries.compactMap { $0.organizerValue["ferienPeriodenId"] as? String }), ["stable-a", "stable-b"])
        XCTAssertTrue(result.entries.allSatisfy { $0.sourceId.isEmpty })
    }
    func testMalformedNativePeriodIdentityDoesNotBecomeAUsableAlarmIdentity() async throws {
        for invalid in [NSNull(), 7, "", "control\n"] as [Any] {
            let row: [String: Any] = ["id": invalid, "startDate": "2027-07-12", "endDate": "2027-07-25", "name": "School fixture",
                                     "type": "School", "temporalScope": "FullDay", "nationwide": true, "subdivisions": []]
            let transport = Transport { request in
                BoundedHTTPResponse(status: 200, body: try self.body(request.url.path == "/SchoolHolidays" ? [row] : []))
            }
            let result = try await HolidayService(transport: transport).fetchResult(.init(country: "DE", regions: [], years: [2027], includeSchool: true))
            XCTAssertEqual(result.entries.count, 1)
            XCTAssertNil(result.entries.first?.organizerValue["ferienPeriodenId"])
        }
    }
    func testToleratedSchoolRowsWithoutExplicitFullDayPeriodEvidenceStayUnidentified() async throws {
        let base: [String: Any] = ["id": "provider-period", "startDate": "2027-07-12", "endDate": "2027-07-25",
                                  "name": "School fixture", "type": "School", "temporalScope": "FullDay",
                                  "nationwide": true, "subdivisions": []]
        for field in ["type", "temporalScope", "endDate", "startDate"] {
            var row = base
            if field == "startDate" { row[field] = "2027-07-12T00:00:00" }
            else { row.removeValue(forKey: field) }
            let transport = Transport { request in
                BoundedHTTPResponse(status: 200, body: try self.body(request.url.path == "/SchoolHolidays" ? [row] : []))
            }
            let result = try await HolidayService(transport: transport).fetchResult(.init(country: "DE", regions: [], years: [2027], includeSchool: true))
            XCTAssertEqual(result.entries.count, 1)
            XCTAssertNil(result.entries.first?.organizerValue["ferienPeriodenId"])
        }
    }
    func testCzechPragueGroupsAndDistrictKeepOfficialSpringDatesAndPublicQueryScopes() async throws {
        let expected = [("CZ-PR-1-5", 2027, "2027-02-22", "2027-02-28"), ("CZ-PR-1-5", 2028, "2028-03-06", "2028-03-12"),
                        ("CZ-PR-6-10", 2027, "2027-03-01", "2027-03-07"), ("CZ-PR-6-10", 2028, "2028-03-13", "2028-03-19"),
                        ("CZ-ST-BN", 2027, "2027-02-15", "2027-02-21"), ("CZ-ST-BN", 2028, "2028-02-28", "2028-03-05")]
        for (region, year, start, end) in expected {
            let publicRegion = region.hasPrefix("CZ-PR-") ? "CZ-PR" : region
            let transport = Transport { request in
                XCTAssertEqual(request.url.path, "/PublicHolidays")
                let fields = URLComponents(url: request.url, resolvingAgainstBaseURL: false)!.queryItems!
                XCTAssertEqual(fields.first { $0.name == "subdivisionCode" }?.value, publicRegion)
                return BoundedHTTPResponse(status: 200, body: try self.body([
                    ["startDate": "\(year)-01-01", "endDate": "\(year)-01-01", "name": "Regional public fixture",
                     "nationwide": false, "subdivisions": [["code": publicRegion]]]]))
            }
            let result = try await HolidayService(transport: transport).fetchResult(czechQuery(region, year: year))
            let school = result.entries.filter { $0.kind == "school-holiday" }
            XCTAssertEqual(school.count, year == 2027 ? 8 : 5)
            let spring = school.filter { $0.sourceRecordId.hasPrefix("spring-") }
            XCTAssertEqual(spring.count, 1); XCTAssertEqual(spring.first?.start, start); XCTAssertEqual(spring.first?.end, end)
            XCTAssertTrue(school.allSatisfy { $0.sourceId == "cz-msmt-general" && $0.sourceScope == "general-school-calendar" &&
                $0.regions == [region] && $0.selectedRegions == [region] && !$0.nationwide })
            XCTAssertFalse(school.contains { $0.start <= "2027-10-28" && $0.end >= "2027-10-28" })
            XCTAssertEqual(transport.requests.count, 1); XCTAssertEqual(result.coverage.count, 1)
            XCTAssertEqual(result.coverage.first?.region, region); XCTAssertEqual(result.coverage.first?.kind, "public-holiday")
            let publicRow = result.entries.first { $0.kind == "public-holiday" }
            XCTAssertEqual(publicRow?.selectedRegions, [region]); XCTAssertEqual(publicRow?.regions, [publicRegion])
            XCTAssertEqual(result.sources.first?.region, region)
        }
    }
    func testCzechMissingRegionAndUnpublishedYearsNeverFallBackToSchoolHTTP() async throws {
        for (region, year) in [("", 2027), ("CZ-PR-1-5", 2025), ("CZ-PR-6-10", 2029)] {
            let transport = Transport { request in
                XCTAssertEqual(request.url.path, "/PublicHolidays")
                return BoundedHTTPResponse(status: 200, body: Data("[]".utf8))
            }
            let result = try await HolidayService(transport: transport).fetchResult(czechQuery(region, year: year))
            XCTAssertTrue(result.entries.isEmpty && result.coverage.isEmpty)
            XCTAssertEqual(result.sources.map { $0.status }, ["unavailable"]); XCTAssertEqual(transport.requests.count, 1)
        }
        let result = try await HolidayService(transport: Transport { _ in BoundedHTTPResponse(status: 200, body: Data("[]".utf8)) })
            .fetchResult(czechQuery("CZ-ST-BN", year: 2026))
        XCTAssertEqual(result.entries.count, 2); XCTAssertTrue(result.entries.allSatisfy { $0.start >= "2026-09-01" })
        XCTAssertTrue(result.coverage.isEmpty)
    }
    func testCzechPublicAliasesRemainActiveAfterSchoolOptOut() async throws {
        let transport = Transport { request in
            XCTAssertEqual(request.url.path, "/PublicHolidays")
            XCTAssertEqual(URLComponents(url: request.url, resolvingAgainstBaseURL: false)!.queryItems!
                .first { $0.name == "subdivisionCode" }?.value, "CZ-PR")
            return BoundedHTTPResponse(status: 200, body: try self.body([
                ["startDate": "2027-01-01", "endDate": "2027-01-01", "name": "Regional public fixture",
                 "nationwide": false, "subdivisions": [["code": "CZ-PR"]]]]))
        }
        let result = try await HolidayService(transport: transport).fetchResult(czechQuery("CZ-PR-6-10", school: false))
        XCTAssertEqual(result.entries.count, 1); XCTAssertEqual(transport.requests.count, 1); XCTAssertTrue(result.sources.isEmpty)
        XCTAssertEqual(result.entries.first?.selectedRegions, ["CZ-PR-6-10"]); XCTAssertEqual(result.entries.first?.regions, ["CZ-PR"])
        XCTAssertEqual(result.coverage.first?.region, "CZ-PR-6-10")
    }
    func testCzechUnknownRegionsFailBeforeHTTPAndPublicFailureKeepsReviewedSchool() async throws {
        let transport = Transport { _ in BoundedHTTPResponse(status: 503) }
        for region in ["CZ-PR", "CZ-PR-UNKNOWN", "CZ-ST", "DE-SN"] {
            XCTAssertThrowsError(try czechQuery(region))
        }
        XCTAssertTrue(transport.requests.isEmpty)
        let result = try await HolidayService(transport: transport).fetchResult(czechQuery())
        XCTAssertEqual(result.entries.count, 8); XCTAssertTrue(result.entries.allSatisfy { $0.sourceId == "cz-msmt-general" })
        XCTAssertTrue(result.coverage.isEmpty); XCTAssertEqual(Set(result.sources.map { $0.status }), ["verified", "failed"])
        XCTAssertTrue(result.sources.allSatisfy { $0.region == "CZ-PR-1-5" })
    }
    func testMalformedPublicAliasMetadataFailsBeforeHTTP() async throws {
        let malformed: [Any] = [NSNull(), [Any](), ["CZ": [Any]()], ["CZ": ["CZ-PR-1-5": 7]],
            ["CZ": ["CZ-PR-1-5": "DE-SN"]], ["CZ": ["CZ-PR-1-5": "CZ-PR-1-5"]],
            ["CZ": ["CZ-PR-1-5": "CZ-PR-6-10", "CZ-PR-6-10": "CZ-PR"]]]
        for aliases in malformed {
            let transport = Transport { _ in BoundedHTTPResponse(status: 200, body: Data("[]".utf8)) }
            let json = try sourceRouting { $0["publicRegionAliases"] = aliases }
            do {
                _ = try await HolidayService(transport: transport, routingJSON: json).fetchResult(czechQuery())
                XCTFail("Malformed public alias registry was accepted")
            } catch { }
            XCTAssertTrue(transport.requests.isEmpty)
        }
    }
    func testMixedPolishSourcesKeepExactRegionsProvenanceAndIndependentCoverage() async throws {
        let transport = Transport { request in
            XCTAssertEqual(request.url.host, "openholidaysapi.org")
            XCTAssertEqual(request.url.path, "/PublicHolidays")
            return BoundedHTTPResponse(status: 200, body: try self.publicFixture(2027))
        }
        let query = try HolidayService.Query(country: "PL", regions: [
            .init(code: "PL-LB", name: "Lubelskie"), .init(code: "PL-LU", name: "Lubuskie")],
            years: [2027], includeSchool: true)
        let result = try await HolidayService(transport: transport).fetchResult(query)
        XCTAssertEqual(transport.requests.map { $0.url.path }, ["/PublicHolidays", "/PublicHolidays"])
        let school = result.entries.filter { $0.kind == "school-holiday" }
        XCTAssertFalse(school.isEmpty)
        XCTAssertTrue(school.allSatisfy { $0.sourceId == "pl-men-general" && $0.sourceRevision.count == 64 &&
            !$0.sourceRecordId.isEmpty && $0.sourceScope == "general-public-school" && !$0.nationwide &&
            $0.selectedRegions.count == 1 && $0.regions == $0.selectedRegions &&
            Set($0.selectedRegions).isSubset(of: ["PL-LB", "PL-LU"]) })
        XCTAssertEqual(Set(school.flatMap { $0.selectedRegions }), ["PL-LB", "PL-LU"])
        XCTAssertTrue(school.contains { $0.selectedRegions == ["PL-LB"] && $0.start == "2027-02-01" && $0.end == "2027-02-14" })
        XCTAssertTrue(school.contains { $0.selectedRegions == ["PL-LU"] && $0.start == "2027-02-15" && $0.end == "2027-02-28" })
        XCTAssertTrue(school.allSatisfy { $0.organizerValue["sourceRecordId"] as? String == $0.sourceRecordId })
        XCTAssertTrue(result.entries.filter { $0.kind == "public-holiday" }.allSatisfy {
            $0.sourceId.isEmpty && $0.organizerValue["sourceId"] == nil
        })
        XCTAssertEqual(result.coverage.count, 2)
        XCTAssertTrue(result.coverage.allSatisfy { $0.kind == "public-holiday" })
        XCTAssertEqual(result.sources.map { $0.region }, ["PL-LB", "PL-LU"])
        XCTAssertTrue(result.sources.allSatisfy { $0.kind == "school-holiday" && $0.year == 2027 &&
            $0.status == "verified" && $0.sourceId == "pl-men-general" && $0.scope == "general-public-school" })
        XCTAssertEqual(result.sources.first?.organizerValue["art"] as? String, "school-holiday")
    }
    func testEveryVerifiedPolishRegionUsesOfficialWinterDatesWithoutSchoolHTTP() async throws {
        let root = try JSONSerialization.jsonObject(with: Data(OfficialHolidayCatalogData.routingJson.utf8)) as! [String: Any]
        let source = (root["sources"] as! [String: [String: Any]])["pl-men-general"]!
        let regions = source["regions"] as! [String]
        XCTAssertEqual(regions.count, 16)
        let first: Set<String> = ["PL-MZ", "PL-PK", "PL-PM", "PL-SL", "PL-WN"]
        let second: Set<String> = ["PL-DS", "PL-KP", "PL-LD", "PL-MA", "PL-OP", "PL-ZP"]
        for region in regions {
            let transport = Transport { request in
                XCTAssertEqual(request.url.path, "/PublicHolidays")
                return BoundedHTTPResponse(status: 200, body: Data("[]".utf8))
            }
            let result = try await HolidayService(transport: transport).fetchResult(.init(country: "PL",
                regions: [.init(code: region, name: region)], years: [2026], includeSchool: true))
            let winter = try XCTUnwrap(result.entries.first { $0.sourceRecordId.hasPrefix("winter-2026-") })
            let expected = first.contains(region) ? "2026-01-19|2026-02-01"
                : second.contains(region) ? "2026-02-02|2026-02-15" : "2026-02-16|2026-03-01"
            XCTAssertEqual("\(winter.start)|\(winter.end)", expected, region)
            XCTAssertTrue(result.entries.allSatisfy { $0.selectedRegions == [region] && $0.regions == [region] && !$0.nationwide })
            XCTAssertTrue(result.coverage.isEmpty)
            XCTAssertEqual(result.sources.map { $0.status }, ["verified"])
            XCTAssertEqual(transport.requests.count, 1)
        }
    }
    func testMissingRegionForeignSubregionAndUnpublishedYearNeverFallBackToSchoolHTTP() async throws {
        for (region, year) in [("", 2026), ("PL-MZ", 2029)] {
            let transport = Transport { request in
                XCTAssertEqual(request.url.path, "/PublicHolidays")
                return BoundedHTTPResponse(status: 200, body: Data("[]".utf8))
            }
            let query = try HolidayService.Query(country: "PL", regions: region.isEmpty ? [] : [.init(code: region, name: region)],
                years: [year], includeSchool: true)
            let result = try await HolidayService(transport: transport).fetchResult(query)
            XCTAssertTrue(result.entries.isEmpty && result.coverage.isEmpty)
            XCTAssertEqual(result.sources.map { $0.status }, ["unavailable"])
            XCTAssertEqual(result.sources.first?.region, region)
            XCTAssertEqual(result.sources.first?.year, year)
            XCTAssertEqual(transport.requests.count, 1)
        }
        for region in ["DE-BY", "PL-MZ-UNREVIEWED"] {
            XCTAssertThrowsError(try HolidayService.Query(country: "PL", regions: [.init(code: region, name: region)],
                years: [2026], includeSchool: true))
        }
    }
    func testBlockedSourceAndOrderedVerifiedAlternativeAreSelectedPerKind() async throws {
        for fallback in [false, true] {
            let json = try sourceRouting { root in
                var sources = root["sources"] as! [String: [String: Any]]
                var original = sources["pl-men-general"]!
                if fallback {
                    var alternative = original
                    alternative["revision"] = String(repeating: "b", count: 64)
                    sources["verified-alternative"] = alternative
                }
                original["status"] = "blocked"; sources["pl-men-general"] = original
                root["sources"] = sources
                root["policies"] = [["country": "PL", "art": "school-holiday",
                    "sources": fallback ? ["pl-men-general", "verified-alternative"] : ["pl-men-general"]]]
            }
            let transport = Transport { request in
                XCTAssertEqual(request.url.path, "/PublicHolidays")
                return BoundedHTTPResponse(status: 200, body: Data("[]".utf8))
            }
            let result = try await HolidayService(transport: transport, routingJSON: json).fetchResult(.init(country: "PL",
                regions: [.init(code: "PL-MZ", name: "Mazowieckie")], years: [2028], includeSchool: true))
            XCTAssertEqual(result.sources.map { $0.status }, [fallback ? "verified" : "unavailable"])
            XCTAssertEqual(result.entries.isEmpty, !fallback)
            XCTAssertTrue(result.coverage.isEmpty)
            if fallback {
                XCTAssertTrue(result.entries.allSatisfy { $0.sourceId == "verified-alternative" &&
                    $0.sourceRevision == String(repeating: "b", count: 64) })
            }
            XCTAssertEqual(transport.requests.count, 1)
        }
    }
    func testFailedPublicPartKeepsVerifiedSchoolDatesAndRollsBackItsOwnRows() async throws {
        let valid: [String: Any] = ["startDate": "2026-01-01", "endDate": "2026-01-01", "name": "Partial fixture",
                                   "nationwide": true, "subdivisions": []]
        for response in [BoundedHTTPResponse(status: 503),
                         BoundedHTTPResponse(status: 200, body: Data("not-json".utf8)),
                         BoundedHTTPResponse(status: 200, body: try body([valid, ["startDate": "invalid"]]))] {
            let transport = Transport { request in
                XCTAssertEqual(request.url.path, "/PublicHolidays"); return response
            }
            let result = try await HolidayService(transport: transport).fetchResult(.init(country: "PL",
                regions: [.init(code: "PL-MZ", name: "Mazowieckie")], years: [2026], includeSchool: true))
            XCTAssertFalse(result.entries.isEmpty)
            XCTAssertTrue(result.entries.allSatisfy { $0.kind == "school-holiday" && $0.sourceId == "pl-men-general" })
            XCTAssertTrue(result.coverage.isEmpty)
            XCTAssertEqual(result.sources.map { $0.status }, ["failed", "verified"])
            XCTAssertEqual(result.sources.first?.sourceId, "openholidays")
            XCTAssertEqual(result.sources.first?.sourceRevision, "")
            XCTAssertEqual(transport.requests.count, 1)
        }
        let disconnected = Transport { _ in throw URLError(.notConnectedToInternet) }
        let result = try await HolidayService(transport: disconnected).fetchResult(.init(country: "PL",
            regions: [.init(code: "PL-MZ", name: "Mazowieckie")], years: [2026], includeSchool: true))
        XCTAssertFalse(result.entries.isEmpty)
        XCTAssertEqual(result.sources.map { $0.status }, ["failed", "verified"])
    }
    func testFailedSecondPublicRegionDoesNotMutateEarlierSuccessfulScope() async throws {
        let transport = Transport { request in
            let region = URLComponents(url: request.url, resolvingAgainstBaseURL: false)!.queryItems!
                .first { $0.name == "subdivisionCode" }!.value!
            let first: [String: Any] = ["startDate": "2026-01-01", "endDate": "2026-01-01", "name": "Public fixture",
                                        "nationwide": true, "subdivisions": []]
            return BoundedHTTPResponse(status: 200, body: try self.body(region == "PL-LB" ? [first] : [first, ["startDate": "invalid"]]))
        }
        let result = try await HolidayService(transport: transport).fetchResult(.init(country: "PL",
            regions: [.init(code: "PL-LB", name: "Lubelskie"), .init(code: "PL-LU", name: "Lubuskie")],
            years: [2026], includeSchool: true))
        XCTAssertEqual(result.entries.filter { $0.kind == "public-holiday" }.map { $0.selectedRegions }, [["PL-LB"]])
        XCTAssertEqual(result.coverage.map { $0.region }, ["PL-LB"])
        XCTAssertEqual(result.sources.filter { $0.status == "failed" }.map { $0.region }, ["PL-LU"])
        XCTAssertEqual(Set(result.entries.filter { $0.kind == "school-holiday" }.flatMap { $0.selectedRegions }), ["PL-LB", "PL-LU"])
    }
    func testMixedSourcesDoNotSwallowCancellationTimeoutOrResourceLimits() async throws {
        let query = try HolidayService.Query(country: "PL", regions: [.init(code: "PL-MZ", name: "Mazowieckie")],
            years: [2026], includeSchool: true)
        let errors: [Error] = [CancellationError(), DAVError.timeout, DAVError.responseTooLarge, URLError(.timedOut), URLError(.cancelled)]
        for error in errors {
            do {
                _ = try await HolidayService(transport: Transport { _ in throw error }).fetchResult(query)
                XCTFail("Cancellation and resource bounds must remain fatal: \(error)")
            } catch { }
        }
        do {
            _ = try await HolidayService(transport: Transport { _ in
                BoundedHTTPResponse(status: 200, body: Data(repeating: 32, count: 2 * 1024 * 1024 + 1))
            }).fetchResult(query)
            XCTFail("Oversized data must not become a partial success")
        } catch { }
    }
    func testFailedOnlineRequestWithoutVerifiedRowsRemainsAnOperationFailure() async throws {
        let transport = Transport { _ in BoundedHTTPResponse(status: 503) }
        do {
            _ = try await HolidayService(transport: transport).fetchResult(.init(country: "PL",
                regions: [.init(code: "PL-MZ", name: "Mazowieckie")], years: [2029], includeSchool: true))
            XCTFail("Unavailable school data must not turn a failed API into a successful empty import")
        } catch { }
        let json = try sourceRouting { root in
            var sources = root["sources"] as! [String: [String: Any]]
            var source = sources["pl-men-general"]!
            var calendar = source["calendar"] as! [String: Any]
            calendar["entries"] = [[String: Any]](); source["calendar"] = calendar
            sources["pl-men-general"] = source; root["sources"] = sources
        }
        let empty = try await HolidayService(transport: Transport { _ in BoundedHTTPResponse(status: 200, body: Data("[]".utf8)) },
            routingJSON: json).fetchResult(.init(country: "PL", regions: [.init(code: "PL-MZ", name: "Mazowieckie")],
                years: [2026], includeSchool: true))
        XCTAssertTrue(empty.entries.isEmpty && empty.coverage.isEmpty)
        XCTAssertEqual(empty.sources.map { $0.status }, ["unavailable"])
    }
    func testSourceRecordIdentitySurvivesTranslationAndDistinctRecordsDoNotCollapse() async throws {
        let json = try sourceRouting { root in
            var sources = root["sources"] as! [String: [String: Any]]
            var source = sources["pl-men-general"]!
            var calendar = source["calendar"] as! [String: Any]
            let rows = calendar["entries"] as! [[String: Any]]
            var row = rows.first { ($0["von"] as! String) <= "2026-12-31" && ($0["bis"] as! String) >= "2026-01-01" &&
                ($0["regions"] as! [String]).contains("PL-MZ") }!
            row["sourceRecordId"] = "stable-period-a"
            row["names"] = ["DE": "Übersetzter Zeitraum", "EN": "Translated period"]
            var duplicate = row; duplicate["sourceRecordId"] = "stable-period-b"
            calendar["entries"] = [row, duplicate]; source["calendar"] = calendar
            sources["pl-men-general"] = source; root["sources"] = sources
        }
        for language in ["DE", "EN"] {
            let service = HolidayService(transport: Transport { _ in BoundedHTTPResponse(status: 200, body: Data("[]".utf8)) }, routingJSON: json)
            let result = try await service.fetchResult(.init(country: "PL", regions: [.init(code: "PL-MZ", name: "Mazowieckie")],
                years: [2026], includeSchool: true, language: language))
            XCTAssertEqual(result.entries.count, 2)
            XCTAssertEqual(Set(result.entries.map { $0.sourceRecordId }), ["stable-period-a", "stable-period-b"])
            XCTAssertEqual(Set(result.entries.map { $0.name }), [language == "DE" ? "Übersetzter Zeitraum" : "Translated period"])
        }
        var changed = try JSONSerialization.jsonObject(with: Data(json.utf8)) as! [String: Any]
        var sources = changed["sources"] as! [String: [String: Any]]
        var source = sources["pl-men-general"]!, calendar = source["calendar"] as! [String: Any]
        calendar["entries"] = (calendar["entries"] as! [[String: Any]]).map { item -> [String: Any] in
            var row = item; row["von"] = "2026-11-01"; row["bis"] = "2026-11-02"; return row
        }
        source["calendar"] = calendar; source["revision"] = String(repeating: "c", count: 64)
        sources["pl-men-general"] = source; changed["sources"] = sources
        let updated = try await HolidayService(transport: Transport { _ in BoundedHTTPResponse(status: 200, body: Data("[]".utf8)) },
            routingJSON: String(data: try JSONSerialization.data(withJSONObject: changed), encoding: .utf8)!)
            .fetchResult(.init(country: "PL", regions: [.init(code: "PL-MZ", name: "Mazowieckie")], years: [2026], includeSchool: true))
        XCTAssertEqual(Set(updated.entries.map { $0.sourceRecordId }), ["stable-period-a", "stable-period-b"])
        XCTAssertTrue(updated.entries.allSatisfy { $0.start == "2026-11-01" && $0.end == "2026-11-02" &&
            $0.sourceRevision == String(repeating: "c", count: 64) })
    }
    func testCorruptVerifiedSourceFailsClosedAndLegacyPolishGuardRemains() async throws {
        let json = try sourceRouting { root in
            var sources = root["sources"] as! [String: [String: Any]]
            sources["pl-men-general"]!.removeValue(forKey: "calendar"); root["sources"] = sources
        }
        let query = try HolidayService.Query(country: "PL", regions: [.init(code: "PL-MZ", name: "Mazowieckie")],
            years: [2026], includeSchool: true)
        let transport = Transport { request in
            XCTAssertEqual(request.url.path, "/PublicHolidays")
            return BoundedHTTPResponse(status: 200, body: Data("[]".utf8))
        }
        do {
            _ = try await HolidayService(transport: transport, routingJSON: json).fetchResult(query)
            XCTFail("A missing source calendar must never select the global catalog or HTTP")
        } catch { }
        let legacy = HolidayService(transport: transport, routingJSON: #"{"schemaVersion":1,"sources":{},"policies":[]}"#)
        let result = try await legacy.fetchResult(query)
        XCTAssertTrue(result.entries.isEmpty && result.coverage.isEmpty && result.sources.isEmpty)
        XCTAssertTrue(transport.requests.allSatisfy { $0.url.path == "/PublicHolidays" })
    }

    func testGlobalCatalogEveryCountryAndRegionPreservesScopeAndCertifiedYears() async throws {
        let root = try JSONSerialization.jsonObject(with: Data(OfficialHolidayCatalogData.json.utf8)) as! [String: Any]
        let profiles = root["countries"] as! [String: [String: Any]]
        XCTAssertEqual(profiles.count, 36)
        for (country, areas) in OfficialHolidayCatalogData.regions {
            let transport = offlineTransport()
            let service = HolidayService(transport: transport)
            for area in [""] + areas.sorted() {
                let query = try HolidayService.Query(country: country,
                    regions: area.isEmpty ? [] : [.init(code: area, name: area)], years: [2026, 2027, 2028], includeSchool: true)
                let result = try await service.fetchResult(query)
                XCTAssertFalse(result.entries.isEmpty, country + area)
                XCTAssertTrue(result.entries.allSatisfy { $0.country == country &&
                    ($0.nationwide || area.isEmpty || $0.regions.contains(area)) && $0.nationwide == $0.regions.isEmpty }, country + area)
                var expected = Set<String>()
                for prefix in ["public", "school"] {
                    let scopes = profiles[country]![prefix + "Coverage"] as! [String: [Int]]
                    for year in scopes[area] ?? [] where [2026, 2027, 2028].contains(year) {
                        expected.insert("\(country)|\(area)|\(prefix)-holiday|\(year)-01-01|\(year)-12-31")
                    }
                }
                XCTAssertEqual(Set(result.coverage.map { "\($0.country)|\($0.region)|\($0.kind)|\($0.start)|\($0.end)" }), expected, country + area)
            }
            XCTAssertTrue(transport.requests.isEmpty)
            if OfficialHolidayCatalogData.exclusiveCountries.contains(country), areas.count > 1 {
                XCTAssertThrowsError(try HolidayService.Query(country: country,
                    regions: areas.sorted().prefix(2).map { .init(code: $0, name: $0) }, years: [2026], includeSchool: true))
            }
        }
    }

    func testGlobalPartialDaysAndInformationalStatusNeverBecomeFullDayLeave() async throws {
        let service = HolidayService(transport: offlineTransport())
        let ukraine = try await service.fetchResult(.init(country: "UA", years: [2026, 2027], includeSchool: true))
        XCTAssertEqual(ukraine.entries.count, 22); XCTAssertTrue(ukraine.coverage.isEmpty)
        XCTAssertTrue(ukraine.entries.allSatisfy { $0.providerType == "Observance" && !$0.comment.isEmpty })
        let queensland = try await service.fetchResult(.init(country: "AU", regions: [.init(code: "AU-QLD", name: "Queensland")],
            years: [2026, 2027], includeSchool: true))
        let evening = queensland.entries.filter { $0.temporalScope == "PartDay" }
        XCTAssertEqual(evening.count, 2); XCTAssertTrue(evening.allSatisfy { $0.comment.contains("18:00") })
        let china = try await service.fetchResult(.init(country: "CN", years: [2026, 2027], includeSchool: true))
        XCTAssertEqual(china.entries.filter { $0.providerType == "Public" }.count, 14)
        for day in ["2026-01-04", "2026-02-14", "2026-02-28", "2026-05-09", "2026-09-20", "2026-10-10",
                    "2027-01-31", "2027-02-14", "2027-05-08", "2027-09-26", "2027-10-09"] {
            XCTAssertFalse(china.entries.contains { $0.providerType == "Public" && $0.start <= day && day <= $0.end }, day)
        }
        let india = try await service.fetchResult(.init(country: "IN", regions: [.init(code: "IN-CG-DL", name: "Central offices")],
            years: [2026, 2027], includeSchool: true))
        XCTAssertTrue(india.entries.contains { $0.start == "2026-05-28" && $0.providerType == "Public" })
        XCTAssertTrue(india.entries.contains { $0.start == "2026-04-14" && $0.providerType == "Public" })
        XCTAssertEqual(india.entries.filter { $0.providerType == "Observance" }.count, 4)
        XCTAssertFalse(india.coverage.contains { $0.start.hasPrefix("2027") })
        let japan = try await service.fetchResult(.init(country: "JP", years: [2028], includeSchool: true))
        XCTAssertFalse(japan.entries.contains { $0.kind == "public-holiday" })
        XCTAssertTrue(japan.entries.contains { $0.providerType == "School" && $0.regions == ["JP-YOKOHAMA-COMPULSORY"] })
        XCTAssertTrue(japan.coverage.isEmpty)
    }

    func testOsloElectionSchoolDayDependsOnSchoolLevel() async throws {
        let service = HolidayService(transport: offlineTransport())
        for (region, closed) in [("NO-OSLO-GR", true), ("NO-OSLO-VGS", false)] {
            let result = try await service.fetchResult(.init(country: "NO", regions: [.init(code: region, name: region)],
                years: [2027], includeSchool: true))
            XCTAssertEqual(result.entries.contains { $0.kind == "school-holiday" && $0.providerType == "School" &&
                $0.start <= "2027-09-13" && "2027-09-13" <= $0.end }, closed)
            XCTAssertFalse(result.coverage.contains { $0.kind == "school-holiday" })
        }
    }

    func testChineseSchoolLevelsKeepDistinctBreaksAndPublicWorkdayStatus() async throws {
        let transport = offlineTransport()
        let service = HolidayService(transport: transport)
        for (region, periods) in [
            ("CN-BJ-COMPULSORY", ["2027-01-18|2027-02-21", "2027-07-06|2027-08-31"]),
            ("CN-BJ-UPPER", ["2027-01-25|2027-02-21", "2027-07-13|2027-08-31"]),
            ("CN-SH-SCHOOLS", ["2027-01-23|2027-02-21", "2027-07-01|2027-08-31"])
        ] {
            let result = try await service.fetchResult(.init(country: "CN", regions: [.init(code: region, name: region)],
                years: [2026, 2027], includeSchool: true))
            let school = result.entries.filter { $0.providerType == "School" }
            XCTAssertEqual(school.map { "\($0.start)|\($0.end)" }, periods, region)
            XCTAssertTrue(school.allSatisfy { !$0.nationwide && $0.regions == [region] && $0.selectedRegions == [region] })
            XCTAssertEqual(result.entries.filter { $0.providerType == "Public" }.count, 14)
            XCTAssertTrue(school.contains { $0.start <= "2027-01-31" && "2027-01-31" <= $0.end })
            XCTAssertFalse(result.entries.contains { $0.providerType == "Public" && $0.start <= "2027-01-31" && "2027-01-31" <= $0.end })
            XCTAssertFalse(result.coverage.contains { $0.kind == "school-holiday" })
        }
        XCTAssertTrue(transport.requests.isEmpty)
    }

    func testKVSRegionalSchoolCalendarsDoNotInheritCentralOfficeHolidays() async throws {
        let transport = offlineTransport()
        let service = HolidayService(transport: transport)
        for (region, periods) in [
            ("IN-KVS-CHENNAI", ["2026-05-03|2026-06-20", "2026-10-15|2026-10-24", "2026-12-23|2027-01-02"]),
            ("IN-KVS-ERNAKULAM", ["2026-04-09|2026-05-28", "2026-10-15|2026-10-24", "2026-12-23|2027-01-01"])
        ] {
            let result = try await service.fetchResult(.init(country: "IN", regions: [.init(code: region, name: region)],
                years: [2026, 2027], includeSchool: true))
            XCTAssertEqual(result.entries.map { "\($0.start)|\($0.end)" }, periods, region)
            XCTAssertTrue(result.entries.allSatisfy { $0.providerType == "School" && !$0.nationwide && $0.regions == [region] })
            XCTAssertTrue(result.coverage.isEmpty)
            let publicOnly = try await service.fetchResult(.init(country: "IN", regions: [.init(code: region, name: region)],
                years: [2026, 2027], includeSchool: false))
            XCTAssertTrue(publicOnly.entries.isEmpty && publicOnly.coverage.isEmpty)
        }
        XCTAssertTrue(transport.requests.isEmpty)
    }

    func testYokohamaSchoolRulesKeepChangedSummerAndPublished2028Periods() async throws {
        let transport = offlineTransport()
        let service = HolidayService(transport: transport)
        let region = HolidayService.Region(code: "JP-YOKOHAMA-COMPULSORY", name: "Yokohama compulsory schools")
        let result = try await service.fetchResult(.init(country: "JP", regions: [region], years: [2026, 2027, 2028], includeSchool: true))
        let school = result.entries.filter { $0.providerType == "School" }
        XCTAssertEqual(school.map { "\($0.start)|\($0.end)" }, [
            "2026-04-01|2026-04-06", "2026-07-21|2026-08-26", "2026-12-26|2027-01-06", "2027-03-26|2027-03-31",
            "2027-04-01|2027-04-06", "2027-07-21|2027-08-31", "2027-12-26|2028-01-06", "2028-03-26|2028-03-31"])
        XCTAssertTrue(school.allSatisfy { !$0.nationwide && $0.regions == [region.code] })
        let published = try await service.fetchResult(.init(country: "JP", regions: [region], years: [2028], includeSchool: true))
        XCTAssertEqual(published.entries.map { "\($0.start)|\($0.end)" }, ["2027-12-26|2028-01-06", "2028-03-26|2028-03-31"])
        XCTAssertTrue(published.entries.allSatisfy { $0.providerType == "School" })
        XCTAssertTrue(published.coverage.isEmpty)
        XCTAssertTrue(transport.requests.isEmpty)
    }

    func testArabicSchoolAuthoritiesAndFutureUAEPeriodsKeepExactLimitedScope() async throws {
        let transport = offlineTransport()
        let service = HolidayService(transport: transport)
        for (country, region, start, end) in [
            ("EG", "EG-MOE-SCHOOLS", "2027-01-23", "2027-02-04"),
            ("JO", "JO-MOE-SCHOOLS", "2027-01-05", "2027-01-23"),
            ("KW", "KW-MOE-SCHOOLS", "2027-01-24", "2027-02-04"),
            ("SY", "SY-MOE-SCHOOLS", "2027-01-13", "2027-01-21"),
            ("SD", "SD-GZ-SCHOOLS", "2027-02-07", "2027-02-13")
        ] {
            let result = try await service.fetchResult(.init(country: country, regions: [.init(code: region, name: region)],
                years: [2027], includeSchool: true))
            let school = result.entries.filter { $0.providerType == "School" }
            XCTAssertEqual(school.map { "\($0.start)|\($0.end)" }, ["\(start)|\(end)"], region)
            XCTAssertTrue(school.allSatisfy { !$0.nationwide && $0.regions == [region] && $0.temporalScope == "FullDay" })
            XCTAssertFalse(result.coverage.contains { $0.kind == "school-holiday" })
        }
        let published = try await service.fetchResult(.init(country: "AE", regions: [.init(code: "AE-MOE", name: "Ministry schools")],
            years: [2027, 2028, 2029], includeSchool: true))
        let periods = Set(published.entries.filter { $0.providerType == "School" }.map { "\($0.start)|\($0.end)" })
        XCTAssertTrue(Set(["2027-10-11|2027-10-17", "2027-12-13|2028-01-02", "2028-03-27|2028-04-02",
            "2028-10-16|2028-10-22", "2028-12-11|2029-01-01", "2029-03-29|2029-04-01"]).isSubset(of: periods))
        XCTAssertFalse(published.coverage.contains { $0.kind == "school-holiday" })
        let future = try await service.fetchResult(.init(country: "AE", regions: [.init(code: "AE-MOE", name: "Ministry schools")],
            years: [2029], includeSchool: true))
        XCTAssertEqual(future.entries.map { "\($0.start)|\($0.end)" }, ["2028-12-11|2029-01-01", "2029-03-29|2029-04-01"])
        XCTAssertTrue(future.entries.allSatisfy { $0.providerType == "School" && $0.regions == ["AE-MOE"] })
        XCTAssertTrue(future.coverage.isEmpty)
        XCTAssertTrue(transport.requests.isEmpty)
    }

    func testRegionalProviderOriginalResponsesKeepExactCodesDatesAndSourceGeography() async throws {
        for (country, region, start, end) in [
            ("IT", "IT-TR-BZ", "2026-02-14", "2026-02-22"), ("IT", "IT-TR-TN", "2026-02-16", "2026-02-18"),
            ("IT", "IT-TO", "2026-04-02", "2026-04-07"), ("IT", "IT-TO-FI", "2026-04-02", "2026-04-07"),
            ("ES", "ES-MD", "2026-03-28", "2026-04-05"), ("ES", "ES-CT", "2026-03-28", "2026-04-06"),
            ("ES", "ES-AN-SE", "2026-03-30", "2026-04-05"), ("PT", "PT-LI-LI", "2026-03-30", "2026-04-10"),
            ("PT", "PT-PO-PO", "2026-03-30", "2026-04-10"), ("RO", "RO-BU", "2026-02-16", "2026-02-20"),
            ("RO", "RO-CJ", "2026-02-09", "2026-02-13"), ("SI", "SI-ZR", "2026-02-16", "2026-02-20"),
            ("SI", "SI-VR", "2026-02-23", "2026-02-27"), ("SI", "SI-VR-SA-LU", "2026-02-23", "2026-02-27"),
            ("SK", "SK-BL", "2026-02-16", "2026-02-20"), ("SK", "SK-KI", "2026-03-02", "2026-03-06")
        ] {
            let transport = Transport { request in
                let fields = Dictionary(uniqueKeysWithValues: URLComponents(url: request.url, resolvingAgainstBaseURL: false)!
                    .queryItems!.map { ($0.name, $0.value ?? "") })
                XCTAssertEqual(request.url.scheme, "https"); XCTAssertEqual(request.url.host, "openholidaysapi.org")
                XCTAssertEqual(fields, ["countryIsoCode": country, "subdivisionCode": region, "languageIsoCode": "EN",
                    "validFrom": "2026-01-01", "validTo": "2026-12-31"])
                XCTAssertTrue(["/PublicHolidays", "/SchoolHolidays"].contains(request.url.path))
                return BoundedHTTPResponse(status: 200, body: try self.providerFixture(region, String(request.url.path.dropFirst())))
            }
            let result = try await HolidayService(transport: transport).fetchResult(.init(country: country,
                regions: [.init(code: region, name: region)], years: [2026], includeSchool: true, language: "EN"))
            XCTAssertEqual(transport.requests.map { $0.url.path }, ["/PublicHolidays", "/SchoolHolidays"])
            XCTAssertTrue(result.entries.contains { $0.providerType == "School" && $0.start == start && $0.end == end }, region)
            XCTAssertTrue(result.entries.allSatisfy { $0.country == country && $0.selectedRegions == [region] })
            for endpoint in ["PublicHolidays", "SchoolHolidays"] {
                let originals = try JSONSerialization.jsonObject(with: providerFixture(region, endpoint)) as! [[String: Any]]
                for original in originals {
                    let name = try XCTUnwrap((original["name"] as? [[String: String]])?.first { $0["language"] == "EN" }?["text"])
                    let comment = (original["comment"] as? [[String: String]])?.first { $0["language"] == "EN" }?["text"] ?? ""
                    let matching = result.entries.filter { $0.start == original["startDate"] as? String &&
                        $0.end == original["endDate"] as? String && $0.name == name &&
                        $0.providerType == original["type"] as? String && $0.comment == comment }
                    XCTAssertEqual(matching.count, 1, region + " " + name)
                    let entry = try XCTUnwrap(matching.first)
                    XCTAssertEqual(entry.nationwide, original["nationwide"] as? Bool)
                    XCTAssertEqual(entry.temporalScope, original["temporalScope"] as? String)
                    XCTAssertEqual(entry.regions, (original["subdivisions"] as? [[String: String]] ?? []).compactMap { $0["code"] }.sorted())
                }
            }
            XCTAssertEqual(Set(result.coverage.map { $0.kind }), Set(["public-holiday", "school-holiday"]))
            XCTAssertEqual(result.coverage.count, 2)
            XCTAssertTrue(result.coverage.allSatisfy { $0.country == country && $0.region == region &&
                $0.start == "2026-01-01" && $0.end == "2026-12-31" })
        }
    }

    func testForeignAndUnreviewedRegionalProviderCodesFailBeforeHTTP() throws {
        for (country, invalid) in [("IT", "IT-32"), ("ES", "ES-M"), ("PT", "PT-11"),
                                   ("RO", "RO-B"), ("SI", "SI-061"), ("SK", "SK-BL-UNREVIEWED")] {
            for region in [invalid, "DE-BY"] {
                XCTAssertThrowsError(try HolidayService.Query(country: country,
                    regions: [.init(code: region, name: region)], years: [2026], includeSchool: true), country + region)
            }
        }
    }

    func testProviderSchoolCohortsOptionalDaysAndEndMarkersAreNotPromoted() async throws {
        func result(_ country: String, _ region: String) async throws -> HolidayService.Result {
            let transport = Transport { request in
                BoundedHTTPResponse(status: 200, body: try self.providerFixture(region, String(request.url.path.dropFirst())))
            }
            return try await HolidayService(transport: transport).fetchResult(.init(country: country,
                regions: [.init(code: region, name: region)], years: [2026], includeSchool: true, language: "EN"))
        }
        let portugal = try await result("PT", "PT-LI-LI")
        XCTAssertEqual(portugal.entries.filter { $0.providerType == "School" && $0.end == "2026-09-10" }
            .map { "\($0.start)|\($0.comment)" }, ["2026-06-06|9th, 11th and 12th grades",
                "2026-06-13|5th, 6th, 7th, 8th and 10th grades", "2026-07-01|Pre-school education and 1st, 2nd, 3rd and 4th grades"])
        XCTAssertTrue(portugal.entries.contains { $0.providerType == "Optional" && $0.start == "2026-06-13" && $0.regions.contains("PT-LI-LI") })
        XCTAssertFalse(portugal.entries.contains { $0.providerType == "Public" && $0.start <= "2026-06-13" && "2026-06-13" <= $0.end })
        for (region, day) in [("IT-TR-BZ", "2026-06-16"), ("IT-TR-TN", "2026-06-10")] {
            let italy = try await result("IT", region)
            XCTAssertTrue(italy.entries.contains { $0.providerType == "EndOfLessons" && $0.start == day && $0.end == day })
            XCTAssertFalse(italy.entries.contains { $0.providerType == "School" && $0.start <= day && day <= $0.end })
        }
    }

    private final class Transport: BoundedHTTPTransport {
        var requests: [BoundedHTTPRequest] = []
        let handler: (BoundedHTTPRequest) throws -> BoundedHTTPResponse
        init(_ handler: @escaping (BoundedHTTPRequest) throws -> BoundedHTTPResponse) { self.handler = handler }
        func send(_ request: BoundedHTTPRequest) async throws -> BoundedHTTPResponse {
            requests.append(request); return try handler(request)
        }
    }
    private func body(_ objects: [[String: Any]]) throws -> Data { try JSONSerialization.data(withJSONObject: objects) }
    private func offlineTransport() -> Transport {
        Transport { _ in throw BetaError("Official calendar unexpectedly attempted HTTP.") }
    }
    private func providerFixture(_ region: String, _ endpoint: String) throws -> Data {
        var starts = [URL(fileURLWithPath: #filePath).deletingLastPathComponent(),
                      URL(fileURLWithPath: FileManager.default.currentDirectoryPath)]
        if let workspace = ProcessInfo.processInfo.environment["GITHUB_WORKSPACE"] { starts.append(URL(fileURLWithPath: workspace)) }
        for start in starts {
            var directory = start.standardizedFileURL
            while true {
                let file = directory.appendingPathComponent("contracts/fixtures/holiday-provider-regions-2026-11-30/\(region)-\(endpoint)-2026.json")
                if FileManager.default.fileExists(atPath: file.path) { return try Data(contentsOf: file) }
                let parent = directory.deletingLastPathComponent()
                if parent.path == directory.path { break }
                directory = parent
            }
        }
        throw BetaError("Missing archived regional provider fixture: \(region) \(endpoint)")
    }
    func testOfficialCountryCalendarsDispatchWithoutHTTPAndCertifyOnlySupportedScopes() async throws {
        for country in ["US", "GB", "RU", "TR"] {
            let transport = offlineTransport()
            let query = try HolidayService.Query(country: country, years: [2026], includeSchool: true)
            let result = try await HolidayService(transport: transport).fetchResult(query)
            XCTAssertFalse(result.entries.isEmpty, country)
            XCTAssertTrue(transport.requests.isEmpty, country)
            XCTAssertTrue(result.entries.allSatisfy { $0.country == country }, country)
            XCTAssertFalse(result.coverage.contains { $0.kind == "school-holiday" }, country)
            if ["US", "GB"].contains(country) {
                XCTAssertTrue(result.coverage.isEmpty, country)
                XCTAssertTrue(result.entries.allSatisfy { !$0.nationwide && !$0.regions.isEmpty && $0.selectedRegions.isEmpty }, country)
            } else {
                XCTAssertEqual(result.coverage.count, 1, country)
                XCTAssertEqual(result.coverage.first?.region, "", country)
            }
        }
    }
    func testOfficialUSFederalCalendarPreservesObservedDatesAndEmploymentScope() async throws {
        let transport = offlineTransport()
        let query = try HolidayService.Query(country: "US", regions: [.init(code: "US-FED", name: "Federal employees")],
            years: [2026, 2027], includeSchool: true)
        let result = try await HolidayService(transport: transport).fetchResult(query)
        let observed = try XCTUnwrap(result.entries.first { $0.start == "2026-07-03" })
        XCTAssertEqual(observed.name, "Independence Day")
        XCTAssertTrue(observed.comment.contains("2026-07-04"))
        XCTAssertFalse(observed.nationwide)
        XCTAssertEqual(observed.selectedRegions, ["US-FED"])
        XCTAssertFalse(result.entries.contains { $0.start == "2026-07-04" })
        XCTAssertTrue(result.entries.contains { $0.start == "2027-12-31" && $0.name.contains("New Year") })
        XCTAssertTrue(result.entries.allSatisfy { $0.kind == "public-holiday" && $0.regions == ["US-FED"] })
        XCTAssertEqual(result.coverage.map { [$0.region, $0.kind, $0.start] },
            [["US-FED", "public-holiday", "2026-01-01"], ["US-FED", "public-holiday", "2027-01-01"]])
        XCTAssertTrue(transport.requests.isEmpty)
    }
    func testOfficialBritishNationSelectionRejectsCombinedScopesAndKeepsExactRegions() async throws {
        let transport = offlineTransport()
        let service = HolidayService(transport: transport)
        func query(_ regions: [HolidayService.Region]) throws -> HolidayService.Query {
            try HolidayService.Query(country: "GB", regions: regions, years: [2026], includeSchool: true)
        }
        let england = try await service.fetchResult(query([.init(code: "GB-ENG", name: "England")]))
        let scotland = try await service.fetchResult(query([.init(code: "GB-SCT", name: "Scotland")]))
        XCTAssertFalse(england.entries.contains { $0.start == "2026-01-02" })
        XCTAssertTrue(scotland.entries.contains { $0.start == "2026-01-02" })
        XCTAssertTrue(england.entries.contains { $0.start == "2026-04-06" })
        XCTAssertFalse(scotland.entries.contains { $0.start == "2026-04-06" })
        XCTAssertTrue(scotland.entries.contains { $0.start == "2026-08-03" })
        XCTAssertFalse(england.entries.contains { $0.start == "2026-08-03" })
        XCTAssertTrue(england.entries.allSatisfy { $0.selectedRegions == ["GB-ENG"] && $0.regions.contains("GB-ENG") })
        for (code, label) in [("GB-ENG", "England"), ("GB-WLS", "Wales"), ("GB-SCT", "Scotland"), ("GB-NIR", "Northern Ireland")] {
            let nation = try await service.fetchResult(query([.init(code: code, name: label)]))
            let january = try XCTUnwrap(nation.entries.first { $0.start == "2026-01-01" && $0.providerType == "Public" })
            XCTAssertEqual(january.name, "New Year’s Day")
            XCTAssertEqual(january.selectedRegions, [code]); XCTAssertEqual(january.regionLabel, label)
            XCTAssertTrue(january.regions.contains(code)); XCTAssertFalse(january.nationwide)
            XCTAssertEqual(nation.coverage.count, 1)
            XCTAssertTrue(nation.coverage.allSatisfy { $0.region == code && $0.kind == "public-holiday" })
        }
        XCTAssertThrowsError(try query([.init(code: "GB-ENG", name: "England"), .init(code: "GB-WLS", name: "Wales"),
            .init(code: "GB-SCT", name: "Scotland"), .init(code: "GB-NIR", name: "Northern Ireland")]))
        for code in ["GB-ENG-LEEDS-LA", "GB-WLS-CARDIFF", "GB-SCT-EDINBURGH", "GB-NIR-COMMON"] {
            let school = try await service.fetchResult(query([.init(code: code, name: code)]))
            XCTAssertTrue(school.entries.contains { $0.providerType == "Public" && $0.start == "2026-01-01" && $0.regions.contains(code) })
            XCTAssertTrue(school.entries.contains { $0.providerType == "School" && $0.regions.contains(code) })
            XCTAssertTrue(school.coverage.isEmpty, "School authority must not inherit a whole-year replacement scope: " + code)
        }
        XCTAssertTrue(transport.requests.isEmpty)
    }
    func testOfficialRussianStatutoryAndTransferredDaysExcludeWorkingSaturday() async throws {
        let transport = offlineTransport()
        let query = try HolidayService.Query(country: "RU", years: [2026, 2027], includeSchool: true, language: "ru-RU")
        let result = try await HolidayService(transport: transport).fetchResult(query)
        XCTAssertEqual(result.entries.filter { $0.start.hasPrefix("2026") }.count, 18)
        XCTAssertEqual(result.entries.filter { $0.start.hasPrefix("2027") }.count, 20)
        for date in ["2026-01-08", "2026-01-09", "2026-03-09", "2026-05-11", "2026-12-31",
                     "2027-01-08", "2027-02-22", "2027-05-03", "2027-05-10", "2027-06-14", "2027-11-05", "2027-12-31"] {
            XCTAssertTrue(result.entries.contains { $0.start == date }, date)
        }
        XCTAssertEqual(result.entries.first { $0.start == "2026-01-08" }?.name, "Новогодние каникулы")
        XCTAssertFalse(result.entries.contains { $0.start == "2027-02-20" })
        XCTAssertTrue(result.entries.allSatisfy { $0.nationwide && $0.regions.isEmpty && $0.kind == "public-holiday" })
        XCTAssertEqual(result.coverage.count, 2)
        XCTAssertTrue(transport.requests.isEmpty)
    }
    func testOfficialTurkishHalfDaysReligiousDatesAndPartialSchoolData() async throws {
        let transport = offlineTransport()
        let query = try HolidayService.Query(country: "TR", years: [2026, 2027], includeSchool: true, language: "tr_TR.UTF-8")
        XCTAssertEqual(query.language, "EN") // OpenHolidays still has no TR translation.
        XCTAssertEqual(query.displayLanguage, "TR")
        let result = try await HolidayService(transport: transport).fetchResult(query)
        let publicRows = result.entries.filter { $0.kind == "public-holiday" }
        XCTAssertEqual(publicRows.count, 34)
        XCTAssertEqual(publicRows.filter { $0.temporalScope == "HalfDay" }.map { $0.start },
            ["2026-03-19", "2026-05-26", "2026-10-28", "2027-03-08", "2027-05-15", "2027-10-28"])
        XCTAssertTrue(publicRows.filter { $0.temporalScope == "HalfDay" }.allSatisfy {
            $0.providerType == "Public" && $0.comment.contains("13.00") && $0.organizerValue["temporalScope"] as? String == "HalfDay"
        })
        XCTAssertEqual(publicRows.first { $0.start == "2027-03-09" }?.name, "Ramazan Bayramı (1. gün)")
        XCTAssertEqual(publicRows.filter { $0.start == "2027-05-19" }.count, 2)
        let summer = try XCTUnwrap(result.entries.first { $0.start == "2026-06-27" })
        XCTAssertEqual(summer.end, "2026-09-06")
        XCTAssertEqual(summer.providerType, "School")
        XCTAssertEqual(result.entries.first { $0.start == "2027-06-25" }?.providerType, "EndOfLessons")
        XCTAssertFalse(result.entries.contains { $0.kind == "school-holiday" && $0.providerType == "School" && $0.start > "2027-03-12" })
        XCTAssertEqual(result.coverage.count, 2)
        XCTAssertTrue(result.coverage.allSatisfy { $0.kind == "public-holiday" })
        let publicOnly = try await HolidayService(transport: transport).fetchResult(
            HolidayService.Query(country: "TR", years: [2027], includeSchool: false, language: "ja-JP"))
        XCTAssertEqual(publicOnly.entries.count, 17)
        XCTAssertEqual(publicOnly.entries.first { $0.start == "2027-03-09" }?.name, "Ramadan Feast (day 1)")
        XCTAssertTrue(transport.requests.isEmpty)
    }
    func testOfficialUnpublishedYearsStayEmptyWithoutHTTPOrReplacementScopes() async throws {
        for country in ["US", "GB", "RU", "TR"] {
            let transport = offlineTransport()
            let regions: [HolidayService.Region] = country == "US" ? [.init(code: "US-FED", name: "Federal employees")] :
                country == "GB" ? [.init(code: "GB-ENG", name: "England")] : []
            let missing = try await HolidayService(transport: transport).fetchResult(
                HolidayService.Query(country: country, regions: regions, years: [2029], includeSchool: true))
            XCTAssertTrue(missing.entries.isEmpty, country)
            XCTAssertTrue(missing.coverage.isEmpty, country)
            let mixed = try await HolidayService(transport: transport).fetchResult(
                HolidayService.Query(country: country, regions: regions, years: [2026, 2029], includeSchool: true))
            XCTAssertFalse(mixed.entries.isEmpty, country)
            XCTAssertTrue(mixed.entries.allSatisfy { $0.start.hasPrefix("2026") }, country)
            XCTAssertEqual(mixed.coverage.count, 1, country)
            XCTAssertEqual(mixed.coverage.first?.start, "2026-01-01", country)
            XCTAssertTrue(transport.requests.isEmpty, country)
        }
    }
    func testOfficialRegionsRejectUnsupportedAndForeignCodes() {
        for (country, invalid) in [("US", "US-CA"), ("US", "GB-ENG"), ("GB", "GB-UK"),
                                   ("GB", "GB-ENG-LOCAL"), ("RU", "RU-MOW"), ("TR", "TR-34")] {
            XCTAssertThrowsError(try HolidayService.Query(country: country, regions: [.init(code: invalid, name: "Unverified")],
                years: [2026], includeSchool: false), country + " " + invalid)
        }
    }
    func testNativeHolidayCommandContract() throws {
        XCTAssertNoThrow(try Request(#"{"cmd":"feiertage","land":"DE","region":"DE-BE","regionen":[],"jahre":[2026,2027],"ferien":true,"regionErforderlich":true}"#))
        XCTAssertThrowsError(try Request(#"{"cmd":"feiertage","land":"DE","jahre":[true]}"#))
        XCTAssertThrowsError(try Request(#"{"cmd":"feiertage","land":"DE","jahre":[2026.5]}"#))
        XCTAssertThrowsError(try Request(#"{"cmd":"feiertage","land":"DE","jahre":[2026],"url":"https://example.invalid"}"#))
    }
    func testPublicAndSchoolScopeLanguageAndInclusiveDates() async throws {
        let transport = Transport { request in
            let school = request.url.path == "/SchoolHolidays"
            let row: [String: Any] = ["startDate": "2028-02-29", "endDate": school ? "2028-03-04" : "2028-02-29",
                "name": [["language": "EN", "text": "Spring"], ["language": "DE", "text": "Frühling"]],
                "nationwide": !school, "subdivisions": school ? [["code": "DE-BE"]] : []]
            return BoundedHTTPResponse(status: 200, body: try self.body([row]))
        }
        let query = try HolidayService.Query(country: "de", regions: [.init(code: "DE-BE", name: "Berlin")],
            years: [2028], includeSchool: true, regionRequired: true, language: "de-DE")
        let rows = try await HolidayService(transport: transport).fetch(query)
        XCTAssertEqual(rows.count, 2)
        XCTAssertEqual(rows.first(where: { $0.kind == "school-holiday" })?.end, "2028-03-04")
        XCTAssertTrue(rows.allSatisfy { $0.name == "Frühling" && $0.country == "DE" })
        XCTAssertEqual(rows.first(where: { $0.kind == "school-holiday" })?.regions, ["DE-BE"])
        for request in transport.requests {
            XCTAssertEqual(request.url.scheme, "https"); XCTAssertEqual(request.url.host, "openholidaysapi.org")
            XCTAssertNil(request.headers["Authorization"])
            XCTAssertLessThanOrEqual(request.timeout, 20)
            let fields = URLComponents(url: request.url, resolvingAgainstBaseURL: false)!.queryItems!
            XCTAssertEqual(fields.first(where: { $0.name == "validFrom" })?.value, "2028-01-01")
            XCTAssertEqual(fields.first(where: { $0.name == "subdivisionCode" })?.value, "DE-BE")
        }
    }
    func testAllRegionDuplicatesMergeWithoutLosingScopes() async throws {
        let transport = Transport { request in
            let code = URLComponents(url: request.url, resolvingAgainstBaseURL: false)!.queryItems!
                .first(where: { $0.name == "subdivisionCode" })!.value!
            return BoundedHTTPResponse(status: 200, body: try self.body([
                ["startDate": "2026-12-25", "name": [["language": "EN", "text": "Christmas"]],
                 "nationwide": false, "subdivisions": [["code": code]]]
            ]))
        }
        let query = try HolidayService.Query(country: "DE", regions: [.init(code: "DE-BE", name: "Berlin"),
            .init(code: "DE-BB", name: "Brandenburg")], years: [2026], includeSchool: false)
        let rows = try await HolidayService(transport: transport).fetch(query)
        XCTAssertEqual(rows.count, 1); XCTAssertEqual(rows[0].regions, ["DE-BB", "DE-BE"])
        XCTAssertEqual(rows[0].regionNames, ["Berlin", "Brandenburg"])
    }
    func testRegionFallbackAppliesToEveryGroupedResponse() async throws {
        let transport = Transport { _ in
            BoundedHTTPResponse(status: 200, body: try self.body([
                ["startDate": "2026-10-01", "name": "Shared regional holiday", "nationwide": false]
            ]))
        }
        let query = try HolidayService.Query(country: "DE", regions: [.init(code: "DE-BE", name: "Berlin"),
            .init(code: "DE-BB", name: "Brandenburg")], years: [2026], includeSchool: false, language: "DE")
        let rows = try await HolidayService(transport: transport).fetch(query)
        XCTAssertEqual(rows.count, 1)
        XCTAssertEqual(rows[0].regions, ["DE-BB", "DE-BE"])
        XCTAssertEqual(rows[0].organizerValue["regionName"] as? String, "alle Bundesländer")
    }
    func testCountryScopeDoesNotPretendToSupplyRegionalSchoolHolidays() async throws {
        let transport = Transport { _ in BoundedHTTPResponse(status: 200, body: Data("[]".utf8)) }
        let query = try HolidayService.Query(country: "CH", years: [2026], includeSchool: true, regionRequired: true)
        XCTAssertFalse(query.includeSchool)
        let rows = try await HolidayService(transport: transport).fetch(query)
        XCTAssertTrue(rows.isEmpty); XCTAssertEqual(transport.requests.count, 1)
        XCTAssertEqual(transport.requests[0].url.path, "/PublicHolidays")
    }
    func testSuccessfulNonemptyResponsesCertifyOnlyActualRequestedScopes() async throws {
        let transport = Transport { request in
            let start = URLComponents(url: request.url, resolvingAgainstBaseURL: false)!.queryItems!
                .first { $0.name == "validFrom" }!.value!
            return BoundedHTTPResponse(status: 200, body: try self.body([
                ["startDate": start, "endDate": start, "name": "Fixture", "nationwide": true, "subdivisions": []]
            ]))
        }
        let query = try HolidayService.Query(country: "DE", regions: [.init(code: "DE-BE", name: "Berlin"),
            .init(code: "DE-BB", name: "Brandenburg")], years: [2028, 2027], includeSchool: true, regionRequired: true)
        let result = try await HolidayService(transport: transport).fetchResult(query)
        XCTAssertFalse(result.entries.isEmpty); XCTAssertEqual(result.coverage.count, 8)
        let expected = transport.requests.map { request -> [String] in
            let fields = Dictionary(uniqueKeysWithValues: URLComponents(url: request.url, resolvingAgainstBaseURL: false)!
                .queryItems!.map { ($0.name, $0.value ?? "") })
            return [fields["countryIsoCode"]!, fields["subdivisionCode"]!,
                    request.url.path == "/SchoolHolidays" ? "school-holiday" : "public-holiday",
                    fields["validFrom"]!, fields["validTo"]!]
        }
        XCTAssertEqual(result.coverage.map { [$0.country, $0.region, $0.kind, $0.start, $0.end] }, expected)
        XCTAssertEqual(result.coverage.map { value in
            ["country", "region", "art", "von", "bis"].map { value.organizerValue[$0] as! String }
        }, expected)
    }
    func testEmptyPublicAndSchoolResponsesNeverCertifyCacheReplacement() async throws {
        for country in ["ES", "FR", "DE", "AT", "CH", "CZ"] {
            let transport = Transport { _ in BoundedHTTPResponse(status: 200, body: Data("[]".utf8)) }
            let query = try HolidayService.Query(country: country, years: [2027], includeSchool: true)
            let result = try await HolidayService(transport: transport).fetchResult(query)
            XCTAssertTrue(result.entries.isEmpty, country)
            XCTAssertTrue(result.coverage.isEmpty, country)
            XCTAssertEqual(transport.requests.count, country == "CZ" ? 1 : 2, country)
            if country == "CZ" { XCTAssertEqual(result.sources.map { $0.status }, ["unavailable"]) }
        }
        for emptyEndpoint in ["/PublicHolidays", "/SchoolHolidays"] {
            let transport = Transport { request in
                if request.url.path == emptyEndpoint { return BoundedHTTPResponse(status: 200, body: Data("[]".utf8)) }
                return BoundedHTTPResponse(status: 200, body: try self.body([
                    ["startDate": "2027-01-01", "endDate": "2027-01-01", "name": "Available entry",
                     "nationwide": true, "subdivisions": []]
                ]))
            }
            let result = try await HolidayService(transport: transport).fetchResult(
                HolidayService.Query(country: "ES", years: [2027], includeSchool: true))
            let remaining = emptyEndpoint == "/PublicHolidays" ? "school-holiday" : "public-holiday"
            XCTAssertEqual(result.entries.map { $0.kind }, [remaining])
            XCTAssertEqual(result.coverage.map { $0.kind }, [remaining])
        }
    }
    func testSchoolOptOutAndMissingRegionNeverCertifySchoolScopes() async throws {
        for query in [try HolidayService.Query(country: "DE", regions: [.init(code: "DE-BE", name: "Berlin")],
                         years: [2028], includeSchool: false),
                      try HolidayService.Query(country: "CH", years: [2028], includeSchool: true, regionRequired: true)] {
            let result = try await HolidayService(transport: Transport { _ in
                BoundedHTTPResponse(status: 200, body: try self.body([
                    ["startDate": "2028-02-29", "endDate": "2028-02-29", "name": "Public fixture",
                     "nationwide": true, "subdivisions": []]
                ]))
            }).fetchResult(query)
            XCTAssertEqual(result.coverage.count, 1)
            XCTAssertEqual(result.coverage[0].kind, "public-holiday")
            XCTAssertEqual(result.coverage[0].region, query.regions.first?.code ?? "")
        }
    }
    func testToleratedMalformedMetadataNeverCertifiesReplacement() async throws {
        let query = try HolidayService.Query(country: "DE", regions: [.init(code: "DE-BE", name: "Berlin")],
            years: [2028], includeSchool: false)
        let malformed: [[String: Any]] = [["nationwide": "true"], ["subdivisions": "DE-BE"],
                                          ["endDate": 123], ["endDate": NSNull()], ["nationwide": NSNull()],
                                          ["subdivisions": NSNull()], ["name": [["language": "EN", "text": "Fixture"], [:]]]]
        for extra in malformed {
            var row: [String: Any] = ["startDate": "2028-02-29", "endDate": "2028-02-29", "nationwide": false, "name": "Fixture"]
            row.merge(extra) { _, new in new }
            let result = try await HolidayService(transport: Transport { _ in
                BoundedHTTPResponse(status: 200, body: try self.body([row]))
            }).fetchResult(query)
            XCTAssertEqual(result.entries.count, 1)
            XCTAssertTrue(result.coverage.isEmpty)
        }
        for missing in ["endDate", "nationwide"] {
            var row: [String: Any] = ["startDate": "2028-02-29", "endDate": "2028-02-29", "nationwide": false, "name": "Fixture"]
            row.removeValue(forKey: missing)
            let result = try await HolidayService(transport: Transport { _ in
                BoundedHTTPResponse(status: 200, body: try self.body([row]))
            }).fetchResult(query)
            XCTAssertEqual(result.entries.count, 1); XCTAssertTrue(result.coverage.isEmpty)
        }
    }
    func testUnrelatedYearsOrRegionsCannotCertifyTheRequestedScope() async throws {
        let query = try HolidayService.Query(country: "DE", regions: [.init(code: "DE-BE", name: "Berlin")],
            years: [2028], includeSchool: false)
        let mismatches: [[String: Any]] = [["startDate": "2027-12-25", "endDate": "2027-12-25", "nationwide": false, "name": "Fixture"],
            ["startDate": "2028-02-29", "endDate": "2028-02-29", "nationwide": false, "name": "Fixture", "subdivisions": [["code": "AT-9"]]],
            ["startDate": "2028-02-29", "endDate": "2028-02-29", "nationwide": false, "name": "Fixture", "subdivisions": [["code": "DE-BY"]]]]
        for row in mismatches {
            let result = try await HolidayService(transport: Transport { _ in
                BoundedHTTPResponse(status: 200, body: try self.body([row]))
            }).fetchResult(query)
            XCTAssertEqual(result.entries.count, 1); XCTAssertTrue(result.coverage.isEmpty)
        }
        for code in ["DE-BE-TEST", "BE"] {
            let matching = try await HolidayService(transport: Transport { _ in
                BoundedHTTPResponse(status: 200, body: try self.body([
                    ["startDate": "2028-02-29", "endDate": "2028-02-29", "nationwide": false, "name": "Fixture", "subdivisions": [["code": code]]]
                ]))
            }).fetchResult(query)
            XCTAssertEqual(matching.coverage.map { $0.region }, ["DE-BE"])
        }
        let unknown = try await HolidayService(transport: Transport { _ in
            BoundedHTTPResponse(status: 200, body: try self.body([
                ["startDate": "2028-02-29", "endDate": "2028-02-29", "nationwide": false, "name": "Fixture"]
            ]))
        }).fetchResult(try HolidayService.Query(country: "DE", years: [2028], includeSchool: false))
        XCTAssertEqual(unknown.entries.count, 1); XCTAssertTrue(unknown.coverage.isEmpty)
    }
    func testLaterFailedRequestPublishesNoPartialCoverage() async throws {
        let query = try HolidayService.Query(country: "DE", years: [2028], includeSchool: true)
        let transport = Transport { request in
            BoundedHTTPResponse(status: request.url.path == "/SchoolHolidays" ? 503 : 200, body: Data("[]".utf8))
        }
        do {
            _ = try await HolidayService(transport: transport).fetchResult(query)
            XCTFail("A failed school request must not publish public-only cache authority")
        } catch { }
        let result = try await HolidayService(transport: Transport { _ in
            BoundedHTTPResponse(status: 200, body: Data("[]".utf8))
        }).fetchResult(try HolidayService.Query(country: "DE", years: [2029], includeSchool: false))
        XCTAssertTrue(result.coverage.isEmpty)
        XCTAssertTrue(result.entries.isEmpty)
    }
    func testInvalidSelectionAndMalformedResponsesReject() async throws {
        XCTAssertThrowsError(try HolidayService.Query(country: "DE/../", years: [2026], includeSchool: false))
        XCTAssertThrowsError(try HolidayService.Query(country: "DE", years: [2025, 2026, 2027, 2028], includeSchool: false))
        XCTAssertThrowsError(try HolidayService.Query(country: "DE", years: [0], includeSchool: false))
        let query = try HolidayService.Query(country: "DE", years: [2026], includeSchool: false)
        for response in [BoundedHTTPResponse(status: 302, headers: ["Location": "https://example.invalid"]),
                         BoundedHTTPResponse(status: 503),
                         BoundedHTTPResponse(status: 200, body: Data("not-json".utf8)),
                         BoundedHTTPResponse(status: 200, body: try body([["startDate": "2026-02-30", "name": "invalid"]]))] {
            do { _ = try await HolidayService(transport: Transport { _ in response }).fetch(query)
                XCTFail("Invalid provider data must not replace the existing holiday cache")
            } catch { /* Native caller reports failure; no partial Entry array exists. */ }
        }
    }
    func testAustrianProviderIdentifiersRoundTripAllNineRegions() async throws {
        // Refs #856: pairs from the actual OpenHolidays AT Subdivisions response.
        let pairs = [("AT-1", "AT-BL"), ("AT-2", "AT-KÄ"), ("AT-3", "AT-NÖ"),
                     ("AT-4", "AT-OÖ"), ("AT-5", "AT-SB"), ("AT-6", "AT-SM"),
                     ("AT-7", "AT-TI"), ("AT-8", "AT-VA"), ("AT-9", "AT-WI")]
        let encoded = ["AT-KÄ": "AT-K%C3%84", "AT-NÖ": "AT-N%C3%96", "AT-OÖ": "AT-O%C3%96"]
        for (iso, provider) in pairs {
            let transport = Transport { request in
                let fields = URLComponents(url: request.url, resolvingAgainstBaseURL: false)!.queryItems!
                XCTAssertEqual(fields.first(where: { $0.name == "subdivisionCode" })?.value, provider, iso)
                if let escaped = encoded[provider] {
                    XCTAssertTrue(request.url.absoluteString.contains("subdivisionCode=" + escaped), iso)
                }
                return BoundedHTTPResponse(status: 200, body: try self.body([
                    ["startDate": "2026-02-02", "endDate": "2026-02-08", "name": "Regional period",
                     "nationwide": false, "subdivisions": [["code": provider]]]
                ]))
            }
            let query = try HolidayService.Query(country: "AT", regions: [.init(code: iso, name: iso)],
                years: [2026], includeSchool: true, regionRequired: true)
            do {
                let result = try await HolidayService(transport: transport).fetchResult(query)
                XCTAssertEqual(result.entries.count, 2, iso)
                XCTAssertEqual(result.coverage.count, 2, iso)
                XCTAssertEqual(Set(result.coverage.map { $0.kind }), ["public-holiday", "school-holiday"], iso)
                XCTAssertTrue(result.coverage.allSatisfy { $0.country == "AT" && $0.region == iso }, iso)
                XCTAssertTrue(result.entries.allSatisfy { $0.regions == [iso] && $0.selectedRegions == [iso] }, iso)
                XCTAssertTrue(result.entries.allSatisfy {
                    $0.organizerValue["regions"] as? [String] == [iso] && $0.organizerValue["region"] as? String == iso
                }, iso)
            } catch { XCTFail("\(iso) failed instead of normalizing its verified provider code: \(error)") }
            XCTAssertEqual(transport.requests.count, 2, iso)
        }
    }
    func testAustrianGroupedResponseUsesOnlyCanonicalISOScope() async throws {
        let transport = Transport { _ in
            BoundedHTTPResponse(status: 200, body: try self.body([
                ["startDate": "2026-07-04", "endDate": "2026-09-06", "name": "Shared period",
                 "nationwide": false, "subdivisions": [["code": "AT-KÄ"], ["code": "AT-NÖ"],
                    ["code": "AT-OÖ"], ["code": "AT-3"]]]
            ]))
        }
        let query = try HolidayService.Query(country: "AT", regions: [.init(code: "AT-2", name: "Kärnten"),
            .init(code: "AT-3", name: "Niederösterreich"), .init(code: "AT-4", name: "Oberösterreich")],
            years: [2026], includeSchool: false, language: "DE")
        let result = try await HolidayService(transport: transport).fetchResult(query)
        XCTAssertEqual(result.entries.count, 1)
        XCTAssertEqual(result.entries[0].regions, ["AT-2", "AT-3", "AT-4"])
        XCTAssertEqual(result.entries[0].selectedRegions, ["AT-2", "AT-3", "AT-4"])
        XCTAssertEqual(result.entries[0].organizerValue["region"] as? String, "AT-2,AT-3,AT-4")
        XCTAssertEqual(result.entries[0].regionLabel, "alle Bundesländer")
        XCTAssertEqual(result.coverage.map { $0.region }, ["AT-2", "AT-3", "AT-4"])
    }
    func testUnknownAustrianSelectionRejectsBeforeHTTP() throws {
        for code in ["AT-10", "AT-UNKNOWN", "AT-WI", "DE-BE"] {
            XCTAssertThrowsError(try HolidayService.Query(country: "AT", regions: [.init(code: code, name: code)],
                years: [2026], includeSchool: true), code)
        }
        XCTAssertNoThrow(try HolidayService.Query(country: "at", regions: [.init(code: " at-9 ", name: "Wien")],
            years: [2026], includeSchool: true))
    }
    func testUnknownAustrianAndForeignResponseCodesNeverCertifyCoverage() async throws {
        for selected in [[], [HolidayService.Region(code: "AT-9", name: "Wien")]] {
            for code in ["AT-UNKNOWN", "AT-10", "WI", "DE-BE"] {
                for nationwide in [false, true] {
                    let query = try HolidayService.Query(country: "AT", regions: selected,
                        years: [2026], includeSchool: false)
                    let result = try await HolidayService(transport: Transport { _ in
                        BoundedHTTPResponse(status: 200, body: try self.body([
                            ["startDate": "2026-02-02", "endDate": "2026-02-08", "name": "Unknown regional period",
                             "nationwide": nationwide, "subdivisions": [["code": code]]]
                        ]))
                    }).fetchResult(query)
                    XCTAssertEqual(result.entries.count, 1, code)
                    XCTAssertTrue(result.coverage.isEmpty, "\(code), nationwide=\(nationwide), selected=\(selected.count)")
                }
            }
        }
    }
    func testUnknownUnicodeRegionCodesKeepStrictParserFailure() async throws {
        for code in ["AT-ÜNBEKANNT", "AT-WI/../", "DE-Ä"] {
            let query = try HolidayService.Query(country: "AT", regions: [.init(code: "AT-9", name: "Wien")],
                years: [2026], includeSchool: false)
            do {
                _ = try await HolidayService(transport: Transport { _ in
                    BoundedHTTPResponse(status: 200, body: try self.body([
                        ["startDate": "2026-02-02", "endDate": "2026-02-08", "name": "Invalid scope",
                         "nationwide": false, "subdivisions": [["code": code]]]
                    ]))
                }).fetchResult(query)
                XCTFail("An unverified malformed code must still reject: \(code)")
            } catch { }
        }
    }
    func testGermanSwissAndCanonicalAustrianResponseScopesRemainValid() async throws {
        for (country, iso, provider) in [("DE", "DE-BE", "DE-BE"), ("CH", "CH-ZH", "CH-ZH"), ("AT", "AT-9", "AT-WI")] {
            let query = try HolidayService.Query(country: country, regions: [.init(code: iso, name: iso)],
                years: [2026], includeSchool: false)
            let result = try await HolidayService(transport: Transport { request in
                let fields = URLComponents(url: request.url, resolvingAgainstBaseURL: false)!.queryItems!
                XCTAssertEqual(fields.first(where: { $0.name == "subdivisionCode" })?.value, provider)
                return BoundedHTTPResponse(status: 200, body: try self.body([
                    ["startDate": "2026-02-02", "endDate": "2026-02-08", "name": "Canonical period",
                     "nationwide": false, "subdivisions": [["code": iso]]]
                ]))
            }).fetchResult(query)
            XCTAssertEqual(result.entries.first?.regions, [iso])
            XCTAssertEqual(result.coverage.map { $0.region }, [iso])
        }
    }
    // Refs #860: all 20 product locales, independently mapped against the
    // provider's /Languages inventory; country and date scope must not change.
    func testAllProductLanguagesSelectProviderNamesIndependentlyOfCountry() async throws {
        let locales = ["ar": "EN", "be": "BE", "cs": "CS", "da": "EN", "de": "DE", "en": "EN",
                       "es": "ES", "fr": "FR", "hi": "EN", "hsb": "EN", "it": "IT", "ja": "EN",
                       "nb": "EN", "nl": "NL", "pl": "PL", "pt": "PT", "ru": "RU", "tr": "EN",
                       "uk": "EN", "zh_CN": "EN"]
        XCTAssertEqual(locales.count, 20)
        for (locale, expected) in locales {
            let title = expected == "EN" ? "English fallback" : "Selected " + expected
            let transport = Transport { request in
                let school = request.url.path == "/SchoolHolidays"
                var names = [["language": "ZZ", "text": "Unrelated first name"],
                             ["language": "EN", "text": "English fallback"]]
                if expected != "EN" { names.append(["language": expected, "text": title]) }
                return BoundedHTTPResponse(status: 200, body: try self.body([
                    ["startDate": "2028-02-29", "endDate": school ? "2028-03-04" : "2028-02-29",
                     "name": names, "nationwide": true, "subdivisions": []]
                ]))
            }
            let query = try HolidayService.Query(country: "FR", years: [2028], includeSchool: true, language: locale)
            let result = try await HolidayService(transport: transport).fetchResult(query)
            XCTAssertEqual(query.language, expected, locale)
            XCTAssertEqual(transport.requests.count, 2, locale)
            XCTAssertEqual(result.entries.count, 2, locale)
            XCTAssertTrue(result.entries.allSatisfy { $0.name == title && $0.country == "FR" && $0.nationwide }, locale)
            XCTAssertEqual(result.entries.first { $0.kind == "school-holiday" }?.end, "2028-03-04", locale)
            XCTAssertEqual(Set(result.coverage.map { $0.kind }), ["public-holiday", "school-holiday"], locale)
            for request in transport.requests {
                let fields = URLComponents(url: request.url, resolvingAgainstBaseURL: false)!.queryItems!
                XCTAssertEqual(fields.first { $0.name == "languageIsoCode" }?.value, expected, locale)
                XCTAssertEqual(fields.first { $0.name == "countryIsoCode" }?.value, "FR", locale)
                XCTAssertEqual(fields.first { $0.name == "validFrom" }?.value, "2028-01-01", locale)
                XCTAssertEqual(fields.first { $0.name == "validTo" }?.value, "2028-12-31", locale)
            }
        }
    }
    func testLanguageTagVariantsAndUnavailableTranslationsUseSafeFallback() throws {
        let variants = [" fr-FR ": "FR", "pt_BR.UTF-8": "PT", "cs_CZ@latin": "CS", "DE-de": "DE",
                        "ru-RU": "RU", "system": "DE", "SYSTEM": "DE", "hsb-DE": "EN", "nb_NO": "EN",
                        "zh-Hans-CN": "EN", "": "EN", "deutsch": "EN", "fr&countryIsoCode=US": "EN"]
        for (locale, expected) in variants {
            XCTAssertEqual(try HolidayService.Query(country: "CH", years: [2028], includeSchool: false,
                                                   language: locale).language, expected, locale)
        }
    }
    func testNameFallbackPrefersEnglishThenFirstNonemptyAndSkipsBlankPreferredNames() async throws {
        let cases: [([[String: String]], String)] = [
            ([["language": "DE", "text": "Deutsch"], ["language": "EN", "text": "English"]], "English"),
            ([["language": "FR", "text": "  "], ["language": "EN", "text": "English"],
              ["language": "FR", "text": " Français "]], "Français"),
            ([["language": "FR", "text": "  "], ["language": "DE", "text": " Deutsch "]], "Deutsch")
        ]
        for (names, expected) in cases {
            let transport = Transport { _ in
                BoundedHTTPResponse(status: 200, body: try self.body([
                    ["startDate": "2028-02-29", "endDate": "2028-02-29", "name": names,
                     "nationwide": true, "subdivisions": []]
                ]))
            }
            let result = try await HolidayService(transport: transport).fetchResult(
                HolidayService.Query(country: "CH", years: [2028], includeSchool: false, language: "FR"))
            XCTAssertEqual(result.entries.map { $0.name }, [expected])
            XCTAssertEqual(result.coverage.count, 1)
        }
    }
    func testSwissPublicOptionalAndHalfDayRowsRemainSeparateWithLocalizedComments() async throws {
        // Semantic fields from the provider's CH 2026 response; equal names/dates
        // deliberately exercise the previously lossy grouping boundary.
        let transport = Transport { _ in
            BoundedHTTPResponse(status: 200, body: try self.body([
                ["startDate": "2026-01-02", "endDate": "2026-01-02", "name": "Berchtoldstag",
                 "type": "Public", "temporalScope": "FullDay", "nationwide": false, "subdivisions": [["code": "CH-BE"]]],
                ["startDate": "2026-01-02", "endDate": "2026-01-02", "name": "Berchtoldstag",
                 "type": "Optional", "temporalScope": "FullDay", "nationwide": false, "subdivisions": [["code": "CH-ZH"]]],
                ["startDate": "2026-05-01", "endDate": "2026-05-01", "name": "Tag der Arbeit",
                 "type": "Public", "temporalScope": "FullDay", "nationwide": false, "subdivisions": [["code": "CH-ZH"]]],
                ["startDate": "2026-05-01", "endDate": "2026-05-01", "name": "Tag der Arbeit",
                 "type": "Public", "temporalScope": "HalfDay", "nationwide": false, "subdivisions": [["code": "CH-SO-SO"]],
                 "comment": [["language": "FR", "text": "à partir de 12:00"], ["language": "EN", "text": "from 12:00"],
                             ["language": "DE", "text": "ab 12:00 Uhr"]]]
            ]))
        }
        let result = try await HolidayService(transport: transport).fetchResult(
            HolidayService.Query(country: "CH", years: [2026], includeSchool: false, language: "de"))
        XCTAssertEqual(result.entries.count, 4)
        let optional = result.entries.first { $0.providerType == "Optional" }!
        XCTAssertEqual(optional.regions, ["CH-ZH"])
        let half = result.entries.first { $0.temporalScope == "HalfDay" }!
        XCTAssertEqual(half.regions, ["CH-SO-SO"])
        XCTAssertEqual(half.comment, "ab 12:00 Uhr")
        XCTAssertEqual(half.organizerValue["providerType"] as? String, "Public")
        XCTAssertEqual(half.organizerValue["temporalScope"] as? String, "HalfDay")
        XCTAssertEqual(half.organizerValue["comment"] as? String, "ab 12:00 Uhr")
        XCTAssertEqual(result.coverage.count, 1)
    }
    func testLuxembourgBankHolidayAndSchoolBoundaryTypesArePreserved() async throws {
        let bank = try await HolidayService(transport: Transport { _ in
            BoundedHTTPResponse(status: 200, body: try self.body([
                ["startDate": "2026-04-03", "endDate": "2026-04-03", "name": "Good Friday",
                 "type": "Bank", "temporalScope": "FullDay", "nationwide": true]
            ]))
        }).fetchResult(HolidayService.Query(country: "LU", years: [2026], includeSchool: false))
        XCTAssertEqual(bank.entries.map { $0.providerType }, ["Bank"])
        XCTAssertEqual(bank.entries.first?.organizerValue["providerType"] as? String, "Bank")
        let school = try await HolidayService(transport: Transport { request in
            if request.url.path == "/PublicHolidays" { return BoundedHTTPResponse(status: 200, body: Data("[]".utf8)) }
            return BoundedHTTPResponse(status: 200, body: try self.body([
                ["startDate": "2027-04-10", "endDate": "2027-04-25", "name": "Holiday period", "type": "School", "nationwide": true],
                ["startDate": "2027-07-03", "endDate": "2027-07-03", "name": "End of lessons", "type": "EndOfLessons", "nationwide": true],
                ["startDate": "2027-09-01", "endDate": "2027-09-01", "name": "Back to school", "type": "BackToSchool", "nationwide": true]
            ]))
        }).fetchResult(HolidayService.Query(country: "FR", years: [2027], includeSchool: true))
        XCTAssertEqual(school.entries.map { $0.providerType }, ["School", "EndOfLessons", "BackToSchool"])
        XCTAssertTrue(school.entries.allSatisfy { $0.kind == "school-holiday" && $0.temporalScope == "FullDay" })
        XCTAssertEqual(school.coverage.map { $0.kind }, ["school-holiday"])
    }
    func testMissingSemanticFieldsKeepLegacyDefaultsButExplicitInvalidValuesDenyCoverage() async throws {
        for school in [false, true] {
            let endpoint = school ? "/SchoolHolidays" : "/PublicHolidays"
            let defaultType = school ? "School" : "Public"
            let invalid: [(String, Any)] = [
                ("type", "FutureType"), ("type", school ? "Public" : "School"), ("type", NSNull()), ("type", 7),
                ("temporalScope", "Night"), ("temporalScope", NSNull()), ("temporalScope", 7),
                ("comment", NSNull()), ("comment", 7), ("comment", String(repeating: "x", count: 4097)),
                ("comment", [["language": "EN", "text": "Good"], ["text": NSNull()]])
            ]
            for extra in invalid {
                let transport = Transport { request in
                    if request.url.path != endpoint { return BoundedHTTPResponse(status: 200, body: Data("[]".utf8)) }
                    let valid: [String: Any] = ["startDate": "2027-01-01", "endDate": "2027-01-01", "name": "Legacy valid", "nationwide": true]
                    var bad = valid; bad["name"] = "Rejected"; bad[extra.0] = extra.1
                    return BoundedHTTPResponse(status: 200, body: try self.body([valid, bad]))
                }
                let result = try await HolidayService(transport: transport).fetchResult(
                    HolidayService.Query(country: "FR", years: [2027], includeSchool: school))
                XCTAssertEqual(result.entries.map { $0.name }, ["Legacy valid"], extra.0)
                XCTAssertEqual(result.entries.map { $0.providerType }, [defaultType], extra.0)
                XCTAssertEqual(result.entries.map { $0.temporalScope }, ["FullDay"], extra.0)
                XCTAssertEqual(result.entries.map { $0.comment }, [""], extra.0)
                XCTAssertTrue(result.coverage.isEmpty, extra.0)
            }
        }
    }
    func testDifferentProviderCommentsDoNotMergeIdenticalHalfDays() async throws {
        let result = try await HolidayService(transport: Transport { _ in
            BoundedHTTPResponse(status: 200, body: try self.body(["from 12:00", "from 14:00"].map { comment in
                ["startDate": "2027-05-01", "endDate": "2027-05-01", "name": "Local half-day",
                 "type": "Public", "temporalScope": "HalfDay", "comment": comment, "nationwide": true]
            }))
        }).fetchResult(HolidayService.Query(country: "CH", years: [2027], includeSchool: false))
        XCTAssertEqual(result.entries.map { $0.comment }, ["from 12:00", "from 14:00"])
    }
    func testLivePublicHolidayServiceWhenRequested() async throws {
        guard ProcessInfo.processInfo.environment["MACOS_BETA_LIVE_HOLIDAYS"] == "1" else {
            throw XCTSkip("Enable the explicit read-only public holiday integration check on a network-enabled Mac runner.")
        }
        let query = try HolidayService.Query(country: "DE", years: [2026], includeSchool: false, language: "EN")
        let rows = try await HolidayService().fetch(query)
        XCTAssertFalse(rows.isEmpty)
        XCTAssertTrue(rows.allSatisfy { $0.country == "DE" && $0.kind == "public-holiday" && $0.start.hasPrefix("2026-") })
    }
}
