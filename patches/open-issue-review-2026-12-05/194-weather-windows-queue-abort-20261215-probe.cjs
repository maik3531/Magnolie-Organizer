// Node 22+: node 194-weather-windows-queue-abort-20261215-probe.cjs <checkout-main> <checkout-release>
// Uses adjacent previously delivered cache-owner probe for the four web patches; no real network.
const fs=require("node:fs"),path=require("node:path");
const paths=["magnolie-organizer-windows/BridgeDispatcher.cs","magnolie-organizer-windows/BridgeDispatcher.Background.cs","magnolie-organizer-windows/tests/BackgroundLifecycleTests.cs","magnolie-organizer-windows/app/web/anwendung.js","magnolie-organizer/web/anwendung.js"];
const a="                var originalContactReplyId = Text(parsed.RootElement, \"requestId\");\n                QueueNetworkCommand(() =>",aa="                var originalContactReplyId = Text(parsed.RootElement, \"requestId\");\n                var weatherReplyId = command == \"wetter\" ? Integer(parsed.RootElement, \"kennung\") : 0;\n                QueueNetworkCommand(() =>",c="                    : syncReplyId.Length == 0 ? null : code => form.SendAsync(\"App.syncMcpFehler\", new { nativeId = syncReplyId, code }));",cc="                    : command == \"wetter\" ? code => form.SendAsync(\"App.wetterErgebnis\",\n                        new { ok = false, fehler = T(\"Retrieval failed.\"), code, kennung = weatherReplyId })\n                    : syncReplyId.Length == 0 ? null : code => form.SendAsync(\"App.syncMcpFehler\", new { nativeId = syncReplyId, code }));",ta="        TestAssert.That(bridge.Split(\"await FencePhoneRestoreAsync();\").Length == 4, \"Not all restore routes fence phone work\");",tb="        TestAssert.That(bridge.Contains(\"var weatherReplyId = command == \\\"wetter\\\" ? Integer(parsed.RootElement, \\\"kennung\\\") : 0;\") &&\n            bridge.Contains(\": command == \\\"wetter\\\" ? code => form.SendAsync(\\\"App.wetterErgebnis\\\",\") &&\n            bridge.Contains(\"new { ok = false, fehler = T(\\\"Retrieval failed.\\\"), code, kennung = weatherReplyId }\"),\n            \"Weather queue abort lost the request-bound negative callback.\");\n        TestAssert.That(bridge.Split(\"await FencePhoneRestoreAsync();\").Length == 4, \"Not all restore routes fence phone work\");";
function once(s,a,b){if(s.indexOf(a)<0||s.indexOf(a)!==s.lastIndexOf(a))throw Error("Non-unique anchor "+a);return s.replace(a,b);}
function sourceChecks(bridge,background,test){
const candidate=once(once(bridge,a,aa),c,cc),candidateTest=once(test,ta,tb);
const checks={
  restoreBusy:background.includes('onAborted("native_busy")'),
  generationChanged:background.includes('onAborted("source_changed")'),
  failedWorker:background.includes('onAborted(error is OperationCanceledException ? "source_changed" : "native_operation_failed")'),
  forwardsCallback:background.includes("networkGeneration, onAborted: onAborted"),
  originalMissing:!bridge.includes('var weatherReplyId'),
  candidateScalar:candidate.includes(aa),
  candidateCallback:candidate.includes(cc),
  bridgeRoundtrip:once(once(candidate,cc,c),aa,a)===bridge,
  testRoundtrip:once(candidateTest,tb,ta)===test
};
if(Object.values(checks).some(v=>!v))throw Error("Failed source proof");
return {checks,candidate,candidateTest};
}
function loadPrior(s){
 const p=s.indexOf("function once("),e=s.indexOf("for(const path of process.argv.slice(2))");
 if(p<0||e<0)throw Error("Prior probe layout changed");
 const f=new Function(s.slice(p,e)+"\nreturn {prior,changes,transform,cacheChanges};")();
 return src=>{const p=f.prior(src),base=f.transform(p,f.changes(p));return f.transform(base,f.cacheChanges(base));};
}
function wireCases(s,guarded){
 const get=name=>{const a=s.indexOf("  function "+name+"("),b=s.indexOf("\n  function ",a+1);if(a<0||b<0)throw Error("Missing "+name);return s.slice(a,b).trimEnd();};
 const a=s.indexOf("  const wetterStand ="),state=s.slice(a,s.indexOf(";",a)+1);
 const methods=s.slice(s.indexOf(guarded?"  function wetterCacheAktuell()":"  function planeWetterAktualisierung()"),s.indexOf("  function zeichneWetter("));
 const start=s.indexOf("    wetterErgebnis(nutzlast)"),end=s.indexOf("    feiertageErgebnis(nutzlast)",start);
 const cb=s.slice(start,end);
 const factory=new Function(`
 let now=1000000, next=0, events=new Map(), sends=[], redraws=0, gesperrt=false;
 const Date={now:()=>now}, setTimeout=(fn,ms)=>{events.set(++next,{fn,at:now+ms});return next;}, clearTimeout=id=>events.delete(id);
 const newBook=()=>({einstellungen:{allgemein:{wetter:true,wetterOhneOrtAbrufen:false,wetterIntervall:180},adressen:{absender:"12345 Testort"}}});
 let DATEN=newBook(); const Bruecke={vorhanden:true,sende:v=>{sends.push({...v});return true;}};
 const _=s=>s, gueltigesISO=s=>/^\\d{4}-\\d{2}-\\d{2}$/.test(s), zustand={sektion:"kalender"}, zeichneAlles=()=>{redraws++;};
 ${state}
 ${get("wetterOrtAusAbsender")}
 ${get("wetterSchluessel")}
 ${get("wetterIntervallMillis")}
 ${methods}
 const App={${cb}};
 return {start:fordereWetterAn,state:wetterStand,sends,events,redraws:()=>redraws,now:()=>now,
    replace:()=>{DATEN=newBook();},
    reply:(kennung,code)=>App.wetterErgebnis({kennung,ok:false,fehler:"Retrieval failed.",code})};
 `);
 const cases=[];
 const check=(name,fn)=>{try{cases.push({name,pass:!!fn(factory())});}catch(e){cases.push({name,pass:false,error:String(e)});}};
 for(const code of ["native_busy","source_changed","native_operation_failed"]){
  check(code+" current request terminates immediately and keeps failure backoff",h=>{h.start();h.reply(h.sends[0].kennung,code);return !h.state.laeuft&&h.state.fehler==="Retrieval failed."&&h.state.daten===null&&h.redraws()===1&&h.events.size===1&&[...h.events.values()][0].at===h.now()+900000;});
  check(code+" mismatched request does not terminate current request",h=>{h.start();h.reply(h.sends[0].kennung+1,code);return h.state.laeuft&&!h.state.fehler&&h.redraws()===0;});
  if(guarded){
   check(code+" duplicate after completion has no effect",h=>{h.start();const id=h.sends[0].kennung;h.reply(id,code);h.reply(id,code);return h.redraws()===1&&!h.state.laeuft&&h.events.size===1;});
   check(code+" old book reply cannot assign error cache to replacement",h=>{h.start();const id=h.sends[0].kennung;h.replace();h.start();h.reply(id,code);return h.sends.length===2&&h.state.laeuft&&h.state.kennung===h.sends[1].kennung&&!h.state.fehler;});
  }
 }
 return cases;
}
const prior=loadPrior(fs.readFileSync(path.join(__dirname,"194-weather-cache-owner-20261215-probe.cjs"),"utf8"));
for(const root of process.argv.slice(2)){const files=paths.map(p=>fs.readFileSync(path.join(root,p),"utf8"));const {checks}=sourceChecks(...files.slice(0,3));const rows=files.slice(3).map((s,i)=>({path:paths[i+3],original:wireCases(s,false),combinedWeb:wireCases(prior(s),true)}));console.log(JSON.stringify({root,checks,rows},null,2));if(rows.some(r=>[...r.original,...r.combinedWeb].some(x=>!x.pass)))process.exitCode=1;}
