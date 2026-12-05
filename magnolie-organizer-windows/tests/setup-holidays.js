"use strict";
// Both real desktop scripts, a recording bridge, isolated JSON restart snapshots.
const fs = require("node:fs"), path = require("node:path"), assert = require("node:assert/strict");
const { JSDOM } = require("jsdom");
const inputs = require("./holiday-test-inputs")();
// Refs #790: a fresh checkout has no generated desktop cache. Validate and build
// the shared timezone assets in memory, without changing the canonical sources.
const normativeTimezones = inputs.timezones();
const key = "Show school holidays for %(state)s in the calendar?";
const unavailable = "School holidays are not available for this region.";
const plain = x => JSON.parse(JSON.stringify(x));
const locales = ["en", ...fs.readdirSync(inputs.resolve("magnolie-organizer/po"))
  .filter(p => p.endsWith(".po")).map(p => p.slice(0, -3))];
let count = 0;
function boot(web, data = {}, setup, language = "en") {
  const dom = new JSDOM(fs.readFileSync(path.join(web, "index.html"), "utf8"), {
    runScripts: "outside-only", url: "https://setup-test.invalid/", pretendToBeVisual: true });
  const w = dom.window, messages = [], timers = [];
  w.setTimeout = (fn, delay) => { const timer = { fn, delay }; timers.push(timer); return timer; };
  w.clearTimeout = timer => { if (timer) timer.cancelled = true; };
  w.setInterval = () => 0; w.requestAnimationFrame = () => 0;
  w.HTMLElement.prototype.scrollIntoView = () => {};
  w.TextEncoder = TextEncoder; w.TextDecoder = TextDecoder;
  w.__MAGNOLIE_BRUECKE__ = "setupTest";
  w.webkit = { messageHandlers: { setupTest: { postMessage: text => messages.push(JSON.parse(text)) } } };
  w.eval(fs.readFileSync(path.join(web, "i18n.js"), "utf8"));
  if (language !== "en") w.eval(fs.readFileSync(path.join(web, "i18n", language + ".js"), "utf8"));
  w.MagnolieI18n.setLocale(language);
  w.eval(normativeTimezones);
  w.eval(fs.readFileSync(path.join(web, "appearance.js"), "utf8"));
  w.eval(fs.readFileSync(path.join(web, "anwendung.js"), "utf8"));
  w.App.init({ daten: data, neu: false, setupSelections: setup, regional: { language, timeZone: "UTC" } });
  const t = w.OrganizerTest;
  const saves = () => messages.filter(m => m.cmd === "speichern");
  return { w, t, messages, saves, close: () => w.close(),
    start() { for (const timer of timers.splice(0).filter(t => t.delay === 0 && !t.cancelled)) timer.fn(); },
    ack(ok = true) { const save = saves().at(-1); assert.ok(save); w.App.gespeichert({ id: save.id, ok }); },
    holidays: () => messages.filter(m => m.cmd === "feiertage"),
    save() { t.speichereJetzt(); const save = saves().at(-1); this.ack(); return save.text; }
  };
}
const address = { firstName: "Ada", lastName: "Example", street: "Example 1", postalCode: "01067",
  city: "Dresden", country: "DE", state: "DE-SN" };
const selection = (more = {}) => ({ address, addressChanged: true, schoolHolidays: false, schoolHolidayRegion: "", ...more });
function watermark(app, date) {
  const day = app.w.document.createElement("div");
  app.w.MagnolieAppearance.day(day, date);
  return day.querySelector("[data-appearance-watermark]")?.dataset.appearanceWatermark ?? "";
}
function locationSettings(app) {
  app.t.oeffneEinstellungen();
  app.w.document.querySelector("#einst-tab-ort").click();
  return app.w.document;
}
function selectLocation(app, doc, selector, value) {
  const select = doc.querySelector(selector);
  select.value = value;
  assert.equal(select.value, value);
  select.dispatchEvent(new app.w.Event("change"));
}
for (const web of inputs.webRoots.map(inputs.resolve)) {
  const date = "2026-12-06";
  const observance = (id, source, title, extra = {}) => ({
    id, uid: id, datum: date, titel: title, notiz: "Gedenktag",
    kalenderQuelle: { id: source }, ...extra
  });
  const rows = [
    observance("nicholas-a", "calendar-a", "Nikolaustag"),
    observance("nicholas-b", "calendar-b", "Nikolaustag"),
    observance("advent-a", "calendar-a", "Zweiter Advent"),
    observance("advent-b", "calendar-b", "Zweiter Advent"),
    observance("same-source", "calendar-a", "Nikolaustag"),
    observance("service", "calendar-b", "Zweiter Advent", { zeit: "10:00" }),
    observance("market", "calendar-b", "Nikolaustag", { ort: "Marktplatz" }),
    observance("personal", "", "Nikolaustag"),
    observance("ordinary-a", "calendar-a", "Treffen", { notiz: "" }),
    observance("ordinary-b", "calendar-b", "Treffen", { notiz: "" })
  ];
  const calendar = boot(web, { termine: rows, einstellungen: { ansicht: "day" } });
  try {
    const displayed = () => plain(calendar.t.termineAm(date, true)).map(row => row.id).sort();
    assert.deepEqual(displayed(), [
      "advent-a", "market", "nicholas-a", "ordinary-a", "ordinary-b", "service"
    ]);
    const saved = JSON.parse(calendar.save());
    assert.deepEqual(saved.termine.map(row => row.id), rows.map(row => row.id));
    assert.equal(calendar.t.feiertageAm(date, true).length, 0, "Observances are not public holidays");
    assert.equal(watermark(calendar, date), "boots", "Default motif appears before opening settings");
    count++;
    const reported = saved.termine.slice(0, 4);
    for (const termine of [
      reported.filter(row => row.kalenderQuelle.id === "calendar-a"),
      reported,
      reported.map(row => ({ ...row, kalenderQuelle: {} }))
    ]) {
      const reopened = boot(web, { ...saved, termine });
      try {
        reopened.t.zustand().kalender.tag = "2026-12-04";
        reopened.w.document.querySelector('[data-fokus="kalender:tage-vor"]').click();
        const titles = reopened.w.document.querySelectorAll("#inhalt-links .tages-ganztags .tt-titel");
        assert.deepEqual(Array.from(titles, node => node.textContent), ["Nikolaustag", "Zweiter Advent"]);
      } finally { reopened.close(); }
    }
  } finally { calendar.close(); }

  // The same calendar feed can provide a normalized row and a raw DATE row
  // under different source IDs. Neither uses the literal "Gedenktag" marker.
  const imported = (id, uid, source, titel, raw = []) => ({
    id, uid, datum: date, titel, sync: true, notiz: "Gedenk- und Festtage",
    icsQuelleId: source, kalenderQuelle: { id: source },
    icsRoundtrip: ["TRANSP:TRANSPARENT", ...raw]
  });
  const dateFields = ["DTSTART;VALUE=DATE:20261206", "DTEND;VALUE=DATE:20261207"];
  const importedRows = [
    imported("nicholas-normalized", "nicholas@calendar.invalid", "calendar-a", "Nikolaustag"),
    imported("nicholas-raw", "nicholas@calendar.invalid", "calendar-b", "Nikolaustag", dateFields),
    imported("advent-normalized", "advent@calendar.invalid", "calendar-a", "Zweiter Advent"),
    imported("advent-raw", "advent@calendar.invalid", "calendar-b", "Zweiter Advent", dateFields),
    imported("nicholas-unrelated", "other@calendar.invalid", "calendar-b", "Nikolaustag"),
    { ...imported("advent-private", "advent@calendar.invalid", "calendar-c", "Zweiter Advent"), vertraulich: true }
  ];
  const synced = boot(web, { termine: importedRows, einstellungen: { ansicht: "day" } });
  try {
    synced.t.zustand().kalender.tag = "2026-12-04";
    synced.w.document.querySelector('[data-fokus="kalender:tage-vor"]').click();
    const titles = synced.w.document.querySelectorAll("#inhalt-links .tages-ganztags .tt-titel");
    assert.deepEqual(Array.from(titles, node => node.textContent),
      ["Nikolaustag", "Nikolaustag", "Zweiter Advent", "Zweiter Advent"]);
    assert.equal(synced.t.feiertageAm(date, true).length, 0);
    assert.deepEqual(JSON.parse(synced.save()).termine.map(row => row.id), importedRows.map(row => row.id));
    count++;
  } finally { synced.close(); }

  const permissions = boot(web);
  try {
    permissions.t.oeffneEinstellungen();
    permissions.w.document.querySelector("#einst-tab-sync").click();
    const status = { verfuegbar: true, buchOk: true, kalender: [], adressbuecher: [],
      originalKontaktUpdates: { verfuegbar: true, freigaben: 0 } };
    permissions.w.App.edsStatus(status);
    const doc = permissions.w.document;
    const panel = () => doc.querySelector("#sync-kontaktabgleich");
    assert.equal(panel().open, false);
    assert.deepEqual(Array.from(panel().querySelectorAll("button"), button => button.textContent),
      ["Original contact sources", "Revoke"]);
    assert.equal(doc.querySelector("#sync-wahl > .knopfreihe"), null);
    panel().querySelector("summary").click();
    assert.equal(panel().open, true);
    permissions.w.App.edsStatus(status);
    assert.equal(panel().open, true, "Status refresh keeps the expanded scope");
    assert.ok(!permissions.messages.some(msg => msg.cmd?.startsWith("kontakt_originalquellen_")));
    permissions.w.App.edsStatus({ ...status, verfuegbar: false });
    assert.equal(panel().open, true, "Revocation remains available without a provider connection");
    const revoke = Array.from(panel().querySelectorAll("button")).find(button => button.textContent === "Revoke");
    revoke.click();
    assert.deepEqual(permissions.messages.filter(msg => msg.cmd?.startsWith("kontakt_originalquellen_")),
      [{ cmd: "kontakt_originalquellen_widerrufen", dauerhaft: true }]);
    count++;
  } finally { permissions.close(); }

  const publicHoliday = {
    id: "public-a", von: "2026-12-25", bis: "2026-12-25", art: "public-holiday",
    name: "Weihnachten", country: "DE", nationwide: true
  };
  const publicRows = [publicHoliday, { ...publicHoliday, id: "public-b" },
    { ...publicHoliday, id: "bank", providerType: "Bank" },
    { ...publicHoliday, id: "school", art: "school-holiday" }];
  const cached = boot(web, { feiertage: publicRows, einstellungen: { ort: { land: "DE" } } });
  try {
    assert.deepEqual(plain(cached.t.feiertageAm(publicHoliday.von, true)).map(row => row.id), ["public-a", "bank", "school"]);
    assert.deepEqual(JSON.parse(cached.save()).feiertage.map(row => row.id), publicRows.map(row => row.id));
    count++;
  } finally { cached.close(); }

  for (const language of locales) {
    const b = boot(web, {}, selection({ schoolHolidays: true, schoolHolidayRegion: "DE-SN" }), language);
    try {
      assert.equal(b.t.daten().einstellungen.adressen.route, true);
      assert.equal(b.t.daten().einstellungen.ort.region, "DE-SN");
      const catalog = language === "en" ? null : JSON.parse(inputs.read(
         "magnolie-organizer-windows/app/native-i18n.json")).locales[language];
      if (catalog) {
        assert.notEqual(catalog[key], key); assert.notEqual(catalog[unavailable], unavailable);
        assert.ok(catalog[key].includes("%(state)s"));
      }
      assert.equal(b.holidays().length, 0, "No request before durable Finish settings");
      b.start(); assert.equal(b.holidays().length, 0);
      b.ack(); assert.equal(b.holidays().length, 1);
      assert.deepEqual(plain(b.holidays()[0].regionen), []);
      assert.equal(b.holidays()[0].region, "DE-SN");
      assert.equal(b.holidays()[0].ferien, true);
      // Repeated delivery in the same web session cannot apply/import twice.
      if (b.t.uebernehmeSetupAbsichten) b.t.uebernehmeSetupAbsichten({ setupSelections: selection() });
      assert.equal(b.t.daten().einstellungen.ort.ferien, true);
      assert.equal(b.holidays().length, 1);
      count++;
    } finally { b.close(); }
  }
  for (const [country, state, bound, expected] of [
    ["DE", "DE-SN", "DE-SN", true], ["AT", "AT-9", "AT-9", true], ["CH", "CH-ZH", "CH-ZH", true],
    ["DE", "Sachsen", "DE-SN", true], ["AT", "DE-SN", "DE-SN", false],
    ["DE", "DE-BY", "DE-SN", false], ["DE", "Unknown", "Unknown", false],
    ["US", "California", "California", false], ["FR", "Paris", "Paris", false], ["", "", "", false]
  ]) {
    const b = boot(web, {}, selection({ address: { ...address, country, state }, schoolHolidays: true, schoolHolidayRegion: bound }));
    try { b.start(); if (expected) b.ack(); assert.equal(b.holidays().length, expected ? 1 : 0); count++; }
    finally { b.close(); }
  }
  for (const partial of [{}, { firstName: "Ada", lastName: "Example 2" }, { street: "Example", city: "City" }, { country: "DE", state: "DE-SN" }]) {
    const b = boot(web, {}, selection({ address: partial }));
    try { assert.equal(b.t.daten().einstellungen.adressen.route, false); b.start(); assert.equal(b.holidays().length, 0); count++; }
    finally { b.close(); }
  }
  for (const [country, state, code] of [
    ["FR", "Paris", "FR-RU"], ["BE", "Brussels", "BE-NL"], ["NL", "Utrecht", "NL-MI"]
  ]) {
    for (const [explicit, token, expected] of [[false, code, false], [true, code, true], [true, "DE-SN", false]]) {
      const b = boot(web, {}, selection({ address: { ...address, country, state },
        schoolHolidays: true, schoolHolidayRegion: token, schoolHolidayAreaExplicit: explicit }));
      try {
        const ort = b.t.daten().einstellungen.ort;
        assert.equal(ort.land, country);
        assert.equal(ort.region, expected ? code : "", "Only the independent consent chooses the school area");
        assert.equal(ort.setupFerienAbruf, expected);
        assert.equal(ort.motivLand, expected ? country : "");
        assert.equal(ort.motivRegion, expected ? code : "");
        b.start();
        assert.equal(b.holidays().length, 0);
        if (expected) {
          b.ack();
          assert.equal(b.holidays().length, 1);
          assert.equal(b.holidays()[0].region, code);
          assert.equal(b.holidays()[0].regionErforderlich, false);
        }
        count++;
      } finally { b.close(); }
    }
  }
  for (const language of ["en", "fr"]) {
    const frenchAddress = { ...address, country: "FR", state: "Paris" };
    const b = boot(web, {}, selection({ address: frenchAddress }), language);
    try {
      const d = locationSettings(b);
      const ort = b.t.daten().einstellungen.ort;
      assert.equal(ort.land, "FR");
      assert.equal(watermark(b, "2026-07-14"), "", "An address or language cannot choose the watermark");
      assert.equal(watermark(b, "2027-05-01"), "");
      const years = d.querySelector("#ort-jahre");
      const year = Number(years.options[0].value);
      assert.ok(Number.isInteger(year));
      years.value = String(year);
      const fetch = d.querySelector("#ort-abrufen");
      fetch.click();
      assert.equal(b.holidays().length, 1);
      const date = `${year}-05-01`;
      b.w.App.feiertageErgebnis({ jahre: [year], feiertage: [
        { id: "fr-public", von: date, bis: date, name: "Fête du Travail", art: "public-holiday",
          country: "FR", region: "", regions: [], nationwide: true }
      ] });
      assert.equal(b.t.feiertageAm(date, true).length, 1);
      assert.equal(watermark(b, date), "", "Provider entries cannot authorize a motif");
      assert.equal(d.querySelector("#ort-motiv-bestaetigen"), null);
      selectLocation(b, d, "#ort-land", "DE");
      selectLocation(b, d, "#ort-land", "FR");
      assert.equal(ort.motivLand, "FR");
      assert.equal(b.holidays().length, 1, "Calendar selection does not fetch holidays again");
      assert.equal(watermark(b, date), "may-lily-of-the-valley");
      assert.equal(watermark(b, "2026-07-14"), "french-rosette");
      const saved = JSON.parse(b.save());
      const reopened = boot(web, saved, undefined, language === "en" ? "fr" : "en");
      try {
        assert.equal(watermark(reopened, date), "may-lily-of-the-valley");
        assert.equal(reopened.t.feiertageAm(date, true).length, 1);
        const settings = locationSettings(reopened);
        selectLocation(reopened, settings, "#ort-land", "DE");
        assert.equal(watermark(reopened, "2026-07-14"), "");
        assert.equal(watermark(reopened, date), "");
        assert.equal(watermark(reopened, "2026-04-30"), "");
        selectLocation(reopened, settings, "#ort-region", "DE-SN");
        assert.equal(watermark(reopened, "2026-04-30"), "walpurgis-broom");
        settings.querySelector("#ort-alle-regionen").click();
        assert.equal(watermark(reopened, "2026-04-30"), "");
        assert.equal(watermark(reopened, "2026-10-03"), "unity-gate");
      } finally { reopened.close(); }
      const implicit = boot(web, saved, selection({ address: { ...address, country: "DE", state: "DE-SN" } }));
      try {
        assert.equal(watermark(implicit, "2026-04-30"), "");
        assert.equal(watermark(implicit, "2026-10-03"), "");
        assert.equal(watermark(implicit, "2026-07-14"), "");
        const returnToFrance = boot(web, JSON.parse(implicit.save()), selection({ address: frenchAddress }));
        try {
          assert.equal(watermark(returnToFrance, "2026-07-14"), "");
          assert.equal(watermark(returnToFrance, "2027-05-01"), "");
        }
        finally { returnToFrance.close(); }
      } finally { implicit.close(); }
      count++;
    } finally { b.close(); }
  }
  const existing = { einstellungen: { adressen: { absender: "Existing 2\n8000 Zürich", route: false,
    land: "CH", landCode: "CH", karten: "openstreetmap" }, ort: { land: "CH", region: "CH-ZH", ferien: true } } };
  for (const setup of [undefined, selection({ setupSkipped: true }), selection({ address: { country: "DE" }, addressChanged: false })]) {
    const b = boot(web, existing, setup);
    try { const e = b.t.daten().einstellungen;
      assert.equal(e.adressen.absender, existing.einstellungen.adressen.absender);
      assert.equal(e.adressen.route, false); assert.equal(e.adressen.landCode, "CH");
      assert.equal(e.adressen.karten, "openstreetmap"); assert.equal(e.ort.land, "CH");
      b.start(); assert.equal(b.holidays().length, 0); count++;
    } finally { b.close(); }
  }
  for (const route of [false, true]) {
    const b = boot(web, { einstellungen: { adressen: { route } } }, selection());
    try { assert.equal(b.t.daten().einstellungen.adressen.route, route); count++; } finally { b.close(); }
  }
  const b = boot(web, {}, selection({ schoolHolidays: true, schoolHolidayRegion: "DE-SN" }));
  try {
    b.start(); b.ack();
    const { land, region, jahre } = b.holidays()[0];
    assert.equal(jahre.length, 2);
    const start = `${jahre[0]}-10-12`, end = `${jahre[0]}-10-24`;
    const result = { jahre, feiertage: [
      { von: start, bis: end, name: "Herbstferien", art: "school-holiday", country: land, region, regions: [region] }
    ] };
    b.w.App.feiertageErgebnis(result); b.w.App.feiertageErgebnis(result);
    assert.equal(b.t.daten().feiertage.length, 1, "Repeated response does not duplicate the cache");
    assert.equal(b.t.daten().termine.length, 0, "Holidays never become appointments or recurrence jobs");
    assert.equal(b.t.feiertageAm(start, true).length, 1);
    const dir = fs.mkdtempSync("/tmp/opencode/setup-holiday-restart-");
    try {
      fs.writeFileSync(path.join(dir, "daten.json"), b.save());
      const restartData = JSON.parse(fs.readFileSync(path.join(dir, "daten.json")));
      restartData.termine = [{ id: "ics-school", uid: "ics-school", sync: true, titel: "Herbstferien (SN)",
        datum: start, endDatum: end }, { id: "ordinary", titel: "Ordinary series", datum: start,
        zeit: "09:00", wiederholung: { art: "weekly" } }];
      const restarted = boot(web, restartData);
      try {
        restarted.start(); assert.equal(restarted.holidays().length, 0);
        assert.equal(restarted.t.daten().feiertage.length, 1);
        assert.equal(restarted.t.daten().einstellungen.ort.ferien, true);
        assert.equal(restarted.t.feiertageAm(start, true).length, 1);
        const appointments = restarted.t.termineAm(start, true);
        assert.ok(appointments.length > 0 && appointments.every(t => t.id === "ordinary"),
          "An imported holiday stays out of ordinary appointments");
        const ordinary = JSON.stringify(restarted.t.daten().termine);
        restarted.t.oeffneEinstellungen();
        restarted.w.document.querySelector("#einst-tab-ort").click();
        const check = restarted.w.document.querySelector("#ort-ferien");
        assert.equal(check.checked, true); check.click();
        assert.equal(restarted.t.feiertageAm(start, true).length, 0);
        assert.equal(restarted.t.daten().feiertage.length, 1, "View filter preserves cache");
        assert.equal(JSON.stringify(restarted.t.daten().termine), ordinary, "View filter does not change ordinary Planner series");
        const disabled = boot(web, JSON.parse(restarted.save()));
        try { disabled.start(); assert.equal(disabled.holidays().length, 0);
          assert.equal(disabled.t.feiertageAm(start, true).length, 0); }
        finally { disabled.close(); }
        count++;
      } finally { restarted.close(); }
    } finally { fs.rmSync(dir, { recursive: true }); }
  } finally { b.close(); }
  for (const failedSave of [true, false]) {
    const b = boot(web, {}, selection({ schoolHolidays: true, schoolHolidayRegion: "DE-SN" }));
    try {
      b.start(); b.ack(!failedSave);
      if (failedSave) assert.equal(b.holidays().length, 0);
      else {
        b.w.App.feiertageErgebnis({ fehler: "Offline fixture" });
        assert.equal(b.t.daten().einstellungen.ort.setupFerienAbruf, true);
        const retry = boot(web, JSON.parse(b.save()));
        try { retry.start(); retry.ack(); assert.equal(retry.holidays().length, 1); }
        finally { retry.close(); }
      }
      count++;
    } finally { b.close(); }
  }
  for (const beforeAck of [true, false]) {
    const b = boot(web, {}, selection({ schoolHolidays: true, schoolHolidayRegion: "DE-SN" }));
    try {
      b.start();
      if (!beforeAck) b.ack();
      b.t.daten().einstellungen.ort.region = "DE-BY";
      if (beforeAck) { b.ack(); assert.equal(b.holidays().length, 0); }
      else {
        const { jahre, land, region } = b.holidays()[0];
        const day = `${jahre[0]}-10-12`;
        b.w.App.feiertageErgebnis({ jahre, feiertage: [
          { von: day, bis: day, name: "old", art: "school-holiday", country: land, region, regions: [region] }
        ] });
        assert.equal(b.t.daten().feiertage.length, 0);
      }
      count++;
    } finally { b.close(); }
  }
}
console.log(`Setup holidays: ${count} cross-desktop cases passed; ${locales.length} languages.`);
