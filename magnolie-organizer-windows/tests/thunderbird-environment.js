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
  assert.equal(stopping.shutdownTicket, "a".repeat(32));
  const stop = { version: 1, id: "c".repeat(32), op: "shutdown-owned", ticket: stopping.shutdownTicket,
    profile: stopping.profile, expectedPid: stopping.pid };
  let scheduled = 0;
  const imports = context.ChromeUtils.importESModule;
  context.ChromeUtils.importESModule = url => url.endsWith("/Timer.sys.mjs")
    ? { setTimeout() { scheduled++; } } : imports(url);
  await assert.rejects(request({ ...stop, expectedPid: 43 }));
  await assert.rejects(request({ ...stop, profile: "other" }));
  await assert.rejects(request({ ...stop, ticket: "b".repeat(32) }));
  assert.equal(scheduled, 0);
  assert.equal(providerStarts, 0, "Reading the owner at shutdown must not start a provider background");
  assert.deepEqual(JSON.parse(JSON.stringify(stopping.mailWindows)), []);
  await request({ version: 1, id: "a".repeat(32), op: "environment" });
  assert.equal(providerStarts, 1, "The normal environment query still starts a dormant provider");
  let delayed;
  provider = { backgroundState: "stopped", once(event, cb) { delayed = cb; }, emit() { providerStarts++; } };
  extension.startManagedProviderBackgrounds();
  const withTimer = context.ChromeUtils.importESModule;
  context.ChromeUtils.importESModule = url => url.endsWith("/Timer.sys.mjs")
    ? { setTimeout() { throw new Error("timer"); } } : imports(url);
  await assert.rejects(request(stop), /timer/);
  context.ChromeUtils.importESModule = withTimer;
  await request(stop);
  delayed();
  assert.equal(providerStarts, 1, "A pending provider wakeup survived stop");
  for (const op of ["shutdown-owned", "shutdown", "environment", "managed-source-scope", "status"])
    await assert.rejects(request({ ...stop, op }), /closing/);
  await assert.rejects(extension.getAPI().magnolie.request({ ...stop, op: "environment", purpose: "shutdown" }), /closing/);
  assert.equal(scheduled, 1);
  context.ChromeUtils.importESModule = imports;
  managed = false;
  const personalExtension = new context.magnolie(); personalExtension.onStartup();
  const personalRequest = personalExtension.getAPI().magnolie.request;
  await assert.rejects(personalRequest(stop));
  await assert.rejects(personalRequest({ ...stop, op: "shutdown" }));
  await assert.rejects(personalRequest({ version: 1, id: "a".repeat(32), op: "managed-source-scope" }));
  const personal = await personalRequest({ version: 1, id: "b".repeat(32), op: "environment" });
  assert.deepEqual(JSON.parse(JSON.stringify(personal.mailWindows)), []);
  assert.equal(enumerations, 2, "Neither shutdown nor a personal profile should enumerate managed mail windows");
  personalExtension.onShutdown();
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
  // Exercise both halves of the bridge while the synthetic quit timer is pending.
  managed = true;
  provider = undefined;
  context.Services.env.get = key => key === "MAGNOLIE_ACCOUNT_PROBE_TRACE" ? context.PathUtils.profileDir : "";
  context.PathUtils.join = (_, file) => file;
  for (const op of ["shutdown-owned", "shutdown"]) {
    const bridge = new context.magnolie(), phases = [], calls = [], timers = [], answers = [], retries = [];
    context.IOUtils = { async exists() { return true; }, async writeUTF8(file, text) {
      if (file === "browser-transport.log") phases.push(text.trim());
    } };
    context.ChromeUtils.importESModule = url => url.endsWith("/Timer.sys.mjs")
      ? { setTimeout(cb, ms) { timers.push({ cb, ms }); } } : imports(url);
    let receive, lost;
    const native = { onMessage: { addListener(cb) { receive = cb; } },
      onDisconnect: { addListener(cb) { lost = cb; } }, postMessage(value) { answers.push(value); },
      disconnect() { assert.fail("Unexpected disconnect"); } };
    const runtime = { connectNative() { return native; }, async sendMessage(id, message) {
      calls.push(message.op); return { protocol: 1, ready: true, ok: true };
    } };
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../app/thunderbird/background.js"), "utf8"),
      { browser: { ...bridge.getAPI(), runtime }, clearTimeout() {}, setTimeout(cb, ms) {
        if (ms === 30000) retries.push(cb);
      } });
    await tick();
    const send = (digit, fields) => receive({ ...fields, version: 1, id: digit.repeat(32) });
    const ask = { op: "environment", purpose: "shutdown" };
    const rename = { op: "manage-account", provider: "microsoft", action: "rename", accountId: "synthetic", name: "Synthetic" };
    send("1", ask);
    send("2", { ...stop, ticket: "0".repeat(32) });
    send("3", rename);
    await tick();
    assert.equal(answers[0].shutdownTicket, "1".repeat(32));
    assert.equal(answers[1].ok, false);
    assert.equal(answers[2].ok, true);
    assert.deepEqual(calls, ["rename"]);
    assert.equal(timers.length, 0);
    phases.length = 0;
    const close = { op, expectedPid: 42, profile: "owned-empty-profile", ticket: answers[0].shutdownTicket };
    [close, close, { op: "environment" }, ask, rename, { op: "shutdown" }].forEach((fields, i) => send(String(i + 4), fields));
    await tick();
    assert.equal(answers[3].ok, true);
    assert.equal(answers[3].id, "4".repeat(32));
    assert.deepEqual(answers.slice(4).map(value => ({ ...value })),
      ["5", "6", "7", "8", "9"].map(digit => ({ version: 1, id: digit.repeat(32), ok: false })));
    assert.deepEqual(calls, ["rename"], "No late ping or direct account change");
    assert.deepEqual(phases, ["received", "native-api-done", "reply-sent", ...Array(5).fill(["received", "reply-sent"]).flat()]);
    assert.deepEqual(timers.map(timer => timer.ms), [200]);
    lost();
    await tick();
    assert.equal(retries.length, 0);
    let attempts = 0;
    context.Ci.nsIAppStartup = { eAttemptQuit: 72 };
    context.Services.startup.quit = mode => { assert.equal(mode, 72); attempts++; };
    timers[0].cb();
    assert.equal(attempts, 1);
    await assert.rejects(bridge.getAPI().magnolie.request({ ...stop, op: "environment" }), /closing/);
    assert.equal(retained - released, op === "shutdown-owned" ? 1 : 0);
    await tick();
    assert.equal(retries.length, 0, "Missing flags cannot authorize recovery");
    bridge.onShutdown();
  }
  context.ChromeUtils.importESModule = imports;
  assert.equal(retained, released);

  const startup = context.Services.startup;
  for (const mode of ["refused", "lost", "late-ping", "stop-only", "late-confirm", "already-confirmed", "confirmed", "attempting", "throw", "missing", "legacy"]) {
    const bridge = new context.magnolie(), timers = [], retries = [], replies = [], calls = [], wake = [];
    let receive, lost, attempts = 0, ports = 0, starts = 0, pause;
    startup.shuttingDown = startup.attemptingQuit = false;
    startup.quit = () => {
      attempts++;
      if (mode === "throw") throw new Error("quit");
      if (mode === "missing") delete startup.attemptingQuit;
      if (mode === "attempting") startup.attemptingQuit = true;
      if (mode === "confirmed" || attempts === 2) startup.shuttingDown = true;
    };
    provider = { backgroundState: "stopped", once(event, cb) { wake.push(cb); }, emit() { starts++; } };
    context.IOUtils = { async exists() { return true; }, async writeUTF8(file, text) {
      if (text === "received\n" && pause) await pause;
    } };
    context.ChromeUtils.importESModule = url => url.endsWith("/Timer.sys.mjs")
      ? { setTimeout(cb) { timers.push(cb); } } : imports(url);
    const runtime = {
      connectNative() {
        ports++;
        return { onMessage: { addListener(cb) { receive = cb; } }, onDisconnect: { addListener(cb) { lost = cb; } },
          postMessage(value) { replies.push(value); }, disconnect() { assert.fail("Unexpected disconnect"); } };
      },
      async sendMessage(id, message) {
        calls.push(message.op);
        if (mode === "late-ping") startup.shuttingDown = true;
        return { protocol: 1, ready: true, ok: true };
      }
    };
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../app/thunderbird/background.js"), "utf8"),
      { browser: { ...bridge.getAPI(), runtime }, clearTimeout() {}, setTimeout(cb, ms) {
        if (ms === 30000) retries.push(cb);
      } });
    await tick();
    const send = (digit, fields) => receive({ ...fields, version: 1, id: digit.repeat(32) });
    const ask = { op: "environment", purpose: "shutdown" }, read = { op: "environment" };
    const change = { op: "manage-account", action: "rename", provider: "microsoft", accountId: "test", name: "Test" };
    send("1", ask);
    await tick();
    const close = { ...stop, ticket: replies[0].shutdownTicket };
    send("2", mode === "legacy" ? { op: "shutdown" } : close);
    send("3", read);
    send("4", change);
    await tick();
    assert.deepEqual(replies.map(r => r.ok), [true, true, false, false]);
    let resume;
    pause = new Promise(resolve => { resume = resolve; });
    send("5", ask);
    send("6", change);
    await tick();
    const oldPort = receive;
    if (mode === "lost" || mode === "late-confirm") lost();
    assert.equal(timers.length, 1);
    const exits = released;
    if (mode === "already-confirmed") startup.shuttingDown = true;
    timers[0]();
    await tick();
    assert.equal(attempts, mode === "already-confirmed" ? 0 : 1);
    assert.equal(released - exits, mode === "legacy" ? 1 : 0);
    assert.equal(retained - released, mode === "legacy" ? 0 : 1, "Do not trigger eConsiderQuit before deciding");
    resume();
    await tick();
    assert.deepEqual(replies.slice(4).map(r => [r.id, r.ok]), [["5".repeat(32), false], ["6".repeat(32), false]]);
    assert.deepEqual(calls, []);
    if (mode === "lost" || mode === "late-confirm") {
      assert.equal(retries.length, 1);
      if (mode === "late-confirm") startup.shuttingDown = true;
      await retries[0]();
      await tick();
      assert.equal(ports, mode === "lost" ? 2 : 1);
      oldPort({ ...change, version: 1, id: "f".repeat(32) });
      assert.equal(wake.length, 1, "Reconnect must be passive");
    }
    const manual = { ...read, purpose: "resume-read", previousTicket: close.ticket,
      expectedPid: close.expectedPid, profile: close.profile };
    if (mode === "stop-only") {
      send("7", ask);
      await tick();
      const ticket = replies.at(-1).shutdownTicket;
      assert.equal(ticket, "7".repeat(32));
      send("8", change);
      await tick();
      assert.equal(replies.at(-1).ok, false);
      assert.deepEqual(calls, []);
      assert.equal(attempts, 1);
      send("9", { ...close, ticket });
      await tick();
      assert.equal(timers.length, 2);
      timers[1]();
      await tick();
      assert.equal(attempts, 2);
    }
    if (mode === "late-ping") {
      send("8", manual);
      await tick();
      assert.equal(replies.at(-1).ok, false);
      assert.equal(replies.at(-1).refusedTicket, undefined);
      assert.equal(attempts, 1);
    }
    if (mode === "refused" || mode === "lost") {
      for (const invalid of [read, { ...manual, previousTicket: "9".repeat(32) },
          { ...manual, profile: "other" }, { ...manual, expectedPid: 43 },
          { ...manual, op: "verify-refusal" }]) {
        send("e", invalid);
        await tick();
        assert.equal(replies.at(-1).ok, false);
        assert.equal(replies.at(-1).refusedTicket, undefined);
      }
      assert.deepEqual(calls, []);
      send("7", change);
      send("8", manual);
      send("9", change);
      await tick();
      assert.deepEqual(replies.slice(-3).map(r => r.ok), [false, true, false]);
      assert.equal(replies.at(-2).ready, true);
      assert.deepEqual(calls, ["ping"]);
      wake[0]();
      assert.equal(starts, 0, "Previous provider callback revived");
      wake[1]();
      assert.equal(starts, 1);
      // Ignore the first successful result as if its reply was lost.
      send("8", manual);
      await tick();
      assert.equal(replies.at(-1).ok, false, "A fresh request ID is required");
      send("f", manual);
      await tick();
      assert.equal(replies.at(-1).refusedTicket, close.ticket);
      assert.equal(replies.at(-1).refused, true);
      assert.equal(attempts, 1);
      send("a", change);
      send("b", close);
      send("c", ask);
      await tick();
      assert.deepEqual(calls, ["ping", "ping", "rename"]);
      assert.deepEqual(replies.slice(-3).map(r => r.ok), [true, false, true]);
      assert.equal(replies.at(-1).shutdownTicket, "c".repeat(32));
      assert.equal(timers.length, 1, "No automatic second quit");
      send("d", { ...close, ticket: replies.at(-1).shutdownTicket });
      await tick();
      assert.equal(timers.length, 2);
      timers[1]();
      await tick();
      assert.equal(attempts, 2);
    }
    if (mode !== "late-confirm") {
      send("e", read);
      await tick();
      assert.equal(replies.at(-1).ok, false, mode);
      lost();
      await tick();
      if (mode === "late-ping") {
        assert.equal(retries.length, 1);
        await retries[0]();
        await tick();
        assert.equal(ports, 1, "Late quit confirmation must prevent reconnect");
      } else assert.equal(retries.length, mode === "lost" ? 1 : 0);
    }
    bridge.onShutdown();
    assert.equal(retained, released);
  }
  context.ChromeUtils.importESModule = imports;
  console.log("THUNDERBIRD ENVIRONMENT PASS: absent headless widgets, retained native validation inputs, managed-profile scope");
})().catch(error => { console.error(error); process.exitCode = 1; });
