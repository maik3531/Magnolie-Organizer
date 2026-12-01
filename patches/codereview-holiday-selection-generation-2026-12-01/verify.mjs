import fs from "node:fs";
import path from "node:path";
async function probe(src){
 function fn(name){const start=src.indexOf("  function "+name+"(");if(start<0)throw Error("missing "+name);const end=src.indexOf("\n  }",start);if(end<0)throw Error("end "+name);return src.slice(start,end+4)}
 const start=src.indexOf("  let feiertageLaufen = false;"),end=src.indexOf("  function starteSetupFerienAbruf()",start);
 const cbStart=src.indexOf("    feiertageErgebnis(nutzlast) {"),cbEnd=src.indexOf("\n    },",cbStart);
 const callback=src.slice(cbStart,cbEnd+6).replace("    feiertageErgebnis(","    function feiertageErgebnis(").replace(/,$/,"");
 const pieces=src.slice(start,end)+["feiertagsAuswahlPasst","feiertagsAbrufDaten","starteFeiertage","wendeOrtAuswahlDatenAn","entferneFeiertageDaten","mcpFeiertagWerkzeuge"].map(fn).join("\n")+callback;
 const run=new Function(`return (async()=> {
 const LAENDER=[{code:"DE",regionen:[["DE-SN","Sachsen"],["DE-BY","Bayern"]]}];
 const makeBook=()=>({einstellungen:{ort:{land:"DE",landName:"DE",region:"DE-SN",regionName:"Sachsen",alleRegionen:false,ferien:true,feiertage:true,setupFerienAbruf:false,abgerufen:0,jahre:[],motivLand:"DE",motivRegion:"DE-SN"}},feiertage:[{id:"old"}]});
 let DATEN=makeBook(), imports=0, saves=0, nativeResolve, nativeStarted;
 const $=q=>q==="#einstellungen-schleier"?{classList:{contains:()=>true}}:null;
 const Bruecke={vorhanden:true,sende:()=>{}}, _=x=>x, zettel=()=>{}, ortStandAktualisieren=()=>{}, ortStandText=()=>"", zeichneAlles=()=>{}, baueEinstellungen=()=>{}, planeSpeichern=()=>{saves++};
 const schulferienOhneRegion=()=>false, kalenderLandName=c=>c?.code||"",kalenderRegionName=(c,code,name)=>name,motivOrtNachweis=o=>({motivLand:o.motivLand,motivRegion:o.motivRegion});
 const wendeFeiertageDatenAn=()=>{imports++; DATEN.feiertage.push({id:"received"});return 1},mcpNativeAntwort=()=>{},mcpEditorPruefen=()=>{},mcpSchreiben=async(s,f)=>f(),personalSyncHash=async()=>"hash",kopie=x=>JSON.parse(JSON.stringify(x));
 const MagnolieMcp={ToolError:class extends Error{constructor(code,msg){super(msg);this.code=code}}};
 const mcpNativeAufruf=()=>new Promise(resolve=>{nativeResolve=resolve;nativeStarted()});
 ${pieces}
 const result=[], reply={feiertage:[{id:"received"}],jahre:[2026]};
 const check=(name,ok)=>result.push({name,ok:!!ok});
 const reset=()=>{DATEN=makeBook();feiertageLaufen=false;feiertageAnfrage=null;imports=0;saves=0};
 const change=region=>wendeOrtAuswahlDatenAn({region});
 reset();starteFeiertage([2026]);change("DE-BY");change("DE-SN");feiertageErgebnis(reply);check("GUI A-B-A rejected",imports===0&&saves===0&&!feiertageLaufen);
 reset();starteFeiertage([2026]);entferneFeiertageDaten();feiertageErgebnis(reply);check("GUI clear while retrieving remains cleared",imports===0&&saves===0&&DATEN.feiertage.length===0&&!feiertageLaufen);
 reset();starteFeiertage([2026]);change("DE-BY");feiertageErgebnis(reply);check("GUI A-B rejected",imports===0);
 reset();starteFeiertage([2026]);change("DE-SN");feiertageErgebnis(reply);check("GUI unchanged scope accepted",imports===1&&saves===1);
 reset();starteFeiertage([2026]);wendeOrtAuswahlDatenAn({feiertage:false});feiertageErgebnis(reply);check("GUI visibility-only change accepted",imports===1);
 reset();starteFeiertage([2026]);check("invalid region rejected",change("PL-X")===false);feiertageErgebnis(reply);check("GUI invalid update does not invalidate",imports===1);
 reset();starteFeiertage([2026]);wendeOrtAuswahlDatenAn({ferien:false});wendeOrtAuswahlDatenAn({ferien:true});feiertageErgebnis(reply);check("GUI school opt-out/in rejected",imports===0);
 reset();starteFeiertage([2026]);DATEN=makeBook();feiertageErgebnis(reply);check("GUI replaced book rejected",imports===0);
 reset();starteFeiertage([2026]);change("DE-BY");change("DE-SN");starteFeiertage([2027]);feiertageErgebnis(reply);starteFeiertage([2026]);feiertageErgebnis(reply);check("GUI fresh request succeeds after stale reply",imports===1&&saves===1);
 async function mcpCase(name,mutate,expect){reset();let started=new Promise(resolve=>{nativeStarted=resolve});const tool=mcpFeiertagWerkzeuge().find(x=>x.name==="organizer_holidays_retrieve");let p=tool.call({expected_revision:"hash",years:[2026]},{aborted:false}).then(()=>({ok:true}),e=>({ok:false,code:e.code}));await started;mutate();nativeResolve(reply);let v=await p;check(name,expect?v.ok&&imports===1:!v.ok&&v.code==="conflict"&&imports===0);}
 await mcpCase("MCP A-B-A rejected",()=>{change("DE-BY");change("DE-SN")},false);
 await mcpCase("MCP unchanged accepted",()=>{},true);
 await mcpCase("MCP A-B rejected",()=>change("DE-BY"),false);
 return result;
 })()`);
 return await run();
}
for(const p of ["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"]) { const result=await probe(fs.readFileSync(path.join(process.argv[2]||".",p),"utf8")); console.log(p, result); if(result.some(x=>!x.ok)) process.exitCode=1; }
