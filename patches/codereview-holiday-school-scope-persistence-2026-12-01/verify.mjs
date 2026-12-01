const probe = function probe(src,reg){
 const fn=n=>{const i=src.indexOf("  function "+n+"("),j=src.indexOf("\n  }",i);if(i<0||j<0)throw Error(n);return src.slice(i,j+4);};
 const a=src.indexOf("    const or = (e.ort"),b=src.indexOf("    const sch = ",a);if(a<0||b<0)throw Error("normalization");
 const norm=src.slice(a,b);
 const helpers=src.includes("  function legacySchulbereich(")?["legacySchulbereich","normalisiereSchulbereichAuswahl","aktualisiereSchulbereichAuswahl","schulbereichAbrufKompatibel"].map(fn).join("\n"):"";
 const start=src.indexOf("  const LAENDER = ["),end=src.indexOf("\n  ];",start);if(start<0||end<0)throw Error("LAENDER"); const countries=src.slice(start,end+5); const routing=src.split("\n").find(l=>l.startsWith("  const holidaySourceRouting = "));if(!routing)throw Error("routing");
 const pieces=helpers+"\n"+["wendeOrtAuswahlDatenAn","starteFeiertage","feiertagsAbrufDaten","mcpFeiertagWerkzeuge","uebernehmeSetupAbsichten","hatSchulferiengruppen","schulferienOhneRegion"].map(fn).join("\n");
 const execute=new Function("registry",`return (async()=> {
 const msgid=x=>x;
 ${routing}
 ${countries}
 const S=x=>String(x??""),N=x=>Number(x)||0,motivOrtNachweis=()=>({}),normalisiereFeiertagsAbrufNachweis=()=>null,normalisiereFeiertagsAbrufVerlauf=()=>[],kalenderLandName=c=>c?.code||"",kalenderRegionName=(c,r,n)=>n,ortStandAktualisieren=()=>{},_=x=>x;
 const normalize=raw=>{const e={ort:raw},d={einstellungen:{ort:{}}};${norm};return d.einstellungen.ort};
 let DATEN={einstellungen:{ort:{},allgemein:{},adressen:{absender:"existing"},regional:{}},feiertage:[]},setupAbsichtenUebernommen=false,setupImportWarteschlange=[],setupSyncStarten=false,generation=0,feiertageLaufen=false,feiertageAnfrage=null,letzteSchulferienAbrufe=new WeakMap(),sent=[],errors=[];
 const planeSpeichern=()=>{},setTimeout=()=>{},starteNaechstenSetupImport=()=>{};
 const feiertagsAuswahlGeneration=()=>generation,entwerteFeiertagsAbrufe=()=>generation++,Bruecke={vorhanden:true,sende:v=>sent.push(v)},$=()=>null,zettel=v=>errors.push(v),kopie=x=>JSON.parse(JSON.stringify(x));
 const MagnolieMcp={ToolError:class extends Error{constructor(code,msg){super(msg);this.code=code;}}},mcpEditorPruefen=()=>{},personalSyncHash=async s=>s,mcpSchreiben=async(s,f)=>f(),mcpNativeAufruf=async(cmd,args)=>{sent.push(args);return {jahre:args.jahre,feiertage:[]}},wendeFeiertageDatenAn=()=>0;
 ${pieces}
 const out=[],check=(name,ok)=>out.push({name,ok:!!ok}),eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
 const old={land:"PL",region:"PL-DS",ferien:true,alleRegionen:false},pl={version:1,country:"PL",region:"PL-DS",scope:"general-public-school"},cz={version:1,country:"CZ",region:"CZ-PR-1-5",scope:"general-school-calendar"},voc={...pl,scope:"vocational-school"};
 let o=normalize(old);check("PL exact legacy",eq(o.schulbereichAuswahl,pl));check("round trip",eq(normalize(JSON.parse(JSON.stringify(o))).schulbereichAuswahl,pl));
 check("CZ exact district",eq(normalize({...old,land:"CZ",region:"CZ-PR-1-5"}).schulbereichAuswahl,cz));
 const profileRegions=Object.values(registry.sources).filter(p=>p.art==="school-holiday").flatMap(p=>p.regions.map(region=>({country:p.country,region,scope:p.scope})));check("all "+profileRegions.length+" real profile regions migrate",profileRegions.length===94&&profileRegions.every(p=>eq(normalize({land:p.country,region:p.region,ferien:true}).schulbereichAuswahl,{version:1,...p})));
 check("no foreign region",normalize({...old,region:"CZ-PR-1-5"}).schulbereichAuswahl===undefined);
 const pending={...pl,scope:""}; check("defaulted consent pending",eq(normalize({...old,ferien:undefined}).schulbereichAuswahl,pending)); check("defaulted consent remains pending after reload",eq(normalize(JSON.parse(JSON.stringify(normalize({...old,ferien:undefined})))).schulbereichAuswahl,pending));
 check("retired all-region does not migrate",eq(normalize({...old,alleRegionen:true}).schulbereichAuswahl,pending)); check("retired all-region remains pending after reload",eq(normalize(JSON.parse(JSON.stringify(normalize({...old,alleRegionen:true})))).schulbereichAuswahl,pending));
 check("no DE inference",normalize({...old,land:"DE",region:"DE-SN"}).schulbereichAuswahl===undefined);
 check("unknown explicit key preserved",eq(normalize({...old,schulbereichAuswahl:voc}).schulbereichAuswahl,voc));
 check("malformed explicit choice stays unavailable",normalize({...old,schulbereichAuswahl:{scope:"x"}}).schulbereichAuswahl===null);
 check("opt-out keeps explicit key",eq(normalize({...old,ferien:false,schulbereichAuswahl:voc}).schulbereichAuswahl,voc));
 DATEN.einstellungen.ort=normalize(old);wendeOrtAuswahlDatenAn({region:"PL-MZ"});check("explicit region changes bound key",DATEN.einstellungen.ort.schulbereichAuswahl?.region==="PL-MZ");wendeOrtAuswahlDatenAn({land:"DE",region:"DE-SN"});check("change country clears previous key",!Object.prototype.hasOwnProperty.call(DATEN.einstellungen.ort,"schulbereichAuswahl"));
 DATEN.einstellungen.ort=normalize({...old,schulbereichAuswahl:voc});wendeOrtAuswahlDatenAn({ferien:false});wendeOrtAuswahlDatenAn({ferien:true});check("toggle cannot replace unavailable choice",eq(DATEN.einstellungen.ort.schulbereichAuswahl,voc));
 const reset=raw=>{DATEN.einstellungen.ort=normalize(raw);sent=[];errors=[];feiertageLaufen=false;};
 reset(old);starteFeiertage([2026]);check("legacy GUI dispatch",sent.length===1);
 reset({...old,schulbereichAuswahl:voc});starteFeiertage([2026]);check("unknown GUI scope rejected",sent.length===0&&errors.length===1&&!feiertageLaufen);
 reset({...old,schulbereichAuswahl:{...pl,region:"PL-MZ"}});starteFeiertage([2026]);check("mismatched stored key rejected",sent.length===0&&errors.length===1);
 reset({...old,ferien:false,schulbereichAuswahl:voc});starteFeiertage([2026]);check("holiday-only GUI remains available",sent.length===1&&sent[0].ferien===false);
 reset({...old,schulbereichAuswahl:voc});let tools=mcpFeiertagWerkzeuge(),read=tools.find(t=>t.name==="organizer_holidays_read"),retrieve=tools.find(t=>t.name==="organizer_holidays_retrieve");let info=await read.call();check("MCP read includes explicit key",eq(info.settings.schulbereichAuswahl,voc));let rejected=false;try{await retrieve.call({expected_revision:info.revision,years:[2026]},{aborted:false})}catch(e){rejected=e.code==="invalid_selection"}check("MCP rejects unknown scope",rejected&&sent.length===0&&!feiertageLaufen);
 reset(old);info=await read.call();await retrieve.call({expected_revision:info.revision,years:[2026]},{aborted:false});check("MCP legacy dispatch",sent.length===1);
 const setup=raw=>{setupAbsichtenUebernommen=false;uebernehmeSetupAbsichten({setupAbsichten:raw});};
 reset({land:"DE",region:"DE-SN",ferien:true});setup({country:"PL",state:"PL-DS",addressChanged:true});
 check("address-only setup marks selection pending",eq(DATEN.einstellungen.ort.schulbereichAuswahl,pending));
 DATEN.einstellungen.ort=normalize(JSON.parse(JSON.stringify(DATEN.einstellungen.ort)));
 check("address-only pending survives reload",eq(DATEN.einstellungen.ort.schulbereichAuswahl,pending));
 starteFeiertage([2026]);check("address-only pending blocks school dispatch",sent.length===0&&errors.length===1);
 wendeOrtAuswahlDatenAn({ferien:false});wendeOrtAuswahlDatenAn({ferien:true});
 check("explicit opt-in resolves pending existing legacy type",eq(DATEN.einstellungen.ort.schulbereichAuswahl,pl));
 reset({land:"DE",region:"DE-SN",ferien:true});setup({country:"PL",state:"PL-DS",addressChanged:true,schoolHolidays:true,schoolHolidayRegion:"PL-DS"});
 check("explicit setup opt-in binds known type",eq(DATEN.einstellungen.ort.schulbereichAuswahl,pl));
 reset({...old,schulbereichAuswahl:voc});setup({country:"PL",state:"PL-DS",addressChanged:true,schoolHolidays:true,schoolHolidayRegion:"PL-DS"});
 check("same setup does not replace unavailable type",eq(DATEN.einstellungen.ort.schulbereichAuswahl,voc));
 holidaySourceRouting.sources.test={...holidaySourceRouting.sources["pl-men-general"],scope:"vocational-school",years:[2029]};holidaySourceRouting.policies.find(p=>p.country==="PL"&&p.art==="school-holiday").sources.push("test");
 reset(old);starteFeiertage([2026]);check("future competing type fails closed",sent.length===0&&errors.length===1);
 return out;
 })()`);
 return execute(reg);
};
import fs from 'node:fs';
const registry=JSON.parse(fs.readFileSync('contracts/holiday-source-routing.json','utf8'));
for(const p of ["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"]){const r=await probe(fs.readFileSync(p,'utf8'),registry);console.log(p,r);if(r.some(t=>!t.ok))process.exitCode=1;}
