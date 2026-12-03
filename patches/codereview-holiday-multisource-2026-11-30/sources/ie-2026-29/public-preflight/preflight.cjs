// Refs #860. Diagnostic reproduction, not a shipping source profile.
"use strict";
const {execFileSync}=require("node:child_process");
const main="7adceb91c9fbcc00683568d484ea3114e820d6e4", candidateCommit="84def50ef691bfcb845b0e1773f6683269237073", rawSha="0ffb255ccc9fea1e75c308f392d6ccc60ecb7ef2";
const git=(...args)=>execFileSync("git",args,{encoding:"utf8",maxBuffer:32*1024*1024});
const paths=["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"];
const pins={"linux":"ec5f3fe5fb9328e273182517ba65ac4bf3fd8eca","windows":"290a30d5d5772b3f8628e70acb93848a4fa9d4a1"};
const apps=Object.fromEntries(["linux","windows"].map((k,i)=>{const ref=main+":"+paths[i];const sha=git("rev-parse",ref).trim();if(sha!==pins[k])throw Error("Source pin mismatch "+k);return [k,{sha,content:git("show",ref)}]}));
const candidate=JSON.parse(git("show",candidateCommit+":"+"patches/codereview-holiday-multisource-2026-11-30/sources/ie-2026-29/candidate.json"));
const raw=JSON.parse(git("cat-file","-p",rawSha));
function audit(apps,candidate,raw){
 const clone=x=>JSON.parse(JSON.stringify(x));
 const names=["feiertagRegionen","feiertagRegionsformGueltig","feiertagMetadaten","feiertagHerkunft","kalenderQuellenRegel","kalenderQuelle","normalisiereFeiertagsQuellenNachweise","feiertagGepruefteQuelle","feiertagQuelltyp","feiertagGebietIstGewaehlt","istGanzerGesetzlicherFeiertag","istEchterFerientag","feiertagLand","feiertagPasstZurAuswahl","kalenderGebietGiltIn","feiertagPasstZurRegion","zeitKalenderProjektion","zeitPruefen","personalSyncKanonisch","personalSyncUtf8","enumWert","gueltigesISO","ausISO","isoVon","hatSchulferiengruppen","schulferienOhneRegion","normalisiereFeiertagsAbrufNachweis","normalisiereFeiertagsAbrufVerlauf","wendeFeiertageDatenAn"];
 const sid="ie-statutory-fixture",revision="a".repeat(64),scope="national-statutory-public",kind="public-holiday";
 const meta={name:"Irish statutory calendar (test only)",url:candidate.sourceRefs.law,provider:"official-catalog",country:"IE",art:kind,status:"verified",revision,reviewedOn:"2026-12-03",requiresRegion:false,regions:[],years:[2026,2027,2028],scope};
 const req={land:"IE",region:"",alleRegionen:false,ferien:false,jahre:[2027]};
 const rawYear=raw.filter(x=>x.startDate.startsWith("2027")); if(rawYear.length!==10)throw Error("raw fixture");
 const oldRows=rawYear.map(x=>({von:x.startDate,bis:x.endDate,name:x.name.find(n=>n.language==="EN").text,art:kind,providerType:x.type,temporalScope:x.temporalScope,comment:"",country:"IE",nationwide:true,region:"",regions:[],regionName:""}));
 const dates=candidate.publicDates["2027"].map(x=>"2027-"+x);
 const newRows=oldRows.map((x,i)=>({...x,von:dates[i],bis:dates[i],sourceId:sid,sourceRevision:revision,sourceRecordId:"public-2027-"+(i+1),sourceScope:scope}));
 if(oldRows.find(x=>x.name==="June Holiday")?.von!=="2027-06-04"||newRows.find(x=>x.name==="June Holiday")?.von!=="2027-06-07")throw Error("June fixture");
 if(newRows.some(x=>x.name!=="June Holiday"&&!oldRows.some(y=>y.name===x.name&&y.von===x.von)))throw Error("unexpected positional date mismatch");
 const proof={country:"IE",region:"",art:kind,year:2027,sourceId:sid,sourceRevision:revision,status:"verified",scope};
 const yearScope={country:"IE",region:"",art:kind,von:"2027-01-01",bis:"2027-12-31"};
 function factory(f,book,active,edition){const s=f.content;const extract=n=>{const k="  function "+n+"(",a=s.indexOf(k),b=s.indexOf("\n  }",a);if(a<0)return "";if(b<0||s.indexOf(k,a+1)>=0)throw Error(n);return s.slice(a,b+4)};const a=s.indexOf("  const LAENDER = ["),b=s.indexOf("\n  ];",a);const route=s.split("\n").find(l=>l.startsWith("  const holidaySourceRouting = "));if(!route)throw Error("routing missing");const routing=JSON.parse(route.slice(route.indexOf("Object.freeze(")+14,-2));if(active){routing.sources[sid]=meta;routing.policies.push({country:"IE",art:kind,sources:[sid]});}
 const pad=s.split("\n").find(l=>l.startsWith("  function pad2(")),S=s.split("\n").find(l=>l.startsWith("const S = "));
 const marker="    for (const f of Array.isArray(roh.feiertage) ? roh.feiertage : []) {",start=s.indexOf(marker),end=s.indexOf("\n    }",start);
 if(a<0||b<0||!pad||!S||start<0||end<0)throw Error("extract");
 const load="function load(roh){const d={feiertage:[]};\n"+s.slice(start,end+6)+"\nreturn d.feiertage;}";
 let seq=0;return new Function("DATEN","_","pgettext","msgid","uid","ortStandAktualisieren",s.slice(a,b+5)+"\nconst holidaySourceRouting="+JSON.stringify(routing)+";\n"+pad+"\n"+S+"\nconst letzteSchulferienAbrufe=new WeakMap();\n"+names.map(extract).join("\n")+"\n"+load+"\nreturn {apply:wendeFeiertageDatenAn,project:zeitKalenderProjektion,load};")(book,x=>x,(_ctx,x)=>x,x=>x,()=>`${edition}-${active?"new":"old"}-${++seq}`,()=>{});
 }
 const results=[];
 for(const [edition,f] of Object.entries(apps)){
  const book={einstellungen:{ort:{land:"IE",region:"",alleRegionen:false,feiertage:true,ferien:false,jahre:[]}},feiertage:[]};
  const oldApp=factory(f,book,false,edition);const oldCount=oldApp.apply({jahre:[2027],feiertage:clone(oldRows),abrufbereiche:[]},req);
  const old=clone(book.feiertage);const extras=[{...old[0],id:"manual-like",name:"Synthetic user holiday",von:"2027-07-14",bis:"2027-07-14"},{...old[0],id:"foreign",country:"GB",name:"Synthetic foreign holiday",von:"2027-06-04",bis:"2027-06-04"},{...old[0],id:"school",art:"school-holiday",providerType:"School",name:"Synthetic school holiday",von:"2027-06-07",bis:"2027-06-07"}];
  book.feiertage.push(...extras);const app=factory(f,book,true,edition);book.feiertage=app.load(clone(book));const before=clone(book.feiertage);
  const envelope={jahre:[2027],feiertage:clone(newRows),abrufbereiche:[yearScope],quellen:[proof]};
  const bad=app.apply({...clone(envelope),quellen:[]},req);const afterBad=clone(book.feiertage);
  const first=app.apply(clone(envelope),req),once=clone(book.feiertage),project=app.project();
  const second=app.apply(clone(envelope),req),twice=clone(book.feiertage);
  const ids=x=>x.filter(v=>v.sourceId===sid).map(v=>v.id).sort();
  const clean={einstellungen:{ort:{land:"IE",region:"",alleRegionen:false,feiertage:true,ferien:false,jahre:[]}},feiertage:[]};
  const cleanApp=factory(f,clean,true,edition+"-clean");const cleanCount=cleanApp.apply(clone(envelope),req);const cleanProject=cleanApp.project();
  const checks={
   originalImport:oldCount===10&&old.length===10&&old.every(v=>!v.sourceId),
   oldProviderIdentityLost:old.every(v=>!rawYear.some(r=>r.id===v.id)),
   noProofNoChange:bad===null&&JSON.stringify(before)===JSON.stringify(afterBad),
   nationalSourceAccepted:first===10&&ids(once).length===10&&once.filter(v=>v.sourceId===sid).every(v=>v.nationwide===true&&v.region===""&&v.regions.length===0),
   oldRowsPreserved:old.every(v=>once.some(n=>n.id===v.id&&!n.sourceId)),
   noDeletionAuthority:book.einstellungen.ort.abrufNachweis.offeneFeiertagsJahre.includes(2027),
   dateConflictReproduced:project.holidays.some(v=>v.date==="2027-06-04"&&v.name==="June Holiday")&&project.holidays.some(v=>v.date==="2027-06-07"&&v.name==="June Holiday"),
   foreignAndSchoolNotProjected:!project.holidays.some(v=>v.name==="Synthetic foreign holiday"||v.name==="Synthetic school holiday"),
   allUserLikeDataPreserved:extras.every(x=>once.some(v=>v.id===x.id&&v.name===x.name)),
   repeatedStableSourceIds:second===10&&JSON.stringify(ids(once))===JSON.stringify(ids(twice)),
   repeatedNoAdditionalRows:once.length===twice.length,
   exactProjectionDedup:project.holidays.filter(v=>v.date==="2027-01-01"&&v.name==="New Year's Day").length===1,
   freshBookCorrect:cleanCount===10&&clean.feiertage.length===10&&cleanProject.holidays.filter(x=>x.name==="June Holiday").length===1&&cleanProject.holidays.some(x=>x.name==="June Holiday"&&x.date==="2027-06-07")&&!cleanProject.holidays.some(x=>x.date==="2027-06-04")
  };results.push({edition,checks,oldRows:old.length,newRows:ids(once).length,storedAfter:once.length,projectedJune:project.holidays.filter(v=>v.name==="June Holiday"),receipt:book.einstellungen.ort.abrufNachweis});
 }
 return {fixtureOnly:true,sourceBlobs:Object.fromEntries(Object.entries(apps).map(([k,v])=>[k,v.sha])),results};
}
const result=audit(apps,candidate,raw);
console.log(JSON.stringify(result,null,2));
if(!result.results.every(x=>Object.values(x.checks).every(Boolean)))process.exitCode=1;
else if(process.argv.includes("--require-safe-activation")&&result.results.some(x=>x.checks.dateConflictReproduced))process.exitCode=2;
