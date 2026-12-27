// #898. The helper parsed real selected-file bytes. Only the native transport,
// checkpoint and disk adapter are synthetic; the projected UI handles review and saves.
import assert from 'node:assert/strict';
import requestDesktopUpdate from './desktop_update_fixture.cjs';
import { webcrypto } from 'node:crypto';
import fs from 'node:fs';
import path from 'node:path';
import { boot, tick } from './ui_harness.mjs';

const [, , ui, fixture, store] = process.argv;
const { contacts } = JSON.parse(fs.readFileSync(fixture, 'utf8'));
const regional = { language: 'en', timeZone: 'Europe/Berlin' };
const seed = { kontakte: [{ id: 'existing', uid: 'existing', vorname: 'Ada' }],
  jahrestage: [{ id: 'birthday', typ: 'birthday', name: 'Original birthday', datum: '--04-17' }],
  notizen: [{ id: 'original', titel: 'Original note' }],
  einstellungen: { allgemein: { handbuchHinweisGezeigt: true }, regional: { homeCountry: 'DE' } } };
const checksum = '8'.repeat(64);
const url = 'https://example.test/update';
const expected = {
  vcf: ['Jörg', 'Müller', 'joerg@example.org', '--02-29'],
  ldif: ['Änne', 'Bei,spiel', 'aenne@example.org', '1980-04-03'],
  thunderbird_contacts: ['', 'Van Dame', 'embedded@example.org', '1980-04-03']
};

async function scenario(format, when) {
  const { result } = contacts[format];
  const b = await boot(ui);
  const target = path.join(store, format + '-' + when + '.json');
  Object.defineProperty(b.w.crypto, 'subtle', { value: webcrypto.subtle });
  let index = 0, snapshot, finalWrite, outcome, error;
  const received = b.w.MacBeta.receive;
  const snapshots = [];
  const sourceUID = result.kontakte[0].uid;
  const imported = book => book.kontakte.filter(contact => contact.uid === sourceUID);
  const importCount = () => imported(b.t.daten()).length;
  const newWrite = m => imported(JSON.parse(m.text)).length > 0;
  async function until(done) {
    for (let i = 0; i < 800; i++) {
      if (done()) return;
      if (error) throw error;
      for (; index < b.messages.length; index++) {
        const m = b.messages[index];
        if (m.cmd === 'mutations_snapshot') {
          snapshots.push(m.reason);
          if (m.reason === 'pre-contact-import') snapshot = m;
          else received('mutationsSnapshot', { token: m.token, ok: true });
        }
        if (m.cmd === 'speichern') {
          if (newWrite(m)) finalWrite = m;
          else {
            fs.writeFileSync(target, m.text);
            received('gespeichert', { id: m.id, ok: true });
          }
        }
      }
      await tick();
    }
    throw Error(format + ' ' + when + ': expected UI transition did not occur');
  }
  try {
    received('init', { daten: structuredClone(seed), neu: false, regional });
    const reply = ['picker', 'preview', 'cancel', 'snapshot'].includes(when)
      ? requestDesktopUpdate(b.w) : null;
    const update = () => reply(when === 'snapshot'
      ? { ok: false, fehler: 'Delayed update failed' }
      : { ok: true, version: '0.0.1', url, sha256: checksum });
    let prepare;
    b.w.App.macOSBetaPrepareFileImport(format).then(r => { prepare = r; }, e => { error = e; });
    await until(() => prepare);
    assert.deepEqual(snapshots, ['pre-file-import']);
    if (when === 'picker') update();
    b.w.App.macOSBetaCommitFileImport(structuredClone(result), prepare.token)
      .then(r => { outcome = r; }, e => { error = e; });
    const button = () => b.w.document.querySelector('[data-import-anwenden]');
    await until(() => button()?.closest('section')?.getAttribute('aria-busy') === 'false');
    assert.equal(importCount(), 0);
    if (when === 'preview' || when === 'cancel') update();
    if (when === 'cancel') {
      [...button().closest('section').querySelectorAll('button')].find(el => el.textContent === 'Cancel').click();
      await until(() => outcome || error);
      assert.ifError(error);
      assert.equal(outcome.changed, false);
      assert.equal(outcome.saveConfirmed, false);
      assert.deepEqual(snapshots, ['pre-file-import']);
      assert.equal(importCount(), 0);
      return;
    }
    if (when === 'book' || when === 'lock') {
      const oldBook = b.t.daten(), oldText = JSON.stringify(oldBook);
      received('init', when === 'lock' ? { gesperrt: true, regional } : {
        daten: { kontakte: [{ id: 'other', uid: 'other', vorname: 'Other profile' }] }, neu: false, regional
      });
      await until(() => error || outcome);
      assert.equal(error?.message, 'Conflict');
      assert.equal(outcome, undefined);
      assert.equal(JSON.stringify(oldBook), oldText);
      const current = b.t.daten();
      assert.notEqual(current, oldBook);
      assert.deepEqual(Array.from(current.kontakte, k => k.id), when === 'lock' ? [] : ['other']);
      if (when === 'book') assert.equal(current.kontakte[0].vorname, 'Other profile');
      assert.equal(current.notizen.length, 0);
      assert.deepEqual(snapshots, ['pre-file-import']);
      assert.equal(b.messages.some(m => m.cmd === 'speichern' && newWrite(m)), false);
      return;
    }
    const select = b.w.document.querySelector('[data-import-entscheidung="0"]');
    select.value = 'new';
    select.dispatchEvent(new b.w.Event('change'));
    button().click();
    await until(() => snapshot);
    assert.equal(importCount(), 0);
    if (when === 'snapshot') update();
    const book = b.t.daten();
    if (when === 'settings') book.einstellungen.update.automatisch = !book.einstellungen.update.automatisch;
    if (when === 'contact') book.kontakte[0].vorname = 'Local contact edit';
    if (when === 'birthday') book.jahrestage[0].datum = '--04-18';
    // The incoming UID now matches the existing card through an alias.
    if (when === 'mapping') book.kontakte[0].kontaktAliase = { uids: [sourceUID] };
    const expectedAfterRejection = JSON.stringify(book);
    received('mutationsSnapshot', { token: snapshot.token, ok: when !== 'snapshot-nack', fehler: 'Synthetic checkpoint failure' });
    if (['settings', 'contact', 'birthday', 'mapping', 'snapshot-nack'].includes(when)) {
      await until(() => error || outcome);
      assert.ok(error, when + ' must reject the stale/unprotected operation');
      if (when !== 'snapshot-nack') assert.equal(error.message, 'Conflict');
      assert.equal(JSON.stringify(b.t.daten()), expectedAfterRejection, 'Preserve the complete current book');
      assert.equal(b.messages.some(m => m.cmd === 'speichern' && newWrite(m)), false);
      assert.equal(outcome, undefined);
      assert.equal(importCount(), 0);
      return;
    }
    await until(() => finalWrite);
    assert.deepEqual(snapshots, ['pre-file-import', 'pre-contact-import']);
    assert.equal(outcome, undefined);
    received('gespeichert', { id: finalWrite.id + 1000, ok: true });
    await tick();
    assert.equal(outcome, undefined, 'Unrelated acknowledgment must not finish this import');
    fs.writeFileSync(target, finalWrite.text);
    received('gespeichert', { id: finalWrite.id, ok: true });
    await until(() => outcome || error);
    assert.ifError(error);
    assert.deepEqual(JSON.parse(JSON.stringify(outcome)), { ok: true, changed: true, saveConfirmed: true });
    const diskText = fs.readFileSync(target, 'utf8');
    assert.equal(diskText, finalWrite.text);
    const checkBook = book => {
      assert.equal(book.kontakte.length, 2);
      assert.equal(imported(book).length, 1);
      assert.equal(book.kontakte.find(k => k.id === 'existing').vorname, 'Ada');
      const { vorname, nachname, email, geburtstag } = imported(book)[0];
      assert.deepEqual([vorname, nachname, email, geburtstag], expected[format]);
      assert.equal(book.notizen[0].id, 'original');
      assert.equal(book.notizen[0].titel, 'Original note');
      const u = book.einstellungen.update;
      assert.ok(u.letztePruefung > 0);
      if (when === 'snapshot') assert.equal(u.letzterFehler, 'Delayed update failed');
      else assert.deepEqual([u.letzteVersion, u.letzteUrl, u.letztePruefsumme], ['0.0.1', url, checksum]);
    };
    checkBook(JSON.parse(diskText));
    const reopened = await boot(ui);
    try {
      reopened.w.MacBeta.receive('init', { daten: JSON.parse(diskText), neu: false, regional });
      checkBook(reopened.t.daten());
    } finally { await tick(); reopened.close(); }
  } finally { await tick(); b.close(); }
}

let cases = 0;
for (const format of Object.keys(contacts)) {
  const stages = format === 'thunderbird_contacts'
    ? ['preview', 'cancel', 'snapshot-nack', 'contact', 'book']
    : ['picker', 'preview', 'snapshot', 'cancel', 'snapshot-nack', 'settings'];
  if (format === 'vcf') stages.push('contact', 'birthday', 'mapping', 'lock', 'book');
  for (const when of stages) {
    await scenario(format, when);
    cases++;
  }
}
console.log(`Mac contact import: ${cases} cases passed with real parsers, projected review, tokened checkpoints, matching save ACK and synthetic disk readback/reopen.`);
