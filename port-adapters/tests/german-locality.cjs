"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const source = fs.readFileSync(require.resolve("../german-locality.js"), "utf8");
const create = vm.runInNewContext(`"use strict";\n${source}\nportGermanLocalityResolver`);

// Synthetic records; coordinates and administrative codes deliberately invented.
function row(code, name, area = "12345", lat = "51", lon = "13", accuracy = "4") {
  return ["DE", code, name, "Land", "XX", "", "00", "Kreis", area, lat, lon, accuracy].join("\t");
}
const town = row("02625", "Bautzen");
const rows = [
  town, row("02619", "Agentur für Arbeit Bautzen", "12345", "51", "13", ""),
  row("02627", "Dorf"), row("02627", "Dorf Ost"),
  row("01945", "Tettau"), row("96355", "Tettau", "67890"),
  row("15230", "Frankfurt (Oder)"), row("60311", "Frankfurt am Main", "67890"),
  row("50667", "Köln", "22222", "50", "7", "6"),
  row("50668", "Ko\u0308ln", "22222", "51", "8", "1"),
  row("02826", "Görlitz"), row("02827", "Görlitz", "12345", "52"),
  row("11111", "Äußeres Tal"), row("22222", "Maß"), row("33333", "Mass")
];
for (const data of [rows, [...rows].reverse()]) {
  const resolve = create("\uFEFF" + [...data, rows[8]].join("\r\n") + "\r\n");
  assert.deepEqual({ ...resolve("02625") }, {
    status: "ok", source: "input", name: "Bautzen", postalCode: "02625",
    lat: 51, lon: 13, approximate: true, basis: "postal_code", postalCodeCount: 1
  });
  assert.equal(resolve("", "").status, "missing");
  assert.equal(resolve("", "02625 Bautzen").source, "fallback");
  assert.equal(resolve("", "02627").status, "ambiguous");
  assert.equal(resolve("", "Frau X\nWeg 1\n02625 Bautzen").status, "invalid");
  assert.equal(resolve("02627 Dorf", "Bautzen").name, "Dorf");
  for (const code of ["01945", "96355"])
    assert.equal(resolve(`${code} Tettau`).postalCode, code);
  for (const text of ["Tettau", "02627", "Frankfurt", "Mass"])
    assert.equal(resolve(text, "02625").status, "ambiguous");
  for (const text of ["02619", "Agentur für Arbeit Bautzen", "02625 Tettau", "Unbekannt", "Dorf O"])
    assert.equal(resolve(text, "02625").status, "not_found");
  for (const text of [null, undefined, {}, 2625, " ", "0262", "00000", "Bautzen\n", "Bau\u200btzen",
    "Frau X, Weg 1, 02625 Bautzen", " ".repeat(201) + "Bautzen"])
    assert.equal(resolve(text, "02625").status, "invalid");
  for (const text of ["KÖLN", " koeln ", "Ko\u0308ln"])
    assert.deepEqual({ ...resolve(text) }, {
      status: "ok", source: "input", name: "Köln", postalCode: null,
      lat: 50.5, lon: 7.5, approximate: true, basis: "postal_mean", postalCodeCount: 2
    });
  assert.equal(resolve("50667 Köln").lat, 50);
  assert.equal(resolve("Goerlitz").approximate, true);
  assert.equal(resolve("Aeusseres  Tal").postalCode, "11111");
}
for (const conflict of [row("02625", "Bautzen", "12345", "52"), town.replace("XX", "XY"),
  town.replace("\t00\t", "\t01\t")])
  assert.equal(create(`${town}\n${conflict}`)("02625 Bautzen").status, "ambiguous");

const bad = ["", "DE\t02625", town + "\textra", town.replace("DE", "AT"),
  town.replace("02625", "2625"), town.replace("12345", ""), town.replace("Land", "x".repeat(1024)),
  town.replace("Bautzen", "Bau\u0000tzen"), town.replace("Bautzen", "a".repeat(181)),
  ...["0", "7", "-1", "", "4x"].map(a => row("02625", "Bautzen", "12345", "51", "13", a)),
  ...["NaN", "5e1", "51,1", "-51", "0", "46", "56", "51x"].map(lat => row("02625", "Bautzen", "12345", lat)),
  ...["", "0", "16", "Infinity"].map(lon => row("02625", "Bautzen", "12345", "51", lon))];
const filtered = create([...bad, row("12345", "Testort")].join("\n"));
assert.equal(filtered("02625").status, "not_found");
assert.equal(filtered("Bautzen").status, "not_found");
assert.equal(filtered("Testort").status, "ok");
assert.throws(() => create(null), { name: "TypeError" });
assert.throws(() => create(town + "\n".repeat(50001)), { name: "RangeError" });
assert.throws(() => create("x".repeat(8388609)), { name: "RangeError" });
console.log("German locality: synthetic resolution, ambiguity, fallback, malformed data and limits OK");
