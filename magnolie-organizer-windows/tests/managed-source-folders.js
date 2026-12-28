"use strict";
const assert = require("node:assert/strict"), fs = require("node:fs"), path = require("node:path"), vm = require("node:vm");
const { webcrypto } = require("node:crypto");
const { AsyncLocalStorage } = require("node:async_hooks");
const queueOwner = new AsyncLocalStorage();
const sender = { id: "magnolie-bridge@magnolie-organizer.org" };
const session = "abcdef01-2345-4678-89ab-cdef01234567";
const replacement = "01234567-89ab-4cde-b012-3456789abcde";
function boot() {
  const account = { provider: "eas", accountId: "a1", enabled: true, accountName: "Synthetic account", custom: {
    user: "synthetic@example.invalid", server: "https://outlook.office365.com/Microsoft-Server-ActiveSync", servertype: "office365",
    refreshToken: "NEVER-EXPORT-TOKEN", password: "NEVER-EXPORT-PASSWORD" } };
  const folder = { accountId: "a1", sessionId: session, readOnly: false, downloadOnly: false,
    folderId: "f1", targetType: "contacts", displayName: "Contacts", selected: false, targetID: null,
    custom: { serverID: "native-server-folder", secret: "NEVER-EXPORT-FOLDER-SECRET" } };
  const state = { account, folder, rows: [folder], connected: true, now: 1000, calls: [], beforeApply: null, beforeAccountRead: null };
  state.wall = 1000000000;
  state.performance = { now: () => state.now };
  let tail = Promise.resolve();
  state.enqueue = task => {
    // A concurrent Inspect may own the queue while another request hashes.
    // Enter the context only for the queued task, never for its caller.
    const result = tail.then(() => queueOwner.run(state, task));
    tail = result.catch(() => {});
    return result;
  };
  let listener;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../app/account-bridge/tbsync-managed.mjs"), "utf8").replace(/^import .*;\r?\n/gm, ""), {
    serialize(read) {
      state.onPassQueued?.();
      return state.enqueue(async () => {
        assert.ok(!state.locked);
        state.locked = true;
        state.passes = (state.passes || 0) + 1;
        try { return await read(); } finally { state.locked = false; }
      });
    },
    crypto: {
      randomUUID: () => webcrypto.randomUUID(),
      subtle: { digest(...args) {
        assert.ok(queueOwner.getStore() !== state, "Digest inside storage queue");
        const pending = webcrypto.subtle.digest(...args);
        const wait = state.onDigest?.();
        return wait ? Promise.all([pending, wait]).then(([digest]) => digest) : pending;
      } }
    }, TextEncoder, Date: { now: () => state.wall },
    get performance() { return state.performance; },
    browser: { runtime: { onMessageExternal: { addListener(fn) { listener = fn; } } } },
    accounts: { get: async id => { if (state.beforeAccountRead) await state.beforeAccountRead(); return state.returnedAccount ?? (state.account?.accountId === id ? state.account : state.extra?.find(a => a.accountId === id)); },
      update: async (id, patch) => {
        assert.equal(id, state.account.accountId);
        state.calls.push({ op: "update", args: { ...patch } });
        if (state.onMutation) await state.onMutation("update");
        Object.assign(state.account, patch);
      },
      list: async () => state.account ? [state.account, ...(state.extra || [])] : [] },
    folders: { listForAccount: async id => {
      if (state.beforeFolderRead) await state.beforeFolderRead();
      return id === "a1" ? state.rows : id === "a2" ? state.secondRows || [] : [];
    } },
    isProviderConnected: id => id === "eas" && state.connected,
    ui: { broadcast() {}, invokeRpc: (op, args) => {
      assert.ok(queueOwner.getStore() !== state, "RPC inside storage queue");
      state.calls.push({ op, args: JSON.parse(JSON.stringify(args)) });
      if (state.onMutation && ["deleteAccount", "editAccount", "addAccount"].includes(op))
        return state.onMutation(op);
      return (async () => {
        if (state.beforeApply) await state.beforeApply();
        assert.equal(op, "setFolderSelected"); assert.equal(args.selected, true);
        state.folder.selected = true; state.folder.targetID = "native-target";
      })();
    } }
  });
  state.call = (op, extra = {}, caller = sender) => listener({ protocol: 1, op, accountId: "a1", folderId: "f1", ...extra }, caller);
  state.list = () => listener({ protocol: 1, op: "source-folder-list" }, sender);
  state.prepare = () => state.call("source-folder-prepare");
  state.apply = prepared => state.call("source-folder-enable", { token: prepared.token, revision: prepared.revision });
  return state;
}
function publicFields(reply, ...extra) {
  assert.deepEqual(Object.keys(reply).sort(), ["protocol", "version", "account_id", "folder_id", "kind",
    "source_identity", "revision", "selected", "target_id", "provider_sync_confirmed", ...extra].sort());
  assert.equal(reply.provider_sync_confirmed, false);
  assert.ok(!JSON.stringify(reply).includes(session));
}
async function bindingEvidence() {
  const b = boot(), inspected = await b.call("source-folder-inspect"), prepared = await b.prepare();
  const digest = value => require("node:crypto").createHash("sha256").update(JSON.stringify(value)).digest("hex");
  const identity = digest(["eas", "a1", "office365", b.account.custom.server, b.account.custom.user,
    "f1", "contacts", "native-server-folder"]);
  assert.equal(inspected.source_identity, identity);
  assert.equal(prepared.revision, digest([identity, false, null, session, false, false]));
  publicFields(inspected, "state"); publicFields(prepared, "state", "token");
  publicFields((await b.list()).folders[0], "name");
  const saved = await b.apply(prepared);
  publicFields(saved, "state");
  assert.equal(saved.revision, digest([identity, true, "native-target", session, false, false]));
  for (const [key, values] of [
    ["accountId", [undefined, "A1", "a1 "]],
    ["sessionId", [undefined, null, 1, session.toUpperCase(), session + "\n", session.slice(1),
      session.replace("-4", "-5"), session.replace("-8", "-7")]],
    ...["selected", "readOnly", "downloadOnly"].map(key => [key, [undefined, null, 0, "false"]])
  ]) {
    for (const value of values) {
      const bad = boot(), ticket = await bad.prepare();
      if (value === undefined) delete bad.folder[key]; else bad.folder[key] = value;
      await assert.rejects(bad.prepare()); await assert.rejects(bad.list());
      await assert.rejects(bad.call("source-folder-inspect"));
      await assert.rejects(bad.apply(ticket)); assert.equal(bad.calls.length, 0);
      const late = boot(), pending = await late.prepare();
      late.beforeAccountRead = () => {
        if (late.calls.length) late.folder[key] = value;
      };
      await assert.rejects(late.apply(pending)); assert.equal(late.calls.length, 1);
    }
  }
  const wrong = boot();
  wrong.beforeAccountRead = () => { wrong.returnedAccount = { ...wrong.account, accountId: "A1" }; };
  await assert.rejects(wrong.prepare()); assert.equal(wrong.calls.length, 0);
}
async function bindingChanges() {
  for (const patch of [{ sessionId: replacement }, { readOnly: true }, { downloadOnly: true }]) {
    for (const selected of [false, true]) {
      const b = boot();
      if (selected) Object.assign(b.folder, { selected, targetID: "native-target" });
      const ticket = await b.prepare();
      // Disconnection and reattachment can restore both selection and target.
      Object.assign(b.folder, patch);
      const observed = await b.call("source-folder-inspect");
      assert.equal(observed.source_identity, ticket.source_identity);
      assert.notEqual(observed.revision, ticket.revision);
      assert.equal(observed.revision, require("node:crypto").createHash("sha256").update(JSON.stringify([
        ticket.source_identity, selected, b.folder.targetID, b.folder.sessionId, b.folder.readOnly, b.folder.downloadOnly
      ])).digest("hex"));
      await assert.rejects(b.apply(ticket), /source_folder_preparation_changed/);
      assert.equal(b.calls.length, 0);

      const late = boot();
      if (selected) Object.assign(late.folder, { selected, targetID: "native-target" });
      const pending = await late.prepare();
      let reads = 0;
      if (selected) late.beforeAccountRead = () => { if (++reads === 3) Object.assign(late.folder, patch); /* First readback after two preflight reads. */ };
      else late.beforeApply = () => Object.assign(late.folder, patch);
      await assert.rejects(late.apply(pending), /source_folder_setup_unconfirmed/);
      await assert.rejects(late.apply(pending), /source_folder_preparation_changed/);
      assert.equal(late.calls.length, selected ? 0 : 1);
      assert.equal(late.folder.selected, true);
      assert.equal((await late.call("source-folder-inspect")).provider_sync_confirmed, false);
    }
  }
}
async function catalogChanges() {
  for (const targetType of ["tasks", "calendars"]) {
    const b = boot();
    b.rows.push({ ...b.folder, targetType });
    await assert.rejects(b.list(), /source_folder_unavailable/);
  }
  for (const change of [
    b => { b.folder.displayName = "Renamed"; },
    b => { b.folder.sessionId = replacement; },
    b => { b.account.custom.user = "changed@example.invalid"; },
    b => { b.account.enabled = false; },
    b => { b.extra.push({ ...b.account, accountId: "empty" }); }
  ]) {
    const b = boot();
    b.extra = [{ ...b.account, accountId: "a2", custom: { ...b.account.custom } }];
    b.secondRows = [{ ...b.folder, accountId: "a2", targetType: "calendars", displayName: "Calendar" }];
    let hashes = 0;
    b.onDigest = () => { if (++hashes === 4) change(b); };
    await assert.rejects(b.list(), /source_folder_unavailable/);
    assert.equal(hashes, 4);
    assert.equal(b.passes, 2);
    b.onDigest = null;
    const next = await b.list();
    assert.equal(next.complete, true);
    assert.equal(next.folders.length, b.account.enabled ? 2 : 1);
    assert.equal(next.folders.at(-1).kind, "calendars");
    if (b.account.enabled) assert.equal(next.folders[0].name, b.folder.displayName);
    assert.equal(b.calls.length, 0);
  }
  for (const change of [
    b => { b.extra.pop(); },
    b => { b.extra[0].custom.server = "changed.invalid"; },
    b => { b.secondRows = [{ ...b.folder, accountId: "a2" }]; }
  ]) {
    const b = boot();
    b.extra = [{ ...b.account, accountId: "a2", custom: { ...b.account.custom } }];
    let hashes = 0;
    b.onDigest = () => { if (++hashes === 2) change(b); };
    await assert.rejects(b.list(), /source_folder_unavailable/);
  }
  const stable = boot();
  stable.extra = [];
  stable.onDigest = () => {
    stable.folder.lastSyncTime = stable.account.lastSyncTime = 5000;
    stable.extra = [{ provider: "other", enabled: true, accountId: "foreign" }];
  };
  assert.equal((await stable.list()).folders.length, 1);
  for (const change of [
    b => { b.folder.sessionId = replacement; },
    b => { b.folder.displayName = "Renamed"; },
    b => { b.folder.custom.serverID = "another"; },
    b => { b.folder.downloadOnly = true; },
    b => { b.account.custom.user = "other@example.invalid"; },
    b => { b.rows[0] = { ...b.folder, sessionId: replacement, displayName: "Other" }; }
  ]) {
    const b = boot();
    b.beforeAccountRead = () => change(b);
    await assert.rejects(b.list()); assert.equal(b.calls.length, 0);
  }
}
async function success(kind) {
  const b = boot(); b.folder.targetType = kind;
  const before = await b.call("source-folder-inspect");
  assert.equal(before.state, "current"); assert.equal(before.selected, false); assert.equal(before.target_id, null);
  assert.ok(!JSON.stringify(before).includes("NEVER-EXPORT"));
  assert.ok(!JSON.stringify(before).includes("synthetic@example.invalid"));
  assert.ok(!JSON.stringify(before).includes("office365.com"));
  const prepared = await b.prepare(); assert.match(prepared.source_identity, /^[a-f0-9]{64}$/);
  assert.match(prepared.revision, /^[a-f0-9]{64}$/); assert.equal(b.calls.length, 0);
  // Labels, sync timestamps and refreshed credentials are not source identity.
  b.account.accountName = "Changed label"; b.account.lastSyncTime = 2000;
  b.account.custom.refreshToken = "ANOTHER-SECRET";
  const saved = await b.apply(prepared);
  assert.equal(saved.state, "selected"); assert.equal(saved.selected, true); assert.equal(saved.target_id, "native-target");
  assert.equal(saved.provider_sync_confirmed, false, "Folder materialization was misrepresented as remote data synchronization");
  assert.equal(saved.source_identity, before.source_identity); assert.notEqual(saved.revision, before.revision);
  assert.equal(b.calls.length, 1); await assert.rejects(b.apply(prepared));
  const retry = await b.prepare(); await b.apply(retry);
  assert.equal(b.calls.length, 1, "An already selected target was recreated");
}
async function invalid(mode) {
  const b = boot(), prepared = await b.prepare();
  if (mode === "user") b.account.custom.user = "another@example.invalid";
  if (mode === "server") b.account.custom.server = "https://another.example.invalid/EAS";
  if (mode === "provider") b.account.provider = "foreign";
  if (mode === "account") b.account = null;
  if (mode === "disabled") b.account.enabled = false;
  if (mode === "error") b.account.error = true;
  if (mode === "offline") b.connected = false;
  if (mode === "kind") b.folder.targetType = "tasks";
  if (mode === "server-folder") b.folder.custom.serverID = "replacement-folder";
  if (mode === "missing") b.rows = [];
  if (mode === "ambiguous") b.rows.push({ ...b.folder });
  if (mode === "target") b.folder.targetID = "other-target";
  if (mode === "selection") b.folder.selected = true;
  if (mode === "expired") b.now += 25000;
  if (mode === "revision") prepared.revision = "f".repeat(64);
  await assert.rejects(b.apply(prepared)); assert.equal(b.calls.length, 0, mode);
  // A failed authorization cannot leave a replayable write ticket.
  await assert.rejects(b.apply(prepared));
}
async function recovery() {
  const b = boot(), prepared = await b.prepare();
  b.beforeApply = async () => { b.folder.selected = true; b.folder.targetID = "native-target"; throw new Error("lost-result"); };
  await assert.rejects(b.apply(prepared)); assert.equal(b.calls.length, 1);
  await assert.rejects(b.apply(prepared));
  const clock = b.performance;
  b.performance = undefined;
  const observed = await b.call("source-folder-inspect"); assert.equal(observed.selected, true);
  b.performance = clock;
  assert.equal(observed.source_identity, prepared.source_identity); assert.equal(observed.provider_sync_confirmed, false);
  b.beforeApply = null; await b.apply(await b.prepare()); assert.equal(b.calls.length, 1);
}
async function boundedAndScoped() {
  const b = boot();
  assert.equal(b.call("source-folder-prepare", {}, { id: "foreign@example.invalid" }), undefined);
  for (const extra of [{ accountId: "" }, { folderId: "f\u0000" }, { selected: false }, { password: "forbidden" }])
    await assert.rejects(b.call("source-folder-prepare", extra));
  for (let n = 0; n < 16; n++) await b.prepare();
  await assert.rejects(b.prepare()); b.now += 25001; await b.prepare();
  assert.equal(b.calls.length, 0);
  const bad = boot(); delete bad.account.custom.user; await assert.rejects(bad.prepare());
  const calendar = boot(); calendar.folder.targetType = "tasks"; await assert.rejects(calendar.prepare());
}
async function ticketLifetime() {
  for (const jump of [-86400000, 86400000]) {
    const b = boot();
    b.beforeAccountRead = () => { b.now += 30000; };
    const ticket = await b.prepare(); // Time spent preparing is not ticket age.
    b.beforeAccountRead = null;
    b.wall += jump;
    b.now += 24999.75;
    b.beforeApply = () => { b.now += 25000; b.performance = undefined; };
    assert.equal((await b.apply(ticket)).selected, true, "Already admitted operation must finish");
    assert.equal(b.calls.length, 1);
  }
  for (const atEntry of [true, false]) {
    const b = boot(), ticket = await b.prepare();
    let reads = 0;
    b.wall -= 86400000;
    b.now += atEntry ? 25000 : 24999;
    b.beforeAccountRead = () => { reads++; b.now++; };
    await assert.rejects(b.apply(ticket), /source_folder_preparation_changed/);
    assert.equal(reads, atEntry ? 0 : 1);
    assert.equal(b.calls.length, 0);
    await assert.rejects(b.apply(ticket), /source_folder_preparation_changed/);
  }
}
async function clockFailures() {
  for (const broken of [undefined, {}, { now() { throw new Error("clock"); } },
    ...[NaN, Infinity, -Infinity, -1, "1000", null].map(value => ({ now: () => value }))]) {
    const b = boot(), clock = b.performance, first = await b.prepare(), other = await b.prepare();
    b.performance = broken;
    await assert.rejects(b.apply(first), /source_folder_preparation_changed/);
    await assert.rejects(b.prepare(), /source_folder_preparation_changed/);
    assert.equal((await b.call("source-folder-inspect")).state, "current");
    b.performance = clock;
    await assert.rejects(b.apply(other), /source_folder_preparation_changed/);
    assert.equal(b.calls.length, 0);
    assert.equal((await b.apply(await b.prepare())).selected, true);
  }
  for (const value of [NaN, 999]) {
    const b = boot();
    b.beforeAccountRead = () => { b.now = value; };
    await assert.rejects(b.prepare(), /source_folder_preparation_changed/);
    b.now = 1000;
    b.beforeAccountRead = null;
    const ticket = await b.prepare();
    b.beforeAccountRead = () => { b.now = value; };
    await assert.rejects(b.apply(ticket), /source_folder_preparation_changed/);
    assert.equal(b.calls.length, 0);
  }
}
async function concurrentClockFailure() {
  for (const hook of ["beforeAccountRead", "onDigest"]) for (const value of [NaN, 1500]) {
    const b = boot(), first = await b.prepare(), other = await b.prepare(), gate = pause();
    b.now = 2000;
    b[hook] = () => {
      assert.equal(queueOwner.getStore() === b, hook === "beforeAccountRead", hook);
      return gate.hold();
    };
    const pending = b.apply(first);
    await gate.reached();
    b[hook] = null;
    // Even a regression above the issue time breaks continuity. Restore
    // normal readings before preflight resumes, with first outside the map.
    b.now = value;
    // Inspect checks the clock on entry. Only its storage pass queues
    // behind a paused read; a digest must not hold that queue.
    const inspection = b.call("source-folder-inspect");
    if (hook === "onDigest") await inspection;
    b.now = 2100;
    gate.release();
    const [current] = await Promise.all([inspection, assert.rejects(pending, /source_folder_preparation_changed/)]);
    assert.equal(current.state, "current");
    for (const ticket of [first, other])
      await assert.rejects(b.apply(ticket), /source_folder_preparation_changed/);
    assert.equal(b.calls.length, 0);
    assert.equal((await b.apply(await b.prepare())).selected, true);
  }
}
async function digestChanges() {
  for (const phase of ["preflight", "readback"]) {
    const readback = phase === "readback";
    for (const step of [1, 2]) {
      for (const change of [
        b => { b.connected = false; },
        b => { b.returnedAccount = { ...b.account, accountId: "A1" }; },
        b => { b.account = { ...b.account, custom: { ...b.account.custom, user: "other@example.invalid" } }; },
        b => { b.rows = [{ ...b.folder, accountId: "A1" }]; },
        b => { b.rows = [{ ...b.folder, sessionId: replacement }]; },
        b => { b.folder.readOnly = true; },
        b => { b.folder.downloadOnly = true; },
        b => { b.folder.custom.serverID = "different"; },
        b => { b.rows = [{ ...b.folder, selected: true, targetID: "different" }]; }
      ]) {
        const b = boot(), ticket = await b.prepare();
        let hashes = 0;
        b.onDigest = () => { if (++hashes === (readback ? 2 : 0) + step) change(b); };
        await assert.rejects(b.apply(ticket), /source_folder_unavailable/);
        assert.equal(hashes, readback ? 4 : 2);
        assert.equal(b.calls.length, readback ? 1 : 0);
        await assert.rejects(b.apply(ticket), /source_folder_preparation_changed/);
      }
    }
  }
  for (const change of [
    b => { b.folder.displayName = "Renamed"; },
    b => { b.rows = [...b.rows, { ...b.folder, folderId: "f2" }]; }
  ]) {
    const b = boot();
    let hashes = 0;
    b.onDigest = () => { if (++hashes === 2) change(b); };
    await assert.rejects(b.list(), /source_folder_unavailable/);
    assert.equal(hashes, 2);
  }
  const b = boot(), ticket = await b.prepare();
  let reads = 0;
  b.beforeAccountRead = () => { if (++reads === 2) b.now += 25000; };
  await assert.rejects(b.apply(ticket), /source_folder_preparation_changed/);
  assert.equal(reads, 2);
  assert.equal(b.calls.length, 0);
}
async function queuedAccountChanges() {
  for (const phase of ["inspect", "prepare", "enable", "after"]) {
    const b = boot(), apply = phase === "enable" || phase === "after";
    const ticket = apply ? await b.prepare() : null, gate = pause();
    const last = phase === "after" ? 4 : 2;
    let hashes = 0, writer, written = false;
    b.onDigest = () => {
      if (++hashes !== last) return;
      // Submit before digest return. Hold the write until the next pass
      // queues behind it, or until a split reader has copied the old owner.
      writer = b.enqueue(async () => {
        await gate.hold();
        b.account = { ...b.account, custom: { ...b.account.custom, user: "changed@example.invalid" } };
        written = true;
      });
      b.onPassQueued = gate.release;
      b.beforeFolderRead = () => {
        if (!b.locked) { gate.release(); return writer; }
      };
    };
    const request = apply ? b.apply(ticket) : b.call("source-folder-" + phase);
    const result = await request.then(() => "confirmed", error => error.message);
    assert.equal(written, true, phase);
    assert.equal(b.calls.length, phase === "after" ? 1 : 0, phase);
    assert.equal(result, "source_folder_unavailable", phase);
    assert.equal(hashes, last, phase);
    assert.equal(b.passes, last + (apply ? 2 : 0), phase);
    if (apply) await assert.rejects(b.apply(ticket), /source_folder_preparation_changed/);
  }
}
async function lateFailures() {
  const expired = boot(), ticket = await expired.prepare();
  expired.beforeAccountRead = async () => { expired.now += 25001; };
  await assert.rejects(expired.apply(ticket)); assert.equal(expired.calls.length, 0, "Ticket expired during preflight but still mutated the provider");
  const rebound = boot(), prepared = await rebound.prepare();
  rebound.beforeApply = async () => { rebound.account.custom.user = "rebound@example.invalid"; };
  await assert.rejects(rebound.apply(prepared)); assert.equal(rebound.calls.length, 1);
  assert.equal(rebound.folder.selected, true, "An uncertain setup was blindly rolled back");
  await assert.rejects(rebound.apply(prepared));
}
async function discovery() {
  const b = boot();
  const list = () => b.call("source-folder-list", { accountId: undefined, folderId: undefined });
  // List requests deliberately have no account/folder fields, even undefined.
  await assert.rejects(list());
  const code = fs.readFileSync(path.join(__dirname, "../app/account-bridge/tbsync-managed.mjs"), "utf8");
  let handler;
  vm.runInNewContext(code.replace(/^import .*;\r?\n/gm, ""), {
    serialize: read => read(), crypto: webcrypto, TextEncoder, Date, performance: b.performance,
    browser: { runtime: { onMessageExternal: { addListener(fn) { handler = fn; } } } },
    accounts: { list: async () => [b.account, { provider: "other", accountId: "foreign", enabled: true }], get: async () => b.account },
    folders: { listForAccount: async () => b.rows }, isProviderConnected: () => b.connected, ui: {}
  });
  b.rows.push({ accountId: "a1", folderId: "unsupported-task", targetType: "tasks", displayName: "Tasks" });
  const result = await handler({ protocol: 1, op: "source-folder-list" }, sender);
  assert.equal(result.complete, true); assert.equal(result.folders.length, 1); assert.equal(result.folders[0].name, "Contacts");
  assert.equal(result.folders[0].selected, false); assert.equal(result.folders[0].provider_sync_confirmed, false);
  assert.ok(!JSON.stringify(result).includes("NEVER-EXPORT"));
  b.account.error = true; await assert.rejects(handler({ protocol: 1, op: "source-folder-list" }, sender));
}
async function nativeRouting() {
  const replies = [], calls = [];
  const first = "11111111-1111-4111-8111-111111111111", second = "22222222-2222-4222-8222-222222222222";
  let listener, profile = first, changed = false, wrongAccount = false, incomplete = false;
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, "../app/thunderbird/background.js"), "utf8"), {
    setTimeout: () => 0, clearTimeout() {},
    browser: { magnolie: { async request(message) {
      if (message.op === "environment") return { managed: true, profile: "owned-test-profile" };
      if (message.op === "managed-source-scope") return { profile_id: profile };
      throw new Error("Unexpected native operation");
    } }, runtime: {
      connectNative: () => ({ onMessage: { addListener(fn) { listener = fn; } }, onDisconnect: { addListener() {} },
        postMessage(value) { replies.push(value); }, disconnect() { throw new Error("Unexpected disconnect"); } }),
      async sendMessage(id, message) {
        assert.equal(id, "tbsync@jobisoft.de"); calls.push(JSON.parse(JSON.stringify(message)));
        if (changed) profile = second;
        return message.op === "source-folder-list" ? { protocol: 1, version: 1, complete: !incomplete, folders: [] } :
          { protocol: 1, version: 1, account_id: wrongAccount ? "other" : message.accountId, folder_id: message.folderId, state: "current" };
      }
    } }
  });
  const tick = () => new Promise(resolve => setImmediate(resolve)); await tick();
  const request = async (op, extra = {}) => { listener({ version: 1, id: "a".repeat(32), op, ...extra }); await tick(); return replies.at(-1); };
  assert.equal((await request("eas-source-list")).profile_id, first);
  assert.equal(calls[0].op, "source-folder-list"); assert.equal(Object.keys(calls[0]).length, 2);
  assert.equal((await request("eas-source-inspect", { account_id: "a1", folder_id: "f1" })).ok, true);
  assert.equal(calls.at(-1).accountId, "a1"); assert.equal(calls.at(-1).folderId, "f1");
  const count = calls.length;
  for (const extra of [{ version: 2 }, { id: "bad" }, { password: "forbidden" }]) assert.equal((await request("eas-source-list", extra)).ok, false);
  assert.equal(calls.length, count);
  incomplete = true; assert.equal((await request("eas-source-list")).ok, false); incomplete = false;
  wrongAccount = true; assert.equal((await request("eas-source-inspect", { account_id: "a1", folder_id: "f1" })).ok, false); wrongAccount = false;
  changed = true; assert.equal((await request("eas-source-list")).ok, false, "Profile rebinding was accepted across provider dispatch");
}
// The first caller owns the operation until explicitly released. A competing
// call must reject now, never sit in a queue until the owner completes.
const nextTurn = () => new Promise(resolve => setImmediate(resolve));
function pause() {
  let release, entered = false;
  const wait = new Promise(resolve => { release = resolve; });
  return {
    hold() { entered = true; return wait; },
    async reached() { await nextTurn(); assert.ok(entered, "Expected provider call did not start"); },
    release
  };
}
async function refused(request, reason) {
  await Promise.race([assert.rejects(request, reason), nextTurn().then(() => {
    throw new Error("Busy request was deferred");
  })]);
}
async function rejectAccounts(b) {
  for (const op of ["rename", "remove", "edit", "login"])
    await refused(b.call(op, { name: "Blocked" }), /busy/);
}
async function accountFirst(op, expected) {
  const b = boot(), duringRead = await b.prepare(), duringWrite = await b.prepare();
  const read = pause(), write = pause();
  let reads = 0;
  b.beforeAccountRead = () => { if (++reads === 1) return read.hold(); };
  b.onMutation = async name => {
    assert.equal(name, expected);
    await write.hold();
    if (name === "deleteAccount") b.account = null;
  };
  const mutation = b.call(op, { name: "Renamed" });
  await read.reached();
  await refused(b.apply(duringRead), /source_folder_busy/);
  await refused(b.prepare(), /source_folder_busy/);
  await rejectAccounts(b);
  assert.equal(reads, 1); assert.equal(b.calls.length, 0);
  read.release();
  await write.reached();
  if (op === "edit") {
    assert.equal((await mutation).ok, true);
    assert.equal((await b.call("status")).login.pending, true);
  }
  await refused(b.apply(duringWrite), /source_folder_busy/);
  await rejectAccounts(b);
  assert.equal(reads, 1);
  assert.deepEqual(b.calls.map(call => call.op), [expected]);
  write.release();
  assert.equal((await mutation).ok, true);
  await nextTurn();
  assert.equal((await b.call("status")).login.pending, false);
  if (op === "rename") assert.equal(b.account.accountName, "Renamed");
  if (op === "remove") assert.equal(b.account, null);
  for (const ticket of [duringRead, duringWrite])
    await assert.rejects(b.apply(ticket), /source_folder_preparation_changed/);
  assert.equal(reads, 1, "A rejected ticket reached preflight again");
  assert.deepEqual(b.calls.map(call => call.op), [expected]);
  if (op === "remove") await assert.rejects(b.call("rename", { name: "Gone" }), /unknown account/);
  else assert.equal((await b.apply(await b.prepare())).selected, true);
}
async function sourceFirst() {
  const b = boot(), first = await b.prepare(), other = await b.prepare();
  const read = pause(), write = pause();
  let reads = 0, entered;
  const applying = new Promise(resolve => { entered = resolve; });
  b.beforeAccountRead = () => { if (++reads === 1) return read.hold(); };
  b.beforeApply = async () => { entered(); await write.hold(); throw new Error("provider-failed"); };
  const attempt = b.apply(first);
  await read.reached();
  await rejectAccounts(b);
  await refused(b.apply(other), /source_folder_busy/);
  assert.equal(reads, 1);
  read.release(); await applying;
  await rejectAccounts(b);
  assert.equal((await b.call("source-folder-inspect")).state, "current");
  write.release();
  await assert.rejects(attempt, /provider-failed/);
  // Unchanged identity and selection: only consumption can prevent replay.
  b.beforeApply = null;
  for (const ticket of [first, other]) await assert.rejects(b.apply(ticket), /source_folder_preparation_changed/);
  assert.equal((await b.call("rename", { name: "After failure" })).ok, true);
  assert.deepEqual(b.calls.map(call => call.op), ["setFolderSelected", "update"]);
}
async function accountFailures() {
  for (const op of ["rename", "remove", "edit"]) {
    const b = boot();
    b.beforeAccountRead = async () => { throw new Error("lookup-failed"); };
    await assert.rejects(b.call(op, { name: "Attempt" }), /lookup-failed/);
    b.beforeAccountRead = null;
    b.onMutation = async () => { throw new Error("mutation-failed"); };
    const result = b.call(op, { name: "Attempt" });
    if (op === "edit") {
      assert.equal((await result).ok, true);
      await nextTurn();
      const { login } = await b.call("status");
      assert.equal(login.pending, false); assert.equal(login.error, true);
    } else await assert.rejects(result, /mutation-failed/);
    assert.equal((await b.apply(await b.prepare())).selected, true);
  }
  for (const op of ["edit", "login"]) {
    const b = boot();
    b.onMutation = () => { throw new Error("rpc-start-failed"); };
    await assert.rejects(b.call(op), /rpc-start-failed/);
    assert.equal((await b.call("status")).login.pending, false);
    assert.equal((await b.apply(await b.prepare())).selected, true);
  }
}
async function rejectedTickets() {
  const b = boot(), malformed = await b.prepare(), pending = await b.prepare();
  await assert.rejects(b.call("source-folder-enable", { token: malformed.token, revision: malformed.revision,
    extra: true }), /invalid_source_folder_request/);
  await assert.rejects(b.apply(malformed), /source_folder_preparation_changed/);
  const popup = pause();
  b.onMutation = name => { assert.equal(name, "addAccount"); return popup.hold(); };
  assert.equal((await b.call("login")).opened, true);
  await popup.reached();
  await refused(b.apply(pending), /source_folder_busy/);
  await rejectAccounts(b);
  popup.release(); await nextTurn();
  await assert.rejects(b.apply(pending), /source_folder_preparation_changed/);
  assert.deepEqual(b.calls.map(call => call.op), ["addAccount"]);
  assert.equal((await b.apply(await b.prepare())).selected, true);
}
async function busy() {
  const b = boot(); let release, started;
  const waiting = new Promise(resolve => { release = resolve; }), entered = new Promise(resolve => { started = resolve; });
  b.beforeApply = async () => { started(); await waiting; };
  const p = await b.prepare(), apply = b.apply(p); await entered;
  await assert.rejects(b.prepare());
  await assert.rejects(b.call("remove"));
  await assert.rejects(b.call("login"));
  const observed = await b.call("source-folder-inspect"); assert.equal(observed.state, "current");
  release(); await apply; assert.equal(b.calls.length, 1);
}
// An unresolved Promise alone does not keep Node's event loop alive.
function unfinishedSuite(code) {
  if (code === 0) {
    console.error("Managed source folder tests exited with a pending operation");
    process.exitCode = 1;
  }
}
process.once("exit", unfinishedSuite);
(async () => {
  await bindingEvidence(); await bindingChanges(); await catalogChanges();
  await queuedAccountChanges();
  await ticketLifetime(); await clockFailures(); await concurrentClockFailure();
  for (const kind of ["contacts", "calendars"]) await success(kind);
  for (const mode of ["user", "server", "provider", "account", "disabled", "error", "offline", "kind", "server-folder", "missing", "ambiguous", "target", "selection", "expired", "revision"])
    await invalid(mode);
  await recovery(); await boundedAndScoped(); await digestChanges(); await lateFailures(); await discovery(); await nativeRouting(); await busy();
  for (const [op, expected] of [["rename", "update"], ["remove", "deleteAccount"], ["edit", "editAccount"]])
    await accountFirst(op, expected);
  await sourceFirst(); await accountFailures(); await rejectedTickets();
  console.log("PASS managed source folders: scoped prepare/enable/inspect, native identity, one-use/TTL, lost-result recovery, no target recreation and no false provider-sync receipt");
})().then(() => process.off("exit", unfinishedSuite))
  .catch(error => { console.error(error); process.exitCode = 1; });
