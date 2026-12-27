import assert from 'node:assert/strict';
import requestDesktopUpdate from './desktop_update_fixture.cjs';
import fs from 'node:fs';
import { webcrypto } from 'node:crypto';
import { boot, tick } from './ui_harness.mjs';

const fixture = JSON.parse(fs.readFileSync(process.argv[3], 'utf8'));
assert.equal(fixture.response.ok, true);
const payload = { ...fixture.response.result, art: 'lotus', abgebrochen: false, datei: fixture.response.name };
let checks = 0;
const equal = (actual, expected, label) => {
  const plain = value => value === undefined ? undefined : JSON.parse(JSON.stringify(value));
  assert.deepEqual(plain(actual), plain(expected), label); checks++;
};
async function environment(notes = []) {
  const b = await boot(process.argv[2]);
  Object.defineProperty(b.w.crypto, 'subtle', { value: webcrypto.subtle });
  b.w.MacBeta.receive('init', { daten: {
    termine: [], aufgaben: [], kontakte: [], notizen: notes,
    futureRoot: { preserve: ['unknown', { value: 17 }] },
    einstellungen: { allgemein: { handbuchHinweisGezeigt: true }, regional: { homeCountry: 'DE' } }
  }, neu: false, regional: { language: 'en', timeZone: 'Europe/Berlin' } });
  const seen = new Set(), clicked = new WeakSet();
  b.receiptErrors = [];
  b.pump = async ({ saves = true, saveOK = true, snapshots = true, apply = false } = {}) => {
    for (const message of [...b.messages]) {
      const key = message.cmd + ':' + (message.id ?? message.token ?? '');
      if (seen.has(key)) continue;
      if (message.cmd === 'speichern' && saves) {
        seen.add(key); b.w.MacBeta.receive('gespeichert', { id: message.id, ok: saveOK, fehler: saveOK ? '' : 'Synthetic failed write' });
      }
      if (message.cmd === 'mutations_snapshot' && snapshots) {
        seen.add(key);
        try { b.w.MacBeta.receive('mutationsSnapshot', { token: message.token, ok: true }); }
        catch (error) { b.receiptErrors.push(String(error?.message || error)); }
      }
    }
    if (apply) {
      const button = b.w.document.querySelector('[data-import-anwenden]');
      if (button && !button.disabled && button.closest('[aria-busy]')?.getAttribute('aria-busy') !== 'true' && !clicked.has(button)) {
        clicked.add(button); button.click();
      }
    }
    await tick();
  };
  b.until = async (condition, options = {}) => {
    for (let n = 0; n < 800; n++) { if (condition()) return; await b.pump(options); }
    throw new Error('Actual file import did not finish: ' + JSON.stringify({ receiptErrors: b.receiptErrors,
      dialog: b.w.document.querySelector('[data-import-anwenden]')?.closest('section')?.textContent.slice(0, 1600),
      messages: b.messages.slice(-4).map(m => ({ cmd: m.cmd, id: m.id, token: m.token })) }));
  };
  b.prepare = async (format = 'lotus', schoolHolidayToken = '') => {
    let result, error;
    b.w.App.macOSBetaPrepareFileImport(format, schoolHolidayToken).then(value => { result = value; }, value => { error = value; });
    await b.until(() => result || error);
    if (error) throw error;
    assert.equal(typeof result.token, 'string'); checks++;
    return result.token;
  };
  await b.pump(); await b.pump();
  return b;
}

const b = await environment();
try {
  const before = JSON.stringify(b.t.daten());
  const token = await b.prepare();
  equal(JSON.stringify(b.t.daten()), before, 'Preparing the native import changes no book content');
  let outcome, error;
  b.w.App.macOSBetaCommitFileImport(structuredClone(payload), token).then(value => { outcome = value; }, value => { error = value; });
  await b.until(() => b.w.document.querySelector('[data-import-anwenden]') || error, { saves: false });
  assert.ifError(error); checks++;
  equal(JSON.stringify(b.t.daten()), before, 'Actual OR6 contact preview precedes every collection mutation');
  await b.until(() => b.messages.some(m => m.cmd === 'speichern' && JSON.parse(m.text).notizen?.length === 1) || error,
    { saves: false, apply: true });
  assert.ifError(error); checks++;
  equal(outcome, undefined, 'No successful file-import receipt before the final save ACK');
  const pending = b.messages.filter(m => m.cmd === 'speichern').at(-1);
  b.w.MacBeta.receive('gespeichert', { id: pending.id + 10000, ok: true }); await tick();
  equal(outcome, undefined, 'An unrelated save ACK does not complete the import');
  await b.until(() => outcome || error, { apply: true });
  assert.ifError(error); checks++;
  equal(outcome, { ok: true, changed: true, saveConfirmed: true }, 'Success follows the canonical durable-save callback');
  equal(b.t.daten().futureRoot, { preserve: ['unknown', { value: 17 }] }, 'Unrelated root values remain intact');
  for (const [kind, field] of [['contact', 'kontakte'], ['appointment', 'termine'], ['task', 'aufgaben'], ['note', 'notizen']]) {
    equal(b.t.daten()[field].length, 1, 'Exactly one original OR6 ' + kind);
    for (const [key, value] of Object.entries(fixture.expected[kind])) {
      // The original native fixture intentionally uses example.invalid. The
      // shared desktop UI rejects that domain; a second real OR6 source below
      // proves that accepted .test addresses remain intact through persistence.
      const expected = kind === 'contact' && key === 'email' ? '' : value;
      equal(b.t.daten()[field][0][key], expected, 'Original fixture with shared validation ' + kind + '.' + key);
    }
  }
  const saved = JSON.parse(b.messages.filter(m => m.cmd === 'speichern').at(-1).text);
  for (const field of ['termine', 'aufgaben', 'kontakte', 'notizen']) equal(saved[field], b.t.daten()[field], 'Save payload retains complete ' + field);
  b.w.MacBeta.receive('init', { daten: saved, neu: false, regional: { language: 'en', timeZone: 'Europe/Berlin' } });
  await b.pump();
  for (const field of ['termine', 'aufgaben', 'kontakte', 'notizen']) {
    equal(b.t.daten()[field].length, saved[field].length, 'Reopened book retains the ' + field + ' count');
    for (const row of saved[field]) {
      const reopened = b.t.daten()[field].find(item => item.id === row.id);
      assert.ok(reopened); checks++;
      equal(Object.fromEntries(Object.keys(row).map(key => [key, reopened[key]])), row,
        'Reopen preserves every saved ' + field + ' value while allowing shared default fields');
    }
  }
  const secondToken = await b.prepare();
  outcome = error = undefined;
  b.w.App.macOSBetaCommitFileImport(structuredClone(payload), secondToken).then(value => { outcome = value; }, value => { error = value; });
  await b.until(() => outcome || error, { apply: true });
  assert.ifError(error); checks++;
  for (const field of ['termine', 'aufgaben', 'kontakte', 'notizen']) equal(b.t.daten()[field].length, 1, 'Reimport does not duplicate ' + field);
  const staleToken = await b.prepare();
  b.t.daten().futureRoot.changedDuringPicker = true;
  await assert.rejects(b.w.App.macOSBetaCommitFileImport(structuredClone(payload), staleToken), /Conflict/); checks++;
  b.w.App.macOSBetaCancelFileImport(staleToken);
  const validSource = fixture.validContactResponse;
  assert.equal(validSource.ok, true); checks++;
  const validToken = await b.prepare();
  outcome = error = undefined;
  b.w.App.macOSBetaCommitFileImport({ ...structuredClone(validSource.result), art: 'lotus', abgebrochen: false, datei: validSource.name }, validToken)
    .then(value => { outcome = value; }, value => { error = value; });
  await b.until(() => outcome || error, { apply: true });
  assert.ifError(error); checks++;
  const grace = b.t.daten().kontakte.find(contact => contact.vorname === 'Grace' && contact.firma === 'OR6-222');
  assert.ok(grace); checks++;
  equal(grace.email, 'grace.or6@example.test', 'Actual OR6 .test email survives preview, apply and save');
  equal(JSON.parse(b.messages.filter(m => m.cmd === 'speichern').at(-1).text).kontakte.find(contact => contact.id === grace.id).email,
    'grace.or6@example.test', 'Confirmed save contains the original accepted OR6 address');
} finally { b.close(); }

{
  const b = await environment();
  try {
    const source = fixture.thunderbirdCalendarResponse;
    const calendar = { ...source.result, art: source.format, datei: source.name };
    const cancelToken = await b.prepare(source.format);
    b.w.App.macOSBetaCancelFileImport(cancelToken);
    await assert.rejects(b.w.App.macOSBetaCommitFileImport(calendar, cancelToken), /Conflict/); checks++;
    equal(b.t.daten().termine.length, 0, 'Cancelling the Thunderbird picker leaves no dates');

    const token = await b.prepare(source.format);
    let outcome, error;
    b.w.App.macOSBetaCommitFileImport(calendar, token).then(value => { outcome = value; }, value => { error = value; });
    await b.until(() => b.messages.some(m => m.cmd === 'speichern' && JSON.parse(m.text).termine?.length === 2) || error, { saves: false });
    assert.ifError(error); checks++;
    equal(outcome, undefined, 'Thunderbird import waits for durable save');
    await b.until(() => outcome || error);
    assert.ifError(error); checks++;
    equal(outcome, { ok: true, changed: true, saveConfirmed: true }, 'Two distinct appointments and one task are saved');

    const saved = JSON.parse(b.messages.filter(m => m.cmd === 'speichern').at(-1).text);
    b.w.MacBeta.receive('init', { daten: saved, neu: false, regional: { language: 'en', timeZone: 'Europe/Berlin' } });
    await b.pump();
    const appointments = b.t.daten().termine;
    equal(appointments.map(t => [t.uid, t.icsQuelleId]).sort(), [
      ['same-uid', 'thunderbird:aaaaaaaaaaaaaaaaaaaa:local-a'],
      ['same-uid', 'thunderbird:aaaaaaaaaaaaaaaaaaaa:local-b'],
    ], 'Sources with equal native UIDs survive readback');
    const timed = appointments.find(t => t.titel === 'Second 02:30');
    assert.ok(timed.icsRoundtrip.includes('DTSTART:20261025T013000Z')); checks++;
    equal(timed.alarme.map(alarm => [alarm.offsetMinuten, alarm.related, alarm.quelle]),
      [[15, 'START', 'ics']], 'The deliberate Thunderbird alarm survives reload');
    equal(b.t.daten().aufgaben.map(t => [t.icsImportUid, t.faellig]), [['task-without-date', '']], 'An undated task remains undated');

    const again = await b.prepare(source.format);
    equal(await b.w.App.macOSBetaCommitFileImport(calendar, again),
      { ok: true, changed: false, saveConfirmed: false }, 'Reimport publishes no duplicate rows');

    const lateToken = await b.prepare(source.format);
    const many = Array.from({ length: 1001 }, (_, index) => ({ ...calendar.termine[0], uid: 'new-' + index }));
    let timerIndex = b.timers.length;
    const late = b.w.App.macOSBetaCommitFileImport({ ...calendar, termine: many }, lateToken);
    let settled = false;
    const refused = assert.rejects(late, /Conflict/).finally(() => { settled = true; });
    b.t.daten().futureRoot.duringNormalization = true;
    for (let batch = 0; batch < 3; batch++) {
      const timer = b.timers[timerIndex++];
      equal(timer?.delay, 0, 'Calendar normalization yields between batches');
      timer.fn();
      await tick();
    }
    await b.until(() => settled);
    await refused; checks++;
    equal(b.t.daten().termine.length, 2, 'A change during batched import prevents the source merge');
    equal(b.t.daten().futureRoot.duringNormalization, true, 'The late change is retained');
  } finally { b.close(); }
}

for (const mode of ['save-rejected', 'renderer-threw']) {
  const b = await environment();
  try {
    const token = await b.prepare();
    let outcome, error;
    const appearance = b.w.MagnolieAppearance;
    if (mode === 'renderer-threw') b.w.MagnolieAppearance = { ...appearance, update() { throw new Error('Synthetic renderer failure after OR6 append'); } };
    b.w.App.macOSBetaCommitFileImport(structuredClone(payload), token).then(value => { outcome = value; }, value => { error = value; });
    await b.until(() => outcome || error, { apply: true, saveOK: mode !== 'save-rejected' });
    b.w.MagnolieAppearance = appearance;
    assert.ok(error, mode + ' must not return a successful receipt'); checks++;
    assert.match(String(error.message), /saving was not confirmed|Synthetic/i); checks++;
    equal(outcome, undefined, mode + ' does not report success');
    for (const field of ['termine', 'aufgaben', 'kontakte', 'notizen']) equal(b.t.daten()[field].length, 1, mode + ' retains the appended ' + field);
    b.t.speichereJetzt();
    for (let n = 0; n < 12; n++) await b.pump();
    const saved = JSON.parse(b.messages.filter(m => m.cmd === 'speichern').at(-1).text);
    for (const field of ['termine', 'aufgaben', 'kontakte', 'notizen']) equal(saved[field].length, 1, mode + ' retry saves exactly the retained ' + field);
  } finally { b.close(); }
}

// Deliver a pending desktop result at the native picker/parser boundary.
for (const format of ['vcf', 'ldif', 'claws', 'lotus']) {
  const b = await environment();
  try {
    const reply = requestDesktopUpdate(b.w);
    const token = await b.prepare(format);
    reply({ ok: false, fehler: 'test update status', version: '1.0',
      url: 'https://example.test/update', sha256: 'a'.repeat(64) });
    const incoming = { art: format, kontakte: [{ vorname: 'Alice', nachname: 'Beispiel' }] };
    const commit = b.w.App.macOSBetaCommitFileImport(incoming, token);
    if (format === 'lotus') {
      await assert.rejects(commit, /Conflict/); checks++;
      b.w.App.macOSBetaCancelFileImport(token);
    } else {
      let receipt, error;
      commit.then(value => { receipt = value; }, value => { error = value; });
      await b.until(() => b.w.document.querySelector('[data-import-anwenden]') || error);
      assert.ifError(error); checks++;
      const dialog = b.w.document.querySelector('[data-import-anwenden]').closest('[role=dialog]');
      Array.from(dialog.querySelectorAll('button')).find(button => button.textContent === 'Cancel').click();
      await b.until(() => receipt || error);
      assert.ifError(error); checks++;
      equal(receipt, { ok: true, changed: false, saveConfirmed: false }, format + ' cancellation cannot claim the update as an import');
      equal(b.t.daten().kontakte.length, 0, format + ' cancellation leaves no contact');
      equal(b.t.daten().einstellungen.update.letzterFehler, 'test update status', format + ' retains the independent callback');
    }
  } finally { b.close(); }
}

for (const phase of ['picker', 'preview']) {
  const b = await environment();
  try {
    const token = await b.prepare('vcf'), book = b.t.daten();
    const changeSetting = () => { book.einstellungen.update.automatisch = !book.einstellungen.update.automatisch; };
    if (phase === 'picker') changeSetting();
    const commit = b.w.App.macOSBetaCommitFileImport({ art: 'vcf', kontakte: [{ vorname: 'Alice', nachname: 'Beispiel' }] }, token);
    const rejected = assert.rejects(commit, error => error.message === 'Conflict');
    if (phase === 'preview') {
      await b.until(() => b.w.document.querySelector('[data-import-anwenden]')?.closest('[aria-busy]')?.getAttribute('aria-busy') === 'false');
      changeSetting();
      b.w.document.querySelector('[data-import-anwenden]').click();
    }
    await rejected; checks++;
    equal(book.kontakte.length, 0, phase + ' setting conflict leaves no contact');
    b.w.App.macOSBetaCancelFileImport(token);
  } finally { b.close(); }
}
for (const selected of [false, true]) {
  const b = await environment();
  try {
    const source = fixture.schoolCalendarResponse;
    equal(source.result.termine.length, 7, 'Original OpenHolidays ICS traversed the actual isolated file parser');
    let schoolHolidayToken = '';
    if (selected) {
      b.t.starteSchulferienImport();
      const request = b.messages.filter(message => message.cmd === 'import').at(-1);
      equal(request.art, 'ics', 'Explicit holiday action uses normal native ICS file selection');
      assert.equal(typeof request.schulferienToken, 'string'); checks++;
      schoolHolidayToken = request.schulferienToken;
    }
    const token = await b.prepare('ics', schoolHolidayToken);
    // A provider-controlled token never supplies local intent. The adapter
    // replaces it with the one bound to prepare(), or removes it entirely.
    const incoming = { ...structuredClone(source.result), art: 'ics', datei: source.name,
      schulferienToken: 'untrusted-calendar-token' };
    let receipt, error;
    b.w.App.macOSBetaCommitFileImport(incoming, token).then(value => { receipt = value; }, value => { error = value; });
    await b.until(() => receipt || error);
    assert.ifError(error); checks++;
    equal(receipt, { ok: true, changed: true, saveConfirmed: true }, 'ICS import waits for the normal durable-save receipt');
    assert.notEqual(b.w.document.querySelector('#zettel')?.textContent, 'Conflict', 'Post-commit token cleanup is idempotent'); checks++;
    const saved = JSON.parse(b.messages.filter(message => message.cmd === 'speichern').at(-1).text);
    equal(saved.termine.map(item => [item.uid, item.datum, item.endDatum, item.titel]),
      source.result.termine.map(item => [item.uid, item.datum, item.endDatum, item.titel]),
      'Original school periods and names remain present after the real parser and canonical merge');
    const sourceID = source.result.termine[0].icsQuelleId;
    equal(saved.einstellungen.erinnerung.schulferienQuellen,
      selected ? [{ feld: 'icsQuelleId', id: sourceID }] : [],
      selected ? 'Explicit school file selection saves its exact source policy with the imported periods'
        : 'Ordinary ICS selection does not infer a holiday source from PRODID, titles, categories or payload token');
    const book = b.t.daten();
    Object.assign(book.einstellungen.erinnerung, { an: true, vorlauf: 0 });
    b.at(new Date(+b.t.terminZeitpunkt(book.termine[0])).toISOString());
    b.t.pruefeErinnerungen();
    equal(b.messages.filter(message => message.cmd === 'erinnerung_zeigen').length, selected ? 0 : 1,
      'Actual Mac scheduler observes the explicit source selection immediately after import');
    if (selected) {
      const prior = b.messages.filter(message => message.cmd === 'import').length;
      b.t.starteSchulferienImport();
      const next = b.messages.filter(message => message.cmd === 'import').at(-1);
      equal(b.messages.filter(message => message.cmd === 'import').length, prior + 1, 'Successful import releases its one-use school intention');
      const cancelled = await b.prepare('ics', next.schulferienToken);
      b.w.App.macOSBetaCancelFileImport(cancelled);
      b.t.starteSchulferienImport();
      equal(b.messages.filter(message => message.cmd === 'import').length, prior + 2, 'Native picker cancellation releases the school intention for retry');
      equal(book.einstellungen.erinnerung.schulferienQuellen, saved.einstellungen.erinnerung.schulferienQuellen,
        'Cancelled retry retains the already saved source choice');
    }
  } finally { b.close(); }
}
for (const mode of ['native-busy', 'native-failure', 'projected-busy']) {
  const b = await environment();
  try {
    const active = mode === 'native-failure' ? '' : await b.prepare('lotus');
    const before = JSON.stringify(b.t.daten());
    b.t.starteSchulferienImport();
    const request = b.messages.filter(message => message.cmd === 'import').at(-1);
    assert.ok(request.schulferienToken); checks++;
    if (mode === 'projected-busy') {
      await assert.rejects(b.w.App.macOSBetaPrepareFileImport('ics', request.schulferienToken), /not available/); checks++;
    } else if (mode === 'native-failure') {
      b.w.MacBeta.receive('failure', { cmd: 'import', art: 'ics', schulferienToken: request.schulferienToken,
        ok: false, fehler: 'File import is unavailable before prepare.' });
    } else {
      // The native host's generation-bound defer sends this callback even if
      // FileImportHost.begin declines because a normal file picker is busy.
      b.w.MacBeta.receive('importErgebnis', { art: 'ics', schulferienToken: request.schulferienToken, abgebrochen: true });
    }
    equal(JSON.stringify(b.t.daten()), before, mode + ' releases intent without changing any document domain');
    if (active) b.w.App.macOSBetaCancelFileImport(active);
    b.t.starteSchulferienImport();
    equal(b.messages.filter(message => message.cmd === 'import').length, 2, mode + ' allows a new explicit selection');
    const retry = b.messages.filter(message => message.cmd === 'import').at(-1);
    assert.notEqual(retry.schulferienToken, request.schulferienToken, mode + ' retry has an independent token'); checks++;
    b.w.MacBeta.receive('importErgebnis', { art: 'ics', schulferienToken: retry.schulferienToken, abgebrochen: true });
  } finally { b.close(); }
}
const distinctPairs = [{ titel: 'A|B', text: 'C' }, { titel: 'A', text: 'B|C' }];
assert.equal(fixture.boundaryNoteResponses.length, 2);
for (const [index, response] of fixture.boundaryNoteResponses.entries()) {
  const pair = index === 0 ? distinctPairs : [...distinctPairs].reverse();
  const fields = notes => Array.from(notes, ({ titel, text }) => ({ titel, text }));
  equal(fields(response.result.notizen), [...pair, pair[0]], 'Actual Lotus CSV parser preserves all field boundaries');
  for (const existing of [false, true]) {
    const b = await environment(existing ? [{ ...pair[0], id: 'existing-note' }] : []);
    try {
      async function importCSV() {
        const token = await b.prepare('lotus');
        let result, error;
        const notes = { ...structuredClone(response.result), art: 'lotus', abgebrochen: false, datei: response.name };
        b.w.App.macOSBetaCommitFileImport(notes, token).then(value => { result = value; }, failure => { error = failure; });
        await b.until(() => result || error);
        assert.ifError(error);
        return result;
      }
      const imported = await importCSV();
      equal(fields(b.t.daten().notizen), pair, 'Lotus CSV import retains distinct title/text pairs and skips the true duplicate');
      equal(imported, { ok: true, changed: true, saveConfirmed: true }, 'Distinct notes are confirmed by the matching save');
      const saved = JSON.parse(b.messages.filter(message => message.cmd === 'speichern').at(-1).text);
      const ids = saved.notizen.map(note => note.id);
      if (existing) equal(ids[0], 'existing-note', 'The existing note keeps its identity');
      b.w.MacBeta.receive('init', { daten: saved, neu: false, regional: { language: 'en', timeZone: 'Europe/Berlin' } });
      equal(fields(b.t.daten().notizen), pair, 'Both distinct notes reopen with their original fields');
      equal(await importCSV(), { ok: true, changed: false, saveConfirmed: false }, 'Reimport finds only genuine duplicates');
      equal(Array.from(b.t.daten().notizen, note => note.id), ids, 'Reimport leaves the saved identities alone');
    } finally { b.close(); }
  }
}
console.log(`Actual file helper and projected Mac file import: ${checks} checks; Lotus OR6/CSV and school ICS, real contact preview and shared Save-ACK path; synthetic transport, no native persistence claim.`);
