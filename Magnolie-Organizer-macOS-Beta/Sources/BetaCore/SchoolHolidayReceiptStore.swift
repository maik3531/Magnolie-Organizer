import Foundation
import CoreFoundation
import CryptoKit

/// Refs #161. A receipt records an attempted one-time notification, not OS delivery.
/// The enclosing profile already owns its native process lease. No calendar title,
/// source URI or raw period identity is written outside the (possibly encrypted) book.
public final class SchoolHolidayReceiptStore {
    private let file: URL
    private let write: (Data, URL) throws -> Void
    private var poisoned = false
    public init(directory: URL) {
        file = directory.appendingPathComponent("school-holiday-once.json")
        write = { try AtomicStore.write($0, to: $1) }
    }
    internal init(directory: URL, write: @escaping (Data, URL) throws -> Void) {
        file = directory.appendingPathComponent("school-holiday-once.json")
        self.write = write
    }

    public static func validKey(_ value: String) -> Bool {
        value.hasPrefix("school-holiday-once:") && value.utf8.count == 84 &&
        value.dropFirst(20).allSatisfy { "0123456789abcdef".contains($0) }
    }

    /// nil means this exact profile/book/period was already reserved. The caller
    /// must persist first and retain the reservation even if the OS reply is lost.
    public func reserve(key: String, book: String) throws -> String? {
        guard !poisoned, Self.validKey(key), book.utf8.count <= 2048 else {
            throw BetaError("School holiday reminder state is unavailable; original state was retained.")
        }
        let identity = SHA256.hash(data: Data((book + "\u{0}" + key).utf8))
            .map { String(format: "%02x", $0) }.joined()
        let previous = try AtomicStore.read(file, maximumBytes: 16 * 1024 * 1024)
        var reported = Set<String>()
        if let previous {
            guard let object = try JSONSerialization.jsonObject(with: previous) as? [String: Any],
                  Set(object.keys) == ["version", "reported"],
                  let version = object["version"] as? NSNumber, CFGetTypeID(version) != CFBooleanGetTypeID(), version == 1,
                  let rows = object["reported"] as? [String], rows.count <= 100000,
                  rows.allSatisfy({ row in row.utf8.count == 64 && row.allSatisfy { "0123456789abcdef".contains($0) } }),
                  Set(rows).count == rows.count else {
                throw BetaError("School holiday reminder state is damaged; no notification was sent.")
            }
            reported = Set(rows)
        }
        if reported.contains(identity) { return nil }
        guard reported.count < 100000 else { throw BetaError("School holiday reminder state is full; no receipt was discarded.") }
        reported.insert(identity)
        let output = try JSONSerialization.data(withJSONObject: ["version": 1, "reported": reported.sorted()], options: [.sortedKeys])
        guard try AtomicStore.read(file, maximumBytes: 16 * 1024 * 1024) == previous else {
            throw BetaError("School holiday reminder state changed; no notification was sent.")
        }
        do {
            try write(output, file)
            guard try AtomicStore.read(file, maximumBytes: 16 * 1024 * 1024) == output else {
                throw BetaError("School holiday reminder receipt could not be verified.")
            }
        } catch { poisoned = true; throw error }
        return identity
    }
}
