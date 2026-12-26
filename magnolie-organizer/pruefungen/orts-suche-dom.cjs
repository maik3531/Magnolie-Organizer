"use strict";
// Node 22 + jsdom. MAGNOLIE_TIMEZONES_JS may point to a previously generated asset.
const assert = require("node:assert/strict");
const fs = require("node:fs"), path = require("node:path");
const { JSDOM } = require("jsdom");
const tick = () => new Promise(resolve => setImmediate(resolve));

async function probe(root, setup) {
  const read = file => fs.readFileSync(path.resolve(__dirname, root, file), "utf8");
  const dom = new JSDOM(read("index.html"), {
    runScripts: "outside-only", url: "https://places.invalid/", pretendToBeVisual: true
  });
  const w = dom.window, d = w.document, q = selector => d.querySelector(selector);
  const messages = [], calls = [], errors = [];
  try {
    w.addEventListener("error", event => errors.push(event.message));
    w.setInterval = w.setTimeout = w.requestAnimationFrame = () => 0;
    w.HTMLElement.prototype.scrollIntoView = () => {};
    Object.defineProperty(w.crypto, "subtle", { value: require("node:crypto").webcrypto.subtle });
    Object.assign(w, { TextEncoder, TextDecoder, __MAGNOLIE_BRUECKE__: "probe" });
    w.webkit = { messageHandlers: { probe: { postMessage: value => messages.push(JSON.parse(value)) } } };
    const exercise = setup?.(w);
    for (const file of [process.env.MAGNOLIE_TIMEZONES_JS || "normative-timezones.js", "i18n.js",
      "zeichenblatt.js", "appearance.js", "mcp-protocol.js", "anwendung.js"]) w.eval(read(file));
    await tick();
    const t = w.OrganizerTest;
    const init = async (absender = "Private\n01067 Dresden", extra = {}) => {
      w.App.init({ neu: false, regional: { language: "en", timeZone: "UTC" },
        daten: { kontakte: [{ id: "local", nachname: "Museum Lokal" }],
          einstellungen: { adressen: { absender, ...extra } } } });
      t.oeffneBuch();
      await t.wechsel("adressen");
    };
    const option = () => {
      t.oeffneEinstellungen();
      q("#einst-tab-adressen").click();
      return q("#adressen-ortssuche");
    };
    const toggleOption = expected => {
      const box = option();
      assert.equal(box.checked, expected);
      const notice = q("details.ortsquellen");
      assert.equal(notice.previousElementSibling.contains(box), true);
      assert.equal(notice.open, false);
      const summary = notice.querySelector("summary");
      assert.match(summary.textContent, /GeoNames \/ Overture Maps/);
      const counts = [messages.length, calls.length];
      summary.click();
      assert.ok(notice.open);
      const text = notice.querySelector("pre");
      assert.equal(text.tabIndex, 0);
      assert.equal(text.children.length, 0);
      assert.equal(text.textContent, read("places-NOTICE.txt"));
      assert.equal(notice.querySelector("a, button, iframe"), null);
      assert.deepEqual([messages.length, calls.length], counts);
      assert.equal(box.checked, expected);
      box.click();
      t.schliesseEinstellungen();
    };
    const field = () => q("#kopf-links input.suchfeld");
    const globe = () => q(".kontakt-suchfeld > button.ortssuche");
    const gear = () => q(".kontakt-suchfeld > button.ortsoptionen");
    const list = () => q("#inhalt-links ul.liste");
    const detail = () => q("#inhalt-rechts .ort-details .ortstreffer");
    const choices = () => [...list().querySelectorAll("button.zeilen-aktion")];
    const input = text => {
      field().focus();
      field().value = text;
      field().dispatchEvent(new w.Event("input", { bubbles: true }));
    };
    const enter = opts => field().dispatchEvent(new w.KeyboardEvent("keydown",
      { key: "Enter", cancelable: true, bubbles: true, ...opts }));
    if (exercise) {
      await exercise({ t, q, init, option, input, enter, list, globe, tick });
      assert.deepEqual(errors, []);
      return;
    }
    await init();
    assert.equal(option(), null);
    assert.equal(q(".ortsquellen"), null);
    t.schliesseEinstellungen();
    assert.equal(globe(), null);
    w.MagnoliePlaces = {};
    assert.equal(option(), null);
    assert.equal(q(".ortsquellen"), null);
    t.schliesseEinstellungen();
    w.MagnoliePlaces = { hasDefaultPlace: true, search: (auftrag, { signal }) =>
      new Promise((resolve, reject) => calls.push({ auftrag, signal, resolve, reject })) };
    const before = JSON.stringify(t.daten());
    toggleOption(false);
    assert.equal(gear(), null);
    assert.equal(d.querySelectorAll(".ortssuche").length, 1);
    assert.equal(globe().getAttribute("aria-pressed"), "false");
    assert.ok(globe().title && globe().getAttribute("aria-label") && globe().querySelector("svg path"));
    assert.equal(globe().tabIndex, 0);
    input("Museum"); enter();
    assert.match(list().textContent, /Museum Lokal/);
    const original = field();
    const localCard = q("#inhalt-rechts .adr-spalte"), tabs = q("#abc-register");
    globe().focus(); globe().click();
    assert.equal(gear().getAttribute("aria-expanded"), "false");
    assert.ok(gear().title && gear().getAttribute("aria-label") && gear().tabIndex === 0);
    assert.ok(d.getElementById(gear().getAttribute("aria-controls")).hidden);
    assert.equal(d.activeElement, original);
    assert.equal(field().value, "Museum");
    assert.equal(globe().getAttribute("aria-pressed"), "true");
    assert.doesNotMatch(list().textContent, /Museum Lokal/);
    input("Tierärzte in Bautzen");
    field().dispatchEvent(new w.Event("compositionstart"));
    enter();
    field().dispatchEvent(new w.Event("compositionend"));
    for (const opts of [{ isComposing: true }, { keyCode: 229 }, { repeat: true }, { ctrlKey: true }]) enter(opts);
    assert.equal(calls.length, 0);
    enter();
    assert.equal(calls.length, 1);
    assert.deepEqual({ ...calls[0].auftrag }, { kategorie: "tierarzt", suchbegriff: "Tierarzt", ort: "Bautzen", ortExplizit: true });
    input("Museum");
    assert.ok(calls[0].signal.aborted);
    enter();
    assert.equal(calls[1].auftrag.ort, "");
    const hostile = "<img src=x onerror=alert(1)>";
    calls[1].resolve([hostile]);
    calls[0].resolve(["stale"]);
    await tick();
    assert.equal(list().textContent, hostile);
    assert.equal(list().querySelector("img"), null);
    assert.equal(detail().textContent, hostile);
    assert.equal(detail().querySelector("img"), null);
    assert.equal(d.activeElement, original);
    const rpc = async (method, params, id) => {
      await w.App.mcpRequest({ session: "a".repeat(48), invocation: "b".repeat(48),
        message: { jsonrpc: "2.0", method, params, ...(id ? { id } : {}) } });
      return messages.filter(m => m.cmd === "mcp_antwort").at(-1).response;
    };
    await rpc("initialize", { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "probe", version: "1" } }, 1);
    await rpc("notifications/initialized", {});
    const local = await rpc("tools/call", { name: "organizer_contacts_search", arguments: { query: "Museum" } }, 2);
    assert.match(JSON.stringify(local), /Museum Lokal/);
    assert.equal(calls.length, 2);
    assert.equal(list().textContent, hostile);
    assert.equal(JSON.stringify(t.daten()), before);
    enter();
    globe().click();
    assert.equal(field().value, "Museum");
    assert.equal(d.activeElement, original);
    assert.match(list().textContent, /Museum Lokal/);
    assert.equal(detail(), null);
    assert.ok(localCard.isConnected && !localCard.classList.contains("verborgen"));
    assert.equal(q("#abc-register"), tabs);
    globe().click();
    assert.ok(calls[2].signal.aborted);
    calls[2].resolve(["stale"]); await tick();
    assert.doesNotMatch(list().textContent, /stale|Museum Lokal/);
    enter(); calls[3].reject(new Error("private failure")); await tick();
    assert.doesNotMatch(list().textContent, /private failure|Museum Lokal/);
    enter(); toggleOption(true);
    assert.ok(calls[4].signal.aborted);
    assert.equal(globe(), null);
    calls[4].resolve(["stale"]); await tick();
    assert.doesNotMatch(list().textContent, /stale/);
    toggleOption(false);
    globe().click(); input("  "); enter();
    assert.equal(calls.length, 5);
    input("Museum"); enter();
    calls[5].resolve(["partial", { html: hostile }]); await tick();
    assert.equal(list().textContent, "partial");
    assert.equal(list().children.length, 1);
    enter(); calls[6].resolve(Array(40).fill("a".repeat(600))); await tick();
    assert.equal(choices().length, 30);
    assert.equal(detail(), null);
    assert.equal(list().firstChild.textContent.length, 500);

    const bahnhof = { name: "Bahnhof Bautzen", strasse: "Beispielplatz 1", plz: "02625", ort: "Bautzen",
      land: "Deutschland", cmd: "telefon_waehlen", url: "https://ignored.invalid/", dienst: "untrusted" };
    const nummer = { telefon: "+49 30 12345678" };
    const settings = t.daten().einstellungen.adressen;
    const actions = () => messages.filter(m => ["karte", "telefon_waehlen", "sozial"].includes(m.cmd));
    const letters = () => messages.filter(m => m.cmd === "brief");
    const buttonFor = (text, row = detail()) => [...row.querySelectorAll("button")].find(b => b.textContent === text);
    async function antwort(text, treffer) {
      input(text);
      const count = calls.length;
      enter();
      assert.equal(calls.length, count + 1);
      calls.at(-1).resolve(treffer);
      await tick();
      return choices();
    }
    async function suche(...treffer) {
      const buttons = await antwort("Bahnhof Bautzen", treffer);
      assert.deepEqual({ ...calls.at(-1).auftrag }, { kategorie: "bahnhof", suchbegriff: "Bahnhof", ort: "Bautzen", ortExplizit: true });
      return buttons;
    }
    const zeiten = "Mo–Fr 08:00–18:00\r\n\nSa 09:00–12:00";
    const sorted = await antwort("Hausarzt", [
      { name: "Unbekannt", entfernungMeter: null }, { name: "Weiter", entfernungMeter: 21.49 },
      { name: "Text", entfernungMeter: "2" }, { name: "Nah", entfernungMeter: 21.1, oeffnungszeiten: zeiten },
      { name: "Null", entfernungMeter: 0 }, { name: "Negativ", entfernungMeter: -7 },
      { name: "Gleich", entfernungMeter: 21.1 }, { name: "Fehlt" }, { name: "NaN", entfernungMeter: NaN },
      { name: "Unendlich", entfernungMeter: Infinity }, "Freitext"
    ]);
    assert.equal(calls.at(-1).auftrag.kategorie, "hausarzt");
    assert.deepEqual(sorted.map(b => b.querySelector(".obm").textContent),
      ["Null", "Nah", "Gleich", "Weiter", "Unbekannt", "Text", "Negativ", "Fehlt", "NaN", "Unendlich", "Freitext"]);
    assert.deepEqual([...list().querySelectorAll(".unt")].map(e => e.textContent), ["0 m", "21 m", "21 m", "21 m"]);
    assert.equal(list().querySelector(".ort-zeiten"), null);
    assert.equal(detail(), null);
    assert.equal(d.activeElement, field());
    const key = key => d.activeElement.dispatchEvent(new w.KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
    key("ArrowDown");
    assert.equal(d.activeElement, sorted[0]);
    key("ArrowDown");
    assert.equal(d.activeElement, sorted[1]);
    key("ArrowUp");
    assert.equal(d.activeElement, sorted[0]);
    key("ArrowDown");
    sorted[1].click();
    assert.equal(d.activeElement, sorted[1]);
    assert.equal(sorted[1].getAttribute("aria-current"), "true");
    assert.equal(detail().querySelectorAll(".ort-zeiten div").length, 2);
    key("Escape");
    assert.equal(d.activeElement, field());
    let compact = 0;
    w.Tablet = { openBookDetail(render) { compact++; render(); } };
    sorted[2].click();
    assert.equal(compact, 1);
    assert.equal(sorted[1].hasAttribute("aria-current"), false);
    assert.equal(detail().textContent, "Gleich");
    delete w.Tablet;
    const viele = await antwort("Hausarzt", [...Array(35).fill("Ohne Entfernung"), { name: "Nah", entfernungMeter: 10 }]);
    assert.equal(viele.length, 30);
    assert.equal(viele[0].textContent, "Nah10 m");
    const auswahl = await suche(bahnhof, nummer, { name: "Museum" }, { plz: "02625", ort: "Bautzen" },
      { lat: 51.17, lon: 14.42 }, { oeffnungszeiten: zeiten }, { name: "Praxis", oeffnungszeiten: hostile },
      { name: "Halle", telefon: "tel:123456789", oeffnungszeiten: "a".repeat(1201) },
      null, [], {}, false, { telefon: "+49 30 12345678;112" }, { telefon: "+999123456789" },
      { telefon: "*123#" }, { telefon: "112" }, { lat: 91, lon: 0 }, { name: {} },
      { oeffnungszeiten: "\u202e12:00" }, { oeffnungszeiten: " \n " }, { cmd: "karte", url: hostile });
    sorted[1].click();
    assert.equal(detail(), null);
    assert.equal(auswahl.length, 8);
    assert.equal(list().querySelector(".bildknopf"), null);
    const rows = auswahl.map(b => { b.click(); return detail(); });
    assert.deepEqual([...rows[0].querySelectorAll("button")].map(b => b.textContent), ["Letter", "Map"]);
    assert.equal(rows[0].querySelector(".ort-zeiten"), null);
    assert.equal(rows[1].querySelector("button").textContent, "Call");
    assert.match(rows[1].textContent, /\+493012345678/);
    assert.equal(rows[2].textContent, "Museum");
    assert.equal(rows[3].textContent, "02625 Bautzen");
    assert.equal(rows[4].textContent, "51.17, 14.42Map");
    assert.deepEqual([...rows[5].querySelectorAll(".ort-zeiten > *")].map(e => e.textContent),
      ["Opening hours", "Mo–Fr 08:00–18:00", "Sa 09:00–12:00"]);
    assert.equal(rows[6].querySelector(".ort-zeiten div").textContent, hostile);
    assert.equal(rows[7].textContent, "Halle");
    assert.ok(rows.every(row => !row.querySelector("a,img,script")));
    assert.equal(rows.reduce((n, row) => n + row.querySelectorAll("button").length, 0), 4);
    buttonFor("Map", rows[0]).click();
    buttonFor("Letter", rows[0]).click();
    assert.equal(letters().length, 0);
    assert.equal(actions().length, 0);
    auswahl[0].click();
    buttonFor("Map").click();
    assert.equal(actions().length, 1);
    const map = actions()[0];
    assert.equal(map.cmd, "karte");
    assert.equal(map.route, false);
    assert.equal(map.kontakt.strasse, bahnhof.strasse);
    assert.equal(map.kontakt.ort, "Bautzen");
    assert.doesNotMatch(JSON.stringify(map), /ignored|untrusted|telefon_waehlen/);
    auswahl[1].click();
    detail().querySelector("button").click();
    assert.ok(q(".anruf-dialog"), "Existing offline call guard");
    q(".anruf-dialog button").click();
    assert.equal(actions().length, 1);
    settings.route = true;
    await suche({ ...bahnhof, oeffnungszeiten: zeiten });
    const ziel = detail();
    const route = buttonFor("Route");
    assert.equal(route.textContent, "Route");
    assert.equal(ziel.querySelectorAll(".ort-zeiten div").length, 2);
    route.click();
    assert.equal(actions().length, 2);
    assert.equal(actions()[1].route, true);
    assert.equal(actions()[1].kontakt.plz, "02625");
    settings.karte = false;
    await suche(bahnhof);
    assert.equal(detail().querySelectorAll("button").length, 1);
    const layout = settings.briefLayout;
    settings.briefLayout = "din5008-a";
    buttonFor("Letter").click();
    assert.deepEqual(letters(), [{ cmd: "brief", absender: "Private\n01067 Dresden", layout: "din5008-a",
      kontakt: { anzeigename: bahnhof.name, anschriften: [{ strasse: bahnhof.strasse, plz: "02625",
        ort: "Bautzen", land: "Deutschland", region: "", typen: [] }] } }]);
    settings.briefLayout = layout;
    settings.karte = true;
    settings.route = false;
    await suche({ ...bahnhof, ...nummer });
    const buttons = [...detail().querySelectorAll("button")];
    assert.equal(buttons.length, 3);
    globe().click(); globe().click();
    for (const button of buttons) button.click();
    route.click();
    assert.equal(actions().length, 2);
    assert.equal(letters().length, 1);
    assert.equal(q(".anruf-dialog"), null);
    for (const b of await suche({ strasse: "https://ignored.invalid/1", ort: "Bautzen" }, { strasse: "Hauptstraße", ort: "Bautzen" })) {
      b.click();
      assert.equal(detail().querySelector("button"), null);
    }
    settings.kommunikation.anruf.art = "system";
    await suche({ telefon: "030 12345678", aktionZiel: "untrusted", cmd: "karte" });
    assert.equal(actions().length, 2);
    detail().querySelector("button").click();
    assert.equal(actions().length, 3);
    assert.deepEqual(actions()[2], { cmd: "sozial", dienst: "phone", wert: "+493012345678",
      aktionArt: "", aktionZiel: "", land: "DE" });
    settings.kommunikation.anruf.art = "magnolie";
    const ba = {
      name: "Arbeitsagentur", besucheranschrift: { strasse: "Neusalzaer Str. 2", plz: "02625", ort: "Bautzen" },
      postanschrift: { name: "Agentur für Arbeit Bautzen", plz: "02619", ort: "Bautzen", grossempfaenger: true,
        cmd: "untrusted", pfad: "/untrusted", vcardRoundtrip: ["ORG:untrusted"] },
      absender: "untrusted", layout: "untrusted", requestId: "untrusted", id: "local", telefon: nummer.telefon
    };
    settings.route = true;
    await antwort("Arbeitsamt Bautzen", [ba]);
    assert.match(detail().textContent, /Postal addressAgentur für Arbeit Bautzen02619 Bautzen/);
    assert.match(detail().textContent, /Visitor addressNeusalzaer Str\. 2, 02625 Bautzen/);
    assert.equal(letters().length, 1);
    const baBrief = buttonFor("Letter");
    settings.brief = false;
    baBrief.click();
    assert.equal(letters().length, 1);
    settings.brief = true;
    baBrief.click();
    assert.deepEqual(letters()[1], { cmd: "brief", absender: "Private\n01067 Dresden", layout,
      kontakt: { anzeigename: "Agentur für Arbeit Bautzen", anschriften: [
        { strasse: "", plz: "02619", ort: "Bautzen", land: "", region: "", typen: [] }
      ] } });
    buttonFor("Route").click();
    assert.equal(actions()[3].route, true);
    assert.equal(actions()[3].kontakt.strasse, "Neusalzaer Str. 2");
    assert.equal(actions()[3].kontakt.plz, "02625");
    assert.doesNotMatch(JSON.stringify(actions()[3]), /02619|untrusted/);
    settings.route = false;
    await suche({ postanschrift: ba.postanschrift });
    assert.deepEqual([...detail().querySelectorAll("button")].map(b => b.textContent), ["Letter"]);
    baBrief.click();
    assert.equal(letters().length, 2);
    settings.brief = false;
    await suche(bahnhof);
    assert.equal(buttonFor("Letter"), undefined);
    assert.ok(buttonFor("Map"));
    settings.brief = true;
    const badPost = [null, [], {}, "02619 Bautzen", { plz: "02619", ort: "Bautzen" },
      { ...ba.postanschrift, grossempfaenger: "true" }, { ...ba.postanschrift, plz: "2619" },
      { ...ba.postanschrift, strasse: "Hauptstr. 2" }, { ...ba.postanschrift, strasse: "\n" },
      { ...ba.postanschrift, name: "A\nB" }, { ...ba.postanschrift, ort: "Bautzen\u2028X" }];
    const invalid = await suche({ ...bahnhof, besucheranschrift: ba.besucheranschrift },
      { ...bahnhof, name: "" }, { ...bahnhof, plz: "" }, { ...bahnhof, strasse: "Hauptstraße" },
      ...badPost.map(postanschrift => ({ ...bahnhof, postanschrift })));
    assert.equal(invalid.length, badPost.length + 4);
    for (const b of invalid) {
      b.click();
      assert.equal(buttonFor("Letter"), undefined);
    }
    const storage = () => JSON.stringify([w.localStorage, w.sessionStorage]);
    const initialStorage = storage();
    input("Augenarzt Thomas Köln");
    const start = calls.length;
    gear().click();
    const city = q("#ortsbereich input"), radius = q("#ortsbereich select");
    assert.equal(d.querySelectorAll("#kopf-links input[type=search]").length, 1);
    assert.equal(gear().getAttribute("aria-expanded"), "true");
    assert.equal(q("#ortsbereich").hidden, false);
    assert.equal(d.activeElement, city);
    assert.ok(city.getAttribute("aria-label") && radius.getAttribute("aria-label"));
    assert.equal(field().value, "Augenarzt Thomas Köln");
    assert.deepEqual([...radius.options].map(o => Number(o.value)), [1, 5, 10, 25, 50, 100]);
    assert.equal(radius.value, "10");
    function place(value) {
      city.focus();
      city.value = value;
      city.dispatchEvent(new w.Event("input", { bubbles: true }));
    }
    place("Bautzen");
    city.dispatchEvent(new w.Event("compositionstart"));
    key("Enter");
    city.dispatchEvent(new w.Event("compositionend"));
    for (const params of [{ isComposing: true }, { keyCode: 229 }, { repeat: true }])
      city.dispatchEvent(new w.KeyboardEvent("keydown", { key: "Enter", bubbles: true, ...params }));
    assert.equal(calls.length, start);
    key("Enter");
    const first = calls.at(-1);
    assert.deepEqual({ ...first.auftrag }, { erweitert: true, kategorie: "augenarzt", suchbegriff: "Augenarzt Thomas Köln",
      ort: "Bautzen", ortExplizit: true, radiusKm: 10 });
    radius.value = "25";
    radius.dispatchEvent(new w.Event("change", { bubbles: true }));
    assert.ok(first.signal.aborted);
    first.resolve([bahnhof]); await tick();
    assert.equal(detail(), null);
    place("Köln");
    input("Augenarzt Thomas");
    assert.equal(calls.length, start + 1);
    enter();
    assert.deepEqual({ ...calls.at(-1).auftrag }, { ...first.auftrag, suchbegriff: "Augenarzt Thomas", ort: "Köln", radiusKm: 25 });
    calls.at(-1).resolve([bahnhof]); await tick();
    const oldLetter = buttonFor("Letter");
    place("");
    oldLetter.click();
    assert.equal(detail(), null);
    assert.equal(letters().length, 2);
    const raw = "  Museen  in Ko\u0308ln bei mir  ";
    input(raw); enter();
    assert.deepEqual({ ...calls.at(-1).auftrag }, { erweitert: true, kategorie: "museum", suchbegriff: raw,
      ort: "", ortExplizit: false, radiusKm: 25 });
    const late = calls.at(-1);
    key("Escape");
    assert.equal(d.activeElement, gear());
    assert.ok(q("#ortsbereich").hidden && late.signal.aborted);
    late.resolve([bahnhof]); await tick();
    assert.equal(detail(), null);
    assert.equal(field().value, raw);
    gear().click();
    assert.equal(radius.value, "25");
    place("02625");
    key("Enter");
    assert.equal(calls.at(-1).auftrag.ort, "02625");
    calls.at(-1).resolve([bahnhof]); await tick();
    const oldMap = buttonFor("Map");
    gear().click();
    oldMap.click();
    assert.equal(actions().length, 4);
    assert.equal(calls.length, start + 4);
    await suche(bahnhof); // The folded mode still uses the original parser contract.
    globe().click();
    assert.equal(gear(), null);
    assert.equal(q("#ortsbereich"), null);
    assert.equal(field().value, "Bahnhof Bautzen");
    assert.equal(storage(), initialStorage);
    toggleOption(true);
    assert.equal(detail(), null);
    assert.equal(JSON.stringify(t.daten()), before);
    for (const lock of [false, true]) {
      toggleOption(false);
      assert.equal(globe().getAttribute("aria-pressed"), "false");
      globe().click(); input("Museum"); enter();
      assert.equal(q("#ortsbereich select").value, "10");
      const pending = calls.at(-1);
      assert.ok(!pending.signal.aborted);
      if (lock) w.App.init({ gesperrt: true });
      else await init();
      assert.ok(pending.signal.aborted);
      pending.resolve(["stale"]); await tick();
      assert.equal(globe(), null);
      assert.doesNotMatch(d.body.textContent, /stale/);
    }
    await init();
    toggleOption(false);
    globe().click();
    await suche({ ...bahnhof, ...nummer });
    const stale = [...detail().querySelectorAll("button")];
    assert.equal(stale.length, 3);
    w.App.init({ gesperrt: true });
    for (const button of stale) button.click();
    assert.equal(actions().length, 4);
    assert.equal(letters().length, 2);
    assert.equal(q(".anruf-dialog"), null);
    assert.equal(globe(), null);
    await init("");
    const noAddress = JSON.stringify(t.daten()), fixes = [], listeners = new Set();
    const provider = w.MagnoliePlaces;
    delete provider.hasDefaultPlace;
    provider.locate = opts => new Promise((resolve, reject) => fixes.push({ opts, resolve, reject }));
    provider.addEventListener = (name, fn) => { assert.equal(name, "connectivitychange"); listeners.add(fn); };
    provider.removeEventListener = (name, fn) => { assert.equal(name, "connectivitychange"); listeners.delete(fn); };
    const native = online => {
      provider.online = online;
      for (const fn of listeners) fn({ type: "connectivitychange" });
    };
    const network = onLine => {
      Object.defineProperty(w.navigator, "onLine", { value: onLine, configurable: true });
      w.dispatchEvent(new w.Event(onLine ? "online" : "offline"));
    };
    const locate = () => q(".ortsbereich button");
    const localCity = () => q(".ortsbereich input");
    const baseline = calls.length;
    network(false);
    toggleOption(false);
    assert.equal(listeners.size, 1);
    assert.ok(globe().disabled);
    globe().click(); input("Museum"); enter();
    assert.match(list().textContent, /Museum Lokal/);
    native(false); network(true);
    assert.ok(globe().disabled);
    native(true);
    assert.ok(!globe().disabled);
    globe().click();
    assert.equal(d.activeElement, localCity());
    assert.equal(gear().getAttribute("aria-expanded"), "true");
    input("Museum"); enter();
    assert.equal(calls.length, baseline);
    assert.equal(fixes.length, 0);
    input("Arbeitsamt Bautzen"); enter();
    assert.deepEqual({ ...calls.at(-1).auftrag }, { erweitert: true, radiusKm: 10,
      kategorie: "arbeitsagentur", suchbegriff: "Agentur für Arbeit", ort: "Bautzen", ortExplizit: true });
    calls.at(-1).resolve([]); await tick();
    assert.ok(!globe().disabled);
    gear().click(); gear().click();
    input("Arbeitsamt Bautzen"); enter();
    assert.equal(calls.length, baseline + 1);
    locate().click();
    assert.deepEqual(Object.keys(fixes[0].opts), ["signal"]);
    fixes[0].reject(new Error("denied")); await tick();
    assert.equal(d.activeElement, localCity());
    localCity().value = "Köln";
    localCity().dispatchEvent(new w.Event("input"));
    key("Enter");
    assert.equal(calls.at(-1).auftrag.suchbegriff, "Arbeitsamt Bautzen");
    assert.equal(calls.at(-1).auftrag.ort, "Köln");
    calls.at(-1).reject(new Error("single error")); await tick();
    assert.ok(!globe().disabled);
    input("Museum");
    localCity().value = "";
    localCity().dispatchEvent(new w.Event("input"));
    for (const fix of [{ lat: 91, lon: 14 }, { lat: 51, lon: NaN }, { lat: "51", lon: 14 }]) {
      locate().click(); fixes.at(-1).resolve(fix); await tick();
      input("Museum"); enter();
      assert.equal(calls.length, baseline + 2);
    }
    locate().click();
    fixes.at(-1).resolve({ lat: 51, lon: 14, address: "private" }); await tick();
    assert.equal(calls.length, baseline + 2);
    input("Museum"); enter();
    assert.deepEqual(JSON.parse(JSON.stringify(calls.at(-1).auftrag)), {
      erweitert: true, radiusKm: 10, kategorie: "museum", suchbegriff: "Museum",
      ort: "", ortExplizit: false, position: { lat: 51, lon: 14 }
    });
    calls.at(-1).resolve([bahnhof]); await tick();
    enter();
    assert.equal(calls.length, baseline + 3);
    assert.equal(d.activeElement, localCity());
    localCity().value = "Bautzen";
    localCity().dispatchEvent(new w.Event("input"));
    input("Arbeitsamt Bautzen"); enter();
    calls.at(-1).resolve([bahnhof]); await tick();
    const offlineLetter = buttonFor("Letter");
    network(false);
    offlineLetter.click();
    assert.equal(letters().length, 2);
    assert.equal(field().value, "Arbeitsamt Bautzen");
    input("Museum");
    assert.match(list().textContent, /Museum Lokal/);
    assert.ok(globe().disabled && !gear());
    network(true);
    assert.equal(globe().getAttribute("aria-pressed"), "false");
    globe().click(); input("Museum"); enter();
    assert.equal(calls.length, baseline + 4);
    locate().click();
    native(false);
    assert.ok(fixes.at(-1).opts.signal.aborted);
    fixes.at(-1).resolve({ lat: 52, lon: 14 }); await tick();
    assert.ok(globe().disabled);
    native(true);
    globe().click(); input("Arbeitsamt Bautzen"); enter();
    const interrupted = calls.at(-1);
    network(false);
    assert.ok(interrupted.signal.aborted);
    network(true);
    interrupted.resolve([bahnhof]); await tick();
    assert.equal(detail(), null);
    assert.equal(calls.length, baseline + 5);
    globe().click(); input("Arbeitsamt Bautzen"); enter();
    calls.at(-1).reject({ code: "OFFLINE" }); await tick();
    assert.ok(globe().disabled && !gear());
    assert.equal(field().value, "Arbeitsamt Bautzen");
    native(true);
    assert.equal(calls.length, baseline + 6);
    assert.equal(JSON.stringify(t.daten()), noAddress);
    const oldListener = [...listeners][0];
    await t.wechsel("aufgaben");
    assert.equal(listeners.size, 0);
    await t.wechsel("adressen");
    assert.equal(listeners.size, 1);
    assert.ok(!listeners.has(oldListener));
    toggleOption(true);
    assert.equal(listeners.size, 0);
    delete provider.locate;
    toggleOption(false);
    globe().click();
    assert.equal(locate(), null);
    assert.equal(d.activeElement, localCity());
    w.App.init({ gesperrt: true });
    assert.equal(listeners.size, 0);
    network(false); network(true);
    assert.equal(globe(), null);

    // Optional native device preferences. Keep pending host operations independently
    // controllable, including peers that ignore abort and return a late success.
    const pending = () => Promise.withResolvers();
    const reads = [], grants = [], writes = [], revokes = [];
    let revision = 0;
    const snap = (enabled, radiusKm = 10) =>
      ({ enabled, radiusKm, revision: (++revision).toString(16).padStart(96, "0") });
    const queue = (list, ...args) => {
      const request = { ...pending(), args };
      list.push(request);
      return request.promise;
    };
    const api = {
      read: (...args) => queue(reads, ...args),
      enable: (...args) => queue(grants, ...args),
      setRadius: (...args) => queue(writes, ...args),
      revoke: (...args) => queue(revokes, ...args)
    };
    const device = w.MagnoliePlaces = { search: provider.search, preferences: api,
      locate: opts => new Promise(resolve => fixes.push({ opts, resolve })) };
    const show = () => {
      const box = option();
      assert.match(box.parentElement.textContent, /on this device/);
      return box;
    };
    const close = () => t.schliesseEinstellungen();
    const change = km => {
      const select = q("#ortsbereich select");
      select.value = String(km);
      for (const type of ["input", "change"]) select.dispatchEvent(new w.Event(type, { bubbles: true }));
    };
    const counts = () => [calls.length, fixes.length];
    const idle = counts();
    const savedStorage = storage();
    network(false);
    await init();
    const book = JSON.stringify(t.daten());
    assert.equal(reads.length, 1);
    assert.equal(show().disabled, true);
    assert.equal(globe(), null);
    const initial = snap(true, 25);
    reads[0].resolve(initial); await tick();
    assert.ok(q("#adressen-ortssuche").checked);
    close();
    assert.ok(globe().disabled);
    network(true);
    assert.equal(globe().getAttribute("aria-pressed"), "false");
    globe().click();
    assert.equal(q("#ortsbereich select").value, "25");
    assert.equal(grants.length + writes.length + revokes.length, 0);
    change(50); change(1); change(100);
    assert.equal(writes.length, 1);
    assert.deepEqual(writes[0].args.slice(0, 2), [initial.revision, 50]);
    const middle = snap(true, 50);
    writes[0].resolve(middle); await tick();
    assert.equal(writes.length, 2);
    assert.deepEqual(writes[1].args.slice(0, 2), [middle.revision, 100]);
    assert.equal(q("#ortsbereich select").value, "100");
    change(7);
    assert.equal(q("#ortsbereich select").value, "100");
    assert.deepEqual(counts(), idle);
    assert.equal(JSON.stringify(t.daten()), book);
    locate().click();
    const fix = fixes.at(-1);
    show().click();
    assert.equal(globe(), null);
    assert.ok(fix.opts.signal.aborted && writes[1].args[2].signal.aborted);
    assert.equal(revokes.length, 1);
    assert.deepEqual(revokes[0].args, []);
    close();
    const disabled = snap(false, 50);
    revokes[0].resolve(disabled);
    writes[1].resolve(snap(true, 100));
    fix.resolve({ lat: 51, lon: 14 }); await tick();
    assert.equal(globe(), null);
    assert.equal(writes.length, 2);
    const checkbox = show();
    assert.equal(checkbox.checked, false);
    checkbox.click();
    assert.equal(grants.length, 1);
    assert.equal(grants[0].args[0], disabled.revision);
    assert.equal(globe(), null);
    close();
    show().click(); close();
    assert.ok(grants[0].args[1].signal.aborted);
    assert.equal(revokes.length, 2);
    // A fresh unlocked session must wait for an outstanding device revocation.
    w.App.init({ gesperrt: true });
    await init();
    assert.equal(reads.length, 1);
    grants[0].resolve(snap(true, 50));
    const off = snap(false, 50);
    revokes[1].resolve(off); await tick();
    assert.equal(reads.length, 2);
    reads[1].resolve(off); await tick();
    assert.equal(globe(), null);
    const consent = show();
    consent.click();
    grants.at(-1).resolve(null); await tick();
    assert.equal(consent.checked, false);
    consent.click();
    const confirmed = snap(true, 50);
    grants.at(-1).resolve(confirmed); await tick();
    assert.equal(grants.length, 3);
    close();
    assert.equal(globe().getAttribute("aria-pressed"), "false");
    globe().click();
    assert.equal(q("#ortsbereich select").value, "50");
    change(5);
    writes.at(-1).reject(new Error("private marker")); await tick();
    assert.match(q("#zettel").textContent, /could not be saved/);
    assert.equal(globe(), null);
    reads.at(-1).resolve(confirmed); await tick();
    assert.equal(globe().getAttribute("aria-pressed"), "false");
    globe().click();
    assert.equal(q("#ortsbereich select").value, "50");
    input("Museum Bautzen"); localCity().value = "Bautzen"; enter();
    const active = calls.at(-1);
    assert.equal(calls.length, idle[0] + 1);
    show().click(); close();
    assert.ok(active.signal.aborted);
    revokes.at(-1).reject(new Error("private marker"));
    active.resolve(["late device result"]); await tick();
    assert.equal(globe(), null);
    assert.match(q("#zettel").textContent, /Revocation/);
    assert.doesNotMatch(d.body.textContent, /private marker|late device result/);
    await init();
    assert.equal(globe(), null);
    assert.equal(reads.length, 3);

    // No implicit consent from partial providers, pending reads or old sessions.
    w.MagnoliePlaces = { search: device.search, preferences: { ...api, revoke: undefined } };
    await init();
    const sessionOnly = option();
    assert.match(sessionOnly.parentElement.textContent, /for this session/);
    sessionOnly.click(); close();
    assert.ok(globe());
    await init();
    assert.equal(globe(), null);
    assert.equal(reads.length, 3);
    w.MagnoliePlaces = { ...device, preferences: { ...api } };
    await init();
    const staleRead = reads.at(-1);
    w.App.init({ gesperrt: true });
    assert.ok(staleRead.args[0].signal.aborted);
    staleRead.resolve(initial); await tick();
    assert.equal(globe(), null);
    for (const bad of [snap(true, 7), { ...initial, enabled: 1 }, { ...initial, revision: "" },
                       { ...initial, extra: true }]) {
      await init();
      reads.at(-1).resolve(bad); await tick();
      assert.equal(globe(), null);
      assert.ok(show().disabled); close();
    }
    await init();
    reads.at(-1).reject(new Error("private marker")); await tick();
    assert.match(q("#zettel").textContent, /could not be loaded/);
    assert.equal(globe(), null);
    await init();
    reads.at(-1).resolve(null); await tick();
    show().click(); close();
    assert.equal(grants.at(-1).args[0], null);
    grants.at(-1).reject(new Error("private marker")); await tick();
    assert.equal(globe(), null);
    show().click(); close();
    const oldGrant = grants.at(-1);
    w.MagnoliePlaces = { ...device, preferences: { ...api } };
    assert.ok(show().disabled); close();
    assert.ok(oldGrant.args[1].signal.aborted);
    reads.at(-1).resolve(off);
    oldGrant.resolve(snap(true)); await tick();
    assert.equal(globe(), null);
    await init();
    reads.at(-1).resolve(confirmed); await tick();
    globe().click(); change(1);
    writes.at(-1).reject(new Error("conflict")); await tick();
    reads.at(-1).resolve(off); await tick();
    assert.equal(globe(), null);
    assert.equal(show().checked, false); close();
    await init();
    reads.at(-1).resolve(confirmed); await tick();
    globe().click(); change(100);
    writes.at(-1).resolve(off); await tick();
    assert.equal(globe(), null);
    await init("Private", { ortssuche: true, radiusKm: 100, preferences: confirmed });
    reads.at(-1).resolve(off); await tick();
    assert.equal(globe(), null);
    const wrong = show();
    wrong.click();
    grants.at(-1).resolve({ ...off, enabled: true }); await tick();
    assert.equal(globe(), null);
    assert.equal(wrong.checked, false);
    wrong.click();
    const allowed = snap(true, 50);
    grants.at(-1).resolve(allowed); await tick();
    close();
    globe().click(); change(5);
    const persisted = snap(true, 5);
    writes.at(-1).resolve(persisted); await tick();
    const savedCounts = [grants.length, writes.length, revokes.length];
    w.App.init({ gesperrt: true });
    await init();
    reads.at(-1).resolve(persisted); await tick();
    assert.equal(globe().getAttribute("aria-pressed"), "false");
    globe().click();
    assert.equal(q("#ortsbereich select").value, "5");
    assert.deepEqual([grants.length, writes.length, revokes.length], savedCounts);
    change(10);
    const obsolete = writes.at(-1);
    w.MagnoliePlaces = { ...device, preferences: { ...api } };
    network(false); network(true);
    assert.ok(obsolete.args[2].signal.aborted);
    reads.at(-1).resolve(off);
    obsolete.resolve(snap(true, 10)); await tick();
    assert.equal(globe(), null);
    assert.equal(storage(), savedStorage);
    assert.deepEqual(counts(), [idle[0] + 1, idle[1] + 1]);
    assert.doesNotMatch(d.body.textContent, /private marker/);
    assert.deepEqual(errors, []);
    console.log(`${root}: DOM, provider, MCP, reset, device preferences and races OK`);
  } finally { w.close(); }
}

function budgetProbe(w) {
  const calls = [], writes = [];
  let revision = 0, fixes = 0;
  const saved = radiusKm => ({ enabled: true, radiusKm, revision: (++revision).toString(16).padStart(96, "0") });
  w.MagnoliePlaces = {
    hasDefaultPlace: true,
    preferences: {
      read: async () => saved(100),
      setRadius: async (_, km) => { writes.push(km); return saved(km); },
      enable: assert.fail, revoke: assert.fail
    },
    locate: async () => { fixes++; return { lat: 50, lon: 10 }; },
    search(query, { signal }) {
      const request = Promise.withResolvers();
      calls.push({ ...request, query: { ...query }, signal });
      return request.promise;
    }
  };
  return async ({ t, q, init, input, enter, list, globe, tick }) => {
    await init(); await tick();
    const book = JSON.stringify(t.daten());
    const field = q("#kopf-links input.suchfeld");
    const fail = async (code = "BUDGET") => {
      calls.at(-1).reject(Object.assign(new Error("private"), { code }));
      await tick();
    };
    globe().click();
    const gear = q(".kontakt-suchfeld > button.ortsoptionen");
    const expanded = () => gear.getAttribute("aria-expanded");
    const radius = q("#ortsbereich select"), city = q("#ortsbereich input");
    input("Arzt in Berlin"); enter();
    input("Arzt bei mir");
    assert.ok(calls[0].signal.aborted);
    await fail();
    assert.equal(expanded(), "false");
    assert.doesNotMatch(list().textContent, /too broad/);
    enter(); await fail("TIMEOUT");
    assert.match(list().textContent, /Online search unavailable/);
    assert.equal(expanded(), "false");
    enter(); await fail();
    assert.equal(expanded(), "true");
    assert.equal(w.document.activeElement, field);
    assert.equal(field.value, "Arzt bei mir");
    assert.equal(city.value, "");
    assert.equal(radius.value, "100");
    assert.match(list().textContent, /specific search term.*radius/);
    assert.deepEqual(writes, []);
    assert.equal(calls.length, 3);
    radius.value = "1";
    radius.dispatchEvent(new w.Event("change", { bubbles: true }));
    await tick();
    assert.deepEqual(writes, [1]);
    assert.equal(calls.length, 3);
    enter();
    assert.deepEqual(calls[3].query, { ...calls[2].query, erweitert: true, radiusKm: 1 });
    assert.equal(calls[3].query.suchbegriff, "Arztpraxis");
    await fail();
    assert.match(list().textContent, /specific search term/);
    assert.doesNotMatch(list().textContent, /radius|unavailable/);
    assert.equal(expanded(), "true");
    gear.click();
    input("Museum"); enter(); await fail();
    assert.equal(expanded(), "false");
    assert.doesNotMatch(list().textContent, /radius/);
    gear.click();
    city.value = "Testort";
    city.dispatchEvent(new w.Event("input"));
    input("Museum"); enter(); await fail();
    assert.equal(city.value, "Testort");
    q("#ortsbereich button").click(); await tick();
    input("Museum"); enter(); await fail();
    assert.equal(calls.at(-1).query.position.lat, 50);
    enter();
    assert.equal(calls.at(-1).query.position, undefined);
    calls.at(-1).resolve([{ name: "Testmuseum" }]); await tick();
    assert.match(list().textContent, /Testmuseum/);
    assert.equal(fixes, 1);
    assert.equal(globe().disabled, false);
    assert.equal(JSON.stringify(t.daten()), book);
  };
}

module.exports = probe;
if (require.main === module) (async () => {
  for (const root of ["../web", "../../magnolie-organizer-windows/app/web"]) {
    await probe(root);
    await probe(root, budgetProbe);
    await probe(root, w => async ({ t, q, init, option, globe }) => {
      w.MagnoliePlaces = { hasDefaultPlace: false, search: async () => [] };
      await init("");
      for (const [locale, full, city, short] of [
        ["ar", "الرمز البريدي / المدينة", "المدينة", false],
        ["de", "PLZ / Ort", "Ort", false],
        ["es-ES", "Código postal / ciudad", "Ciudad", true],
        ["hsb", "Póstowe wodźenske čisło / město", "Město", true]
      ]) {
        w.MagnolieI18n.registerCatalog(locale, { messages: { "Postal code / city": full, City: city } });
        w.MagnolieI18n.setLocale(locale);
        option().click();
        t.schliesseEinstellungen();
        globe().click();
        const field = q("#ortsbereich input");
        assert.equal(field.placeholder, short ? city : full);
        assert.equal(field.getAttribute("aria-label"), full);
        if (short) assert.equal(field.title, full);
        assert.equal(w.document.documentElement.dir, locale === "ar" ? "rtl" : "ltr");
        assert.equal(q("#ortsbereich select").options[5].textContent, "100 km");
        option().click();
        t.schliesseEinstellungen();
      }
    });
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
