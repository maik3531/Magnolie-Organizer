import Foundation
import CoreFoundation

/// Desktop Gesamtarchiv schema 1–3 task migration, before any restore authority.
public enum ArchiveTaskGraph {
    public enum Invalid: Error { case fieldType }
    private static func string(_ value: Any?) throws -> String {
        if value == nil || value is NSNull { return "" }
        guard let result = value as? String else { throw Invalid.fieldType }
        return result
    }
    private static func identity(_ value: String) -> Data { Data(value.utf8) }
    private static func trimmed(_ value: Any?) throws -> String {
        try string(value).trimmingCharacters(in: .whitespacesAndNewlines)
    }
    private static func stable(_ id: String, _ salt: String) -> String {
        let bytes = Array("magnolie-task-v1\0".utf8) + Array(id.utf8) + [0] + Array(salt.utf8)
        let a = bytes.reduce(UInt32(2166136261)) { ($0 ^ UInt32($1)) &* 16777619 }
        let b = bytes.reversed().reduce(UInt32(2166136261)) { ($0 ^ UInt32($1)) &* 16777619 }
        return String(format: "mag-task-%08x%08x@magnolie-organizer", a, b)
    }
    private static func order(_ value: Any?, fallback: Int) -> Int {
        guard let number = value as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID(),
              let result = Int32(number.stringValue), result >= 0 else { return fallback }
        return Int(result)
    }

    /// Preserves array positions and all fields other than uid/elternUid/reihenfolge.
    public static func normalize(_ input: [Any]) throws -> [Any] {
        let slots = input.indices.filter { input[$0] is [String: Any] }
        var rows = slots.map { input[$0] as! [String: Any] }
        let ids = try rows.map { try string($0["id"]) }
        let oldUIDs = try rows.map { try trimmed($0["uid"]) }
        let oldParents = try rows.map { try trimmed($0["elternUid"]) }
        var old: [Data: [Int]] = [:]
        for i in rows.indices where !oldUIDs[i].isEmpty {
            old[identity(oldUIDs[i]), default: []].append(i)
        }
        let reserved = Set(old.filter { $0.value.count == 1 }.keys)
        var used = Set<Data>(), nextAttempt: [Data: Int] = [:]
        var uids = oldUIDs
        for i in rows.indices.sorted(by: {
            let a = identity(ids[$0]), b = identity(ids[$1])
            return a == b ? $0 < $1 : a.lexicographicallyPrecedes(b)
        }) {
            let key = identity(uids[i])
            if reserved.contains(key), used.insert(key).inserted { continue }
            let id = identity(ids[i])
            var attempt = nextAttempt[id, default: 0]
            while true {
                let candidate = stable(ids[i], attempt == 0 ? "" : String(attempt - 1))
                attempt += 1
                let key = identity(candidate)
                if !reserved.contains(key), used.insert(key).inserted {
                    uids[i] = candidate; break
                }
            }
            nextAttempt[id] = attempt
        }
        let byUID = Dictionary(uniqueKeysWithValues: rows.indices.map { (identity(uids[$0]), $0) })
        var parents = oldParents.enumerated().map { i, raw -> Int? in
            let key = identity(raw)
            let previous = old[key]
            let parent = byUID[key] ?? (previous?.count == 1 ? previous?.first : nil)
            return parent == i ? nil : parent
        }
        // Functional graph: walk each node once; detach the bytewise smallest UID in a cycle.
        var done = Set<Int>()
        for start in rows.indices where !done.contains(start) {
            var path: [Int] = [], positions: [Int: Int] = [:]
            var current: Int? = start
            while let i = current, !done.contains(i), positions[i] == nil {
                positions[i] = path.count; path.append(i); current = parents[i]
            }
            if let i = current, let at = positions[i],
               let smallest = path[at...].min(by: { identity(uids[$0]).lexicographicallyPrecedes(identity(uids[$1])) }) {
                parents[smallest] = nil
            }
            done.formUnion(path)
        }
        let orders = rows.enumerated().map { order($0.element["reihenfolge"], fallback: $0.offset) }
        let groups = Dictionary(grouping: rows.indices, by: { parents[$0] })
        var result = input
        for group in groups.values {
            let sorted = group.sorted {
                orders[$0] == orders[$1] ? identity(uids[$0]).lexicographicallyPrecedes(identity(uids[$1])) : orders[$0] < orders[$1]
            }
            for (position, i) in sorted.enumerated() {
                rows[i]["uid"] = uids[i]
                rows[i]["elternUid"] = parents[i].map { uids[$0] } ?? ""
                rows[i]["reihenfolge"] = position
                result[slots[i]] = rows[i]
            }
        }
        return result
    }
}
