"use strict";
// Execute only trusted repository source. The V8 probe extracts actual callbacks and replaces external effects with controlled doubles.
function modify(s){
 const old=`      internetKontoAnmeldung = !!(nutzlast?.google?.pending || nutzlast?.microsoft?.login?.pending);
      internetKontenZeigen();
      if (internetKontoAnmeldung || internetKontenStand.runtime_updating) internetKontoTimer = setTimeout(() => Bruecke.sende({ cmd: "internet_konten_status" }), 3000);
      else if (vorher) Bruecke.sende({ cmd: "eds_status" });`;
 const next=`      // A failed read does not prove that the accepted account action has ended.
      if (!nutzlast?.fehler) internetKontoAnmeldung = !!(nutzlast?.google?.pending || nutzlast?.microsoft?.login?.pending);
      internetKontenZeigen();
      if (internetKontoAnmeldung || internetKontenStand.runtime_updating) internetKontoTimer = setTimeout(() => Bruecke.sende({ cmd: "internet_konten_status" }), nutzlast?.fehler ? 10000 : 3000);
      else if (vorher) Bruecke.sende({ cmd: "eds_status" });`;
 if(s.split(old).length!==2||s.includes(next))throw Error("unexpected patch context");
 const patched=s.replace(old,next);if(patched.replace(next,old)!==s)throw Error("reverse mismatch");
 return {patched,old,next};
}
function probe(source){
 const start=source.indexOf("    internetKontoAnmeldung(nutzlast) {"), end=source.indexOf("    thunderbirdEinrichtung(nutzlast) {",start);
 if(start<0||end<0||source.indexOf("    internetKontoAnmeldung(nutzlast) {",start+1)>=0)throw Error("unexpected extraction");
 const methods=source.slice(start,end);
 const create=new Function(`
  let internetKontoStartet=false,internetKontoAnmeldung=false,internetKontenStand=null,internetKontoTimer=null;
  let seq=0,renders=0;
  const messages=[],toasts=[],timers=new Map();
  const Bruecke={sende(v){messages.push(v.cmd);return true;}};
  const _=s=>s,zettel=s=>toasts.push(s),internetKontenZeigen=()=>renders++;
  const setTimeout=(fn,delay)=>{const id=++seq;timers.set(id,{fn,delay});return id};
  const clearTimeout=id=>timers.delete(id);
  const App={${methods}};
  return {App,begin(){internetKontoAnmeldung=true;internetKontoStartet=true;},state(){return {busy:internetKontoAnmeldung,starting:internetKontoStartet,stand:internetKontenStand,renders,timers:[...timers.values()].map(x=>x.delay),messages:[...messages],toasts:[...toasts]}},fire(){const item=timers.entries().next().value;if(item){timers.delete(item[0]);item[1].fn();return true}return false}};
 `);
 const provider=(pending,error=false)=>({bereit:true,google:{accounts:["fixture@example.invalid"],details:[{id:"fixture@example.invalid",enabled:true}],pending,error},microsoft:{accounts:[],login:{pending:false}}});
 const failure={bereit:false,fehler:"synthetic status read failure"};
 const n=(s,cmd)=>s.messages.filter(x=>x===cmd).length;
 const cases=[];
 const check=(name,fn)=>{try{cases.push({name,pass:!!fn()})}catch(e){cases.push({name,pass:false,error:String(e)})}};
 check("pending read failure retains operation guard",()=>{const b=create();b.App.internetKontenStatus(provider(true));b.App.internetKontenStatus(failure);return b.state().busy});
 check("pending failure keeps stale inventory without readiness",()=>{const b=create();b.App.internetKontenStatus(provider(true));b.App.internetKontenStatus(failure);const s=b.state();return s.stand.bereit===false&&s.stand.google.accounts[0]==="fixture@example.invalid"&&s.stand.fehler===failure.fehler});
 check("pending read failure schedules exactly one delayed read",()=>{const b=create();b.App.internetKontenStatus(provider(true));b.App.internetKontenStatus(failure);const s=b.state();return s.timers.length===1&&s.timers[0]===10000&&b.fire()&&n(b.state(),"internet_konten_status")===1});
 check("pending read failure must not signal end to source refresh",()=>{const b=create();b.App.internetKontenStatus(provider(true));b.App.internetKontenStatus(failure);return n(b.state(),"eds_status")===0});
 check("first status failure after accepted native action retains guard and read retry",()=>{const b=create();b.begin();b.App.internetKontoAnmeldung({ok:true});b.App.internetKontenStatus(failure);const s=b.state();return s.busy&&!s.starting&&s.timers.length===1&&s.timers[0]===10000&&n(s,"eds_status")===0});
 check("repeated status failure leaves one timer and no premature refresh",()=>{const b=create();b.App.internetKontenStatus(provider(true));b.App.internetKontenStatus(failure);b.App.internetKontenStatus(failure);const s=b.state();return s.busy&&s.timers.length===1&&s.timers[0]===10000&&n(s,"eds_status")===0});
 check("recovery restores normal pending cadence and completion refreshes once",()=>{const b=create();b.App.internetKontenStatus(provider(true));b.App.internetKontenStatus(failure);const fired=b.fire();b.App.internetKontenStatus(provider(true));const p=b.state();b.App.internetKontenStatus(provider(false));const s=b.state();return fired&&p.busy&&p.timers.length===1&&p.timers[0]===3000&&n(p,"eds_status")===0&&!s.busy&&s.timers.length===0&&n(s,"eds_status")===1&&s.stand.bereit===true&&!s.stand.fehler});
 check("recovery directly to completed state refreshes once",()=>{const b=create();b.App.internetKontenStatus(provider(true));b.App.internetKontenStatus(failure);const fired=b.fire();b.App.internetKontenStatus(provider(false));const s=b.state();return fired&&!s.busy&&s.timers.length===0&&n(s,"eds_status")===1});
 check("authoritative completed provider error releases guard",()=>{const b=create();b.App.internetKontenStatus(provider(true));b.App.internetKontenStatus(provider(false,true));const s=b.state();return !s.busy&&s.timers.length===0&&s.stand.google.error===true&&n(s,"eds_status")===1});
 check("idle read failure does not start retries",()=>{const b=create();b.App.internetKontenStatus(provider(false));b.App.internetKontenStatus(failure);const s=b.state();return !s.busy&&s.timers.length===0&&n(s,"eds_status")===0});
 check("component preparation keeps original cadence and completion",()=>{const b=create();b.App.internetKontenStatus({bereit:false,runtime_updating:true});const p=b.state();b.App.internetKontenStatus(provider(false));const s=b.state();return !p.busy&&p.timers.length===1&&p.timers[0]===3000&&!s.busy&&s.timers.length===0&&n(s,"eds_status")===1});
 check("late status during initial native call remains ignored",()=>{const b=create();b.begin();b.App.internetKontenStatus(failure);const s=b.state();return s.starting&&s.busy&&s.stand===null&&s.timers.length===0&&s.renders===0});
 check("explicit native action failure keeps existing failure path",()=>{const b=create();b.begin();b.App.internetKontoAnmeldung({ok:false,fehler:"synthetic explicit failure"});const s=b.state();return !s.starting&&!s.busy&&s.toasts.length===1&&s.timers.length===0});
 check("status retry never sends sign-in or mutation",()=>{const b=create();b.App.internetKontenStatus(provider(true));for(let i=0;i<4;i++){b.App.internetKontenStatus(failure);b.fire()}b.App.internetKontenStatus(provider(false));return b.state().messages.every(x=>["internet_konten_status","eds_status"].includes(x))&&b.state().toasts.length===0});
 check("authoritative unconfigured status retains existing completion semantics",()=>{const b=create();b.App.internetKontenStatus(provider(true));b.App.internetKontenStatus({bereit:false});const s=b.state();return !s.busy&&s.timers.length===0&&s.stand.bereit===false&&n(s,"eds_status")===1});
 return {methodLength:methods.length,passed:cases.filter(x=>x.pass).length,total:cases.length,cases};
}
async function bridgeProbe(source){
 const tail="connect().catch(() => setTimeout(connect, 30000));";
 if(!source.trimEnd().endsWith(tail))throw Error("unexpected bridge suffix");
 let listener,disconnectListener,disconnects=0,mode="ok",seq=0;
 const timers=new Map(),responses=[],calls=[];
 const google={pending:true,accounts:["fixture@example.invalid"]};
 const microsoft={protocol:1,ready:true,login:{pending:false},accounts:[]};
 const port={onMessage:{addListener:fn=>listener=fn},onDisconnect:{addListener:fn=>disconnectListener=fn},postMessage:r=>responses.push(r),disconnect:()=>disconnects++};
 const browser={magnolie:{request:async m=>{calls.push("native:"+m.op);if(m.op==="environment")return {managed:true,probe:false};if(m.op==="status"){if(mode==="google-error")throw Error("synthetic private value");return {google}}throw Error("unexpected operation")}},runtime:{connectNative:()=>port,sendMessage:async(id,m)=>{calls.push("provider:"+m.op);if(mode==="ms-error")throw Error("synthetic private value");if(mode==="ms-timeout")return new Promise(()=>{});return microsoft}}};
 const start=new Function("browser","setTimeout","clearTimeout",source.trimEnd().slice(0,-tail.length)+"return connect();");
 await start(browser,(fn,delay)=>{const id=++seq;timers.set(id,{fn,delay});return id},id=>timers.delete(id));
 if(!listener||!disconnectListener)throw Error("missing listeners");
 const cases=[];
 const send=async(newMode,op="status")=>{
  mode=newMode;const old=responses.length;const id=(old+1).toString(16).padStart(32,"0");listener({version:1,id,op});
  for(let i=0;i<100&&responses.length===old;i++){await Promise.resolve();if(mode==="ms-timeout"&&timers.size){const entry=[...timers.values()][0];if(entry.delay!==10000)throw Error("wrong timeout");entry.fn();mode="timeout-fired";}}
  if(responses.length!==old+1)throw Error("missing reply");
  const res=responses.at(-1);if(res.id!==id||res.version!==1)throw Error("response correlation");return res;
 };
 const healthy=await send("ok");cases.push({name:"healthy status returns both providers",pass:healthy.ok===true&&healthy.google.pending===true&&healthy.microsoft.ready===true});
 const ms=await send("ms-error");cases.push({name:"Microsoft exception produces redacted whole-read failure",pass:ms.ok===false&&Object.keys(ms).sort().join(",")==="id,ok,version"});
 const g=await send("google-error");cases.push({name:"Google exception produces redacted whole-read failure",pass:g.ok===false&&Object.keys(g).sort().join(",")==="id,ok,version"});
 const timeout=await send("ms-timeout");cases.push({name:"Microsoft control timeout produces redacted whole-read failure",pass:timeout.ok===false&&Object.keys(timeout).sort().join(",")==="id,ok,version"});
 const recovered=await send("ok");cases.push({name:"next status after errors recovers without reconnect or mutation",pass:recovered.ok===true&&recovered.google.pending===true&&disconnects===0&&timers.size===0&&calls.every(x=>["native:environment","native:status","provider:status"].includes(x))});
 return {passed:cases.filter(x=>x.pass).length,total:cases.length,cases};
}
(async()=>{const fs=require("node:fs"),crypto=require("node:crypto");const [bg,...web]=process.argv.slice(2);if(!bg||!web.length)throw Error("usage: node status-retry-probe.cjs background.js release-anwendung.js [main-anwendung.js]");const out=web.map(path=>{const data=fs.readFileSync(path,"utf8");return {path,sha256:crypto.createHash("sha256").update(data).digest("hex"),before:probe(data),after:probe(modify(data).patched)}});const bridge=await bridgeProbe(fs.readFileSync(bg,"utf8"));console.log(JSON.stringify({out,bridge},null,2));if(out.some(x=>x.before.passed!==8||x.after.passed!==15)||bridge.passed!==5)process.exitCode=1})().catch(e=>{console.error(e);process.exitCode=1});
