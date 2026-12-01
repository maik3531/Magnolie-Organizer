import fs from "node:fs";
// Arguments: original Linux web, original Windows web, registry, protocol, five patches in order.
function compose(src,path,patches){
 for(const patch of patches){const section=patch.split(/^diff --git /m).find(x=>x.startsWith("a/"+path+" b/"));if(!section)throw Error("missing "+path);
 for(const h of section.split(/^@@ [^\n]+\n/m).slice(1)){const l=h.split("\n").filter(x=>/^[ +\-]/.test(x));const old=l.filter(x=>x[0]!=="+").map(x=>x.slice(1)).join("\n")+"\n",neu=l.filter(x=>x[0]!=="-").map(x=>x.slice(1)).join("\n")+"\n";const i=src.indexOf(old);if(i<0||src.indexOf(old,i+1)>=0)throw Error("nonunique/missing hunk "+path+" "+old.slice(0,200));src=src.slice(0,i)+neu+src.slice(i+old.length);}}
 return src;
}
const oldLine="    if (name === \"organizer_holidays_read\") return shape({ settings: object, total: { type: \"integer\", minimum: 0 }, countries: { type: \"array\", items: object }, revision: { type: \"string\", pattern: \"^[a-f0-9]{64}$\" } }, [\"settings\", \"total\", \"countries\", \"revision\"]);";
const newLine="    if (name === \"organizer_holidays_read\") {\n      const schoolScope = shape({ version: { type: \"integer\", enum: [1] }, country: { type: \"string\", pattern: \"^[A-Z]{2}$\" },\n        region: { type: \"string\", minLength: 1, maxLength: 64 },\n        scope: { type: \"string\", minLength: 1, maxLength: 128, pattern: \"^[A-Za-z0-9_.:-]+$\" } }, [\"version\", \"country\", \"region\", \"scope\"]);\n      return shape({ settings: object, total: { type: \"integer\", minimum: 0 }, countries: { type: \"array\", items: object },\n        school_scopes: { type: \"array\", items: schoolScope }, revision: { type: \"string\", pattern: \"^[a-f0-9]{64}$\" } },\n        [\"settings\", \"total\", \"countries\", \"school_scopes\", \"revision\"]);\n    }";
async function probe(src,registry,protocol){
 const fn=n=>{const i=src.indexOf("  function "+n+"("),j=src.indexOf("\n  }",i);if(i<0||j<0)throw Error(n);return src.slice(i,j+4)};
 const a=src.indexOf("  const LAENDER = ["),b=src.indexOf("\n  ];",a);
 const names=["legacySchulbereich","normalisiereSchulbereichAuswahl","aktualisiereSchulbereichAuswahl","schulbereichAbrufKompatibel","expliziteSchulbereiche","wendeOrtAuswahlDatenAn","mcpFeiertagWerkzeuge","hatSchulferiengruppen","schulferienOhneRegion","mcpErgebnisSchema","mcpEditorPruefen","mcpSchreiben","speicherWartezeit","planeSpeichern","speichereJetzt","pumpeSpeichern","nachDauerhaftemSpeichern","beendeSpeicherAktionen","speicherFehlgeschlagen","verwerfeSpeichernNachRestore"];
 const ackStart=src.indexOf("    gespeichert(ergebnis) {"),ackEnd=src.indexOf("\n    },",ackStart);
 const reqStart=src.indexOf("  App.mcpRequest = async payload => {"),reqEnd=src.indexOf("\n  };",reqStart);
 return await new Function("registry","protocol",`return (async()=>{
 const window={},msgid=x=>x,holidaySourceRouting=registry;
 class AC {constructor(){const ls=new Set();this.signal={aborted:false,addEventListener:(t,f)=>ls.add(f),removeEventListener:(t,f)=>ls.delete(f)};this.abort=()=>{this.signal.aborted=true;for(const f of ls)f()}}}
 const AbortController=AC;let timer=0;const setTimeout=()=>++timer,clearTimeout=()=>{},queueMicrotask=f=>Promise.resolve().then(f);
 new Function("window","AbortController","setTimeout","clearTimeout",protocol)(window,AC,setTimeout,clearTimeout);const MagnolieMcp=window.MagnolieMcp;
 ${src.slice(a,b+5)}
 ${names.map(fn).join("\n")}
 const App={${src.slice(ackStart,ackEnd+6)}};${src.slice(reqStart,reqEnd+5)}
 let DATEN,generation=0,feiertageLaufen=false,stand=0,initialisiert=true,antwortErhalten=true,gesperrt=false, mcpRestoreAktiv=false,mcpSchreibKette=Promise.resolve();
 let speicherTimer=null,speicherAntwortTimer=null,notizSnapshotTimer=null,ausstehenderNotizSnapshot=null,laufenderSpeicher=null,wartenderSpeicherText=null,wartendeSpeicherAktionen=[],letzterSpeicherText=null,letzterSpeicherSha256="",naechsteSpeicherId=1,beendenGewuenscht=false,terminIndexVeraltet=false,jahrestagIndexVeraltet=false;
 let originalKontaktSpeicher=null,originalKontaktDauerNachweis=null,originalKontaktLetzterAck=null,originalKontaktGeneration=0,originalKontaktFreigaben=0,originalKontaktWlanWartet=false,originalKontaktLauf=null,originalKontaktFreigabeAnfrage="",notesOriginalGeladenText=null,baumSpeicherNachweis=null,baumPostVorSpeichern=null,ausstehendeAdressbuchBaseline=null,kontaktSyncPruefungLauf=null,kontaktSyncPruefungStand=null,syncLaeuft=false;
 let verbindungsbatchTimer=null,wartenderVerbindungsbatch=null,verbindungsstartTimer=null,verbindungsstart=null;
 const speicherTextV1=false,speicherTextV2=false,aktiveZeichenblaetter=new Map(),modalStapel=[],mcpSitzungen=new Map(),mcpNotesQuellen=new Map(),FASSUNG="test",document={querySelector:()=>null};
 const noop=()=>{},_=x=>x,$=()=>null,uebersetzt=x=>x,organizerDatumzeitTeile=()=>({stunde:1,minute:2}),pad2=x=>String(x).padStart(2,"0"),setzeSpeicherStatus=noop,sichereNotizSnapshot=noop,zeichneAlles=noop,planeTelefonKontaktGruppen=noop,editorIstGeaendert=()=>false,zeitAbgleichAutomatisch=noop,personalConnectionStartPruefen=noop,starteOriginalKontaktUpdates=noop,originalKontaktUpdatesWiderrufen=noop,aktualisiereModalEbenen=noop,zettel=noop,kontaktAssistentSpeicherFehler=noop,verwerfeZyklusAnzeige=noop;
 const kalenderLandName=l=>l?.code||"",kalenderRegionName=(l,k,n)=>n,motivOrtNachweis=()=>({}),ortStandAktualisieren=()=>stand++,entwerteFeiertagsAbrufe=()=>generation++,feiertagsAuswahlGeneration=()=>generation,kopie=x=>JSON.parse(JSON.stringify(x));
 const hashes=new Map(),personalSyncHash=async s=>{if(!hashes.has(s))hashes.set(s,(hashes.size+1).toString(16).padStart(64,"0"));return hashes.get(s)};
 const out=[],sent=[];let accept=true;
 const Bruecke={vorhanden:true,sende:v=>{sent.push(v);return v.cmd==="speichern"?accept:true}};
 // Use the product's exact factory and output-schema mapping for just the holiday tools.
 const mcpWerkzeuge=()=>mcpFeiertagWerkzeuge().map(tool=>({...tool,outputSchema:mcpErgebnisSchema(tool.name)}));
 const known={version:1,country:"PL",region:"PL-DS",scope:"general-public-school"},unknown={...known,scope:"vocational-school"};
 const reset=()=>{for(const s of mcpSitzungen.values())s.close();mcpSitzungen.clear();DATEN={einstellungen:{ort:{land:"PL",region:"PL-DS",alleRegionen:false,ferien:false,schulbereichAuswahl:unknown,abrufNachweis:{old:true}},allgemein:{}},feiertage:[{id:"old"}],termine:[],kontakte:[],notizen:[],aufgaben:[]};generation=0;stand=0;gesperrt=false;laufenderSpeicher=null;wartenderSpeicherText=null;wartendeSpeicherAktionen=[];speicherTimer=null;letzterSpeicherText=JSON.stringify(DATEN);mcpSchreibKette=Promise.resolve();sent.length=0;accept=true;};
 const check=(name,ok)=>out.push({name,ok:!!ok}),session="a".repeat(48);let id=0;
 const rpc=(method,params)=>{const invocation=(++id).toString(16).padStart(48,"0");return App.mcpRequest({session,invocation,message:{jsonrpc:"2.0",...(method.startsWith("notifications/")?{}:{id}),method,...(params===undefined?{}:{params})}})};
 const flush=async()=>{for(let i=0;i<60;i++)await Promise.resolve()};
 const reply=()=>sent.filter(x=>x.cmd==="mcp_antwort").at(-1)?.response;
 const count=()=>sent.filter(x=>x.cmd==="mcp_antwort").length;
 const saves=()=>sent.filter(x=>x.cmd==="speichern");
 const ack=(id,ok=true)=>App.gespeichert({id,ok,committed:ok,standSha256:"f".repeat(64)});
 const setup=async()=>{reset();await rpc("initialize",{protocolVersion:"2025-11-25",capabilities:{},clientInfo:{name:"test",version:"1"}});await rpc("notifications/initialized");};
 const read=async()=>{await rpc("tools/call",{name:"organizer_holidays_read",arguments:{}});return reply().result?.structuredContent};
 const update=(revision,scope=known.scope)=>rpc("tools/call",{name:"organizer_holidays_settings_update",arguments:{expected_revision:revision,school_scope:scope}});
 // Use direct product read for the revision if the RPC read has been rejected by its output schema.
 const revDirect=async()=> (await mcpFeiertagWerkzeuge().find(t=>t.name==="organizer_holidays_read").call()).revision;
 await setup();let value=await read();check("RPC read PL school_scopes accepted by declared output schema",reply().result?.isError===false&&JSON.stringify(value?.school_scopes)===JSON.stringify([known]));
 check("RPC read preserves incompatible stored choice",reply().result?.isError===false&&value?.settings?.schulbereichAuswahl?.scope===unknown.scope);
 DATEN.einstellungen.ort.land="DE";DATEN.einstellungen.ort.region="DE-SN";value=await read();check("RPC read accepts empty school_scopes",reply().result?.isError===false&&Array.isArray(value.school_scopes)&&value.school_scopes.length===0);
 await setup();await rpc("tools/list",{});let desc=reply().result?.tools?.find(t=>t.name==="organizer_holidays_read");check("tools/list declares school_scopes required",desc?.outputSchema?.required?.includes("school_scopes"));
 const schema=mcpErgebnisSchema("organizer_holidays_read"), direct=await mcpFeiertagWerkzeuge().find(t=>t.name==="organizer_holidays_read").call(),valid=v=>{try{MagnolieMcp.validate(v,schema);return true}catch{return false}};
 check("real returned shape validates",valid(direct));
 const cases=[["missing list",{...direct,school_scopes:undefined}],["null list",{...direct,school_scopes:null}],["wrong version",{...direct,school_scopes:[{...known,version:2}]}],["wrong country",{...direct,school_scopes:[{...known,country:"pl"}]}],["empty region",{...direct,school_scopes:[{...known,region:""}]}],["invalid scope",{...direct,school_scopes:[{...known,scope:"x/y"}]}],["unknown profile field",{...direct,school_scopes:[{...known,source:"x"}]}],["unexpected outer field",{...direct,extra:true}]];
 for(const [name,v] of cases)check("schema rejects "+name,!valid(v));
 let passed=0,total=0;for(const p of Object.values(registry.sources))if(p.country==="PL"||p.country==="CZ")for(const region of p.regions){total++;DATEN.einstellungen.ort.land=p.country;DATEN.einstellungen.ort.region=region;const v=await read();if(reply().result?.isError===false&&v.school_scopes.length===1&&v.school_scopes[0].scope===p.scope&&v.school_scopes[0].region===region)passed++}
 check("all 94 actual PL/CZ regions via RPC output",total===94&&passed===94);
 await setup();let rev=await revDirect(),n=count(),p=update(rev);await flush();
 let q=saves().at(-1);check("actual save envelope before RPC completion",q?.id>0&&JSON.parse(q.text).einstellungen.ort.schulbereichAuswahl.scope===known.scope&&count()===n);
 if(!q)throw Error("No save: "+JSON.stringify(reply()));
 check("preserves old holiday and evidence",JSON.parse(q.text).feiertage[0].id==="old"&&JSON.parse(q.text).einstellungen.ort.abrufNachweis.old===true);
 ack(q.id+1);await flush();check("foreign ACK ignored",count()===n&&laufenderSpeicher?.id===q.id);
 ack(q.id);await p;check("matching ACK releases persisted response",reply().result?.structuredContent?.persisted===true&&count()===n+1);
 ack(q.id);await flush();check("duplicate ACK ignored",count()===n+1);
 await setup();rev=await revDirect();p=update(rev);await flush();q=saves().at(-1);ack(q.id,false);await p;check("negative ACK returns save_failed",reply().result?.structuredContent?.code==="save_failed"&&reply().result?.isError===true);
 await setup();rev=await revDirect();accept=false;await update(rev);check("synchronous native rejection returns save_failed",reply().result?.structuredContent?.code==="save_failed");
 await setup();rev=await revDirect();await update(rev,"vocational-school");check("invalid scope no native save",saves().length===0&&reply().result?.structuredContent?.code==="invalid_selection");
 await setup();await update("0".repeat(64));check("stale revision no native save",saves().length===0&&reply().result?.structuredContent?.code==="conflict");
 await setup();rev=await revDirect();p=update(rev);await flush();q=saves().at(-1);verwerfeSpeichernNachRestore();DATEN={...DATEN};await p;check("real restore invalidation rejects pending write",reply().result?.structuredContent?.code==="save_failed");n=count();ack(q.id);await flush();check("late pre-restore ACK ignored",count()===n&&laufenderSpeicher===null);
 await setup();DATEN.einstellungen.ort.abrufNachweis.extra=true;speichereJetzt();q=saves().at(-1);rev=await revDirect();n=count();p=update(rev);await flush();check("scope update queued behind earlier native save",saves().length===1&&count()===n);ack(q.id);await flush();let q2=saves().at(-1);check("older ACK sends newer snapshot without reporting success",q2.id!==q.id&&count()===n&&JSON.parse(q2.text).einstellungen.ort.schulbereichAuswahl.scope===known.scope);ack(q2.id);await p;check("newer matching ACK completes queued update",reply().result?.structuredContent?.persisted===true&&count()===n+1);
 return out;
 })()`)(registry,protocol);
}
async function run(contents){
 const paths=["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"],results=[],patches=[];
 for(let i=0;i<2;i++){
  const src=compose(contents[i],paths[i],contents.slice(4));const ix=src.indexOf(oldLine);if(ix<0||src.indexOf(oldLine,ix+1)>=0)throw Error("old schema line not unique");
  const lines=src.split("\n"),idx=src.slice(0,ix).split("\n").length-1,pre=lines.slice(idx-3,idx),post=lines.slice(idx+1,idx+4);
  const p="diff --git a/"+paths[i]+" b/"+paths[i]+"\n--- a/"+paths[i]+"\n+++ b/"+paths[i]+"\n@@ -"+(idx-2)+",7 +"+(idx-2)+","+(newLine.split("\n").length+6)+" @@\n"+pre.map(x=>" "+x).join("\n")+"\n-"+oldLine+"\n"+newLine.split("\n").map(x=>"+"+x).join("\n")+"\n"+post.map(x=>" "+x).join("\n")+"\n";
  const neu=compose(src,paths[i],[p]);if(neu!==src.replace(oldLine,newLine)||neu.replace(newLine,oldLine)!==src)throw Error("patch mismatch");
  const before=await probe(src,JSON.parse(contents[2]),contents[3]);const after=await probe(neu,JSON.parse(contents[2]),contents[3]);results.push({path:paths[i],before,after});
  patches.push(p);
 }
 if(results.some(x=>x.before.filter(y=>y.ok).length!==22||x.after.length!==28||x.after.some(y=>!y.ok)))throw Error(JSON.stringify(results));
 return {results,patch:patches.join("")};
}
const args=process.argv.slice(2);if(args.length!==9)throw Error("Expected nine input files");
const result=await run(args.map(p=>fs.readFileSync(p,"utf8")));console.log(JSON.stringify(result.results,null,2));
if(process.argv.includes("--print-patch"))console.log(result.patch);
