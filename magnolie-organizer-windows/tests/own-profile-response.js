"use strict";

const assert = require("node:assert/strict");
const { boot, roots } = require("./desktop-state-regressions.js");
const tick = () => new Promise(resolve => setImmediate(resolve));
assert.ok(roots.length);
const id = "11111111-1111-4111-8111-111111111111";
const capabilities = versions => ({ items: { device_status: { versions } } });
const peer = { device_id: id, display_name: "Synthetic Notes", fingerprint: "AAAA-BBBB",
  own_device: true, remote_own_device: true, contacts_read_available: true,
  state: "online_wifi", transport: "wifi", capabilities: capabilities([7]) };
const legacy = { ...peer };
delete legacy.contacts_read_available;
const cases = [
  ["healthy", true, [peer]],
  ["legacy", true, [legacy], legacy],
  ["unrelated offline", true, [peer, { ...peer, device_id: "22222222-2222-4222-8222-222222222222", state: "offline" }]],
  ["transport", true, [{ ...peer, state: "online_bluetooth", transport: "bluetooth" }]],
  ["offline", false, [{ ...peer, state: "offline", transport: "" }]],
  ["revoked", false, [{ ...peer, contacts_read_available: false }]],
  ["capability", false, [{ ...peer, capabilities: capabilities([6]) }]],
  ["duplicate", false, [peer, { ...peer, state: "offline" }]],
  ["ambiguous", false, [peer, { ...peer, device_id: "22222222-2222-4222-8222-222222222222" }]],
  ["reconnected", false, [], peer, true],
  ["online again", false, [{ ...peer, state: "offline" }], peer, true],
  ["consent again", false, [{ ...peer, contacts_read_available: false }], peer, true],
  ["ownership again", false, [{ ...peer, own_device: false }], peer, true],
  ["remote again", false, [{ ...peer, remote_own_device: false }], peer, true],
  ["key again", false, [{ ...peer, fingerprint: "CCCC-DDDD" }], peer, true],
  ["capability again", false, [{ ...peer, capabilities: capabilities([]) }], peer, true],
  ["manual", false, [peer]],
  ["cancel", true, [peer]],
  ["wrong reply key", false, [peer]]
];

async function check(web, name, accepted, changed, initial = peer, reconnect = false) {
  const b = await boot(web, { einstellungen: { allgemein: { buchansicht: "compact" } },
    eigenesProfil: { version: 1, kind: "own_profile", id: "self", modified_ms: 123,
      data: { nachname: "Synthetic", mobil: "+12025550123" } } });
  try {
    const d = b.w.document, app = b.w.App;
    const status = peers => app.telefonStand({ enabled: true, listening: true, peers,
      bluetooth: { available: false, devices: [] }, kdeconnect: { available: false, paired: false } });
    const reads = () => b.messages.filter(m => m.cmd === "eigenes_profil_telefon");
    d.querySelector("#deckel").click();
    await b.t.wechsel("adressen");
    status([initial]);
    assert.equal(reads().length, 0);
    [...d.querySelectorAll("#kopf-links button")].find(btn => btn.textContent === "Own profile").click();
    await tick();
    assert.equal(reads().length, 1);
    const request = reads()[0];
    assert.ok(request.requestId);
    assert.equal(request.kennung, id);
    const before = JSON.stringify(b.t.daten().eigenesProfil);
    if (name === "manual" || name === "cancel") {
      b.t.oeffneEinstellungen();
      d.querySelector("#einst-tab-baum").click();
      [...d.querySelectorAll(".telefon-liste button")].find(btn => btn.textContent === "Remove phone connection").click();
      d.querySelector(name === "manual" ? "#dialog-ja" : "#dialog-nein").click();
      await tick();
      assert.equal(b.messages.some(m => m.cmd === "telefon_entfernen" && m.kennung === id), name === "manual");
    }
    status(changed);
    if (reconnect) status([peer]);
    assert.equal(reads().length, 1);
    const start = b.timers.length, count = b.saves().length;
    app.eigenesProfilTelefon({ ok: true, device_id: id, requestId: request.requestId,
      fingerprint: name === "wrong reply key" ? "CCCC-DDDD" : peer.fingerprint,
      data: { vorname: "FixtureGiven", nachname: "NeverOverwrite" } });
    await tick();
    for (const timer of b.timers.slice(start)) {
      if (!timer.cancelled && timer.fn.name === "speichereJetzt") timer.fn();
    }
    const saves = b.saves().slice(count).map(m => JSON.parse(m.text).eigenesProfil);
    const live = b.t.daten().eigenesProfil;
    if (accepted) {
      assert.equal(live.data.vorname, "FixtureGiven");
      assert.equal(live.data.nachname, "Synthetic");
      assert.ok(saves.length, "profile must reach the save bridge");
      assert.equal(JSON.stringify(saves.at(-1)), JSON.stringify(live));
    } else {
      assert.deepEqual(saves, [], "late reply triggered a save");
      assert.equal(JSON.stringify(live), before, "late reply changed the book");
    }
    assert.equal(reads().length, 1);
  } finally { b.close(); }
}

const secondId = "22222222-2222-4222-8222-222222222222";
const grant = device_status => ({ grants: { device_status } });
const source = { ...peer, contacts_read_available: false, capabilities: capabilities([4, 7]),
  grants: grant(true), local_grants: grant(true) };
const other = { ...source, device_id: secondId, fingerprint: "CCCC-DDDD" };
const offline = { ...source, state: "offline", transport: "" };
const mobile = "+12025550124";
const numberCases = [
  ["status without contacts", { accept: true }],
  ["legacy status", { accept: true, legacy: true }],
  ["transport", { accept: true, peers: [{ ...source, state: "online_bluetooth", transport: "bluetooth" }] }],
  ["unrelated offline", { accept: true, peers: [source, { ...offline, device_id: secondId }] }],
  ["offline", { peers: [offline] }],
  ["offline then online", { peers: [offline], back: true }],
  ["removed then paired", { peers: [], back: true }],
  ["disabled then enabled", { flags: { enabled: false }, back: true }],
  ["binding conflict", { flags: { binding_conflict: true }, back: true }],
  ["different peer", { peers: [other], back: true }],
  ["changed fingerprint", { peers: [{ ...source, fingerprint: other.fingerprint }], back: true }],
  ["duplicate", { peers: [source, offline] }],
  ["ambiguous", { peers: [source, other], back: true }],
  ["local ownership", { peers: [{ ...source, own_device: false }], back: true }],
  ["remote ownership", { peers: [{ ...source, remote_own_device: false }], back: true }],
  ["local status revoked", { peers: [{ ...source, local_grants: grant(false) }], back: true }],
  ["remote status revoked", { peers: [{ ...source, grants: grant(false) }], back: true }],
  ["lost identifier support", { peers: [{ ...source, capabilities: capabilities([3, 7]) }], back: true }],
  ["status unavailable", { peers: [{ ...source, capabilities: { items: { device_status: { available: false, versions: [4] } } } }], back: true }],
  ["remove confirmed", { action: "remove" }],
  ["remove cancelled", { action: "cancel", accept: true }],
  ["switch off", { action: "off" }],
  ["wrong reply fingerprint", { reply: { identifiers_peer_fingerprint: other.fingerprint } }],
  ["offline reply", { reply: { online: false } }],
  ["expired", { expires: -1 }],
  ["invalid expiry", { reply: { identifiers_expires_ms: null } }],
  ["zero window", { reply: { identifiers_window_ms: 0 } }],
  ["short window", { reply: { identifiers_window_ms: 500 }, elapsed: 500 }],
  ["short expiry", { expires: 500, elapsed: 500 }],
  ["legacy timeout", { legacy: true, elapsed: 60000 }],
  ["draft", { edit: true, accept: true }],
  ["draft interrupted", { edit: true, peers: [offline], back: true }],
  ["draft expired", { edit: true, expires: -1 }],
  ["saved replacement profile", { edit: true, action: "save" }],
  ["filled mobile", { edit: true, action: "filled" }],
  ["book replacement", { action: "init" }],
  ["restore pending", { action: "restore" }],
  ["restore failed", { action: "failed" }]
];

async function checkNumber(web, options) {
  const { action, edit, accept } = options;
  const data = () => ({ einstellungen: { allgemein: { buchansicht: "compact", handbuchHinweisGezeigt: true } },
    eigenesProfil: { version: 1, kind: "own_profile", id: "self", modified_ms: 123,
      data: { nachname: "Synthetic" } } });
  const b = await boot(web, data());
  try {
    const { App: app, document: d } = b.w;
    const click = selector => d.querySelector(selector).click();
    const button = (root, label) => [...d.querySelectorAll(root + " button")].find(btn => btn.textContent === label).click();
    const requests = () => b.messages.filter(m => m.cmd === "telefon_status_anfordern");
    const status = (peers, flags) => app.telefonStand({ enabled: true, listening: true, peers,
      bluetooth: { available: false, devices: [] }, kdeconnect: { available: false, paired: false }, ...flags });
    click("#deckel");
    await b.t.wechsel("adressen");
    if (edit) {
      button("#kopf-links", "Own profile");
      button(".kontakt-karte", "Edit");
      assert.ok(d.querySelector(".eigenes-profil .kontakt-telefon-nummer"));
    }
    const wall = b.w.Date.now();
    let elapsed = 0;
    b.w.Date.now = () => wall;
    Object.defineProperty(b.w.performance, "now", { value: () => 1000 + elapsed });
    const initial = options.legacy ? { ...source, capabilities: { items: {} },
      grants: { grants: {} }, local_grants: { grants: {} } } : source;
    status([initial]);
    assert.equal(requests().length, 1);
    const request = requests()[0];
    assert.equal(request.kennung, id);
    assert.ok(request.requestId);
    assert.ok(!b.messages.some(m => m.cmd === "eigenes_profil_telefon"));
    if (["off", "remove", "cancel"].includes(action)) {
      b.t.oeffneEinstellungen();
      click("#einst-tab-baum");
      if (action === "off") {
        click("#telefon-an");
        assert.ok(b.messages.some(m => m.cmd === "telefon_ein" && m.an === false));
      } else {
        button(".telefon-liste", "Remove phone connection");
        click(action === "remove" ? "#dialog-ja" : "#dialog-nein");
        await tick();
        assert.equal(b.messages.some(m => m.cmd === "telefon_entfernen" && m.kennung === id), action === "remove");
      }
      status([initial]);
    }
    if (action === "save") {
      const old = b.t.daten().eigenesProfil;
      b.input("#kontakt-vorname", "Edited");
      button(".eigenes-profil", "Save");
      assert.notEqual(b.t.daten().eigenesProfil, old);
    }
    if (action === "filled") {
      b.input(".eigenes-profil .kontakt-telefon-art", "Mobile");
      b.input(".eigenes-profil .kontakt-telefon-nummer", "+12025550123");
    }
    if (action === "init") {
      const old = b.t.daten();
      app.init({ daten: data(), neu: false, regional: { language: "en", timeZone: "UTC" } });
      assert.notEqual(b.t.daten(), old);
    }
    if (action === "restore" || action === "failed") {
      const snapshotId = "00000000-0000-4000-8000-000000000194";
      click("#knopf-einstellungen");
      click("#einst-tab-sicherheit");
      app.journalStand({ status: "off", intervall: "off", snapshots: [{ snapshotId,
        createdAt: "2026-09-24T10:00:00Z", integrity: "ok", reason: "manual",
        summary: { notizen: 1 }, payload: { size: 1024 } }] });
      const all = d.querySelector(".journal-eintrag .journal-bereiche input");
      if (!all.checked) all.click();
      button(".journal-eintrag .journal-aktionen", b.w.MagnolieI18n.gettext("Restore"));
      click("#dialog-ja");
      await tick();
      const job = b.messages.find(m => m.cmd === "journal_wiederherstellen");
      assert.ok(job?.requestId);
      if (action === "failed") app.journalWiederhergestellt({ requestId: job.requestId, ok: false, committed: false, fehler: "Synthetic" });
    }
    if (options.peers || options.flags) status(options.peers || [initial], options.flags);
    if (options.back) status([initial]);
    await tick();
    assert.equal(requests().length, 1);
    const values = () => [...d.querySelectorAll(".eigenes-profil .kontakt-telefon-nummer")].map(field => field.value);
    const before = JSON.stringify(b.t.daten().eigenesProfil), draft = values();
    if (edit && !action) assert.ok(draft.length);
    if (action === "filled") assert.deepEqual(draft, ["+12025550123"]);
    const start = b.timers.length, count = b.saves().length;
    elapsed = options.elapsed || 0;
    app.geraetStatus({ kennung: id, status: { request_id: request.requestId,
      identifiers_peer_fingerprint: source.fingerprint,
      identifiers: { phone_number: { status: "available", value: mobile } },
      ...(!options.legacy && { identifiers_window_ms: 30000, identifiers_expires_ms: wall + (options.expires ?? 30000) }),
      ...options.reply } });
    await tick();
    const timers = b.timers.slice(start).filter(t => !t.cancelled && t.fn.name === "speichereJetzt");
    for (const timer of timers) timer.fn();
    const live = b.t.daten().eigenesProfil;
    if (accept && !edit) {
      assert.equal(live.data.mobil, mobile);
      assert.ok(b.saves().length > count);
      assert.equal(JSON.parse(b.saves().at(-1).text).eigenesProfil.data.mobil, mobile);
    } else {
      assert.equal(JSON.stringify(live), before);
      assert.equal(timers.length, 0);
      assert.equal(b.saves().length, count);
      if (accept) assert.ok(values().includes(mobile));
      else assert.deepEqual(values(), draft);
    }
    assert.equal(requests().length, 1);
  } finally { b.close(); }
}

(async () => {
  for (const web of roots) for (const args of cases) {
    try { await check(web, ...args); console.log("PASS own profile response", web, args[0]); }
    catch (error) { console.error(web, args[0], error); process.exitCode = 1; }
  }
  for (const web of roots) for (const [name, options] of numberCases) {
    try { await checkNumber(web, options); console.log("PASS own profile response", web, "number", name); }
    catch (error) { console.error(web, "number", name, error); process.exitCode = 1; }
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
