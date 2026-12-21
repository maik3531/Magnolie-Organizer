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

function canonical(value){if(Array.isArray(value))return value.map(canonical);if(value&&typeof value==="object")return Object.fromEntries(Object.keys(value).sort().map(k=>[k,canonical(value[k])]));return value}


const assert=require("node:assert/strict"), fs=require("node:fs"), path=require("node:path"), crypto=require("node:crypto");
const root=process.argv[2]||process.cwd();
const name="organizer_weather_forecast_read";
async function probe(file) {
 const source=fs.readFileSync(path.join(root,file),"utf8"), protocol=fs.readFileSync(path.join(root,file.replace("anwendung.js","mcp-protocol.js")),"utf8");
 new Function(source);
 const window={}, App={}, replies=[], requests=[], timers=new Map(), book={syncEpoch:"fixture-epoch",kontakte:[],einstellungen:{allgemein:{wetter:true,wetterOhneOrtAbrufen:false},adressen:{absender:"Synthetic place"}}};
 let timerId=0, hook=()=>{};
 const setTimeout=(fn,ms)=>{const id=++timerId;timers.set(id,{fn,ms});return id},clearTimeout=id=>timers.delete(id);
 new Function("window","AbortController","setTimeout","clearTimeout",protocol)(window,AbortController,setTimeout,clearTimeout);
 const env={window,App,MagnolieMcp:window.MagnolieMcp,Bruecke:{vorhanden:true,sende:v=>{if(v.cmd==="wetter_mcp"){requests.push(v);hook(v)}else replies.push(v);return true}},FASSUNG:"fixture",initialisiert:true,antwortErhalten:true,gesperrt:false,DATEN:book,AbortController,setTimeout,clearTimeout,crypto,
   speicherTimer:null,laufenderSpeicher:null,wartenderSpeicherText:null,letzterSpeicherText:JSON.stringify(book),mcpRestoreAktiv:false,aktiveZeichenblaetter:new Map(),editorIstGeaendert:()=>false,modalStapel:[],
   syncLaeuft:false,personalSyncAutoLaeuft:false,mcpSyncLauf:null,aktiverEditor:null,kontaktDateiPruefungSchliessen:null,mcpSyncAktiv:()=>false};
 for(const k of ["mcpSitzungen","mcpTelefonAnrufLaeufe","mcpKdePaarungsLaeufe","mcpNotesZeitLaeufe","mcpNotesActorLaeufe","notizVersandLaeufe","mcpMicrosoftAnmeldungen","mcpAnhangTransfers","mcpZeichenTransfers","mcpImportPruefungen"])env[k]=new Map();
 const b=build(source,env);
 const descriptors=b.load("mcpWerkzeuge")("a".repeat(48)).map(({call,...t})=>t);
 const tool=descriptors.find(t=>t.name===name);
 assert.ok(tool);assert.equal(descriptors.filter(t=>t.name===name).length,1);assert.deepEqual(tool.inputSchema,{type:"object",properties:{},additionalProperties:false});
 const start=source.indexOf("  App.mcpClose ="),end=source.indexOf("\n  window.App = App;",start);
 assert.ok(start>=0&&end>start);
 new Function("scope","with(scope){"+source.slice(start,end)+"}")(b.scope);
 const callback=source.split("\n").find(l=>l.trimStart().startsWith("wetterMcpErgebnis(nutzlast)"));
 assert.ok(callback);App.wetterMcpErgebnis=new Function("scope","with(scope){return ({"+callback.trim()+"}).wetterMcpErgebnis}")(b.scope);
 const owner="a".repeat(48),foreign="b".repeat(48);
 let seq=0,passed=0;
 const check=(label,fn)=>Promise.resolve().then(fn).then(()=>{passed++;console.log(file+" PASS "+label)});
 async function send(session,method,params,notify=false) {
  const invocation=(++seq).toString(16).padStart(48,"0"),message={jsonrpc:"2.0",method,...(!notify?{id:seq}:{}),...(params===undefined?{}:{params})};
  await App.mcpRequest({session,invocation,message});
  const reply=replies.find(x=>x.invocation===invocation);
  if(!reply){assert.ok(notify);return undefined}assert.equal(reply.session,session);return reply.response
 }
 async function init(s){assert.ok((await send(s,"initialize",{protocolVersion:"2025-11-25",capabilities:{},clientInfo:{name:"fixture",version:"1"}})).result);await send(s,"notifications/initialized",undefined,true)}
 const call=(args={},session=owner)=>send(session,"tools/call",{name,arguments:args});
 const err=(r,code)=>{assert.equal(r?.result?.isError,true);assert.equal(r.result.structuredContent.code,code)};
 const valid=()=>({ort:"12345 Teststadt",quelle:"adresse",anbieter:"wttr.in",ohneOrt:false,tage:[{datum:"2026-12-21",min:-2,max:3,code:113,beschreibung:"Synthetic"}]});
 const reply=(req,forecast=valid())=>App.wetterMcpErgebnis({requestId:req.requestId,ok:true,forecast});
 const reset=()=>{env.DATEN=book;env.gesperrt=false;env.initialisiert=true;env.antwortErhalten=true;env.mcpRestoreAktiv=false;env.speicherTimer=null;env.laufenderSpeicher=null;env.wartenderSpeicherText=null;env.letzterSpeicherText=JSON.stringify(book);book.syncEpoch="fixture-epoch";book.einstellungen.allgemein.wetter=true;book.einstellungen.allgemein.wetterOhneOrtAbrufen=false;book.einstellungen.adressen.absender="Synthetic place";hook=req=>reply(req)};
 await init(owner);await init(foreign);reset();
 await check("registered public catalog",async()=>{let cursor,all=[];do{const r=await send(owner,"tools/list",cursor===undefined?undefined:{cursor});all.push(...r.result.tools);cursor=r.result.nextCursor}while(cursor!==undefined);assert.equal(all.filter(t=>t.name===name).length,1);assert.deepEqual(canonical(all.find(t=>t.name===name).outputSchema),canonical(tool.outputSchema))});
 await check("valid native request and exact bounded projection",async()=>{hook=req=>{assert.deepEqual(Object.keys(req).sort(),["cmd","requestId"]);assert.match(req.requestId,/^[0-9a-f-]{36}$/);const f=valid();f.privateField="discard";f.tage[0].privateField="discard";reply(req,f)};const r=await call();assert.equal(r.result.isError,false);assert.deepEqual(r.result.structuredContent,{location:"12345 Teststadt",location_source:"adresse",provider:"wttr.in",no_location:false,days:[{date:"2026-12-21",minimum_celsius:-2,maximum_celsius:3,weather_code:113,description:"Synthetic"}]})});
 for(const [label,mutate,code] of [["locked",()=>env.gesperrt=true,"locked_or_not_ready"],["not ready",()=>env.initialisiert=false,"locked_or_not_ready"],["disabled",()=>book.einstellungen.allgemein.wetter=false,"weather_unavailable"],["pending timer",()=>env.speicherTimer=1,"native_busy"],["pending save",()=>env.laufenderSpeicher={},"native_busy"],["queued save",()=>env.wartenderSpeicherText="pending","native_busy"],["failed save",()=>env.letzterSpeicherText=null,"native_busy"],["restore",()=>env.mcpRestoreAktiv=true,"native_busy"]]){
  await check(label+" blocks native dispatch",async()=>{reset();mutate();const n=requests.length;err(await call(),code);assert.equal(requests.length,n)})
 }
 await check("no renderer location or IP override",async()=>{reset();const n=requests.length;for(const args of [{location:"other"},{ort:"other"},{ohneOrtAbrufen:true}])assert.equal((await call(args)).error.code,-32602);assert.equal(requests.length,n)});
 await check("explicit no-location result",async()=>{reset();hook=req=>reply(req,{ort:"",quelle:"none",anbieter:"",ohneOrt:true,tage:[]});const r=await call();assert.equal(r.result.isError,false);assert.equal(r.result.structuredContent.no_location,true);assert.deepEqual(r.result.structuredContent.days,[])});
 await check("IP result requires stored opt-in",async()=>{reset();hook=req=>reply(req,{...valid(),quelle:"ip"});err(await call(),"invalid_result");book.einstellungen.allgemein.wetterOhneOrtAbrufen=true;assert.equal((await call()).result.structuredContent.location_source,"ip")});
 for(const [label,mutate] of [["book switch",()=>env.DATEN={...book}],["epoch",()=>book.syncEpoch="other"],["weather revocation",()=>book.einstellungen.allgemein.wetter=false],["IP setting change",()=>book.einstellungen.allgemein.wetterOhneOrtAbrufen=true],["sender change",()=>book.einstellungen.adressen.absender="other"]]){
  await check(label+" during callback",async()=>{reset();hook=req=>{mutate();reply(req)};err(await call(),"source_changed")});
 }
 await check("second authorize rejects late source change",async()=>{reset();const guard=b.load("mcpWetterKontextGueltig");let count=0;env.mcpWetterKontextGueltig=(...args)=>{if(++count===2)book.syncEpoch="late";return guard(...args)};try{err(await call(),"source_changed");assert.equal(count,2)}finally{env.mcpWetterKontextGueltig=guard}});
 for(const [label,mutate] of [["empty successful forecast",f=>f.tage=[]],["invalid calendar date",f=>f.tage[0].datum="2026-02-31"],["reversed temperature",f=>f.tage[0].min=10],["oversized provider description",f=>f.tage[0].beschreibung="x".repeat(241)],["unknown provider",f=>f.anbieter="other"],["duplicate day",f=>f.tage.push({...f.tage[0]})]]){
  await check(label+" rejected",async()=>{reset();hook=req=>{const f=valid();mutate(f);reply(req,f)};err(await call(),"invalid_result")})
 }
 await check("bounded native error, no raw provider data",async()=>{reset();hook=req=>App.wetterMcpErgebnis({requestId:req.requestId,ok:false,code:"native_busy",error:"synthetic private URL"});const r=await call();err(r,"native_busy");assert.ok(!JSON.stringify(r).includes("private URL"))});
 await check("wrong callback and foreign request ID ignored",async()=>{reset();hook=req=>{App.wetterMcpErgebnis({requestId:crypto.randomUUID(),ok:true,forecast:{}});b.load("mcpNativeAntwort")({requestId:req.requestId,ok:true,forecast:{}},"medikamentSuchErgebnis");reply(req)};assert.equal((await call()).result.isError,false);assert.equal(b.load("mcpNativeAnfragen").size,0)});
 await check("native timeout cleanup",async()=>{reset();hook=()=>{};const promise=call();for(let i=0;i<20&&!timers.size;i++)await Promise.resolve();for(let i=0;i<20&&![...timers.values()].some(t=>t.ms===25000);i++)await Promise.resolve();const t=[...timers.values()].find(t=>t.ms===25000);assert.ok(t);t.fn();err(await promise,"native_timeout");assert.equal(b.load("mcpNativeAnfragen").size,0);reply(requests.at(-1));assert.equal(b.load("mcpNativeAnfragen").size,0)});
 await check("session close cancels own request and late callback",async()=>{reset();hook=()=>{};const n=requests.length,p=call();for(let i=0;i<20&&requests.length===n;i++)await Promise.resolve();assert.equal(requests.length,n+1);App.mcpClose(owner);await p.catch(()=>{});assert.equal(b.load("mcpNativeAnfragen").size,0);reply(requests.at(-1));assert.equal(b.load("mcpNativeAnfragen").size,0);assert.ok(env.mcpSitzungen.has(foreign));});
 App.mcpClose(foreign);assert.equal(timers.size,0);
 console.log(file+" "+passed+" weather cases PASS");
 return {tool,passed};
}
(async()=>{const out=[];for(const f of ["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"])out.push(await probe(f));assert.deepEqual(canonical(out[0].tool),canonical(out[1].tool));console.log("MCP weather schema parity PASS, "+out.reduce((s,x)=>s+x.passed,0)+" total cases");})().catch(e=>{console.error(e);process.exitCode=1;});
