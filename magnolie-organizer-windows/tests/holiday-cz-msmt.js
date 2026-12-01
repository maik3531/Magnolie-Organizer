"use strict";
// Refs #860: actual desktop selection/import/cache/save paths, official dated
// MŠMT facts, and synthetic public-provider replies. No live network required.
const fs = require("node:fs"), path = require("node:path"), Module = require("node:module");
const assert = require("node:assert/strict"), { createHash } = require("node:crypto");
const root = path.resolve(process.argv[2] || path.join(__dirname, "../.."));
const harnessPath = path.join(root, "magnolie-organizer-windows/tests/holiday-cache.js");
const harnessSource = fs.readFileSync(harnessPath, "utf8"), split = "const cases = [];";
assert.equal(harnessSource.split(split).length, 2);
const harness = new Module(harnessPath, module);
harness.filename = harnessPath; harness.paths = Module._nodeModulePaths(path.dirname(harnessPath));
harness._compile(harnessSource.split(split)[0] + "\nmodule.exports = {boot, entry, scope};", harnessPath);
const { boot, entry, scope } = harness.exports;
const routing = JSON.parse(fs.readFileSync(path.join(root, "contracts/holiday-source-routing.json"), "utf8"));
const sourceId = "cz-msmt-general", source = routing.sources[sourceId];
assert.equal(source.status, "verified");
const first = "CZ-PR-1-5", second = "CZ-PR-6-10", district = "CZ-ST-BN";
assert.equal(source.regions.length, 78);
assert.ok(source.regions.includes(district));
assert.deepEqual(routing.publicRegionAliases.CZ, { [first]: "CZ-PR", [second]: "CZ-PR" });
const plain = value => JSON.parse(JSON.stringify(value));
const schoolRows = (region, year) => source.calendar.entries.filter(row =>
  row.regions.includes(region) && row.von <= `${year}-12-31` && row.bis >= `${year}-01-01`).map(row =>
  entry("msmt-" + row.sourceRecordId, { ...row, region, regions: [region], nationwide: false,
    sourceId, sourceRevision: source.revision, sourceScope: source.scope }));
const receipt = (region, year, values = {}) => ({ country: "CZ", region, art: "school-holiday", year,
  sourceId, sourceRevision: source.revision, scope: source.scope, status: "verified", ...values });
const publicRow = (region = "", name = "Independent public day") => entry("public", { country: "CZ", art: "public-holiday",
  region, regions: region ? [region] : [], nationwide: !region, name, von: "2027-10-28", bis: "2027-10-28",
  providerType: "Public", temporalScope: "FullDay", comment: "Synthetic public-provider fixture" });
const legacy = (region = "CZ-PR") => entry("old-ambiguous", { country: "CZ", region, regions: [region], nationwide: false,
  name: "Unassigned old Prague break", von: "2027-02-22", bis: "2027-02-28" });
const open = b => { b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-ort").click(); };
const names = (b, iso) => plain(b.t.feiertageAm(iso, true)).map(row => row.name);
const selectedRegions = b => [...b.w.document.querySelector("#ort-region").options].map(row => row.value).filter(Boolean);
const status = b => b.w.document.querySelector("#ort-stand").textContent;
const cases = [], test = (name, body) => cases.push({ name, body });

test("Czech selection offers exactly 78 own districts offline and survives language/country changes", web => {
  const b = boot(web, [], { land: "CZ", region: first });
  try {
    open(b);
    assert.deepEqual(selectedRegions(b).sort(), source.regions.slice().sort());
    assert.equal(b.w.document.querySelector("#ort-region").value, first);
    assert.equal(b.w.document.querySelector("#ort-alle-regionen"), null);
    assert.match(b.w.document.querySelector("#ort-quelle").textContent, /Praha 11/);
    assert.doesNotMatch(b.w.document.querySelector("#ort-quelle").textContent, /Praha 22/);
    b.w.MagnolieI18n.setLocale("de"); open(b);
    assert.equal(b.w.document.querySelector("#ort-region").value, first);
    const countries = b.w.document.querySelector("#ort-land");
    countries.value = "DE"; countries.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    assert.ok(selectedRegions(b).includes("DE-SN"));
    assert.ok(selectedRegions(b).every(code => code.startsWith("DE-")));
    countries.value = "CZ"; countries.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    assert.deepEqual(selectedRegions(b).sort(), source.regions.slice().sort());
    const choice = b.w.document.querySelector("#ort-region");
    choice.value = second; choice.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    assert.match(b.w.document.querySelector("#ort-quelle").textContent, /Praha 22/);
    const reopened = boot(web, [], {}, b.save());
    try { open(reopened); assert.equal(reopened.w.document.querySelector("#ort-region").value, second);
      assert.equal(reopened.start(2).region, second); } finally { reopened.close(); }
  } finally { b.close(); }
});

for (const [region, start, other] of [[first, "2027-02-22", "2027-03-01"], [second, "2027-03-01", "2027-02-22"],
  [district, "2027-02-15", "2027-02-22"]]) test(`${region}: only the published district spring period is imported`, web => {
  const b = boot(web, [], { land: "CZ", region });
  try {
    const request = b.start(2); assert.equal(request.region, region);
    const rows = schoolRows(region, 2027);
    b.reply({ jahre: request.jahre, feiertage: [...rows, publicRow()], quellen: [receipt(region, 2026), receipt(region, 2027)],
      abrufbereiche: [scope(region, "public-holiday", 2027, "CZ"), scope(region, "school-holiday", 2027, "CZ")] });
    assert.equal(b.entries().filter(row => row.art === "school-holiday").length, rows.length);
    assert.equal(names(b, start).length, 1);
    assert.deepEqual(names(b, other), []);
    assert.equal(names(b, "2027-10-28").length, 1, "Statutory day is separate from the two autumn school dates");
    assert.equal(names(b, "2027-10-27").length, 1);
    assert.equal(names(b, "2027-10-29").length, 1);
    assert.match(status(b), /School holiday coverage could not be confirmed/);
    const reopened = boot(web, [], {}, b.save());
    try { assert.deepEqual(reopened.entries(), b.entries()); assert.deepEqual(names(reopened, start), names(b, start)); }
    finally { reopened.close(); }
  } finally { b.close(); }
});

for (const region of [first, second]) test(`${region}: public administrative alias never revives ambiguous school cache`, web => {
  const old = legacy(), publicPrague = publicRow("CZ-PR");
  const b = boot(web, [old, publicPrague], { land: "CZ", region });
  try {
    assert.ok(!names(b, "2027-02-22").includes(old.name));
    assert.ok(names(b, "2027-10-28").some(name => name.includes(publicPrague.name)));
    const projection = plain(b.t.zeitKalenderProjektion());
    assert.deepEqual(projection.regions, [region]);
    assert.ok(projection.holidays[0].regions.includes(region), "Exact native export scope is materialized only for public rows");
    b.start(2);
    b.reply({ jahre: [2026, 2027], feiertage: [legacy(), publicPrague, ...schoolRows(region, 2027)],
      quellen: [receipt(region, 2026), receipt(region, 2027)], abrufbereiche: [scope(region, "school-holiday", 2027, "CZ")] });
    assert.ok(b.entries().some(row => row.id === old.id), "Ambiguous stored data is retained");
    assert.ok(!names(b, "2027-02-22").includes(old.name));
    const reopened = boot(web, [], {}, b.save());
    try { assert.ok(reopened.entries().some(row => row.id === old.id));
      assert.ok(!names(reopened, "2027-02-22").includes(old.name));
      assert.ok(names(reopened, "2027-10-28").some(name => name.includes(publicPrague.name))); } finally { reopened.close(); }
  } finally { b.close(); }
});

test("Administrative Prague public response imports under a school selection and keeps public coverage separate", web => {
  const b = boot(web, [], { land: "CZ", region: first });
  try { b.start(2); b.reply({ jahre: [2026, 2027], feiertage: [publicRow("CZ-PR")],
    abrufbereiche: [scope(first, "public-holiday", 2027, "CZ")], quellen: [receipt(first, 2027, { status: "unavailable" })] });
    assert.equal(b.entries().length, 1); assert.equal(names(b, "2027-10-28").length, 1);
    assert.match(status(b), /Public holiday coverage could not be confirmed for 2026\./);
    assert.match(status(b), /School holiday coverage could not be confirmed for 2026, 2027\./);
  } finally { b.close(); }
});

for (const bad of ["wrong-group", "wrong-receipt", "missing-receipt", "unknown-source"]) test(`${bad}: managed Czech school rows require current exact proof`, web => {
  const b = boot(web, [legacy()], { land: "CZ", region: first });
  try {
    let rows = schoolRows(bad === "wrong-group" ? second : first, 2027);
    if (bad === "unknown-source") rows = rows.map(row => ({ ...row, sourceId: "unreviewed-cz" }));
    b.start(2); b.reply({ jahre: [2026, 2027], feiertage: [...rows, publicRow()],
      quellen: bad === "missing-receipt" ? [] : [receipt(bad === "wrong-receipt" ? second : first, 2027)] });
    assert.deepEqual(b.entries().filter(row => row.art === "school-holiday").map(row => row.id), ["old-ambiguous"]);
    assert.equal(names(b, "2027-10-28").length, 1);
  } finally { b.close(); }
});

test("Country-only query preserves cached facts but cannot import any regional managed school period", web => {
  const b = boot(web, [legacy()], { land: "CZ", region: "" });
  try { b.start(2); b.reply({ jahre: [2026, 2027], feiertage: [...schoolRows(first, 2027), publicRow()],
    quellen: [receipt(first, 2027)], abrufbereiche: [scope("", "school-holiday", 2027, "CZ")] });
    assert.deepEqual(b.entries().filter(row => row.art === "school-holiday").map(row => row.id), ["old-ambiguous"]);
    assert.deepEqual(names(b, "2027-02-22"), []);
    assert.equal(names(b, "2027-10-28").length, 1);
  } finally { b.close(); }
});

test("2028 summer retains its published September end and Christmas keeps one stable cross-year record", web => {
  const b = boot(web, [], { land: "CZ", region: first });
  try {
    const rows = [...schoolRows(first, 2026), ...schoolRows(first, 2027), ...schoolRows(first, 2028)];
    const unique = [...new Map(rows.map(row => [row.sourceRecordId, row])).values()];
    b.start(3); b.reply({ jahre: [2026, 2027, 2028], feiertage: unique,
      quellen: [2026, 2027, 2028].map(year => receipt(first, year)), abrufbereiche: [] });
    assert.equal(b.entries().length, unique.length);
    assert.equal(names(b, "2028-09-03").length, 1);
    assert.deepEqual(names(b, "2028-09-04"), []);
    assert.equal(names(b, "2026-12-23").length, 1); assert.equal(names(b, "2027-01-03").length, 1);
    b.start(3); b.reply({ jahre: [2026, 2027, 2028], feiertage: unique,
      quellen: [2026, 2027, 2028].map(year => receipt(first, year)), abrufbereiche: [] });
    assert.equal(b.entries().length, unique.length);
  } finally { b.close(); }
});

test("Negative source receipts survive reopening without replacing independently verified MŠMT facts", web => {
  const b = boot(web, [legacy()], { land: "CZ", region: first });
  const unavailable = receipt(first, 2026, { sourceId: "", sourceRevision: "", scope: "", status: "unavailable" });
  const failed = receipt(first, 2027, { art: "public-holiday", sourceId: "openholidays", sourceRevision: "", scope: "", status: "failed" });
  try { b.start(2); b.reply({ jahre: [2026, 2027], feiertage: schoolRows(first, 2027),
    quellen: [receipt(first, 2027), unavailable, failed, { ...unavailable, region: second }, { ...failed, year: 2028 }],
    abrufbereiche: [] });
    assert.equal(names(b, "2027-02-22").length, 1); assert.ok(b.entries().some(row => row.id === "old-ambiguous"));
    assert.match(status(b), /Public holiday coverage could not be confirmed/);
    assert.match(status(b), /School holiday coverage could not be confirmed/);
    const saved = b.save();
    assert.deepEqual(saved.einstellungen.ort.abrufNachweis.quellen, [receipt(first, 2027), unavailable, failed]);
    const reopened = boot(web, [], {}, saved);
    try {
      open(reopened);
      assert.match(status(reopened), /Source: Unknown source · Unavailable \(2026\)/);
      assert.match(status(reopened), /Source: OpenHolidays · Unavailable \(2027\)/);
      assert.deepEqual(reopened.entries(), b.entries());
      assert.deepEqual(reopened.save().einstellungen.ort.abrufNachweis, saved.einstellungen.ort.abrufNachweis);
    } finally { reopened.close(); }
  } finally { b.close(); }
});

(async () => {
  const results = [];
  for (const web of ["magnolie-organizer/web", "magnolie-organizer-windows/app/web"]) for (const item of cases) {
    try { await item.body(web); results.push({ web, name: item.name, passed: true }); }
    catch (error) { results.push({ web, name: item.name, passed: false, error: error.stack }); console.error(`${web}: ${item.name}\n${error.stack}`); }
    finally { await new Promise(resolve => setImmediate(resolve)); if (global.gc) global.gc(); }
  }
  const report = { at: new Date().toISOString(), source_sha256: Object.fromEntries([
    "contracts/holiday-source-routing.json", "magnolie-organizer/web/anwendung.js", "magnolie-organizer-windows/app/web/anwendung.js", "magnolie-organizer-windows/tests/holiday-cz-msmt.js"].map(file =>
    [file, createHash("sha256").update(fs.readFileSync(path.join(root, file))).digest("hex")])),
    passed: results.filter(row => row.passed).length, total: results.length, results };
  if (process.env.MAGNOLIE_HOLIDAY_REPORT) fs.writeFileSync(process.env.MAGNOLIE_HOLIDAY_REPORT, JSON.stringify(report, null, 2) + "\n");
  console.log(`Czech MŠMT desktop contract: ${report.passed}/${report.total} checks passed.`);
  if (report.passed !== report.total) process.exitCode = 1;
})().catch(error => { console.error(error); process.exitCode = 1; });
