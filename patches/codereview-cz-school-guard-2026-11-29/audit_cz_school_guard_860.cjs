#!/usr/bin/env node
// Refs #860. Controlled product-function host, not native GUI or live API.
const fs=require("node:fs");
function audit(source) {
  function fn(n){const i=source.indexOf("  function "+n+"("),e=source.indexOf("\n  }\n",i);if(i<0||e<0)throw Error(n);return source.slice(i,e+5)}
  function decl(n){const i=source.indexOf("  const "+n+" = ");const e=n==="LAENDER"?source.indexOf("\n  ];",i)+4:source.indexOf(";",i);if(i<0||e<=i)throw Error(n);return source.slice(i,e+1)}
  const names=["feiertagRegionen","feiertagLand","feiertagPasstZurAuswahl","feiertagPasstZurRegion","feiertagsAuswahlPasst","ortStandText","wendeFeiertageDatenAn","hatSchulferiengruppen","schulferienOhneRegion","feiertagsAbrufDaten","gueltigesISO","ausISO","isoVon","enumWert","feiertagVerzeichnis","feiertageAm","ferienTagesweiseZusammenfassen","kalenderVergleichstext","ferienRegionsAliase","istFolgeAusRegionsAliasen","ferienArtAusTitel","ferienSchluessel","istRegionsOderJahresZusatz","feiertagNameAusTitel","feiertagVergleichsname","feiertagSchluessel","istSynchronisierteFerien","ferienAusTermin","istSynchronisierterFeiertag","feiertagAusTermin","titelJahrPasst","hatKalenderKategorie"];
  const harness=new Function("DATEN",`
    const msgid=x=>x, _=x=>x, S=x=>x==null?"":String(x), pad2=x=>String(x).padStart(2,"0");
    const uebersetzt=(s,v)=>s.replace(/%\\(([^)]+)\\)s/g,(_,k)=>String(v[k]));
    const uebersetztMehrzahl=(a,b,n)=>uebersetzt(n===1?a:b,{count:n});
    const letzteSchulferienAbrufe=new WeakMap(); let feiertageLaufen=false,feiertageAnfrage=null,seq=0;
    const uid=()=> "fixture-"+(++seq), ortStandAktualisieren=()=>{};
    let _ftVerzeichnis=null,_ftQuelle=null,_ferienRegionsAliase=null,_ferienRegionsAliasTeile=null;
    const vergleicheText=(a,b)=>String(a).localeCompare(String(b)), terminVerzeichnis=()=>new Map();
    const vergangenAusgeblendet=()=>false, istWiederkehrend=()=>false;
    ${["LAENDER","FERIEN_ARTEN","DE_FEIERTAG_NAMEN"].map(decl).join("\n")}
    ${names.map(fn).join("\n")}
    return {feiertagPasstZurAuswahl,wendeFeiertageDatenAn,ortStandText,feiertagsAbrufDaten,feiertageAm,LAENDER,letzteSchulferienAbrufe};`);
  const mk=(country,art,von,bis,nationwide,regions=[],name="Fixture",id=name)=>({id,art,country,von,bis,name,nationwide,regions,region:"",regionName:""});
  const row1=mk("CZ","school-holiday","2027-02-22","2027-02-28",false,["CZ-PR"],"Frühjahrsferien","Prague-A");
  const row2=mk("CZ","school-holiday","2027-03-01","2027-03-07",false,["CZ-PR"],"Frühjahrsferien","Prague-B");
  const summer=mk("CZ","school-holiday","2027-07-01","2027-08-31",true,[],"Sommerferien");
  const pub=mk("CZ","public-holiday","2027-01-01","2027-01-01",true,[],"New Year");
  const old=mk("CZ","school-holiday","2027-02-15","2027-02-21",false,["CZ-PR"],"Historical spring cache");
  const foreign=mk("PL","school-holiday","2030-02-01","2030-02-07",false,["PL-SL"],"Other country");
  const oldPub=mk("CZ","public-holiday","2027-01-02","2027-01-02",true,[],"Old public");
  const legacy=mk("","school-holiday","2027-04-01","2027-04-02",false,[],"Unqualified legacy");
  const oldSummer=mk("CZ","school-holiday","2027-07-02","2027-08-30",true,[],"Historical nationwide");
  const christmas=mk("CZ","school-holiday","2027-12-23","2028-01-02",true,[],"Weihnachtsferien");
  function book(land="CZ",region="",ferien=true,entries=[]){return {einstellungen:{ort:{land,region,ferien,alleRegionen:false,feiertage:true,regionName:"",jahre:[2040]}},feiertage:JSON.parse(JSON.stringify(entries))}}
  function apply(b,h,years,entries,scopes){return h.wendeFeiertageDatenAn({jahre:years,feiertage:entries,abrufbereiche:scopes},{...b.einstellungen.ort,daten:b,jahre:years})}
  const scope=(country,art,year,region="")=>({country,art,region,von:year+"-01-01",bis:year+"-12-31"});
  const warning=(h,years)=>h.ortStandText().includes("School holiday coverage could not be confirmed for "+years+".");
  let checks=[];function check(name,actual,expected){checks.push({name,pass:JSON.stringify(actual)===JSON.stringify(expected),actual:actual===undefined?null:actual,expected:expected===undefined?null:expected})}
  let b=book(),h=harness(b),v=x=>h.feiertagPasstZurAuswahl(x);
  check("Prague A hidden without a district",v(row1),false);check("Prague B hidden without a district",v(row2),false);
  check("nationwide summer visible",v(summer),true);check("national public holiday visible",v(pub),true);
  check("foreign school holiday hidden",v(foreign),false);check("unqualified legacy display unchanged",v(legacy),true);
  check("unknown coverage on country-tagged legacy row hidden",v({...row1,regions:[],nationwide:undefined}),false);
  check("regional public holiday unchanged",v({...row1,art:"public-holiday"}),true);
  check("country inferred from Czech region",v({...row1,country:""}),false);
  b.einstellungen.ort.region="CZ-PR";check("future explicit district unaffected by guard",v(row1),true);b.einstellungen.ort.region="";
  check("no new Czech region selectable",h.LAENDER.find(x=>x.code==="CZ").regionen.length,0);
  check("national request unchanged",h.feiertagsAbrufDaten(b.einstellungen.ort,h.LAENDER.find(x=>x.code==="CZ"),[2027]),{land:"CZ",region:"",regionen:[],regionErforderlich:false,jahre:[2027],ferien:true});
  b=book("CZ","",true,[old,foreign,oldPub,oldSummer]);h=harness(b);
  let scopes=[scope("CZ","public-holiday",2027),scope("CZ","school-holiday",2027)];
  check("positive response imported",apply(b,h,[2027],[row1,row2,summer,pub],scopes),4);
  const has=x=>b.feiertage.some(y=>y.id===x.id);
  check("old district row preserved exactly",b.feiertage.find(x=>x.id===old.id),old);
  check("other country row preserved exactly",b.feiertage.find(x=>x.id===foreign.id),foreign);
  check("old nationwide school row preserved without confirmed coverage",has(oldSummer),true);
  check("public scope still replaces old public row",has(oldPub),false);
  check("unconfirmed year reported",h.letzteSchulferienAbrufe.get(b)?.offeneJahre,[2027]);
  check("status reports unconfirmed coverage",warning(h,"2027"),true);
  check("no regional spring shown after import",b.feiertage.filter(x=>x.art==="school-holiday"&&x.nationwide!==true&&x.country==="CZ"&&h.feiertagPasstZurAuswahl(x)).length,0);
  check("fresh nationwide summer shown",b.feiertage.some(x=>x.name==="Sommerferien"&&h.feiertagPasstZurAuswahl(x)),true);
  check("calendar day Prague A start",h.feiertageAm("2027-02-22",true).length,0);
  check("calendar day Prague A inclusive end",h.feiertageAm("2027-02-28",true).length,0);
  check("calendar day Prague B start",h.feiertageAm("2027-03-01",true).length,0);
  check("calendar day Prague B inclusive end",h.feiertageAm("2027-03-07",true).length,0);
  check("calendar day public holiday",h.feiertageAm("2027-01-01",true).some(x=>x.art==="public-holiday"),true);
  check("calendar day summer start",h.feiertageAm("2027-07-01",true).some(x=>x.art==="school-holiday"),true);
  check("calendar day summer end inclusive",h.feiertageAm("2027-08-31",true).some(x=>x.art==="school-holiday"),true);
  check("calendar day after summer",h.feiertageAm("2027-09-01",true).length,0);
  const schoolRows=()=>JSON.stringify(b.feiertage.filter(x=>x.art==="school-holiday"));
  const prior=schoolRows(), priorCount=b.feiertage.length;
  apply(b,h,[2027],[row1,row2,summer,pub],scopes);
  check("repeat response no school row or ID churn",schoolRows(),prior);
  check("repeat response no growth",b.feiertage.length,priorCount);
  let t=book("CZ","",true,[old]);let th=harness(t);
  apply(t,th,[2027,2028],[pub],[scope("CZ","public-holiday",2027)]);
  check("partial response reports both requested years",th.letzteSchulferienAbrufe.get(t)?.offeneJahre,[2027,2028]);
  check("partial response retains old district row",t.feiertage.some(x=>x.id===old.id),true);
  t=book("CZ","",true,[christmas,foreign]);th=harness(t);
  check("reopen offline derives Czech cache years including year boundary",warning(th,"2027, 2028"),true);
  check("reopen offline excludes foreign and global metadata years",!th.ortStandText().includes("2030")&&!th.ortStandText().includes("2040"),true);
  check("reopen nationwide holiday spans New Year",th.feiertageAm("2028-01-01",true).some(x=>x.name==="Weihnachtsferien"),true);
  t.einstellungen.ort.land="PL";check("country change drops Czech warning",!th.ortStandText().includes("2027, 2028"),true);
  t=book("CZ","",true,[row1]);th=harness(t);
  const syn=new Map([["2027-02-22",[{id:"explicit",sync:true,datum:"2027-02-22",titel:"Frühjahrsferien"}]]]);
  check("explicitly synchronized school calendar not hidden",th.feiertageAm("2027-02-22",true,syn).some(x=>x.synchronisiert===true),true);
  t=book("CZ","",false,[old]);th=harness(t);apply(t,th,[2027],[pub],scopes);
  check("school opt out retains cache",t.feiertage.some(x=>x.id===old.id),true);
  check("school opt out no gap warning",th.letzteSchulferienAbrufe.has(t),false);
  check("school opt out no displayed coverage warning",!th.ortStandText().includes("School holiday coverage"),true);
  for(const land of ["DE","AT","CH","FR","BE","NL","PL","IT","ES","LU","LI"]){
    const c=book(land,"",true);const ch=harness(c);
    check(land+" unaffected national view",ch.feiertagPasstZurAuswahl(mk(land,"school-holiday","2027-02-01","2027-02-07",false,[land+"-X"])),true);
  }
  return {passed:checks.filter(x=>x.pass).length,failed:checks.filter(x=>!x.pass).length,checks};
}
const paths=process.argv.slice(2); if(!paths.length) throw Error("Pass at least one anwendung.js");
let failed=0;for(const path of paths){const result=audit(fs.readFileSync(path,"utf8"));console.log(JSON.stringify({path,...result},null,2));failed+=result.failed;}process.exitCode=failed?1:0;
