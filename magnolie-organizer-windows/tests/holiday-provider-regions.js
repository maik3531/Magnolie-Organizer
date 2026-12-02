"use strict";
// #860: captured provider replies -> actual Python -> both complete desktop apps.
const fs = require("node:fs"), path = require("node:path"), os = require("node:os"), Module = require("node:module");
const assert = require("node:assert/strict"), {execFileSync} = require("node:child_process");
const root = path.resolve(__dirname, "../.."), scratch = fs.mkdtempSync(path.join(os.tmpdir(), "calendar-regions-860-"));
const source = path.join(__dirname, "holiday-cache.js"), text = fs.readFileSync(source, "utf8");
assert.equal(text.split("const cases = [];").length, 2);
const mod = new Module(source, module); mod.filename = source; mod.paths = Module._nodeModulePaths(__dirname);
mod._compile(text.split("const cases = [];")[0] + "\nmodule.exports = {boot};", source);
const {boot} = mod.exports, actualFile = path.join(scratch, "actual.json");
execFileSync(process.env.MAGNOLIE_PYTHON || process.env.PYTHON || "python3", ["-B",
  path.join(root, "magnolie-organizer/pruefungen/test_holiday_provider_regions.py"), "--emit-responses", actualFile],
  {cwd: root, encoding: "utf8", maxBuffer: 8 * 1024 * 1024});
const actual = JSON.parse(fs.readFileSync(actualFile, "utf8"));
const plain = value => JSON.parse(JSON.stringify(value));
function settings(b) { b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-ort").click(); }
function choose(b, country, region = "") {
  settings(b);
  const select = b.w.document.querySelector("#ort-land");
  select.value = country; select.dispatchEvent(new b.w.Event("change", {bubbles: true}));
  const areas = b.w.document.querySelector("#ort-region");
  assert.ok(areas);
  assert.deepEqual([...areas.options].map(o => o.value).filter(Boolean), actual.profiles[country].regions,
    "Country choices use exactly the audited metadata, without foreign areas");
  assert.equal(b.t.daten().einstellungen.ort.region, "", "Country change clears the previous region");
  if (region) { areas.value = region; areas.dispatchEvent(new b.w.Event("change", {bubbles: true})); }
}
function importScope(b, region) {
  const sample = actual.cases.find(c => c.query.region === region); assert.ok(sample);
  choose(b, sample.query.land, region);
  const request = b.start();
  assert.equal(request.land, sample.query.land); assert.equal(request.region, region);
  assert.deepEqual(request.regionen, []); assert.equal(request.ferien, true);
  b.reply(sample.response);
  return sample;
}
const publicDates = b => plain(b.t.zeitKalenderProjektion()).holidays.map(row => row.date);
const shown = (b, day, provider) => plain(b.t.feiertageAm(day, true)).filter(row => row.providerType === provider);
const cases = [], test = (name, fn) => cases.push({name, fn});

for (const country of Object.keys(actual.profiles)) test(`${country}: only its real regions, change/reset, request and durable reopen`, web => {
  const b = boot(web, [], {land: "DE", region: "DE-SN", ferien: true});
  try {
    const scope = actual.cases.find(c => c.query.land === country).query.region;
    const sample = importScope(b, scope);
    assert.equal(b.w.document.querySelector("#ort-alle-regionen"), null);
    assert.ok(b.entries().some(r => r.country === country));
    assert.ok(!b.entries().some(r => r.country === "DE"));
    const applicable = sample.response.feiertage.filter(r => r.nationwide ||
      r.regions.includes(scope) || r.regions.some(code => actual.profiles[country].regionParents[scope].includes(code)));
    for (const row of applicable) assert.ok(b.entries().some(saved =>
      saved.von === row.von && saved.bis === row.bis && saved.providerType === row.providerType),
      `${country}/${scope}: applicable ${row.providerType} ${row.von} reaches persistent storage`);
    const reopened = boot(web, [], {}, b.save());
    try {
      assert.equal(reopened.t.daten().einstellungen.ort.land, country);
      assert.equal(reopened.t.daten().einstellungen.ort.region, scope);
      assert.deepEqual(reopened.entries(), b.entries());
      assert.deepEqual(publicDates(reopened), publicDates(b));
    } finally { reopened.close(); }
    choose(b, country === "ES" ? "IT" : "ES");
    assert.equal(b.t.daten().einstellungen.ort.region, "");
  } finally { b.close(); }
});

for (const locale of actual.locales) test(`${locale}: language preserves country/region and only valid geographic options`, web => {
  const b = boot(web, [], {land: "IT", region: "IT-TR-BZ", ferien: true});
  try {
    if (locale !== "en") b.w.eval(fs.readFileSync(path.join(root, web, "i18n", locale + ".js"), "utf8"));
    b.w.MagnolieI18n.setLocale(locale); settings(b);
    assert.equal(b.t.daten().einstellungen.ort.land, "IT");
    assert.equal(b.t.daten().einstellungen.ort.region, "IT-TR-BZ");
    const names = b.w.document.querySelector("#ort-region");
    assert.deepEqual([...names.options].map(o => o.value).filter(Boolean), actual.profiles.IT.regions);
    assert.ok([...names.options].every(o => o.textContent.trim().length));
    choose(b, "SI", "SI-VR-SA-LU");
    assert.equal(b.t.daten().einstellungen.ort.region, "SI-VR-SA-LU");
  } finally { b.close(); }
});

for (const [yes, no, day, provider, subtracts] of [
  ["IT-TR-BZ", "IT-TR-TN", "2026-05-25", "Public", true],
  ["IT-TR-BZ", "IT-TR-TN", "2026-02-14", "School", false],
  ["ES-CT", "ES-MD", "2026-04-06", "Public", true],
  ["PT-LI-LI", "PT-PO-PO", "2026-06-13", "Optional", false],
  ["PT-PO-PO", "PT-LI-LI", "2026-06-24", "Optional", false],
  ["RO-BU", "RO-CJ", "2026-02-16", "School", false],
  ["RO-CJ", "RO-BU", "2026-02-09", "School", false],
  ["SI-VR", "SI-ZR", "2026-02-23", "School", false],
  ["SI-ZR", "SI-VR", "2026-02-16", "School", false],
  ["SK-BL", "SK-KI", "2026-02-16", "School", false],
  ["SK-KI", "SK-BL", "2026-03-02", "School", false],
]) test(`${yes}/${no}: ${day} stays regional and retains ${provider} time semantics`, web => {
  const b = boot(web, [], {land: "DE", region: "DE-SN", ferien: true});
  try {
    importScope(b, yes);
    assert.ok(shown(b, day, provider).length > 0);
    assert.equal(publicDates(b).includes(day), subtracts);
    importScope(b, no);
    assert.equal(shown(b, day, provider).length, 0, "Previous area's positive data cannot leak after the change");
    assert.ok(!publicDates(b).includes(day));
    assert.ok(b.entries().some(r => r.von <= day && r.bis >= day), "Changing region does not delete unrelated cached records");
  } finally { b.close(); }
});

test("Explicit parent hierarchy: Tuscany vacation applies to Florence; Florence's feast never becomes Tuscany-wide", web => {
  const b = boot(web, [], {land: "DE", region: "DE-SN", ferien: true});
  try {
    importScope(b, "IT-TO-FI");
    assert.ok(shown(b, "2026-04-07", "School").length);
    assert.ok(shown(b, "2026-06-24", "Public").length);
    importScope(b, "IT-TO");
    assert.equal(shown(b, "2026-06-24", "Public").length, 0);
    assert.ok(!publicDates(b).includes("2026-06-24"));
    assert.ok(b.entries().some(r => r.von === "2026-06-24" && r.regions.includes("IT-TO-FI")),
      "Local provider information stays stored under its original geographic scope");
    importScope(b, "SI-VR-SA-LU");
    assert.ok(shown(b, "2026-02-27", "School").length);
    assert.equal(shown(b, "2026-02-28", "School").length, 0);
  } finally { b.close(); }
});

test("Madrid: Easter Monday can be school-free without public holiday or working-time deduction", web => {
  const b = boot(web, [], {land: "DE", region: "DE-SN", ferien: true});
  try {
    importScope(b, "ES-MD");
    assert.ok(shown(b, "2026-04-06", "School").length);
    assert.equal(shown(b, "2026-04-06", "Public").length, 0);
    assert.ok(!publicDates(b).includes("2026-04-06"));
    assert.equal(shown(b, "2026-06-19", "School").length, 0);
  } finally { b.close(); }
});

(async () => {
  const results = [];
  for (const web of ["magnolie-organizer/web", "magnolie-organizer-windows/app/web"])
    for (const {name, fn} of cases) {
      await fn(web); results.push({web, name, ok: true}); if (global.gc) global.gc();
    }
  const report = {ok: true, cases: results.length, actualCapturedResponses: 32, selectedScopes: 16, selectableRegions: 794, results};
  if (process.env.MAGNOLIE_HOLIDAY_REPORT) fs.writeFileSync(process.env.MAGNOLIE_HOLIDAY_REPORT, JSON.stringify(report, null, 2) + "\n");
  console.log(JSON.stringify({...report, results: undefined}));
})().catch(error => { console.error(error.stack || error); process.exitCode = 1; }).finally(() => fs.rmSync(scratch, {recursive: true, force: true}));
