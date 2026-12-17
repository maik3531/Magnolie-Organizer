import Foundation
import CoreFoundation
import CryptoKit

/// A separate receipt for a verified detached-calendar notification attempt.
/// The caller owns the profile lease and verifies the current saved book before
/// reserving; the file records hashes and attempt times, never calendar text.
public struct CalendarReminderReceiptRequest {
    public let revision: String
    public let id: String
    public let at: Int64
    public let mode: String

    public init(_ fields: [String: Any]) throws {
        guard Set(fields.keys) == ["revision", "id", "at", "mode"],
              let revision = fields["revision"] as? String, Self.isDigest(revision),
              let id = fields["id"] as? String, Self.isIdentity(id),
              let at = Self.integer(fields["at"]), (1...253_402_300_799_999).contains(at),
              let mode = fields["mode"] as? String, Self.isAlarmMode(mode) else {
            throw BetaError("Invalid calendar reminder receipt request.")
        }
        self.revision = revision
        self.id = id
        self.at = at
        self.mode = mode
    }

    public static func revision(of plain: String) -> String {
        hash(Data(plain.utf8))
    }

    struct Occurrence {
        let id: String
        let source: String
        let wire: String
        let rid: String
        let coordinate: ICalendarImport.DetachedRepairCoordinate
    }

    static func occurrence(_ row: [String: Any], allowConfidential: Bool, includeCancelled: Bool = false) -> Occurrence? {
        guard let id = row["id"] as? String, isIdentity(id), !id.hasPrefix("custom:"),
              let source = row["icsQuelleId"] as? String, isIdentity(source),
              let wire = row["icsSerienUid"] as? String, isIdentity(wire),
              let raw = row["icsRoundtrip"] as? [String],
              includeCancelled || (row["icsStatus"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines).uppercased() != "CANCELLED" else {
            return nil
        }
        let ids = raw.filter { $0.uppercased().hasPrefix("RECURRENCE-ID:") || $0.uppercased().hasPrefix("RECURRENCE-ID;") }
        let wireIDs = raw.filter { $0.uppercased().hasPrefix("UID:") || $0.uppercased().hasPrefix("UID;") }
        guard ids.count == 1, let rid = ids.first, isIdentity(rid, maximum: 8192),
              let coordinate = try? ICalendarImport.detachedRepairCoordinate(rid),
              wireIDs.isEmpty || (wireIDs.count == 1 && wireIDs[0].prefix(4).uppercased() == "UID:" &&
                                  Data(wireIDs[0].dropFirst(4).utf8) == Data(wire.utf8)) else {
            return nil
        }
        var depth = 0
        for line in raw {
            let upper = line.uppercased()
            if upper.hasPrefix("BEGIN:") { depth += 1 }
            else if upper.hasPrefix("END:") {
                depth -= 1
                if depth < 0 { return nil }
            } else if depth != 0 && (upper.hasPrefix("RECURRENCE-ID:") || upper.hasPrefix("RECURRENCE-ID;")) {
                return nil
            }
        }
        guard depth == 0 else { return nil }
        if raw.contains(where: {
            let line = $0.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
            return (!includeCancelled && line == "STATUS:CANCELLED") ||
                (!allowConfidential && ["CLASS:PRIVATE", "CLASS:CONFIDENTIAL"].contains(line))
        }) || (!allowConfidential && enabled(row["vertraulich"])) { return nil }
        return Occurrence(id: id, source: source, wire: wire, rid: rid, coordinate: coordinate)
    }

    /// Identify every exact saved local copy. The native bridge independently
    /// asks the current projected calendar to prove the actual due coordinates
    /// against its acknowledged revision before using this proof.
    public func reservation(in saved: String) throws -> CalendarReminderReservation {
        guard Self.revision(of: saved) == revision else { throw BetaError("The calendar reminder book changed.") }
        let book = try Document.plain(saved)
        let preferences = book["einstellungen"] as? [String: Any]
        let reminder = preferences?["erinnerung"] as? [String: Any]
        let security = preferences?["sicherheit"] as? [String: Any]
        guard Self.enabled(reminder?["an"]), let rows = book["termine"] as? [[String: Any]] else {
            throw BetaError("Calendar reminders are unavailable.")
        }
        let allowConfidential = Self.enabled(security?["vertraulicheErinnerungen"])
        let matching = rows.filter { ($0["id"] as? String).map { Data($0.utf8) == Data(id.utf8) } == true }
        guard matching.count == 1, let row = matching.first,
              let original = Self.occurrence(row, allowConfidential: allowConfidential) else {
            throw BetaError("The exact saved calendar reminder was not found.")
        }
        let epoch = book["syncEpoch"] as? String ?? ""
        guard epoch.utf8.count <= 2048 else { throw BetaError("Invalid calendar reminder book identity.") }
        let family = Self.family(epoch: epoch, occurrence: original)
        let content = try Self.copyContent(row)
        var anchors = Set<String>()
        for row in rows {
            guard let source = row["icsQuelleId"] as? String, Data(source.utf8) == Data(original.source.utf8),
                  let wire = row["icsSerienUid"] as? String, Data(wire.utf8) == Data(original.wire.utf8),
                  let copy = Self.occurrence(row, allowConfidential: allowConfidential),
                  Data(copy.rid.utf8) == Data(original.rid.utf8),
                  try Self.copyContent(row) == content else { continue }
            anchors.insert(Self.anchor(family: family, id: copy.id))
        }
        guard !anchors.isEmpty, anchors.count <= 1024 else { throw BetaError("Too many calendar reminder copies.") }
        return CalendarReminderReservation(family: family, anchors: anchors, at: at, mode: mode)
    }

    private static func copyContent(_ row: [String: Any]) throws -> Data {
        var content = row
        content.removeValue(forKey: "id")
        return try JSONSerialization.data(withJSONObject: content, options: [.sortedKeys])
    }

    static func isDigest(_ text: String) -> Bool {
        text.utf8.count == 64 && text.utf8.allSatisfy { (48...57).contains($0) || (97...102).contains($0) }
    }

    static func integer(_ value: Any?) -> Int64? {
        guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID(),
              number.doubleValue.isFinite, abs(number.doubleValue) <= 9_007_199_254_740_991,
              Double(number.int64Value) == number.doubleValue else { return nil }
        return number.int64Value
    }

    private static func enabled(_ value: Any?) -> Bool {
        guard let value = value as? NSNumber, CFGetTypeID(value) == CFBooleanGetTypeID() else { return false }
        return value.boolValue
    }

    static func hash(_ value: Data) -> String {
        SHA256.hash(data: value).map { String(format: "%02x", $0) }.joined()
    }

    static func family(epoch: String, occurrence: Occurrence) -> String {
        hash(OpaqueUTF8Identity(parts: ["macos-calendar-family-v1", epoch, occurrence.source,
                                       occurrence.wire, occurrence.rid]).bytes)
    }

    static func anchor(family: String, id: String) -> String {
        hash(OpaqueUTF8Identity(parts: ["macos-calendar-local-v1", family, id]).bytes)
    }

    private static func isIdentity(_ value: String, maximum: Int = 2048) -> Bool {
        let bytes = value.utf8
        return !bytes.isEmpty && bytes.count <= maximum && !bytes.contains { $0 < 32 || $0 == 127 }
    }

    private static func isAlarmMode(_ value: String) -> Bool {
        if ["absolute", "standard", "individual"].contains(value) { return true }
        for prefix in ["alarm-start-", "alarm-end-"] where value.hasPrefix(prefix) {
            let raw = String(value.dropFirst(prefix.count))
            // Match the editable alarm range in the shared calendar.
            guard let minutes = Int(raw), (0...525_600).contains(minutes), String(minutes) == raw else { return false }
            return true
        }
        return false
    }
}

public struct CalendarReminderReservation {
    let family: String
    let anchors: Set<String>
    let at: Int64
    let mode: String

    func key(for anchor: String) -> String {
        CalendarReminderReceiptRequest.hash(
            OpaqueUTF8Identity(parts: ["macos-calendar-receipt-v2", anchor, String(at), mode]).bytes)
    }

    var keys: [String] { anchors.map(key(for:)).sorted() }
}

public final class CalendarReminderReceiptStore {
    private let file: URL
    private let write: (Data, URL) throws -> Void
    private var poisoned = false
    private static let limit = 16 * 1024 * 1024
    private let repairAliases: CalendarRepairAliases

    public convenience init(directory: URL) {
        self.init(directory: directory, write: { try AtomicStore.write($0, to: $1) })
    }

    internal init(directory: URL, write: @escaping (Data, URL) throws -> Void) {
        file = Self.path(in: directory)
        repairAliases = CalendarRepairAliases(directory: directory)
        self.write = write
    }

    /// Record every same-occurrence local alias before submitting to the OS.
    /// A lost OS reply never revokes the reservation. Old attempts leave the
    /// ledger only after the reminder window and allowed replay have expired.
    public func reserve(_ proof: CalendarReminderReservation, now: Int64) throws -> String? {
        let previous = try repairAliases.lookup(family: proof.family, current: proof.anchors)
        return try reserve(keys: proof.keys, previous: previous.map(proof.key(for:)), now: now)
    }

    internal func reserve(keys: [String], previous: [String] = [], now: Int64) throws -> String? {
        guard !poisoned, let first = keys.first, keys.count <= 1024, Set(keys).count == keys.count,
              keys.allSatisfy(CalendarReminderReceiptRequest.isDigest), (1...253_402_300_799_999).contains(now) else {
            throw BetaError("Calendar reminder receipt state is unavailable.")
        }
        let (previousBytes, previousAttempts) = try Self.readState(file)
        var reported = previousAttempts
        let already = (keys + previous).compactMap { reported[$0] }.min()
        if keys.allSatisfy({ reported[$0] != nil }) { return nil }
        let current = Set(keys)
        let cutoff = now - 10 * 86_400_000
        reported = reported.filter { $0.value >= cutoff || current.contains($0.key) }
        for key in keys where reported[key] == nil { reported[key] = already ?? now }
        guard reported.count <= 100_000, try AtomicStore.read(file, maximumBytes: Self.limit) == previousBytes else {
            throw BetaError("Calendar reminder receipt state changed or is full.")
        }
        let output = try JSONSerialization.data(withJSONObject: ["version": 1, "reported": reported], options: [.sortedKeys])
        do {
            try write(output, file)
            guard try AtomicStore.read(file, maximumBytes: Self.limit) == output else {
                throw BetaError("Calendar reminder receipt readback failed.")
            }
        } catch { poisoned = true; throw error }
        return already == nil ? first : nil
    }

    static func stateRevision(in directory: URL) throws -> String {
        let (bytes, _) = try readState(path(in: directory))
        return bytes.map(CalendarReminderReceiptRequest.hash) ?? ""
    }

    private static func path(in directory: URL) -> URL {
        directory.appendingPathComponent("detached-calendar-reminders.json")
    }

    private static func readState(_ file: URL) throws -> (Data?, [String: Int64]) {
        let previousBytes = try AtomicStore.read(file, maximumBytes: limit)
        var reported: [String: Int64] = [:]
        if let previousBytes {
            guard let text = String(data: previousBytes, encoding: .utf8) else {
                throw BetaError("Calendar reminder receipt state is damaged.")
            }
            let root = try Document.object(text)
            guard Set(root.keys) == ["version", "reported"], CalendarReminderReceiptRequest.integer(root["version"]) == 1,
                  let rows = root["reported"] as? [String: Any], rows.count <= 100_000 else {
                throw BetaError("Calendar reminder receipt state is damaged.")
            }
            for (key, value) in rows {
                guard CalendarReminderReceiptRequest.isDigest(key),
                      let stamp = CalendarReminderReceiptRequest.integer(value), (1...253_402_300_799_999).contains(stamp) else {
                    throw BetaError("Calendar reminder receipt state is damaged.")
                }
                reported[key] = stamp
            }
        }
        return (previousBytes, reported)
    }
}
