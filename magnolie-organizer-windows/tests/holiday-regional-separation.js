"use strict";
// Refs #860. Captured DE-SN/DE-NI provider bytes -> real Python parser -> both
// complete web applications, visible area changes, cache update and SaveACK.
const fs = require("node:fs"), path = require("node:path"), os = require("node:os"), Module = require("node:module");
const assert = require("node:assert/strict"), {execFileSync} = require("node:child_process");
const root = path.resolve(__dirname, "../.."), scratch = fs.mkdtempSync(path.join(os.tmpdir(), "holiday-regions-860-"));
const file = path.join(__dirname, "holiday-cache.js"), text = fs.readFileSync(file, "utf8");
assert.equal(text.split("const cases = [];").length, 2);
const moduleCopy = new Module(file, module); moduleCopy.filename = file; moduleCopy.paths = Module._nodeModulePaths(__dirname);
moduleCopy._compile(text.split("const cases = [];")[0] + "\nmodule.exports={boot};", file);
const {boot} = moduleCopy.exports;
const output = path.join(scratch, "responses.json");
execFileSync(process.env.MAGNOLIE_PYTHON || "python3", ["-B", path.join(root,
  "magnolie-organizer/pruefungen/test_holiday_region_separation.py"), "--emit-responses", output]);
const actual = JSON.parse(fs.readFileSync(output, "utf8"));
const report = {passed: 0, checks: [], scope: "Actual Python provider responses through both complete desktop scripts"};
function check(label, fn) { fn(); report.checks.push(label); report.passed++; }
function select(b, code) {
  b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-ort").click();
  const picker = b.w.document.querySelector("select#ort-region"); picker.value = code;
  picker.dispatchEvent(new b.w.Event("change", {bubbles: true}));
}
function hasSchool(b, date) { return b.t.feiertageAm(date, true).some(row => row.art === "school-holiday"); }
function hasDayOff(b, date) { return b.t.zeitKalenderProjektion().holidays.some(row => row.date === date); }
for (const web of ["magnolie-organizer/web", "magnolie-organizer-windows/app/web"]) {
  const b = boot(web, [], {land: "DE", region: "DE-NI", ferien: true});
  try {
    b.start(); b.reply(actual["DE-NI"]);
    check(web + ": Lower Saxony has no Repentance Day deduction", () => assert.equal(hasDayOff(b, "2026-11-18"), false));
    check(web + ": Lower Saxony summer boundaries are inclusive", () => {
      assert.equal(hasSchool(b, "2026-07-01"), false); assert.equal(hasSchool(b, "2026-07-02"), true);
      assert.equal(hasSchool(b, "2026-08-12"), true); assert.equal(hasSchool(b, "2026-08-13"), false);
    });
    const lowerSaxon = b.entries().filter(row => row.regions.includes("DE-NI"));
    select(b, "DE-SN"); b.start(); b.reply(actual["DE-SN"]);
    check(web + ": refreshing Saxony preserves every Lower Saxony date and qualification", () => {
      // Identical autumn periods can legitimately consolidate their region
      // lists. Different summer/Christmas boundaries must remain independent.
      for (const row of lowerSaxon) {
        const kept = b.entries().find(value => value.id === row.id); assert.ok(kept);
        for (const key of ["von", "bis", "art", "providerType", "temporalScope", "comment", "country", "nationwide"])
          assert.equal(kept[key], row[key]);
        assert.ok(kept.regions.includes("DE-NI"));
        assert.equal(kept.name.replace(kept.regionName ? " (" + kept.regionName + ")" : /$^/, ""), row.name);
      }
    });
    check(web + ": Saxony Repentance Day is regional and applied", () => {
      assert.equal(hasDayOff(b, "2026-11-18"), true);
      const row = b.entries().find(value => value.name === "Buß- und Bettag");
      assert.equal(row.nationwide, false); assert.deepEqual(row.regions, ["DE-SN"]);
    });
    check(web + ": Saxony does not inherit Lower Saxony summer dates", () => {
      assert.equal(hasSchool(b, "2026-07-02"), false); assert.equal(hasSchool(b, "2026-07-04"), true);
      assert.equal(hasSchool(b, "2026-08-14"), true); assert.equal(hasSchool(b, "2026-08-15"), false);
    });
    check(web + ": Christmas end dates remain distinct", () => assert.equal(hasSchool(b, "2027-01-05"), false));
    select(b, "DE-NI");
    check(web + ": switching back hides Saxon holidays and shows Lower Saxony Christmas", () => {
      assert.equal(hasDayOff(b, "2026-11-18"), false); assert.equal(hasSchool(b, "2027-01-05"), true);
    });
    const saved = b.save(), reopened = boot(web, [], {}, saved);
    try { check(web + ": SaveACK and restart preserve region separation", () => {
      assert.equal(reopened.t.daten().einstellungen.ort.region, "DE-NI");
      assert.equal(hasDayOff(reopened, "2026-11-18"), false); assert.equal(hasSchool(reopened, "2027-01-05"), true);
      assert.deepEqual(reopened.entries(), b.entries());
    }); } finally { reopened.close(); }
  } finally { b.close(); if (global.gc) global.gc(); }
}
if (process.env.MAGNOLIE_HOLIDAY_REPORT) fs.writeFileSync(process.env.MAGNOLIE_HOLIDAY_REPORT, JSON.stringify(report, null, 2) + "\n");
fs.rmSync(scratch, {recursive: true, force: true});
console.log(JSON.stringify({ok: true, passed: report.passed, scopes: ["DE-SN", "DE-NI"]}));
