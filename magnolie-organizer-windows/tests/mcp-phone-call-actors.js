"use strict";
const fs = require("node:fs"), path = require("node:path"), Module = require("node:module"), assert = require("node:assert/strict");
const file = path.join(__dirname, "desktop-state-regressions.js");
const harness = new Module(file, module); harness.filename = file; harness.paths = Module._nodeModulePaths(__dirname);
harness._compile(fs.readFileSync(file, "utf8").split("async function run(web)")[0] + "\nmodule.exports={boot,roots};", file);
const tick = () => new Promise(resolve => setImmediate(resolve));
const watchdog = setTimeout(() => { console.error("MCP phone call actors timed out"); process.exit(1); }, 30000);
(async () => {
  const races = ["late_report_after_cancel", "late_error_after_cancel", "stale_nonterminal_after_report", "stale_error_after_report"];
  const terminalWrites = ["write_after_report", "write_after_failure", "write_after_local_cancel",
    "write_other_report", "write_other_actor", "write_other_error", "write_other_outcome", "write_cancel_flag", "write_missing_receipt"];
  const progressRaces = ["phase_reorder","prepare_reorder","transport_reorder","phase_forward","prepare_forward","transport_forward", ...terminalWrites];
  const scenarios = ["success", "cancel_create", "cancel_start", "wrong_ref", "extra", "book_change", "draft", "session_close", ...races, ...progressRaces];
  const selected = process.env.MAGNOLIE_CALL_RACE_CASE;
  if (selected) assert.ok(scenarios.includes(selected), "unknown scenario");
  for (const web of harness.exports.roots) for (const scenario of selected ? [selected] : scenarios) {
    const b = await harness.exports.boot(web, {});
    try {
      if (b.saves().length) b.ack(); await tick(); b.w.eval(fs.readFileSync(path.join(web, "mcp-protocol.js"), "utf8"));
      const target = { peer_id: "11111111-1111-4111-8111-111111111111", fingerprint: "ABCD-1234-5678-90EF" }, source = "a".repeat(64);
      const reference = "22222222-2222-4222-8222-222222222222", actorId = "33333333-3333-4333-8333-333333333333", token = "b".repeat(64);
      const requests = [], heldStatus = []; let sequence = 0, held, operation, command, reported = false, holdStatus = false;
      const native = (phase = reported ? "reported" : "awaiting_phone") => {
        const result = phase === "reported" ? { state: "submitted", error: "none", occurred_ms: Date.now(),
          ...(command === "dial" ? { client_ref: operation } : { command_ref: operation, call_ref: reference }) } : null;
        if (result && scenario === "wrong_ref") (command === "dial" ? result.client_ref = b.w.crypto.randomUUID() : result.command_ref = b.w.crypto.randomUUID());
        if (result && scenario === "extra") result.private_unrequested = "must not pass";
        return { actor_id: actorId, operation_id: operation, command, phase, dispatch_started: phase !== "reserved", transport_dispatched: phase !== "reserved",
          receipt_persisted: phase !== "reserved", phone_result_received: result !== null, phone_result: result,
          cancel_requested: phase === "cancelled", remote_recall_confirmed: false, native_outcome_unknown: phase === "cancelled", error_code: phase === "cancelled" ? "cancelled" : "none" };
      };
      const progress = progressRaces.includes(scenario), initialPhase = scenario.startsWith("transport") ? "awaiting_phone" : "dispatching";
      const progressSnapshot = (phase, receipt, sent) => ({...native(phase), dispatch_started:phase === "awaiting_phone" || phase === "reported", receipt_persisted:receipt, transport_dispatched:sent});
      const answerStatus = (message, snapshot) => b.w.App.telefonMcpErgebnis({requestId:message.requestId,ok:true,callActor:snapshot});
      const reply = message => {
        const action = message.request.action;
        b.w.App.telefonMcpErgebnis({ requestId: message.requestId, ok: true,
          ...(action === "call_actor_create" ? { callActorHandle: { actor_id: actorId, owner_token: token } } : {}),
          callActor: progress && action === "call_actor_start" ? progressSnapshot(initialPhase, initialPhase === "awaiting_phone", false) : native(action === "call_actor_cancel" ? "cancelled" : action === "call_actor_create" ? "reserved" : undefined) });
      };
      const post = b.w.webkit.messageHandlers.regression.postMessage;
      b.w.webkit.messageHandlers.regression.postMessage = text => {
        post(text); const message = JSON.parse(text); if (message.cmd !== "telefon_mcp") return;
        const request = message.request; requests.push(request);
        if (request.action === "call_context_read") {
          queueMicrotask(() => b.w.App.telefonMcpErgebnis({ requestId: message.requestId, ok: true, callContext: {
            ...target, source_revision: source, transport: "wifi", permissions: { dial_request: true, incoming_call_state: true, answer_call: true, end_call: true },
            call: { call_ref: reference, revision: "9007199254740993", state: "ringing", direction: "incoming", phone_occurred_ms: Date.now(), native_received_ms: Date.now(),
              observation: "authenticated_session_event", scope: "shared_call_state", phone_status_queried: false }, phone_status_queried: false, persisted: false } })); return;
        }
        if (request.action === "call_actor_create") { operation = request.operationId; command = request.command; reported = false; }
        if (request.action === "call_actor_create" && ["cancel_create", "session_close"].includes(scenario) || request.action === "call_actor_start" && scenario === "cancel_start") { held = message; return; }
        if (holdStatus && request.action === "call_actor_status") { heldStatus.push(message); return; }
        queueMicrotask(() => reply(message));
      };
      async function rpc(method, params, session = "a".repeat(48)) {
        const invocation = (++sequence).toString(16).padStart(48, "0");
        await b.w.App.mcpRequest({ session, invocation, message: { jsonrpc: "2.0", method, ...(!method.startsWith("notifications/") ? { id: sequence } : {}), params } });
        return b.messages.find(message => message.cmd === "mcp_antwort" && message.invocation === invocation)?.response;
      }
      const call = async (name, args, session) => (await rpc("tools/call", { name, arguments: args }, session)).result;
      const ok = value => { assert.equal(value?.isError, false, scenario + JSON.stringify(value)); return value.structuredContent; };
      for (const session of ["a".repeat(48), "b".repeat(48)]) {
        await rpc("initialize", { protocolVersion: "2024-11-05", capabilities: {}, clientInfo: { name: "owned-call-actor", version: "1" } }, session);
        await rpc("notifications/initialized", {}, session);
      }
      const before = JSON.stringify(b.t.daten()), saves = b.saves().length;
      const context = ok(await call("organizer_phone_call_read", target)); assert.equal(context.call.revision, "9007199254740993"); assert.equal(context.phone_status_queried, false);
      if (scenario === "draft") { b.t.oeffneTerminBlatt(null, "2026-10-20"); b.input("#tb-titel", "Owned current draft"); }
      for (const action of scenario === "success" ? ["dial", "answer", "end"] : ["dial"]) {
        const args = { ...target, expected_source_revision: source, command_id: b.w.crypto.randomUUID(), command: action,
          ...(action === "dial" ? { to: "+49301234567" } : { call_ref: reference, expected_call_revision: context.call.revision }) };
        const started = await call("organizer_phone_call_command_start", args);
        if (scenario === "draft") { assert.equal(started.structuredContent.code, "editor_busy"); assert.ok(!requests.some(value => value.action === "call_actor_create")); continue; }
        let state = ok(started); const id = state.operation_id;
        assert.equal((await call("organizer_phone_call_command_status", { operation_id: id }, "b".repeat(48))).structuredContent.code, "not_found");
        for (let n = 0; n < 100 && !held && !requests.some(value => value.action === "call_actor_start" && value.actorId === actorId); n++) await tick();
        if (["cancel_create", "cancel_start", "session_close"].includes(scenario)) {
          for (let n = 0; n < 100 && !held; n++) await tick(); assert.ok(held);
          b.t.oeffneTerminBlatt(null, "2026-10-20"); b.input("#tb-titel", "Owned late call draft");
          if (scenario === "session_close") b.w.App.mcpClose("a".repeat(48));
          else { state = ok(await call("organizer_phone_call_command_cancel", { operation_id: id })); assert.equal(state.phase, "cancelled"); }
          reply(held); await tick(); await tick();
          assert.equal(b.w.document.querySelector("#tb-titel").value, "Owned late call draft");
          assert.ok(requests.some(value => value.action === "call_actor_cancel" && value.ownerToken === token));
          if (scenario !== "cancel_start") assert.ok(!requests.some(value => value.action === "call_actor_start"));
          continue;
        }
        if (progress) {
          await tick(); await tick();
          holdStatus = true;
          const status = () => call("organizer_phone_call_command_status", {operation_id:id});
          const waitHeld = async count => {
            for(let n=0;n<100 && heldStatus.length<count;n++) await tick();
            assert.equal(heldStatus.length,count,"status RPC did not reach native bridge");
          };
          const first = status(); await waitHeld(1);
          const second = status(); await waitHeld(2);
          if (terminalWrites.includes(scenario)) {
            const cancel = scenario === "write_after_local_cancel";
            const snapshot = ["write_after_failure", "write_other_error"].includes(scenario)
              ? {...native("failed"), transport_dispatched:false, native_outcome_unknown:true, error_code:"source_changed"}
              : progressSnapshot(cancel ? "awaiting_phone" : "reported", true, false);
            answerStatus(heldStatus[0], snapshot);
            let beforeWrite = ok(await first);
            assert.equal(beforeWrite.phase, snapshot.phase);
            assert.equal(beforeWrite.transport_dispatched, false);
            if (cancel) {
              beforeWrite = ok(await call("organizer_phone_call_command_cancel", {operation_id:id}));
              assert.equal(beforeWrite.phase, "cancelled");
              assert.equal(beforeWrite.cancel_requested, true);
            }
            const lateWrite = {...snapshot, transport_dispatched:true};
            if (scenario === "write_other_report") lateWrite.phone_result = {...snapshot.phone_result, occurred_ms:snapshot.phone_result.occurred_ms + 1};
            if (scenario === "write_other_actor") lateWrite.actor_id = b.w.crypto.randomUUID();
            if (scenario === "write_other_error") lateWrite.error_code = "native_timeout_after_dispatch";
            if (scenario === "write_other_outcome") lateWrite.native_outcome_unknown = true;
            if (scenario === "write_cancel_flag") lateWrite.cancel_requested = true;
            if (scenario === "write_missing_receipt") lateWrite.receipt_persisted = false;
            answerStatus(heldStatus[1], lateWrite);
            const confirmed = ["write_after_report", "write_after_failure"].includes(scenario);
            const expected = JSON.parse(JSON.stringify({...beforeWrite, transport_dispatched:confirmed}));
            assert.deepEqual(JSON.parse(JSON.stringify(ok(await second))), expected);
            assert.deepEqual(JSON.parse(JSON.stringify(ok(await status()))), expected);
            assert.equal(heldStatus.length, 2);
            assert.equal(requests.filter(value => value.action === "call_actor_cancel").length, cancel ? 1 : 0);
            continue;
          }
          const old = progressSnapshot(initialPhase, initialPhase === "awaiting_phone", false);
          const next = progressSnapshot(scenario.startsWith("prepare") ? "dispatching" : "awaiting_phone", true, !scenario.startsWith("prepare"));
          const reverse = scenario.endsWith("_reorder");
          let final;
          if(reverse){
            answerStatus(heldStatus[1],next); const newest=ok(await second); assert.equal(newest.phase,next.phase);
            answerStatus(heldStatus[0],old); final=ok(await first);
          }else{
            answerStatus(heldStatus[0],old); ok(await first);
            answerStatus(heldStatus[1],next); final=ok(await second);
          }
          for(const key of ["phase","dispatch_started","receipt_persisted","transport_dispatched","phone_result_received"])
            assert.equal(final[key],next[key],"MCP NONTERMINAL REGRESSION: "+scenario+" "+key);
          const terminal=status(); await waitHeld(3);
          answerStatus(heldStatus[2],progressSnapshot("reported",true,true));
          const finished=ok(await terminal); assert.equal(finished.phase,"reported"); assert.equal(finished.phone_result.client_ref,operation);
          assert.equal(requests.filter(value=>value.action==="call_actor_start").length,1);
          assert.equal(requests.filter(value=>value.action==="call_actor_cancel").length,0);
          continue;
        }
        for (let n = 0; n < 100 && state.phase !== "awaiting_phone"; n++) { await tick(); state = ok(await call("organizer_phone_call_command_status", { operation_id: id })); }
        assert.equal(state.phase, "awaiting_phone", JSON.stringify(state)); assert.equal(state.phone_result_received, false);
        if (races.includes(scenario)) {
          holdStatus = true;
          const status = () => call("organizer_phone_call_command_status", { operation_id: id });
          const waitHeld = async count => {
            for (let n = 0; n < 100 && heldStatus.length < count; n++) await tick();
            assert.equal(heldStatus.length, count, "status RPC did not reach native bridge");
          };
          const first = status(); await waitHeld(1);
          const cancelling = scenario.endsWith("_cancel");
          if (cancelling) {
            state = ok(await call("organizer_phone_call_command_cancel", { operation_id: id }));
            assert.equal(state.phase, "cancelled");
          } else {
            const second = status(); await waitHeld(2);
            reported = true; reply(heldStatus[1]);
            state = ok(await second); assert.equal(state.phase, "reported");
            assert.equal(state.phone_result.client_ref, operation);
          }
          if (scenario.includes("_error_")) {
            b.w.App.telefonMcpErgebnis({ requestId: heldStatus[0].requestId, ok: false, code: "native_operation_failed" });
          } else {
            reported = cancelling; reply(heldStatus[0]);
          }
          const late = ok(await first);
          assert.equal(late.phase, state.phase, "MCP TERMINAL REGRESSION: " + scenario);
          assert.deepEqual(JSON.parse(JSON.stringify(late)), JSON.parse(JSON.stringify(state)));
          assert.deepEqual(JSON.parse(JSON.stringify(ok(await status()))), JSON.parse(JSON.stringify(state)));
          assert.equal(heldStatus.length, cancelling ? 1 : 2);
          assert.equal(requests.filter(value => value.action === "call_actor_cancel").length, cancelling ? 1 : 0);
          continue;
        }
        if (scenario === "book_change") b.w.App.init({ daten: JSON.parse(JSON.stringify(b.t.daten())), neu: false, regional: { language: "en", timeZone: "UTC" } });
        reported = true; state = ok(await call("organizer_phone_call_command_status", { operation_id: id }));
        if (["wrong_ref", "extra", "book_change"].includes(scenario)) {
          assert.equal(state.phase, "failed"); assert.equal(state.error_code, scenario === "book_change" ? "source_changed" : "invalid_result");
        } else {
          assert.equal(state.phase, "reported"); assert.equal(state.phone_result_received, true); assert.equal(state.receipt_persisted, true);
          assert.equal(state.remote_recall_confirmed, false); assert.ok(!JSON.stringify(state).includes(token));
        }
      }
      if (scenario !== "book_change") { assert.equal(JSON.stringify(b.t.daten()), before); assert.equal(b.saves().length, saves); }
      console.log("MCP CALL ACTOR PASS: " + scenario + " " + web);
    } finally { b.close(); }
  }
})().catch(error => { console.error(error); process.exitCode = 1; }).finally(() => clearTimeout(watchdog));
