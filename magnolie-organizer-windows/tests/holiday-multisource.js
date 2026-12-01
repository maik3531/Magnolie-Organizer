"use strict";
// Refs #860: use the real desktop request/import/save/reopen path. Source and
// revision metadata come from the generated product contract; dates are fixtures.
// node --expose-gc tests/holiday-multisource.js [repository-root]
const fs = require("node:fs"), path = require("node:path"), Module = require("node:module");
const assert = require("node:assert/strict"), { createHash } = require("node:crypto");
const root = path.resolve(process.argv[2] || path.join(__dirname, "../.."));
const harnessPath = path.join(root, "magnolie-organizer-windows/tests/holiday-cache.js");
const harnessSource = fs.readFileSync(harnessPath, "utf8"), split = "const cases = [];";
assert.equal(harnessSource.split(split).length, 2);
const harness = new Module(harnessPath, module);
harness.filename = harnessPath;
harness.paths = Module._nodeModulePaths(path.dirname(harnessPath));
harness._compile(harnessSource.split(split)[0] + "\nmodule.exports = {boot, entry, scope, evidence};", harnessPath);
const { boot, entry, scope, evidence } = harness.exports;
const routing = JSON.parse(fs.readFileSync(path.join(root, "contracts/holiday-source-routing.json"), "utf8"));
const sourceId = routing.policies.find(rule => rule.country === "PL" && rule.art === "school-holiday").sources[0];
const source = routing.sources[sourceId], [region, otherRegion] = source.regions;
assert.equal(source.status, "verified");
assert.equal(source.requiresRegion, true);
assert.match(source.revision, /^[a-f0-9]{64}$/);
assert.ok(source.years.includes(2026));
const oldRevision = source.revision === "a".repeat(64) ? "b".repeat(64) : "a".repeat(64);
const options = { land: "PL", region };
const school = (id, values = {}) => entry(id, { country: "PL", region, regions: [region], nationwide: false,
  name: "Published source fixture", sourceId, sourceRevision: source.revision, sourceRecordId: "fixture-school-2026",
  sourceScope: source.scope, providerType: "School", temporalScope: "FullDay", comment: "Fixture for source identity", ...values });
const legacy = (id, values = {}) => entry(id, { country: "PL", region, regions: [region], nationwide: false, ...values });
const publicRow = (id = "fresh-public", values = {}) => entry(id, { country: "PL", region: "", regions: [], nationwide: true,
  art: "public-holiday", name: "Public provider fixture", von: "2026-05-01", bis: "2026-05-01", ...values });
const proof = (values = {}) => ({ country: "PL", region, art: "school-holiday", year: 2026, sourceId,
  sourceRevision: source.revision, status: "verified", scope: source.scope, ...values });
const reply = (rows, values = {}) => ({ jahre: [2026], feiertage: rows, abrufbereiche: [], quellen: [proof()], ...values });
const find = (b, id) => b.entries().find(row => row.id === id);
const status = b => b.w.document.querySelector("#ort-stand").textContent;
const openSettings = b => { b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-ort").click(); };
const plain = value => JSON.parse(JSON.stringify(value));
const cases = [], test = (name, body) => cases.push({ name, body });

test("Country selection offers only its own regions and keeps the saved Polish choice offline", web => {
  const b = boot(web, [], options);
  try {
    openSettings(b);
    const countries = b.w.document.querySelector("#ort-land");
    assert.equal([...countries.options].filter(item => item.value === "PL").length, 1, "Mixed source routing has one country entry");
    const selectedRegions = () => [...b.w.document.querySelector("#ort-region").options].map(item => item.value).filter(Boolean);
    assert.deepEqual(selectedRegions().sort(), source.regions.slice().sort());
    assert.equal(b.w.document.querySelector("#ort-region").value, region);
    assert.equal(b.w.document.querySelector("#ort-alle-regionen"), null, "Mutually exclusive school regions are not mixed");
    countries.value = "DE"; countries.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    assert.ok(selectedRegions().includes("DE-SN"));
    assert.ok(selectedRegions().every(code => code.startsWith("DE-")));
    countries.value = "PL"; countries.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    assert.deepEqual(selectedRegions().sort(), source.regions.slice().sort());
    const regionChoice = b.w.document.querySelector("#ort-region");
    regionChoice.value = otherRegion; regionChoice.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    const reopened = boot(web, [], {}, b.save());
    try {
      openSettings(reopened);
      assert.equal(reopened.w.document.querySelector("#ort-region").value, otherRegion);
      assert.equal(reopened.start().region, otherRegion, "No remote region discovery is needed");
    } finally { reopened.close(); }
  } finally { b.close(); }
});

test("Mixed provider response updates a stable school record and online public holidays independently", web => {
  const b = boot(web, [school("stable", { sourceRevision: oldRevision, name: "Earlier title", von: "2026-10-10", bis: "2026-10-20" }),
    legacy("manual"), publicRow("cached-public", { name: "Outdated public fixture", nationwide: false, region, regions: [region] })], options);
  try {
    b.start();
    const changed = school("native-id", { name: "Corrected source title", von: "2026-10-14", bis: "2026-10-28" });
    b.reply(reply([changed, publicRow()], { abrufbereiche: [scope(region, "public-holiday", 2026, "PL")] }));
    assert.equal(b.entries().length, 3);
    assert.equal(find(b, "stable").name, changed.name);
    assert.equal(find(b, "stable").von, changed.von);
    assert.equal(find(b, "stable").bis, changed.bis);
    assert.equal(find(b, "stable").sourceRevision, source.revision);
    assert.ok(find(b, "manual"), "A quellenlos manual/legacy row has no managed replacement identity");
    assert.equal(find(b, "cached-public"), undefined);
    assert.equal(b.entries().filter(row => row.art === "public-holiday").length, 1);
    assert.match(status(b), /School holiday coverage could not be confirmed for 2026/);
    assert.match(status(b), /Unknown source: 1/);
    const sourceText = b.w.document.querySelector("#ort-quelle").textContent;
    assert.ok(sourceText.includes(source.name || sourceId));
    assert.ok(sourceText.includes(source.reviewedOn));
    const calendar = plain(b.t.zeitKalenderProjektion());
    assert.equal(calendar.holidays.length, 1, "School source data never creates a public-holiday time deduction");
    const saved = b.save();
    assert.equal(saved.feiertage.find(row => row.id === "stable").sourceRecordId, changed.sourceRecordId);
    assert.deepEqual(saved.einstellungen.ort.abrufNachweis.quellen, [proof()]);
    const reopened = boot(web, [], {}, saved);
    try {
      openSettings(reopened);
      assert.deepEqual(reopened.entries(), b.entries(), "All provenance fields survive book save/reopen");
      assert.match(status(reopened), /Unknown source: 1/);
      assert.match(status(reopened), /School holiday coverage could not be confirmed for 2026/);
    } finally { reopened.close(); }
  } finally { b.close(); }
});

test("An old source revision survives reopening and is updated by its stable identity", web => {
  const b = boot(web, [school("stable", { sourceRevision: oldRevision, name: "Old edition" })], options);
  let saved;
  try { saved = b.save(); assert.equal(saved.feiertage[0].sourceRevision, oldRevision); } finally { b.close(); }
  const reopened = boot(web, [], {}, saved);
  try {
    assert.equal(reopened.entries()[0].sourceRevision, oldRevision);
    reopened.start(); reopened.reply(reply([school("fresh", { name: "New edition", von: "2026-10-15" })]));
    assert.equal(reopened.entries().length, 1);
    assert.equal(reopened.entries()[0].id, "stable");
    assert.equal(reopened.entries()[0].sourceRevision, source.revision);
    assert.equal(reopened.entries()[0].von, "2026-10-15");
  } finally { reopened.close(); }
});

for (const state of ["failed", "unavailable"]) test(`${state} school source preserves its cache while the public provider succeeds`, web => {
  const b = boot(web, [school("cached", { sourceRevision: oldRevision }), publicRow("old-public", { nationwide: false, region, regions: [region] })], options);
  try {
    const before = find(b, "cached");
    b.start(); b.reply(reply([school("must-not-import", { name: "Unverified changed date", von: "2026-10-20" }), publicRow()], {
      quellen: [proof({ status: state })], abrufbereiche: [scope(region, "public-holiday", 2026, "PL")] }));
    assert.deepEqual(find(b, "cached"), before);
    assert.equal(b.entries().length, 2);
    assert.equal(find(b, "old-public"), undefined);
    assert.match(status(b), /Unavailable \(2026\)/);
    const reopened = boot(web, [], {}, b.save());
    try { openSettings(reopened); assert.deepEqual(reopened.entries(), b.entries()); assert.match(status(reopened), /Unavailable \(2026\)/); }
    finally { reopened.close(); }
  } finally { b.close(); }
});

const invalid = [
  ["missing source receipt", row => row, () => []],
  ["wrong source receipt revision", row => row, () => [proof({ sourceRevision: oldRevision })]],
  ["wrong receipt country", row => row, () => [proof({ country: "DE" })]],
  ["wrong receipt region", row => row, () => [proof({ region: otherRegion })]],
  ["wrong receipt year", row => row, () => [proof({ year: 2027 })]],
  ["wrong receipt school type", row => row, () => [proof({ scope: "other-school-type" })]],
  ["wrong receipt data kind", row => row, () => [proof({ art: "public-holiday" })]],
  ["conflicting source receipts", row => row, () => [proof(), proof({ status: "failed" })]],
  ["unknown source", row => ({ ...row, sourceId: "unknown-source" })],
  ["noncurrent source revision", row => ({ ...row, sourceRevision: oldRevision })],
  ["malformed source revision", row => ({ ...row, sourceRevision: "A".repeat(64) })],
  ["wrong source record scope", row => ({ ...row, sourceScope: "other-school-type" })],
  ["unqualified source record", row => ({ ...row, sourceRecordId: undefined })],
  ["oversized stable source ID", row => ({ ...row, sourceRecordId: "x".repeat(129) })],
  ["invalid stable source ID character", row => ({ ...row, sourceRecordId: "source/record" })],
  ["foreign school record", row => ({ ...row, country: "DE", region: "DE-SN", regions: ["DE-SN"] })],
  ["unrequested school region", row => ({ ...row, region: otherRegion, regions: [otherRegion] })],
  ["overbroad multi-region response", row => ({ ...row, region: `${region},${otherRegion}`, regions: [region, otherRegion] })],
  ["contradictory geographic fields", row => ({ ...row, region: otherRegion })],
  ["invalid region shape", row => ({ ...row, region: 1 })],
  ["nationwide bypass of a region requirement", row => ({ ...row, nationwide: true, region: "", regions: [] })]
];
for (const [name, mutate, receipts = () => [proof()]] of invalid) test(name, web => {
  const b = boot(web, [school("cached", { sourceRevision: oldRevision })], options);
  try {
    const before = find(b, "cached");
    b.start(); b.reply(reply([mutate(school("must-not-import", { name: "Untrusted replacement" })), publicRow()], { quellen: receipts() }));
    assert.deepEqual(find(b, "cached"), before);
    assert.equal(b.entries().filter(row => row.art === "school-holiday").length, 1);
    assert.equal(b.entries().filter(row => row.art === "public-holiday").length, 1, "Independent public data still imports");
  } finally { b.close(); }
});

test("Stable source record IDs permit the full 128-character contract bound", web => {
  const b = boot(web, [], options);
  try {
    b.start(); b.reply(reply([school("source", { sourceRecordId: "x".repeat(128) })]));
    assert.equal(b.entries().length, 1);
    assert.equal(b.entries()[0].sourceRecordId.length, 128);
  } finally { b.close(); }
});

test("A partial source update splits old multi-region rows without changing the other region", web => {
  const b = boot(web, [school("aggregate", { sourceRevision: oldRevision, name: "Earlier school dates (A, B)",
    region: `${region},${otherRegion}`, regions: [region, otherRegion], regionName: "A, B", von: "2026-10-10", bis: "2026-10-20" })], options);
  try {
    const original = b.t.daten().feiertage[0], unchanged = JSON.stringify(original);
    const changed = school("fresh", { name: "Corrected school dates", von: "2026-10-15", bis: "2026-10-25" });
    b.start(); b.reply(reply([changed]));
    assert.equal(JSON.stringify(original), unchanged, "Cache aggregate objects are not mutated in place");
    assert.equal(b.entries().length, 2);
    const old = find(b, "aggregate"), current = b.entries().find(row => row.id !== "aggregate");
    assert.deepEqual(old.regions, [otherRegion]);
    assert.equal(old.region, otherRegion);
    assert.equal(old.sourceRevision, oldRevision);
    assert.equal(old.von, "2026-10-10");
    assert.equal(old.bis, "2026-10-20");
    assert.deepEqual(current.regions, [region]);
    assert.equal(current.sourceRevision, source.revision);
    assert.equal(current.von, changed.von);
    const once = b.entries();
    b.start(); b.reply(reply([changed]));
    assert.deepEqual(b.entries(), once, "Repeated verified imports do not accumulate duplicates or reassign IDs");
  } finally { b.close(); }
});

test("Matching dates, names or record IDs never conflate foreign providers, school types or manual data", web => {
  const untouched = [school("other-provider", { sourceId: "other-provider" }), school("other-scope", { sourceScope: "special-school" }),
    school("other-region", { region: otherRegion, regions: [otherRegion] }), school("other-kind", { art: "public-holiday" }),
    school("other-country", { country: "DE", region: "DE-SN", regions: ["DE-SN"] }),
    legacy("manual-identical", { name: "Published source fixture", providerType: "School", temporalScope: "FullDay", comment: "Fixture for source identity" })];
  const b = boot(web, untouched, options);
  try {
    const before = b.entries();
    b.start(); b.reply(reply([school("fresh")]));
    assert.equal(b.entries().length, before.length + 1);
    for (const item of before) assert.deepEqual(find(b, item.id), item);
    assert.equal(b.entries().filter(row => row.sourceId === sourceId && row.sourceScope === source.scope && row.art === "school-holiday" && row.country === "PL" && row.region === region).length, 1);
  } finally { b.close(); }
});

test("Different stable source record IDs are retained even when display facts are identical", web => {
  const b = boot(web, [], options);
  try {
    b.start(); b.reply(reply([school("one", { sourceRecordId: "fixture-one" }), school("two", { sourceRecordId: "fixture-two" })]));
    assert.equal(b.entries().length, 2);
    assert.deepEqual(b.entries().map(row => row.sourceRecordId).sort(), ["fixture-one", "fixture-two"]);
  } finally { b.close(); }
});

test("Forged full-year school coverage cannot delete legacy or absent managed records", web => {
  const b = boot(web, [legacy("legacy"), school("not-in-reply", { sourceRecordId: "another-published-period", sourceRevision: oldRevision })], options);
  try {
    const before = b.entries();
    const edges = ["01-01", "12-31"].map(day => school(`edge-${day}`, { sourceRecordId: `edge-${day}`, von: `2026-${day}`, bis: `2026-${day}` }));
    b.start(); b.reply(reply(edges, { abrufbereiche: [scope(region, "school-holiday", 2026, "PL")] }));
    for (const row of before) assert.deepEqual(find(b, row.id), row);
    assert.equal(b.entries().length, 4);
    assert.match(status(b), /School holiday coverage could not be confirmed for 2026/);
    assert.deepEqual(b.save().einstellungen.ort.abrufNachweis.offeneJahre, [2026]);
  } finally { b.close(); }
});

test("School opt-out blocks managed school records while public holidays remain usable", web => {
  const b = boot(web, [school("cached")], { ...options, ferien: false });
  try {
    const before = find(b, "cached");
    assert.equal(b.start().ferien, false);
    b.reply(reply([school("incoming", { name: "Must not update" }), publicRow()]));
    assert.deepEqual(find(b, "cached"), before);
    assert.equal(b.entries().length, 2);
  } finally { b.close(); }
});

test("Country-only selection cannot import a region-bound school source", web => {
  const b = boot(web, [], { land: "PL", region: "" });
  try {
    b.start(); b.reply(reply([school("incoming"), publicRow()], { quellen: [proof({ region: "" })] }));
    assert.equal(b.entries().length, 1);
    assert.equal(b.entries()[0].art, "public-holiday");
  } finally { b.close(); }
});

test("Verified partial-day school information imports without becoming a full school day", web => {
  const b = boot(web, [], options);
  try {
    b.start(); b.reply(reply([school("partial", { temporalScope: "PartDay" })]));
    assert.equal(b.entries().length, 1);
    assert.equal(b.entries()[0].temporalScope, "PartDay");
    assert.doesNotMatch(status(b), /\b1 holiday period\b/);
    assert.match(status(b), /Additional information: 1/);
    assert.equal(b.t.zeitKalenderProjektion().holidays.length, 0);
  } finally { b.close(); }
});

test("Unproven partial-day or observance rows cannot use a source ID as authority", web => {
  const b = boot(web, [], options);
  try {
    b.start(); b.reply(reply([school("partial", { temporalScope: "PartDay" }),
      publicRow("observance", { providerType: "Observance", sourceId, sourceRevision: source.revision,
        sourceRecordId: "observance", sourceScope: source.scope }), publicRow()], { quellen: [] }));
    assert.equal(b.entries().length, 1);
    assert.equal(b.entries()[0].name, "Public provider fixture");
  } finally { b.close(); }
});

test("Saved verified receipts never authorize a later response with missing live source evidence", web => {
  const b = boot(web, [school("cached", { sourceRevision: oldRevision })], options);
  let saved;
  try { saved = b.save(); } finally { b.close(); }
  saved.einstellungen.ort.abrufNachweis = { ...options, alleRegionen: false, ferien: true, jahre: [2026],
    offeneJahre: [], offeneFeiertagsJahre: [], quellen: [proof()] };
  const reopened = boot(web, [], {}, saved);
  try {
    const before = find(reopened, "cached");
    reopened.start(); reopened.reply(reply([school("forged", { name: "No fresh evidence" }), publicRow()], { quellen: [] }));
    assert.deepEqual(find(reopened, "cached"), before);
    assert.equal(reopened.entries().filter(row => row.art === "school-holiday").length, 1);
    assert.match(status(reopened), /School holiday coverage could not be confirmed for 2026/);
  } finally { reopened.close(); }
});

test("Generic provider coverage does not delete provenance-bearing rows from another provider", web => {
  const owned = entry("protected", { art: "public-holiday", sourceId: "independent-source", sourceRevision: oldRevision,
    sourceRecordId: "independent-record", sourceScope: "general-public" });
  const b = boot(web, [owned]);
  try {
    const before = find(b, "protected");
    b.start(); b.reply({ abrufbereiche: [scope("DE-SN", "public-holiday")], feiertage: evidence("DE", "DE-SN", [2026], "public-holiday") });
    assert.deepEqual(find(b, "protected"), before);
    assert.equal(b.entries().length, 2);
  } finally { b.close(); }
});

(async () => {
  const results = [], pattern = process.env.MAGNOLIE_MULTISOURCE_CASE ? new RegExp(process.env.MAGNOLIE_MULTISOURCE_CASE) : null;
  for (const web of ["magnolie-organizer/web", "magnolie-organizer-windows/app/web"]) for (const item of cases) {
    if (pattern && !pattern.test(item.name)) continue;
    try { item.body(web); results.push({ web, name: item.name, passed: true }); }
    catch (error) { results.push({ web, name: item.name, passed: false, error: error.stack }); console.error(`${web}: ${item.name}\n${error.stack}`); }
    finally { await new Promise(resolve => setImmediate(resolve)); if (global.gc) global.gc(); }
  }
  const report = { at: new Date().toISOString(), source_sha256: Object.fromEntries([
    "contracts/holiday-source-routing.json", "magnolie-organizer/web/anwendung.js", "magnolie-organizer-windows/app/web/anwendung.js"].map(file =>
    [file, createHash("sha256").update(fs.readFileSync(path.join(root, file))).digest("hex")])),
    passed: results.filter(row => row.passed).length, total: results.length, results };
  if (process.env.MAGNOLIE_HOLIDAY_REPORT) fs.writeFileSync(process.env.MAGNOLIE_HOLIDAY_REPORT, JSON.stringify(report, null, 2) + "\n");
  console.log(`Holiday multi-source contract: ${report.passed}/${report.total} checks passed.`);
  if (report.passed !== report.total) process.exitCode = 1;
})().catch(error => { console.error(error); process.exitCode = 1; });
