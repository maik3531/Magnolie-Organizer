"use strict";
const fs = require("node:fs"), path = require("node:path"), Module = require("node:module"), assert = require("node:assert/strict");
const file = path.join(__dirname, "desktop-state-regressions.js");
const harness = new Module(file, module); harness.filename = file; harness.paths = Module._nodeModulePaths(__dirname);
harness._compile(fs.readFileSync(file, "utf8").split("async function run(web)")[0] + "\nmodule.exports={boot,roots};", file);
const tick = () => new Promise(resolve => setImmediate(resolve));
const watchdog = setTimeout(() => { console.error("MCP contact-group diagnostics timed out"); process.exit(1); }, 30000);
const fingerprint = "a".repeat(64), device = "11111111-1111-4111-8111-111111111111";
const stand = { deviceId: "notes:" + device, fingerprint, uid: "native-private-uid", groups: ["Family"] };

async function run(web, mode) {
  const b = await harness.exports.boot(web, { kontakte: [{ id: "local", vorname: "Synthetic", telefonGruppenStand: stand,
    vcardRoundtrip: ["CATEGORIES:Family"] }], einstellungen: { allgemein: { entwicklermodus: mode !== "disabled" }, adressen: { foto: false } } });
  try {
    b.w.eval(fs.readFileSync(path.join(web, "mcp-protocol.js"), "utf8"));
    const peer = { device_id: device, state: "online_wifi", own_device: true, remote_own_device: true,
      contacts_fingerprint: fingerprint, capabilities: { items: { device_status: { available: true, versions: mode === "old" ? [5, 17] : [5, 17, 18] } } } };
    b.w.App.telefonStand({ enabled: true, peers: [peer], kdeconnect: {} });
    const requests = [];
    let explicitlyChangedBook = null;
    const post = b.w.webkit.messageHandlers.regression.postMessage;
    b.w.webkit.messageHandlers.regression.postMessage = text => {
      post(text); const request = JSON.parse(text);
      if (request.cmd !== "telefon_kontaktgruppen") return;
      requests.push(request);
      assert.equal(request.action, "diagnostics"); assert.equal(request.uid, stand.uid);
      assert.equal(request.device_id, stand.deviceId); assert.equal(request.fingerprint, fingerprint);
      assert.ok(!("groups" in request) && !("token" in request), "A diagnostic must not carry a membership replacement or ticket");
      queueMicrotask(() => {
        if (mode === "source-changed") b.w.App.telefonStand({ enabled: true, peers: [{ ...peer, contacts_fingerprint: "b".repeat(64) }], kdeconnect: {} });
        const result = { ok: true, version: 18, requestId: request.requestId, device_id: stand.deviceId,
          fingerprint, uid: stand.uid, action: "diagnostics", state: "failed", stage: "groups",
          error_type: "IllegalArgumentException", reason: "contact_groups_unknown", raw_count: 1, version_count: 1,
          account_count: 1, mime_supported: false, reader_complete: true,
          account: { name: "private-must-not-leak@example.invalid" }, token: "private-must-not-leak" };
        if (mode === "bad-count") result.raw_count = true;
        if (mode === "wrong-uid") result.uid = "other-native-uid";
        if (mode === "fake-success") result.state = "available";
        b.w.App.kontaktGruppenErgebnis(result);
        if (mode.startsWith("late-")) queueMicrotask(() => {
          assert.equal(JSON.stringify(b.t.daten()), before, "Diagnostic changed the book before the fixture change");
          const book = b.t.daten(), contact = book.kontakte.find(value => value.id === "local");
          if (mode === "late-source-changed") b.w.App.telefonStand({ enabled: true, peers: [{ ...peer, contacts_fingerprint: "b".repeat(64) }], kdeconnect: {} });
          if (mode === "late-epoch") book.syncEpoch = book.syncEpoch + "-fixture";
          if (mode === "late-developer") book.einstellungen.allgemein.entwicklermodus = false;
          if (mode === "late-binding") contact.telefonGruppenStand.uid = "changed-native-uid";
          if (mode === "late-contact") book.kontakte = book.kontakte.filter(value => value !== contact);
          if (mode === "late-edit") contact.vorname = "Edited fixture";
          explicitlyChangedBook = JSON.stringify(book);
        });
      });
    };
    let sequence = 0;
    async function rpc(method, params) {
      const invocation = (++sequence).toString(16).padStart(48, "0");
      await b.w.App.mcpRequest({ session: "a".repeat(48), invocation, message: { jsonrpc: "2.0", method,
        ...(!method.startsWith("notifications/") ? { id: sequence } : {}), params } });
      return b.messages.find(message => message.cmd === "mcp_antwort" && message.invocation === invocation)?.response;
    }
    await rpc("initialize", { protocolVersion: "2024-11-05", capabilities: {}, clientInfo: { name: "owned-group-diagnostics", version: "1" } });
    await rpc("notifications/initialized", {});
    const before = JSON.stringify(b.t.daten()), saves = b.saves().length;
    const response = (await rpc("tools/call", { name: "notes_contact_groups_diagnostics_read", arguments: { id: "local" } })).result;
    if (mode === "valid" || mode === "late-edit") {
      assert.equal(response.isError, false, JSON.stringify(response));
      assert.equal(response.structuredContent.diagnostics.stage, "groups");
      assert.equal(response.structuredContent.diagnostics.raw_count, 1);
      assert.ok(!JSON.stringify(response).includes("private-must-not-leak"));
      assert.ok(!JSON.stringify(response).includes(stand.uid));
    } else {
      assert.equal(response.isError, true, mode);
      assert.equal(response.structuredContent.code, mode === "source-changed" || mode.startsWith("late-") ? "source_changed" : "diagnostics_unavailable");
      assert.ok(!("diagnostics" in response.structuredContent), "Rejected diagnostic returned old source data");
    }
    assert.equal(requests.length, ["disabled", "old"].includes(mode) ? 0 : 1);
    assert.equal(JSON.stringify(b.t.daten()), explicitlyChangedBook ?? before, "Reading diagnostics changed contact content or pending intent");
    assert.equal(b.saves().length, saves, "Reading diagnostics created a book save");
    await tick();
  } finally { b.close(); }
}

// Exercise the separate WLAN/crash diagnostic's own book/epoch guard, not the
// contact-group tool. Each mode starts a fresh book and real RPC session.
async function runNotesBook(web, mode) {
  const b = await harness.exports.boot(web, { syncEpoch: "owned-epoch-original",
    notizen: [{ id: "fixture-note", titel: "Original fixture", text: "Synthetic only" }],
    einstellungen: { allgemein: { entwicklermodus: true } } });
  try {
    b.w.eval(fs.readFileSync(path.join(web, "mcp-protocol.js"), "utf8"));
    const peer = { device_id: device, fingerprint, state: "online_wifi", own_device: true, remote_own_device: true };
    const setPeer = () => b.w.App.telefonStand({ enabled: true, peers: [peer], kdeconnect: {} });
    setPeer();
    let sequence = 0;
    async function rpc(method, params) {
      const invocation = (++sequence).toString(16).padStart(48, "0");
      await b.w.App.mcpRequest({ session: "a".repeat(48), invocation, message: { jsonrpc: "2.0", method,
        ...(!method.startsWith("notifications/") ? { id: sequence } : {}), params } });
      const reply = b.messages.find(message => message.cmd === "mcp_antwort" && message.invocation === invocation);
      assert.ok(reply, "Every accepted diagnostic invocation must settle");
      return reply.response;
    }
    await rpc("initialize", { protocolVersion: "2024-11-05", capabilities: {}, clientInfo: { name: "owned-book-diagnostics", version: "1" } });
    await rpc("notifications/initialized", {});
    const original = b.t.daten(), originalEpoch = original.syncEpoch;
    assert.equal(originalEpoch, "owned-epoch-original");
    function change() {
      if (mode.startsWith("epoch-")) {
        b.t.daten().syncEpoch = "owned-epoch-replaced";
        b.t.daten().syncMetadaten.syncEpoch = "owned-epoch-replaced";
        assert.equal(b.t.daten(), original, "Epoch-only case must retain the book object");
      } else if (mode.startsWith("book-")) {
        const replacement = JSON.parse(JSON.stringify(original));
        replacement.notizen[0].titel = "Replacement fixture";
        b.w.App.init({ daten: replacement, neu: false, regional: { language: "en", timeZone: "UTC" } });
        setPeer();
        assert.notEqual(b.t.daten(), original, "Book-only case must replace the book object");
        assert.equal(b.t.daten().syncEpoch, originalEpoch, "Book-only case must retain the epoch");
      } else if (mode === "same-book-edit") {
        original.notizen[0].titel = "Edited fixture";
      }
    }
    const read = () => rpc("tools/call", { name: "notes_diagnostics_read", arguments: {} });
    async function pendingRead() {
      const count = b.messages.filter(message => message.cmd === "telefon_entwickler_diagnose").length;
      const pending = read();
      await tick();
      const requests = b.messages.filter(message => message.cmd === "telefon_entwickler_diagnose");
      assert.equal(requests.length, count + 1, "Exactly one native read");
      const native = requests.at(-1);
      assert.equal(native.kennung, device);
      return { pending, native };
    }
    function answer(native, marker) {
      b.w.App.telefonEntwicklerDiagnose({ requestId: native.requestId, kennung: device, ok: true,
        diagnose: { format: 1, app_version: marker, events: [], crash_report: { available: true, text: marker, truncated: false } } });
    }
    const first = await pendingRead();
    if (mode.endsWith("-before")) change();
    answer(first.native, "owned-old-diagnostic");
    // Synchronous change after the native callback but before the asynchronous
    // protocol completion exercises the second authorization, not the first.
    if (mode.endsWith("-after") || mode === "same-book-edit") change();
    const before = JSON.stringify(b.t.daten()), saves = b.saves().length;
    const response = (await first.pending).result;
    const rejected = mode.startsWith("epoch-") || mode.startsWith("book-");
    assert.equal(response.isError, rejected, mode);
    if (rejected) {
      assert.equal(response.structuredContent.code, "source_changed", mode);
      assert.ok(!JSON.stringify(response).includes("owned-old-diagnostic"), "Old diagnostic must not be returned");
    } else {
      assert.equal(response.structuredContent.diagnostics.app_version, "owned-old-diagnostic");
    }
    assert.equal(JSON.stringify(b.t.daten()), before, "Read must not modify the book");
    assert.equal(b.saves().length, saves, "Read must not save the book");
    // A fresh request in the new context must succeed, and a repeated old
    // callback must not satisfy the new native request.
    const second = await pendingRead();
    answer(first.native, "owned-duplicate-diagnostic");
    answer(second.native, "owned-current-diagnostic");
    const fresh = (await second.pending).result;
    assert.equal(fresh.isError, false, JSON.stringify(fresh));
    assert.equal(fresh.structuredContent.diagnostics.app_version, "owned-current-diagnostic");
    assert.equal(JSON.stringify(b.t.daten()), before);
    assert.equal(b.saves().length, saves);
  } finally { b.close(); }
}

(async () => {
  for (const web of harness.exports.roots) {
    for (const mode of ["valid", "disabled", "old", "source-changed", "bad-count", "wrong-uid", "fake-success",
      "late-source-changed", "late-epoch", "late-developer", "late-binding", "late-contact", "late-edit"]) await run(web, mode);
    console.log("MCP CONTACT GROUP DIAGNOSTICS PASS: " + web);
    for (const mode of ["valid", "epoch-before", "epoch-after", "book-before", "book-after", "same-book-edit"]) await runNotesBook(web, mode);
    console.log("MCP NOTES BOOK DIAGNOSTICS PASS: " + web);
  }
})().catch(error => { console.error(error); process.exitCode = 1; }).finally(() => clearTimeout(watchdog));
