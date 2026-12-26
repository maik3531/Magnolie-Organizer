"use strict";

// Refs #382: exercise the real desktop projection, editor, archive and reload.
// The existing harness supplies a DOM and a native-message sink, not a calendar
// implementation or replacement occurrence/deletion functions.
const fs = require("node:fs"), path = require("node:path");
const Module = require("node:module"), assert = require("node:assert/strict");
const canonicalHarness = path.resolve(__dirname, "../../magnolie-organizer-windows/tests/desktop-state-regressions.js");
const harnessPath = fs.existsSync(canonicalHarness) ? canonicalHarness : path.resolve(__dirname, "../../../tests/desktop-state-regressions.js");
const harness = new Module(harnessPath, module);
harness.filename = harnessPath;
harness.paths = Module._nodeModulePaths(path.dirname(harnessPath));
harness._compile(fs.readFileSync(harnessPath, "utf8").split("async function run(web)")[0] +
  "\nmodule.exports={boot,roots};", harnessPath);

const plain = value => JSON.parse(JSON.stringify(value));
const tick = () => new Promise(resolve => setImmediate(resolve));
const first = "2026-12-01", middle = "2026-12-08", later = "2026-12-15";
const base = {
  id: "legacy-series-382", uid: "legacy-series-uid-382", titel: "Synthetic multiple-time series",
  datum: first, zeit: "09:00", endZeit: "10:00", ort: "Synthetic room", notiz: "Preserve this note",
  wiederholung: { art: "weekly", bis: "" },
  icsZusatzTermine: [first, middle, later].map(datum => ({ datum, zeit: "15:00" }))
};
const fixture = changes => ({ termine: [{ ...plain(base), ...changes }] });
const master = b => b.t.daten().termine.find(value => value.id === base.id);
const occurrences = (b, day) => b.t.termineAm(day, true).filter(value => value.id === base.id);
const clocks = (b, day) => Array.from(occurrences(b, day), value => value.zeit).sort();
const snapshot = b => JSON.stringify(b.t.daten());

function occurrence(b, day, time) {
  const found = occurrences(b, day).filter(value => value.zeit === time);
  assert.equal(found.length, 1, `Expected one selected occurrence at ${day} ${time}`);
  return found[0];
}

function open(b, day = middle, time = "15:00") {
  const selected = occurrence(b, day, time);
  b.t.oeffneTerminBlatt(selected, day);
  const action = b.w.document.querySelector("#tb-vorkommen-loeschen");
  assert.ok(action, `Single-occurrence action missing for ${day} ${time}`);
  return { selected, action };
}

async function remove(b, day = middle, time = "15:00", { accept = true, replacement = null } = {}) {
  const { selected, action } = open(b, day, time);
  action.click();
  if (replacement) {
    const toggle = b.w.document.querySelector("#tb-ersatz-an");
    assert.ok(toggle && !toggle.checked, "Replacement must be opt-in");
    toggle.checked = true;
    toggle.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    b.t.setzeDatumswert(b.w.document.querySelector("#tb-ersatz-datum"), replacement.datum);
    b.w.document.querySelector("#tb-ersatz-zeit").value = replacement.zeit;
  }
  b.w.document.querySelector(accept ? "#dialog-ja" : "#dialog-nein").click();
  await tick();
  return selected;
}

function assertPreciseDeletion(b, day, time) {
  const current = master(b), trash = b.t.daten().papierkorb.at(-1);
  assert.equal(b.t.daten().termine.filter(value => value.id === base.id).length, 1, "Master removed or duplicated");
  assert.equal(current.uid, base.uid, "Series UID changed");
  assert.deepEqual(plain(current.wiederholung), base.wiederholung);
  assert.deepEqual(plain(current.icsZusatzTermine), base.icsZusatzTermine, "Additional starts changed");
  assert.equal(current.icsAusnahmen.length, 0, "Whole-date exclusion removed another clock");
  assert.deepEqual(plain(current.icsAusnahmeTermine), [{ datum: day, zeit: time }]);
  assert.equal(b.t.daten().tombstones?.termine?.length || 0, 0, "Single action created a series tombstone");
  assert.equal(trash.parent_id, base.id);
  assert.equal(trash.appointment_occurrence.field, "icsAusnahmeTermine");
  assert.deepEqual(plain(trash.appointment_occurrence.value), { datum: day, zeit: time });
  assert.notEqual(current.icsAusnahmeTermine[0], trash.appointment_occurrence.value, "Archive receipt aliases the live exception");
  assert.deepEqual(plain(trash.eintrag.icsAusnahmeTermine), [], "Archive already contains its newly added exclusion");
  return trash;
}

const cases = [];
const test = (name, data, run) => cases.push({ name, data, run });

test("existing precise exceptions filter base and extra starts", fixture({
  icsAusnahmeTermine: [{ datum: first, zeit: "09:00:00" }, { datum: middle, zeit: "15:00:00" }, { datum: later, zeit: "15:00:01" }]
}), async b => {
  assert.deepEqual(clocks(b, first), ["15:00"]);
  assert.deepEqual(clocks(b, middle), ["09:00"]);
  assert.deepEqual(clocks(b, later), ["09:00", "15:00"], "Different seconds excluded an unrelated start");
});

for (const day of [first, middle]) for (const time of ["09:00", "15:00"]) {
  test(`delete exact ${day} ${time} and restore`, fixture(), async b => {
    await remove(b, day, time);
    const trash = assertPreciseDeletion(b, day, time);
    assert.deepEqual(clocks(b, day), [time === "09:00" ? "15:00" : "09:00"]);
    assert.deepEqual(clocks(b, later), ["09:00", "15:00"], "Later recurrence changed");
    master(b).titel = "Title edited after deletion";
    assert.equal(b.t.ausDemPapierkorb(trash), true);
    assert.equal(master(b).titel, "Title edited after deletion");
    assert.deepEqual(clocks(b, day), ["09:00", "15:00"]);
    assert.equal(b.t.daten().termine.length, 1);
    assert.equal(b.t.daten().papierkorb.length, 0);
  });
}

test("custom additional start without weekly recurrence", fixture({ wiederholung: { art: "none", bis: "" } }), async b => {
  await remove(b);
  assert.deepEqual(clocks(b, first), ["09:00", "15:00"]);
  assert.deepEqual(clocks(b, middle), []);
  assert.deepEqual(clocks(b, later), ["15:00"]);
  assert.equal(master(b).wiederholung.art, "none");
  assert.equal(b.t.ausDemPapierkorb(b.t.daten().papierkorb[0]), true);
  assert.deepEqual(clocks(b, middle), ["15:00"]);
});

test("cancel preserves the complete book", fixture(), async b => {
  const before = snapshot(b);
  await remove(b, middle, "15:00", { accept: false });
  assert.equal(snapshot(b), before);
});

test("stale editor refuses mutation before archive and replacement", fixture(), async b => {
  const { action } = open(b);
  action.click();
  master(b).titel = "Concurrent change";
  const before = snapshot(b);
  b.w.document.querySelector("#dialog-ja").click();
  await tick();
  assert.equal(snapshot(b), before);
  assert.deepEqual(clocks(b, middle), ["09:00", "15:00"]);
});

test("projection from before a master change cannot acquire a fresh action", fixture(), async b => {
  const selected = occurrence(b, middle, "15:00");
  master(b).titel = "Native update before editor opened";
  const before = snapshot(b);
  b.t.oeffneTerminBlatt(selected, middle);
  assert.equal(b.w.document.querySelector("#tb-vorkommen-loeschen"), null);
  assert.equal(snapshot(b), before);
});

test("projection from a previously opened book cannot affect an identical new book", fixture(), async b => {
  const selected = occurrence(b, middle, "15:00");
  b.w.App.init({ daten: fixture(), neu: false, regional: { language: "en", timeZone: "UTC" } });
  const before = snapshot(b);
  b.t.oeffneTerminBlatt(selected, middle);
  assert.equal(b.w.document.querySelector("#tb-vorkommen-loeschen"), null);
  assert.equal(snapshot(b), before);
});

test("own timezone change between projection and opening holds the action", fixture(), async b => {
  const selected = occurrence(b, middle, "15:00");
  b.t.daten().einstellungen.regional.timeZone = "Europe/Berlin";
  const before = snapshot(b);
  b.t.oeffneTerminBlatt(selected, middle);
  assert.equal(b.w.document.querySelector("#tb-vorkommen-loeschen"), null);
  assert.equal(snapshot(b), before);
});

test("own timezone change during confirmation refuses mutation", fixture(), async b => {
  const { action } = open(b);
  action.click();
  b.t.daten().einstellungen.regional.timeZone = "Europe/Berlin";
  const before = snapshot(b);
  b.w.document.querySelector("#dialog-ja").click();
  await tick();
  assert.equal(snapshot(b), before);
  assert.equal(b.t.daten().papierkorb.length, 0);
});

test("read-only master exposes no delete action", fixture({ icsReadOnly: true }), async b => {
  b.t.oeffneTerminBlatt(occurrence(b, middle, "15:00"), middle);
  assert.equal(b.w.document.querySelector("#tb-vorkommen-loeschen"), null);
  assert.equal(b.w.document.querySelector("#tb-loeschen"), null);
});

test("complex legacy representation holds the precise single action", fixture({ icsKomplex: true }), async b => {
  const before = snapshot(b);
  b.t.oeffneTerminBlatt(occurrence(b, middle, "15:00"), middle);
  assert.equal(b.w.document.querySelector("#tb-vorkommen-loeschen"), null);
  assert.equal(snapshot(b), before);
});

test("unprojected master cannot acquire exact single action", fixture(), async b => {
  b.t.oeffneTerminBlatt(master(b), first);
  assert.equal(b.w.document.querySelector("#tb-vorkommen-loeschen"), null);
});

test("serialized or forged occurrence cannot acquire projection identity", fixture(), async b => {
  const selected = plain(occurrence(b, middle, "15:00"));
  b.t.oeffneTerminBlatt(selected, middle);
  assert.equal(b.w.document.querySelector("#tb-vorkommen-loeschen"), null);
  selected.zeit = "13:00";
  b.t.oeffneTerminBlatt(selected, middle);
  assert.equal(b.w.document.querySelector("#tb-vorkommen-loeschen"), null);
});

test("old projected selection cannot delete twice", fixture(), async b => {
  const selected = await remove(b);
  const before = snapshot(b);
  b.t.oeffneTerminBlatt(selected, middle);
  const action = b.w.document.querySelector("#tb-vorkommen-loeschen");
  if (action) {
    action.click();
    b.w.document.querySelector("#dialog-ja").click();
    await tick();
  }
  assert.equal(snapshot(b), before);
});

test("archive roundtrip preserves the exact receipt and restores after reload", fixture(), async (b, web) => {
  await remove(b);
  b.t.speichereJetzt();
  const saved = b.saves().at(-1);
  assert.ok(saved && saved.text, "No serialized book reached the native save sink");
  const payload = JSON.parse(saved.text);
  assert.deepEqual(payload.termine[0].icsAusnahmeTermine, [{ datum: middle, zeit: "15:00" }]);
  assert.deepEqual(payload.papierkorb[0].appointment_occurrence.value, { datum: middle, zeit: "15:00" });
  const reopened = await harness.exports.boot(web, payload);
  try {
    assert.deepEqual(clocks(reopened, middle), ["09:00"]);
    assert.equal(reopened.t.ausDemPapierkorb(reopened.t.daten().papierkorb[0]), true);
    assert.deepEqual(clocks(reopened, middle), ["09:00", "15:00"]);
    assert.equal(reopened.t.daten().termine.length, 1);
  } finally { reopened.close(); }
});

test("restore keeps other precise and date exceptions", fixture({ icsAusnahmen: ["2026-12-22"] }), async b => {
  await remove(b);
  await remove(b, later);
  master(b).titel = "Preserve edit";
  assert.equal(b.t.ausDemPapierkorb(b.t.daten().papierkorb[0]), true);
  assert.equal(master(b).titel, "Preserve edit");
  assert.deepEqual(plain(master(b).icsAusnahmen), ["2026-12-22"]);
  assert.deepEqual(plain(master(b).icsAusnahmeTermine), [{ datum: later, zeit: "15:00" }]);
  assert.deepEqual(clocks(b, middle), ["09:00", "15:00"]);
  assert.deepEqual(clocks(b, later), ["09:00"]);
  assert.deepEqual(clocks(b, "2026-12-22"), []);
});

test("existing date-only receipt still restores after a provider ETag update", fixture({
  icsZusatzTermine: [], syncQuellen: { cal: { id: "same", etag: "old" } }
}), async b => {
  await remove(b, middle, "09:00");
  const trash = b.t.daten().papierkorb[0];
  assert.equal(trash.appointment_occurrence.field, "icsAusnahmen");
  master(b).syncQuellen.cal.etag = "new";
  assert.equal(b.t.ausDemPapierkorb(trash), true);
  assert.equal(master(b).syncQuellen.cal.etag, "new", "Restore overwrote refreshed provider metadata");
  assert.deepEqual(clocks(b, middle), ["09:00"]);
  assert.equal(b.t.daten().termine.length, 1);
});

test("new precise receipt holds after changed provider mapping metadata", fixture({
  syncQuellen: { cal: { id: "same", etag: "old" } }
}), async b => {
  await remove(b);
  const trash = b.t.daten().papierkorb[0];
  assert.equal(trash.appointment_occurrence.field, "icsAusnahmeTermine");
  master(b).syncQuellen.cal.etag = "new";
  const before = snapshot(b);
  assert.equal(b.t.ausDemPapierkorb(trash), false);
  assert.equal(snapshot(b), before);
});

test("restore holds own timezone change and resumes in the original zone", fixture(), async b => {
  await remove(b);
  const trash = b.t.daten().papierkorb[0];
  b.t.daten().einstellungen.regional.timeZone = "Europe/Berlin";
  const before = snapshot(b);
  assert.equal(b.t.ausDemPapierkorb(trash), false);
  assert.equal(snapshot(b), before);
  b.t.daten().einstellungen.regional.timeZone = "UTC";
  assert.equal(b.t.ausDemPapierkorb(trash), true);
  assert.deepEqual(clocks(b, middle), ["09:00", "15:00"]);
});

for (const change of ["rule", "readonly", "source", "zone", "missing"]) {
  test(`restore holds changed master ${change}`, fixture(), async b => {
    await remove(b);
    const trash = b.t.daten().papierkorb[0];
    if (change === "rule") master(b).wiederholung.art = "daily";
    if (change === "readonly") master(b).icsReadOnly = true;
    if (change === "source") master(b).syncKalenderUid = "different-provider";
    if (change === "zone") master(b).icsAnzeigeZeitzone = "Europe/Berlin";
    if (change === "missing") b.t.daten().termine = [];
    const before = snapshot(b);
    assert.equal(b.t.ausDemPapierkorb(trash), false);
    assert.equal(snapshot(b), before, "Held restore changed or duplicated data");
  });
}

test("missing receipt cannot restore a whole series", fixture(), async b => {
  await remove(b);
  const trash = plain(b.t.daten().papierkorb[0]);
  delete trash.appointment_occurrence;
  const before = snapshot(b);
  assert.equal(b.t.ausDemPapierkorb(trash), false);
  assert.equal(snapshot(b), before);
});

test("forged receipt cannot remove a pre-existing exclusion", fixture({
  icsAusnahmeTermine: [{ datum: middle, zeit: "09:00" }]
}), async b => {
  await remove(b);
  const forged = plain(b.t.daten().papierkorb[0]);
  forged.appointment_occurrence.value = { datum: middle, zeit: "09:00" };
  const before = snapshot(b);
  assert.equal(b.t.ausDemPapierkorb(forged), false);
  assert.equal(snapshot(b), before);
});

test("equivalent second spelling restores exactly one exclusion", fixture(), async b => {
  await remove(b);
  master(b).icsAusnahmeTermine[0].zeit = "15:00:00";
  assert.equal(b.t.ausDemPapierkorb(b.t.daten().papierkorb[0]), true);
  assert.deepEqual(clocks(b, middle), ["09:00", "15:00"]);
});

test("duplicate equal exclusions make restore ambiguous", fixture(), async b => {
  await remove(b);
  master(b).icsAusnahmeTermine.push({ datum: middle, zeit: "15:00:00" });
  const before = snapshot(b);
  assert.equal(b.t.ausDemPapierkorb(b.t.daten().papierkorb[0]), false);
  assert.equal(snapshot(b), before);
});

test("restore does not remove a different second", fixture(), async b => {
  await remove(b);
  master(b).icsAusnahmeTermine.push({ datum: middle, zeit: "15:00:01" });
  assert.equal(b.t.ausDemPapierkorb(b.t.daten().papierkorb[0]), true);
  assert.deepEqual(plain(master(b).icsAusnahmeTermine), [{ datum: middle, zeit: "15:00:01" }]);
  assert.deepEqual(clocks(b, middle), ["09:00", "15:00"]);
});

for (const raw of ["EXDATE:20261208T150000", "EXDATE;VALUE=DATE:20261208", "EXDATE;TZID=Europe/Berlin:20261208T150000"]) {
  test(`mixed raw ${raw} does not grant a structured single action`, fixture({ icsRoundtrip: [raw] }), async b => {
    const before = snapshot(b);
    b.t.oeffneTerminBlatt(occurrence(b, middle, "15:00"), middle);
    assert.equal(b.w.document.querySelector("#tb-vorkommen-loeschen"), null);
    assert.equal(snapshot(b), before);
  });
}

test("non-temporal raw metadata retains the exact single action", fixture({
  icsRoundtrip: ["X-LEGACY-FIXTURE-382:preserve"]
}), async b => {
  await remove(b);
  assert.deepEqual(plain(master(b).icsRoundtrip), ["X-LEGACY-FIXTURE-382:preserve"]);
  assert.deepEqual(clocks(b, middle), ["09:00"]);
  assert.equal(b.t.ausDemPapierkorb(b.t.daten().papierkorb[0]), true);
  assert.deepEqual(clocks(b, middle), ["09:00", "15:00"]);
});

for (const [kind, start, day] of [
  ["gap", "2027-03-21", "2027-03-28"],
  ["fold", "2026-10-18", "2026-10-25"]
]) {
  test(`Berlin daylight-saving ${kind} holds ambiguous clock but permits a valid neighbor`, fixture({
    datum: start, icsZusatzTermine: [{ datum: day, zeit: "02:30" }, { datum: day, zeit: "03:30" }]
  }), async b => {
    b.t.daten().einstellungen.regional.timeZone = "Europe/Berlin";
    const before = snapshot(b);
    b.t.oeffneTerminBlatt(occurrence(b, day, "02:30"), day);
    assert.equal(b.w.document.querySelector("#tb-vorkommen-loeschen"), null);
    assert.equal(snapshot(b), before);
    await remove(b, day, "03:30");
    assert.deepEqual(plain(master(b).icsAusnahmeTermine), [{ datum: day, zeit: "03:30" }]);
    assert.deepEqual(clocks(b, day), ["02:30", "09:00"]);
    assert.equal(b.t.ausDemPapierkorb(b.t.daten().papierkorb[0]), true);
    assert.deepEqual(clocks(b, day), ["02:30", "03:30", "09:00"]);
  });
}

test("multiday selection excludes its original start rather than the clicked day", fixture({ endDatum: "2026-12-03" }), async b => {
  const selected = await remove(b, "2026-12-09");
  assert.equal(selected.datum, middle);
  assert.deepEqual(plain(master(b).icsAusnahmeTermine), [{ datum: middle, zeit: "15:00" }]);
  for (const day of [middle, "2026-12-09", "2026-12-10"]) assert.deepEqual(clocks(b, day), ["09:00"]);
  assert.equal(b.t.ausDemPapierkorb(b.t.daten().papierkorb[0]), true);
  for (const day of [middle, "2026-12-09", "2026-12-10"]) assert.deepEqual(clocks(b, day), ["09:00", "15:00"]);
});

test("midnight additional occurrence is selectable the next day without daytime ghosts", fixture({
  endZeit: "11:00", icsZusatzTermine: [...base.icsZusatzTermine, { datum: middle, zeit: "23:30" }]
}), async b => {
  assert.deepEqual(clocks(b, middle), ["09:00", "15:00", "23:30"]);
  assert.deepEqual(clocks(b, "2026-12-09"), ["23:30"], "Only the midnight-crossing additional occurrence reaches the next day");
  const selected = await remove(b, "2026-12-09", "23:30");
  assert.equal(selected.datum, middle);
  assert.equal(selected.endDatum, "2026-12-09");
  assert.equal(selected.endZeit, "01:30");
  assert.deepEqual(plain(master(b).icsAusnahmeTermine), [{ datum: middle, zeit: "23:30" }]);
  assert.deepEqual(clocks(b, middle), ["09:00", "15:00"]);
  assert.deepEqual(clocks(b, "2026-12-09"), []);
  assert.equal(b.t.ausDemPapierkorb(b.t.daten().papierkorb[0]), true);
  assert.deepEqual(clocks(b, middle), ["09:00", "15:00", "23:30"]);
  assert.deepEqual(clocks(b, "2026-12-09"), ["23:30"]);
});

for (const [kind, start, day, time, expectedEnd] of [
  ["two-hour source before DST", "2027-03-27", "2027-03-28", "03:30", "05:30"],
  ["one-hour source across DST", "2027-03-28", "2027-03-29", "15:00", "16:00"]
]) {
  test(`Berlin additional duration uses own zone: ${kind}`, {
    ...fixture({ datum: start, zeit: "01:30", endZeit: "03:30", icsZusatzTermine: [{ datum: day, zeit: time }] }),
    einstellungen: { regional: { timeZone: "Europe/Berlin" } }
  }, async b => {
    assert.equal(b.t.daten().einstellungen.regional.timeZone, "Europe/Berlin");
    const selected = occurrence(b, day, time);
    assert.equal(selected.endZeit, expectedEnd, "Duration changed with the source DST transition or process host timezone");
    assert.equal(selected.endDatum, "");
    await remove(b, day, time);
    assert.deepEqual(clocks(b, day), []);
    assert.equal(b.t.ausDemPapierkorb(b.t.daten().papierkorb[0]), true);
    assert.equal(occurrence(b, day, time).endZeit, expectedEnd);
  });
}

test("replacement preserves duration and restores together with its exception", fixture(), async b => {
  await remove(b, middle, "15:00", { replacement: { datum: "2026-12-09", zeit: "14:30" } });
  const replacement = b.t.daten().termine.find(value => value.id !== base.id);
  assert.ok(replacement);
  assert.notEqual(replacement.uid, base.uid);
  assert.equal(replacement.wiederholung.art, "none");
  assert.equal(replacement.datum, "2026-12-09");
  assert.equal(replacement.zeit, "14:30");
  assert.equal(replacement.endZeit, "15:30");
  assert.equal(replacement.ort, base.ort);
  assert.equal(replacement.notiz, base.notiz);
  assert.equal(replacement.sync, false);
  assert.deepEqual(clocks(b, middle), ["09:00"]);
  assert.equal(b.t.ausDemPapierkorb(b.t.daten().papierkorb[0]), true);
  assert.equal(b.t.daten().termine.length, 1);
  assert.deepEqual(clocks(b, middle), ["09:00", "15:00"]);
});

for (const change of ["edited", "provider"]) {
  test(`replacement restore holds ${change} replacement`, fixture(), async b => {
    await remove(b, middle, "15:00", { replacement: { datum: "2026-12-09", zeit: "14:30" } });
    const replacement = b.t.daten().termine.find(value => value.id !== base.id);
    assert.ok(replacement);
    if (change === "edited") replacement.titel = "Keep edited replacement";
    else replacement.syncKalenderUid = "replacement-provider";
    const before = snapshot(b);
    assert.equal(b.t.ausDemPapierkorb(b.t.daten().papierkorb[0]), false);
    assert.equal(snapshot(b), before);
  });
}

test("invalid replacement fails before mutation", fixture(), async b => {
  const before = snapshot(b);
  await remove(b, middle, "15:00", { replacement: { datum: "", zeit: "14:30" } });
  assert.equal(snapshot(b), before);
});

test("exception capacity refuses new deletion without losing an existing value", fixture({
  icsAusnahmeTermine: Array.from({ length: 256 }, (_, day) => ({
    datum: new Date(Date.UTC(2028, 0, 1 + day)).toISOString().slice(0, 10), zeit: "15:00"
  }))
}), async b => {
  b.t.oeffneTerminBlatt(occurrence(b, middle, "15:00"), middle);
  const before = snapshot(b), action = b.w.document.querySelector("#tb-vorkommen-loeschen");
  if (action) {
    action.click();
    b.w.document.querySelector("#dialog-ja").click();
    await tick();
  }
  assert.equal(snapshot(b), before);
  assert.deepEqual(clocks(b, middle), ["09:00", "15:00"]);
});

test("disabled recycle bin keeps the exact action and explicit permanent confirmation", {
  ...fixture(), einstellungen: { papierkorb: { an: false } }
}, async b => {
  const { action } = open(b);
  action.click();
  assert.match(b.w.document.querySelector("#dialog-text").textContent, /Recycle bin disabled.*permanently/);
  b.w.document.querySelector("#dialog-ja").click();
  await tick();
  assert.equal(b.t.daten().papierkorb.length, 0);
  assert.deepEqual(plain(master(b).icsAusnahmeTermine), [{ datum: middle, zeit: "15:00" }]);
  assert.deepEqual(clocks(b, middle), ["09:00"]);
  assert.equal(b.t.daten().termine.length, 1);
});

(async () => {
  const results = [];
  for (const web of harness.exports.roots) for (const item of cases) {
    if (process.env.MAGNOLIE_LEGACY_CASE && !item.name.includes(process.env.MAGNOLIE_LEGACY_CASE)) continue;
    let b;
    try {
      const data = plain(item.data), ownZone = data.einstellungen?.regional?.timeZone;
      // The shared harness normally supplies a UTC native init payload. Keep an
      // explicit own-zone fixture independent of the test process host zone.
      b = await harness.exports.boot(web, data, !ownZone);
      if (ownZone) b.w.App.init({ daten: data, neu: false, regional: { language: "en", timeZone: ownZone } });
      await item.run(b, web);
      results.push({ platform: web.includes("-windows/") ? "Windows" : "Linux", name: item.name, passed: true });
    } catch (error) {
      results.push({ platform: web.includes("-windows/") ? "Windows" : "Linux", name: item.name,
        passed: false, error: error.stack || String(error) });
    } finally { if (b) b.close(); }
  }
  const failures = results.filter(result => !result.passed);
  console.log(JSON.stringify({ issue: 382, runtime: `Node ${process.version}`, sourceHost: "JSDOM; actual desktop sources",
    nativeProviderAcceptance: false, passed: results.length - failures.length, total: results.length, results }, null, 2));
  if (failures.length) process.exitCode = 1;
})().catch(error => { console.error(error); process.exitCode = 1; });
