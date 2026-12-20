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

async function probe(path,base,patchTexts,protocol){
 const cases=[];const check=(name,ok)=>{cases.push({name,ok:!!ok});if(!ok)throw Error(name)};
 let source=base,counts=[];
 for(const p of patchTexts){const a=apply(source,path,p);source=a.src;counts.push(a.n)}
 new Function(source);check("complete candidate parses",true);
 let reverted=source;for(const p of [...patchTexts].reverse())reverted=apply(reverted,path,p,true).src;
 check("all five patches reversible to exact base",reverted===base);
 const owner="a".repeat(48),foreign="b".repeat(48),token="c".repeat(48),foreignToken="d".repeat(48),hash="e".repeat(64),prefix="organizer_contact_duplicate_review_";
 const names=["begin","read","list_read","decide","cancel","apply"].map(n=>prefix+n).concat("organizer_medication_index_open");
 const baseline=JSON.parse(JSON.stringify(build(base).load("mcpWerkzeuge")(owner)));
 const args={begin:{target_id:"t",source_id:"s",expected_book_revision:hash},read:{token},list_read:{token,field:"telefone",side:"selection"},decide:{token,expected_selection_revision:0,decision:{index:0,target_id:"t",action:"keep"}},cancel:{token},apply:{token,expected_book_revision:hash,expected_selection_revision:0}};
 class HostAbortController {
  constructor(){const listeners=new Set();this.signal={aborted:false,addEventListener:(type,fn)=>{if(type==="abort")listeners.add(fn)},removeEventListener:(type,fn)=>{if(type==="abort")listeners.delete(fn)}};this.listeners=listeners}
  abort(){if(this.signal.aborted)return;this.signal.aborted=true;for(const f of [...this.listeners])f()}
 }
 const window={},timer=()=>0,clear=()=>{};
 new Function("window","AbortController","setTimeout","clearTimeout",protocol)(window,HostAbortController,timer,clear);
 const messages=[],book={kontakte:[],einstellungen:{allgemein:{}}};
 const env={window,MagnolieMcp:window.MagnolieMcp,App:{},Bruecke:{vorhanden:true,sende:v=>messages.push(v)},FASSUNG:"fixture",initialisiert:true,antwortErhalten:true,gesperrt:true,DATEN:book,AbortController:HostAbortController,setTimeout:timer,clearTimeout:clear,speicherTimer:null,laufenderSpeicher:null,wartenderSpeicherText:null,syncLaeuft:true,personalSyncAutoLaeuft:false,mcpSyncLauf:null,aktiverEditor:null,kontaktDateiPruefungSchliessen:null,mcpSyncAktiv:()=>false};
 for(const k of ["mcpSitzungen","mcpTelefonAnrufLaeufe","mcpKdePaarungsLaeufe","mcpNotesZeitLaeufe","mcpNotesActorLaeufe","notizVersandLaeufe","mcpMicrosoftAnmeldungen","mcpAnhangTransfers","mcpZeichenTransfers","mcpImportPruefungen"])env[k]=new Map();
 const b=build(source,env);
 const candidate=JSON.parse(JSON.stringify(b.load("mcpWerkzeuge")(owner)));
 check("only seven new descriptors",candidate.length===baseline.length+7);
 check("all existing descriptors exactly unchanged",JSON.stringify(candidate.filter(t=>!names.includes(t.name)))===JSON.stringify(baseline));
 check("all names unique",new Set(candidate.map(t=>t.name)).size===candidate.length);
 check("exact new tool names",names.every(n=>candidate.some(t=>t.name===n)));
 check("all input and output envelopes declared",candidate.every(t=>t.inputSchema?.type==="object"&&t.outputSchema?.type==="object"&&t.outputSchema.required?.length>0));
 check("only apply declared destructive in new group",candidate.filter(t=>names.includes(t.name)&&t.annotations.destructiveHint===true).map(t=>t.name).join()===prefix+"apply");
 const start=source.indexOf("  App.mcpClose ="),end=source.indexOf("\n  window.App = App;",start);
 check("actual App request/close located",start>=0&&end>start);
 new Function("scope","with(scope){"+source.slice(start,end)+"}")(b.scope);
 let seq=0;
 async function send(session,method,params,notify=false){
  const invocation=(++seq).toString(16).padStart(48,"0"),message={jsonrpc:"2.0",method,...(!notify?{id:seq}:{}),...(params===undefined?{}:{params})};
  await env.App.mcpRequest({session,invocation,message});
  const reply=messages.find(x=>x.invocation===invocation);if(!reply||reply.session!==session)throw Error("uncorrelated response");return reply.response
 }
 async function init(session){const r=await send(session,"initialize",{protocolVersion:"2025-11-25",capabilities:{},clientInfo:{name:"fixture",version:"1"}});if(!r.result)throw Error("initialize");await send(session,"notifications/initialized",undefined,true)}
 const call=(session,suffix,a=args[suffix])=>send(session,"tools/call",{name:prefix+suffix,arguments:a});
 const err=(r,code)=>r?.result?.isError===true&&r.result.structuredContent?.code===code;
 await init(owner);await init(foreign);
 const descriptors=[],pageSizes=[],frameBytes=[];let cursor;
 const bytes=s=>Array.from(s).reduce((n,c)=>{const cp=c.codePointAt(0);return n+(cp<128?1:cp<2048?2:cp<65536?3:4)},0);
 do{
  const r=await send(owner,"tools/list",cursor===undefined?undefined:{cursor});
  const list=r.result.tools;descriptors.push(...list);pageSizes.push(list.length);frameBytes.push(bytes(JSON.stringify(r)+"\n"));cursor=r.result.nextCursor;if(pageSizes.length>10)throw Error("cursor loop")
 }while(cursor!==undefined);
 const projection=t=>({name:t.name,...(t.title?{title:t.title}:{}),...(t.description?{description:t.description}:{}),inputSchema:t.inputSchema,...(t.outputSchema?{outputSchema:t.outputSchema}:{}),...(t.annotations?{annotations:t.annotations}:{})});
 check("full protocol catalog equals actual factory",JSON.stringify(canonical(descriptors))===JSON.stringify(canonical([...candidate].sort((a,b)=>a.name<b.name?-1:a.name>b.name?1:0).map(projection))));
 check("every list page within native 1 MiB frame",frameBytes.every(n=>n<=1024*1024));
 check("all pages bounded",pageSizes.every(n=>n<=100));
 for(const suffix of Object.keys(args))check("locked rejects "+suffix,err(await call(owner,suffix),"locked_or_not_ready"));
 const medication=()=>send(owner,"tools/call",{name:"organizer_medication_index_open",arguments:{name:" Synthetic / ? "}});
 check("locked medication rejected",err(await medication(),"locked_or_not_ready"));
 const status=await send(owner,"tools/call",{name:"organizer_status"});
 check("status remains available while locked",status.result?.isError===false&&status.result.structuredContent.locked===true);
 env.gesperrt=false;env.initialisiert=false;
 for(const suffix of Object.keys(args))check("not-ready rejects "+suffix,err(await call(owner,suffix),"locked_or_not_ready"));
 env.initialisiert=true;
 let nativeCalls=[];env.mcpNativeAufruf=async (...args)=>{nativeCalls.push(args);return {ok:true,launched:true}};env.mcpEditorPruefen=()=>{};
 const mr=await medication();check("medication launcher receipt only",mr.result?.structuredContent?.launcher_accepted===true&&mr.result?.structuredContent?.page_load_confirmed===false);check("medication dispatch limited to explicit name",nativeCalls.length===1&&nativeCalls[0][0]==="medikament_suchen"&&JSON.stringify(nativeCalls[0][1])===JSON.stringify({name:"Synthetic / ?"}));
 check("invalid list side rejected by schema",(await call(owner,"list_read",{...args.list_read,side:"other"})).error?.code===-32602);
 check("unexpected apply parameter rejected",(await call(owner,"apply",{...args.apply,allow:true})).error?.code===-32602);
 for(const suffix of ["read","list_read","decide","cancel","apply"])check("unknown token rejected "+suffix,err(await call(owner,suffix),"not_found"));
 check("busy sync prevents begin",err(await call(owner,"begin"),"native_busy"));
 const jobs=b.load("mcpDublettenAuftraege");
 const seed=(t,o,extra={})=>{const job={token:t,owner:o,book,before:JSON.stringify(book),expires:Date.now()+300000,phase:"review",controller:new HostAbortController(),timer:0,...extra};jobs.set(t,job);return job};
 const job=seed(token,owner);
 for(const suffix of ["read","list_read","decide","cancel","apply"])check("foreign session rejected "+suffix,err(await call(foreign,suffix),"not_found"));
 check("foreign attempts preserve owner's staged job",jobs.get(token)===job&&!job.controller.signal.aborted);
 check("owner cancel succeeds",(await call(owner,"cancel")).result?.structuredContent?.cancelled===true);
 check("cancel consumes own job",!jobs.has(token)&&job.controller.signal.aborted);
 const expired=seed(token,owner,{expires:Date.now()-1});
 check("expired job read rejected",err(await call(owner,"read"),"conflict"));
 check("expired job removed",!jobs.has(token)&&expired.controller.signal.aborted);
 const stale=seed(token,owner,{book:{kontakte:[]}});
 check("changed book job read rejected",err(await call(owner,"read"),"conflict"));
 check("changed book job removed",!jobs.has(token)&&stale.controller.signal.aborted);
 const own=seed(token,owner),other=seed(foreignToken,foreign);
 env.App.mcpClose(owner);
 check("closing owner consumes own job and session",!jobs.has(token)&&own.controller.signal.aborted&&!env.mcpSitzungen.has(owner));
 check("closing owner preserves foreign job and session",jobs.get(foreignToken)===other&&!other.controller.signal.aborted&&env.mcpSitzungen.has(foreign));
 env.App.mcpClose(foreign);
 check("both sessions fully cleaned",jobs.size===0&&env.mcpSitzungen.size===0);
 check("book fixture unchanged",JSON.stringify(book)==='{"kontakte":[],"einstellungen":{"allgemein":{}}}');
 return {path,counts,baseline:baseline.length,candidate:candidate.length,pageSizes,frameBytes,cases,constants:b.needed,descriptors};
}

const fs=require("node:fs"),path=require("node:path");
const root=process.argv[2]||process.cwd(), patchdir=process.argv[3]||__dirname;
const patches=["194-duplicate-desktop-js-rebase-20261220.patch","194-duplicate-desktop-mcp-registration-20261220.patch","194-duplicate-desktop-list-selection-20261220.patch","194-weather-mcp-linux-types-20261217.patch","194-medication-index-launch-integrated-20261221.patch"].map(n=>fs.readFileSync(path.join(patchdir,n),"utf8"));
(async()=>{const out=[];for(const file of ["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"]){const base=fs.readFileSync(path.join(root,file),"utf8"),proto=fs.readFileSync(path.join(root,file.replace("anwendung.js","mcp-protocol.js")),"utf8");out.push(await probe(file,base,patches,proto));}const parity=JSON.stringify(canonical(out[0].descriptors))===JSON.stringify(canonical(out[1].descriptors));if(!parity)throw Error("catalog parity");console.log(JSON.stringify({parity,results:out.map(({descriptors,...r})=>r)},null,2));})().catch(error=>{console.error(error);process.exitCode=1;});
