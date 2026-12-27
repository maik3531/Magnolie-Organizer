"use strict";
const fs = require("node:fs"), path = require("node:path"), Module = require("node:module");
const assert = require("node:assert/strict"), { createHash } = require("node:crypto");
const file = path.join(__dirname, "desktop-state-regressions.js");
const harness = new Module(file, module);
harness.filename = file;
harness.paths = Module._nodeModulePaths(__dirname);
const parts = fs.readFileSync(file, "utf8").split("async function run(web)");
assert.equal(parts.length, 2);
harness._compile(parts[0] + "\nmodule.exports={boot,roots,tick,snapshotId};", file);
const { boot, roots, tick, snapshotId } = harness.exports;
const data = (id, auto = false) => ({
  notizen: [{ id, titel: id, text: id, html: id }],
  einstellungen: { allgemein: { handbuchHinweisGezeigt: true }, update: { automatisch: auto } }
});
const old = { ok: true, version: "70.0.0", sha256: "c".repeat(64), url: "https://synthetic.invalid/old",
  handbuchInstalliert: true, handbuchVersion: "69.0.0",
  handbuch: { version: "71.0.0", url: "https://synthetic.invalid/manual", sha256: "d".repeat(64) } };
async function exercise(web, mode) {
  const b = await boot(web, data("owner-A", mode === "auto"));
  const { w, t, messages, saves, timers } = b, { App, document: d } = w;
  const select = selector => d.querySelector(selector);
  const click = selector => {
    const button = select(selector);
    assert.ok(button && !button.disabled, selector + " disabled or missing during " + mode);
    button.click();
  };
  const about = () => { click("#knopf-einstellungen"); click("#einst-tab-ueber"); };
  const packets = cmd => messages.filter(x => x.cmd === cmd);
  const checks = () => packets("update_pruefen");
  let count = 0;
  async function drain() {
    await tick();
    while (count < saves().length) {
      assert.ok(count < 6);
      const { id, text } = saves()[count++];
      App.gespeichert({ id, ok: true, committed: true, repairPending: false,
        standSha256: createHash("sha256").update(text, "utf8").digest("hex") });
      await tick();
    }
  }
  async function journal() {
    click("#knopf-einstellungen"); click("#einst-tab-sicherheit");
    App.journalStand({ status: "off", intervall: "off", snapshots: [{ snapshotId,
      createdAt: "2026-09-24T10:00:00Z", integrity: "ok", reason: "manual",
      summary: { notizen: 1 }, payload: { size: 1024 } }] });
    const row = select(".journal-eintrag"), all = row.querySelector(".journal-bereiche input");
    if (!all.checked) all.click();
    const restore = [...row.querySelectorAll(".journal-aktionen button")]
      .find(x => x.textContent === w.MagnolieI18n.gettext("Restore"));
    assert.ok(restore && !restore.disabled);
    restore.click(); click("#dialog-ja"); await tick(); click("#einstellungen-zu"); await tick();
    const requests = packets("journal_wiederherstellen");
    assert.equal(requests.length, 1);
    const { requestId } = requests[0];
    assert.match(requestId, /^gui-restore:/);
    App.journalWiederhergestellt({ requestId, ok: true, committed: true, daten: data("owner-B"), kennwort: false });
  }
  const saveTimers = start => timers.slice(start).filter(x => x.fn.name === "speichereJetzt" && !x.cancelled);
  function display() {
    return ["#handbuch-stand", "#update-stand", "#update-pruefen", "#handbuch-herunterladen"]
      .map(selector => select(selector)?.outerHTML);
  }
  async function ignored(payload) {
    const before = JSON.stringify(t.daten()), ui = display(), start = timers.length, affected = messages.length;
    App.updateErgebnis(payload); await tick();
    assert.equal(JSON.stringify(t.daten()), before, "Stale result changed the current book: " + mode);
    assert.deepEqual(display(), ui, "Stale result changed the current display: " + mode);
    assert.equal(saveTimers(start).length, 0);
    assert.equal(messages.length, affected);
  }
  try {
    await drain();
    const original = t.daten();
    if (mode === "auto") {
      const due = timers.filter(x => x.delay === 1800 && !x.cancelled && String(x.fn).includes("starteUpdatePruefung"));
      assert.equal(due.length, 1);
      due[0].fn();
      about();
    } else {
      about(); click("#update-pruefen");
    }
    assert.equal(checks().length, 1);
    const first = checks()[0].requestId;
    assert.equal(typeof first, "string");
    assert.ok(first.length);
    let active = first;
    if (["journal", "init", "same-content"].includes(mode)) {
      click("#einstellungen-zu"); await drain();
      if (mode === "journal") await journal();
      else App.init({ daten: mode === "init" ? data("owner-B") : JSON.parse(JSON.stringify(original)),
        neu: false, regional: { language: "en", timeZone: "UTC" } });
      await drain();
      assert.notEqual(t.daten(), original);
      assert.equal(t.daten().notizen[0].id, mode === "same-content" ? "owner-A" : "owner-B");
      about();
      if (mode !== "journal") await ignored({ ...old, requestId: first });
      click("#update-pruefen");
      assert.equal(checks().length, 2);
      active = checks()[1].requestId;
      assert.equal(typeof active, "string");
      assert.notEqual(active, first);
      await ignored({ ...old, requestId: first });
    }
    assert.ok(select("#update-pruefen").disabled);
    await ignored(old);
    for (const requestId of [null, 1, "", active + "x", [active]]) await ignored({ ...old, requestId });
    assert.ok(select("#update-pruefen").disabled);
    const start = timers.length, expected = JSON.parse(JSON.stringify(t.daten()));
    App.updateErgebnis(mode === "failure" ? { requestId: active, ok: false, fehler: "Synthetic failure" } :
      { requestId: active, ok: true, version: "0.0.1", sha256: "e".repeat(64), url: "https://synthetic.invalid/new" });
    await tick();
    const u = t.daten().einstellungen.update;
    assert.ok(u.letztePruefung > 0);
    if (mode === "failure") assert.equal(u.letzterFehler, "Synthetic failure");
    else {
      assert.equal(u.letzteVersion, "0.0.1");
      assert.equal(u.letztePruefsumme, "e".repeat(64));
    }
    assert.equal(u.automatisch, mode === "auto");
    assert.ok(!select("#update-pruefen").disabled);
    assert.ok(!select("#handbuch-herunterladen"));
    expected.einstellungen.update = JSON.parse(JSON.stringify(u));
    assert.deepEqual(JSON.parse(JSON.stringify(t.daten())), expected);
    const waiting = saveTimers(start);
    assert.equal(waiting.length, 1);
    waiting[0].fn(); await tick();
    assert.equal(saves().length, count + 1);
    assert.deepEqual(JSON.parse(saves()[count].text), expected);
    await drain();
    await ignored({ ...old, requestId: active });
    for (const cmd of ["update_installieren", "update_herunterladen", "update_oeffnen", "ablage_kopieren",
      "handbuch_herunterladen"]) assert.equal(packets(cmd).length, 0);
    console.log("UPDATE OWNER PASS", web, mode);
  } finally { b.close(); }
}
async function startup(web, mode) {
  const first = mode.startsWith("hint-");
  const initial = () => {
    const book = data("startup", mode !== "disabled" && !first);
    book.einstellungen.allgemein.handbuchHinweisGezeigt = !first;
    if (mode === "recent") book.einstellungen.update.letztePruefung = Date.now() - 60000;
    return book;
  };
  const b = await boot(web, initial());
  try {
    const { w, timers, messages, t } = b;
    const windows = path.basename(path.dirname(web)) === "app";
    const checks = () => messages.filter(p => p.cmd === "update_pruefen");
    if (first) t.oeffneBuch();
    const delay = first ? 450 : 1800;
    const due = timers.filter(tm => !tm.cancelled && tm.delay === delay &&
      String(tm.fn).includes(first ? "zeigeHandbuchHinweis" : "starteUpdatePruefung"));
    assert.equal(due.length, 1, mode);
    const book = t.daten();
    if (mode.endsWith("-init")) {
      w.App.init({ daten: initial(), neu: false, regional: { language: "en", timeZone: "UTC" } });
    } else {
      const status = { ok: mode !== "failed", termine: [], kontakte: [], aufgaben: [], jahrestage: [] };
      if (mode === "epoch") status.syncMetadaten = { syncEpoch: w.crypto.randomUUID() };
      w.App.syncFertig(status);
      if (mode === "epoch") assert.notEqual(t.daten().syncEpoch, book.syncEpoch);
      else assert.equal(t.daten().syncEpoch, book.syncEpoch);
    }
    assert.notEqual(t.daten(), book);
    await tick();
    const before = JSON.stringify(t.daten()), start = timers.length;
    if (!due[0].cancelled) due[0].fn();
    await tick();
    const expected = ["daily", "failed"].includes(mode) || (mode === "hint-sync" && !windows);
    assert.equal(checks().length, Number(expected), mode);
    if (expected) assert.ok(checks()[0].requestId);
    if (mode === "hint-sync" && windows) {
      assert.equal(t.daten().einstellungen.allgemein.handbuchHinweisGezeigt, true);
    } else {
      assert.equal(JSON.stringify(t.daten()), before, mode);
      assert.equal(timers.slice(start).filter(tm => tm.fn === t.speichereJetzt).length, 0);
    }
    assert.ok(!messages.some(m => ["update_installieren", "update_herunterladen",
      "handbuch_herunterladen", "handbuch_oeffnen"].includes(m.cmd)));
    console.log("UPDATE START PASS", web, mode);
  } finally { b.close(); }
}
const startupModes = ["daily", "failed", "disabled", "recent", "epoch", "daily-init", "hint-sync", "hint-init"];

const watchdog = setTimeout(() => { console.error("Update owner timeout"); process.exit(1); }, 45000);
(async () => {
  assert.ok(roots.length);
  for (const web of roots) for (const mode of ["manual", "auto", "failure", "init", "same-content", "journal"])
    await exercise(web, mode);
  for (const web of roots) for (const mode of startupModes) await startup(web, mode);
})().catch(err => { console.error(err); process.exitCode = 1; }).finally(() => clearTimeout(watchdog));
