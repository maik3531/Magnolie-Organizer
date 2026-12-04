// Refs #680: real projected file-import and polling logic with synthetic host
// transport. This verifies the fixture, never UserNotifications or native UI.
import assert from 'node:assert/strict';
import fs from 'node:fs';
import { webcrypto } from 'node:crypto';
import { boot, tick } from './ui_harness.mjs';

const fixture = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
const first = fixture.firstDueAt * 1000;
const b = await boot(process.argv[2], first - 60000);
const { w, t, messages } = b;
let checks = 0;
function equal(actual, expected, message) {
  assert.deepEqual(JSON.parse(JSON.stringify(actual)), expected, message); checks++;
}
try {
  Object.defineProperty(w.crypto, 'subtle', { value: webcrypto.subtle });
  w.MacBeta.receive('init', { daten: {
    termine: [], aufgaben: [], kontakte: [], notizen: [],
    einstellungen: { allgemein: { handbuchHinweisGezeigt: true },
      regional: { homeCountry: 'DE', timeZone: 'UTC' },
      erinnerung: { an: true, vorlauf: 0, art: 'both', stil: 'system' },
      sicherheit: { vertraulicheErinnerungen: false } }
  }, neu: false, regional: { language: 'en', timeZone: 'UTC' } });
  const seen = new Set(), clicked = new WeakSet();
  async function pump() {
    for (const message of [...messages]) {
      const key = message.cmd + ':' + (message.id ?? message.token ?? '');
      if (seen.has(key)) continue;
      if (message.cmd === 'speichern') {
        seen.add(key); w.MacBeta.receive('gespeichert', { id: message.id, ok: true });
      } else if (message.cmd === 'mutations_snapshot') {
        seen.add(key); w.MacBeta.receive('mutationsSnapshot', { token: message.token, ok: true });
      }
    }
    const button = w.document.querySelector('[data-import-anwenden]');
    if (button && !button.disabled && !clicked.has(button)) { clicked.add(button); button.click(); }
    await tick();
  }
  async function until(condition) {
    for (let n = 0; n < 800; n++) { if (condition()) return; await pump(); }
    throw new Error('The actual ICS import did not complete in the synthetic host');
  }
  await pump();
  let prepared, failed;
  w.App.macOSBetaPrepareFileImport('ics').then(value => prepared = value, error => failed = error);
  await until(() => prepared || failed); assert.ifError(failed); checks++;
  let imported;
  w.App.macOSBetaCommitFileImport({ ...fixture.parsed, art: 'ics', abgebrochen: false, datei: 'reminders.ics' }, prepared.token)
    .then(value => imported = value, error => failed = error);
  await until(() => imported || failed); assert.ifError(failed); checks++;
  equal(imported.ok, true, 'Ordinary ICS import completes');
  equal(imported.saveConfirmed, true, 'The fixture traverses Save ACK');
  const book = t.daten();
  equal(book.aufgaben.length, 2, 'Public and confidential task were both imported');
  equal(book.termine.filter(item => !item.folge).length, 1, 'The recurring master was imported');
  const task = book.aufgaben.find(item => item.uid === fixture.cases[0].uid);
  const control = book.aufgaben.find(item => item.uid === fixture.cases[2].uid);
  equal(task.erinnern, true, 'Ordinary task reminder coincides with absolute alarms');
  equal(control.erinnern, false, 'Control has only the absolute confidential alarm');
  equal(control.icsRoundtrip.includes('CLASS:CONFIDENTIAL'), true, 'Privacy class survived actual import');
  const notifications = () => messages.filter(message => message.cmd === 'erinnerung_zeigen');
  b.at(new Date(first - 1000).toISOString()); t.pruefeErinnerungen();
  equal(notifications().length, 0, 'No notification before the exact UTC trigger');
  b.at(new Date(first).toISOString()); t.pruefeErinnerungen(); t.pruefeErinnerungen();
  equal(notifications().length, 1, 'Coincident task alarms notify once, private control stays silent');
  equal(notifications()[0].rumpf.includes(fixture.cases[0].title), true, 'Task body retains run identity');
  b.at(new Date(first + 60000).toISOString()); t.pruefeErinnerungen(); t.pruefeErinnerungen();
  equal(notifications().length, 2, 'Independent recurring event notifies once');
  equal(notifications()[1].rumpf.includes(fixture.cases[1].title), true, 'Event body retains run identity');
  b.at(new Date(first + 150000).toISOString()); t.pruefeErinnerungen(); t.pruefeErinnerungen();
  equal(notifications().length, 2, 'Two more ticks cannot duplicate either notification');
  equal(notifications().every(message => message.art === 'both'), true, 'Actual system presentation selects both');
  equal(notifications().some(message => message.rumpf.includes(fixture.cases[2].title)), false, 'No confidential body reached the native bridge');
  console.log(`Issue #680 fixture: ${checks} checks passed through actual projected import and scheduler; synthetic transport, no macOS delivery claim.`);
} finally { b.close(); }
