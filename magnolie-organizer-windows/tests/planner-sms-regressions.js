"use strict";
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { webcrypto } = require("node:crypto");
const { JSDOM } = require("jsdom");

async function check(web) {
  const dom = new JSDOM(fs.readFileSync(path.join(web, "index.html"), "utf8"), {
    runScripts: "outside-only", url: "https://app.magnolie.invalid/", pretendToBeVisual: true
  });
  const w = dom.window, d = w.document, messages = [];
  Object.defineProperty(w, "crypto", { value: webcrypto });
  w.TextEncoder = TextEncoder; w.TextDecoder = TextDecoder;
  w.__MAGNOLIE_BRUECKE__ = "test";
  w.webkit = { messageHandlers: { test: { postMessage: text => messages.push(JSON.parse(text)) } } };
  w.eval(fs.readFileSync(path.join(web, "i18n.js"), "utf8"));
  w.MagnolieI18n.setLocale("en");
  w.eval(fs.readFileSync(path.join(web, "normative-timezones.js"), "utf8"));
  w.eval(fs.readFileSync(path.join(web, "anwendung.js"), "utf8"));
  await new Promise(resolve => setTimeout(resolve, 0));
  const T = w.OrganizerTest;
  const sent = () => messages.filter(m => m.cmd === "kde_sms_senden");
  const input = value => {
    const field = d.querySelector(".sms-eingabe");
    field.value = value; field.dispatchEvent(new w.Event("input", { bubbles: true }));
  };
  try {
    w.App.init({ daten: { einstellungen: { allgemein: { handbuchHinweisGezeigt: true } }, termine: Array.from({ length: 19 }, (_, i) => ({
      id: "ordinary-" + i, titel: "Ordinary appointment " + i, datum: "2026-09-12", zeit: "09:00"
    })), jahrestage: [{ id: "birthday", name: "Birthday marker", datum: "--09-12", typ: "birthday" }],
    feiertage: [{ id: "holiday", name: "Public holiday", von: "2026-09-12", bis: "2026-09-12", art: "public-holiday" }] },
    neu: false, regional: { language: "en", timeZone: "Europe/Berlin" } });
    d.querySelector("#deckel").click();
    await new Promise(resolve => setTimeout(resolve, 1600));
    T.zustand().planer.jahr = 2026;
    const before = JSON.stringify(T.daten());
    let workers = 0;
    w.Worker = class { constructor() { workers++; throw new Error("Unexpected ordinary Planner worker"); } };
    await T.wechsel("planer");
    const deadline = Date.now() + 3000;
    while (d.querySelector('.planer-raster[aria-busy="true"]')) {
      assert.ok(Date.now() < deadline, "Planner did not finish deferred rendering");
      await new Promise(resolve => setTimeout(resolve, 10));
    }
    assert.equal(d.querySelectorAll(".mini-monat").length, 12,
      JSON.stringify({ state: T.zustand(), registers: [...d.querySelectorAll('.registerknopf')].map(n => n.textContent) }));
    assert.equal(d.querySelectorAll(".mm-tag.hat").length, 0);
    assert.ok(d.querySelector('[data-fokus="planer-tag:2026-09-12"]').classList.contains("jt"));
    assert.equal(T.suchTrefferFuer("planer", ["ordinary"]).length, 0);
    assert.ok(T.suchTrefferFuer("planer", ["birthday"]).length);
    assert.equal(T.planerKalenderModell(2026).icsIncomplete, false);
    assert.equal(workers, 0);
    const month = T.planerMonatsModell(2026, 8);
    assert.equal(month.icsIncomplete, false);
    const day = month.wochen.flatMap(week => week.tage).find(day => day.iso === "2026-09-12");
    assert.equal(day.eintraege.filter(entry => entry.art === "termin").length, 19);
    const ods = T.planerOdsNutzlast(month);
    const html = new JSDOM(T.planerDruckSeite(month));
    try {
      const cell = html.window.document.querySelector("td.voll");
      assert.equal(cell.querySelectorAll(".eintrag:not(.mehr)").length, 5);
      assert.equal(cell.querySelector(".mehr").textContent, "+" + (day.eintraege.length - 5));
      assert.ok(cell.querySelector(".tag-inhalt"));
      assert.ok(ods.zeilen.flat().some(text => text.includes("Ordinary appointment 18")));
      assert.equal(JSON.stringify(T.daten()), before, "Planner/export changed persisted data");
    } finally { html.window.close(); }
    console.log("PASS normal Planner and complete month payload: " + web);

    await T.wechsel("notizen");
    for (const available of [false, true]) {
      w.App.telefonStand({ peers: [], kdeconnect: { available, device_count: 1, device_id: "synthetic-phone-000000000000000001" } });
      w.App.telefonAntwort({ nummer: "+12025550123", device_id: "synthetic-phone-000000000000000001" });
      input("Synthetic SMS \u2014 test \ud83d\ude42");
      const row = d.querySelector(".sms-komponist");
      const [content, send, schedule] = row.children;
      assert.ok(content.classList.contains("sms-komponist-text"));
      assert.equal(send.textContent, "Send SMS"); assert.equal(schedule.textContent, "Schedule");
      const preview = content.querySelector(".sms-anpassung");
      const [confirm, cancel] = preview.querySelectorAll("button");
      assert.equal(confirm.textContent, "Send adjusted text"); assert.equal(cancel.textContent, "Cancel");
      assert.ok(!preview.textContent.includes("[object HTMLButtonElement]"));
      const count = sent().length;
      cancel.click(); assert.ok(preview.classList.contains("verborgen"));
      assert.equal(sent().length, count);
      input("Synthetic SMS \u2014 test \ud83d\ude42");
      assert.equal(confirm.disabled, !available, "Adjusted send must honor offline state");
      confirm.click(); confirm.click();
      assert.equal(sent().length, count + Number(available), "Repeated confirmation must not dispatch twice");
      if (available) {
        assert.ok(send.disabled && confirm.disabled);
        input("Edited draft \u2014 while pending");
        confirm.click(); send.click();
        assert.equal(sent().length, count + 1, "Editing must not bypass pending dispatch");
        w.App.kdeSmsStatus({ ok: true, state: "queued", client_ref: sent().at(-1).clientRef });
        assert.equal(T.daten().smsVerlauf.at(-1).status, "queued");
        w.App.kdeSmsStatus({ ok: true, state: "submitted", client_ref: sent().at(-1).clientRef });
        assert.equal(T.daten().smsVerlauf.at(-1).status, "submitted");
        assert.equal(d.querySelector(".sms-eingabe").value, "Edited draft \u2014 while pending",
          "Acknowledging the previous SMS must not discard a new draft");
        assert.ok(!send.disabled && !confirm.disabled);
      }
      d.querySelector(".sms-schliessen").click();
    }
    console.log("PASS actual SMS confirmation buttons, offline and pending: " + web);
    // An outgoing KDE history row is not a receipt for a local submission.
    // Repeated text and timestamps are neither device nor message identity.
    const phone = "synthetic-phone-000000000000000001";
    const other = "synthetic-phone-000000000000000002";
    const stamp = Date.now(), number = "+12025550123", repeated = "Repeated echo";
    const snapshot = value => JSON.parse(JSON.stringify(value));
    const book = T.daten(), preserved = snapshot(book.smsVerlauf);
    const submission = sent().at(-1);
    const submitted = preserved.find(r => r.clientRef === submission.clientRef);
    assert.ok(submitted && submitted.status === "submitted");
    const sentCount = sent().length;
    const alerts = () => messages.filter(m => m.cmd === "telefon_sms_benachrichtigen").length;
    const alertCount = alerts();
    const pending = (ref, device = phone) => ({
      id: "kde:out:" + ref, clientRef: ref, nummer: number, land: "US", kontaktId: "",
      weg: "kde", richtung: "ausgang", zeit: stamp, text: repeated,
      status: "queued", geraet: device, fehler: ""
    });
    const echo = (sms, device = phone, thread = "42", extra = {}) => w.App.telefonSmsEmpfangen({
      from: number, incoming: false, text: repeated, timestamp_ms: stamp,
      device_id: device, thread_id: thread, sms_id: sms, notify: true, ...extra
    });
    const identity = (sms, device = phone, thread = "42") => `kde:${device}:${thread}:${sms}`;
    const current = () => snapshot(book.smsVerlauf);
    const checkRows = (expected, label) => {
      const actual = current();
      assert.equal(new Set(actual.map(r => r.id)).size, actual.length, label + ": duplicate stored ID");
      assert.deepEqual(actual.map(r => r.id), expected, label);
      assert.deepEqual(snapshot(T.normalisiere({ smsVerlauf: actual }).smsVerlauf).map(r => r.id), expected,
        label + ": normalizer lost an ID");
    };
    try {
      book.smsVerlauf = [];
      echo("101"); echo("102"); echo("101"); echo("101", other); echo("101", phone, "43");
      checkRows([identity("101"), identity("102"), identity("101", other), identity("101", phone, "43")],
        "Different provider IDs, threads and devices");
      assert.ok(book.smsVerlauf.every(r => r.richtung === "ausgang" && r.status === "sent"));
      for (const [label, rows, device] of [
        ["other device", [pending("a")], other],
        ["unbound legacy", [pending("b", "")], phone],
        ["two pending", [pending("c"), pending("d")], phone],
        ["same device without submission proof", [pending("e")], phone]
      ]) {
        const before = snapshot(rows);
        book.smsVerlauf = rows;
        echo("103", device);
        echo("103", device);
        checkRows([...before.map(r => r.id), identity("103", device)], label);
        assert.deepEqual(current().slice(0, before.length), before, label + ": unrelated local submission changed");
        w.App.kdeSmsStatus({ ok: true, state: "submitted", client_ref: before[0].clientRef });
        assert.equal(book.smsVerlauf[0].status, "submitted");
        assert.equal(book.smsVerlauf.at(-1).status, "sent");
        const saved = current();
        echo("103", device);
        assert.deepEqual(current(), saved, label + ": replay rewrote history");
      }
      assert.equal(sent().length, sentCount, "History import initiated a new send");
      assert.equal(alerts(), alertCount, "Outgoing history triggered an incoming alert");
      assert.equal(submitted.geraet, submission.device_id || submission.deviceId || "",
        "Local history and the native submission must identify the same device");
    } finally { book.smsVerlauf = preserved; }
    console.log("PASS distinct outgoing SMS history and pending submissions: " + web);

    // Only the matching native reply may affect a local draft or scheduled submission.
    {
      const countBeforeStatus = sent().length;
      const book = T.daten(), phone = "synthetic-phone-000000000000000001";
      const other = "synthetic-phone-000000000000000002", nummer = "+12025550123";
      const state = () => JSON.stringify([book.smsPlanung, book.smsVerlauf]);
      const ack = (ref, extra = {}) => w.App.kdeSmsStatus({
        ok: true, state: "submitted", client_ref: ref, ...extra
      });
      const unchanged = (label, action) => {
        const before = state();
        action();
        assert.equal(state(), before, label);
      };
      w.App.telefonStand({ peers: [], kdeconnect: { available: true, device_count: 1, device_id: phone } });
      w.App.telefonAntwort({ nummer, device_id: phone });
      input("Synthetic pending draft");
      const send = d.querySelector(".sms-komponist > .hauptknopf");
      const draft = () => d.querySelector(".sms-eingabe").value;
      send.click();
      assert.equal(sent().length, countBeforeStatus + 1);
      const ref = sent()[countBeforeStatus].clientRef, local = book.smsVerlauf.at(-1);
      assert.equal(local.geraet, phone);
      const pending = (label, action) => {
        unchanged(label, action);
        assert.equal(draft(), "Synthetic pending draft", label);
        assert.equal(send.disabled, true, label);
      };
      pending("other route", () => w.App.telefonSmsStatus({ client_ref: ref, state: "delivered" }));
      pending("other phone", () => ack(ref, { device_id: other }));
      pending("no KDE delivery receipt", () => ack(ref, { state: "delivered" }));
      pending("conflicting references", () => ack(ref, { clientRef: "other" }));
      pending("no coercion", () => ack([ref]));
      book.smsVerlauf.push({ ...local, id: "foreign" });
      pending("duplicate reference", () => ack(ref));
      book.smsVerlauf.pop();
      book.smsPlanung.push({ id: "foreign", clientRef: ref, status: "queued" });
      pending("plan claims manual dispatch", () => ack(ref));
      book.smsPlanung.pop();
      pending("queue is not delivery", () => ack(ref, { state: "queued" }));
      ack(ref, { device_id: phone });
      assert.equal(local.status, "submitted");
      assert.equal(draft(), "");
      input("Later draft");
      ack(ref);
      assert.equal(draft(), "Later draft");
      d.querySelector(".sms-schliessen").click();

      const key = "plan:sample";
      const row = { ...local, id: "kde:out:" + key, clientRef: key, status: "queued" };
      const plan = { id: "sample", clientRef: key, status: "queued", nummer: row.nummer,
        land: row.land, text: row.text, zeit: Date.now(), fehler: "" };
      book.smsPlanung = [plan];
      book.smsVerlauf = [row];
      unchanged("wrong planned device", () => ack(key, { device_id: other }));
      unchanged("wrong planned route", () => w.App.telefonSmsStatus({ client_ref: key, state: "sent" }));
      for (const change of [{ richtung: "eingang" }, { weg: "other" }, { id: "kde:provider" },
                            { clientRef: "different" }, { text: "different" }]) {
        book.smsVerlauf = [{ ...row, ...change }];
        unchanged(JSON.stringify(change), () => ack(key));
      }
      book.smsVerlauf = [row, { ...row, clientRef: "other" }];
      unchanged("duplicate history ID", () => ack(key));
      book.smsVerlauf = [row];
      book.smsPlanung.push({ ...plan, id: "different" });
      unchanged("duplicate plan reference", () => ack(key));
      book.smsPlanung.pop();
      book.smsPlanung = [{ ...plan, id: "different" }];
      unchanged("plan ID mismatch", () => ack(key));
      book.smsPlanung = [plan];
      ack(key, { ok: false, state: "uncertain", device_id: "" });
      assert.equal(plan.status, "uncertain"); assert.equal(row.status, "uncertain");
      ack(key);
      assert.equal(plan.status, "submitted"); assert.equal(row.status, "submitted");
      unchanged("late queue", () => ack(key, { state: "queued" }));
      unchanged("late failure after handoff", () => ack(key, { ok: false, state: "failed" }));
      unchanged("late uncertain after handoff", () => ack(key, { ok: false, state: "uncertain" }));
      row.status = "delivered";
      unchanged("prior delivery", () => ack(key, { ok: false, state: "failed" }));
      book.smsVerlauf = [];
      plan.status = "queued";
      ack(key);
      assert.equal(plan.status, "submitted", "history cleared");
      book.smsPlanung = [];
      book.smsVerlauf = [row];
      row.status = "queued";
      ack(key, { device_id: phone });
      assert.equal(row.status, "submitted", "plan deleted");
      const limit = "x".repeat(160);
      const boundary = { ...row, clientRef: limit, id: "kde:out:" + limit, status: "queued", geraet: "" };
      book.smsVerlauf = [boundary];
      unchanged("overlong callback", () => ack(limit + "y"));
      book.smsVerlauf.push({ ...boundary, id: boundary.id + "y", clientRef: limit + "y" });
      unchanged("ambiguous native prefix", () => ack(limit, { ok: false, state: "failed" }));
      book.smsVerlauf.pop();
      ack(limit, { device_id: phone });
      assert.equal(boundary.status, "submitted", "exact boundary, unbound sender");
      for (const change of [{ clientRef: limit + "y" }, { weg: "other" }]) {
        book.smsVerlauf = T.normalisiere({ smsVerlauf: [{ ...boundary, ...change, status: "queued" }] }).smsVerlauf;
        assert.equal(book.smsVerlauf.length, 1);
        unchanged("normalization must not invent a local key", () => ack(limit));
      }
      // A retained legacy alias must not restore a rejected canonical reference on re-open.
      for (const [label, fields, accepted] of [
        ["conflicting history aliases", { clientRef: limit, client_ref: "other" }, false],
        ["empty canonical key", { clientRef: "", client_ref: limit }, false],
        ["non-string canonical key", { clientRef: 0, client_ref: limit }, false],
        ["wrong route and legacy alias", { weg: "other", client_ref: limit }, false],
        ["identical aliases", { clientRef: limit, client_ref: limit }, true],
        ["legacy key only", { client_ref: limit }, true]
      ]) {
        const historic = { ...boundary, status: "queued" };
        delete historic.clientRef;
        book.smsVerlauf = [{ ...historic, ...fields }];
        for (let pass = 0; pass < 2; pass++) {
          book.smsVerlauf = T.normalisiere({ smsVerlauf: snapshot(book.smsVerlauf) }).smsVerlauf;
          assert.equal(book.smsVerlauf.length, 1, label);
          assert.equal(book.smsVerlauf[0].clientRef, accepted ? limit : "", label);
        }
        if (accepted) {
          ack(limit);
          assert.equal(book.smsVerlauf[0].status, "submitted", label);
        } else unchanged(label, () => ack(limit));
      }
      assert.equal(sent().length, countBeforeStatus + 1);
      console.log("PASS SMS status association: " + web);
    }
  } finally { w.close(); }
}

(async () => {
  const roots = [path.resolve(__dirname, "../app/web")];
  const linux = path.resolve(__dirname, "../../magnolie-organizer/web");
  if (fs.existsSync(linux)) roots.push(linux);
  for (const web of roots) await check(web);
})().catch(error => { console.error(error); process.exitCode = 1; });
