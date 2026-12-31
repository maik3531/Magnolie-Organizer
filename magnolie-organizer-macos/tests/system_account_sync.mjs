import assert from "node:assert/strict";
import fs from "node:fs";
import { boot, tick } from "./ui_harness.mjs";

// Actual projected Organizer UI. Provider outcomes, save ACK and final native
// disk verification are synthetic here; XCTest covers the native ledger path.
let checks = 0;
const clone = value => JSON.parse(JSON.stringify(value));
const equal = (a, b, label) => { assert.deepEqual(clone(a), clone(b), label); checks++; };
const ok = (value, label) => { assert.ok(value, label); checks++; };
const selection = { sourceUID: "macos-events:Zml4dHVyZQ==", kind: "events", start: "2026-01-01", end: "2027-01-01" };
const source = { uid: selection.sourceUID, art: "events", name: "Synthetic calendar", systemSyncFields: true, readOnly: false };
const contacts = { uid: "macos-contacts:Ym9vaw==", art: "contacts", name: "Synthetic contacts", systemSyncFields: true, readOnly: true };
const reminders = { uid: "macos-reminders:bGlzdA==", art: "reminders", name: "Synthetic reminders", systemSyncFields: true, readOnly: false };
const exportPath = process.env.MACOS_BETA_SYSTEM_SYNC_UI_FIXTURE;
const fixture = JSON.parse(fs.readFileSync(exportPath ??
  new URL("../Tests/BetaCoreTests/Fixtures/system-account-sync-ui.json", import.meta.url), "utf8"));
const swiftExport = exportPath === undefined ? undefined : { version: fixture.version, sources: {}, acknowledged: 0 };
function swiftRows() {
  assert.equal(fixture.version, 1);
  assert.equal(fixture.provenance, "fresh-swift-core-synthetic-inputs");
  assert.ok(!Object.hasOwn(fixture, "rows") && Array.isArray(fixture.snapshots));
  const evidence = { events: ["nativeCalendarImport", "nativeSystemRecord"],
    reminders: ["nativeReminderImport", "nativeReminderRecord"], contacts: ["nativeContactImport", "nativeContactRecord"] };
  assert.deepEqual(fixture.snapshots.map(s => s.source.kind).sort(), Object.keys(evidence).sort());
  return fixture.snapshots.flatMap(({ source, records, excluded }) => {
    const { kind, sourceUID, fingerprint } = source;
    assert.equal(source.version, 1);
    assert.match(sourceUID, new RegExp(`^macos-${kind}:\\S+$`));
    assert.match(fingerprint, /\S/);
    assert.ok(Array.isArray(records) && records.length > 0 && Array.isArray(excluded), kind);
    swiftExport.sources[kind] = { sourceUID, records: records.length, excluded: excluded.length, acknowledged: 0 };
    const identifiers = new Set();
    const [importKey, rawKey] = evidence[kind];
    return records.map(({ identifier, sourceFingerprint, canonicalRecord, nativeFields }) => {
      assert.match(identifier, /\S/);
      assert.ok(!identifiers.has(identifier), `Duplicate ${kind} identifier`);
      identifiers.add(identifier);
      assert.equal(sourceFingerprint, fingerprint);
      const metadata = canonicalRecord[importKey], raw = canonicalRecord[rawKey];
      assert.equal(metadata.sourceUID, sourceUID);
      assert.equal(metadata.identifier, identifier);
      assert.equal(raw.identifier, identifier);
      if (kind === "events") assert.equal(raw.sourceUID, sourceUID);
      assert.ok(nativeFields && typeof nativeFields === "object" && !Array.isArray(nativeFields));
      assert.deepEqual(raw.fields, nativeFields);
      return { kind, sourceUID, canonicalRecord };
    });
  });
}
const rows = swiftExport ? swiftRows() : fixture.rows;
function preserves(required, proposed, path = "book") {
  if (Array.isArray(required)) {
    assert.ok(Array.isArray(proposed), path); assert.equal(proposed.length, required.length, path);
    required.forEach((value, index) => preserves(value, proposed[index], path + "[" + index + "]"));
  } else if (required && typeof required === "object") {
    assert.ok(proposed && typeof proposed === "object" && !Array.isArray(proposed), path);
    for (const [key, value] of Object.entries(required)) { assert.ok(Object.hasOwn(proposed, key), path + "." + key); preserves(value, proposed[key], path + "." + key); }
  } else assert.deepEqual(proposed, required, path);
}

async function context(locale = "en") {
  const b = await boot(process.argv[2]), seen = new Set();
  b.pump = async (save = true) => {
    for (let step = 0; step < 6; step++) {
      for (const message of [...b.messages]) if (message.cmd === "speichern" && !seen.has(message.id)) {
        seen.add(message.id); b.w.MacBeta.receive("gespeichert", { id: message.id, ok: save, fehler: save ? "" : "Synthetic save failure" });
      }
      await tick();
    }
  };
  b.w.MacBeta.receive("init", { daten: {
    termine: [{ id: "existing-event", uid: "existing-event-uid", titel: "Existing event", datum: "2026-11-01", zeit: "10:00", dauer: 60, futureEvent: { retain: true } }],
    aufgaben: [{ id: "existing-task", titel: "Existing task", kinder: [], futureTask: { retain: true } }],
    kontakte: [{ id: "existing-contact", vorname: "Existing", nachname: "Contact", futureContact: { retain: true } }],
    notizen: [{ id: "existing-note", titel: "Existing note", text: "Retain me", futureNote: { retain: true } }],
    futureRoot: { retain: true }, einstellungen: { allgemein: { handbuchHinweisGezeigt: true } }
  }, neu: false, regional: { language: locale, timeZone: "UTC" } });
  b.t.speichereJetzt(); await b.pump();
  b.starts = () => b.messages.filter(message => message.cmd === "macos_system_sync");
  b.start = async (value = selection) => {
    b.w.App.macOSBetaStartSystemSync(value); await b.pump();
    const request = b.starts().at(-1); ok(request, "A valid manual source start reaches the native command");
    equal(b.w.App.macOSBetaAdmitSystemSync(request.requestId, JSON.stringify(b.t.daten())),
      { ok: true, requestId: request.requestId, epoch: b.t.daten().syncEpoch }, "Admission matches the actual current saved model");
    return request;
  };
  b.page = () => {
    b.t.oeffneEinstellungen(); b.w.document.getElementById("einst-tab-sync").click();
    const status = b.messages.filter(message => message.cmd === "eds_status").at(-1);
    b.w.MacBeta.receive("edsStatus", { requestId: status.requestId, macos: true, verfuegbar: true, buchOk: true,
      systemAccountSyncImplemented: true, permissions: { events: "authorized", contacts: "authorized", reminders: "authorized" },
      kalender: [source, reminders], adressbuecher: [contacts], fehler: "" });
    return b.w.document.getElementById("macos-system-sync");
  };
  return b;
}

for (const locale of ["en", "de"]) {
  const b = await context(locale);
  try {
    const before = JSON.stringify(b.t.daten()), page = b.page();
    ok(page, "Real settings contain a separate native field-sync section");
    ok(page.textContent.includes(locale === "de" ? "Feldsynchronisation" : "field synchronization"), "The new section is localized: " + locale);
    ok(page.textContent.includes(locale === "de" ? "nicht exportiert" : "not sent"), "Bounded write scope is explained: " + locale);
    ok(page.textContent.includes(locale === "de" ? "atomar" : "atomically"), "Apple comparison/save limitation is explicit: " + locale);
    equal(b.w.document.getElementById("macos-system-sync-source").options.length, 4, "Calendar, contact and reminder source capabilities are separate from copy/read-only labels");
    equal([b.starts().length, JSON.stringify(b.t.daten())], [0, before], "Rendering and discovery grant no authority and mutate no book");
    b.w.document.getElementById("sync-jetzt").click(); await b.pump();
    equal(b.starts().length, 1, "Actual sync button uses the bounded native request once");
    equal(b.starts()[0].sourceUID, source.uid, "Selected native source is carried unchanged");
  } finally { b.close(); }
}

{
  const b = await context();
  try {
    b.t.daten().futureRoot.pending = "before start";
    b.w.App.macOSBetaStartSystemSync(selection); b.w.App.macOSBetaStartSystemSync(selection); await tick();
    equal(b.starts(), [], "No system account read/write is dispatched before the initial save ACK");
    await b.pump(); equal(b.starts().length, 1, "Duplicate starts share one pending save/request");
    const request = b.starts()[0];
    equal(b.w.document.body.inert, true, "The native phase locks ordinary editing");
    assert.throws(() => b.w.App.macOSBetaAdmitSystemSync(request.requestId, JSON.stringify({ ...b.t.daten(), futureRoot: {} })), /saved book/); checks++;
    b.w.MacBeta.receive("macOSBetaSystemSyncFinished", { requestId: "stale", ok: true });
    equal(b.w.document.body.inert, true, "A stale native completion cannot unlock the active request");
    b.w.MacBeta.receive("macOSBetaSystemSyncFinished", { requestId: request.requestId, ok: false, fehler: "Synthetic cancelled native consent" });
    equal([b.w.document.body.inert, b.w.App.macOSBetaSystemSyncBusy()], [false, false], "Native consent cancellation releases controls");
    ok(b.w.document.getElementById("zettel").textContent.includes("cancelled native consent"), "Consent cancellation is not a success");
  } finally { b.close(); }
}

for (const kind of ["events", "contacts", "reminders"]) {
  const b = await context();
  try {
    const selected = kind === "events" ? selection : { sourceUID: kind === "contacts" ? contacts.uid : reminders.uid, kind };
    const request = await b.start(selected), before = clone(b.t.daten()), candidate = clone(before);
    const key = kind === "events" ? "termine" : kind === "contacts" ? "kontakte" : "aufgaben";
    const field = kind === "contacts" ? "vorname" : "titel";
    candidate[key][0][field] = "Native supported field change";
    const runID = "synthetic-run-" + kind;
    const prepared = b.w.App.macOSBetaPrepareSystemSync(request.requestId, runID, JSON.stringify(candidate));
    equal(b.t.daten(), before, "Candidate normalization probe does not mutate the current book: " + kind);
    let finished = false;
    const completion = b.w.App.macOSBetaCommitSystemSync(request.requestId, runID, prepared.text).then(value => { finished = true; return value; });
    await tick(); equal(finished, false, "Commit awaits the actual save ACK: " + kind);
    equal(b.t.daten()[key][0][field], "Native supported field change", "Candidate is visible in the current model while awaiting its save: " + kind);
    equal(b.w.document.body.inert, true, "Save ACK alone has not released the native transaction: " + kind);
    await b.pump(); const receipt = await completion;
    equal([receipt.ok, receipt.requestId, receipt.runID], [true, request.requestId, runID], "UI returns a correlated save receipt: " + kind);
    equal(b.w.document.body.inert, true, "Independent native disk verification is still required: " + kind);
    const after = clone(b.t.daten()); after[key][0][field] = before[key][0][field];
    equal(after, before, "Other domains, local IDs and future fields survive: " + kind);
    b.w.MacBeta.receive("macOSBetaSystemSyncFinished", { requestId: request.requestId, ok: true });
    equal(b.w.document.body.inert, false, "Only final correlated native verification unlocks: " + kind);
    ok(b.w.document.getElementById("zettel").textContent.includes("saved and verified"), "Success appears after final native confirmation: " + kind);
  } finally { b.close(); }
}

for (const row of rows) {
  const b = await context();
  try {
    const selected = row.kind === "events" ? { ...selection } : { sourceUID: row.kind === "contacts" ? contacts.uid : reminders.uid, kind: row.kind };
    if (swiftExport) selected.sourceUID = row.sourceUID;
    const request = await b.start(selected), before = clone(b.t.daten()), candidate = clone(before);
    if (swiftExport) assert.deepEqual([request.kind, request.sourceUID], [row.kind, row.sourceUID]);
    const key = row.kind === "events" ? "termine" : row.kind === "contacts" ? "kontakte" : "aufgaben";
    const id = crypto.randomUUID();
    candidate[key].push({ ...clone(row.canonicalRecord), id, uid: id, sync: false, syncQuellen: {}, syncKalenderUid: "", geaendert: Date.now(),
      ...(row.kind === "reminders" ? { elternUid: "", reihenfolge: before.aufgaben.filter(task => !task.elternUid).length } : {}) });
    const prepared = b.w.App.macOSBetaPrepareSystemSync(request.requestId, "fixture-" + row.kind, JSON.stringify(candidate));
    preserves(candidate, JSON.parse(prepared.text)); checks++;
    equal(b.t.daten(), before, "Real copy-derived candidate remains a nonmutating preflight: " + row.kind);
    const completion = b.w.App.macOSBetaCommitSystemSync(request.requestId, "fixture-" + row.kind, prepared.text);
    await b.pump(); const receipt = await completion;
    equal([receipt.ok, b.t.daten()[key].length, b.t.daten()[key].at(-1).id], [true, before[key].length + 1, id], "Source-shaped first adoption survives the actual normalizer and ACK: " + row.kind);
    if (row.kind === "contacts") {
      equal(b.t.daten().jahrestage, before.jahrestage, "Contact-only birthday adoption creates no calendar anniversary or implicit name link");
      equal(b.t.daten().kontakte.at(-1).geburtstag, swiftExport ? row.canonicalRecord.geburtstag : "--02-29",
        swiftExport ? "Swift contact birthday survives the sync candidate" : "Yearless leap birthday survives the sync candidate");
    }
    if (swiftExport) {
      swiftExport.sources[row.kind].acknowledged++;
      swiftExport.acknowledged++;
    }
  } finally { b.close(); }
}
if (swiftExport) {
  for (const result of Object.values(swiftExport.sources)) assert.equal(result.acknowledged, result.records);
}

{
  const b = await context();
  try {
    const request = await b.start(), before = clone(b.t.daten()), candidate = clone(before);
    candidate.termine[0].ort = "x".repeat(1001);
    const prepared = b.w.App.macOSBetaPrepareSystemSync(request.requestId, "invalid-field-probe", JSON.stringify(candidate));
    assert.throws(() => preserves(candidate, JSON.parse(prepared.text)), /ort/); checks++;
    equal(b.t.daten(), before, "Changed existing records undergo the real normalizer probe before any candidate is applied");
    equal(b.messages.filter(message => message.cmd === "speichern").at(-1).text, JSON.stringify(before), "A rejected planned field has no result-save message");
  } finally { b.close(); }
}

{
  const b = await context();
  try {
    const request = await b.start(), candidate = clone(b.t.daten()); candidate.termine[0].titel = "Pending native result";
    const prepared = b.w.App.macOSBetaPrepareSystemSync(request.requestId, "nack-run", JSON.stringify(candidate));
    const rejected = assert.rejects(b.w.App.macOSBetaCommitSystemSync(request.requestId, "nack-run", prepared.text), /saving was not confirmed/);
    await b.pump(false); await rejected; checks++;
    equal(b.t.daten().termine[0].titel, "Pending native result", "Save NACK does not invent rollback of an applied result");
    b.w.MacBeta.receive("macOSBetaSystemSyncFinished", { requestId: request.requestId, ok: false, fehler: "Synthetic retained journal" });
    b.t.speichereJetzt(); await b.pump();
    await b.start(); equal(b.t.daten().termine.length, 1, "A later explicit retry saves/rechecks the same candidate without duplicating records");
  } finally { b.close(); }
}

{
  const b = await context();
  try {
    const request = await b.start(), before = clone(b.t.daten()), candidate = clone(before); candidate.termine[0].titel = "Rendered later";
    const prepared = b.w.App.macOSBetaPrepareSystemSync(request.requestId, "renderer-run", JSON.stringify(candidate));
    const original = b.w.MagnolieAppearance; b.w.MagnolieAppearance = { ...original, update() { throw new Error("Synthetic renderer failure"); } };
    const completion = b.w.App.macOSBetaCommitSystemSync(request.requestId, "renderer-run", prepared.text);
    await b.pump(); const receipt = await completion; b.w.MagnolieAppearance = original;
    equal([receipt.ok, receipt.renderingFailed], [true, true], "Renderer failure does not lose the previously registered real save ACK");
    equal([b.t.daten().termine[0].titel, b.t.daten().notizen], ["Rendered later", before.notizen], "Rendered failure retains applied and unrelated data");
  } finally { b.close(); }
}

{
  const b = await context();
  try {
    b.t.daten().futureRoot.pending = "force an outstanding initial save";
    b.w.App.macOSBetaStartSystemSync(selection); await tick();
    b.t.oeffneTerminBlatt(null, "2026-11-01");
    const input = b.w.document.getElementById("tb-titel"); input.value = "Late editor draft"; input.dispatchEvent(new b.w.Event("input", { bubbles: true }));
    await b.pump(); equal(b.starts(), [], "An editor opened while saving blocks the subsequent native request");
    equal([input.isConnected, input.value], [true, "Late editor draft"], "Late draft is retained");
  } finally { b.close(); }
}

{
  const b = await context();
  try {
    b.t.daten().futureRoot.pending = "save failure before native start";
    b.w.App.macOSBetaStartSystemSync(selection); await b.pump(false);
    equal([b.starts(), b.w.App.macOSBetaSystemSyncBusy(), b.w.document.body.inert], [[], false, false], "Initial save NACK starts no provider operation and frees the UI");
    b.t.speichereJetzt(); await b.pump();
    const request = await b.start({ ...selection, action: "revoke" });
    equal(request.action, "revoke", "Revocation is a distinct native action, never an imported permission flag");
    const before = clone(b.t.daten());
    b.w.MacBeta.receive("macOSBetaSystemSyncFinished", { requestId: request.requestId, ok: true, revoked: true });
    equal(b.t.daten(), before, "Revoking native authority does not delete local entries");
  } finally { b.close(); }
}

for (const choice of ["Cancel", "Discard"]) {
  const b = await context();
  try {
    b.t.oeffneTerminBlatt(null, "2026-11-01");
    const input = b.w.document.getElementById("tb-titel"); input.value = "Pre-existing editor draft"; input.dispatchEvent(new b.w.Event("input", { bubbles: true }));
    b.w.App.macOSBetaStartSystemSync(selection);
    const button = [...b.w.document.querySelectorAll("#aenderungen-schleier button")].find(item => item.textContent === choice);
    ok(button, "Existing unsaved-editor guard is used for " + choice); button.click(); await b.pump();
    equal(b.starts().length, choice === "Cancel" ? 0 : 1, "Outer guard finishes before native synchronization: " + choice);
    if (choice === "Cancel") equal([input.isConnected, input.value], [true, "Pre-existing editor draft"], "Cancelled sync preserves the real editor draft");
  } finally { b.close(); }
}

{
  const b = await context();
  try {
    b.w.MacBeta.send({ cmd: "sicherung_wiederherstellen", pfad: "synthetic-restore.json", kennwort: "" }, "hostTest");
    b.w.App.macOSBetaStartSystemSync(selection); await b.pump();
    equal(b.starts(), [], "An active native restore blocks a stale system-sync entry");
  } finally { b.close(); }
}

{
  const b = await context();
  try {
    const request = await b.start(), candidate = clone(b.t.daten()); candidate.termine[0].titel = "Provider result";
    b.t.daten().termine[0].titel = "Concurrent local change";
    assert.throws(() => b.w.App.macOSBetaPrepareSystemSync(request.requestId, "changed-run", JSON.stringify(candidate)), /current book changed/); checks++;
    equal(b.t.daten().termine[0].titel, "Concurrent local change", "Programmatic concurrent changes are never overwritten by a late native candidate");
    const beforeStarts = b.messages.length;
    b.w.App.macOSBetaStartNoteImport(); b.w.App.macOSBetaStartCalendarImport(); b.w.App.macOSBetaStartContactImport(); b.w.App.macOSBetaStartReminderImport();
    await tick(); equal(b.messages.length, beforeStarts, "Other native copy/import entry points are blocked during sync");
  } finally { b.close(); }
}
// The native scheduler offers exact disk bytes. These tests run the generated
// UI; native grant selection and provider behavior are deliberately not mocked
// into authority here. A UI receipt by itself authorizes no provider write.
{
  const b = await context();
  try {
    const requestId = "automatic-unchanged", input = JSON.stringify(b.t.daten());
    const prior = { messages: b.messages.length, toast: b.w.document.getElementById("zettel").textContent,
      status: b.w.document.getElementById("macos-beta-status").textContent,
      open: b.w.document.getElementById("macos-beta-capabilities").open };
    equal(b.w.App.macOSBetaAutomaticSystemSyncReady(), true, "Read-only automatic preflight admits an idle initialized UI");
    equal(b.w.App.macOSBetaBeginAutomaticSystemSync(requestId, input),
      { ok: true, requestId, epoch: b.t.daten().syncEpoch }, "Quiet automatic admission matches the native disk input");
    equal([b.w.App.macOSBetaSystemSyncBusy(), b.w.document.body.inert], [true, true], "Automatic admission reserves the ordinary transaction lock");
    equal(b.w.App.macOSBetaAutomaticSystemSyncReady(), false, "Read-only preflight blocks while another transaction is active");
    equal(b.w.App.macOSBetaAdmitSystemSync(requestId, input),
      { ok: true, requestId, epoch: b.t.daten().syncEpoch }, "Automatic admission enters the existing exact-input contract");
    equal(b.w.App.macOSBetaBeginAutomaticSystemSync("overlapping", input),
      { ok: false, requestId: "overlapping", deferred: true }, "A second automatic offer cannot replace an active request");
    b.w.MacBeta.receive("macOSBetaSystemSyncFinished", { requestId: "old-request", ok: true, unchanged: true });
    equal([b.w.App.macOSBetaSystemSyncBusy(), b.w.document.body.inert], [true, true], "Stale automatic completion cannot release another request");
    b.w.MacBeta.receive("macOSBetaSystemSyncFinished", { requestId, ok: true, unchanged: true });
    equal([b.w.App.macOSBetaSystemSyncBusy(), b.w.document.body.inert], [false, false], "Unchanged automatic completion releases the lock");
    equal(b.w.App.macOSBetaAutomaticSystemSyncReady(), true, "A completed unchanged run leaves the next read-only preflight available");
    equal({ messages: b.messages.length, toast: b.w.document.getElementById("zettel").textContent,
      status: b.w.document.getElementById("macos-beta-status").textContent,
      open: b.w.document.getElementById("macos-beta-capabilities").open }, prior,
      "Unchanged automatic runs send no save/bridge messages and leave notices and panels untouched");
    equal(JSON.stringify(b.t.daten()), input, "Unchanged automatic run preserves every book byte");
  } finally { b.close(); }
}

{
  const b = await context();
  try {
    const requestId = "automatic-cancel-for-import", input = JSON.stringify(b.t.daten());
    const notice = { toast: b.w.document.getElementById("zettel").textContent,
      status: b.w.document.getElementById("macos-beta-status").textContent,
      open: b.w.document.getElementById("macos-beta-capabilities").open };
    ok(b.w.App.macOSBetaBeginAutomaticSystemSync(requestId, input).ok, "Automatic cancellation setup reserves the idle UI");
    b.w.MacBeta.receive("macOSBetaSystemSyncFinished", { requestId, ok: false, deferred: true });
    equal([b.w.App.macOSBetaSystemSyncBusy(), b.w.document.body.inert, b.w.App.macOSBetaAutomaticSystemSyncReady()],
      [false, false, true], "A correlated native deferral releases the automatic reservation");
    equal({ toast: b.w.document.getElementById("zettel").textContent,
      status: b.w.document.getElementById("macos-beta-status").textContent,
      open: b.w.document.getElementById("macos-beta-capabilities").open }, notice,
      "Cancellation for a manual action changes no status, toast or panel");
    b.w.App.macOSBetaStartCalendarImport(); await b.pump();
    equal(b.messages.filter(message => message.cmd === "macos_kalender_importieren").length, 1,
      "The real manual calendar-copy starter can proceed after automatic cancellation");
    equal(JSON.stringify(b.t.daten()), input, "Yielding to a manual import changes no book data");
  } finally { b.close(); }
}

{
  const b = await context();
  try {
    const input = JSON.stringify(b.t.daten());
    ok(b.w.App.macOSBetaBeginAutomaticSystemSync("cancelled-offer", input).ok, "First native offer is admitted");
    b.w.MacBeta.receive("macOSBetaSystemSyncFinished", { requestId: "cancelled-offer", ok: false, deferred: true });
    ok(b.w.App.macOSBetaBeginAutomaticSystemSync("current-offer", input).ok, "A later independent offer can be admitted");
    b.w.MacBeta.receive("macOSBetaSystemSyncFinished", { requestId: "cancelled-offer", ok: false, deferred: true });
    equal([b.w.App.macOSBetaSystemSyncBusy(), b.w.document.body.inert, b.w.App.macOSBetaAutomaticSystemSyncReady()],
      [true, true, false], "Late cancellation of a prior offer cannot unlock the current transaction");
    equal(b.w.App.macOSBetaAdmitSystemSync("current-offer", input).ok, true,
      "The current offer keeps its exact saved-input admission after a stale cancellation");
    b.w.MacBeta.receive("macOSBetaSystemSyncFinished", { requestId: "current-offer", ok: false, deferred: true });
    equal(b.w.App.macOSBetaAutomaticSystemSyncReady(), true, "Only the matching cancellation restores readiness");
  } finally { b.close(); }
}

for (const outcome of ["saved", "error", "conflict"]) {
  const b = await context();
  try {
    const requestId = "automatic-" + outcome, toast = b.w.document.getElementById("zettel").textContent;
    const input = JSON.stringify(b.t.daten());
    ok(b.w.App.macOSBetaBeginAutomaticSystemSync(requestId, input).ok, "Automatic result setup: " + outcome);
    if (outcome === "saved") {
      const candidate = clone(b.t.daten()); candidate.termine[0].titel = "Automatically synchronized value";
      const prepared = b.w.App.macOSBetaPrepareSystemSync(requestId, "automatic-run", JSON.stringify(candidate));
      let completed = false;
      const committed = b.w.App.macOSBetaCommitSystemSync(requestId, "automatic-run", prepared.text).then(value => { completed = true; return value; });
      await tick(); equal(completed, false, "Automatic result still waits for the real save ACK");
      await b.pump(); const receipt = await committed;
      equal([receipt.ok, b.w.document.body.inert], [true, true], "Save ACK still leaves final native verification pending");
      b.w.MacBeta.receive("macOSBetaSystemSyncFinished", { requestId, ok: true, bericht: "Synthetic final disk verification" });
      ok(b.w.document.getElementById("macos-beta-status").textContent.includes("Synthetic final disk verification"), "Automatic save reports its native verification in the existing nonmodal status");
      equal(b.t.daten().termine[0].titel, candidate.termine[0].titel, "The automatic path commits through the same actual model");
    } else if (outcome === "error") {
      b.w.MacBeta.receive("macOSBetaSystemSyncFinished", { requestId, ok: false, fehler: "Synthetic automatic provider error; journal retained" });
      equal(b.w.document.getElementById("macos-beta-status").textContent,
        "Synthetic automatic provider error; journal retained", "Automatic failure stays visible without a dialog");
      equal(JSON.stringify(b.t.daten()), input, "Automatic failure does not mutate an uncommitted book");
    } else {
      b.w.MacBeta.receive("macOSBetaSystemSyncFinished", { requestId, ok: true, unchanged: true,
        needsAttention: true, bericht: "Synthetic conflict retained" });
      equal(b.w.document.getElementById("macos-beta-status").textContent,
        "Synthetic conflict retained", "An unchanged conflicting source reports its conflict without claiming a save");
    }
    equal([b.w.App.macOSBetaSystemSyncBusy(), b.w.document.body.inert, b.w.document.getElementById("zettel").textContent],
      [false, false, toast], "Automatic completion frees the UI without a toast: " + outcome);
  } finally { b.close(); }
}

for (const blocked of ["dirty-model", "save-in-flight", "save-queued", "clean-editor", "dirty-editor", "settings", "modal", "closing", "restore", "locked", "file-import", "invalid-input"]) {
  const b = await context();
  try {
    let input = JSON.stringify(b.t.daten()), importPreparation;
    if (blocked === "dirty-model") b.t.daten().futureRoot.pending = "Unsaved local edit";
    if (blocked === "save-in-flight") { b.t.daten().futureRoot.pending = "Pending ACK"; b.t.speichereJetzt(); input = JSON.stringify(b.t.daten()); }
    if (blocked === "save-queued") b.t.planeSpeichern();
    if (blocked === "clean-editor" || blocked === "dirty-editor") {
      b.t.oeffneTerminBlatt(null, "2026-11-01");
      if (blocked === "dirty-editor") {
        const title = b.w.document.getElementById("tb-titel"); title.value = "Unsubmitted editor text";
        title.dispatchEvent(new b.w.Event("input", { bubbles: true }));
      }
    }
    if (blocked === "settings") b.t.oeffneEinstellungen();
    if (blocked === "modal") b.t.oeffneSuche("kalender");
    if (blocked === "closing") b.t.speichereJetzt(true);
    if (blocked === "restore") b.w.MacBeta.send({ cmd: "sicherung_wiederherstellen", pfad: "synthetic-restore.json", kennwort: "" }, "hostTest");
    if (blocked === "locked") b.w.MacBeta.receive("init", { gesperrt: true, daten: null, neu: false });
    if (blocked === "file-import") {
      // Start the real asynchronous importer but do not deliver its native
      // mutation snapshot. Its pending state must block automatic admission.
      importPreparation = b.w.App.macOSBetaPrepareFileImport("ics");
      importPreparation.catch(() => {});
      await tick();
    }
    if (blocked === "invalid-input") input = "{invalid JSON";
    const before = { model: JSON.stringify(b.t.daten()), messages: b.messages.length,
      toast: b.w.document.getElementById("zettel").textContent,
      status: b.w.document.getElementById("macos-beta-status").textContent,
      dialogs: [...b.w.document.querySelectorAll('[role="dialog"]')].map(item => [item.id, item.textContent]),
      title: b.w.document.getElementById("tb-titel")?.value };
    const requestId = "automatic-blocked-" + blocked;
    equal(b.w.App.macOSBetaAutomaticSystemSyncReady(), ["dirty-model", "invalid-input"].includes(blocked),
      "Read-only preflight rejects busy UI but leaves exact disk comparison to admission: " + blocked);
    equal(b.w.App.macOSBetaBeginAutomaticSystemSync(requestId, input),
      { ok: false, requestId, deferred: true }, "Automatic admission quietly defers: " + blocked);
    equal(b.w.App.macOSBetaSystemSyncBusy(), false, "A deferred offer reserves no transaction: " + blocked);
    equal({ model: JSON.stringify(b.t.daten()), messages: b.messages.length,
      toast: b.w.document.getElementById("zettel").textContent,
      status: b.w.document.getElementById("macos-beta-status").textContent,
      dialogs: [...b.w.document.querySelectorAll('[role="dialog"]')].map(item => [item.id, item.textContent]),
      title: b.w.document.getElementById("tb-titel")?.value }, before,
      "Deferral neither saves nor dismisses nor changes the current UI: " + blocked);
  } finally { b.close(); }
}

{
  const b = await boot(process.argv[2]);
  try {
    const before = b.messages.length;
    equal(b.w.App.macOSBetaAutomaticSystemSyncReady(), false, "Read-only preflight waits for initialization");
    equal(b.w.App.macOSBetaBeginAutomaticSystemSync("before-init", "{}"),
      { ok: false, requestId: "before-init", deferred: true }, "Automatic admission waits for initialization");
    equal(b.messages.length, before, "Waiting for initialization emits no request");
  } finally { b.close(); }
}

{
  const previous = await context();
  let saved;
  try { saved = JSON.stringify(previous.t.daten()); } finally { previous.close(); }
  const reopened = await boot(process.argv[2]);
  try {
    reopened.w.MacBeta.receive("init", { daten: JSON.parse(saved), neu: false,
      regional: { language: "en", timeZone: "UTC" } });
    await tick();
    const requestId = "automatic-after-restart", before = reopened.messages.length;
    equal(reopened.w.App.macOSBetaBeginAutomaticSystemSync(requestId, saved),
      { ok: true, requestId, epoch: reopened.t.daten().syncEpoch },
      "An ordinary restart admits the exact previously saved book without a manual save or settings action");
    equal(reopened.messages.length, before, "Restart admission does not write or request permission from the UI");
    reopened.w.MacBeta.receive("macOSBetaSystemSyncFinished", { requestId, ok: true, unchanged: true });
    equal(reopened.w.document.body.inert, false, "An unchanged restart check releases the UI");
  } finally { reopened.close(); }
  const migrated = await boot(process.argv[2]);
  try {
    const legacy = JSON.parse(saved); delete legacy.customOrganizer;
    const legacyDisk = JSON.stringify(legacy);
    migrated.w.MacBeta.receive("init", { daten: legacy, neu: false,
      regional: { language: "en", timeZone: "UTC" } });
    await tick();
    const before = migrated.messages.length;
    equal(migrated.w.App.macOSBetaBeginAutomaticSystemSync("migration", legacyDisk),
      { ok: false, requestId: "migration", deferred: true },
      "A restart that really normalized a legacy book waits for its ordinary save");
    equal(migrated.messages.length, before, "Migration deferral never forces a hidden save");
  } finally { migrated.close(); }
}

{
  const b = await context();
  try {
    b.t.daten().einstellungen.sync.beimStart = true;
    b.t.daten().einstellungen.sync.kalenderUid = selection.sourceUID;
    b.t.daten().einstellungen.sync.kalenderUids = [selection.sourceUID];
    b.t.starteSync(true);
    equal(b.starts(), [], "Imported desktop scheduling/selection flags cannot authorize an automatic Apple request");
    b.t.speichereJetzt(); await b.pump();
    const requestId = "automatic-editor-race", input = JSON.stringify(b.t.daten());
    ok(b.w.App.macOSBetaBeginAutomaticSystemSync(requestId, input).ok, "Automatic race setup admits a quiet UI");
    b.t.oeffneEinstellungen();
    assert.throws(() => b.w.App.macOSBetaPrepareSystemSync(requestId, "late-settings", input), /current book changed/); checks++;
    equal(b.w.document.getElementById("einstellungen-schleier").classList.contains("verborgen"), false,
      "A settings window opened after admission is never closed by the scheduler");
    b.w.MacBeta.receive("macOSBetaSystemSyncFinished", { requestId, ok: false, fehler: "Synthetic UI race" });
    equal(b.w.App.macOSBetaSystemSyncBusy(), false, "An aborted automatic race still releases its reservation");
  } finally { b.close(); }
}
// Native grants can outlive source discovery and system permissions. Exercise
// the actual controls, not just the programmatic "revoke" start.
for (const [mode, locale] of [["denied", "de"], ["missing", "en"], ["failed", "de"]]) {
  for (const target of [source, contacts, reminders]) {
    const b = await context(locale);
    try {
      const before = clone(b.t.daten()), doc = b.w.document;
      const active = target === source ? reminders : source;
      const get = id => doc.getElementById(id);
      const removal = () => get("macos-system-sync-revoke-source");
      const button = () => get("macos-system-sync-revoke");
      const refresh = () => get("macos-system-refresh").click();
      const respond = payload => b.w.MacBeta.receive("edsStatus", {
        requestId: b.messages.filter(m => m.cmd === "eds_status").at(-1).requestId,
        macos: true, ...payload
      });
      b.page();
      assert.equal(removal().disabled, true, "Discovery alone does not grant permission");
      assert.equal(button().disabled, true);
      refresh();
      const reply = mode === "failed" ? { systemAccountSyncImplemented: false, fehler: "Synthetic provider failure" } :
        { systemAccountSyncImplemented: true, permissions: { [target.art]: mode === "denied" ? "denied" : "authorized" },
          kalender: mode === "missing" ? [active] : [], adressbuecher: [] };
      respond({ ...reply, systemSyncSourceUIDs: [target.uid, active.uid, target.uid, "", null, "unrelated:unsupported"] });
      assert.deepEqual([...removal().options].map(option => option.value), ["", target.uid, active.uid]);
      assert.equal(removal().value, "");
      assert.equal(button().disabled, true, "Never default to removing the first grant");
      assert.ok(![...get("macos-system-sync-source").options].some(option => option.value === target.uid));
      if (mode === "missing") {
        const runSource = get("macos-system-sync-source");
        runSource.value = active.uid;
        runSource.dispatchEvent(new b.w.Event("change", { bubbles: true }));
        assert.equal(b.w.MacBetaSystemAccounts.syncSelection()?.sourceUID, active.uid);
      }
      assert.equal(get("sync-jetzt").disabled, mode !== "missing");
      assert.notEqual(b.w.MacBetaSystemAccounts.syncSelection()?.sourceUID, target.uid);
      const select = () => {
        removal().value = target.uid;
        removal().dispatchEvent(new b.w.Event("change", { bubbles: true }));
        assert.equal(button().disabled, false);
      };
      select();
      const stale = button();
      refresh();
      stale.click();
      assert.equal(button().disabled, true);
      respond({ ...reply, systemSyncSourceUIDs: [active.uid, target.uid] });
      assert.equal(removal().value, "");
      assert.equal(button().disabled, true);
      stale.click();
      assert.equal(b.starts().length, 0, "A removed control cannot revoke after refresh");
      select();
      button().click();
      await b.pump();
      assert.equal(b.starts().length, 1);
      const request = b.starts()[0];
      assert.deepEqual([request.action, request.sourceUID, request.kind, request.start, request.end],
        ["revoke", target.uid, target.art, "", ""]);
      assert.equal(b.messages.some(m => m.cmd === "macos_systemzugriff"), false, "No authorization prompt on revoke");
      assert.ok(b.messages.filter(m => m.cmd === "eds_status" && m.requestId).every(m => m.requestId.startsWith("macos-settings:")));
      assert.equal(b.w.App.macOSBetaAdmitSystemSync(request.requestId, JSON.stringify(b.t.daten())).ok, true);
      b.w.MacBeta.receive("macOSBetaSystemSyncFinished", { requestId: request.requestId, ok: true, revoked: true });
      assert.equal(b.w.App.macOSBetaSystemSyncBusy(), false);
      assert.deepEqual(clone(b.t.daten()), before, "Removing a grant never removes or changes copied entries");
      b.t.oeffneEinstellungen(); get("einst-tab-sync").click();
      respond({ ...reply, systemSyncSourceUIDs: [active.uid] });
      assert.deepEqual([...removal().options].map(option => option.value), ["", active.uid]);
      assert.equal(button().disabled, true);
    } finally { b.close(); }
  }
}
console.log("REVOKE786 denied=3 missing=3 failed=3 synthetic");

console.log(JSON.stringify({ issue: 786, actualProjectedUIChecks: checks, locales: ["en", "de"],
  sourceShapedFixture: fixture.provenance, swiftExport, syntheticProviderAndDiskReceipts: true, nativeExecution: false }));
