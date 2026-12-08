import Foundation

// Controlled host for the extracted remote-absence branch, not BetaCore or a DAV server.
// The planner's actual legacy projection is exercised with sorted JSON as a digest double.
enum Domain: String { case appointment, task, anniversary }
struct Item { let domain: Domain, index: Int, key: String, value: [String: Any] }
struct Entry { let format: String, localHash: String }
struct Desired { let domain: Domain, value: [String: Any] }
struct Source { let uid = "calendar:fixture" }
struct BetaError: Error { init(_ s: String) {} }
enum DAVCalendarSnapshot { typealias Kind = Domain }
enum DAVSyncBaseline {
    static let format = "native-calendar-1"
    private static let appointmentFields = ["datum", "endDatum", "zeit", "endZeit", "titel", "notiz", "kategorien",
        "vertraulich", "vorlaeufig", "kostenstelle", "kunde", "individuelleErinnerungTage", "standardErinnerung", "wiederholung"]
    private static let taskFields = ["titel", "faellig", "startDatum", "startZeit", "faelligZeit", "prio", "erledigt", "notiz",
        "erinnern", "individuelleErinnerungTage", "elternUid", "reihenfolge", "icsRoundtrip"]
    public static func linuxCompatibilityHash(_ record: [String: Any], kind: DAVCalendarSnapshot.Kind) throws -> String {
        guard kind != .anniversary else { throw BetaError("Linux anniversary DAV baselines are not defined.") }
        var fields = kind == .appointment ? appointmentFields + ["icsRoundtrip", "icsKomplex", "icsSerienUid", "icsSequence"] : taskFields
        if kind == .appointment { fields += ["icsTimezones", "icsRangeOverrides", "icsAusnahmeTermine", "icsStatus"] }
        var projection: [String: Any] = [:]
        for key in fields { projection[key] = record[key] ?? NSNull() }
        if kind == .appointment {
            for key in ["icsTimezones", "icsRangeOverrides", "icsAusnahmeTermine", "icsStatus"] {
                if let list = projection[key] as? [Any], list.isEmpty { projection[key] = NSNull() }
                if let text = projection[key] as? String, text.isEmpty { projection[key] = NSNull() }
                if let dict = projection[key] as? [String: Any], dict.isEmpty { projection[key] = NSNull() }
                if let number = projection[key] as? NSNumber, number.doubleValue == 0 { projection[key] = NSNull() }
            }
            projection["wiederholung"] = recurrence(record["wiederholung"])
        }
        return try digest(projection)
    }
    private static func recurrence(_ value: Any?) -> [String: Any] {
        let input = value as? [String: Any] ?? [:]
        var result: [String: Any] = [:]
        for key in ["art", "bis", "intervall", "ordinal", "wochentag", "daten"] { if let value = input[key] { result[key] = value } }
        return result
    }
    private static func digest(_ value: Any) throws -> String {
        // Equality-only double, not the product's canonical SHA-256 implementation.
        String(decoding: try JSONSerialization.data(withJSONObject: value, options: [.sortedKeys]), as: UTF8.self)
    }
    static func hash(_ record: [String: Any], kind: Domain) throws -> String {
        // Native hash double covers title and color, enough to distinguish these fixtures.
        try digest(["titel":record["titel"] ?? NSNull(), "akzentFarbe":record["akzentFarbe"] ?? NSNull()])
    }
}
func text(_ value: [String: Any], _ key: String) -> String { value[key] as? String ?? "" }
func hash(_ value: [String: Any], _ domain: Domain, format: String) throws -> String {
    format == DAVSyncBaseline.format ? try DAVSyncBaseline.hash(value, kind: domain) : try DAVSyncBaseline.linuxCompatibilityHash(value, kind: domain)
}
func probe(_ record: [String: Any], _ domain: Domain, _ entry: Entry?, _ additiveMode: Bool) throws -> (row: [String: Any]?, creates: Int, held: [Entry]) {
    let source = Source(), item = Item(domain: domain, index: 0, key: "k", value: record)
    let base = entry.map { ["k": $0] } ?? [:]
    var output: [String: [[String: Any]?]] = [domain.rawValue: [record]], desired: [String: Desired] = [:], insertKeys = Set<String>()
    var preservedLegacyAbsences: [Entry] = []
    func additive(_ domain: Domain) -> Bool { additiveMode }
    func bound(_ input: [String: Any]) -> [String: Any] {
        var value = input; value["syncKalenderUid"] = source.uid; value["sync"] = false; return value
    }
    for _ in 0..<1 {
        if false { fatalError("remote-present path intentionally out of scope") }
        // EXTRACTED_BRANCH_START
            else if !additive(item.domain), let entry = base[item.key], try hash(item.value, item.domain, format: entry.format) == entry.localHash {
                if entry.format != DAVSyncBaseline.format {
                    preservedLegacyAbsences.append(entry)
                    continue
                }
                var value = item.value, bindings = value["syncQuellen"] as? [String: Any] ?? [:]
                bindings.removeValue(forKey: source.uid)
                if bindings.isEmpty { output[item.domain.rawValue]![item.index] = nil }
                else { value["syncQuellen"] = bindings; let owner = text(value, "syncKalenderUid"); value["syncKalenderUid"] = bindings[owner] != nil ? owner : bindings.keys.sorted().first!; value.removeValue(forKey: "davHref"); value.removeValue(forKey: "davEtag"); output[item.domain.rawValue]![item.index] = value }
            } else {
                let value = bound(item.value); output[item.domain.rawValue]![item.index] = value
                desired[item.key] = Desired(domain: item.domain, value: value); insertKeys.insert(item.key)
            }
        // EXTRACTED_BRANCH_END
    }
    return (output[domain.rawValue]![0], insertKeys.count, preservedLegacyAbsences)
}
var passed = 0, failed = 0
func check(_ name: String, _ ok: Bool) { if ok { passed += 1; print("PASS \(name)") } else { failed += 1; print("FAIL \(name)") } }
for domain in [Domain.appointment, .task] {
    let format = domain == .task ? "linux-1" : "linux-calendar-2"
    for multi in [false, true] {
        let src = Source().uid
        var bindings: [String: Any] = [src: ["etag":"\"v1\"", "id":"https://calendar.example.test/cal/item.ics"]]
        if multi { bindings["other"] = ["etag":"\"other\""] }
        let original: [String: Any] = ["uid":"synthetic", "titel":"Original", "sync":true,"syncKalenderUid":src, "syncQuellen":bindings, "davHref":"https://calendar.example.test/cal/item.ics", "davEtag":"\"v1\"", "icsRoundtrip":["X-OPAQUE:preserve"]]
        let legacy = Entry(format:format, localHash: try hash(original, domain, format:format))
        let native = Entry(format:DAVSyncBaseline.format, localHash: try hash(original, domain, format:DAVSyncBaseline.format))
        var edited = original; edited["akzentFarbe"] = "#112233"
        let name = "\(domain.rawValue)/multi=\(multi)"
        check(name+" legacy fingerprint unchanged", try hash(edited, domain, format:format) == legacy.localHash)
        let r = try probe(edited, domain, legacy, false)
        check(name+" legacy absence preserves record", r.row?["akzentFarbe"] as? String == "#112233")
        check(name+" legacy absence keeps source and ETag", r.row?["syncKalenderUid"] as? String == src && r.row?["davEtag"] as? String == "\"v1\"")
        check(name+" legacy absence retains baseline", r.held.count == 1 && r.held.first?.localHash == legacy.localHash && r.held.first?.format == format)
        check(name+" no new write", r.creates == 0)
        let pristine = try probe(original, domain, legacy, false)
        check(name+" ambiguous pristine legacy record also retained", pristine.row != nil && pristine.held.count == 1 && pristine.creates == 0)
        let repeatResult = try probe(r.row ?? edited, domain, r.held.first ?? legacy, false)
        check(name+" next absent snapshot remains quarantined", repeatResult.row?["akzentFarbe"] as? String == "#112233" && repeatResult.held.count == 1 && repeatResult.creates == 0)
        let clean = try probe(original, domain, native, false)
        check(name+" native clean deletion unchanged", clean.held.isEmpty && clean.creates == 0 && (multi ? clean.row?["syncKalenderUid"] as? String == "other" : clean.row == nil))
        let dirty = try probe(edited, domain, native, false)
        check(name+" native color edit conditional-create path unchanged", dirty.creates == 1 && dirty.held.isEmpty && dirty.row?["akzentFarbe"] as? String == "#112233")
        var dirtyLegacy = edited; dirtyLegacy["titel"] = "Local edit"
        let knownEdit = try probe(dirtyLegacy, domain, legacy, false)
        check(name+" tracked legacy edit create path unchanged", knownEdit.creates == 1 && knownEdit.held.isEmpty)
        let restore = try probe(edited, domain, legacy, true)
        check(name+" additive restore unchanged", restore.creates == 1 && restore.held.isEmpty)
        let unbound = try probe(edited, domain, nil, false)
        check(name+" no baseline create unchanged", unbound.creates == 1 && unbound.held.isEmpty)
    }
}
print("TOTAL \(passed)/\(passed+failed) passed; \(failed) failed")
exit(failed == 0 ? 0 : 1)
