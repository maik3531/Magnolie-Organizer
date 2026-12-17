// Usage: node 194-duplicate-mcp-snapshot-deadline-20261217-probe.cjs <original anwendung.js> ...
// Synthetic clock, signal, save and native bridge. Extracts actual methods.
function extract(s,n){return s.match(new RegExp("  function "+n+"\\([^\\n]*\\) \\{[\\s\\S]*?\\n  \\}"))?.[0]}

function change(h,w){
 const h2=h.replace("beiFehler = () => {})","beiFehler = () => {}, darfSenden = () => true)").replace("if (!mutationsAktionen.has(token)) return;","if (!mutationsAktionen.has(token)) return;\n      if (!darfSenden()) { mutationsAktionen.delete(token); return; }");
 const w2=w.replace("let token, timer, finished = false;","let token, timer, finished = false;\n      const deadline = performance.now() + 25000;").replace("      signal.addEventListener","      const timeout = () => finish(new MagnolieMcp.ToolError(\"snapshot_timeout\", \"Required native recovery snapshot timed out\"));\n      const current = () => {\n        if (finished) return false;\n        if (signal.aborted) { abort(); return false; }\n        if (performance.now() >= deadline) { timeout(); return false; }\n        return true;\n      };\n      signal.addEventListener").replace("timer = setTimeout(() => finish(new MagnolieMcp.ToolError(\"snapshot_timeout\", \"Required native recovery snapshot timed out\")), 25000);","timer = setTimeout(timeout, 25000);").replace("if (signal.aborted) { abort(); return; }\n      token = mitMutationsSnapshot(reason, () => finish(),\n        () => finish(new MagnolieMcp.ToolError(\"snapshot_failed\", \"Required native recovery snapshot failed\")));","if (!current()) return;\n      token = mitMutationsSnapshot(reason, () => { if (current()) finish(); },\n        () => { if (current()) finish(new MagnolieMcp.ToolError(\"snapshot_failed\", \"Required native recovery snapshot failed\")); }, current);");
 if(h===h2||w===w2||!w2.includes("}, current);"))throw Error("replacement mismatch");return [h2,w2];
}

async function run(h,w,ack,mode){
 const f=new Function("mode",`return (async()=>{
 let now=0,timer=null,listener=null,save=null,sent=0,settled=0;const messages=[],notes=[],mutationsAktionen=new Map();
 const performance={now:()=>now},setTimeout=fn=>(timer=fn,1),clearTimeout=()=>{timer=null};
 const signal={aborted:mode==="preAbort",addEventListener:(name,fn)=>{listener=fn},removeEventListener:(name,fn)=>{if(listener===fn)listener=null}};
 function abortSignal(){signal.aborted=true;listener?.()}
 const MagnolieMcp={ToolError:class extends Error{constructor(code,msg){super(msg);this.code=code}}};
 const uid=()=>"test-token",_=s=>s,zettel=s=>notes.push(s);
 const Bruecke={vorhanden:true,sende:m=>{sent++;messages.push(m);return mode!=="sendFail"}};
 function nachDauerhaftemSpeichern(ok,fail){save={ok,fail};if(mode==="abortSync"){abortSignal();ok();}}
 ${h}
 ${w}
 ${ack}
 const gui=mode.startsWith("gui");
 const p=(gui?new Promise((resolve,reject)=>mitMutationsSnapshot("pre-contact-merge",resolve,()=>reject({code:"snapshot_failed"}))):mcpMutationsSnapshot("pre-contact-merge",signal)).then(()=>{settled++;return "ok"},e=>{settled++;return e.code||e.message});
 if(mode==="abortPending")abortSignal();
 if(mode==="lateSave"||mode==="lateSaveFail")now=25001;
 if(gui)now=60000;
 if(mode==="saveFail"||mode==="lateSaveFail")save?.fail(Error("save"));else if(mode!=="abortSync")save?.ok();
 if(mode==="before")now=24999;
 if(mode==="boundary")now=25000;
 if(mode==="lateAck"||mode==="lateNegative")now=25001;
 if(mode==="timer"||mode==="timerLateAck"){now=25000;timer?.();if(mode==="timerLateAck")mutationsSnapshot({token:"test-token",ok:true});}
 else if(!["abortPending","abortSync","preAbort","lateSave","saveFail","sendFail","lateSaveFail"].includes(mode))mutationsSnapshot({token:"test-token",ok:!["negative","lateNegative","guiFailure"].includes(mode)});
 if(mode==="duplicate")mutationsSnapshot({token:"test-token",ok:true});
 if(mode==="lateSave"&&sent)mutationsSnapshot({token:"test-token",ok:true});
 const result=await p;
 return {result,sent,pending:mutationsAktionen.size,timer:timer!==null,listener:listener!==null,settled};
 })()`);
 return await f(mode)
}

async function inspect(s){
 const h=extract(s,"mitMutationsSnapshot"),w=extract(s,"mcpMutationsSnapshot"),ack="function "+s.match(/    mutationsSnapshot\(nutzlast\) \{[\s\S]*?\n    \},/)[0].trim().slice(0,-1);
 if(!h||!w||s.split(h).length!==2||s.split(w).length!==2)throw Error("context mismatch");
 const [h2,w2]=change(h,w);const patched=s.replace(h,h2).replace(w,w2);if(patched.replace(h2,h).replace(w2,w)!==s)throw Error("reverse mismatch");
 new Function(patched);
 const rows=[];for(const [mode,expected] of Object.entries(modes)){const a=await run(h,w,ack,mode),b=await run(h2,w2,ack,mode);const ok=x=>x.result===expected[0]&&x.sent===expected[1]&&!x.pending&&!x.timer&&!x.listener&&x.settled===1;rows.push({mode,before:ok(a),after:ok(b),a,b})}
 return {rows,changes:[[h,h2],[w,w2]]};
}
const modes={
  "normal": [
    "ok",
    1
  ],
  "before": [
    "ok",
    1
  ],
  "boundary": [
    "snapshot_timeout",
    1
  ],
  "lateAck": [
    "snapshot_timeout",
    1
  ],
  "lateNegative": [
    "snapshot_timeout",
    1
  ],
  "lateSave": [
    "snapshot_timeout",
    0
  ],
  "timer": [
    "snapshot_timeout",
    1
  ],
  "abortPending": [
    "cancelled",
    0
  ],
  "abortSync": [
    "cancelled",
    0
  ],
  "preAbort": [
    "cancelled",
    0
  ],
  "saveFail": [
    "snapshot_failed",
    0
  ],
  "sendFail": [
    "snapshot_failed",
    1
  ],
  "negative": [
    "snapshot_failed",
    1
  ],
  "duplicate": [
    "ok",
    1
  ],
  "lateSaveFail": [
    "snapshot_timeout",
    0
  ],
  "timerLateAck": [
    "snapshot_timeout",
    1
  ],
  "guiLate": [
    "ok",
    1
  ],
  "guiFailure": [
    "snapshot_failed",
    1
  ]
};
(async()=>{const fs=require('node:fs'); if(process.argv.length<3)throw Error('supply source files'); for(const path of process.argv.slice(2)){const result=await inspect(fs.readFileSync(path,'utf8'));console.log(JSON.stringify({path,rows:result.rows},null,2));if(result.rows.some(x=>!x.after))process.exitCode=1}})().catch(e=>{console.error(e);process.exitCode=1});
