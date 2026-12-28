"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

async function main() {
  let listener, rpc;
  const settle = () => new Promise(resolve => setImmediate(resolve));
  const calls = [];
  const records = [{ provider: "eas", accountId: "a1", accountName: "Microsoft test", enabled: true,
      custom: { refreshToken: "NEVER-EXPORT-THIS", password: "NEVER-EXPORT-THIS" } },
    { provider: "eas", accountId: "a2", accountName: "Keep this", enabled: true },
    { provider: "other", accountId: "foreign", accountName: "Other provider" }];
  const code = fs.readFileSync(path.join(__dirname, "../app/account-bridge/tbsync-managed.mjs"), "utf8");
  vm.runInNewContext(code.replace(/^import .*;\r?\n/gm, ""), {
    crypto: require("node:crypto").webcrypto,
    browser: { runtime: { onMessageExternal: { addListener(fn) { listener = fn; } } } },
    accounts: { list: async () => records,
      get: async id => records.find(a => a.accountId === id),
      update: async (id, patch) => Object.assign(records.find(a => a.accountId === id), patch) },
    folders: { listForAccount: async () => [{ folderId: "f1", targetID: "book1", targetType: "contacts", displayName: "Contacts", selected: true,
      custom: { secret: "NEVER-EXPORT-THIS" } }] },
    isProviderConnected: id => id === "eas",
    ui: { broadcast() {}, invokeRpc: async (name, args) => { calls.push({ name, args });
      if (rpc) return rpc(name);
      if(name === "deleteAccount")records.splice(records.findIndex(a=>a.accountId===args.accountId),1);
      return name === "addAccount" ? { accountId: "a1" } : null; } }
  });
  assert.equal(listener({ protocol: 1, op: "status" }, { id: "unrelated@example.invalid" }), undefined);
  assert.equal(listener({ protocol: 1, op: "deleteAccount" }, { id: "magnolie-bridge@magnolie-organizer.org" }), undefined);
  const sender = { id: "magnolie-bridge@magnolie-organizer.org" };
  const status = await listener({ protocol: 1, op: "status" }, sender);
  assert.equal(status.ready, true);
  assert.equal(status.accounts[0].folders[0].target, "book1");
  assert.ok(!JSON.stringify(status).includes("NEVER-EXPORT-THIS"));
  assert.ok(!JSON.stringify(status).includes("custom"));
  await listener({ protocol: 1, op: "login" }, sender);
  await new Promise(resolve => setImmediate(resolve));
  assert.deepEqual(calls.map(call => call.name), ["addAccount", "setAccountEnabled", "setAutoSyncInterval"]);
  assert.equal(calls[0].args.providerId, "eas");
  assert.equal((await listener({ protocol: 1, op: "status" }, sender)).login.pending, false);
  await listener({protocol:1,op:"rename",accountId:"a1",name:"Renamed"},sender);
  assert.equal((await listener({protocol:1,op:"status"},sender)).accounts[0].name,"Renamed");
  await assert.rejects(listener({protocol:1,op:"remove",accountId:"foreign"},sender));
  await assert.rejects(listener({protocol:1,op:"rename",accountId:"a1",name:""},sender));
  await listener({protocol:1,op:"edit",accountId:"a1"},sender);
  await new Promise(resolve=>setImmediate(resolve));
  assert.equal(calls.at(-1).name,"editAccount");
  const send = op => listener({ protocol: 1, op, accountId: "a1" }, sender);
  const cancelled = { code: "E:CANCELLED", message: "NEVER-EXPORT-THIS" };
  const existing = JSON.stringify(records);
  let previous;
  for (const op of ["login", "edit"]) {
    let reject;
    rpc = name => {
      assert.equal(name, op === "login" ? "addAccount" : "editAccount");
      return new Promise((_, fail) => { reject = fail; });
    };
    const receipt = await send(op);
    assert.ok(receipt.attempt && receipt.attempt !== previous);
    previous = receipt.attempt;
    const pending = (await send("status")).login;
    assert.equal(pending.pending, true);
    assert.equal(pending.cancelled, false);
    assert.equal(pending.error, false);
    await assert.rejects(send("login"), /busy/);
    reject(cancelled);
    await settle();
    const done = await send("status");
    assert.equal(done.login.attempt, receipt.attempt);
    assert.equal(done.login.pending, false);
    assert.equal(done.login.cancelled, true);
    assert.equal(done.login.error, false);
    assert.equal(done.accounts[0].enabled, true);
    assert.equal(done.accounts[0].folders[0].selected, true);
    assert.equal(JSON.stringify(records), existing);
    assert.ok(!JSON.stringify(done).includes("NEVER-EXPORT-THIS"));
  }
  for (const stage of ["addAccount", "setAccountEnabled", "setAutoSyncInterval"]) {
    const seen = [];
    rpc = name => {
      seen.push(name);
      if (name === stage) throw stage === "addAccount" ? { code: ["E:CANCELLED"] } : cancelled;
      return { accountId: "a1" };
    };
    await send("login");
    await settle();
    assert.equal(seen.at(-1), stage);
    const failed = (await send("status")).login;
    assert.equal(failed.pending, false);
    assert.equal(failed.error, true);
    assert.equal(failed.cancelled, false);
  }
  rpc = null;
  await send("login");
  await settle();
  const completed = (await send("status")).login;
  assert.equal(completed.cancelled, false);
  assert.equal(completed.error, false);
  await listener({protocol:1,op:"remove",accountId:"a1"},sender);
  const remaining=(await listener({protocol:1,op:"status"},sender)).accounts;
  assert.equal(remaining.length,1);assert.equal(remaining[0].id,"a2");
  console.log("Managed account adapter: caller scope, provider-owned sign-in and credential-free status passed.");
}
main().catch(error => { console.error(error); process.exitCode = 1; });
