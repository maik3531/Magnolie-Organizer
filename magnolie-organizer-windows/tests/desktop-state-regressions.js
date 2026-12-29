"use strict";

const fs = require("node:fs"), path = require("node:path"), assert = require("node:assert/strict");
const { webcrypto } = require("node:crypto");
const vm = require("node:vm");
const { JSDOM } = require("jsdom");
const windows = path.resolve(__dirname, "../app/web");
const siblingLinux = path.resolve(__dirname, "../../magnolie-organizer");
const embeddedLinux = path.resolve(__dirname, "../shared/magnolie-organizer");
const linux = path.resolve(process.env.MAGNOLIE_LINUX_SOURCE ||
  (fs.existsSync(path.join(siblingLinux, "web/index.html")) ? siblingLinux : embeddedLinux), "web");
const roots = process.env.MAGNOLIE_WEB ? [process.env.MAGNOLIE_WEB] : [windows, linux].filter(root => fs.existsSync(root));
const plain = value => JSON.parse(JSON.stringify(value));
const tick = () => new Promise(resolve => setImmediate(resolve));

async function boot(web, data = {}, initialize = true, options = {}) {
  const dom = new JSDOM(fs.readFileSync(path.join(web, "index.html"), "utf8"), {
    runScripts: "outside-only", url: "https://desktop-regression.invalid/index.html", pretendToBeVisual: true
  });
  const w = dom.window, messages = [], timers = [];
  w.setTimeout = (fn, delay) => { const timer = { fn, delay }; timers.push(timer); return timer; };
  w.clearTimeout = timer => { if (timer) timer.cancelled = true; };
  w.setInterval = () => 0; w.requestAnimationFrame = () => 0;
  w.HTMLElement.prototype.scrollIntoView = () => {};
  w.TextEncoder = TextEncoder; w.TextDecoder = TextDecoder;
  Object.defineProperty(w.crypto, "subtle", { value: options.subtle || webcrypto.subtle });
  w.__MAGNOLIE_BRUECKE__ = "regression";
  w.webkit = { messageHandlers: { regression: { postMessage: text => messages.push(JSON.parse(text)) } } };
  w.eval(fs.readFileSync(path.join(web, "i18n.js"), "utf8"));
  w.eval(fs.readFileSync(path.join(web, "zeichenblatt.js"), "utf8"));
  if (fs.existsSync(path.join(web, "appearance.js"))) w.eval(fs.readFileSync(path.join(web, "appearance.js"), "utf8"));
  w.eval(fs.readFileSync(path.join(web, "normative-timezones.js"), "utf8"));
  if (options.restoreProbe) {
    w.eval(require("./restore-probe.cjs")(fs.readFileSync(path.join(web, "anwendung.js"), "utf8")));
  } else {
    w.eval(fs.readFileSync(path.join(web, "anwendung.js"), "utf8"));
  }
  await tick();
  if (initialize) w.App.init({ daten: data, neu: false, regional: { language: "en", timeZone: "UTC" } });
  const t = w.OrganizerTest;
  return { w, t, messages, timers, close: () => dom.window.close(),
    saves: () => messages.filter(message => message.cmd === "speichern"),
    input(selector, value) { const field = w.document.querySelector(selector); assert.ok(field, selector);
      field.value = value; field.dispatchEvent(new w.Event("input", { bubbles: true })); return field; },
    answer(text) { const button = [...w.document.querySelectorAll("#aenderungen-schleier button")].find(button => button.textContent === text);
      assert.ok(button, text); button.click(); },
    ack(ok = true) { const save = messages.filter(message => message.cmd === "speichern").at(-1); assert.ok(save);
      w.App.gespeichert({ id: save.id, ok }); return save; }
  };
}

const snapshotId = "00000000-0000-4000-8000-000000000194";
const marker = { id: "original-194", titel: "Old book", text: "Synthetic baseline" };

async function restoreBusy(web) {
  const b = await boot(web, { notizen: [{ ...marker }],
    einstellungen: { allgemein: { handbuchHinweisGezeigt: true } } });
  try {
    const { App, document: d } = b.w;
    b.w.eval(fs.readFileSync(path.join(web, "mcp-protocol.js"), "utf8"));
    const session = "a".repeat(48);
    let seq = 0;
    async function rpc(method, params) {
      const id = ++seq, invocation = id.toString(16).padStart(48, "0");
      const notification = method.startsWith("notifications/");
      const message = { jsonrpc: "2.0", method, params };
      if (!notification) message.id = id;
      await App.mcpRequest({ session, invocation, message });
      const replies = b.messages.filter(m => m.cmd === "mcp_antwort" && m.invocation === invocation);
      assert.equal(replies.length, 1);
      assert.equal(replies[0].session, session);
      const response = replies[0].response;
      if (notification) return assert.equal(response, null);
      assert.equal(response.id, id);
      assert.equal(response.error, undefined);
      return response.result;
    }
    const call = (name, args = {}) => rpc("tools/call", { name, arguments: args });
    const init = await rpc("initialize", { protocolVersion: "2025-06-18", capabilities: {},
      clientInfo: { name: "restore-fixture", version: "1" } });
    assert.equal(init.serverInfo.name, "magnolie-organizer");
    await rpc("notifications/initialized", {});
    // Drain only startup migration saves; never acknowledge a restore here.
    let acknowledged = 0;
    await tick();
    while (b.saves().length > acknowledged) {
      assert.ok(acknowledged < 4);
      assert.equal(b.saves().length, acknowledged + 1);
      b.ack(); acknowledged++;
      await tick();
    }
    let original = b.t.daten();
    const packets = cmd => b.messages.filter(m => m.cmd === cmd);
    const restores = () => packets("journal_wiederherstellen");
    const contains = (book, id, text) => book.notizen.some(n => n.id === id && n.text === text);
    async function probe(phase, number) {
      const pending = phase === "pending";
      const status = (await call("organizer_status")).structuredContent;
      assert.equal(status.ready, true);
      assert.equal(status.locked, false);
      assert.equal(status.dialogOpen, false);
      assert.equal(status.editorDirty, false);
      assert.equal(b.t.daten() === original, true);
      assert.ok(contains(original, marker.id, marker.text));
      assert.equal(b.saves().length, acknowledged);
      const id = `19400000-0000-4000-8000-00000000000${number}`;
      const text = `Synthetic ${phase}`;
      assert.ok(!original.notizen.some(n => n.id === id));
      const start = b.messages.length;
      const result = call("organizer_note_create", { id, title: phase, text });
      await tick();
      const fresh = b.saves().slice(acknowledged);
      if (fresh.length === 0) {
        const reply = await result;
        assert.ok(pending, `${phase}: missing control save`);
        assert.equal(reply.isError, true);
        assert.equal(reply.structuredContent.code, "native_busy");
        assert.ok(!original.notizen.some(n => n.id === id));
        assert.equal(b.saves().length, acknowledged);
        return;
      }
      assert.ok(!pending, "MCP attempted an old-book save during restore");
      assert.equal(fresh.length, 1);
      const save = fresh[0], payload = JSON.parse(save.text);
      assert.ok(b.messages.indexOf(save) >= start);
      assert.ok(contains(payload, marker.id, marker.text));
      assert.ok(contains(payload, id, text));
      assert.ok(contains(original, id, text));
      assert.ok(b.t.daten() === original);
      assert.ok(!b.messages.slice(start).some(m => m.cmd === "mcp_antwort"), "Premature MCP reply");
      assert.equal(b.ack(), save);
      acknowledged++;
      const reply = await result;
      assert.ok(!reply.isError);
      assert.equal(reply.structuredContent.id, id);
      assert.equal(reply.structuredContent.persisted, true);
      assert.equal(b.saves().length, acknowledged);
    }
    await probe("before", 1);
    const click = selector => d.querySelector(selector).click();
    async function journal() {
      d.querySelector("#knopf-einstellungen").click();
      d.querySelector("#einst-tab-sicherheit").click();
      App.journalStand({ status: "off", intervall: "off", snapshots: [{ snapshotId,
        createdAt: "2026-09-24T10:00:00Z", integrity: "ok", reason: "manual",
        summary: { notizen: 1 }, payload: { size: 1024 } }] });
      const row = d.querySelector(".journal-eintrag");
      const all = row.querySelector(".journal-bereiche input");
      if (!all.checked) all.click();
      assert.ok(all.checked);
      const restore = [...row.querySelectorAll(".journal-aktionen button")]
        .find(button => button.textContent === b.w.MagnolieI18n.gettext("Restore"));
      assert.ok(restore && !restore.disabled);
      restore.click();
      assert.ok(!d.querySelector("#dialog-schleier").classList.contains("verborgen"));
      d.querySelector("#dialog-ja").click();
      await tick();
      click("#einstellungen-zu");
      await tick();
    }
    const failed = { ok: false, committed: false, fehler: "Synthetic" };
    const stale = { ok: true, committed: true, daten: { notizen: [] } };
    await journal();
    assert.equal(restores().length, 1);
    const { requestId, ...packet } = restores()[0];
    assert.match(requestId, /^gui-restore:/);
    assert.deepEqual(packet, { cmd: "journal_wiederherstellen", snapshotId, bereiche: ["all"], modus: "replace" });
    await probe("pending", 2);
    await journal();
    assert.equal(restores().length, 1);
    const args = { id: snapshotId, expected_revision: "a".repeat(64), expected_book_revision: "b".repeat(64),
      areas: ["all"], mode: "replace" };
    assert.equal((await call("organizer_recovery_snapshot_restore", args)).structuredContent.code, "native_busy");
    App.journalWiederhergestellt({ ...stale, requestId: "foreign" });
    App.journalWiederhergestellt(stale);
    App.gesamtarchivImportiert({ ...stale, requestId });
    App.journalWiederhergestellt({ ...stale, requestId, daten: { notizen: false } });
    App.journalWiederhergestellt({ ...failed, requestId, outcomeUnknown: true });
    await probe("pending", 2);
    App.journalWiederhergestellt({ ...failed, requestId });
    App.journalWiederhergestellt({ ...stale, requestId });
    await probe("after", 3);

    function choose(archive) {
      App[archive ? "gesamtarchivAusgewaehlt" : "sicherungAusgewaehlt"]({
        ok: true, pfad: archive ? "synthetic.magnolie" : "synthetic.json", geprueft: true
      });
      click("#sicherung-bestaetigen");
    }
    const close = () => click("#sicherung-abbrechen");
    for (const archive of [false, true]) {
      const cmd = archive ? "gesamtarchiv_importieren" : "sicherung_wiederherstellen";
      const callback = archive ? "gesamtarchivImportiert" : "sicherungWiederhergestellt";
      original.notizen[0].titel += " changed";
      choose(archive);
      assert.equal(b.saves().length, acknowledged + 1);
      b.ack(false); acknowledged++; await tick();
      assert.equal(packets(cmd).length, 0);
      assert.equal(d.querySelector("#sicherung-bestaetigen").disabled, false);
      close();
      choose(archive);
      assert.equal(packets(cmd).length, 0);
      assert.equal(b.saves().length, acknowledged + 1);
      const blocked = await call("organizer_note_create", { title: "Pending", text: "Blocked" });
      assert.equal(blocked.structuredContent.code, "native_busy");
      close(); // Explicit cancellation during preparation must invalidate the queued closure.
      b.ack(); acknowledged++; await tick();
      assert.equal(packets(cmd).length, 0);
      choose(archive); await tick();
      assert.equal(packets(cmd).length, 1);
      const first = packets(cmd)[0];
      close();
      App[callback]({ ...failed, requestId });
      await probe("pending", 4);
      App[callback]({ ...failed, requestId: first.requestId });
      choose(archive); await tick();
      assert.equal(packets(cmd).length, 2);
      const second = packets(cmd)[1];
      assert.notEqual(first.requestId, second.requestId);
      close();
      App[callback]({ ...stale, requestId: first.requestId });
      await probe("pending", 4);
      const daten = plain(original);
      daten.notizen[0].titel = archive ? "Archive" : "Backup";
      App[callback]({ ok: true, committed: true, requestId: second.requestId, daten });
      assert.notEqual(b.t.daten(), original);
      original = b.t.daten();
      assert.equal(original.notizen[0].titel, archive ? "Archive" : "Backup");
      App[callback]({ ...stale, requestId: second.requestId });
      await probe("after", archive ? 6 : 5);
    }
    if (path.basename(path.dirname(web)) === "app") {
      App.sicherungAusgewaehlt({ ok: true, pfad: "redirect.magnolie" });
      click("#sicherung-bestaetigen"); await tick();
      const backup = packets("sicherung_wiederherstellen").at(-1);
      assert.equal(backup.pfad, "redirect.magnolie");
      close();
      const preview = { ok: true, geprueft: true, pfad: backup.pfad, requestId: "preview:" + backup.requestId };
      App.gesamtarchivAusgewaehlt({ ...preview, requestId: backup.requestId });
      await probe("pending", 7);
      App.gesamtarchivAusgewaehlt(preview);
      assert.ok(!d.querySelector("#sicherung-schleier").classList.contains("verborgen"));
      close();
      App.gesamtarchivAusgewaehlt(preview);
      await probe("after", 7);
    }
    const bridge = b.w.webkit.messageHandlers.regression, post = bridge.postMessage;
    const count = restores().length;
    bridge.postMessage = null;
    try { await journal(); } finally { bridge.postMessage = post; }
    assert.equal(restores().length, count);
    await probe("after", 9);
    bridge.postMessage = raw => {
      post(raw);
      if (JSON.parse(raw).cmd === "journal_wiederherstellen") throw new Error("delivery uncertain");
    };
    try { await journal(); } finally { bridge.postMessage = post; }
    assert.equal(restores().length, count + 1);
    await probe("pending", 8);
    App.journalWiederhergestellt({ ...failed, requestId: restores().at(-1).requestId });
    let nested;
    bridge.postMessage = raw => {
      post(raw);
      const msg = JSON.parse(raw);
      if (msg.cmd !== "journal_wiederherstellen") return;
      nested = call("organizer_note_create", { title: "Nested", text: "Blocked" });
      App.journalWiederhergestellt({ ...failed, requestId: msg.requestId });
      throw new Error("after synchronous reply");
    };
    await journal();
    assert.equal((await nested).structuredContent.code, "native_busy");
    bridge.postMessage = post;
    await probe("after", 8);
    for (const cancel of [true, false]) {
      const expected_book_revision = (await call("organizer_book_revision_read")).structuredContent.revision;
      let dispatched;
      const sent = new Promise(resolve => { dispatched = resolve; });
      bridge.postMessage = raw => {
        post(raw);
        const msg = JSON.parse(raw);
        if (msg.cmd === "journal_wiederherstellen") dispatched(msg);
        if (msg.cmd === "speichern") { acknowledged++; b.ack(); }
      };
      const pendingId = seq + 1;
      const pending = call("organizer_recovery_snapshot_restore", { ...args, expected_book_revision });
      const msg = await sent;
      bridge.postMessage = post;
      if (cancel) await rpc("notifications/cancelled", { requestId: pendingId });
      else b.timers.filter(t => t.delay === 25000 && !t.cancelled).at(-1).fn();
      assert.equal((await pending).structuredContent.code, cancel ? "cancelled" : "native_timeout");
      const count = restores().length;
      await journal();
      assert.equal(restores().length, count);
      await probe("pending", 4);
      const daten = plain(original);
      daten.notizen[0].titel = "Committed after " + pendingId;
      App.journalWiederhergestellt({ ok: true, committed: true, requestId: msg.requestId, daten });
      original = b.t.daten();
      assert.equal(original.notizen[0].titel, "Committed after " + pendingId);
      App.journalWiederhergestellt({ ...stale, requestId: msg.requestId });
      assert.equal(b.t.daten(), original);
    }
    await journal();
    const gui = restores().at(-1);
    const daten = plain(original);
    daten.notizen[0].titel = "GUI journal";
    const start = b.timers.length;
    App.journalWiederhergestellt({ ok: true, committed: true, requestId: gui.requestId, daten });
    assert.equal(b.t.daten().notizen[0].titel, "GUI journal");
    assert.ok(b.timers.slice(start).some(t => t.delay === 500));
    await journal();
    const late = restores().at(-1);
    App.init({ gesperrt: true });
    App.journalWiederhergestellt({ ...stale, requestId: late.requestId });
    assert.equal((await call("organizer_status")).structuredContent.locked, true);
    App.init({ daten: plain(daten), neu: false });
    await journal();
    const switched = restores().at(-1);
    assert.notEqual(switched.requestId, late.requestId);
    App.init({ daten: plain(daten), neu: false });
    const current = b.t.daten();
    App.journalWiederhergestellt({ ...stale, requestId: switched.requestId });
    assert.equal(b.t.daten(), current);
    assert.equal((await call("organizer_note_create", { title: "Stale", text: "Blocked" })).structuredContent.code, "native_busy");
  } finally { b.close(); }
}

async function run(web) {
  const restoreWatchdog = setTimeout(() => { throw new Error("Restore regression timeout: " + web); }, 15000);
  try { await restoreBusy(web); } finally { clearTimeout(restoreWatchdog); }
  if (web === windows) assert.match(fs.readFileSync(path.resolve(web, "../../ExchangeCodec.cs"), "utf8"),
    /InstanceUid\(string uid, IcsProperty recurrenceId\) => uid \+ "#" \+ recurrenceId.Value/,
    "Update frontend instance identities together with the native decoder contract");
  let cases = 0;
  async function test(name, fn, data = {}, initialize = true, options = {}) {
    const b = await boot(web, data, initialize, options);
    let timeout;
    if (process.env.MAGNOLIE_TEST_TRACE) console.log(web + ": " + name);
    try {
      await Promise.race([fn(b), new Promise((_, reject) => {
        timeout = setTimeout(() => reject(new Error("Test timed out")), 10000);
      })]);
      cases++;
    }
    catch (error) { error.message = path.basename(path.dirname(web)) + ": " + name + ": " + error.message; throw error; }
    finally { clearTimeout(timeout); b.close(); }
  }

  if (web === windows) await test("locked restart never requests another password", async b => {
    const { App, document, KeyboardEvent } = b.w;
    const locked = { gesperrt: true, neu: false, ladeFehler: "<b>PRIVATE_ERROR</b>", regional: { language: "en" } };
    const hint = () => document.querySelector("#sperr-hinweis").textContent;
    App.init({ ...locked, reloadRequired: "true" });
    assert.equal(hint(), "Please unlock");
    assert.ok(document.querySelector("#sperr-feld"));
    App.init({ ...locked, reloadRequired: true });
    const message = "The password change may have taken effect. Restart Magnolie Organizer before saving again.";
    assert.equal(hint(), message);
    assert.equal(document.querySelector("#sperr-hinweis").childElementCount, 0);
    assert.equal(document.querySelector("#sperr-schleier :is(button,input)"), null);
    for (const key of ["1", "Enter", "Escape"])
      document.dispatchEvent(new KeyboardEvent("keydown", { key, bubbles: true }));
    App.entsperrtFehler({ fehler: locked.ladeFehler, wartet: 5 });
    await tick();
    assert.equal(hint(), message);
    assert.ok(!document.body.textContent.includes("PRIVATE_ERROR"));
    assert.equal(document.querySelector(".sperr-blatt.zittert"), null);
    assert.ok(!b.messages.some(m => m.cmd === "beenden_bereit"));
    App.vorBeenden();
    await tick();
    assert.equal(b.messages.filter(m => m.cmd === "beenden_bereit").length, 1);
    assert.ok(!b.messages.some(m => m.cmd === "beenden_abgebrochen"));
    assert.ok(!b.messages.some(m => m.cmd === "entsperren" || m.cmd === "speichern"));
  }, {}, false);

  await test("unconfirmed startup cannot save", async b => {
    assert.equal(b.w.document.querySelector("#schreibtisch").hasAttribute("inert"), true);
    for (const timer of b.timers.filter(timer => timer.delay === 2500)) timer.fn();
    b.t.speichereJetzt(); assert.equal(b.saves().length, 0);
    b.w.App.vorBeenden(); await tick();
    assert.equal(b.saves().length, 0);
    b.w.App.init({ daten: { notizen: [{ id: "existing", titel: "Existing", text: "Keep", html: "Keep" }] }, neu: false });
    assert.equal(b.w.document.querySelector("#schreibtisch").hasAttribute("inert"), false);
    b.t.speichereJetzt(); assert.equal(JSON.parse(b.saves().at(-1).text).notizen[0].id, "existing");
  }, {}, false);

  await test("failed weather leaves the calendar clear and retries silently", async b => {
    const document = b.w.document;
    await b.t.wechsel("kalender");
    document.querySelector('#ansicht-umschalter [data-ansicht="day"]').click();
    const requests = () => b.messages.filter(message => message.cmd === "wetter");
    const initial = requests().at(-1);
    assert.ok(initial, "no weather request in the day view");
    const noWeather = () => assert.equal(document.querySelector(".wetter-kasten, .wetter-platzhalter"), null);
    const nextWeatherRequest = () => {
      const previous = requests().at(-1);
      const timer = b.t.wetterStand().timer;
      assert.ok(timer && !timer.cancelled);
      const nextTime = b.w.Date.now() + timer.delay + 1000;
      b.w.Date.now = () => nextTime;
      timer.fn();
      const request = requests().at(-1);
      assert.notEqual(request.kennung, previous.kennung);
      return request;
    };
    noWeather();
    const forecast = { ok: true, ort: "Testort", tage: [{ datum: "2026-09-10", min: 10, max: 20 }] };
    b.w.App.wetterErgebnis({ ...forecast, kennung: initial.kennung });
    assert.ok(document.querySelector(".wetter-kasten") && document.querySelector(".wetter-platzhalter"));
    const failed = nextWeatherRequest();
    b.w.App.wetterErgebnis({ ok: false, kennung: failed.kennung, fehler: "test transport failure" });
    noWeather();
    assert.ok(!document.body.textContent.includes("test transport failure"));
    const retry = b.t.wetterStand().timer;
    assert.ok(retry && !retry.cancelled && retry.delay >= 899000 && retry.delay <= 900000);
    const renewed = nextWeatherRequest();
    b.w.App.wetterErgebnis({ ...forecast, kennung: renewed.kennung });
    assert.ok(document.querySelector(".wetter-tagname"));
    const empty = nextWeatherRequest();
    b.w.App.wetterErgebnis({ ok: true, kennung: empty.kennung, tage: [] });
    noWeather();
  }, { einstellungen: { allgemein: { wetter: true } } });

  await test("anniversary dismissal defaults to manual and saves independently", async b => {
    const reminder = b.t.daten().einstellungen.erinnerung;
    assert.equal(reminder.jahrestage.autoAusblenden, false);
    const ordinary = { vorlauf: reminder.vorlauf, art: reminder.art, verpasste: reminder.verpasste };
    b.t.oeffneEinstellungen();
    b.w.document.querySelector("#einst-tab-erinnerung").click();
    const toggle = b.w.document.querySelector("#erinnerung-jahrestage-auto-ausblenden");
    assert.ok(toggle && !toggle.checked && !toggle.disabled);
    toggle.checked = true; toggle.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    assert.equal(reminder.jahrestage.autoAusblenden, true);
    assert.deepEqual({ vorlauf: reminder.vorlauf, art: reminder.art, verpasste: reminder.verpasste }, ordinary);
    const saved = JSON.parse(b.saves().at(-1).text);
    assert.equal(saved.einstellungen.erinnerung.jahrestage.autoAusblenden, true);
    assert.equal(b.t.normalisiere(saved).einstellungen.erinnerung.jahrestage.autoAusblenden, true);
    b.ack();
    toggle.checked = false; toggle.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    assert.equal(b.t.daten().einstellungen.erinnerung.jahrestage.autoAusblenden, false);
  }, { einstellungen: { erinnerung: { an: true, vorlauf: 30, art: "notification", jahrestage: { an: true } } } });

  await test("notification controls share persistent partial settings without changing records", async b => {
    const records = JSON.stringify([b.t.daten().termine, b.t.daten().kontakte]);
    b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-erinnerung").click();
    for (const [selector, value] of [["#erinnerung-vorlauf", "120"], ["#erinnerung-jahrestage-tage", "7"], ["#erinnerung-art", "sound"]]) {
      const field = b.w.document.querySelector(selector); field.value = value;
      field.dispatchEvent(new b.w.Event("change", { bubbles: true }));
      b.ack(); await tick();
    }
    const saved = b.t.normalisiere(JSON.parse(b.saves().at(-1).text)).einstellungen.erinnerung;
    assert.equal(saved.vorlauf, 120); assert.equal(saved.art, "sound"); assert.equal(saved.jahrestage.tage, 7);
    assert.equal(saved.jahrestage.stunde, 10); assert.equal(saved.jahrestage.autoAusblenden, true);
    assert.equal(JSON.stringify([b.t.daten().termine, b.t.daten().kontakte]), records);
  }, { einstellungen: { erinnerung: { an: true, jahrestage: { an: true, stunde: 10, autoAusblenden: true } } } });

  await test("contact preference controls preserve membership and move the selected index", async b => {
    const records = JSON.stringify([b.t.daten().kontakte, b.t.daten().eigenesProfil]);
    b.t.zustand().adressen.auswahlId = "owned-sort-contact"; b.t.zustand().adressen.buchstabe = "Z";
    b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-adressen").click();
    const sort = b.w.document.querySelector("#adressen-sortierung"); sort.value = "first-name";
    sort.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    assert.equal(b.t.zustand().adressen.buchstabe, "A");
    for (const selector of ["#adressen-personengruppen", "#adressen-eigenes-profil", "#adressen-foto"]) {
      const field = b.w.document.querySelector(selector); field.checked = false;
      field.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    }
    const sender = b.w.document.querySelector("#adressen-absender"); sender.value = "Owned sender\nOwned street 1";
    sender.dispatchEvent(new b.w.Event("input", { bubbles: true }));
    const country = b.w.document.querySelector("#adressen-land"); country.value = "France";
    country.dispatchEvent(new b.w.Event("input", { bubbles: true }));
    b.t.speichereJetzt(); b.ack(); await tick(); b.t.speichereJetzt();
    const saved = b.t.normalisiere(JSON.parse(b.saves().at(-1).text)).einstellungen.adressen;
    assert.equal(saved.sortierung, "first-name"); assert.equal(saved.absender, sender.value);
    assert.equal(saved.personengruppenAn, false); assert.equal(saved.eigenesProfilAn, false); assert.equal(saved.foto, false);
    assert.equal(saved.landCode, ""); assert.equal(JSON.stringify([b.t.daten().kontakte, b.t.daten().eigenesProfil]), records);
  }, { kontakte: [{ id: "owned-sort-contact", vorname: "Alice", nachname: "Zed", vcardRoundtrip: ["BEGIN:VCARD", "CATEGORIES:Work,Colleagues", "END:VCARD"] }],
    einstellungen: { adressen: { personengruppenAn: true } } });

  await test("trash policy controls retain contents and manual-only retention", async b => {
    const contents = JSON.stringify(b.t.daten().papierkorb); assert.equal(b.t.daten().papierkorb.length, 1);
    b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-sicherheit").click();
    const days = b.w.document.querySelector("#papierkorb-tage"); days.value = "0";
    days.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    const enabled = b.w.document.querySelector("#papierkorb-an"); enabled.checked = false;
    enabled.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    assert.equal(b.w.document.querySelector("#papierkorb-tage").disabled, true);
    b.t.speichereJetzt(); b.ack(); await tick(); b.t.speichereJetzt();
    const saved = b.t.normalisiere(JSON.parse(b.saves().at(-1).text));
    assert.equal(saved.einstellungen.papierkorb.an, false); assert.equal(saved.einstellungen.papierkorb.tage, 0);
    assert.equal(JSON.stringify(b.t.daten().papierkorb), contents); assert.equal(saved.papierkorb.length, 1);
  }, { papierkorb: [{ id: "owned-trash-policy", art: "note", name: "Owned trash", geloescht: Date.now(), eintrag: { id: "owned-trashed-note", titel: "Owned trash", text: "Owned content" } }] });

  await test("reminder privacy revocation clears the independent confidential opt-in", async b => {
    const background = JSON.stringify(b.t.daten().einstellungen.sicherheit.hintergrund);
    b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-sicherheit").click();
    const change = (selector, value) => {
      const field = b.w.document.querySelector(selector); field.checked = value;
      field.dispatchEvent(new b.w.Event("change", { bubbles: true })); b.ack();
    };
    change("#kennwort-erinnerungen", false);
    assert.equal(b.w.document.querySelector("#kennwort-vertraulich").disabled, true);
    assert.equal(b.w.document.querySelector("#kennwort-vertraulich").checked, false);
    change("#kennwort-erinnerungen", true);
    assert.equal(b.w.document.querySelector("#kennwort-vertraulich").checked, false);
    change("#kennwort-vertraulich", true);
    const saved = b.t.normalisiere(JSON.parse(b.saves().at(-1).text)).einstellungen.sicherheit;
    assert.equal(saved.erinnernTrotzKennwort, true); assert.equal(saved.vertraulicheErinnerungen, true);
    assert.equal(JSON.stringify(saved.hintergrund), background);
  }, { einstellungen: { sicherheit: { erinnernTrotzKennwort: true, vertraulicheErinnerungen: true } } });

  await test("GUI exchange exports share contact preparation without changing private records", async b => {
    const before = JSON.stringify(b.t.daten());
    b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-export").click();
    for (const name of ["Appointments (.ics)", "Contacts (.vcf)"]) {
      const button = [...b.w.document.querySelectorAll("#einstellungen-schleier button")].find(button => button.textContent === name);
      assert.ok(button, name); button.click(); await tick();
    }
    const exports = b.messages.filter(message => message.cmd === "export");
    assert.equal(exports.length, 2); assert.equal(exports[0].art, "ics-termine"); assert.equal(exports[1].art, "vcf-adressen");
    assert.equal(exports[1].daten[0].syncQuellen, undefined); assert.equal(exports[1].daten[0].fotoAlternativen, undefined);
    assert.equal(JSON.stringify(b.t.daten()), before);
  }, { termine: [{ id: "owned-export-event", titel: "Owned event", datum: "2030-01-02", zeit: "09:00" }],
    kontakte: [{ id: "owned-export-contact", vorname: "Owned", nachname: "Export", syncQuellen: { owned: { marker: "private" } } }] });

  await test("mixed file import shares entity merges and preserves source metadata on replay", async b => {
    const payload = { termine: [{ uid: "owned-mixed-event", datum: "2030-01-02", zeit: "09:00", titel: "Owned mixed appointment", icsQuelleId: "owned-source",
      icsRoundtrip: ["BEGIN:VEVENT", "UID:owned-mixed-event", "DTSTART:20300102T090000Z", "X-OWNED-FIELD:preserve", "END:VEVENT"] }],
      jahrestage: [{ uid: "owned-mixed-anniversary", name: "Owned anniversary", datum: "2000-02-03", typ: "anniversary" }],
      geburtstage: [{ uid: "owned-mixed-birthday", name: "Owned birthday", datum: "2000-02-04" }],
      aufgaben: [{ uid: "owned-mixed-task", titel: "Owned mixed task", faellig: "2030-01-02", icsQuelleId: "owned-source" }],
      notizen: [{ titel: "Owned mixed note", text: "Owned note text", html: "<p>Owned note text</p>" }] };
    b.w.App.importErgebnis(payload);
    assert.equal(b.t.daten().termine.length, 1); assert.equal(b.t.daten().jahrestage.length, 2);
    assert.equal(b.t.daten().aufgaben.length, 1); assert.equal(b.t.daten().notizen.length, 1);
    assert.ok(b.t.daten().termine[0].icsRoundtrip.includes("X-OWNED-FIELD:preserve"));
    const after = JSON.stringify(b.t.daten()); b.w.App.importErgebnis(payload);
    assert.equal(JSON.stringify(b.t.daten()), after, "Replaying an unchanged additive file import must not duplicate its records");
    b.t.speichereJetzt();
    for (let index = 0; index < 3; index++) { b.ack(); await tick(); }
    const stored = JSON.parse(b.saves().at(-1).text);
    assert.equal(stored.termine.length, 1); assert.equal(stored.jahrestage.length, 2); assert.equal(stored.notizen.length, 1);
  });

  await test("silent note import reports omissions and honors an explicit destination notebook", async b => {
    const first = b.t.daten().notizbuecher[0];
    b.t.daten().notizbuecher.push({ ...plain(first), id: "owned-import-destination", name: "Owned import destination" });
    b.t.zustand().notizen.notizbuchId = first.id;
    const toast = b.w.document.querySelector("#zettel").textContent;
    const result = b.t.mergeNotizen([null, {}, { titel: "Owned oversized import", text: "Owned oversized", html: "<span>x</span>".repeat(10001) },
      { titel: "Owned silent import", text: "Owned imported content", html: "<p>Owned imported content</p>" }], true, "owned-import-destination");
    assert.deepEqual(plain(result), { neu: 1, doppelt: 0, uebersprungen: 3 });
    assert.equal(b.w.document.querySelector("#zettel").textContent, toast);
    assert.equal(b.t.zustand().notizen.notizbuchId, first.id);
    assert.equal(b.t.daten().notizen.find(note => note.titel === "Owned silent import").notizbuchId, "owned-import-destination");
    assert.ok(!b.t.daten().notizen.some(note => note.titel === "Owned oversized import"));
  });

  await test("health preference controls retain canonical measurements and mirror tab state", async b => {
    const measurements = JSON.stringify(b.t.daten().gesundheit);
    b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-kalender").click();
    const change = async (selector, value) => {
      const field = b.w.document.querySelector(selector); assert.ok(field, selector);
      if (field.type === "checkbox") field.checked = value;
      else { field.value = value; field.dispatchEvent(new b.w.Event("input", { bubbles: true })); }
      field.dispatchEvent(new b.w.Event("change", { bubbles: true })); await tick(); return field;
    };
    await change("#kalender-gesundheit-einheit-gewicht", "lb");
    assert.equal(b.t.daten().einstellungen.kalender.gesundheitEinheiten.gewicht, "lb");
    await change("#kalender-gesundheit-plan-vital", true);
    await change("#kalender-gesundheit-von-vital", "2028-02-29");
    await change("#kalender-gesundheit-intervall-vital", "7");
    assert.equal(b.t.daten().einstellungen.kalender.gesundheitPlanung.vital.zeit, "");
    assert.equal(b.t.daten().einstellungen.kalender.gesundheitPlanung.vital.intervallTage, 7);
    for (const key of ["medikamente", "blutzucker", "verlauf"]) await change("#kalender-gesundheit-" + key, false);
    const lastView = await change("#kalender-gesundheit-vital", false);
    assert.equal(lastView.checked, true); assert.equal(b.t.daten().einstellungen.kalender.gesundheitBereiche.vital, true);
    await change("#kalender-gesundheit", false);
    assert.equal(b.t.daten().einstellungen.kalender.gesundheitAn, false);
    assert.equal(b.t.daten().einstellungen.allgemein.registerkarten.gesundheit, false);
    assert.equal(JSON.stringify(b.t.daten().gesundheit), measurements);
    b.t.speichereJetzt(); const saved = JSON.parse(b.saves().at(-1).text), reloaded = b.t.normalisiere(saved);
    assert.equal(reloaded.einstellungen.kalender.gesundheitPlanung.vital.von, "2028-02-29");
    assert.equal(reloaded.einstellungen.kalender.gesundheitAn, false);
  }, { gesundheit: { vitalwerte: [{ id: "owned-vital-units", datum: "2028-02-29", gewicht: 80 }] },
    einstellungen: { kalender: { gesundheitPlanung: { vital: { an: false, von: "2028-01-01", zeit: "06:30", intervallTage: 3 } } } } });

  await test("calendar display controls retain definitions and cycle opt-ins", async b => {
    const records = JSON.stringify([b.t.daten().termine, b.t.daten().tagmarken, b.t.daten().schichten, b.t.daten().zyklusmarker, b.t.daten().urlaube, b.t.daten().muelltermine]);
    b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-kalender").click();
    for (const selector of ["#kalender-wochennummern", "#kalender-planer-wochennummern", "#kalender-vergangene-termine", "#kalender-vergangene-jahrestage", "#kalender-vergangene-ferien", "#kalender-schichtplaner", "#kalender-zykluskalender", "#kalender-urlaubsplaner", "#kalender-muellkalender"]) {
      const field = b.w.document.querySelector(selector); assert.ok(field, selector); field.checked = true;
      field.dispatchEvent(new b.w.Event("change", { bubbles: true })); await tick();
    }
    const calendar = b.t.daten().einstellungen.kalender;
    assert.equal(calendar.wochenNummern, true); assert.equal(calendar.schichtplanerAn, true); assert.equal(calendar.urlaubsplanerAn, true);
    assert.equal(calendar.zyklusErinnerungen.prognose, false); assert.equal(calendar.zyklusErinnerungen.abweichung, false);
    const cycleInputs = [...b.w.document.querySelectorAll("#kalender-gruppe-zykluskalender input[type=number]")];
    assert.equal(cycleInputs.length, 2); cycleInputs[0].value = "4"; cycleInputs[1].value = "9";
    cycleInputs[0].dispatchEvent(new b.w.Event("change", { bubbles: true })); await tick();
    assert.equal(calendar.zyklusErinnerungen.vorlauf, 4); assert.equal(calendar.zyklusErinnerungen.abweichungTage, 9);
    assert.equal(calendar.zyklusErinnerungen.prognose, false);
    assert.equal(JSON.stringify([b.t.daten().termine, b.t.daten().tagmarken, b.t.daten().schichten, b.t.daten().zyklusmarker, b.t.daten().urlaube, b.t.daten().muelltermine]), records);
    b.t.speichereJetzt(); const saved = b.t.normalisiere(JSON.parse(b.saves().at(-1).text));
    assert.equal(saved.einstellungen.kalender.zyklusErinnerungen.vorlauf, 4); assert.equal(saved.einstellungen.kalender.planerWochenNummern, true);
  });

  await test("display typography and tab controls share durable helpers and real view selection", async b => {
    const records = JSON.stringify([b.t.daten().notizen, b.t.daten().aufgaben, b.t.daten().kontakte, b.t.daten().customOrganizer]);
    b.t.oeffneEinstellungen();
    const change = async (selector, value) => {
      const field = b.w.document.querySelector(selector); assert.ok(field, selector);
      if (field.type === "checkbox") field.checked = value; else field.value = value;
      field.dispatchEvent(new b.w.Event("change", { bubbles: true })); await tick();
    };
    await change("#allgemein-drucken", false); await change("#allgemein-hilfsrahmen", true);
    await change("#allgemein-kalenderauswahl", true); await change("#allgemein-linien", false);
    await change("#allgemein-rad", "up-later"); await change("#allgemein-register-notizen", false);
    await change("#allgemein-register-gesundheit", false); await change("#allgemein-register-custom", true);
    b.input("#allgemein-custom-name", "Owned custom tab"); await tick();
    b.w.document.querySelector("#einst-tab-schrift").click();
    await change("#schrift-art", "handwriting"); await change("#schrift-farbe", "blue");
    await change("#schrift-groesse", "large"); await change("#schrift-pruefung", false);
    assert.equal(b.w.document.body.dataset.hilfsrahmen, "an"); assert.equal(b.w.document.body.dataset.kalenderauswahl, "an");
    assert.equal(b.w.document.body.dataset.schrift, "handwriting"); assert.equal(b.w.document.body.dataset.tinte, "blue");
    assert.equal(b.w.document.body.dataset.groesse, "large"); assert.equal(b.w.document.body.dataset.linien, "aus");
    assert.equal(b.t.daten().einstellungen.kalender.gesundheitAn, false);
    b.w.document.querySelector("#einstellungen-zu").click(); await tick();
    b.w.document.querySelector("#ansicht-umschalter [data-ansicht=month]").click(); await tick();
    assert.equal(b.t.zustand().kalender.ansicht, "month");
    assert.equal(b.w.document.querySelector("#ansicht-umschalter [data-ansicht=month]").getAttribute("aria-pressed"), "true");
    assert.equal(JSON.stringify([b.t.daten().notizen, b.t.daten().aufgaben, b.t.daten().kontakte, b.t.daten().customOrganizer]), records);
    b.t.speichereJetzt(); const reloaded = b.t.normalisiere(JSON.parse(b.saves().at(-1).text));
    assert.equal(reloaded.einstellungen.schrift.art, "handwriting"); assert.equal(reloaded.einstellungen.ansicht, "month");
    assert.equal(reloaded.einstellungen.allgemein.customTab.name, "Owned custom tab"); assert.equal(reloaded.einstellungen.kalender.gesundheitAn, false);
  });

  await test("search ASCII fast path preserves Turkish I and non-ASCII folding", async b => {
    b.t.daten().termine = [{ id: "ascii", titel: "I", datum: "2026-09-08" },
      { id: "unicode", titel: "ÉCOLE", datum: "2026-09-08" }];
    assert.equal(b.t.suchTrefferFuer("kalender", ["i"], 101).length, 1);
    assert.equal(b.t.suchTrefferFuer("kalender", ["école"], 101).length, 1);
    b.w.eval(fs.readFileSync(path.join(web, "i18n/tr.js"), "utf8"));
    b.w.MagnolieI18n.setLocale("tr");
    assert.equal(b.t.suchTrefferFuer("kalender", ["ı"], 101).length, 1);
    assert.equal(b.t.suchTrefferFuer("kalender", ["i"], 101).length, 0);
    assert.equal(b.t.suchTrefferFuer("kalender", ["école"], 101).length, 1);
    b.t.daten().einstellungen.regional.formatLocale = "system";
    const systemI = "I".toLocaleLowerCase(new b.w.Intl.DateTimeFormat().resolvedOptions().locale);
    assert.equal(b.t.suchTrefferFuer("kalender", [systemI], 101).length, 1);
  });

  await test("filtered completed deletion", async b => {
    b.t.zustand().aufgaben.filter.person = "p1"; await b.t.wechsel("aufgaben");
    b.w.document.querySelector(".zwischentitel button").click();
    assert.match(b.w.document.querySelector("#dialog-text").textContent, /1 completed task/);
    b.w.document.querySelector("#dialog-ja").click(); await tick();
    assert.deepEqual(plain(b.t.daten().aufgaben.map(a => a.id)), ["hidden"]);
    assert.deepEqual(plain(b.t.daten().geloescht.aufgaben.map(a => a.uid)), ["visible-uid"]);
  }, { personen: [{ id: "p1", name: "One" }, { id: "p2", name: "Two" }], aufgaben: [
    { id: "visible", uid: "visible-uid", titel: "Visible", erledigt: true, personen: ["p1"], sync: true },
    { id: "hidden", uid: "hidden-uid", titel: "Hidden", erledigt: true, personen: ["p2"], sync: true }] });

  await test("task navigation save and cancel", async b => {
    await b.t.wechsel("aufgaben"); b.input("#aufgabe-titel", "Draft task");
    const cancelled = b.t.wechsel("notizen"); b.answer("Cancel"); await cancelled;
    assert.equal(b.w.document.querySelector("#aufgabe-titel").value, "Draft task");
    const saved = b.t.wechsel("notizen"); b.answer("Save"); await saved;
    assert.equal(b.t.daten().aufgaben[0].titel, "Draft task"); assert.equal(b.t.zustand().sektion, "notizen");
  });

  await test("task filter and cancelled delete retain editor registration", async b => {
    await b.t.wechsel("aufgaben");
    b.w.document.querySelector(".loesch-x").click();
    b.w.document.querySelector("#dialog-nein").click(); await tick();
    b.input("#aufgabe-titel", "Still guarded");
    const filter = b.w.document.querySelector("#filter-person");
    filter.value = "person"; filter.dispatchEvent(new b.w.Event("change"));
    b.answer("Cancel"); await tick();
    assert.equal(filter.value, ""); assert.equal(b.w.document.querySelector("#aufgabe-titel").value, "Still guarded");
    const navigation = b.t.wechsel("notizen"); b.answer("Discard"); await navigation;
    assert.equal(b.t.daten().aufgaben.length, 1);
  }, { personen: [{ id: "person", name: "Person" }], aufgaben: [{ id: "existing", uid: "existing", titel: "Existing" }] });

  await test("native quit preserves modal appointment", async b => {
    b.t.oeffneTerminBlatt(null, "2026-09-10"); b.input("#tb-titel", "Draft appointment");
    b.w.App.vorBeenden(); b.answer("Cancel"); await tick();
    assert.ok(b.messages.some(message => message.cmd === "beenden_abgebrochen"));
    assert.equal(b.w.document.querySelector("#tb-titel").value, "Draft appointment");
    b.w.App.vorBeenden(); b.answer("Save"); await tick();
    assert.equal(b.t.daten().termine[0].titel, "Draft appointment");
    assert.ok(!b.messages.some(message => message.cmd === "beenden_bereit"));
    b.ack(); assert.ok(b.messages.some(message => message.cmd === "beenden_bereit"));
  });

  await test("calendar arrows turn the current spread without taking keys from focused controls", async b => {
    const d = b.w.document, calendar = b.t.zustand().kalender;
    const key = (name, target = d.body, options = {}) => {
      const event = new b.w.KeyboardEvent("keydown", { key: name, bubbles: true, cancelable: true, ...options });
      target.dispatchEvent(event);
      return event.defaultPrevented;
    };
    d.querySelector("#deckel").click();
    const original = JSON.stringify(b.t.daten());
    for (const [view, expected, previous] of [["month", 0, 11], ["week", "2027-01-07", "2026-12-31"], ["day", "2027-01-02", "2026-12-31"]]) {
      await b.t.wechsel("aufgaben");
      Object.assign(calendar, { ansicht: view, jahr: 2026, monat: 11, tag: "2026-12-31", uebersichtAb: "2026-12-31" });
      await b.t.wechsel("kalender");
      assert.equal(key("ArrowRight"), true);
      assert.deepEqual(view === "month" ? [calendar.jahr, calendar.monat] : calendar.tag,
        view === "month" ? [2027, expected] : expected);
      assert.equal(key("ArrowLeft"), true);
      assert.deepEqual(view === "month" ? [calendar.jahr, calendar.monat] : calendar.tag,
        view === "month" ? [2026, previous] : previous);
    }
    assert.equal(key("ArrowRight", d.body, { altKey: true }), false);
    assert.equal(key("ArrowRight", d.body, { shiftKey: true }), false);
    const input = d.createElement("input"); input.value = "Editable text"; d.body.append(input);
    input.focus();
    assert.equal(key("ArrowRight", input), false);
    assert.equal(input.value, "Editable text"); input.remove();
    const text = d.createElement("div"); text.setAttribute("contenteditable", "true"); const inner = d.createElement("span");
    text.append(inner); d.body.append(text);
    assert.equal(key("ArrowRight", inner), false); text.remove();
    b.t.oeffneTerminBlatt(null, "2026-12-31");
    assert.equal(key("ArrowRight"), false);
    assert.equal(calendar.tag, "2026-12-31");
    assert.equal(JSON.stringify(b.t.daten()), original);
    assert.equal(b.saves().length, 0);
  });

  await test("dialogs reserve plain Escape and Tab without swallowing system chords", async b => {
    const { w, t } = b;
    const d = w.document;
    t.oeffneEinstellungen();
    const overlay = d.querySelector("#einstellungen-schleier");
    const dialog = overlay.querySelector('[role="dialog"]');
    const controls = [...dialog.querySelectorAll(
      'button:not([disabled]), input:not([disabled]):not([type=hidden]), select:not([disabled]), ' +
      'textarea:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])'
    )].filter(element => !element.hidden && !element.closest(".verborgen") && element.style.display !== "none");
    const first = controls[0], last = controls.at(-1);
    assert.ok(first && last && first !== last);
    function press(target, key, options = {}) {
      const event = new w.KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...options });
      target.dispatchEvent(event);
      return event.defaultPrevented;
    }

    last.focus();
    assert.equal(d.activeElement, last);
    const modifiedTab = press(last, "Tab", { ctrlKey: true, altKey: true });
    const tabRetainedFocus = d.activeElement === last;
    const modifiedEscape = press(d.activeElement, "Escape", { ctrlKey: true, altKey: true });
    assert.deepEqual({ modifiedTab, tabRetainedFocus, modifiedEscape, visible: !overlay.classList.contains("verborgen") },
      { modifiedTab: false, tabRetainedFocus: true, modifiedEscape: false, visible: true },
      "System-modified keys must pass through without wrapping focus or dismissing the dialog");
    assert.equal(press(last, "Escape", { isComposing: true }), false);
    assert.ok(!overlay.classList.contains("verborgen"), "Escape during composition must not close the dialog");

    assert.equal(press(last, "Tab"), true);
    assert.equal(d.activeElement, first);
    assert.equal(press(first, "Tab", { shiftKey: true }), true);
    assert.equal(d.activeElement, last);
    assert.equal(press(last, "Escape"), true);
    assert.ok(overlay.classList.contains("verborgen"));
  });

  await test("search dialog leaves modified arrows to the system", async b => {
    const { w, t } = b;
    const d = w.document;
    d.querySelector("#deckel").click();
    await t.wechsel("aufgaben");
    d.dispatchEvent(new w.KeyboardEvent("keydown", { key: "f", ctrlKey: true, bubbles: true, cancelable: true }));
    const field = b.input("#globale-suche", "probe");
    b.timers.filter(timer => timer.delay === 150 && !timer.cancelled).at(-1).fn();
    const results = [...d.querySelectorAll("#such-treffer button")];
    assert.equal(results.length, 2);
    function arrow(target, key, options = {}) {
      const event = new w.KeyboardEvent("keydown", { key, bubbles: true, cancelable: true, ...options });
      target.dispatchEvent(event);
      return event.defaultPrevented;
    }

    field.focus();
    const fieldHandled = arrow(field, "ArrowDown", { ctrlKey: true, altKey: true });
    const fieldRetainedFocus = d.activeElement === field;
    results[1].focus();
    const resultHandled = arrow(results[1], "ArrowUp", { ctrlKey: true, altKey: true });
    assert.deepEqual({ fieldHandled, fieldRetainedFocus, resultHandled, resultRetainedFocus: d.activeElement === results[1] },
      { fieldHandled: false, fieldRetainedFocus: true, resultHandled: false, resultRetainedFocus: true },
      "System-modified arrows must neither be handled nor move search focus");
    assert.equal(arrow(results[1], "ArrowUp"), true);
    assert.equal(d.activeElement, results[0]);
    field.focus();
    assert.equal(arrow(field, "ArrowDown"), true);
    assert.ok(results.includes(d.activeElement));
  }, { aufgaben: [{ id: "first", titel: "First probe" }, { id: "second", titel: "Second probe" }] });

  function findWithCtrlF(b, text) {
    const d = b.w.document;
    d.dispatchEvent(new b.w.KeyboardEvent("keydown", { key: "f", ctrlKey: true, bubbles: true, cancelable: true }));
    if (!text) return;
    b.input("#globale-suche", text);
    b.timers.filter(timer => timer.delay === 150 && !timer.cancelled).at(-1).fn();
    return d.querySelector("#such-treffer button");
  }

  for (const [section, selector] of [["aufgaben", "#aufgabe-titel"], ["jahrestage", "#jt-name"]]) {
    await test(`compact Ctrl+F reveals the confirmed ${section} editor`, async b => {
      const d = b.w.document, pages = d.querySelector("#seiten");
      d.querySelector("#deckel").click();
      await b.t.wechsel(section);
      const draft = section === "aufgaben" && b.input(selector, "Keep draft");
      const hit = findWithCtrlF(b, "Needle");
      hit.click();
      if (draft) {
        assert.equal(pages.dataset.buchseite, "links");
        b.answer("Cancel"); await tick();
        assert.equal(pages.dataset.buchseite, "links");
        assert.equal(d.querySelector(selector), draft);
        assert.equal(draft.value, "Keep draft");
        hit.click();
        b.answer("Discard"); await tick();
      }
      assert.equal(pages.dataset.buchseite, "rechts");
      assert.equal(d.querySelector("#seite-rechts").inert, false);
      assert.equal(d.activeElement, d.querySelector(selector));
      assert.equal(d.activeElement.value, "Needle");
      assert.ok(!d.querySelector("#such-schleier, #aenderungen-schleier"));
    }, { einstellungen: { allgemein: { buchansicht: "compact" } },
      aufgaben: [{ id: "task", titel: "Needle" }],
      jahrestage: [{ id: "date", name: "Needle", datum: "2000-02-03", typ: "anniversary" }] });
  }

  await test("compact anniversary selection preserves the form and list position on return", async b => {
    const d = b.w.document, q = selector => d.querySelector(selector);
    q("#deckel").click();
    await b.t.wechsel("jahrestage");
    const list = q("#inhalt-links"), pages = q("#seiten");
    const original = plain(b.t.daten().jahrestage);
    const back = () => {
      q(".buch-seitenwechsel button").click();
      assert.equal(pages.dataset.buchseite, "links");
      assert.equal(list.scrollTop, 145);
    };
    const editor = () => {
      assert.equal(pages.dataset.buchseite, "rechts");
      assert.equal(q("#seite-rechts").inert, false);
      assert.equal(q("#seite-rechts").getAttribute("aria-hidden"), null);
      assert.equal(d.activeElement, q("#jt-name"));
      return q("#jt-name");
    };
    list.scrollTop = 145;
    q('[data-fokus="jahrestag:date"]').click(); await tick();
    assert.equal(editor().value, "Probe");
    const draft = b.input("#jt-name", "Draft");
    b.input("#jt-typ", "Custom type");
    back();
    q("#inhalt-links .jt-datum").click(); await tick();
    assert.equal(editor(), draft);
    assert.equal(draft.value, "Draft");
    assert.equal(q("#jt-typ").value, "Custom type");
    back();
    findWithCtrlF(b, "Probe").click(); await tick();
    assert.equal(editor(), draft);
    assert.equal(draft.value, "Draft");
    back();
    q("#inhalt-links .loesch-x").click();
    assert.equal(pages.dataset.buchseite, "links");
    assert.ok(q("#dialog-schleier:not(.verborgen)"));
    q("#dialog-nein").click(); await tick();
    assert.equal(q("#jt-name"), draft);
    assert.equal(pages.dataset.buchseite, "links");
    [...d.querySelectorAll("#kopf-links button")].find(btn => btn.textContent === "New anniversary").click();
    await tick();
    assert.equal(editor().value, "");
    assert.equal(b.t.zustand().jahrestage.bearbeiteId, null);
    back();
    assert.deepEqual(plain(b.t.daten().jahrestage), original);
  }, { einstellungen: { allgemein: { buchansicht: "compact" } },
    jahrestage: [{ id: "date", name: "Probe", datum: "2000-02-03", typ: "anniversary" }] });

  await test("normal anniversary selection keeps list focus and cancel clears the editor", async b => {
    const d = b.w.document;
    d.querySelector("#deckel").click();
    await b.t.wechsel("jahrestage");
    const row = () => d.querySelector('[data-fokus="jahrestag:date"]');
    row().focus(); row().click(); await tick();
    assert.equal(d.activeElement, row());
    assert.equal(d.querySelector("#seiten").dataset.buchseite, undefined);
    b.input("#jt-name", "Unsaved");
    [...d.querySelectorAll("#inhalt-rechts button")].find(btn => btn.textContent === "Cancel").click();
    assert.equal(d.querySelector("#jt-name").value, "");
    assert.equal(b.t.daten().jahrestage[0].name, "Probe");
  }, { jahrestage: [{ id: "date", name: "Probe", datum: "2000-02-03", typ: "anniversary" }] });

  await test("normal Ctrl+F keeps task list focus", async b => {
    const d = b.w.document;
    d.querySelector("#deckel").click();
    await b.t.wechsel("aufgaben");
    findWithCtrlF(b, "Needle").click();
    assert.equal(d.activeElement.dataset.fokus, "aufgabe:task");
    assert.equal(d.querySelector("#seiten").dataset.buchseite, undefined);
  }, { aufgaben: [{ id: "task", titel: "Needle" }] });

  await test("compact Ctrl+F reaches vital rows on both pages", async b => {
    const d = b.w.document;
    d.querySelector("#deckel").click();
    await b.t.wechsel("gesundheit");
    for (const side of ["rechts", "links"]) {
      const row = d.querySelector(`#seite-${side} .vitalwert-tabelle tbody tr`);
      const pulse = row.querySelectorAll("input")[2].value;
      assert.ok(pulse);
      findWithCtrlF(b, pulse).click();
      assert.equal(d.querySelector("#seiten").dataset.buchseite, side);
      assert.equal(d.activeElement, d.querySelector(`#seite-${side} .vitalwert-tabelle tbody tr input`));
    }
  }, { einstellungen: { allgemein: { buchansicht: "compact" } },
    gesundheit: { vitalwerte: Array.from({ length: 19 }, (_, i) =>
      ({ id: `row${i}`, datum: `2028-03-${String(i + 1).padStart(2, "0")}`, puls: 60 + i })) } });

  for (const [section, selector] of [["adressen", "#kopf-links input[type=search]"], ["notizen", "#notiz-suche"]]) {
    await test(`compact Ctrl+F reveals the ${section} search field`, async b => {
      const d = b.w.document;
      d.querySelector("#deckel").click();
      await b.t.wechsel(section);
      d.querySelector(".buch-seitenwechsel button:last-child").click();
      assert.equal(d.querySelector("#seiten").dataset.buchseite, "rechts");
      findWithCtrlF(b);
      assert.equal(d.querySelector("#seiten").dataset.buchseite, "links");
      assert.equal(d.activeElement, d.querySelector(selector));
    }, { einstellungen: { allgemein: { buchansicht: "compact" } } });
  }

  for (const count of [2, 3, 4]) {
    await test(`compact register labels stay horizontal with ${count} tabs`, async b => {
      const d = b.w.document, book = d.querySelector("#buch");
      const style = d.createElement("style");
      style.textContent = fs.readFileSync(path.join(web, "stil.css"), "utf8");
      d.head.append(style);
      d.querySelector("#deckel").click();
      await b.t.wechsel("aufgaben");
      assert.equal(book.dataset.registerAnzahl, String(count));
      const labels = [...book.querySelectorAll(".registertext")];
      assert.equal(labels.length, count);
      for (const label of labels) assert.equal(b.w.getComputedStyle(label).writingMode, "horizontal-tb");
      book.classList.remove("buch-einseitig");
      for (const label of labels) assert.equal(b.w.getComputedStyle(label).writingMode, "vertical-rl");
    }, { einstellungen: { allgemein: { buchansicht: "compact", registerkarten: {
      aufgaben: true, adressen: count >= 3, notizen: count >= 4, jahrestage: false, planer: false, gesundheit: false
    } }, kalender: { gesundheitAn: false } } });
  }

  await test("book layout is opt-in and page arrows keep calendar and editor keys separate", async b => {
    const { w, t } = b;
    const d = w.document, book = d.querySelector("#buch"), pages = d.querySelector("#seiten");
    const size = (width, height) => {
      w.innerWidth = width; w.innerHeight = height;
      w.dispatchEvent(new w.Event("resize"));
    };
    const arrow = (target, key) => {
      const event = new w.KeyboardEvent("keydown", { key, bubbles: true, cancelable: true });
      target.dispatchEvent(event);
      return event.defaultPrevented;
    };
    d.querySelector("#deckel").click();
    size(720, 1024);
    assert.equal(book.classList.contains("buch-einseitig"), false, "Portrait must not change the default");
    t.oeffneEinstellungen();
    d.querySelector("#einst-tab-allgemein").click();
    const choice = d.querySelector("#allgemein-buchansicht");
    assert.equal(choice.value, "normal");
    choice.value = "auto";
    choice.dispatchEvent(new w.Event("change"));
    d.querySelector("#einstellungen-zu").click();
    assert.equal(book.classList.contains("buch-einseitig"), true);
    const calendar = t.zustand().kalender;
    const day = calendar.tag;
    pages.focus();
    assert.equal(arrow(pages, "ArrowRight"), true);
    assert.equal(pages.dataset.buchseite, "rechts");
    assert.equal(calendar.tag, day, "A book arrow must not also turn the calendar");
    assert.equal(arrow(d.body, "ArrowRight"), true, "Existing calendar navigation remains available");
    size(1200, 780);
    assert.equal(book.classList.contains("buch-einseitig"), false);
    assert.ok(!d.querySelector("#seite-links").hasAttribute("aria-hidden"));
    assert.ok(!d.querySelector("#seite-rechts").hasAttribute("aria-hidden"));
    size(720, 1024);
    await t.wechsel("aufgaben");
    d.querySelector('[data-fokus="aufgabe:first"]').click();
    await tick();
    assert.equal(pages.dataset.buchseite, "rechts");
    const editor = b.input("#aufgabe-titel", "Draft stays in the editor");
    editor.focus();
    const layout = new w.MutationObserver(() => {});
    const pageAttributes = ["role", "tabindex", "aria-label", "aria-hidden", "inert",
      "data-buchseite", "title", "aria-disabled"];
    for (const element of [book, pages, ...d.querySelectorAll(
      "#seite-links, #seite-rechts, .buch-einseitig-register, .buch-seitenwechsel button"
    )]) {
      layout.observe(element, { attributeFilter: pageAttributes });
    }
    for (const width of [721, 748, 764, 790]) size(width, 1024);
    const repeatedLayoutWrites = layout.takeRecords().length;
    layout.disconnect();
    assert.equal(repeatedLayoutWrites, 0, "Resizing without a layout transition must leave page attributes alone");
    size(1200, 780);
    assert.equal(book.classList.contains("buch-einseitig"), false);
    size(720, 1024);
    assert.equal(pages.dataset.buchseite, "rechts");
    assert.equal(d.activeElement, editor);
    assert.equal(editor.value, "Draft stays in the editor");
    assert.equal(arrow(editor, "ArrowLeft"), false);
    d.querySelector(".buch-seitenwechsel button").click();
    d.querySelector('[data-fokus="aufgabe:second"]').click();
    b.answer("Cancel");
    await tick();
    assert.equal(pages.dataset.buchseite, "links");
    assert.equal(d.querySelector("#aufgabe-titel"), editor);
    assert.equal(editor.value, "Draft stays in the editor");
    assert.equal(t.zustand().aufgaben.bearbeiteId, "first");
  }, { aufgaben: [{ id: "first", titel: "First task" }, { id: "second", titel: "Second task" }] });

  await test("new tasks keep both pages available before opt-in and after opting out", async b => {
    const d = b.w.document;
    d.querySelector("#deckel").click();
    await b.t.wechsel("aufgaben");
    const create = () => {
      [...d.querySelectorAll("#kopf-links button")].find(btn => btn.textContent === "New task").click();
      assert.equal(d.querySelector("#seiten").dataset.buchseite, undefined);
      for (const page of d.querySelectorAll("#seiten > .seite")) {
        assert.ok(!page.inert && !page.hasAttribute("aria-hidden"));
      }
    };
    create();
    b.t.oeffneEinstellungen();
    d.querySelector("#einst-tab-allgemein").click();
    const choice = d.querySelector("#allgemein-buchansicht");
    for (const mode of ["compact", "normal"]) {
      choice.value = mode;
      choice.dispatchEvent(new b.w.Event("change"));
      assert.equal(d.querySelector("#buch").classList.contains("buch-einseitig"), mode === "compact");
    }
    d.querySelector("#einstellungen-zu").click();
    create();
  });

  for (const [section, label, selector] of [
    ["aufgaben", "New task", "#aufgabe-titel"],
    ["adressen", "New", "#kontakt-nachname"],
    ["notizen", "New page", "#notiz-titel"]
  ]) {
    await test(`compact creation reveals and focuses the new ${section} editor`, async b => {
      const d = b.w.document, pages = d.querySelector("#seiten");
      const left = d.querySelector("#seite-links"), right = d.querySelector("#seite-rechts");
      const create = () => [...d.querySelectorAll("#kopf-links button")].find(btn => btn.textContent === label).click();
      const overview = () => {
        assert.equal(pages.dataset.buchseite, "links");
        assert.equal(right.inert, true);
        assert.equal(right.getAttribute("aria-hidden"), "true");
      };
      const editor = () => {
        assert.equal(pages.dataset.buchseite, "rechts");
        assert.equal(left.inert, true);
        assert.equal(right.inert, false);
        assert.ok(!right.hasAttribute("aria-hidden"));
        const field = right.querySelector(selector);
        assert.ok(field);
        assert.equal(d.activeElement, field);
        return field;
      };
      d.querySelector("#deckel").click();
      await b.t.wechsel(section);
      overview();
      create();
      if (section === "notizen") {
        const count = b.t.daten().notizen.length;
        const dialog = () => d.querySelector(".notiz-symbol-auswahl").closest(".eingabe-dialog");
        overview();
        dialog().querySelector(".dialog-knoepfe button").click();
        overview();
        assert.equal(b.t.daten().notizen.length, count);
        create();
        dialog().querySelector('input[type="text"]').value = "New heading";
        dialog().querySelector(".dialog-knoepfe .haupt").click();
        await tick();
        assert.equal(editor().value, "New heading");
        assert.equal(b.t.daten().notizen.length, count + 1);
        return;
      }
      await tick();
      const draft = editor();
      b.input(selector, "Keep draft");
      d.querySelector(".buch-seitenwechsel button").click();
      create();
      overview();
      b.answer("Cancel"); await tick();
      overview();
      assert.equal(right.querySelector(selector), draft);
      assert.equal(draft.value, "Keep draft");
      create();
      overview();
      b.answer("Discard"); await tick();
      assert.equal(editor().value, "");
    }, { einstellungen: { allgemein: { buchansicht: "compact" } } });
  }

  for (const [section, label, selector] of [
    ["aufgaben", "Add subtask", "#aufgabe-titel"],
    ["adressen", "Own profile", "#kontakt-nachname"]
  ]) {
    await test(`compact ${label} waits for the draft decision before revealing the editor`, async b => {
      const d = b.w.document, pages = d.querySelector("#seiten");
      const click = name => [...d.querySelectorAll("#seite-links button")]
        .find(btn => btn.textContent === name || btn.getAttribute("aria-label") === name).click();
      d.querySelector("#deckel").click();
      await b.t.wechsel(section);
      click(section === "aufgaben" ? "New task" : "New");
      await tick();
      const draft = b.input(selector, "Synthetic draft");
      d.querySelector(".buch-seitenwechsel button").click();
      click(label);
      assert.equal(pages.dataset.buchseite, "links");
      b.answer("Cancel"); await tick();
      assert.equal(pages.dataset.buchseite, "links");
      assert.equal(d.querySelector(selector), draft);
      assert.equal(draft.value, "Synthetic draft");
      click(label);
      assert.equal(pages.dataset.buchseite, "links");
      b.answer("Discard"); await tick();
      assert.equal(pages.dataset.buchseite, "rechts");
      assert.equal(d.querySelector("#seite-rechts").inert, false);
      assert.equal(d.activeElement, d.querySelector(selector));
      if (section === "aufgaben") assert.equal(d.querySelector("#aufgabe-eltern").value, "parent-uid");
      else assert.ok(d.querySelector(".eigenes-profil #kontakt-nachname"));
    }, { einstellungen: { allgemein: { buchansicht: "compact" } },
      aufgaben: [{ id: "parent", uid: "parent-uid", titel: "Synthetic parent" }] });
  }

  await test("compact saved own profile focuses the card heading", async b => {
    const d = b.w.document;
    d.querySelector("#deckel").click();
    await b.t.wechsel("adressen");
    [...d.querySelectorAll("#kopf-links button")].find(btn => btn.textContent === "Own profile").click();
    await tick();
    assert.equal(d.querySelector("#seiten").dataset.buchseite, "rechts");
    assert.equal(d.activeElement, d.querySelector("#kopf-rechts h2"));
    assert.match(d.querySelector("#inhalt-rechts").textContent, /Synthetic/);
  }, { einstellungen: { allgemein: { buchansicht: "compact" } },
    eigenesProfil: { version: 1, kind: "own_profile", id: "self", data: { nachname: "Synthetic" } } });

  for (const [mode, view] of [["compact", "month"], ["compact", "week"], ["compact", "day"], ["normal", "month"]]) {
    await test(`${mode} colored calendar task opens its editor from ${view}`, async b => {
      const d = b.w.document, state = b.t.zustand();
      d.querySelector("#deckel").click();
      await b.t.wechsel("aufgaben");
      Object.assign(state.kalender, { ansicht: view, jahr: 2026, monat: 11, tag: "2026-12-15" });
      await b.t.wechsel("kalender");
      const pages = d.querySelector("#seiten");
      const link = d.querySelector('#seite-links .mini-farbaufgabe[data-aufgabe-id="colored"]');
      assert.ok(link);
      if (mode === "compact") assert.equal(pages.dataset.buchseite, "links");
      link.focus();
      link.click(); await tick();
      assert.equal(state.sektion, "aufgaben");
      assert.equal(state.aufgaben.bearbeiteId, "colored");
      const editor = d.querySelector("#seite-rechts #aufgabe-titel");
      assert.equal(editor.value, "Colored task");
      assert.ok(!d.querySelector("#aenderungen-schleier"));
      if (mode === "compact") {
        assert.equal(pages.dataset.buchseite, "rechts");
        assert.equal(d.querySelector("#seite-rechts").inert, false);
        assert.equal(d.activeElement, editor);
      } else {
        assert.equal(pages.dataset.buchseite, undefined);
        assert.notEqual(d.activeElement, editor);
      }
    }, { einstellungen: { allgemein: { buchansicht: mode } },
      aufgaben: [{ id: "colored", titel: "Colored task", faellig: "2026-12-15", akzentFarbe: "#123456" }] });
  }

  await test("compact previous note opens the writing sheet from the overview", async b => {
    const d = b.w.document;
    d.querySelector("#deckel").click();
    b.t.zustand().notizen.auswahlId = "second";
    await b.t.wechsel("notizen");
    const back = d.querySelector("#seite-links #ecke-links:not(.verborgen)");
    assert.ok(back);
    back.click(); await tick();
    assert.equal(d.querySelector("#notiz-titel").value, "First");
    assert.equal(d.querySelector("#seiten").dataset.buchseite, "rechts");
    assert.equal(d.activeElement, d.querySelector("#kopf-rechts h2"));
  }, { einstellungen: { allgemein: { buchansicht: "compact" } },
    notizen: [{ id: "first", titel: "First" }, { id: "second", titel: "Second" }] });

  await test("compact new notebook group reveals its first note", async b => {
    const d = b.w.document;
    d.querySelector("#deckel").click();
    await b.t.wechsel("notizen");
    const count = b.t.daten().notizen.length;
    [...d.querySelectorAll("#kopf-links button")].find(btn => btn.textContent === "New group").click();
    b.input("#eingabe-schleier input", "New group name");
    d.querySelector("#eingabe-schleier form").requestSubmit();
    await tick();
    assert.equal(b.t.daten().notizen.length, count + 1);
    assert.equal(d.querySelector("#seiten").dataset.buchseite, "rechts");
    assert.equal(d.activeElement, d.querySelector("#notiz-titel"));
  }, { einstellungen: { allgemein: { buchansicht: "compact" } } });

  await test("a focused calendar day retains arrow-key day navigation", async b => {
    const d = b.w.document, calendar = b.t.zustand().kalender;
    d.querySelector("#deckel").click();
    await b.t.wechsel("aufgaben");
    assert.equal(d.body.dispatchEvent(new b.w.KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true, cancelable: true })), true);
    Object.assign(calendar, { ansicht: "month", jahr: 2026, monat: 11, tag: "2026-12-15", uebersichtAb: "2026-12-15" });
    await b.t.wechsel("kalender");
    const day = d.querySelector('[data-fokus="kalender-tag:2026-12-15"]');
    day.focus();
    const event = new b.w.KeyboardEvent("keydown", { key: "ArrowRight", bubbles: true, cancelable: true });
    day.dispatchEvent(event);
    assert.equal(event.defaultPrevented, true);
    assert.equal(d.activeElement.getAttribute("data-fokus"), "kalender-tag:2026-12-16");
    assert.equal(calendar.tag, "2026-12-15");
    assert.equal(calendar.monat, 11);
  });

  await test("grid time is initialized before the dirty snapshot and time-wheel baseline", async b => {
    await b.t.wechsel("aufgaben");
    b.t.zustand().kalender.ansicht = "day";
    await b.t.wechsel("kalender");
    const hour = () => b.w.document.querySelector('#inhalt-links .stunden-reihe[data-stunde="9"] .stunden-feld');
    assert.ok(hour()); hour().click();
    assert.equal(b.w.document.querySelector("#tb-zeit").value, "09:00");
    const cancel = () => [...b.w.document.querySelectorAll("#termin-schleier button")].find(button => button.textContent === "Cancel").click();
    cancel();
    assert.ok(!b.w.document.querySelector("#termin-schleier"));
    assert.ok(!b.w.document.querySelector("#aenderungen-schleier"));
    hour().click();
    const time = b.input("#tb-zeit", "10:00"); time.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    assert.equal(b.w.document.querySelector("#tb-endzeit").value, "11:00");
    cancel(); assert.ok(b.w.document.querySelector("#aenderungen-schleier"));
    b.answer("Discard"); await tick();
    assert.equal(b.t.daten().termine.length, 0);
  });

  await test("late calendar worker does not rebuild contact", async b => {
    let worker, frame, terminations = 0;
    b.w.Worker = class {
      constructor() { worker = this; }
      postMessage(job) { this.job = job; }
      terminate() { terminations++; }
    };
    b.w.URL.createObjectURL = () => "blob:regression"; b.w.URL.revokeObjectURL = () => {};
    b.w.requestAnimationFrame = fn => { frame = fn; return 1; };
    b.t.icsRuntime("expand", { icsRoundtrip: ["DTSTART:20260908T120000Z", "RRULE:FREQ=DAILY"] }, [0, 1]);
    await b.t.wechsel("adressen");
    [...b.w.document.querySelectorAll("#kopf-links button")].find(button => button.textContent === "New").click();
    const field = b.input("#kontakt-nachname", "Keep draft"); field.focus();
    const identity = b.w.MagnolieTime.identity.payloadSHA256;
    assert.equal(worker.job.timeZoneIdentity, identity);
    const before = JSON.stringify(b.t.daten());
    worker.onmessage({ data: { key: worker.job.key, timeZoneIdentity: identity, result: [] } }); frame();
    assert.equal(terminations, 0);
    assert.equal(b.t.icsRuntime.state.jobs.get(worker.job.key).status, "ready");
    assert.equal(field.isConnected, true); assert.equal(field.value, "Keep draft");
    assert.equal(b.w.document.activeElement, field);
    // A separate malformed response must still fail closed without losing the
    // contact draft; supplying a no-op terminate alone would hide this branch.
    b.t.icsRuntime("expand", { uid: "synthetic-wrong-provider", icsRoundtrip: ["DTSTART:20260908T120000Z", "RRULE:FREQ=DAILY"] }, [0, 1]);
    const key = worker.job.key;
    worker.onmessage({ data: { key, timeZoneIdentity: "0".repeat(64), result: [] } }); frame();
    assert.equal(terminations, 1);
    assert.equal(b.t.icsRuntime.state.worker, null);
    assert.equal(b.t.icsRuntime.state.jobs.get(key).error, "timezone-provider-identity");
    assert.equal(JSON.stringify(b.t.daten()), before);
    assert.equal(field.isConnected, true); assert.equal(field.value, "Keep draft");
    assert.equal(b.w.document.activeElement, field);
  });

  await test("custom text recycle bin survives reload with links", async b => {
    const d = b.t.daten(); d.einstellungen.allgemein.customTab.enabled = true;
    d.customOrganizer = { version: 3, modules: [
      { id: "text", type: "notes", page: "left", order: 0, items: [{ id: "stable", title: "Text", text: "Keep", html: "<b>Keep</b>" }] },
      { id: "tasks", type: "tasks", page: "right", order: 0, items: [{ id: "task", title: "Task", textItemId: "stable" }] }] };
    await b.t.wechsel("custom"); b.w.document.querySelector(".custom-modul-notes .rot").click();
    assert.equal(d.customOrganizer.modules[0].items.length, 1);
    b.w.document.querySelector("#dialog-ja").click(); await tick();
    assert.equal(d.customOrganizer.modules[0].items.length, 0);
    assert.equal(d.customOrganizer.modules[1].items[0].textItemId, "");
    b.w.App.init({ daten: plain(d), neu: false });
    assert.equal(b.t.daten().papierkorb.length, 1);
    assert.equal(b.t.ausDemPapierkorb(b.t.daten().papierkorb[0]), true);
    const modules = b.t.daten().customOrganizer.modules;
    assert.equal(modules.find(m => m.type === "notes").items[0].html, "<b>Keep</b>");
    assert.equal(modules.find(m => m.type === "tasks").items[0].textItemId, "stable");
  });

  await test("custom modal participates in native quit guard", async b => {
    b.t.daten().einstellungen.allgemein.customTab.enabled = true;
    b.t.daten().customOrganizer = { version: 3, modules: [{ id: "module", type: "tasks", page: "left", items: [] }] };
    await b.t.wechsel("custom"); b.w.document.querySelector(".custom-modul-kopf-aktionen button").click();
    b.input(".custom-eintrag-formular input[type=text]", "Custom draft");
    b.w.App.vorBeenden(); b.answer("Save"); await tick();
    assert.equal(b.t.daten().customOrganizer.modules[0].items[0].title, "Custom draft");
    b.ack(); assert.ok(b.messages.some(m => m.cmd === "beenden_bereit"));
  });

  await test("note snapshot survives asynchronous sync handoff", async b => {
    await b.t.wechsel("notizen");
    const field = b.w.document.querySelector("#notiz-text");
    field.innerHTML = "Latest pending text"; field.dispatchEvent(new b.w.Event("input", { bubbles: true }));
    b.w.App.syncFertig({ termine: [], aufgaben: [], kontakte: [], jahrestage: [] });
    assert.equal(b.t.daten().notizen[0].text, "Latest pending text");
    await b.t.wechsel("adressen"); b.t.speichereJetzt();
    assert.equal(JSON.parse(b.saves().at(-1).text).notizen[0].text, "Latest pending text");
  }, { notizen: [{ id: "note", titel: "Note", text: "Old", html: "Old" }] });

  await test("successful provider sync cleans existing equal notes without a new note delivery", async b => {
    assert.equal(b.t.daten().notizen.length,2,"opening a profile must not silently rewrite its notes");
    b.w.App.syncFertig({ok:true,termine:[],aufgaben:[],kontakte:[],jahrestage:[]});
    assert.equal(b.t.daten().notizen.length,1,"a completed explicit sync must not leave old equal copies waiting for an unrelated future delivery");
    const note=b.t.daten().notizen[0];
    assert.ok(note.baumFreigabe.partner.includes("peer"));
    assert.equal(note.persoenlichVerknuepft,true,"keep the pre-existing personal side of the merged note");
    b.t.speichereJetzt();
    assert.equal(JSON.parse(b.saves().at(-1).text).notizen.length,1);
  },{notizen:[
    {id:"own-copy",titel:"Same",text:"Same body",html:"",angelegt:"2026-01-01",geaendert:"2026-01-01"},
    {id:"tree-copy",titel:"Same",text:"Same body",html:"<p>Same body</p>",angelegt:"2026-02-01",geaendert:"2026-02-01",baumQuelle:"peer",baumFreigabe:{id:"remote-note",partner:["peer"],anhangPartner:[]}}
  ]});

  await test("failed provider sync leaves existing note copies untouched",async b=>{
    b.w.App.syncFertig({ok:false,fehler:"Fixture failure",termine:[],aufgaben:[],kontakte:[],jahrestage:[]});
    assert.equal(b.t.daten().notizen.length,2);
  },{notizen:[{id:"first",titel:"Same",text:"Body"},{id:"second",titel:"Same",text:"Body"}]});

  await test("restore protection defers note cleanup through the additive sync",async b=>{
    b.w.App.syncFertig({ok:true,syncMetadaten:{...plain(b.t.daten().syncMetadaten),ersteSyncLoeschungsfrei:false},termine:[],aufgaben:[],kontakte:[],jahrestage:[]});
    assert.equal(b.t.daten().notizen.length,2,"the first protected post-restore run must retain the restored copies");
    b.w.App.syncFertig({ok:true,termine:[],aufgaben:[],kontakte:[],jahrestage:[]});
    assert.equal(b.t.daten().notizen.length,1,"a later ordinary successful synchronization may reconcile equal copies");
  },{syncMetadaten:{ersteSyncLoeschungsfrei:true},notizen:[{id:"first",titel:"Same",text:"Body"},{id:"second",titel:"Same",text:"Body"}]});

  await test("two imported profiles retain their own task parents", async b => {
    for (const source of ["profile-a", "profile-b"]) b.t.mergeAufgaben([
      { uid: "parent", titel: "Parent", icsQuelleId: source, geaendert: 1 },
      { uid: "child", elternUid: "parent", titel: "Child", icsQuelleId: source, geaendert: 1 }]);
    b.w.App.init({ daten: plain(b.t.daten()), neu: false });
    b.t.mergeAufgaben([{ uid: "child", elternUid: "parent", titel: "Updated", icsQuelleId: "profile-b", geaendert: 2 }]);
    const tasks = b.t.daten().aufgaben; assert.equal(tasks.length, 4);
    for (const source of ["profile-a", "profile-b"]) {
      const own = tasks.filter(a => a.icsQuelleId === source);
      const parent = own.find(a => a.icsImportUid === "parent"), child = own.find(a => a.icsImportUid === "child");
      assert.equal(child.elternUid, parent.uid);
    }
    assert.equal(tasks.find(a => a.icsQuelleId === "profile-a" && a.icsImportUid === "child").titel, "Child");
  });

  await test("calendar and anniversary metadata roundtrip", async b => {
    const metadata = { icsTimezones: [["BEGIN:VTIMEZONE", "TZID:Private", "END:VTIMEZONE"]],
      icsAnzeigeZeitzone: "Europe/Berlin", icsRangeOverrides: [["RECURRENCE-ID:20260908T120000Z"]],
      icsAusnahmeTermine: [{ datum: "2026-09-08", zeit: "12:00:01" }], icsRoundtrip: ["X-LONG:" + "x".repeat(5000)] };
    b.t.mergeTermine([{ uid: "event", datum: "2026-09-08", titel: "Event", ...metadata }]);
    b.t.mergeJahrestage([{ uid: "anniversary", datum: "2026-09-08", name: "Anniversary", ...metadata }]);
    const normalized = b.t.normalisiere(plain(b.t.daten()));
    for (const field of Object.keys(metadata)) {
      assert.deepEqual(plain(normalized.termine[0][field]), metadata[field], field);
      assert.deepEqual(plain(normalized.jahrestage[0][field]), metadata[field], field);
    }
  });

  const detached = {
    uid: "detached-appointment", icsSerienUid: "series", icsQuelleId: "test-source",
    datum: "2030-05-10", zeit: "12:00", titel: "Moved appointment",
    icsRoundtrip: ["RECURRENCE-ID:20300507T100000Z"]
  };
  await test("stored detached rows keep their local links and opaque fields on Save and reopen", async b => {
    const result = b.t.mergeTermine([
      { ...detached, titel: "Unresolved update", geaendert: 200 },
      { ...detached, uid: "distinct-appointment", icsRoundtrip: ["RECURRENCE-ID:20300508T100000Z"], geaendert: 200 }
    ]);
    assert.deepEqual(plain(result), { neu: 1, doppelt: 1 });
    b.t.speichereJetzt();
    const saved = JSON.parse(b.ack().text);
    const reopened = await boot(web, saved);
    try {
      for (const [id, task, marker] of [["first", "task-first", "original"], ["second", "task-second", "independent"]]) {
        const appointment = reopened.t.daten().termine.find(record => record.id === id);
        assert.ok(appointment, id);
        assert.equal(appointment.titel, detached.titel);
        assert.deepEqual(plain(appointment.aufgaben), [task]);
        assert.deepEqual(plain(appointment.extension), { marker });
        assert.equal(reopened.t.daten().aufgaben.find(record => record.id === task).vonTermin, id);
      }
      assert.equal(reopened.t.daten().termine.length, 3);
      assert.ok(reopened.t.daten().termine.some(record => record.uid === "distinct-appointment"));
    } finally { reopened.close(); }
  }, {
    termine: [
      { ...detached, id: "first", aufgaben: ["task-first"], extension: { marker: "original" } },
      { ...detached, id: "second", aufgaben: ["task-second"], extension: { marker: "independent" } }
    ],
    aufgaben: [
      { id: "task-first", titel: "First task", vonTermin: "first" },
      { id: "task-second", titel: "Second task", vonTermin: "second" }
    ]
  });

  await test("calendar, overview and print show only provably identical detached copies once", async b => {
    const first = { ...detached, id: "first", zeit: "", notiz: "Observance",
      icsRoundtrip: ["RECURRENCE-ID;VALUE=DATE:20300507", "DTSTART;VALUE=DATE:20300510"] };
    const render = (other, expected) => {
      b.w.App.init({ daten: { termine: [first, { ...first, id: "second", ...other }] }, neu: false });
      assert.deepEqual(Array.from(b.t.daten().termine, record => record.id), ["first", "second"]);
      for (const area of ["calendar", "overview", "print"]) {
        assert.deepEqual(Array.from(b.t.termineAm("2030-05-10", true, undefined, area), record => record.id), expected, area);
      }
    };
    render({}, ["first"]);
    for (const difference of [
      { icsRoundtrip: ["RECURRENCE-ID;VALUE=DATE:20300508", "DTSTART;VALUE=DATE:20300510"] },
      { icsQuelleId: "another-source" },
      { icsSerienUid: "another-series" },
      { extension: { marker: "different" } },
      { alarme: [{ id: "local", offsetMinuten: 24, related: "START", aktion: "display", aktiviert: true }] }
    ]) render(difference, ["first", "second"]);
  });

  await test("reimport of a repaired detached occurrence preserves both local task links", async b => {
    const updated = { ...detached, titel: "New calendar title", geaendert: 200 };
    assert.deepEqual(plain(b.t.mergeTermine([updated])), { neu: 1, doppelt: 0 });
    assert.deepEqual(plain(b.t.daten().termine[0].aufgaben), ["task-first", "task-second"]);
    assert.deepEqual(plain(b.t.mergeTermine([updated])), { neu: 0, doppelt: 1 });
    assert.deepEqual(plain(b.t.mergeTermine([{ ...updated, geaendert: 300,
      icsRoundtrip: ["RECURRENCE-ID:20300508T100000Z"] }])), { neu: 0, doppelt: 1 });
    b.t.speichereJetzt();
    const reopened = await boot(web, JSON.parse(b.ack().text));
    try {
      const [appointment] = reopened.t.daten().termine;
      assert.equal(reopened.t.daten().termine.length, 1);
      assert.equal(appointment.id, "survivor");
      assert.equal(appointment.titel, updated.titel);
      assert.equal(appointment.icsRoundtrip[0], detached.icsRoundtrip[0]);
      assert.deepEqual(plain(appointment.aufgaben), ["task-first", "task-second"]);
      assert.equal(appointment.kontaktId, "local-contact");
      assert.deepEqual(plain(appointment.extension), { marker: "keep" });
      assert.deepEqual(Array.from(reopened.t.daten().aufgaben, task => task.vonTermin), ["survivor", "survivor"]);
    } finally { await tick(); reopened.close(); }
  }, {
    termine: [{ ...detached, id: "survivor", geaendert: 100, aufgaben: ["task-first", "task-second"], kontaktId: "local-contact",
      extension: { marker: "keep" } }],
    kontakte: [{ id: "local-contact", vorname: "Synthetic" }],
    aufgaben: [{ id: "task-first", titel: "First task", vonTermin: "survivor" },
      { id: "task-second", titel: "Second task", vonTermin: "survivor" }]
  });

  await test("older imported task parents stay linked on reimport", async b => {
    b.t.mergeAufgaben([{ uid: "child", elternUid: "parent", titel: "Updated", icsQuelleId: "old-profile", geaendert: 20 }]);
    const task = b.t.daten().aufgaben.find(a => a.id === "child");
    assert.equal(task.elternUid, "parent"); assert.equal(task.titel, "Updated");
  }, { aufgaben: [{ id: "parent", uid: "parent", titel: "Parent", icsQuelleId: "old-profile", geaendert: 10 },
    { id: "child", uid: "child", elternUid: "parent", titel: "Child", icsQuelleId: "old-profile", geaendert: 10 }] });

  await test("source-qualified detached task IDs match native identities", async b => {
    const value = "20260909T120000Z";
    const suffix = web === windows ? "#" + value : "-magnolie-instanz-" + (await b.t.personalSyncHash([{}, value])).slice(0, 16);
    for (const source of ["a", "b"]) b.t.mergeAufgaben([
      { uid: "same", titel: "Master", icsQuelleId: source, geaendert: 1 },
      { uid: "same" + suffix, icsSerienUid: "same", titel: "Instance", icsQuelleId: source,
        icsRoundtrip: ["RECURRENCE-ID:" + value], geaendert: 1 }]);
    b.w.App.init({ daten: plain(b.t.daten()), neu: false });
    for (const source of ["a", "b"]) {
      const own = b.t.daten().aufgaben.filter(item => item.icsQuelleId === source);
      const master = own.find(item => item.icsImportUid === "same");
      const instance = own.find(item => item.icsImportUid === "same" + suffix);
      assert.equal(instance.uid, master.uid + suffix); assert.equal(instance.icsSerienUid, "same");
    }
    assert.equal(b.t.daten().aufgaben.length, 4);
  });

  await test("task series migration requires original identity proof", async b => {
    const source = "proof", suffixes = ["#20260911", "-magnolie-instanz-8e04acb78995f24b"];
    b.t.mergeAufgaben([{ uid: "family", titel: "Master", icsQuelleId: source }]);
    const local = b.t.daten().aufgaben[0].uid;
    const tasks = [{ id: "master", uid: local, icsImportUid: "family", icsSerienUid: local, icsQuelleId: source, titel: "Master" }];
    suffixes.forEach((suffix, i) => tasks.push({ id: "instance" + i, uid: local + suffix,
      icsImportUid: "family" + suffix, icsSerienUid: local, icsQuelleId: source, titel: "Instance",
      icsRoundtrip: ["RECURRENCE-ID;VALUE=DATE:20260911"] }));
    tasks.push({ id: "legitimate", uid: "mag-task-legitimate", titel: "Legitimate", icsSerienUid: "mag-task-legitimate" });
    b.w.App.init({ daten: { aufgaben: tasks }, neu: false });
    for (const task of b.t.daten().aufgaben) assert.equal(task.icsSerienUid,
      task.id === "legitimate" ? "mag-task-legitimate" : "family");
    assert.equal(b.t.daten().aufgaben.find(a => a.id === "master").uid, local);
  });

  await test("both native instance spellings merge by external family and recurrence ID", async b => {
    const source = "same-source";
    b.t.mergeAufgaben([{ uid: "family", titel: "Master", icsQuelleId: source },
      { uid: "family-magnolie-instanz-8e04acb78995f24b", icsSerienUid: "family", icsQuelleId: source,
        titel: "Moved", icsRoundtrip: ["RECURRENCE-ID;VALUE=DATE:20260911"] }]);
    const ids = b.t.daten().aufgaben.map(a => a.id);
    b.t.mergeAufgaben([{ uid: "family#20260911", icsSerienUid: "family", icsQuelleId: source,
      titel: "Moved", icsRoundtrip: ["RECURRENCE-ID;VALUE=DATE:20260911"] }]);
    assert.deepEqual(b.t.daten().aufgaben.map(a => a.id), ids);
    assert.equal(b.t.daten().aufgaben[1].icsSerienUid, "family");
  });

  await test("task draft saves into current objects after metadata sync", async b => {
    b.t.zustand().aufgaben.bearbeiteId = "task"; await b.t.wechsel("aufgaben");
    b.input("#aufgabe-titel", "Local draft");
    const tasks = plain(b.t.daten().aufgaben); tasks[0].geaendert = 200;
    b.w.App.syncFertig({ aufgaben: tasks });
    assert.equal(b.w.document.querySelector("#aufgabe-titel").value, "Local draft");
    b.w.document.querySelector("#inhalt-rechts .form-knoepfe button").click();
    assert.equal(b.t.daten().aufgaben[0].titel, "Local draft");
  }, { aufgaben: [{ id: "task", uid: "task", titel: "Original", geaendert: 100 }] });

  await test("contact merge preserves local messenger targets and adds only distinct targets", async b => {
    const contact = b.t.daten().kontakte[0];
    const incoming = { sozialeMedien: [
      { dienst: "whatsapp", wert: "+49 170 1234567" },
      { dienst: "whatsapp", wert: "https://wa.me/491701234567" },
      { dienst: "threema", wert: "https://threema.id/ABC12345" },
      { dienst: "signal", wert: "+49 170 1234567" },
      { dienst: "whatsapp", wert: "+49 171 1234567" },
      { dienst: "whatsapp", wert: "https://wa.me/491711234567" },
      { dienst: "threema", wert: "XYZ98765" },
      { dienst: "telegram", wert: "new_profile" }
    ] };
    const before = plain(contact.sozialeMedien);
    assert.equal(before.length, 2);
    const expected = before.concat([incoming.sozialeMedien[3], incoming.sozialeMedien[4], incoming.sozialeMedien[6], incoming.sozialeMedien[7]]);
    b.t.mergeKontakte([incoming], contact.id);
    assert.deepEqual(plain(contact.sozialeMedien), expected);
    contact.sozialeMedien.push({ dienst: "whatsapp", wert: "+491701234567" });
    b.t.mergeKontakte([incoming], contact.id);
    assert.deepEqual(plain(contact.sozialeMedien), expected, "Already imported duplicate was not removed on recheck");
    const differentAction = { dienst: "whatsapp", wert: "+491701234567", aktionArt: "website", aktionZiel: "https://example.invalid/other" };
    contact.sozialeMedien.push(differentAction);
    b.t.mergeKontakte([incoming], contact.id);
    assert.deepEqual(plain(contact.sozialeMedien), [...expected, differentAction], "A distinct local action was lost");
    b.t.mergeKontakte([incoming], contact.id);
    assert.deepEqual(plain(contact.sozialeMedien), [...expected, differentAction]);
  }, { einstellungen: { regional: { homeCountry: "DE" } }, kontakte: [{ id: "messenger", vorname: "Fixture", sozialeMedien: [
    { dienst: "whatsapp", wert: "0170 / 1234567", aktionArt: "website", aktionZiel: "https://example.invalid/manual" },
    { dienst: "threema", wert: "abc12345" }
  ] }] });

  await test("contact draft saves into current objects after metadata sync", async b => {
    b.t.zustand().adressen.auswahlId = "contact"; b.t.zustand().adressen.modus = "bearbeiten";
    await b.t.wechsel("adressen"); b.input("#kontakt-nachname", "Local draft");
    const contacts = plain(b.t.daten().kontakte); contacts[0].geaendert = 200;
    b.w.App.syncFertig({ kontakte: contacts });
    b.w.document.querySelector(".kontakt-form-knoepfe button").click();
    assert.equal(b.t.daten().kontakte[0].nachname, "Local draft");
  }, { kontakte: [{ id: "contact", uid: "contact", nachname: "Original", geaendert: 100 }] });

  await test("conflicting appointment response cannot silently overwrite either draft", async b => {
    b.t.oeffneTerminBlatt(b.t.daten().termine[0], "2026-09-08"); b.input("#tb-titel", "Local title");
    const appointments = plain(b.t.daten().termine); appointments[0].titel = "Remote title";
    b.w.App.syncFertig({ termine: appointments });
    b.w.document.querySelector("#tb-fertig").click();
    assert.equal(b.t.daten().termine[0].titel, "Remote title");
    assert.equal(b.w.document.querySelector("#tb-titel").value, "Local title");
    assert.match(b.w.document.querySelector("#zettel").textContent, /Conflict/);
  }, { termine: [{ id: "appointment", uid: "appointment", datum: "2026-09-08", titel: "Original" }] });

  await test("title-only appointment editor keeps DTSTART and RRULE", async b => {
    const appointment = b.t.daten().termine[0];
    b.t.oeffneTerminBlatt(appointment, "2026-09-08"); b.input("#tb-titel", "Renamed");
    b.w.document.querySelector("#tb-fertig").click();
    assert.equal(appointment.titel, "Renamed");
    assert.ok(appointment.icsRoundtrip.includes("DTSTART:20260908T120000Z"));
    assert.ok(appointment.icsRoundtrip.includes("RRULE:FREQ=DAILY"));
  }, { termine: [{ id: "appointment", uid: "appointment", datum: "2026-09-08", zeit: "12:00", endZeit: "13:00", titel: "Original",
    wiederholung: { art: "daily", bis: "" }, icsRoundtrip: ["DTSTART:20260908T120000Z", "DTEND:20260908T130000Z", "RRULE:FREQ=DAILY"] }] });

  for (const [art, intervall, ordinal] of [["daily", 3, false], ["weekly", 2, false],
    ["monthly", 2, false], ["yearly", 2, false], ["monthly", 2, true]]) {
    const recurrence = { art, bis: "", intervall,
      ...(ordinal ? { ordinal: 2, wochentag: "MO" } : {}) };
    const rule = `RRULE:FREQ=${art.toUpperCase()};INTERVAL=${intervall}` + (ordinal ? ";BYDAY=2MO" : "");
    await test(`title-only edit preserves ${rule}`, async b => {
      const appointment = b.t.daten().termine[0];
      b.t.oeffneTerminBlatt(appointment, "2026-01-12"); b.input("#tb-titel", "Renamed interval");
      b.w.document.querySelector("#tb-fertig").click();
      assert.equal(appointment.titel, "Renamed interval");
      assert.deepEqual(plain(appointment.wiederholung), recurrence);
      assert.ok(appointment.icsRoundtrip.includes(rule));
    }, { termine: [{ id: "interval", uid: "interval", datum: "2026-01-12", zeit: "", titel: "Original",
      wiederholung: recurrence, icsRoundtrip: ["DTSTART;VALUE=DATE:20260112", rule] }] });
  }

  await test("imported interval can explicitly change to the ordinary daily option", async b => {
    const appointment = b.t.daten().termine[0];
    b.t.oeffneTerminBlatt(appointment, "2026-01-12");
    const frequency = b.w.document.querySelector("#tb-wiederholung");
    assert.equal(frequency.value, "daily-3");
    frequency.value = "daily"; frequency.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    b.w.document.querySelector("#tb-fertig").click();
    assert.deepEqual(plain(appointment.wiederholung), { art: "daily", bis: "" });
    assert.ok(appointment.icsRoundtrip.includes("RRULE:FREQ=DAILY"));
    assert.ok(!appointment.icsRoundtrip.some(line => line.includes("INTERVAL=3")));
  }, { termine: [{ id: "interval", uid: "interval", datum: "2026-01-12", zeit: "", titel: "Original",
    wiederholung: { art: "daily", bis: "", intervall: 3 },
    icsRoundtrip: ["DTSTART;VALUE=DATE:20260112", "RRULE:FREQ=DAILY;INTERVAL=3"] }] });

  await test("start-only recurring task keeps its schedule when its title changes", async b => {
    b.t.zustand().aufgaben.bearbeiteId = "start-only"; await b.t.wechsel("aufgaben");
    b.input("#aufgabe-titel", "Renamed start-only");
    b.w.document.querySelector("#inhalt-rechts .form-knoepfe button").click();
    const task = b.t.daten().aufgaben[0];
    assert.equal(task.titel, "Renamed start-only");
    assert.deepEqual([task.startDatum, task.startZeit, task.faellig, task.faelligZeit],
      ["2026-09-10", "09:00", "", ""]);
    assert.ok(task.icsRoundtrip.includes("DTSTART:20260910T090000Z"));
    assert.ok(task.icsRoundtrip.includes("RRULE:FREQ=DAILY"));
  }, { aufgaben: [{ id: "start-only", uid: "start-only", titel: "Original", startDatum: "2026-09-10",
    startZeit: "09:00", faellig: "", faelligZeit: "",
    icsRoundtrip: ["DTSTART:20260910T090000Z", "RRULE:FREQ=DAILY"] }] });

  await test("overnight task title edit", async b => {
    b.t.zustand().aufgaben.bearbeiteId = "overnight"; await b.t.wechsel("aufgaben");
    assert.match(b.w.document.querySelector("#aufgabe-startdatum").getAttribute("aria-label"), /Date/);
    b.input("#aufgabe-titel", "Updated overnight");
    b.w.document.querySelector("#inhalt-rechts .form-knoepfe button").click();
    const task = b.t.daten().aufgaben[0];
    assert.equal(task.titel, "Updated overnight"); assert.equal(task.startDatum, "2026-09-07");
    assert.equal(task.faellig, "2026-09-08"); assert.equal(task.startZeit, "23:00"); assert.equal(task.faelligZeit, "02:00");
  }, { aufgaben: [{ id: "overnight", uid: "overnight", titel: "Overnight", startDatum: "2026-09-07", faellig: "2026-09-08", startZeit: "23:00", faelligZeit: "02:00" }] });

  await test("recurring checkbox completes only the displayed occurrence", async b => {
    await b.t.wechsel("aufgaben");
    for (let i = 0; i < 1000 && b.w.document.querySelector(".check").disabled; i++) await tick();
    assert.equal(b.w.document.querySelector(".check").disabled, false);
    b.w.document.querySelector(".check").click(); await tick();
    const master = b.t.daten().aufgaben.find(a => a.id === "series");
    assert.equal(master.erledigt, false);
    assert.equal(b.t.daten().aufgaben.filter(a => a.erledigt).length, 1);
    const done = b.t.daten().aufgaben.find(a => a.erledigt);
    const rid = done.icsRoundtrip.find(line => line.startsWith("RECURRENCE-ID"));
    const value = rid.slice(rid.lastIndexOf(":") + 1);
    const suffix = web === windows ? "#" + value : "-magnolie-instanz-" + (await b.t.personalSyncHash([{}, value])).slice(0, 16);
    assert.equal(done.uid, master.uid + suffix, "Native decoder instance identity must roundtrip");
    assert.ok(master.icsRoundtrip.some(line => line.startsWith("EXDATE:")));
    const next = b.t.icsNaechsteAufgabe(master, b.t.isoHeute());
    assert.ok(next && next.icsOccurrence > b.t.daten().aufgaben.find(a => a.erledigt).icsOccurrence);
  }, { aufgaben: [{ id: "series", uid: "series", titel: "Series", startDatum: "2026-01-01", faellig: "2026-01-01", startZeit: "12:00", faelligZeit: "13:00",
    icsRoundtrip: ["BEGIN:VTODO", "UID:series", "DTSTART:20260101T120000Z", "DUE:20260101T130000Z", "RRULE:FREQ=DAILY", "END:VTODO"] }] });

  await test("cached calendar error keeps second print incomplete", async b => {
    const first = b.t.planerMonatsModell(2026, 8), second = b.t.planerMonatsModell(2026, 8);
    assert.equal(first.icsIncomplete, true); assert.equal(second.icsIncomplete, true);
  }, { termine: [{ id: "bad", uid: "bad", datum: "2026-09-08", titel: "Bad zone", icsRoundtrip: ["DTSTART;TZID=Invalid/Zone:20260908T120000", "DURATION:PT1H"] }] });

  await test("all-day instance identity includes native VALUE=DATE parameters", async b => {
    await b.t.wechsel("aufgaben");
    for (let i = 0; i < 1000 && b.w.document.querySelector(".check").disabled; i++) await tick();
    assert.equal(b.w.document.querySelector(".check").disabled, false);
    b.w.document.querySelector(".check").click(); await tick();
    const done = b.t.daten().aufgaben.find(item => item.erledigt);
    const rid = done.icsRoundtrip.find(line => line.startsWith("RECURRENCE-ID;VALUE=DATE:"));
    assert.ok(rid);
    const value = rid.slice(rid.lastIndexOf(":") + 1);
    const suffix = web === windows ? "#" + value : "-magnolie-instanz-" + (await b.t.personalSyncHash([{ VALUE: "DATE" }, value])).slice(0, 16);
    assert.equal(done.uid, "all-day" + suffix);
  }, { aufgaben: [{ id: "all-day", uid: "all-day", titel: "All day", startDatum: "2026-01-01", faellig: "2026-01-02",
    icsRoundtrip: ["DTSTART;VALUE=DATE:20260101", "DUE;VALUE=DATE:20260102", "RRULE:FREQ=DAILY"] }] });

  await test("Personal Sync dirty timestamp preserves DAV baseline despite clock rollback", async b => {
    const old = b.t.daten().aufgaben[0]; b.w.Date.now = () => 100;
    const baseline = plain(old.syncQuellen);
    b.t.personalSyncSetze({ kind: "task", value: { title: "Incoming", note: "", due: "2026-09-09", priority: 2, completed: false, remind: false, modified_ms: 200 } }, "dav", false);
    const task = b.t.daten().aufgaben[0];
    assert.ok(task.geaendert > 10000); assert.deepEqual(plain(task.syncQuellen), baseline);
  }, { aufgaben: [{ id: "dav", uid: "dav", titel: "Original", geaendert: 10000, syncQuellen: { calendar: { id: "href", etag: "baseline" } } }] });

  await test("sync journal ACK requires matching durable save", async b => {
    const transactionId = "a".repeat(64), cmd = web === windows ? "sync_commit" : "sync_bestaetigen";
    b.w.App.syncFertig({ transactionId, termine: [], aufgaben: [], kontakte: [], jahrestage: [] });
    assert.ok(!b.messages.some(message => message.cmd === cmd));
    assert.ok(b.saves().length > 0);
    b.w.App.gespeichert({ id: b.saves().at(-1).id + 20, ok: true });
    assert.ok(!b.messages.some(message => message.cmd === cmd));
    b.ack(false); assert.ok(!b.messages.some(message => message.cmd === cmd));
    b.w.App.syncFertig({ transactionId, termine: [], aufgaben: [], kontakte: [], jahrestage: [] });
    b.ack(); assert.equal(b.messages.filter(message => message.cmd === cmd).length, 1);
  });

  if (fs.existsSync(path.join(web, "phone-media.js"))) await test("Notes live media belongs to Notes and requires one live WLAN peer", async b => {
    b.w.eval(fs.readFileSync(path.join(web, "phone-media.js"), "utf8"));
    const d = b.w.document;
    const peer = { device_id: "notes-peer", fingerprint: "synthetic-pin", display_name: "Test Notes" };
    const report = (peers, extra = {}) => b.w.App.telefonStand({ enabled: true, peers,
      kdeconnect: { paired: 1, available: true, listening: true, device_id: "kde-peer" }, ...extra });
    const webcam = () => d.querySelector("#telefon-webcam");
    const screen = () => d.querySelector("#telefon-bildschirm");
    const wifi = { ...peer, state: "online_wifi", transport: "wifi" };
    report([{ ...peer, state: "offline", transport: "" }]);
    b.t.oeffneEinstellungen(); d.querySelector("#einst-tab-baum").click();
    assert(!webcam() && !screen(), "KDE pairing alone cannot show Notes live media");
    report([wifi]);
    const advanced = d.querySelector(".telefon-karte .telefon-erweitert");
    assert(advanced && !advanced.hidden && !advanced.open);
    assert(advanced.contains(webcam()) && advanced.contains(screen()));
    assert(!d.querySelector(".telefon-kde-karte #telefon-webcam, .telefon-kde-karte #telefon-bildschirm"));
    assert(!b.messages.some(m => /^telefon_(webcam|screen)_/.test(m.cmd)), "Closed section must not request a live operation");
    const oldButton = webcam().querySelector("button:last-child");
    report([{ ...peer, state: "online_bluetooth", transport: "bluetooth" }]);
    assert(!webcam() && !screen());
    oldButton.dispatchEvent(new b.w.Event("click"));
    assert(!b.messages.some(m => /^telefon_(webcam|screen)_/.test(m.cmd)), "Detached tools cannot dispatch");
    report([wifi], { binding_conflict: true }); assert(!webcam() && !screen());
    report([wifi, { ...wifi, device_id: "other" }]); assert(!webcam() && !screen());
    report([wifi]); assert(webcam() && screen());
    report([wifi], { enabled: false }); assert(!webcam() && !screen());
  });

  await test("school holiday display follows region without changing cached rows", async b => {
    await b.t.wechsel("aufgaben");
    const calendar = b.t.zustand().kalender;
    Object.assign(calendar, { jahr: 2026, monat: 11, tag: "2026-12-10", ansicht: "month" });
    await b.t.wechsel("kalender");
    const document = b.w.document;
    const labels = () => [...document.querySelectorAll(".ferien-marke")].map(mark => mark.title).join(" ");
    const before = plain(b.t.daten().feiertage);
    assert.match(labels(), /Saxon break/);
    assert.doesNotMatch(labels(), /Bavarian break|Austrian break/);
    b.t.oeffneEinstellungen(); document.querySelector("#einst-tab-ort").click();
    const region = document.querySelector("#ort-region");
    region.value = "DE-BY"; region.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    assert.match(labels(), /Bavarian break/);
    assert.doesNotMatch(labels(), /Saxon break|Austrian break/);
    const country = document.querySelector("#ort-land");
    country.value = "AT"; country.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    assert.match(labels(), /Austrian break/);
    assert.doesNotMatch(labels(), /Saxon break|Bavarian break/);
    assert.deepEqual(plain(b.t.daten().feiertage), before);
  }, {
    einstellungen: { ort: { land: "DE", region: "DE-SN", ferien: true, feiertage: false } },
    feiertage: [["Saxon break", "DE", "DE-SN"], ["Bavarian break", "DE", "DE-BY"], ["Austrian break", "AT", "AT-9"]]
      .map(([name, country, region]) => ({ id: region, art: "school-holiday", name, country, region, regions: [region],
        von: "2026-12-10", bis: "2026-12-10" }))
  });

  await test("duplicate pending Personal Sync joins save and retries failure", async b => {
    b.w.App.telefonStand({ peers: [{ device_id: "peer", display_name: "Synthetic" }] });
    b.t.daten().personalSync.applied_batches.push("pending-token");
    b.t.speichereJetzt();
    const message = { device_id: "peer", kind: "personal_sync.batch", commit_token: "pending-token", pending_message_id: "message",
      body: { format: 1, run_id: "run", requested_modules: ["tasks"], records: [], reply: true } };
    b.w.App.personalSync(message);
    assert.equal(b.messages.filter(m => m.cmd === "telefon_personal_sync_commit").length, 0);
    b.w.App.gespeichert({ ok: true });
    assert.equal(b.messages.filter(m => m.cmd === "telefon_personal_sync_commit").length, 0);
    b.ack(false);
    assert.equal(b.messages.filter(m => m.cmd === "telefon_personal_sync_commit").length, 0);
    b.w.App.personalSync(message); b.ack();
    assert.equal(b.messages.filter(m => m.cmd === "telefon_personal_sync_commit" && m.erfolgreich).length, 1);
  });

  if (web === windows) await test("connection batch uses isolated candidate and exact SaveACK before reply", async b => {
    const peer = "22222222-2222-4222-8222-222222222222", fingerprint = "ab".repeat(32);
    b.w.App.telefonStand({ enabled: true, peers: [{ device_id: peer, fingerprint, state: "online_wifi", transport: "wifi",
      shared_sync: { supported: true, ready: true, values: { auto_mode: "connection", content_mode: "phone_scope" } } }] });
    const current = b.t.daten();
    const members = { notes: [], tasks: ["connection-task"] };
    const manifest = { format: 10, epoch: "44444444-4444-4444-8444-444444444444", revision: 1,
      scope_hash: await b.t.personalSyncHash(members), members };
    const value = { title: "Connection task", note: "", due: "2026-09-09", priority: 2, completed: false, remind: false,
      lead_days: 0, reminder_minute: 480, uid: "", parent_uid: "", order: 0, created_ms: 1, modified_ms: 2 };
    const record = { kind: "task", id: "connection-task", state: "live", value, hash: await b.t.personalSyncHash(value),
      modified_ms: 2, clock: [{ actor_id: peer, counter: 1 }] };
    const offer = { device_id: peer, content_scope_fingerprint: fingerprint, transport: "wifi", content_scope: manifest,
      expires_ms: Date.now() + 60000, pending_message_id: "batch-message", commit_token: "protected-token",
      body: { format: 3, run_id: "11111111-1111-4111-8111-111111111111", requested_modules: ["tasks"], records: [record] } };
    const protectedSaves = () => b.saves().filter(message => message.personalConnectionLauf);
    const replies = () => b.messages.filter(message => message.cmd === "telefon_personal_connection_reply");
    const waitFor = async condition => {
      const end = Date.now() + 1500;
      while (!condition() && Date.now() < end) await tick();
      assert.ok(condition(), "Protected batch did not reach its next step");
    };
    const acknowledge = (save, ok) => b.w.App.gespeichert({ id: save.id, ok, committed: ok,
      standSha256: require("node:crypto").createHash("sha256").update(save.text).digest("hex") });
    b.t.speichereJetzt();
    acknowledge(b.saves().at(-1), true);
    b.w.App.personalSyncConnectionBatch(offer);
    await waitFor(() => protectedSaves().length === 1);
    const denied = protectedSaves()[0];
    assert.equal(current.aufgaben.length, 0);
    assert.equal(replies().length, 0);
    acknowledge(denied, false);
    await tick();
    assert.equal(current.aufgaben.length, 0);
    assert.equal(replies().length, 0);

    b.w.App.personalSyncConnectionBatch(offer);
    await waitFor(() => protectedSaves().length === 2);
    const save = protectedSaves()[1];
    assert.equal(JSON.parse(save.text).aufgaben[0].titel, "Connection task");
    b.w.App.gespeichert({ id: save.id + 1, ok: true, committed: true, standSha256: "a".repeat(64) });
    assert.equal(replies().length, 0);
    acknowledge(save, true);
    await waitFor(() => replies().length === 1);
    assert.equal(current.aufgaben[0].titel, "Connection task");
    assert.equal(replies()[0].token, offer.commit_token);
    assert.equal(replies()[0].batches[0].records[0].id, "connection-task");
  });

  if (web === windows) await test("scoped original is included in the protected candidate and applied only after its SaveACK", async b => {
    const peer = "22222222-2222-4222-8222-222222222222";
    const fingerprint = "ab".repeat(32);
    b.w.App.telefonStand({ enabled: true, peers: [{ device_id: peer, fingerprint, state: "online_wifi", transport: "wifi",
      shared_sync: { supported: true, ready: true, values: { auto_mode: "connection", content_mode: "phone_scope" } } }] });
    const digest = bytes => require("node:crypto").createHash("sha256").update(bytes).digest("hex");
    const bytes = Buffer.from("%PDF-1.4\nMagnolie attachment fixture\n%%EOF\n");
    const hash = digest(bytes);
    const original = "data:application/pdf;base64," + bytes.toString("base64");
    const id = "original-note";
    const members = { notes: [id], tasks: [] };
    const manifest = { format: 10, epoch: "44444444-4444-4444-8444-444444444444", revision: 1,
      scope_hash: await b.t.personalSyncHash(members), members };
    const descriptor = { attachment_id: "original-file", name: "Original.pdf", kind: "pdf", mime: "application/pdf", size: bytes.length, sha256: hash };
    const value = { title: "Incoming Original", text: "", html: "", notebook_id: "", symbol: "", created_ms: 1, modified_ms: 2,
      attachments: [descriptor] };
    const record = { kind: "note", id, state: "live", value, hash: await b.t.personalSyncHash(value), modified_ms: 2,
      clock: [{ actor_id: peer, counter: 1 }] };
    const offer = { device_id: peer, content_scope_fingerprint: fingerprint, transport: "wifi", content_scope: manifest,
      expires_ms: Date.now() + 60000, pending_message_id: "original-message", commit_token: "original-token",
      body: { format: 3, run_id: "11111111-1111-4111-8111-111111111111", requested_modules: ["notes"], records: [record],
        attachment_data: { [hash]: original } } };
    const acknowledge = save => b.w.App.gespeichert({ id: save.id, ok: true, committed: true, standSha256: digest(save.text) });
    b.t.speichereJetzt();
    acknowledge(b.saves().at(-1));
    b.w.App.personalSyncConnectionBatch(offer);
    const protectedSave = () => b.saves().find(save => save.personalConnectionLauf);
    const deadline = Date.now() + 1500;
    while (!protectedSave() && Date.now() < deadline) await tick();
    const save = protectedSave();
    assert.ok(save, "The original did not reach the protected writer");
    assert.deepEqual(JSON.parse(save.text).notizen[0].anhaenge, [{ id: "original-file", name: "Original.pdf", art: "pdf", daten: original }]);
    assert.equal(b.t.daten().notizen.length, 0);
    acknowledge(save);
    assert.equal(b.t.daten().notizen[0].anhaenge[0].daten, original);
    await tick();
    const reply = b.messages.find(message => message.cmd === "telefon_personal_connection_reply");
    assert.equal(reply.token, "original-token");
    assert.deepEqual(plain(reply.batches[0].records[0].value.attachments), [descriptor]);
    assert(!JSON.stringify(reply).includes(original), "Reply bytes must be obtained from the native saved book");
  });

  if (web === windows) await test("elected connection start waits for its scoped plan and confirmed book", async b => {
    const peer = "22222222-2222-4222-8222-222222222222", fingerprint = "ab".repeat(32);
    const report = ready => b.w.App.telefonStand({ enabled: true, peers: [{ device_id: peer, fingerprint,
      state: "online_bluetooth", transport: "bluetooth", personal_connection_start_ready: ready,
      shared_sync: { supported: true, ready: true, values: { auto_mode: "connection", content_mode: "phone_scope" } } }] });
    const prepares = () => b.messages.filter(m => m.cmd === "telefon_personal_connection_prepare");
    const launches = () => b.messages.filter(m => m.cmd === "telefon_personal_connection_start");
    const members = { notes: ["only-scope"], tasks: [] };
    const plan = { token: "one-use", run_id: "11111111-1111-4111-8111-111111111111", format: 3, transport: "bluetooth",
      scope: { format: 10, epoch: "44444444-4444-4444-8444-444444444444", revision: 1, scope_hash: await b.t.personalSyncHash(members), members } };
    const initial = b.saves().length;
    report(false);
    assert.equal(prepares().length, 0);
    report(true); report(true);
    assert.equal(prepares().length, 1);
    assert.equal(prepares()[0].fingerprint, fingerprint);
    b.w.App.personalConnectionStartPlan({ requestId: "other", plan });
    assert.equal(launches().length, 0);
    b.w.App.personalConnectionStartPlan({ requestId: prepares()[0].requestId, plan });
    const deadline = Date.now() + 1500;
    while (b.saves().length === initial && Date.now() < deadline) await tick();
    const save = b.saves().at(-1);
    assert.ok(b.saves().length > initial && save.cmd === "speichern");
    const sha = require("node:crypto").createHash("sha256").update(save.text).digest("hex");
    b.w.App.gespeichert({ id: save.id + 1, ok: true, committed: true, standSha256: sha });
    assert.equal(launches().length, 0);
    b.w.App.gespeichert({ id: save.id, ok: true, committed: true, standSha256: sha });
    await tick();
    assert.equal(launches().length, 1);
    const start = launches()[0];
    assert.equal(start.sha256, sha);
    assert.equal(start.request.trigger, "auto_connection");
    assert.equal(start.request.run_id, plan.run_id);
    assert.equal(start.token, plan.token);
    const rows = plain(start.batches.flatMap(batch => batch.records));
    const note = rows.find(record => record.kind === "note");
    assert.equal(note.id, "only-scope");
    assert.deepEqual(rows.map(record => record.id), [note.id, note.value.notebook_id]);
    assert(!Object.hasOwn(start, "sources"));
    assert(!b.messages.some(message => message.cmd === "personal_sync_lauf_senden"), "The normal legacy queue received the elected start");
  }, { notizen: [{ id: "only-scope", titel: "Selected" }, { id: "other-note", titel: "Unselected" }] });

  // Ordinary format-3 batches, without a scope, connection election or actor.
  for (const scenario of ["first import", "existing", "dominant", "concurrent lower", "concurrent higher", "empty", "older"]) {
    const concurrent = scenario.startsWith("concurrent");
    const reject = scenario === "dominant" || concurrent;
    for (const reply of reject || scenario === "existing" ? [true, false] : [true]) {
      await test(`Personal Sync task absence: ${scenario}, ${reply ? "reply" : "request"}`, async b => {
        const peer = "22222222-2222-4222-8222-222222222222", id = "target", key = "task\0target";
        const { App } = b.w, book = b.t.daten(), sync = book.personalSync;
        App.telefonStand({ enabled: true, peers: [{ device_id: peer, display_name: "Synthetic",
          state: "online_wifi", transport: "wifi", shared_sync: { values: { skip_deletions: false } } }] });
        const snapshot = async () => plain(await b.t.personalSyncSnapshot(["tasks"], 3, peer));
        const [other, original] = await snapshot();
        assert.equal(other.id, "earlier");
        assert.notEqual(sync.actor_id, peer);
        const remote = async (base, title, counter) => {
          const modified_ms = base.modified_ms + 1, value = { ...base.value, title, modified_ms };
          const clock = [...base.clock, { actor_id: peer, counter }].sort((a, b) => a.actor_id < b.actor_id ? -1 : 1);
          return { ...base, clock, value, modified_ms, hash: await b.t.personalSyncHash(value) };
        };
        const records = [];
        // The same valid prefix must succeed when the target still exists.
        if (!reply) records.push(await remote(other, "Earlier edit", 1));
        if (scenario === "first import") {
          assert.equal(original, undefined);
          assert.equal(sync.entities[key], undefined);
          records.push(await remote({ ...other, id, clock: [], value: { ...other.value, uid: "target-uid" } }, "New task", 1));
        } else {
          assert.equal(original.id, id);
          let incoming = original;
          if (scenario === "older" || concurrent) {
            // Two real projections give us a strict ancestor and both possible hash orders.
            const previous = plain(sync.entities[key]);
            book.aufgaben.find(task => task.id === id).titel = "Revised locally";
            const current = (await snapshot()).find(record => record.id === id);
            assert.notEqual(original.hash, current.hash);
            assert.equal(current.clock[0].actor_id, original.clock[0].actor_id);
            assert.ok(current.clock[0].counter > original.clock[0].counter);
            if (concurrent) {
              if ((original.hash < current.hash) !== (scenario === "concurrent lower")) {
                sync.entities[key] = previous;
                incoming = current;
              }
              // Independent peer edit: neither clock contains the other actor.
              incoming = { ...incoming, clock: [{ actor_id: peer, counter: records.length + 1 }] };
            }
          } else if (scenario !== "empty") {
            incoming = await remote(original, "Remote edit", records.length + 1);
          }
          if (scenario !== "empty") records.push(incoming);
          if (scenario !== "existing") book.aufgaben = book.aufgaben.filter(task => task.id !== id);
          const meta = sync.entities[key];
          assert.equal(meta.state, "live");
          assert.equal(meta.peer_device_id, peer);
          assert.equal(meta.acknowledged_by_peer, false);
          assert.ok(!meta.proposal_id);
          if (scenario !== "empty") assert.notEqual(meta.hash, incoming.hash);
        }
        assert.equal(book.aufgaben.some(task => task.id === id), scenario === "existing");
        b.t.speichereJetzt();
        const before = JSON.parse(b.ack().text), offset = b.messages.length;
        const token = webcrypto.randomUUID(), messageId = webcrypto.randomUUID();
        const messages = () => b.messages.slice(offset);
        const commits = () => messages().filter(m => (m.cmd === "telefon_personal_sync_commit" && m.erfolgreich) ||
          (m.cmd === "personal_sync_lauf_senden" && m.commit));
        const refused = () => messages().some(m => m.cmd === "telefon_personal_sync_commit" &&
          m.token === token && m.messageId === messageId && m.erfolgreich === false);
        let failed = false;
        const reportError = App.personalSyncFehler;
        App.personalSyncFehler = error => { failed = true; reportError.call(App, error); };
        App.personalSync({ device_id: peer, transport: "wifi", kind: "personal_sync.batch",
          commit_token: token, pending_message_id: messageId, body: { format: 3, trigger: "manual",
            run_id: webcrypto.randomUUID(), batch_id: webcrypto.randomUUID(), requested_modules: ["tasks"],
            sequence: 0, last: true, reply, records, records_hash: await b.t.personalSyncHash(records), attachment_data: {} } });

        // Flush actual writer requests, even for an erroneous acceptance. Silence is not a rejection.
        const writes = () => messages().filter(m => m.cmd === "speichern");
        let acknowledged = 0;
        const deadline = Date.now() + 1500;
        while (Date.now() < deadline) {
          await tick();
          if (writes().length > acknowledged) {
            assert.equal(writes().length, acknowledged + 1);
            assert.equal(commits().length, 0, "Commit before SaveACK");
            b.ack(); acknowledged++;
          } else if (failed || refused() || commits().length) break;
        }
        const saved = writes().map(m => JSON.parse(m.text));
        assert.equal(saved.length, acknowledged);
        assert.ok(!messages().some(m => m.art === "personal_sync.deletion_proposals"));
        const sent = commits();
        if (reject) {
          assert.equal(sent.length, 0, "Rejected batch committed");
          assert.ok(failed || refused(), "No observed rejection");
        } else {
          assert.ok(!failed && !refused());
          assert.equal(saved.length, 1);
          assert.equal(sent.length, 1);
          assert.equal(sent[0].cmd, reply ? "telefon_personal_sync_commit" : "personal_sync_lauf_senden");
          assert.equal(sent[0].kennung, peer);
          assert.equal((sent[0].commit || sent[0]).token, token);
          assert.equal((sent[0].commit || sent[0]).messageId, messageId);
        }
        for (const state of [...saved, plain(b.t.daten())]) {
          const ps = state.personalSync;
          assert.equal(ps.applied_batches.includes(token), !reject);
          assert.deepEqual(ps.pending_proposals, before.personalSync.pending_proposals);
          assert.deepEqual(state.papierkorb, before.papierkorb);
          if (reject) {
            assert.deepEqual(state.aufgaben, before.aufgaben);
            assert.deepEqual(ps, before.personalSync);
          } else if (scenario === "empty" || scenario === "older") {
            assert.deepEqual(state.aufgaben, before.aufgaben);
            assert.deepEqual(ps.entities[key], before.personalSync.entities[key]);
          } else {
            assert.equal(state.aufgaben.length, 2);
            for (const record of records) {
              assert.equal(state.aufgaben.find(task => task.id === record.id)?.titel, record.value.title);
              assert.equal(ps.entities["task\0" + record.id].hash, record.hash);
            }
          }
        }
        if (reject || scenario === "empty" || scenario === "older") {
          // An unfounded ACK can turn absence into a deletion on the next projection.
          assert.deepEqual((await snapshot()).map(record => record.id), ["earlier"]);
          assert.deepEqual(plain(b.t.daten().personalSync.entities[key]), before.personalSync.entities[key]);
        }
      }, { aufgaben: [{ id: "earlier", uid: "earlier-uid", titel: "Earlier task" },
        ...(scenario === "first import" ? [] : [{ id: "target", uid: "target-uid", titel: "Original" }])] });
    }
  }

  const taskPeer = "22222222-2222-4222-8222-222222222222";
  function taskStatus(format, allowed = true) {
    const grant = tasks => ({ grants: { personal_tasks_sync: tasks, personal_deletions_sync: true } });
    return { enabled: true, peers: [{ device_id: taskPeer, display_name: "Synthetic", state: "online_wifi",
      transport: "wifi", fingerprint: "ab".repeat(32), contacts_fingerprint: "cd".repeat(32),
      decision_epoch: "ef".repeat(32), own_device: true, remote_own_device: true,
      local_grants: grant(allowed), grants: grant(true), capabilities: { items: {
        personal_tasks_sync: { available: true, versions: [format] },
        personal_deletions_sync: { available: true, versions: [1] } } },
      shared_sync: { supported: true, initialized: true, ready: true,
        values: { auto_mode: "manual", content_mode: "two_way", skip_deletions: false } } }] };
  }

  async function taskBatch(b, format, records, reply = false) {
    const body = { format, run_id: webcrypto.randomUUID(), batch_id: webcrypto.randomUUID(), trigger: "manual",
      requested_modules: ["tasks"], sequence: 0, last: true, reply, records };
    if (format >= 2) body.records_hash = await b.t.personalSyncHash(records);
    return { device_id: taskPeer, kind: "personal_sync.batch", transport: "wifi", body,
      pending_message_id: webcrypto.randomUUID(), commit_token: webcrypto.randomUUID() };
  }

  // Observe the real UI callback and writer. Neither a timeout nor a missing SaveACK proves rejection.
  async function deliverTasks(b, batch, accept, during = null) {
    const { App } = b.w, report = App.personalSyncFehler, start = b.messages.length;
    const messages = () => b.messages.slice(start);
    const outgoing = () => messages().filter(m => ["personal_sync_senden", "personal_sync_lauf_senden",
      "telefon_personal_sync_commit"].includes(m.cmd));
    const writes = () => messages().filter(m => m.cmd === "speichern");
    let failed = false;
    App.personalSyncFehler = error => { failed = true; report.call(App, error); };
    try {
      App.personalSync(batch);
      if (during) await during(() => {
        assert.ok(!failed);
        assert.equal(writes().length, 0);
        assert.deepEqual(outgoing(), []);
      });
      const deadline = Date.now() + 1500;
      while (!failed && !writes().length && !outgoing().length && Date.now() < deadline) await tick();
      if (writes().length) {
        await tick();
        assert.deepEqual(outgoing(), [], "Sent before SaveACK");
        assert.equal(writes().length, 1);
        b.ack();
      }
      await tick();
      const sent = outgoing(), commits = sent.filter(m => m.cmd === "telefon_personal_sync_commit");
      for (const m of commits) {
        assert.equal(m.kennung, taskPeer);
        assert.equal(m.token, batch.commit_token);
        assert.equal(m.messageId, batch.pending_message_id);
      }
      if (!accept) {
        assert.ok(failed || commits.length, "Missing rejection");
        assert.ok(sent.every(m => m.cmd === "telefon_personal_sync_commit" && m.erfolgreich === false));
        return { writes: writes().map(m => JSON.parse(m.text)), sent };
      }
      assert.ok(!failed);
      assert.equal(writes().length, 1);
      const saved = JSON.parse(writes()[0].text);
      assert.ok(saved.personalSync.applied_batches.includes(batch.commit_token));
      if (batch.body.format === 1) {
        assert.deepEqual(commits.map(m => m.erfolgreich), [true]);
        assert.ok(!sent.some(m => m.cmd === "personal_sync_lauf_senden"));
      } else {
        assert.equal(sent.length, 1);
        assert.equal(sent[0].cmd, "personal_sync_lauf_senden");
        assert.equal(sent[0].kennung, taskPeer);
        assert.deepEqual(sent[0].commit, { token: batch.commit_token, messageId: batch.pending_message_id });
      }
      return { saved, sent };
    } finally { App.personalSyncFehler = report; }
  }

  for (const change of ["unchanged", "task removed", "metadata changed", "grant revoked", "foreign ID"]) {
    let expectedDigest, paused = false, release;
    const resume = new Promise(resolve => { release = resolve; });
    const subtle = { async digest(algorithm, bytes) {
      if (!paused && expectedDigest && Buffer.from(bytes).equals(expectedDigest)) {
        paused = true;
        await resume;
      }
      return webcrypto.subtle.digest(algorithm, bytes);
    } };
    await test(`Personal Sync task request: ${change}`, async b => {
      const { App } = b.w, book = b.t.daten(), collision = change === "foreign ID";
      App.telefonStand(taskStatus(3));
      if (collision) book.aufgaben.push({ ...book.aufgaben[0], id: "taken", uid: "outside-uid",
        titel: "Outside personal sync", fremdId: "synthetic-foreign" });
      const projection = plain(await b.t.personalSyncSnapshot(["notes", "tasks"], 3, taskPeer));
      const tasks = projection.filter(r => r.kind === "task");
      assert.deepEqual(tasks.map(r => r.id), ["local"]);
      const [local] = tasks, noteKey = "note\0untouched";
      assert.equal(book.personalSync.entities[noteKey].acknowledged_by_peer, false);
      assert.equal(book.personalSync.entities["task\0taken"], undefined);
      const incoming = async (id, counter) => {
        const value = { ...local.value, title: "Incoming " + id, uid: id + "-uid" };
        return { ...local, id, value, hash: await b.t.personalSyncHash(value), clock: [{ actor_id: taskPeer, counter }] };
      };
      const records = [await incoming("added", 1)];
      if (collision) records.push(await incoming("taken", 2));
      const batch = await taskBatch(b, 3, records);
      b.t.speichereJetzt();
      const before = JSON.parse(b.ack().text);
      const state = data => plain([data.aufgaben, data.personalSync, data.papierkorb]);
      let expected = state(before);
      // Only the reply aggregate contains both the new record and the local task.
      const reply = [records[0], local];
      if (!collision) expectedDigest = Buffer.from(b.t.personalSyncKanonisch(reply));
      const during = async check => {
        const deadline = Date.now() + 1500;
        try {
          while (!paused && Date.now() < deadline) await tick();
          assert.ok(paused, "Reply digest was never reached");
          check();
          assert.deepEqual(state(b.t.daten()), expected, "Partial publication before reply digest");
          const current = b.t.daten();
          if (change === "task removed") assert.equal(current.aufgaben.splice(0, 1)[0].id, "local");
          if (change === "metadata changed") {
            const meta = current.personalSync.entities["task\0local"];
            assert.equal(meta.acknowledged_by_peer, false);
            meta.acknowledged_by_peer = true;
          }
          if (change === "grant revoked") App.telefonStand(taskStatus(3, false));
          expected = state(b.t.daten());
          check();
        } finally { release(); }
      };
      const accept = change === "unchanged";
      const result = await deliverTasks(b, batch, accept, collision ? null : during);
      if (accept) {
        assert.deepEqual(result.sent[0].batches.flatMap(part => part.records), reply);
        for (const data of [result.saved, b.t.daten()]) {
          assert.equal(data.aufgaben.find(t => t.id === "added")?.titel, "Incoming added");
          assert.deepEqual(plain(data.personalSync.entities[noteKey]), before.personalSync.entities[noteKey]);
        }
      } else {
        for (const data of [...result.writes, b.t.daten()]) assert.deepEqual(state(data), expected);
      }
    }, { aufgaben: [{ id: "local", uid: "local-uid", titel: "Local task" }],
      notizen: [{ id: "untouched", titel: "Outside this request" }] }, true, { subtle });
  }

  for (const scenario of ["pending before request", "created in request snapshot", "newer peer edit"]) {
    const pending = scenario === "pending before request";
    await test(`Personal Sync v1 task deletion ${scenario}`, async b => {
      const key = "task\0removed", snapshot = async () => plain(await b.t.personalSyncSnapshot(["tasks"], 1, taskPeer));
      b.w.App.telefonStand(taskStatus(1));
      const [old] = await snapshot();
      b.t.daten().aufgaben[0].titel = "Last shared version";
      const [latest] = await snapshot();
      assert.notEqual(old.hash, latest.hash);
      assert.equal(old.clock[0].actor_id, latest.clock[0].actor_id);
      assert.ok(old.clock[0].counter < latest.clock[0].counter);
      // Establish the live, peer-acknowledged revision through a previous successful UI batch.
      const initial = await deliverTasks(b, await taskBatch(b, 1, [latest], true), true);
      const live = initial.saved.personalSync.entities[key];
      assert.equal(live.state, "live");
      assert.equal(live.peer_device_id, taskPeer);
      assert.equal(live.acknowledged_by_peer, true);
      assert.equal(live.hash, latest.hash);
      b.t.daten().aufgaben.splice(0, 1);
      if (pending) assert.deepEqual(await snapshot(), []);
      b.t.speichereJetzt();
      const before = JSON.parse(b.ack().text), prior = before.personalSync.entities[key];
      assert.deepEqual(before.aufgaben, []);
      if (pending) {
        assert.equal(prior.state, "deleted");
        assert.equal(prior.status, "local_pending");
        assert.ok(prior.proposal_id);
      } else assert.deepEqual(prior, live);

      let incoming = old;
      if (scenario === "newer peer edit") {
        const modified_ms = latest.modified_ms + 1, value = { ...latest.value, title: "Phone edit", modified_ms };
        const clock = [...latest.clock, { actor_id: taskPeer, counter: 1 }].sort((a, b) => a.actor_id < b.actor_id ? -1 : 1);
        incoming = { ...latest, value, modified_ms, clock, hash: await b.t.personalSyncHash(value) };
        assert.notEqual(incoming.hash, latest.hash);
      }
      const request = await taskBatch(b, 1, [incoming]);
      const { saved, sent } = await deliverTasks(b, request, true);
      const meta = saved.personalSync.entities[key];
      assert.deepEqual(saved.aufgaben, []);
      assert.deepEqual(plain(b.t.daten().aufgaben), []);
      assert.deepEqual(plain(b.t.daten().personalSync.entities[key]), meta);
      if (pending) assert.deepEqual(meta, prior);
      assert.equal(meta.state, "deleted");
      assert.equal(meta.status, "local_pending");
      assert.equal(meta.peer_device_id, taskPeer);
      assert.equal(meta.acknowledged_by_peer, false);
      assert.equal(meta.prior_hash, latest.hash);
      assert.ok(meta.proposal_id && meta.deleted_ms > 0);
      assert.deepEqual(meta.clock, [{ actor_id: live.clock[0].actor_id, counter: live.clock[0].counter + 1 }]);
      const replies = sent.filter(m => m.art === "personal_sync.batch");
      const proposals = sent.filter(m => m.art === "personal_sync.deletion_proposals");
      assert.equal(replies.length, 1);
      assert.equal(proposals.length, 1);
      for (const m of [...replies, ...proposals]) {
        assert.equal(m.cmd, "personal_sync_senden");
        assert.equal(m.kennung, taskPeer);
        assert.equal(m.inhalt.run_id, request.body.run_id);
        assert.equal(m.inhalt.format, 1);
        assert.equal(m.inhalt.last, true);
      }
      assert.equal(replies[0].inhalt.reply, true);
      assert.deepEqual(replies[0].inhalt.records, []);
      assert.deepEqual(proposals[0].inhalt.proposals, [{ kind: "task", id: "removed", parent_id: "",
        proposal_id: meta.proposal_id, prior_hash: latest.hash, clock: meta.clock,
        deleted_ms: meta.deleted_ms, label: "Last shared version" }]);
    }, { aufgaben: [{ id: "removed", titel: "Older version" }] });
  }

  await test("batch hash fault cannot partly update data or clocks", async b => {
    const value = { title: "Valid first record", note: "", due: "2026-09-09", priority: 2, completed: false,
      remind: false, lead_days: 0, reminder_minute: 480, created_ms: 1, modified_ms: 2 };
    const good = { kind: "task", id: "incoming", value, hash: await b.t.personalSyncHash(value),
      modified_ms: 2, clock: [{ actor_id: "00000000-0000-4000-8000-000000000001", counter: 1 }] };
    const before = plain(b.t.daten());
    await assert.rejects(b.t.personalSyncAnwenden([good, { ...good, id: "bad", hash: "0".repeat(64) }], {}, 1, "peer", ["tasks"]));
    assert.deepEqual(plain(b.t.daten().aufgaben), before.aufgaben);
    assert.deepEqual(plain(b.t.daten().personalSync), before.personalSync);
  });

  await test("worker continuation yields beyond sixteen attempts", async b => {
    let source;
    b.w.Blob = class { constructor(parts) { source = parts.join(""); } };
    b.w.URL.createObjectURL = () => "blob:scheduler";
    b.w.URL.revokeObjectURL = () => {};
    b.w.Worker = class { postMessage() {} };
    b.t.icsRuntime("expand", { icsRoundtrip: ["DTSTART:20260908T120000Z"] }, [0, 1]);
    const turns = [], results = [], sandbox = { self: { postMessage: value => results.push(value) }, setTimeout: fn => turns.push(fn), Date, performance };
    vm.createContext(sandbox);
    vm.runInContext(source + '\nlet probes = 0; icsExpansion = () => { if (++probes <= 20) { const error = new Error("continue"); error.retryable = true; error.code = "recurrence-work-limit"; throw error; } return [probes]; };', sandbox);
    const identity = b.w.MagnolieTime.identity.payloadSHA256;
    sandbox.self.onmessage({ data: { key: "job", timeZoneIdentity: identity, zone: "UTC", mode: "expand", item: {}, args: [] } });
    assert.equal(results.length, 0); assert.equal(turns.length, 1);
    let count = 0;
    while (turns.length) { assert.ok(++count < 30); turns.shift()(); }
    assert.equal(count, 20); assert.deepEqual(plain(results), [{ key: "job", timeZoneIdentity: identity, result: [21] }]);
    sandbox.self.onmessage({ data: { key: "wrong-provider", timeZoneIdentity: "0".repeat(64), zone: "UTC", mode: "expand", item: {}, args: [] } });
    assert.deepEqual(plain(results[1]), { key: "wrong-provider", timeZoneIdentity: identity, error: "timezone-provider-identity" });
    assert.equal(turns.length, 0); assert.equal(vm.runInContext("probes", sandbox), 21);
  });

  await test("disabled reminder remains disabled after native response", async b => {
    b.t.oeffneEinstellungen();
    [...b.w.document.querySelectorAll(".einst-reiter-knopf")].find(button => button.textContent === "Notifications").click();
    const toggle = b.w.document.querySelector("#erinnerung-an");
    toggle.checked = false; toggle.dispatchEvent(new b.w.Event("change"));
    b.w.App.erinnerungStand({ ok: true });
    assert.equal(b.t.daten().einstellungen.erinnerung.an, false);
    assert.match(b.w.document.querySelector("#erinnerung-stand").textContent, /not currently reminding/);
  });

  await test("custom bulk removal restores links in either order", async b => {
    b.t.daten().customOrganizer = { version: 3, modules: [
      { id: "note", type: "notes", page: "left", items: [{ id: "text", text: "Keep", html: "Keep" }] },
      { id: "task", type: "tasks", page: "right", items: [{ id: "linked", title: "Linked", textItemId: "text" }] }] };
    const stoff = b.t.druckStoff("custom"); stoff.entfernen(stoff.liste);
    assert.equal(b.t.daten().papierkorb.length, 2);
    b.w.App.init({ daten: plain(b.t.daten()), neu: false });
    const taskTrash = b.t.daten().papierkorb.find(s => s.eintrag.type === "tasks");
    assert.equal(b.t.ausDemPapierkorb(taskTrash), true);
    b.w.App.init({ daten: plain(b.t.daten()), neu: false });
    assert.equal(b.t.ausDemPapierkorb(b.t.daten().papierkorb[0]), true);
    assert.equal(b.t.daten().customOrganizer.modules.find(m => m.type === "tasks").items[0].textItemId, "text");
  });
  console.log(path.relative(path.resolve(__dirname, "../.."), web) + ": " + cases + " desktop state regressions passed");
}

module.exports = { boot, roots };
if (require.main === module) {
  (async () => { for (const root of roots) await run(root); })().catch(error => { console.error(error); process.exitCode = 1; });
}
