const probe = function(src,registry){
 const fn=n=>{const i=src.indexOf("  function "+n+"("),j=src.indexOf("\n  }",i);if(i<0||j<0)throw Error(n);return src.slice(i,j+4);};
 const a=src.indexOf("  const LAENDER = ["),b=src.indexOf("\n  ];",a);
 const names=["legacySchulbereich","schulbereichAbrufKompatibel","feiertagsAuswahlPasst","ortStandText","ortStandAktualisieren","feiertagsAbrufDaten","starteFeiertage","mcpFeiertagWerkzeuge","normalisiereFeiertagsAbrufNachweis","normalisiereFeiertagsAbrufVerlauf","normalisiereFeiertagsQuellenNachweise","wendeFeiertageDatenAn","feiertagMetadaten","feiertagHerkunft","feiertagLand","feiertagRegionen","kalenderQuelle","kalenderQuellenRegel","kalenderGebietGiltIn","feiertagRegionsformGueltig","feiertagPasstZurAuswahl","feiertagGepruefteQuelle","feiertagQuelltyp","feiertagGebietIstGewaehlt","istGanzerGesetzlicherFeiertag","istEchterFerientag","enumWert","hatSchulferiengruppen","schulferienOhneRegion"];
 if(src.includes("  function effektiveFeiertagsAuswahl("))names.push("effektiveFeiertagsAuswahl");
 const i=src.indexOf("    feiertageErgebnis(nutzlast) {"),j=src.indexOf("\n    },",i);if(i<0||j<0)throw Error("callback");
 return new Function("registry",`return (async()=>{
 const msgid=x=>x,holidaySourceRouting=registry;
 ${src.slice(a,b+5)}
 ${names.map(fn).join("\n")}
 const bridgeHandler={${src.slice(i,j+6)}};
 const S=x=>String(x??""),_=x=>x,uebersetzt=(x,p)=>x.replace(/%\\((\\w+)\\)s/g,(_,k)=>p[k]),uebersetztMehrzahl=(a,b,count)=>uebersetzt(count===1?a:b,{count});
 const gueltigesISO=x=>typeof x==="string"&&/^\\d{4}-\\d{2}-\\d{2}$/.test(x)&&!isNaN(Date.parse(x))&&new Date(x).toISOString().slice(0,10)===x;
 let ids=0;const uid=()=>"new-"+ ++ids;
 let DATEN,feiertageLaufen=false,feiertageAnfrage=null,letzteSchulferienAbrufe=new WeakMap(),generation=0,sent=[],errors=[],saved=0,response,release;
 const feiertagsAuswahlGeneration=()=>generation, Bruecke={vorhanden:true,sende:v=>sent.push(v)},$=q=>q==="#einstellungen-schleier"?{classList:{contains:()=>true}}:null,zettel=v=>errors.push(v),planeSpeichern=()=>saved++,zeichneAlles=()=>{},baueEinstellungen=()=>{},kopie=x=>JSON.parse(JSON.stringify(x));
 const mcpNativeAntwort=()=>{},MagnolieMcp={ToolError:class extends Error{constructor(code,msg){super(msg);this.code=code;}}},mcpEditorPruefen=()=>{},personalSyncHash=async s=>s,mcpSchreiben=async(s,f)=>f(),mcpNativeAufruf=async(cmd,args)=>{sent.push(args);if(release)await release;return response};
 const schoolKey={version:1,country:"PL",region:"PL-DS",scope:"vocational-school"},legacy={...schoolKey,scope:"general-public-school"};
 const school={id:"old-school",name:"Previously stored school calendar",art:"school-holiday",country:"PL",region:"PL-DS",regions:["PL-DS"],nationwide:false,von:"2026-02-01",bis:"2026-02-14"};
 const proof={land:"PL",region:"PL-DS",alleRegionen:false,ferien:true,jahre:[2026],offeneJahre:[2026],offeneFeiertagsJahre:[2026],quellen:[]};
 const publicRow={name:"Public holiday fixture",art:"public-holiday",country:"PL",region:"",regions:[],nationwide:true,von:"2026-01-01",bis:"2026-01-01"};
 const unexpected={...school,id:"other",name:"Unexpected school row",von:"2026-03-01",bis:"2026-03-10"};
 const reset=(key=schoolKey,ferien=true)=>{DATEN={einstellungen:{ort:{land:"PL",region:"PL-DS",regionName:"Test",alleRegionen:false,ferien,schulbereichAuswahl:key,jahre:[2026],abrufNachweis:kopie(proof),abrufVerlauf:[kopie(proof)]}},feiertage:[kopie(school)]};feiertageLaufen=false;feiertageAnfrage=null;sent=[];errors=[];saved=0;release=null;response={jahre:[2026],feiertage:[publicRow,unexpected],abrufbereiche:[{country:"PL",region:"PL-DS",art:"school-holiday",von:"2026-01-01",bis:"2026-12-31"}]};};
 const out=[],check=(name,ok)=>out.push({name,ok:!!ok}),eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
 reset();starteFeiertage([2026]);check("GUI independently requests public holidays",sent.length===1&&sent[0].ferien===false);
 check("GUI selection unchanged during request",DATEN.einstellungen.ort.ferien===true&&eq(DATEN.einstellungen.ort.schulbereichAuswahl,schoolKey));
 check("GUI running status survives effective selection",ortStandText()==="Retrieving holidays …");
 bridgeHandler.feiertageErgebnis(response);
 check("GUI public result applied",DATEN.feiertage.some(x=>x.name===publicRow.name)&&saved===1);
 check("school record retained byte for byte",eq(DATEN.feiertage.find(x=>x.id===school.id),school));
 check("unsolicited school row not imported",!DATEN.feiertage.some(x=>x.name===unexpected.name));
 check("receipt records actual public-only request",DATEN.einstellungen.ort.abrufNachweis?.ferien===false&&!Object.hasOwn(DATEN.einstellungen.ort.abrufNachweis,"ferienAuswahl"));
 check("prior school receipt preserved",DATEN.einstellungen.ort.abrufVerlauf.some(x=>eq(normalisiereFeiertagsAbrufNachweis(x,true),normalisiereFeiertagsAbrufNachweis(proof,true))));
 check("GUI warning and public status coexist",ortStandText().includes("School holidays are not available for this region.")&&ortStandText().includes("public holiday"));
 check("GUI selection unchanged after response",DATEN.einstellungen.ort.ferien===true&&eq(DATEN.einstellungen.ort.schulbereichAuswahl,schoolKey));
 reset();starteFeiertage([2026]);generation++;bridgeHandler.feiertageErgebnis(response);check("late GUI result not imported",saved===0&&DATEN.feiertage.length===1);
 reset(legacy);starteFeiertage([2026]);check("compatible legacy still requests school holidays",sent.length===1&&sent[0].ferien===true);
 reset(schoolKey,false);starteFeiertage([2026]);check("explicit opt-out still requests public only",sent.length===1&&sent[0].ferien===false);
 reset();let tools=mcpFeiertagWerkzeuge(),read=tools.find(x=>x.name==="organizer_holidays_read"),retrieve=tools.find(x=>x.name==="organizer_holidays_retrieve");let info=await read.call(),result,error;
 try{result=await retrieve.call({expected_revision:info.revision,years:[2026]},{aborted:false})}catch(e){error=e.code}
 check("MCP independently requests public holidays",!error&&sent.length===1&&sent[0].ferien===false);
 check("MCP returns explicit missing school years",eq(result?.unconfirmed_school_holiday_years,[2026]));
 check("MCP applies public rows and retains old school rows",DATEN.feiertage.some(x=>x.name===publicRow.name)&&eq(DATEN.feiertage.find(x=>x.id===school.id),school)&&!DATEN.feiertage.some(x=>x.name===unexpected.name));
 check("MCP leaves settings untouched",DATEN.einstellungen.ort.ferien===true&&eq(DATEN.einstellungen.ort.schulbereichAuswahl,schoolKey));
 reset();info=await read.call();let unblock;release=new Promise(r=>unblock=r);const pending=retrieve.call({expected_revision:info.revision,years:[2026]},{aborted:false}).then(()=>null,e=>e.code);
 for(let k=0;k<8&&!sent.length;k++)await Promise.resolve();
 generation++;unblock();check("MCP stale result rejected",await pending==="conflict"&&DATEN.feiertage.length===1);
 return out;
 })()`)(registry);
};
import fs from 'node:fs';
const registry=JSON.parse(fs.readFileSync('contracts/holiday-source-routing.json','utf8'));
for(const p of ["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"]) {const results=await probe(fs.readFileSync(p,'utf8'),registry);console.log(p,results);if(results.some(x=>!x.ok))process.exitCode=1;}
