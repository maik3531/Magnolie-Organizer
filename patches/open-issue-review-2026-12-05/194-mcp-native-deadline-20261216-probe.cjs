"use strict";
const fs = require("node:fs");
function extract(source,name) {
  const marker="  function "+name+"(";
  const start=source.indexOf(marker);
  if(start<0||source.indexOf(marker,start+1)>=0)throw Error("nonunique "+name);
  const end=source.indexOf("\n  }",start);
  if(end<0)throw Error("missing end "+name);
  return source.slice(start,end+4);
}
async function probe(source) {
  const method=extract(source,"mcpNativeAufruf"),router=extract(source,"mcpNativeAntwort");
  const checks=[];
  const assert=(cond,message)=>{if(!cond)throw Error(message);};
  function host() {
    let now=1000, sequence=0, timerSequence=0;
    const pending=new Map(),timers=new Map(),sent=[];
    class ToolError extends Error {constructor(code,message){super(message);this.code=code;}}
    const signal={aborted:false,listeners:new Set(),
      addEventListener(type,fn){assert(type==="abort","unexpected event");this.listeners.add(fn);},
      removeEventListener(type,fn){assert(type==="abort","unexpected event");this.listeners.delete(fn);},
      abort(){if(this.aborted)return;this.aborted=true;for(const fn of [...this.listeners])fn();}};
    const state={signal,pending,timers,sent,clock:t=>{now=1000+t;},send:()=>true};
    const api=new Function("mcpNativeAnfragen","crypto","MagnolieMcp","Bruecke","kopie","setTimeout","clearTimeout","performance",
      method+"\n"+router+"\nreturn {call:mcpNativeAufruf, reply:mcpNativeAntwort};")(
        pending,{randomUUID:()=>`synthetic-${++sequence}`},{ToolError},
        {sende:message=>{sent.push(message);return state.send(message);}},
        value=>JSON.parse(JSON.stringify(value)),
        (fn,ms)=>{const id=++timerSequence;timers.set(id,{fn,due:now+ms});return id;},
        id=>timers.delete(id),{now:()=>now});
    state.start=(before=null,activeSignal=signal,cmd="wetter_mcp")=>{
      const result=api.call(cmd,{},"wetterMcpErgebnis",activeSignal,before).then(
        value=>({ok:true,value}),error=>({ok:false,code:error?.code,message:error?.message}));
      return {id:`synthetic-${sequence}`,result};
    };
    state.reply=(id,value={ok:true,forecast:{tage:[]}},callback="wetterMcpErgebnis")=>api.reply({requestId:id,...value},callback);
    state.fire=()=>{for(const [id,t] of [...timers])if(t.due<=now){timers.delete(id);t.fn();}};
    state.clean=()=>assert(pending.size===0&&timers.size===0&&signal.listeners.size===0,"pending/timer/abort listener retained");
    return state;
  }
  async function check(name,fn){try{await fn();checks.push({name,passed:true});}catch(error){checks.push({name,passed:false,reason:String(error.message||error)});}}
  const success=async r=>assert((await r.result).ok,"expected success");
  const failure=async(r,code)=>{const v=await r.result;assert(!v.ok&&v.code===code,`expected ${code}, got ${JSON.stringify(v)}`);};
  await check("normal correlated reply",async()=>{const h=host(),r=h.start();assert(h.sent.length===1&&h.sent[0].cmd==="wetter_mcp"&&h.sent[0].requestId===r.id,"wrong dispatch");h.reply(r.id);await success(r);h.clean();});
  await check("wrong callback and foreign identifier ignored",async()=>{const h=host(),r=h.start();h.reply("foreign");h.reply(r.id,{ok:true},"telefonMcpErgebnis");assert(h.pending.size===1,"wrong callback settled");h.reply(r.id);await success(r);h.clean();});
  await check("negative reply preserves typed payload",async()=>{const h=host(),r=h.start();h.reply(r.id,{ok:false,code:"source_changed"});const v=await r.result;assert(v.ok&&v.value.ok===false&&v.value.code==="source_changed","negative payload lost");h.clean();});
  await check("last instant before deadline",async()=>{const h=host(),r=h.start();h.clock(24999);h.reply(r.id);await success(r);h.clean();});
  await check("timer at deadline",async()=>{const h=host(),r=h.start();h.clock(25000);h.fire();await failure(r,"native_timeout");h.reply(r.id);h.clean();});
  await check("reply at deadline before delayed timer",async()=>{const h=host(),r=h.start();h.clock(25000);h.reply(r.id);await failure(r,"native_timeout");h.clean();});
  await check("reply after deadline before delayed timer",async()=>{const h=host(),r=h.start();h.clock(31000);h.reply(r.id);await failure(r,"native_timeout");h.clean();});
  await check("already aborted before call",async()=>{const h=host();h.signal.abort();const r=h.start();await failure(r,"cancelled");assert(h.sent.length===0,"aborted call dispatched");h.clean();});
  await check("abort after dispatch and ignore late reply",async()=>{const h=host(),r=h.start();h.signal.abort();h.reply(r.id);await failure(r,"cancelled");assert(h.sent.length===1,"wrong dispatch count");h.clean();});
  await check("abort inside start hook prevents dispatch",async()=>{const h=host(),r=h.start(()=>h.signal.abort());await failure(r,"cancelled");assert(h.sent.length===0,"aborted hook still dispatched");h.clean();});
  await check("throwing start hook immediately releases state",async()=>{const h=host(),r=h.start(()=>{throw Error("synthetic start failure");});h.clean();await failure(r,"native_unavailable");assert(h.sent.length===0,"failed hook dispatched");});
  await check("start hook consumes deadline prevents dispatch",async()=>{const h=host(),r=h.start(()=>h.clock(25000));if(h.sent.length)h.reply(r.id);await failure(r,"native_timeout");assert(h.sent.length===0,"expired call dispatched");h.clean();});
  await check("false dispatch immediately releases state",async()=>{const h=host();h.send=()=>false;const r=h.start();await failure(r,"native_unavailable");h.clean();});
  await check("throwing dispatch immediately releases state",async()=>{const h=host();h.send=()=>{throw Error("synthetic dispatch failure");};const r=h.start();h.clean();await failure(r,"native_unavailable");});
  await check("synchronous reply before dispatch returns",async()=>{const h=host();h.send=m=>{h.reply(m.requestId);return true;};const r=h.start();await success(r);h.clean();});
  await check("two outstanding identifiers independently correlated",async()=>{const h=host(),a=h.start(),b=h.start();h.reply(b.id,{ok:true,forecast:{tage:[2]}});h.reply(a.id,{ok:true,forecast:{tage:[1]}});const x=await a.result,y=await b.result;assert(x.ok&&y.ok&&x.value.forecast.tage[0]===1&&y.value.forecast.tage[0]===2,"wrong result binding");h.clean();});
  return checks;
}
(async()=>{for(const path of process.argv.slice(2)){const results=await probe(fs.readFileSync(path,"utf8")); console.log(JSON.stringify({path,results},null,2));if(results.some(x=>!x.passed))process.exitCode=1;}})().catch(error=>{console.error(error);process.exitCode=1;});
