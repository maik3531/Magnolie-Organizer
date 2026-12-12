import assert from "node:assert/strict";
import { boot, tick } from "./ui_harness.mjs";

const ui = await boot(process.argv[2]);
try {
  const {w, messages, t} = ui;
  const revision = "a".repeat(64), editor = "11223344-1122-3344-5566-AABBCCDDEEFF";
  const revokedEditor = "22443311-1122-3344-5566-AABBCCDDEEFF";
  const account = { kontoArt: "nextcloud", davAktiv: true, briefkastenAktiv: false, url: "https://cloud.example.test",
    benutzer: "fixture-user", kennwortVorhanden: true, revision, zustand: "bereit", fehler: "", fehlerCode: "none" };
  w.MacBeta.receive("init", { daten: { einstellungen: { allgemein: { handbuchHinweisGezeigt: true } } },
    neu: false, regional: { language: "en", timeZone: "UTC" } });
  t.oeffneEinstellungen();
  w.document.getElementById("einst-tab-sync").click();
  const before = JSON.stringify(t.daten());
  w.MacBeta.receive("baumBriefkastenStatus", account);
  await tick();
  const statusRequest = messages.filter(m => m.cmd === "dav_originale_freigaben_status").at(-1);
  assert.equal(statusRequest.expectedRevision, revision);
  const folders = w.document.getElementById("macos-dav-file-folders");
  assert.equal(folders.querySelectorAll("fieldset[data-lane]").length, 4);
  const empty = { configured: false, available: false, revision: null, remote: null };
  const saved = { configured: true, available: true, revision: editor, remote: ["Photos"] };
  const reply = (request, values) => w.MacBeta.receive("davOriginaleErgebnis", { requestId: request.requestId, revision, ok: true, ...values });
  reply({requestId: "old-status"}, {folders: {}});
  assert.equal(folders.disabled, true);
  reply(statusRequest, {folders: {photo_upload: saved, photo_download: empty, video_upload: empty}});
  assert.equal(folders.disabled, false);
  assert.equal(folders.querySelector('[data-lane="video_download"]').disabled, true);
  const photo = folders.querySelector('[data-lane="photo_upload"]');
  const select = [...photo.querySelectorAll("button")].find(button => button.textContent === "Choose folder …");
  photo.querySelector("input").value = "Photos/Today";
  w.document.getElementById("briefkasten-kennwort").value = "unsaved";
  select.click();
  assert.ok(messages.every(m => m.cmd !== "dav_originale_freigabe"));
  w.document.getElementById("briefkasten-kennwort").value = "";
  const lastGrantRequest = () => messages.filter(m => m.cmd === "dav_originale_freigabe").at(-1);
  select.click();
  const pick = lastGrantRequest();
  assert.deepEqual(pick, { cmd: "dav_originale_freigabe", lane: "photo_upload", action: "select", remote: ["Photos", "Today"],
    expectedFolderRevision: editor, expectedRevision: revision, requestId: pick.requestId });
  assert.equal(w.MacBeta.fileFolderPickerCurrent(pick.requestId, revision), true);
  reply(pick, {revision: "b".repeat(64), lane: "photo_upload", folder: empty});
  assert.equal(folders.disabled, true);
  reply(pick, {cancelled: true});
  assert.equal(folders.disabled, false);
  const revoke = photo.querySelector("[data-revoke]");
  assert.equal(revoke.hidden, false);
  revoke.click();
  const revoked = lastGrantRequest();
  assert.equal(revoked.action, "revoke");
  assert.equal(revoked.expectedFolderRevision, editor);
  assert.equal(Object.hasOwn(revoked, "remote"), false);
  reply(revoked, {lane: "photo_upload", folder: {...empty, revision: revokedEditor}});
  assert.equal(revoke.hidden, true);
  select.click();
  const newer = lastGrantRequest();
  assert.equal(newer.expectedFolderRevision, revokedEditor);
  assert.deepEqual(newer.remote, []);
  w.document.getElementById("einst-tab-sicherheit").click();
  assert.equal(w.MacBeta.fileFolderPickerCurrent(newer.requestId, revision), false);
  reply(newer, {lane: "photo_upload", folder: saved});
  assert.equal(revoke.hidden, true);
  assert.equal(JSON.stringify(t.daten()), before);
  console.log("DAV folder settings: four typed lanes, read-only status, scoped selection, stale response, cancellation and revocation passed.");
} finally {
  ui.close();
}
