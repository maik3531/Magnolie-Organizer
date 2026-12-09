"use strict";
// Controlled JavaScript host test of the actual privileged API and background
// native-message dispatcher. No Thunderbird binary, account or filesystem.
async function run(apiSource, backgroundSource) {
  const ids = ["tbsync@jobisoft.de", "eas4tbsync@jobisoft.de", "magnolie-bridge@magnolie-organizer.org"];
  const versions = ["5.3.8.4", "5.3.11.2", "1.2.6"];
  const message = { version: 1, id: "a".repeat(32), op: "managed-components" };
  const results = [];
  function check(condition, reason) { if (!condition) throw new Error(reason); }
  function same(a, b) { return JSON.stringify(a) === JSON.stringify(b); }
  async function reject(fn) { let failed = false; try { await fn(); } catch (_) { failed = true; } check(failed, "accepted invalid request"); }
  function host() {
    const addons = new Map(ids.map((id, i) => [id, { id, version: versions[i], isActive: true, secret: "not projected" }]));
    addons.set("other@example.invalid", { id: "other@example.invalid", version: "1.0", isActive: true });
    const h = { addons, managed: true, queries: [], writes: 0, imports: [], hook: null, providerCalls: [] };
    const manager = { isReady: true, async getAddonByID(id) { h.queries.push(id); if (h.hook) h.hook(id); return addons.get(id) || null; } };
    h.manager = manager;
    const services = { prefs: { getBoolPref: () => h.managed, getStringPref: () => "11111111-1111-4111-8111-111111111111",
      setStringPref() { h.writes++; }, savePrefFile() { h.writes++; } },
      appinfo: { processID: 42, version: "158.0.1", appBuildID: "20261205010203" },
      env: { get: () => "" }, startup: { enterLastWindowClosingSurvivalArea() {}, exitLastWindowClosingSurvivalArea() {} },
      wm: { getEnumerator: () => [] } };
    const path = { profileDir: "owned-test-profile" };
    h.services = services; h.path = path;
    const modules = { "ExtensionCommon.sys.mjs": { ExtensionCommon: { ExtensionAPI: class {} } },
      "XPCOMUtils.sys.mjs": { XPCOMUtils: { defineLazyGlobalGetters() {} } },
      "MailServices.sys.mjs": { MailServices: { ab: { directories: [] } } },
      "CardDAVDirectory.sys.mjs": { CardDAVDirectory: {} },
      "calUtils.sys.mjs": { cal: { manager: { getCalendars: () => [] } } },
      "CalDavRequest.sys.mjs": { CalDavGenericRequest: class {} },
      "ExtensionParent.sys.mjs": { ExtensionParent: { GlobalManager: { getExtension: () => undefined } } },
      "AddonManager.sys.mjs": { AddonManager: manager } };
    const chrome = { importESModule(uri) { const name = uri.split("/").pop(); h.imports.push(name);
      if (!modules[name]) throw new Error("unexpected import " + name); return modules[name]; } };
    class UnexpectedGlobal { constructor() { throw new Error("unexpected URL or data access"); } }
    const Extension = new Function("ChromeUtils", "Services", "PathUtils", "Ci", "URL", "TextEncoder",
      apiSource + "\nreturn magnolie;")(chrome, services, path, {}, UnexpectedGlobal, UnexpectedGlobal);
    h.request = new Extension().getAPI().magnolie.request;
    return h;
  }
  async function test(name, fn) {
    try { await fn(); results.push({ name, pass: true }); } catch (e) { results.push({ name, pass: false, detail: String(e.message || e) }); }
  }
  await test("all three active, exact identities and no other add-ons or private fields", async () => {
    const h = host(), v = await h.request(message);
    check(v.component_schema === 1 && v.all_active === true, "not confirmed");
    check(v.pid === 42 && v.profile === "owned-test-profile", "wrong runtime owner");
    check(same(v.runtime, { version: "158.0.1", build_id: "20261205010203" }), "wrong runtime");
    check(same(v.addons, ids.map((id, i) => ({ id, version: versions[i], active: true }))), "wrong projection");
    check(same(h.queries, ids) && h.writes === 0, "unexpected access or write");
  });
  for (const id of ids) await test("missing " + id + " is not all active", async () => {
    const h = host(); h.addons.delete(id); const v = await h.request(message);
    check(v.all_active === false && same(v.addons.find(a => a.id === id), { id, version: null, active: false }), "missing accepted");
  });
  await test("inactive EAS version retained without activation", async () => {
    const h = host(); h.addons.get(ids[1]).isActive = false;
    const v = await h.request(message); check(v.all_active === false && v.addons[1].version === versions[1] && v.addons[1].active === false, "inactive accepted");
  });
  for (const [name, alter] of [
    ["wrong add-on identity", h => h.addons.get(ids[0]).id = "foreign@example.invalid"],
    ["malformed add-on version", h => h.addons.get(ids[0]).version = "5.3\nprivate"],
    ["trailing newline in add-on version", h => h.addons.get(ids[0]).version = "5.3\n"],
    ["nonboolean add-on activity", h => h.addons.get(ids[0]).isActive = "true"],
    ["malformed runtime build", h => h.services.appinfo.appBuildID = "2026"],
    ["trailing newline in runtime build", h => h.services.appinfo.appBuildID += "\n"],
    ["malformed runtime version", h => h.services.appinfo.version = "160.0\n"],
    ["invalid runtime pid", h => h.services.appinfo.processID = 0],
    ["missing profile identity", h => h.path.profileDir = ""],
    ["manager not ready", h => h.manager.isReady = false],
    ["manager becomes unready", h => h.hook = () => h.manager.isReady = false],
    ["profile changes during read", h => h.hook = () => h.path.profileDir = "other-profile"],
    ["managed permission lost during read", h => h.hook = () => h.managed = false],
    ["runtime build changes during read", h => h.hook = () => h.services.appinfo.appBuildID = "20261206010203"]
  ]) await test(name, async () => { const h = host(); alter(h); await reject(() => h.request(message)); check(h.writes === 0, "unexpected write"); });
  await test("ordinary personal profile does not query AddonManager", async () => {
    const h = host(); h.managed = false; await reject(() => h.request(message)); check(h.queries.length === 0 && h.writes === 0, "unexpected read/write");
  });
  for (const [name, extra] of [["invalid correlation", { id: "bad" }], ["correlation with trailing newline", { id: message.id + "\n" }],
    ["invalid protocol", { version: 2 }], ["arbitrary add-on selector", { addon_id: "other@example.invalid" }]]) await test(name, async () => {
    const h = host(); await reject(() => h.request({ ...message, ...extra })); check(h.queries.length === 0 && h.writes === 0, "unexpected read/write");
  });
  await test("ESR runtime version is accurately returned, not normalized", async () => {
    const h = host(); h.services.appinfo.version = "140.6.1esr";
    check((await h.request(message)).runtime.version === "140.6.1esr", "wrong version");
  });
  async function routed(h) {
    let listener, disconnected = false; const replies = [];
    const port = { onMessage: { addListener(fn) { listener = fn; } }, onDisconnect: { addListener() {} },
      postMessage(value) { replies.push(value); }, disconnect() { disconnected = true; } };
    const browser = { magnolie: { request: h.request }, runtime: {
      connectNative(name) { check(name === "org.magnolie.accounts", "wrong channel"); return port; },
      async sendMessage(id, request) { h.providerCalls.push([id, request.op]); return { protocol: 1, ready: true }; }
    } };
    new Function("browser", "setTimeout", "clearTimeout", backgroundSource)(browser, () => 0, () => {});
    async function until(fn) { for (let i=0;i<100 && !fn();i++) await Promise.resolve(); check(fn(), "dispatcher did not reply"); }
    await until(() => !!listener);
    return async request => { const count = replies.length; listener(request); await until(() => replies.length > count || disconnected);
      check(!disconnected && replies.length === count + 1, "dispatcher disconnected"); return replies[count]; };
  }
  await test("actual managed native-message dispatcher returns correlated readback only", async () => {
    const h = host(), send = await routed(h), v = await send(message);
    check(v.ok === true && v.id === message.id && v.version === 1 && v.all_active === true, "missing readback");
    check(h.providerCalls.length === 0 && h.writes === 0, "provider operation or write");
  });
  await test("dispatcher rejects malformed component data with redacted reply", async () => {
    const h = host(), send = await routed(h); h.addons.get(ids[0]).version = "private\n";
    const v = await send(message); check(same(v, { ok: false, version: 1, id: message.id }), "error leaked or accepted");
  });
  await test("existing environment still pings provider without component scan", async () => {
    const h = host(), send = await routed(h), v = await send({ ...message, op: "environment" });
    check(v.ok && v.ready && v.providerReady && v.pid === 42, "legacy readiness lost");
    check(same(h.providerCalls, [[ids[0], "ping"]]) && h.queries.length === 0 && h.writes === 0, "readback changed normal readiness");
  });
  return results;
}
module.exports = { run };
if (require.main === module) {
  const fs = require("node:fs"), path = require("node:path");
  const source = file => fs.readFileSync(path.join(__dirname, "../app/thunderbird", file), "utf8");
  run(source("api.js"), source("background.js")).then(results => {
    for (const row of results) console.log((row.pass ? "PASS " : "FAIL ") + row.name + (row.detail ? ": " + row.detail : ""));
    if (results.some(row => !row.pass)) process.exitCode = 1;
  }).catch(error => { console.error(error); process.exitCode = 1; });
}
