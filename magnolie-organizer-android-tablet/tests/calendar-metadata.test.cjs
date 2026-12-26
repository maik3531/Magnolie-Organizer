'use strict';

// Refs #919. Use the same independent JSON oracle as the native SaveACK/reopen
// suite. This host test exercises product functions, without a native bridge,
// account transport, package installation or a claim of native persistence.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const root = path.resolve(__dirname, '..');
const fixtureText = fs.readFileSync(path.join(root,
  'app/src/androidTest/assets/calendar-metadata-919.json'), 'utf8');
const fixture = JSON.parse(fixtureText);
const clone = value => JSON.parse(JSON.stringify(value));
const collections = ['termine', 'aufgaben', 'kontakte', 'notizen', 'jahrestage'];
const editorFields = ['datum', 'endDatum', 'titel', 'ort', 'zeit', 'endZeit', 'notiz',
  'kategorien', 'akzentFarbe', 'vertraulich', 'vorlaeufig', 'kostenstelle', 'kunde',
  'individuelleErinnerungTage', 'standardErinnerung', 'alarme', 'kalenderQuelle',
  'syncKalenderUid', 'organisator', 'teilnehmer', 'kalenderAnhaenge', 'wiederholung', 'aufgaben'];
const editorValues = entry => ({...Object.fromEntries(editorFields.map(name => [name, clone(entry[name])])),
  titel: fixture.edit.title, geaendert: 1928836800000});

function expectedFields(book, edited) {
  assert.deepEqual(clone(book.termine.map(item => item.id)), fixture.book.termine.map(item => item.id),
    'all three exact local IDs and their order must survive');
  for (const expected of fixture.book.termine) {
    const actual = book.termine.find(item => item.id === expected.id);
    for (const [field, value] of Object.entries(expected)) {
      const wanted = edited && expected.id === fixture.edit.id && field === 'titel'
        ? fixture.edit.title : value;
      assert.ok(Object.hasOwn(actual, field), expected.id + ': missing own field ' + field);
      assert.deepEqual(clone(actual[field]), wanted,
        expected.id + ': complete field value changed: ' + field);
    }
  }
  for (const name of collections.filter(name => name !== 'termine'))
    assert.deepEqual(clone(book[name]), fixture.book[name], 'unrelated collection changed: ' + name);
}

function product(source, filename) {
  const start = source.indexOf('(function () {');
  const end = source.lastIndexOf('  if (document.readyState === "loading"');
  assert.ok(start >= 0 && end > start, 'product IIFE/start boundary changed');
  // Only the startup section is omitted. All tested normalization and editor
  // commit helpers below are the unmodified functions from the supplied file.
  const code = source.slice(start, end) + `
    return {normalisiere, wendeTerminWerteAn,
      setBook: book => { DATEN = book; }};
  })();`;
  const time = {
    zoneId: () => 'UTC',
    has: zone => zone === 'UTC',
    candidates: (zone, parts) => {
      assert.equal(zone, 'UTC', 'metadata fixture must not require another time zone');
      return [Date.UTC(parts.year, parts.month - 1, parts.day, parts.hour, parts.minute, parts.second || 0)];
    },
    offsetAt: () => 0,
    wallParts: (_zone, date) => ({year: date.getUTCFullYear(), month: date.getUTCMonth() + 1,
      day: date.getUTCDate(), hour: date.getUTCHours(), minute: date.getUTCMinutes(),
      second: date.getUTCSeconds()})
  };
  return vm.runInNewContext(code, {
    window: {addEventListener() {}}, document: {addEventListener() {}},
    navigator: {}, localStorage: {}, MagnolieTime: time
  }, {filename, timeout: 10000});
}

function verifySource(filename) {
  const source = fs.readFileSync(filename, 'utf8');
  const checks = [
    ['normalization preserves complete metadata and separate source identities', p => {
      expectedFields(p.normalisiere(clone(fixture.book)), false);
    }],
    ['JSON reopen preserves independently specified field values', p => {
      const first = p.normalisiere(clone(fixture.book));
      expectedFields(p.normalisiere(clone(first)), false);
    }],
    ['ordinary editor commit changes only the requested stable field', p => {
      const book = p.normalisiere(clone(fixture.book));
      p.setBook(book);
      const entry = book.termine.find(item => item.id === fixture.edit.id);
      const untouched = clone(book.termine.filter(item => item.id !== fixture.edit.id));
      // These are the fields passed by the normal title-only editor save.
      // The Android suite separately operates the real editor controls.
      const values = editorValues(entry);
      assert.equal(p.wendeTerminWerteAn(entry, values), true, 'editor commit was rejected');
      expectedFields(book, true);
      assert.deepEqual(clone(book.termine.filter(item => item.id !== fixture.edit.id)), untouched,
        'editor changed either untouched appointment');
      assert.ok(entry.icsRoundtrip.includes('LOCATION:' + entry.ort),
        'actual editor commit did not rebuild the structured ICS fields');
    }],
    ['edited book survives JSON reopen without additional collection changes', p => {
      const book = p.normalisiere(clone(fixture.book));
      p.setBook(book);
      const entry = book.termine.find(item => item.id === fixture.edit.id);
      const values = editorValues(entry);
      assert.equal(p.wendeTerminWerteAn(entry, values), true, 'editor commit was rejected');
      const serialized = clone(book);
      const reopened = p.normalisiere(clone(serialized));
      expectedFields(reopened, true);
      for (const name of collections) assert.deepEqual(clone(reopened[name]), serialized[name],
        'reopen changed saved collection: ' + name);
    }]
  ];
  let passed = 0;
  for (const [name, check] of checks) {
    try {
      check(product(source, filename));
      assert.equal(JSON.stringify(fixture), JSON.stringify(JSON.parse(fixtureText)),
        'test mutated the independent fixture');
      console.log('PASS ' + path.relative(path.dirname(root), filename) + ': ' + name);
      passed++;
    } catch (error) {
      console.error('FAIL ' + path.relative(path.dirname(root), filename) + ': ' + name + '\n' + error.message);
    }
  }
  return {passed, checks: checks.length};
}

assert.equal(fixture.schema, 1);
assert.equal(fixture.book.version, 6);
assert.equal(fixture.book.termine.length, 3);
assert.equal(new Set(fixture.book.termine.map(item => item.id)).size, 3);
assert.ok(fixture.book.termine.some(item => item.id === fixture.edit.id && item.titel !== fixture.edit.title));
assert.equal(fixture.book.termine[0].uid, fixture.book.termine[1].uid);
assert.notEqual(fixture.book.termine[0].syncKalenderUid, fixture.book.termine[1].syncKalenderUid);
if (process.argv.length > 3) throw Error('usage: node calendar-metadata.test.cjs [exact/path/to/anwendung.js]');
const sources = process.argv[2] ? [path.resolve(process.argv[2])] : [
  path.join(root, '../magnolie-organizer/web/anwendung.js'),
  path.join(root, '../magnolie-organizer-windows/app/web/anwendung.js')
];
let passed = 0, checks = 0;
for (const filename of sources) {
  const result = verifySource(filename); passed += result.passed; checks += result.checks;
}
console.log(`Calendar metadata storage fixture: ${passed}/${checks} host cases passed; native SaveACK/reopen is a separate suite.`);
if (passed !== checks) process.exitCode = 1;
