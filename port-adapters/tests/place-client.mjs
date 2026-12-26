import assert from "node:assert/strict";
import { portPlaceClient } from "../place-client.mjs";
import { peer } from "./place-client-fixture.mjs";

const query = { kategorie: "museum", suchbegriff: "Museum", ort: "Testort", ortExplizit: true };
const direct = { ...query, ort: "", ortExplizit: false, erweitert: true, radiusKm: 5, position: { lat: 50, lon: 10 } };
const tick = () => new Promise(resolve => setImmediate(resolve));
async function setup(options = {}) {
  const scope = Object.assign(new EventTarget(), { EventTarget, Event });
  const native = peer(scope, options);
  let changes = 0;
  const config = { scope, send: native.send, createWorker: native.createWorker, changed() { changes++; },
    timeoutMs: options.timeoutMs ?? 3000, getDefaultPlace: options.getDefaultPlace };
  const client = portPlaceClient(config);
  assert.throws(() => portPlaceClient(config), { code: "CONFIG" });
  native.ready();
  assert.equal(scope.MagnoliePlaces, undefined);
  client.unlock();
  const ready = native.ready();
  native.reply(ready);
  const provider = scope.MagnoliePlaces;
  assert.equal(provider.hasDefaultPlace, false);
  assert.equal(changes, 1);
  assert.equal(native.messages.length, 0);
  await assert.rejects(provider.search(query), { code: "DISABLED" });
  const state = await provider.preferences.read();
  return { ...native, provider, state, scope, client, ready, ops: () => native.messages.map(m => m.op) };
}

{
  let reads = 0, place = "12345 Testort", release;
  const f = await setup({ getDefaultPlace() { reads++; return place; }, edit(op, msg) {
    if (op === "table" && place === "12345 Testort") release = msg;
    else return msg;
  } });
  assert.equal(reads, 0);
  const implicit = { ...query, ort: "", ortExplizit: false };
  const pending = assert.rejects(f.provider.search(implicit), { code: "MISSING_PLACE" });
  await tick();
  place = "23456 Neu";
  f.reply(release);
  await pending;
  assert.equal(f.workers.length, 0);
  assert.equal(f.ops().at(-1), "stop");
  reads = 0;
  await f.provider.search(query);
  await f.provider.search({ ...implicit, erweitert: true, radiusKm: 5, position: { lat: 50, lon: 10 } });
  assert.equal(reads, 0);
  place = "Private\n12345 Testort";
  assert.equal(f.provider.hasDefaultPlace, false);
  const length = f.messages.length;
  await assert.rejects(f.provider.search(implicit), { code: "MISSING_PLACE" });
  assert.equal(f.messages.length, length);
  f.client.dispose();
}
{
  const f = await setup();
  const rows = await f.provider.search(query);
  assert.deepEqual(rows.map(r => r.name).sort(), ["Testmuseum 0", "Testmuseum 1"]);
  assert.deepEqual(f.ops().slice(0, 5), ["read", "start", "table", "ack", "ack"]);
  assert.equal(f.ops().filter(x => x === "footer").length, 2);
  assert.deepEqual(f.messages.filter(m => m.op === "ranges").map(m => m.ranges),
    Array(2).fill([[4, 12], [9012, 9108]]));
  assert.equal(f.ops().at(-1), "stop");
  const position = await f.provider.locate();
  assert.deepEqual(position, { lat: 50, lon: 10 });
  const offset = f.messages.length;
  assert.deepEqual(await f.provider.search({ ...direct, position }), rows);
  const ops = f.ops().slice(offset);
  assert.deepEqual(ops.slice(0, 2), ["start", "range"]);
  assert.equal(ops.includes("table"), false);
  assert.equal(ops.at(-1), "stop");
  assert.equal(f.workers.length, 2);
  assert.ok(f.workers.every(w => w.threadId === -1));
  assert.doesNotMatch(JSON.stringify(f.messages), /Testort|Museum|position|lat"|lon"|suchbegriff|ort"|footer":/);
  const count = f.messages.length;
  for (const extra of [{ ort: "Testort", ortExplizit: true }, { ortExplizit: true }, { erweitert: false },
    { radiusKm: undefined }, { position: { lat: Infinity, lon: 10 } }, { position: { lat: 50, lon: 10, url: "/" } }])
    await assert.rejects(f.provider.search({ ...direct, ...extra }), { code: "QUERY" });
  for (const position of [{ lat: 91, lon: 10 }, { lat: 50, lon: -181 }])
    await assert.rejects(f.provider.search({ ...direct, position }), { code: "INVALID_POSITION" });
  const hidden = Object.defineProperty({ ...direct }, "position", { enumerable: false });
  await assert.rejects(f.provider.search(hidden), { code: "QUERY" });
  await assert.rejects(f.provider.search({ ...query, url: "forbidden" }), { code: "QUERY" });
  await assert.rejects(f.provider.search(query, { signal: AbortSignal.abort() }), { code: "ABORT" });
  await assert.rejects(f.provider.preferences.setRadius(f.state.revision, 3));
  assert.equal(f.messages.length, count);
  f.network(false);
  await assert.rejects(f.provider.search(direct), { code: "OFFLINE" });
  await assert.rejects(f.provider.locate(), { code: "OFFLINE" });
  f.reply({ ...f.ready, event: "connectivity", status: 1 });
  assert.equal(f.provider.online, false);
  f.network(true);
  assert.equal(f.messages.length, count);
  f.client.reset();
  f.client.unlock();
  f.reply(f.ready);
  assert.equal(f.scope.MagnoliePlaces, undefined);
  f.reply({ ...f.ready, token: "b".repeat(48) });
  assert.notEqual(f.provider, f.scope.MagnoliePlaces);
  await assert.rejects(f.provider.search(query), { code: "ABORT" });
  f.client.dispose();
  assert.equal(f.scope.MagnoliePlacesReply, undefined);
}
{
  const f = await setup({ first: true });
  assert.equal(f.state, null);
  const api = f.provider.preferences;
  const enabled = await api.enable(null);
  assert.equal(enabled.enabled, true);
  const changed = await api.setRadius(enabled.revision, 25);
  assert.equal(changed.radiusKm, 25);
  assert.notEqual(changed.revision, enabled.revision);
  assert.equal((await api.revoke()).enabled, false);
  assert.deepEqual(f.ops(), ["read", "enable", "setRadius", "revoke"]);
  f.client.dispose();
}
{
  const f = await setup({ getDefaultPlace: () => "12345 Testort", tableUnavailable: true });
  for (const input of [query, { ...query, ort: "", ortExplizit: false }]) {
    const before = f.messages.length;
    await assert.rejects(f.provider.search(input), { code: "UNAVAILABLE" });
    assert.deepEqual(f.ops().slice(before), ["start", "table"]); // Native failure already dropped the job.
  }
  assert.equal(f.workers.length, 0);
  assert.equal((await f.provider.search(direct)).length, 2);
  assert.equal(f.ops().filter(x => x === "table").length, 2);
  f.client.dispose();
}
{
  const entered = Promise.withResolvers();
  const f = await setup({ edit(op, msg) {
    if (op === "range") entered.resolve(msg);
    else return msg;
  } });
  const c = new AbortController();
  const aborted = assert.rejects(f.provider.search(direct, { signal: c.signal }), { code: "ABORT" });
  const late = await entered.promise;
  c.abort();
  await aborted;
  f.reply(late);
  await tick();
  assert.deepEqual(f.ops(), ["read", "start", "range", "stop"]);
  assert.equal(f.workers[0].threadId, -1);
  f.client.dispose();
}
for (const reason of ["abort", "revoke", "dispose"]) {
  let release, held;
  const stopping = new Promise(resolve => { release = resolve; });
  const f = await setup({ edit(op, msg) {
    if (op !== "stop") return msg;
    held = msg;
    release();
  } });
  const c = new AbortController();
  const result = assert.rejects(f.provider.search(query, { signal: c.signal }), { code: "ABORT" });
  await stopping;
  const deliver = f.scope.MagnoliePlacesReply;
  if (reason === "abort") c.abort();
  if (reason === "revoke") await f.provider.preferences.revoke();
  if (reason === "dispose") f.client.dispose();
  deliver(held);
  await result;
  assert.equal(f.ops().filter(op => op === "stop").length, 1);
  assert.equal(f.ops().at(-1), reason === "revoke" ? "revoke" : "stop");
  f.client.dispose();
}
{
  const f = await setup({ mode: "multi-chunk" });
  assert.equal((await f.provider.search(direct)).length, 2);
  const groups = f.messages.filter(m => m.op === "ranges");
  assert.equal(groups.length, 2);
  for (const g of groups) assert.deepEqual(f.messages.filter(m => m.seq === g.seq && m.op === "ack")
    .map(m => m.index), [0, 1]);
  f.client.dispose();
}
for (const corrupt of [
  x => ({ ...x, headers: x.headers.slice(1) }), x => ({ ...x, headers: x.headers.toReversed() }),
  x => ({ ...x, length: x.length + 1 }), x => ({ ...x, job: "f".repeat(32) }),
  x => ({ ...x, status: 200 }), x => ({ ...x, index: 1 })
]) {
  const f = await setup({ edit: (op, msg) => op === "ranges" ? corrupt(msg) : msg });
  await assert.rejects(f.provider.search(direct), { code: "PROTOCOL" });
  assert.deepEqual(f.ops().slice(-2), ["ranges", "stop"]);
  f.client.dispose();
}
for (const corrupt of [
  x => ({ ...x, length: 8388609 }), x => ({ ...x, index: 2 }), x => ({ ...x, last: true }),
  x => ({ ...x, data: "!" }), x => ({ ...x, receipt: "bad" }), x => ({ ...x, job: "f".repeat(32) }),
  x => ({ ...x, extra: true }), x => ({ ...x, length: 1, last: true, data: "/w==" })
]) {
  const f = await setup({ edit: (op, msg) => op === "table" ? corrupt(msg) : msg });
  await assert.rejects(f.provider.search(query), { code: "PROTOCOL" });
  assert.deepEqual(f.ops(), ["read", "start", "table", "stop"]);
  assert.equal(f.workers.length, 0);
  f.client.dispose();
}
for (const [options, code] of [
  [{ edit: (op, msg) => op === "range" ? { ...msg, headers: [] } : msg }, "PROTOCOL"],
  [{ edit: (op, msg) => op === "footer" ? { ...msg, value: false } : msg }, "FOOTER"],
  [{ mode: "decode-error" }, "WORKER"],
  [{ mode: "hang", timeoutMs: 450 }, "TIMEOUT"],
  [{ edit: (op, msg) => op === "table" ? null : msg, timeoutMs: 50 }, "TIMEOUT"]
]) {
  const f = await setup(options);
  await assert.rejects(f.provider.search(query), { code });
  await tick();
  assert.equal(f.ops().at(-1), "stop");
  assert.ok(f.workers.every(w => w.threadId === -1));
  f.client.dispose();
}
for (const reason of ["abort", "revoke", "offline", "reset", "dispose"]) {
  let held;
  const f = await setup({ edit(op, msg) {
    if (op !== "table" || msg.index !== 1) return msg;
    held = msg;
  } });
  const c = new AbortController();
  const result = f.provider.search(query, { signal: c.signal });
  const rejected = assert.rejects(result, { code: reason === "offline" ? "OFFLINE" : "ABORT" });
  await tick();
  assert.ok(held);
  await assert.rejects(f.provider.search(query), { code: "BUSY" });
  const delivery = f.scope.MagnoliePlacesReply;
  if (reason === "abort") c.abort();
  if (reason === "revoke") {
    c.abort();
    assert.equal((await f.provider.preferences.revoke()).enabled, false);
  }
  if (reason === "offline") f.network(false);
  if (reason === "reset") f.client.reset();
  if (reason === "dispose") f.client.dispose();
  delivery(held);
  await rejected;
  await tick();
  assert.equal(f.workers.length, 0);
  assert.equal(f.ops().at(-1), reason === "offline" ? "ack" : reason === "revoke" ? "revoke" : "stop");
  f.client.dispose();
}
{
  let held;
  const f = await setup({ enabled: false, edit(op, msg) {
    if (op === "enable") held = msg;
    else return msg;
  } });
  const c = new AbortController();
  const p = f.provider.preferences;
  const denied = assert.rejects(p.enable(f.state.revision, { signal: c.signal }), { code: "ABORT" });
  c.abort();
  await p.revoke();
  f.reply(held);
  await denied;
  assert.deepEqual(f.ops(), ["read", "enable", "revoke"]);
  await assert.rejects(f.provider.locate(), { code: "DISABLED" });
  f.client.dispose();
}
console.log("Places client: wire, real workers, lifecycle, chunk bounds and cancellation OK");
