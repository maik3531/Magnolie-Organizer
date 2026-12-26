import Foundation
import Darwin

/// Retain the receipt ancestry of an explicitly repaired local appointment.
/// Only existing receipts may be looked up through an alias; new receipts are
/// written for live IDs. Neither the alias file nor the intent stores raw IDs.
struct CalendarRepairAliases {
    private typealias Families = [String: [String: [String]]]
    private let directory: URL
    private var file: URL { directory.appendingPathComponent("detached-calendar-repair-aliases.json") }
    private var intent: URL { directory.appendingPathComponent(".detached-calendar-repair.json") }
    private let aliasLimit = 8 * 1024 * 1024
    private let intentLimit = 4096

    init(directory: URL) { self.directory = directory }

    func lookup(family: String, current: Set<String>) throws -> Set<String> {
        guard try AtomicStore.read(intent, maximumBytes: intentLimit) == nil else {
            throw BetaError("Calendar repair receipt recovery is pending.")
        }
        let (_, families) = try load()
        return try reachable(in: families[family] ?? [:], startingAt: current).subtracting(current)
    }

    func stage(store: AtomicStore, before: Data, after: String, family: String, survivor: String, removed: String) throws {
        let oldRevision = CalendarReminderReceiptRequest.hash(before)
        let nextRevision = CalendarReminderReceiptRequest.revision(of: after)
        guard oldRevision != nextRevision, survivor != removed,
              [family, survivor, removed].allSatisfy(CalendarReminderReceiptRequest.isDigest),
              try AtomicStore.read(intent, maximumBytes: intentLimit) == nil,
              try store.restoreSnapshotBytes() == before else {
            throw BetaError("The calendar repair approval no longer applies.")
        }
        let (oldAliases, families) = try load()
        let next = try encode(adding(family: family, survivor: survivor, removed: removed, to: families))
        guard next.count <= aliasLimit else { throw BetaError("Calendar repair receipt ancestry is full.") }
        let receipts = try CalendarReminderReceiptStore.stateRevision(in: directory)
        let pending = try JSONSerialization.data(withJSONObject: [
            "version": 1, "before": oldRevision, "after": nextRevision,
            "family": family, "survivor": survivor, "removed": removed, "receipts": receipts,
            "aliasesBefore": revision(oldAliases), "aliasesAfter": revision(next)
        ], options: [.sortedKeys])
        try AtomicStore.write(pending, to: intent)
        guard try AtomicStore.read(intent, maximumBytes: intentLimit) == pending,
              try CalendarReminderReceiptStore.stateRevision(in: directory) == receipts,
              try AtomicStore.read(file, maximumBytes: aliasLimit) == oldAliases,
              try store.restoreSnapshotBytes() == before else {
            throw BetaError("The calendar repair transition could not be verified.")
        }
    }

    func recover(store: AtomicStore) throws {
        guard let pending = try AtomicStore.read(intent, maximumBytes: intentLimit) else { return }
        guard let text = String(data: pending, encoding: .utf8) else { throw BetaError("Calendar repair state is damaged.") }
        let record = try Document.object(text)
        guard Set(record.keys) == ["version", "before", "after", "family", "survivor", "removed", "receipts",
                                   "aliasesBefore", "aliasesAfter"],
              CalendarReminderReceiptRequest.integer(record["version"]) == 1,
              let before = record["before"] as? String, let after = record["after"] as? String,
              let family = record["family"] as? String, let survivor = record["survivor"] as? String,
              let removed = record["removed"] as? String,
              let receipts = record["receipts"] as? String,
              let aliasesBefore = record["aliasesBefore"] as? String,
              let aliasesAfter = record["aliasesAfter"] as? String,
              receipts.isEmpty || CalendarReminderReceiptRequest.isDigest(receipts),
              aliasesBefore.isEmpty || CalendarReminderReceiptRequest.isDigest(aliasesBefore),
              [before, after, family, survivor, removed, aliasesAfter].allSatisfy(CalendarReminderReceiptRequest.isDigest),
              before != after, survivor != removed, let live = try store.restoreSnapshotBytes(),
              try CalendarReminderReceiptStore.stateRevision(in: directory) == receipts else {
            throw BetaError("Calendar repair state is damaged.")
        }
        let current = CalendarReminderReceiptRequest.hash(live)
        let (oldAliases, families) = try load()
        let currentAliases = revision(oldAliases)
        if current == after {
            if currentAliases != aliasesAfter {
                let output = try encode(adding(family: family, survivor: survivor, removed: removed, to: families))
                guard currentAliases == aliasesBefore, revision(output) == aliasesAfter, output.count <= aliasLimit,
                      try store.restoreSnapshotBytes() == live,
                      try AtomicStore.read(file, maximumBytes: aliasLimit) == oldAliases else {
                    throw BetaError("Calendar repair receipts changed or exceed their storage limit.")
                }
                try AtomicStore.write(output, to: file)
                guard try AtomicStore.read(file, maximumBytes: aliasLimit) == output else {
                    throw BetaError("Calendar repair receipt aliases could not be read back.")
                }
            }
        } else if current != before || currentAliases != aliasesBefore {
            throw BetaError("The saved profile does not match the calendar repair transition.")
        }
        guard try store.restoreSnapshotBytes() == live,
              try CalendarReminderReceiptStore.stateRevision(in: directory) == receipts,
              try revision(AtomicStore.read(file, maximumBytes: aliasLimit)) == (current == after ? aliasesAfter : aliasesBefore),
              try AtomicStore.read(intent, maximumBytes: intentLimit) == pending else {
            throw BetaError("Calendar repair state changed during recovery.")
        }
        let descriptor = open(directory.path, O_RDONLY | O_DIRECTORY | O_NOFOLLOW | O_CLOEXEC)
        guard descriptor >= 0 else { throw BetaError("Calendar repair directory is unavailable.") }
        defer { close(descriptor) }
        try FileManager.default.removeItem(at: intent)
        guard fsync(descriptor) == 0 else { throw BetaError("Calendar repair transition could not be retired durably.") }
    }

    private func load() throws -> (Data?, Families) {
        guard let data = try AtomicStore.read(file, maximumBytes: aliasLimit) else { return (nil, [:]) }
        guard let text = String(data: data, encoding: .utf8) else { throw BetaError("Calendar repair receipt aliases are damaged.") }
        let value = try Document.object(text)
        guard Set(value.keys) == ["version", "families"], CalendarReminderReceiptRequest.integer(value["version"]) == 1,
              let families = value["families"] as? Families, families.count <= 20_000 else {
            throw BetaError("Calendar repair receipt aliases are damaged.")
        }
        for (family, edges) in families {
            guard CalendarReminderReceiptRequest.isDigest(family), edges.count <= 1024 else {
                throw BetaError("Calendar repair receipt aliases are damaged.")
            }
            for (target, prior) in edges {
                guard CalendarReminderReceiptRequest.isDigest(target), !prior.isEmpty, prior.count <= 1024,
                      Set(prior).count == prior.count, !prior.contains(target),
                      prior.allSatisfy(CalendarReminderReceiptRequest.isDigest) else {
                    throw BetaError("Calendar repair receipt aliases are damaged.")
                }
            }
        }
        return (data, families)
    }

    private func encode(_ families: Families) throws -> Data {
        try JSONSerialization.data(withJSONObject: ["version": 1, "families": families], options: [.sortedKeys])
    }

    private func revision(_ bytes: Data?) -> String {
        bytes.map(CalendarReminderReceiptRequest.hash) ?? ""
    }

    private func adding(family: String, survivor: String, removed: String, to previous: Families) throws -> Families {
        var families = previous
        var edges = families[family] ?? [:]
        var ancestors = try reachable(in: edges, startingAt: [survivor, removed])
        ancestors.remove(survivor)
        // Flatten the proven ancestry when the choice is reversed in a later
        // repair. Old anchors still resolve, but no directed cycle is created.
        for previous in ancestors {
            if let prior = edges[previous], prior.contains(survivor) {
                let keep = prior.filter { $0 != survivor }
                edges[previous] = keep.isEmpty ? nil : keep
            }
        }
        edges[survivor] = ancestors.sorted()
        _ = try reachable(in: edges, startingAt: [survivor])
        guard edges.count <= 1024 else { throw BetaError("Calendar repair receipt ancestry is full.") }
        families[family] = edges
        guard families.count <= 20_000 else { throw BetaError("Calendar repair receipt ancestry is full.") }
        return families
    }

    private func reachable(in edges: [String: [String]], startingAt roots: Set<String>) throws -> Set<String> {
        var complete = Set<String>(), visiting = Set<String>()
        func visit(_ current: String) throws {
            guard !visiting.contains(current) else { throw BetaError("Calendar repair receipt ancestry is cyclic.") }
            if complete.contains(current) { return }
            guard complete.count + visiting.count < 1024 else { throw BetaError("Calendar repair receipt ancestry is full.") }
            visiting.insert(current)
            for old in edges[current] ?? [] { try visit(old) }
            visiting.remove(current)
            complete.insert(current)
        }
        for root in roots { try visit(root) }
        return complete
    }
}
