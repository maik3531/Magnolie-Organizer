import assert from "node:assert/strict";
import { boot, tick } from "./ui_harness.mjs";

const root = process.argv[2];
const apple = "Copy macOS contacts";
const vcard = "vCard file (.vcf), including iPhone/iCloud export …";
const sync = "Synchronization";
const wizardClass = ".kontakt-assistent-schleier";
const copy = "macos_kontakte_importieren";
const watched = new Set([copy, "import", "import_lokal", "sync", "eds_status"]);
const clone = value => JSON.parse(JSON.stringify(value));

async function open(options = {}) {
  const b = await boot(root);
  const { fresh = false, version, manualShown = true, locked = false } = options;
  b.w.MacBeta.receive("init", {
    daten: { termine: [], aufgaben: [], kontakte: [], notizen: [], einstellungen: {
      allgemein: { handbuchHinweisGezeigt: manualShown, kontaktErsteinrichtungVersion: version },
      sync: { adressbuchUid: "existing-book", beimStart: false }
    } },
    neu: fresh, echterErststart: fresh, gesperrt: locked, handbuchInstalliert: true,
    regional: { language: "en", timeZone: "UTC" }
  });
  b.flushTimers = async delay => {
    for (const scheduled of b.timers.filter(timer => timer.delay === delay && !timer.cancelled)) {
      scheduled.cancelled = true;
      scheduled.fn();
    }
    await tick();
  };
  b.dialog = () => b.w.document.querySelector(wizardClass);
  b.button = label => [...b.dialog().querySelectorAll("button")].find(button => button.textContent === label);
  b.commands = () => b.messages.filter(message => watched.has(message.cmd));
  b.bookSave = () => b.messages.findLast(message => message.cmd === "speichern");
  b.ack = async (ok = true) => {
    const message = b.bookSave();
    assert.ok(message);
    b.w.MacBeta.receive("gespeichert", { id: message.id, ok, fehler: ok ? "" : "Synthetic save failure" });
    await tick();
    return JSON.parse(message.text);
  };
  b.w.document.getElementById("deckel").click();
  await b.flushTimers(0);
  return b;
}

for (const profile of [{}, { version: 1 }, { fresh: true, locked: true }]) {
  const b = await open(profile);
  try {
    assert.equal(b.dialog(), null, "An existing, completed or locked book is not prompted");
    assert.deepEqual(b.commands(), []);
  } finally { b.close(); }
}

{
  const b = await open({ fresh: true, manualShown: false });
  try {
    assert.equal(b.dialog(), null, "The contact wizard waits for the manual prompt");
    await b.flushTimers(450);
    const later = [...b.w.document.querySelectorAll("button")].find(button => button.textContent === "Not now");
    assert.ok(later, "The bundled manual prompt still appears first");
    later.click();
    await tick();
    await b.flushTimers(0);
    assert.ok(b.dialog(), "Declining the manual opens the real contact wizard");
    assert.deepEqual(b.commands(), []);
  } finally { b.close(); }
}

for (const action of [apple, vcard, sync, "Not now"]) {
  const b = await open(action === apple ? { fresh: true } : { version: 0 });
  try {
    const initialSync = clone(b.t.daten().einstellungen.sync);
    assert.equal(b.t.daten().einstellungen.allgemein.kontaktErsteinrichtungVersion, 0);
    assert.deepEqual([...b.dialog().querySelectorAll("button")].map(button => button.textContent),
      [apple, vcard, sync, "Not now"]);
    assert.deepEqual(b.commands(), [], "Rendering the wizard does not probe sources");
    b.button(action).click();
    b.button(action).click();
    await tick();
    assert.deepEqual(b.commands(), [], "Source action waits for a durable acknowledgement");
    assert.ok([...b.dialog().querySelectorAll("button")].every(button => button.disabled));
    await b.ack(false);
    assert.equal(b.t.daten().einstellungen.allgemein.kontaktErsteinrichtungVersion, 0);
    assert.ok(!b.button(action).disabled);
    assert.deepEqual(b.commands(), []);
    b.button(action).click();
    await tick();
    const saved = await b.ack();
    assert.equal(saved.einstellungen.allgemein.kontaktErsteinrichtungVersion, 1);
    assert.deepEqual(saved.einstellungen.sync, initialSync, "No source becomes linked by leaving the wizard");
    assert.equal(b.dialog(), null);

    if (action === vcard) {
      assert.deepEqual(b.commands(), []);
      const checkpoint = b.messages.findLast(message => message.cmd === "mutations_snapshot");
      assert.equal(checkpoint?.reason, "pre-contact-import");
      b.w.MacBeta.receive("mutationsSnapshot", { token: checkpoint.token, ok: true });
      await tick();
      assert.deepEqual(b.commands(), [{ cmd: "import", art: "vcf" }]);
    } else if (action === apple) {
      assert.deepEqual(b.commands(), [{ cmd: copy }]);
    } else if (action === sync) {
      assert.ok(b.commands().every(message => message.cmd === "eds_status"),
        "Only the existing Sync page status requests are allowed");
      assert.ok(!b.w.document.getElementById("einstellungen-schleier").classList.contains("verborgen"));
      assert.ok(b.w.document.getElementById("einst-tab-sync").classList.contains("aktiv"));
    } else {
      assert.deepEqual(b.commands(), []);
    }
  } finally { b.close(); }
}

{
  const b = await open({ fresh: true });
  try {
    b.button(apple).click();
    await tick();
    const outdatedSave = b.bookSave();
    assert.ok(outdatedSave);
    b.w.MacBeta.receive("init", { gesperrt: true });
    b.w.MacBeta.receive("gespeichert", { id: outdatedSave.id, ok: true });
    await tick();
    assert.equal(b.dialog(), null, "Lock removes a stale wizard");
    assert.deepEqual(b.commands(), [], "A late acknowledgement cannot start contact discovery after lock");
  } finally { b.close(); }
}

console.log("Mac contact setup: 9 projected entry/interaction cases passed (synthetic native responses).");
