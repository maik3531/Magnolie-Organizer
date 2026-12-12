"use strict";
const fs=require("node:fs"),path=require("node:path");
async function check(source, protocol, addition) {
  const marker = "    job.native = kopie(value); job.phase = value.phase; job.error = value.error_code;";
  const begin = "  const mcpTelefonAnrufLaeufe = new Map();", end = "  const mcpNotesActorLaeufe = new Map();";
  const start = source.indexOf(begin), finish = source.indexOf(end, start);
  if (start < 0 || finish < 0) throw Error("Call actor block missing");
  const block = source.slice(start, finish);
  if (block.split(marker).length !== 2) throw Error("Call actor marker not unique");
  const proto = new Function("window", protocol + "\nreturn window.MagnolieMcp;")({});
  const peer = "11111111-1111-4111-8111-111111111111", actor = "33333333-3333-4333-8333-333333333333", cmd = "22222222-2222-4222-8222-222222222222";
  const native = (phase, flags = {}) => ({
    actor_id:actor, operation_id:cmd, command:"dial", phase,
    dispatch_started:phase === "awaiting_phone" || phase === "reported",
    transport_dispatched:false, receipt_persisted:phase === "awaiting_phone" || phase === "reported",
    phone_result_received:phase === "reported", phone_result:phase === "reported" ? {state:"submitted",error:"none",occurred_ms:1000,client_ref:cmd} : null,
    cancel_requested:false,remote_recall_confirmed:false,native_outcome_unknown:false,error_code:"none",...flags
  });
  const slow = native("dispatching"), prepared = native("dispatching",{receipt_persisted:true}), claimed = native("awaiting_phone"), sent = native("awaiting_phone",{transport_dispatched:true});
  const specs = [
    ["phase_reorder",slow,slow,sent,true],
    ["prepare_reorder",slow,slow,prepared,true],
    ["transport_reorder",claimed,claimed,sent,true],
    ["phase_forward",slow,slow,sent,false],
    ["prepare_forward",slow,slow,prepared,false],
    ["transport_forward",claimed,claimed,sent,false],
    ["equal_repeat",sent,sent,sent,true],
    ["terminal_report",sent,sent,native("reported",{transport_dispatched:true}),false],
    ["native_failure",slow,slow,native("failed",{error_code:"source_changed"}),false],
    ["foreign_old_receipt",slow,{...slow,actor_id:"44444444-4444-4444-8444-444444444444"},prepared,true],
    ["malformed_old_receipt",slow,{...slow,unexpected:true},prepared,true]
  ];
  const results = [];
  for (const mode of ["original","candidate"]) for (const [name,initial,earlier,later,reversed] of specs) {
    const queue=[], book={data:"unchanged"}, owner={}, id="a".repeat(48);
    class Controller { constructor(){this.signal={aborted:false}} abort(){this.signal.aborted=true} }
    const clone = v=>JSON.parse(JSON.stringify(v));
    const bridge = (cmd, payload) => new Promise(resolve=>{if(payload.request.action==="call_actor_cancel") resolve({ok:true}); else queue.push({resolve,request:payload.request});});
    const actorBlock = mode==="original" ? block : block.replace(marker,addition+marker);
    const exposed = new Function("MagnolieMcp","kopie","DATEN","gesperrt","mcpNativeAufruf","AbortController","mcpEditorPruefen",
      actorBlock+"\nreturn {jobs:mcpTelefonAnrufLaeufe,tools:mcpTelefonAnrufWerkzeuge};")(proto,clone,book,false,bridge,Controller,()=>{});
    const job={id,owner,peer,fingerprint:"ABCD-1234-5678-90EF",commandId:cmd,command:"dial",callRef:"",book,expires:Date.now()+10000,controller:new Controller(),phase:initial.phase,error:"none",unknown:false,dispatched:true,handle:{actor_id:actor,owner_token:"b".repeat(64)},native:clone(initial)};
    exposed.jobs.set(id,job);
    const status=exposed.tools(owner).find(x=>x.name==="organizer_phone_call_command_status");
    const a=status.call({operation_id:id},new Controller().signal), b=status.call({operation_id:id},new Controller().signal);
    if(queue.length!==2 || queue.some(x=>x.request.actorId!==actor||x.request.ownerToken!=="b".repeat(64))) throw Error("RPC bridge identity not held");
    const deliver=(i,v)=>queue[i].resolve({ok:true,callActor:clone(v)});
    let latest, final;
    if(reversed){deliver(1,later);latest=await b;deliver(0,earlier);final=await a;}
    else{deliver(0,earlier);await a;deliver(1,later);final=await b;latest=final;}
    const bad=name==="foreign_old_receipt"||name==="malformed_old_receipt";
    const pass=bad ? final.phase==="failed"&&final.error_code==="invalid_result" : ["phase","dispatch_started","transport_dispatched","receipt_persisted","phone_result_received","error_code"].every(k=>final[k]===later[k]);
    if(book.data!=="unchanged" || queue.length!==2) throw Error("unexpected mutation or extra status");
    results.push({mode,name,pass,expectedPhase:bad?"failed":later.phase,actualPhase:final.phase,expectedReceipt:later.receipt_persisted,actualReceipt:final.receipt_persisted,expectedTransport:later.transport_dispatched,actualTransport:final.transport_dispatched});
  }
  return results;
}
const addition="    // Native status snapshots can arrive out of order. Within the same\n    // actor, nonterminal phases and these three receipt flags only advance.\n    // Validate identity and shape above even for an older snapshot.\n    const phases = [\"reserved\", \"dispatching\", \"awaiting_phone\"];\n    const previous = job.native;\n    const beforePhase = phases.indexOf(previous?.phase), afterPhase = phases.indexOf(value.phase);\n    if (beforePhase >= 0 && afterPhase >= 0 &&\n        (afterPhase < beforePhase || [\"dispatch_started\", \"receipt_persisted\", \"transport_dispatched\"]\n          .some(flag => previous[flag] && !value[flag]))) return;\n";
(async()=>{for(const root of ["magnolie-organizer/web","magnolie-organizer-windows/app/web"]){const results=await check(fs.readFileSync(path.join(root,"anwendung.js"),"utf8"),fs.readFileSync(path.join(root,"mcp-protocol.js"),"utf8"),addition);console.log(JSON.stringify({root,results},null,2));if(!results.every(r=>r.pass===(r.mode==="candidate"||!["phase_reorder","prepare_reorder","transport_reorder"].includes(r.name))))process.exitCode=1;}})().catch(e=>{console.error(e);process.exitCode=1;});
