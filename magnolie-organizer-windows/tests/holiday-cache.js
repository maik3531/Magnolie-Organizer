"use strict";
// Refs #855: real desktop request/callback/import/save paths, synthetic native HTTP replies.
const fs = require("node:fs"), assert = require("node:assert/strict");
const { JSDOM } = require("jsdom");
const inputs = require("./holiday-test-inputs")();
const { read, ref, webRoots } = inputs;
const timezones = inputs.timezones();
const plain = value => JSON.parse(JSON.stringify(value));
const entry = (id, values = {}) => ({ id, von: "2026-10-12", bis: "2026-10-24", name: "Autumn fixture", art: "school-holiday",
  country: "DE", region: "DE-SN", regions: ["DE-SN"], nationwide: false, ...values });
const scope = (region = "DE-SN", art = "school-holiday", year = 2026, country = "DE") =>
  ({ country, region, art, von: `${year}-01-01`, bis: `${year}-12-31` });
// Positive publication evidence for a scope; an empty answer cannot prove a full year.
const evidence = (country = "DE", region = "DE-SN", years = [2026], art = "school-holiday") => years.flatMap(year =>
  (art === "school-holiday" ? ["01-01", "12-31"] : ["06-01"]).map(day => entry(`evidence-${country}-${region}-${year}-${day}`, {
    country, region, regions: region ? [region] : [], nationwide: !region, art,
    name: `Published ${country} ${region} ${year}-${day}`, von: `${year}-${day}`, bis: `${year}-${day}` })));
function boot(web, entries, options = {}, saved, currentYear = 2026) {
  const fixedNow = Date.parse(`${currentYear}-11-28T12:00:00Z`);
  const dom = new JSDOM(read(`${web}/index.html`), { runScripts: "outside-only", url: "https://holiday-cache.invalid/", pretendToBeVisual: true });
  const w = dom.window, messages = [];
  w.Date = class extends Date { constructor(...args) { super(...(args.length ? args : [fixedNow])); } static now() { return fixedNow; } };
  w.setTimeout = () => 0; w.clearTimeout = () => {}; w.setInterval = () => 0; w.requestAnimationFrame = () => 0;
  w.HTMLElement.prototype.scrollIntoView = () => {}; w.TextEncoder = TextEncoder; w.TextDecoder = TextDecoder;
  w.__MAGNOLIE_BRUECKE__ = "cacheTest";
  w.webkit = { messageHandlers: { cacheTest: { postMessage: text => messages.push(JSON.parse(text)) } } };
  w.eval(read(`${web}/i18n.js`)); w.MagnolieI18n.setLocale("en"); w.eval(timezones); w.eval(read(`${web}/anwendung.js`));
  w.App.init({ daten: saved || { feiertage: entries, einstellungen: { ort: { land: "DE", region: "DE-SN", ferien: true, ...options } },
    termine: [{ id: "ordinary", datum: "2026-10-12", titel: "Ordinary recurrence", zeit: "09:00", wiederholung: { art: "weekly" } },
      { id: "synced", datum: "2026-10-12", endDatum: "2026-10-24", titel: "Herbstferien (SN)", sync: true }],
    notizen: [{ id: "note", titel: "Keep note", text: "Preserve" }], aufgaben: [{ id: "task", titel: "Keep task" }] },
    neu: false, regional: { language: "en", timeZone: "UTC" } });
  const t = w.OrganizerTest, untouched = JSON.stringify([t.daten().termine, t.daten().notizen, t.daten().aufgaben]);
  return { w, t, messages, entries: () => plain(t.daten().feiertage),
    start(yearCount = 1) {
      t.oeffneEinstellungen(); w.document.querySelector("#einst-tab-ort").click();
      const year = w.document.querySelector("#ort-jahre");
      year.value = yearCount === 1 ? String(currentYear) : `${currentYear}+${yearCount - 1}`;
      const count = messages.filter(item => item.cmd === "feiertage").length;
      w.document.querySelector("#ort-abrufen").click();
      const requests = messages.filter(item => item.cmd === "feiertage"); assert.equal(requests.length, count + 1, "Actual UI request issued");
      return requests.at(-1);
    },
    reply(values) { w.App.feiertageErgebnis({ jahre: [currentYear], feiertage: [], ...values }); },
    save() { t.speichereJetzt(); const save = messages.filter(item => item.cmd === "speichern").at(-1); assert.ok(save);
      w.App.gespeichert({ id: save.id, ok: true }); return JSON.parse(save.text); },
    close() { try { assert.equal(JSON.stringify([t.daten().termine, t.daten().notizen, t.daten().aufgaben]), untouched,
      "Holiday retrieval preserves appointments, recurrence, synced records, notes and tasks"); } finally { w.close(); } }
  };
}
const cases = [];
const test = (name, fn) => cases.push({ name, fn });
const find = (b, id) => b.entries().find(item => item.id === id);
for (const [name, old, options] of [
  ["foreign country", entry("old", { country: "AT", region: "AT-9", regions: ["AT-9"], art: "public-holiday" }), {}],
  ["other school region", entry("old", { region: "DE-BY", regions: ["DE-BY"] }), {}],
  ["school opt-out", entry("old"), { ferien: false }],
  ["foreign cross-year period", entry("old", { country: "CH", region: "CH-ZH", regions: ["CH-ZH"], von: "2025-12-22", bis: "2026-01-05" }), {}],
  ["unqualified legacy record", entry("old", { country: "", region: "", regions: [] }), {}],
  ["nationwide record with only local coverage", entry("old", { nationwide: true, regions: [] }), {}],
  ["different entry type", entry("old", { art: "public-holiday" }), {}],
  ["unrequested previous-year portion", entry("old", { von: "2025-12-22", bis: "2026-01-05" }), {}],
  ["unrequested next-year portion", entry("old", { von: "2026-12-22", bis: "2027-01-05" }), {}]
]) test(name, web => {
  const b = boot(web, [old], options);
  try { const before = b.entries(); b.start(); b.reply({ abrufbereiche: [scope()] }); assert.deepEqual(b.entries(), before); }
  finally { b.close(); }
});
for (const [name, coverage] of [
  ["missing legacy coverage", undefined], ["empty partial-failure coverage", []],
  ["public success with failed school retrieval", [scope("DE-SN", "public-holiday")]],
  ["forged foreign country", [scope("DE-SN", "school-holiday", 2026, "AT")]],
  ["unrequested region", [scope("DE-BY")]], ["unrequested whole country", [scope("")]],
  ["unrequested year", [scope("DE-SN", "school-holiday", 2027)]],
  ["malformed time window", [{ ...scope(), bis: "2026-12-30" }]],
  ["unknown kind", [{ ...scope(), art: "all" }]],
  ["invalid coverage entries", [null, {}, "invalid"]]
]) test(name, web => {
  const b = boot(web, [entry("old")]);
  try { const before = b.entries(); b.start(); b.reply({ abrufbereiche: coverage }); assert.deepEqual(b.entries(), before); }
  finally { b.close(); }
});
test("published complete selected-region reply removes only covered record", web => {
  const b = boot(web, [entry("old"), entry("other", { region: "DE-BY", regions: ["DE-BY"] })]);
  try { b.start(); b.reply({ abrufbereiche: [scope()], feiertage: evidence() }); assert.equal(find(b, "old"), undefined); assert.ok(find(b, "other")); }
  finally { b.close(); }
});
test("public visibility is independent of replacement authority", web => {
  const b = boot(web, [entry("old", { art: "public-holiday" })], { feiertage: false });
  try { b.start(); b.reply({ abrufbereiche: [scope("DE-SN", "public-holiday")], feiertage: evidence("DE", "DE-SN", [2026], "public-holiday") });
    assert.equal(find(b, "old"), undefined); assert.equal(b.entries().length, 1); }
  finally { b.close(); }
});
test("Polish school gaps preserve cache while refreshing public holidays", web => {
  const polish = { country: "PL", region: "", regions: [], nationwide: true };
  const b = boot(web, [entry("cached-school", polish), entry("cached-public", { ...polish, art: "public-holiday" })],
    { land: "PL", region: "" });
  try {
    const before = find(b, "cached-school");
    assert.equal(b.start(2).ferien, true);
    b.reply({ jahre: [2026, 2027], abrufbereiche: [2026, 2027].map(year => scope("", "public-holiday", year, "PL")),
      feiertage: [entry("new-public", { ...polish, art: "public-holiday", name: "Verified public holiday" })] });
    assert.deepEqual(find(b, "cached-school"), before);
    assert.equal(find(b, "cached-public"), undefined);
    assert.ok(b.entries().some(item => item.name === "Verified public holiday"));
    assert.match(b.w.document.querySelector("#ort-stand").textContent, /coverage could not be confirmed for 2026, 2027/);
    assert.deepEqual(b.save().feiertage.find(item => item.id === "cached-school"), before);
  } finally { b.close(); }
});
test("whole-country retrieval replaces nationwide and unqualified regional rows of known country", web => {
  const b = boot(web, [entry("national", { nationwide: true, art: "public-holiday", regions: [] }),
    entry("unqualified", { art: "public-holiday", region: "", regions: [] }), entry("school")], { region: "" });
  try { b.start(); b.reply({ abrufbereiche: [scope("", "public-holiday")], feiertage: evidence("DE", "", [2026], "public-holiday") });
    assert.equal(find(b, "national"), undefined); assert.equal(find(b, "unqualified"), undefined); assert.ok(find(b, "school")); }
  finally { b.close(); }
});
test("partial aggregate retains only unaffected region and a consistent label", web => {
  const old = entry("old", { name: "Autumn fixture (Bavaria, Saxony)", region: "DE-BY,DE-SN", regions: ["DE-BY", "DE-SN"], regionName: "Bavaria, Saxony" });
  const b = boot(web, [old]);
  try { const input = JSON.stringify(old), cacheObject = b.t.daten().feiertage[0], before = JSON.stringify(cacheObject);
    b.start(); b.reply({ abrufbereiche: [scope()], feiertage: [...evidence(), entry("ignored", { von: "2026-10-13", bis: "2026-10-25" })] });
    const retained = find(b, "old"); assert.deepEqual(retained.regions, ["DE-BY"]); assert.equal(retained.region, "DE-BY");
    assert.ok(!retained.name.includes("Saxony")); assert.ok(!retained.regionName.includes("Saxony"));
    assert.equal(JSON.stringify(cacheObject), before, "Original aggregate object is not mutated"); assert.equal(JSON.stringify(old), input);
    assert.equal(b.entries().length, 4); assert.ok(b.entries().some(item => item.von === "2026-10-13"));
  } finally { b.close(); }
});
test("all-regions partial failure preserves failed-region cache", web => {
  const b = boot(web, [entry("saxony"), entry("bavaria", { region: "DE-BY", regions: ["DE-BY"] })], { alleRegionen: true });
  try { const request = b.start(); assert.ok(request.regionen.some(item => item[0] === "DE-BY"));
    b.reply({ abrufbereiche: [scope()], feiertage: evidence() }); assert.equal(find(b, "saxony"), undefined); assert.ok(find(b, "bavaria")); }
  finally { b.close(); }
});
test("complete adjacent-year coverage can replace a cross-year period", web => {
  const b = boot(web, [entry("old", { von: "2026-12-22", bis: "2027-01-05" })]);
  try { b.start(2); b.reply({ jahre: [2026, 2027], abrufbereiche: [scope(), scope("DE-SN", "school-holiday", 2027)],
    feiertage: evidence("DE", "DE-SN", [2026, 2027]) }); assert.equal(find(b, "old"), undefined); assert.equal(b.entries().length, 4); }
  finally { b.close(); }
});
test("failed adjacent-year portion is retained", web => {
  const b = boot(web, [entry("old", { von: "2026-12-22", bis: "2027-01-05" })]);
  try { const before = b.entries(); b.start(2); b.reply({ jahre: [2026, 2027], abrufbereiche: [scope()] }); assert.deepEqual(b.entries(), before); }
  finally { b.close(); }
});
test("empty requested year does not touch later-year rows", web => {
  const b = boot(web, [entry("old", { von: "2028-01-01", bis: "2028-01-01" })]);
  try { const before = b.entries(); b.start(); b.reply({ abrufbereiche: [scope()] }); assert.deepEqual(b.entries(), before); }
  finally { b.close(); }
});
test("cross-year repeats without complete coverage are idempotent and retain id", web => {
  const old = entry("old", { von: "2025-12-22", bis: "2026-01-05" }), b = boot(web, [old]);
  try { b.start(); const reply = { abrufbereiche: [scope()], feiertage: [old, { ...old, id: "provider-repeat" }] };
    b.reply(reply); b.reply(reply); assert.equal(b.entries().length, 1); assert.equal(b.entries()[0].id, "old"); }
  finally { b.close(); }
});
test("legacy repeated replies merge without deleting other cache", web => {
  const b = boot(web, [entry("foreign", { country: "AT", region: "AT-9", regions: ["AT-9"] })]);
  try { b.start(); const reply = { feiertage: [entry("incoming")] }; b.reply(reply); const id = b.entries().find(item => item.country === "DE").id;
    b.reply(reply); assert.equal(b.entries().length, 2); assert.ok(find(b, "foreign")); assert.ok(find(b, id)); }
  finally { b.close(); }
});
test("nationwide repeat ignores lookup-region label", web => {
  const b = boot(web, [entry("old", { nationwide: true, regions: [], name: "National fixture (all states)", regionName: "all states", region: "DE-BY,DE-SN" })]);
  try { b.start(); b.reply({ feiertage: [entry("new", { nationwide: true, regions: [], name: "National fixture", regionName: "" })] });
    assert.equal(b.entries().length, 1); assert.equal(b.entries()[0].id, "old"); }
  finally { b.close(); }
});
test("failed native request preserves cache and retrieval metadata", web => {
  const b = boot(web, [entry("old")]);
  try { const before = b.entries(), metadata = plain(b.t.daten().einstellungen.ort); b.start(); b.reply({ fehler: "Offline fixture" });
    assert.deepEqual(b.entries(), before); assert.deepEqual(plain(b.t.daten().einstellungen.ort), metadata); }
  finally { b.close(); }
});
test("response after region change cannot mutate cache", web => {
  const b = boot(web, [entry("old")]);
  try { const before = b.entries(); b.start(); b.t.daten().einstellungen.ort.region = "DE-BY";
    b.reply({ abrufbereiche: [scope()], feiertage: [entry("new")] }); assert.deepEqual(b.entries(), before); }
  finally { b.close(); }
});
test("coverage without a current request cannot clear data", web => {
  const b = boot(web, [entry("old")]);
  try { const before = b.entries(); b.reply({ abrufbereiche: [scope()] }); assert.deepEqual(b.entries(), before); }
  finally { b.close(); }
});
test("save and restart preserve unaffected countries and refined regional remainder", web => {
  const b = boot(web, [entry("combined", { region: "DE-BY,DE-SN", regions: ["DE-BY", "DE-SN"] }),
    entry("foreign", { country: "CH", region: "CH-ZH", regions: ["CH-ZH"] })]);
  try { b.start(); b.reply({ abrufbereiche: [scope()], feiertage: evidence() }); const expected = b.entries();
    const restarted = boot(web, [], {}, b.save()); try { assert.deepEqual(restarted.entries(), expected); } finally { restarted.close(); }
  } finally { b.close(); }
});
for (const art of ["public-holiday", "school-holiday"]) test(`repeated narrow refresh with broader provider regions stays bounded: ${art}`, web => {
  const old = entry("old", { art, region: "DE-SN,DE-BY", regions: ["DE-SN", "DE-BY"] });
  const b = boot(web, [old]);
  try {
    for (let i = 0; i < 4; i++) {
      b.start(); b.reply({ abrufbereiche: [scope("DE-SN", art)], feiertage: [...(art === "school-holiday" ? evidence() : []), old] });
      assert.equal(b.entries().length, art === "school-holiday" ? 3 : 1, `Fresh request ${i + 1} cannot accumulate regional remainders`);
      assert.deepEqual(b.entries().find(item => item.name.includes("Autumn fixture")).regions.slice().sort(), ["DE-BY", "DE-SN"]);
    }
    b.t.daten().einstellungen.ort.region = "DE-BY";
    assert.equal(b.t.feiertageAm("2026-10-12", true).filter(item => item.art === art && item.name.includes("Autumn fixture")).length, 1);
  } finally { b.close(); }
});
test("equivalent remainders formed by subtraction are consolidated by a positive row", web => {
  const b = boot(web, [entry("one", { region: "DE-SN,DE-BY", regions: ["DE-SN", "DE-BY"] }),
    entry("two", { region: "DE-SN,DE-BY", regions: ["DE-SN", "DE-BY"] })]);
  try { b.start(); b.reply({ abrufbereiche: [scope()], feiertage: [...evidence(), entry("new")] });
    assert.equal(b.entries().length, 3); assert.deepEqual(b.entries().find(item => item.name.includes("Autumn fixture")).regions.slice().sort(), ["DE-BY", "DE-SN"]); }
  finally { b.close(); }
});
test("contradictory existing geography survives whole-country coverage", web => {
  const b = boot(web, [entry("ambiguous", { country: "DE", region: "AT-9", regions: ["AT-9"], art: "public-holiday" })], { region: "" });
  try { const before = b.entries(); b.start(); b.reply({ abrufbereiche: [scope("", "public-holiday")] }); assert.deepEqual(b.entries(), before); }
  finally { b.close(); }
});
test("unknown free-text response scope cannot be assigned to the selected region", web => {
  const b = boot(web, [entry("bavaria", { country: "DE", region: "Bayern", regions: [] })]);
  try { b.start(); b.reply({ feiertage: [entry("new", { country: "DE", region: "Berlin", regions: [] })] });
    assert.equal(b.entries().length, 1); assert.ok(find(b, "bavaria")); }
  finally { b.close(); }
});
test("duplicate unbound legacy callback cannot add an unqualified copy", web => {
  const b = boot(web, []);
  try { b.start(); const row = { von: "2026-01-01", bis: "2026-01-01", name: "Legacy national fixture", art: "public-holiday", nationwide: true };
    b.reply({ feiertage: [row] }); const before = b.entries(); b.reply({ feiertage: [row] }); assert.deepEqual(b.entries(), before); }
  finally { b.close(); }
});
test("location status counts matching cache without attributing a pending or past fetch", web => {
  const b = boot(web, [
    entry("saxon", { art: "public-holiday" }), entry("bavarian-school", { region: "DE-BY", regions: ["DE-BY"] }),
    entry("vienna", { country: "AT", region: "AT-9", regions: ["AT-9"] }),
    entry("unqualified", { country: "", region: "", regions: [] })
  ], { abgerufen: 1764000000000, jahre: [2025] });
  try {
    const d = b.w.document, status = () => d.querySelector("#ort-stand").textContent;
    const change = (selector, value) => {
      const select = d.querySelector(selector); select.value = value;
      select.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    };
    const before = b.entries();
    b.start();
    assert.equal(status(), "Retrieving holidays …");
    change("#ort-region", "DE-BY");
    assert.match(status(), /Bavaria.*\b1 holiday period\b/);
    assert.doesNotMatch(status(), /Retrieving|Retrieved|2025/);
    b.reply({ abrufbereiche: [scope("DE-SN", "public-holiday")] });
    assert.match(status(), /Bavaria.*\b1 holiday period\b/);
    assert.equal(d.querySelector("#ort-abrufen").disabled, false);
    change("#ort-land", "AT");
    assert.match(status(), /Additional information: 1/);
    assert.doesNotMatch(status(), /holiday period|Bavaria|Retrieved|2025/);
    change("#ort-region", "AT-9");
    assert.match(status(), /\b1 holiday period\b/);
    assert.doesNotMatch(status(), /Additional information|Bavaria|Retrieved|2025/);
    change("#ort-land", "");
    assert.equal(status(), "Choose a country first.");
    assert.deepEqual(b.entries(), before);
  } finally { b.close(); }
});

const france = (id, region, values = {}) => entry(id, { name: id, country: "FR", region, regions: [region], ...values });
test("France exposes verified subdivisions and explicitly keeps the unfiltered request", web => {
  const b = boot(web, [], { land: "FR", region: "", alleRegionen: true });
  try {
    const request = b.start();
    const d = b.w.document;
    assert.deepEqual([...d.querySelector("#ort-region").options].map(node => node.value),
      ["", "FR-ZA", "FR-ZB", "FR-ZC", "FR-CO", "FR-GP", "FR-GY", "FR-MQ", "FR-YT", "FR-RU", "FR-BL", "FR-MF", "FR-SP",
        "FR-GE-BR", "FR-GE-HR", "FR-GE-MO"]);
    assert.deepEqual([...d.querySelector("#ort-region").options].slice(-3).map(node => node.textContent),
      ["Bas-Rhin (67) · Zone B", "Haut-Rhin (68) · Zone B", "Moselle (57) · Zone B"]);
    assert.equal(d.querySelector("#ort-region").options[0].textContent, "All");
    assert.equal(d.querySelector("#ort-alle-regionen"), null);
    assert.deepEqual([request.land, request.region, request.regionen, request.regionErforderlich, request.ferien],
      ["FR", "", [], false, true]);
    b.reply({ abrufbereiche: [scope("", "school-holiday", 2026, "FR")] });
    assert.match(d.querySelector("#ort-stand").textContent, /coverage could not be confirmed for 2026/);
    const picker = d.querySelector("#ort-region");
    picker.value = "FR-ZB";
    const priorRequests = b.messages.filter(item => item.cmd === "feiertage").length;
    picker.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    assert.equal(b.messages.filter(item => item.cmd === "feiertage").length, priorRequests);
    assert.doesNotMatch(d.querySelector("#ort-stand").textContent, /could not be confirmed/);
    assert.equal(b.start().region, "FR-ZB");
  } finally { b.close(); }
});
// Refs #860: OpenHolidays FR, 2025–27. The request region is separate from the
// provider subdivisions. Neither local Public/FullDay date carries a comment.
const alsaceMoselle = ["FR-GE-BR", "FR-GE-HR", "FR-GE-MO"];
const goodFridays = ["2025-04-18", "2026-04-03", "2027-03-26"];
const frPublic = (region, day, name, regions = alsaceMoselle) => ({
  country: "FR", region, regions: [...regions], nationwide: !regions.length, art: "public-holiday",
  providerType: "Public", temporalScope: "FullDay", von: day, bis: day, name
});
const frLegalDates = app => plain(app.t.zeitKalenderProjektion().holidays).map(row => row.date).sort();
const localLaw = /Art(?:\.|icle)\s*L\s*3134-13/i;
for (const region of alsaceMoselle) {
  test(`${region}: Zone B school breaks, conditional Good Friday and local 26 December after reopening`, async web => {
    const b = boot(web, [], { land: "FR", region: "" }, undefined, 2025);
    try {
      b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-ort").click();
      const picker = b.w.document.querySelector("#ort-region");
      picker.value = region; picker.dispatchEvent(new b.w.Event("change", { bubbles: true }));
      const request = b.start(3), jahre = [2025, 2026, 2027];
      assert.deepEqual([request.land, request.region, request.regionen, request.ferien, request.jahre],
        ["FR", region, [], true, jahre]);
      const school = (von, bis, name, regions) => ({ country: "FR", region, regions, nationwide: false,
        art: "school-holiday", providerType: "School", temporalScope: "FullDay", von, bis, name });
      const feiertage = [
        school("2025-12-21", "2026-01-04", "Vacances de Noël", ["FR-ZB"]),
        school("2026-02-15", "2026-03-01", "Vacances d'hiver",
          ["FR-NO", "FR-PC", "FR-GE", "FR-BT", "FR-CV", "FR-PL", "FR-HF", "FR-ZB"]),
        school("2026-12-20", "2027-01-03", "Vacances de Noël", ["FR-ZB"]),
        ...jahre.flatMap((year, i) => [
          frPublic(region, goodFridays[i], i === 1 ? "Translated fixture" : "Vendredi saint"),
          frPublic(region, `${year}-07-14`, "Fête nationale", []),
          frPublic(region, `${year}-12-26`, "2ème jour de Noël")
        ])
      ];
      const raw = plain(feiertage);
      b.reply({ jahre, feiertage, abrufbereiche: jahre.flatMap(year =>
        ["school-holiday", "public-holiday"].map(art => scope(region, art, year, "FR"))) });
      function check(app) {
        const proof = plain(app.t.daten().einstellungen.ort.abrufNachweis);
        assert.deepEqual([proof.region, proof.offeneJahre, proof.offeneFeiertagsJahre], [region, jahre, jahre]);
        for (const date of ["2025-12-21", "2026-01-04", "2026-02-15", "2026-03-01", "2026-12-20", "2027-01-03"])
          assert.ok(app.t.feiertageAm(date, true).some(row => row.art === "school-holiday"), date);
        for (const date of goodFridays) {
          const stored = app.entries().find(row => row.von === date), source = raw.find(row => row.von === date);
          assert.deepEqual([stored.name, stored.providerType, stored.temporalScope, stored.regions, stored.comment || ""],
            [source.name, "Public", "FullDay", alsaceMoselle, ""]);
          const visible = app.t.feiertageAm(date, true);
          assert.equal(visible.length, 1, date);
          assert.match(visible[0].name, localLaw);
          assert.ok(visible[0].name.includes(source.name));
        }
        assert.deepEqual(frLegalDates(app), jahre.flatMap(year => [`${year}-07-14`, `${year}-12-26`]));
      }
      check(b);
      assert.match(b.w.document.querySelector("#ort-stand").textContent, /6 public holidays.*Additional information: 3/);
      const reopened = boot(web, [], {}, b.save(), 2025);
      try {
        check(reopened);
        reopened.t.zustand().kalender.tag = "2026-04-03";
        await reopened.t.wechsel("aufgaben"); await reopened.t.wechsel("kalender");
        const label = [...reopened.w.document.querySelectorAll(".wo-tag .wo-ft")]
          .find(node => node.textContent.includes("Translated fixture"));
        assert.ok(label);
        assert.match(label.textContent, localLaw);
        assert.doesNotMatch(label.title, /\(public holiday\)/);
        assert.ok(!label.closest(".wo-tag").classList.contains("feiertag"));
        assert.deepEqual(reopened.entries(), b.entries());
      } finally { reopened.close(); }
      assert.deepEqual(feiertage, raw);
    } finally { b.close(); }
  });

  test(`${region}: annual scopes cannot replace local dates on national or partial replies`, web => {
    const jahre = [2025, 2026, 2027];
    // A pre-existing single-department cache must work before the first fetch.
    const old = ["2025-12-26", "2025-04-18", "2026-12-26", "2027-03-26"].map(day =>
      ({ id: day, ...frPublic(region, day, `Cached ${day}`, [region]) }));
    const b = boot(web, old, { land: "FR", region, ferien: false }, undefined, 2025);
    try {
      const before = b.entries();
      for (const row of before) assert.deepEqual([row.name, row.providerType, row.temporalScope, row.comment || ""],
        [`Cached ${row.von}`, "Public", "FullDay", ""]);
      assert.match(b.t.feiertageAm("2025-04-18", true)[0].name, localLaw);
      assert.deepEqual(frLegalDates(b), ["2025-12-26", "2026-12-26"]);
      b.start(3);
      b.reply({ jahre, abrufbereiche: jahre.map(year => scope(region, "public-holiday", year, "FR")),
        feiertage: [...jahre.map(year => frPublic(region, `${year}-07-14`, "Fête nationale", [])),
          frPublic(region, "2026-04-03", "Vendredi saint"), frPublic(region, "2027-12-26", "2ème jour de Noël")] });
      assert.match(b.w.document.querySelector("#ort-stand").textContent,
        /Public holiday coverage could not be confirmed for 2025, 2026, 2027/);
      function check(app) {
        assert.deepEqual(plain(app.t.daten().einstellungen.ort.abrufNachweis.offeneFeiertagsJahre), jahre);
        for (const row of before) assert.deepEqual(find(app, row.id), row);
        for (const date of goodFridays) assert.match(app.t.feiertageAm(date, true)[0].name, localLaw);
        assert.deepEqual(frLegalDates(app), jahre.flatMap(year => [`${year}-07-14`, `${year}-12-26`]));
      }
      check(b);
      const reopened = boot(web, [], {}, b.save(), 2025);
      try { check(reopened); } finally { reopened.close(); }
    } finally { b.close(); }
  });
}

test("France: confirmed annual public coverage and independent school gaps", web => {
  const region = "FR-GE-MO", jahre = [2025, 2026, 2027];
  const movable = [["04-21", "05-29", "06-09"], ["04-06", "05-14", "05-25"], ["03-29", "05-06", "05-17"]];
  const dates = jahre.flatMap((year, i) =>
    ["01-01", "05-01", "05-08", "07-14", "08-15", "11-01", "11-11", "12-25", ...movable[i]]
      .map(day => `${year}-${day}`));
  const b = boot(web, [france("cached-school", region, { von: "2026-05-15", bis: "2026-05-15" })],
    { land: "FR", region }, undefined, 2025);
  try {
    b.start(3);
    b.reply({ jahre, feiertage: [
      ...dates.map(day => frPublic(region, day, "National", [])),
      ...goodFridays.map(day => frPublic(region, day, "Vendredi saint")),
      ...jahre.map(year => frPublic(region, `${year}-12-26`, "2ème jour de Noël")),
      ...evidence("FR", "FR-ZB", jahre)
    ], abrufbereiche: jahre.flatMap(year => ["school-holiday", "public-holiday"].map(art => scope(region, art, year, "FR"))) });
    const proof = plain(b.t.daten().einstellungen.ort.abrufNachweis);
    assert.deepEqual([proof.offeneFeiertagsJahre, proof.offeneJahre], [[], jahre]);
    assert.ok(find(b, "cached-school"));
    assert.deepEqual(frLegalDates(b), [...dates, ...jahre.map(year => `${year}-12-26`)].sort());
    const datum = goodFridays[1];
    const synced = ["Karfreitag", "Tag der Arbeit"].map((titel, id) => ({
      id: `fr-${id}`, sync: true, datum, titel, kategorien: "Public"
    }));
    const shown = b.t.feiertageAm(datum, true, new Map([[datum, synced]]));
    assert.equal(shown.length, 2);
    assert.ok(shown.some(row => localLaw.test(row.name)));
    assert.ok(shown.some(row => row.terminId === "fr-1"));
  } finally { b.close(); }
});

test("France: All and Zone B cannot certify or inherit the local public calendar", web => {
  const region = "FR-GE-BR", day = "2026-04-03";
  const probe = (id, code, art = "school-holiday") => france(id, code, { art, von: "2026-06-02", bis: "2026-06-02" });
  const b = boot(web, [
    { id: "friday", ...frPublic("", day, "Vendredi saint") },
    { id: "december", ...frPublic("", "2026-12-26", "2ème jour de Noël") },
    probe("department-school", region), probe("zone-school", "FR-ZB"), probe("parent-school", "FR-GE"),
    probe("zone-public", "FR-ZB", "public-holiday"), probe("parent-public", "FR-GE", "public-holiday")
  ], { land: "FR", region: "" });
  try {
    const before = b.entries(), ort = b.t.daten().einstellungen.ort;
    // FR normally normalizes the legacy flag away. Exercise the live guard too.
    for (const all of [false, true]) {
      ort.alleRegionen = all;
      assert.match(b.t.feiertageAm(day, true)[0].name, localLaw);
      assert.ok(!frLegalDates(b).includes(day));
      assert.ok(!frLegalDates(b).includes("2026-12-26"));
    }
    ort.alleRegionen = false;
    b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-ort").click();
    const choose = code => {
      const picker = b.w.document.querySelector("#ort-region");
      picker.value = code; picker.dispatchEvent(new b.w.Event("change", { bubbles: true }));
      return plain(b.t.feiertageAm("2026-06-02", true)).map(row => row.name).sort();
    };
    assert.deepEqual(choose(region), ["department-school", "zone-school"]);
    assert.deepEqual(frLegalDates(b), ["2026-12-26"]);
    assert.deepEqual(choose("FR-ZB"), ["zone-public", "zone-school"]);
    for (const date of [day, "2026-12-26"]) assert.equal(b.t.feiertageAm(date, true).length, 0);
    assert.deepEqual(frLegalDates(b), ["2026-06-02"]);
    assert.deepEqual(b.entries(), before);
    assert.equal(b.start().region, "FR-ZB");
    b.reply({ feiertage: [frPublic("FR-ZB", "2026-07-14", "Fête nationale", []), frPublic("FR-ZB", day, "Local")],
      abrufbereiche: [scope("FR-ZB", "public-holiday", 2026, "FR")] });
    assert.ok(!b.entries().some(row => row.name === "Local"));
    choose("");
    assert.equal(b.start().region, "");
    b.reply({ feiertage: [frPublic("", "2026-07-14", "Fête nationale", [])],
      abrufbereiche: [scope("", "public-holiday", 2026, "FR")] });
    // National coverage does not give the unfiltered query local deletion authority.
    assert.deepEqual(plain(b.t.daten().einstellungen.ort.abrufNachweis.offeneFeiertagsJahre), []);
    for (const id of ["friday", "december"]) assert.deepEqual(find(b, id), before.find(row => row.id === id));
  } finally { b.close(); }
});

test("France: the municipal condition is specific to the exact local Public/FullDay date", web => {
  const region = "FR-GE-MO", day = "2026-04-03";
  const b = boot(web, [
    frPublic(region, "2026-04-02", "Vendredi saint"),
    { ...frPublic(region, day, "Half"), temporalScope: "HalfDay" },
    { ...frPublic(region, day, "Optional"), providerType: "Optional" },
    { ...frPublic(region, day, "Period"), bis: "2026-04-04" },
    frPublic(region, day, "National", []), frPublic("FR-CO", day, "Corsica", ["FR-CO"])
  ], { land: "FR", region });
  try {
    for (const date of ["2026-04-02", day])
      for (const row of b.t.feiertageAm(date, true)) assert.doesNotMatch(row.name, localLaw);
    assert.deepEqual(frLegalDates(b), ["2026-04-02", day, day, "2026-04-04"]);
    b.t.daten().einstellungen.ort.region = "FR-CO";
    assert.deepEqual(plain(b.t.feiertageAm(day, true)).map(row => row.name).sort(), ["Corsica", "National"]);
    assert.deepEqual(frLegalDates(b), [day, day]);
  } finally { b.close(); }
});

// Refs #860: Saint-Pierre-et-Miquelon. DNE and the local school calendar
// distinguish the 2025 autumn holidays from the 2026 end-of-lessons marker.
for (const { year, disputed, corrected, valid } of [
  { year: 2025,
    disputed: { providerType: "School", name: "Vacances de la Toussaint",
      von: "2025-10-19", bis: "2025-11-02", ferienPeriodenId: "9471216a-b4be-4b8c-94b8-3a9d8fe50d62" },
    corrected: { von: "2025-10-22", bis: "2025-11-02" },
    valid: { von: "2025-02-23", bis: "2025-03-09", name: "Vacances d'hiver" } },
  { year: 2026,
    disputed: { providerType: "EndOfLessons", name: "Fin des cours", von: "2026-07-04", bis: "2026-07-04" },
    corrected: { von: "2026-07-02", bis: "2026-07-02" },
    valid: { von: "2025-12-21", bis: "2026-01-04", name: "Vacances de Noël" } }
]) {
  const region = "FR-SP", options = { land: "FR", region };
  const base = { country: "FR", region, regions: [region], nationwide: false, art: "school-holiday",
    temporalScope: "FullDay", providerType: "School" };
  const wrong = { ...base, ...disputed };
  const cached = france("cached", region, { von: `${year}-06-10`, bis: `${year}-06-12` });
  const abrufbereiche = [scope(region, "school-holiday", year, "FR")];
  test(`France overseas ${year} FR-SP: a lone disputed ${wrong.providerType} row supplies no correction`, web => {
    const b = boot(web, [cached], options, undefined, year);
    try {
      const before = b.entries();
      b.start();
      b.reply({ feiertage: [wrong], abrufbereiche });
      assert.deepEqual(b.entries(), before);
    } finally { b.close(); }
  });
  test(`France overseas ${year} FR-SP: keep partial results and accept a corrected ${wrong.providerType} reply`, web => {
    const b = boot(web, [cached], options, undefined, year);
    try {
      const before = find(b, "cached"), request = b.start();
      assert.deepEqual([request.land, request.region, request.jahre], ["FR", region, [year]]);
      const published = [...evidence("FR", region, [year]), { ...base, ...valid }];
      b.reply({ feiertage: [...published, wrong], abrufbereiche });
      function check(app, complete) {
        const proof = plain(app.t.daten().einstellungen.ort.abrufNachweis);
        assert.deepEqual([proof.region, proof.offeneJahre], [region, complete ? [] : [year]]);
        assert.deepEqual(find(app, "cached"), complete ? undefined : before);
        const periods = rows => rows.map(row => [row.von, row.bis, row.regions, row.providerType,
          row.temporalScope, row.ferienPeriodenId]).sort(([a], [b]) => a.localeCompare(b));
        const expected = complete ? [...published, { ...wrong, ...corrected }] : published;
        assert.deepEqual(periods(app.entries().filter(row => row.id !== "cached")), periods(expected));
      }
      check(b, false);
      const reopened = boot(web, [], {}, b.save(), year);
      try {
        check(reopened, false);
        reopened.start();
        reopened.reply({ feiertage: [...published, { ...wrong, ...corrected }], abrufbereiche });
        check(reopened, true);
      } finally { reopened.close(); }
    } finally { b.close(); }
  });
  test(`France overseas ${year} All: restrict the ${wrong.providerType} exclusion to FR-SP and exact dates`, web => {
    const b = boot(web, [], { land: "FR", region: "" }, undefined, year);
    try {
      assert.equal(b.start().region, "");
      const row = { ...base, region: "", providerType: wrong.providerType, von: wrong.von, bis: wrong.bis };
      const mixed = { ...row, name: "Mixed", regions: [region, "FR-MQ"] };
      const controls = [
        { ...row, name: "Other islands", regions: ["FR-GP", "FR-YT"] },
        { ...row, name: "Other type", providerType: year === 2026 ? "School" : "EndOfLessons" },
        { ...row, name: "Back to school", providerType: "BackToSchool" },
        { ...row, name: "Half day", temporalScope: "HalfDay" },
        { ...row, name: "Earlier start", von: year === 2026 ? "2026-07-03" : "2025-10-18" },
        { ...row, name: "Later end", bis: year === 2026 ? "2026-07-05" : "2025-11-03" }
      ];
      b.reply({ feiertage: [{ ...row, name: "Single" }, { ...row, name: "Short", regions: ["SP"] },
        mixed, ...controls] });
      const rows = b.entries();
      const details = list => list.map(item => [item.name, item.von, item.bis, item.regions, item.providerType, item.temporalScope])
        .sort(([a], [b]) => a.localeCompare(b));
      assert.deepEqual(details(rows), details([{ ...mixed, regions: ["FR-MQ"] }, ...controls]));
      assert.equal(rows.find(item => item.name === "Mixed").region, "FR-MQ");
    } finally { b.close(); }
  });
}

// Refs #860: OpenHolidays SchoolHolidays, FR-GY, 2025. The ministry's
// calendrier scolaire (Guyane, 2024-2025) places the Easter break between
// the end of classes on 17 April and the return on 5 May, not across 402 days.
// Native replies carry the requested region separately from the subdivisions.
for (const region of ["FR-GY", ""]) test(`Guyane 2025 (${region || "All"}): reject the spurious Easter period without certifying the school year`, web => {
  const school = (von, bis, name, ferienPeriodenId) => ({
    country: "FR", region, regions: ["FR-GY"], nationwide: false, art: "school-holiday",
    providerType: "School", temporalScope: "FullDay", von, bis, name, ferienPeriodenId
  });
  const wrong = school("2024-03-29", "2025-05-04", region ? "Vacances de Pâques" : "Translated fixture",
    "833e17c3-66f2-4033-add3-c9a2b6952c4b");
  const valid = [
    school("2024-12-22", "2025-01-05", "Vacances de Noël", "6ebd98de-d268-444a-aa0b-095126667231"),
    school("2025-02-23", "2025-03-09", "Vacances de Carnaval", "f1933413-51eb-46c2-b830-32898d506128"),
    school("2025-04-18", "2025-05-04", "Vacances de Pâques", "728b1ba8-12d1-4401-b86b-aae4fcd9d68e"),
    school("2025-12-21", "2026-01-04", "Vacances de Noël", "0ba23aaf-90ac-40af-a9ec-63fd5adf86bb")
  ];
  const national = { country: "FR", region, regions: [], nationwide: true, art: "public-holiday",
    providerType: "Public", temporalScope: "FullDay", von: "2025-07-14", bis: "2025-07-14", name: "Fête nationale" };
  const abrufbereiche = ["school-holiday", "public-holiday"].map(art => scope(region, art, 2025, "FR"));
  const book = { einstellungen: { ort: { land: "FR", region, ferien: true, feiertage: true } },
    feiertage: ["FR-GY", "FR-CO"].map(code => france(`cached-${code}`, code, { von: "2025-06-02", bis: "2025-06-03" })),
    termine: [{ id: "private", datum: "2025-03-19", zeit: "10:00", titel: "Vacances de Pâques", notiz: "Private" }] };
  const b = boot(web, [], {}, book, 2025);
  try {
    const cached = b.entries(), appointments = plain(b.t.daten().termine);
    const request = b.start();
    assert.deepEqual([request.land, request.region, request.regionen, request.ferien, request.jahre], ["FR", region, [], true, [2025]]);
    b.reply({ feiertage: [wrong, ...valid, national], abrufbereiche });
    function check(app) {
      const rows = app.entries(), proof = plain(app.t.daten().einstellungen.ort.abrufNachweis);
      assert.ok(!rows.some(row => row.von === "2024-03-29" && row.bis === "2025-05-04"), "No 402-day Easter break");
      assert.deepEqual([proof.region, proof.offeneJahre, proof.offeneFeiertagsJahre], [region, [2025], []]);
      for (const old of cached) assert.deepEqual(find(app, old.id), old);
      assert.deepEqual(rows.filter(row => row.ferienPeriodenId).map(row => [row.ferienPeriodenId, row.von, row.bis, row.regions]),
        valid.map(row => [row.ferienPeriodenId, row.von, row.bis, ["FR-GY"]]));
      assert.equal(rows.length, cached.length + valid.length + 1);
      for (const day of ["2024-03-29", "2025-03-19", "2025-04-17", "2025-05-05"])
        assert.equal(app.t.feiertageAm(day, true).length, 0, day);
      for (const day of ["2025-01-01", "2025-03-03", "2025-04-18", "2025-05-04", "2025-12-31"])
        assert.ok(app.t.feiertageAm(day, true).some(row => row.art === "school-holiday"), day);
      assert.ok(app.t.feiertageAm("2025-07-14", true).some(row => row.art === "public-holiday" && row.providerType === "Public"));
      assert.deepEqual(plain(app.t.zeitKalenderProjektion().holidays).map(row => row.date), ["2025-07-14"]);
      assert.deepEqual(plain(app.t.daten().termine), appointments);
      assert.deepEqual(plain(app.t.termineAm("2025-03-19", true)).map(row => row.id), ["private"]);
    }
    check(b);
    assert.match(b.w.document.querySelector("#ort-stand").textContent, /School holiday coverage could not be confirmed for 2025/);
    const reopened = boot(web, [], {}, b.save(), 2025);
    try {
      check(reopened);
      if (region) {
        // The very same edge evidence without the bad row must permit replacement.
        reopened.start();
        reopened.reply({ feiertage: [...valid, national], abrufbereiche });
        assert.equal(find(reopened, "cached-FR-GY"), undefined);
        assert.deepEqual(find(reopened, "cached-FR-CO"), cached[1]);
        assert.deepEqual(plain(reopened.t.daten().einstellungen.ort.abrufNachweis.offeneJahre), []);
      }
    } finally { reopened.close(); }
  } finally { b.close(); }
});
test("France: synthetic controls keep other regions, equally long periods and half days", web => {
  const b = boot(web, [], { land: "FR", region: "" }, undefined, 2025);
  try {
    b.start();
    const base = { country: "FR", region: "", regions: ["FR-GY"], nationwide: false, art: "school-holiday",
      providerType: "School", temporalScope: "FullDay", von: "2024-03-29", bis: "2025-05-04" };
    b.reply({ feiertage: [
      { ...base, name: "Translated", regions: ["GY"] },
      { ...base, name: "Mixed", regions: ["FR-GY", "FR-MQ"] },
      { ...base, name: "Other region", regions: ["FR-CO"] },
      { ...base, name: "Shifted", von: "2024-03-30", bis: "2025-05-05" },
      { ...base, name: "Half day", temporalScope: "HalfDay" }
    ] });
    assert.deepEqual(b.entries().map(row => row.name).sort(), ["Half day", "Mixed", "Other region", "Shifted"]);
    const mixed = b.entries().find(row => row.name === "Mixed");
    assert.deepEqual([mixed.region, mixed.regions], ["FR-MQ", ["FR-MQ"]]);
  } finally { b.close(); }
});
// Refs #860: Académie de Guadeloupe, Easter 2026. OpenHolidays returns both
// periods with the same three subdivisions even for each individual request.
const guadeloupeRegions = ["FR-MF", "FR-BL", "FR-GP"];
const easter2026 = { country: "FR", region: "", regions: guadeloupeRegions, nationwide: false,
  art: "school-holiday", providerType: "School", temporalScope: "FullDay", name: "Vacances de Pâques",
  von: "2026-04-18", bis: "2026-05-04" };
for (const region of [...guadeloupeRegions, ""]) test(`Guadeloupe 2026 (${region || "All"}): keep only the first Easter break and protect the cache`, web => {
  const valid = { ...easter2026, region, von: "2026-04-03", bis: "2026-04-19",
    ferienPeriodenId: "280bc9e5-939e-4100-b35f-4ba1737c8ffe" };
  const wrong = { ...easter2026, region, ferienPeriodenId: "e0c1d64e-3010-4a5d-a489-1eb4cc8eea3d" };
  // Synthetic edge evidence would otherwise allow replacement of the local cache.
  const clean = [...evidence("FR", region), valid];
  const abrufbereiche = (region ? [region] : guadeloupeRegions)
    .map(code => scope(code, "school-holiday", 2026, "FR"));
  const b = boot(web, guadeloupeRegions.map(code => france(`cached-${code}`, code)), { land: "FR", region });
  try {
    const cached = b.entries(), request = b.start();
    assert.deepEqual([request.land, request.region, request.jahre], ["FR", region, [2026]]);
    b.reply({ feiertage: [...clean, wrong], abrufbereiche });
    function check(app) {
      const rows = app.entries();
      assert.ok(!rows.some(row => row.von === wrong.von && row.bis === wrong.bis));
      assert.deepEqual(rows.filter(row => row.ferienPeriodenId).map(row => [row.ferienPeriodenId, row.von, row.bis, row.regions]),
        [[valid.ferienPeriodenId, valid.von, valid.bis, guadeloupeRegions]]);
      for (const day of ["2026-04-03", "2026-04-18", "2026-04-19"])
        assert.equal(app.t.feiertageAm(day, true).length, 1, day);
      for (const day of ["2026-04-02", "2026-04-20", "2026-05-04"])
        assert.equal(app.t.feiertageAm(day, true).length, 0, day);
      for (const old of cached) assert.deepEqual(find(app, old.id), old);
      assert.deepEqual(plain(app.t.daten().einstellungen.ort.abrufNachweis.offeneJahre), [2026]);
    }
    check(b);
    const reopened = boot(web, [], {}, b.save());
    try {
      check(reopened);
      if (region) {
        reopened.start();
        reopened.reply({ feiertage: clean, abrufbereiche });
        assert.equal(find(reopened, `cached-${region}`), undefined);
        assert.deepEqual(plain(reopened.t.daten().einstellungen.ort.abrufNachweis.offeneJahre), []);
      }
    } finally { reopened.close(); }
  } finally { b.close(); }
});
test("France 2026: restrict the Easter exclusion to the affected subdivisions and exact School/FullDay dates", web => {
  const b = boot(web, [], { land: "FR", region: "" });
  try {
    b.start();
    const base = { ...easter2026, regions: ["FR-GP"] };
    b.reply({ feiertage: [
      ...guadeloupeRegions.map(code => ({ ...base, name: `Single ${code}`, regions: [code] })),
      { ...easter2026, name: "Mixed", regions: ["FR-GP", "FR-MQ", "FR-BL", "FR-MF"] },
      { ...easter2026, name: "Translated", regions: ["GP", "BL", "MF"] },
      { ...base, name: "Other region", regions: ["FR-CO"] },
      { ...base, name: "Earlier start", von: "2026-04-17" },
      { ...base, name: "Earlier end", bis: "2026-05-03" },
      { ...base, name: "Half day", temporalScope: "HalfDay" },
      { ...base, name: "School marker", providerType: "BackToSchool" },
      { ...base, name: "Public", art: "public-holiday", providerType: "Public" }
    ] });
    const rows = b.entries(), mixed = rows.find(row => row.name === "Mixed");
    assert.deepEqual(rows.map(row => row.name).sort(),
      ["Earlier end", "Earlier start", "Half day", "Mixed", "Other region", "Public", "School marker"]);
    assert.deepEqual([mixed.region, mixed.regions, mixed.von, mixed.bis], ["FR-MQ", ["FR-MQ"], "2026-04-18", "2026-05-04"]);
  } finally { b.close(); }
});
// Refs #860: OpenHolidays supplied only the disputed spring break in each
// region. The DNE and regional dates below model a later corrected reply.
const overseas2026 = [
  { region: "FR-MQ", ferienPeriodenId: "9c0b1813-6eb9-4dd1-b513-50968c8f52d1",
    von: "2026-03-28", bis: "2026-04-12", corrected: ["2026-04-03", "2026-04-19"],
    winter: ["2026-02-08", "2026-02-22"] },
  { region: "FR-YT", ferienPeriodenId: "0819ffc2-a68a-42df-8248-6be150bf6c0a",
    von: "2026-04-26", bis: "2026-05-11", corrected: ["2026-05-01", "2026-05-17"],
    winter: ["2026-03-02", "2026-03-08"] }
];
for (const { region, ferienPeriodenId, von, bis, corrected, winter } of overseas2026) {
  const wrong = { country: "FR", region, regions: [region], nationwide: false, art: "school-holiday",
    providerType: "School", temporalScope: "FullDay", name: "Vacances de Pâques", ferienPeriodenId, von, bis };
  const abrufbereiche = [scope(region, "school-holiday", 2026, "FR")];
  test(`France overseas 2026 ${region}: a lone rejected row creates no replacement`, web => {
    const b = boot(web, [france("cached", region)], { land: "FR", region });
    try {
      const before = b.entries();
      b.start();
      b.reply({ feiertage: [wrong], abrufbereiche });
      assert.deepEqual(b.entries(), before);
    } finally { b.close(); }
  });
  test(`France overseas 2026 ${region}: preserve the cache until a corrected follow-up arrives`, web => {
    const published = [...evidence("FR", region), france("Winter", region, {
      providerType: "School", temporalScope: "FullDay", von: winter[0], bis: winter[1] })];
    const b = boot(web, [france("cached", region)], { land: "FR", region });
    try {
      const cached = find(b, "cached"), request = b.start();
      assert.deepEqual([request.land, request.region, request.jahre], ["FR", region, [2026]]);
      b.reply({ feiertage: [...published, wrong], abrufbereiche });
      function check(app, correction) {
        const proof = plain(app.t.daten().einstellungen.ort.abrufNachweis);
        assert.deepEqual([proof.region, proof.offeneJahre], [region, correction ? [] : [2026]]);
        assert.deepEqual(find(app, "cached"), correction ? undefined : cached);
        const periods = rows => rows.map(row => [row.von, row.bis, row.regions, row.ferienPeriodenId])
          .sort(([a], [b]) => a.localeCompare(b));
        assert.deepEqual(periods(app.entries().filter(row => row.id !== "cached")),
          periods(correction ? [...published, correction] : published));
        for (const day of corrected) assert.equal(app.t.feiertageAm(day, true).length, correction ? 1 : 0, day);
        assert.equal(app.t.feiertageAm(von, true).length, 0, von);
      }
      check(b);
      const reopened = boot(web, [], {}, b.save());
      try {
        check(reopened);
        const correction = { ...wrong, von: corrected[0], bis: corrected[1] };
        reopened.start();
        reopened.reply({ feiertage: [...published, correction], abrufbereiche });
        check(reopened, correction);
      } finally { reopened.close(); }
    } finally { b.close(); }
  });
}
test("France overseas 2026 All: remove only the exact School/FullDay pair from mixed regions", web => {
  const b = boot(web, [], { land: "FR", region: "" });
  try {
    assert.equal(b.start().region, "");
    const feiertage = [], expected = [];
    for (const { region, von, bis } of overseas2026) {
      const other = region === "FR-MQ" ? "FR-YT" : "FR-MQ";
      const base = { country: "FR", region: "", regions: [region], nationwide: false,
        art: "school-holiday", providerType: "School", temporalScope: "FullDay", von, bis };
      const mixed = { ...base, name: `Mixed ${region}`, regions: [region, other] };
      const controls = [
        { ...base, name: `Other ${region}`, regions: ["FR-CO"] },
        { ...base, name: `Start ${region}`, von: region === "FR-MQ" ? "2026-03-29" : "2026-04-27" },
        { ...base, name: `End ${region}`, bis: region === "FR-MQ" ? "2026-04-13" : "2026-05-12" },
        { ...base, name: `Half ${region}`, temporalScope: "HalfDay" },
        { ...base, name: `Marker ${region}`, providerType: "BackToSchool" },
        { ...base, name: `Public ${region}`, art: "public-holiday", providerType: "Public" }
      ];
      feiertage.push({ ...base, name: `Single ${region}` },
        { ...base, name: `Short ${region}`, regions: [region.slice(3)] }, mixed, ...controls);
      expected.push({ ...mixed, region: other, regions: [other] }, ...controls);
    }
    b.reply({ feiertage });
    const details = rows => rows.map(row => [row.name, row.von, row.bis, row.regions, row.art, row.providerType, row.temporalScope])
      .sort(([a], [b]) => a.localeCompare(b));
    const rows = b.entries();
    assert.deepEqual(details(rows), details(expected));
    for (const row of rows.filter(item => item.name.startsWith("Mixed ")))
      assert.equal(row.region, row.regions[0]);
  } finally { b.close(); }
});
test("French incomplete school year merges its verified periods and preserves old dates", web => {
  const b = boot(web, [france("old-corsica-autumn", "FR-CO"), france("other-zone", "FR-ZA")],
    { land: "FR", region: "FR-CO" });
  try {
    b.start();
    b.reply({ feiertage: [france("published-term", "FR-CO", { von: "2026-02-01", bis: "2026-02-14" })],
      abrufbereiche: [scope("FR-CO", "school-holiday", 2026, "FR")] });
    assert.ok(find(b, "old-corsica-autumn") && find(b, "other-zone"));
    assert.ok(b.entries().some(item => item.name === "published-term"));
    assert.match(b.w.document.querySelector("#ort-stand").textContent, /coverage could not be confirmed for 2026/);
  } finally { b.close(); }
});
// Refs #860: synthetic native School/FullDay replies. Use the pupils' days off,
// including both ends of each break. Adjacent years share one Christmas row.
const frZones = ["FR-ZA", "FR-ZB", "FR-ZC"];
function frZonePeriods(region, year, fromAscension = false) {
  const period = (name, von, bis) => france(`${name}-${year}`, region, {
    von, bis, providerType: "School", temporalScope: "FullDay"
  });
  const local = (name, start, end) => period(name, `${year}-${start}`, `${year}-${end}`);
  if (year === 2025) {
    const [winter, spring] = {
      "FR-ZA": [["02-23", "03-09"], ["04-20", "05-04"]],
      "FR-ZB": [["02-09", "02-23"], ["04-06", "04-21"]],
      "FR-ZC": [["02-16", "03-02"], ["04-13", "04-27"]]
    }[region];
    return {
      start: period("winter-start", "2024-12-22", "2025-01-05"),
      winter: local("winter", ...winter), spring: local("spring", ...spring),
      bridge: local("bridge", fromAscension ? "05-29" : "05-30", "06-01"),
      summer: local("summer", "07-06", "08-31"), autumn: local("autumn", "10-19", "11-02"),
      end: period("winter-end", "2025-12-21", "2026-01-04")
    };
  }
  assert.equal(year, 2026);
  const [winter, spring] = {
    "FR-ZA": [["02-08", "02-22"], ["04-05", "04-19"]],
    "FR-ZB": [["02-15", "03-01"], ["04-12", "04-26"]],
    "FR-ZC": [["02-22", "03-08"], ["04-19", "05-03"]]
  }[region];
  return {
    start: period("winter-start", "2025-12-21", "2026-01-04"),
    winter: local("winter", ...winter), spring: local("spring", ...spring),
    bridge: local("bridge", fromAscension ? "05-14" : "05-15", "05-17"),
    summer: local("summer", "07-05", "08-31"), autumn: local("autumn", "10-18", "11-01"),
    end: period("winter-end", "2026-12-20", "2027-01-03")
  };
}
function frZoneCase(region, label, years, open, feiertage) {
  test(`France school zone ${region}: ${label}`, web => {
    const old = years.flatMap(year => frZones.map(code => france(`cached-${code}-${year}`, code,
      { von: `${year}-06-10`, bis: `${year}-06-12` })));
    const b = boot(web, old, { land: "FR", region: "" }, undefined, years[0]);
    try {
      b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-ort").click();
      const picker = b.w.document.querySelector("#ort-region");
      picker.value = region; picker.dispatchEvent(new b.w.Event("change", { bubbles: true }));
      const request = b.start(years.length), cached = b.entries();
      assert.deepEqual([request.land, request.region, request.regionen, request.ferien, request.jahre],
        ["FR", region, [], true, years]);
      assert.equal(cached.length, old.length);
      const retained = cached.filter(row => row.region !== region || open.includes(Number(row.von.slice(0, 4))));
      const dates = rows => rows.map(row => [row.von, row.bis, row.regions, row.art, row.providerType, row.temporalScope])
        .sort(([a], [b]) => a.localeCompare(b));
      const expected = dates(feiertage.filter(row => row.regions.includes(region)));
      b.reply({ jahre: years, feiertage: plain(feiertage),
        abrufbereiche: years.map(year => scope(region, "school-holiday", year, "FR")) });
      function check(app) {
        const proof = plain(app.t.daten().einstellungen.ort.abrufNachweis);
        assert.deepEqual([proof.region, proof.offeneJahre], [region, open]);
        const rows = app.entries();
        assert.deepEqual(rows.filter(row => row.id.startsWith("cached-")), retained);
        assert.deepEqual(dates(rows.filter(row => !row.id.startsWith("cached-"))), expected);
      }
      check(b);
      const reopened = boot(web, [], {}, b.save(), years[0]);
      try { check(reopened); } finally { reopened.close(); }
    } finally { b.close(); }
  });
}
for (const region of frZones) {
  const first = frZonePeriods(region, 2025, region === "FR-ZB");
  const second = frZonePeriods(region, 2026, region === "FR-ZC");
  delete second.start; // already present as first.end
  // Synthetic 2027 edge control only; the January edge is second.end.
  const december = france("winter-end-2027", region, { von: "2027-12-19", bis: "2028-01-02",
    providerType: "School", temporalScope: "FullDay" });
  frZoneCase(region, "replace only 2025 and 2026, merge 2027 despite both edges",
    [2025, 2026, 2027], [2027], [...Object.values(first), ...Object.values(second), december]);
  delete first.bridge;
  delete second.bridge;
  frZoneCase(region, "missing Ascension bridges in 2025 and 2026 preserve both years",
    [2025, 2026], [2025, 2026], [...Object.values(first), ...Object.values(second)]);
}
{
  const a = frZonePeriods("FR-ZA", 2026);
  a.bridge.regions = ["FR-ZB"];
  frZoneCase("FR-ZA", "only the neighbouring zone supplies the bridge", [2026], [2026], Object.values(a));

  const b25 = frZonePeriods("FR-ZB", 2025), b26 = frZonePeriods("FR-ZB", 2026);
  delete b26.start;
  b25.bridge.bis = b25.bridge.von;
  b26.bridge.providerType = "EndOfLessons";
  frZoneCase("FR-ZB", "a single day in 2025 and EndOfLessons in 2026 cannot prove the bridge",
    [2025, 2026], [2025, 2026], [...Object.values(b25), ...Object.values(b26)]);

  const c25 = frZonePeriods("FR-ZC", 2025), c26 = frZonePeriods("FR-ZC", 2026);
  delete c26.start;
  c25.summer.bis = "2025-08-28";
  delete c26.winter;
  frZoneCase("FR-ZC", "shorter teacher summer in 2025 and missing winter in 2026 despite both edges",
    [2025, 2026], [2025, 2026], [...Object.values(c25), ...Object.values(c26)]);
}
test("French nationwide public holidays remain applicable and full school response replaces only its subdivision", web => {
  const national = france("national-holiday", "", { art: "public-holiday", nationwide: true, regions: [] });
  const b = boot(web, [france("outdated-zone-a", "FR-ZA"), france("other-zone", "FR-ZB")], { land: "FR", region: "FR-ZA" });
  try {
    b.start();
    const periods = frZonePeriods("FR-ZA", 2026);
    for (const edge of [periods.start, periods.end]) edge.regions = ["FR-ZA", "FR-ZB"];
    b.reply({ feiertage: [
      ...Object.values(periods), national
    ], abrufbereiche: [scope("FR-ZA", "school-holiday", 2026, "FR"), scope("FR-ZA", "public-holiday", 2026, "FR")] });
    assert.equal(find(b, "outdated-zone-a"), undefined);
    assert.ok(find(b, "other-zone"));
    assert.ok(b.t.feiertageAm(national.von, true).some(item => item.name === national.name));
    assert.doesNotMatch(b.w.document.querySelector("#ort-stand").textContent, /could not be confirmed/);
    const reopened = boot(web, [], {}, b.save());
    try { assert.deepEqual(reopened.entries(), b.entries()); } finally { reopened.close(); }
  } finally { b.close(); }
});
for (const wrong of [
  { feiertage: [france("wrong-subdivision", "FR-ZB")] },
  { feiertage: [france("wrong-country", "BE-FR", { country: "BE" })] },
  { jahre: [2027] }
]) test(`French misplaced response retains cache and status: ${JSON.stringify(wrong)}`, web => {
  const b = boot(web, [france("old", "FR-ZA")], { land: "FR", region: "FR-ZA" });
  try {
    const before = b.entries(), settings = plain(b.t.daten().einstellungen.ort);
    b.start();
    b.reply({ abrufbereiche: [scope("FR-ZA", "school-holiday", 2026, "FR")], ...wrong });
    assert.deepEqual(b.entries(), before);
    assert.deepEqual(plain(b.t.daten().einstellungen.ort), settings);
    assert.equal(b.w.document.querySelector("#ort-stand").textContent, "Retrieval failed.");
  } finally { b.close(); }
});

for (const [land, region, other, administrative, groups] of [
  ["BE", "BE-FR", "BE-NL", "BE-WAL", ["BE-DE", "BE-FR", "BE-NL"]],
  ["NL", "NL-NO", "NL-MI", "NL-NH", ["NL-NO", "NL-MI", "NL-ZU"]]
]) {
  const groupRow = (id, code = region, values = {}) => entry(id, { name: id, country: land, region: code, regions: [code], ...values });
  const national = id => groupRow(id, "", { art: "public-holiday", nationwide: true, regions: [] });
  const local = id => groupRow(id, administrative, { art: "public-holiday" });
  const coverage = [scope("", "public-holiday", 2026, land), scope(region, "school-holiday", 2026, land)];
  test(`${land}: normal group picker and deliberate unfiltered request`, web => {
    const b = boot(web, [], { land, region: "", alleRegionen: true });
    try {
      const request = b.start(), d = b.w.document;
      assert.deepEqual([...d.querySelector("#ort-region").options].map(node => node.value), ["", ...groups]);
      assert.equal(d.querySelector("#ort-alle-regionen"), null);
      assert.deepEqual([request.region, request.regionen, request.regionErforderlich], ["", [], false]);
      b.reply({});
      const picker = d.querySelector("#ort-region");
      picker.value = region; picker.dispatchEvent(new b.w.Event("change", { bubbles: true }));
      assert.equal(b.messages.filter(item => item.cmd === "feiertage").length, 1);
      assert.equal(b.start().region, region);
    } finally { b.close(); }
  });
  test(`${land}: a selected group replaces only its term dates and the national public calendar`, web => {
    const b = boot(web, [groupRow("old-school"), groupRow("other-school", other), national("old-national"), local("old-local")], { land, region });
    try {
      b.start();
      b.reply({ abrufbereiche: coverage, feiertage: [
        groupRow("new-school", region, { regions: [region, other] }),
        groupRow("winter-start", region, { von: "2025-12-22", bis: "2026-01-04" }),
        groupRow("winter-end", region, { von: "2026-12-21", bis: "2027-01-04" }),
        national("new-national"), local("new-local") ] });
      assert.ok(find(b, "other-school") && find(b, "old-local"));
      assert.equal(find(b, "old-school"), undefined);
      assert.equal(find(b, "old-national"), undefined);
      assert.deepEqual(b.entries().find(item => item.name === "new-school").regions, [region]);
      assert.ok(b.entries().some(item => item.name === "new-national"));
      assert.ok(!b.entries().some(item => item.name === "new-local"));
      assert.ok(b.t.feiertageAm("2026-10-12", true).some(item => item.name === "new-national"));
      const reopened = boot(web, [], {}, b.save());
      try { assert.deepEqual(reopened.entries(), b.entries()); } finally { reopened.close(); }
    } finally { b.close(); }
  });
  test(`${land}: a missing or wrong school group cannot erase dates or block the national calendar`, web => {
    const b = boot(web, [groupRow("old-school"), national("old-national")], { land, region });
    try {
      b.start();
      b.reply({ abrufbereiche: coverage, feiertage: [groupRow("wrong-school", other), national("new-national")] });
      assert.ok(find(b, "old-school"));
      assert.equal(find(b, "old-national"), undefined);
      assert.ok(b.entries().some(item => item.name === "new-national"));
      assert.ok(!b.entries().some(item => item.name === "wrong-school"));
      assert.match(b.w.document.querySelector("#ort-stand").textContent, /1 public holiday.*could not be confirmed for 2026/);
      b.start();
      b.reply({ abrufbereiche: coverage, feiertage: [groupRow("first-term", region, { von: "2025-12-22", bis: "2026-01-04" })] });
      assert.ok(find(b, "old-school"));
      assert.ok(b.entries().some(item => item.name === "first-term"));
      b.start();
      b.reply({ abrufbereiche: coverage, feiertage: [] });
      assert.ok(find(b, "old-school"));
      assert.ok(b.entries().some(item => item.name === "new-national"));
    } finally { b.close(); }
  });
}

test("only unconfirmed requested years are shown and an offline retry never rewrites the cache", web => {
  const b = boot(web, [], { land: "NL", region: "NL-NO" }), d = b.w.document;
  const group = (id, von, bis) => entry(id, { country: "NL", region: "NL-NO", regions: ["NL-NO"], von, bis, name: id });
  const status = () => d.querySelector("#ort-stand").textContent;
  try {
    b.start(2);
    b.reply({ jahre: [2026, 2027], abrufbereiche: [
      scope("NL-NO", "school-holiday", 2026, "NL"), scope("NL-NO", "school-holiday", 2027, "NL")
    ], feiertage: [group("winter-2025", "2025-12-20", "2026-01-04"), group("winter-2026", "2026-12-20", "2027-01-04")] });
    assert.match(status(), /coverage could not be confirmed for 2027\.$/);
    const cache = b.entries(), settings = plain(b.t.daten().einstellungen.ort);
    const school = d.querySelector("#ort-ferien");
    school.click();
    assert.doesNotMatch(status(), /School holiday coverage/);
    assert.match(status(), /Public holiday coverage could not be confirmed for 2026, 2027\./);
    school.click();
    assert.match(status(), /School holiday coverage could not be confirmed for 2027\.$/);
    assert.match(status(), /Public holiday coverage could not be confirmed for 2026, 2027\./);
    const reopened = boot(web, [], {}, b.save());
    try {
      reopened.t.oeffneEinstellungen();
      reopened.w.document.querySelector("#einst-tab-ort").click();
      const restoredStatus = reopened.w.document.querySelector("#ort-stand").textContent;
      assert.match(restoredStatus, /Public holiday coverage could not be confirmed for 2026, 2027\./);
      assert.match(restoredStatus, /School holiday coverage could not be confirmed for 2027\.$/);
      assert.deepEqual(reopened.entries(), cache);
    } finally { reopened.close(); }
    b.start(2);
    b.reply({ fehler: "Offline fixture" });
    assert.equal(status(), "Retrieval failed.");
    assert.deepEqual(b.entries(), cache);
    assert.deepEqual(plain(b.t.daten().einstellungen.ort), settings);
  } finally { b.close(); }
});

test("CZ national response preserves the school cache and hides district holidays after reopening", async web => {
  const school = (id, region, von, bis, extra = {}) => entry(id,
    { country: "CZ", name: id, region, regions: region ? [region] : [], von, bis, ...extra });
  const old = school("Cached district", "CZ-PR", "2027-02-08", "2027-02-14");
  const foreign = entry("Foreign cache", { country: "AT", region: "AT-9", regions: ["AT-9"], von: "2029-02-01", bis: "2029-02-03" });
  const pragueA = school("Prague first district", "CZ-PR", "2027-02-22", "2027-02-28");
  const pragueB = school("Prague second district", "CZ-PR", "2027-03-01", "2027-03-07");
  const national = school("National summer break", "", "2027-07-01", "2027-08-31", { nationwide: true });
  const publicDay = school("National public holiday", "", "2027-10-28", "2027-10-28", { nationwide: true, art: "public-holiday" });
  const b = boot(web, [old, foreign, national], { land: "CZ", region: "", ferien: true });
  const status = app => app.w.document.querySelector("#ort-stand").textContent;
  const checkCalendar = async app => {
    for (const [date, hidden, visible] of [
      ["2027-02-22", pragueA.name, null],
      ["2027-03-01", pragueB.name, null],
      ["2027-07-01", null, national.name],
      ["2027-10-28", null, publicDay.name]
    ]) {
      app.t.zustand().kalender.tag = date;
      await app.t.wechsel("aufgaben");
      await app.t.wechsel("kalender");
      const labels = [...app.w.document.querySelectorAll(".wo-tag .wo-ft")].map(el => el.textContent);
      if (hidden) assert.ok(!labels.some(label => label.includes(hidden)));
      if (visible) assert.ok(labels.some(label => label.includes(visible)));
    }
  };
  try {
    const before = find(b, old.id);
    const request = b.start(2);
    assert.equal(request.land, "CZ");
    assert.equal(request.region, "");
    assert.equal(b.w.document.querySelector("#ort-region").value, "");
    assert.equal([...b.w.document.querySelector("#ort-region").options].filter(row => row.value).length, 78);
    b.reply({ jahre: [2026, 2027], feiertage: [pragueA, pragueB, national, publicDay],
      abrufbereiche: [scope("", "school-holiday", 2027, "CZ"), scope("", "public-holiday", 2027, "CZ")] });
    assert.deepEqual(find(b, old.id), before);
    assert.ok(find(b, foreign.id));
    assert.equal(find(b, pragueA.id), undefined, "Managed school source rejects unproved online district rows");
    assert.equal(find(b, pragueB.id), undefined);
    assert.match(status(b), /coverage could not be confirmed for 2026, 2027/);
    assert.doesNotMatch(status(b), /2029/);
    await checkCalendar(b);
    const reopened = boot(web, [], {}, b.save());
    try {
      reopened.t.oeffneEinstellungen();
      reopened.w.document.querySelector("#einst-tab-ort").click();
      assert.match(status(reopened), /Public holiday coverage could not be confirmed for 2026\./);
      assert.match(status(reopened), /School holiday coverage could not be confirmed for 2026, 2027\./);
      assert.doesNotMatch(status(reopened), /2029/);
      assert.deepEqual(reopened.entries(), b.entries());
      await checkCalendar(reopened);
    } finally { reopened.close(); }
  } finally { b.close(); }
});

// Refs #860: missing publication must be visible for every selectable country.
for (const [land, region] of [["DE", "DE-SN"], ["AT", "AT-9"], ["CH", "CH-ZH"], ["LI", ""], ["LU", ""],
  ["FR", "FR-ZA"], ["BE", "BE-FR"], ["NL", "NL-NO"], ["IT", "IT-TR-BZ"], ["PL", ""], ["CZ", ""], ["ES", "ES-MD"]]) {
  const publicRegion = ["BE", "NL"].includes(land) ? "" : region;
  test(`${land}: requested school years without coverage retain data and show the missing years`, web => {
    const oldSchool = entry("old-school", { country: land, region, regions: region ? [region] : [], nationwide: !region });
    const b = boot(web, [oldSchool], { land, region });
    try {
      const before = find(b, "old-school"); b.start(2);
      b.reply({ jahre: [2026, 2027], feiertage: evidence(land, publicRegion, [2026, 2027], "public-holiday"),
        abrufbereiche: [2026, 2027].map(year => scope(publicRegion, "public-holiday", year, land)) });
      assert.deepEqual(find(b, "old-school"), before);
      const status = b.w.document.querySelector("#ort-stand").textContent;
      assert.match(status, /School holiday coverage could not be confirmed for 2026, 2027/);
      assert.doesNotMatch(status, /Public holiday coverage/);
      assert.ok(b.save().feiertage.some(item => item.id === "old-school"));
    } finally { b.close(); }
  });
  test(`${land}: empty public and school years are unconfirmed and cannot erase cached entries`, web => {
    const rows = ["public-holiday", "school-holiday"].map(art => entry(art, { art, country: land, region,
      regions: region ? [region] : [], nationwide: !region }));
    const b = boot(web, rows, { land, region });
    try {
      const before = b.entries(); b.start();
      b.reply({ feiertage: [], abrufbereiche: [scope(publicRegion, "public-holiday", 2026, land), scope(region, "school-holiday", 2026, land)] });
      assert.deepEqual(b.entries(), before);
      const status = b.w.document.querySelector("#ort-stand").textContent;
      assert.match(status, /Public holiday coverage could not be confirmed for 2026/);
      assert.match(status, /School holiday coverage could not be confirmed for 2026/);
    } finally { b.close(); }
  });
}
for (const land of ["DE", "AT", "CH"]) test(`${land}: all-region confirmation requires each requested region and year`, web => {
  const b = boot(web, [], { land, region: "", alleRegionen: true });
  try {
    const request = b.start(2), regions = request.regionen.map(item => item[0]);
    assert.ok(regions.length > 2);
    const last = regions.at(-1), coverage = [], rows = [];
    for (const region of regions) for (const art of ["public-holiday", "school-holiday"]) {
      coverage.push(...[2026, 2027].map(year => scope(region, art, year, land)));
      rows.push(...evidence(land, region, [2026, 2027], art));
    }
    // Only the last region lacks the end-of-year school evidence. A neighbour's
    // December row must never certify this region.
    const partialRows = rows.filter(item => !(item.art === "school-holiday" && item.region === last && item.von === "2027-12-31"));
    b.reply({ jahre: [2026, 2027], feiertage: partialRows, abrufbereiche: coverage });
    assert.match(b.w.document.querySelector("#ort-stand").textContent, /School holiday coverage could not be confirmed for 2027\.$/);
    b.start(2); b.reply({ jahre: [2026, 2027], feiertage: rows, abrufbereiche: coverage });
    assert.doesNotMatch(b.w.document.querySelector("#ort-stand").textContent, /could not be confirmed/);
  } finally { b.close(); }
});
for (const [name, options] of [["school opt-out", { ferien: false }], ["no required school region", { region: "" }],
  ["IT without a selected school region", { land: "IT", region: "" }],
  ["ES without a selected school region", { land: "ES", region: "" }]])
  test(`${name}: do not report a school request that was not made`, web => {
    const b = boot(web, [], options);
    try {
      const request = b.start(), region = request.region, country = request.land;
      assert.equal(request.regionErforderlich, true);
      assert.equal(request.ferien, options.ferien !== false);
      b.reply({ feiertage: evidence(country, region, [2026], "public-holiday"), abrufbereiche: [scope(region, "public-holiday", 2026, country)] });
      assert.doesNotMatch(b.w.document.querySelector("#ort-stand").textContent, /School holiday coverage/);
      assert.doesNotMatch(b.w.document.querySelector("#ort-stand").textContent, /Public holiday coverage/);
    } finally { b.close(); }
  });
for (const land of ["DE", "AT", "CH", "LI", "LU", "IT", "ES"]) test(`${land}: native response cannot confirm an unrequested year`, web => {
  const region = { DE: "DE-SN", AT: "AT-9", CH: "CH-ZH" }[land] || "";
  const b = boot(web, [entry("old", { country: land, region, regions: region ? [region] : [], nationwide: !region })], { land, region });
  try {
    const before = b.entries(), metadata = plain(b.t.daten().einstellungen.ort); b.start();
    b.reply({ jahre: [2027], feiertage: evidence(land, region, [2027]), abrufbereiche: [scope(region, "school-holiday", 2027, land)] });
    assert.deepEqual(b.entries(), before); assert.deepEqual(plain(b.t.daten().einstellungen.ort), metadata);
  } finally { b.close(); }
});

async function run() {
  const results = [];
  for (const web of webRoots) {
    for (const { name, fn } of cases) {
      try { await fn(web); results.push({ web, name, passed: true }); }
      catch (error) { results.push({ web, name, passed: false, error: error.message }); console.error(`FAIL ${web}: ${name}\n${error.stack}`); }
      // Closed jsdom windows release their queued work at the next event-loop
      // turn. Do not retain every full desktop/catalog instance until exit.
      finally { await new Promise(resolve => setImmediate(resolve)); if (global.gc) global.gc(); }
    }
  }
  const passed = results.filter(item => item.passed).length;
  console.log(`Holiday cache: ${passed}/${results.length} cases passed (full desktop scripts, controlled native responses).`);
  if (process.env.MAGNOLIE_HOLIDAY_REPORT) fs.writeFileSync(process.env.MAGNOLIE_HOLIDAY_REPORT,
    JSON.stringify({ sourceRef: ref || "working-tree", node: process.version, jsdom: require("jsdom/package.json").version, passed, total: results.length, results }, null, 2) + "\n");
  if (passed !== results.length) process.exitCode = 1;
}
run().catch(error => { console.error(error); process.exitCode = 1; });
