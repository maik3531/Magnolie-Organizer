import assert from "node:assert/strict";
import { boot, tick } from "./ui_harness.mjs";

// #121 / #1408. Real projected UI and save queue, synthetic source discovery and ACK.
const root = process.argv[2];
const selection = (kalenderUids, kalenderUid) => ({ kalenderUids, kalenderUid });
const cases = [
  // Name, initial UIDs, primary, listed UIDs, actions, expected UIDs, primary, optional newer model.
  ["add while absent", ["a"], "a", ["b"], ["b"], ["a", "b"], "a"],
  ["reverse listing", ["a"], "a", ["b", "a"], ["b"], ["a", "b"], "a"],
  ["promote remaining", ["a", "b"], "a", ["a", "b"], ["a"], ["b"], "b"],
  ["first selection", [], "", ["b"], ["b"], ["b"], "b"],
  ["no action", ["a"], "a", ["b"], [], ["a"], "a"],
  ["toggle while absent", ["off"], "off", ["a", "b"], ["a", "b", "a"], ["off", "b"], "off"],
  ["reconnected", ["a", "b"], "a", ["a", "b"], ["a", "a"], ["b", "a"], "b"],
  ["already selected", ["a", "b"], "a", ["b"], [{ uid: "b", checked: true }], ["a", "b"], "a"],
  ["offline first", ["off", "a"], "off", ["a", "b"], ["b"], ["off", "a", "b"], "off"],
  ["primary in middle", ["a", "off"], "off", ["b", "a"], ["b"], ["a", "off", "b"], "off"],
  ["remove visible", ["off", "a"], "off", ["a", "b"], ["a"], ["off"], "off"],
  ["remove primary", ["off", "a", "b"], "a", ["b", "a"], ["a"], ["off", "b"], "off"],
  ["remove unavailable", ["a", "off", "other"], "off", ["a"], ["off"], ["a", "other"], "a"],
  ["remove last unavailable", ["off"], "off", [], ["off"], [], ""],
  ["remove last visible", ["a"], "a", ["a", "b"], ["a"], [], ""],
  ["select again", ["off", "a"], "off", ["a", "b"], ["off", "off"], ["a", "off"], "a"],
  ["legacy only", undefined, "off", ["b"], ["b"], ["off", "b"], "off"],
  ["legacy visible", undefined, "a", ["a", "b"], ["a"], [], ""],
  ["explicit empty", [], "off", ["off", "b"], [], [], ""],
  ["start after explicit empty", [], "off", ["b"], ["b"], ["b"], "b"],
  ["obsolete primary", ["b", "a"], "off", ["a", "b"], [], ["b", "a"], "b"],
  ["no discovery results", ["off", "other"], "other", [], [], ["off", "other"], "other"],
  ["several clicks", ["a", "off"], "off", ["b", "a"], ["b", "a", "b"], ["off"], "off"],
  ["newer model", ["a"], "a", ["a", "b"], ["b"], ["other", "b"], "other", selection(["other"], "other")],
  ["cleared model", ["a"], "a", ["a", "b"], ["b"], ["b"], "b", selection([], "a")],
  ["legacy model", ["a"], "a", ["a", "b"], ["b"], ["off", "b"], "off", selection(undefined, "off")]
];

function open(b, book, available) {
  const { w, t, messages } = b;
  w.MacBeta.receive("init", { daten: book, neu: false, regional: { language: "en", timeZone: "UTC" } });
  t.oeffneEinstellungen();
  w.document.getElementById("einst-tab-sync").click();
  const request = messages.findLast(m => m.cmd === "eds_status");
  const before = JSON.stringify(t.daten().einstellungen.sync);
  const start = b.timers.length;
  w.MacBeta.receive("edsStatus", { requestId: request.requestId, macos: true, verfuegbar: true,
    permissions: { events: "authorized" }, adressbuecher: [],
    kalender: available.map(uid => ({ uid, name: "Same name", art: "events", systemSyncFields: true })) });
  assert.equal(JSON.stringify(t.daten().einstellungen.sync), before, "discovery must be read-only");
  assert.ok(!b.timers.slice(start).some(timer => timer.fn === t.speichereJetzt), "no save on discovery");
  return uid => w.document.querySelector(`#macos-system-calendars input[data-calendar-uid="${uid}"]`);
}

const failures = [];
for (const [name, ids, primary, listed, clicks, expected, nextPrimary, newer] of cases) {
  const b = await boot(root);
  let reopened;
  try {
    const sync = { ...selection(ids, primary), adressbuchUid: "book", futureNative: { keep: 42 } };
    const book = { einstellungen: { sync, allgemein: { handbuchHinweisGezeigt: true } } };
    const box = open(b, JSON.parse(JSON.stringify(book)), listed);
    const current = b.t.daten().einstellungen.sync;
    const initial = ids ?? [primary];
    const visible = [...new Set([...listed, ...initial])];
    const checked = visible.filter(uid => box(uid)?.checked);
    if (newer) Object.assign(current, newer);
    for (const action of clicks) {
      const start = b.timers.length;
      if (typeof action === "string") box(action).click();
      else {
        const field = box(action.uid);
        field.checked = action.checked;
        field.dispatchEvent(new b.w.Event("change"));
      }
      assert.ok(b.timers.slice(start).some(t => !t.cancelled && t.fn === b.t.speichereJetzt), "save scheduled");
    }
    let acknowledged = false;
    b.t.nachDauerhaftemSpeichern(() => { acknowledged = true; });
    const saves = b.messages.filter(m => m.cmd === "speichern");
    assert.equal(saves.length, 1);
    const save = saves[0];
    b.w.MacBeta.receive("gespeichert", { id: save.id + 1, ok: true });
    assert.equal(acknowledged, false, "foreign ACK");
    b.w.MacBeta.receive("gespeichert", { id: save.id, ok: true });
    await tick();
    assert.equal(acknowledged, true, "matching ACK");

    reopened = await boot(root);
    const again = open(reopened, JSON.parse(save.text), ["other", "off", "b", "a"]);
    const state = s => [Array.from(s.kalenderUids), s.kalenderUid, s.adressbuchUid, s.futureNative.keep];
    const wanted = [expected, nextPrimary, "book", 42];
    const stages = [current, JSON.parse(save.text).einstellungen.sync, reopened.t.daten().einstellungen.sync];
    assert.deepEqual(stages.map(state), [wanted, wanted, wanted], "model / save / reopen");
    assert.deepEqual(checked, visible.filter(uid => initial.includes(uid)), "initial checkboxes");
    for (const uid of ["other", "off", "b", "a"]) assert.equal(again(uid).checked, expected.includes(uid), uid);
    if (!expected.length) {
      // Exercise redraw independently of the book loader's primary UID repair.
      reopened.t.daten().einstellungen.sync.kalenderUid = "off";
      reopened.w.MacBetaSystemAccounts.refreshSyncControls();
      assert.equal(again("off").checked, false, "an explicit empty list also wins on redraw");
    }
    for (const app of [b, reopened]) assert.equal(app.messages.some(m =>
      ["sync", "macos_system_sync", "macos_systemzugriff"].includes(m.cmd)), false, "unexpected account operation");
    console.log("PASS", name);
  } catch (error) {
    failures.push(error);
    console.error("FAIL", name, error.message);
  } finally { await tick(); reopened?.close(); b.close(); }
}
console.log(`macOS calendar selection: ${cases.length - failures.length}/${cases.length} passed (synthetic ACK).`);
if (failures.length) throw failures[0];
