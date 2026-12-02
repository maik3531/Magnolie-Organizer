#!/usr/bin/env node
// #860: run against a checkout with the regional cumulative patch applied.
// node probe.cjs /path/to/checkout [before|after]
const fs=require('node:fs'), path=require('node:path');
const root=process.argv[2], mode=process.argv[3]||'after';
const paths=["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"];
const fixtures=["contracts/fixtures/holiday-provider-regions-2026-11-30/PT-LI-LI-SchoolHolidays-2026.json","contracts/fixtures/holiday-provider-regions-2026-11-30/PT-PO-PO-SchoolHolidays-2026.json"].map(p=>JSON.parse(fs.readFileSync(path.join(root,p),'utf8')));
function run(source, fixtures) {
  const lines=source.split("\n");
  const names=["feiertagRegionen","feiertagRegionsformGueltig","feiertagMetadaten","feiertagQuelltyp","feiertagGebietIstGewaehlt","istGanzerGesetzlicherFeiertag","istEchterFerientag","feiertagLand","feiertagPasstZurAuswahl","kalenderGebietGiltIn","hatSchulferiengruppen","schulferienOhneRegion","normalisiereFeiertagsAbrufNachweis","enumWert","wendeFeiertageDatenAn"];
  const body=names.map(n=>{let i=lines.findIndex(x=>x.startsWith("  function "+n+"(")),j=lines.indexOf("  }",i+1);if(i<0||j<0)throw Error("missing "+n);return lines.slice(i,j+1).join("\n")}).join("\n");
  const ptLine=lines.find(x=>x.startsWith('    { code: "PT", name: msgid("Portugal")'));
  if(!ptLine)throw Error("missing PT registry");
  const pt=new Function("msgid","return ("+ptLine.trim().replace(/,$/,"")+")")(s=>s);
  if(pt.official||!pt.regionen.some(x=>x[0]==="PT-LI-LI")||!pt.regionen.some(x=>x[0]==="PT-PO-PO"))throw Error("unexpected registry");
  let tests=[];
  function check(name,pass,detail){tests.push({name,passed:!!pass,detail})}
  function school(r){return {von:r.startDate,bis:r.endDate,name:r.name[0].text,art:"school-holiday",country:"PT",nationwide:r.nationwide,regions:[],region:"",regionName:"",providerType:r.type,temporalScope:r.temporalScope,comment:r.comment?.[0]?.text||""}}
  function publicRow(country,day){return {von:day,bis:day,name:"Public",art:"public-holiday",country,nationwide:true,regions:[],region:"",regionName:"",providerType:"Public",temporalScope:"FullDay"}}
  function row(country,region,id,art="school-holiday",start="2026-08-15",end=start){return {id,von:start,bis:end,name:"Local "+id,art,country,nationwide:false,regions:[region],region,regionName:region,providerType:art==="school-holiday"?"School":"Public",temporalScope:"FullDay"}}
  const scope=(country,region,art)=>({country,region,art,von:"2026-01-01",bis:"2026-12-31"});
  function exec(country,region,rows,old,coverage,ferien=true){
    const DATEN={feiertage:JSON.parse(JSON.stringify(old)),einstellungen:{ort:{land:country,region,alleRegionen:false,ferien,feiertage:true,jahre:[]}}};
    const LAENDER=[pt,{code:"DE",regionen:[["DE-SN","Sachsen"]],ferienArt:"regional"}];
    let counter=0;const env={DATEN,LAENDER,gueltigesISO:s=>typeof s==="string"&&/^\d{4}-\d{2}-\d{2}$/.test(s)&&new Date(s+"T00:00:00Z").toISOString().slice(0,10)===s,uid:()=>`new-${++counter}`,S:s=>String(s??""),_:s=>s,letzteSchulferienAbrufe:new WeakMap(),ortStandAktualisieren:()=>{}};
    const fn=new Function(...Object.keys(env),body+"\nreturn wendeFeiertageDatenAn;");
    const ret=fn(...Object.values(env))({jahre:[2026],feiertage:rows,abrufbereiche:coverage},{land:country,region,alleRegionen:false,ferien,jahre:[2026]});
    return {ret,rows:DATEN.feiertage,proof:DATEN.einstellungen.ort.abrufNachweis};
  }
  for(let i=0;i<2;i++){
    const region=["PT-LI-LI","PT-PO-PO"][i], other=["PT-PO-PO","PT-LI-LI"][i], rows=fixtures[i].map(school).concat(publicRow("PT","2026-01-01"));
    const old=[row("PT",region,"local-school"),row("PT",other,"other-school"),row("PT",region,"old-public","public-holiday"),row("DE","DE-SN","foreign-school")];
    const coverage=[scope("PT",region,"school-holiday"),scope("PT",region,"public-holiday")];
    const a=exec("PT",region,rows,old,coverage),ids=a.rows.map(r=>r.id);
    check(region+" preserves locally scoped school cache",ids.includes("local-school"),{ids});
    check(region+" marks school year incomplete",a.proof?.offeneJahre?.includes(2026),a.proof);
    check(region+" leaves other region and country untouched",ids.includes("other-school")&&ids.includes("foreign-school"),{ids});
    check(region+" positive captured dates still merge",a.ret===8&&a.rows.filter(r=>r.art==="school-holiday"&&r.nationwide===true).length===7,{imported:a.ret});
    check(region+" independent public replacement retained",!ids.includes("old-public")&&a.proof?.offeneFeiertagsJahre?.length===0,a.proof);
    const again=exec("PT",region,rows,a.rows,coverage);
    check(region+" replay does not grow duplicate rows",again.rows.length===a.rows.length,{before:a.rows.length,after:again.rows.length});
    const noClaim=exec("PT",region,rows,old,coverage.slice(1));
    check(region+" absent school claim preserves existing cache",noClaim.rows.some(r=>r.id==="local-school")&&noClaim.proof?.offeneJahre?.includes(2026),noClaim.proof);
  }
  const deRows=[row("DE","DE-SN","jan","school-holiday","2026-01-01","2026-01-05"),row("DE","DE-SN","dec","school-holiday","2026-12-20","2026-12-31"),publicRow("DE","2026-01-01")];
  const de=exec("DE","DE-SN",deRows,[row("DE","DE-SN","old-de")],[scope("DE","DE-SN","school-holiday"),scope("DE","DE-SN","public-holiday")]);
  check("DE control keeps existing valid replacement contract",!de.rows.some(r=>r.id==="old-de")&&de.proof?.offeneJahre?.length===0,de.proof);
  const off=exec("PT","PT-LI-LI",[publicRow("PT","2026-01-01")],[row("PT","PT-LI-LI","opt-out-old")],[scope("PT","PT-LI-LI","public-holiday")],false);
  check("PT school opt-out preserves cache without marking requested",off.rows.some(r=>r.id==="opt-out-old")&&off.proof?.offeneJahre?.length===0,off.proof);
  return tests;
}
const reports=paths.map(p=>({path:p,tests:run(fs.readFileSync(path.join(root,p),'utf8'),fixtures)}));
console.log(JSON.stringify(reports,null,2));
process.exitCode=reports.some(r=>r.tests.filter(t=>!t.passed).length!==(mode==='before'?4:0))?1:0;
