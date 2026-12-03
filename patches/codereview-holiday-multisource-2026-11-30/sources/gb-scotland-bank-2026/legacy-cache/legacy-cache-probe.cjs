"use strict";
function audit(current,historical,catalog,oldCatalog){
 const cl=JSON.parse(catalog.content).countries.GB,old=JSON.parse(oldCatalog.content).countries.GB;
 const special=p=>p.entries.find(x=>x.von==="2026-06-15"&&x.name==="World Cup bank holiday");
 const prior=special(old),fresh=special(cl);
 if(JSON.stringify(prior.regions)!=='["GB-SCT"]'||!fresh.regions.includes("GB-SCT-EDINBURGH")||!cl.publicParentRegions["GB-SCT-EDINBURGH"].includes("GB-SCT"))throw Error("catalog pin");
 const clone=x=>JSON.parse(JSON.stringify(x));
 const names=["feiertagRegionen","feiertagRegionsformGueltig","feiertagMetadaten","feiertagHerkunft","kalenderQuellenRegel","kalenderQuelle","normalisiereFeiertagsQuellenNachweise","feiertagGepruefteQuelle","feiertagQuelltyp","feiertagGebietIstGewaehlt","istGanzerGesetzlicherFeiertag","istEchterFerientag","feiertagLand","feiertagPasstZurAuswahl","kalenderGebietGiltIn","feiertagPasstZurRegion","zeitKalenderProjektion","zeitPruefen","personalSyncKanonisch","personalSyncUtf8","enumWert","gueltigesISO","ausISO","isoVon","hatSchulferiengruppen","schulferienOhneRegion","normalisiereFeiertagsAbrufNachweis","normalisiereFeiertagsAbrufVerlauf","wendeFeiertageDatenAn"];
 function factory(f,currentCode){
  const s=f.content, extract=n=>{const k="  function "+n+"(",a=s.indexOf(k),b=s.indexOf("\n  }",a);if(a<0)return "";if(b<0||s.indexOf(k,a+1)>=0)throw Error(n);return s.slice(a,b+4)};
  const a=s.indexOf("  const LAENDER = ["),b=s.indexOf("\n  ];",a);
  const routing=s.split("\n").find(l=>l.startsWith("  const holidaySourceRouting = "))||"const holidaySourceRouting={};";
  const pad=s.split("\n").find(l=>l.startsWith("  function pad2(")),S=s.split("\n").find(l=>l.startsWith("const S = "));
  if(a<0||b<0||!pad||!S)throw Error("extract constants");
  const marker="    for (const f of Array.isArray(roh.feiertage) ? roh.feiertage : []) {";
  const start=s.indexOf(marker),end=s.indexOf("\n    }",start);
  if(currentCode&&(start<0||end<0||s.indexOf(marker,start+1)>=0))throw Error("normalize block");
  const load=currentCode?"function load(roh){const d={feiertage:[]};\n"+s.slice(start,end+6)+"\nreturn d.feiertage;}":"";
  return new Function("DATEN","_","pgettext","msgid","uid","ortStandAktualisieren",s.slice(a,b+5)+"\n"+routing+"\n"+pad+"\n"+S+"\nconst letzteSchulferienAbrufe=new WeakMap();\n"+names.map(extract).join("\n")+"\n"+load+"\nreturn {apply:wendeFeiertageDatenAn,project:zeitKalenderProjektion,land:LAENDER.find(x=>x.code==='GB'),"+(currentCode?"load":"")+"};");
 }
 const hostRow=(r,region)=>{const {von,bis,name,art,providerType,temporalScope,comment,country,nationwide,regions}=r;return {von,bis,name,art,providerType,temporalScope,comment,country,nationwide,regions:[...regions].sort(),region,regionName:""}};
 const req=region=>({land:"GB",region,alleRegionen:false,ferien:false,jahre:[2026]});
 const results=[];
 for(const [edition,f] of Object.entries(current)){
  let seq=0, callbacks=0;
  const args=[x=>x,(_ctx,x)=>x,x=>x,()=>`${edition}-generated-${++seq}`,()=>{callbacks++}];
  const initial={einstellungen:{ort:{land:"GB",region:"GB-SCT",alleRegionen:false,feiertage:true,ferien:false,jahre:[]}},feiertage:[]};
  const oldApp=factory(historical[edition],false)(initial,...args);
  const legacyEnvelope={jahre:[2026],feiertage:[hostRow(prior,"GB-SCT")],abrufbereiche:[]};
  const importedOld=oldApp.apply(clone(legacyEnvelope),req("GB-SCT")),legacy=clone(initial.feiertage[0]);
  if(!legacy)throw Error("old import no row");
  const unrelated={...legacy,id:"other",name:"Synthetic older record",von:"2025-06-15",bis:"2025-06-15"};
  const foreign={...legacy,id:"foreign",country:"DE",name:"Synthetic foreign record",region:"DE-SN",regions:["DE-SN"]};
  const school={...legacy,id:"school",name:"Synthetic parent school-only record",art:"school-holiday",providerType:"School"};
  const book=clone(initial);book.feiertage.push(unrelated,foreign,school);
  const x=factory(f,true)(book,...args);
  book.feiertage=x.load(clone(book));
  const loaded=clone(book.feiertage);
  const project=region=>{book.einstellungen.ort.region=region;return x.project().holidays.filter(v=>v.date==="2026-06-15");};
  const offlineChild=project("GB-SCT-EDINBURGH"),offlineParent=project("GB-SCT"),offlineForeign=project("GB-ENG");
  book.einstellungen.ort.region="GB-SCT-EDINBURGH";
  const empty=x.apply({jahre:[2026],feiertage:[],abrufbereiche:[{country:"GB",art:"public-holiday",region:"GB-SCT-EDINBURGH",von:"2026-01-01",bis:"2026-12-31"}]},req("GB-SCT-EDINBURGH"));
  const afterEmpty=clone(book.feiertage),emptyReceipt=clone(book.einstellungen.ort.abrufNachweis);
  const positive={jahre:[2026],feiertage:[hostRow(fresh,"GB-SCT-EDINBURGH")],abrufbereiche:[]};
  const first=x.apply(clone(positive),req("GB-SCT-EDINBURGH")),once=clone(book.feiertage);
  const second=x.apply(clone(positive),req("GB-SCT-EDINBURGH")),twice=clone(book.feiertage);
  const third=x.apply(clone(positive),req("GB-SCT-EDINBURGH")),thrice=clone(book.feiertage);
  const rows=book.feiertage.filter(v=>v.country==="GB"&&v.art==="public-holiday"&&v.von==="2026-06-15");
  const child=project("GB-SCT-EDINBURGH"),parent=project("GB-SCT"),england=project("GB-ENG");
  const schoolRow=book.feiertage.find(v=>v.id==="school");
  const checks={
   oldImport:importedOld===1&&legacy.regions.length===1&&legacy.regions[0]==="GB-SCT",
   loadPreservesLegacy:loaded[0].id===legacy.id&&loaded[0].regions.length===1&&loaded[0].regions[0]==="GB-SCT",
   offlineGapReproduced:offlineChild.length===0&&offlineParent.length===1&&offlineForeign.length===0,
   emptyNoDeletion:empty===0&&JSON.stringify(loaded)===JSON.stringify(afterEmpty),
   emptyNoCoverage:emptyReceipt.offeneFeiertagsJahre.includes(2026),
   positiveThreeTimes:first===1&&second===1&&third===1,
   oneRecordSameId:rows.length===1&&rows[0].id===legacy.id,
   bothAreas:child.length===1&&parent.length===1&&england.length===0,
   unrelatedPreserved:["other","foreign","school"].every(id=>JSON.stringify(loaded.find(v=>v.id===id))===JSON.stringify(book.feiertage.find(v=>v.id===id))),
   schoolUnexpanded:schoolRow.regions.length===1&&schoolRow.regions[0]==="GB-SCT",
   noCoverageClaim:book.einstellungen.ort.abrufNachweis.offeneFeiertagsJahre.includes(2026),
   repeatConverges:JSON.stringify(twice)===JSON.stringify(thrice),
  };
  results.push({edition,checks,legacy,offline:{child:offlineChild,parent:offlineParent,england:offlineForeign},emptyReceipt,refresh:{first:once.find(v=>v.id===legacy.id),second:twice.find(v=>v.id===legacy.id),third:thrice.find(v=>v.id===legacy.id),byteStableFirstToSecond:JSON.stringify(once)===JSON.stringify(twice)},child,parent,england,positiveReceipt:book.einstellungen.ort.abrufNachweis});
 }
 return {sourceBlobs:Object.fromEntries(Object.entries(current).map(([k,v])=>[k,v.sha])),historicalBlobs:Object.fromEntries(Object.entries(historical).map(([k,v])=>[k,v.sha])),catalog:catalog.sha,historicalCatalog:oldCatalog.sha,results};
}
module.exports=audit;
if(require.main===module){const cp=require("node:child_process"),root=process.argv[2]||process.cwd();const get=(ref,path)=>({content:cp.execFileSync("git",["show",ref+":"+path],{cwd:root,encoding:"utf8",maxBuffer:32*1024*1024}),sha:cp.execFileSync("git",["rev-parse",ref+":"+path],{cwd:root,encoding:"utf8"}).trim()});const current="7adceb91c9fbcc00683568d484ea3114e820d6e4",old="f74dbc58114361eafa738a458ceaeb87fda4c165";const getApps=r=>({linux:get(r,"magnolie-organizer/web/anwendung.js"),windows:get(r,"magnolie-organizer-windows/app/web/anwendung.js")});const result=audit(getApps(current),getApps(old),get(current,"contracts/holiday-official-catalog.json"),get(old,"contracts/holiday-official-catalog.json"));console.log(JSON.stringify(result,null,2));if(result.results.some(x=>Object.values(x.checks).some(v=>!v)))process.exitCode=1;}
