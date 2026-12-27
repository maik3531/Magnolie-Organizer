"use strict";
const assert = require("node:assert/strict");
const { createHash } = require("node:crypto");
const { boot, roots } = require("./desktop-state-regressions.js");
const tick = () => new Promise(resolve => setImmediate(resolve));
const epoch = "24000000-0000-4000-8000-000000000001";
const copy = value => JSON.parse(JSON.stringify(value));

async function exercise(web, name) {
  const b = await boot(web, { syncEpoch: epoch, einstellungen: {
    allgemein: { handbuchHinweisGezeigt: true },
    sync: { beimStart: true, kalenderUid: "a", kalenderUids: ["a"] }
  } });
  try {
    const { App } = b.w, data = () => b.t.daten(), selection = () => data().einstellungen.sync;
    const packets = cmd => b.messages.filter(m => m.cmd === cmd);
    const timers = b.timers.filter(t => t.delay === 1500);
    assert.equal(timers.length, 1, name);
    let cursor = 0;
    async function settle() {
      await tick();
      while (cursor < b.saves().length) {
        assert.ok(cursor < 24, name);
        const m = b.saves()[cursor++];
        App.gespeichert({ id: m.id, ok: true, committed: true, repairPending: false,
          standSha256: createHash("sha256").update(m.text).digest("hex") });
        await tick();
      }
    }
    await settle();
    const owner = data();
    const journal = name.startsWith("journal-");
    const transactionId = "c".repeat(64);
    const oldSelection = { kalenderUid: "old", kalenderUids: ["old"], adressbuchUid: "" };
    if (journal) {
      data().syncMetadaten.nextcloud.ausstehendeTransaktion = transactionId;
      data().syncAbgleichBasis = { syncEpoch: data().syncEpoch, wahl: copy(oldSelection),
        termine: [], aufgaben: [], kontakte: [], jahrestage: [], geloescht: copy(data().geloescht) };
    }
    if (name === "fallback") selection().kalenderUids = [];
    if (name === "primary") Object.assign(selection(), { kalenderUid: "", kalenderUids: ["a", "a", ""] });
    if (name === "negative" || journal) {
      const basis = data().syncAbgleichBasis;
      timers[0].fn();
      assert.equal(b.saves().length, cursor + 1, name);
      assert.equal(packets("sync").length, 0, name);
      const first = b.saves()[cursor++];
      if (name === "journal-resume") {
        cursor--;
        await settle();
      } else {
        const failure = { id: first.id, ok: false, committed: false, fehler: "Synthetic save failure" };
        App.gespeichert(failure);
        await tick();
        assert.equal(b.saves().length, cursor, name);
        assert.equal(packets("sync").length, 0, name);
        assert.equal(data().syncAbgleichBasis, basis, name);
        assert.equal(data().syncMetadaten.nextcloud.ausstehendeTransaktion, journal ? transactionId : undefined, name);
        b.t.starteSync(false);
        assert.equal(b.saves().length, cursor + 1, name + " manual save");
        const current = b.saves()[cursor];
        assert.notEqual(current.id, first.id);
        App.gespeichert(failure);
        App.gespeichert({ id: first.id, ok: true, committed: true, repairPending: false,
          standSha256: createHash("sha256").update(first.text).digest("hex") });
        assert.equal(packets("sync").length, 0, name + " stale ACK");
        await settle();
      }
      assert.equal(packets("sync").length, 1, name);
      const sent = packets("sync")[0];
      if (journal) {
        assert.equal(sent.transactionId, transactionId);
        assert.deepEqual(copy(sent.wahl), oldSelection);
        assert.equal(selection().kalenderUid, "a");
      } else assert.equal(sent.wahl.kalenderUid, "a");
      return;
    }
    if (name === "rebuild") {
      App.syncFertig({ ok: true, termine: [], aufgaben: [], kontakte: [], jahrestage: [] });
      assert.notEqual(data(), owner);
      assert.equal(data().syncEpoch, owner.syncEpoch);
      await settle();
    }
    const after = name.startsWith("ack-");
    if (after) {
      timers[0].fn();
      assert.ok(b.saves().length > cursor, name);
      assert.equal(packets("sync").length, 0, name);
    }
    const change = name.replace(/^ack-/, "");
    if (change === "reinit") App.init({ daten: copy(data()), neu: false });
    if (change === "lock") App.init({ gesperrt: true });
    if (change === "epoch") data().syncEpoch = "24000000-0000-4000-8000-000000000002";
    if (change === "off") selection().beimStart = false;
    if (change === "source") selection().kalenderUids.push("b");
    if (name === "ack-fallback") selection().kalenderUids = [];
    if (name === "ack-primary") selection().kalenderUid = "";
    if (change === "empty") Object.assign(selection(), { kalenderUid: "", kalenderUids: [] });
    const restore = change.startsWith("restore");
    if (restore) {
      App.sicherungAusgewaehlt({ ok: true, pfad: "synthetic.json", geprueft: true });
      b.w.document.querySelector("#sicherung-bestaetigen").click();
      await settle();
      assert.equal(packets("sicherung_wiederherstellen").length, 1, name);
    }
    const before = b.saves().length;
    if (!after) timers[0].fn(); // Include an already queued callback after cancellation.
    const valid = ["normal", "rebuild", "primary", "fallback", "ack-primary", "ack-fallback"].includes(name);
    if (!valid && !after) assert.equal(b.saves().length, before, name);
    await settle();
    assert.equal(packets("sync").length, Number(valid), name);
    if (restore) {
      const { requestId } = packets("sicherung_wiederherstellen")[0];
      const failure = { requestId, ok: false, committed: false, fehler: "Synthetic failure" };
      const done = new Set();
      async function turn() {
        for (const t of b.timers.slice()) {
          if (t.delay !== 0 || t.cancelled || done.has(t)) continue;
          done.add(t);
          t.fn();
        }
        await settle();
      }
      App.sicherungWiederhergestellt({ ...failure, requestId: "unrelated" });
      App.sicherungWiederhergestellt({ ...failure, outcomeUnknown: true });
      await turn();
      assert.equal(packets("sync").length, 0, name);
      const result = change === "restore-success" ?
        { requestId, ok: true, committed: true, daten: copy(data()) } : failure;
      App.sicherungWiederhergestellt(result);
      App.sicherungWiederhergestellt(result);
      if (change === "restore-off") selection().beimStart = false;
      if (change === "restore-reinit") App.init({ daten: copy(data()), neu: false });
      await turn();
      await turn();
      assert.equal(packets("sync").length, Number(change === "restore-fail"), name);
    }
    if (change === "off" || change === "reinit" || change === "source") {
      b.t.starteSync(false);
      await settle();
      assert.equal(packets("sync").length, 1, name + " manual");
      assert.deepEqual(copy(packets("sync")[0].wahl.kalenderUids), copy(selection().kalenderUids));
    }
  } finally { b.close(); }
}

(async () => {
  assert.ok(roots.length);
  const cases = ["normal", "rebuild", "reinit", "lock", "epoch", "off", "source", "empty",
    "ack-reinit", "ack-lock", "ack-epoch", "ack-off", "ack-source",
    "restore-success", "restore-fail", "restore-off", "restore-reinit", "ack-restore-fail",
    "negative", "primary", "fallback", "ack-primary", "ack-fallback"];
  for (const web of roots) {
    const path = require("node:path");
    const selected = path.basename(path.dirname(web)) === "app" ?
      [...cases, "journal-resume", "journal-negative"] : cases;
    for (const name of selected) await exercise(web, name);
    console.log("PASS startup sync", web, selected.length);
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
