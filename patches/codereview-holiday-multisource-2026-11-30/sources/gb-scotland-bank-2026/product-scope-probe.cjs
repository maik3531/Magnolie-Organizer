"use strict";
// #860: extracted source-function test; not full GUI or native exporter.
function audit(sources,catalog) {
  const cases=[], inputs=Object.fromEntries(Object.entries(sources).map(([k,v])=>[k,v.sha]));
  const gb=catalog.countries.GB, rows=gb.entries;
  const special=rows.filter(x=>x.von==="2026-06-15"&&x.name==="World Cup bank holiday");
  const school=rows.filter(x=>x.von==="2026-09-14"&&x.art==="school-holiday"&&x.regions.includes("GB-SCT-EDINBURGH"));
  const marker=rows.filter(x=>x.von==="2026-08-12"&&x.providerType==="BackToSchool"&&x.regions.includes("GB-SCT-EDINBURGH"));
  if(special.length!==1||school.length!==1||marker.length!==1)throw Error("Expected pinned source rows missing or ambiguous");
  const names=["feiertagRegionen","feiertagQuelltyp","feiertagGebietIstGewaehlt","istGanzerGesetzlicherFeiertag","istEchterFerientag","feiertagLand","feiertagPasstZurAuswahl","kalenderGebietGiltIn","feiertagPasstZurRegion","zeitKalenderProjektion","zeitPruefen","personalSyncKanonisch","personalSyncUtf8"];
  for(const [edition,{content:s}] of Object.entries(sources)){
    function extract(n){const k="  function "+n+"(",a=s.indexOf(k),b=s.indexOf("\n  }",a);if(a<0||b<0||s.indexOf(k,a+1)>=0)throw Error("Cannot locate unique function "+n);return s.slice(a,b+4)}
    const a=s.indexOf("  const LAENDER = ["),b=s.indexOf("\n  ];",a);
    if(a<0||b<0)throw Error("Missing LAENDER");
    const routing=s.split("\n").filter(l=>l.startsWith("  const holidaySourceRouting = "));
    if(routing.length!==1)throw Error("Missing unique routing declaration");
    const make=new Function("DATEN","msgid","_","pgettext",s.slice(a,b+5)+"\n"+routing[0]+"\n"+names.map(extract).join("\n")+"\nreturn {istGanzerGesetzlicherFeiertag,istEchterFerientag,feiertagPasstZurAuswahl,feiertagPasstZurRegion,zeitKalenderProjektion,LAENDER};");
    function check(id,actual,expected){const ok=JSON.stringify(actual)===JSON.stringify(expected);cases.push({edition,id,actual,expected,ok})}
    const D={einstellungen:{ort:{land:"GB",region:"",alleRegionen:false,feiertage:true,ferien:true}},feiertage:JSON.parse(JSON.stringify(rows))};
    const t=make(D,x=>x,x=>x,(_ctx,x)=>x);
    const before=JSON.stringify(D.feiertage);
    const june="2026-06-15", sept="2026-09-14", aug="2026-08-12";
    const count=(month,date,name)=>t.zeitKalenderProjektion(month).holidays.filter(x=>x.date===date&&(!name||x.name===name)).length;
    for(const [land,region,expected,schoolExpected] of [["GB","GB-SCT",true,false],["GB","GB-SCT-EDINBURGH",true,true],["GB","GB-ENG",false,false],["GB","GB-WLS",false,false],["GB","GB-NIR",false,false],["GB","GB-ENG-LEEDS-LA",false,false],["GB","",false,false],["DE","DE-SN",false,false]]){
      Object.assign(D.einstellungen.ort,{land,region,feiertage:true});
      const key=land+"/"+region;
      check(key+" special work calendar",t.istGanzerGesetzlicherFeiertag(special[0])&&t.feiertagPasstZurRegion(special[0]),expected);
      check(key+" June export",count("2026-06",june,special[0].name),Number(expected));
      check(key+" Edinburgh school selection",t.istEchterFerientag(school[0])&&t.feiertagPasstZurAuswahl(school[0]),schoolExpected);
      check(key+" school excluded from time export",count("2026-09",sept,school[0].name),0);
      check(key+" marker excluded from school",t.istEchterFerientag(marker[0]),false);
      check(key+" marker excluded from time export",count("2026-08",aug,marker[0].name),0);
    }
    Object.assign(D.einstellungen.ort,{land:"GB",region:"GB-SCT-EDINBURGH",feiertage:true});
    const projected=t.zeitKalenderProjektion("2026-06").holidays.find(x=>x.date===june&&x.name===special[0].name);
    check("export includes selected child",projected?.regions.includes("GB-SCT-EDINBURGH"),true);
    check("export retains original scope",projected?.regions.includes("GB-SCT"),true);
    check("school is not created by June public date",rows.some(x=>x.art==="school-holiday"&&x.regions.includes("GB-SCT-EDINBURGH")&&x.von<=june&&x.bis>=june),false);
    check("source immutable",JSON.stringify(D.feiertage)===before,true);
    D.einstellungen.ort.feiertage=false;
    check("holidays disabled",count("2026-06",june,special[0].name),0);
    check("disabled region gate",t.feiertagPasstZurRegion(special[0]),false);
    D.einstellungen.ort.feiertage=true;
    // Explicit synthetic controls: identical row, only semantic type changed.
    for(const change of [{providerType:"Bank"},{providerType:"Optional"},{providerType:"Observance"},{temporalScope:"HalfDay"},{art:"school-holiday",providerType:"School"}]){
      D.feiertage=[{...special[0],...change}];
      check("synthetic "+JSON.stringify(change),count("2026-06",june),0);
    }
  }
  return {inputs,total:cases.length,passed:cases.filter(x=>x.ok).length,failed:cases.filter(x=>!x.ok),cases};
}
function runWithMutations(sources,catalog){
 const normal=audit(sources,catalog);
 const mutations=[];
 for(const [edition,source] of Object.entries(sources)){
   const original=source.content;
   for(const [id,needle,replacement] of [
    ["ignore public subtype",'return f.art === "public-holiday" && feiertagQuelltyp(f) === "Public" &&','return f.art === "public-holiday" &&'],
    ["ignore partial-day scope",'return f.art === "public-holiday" && feiertagQuelltyp(f) === "Public" &&\n      (f.temporalScope || "FullDay") === "FullDay" &&','return f.art === "public-holiday" && feiertagQuelltyp(f) === "Public" &&'],
    ["ignore classifier in time export",'if (!istGanzerGesetzlicherFeiertag(wert) || !feiertagPasstZurRegion(wert, true)) continue;','if (!feiertagPasstZurRegion(wert, true)) continue;'],
    ["ignore region selection",'function feiertagGebietIstGewaehlt(f) {','function feiertagGebietIstGewaehlt(f) { return true;']
   ]){
    if(original.split(needle).length!==2)throw Error("Non-unique mutation target: "+id+" in "+edition);
    const changed={...source,content:original.replace(needle,replacement)};
    const test=audit({[edition]:changed},catalog);
    mutations.push({edition,id,detected:test.failed.length>0,failedCases:test.failed.map(x=>x.id)});
   }
 }
 return {...normal,mutations,mutationsDetected:mutations.filter(x=>x.detected).length};
}
module.exports = runWithMutations;
if (require.main === module) {
 const fs = require('node:fs'), path = require('node:path'), cp = require('node:child_process');
 const root=process.argv[2] || process.cwd();
 const ref=process.argv[3] || '48cb36626967053dc7a2274b953ad49edd143e73';
 const get=p=>({content:cp.execFileSync('git',['show',ref+':'+p],{cwd:root,encoding:'utf8',maxBuffer:32*1024*1024}),sha:cp.execFileSync('git',['rev-parse',ref+':'+p],{cwd:root,encoding:'utf8'}).trim()});
 const catalog=get('contracts/holiday-official-catalog.json');
 const out=runWithMutations({linux:get('magnolie-organizer/web/anwendung.js'),windows:get('magnolie-organizer-windows/app/web/anwendung.js')},JSON.parse(catalog.content));
 console.log(JSON.stringify({...out,catalogBlob:catalog.sha,ref},null,2));
 if(out.failed.length || out.mutationsDetected !== out.mutations.length)process.exitCode=1;
}
