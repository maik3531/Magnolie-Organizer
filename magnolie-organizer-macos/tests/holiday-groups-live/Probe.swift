import Foundation
final class Transport: BoundedHTTPTransport {
    var requests: [BoundedHTTPRequest] = []
    var publicByStart: [String: [[String: Any]]] = [:]
    let publicRows: [[String: Any]]; let schoolRows: [[String: Any]]; let status: Int
    init(_ rows: [[String: Any]], publicRows: [[String: Any]] = [], status: Int = 200) { self.schoolRows = rows; self.publicRows = publicRows; self.status = status }
    func send(_ request: BoundedHTTPRequest) async throws -> BoundedHTTPResponse {
        requests.append(request)
        let rows = publicByStart[param(request, "validFrom") ?? ""] ?? publicRows
        return .init(status: request.url.path == "/SchoolHolidays" ? status : 200, body: try JSONSerialization.data(withJSONObject: request.url.path == "/SchoolHolidays" ? schoolRows : rows))
    }
}
func row(_ groups: [String], subdivisions: [String] = [], nationwide: Bool = false, name: String = "Winter", start: String = "2026-12-19", end: String = "2027-01-03", scope: String? = nil) -> [String: Any] {
    var value: [String: Any] = ["startDate": start, "endDate": end, "name": name, "nationwide": nationwide, "groups": groups.map { ["code": $0] }, "subdivisions": subdivisions.map { ["code": $0] }]
    if let scope { value["regionalScope"] = scope }; return value
}
func param(_ req: BoundedHTTPRequest, _ key: String) -> String? { URLComponents(url: req.url, resolvingAgainstBaseURL: false)?.queryItems?.first { $0.name == key }?.value }
final class RawTransport: BoundedHTTPTransport {
    var requests: [BoundedHTTPRequest] = []
    let directory: URL; let country: String
    init(_ directory: URL, _ country: String) { self.directory = directory; self.country = country }
    func send(_ request: BoundedHTTPRequest) async throws -> BoundedHTTPResponse {
        requests.append(request)
        let endpoint = request.url.lastPathComponent
        let prefix = endpoint == "SchoolHolidays" ? param(request, "groupCode") ?? country : country
        return .init(status: 200, body: try Data(contentsOf: directory.appendingPathComponent("\(prefix)-\(endpoint).json")))
    }
}
@main struct Probe {
 static func main() async throws {
    var failed = 0; var count = 0
    func check(_ name: String, _ ok: Bool) { count += 1; if !ok { failed += 1 }; print("\(ok ? "PASS" : "FAIL") \(name)") }
    func run(_ country: String, _ codes: [String], _ t: Transport, school: Bool = true) async throws -> HolidayService.Result {
        let q = try HolidayService.Query(country: country, regions: codes.map { .init(code: $0, name: $0) }, years: [2026], includeSchool: school)
        return try await HolidayService(transport: t).fetchResult(q)
    }
    let all = ["BE": ["BE-DE", "BE-FR", "BE-NL"], "NL": ["NL-NO", "NL-MI", "NL-ZU"]]
    for country in all.keys.sorted() { let codes = all[country]!
        for code in codes {
            let t = Transport([row([code])], publicRows: [row([], nationwide: true, name: "Public")]); let r = try await run(country, [code], t)
            check("\(code) group param", t.requests.count == 2 && param(t.requests[1], "groupCode") == code && param(t.requests[1], "subdivisionCode") == nil)
            check("\(code) public scope", param(t.requests[0], "subdivisionCode") == nil && param(t.requests[0], "groupCode") == nil && r.coverage.contains { $0.kind == "public-holiday" && $0.region == "" })
            check("\(code) school scope + end", r.entries.contains { $0.kind == "school-holiday" && $0.regions == [code] && $0.end == "2027-01-03" } && r.coverage.contains { $0.kind == "school-holiday" && $0.region == code })
        }
        let multi = Transport([row(codes)]); let mr = try await run(country, codes, multi)
        check("\(country) multi groups", mr.entries.count == 1 && mr.entries[0].regions == codes.sorted() && mr.entries[0].regionLabel == codes.sorted().joined(separator: ", "))
        check("\(country) one public per year", multi.requests.filter { $0.url.path == "/PublicHolidays" }.count == 1)
        let national = try await run(country, [], Transport([row(codes)]))
        check("\(country) national groups", national.entries.first?.regions == codes.sorted() && national.coverage.contains { $0.kind == "school-holiday" && $0.region == "" })
        let partial = try await run(country, [], Transport([row([codes[0]])]))
        check("\(country) partial national no coverage", !partial.coverage.contains { $0.kind == "school-holiday" })
        for (label, rows) in [("missing", [row([])]), ("foreign", [row(["DE-BE"])]), ("unknown", [row([country + "-XX"])]), ("wrong group", [row([codes[1]])]), ("explicit local", [row([codes[0]], subdivisions: [country + "-MUNICIPAL"], scope: "Local")]), ("contradictory nationwide", [row([codes[0]], nationwide: true)])] {
            let r = try await run(country, [codes[0]], Transport(rows))
            check("\(country) \(label) no school data or coverage", !r.entries.contains { $0.kind == "school-holiday" } && !r.coverage.contains { $0.kind == "school-holiday" })
        }
        for (label, rows) in [("empty", [[String:Any]]()), ("nationwide only", [row([], nationwide: true)])] {
            let r = try await run(country, [codes[0]], Transport(rows)); check("\(country) \(label) no coverage", !r.coverage.contains { $0.kind == "school-holiday" })
        }
        let municipal = try await run(country, [], Transport([row([codes[0]], subdivisions: [country + "-MUNICIPAL"], scope: "Local")]))
        check("\(country) country explicit local keeps subdivision only", municipal.entries.first?.regions == [country + "-MUNICIPAL"] && !municipal.coverage.contains { $0.kind == "school-holiday" })
        do { _ = try await run(country, [codes[0], country + "-MUNICIPAL"], Transport([])); check("\(country) mixed request rejected", false) } catch { check("\(country) mixed request rejected", true) }
        do { _ = try await run(country, [codes[0]], Transport([], status: 503)); check("\(country) failed response", false) } catch { check("\(country) failed response", true) }
    }
    let at = Transport([row([], subdivisions: ["AT-WI"])])
    let ar = try await run("AT", ["AT-9"], at)
    check("Austria subdivision mapping", param(at.requests[1], "subdivisionCode") == "AT-WI" && ar.entries.first?.regions == ["AT-9"])
    let de = Transport([row([], subdivisions: ["DE-BE"])])
    let dr = try await run("DE", ["DE-BE"], de)
    check("Germany subdivision unchanged", param(de.requests[1], "subdivisionCode") == "DE-BE" && dr.entries.first?.regions == ["DE-BE"])
    // #1397: positive official records do not certify school replacement coverage.
    let years = [2026, 2027, 2028]
    func periods(_ region: String) -> [String] {
        if region == "PL-MZ" {
            return [
                "2026-01-19|2026-02-01|winter-2026-group-1",
                "2026-04-02|2026-04-07|spring-2025-2026",
                "2026-06-27|2026-08-31|summer-2025-2026",
                "2026-12-23|2026-12-31|christmas-2026-2027",
                "2027-02-01|2027-02-14|winter-2027-group-2",
                "2027-03-25|2027-03-30|spring-2026-2027",
                "2027-06-26|2027-08-31|summer-2026-2027",
                "2028-01-31|2028-02-13|winter-2028-group-2"]
        }
        if region.isEmpty { return [] }
        let first = region == "CZ-PR-1-5"
        return [
            "2026-10-29|2026-10-30|autumn-2026-2027-1",
            "2026-12-23|2027-01-03|christmas-2026-2027",
            "2027-01-29|2027-01-29|half-term-2026-2027",
            first ? "2027-02-22|2027-02-28|spring-group-d-2026-2027" : "2027-03-01|2027-03-07|spring-group-e-2026-2027",
            "2027-03-25|2027-03-25|easter-2026-2027",
            "2027-07-01|2027-08-31|summer-2026-2027",
            "2027-10-27|2027-10-27|autumn-2027-2028-1",
            "2027-10-29|2027-10-29|autumn-2027-2028-2",
            "2027-12-23|2028-01-02|christmas-2027-2028",
            "2028-02-04|2028-02-04|half-term-2027-2028",
            first ? "2028-03-06|2028-03-12|spring-group-d-2027-2028" : "2028-03-13|2028-03-19|spring-group-e-2027-2028",
            "2028-04-13|2028-04-13|easter-2027-2028",
            "2028-07-01|2028-09-03|summer-2027-2028"]
    }
    func publicTransport(_ code: String?, school: [[String: Any]] = []) -> Transport {
        let transport = Transport(school)
        for year in years {
            let date = "\(year)-01-01"
            transport.publicByStart[date] = [row([], subdivisions: code.map { [$0] } ?? [],
                nationwide: code == nil, name: "Public", start: date, end: date)]
        }
        return transport
    }
    for (country, region) in [("PL", ""), ("PL", "PL-MZ"), ("CZ", ""), ("CZ", "CZ-PR-1-5"), ("CZ", "CZ-PR-6-10")] {
        let selected: [String] = region.isEmpty ? [] : [region]
        let publicCode: String? = region.hasPrefix("CZ-PR-") ? "CZ-PR" : selected.first
        let publicRegions = publicCode.map { [$0] } ?? []
        let transport = publicTransport(publicCode)
        let query = try HolidayService.Query(country: country, regions: selected.map { .init(code: $0, name: $0) },
                                             years: years, includeSchool: true)
        let result = try await HolidayService(transport: transport).fetchResult(query)
        let label = region.isEmpty ? country : region
        let publicOnly = zip(transport.requests, years).allSatisfy { request, year in
            request.url.path == "/PublicHolidays" && param(request, "countryIsoCode") == country &&
                param(request, "subdivisionCode") == publicCode && param(request, "groupCode") == nil &&
                param(request, "validFrom") == "\(year)-01-01" && param(request, "validTo") == "\(year)-12-31"
        }
        check("\(label) only public HTTP with exact scope", transport.requests.count == years.count && publicOnly)
        let holidays = result.entries.filter { $0.kind == "public-holiday" }
        let validPublic = holidays.allSatisfy {
            $0.country == country && $0.end == $0.start && $0.name == "Public" && $0.sourceId.isEmpty &&
                $0.selectedRegions == selected && $0.regions == publicRegions && $0.nationwide == selected.isEmpty
        }
        let expectedCoverage = years.map { HolidayService.Coverage(country: country, region: region, kind: "public-holiday",
                                                                  start: "\($0)-01-01", end: "\($0)-12-31") }
        check("\(label) independent public rows and public-only coverage",
              holidays.map(\.start) == years.map { "\($0)-01-01" } && validPublic && result.coverage == expectedCoverage)
        let id = country == "PL" ? "pl-men-general" : "cz-msmt-general"
        let scope = country == "PL" ? "general-public-school" : "general-school-calendar"
        let revision = country == "PL" ? "415f6d9db3c61306f0752ccb057d12dcff4b66328ebce165982538adea256dd6"
                                        : "311c2e2bd724c7c25d82ba70b0c0ac4be37e9c8d7c88fca3eb42b79ecadb63f1"
        let states = years.map { HolidayService.SourceState(country: country, region: region, kind: "school-holiday",
            year: $0, sourceId: region.isEmpty ? "" : id, sourceRevision: region.isEmpty ? "" : revision,
            status: region.isEmpty ? "unavailable" : "verified", scope: region.isEmpty ? "" : scope) }
        check("\(label) annual school source states", result.sources == states)
        let school = result.entries.filter { $0.kind == "school-holiday" }
        let records = school.map { "\($0.start)|\($0.end)|\($0.sourceRecordId)" }
        let validSchool = school.allSatisfy {
            $0.country == country && $0.sourceId == id && $0.sourceRevision == revision && $0.sourceScope == scope &&
                !$0.nationwide && $0.selectedRegions == selected && $0.regions == selected &&
                ($0.organizerValue["sourceRecordId"] as? String) == $0.sourceRecordId
        }
        check("\(label) exact official school records across years", records == periods(region) && validSchool)
    }
    let emptyTransport = Transport([])
    let emptyCzech = try await run("CZ", [], emptyTransport)
    check("Empty Czech public response grants no coverage or school fallback",
          emptyTransport.requests.map { $0.url.path } == ["/PublicHolidays"] && emptyCzech.entries.isEmpty &&
          emptyCzech.coverage.isEmpty && emptyCzech.sources.map(\.status) == ["unavailable"])
    // Exercise the OpenHolidays guards only with an explicitly unmanaged registry.
    let legacy = #"{"schemaVersion":1,"sources":{},"policies":[]}"#
    let polish = publicTransport(nil, school: [row([], nationwide: true, start: "2028-01-01", end: "2028-01-01")])
    let polishQuery = try HolidayService.Query(country: "PL", years: years, includeSchool: true)
    let polishResult = try await HolidayService(transport: polish, routingJSON: legacy).fetchResult(polishQuery)
    check("Unmanaged Poland public requests", polish.requests.filter { $0.url.path == "/PublicHolidays" }.map { param($0, "validFrom") ?? "" } == years.map { "\($0)-01-01" })
    check("Unmanaged Poland holds only the known bad school years",
          polishResult.entries.filter { $0.kind == "school-holiday" }.map(\.start) == ["2028-01-01"] &&
          polish.requests.filter { $0.url.path == "/SchoolHolidays" }.map { param($0, "validFrom") ?? "" } == ["2028-01-01"] &&
          polishResult.coverage.filter { $0.kind == "school-holiday" }.map(\.start) == ["2028-01-01"] &&
          polishResult.coverage.filter { $0.kind == "public-holiday" }.map(\.start) == ["2026-01-01", "2027-01-01", "2028-01-01"])
    let czech = Transport([
        row([], subdivisions: ["CZ-PR"], name: "Prague first district", start: "2026-02-23", end: "2026-03-01"),
        row([], subdivisions: ["CZ-PR"], name: "Prague other district", start: "2026-03-02", end: "2026-03-08"),
        row([], nationwide: true, name: "Summer", start: "2026-07-01", end: "2026-08-31")
    ], publicRows: [row([], nationwide: true, name: "Independent Czechoslovak State Day",
                        start: "2026-10-28", end: "2026-10-28")])
    let czQuery = try HolidayService.Query(country: "CZ", years: [2026], includeSchool: true)
    let cz = try await HolidayService(transport: czech, routingJSON: legacy).fetchResult(czQuery)
    check("Czech country uses unfiltered requests", czech.requests.count == 2 &&
          czech.requests.allSatisfy { param($0, "subdivisionCode") == nil && param($0, "groupCode") == nil })
    check("Czech country retains both Prague rows with district scope",
          cz.entries.filter { $0.regions == ["CZ-PR"] && !$0.nationwide }.count == 2)
    check("Czech country retains positive national school and public rows",
          Set(cz.entries.filter(\.nationwide).map(\.kind)) == ["school-holiday", "public-holiday"])
    check("Czech country certifies only public coverage", cz.coverage.map(\.kind) == ["public-holiday"])
    let emptyLegacy = Transport([])
    let czEmpty = try await HolidayService(transport: emptyLegacy, routingJSON: legacy).fetchResult(czQuery)
    check("Empty unmanaged Czech responses do not certify coverage",
          emptyLegacy.requests.map { $0.url.path } == ["/PublicHolidays", "/SchoolHolidays"] &&
          czEmpty.coverage.isEmpty && czEmpty.entries.isEmpty)
    // Refs #857: replay the original provider bytes through the complete service.
    let fixtures = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
    let periodCounts = ["BE": 16, "BE-DE": 4, "BE-FR": 6, "BE-NL": 6,
                        "NL": 10, "NL-NO": 6, "NL-MI": 6, "NL-ZU": 6]
    func exactPeriods(_ raw: Any, _ result: HolidayService.Result, _ prefix: String) -> Bool {
        let actual = result.entries.filter { $0.kind == "school-holiday" }
        guard let rows = raw as? [[String: Any]], let count = periodCounts[prefix],
              rows.count == count, actual.count == count else { return false }
        var remaining: [Data: [String: Any]] = [:]
        for item in rows {
            guard let id = item["id"] as? String,
                  !id.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
                  remaining.updateValue(item, forKey: Data(id.utf8)) == nil else { return false }
        }
        for entry in actual {
            let key = Data(entry.holidayPeriodId.utf8)
            guard let item = remaining.removeValue(forKey: key),
                  let serialized = entry.organizerValue["ferienPeriodenId"] as? String,
                  Data(serialized.utf8) == key,
                  let names = item["name"] as? [[String: Any]],
                  let name = names.first(where: { ($0["language"] as? String) == "EN" })?["text"] as? String,
                  name == entry.name, (item["startDate"] as? String) == entry.start,
                  (item["endDate"] as? String) == entry.end,
                  let groups = item["groups"] as? [[String: Any]] else { return false }
            let codes = groups.compactMap { $0["code"] as? String }
            guard codes.count == groups.count, codes.sorted() == entry.regions else { return false }
        }
        return remaining.isEmpty
    }
    for country in all.keys.sorted() {
        let codes = all[country]!
        for selected in [""] + codes {
            let transport = RawTransport(fixtures, country)
            let query = try HolidayService.Query(country: country, regions: selected.isEmpty ? [] : [.init(code: selected, name: selected)], years: [2026], includeSchool: true)
            let result = try await HolidayService(transport: transport).fetchResult(query)
            let prefix = selected.isEmpty ? country : selected
            let rows = try JSONSerialization.jsonObject(with: Data(contentsOf: fixtures.appendingPathComponent("\(prefix)-SchoolHolidays.json")))
            check("\(prefix) captured periods, dates, names and groups exact", exactPeriods(rows, result, prefix))
            check("\(prefix) captured group coverage", result.coverage.filter { $0.kind == "school-holiday" }.map { $0.region } == [selected])
            check("\(prefix) captured public scope", result.coverage.contains { $0.kind == "public-holiday" && $0.region == "" } && transport.requests.filter { $0.url.path == "/PublicHolidays" }.allSatisfy { param($0,"groupCode") == nil && param($0,"subdivisionCode") == nil })
        }
        let code = codes[0]
        func one(_ value: [String:Any], selected: Bool = true) async throws -> HolidayService.Result {
            try await run(country, selected ? [code] : [], Transport([value], publicRows: [row([], nationwide: true, name: "Public")]))
        }
        let expanded = try await one(row([code], subdivisions: [country + "-MUNICIPAL"]))
        check("\(country) expanded groups keep only group identity", expanded.entries.first { $0.kind == "school-holiday" }?.regions == [code] && expanded.coverage.contains { $0.kind == "school-holiday" && $0.region == code })
        var exceptionRow = row([code], subdivisions: [country + "-MUNICIPAL"]); exceptionRow["tags"] = ["Exception"]
        let exception = try await one(exceptionRow)
        check("\(country) Exception tag alone preserves group", exception.entries.first { $0.kind == "school-holiday" }?.regions == [code] && exception.coverage.contains { $0.kind == "school-holiday" })
        let national = try await one(row(codes, subdivisions: [country + "-MUNICIPAL"], nationwide: true))
        check("\(country) all groups nationwide expansion consistent", national.entries.first { $0.kind == "school-holiday" }?.regions == codes.sorted() && national.coverage.contains { $0.kind == "school-holiday" })
        let local = try await one(row([code], subdivisions: [country + "-MUNICIPAL"], scope: "Local"), selected: false)
        check("\(country) Local country retains only local scope", local.entries.first { $0.kind == "school-holiday" }?.regions == [country + "-MUNICIPAL"] && !local.coverage.contains { $0.kind == "school-holiday" })
        let subdivisionOnly = try await one(row([], subdivisions: [country + "-MUNICIPAL"]), selected: false)
        check("\(country) subdivision-only country retains local scope", subdivisionOnly.entries.first { $0.kind == "school-holiday" }?.regions == [country + "-MUNICIPAL"] && !subdivisionOnly.coverage.contains { $0.kind == "school-holiday" })
        for invalid: Any in ["Unknown", 42, NSNull()] {
            var value = row([code]); value["regionalScope"] = invalid
            let r = try await one(value)
            check("\(country) invalid regionalScope \(invalid) grants no coverage", r.entries.first { $0.kind == "school-holiday" }?.regions == [code] && !r.coverage.contains { $0.kind == "school-holiday" })
        }
        var malformed = row([code]); malformed["subdivisions"] = "invalid"
        for (label,bad) in [("foreign subdivision",row([code],subdivisions:["XX-FOREIGN"])),("prefixless subdivision",row([code],subdivisions:["MUNICIPAL"])),("malformed subdivisions",malformed),("local without local identity",row([code],scope:"Local"))] {
            do {
                let r = try await one(bad)
                check("\(country) \(label) rejected", !r.entries.contains { $0.kind == "school-holiday" } && !r.coverage.contains { $0.kind == "school-holiday" })
            } catch { check("\(country) \(label) rejected", true) }
        }
    }
    print("RESULT \(count-failed)/\(count)"); if failed != 0 { exit(1) }
 }
}
