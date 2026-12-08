"use strict";
// Actual callback and status expression; external effects replaced by controlled doubles.
const oldLabel="status.textContent = s.runtime_updating ? _(\"Please wait …\") : s.fehler ||",newLabel="status.textContent = s.runtime_updating && !s.fehler ? _(\"Please wait …\") : s.fehler ||",oldBlock="      internetKontenStand = nutzlast?.fehler\n        ? {...internetKontenStand, fehler:nutzlast.fehler, runtime_updating: nutzlast.runtime_updating === true, bereit: false}\n        : nutzlast?.runtime_updating ? {...internetKontenStand, bereit: false, runtime_updating: true} : nutzlast || {};\n      internetKontoAnmeldung = !!(nutzlast?.google?.pending || nutzlast?.microsoft?.login?.pending);\n      internetKontenZeigen();\n      if (internetKontoAnmeldung || internetKontenStand.runtime_updating) internetKontoTimer = setTimeout(() => Bruecke.sende({ cmd: \"internet_konten_status\" }), 3000);",newBlock="      // A failed read does not prove that the accepted action or runtime preparation ended.\n      internetKontenStand = nutzlast?.fehler\n        ? {...internetKontenStand, fehler:nutzlast.fehler, runtime_updating: internetKontenStand?.runtime_updating === true || nutzlast.runtime_updating === true, bereit: false}\n        : nutzlast?.runtime_updating ? {...internetKontenStand, fehler: undefined, bereit: false, runtime_updating: true} : nutzlast || {};\n      if (!nutzlast?.fehler && !nutzlast?.runtime_updating) internetKontoAnmeldung = !!(nutzlast?.google?.pending || nutzlast?.microsoft?.login?.pending);\n      internetKontenZeigen();\n      if (internetKontoAnmeldung || internetKontenStand.runtime_updating) internetKontoTimer = setTimeout(() => Bruecke.sende({ cmd: \"internet_konten_status\" }), nutzlast?.fehler ? 10000 : 3000);";
function replace(s,a,b){if(s.split(a).length!==2||s.includes(b))throw Error("unexpected context");return s.replace(a,b);}
function patch(s){const c=replace(replace(s,oldLabel,newLabel),oldBlock,newBlock);if(c.replace(newLabel,oldLabel).replace(newBlock,oldBlock)!==s)throw Error("roundtrip");return c;}
function runtimeProbe(s){
 const a=s.indexOf("    internetKontoAnmeldung(nutzlast) {"),b=s.indexOf("    thunderbirdEinrichtung(nutzlast) {",a);
 const l=s.indexOf("status.textContent = s.runtime_updating"),m=s.indexOf(";\n    liste.textContent",l);
 if(a<0||b<a||l<0||m<l)throw Error("extract");
 const create=new Function(`
 let internetKontoStartet=false,internetKontoAnmeldung=false,internetKontenStand=null,internetKontoTimer=null;
 let seq=0; const timers=new Map(),messages=[],status={};
 const _=s=>s,zettel=()=>{},Bruecke={sende(v){messages.push(v.cmd);return true;}};
 const internetKontenZeigen=()=>{const s=internetKontenStand||{};${s.slice(l,m+1)}};
 const setTimeout=(fn,delay)=>{const id=++seq;timers.set(id,{fn,delay});return id};
 const clearTimeout=id=>timers.delete(id);
 const App={${s.slice(a,b)}};
 return {App,begin(){internetKontoAnmeldung=true;internetKontoStartet=true;},state(){return {busy:internetKontoAnmeldung,stand:internetKontenStand,label:status.textContent,timers:[...timers.values()].map(x=>x.delay),messages:[...messages]}},fire(){const item=timers.entries().next().value;if(item){timers.delete(item[0]);item[1].fn();return true;}return false;}};
 `);
 const updating={bereit:false,runtime_updating:true},error={bereit:false,fehler:"synthetic status read failure"},healthy={bereit:true,google:{pending:false},microsoft:{login:{pending:false}}},pending={bereit:true,google:{pending:true}};
 const n=(b,cmd)=>b.state().messages.filter(x=>x===cmd).length;
 const cases=[],check=(name,fn)=>{try{cases.push({name,pass:!!fn()})}catch(e){cases.push({name,pass:false,error:String(e)})}};
 const prep=()=>{const x=create();x.App.internetKontenStatus(updating);return x;};
 check("runtime read failure keeps guard",()=>{const x=prep();x.App.internetKontenStatus(error);return x.state().stand.runtime_updating===true&&!x.state().stand.bereit});
 check("runtime read failure schedules exactly one delayed read",()=>{const x=prep();x.App.internetKontenStatus(error);return x.state().timers.join()==="10000"&&x.fire()&&n(x,"internet_konten_status")===1});
 check("no source refresh on unknown runtime result",()=>{const x=prep();x.App.internetKontenStatus(error);return n(x,"eds_status")===0});
 check("runtime error remains visible while guard held",()=>{const x=prep();x.App.internetKontenStatus(error);return x.state().label===error.fehler&&x.state().stand.runtime_updating===true});
 check("repeated read failure remains single retry",()=>{const x=prep();for(let i=0;i<3;i++)x.App.internetKontenStatus(error);return x.state().timers.join()==="10000"&&n(x,"eds_status")===0});
 check("recovery while updating clears stale error and restores cadence",()=>{const x=prep();x.App.internetKontenStatus(error);if(!x.fire())return false;x.App.internetKontenStatus(updating);let y=x.state();return y.stand.runtime_updating===true&&!y.stand.fehler&&y.label==="Please wait …"&&y.timers.join()==="3000"});
 check("authoritative ready after failure refreshes sources once",()=>{const x=prep();x.App.internetKontenStatus(error);if(!x.fire())return false;x.App.internetKontenStatus(healthy);x.App.internetKontenStatus(healthy);return !x.state().stand.runtime_updating&&x.state().stand.bereit&&x.state().timers.length===0&&n(x,"eds_status")===1});
 check("explicit disabled status ends runtime wait",()=>{const x=prep();x.App.internetKontenStatus({bereit:false});return !x.state().stand.runtime_updating&&x.state().timers.length===0&&n(x,"eds_status")===1});
 check("sign-in runtime response follows same retry contract",()=>{const x=create();x.begin();x.App.internetKontoAnmeldung(updating);x.App.internetKontenStatus(error);return x.state().stand.runtime_updating&&x.state().timers.join()==="10000"&&n(x,"eds_status")===0});
 check("management runtime response follows same retry contract",()=>{const x=create();x.begin();x.App.internetKontoVerwaltet(updating);x.App.internetKontenStatus(error);return x.state().stand.runtime_updating&&x.state().timers.join()==="10000"&&n(x,"eds_status")===0});
 check("idle read failure does not activate runtime or retry",()=>{const x=create();x.App.internetKontenStatus(healthy);x.App.internetKontenStatus(error);return !x.state().stand.runtime_updating&&x.state().timers.length===0&&x.state().label===error.fehler});
 check("normal preparation and ready remain unchanged",()=>{const x=prep();const before=x.state();x.App.internetKontenStatus(healthy);return before.label==="Please wait …"&&before.timers.join()==="3000"&&n(x,"eds_status")===1&&!x.state().timers.length});
 check("partial runtime status must not clear known pending action",()=>{const x=create();x.App.internetKontenStatus(pending);x.App.internetKontenStatus(updating);return x.state().busy&&x.state().stand.runtime_updating===true});
 check("pending action returns to authoritative state after runtime transition",()=>{const x=create();x.App.internetKontenStatus(pending);x.App.internetKontenStatus(updating);x.App.internetKontenStatus(error);if(!x.fire())return false;x.App.internetKontenStatus(pending);const p=x.state();x.App.internetKontenStatus(healthy);return p.busy&&!p.stand.runtime_updating&&p.timers.join()==="3000"&&!x.state().busy&&n(x,"eds_status")===1});
 check("all recovery requests are reads, never sign-in or mutation",()=>{const x=prep();x.App.internetKontenStatus(error);x.fire();x.App.internetKontenStatus(updating);x.fire();x.App.internetKontenStatus(healthy);return x.state().messages.every(v=>["internet_konten_status","eds_status"].includes(v))});
 return {passed:cases.filter(c=>c.pass).length,total:cases.length,cases};
}
function applyDiff(s,d,reverse=false){
 const l=s.split("\n");let delta=0;const ds=d.trimEnd().split("\n");let j=3;let count=0;
 while(j<ds.length){const match=ds[j++].match(/^@@ -(\d+),(\d+) \+(\d+),(\d+) @@$/);if(!match)throw Error("header");const old=[],next=[];while(j<ds.length&&!ds[j].startsWith("@@")){const line=ds[j++];if(line[0]!=="+" )old.push(line.slice(1));if(line[0]!=="-")next.push(line.slice(1));}
 if(old.length!==+match[2]||next.length!==+match[4])throw Error("count");const from=reverse?next:old,to=reverse?old:next;
 const expected=+(reverse?match[3]:match[1])-1+delta;let idx=expected;
 if(l.slice(idx,idx+from.length).join("\n")!==from.join("\n")){const hits=[];for(let k=0;k<l.length;k++)if(l[k]===from[0]&&l.slice(k,k+from.length).join("\n")===from.join("\n"))hits.push(k);if(hits.length!==1)throw Error("ambiguous context");idx=hits[0];}
 l.splice(idx,from.length,...to);delta+=to.length-from.length;count++;
 }
 return {content:l.join("\n"),count};
}
const fs=require("node:fs");
const [oldProbePath,diffPath,...files]=process.argv.slice(2);if(!oldProbePath||!diffPath||!files.length)throw Error("usage: node runtime-retry-probe.cjs OLD_PROBE DIFF WEB_SOURCE...");
const oldProbe=fs.readFileSync(oldProbePath,"utf8");const prior=new Function(oldProbe.slice(0,oldProbe.indexOf("(async()=>{const fs="))+"return {modify,probe};")();
const d=fs.readFileSync(diffPath,"utf8");const out=files.map(path=>{const s=fs.readFileSync(path,"utf8"),c=patch(s),f=applyDiff(s,d),b=applyDiff(c,d,true);if(f.content!==c||b.content!==s)throw Error("diff roundtrip");return {path,old:runtimeProbe(s),previous:runtimeProbe(prior.modify(s).patched),new:runtimeProbe(c),regression:prior.probe(c),hunks:f.count,reverseHunks:b.count};});console.log(JSON.stringify(out,null,2));if(out.some(x=>x.old.passed!==4||x.previous.passed!==4||x.new.passed!==15||x.regression.passed!==15))process.exitCode=1;
