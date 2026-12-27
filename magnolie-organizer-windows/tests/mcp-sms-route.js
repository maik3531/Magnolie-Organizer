"use strict";
const fs = require("node:fs"), path = require("node:path"), Module = require("node:module"), assert = require("node:assert/strict");
const { createHash } = require("node:crypto");
const receipt = ({ id, text }) => ({ id, ok: true, committed: true, repairPending: false,
  standSha256: createHash("sha256").update(text, "utf8").digest("hex") });
const file = path.join(__dirname, "desktop-state-regressions.js");
const harness = new Module(file, module);
harness.filename = file; harness.paths = Module._nodeModulePaths(__dirname);
harness._compile(fs.readFileSync(file, "utf8").split("async function run(web)")[0] + "\nmodule.exports={boot,roots};", file);
const owner = "a".repeat(48), foreign = "b".repeat(48), tool = "organizer_sms_route_update";
const copy = value => JSON.parse(JSON.stringify(value));
const watchdog = setTimeout(() => { console.error("SMS route test timed out"); process.exit(1); }, 20000);
let schema;
async function exercise(web, mode) {
  const b = await harness.exports.boot(web, {}, true, { restoreProbe: mode === "book" || mode === "guards" });
  try {
    if (b.saves().length) b.w.App.gespeichert(receipt(b.saves().at(-1)));
    await new Promise(resolve => setImmediate(resolve));
    b.w.eval(fs.readFileSync(path.join(web, "mcp-protocol.js"), "utf8"));
    let sequence = 0;
    async function rpc(method, params, session = owner) {
      const id = ++sequence, invocation = id.toString(16).padStart(48, "0");
      await b.w.App.mcpRequest({ session, invocation, message: { jsonrpc: "2.0", method,
        ...(!method.startsWith("notifications/") ? { id } : {}), params } });
      const response = b.messages.find(m => m.cmd === "mcp_antwort" && m.invocation === invocation).response;
      if (response) assert.doesNotMatch(JSON.stringify(response), /private-marker|AA:BB:CC/);
      return response;
    }
    for (const session of [owner, foreign]) {
      await rpc("initialize", { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "sms-route", version: "1" } }, session);
      await rpc("notifications/initialized", {}, session);
    }
    const update = (args, session) => rpc("tools/call", { name: tool, arguments: args }, session);
    const ok = response => {
      assert.equal(response.result?.isError, false, JSON.stringify(response));
      return response.result.structuredContent;
    };
    const error = (response, code) => {
      assert.equal(response.result?.isError, true);
      assert.equal(response.result.structuredContent.code, code);
      assert.equal(response.result.structuredContent.persisted, undefined);
    };
    const read = async () => ok(await rpc("tools/call", { name: "organizer_communication_settings_read", arguments: {} }));
    const book = b.t.daten(), routes = book.einstellungen.adressen.kommunikation;
    Object.assign(routes.sms, { art: "program", programm: "private-marker", extra: { keep: [1, 2, "Grüße 🌸"] } });
    routes.anruf.hfpAdresse = "AA:BB:CC:DD:EE:FF";
    const baseline = copy(book), count = b.saves().length;
    const first = await read(), args = { expected_revision: first.revision, sms_route: "system" };
    assert.equal(first.settings.sms_route, "program");
    assert.deepEqual(copy(book), baseline); assert.equal(b.saves().length, count);
    const replaceBook = () => {
      b.w.OrganizerTest.restoreFromNative("journalWiederhergestellt", { ok: true, daten: copy(baseline) });
      assert.notEqual(b.t.daten(), book);
    };
    if (mode === "guards") {
      const tools = [];
      let cursor;
      do {
        const page = (await rpc("tools/list", cursor ? { cursor } : {})).result;
        tools.push(...page.tools); cursor = page.nextCursor;
      } while (cursor);
      const descriptor = tools.find(t => t.name === tool);
      assert.deepEqual(descriptor.inputSchema.properties.sms_route.enum, ["kde", "system"]);
      assert.deepEqual(descriptor.outputSchema.properties.settings.properties.sms_route.enum, ["kde", "system"]);
      if (schema) assert.deepEqual(descriptor, schema);
      schema = descriptor;
      for (const invalid of [{}, { sms_route: "kde" }, { expected_revision: first.revision },
        { ...args, expected_revision: "bad" }, ...["program", "KDE", "", null, {}, 1, ["system"]].map(sms_route => ({ ...args, sms_route })),
        ...["programm", "command", "contact_id", "phone", "body", "duration_seconds", "sms_scheduling_enabled", "call_route", "device_id"]
          .map(key => ({ ...args, [key]: "blocked" }))]) {
        assert.equal((await update(invalid)).error?.code, -32602);
      }
      error(await update(args, foreign), "conflict");
      book.einstellungen.adressen.smsSchedulingEnabled = !first.settings.sms_scheduling_enabled;
      error(await update(args), "conflict");
      book.einstellungen.adressen.smsSchedulingEnabled = first.settings.sms_scheduling_enabled;
      assert.deepEqual(copy(book), baseline);
      replaceBook();
      assert.deepEqual((await read()).settings, first.settings);
      error(await update(args), "conflict");
      assert.equal(b.saves().length, count);
      return;
    }
    if (mode === "draft" || mode === "modal") {
      if (mode === "draft") {
        await b.t.wechsel("aufgaben"); b.input("#aufgabe-titel", "Synthetic draft");
      } else b.t.oeffneTerminBlatt(null, "2026-09-10");
      const saves = b.saves().length;
      error(await update(args), mode === "draft" ? "editor_busy" : "dialog_busy");
      if (mode === "draft") assert.equal(b.w.document.querySelector("#aufgabe-titel").value, "Synthetic draft");
      assert.equal(b.saves().length, saves); assert.equal(routes.sms.art, "program");
      return;
    }
    const queued = mode === "queue" || mode === "sameText";
    for (const target of mode === "success" ? ["system", "system", "kde"] : mode === "repeat" ? ["system", "system"] : ["system"]) {
      const current = await read(), before = copy(book), candidate = copy(book);
      candidate.einstellungen.adressen.kommunikation.sms.art = target;
      const bridge = b.w.webkit.messageHandlers.regression, post = bridge.postMessage;
      const sent = new Promise(resolve => {
        bridge.postMessage = text => {
          post(text);
          const message = JSON.parse(text);
          if (message.cmd === "speichern") resolve(message);
        };
      });
      let finished = false;
      const pending = update({ expected_revision: current.revision, sms_route: target }).then(reply => { finished = true; return reply; });
      const request = await Promise.race([sent, pending.then(reply => assert.fail("Early reply: " + JSON.stringify(reply)))]);
      bridge.postMessage = post;
      assert.deepEqual(JSON.parse(request.text), candidate);
      b.w.App.gespeichert({ ...receipt(request), id: request.id + 1 });
      assert.deepEqual(await read(), current); assert.equal(finished, false);
      assert.deepEqual(copy(book), before);
      if (mode === "book") replaceBook();
      if (mode === "value") routes.sms.art = "kde";
      if (mode === "other") book.einstellungen.adressen.smsSchedulingEnabled = !current.settings.sms_scheduling_enabled;
      if (mode === "unrelated") book.aufgaben.push({ titel: "Concurrent task" });
      if (queued) b.t.speichereJetzt();
      const repeat = mode === "repeat" && current.settings.sms_route === target;
      const ack = receipt(request);
      if (mode === "failure") ack.ok = ack.committed = false;
      if (mode === "uncommitted" || repeat) ack.committed = false;
      if (mode === "repair") ack.repairPending = true;
      if (mode === "missingRepair") delete ack.repairPending;
      if (mode === "wrongHash") ack.standSha256 = receipt({ text: request.text + " " }).standSha256;
      b.w.App.gespeichert(mode === "bare" ? { id: request.id, ok: true } : ack);
      if (queued) {
        assert.notEqual(b.saves().at(-1).id, request.id);
        assert.deepEqual(JSON.parse(b.saves().at(-1).text), before);
        if (mode === "sameText") {
          // Queue the original candidate behind the intervening save, then restore the live book.
          routes.sms.art = target;
          b.t.speichereJetzt();
          routes.sms.art = current.settings.sms_route;
          b.w.App.gespeichert(receipt(b.saves().at(-1)));
          assert.equal(b.saves().at(-1).text, request.text);
        }
        b.w.App.gespeichert(receipt(b.saves().at(-1)));
      }
      if (mode === "late") routes.sms.art = "kde";
      if (mode === "lateTask") book.aufgaben.push({ titel: "Concurrent task" });
      const response = await pending;
      if (mode === "success" || (mode === "repeat" && !repeat)) {
        assert.deepEqual(ok(response), { settings: { ...current.settings, sms_route: target }, persisted: true });
        assert.deepEqual(copy(book), candidate);
        error(await update(args), "conflict");
      } else {
        const failed = repeat || ["failure", "bare", "uncommitted", "repair", "missingRepair", "wrongHash"].includes(mode);
        error(response, failed ? "save_failed" : "conflict");
        if (failed || queued) assert.deepEqual(copy(book), before);
        if (mode === "unrelated" || mode === "lateTask") assert.equal(book.aufgaben.at(-1).titel, "Concurrent task");
        assert.equal((await read()).settings.sms_route, ["value", "late"].includes(mode) ? "kde" : current.settings.sms_route);
      }
    }
    assert.equal(b.saves().length, count + (["success", "sameText"].includes(mode) ? 3 : queued || mode === "repeat" ? 2 : 1));
  } finally { b.close(); }
}
(async () => {
  assert.ok(harness.exports.roots.length);
  for (const web of harness.exports.roots) {
    for (const mode of ["success", "failure", "guards", "draft", "modal", "value", "other", "book", "queue", "late",
      "bare", "uncommitted", "repair", "missingRepair", "wrongHash", "unrelated", "lateTask", "sameText", "repeat"])
      await exercise(web, mode);
    console.log("SMS route MCP checks passed:", web);
  }
})().catch(error => { console.error(error); process.exitCode = 1; }).finally(() => clearTimeout(watchdog));
