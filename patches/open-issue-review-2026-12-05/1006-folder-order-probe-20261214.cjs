"use strict";
// Independently executable source-method probe; not a DOM/native acceptance test.
// Usage: node patches/open-issue-review-2026-12-05/1006-folder-order-probe-20261214.cjs <exact PR-head anwendung.js>
const fs=require("node:fs"),crypto=require("node:crypto");
async function probe(src){
 const start=src.indexOf('    if (briefkastenStand.davAktiv === true && briefkastenStand.kennwortVorhanden &&\n'),end=src.indexOf("\n    wurzel.append(ab);",start);
 if(start<0||end<=start||src.split('folder.id = "dav-file-folder-path"').length!==2)throw Error("Selected-folder UI block missing or ambiguous");
 const code=src.slice(start,end);
 const build=new Function("briefkastenStand","eingabe","el","knopf","_","mcpNativeAufruf","ab","formZeile","kennwortFeld","nextcloudEntwurfGeaendert","AbortController",code+"\nreturn {setDirty(value){nextcloudEntwurfGeaendert=value},setStand(value){briefkastenStand=value}}");
 const revision="a".repeat(64),ready={ok:true,verifiedCollection:true,revision};
 function harness(meta={davAktiv:true,kennwortVorhanden:true,revision}){
   const nodes=[],events={},calls=[],pw={value:""};
   const ab={isConnected:true,addEventListener(k,f){events[k]=f},append(...a){nodes.push(...a)}};
   const el=()=>({textContent:"",setAttribute(){}}),eingabe=()=>({value:""}),knopf=(t,c,fn)=>({click:fn,disabled:false});
   class AC{constructor(){this.signal={aborted:false}}abort(){this.signal.aborted=true}}
   // Intentionally allow late completion even after abort, to stress the UI guard.
   const native=(cmd,payload,callback,signal)=>new Promise((resolve,reject)=>calls.push({cmd,payload,callback,signal,resolve,reject}));
   const ctrl=build(meta,eingabe,el,knopf,x=>x,native,ab,(label,folder)=>folder,pw,false,AC);
   return {folder:nodes[0],button:nodes[1],result:nodes[2],events,calls,pw,ab,ctrl};
 }
 const tests=[];
 async function t(name,fn){try{if(!await fn())throw Error("assertion failed");tests.push({name,pass:true})}catch(e){tests.push({name,pass:false,error:String(e)})}}
 await t("inactive/invalid account cannot create action",()=>[{}, {davAktiv:true,kennwortVorhanden:false,revision},{davAktiv:true,kennwortVorhanden:true,revision:"bad"}].every(m=>!harness(m).button));
 await t("one request for simultaneous repeated activation",async()=>{let h=harness();h.folder.value="/Photos/Köln #1/";let a=h.button.click(),b=h.button.click();let q=h.calls[0];q.resolve(ready);await Promise.all([a,b]);return h.calls.length===1&&JSON.stringify(q.payload.remote)==='["Photos","Köln #1"]'&&q.payload.expectedRevision===revision&&q.cmd==="dav_originale_ordner_pruefen"&&h.result.textContent==="Ready."&&!h.button.disabled});
 await t("root both blank and slash",async()=>{let h=harness();for(const path of ["","/"]){h.folder.value=path;let p=h.button.click(),q=h.calls.at(-1);if(q.payload.remote.length!==0)return false;q.resolve(ready);await p}return h.calls.length===2});
 await t("old positive response while newer request is pending",async()=>{let h=harness();h.folder.value="/Old";let a=h.button.click();h.folder.value="/New";h.events.input();let b=h.button.click();h.calls[0].resolve(ready);await a;let before=h.result.textContent==="Testing…"&&h.button.disabled&&h.calls[0].signal.aborted;h.calls[1].resolve({...ready,ok:false});await b;return before&&h.result.textContent==="Unavailable"&&!h.button.disabled});
 await t("new positive response then old negative response",async()=>{let h=harness();let a=h.button.click();h.events.change();let b=h.button.click();h.calls[1].resolve(ready);await b;h.calls[0].resolve({...ready,ok:false});await a;return h.result.textContent==="Ready."&&!h.button.disabled});
 for(const [name,response] of [["wrong revision",{...ready,revision:"b".repeat(64)}],["missing verified flag",{ok:true,revision}],["non-boolean verified",{...ready,verifiedCollection:"true"}],["non-boolean ok",{...ready,ok:1}],["empty response",null]])await t(name,async()=>{let h=harness();let p=h.button.click();h.calls[0].resolve(response);await p;return h.result.textContent==="Unavailable"&&!h.button.disabled});
 await t("transport rejection allows retry",async()=>{let h=harness();let a=h.button.click();h.calls[0].reject(Error("simulated"));await a;let failed=h.result.textContent==="Unavailable"&&!h.button.disabled;let b=h.button.click();h.calls[1].resolve(ready);await b;return failed&&h.result.textContent==="Ready."});
 await t("password edit aborts and prevents request",async()=>{let h=harness();let a=h.button.click();h.pw.value="unsaved";h.events.input();await h.button.click();h.calls[0].resolve(ready);await a;return h.calls.length===1&&h.calls[0].signal.aborted&&h.button.disabled&&h.result.textContent===""});
 await t("unsaved account edit prevents request",async()=>{let h=harness();h.ctrl.setDirty(true);h.events.change();await h.button.click();return h.calls.length===0&&h.button.disabled});
 await t("changed saved revision prevents stale success",async()=>{let h=harness();let a=h.button.click();h.ctrl.setStand({davAktiv:true,kennwortVorhanden:true,revision:"b".repeat(64)});h.calls[0].resolve(ready);await a;return h.result.textContent!=="Ready."});
 await t("detached panel cannot receive success",async()=>{let h=harness();let a=h.button.click();h.ab.isConnected=false;h.calls[0].resolve(ready);await a;return h.result.textContent!=="Ready."});
 return {tests,passed:tests.filter(t=>t.pass).length,total:tests.length};
}
(async()=>{const bytes=fs.readFileSync(process.argv[2]);const blob=crypto.createHash("sha1").update("blob "+bytes.length+"\0").update(bytes).digest("hex");if(blob!=="d9f20a0f267fe835373c214a8c72e58b14b2fb15")throw Error("Expected PR-head blob d9f20a0f267fe835373c214a8c72e58b14b2fb15; got "+blob);const result=await probe(bytes.toString("utf8"));console.log(JSON.stringify({blob,...result},null,2));if(result.passed!==result.total)process.exitCode=1;})().catch(e=>{console.error(e);process.exitCode=1;});
