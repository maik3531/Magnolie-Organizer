"use strict";
// Refs #860. Extracted product functions; no DOM layout, no native ODS file.
function audit(sources,catalog){
 const rows=catalog.countries.GB.entries, cases=[];
 const special=rows.filter(x=>x.von==="2026-06-15"&&x.name==="World Cup bank holiday"),school=rows.filter(x=>x.von==="2026-09-14"&&x.art==="school-holiday"&&x.regions.includes("GB-SCT-EDINBURGH")),marker=rows.filter(x=>x.von==="2026-08-12"&&x.providerType==="BackToSchool"&&x.regions.includes("GB-SCT-EDINBURGH"));
 if(special.length!==1||school.length!==1||marker.length!==1)throw Error("Pinned GB facts missing");
 const names=["feiertagRegionen","feiertagQuelltyp","feiertagGebietIstGewaehlt","istGanzerGesetzlicherFeiertag","istEchterFerientag","feiertagLand","feiertagPasstZurAuswahl","kalenderGebietGiltIn","feiertagPasstZurRegion","zeitKalenderProjektion","zeitPruefen","personalSyncKanonisch","personalSyncUtf8","zeitOdsNutzlast","zeitDruckSeite","zeitZahl","zeitZivilMillis","zeitTextPruefen","zeitErfassungTag","zeitDatumTeile","zeitFesterOffset","formatGebiet","pad2"];
 for(const [edition,{content:s}] of Object.entries(sources)){
  function extract(n){
   const k="  function "+n+"(",a=s.indexOf(k);
   if(a<0||s.indexOf(k,a+1)>=0)throw Error("Cannot locate unique function "+n);
   const line=s.slice(a,s.indexOf("\n",a));
   if(line.endsWith(" }"))return line;
   const b=s.indexOf("\n  }",a);if(b<0)throw Error("Missing end "+n);return s.slice(a,b+4);
  }
  const a=s.indexOf("  const LAENDER = ["),b=s.indexOf("\n  ];",a);
  const routing=s.split("\n").filter(l=>l.startsWith("  const holidaySourceRouting = "));
  if(a<0||b<0||routing.length!==1)throw Error("Missing constants");
  const make=new Function("DATEN","msgid","_","pgettext","window","navigator","zeitDruckUmbrechen",s.slice(a,b+5)+"\n"+routing[0]+"\n"+names.map(extract).join("\n")+"\nreturn {zeitOdsNutzlast,zeitDruckSeite};");
  function check(id,actual,expected){cases.push({edition,id,actual,expected,ok:JSON.stringify(actual)===JSON.stringify(expected)})}
  for(const locale of ["en-GB","de-DE","ar-EG","pl-PL"]){
   const D={einstellungen:{regional:{formatLocale:locale,hourCycle:"h23"},ort:{land:"GB",region:"GB-SCT-EDINBURGH",alleRegionen:false,feiertage:true,ferien:true}},feiertage:JSON.parse(JSON.stringify(rows)),zeiterfassung:{reportName:"Test",entries:[]}};
   const t=make(D,x=>x,x=>x,(_ctx,x)=>x,{MagnolieI18n:{locale:()=>locale}},{language:locale},html=>html);
   for(const [id,region,date,enabled,expected,change] of [
    ["Scotland","GB-SCT","2026-06-15",true,true,null],
    ["Edinburgh","GB-SCT-EDINBURGH","2026-06-15",true,true,null],
    ["England","GB-ENG","2026-06-15",true,false,null],
    ["Wales","GB-WLS","2026-06-15",true,false,null],
    ["country only","","2026-06-15",true,false,null],
    ["disabled","GB-SCT-EDINBURGH","2026-06-15",false,false,null],
    ["school closure","GB-SCT-EDINBURGH","2026-09-14",true,false,null],
    ["school return","GB-SCT-EDINBURGH","2026-08-12",true,false,null],
    ["Bank control","GB-SCT-EDINBURGH","2026-06-15",true,false,{providerType:"Bank"}],
    ["HalfDay control","GB-SCT-EDINBURGH","2026-06-15",true,false,{temporalScope:"HalfDay"}]
   ]){
    Object.assign(D.einstellungen.ort,{region,feiertage:enabled});
    D.feiertage=change?[{...special[0],...change}]:JSON.parse(JSON.stringify(rows));
    const startMinute=Date.parse(date+"T09:00:00Z")/60000;
    D.zeiterfassung.entries=[{startMinute,endMinute:startMinute+480,zone:"UTC",pauseMinutes:30,deleted:false}];
    const before=JSON.stringify(D);
    const [y,m,d]=date.split("-").map(Number), {cmd,sheet}=t.zeitOdsNutzlast(y,m-1,"Test",[d]), html=t.zeitDruckSeite(sheet);
    const key=locale+" "+id;
    check(key+" command",cmd,"zeit_ods");
    check(key+" actual holiday row",sheet.calendar.holidays.some(x=>x.date===date),expected);
    check(key+" printable holiday row",(html.match(/<tr class="holiday">/g)||[]).length,Number(expected));
    check(key+" local entry minutes",[sheet.entries[0]?.localStartMinute,sheet.entries[0]?.localEndMinute,sheet.entries[0]?.pauseMinutes],[startMinute,startMinute+480,30]);
    const totals=html.match(/<tr class="totals">[\s\S]*?<\/tr>/)?.[0]||"";
    const localDigits=x=>String(x).replace(/[0-9]/g,z=>sheet.digits[Number(z)]);
    check(key+" gross pause net totals",[...totals.matchAll(/<td class="number">([^<]*)<\/td>/g)].map(x=>x[1]),["08:00","30","07:30"].map(localDigits));
    check(key+" no state mutation",JSON.stringify(D)===before,true);
   }
  }
 }
 return {inputs:Object.fromEntries(Object.entries(sources).map(([k,v])=>[k,v.sha])),total:cases.length,passed:cases.filter(x=>x.ok).length,failed:cases.filter(x=>!x.ok),cases};
}
function run(sources,catalog){
 const normal=audit(sources,catalog),mutations=[];
 for(const [edition,source] of Object.entries(sources)){
  for(const [id,fn,needle,replacement] of [
   ["print holiday highlight removed","zeitDruckSeite",'const klasse = feiertage.length ? "holiday"','const klasse = false ? "holiday"'],
   ["class filter removed","zeitKalenderProjektion",'if (!istGanzerGesetzlicherFeiertag(wert) || !feiertagPasstZurRegion(wert, true)) continue;','if (!feiertagPasstZurRegion(wert, true)) continue;'],
   ["actual net minutes removed on holidays","zeitDruckSeite",'netto += minuten - pausen;','netto += feiertage.length ? 0 : minuten - pausen;']
  ]){
   const a=source.content.indexOf("  function "+fn+"("),b=source.content.indexOf("\n  }",a)+4,part=source.content.slice(a,b);
   if(part.split(needle).length!==2)throw Error("Non-unique mutation target "+edition+" "+id);
   const t=audit({[edition]:{...source,content:source.content.slice(0,a)+part.replace(needle,replacement)+source.content.slice(b)}},catalog);
   mutations.push({edition,id,detected:t.failed.length>0,failedCases:t.failed.map(x=>x.id)});
  }
 }
 return {...normal,mutations,mutationsDetected:mutations.filter(x=>x.detected).length};
}
module.exports=run;
if(require.main===module){const cp=require("node:child_process"),root=process.argv[2]||process.cwd(),ref=process.argv[3]||"48cb36626967053dc7a2274b953ad49edd143e73";const get=p=>({content:cp.execFileSync("git",["show",ref+":"+p],{cwd:root,encoding:"utf8",maxBuffer:32*1024*1024}),sha:cp.execFileSync("git",["rev-parse",ref+":"+p],{cwd:root,encoding:"utf8"}).trim()});const cat=get("contracts/holiday-official-catalog.json");const r=run({linux:get("magnolie-organizer/web/anwendung.js"),windows:get("magnolie-organizer-windows/app/web/anwendung.js")},JSON.parse(cat.content));console.log(JSON.stringify({...r,ref,catalogBlob:cat.sha},null,2));if(r.failed.length||r.mutationsDetected!==r.mutations.length)process.exitCode=1;}
