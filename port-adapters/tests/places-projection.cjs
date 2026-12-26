// Node 22 + jsdom. Pass macos or tablet and the generated web directory.
"use strict";
const assert = require("node:assert/strict");
const { readFileSync } = require("node:fs");
const { webcrypto } = require("node:crypto");
const path = require("node:path");
const { JSDOM } = require(process.env.MACOS_BETA_JSDOM || "jsdom");
const tick = () => new Promise(resolve => setImmediate(resolve));

async function probe(platform, web) {
  assert.ok(["macos", "tablet"].includes(platform));
  const tablet = platform === "tablet";
  const read = name => readFileSync(path.join(web, name), "utf8");
  const dom = new JSDOM(read("index.html"), { runScripts: "outside-only", pretendToBeVisual: true,
    url: tablet ? "https://appassets.androidplatform.net/assets/web/index.html" : "https://macos-beta-host-test.invalid/web/index.html" });
  const w = dom.window, q = selector => w.document.querySelector(selector);
  const messages = [], errors = [];
  const capture = text => messages.push(JSON.parse(text));
  try {
    w.addEventListener("error", event => errors.push(event.message));
    Object.assign(w, { TextEncoder, TextDecoder, structuredClone });
    Object.defineProperty(w, "crypto", { value: webcrypto });
    w.HTMLElement.prototype.scrollIntoView = w.HTMLElement.prototype.scrollBy = () => {};
    w.Element.prototype.getAnimations = () => [];
    if (tablet) w.TabletNative = { postMessage: capture };
    else {
      w.__MAGNOLIE_BRUECKE__ = "probe";
      w.webkit = { messageHandlers: { probe: { postMessage: capture } } };
    }
    for (const script of w.document.querySelectorAll("script[src]")) w.eval(read(script.getAttribute("src")));
    await tick();
    const t = w.OrganizerTest;
    if (tablet) {
      const session = { session: webcrypto.randomUUID(), revision: webcrypto.randomUUID() };
      w.Tablet.receive({ callback: "init", payload: { ...session, daten: null } });
      assert.ok(messages.some(m => m.cmd === "tablet_loaded"));
      w.Tablet.receive({ callback: "ready", payload: session });
    } else {
      const daten = t.leereDaten();
      daten.einstellungen.allgemein.handbuchHinweisGezeigt = true;
      w.MacBeta.receive("init", { daten, neu: false, regional: { language: "en", timeZone: "UTC" } });
      t.oeffneBuch();
    }
    await tick();
    const settings = t.daten().einstellungen.adressen;
    Object.assign(settings, { brief: true, karte: true, route: true, absender: "Testweg 1", karten: "auto" });
    settings.kommunikation.anruf.art = "system";
    const phone = "+493012345678";
    const address = { strasse: "Testweg 3", plz: "02625", ort: "Bautzen", land: "Deutschland" };
    const actions = () => messages.filter(m => ["karte", "brief", "sozial", "telefon_waehlen"].includes(m.cmd));
    t.daten().kontakte.push({ id: "local", nachname: "Testbahnhof", telefon: phone, anschriften: [address] });
    Object.assign(t.zustand().adressen, { auswahlId: "local", modus: "ansehen" });
    await t.wechsel("adressen");
    await tick();
    const local = [...w.document.querySelectorAll(".kontakt-karte .k-wege button:enabled")];
    assert.deepEqual(local.map(b => b.textContent), [tablet ? "Map" : "Route"]);
    local[0].click();
    assert.deepEqual(actions().map(m => m.cmd), ["karte"]);
    const [offline] = actions();
    messages.length = 0;
    w.MagnoliePlaces = { search: async () => [
      { ...address, name: "Testbahnhof", telefon: phone, cmd: "brief", url: "https://ignored.invalid/" },
      { telefon: phone, ort: "Testort", oeffnungszeiten: "Mo 9–12",
        website: "https://museum.de", email: "post@museum.de" },
      { name: "Poststelle", postanschrift: address },
      { name: "Bahnhof", besucheranschrift: { ort: "Bautzen", strasse: "Bahnhofstraße" },
        lat: 51.17, lon: 14.42, id: "ignored", oeffnungszeiten: "Mo 9–12" }
    ] };
    t.oeffneEinstellungen();
    q("#einst-tab-adressen").click();
    q("#adressen-ortssuche").click();
    t.schliesseEinstellungen();
    q(".kontakt-suchfeld > button.ortssuche").click();
    const search = async () => {
      const field = q("#kopf-links input.suchfeld");
      field.value = "Bahnhof Bautzen";
      field.focus();
      field.dispatchEvent(new w.Event("input", { bubbles: true }));
      field.dispatchEvent(new w.KeyboardEvent("keydown", { key: "Enter", cancelable: true, bubbles: true }));
      await tick();
      assert.equal(w.document.querySelectorAll("#inhalt-links ul.liste button.zeilen-aktion").length, 4);
    };
    await search();
    const select = i => {
      w.document.querySelectorAll("#inhalt-links ul.liste button.zeilen-aktion")[i].click();
      return q("#inhalt-rechts .ort-details .ortstreffer");
    };
    const coordinate = select(3).querySelector("button");
    assert.equal(coordinate.textContent, tablet ? "Map" : "Route");
    assert.equal(actions().length, 0);
    coordinate.click();
    assert.deepEqual(actions(), [{ ...(tablet ? { session: offline.session, revision: offline.revision } : {}),
      cmd: "karte", kontakt: { position: { lat: 51.17, lon: 14.42 } },
      dienst: "auto", land: "", route: !tablet, absender: tablet ? "" : "Testweg 1" }]);
    messages.length = 0;
    const card = select(0);
    coordinate.click();
    assert.equal(actions().length, 0);
    assert.ok(card.textContent.includes(phone));
    const buttons = [...card.querySelectorAll("button")];
    assert.deepEqual(buttons.map(b => b.textContent), [tablet ? "Map" : "Route"]);
    assert.equal(actions().length, 0);
    buttons[0].click();
    assert.deepEqual(actions().map(m => m.cmd), ["karte"]);
    const [map] = actions();
    assert.deepEqual([map.dienst, map.route, map.kontakt.strasse], [offline.dienst, offline.route, offline.kontakt.strasse]);
    assert.equal(map.route, !tablet);
    assert.equal(map.kontakt.strasse, address.strasse);
    assert.doesNotMatch(JSON.stringify(map), /ignored|493012345678/);
    const partial = select(1);
    for (const text of [phone, "Testort", "Mo 9–12", "https://museum.de", "post@museum.de"])
      assert.ok(partial.textContent.includes(text));
    assert.equal(partial.querySelector("button, a, img"), null);
    const postal = select(2);
    assert.ok(postal.textContent.includes(address.strasse));
    assert.equal(postal.querySelector("button"), null);
    buttons[0].click();
    assert.equal(actions().length, 1);
    settings.route = false;
    await search();
    const mapOnly = select(0);
    assert.deepEqual([...mapOnly.querySelectorAll("button")].map(b => b.textContent), ["Map"]);
    mapOnly.querySelector("button").click();
    assert.deepEqual(actions().map(m => m.cmd), ["karte", "karte"]);
    assert.equal(actions()[1].route, false);
    settings.karte = false;
    await search();
    const readOnly = select(0);
    assert.equal(readOnly.querySelector("button"), null);
    assert.ok(readOnly.textContent.includes(phone) && readOnly.textContent.includes(address.strasse));
    const take = () => q(".ort-details .ort-uebernahme button");
    take().click();
    assert.match(q(".ort-uebernahme [role=status]").textContent, /Testbahnhof/);
    if (tablet) {
      w.document.body.classList.add("tablet-compact");
      // Simulate overflow in jsdom: compact detail must retain the normal size.
      Object.defineProperties(w.HTMLTextAreaElement.prototype, {
        clientHeight: { get() { return this.rows * 22; } },
        scrollHeight: { get() { return 110; } }
      });
    }
    select(2);
    take().click();
    assert.equal(q(".kontakt-formular.neu #kontakt-firma").value, "Poststelle");
    assert.equal(q("#kontakt-ort").value, "");
    assert.match(q("#kontakt-notiz").value, /^Postal address: Poststelle, Testweg 3/);
    q(".kontakt-form-knoepfe button:last-child").click();
    q("#aenderungen-schleier .dialog-knoepfe button:nth-child(2)").click();
    await tick();
    q(".kontakt-suchfeld > button.ortssuche").click();
    await search();
    select(3);
    take().click();
    assert.equal(q(".kontakt-formular.neu #kontakt-firma").value, "Bahnhof");
    if (tablet) assert.equal(q("#kontakt-notiz").rows, 2);
    assert.equal(q("#kontakt-ort").value, "");
    assert.equal(q("#kontakt-notiz").value,
      "Visitor address: Bahnhofstraße, Bautzen\nLocation (WGS84): 51.17, 14.42\nOpening hours: Mo 9–12");
    assert.equal(t.daten().kontakte.length, 1);
    assert.equal(w.document.activeElement, q("#kontakt-firma"));
    assert.deepEqual(actions().map(m => m.cmd), ["karte", "karte"]);
    await tick();
    assert.deepEqual(errors, []);
    console.log(platform, "projected Places cards, map policy and partial data OK");
  } finally { w.close(); }
}
probe(...process.argv.slice(2)).catch(error => { console.error(error); process.exitCode = 1; });
