'use strict';
// Refs #860. Use real desktop sources from a checkout or Windows source archive.
// node tests/holiday-coverage-contract.js [repository-root]
// MAGNOLIE_HOLIDAY_REPORT optionally writes the same structured report format as other holiday tests.
const fs = require('node:fs'), path = require('node:path'), Module = require('node:module');
const assert = require('node:assert/strict'), { createHash } = require('node:crypto');
// The Windows suite passes the version and installer name as generic arguments.
const inputs = require('./holiday-test-inputs')(process.argv.length === 3
  ? path.join(path.resolve(process.argv[2]), 'magnolie-organizer-windows') : undefined);
const file = inputs.resolve('magnolie-organizer-windows/tests/holiday-cache.js');
const source = fs.readFileSync(file, 'utf8'), split = 'const cases = [];';
assert.equal(source.split(split).length, 2, 'Existing real desktop harness boundary is unambiguous');
const harness = new Module(file, module); harness.filename = file; harness.paths = Module._nodeModulePaths(path.dirname(file));
harness._compile(source.split(split)[0] + '\nmodule.exports = {boot, entry, scope};', file);
const { boot, entry, scope } = harness.exports;
const cases = [], test = (name, body) => cases.push({ name, body });
const schoolGap = /School holiday coverage could not be confirmed for 2026(?:, 2027)?\./;
const publicGap = /Public holiday coverage could not be confirmed for 2026(?:, 2027)?\./;
const openSettings = b => { b.t.oeffneEinstellungen(); b.w.document.querySelector('#einst-tab-ort').click(); };
const status = b => b.w.document.querySelector('#ort-stand').textContent;
const publicRow = (name, day, providerType = 'Public', temporalScope = 'FullDay') => entry(name, {
  name, von: day, bis: day, art: 'public-holiday', providerType, temporalScope });
const schoolRow = (name, day, providerType = 'School', temporalScope = 'FullDay') => entry(name, {
  name, von: day, bis: day, art: 'school-holiday', providerType, temporalScope });

for (const [name, regions] of [['numeric element', [42]], ['null element', [null]], ['object element', [{}]],
  ['string instead of array', 'DE-SN'], ['array-like object', { length: 1, 0: 'DE-SN' }],
  ['mixed array', ['DE-SN', 42]], ['explicit null array', null]]) {
  test(`Reject invalid raw regions: ${name}`, web => {
    const b = boot(web, [entry('cached')]);
    try {
      const before = b.entries(); b.start();
      assert.doesNotThrow(() => b.reply({ feiertage: [entry('incoming', { name: 'Invalid incoming scope', regions })],
        abrufbereiche: [scope()] }), 'Malformed response is handled without aborting the UI callback');
      assert.deepEqual(b.entries(), before, 'Malformed scope neither overwrites nor adds cached entries');
      assert.doesNotMatch(status(b), /Retrieving holidays/, 'The request settles visibly');
    } finally { b.close(); }
  });
}
for (const [name, metadata] of [['explicit string array', { regions: ['DE-SN'] }],
  ['legacy region field', { regions: undefined, region: 'DE-SN' }]]) {
  test(`Positive region control: ${name}`, web => {
    const b = boot(web, []);
    try {
      b.start(); assert.doesNotThrow(() => b.reply({ feiertage: [entry('incoming', { name: 'Valid regional period', ...metadata })] }));
      assert.equal(b.entries().filter(row => row.name === 'Valid regional period').length, 1,
        'A valid explicitly scoped period is retained even when publication coverage is unconfirmed');
      assert.match(status(b), schoolGap);
    } finally { b.close(); }
  });
}
for (const [country, region] of [['IT', 'IT-TR-BZ'], ['ES', 'ES-MD'], ['LI', ''], ['DE', 'DE-SN']]) {
  test(`Preserve scoped gap status after SaveACK and reopening: ${country}`, web => {
    const b = boot(web, [entry('cached', { country, region, regions: region ? [region] : [], nationwide: !region })], { land: country, region });
    try {
      b.start(2); b.reply({ jahre: [2026, 2027], feiertage: [], abrufbereiche: [] });
      assert.match(status(b), /School holiday coverage could not be confirmed for 2026, 2027\./);
      assert.match(status(b), /Public holiday coverage could not be confirmed for 2026, 2027\./);
      const saved = b.save(), reopened = boot(web, [], {}, saved);
      try {
        openSettings(reopened);
        assert.deepEqual(reopened.entries(), b.entries(), 'Saved entries survive reopening');
        assert.match(status(reopened), /School holiday coverage could not be confirmed for 2026, 2027\./);
        assert.match(status(reopened), /Public holiday coverage could not be confirmed for 2026, 2027\./);
        reopened.w.document.querySelector('#ort-ferien').click();
        assert.doesNotMatch(status(reopened), /School holiday coverage/, 'School opt-out hides the school warning');
        assert.match(status(reopened), publicGap, 'School opt-out does not erase an unchanged public-holiday gap');
        const selector = reopened.w.document.querySelector('#ort-land'); selector.value = 'NL';
        selector.dispatchEvent(new reopened.w.Event('change', { bubbles: true }));
        assert.doesNotMatch(status(reopened), /could not be confirmed/, 'A different country does not inherit this scope warning');
      } finally { reopened.close(); }
      const otherBook = boot(web, [], { land: country, region });
      try { openSettings(otherBook); assert.doesNotMatch(status(otherBook), /could not be confirmed/, 'A different book does not inherit the last book status'); }
      finally { otherBook.close(); }
    } finally { b.close(); }
  });
}
for (const [country, region] of [['IT', 'IT-TR-BZ'], ['ES', 'ES-MD']]) {
  test(`Unselected ${country} school area has no invented school gap after SaveACK and reopening`, web => {
    const b = boot(web, [entry('cached', { country, region, regions: [region] })], { land: country, region: '' });
    try {
      const before = b.entries(), request = b.start(2);
      assert.equal(request.region, ''); assert.deepEqual(request.regionen, []);
      assert.equal(request.regionErforderlich, true); assert.equal(request.ferien, true);
      b.reply({ jahre: [2026, 2027], feiertage: [], abrufbereiche: [] });
      assert.deepEqual(b.entries(), before, 'An unselected area cannot erase the independently scoped cached period');
      assert.doesNotMatch(status(b), /School holiday coverage/);
      assert.match(status(b), publicGap, 'The public calendar remains independently unconfirmed');
      const reopened = boot(web, [], {}, b.save());
      try {
        openSettings(reopened);
        assert.deepEqual(reopened.entries(), before);
        assert.equal(reopened.t.daten().einstellungen.ort.region, '');
        assert.doesNotMatch(status(reopened), /School holiday coverage/);
        assert.match(status(reopened), publicGap);
        const selector = reopened.w.document.querySelector('#ort-region');
        assert.ok([...selector.options].some(option => option.value === region));
        selector.value = region; selector.dispatchEvent(new reopened.w.Event('change', { bubbles: true }));
        assert.doesNotMatch(status(reopened), /could not be confirmed/, 'The prior country request cannot certify or warn for a newly selected region');
        const selected = reopened.start(2); assert.equal(selected.region, region);
        reopened.reply({ jahre: [2026, 2027], feiertage: [], abrufbereiche: [] });
        assert.match(status(reopened), schoolGap, 'A genuine selected school request reports its missing years');
        assert.match(status(reopened), publicGap);
        assert.deepEqual(reopened.entries(), before);
      } finally { reopened.close(); }
    } finally { b.close(); }
  });
}
test('Only school calendar markers cannot certify a school scope', web => {
  const b = boot(web, [entry('cached')]);
  try {
    b.start(); b.reply({ abrufbereiche: [scope(), scope('DE-SN', 'public-holiday')], feiertage: [
      schoolRow('Term ends', '2026-06-01', 'EndOfLessons'),
      publicRow('New Year', '2026-01-01'), publicRow('Statutory year-end fixture', '2026-12-31')] });
    assert.ok(b.entries().some(row => row.id === 'cached'), 'The old genuine school period is preserved');
    assert.match(status(b), schoolGap, 'The scope remains unconfirmed without a genuine School row');
  } finally { b.close(); }
});
test('Full statutory public days may witness the edges of a genuine school scope', web => {
  const b = boot(web, [entry('cached')]);
  try {
    b.start(); b.reply({ abrufbereiche: [scope(), scope('DE-SN', 'public-holiday')], feiertage: [
      schoolRow('Genuine school period', '2026-06-01'),
      publicRow('New Year', '2026-01-01'), publicRow('Statutory year-end fixture', '2026-12-31')] });
    assert.ok(!b.entries().some(row => row.id === 'cached'), 'The confirmed scope replaces its obsolete cached period');
    assert.ok(b.entries().some(row => row.name === 'Genuine school period'));
    assert.doesNotMatch(status(b), /could not be confirmed/);
  } finally { b.close(); }
});
for (const [type, temporal] of [['Bank', 'FullDay'], ['Optional', 'FullDay'], ['Public', 'HalfDay']]) {
  test(`Special public day cannot certify the school year-end: ${type}/${temporal}`, web => {
    const b = boot(web, [entry('cached')]);
    try {
      b.start(); b.reply({ abrufbereiche: [scope(), scope('DE-SN', 'public-holiday')], feiertage: [
        schoolRow('Genuine school period', '2026-06-01'), publicRow('New Year', '2026-01-01'),
        publicRow('Special year-end fixture', '2026-12-31', type, temporal)] });
      assert.ok(b.entries().some(row => row.id === 'cached'));
      assert.match(status(b), schoolGap);
    } finally { b.close(); }
  });
}
test('Status counts genuine full public and school days separately from special entries', web => {
  const b = boot(web, [publicRow('Public', '2026-05-01'), publicRow('Bank', '2026-05-02', 'Bank'),
    publicRow('Optional', '2026-05-03', 'Optional'), publicRow('Half', '2026-05-04', 'Public', 'HalfDay'),
    schoolRow('School', '2026-06-01'), schoolRow('Start', '2026-06-02', 'BackToSchool'), schoolRow('End', '2026-06-03', 'EndOfLessons')]);
  try {
    openSettings(b);
    assert.match(status(b), /\b1 public holiday\b/);
    assert.match(status(b), /\b1 holiday period\b/);
    assert.doesNotMatch(status(b), /\b[234] public holidays\b|\b[23] holiday periods\b/);
    assert.equal(b.entries().length, 7, 'Special entries stay available as information; count corrections do not delete them');
  } finally { b.close(); }
});
test('School-calendar information alone is not counted as a holiday period', web => {
  const b = boot(web, [schoolRow('Start', '2026-06-02', 'BackToSchool'), schoolRow('End', '2026-06-03', 'EndOfLessons')]);
  try { openSettings(b); assert.doesNotMatch(status(b), /\b[12] holiday periods?\b/); assert.equal(b.entries().length, 2); }
  finally { b.close(); }
});
(async () => {
const results = [], pattern = process.env.MAGNOLIE_COVERAGE_CASE ? new RegExp(process.env.MAGNOLIE_COVERAGE_CASE) : null;
for (const web of inputs.webRoots) for (const item of cases) {
  if (pattern && !pattern.test(item.name)) continue;
  try { item.body(web); results.push({ web, name: item.name, passed: true }); }
  catch (error) { results.push({ web, name: item.name, passed: false, error: error.stack }); console.error(`${web}: ${item.name}\n${error.stack}`); }
  finally { await new Promise(resolve => setImmediate(resolve)); if (global.gc) global.gc(); }
}
const report = { at: new Date().toISOString(), source_sha256: Object.fromEntries(inputs.webRoots.map(web =>
  [`${web}/anwendung.js`, createHash('sha256').update(inputs.read(`${web}/anwendung.js`)).digest('hex')])),
  passed: results.filter(row => row.passed).length, total: results.length, results };
const reportPath = process.env.MAGNOLIE_HOLIDAY_REPORT || process.env.MAGNOLIE_COVERAGE_REPORT;
if (reportPath) fs.writeFileSync(reportPath, JSON.stringify(report, null, 2) + '\n');
console.log(`Holiday coverage contract: ${report.passed}/${report.total} checks passed.`);
if (report.passed !== report.total) process.exitCode = 1;
})().catch(error => { console.error(error); process.exitCode = 1; });
