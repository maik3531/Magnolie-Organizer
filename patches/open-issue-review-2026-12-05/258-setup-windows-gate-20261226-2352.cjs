// #258 controlled baseline probe; no native save or product fix.
"use strict";
function probe(src) {
 const extract=(start,end)=>{let i=src.indexOf(start),j=src.indexOf(end,i+start.length);if(i<0||j<0)throw Error("missing boundaries");return src.slice(i,j)};
 let save=extract("  function nachDauerhaftemSpeichern(", "\n  }\n")+ "\n  }\n";
 let imp=extract("  function starteNaechstenSetupImport()", "\n  function uebernehmeSetupAbsichten(");
 const run=new Function("flags",`let {initialisiert,antwortErhalten,gesperrt,synchronous}=flags; let wartendeSpeicherAktionen=[], events=[],setupImportLaeuft=false,setupImportWarteschlange=[{payload:{id:"synthetic"}}],setupSyncStarten=true; const _=x=>x, App={importErgebnis:x=>events.push("import:"+x.id)}, starteImport=()=>events.push("import"), starteSync=()=>events.push("sync"); function speichereJetzt(){events.push("save"); if(synchronous) wartendeSpeicherAktionen.shift().aktion();} ${save} ${imp} nachDauerhaftemSpeichern(()=>events.push("ack"),()=>events.push("failure")); if(flags.importNow) starteNaechstenSetupImport(); return {events,waiting:wartendeSpeicherAktionen.length};`);
 const specs=[
 ["pre-init",{initialisiert:false,antwortErhalten:true,gesperrt:false},["failure"],0],
 ["no-load-response",{initialisiert:true,antwortErhalten:false,gesperrt:false},["failure"],0],
 ["locked",{initialisiert:true,antwortErhalten:true,gesperrt:true},["failure"],0],
 ["delayed-ack",{initialisiert:true,antwortErhalten:true,gesperrt:false},["save"],1],
 ["synchronous-ack",{initialisiert:true,antwortErhalten:true,gesperrt:false,synchronous:true},["save","ack"],0],
 ["import-while-save-pending",{initialisiert:true,antwortErhalten:true,gesperrt:false,importNow:true},["save","import:synthetic"],1]];
 let results=specs.map(([name,flags,e,w])=>{let actual=run(flags);return {name,actual,pass:JSON.stringify(actual.events)===JSON.stringify(e)&&actual.waiting===w}});
 let start=src.indexOf("      uebernehmeSetupAbsichten(nutzlast);"), ready=src.indexOf("      initialisiert = true;",start), sync=src.indexOf("setTimeout(() => starteSync(true), 1500)",ready), auto=src.indexOf("setTimeout(aktualisiereAutomatischeZeitzone, 3000)",ready);
 results.push({name:"load-order",pass:start>=0&&ready>start&&sync>ready&&auto>ready,offsets:[start,ready,sync,auto]});
 if(results.some(x=>!x.pass))throw Error("Unexpected baseline; review contracts");
 return results;
}
module.exports=probe;
if(require.main===module){const fs=require("node:fs");if(process.argv.length<3)throw Error("provide anwendung.js paths");for(const path of process.argv.slice(2))console.log(JSON.stringify({path,results:probe(fs.readFileSync(path,"utf8"))}));}
