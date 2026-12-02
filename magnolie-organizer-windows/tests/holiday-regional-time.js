"use strict";
// Refs #860. A regional parent holiday must reach exact-scope native ODS
// exporters when its explicitly related child is selected. No source row is
// widened or mutated. Reuse the complete desktop and actual Python ODS hosts.
const fs = require("node:fs"), path = require("node:path"), os = require("node:os"), Module = require("node:module");
const assert = require("node:assert/strict"), {createHash} = require("node:crypto"), {execFileSync} = require("node:child_process");
const root = path.resolve(__dirname, "../.."), harnessFile = path.join(__dirname, "desktop-state-regressions.js");
const source = fs.readFileSync(harnessFile, "utf8"), boundary = "async function run(web)";
assert.equal(source.split(boundary).length, 2);
const harness = new Module(harnessFile, module); harness.filename = harnessFile; harness.paths = Module._nodeModulePaths(__dirname);
harness._compile(source.split(boundary)[0] + "\nmodule.exports = {boot};", harnessFile);
const {boot} = harness.exports, plain = value => JSON.parse(JSON.stringify(value));
const python = process.env.MAGNOLIE_PYTHON || process.env.PYTHON || "python3";
const scratch = fs.mkdtempSync(path.join(os.tmpdir(), "holiday-regional-time-860-"));
let actual;
try {
  const file = path.join(scratch, "provider-responses.json");
  execFileSync(python, ["-B", path.join(root, "magnolie-organizer/pruefungen/test_holiday_provider_regions.py"), "--emit-responses", file],
    {cwd: root, encoding: "utf8", maxBuffer: 8 * 1024 * 1024});
  actual = JSON.parse(fs.readFileSync(file, "utf8"));
} finally { fs.rmSync(scratch, {recursive: true, force: true}); }
const capturedRows = scope => actual.cases.find(c => c.query.region === scope).response.feiertage;
// These independent expectations come from the captured Public/School records,
// not from the generated parent registry or the result being tested.
const vectors = [
  {id: "Catalonia to Barcelona", country: "ES", selected: "ES-CT-BA", capture: "ES-CT", date: "2026-04-06", name: "Easter Monday", holiday: true, sourceScope: "ES-CT"},
  {id: "Catalonia exact parent", country: "ES", selected: "ES-CT", capture: "ES-CT", date: "2026-04-06", name: "Easter Monday", holiday: true, sourceScope: "ES-CT"},
  {id: "Catalonia does not become Madrid", country: "ES", selected: "ES-MD-MD", capture: "ES-CT", date: "2026-04-06", name: "Easter Monday", holiday: false},
  {id: "Empty Spain is no regional entitlement", country: "ES", selected: "", capture: "ES-CT", date: "2026-04-06", name: "Easter Monday", holiday: false},
  {id: "Florence local feast stays in Florence", country: "IT", selected: "IT-TO-FI", capture: "IT-TO-FI", date: "2026-06-24", holiday: true, sourceScope: "IT-TO-FI"},
  {id: "Florence does not become all Tuscany", country: "IT", selected: "IT-TO", capture: "IT-TO-FI", date: "2026-06-24", holiday: false},
  {id: "Florence does not become Siena", country: "IT", selected: "IT-TO-SI", capture: "IT-TO-FI", date: "2026-06-24", holiday: false},
  {id: "Slovenian parent school break does not become a public holiday", country: "SI", selected: "SI-VR-SA-LU", capture: "SI-VR-SA-LU", date: "2026-02-27", holiday: false, school: true},
];
// Guard fixtures for two-level ancestry. They are deliberately synthetic and
// are not claimed to be authority-published holidays.
const canary = {id: "synthetic-ancestry-guard", country: "ES", region: "ES-CN", regions: ["ES-CN"], nationwide: false,
  von: "2026-07-02", bis: "2026-07-02", name: "Synthetic two-level ancestry guard", art: "public-holiday", providerType: "Public", temporalScope: "FullDay"};
vectors.push(
  {id: "Explicit two-level Canary parent applies to El Hierro", country: "ES", selected: "ES-CN-SC-EH", rows: [canary], date: "2026-07-02", name: canary.name, holiday: true, sourceScope: "ES-CN"},
  {id: "Canary parent does not apply to Balearic sibling", country: "ES", selected: "ES-IB-PM", rows: [canary], date: "2026-07-02", name: canary.name, holiday: false}
);

function choose(b, country, region) {
  b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-ort").click();
  const land = b.w.document.querySelector("#ort-land"); land.value = country;
  land.dispatchEvent(new b.w.Event("change", {bubbles: true}));
  const area = b.w.document.querySelector("#ort-region");
  assert.ok(area && [...area.options].some(o => o.value === region));
  area.value = region; area.dispatchEvent(new b.w.Event("change", {bubbles: true}));
  assert.equal(b.t.daten().einstellungen.ort.region, region);
  b.t.schliesseEinstellungen();
}
async function visibleDay(b, date) {
  Object.assign(b.t.zustand().kalender, {jahr: Number(date.slice(0, 4)), monat: Number(date.slice(5, 7)) - 1, tag: date, ansicht: "week"});
  await b.t.wechsel("aufgaben"); await b.t.wechsel("kalender");
  const cell = b.w.document.querySelector(`.wo-tag[data-appearance-date="${date}"]`);
  assert.ok(cell); return cell;
}

function nativeOdsChecks(sheets) {
  // The real Linux native export routine is loaded through its existing test
  // loader and writes only an in-memory ODS archive. No product source is changed.
  const code = String.raw`
import io,json,pathlib,sys,zipfile,xml.etree.ElementTree as ET
root=pathlib.Path(sys.argv[1]);sys.path.insert(0,str(root/"magnolie-organizer/pruefungen"));sys.modules["gi"]=None
from modul_laden import quellmodul_laden
native=quellmodul_laden("holiday_regional_time_export",root/"magnolie-organizer/bin/magnolie-organizer")
ns={"table":"urn:oasis:names:tc:opendocument:xmlns:table:1.0","office":"urn:oasis:names:tc:opendocument:xmlns:office:1.0"}
results=[]
for case in json.load(sys.stdin):
    archive=zipfile.ZipFile(io.BytesIO(native.zeiterfassung_ods_bytes(case["sheet"])))
    xml=ET.fromstring(archive.read("content.xml"))
    cells=[c for c in xml.findall(".//table:table-cell",ns) if c.get("{"+ns["office"]+"}date-value")==case["date"]]
    assert cells,case["id"]+": actual ODS contains requested day"
    style=cells[0].get("{"+ns["table"]+"}style-name")
    expected="dateHoliday" if case["holiday"] else "date"
    text="".join(xml.itertext())
    result={"id":case["id"],"style":style,"expectedStyle":expected,"ok":style==expected}
    if case.get("name"):
        result["namePresent"]=case["name"] in text
        result["ok"]=result["ok"] and result["namePresent"]==case["holiday"]
    results.append(result)
print(json.dumps(results))
`;
  return JSON.parse(execFileSync(python, ["-B", "-c", code, root], {input: JSON.stringify(sheets), cwd: root, encoding: "utf8", maxBuffer: 2 * 1024 * 1024}));
}

(async () => {
  const roots = ["magnolie-organizer/web", "magnolie-organizer-windows/app/web"], results = [], sheets = [];
  for (const web of roots) for (const vector of vectors) {
    const b = await boot(path.join(root, web), {feiertage: vector.rows || capturedRows(vector.capture)});
    try {
      choose(b, vector.country, vector.selected);
      const original = plain(b.t.daten().feiertage);
      const cell = await visibleDay(b, vector.date);
      assert.equal(cell.classList.contains("feiertag"), vector.holiday, vector.id + ": actual calendar classification");
      if (vector.school) assert.ok(b.t.feiertageAm(vector.date, true).some(r => r.providerType === "School"));
      const payload = plain(b.t.zeitOdsNutzlast(Number(vector.date.slice(0, 4)), Number(vector.date.slice(5, 7)) - 1, "", [Number(vector.date.slice(8))]));
      const onDate = payload.sheet.calendar.holidays.filter(r => r.date === vector.date);
      assert.equal(onDate.length > 0, vector.holiday, vector.id + ": exact selected calendar projection");
      if (vector.holiday) {
        const row = onDate.find(r => r.regions.includes(vector.sourceScope));
        assert.ok(row, "Keep the source scope in the projected positive record");
        assert.ok(row.regions.includes(vector.selected), "Include only the independently justified selected child for exact-scope native consumers");
        const sourceRow = original.find(r => r.art === "public-holiday" && r.von <= vector.date && r.bis >= vector.date && r.regions.includes(vector.sourceScope));
        assert.ok(sourceRow);
        for (const region of sourceRow.regions) assert.ok(row.regions.includes(region), "Preserve every original source region");
      }
      const html = new b.w.DOMParser().parseFromString(b.t.zeitDruckSeite(payload.sheet), "text/html");
      assert.equal(html.querySelectorAll("tbody tr.holiday").length, vector.holiday ? 1 : 0, "The actual print projection agrees with the visible calendar");
      assert.deepEqual(plain(b.t.daten().feiertage), original, "Neither display nor export projection mutates the stored provider rows");
      sheets.push({id: web + ": " + vector.id, date: vector.date, holiday: vector.holiday, name: vector.name, sheet: payload.sheet});
      results.push({web, name: vector.id, ok: true});
    } catch (error) {
      results.push({web, name: vector.id, ok: false, error: error.stack}); console.error(`FAIL ${web}: ${vector.id}\n${error.stack}`);
    } finally { b.close(); if (global.gc) global.gc(); }
  }
  const native = nativeOdsChecks(sheets);
  for (const result of native) if (!result.ok) console.error("FAIL real Python ODS: " + JSON.stringify(result));
  const files = roots.flatMap(web => ["anwendung.js", "appearance.js", "normative-timezones.js"].map(file => web + "/" + file));
  files.push("magnolie-organizer-windows/tests/holiday-regional-time.js", "magnolie-organizer-windows/tests/desktop-state-regressions.js",
    "magnolie-organizer-windows/tests/TimeSheetExportTests.cs", "magnolie-organizer-windows/tests/CoreTests.csproj", "magnolie-organizer-windows/tests/Program.cs",
    "magnolie-organizer/pruefungen/test_holiday_provider_regions.py", "magnolie-organizer/pruefungen/test_holiday_fetch_coverage.py", "magnolie-organizer/pruefungen/modul_laden.py",
    "magnolie-organizer/bin/magnolie-organizer", "magnolie-organizer-windows/DocumentExportService.Time.cs", "contracts/holiday-provider-regions.json");
  const report = {ok: results.every(r => r.ok) && native.every(r => r.ok), desktopPassed: results.filter(r => r.ok).length, desktopTotal: results.length,
    realPythonOdsPassed: native.filter(r => r.ok).length, realPythonOdsTotal: native.length, results, native,
    sourceSHA256: Object.fromEntries(files.map(file => [file, createHash("sha256").update(fs.readFileSync(path.join(root, file))).digest("hex")])),
    scope: "Both complete desktop scripts and actual in-memory Python ODS exports; C# exporter inspected only, no native C# execution claimed"};
  // The existing C# TimeSheetExportTests host can consume exactly these tested
  // desktop projections; its native result is reported by that subsequent run.
  const sheetFile = process.env.MAGNOLIE_REGIONAL_TIME_SHEETS;
  if (sheetFile && report.ok) {
    assert.equal(sheets.length, 20, "Export the complete two-desktop matrix, never a partial successful subset");
    fs.writeFileSync(sheetFile, JSON.stringify({schemaVersion: 1, sourceSHA256: report.sourceSHA256, cases: sheets}, null, 2) + "\n");
  }
  if (process.env.MAGNOLIE_HOLIDAY_REPORT) fs.writeFileSync(process.env.MAGNOLIE_HOLIDAY_REPORT, JSON.stringify(report, null, 2) + "\n");
  console.log(JSON.stringify({...report, sourceSHA256: undefined, results: undefined, native: undefined}));
  if (!report.ok) process.exitCode = 1;
})().catch(error => { console.error(error.stack || error); process.exitCode = 1; });
