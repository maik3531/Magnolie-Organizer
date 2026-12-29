import Foundation

// #860: compile with HolidayService.swift, OfficialHolidayCatalogData.generated.swift
// and tests/holiday-groups-live/Doubles.swift. The only argument is the fixture directory.
private struct Answer: Decodable {
    let url: String
    let count: Int
    let sha256: String

    init(from decoder: Decoder) throws {
        var fields = try decoder.unkeyedContainer()
        url = try fields.decode(String.self)
        count = try fields.decode(Int.self)
        sha256 = try fields.decode(String.self)
        guard fields.isAtEnd, count >= 0, sha256.utf8.count == 64 else {
            throw BetaError("Invalid manifest entry: \(url)")
        }
    }

    func load(_ file: URL) throws -> Data {
        let body = try Data(contentsOf: file)
        // Check the exact bytes replayed below, including the three published empty arrays.
        // Linux coreutils avoids a CryptoKit or Swift package dependency.
        let process = Process(), input = Pipe(), output = Pipe()
        process.executableURL = URL(fileURLWithPath: "/usr/bin/sha256sum")
        process.standardInput = input
        process.standardOutput = output
        try process.run()
        try input.fileHandleForWriting.write(contentsOf: body)
        try input.fileHandleForWriting.close()
        let digest = output.fileHandleForReading.readDataToEndOfFile()
        process.waitUntilExit()
        guard process.terminationStatus == 0, String(decoding: digest, as: UTF8.self) == "\(sha256)  -\n" else {
            throw BetaError("SHA-256 mismatch: \(file.lastPathComponent)")
        }
        return body
    }
}

private struct RawHoliday: Decodable {
    struct Subdivision: Decodable { let code: String }
    let id: String?
    let startDate, endDate, type, temporalScope: String
    let nationwide: Bool
    let subdivisions: [Subdivision]?

    func matches(_ entry: HolidayService.Entry, kind: String, region: String) -> Bool {
        let codes = Set((subdivisions ?? []).map(\.code)).sorted()
        let period: String?
        if kind == "school-holiday", type == "School", temporalScope == "FullDay" {
            guard let id, !id.isEmpty else { return false }
            period = id
        } else {
            period = nil
        }
        return entry.kind == kind && entry.country == "FR" &&
            entry.start == startDate && entry.end == endDate &&
            entry.providerType == type && entry.temporalScope == temporalScope &&
            entry.nationwide == nationwide && entry.regions == codes &&
            entry.selectedRegions == [region] && entry.regionLabel == region &&
            entry.holidayPeriodId == (period ?? "") &&
            (entry.organizerValue["ferienPeriodenId"] as? String) == period
    }
}

private final class Replay: BoundedHTTPTransport {
    private(set) var pending: [String: Data]

    init(_ responses: [String: Data]) { pending = responses }

    func send(_ request: BoundedHTTPRequest) async throws -> BoundedHTTPResponse {
        let url = request.url.absoluteString
        guard let body = pending.removeValue(forKey: url) else {
            throw BetaError("Unexpected or repeated request: \(url)")
        }
        return BoundedHTTPResponse(status: 200, body: body)
    }
}

@main struct France {
    static func main() async throws {
        guard CommandLine.arguments.count == 2 else { throw BetaError("Usage: France <fixture-directory>") }
        let directory = URL(fileURLWithPath: CommandLine.arguments[1], isDirectory: true)
        let decoder = JSONDecoder()
        let index = try Data(contentsOf: directory.appendingPathComponent("manifest.json"))
        var manifest = try decoder.decode([String: Answer].self, from: index)
        guard manifest.count == 39 else { throw BetaError("Expected 39 manifest entries") }

        let departments = ["FR-GE-BR", "FR-GE-HR", "FR-GE-MO"]
        let regions = departments + ["FR-ZA", "FR-ZB", "FR-ZC", "FR-MQ", "FR-YT", "FR-SP", "FR-RU"]
        var answers = 0, rows = 0, controls = 0
        for region in regions {
            for year in 2025...2027 {
                let pair = "\(region)-\(year)"
                let start = "\(year)-01-01", end = "\(year)-12-31"
                var responses: [String: Data] = [:]
                var expected: [String: [RawHoliday]] = [:]
                for endpoint in ["Public", "School"] {
                    let key = "\(endpoint)-\(pair)"
                    let url = "https://openholidaysapi.org/\(endpoint)Holidays?countryIsoCode=FR&languageIsoCode=FR" +
                        "&validFrom=\(start)&validTo=\(end)&subdivisionCode=\(region)"
                    guard let answer = manifest.removeValue(forKey: key) else {
                        guard endpoint == "Public", !departments.contains(region) else {
                            throw BetaError("Missing manifest entry: \(key)")
                        }
                        responses[url] = Data("[]".utf8)
                        controls += 1
                        continue
                    }
                    guard answer.url == url else { throw BetaError("Wrong manifest URL: \(key)") }
                    let body = try answer.load(directory.appendingPathComponent(key + ".json"))
                    let raw = try decoder.decode([RawHoliday].self, from: body)
                    guard raw.count == answer.count else { throw BetaError("Wrong raw row count: \(key)") }
                    responses[url] = body
                    expected[endpoint.lowercased() + "-holiday"] = raw
                    answers += 1
                }

                let result = try await fetch(region: region, year: year, responses: responses)
                // Preserve multiplicity across year boundaries and identical department responses.
                // The service sorts its output independently of the order in the provider JSON.
                var remaining = result.entries
                for (kind, raw) in expected {
                    for row in raw {
                        guard let match = remaining.firstIndex(where: { row.matches($0, kind: kind, region: region) }) else {
                            throw BetaError("\(pair) \(kind): unmatched \(row.startDate)...\(row.endDate) \(row.id ?? "")")
                        }
                        remaining.remove(at: match)
                        rows += 1
                    }
                }
                guard remaining.isEmpty else { throw BetaError("\(pair): \(remaining.count) extra entries") }
                // Positive rows do not imply that a whole calendar year may be replaced.
                for scope in result.coverage {
                    guard scope.country == "FR", scope.region == region, scope.start == start, scope.end == end,
                          expected[scope.kind]?.isEmpty == false else {
                        throw BetaError("\(pair): unsupported coverage for \(scope.kind)")
                    }
                }
            }
        }
        guard manifest.isEmpty, answers == 39, rows == 266, controls == 21 else {
            throw BetaError("Incomplete replay: \(answers) responses, \(rows) rows, \(controls) controls")
        }
        print("FR Swift: \(answers) responses, \(rows) rows matched, \(controls) empty Public controls")
    }

    private static func fetch(region: String, year: Int, responses: [String: Data]) async throws -> HolidayService.Result {
        let replay = Replay(responses)
        let query = try HolidayService.Query(country: "FR", regions: [.init(code: region, name: region)],
                                             years: [year], includeSchool: true, language: "FR")
        let result = try await HolidayService(transport: replay).fetchResult(query)
        guard replay.pending.isEmpty else { throw BetaError("\(region)-\(year): missing provider request") }
        return result
    }
}
