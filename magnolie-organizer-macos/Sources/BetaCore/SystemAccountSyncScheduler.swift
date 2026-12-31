import Foundation

/// Scheduling only; neither a timer nor a source of synchronization authority.
/// The main-actor host supplies monotonic uptime, current native grant IDs and
/// its book/lifecycle admission. Provider, ledger and UI checks remain in the
/// transaction host. All calls must be serialized by that host.
public struct SystemAccountSyncScheduler {
    public enum Outcome { case success, deferred, failed }

    public static let debounce: TimeInterval = 2
    public static let pollInterval: TimeInterval = 300
    public static let successCooldown: TimeInterval = 5
    public static let deferredDelay: TimeInterval = 15
    public static let initialFailureDelay: TimeInterval = 30
    public static let maximumFailureDelay: TimeInterval = 300

    private struct Source {
        var failures: Int = 0
        var notBefore: TimeInterval
        var retry: Bool
    }
    private struct Pass {
        let id: UUID
        // nil means an event/poll pass over every currently retained grant.
        let targets: Set<String>?
        var completed = Set<String>()
        var invalidated = false
        var confirmedEmpty = false
    }
    private var requestedAt: TimeInterval?
    private var pollAt: TimeInterval?
    private var active: Pass?
    private var grants = Set<String>()
    private var sources: [String: Source] = [:]

    public init() {}

    private func valid(_ now: TimeInterval) -> Bool { now.isFinite && now >= 0 }

    /// Seed the fallback even if presentation never acknowledges the book.
    /// This does not enqueue a change or consume an outstanding request.
    public mutating func ensurePoll(now: TimeInterval) {
        guard valid(now) else { return }
        // A later explicit seed supersedes an empty snapshot still finishing its UI callback.
        active?.confirmedEmpty = false
        if pollAt == nil { pollAt = now + Self.pollInterval }
    }

    /// Absolute uptime for one host wake. Only beginPass consumes intent.
    /// An occupied ticket (including an invalidated one) owns the next replan.
    public func nextWake(now: TimeInterval, available: Bool) -> TimeInterval? {
        guard valid(now), active == nil else { return nil }
        var first = [requestedAt, pollAt].compactMap { $0 }.min()
        for (id, source) in sources where source.retry && grants.contains(id) {
            first = min(first ?? source.notBefore, source.notBefore)
        }
        guard let due = first else { return nil }
        // Retry transient admission only after a real deadline was reached.
        // Coalesce missed deadlines into one pass, never replay elapsed ticks.
        if due <= now { return now + (available ? Self.debounce : Self.deferredDelay) }
        return due
    }

    /// Repeated notifications keep the first deadline. A continuous stream of
    /// changes therefore cannot postpone the requested pass indefinitely.
    public mutating func request(now: TimeInterval) {
        guard valid(now) else { return }
        let due = now + Self.debounce
        requestedAt = requestedAt.map { min($0, due) } ?? due
        ensurePoll(now: now)
    }

    /// A snapshot of scheduling candidates, not a permission grant. The caller
    /// must obtain these IDs from its native ledger and recheck each binding.
    public mutating func retainGrants(_ ids: Set<String>) {
        grants = ids.filter { !$0.isEmpty }
        sources = sources.filter { grants.contains($0.key) }
        active?.confirmedEmpty = ids.isEmpty
    }

    /// Returns one ticket for a serial pass. An unavailable book retains its
    /// pending work. The native host checks availability again after each await.
    public mutating func beginPass(now: TimeInterval, available: Bool) -> UUID? {
        guard valid(now), available, active == nil else { return nil }
        ensurePoll(now: now)
        let eventDue = requestedAt.map { $0 <= now } ?? false
        let pollDue = pollAt.map { $0 <= now } ?? false
        let retries = Set(sources.compactMap { id, source in
            source.retry && source.notBefore <= now && grants.contains(id) ? id : nil
        })
        guard eventDue || pollDue || !retries.isEmpty else { return nil }
        if eventDue { requestedAt = nil }
        let pass = Pass(id: UUID(), targets: eventDue || pollDue ? nil : retries)
        active = pass
        return pass.id
    }

    /// A successful source is not reread for every notification emitted by its
    /// own write. Retry-only passes also leave healthy unrelated sources alone.
    public func canRunSource(passID: UUID, grantID: String, now: TimeInterval) -> Bool {
        guard valid(now), let pass = active, pass.id == passID, !pass.invalidated,
              grants.contains(grantID), !pass.completed.contains(grantID),
              pass.targets?.contains(grantID) ?? true else { return false }
        return sources[grantID].map { $0.notBefore <= now } ?? true
    }

    /// Correlation is required for every asynchronous result, including failures.
    /// A late result cannot create a retry or alter a newer generation's state.
    public mutating func finishSource(passID: UUID, grantID: String, outcome: Outcome,
                                      now: TimeInterval) {
        guard canRunSource(passID: passID, grantID: grantID, now: now) else { return }
        var source = sources[grantID] ?? Source(notBefore: now, retry: false)
        switch outcome {
        case .success:
            source.failures = 0
            source.notBefore = now + Self.successCooldown
            source.retry = false
        case .deferred:
            source.notBefore = now + Self.deferredDelay
            source.retry = true
        case .failed:
            source.failures = min(source.failures + 1, 5)
            let delay = min(Self.initialFailureDelay * pow(2, Double(source.failures - 1)),
                            Self.maximumFailureDelay)
            source.notBefore = now + delay
            source.retry = true
        }
        sources[grantID] = source
        active?.completed.insert(grantID)
    }

    public mutating func finishPass(id: UUID, now: TimeInterval) {
        guard valid(now), let pass = active, pass.id == id else { return }
        active = nil
        guard !pass.invalidated else { return }

        // A trigger arriving inside a source's cooldown must not be lost until
        // the next five-minute poll. Unattempted eligible work receives a short
        // delay, so an unavailable UI cannot produce a tight loop either.
        for id in (pass.targets ?? grants).intersection(grants).subtracting(pass.completed) {
            var source = sources[id] ?? Source(notBefore: now, retry: false)
            if source.notBefore <= now { source.notBefore = now + Self.deferredDelay }
            source.retry = true
            sources[id] = source
        }
        // Only a successful ledger read can establish emptiness. Keep a
        // concurrent request and the fallback after a failed ledger read.
        if pass.confirmedEmpty && requestedAt == nil {
            pollAt = nil
            return
        }
        // Retrying one unavailable source must not postpone the periodic scan
        // of otherwise healthy sources whose providers emitted no notification.
        if pass.targets == nil { pollAt = now + Self.pollInterval }
        // A retry-only completion must not keep pushing a pending all-source
        // event behind other staggered retries. Only a full pass coalesces its
        // in-flight notifications into a short follow-up.
        if pass.targets == nil, let requestedAt {
            self.requestedAt = max(requestedAt, now + Self.debounce)
        }
    }

    /// Retire the current grant snapshot without releasing its ticket early.
    /// Keep pending events, polling and source delays. The host requests a
    /// fresh pass and reloads enabled grants before considering any source.
    public mutating func invalidateActivePass() {
        active?.invalidated = true
    }

    /// Lock, restore, navigation or session suspension discards queued intent.
    /// Keep a running pass occupied until its actual completion: invalidation
    /// does not cancel a blocking Apple API or authorize an overlapping pass.
    /// A subsequent request (for example after unlock) survives that completion.
    public mutating func invalidate() {
        requestedAt = nil
        pollAt = nil
        grants.removeAll()
        sources.removeAll()
        active?.invalidated = true
    }
}
