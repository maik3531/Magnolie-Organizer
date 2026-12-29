"use strict";
// Refs #860. Fixed expectations from the independently reviewed cultural
// sources, exercised through the complete desktop boot, settings and renderer.
// This host test is not a native GUI/screenshot acceptance test.
const fs = require("node:fs"), path = require("node:path"), Module = require("node:module");
const assert = require("node:assert/strict"), {createHash} = require("node:crypto");
const {execFileSync} = require("node:child_process");
const root = path.resolve(__dirname, "../.."), harnessFile = path.join(__dirname, "desktop-state-regressions.js");
const harnessText = fs.readFileSync(harnessFile, "utf8"), boundary = "async function run(web)";
assert.equal(harnessText.split(boundary).length, 2, "Use the existing complete-app host at its unique boundary");
const harness = new Module(harnessFile, module);
harness.filename = harnessFile; harness.paths = Module._nodeModulePaths(__dirname);
harness._compile(harnessText.split(boundary)[0] + "\nmodule.exports = {boot};", harnessFile);
const {boot} = harness.exports, plain = value => JSON.parse(JSON.stringify(value));
const roots = ["magnolie-organizer/web", "magnolie-organizer-windows/app/web"];
const locales = "en ar be cs da de es fr hi hsb it ja nb nl pl pt ru tr uk zh_CN".split(" ");
// Church of England, Romanian Patriarchate and the explicitly scoped cultural
// evidence: these dates/expectations are not read from the generated registry.
const western = {2026: ["2026-04-05", "2026-04-06"], 2027: ["2027-03-28", "2027-03-29"], 2028: ["2028-04-16", "2028-04-17"]};
const eastern = {2026: "2026-04-12", 2027: "2027-05-02", 2028: "2028-04-16"};
const advent = {
  2026: ["2026-11-29", "2026-12-06", "2026-12-13", "2026-12-20"],
  2027: ["2027-11-28", "2027-12-05", "2027-12-12", "2027-12-19"],
  2028: ["2028-12-03", "2028-12-10", "2028-12-17", "2028-12-24"]
};
const cases = [], test = (name, fn) => cases.push({name, fn});

function openLocation(b) {
  b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-ort").click();
}
function chooseCountry(b, country) {
  openLocation(b);
  const picker = b.w.document.querySelector("#ort-land");
  assert.ok([...picker.options].some(o => o.value === country), country + " is actually selectable");
  picker.value = country; picker.dispatchEvent(new b.w.Event("change", {bubbles: true}));
  const selected = b.t.daten().einstellungen.ort;
  assert.equal(selected.land, country); assert.equal(selected.motivLand, country);
  assert.equal(selected.region, ""); assert.equal(selected.motivRegion, "");
  const regions = b.w.document.querySelector("#ort-region");
  if (regions) assert.ok([...regions.options].every(o => !o.value || o.value.startsWith(country + "-")),
    "The actual picker never offers another country's regions");
}
function chooseRegion(b, region) {
  openLocation(b);
  const picker = b.w.document.querySelector("#ort-region");
  assert.ok(picker && [...picker.options].some(o => o.value === region), "An actual selectable scope is required: " + region);
  picker.value = region; picker.dispatchEvent(new b.w.Event("change", {bubbles: true}));
  assert.equal(b.t.daten().einstellungen.ort.region, region);
  assert.equal(b.t.daten().einstellungen.ort.motivRegion, region);
}
function visibleDay(b, iso) {
  const cell = b.w.document.querySelector(`.wo-tag[data-appearance-date="${iso}"]`);
  assert.ok(cell, "The real week calendar renders " + iso); return cell;
}
async function dayCell(b, iso) {
  b.t.schliesseEinstellungen();
  Object.assign(b.t.zustand().kalender, {jahr: Number(iso.slice(0, 4)), monat: Number(iso.slice(5, 7)) - 1, tag: iso, ansicht: "week"});
  await b.t.wechsel("aufgaben"); await b.t.wechsel("kalender");
  return visibleDay(b, iso);
}
function expectCell(cell, marks = [], identity = "", candles = 0) {
  assert.deepEqual([...cell.querySelectorAll("[data-appearance-watermark]")].map(n => n.dataset.appearanceWatermark), marks);
  assert.deepEqual([...cell.querySelectorAll("[data-festival-id]")].map(n => n.dataset.festivalId), identity ? [identity] : []);
  assert.equal(cell.querySelectorAll('[data-motif-part="advent-candle"]').length, candles);
  assert.equal(cell.querySelectorAll('[data-motif-part="advent-flame"]').length, candles);
  for (const motif of cell.querySelectorAll("[data-appearance-watermark]")) {
    assert.equal(motif.getAttribute("aria-hidden"), "true");
    assert.equal(motif.closest("svg").getAttribute("focusable"), "false");
  }
}
function records(b) {
  return plain({holidays: b.t.daten().feiertage, workingTime: b.t.daten().zeiterfassung,
    appointments: b.t.daten().termine, notes: b.t.daten().notizen});
}
async function expectEaster(b, date, positive) {
  const cell = await dayCell(b, date), selected = b.t.daten().einstellungen.ort;
  assert.equal(b.w.MagnolieAppearance.festival(date, selected.motivLand, selected.motivRegion), positive ? "easter" : "");
  expectCell(cell, positive ? ["eggs"] : [], positive ? "easter" : "");
  return cell;
}

test("Spain: selected parent, explicit Barcelona child, Madrid and empty selection recompute the already visible day", async web => {
  const b = await boot(web, {feiertage: []});
  try {
    chooseCountry(b, "ES");
    assert.equal(b.w.document.querySelector("#ort-alle-regionen"), null, "No union of alternate Spanish scopes");
    const ids = [...b.w.document.querySelector("#ort-region").options].map(o => o.value);
    for (const code of ["ES-CT", "ES-CT-BA", "ES-MD", "ES-MD-MD", "ES-MC", "ES-MC-MU"]) assert.ok(ids.includes(code));
    assert.ok(!ids.includes("ES-CT-FAKE"));
    await dayCell(b, "2027-03-29");
    for (const [region, yes] of [["ES-CT", true], ["ES-CT-BA", true], ["ES-MD", false], ["ES-MD-MD", false], ["", false], ["ES-CT-BA", true]]) {
      chooseRegion(b, region);
      // Do not navigate or ask the renderer to rebuild a different date here.
      expectCell(visibleDay(b, "2027-03-29"), yes ? ["eggs"] : [], yes ? "easter" : "");
    }
    assert.equal(b.w.MagnolieAppearance.festival("2027-03-29", "ES", "ES-CT-FAKE"), "", "String prefixes do not supply geographic inheritance");
    assert.equal(b.w.MagnolieAppearance.festival("2027-03-29", "ES", "ES-CT,ES-MD"), "", "Text does not union mutually exclusive selections");
    chooseCountry(b, "CH");
    expectCell(visibleDay(b, "2027-03-29"));
    assert.equal(b.t.daten().feiertage.length, 0);
  } finally { b.close(); }
});

test("Spanish Mona: the four evidenced Monday areas inherit only their explicit child scopes", async web => {
  const b = await boot(web, {feiertage: []});
  try {
    chooseCountry(b, "ES");
    for (const region of ["ES-CT", "ES-CT-BA", "ES-VC", "ES-VC-AN", "ES-IB", "ES-IB-PM", "ES-MC", "ES-MC-MU"]) {
      chooseRegion(b, region);
      await expectEaster(b, "2026-04-06", true);
    }
    for (const region of ["ES-MD", "ES-AN", "ES-GA", "ES-PV"]) {
      chooseRegion(b, region); await expectEaster(b, "2026-04-06", false);
    }
  } finally { b.close(); }
});

test("Murcia: Sunday and Monday remain cultural with an empty holiday calendar in all three reviewed years", async web => {
  const b = await boot(web, {feiertage: []});
  try {
    chooseCountry(b, "ES"); chooseRegion(b, "ES-MC-MU");
    const before = records(b), projection = plain(b.t.zeitKalenderProjektion());
    for (const dates of Object.values(western)) for (const day of dates) {
      const cell = await expectEaster(b, day, true);
      assert.equal(b.t.feiertageAm(day, true).length, 0);
      assert.equal(cell.classList.contains("feiertag"), false);
      assert.deepEqual(plain(b.t.zeitKalenderProjektion()), projection);
    }
    assert.deepEqual(records(b), before);
    chooseRegion(b, "ES-CT"); await expectEaster(b, "2026-04-05", false);
  } finally { b.close(); }
});

for (const country of ["CH", "LU", "LI"]) test(`${country}: Sunday evidence does not make a country-wide Easter Monday rule`, async web => {
  const b = await boot(web, {feiertage: []});
  try {
    chooseCountry(b, country);
    if (country === "CH") chooseRegion(b, "CH-ZH");
    for (const dates of Object.values(western)) {
      await expectEaster(b, dates[0], true); await expectEaster(b, dates[1], false);
    }
  } finally { b.close(); }
});

test("DE, RO and UA: independently recorded western/eastern dates retain one Easter identity and the same SVG", async web => {
  const b = await boot(web, {feiertage: []});
  try {
    let eggPaths;
    for (const country of ["DE", "RO", "UA"]) {
      chooseCountry(b, country);
      for (const year of [2026, 2027, 2028]) {
        const day = country === "DE" ? western[year][0] : eastern[year];
        const cell = await expectEaster(b, day, true);
        const paths = [...cell.querySelectorAll('[data-appearance-watermark="eggs"] path')].map(p => p.outerHTML);
        assert.ok(paths.length > 0);
        if (!eggPaths) eggPaths = paths; else assert.deepEqual(paths, eggPaths, "Calendar/date differences do not change festival identity or drawing");
        if (year !== 2028) await expectEaster(b, country === "DE" ? eastern[year] : western[year][0], false);
      }
    }
    chooseCountry(b, "DE");
    for (const day of ["2027-04-28", "2025-04-20", "2029-04-01"]) await expectEaster(b, day, false);
  } finally { b.close(); }
});

for (const country of ["DK", "NO", "SE", "LU"]) test(`${country}: four source-backed Advent Sundays without provider data; new dates stop at 2028`, async web => {
  const b = await boot(web, {feiertage: []});
  try {
    chooseCountry(b, country); const before = records(b);
    for (const dates of Object.values(advent)) for (const [index, day] of dates.entries()) {
      const companion = day === "2028-12-24" ? "santa" : country === "LU" && day === "2026-12-06" ? "boots" : "";
      const cell = await dayCell(b, day);
      expectCell(cell, ["advent", ...(companion ? [companion] : [])], day === "2028-12-24" ? "christmas-eve" : "", index + 1);
      assert.equal(cell.classList.contains("feiertag"), false);
      assert.equal(b.t.feiertageAm(day, true).length, 0);
    }
    for (const day of ["2025-11-30", "2026-11-22", "2026-11-30", "2028-11-26", "2029-12-02"]) expectCell(await dayCell(b, day));
    assert.deepEqual(records(b), before);
    assert.deepEqual(plain(b.t.zeitKalenderProjektion()).holidays, []);
  } finally { b.close(); }
});

test("DE/AT historical Advent survives; unreviewed country choices do not inherit it", async web => {
  const b = await boot(web, {feiertage: []});
  try {
    for (const country of ["DE", "AT"]) {
      chooseCountry(b, country);
      for (const day of ["1950-12-03", "2025-11-30", "2029-12-02"]) expectCell(await dayCell(b, day), ["advent"], "", 1);
      expectCell(await dayCell(b, "1949-11-27"));
    }
    for (const country of ["JP", "CN", "CH", "ES"]) {
      chooseCountry(b, country); expectCell(await dayCell(b, "2026-11-29"));
    }
  } finally { b.close(); }
});

test("Advent aliases count once on the selected local Sunday while source rows remain", async web => {
  const iso = "2026-12-13";
  const copy = (id, uid, source, titel, datum = iso) => ({
    id, uid, icsQuelleId: source, datum, titel, sync: true, notiz: "Gedenk- und Festtage",
    icsRoundtrip: ["TRANSP:TRANSPARENT"]
  });
  const b = await boot(web, {termine: [
    copy("numeric", "advent", "system", "3. Advent"),
    copy("word", "advent", "import", "Dritter Advent"),
    copy("other", "unrelated", "system", "Dritter Advent"),
    copy("wrong-numeric", "advent", "system", "3. Advent", "2026-12-14"),
    copy("wrong-word", "advent", "import", "Dritter Advent", "2026-12-14")
  ]});
  try {
    const before = records(b);
    chooseCountry(b, "DE"); chooseRegion(b, "DE-SN");
    const week = await dayCell(b, iso);
    expectCell(week, ["advent"], "", 3);
    assert.equal(week.querySelectorAll(".mini-termin").length, 2);
    for (const [view, selector] of [
      ["month", `[data-fokus="kalender-tag:${iso}"] .mini-termin`],
      ["day", "#inhalt-links .tages-ganztags > *"]
    ]) {
      Object.assign(b.t.zustand().kalender, {tag: iso, ansicht: view});
      await b.t.wechsel("aufgaben"); await b.t.wechsel("kalender");
      assert.equal(b.w.document.querySelectorAll(selector).length, 2, view);
    }
    assert.equal(b.w.document.querySelectorAll("#inhalt-rechts .tages-ganztags > *").length, 2);
    chooseCountry(b, "US");
    expectCell(await dayCell(b, iso));
    assert.equal(b.t.termineAm(iso, true).length, 3);
    assert.deepEqual(records(b), before);
  } finally { b.close(); }
});

test("Christmas aliases require a matching statutory all-day holiday and a qualified calendar copy", async web => {
  const first = "2026-12-25", second = "2026-12-26";
  const official = (datum, name, extra = {}) => ({
    id: `official-${datum}`, name, von: datum, bis: datum, art: "public-holiday",
    country: "DE", nationwide: true, providerType: "Public", temporalScope: "FullDay", ...extra
  });
  const imported = (id, datum, titel, kategorien, extra = {}) => ({
    id, uid: `${id}@example.invalid`, icsQuelleId: "import", datum, titel, kategorien, sync: true, ...extra
  });
  const book = {
    feiertage: [official(first, "1. Weihnachtsfeiertag"), official(second, "2. Weihnachtsfeiertag")],
    termine: [
      imported("qualified-first", first, "Erster Weihnachtstag", "Public"),
      imported("qualified-second", second, "Zweiter Weihnachtstag", "Feiertag"),
      imported("own", first, "Erster Weihnachtstag", ""),
      imported("optional", second, "Zweiter Weihnachtstag", "Public,Optional"),
      imported("all-day-shift", second, "Zweiter Weihnachtstag", "Public,Schicht"),
      imported("service", second, "Zweiter Weihnachtstag", "Feiertag,Gottesdienst"),
      imported("half-day", second, "Zweiter Weihnachtstag", "Public,Half Day"),
      imported("private", second, "Zweiter Weihnachtstag", "Public,Privat"),
      imported("qualified-both", second, "Zweiter Weihnachtstag", "Public,Feiertag"),
      imported("shift", second, "Zweiter Weihnachtstag", "Public", {zeit: "09:00"})
    ]
  };
  const b = await boot(web, book);
  try {
    chooseCountry(b, "DE"); chooseRegion(b, "DE-SN");
    const snapshot = records(b);
    const week = await dayCell(b, first);
    assert.equal(week.querySelectorAll(".mini-termin").length, 1, "only the own all-day appointment remains");
    assert.equal(b.t.feiertageAm(first, true).length, 1);
    assert.equal(b.t.feiertageAm(second, true).length, 1);
    assert.deepEqual(plain(b.t.termineAm(second, true)).map(item => item.id).sort(), [
      "all-day-shift", "half-day", "optional", "private", "service", "shift"
    ]);
    Object.assign(b.t.zustand().kalender, {tag: first, ansicht: "month"});
    await b.t.wechsel("aufgaben"); await b.t.wechsel("kalender");
    assert.equal(b.w.document.querySelectorAll(`[data-fokus="kalender-tag:${first}"] .mini-termin`).length, 1);
    Object.assign(b.t.zustand().kalender, {tag: first, ansicht: "day"});
    await b.t.wechsel("aufgaben"); await b.t.wechsel("kalender");
    assert.equal(b.w.document.querySelectorAll("#inhalt-links .tages-ganztags > *").length, 1);
    chooseCountry(b, "AT");
    assert.equal(b.t.termineAm(first, true).length, 2, "a German record cannot identify a holiday in Austria");
    assert.deepEqual(records(b), snapshot);
  } finally { b.close(); }
  const partial = await boot(web, {
    feiertage: [
      official(first, "1. Weihnachtsfeiertag", {temporalScope: "HalfDay"}),
      official(second, "2. Weihnachtsfeiertag", {providerType: "Bank"})
    ],
    termine: book.termine.slice(0, 2)
  });
  try {
    chooseCountry(partial, "DE");
    assert.equal(partial.t.termineAm(first, true).length, 1);
    assert.equal(partial.t.termineAm(second, true).length, 1);
  } finally { partial.close(); }
});

test("Christmas copies with qualifiers, personal details or incomplete holiday evidence survive reopening", async web => {
  const full = {providerType: "Public", temporalScope: "FullDay"};
  const feiertage = [], termine = [];
  function add(id, datum, titel, metadata, extra = {}) {
    feiertage.push({id: `official-${id}`, von: datum, bis: datum, art: "public-holiday", country: "DE",
      nationwide: true, name: datum.endsWith("-25") ? "1. Weihnachtsfeiertag" : "2. Weihnachtsfeiertag", ...metadata});
    termine.push({id, datum, titel, kategorien: "Public", sync: true, uid: `${id}@example.invalid`, icsQuelleId: "import", ...extra});
  }
  add("bavaria", "2027-12-25", "1. Weihnachtsfeiertag Bayern", full);
  add("year", "2026-12-25", "1. Weihnachtsfeiertag 2026", {providerType: "Public", temporalScope: "HalfDay"});
  add("comment", "2026-12-26", "Zweiter Weihnachtstag", {comment: "Synthetic comment"});
  add("type", "2027-12-26", "Zweiter Weihnachtstag", {providerType: "Public"});
  add("scope", "2028-12-26", "Zweiter Weihnachtstag", {temporalScope: "FullDay"});
  add("place", "2028-12-25", "Erster Weihnachtstag", full, {ort: "Familienhaus"});
  add("note", "2029-12-25", "Erster Weihnachtstag", full, {notiz: "Essen mitbringen"});
  add("own", "2029-12-26", "Zweiter Weihnachtstag", full, {sync: false, icsQuelleId: "", ort: "Gemeindehaus"});

  const b = await boot(web, {feiertage, termine});
  try {
    chooseCountry(b, "DE"); chooseRegion(b, "DE-SN");
    const before = records(b);
    async function check(app) {
      assert.equal(app.t.daten().einstellungen.ort.region, "DE-SN");
      assert.deepEqual(records(app), before);
      for (const {id, datum} of termine) {
        const cell = await dayCell(app, datum);
        assert.deepEqual(plain(app.t.feiertageAm(datum, true)).map(item => item.id), [`official-${id}`], datum);
        assert.deepEqual(plain(app.t.termineAm(datum, true)).map(item => item.id), [id], datum);
        assert.deepEqual([...cell.querySelectorAll(".mini-termin")].map(item => item.dataset.terminId), [id], datum);
      }
      assert.deepEqual(records(app), before);
    }
    await check(b);
    b.t.speichereJetzt();
    const reopened = await boot(web, JSON.parse(b.ack().text));
    try { await check(reopened); } finally { reopened.close(); }
  } finally { b.close(); }
});

test("24 December 2028: Christmas Eve and four Advent candles both survive rendering, SaveACK and cold reopen", async web => {
  const b = await boot(web, {feiertage: [], notizen: [{id: "kept-culture-note", titel: "Keep", text: "Unchanged"}]});
  try {
    for (const country of ["DE", "AT", "DK", "NO", "SE", "LU"]) {
      chooseCountry(b, country); const before = records(b);
      const cell = await dayCell(b, "2028-12-24");
      expectCell(cell, ["advent", "santa"], "christmas-eve", 4);
      assert.equal(cell.querySelectorAll("[data-appearance-pair]").length, 1);
      assert.deepEqual(records(b), before);
    }
    b.t.speichereJetzt(); const reopened = await boot(web, JSON.parse(b.ack().text));
    try {
      assert.deepEqual(records(reopened), records(b));
      expectCell(await dayCell(reopened, "2028-12-24"), ["advent", "santa"], "christmas-eve", 4);
    } finally { reopened.close(); }
  } finally { b.close(); }
});

for (const providerType of ["Public", "Bank", "School"]) test(`${providerType}: a synthetic imported Easter/Advent label cannot authorize a Japanese cultural motif`, async web => {
  const rows = ["2026-04-05", "2026-11-29"].map((day, index) => ({id: `culture-provider-guard-${index}`, country: "JP", region: "", regions: [], nationwide: true,
    von: day, bis: day, name: "Synthetic Easter / Advent guard — not an official source", providerType, temporalScope: "FullDay",
    art: providerType === "School" ? "school-holiday" : "public-holiday"}));
  const b = await boot(web, {feiertage: rows});
  try {
    chooseCountry(b, "JP"); const before = records(b), projection = plain(b.t.zeitKalenderProjektion());
    assert.equal(projection.holidays.length, providerType === "Public" ? 2 : 0, "Original public/non-public time semantics remain separate");
    for (const day of ["2026-04-05", "2026-11-29"]) {
      const cell = await dayCell(b, day); expectCell(cell);
      assert.ok(b.t.feiertageAm(day, true).some(row => row.providerType === providerType), "The synthetic guard is actually displayed as a calendar entry");
      assert.equal(cell.classList.contains("feiertag"), providerType === "Public");
    }
    assert.deepEqual(records(b), before); assert.deepEqual(plain(b.t.zeitKalenderProjektion()), projection);
  } finally { b.close(); }
});

test("Cultural rendering does not create target-time deductions or alter a real work record/ODS payload", async web => {
  const start = Date.parse("2026-04-06T08:00:00Z") / 60000;
  const work = {id: "22222222-2222-4222-8222-222222222222", startMinute: start, endMinute: start + 480,
    pauseMinute: null, pauseMinutes: 30, zone: "UTC", type: "Real work control", note: "Preserve work", modifiedMs: 1000,
    deleted: false, clock: {"11111111-1111-4111-8111-111111111111": 1}, pausePlan: null};
  const b = await boot(web, {feiertage: [], zeiterfassung: {enabled: true, actor: "11111111-1111-4111-8111-111111111111", counter: 1, entries: [work]}});
  try {
    chooseCountry(b, "ES"); chooseRegion(b, "ES-MC");
    assert.equal(b.t.daten().zeiterfassung.entries.length, 1);
    const before = records(b), ods = plain(b.t.zeitOdsNutzlast(2026, 3)), projection = plain(b.t.zeitKalenderProjektion());
    assert.equal(ods.sheet.entries.length, 1); assert.deepEqual(projection.holidays, []);
    await expectEaster(b, "2026-04-05", true); await expectEaster(b, "2026-04-06", true);
    assert.deepEqual(records(b), before); assert.deepEqual(plain(b.t.zeitOdsNutzlast(2026, 3)), ods);
    assert.deepEqual(plain(b.t.zeitKalenderProjektion()), projection, "No full-day holiday deduction is synthesized from a watermark");
  } finally { b.close(); }
});

test("All 20 UI languages retain the selected Spanish area and the same positive/negative watermarks", async web => {
  const b = await boot(web, {feiertage: []});
  try {
    chooseCountry(b, "ES"); chooseRegion(b, "ES-CT-BA");
    const before = records(b);
    for (const locale of locales) {
      if (locale !== "en") b.w.eval(fs.readFileSync(path.join(web, "i18n", locale + ".js"), "utf8"));
      b.w.MagnolieI18n.setLocale(locale);
      assert.equal(b.t.daten().einstellungen.ort.land, "ES");
      assert.equal(b.t.daten().einstellungen.ort.region, "ES-CT-BA");
      await expectEaster(b, "2027-03-29", true);
      chooseRegion(b, "ES-MD-MD"); await expectEaster(b, "2027-03-29", false);
      chooseRegion(b, "ES-CT-BA");
      assert.deepEqual(records(b), before);
    }
  } finally { b.close(); }
});

function missingSourceChecks() {
  // generated_files returns bytes in memory. Only the temporary negative input
  // is written; neither product sources nor generated outputs are modified.
  const code = String.raw`
import copy, importlib.util, json, pathlib, sys, tempfile
root=pathlib.Path(sys.argv[1])
spec=importlib.util.spec_from_file_location("holiday_generator",root/"tools/generate_holiday_catalog.py")
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
catalog,_=module.validated_catalog()
original=json.loads(module.CULTURE_SOURCE.read_text())
results=[]
with tempfile.TemporaryDirectory(prefix="culture-negative-860-") as temporary:
    module.CULTURE_SOURCE=pathlib.Path(temporary)/"culture.json"
    for kind in ("missing-advent-source", "invalid-original-hash"):
        altered=copy.deepcopy(original)
        if kind=="missing-advent-source":
            altered["sources"]=[s for s in altered["sources"] if s["id"]!="dk-advent"]
        else:
            next(s for s in altered["sources"] if s["id"]=="dk-advent")["sha256"]=""
        module.CULTURE_SOURCE.write_text(json.dumps(altered))
        try: module.generated_files(catalog)
        except AssertionError: results.append({"case":kind,"rejected":True})
        else: raise AssertionError("unverified cultural source accepted: "+kind)
print(json.dumps(results))
`;
  const results = JSON.parse(execFileSync(process.env.MAGNOLIE_PYTHON || process.env.PYTHON || "python3", ["-B", "-c", code, root], {encoding: "utf8", maxBuffer: 2 * 1024 * 1024}));
  assert.deepEqual(results, [{case: "missing-advent-source", rejected: true}, {case: "invalid-original-hash", rejected: true}]);
  return results;
}

(async () => {
  const generatorGuards = missingSourceChecks(), results = [];
  for (const web of roots) for (const item of cases) {
    if (process.env.MAGNOLIE_TEST_TRACE) console.log(web + ": " + item.name);
    try { await item.fn(path.join(root, web)); results.push({web, name: item.name, ok: true}); }
    catch (error) { results.push({web, name: item.name, ok: false, error: error.stack}); console.error(`FAIL ${web}: ${item.name}\n${error.stack}`); }
    finally { await new Promise(resolve => setImmediate(resolve)); if (global.gc) global.gc(); }
  }
  const files = roots.flatMap(web => ["anwendung.js", "appearance.js", "normative-timezones.js", "i18n.js", ...locales.filter(x => x !== "en").map(x => "i18n/" + x + ".js")].map(file => web + "/" + file));
  files.push("magnolie-organizer-windows/tests/holiday-cultural-regions.js", "magnolie-organizer-windows/tests/desktop-state-regressions.js", "tools/generate_holiday_catalog.py",
    "contracts/holiday-cultural-calendar.json", "contracts/holiday-festival-identities.json", "contracts/holiday-provider-regions.json");
  const report = {ok: results.every(r => r.ok), passed: results.filter(r => r.ok).length, total: results.length,
    generatorGuards, uiLocales: locales, years: [2026, 2027, 2028], sourceSHA256: Object.fromEntries(files.map(file => [file, createHash("sha256").update(fs.readFileSync(path.join(root, file))).digest("hex")])),
    scope: "Both complete desktop scripts, actual settings events and calendar renderer in existing host; no native GUI or screenshot acceptance", results};
  if (process.env.MAGNOLIE_HOLIDAY_REPORT) fs.writeFileSync(process.env.MAGNOLIE_HOLIDAY_REPORT, JSON.stringify(report, null, 2) + "\n");
  console.log(JSON.stringify({ok: report.ok, passed: report.passed, total: report.total, generatorGuards: generatorGuards.length, uiLocales: locales.length}));
  if (!report.ok) process.exitCode = 1;
})().catch(error => { console.error(error.stack || error); process.exitCode = 1; });
