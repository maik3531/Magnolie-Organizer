// Test-only, based on the product-function extractor in #860 (596302ec).
// node fixtures.cjs CHECKOUT REF > fixtures.json
"use strict";
const cp=require("node:child_process");
const [root,ref]=process.argv.slice(2);
const git=(args)=>cp.execFileSync("git",args,{cwd:root,encoding:"utf8",maxBuffer:32*1024*1024});
const get=p=>git(["show",ref+":"+p]);
const cat=JSON.parse(get("contracts/holiday-official-catalog.json"));
 const names=["feiertagRegionen","feiertagQuelltyp","feiertagGebietIstGewaehlt","istGanzerGesetzlicherFeiertag","istEchterFerientag","feiertagLand","feiertagPasstZurAuswahl","kalenderGebietGiltIn","feiertagPasstZurRegion","zeitKalenderProjektion","zeitPruefen","personalSyncKanonisch","personalSyncUtf8","zeitOdsNutzlast","zeitZahl","zeitZivilMillis","zeitTextPruefen","zeitErfassungTag","zeitDatumTeile","zeitFesterOffset","formatGebiet","pad2"];
const cases=[];
const configs=[
 ["Scotland","GB","GB-SCT",true,"en-GB"],["Edinburgh","GB","GB-SCT-EDINBURGH",true,"de-DE"],
 ["England","GB","GB-ENG",true,"en-GB"],["Scotland disabled","GB","GB-SCT",false,"de-DE"],
 ["RU holiday on Sunday","RU","",true,"de-DE"],["RU disabled","RU","",false,"de-DE"]
];
for(const [edition,path] of [["linux","magnolie-organizer/web/anwendung.js"],["windows","magnolie-organizer-windows/app/web/anwendung.js"]]){
 const s=get(path);
  function extract(n){
   const k="  function "+n+"(",a=s.indexOf(k);
   if(a<0||s.indexOf(k,a+1)>=0)throw Error("Missing unique declaration "+n);
   const line=s.slice(a,s.indexOf("\n",a));if(line.endsWith(" }"))return line;
   const b=s.indexOf("\n  }",a);if(b<0)throw Error("Missing end "+n);return s.slice(a,b+4);
  }
  const a=s.indexOf("  const LAENDER = ["),b=s.indexOf("\n  ];",a);
  const routing=s.split("\n").filter(l=>l.startsWith("  const holidaySourceRouting = "));
  if(a<0||b<0||routing.length!==1)throw Error("Missing constants");
  const make=new Function("DATEN","msgid","_","pgettext","window","navigator",s.slice(a,b+5)+"\n"+routing[0]+"\n"+names.map(extract).join("\n")+"\nreturn zeitOdsNutzlast;");

 for(const [label,country,region,enabled,locale] of configs){
  const dates=country==="GB"?["2026-06-14","2026-06-15","2026-06-16"]:["2026-01-04","2026-01-16","2026-01-18"];
  for(const mode of ["work","meeting","both","none"]){
   const D={einstellungen:{regional:{formatLocale:locale,hourCycle:"h23"},ort:{land:country,region,alleRegionen:false,feiertage:enabled,ferien:true}},feiertage:JSON.parse(JSON.stringify(cat.countries[country].entries)),zeiterfassung:{reportName:"Test",entries:[]}};
   const entries=D.zeiterfassung.entries;
   for(const date of dates){
    const minute=t=>Date.parse(date+"T"+t+":00Z")/60000;
    const add=(type,start,end,pause)=>entries.push({id:"00000000-0000-4000-8000-"+String(entries.length+1).padStart(12,"0"),startMinute:minute(start),endMinute:minute(end),pauseMinutes:pause,zone:"UTC",type,note:"recorded",deleted:false});
    if(mode==="work"||mode==="both")add("Arbeit/Schicht","08:00","12:00",15);
    if(mode==="meeting"||mode==="both")add("Meeting","14:00","15:30",0);
   }
   const snapshot=JSON.stringify(D);
   const exportReport=make(D,x=>x,x=>x,(_ctx,x)=>x,{MagnolieI18n:{locale:()=>locale}},{language:locale});
   const [year,month]=dates[0].split("-").map(Number);
   const {cmd,sheet}=exportReport(year,month-1,"Test",dates.map(d=>Number(d.slice(-2))));
   if(cmd!=="zeit_ods"||sheet.entries.length!==entries.length||JSON.stringify(D)!==snapshot)throw Error("Wrong command, entries, or mutated input");
   cases.push({edition,label,mode,locale,dates,sheet});
  }
 }
}
console.log(JSON.stringify({ref:git(["rev-parse",ref]).trim(),cases}));
