// #860: reference contract only; not a native product router or cache importer.
import fs from 'node:fs';
function profilesFor(registry,country,region) {
  const policies=registry.policies.filter(p=>p.country===country&&p.art==="school-holiday");
  if(policies.length!==1)return [];
  return policies[0].sources.map(id=>({id,...registry.sources[id]})).filter(p=>
    p.country===country&&p.art==="school-holiday"&&(region===""?!p.requiresRegion:p.regions.includes(region)));
}

function validKey(key) {
  return key&&typeof key.country==="string"&&/^[A-Z]{2}$/.test(key.country)&&typeof key.region==="string"&&(key.region===""||(key.region.startsWith(key.country+"-")&&/^[A-Z]{2}-[A-Z0-9-]{1,60}$/.test(key.region)))&&typeof key.scope==="string"&&/^[A-Za-z0-9._:-]{1,128}$/.test(key.scope);
}

function migrateLegacy(registry,old,country,region) {
  // Do not infer a school type from newly added sources, a year or a UI language.
  if(!old||old.ferien!==true||old.land!==country||old.region!==region||old.alleRegionen===true)return null;
  const legacy={PL:["pl-men-general","general-public-school"],CZ:["cz-msmt-general","general-school-calendar"]};
  const known=Object.prototype.hasOwnProperty.call(legacy,country)?legacy[country]:null;
  if(!known||!region)return null;
  const [id,scope]=known;
  // Explicit baseline identity, not current sole-candidate inference. A retired
  // profile may remain stored as unavailable; it cannot silently pick a new type.
  if(!profilesFor(registry,country,region).some(p=>p.id===id&&p.scope===scope))return null;
  return {country,region,scope};
}

function resolveScope(registry,key,country,region,year) {
  if(!validKey(key)||key.country!==country||key.region!==region)return {status:"selection-required",sources:[]};
  const profiles=profilesFor(registry,country,region).filter(p=>p.scope===key.scope);
  if(!profiles.length)return {status:"scope-unavailable",sources:[]};
  if(!Number.isInteger(year)||year<1900||year>2200)return {status:"invalid-year",sources:[]};
  const active=profiles.filter(p=>p.status==="verified");
  if(!active.length)return {status:"scope-unavailable",sources:[]};
  const eligible=active.filter(p=>p.years.includes(year));
  if(!eligible.length)return {status:"year-unavailable",sources:[]};
  return {status:"eligible",sources:eligible.map(p=>({id:p.id,revision:p.revision}))};
}

function acceptSchoolResponse(registry,request,current,response) {
  if(!request||!current||!response||!validKey(request.key)||!validKey(current.key)||!validKey(response.key))return false;
  const equal=(a,b)=>a.country===b.country&&a.region===b.region&&a.scope===b.scope;
  if(!equal(request.key,current.key)||!equal(request.key,response.key)||request.requestId!==response.requestId||typeof request.requestId!=="string"||!request.requestId||request.generation!==current.generation||!Number.isSafeInteger(request.generation)||request.generation<0||request.year!==response.year||current.ferien!==true)return false;
  const eligible=resolveScope(registry,request.key,request.key.country,request.key.region,request.year);
  return eligible.status==="eligible"&&eligible.sources.some(p=>p.id===response.sourceId&&p.revision===response.revision);
}

function cacheDisposition(row,selection) {
  // Display classification, never authority to delete. Existing local/manual
  // rows keep their existing behavior; no source is fabricated for legacy rows.
  if(row.origin!=="provider")return "retain-local";
  if(!validKey(row.key)||typeof row.sourceId!=="string"||!row.sourceId||typeof row.revision!=="string"||!row.revision)return "retain-unverified";
  if(row.revoked===true)return "retain-revoked-not-current";
  if(!validKey(selection)||row.key.country!==selection.country||row.key.region!==selection.region||row.key.scope!==selection.scope)return "retain-other-scope";
  return "retain-selected-check-current-evidence";
}

function run(registry) {
  const logs=[];let n=0;
  function eq(label,actual,expected){if(JSON.stringify(actual)!==JSON.stringify(expected))throw new Error(label+": "+JSON.stringify(actual)+" != "+JSON.stringify(expected));logs.push("PASS "+label);n++;}
  const pl={country:"PL",region:"PL-DS",scope:"general-public-school"},cz={country:"CZ",region:"CZ-PR-1-5",scope:"general-school-calendar"},de={country:"DE",region:"DE-SN",scope:"general-public-school"};
  const old={land:"PL",region:"PL-DS",ferien:true};
  eq("PL existing exact legacy opt-in",migrateLegacy(registry,old,"PL","PL-DS"),pl);
  eq("CZ existing exact legacy opt-in",migrateLegacy(registry,{land:"CZ",region:"CZ-PR-1-5",ferien:true},"CZ","CZ-PR-1-5"),cz);
  eq("no opt-in",migrateLegacy(registry,{...old,ferien:false},"PL","PL-DS"),null);
  eq("no all-region migration",migrateLegacy(registry,{...old,alleRegionen:true},"PL","PL-DS"),null);
  eq("region switch",migrateLegacy(registry,old,"PL","PL-MZ"),null);
  eq("country switch",migrateLegacy(registry,old,"CZ","CZ-PR-1-5"),null);
  eq("no migration for new source",migrateLegacy(registry,{land:"DE",region:"DE-SN",ferien:true},"DE","DE-SN"),null);
  eq("PL 2026 available",resolveScope(registry,pl,"PL","PL-DS",2026).status,"eligible");
  eq("PL 2027 available same scope",resolveScope(registry,pl,"PL","PL-DS",2027).status,"eligible");
  eq("PL 2029 unavailable",resolveScope(registry,pl,"PL","PL-DS",2029).status,"year-unavailable");
  eq("CZ district available",resolveScope(registry,cz,"CZ","CZ-PR-1-5",2027).status,"eligible");
  eq("country-only query cannot inherit district",resolveScope(registry,cz,"CZ","",2027).status,"selection-required");
  eq("different district not inferred",resolveScope(registry,cz,"CZ","CZ-PR-6-10",2027).status,"selection-required");
  eq("invalid stored country-region",resolveScope(registry,{...pl,region:"CZ-PR-1-5"},"PL","CZ-PR-1-5",2027).status,"selection-required");
  eq("invalid year",resolveScope(registry,pl,"PL","PL-DS","2027").status,"invalid-year");
  const changed=JSON.parse(JSON.stringify(registry));
  changed.sources["pl-vocational-test"]={...changed.sources["pl-men-general"],scope:"vocational-school",years:[2029],revision:"test-vocational"};
  changed.policies.find(p=>p.country==="PL"&&p.art==="school-holiday").sources.unshift("pl-vocational-test");
  eq("new first-priority scope cannot change legacy migration",migrateLegacy(changed,old,"PL","PL-DS"),pl);
  eq("new exclusive scope not selected at year boundary",resolveScope(changed,pl,"PL","PL-DS",2029).status,"year-unavailable");
  eq("explicit vocational selection",resolveScope(changed,{...pl,scope:"vocational-school"},"PL","PL-DS",2029).sources,[{id:"pl-vocational-test",revision:"test-vocational"}]);
  changed.sources["pl-men-general"].status="blocked";
  eq("blocked existing scope does not switch",resolveScope(changed,pl,"PL","PL-DS",2029).status,"scope-unavailable");
  eq("blocked scope identity retained during migration",migrateLegacy(changed,old,"PL","PL-DS"),pl);
  changed.sources["pl-general-test"]={...changed.sources["pl-men-general"],status:"verified",years:[2029],revision:"test-general"};
  changed.policies.find(p=>p.country==="PL"&&p.art==="school-holiday").sources.push("pl-general-test");
  eq("independently verified same-scope alternative",resolveScope(changed,pl,"PL","PL-DS",2029).sources,[{id:"pl-general-test",revision:"test-general"}]);
  eq("not automatically selected new German scope",resolveScope(registry,de,"DE","DE-SN",2027).status,"scope-unavailable");
  const revision=registry.sources["pl-men-general"].revision, request={key:pl,year:2027,requestId:"q1",generation:7},current={key:pl,ferien:true,generation:7},reply={key:pl,year:2027,requestId:"q1",sourceId:"pl-men-general",revision};
  eq("valid correlated selected response",acceptSchoolResponse(registry,request,current,reply),true);
  eq("changed scope while fetching",acceptSchoolResponse(registry,request,{...current,key:{...pl,scope:"vocational-school"}},reply),false);
  eq("changed then restored selection",acceptSchoolResponse(registry,request,{...current,generation:9},reply),false);
  eq("opt out while fetching",acceptSchoolResponse(registry,request,{...current,ferien:false},reply),false);
  eq("wrong request id",acceptSchoolResponse(registry,request,current,{...reply,requestId:"q2"}),false);
  eq("wrong response year",acceptSchoolResponse(registry,request,current,{...reply,year:2028}),false);
  eq("wrong source revision",acceptSchoolResponse(registry,request,current,{...reply,revision:"old"}),false);
  eq("wrong response scope",acceptSchoolResponse(registry,request,current,{...reply,key:{...pl,scope:"vocational-school"}}),false);
  eq("revoked source while fetching",acceptSchoolResponse(changed,request,current,reply),false);
  eq("unknown source",acceptSchoolResponse(registry,request,current,{...reply,sourceId:"unknown"}),false);
  eq("no request id",acceptSchoolResponse(registry,{...request,requestId:""},current,{...reply,requestId:""}),false);
  eq("manual rows preserved",cacheDisposition({origin:"manual"},pl),"retain-local");
  eq("source-less provider row remains unverified",cacheDisposition({origin:"provider"},pl),"retain-unverified");
  const row={origin:"provider",key:pl,sourceId:"pl-men-general",revision};
  eq("selected provider row not deletion authority",cacheDisposition(row,pl),"retain-selected-check-current-evidence");
  eq("other school scope preserved",cacheDisposition(row,{...pl,scope:"vocational-school"}),"retain-other-scope");
  eq("other region preserved",cacheDisposition(row,{...pl,region:"PL-MZ"}),"retain-other-scope");
  eq("revoked provider row never current",cacheDisposition({...row,revoked:true},pl),"retain-revoked-not-current");
  return logs.concat("TOTAL "+n+"/"+n+" reference assertions");
}

const registry=JSON.parse(fs.readFileSync(process.argv[2] || new URL('../../contracts/holiday-source-routing.json',import.meta.url),'utf8'));
console.log(run(registry).join('\n'));
