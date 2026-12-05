"use strict";
// Refs #860. Calendar-provider information is separate from locally defined
// festival decoration. Reuse the exact complete-app host of appearance-ui.cjs.
const fs = require("node:fs"), path = require("node:path"), os = require("node:os"), Module = require("node:module");
const assert = require("node:assert/strict"), {createHash} = require("node:crypto");
const {execFileSync} = require("node:child_process");
const root = path.resolve(__dirname, "../.."), harnessFile = path.join(__dirname, "desktop-state-regressions.js");
const source = fs.readFileSync(harnessFile, "utf8"), boundary = "async function run(web)";
assert.equal(source.split(boundary).length, 2, "The existing full-script appearance harness boundary is unique");
const harness = new Module(harnessFile, module); harness.filename = harnessFile; harness.paths = Module._nodeModulePaths(__dirname);
harness._compile(source.split(boundary)[0] + "\nmodule.exports = {boot};", harnessFile);
const {boot} = harness.exports;
const plain = value => JSON.parse(JSON.stringify(value));
const countries = "AE AU BH CA CN DJ DK DZ EG IN IQ JO JP KM KW LB LY MA MR NO NZ OM PS QA SA SD SO SY TD TN UA YE".split(" ");
const scratch = fs.mkdtempSync(path.join(os.tmpdir(), "holiday-cultural-860-"));
let actual;
try {
  const responseFile = path.join(scratch, "actual-python-responses.json");
  execFileSync(process.env.MAGNOLIE_PYTHON || process.env.PYTHON || "python3", ["-B", path.join(root,
    "magnolie-organizer/pruefungen/test_holiday_global_catalog.py"), "--emit-responses", responseFile],
    {cwd: root, encoding: "utf8", maxBuffer: 16 * 1024 * 1024});
  actual = JSON.parse(fs.readFileSync(responseFile, "utf8"));
} finally { fs.rmSync(scratch, {recursive: true, force: true}); }
assert.deepEqual(actual.newCountries, countries);

// Independent expectations from the reviewed primary-source evidence matrices,
// not from contracts/holiday-festival-identities.json or its generated JS.
const onlineCountries = "AD AL AT BE BG BY CH CZ DE EE ES FR HR HU IE IT LI LT LU LV MC MD MT MX NL PL PT RO RS SE SI SK SM VA ZA".split(" ");
const allCountries = [...new Set([...onlineCountries, ...countries, "GB", "US", "RU", "TR"])];
assert.equal(allCountries.length, 71);
const decemberChristmas = new Set("AD AL AT BE BG BY CH CZ DE EE ES FR HR HU IE IT LI LT LU LV MC MD MT MX NL PL PT RO SE SI SK SM VA ZA AU CA DK NO NZ UA JP IN GB US JO LB".split(" "));
const decemberEve = new Set("DE AT CH LI LU BE NL FR IT PL CZ ES BG EE LT LV SK VA SE AU CA DK NO NZ UA JP IN GB US".split(" "));
const secondChristmasDay = new Set("BG CZ DE HU LT LV PL RO SK DK NO".split(" "));
const januaryChristmas = new Set(["BY", "MD", "RS", "RU", "EG"]);
const krgScopes = ["IQ-KRG", "IQ-KRG-CHRISTIAN", "IQ-KRG-ASSYRIAN", "IQ-KRG-YAZIDI"];
const scopedSelections = [["IQ", "IQ-FED"], ...krgScopes.map(scope => ["IQ", scope]), ["PS", "PS-GOV"], ["SY", "SY-GOV"]];
function expectedFestival(iso, country, region = "") {
  const year = Number(iso.slice(0, 4)), day = iso.slice(5);
  if (year < 2026 || year > 2028) return "";
  if (day === "12-24" && decemberEve.has(country) || day === "01-06" && country === "RU") return "christmas-eve";
  if (day === "12-25" && decemberChristmas.has(country) || day === "12-26" && secondChristmasDay.has(country) ||
      day === "01-07" && januaryChristmas.has(country) || day === "01-06" && country === "LB") return "christmas";
  if (country === "SY" && region === "SY-GOV" && day === "12-25") return "christmas";
  if (year === 2026 && country === "IQ" && (day === "12-25" && krgScopes.includes(region) ||
      day === "12-26" && region === "IQ-KRG-CHRISTIAN")) return "christmas";
  if (year === 2026 && country === "PS" && region === "PS-GOV" && ["01-07", "12-25"].includes(day)) return "christmas";
  return "";
}
const expectedChristmasMotif = identity => identity === "christmas" ? "christmas-tree" : identity ? "santa" : "none";
const advent = {
  2026: ["2026-11-29", "2026-12-06", "2026-12-13", "2026-12-20"],
  2027: ["2027-11-28", "2027-12-05", "2027-12-12", "2027-12-19"],
  2028: ["2028-12-03", "2028-12-10", "2028-12-17", "2028-12-24"]
};
function choose(b, country, region = "") {
  b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-ort").click();
  const picker = b.w.document.querySelector("#ort-land");
  assert.ok([...picker.options].some(o => o.value === country));
  picker.value = country; picker.dispatchEvent(new b.w.Event("change", {bubbles: true}));
  assert.equal(b.t.daten().einstellungen.ort.motivLand, country, "An explicit calendar-country choice sets its own decoration context");
  if (region) {
    const scope = b.w.document.querySelector("#ort-region");
    assert.ok(scope && [...scope.options].some(o => o.value === region));
    scope.value = region; scope.dispatchEvent(new b.w.Event("change", {bubbles: true}));
    assert.equal(b.t.daten().einstellungen.ort.motivRegion, region, "Only the explicitly selected scope supplies the decoration context");
  }
}
async function dayCell(b, iso) {
  b.t.schliesseEinstellungen();
  Object.assign(b.t.zustand().kalender, {jahr: Number(iso.slice(0, 4)), monat: Number(iso.slice(5, 7)) - 1,
    tag: iso, ansicht: "week"});
  await b.t.wechsel("aufgaben"); await b.t.wechsel("kalender");
  const cell = b.w.document.querySelector(`.wo-tag[data-appearance-date="${iso}"]`);
  assert.ok(cell, `Actual week calendar renders ${iso}`); return cell;
}
function unchangedData(b) {
  return plain({holidays: b.t.daten().feiertage, workingTime: b.t.daten().zeiterfassung,
    projection: b.t.zeitKalenderProjektion(), appointments: b.t.daten().termine, notes: b.t.daten().notizen});
}
const cases = [], test = (name, fn) => cases.push({name, fn});
const candidateDates = year => [...new Set([...advent[year], ...["01-01", "01-05", "01-06", "01-07", "01-08", "07-02",
  "12-06", "12-24", "12-25", "12-26", "12-27", "12-28", "12-31"].map(day => `${year}-${day}`)])];
function checkFestivalCell(cell, identity, count = 0) {
  assert.deepEqual([...cell.querySelectorAll("[data-appearance-watermark]")].map(n => n.dataset.appearanceWatermark), [...(count ? ["advent"] : []), ...(identity ? [expectedChristmasMotif(identity)] : [])]);
  assert.deepEqual([...cell.querySelectorAll("[data-festival-id]")].map(n => n.dataset.festivalId), identity ? [identity] : []);
  assert.equal(cell.querySelectorAll('[data-motif-part="advent-flame"]').length, count,
    "Advent requires its own independent country rule, regardless of Christmas recognition");
}
for (const [country, region] of [...countries.map(country => [country, ""]), ...["RU", "GB", "US", "TR"].map(country => [country, ""]), ...scopedSelections])
 test(`${country}/${region || "country"}: only independently established Christmas dates and scopes receive a shared motif`, async web => {
  const b = await boot(web, {einstellungen: {ort: {land: "DE", motivLand: "DE"}},
    notizen: [{id: "kept-note", titel: "Keep original", text: "Unchanged content"}]});
  try {
    choose(b, country, region);
    const before = unchangedData(b), appearance = b.w.MagnolieAppearance;
    for (const year of [2026, 2027, 2028]) {
      for (const date of candidateDates(year)) {
        const identity = expectedFestival(date, country, region);
        assert.equal(appearance.festival(date, country, region), identity, `${country}/${region} ${date}: independent identity expectation`);
        assert.equal(appearance.holiday(date, country, region), expectedChristmasMotif(identity));
        const cell = b.w.document.createElement("div"); appearance.day(cell, date);
        checkFestivalCell(cell, identity, ["DK", "NO"].includes(country) ? advent[year].indexOf(date) + 1 : 0);
      }
    }
    const representative = candidateDates(2026).find(date => expectedFestival(date, country, region)) || "2026-12-24";
    checkFestivalCell(await dayCell(b, representative), expectedFestival(representative, country, region),
      ["DK", "NO"].includes(country) ? advent[2026].indexOf(representative) + 1 : 0);
    assert.deepEqual(unchangedData(b), before);
    assert.ok(!b.messages.some(m => m.cmd === "feiertage"), "Decorative country selection does not fetch or invent calendar records");
  } finally { b.close(); }
});

test("All 71 countries use the independent 52-country festival matrix and the reviewed year boundaries", async web => {
  const b = await boot(web);
  try {
    const appearance = b.w.MagnolieAppearance, active = new Set();
    for (const country of allCountries) for (const year of [2025, 2026, 2027, 2028, 2029])
      for (const day of ["01-05", "01-06", "01-07", "01-08", "12-24", "12-25", "12-26", "12-27", "12-28"]) {
        const date = `${year}-${day}`, expected = expectedFestival(date, country);
        assert.equal(appearance.festival(date, country), expected, `${country} ${date}`);
        if (expected) { active.add(country); assert.equal(appearance.holiday(date, country), expectedChristmasMotif(expected)); }
        else if (day.startsWith("12-")) assert.equal(appearance.holiday(date, country), "none",
          `${country} ${date}: no Christmas fallback outside reviewed local feast rules`);
      }
    for (const [country, region] of scopedSelections) for (const year of [2025, 2026, 2027, 2028, 2029])
      for (const day of ["01-06", "01-07", "12-24", "12-25", "12-26", "12-27"]) {
        const date = `${year}-${day}`, expected = expectedFestival(date, country, region);
        assert.equal(appearance.festival(date, country, region), expected, `${country}/${region} ${date}`);
        if (expected) active.add(country);
      }
    assert.equal(active.size, 52);
    for (const country of ["", "ZZ", "CN", "TR"]) assert.equal(appearance.festival("2026-12-25", country), "");
    for (const date of ["2026-02-30", "2026-12-32", "not-a-date"]) assert.equal(appearance.festival(date, "US"), "");
    assert.equal(appearance.festival("2026-12-25", "IQ", "PS-GOV"), "", "A foreign scope cannot enable a festival");
    assert.equal(appearance.festival("2026-12-25", "IQ", "IQ-KRG,IQ-FED"), "", "Alternative scopes are not merged by text");
    assert.equal(appearance.festival("2026-12-26", "FR", "FR-57"), "", "A regional public-calendar row is not promoted to a national festival rule");
  } finally { b.close(); }
});

test("The same Christmas identity has the same SVG across languages, countries and different feast dates", async web => {
  const b = await boot(web, {einstellungen: {ort: {land: "JP", motivLand: "JP"}}});
  try {
    const appearance = b.w.MagnolieAppearance, expectedPaths = [...appearance.stamp("christmas-tree").querySelectorAll("path")].map(p => p.outerHTML);
    for (const [country, region, date] of [["US", "", "2026-12-25"], ["RU", "", "2026-01-07"], ["EG", "", "2026-01-07"],
      ["LB", "", "2026-01-06"], ["JP", "", "2026-12-25"], ["DK", "", "2026-12-26"], ["IQ", "IQ-KRG", "2026-12-25"]]) {
      choose(b, country, region); const cell = await dayCell(b, date); checkFestivalCell(cell, "christmas");
      assert.deepEqual([...cell.querySelectorAll('[data-appearance-watermark="christmas-tree"] path')].map(p => p.outerHTML), expectedPaths);
    }
    choose(b, "JP"); const before = unchangedData(b);
    for (const locale of actual.locales) {
      if (locale !== "en") b.w.eval(fs.readFileSync(path.join(web, "i18n", locale + ".js"), "utf8"));
      b.w.MagnolieI18n.setLocale(locale);
      checkFestivalCell(await dayCell(b, "2026-12-25"), "christmas");
      assert.equal(b.t.daten().einstellungen.ort.motivLand, "JP", "UI language does not choose a religious or country calendar");
      assert.deepEqual(unchangedData(b), before);
    }
  } finally { b.close(); }
});

for (const [country, region, observedDate, expectedIdentity] of [["US", "US-FED", "2027-12-24", "christmas-eve"], ["GB", "GB-ENG", "2027-12-27", ""]])
 test(`${country}: actual Christmas substitute-day response cannot move the cultural feast, including SaveACK and reopen`, async web => {
  const response = actual.cases.find(c => c.query.land === country && c.query.region === region && c.query.ferien === false).response;
  const rows = response.feiertage.filter(row => row.von === observedDate && row.providerType === "Public");
  assert.equal(rows.length, 1); assert.match(rows[0].name, /Christmas/);
  const b = await boot(web, {feiertage: rows, einstellungen: {ort: {land: country, region, motivLand: country, motivRegion: region}}});
  const check = async app => {
    const before = unchangedData(app);
    const observed = await dayCell(app, observedDate); checkFestivalCell(observed, expectedIdentity);
    assert.equal(observed.classList.contains("feiertag"), true, "The real employment holiday remains a holiday at its actual observed date");
    checkFestivalCell(await dayCell(app, "2027-12-25"), "christmas");
    assert.equal(app.t.feiertageAm("2027-12-25", true).length, 0, "A cultural Christmas picture does not add a second provider holiday");
    assert.deepEqual(unchangedData(app), before);
  };
  try {
    await check(b); b.t.speichereJetzt(); const reopened = await boot(web, JSON.parse(b.ack().text));
    try { assert.deepEqual(unchangedData(reopened), unchangedData(b)); await check(reopened); } finally { reopened.close(); }
  } finally { b.close(); }
});

for (const year of [2026, 2027, 2028]) test(`DE ${year}: Christmas motifs and all four movable Advent Sundays preserve calendar data, including coincident motifs`, async web => {
  const christmas = {id: "public-control", country: "DE", region: "", regions: [], nationwide: true,
    von: `${year}-12-25`, bis: `${year}-12-25`, name: "Independent public-holiday control", art: "public-holiday",
    providerType: "Public", temporalScope: "FullDay", comment: "Imported calendar control; independent of decorative rules"};
  const start = Date.parse(`${year}-12-24T08:00:00Z`) / 60000;
  const work = {id: "22222222-2222-4222-8222-222222222222", startMinute: start, endMinute: start + 120,
    pauseMinute: null, pauseMinutes: 15, zone: "UTC", type: "Work control", note: "Keep recorded working time",
    modifiedMs: 1000, deleted: false, clock: {"11111111-1111-4111-8111-111111111111": 1}, pausePlan: null};
  const b = await boot(web, {feiertage: [christmas], zeiterfassung: {enabled: true,
    actor: "11111111-1111-4111-8111-111111111111", counter: 1, entries: [work]},
    einstellungen: {ort: {land: "DE", motivLand: "DE"}}, notizen: [{id: "note", titel: "Keep", text: "Original"}]});
  const check = async app => {
    assert.equal(app.t.daten().zeiterfassung.entries.length, 1, "A real normalized time record is present");
    const before = unchangedData(app), ods = plain(app.t.zeitOdsNutzlast(year, 11));
    assert.deepEqual(before.projection.holidays.map(r => r.date), [`${year}-12-25`]);
    const dates = [...new Set([...advent[year], `${year}-12-24`, `${year}-12-25`, `${year}-12-26`])];
    for (const day of dates) {
      const count = advent[year].indexOf(day) + 1, cell = await dayCell(app, day);
      const identity = expectedFestival(day, "DE");
      const companion = day.endsWith("12-06") ? "boots" : identity ? expectedChristmasMotif(identity) : "";
      assert.deepEqual([...cell.querySelectorAll("[data-appearance-watermark]")].map(n => n.dataset.appearanceWatermark),
        [...(count ? ["advent"] : []), ...(companion ? [companion] : [])]);
      assert.equal(cell.querySelectorAll('[data-motif-part="advent-flame"]').length, count);
      assert.deepEqual([...cell.querySelectorAll("[data-festival-id]")].map(n => n.dataset.festivalId),
        identity ? [identity] : [], "The local Christmas identity survives rendering, including combined Advent/Santa drawings");
      for (const motif of cell.querySelectorAll("[data-appearance-watermark]")) {
        assert.equal(motif.getAttribute("aria-hidden"), "true");
        assert.equal(motif.closest("svg").getAttribute("focusable"), "false");
      }
      assert.equal(cell.classList.contains("feiertag"), day.endsWith("12-25"), "Only the independent public-holiday fixture controls holiday styling");
      assert.equal(app.t.feiertageAm(day, true).length, day.endsWith("12-25") ? 1 : 0, "No calendar record is created from the picture");
      assert.deepEqual(unchangedData(app), before);
    }
    assert.deepEqual(plain(app.t.zeitOdsNutzlast(year, 11)), ods, "The working-time export remains identical after rendering all festival motifs");
  };
  try {
    await check(b);
    b.t.speichereJetzt(); const saved = JSON.parse(b.ack().text), reopened = await boot(web, saved);
    try { assert.deepEqual(unchangedData(reopened), unchangedData(b)); await check(reopened); }
    finally { reopened.close(); }
  } finally { b.close(); }
});

// Deliberately synthetic imported records: names resembling festivals must not
// grant cultural identities. No source is claimed to publish these guard rows.
for (const providerType of ["Bank", "Observance", "School", "BackToSchool", "EndOfLessons"])
  test(`${providerType}: a provider notice cannot create or override a cultural watermark`, async web => {
    const school = ["School", "BackToSchool", "EndOfLessons"].includes(providerType);
    const rows = ["2026-07-02", "2026-12-13"].map((date, index) => ({id: `provider-guard-${index}`,
      country: "DE", region: "", regions: [], nationwide: true, von: date, bis: date,
      name: "Synthetic Christmas Eve / Advent notice", art: school ? "school-holiday" : "public-holiday",
      providerType, temporalScope: "FullDay", comment: "Guard fixture: not an official festival identity"}));
    const b = await boot(web, {feiertage: rows, einstellungen: {ort: {land: "DE", motivLand: "DE", ferien: true}}});
    try {
      const before = unchangedData(b);
      assert.deepEqual(before.projection.holidays, []);
      for (const [date, expected] of [["2026-07-02", []], ["2026-12-13", ["advent"]]]) {
        const cell = await dayCell(b, date);
        assert.ok(b.t.feiertageAm(date, true).some(r => r.providerType === providerType), "The notice is actually present in the calendar");
        assert.deepEqual([...cell.querySelectorAll("[data-appearance-watermark]")].map(n => n.dataset.appearanceWatermark), expected);
        assert.equal(cell.querySelectorAll('[data-motif-part="advent-flame"]').length, expected.length ? 3 : 0);
        assert.equal(cell.classList.contains("feiertag"), false);
        assert.deepEqual(unchangedData(b), before);
      }
    } finally { b.close(); }
  });

(async () => {
  const results = [], roots = ["magnolie-organizer/web", "magnolie-organizer-windows/app/web"];
  for (const web of roots) for (const item of cases) {
    try { await item.fn(path.join(root, web)); results.push({web, name: item.name, ok: true}); }
    catch (error) { results.push({web, name: item.name, ok: false, error: error.stack}); console.error(`FAIL ${web}: ${item.name}\n${error.stack}`); }
    finally { await new Promise(resolve => setImmediate(resolve)); if (global.gc) global.gc(); }
  }
  const files = roots.flatMap(web => ["anwendung.js", "appearance.js", "normative-timezones.js", "i18n.js",
    ...actual.locales.filter(locale => locale !== "en").map(locale => "i18n/" + locale + ".js")].map(file => web + "/" + file));
  files.push("magnolie-organizer-windows/tests/holiday-cultural-motifs.js", "magnolie-organizer-windows/tests/desktop-state-regressions.js",
    "contracts/appearance-v1.md", "contracts/holiday-festival-identities.json", "contracts/holiday-cultural-calendar.json");
  const report = {ok: results.every(r => r.ok), passed: results.filter(r => r.ok).length, total: results.length,
    newCountriesChecked: countries, festivalCountryMatrix: 71, positiveFestivalCountries: 52, uiLocales: actual.locales,
    actualNativeResponses: actual.cases.length, nativeSourceBindings: actual.sourceBindings,
    adventYears: [2026, 2027, 2028], sourceSHA256: Object.fromEntries(files.map(file =>
      [file, createHash("sha256").update(fs.readFileSync(path.join(root, file))).digest("hex")])),
    scope: "Both complete desktop scripts in the existing appearance host; no native GUI or visual screenshot acceptance", results};
  if (process.env.MAGNOLIE_HOLIDAY_REPORT) fs.writeFileSync(process.env.MAGNOLIE_HOLIDAY_REPORT, JSON.stringify(report, null, 2) + "\n");
  console.log(JSON.stringify({ok: report.ok, passed: report.passed, total: report.total, newCountries: countries.length}));
  if (!report.ok) process.exitCode = 1;
})().catch(error => { console.error(error); process.exitCode = 1; });
