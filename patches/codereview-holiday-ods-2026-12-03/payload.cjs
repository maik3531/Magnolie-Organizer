"use strict";
// Refs #860. Extracts real source functions from the pinned checkout.
// Fixtures are entirely synthetic work records on actual GB catalog dates.
function build(sources,catalog,catalogBlob) {
 const rows=catalog.countries.GB.entries;
 const select=(name,date)=>{const a=rows.filter(x=>x.name===name&&x.von===date);if(a.length!==1)throw Error("Non-unique fact "+name);return a[0];};
 const special=select("World Cup bank holiday","2026-06-15");
 select("School closed","2026-09-14");select("School resumes","2026-08-12");
 const names=["feiertagRegionen","feiertagQuelltyp","feiertagGebietIstGewaehlt","istGanzerGesetzlicherFeiertag","istEchterFerientag","feiertagLand","feiertagPasstZurAuswahl","kalenderGebietGiltIn","feiertagPasstZurRegion","zeitKalenderProjektion","zeitPruefen","personalSyncKanonisch","personalSyncUtf8","zeitOdsNutzlast","zeitZahl","zeitZivilMillis","zeitTextPruefen","zeitErfassungTag","zeitDatumTeile","zeitFesterOffset","formatGebiet","pad2"];
 const cases=[];
 const vectors=[
  ["Scotland","GB-SCT","2026-06-15","2026-06-14",true,false,true,"World Cup bank holiday","en-GB",null],
  ["Edinburgh","GB-SCT-EDINBURGH","2026-06-15","2026-06-14",true,false,true,"World Cup bank holiday","de-DE",null],
  ["England","GB-ENG","2026-06-15","2026-06-14",true,false,false,"World Cup bank holiday","ar-EG",null],
  ["country only","","2026-06-15","2026-06-14",true,false,false,"World Cup bank holiday","pl-PL",null],
  ["explicit all regions","","2026-06-15","2026-06-14",true,true,true,"World Cup bank holiday","ar-EG",null],
  ["disabled","GB-SCT-EDINBURGH","2026-06-15","2026-06-14",false,false,false,"World Cup bank holiday","en-GB",null],
  ["school closure","GB-SCT-EDINBURGH","2026-09-14","2026-09-13",true,false,false,"School closed","de-DE",null],
  ["school resumes","GB-SCT-EDINBURGH","2026-08-12","2026-08-09",true,false,false,"School resumes","pl-PL",null],
  ["Bank canary","GB-SCT-EDINBURGH","2026-06-15","2026-06-14",true,false,false,"World Cup bank holiday","ar-EG",{providerType:"Bank"}],
  ["HalfDay canary","GB-SCT-EDINBURGH","2026-06-15","2026-06-14",true,false,false,"World Cup bank holiday","de-DE",{temporalScope:"HalfDay"}]
 ];
 for(const [edition,{content:s}] of Object.entries(sources)){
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
  for(const [label,region,date,sunday,enabled,all,holiday,name,locale,change] of vectors){
   const D={einstellungen:{regional:{formatLocale:locale,hourCycle:"h23"},ort:{land:"GB",region,alleRegionen:all,feiertage:enabled,ferien:true}},feiertage:JSON.parse(JSON.stringify(change?[{...special,...change}]:rows)),zeiterfassung:{reportName:"Synthetic #860",entries:[]}};
   const minute=t=>Date.parse(date+"T"+t+":00Z")/60000;
   const rec=(i,start,end,pause,note,deleted=false)=>({id:"00000000-0000-4000-8000-"+String(i).padStart(12,"0"),startMinute:minute(start),endMinute:end===null?null:minute(end),pauseMinutes:pause,zone:"UTC",type:"Synthetic "+i,note,deleted});
   D.zeiterfassung.entries=[rec(2,"18:00","19:00",5,"Second"),rec(1,"09:00","17:00",30,'=HYPERLINK("not a formula") <&>'),rec(3,"20:00",null,7,"Open"),rec(4,"21:00","22:00",0,"Deleted",true)];
   const before=JSON.stringify(D), t=make(D,x=>x,x=>x,(_ctx,x)=>x,{MagnolieI18n:{locale:()=>locale}},{language:locale});
   const [y,m,d]=date.split("-").map(Number), {cmd,sheet}=t(y,m-1,"Synthetic #860",[d,Number(sunday.slice(8))]);
   const actual=sheet.calendar.holidays.filter(x=>x.date===date);
   if(cmd!=="zeit_ods"||actual.some(x=>x.name===name)!==holiday||actual.length!==Number(holiday)||sheet.calendar.holidays.some(x=>x.date===sunday)||sheet.entries.length!==3||sheet.entries.some(x=>x.deleted)||JSON.stringify(D)!==before)throw Error(edition+" "+label+" unexpected projection "+JSON.stringify({actual,sunday,entries:sheet.entries.length}));
   cases.push({id:edition+" / "+label,date,sunday,holiday,name,sheet});
  }
 }
 if(cases.length!==20)throw Error("Incomplete two-edition matrix");
 return {schemaVersion:1,sourceBlobs:Object.fromEntries(Object.entries(sources).map(([k,v])=>[k,v.sha])),catalogBlob,cases};
}
module.exports=build;
if(require.main===module){
 const cp=require("node:child_process"),fs=require("node:fs"),root=process.argv[2]||process.cwd(),ref=process.argv[3]||"HEAD",out=process.argv[4];
 if(!out)throw Error("Output path required");
 const get=p=>({content:cp.execFileSync("git",["show",ref+":"+p],{cwd:root,encoding:"utf8",maxBuffer:32*1024*1024}),sha:cp.execFileSync("git",["rev-parse",ref+":"+p],{cwd:root,encoding:"utf8"}).trim()});
 const cat=get("contracts/holiday-official-catalog.json"), result=build({linux:get("magnolie-organizer/web/anwendung.js"),windows:get("magnolie-organizer-windows/app/web/anwendung.js")},JSON.parse(cat.content),cat.sha);
 fs.writeFileSync(out,JSON.stringify(result,null,2)+"\n",{flag:"wx"});
 console.log(JSON.stringify({cases:result.cases.length,sourceBlobs:result.sourceBlobs,catalogBlob:result.catalogBlob,ref}));
}
