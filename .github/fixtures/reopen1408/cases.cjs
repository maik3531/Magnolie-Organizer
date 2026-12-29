"use strict";
const path = require("node:path"), assert = require("node:assert/strict");
const before = {"empty": "Die explizite Abwahl [] wird durch ['old'] ersetzt.", "address-only": "Neben dem Adressbuch wird der abgew\u00e4hlte Kalender 'old' reaktiviert.", "obsolete-primary": "'old' wird vor ['b', 'a'] eingef\u00fcgt und bleibt statt 'b' prim\u00e4r.", "blank-list": "Die nach Bereinigung leere Liste wird wieder mit 'old' gef\u00fcllt."};
// #1408: selected calendars survive normalization, a durable save and a fresh App.init.
const calendarCases = [
  { id: "empty", input: { kalenderUids: [], kalenderUid: "old" }, ids: [], primary: "" },
  { id: "address-only", input: { kalenderUids: [], kalenderUid: "old" }, ids: [], primary: "", address: "book" },
  { id: "legacy", input: { kalenderUid: "old" }, ids: ["old"], primary: "old" },
  { id: "obsolete-primary", input: { kalenderUids: ["b", "a"], kalenderUid: "old" }, ids: ["b", "a"], primary: "b" },
  { id: "hidden-primary", input: { kalenderUids: ["a", "offline", "b"], kalenderUid: "offline" },
    ids: ["a", "offline", "b"], primary: "offline" },
  { id: "second-primary", input: { kalenderUids: ["b", "a"], kalenderUid: "a" }, ids: ["b", "a"], primary: "a" },
  { id: "blank-list", input: { kalenderUids: ["  ", ""], kalenderUid: "old" }, ids: [], primary: "" },
  { id: "trim-deduplicate", input: { kalenderUids: [" b ", "", "b", "a"] }, ids: ["b", "a"], primary: "b" },
  { id: "deselect-last", input: { kalenderUids: ["a"], kalenderUid: "a" },
    deselect: "a", ids: [], primary: "", address: "book" },
  { id: "disable-start", input: { kalenderUids: ["a"], kalenderUid: "a" },
    disableStart: true, ids: ["a"], primary: "a" }
];

async function calendarRoundtrip(web, test) {
  const { boot } = require("./desktop-state-regressions.js");
  const { id, input, ids, primary, address = "", deselect, disableStart } = test;
  const context = `${web} #1408 ${id}`;
  const tick = () => new Promise(resolve => setImmediate(resolve));
  const requests = b => b.messages.filter(m => m.cmd === "sync");
  // JSDOM reports exceptions from click handlers on the window, outside the caller's try block.
  const errors = [];
  const onError = event => errors.push(event.error || new Error(event.message));
  function check(sync, phase, expectedIds = ids, expectedPrimary = primary) {
    const label = `${context} ${phase}`;
    assert.ok(Array.isArray(sync.kalenderUids), `${label}: missing calendar list`);
    assert.deepEqual([...sync.kalenderUids], expectedIds, `${label}: calendar list`);
    assert.equal(sync.kalenderUid, expectedPrimary, `${label}: primary`);
    assert.equal(sync.adressbuchUid, address, `${label}: address book`);
  }
  function checkBook(book, phase, initial = false) {
    const sync = book.einstellungen.sync;
    if (initial && deselect) check(sync, phase, input.kalenderUids, input.kalenderUid);
    else check(sync, phase);
    assert.equal(sync.beimStart, initial || !disableStart, `${context} ${phase}: beimStart`);
  }
  function settings(b, selected, enabled) {
    const doc = b.w.document;
    b.t.oeffneEinstellungen();
    doc.getElementById("einst-tab-sync").click();
    const listed = ["old", "a", "b"];
    b.w.App.edsStatus({ verfuegbar: true, kalender: listed.map(uid => ({ uid, name: "Same name" })) });
    const box = uid => doc.querySelector(`#sync-wahl input[data-kalender-uid="${uid}"]`);
    for (const uid of listed) assert.equal(box(uid).checked, selected.includes(uid), `${context}: ${uid}`);
    assert.equal(box("offline"), null, `${context}: provider omitted offline`);
    const start = doc.getElementById("sync-beim-start");
    assert.equal(start.checked, enabled, `${context}: startup checkbox`);
    return { box, start };
  }
  function startup(b, enabled) {
    const timers = b.timers.filter(t => t.delay === 1500 && !t.cancelled);
    assert.equal(timers.length, enabled ? 1 : 0, `${context}: startup timers`);
    return timers[0];
  }

  const first = await boot(web, { einstellungen: { sync: {
    ...JSON.parse(JSON.stringify(input)), adressbuchUid: address, beimStart: true
  } } });
  let text;
  try {
    first.w.addEventListener("error", onError);
    checkBook(first.t.daten(), "init", true);
    const pending = startup(first, true);
    if (deselect || disableStart) {
      const { box, start } = settings(first, input.kalenderUids, true);
      (deselect ? box(deselect) : start).click();
      checkBook(first.t.daten(), "edit");
    }
    let acknowledged = 0;
    first.t.nachDauerhaftemSpeichern(() => { acknowledged++; });
    const save = first.saves().at(-1);
    assert.ok(save, `${context}: missing save`);
    first.w.App.gespeichert({ id: save.id + 1, ok: true });
    assert.equal(acknowledged, 0, `${context}: unrelated ACK`);
    text = first.ack().text;
    assert.equal(acknowledged, 1, `${context}: matching ACK`);
    checkBook(JSON.parse(text), "saved");
    if (deselect || disableStart) {
      // The book still has a source. The old callback must not start a new transaction.
      const count = first.saves().length;
      pending.fn();
      await tick();
      assert.equal(first.saves().length, count, `${context}: stale timer staged a sync`);
      assert.equal(requests(first).length, 0, `${context}: stale timer dispatched a sync`);
    }
    if (errors.length) throw errors[0];
  } finally { first.close(); }

  const reopened = await boot(web, JSON.parse(text));
  try {
    reopened.w.addEventListener("error", onError);
    checkBook(reopened.t.daten(), "reopened");
    settings(reopened, ids, !disableStart);
    checkBook(reopened.t.daten(), "provider refresh");
    const timer = startup(reopened, !disableStart);
    const shouldSync = !disableStart && Boolean(ids.length || address);
    const count = reopened.saves().length;
    if (timer) timer.fn();
    await tick();
    assert.equal(requests(reopened).length, 0, `${context}: sync before save ACK`);
    assert.equal(reopened.saves().length - count, shouldSync ? 1 : 0, `${context}: startup saves`);
    let staged;
    if (shouldSync) {
      const save = reopened.saves().at(-1);
      staged = JSON.parse(save.text);
      checkBook(staged, "startup save");
      check(staged.syncAbgleichBasis.wahl, "staged selection");
      reopened.w.App.gespeichert({ id: save.id + 1, ok: true });
      assert.equal(requests(reopened).length, 0, `${context}: sync after unrelated ACK`);
      reopened.ack();
      await tick();
    }
    const sent = requests(reopened);
    assert.equal(sent.length, shouldSync ? 1 : 0, `${context}: startup requests`);
    if (shouldSync) {
      check(sent[0].wahl, "request");
      checkBook(sent[0].daten, "request data");
      if (web === path.resolve(__dirname, "../app/web")) {
        assert.equal(typeof sent[0].transactionId, "string");
        assert.match(sent[0].transactionId, /^[0-9a-f]{64}$/);
        assert.equal(sent[0].transactionId, staged.syncMetadaten.nextcloud.ausstehendeTransaktion);
      } else if (web === path.resolve(__dirname, "../../magnolie-organizer/web")) {
        assert.equal(typeof sent[0].requestId, "string");
        assert.match(sent[0].requestId, /^[1-9a-z][0-9a-z]{7,13}$/);
        assert.equal(sent[0].requestId, staged.syncAbgleichBasis.requestId);
      } else {
        assert.fail(`${context}: unknown web path`);
      }
      assert.deepEqual(sent[0].wahl, staged.syncAbgleichBasis.wahl);
    }
    if (errors.length) throw errors[0];
  } finally { reopened.close(); }
}


(async () => {
  const platforms = [
    ["windows", path.resolve(__dirname, "../app/web")],
    ["linux", path.resolve(__dirname, "../../magnolie-organizer/web")]
  ];
  for (const [platform, web] of platforms) {
    for (const test of calendarCases) {
      const result = { platform, id: test.id, beforeReason: before[test.id] || null };
      try {
        await calendarRoundtrip(web, test);
        result.ok = true;
      } catch (error) {
        process.exitCode = 1;
        result.ok = false;
        result.error = String(error?.stack || error);
        if (error?.code === "ERR_ASSERTION" && error.message.split("\n", 1)[0] === `${web} #1408 ${test.id} init: calendar list`) {
          result.actual = error.actual;
          result.expected = error.expected;
        }
      }
      console.log(JSON.stringify(result));
    }
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
