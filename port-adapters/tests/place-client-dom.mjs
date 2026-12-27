import assert from "node:assert/strict";
import { setTimeout as delay } from "node:timers/promises";
import probe from "../../magnolie-organizer/pruefungen/orts-suche-dom.cjs";
import { portPlaceClient } from "../place-client.mjs";
import { peer } from "./place-client-fixture.mjs";

await probe("../web", w => {
  let installs = 0, held, hold, restoreRequest;
  const native = peer(w, { edit(op, msg) {
    if (op === hold) held = msg;
    else return msg;
  } });
  const channel = w.webkit.messageHandlers.probe;
  const original = channel.postMessage;
  channel.postMessage = raw => {
    const msg = JSON.parse(raw);
    if (msg.cmd === "journal_wiederherstellen") restoreRequest = msg;
    if (msg.cmd === "places") native.send(msg);
    else original(raw);
  };
  w.MagnoliePlacesBootstrap = options => {
    installs++;
    return portPlaceClient({ ...options, createWorker: native.createWorker, timeoutMs: 3000 });
  };
  return async ({ t, q, init, option, input, enter, list, globe, tick }) => {
    const ops = () => native.messages.map(m => m.op);
    const close = () => t.schliesseEinstellungen();
    assert.equal(installs, 1);
    native.ready();
    assert.equal(w.MagnoliePlaces, undefined);
    await init("Private");
    assert.equal(option(), null);
    const draft = q("#adressen-land");
    draft.value = "unsaved draft";
    const ready = native.ready(1, false);
    native.reply(ready);
    await tick();
    assert.equal(q("#adressen-land"), draft);
    assert.equal(draft.value, "unsaved draft");
    assert.equal(w.document.querySelectorAll("#adressen-ortssuche").length, 1);
    assert.equal(w.document.querySelectorAll("details.ortsquellen").length, 1);
    assert.ok(q("#adressen-ortssuche").checked);
    assert.ok(globe().disabled);
    close();
    native.network(true);
    assert.equal(globe().getAttribute("aria-pressed"), "false");
    assert.deepEqual(ops(), ["read"]);
    const book = JSON.stringify(t.daten());
    globe().click();
    const city = q("#ortsbereich input");
    assert.equal(w.document.activeElement, city);
    city.value = "Testort";
    city.dispatchEvent(new w.Event("input", { bubbles: true }));
    input("Museum");
    assert.deepEqual(ops(), ["read"]);
    enter();
    for (let i = 0; i < 300 && !list().textContent.includes("Testmuseum"); i++) await delay(10);
    assert.match(list().textContent, /Testmuseum/);
    assert.equal(ops().at(-1), "stop");
    assert.equal(native.workers.length, 1);
    assert.equal(native.workers[0].threadId, -1);
    const radius = q("#ortsbereich select");
    radius.value = "25";
    for (const type of ["input", "change"]) radius.dispatchEvent(new w.Event(type, { bubbles: true }));
    await tick();
    assert.equal(ops().filter(op => op === "setRadius").length, 1);
    assert.equal(JSON.stringify(t.daten()), book);
    hold = "locate";
    q("#ortsbereich button").click();
    assert.equal(ops().at(-1), "locate");
    const change = km => {
      radius.value = String(km);
      radius.dispatchEvent(new w.Event("change", { bubbles: true }));
    };
    const before = ops().length;
    change(50); change(1);
    await tick();
    assert.equal(globe()?.getAttribute("aria-pressed"), "true");
    native.reply(held);
    await tick();
    assert.deepEqual(ops().slice(before), ["setRadius"]);
    assert.equal(native.messages.at(-1).radiusKm, 1);
    q("#ortsbereich button").click();
    change(100);
    native.network(false);
    native.reply(held);
    await tick();
    assert.equal(globe().disabled, true);
    assert.equal(native.messages.at(-1).radiusKm, 100);
    native.network(true);
    globe().click();
    q("#ortsbereich button").click();
    change(5);
    option().click();
    assert.equal(globe(), null);
    close();
    native.reply(held);
    await tick();
    assert.equal(ops().at(-1), "revoke");
    assert.equal(ops().filter(op => op === "setRadius").length, 3);
    assert.doesNotMatch(JSON.stringify(native.messages), /Testort|Museum|Private|Dresden|latitude|position|lat"|lon"/);
    const old = w.MagnoliePlaces;
    w.App.init({ gesperrt: true });
    assert.equal(w.MagnoliePlaces, undefined);
    native.reply(ready);
    assert.equal(w.MagnoliePlaces, undefined);
    await init();
    native.reply(ready);
    assert.equal(w.MagnoliePlaces, undefined);
    native.ready(2);
    await tick();
    assert.notEqual(w.MagnoliePlaces, old);
    assert.equal(globe(), null);
    assert.equal(ops().filter(op => op === "read").length, 2);
    hold = "enable";
    option().click();
    assert.equal(ops().at(-1), "enable");
    assert.equal(globe(), null);
    close();
    w.App.init({ gesperrt: true });
    native.reply(held);
    await tick();
    assert.equal(globe(), null);
    assert.equal(ops().at(-1), "abort");
    hold = null;
    await init("Private");
    native.ready(3);
    await tick();
    assert.ok(globe());
    globe().click();
    hold = "locate";
    q("#ortsbereich button").click();
    assert.equal(ops().at(-1), "locate");
    const pendingRadius = q("#ortsbereich select");
    pendingRadius.value = "5";
    pendingRadius.dispatchEvent(new w.Event("change", { bubbles: true }));
    w.App.init({ gesperrt: true });
    native.reply(held);
    await tick();
    assert.equal(ops().at(-1), "abort");
    assert.equal(ops().filter(op => op === "setRadius").length, 3);
    await init();
    native.ready(4);
    await tick();
    const oldBook = t.daten(), snapshotId = "00000000-0000-4000-8000-000000001394";
    t.oeffneEinstellungen();
    q("#einst-tab-sicherheit").click();
    w.App.journalStand({ status: "off", intervall: "off", snapshots: [{ snapshotId,
      createdAt: "2026-09-24T10:00:00Z", integrity: "ok", reason: "manual", summary: { kontakte: 0 }, payload: { size: 1024 } }] });
    const all = q(".journal-eintrag .journal-bereiche input");
    if (!all.checked) all.click();
    const restore = [...w.document.querySelectorAll(".journal-eintrag .journal-aktionen button")]
      .find(button => button.textContent === w.MagnolieI18n.gettext("Restore"));
    restore.click(); q("#dialog-ja").click(); await tick();
    assert.equal(restoreRequest?.snapshotId, snapshotId);
    assert.ok(restoreRequest.requestId);
    close();
    w.App.journalWiederhergestellt({ ok: true, committed: true, requestId: restoreRequest.requestId, daten: { kontakte: [] } });
    assert.notEqual(t.daten(), oldBook);
    assert.equal(w.MagnoliePlaces, undefined);
    assert.equal(globe(), null);
    w.dispatchEvent(new w.Event("pagehide"));
    assert.equal(w.MagnoliePlacesReply, undefined);
    assert.equal(installs, 1);
  };
});
console.log("Places client: Linux contacts DOM, late ready, native channel, lock and dispose OK");

await probe("../web", w => {
  const native = peer(w);
  const channel = w.webkit.messageHandlers.probe;
  const original = channel.postMessage;
  channel.postMessage = raw => {
    const msg = JSON.parse(raw);
    if (msg.cmd === "places") native.send(msg);
    else original(raw);
  };
  w.MagnoliePlacesBootstrap = options => portPlaceClient({ ...options, createWorker: native.createWorker });
  return async ({ t, q, globe, tick }) => {
    w.App.init({ kennwort: false, regional: { language: "en", timeZone: "UTC" }, daten: { kontakte: [] } });
    t.oeffneBuch();
    await t.wechsel("adressen");
    let ready = native.ready();
    await tick();
    t.oeffneEinstellungen();
    q("#einst-tab-sicherheit").click();
    let id = 1;
    for (const action of ["set", "change", "remove", "lock"]) for (const ok of [false, true]) {
      const old = w.MagnoliePlaces;
      assert.ok(old && globe());
      if (action !== "remove") q("#kennwort-neu").value = q("#kennwort-neu2").value = "synthetic";
      if (action === "change") q("#kennwort-weg").previousElementSibling.click();
      else {
        q(action === "remove" ? "#kennwort-weg" : "#kennwort-an").click();
        q("#dialog-ja").click();
        await tick();
      }
      assert.equal(w.MagnoliePlaces, undefined);
      if (action === "lock") w.App.init({ gesperrt: true });
      w.App.kennwortStand({ ok, an: action !== "remove" });
      native.reply(ready);
      assert.equal(w.MagnoliePlaces, undefined);
      ready = native.ready(++id);
      await tick();
      if (action === "lock") {
        assert.equal(w.MagnoliePlaces, undefined);
        break;
      }
      assert.ok(w.MagnoliePlaces && w.MagnoliePlaces !== old && globe());
    }
    assert.deepEqual(native.messages.map(m => m.op), Array(7).fill("read"));
  };
});
console.log("Places client: password set, change, removal, errors and late reply after lock OK");

// Exhaust the reader's request budget, not the native connection. A radius
// correction must keep the original intent and require only a fresh Enter.
await probe("../web", w => {
  const native = peer(w, { radiusKm: 100, mode: "multi-chunk" });
  const searches = [];
  w.webkit.messageHandlers.probe.postMessage = raw => {
    const msg = JSON.parse(raw);
    if (msg.cmd === "places") native.send(msg);
  };
  w.MagnoliePlacesBootstrap = options => portPlaceClient({ ...options, timeoutMs: 3000, createWorker() {
    const worker = native.createWorker(), post = worker.postMessage.bind(worker);
    worker.postMessage = msg => {
      if (msg.type === "search") {
        searches.push({ query: msg.query, standardOrt: msg.standardOrt });
        if (searches.length === 1) msg = { ...msg, limits: { ...msg.limits, requests: 5 } };
      }
      post(msg);
    };
    return worker;
  } });
  return async ({ t, q, init, input, enter, list, globe, tick }) => {
    await init("Private\n12345 Testort");
    native.ready();
    await tick();
    const book = JSON.stringify(t.daten());
    const count = op => native.messages.filter(m => m.op === op).length;
    const submit = async n => {
      enter();
      for (let i = 0; i < 350 && count("stop") < n; i++) await delay(10);
      await tick();
      assert.equal(count("stop"), n);
      assert.equal(native.workers[n - 1].threadId, -1);
    };
    globe().click();
    input("Museum");
    assert.ok(q("#ortsbereich").hidden);
    await submit(1);
    assert.match(list().textContent, /specific search term.*radius/);
    assert.ok(!q("#ortsbereich").hidden && !globe().disabled);
    assert.equal(count("ranges"), 0);
    const radius = q("#ortsbereich select");
    assert.equal(radius.value, "100");
    radius.value = "10";
    radius.dispatchEvent(new w.Event("change", { bubbles: true }));
    await tick();
    assert.equal(count("setRadius"), 1);
    assert.equal(count("start"), 1);
    await submit(2);
    assert.equal(searches[0].standardOrt, "12345 Testort");
    assert.deepEqual(searches[1], { ...searches[0], query: { ...searches[0].query, radiusKm: 10 } });
    assert.ok(count("ranges") > 0);
    assert.equal(count("enable"), 0);
    assert.match(list().textContent, /Testmuseum/);
    assert.equal(JSON.stringify(t.daten()), book);
  };
});
console.log("Places client: grouped retry after reader budget, saved radius and unchanged consent OK");

await probe("../web", w => {
  const sent = [], workerQueries = [];
  let lookup, held, hold = false;
  const native = peer(w, { radiusKm: 25, table: Buffer.from([
    "DE\t12345\tTestort\tLand\tXX\t\t00\tKreis\t12345\t50\t10\t4",
    "DE\t23456\tDoppelt\tLand\tXX\t\t00\tKreis\t22222\t50\t10\t4",
    "DE\t23456\tDoppelt\tLand\tXX\t\t00\tKreis\t33333\t51\t10\t4"
  ].join("\n")), edit(op, msg) {
    if (hold && op === "table") held = msg;
    else return msg;
  } });
  w.webkit.messageHandlers.probe.postMessage = raw => {
    const msg = JSON.parse(raw);
    if (msg.cmd === "places") native.send(msg);
    else sent.push(msg.cmd);
  };
  w.MagnoliePlacesBootstrap = options => {
    lookup = options.getDefaultPlace;
    return portPlaceClient({ ...options, timeoutMs: 3000, createWorker() {
      const worker = native.createWorker(), post = worker.postMessage.bind(worker);
      worker.postMessage = msg => {
        if (msg.type === "search") workerQueries.push({ standardOrt: msg.standardOrt, query: msg.query });
        post(msg);
      };
      return worker;
    } });
  };
  return async ({ t, q, init, option, input, enter, list, globe, tick }) => {
    const sender = "Private Person\r\nMusterweg 42\r\n12345   Testort\r\nDeutschland";
    await init(sender);
    native.ready();
    await tick();
    const api = w.MagnoliePlaces, settings = t.daten().einstellungen.adressen;
    const city = () => q("#ortsbereich input");
    const field = () => q("#kopf-links input.suchfeld");
    const gear = () => q(".ortsoptionen");
    const change = (node, value) => {
      node.value = value;
      node.dispatchEvent(new w.Event("input", { bubbles: true }));
    };
    const edit = text => {
      option();
      change(q("#adressen-absender"), text);
      t.schliesseEinstellungen();
    };
    const ops = () => native.messages.map(m => m.op);
    const search = async text => {
      const count = native.messages.length;
      input(text);
      enter();
      for (let i = 0; i < 350 && !ops().slice(count).includes("stop"); i++) await delay(10);
      await tick();
      assert.equal(ops().at(-1), "stop");
      return ops().slice(count);
    };
    assert.equal(lookup(), "12345 Testort");
    for (const form of ["NFC", "NFD"]) {
      settings.absender = "23795 Negernbötel".normalize(form);
      assert.equal(lookup(), settings.absender, form);
    }
    for (const bad of ["", "Musterweg 12345 Testort", "Tel: 12345 Testort", "12345 Tel.",
      "12345 Testort 1", "12345 Testort\nFrance", "12345 Testort\nDE\nPost",
      "12345 Testort\n02625 Bautzen", "00000 Testort", "1234 Wien", "12345 Testort\u202e",
      "12345 Testort <test@example.invalid>", "12345 Testort\nTel 12345 privat",
      "12345 Testort\n12345 Testort", "12345\tTestort", "12345 " + "x".repeat(114),
      "x".repeat(4096) + "\n12345 Testort"]) {
      settings.absender = bad;
      assert.equal(api.hasDefaultPlace, false, bad);
    }
    settings.absender = sender;
    for (const key of ["land", "landCode"]) {
      const old = settings[key];
      settings[key] = "AT";
      assert.equal(api.hasDefaultPlace, false);
      settings[key] = old;
    }
    const region = t.daten().einstellungen.regional;
    const country = region.homeCountry;
    region.homeCountry = "CH";
    assert.equal(api.hasDefaultPlace, false);
    region.homeCountry = country;
    assert.equal(api.hasDefaultPlace, true);
    const book = JSON.stringify(t.daten()), storage = JSON.stringify([w.localStorage, w.sessionStorage]);
    globe().click();
    assert.equal(w.document.activeElement, field());
    assert.ok(q("#ortsbereich").hidden);
    assert.deepEqual(ops(), ["read"]);
    await search("Museum");
    assert.match(list().textContent, /Testmuseum/);
    assert.deepEqual(workerQueries.at(-1), { standardOrt: "12345 Testort",
      query: { kategorie: "museum", suchbegriff: "Museum", ort: "", ortExplizit: false,
        erweitert: true, radiusKm: 25 } });
    await search("Museum in Testort");
    assert.equal(workerQueries.at(-1).standardOrt, "");
    assert.equal(workerQueries.at(-1).query.ort, "Testort");
    assert.equal(workerQueries.at(-1).query.radiusKm, 25);
    gear().click();
    await search("Museum in Testort");
    assert.equal(workerQueries.at(-1).query.ort, "Testort");
    assert.equal(workerQueries.at(-1).standardOrt, "");
    change(city(), "12345");
    await search("Museum in Dresden");
    assert.equal(workerQueries.at(-1).query.ort, "12345");
    assert.equal(workerQueries.at(-1).standardOrt, "");
    q("#ortsbereich button").click();
    await tick();
    const direct = await search("Museum");
    assert.deepEqual(direct.slice(0, 2), ["start", "range"]);
    assert.ok(!direct.includes("table"));
    assert.equal(workerQueries.at(-1).standardOrt, "");
    assert.deepEqual(workerQueries.at(-1).query.position, { lat: 50, lon: 10 });
    assert.deepEqual((await search("Museum")).slice(0, 2), ["start", "table"]);
    assert.equal(workerQueries.at(-1).standardOrt, "12345 Testort");
    assert.equal(JSON.stringify(t.daten()), book);
    assert.equal(JSON.stringify([w.localStorage, w.sessionStorage]), storage);
    gear().click();
    hold = true;
    input("Museum"); enter(); await tick();
    assert.ok(held);
    const total = workerQueries.length;
    edit("02619 Bautzen");
    hold = false;
    native.reply(held);
    await tick();
    assert.equal(workerQueries.length, total);
    assert.equal(ops().at(-1), "stop");
    for (const text of ["02619 Bautzen", "23456 Doppelt"]) {
      edit(text);
      assert.equal(api.hasDefaultPlace, true);
      assert.deepEqual(await search("Museum"), ["start", "table", "ack", "stop"]);
      assert.equal(w.document.activeElement, city());
      assert.equal(city().value, "");
      assert.equal(api.hasDefaultPlace, false);
      assert.match(list().textContent, /Enter a postal code or city/);
      const count = ops().length;
      input("Museum"); enter();
      assert.equal(ops().length, count);
      assert.equal(w.document.activeElement, city());
      change(city(), "Testort");
      await search("Museum");
      assert.equal(workerQueries.at(-1).standardOrt, "");
      assert.match(list().textContent, /Testmuseum/);
      change(city(), "");
      gear().click();
    }
    edit(sender);
    await search("Museum");
    assert.match(list().textContent, /Testmuseum/);
    edit("");
    assert.doesNotMatch(list().textContent, /Testmuseum/);
    assert.equal(api.hasDefaultPlace, false);
    edit(sender);
    assert.equal(api.hasDefaultPlace, true);
    await init("");
    assert.equal(api.hasDefaultPlace, false);
    native.ready(2); await tick();
    assert.equal(w.MagnoliePlaces.hasDefaultPlace, false);
    globe().click();
    assert.equal(w.document.activeElement, city());
    // The chosen search origin (50, 10) and the POI are distinct. Only the
    // displayed POI may reach the draft, even with no locality in this book.
    q("#ortsbereich button").click();
    await tick();
    await search("Museum");
    assert.deepEqual(workerQueries.at(-1).query.position, { lat: 50, lon: 10 });
    list().querySelector("button.zeilen-aktion").click();
    const point = q(".ort-details .ortstreffer div").textContent;
    assert.match(point, /^50, (9\.999|10\.001)$/);
    q(".ort-uebernahme button").click();
    assert.equal(q("#kontakt-notiz").value, "Location (WGS84): " + point);
    assert.ok(!sent.some(cmd => /wetter|weather/.test(cmd)));
    assert.doesNotMatch(JSON.stringify(native.messages),
      /Testort|Museum|Private|Dresden|Musterweg|Bautzen|Doppelt|standardOrt|position|lat"|lon"/);
    assert.doesNotMatch(JSON.stringify(workerQueries), /Private|Musterweg|Deutschland/);
    w.dispatchEvent(new w.Event("pagehide"));
  };
});
console.log("Places client: local sender, precedence, saved radius, focus, privacy and book changes OK");
