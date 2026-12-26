import assert from "node:assert/strict";
import { Worker } from "node:worker_threads";
import { portPlaceWorkerHost } from "../place-worker.mjs";
import fixture from "./place-fixture.cjs";

const entry = new URL("./place-worker-entry.mjs", import.meta.url);
const table = "DE\t12345\tTestort\tLand\tXX\t\t00\tKreis\t12345\t50\t10\t4\n";
const query = { kategorie: "museum", suchbegriff: "Museum", ort: "Testort", ortExplizit: true };
const ids = ["00000", "00001"];
function setup({ mode, pinned = ids, read, verify, onCreate, ...options } = {}) {
  const calls = [], workers = [], signals = [];
  const catalog = { ...fixture.catalog, pinnedIds: [...pinned], parts: fixture.catalog.parts.map((p, i) =>
    ({ ...p, bbox: i ? [10, 49, 20, 59] : [0, 49, 10, 59] })) };
  const host = portPlaceWorkerHost({ catalog, table, timeoutMs: 3000, ...options,
    createWorker(...args) {
      assert.equal(args.length, 0);
      const worker = new Worker(entry, { workerData: mode, stdout: true, stderr: true });
      worker.stdout.on("data", () => assert.fail("unexpected worker output"));
      worker.stderr.on("data", () => assert.fail("unexpected worker output"));
      workers.push(worker);
      onCreate?.();
      return worker;
    },
    transport(request) {
      const { id, release, start, end, signal } = request;
      assert.deepEqual(Object.keys(request).sort(), ["end", "id", "release", "signal", "start"]);
      assert.equal(release, fixture.catalog.release);
      assert.ok(pinned.includes(id) && !signal.aborted);
      signals.push(signal);
      calls.push([id, start, end]);
      const body = end === 40000 ? fixture.tail.slice() : new Uint8Array(end - start).fill(+id);
      const packet = { status: 206, body, headers: [["Content-Length", String(body.length)],
        ["Content-Range", `bytes ${start}-${end - 1}/40000`]] };
      return read ? read(request, packet) : packet;
    },
    verifyFooter(request) {
      const { id, footer, signal } = request;
      assert.deepEqual(Object.keys(request).sort(), ["footer", "id", "release", "signal"]);
      assert.deepEqual(footer, Uint8Array.of(+id, +id, +id, +id, ...fixture.tail));
      calls.push([id, "footer"]);
      signals.push(signal);
      return verify ? verify(request) : true;
    }
  });
  const search = (q = query, signal = new AbortController().signal) => host.search(q, { signal });
  function closed() {
    assert.ok(workers.every(w => w.threadId === -1));
    assert.ok(signals.every(s => s.aborted));
  }
  return { host, calls, workers, signals, catalog, search, closed };
}

const f = setup({ standardOrt: "12345" });
f.catalog.parts[0].size = 1;
f.catalog.pinnedIds.pop();
const rows = await f.search();
for (const mode of ["contact", "bad-contact"]) {
  const test = setup({ mode });
  const hits = await test.search();
  assert.equal(hits.length, 2);
  for (const hit of hits) {
    assert.equal(hit.website, mode === "contact" ? "https://museum.de/info" : undefined);
    assert.equal(hit.email, mode === "contact" ? "Post@museum.de" : undefined);
  }
  test.closed();
}
assert.deepEqual(rows.map(r => r.name).sort(), ["Testmuseum 0", "Testmuseum 1"]);
assert.deepEqual(f.calls.slice(0, 6), ids.flatMap(id => [[id, 39992, 40000], [id, 39988, 39992], [id, "footer"]]));
assert.equal(f.calls.length, 10);
assert.equal(new Set(f.signals).size, 1);
f.closed();
// The grouped path must deliver the same results without widening the
// worker's permissions or retrying failed batches as single reads.
for (const mode of ["valid", "swapped", "missing", "duplicate-header"]) {
  const grouped = [];
  const test = setup({ transportRanges({ id, ranges, signal }) {
    assert.equal(signal, test.signals[0]);
    grouped.push(...ranges.map(([a, b]) => [id, a, b]));
    const packets = ranges.map(([a, b]) => ({
      status: 206, body: new Uint8Array(b - a).fill(+id),
      headers: [["Content-Length", String(b - a)], ["Content-Range", `bytes ${a}-${b - 1}/40000`]]
    }));
    if (mode === "swapped") packets.reverse();
    if (mode === "missing") packets.pop();
    if (mode === "duplicate-header") packets[1].headers.push(packets[1].headers[0]);
    return packets;
  } });
  if (mode === "valid") assert.deepEqual(await test.search(), rows);
  else await assert.rejects(test.search(), { code: "RANGE" });
  assert.deepEqual(test.calls, f.calls.slice(0, 6));
  assert.deepEqual(grouped, f.calls.slice(6, mode === "valid" ? 10 : 8));
  test.closed();
}
const home = { ...query, ort: "", ortExplizit: false };
const direct = { ...home, erweitert: true, radiusKm: 1, position: { lat: 50, lon: 10 } };
for (const supplied of [undefined, table]) {
  const test = setup({ table: supplied, mode: "no-resolver" });
  assert.deepEqual(await test.search(direct), rows);
  assert.deepEqual(test.calls, f.calls);
  test.closed();
}
assert.throws(() => setup({ table: undefined, standardOrt: "12345" }), { code: "CONFIG" });
for (const invalid of [null, {}, "x".repeat(8 * 1024 * 1024 + 1)])
  assert.throws(() => setup({ table: invalid }), { code: "CONFIG" });
{
  const test = setup({ table: undefined });
  for (const q of [query, home]) await assert.rejects(test.search(q), { code: "INVALID_PLACE" });
  for (const extra of [{ ort: "Testort", ortExplizit: true }, { ortExplizit: true }, { erweitert: false },
    { radiusKm: 3 }, { position: { lat: 50, lon: NaN } }, { position: { lat: 50, lon: 10, extra: true } }])
    await assert.rejects(test.search({ ...direct, ...extra }), { code: "QUERY" });
  assert.equal(test.workers.length, 0);
  assert.equal(test.calls.length, 0);
}
for (const [options, code] of [[{ pinned: ["00000"] }, "UNSUPPORTED_REGION"],
  [{ limits: { requests: 1 } }, "BUDGET"], [{ verify: () => false }, "FOOTER"]]) {
  const test = setup({ ...options, table: undefined });
  await assert.rejects(test.search(direct), { code });
  test.closed();
}
assert.deepEqual(await f.search(home), rows);
assert.deepEqual(await f.search({ ...home, erweitert: true, radiusKm: 1, position: { lat: 50, lon: 10 } }), rows);
assert.equal(new Set(f.workers).size, 3);
f.closed();
for (const extra of [{ url: "untrusted" }, { decoder: "untrusted" }, { position: { lat: 0, lon: 1, path: "/" } },
  { suchbegriff: "x".repeat(301) }])
  await assert.rejects(f.search({ ...query, ...extra }), { code: "QUERY" });
await assert.rejects(f.search({ ...query, get ort() { assert.fail(); } }), { code: "QUERY" });
await assert.rejects(f.search(query, AbortSignal.abort()), { name: "AbortError" });
assert.equal(f.workers.length, 3);
assert.throws(() => setup({ pinned: [] }), { code: "CATALOG" });
assert.throws(() => setup({ timeoutMs: 60001 }), { code: "CONFIG" });
assert.throws(() => setup({ limits: { requests: 257 } }), { code: "LIMIT" });
const revoked = new AbortController();
const startup = setup({ onCreate: () => revoked.abort() });
await assert.rejects(startup.search(query, revoked.signal), { name: "AbortError" });
assert.equal(startup.workers.length, 1);
assert.equal(startup.calls.length, 0);
startup.closed();

for (const [options, code, count] of [
  [{ pinned: ["00000"] }, "UNSUPPORTED_REGION", 0],
  [{ table: "" }, "INVALID_PLACE", 0],
  [{ limits: { bytes: 11 } }, "BUDGET", 1],
  [{ limits: { requests: 1 } }, "BUDGET", 1],
  [{ mode: "protocol:budget", limits: { bytes: 7 } }, "BUDGET", 0],
  [{ verify: () => false }, "FOOTER", 3],
  [{ verify: () => "yes" }, "FOOTER", 3],
  [{ read: (_, p) => ({ ...p, status: 200 }) }, "RANGE", 1],
  [{ read: (_, p) => ({ ...p, body: new Uint8Array(9) }) }, "RANGE", 1],
  [{ read: (_, p) => ({ ...p, body: Uint8Array.of(255, 255, 255, 255, 80, 65, 82, 49) }) }, "FOOTER", 1],
  [{ read: (_, p) => ({ ...p, headers: [...p.headers, p.headers[0]] }) }, "RANGE", 1],
  [{ read: () => { throw Error("private native detail"); } }, "PROTOCOL", 1],
  [{ mode: "decode-error" }, "WORKER", 10],
  [{ mode: "exit" }, "WORKER", 0], [{ mode: "throw" }, "WORKER", 0],
  [{ mode: "hang", timeoutMs: 1000 }, "TIMEOUT", 8]
]) {
  const test = setup(options);
  await assert.rejects(test.search(), { code, message: code });
  assert.equal(test.calls.length, count, code);
  test.closed();
}

for (const mode of ["early", "url", "release", "id", "bounds", "fractional", "data", "verify", "footer", "replay", "parallel"]) {
  const test = setup({ mode: "protocol:" + mode, pinned: ["00000"],
    read: mode === "parallel" ? () => new Promise(() => {}) : undefined });
  await assert.rejects(test.search(), { code: /^(PROTOCOL|RANGE|FOOTER)$/ });
  assert.equal(test.calls.length, { footer: 2, replay: 1, parallel: 1 }[mode] || 0, mode);
  test.closed();
}

for (const mode of ["early", "overlap", "footer", "file", "replay", "release", "count", "requests", "bytes"]) {
  const limits = mode === "requests" ? { requests: 3 } : mode === "bytes" ? { bytes: 17 } : {};
  let sent = false;
  const test = setup({ mode: "protocol:group-" + mode, limits, transportRanges() { sent = true; throw Error(); } });
  await assert.rejects(test.search(), { code: Object.keys(limits).length ? "BUDGET" : /^(RANGE|PROTOCOL)$/ });
  assert.equal(sent, false);
  assert.equal(test.calls.length, mode === "early" ? 0 : 3);
  test.closed();
}

for (const reason of ["abort", "stop", "timeout", "position"]) {
  const entered = Promise.withResolvers(), late = Promise.withResolvers();
  let first = true;
  const wait = ({ signal }, packet) => {
    if (!first) return packet ?? true;
    first = false;
    entered.resolve(signal);
    return late.promise;
  };
  const q = reason === "position" ? direct : query;
  const test = setup(reason === "stop" ? { verify: wait } :
    { read: wait, timeoutMs: 1000, table: q === direct ? undefined : table });
  const controller = new AbortController();
  const pending = test.search(q, controller.signal);
  const rejected = assert.rejects(pending, { name: reason === "timeout" ? "TimeoutError" : "AbortError" });
  const signal = await entered.promise;
  await assert.rejects(test.search(), { code: "BUSY" });
  if (reason === "abort" || reason === "position") controller.abort();
  if (reason === "stop") test.host.stop();
  await rejected;
  assert.ok(signal.aborted);
  test.closed();
  const before = test.calls.length;
  assert.equal(before, reason === "stop" ? 3 : 1);
  const next = test.search(q);
  if (reason === "stop") late.resolve(true);
  else late.reject(Error("late native detail"));
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(await next, rows);
  assert.equal(test.calls.length, before + 10);
  test.closed();
}
console.log("Places worker: pinned protocol, synthetic searches, cancellation, timeout and termination OK");
