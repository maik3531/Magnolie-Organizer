// Usage: node 1403-local-import-owner-20261227-0552.cjs path/to/anwendung.js
// Controlled original-method tests; synthetic state, no native or file I/O except reading the source.
function probe(src) {
  function method(name) {const a=src.indexOf("  function "+name+"("),b=src.indexOf("\n  function ",a+10);if(a<0||b<=a)throw Error(name);return src.slice(a,b)}
  const a=src.indexOf("    importErgebnis(nutzlast,"),b=src.indexOf("\n    printErgebnis(",a);if(a<0||b<=a)throw Error("callback");
  const names=["starteImport","wendeDateiImportDatenAn","mergeTermine"];if(src.includes("  function pruefeSchulferienImport("))names.push("pruefeSchulferienImport","schulferienImportRegeln");
  const factory=new Function(`
   const kopie=x=>JSON.parse(JSON.stringify(x)), book=(name,epoch="e1")=>({name,syncEpoch:epoch,termine:[],einstellungen:{erinnerung:{schulferienQuellen:[]}}});
   let DATEN=book("A"), gesperrt=false, setupImportLaeuft=false, updateGeneration=1, mcpRestoreAktiv=null, ids=0;
   const sent=[], saves=[], messages=[], timers=[], rpc=[], schulferienImportAnfragen=new Map(), alteAndroidTerminPlaene=new WeakMap();
   const Bruecke={vorhanden:true,sende:x=>{sent.push(kopie(x));return true}}, _=x=>x, zettel=x=>messages.push(x), uebersetzt=x=>x, uebersetztMehrzahl=(a,b,n)=>n+" items",
     mitMutationsSnapshot=(reason,fn)=>fn(), setTimeout=(fn,delay)=>timers.push(fn), starteNaechstenSetupImport=()=>{}, zeichneAlles=()=>{},
     planeSpeichern=()=>saves.push({book:DATEN.name,epoch:DATEN.syncEpoch,generation:updateGeneration,locked:gesperrt,restore:!!mcpRestoreAktiv}),
     mcpNativeAntwort=(p,m)=>rpc.push({p,m}), uid=()=>String(++ids), syncUid=()=>String(++ids),
     alteAndroidTerminKandidaten=()=>[], alteAndroidTerminIdentitaet=()=>null, schulferienQuelle=()=>null,
     kalenderQuellenKennung=x=>String(x||""), gueltigesISO=x=>/^\\d{4}-\\d{2}-\\d{2}$/.test(x||""), normalisiereTermine=x=>kopie(x),
     leseWiederholung=x=>x||null, hatIcsAusnahme=()=>false;
   ${names.map(method).join("\n")}
   const App={${src.slice(a,b)}};
   return {dispatch:()=>starteImport("lokal",false,"thunderbird"), change:()=>{DATEN=book("B");updateGeneration++}, reopen:()=>{DATEN=book("A");updateGeneration++}, rebuild:()=>{DATEN=kopie(DATEN)}, epoch:()=>{DATEN.syncEpoch="e2"}, reply:(extra={})=>App.importErgebnis({art:"lokal",abgebrochen:false,termine:[{uid:"fixture-event",datum:"2027-01-03",titel:"Synthetic event"}],...extra}), read:()=>({book:DATEN.name,epoch:DATEN.syncEpoch,generation:updateGeneration,termine:DATEN.termine.map(t=>t.uid),sent,saves,rpc:rpc.length})};
  `);
  const cases=[["same book",s=>{},1],["same epoch rebuild",s=>s.rebuild(),1],["different book",s=>s.change(),0],["same content reopen",s=>s.reopen(),0],["changed epoch",s=>s.epoch(),0],["MCP routing",s=>{},0,{requestId:"fixture-rpc"}]];
  return cases.map(([name,mutate,wanted,extra])=>{try{const s=factory();s.dispatch();mutate(s);s.reply(extra);const o=s.read();return {name,wanted,observed:o.termine.length,pass:o.termine.length===wanted&&o.saves.length===wanted&&o.sent.length===1&&o.rpc===(extra?1:0),...o}}catch(e){return{name,error:String(e)}}});
}
function noteProbe(src) {
 const a=src.indexOf("  function mergeNotizen("),b=src.indexOf("\n  function ",a+10);
 if(a<0||b<=a)throw Error("mergeNotizen");
 return new Function(`
 const DATEN={notizen:[],notizbuecher:[{id:"b"}]},zustand={notizen:{notizbuchId:"b"}};let i=0;
 const kanonischerText=x=>String(x||"").trim().toLowerCase(),saubereNotizAnhaenge=x=>x||[],saeubereHtml=x=>x,textZuHtml=x=>x,uid=()=>String(++i),isoHeute=()=>"2026-12-27",_=x=>x,zettel=()=>{},ersteZeile=x=>x.split("\\n")[0];
 ${src.slice(a,b)}
 const a=mergeNotizen([{titel:"A|B",text:"C"},{titel:"A",text:"B|C"}]),b=mergeNotizen([{titel:"A|B",text:"C"}]);
 return {neu:a.neu,doppelt:a.doppelt,repeatNeu:b.neu,repeatDoppelt:b.doppelt,rows:DATEN.notizen.length,pass:a.neu===2&&a.doppelt===0&&b.neu===0&&b.doppelt===1&&DATEN.notizen.length===2};`)();
}
const src=require("node:fs").readFileSync(process.argv[2],"utf8"); const cases=probe(src),notes912=noteProbe(src); console.log(JSON.stringify({cases,notes912},null,2));if(!cases.every(c=>c.pass)||!notes912.pass)process.exitCode=1;
