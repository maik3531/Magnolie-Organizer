// Compile with the actual HolidayService.swift, generated official catalog,
// and existing transport-only tests/holiday-groups-live/Doubles.swift.
import Foundation

@main
struct AsiaUkraineProbe {
    static func require(_ value: Bool, _ message: String) throws {
        if !value { throw BetaError(message) }
    }
    static func fetch(_ country: String, _ years: [Int], region: String = "", language: String = "EN") async throws -> HolidayService.Result {
        let regions = region.isEmpty ? [] : [HolidayService.Region(code: region, name: region)]
        return try await HolidayService().fetchResult(HolidayService.Query(country: country, regions: regions,
            years: years, includeSchool: true, language: language))
    }
    static func main() async throws {
        let china = try await fetch("CN", [2026, 2027])
        try require(china.entries.count == 14 && china.coverage.count == 2, "CN periods/coverage")
        for day in ["2026-01-04", "2026-02-14", "2026-02-28", "2026-05-09", "2026-09-20", "2026-10-10",
                    "2027-01-31", "2027-02-14", "2027-05-08", "2027-09-26", "2027-10-09"] {
            try require(!china.entries.contains { $0.start <= day && day <= $0.end }, "CN workday became holiday: " + day)
        }
        let japan = try await fetch("JP", [2026, 2027], language: "ja-JP")
        try require(japan.entries.count == 35 && japan.entries.contains { $0.start == "2026-09-22" && $0.name == "国民の休日" }, "JP published citizens holiday")
        try require(japan.entries.contains { $0.start == "2027-03-22" && $0.name == "振替休日" }, "JP substitute holiday")
        let jpFuture = try await fetch("JP", [2028])
        try require(jpFuture.entries.isEmpty && jpFuture.coverage.isEmpty, "JP unpublished 2028")
        let india = try await fetch("IN", [2026], region: "IN-CG-DL")
        try require(india.entries.count == 19 && india.coverage.count == 1, "IN 2026 count/coverage")
        for day in ["2026-04-14", "2026-05-28", "2026-09-11"] {
            try require(india.entries.contains { $0.start == day && $0.providerType == "Public" }, "IN missing amendment: " + day)
        }
        try require(!india.entries.contains { ["2026-05-27", "2026-01-01"].contains($0.start) }, "IN stale/restricted date")
        let national = try await fetch("IN", [2026])
        try require(national.coverage.isEmpty, "IN nationwide scope overclaim")
        let inFuture = try await fetch("IN", [2027], region: "IN-CG-DL")
        try require(inFuture.coverage.isEmpty && inFuture.entries.filter { $0.providerType == "Public" }.count == 13 &&
                    inFuture.entries.filter { $0.providerType == "Observance" }.count == 4, "IN provisional moon dates")
        try require(inFuture.entries.filter { $0.start == "2027-08-15" }.count == 2 &&
                    !inFuture.entries.contains { $0.start == "2027-08-16" }, "IN coincidence/substitute rule")
        try require(inFuture.entries.allSatisfy { !$0.nationwide && $0.regions == ["IN-CG-DL"] }, "IN employment scope lost")
        let ukraine = try await fetch("UA", [2026, 2027], language: "uk-UA")
        try require(ukraine.entries.count == 22 && ukraine.coverage.isEmpty &&
                    ukraine.entries.allSatisfy { $0.providerType == "Observance" }, "UA automatic free-day/coverage overclaim")
        try require(ukraine.entries.allSatisfy { $0.comment.contains("29 січня 2027") }, "UA time-bounded notice lost")
        print("PASS: actual macOS adapter CN/JP/IN/UA source and status regressions")
    }
}
