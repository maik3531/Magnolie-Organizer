import fs from 'node:fs';
function probe(src){
 const fn=n=>{const i=src.indexOf("  function "+n+"("),j=src.indexOf("\n  }",i);if(i<0||j<0)throw Error(n);return src.slice(i,j+4)};
 const pieces=src.slice(src.indexOf("  let feiertageLaufen = false;"),src.indexOf("  function starteSetupFerienAbruf()"))+["uebernehmeSetupAbsichten","starteSetupFerienAbruf","entferneFeiertageDaten"].map(fn).join("\n");
 return new Function(`
 const LAENDER=[{code:"DE",regionen:[["DE-SN","Sachsen"],["DE-BY","Bayern"]]}];
 const makeBook=()=>({einstellungen:{ort:{land:"DE",region:"DE-SN",regionName:"Sachsen",alleRegionen:false,ferien:true,feiertage:true,setupFerienAbruf:true,jahre:[]},allgemein:{},adressen:{absender:"existing"},regional:{}},feiertage:[{id:"old"}]});
 let DATEN=makeBook(),setupAbsichtenUebernommen=false,setupImportWarteschlange=[],setupSyncStarten=false,pending=[],calls=[];
 const schulferienOhneRegion=()=>false,_=x=>x,motivOrtNachweis=()=>({}),planeSpeichern=()=>{},setTimeout=()=>{},starteNaechstenSetupImport=()=>{},Bruecke={vorhanden:false};
 const nachDauerhaftemSpeichern=f=>pending.push(f),organizerDatumzeitTeile=()=>({jahr:2026}),starteFeiertage=j=>calls.push(j),ortStandAktualisieren=()=>{};
 ${pieces}
 const result=[],check=(name,ok)=>result.push({name,ok:!!ok});
 const reset=()=>{DATEN=makeBook();setupAbsichtenUebernommen=false;pending=[];calls=[]};
 const setup=(region,ferien=true)=>uebernehmeSetupAbsichten({setupAbsichten:{country:"DE",state:region,addressChanged:true,schoolHolidays:ferien,schoolHolidayRegion:region==="Sachsen"?"DE-SN":"DE-BY"}});
 const finish=()=>pending.shift()();
 reset();starteSetupFerienAbruf();finish();check("unchanged SaveACK dispatches once",calls.length===1&&calls[0].join(",")==="2026,2027");
 reset();starteSetupFerienAbruf();entferneFeiertageDaten();finish();check("clear invalidates pending SaveACK",calls.length===0);
 reset();starteSetupFerienAbruf();setup("Bayern");setupAbsichtenUebernommen=false;setup("Sachsen");finish();check("setup A-B-A rejects old callback",calls.length===0);
 reset();starteSetupFerienAbruf();setup("Sachsen",false);setupAbsichtenUebernommen=false;setup("Sachsen");finish();check("setup opt-out/in rejects old callback",calls.length===0);
 reset();starteSetupFerienAbruf();DATEN.einstellungen.ort={...DATEN.einstellungen.ort};finish();check("replaced settings object rejects callback",calls.length===0);
 reset();starteSetupFerienAbruf();DATEN=makeBook();finish();check("replaced book rejects callback",calls.length===0);
 reset();starteSetupFerienAbruf();setup("Sachsen");finish();check("unchanged setup preserves callback",calls.length===1);
 reset();let g=feiertagsAuswahlGeneration();setup("Bayern");check("setup direct change bumps generation",feiertagsAuswahlGeneration()===g+1);
 reset();starteSetupFerienAbruf();entwerteFeiertagsAbrufe();finish();starteSetupFerienAbruf();finish();check("fresh callback after stale callback succeeds",calls.length===1);
 return result;
 `)()
}
for(const p of ['magnolie-organizer/web/anwendung.js','magnolie-organizer-windows/app/web/anwendung.js']){const r=probe(fs.readFileSync(p,'utf8'));console.log(p,r);if(r.some(x=>!x.ok))process.exitCode=1;}
