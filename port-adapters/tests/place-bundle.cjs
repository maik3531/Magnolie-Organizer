"use strict";
// Node 22. Load only hash-checked local files; no evaluation of strings.
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { resolve } = require("node:path");
const { createHash } = require("node:crypto");
const { Worker, isMainThread, parentPort, workerData } = require("node:worker_threads");
const lock = require("../places-offline/sources.lock.json");
const { peer } = require("./place-client-fixture.mjs");

const dir = isMainThread ? process.argv[2] : workerData;
function checked(name) {
  const file = resolve(dir, name);
  const bytes = readFileSync(file);
  assert.equal(createHash("sha256").update(bytes).digest("hex"), lock.outputs[name]);
  return { file, bytes };
}
const worker = checked("places-worker.js");
if (!isMainThread) {
  globalThis.self = globalThis;
  globalThis.postMessage = msg => parentPort.postMessage(msg);
  require(worker.file);
  assert.equal(typeof self.onmessage, "function");
  parentPort.on("message", data => self.onmessage({ data }));
} else {
  main().catch(error => { console.error(error); process.exitCode = 1; });
}

async function main() {
  const bootstrap = checked("places-bootstrap.js");
  const uri = "magnolie-organizer://app/index.html", channel = "bridge_" + "a".repeat(32);
  const url = "data:text/javascript;base64," + worker.bytes.toString("base64");
  assert.ok(bootstrap.bytes.includes(url));
  let started = 0, stopped = 0, local;
  class BrowserWorker {
    constructor(...args) {
      assert.ok(args.length === 1 && args[0] === url);
      started++;
      this.thread = new Worker(__filename, { workerData: dir });
      this.thread.on("message", data => this.onmessage?.({ data }));
      this.thread.on("error", err => { throw err; });
    }
    postMessage(data) {
      if (data.type === "search") local = { standardOrt: data.standardOrt, query: data.query,
        hasTable: Object.hasOwn(data, "table") };
      this.thread.postMessage(data);
    }
    terminate() { stopped++; return this.thread.terminate(); }
  }
  function load(overrides = {}) {
    const w = Object.assign(new EventTarget(), {
      EventTarget, Event, AbortSignal, Object, Worker: BrowserWorker,
      location: { href: uri }, __MAGNOLIE_BRUECKE__: channel,
      webkit: { messageHandlers: { [channel]: { postMessage: assert.fail } } }
    });
    w.top = w;
    Object.assign(w, overrides);
    globalThis.window = w;
    globalThis.document = { URL: w.location.href };
    delete require.cache[bootstrap.file];
    require(bootstrap.file);
    return w;
  }
  for (const href of [uri + "#x", uri + "?x", "magnolie-organizer://app/", "file:///index.html",
    "https://app/index.html", "magnolie-organizer://app.invalid/index.html", "http://127.0.0.1/index.html"]) {
    assert.equal(load({ location: { href } }).MagnoliePlacesBootstrap, undefined);
  }
  for (const bad of [{ top: {} }, { App: {} }, { webkit: null }, { Worker: null },
    { __MAGNOLIE_BRUECKE__: "bridge" }, { MagnoliePlaces: {} }, { MagnoliePlacesReply() {} }]) {
    assert.equal(load(bad).MagnoliePlacesBootstrap, undefined);
  }
  const stale = load();
  stale.location.href += "#changed";
  assert.throws(() => stale.MagnoliePlacesBootstrap({ scope: stale, send: assert.fail, changed: assert.fail }));
  const scope = load();
  const native = peer(scope);
  let changes = 0;
  const args = { scope, send: native.send, changed() { changes++; }, createWorker: assert.fail,
    getDefaultPlace: () => "12345 Testort" };
  const client = scope.MagnoliePlacesBootstrap(args);
  assert.throws(() => scope.MagnoliePlacesBootstrap(args));
  native.ready();
  assert.equal(scope.MagnoliePlaces, undefined);
  client.unlock();
  native.ready();
  assert.equal(changes, 1);
  const api = scope.MagnoliePlaces;
  assert.equal(api.hasDefaultPlace, false);
  assert.equal(native.messages.length, 0);
  await api.preferences.read();
  assert.equal(api.hasDefaultPlace, true);
  assert.equal(started, 0);
  // The real bundled worker must reach the native footer check. This fixture's
  // four arbitrary metadata bytes must then fail in the real metadata parser.
  await assert.rejects(api.search({ kategorie: "museum", suchbegriff: "Museum", ort: "", ortExplizit: false }),
    { code: "WORKER" });
  assert.equal(started, 1);
  assert.equal(stopped, 1);
  assert.equal(local.standardOrt, "12345 Testort");
  assert.equal(local.hasTable, true);
  assert.equal(local.query.ortExplizit, false);
  assert.equal(local.query.ort, "");
  assert.doesNotMatch(JSON.stringify(native.messages), /Testort|Museum|standardOrt/);
  assert.deepEqual(native.messages.map(m => m.op),
    ["read", "start", "table", "ack", "ack", "range", "ack", "range", "ack", "footer", "stop"]);
  const offset = native.messages.length;
  await assert.rejects(api.search({ ...local.query, erweitert: true, radiusKm: 5, position: { lat: 50, lon: 10 } }),
    { code: "WORKER" });
  assert.equal(local.hasTable, false);
  assert.equal(local.standardOrt, "");
  assert.equal(started, 2);
  assert.equal(stopped, 2);
  assert.deepEqual(native.messages.slice(offset).map(m => m.op),
    ["start", "range", "ack", "range", "ack", "footer", "stop"]);
  assert.doesNotMatch(JSON.stringify(native.messages), /Testort|Museum|standardOrt|position|lat"|lon"/);
  scope.location.href += "#changed";
  scope.dispatchEvent(new Event("hashchange"));
  assert.equal(scope.MagnoliePlaces, undefined);
  assert.equal(scope.MagnoliePlacesReply, undefined);
  assert.equal(changes, 2);
  console.log("Places bundles: exact URI, WebKit gate, fixed worker, footer rejection and disposal OK");
}
