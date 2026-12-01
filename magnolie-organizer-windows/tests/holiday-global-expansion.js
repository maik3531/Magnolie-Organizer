"use strict";
// Refs #860. Actual Python service replies -> both complete desktop scripts ->
// real settings/callback/save/reopen paths, calendar views, HTML and ODS exports.
// No holiday implementation is copied here; the shared harness loads full apps.
const fs = require("node:fs"), path = require("node:path"), os = require("node:os"), Module = require("node:module");
const assert = require("node:assert/strict"), {execFileSync} = require("node:child_process");
const {createHash} = require("node:crypto");
const root = path.resolve(__dirname, "../.."), scratch = fs.mkdtempSync(path.join(os.tmpdir(), "holiday-global-860-"));
function harness(relative, boundary, exports) {
  const file = path.join(root, relative), text = fs.readFileSync(file, "utf8");
  assert.equal(text.split(boundary).length, 2, "The real full-script harness boundary is unique");
  const mod = new Module(file, module); mod.filename = file; mod.paths = Module._nodeModulePaths(path.dirname(file));
  mod._compile(text.split(boundary)[0] + "\nmodule.exports = {" + exports + "};", file);
  return mod.exports;
}
const {boot} = harness("magnolie-organizer-windows/tests/holiday-cache.js", "const cases = [];", "boot");
const visual = harness("magnolie-organizer-windows/tests/holiday-semantics.js",
  "const cases = [], test = (name, fn) => cases.push({ name, fn });",
  "calendarCell, assertCalendar, assertYearMini, assertAgenda, assertPlanner");
const responseFile = path.join(scratch, "actual-python-responses.json");
execFileSync(process.env.MAGNOLIE_PYTHON || process.env.PYTHON || "python3", ["-B", path.join(root,
  "magnolie-organizer/pruefungen/test_holiday_global_catalog.py"), "--emit-responses", responseFile],
  {cwd: root, encoding: "utf8", maxBuffer: 16 * 1024 * 1024});
const actual = JSON.parse(fs.readFileSync(responseFile, "utf8"));
assert.equal(actual.newCountries.length, 32); assert.equal(actual.locales.length, 20);
assert.equal(Object.keys(actual.profiles).length, 36);
const plain = value => JSON.parse(JSON.stringify(value));
const settings = b => { b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-ort").click(); };
function choose(b, country, region = "") {
  settings(b);
  const select = b.w.document.querySelector("#ort-land");
  assert.ok([...select.options].some(o => o.value === country), `${country} is actually selectable`);
  select.value = country; select.dispatchEvent(new b.w.Event("change", {bubbles: true}));
  if (region) selectRegion(b, region);
}
function selectRegion(b, region) {
  const select = b.w.document.querySelector("#ort-region");
  assert.ok(select && [...select.options].some(o => o.value === region), `${region || "country"} is actually selectable`);
  select.value = region; select.dispatchEvent(new b.w.Event("change", {bubbles: true}));
}
const responseCase = (country, region = "", school = false) => {
  const value = actual.cases.find(c => c.query.land === country && c.query.region === region && c.query.ferien === school);
  assert.ok(value, `Actual adapter response exists for ${country}/${region}/school=${school}`); return value;
};
function retrieve(b, country, region, school) {
  const request = b.start(3);
  assert.equal(request.land, country); assert.equal(request.region, region);
  assert.deepEqual(request.regionen, [], "Alternative scopes cannot become an all-regions request");
  assert.deepEqual(request.jahre, [2026, 2027, 2028]);
  if (school !== undefined) assert.equal(request.ferien, school);
  const sample = responseCase(country, region, request.ferien), before = JSON.stringify(sample.response);
  b.reply(sample.response);
  assert.equal(JSON.stringify(sample.response), before, "Native responses are not mutated by the callback");
  return sample;
}
function imported(web, country, region = "", school = false, cached = []) {
  const b = boot(web, cached, {land: country, region, ferien: school});
  retrieve(b, country, region); return b;
}
const dates = b => [...new Set(plain(b.t.zeitKalenderProjektion()).holidays.map(r => r.date))].sort();
function expectedDays(sample) {
  const days = new Set();
  for (const row of sample.response.feiertage) {
    if (row.providerType !== "Public" || row.temporalScope !== "FullDay" ||
        !row.nationwide && !sample.query.region) continue;
    for (let day = new Date(`${row.von}T12:00:00Z`), end = new Date(`${row.bis}T12:00:00Z`); day <= end; day.setUTCDate(day.getUTCDate() + 1))
      days.add(day.toISOString().slice(0, 10));
  }
  return [...days].sort();
}
function assertRows(b, sample) {
  const entries = b.entries();
  for (const row of sample.response.feiertage) assert.ok(entries.some(saved =>
    ["country", "von", "bis", "art", "providerType", "temporalScope", "comment", "nationwide"].every(k => saved[k] === row[k]) &&
    saved.name.startsWith(row.name) && row.regions.every(r => saved.regions.includes(r))),
    `Positive adapter row retains dates, geography and semantic metadata: ${row.country} ${row.von} ${row.name}`);
}
function cached(id, country, region, year, art = "public-holiday") {
  return {id, country, region, regions: region ? [region] : [], nationwide: !region,
    von: `${year}-06-15`, bis: `${year}-06-15`, name: `Previously imported ${id}`, art,
    providerType: art === "school-holiday" ? "School" : "Public", temporalScope: "FullDay", comment: "Personal verified calendar data"};
}
const cases = [], test = (name, fn) => cases.push({name, fn});

for (const country of actual.newCountries) test(`${country}: visible country and every scope reach the real adapter without geographic leakage`, web => {
  const profile = actual.profiles[country], b = boot(web, [], {land: "DE", region: "DE-SN", ferien: false});
  try {
    choose(b, country);
    const region = b.w.document.querySelector("#ort-region");
    assert.deepEqual(region ? [...region.options].map(o => o.value).filter(Boolean) : [], profile.regions);
    if (profile.allowAllRegions === false) assert.equal(b.w.document.querySelector("#ort-alle-regionen"), null);
    for (const selected of ["", ...profile.regions]) {
      if (profile.regions.length) selectRegion(b, selected);
      const sample = retrieve(b, country, selected, false);
      assertRows(b, sample);
      assert.deepEqual(dates(b), expectedDays(sample), `${country}/${selected}: only selected whole Public days affect working time`);
    }
    const rows = b.entries(), reopened = boot(web, [], {}, b.save());
    try { assert.deepEqual(reopened.entries(), rows); assert.deepEqual(dates(reopened), dates(b)); }
    finally { reopened.close(); }
  } finally { b.close(); }
});

for (const locale of actual.locales) test(`${locale}: all 32 country names and all eight metadata messages are translated in live settings and date labels`, web => {
  const inputs = [responseCase("UA"), responseCase("AU", "AU-QLD"), responseCase("IN", "IN-CG-DL")];
  const b = boot(web, inputs.flatMap(c => c.response.feiertage), {land: "UA", region: "", ferien: false});
  try {
    if (locale !== "en") b.w.eval(fs.readFileSync(path.join(root, web, "i18n", locale + ".js"), "utf8"));
    b.w.MagnolieI18n.setLocale(locale); settings(b);
    const tr = source => actual.translations[locale][source];
    for (const message of actual.messages)
      assert.equal(b.w.MagnolieI18n.gettext(message), tr(message), `Loaded Web and native translations agree: ${message}`);
    const browserLocale = locale.replace("_", "-"), supported = b.w.Intl.DisplayNames.supportedLocalesOf([browserLocale]).length;
    const names = supported ? new b.w.Intl.DisplayNames([browserLocale], {type: "region", fallback: "none"}) : null;
    for (const country of actual.newCountries) {
      const source = actual.profiles[country].displayName;
      const expected = names?.of(country) || b.w.MagnolieI18n.gettext(source);
      assert.equal(b.w.document.querySelector(`#ort-land option[value="${country}"]`).textContent, expected);
    }
    assert.equal(b.t.daten().einstellungen.ort.land, "UA", "Changing language cannot change the chosen calendar country");
    assert.ok(b.w.document.querySelector("#ort-quelle").textContent.includes(tr(actual.messages[4])));
    assert.ok(b.t.feiertageAm("2026-01-01", true).some(r => r.name.includes(tr(actual.messages[0]))));
    const OriginalDate = b.w.Date, expiry = Date.parse("2027-01-30T12:00:00Z");
    b.w.Date = class extends OriginalDate { constructor(...args) { super(...(args.length ? args : [expiry])); } static now() { return expiry; } };
    settings(b);
    assert.ok(b.w.document.querySelector("#ort-quelle").textContent.includes(tr(actual.messages[5]).replace("%(date)s", "2027-01-29")),
      "An expired legal-status note has its translated date placeholder filled");
    b.w.Date = OriginalDate;
    choose(b, "IN");
    const source = b.w.document.querySelector("#ort-quelle").textContent;
    assert.ok(source.includes(tr(actual.messages[2]))); assert.ok(source.includes(tr(actual.messages[3])));
    assert.ok(b.w.document.querySelector("#ort-region").parentElement.textContent.includes(tr(actual.messages[6])));
    choose(b, "AU", "AU-QLD");
    assert.ok(b.t.feiertageAm("2026-12-24", true).some(r => r.name.includes(tr(actual.messages[1])) && r.name.includes("18:00")));
    choose(b, "GB");
    assert.ok(b.w.document.body.textContent.includes(tr(actual.messages[3])), "School-authority alternatives require an explicit selection");
    choose(b, "IT");
    assert.ok(b.w.document.body.textContent.includes(tr(actual.messages[7])), "The regional-application hint is displayed, not only stored in a catalog");
  } finally { b.close(); }
});

for (const country of actual.newCountries.filter(c => actual.profiles[c].regions.length && actual.profiles[c].allowAllRegions === false))
  test(`${country}: an imported all-regions flag cannot combine alternative calendars`, web => {
    const b = boot(web, [], {land: country, region: "", alleRegionen: true, ferien: false});
    try {
      assert.equal(b.t.daten().einstellungen.ort.alleRegionen, false);
      settings(b); assert.equal(b.w.document.querySelector("#ort-alle-regionen"), null);
      const request = b.start(3); assert.equal(request.region, ""); assert.deepEqual(request.regionen, []);
      b.reply(responseCase(country).response);
    } finally { b.close(); }
  });

const incomplete = actual.newCountries.flatMap(country => {
  const profile = actual.profiles[country], region = profile.regions[0] || "";
  const year = [2026, 2027, 2028].find(y => !(profile.publicCoverage[region] || []).includes(y));
  return year ? [{country, region, year}] : [];
});
for (const {country, region, year} of incomplete)
  test(`${country}/${region}/${year}: absent coverage and a forged annual scope cannot erase existing entries`, web => {
    const old = cached("keep-public", country, region, year), school = cached("keep-school", country, region, year, "school-holiday");
    const b = boot(web, [old, school], {land: country, region, ferien: true});
    try {
      const request = b.start(3), sample = responseCase(country, region, request.ferien);
      const response = plain(sample.response);
      assert.ok(!response.abrufbereiche.some(s => s.art === "public-holiday" && s.region === region && s.von.startsWith(String(year))));
      b.reply(response);
      assert.ok(b.entries().some(r => r.id === old.id)); assert.ok(b.entries().some(r => r.id === school.id));
      b.start(3);
      response.abrufbereiche.push({country, region, art: "public-holiday", von: `${year}-01-01`, bis: `${year}-12-31`},
        {country, region, art: "school-holiday", von: `${year}-01-01`, bis: `${year}-12-31`});
      b.reply(response);
      assert.ok(b.entries().some(r => r.id === old.id), "The Web host independently rejects unproven replacement authority");
      assert.ok(b.entries().some(r => r.id === school.id), "Partial public or school dates cannot certify a school year");
      const reopened = boot(web, [], {}, b.save());
      try { assert.ok(reopened.entries().some(r => r.id === old.id)); assert.ok(reopened.entries().some(r => r.id === school.id)); }
      finally { reopened.close(); }
    } finally { b.close(); }
  });

test("CN: lunar New Year is inside the official break; all eleven extra workdays are visible without being holidays", async web => {
  const b = imported(web, "CN");
  try {
    const days = dates(b), text = b.w.document.querySelector("#ort-quelle").textContent;
    for (const day of actual.profiles.CN.workingDays) { assert.ok(text.includes(day)); assert.ok(!days.includes(day)); }
    assert.match(text, /Additional working days:.*Adjust working time separately/);
    for (const day of ["2026-02-17", "2027-02-06"]) assert.ok(days.includes(day));
    await visual.assertCalendar(b, "2027-02-06", ["Spring Festival"], "public");
    visual.assertPlanner(b, "2027-02-06", ["Spring Festival"], "public");
  } finally { b.close(); }
});
test("CN: complete national coverage preserves an imported regional addition through SaveACK and reopening", web => {
  const regional = cached("keep-xinjiang-local", "CN", "CN-XJ", 2026);
  const national = cached("replace-national", "CN", "", 2026);
  const b = boot(web, [regional, national], {land: "CN", region: "", ferien: false});
  try {
    const before = b.entries().find(r => r.id === regional.id);
    assert.ok(before, "A deliberately imported regional fact exists before the national refresh");
    const sample = retrieve(b, "CN", "", false);
    assert.ok(sample.response.abrufbereiche.some(s => s.country === "CN" && s.region === "" && s.art === "public-holiday"));
    assertRows(b, sample);
    assert.deepEqual(b.entries().find(r => r.id === regional.id), before,
      "The State Council national plan cannot invalidate independently imported regional or ethnic additions");
    assert.ok(!b.entries().some(r => r.id === national.id), "The explicitly covered national cache can still be refreshed");
    const reopened = boot(web, [], {}, b.save());
    try {
      assert.deepEqual(reopened.entries().find(r => r.id === regional.id), before);
      assert.ok(!reopened.entries().some(r => r.id === national.id));
    } finally { reopened.close(); }
  } finally { b.close(); }
});
for (const [country, region] of [["DK", "DK-VEJLE"], ["NO", "NO-OSLO-GR"], ["NO", "NO-OSLO-VGS"]])
  test(`${country}/${region}: a school scope cannot certify or erase independent regional public holidays`, web => {
    const regional = cached("keep-school-area-public-addition", country, region, 2026);
    const b = boot(web, [regional], {land: country, region, ferien: true});
    try {
      const before = b.entries().find(r => r.id === regional.id), sample = retrieve(b, country, region, true);
      const publicRows = sample.response.feiertage.filter(r => r.art === "public-holiday");
      assert.ok(publicRows.length && publicRows.every(r => r.nationwide), "The actual public source is nationwide; only the school dates use this area");
      assert.ok(!sample.response.abrufbereiche.some(s => s.art === "public-holiday" && s.region === region),
        "Selecting a school area cannot promote a national public list to local annual completeness");
      assertRows(b, sample);
      const national = publicRows.find(r => r.providerType === "Public" && r.temporalScope === "FullDay");
      assert.ok(national && dates(b).includes(national.von), "National statutory days still apply while a school area is selected");
      assert.deepEqual(b.entries().find(r => r.id === regional.id), before);
      const reopened = boot(web, [], {}, b.save());
      try {
        assert.deepEqual(reopened.entries().find(r => r.id === regional.id), before);
        assert.ok(dates(reopened).includes(national.von));
      } finally { reopened.close(); }
    } finally { b.close(); }
  });
test("JP: official substitute and citizens holidays render; no 2028 dates are invented", async web => {
  const b = imported(web, "JP");
  try {
    for (const day of ["2026-05-06", "2026-09-22", "2027-03-22"]) assert.ok(dates(b).includes(day));
    assert.ok(!b.entries().some(r => r.von.startsWith("2028")));
    const row = b.entries().find(r => r.von === "2026-09-22");
    await visual.assertCalendar(b, row.von, [row.name], "public");
    visual.assertPlanner(b, row.von, [row.name], "public");
  } finally { b.close(); }
});

for (const [country, region, day, label] of [
  ["UA", "", "2026-01-01", "Calendar observance; no automatic day off"],
  ["IN", "IN-CG-DL", "2027-03-10", "Calendar observance; no automatic day off"],
  ["AU", "AU-QLD", "2026-12-24", "Partial-day holiday"],
  ["AU", "AU-NT", "2026-12-24", "Partial-day holiday"],
  ["AU", "AU-SA", "2026-12-31", "Partial-day holiday"]
]) test(`${country}/${region}: ${label} survives SaveACK, reopening, every view and HTML/ODS export without a full-day deduction`, async web => {
  const b = imported(web, country, region);
  const check = async app => {
    assert.ok(!dates(app).includes(day));
    const row = app.entries().find(r => r.von <= day && r.bis >= day);
    assert.ok(row);
    const labels = [label];
    if (row.temporalScope === "PartDay") { labels.push(region === "AU-QLD" ? "18:00" : "19:00", "24:00"); }
    await visual.assertCalendar(app, day, labels, "");
    await visual.assertYearMini(app, day, labels, "");
    await visual.assertAgenda(app, day, label, "");
    visual.assertPlanner(app, day, labels, "");
  };
  try {
    await check(b);
    const reopened = boot(web, [], {}, b.save());
    try { assert.deepEqual(reopened.entries(), b.entries()); await check(reopened); }
    finally { reopened.close(); }
  } finally { b.close(); }
});

for (const [country, first, second, firstOnly, secondOnly, school] of [
  ["CA", "CA-QC-GF", "CA-QC-EM", "2027-03-26", "2027-03-29", false],
  ["AU", "AU-QLD-BRISBANE", "AU-QLD", "2027-08-11", "", false],
  ["NO", "NO-OSLO-GR", "NO-OSLO-VGS", "2027-09-13", "", true]
]) test(`${country}: switching ${first} to ${second} changes applicability while preserving both cached regional facts`, async web => {
  const b = imported(web, country, first, school);
  const present = (app, day) => app.t.feiertageAm(day, true).filter(r => r.art === (school ? "school-holiday" : "public-holiday"));
  try {
    assert.ok(present(b, firstOnly).length);
    if (secondOnly) assert.equal(present(b, secondOnly).length, 0);
    await visual.assertCalendar(b, firstOnly, [], school ? "school" : "public");
    settings(b); selectRegion(b, second); retrieve(b, country, second, school);
    assert.equal(present(b, firstOnly).length, 0, "A cached holiday for another scope cannot remain applicable");
    assert.ok(b.entries().some(r => r.von <= firstOnly && r.bis >= firstOnly && r.regions.includes(first)), "Switching scopes preserves the prior source fact");
    if (secondOnly) {
      assert.ok(present(b, secondOnly).length);
      await visual.assertCalendar(b, secondOnly, [], "public");
      visual.assertPlanner(b, secondOnly, [], "public");
    }
    const reopened = boot(web, [], {}, b.save());
    try {
      assert.equal(reopened.t.daten().einstellungen.ort.region, second);
      assert.equal(present(reopened, firstOnly).length, 0);
      settings(reopened); selectRegion(reopened, first);
      assert.ok(present(reopened, firstOnly).length, "Returning to the previous region restores its already saved dates without another fetch");
      visual.assertPlanner(reopened, firstOnly, [], school ? "school" : "public");
    } finally { reopened.close(); }
  } finally { b.close(); }
});

(async () => {
  const results = [];
  const filter = process.env.MAGNOLIE_HOLIDAY_TEST_FILTER ? new RegExp(process.env.MAGNOLIE_HOLIDAY_TEST_FILTER) : null;
  try {
    for (const web of ["magnolie-organizer/web", "magnolie-organizer-windows/app/web"])
      for (const item of cases.filter(c => !filter || filter.test(c.name))) {
        try { await item.fn(web); results.push({web, name: item.name, ok: true}); }
        catch (error) { results.push({web, name: item.name, ok: false, error: error.stack}); console.error(`FAIL ${web}: ${item.name}\n${error.stack}`); }
        finally { await new Promise(resolve => setImmediate(resolve)); if (global.gc) global.gc(); }
      }
    const report = {ok: results.length > 0 && results.every(r => r.ok), passed: results.filter(r => r.ok).length,
      total: results.length, filter: filter?.source || null, actualNativeResponses: actual.cases.length,
      countryCount: actual.newCountries.length, explicitOfficialScopes: Object.values(actual.profiles).reduce((n, p) => n + p.regions.length, 0),
      sourceSHA256: Object.fromEntries(["magnolie-organizer/web/anwendung.js", "magnolie-organizer-windows/app/web/anwendung.js",
        "magnolie-organizer-windows/tests/holiday-global-expansion.js", "contracts/holiday-official-catalog.json"]
        .map(file => [file, createHash("sha256").update(fs.readFileSync(path.join(root, file))).digest("hex")])),
      nativeSourceBindings: actual.sourceBindings, results};
    if (process.env.MAGNOLIE_HOLIDAY_REPORT) fs.writeFileSync(process.env.MAGNOLIE_HOLIDAY_REPORT, JSON.stringify(report, null, 2) + "\n");
    console.log(JSON.stringify({ok: report.ok, passed: report.passed, total: report.total,
      actualNativeResponses: actual.cases.length, explicitOfficialScopes: report.explicitOfficialScopes}));
    if (!report.ok) process.exitCode = 1;
  } finally { fs.rmSync(scratch, {recursive: true, force: true}); }
})().catch(error => { console.error(error); process.exitCode = 1; });
