"use strict";
const fs = require("node:fs"), path = require("node:path"), Module = require("node:module"), assert = require("node:assert/strict");
const file = path.join(__dirname, "desktop-state-regressions.js");
const harness = new Module(file, module); harness.filename = file; harness.paths = Module._nodeModulePaths(__dirname);
harness._compile(fs.readFileSync(file, "utf8").split("async function run(web)")[0] + "\nmodule.exports={boot,roots};", file);
const tick = () => new Promise(resolve => setImmediate(resolve));
const watchdog = setTimeout(() => { console.error("MCP Internet accounts timed out"); process.exit(1); }, 15000);

// Refs #275: exercise the complete Windows frontend, its real controls and its
// native callbacks. Only native replies and elapsed timer delivery are synthetic.
async function statusRetryRegressions(web) {
  let cases = 0;
  const failures = [];
  const healthy = (pending = "") => ({ bereit: true,
    google: { accounts: ["owned-google@example.test"], details: [{ id: "owned-google@example.test", name: "Owned Google", enabled: true }],
      pending: pending === "google" },
    microsoft: { accounts: [{ id: "owned-microsoft", name: "Owned Microsoft", enabled: true }], login: { pending: pending === "microsoft" } } });
  const runtime = { bereit: false, runtime_updating: true };
  const statusError = { bereit: false, fehler: "Owned temporary status failure" };

  async function test(name, run) {
    const b = await harness.exports.boot(web, {
      kontakte: [{ id: "owned-local-contact", vorname: "Local", nachname: "Preserved" }],
      notizen: [{ id: "owned-local-note", titel: "Local note", text: "Preserve me", html: "Preserve me" }]
    });
    cases++;
    try {
      if (b.saves().length) b.ack(); await tick();
      const post = b.w.webkit.messageHandlers.regression.postMessage;
      b.w.webkit.messageHandlers.regression.postMessage = text => {
        post(text); const message = JSON.parse(text);
        if (message.cmd === "speichern") queueMicrotask(() => b.w.App.gespeichert({ id: message.id, ok: true }));
        if (message.cmd === "baum_briefkasten_status") queueMicrotask(() => b.w.App.baumBriefkastenStatus({ requestId: message.requestId || "",
          kontoArt: "nextcloud", davAktiv: false, briefkastenAktiv: false, url: "https://owned.example.test", benutzer: "owned-reader",
          kennwortVorhanden: false, zustand: "inaktiv", fehler: "", fehlerCode: "none" }));
      };
      b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-sync").click(); await tick();
      const section = b.w.document.querySelector("#internet-konten");
      assert.ok(section, "Windows internet-account controls must not be skipped");
      const status = b.w.document.querySelector("#internet-konten-status");
      const draft = b.w.document.querySelector("#briefkasten-url"), secret = b.w.document.querySelector("#briefkasten-kennwort");
      draft.value = "https://owned-unsaved.example.test"; secret.value = "owned-unsaved-secret";
      b.w.App.internetKontenStatus(healthy());
      const data = JSON.stringify(b.t.daten()), saves = b.saves().length;
      const toast = b.w.document.querySelector("#zettel").textContent;
      const rows = () => Array.from(section.querySelectorAll(".internet-konto-zeile button"), button => button.getAttribute("aria-label"));
      const accounts = rows(); assert.equal(accounts.length, 2);
      // Startup/Settings timers (including an unrelated 3-s timezone timer) are
      // outside this case. Mark manually fired one-shot timers explicitly.
      const timerStart = b.timers.length, messageStart = b.messages.length, expectedMessages = [];
      const live = () => b.timers.slice(timerStart).filter(timer => !timer.cancelled && !timer.fired);
      const preserved = () => {
        assert.equal(JSON.stringify(b.t.daten()), data, "Status handling changed local records or settings");
        assert.equal(b.saves().length, saves, "Status handling saved the book");
        assert.equal(b.w.document.querySelector("#briefkasten-url").value, "https://owned-unsaved.example.test");
        assert.equal(b.w.document.querySelector("#briefkasten-kennwort").value, "owned-unsaved-secret");
      };
      const ids = new Set();
      const readId = message => {
        assert.deepEqual(Object.keys(message).sort(),
          message.manual === true ? ["cmd", "manual", "requestId"] : ["cmd", "requestId"]);
        assert.equal(message.cmd, "internet_konten_status");
        assert.match(message.requestId, /^gui-status:[1-9][0-9]{0,15}:[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
        assert.ok(!ids.has(message.requestId), "Status request ID reused");
        ids.add(message.requestId);
        return message.requestId;
      };
      const commands = (action, expected = []) => {
        const before = b.messages.length; action();
        expected = expected.map((message, index) => message.cmd === "internet_konten_status"
          ? { ...message, requestId: readId(b.messages[before + index]) } : message);
        assert.deepEqual(b.messages.slice(before), expected, "Unexpected native command");
        expectedMessages.push(...expected);
      };
      const reply = (payload, expected = []) => {
        const original = JSON.stringify(payload);
        commands(() => b.w.App.internetKontenStatus(payload), expected);
        assert.equal(JSON.stringify(payload), original, "Status callback mutated its native reply");
      };
      const locked = (value, keepAccounts = true) => {
        const buttons = Array.from(section.querySelectorAll("button"));
        assert.ok(buttons.length >= 3, "Account action buttons disappeared");
        assert.ok(buttons.every(button => button.disabled === value), "Account controls have the wrong busy state");
        if (keepAccounts) assert.deepEqual(rows(), accounts, "A status read lost or changed an existing account");
        preserved();
      };
      const timer = delay => {
        assert.equal(live().length, 1, "Expected exactly one live status timer");
        assert.equal(live()[0].delay, delay, "Status retry has the wrong delay");
        return live()[0];
      };
      const poll = delay => {
        const pending = timer(delay); pending.fired = true;
        commands(() => pending.fn(), [{ cmd: "internet_konten_status" }]);
        timer(75000); // Only a deadline: no automatic replay of accepted requests.
      };
      const error = () => {
        reply(statusError); locked(true);
        assert.equal(status.textContent, statusError.fehler, "Retry hid the actual status error");
        assert.equal(b.w.document.querySelector("#zettel").textContent, toast, "Status reading opened a failure toast");
        timer(10000);
      };
      const repeatedErrors = () => {
        for (let attempt = 0; attempt < 3; attempt++) { error(); poll(10000); }
        error(); // Leave a retry scheduled, so recovery must cancel it.
      };
      const done = (payload = healthy(), text = "", keepAccounts = true) => {
        reply(payload, [{ cmd: "eds_status" }]); locked(false, keepAccounts);
        assert.equal(status.textContent, text);
        assert.equal(live().length, 0, "Terminal status left a retry scheduled");
        reply(payload); // A repeated terminal read must not refresh sources twice.
        assert.equal(live().length, 0);
      };
      const start = (label = "Google", provider = "google") => {
        const email = b.w.document.querySelector("#internet-konto-email"); email.value = "owned-new@example.test";
        const button = Array.from(section.querySelectorAll("button")).find(item => item.textContent === label);
        assert.ok(button, label); assert.equal(button.disabled, false);
        commands(() => button.click(), [{ cmd: "internet_konto_anmelden", anbieter: provider, email: email.value }]);
        locked(true);
      };
      const remove = async () => {
        const before = b.messages.length;
        section.querySelector(".internet-konto-zeile button").click(); await tick();
        assert.equal(b.w.document.querySelector("#dialog-schleier").classList.contains("verborgen"), false);
        for (const focus of live().filter(item => item.delay === 0)) { focus.fired = true; focus.fn(); }
        b.w.document.querySelector("#dialog-ja").click(); await tick();
        const expected = [{ cmd: "internet_konto_verwalten", anbieter: "google", konto: "owned-google@example.test", aktion: "remove" }];
        assert.deepEqual(b.messages.slice(before), expected); expectedMessages.push(...expected);
        locked(true);
      };
      const ctx = { b, status, rows, accounts, live, reply, locked, timer, poll, error, repeatedErrors, done, start, remove, commands, readId,
        text: value => b.w.MagnolieI18n.gettext(value) };
      await run(ctx); await tick(); preserved();
      assert.deepEqual(b.messages.slice(messageStart), expectedMessages, "Unexpected delayed native work");
      console.log("ACCOUNT STATUS RETRY PASS: " + name);
    } catch (error) {
      failures.push(name); console.error("ACCOUNT STATUS RETRY FAIL: " + name + ": " + error.message);
    } finally { b.close(); }
  }

  for (const scenario of ["prompt", "late", "manual", "sync-throw", "manualReadRequired"]) {
    await test("remove display after ACK: " + scenario, async c => {
      const app = c.b.w.App, ack = () => app.internetKontoVerwaltet({ ok: true });
      const handler = c.b.w.webkit.messageHandlers.regression, post = handler.postMessage;
      if (scenario === "sync-throw") handler.postMessage = text => {
        post(text);
        if (JSON.parse(text).cmd === "internet_konto_verwalten") {
          ack(); throw new Error("after ACK");
        }
      };
      await c.remove();
      handler.postMessage = post;
      if (scenario !== "sync-throw") {
        c.reply(healthy()); c.locked(true);
        c.commands(() => app.internetKontoVerwaltet({ ok: 1 }));
        assert.equal(c.live().length, 0);
        c.commands(ack);
      }
      const deadline = c.timer(75000);
      c.commands(ack); c.commands(() => app.internetKontoAnmeldung({ ok: false }));
      c.reply({}); c.locked(true); assert.equal(c.timer(75000), deadline);
      if (scenario === "prompt") {
        c.done(); c.commands(() => deadline.fn()); c.locked(false); return;
      }
      deadline.fired = true; c.commands(() => deadline.fn());
      const button = c.status.querySelector("button");
      assert.equal(button.textContent, c.text("Retry")); assert.equal(button.disabled, false);
      assert.equal(c.live().length, 0);
      assert.ok([...c.b.w.document.querySelectorAll("#internet-konten button")]
        .every(item => item === button || item.disabled));
      if (scenario === "late") { c.done(); c.commands(() => button.click()); return; }
      button.remove(); c.commands(() => button.click());
      c.status.append(button);
      c.commands(() => button.click(), [{ cmd: "internet_konten_status", manual: true }]);
      const id = c.b.messages.at(-1).requestId, readDeadline = c.timer(75000);
      c.commands(() => deadline.fn()); c.reply(healthy()); c.reply(statusError);
      c.commands(() => app.internetKontenFolgestatus({ requestId: id + "x", status: healthy() }));
      assert.equal(c.timer(75000), readDeadline); c.locked(true);
      if (scenario === "manualReadRequired") {
        const receive = (requestId, status, expected = []) =>
          c.commands(() => app.internetKontenFolgestatus({ requestId, status }), expected);
        receive(id, { ...statusError, manualReadRequired: true });
        assert.equal(c.live().length, 0, "Manual read required: automatic retry scheduled");
        c.commands(() => readDeadline.fn());
        assert.equal(c.live().length, 0);
        const retry = c.status.querySelector("button");
        assert.ok(retry && !retry.disabled);
        assert.equal(retry.textContent, c.text("Retry"));
        assert.deepEqual(c.rows(), c.accounts);
        assert.ok([...c.b.w.document.querySelectorAll("#internet-konten button")]
          .every(item => item === retry || item.disabled));
        c.commands(() => retry.click(), [{ cmd: "internet_konten_status", manual: true }]);
        const fresh = c.b.messages.at(-1).requestId;
        assert.notEqual(fresh, id);
        const freshDeadline = c.timer(75000);
        receive(id, healthy());
        assert.equal(c.timer(75000), freshDeadline); c.locked(true);
        receive(fresh, healthy(), [{ cmd: "eds_status" }]);
        c.locked(false); assert.equal(c.status.textContent, "");
        assert.equal(c.live().length, 0);
        return;
      }
      c.commands(() => app.internetKontenFolgestatus({ requestId: id, status: statusError }));
      c.reply(healthy()); c.locked(true); c.poll(10000);
      const next = c.b.messages.at(-1).requestId;
      c.reply(healthy()); c.locked(true);
      c.commands(() => app.internetKontenFolgestatus({ requestId: next, status: healthy() }), [{ cmd: "eds_status" }]);
      c.locked(false); assert.equal(c.live().length, 0);
    });
  }

  await test("unrelated management ACK cannot replace a sign-in or its poll", c => {
    const ack = () => c.b.w.App.internetKontoVerwaltet({ ok: true });
    c.commands(ack); c.locked(false); c.start(); c.commands(ack);
    c.reply(healthy()); c.locked(true); assert.equal(c.live().length, 0);
    c.commands(() => c.b.w.App.internetKontoAnmeldung({ ok: true }), [{ cmd: "internet_konten_status" }]);
    const deadline = c.timer(75000); c.commands(ack); assert.equal(c.timer(75000), deadline);
    c.done();
  });

  await test("shutdown refusal requires a fresh manual read", c => {
    c.reply({ ...statusError, manualReadRequired: true });
    assert.equal(c.live().length, 0);
    c.commands(() => c.status.querySelector("button").click(),
      [{ cmd: "internet_konten_status", manual: true }]);
    c.timer(75000);
    c.reply(healthy());
    assert.equal(c.live().length, 0);
  });

  for (const scenario of ["late", "manual", "failed", "runtime"]) {
    await test("unanswered follow-up: " + scenario, c => {
      const read = { cmd: "internet_konten_status" };
      const receive = (requestId, status, expected = []) =>
        c.commands(() => c.b.w.App.internetKontenFolgestatus({ requestId, status }), expected);
      if (scenario === "runtime") {
        c.reply(runtime); c.poll(3000);
      } else {
        c.start(); c.commands(() => c.b.w.App.internetKontoAnmeldung({ ok: true }), [read]);
      }
      const original = c.b.messages.at(-1).requestId;
      const expire = () => {
        const deadline = c.timer(75000); deadline.fired = true;
        c.commands(() => deadline.fn());
        assert.equal(c.live().length, 0);
        const button = c.status.querySelector("button");
        assert.ok(button && !button.disabled);
        assert.equal(button.textContent, c.text("Retry"));
        assert.deepEqual(c.rows(), c.accounts);
        assert.ok([...c.b.w.document.querySelectorAll("#internet-konten button")]
          .every(item => item === button || item.disabled));
        return { button, deadline };
      };
      receive(original + "x", healthy());
      for (const bad of [null, [], {}, { bereit: "true" }]) receive(original, bad);
      const first = expire();
      let id = original;
      if (scenario !== "late") {
        c.commands(() => first.button.click(), [{ ...read, manual: true }]); c.locked(true);
        id = c.b.messages.at(-1).requestId;
        assert.notEqual(id, original);
        receive(original, healthy()); receive(original, statusError);
        c.commands(() => first.deadline.fn()); c.timer(75000); c.locked(true);
        if (scenario === "failed") {
          receive(id, statusError); c.timer(10000); c.locked(true);
          receive(original, healthy()); c.timer(10000);
          c.poll(10000); id = c.b.messages.at(-1).requestId;
        }
        expire();
        c.commands(() => first.button.click());
      }
      receive(id, healthy(), [{ cmd: "eds_status" }]);
      c.locked(false); assert.equal(c.status.textContent, "");
      receive(id, statusError); receive(original, runtime);
      c.commands(() => first.deadline.fn()); c.locked(false);
      assert.equal(c.live().length, 0);
      assert.equal(c.status.textContent, "");
      if (scenario !== "runtime")
        assert.equal(c.b.w.document.querySelector("#internet-konto-email").value, "owned-new@example.test");
    });
  }

  for (const timed of [false, true]) {
    await test((timed ? "timer" : "first read") + " rejected after accepted login", c => {
      c.start();
      const read = { cmd: "internet_konten_status" };
      const accept = () => c.b.w.App.internetKontoAnmeldung({ ok: true });
      if (timed) {
        c.commands(accept, [read]);
        c.reply(healthy("google"));
      }
      assert.equal(c.status.textContent, c.text("Preparing account sign-in …"));
      if (!timed) assert.equal(c.live().length, 0);
      const handler = c.b.w.webkit.messageHandlers.regression, post = handler.postMessage;
      const attempts = [];
      handler.postMessage = text => {
        const message = JSON.parse(text); c.readId(message);
        attempts.push({ cmd: message.cmd, ...(message.manual ? { manual: true } : {}) }); throw new Error("offline");
      };
      const fire = delay => {
        const timer = c.timer(delay); timer.fired = true;
        c.commands(() => timer.fn());
      };
      if (timed) fire(3000); else c.commands(accept);
      assert.deepEqual(attempts, [read]);
      c.locked(true); c.timer(10000);
      assert.equal(c.status.textContent, c.text("Unavailable"));
      const email = () => c.b.w.document.querySelector("#internet-konto-email").value;
      assert.equal(email(), "owned-new@example.test");
      if (!timed) {
        const retired = c.timer(10000);
        handler.postMessage = post;
        c.done(); // A late reply cancels the sole retry.
        c.commands(() => retired.fn());
        assert.equal(c.live().length, 0);
        c.locked(false);
        return;
      }
      fire(10000);
      assert.deepEqual(attempts, [read, read]);
      assert.equal(c.live().length, 0);
      const retry = () => c.status.querySelector("button");
      assert.equal(retry().disabled, false);
      assert.ok([...c.b.w.document.querySelectorAll("#internet-konten button")]
        .every(button => button === retry() || button.disabled));
      assert.deepEqual(c.rows(), c.accounts);
      c.commands(() => retry().click());
      assert.deepEqual(attempts, [read, read, { ...read, manual: true }]);
      assert.equal(c.live().length, 0);
      handler.postMessage = post;
      c.commands(() => retry().click(), [{ ...read, manual: true }]);
      assert.equal(retry(), null); c.locked(true);
      c.timer(75000);
      c.done();
      assert.equal(email(), "owned-new@example.test");
    });
  }

  await test("synchronous status reply wins over a subsequent send exception", c => {
    c.start();
    const handler = c.b.w.webkit.messageHandlers.regression, post = handler.postMessage;
    handler.postMessage = text => {
      post(text);
      if (JSON.parse(text).cmd === "internet_konten_status") {
        // The terminal callback sends eds_status through this same handler.
        c.b.w.App.internetKontenFolgestatus({ requestId: JSON.parse(text).requestId, status: healthy() });
        throw new Error("after delivery");
      }
    };
    try {
      c.commands(() => c.b.w.App.internetKontoAnmeldung({ ok: true }),
        [{ cmd: "internet_konten_status" }, { cmd: "eds_status" }]);
    } finally { handler.postMessage = post; }
    c.locked(false);
    assert.equal(c.status.textContent, "");
    assert.equal(c.live().length, 0);
    c.reply(healthy());
    assert.equal(c.live().length, 0);
  });

  await test("idle status errors preserve accounts without starting work", c => {
    c.reply(statusError); c.locked(false);
    assert.equal(c.status.textContent, statusError.fehler);
    assert.equal(c.live().length, 0);
    c.reply(healthy()); c.locked(false); assert.equal(c.status.textContent, "");
  });

  for (const provider of ["google", "microsoft"]) {
    await test(provider + " pending survives repeated read errors and recovers", c => {
      c.reply(healthy(provider)); c.locked(true); c.timer(3000);
      c.repeatedErrors();
      c.reply(healthy(provider)); c.locked(true); c.timer(3000);
      assert.equal(c.status.textContent, c.text("Preparing account sign-in …"));
      c.poll(3000); c.done();
    });
  }

  for (const [label, provider] of [["Google", "google"], ["Outlook.com / Hotmail", "personal-ms"], ["Microsoft 365", "office365"]]) {
    await test(provider + " accepted sign-in retains its guard before first provider status", c => {
      c.start(label, provider);
      c.reply(healthy()); c.locked(true); // A stale status before the ACK cannot finish the start.
      assert.equal(c.live().length, 0);
      c.commands(() => c.b.w.App.internetKontoAnmeldung({ ok: true }), [{ cmd: "internet_konten_status" }]);
      c.repeatedErrors(); c.done();
    });
  }

  for (const entry of ["status", "sign_in", "remove"]) {
    await test(entry + " runtime preparation survives errors and resumes normal polling", async c => {
      if (entry === "sign_in") {
        c.start(); c.commands(() => c.b.w.App.internetKontoAnmeldung({ ok: false, runtime_updating: true }));
      } else if (entry === "remove") {
        await c.remove(); c.commands(() => c.b.w.App.internetKontoVerwaltet({ ok: false, runtime_updating: true }));
      } else c.reply(runtime);
      c.locked(true); c.timer(3000);
      assert.equal(c.status.textContent, c.text("Please wait …"));
      c.repeatedErrors();
      c.reply(runtime); c.locked(true); c.timer(3000);
      assert.equal(c.status.textContent, c.text("Please wait …"), "Runtime recovery retained a stale error");
      c.poll(3000); c.done();
    });
  }

  for (const provider of ["google", "microsoft"]) {
    await test(provider + " action stays locked through runtime progress and read errors", c => {
      c.reply(healthy(provider)); c.reply(runtime); c.locked(true); c.timer(3000);
      c.error(); c.poll(10000);
      c.reply(healthy(provider)); c.locked(true); c.timer(3000); c.done();
    });
    await test(provider + " terminal provider failure ends retry without hiding the failure", c => {
      c.reply(healthy(provider)); c.error();
      const terminal = healthy();
      if (provider === "google") terminal.google.error = true;
      else terminal.microsoft.login.error = true;
      c.done(terminal, c.text("Account sign-in could not be started. Please try again."));
    });
  }

  await test("unavailable terminal status releases the runtime guard", c => {
    c.reply(runtime); c.error(); c.done({ bereit: false }, "", false);
  });

  await test("read errors after confirmed completion do not revive the finished action", c => {
    c.reply(healthy("google")); c.done();
    c.reply(statusError); c.locked(false); assert.equal(c.live().length, 0);
    assert.equal(c.status.textContent, statusError.fehler);
    c.reply(healthy()); c.locked(false); assert.equal(c.live().length, 0);
  });

  for (const entry of ["sign_in", "remove"]) {
    await test(entry + " explicit rejection does not become an automatic retry", async c => {
      if (entry === "sign_in") c.start(); else await c.remove();
      const callback = entry === "sign_in" ? "internetKontoAnmeldung" : "internetKontoVerwaltet";
      c.commands(() => c.b.w.App[callback]({ ok: false, fehler: "Owned explicit rejection" }));
      c.locked(false);
      assert.equal(c.b.w.document.querySelector("#zettel").textContent, "Owned explicit rejection");
      // The one remaining timeout hides the toast; delivering it must send no
      // status, sign-in or account mutation command.
      const toastTimer = c.timer(3000); toastTimer.fired = true; c.commands(() => toastTimer.fn());
      assert.equal(c.live().length, 0);
      c.reply(healthy()); c.locked(false);
    });
  }

  console.log("ACCOUNT STATUS RETRY: " + (cases - failures.length) + "/" + cases + " integrated cases passed " + web);
  assert.equal(failures.length, 0, "Status retry regressions: " + failures.join("; "));
}

(async () => {
  const windows = path.resolve(__dirname, "../app/web");
  assert.ok(harness.exports.roots.length, "No frontend sources selected for the account tests");
  if (!process.env.MAGNOLIE_WEB)
    assert.ok(harness.exports.roots.includes(windows), "The default account test must include the Windows frontend");
  for (const web of harness.exports.roots) {
    const b = await harness.exports.boot(web, {});
    try {
      if (b.saves().length) b.ack(); await tick();
      b.w.eval(fs.readFileSync(path.join(web, "mcp-protocol.js"), "utf8"));
      let sequence = 0, onNative;
      const status = { ready: true, google_pending: false, microsoft_pending: false, error_present: false, google_tasks_available: false, microsoft_tasks_available: true,
        refreshToken: "owned-private-helper-token", accounts: Array.from({ length: 129 }, (_, i) => ({ provider: i % 2 ? "microsoft" : "google", id: "owned-" + i, name: "Account " + i,
          enabled: true, error_present: false, accessToken: "owned-private-account-token" })) };
      const revision = "e".repeat(64);
      const reply = (message, extra = {}) => b.w.App.internetKontenMcp({ requestId: message.requestId, ok: true, action: message.action, revision, status,
        accepted: message.action !== "read", verified: ["rename", "remove"].includes(message.action), ...extra });
      const post = b.w.webkit.messageHandlers.regression.postMessage;
      b.w.webkit.messageHandlers.regression.postMessage = text => {
        post(text); const message = JSON.parse(text);
        if (message.cmd === "speichern") queueMicrotask(() => b.w.App.gespeichert({ id: message.id, ok: true }));
        if (message.cmd === "baum_briefkasten_status") queueMicrotask(() => b.w.App.baumBriefkastenStatus({ requestId: message.requestId || "", kontoArt: "nextcloud", davAktiv: false,
          briefkastenAktiv: false, url: "https://owned.example.test", benutzer: "owned-reader", kennwortVorhanden: false, zustand: "inaktiv", fehler: "", fehlerCode: "none" }));
        if (message.cmd === "internet_konten_mcp") { if (onNative) onNative(message); else reply(message); }
      };
      async function rpc(method, params, id) {
        const invocation = (++sequence).toString(16).padStart(48, "0");
        await b.w.App.mcpRequest({ session: "a".repeat(48), invocation, message: { jsonrpc: "2.0", method,
          ...(!method.startsWith("notifications/") ? { id: id ?? sequence } : {}), ...(params === undefined ? {} : { params }) } });
        return b.messages.find(message => message.cmd === "mcp_antwort" && message.invocation === invocation).response;
      }
      const tool = async (name, args, id) => (await rpc("tools/call", { name, arguments: args }, id)).result;
      const read = (args = {}, id) => tool("organizer_internet_accounts_read", args, id);
      const change = (args = {}, id) => tool("organizer_internet_account_action", { action: "rename", provider: "google", account_id: "owned-0", name: "Renamed", expected_revision: revision, ...args }, id);
      const ok = result => { assert.equal(result?.isError, false, JSON.stringify(result)); return result.structuredContent; };
      const fail = (result, code) => { assert.equal(result?.isError, true, JSON.stringify(result)); assert.equal(result.structuredContent.code, code); };
      await rpc("initialize", { protocolVersion: "2024-11-05", capabilities: {}, clientInfo: { name: "owned-managed-probe", version: "1" } }); await rpc("notifications/initialized", {});
      const before = JSON.stringify(b.t.daten()), saves = b.saves().length;
      const page = ok(await read()); assert.equal(page.entries.length, 100); assert.equal(page.total, 129); assert.equal(page.next_offset, 100);
      assert.equal(page.authentication_verified, false); assert.equal(page.operation_accepted, false); assert.ok(!JSON.stringify(page).includes("owned-private"));
      assert.equal(ok(await read({ offset: 125, limit: 2 })).next_offset, 127);
      let held, completed = false;
      const started = new Promise(resolve => { onNative = message => { held = message; resolve(); }; });
      const changing = change().then(result => { completed = true; return result; }); await started;
      assert.equal(held.expectedRevision, revision); assert.equal(held.account, "owned-0"); assert.equal(held.name, "Renamed");
      reply({ ...held, requestId: "wrong-account-request" }); await tick(); assert.equal(completed, false);
      reply(held); onNative = null; assert.equal(ok(await changing).change_verified, true);
      assert.equal(ok(await change({ action: "remove" })).change_verified, true);
      assert.equal(ok(await change({ action: "edit" })).change_verified, false);
      assert.equal(ok(await change({ action: "sign_in", provider: "office365", email: "owned@example.test" })).change_verified, false);
      for (const bad of [{ verified: false }, { accepted: false }, { revision: "invalid" }, { status: { ...status, google_tasks_available: "owned-private" } },
        { status: { ...status, accounts: [{ ...status.accounts[0], enabled: "invalid" }] } }]) {
        onNative = message => reply(message, bad); fail(await change(), "invalid_result");
      }
      for (const code of ["conflict", "not_found", "native_busy", "native_timeout", "locked_or_cancelled", "unsupported_feature", "profile_locked"]) {
        onNative = message => reply(message, { ok: false, code }); fail(await change(), code === "profile_locked" ? "locked_or_cancelled" : code);
      }
      onNative = null;
      const invalid = await rpc("tools/call", { name: "organizer_internet_account_action", arguments: { action: "sign_in", expected_revision: revision, provider: "microsoft", email: "owned@example.test" } });
      assert.equal(invalid.error.code, -32602);
      const readStarted = new Promise(resolve => { onNative = message => { held = message; resolve(); }; });
      const cancelled = read({}, 9000); await readStarted;
      b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-sync").click(); await tick();
      const draft = b.w.document.querySelector("#briefkasten-url"), secret = b.w.document.querySelector("#briefkasten-kennwort");
      draft.value = "https://owned-draft.example.test"; secret.value = "owned-unsaved-secret";
      fail(await change(), "dialog_busy");
      await rpc("notifications/cancelled", { requestId: 9000 }); fail(await cancelled, "cancelled");
      const sourceReads = b.messages.filter(message => message.cmd === "eds_status").length, toast = b.w.document.querySelector("#zettel").textContent;
      reply(held); await tick();
      assert.equal(draft.value, "https://owned-draft.example.test"); assert.equal(secret.value, "owned-unsaved-secret");
      assert.equal(b.w.document.querySelector("#zettel").textContent, toast); assert.equal(b.messages.filter(message => message.cmd === "eds_status").length, sourceReads);
      const section = b.w.document.querySelector("#internet-konten");
      if (path.resolve(web) === windows || typeof b.w.App.internetKontenStatus === "function")
        assert.ok(section, "Windows internet-account controls must not be skipped");
      if (section) {
        const reads = b.messages.filter(message => message.cmd === "internet_konten_status").length;
        const starts = b.messages.filter(message => message.cmd === "internet_konto_anmelden").length;
        b.w.App.internetKontoAnmeldung({ ok: false, runtime_updating: true });
        assert.equal(b.w.document.querySelector("#internet-konten-status").textContent, b.w.MagnolieI18n.gettext("Please wait …"));
        assert.ok(Array.from(section.querySelectorAll("button")).every(button => button.disabled));
        assert.equal(b.w.document.querySelector("#zettel").textContent, toast, "Normal component preparation opened a failure toast");
        const poll = b.timers.findLast(timer => timer.delay === 3000 && !timer.cancelled);
        assert.ok(poll, "Component preparation did not schedule its bounded readiness poll");
        poll.fn();
        assert.equal(b.messages.filter(message => message.cmd === "internet_konten_status").length, reads + 1, "Component preparation did not poll for readiness");
        assert.equal(b.messages.filter(message => message.cmd === "internet_konto_anmelden").length, starts, "Preparation silently queued/replayed sign-in");
        b.w.App.internetKontenStatus({ bereit: true, google: { accounts: [], pending: false }, microsoft: { accounts: [], login: { pending: false } } });
        assert.equal(b.w.document.querySelector("#internet-konten-status").textContent, "");
        assert.ok(Array.from(section.querySelectorAll("button")).every(button => !button.disabled));
        assert.equal(draft.value, "https://owned-draft.example.test"); assert.equal(secret.value, "owned-unsaved-secret");
      }
      assert.equal(JSON.stringify(b.t.daten()), before); assert.equal(b.saves().length, saves);
      console.log("MCP INTERNET ACCOUNTS PASS: real receipt projection, pagination, action mapping, native ACK/errors, draft gates and silent cancellation " + web);
      if (section) await statusRetryRegressions(web);
    } finally { b.close(); }
  }
})().catch(error => { console.error(error); process.exitCode = 1; }).finally(() => clearTimeout(watchdog));
