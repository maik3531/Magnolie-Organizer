import Foundation

/// Shared by the production WK bridge and its native integration tests. A
/// positive regional reply exists only after the actual profile commit succeeds.
public enum RegionalSettingsTransaction {
    public struct Commit {
        public let plain: String
        public let storedText: String
        public let response: [String: Any]
    }

    public static func commit(request: Request, plain: String, store: AtomicStore,
                              encryption: Encryption? = nil) throws -> Commit {
        guard request.command == .regional_einstellungen,
              let fields = request.fields["regional"] as? [String: Any] else {
            throw BetaError("Invalid regional settings request.")
        }
        let settings = try RegionalSettings.validate(fields)
        let next = try RegionalSettings.merging(settings, into: plain)
        let output = try encryption?.encrypt(next) ?? next
        try store.commit(output)
        return Commit(plain: next, storedText: output,
                      response: ["ok": true, "requestId": request.text("requestId"), "regional": settings])
    }

    /// Also handles a rejected Request constructor. Do not copy arbitrary
    /// request values into the reply or turn unrelated command errors regional.
    public static func failure(requestFields: [String: Any], message: String) -> [String: Any]? {
        guard requestFields["cmd"] as? String == Command.regional_einstellungen.rawValue else { return nil }
        var response: [String: Any] = ["cmd": Command.regional_einstellungen.rawValue,
                                       "ok": false, "fehler": message]
        if let identifier = requestFields["requestId"] as? String,
           !identifier.isEmpty, identifier.utf8.count <= 1024 {
            response["requestId"] = identifier
        }
        return response
    }
}
