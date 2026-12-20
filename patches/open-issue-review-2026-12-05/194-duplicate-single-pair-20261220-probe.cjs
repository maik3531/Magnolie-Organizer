// Reproduce from two exact candidate source files, in Linux/Windows order; no real contact data.
// node probe.cjs linux/anwendung.js windows/anwendung.js [expected.patch]
const fs=require("node:fs");
function section(s,start,end){const a=s.indexOf(start),b=s.indexOf(end,a+start.length);if(a<0||b<0)throw Error("missing "+start);return s.slice(a,b);}

function transform(s){
 const old=section(s,"  async function starteDublettenAbgleich() {","\n  function baueSeiteAdressen(");
 const check=section(old,"      const kompatibel = ","      const karte = ");
 const draft=section(old,"      const entwurf = ","      mitMutationsSnapshot(");
 const helper1=`  function pruefeDublettenPaar(ziel, anderer) {
    if (!ziel || !anderer || typeof ziel.id !== "string" || !ziel.id ||
        typeof anderer.id !== "string" || !anderer.id || ziel.id === anderer.id) throw new Error(_("Conflict"));
    const aktuell = DATEN.kontakte.filter(k => k.id === ziel.id || k.id === anderer.id);
    if (aktuell.length !== 2 || !aktuell.includes(ziel) || !aktuell.includes(anderer)) throw new Error(_("Conflict"));
    const keys = new Set(dublettenSchluessel(ziel));
    if (!dublettenSchluessel(anderer).some(key => keys.has(key))) throw new Error(_("Conflict"));
${check.replace(/^  /gm,"")}  }

`;
 const helper2=`  function vervollstaendigeDublettenEntwurf(daten, ziel, anderer) {
    if (!daten || daten === DATEN || !Array.isArray(daten.kontakte) || daten.kontakte === DATEN.kontakte)
      throw new Error(_("Conflict"));
    const ziele = daten.kontakte.filter(k => k.id === ziel.id), andere = daten.kontakte.filter(k => k.id === anderer.id);
    if (ziele.length !== 1 || andere.length !== 1 || ziel.id === anderer.id ||
        DATEN.kontakte.includes(ziele[0]) || DATEN.kontakte.includes(andere[0])) throw new Error(_("Conflict"));
${draft.replace("      const entwurf = pruefung.daten.kontakte.find(k => k.id === ziel.id);","      const entwurf = ziele[0];").replaceAll("pruefung.daten.kontakte","daten.kontakte").replace(/^  /gm,"")}  }

`;
 const next=helper1+helper2+old.replace(check,"      pruefeDublettenPaar(ziel, anderer);\n").replace(draft,"      vervollstaendigeDublettenEntwurf(pruefung.daten, ziel, anderer);\n");
 if(s.split(old).length!==2||s.replace(old,next).replace(next,old)!==s)throw Error("not reversible");
 return {old,next,patched:s.replace(old,next)};
}

function fixtureSource(s,patched,mode){
 const funcs=section(s,"  function kopie(wert) {","\n  function setzeAktivenEditor(")+ "\n"+section(s,"  function dublettenSchluessel(k) {","\n  /* Führt eine Gruppe zusammen:")+"\n"+section(s,patched?"  function pruefeDublettenPaar(ziel, anderer) {":"  async function starteDublettenAbgleich() {","\n  function baueSeiteAdressen(");
 return new Function("mode",`
 const _=x=>x;
 const target={id:"a",uid:"ua",vorname:"Ada",nachname:"A",firma:"F",sync:true,syncQuellen:{one:{id:"source-a"}},kontaktAliase:{ids:["old-a"],uids:["old-ua"]},importBindungen:["a"],importHerkunfte:["A"],baum:[{freigabeId:"shared",version:1,partner:["a"],staende:["sa"]}]};
 const other={id:"b",uid:"ub",vorname:"Ada",nachname:"A",syncQuellen:{two:{id:"source-b"}},kontaktAliase:{ids:["old-b"],uids:["old-ub"]},importBindungen:["b"],importHerkunfte:["B"],baum:[{freigabeId:"shared",version:2,partner:["b"],staende:["sb"]}],fotos:[{foto:"photo",quellen:["import"]}]};
 const third={id:"c",uid:"uc",vorname:"Other",nachname:"C",emails:["link@x.test"],phones:[]};
 if(mode==="source-conflict")other.syncQuellen={one:{id:"different"}};
 if(mode==="provider-conflict")other.kontaktProviderKonflikte={one:{id:"x"}};
 if(mode==="uid-conflict")other.syncQuellen={two:{id:"different"}};
 if(mode==="allowed-compatible-conflict")other.syncQuellen={one:{id:"different"}};
 if(mode==="transitive"){target.emails=["bridge@x.test"];other.emails=["bridge@x.test","link@x.test"];}
 let DATEN={kontakte:[target,other,third],jahrestage:[{id:"birthday"}],unrelated:{x:1}},gesperrt=false,syncLaeuft=false,aktiverEditor=null,kontaktDateiPruefungSchliessen=null;
 if(mode==="busy")aktiverEditor={};
 const events=[], kanonischerText=x=>String(x||"").toLowerCase(),emailListe=k=>k.emails||[],telefonListe=k=>(k.phones||[]).map(wert=>({wert})),telefonSchluessel=x=>String(x);
 const kontaktKonfliktNurErgaenzungen=()=>!["source-conflict","provider-conflict","uid-conflict"].includes(mode);
 const kontaktInhaltszeit=async k=>{events.push("hash:"+k.id);if(mode==="hash-change")DATEN.unrelated.x++;return 10;};
 const pruefeKontaktDateiImport=async (cards,quelle,nurAblehnen,id,lokal)=>{events.push(["preview",cards[0].id,id,lokal]);if(mode==="cancel")return null;const daten=kopie(DATEN);if(mode==="preview-change")DATEN.unrelated.x++;return {daten,gueltig:()=>mode!=="review-stale"};};
 const baumKontaktBindungen=k=>k.baum||[],baumKontaktBindung=(k,id)=>(k.baum||[]).find(x=>x.freigabeId===id),setzeBaumKontaktBindung=(k,v)=>{k.baum=(k.baum||[]).filter(x=>x.freigabeId!==v.freigabeId).concat([v]);};
 const kontaktFotoVarianten=k=>k.fotos||[],merkeKontaktFoto=(k,foto,quelle)=>{(k.copiedPhotos??=[]).push([foto,quelle]);};
 const mitMutationsSnapshot=(reason,cb)=>{events.push(reason);if(mode==="snapshot-change")DATEN.unrelated.x++;if(mode!=="snapshot-denied")cb();};
 const inDenPapierkorb=(reason,k,name)=>events.push(["trash",reason,k.id,name]),kontaktName=k=>k.id;
 const normalisiereKontaktVerweise=()=>events.push("references"),zeichneAlles=()=>events.push("draw"),nachDauerhaftemSpeichern=()=>events.push("save"),zettel=x=>events.push(["message",x]);
 ${funcs}
 return {run:async()=>{await starteDublettenAbgleich();return {data:DATEN,events};},
 check:${patched?"pruefeDublettenPaar":"null"},finish:${patched?"vervollstaendigeDublettenEntwurf":"null"},target,other,third,book:DATEN,events};`)(mode);
}

async function runTests(old,updated){
 const eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b);const assert=(x,msg)=>{if(!x)throw Error(msg);};
 const results=[];
 for(const mode of ["normal","source-conflict","provider-conflict","uid-conflict","allowed-compatible-conflict","cancel","hash-change","preview-change","review-stale","snapshot-change","snapshot-denied","busy","transitive"]){
   const before=await fixtureSource(old,false,mode).run();
   const after=await fixtureSource(updated,true,mode).run();
   assert(eq(before,after),"GUI-equivalence "+mode);
   const merged=["normal","allowed-compatible-conflict","transitive"].includes(mode);
   assert(after.data.kontakte.length===(merged?2:3),"contact count "+mode);
   assert(after.events.includes("save")===merged,"save dispatch "+mode);
   if(merged){const survivor=after.data.kontakte.find(k=>k.id==="a");assert(survivor.kontaktAliase.ids.includes("b")&&survivor.importBindungen.includes("b")&&survivor.copiedPhotos[0][0]==="photo"&&survivor.baum[0].partner.includes("b"),"metadata "+mode);}
   results.push({case:"GUI-"+mode,pass:true});
 }
 function checkPair(mode,make,expected){
  const f=fixtureSource(updated,true,mode); const args=make(f);const before=JSON.stringify(f.book);let error=false;
  try{f.check(...args);}catch(e){if(e.message!=="Conflict")throw e;error=true;}
  assert(error===expected&&JSON.stringify(f.book)===before,"pair guard "+mode+" "+results.length);
  results.push({case:"pair-"+mode+"-"+results.length,pass:true,expectedReject:expected});
 }
 checkPair("normal",f=>[f.target,f.other],false);
 checkPair("normal",f=>[f.target,f.target],true);
 checkPair("normal",f=>[f.target,{...f.other}],true);
 checkPair("normal",f=>[f.target,null],true);
 checkPair("normal",f=>{f.book.kontakte.push({...f.other});return [f.target,f.other];},true);
 checkPair("transitive",f=>[f.target,f.third],true);
 checkPair("transitive",f=>[f.other,f.third],false);
 checkPair("source-conflict",f=>[f.target,f.other],true);
 checkPair("provider-conflict",f=>[f.target,f.other],true);
 checkPair("uid-conflict",f=>[f.target,f.other],true);
 checkPair("allowed-compatible-conflict",f=>[f.target,f.other],false);
 for(const mode of ["normal","missing-target","missing-source","ambiguous-target","ambiguous-source","same-array","live-target","live-source","same-book"]){
   const f=fixtureSource(updated,true,"normal"); let draft=JSON.parse(JSON.stringify(f.book));
   if(mode==="missing-target")draft.kontakte=draft.kontakte.filter(k=>k.id!=="a");
   if(mode==="missing-source")draft.kontakte=draft.kontakte.filter(k=>k.id!=="b");
   if(mode==="ambiguous-target")draft.kontakte.push({...draft.kontakte[0]});
   if(mode==="ambiguous-source")draft.kontakte.push({...draft.kontakte[1]});
   if(mode==="same-array")draft.kontakte=f.book.kontakte;
   if(mode==="live-target")draft.kontakte[0]=f.target;
   if(mode==="live-source")draft.kontakte[1]=f.other;
   if(mode==="same-book")draft=f.book;
   const before=JSON.stringify(f.book),draftBefore=JSON.stringify(draft);let error=false;
   try{f.finish(draft,f.target,f.other);}catch(e){if(e.message!=="Conflict")throw e;error=true;}
   assert(error===(mode!=="normal"),"draft guard "+mode);
   assert(JSON.stringify(f.book)===before,"live mutation "+mode);
   if(error)assert(JSON.stringify(draft)===draftBefore,"failed draft mutated "+mode);
   else assert(draft.kontakte.length===2&&draft.kontakte[0].kontaktAliase.ids.includes("b"),"draft valid");
   results.push({case:"draft-"+mode,pass:true});
 }
 return results;
}

function makePatch(path,orig,old,next){
 if(!old.endsWith("\n")||!next.endsWith("\n"))throw Error("newline");
 const begin=orig.slice(0,orig.indexOf(old)).split("\n").length-1;
 const lines=orig.split("\n"), ol=old.slice(0,-1).split("\n"),nl=next.slice(0,-1).split("\n");
 const prev=lines.slice(begin-3,begin),following=lines.slice(begin+ol.length,begin+ol.length+3);
 const oldHunk=[...prev,...ol,...following],newHunk=[...prev,...nl,...following];
 const start=begin-prev.length;
 if(JSON.stringify(lines.slice(start,start+oldHunk.length))!==JSON.stringify(oldHunk))throw Error("hunk old");
 const modified=lines.slice();modified.splice(start,oldHunk.length,...newHunk);
 if(modified.join("\n")!==orig.replace(old,next))throw Error("hunk forward");
 modified.splice(start,newHunk.length,...oldHunk);
 if(modified.join("\n")!==orig)throw Error("hunk reverse");
 return `diff --git a/${path} b/${path}\n--- a/${path}\n+++ b/${path}\n@@ -${start+1},${oldHunk.length} +${start+1},${newHunk.length} @@\n${prev.map(x=>" "+x).join("\n")}\n${ol.map(x=>"-"+x).join("\n")}\n${nl.map(x=>"+"+x).join("\n")}\n${following.map(x=>" "+x).join("\n")}\n`;
}

async function evaluate(paths,contents){
 const rows=[];
 for(let i=0;i<paths.length;i++){
  const orig=contents[i], {old,next,patched}=transform(orig);
  new Function(orig);new Function(patched);
  const cases=await runTests(orig,patched);
  rows.push({path:paths[i],cases,patch:makePatch(paths[i],orig,old,next)});
 }
 return rows;
}
(async()=>{const p=["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"];const r=await evaluate(p,process.argv.slice(2,4).map(x=>fs.readFileSync(x,"utf8")));if(process.argv[4]&&fs.readFileSync(process.argv[4],"utf8")!==r.map(x=>x.patch).join(""))throw Error("Patch differs");console.log(JSON.stringify(r.map(({path,cases})=>({path,cases,passed:cases.length})),null,2));})().catch(e=>{console.error(e);process.exitCode=1;});
