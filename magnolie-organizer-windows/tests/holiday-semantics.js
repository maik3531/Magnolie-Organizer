"use strict";
// Refs #860: exercise the complete Linux/Windows desktop scripts through their
// actual settings request, native callback, save acknowledgement and restart.
// HTTP is controlled here; native adapters have their own provider-level probes.
const fs = require("node:fs"), path = require("node:path"), assert = require("node:assert/strict");
const { execFileSync } = require("node:child_process");
const { createHash } = require("node:crypto");
const { JSDOM } = require("jsdom");
const root = path.resolve(__dirname, "../..");
const ref = process.env.MAGNOLIE_HOLIDAY_SOURCE_REF || "";
const read = relative => ref ? execFileSync("git", ["show", `${ref}:${relative}`], {
  cwd: root, encoding: "utf8", maxBuffer: 16 * 1024 * 1024
}) : fs.readFileSync(path.join(root, relative), "utf8");
const webRoots = ["magnolie-organizer/web", "magnolie-organizer-windows/app/web"];
const scriptHashes = () => Object.fromEntries(webRoots.map(web => [`${web}/anwendung.js`,
  createHash("sha256").update(read(`${web}/anwendung.js`)).digest("hex")]));
const sourceSha256 = scriptHashes();
const sourceCommit = execFileSync("git", ["rev-parse", ref || "HEAD"], { cwd: root, encoding: "utf8" }).trim();
const tzRoot = path.join(root, "port-adapters/timezones");
const timezones = require(path.join(tzRoot, "projection-assets.cjs"))(
  name => fs.readFileSync(path.join(tzRoot, name)))["normative-timezones.js"].toString();
const plain = value => JSON.parse(JSON.stringify(value));
const fixedNow = Date.parse("2026-11-28T12:00:00Z");
const row = (id, values = {}) => ({ id, von: "2026-10-12", bis: "2026-10-24", name: "Cached autumn period",
  art: "school-holiday", country: "LU", region: "", regions: [], nationwide: true, ...values });
const scope = (country, art, region = "") => ({ country, region, art, von: "2026-01-01", bis: "2026-12-31" });

// Real 2026 rows, captured 2026-11-29 from api.openholidaysapi.org:
// /PublicHolidays?countryIsoCode=LU|CH&validFrom=2026-01-01&validTo=2026-12-31
// /SchoolHolidays?countryIsoCode=CH|FR|LU&validFrom=2026-01-01&validTo=2026-12-31
// Fields below use the native bridge shape; a single applicable subdivision is
// retained from multi-subdivision rows so regional isolation can be asserted.
// LU Bank status: https://guichet.public.lu/de/citoyens/travail/conges-jours-feries/jours-feries/travail-jours-feries.html
// CH Optional status: https://www.zh.ch/de/wirtschaft-arbeit/arbeitsbedingungen/arbeitsssicherheit-gesundheitsschutz/arbeits-ruhezeiten/feiertage.html
const actual = {
  bank: row("573c2b77-1c05-4582-a204-176465b2c56b", { von: "2026-04-03", bis: "2026-04-03", name: "Good Friday",
    art: "public-holiday", providerType: "Bank", temporalScope: "FullDay", comment: "" }),
  public: row("4396fb20-2c59-405d-9aef-360c7d2b53be", { von: "2026-04-06", bis: "2026-04-06", name: "Easter Monday",
    art: "public-holiday", providerType: "Public", temporalScope: "FullDay", comment: "" }),
  school: row("4a313b71-0e0c-4a12-bc92-9b854069e319", { von: "2026-03-28", bis: "2026-04-12", name: "Easter Holidays",
    providerType: "School", temporalScope: "FullDay", comment: "" }),
  optional: row("6178d158-6706-42a7-b4c1-11b4574cb361", { von: "2026-01-02", bis: "2026-01-02", name: "Berchtold's Day",
    art: "public-holiday", country: "CH", region: "CH-ZH", regions: ["CH-ZH"], nationwide: false,
    providerType: "Optional", temporalScope: "FullDay", comment: "" }),
  berchtoldPublic: row("241f2d63-900c-42eb-b2a0-14864f9e36e5", { von: "2026-01-02", bis: "2026-01-02", name: "Berchtold's Day",
    art: "public-holiday", country: "CH", region: "CH-LU", regions: ["CH-LU"], nationwide: false,
    providerType: "Public", temporalScope: "FullDay", comment: "" }),
  halfDay: row("52beb188-975d-4d79-a7f5-628e3ffd72fe", { von: "2026-05-01", bis: "2026-05-01", name: "Labour Day",
    art: "public-holiday", country: "CH", region: "CH-SO-SO", regions: ["CH-SO-SO"], nationwide: false,
    providerType: "Public", temporalScope: "HalfDay", comment: "from 12:00" }),
  labourPublic: row("e22745c1-a0c5-4675-a3c6-8c5f1a2e5565", { von: "2026-05-01", bis: "2026-05-01", name: "Labour Day",
    art: "public-holiday", country: "CH", region: "CH-ZH", regions: ["CH-ZH"], nationwide: false,
    providerType: "Public", temporalScope: "FullDay", comment: "" }),
  optionalHalfDay: row("1ce03cdc-685c-4636-8761-ae0bc3678c3d", { von: "2026-04-20", bis: "2026-04-20", name: "Sechseläuten",
    art: "public-holiday", country: "CH", region: "CH-ZH-ZH-ZH", regions: ["CH-ZH-ZH-ZH"], nationwide: false,
    providerType: "Optional", temporalScope: "HalfDay", comment: "" }),
  backToSchool: row("41b8cc8f-361e-4e36-9f9a-0eaa37c91ba1", { von: "2026-08-17", bis: "2026-08-17", name: "Start of the school year",
    country: "CH", region: "CH-GR-ML", regions: ["CH-GR-ML"], nationwide: false,
    providerType: "BackToSchool", temporalScope: "FullDay", comment: "" }),
  endOfLessons: row("34846635-8546-4a59-be73-5b2592d692ec", { von: "2026-07-04", bis: "2026-07-04", name: "End of lessons",
    country: "FR", region: "FR-CO", regions: ["FR-CO"], nationwide: false,
    providerType: "EndOfLessons", temporalScope: "FullDay", comment: "" }),
  germanSchool: row("51a0d5f5-887b-473c-ae71-50ec9810e17f", { von: "2025-12-20", bis: "2026-01-04", name: "Christmas",
    country: "CH", region: "CH-VS", regions: ["CH-VS"], nationwide: false,
    providerType: "School", temporalScope: "FullDay", comment: "German-speaking" }),
  frenchSchool: row("5f700d37-0aee-466f-a432-5b4da4a112e6", { von: "2025-12-20", bis: "2026-01-04", name: "Christmas",
    country: "CH", region: "CH-VS", regions: ["CH-VS"], nationwide: false,
    providerType: "School", temporalScope: "FullDay", comment: "French-speaking" })
};

// Additional actual 2026 provider rows captured on 2026-11-29 for IT and ES.
// These countries have no selectable subdivision in the organizer. Native
// queries therefore leave region/regionName empty while preserving every
// provider subdivision in regions; the displayed name must qualify that scope.
const regionalSourceSamples = {
  IT: {
    public: row("bae5e410-9aaa-43d6-a6b3-dc0f86f322af", { von: "2026-06-29", bis: "2026-06-29", name: "Saints Peter and Paul",
      art: "public-holiday", country: "IT", region: "", regionName: "", regions: ["IT-LA-RM"], nationwide: false,
      providerType: "Public", temporalScope: "FullDay", comment: "" }),
    school: row("7dd2c6d4-eca2-4e8e-bb66-542bc09e25ca", { von: "2026-02-16", bis: "2026-02-18", name: "floating holidays",
      country: "IT", region: "", regionName: "", regions: ["IT-FV", "IT-VA", "IT-TR-TN", "IT-VE"], nationwide: false,
      providerType: "School", temporalScope: "FullDay", comment: "" }),
    national: row("fee5c451-899a-4625-b1be-b1bac0d82430", { von: "2026-01-01", bis: "2026-01-01", name: "New Year's Day",
      art: "public-holiday", country: "IT", region: "", regionName: "", regions: [], nationwide: true,
      providerType: "Public", temporalScope: "FullDay", comment: "" })
  },
  ES: {
    public: row("abf2e732-21bd-47d4-819a-89042912d25a", { von: "2026-02-02", bis: "2026-02-02", name: "Virgen de la Candelaria",
      art: "public-holiday", country: "ES", region: "", regionName: "", regions: ["ES-CN-SC-TE"], nationwide: false,
      providerType: "Public", temporalScope: "FullDay", comment: "" }),
    school: row("d9d00b18-62a1-406f-a184-253ba391135b", { von: "2026-02-12", bis: "2026-02-13", name: "Non-teaching days",
      country: "ES", region: "", regionName: "", regions: ["ES-CE"], nationwide: false,
      providerType: "School", temporalScope: "FullDay", comment: "" }),
    national: row("c689b888-3314-4b3d-9738-fe9bcc9aca5f", { von: "2026-01-01", bis: "2026-01-01", name: "New Year's Day",
      art: "public-holiday", country: "ES", region: "", regionName: "", regions: [], nationwide: true,
      providerType: "Public", temporalScope: "FullDay", comment: "" })
  }
};

function boot(web, entries = [], options = {}, saved) {
  const dom = new JSDOM(read(`${web}/index.html`), {
    runScripts: "outside-only", url: "https://holiday-semantics.invalid/", pretendToBeVisual: true
  });
  const w = dom.window, messages = [];
  w.Date = class extends Date { constructor(...args) { super(...(args.length ? args : [fixedNow])); } static now() { return fixedNow; } };
  w.setTimeout = () => 0; w.clearTimeout = () => {}; w.setInterval = () => 0; w.requestAnimationFrame = () => 0;
  w.HTMLElement.prototype.scrollIntoView = () => {}; w.TextEncoder = TextEncoder; w.TextDecoder = TextDecoder;
  w.__MAGNOLIE_BRUECKE__ = "semanticsTest";
  w.webkit = { messageHandlers: { semanticsTest: { postMessage: value => messages.push(JSON.parse(value)) } } };
  w.eval(read(`${web}/i18n.js`)); w.MagnolieI18n.setLocale("en"); w.eval(timezones); w.eval(read(`${web}/anwendung.js`));
  w.App.init({ daten: plain(saved || { feiertage: entries, einstellungen: { ort: { land: "LU", region: "", ferien: true, ...options } },
    termine: [{ id: "ordinary", datum: "2026-10-12", titel: "Keep ordinary recurrence", zeit: "09:00", wiederholung: { art: "weekly" } },
      { id: "synced", datum: "2026-10-12", endDatum: "2026-10-24", titel: "Herbstferien (SN)", sync: true }],
    notizen: [{ id: "note", titel: "Keep note", text: "Preserve" }], aufgaben: [{ id: "task", titel: "Keep task" }] }),
    neu: false, regional: { language: "en", timeZone: "UTC" } });
  const t = w.OrganizerTest, untouched = JSON.stringify([t.daten().termine, t.daten().notizen, t.daten().aufgaben]);
  const settings = () => { t.oeffneEinstellungen(); w.document.querySelector("#einst-tab-ort").click(); };
  return { w, t, messages, entries: () => plain(t.daten().feiertage),
    start() {
      settings(); const year = w.document.querySelector("#ort-jahre"); year.value = "2026";
      const before = messages.filter(item => item.cmd === "feiertage").length;
      w.document.querySelector("#ort-abrufen").click();
      const requests = messages.filter(item => item.cmd === "feiertage");
      assert.equal(requests.length, before + 1, "The actual settings button must issue a native request");
      assert.deepEqual(requests.at(-1).jahre, [2026]);
      return requests.at(-1);
    },
    reply(entries, coverage = []) {
      const value = { jahre: [2026], feiertage: plain(entries), abrufbereiche: plain(coverage) }, before = JSON.stringify(value);
      w.App.feiertageErgebnis(value);
      assert.equal(JSON.stringify(value), before, "Native reply objects are not modified in place");
    },
    selectRegion(region) {
      settings(); const all = w.document.querySelector("#ort-alle-regionen");
      if (all?.checked) { all.checked = false; all.dispatchEvent(new w.Event("change", { bubbles: true })); }
      const select = w.document.querySelector("#ort-region");
      assert.ok(select && [...select.options].some(item => item.value === region), "Requested region is actually selectable");
      select.value = region; select.dispatchEvent(new w.Event("change", { bubbles: true }));
      assert.equal(t.daten().einstellungen.ort.region, region);
    },
    save() {
      t.speichereJetzt(); const message = messages.filter(item => item.cmd === "speichern").at(-1);
      assert.ok(message, "The normal save bridge must emit a persisted payload");
      w.App.gespeichert({ id: message.id, ok: true }); return JSON.parse(message.text);
    },
    close() {
      try { assert.equal(JSON.stringify([t.daten().termine, t.daten().notizen, t.daten().aufgaben]), untouched,
        "Holiday operations preserve ordinary/synced appointments, recurrence, notes and tasks"); }
      finally { w.close(); }
    }
  };
}

async function calendarCell(b, iso, view) {
  b.t.schliesseEinstellungen();
  Object.assign(b.t.zustand().kalender, { jahr: Number(iso.slice(0, 4)), monat: Number(iso.slice(5, 7)) - 1, tag: iso, ansicht: view });
  await b.t.wechsel("planer"); await b.t.wechsel("kalender");
  const key = view === "month" ? "kalender-tag:" : "kalender-woche:";
  const cell = b.w.document.querySelector(`[data-fokus="${key}${iso}"]`);
  assert.ok(cell, `${view} calendar cell must actually render for ${iso}`);
  return cell;
}
async function assertCalendar(b, iso, names, kind) {
  for (const view of ["month", "week"]) {
    const cell = await calendarCell(b, iso, view), marker = cell.querySelector(view === "month" ? ".ft-marke" : ".wo-ft");
    assert.ok(marker, `${view} retains an informational marker`);
    const text = `${marker.textContent} ${marker.title}`;
    for (const name of names) assert.ok(text.includes(name), `${view}: missing qualified label ${name}`);
    assert.equal(cell.classList.contains("feiertag"), kind === "public", `${view}: statutory whole-day background`);
    assert.equal(cell.classList.contains("ferien"), kind === "school", `${view}: actual school-holiday background`);
    if (!kind) assert.doesNotMatch(marker.title, /\(public holiday\)|\(school holidays\)/,
      "Informational dates must not be described as statutory holidays or school vacations");
  }
}
async function assertYearMini(b, iso, labels, kind) {
  b.t.schliesseEinstellungen();
  b.t.zustand().planer.jahr = Number(iso.slice(0, 4));
  // The real year planner paints its two halves through animation frames and
  // zero-delay timers. Execute those queued render steps, while longer-running
  // application timers remain disabled by the deterministic host harness.
  const queue = [], requestFrame = b.w.requestAnimationFrame, setTimer = b.w.setTimeout;
  b.w.requestAnimationFrame = callback => { queue.push(callback); return 0; };
  b.w.setTimeout = (callback, delay = 0, ...args) => {
    if (Number(delay) === 0) queue.push(() => callback(...args));
    return 0;
  };
  try {
    await b.t.wechsel("kalender"); await b.t.wechsel("planer");
    let rendered = 0;
    while (queue.length) {
      assert.ok(++rendered <= 100, "Year planner render queue must settle");
      queue.shift()(fixedNow);
    }
  } finally { b.w.requestAnimationFrame = requestFrame; b.w.setTimeout = setTimer; }
  const cell = b.w.document.querySelector(`[data-fokus="planer-tag:${iso}"]`);
  assert.ok(cell, `Year planner mini-calendar must render ${iso}`);
  for (const label of labels) assert.ok(cell.title.includes(label), `Year mini-calendar retains ${label}`);
  assert.equal(cell.classList.contains("feiertag"), kind === "public", "Year mini-calendar statutory whole-day background");
  assert.equal(cell.classList.contains("ferien"), kind === "school", "Year mini-calendar actual school-holiday background");
}
async function assertAgenda(b, iso, label, kind) {
  b.t.zustand().kalender.uebersichtAb = null;
  await calendarCell(b, iso, "month");
  const day = Number(iso.slice(8));
  const block = [...b.w.document.querySelectorAll(".ue-tag")]
    .find(value => value.querySelector(".ue-zahl")?.textContent === String(day));
  assert.ok(block, `Appointment overview actually renders ${iso}`);
  const marker = [...block.querySelectorAll(".ue-feiertag")].find(value => value.textContent.includes(label));
  assert.ok(marker, `Appointment overview retains qualified label ${label}`);
  assert.equal(marker.classList.contains("ferien"), kind === "school", "Overview school class is reserved for real vacations");
  if (kind === "public") assert.match(marker.textContent, /\(public holiday\)/);
  else assert.doesNotMatch(marker.textContent, /\(public holiday\)/, "Information must not acquire a statutory-holiday suffix");
  if (!kind) assert.doesNotMatch(marker.textContent, /\(school holidays\)/, "School markers are not vacation periods");
}
function assertPlanner(b, iso, labels, kind) {
  const year = Number(iso.slice(0, 4)), month = Number(iso.slice(5, 7)) - 1, day = Number(iso.slice(8));
  for (const layout of ["year", "month"]) {
    const model = layout === "year" ? b.t.planerKalenderModell(year) : b.t.planerMonatsModell(year, month);
    const cells = layout === "year" ? model.zeilen.flat() : model.wochen.flatMap(week => week.tage);
    const cell = cells.find(value => value?.iso === iso);
    assert.ok(cell, `${layout} print model includes date`);
    const modelNames = [...cell.feiertage, ...cell.ferien].map(value => value.name);
    for (const label of labels) assert.ok(modelNames.some(name => name.includes(label)), `${layout}: retained qualified model label ${label}`);
    const html = new JSDOM(b.t.planerDruckSeite(model));
    try {
      const rows = [...html.window.document.querySelectorAll("tbody > tr")];
      const printCell = layout === "year" ? rows[day - 1].querySelectorAll("td")[month]
        : [...html.window.document.querySelectorAll("td")].find(td => td.querySelector(".tag")?.textContent === String(day));
      assert.ok(printCell, `${layout} print HTML includes date`);
      for (const label of labels) assert.ok(printCell.textContent.includes(label), `${layout}: printed label ${label}`);
      assert.equal(printCell.classList.contains("feiertag"), kind === "public", `${layout}: whole-day print holiday class`);
      assert.equal(printCell.classList.contains("ferien"), kind === "school", `${layout}: whole-day print school class`);
    } finally { html.window.close(); }
    const ods = plain(b.t.planerOdsNutzlast(model));
    const index = layout === "year" ? [day - 1, month]
      : model.wochen.flatMap((week, y) => week.tage.map((value, x) => ({ iso: value.iso, y, x: x + 1 })))
        .filter(value => value.iso === iso).map(value => [value.y, value.x])[0];
    const style = ods.stile[index[0]][index[1]], text = ods.zeilen[index[0]][index[1]];
    for (const label of labels) assert.ok(text.includes(label), `${layout}: ODS label ${label}`);
    assert.equal(style.includes("holiday"), kind === "public", `${layout}: ODS whole-day public style`);
    assert.equal(style.includes("vacation"), kind === "school", `${layout}: ODS whole-day school style`);
  }
}
function assertMetadata(b, sample) {
  const matches = b.entries().filter(item => item.von === sample.von && item.name === sample.name &&
    item.providerType === sample.providerType && item.temporalScope === sample.temporalScope && item.comment === sample.comment);
  assert.equal(matches.length, 1, `Exactly one cached row keeps source semantics for ${sample.name}/${sample.providerType}/${sample.temporalScope}`);
  for (const key of ["von", "bis", "art", "country", "regions", "nationwide", "providerType", "temporalScope", "comment"])
    assert.deepEqual(matches[0][key], sample[key], `${sample.name}: persist ${key}`);
}
async function restart(b, web, check) {
  const expected = b.entries(), saved = b.save();
  assert.deepEqual(saved.feiertage, expected, "Save payload contains the complete semantic metadata");
  const reopened = boot(web, [], {}, saved);
  try { assert.deepEqual(reopened.entries(), expected, "Normal application initialization preserves saved metadata"); await check(reopened); }
  finally { reopened.close(); }
}
const cases = [], test = (name, fn) => cases.push({ name, fn });

test("LU bank holiday is qualified, retained and excluded from whole-day accounting", async web => {
  const b = boot(web, [], { ferien: false });
  const check = async app => {
    assertMetadata(app, actual.bank); assertMetadata(app, actual.public);
    assert.equal(app.t.feiertageAm("2026-04-03", true)[0].name, "Good Friday (Bank holiday)");
    await assertCalendar(app, "2026-04-03", ["Good Friday (Bank holiday)"], "");
    await assertCalendar(app, "2026-04-06", ["Easter Monday"], "public");
    assertPlanner(app, "2026-04-03", ["Good Friday (Bank holiday)"], "");
    assertPlanner(app, "2026-04-06", ["Easter Monday"], "public");
    assert.deepEqual(plain(app.t.zeitKalenderProjektion("2026-04")).holidays.map(item => item.date), ["2026-04-06"]);
  };
  try { b.start(); b.reply([actual.bank, actual.public], [scope("LU", "public-holiday")]); await check(b); await restart(b, web, check); }
  finally { b.close(); }
});
test("CH same-name same-date Public and Optional keep distinct regional identities", async web => {
  const b = boot(web, [], { land: "CH", region: "", alleRegionen: true, ferien: false });
  try {
    b.start(); b.reply([actual.optional, actual.berchtoldPublic]);
    assert.equal(b.entries().length, 2); assertMetadata(b, actual.optional); assertMetadata(b, actual.berchtoldPublic);
    assert.deepEqual(plain(b.t.feiertageAm("2026-01-02", true)).map(item => item.name).sort(),
      ["Berchtold's Day", "Berchtold's Day (Optional holiday)"].sort());
    assertPlanner(b, "2026-01-02", ["Berchtold's Day", "Berchtold's Day (Optional holiday)"], "public");
    assert.deepEqual(plain(b.t.zeitKalenderProjektion()).holidays.map(item => item.regions), [["CH-LU"]]);
    b.selectRegion("CH-ZH");
    assert.equal(b.t.feiertageAm("2026-01-02", true).length, 1);
    await assertCalendar(b, "2026-01-02", ["Optional holiday"], "");
    assertPlanner(b, "2026-01-02", ["Optional holiday"], "");
    assert.deepEqual(plain(b.t.zeitKalenderProjektion()).holidays, []);
    b.selectRegion("CH-LU"); await assertCalendar(b, "2026-01-02", ["Berchtold's Day"], "public");
    assert.equal(b.t.feiertageAm("2026-01-02", true).length, 1);
    assert.equal(b.t.zeitKalenderProjektion().holidays.length, 1);
    await restart(b, web, app => { assertMetadata(app, actual.optional); assertMetadata(app, actual.berchtoldPublic); });
  } finally { b.close(); }
});
test("CH HalfDay preserves its comment and never supplies a full holiday", async web => {
  const b = boot(web, [], { land: "CH", region: "", alleRegionen: true, ferien: false });
  const check = async app => {
    assertMetadata(app, actual.halfDay); assertMetadata(app, actual.optionalHalfDay);
    await assertCalendar(app, "2026-05-01", ["Labour Day (Half-day holiday; from 12:00)"], "");
    assertPlanner(app, "2026-05-01", ["Labour Day (Half-day holiday; from 12:00)"], "");
    await assertCalendar(app, "2026-04-20", ["Sechseläuten (Optional holiday; Half-day holiday)"], "");
    assertPlanner(app, "2026-04-20", ["Optional holiday; Half-day holiday"], "");
    assert.deepEqual(plain(app.t.zeitKalenderProjektion()).holidays, []);
  };
  try { b.start(); b.reply([actual.halfDay, actual.optionalHalfDay]); await check(b); await restart(b, web, check); }
  finally { b.close(); }
});
test("CH same-name full and half days are not merged, including repeated refresh", async web => {
  const b = boot(web, [], { land: "CH", region: "", alleRegionen: true, ferien: false });
  try {
    for (let i = 0; i < 2; i++) {
      b.start(); b.reply([actual.halfDay, actual.labourPublic]);
      assert.equal(b.entries().length, 2); assertMetadata(b, actual.halfDay); assertMetadata(b, actual.labourPublic);
      const shown = plain(b.t.feiertageAm("2026-05-01", true));
      assert.equal(shown.length, 2); assert.ok(shown.some(item => item.name.includes("from 12:00")));
      assert.deepEqual(plain(b.t.zeitKalenderProjektion()).holidays.map(item => item.regions), [["CH-ZH"]]);
    }
    await restart(b, web, app => { assertMetadata(app, actual.halfDay); assertMetadata(app, actual.labourPublic); });
  } finally { b.close(); }
});
for (const key of ["backToSchool", "endOfLessons"]) test(`${key}: real school marker remains information in calendars and export`, async web => {
  const sample = actual[key], b = boot(web, [], { land: sample.country, region: "", alleRegionen: sample.country === "CH" });
  const label = `${sample.name} (School calendar information${sample.country === "FR" ? "; Region: FR-CO" : ""})`;
  const check = async app => {
    assertMetadata(app, sample); assert.equal(app.t.feiertageAm(sample.von, true)[0].name, label);
    await assertCalendar(app, sample.von, [label], ""); assertPlanner(app, sample.von, [label], "");
    assert.deepEqual(plain(app.t.zeitKalenderProjektion()).holidays, []);
  };
  try { b.start(); b.reply([sample]); await check(b); await restart(b, web, check); }
  finally { b.close(); }
});
test("school comments distinguish actual parallel language calendars", async web => {
  const b = boot(web, [], { land: "CH", region: "CH-VS", alleRegionen: false });
  const check = app => {
    assert.equal(app.entries().length, 2); assertMetadata(app, actual.germanSchool); assertMetadata(app, actual.frenchSchool);
    const names = plain(app.t.feiertageAm("2026-01-02", true)).map(item => item.name).sort();
    assert.deepEqual(names, ["Christmas (French-speaking)", "Christmas (German-speaking)"]);
    assert.deepEqual(plain(app.t.zeitKalenderProjektion()).holidays, []);
  };
  try { b.start(); b.reply([actual.germanSchool, actual.frenchSchool]); check(b); await restart(b, web, check); }
  finally { b.close(); }
});
test("real full-day school holiday keeps its vacation background", async web => {
  const b = boot(web);
  try {
    b.start(); b.reply([actual.school]); assertMetadata(b, actual.school);
    await assertCalendar(b, "2026-03-28", ["Easter Holidays"], "school");
    assertPlanner(b, "2026-03-28", ["Easter Holidays"], "school");
    assert.deepEqual(plain(b.t.zeitKalenderProjektion()).holidays, []);
  } finally { b.close(); }
});
for (const [label, first, last] of [
  ["BackToSchool and EndOfLessons", { providerType: "BackToSchool" }, { providerType: "EndOfLessons" }],
  ["HalfDay school records", { providerType: "School", temporalScope: "HalfDay" }, { providerType: "School", temporalScope: "HalfDay" }]
]) test(`${label} at year boundaries cannot authorize school-cache deletion`, async web => {
  const old = row("cached-real-vacation", { providerType: "School", temporalScope: "FullDay", comment: "" }), b = boot(web, [old]);
  // Deliberately synthetic boundary placements test authority, not real dates.
  const edge = (date, metadata) => row(`edge-${date}`, { von: date, bis: date, name: `Boundary marker ${date}`,
    temporalScope: "FullDay", comment: "", ...metadata });
  try {
    const original = b.entries()[0]; b.start();
    b.reply([edge("2026-01-01", first), edge("2026-12-31", last)], [scope("LU", "school-holiday")]);
    assert.deepEqual(b.entries().find(item => item.id === old.id), original);
    assert.match(b.w.document.querySelector("#ort-stand").textContent, /School holiday coverage could not be confirmed for 2026/);
    await restart(b, web, app => assert.deepEqual(app.entries().find(item => item.id === old.id), original));
    // Positive control: actual School/FullDay evidence for both edges permits
    // replacement, so the preservation assertion is not a disabled callback.
    b.start(); b.reply([edge("2026-01-01", { providerType: "School" }), edge("2026-12-31", { providerType: "School" })],
      [scope("LU", "school-holiday")]);
    assert.equal(b.entries().find(item => item.id === old.id), undefined);
  } finally { b.close(); }
});
test("unknown or incompatible provider types and temporal scopes are rejected", async web => {
  const old = row("cached-public", { art: "public-holiday", providerType: "Public", temporalScope: "FullDay", comment: "" });
  const b = boot(web, [old]);
  const invalid = [
    { providerType: "Unknown" }, { providerType: "Observance" }, { providerType: "public" }, { providerType: null },
    { providerType: "School" }, { providerType: "BackToSchool" }, { temporalScope: "Evening" }, { temporalScope: null },
    { art: "school-holiday", providerType: "Public" }, { art: "school-holiday", providerType: "Bank" }
  ].map((metadata, index) => ({ ...actual.public, id: `invalid-${index}`, name: `Invalid source semantics ${index}`, ...metadata }));
  try {
    const before = b.entries(); b.start(); b.reply(invalid, [scope("LU", "public-holiday"), scope("LU", "school-holiday")]);
    assert.deepEqual(b.entries(), before, "All-invalid callback preserves the exact old cache");
    b.start(); b.reply([actual.public, ...invalid], [scope("LU", "public-holiday"), scope("LU", "school-holiday")]);
    assert.equal(b.entries().length, 2, "Only the valid positive record is merged; mixed invalid coverage cannot clear old records");
    assert.ok(b.entries().some(item => item.id === old.id)); assertMetadata(b, actual.public);
    assert.ok(!b.entries().some(item => item.name.startsWith("Invalid source semantics")));
    await restart(b, web, app => { assert.equal(app.entries().length, 2); assertMetadata(app, actual.public); });
  } finally { b.close(); }
});
test("legacy records without additive metadata retain their established full-day meaning", async web => {
  const legacyPublic = row("legacy-public", { von: "2026-06-23", bis: "2026-06-23", name: "Legacy national day", art: "public-holiday" });
  const legacySchool = row("legacy-school", { von: "2026-07-16", bis: "2026-07-16", name: "Legacy summer holiday" });
  const b = boot(web, [legacyPublic, legacySchool]);
  try {
    await assertCalendar(b, legacyPublic.von, [legacyPublic.name], "public");
    await assertCalendar(b, legacySchool.von, [legacySchool.name], "school");
    assertPlanner(b, legacyPublic.von, [legacyPublic.name], "public");
    assertPlanner(b, legacySchool.von, [legacySchool.name], "school");
    assert.deepEqual(plain(b.t.zeitKalenderProjektion()).holidays.map(item => item.date), [legacyPublic.von]);
    await restart(b, web, app => assert.ok(app.entries().every(item => !Object.hasOwn(item, "providerType"))));
  } finally { b.close(); }
});

for (const [key, label, kind] of [
  ["bank", "Good Friday (Bank holiday)", ""],
  ["optional", "Berchtold's Day (Optional holiday)", ""],
  ["halfDay", "Labour Day (Half-day holiday; from 12:00)", ""],
  ["optionalHalfDay", "Sechseläuten (Optional holiday; Half-day holiday)", ""],
  ["backToSchool", "Start of the school year (School calendar information)", ""],
  ["endOfLessons", "End of lessons (School calendar information; Region: FR-CO)", ""],
  ["public", "Easter Monday", "public"],
  ["school", "Easter Holidays", "school"]
]) {
  test(`${key}: year mini-calendar distinguishes information from days off`, async web => {
    const sample = actual[key], b = boot(web, [], { land: sample.country, region: "", alleRegionen: sample.country === "CH" });
    try { b.start(); b.reply([sample]); await assertYearMini(b, sample.von, [label], kind); }
    finally { b.close(); }
  });
  test(`${key}: appointment overview retains qualified semantics`, async web => {
    const sample = actual[key], b = boot(web, [], { land: sample.country, region: "", alleRegionen: sample.country === "CH" });
    try { b.start(); b.reply([sample]); await assertAgenda(b, sample.von, label, kind); }
    finally { b.close(); }
  });
}

for (const key of ["bank", "halfDay", "public"]) test(`${key}: matching synced all-day appointment cannot upgrade source semantics`, async web => {
  const sample = actual[key], kind = key === "public" ? "public" : "";
  const b = boot(web, [], {}, {
    feiertage: [], einstellungen: { ort: { land: sample.country, region: "", alleRegionen: sample.country === "CH", ferien: true } },
    // Real application sync shape; no helper injects synthetic holiday metadata.
    termine: [{ id: `synced-${key}`, datum: sample.von, titel: sample.name, sync: true },
      { id: "ordinary", datum: "2026-10-12", titel: "Keep ordinary recurrence", zeit: "09:00", wiederholung: { art: "weekly" } }],
    notizen: [{ id: "note", titel: "Keep note", text: "Preserve" }], aufgaben: [{ id: "task", titel: "Keep task" }]
  });
  const check = async app => {
    const visible = plain(app.t.feiertageAm(sample.von, true));
    assert.equal(visible.length, 1, "Matching sync record must not add an unqualified whole-day public holiday");
    assert.equal(visible[0].providerType, sample.providerType); assert.equal(visible[0].temporalScope, sample.temporalScope);
    const labels = [visible[0].name];
    await assertCalendar(app, sample.von, labels, kind); await assertYearMini(app, sample.von, labels, kind);
    await assertAgenda(app, sample.von, labels[0], kind); assertPlanner(app, sample.von, labels, kind);
  };
  try { b.start(); b.reply([sample]); await check(b); await restart(b, web, check); }
  finally { b.close(); }
});

for (const [label, invalid] of [
  ["numeric name", { name: 42 }], ["object name", { name: { text: "Malformed" } }],
  ["array name", { name: ["Malformed"] }], ["blank name", { name: "   " }],
  ["null comment", { comment: null }], ["numeric comment", { comment: 42 }],
  ["array comment", { comment: [{ language: "EN", text: "Unconverted provider field" }] }],
  ["oversized comment", { comment: "x".repeat(4097) }]
]) test(`${label}: malformed bridge data cannot authorize cache deletion`, async web => {
  const old = row("cached-public", { art: "public-holiday", providerType: "Public", temporalScope: "FullDay", comment: "" });
  const malformed = { ...actual.public, id: "malformed", name: "Malformed fixture", ...invalid }, b = boot(web, [old]);
  try {
    const before = b.entries(); b.start(); b.reply([malformed], [scope("LU", "public-holiday")]);
    assert.deepEqual(b.entries(), before, "All-invalid response preserves the exact old cache");
    assert.match(b.w.document.querySelector("#ort-stand").textContent, /Retrieval failed\./,
      "Malformed bridge field types are reported as a failed response");
    b.start(); b.reply([actual.public, malformed], [scope("LU", "public-holiday")]);
    assert.equal(b.entries().length, 2, "Mixed response merges valid positive records without malformed deletion authority");
    assert.deepEqual(b.entries().find(item => item.id === old.id), before[0]); assertMetadata(b, actual.public);
    assert.match(b.w.document.querySelector("#ort-stand").textContent, /Public holiday coverage could not be confirmed for 2026/);
    await restart(b, web, app => {
      assert.equal(app.entries().length, 2); assert.deepEqual(app.entries().find(item => item.id === old.id), before[0]);
      assertMetadata(app, actual.public);
    });
    // Positive control: the next valid response still reaches normal coverage
    // replacement, so preserved data is not an ignored or permanently blocked UI.
    b.start(); b.reply([actual.public], [scope("LU", "public-holiday")]);
    assert.equal(b.entries().length, 1); assert.equal(b.entries().find(item => item.id === old.id), undefined);
    assertMetadata(b, actual.public);
  } finally { b.close(); }
});

for (const [country, samples] of Object.entries(regionalSourceSamples)) for (const [kind, sample] of Object.entries(samples)) {
  test(`${country} with an unselected then explicit region: ${kind} keeps its proven geographic scope`, async web => {
    // A previously imported scoped row remains qualified information while the
    // user has not selected a region; a later explicit choice activates only
    // its proven area. Empty provider replies must not erase that cached fact.
    const b = boot(web, [sample], { land: country, region: "", alleRegionen: false, ferien: true });
    const fullDayKind = kind === "national" ? "public" : "";
    const check = async app => {
      assert.equal(app.t.daten().einstellungen.ort.region, "");
      assert.equal(app.t.daten().einstellungen.ort.alleRegionen, false);
      assertMetadata(app, sample);
      const shown = plain(app.t.feiertageAm(sample.von, true));
      assert.equal(shown.length, 1, "Regional information remains visible without inventing a country-wide holiday");
      assert.ok(shown[0].name.includes(sample.name));
      for (const code of sample.regions) assert.ok(shown[0].name.includes(code), `Visible holiday name must identify ${code}`);
      const labels = [sample.name, ...sample.regions];
      await assertCalendar(app, sample.von, labels, fullDayKind);
      await assertYearMini(app, sample.von, labels, fullDayKind);
      await assertAgenda(app, sample.von, shown[0].name, fullDayKind);
      assertPlanner(app, sample.von, labels, fullDayKind);
      const projected = plain(app.t.zeitKalenderProjektion()).holidays;
      assert.deepEqual(projected.map(item => item.date), kind === "national" ? [sample.von] : [],
        "Only a nationwide holiday has whole-day authority while no region is selected");
    };
    try {
      const request = b.start();
      assert.equal(request.land, country);
      const regionSelect = b.w.document.querySelector("#ort-region");
      assert.ok(regionSelect && [...regionSelect.options].some(option => option.value.startsWith(country + "-")),
        "Reviewed subdivisions are actually selectable for this country");
      assert.equal(regionSelect.value, "", "No subdivision is inferred for the user");
      assert.equal(request.regionErforderlich, true, "Native school retrieval requires the explicit area");
      b.reply([]); await check(b); await restart(b, web, check);
      const selected = sample.regions[0] || (country === "IT" ? "IT-LA-RM" : "ES-MD");
      b.selectRegion(selected);
      const regionalRequest = b.start(); assert.equal(regionalRequest.region, selected);
      b.reply([sample]);
      const checkSelected = async app => {
        assert.equal(app.t.daten().einstellungen.ort.region, selected);
        assertMetadata(app, sample);
        const selectedKind = kind === "school" ? "school" : "public";
        await assertCalendar(app, sample.von, [sample.name], selectedKind);
        await assertYearMini(app, sample.von, [sample.name], selectedKind);
        const shown = plain(app.t.feiertageAm(sample.von, true)); assert.equal(shown.length, 1);
        await assertAgenda(app, sample.von, shown[0].name, selectedKind);
        assertPlanner(app, sample.von, [sample.name], selectedKind);
        assert.deepEqual(plain(app.t.zeitKalenderProjektion()).holidays.map(item => item.date),
          kind === "school" ? [] : [sample.von], "An explicitly applicable public date reaches time projection; school dates never do");
      };
      await checkSelected(b); await restart(b, web, checkSelected);
    } finally { b.close(); }
  });
}

async function run() {
  const results = [];
  for (const web of webRoots) for (const { name, fn } of cases) {
    try { await fn(web); results.push({ web, name, passed: true }); }
    catch (error) { results.push({ web, name, passed: false, error: error.message }); console.error(`FAIL ${web}: ${name}\n${error.stack}`); }
    finally { await new Promise(resolve => setImmediate(resolve)); if (global.gc) global.gc(); }
  }
  assert.deepEqual(scriptHashes(), sourceSha256, "The tested desktop scripts must not change during the run");
  const passed = results.filter(item => item.passed).length;
  console.log(`Holiday semantics: ${passed}/${results.length} cases passed (full desktop scripts, controlled native responses, save/reopen, GUI and export).`);
  if (process.env.MAGNOLIE_HOLIDAY_REPORT) fs.writeFileSync(process.env.MAGNOLIE_HOLIDAY_REPORT,
    JSON.stringify({ sourceRef: ref || "working-tree", sourceCommit, sourceSha256,
      node: process.version, jsdom: require("jsdom/package.json").version,
      passed, total: results.length, results }, null, 2) + "\n");
  if (passed !== results.length) process.exitCode = 1;
}
run().catch(error => { console.error(error); process.exitCode = 1; });
