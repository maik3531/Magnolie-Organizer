"use strict";
// #146: exercise the real card callback, editor and acknowledged book bytes.
const fs = require("node:fs"), path = require("node:path"), Module = require("node:module");
const assert = require("node:assert/strict");
const file = path.join(__dirname, "desktop-state-regressions.js");
const harness = new Module(file, module);
harness.filename = file; harness.paths = Module._nodeModulePaths(__dirname);
harness._compile(fs.readFileSync(file, "utf8").split("async function run(web)")[0] +
  "\nmodule.exports={boot,roots};", file);
const { boot, roots } = harness.exports;
const tick = () => new Promise(resolve => setImmediate(resolve));
const plain = value => JSON.parse(JSON.stringify(value));
const peer = { device_id: "22222222-2222-4222-8222-222222222222", fingerprint: "birthday-fixture-key",
  state: "online_wifi", own_device: true, remote_own_device: true, contacts_read_available: true,
  capabilities: { items: { device_status: { versions: [5, 7] } } },
  local_grants: { grants: {} }, grants: { grants: {} } };
const wedding = { id: "wedding-fixture", typ: "wedding-anniversary", datum: "2010-06-07", jahrUnbekannt: false };
const button = (root, label) => {
  const found = [...root.querySelectorAll("button")].find(value => value.textContent === label);
  assert.ok(found, label); return found;
};
const openCard = async b => {
  await b.t.wechsel("adressen");
  button(b.w.document.querySelector("#kopf-links"), "Own profile").click();
  await tick();
  assert.ok(b.w.document.querySelector(".kontakt-karte"));
};
const edit = b => {
  button(b.w.document.querySelector(".kontakt-karte"), "Edit").click();
  const form = b.w.document.querySelector(".eigenes-profil"); assert.ok(form);
  return form;
};
const ordinary = d => plain([d.kontakte, d.jahrestage, d.termine, d.aufgaben]);
const rows = form => [...form.querySelectorAll(".kontakt-ereignis-zeile")].map(row => ({
  type: row.querySelector(".kontakt-ereignis-typ").value,
  date: row.querySelector(".kontakt-ereignis-datum").dataset.datumIso ||
    row.querySelector(".kontakt-ereignis-datum").value
}));
async function saveConfirmed(b, acknowledged) {
  b.t.speichereJetzt();
  for (let i = 0; i < 8; i++) {
    const save = b.saves().at(-1);
    assert.ok(save && typeof save.text === "string");
    if (save.id === acknowledged.id) return JSON.parse(save.text);
    b.ack(); acknowledged.id = save.id; await tick();
    b.t.speichereJetzt();
  }
  assert.fail("Save queue did not settle");
}
function checkProfile(d, date, ordinaryBefore) {
  const p = d.eigenesProfil;
  assert.equal(p.id, "self-fixture");
  assert.equal(p.data.vorname, "Manual");
  assert.equal(p.data.geburtstag || "", date, "birthday survives editor save");
  const events = p.data.profilJahrestage;
  assert.equal(events.length, date ? 2 : 1);
  assert.deepEqual(plain(events.find(e => e.id === wedding.id)), wedding);
  const birthdays = events.filter(e => e.typ === "birthday");
  assert.equal(birthdays.length, date ? 1 : 0);
  if (date) {
    assert.equal(birthdays[0].datum, date);
    assert.equal(birthdays[0].jahrUnbekannt, date.startsWith("--"));
  }
  assert.deepEqual(ordinary(d), ordinaryBefore);
}
(async () => {
  assert.ok(roots.length, "No web roots");
  for (const web of roots) {
    for (const scenario of [
      { remote: "1980-04-05", expected: "1980-04-05" },
      { remote: "--02-29", expected: "--02-29" },
      { remote: "1999-01-02", expected: "1979-03-04", manual: true }
    ]) {
      const manual = scenario.manual ? [{ typ: "birthday", datum: scenario.expected, jahrUnbekannt: false }] : [];
      const b = await boot(web, { eigenesProfil: { version: 1, kind: "own_profile", id: "self-fixture",
        data: { vorname: "Manual", mobil: "+49123456789", geburtstag: scenario.manual ? scenario.expected : "",
          profilJahrestage: [wedding, ...manual] } },
        kontakte: [{ id: "ordinary", vorname: "Ordinary" }],
        jahrestage: [{ id: "unrelated", typ: "birthday", datum: "2000-01-02", name: "Unrelated" }] });
      const confirmed = {};
      let saved, expected, before;
      try {
        before = ordinary(b.t.daten());
        await openCard(b);
        b.w.App.telefonStand({ peers: [peer] });
        const request = b.messages.findLast(value => value.cmd === "eigenes_profil_telefon");
        assert.ok(request, "card must request the own profile");
        assert.equal(b.w.document.querySelector(".eigenes-profil"), null, "must be in card mode");
        b.w.App.eigenesProfilTelefon({ requestId: request.requestId, device_id: peer.device_id,
          fingerprint: peer.fingerprint, ok: true, data: { geburtstag: scenario.remote, vorname: "Remote" } });
        assert.equal(b.t.daten().eigenesProfil.data.geburtstag, scenario.expected, "card scalar merge");
        if (!scenario.manual) {
          const cardSave = await saveConfirmed(b, confirmed);
          assert.equal(cardSave.eigenesProfil.data.geburtstag, scenario.expected, "card merge acknowledged");
        }
        const form = edit(b);
        // Baseline characterization is used only by the isolated before/after CI.
        expected = process.env.MAGNOLIE_EXPECT_BIRTHDAY_LOSS === "1" && !scenario.manual ? "" : scenario.expected;
        const expectedRows = [{ type: "Wedding anniversary", date: wedding.datum }];
        if (expected) expectedRows.push({ type: "Birthday", date: expected });
        assert.deepEqual(rows(form), expectedRows, "actual editor rows");
        button(form, "Save").click();
        saved = await saveConfirmed(b, confirmed);
        checkProfile(saved, expected, before);
      } finally { b.close(); }
      const reloaded = await boot(web, saved);
      try {
        checkProfile(reloaded.t.daten(), expected, before);
        await openCard(reloaded);
        const form = edit(reloaded);
        const expectedRows = [{ type: "Wedding anniversary", date: wedding.datum }];
        if (expected) expectedRows.push({ type: "Birthday", date: expected });
        assert.deepEqual(rows(form), expectedRows, "editor after reopening acknowledged bytes");
      } finally { reloaded.close(); }
      console.log("PASS #146 DOM/SaveACK/reopen", web, scenario.remote,
        process.env.MAGNOLIE_EXPECT_BIRTHDAY_LOSS === "1" ? "baseline" : "candidate");
    }
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
