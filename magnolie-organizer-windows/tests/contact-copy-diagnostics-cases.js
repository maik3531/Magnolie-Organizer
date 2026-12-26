"use strict";
// #964: contracts for the test observer, not native product acceptance.
const assert = require("node:assert/strict");
const { webcrypto, createHash } = require("node:crypto");
const { performance } = require("node:perf_hooks");
const { ContactDiagnostics, waitModeFromEnvironment } = require("./contact-copy-diagnostics.cjs");
const tick = () => new Promise(resolve => setImmediate(resolve));
const never = () => new Promise(() => {});
let cases = 0;

function fixture(options = {}) {
  const records = [];
  const observer = new ContactDiagnostics({ source: "synthetic-contract", emit: record => records.push(record), ...options });
  return { observer, records, result: () => {
    const result = records.filter(record => record.type === "result").at(-1);
    assert.ok(result, "Every completed measurement must emit a result");
    return result;
  } };
}
async function check(name, run) {
  try { await run(); cases++; }
  catch (error) { throw new Error(name, { cause: error }); }
}
async function rejectsIdentically(promise, expected) {
  let caught = false;
  try { await promise; }
  catch (actual) { caught = true; assert.equal(actual, expected, "Rejection value must be preserved exactly"); }
  assert.ok(caught, "A rejection, including a falsy value, must never become success");
}

(async () => {
  await check("mode selection is explicit and rejects misspellings", async () => {
    assert.equal(waitModeFromEnvironment({}), "deadline");
    assert.equal(waitModeFromEnvironment({ MAGNOLIE_CONTACT_WAIT_MODE: "deadline" }), "deadline");
    assert.equal(waitModeFromEnvironment({ MAGNOLIE_CONTACT_WAIT_MODE: "legacy" }), "legacy");
    assert.throws(() => waitModeFromEnvironment({ MAGNOLIE_CONTACT_WAIT_MODE: "unbounded" }));
  });

  await check("immediate operation preserves its exact result", async () => {
    const f = fixture(), value = { original: true };
    assert.equal(await f.observer.run(() => Promise.resolve(value), tick, { label: "immediate" }), value);
    assert.equal(f.result().outcome, "fulfilled");
    assert.equal(f.result().label, "immediate");
    assert.equal(f.result().source, "synthetic-contract");
    assert.ok(f.result().elapsedMs >= 0);
  });

  await check("legacy budget stops before a valid 101st-pump completion", async () => {
    const f = fixture();
    let pumps = 0, release;
    const operation = new Promise(resolve => { release = resolve; });
    const pump = async () => {
      if (++pumps === 101) release("valid-ack");
      for (let turn = 0; turn < 8; turn++) await tick();
    };
    await assert.rejects(f.observer.run(() => operation, pump, { label: "101st pump", mode: "legacy" }));
    assert.equal(pumps, 100, "Legacy mode must preserve the original 100-pump boundary");
    assert.equal(f.result().pumps, 100);
    assert.equal(f.result().mode, "legacy");
    assert.equal(f.result().outcome, "legacy-limit");
  });

  await check("elapsed budget permits the same valid 101st-pump completion", async () => {
    const f = fixture();
    let pumps = 0, release;
    const operation = new Promise(resolve => { release = resolve; });
    const pump = async () => {
      if (++pumps === 101) release("valid-ack");
      for (let turn = 0; turn < 8; turn++) await tick();
    };
    assert.equal(await f.observer.run(() => operation, pump, { label: "101st pump", mode: "deadline" }), "valid-ack");
    assert.equal(pumps, 101);
    assert.equal(f.result().mode, "deadline");
    assert.equal(f.result().outcome, "fulfilled");
  });

  await check("original and falsy rejections are not converted to successful completion", async () => {
    for (const rejection of [new Error("owned rejection"), null, undefined, 0, -0, 0n, NaN, "", false]) {
      const f = fixture();
      await rejectsIdentically(f.observer.run(() => Promise.reject(rejection), tick, { label: "rejection" }), rejection);
      assert.equal(f.result().outcome, "rejected");
    }
  });

  await check("a synchronous operation exception retains its identity", async () => {
    const f = fixture(), rejection = new Error("owned synchronous failure");
    await rejectsIdentically(f.observer.run(() => { throw rejection; }, tick, { label: "synchronous throw" }), rejection);
    assert.equal(f.result().outcome, "rejected");
  });

  await check("a transport-pump exception stays distinct from a missing operation result", async () => {
    const f = fixture(), rejection = new Error("owned pump failure");
    await rejectsIdentically(f.observer.run(never, () => { throw rejection; }, { label: "pump failure" }), rejection);
    assert.equal(f.result().outcome, "pump-error");
  });

  await check("an unresolved operation produces a bounded timeout", async () => {
    const f = fixture(), started = performance.now();
    await assert.rejects(f.observer.run(never, tick, { label: "missing completion", timeoutMs: 30 }));
    assert.equal(f.result().outcome, "timeout");
    assert.ok(f.result().elapsedMs >= 29, "Deadline must be measured by elapsed monotonic time");
    assert.ok(performance.now() - started < 2000, "Missing completion must not leave the test waiting indefinitely");
  });

  await check("a pump that never returns cannot defeat the deadline", async () => {
    const f = fixture(), started = performance.now();
    await assert.rejects(f.observer.run(never, never, { label: "stalled pump", timeoutMs: 30 }));
    const result = f.result();
    assert.equal(result.outcome, "timeout");
    assert.equal(result.pumpsStarted, 1);
    assert.equal(result.pumps, 0, "A started but unresolved pump must not count as completed");
    assert.equal(result.pumpInFlight, true);
    assert.ok(result.currentPumpElapsedMs > 0);
    assert.ok(result.maxPumpMs >= result.currentPumpElapsedMs,
      "The maximum must include the unfinished pump at timeout");
    assert.ok(performance.now() - started < 2000);
  });

  await check("a fulfilled operation cannot hide an unresolved transport pump", async () => {
    const f = fixture();
    await assert.rejects(f.observer.run(() => Promise.resolve("settled"), never,
      { label: "settled operation with stalled pump", timeoutMs: 30 }));
    const result = f.result();
    assert.equal(result.outcome, "timeout");
    assert.equal(result.settlementObserved, true, "The operation result alone does not establish a completed pump");
    assert.equal(result.pumpInFlight, true);
    assert.equal(result.pumpsStarted, 1);
    assert.equal(result.pumps, 0);
  });

  await check("a completion observed after the monotonic deadline is not accepted", async () => {
    let monotonic = 0, release;
    const f = fixture({ now: () => monotonic });
    const operation = new Promise(resolve => { release = resolve; });
    const pump = async () => { monotonic = 51; release("late"); await tick(); };
    await assert.rejects(f.observer.run(() => operation, pump, { label: "late completion", timeoutMs: 50 }));
    assert.equal(f.result().outcome, "timeout");
    assert.equal(f.result().elapsedMs, 51);
  });

  await check("a completed operation must not hide a pump returning after the deadline", async () => {
    for (const [pumpEnd, mode, accepted] of [[49, "deadline", true], [50, "deadline", true],
      [51, "deadline", false], [51, "legacy", true]]) {
      let monotonic = 0;
      const f = fixture({ now: () => monotonic });
      const run = f.observer.run(() => Promise.resolve("settled"), async () => {
        await Promise.resolve();
        monotonic = pumpEnd;
      }, { label: "late pump boundary", mode, timeoutMs: 50 });
      if (accepted) assert.equal(await run, "settled");
      else await assert.rejects(run, { code: "CONTACT_COPY_TIMEOUT" });
      const result = f.result();
      assert.equal(result.outcome, accepted ? "fulfilled" : "timeout");
      assert.equal(result.settledAfterMs, 0);
      assert.equal(result.elapsedMs, pumpEnd);
      assert.equal(result.pumpInFlight, false);
      assert.equal(result.pumps, 1);
    }
  });

  await check("digest observation preserves this, arguments, promise and result identity", async () => {
    const f = fixture(), algorithm = { name: "SHA-256" }, bytes = new Uint8Array([1, 2, 3]);
    const value = new ArrayBuffer(32), operation = Promise.resolve(value);
    let call;
    const original = { digest(...args) { call = { target: this, args }; return operation; },
      verify(...args) { return { target: this, args }; } };
    const originalDigest = original.digest, observed = f.observer.subtle(original);
    const result = await f.observer.run(() => {
      const promise = observed.digest(algorithm, bytes);
      assert.equal(promise, operation, "Observer must not return an extra chained promise");
      assert.equal(call.target, original);
      assert.equal(call.args[0], algorithm); assert.equal(call.args[1], bytes);
      const other = observed.verify(algorithm, bytes);
      assert.equal(other.target, original); assert.equal(other.args[1], bytes);
      return promise;
    }, tick, { label: "digest pass-through" });
    assert.equal(result, value);
    assert.equal(original.digest, originalDigest, "Observation must not modify the global/native object");
    assert.equal(f.result().digest.started, 1);
    assert.equal(f.result().digest.fulfilled, 1);
    assert.equal(f.result().digest.rejected, 0);
    assert.equal(f.result().digest.pending, 0);
  });

  await check("digest synchronous and asynchronous failures remain exact", async () => {
    for (const synchronous of [false, true]) {
      for (const rejection of [new Error("digest failure"), null, undefined, 0]) {
        const f = fixture();
        const original = { digest() { if (synchronous) throw rejection; return Promise.reject(rejection); } };
        const observed = f.observer.subtle(original);
        await rejectsIdentically(f.observer.run(() => observed.digest("SHA-256", new Uint8Array()), tick,
          { label: "digest failure" }), rejection);
        assert.equal(f.result().outcome, "rejected");
        assert.equal(f.result().digest.started, 1);
        assert.equal(f.result().digest.rejected, 1);
        assert.equal(f.result().digest.pending, 0);
      }
    }
  });

  await check("actual WebCrypto still calculates the unchanged digest", async () => {
    const f = fixture(), bytes = new TextEncoder().encode("owned #964 WebCrypto contract");
    const original = webcrypto.subtle.digest, observed = f.observer.subtle(webcrypto.subtle);
    const result = await f.observer.run(() => observed.digest("SHA-256", bytes), tick, { label: "real digest" });
    assert.equal(Buffer.from(result).toString("hex"), createHash("sha256").update(bytes).digest("hex"));
    assert.equal(webcrypto.subtle.digest, original);
    assert.equal(f.result().digest.fulfilled, 1);
    assert.equal(f.result().digest.pending, 0);
  });

  await check("held real digest is visible at the legacy boundary and late completion stays with its operation", async () => {
    const f = fixture(), bytes = new TextEncoder().encode("owned held result");
    let real, release;
    const held = { digest(...args) {
      real = webcrypto.subtle.digest(...args);
      return real.then(result => new Promise(resolve => { release = () => resolve(result); }));
    } };
    const observed = f.observer.subtle(held);
    await assert.rejects(f.observer.run(() => observed.digest("SHA-256", bytes), tick,
      { label: "held real digest", mode: "legacy" }));
    const previous = f.result();
    assert.equal(previous.outcome, "legacy-limit");
    assert.equal(previous.digest.started, 1);
    assert.equal(previous.digest.pending, 1);
    assert.ok(previous.digest.oldestPendingMs >= 0);
    await real; await tick();
    assert.equal(typeof release, "function");
    await f.observer.run(async () => { release(); await tick(); return "next"; }, tick, { label: "next operation" });
    assert.equal(f.result().digest.started, 0);
    assert.equal(f.result().digest.fulfilled, 0, "Old completion must not be assigned to a later operation");
    assert.equal(previous.digest.pending, 1, "An emitted failure snapshot must remain stable after a late callback");
  });

  await check("wrong save and snapshot ACKs remain distinguishable from missing ACKs", async () => {
    const f = fixture();
    await assert.rejects(f.observer.run(() => {
      f.observer.message({ cmd: "speichern", id: "owned-save", text: "private fixture content" });
      f.observer.message({ cmd: "mutations_snapshot", token: "owned-snapshot" });
      f.observer.ack("save", "foreign-save"); f.observer.ack("snapshot", "foreign-snapshot");
      return never();
    }, tick, { label: "unmatched ACK", mode: "legacy" }));
    for (const kind of ["save", "snapshot"]) {
      assert.equal(f.result().transport[kind].sent, 1);
      assert.equal(f.result().transport[kind].acked, 0);
      assert.equal(f.result().transport[kind].pending, 1);
      assert.equal(f.result().transport[kind].unmatchedAcks, 1);
    }
  });

  await check("matching save and snapshot ACKs are correlated without reading their content", async () => {
    const f = fixture();
    await f.observer.run(() => {
      f.observer.message({ cmd: "speichern", id: "owned-save", text: "private fixture content" });
      f.observer.message({ cmd: "mutations_snapshot", token: "owned-snapshot", daten: { private: true } });
      f.observer.ack("save", "owned-save"); f.observer.ack("snapshot", "owned-snapshot");
      return Promise.resolve("acknowledged");
    }, tick, { label: "matched ACK" });
    for (const kind of ["save", "snapshot"]) {
      assert.equal(f.result().transport[kind].sent, 1);
      assert.equal(f.result().transport[kind].acked, 1);
      assert.equal(f.result().transport[kind].pending, 0);
      assert.equal(f.result().transport[kind].unmatchedAcks, 0);
    }
  });

  await check("requests already pending at operation start keep their own correlation", async () => {
    const f = fixture();
    f.observer.message({ cmd: "speichern", id: "earlier-save" });
    f.observer.message({ cmd: "mutations_snapshot", token: "earlier-snapshot" });
    await f.observer.run(() => {
      f.observer.ack("save", "earlier-save"); f.observer.ack("snapshot", "earlier-snapshot");
      f.observer.ack("save", "earlier-save"); // A duplicate must not acknowledge another request.
      return Promise.resolve("earlier replies observed");
    }, tick, { label: "carried transport" });
    for (const kind of ["save", "snapshot"]) {
      assert.equal(f.result().transport[kind].sent, 0);
      assert.equal(f.result().transport[kind].pendingAtStart, 1);
      assert.equal(f.result().transport[kind].acked, 1);
      assert.equal(f.result().transport[kind].pending, 0);
    }
    assert.equal(f.result().transport.save.unmatchedAcks, 1);
  });

  await check("MCP tool and protocol errors differ from a fulfilled transport promise", async () => {
    for (const response of [{ result: { isError: true } }, { error: { code: -32602, message: "owned protocol rejection" } }]) {
      const f = fixture();
      await f.observer.run(() => {
        f.observer.message({ cmd: "mcp_antwort", invocation: "foreign", response: { result: {} } });
        f.observer.message({ cmd: "mcp_antwort", invocation: "owned", response });
        return Promise.resolve("transport-completed");
      }, tick, { label: "MCP error reply", invocation: "owned" });
      assert.equal(f.result().outcome, "fulfilled");
      assert.equal(f.result().mcp.matchingReplies, 1);
      assert.equal(f.result().mcp.foreignReplies, 1);
      assert.equal(f.result().mcp.toolError, Boolean(response.result?.isError));
      assert.equal(f.result().mcp.protocolError, Boolean(response.error));
    }
  });

  await check("failure traces have bounded storage and exclude request payloads and identifiers", async () => {
    const f = fixture({ eventLimit: 64 }), sentinel = "PRIVATE_CONTENT_MUST_NOT_APPEAR_964";
    await assert.rejects(f.observer.run(() => {
      for (let index = 0; index < 96; index++) {
        const id = sentinel + index;
        f.observer.message({ cmd: "speichern", id, text: sentinel, contact: { name: sentinel } });
        f.observer.ack("save", id);
      }
      f.observer.message({ cmd: "mcp_antwort", invocation: sentinel,
        response: { error: { message: sentinel }, result: { structuredContent: { contact: sentinel } } } });
      return never();
    }, tick, { label: "bounded trace", invocation: "owned", mode: "legacy" }));
    const result = f.result();
    assert.ok(Array.isArray(result.events));
    assert.ok(result.events.length <= 64);
    assert.ok(result.droppedEvents > 0);
    assert.ok(!JSON.stringify(f.records).includes(sentinel), "Only observer-owned correlation numbers may be logged");
  });

  console.log(JSON.stringify({ contactCopyDiagnosticsChecks: cases, nativeHostAcceptance: false }));
})().catch(error => { console.error(error); process.exitCode = 1; });
