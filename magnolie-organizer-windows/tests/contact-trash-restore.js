"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs"), path = require("node:path"), Module = require("node:module");
const harnessPath = path.join(__dirname, "desktop-state-regressions.js");
const harness = new Module(harnessPath, module);
harness.filename = harnessPath;
harness.paths = Module._nodeModulePaths(__dirname);
harness._compile(fs.readFileSync(harnessPath, "utf8").split("async function run(web)")[0] +
  "\nmodule.exports={boot,roots};", harnessPath);

const tick = () => new Promise(resolve => setImmediate(resolve));
const phone = { id: "phone", uid: "phone-contact", vorname: "Phone original",
  telefonWerteStand: { deviceId: "notes:22222222-2222-4222-8222-222222222222",
    fingerprint: "a".repeat(64), uid: "synthetic-lookup",
    fields: { telefone: [{ art: "mobil", wert: "111" }] } } };
const keep = { id: "keep", uid: "other-contact", vorname: "Other contact" };
const appointment = { id: "appointment", uid: "appointment-uid", titel: "Appointment", datum: "2026-12-10", kontaktId: phone.id };
const task = { id: "task", uid: "task-uid", titel: "Task", kontaktId: phone.id };
const anniversary = { id: "anniversary", uid: "anniversary-uid", name: "Synthetic anniversary",
  datum: "2001-12-10", typ: "anniversary", kontaktId: phone.id };
const button = (parent, title) => [...parent.querySelectorAll("button")].find(node => node.textContent === title);
const providerSource = "nextcloud-addressbook:https://dav.fixture.invalid/contacts/";
const otherSource = "nextcloud-addressbook:https://dav.fixture.invalid/other/";

async function providerRequest(book) {
  book.t.starteSync(true);
  await tick();
  if (!book.messages.some(message => message.cmd === "sync")) book.ack();
  await tick();
  const request = book.messages.find(message => message.cmd === "sync");
  assert.ok(request);
  return request;
}

async function checkProviderReadback(web, concurrent) {
  const { boot } = harness.exports;
  const uid = "restored-contact", time = Date.now() - 60_000;
  const current = { [providerSource]: { id: "restored-row", etag: '"observed"' } };
  const other = { [otherSource]: { id: "other-book-row", etag: '"other"' } };
  const card = { id: "local-contact", uid, vorname: "Restored contact", sync: true, syncQuellen: current };
  const stale = { uid, zeit: time, syncQuellen: { ...current, ...other } };
  const detached = { uid, zeit: time, syncQuellen: { [providerSource]: { id: "detached-row", etag: '"detached"' } } };
  const cleanup = { uid, zeit: time, syncQuellen: { [providerSource]: { id: "cleanup-row", etag: '"cleanup"' } },
    kontaktDuplikat: { source: providerSource, keeperId: "restored-row", contentHash: "b".repeat(64) } };
  const book = await boot(web, { kontakte: [card], geloescht: { kontakte: [stale, detached, cleanup] },
    einstellungen: { sync: { adressbuchUid: providerSource }, papierkorb: { an: true, tage: 7 } } });
  let saved;
  try {
    const request = await providerRequest(book);
    assert.deepEqual(request.daten.geloescht.kontakte.map(mark => Object.keys(mark.syncQuellen)),
      [[providerSource, otherSource], [providerSource], [providerSource]], "Loading a book must not mix source bindings");
    const result = JSON.parse(JSON.stringify(request.daten));
    result.geloescht.kontakte[0].syncQuellen = other;
    result.kontakte[0].syncQuellen[providerSource].etag = '"newly-read"';
    if (concurrent) {
      const doc = book.w.document;
      const view = book.t.kontaktKarte(book.t.daten().kontakte[0]);
      doc.body.append(view);
      button(view, "Delete").click();
      doc.querySelector("#dialog-ja").click();
      await tick();
      const snapshot = book.messages.find(message => message.cmd === "mutations_snapshot");
      assert.equal(snapshot?.reason, "pre-contact-delete");
      book.w.App.mutationsSnapshot({ token: snapshot.token, ok: true });
      await tick();
      assert.equal(book.t.daten().kontakte.length, 0);
    }
    book.w.App.syncFertig({ ...result, ok: true, requestId: request.requestId });
    await tick();
    book.t.speichereJetzt();
    saved = JSON.parse(book.ack().text);
  } finally { book.close(); }
  const reopened = await boot(web, saved);
  try {
    const request = await providerRequest(reopened);
    assert.equal(request.daten.kontakte.length, concurrent ? 0 : 1);
    const marks = request.daten.geloescht.kontakte;
    const actual = marks.flatMap(mark => Object.values(mark.syncQuellen).map(source => source.id)).sort();
    const expected = ["cleanup-row", "detached-row", "other-book-row", ...(concurrent ? ["restored-row"] : [])];
    assert.deepEqual(actual, expected, "The saved response dropped or duplicated an independent provider deletion");
    assert.deepEqual(marks.find(mark => mark.kontaktDuplikat)?.kontaktDuplikat, cleanup.kontaktDuplikat);
    if (concurrent) assert.equal(marks.find(mark => mark.syncQuellen[providerSource]?.id === "restored-row").syncQuellen[providerSource].etag,
      '"observed"', "Late synchronization must not change the new deletion's observed revision");
  } finally { reopened.close(); }
}

async function checkLegacyDeletionWithSharedUid(web) {
  const { boot } = harness.exports;
  const uid = "shared-contact", time = Date.now() - 60_000;
  const bound = { id: "card-a", uid, sync: true, vorname: "Bound card",
    syncQuellen: { [providerSource]: { id: "provider-a", etag: '"a1"' } } };
  const legacy = { id: "card-b", uid, sync: true, vorname: "Unbound card" };
  const marks = [{ uid, zeit: time, syncQuellen: bound.syncQuellen }, { uid, zeit: time - 60_000 }];
  const book = await boot(web, { kontakte: [], geloescht: { kontakte: marks }, papierkorb: [
    { id: "trash-a", art: "contact", name: bound.vorname, geloescht: marks[0].zeit, eintrag: bound },
    { id: "trash-b", art: "contact", name: legacy.vorname, geloescht: marks[1].zeit, eintrag: legacy }
  ], einstellungen: { sync: { adressbuchUid: providerSource }, papierkorb: { an: true, tage: 7 } } });
  let saved;
  try {
    book.t.oeffneEinstellungen();
    const doc = book.w.document;
    doc.querySelector("#einst-tab-sicherheit").click();
    const row = [...doc.querySelectorAll(".pk-zeile")].find(node => node.textContent.includes(bound.vorname));
    button(row, "Restore").click();
    await tick();
    book.t.speichereJetzt();
    saved = JSON.parse(book.ack().text);
  } finally { book.close(); }
  const reopened = await boot(web, saved);
  try {
    const request = await providerRequest(reopened);
    assert.deepEqual(request.daten.kontakte.map(card => card.id), [bound.id]);
    assert.deepEqual(Array.from(reopened.t.daten().papierkorb, item => item.eintrag.id), [legacy.id]);
    assert.deepEqual(request.daten.geloescht.kontakte.map(mark =>
      [mark.uid, mark.zeit, mark.syncQuellen, mark.kontaktUidUngeklaert]),
    [[uid, marks[1].zeit, {}, true]], "A distinct legacy UID-only deletion must survive without authorizing removal");
  } finally { reopened.close(); }
}

async function check(web, mode) {
  const { boot } = harness.exports;
  const manual = mode.startsWith("manual");
  const legacyProvider = mode === "legacy-provider";
  const provider = mode === "queued-provider" || legacyProvider;
  const synced = mode === "synced" || provider;
  const changed = mode === "confirmed-changed" || mode === "manual-bulk-changed";
  const trashDisabled = mode === "bulk-trash-disabled";
  const trashFull = mode === "bulk-trash-full";
  const trashFits = mode === "bulk-trash-fits";
  const providerMapping = provider && !legacyProvider
    ? { syncQuellen: { [providerSource]: { id: "provider-record", etag: '"original"', eigen: true } } } : {};
  const b = await boot(web, { kontakte: [{ ...phone, sync: synced, ...providerMapping }, keep], termine: [appointment], aufgaben: [task],
    jahrestage: [anniversary], einstellungen: { papierkorb: { an: true, tage: manual ? 7 : 0,
      kontaktNurEndgueltigFragen: manual || synced }, ...(provider ? { sync: { adressbuchUid: providerSource } } : {}) } });
  let saved;
  try {
    const doc = b.w.document;
    const contact = b.t.daten().kontakte.find(item => item.id === phone.id);
    if (mode.startsWith("bulk") || mode.startsWith("manual-bulk")) {
      b.t.oeffneDruckvorschau(contact, "adressen");
      const chooser = doc.querySelector("#druck-schleier");
      if (mode === "manual-bulk-changed" || trashDisabled || trashFull || trashFits) {
        button(chooser, "All").click();
        assert.equal(chooser.querySelectorAll(".druck-auswahl input:checked").length, 2);
      }
      button(chooser, "Delete selection").click();
    } else {
      const card = b.t.kontaktKarte(contact);
      doc.body.append(card);
      button(card, "Delete").click();
    }
    assert.equal(doc.querySelector("#dialog-schleier").classList.contains("verborgen"), manual);
    if (!manual) doc.querySelector("#dialog-ja").click();
    await tick();
    if (b.saves().length) b.ack();
    const snapshot = b.messages.find(message => message.cmd === "mutations_snapshot");
    assert.equal(snapshot?.reason, "pre-contact-delete");
    if (mode === "manual-stale") b.t.daten().einstellungen.papierkorb.kontaktNurEndgueltigFragen = false;
    if (trashDisabled) b.t.daten().einstellungen.papierkorb.an = false;
    if (trashFull || trashFits) {
      b.t.daten().papierkorb = Array.from({ length: trashFull ? 2999 : 2998 }, (_, i) => ({
        id: `protected-${i}`, art: "contact", name: `Archived ${i}`, geloescht: Date.now(),
        eintrag: { id: `archived-${i}`, vorname: `Archived ${i}` }, nur_manuell: true
      }));
    }
    const changedId = mode === "manual-bulk-changed" ? keep.id : phone.id;
    if (changed) b.t.daten().kontakte.find(item => item.id === changedId).vorname = "Edited contact";
    b.w.App.mutationsSnapshot({ token: snapshot.token, ok: true });
    await tick();
    const book = b.t.daten();
    if (trashDisabled || trashFull) {
      assert.deepEqual(Array.from(book.kontakte, item => item.id), [phone.id, keep.id],
        trashFull ? "A full recycle bin made part of the pending move permanent" :
          "Turning off the recycle bin made a pending move permanent");
      assert.equal(book.papierkorb.length, trashFull ? 2999 : 0);
      assert.equal(book.jahrestage[0].kontaktId, phone.id);
      return;
    }
    if (trashFits) {
      assert.equal(book.kontakte.length, 0);
      assert.equal(book.papierkorb.length, 3000);
      assert.deepEqual(new Set(Array.from(book.papierkorb.slice(-2), item => item.eintrag.id)),
        new Set([phone.id, keep.id]));
      return;
    }
    if (changed) {
      assert.deepEqual(Array.from(book.kontakte, item => item.id), [phone.id, keep.id],
        "A pending removal deleted a contact after an edit");
      assert.equal(book.kontakte.find(item => item.id === changedId).vorname, "Edited contact");
      assert.equal(book.papierkorb.length, 0);
      assert.equal(book.jahrestage[0].kontaktId, phone.id);
      b.t.speichereJetzt();
      const persisted = JSON.parse(b.ack().text);
      assert.equal(persisted.kontakte.find(item => item.id === changedId).vorname, "Edited contact");
      assert.equal(persisted.papierkorb.length, 0);
      return;
    }
    if (mode === "manual-stale") {
      assert.equal(book.kontakte.length, 2, "Unconfirmed removal survived a policy change");
      assert.equal(book.papierkorb.length, 0);
      return;
    }
    assert.deepEqual(Array.from(book.kontakte, item => item.id), [keep.id]);
    assert.equal(book.jahrestage.length, 0);
    assert.equal(book.termine[0].kontaktId, "");
    assert.equal(book.aufgaben[0].kontaktId, "");
    assert.equal(book.papierkorb.length, 1);
    b.t.speichereJetzt();
    saved = JSON.parse(b.ack().text);
    assert.equal(saved.papierkorb[0].nur_manuell === true, manual);
    if (manual) {
      saved.papierkorb[0].geloescht = Date.now() - 365 * 86400000;
      saved.einstellungen.papierkorb.kontaktNurEndgueltigFragen = false;
    }
    if (mode === "legacy") delete saved.papierkorb[0].kontakt_zuordnungen;
    else {
      assert.equal(saved.papierkorb[0].kontakt_zuordnungen.jahrestage[0].id, anniversary.id);
      assert.equal(saved.papierkorb[0].kontakt_zuordnungen.termine[0].id, appointment.id);
    }
    if (mode === "relinked") saved.aufgaben[0].kontaktId = keep.id;
    if (mode === "reimported") saved.kontakte.push({ ...phone, id: "new-copy", uid: "new-copy-uid" });
  } finally { b.close(); }
  if (provider) {
    const [mark] = saved.geloescht.kontakte;
    if (legacyProvider) {
      assert.deepEqual(mark.syncQuellen, {});
    } else {
      assert.equal(mark.syncQuellen[providerSource].id, "provider-record");
      mark.syncQuellen[otherSource] = { id: "other-record", etag: '"other"' };
      const detached = { uid: phone.uid, zeit: mark.zeit - 60_000,
        syncQuellen: { [providerSource]: { id: "detached-record", etag: '"detached"' } } };
      const cleanup = { uid: "independent-cleanup", zeit: mark.zeit,
        syncQuellen: { [providerSource]: { id: "redundant-record", etag: '"redundant"' } },
        kontaktDuplikat: { source: providerSource, keeperId: "keeper", contentHash: "b".repeat(64) } };
      saved.geloescht.kontakte.push(detached, cleanup);
    }
    saved.geloescht.kontakte.push({ uid: "unrelated-legacy-contact", zeit: mark.zeit });
    const active = await boot(web, saved);
    try {
      const request = await providerRequest(active);
      assert.equal(request.daten.geloescht.kontakte[0].uid, phone.uid);
      assert.equal(active.t.ausDemPapierkorb(active.t.daten().papierkorb[0]), false,
        "A restore must not race a deletion already handed to the contact provider");
      assert.equal(active.t.daten().papierkorb.length, 1);
      assert.equal(active.t.daten().kontakte.length, 1);
      if (request.transactionId) {
        const interrupted = JSON.parse(active.saves().at(-1).text);
        assert.equal(interrupted.syncMetadaten.nextcloud.ausstehendeTransaktion, request.transactionId);
        const restarted = await boot(web, interrupted);
        try {
          assert.equal(restarted.t.ausDemPapierkorb(restarted.t.daten().papierkorb[0]), false,
            "Restart must not detach a contact from a pending replayable deletion");
          assert.equal(restarted.t.daten().papierkorb.length, 1);
        } finally { restarted.close(); }
      }
    } finally { active.close(); }
  }
  const reopened = await boot(web, saved);
  try {
    const { document } = reopened.w;
    reopened.t.oeffneEinstellungen();
    document.querySelector("#einst-tab-sicherheit").click();
    if (manual) {
      button(document.querySelector("#papierkorb-liste").parentElement, "Empty recycle bin").click();
      assert.equal(document.querySelector("#dialog-ja").textContent, "Delete permanently");
      document.querySelector("#dialog-nein").click();
      await tick();
      assert.equal(reopened.t.daten().papierkorb.length, 1, "The expired, unconfirmed archive must still be restorable");
      if (mode === "manual-purge") {
        button(document.querySelector("#papierkorb-liste").parentElement, "Empty recycle bin").click();
        document.querySelector("#dialog-ja").click();
        await tick();
        reopened.t.speichereJetzt();
        assert.equal(JSON.parse(reopened.ack().text).papierkorb.length, 0);
        return;
      }
    }
    button(document.querySelector("#papierkorb-liste"), "Restore").click();
    const book = reopened.t.daten();
    if (mode === "reimported") {
      assert.equal(book.papierkorb.length, 1, "Restore discarded the archived copy");
      assert.deepEqual(Array.from(book.kontakte, item => item.id), [keep.id, "new-copy"]);
      assert.equal(book.termine[0].kontaktId, "");
      assert.equal(book.jahrestage.length, 0);
      return;
    }
    assert.equal(book.papierkorb.length, 0);
    const restored = book.kontakte.find(item => item.id === phone.id);
    assert.ok(restored);
    assert.equal(restored.telefonWerteStand.uid, phone.telefonWerteStand.uid);
    assert.equal(book.termine[0].kontaktId, mode === "legacy" ? "" : phone.id);
    assert.equal(book.aufgaben[0].kontaktId, mode === "relinked" ? keep.id : mode === "legacy" ? "" : phone.id);
    if (mode !== "legacy") {
      assert.equal(book.jahrestage[0].id, anniversary.id);
      assert.equal(book.jahrestage[0].kontaktId, phone.id);
    }
    reopened.t.speichereJetzt();
    const persisted = JSON.parse(reopened.ack().text);
    assert.equal(persisted.papierkorb.length, 0);
    assert.equal(persisted.aufgaben[0].kontaktId, book.aufgaben[0].kontaktId);
    assert.ok(!reopened.messages.some(message => /^telefon_kontakt/.test(message.cmd)));
    if (provider) {
      const request = await providerRequest(reopened);
      const card = request.daten.kontakte.find(card => card.uid === phone.uid);
      assert.ok(card);
      for (const marks of [persisted.geloescht.kontakte, request.daten.geloescht.kontakte]) {
        if (legacyProvider) {
          assert.deepEqual(marks.map(mark => mark.uid), ["unrelated-legacy-contact"],
            "A restored contact must not retain its UID-only deletion");
        } else {
          assert.equal(card.syncQuellen[providerSource].id, "provider-record");
          assert.deepEqual(new Set(marks.flatMap(mark => Object.values(mark.syncQuellen).map(source => source.id))),
            new Set(["other-record", "detached-record", "redundant-record"]));
          assert.equal(marks[2].kontaktDuplikat.keeperId, "keeper");
          assert.ok(marks.some(mark => mark.uid === "unrelated-legacy-contact"),
            "Another contact's UID-only deletion must be preserved");
        }
      }
    }
  } finally { reopened.close(); }
}

async function settingsAndCapacity(web) {
  const limited = Array.from({ length: 60 }, (_, i) => ({
    id: `other-${i}`, art: "contact", name: `Card ${i}`, geloescht: Date.now(),
    eintrag: { id: `entry-${i}`, vorname: `Card ${i}` }
  }));
  const protectedCard = { id: "pinned", art: "contact", name: "Older protected card",
    geloescht: 1000, eintrag: phone, nur_manuell: true };
  const b = await harness.exports.boot(web, { kontakte: [keep], papierkorb: [protectedCard, ...limited] });
  try {
    const doc = b.w.document;
    b.t.oeffneEinstellungen();
    doc.querySelector("#einst-tab-sicherheit").click();
    const option = () => doc.querySelector("#papierkorb-kontakt-nachfrage");
    assert.equal(option().checked, false);
    option().click();
    b.t.speichereJetzt();
    assert.equal(JSON.parse(b.ack().text).einstellungen.papierkorb.kontaktNurEndgueltigFragen, true);
    const list = doc.querySelector("#papierkorb-liste");
    assert.equal(list.querySelectorAll(".pk-zeile").length, 60);
    button(list, "Show all").click();
    const older = [...list.querySelectorAll(".pk-zeile")].find(row => row.textContent.includes(protectedCard.name));
    assert.ok(button(older, "Restore"));
    doc.querySelector("#papierkorb-an").click();
    assert.equal(option().disabled, true);
    assert.equal(b.t.daten().papierkorb.length, 61);
    const card = b.t.kontaktKarte(b.t.daten().kontakte[0]);
    doc.body.append(card);
    button(card, "Delete").click();
    assert.equal(doc.querySelector("#dialog-schleier").classList.contains("verborgen"), false);
    doc.querySelector("#dialog-nein").click();
    await tick();
    assert.equal(b.t.daten().kontakte.length, 1);
    const attachments = Array.from({ length: 3000 }, (_, i) => ({
      id: `trash-${i}`, art: "attachment", parent_id: "note",
      geloescht: Date.now(), eintrag: { id: `attachment-${i}` }
    }));
    const capped = b.t.normalisiere({ papierkorb: [protectedCard, ...attachments] }).papierkorb;
    assert.equal(capped.length, 3000);
    assert.equal(capped[0].id, "pinned");
    assert.equal(capped[1].id, "trash-1");
  } finally { b.close(); }
}

(async () => {
  for (const web of harness.exports.roots) {
    for (const mode of ["single", "bulk", "relinked", "reimported", "legacy", "synced", "queued-provider", "legacy-provider",
      "manual-single", "manual-bulk", "manual-purge", "manual-stale", "confirmed-changed",
      "manual-bulk-changed", "bulk-trash-disabled", "bulk-trash-full", "bulk-trash-fits"]) await check(web, mode);
    await settingsAndCapacity(web);
    for (const concurrent of [false, true]) await checkProviderReadback(web, concurrent);
    await checkLegacyDeletionWithSharedUid(web);
    console.log("CONTACT TRASH RESTORE AND CONFIRMATION PASSED (21 cases):", web);
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
