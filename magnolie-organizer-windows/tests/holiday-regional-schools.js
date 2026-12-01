"use strict";
// Refs #860. Actual Python catalog adapter -> both complete desktop apps ->
// exact school selection, callback/cache, informative days and SaveACK/reopen.
// Expected dates below are independently recorded source facts, not computed
// from the generated catalog. No holiday implementation is copied here.
const fs = require("node:fs"), path = require("node:path"), os = require("node:os"), Module = require("node:module");
const assert = require("node:assert/strict"), {execFileSync} = require("node:child_process"), {createHash} = require("node:crypto");
const root = path.resolve(__dirname, "../.."), scratch = fs.mkdtempSync(path.join(os.tmpdir(), "holiday-regional-schools-860-"));
const webRoots = ["magnolie-organizer/web", "magnolie-organizer-windows/app/web"];
function harness(relative, boundary, exports) {
  const file = path.join(root, relative), source = fs.readFileSync(file, "utf8");
  assert.equal(source.split(boundary).length, 2, "Existing complete-script harness has one extraction boundary");
  const loaded = new Module(file, module); loaded.filename = file; loaded.paths = Module._nodeModulePaths(path.dirname(file));
  loaded._compile(source.split(boundary)[0] + "\nmodule.exports = {" + exports + "};", file);
  return loaded.exports;
}
const {boot} = harness("magnolie-organizer-windows/tests/holiday-cache.js", "const cases = [];", "boot");
const visual = harness("magnolie-organizer-windows/tests/holiday-semantics.js",
  "const cases = [], test = (name, fn) => cases.push({ name, fn });",
  "calendarCell, assertCalendar, assertYearMini, assertAgenda, assertPlanner");
const selections = [
  ["CA", "CA-ON-TDSB-ELEMENTARY"], ["CA", "CA-ON-TDSB-SECONDARY"], ["CA", "CA-QC-CSSDM-YOUTH"],
  ["CA", "CA-SK-SPSD-PREK8"], ["CA", "CA-AB-CBE-K9"], ["CA", "CA-NB-DSFNE-PRIMARY"],
  ["US", "US-FED"], ["US", "US-NY-NYCPS-ELEMENTARY-PREK"], ["US", "US-NY-NYCPS-HIGH-6-12"],
  ["US", "US-IL-CPS-K12"], ["US", "US-IL-CPS-PREK"],
  ["GB", "GB-WLS-CARDIFF"], ["GB", "GB-WLS-SWANSEA"], ["GB", "GB-ENG-LEEDS-LA"],
  ["GB", "GB-WLS"], ["GB", "GB-ENG"]
];
const queryFile = path.join(scratch, "queries.json"), responseFile = path.join(scratch, "actual-responses.json");
fs.writeFileSync(queryFile, JSON.stringify(selections.flatMap(([land, region]) => [true, false].map(ferien =>
  ({land, region, regionen: [], jahre: [2026, 2027, 2028], ferien})))));
const python = String.raw`
import hashlib,json,pathlib,sys
root=pathlib.Path(sys.argv[1]);sys.path.insert(0,str(root/"magnolie-organizer/pruefungen"))
from test_holiday_fetch_coverage import product_functions
product=product_functions();product["_REGIONAL"]["language"]="en"
requests=[]
def forbidden(url):
    requests.append(url)
    raise AssertionError("Official school calendar unexpectedly requested HTTP: "+url)
cases=[]
for q in json.loads(pathlib.Path(sys.argv[2]).read_text()):
    result=product["feiertage_abrufen"](q["land"],q["region"],q["jahre"],q["ferien"],forbidden,regionen=q["regionen"])
    cases.append({"query":q,"response":result})
rejected=[]
for country,regions in [("CA",["CA-ON-TDSB-ELEMENTARY","CA-ON-TDSB-SECONDARY"]),
                        ("US",["US-FED","US-NY-NYCPS-ELEMENTARY-PREK"]),
                        ("GB",["GB-WLS-CARDIFF","GB-ENG-LEEDS-LA"]),
                        ("GB",["GB-ENG","GB-WLS","GB-SCT","GB-NIR"])]:
    try:
        product["feiertage_abrufen"](country,"",[2026,2027,2028],True,forbidden,regionen=[[r,r]for r in regions])
    except RuntimeError as error:
        assert "not available" in str(error)
        rejected.append({"country":country,"regions":regions,"rejected":True})
    else:
        raise AssertionError("Alternative school/employer scopes were combined: "+country)
assert not requests
catalog=json.loads((root/"contracts/holiday-official-catalog.json").read_text())
profiles={c:{k:v for k,v in catalog["countries"][c].items()if k not in ("entries","sources")} for c in ("CA","US","GB")}
files=["magnolie-organizer/pruefungen/test_holiday_fetch_coverage.py","magnolie-organizer/bin/magnolie-organizer",
       "magnolie-organizer/bin/magnolie_holiday_catalog.py","magnolie-organizer/bin/magnolie_holiday_catalog_data.py",
       "contracts/holiday-official-catalog.json"]
bindings={name:hashlib.sha256((root/name).read_bytes()).hexdigest() for name in files}
pathlib.Path(sys.argv[3]).write_text(json.dumps({"cases":cases,"profiles":profiles,"rejectedUnions":rejected,
    "httpRequests":requests,"sourceBindings":bindings},ensure_ascii=False)+"\n")
`;
execFileSync(process.env.MAGNOLIE_PYTHON || process.env.PYTHON || "python3",
  ["-B", "-c", python, root, queryFile, responseFile], {cwd: root, encoding: "utf8", maxBuffer: 8 * 1024 * 1024});
const actual = JSON.parse(fs.readFileSync(responseFile, "utf8"));
assert.equal(actual.cases.length, 32); assert.equal(actual.rejectedUnions.length, 4); assert.deepEqual(actual.httpRequests, []);
const plain = value => JSON.parse(JSON.stringify(value));
const settings = b => { b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-ort").click(); };
function selectRegion(b, region) {
  const select = b.w.document.querySelector("#ort-region");
  assert.ok(select && [...select.options].some(option => option.value === region), `${region} is selectable in the real settings`);
  select.value = region; select.dispatchEvent(new b.w.Event("change", {bubbles: true}));
  assert.equal(b.t.daten().einstellungen.ort.region, region);
}
function choose(b, country, region) {
  settings(b);
  const select = b.w.document.querySelector("#ort-land");
  select.value = country; select.dispatchEvent(new b.w.Event("change", {bubbles: true}));
  assert.equal(b.t.daten().einstellungen.ort.region, "", "Changing country clears the previous school selection");
  assert.deepEqual([...b.w.document.querySelector("#ort-region").options].map(option => option.value).filter(Boolean), actual.profiles[country].regions);
  assert.equal(b.w.document.querySelector("#ort-alle-regionen"), null, "Alternative school/employer calendars cannot be united");
  if (region) selectRegion(b, region);
}
function sample(country, region, school = true) {
  const found = actual.cases.find(item => item.query.land === country && item.query.region === region && item.query.ferien === school);
  assert.ok(found, `Actual Python reply exists for ${country}/${region}/school=${school}`); return found;
}
function retrieve(b, country, region, school = true, responseOverride) {
  const request = b.start(3);
  assert.equal(request.land, country); assert.equal(request.region, region); assert.equal(request.ferien, school);
  assert.deepEqual(request.jahre, [2026, 2027, 2028]); assert.deepEqual(request.regionen, []);
  const source = sample(country, region, school), response = responseOverride || source.response;
  const before = JSON.stringify(response); b.reply(response);
  assert.equal(JSON.stringify(response), before, "Desktop callback preserves the actual native response object");
  return source;
}
function imported(web, country, region, school = true, cached = [], options = {}) {
  const b = boot(web, cached, {land: country, region, ferien: school, ...options});
  retrieve(b, country, region, school); return b;
}
const shown = (b, day, provider, temporal) => plain(b.t.feiertageAm(day, true)).filter(row =>
  (!provider || row.providerType === provider) && (!temporal || row.temporalScope === temporal));
const publicDates = b => plain(b.t.zeitKalenderProjektion()).holidays.map(row => row.date);
function noSchoolTimeDeduction(b, day) {
  assert.ok(!publicDates(b).includes(day), "School information does not enter the statutory working-time holiday projection");
  const sheet = plain(b.t.zeitOdsNutzlast(Number(day.slice(0, 4)), Number(day.slice(5, 7)) - 1, "", [Number(day.slice(8))])).sheet;
  assert.ok(!sheet.calendar.holidays.some(row => row.date === day), "Native time-export payload has no school-only holiday deduction");
  const html = new b.w.DOMParser().parseFromString(b.t.zeitDruckSeite(sheet), "text/html");
  assert.equal(html.querySelectorAll("tbody tr.holiday").length, 0, "Actual time-report HTML does not mark the school-only day as a public holiday");
}
function cached(id, country, region, art = "school-holiday") {
  return {id, country, region, regions: [region], nationwide: false,
    von: "2027-09-09", bis: "2027-09-09", name: "Separately verified local " + id, art,
    providerType: art === "school-holiday" ? "School" : "Public", temporalScope: "FullDay", comment: "Independent local addition; preserve without exact annual authority"};
}
const cases = [], test = (name, fn) => cases.push({name, fn});

for (const [country, region] of selections.filter(([, region]) => !["US-FED", "GB-WLS", "GB-ENG"].includes(region)))
  test(`${region}: positive selected facts, no complete-year certificate, SaveACK and reopening`, web => {
    const old = cached("keep-local-school", country, region), publicOld = cached("keep-local-public", country, region, "public-holiday");
    const b = imported(web, country, region, true, [old, publicOld], {alleRegionen: true});
    try {
      assert.equal(b.t.daten().einstellungen.ort.alleRegionen, false);
      assert.equal(b.w.document.querySelector("#ort-alle-regionen"), null);
      const response = sample(country, region).response;
      assert.deepEqual(response.abrufbereiche, [], "Selected school scope has positive facts but no annual replacement authority");
      assert.ok(response.feiertage.some(row => row.providerType === "School"));
      for (const row of response.feiertage) assert.ok(b.entries().some(saved =>
        ["country", "von", "bis", "art", "providerType", "temporalScope", "comment", "nationwide"].every(key => saved[key] === row[key]) &&
        saved.name.startsWith(row.name) && row.regions.every(area => saved.regions.includes(area))),
        `Positive ${row.providerType} fact retained: ${region} ${row.von}`);
      assert.ok(b.entries().some(row => row.id === old.id)); assert.ok(b.entries().some(row => row.id === publicOld.id));
      const expected = b.entries(), saved = b.save(), reopened = boot(web, [], {}, saved);
      try {
        assert.deepEqual(reopened.entries(), expected);
        assert.equal(reopened.t.daten().einstellungen.ort.region, region);
        assert.equal(reopened.t.daten().einstellungen.ort.alleRegionen, false);
        assert.deepEqual(publicDates(reopened), publicDates(b));
      } finally { reopened.close(); }
    } finally { b.close(); }
  });

test("Ontario TDSB: correct public parent, grade-specific school day and independent public opt-out", async web => {
  const country = "CA", region = "CA-ON-TDSB-ELEMENTARY", b = imported(web, country, region);
  try {
    assert.equal(shown(b, "2027-01-01", "Public").length, 1); assert.ok(publicDates(b).includes("2027-01-01"));
    assert.ok(b.entries().some(row => row.von === "2027-01-01" && row.providerType === "Public" && !row.nationwide && row.regions.includes(region)));
    assert.equal(shown(b, "2027-01-15", "School", "FullDay").length, 1);
    assert.equal(shown(b, "2027-02-02", "School").length, 0); noSchoolTimeDeduction(b, "2027-01-15");
    await visual.assertCalendar(b, "2027-01-15", ["Professional development"], "school");
    settings(b); b.w.document.querySelector("#ort-ferien").click();
    retrieve(b, country, region, false);
    assert.equal(shown(b, "2027-01-15", "School").length, 0);
    assert.ok(publicDates(b).includes("2027-01-01"), "School visibility switch does not hide the compatible public parent");
    assert.ok(b.entries().some(row => row.von === "2027-01-15" && row.providerType === "School"), "Opt-out preserves stored school data");
  } finally { b.close(); }
});

test("Québec youth: common public dates apply, employee Easter alternatives do not", async web => {
  const b = imported(web, "CA", "CA-QC-CSSDM-YOUTH");
  try {
    for (const day of ["2027-01-01", "2027-05-24"]) {
      assert.equal(shown(b, day, "Public").length, 1); assert.ok(publicDates(b).includes(day));
    }
    for (const day of ["2027-03-26", "2027-03-29"]) {
      assert.equal(shown(b, day, "Public").length, 0);
      assert.equal(shown(b, day, "School", "FullDay").length, 1);
      noSchoolTimeDeduction(b, day); await visual.assertCalendar(b, day, [], "school");
    }
    assert.ok(!b.entries().some(row => row.providerType === "Public" && ["2027-03-26", "2027-03-29"].includes(row.von)));
  } finally { b.close(); }
});

test("US school selection does not apply cached federal employee holidays", web => {
  const b = imported(web, "US", "US-FED", false);
  try {
    assert.ok(publicDates(b).includes("2027-06-18"));
    settings(b); selectRegion(b, "US-NY-NYCPS-HIGH-6-12");
    b.w.document.querySelector("#ort-ferien").click();
    retrieve(b, "US", "US-NY-NYCPS-HIGH-6-12");
    assert.ok(b.entries().some(row => row.providerType === "Public" && row.von === "2027-06-18" && row.regions.includes("US-FED")),
      "Changing school scope retains independently cached federal data");
    assert.equal(shown(b, "2027-06-18").length, 0); assert.deepEqual(publicDates(b), []);
    assert.ok(sample("US", "US-NY-NYCPS-HIGH-6-12").response.feiertage.every(row => row.art === "school-holiday" && !row.regions.includes("US-FED")));
    const reopened = boot(web, [], {}, b.save());
    try {
      assert.equal(shown(reopened, "2027-06-18").length, 0);
      settings(reopened); selectRegion(reopened, "US-FED");
      assert.ok(publicDates(reopened).includes("2027-06-18"), "Returning to federal scope reuses saved dates without a new fetch");
    } finally { reopened.close(); }
  } finally { b.close(); }
});

test("NYC remote teaching and Chicago election closure remain different school calendars", async web => {
  const b = imported(web, "US", "US-NY-NYCPS-ELEMENTARY-PREK");
  try {
    assert.equal(shown(b, "2026-11-03", "School").length, 0, "NYC remote instruction is not a vacation");
    settings(b); selectRegion(b, "US-IL-CPS-K12"); retrieve(b, "US", "US-IL-CPS-K12");
    assert.equal(shown(b, "2026-11-03", "School", "FullDay").length, 1);
    noSchoolTimeDeduction(b, "2026-11-03"); await visual.assertCalendar(b, "2026-11-03", ["Election"], "school");
    assert.equal(shown(b, "2026-08-24", "BackToSchool").length, 1);
    settings(b); selectRegion(b, "US-IL-CPS-PREK"); retrieve(b, "US", "US-IL-CPS-PREK");
    assert.equal(shown(b, "2026-08-24", "BackToSchool").length, 0);
    assert.equal(shown(b, "2026-08-25", "BackToSchool").length, 1);
    assert.equal(shown(b, "2026-08-25", "School").length, 0);
    settings(b); selectRegion(b, "US-NY-NYCPS-ELEMENTARY-PREK");
    assert.equal(shown(b, "2026-11-03", "School").length, 0, "Cached Chicago closure cannot leak into NYC");
  } finally { b.close(); }
});

for (const [country, region, day, detail] of [
  ["US", "US-NY-NYCPS-ELEMENTARY-PREK", "2027-03-03", "three hours early"],
  ["US", "US-NY-NYCPS-HIGH-6-12", "2027-03-19", "three hours early"],
  ["CA", "CA-SK-SPSD-PREK8", "2026-09-02", "morning only"],
  ["CA", "CA-AB-CBE-K9", "2027-06-25", "early dismissal"],
  ["CA", "CA-NB-DSFNE-PRIMARY", "2026-11-06", "half-shaded"]
]) test(`${region}/${day}: real School PartDay is informative in every view/export and survives SaveACK`, async web => {
  const b = imported(web, country, region);
  const check = async app => {
    const partial = shown(app, day, "School", "PartDay");
    assert.equal(partial.length, 1);
    assert.ok(partial[0].name.includes("Partial-day holiday") && partial[0].comment.toLowerCase().includes(detail));
    assert.equal(partial[0].von, day); assert.equal(partial[0].bis, day);
    assert.equal(shown(app, day, "School", "FullDay").length, 0); assert.equal(shown(app, day, "School", "HalfDay").length, 0);
    noSchoolTimeDeduction(app, day);
    await visual.assertCalendar(app, day, ["Partial-day holiday", detail], "");
    await visual.assertYearMini(app, day, ["Partial-day holiday"], "");
    await visual.assertAgenda(app, day, "Partial-day holiday", "");
    visual.assertPlanner(app, day, ["Partial-day holiday", detail], "");
  };
  try {
    await check(b);
    const entries = b.entries(), reopened = boot(web, [], {}, b.save());
    try { assert.deepEqual(reopened.entries(), entries); await check(reopened); }
    finally { reopened.close(); }
  } finally { b.close(); }
});

test("Welsh and Leeds school calendars use exact selections with no all-region union", async web => {
  const b = imported(web, "GB", "GB-WLS-CARDIFF", true, [], {alleRegionen: true});
  try {
    assert.equal(b.t.daten().einstellungen.ort.alleRegionen, false);
    assert.equal(b.w.document.querySelector("#ort-alle-regionen"), null);
    assert.equal(shown(b, "2027-02-08", "School").length, 1); assert.equal(shown(b, "2027-02-15", "School").length, 0);
    assert.ok(publicDates(b).includes("2027-01-01"), "Named Welsh school area keeps its applicable public parent dates");
    await visual.assertCalendar(b, "2027-02-08", ["Winter break"], "school");
    settings(b); selectRegion(b, "GB-ENG-LEEDS-LA"); retrieve(b, "GB", "GB-ENG-LEEDS-LA");
    assert.equal(shown(b, "2027-02-08", "School").length, 0); assert.equal(shown(b, "2027-02-15", "School").length, 1);
    noSchoolTimeDeduction(b, "2027-02-15");
    assert.ok(b.entries().some(row => row.regions.includes("GB-WLS-CARDIFF") && row.von === "2027-02-08"),
      "Changing council preserves the earlier Welsh source fact");
    const reopened = boot(web, [], {}, b.save());
    try {
      assert.equal(reopened.t.daten().einstellungen.ort.region, "GB-ENG-LEEDS-LA");
      assert.equal(shown(reopened, "2027-02-08", "School").length, 0);
      settings(reopened); selectRegion(reopened, "GB-WLS-CARDIFF");
      assert.equal(shown(reopened, "2027-02-08", "School").length, 1);
      settings(reopened); selectRegion(reopened, "GB-WLS-SWANSEA"); retrieve(reopened, "GB", "GB-WLS-SWANSEA");
      assert.equal(shown(reopened, "2027-02-08", "School").length, 1, "Published shared Welsh dates also have a concrete Swansea selection");
      assert.deepEqual(sample("GB", "GB-WLS-SWANSEA").response.abrufbereiche, []);
    } finally { reopened.close(); }
  } finally { b.close(); }
});

for (const [country, region] of [["CA", "CA-ON-TDSB-ELEMENTARY"], ["CA", "CA-QC-CSSDM-YOUTH"],
  ["US", "US-NY-NYCPS-ELEMENTARY-PREK"], ["GB", "GB-WLS-CARDIFF"]])
  test(`${region}: forged annual coverage cannot erase separately imported school/public additions`, web => {
    const old = cached("private-school", country, region), other = cached("private-public", country, region, "public-holiday");
    const b = imported(web, country, region, true, [old, other]);
    try {
      const response = plain(sample(country, region).response);
      assert.deepEqual(response.abrufbereiche, []);
      response.abrufbereiche = ["school-holiday", "public-holiday"].map(art =>
        ({country, region, art, von: "2027-01-01", bis: "2027-12-31"}));
      retrieve(b, country, region, true, response);
      assert.ok(b.entries().some(row => row.id === old.id)); assert.ok(b.entries().some(row => row.id === other.id));
      const first = b.entries(); retrieve(b, country, region);
      assert.deepEqual(b.entries(), first, "Repeating a positive partial calendar neither deletes local dates nor creates duplicates");
      const reopened = boot(web, [], {}, b.save());
      try { assert.deepEqual(reopened.entries(), first); }
      finally { reopened.close(); }
    } finally { b.close(); }
  });

test("Country switch cancels an old school response and preserves saved unrelated cache", web => {
  const old = cached("saved-toronto", "CA", "CA-ON-TDSB-ELEMENTARY");
  const b = boot(web, [old], {land: "CA", region: "CA-ON-TDSB-ELEMENTARY", ferien: true});
  try {
    b.start(3); const before = b.entries();
    choose(b, "US", "US-IL-CPS-K12");
    b.reply(sample("CA", "CA-ON-TDSB-ELEMENTARY").response);
    assert.deepEqual(b.entries(), before, "Late response for the prior country cannot mutate the current calendar cache");
    retrieve(b, "US", "US-IL-CPS-K12");
    assert.ok(b.entries().some(row => row.id === old.id));
    const reopened = boot(web, [], {}, b.save());
    try {
      assert.equal(reopened.t.daten().einstellungen.ort.land, "US");
      assert.equal(reopened.t.daten().einstellungen.ort.region, "US-IL-CPS-K12");
      assert.ok(reopened.entries().some(row => row.id === old.id));
    } finally { reopened.close(); }
  } finally { b.close(); }
});

(async () => {
  const results = [], filter = process.env.MAGNOLIE_HOLIDAY_TEST_FILTER ? new RegExp(process.env.MAGNOLIE_HOLIDAY_TEST_FILTER) : null;
  try {
    for (const web of webRoots) for (const item of cases.filter(value => !filter || filter.test(value.name))) {
      try { await item.fn(web); results.push({web, name: item.name, ok: true}); }
      catch (error) { results.push({web, name: item.name, ok: false, error: error.stack}); console.error(`FAIL ${web}: ${item.name}\n${error.stack}`); }
      finally { await new Promise(resolve => setImmediate(resolve)); if (global.gc) global.gc(); }
    }
    const files = webRoots.flatMap(web => [web + "/anwendung.js", web + "/index.html"]);
    files.push("magnolie-organizer-windows/tests/holiday-regional-schools.js", "magnolie-organizer-windows/tests/holiday-cache.js",
      "magnolie-organizer-windows/tests/holiday-semantics.js", "contracts/holiday-official-catalog.json");
    const report = {ok: results.length > 0 && results.every(item => item.ok), passed: results.filter(item => item.ok).length,
      total: results.length, filter: filter?.source || null, actualPythonReplies: actual.cases.length,
      rejectedAlternativeUnions: actual.rejectedUnions, liveHttpRequests: 0,
      sourceSHA256: Object.fromEntries(files.map(file => [file, createHash("sha256").update(fs.readFileSync(path.join(root, file))).digest("hex")])),
      nativeSourceBindings: actual.sourceBindings, results,
      scope: "Actual Python adapter and both complete desktop scripts with settings/callback/cache/SaveACK/reopen, calendar/planner and time-export payloads in JSDOM. No installed/native GUI execution or live HTTP claim."};
    if (process.env.MAGNOLIE_HOLIDAY_REPORT) fs.writeFileSync(process.env.MAGNOLIE_HOLIDAY_REPORT, JSON.stringify(report, null, 2) + "\n");
    console.log(JSON.stringify({ok: report.ok, passed: report.passed, total: report.total, actualPythonReplies: report.actualPythonReplies}));
    if (!report.ok) process.exitCode = 1;
  } finally { fs.rmSync(scratch, {recursive: true, force: true}); }
})().catch(error => { console.error(error.stack || error); process.exitCode = 1; });
