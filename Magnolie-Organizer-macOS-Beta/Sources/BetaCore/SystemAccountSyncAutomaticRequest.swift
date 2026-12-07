import Foundation
import CoreFoundation

/// Reconstitutes the exact scope of a native grant. This is a request builder,
/// not an authorization: the host must recheck the grant and fresh source binding.
public struct SystemAccountSyncAutomaticRequest {
    public let binding: SystemAccountSyncLedger.Binding
    public let kind: SystemSourcePolicy.Kind
    public let displayTimeZone: String
    public let start: String, end: String

    public init(binding: SystemAccountSyncLedger.Binding, epoch: UUID, displayTimeZone: String) throws {
        let value = try Document.object(binding.scope)
        guard UUID(uuidString: binding.epoch) == epoch,
              Set(value.keys) == ["scope", "displayTimeZone", "contract"],
              value["contract"] as? String == "system-account-fields-v1",
              let zone = value["displayTimeZone"] as? String,
              !zone.isEmpty, zone != "system",
              OpaqueUTF8Identity(zone) == OpaqueUTF8Identity(displayTimeZone),
              let scope = value["scope"] as? [String: Any],
              let kind = SystemSourcePolicy.Kind.allCases.first(where: { binding.sourceUID.hasPrefix("macos-" + $0.rawValue + ":") }) else {
            throw BetaError("The approved system synchronization book, scope or timezone changed.")
        }
        _ = try SystemSourcePolicy.identifier(binding.sourceUID, kind: kind)
        self.binding = binding; self.kind = kind; self.displayTimeZone = zone
        if kind == .events {
            func date(_ key: String) throws -> Date {
                guard let number = scope[key] as? NSNumber, CFGetTypeID(number) != CFBooleanGetTypeID(),
                      number.doubleValue.isFinite else { throw BetaError("Invalid approved calendar window.") }
                return Date(timeIntervalSince1970: number.doubleValue)
            }
            guard Set(scope.keys) == ["start", "end"] else { throw BetaError("Invalid approved calendar window.") }
            let first = try date("start"), last = try date("end")
            try SystemSourcePolicy.requireWindow(start: first, end: last)
            let formatter = DateFormatter(); formatter.locale = Locale(identifier: "en_US_POSIX")
            formatter.calendar = Calendar(identifier: .gregorian); formatter.timeZone = TimeZone(secondsFromGMT: 0)
            formatter.dateFormat = "yyyy-MM-dd"; formatter.isLenient = false
            start = formatter.string(from: first); end = formatter.string(from: last)
            // The manual grant uses whole UTC dates. Never round, roll forward,
            // widen or reinterpret that permission using the current date/zone.
            guard start.count == 10, end.count == 10, formatter.date(from: start) == first,
                  formatter.date(from: end) == last else { throw BetaError("Invalid approved calendar window.") }
        } else {
            guard scope.count == 1, scope["kind"] as? String == "full-source" else {
                throw BetaError("Invalid approved system synchronization scope.")
            }
            start = ""; end = ""
        }
    }

    public func request(id: String) throws -> Request {
        try Request(Document.encode(["cmd": "macos_system_sync", "requestId": id,
            "sourceUID": binding.sourceUID, "kind": kind.rawValue, "action": "run",
            "start": start, "end": end, "timeZone": displayTimeZone]))
    }
}
