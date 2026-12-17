// node probe.cjs <previous deadline patch> <replacement patch> <linux|windows>:<source.js> ...
// Synthetic host; actual source functions, no native operations.
function apply(s,patch,path,reverse=false){
 const block=patch.split(/^diff --git /m).find(x=>x.startsWith("a/"+path+" b/"+path+"\n"));if(!block)throw Error("file missing");
 let lines=s.split("\n"),delta=0,count=0;
 for(const part of block.split(/^@@ /m).slice(1)){
  const [header,...body]=part.split("\n"),m=header.match(/^-(\d+),(\d+) \+(\d+),(\d+) @@/);if(!m)throw Error("header "+header);
  const a=body.filter(l=>l.startsWith(" ")||l.startsWith("-")).map(l=>l.slice(1)),b=body.filter(l=>l.startsWith(" ")||l.startsWith("+")).map(l=>l.slice(1));
  if(a.length!==+m[2]||b.length!==+m[4])throw Error("line count "+header);
  const old=reverse?b:a,next=reverse?a:b,at=+(reverse?m[3]:m[1])-1+delta;
  if(lines.slice(at,at+old.length).join("\n")!==old.join("\n"))throw Error("context mismatch "+header);
  lines.splice(at,old.length,...next);delta+=next.length-old.length;count++;
 }return {source:lines.join("\n"),count};
}
function adapt(p,s,path){let delta=0;return p.split(/^diff --git /m).map(block=>{if(!block.startsWith("a/"+path+" b/"+path+"\n"))return block;return block.replace(/^@@ -(\d+),(\d+) \+(\d+),(\d+) @@\n([\s\S]*?)(?=^@@ |$(?![\s\S]))/gm,(whole,o,ol,n,nl,body)=>{const a=body.split("\n").filter(l=>l.startsWith(" ")||l.startsWith("-")).map(l=>l.slice(1));const needle=a.join("\n"),at=s.indexOf(needle);if(at<0||s.indexOf(needle,at+1)>=0)throw Error("nonunique context");const line=s.slice(0,at).split("\n").length,out="@@ -"+line+","+ol+" +"+(line+delta)+","+nl+" @@\n"+body;delta+=+nl-+ol;return out})}).join("diff --git ");}
function extract(s,n){const m=s.match(new RegExp("  function "+n+"\\([^\\n]*\\) \\{[\\s\\S]*?\\n  \\}"));if(!m)throw Error("missing "+n);return m[0]}
async function run(source,mode){
 const h=extract(source,"mitMutationsSnapshot"),w=extract(source,"mcpMutationsSnapshot"),ack="function "+source.match(/    mutationsSnapshot\(nutzlast\) \{[\s\S]*?\n    \},/)[0].trim().slice(0,-1);
 const harness=[
 "return (async()=>{",
 "let DATEN={syncEpoch:1},gesperrt=false,now=0,timer=null,listener=null,save=null,sent=0,settled=0; const mutationsAktionen=new Map(),notes=[];",
 "const performance={now:()=>now},setTimeout=fn=>(timer=fn,1),clearTimeout=()=>{timer=null};",
 'const signal={aborted:mode==="preAbort",addEventListener:(n,f)=>{listener=f},removeEventListener:(n,f)=>{if(listener===f)listener=null}};',
 "function abortSignal(){signal.aborted=true;listener?.()}",
 "const MagnolieMcp={ToolError:class extends Error{constructor(code,msg){super(msg);this.code=code}}};",
 'const uid=()=>"test-token",_=s=>s,zettel=s=>notes.push(s);',
 'const Bruecke={vorhanden:!["noBridge","guiNoBridge"].includes(mode),sende:m=>{sent++;return mode!=="sendFail"}};',
 'function nachDauerhaftemSpeichern(ok,fail){save={ok,fail};if(mode==="abortSync"){abortSignal();ok();}}',
 h,w,ack,
 'if(mode==="lockedStart")gesperrt=true;',
 'const gui=mode.startsWith("gui");',
 'const p=(gui?new Promise((resolve,reject)=>mitMutationsSnapshot("pre-contact-merge",resolve,()=>reject({code:"snapshot_failed"}))):mcpMutationsSnapshot("pre-contact-merge",signal)).then(()=>{settled++;return "ok"},e=>{settled++;return e.code||e.message});',
 'if(mode==="abortPending")abortSignal();',
 'if(mode==="bookBefore")DATEN={syncEpoch:1}; if(mode==="epochBefore")DATEN.syncEpoch++; if(mode==="lockBefore")gesperrt=true; if(mode==="bridgeBefore")Bruecke.vorhanden=false;',
 'if(mode==="lateSave"||mode==="lateSaveFail")now=25001; if(gui)now=60000;',
 'if(mode==="saveFail"||mode==="lateSaveFail")save?.fail(Error("save"));else if(mode!=="abortSync")save?.ok();',
 'if(mode==="bookAfter")DATEN={syncEpoch:1}; if(mode==="epochAfter")DATEN.syncEpoch++; if(mode==="lockAfter")gesperrt=true; if(mode==="bridgeAfter")Bruecke.vorhanden=false;',
 'if(mode==="before")now=24999; if(mode==="boundary")now=25000; if(mode==="lateAck"||mode==="lateNegative")now=25001;',
 'if(mode==="timer"||mode==="timerLateAck"){now=25000;timer?.();if(mode==="timerLateAck")mutationsSnapshot({token:"test-token",ok:true});}',
 'else if(!["abortPending","abortSync","preAbort","lateSave","saveFail","sendFail","lateSaveFail"].includes(mode)&&sent)mutationsSnapshot({token:"test-token",ok:!["negative","lateNegative","guiFailure"].includes(mode)});',
 'if(mode==="duplicate")mutationsSnapshot({token:"test-token",ok:true}); if(mode==="lateSave"&&sent)mutationsSnapshot({token:"test-token",ok:true});',
 'const result=await p;return {result,sent,pending:mutationsAktionen.size,timer:timer!==null,listener:listener!==null,settled};})()'
 ].join("\n");return await new Function("mode",harness)(mode);
}
const modes={normal:["ok",1],before:["ok",1],boundary:["snapshot_timeout",1],lateAck:["snapshot_timeout",1],lateNegative:["snapshot_timeout",1],lateSave:["snapshot_timeout",0],timer:["snapshot_timeout",1],abortPending:["cancelled",0],abortSync:["cancelled",0],preAbort:["cancelled",0],saveFail:["snapshot_failed",0],sendFail:["snapshot_failed",1],negative:["snapshot_failed",1],duplicate:["ok",1],lateSaveFail:["snapshot_timeout",0],timerLateAck:["snapshot_timeout",1],guiLate:["ok",1],guiFailure:["snapshot_failed",1],guiNoBridge:["ok",0],noBridge:["native_unavailable",0],lockedStart:["source_changed",0],bookBefore:["source_changed",0],epochBefore:["source_changed",0],lockBefore:["source_changed",0],bridgeBefore:["native_unavailable",0],bookAfter:["source_changed",1],epochAfter:["source_changed",1],lockAfter:["source_changed",1],bridgeAfter:["native_unavailable",1]};
async function inspect(s,path,oldPatch,newPatch,relocate=false){
 if(relocate){oldPatch=adapt(oldPatch,s,path);newPatch=adapt(newPatch,s,path)}
 const old=apply(s,oldPatch,path),next=apply(s,newPatch,path);
 if(apply(next.source,newPatch,path,true).source!==s)throw Error("reverse mismatch");
 new Function(next.source);
 const rows=[];for(const [mode,expected] of Object.entries(modes)){
 const a=await run(old.source,mode),b=await run(next.source,mode);
 const ok=x=>x.result===expected[0]&&x.sent===expected[1]&&!x.pending&&!x.timer&&!x.listener&&x.settled===1;
 rows.push({mode,before:ok(a),after:ok(b),a,b});
 }return {rows,hunks:next.count};
}

(async()=>{const fs=require("node:fs"),[oldFile,newFile,...inputs]=process.argv.slice(2);if(!inputs.length)throw Error("provide source fixtures");const old=fs.readFileSync(oldFile,"utf8"),next=fs.readFileSync(newFile,"utf8");for(const input of inputs){const i=input.indexOf(":"),platform=input.slice(0,i),file=input.slice(i+1),path=platform==="linux"?"magnolie-organizer/web/anwendung.js":platform==="windows"?"magnolie-organizer-windows/app/web/anwendung.js":null;if(!path)throw Error("platform");const result=await inspect(fs.readFileSync(file,"utf8"),path,old,next,true);console.log(JSON.stringify({file,...result},null,2));if(result.rows.some(x=>!x.after))process.exitCode=1}})().catch(e=>{console.error(e);process.exitCode=1});
