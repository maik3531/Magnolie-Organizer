import Foundation

/// Native reservation while asking the UI whether automatic work may start.
/// An offer is not an active transaction and must not reject ordinary saves.
/// The main-actor host promotes it only after the UI has quietly admitted the
/// exact saved book and the host has rechecked its lifecycle and import gates.
public struct SystemAccountSyncAdmission {
    public private(set) var activeRequestID: String?
    public private(set) var offeredRequestID: String?

    /// WebKit can deliver the save after the native lifecycle has changed.
    /// Recheck the transaction at delivery, while still holding its ticket.
    public struct Candidate {
        private let text: String
        private let isCurrent: () -> Bool

        public init(text: String, isCurrent: @escaping () -> Bool) {
            self.text = text
            self.isCurrent = isCurrent
        }

        public func accepts(_ incoming: String) throws -> Bool {
            guard isCurrent() else { return false }
            return try SystemAccountSyncLedger.equal(Data(incoming.utf8), Data(text.utf8))
        }
    }

    public init() {}

    private func matches(_ stored: String?, _ id: String) -> Bool {
        guard !id.isEmpty, let stored else { return false }
        return stored.utf8.elementsEqual(id.utf8)
    }

    public mutating func offer(requestID: String) -> Bool {
        guard !requestID.isEmpty, activeRequestID == nil, offeredRequestID == nil else { return false }
        offeredRequestID = requestID
        return true
    }

    /// An explicit manual action takes priority over an automatic offer.
    /// Reusing that offer's ID is refused: otherwise a late offer completion
    /// could be mistaken for completion of the new manual transaction.
    public mutating func beginManual(requestID: String) -> Bool {
        guard !requestID.isEmpty, activeRequestID == nil,
              !matches(offeredRequestID, requestID) else { return false }
        offeredRequestID = nil
        activeRequestID = requestID
        return true
    }

    public mutating func promote(requestID: String) -> Bool {
        guard activeRequestID == nil, matches(offeredRequestID, requestID) else { return false }
        offeredRequestID = nil
        activeRequestID = requestID
        return true
    }

    public func owns(requestID: String) -> Bool {
        matches(activeRequestID, requestID) || matches(offeredRequestID, requestID)
    }

    /// An old task may finish after a manual action has replaced its offer.
    /// Release only the reservation or transaction owned by this exact request.
    public mutating func finish(requestID: String) {
        if matches(activeRequestID, requestID) { activeRequestID = nil }
        if matches(offeredRequestID, requestID) { offeredRequestID = nil }
    }
}
