import Foundation
import CoreFoundation

/// Public holiday data only. The server and endpoints are fixed; no account
/// credentials or user-provided URLs are sent to this service.
public struct HolidayService {
    // Refs #856: OpenHolidays uses its own AT subdivision codes, not ISO 3166-2.
    // Keep the selected/cache identity in ISO form; translate only at this boundary.
    private static let austrianProviderRegions = [
        "AT-1": "AT-BL", "AT-2": "AT-KÄ", "AT-3": "AT-NÖ", "AT-4": "AT-OÖ",
        "AT-5": "AT-SB", "AT-6": "AT-SM", "AT-7": "AT-TI", "AT-8": "AT-VA", "AT-9": "AT-WI"
    ]
    private static let austrianISORegions = Dictionary(uniqueKeysWithValues:
        austrianProviderRegions.map { ($0.value, $0.key) })
    // Refs #860: these calendars have a finite reviewed catalog, not an HTTP
    // fallback. US-FED means federal employees, never all US workers.
    private static let officialRegions = OfficialHolidayCatalogData.regions
    // Refs #854: school groups are not administrative subdivisions.
    private static func schoolGroups(_ country: String) -> Set<String> {
        switch country {
        case "BE": return ["BE-DE", "BE-FR", "BE-NL"]
        case "NL": return ["NL-NO", "NL-MI", "NL-ZU"]
        default: return []
        }
    }
    public struct Region: Hashable, Sendable {
        public let code: String
        public let name: String
        public init(code: String, name: String) { self.code = code; self.name = name }
    }
    public struct Query: Sendable {
        public let country: String
        public let regions: [Region]
        public let years: [Int]
        public let includeSchool: Bool
        public let regionRequired: Bool
        public let language: String
        public let displayLanguage: String
        public init(country: String, regions: [Region] = [], years: [Int], includeSchool: Bool,
                    regionRequired: Bool = false, language: String = "EN") throws {
            guard country.utf8.count <= 32 else { throw BetaError("Invalid holiday country.") }
            let country = country.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
            guard HolidayService.matches(country, "^[A-Z]{2}$"), !years.isEmpty,
                  Set(years).count <= 3, years.allSatisfy({ (1...9999).contains($0) }),
                  regions.count <= 26, language.count <= 128 else { throw BetaError("Select a country, valid regions and at most three years.") }
            var seen = Set<String>()
            var selected: [Region] = []
            for region in regions {
                guard region.code.utf8.count <= 128 else { throw BetaError("Invalid holiday region.") }
                let code = region.code.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
                guard HolidayService.matches(code, "^[A-Z0-9-]{1,64}$"), region.name.count <= 256,
                      country != "AT" || HolidayService.austrianProviderRegions[code] != nil,
                      HolidayService.officialRegions[country]?.contains(code) ?? true,
                      OfficialHolidayCatalogData.providerRegions[country]?.contains(code) ?? true else {
                    throw BetaError("The selected holiday region is invalid.")
                }
                if seen.insert(code).inserted { selected.append(Region(code: code, name: region.name)) }
            }
            guard !OfficialHolidayCatalogData.exclusiveCountries.contains(country) || selected.count <= 1 else {
                throw BetaError("The selected holiday region is invalid.")
            }
            self.country = country; self.regions = selected
            self.years = Set(years).sorted(); self.regionRequired = regionRequired
            self.includeSchool = includeSchool && (!regionRequired || !selected.isEmpty)
            self.language = HolidayService.providerLanguage(language)
            self.displayLanguage = HolidayService.normalizedLanguage(language)
        }
    }
    public struct Entry: Equatable, Sendable {
        public let start: String
        public let end: String
        public let name: String
        public let kind: String
        public let country: String
        public let nationwide: Bool
        public let regions: [String]
        public let selectedRegions: [String]
        public let regionNames: [String]
        public let regionLabel: String
        public let providerType: String
        public let temporalScope: String
        public let comment: String
        public var sourceId = ""
        public var sourceRevision = ""
        public var sourceRecordId = ""
        public var sourceScope = ""
        public var organizerValue: [String: Any] {
            var value: [String: Any] = ["von": start, "bis": end, "name": name, "art": kind, "country": country,
             "nationwide": nationwide, "regions": regions,
             "region": selectedRegions.joined(separator: ","), "regionName": regionLabel,
             "providerType": providerType, "temporalScope": temporalScope, "comment": comment]
            if !sourceId.isEmpty {
                value["sourceId"] = sourceId; value["sourceRevision"] = sourceRevision
                value["sourceRecordId"] = sourceRecordId; value["sourceScope"] = sourceScope
            }
            return value
        }
    }
    public struct Coverage: Equatable, Sendable {
        public let country: String
        public let region: String
        public let kind: String
        public let start: String
        public let end: String
        public var organizerValue: [String: Any] {
            ["country": country, "region": region, "art": kind, "von": start, "bis": end]
        }
    }
    public struct SourceState: Equatable, Sendable {
        public let country: String
        public let region: String
        public let kind: String
        public let year: Int
        public let sourceId: String
        public let sourceRevision: String
        public let status: String
        public let scope: String
        public var organizerValue: [String: Any] {
            ["country": country, "region": region, "art": kind, "year": year,
             "sourceId": sourceId, "sourceRevision": sourceRevision, "status": status, "scope": scope]
        }
    }
    public struct Result: Sendable {
        public let entries: [Entry]
        public let coverage: [Coverage]
        public var sources: [SourceState] = []
    }
    private struct GroupKey: Hashable {
        let start: String; let end: String; let name: String; let kind: String
        let providerType: String; let temporalScope: String; let comment: String
        let nationwide: Bool?
        var sourceId = ""; var sourceRevision = ""; var sourceRecordId = ""; var sourceScope = ""
        var sourceRegion = ""
    }
    private struct Group {
        var start: String; var end: String; var name: String; var kind: String
        var providerType: String; var temporalScope: String; var comment: String
        var nationwide = false; var regions = Set<String>()
        var selected = Set<String>(); var names = Set<String>()
        var sourceId = ""; var sourceRevision = ""; var sourceRecordId = ""; var sourceScope = ""
    }
    private let transport: BoundedHTTPTransport
    private let routingJSON: String
    public init(transport: BoundedHTTPTransport = URLSessionBoundedTransport()) {
        self.transport = transport; routingJSON = OfficialHolidayCatalogData.routingJson
    }
    internal init(transport: BoundedHTTPTransport, routingJSON: String) {
        self.transport = transport; self.routingJSON = routingJSON
    }
    private struct SourceProfile {
        let id: String; let revision: String; let scope: String; let kind: String
        let requiresRegion: Bool; let regions: Set<String>; let calendar: [String: Any]
    }
    /// The registry owns a country/kind even when every candidate is blocked or
    /// outside the requested scope. An unavailable selection must not try HTTP.
    private struct Routing {
        let sources: [String: Any]
        let policies: [String: [String]]
        let managedRegions: [String: Set<String>]
        let publicRegionAliases: [String: String]
        init(json: String, country: String) throws {
            let parsed = try JSONSerialization.jsonObject(with: Data(json.utf8))
            guard let root = parsed as? [String: Any], let version = root["schemaVersion"] as? NSNumber,
                  CFGetTypeID(version) != CFBooleanGetTypeID(), version.doubleValue == 1,
                  let sources = root["sources"] as? [String: Any], sources.count <= 256,
                  let policies = root["policies"] as? [[String: Any]], policies.count <= 256 else {
                throw BetaError("The holiday source registry is invalid.")
            }
            self.sources = sources
            guard let aliases = (root["publicRegionAliases"] ?? [String: Any]()) as? [String: Any] else {
                throw BetaError("The holiday source registry is invalid.")
            }
            var publicAliases: [String: String] = [:]
            for (territory, value) in aliases {
                guard HolidayService.matches(territory, "^[A-Z]{2}$"), let mappings = value as? [String: String] else {
                    throw BetaError("The holiday source registry is invalid.")
                }
                for (selectedRegion, publicRegion) in mappings {
                    let pattern = "^" + territory + "-[A-Z0-9-]{1,60}$"
                    guard HolidayService.matches(selectedRegion, pattern), HolidayService.matches(publicRegion, pattern),
                          selectedRegion != publicRegion, mappings[publicRegion] == nil else {
                        throw BetaError("The holiday source registry is invalid.")
                    }
                    if territory == country { publicAliases[selectedRegion] = publicRegion }
                }
            }
            self.publicRegionAliases = publicAliases
            var selected: [String: [String]] = [:]
            var regional: [String: Set<String>] = [:]
            for policy in policies {
                guard let policyCountry = policy["country"] as? String,
                      HolidayService.matches(policyCountry, "^[A-Z]{2}$"),
                      let kind = policy["art"] as? String, ["public-holiday", "school-holiday"].contains(kind),
                      let ids = policy["sources"] as? [String], !ids.isEmpty, ids.count <= 32,
                      Set(ids).count == ids.count, ids.allSatisfy(HolidayService.validSourceIdentifier) else {
                    throw BetaError("The holiday source registry is invalid.")
                }
                if policyCountry == country {
                    guard selected[kind] == nil else { throw BetaError("The holiday source registry is invalid.") }
                    if policy.keys.contains("managedRegions") {
                        let pattern = "^" + country + "-[A-Z0-9-]{1,60}$"
                        guard kind == "school-holiday", let owned = policy["managedRegions"] as? [String],
                              !owned.isEmpty, Set(owned).count == owned.count,
                              owned.allSatisfy({ HolidayService.matches($0, pattern) }) else {
                            throw BetaError("The holiday source registry is invalid.")
                        }
                        let scope = Set(owned)
                        for id in ids {
                            guard let profile = sources[id] as? [String: Any],
                                  let required = profile["requiresRegion"] as? NSNumber,
                                  CFGetTypeID(required) == CFBooleanGetTypeID(), required.boolValue,
                                  let regions = profile["regions"] as? [String], !regions.isEmpty,
                                  Set(regions).isSubset(of: scope) else {
                                throw BetaError("The holiday source registry is invalid.")
                            }
                        }
                        regional[kind] = scope
                    }
                    selected[kind] = ids
                }
            }
            self.policies = selected
            self.managedRegions = regional
        }
        // Ownership survives blocked sources and unpublished years.
        func owns(kind: String, region: String) -> Bool {
            guard policies[kind] != nil else { return false }
            guard let owned = managedRegions[kind] else { return true }
            return region.isEmpty || owned.contains(region)
        }
        func source(country: String, kind: String, region: String, year: Int) throws -> SourceProfile? {
            for id in policies[kind] ?? [] {
                guard let raw = sources[id] as? [String: Any], raw["status"] as? String == "verified" else { continue }
                guard raw["provider"] as? String == "official-catalog",
                      let sourceCountry = raw["country"] as? String, HolidayService.matches(sourceCountry, "^[A-Z]{2}$"),
                      let sourceKind = raw["art"] as? String, ["public-holiday", "school-holiday"].contains(sourceKind),
                      let revision = raw["revision"] as? String, HolidayService.matches(revision, "^[a-f0-9]{64}$"),
                      let scope = raw["scope"] as? String, HolidayService.validSourceIdentifier(scope),
                      let reviewedOn = raw["reviewedOn"] as? String, HolidayService.validDate(reviewedOn),
                      let requiresRegion = raw["requiresRegion"] as? NSNumber,
                      CFGetTypeID(requiresRegion) == CFBooleanGetTypeID(),
                      let regions = raw["regions"] as? [String], Set(regions).count == regions.count,
                      regions.allSatisfy({ HolidayService.matches($0, "^[A-Z0-9-]{1,64}$") && $0.hasPrefix(sourceCountry + "-") }),
                      let years = raw["years"] as? [NSNumber], !years.isEmpty,
                      years.allSatisfy({ CFGetTypeID($0) != CFBooleanGetTypeID() &&
                          $0.doubleValue == Double($0.intValue) && (1900...2200).contains($0.intValue) }),
                      let calendar = raw["calendar"] as? [String: Any] else {
                    throw BetaError("The verified holiday source is invalid.")
                }
                guard sourceCountry == country, sourceKind == kind, years.contains(where: { $0.intValue == year }),
                      !requiresRegion.boolValue || !region.isEmpty,
                      region.isEmpty || regions.contains(region) else { continue }
                return SourceProfile(id: id, revision: revision, scope: scope, kind: kind,
                    requiresRegion: requiresRegion.boolValue, regions: Set(regions), calendar: calendar)
            }
            return nil
        }
    }
    private static func validSourceIdentifier(_ value: String) -> Bool {
        matches(value, "^[A-Za-z0-9._:-]{1,128}$")
    }
    private static func entryPrecedes(_ left: Entry, _ right: Entry) -> Bool {
        let first = (left.start, left.name, left.kind, left.providerType, left.temporalScope, left.comment)
        let second = (right.start, right.name, right.kind, right.providerType, right.temporalScope, right.comment)
        if first != second { return first < second }
        return (left.sourceId, left.sourceRecordId, left.selectedRegions.joined(separator: ",")) <
            (right.sourceId, right.sourceRecordId, right.selectedRegions.joined(separator: ","))
    }
    private enum RetrievalLimit: LocalizedError {
        case deadline, bytes, entries
        var errorDescription: String? {
            switch self {
            case .deadline: return "Holiday retrieval timed out; no partial result was applied."
            case .bytes: return "The holiday service returned too much data."
            case .entries: return "The holiday service returned too many entries."
            }
        }
    }
    private static func fatalRetrievalError(_ error: Error) -> Bool {
        if error is CancellationError || error is RetrievalLimit { return true }
        if let dav = error as? DAVError, dav == .timeout || dav == .responseTooLarge { return true }
        if let url = error as? URLError, [.cancelled, .timedOut, .dataLengthExceedsMaximum].contains(url.code) { return true }
        return false
    }
    private static func matches(_ text: String, _ pattern: String) -> Bool {
        text.range(of: pattern, options: .regularExpression) != nil
    }
    // Refs #860: language is independent of the selected holiday country.
    // OpenHolidays /Languages (2026-11-29); unsupported UI languages use EN.
    private static let providerLanguages: Set<String> = [
        "BE", "BG", "CA", "CS", "DE", "EN", "ES", "ET", "EU", "FR", "GA", "GL", "HR", "HU", "IT",
        "LB", "LT", "LV", "MT", "NL", "PL", "PT", "RM", "RO", "RU", "SK", "SL", "SQ", "SR", "SV"
    ]
    private static func normalizedLanguage(_ language: String) -> String {
        let normalized = language.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        // Native callers resolve "system" before querying; retain the legacy direct-call default.
        if normalized == "SYSTEM" { return "DE" }
        return normalized.components(separatedBy: CharacterSet(charactersIn: "-_.@")).first ?? ""
    }
    private static func providerLanguage(_ language: String) -> String {
        let primary = normalizedLanguage(language)
        return providerLanguages.contains(primary) ? primary : "EN"
    }
    private static func validDate(_ text: String) -> Bool {
        guard matches(text, "^[0-9]{4}-[0-9]{2}-[0-9]{2}$") else { return false }
        let pieces = text.split(separator: "-").compactMap { Int($0) }
        guard pieces.count == 3, (1...9999).contains(pieces[0]) else { return false }
        var calendar = Calendar(identifier: .gregorian); calendar.timeZone = TimeZone(secondsFromGMT: 0)!
        let components = DateComponents(year: pieces[0], month: pieces[1], day: pieces[2])
        guard let date = calendar.date(from: components) else { return false }
        let readback = calendar.dateComponents([.year, .month, .day], from: date)
        return readback.year == components.year && readback.month == components.month && readback.day == components.day
    }
    private static func name(_ value: Any?, language: String) -> String? {
        if let text = value as? String { return text.trimmingCharacters(in: .whitespacesAndNewlines) }
        guard let values = value as? [[String: Any]] else { return nil }
        var fallback: String?
        var english: String?
        for item in values {
            guard let text = (item["text"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines),
                  !text.isEmpty else { continue }
            if fallback == nil { fallback = text }
            let code = (item["language"] as? String)?.uppercased()
            if code == language { return text }
            if code == "EN", english == nil { english = text }
        }
        return english ?? fallback
    }
    public func fetch(_ query: Query) async throws -> [Entry] {
        (try await fetchResult(query)).entries
    }
    public func fetchResult(_ query: Query) async throws -> Result {
        try Task.checkCancellation()
        if Self.officialRegions[query.country] != nil { return try Self.officialResult(query) }
        let routing = try Routing(json: routingJSON, country: query.country)
        let selections: [Region?] = query.regions.isEmpty ? [nil] : query.regions.map { Optional($0) }
        let schoolGroups = Self.schoolGroups(query.country)
        let groupSelection = query.regions.contains { schoolGroups.contains($0.code) }
        if groupSelection && !query.regions.allSatisfy({ schoolGroups.contains($0.code) }) {
            throw BetaError("The selected holiday region is invalid.")
        }
        let kinds = query.includeSchool ? [("PublicHolidays", "public-holiday"), ("SchoolHolidays", "school-holiday")]
                                       : [("PublicHolidays", "public-holiday")]
        var groups: [GroupKey: Group] = [:]
        var coverage: [Coverage] = []
        var sources: [SourceState] = []
        var onlineFailures: [Error] = []
        let mixedSources = kinds.contains { routing.policies[$0.1] != nil }
        var receivedBytes = 0
        let deadline = ProcessInfo.processInfo.systemUptime + 90
        for year in query.years {
            for (endpoint, kind) in kinds {
                // Public holidays have no school-group filter.
                let targets: [Region?] = groupSelection && kind == "public-holiday" ? [nil] : selections
                for region in targets {
                    if routing.owns(kind: kind, region: region?.code ?? "") {
                        try Task.checkCancellation()
                        guard ProcessInfo.processInfo.systemUptime < deadline else { throw RetrievalLimit.deadline }
                        guard let source = try routing.source(country: query.country, kind: kind,
                            region: region?.code ?? "", year: year) else {
                            sources.append(SourceState(country: query.country, region: region?.code ?? "", kind: kind,
                                year: year, sourceId: "", sourceRevision: "", status: "unavailable", scope: ""))
                            continue
                        }
                        let part = try Query(country: query.country, regions: region.map { [$0] } ?? [], years: [year],
                            includeSchool: kind == "school-holiday", language: query.displayLanguage)
                        let result = try Self.officialResult(part, source: source)
                        for entry in result.entries {
                            let key = GroupKey(start: entry.start, end: entry.end, name: entry.name, kind: entry.kind,
                                providerType: entry.providerType, temporalScope: entry.temporalScope, comment: entry.comment,
                                nationwide: entry.nationwide, sourceId: entry.sourceId, sourceRevision: entry.sourceRevision,
                                sourceRecordId: entry.sourceRecordId, sourceScope: entry.sourceScope,
                                sourceRegion: entry.selectedRegions.joined(separator: ","))
                            var group = groups[key] ?? Group(start: entry.start, end: entry.end, name: entry.name, kind: entry.kind,
                                providerType: entry.providerType, temporalScope: entry.temporalScope, comment: entry.comment,
                                sourceId: entry.sourceId, sourceRevision: entry.sourceRevision,
                                sourceRecordId: entry.sourceRecordId, sourceScope: entry.sourceScope)
                            group.nationwide = entry.nationwide; group.regions.formUnion(entry.regions)
                            group.selected.formUnion(entry.selectedRegions); group.names.formUnion(entry.regionNames)
                            groups[key] = group
                            guard groups.count <= 20_000 else { throw RetrievalLimit.entries }
                        }
                        coverage.append(contentsOf: result.coverage)
                        sources.append(SourceState(country: query.country, region: region?.code ?? "", kind: kind,
                            year: year, sourceId: source.id, sourceRevision: source.revision,
                            status: result.entries.isEmpty ? "unavailable" : "verified", scope: source.scope))
                        continue
                    }
                    // Refs #864/#865: preserve the legacy Polish guard.
                    if kind == "school-holiday" && query.country == "PL" && (2026...2027).contains(year) { continue }
                    let selectedCode = region?.code ?? ""
                    let regionalLegacy = routing.managedRegions[kind] != nil
                    let queryRegionCode = kind == "public-holiday" ? (routing.publicRegionAliases[selectedCode] ?? selectedCode) : selectedCode
                    let groupScope = kind == "school-holiday" && !schoolGroups.isEmpty && (groupSelection || region == nil)
                    try Task.checkCancellation()
                    let remaining = deadline - ProcessInfo.processInfo.systemUptime
                    guard remaining > 0 else { throw RetrievalLimit.deadline }
                    var url = URLComponents(string: "https://openholidaysapi.org/" + endpoint)!
                    url.queryItems = [URLQueryItem(name: "countryIsoCode", value: query.country),
                        URLQueryItem(name: "languageIsoCode", value: query.language),
                        URLQueryItem(name: "validFrom", value: String(format: "%04d-01-01", year)),
                        URLQueryItem(name: "validTo", value: String(format: "%04d-12-31", year))]
                    if region != nil {
                        let providerCode = query.country == "AT" ? Self.austrianProviderRegions[queryRegionCode] : queryRegionCode
                        guard let providerCode else { throw BetaError("The selected holiday region is invalid.") }
                        url.queryItems!.append(URLQueryItem(name: groupScope ? "groupCode" : "subdivisionCode", value: providerCode))
                    }
                    // A malformed/failed online part cannot publish its partially
                    // accumulated rows or erase another source's verified dates.
                    let previousGroups = mixedSources ? groups : nil
                    let previousCoverageCount = coverage.count
                    do {
                        let response = try await transport.send(BoundedHTTPRequest(url: url.url!,
                            headers: ["Accept": "application/json", "User-Agent": "Magnolie-Organizer-macOS/2.0.30"],
                            timeout: min(20, remaining), maximumResponseBytes: 2 * 1024 * 1024))
                        // No redirects are followed, including to a different public-data server.
                        receivedBytes += response.body.count
                        guard response.body.count <= 2 * 1024 * 1024, receivedBytes <= 16 * 1024 * 1024 else {
                            throw RetrievalLimit.bytes
                        }
                        guard response.status == 200 else { throw BetaError("Holiday retrieval failed (HTTP \(response.status)); the existing calendar was retained.") }
                        let document = try JSONSerialization.jsonObject(with: response.body)
                        let rows = (document as? [[String: Any]]) ?? ((document as? [String: Any])?["data"] as? [[String: Any]])
                        guard let rows else { throw BetaError("The holiday service returned an unreadable response.") }
                        guard rows.count <= 10_000 else { throw RetrievalLimit.entries }
                        // #860: an empty HTTP-200 response may mean that the provider has
                        // not published this year yet, so it cannot authorize cache deletion.
                        // An unfiltered Czech school response cannot certify every district.
                        var complete = !regionalLegacy && !rows.isEmpty && !(query.country == "CZ" && region == nil && kind == "school-holiday")
                        var observedGroups = Set<String>()
                        for row in rows {
                            try Task.checkCancellation()
                            guard ProcessInfo.processInfo.systemUptime < deadline else { throw RetrievalLimit.deadline }
                            let start = String((row["startDate"] as? String ?? "").prefix(10))
                            let rawEnd = String((row["endDate"] as? String ?? start).prefix(10))
                            guard Self.validDate(start), Self.validDate(rawEnd), rawEnd >= start,
                                  let title = Self.name(row["name"], language: query.language), !title.isEmpty, title.count <= 1024 else {
                                throw BetaError("The holiday service returned an invalid entry; no partial result was applied.")
                            }
                            // Refs #860: preserve bank/optional holidays, half-days and
                            // school boundary markers instead of claiming full-day leave.
                            let allowedTypes = kind == "public-holiday" ? ["Public", "Bank", "Optional"]
                                : ["School", "BackToSchool", "EndOfLessons"]
                            let rawType = row["type"] ?? (kind == "public-holiday" ? "Public" : "School")
                            let rawTemporalScope = row["temporalScope"] ?? "FullDay"
                            guard let providerType = rawType as? String, allowedTypes.contains(providerType),
                                  let temporalScope = rawTemporalScope as? String,
                                  ["FullDay", "HalfDay"].contains(temporalScope) else { complete = false; continue }
                            if let raw = row["comment"], !(raw is String) && !(raw is [[String: Any]]) {
                                complete = false; continue
                            }
                            if let comments = row["comment"] as? [[String: Any]], comments.count > 256 || comments.contains(where: {
                                !($0["text"] is String) || ($0["language"] != nil && !($0["language"] is String))
                            }) { complete = false; continue }
                            let comment = Self.name(row["comment"], language: query.language) ?? ""
                            guard comment.count <= 4096 else { complete = false; continue }
                            // Refs #855: retain tolerant rows, but never certify malformed scope metadata.
                            if !(row["endDate"] is String) { complete = false }
                            if let raw = row["nationwide"] {
                                if let number = raw as? NSNumber {
                                    if CFGetTypeID(number) != CFBooleanGetTypeID() { complete = false }
                                } else { complete = false }
                            } else { complete = false }
                            if let raw = row["subdivisions"], !(raw is [[String: Any]]) { complete = false }
                            if rawEnd < String(format: "%04d-01-01", year) || start > String(format: "%04d-12-31", year) { complete = false }
                            if let names = row["name"] as? [[String: Any]], names.contains(where: {
                                !($0["text"] is String) || ($0["language"] != nil && !($0["language"] is String))
                            }) { complete = false }
                            let key = GroupKey(start: start, end: rawEnd,
                                name: title.precomposedStringWithCompatibilityMapping.lowercased(), kind: kind,
                                providerType: providerType, temporalScope: temporalScope, comment: comment, nationwide: nil,
                                sourceRegion: regionalLegacy ? selectedCode : "")
                            var group = groups[key] ?? Group(start: start, end: rawEnd, name: title, kind: kind,
                                providerType: providerType, temporalScope: temporalScope, comment: comment)
                            var rowNationwide = false
                            if let nationwide = row["nationwide"] as? NSNumber,
                               CFGetTypeID(nationwide) == CFBooleanGetTypeID(), nationwide.boolValue { rowNationwide = true; group.nationwide = true }
                            var rowRegions = Set<String>()
                            if let subdivisions = row["subdivisions"] as? [[String: Any]] {
                                for subdivision in subdivisions {
                                    guard let rawCode = subdivision["code"] as? String else {
                                        throw BetaError("The holiday service returned invalid regional scope.")
                                    }
                                    let code = query.country == "AT" ? (Self.austrianISORegions[rawCode] ?? rawCode) : rawCode
                                    guard Self.matches(code, "^[A-Z0-9-]{1,64}$") else {
                                        throw BetaError("The holiday service returned invalid regional scope.")
                                    }
                                    if query.country == "AT" && Self.austrianProviderRegions[code] == nil { complete = false }
                                    rowRegions.insert(code)
                                }
                            }
                            if groupScope {
                                // Refs #857: explicit groups are expanded into administrative
                                // subdivisions by the provider. Both arrays are normal.
                                if row["regionalScope"] != nil && !["National", "Regional", "Local"].contains(row["regionalScope"] as? String ?? "") {
                                    complete = false
                                }
                                let rawGroups = row["groups"] ?? []
                                guard let refs = rawGroups as? [[String: Any]] else { complete = false; continue }
                                let codes = Set(refs.compactMap { $0["code"] as? String })
                                guard refs.allSatisfy({ ($0["code"] as? String).map { schoolGroups.contains($0) } == true }) else {
                                    complete = false; continue
                                }
                                let hasSubdivisions = !rowRegions.isEmpty
                                if (row["subdivisions"] != nil && !(row["subdivisions"] is [[String: Any]])) ||
                                    rowRegions.contains(where: { !$0.hasPrefix(query.country + "-") }) { complete = false; continue }
                                // Local/subdivision-only rows may survive a country query,
                                // without authorizing replacement of a school group.
                                if row["regionalScope"] as? String == "Local" || (codes.isEmpty && hasSubdivisions) {
                                    complete = false
                                    if region != nil || rowNationwide || !hasSubdivisions { continue }
                                } else {
                                    if rowNationwide {
                                        if !codes.isEmpty && codes != schoolGroups { complete = false; continue }
                                    } else if codes.isEmpty || (region.map { !codes.contains($0.code) } ?? false) {
                                        complete = false; continue
                                    }
                                    rowRegions = codes
                                    observedGroups.formUnion(codes)
                                }
                            }
                            if rowRegions.contains(where: { $0.contains("-") && !$0.hasPrefix(query.country + "-") }) { complete = false }
                            if !rowNationwide && region == nil && rowRegions.isEmpty { complete = false }
                            if !rowNationwide, region != nil, !rowRegions.isEmpty, !rowRegions.contains(where: {
                                let code = $0.contains("-") || $0 == query.country ? $0 : query.country + "-" + $0
                                return code == queryRegionCode || code.hasPrefix(queryRegionCode + "-") || queryRegionCode.hasPrefix(code + "-")
                            }) { complete = false }
                            if regionalLegacy {
                                // No nationwide or replacement authority for a sibling.
                                guard !selectedCode.isEmpty,
                                      rawEnd >= String(format: "%04d-01-01", year),
                                      start <= String(format: "%04d-12-31", year),
                                      rowRegions.allSatisfy({ $0.hasPrefix(query.country + "-") }),
                                      rowNationwide || rowRegions.contains(selectedCode) else { continue }
                                group.nationwide = false
                                rowRegions = [selectedCode]
                            }
                            if let region {
                                group.selected.insert(region.code)
                                if !region.name.isEmpty { group.names.insert(region.name) }
                                if !groupScope && !rowNationwide && rowRegions.isEmpty { rowRegions.insert(queryRegionCode) }
                            }
                            group.regions.formUnion(rowRegions)
                            groups[key] = group
                            guard groups.count <= 20_000 else { throw RetrievalLimit.entries }
                        }
                        // A successful HTTP response alone is not evidence that all
                        // requested school calendars were supplied.
                        if groupScope {
                            let required = region.map { Set([$0.code]) } ?? schoolGroups
                            if !required.isSubset(of: observedGroups) { complete = false }
                        }
                        if complete {
                            coverage.append(Coverage(country: query.country, region: region?.code ?? "", kind: kind,
                                start: String(format: "%04d-01-01", year), end: String(format: "%04d-12-31", year)))
                        }
                    } catch {
                        try Task.checkCancellation()
                        guard ProcessInfo.processInfo.systemUptime < deadline else { throw RetrievalLimit.deadline }
                        guard mixedSources, !Self.fatalRetrievalError(error), let previousGroups else { throw error }
                        groups = previousGroups
                        coverage.removeSubrange(previousCoverageCount..<coverage.count)
                        sources.append(SourceState(country: query.country, region: region?.code ?? "", kind: kind,
                            year: year, sourceId: "openholidays", sourceRevision: "", status: "failed", scope: ""))
                        onlineFailures.append(error)
                    }
                }
            }
        }
        if !groups.values.contains(where: { !$0.sourceId.isEmpty }), let failure = onlineFailures.first { throw failure }
        let entries = groups.values.map { value in
            let names = value.names.sorted()
            var title = value.name
            var regionLabel = names.first ?? ""
            if query.regions.count > 1 && !names.isEmpty {
                let allNames = Set(query.regions.map { $0.name })
                let label: String
                if groupSelection {
                    label = names.joined(separator: ", ")
                } else if value.names == allNames {
                    label = query.language == "DE" ? (query.country == "CH" ? "alle Kantone" : "alle Bundesländer")
                        : (query.country == "CH" ? "all cantons" : "all states")
                } else if names.count > allNames.count / 2 {
                    label = (query.language == "DE" ? "alle außer " : "all except ") + allNames.subtracting(value.names).sorted().joined(separator: ", ")
                } else { label = names.joined(separator: ", ") }
                title += " (" + label + ")"
                regionLabel = label
            }
            return Entry(start: value.start, end: value.end, name: title, kind: value.kind,
                  country: query.country, nationwide: value.nationwide, regions: value.regions.sorted(),
                  selectedRegions: value.selected.sorted(), regionNames: value.names.sorted(), regionLabel: regionLabel,
                  providerType: value.providerType, temporalScope: value.temporalScope, comment: value.comment,
                  sourceId: value.sourceId, sourceRevision: value.sourceRevision,
                  sourceRecordId: value.sourceRecordId, sourceScope: value.sourceScope)
        }.sorted(by: Self.entryPrecedes)
        try Task.checkCancellation()
        guard ProcessInfo.processInfo.systemUptime < deadline else { throw RetrievalLimit.deadline }
        return Result(entries: entries, coverage: coverage, sources: sources)
    }

    /// This is positive source data plus narrowly certified replacement scopes.
    /// Known school periods remain useful even when no whole school year is certified.
    private static func officialResult(_ query: Query, source: SourceProfile? = nil) throws -> Result {
        func require(_ condition: Bool) throws {
            if !condition { throw BetaError("The holiday service returned an unreadable response.") }
        }
        let calendar: [String: Any]
        let expectedRegions: Set<String>
        if let source {
            calendar = source.calendar; expectedRegions = source.regions
        } else {
            let parsed = try JSONSerialization.jsonObject(with: Data(OfficialHolidayCatalogData.json.utf8))
            guard let root = parsed as? [String: Any], let version = root["schemaVersion"] as? NSNumber,
              CFGetTypeID(version) != CFBooleanGetTypeID(), version.doubleValue == 2,
              let countries = root["countries"] as? [String: Any],
              let selected = countries[query.country] as? [String: Any],
              let regions = officialRegions[query.country] else {
                throw BetaError("The holiday service returned an unreadable response.")
            }
            calendar = selected; expectedRegions = regions
        }
        guard let regionCodes = calendar["regions"] as? [String], Set(regionCodes) == expectedRegions,
              let rows = calendar["entries"] as? [[String: Any]], rows.count <= 20_000 else {
            throw BetaError("The holiday service returned an unreadable response.")
        }
        func years(_ key: String) throws -> Set<Int> {
            guard let values = calendar[key] as? [NSNumber] else {
                throw BetaError("The holiday service returned an unreadable response.")
            }
            try require(values.allSatisfy { CFGetTypeID($0) != CFBooleanGetTypeID() &&
                $0.doubleValue == Double($0.intValue) && (1900...2200).contains($0.intValue) })
            return Set(values.map { $0.intValue })
        }
        func coverageMap(_ prefix: String) throws -> [String: Set<Int>] {
            let available = try years(prefix + "Years")
            guard let scopes = calendar[prefix + "Coverage"] as? [String: [NSNumber]] else {
                throw BetaError("The holiday service returned an unreadable response.")
            }
            var result: [String: Set<Int>] = [:]
            for (scope, values) in scopes {
                try require((scope.isEmpty || expectedRegions.contains(scope)) && values.allSatisfy {
                    CFGetTypeID($0) != CFBooleanGetTypeID() && $0.doubleValue == Double($0.intValue) &&
                    available.contains($0.intValue)
                })
                result[scope] = Set(values.map { $0.intValue })
            }
            return result
        }
        let publicYears = try coverageMap("public"), schoolYears = try coverageMap("school")
        func localized(_ row: [String: Any], _ singular: String, _ plural: String) throws -> String {
            guard let canonical = row[singular] as? String, canonical.count <= 4096 else {
                throw BetaError("The holiday service returned an unreadable response.")
            }
            var choices: [String: String] = [:]
            if let value = row[plural] {
                guard let translations = value as? [String: String], translations.values.allSatisfy({ $0.count <= 4096 }) else {
                    throw BetaError("The holiday service returned an unreadable response.")
                }
                for (language, text) in translations { choices[language.uppercased()] = text.trimmingCharacters(in: .whitespacesAndNewlines) }
            }
            if let chosen = choices[query.displayLanguage], !chosen.isEmpty { return chosen }
            if let english = choices["EN"], !english.isEmpty { return english }
            return canonical.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        var groups: [GroupKey: Group] = [:]
        var sourceRecords = Set<String>()
        for row in rows {
            try Task.checkCancellation()
            guard let start = row["von"] as? String, let end = row["bis"] as? String,
                  validDate(start), validDate(end), end >= start, row["country"] as? String == query.country,
                  let kind = row["art"] as? String, let providerType = row["providerType"] as? String,
                  let temporalScope = row["temporalScope"] as? String,
                  let nationwideValue = row["nationwide"] as? NSNumber,
                  CFGetTypeID(nationwideValue) == CFBooleanGetTypeID(),
                  let regions = row["regions"] as? [String], Set(regions).isSubset(of: expectedRegions) else {
                throw BetaError("The holiday service returned an unreadable response.")
            }
            try require((kind == "public-holiday" && ["Public", "Bank", "Optional", "Observance"].contains(providerType) ||
                         kind == "school-holiday" && ["School", "BackToSchool", "EndOfLessons"].contains(providerType)) &&
                        ["FullDay", "HalfDay", "PartDay"].contains(temporalScope))
            let recordID: String
            if let source {
                guard kind == source.kind, let id = row["sourceRecordId"] as? String, validSourceIdentifier(id),
                      sourceRecords.insert(id).inserted else {
                    throw BetaError("The verified holiday source is invalid.")
                }
                recordID = id
            } else { recordID = "" }
            let nationwide = nationwideValue.boolValue
            try require(nationwide ? (regions.isEmpty || source?.requiresRegion == true && Set(regions) == expectedRegions) : !regions.isEmpty)
            let title = try localized(row, "name", "names"), comment = try localized(row, "comment", "comments")
            try require(!title.isEmpty && title.count <= 1024)
            guard (kind != "school-holiday" || query.includeSchool), query.years.contains(where: {
                start <= String(format: "%04d-12-31", $0) && end >= String(format: "%04d-01-01", $0)
            }) else { continue }
            let selected = query.regions.filter { nationwide || regions.contains($0.code) }
            if !query.regions.isEmpty && selected.isEmpty { continue }
            let boundToSelection = source?.requiresRegion == true
            if boundToSelection { try require(selected.count == 1) }
            let effectiveNationwide = boundToSelection ? false : nationwide
            let effectiveRegions = boundToSelection ? selected.map { $0.code } : regions
            let key = GroupKey(start: start, end: end, name: title, kind: kind,
                providerType: providerType, temporalScope: temporalScope, comment: comment, nationwide: effectiveNationwide,
                sourceId: source?.id ?? "", sourceRevision: source?.revision ?? "",
                sourceRecordId: recordID, sourceScope: source?.scope ?? "",
                sourceRegion: boundToSelection ? selected[0].code : "")
            var group = groups[key] ?? Group(start: start, end: end, name: title, kind: kind,
                providerType: providerType, temporalScope: temporalScope, comment: comment,
                sourceId: source?.id ?? "", sourceRevision: source?.revision ?? "",
                sourceRecordId: recordID, sourceScope: source?.scope ?? "")
            group.nationwide = effectiveNationwide
            group.regions.formUnion(effectiveRegions)
            group.selected.formUnion(selected.map { $0.code })
            group.names.formUnion(selected.compactMap { $0.name.isEmpty ? nil : $0.name })
            groups[key] = group
        }
        let entries = groups.values.map { value in
            Entry(start: value.start, end: value.end, name: value.name, kind: value.kind,
                country: query.country, nationwide: value.nationwide, regions: value.regions.sorted(),
                selectedRegions: value.selected.sorted(), regionNames: value.names.sorted(),
                regionLabel: value.names.sorted().joined(separator: ", "),
                providerType: value.providerType, temporalScope: value.temporalScope, comment: value.comment,
                sourceId: value.sourceId, sourceRevision: value.sourceRevision,
                sourceRecordId: value.sourceRecordId, sourceScope: value.sourceScope)
        }.sorted(by: entryPrecedes)
        var coverage: [Coverage] = []
        let targets = query.regions.isEmpty ? [""] : query.regions.map { $0.code }
        for target in targets {
            // Only an explicitly certified scope/year can replace old dates.
            for (kind, byScope) in [("public-holiday", publicYears), ("school-holiday", schoolYears)] {
                if let source, kind != source.kind { continue }
                if kind == "school-holiday" && !query.includeSchool { continue }
                let published = byScope[target] ?? []
                for year in query.years where published.contains(year) {
                    coverage.append(Coverage(country: query.country, region: target, kind: kind,
                        start: String(format: "%04d-01-01", year), end: String(format: "%04d-12-31", year)))
                }
            }
        }
        try Task.checkCancellation()
        return Result(entries: entries, coverage: coverage)
    }
}
