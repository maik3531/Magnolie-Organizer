import Foundation
import XCTest
@testable import BetaCore

final class HolidayServiceTests: XCTestCase {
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
    func testOfficialBritishNationSelectionAndGroupingKeepExactRegions() async throws {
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
        let all = try await service.fetchResult(query([.init(code: "GB-ENG", name: "England"), .init(code: "GB-WLS", name: "Wales"),
            .init(code: "GB-SCT", name: "Scotland"), .init(code: "GB-NIR", name: "Northern Ireland")]))
        let january = try XCTUnwrap(all.entries.first { $0.start == "2026-01-01" })
        XCTAssertEqual(january.regions, ["GB-ENG", "GB-NIR", "GB-SCT", "GB-WLS"])
        XCTAssertEqual(january.regionLabel, "England, Northern Ireland, Scotland, Wales")
        XCTAssertEqual(all.coverage.count, 4)
        XCTAssertTrue(all.coverage.allSatisfy { !$0.region.isEmpty && $0.kind == "public-holiday" })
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
            XCTAssertEqual(transport.requests.count, 2, country)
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
