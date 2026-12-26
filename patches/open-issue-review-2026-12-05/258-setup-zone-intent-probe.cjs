// #258 baseline reproduction. Not a product fix or native UI test.
// Usage: node 258-setup-zone-intent-probe.cjs path/to/anwendung.js [other.js ...]
// Run on an unmodified v2.0.34/main checkout. All data and I/O are synthetic.
"use strict";
function probe(source) {
  const start = source.indexOf("  function uebernehmeSetupAbsichten(nutzlast) {");
  const end = source.indexOf("\n  function kontaktAssistentAbschliessen(", start);
  if (start < 0 || end < 0) throw Error("setup handler not found");
  const handler = source.slice(start, end);
  const harness = `"use strict";
    let setupAbsichtenUebernommen=false, setupImportWarteschlange=[], setupSyncStarten=false, saves=0, timers=0;
    const DATEN={einstellungen:{allgemein:{},sync:{},adressen:{absender:"Test",landCode:"DE"},ort:{land:"DE"},regional:{timeZone:"Europe/Berlin",timeZoneManual:"Europe/Berlin",timeZoneManagement:"manual",language:"de"}},termine:[{id:"test",datum:"2026-12-26",zeit:"09:00"}],aufgaben:[]};
    const LAENDER=[], schulferienOhneRegion=()=>false,motivOrtNachweis=()=>({}),ortsStandardGeaendert=()=>{},Bruecke={vorhanden:false};
    const planeSpeichern=()=>{saves++}, setTimeout=()=>{timers++}, starteNaechstenSetupImport=()=>{};
    ${handler}
    const before=JSON.stringify(DATEN.einstellungen.regional), record=JSON.stringify(DATEN.termine);
    uebernehmeSetupAbsichten({setupSelections:payload});
    return {before,after:JSON.stringify(DATEN.einstellungen.regional),recordUnchanged:record===JSON.stringify(DATEN.termine),saves,timers};`;
  const run = new Function("payload", harness);
  const cases = [
    ["legacy", {}],
    ["hypothetical explicit Tokyo", {timeZone:"Asia/Tokyo",timeZoneManual:"Asia/Tokyo",timeZoneManagement:"manual"}],
    ["skip", {setupSkipped:true,timeZone:"Asia/Tokyo"}]
  ];
  return {handlerChars:handler.length, results:cases.map(([name,payload])=>{
    const a=run(payload);
    if(a.before!==a.after||!a.recordUnchanged||a.saves!==(name==="skip"?0:1)||a.timers!==(name==="skip"?0:1)) throw Error("baseline behavior changed: "+name);
    return {name,unchanged:a.before===a.after,saves:a.saves,timers:a.timers,recordUnchanged:a.recordUnchanged};
  })};
}
module.exports=probe;
if(typeof require==="function" && require.main===module) {
  const fs=require("node:fs");
  if(process.argv.length<3) throw Error("provide one or more anwendung.js paths");
  for(const path of process.argv.slice(2)) console.log(JSON.stringify({path,...probe(fs.readFileSync(path,"utf8"))}));
}
