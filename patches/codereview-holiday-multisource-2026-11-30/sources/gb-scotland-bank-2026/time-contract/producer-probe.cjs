"use strict";
function audit(sources, catalog, historicalCatalog) {
  const special=catalog.countries.GB.entries.find(x=>x.von==="2026-06-15"&&x.name==="World Cup bank holiday");
  const historic=historicalCatalog.countries.GB.entries.find(x=>x.von==="2026-06-15"&&x.name==="World Cup bank holiday");
  if(!special||!historic) throw Error("missing pinned rows");
  const results=[], diagnostic=[];
  for(const [edition,f] of Object.entries(sources)){
    const s=f.content;
    const names=["feiertagRegionen","feiertagQuelltyp","feiertagGebietIstGewaehlt","istGanzerGesetzlicherFeiertag","istEchterFerientag","feiertagLand","feiertagPasstZurAuswahl","kalenderGebietGiltIn","feiertagPasstZurRegion","zeitKalenderProjektion","zeitPruefen","personalSyncKanonisch","personalSyncUtf8"];
    const extract=n=>{const k="  function "+n+"(",a=s.indexOf(k),b=s.indexOf("\n  }",a);if(a<0||b<0||s.indexOf(k,a+1)>=0)throw Error(n);return s.slice(a,b+4)};
    const a0=s.indexOf("  const LAENDER = ["),b0=s.indexOf("\n  ];",a0);
    const routing=s.split("\n").find(l=>l.startsWith("  const holidaySourceRouting = "));
    const make=new Function("DATEN","msgid","_","pgettext",s.slice(a0,b0+5)+"\n"+routing+"\n"+names.map(extract).join("\n")+"\nreturn zeitKalenderProjektion;");
    const data={einstellungen:{ort:{land:"GB",region:"",alleRegionen:false,feiertage:true,ferien:true}},feiertage:[special,{...special,name:"synthetic national",regions:[],nationwide:true},{...special,name:"synthetic school",art:"school-holiday",providerType:"School"},{...special,name:"synthetic half",temporalScope:"HalfDay"}]};
    const p=make(data,x=>x,x=>x,(_ctx,x)=>x);
    for(const [label,land,region,all,on,expected] of [["country","GB","",false,true,["synthetic national"]],["all","GB","",true,true,["World Cup bank holiday","synthetic national"]],["scotland","GB","GB-SCT",false,true,["World Cup bank holiday","synthetic national"]],["edinburgh","GB","GB-SCT-EDINBURGH",false,true,["World Cup bank holiday","synthetic national"]],["england","GB","GB-ENG",false,true,["synthetic national"]],["foreign","DE","DE-SN",false,true,[]],["off","GB","GB-SCT",false,false,[]]]){
      Object.assign(data.einstellungen.ort,{land,region,alleRegionen:all,feiertage:on});const full=p(),month=p("2026-06");
      const actual=full.holidays.map(x=>x.name);
      if(JSON.stringify(actual)!==JSON.stringify(expected)||JSON.stringify(full)!==JSON.stringify(month))throw Error(label+JSON.stringify(full));
      results.push({edition,label,projection:full,expected});
    }
    data.feiertage=[historic];
    Object.assign(data.einstellungen.ort,{land:"GB",region:"GB-SCT-EDINBURGH",alleRegionen:false,feiertage:true});
    const child=p().holidays;
    data.einstellungen.ort.region="GB-SCT";
    const parent=p().holidays;
    diagnostic.push({edition,sourceRegions:historic.regions,child,parent,meaning:"Historical parent-only row injected into current projection; not a reproduced import or persistence path."});
  }
  return {sources:Object.fromEntries(Object.entries(sources).map(([k,v])=>[k,v.sha])),results,diagnostic};
}
module.exports=audit;
if(require.main===module){
  const cp=require("node:child_process");
  const root=process.argv[2]||process.cwd();
  const ref=process.argv[3]||"63d89cf928b5dd50ce599a80188da180b07c050d";
  const get=(p,r=ref)=>({content:cp.execFileSync("git",["show",r+":"+p],{cwd:root,encoding:"utf8",maxBuffer:32*1024*1024}),sha:cp.execFileSync("git",["rev-parse",r+":"+p],{cwd:root,encoding:"utf8"}).trim()});
  const cat=get("contracts/holiday-official-catalog.json"),old=get("contracts/holiday-official-catalog.json","853c6f61d6d39b321ebf061f4d9df6b358556d52");
  console.log(JSON.stringify({...audit({linux:get("magnolie-organizer/web/anwendung.js"),windows:get("magnolie-organizer-windows/app/web/anwendung.js")},JSON.parse(cat.content),JSON.parse(old.content)),ref,catalogBlob:cat.sha,historicalCatalogBlob:old.sha},null,2));
}
