"use strict";
// Source-host regression. Use the exact base checkout and the three audit patches in order.
// This does not execute the native bridge or a DOM.
function apply(src,path,patch,reverse=false){
 const seg=patch.split(/^diff --git /m).find(s=>s.startsWith(`a/${path} b/${path}\n`));
 if(!seg)throw Error("missing "+path);
 let n=0;const hunks=seg.split(/^@@ .*? @@.*\n/m).slice(1);
 for(const h of reverse?hunks.reverse():hunks){
  let old=[],nu=[];for(const l of h.replace(/\n$/,"").split("\n")){if(l.startsWith(" ")||l.startsWith("-"))old.push(l.slice(1));if(l.startsWith(" ")||l.startsWith("+"))nu.push(l.slice(1))}
  const a=(reverse?nu:old).join("\n")+"\n",b=(reverse?old:nu).join("\n")+"\n";
  const i=src.indexOf(a);if(i<0||src.indexOf(a,i+1)>=0)throw Error("nonunique context "+path+" "+n);
  src=src.slice(0,i)+b+src.slice(i+a.length);n++;
 }return {src,n}
}

function build(src,env={window:{}}){
 const lines=src.split("\n"),code=new Map(),consts=new Map();
 for(let i=0;i<lines.length;i++){
  const c=lines[i].match(/^  const (\w+)\s*=/);if(c)consts.set(c[1],i);
  const m=lines[i].match(/^  (?:async )?function (\w+)\(/);if(!m)continue;
  for(let j=i;j<lines.length;j++){
   if(j!==i&&!/^  }(?:;)?$/.test(lines[j]))continue;
   const s=lines.slice(i,j+1).join("\n");try{new Function(s);code.set(m[1],s);break}catch{}
  }
 }
 const needed=[];let scope;
 function load(name){
  if(Object.hasOwn(env,name))return env[name];
  if(code.has(name)){const result=new Function("scope","with(scope){"+code.get(name)+";return "+name+";}")(scope);env[name]=result;return result}
  const i=consts.get(name);if(i===undefined)throw new ReferenceError(name+" is not defined");
  for(let j=i;j<Math.min(lines.length,i+200);j++){
   if(!lines[j].trimEnd().endsWith(";"))continue;
   const s=lines.slice(i,j+1).join("\n");let fn;try{fn=new Function("scope","with(scope){"+s+";return "+name+";}")}catch{continue}
   const result=fn(scope);needed.push(name);env[name]=result;return result
  }throw Error("no constant "+name)
 }
 scope=new Proxy(env,{has(t,k){return typeof k==="string"&&(Object.hasOwn(t,k)||code.has(k)||consts.has(k))},get(t,k){if(k===Symbol.unscopables)return undefined;return load(k)}});
 return {load,needed,env,scope}
}


async function wireProbe(path,source,protocol,mode){
 const owner="a".repeat(48),foreign="b".repeat(48),prefix="organizer_contact_duplicate_review_",hash="e".repeat(64);
 const copies=x=>JSON.parse(JSON.stringify(x));
 const book={syncEpoch:"fixture-epoch",kontakte:[{id:"t",vorname:"Ada",nachname:"Beispiel",email:"ada@example.test",emailEintraege:[{wert:"ada@example.test"}]},{id:"s",vorname:"Ada",nachname:"Beispiel",email:"ada@example.test",emailEintraege:[{wert:"ada@example.test"}]}],termine:[{id:"event",kontaktId:"s"}],aufgaben:[{id:"task",kontaktId:"s"}],jahrestage:[],smsVerlauf:[],smsPlanung:[],papierkorb:[],einstellungen:{sync:{kontaktNeuereBevorzugen:false},papierkorb:{an:true},allgemein:{}}};
 const initial=JSON.stringify(book),messages=[],commands=[],notices=[],pending=[],timer=()=>0,clear=()=>{};
 class AC {constructor(){const listeners=new Set();this.signal={aborted:false,addEventListener:(type,fn)=>{if(type==="abort")listeners.add(fn)},removeEventListener:(type,fn)=>{if(type==="abort")listeners.delete(fn)}};this.listeners=listeners}abort(){if(this.signal.aborted)return;this.signal.aborted=true;for(const f of [...this.listeners])f()}}
 const window={};new Function("window","AbortController","setTimeout","clearTimeout",protocol)(window,AC,timer,clear);
 let uidCount=0,randomCount=0,seq=0;
 const env={window,MagnolieMcp:window.MagnolieMcp,App:{},FASSUNG:"fixture",initialisiert:true,antwortErhalten:true,gesperrt:false,DATEN:book,AbortController:AC,setTimeout:timer,clearTimeout:clear,performance:{now:()=>1},queueMicrotask:fn=>Promise.resolve().then(fn),crypto:{getRandomValues:a=>{a.fill(++randomCount);return a}},uid:()=>("uid-"+(++uidCount)),_:s=>s,S:x=>String(x??""),kopie:copies,personalSyncHash:async()=>hash,telefonHeimatland:()=>"DE",TELEFON_REGIONEN:{},kontaktZeitGueltig:x=>Number.isFinite(x)&&x>0,kontaktInhaltszeit:async k=>k.id==="t"?10:20,indexiereKontakt:()=>{},baumKontaktIndexiere:()=>{},kontaktKonfliktHerkunft:()=>"fixture",kontaktKonfliktInhalt:k=>JSON.stringify([k.vorname,k.nachname,k.email]),setzeTelefonListe:()=>{},setzeEmailListe:()=>{},setzeAnschriftListe:()=>{},merkeKontaktFoto:()=>{},merkeTelefonAbgleichSchreibwunsch:()=>{},baumKontaktBindungen:()=>[],kontaktFotoVarianten:()=>[],aktualisiereKontaktpersonen:()=>{},begrenzePapierkorb:x=>x,kontaktName:k=>k.vorname+" "+k.nachname,
 speicherTimer:null,speicherAntwortTimer:null,laufenderSpeicher:null,wartenderSpeicherText:null,wartendeSpeicherAktionen:[],letzterSpeicherText:mode.startsWith("pre-")?"previous":initial,letzterSpeicherSha256:hash,originalKontaktLetzterAck:null,originalKontaktDauerNachweis:null,originalKontaktGeneration:0,originalKontaktSpeicher:null,originalKontaktFreigaben:0,baumSpeicherNachweis:null,ausstehendeAdressbuchBaseline:null,beendenGewuenscht:false,naechsteSpeicherId:1,speicherTextV1:false,speicherTextV2:false,syncLaeuft:false,personalSyncAutoLaeuft:false,mcpSyncLauf:null,aktiverEditor:null,kontaktDateiPruefungSchliessen:null,kontaktSyncPruefungLauf:null,mcpSyncAktiv:()=>false,mcpSchreibKette:Promise.resolve(),mcpRestoreAktiv:false,aktiveZeichenblaetter:new Map(),modalStapel:[],editorIstGeaendert:()=>false,sichereNotizSnapshot:()=>{},setzeSpeicherStatus:()=>{},speicherWartezeit:()=>100,zeichneAlles:()=>{},planeTelefonKontaktGruppen:()=>{},organizerDatumzeitTeile:()=>({stunde:1,minute:2}),pad2:n=>String(n).padStart(2,"0"),uebersetzt:x=>x,zeitAbgleichAutomatisch:()=>{},personalConnectionStartPruefen:()=>{},starteOriginalKontaktUpdates:()=>{},zettel:x=>notices.push(x),kontaktAssistentSpeicherFehler:()=>{},document:{querySelector:()=>null},$:()=>null,terminIndexVeraltet:false,jahrestagIndexVeraltet:false};
 for(const k of ["mcpSitzungen","mcpTelefonAnrufLaeufe","mcpKdePaarungsLaeufe","mcpNotesZeitLaeufe","mcpNotesActorLaeufe","notizVersandLaeufe","mcpMicrosoftAnmeldungen","mcpAnhangTransfers","mcpZeichenTransfers","mcpImportPruefungen"])env[k]=new Map();
 env.Bruecke={vorhanden:true,sende:v=>{if(v.invocation){messages.push(v);return true}commands.push(copies(v));if(v.cmd==="speichern"||v.cmd==="mutations_snapshot")pending.push(v);return true}};
 const b=build(source,env);
 for(const name of ["gespeichert","mutationsSnapshot"]){const start=source.indexOf("    "+name+"("),end=source.indexOf("\n    },",start);if(start<0||end<0)throw Error("callback missing "+name);new Function("scope","with(scope){Object.assign(App,{"+source.slice(start,end+6)+"});}")(b.scope)}
 const start=source.indexOf("  App.mcpClose ="),end=source.indexOf("\n  window.App = App;",start);new Function("scope","with(scope){"+source.slice(start,end)+"}")(b.scope);
 async function send(session,method,params,notify=false){const invocation=(++seq).toString(16).padStart(48,"0"),message={jsonrpc:"2.0",method,...(!notify?{id:seq}:{}),...(params===undefined?{}:{params})};await env.App.mcpRequest({session,invocation,message});const reply=messages.find(x=>x.invocation===invocation);if(!reply||reply.session!==session)throw Error("uncorrelated response");return reply.response}
 async function init(session){const r=await send(session,"initialize",{protocolVersion:"2025-11-25",capabilities:{},clientInfo:{name:"fixture",version:"1"}});if(!r.result)throw Error("initialize");await send(session,"notifications/initialized",undefined,true)}
 const call=(session,suffix,args)=>send(session,"tools/call",{name:prefix+suffix,arguments:args});
 const result=r=>r?.result?.structuredContent, code=r=>r?.result?.structuredContent?.code;
 const check=(v,msg)=>{if(!v)throw Error(msg)};
 async function spin(pred){for(let i=0;i<200;i++){if(pred())return;await Promise.resolve()}throw Error("pending host response missing: "+mode+" commands "+JSON.stringify(commands.map(x=>x.cmd)))}
 await init(owner);await init(foreign);
 let r=await call(owner,"begin",{target_id:"t",source_id:"s",expected_book_revision:hash});check(result(r)?.token,"begin: "+JSON.stringify(r));const token=result(r).token;
 r=await call(owner,"decide",{token,expected_selection_revision:0,decision:{index:0,target_id:"t",action:"keep"}});check(result(r)?.decision_ready,"decide "+JSON.stringify(r));const args={token,expected_book_revision:hash,expected_selection_revision:result(r).selection_revision};
 r=await call(foreign,"apply",args);check(code(r)==="not_found","foreign apply");
 check(commands.length===0,"foreign side effects");
 let settled=false;const task=call(owner,"apply",args).then(r=>{settled=true;return r});
 const take=async()=>{await spin(()=>pending.length||settled);return pending.shift()};
 const ack=(v,extra={})=>env.App.gespeichert({id:v.id,ok:true,committed:true,standSha256:hash,...extra});
 let v=await take();
 if(mode.startsWith("pre-")){check(v?.cmd==="speichern"&&v.text===initial,"pre-save exact original");ack(v,mode==="pre-unconfirmed"?{committed:false}:{});v=await take()}
 if(mode==="pre-unconfirmed"){r=await task;check(code(r)==="save_unconfirmed","pre-unconfirmed response "+JSON.stringify(r));check(!v&&commands.filter(x=>x.cmd==="mutations_snapshot").length===0&&JSON.stringify(book)===initial,"no snapshot or mutation");return {mode,commands:commands.map(x=>x.cmd),code:code(r)}}
 check(v?.cmd==="mutations_snapshot"&&v.reason==="pre-contact-merge","snapshot request "+JSON.stringify(v));
 check(JSON.stringify(book)===initial,"before snapshot mutation");
 env.App.mutationsSnapshot({ok:true,token:"wrong-token"});
 await Promise.resolve();check(!settled&&JSON.stringify(book)===initial,"wrong snapshot token ignored");
 if(mode==="snapshot-failure"){env.App.mutationsSnapshot({token:v.token,ok:false});r=await task;check(code(r)==="snapshot_failed","snapshot failure "+JSON.stringify(r));check(JSON.stringify(book)===initial&&commands.filter(x=>x.cmd==="speichern").length===0,"snapshot failure preserves original");return {mode,commands:commands.map(x=>x.cmd),code:code(r)}}
 env.App.mutationsSnapshot({token:v.token,ok:true});
 v=await take();check(v?.cmd==="speichern","post-save request");const merged=JSON.parse(v.text);
 check(merged.kontakte.length===1&&merged.kontakte[0].id==="t"&&merged.kontakte[0].kontaktAliase.ids.includes("s"),"merged identity");
 check(merged.termine[0].kontaktId==="t"&&merged.aufgaben[0].kontaktId==="t"&&merged.papierkorb[0].eintrag.id==="s","reference and trash");
 env.App.gespeichert({id:v.id+99,ok:true,committed:true,standSha256:hash});await Promise.resolve();check(!settled,"wrong save ID ignored");
 ack(v,mode==="post-unconfirmed"?{repairPending:true}:{});
 r=await task;
 if(mode==="post-unconfirmed")check(code(r)==="save_unconfirmed","unconfirmed post save "+JSON.stringify(r));else check(result(r)?.persisted===true&&result(r)?.recovery_snapshot_confirmed===true,"success "+JSON.stringify(r));
 const replay=await call(owner,"apply",args);check(code(replay)==="not_found","consumed token replay");
 check(commands.filter(x=>x.cmd==="mutations_snapshot").length===1,"one snapshot");
 return {mode,commands:commands.map(x=>x.cmd),code:code(r)||"success"};
}

const fs=require("node:fs"),path=require("node:path");
(async()=>{const root=process.argv[2]||process.cwd(),dir=process.argv[3]||__dirname;const patches=["194-duplicate-desktop-js-rebase-20261220.patch","194-duplicate-desktop-mcp-registration-20261220.patch","194-duplicate-desktop-list-selection-20261220.patch"].map(n=>fs.readFileSync(path.join(dir,n),"utf8"));for(const file of ["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"]){let source=fs.readFileSync(path.join(root,file),"utf8");const proto=fs.readFileSync(path.join(root,file.replace("anwendung.js","mcp-protocol.js")),"utf8");for(const p of patches)source=apply(source,file,p).src;for(const mode of ["success","pre-success","pre-unconfirmed","snapshot-failure","post-unconfirmed"])console.log(JSON.stringify({file,...await wireProbe(file,source,proto,mode)}))}})().catch(e=>{console.error(e);process.exitCode=1});
