"use strict";
// Usage: node 192-call-terminal-probe.cjs <anwendung.js> <mcp-protocol.js>
const fs=require("node:fs");
async function probe(source, protocol) {
  const start=source.indexOf("  const mcpTelefonAnrufLaeufe = new Map();");
  const end=source.indexOf("  const mcpNotesActorLaeufe = new Map();",start);
  if(start<0||end<=start)throw Error("actor source boundaries");
  const part=source.slice(start,end);
  const mcp=new Function("window",protocol+"\nreturn window.MagnolieMcp;")({});
  class Controller { constructor(){this.signal={aborted:false}} abort(){this.signal.aborted=true} }
  const actor="33333333-3333-4333-8333-333333333333",commandId="22222222-2222-4222-8222-222222222222",id="a".repeat(48),owner="b".repeat(48),peer="11111111-1111-4111-8111-111111111111";
  const value=(phase="awaiting_phone")=>({actor_id:actor,operation_id:commandId,command:"dial",phase,dispatch_started:true,transport_dispatched:true,receipt_persisted:true,phone_result_received:phase==="reported",phone_result:phase==="reported"?{state:"submitted",error:"none",occurred_ms:1,client_ref:commandId}:null,cancel_requested:false,remote_recall_confirmed:false,native_outcome_unknown:false,error_code:"none"});
  const make=()=>{
    const book={},state={book}, pending=[];let stops=0;
    const native=(_cmd,{request})=>{
      if(request.action==="call_actor_cancel"){stops++;return Promise.resolve({ok:true});}
      if(request.action!=="call_actor_status")throw Error("unexpected bridge action");
      return new Promise((resolve,reject)=>pending.push({resolve,reject}));
    };
    const f=new Function("MagnolieMcp","AbortController","kopie","mcpNativeAufruf","book",`let DATEN=book, gesperrt=false;\n${part}\nreturn {tools:mcpTelefonAnrufWerkzeuge, jobs:mcpTelefonAnrufLaeufe, schema:mcpTelefonAnrufSchema, changeBook:()=>{DATEN={}}};`);
    const product=f(mcp,Controller,x=>JSON.parse(JSON.stringify(x)),native,book);
    const job={id,owner,peer,commandId,command:"dial",callRef:"",fingerprint:"ABCD-1234-5678-90EF",book,expires:Date.now()+10000,controller:new Controller(),phase:"awaiting_phone",error:"none",unknown:false,dispatched:true,handle:{actor_id:actor,owner_token:"c".repeat(64)},native:value()};
    product.jobs.set(id,job);
    const tools=product.tools(owner),status=()=>tools[2].call({operation_id:id},{aborted:false}),cancel=()=>tools[3].call({operation_id:id});
    const reply=(n,v)=>pending[n].resolve({ok:true,callActor:v});
    return {product,job,pending,status,cancel,reply,stops:()=>stops};
  };
  const tests=[
    ["late_report_after_cancel",async b=>{const p=b.status();await b.cancel();b.reply(0,value("reported"));const v=await p;return v.phase==="cancelled"&&v.error_code==="cancelled"&&v.cancel_requested&&!v.phone_result_received&&v.native_outcome_unknown&&b.stops()===1}],
    ["late_error_after_cancel",async b=>{const p=b.status();await b.cancel();b.pending[0].reject(new Error("delayed bridge failure"));const v=await p;return v.phase==="cancelled"&&v.error_code==="cancelled"&&b.stops()===1}],
    ["stale_nonterminal_after_report",async b=>{const p=b.status(),q=b.status();b.reply(1,value("reported"));await q;b.reply(0,value());const v=await p;return v.phase==="reported"&&v.phone_result_received&&v.phone_result.client_ref===commandId&&b.stops()===0}],
    ["stale_error_after_report",async b=>{const p=b.status(),q=b.status();b.reply(1,value("reported"));await q;b.pending[0].reject(new Error("old error"));const v=await p;return v.phase==="reported"&&v.phone_result_received&&b.stops()===0}],
    ["normal_report",async b=>{const p=b.status();b.reply(0,value("reported"));const v=await p;return v.phase==="reported"&&v.phone_result_received&&v.receipt_persisted&&v.remote_recall_confirmed===false}],
    ["normal_wait",async b=>{const p=b.status();b.reply(0,value());const v=await p;return v.phase==="awaiting_phone"&&!v.phone_result_received&&b.stops()===0}],
    ["normal_error",async b=>{const p=b.status();b.pending[0].reject(new Error("bridge failure"));const v=await p;return v.phase==="failed"&&v.error_code==="native_operation_failed"&&v.native_outcome_unknown&&b.stops()===1}],
    ["book_change",async b=>{const p=b.status();b.product.changeBook();b.reply(0,value("reported"));const v=await p;return v.phase==="failed"&&v.error_code==="source_changed"&&!v.phone_result_received&&b.stops()===1}],
    ["foreign_reference",async b=>{const p=b.status(),wrong=value("reported");wrong.phone_result.client_ref=peer;b.reply(0,wrong);const v=await p;return v.phase==="failed"&&v.error_code==="invalid_result"&&!v.phone_result_received&&b.stops()===1}],
    ["foreign_owner",async b=>{try{await b.product.tools("foreign")[2].call({operation_id:id},{aborted:false});return false}catch(e){return e.code==="not_found"&&b.pending.length===0}}],
    ["terminal_read_no_bridge",async b=>{await b.cancel();const v=await b.status();return v.phase==="cancelled"&&b.pending.length===0&&b.stops()===1}]
  ];
  const results={};
  for(const [name,fn] of tests){try{results[name]=await fn(make())===true}catch(e){results[name]=String(e)}}
  return results;
}
(async()=>{ const result=await probe(fs.readFileSync(process.argv[2],"utf8"),fs.readFileSync(process.argv[3],"utf8")); console.log(JSON.stringify(result,null,2)); if(!Object.values(result).every(v=>v===true))process.exitCode=1; })().catch(e=>{console.error(e);process.exitCode=1});
