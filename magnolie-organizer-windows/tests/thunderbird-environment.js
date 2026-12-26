"use strict";
const assert = require("node:assert/strict"), fs = require("node:fs"), path = require("node:path"), vm = require("node:vm");
let managed = true, enumerations = 0, retained = 0, released = 0;
let provider, providerStarts = 0;
const handles = ["0", "0x0", "0X0000", "", null, undefined, "0x1234", "3456", "malformed", 0];
const context = {
  ChromeUtils: { importESModule: () => ({ ExtensionCommon: { ExtensionAPI: class {} },
    XPCOMUtils: { defineLazyGlobalGetters() {} }, MailServices: {}, CardDAVDirectory: {}, cal: {}, CalDavGenericRequest: {},
    ExtensionParent: { GlobalManager: { getExtension: id => id === "tbsync@jobisoft.de" ? provider : undefined } } }) },
  Services: { prefs: { getBoolPref: () => managed, getStringPref: () => "11111111-1111-4111-8111-111111111111" }, appinfo: { processID: 42 }, env: { get: () => "" },
    startup: { enterLastWindowClosingSurvivalArea() { retained++; }, exitLastWindowClosingSurvivalArea() { released++; } },
    wm: { getEnumerator() { enumerations++; return handles.map(nativeHandle => ({
      docShell: { treeOwner: { QueryInterface: () => ({ nativeHandle }) } }
    })); } } },
  PathUtils: { profileDir: "owned-empty-profile" }, Ci: { nsIBaseWindow: {} }
};
vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../app/thunderbird/api.js"), "utf8"), context);
const extension = new context.magnolie();
let readyCallback, wakeups = 0;
extension.extension = { once(event, callback) { assert.equal(event, "ready"); readyCallback = callback; },
  emit(event) { assert.equal(event, "start-background-script"); wakeups++; } };
const manifest = JSON.parse(fs.readFileSync(path.join(__dirname, "../app/thunderbird/manifest.json"), "utf8"));
assert.ok(manifest.experiment_apis.magnolie.parent.events.includes("startup"));
extension.onStartup();
assert.equal(retained, 1, "Warm-profile lifetime must be retained before the delayed background page requests its API");
assert.equal(wakeups, 0, "Do not wake the background before its manifest is ready");
readyCallback(); assert.equal(wakeups, 1, "A silent warm profile cannot wait for a browser window before connecting its native bridge");
const request = extension.getAPI().magnolie.request;
(async () => {
  assert.equal(retained, 1, "A silent managed helper must retain its native service lifetime without a mail window");
  extension.getAPI();
  assert.equal(retained, 1, "Repeated API setup must not retain another lifetime lease");
  const value = await request({ version: 1, id: "a".repeat(32), op: "environment" });
  assert.deepEqual(JSON.parse(JSON.stringify(value.mailWindows)), ["0x1234", "3456", "malformed", 0],
    "Absent native widgets must be omitted, while nonzero/malformed values must still reach the native ownership validator");
  assert.equal(value.pid, 42); assert.equal(value.managed, true);
  assert.equal((await request({ version: 1, id: "a".repeat(32), op: "managed-source-scope" })).profile_id,
    "11111111-1111-4111-8111-111111111111", "Managed source RPC lost its persistent profile namespace");
  provider = {
    backgroundState: "stopped",
    promiseBackgroundStarted() {},
    emit(event) { assert.equal(event, "start-background-script"); providerStarts++; }
  };
  const stopping = await request({ version: 1, id: "a".repeat(32), op: "environment", purpose: "shutdown" });
  assert.equal(stopping.managed, true); assert.equal(stopping.pid, 42);
  assert.equal(stopping.profile, "owned-empty-profile");
  assert.equal(providerStarts, 0, "Reading the owner at shutdown must not start a provider background");
  assert.deepEqual(JSON.parse(JSON.stringify(stopping.mailWindows)), []);
  await request({ version: 1, id: "a".repeat(32), op: "environment" });
  assert.equal(providerStarts, 1, "The normal environment query still starts a dormant provider");
  managed = false;
  await assert.rejects(request({ version: 1, id: "a".repeat(32), op: "managed-source-scope" }));
  const personal = await request({ version: 1, id: "b".repeat(32), op: "environment" });
  assert.deepEqual(JSON.parse(JSON.stringify(personal.mailWindows)), []);
  assert.equal(enumerations, 2, "Neither shutdown nor a personal profile should enumerate managed mail windows");
  const personalExtension = new context.magnolie(); personalExtension.onStartup(); personalExtension.getAPI(); personalExtension.onShutdown();
  assert.equal(retained, 1); assert.equal(released, 0, "A personal profile must not alter the managed lifetime");
  extension.onShutdown(); extension.onShutdown();
  assert.equal(released, 1, "The managed lifetime must be released exactly once on shutdown");
  const replies = [], nativeOperations = [];
  let listener, providerReady = false, providerPings = 0;
  const port = { onMessage: { addListener(value) { listener = value; } }, onDisconnect: { addListener() {} },
    postMessage(value) { replies.push(value); }, disconnect() { throw new Error("Unexpected disconnect"); } };
  const background = {
    browser: {
      magnolie: { async request(message) {
        nativeOperations.push(message.op);
        if (message.op === "environment") return { managed: true, pid: 42, profile: "owned-profile", mailWindows: ["0x1234"] };
        if (message.op === "status") return { google: { accounts: ["cached@example.test"], pending: false } };
        throw new Error("A read attempted an interactive operation: " + message.op);
      } },
      runtime: { connectNative() { return port; }, async sendMessage(id, message) {
        assert.equal(id, "tbsync@jobisoft.de");
        if (message.op === "ping") providerPings++;
        if (message.op === "ping" && !providerReady) throw new Error("Provider has not started");
        assert.ok(["ping", "status"].includes(message.op), "Reading settings invoked provider sign-in");
        return { protocol: 1, ready: providerReady, accounts: [], login: { pending: false } };
      } }
    },
    setTimeout: () => 0, clearTimeout() {}
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../app/thunderbird/background.js"), "utf8"), background);
  const tick = () => new Promise(resolve => setImmediate(resolve));
  await tick(); assert.equal(typeof listener, "function");
  listener({ version: 1, id: "b".repeat(32), op: "environment", purpose: "shutdown" }); await tick();
  const owner = replies.shift();
  assert.equal(owner.ok, true);
  assert.equal(owner.pid, 42);
  assert.equal(owner.profile, "owned-profile");
  assert.equal(providerPings, 0, "Reading the owner at shutdown must not wake TbSync through runtime messaging");
  listener({ version: 1, id: "c".repeat(32), op: "environment" }); await tick();
  assert.equal(replies[0].ok, true, "Provider failure must not hide the helper identity/window handles from the native owner");
  assert.equal(replies[0].ready, false); assert.equal(replies[0].providerReady, false);
  assert.deepEqual(JSON.parse(JSON.stringify(replies[0].mailWindows)), ["0x1234"]);
  providerReady = true;
  listener({ version: 1, id: "d".repeat(32), op: "environment" }); await tick();
  assert.equal(replies[1].ok, true); assert.equal(replies[1].ready, true);
  assert.equal(providerPings, 2, "Normal environment polling still checks provider readiness");
  listener({ version: 1, id: "e".repeat(32), op: "status" }); await tick();
  assert.equal(replies[2].ok, true);
  assert.deepEqual(JSON.parse(JSON.stringify(replies[2].google.accounts)), ["cached@example.test"]);
  assert.ok(nativeOperations.every(op => ["environment", "status"].includes(op)), "A stored account read opened sign-in");
  console.log("THUNDERBIRD ENVIRONMENT PASS: absent headless widgets, retained native validation inputs, managed-profile scope");
})().catch(error => { console.error(error); process.exitCode = 1; });
