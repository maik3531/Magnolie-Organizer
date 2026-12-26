"use strict";
const fs = require("node:fs"), path = require("node:path"), Module = require("node:module"), assert = require("node:assert/strict");
const file = path.join(__dirname, "desktop-state-regressions.js");
const harness = new Module(file, module); harness.filename = file; harness.paths = Module._nodeModulePaths(__dirname);
harness._compile(fs.readFileSync(file, "utf8").split("async function run(web)")[0] + "\nmodule.exports={boot,roots};", file);
const tick = () => new Promise(resolve => setImmediate(resolve));
const watchdog = setTimeout(() => { console.error("MCP KDE pairing jobs timed out"); process.exit(1); }, 15000);
(async () => {
  for (const web of harness.exports.roots) {
    for (const mode of ["close", "timeout", "unsupported", "false_persistence", "race_paired_failed", "race_paired_pending", "race_failed_paired", "race_wrong_pin", "race_paired_invalid", "race_pending_paired", "race_local", "race_remote", "boundary_start", "boundary_duplicate", "boundary_conflicting", "page_exact_100", "page_exact_101", "page_wrong_pin", "page_unpaired", "page_wrong_id", "page_pending", "page_missing", "boundary_pending", "boundary_attempt", "boundary_fingerprint", "boundary_invalid"]) {
      const b = await harness.exports.boot(web, {});
      try {
        if (b.saves().length) b.ack(); await tick();
        b.w.eval(fs.readFileSync(path.join(web, "mcp-protocol.js"), "utf8"));
        const hash = "a".repeat(64), owner = "a".repeat(48);
        const state = { revision: hash, integration: "direct", running: true, owned_listener: true, listening: true, listen_port: 1716, local_id: "owned-local", local_fingerprint: hash,
          error_present: false, capabilities: { refresh: true, pairing: true, remove: true, receive_preferences: false }, peers: [], candidates: [],
          pending: [{ id: "owned-candidate", name: "Owned candidate", fingerprint: hash, attempt_id: "owned-attempt", code: "12345678", expires_ms: 1900000000000, local_confirmed: false, remote_confirmed: false }] };
        let sequence = 0, held;
        const reads = [];
        const post = b.w.webkit.messageHandlers.regression.postMessage;
        b.w.webkit.messageHandlers.regression.postMessage = text => {
          post(text); const message = JSON.parse(text);
          if (message.cmd !== "kde_mcp") return;
          held = message;
          if (message.request.action === "read") reads.push(message);
          if (mode === "unsupported") b.w.App.kdeMcpErgebnis({ requestId: message.requestId, ok: false, code: "unsupported_feature" });
          if (mode === "false_persistence") b.w.App.kdeMcpErgebnis({ requestId: message.requestId, ok: true, status: state, action: message.request.action, localVerified: true, persisted: true, pairedVerified: false, deliveryConfirmed: false });
        };
        async function rpc(method, params, session = owner) {
          const invocation = (++sequence).toString(16).padStart(48, "0");
          await b.w.App.mcpRequest({ session, invocation, message: { jsonrpc: "2.0", method, ...(!method.startsWith("notifications/") ? { id: sequence } : {}), params } });
          return b.messages.find(message => message.cmd === "mcp_antwort" && message.invocation === invocation).response;
        }
        const call = async (name, args, session) => (await rpc("tools/call", { name, arguments: args }, session)).result;
        const ok = result => { assert.equal(result?.isError, false, JSON.stringify(result)); return result.structuredContent; };
        const initialize = async session => { await rpc("initialize", { protocolVersion: "2024-11-05", capabilities: {}, clientInfo: { name: "owned-kde-job", version: "1" } }, session); await rpc("notifications/initialized", {}, session); };
        await initialize(owner);
        const before = JSON.stringify(b.t.daten()), saves = b.saves().length;
        const job = ok(await call("organizer_kde_pairing_begin", { action: "begin", expected_revision: hash, candidate_id: "owned-candidate", source_token: hash }));
        await tick(); assert.ok(held, "Begin did not dispatch the actual native request");
        if (mode === "timeout") for (const timer of b.timers.filter(timer => timer.delay === 25000)) timer.fn();
        if (mode.startsWith("race_")) {
          const reply = (message, snapshot) => b.w.App.kdeMcpErgebnis({ requestId: message.requestId, ok: true, status: snapshot, action: message.request.action, localVerified: true, persisted: false, pairedVerified: false, deliveryConfirmed: false });
          const start = held; reply(start, state); await tick();
          const paired = { ...state, pending: [], peers: [{ id: "owned-candidate", name: "Owned candidate", fingerprint: hash, paired: true, reachable: true, type: "phone" }] };
          const failed = { ...state, pending: [] };
          const pending = { ...state, pending: state.pending.map(item => ({ ...item, local_confirmed: true })) };
          const wrongPin = { ...paired, peers: paired.peers.map(peer => ({ ...peer, fingerprint: "b".repeat(64) })) };
          const snapshots = ({
            race_local: [{ ...pending, revision: "c".repeat(64) }, state, "pending"],
            race_remote: [{ ...state, revision: "d".repeat(64), pending: [{ ...state.pending[0], remote_confirmed: true }] }, state, "pending"],
            race_paired_failed: [paired, failed, "paired"], race_paired_pending: [paired, pending, "paired"],
            race_failed_paired: [failed, paired, "failed"], race_wrong_pin: [wrongPin, paired, "failed"],
            race_paired_invalid: [paired, {}, "paired"], race_pending_paired: [pending, paired, "pending"]
          })[mode];
          const args = { operation_id: job.operation_id };
          const older = call("organizer_kde_pairing_status", args);
          await tick();
          const newer = call("organizer_kde_pairing_status", args);
          await tick(); assert.equal(reads.length, 2, "Two actual pending status reads required");
          reply(reads[1], snapshots[0]); const first = ok(await newer);
          assert.equal(first.phase, snapshots[2]);
          reply(reads[0], snapshots[1]); const second = ok(await older);
          if (mode === "race_local" || mode === "race_remote") {
            assert.equal(first.paired_verified, false);
            assert.equal(first.state.pending[0].local_confirmed, mode === "race_local");
            assert.equal(first.state.pending[0].remote_confirmed, mode === "race_remote");
            assert.equal(first.state.revision, snapshots[0].revision);
            assert.equal(JSON.stringify(second), JSON.stringify(first), "Stale pending reply replaced confirmed progress");
            const next = call("organizer_kde_pairing_status", args);
            await tick(); assert.equal(reads.length, 3);
            reply(reads[2], { ...snapshots[0], revision: "e".repeat(64), peers: paired.peers });
            const refreshed = ok(await next);
            assert.equal(refreshed.phase, "pending"); assert.equal(refreshed.paired_verified, false);
            assert.equal(refreshed.state.revision, "e".repeat(64)); assert.equal(refreshed.state.peer_total, 1);
          } else if (first.phase === "pending") {
            assert.equal(second.phase, "paired"); assert.equal(second.paired_verified, true);
          } else {
            assert.equal(JSON.stringify(second), JSON.stringify(first), "Late response must not replace terminal phase, error or state");
            const final = ok(await call("organizer_kde_pairing_status", args));
            assert.equal(JSON.stringify(final), JSON.stringify(first)); assert.equal(reads.length, 2);
          }
        } else if (mode.startsWith("boundary_")) {
          const send = (message, snapshot) => b.w.App.kdeMcpErgebnis({
            requestId: message.requestId, ok: true, status: snapshot, action: message.request.action,
            localVerified: true, persisted: false, pairedVerified: false, deliveryConfirmed: false
          });
          const initial = { ...state.pending[0], remote_confirmed: true };
          const others = Array.from({length: 100}, (_, i) => ({ ...initial, id: "other-" + i, attempt_id: "unrelated-" + i }));
          const begin = mode === "boundary_start" ? { ...state, pending: [...others, initial] }
            : mode === "boundary_duplicate" ? { ...state, pending: [initial, ...others, { ...initial, attempt_id: "another" }] }
            : mode === "boundary_conflicting" ? { ...state, pending: [initial] } : state;
          send(held, begin); await tick();
          const args = { operation_id: job.operation_id };
          const poll = async (snapshot) => {
            const index = reads.length;
            const reading = call("organizer_kde_pairing_status", args);
            await tick();
            assert.equal(reads.length, index + 1);
            send(reads[index], snapshot);
            return await reading;
          };
          const target = { ...state.pending[0], local_confirmed: true };
          const prefix = Array.from({length: 100}, (_, i) => ({
            ...target, id: "a" + i.toString().padStart(3, "0"), attempt_id: "other-" + i
          }));
          const paired = { id: target.id, name: target.name, type: "phone", fingerprint: target.fingerprint,
            paired: true, reachable: false };
          if (mode === "boundary_duplicate") {
            const reading = call("organizer_kde_pairing_status", args);
            await tick();
            if (reads.length) send(reads[0], state);
            const result = ok(await reading);
            assert.equal(result.phase, "failed", "Ambiguous pairing start accepted");
            assert.equal(result.error_code, "source_changed"); assert.equal(reads.length, 0);
          } else if (mode === "boundary_start" || mode === "boundary_conflicting") {
            const reading = call("organizer_kde_pairing_status", args);
            await tick();
            if (reads.length) send(reads[0], { ...state, revision: "f".repeat(64), pending: [target] });
            const result = ok(await reading);
            assert.equal(result.phase, "pending", "Pairing start lost beyond page");
            assert.equal(result.paired_verified, false); assert.equal(reads.length, 1);
            assert.equal(result.state.revision, hash, "Conflicting reply replaced prior status");
            if (mode === "boundary_start") {
              assert.equal(result.state.pending_total, 101); assert.equal(result.state.next_offset, 100);
              assert.equal(result.state.pending.length, 100);
              assert.ok(!result.state.pending.some(x => x.id === target.id));
            } else {
              assert.equal(result.state.pending[0].local_confirmed, false);
              assert.equal(result.state.pending[0].remote_confirmed, true);
            }
            const refreshed = ok(await poll({ ...state, pending: [initial], revision: "d".repeat(64) }));
            assert.equal(refreshed.state.revision, "d".repeat(64));
            assert.equal(refreshed.state.pending[0].remote_confirmed, true);
          } else if (mode === "boundary_invalid") {
            const bad = await poll({...state, peers: [paired], pending: [...prefix, {...target, expires_ms: -1}]});
            assert.equal(bad.isError, true);
            assert.equal(bad.structuredContent.code, "invalid_result");
            const retry = ok(await poll({...state, pending: [target]}));
            assert.equal(retry.phase, "pending"); assert.equal(retry.paired_verified, false);
            assert.equal(retry.state.pending[0].local_confirmed, true);
          } else if (mode === "boundary_pending") {
            const pending = ok(await poll({...state, peers: [paired], pending: [...prefix, target]}));
            assert.equal(pending.phase, "pending"); assert.equal(pending.paired_verified, false);
            assert.equal(pending.state.pending_total, 101); assert.equal(pending.state.next_offset, 100);
            assert.equal(pending.state.pending.length, 100);
            assert.equal(pending.state.pending.some(x => x.id === target.id), false);
            const done = ok(await poll({...state, peers: [paired], pending: []}));
            assert.equal(done.phase, "paired"); assert.equal(done.paired_verified, true);
          } else {
            const replacement = mode === "boundary_attempt" ? {...target, attempt_id:"other-attempt"} :
              {...target, fingerprint:"b".repeat(64)};
            const gone = ok(await poll({...state, pending:[replacement]}));
            assert.equal(gone.phase, "failed"); assert.equal(gone.paired_verified, false);
            assert.equal(gone.error_code, "pairing_no_longer_pending");
          }
        } else if (mode.startsWith("page_")) {
          const reply = (message, snapshot) => b.w.App.kdeMcpErgebnis({ requestId: message.requestId, ok: true, status: snapshot, action: message.request.action, localVerified: true, persisted: false, pairedVerified: false, deliveryConfirmed: false });
          reply(held, state); await tick();
          const target = { id: "owned-candidate", name: "Owned candidate", fingerprint: hash, paired: true, reachable: false, type: "phone" };
          // Native direct backends sort the full known peer list by ID.
          const prefix = Array.from({ length: mode === "page_exact_100" ? 99 : 100 }, (_, i) => ({ ...target, id: "a" + String(i).padStart(3, "0"), fingerprint: "c".repeat(64) }));
          const tail = ({
            page_wrong_pin: { ...target, fingerprint: "b".repeat(64) },
            page_unpaired: { ...target, paired: false },
            page_wrong_id: { ...target, id: "z-other" },
            page_missing: null
          })[mode];
          const peers = prefix.concat(mode === "page_missing" ? [] : [tail || target]);
          const poll = call("organizer_kde_pairing_status", { operation_id: job.operation_id });
          await tick(); assert.equal(reads.length, 1);
          reply(reads[0], { ...state, peers, pending: mode === "page_pending" ? state.pending : [] });
          const observed = ok(await poll), phase = ["page_exact_100", "page_exact_101"].includes(mode) ? "paired" : mode === "page_pending" ? "pending" : "failed";
          assert.equal(observed.phase, phase);
          assert.equal(observed.paired_verified, phase === "paired");
          assert.equal(observed.state.peer_total, peers.length);
          assert.equal(observed.state.peers.length, Math.min(100, peers.length));
          assert.equal(observed.state.next_offset, peers.length > 100 ? 100 : undefined);
        } else if (mode === "close") {
          const toast = b.w.document.querySelector("#zettel").textContent;
          b.w.App.mcpClose(owner); await tick();
          b.w.App.kdeMcpErgebnis({ requestId: held.requestId, ok: true, status: state, action: held.request.action, localVerified: true, persisted: false, pairedVerified: false, deliveryConfirmed: false });
          await tick(); await initialize(owner);
          const result = await call("organizer_kde_pairing_status", { operation_id: job.operation_id });
          assert.equal(result.isError, true); assert.equal(result.structuredContent.code, "not_found");
          assert.equal(b.w.document.querySelector("#zettel").textContent, toast); assert.equal(b.w.document.querySelectorAll(".eingabe-schleier").length, 0);
        } else {
          let result;
          for (let i = 0; i < 50; i++) {
            await tick(); result = ok(await call("organizer_kde_pairing_status", { operation_id: job.operation_id }));
            if (result.phase !== "dispatching") break;
          }
          assert.equal(result.phase, "failed");
          assert.equal(result.error_code, ({ timeout: "native_timeout", unsupported: "unsupported_feature", false_persistence: "invalid_result" })[mode]);
          assert.equal(result.native_outcome_unknown, mode !== "unsupported"); assert.equal(result.paired_verified, false);
        }
        assert.equal(JSON.stringify(b.t.daten()), before); assert.equal(b.saves().length, saves);
      } finally { b.close(); }
    }
    console.log("MCP KDE PAIR JOB PASS: asynchronous dispatch, session cleanup, ignored late replies, timeout uncertainty, unsupported and invalid-store receipts " + web);
  }
})().catch(error => { console.error(error); process.exitCode = 1; }).finally(() => clearTimeout(watchdog));
