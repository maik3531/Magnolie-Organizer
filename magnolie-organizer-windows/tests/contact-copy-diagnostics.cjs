"use strict";
// #964: observations of the synthetic test transport, never product telemetry.
const { performance } = require("node:perf_hooks");
const round = value => Math.round(value * 1000) / 1000;
const kinds = { speichern: "save", mutations_snapshot: "snapshot" };

function waitModeFromEnvironment(env = process.env) {
  const mode = env.MAGNOLIE_CONTACT_WAIT_MODE || "deadline";
  if (!["deadline", "legacy"].includes(mode)) throw new Error("MAGNOLIE_CONTACT_WAIT_MODE must be deadline or legacy");
  return mode;
}

class ContactDiagnostics {
  constructor({ source, context, emit = record => console.log("CONTACT_COPY_DIAGNOSTIC " + JSON.stringify(record)),
    now = () => performance.now(), eventLimit = 64 }) {
    if (!Number.isInteger(eventLimit) || eventLimit < 1 || eventLimit > 256) throw new Error("Invalid event limit");
    this.source = source; this.context = context; this.emit = emit; this.now = now; this.eventLimit = eventLimit;
    this.active = null; this.sequence = 0; this.requestSequence = 0;
    this.pending = { save: new Map(), snapshot: new Map() };
  }

  event(trace, kind, details = {}) {
    if (!trace || trace.closed) return;
    if (trace.events.length === this.eventLimit) { trace.events.shift(); trace.droppedEvents++; }
    trace.events.push({ atMs: round(this.now() - trace.started), kind, ...details });
  }

  subtle(target) {
    const observer = this, methods = new Map();
    return new Proxy(target, {
      get(object, property) {
        const method = Reflect.get(object, property, object);
        if (typeof method !== "function") return method;
        if (!methods.has(property)) methods.set(property, property === "digest" ? function (...args) {
          const trace = observer.active;
          if (!trace) return Reflect.apply(method, object, args);
          const started = observer.now(), id = ++trace.digest.started;
          trace.pendingDigests.set(id, started);
          observer.event(trace, "digest-start", { digest: id });
          const finish = outcome => {
            // Observe the original promise, return neither a replacement nor its bytes.
            // A late completion retains its original operation and cannot taint the next.
            trace.pendingDigests.delete(id);
            trace.digest[outcome]++;
            trace.digest.maxMs = Math.max(trace.digest.maxMs, observer.now() - started);
            observer.event(trace, "digest-" + outcome, { digest: id, elapsedMs: round(observer.now() - started) });
          };
          let promise;
          try { promise = Reflect.apply(method, object, args); }
          catch (error) { finish("rejected"); throw error; }
          promise.then(() => finish("fulfilled"), () => finish("rejected"));
          return promise;
        } : (...args) => Reflect.apply(method, object, args));
        return methods.get(property);
      }
    });
  }

  message(message) {
    const trace = this.active, kind = kinds[message.cmd];
    if (kind) {
      const key = kind === "save" ? message.id : message.token;
      const duplicate = this.pending[kind].has(key);
      if (!duplicate) this.pending[kind].set(key, ++this.requestSequence);
      if (trace) {
        trace.transport[kind].sent++;
        this.event(trace, kind + "-sent", { request: this.pending[kind].get(key), duplicate });
      }
    } else if (trace && message.cmd === "mcp_antwort") {
      const matched = message.invocation === trace.invocation;
      if (matched) {
        trace.mcp.matchingReplies++;
        trace.mcp.toolError ||= !!message.response?.result?.isError;
        trace.mcp.protocolError ||= !!message.response?.error;
      } else trace.mcp.foreignReplies++;
      this.event(trace, "mcp-reply", { matched, toolError: !!message.response?.result?.isError,
        protocolError: !!message.response?.error });
    }
  }

  ack(kind, key) {
    const trace = this.active, request = this.pending[kind].get(key), matched = this.pending[kind].delete(key);
    if (trace) {
      trace.transport[kind][matched ? "acked" : "unmatchedAcks"]++;
      this.event(trace, kind + "-ack", { matched, ...(matched ? { request } : {}) });
    }
  }

  async run(start, pump, { label, invocation, mode = "deadline", timeoutMs = 5000 } = {}) {
    if (this.active) throw new Error("Contact diagnostic operations must be sequential");
    if (!["deadline", "legacy"].includes(mode)) throw new Error("Invalid contact wait mode");
    if (!Number.isFinite(timeoutMs) || timeoutMs <= 0) throw new Error("Invalid contact wait budget");
    const identity = { source: this.source, ...(this.context === undefined ? {} : { context: this.context }), operation: ++this.sequence, label, mode,
      nativeHostAcceptance: false, syntheticTimers: true, ackSemantics: "synthetic-handler-dispatch" };
    // Emit before starting the clock/operation. A process kill can leave this as
    // the last available marker; no logging or payload serialization in pump().
    this.emit({ type: "start", ...identity });
    const trace = { ...identity, invocation, started: this.now(), closed: false,
      pumps: 0, pumpsStarted: 0, pumpStartedAt: null, maxPumpMs: 0, maxYieldGapMs: 0, events: [], droppedEvents: 0,
      digest: { started: 0, fulfilled: 0, rejected: 0, maxMs: 0 }, pendingDigests: new Map(),
      transport: Object.fromEntries(["save", "snapshot"].map(kind => [kind,
        { sent: 0, acked: 0, unmatchedAcks: 0, pendingAtStart: this.pending[kind].size }])),
      mcp: { matchingReplies: 0, foreignReplies: 0, toolError: false, protocolError: false } };
    this.active = trace;
    const cpu = process.cpuUsage(), deadline = trace.started + timeoutMs;
    let finished = false, rejected = false, value, failure, settledAt, pumpFailed = false, pumpFailure;
    let stop = false, timer, lastPumpCompletedAt;
    const settle = (result, failed) => {
      finished = true; rejected = failed; settledAt = this.now();
      if (failed) failure = result; else value = result;
      this.event(trace, failed ? "operation-rejected" : "operation-fulfilled");
    };
    try {
      try { Promise.resolve(start()).then(result => settle(result, false), error => settle(error, true)); }
      catch (error) { settle(error, true); }
      const loop = async () => {
        while (!stop && !finished && (mode !== "legacy" || trace.pumps < 100)) {
          if (mode === "deadline" && this.now() >= deadline) break;
          const before = this.now();
          trace.pumpsStarted++; trace.pumpStartedAt = before;
          try { await pump(); }
          catch (error) {
            pumpFailed = true; pumpFailure = error;
            trace.maxPumpMs = Math.max(trace.maxPumpMs, this.now() - before);
            trace.pumpStartedAt = null;
            break;
          }
          if (stop) break;
          trace.pumps++;
          lastPumpCompletedAt = this.now();
          trace.maxPumpMs = Math.max(trace.maxPumpMs, this.now() - before);
          trace.pumpStartedAt = null;
          if (mode === "deadline" && !finished && this.now() < deadline) {
            const yielding = this.now();
            await new Promise(resolve => setTimeout(resolve, 1));
            trace.maxYieldGapMs = Math.max(trace.maxYieldGapMs, this.now() - yielding);
          }
        }
      };
      if (mode === "legacy") await loop(); // Exactly the original 100 pumps: no timer yields.
      else {
        // One outer timer also bounds a pump that never resolves. A blocked JS
        // event loop still requires the existing 300-s process watchdog.
        const expiry = new Promise(resolve => {
          const expire = () => {
            const remaining = deadline - this.now();
            if (remaining > 0) timer = setTimeout(expire, Math.ceil(remaining));
            else { stop = true; resolve(); }
          };
          timer = setTimeout(expire, Math.max(1, Math.ceil(deadline - this.now())));
        });
        await Promise.race([loop(), expiry]);
      }
      const onTime = finished && trace.pumpStartedAt === null &&
        (mode === "legacy" || (settledAt <= deadline &&
          (lastPumpCompletedAt === undefined || lastPumpCompletedAt <= deadline)));
      const outcome = pumpFailed ? "pump-error" : onTime ? (rejected ? "rejected" : "fulfilled") :
        mode === "legacy" ? "legacy-limit" : "timeout";
      stop = true;
      clearTimeout(timer);
      const ended = this.now(), usedCpu = process.cpuUsage(cpu);
      const currentPumpElapsedMs = trace.pumpStartedAt === null ? 0 : ended - trace.pumpStartedAt;
      const report = { type: "result", ...identity, outcome, elapsedMs: round(ended - trace.started),
        ...(mode === "deadline" ? { timeoutMs } : { pumpLimit: 100 }), pumps: trace.pumps,
        pumpsStarted: trace.pumpsStarted, pumpInFlight: trace.pumpStartedAt !== null,
        currentPumpElapsedMs: round(currentPumpElapsedMs),
        maxPumpMs: round(Math.max(trace.maxPumpMs, currentPumpElapsedMs)), maxYieldGapMs: round(trace.maxYieldGapMs),
        settlementObserved: finished, ...(finished ? { settledAfterMs: round(settledAt - trace.started) } : {}),
        digest: { ...trace.digest, maxMs: round(trace.digest.maxMs), pending: trace.pendingDigests.size,
          oldestPendingMs: round(trace.pendingDigests.size ? ended - Math.min(...trace.pendingDigests.values()) : 0) },
        transport: Object.fromEntries(["save", "snapshot"].map(kind => [kind,
          { ...trace.transport[kind], pending: this.pending[kind].size }])), mcp: trace.mcp,
        process: { pid: process.pid, cpuUserMs: round(usedCpu.user / 1000), cpuSystemMs: round(usedCpu.system / 1000),
          rssBytes: process.memoryUsage().rss },
        droppedEvents: trace.droppedEvents,
        ...(outcome !== "fulfilled" || process.env.MAGNOLIE_CONTACT_TRACE === "1" ? { events: trace.events } : {}) };
      trace.closed = true;
      this.emit(report);
      if (pumpFailed) throw pumpFailure;
      if (!onTime) {
        const error = new Error(mode === "legacy" ?
          `Actual UI operation reached the original 100-pump limit: ${label} (${this.source})` :
          `Actual UI operation or synthetic transport did not complete within ${timeoutMs} ms: ${label} (${this.source})`);
        error.code = mode === "legacy" ? "CONTACT_COPY_LEGACY_LIMIT" : "CONTACT_COPY_TIMEOUT";
        error.diagnostic = report;
        throw error;
      }
      if (rejected) throw failure;
      return value;
    } finally { stop = true; clearTimeout(timer); trace.closed = true; this.active = null; }
  }
}

module.exports = { ContactDiagnostics, waitModeFromEnvironment };
