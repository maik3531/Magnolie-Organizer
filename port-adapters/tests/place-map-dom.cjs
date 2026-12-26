"use strict";
const assert = require("node:assert/strict");
const probe = require("../../magnolie-organizer/pruefungen/orts-suche-dom.cjs");

function setup(w) {
  const maps = [];
  w.webkit.messageHandlers.probe.postMessage = raw => {
    const m = JSON.parse(raw);
    if (m.cmd === "karte") maps.push(m);
  };
  return async ({ t, q, init, option, input, enter, globe, tick }) => {
    let result;
    w.MagnoliePlaces = { hasDefaultPlace: true, search: async () => [result] };
    await init();
    option().click();
    t.schliesseEinstellungen();
    const settings = t.daten().einstellungen.adressen;
    Object.assign(settings, { karte: true, route: false, karten: "openstreetmap" });
    globe().click();
    const show = async row => {
      result = row;
      input("Bahnhof Bautzen"); enter(); await tick();
      assert.equal(maps.length, 0);
      return q(".ort-details .ortstreffer button");
    };
    const point = { lat: 51.17, lon: 14.42 };
    const station = { ...point, name: "Bahnhof", ort: "Bautzen", id: "private", dienst: "google",
      land: "private", absender: "private", url: "file:", position: { lat: 1, lon: 2 } };
    const expected = { cmd: "karte", kontakt: { position: point }, dienst: "openstreetmap",
      land: "", route: false, absender: "" };
    for (const row of [point, station, { ...station, besucheranschrift: { strasse: "Bahnhofstraße", ort: "Bautzen" } },
      { ...station, postanschrift: { strasse: "Postweg 1", ort: "Bautzen" } }]) {
      const map = await show(row);
      assert.equal(map.textContent, "Map");
      map.click();
      assert.deepEqual(maps.pop(), expected);
    }
    for (const [lat, lon] of [[0, 0], [90, -180], [-90, 180]]) {
      (await show({ lat, lon })).click();
      assert.deepEqual(maps.pop().kontakt, { position: { lat, lon } });
    }
    const full = { ...station, besucheranschrift: { strasse: "Bahnhofplatz 1", ort: "Bautzen" } };
    (await show(full)).click();
    const postal = maps.pop();
    assert.equal(postal.kontakt.strasse, "Bahnhofplatz 1");
    assert.equal(postal.kontakt.position, undefined);
    settings.karten = "";
    (await show(full)).click();
    const defaultService = maps.pop().dienst;
    (await show(point)).click();
    assert.equal(maps.pop().dienst, defaultService);
    settings.karten = "openstreetmap";
    for (const bad of [false, true, null, NaN, Infinity, "1", new Number(1), {}, [], undefined, 181, -181])
      for (const axis of ["lat", "lon"]) assert.equal(await show({ ...station, [axis]: bad }), null);
    assert.equal(await show({ ...station, lat: -90.01 }), null);
    assert.equal(await show({ ...station, get lon() { assert.fail(); } }), null);
    const stale = await show(station);
    settings.route = true;
    stale.click();
    settings.absender = "";
    const route = await show(station);
    assert.equal(route.textContent, "Route");
    route.click();
    assert.match(q("#zettel").textContent, /own address/);
    assert.equal(maps.length, 0);
    settings.absender = "Private\nWeg 1";
    route.click();
    assert.deepEqual(maps.pop(), { ...expected, route: true, absender: settings.absender });
    input("Andere Suche"); route.click();
    settings.karte = false;
    assert.equal(await show(point), null);
    settings.karte = true;
    const locked = await show(point);
    w.App.init({ gesperrt: true });
    locked.click();
    assert.equal(maps.length, 0);
  };
}
(async () => {
  for (const root of ["../web", "../../magnolie-organizer-windows/app/web"]) {
    await probe(root, setup);
    console.log(root, "Places coordinates, visitor priority, route, privacy and stale actions OK");
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
