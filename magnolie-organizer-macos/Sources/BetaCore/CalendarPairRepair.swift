import Foundation
import CoreFoundation

/// A local repair candidate. Preparation is read-only and the approval is scoped
/// to the loaded profile, its exact bytes and these two stored records.
public struct CalendarPairRepair {
    public let title: String
    public let date: String
    public let time: String

    private let store: AtomicStore
    private let encryption: Encryption?
    private let before: Data
    internal let candidatePlain: String
    private let family: String
    private let survivor: String
    private let removed: String

    public struct Committed {
        public let plain: String
        public let envelope: String?
    }

    public static func recover(store: AtomicStore) throws {
        try aliases(for: store).recover(store: store)
    }

    public static func prepare(store: AtomicStore, loadedPlain: String, encryption: Encryption?,
                               authenticatedOrigin: NativeBookRestore.AuthenticatedOrigin?) throws -> CalendarPairRepair? {
        let book = try Document.plain(loadedPlain)
        guard let plan = try plan(book),
              let before = try store.restoreSnapshotBytes() else { return nil }
        try NativeBookRestore.verifyCalendarRepairSource(store: store, original: before, plain: loadedPlain,
                                                         encryption: encryption, authenticatedOrigin: authenticatedOrigin)
        return CalendarPairRepair(title: text(plan.retained, "titel"), date: text(plan.retained, "datum"),
            time: text(plan.retained, "zeit"), store: store, encryption: encryption, before: before,
            candidatePlain: try Document.encode(plan.book),
            family: plan.family, survivor: plan.survivor, removed: plan.removed)
    }

    public func commit() throws -> Committed {
        try commit(writeCheckpoint: { _ in })
    }

    internal func commit(writeCheckpoint: (String) throws -> Void) throws -> Committed {
        guard try store.restoreSnapshotBytes() == before,
              let source = String(data: before, encoding: .utf8),
              (try Document.object(source)["magnolie"] as? String == "magnolie-verschluesselt") == (encryption != nil) else {
            throw BetaError("The calendar repair approval no longer applies.")
        }
        let output = try encryption?.encrypt(candidatePlain) ?? candidatePlain
        let transition = Self.aliases(for: store)
        let backup = try store.checkpoint()
        guard try AtomicStore.read(backup) == before else { throw BetaError("Calendar repair backup verification failed.") }
        try transition.stage(store: store, before: before, after: output, family: family, survivor: survivor, removed: removed)
        try store.commit(output, preservingCurrent: false, writeCheckpoint: writeCheckpoint)
        guard try store.restoreSnapshotBytes() == Data(output.utf8),
              Data((try encryption?.openSnapshot(output) ?? output).utf8) == Data(candidatePlain.utf8) else {
            throw BetaError("The repaired calendar book could not be read back.")
        }
        try transition.recover(store: store)
        return Committed(plain: candidatePlain, envelope: encryption == nil ? nil : output)
    }

    private static func aliases(for store: AtomicStore) -> CalendarRepairAliases {
        CalendarRepairAliases(directory: store.file.deletingLastPathComponent())
    }

    private typealias Row = [String: Any]
    private typealias Occurrence = CalendarReminderReceiptRequest.Occurrence
    private struct Plan {
        let book: Row
        let retained: Row
        let family: String
        let survivor: String
        let removed: String
    }

    private static func plan(_ book: Row) throws -> Plan? {
        guard let rows = book["termine"] as? [Row], let tasks = book["aufgaben"] as? [Row] else { return nil }
        let byID = Dictionary(grouping: rows.indices) { OpaqueUTF8Identity(text(rows[$0], "id")) }
        let byUID = Dictionary(grouping: rows.indices) { OpaqueUTF8Identity(text(rows[$0], "uid")) }
        let bySeries = Dictionary(grouping: rows.indices) { series(rows[$0]) }
        let groups = Dictionary(grouping: rows.indices.compactMap { index -> (Int, Occurrence)? in
            CalendarReminderReceiptRequest.occurrence(rows[index], allowConfidential: true, includeCancelled: true).map { (index, $0) }
        }) { OpaqueUTF8Identity(parts: [$0.1.source, $0.1.wire, $0.1.rid]) }
        var result: Plan?
        for pair in groups.values where pair.count == 2 {
            let (first, original) = pair[0], (second, duplicate) = pair[1]
            let identity = OpaqueUTF8Identity(original.id), otherID = OpaqueUTF8Identity(duplicate.id)
            let uid = text(rows[first], "uid"), otherUID = text(rows[second], "uid")
            guard identity != otherID, byID[identity]?.count == 1, byID[otherID]?.count == 1,
                  !uid.isEmpty, !otherUID.isEmpty,
                  let ordering = try repairOrder(first: first, second: second, uid: uid, otherUID: otherUID,
                                                 occurrence: original, byUID: byUID),
                  (bySeries[series(rows[first])] ?? []).allSatisfy({
                      $0 == first || $0 == second || isIndependent(rows[$0], from: original)
                  }) else { continue }
            let keep = ordering.0, remove = ordering.1
            let kept = rows[keep], removed = rows[remove]
            let retainedID = text(kept, "id"), removedID = text(removed, "id")
            guard !bound(kept), !bound(removed), try sameFields(kept, removed),
                  let keptLinks = links(kept), let removedLinks = links(removed) else { continue }
            let existing = Set(keptLinks.map { OpaqueUTF8Identity($0) })
            let union = keptLinks + removedLinks.filter { !existing.contains(OpaqueUTF8Identity($0)) }
            guard let nextTasks = reattach(tasks, links: union, removedLinks: removedLinks, retainedID: retainedID,
                                           removedID: removedID) else { continue }
            var nextRows = rows
            if kept["aufgaben"] != nil || removed["aufgaben"] != nil { nextRows[keep]["aufgaben"] = union }
            nextRows.remove(at: remove)
            var next = book
            next["termine"] = nextRows
            next["aufgaben"] = nextTasks
            let epoch = book["syncEpoch"] as? String ?? ""
            let unwanted = OpaqueUTF8Identity(uid) == OpaqueUTF8Identity(otherUID) ? [removedID] : [removedID, text(removed, "uid")]
            guard epoch.utf8.count <= 2048, !containsReference(next, to: unwanted) else { continue }
            let family = CalendarReminderReceiptRequest.family(epoch: epoch, occurrence: original)
            guard result == nil else { return nil }
            result = Plan(book: next, retained: kept, family: family,
                          survivor: CalendarReminderReceiptRequest.anchor(family: family, id: retainedID),
                          removed: CalendarReminderReceiptRequest.anchor(family: family, id: removedID))
        }
        return result
    }

    private static func repairOrder(first: Int, second: Int, uid: String, otherUID: String, occurrence: Occurrence,
                                    byUID: [OpaqueUTF8Identity: [Int]]) throws -> (Int, Int)? {
        let firstUID = OpaqueUTF8Identity(uid), secondUID = OpaqueUTF8Identity(otherUID)
        if firstUID == secondUID { return byUID[firstUID]?.count == 2 ? (first, second) : nil }
        guard byUID[firstUID]?.count == 1, byUID[secondUID]?.count == 1 else { return nil }
        let proof = try ICalendarImport.storedDetachedUIDs(wire: occurrence.wire, rawRID: occurrence.rid)
        let canonical = OpaqueUTF8Identity(proof.canonical), legacy = OpaqueUTF8Identity(proof.legacy)
        if firstUID == canonical && secondUID == legacy { return (second, first) }
        return firstUID == legacy && secondUID == canonical ? (first, second) : nil
    }

    private static func isIndependent(_ row: Row, from original: Occurrence) -> Bool {
        if let separate = CalendarReminderReceiptRequest.occurrence(row, allowConfidential: true, includeCancelled: true) {
            let a = original.coordinate, b = separate.coordinate
            return a.value != b.value && a.zone == b.zone && a.dateOnly == b.dateOnly && a.utc == b.utc
        }
        guard let raw = row["icsRoundtrip"] as? [String],
              OpaqueUTF8Identity(text(row, "uid")) == OpaqueUTF8Identity(original.wire) else { return false }
        let lines = raw.map { $0.uppercased() }
        return lines.contains { $0.hasPrefix("RRULE:") } &&
            !lines.contains { $0.hasPrefix("RECURRENCE-ID:") || $0.hasPrefix("RECURRENCE-ID;") }
    }

    private static func sameFields(_ first: Row, _ second: Row) throws -> Bool {
        let local = ["id", "uid", "aufgaben"]
        let before = try Document.encode(first.filter { !local.contains($0.key) })
        let after = try Document.encode(second.filter { !local.contains($0.key) })
        return before.utf8.elementsEqual(after.utf8)
    }

    private static func bound(_ row: Row) -> Bool {
        func present(_ value: Any?) -> Bool { value != nil && !(value is NSNull) }
        if present(row["sync"]) {
            guard let flag = row["sync"] as? NSNumber, CFGetTypeID(flag) == CFBooleanGetTypeID(), !flag.boolValue else { return true }
        }
        if present(row["syncKalenderUid"]), (row["syncKalenderUid"] as? String) != "" { return true }
        if present(row["syncQuellen"]), (row["syncQuellen"] as? Row)?.isEmpty != true { return true }
        if present(row["kalenderQuelle"]) {
            guard let provider = row["kalenderQuelle"] as? Row, provider.isEmpty || text(provider, "anbieter") == "ICS" else { return true }
        }
        return false
    }

    private static func links(_ row: Row) -> [String]? {
        guard let value = row["aufgaben"] else { return [] }
        guard let list = value as? [String], !list.contains(""),
              Set(list.map { OpaqueUTF8Identity($0) }).count == list.count else { return nil }
        return list
    }

    private static func reattach(_ tasks: [Row], links: [String], removedLinks: [String], retainedID: String,
                                 removedID: String) -> [Row]? {
        let byID = Dictionary(grouping: tasks) { OpaqueUTF8Identity(text($0, "id")) }
        let survivor = OpaqueUTF8Identity(retainedID), removed = OpaqueUTF8Identity(removedID)
        for link in links {
            guard let entries = byID[OpaqueUTF8Identity(link)], entries.count == 1 else { return nil }
            if let backlink = entries[0]["vonTermin"], !(backlink is NSNull) {
                guard let id = backlink as? String,
                      id.isEmpty || [survivor, removed].contains(OpaqueUTF8Identity(id)) else { return nil }
            }
        }
        let allowed = Set(removedLinks.map { OpaqueUTF8Identity($0) })
        var next = tasks
        for index in tasks.indices where OpaqueUTF8Identity(text(tasks[index], "vonTermin")) == removed {
            guard allowed.contains(OpaqueUTF8Identity(text(tasks[index], "id"))) else { return nil }
            next[index]["vonTermin"] = retainedID
        }
        return next
    }

    private static func containsReference(_ value: Any, to ids: [String]) -> Bool {
        if let row = value as? Row {
            return row.contains { containsReference($0.key, to: ids) || containsReference($0.value, to: ids) }
        }
        if let list = value as? [Any] { return list.contains { containsReference($0, to: ids) } }
        guard let text = value as? String else { return false }
        return ids.contains { text.range(of: $0, options: .literal) != nil }
    }

    private static func series(_ row: Row) -> OpaqueUTF8Identity {
        OpaqueUTF8Identity(parts: [text(row, "icsQuelleId"), text(row, "icsSerienUid")])
    }

    private static func text(_ row: Row, _ key: String) -> String { row[key] as? String ?? "" }
}
