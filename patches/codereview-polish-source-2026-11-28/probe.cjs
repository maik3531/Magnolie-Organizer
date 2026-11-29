"use strict";

// Independent ISO/name facts from MEN's published winter calendars (2026-2028).
// Provider short names are bound separately to the reviewed subdivisions.csv.
// Dates are inclusive civil dates; this probe performs no network requests.
const REGIONS = [
  ["02", "DS", "Dolnośląskie"], ["04", "KP", "Kujawsko-pomorskie"],
  ["06", "LB", "Lubelskie"], ["08", "LU", "Lubuskie"],
  ["10", "LD", "Łódzkie"], ["12", "MA", "Małopolskie"],
  ["14", "MZ", "Mazowieckie"], ["16", "OP", "Opolskie"],
  ["18", "PD", "Podkarpackie"], ["20", "PK", "Podlaskie"],
  ["22", "PM", "Pomorskie"], ["24", "SK", "Śląskie"],
  ["26", "SL", "Świętokrzyskie"], ["28", "WN", "Warmińsko-mazurskie"],
  ["30", "WP", "Wielkopolskie"], ["32", "ZP", "Zachodniopomorskie"]
];

const WINTER = [
  ["2026-01-19", "2026-02-01", ["14", "20", "22", "26", "28"]],
  ["2026-02-02", "2026-02-15", ["02", "04", "10", "12", "16", "32"]],
  ["2026-02-16", "2026-03-01", ["06", "08", "18", "24", "30"]],
  ["2027-01-18", "2027-01-31", ["02", "10", "16", "18", "20", "24"]],
  ["2027-02-01", "2027-02-14", ["06", "14", "22", "26"]],
  ["2027-02-15", "2027-02-28", ["04", "08", "12", "28", "30", "32"]],
  ["2028-01-17", "2028-01-30", ["20", "04", "26", "30", "32", "08", "22"]],
  ["2028-01-31", "2028-02-13", ["14", "28", "10", "18"]],
  ["2028-02-14", "2028-02-27", ["16", "06", "12", "24", "02"]]
];

// First three: published MEN 2026/27 calendar. Later national intervals:
// reviewed against the standing school-year rules, not a published full 2027/28
// MEN calendar. Source provenance and this distinction are recorded in README.
const NATIONAL = [
  ["2026-12-23", "2026-12-31", "Zimowa przerwa świąteczna"],
  ["2027-03-25", "2027-03-30", "Wiosenna przerwa świąteczna"],
  ["2027-06-26", "2027-08-31", "Ferie letnie"],
  ["2027-12-23", "2027-12-31", "Zimowa przerwa świąteczna"],
  ["2028-04-13", "2028-04-18", "Wiosenna przerwa świąteczna"],
  ["2028-06-24", "2028-08-31", "Ferie letnie"],
  ["2028-12-23", "2028-12-31", "Zimowa przerwa świąteczna"]
];

function parseCsv(text) {
  const lines = String(text).replace(/^\uFEFF/, "").trimEnd().split(/\r?\n/);
  return lines.map((line) => {
    const fields = [];
    let field = "", quoted = false;
    for (let i = 0; i < line.length; i++) {
      const c = line[i];
      if (c === '"') {
        if (quoted && line[i + 1] === '"') { field += '"'; i++; }
        else quoted = !quoted;
      } else if (c === ";" && !quoted) { fields.push(field); field = ""; }
      else field += c;
    }
    if (quoted) throw new Error("Unclosed quoted CSV field");
    fields.push(field);
    return fields;
  });
}

function validDate(value) {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value || "")) return false;
  const date = new Date(value + "T00:00:00.000Z");
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value;
}

const codes = (row) => (row[7] || "").split(",");
const hasPolishName = (value, name) => (value || "").normalize("NFC")
  .split(",").includes("PL " + name);

function audit(csv, subdivisions) {
  const source = parseCsv(csv), subdivisionSource = parseCsv(subdivisions);
  const rows = source.slice(1), mapRows = subdivisionSource.slice(1);
  const expectedCodes = new Set(REGIONS.map(([, code]) => code));
  const result = [];
  const add = (name, ok, actual) => result.push({ name, ok: Boolean(ok), actual });

  add("school CSV schema", source[0].join(";") ===
    "Id;Country;StartDate;EndDate;Type;RegionalScope;Name;Subdivisions;Comment" &&
    rows.every((row) => row.length === 9), { header: source[0], rows: rows.length });
  add("subdivision CSV schema", subdivisionSource[0].join(";") ===
    "Country;Code;IsoCode;ShortName;Category;Name;OfficialLanguages" &&
    mapRows.every((row) => row.length === 7), { header: subdivisionSource[0], rows: mapRows.length });
  add("16 distinct ISO/provider mappings", mapRows.length === 16 &&
    [1, 2, 3].every((column) => new Set(mapRows.map((row) => row[column])).size === 16),
    mapRows.map((row) => [row[1], row[2], row[3]]));
  for (const [suffix, code, name] of REGIONS) {
    const matches = mapRows.filter((row) => row[2] === "PL-" + suffix);
    add("mapping PL-" + suffix, matches.length === 1 && matches[0][0] === "PL" &&
      matches[0][1] === "PL-" + code && matches[0][3] === code &&
      hasPolishName(matches[0][5], name), matches.map((row) => [row[1], row[2], row[3], row[5]]));
  }
  add("unique valid IDs", new Set(rows.map((row) => row[0])).size === rows.length &&
    rows.every((row) => /^[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}$/i.test(row[0] || "")), rows.length);
  const invalidRows = rows.filter((row) => row[1] !== "PL" || row[4] !== "School" ||
    !["National", "Regional"].includes(row[5]) || !validDate(row[2]) || !validDate(row[3]) ||
    row[2] > row[3] || !(row[6] || "").split(",").some((name) => /^PL .+/.test(name)));
  add("School country/scopes/inclusive dates", invalidRows.length === 0, invalidRows);
  const invalidCodes = rows.filter((row) => {
    const scope = codes(row);
    return new Set(scope).size !== scope.length || scope.some((code) => !expectedCodes.has(code));
  });
  add("known distinct provider codes", invalidCodes.length === 0, invalidCodes);

  const winterRows = rows.filter((row) => row[1] === "PL" && row[4] === "School" &&
    row[5] === "Regional" && hasPolishName(row[6], "Ferie zimowe"));
  for (const year of ["2026", "2027", "2028"]) {
    for (const [suffix, code] of REGIONS) {
      const expected = WINTER.find(([start, , regions]) => start.startsWith(year) && regions.includes(suffix));
      const actual = winterRows.filter((row) => (row[2] || "").startsWith(year) && codes(row).includes(code))
        .map((row) => [row[2], row[3]]);
      add(year + " winter PL-" + suffix, actual.length === 1 &&
        actual[0][0] === expected[0] && actual[0][1] === expected[1], actual);
    }
  }
  for (const [start, end, name] of NATIONAL) {
    for (const [suffix, code] of REGIONS) {
      const actual = rows.filter((row) => row[1] === "PL" && row[4] === "School" &&
        row[5] === "National" && row[2] === start && row[3] === end &&
        hasPolishName(row[6], name) && codes(row).includes(code));
      add("national " + start + " PL-" + suffix, actual.length === 1, actual.length);
    }
  }
  return result;
}

module.exports = { audit };
if (require.main === module) {
  if (process.argv.length !== 4) {
    console.error("usage: node probe.cjs holidays.school.csv subdivisions.csv");
    process.exitCode = 2;
  } else {
    try {
      const fs = require("node:fs");
      const checks = audit(fs.readFileSync(process.argv[2], "utf8"), fs.readFileSync(process.argv[3], "utf8"));
      console.log(JSON.stringify({ total: checks.length, passed: checks.filter((check) => check.ok).length,
        failed: checks.filter((check) => !check.ok) }, null, 2));
      process.exitCode = checks.every((check) => check.ok) ? 0 : 1;
    } catch (error) {
      console.error(error.message);
      process.exitCode = 2;
    }
  }
}
