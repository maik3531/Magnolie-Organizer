const probe = function(src,registry){
 const fn=n=>{const i=src.indexOf("  function "+n+"("),j=src.indexOf("\n  }",i);if(i<0||j<0)throw Error(n);return src.slice(i,j+4)};
 const a=src.indexOf("  const LAENDER = ["),b=src.indexOf("\n  ];",a);
 const names=["legacySchulbereich","normalisiereSchulbereichAuswahl","aktualisiereSchulbereichAuswahl","schulbereichAbrufKompatibel","wendeOrtAuswahlDatenAn","mcpFeiertagWerkzeuge","hatSchulferiengruppen","schulferienOhneRegion"];
 if(src.includes("  function expliziteSchulbereiche("))names.push("expliziteSchulbereiche");
 return new Function("registry",`return (async()=>{
 const msgid=x=>x,holidaySourceRouting=registry;
 ${src.slice(a,b+5)}
 ${names.map(fn).join("\n")}
 let DATEN,generation=0,feiertageLaufen=false,stand=0;
 const kalenderLandName=l=>l?.code||"",kalenderRegionName=(l,k,n)=>n,motivOrtNachweis=()=>({}),ortStandAktualisieren=()=>stand++,entwerteFeiertagsAbrufe=()=>generation++,feiertagsAuswahlGeneration=()=>generation,kopie=x=>JSON.parse(JSON.stringify(x));
 const MagnolieMcp={ToolError:class extends Error{constructor(code,msg){super(msg);this.code=code;}}},mcpEditorPruefen=()=>{},personalSyncHash=async s=>s,mcpSchreiben=async(s,f)=>f();
 const known={version:1,country:"PL",region:"PL-DS",scope:"general-public-school"},unknown={...known,scope:"vocational-school"},cz={version:1,country:"CZ",region:"CZ-PR-1-5",scope:"general-school-calendar"};
 const reset=(k=unknown,ferien=true)=>{DATEN={einstellungen:{ort:{land:"PL",region:"PL-DS",alleRegionen:false,ferien,schulbereichAuswahl:k,setupFerienAbruf:false,abgerufen:123,jahre:[2026],abrufNachweis:{old:true}}},feiertage:[{id:"old"}]};generation=0;stand=0;feiertageLaufen=false;};
 const out=[],check=(name,ok)=>out.push({name,ok:!!ok}),eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b),ort=()=>DATEN.einstellungen.ort,tools=mcpFeiertagWerkzeuge(),read=tools.find(x=>x.name==="organizer_holidays_read"),update=tools.find(x=>x.name==="organizer_holidays_settings_update"),call=async args=>{try{const info=await read.call();await update.call({expected_revision:info.revision,...args},{aborted:false});return "ok"}catch(e){return e.code||e.message}};
 reset();let info=await read.call();check("discover exact PL profile while saved one is unavailable",eq(info.school_scopes,[known]));check("read retains incompatible choice",eq(info.settings.schulbereichAuswahl,unknown));check("scope alone accepted by schema",update.inputSchema.anyOf.some(x=>eq(x.required,["school_scope"]))&&update.inputSchema.properties.school_scope?.maxLength===128);
 check("explicit replacement without moving region",await call({school_scope:known.scope})==="ok"&&eq(ort().schulbereichAuswahl,known)&&ort().region==="PL-DS");
 check("selection invalidates earlier requests",generation===1);check("same choice does not invalidate again",await call({school_scope:known.scope})==="ok"&&generation===1);
 check("old imported data and receipt untouched",eq(DATEN.feiertage,[{id:"old"}])&&eq(ort().abrufNachweis,{old:true})&&ort().abgerufen===123);
 reset();let before=JSON.stringify(DATEN);check("invalid scope with combined country change rejected atomically",await call({country:"CZ",region:"CZ-PR-1-5",school_scope:known.scope})==="invalid_selection"&&JSON.stringify(DATEN)===before&&generation===0&&stand===0);
 reset();check("explicit CZ profile with country and region",await call({country:"CZ",region:"CZ-PR-1-5",school_scope:cz.scope})==="ok"&&eq(ort().schulbereichAuswahl,cz));info=await read.call();check("discover exact CZ profile",eq(info.school_scopes,[cz]));
 reset(unknown,false);check("selection independent of inclusion",await call({school_scope:known.scope})==="ok"&&eq(ort().schulbereichAuswahl,known)&&ort().ferien===false);
 check("enable school holidays later retains choice",await call({school_holidays:true})==="ok"&&eq(ort().schulbereichAuswahl,known)&&ort().ferien===true);
 reset();before=JSON.stringify(DATEN);check("unavailable school type rejected",await call({school_scope:"vocational-school"})==="invalid_selection"&&JSON.stringify(DATEN)===before&&generation===0);
 reset();before=JSON.stringify(DATEN);check("foreign region rejected without partial mutation",await call({country:"CZ",region:"PL-DS",school_scope:cz.scope})!=="ok"&&JSON.stringify(DATEN)===before&&generation===0);
 reset();await call({country:"DE",region:"DE-SN"});info=await read.call();check("no invented DE scope",eq(info.school_scopes,[]));before=JSON.stringify(DATEN);check("no activation of unsupported DE profile",await call({school_scope:known.scope})==="invalid_selection"&&JSON.stringify(DATEN)===before);
 reset();info=await read.call();await call({school_scope:known.scope});try{await update.call({expected_revision:info.revision,school_scope:known.scope},{aborted:false});check("old revision rejected",false)}catch(e){check("old revision rejected",e.code==="conflict")}
 reset();before=JSON.stringify(DATEN);check("empty explicit scope rejected",await call({school_scope:""})==="invalid_selection"&&JSON.stringify(DATEN)===before);
 reset();const source=registry.sources["pl-men-general"];const status=source.status;source.status="blocked";info=await read.call();check("blocked source not offered",eq(info.school_scopes,[]));before=JSON.stringify(DATEN);check("blocked source cannot be explicitly selected",await call({school_scope:known.scope})==="invalid_selection"&&JSON.stringify(DATEN)===before);source.status=status;
 reset();let count=0;if(typeof expliziteSchulbereiche==="function"){for(const p of Object.values(registry.sources))if(p.country==="PL"||p.country==="CZ")for(const region of p.regions){const list=expliziteSchulbereiche({land:p.country,region,alleRegionen:false,ferien:false});if(list.length===1&&list[0].scope===p.scope&&list[0].region===region)count++}}check("all 94 actual PL/CZ regions discover their one known scope",count===94);
 return out;
 })()`)(registry);
};
import fs from 'node:fs';
const registry=JSON.parse(fs.readFileSync('contracts/holiday-source-routing.json','utf8'));
for(const p of ["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"]) {const results=await probe(fs.readFileSync(p,'utf8'),registry);console.log(p,results);if(results.some(x=>!x.ok))process.exitCode=1;}
