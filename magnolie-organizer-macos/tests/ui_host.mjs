import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { boot, tick } from "./ui_harness.mjs";

const root = process.argv[2];
assert.ok(root, "Pass a disposable generated UI directory, never stable product files.");
let assertions = 0;

const a = await boot(root); assertions++;
try {
  const { w, messages, t } = a;
  assert.equal(w.document.title, "Magnolie Organizer macOS"); assertions++;
  assert.ok(w.document.getElementById("buch")); assertions++;
  const panel = w.document.getElementById("macos-beta-capabilities");
  assert.match(panel.querySelector("summary").textContent, /^Magnolie Organizer macOS \d+\.\d+\.\d+$/); assertions++;
  assert.ok(panel.querySelector("#macos-note-file-import")); assertions++;
  const portStatus = panel.querySelector("#macos-beta-status[role='status']");
  assert.ok(portStatus); assertions++;
  assert.equal(panel.querySelectorAll("p").length, 1, "The status is the only descriptive paragraph"); assertions++;
  const nativeMessageCount = messages.length;
  assert.equal(w.MacBeta.send({ cmd: "synthetic-unsupported-command" }, "hostTest"), true); assertions++;
  await tick();
  assert.match(portStatus.textContent, /Not implemented in Magnolie Organizer macOS\. Nothing was changed\.$/); assertions++;
  assert.equal(messages.length, nativeMessageCount); assertions++;
  w.MacBeta.send({ cmd: "speichern", id: 7, text: "{}" }, "hostTest");
  await tick();
  assert.equal(messages.some(m => m.cmd === "speichern"), false); assertions++;
  const original = { termine: [], aufgaben: [{ id: "task", titel: "Synthetic task", futureTask: { keep: 17 } }],
    kontakte: [], notizen: [{ id: "note", titel: "Synthetic note", text: "original", html: "original", futureNote: [true, null] }],
    futureRoot: { opaque: "AA==" }, einstellungen: { allgemein: { handbuchHinweisGezeigt: true } } };
  w.MacBeta.receive("init", { daten: original, neu: false, regional: { language: "en", timeZone: "UTC" } });
  assert.equal(t.daten().futureRoot.opaque, "AA=="); assertions++;
  assert.equal(t.daten().aufgaben[0].futureTask.keep, 17); assertions++;
  assert.equal(JSON.stringify(t.daten().notizen[0].futureNote), "[true,null]"); assertions++;
  const regional = t.daten().einstellungen.regional, priorManagement = regional.timeZoneManagement;
  const contactClockFixture = { id: "timezone-off-fixture", vorname: "Synthetic", nachname: "Clock",
    vcardRoundtrip: ["TZ:Europe/Berlin"] };
  regional.timeZoneManagement = "off";
  assert.equal(t.kontaktKarte(contactClockFixture).querySelector(".kontakt-ortszeit").hidden, true); assertions++;
  regional.timeZoneManagement = "manual";
  assert.equal(t.kontaktKarte(contactClockFixture).querySelector(".kontakt-ortszeit").hidden, false); assertions++;
  regional.timeZoneManagement = priorManagement;
  // Exercise the real attachment dialog and its published native action spelling.
  const image = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4z8AAAAMBAQDJ/pLvAAAAAElFTkSuQmCC";
  t.daten().notizen[0].anhaenge = [{ id: "attachment-action", name: "drawing.png", art: "image", daten: image }];
  await t.wechsel("notizen");
  const attachmentButton = w.document.querySelector(".notiz-anhang-name, .notiz-anhang-bild");
  assert.ok(attachmentButton, "Actual note attachment must render"); assertions++;
  attachmentButton.click(); await tick();
  const attachmentDialog = w.document.getElementById("notiz-anhang-aktion-schleier");
  assert.ok(attachmentDialog); assertions++;
  const saveAttachmentButton = [...attachmentDialog.querySelectorAll("button")].find(button => button.textContent === "Save as…");
  assert.ok(saveAttachmentButton); assertions++;
  saveAttachmentButton.click(); await tick();
  const attachmentRequest = messages.filter(message => message.cmd === "notiz_anhang_datei").at(-1);
  assert.equal(attachmentRequest.aktion, "save"); assertions++;
  assert.equal(attachmentRequest.daten, image); assertions++;
  w.MacBeta.receive("notizAnhangDateiErgebnis", { id: attachmentRequest.id, aktion: "save", ok: false, abgebrochen: true });
  // Render the canonical sections, not a replacement landing page.
  for (const section of ["kalender", "aufgaben", "notizen", "adressen", "jahrestage", "planer", "gesundheit"]) {
    await t.wechsel(section);
    assert.ok(w.document.getElementById("inhalt-links").childNodes.length, section); assertions++;
  }
  t.baueEinstellungen();
  w.document.getElementById("einst-tab-ort").click();
  const beforeZoneNotice = messages.length;
  w.document.getElementById("ort-zeitzonenmanagement").click();
  const zoneNotice = w.document.getElementById("zettel");
  assert.equal(zoneNotice.classList.contains("verborgen"), false); assertions++;
  assert.match(zoneNotice.textContent, /^macOS: native time zone management is unavailable\./); assertions++;
  assert.equal(messages.length, beforeZoneNotice); assertions++;
  w.document.getElementById("einst-tab-sicherheit").click();
  const securityNotice = [...w.document.querySelectorAll(".einst-hinweis")]
    .find(element => element.textContent.includes("Recovery files retain their original encryption state."));
  assert.match(securityNotice?.textContent || "", /^macOS: encryption can be enabled for the current profile only\./); assertions++;
  w.document.getElementById("einst-tab-sync").click();
  const accountPage = w.document.getElementById("einst-seite-sync");
  assert.match(accountPage.textContent, /not full Linux synchronization parity/); assertions++;
  assert.equal(accountPage.querySelector("#sync-jetzt").disabled, true); assertions++;
  assert.equal(accountPage.querySelectorAll("[data-system-access]").length, 3); assertions++;
  assert.ok(messages.some(m => m.cmd === "eds_status")); assertions++;
  assert.doesNotMatch(accountPage.textContent, /sudo apt install/); assertions++;
  const firstStatus = messages.filter(m => m.cmd === "eds_status").at(-1);
  const oldSync = t.daten().einstellungen.sync;
  oldSync.kalenderUids = ["legacy-calendar"]; oldSync.kalenderUid = "legacy-calendar";
  oldSync.adressbuchUid = "legacy-addressbook"; oldSync.futureNative = { keep: 42 };
  w.MacBeta.receive("edsStatus", { requestId: "stale", kalender: [], adressbuecher: [] });
  assert.equal(accountPage.querySelector("#macos-system-refresh").disabled, true); assertions++;
  w.MacBeta.receive("edsStatus", { requestId: firstStatus.requestId, permissions: { events: "denied", reminders: "restricted", contacts: "not_determined" },
    fehler: "macOS events: denied.", kalender: [], adressbuecher: [] });
  assert.equal(accountPage.querySelector("#macos-system-refresh").disabled, false); assertions++;
  assert.equal(oldSync.kalenderUids[0], "legacy-calendar"); assertions++;
  assert.equal(accountPage.querySelector("#macos-system-addressbook").value, "legacy-addressbook"); assertions++;
  accountPage.querySelector('[data-system-access="events"]').click();
  const permission = messages.filter(m => m.cmd === "macos_systemzugriff").at(-1);
  assert.equal(permission.art, "events"); assertions++;
  assert.equal(messages.some(m => m.cmd === "sync"), false); assertions++;
  w.MacBeta.receive("edsStatus", { requestId: permission.requestId, permissions: { events: "authorized" },
    kalender: [{ uid: "macos-events:one", name: "<img onerror='bad()'>", readOnly: true }],
    adressbuecher: [{ uid: "macos-contacts:one", name: "Synthetic contacts" }] });
  assert.equal(accountPage.querySelector("img"), null); assertions++;
  assert.match(accountPage.textContent, /<img onerror/); assertions++;
  const selected = accountPage.querySelector('input[value="macos-events:one"]');
  selected.checked = true; selected.dispatchEvent(new w.Event("change"));
  assert.deepEqual(Array.from(oldSync.kalenderUids), ["legacy-calendar", "macos-events:one"]); assertions++;
  assert.equal(oldSync.kalenderUid, "legacy-calendar"); assertions++;
  const addressBook = accountPage.querySelector("#macos-system-addressbook");
  addressBook.value = "macos-contacts:one"; addressBook.dispatchEvent(new w.Event("change"));
  assert.equal(oldSync.adressbuchUid, "macos-contacts:one"); assertions++;
  assert.equal(oldSync.futureNative.keep, 42); assertions++;
  t.speichereJetzt();
  const sourceSave = messages.filter(m => m.cmd === "speichern").at(-1);
  assert.equal(JSON.parse(sourceSave.text).einstellungen.sync.adressbuchUid, "macos-contacts:one"); assertions++;
  w.MacBeta.receive("gespeichert", { id: sourceSave.id, ok: true });
  assert.equal(accountPage.querySelector("#sync-jetzt").disabled, true); assertions++;
  accountPage.querySelector("#macos-system-refresh").click();
  const failedRead = messages.filter(m => m.cmd === "eds_status").at(-1);
  w.MacBeta.receive("edsStatus", { requestId: failedRead.requestId, fehler: "Synthetic permission revoked", ok: false });
  assert.equal(accountPage.querySelector("#macos-system-addressbook").value, "macos-contacts:one"); assertions++;
  assert.deepEqual(Array.from(oldSync.kalenderUids), ["legacy-calendar", "macos-events:one"]); assertions++;
  assert.equal(oldSync.kalenderUid, "legacy-calendar"); assertions++;
  assert.equal(messages.filter(m => m.cmd === "macos_systemzugriff").length, 1); assertions++;
  const oldHeader = { version: 1, sourceSHA256: "b".repeat(64), calendarProperties: ["X-OLD:retain"] };
  t.daten().icsImportSources = { [oldHeader.sourceSHA256]: oldHeader };
  const importedHeader = { version: 1, sourceSHA256: "a".repeat(64), calendarProperties: ["METHOD:PUBLISH", "X-PROVIDER:retain"] };
  const calendarPayload = { termine: [{ uid: "synthetic-import", titel: "Imported source", datum: "2030-03-28", zeit: "10:00",
    icsRoundtrip: ["UID:synthetic-import", "DTSTART:20300328T100000", "SUMMARY:Imported source", "X-OPAQUE:retain"] }],
    aufgaben: [], jahrestage: [], icsImportMetadata: importedHeader };
  w.MacBeta.receive("importErgebnis", calendarPayload);
  assert.ok(t.daten().termine.some(item => item.uid === "synthetic-import")); assertions++;
  assert.equal(t.daten().icsImportSources[oldHeader.sourceSHA256].calendarProperties[0], "X-OLD:retain"); assertions++;
  assert.equal(t.daten().icsImportSources[importedHeader.sourceSHA256].calendarProperties[1], "X-PROVIDER:retain"); assertions++;
  t.speichereJetzt();
  const calendarSave = messages.filter(m => m.cmd === "speichern").at(-1);
  const savedHeader = JSON.parse(calendarSave.text).icsImportSources[importedHeader.sourceSHA256];
  assert.equal(savedHeader.calendarProperties[0], "METHOD:PUBLISH"); assertions++;
  w.MacBeta.receive("gespeichert", { id: calendarSave.id, ok: true });
  const importedCount = t.daten().termine.length;
  // The native JSON readback can return the same metadata with sorted keys.
  t.daten().icsImportSources[importedHeader.sourceSHA256] = Object.fromEntries(
    Object.keys(savedHeader).sort().map(key => [key, savedHeader[key]]));
  w.MacBeta.receive("importErgebnis", calendarPayload);
  assert.equal(t.daten().termine.length, importedCount); assertions++;
  const beforeRejected = JSON.stringify(t.daten().icsImportSources);
  w.MacBeta.receive("importErgebnis", { fehler: "Synthetic invalid calendar", icsImportMetadata: { ...importedHeader, sourceSHA256: "c".repeat(64) } });
  assert.equal(JSON.stringify(t.daten().icsImportSources), beforeRejected); assertions++;
  assert.throws(() => w.MacBeta.calendarMetadata(t.daten(), { icsImportMetadata: { ...importedHeader, sourceSHA256: "__proto__" } }, false)); assertions++;
  assert.throws(() => w.MacBeta.receive("importErgebnis", { ...calendarPayload, icsImportMetadata: { ...importedHeader, calendarProperties: ["X-CONFLICT:reject"] } })); assertions++;
  assert.throws(() => w.MacBeta.calendarMetadata(t.daten(), { icsImportMetadata: {
    ...importedHeader, calendarProperties: [...importedHeader.calendarProperties].reverse()
  } }, false), /Conflicting calendar source metadata/); assertions++;
  assert.throws(() => w.MacBeta.calendarMetadata(t.daten(), { icsImportMetadata: {
    ...importedHeader, extra: true
  } }, false), /Conflicting calendar source metadata/); assertions++;
  assert.equal(t.daten().termine.length, importedCount); assertions++;
  t.oeffneEinstellungen();
  const davRevision = "1".repeat(64), savedDAVRevision = "2".repeat(64);
  const davBase = { kontoArt: "nextcloud", davAktiv: false, briefkastenAktiv: false, url: "", benutzer: "",
    kennwortVorhanden: false, revision: davRevision, zustand: "nicht_eingerichtet", fehler: "", fehlerCode: "none" };
  const profileBeforeDAV = JSON.stringify(t.daten());
  assert.ok(messages.some(m => m.cmd === "baum_briefkasten_status")); assertions++;
  w.MacBeta.receive("baumBriefkastenStatus", { fehler: "Synthetic Keychain unavailable", revision: null });
  assert.ok([...w.document.querySelectorAll("#nextcloud-konto input")].every(input => input.disabled)); assertions++;
  const beforeDAVRefresh = messages.length;
  w.document.getElementById("macos-dav-refresh").click();
  assert.equal(messages[beforeDAVRefresh].cmd, "baum_briefkasten_status"); assertions++;
  w.MacBeta.receive("baumBriefkastenStatus", davBase);
  assert.equal(w.document.getElementById("macos-dav-refresh"), null); assertions++;
  assert.equal(w.document.getElementById("briefkasten-url").disabled, false); assertions++;
  const davForm = w.document.getElementById("nextcloud-konto");
  assert.ok(davForm); assertions++;
  for (const [id, value] of [["briefkasten-url", "https://cloud.example.test"], ["briefkasten-benutzer", "synthetic-user"]]) {
    const field = w.document.getElementById(id); field.value = value; field.dispatchEvent(new w.Event("input"));
  }
  w.document.getElementById("nextcloud-dav-an").checked = true;
  w.document.getElementById("briefkasten-kennwort").value = "public-synthetic-app-password";
  [...davForm.querySelectorAll("button")].find(button => button.textContent === "Save").click();
  const saveDAV = messages.filter(m => m.cmd === "baum_briefkasten_speichern").at(-1);
  assert.equal(saveDAV.expectedRevision, davRevision); assertions++;
  assert.equal(saveDAV.anwendungskennwort, "public-synthetic-app-password"); assertions++;
  assert.equal(saveDAV.briefkastenAktiv, false); assertions++;
  assert.equal(w.document.getElementById("briefkasten-kennwort").value, ""); assertions++;
  assert.equal(JSON.stringify(t.daten()), profileBeforeDAV); assertions++;
  const savedDAV = { ...davBase, url: saveDAV.url, benutzer: saveDAV.benutzer, davAktiv: true,
    kennwortVorhanden: true, revision: savedDAVRevision, zustand: "bereit", persisted: true };
  w.MacBeta.receive("baumBriefkastenGespeichert", savedDAV);
  const testDAVButton = [...w.document.getElementById("nextcloud-konto").querySelectorAll("button")]
    .find(button => button.textContent === "Test connection");
  testDAVButton.click();
  assert.equal(messages.filter(m => m.cmd === "baum_briefkasten_pruefen").at(-1).expectedRevision, savedDAVRevision); assertions++;
  w.MacBeta.receive("baumBriefkastenPruefung", { ...savedDAV, connectivityChecked: true, kalender: [], adressbuecher: [] });
  assert.equal(JSON.stringify(t.daten()), profileBeforeDAV); assertions++;
  assert.equal(w.document.getElementById("sync-jetzt").disabled, true); assertions++;
  // Ensure encryption still waits for a real pending native save.
  t.daten().notizen[0].text = "pending native save before encryption";
  t.speichereJetzt();
  // The canonical security form must actually emit the Beta-supported encryption scope.
  w.document.getElementById("einst-tab-sicherheit").click();
  w.document.getElementById("kennwort-neu").value = "public synthetic password";
  w.document.getElementById("kennwort-neu2").value = "public synthetic password";
  w.document.getElementById("kennwort-an").click();
  w.document.getElementById("dialog-ja").click();
  await tick();
  const beforeEncryption = messages.filter(m => m.cmd === "speichern").at(-1);
  assert.ok(beforeEncryption); assertions++;
  assert.equal(messages.some(m => m.cmd === "kennwort_setzen"), false); assertions++;
  w.MacBeta.receive("gespeichert", { id: beforeEncryption.id, ok: true });
  const enable = messages.find(m => m.cmd === "kennwort_setzen");
  assert.equal(enable?.sicherungen, false); assertions++;
  // No recurrence parity claim: this reuses only the desktop open-app due-item checker.
  // The host harness freezes the browser clock at boot; use that clock for the due item.
  const now = new w.Date();
  t.daten().einstellungen.erinnerung.an = true;
  t.daten().einstellungen.erinnerung.vorlauf = 0;
  t.daten().termine.push({ id: "due", titel: "Synthetic due appointment", datum: t.isoHeute(),
    zeit: String(now.getUTCHours()).padStart(2, "0") + ":" + String(now.getUTCMinutes()).padStart(2, "0") });
  t.pruefeErinnerungen();
  assert.ok(messages.some(m => m.cmd === "erinnerung_zeigen")); assertions++;
  t.daten().notizen[0].text = "edited";
  t.speichereJetzt();
  const save = messages.filter(m => m.cmd === "speichern").at(-1);
  assert.ok(Number.isSafeInteger(save.id)); assertions++;
  assert.equal(JSON.parse(save.text).notizen[0].text, "edited"); assertions++;
  assert.equal(JSON.parse(save.text).futureRoot.opaque, "AA=="); assertions++;
  w.MacBeta.receive("gespeichert", { id: save.id + 9, ok: true });
  assert.equal(messages.some(m => m.cmd === "beenden_bereit"), false); assertions++;
  w.MacBeta.receive("gespeichert", { id: save.id, ok: true });
  for (const command of ["sync", "kennwort_entfernen", "update_installieren", "telefon_stand", "journal_liste"]) {
    const count = messages.length;
    w.MacBeta.send({ cmd: command, token: "synthetic", pfad: "/must-not-open" }, "hostTest");
    await tick();
    assert.equal(messages.length, count, command + " must not reach native code"); assertions++;
  }
  assert.match(w.document.getElementById("macos-beta-status").textContent, /Not implemented/); assertions++;
  assert.throws(() => w.MacBeta.receive("arbitraryNativeCallback", {})); assertions++;
  assert.throws(() => w.MacBeta.preserve({ items: [{ id: "a", x: 1 }] }, { items: [] })); assertions++;
  assert.throws(() => w.MacBeta.preserve({ items: [{ id: "a" }] }, { items: [{ id: "b" }] })); assertions++;
  const next = {};
  w.MacBeta.preserve(JSON.parse('{"__proto__":{"polluted":true}}'), next);
  assert.equal({}.polluted, undefined); assertions++;
  assert.equal(Object.hasOwn(next, "__proto__"), true); assertions++;
  // Use actual canonical save-on-close handshake, not a mock implementation of it.
  t.daten().notizen[0].text = "pending close";
  t.speichereJetzt(true);
  const pending = messages.filter(m => m.cmd === "speichern").at(-1);
  assert.equal(messages.at(-1).cmd, "speichern"); assertions++;
  w.MacBeta.receive("failure", { cmd: "speichern", id: pending.id, ok: false, fehler: "Synthetic disk failure" });
  assert.equal(messages.at(-1).cmd, "beenden_abgebrochen"); assertions++;
} finally { a.close(); }

const b = await boot(root); assertions++;
try {
  b.w.MacBeta.receive("init", { gesperrt: true });
  b.t.speichereJetzt();
  b.w.MacBeta.send({ cmd: "speichern", id: 1, text: "{}" }, "hostTest");
  await tick();
  assert.equal(b.messages.some(m => m.cmd === "speichern"), false); assertions++;
} finally { b.close(); }
// Actual projected callback and private operation-bound model, not a fake return.
const restore = await boot(root);
try {
  const {w,t} = restore;
  w.MacBeta.receive("init", {daten:{termine:[],aufgaben:[],kontakte:[],notizen:[],futureRoot:{keep:"live"},einstellungen:{allgemein:{handbuchHinweisGezeigt:true}}},neu:false,regional:{language:"en",timeZone:"UTC"}});
  const before = JSON.stringify(t.daten()), operationID="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", epoch="bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
  const candidate=JSON.parse(before); candidate.futureRoot.keep="restored";
  candidate.syncEpoch=epoch; candidate.syncMetadaten.syncEpoch=epoch; candidate.einstellungen.sync.syncEpoch=epoch;
  assert.equal(w.MacBeta.validateRestore(JSON.stringify(candidate)),true); assertions++;
  const expected=w.MacBeta.prepareNativeRestore(JSON.stringify(candidate),operationID);
  assert.equal(JSON.stringify(t.daten()),before); assertions++;
  assert.equal(expected.operationID,operationID); assertions++;
  assert.equal(JSON.parse(expected.snapshot).syncEpoch,epoch); assertions++;
  assert.throws(()=>w.MacBeta.prepareNativeRestore(JSON.stringify(candidate),operationID),/already prepared/); assertions++;
  assert.throws(()=>w.MacBeta.applyNativeRestore("cccccccc-cccc-4ccc-8ccc-cccccccccccc",false),/Stale/); assertions++;
  assert.equal(JSON.stringify(t.daten()),before); assertions++;
  const applied=w.MacBeta.applyNativeRestore(operationID,false);
  assert.equal(applied.snapshot,expected.snapshot); assertions++;
  assert.equal(JSON.stringify(t.daten()),expected.snapshot); assertions++;
  assert.equal(t.daten().futureRoot.keep,"restored"); assertions++;
  assert.equal(w.document.body.inert,true); assertions++;
  assert.throws(()=>w.MacBeta.finishNativeRestore("cccccccc-cccc-4ccc-8ccc-cccccccccccc"),/stale/); assertions++;
  assert.equal(w.document.body.inert,true); assertions++;
  assert.equal(w.MacBeta.finishNativeRestore(operationID).released,true); assertions++;
  assert.equal(w.document.body.inert,false); assertions++;
  assert.throws(()=>w.MacBeta.applyNativeRestore(operationID,false),/No validated/); assertions++;
  w.MacBeta.receive("failure",{cmd:"sicherung_wiederherstellen",ok:false,restartRequired:true,fehler:"Restart required test"});
  assert.equal(w.document.body.inert,true); assertions++;
  assert.match(w.document.getElementById("macos-beta-status").textContent,/Restart required/); assertions++;
  w.MacBeta.receive("failure",{cmd:"sicherung_wiederherstellen",ok:false,fehler:"old reset"});
  assert.equal(w.document.body.inert,true); assertions++;
  assert.throws(()=>w.MacBeta.finishNativeRestore(operationID),/stale/); assertions++;
  await tick();
} finally { restore.close(); }

const appearance = await boot(root, Date.parse("2027-05-09T12:00:00Z"));
try {
  const { w, t, messages } = appearance;
  w.MacBeta.receive("init", {
    daten: { notizen: [{ id: "motif-fixture", titel: "Synthetic note" }],
      feiertage: [{ id: "fr-public", von: "2027-05-01", bis: "2027-05-01", country: "FR",
        art: "public-holiday", name: "Fête du Travail", region: "", regions: [], nationwide: true }],
      einstellungen: { allgemein: { handbuchHinweisGezeigt: true },
        ort: { land: "FR", feiertage: true, ferien: false } } },
    setupSelections: { addressChanged: true, schoolHolidays: false,
      address: { firstName: "Synthetic", street: "Example 2", city: "Paris", country: "FR" } },
    neu: false, regional: { language: "en", timeZone: "UTC" }
  });
  t.baueEinstellungen();
  w.document.getElementById("einst-tab-ort").click();
  function change(id, property, value) {
    const input = w.document.getElementById(id);
    assert.ok(input, id);
    input[property] = value;
    input.dispatchEvent(new w.Event("change", { bubbles: true }));
  }
  async function showDate(iso) {
    t.zustand().kalender.tag = iso;
    await t.wechsel("aufgaben");
    await t.wechsel("kalender");
    const cell = w.document.querySelector(`.wo-tag[data-appearance-date="${iso}"]`);
    assert.ok(cell, `Missing projected Week cell for ${iso}`); assertions++;
    return cell;
  }
  function watermark(cell, expected) {
    const svg = cell.querySelector("[data-appearance-watermark]");
    assert.equal(svg?.dataset.appearanceWatermark ?? "none", expected); assertions++;
    if (svg) assert.equal(svg.getAttribute("aria-hidden"), "true");
    return svg;
  }
  assert.equal(t.daten().einstellungen.ort.land, "FR"); assertions++;
  assert.match(t.daten().einstellungen.adressen.absender, /Paris/); assertions++;
  assert.equal(t.feiertageAm("2027-05-01", true).length, 1); assertions++;
  watermark(await showDate("2027-05-01"), "none");
  watermark(await showDate("2027-07-14"), "none");
  assert.equal(w.document.getElementById("ort-motiv-bestaetigen"), null); assertions++;
  change("ort-land", "value", "DE");
  change("ort-land", "value", "FR");
  watermark(await showDate("2027-05-01"), "may-lily-of-the-valley");
  t.speichereJetzt();
  const save = messages.filter(message => message.cmd === "speichern").at(-1);
  assert.ok(save); assertions++;
  w.MacBeta.receive("gespeichert", { id: save.id, ok: true });
  const reopened = await boot(root, Date.parse("2027-05-01T12:00:00Z"));
  try {
    reopened.w.eval(readFileSync(`${root}/web/i18n/fr.js`, "utf8"));
    reopened.w.MacBeta.receive("init", { daten: JSON.parse(save.text), neu: false,
      regional: { language: "fr", timeZone: "UTC" } });
    assert.equal(reopened.t.daten().einstellungen.ort.motivLand, "FR"); assertions++;
    assert.equal(reopened.t.feiertageAm("2027-05-01", true).length, 1); assertions++;
    reopened.t.zustand().kalender.tag = "2027-05-01";
    await reopened.t.wechsel("aufgaben"); await reopened.t.wechsel("kalender");
    const cell = reopened.w.document.querySelector('.wo-tag[data-appearance-date="2027-05-01"]');
    assert.ok(cell); assertions++;
    watermark(cell, "may-lily-of-the-valley");
  } finally { reopened.close(); }
  for (const [country, date, expected] of [
    ["DE", "2026-12-24", "santa"], ["DE", "2026-12-25", "christmas-tree"],
    ["DE", "2026-12-26", "christmas-tree"], ["FR", "2026-12-26", "none"],
    ["RU", "2026-01-06", "santa"], ["RU", "2026-01-07", "christmas-tree"],
    ["RU", "2026-12-24", "none"], ["", "2026-12-25", "none"],
    ["DE", "2027-10-03", "unity-gate"], ["AT", "2027-10-26", "neutrality-parliament"],
    ["CH", "2027-08-01", "swiss-lantern"], ["FR", "2027-07-14", "french-rosette"],
    ["FR", "2001-05-01", "none"], ["FR", "2002-05-01", "may-lily-of-the-valley"],
    ["FR", "2027-04-30", "none"], ["FR", "2027-05-02", "none"], ["BE", "2027-05-01", "none"],
    ["NL", "2025-04-26", "kings-crown"], ["NL", "1999-12-05", "none"],
    ["NL", "2000-12-05", "pakjesavond-shoe"], ["NL", "2027-12-05", "pakjesavond-shoe"],
    ["NL", "2027-12-06", "boots"], ["BE", "2027-12-05", "none"], ["BE", "2027-07-21", "belgian-banner"],
    ["LU", "2027-06-23", "luxembourg-concert"], ["IT", "2027-06-02", "italian-ballot"],
    ["PL", "1950-11-01", "none"], ["PL", "1951-11-01", "polish-memorial-lights"],
    ["PL", "2027-11-01", "polish-memorial-lights"], ["PL", "2027-11-02", "none"],
    ["PL", "2027-11-11", "polish-banner"], ["CZ", "2027-11-01", "none"],
    ["LI", "2027-08-15", "liechtenstein-lights"],
    ["CZ", "2027-10-28", "czech-proclamation"], ["ES", "2027-10-12", "spanish-ribbon"],
    ["ES", "2027-01-06", "three-kings"], ["IT", "2027-01-06", "befana-stocking"],
    ["DE", "2027-01-06", "none"], ["DE", "1994-02-14", "valentine-carnival-streamers"],
    ["DE", "2027-02-14", "valentine-hearts"], ["DE", "2024-02-14", "valentine-carnival-streamers"],
    ["DE", "2040-02-14", "valentine-carnival"],
    ["DE", "2026-02-16", "carnival-streamers"], ["DE", "2026-02-17", "carnival-mask"], ["DE", "2026-02-18", "carnival-streamers"],
    ["DE", "2027-02-08", "carnival-streamers"], ["DE", "2027-02-09", "carnival-mask"], ["DE", "2027-02-10", "carnival-streamers"],
    ["DE", "2028-02-28", "carnival-streamers"], ["DE", "2028-02-29", "carnival-mask"], ["DE", "2028-03-01", "carnival-streamers"],
    ["DE", "2027-02-07", "none"], ["DE", "2027-02-11", "none"], ["AT", "2027-02-08", "none"],
    ["FR", "2027-02-09", "none"], ["CH", "2027-02-10", "none"], ["", "2027-02-09", "none"],
    ["DE", "2027-05-06", "father-handcart"], ["DE", "2027-05-09", "mother-rose"],
    ["DE", "2027-06-01", "childrens-candies"], ["DE", "2027-09-20", "childrens-candies"],
    ["DE", "2026-11-22", "memorial-gravestone"], ["DE", "2028-11-26", "memorial-gravestone"],
    ["DE", "2026-11-21", "none"], ["DE", "2026-11-23", "none"],
    ["FR", "2026-11-22", "none"], ["AT", "2026-11-22", "none"], ["", "2026-11-22", "none"],
    ["DE", "2027-10-31", "halloween-pumpkin"], ["DE", "2027-11-20", "none"]
  ]) {
    if (t.daten().einstellungen.ort.land !== country) change("ort-land", "value", country);
    const svg = watermark(await showDate(date), expected);
    const parts = {
      "polish-memorial-lights": ["grave-lantern", "flame", "lantern-glass", "flower-stems", "memorial-flowers"],
      "memorial-gravestone": ["headstone", "memorial-cross", "stone-base"],
      "may-lily-of-the-valley": ["flower-stem", "bell-flowers", "leaves", "ribbon"],
      "carnival-mask": ["mask-outline", "harlequin-cap", "eyeholes", "mouth"],
      "carnival-streamers": ["streamers", "confetti"],
      "valentine-carnival": ["first-heart", "second-heart", "mask-outline", "eyeholes", "mouth"],
      "valentine-carnival-streamers": ["first-heart", "second-heart", "streamers", "confetti"]
    }[expected] ?? [];
    for (const part of parts) {
      assert.ok(svg.querySelector(`path[data-motif-part="${part}"]`)?.getAttribute("d"), part); assertions++;
    }
    if (expected.includes("carnival-streamers")) {
      assert.equal(svg.querySelector('[data-motif-part="mask-outline"], [data-motif-part="mouth"]'), null); assertions++;
    }
  }
  const date = "2027-04-30";
  watermark(await showDate(date), "none");
  for (const [id, property, value, expected] of [
    ["ort-region", "value", "DE-SN", "walpurgis-broom"],
    ["ort-alle-regionen", "checked", true, "none"],
    ["ort-alle-regionen", "checked", false, "none"],
    ["ort-region", "value", "DE-BE", "none"],
    ["ort-region", "value", "DE-SN", "walpurgis-broom"]
  ]) {
    change(id, property, value);
    watermark(w.document.querySelector(`.wo-tag[data-appearance-date="${date}"]`), expected);
  }
  for (const [country, iso, candles, motifs] of [
    ["DE", "2026-11-29", 1, ["advent"]],
    ["DE", "2026-12-06", 2, ["advent", "boots"]],
    ["DE", "2026-12-13", 3, ["advent"]],
    ["DE", "2026-12-20", 4, ["advent"]],
    ["AT", "2028-12-24", 4, ["advent", "santa"]],
    ["FR", "2026-12-06", 0, ["boots"]],
    ["", "2026-12-06", 0, ["boots"]]
  ]) {
    change("ort-land", "value", country);
    const cell = await showDate(iso);
    assert.deepEqual([...cell.querySelectorAll("[data-appearance-watermark]")].map(icon => icon.dataset.appearanceWatermark), motifs); assertions++;
    assert.equal(cell.querySelectorAll('[data-motif-part="advent-flame"]').length, candles); assertions++;
    assert.equal(!!cell.querySelector("svg[data-appearance-pair]"), motifs.length === 2); assertions++;
  }
  assert.equal(t.daten().feiertage.length, 1); assertions++;
  assert.ok(!messages.some(message => message.cmd === "feiertage" || /tray_darstellung_test/.test(message.cmd))); assertions++;
  assert.equal(t.daten().notizen[0].titel, "Synthetic note"); assertions++;
} finally { appearance.close(); }

// Exercise the same #853 national acceptance matrix that the native WKWebView
// test uses, without claiming that a host DOM supplies layout or Apple APIs.
const national = await boot(root, Date.parse("2027-10-03T12:00:00Z"));
try {
  national.w.eval(readFileSync(new URL("../Tests/BetaCoreTests/Fixtures/national-watermarks.js", import.meta.url), "utf8"));
  const result = await national.w.MacNationalWatermarkProbe(false);
  assert.equal(result.countries, 12); assertions++;
  assert.equal(result.cases, 102); assertions++;
  assert.equal(result.festiveCases, 20); assertions++;
  assert.equal(result.measuredCases, 0); assertions++;
  assert.equal(result.geometry, false); assertions++;
  assert.ok(!national.messages.some(message => message.cmd === "feiertage" || /tray_darstellung_test/.test(message.cmd))); assertions++;
  assertions += result.assertions;
  console.log(`macOS national watermarks: ${result.countries} countries, ${result.cases} cases; host DOM, no native geometry.`);
} finally { national.close(); }

const czech = await boot(root, Date.parse("2026-11-29T12:00:00Z"));
try {
  const { w, messages, t } = czech;
  const holiday = (name, von, bis, art, nationwide, region = "") =>
    ({ name, von, bis, art, nationwide, region, regions: region ? [region] : [], country: "CZ" });
  const cached = holiday("Saved district", "2027-02-08", "2027-02-14", "school-holiday", false, "CZ-PR");
  const district = holiday("Incoming district", "2027-02-22", "2027-02-28", "school-holiday", false, "CZ-PR");
  const summer = holiday("Summer break", "2027-07-01", "2027-08-31", "school-holiday", true);
  const publicDay = holiday("National holiday", "2027-10-28", "2027-10-28", "public-holiday", true);
  const settings = { ort: { land: "CZ", region: "", ferien: true } };
  const init = (app, daten) => app.w.MacBeta.receive("init", { daten, neu: false, regional: { language: "en", timeZone: "UTC" } });
  const openCountry = app => {
    app.t.oeffneEinstellungen();
    app.w.document.querySelector("#einst-tab-ort").click();
  };
  const verify = app => {
    const names = iso => Array.from(app.t.feiertageAm(iso), entry => entry.name);
    assert.deepEqual(names("2027-02-08"), []); assertions++;
    assert.deepEqual(names("2027-02-22"), []); assertions++;
    assert.deepEqual(names("2027-07-01"), [summer.name]); assertions++;
    assert.deepEqual(names("2027-10-28"), [publicDay.name]); assertions++;
    const cache = app.t.daten().feiertage;
    assert(cache.some(entry => entry.name === cached.name && entry.regions.includes("CZ-PR"))); assertions++;
    assert(!cache.some(entry => entry.name === district.name)); assertions++;
    assert.match(app.w.document.querySelector("#ort-stand").textContent,
      /School holiday coverage could not be confirmed for [^.]*\b2027\b/); assertions++;
  };
  init(czech, { feiertage: [cached, summer], einstellungen: settings });
  openCountry(czech);
  assert.equal(w.document.querySelector("#ort-region").value, ""); assertions++;
  assert.equal([...w.document.querySelector("#ort-region").options].filter(option => option.value).length, 78); assertions++;
  const scope = art => ({ country: "CZ", region: "", art, von: "2027-01-01", bis: "2027-12-31" });
  const retrieve = (choice, expectedYears) => {
    w.document.querySelector("#ort-jahre").value = choice;
    w.document.querySelector("#ort-abrufen").click();
    const request = messages.findLast(message => message.cmd === "feiertage");
    assert.equal(request?.land, "CZ"); assertions++;
    assert.equal(request?.region, ""); assertions++;
    assert.deepEqual(request?.jahre, expectedYears); assertions++;
    return request;
  };
  const response = { jahre: [2027], feiertage: [district, summer, publicDay],
    abrufbereiche: [scope("public-holiday"), scope("school-holiday")] };
  retrieve("2026", [2026]);
  w.MacBeta.receive("feiertageErgebnis", response);
  assert.deepEqual(Array.from(t.daten().feiertage, item => item.name), [cached.name, summer.name]); assertions++;
  const request = retrieve("2026+1", [2026, 2027]);
  w.MacBeta.receive("feiertageErgebnis", { ...response, jahre: request.jahre });
  verify(czech);
  t.speichereJetzt();
  const save = messages.findLast(message => message.cmd === "speichern");
  assert.ok(save); assertions++;
  w.MacBeta.receive("gespeichert", { id: save.id, ok: true });
  const reopened = await boot(root, Date.parse("2026-11-29T12:00:00Z"));
  try {
    init(reopened, JSON.parse(save.text));
    openCountry(reopened);
    verify(reopened);
  } finally { await tick(); reopened.close(); }
} finally { await tick(); czech.close(); }

// Durable detached reminders keep their own native request format, separate
// from school holidays. Reject stale or changed projected input before reserve.
const detached = await boot(root, Date.parse("2030-05-10T10:30:16Z"));
try {
  const {w, t, messages} = detached;
  const revision = "a".repeat(64), afterSave = "b".repeat(64);
  const initial = t.leereDaten();
  initial.einstellungen.allgemein.handbuchHinweisGezeigt = true;
  Object.assign(initial.einstellungen.regional, { language: "en", timeZone: "UTC" });
  Object.assign(initial.einstellungen.erinnerung, { an: true, vorlauf: 0, autoAusblenden: false });
  const row = { id: "local-a", uid: "fixture-detached", icsQuelleId: "fixture-source",
    icsSerienUid: "fixture-series", titel: "Detached calendar reminder", datum: "2030-05-10", zeit: "12:00",
    icsRoundtrip: ["RECURRENCE-ID:20300507T100000Z", "DTSTART:20300510T120000Z", "DURATION:PT1H",
      "BEGIN:VALARM", "ACTION:DISPLAY", "TRIGGER;VALUE=DATE-TIME:20300510T103017Z", "END:VALARM"],
    alarme: [
      { bearbeitbar: false, aktiviert: true, aktion: "display", triggerRaw: "20300510T103017Z" },
      { bearbeitbar: true, aktiviert: true, aktion: "display", related: "END", offsetMinuten: 60 }
    ] };
  initial.termine = [row, { ...structuredClone(row), id: "local-b" }];
  const repaired = structuredClone(initial);
  repaired.termine = [{ ...row, aufgaben: ["fixture-task"], unknownRepairField: { keep: true } }];
  repaired.aufgaben = [{ id: "fixture-task", text: "Fixture task", vonTermin: "local-a" }];
  assert.equal(w.App.macOSBetaValidateRestore(JSON.stringify(repaired)), true); assertions++;
  const rejected = structuredClone(repaired);
  rejected.aufgaben.push({ ...rejected.aufgaben[0], text: "Conflicting local ID" });
  assert.throws(() => w.App.macOSBetaValidateRestore(JSON.stringify(rejected)), /lossy normalization|Ambiguous record IDs/); assertions++;
  assert.equal(messages.some(message => message.cmd === "speichern" || message.cmd === "erinnerung_zeigen"), false); assertions++;
  w.MacBeta.receive("init", { daten: initial, neu: false, regional: { language: "en", timeZone: "UTC" },
    calendarDurableReceipts: true, calendarSavedRevision: revision });
  t.oeffneEinstellungen();
  w.document.querySelector("#einst-tab-erinnerung").click();
  assert.equal(w.document.querySelector("#erinnerung-termin-auto"), null); assertions++;
  const beforePreview = messages.length;
  w.document.querySelector("#erinnerung-probe").click();
  const previews = messages.slice(beforePreview).filter(message => message.cmd === "erinnerung_zeigen");
  assert.equal(previews.length, 1); assertions++;
  assert.equal("autoAusblenden" in previews[0] || "calendarReceipt" in previews[0], false); assertions++;
  t.schliesseEinstellungen();
  const afterPreview = messages.length;
  const notices = () => messages.slice(afterPreview).filter(message => message.cmd === "erinnerung_zeigen");
  t.pruefeErinnerungen();
  assert.equal(notices().length, 0); assertions++;
  detached.at("2030-05-10T10:30:17Z");
  t.pruefeErinnerungen();
  const initialSave = messages.findLast(message => message.cmd === "speichern");
  if (initialSave) {
    assert.equal(notices().length, 0); assertions++;
    w.MacBeta.receive("gespeichert", { id: initialSave.id, ok: true, standSha256: revision });
  }
  await tick();
  const absolute = notices().at(-1)?.calendarReceipt;
  assert.equal(notices().length, 1); assertions++;
  assert.deepEqual(absolute, {revision, id: "local-a", at: Date.parse("2030-05-10T10:30:17Z"), mode: "absolute"}); assertions++;
  assert.equal("einmalSchluessel" in notices()[0], false); assertions++;
  assert.equal(w.App.macCalendarReminderDue(absolute), true); assertions++;
  for (const changed of [{revision: "c".repeat(64)}, {id: "foreign"}, {at: absolute.at - 1}, {mode: "standard"}]) {
    assert.equal(w.App.macCalendarReminderDue({ ...absolute, ...changed }), false);
    assertions++;
  }
  t.pruefeErinnerungen();
  assert.equal(notices().length, 1); assertions++;

  // A later relative alarm waits for a successful ACK of recent edits.
  t.daten().termine[0].titel = "Saved change";
  assert.equal(w.App.macCalendarReminderDue(absolute), false); assertions++;
  detached.at("2030-05-10T12:00:00Z");
  t.pruefeErinnerungen();
  assert.equal(notices().length, 1); assertions++;
  const save = messages.findLast(message => message.cmd === "speichern");
  assert.ok(save); assertions++;
  w.MacBeta.receive("gespeichert", { id: save.id + 1, ok: true, standSha256: afterSave });
  await tick();
  assert.equal(notices().length, 1); assertions++;
  w.MacBeta.receive("gespeichert", { id: save.id, ok: true, standSha256: afterSave });
  await tick();
  const relative = notices().slice(1);
  assert.equal(relative.some(notice => notice.calendarReceipt?.mode === "standard"), true); assertions++;
  assert.equal(relative.some(notice => notice.calendarReceipt?.mode === "alarm-end-60"), true); assertions++;
  for (const notification of relative) {
    assert.equal(notification.calendarReceipt.revision, afterSave);
    assert.equal(w.App.macCalendarReminderDue(notification.calendarReceipt), true);
    assertions += 2;
  }
  detached.at("2030-05-10T13:05:01Z");
  assert.equal(relative.every(notice => !w.App.macCalendarReminderDue(notice.calendarReceipt)), true); assertions++;
} finally { await tick(); detached.close(); }

console.log(`macOS Beta host UI: ${assertions} assertions passed. jsdom/V8 only; NOT macOS or WKWebView validation.`);
