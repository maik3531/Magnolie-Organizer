// #860 source comparison only; run: node audit.cjs <provider-json> <subdivisions-json> <coverage-inventory-json>
const fs=require('node:fs');
const evidence=JSON.parse(fs.readFileSync(require('node:path').join(__dirname,'evidence.json'),'utf8'));
function audit(rows,regions,inventory,e){
 const checks=[];const add=(name,ok)=>checks.push({name,ok:!!ok});const same=(a,b)=>JSON.stringify([...a].sort())===JSON.stringify([...b].sort());
 const codes=e.departments, expectedCodes=["FR-GE-BR","FR-GE-HR","FR-GE-MO"];add("exact department code set",same(codes,expectedCodes));
 const ge=regions.find(x=>x.code==="FR-GE");add("Grand Est real parent",!!ge);
 for(let i=0;i<codes.length;i++)add("department ISO "+codes[i],ge?.children?.find(x=>x.code===codes[i])?.isoCode===e.departmentIso[i]);
 const fr=inventory.countries.find(x=>x.country==="FR");add("school-zone-only selection does not encode three departments",!!fr&&codes.every(x=>!fr.selectableScopes.includes(x))&&fr.selectableScopes.includes("FR-ZB"));
 add("locality unavailable in existing provider metadata",!!fr&&codes.every(x=>!(ge?.children?.find(y=>y.code===x)?.children?.length)));
 const findings=[];
 for(const y of e.years){
  const date=d=>`${y.year}-${d}`, national=y.national.map(date), gf=date(y.goodFriday), xmas=date(y.secondChristmas);
  add(y.year+" official feed exact date set",same(y.feed.map(date),[...national,gf,xmas])&&new Set(y.feed).size===13);
  const target=rows.filter(x=>x.startDate.startsWith(String(y.year))&&(x.nationwide===true||x.subdivisions?.some(s=>codes.includes(s.code))));
  add(y.year+" relevant provider dates exact",same(target.map(x=>x.startDate),y.feed.map(date)));
  for(const d of national){const rs=target.filter(x=>x.startDate===d);add(d+" nationwide full-day",rs.length===1&&rs[0].nationwide===true&&rs[0].type==="Public"&&rs[0].temporalScope==="FullDay"&&rs[0].endDate===d);}
  for(const [d,kind] of [[gf,"municipality-qualified"],[xmas,"three-departments-only"]]){
   const rs=target.filter(x=>x.startDate===d), row=rs[0];add(d+" provider scope exact as recorded",rs.length===1&&row.nationwide===false&&row.type==="Public"&&row.temporalScope==="FullDay"&&row.endDate===d&&same((row.subdivisions||[]).map(s=>s.code),expectedCodes));
   findings.push({date:d,providerScope:row?.subdivisions?.map(s=>s.code)||[],requiredScope:kind,scopeStatus:kind==="municipality-qualified"?"unresolved-municipality-qualification":"department-date-scope-matches",productApproved:false});
  }
 }
 add("municipality qualification not invented",e.policy.goodFriday==="municipality-qualified"&&e.policy.goodFridayMunicipalitiesVerified.length===0);
 add("Christmas not expanded to all Grand Est",e.policy.secondChristmas==="three-departments-only");
 add("no automatic entitlement, product approval or deletion",e.policy.individualWorkEntitlement==="not-inferred"&&e.policy.productApproval===false&&e.policy.deleteAuthority===false);
 return {checks,passed:checks.filter(x=>x.ok).length,total:checks.length,findings};
}
const args=process.argv.slice(2).map(p=>JSON.parse(fs.readFileSync(p,'utf8')));
if(args.length!==3)throw new Error('Expected three exact input files; see evidence.json');
const clone=x=>JSON.parse(JSON.stringify(x));
const mutations=[["missing nationwide row",(rs,gs,is,ev)=>rs.splice(rs.findIndex(x=>x.startDate==="2026-05-01"),1)],
["wrong Easter date",(rs,gs,is,ev)=>rs.find(x=>x.startDate==="2027-03-29").startDate="2027-03-30"],
["Good Friday nationwide",(rs,gs,is,ev)=>rs.find(x=>x.startDate==="2026-04-03").nationwide=true],
["Christmas scope expanded",(rs,gs,is,ev)=>rs.find(x=>x.startDate==="2027-12-26").subdivisions.push({code:"FR-GE-AB"})],
["department ISO wrong",(rs,gs,is,ev)=>gs.find(x=>x.code==="FR-GE").children.find(x=>x.code==="FR-GE-BR").isoCode="FR-10"],
["missing official date",(rs,gs,is,ev)=>ev.years[0].feed.pop()],
["municipality invented",(rs,gs,is,ev)=>ev.policy.goodFridayMunicipalitiesVerified.push("unverified")],
["automatic deletion enabled",(rs,gs,is,ev)=>ev.policy.deleteAuthority=true],
["Christmas expanded to Grand Est",(rs,gs,is,ev)=>ev.policy.secondChristmas="all-grand-est"],
["school zone conflated with department",(rs,gs,is,ev)=>is.countries.find(x=>x.country==="FR").selectableScopes.push("FR-GE-BR")]];
const base=audit(...args,evidence);
const negatives=mutations.map(([name,mutate])=>{const a=[...args,evidence].map(clone);mutate(...a);const x=audit(...a);return {name,detected:x.passed<x.total,failed:x.checks.filter(c=>!c.ok).map(c=>c.name)};});
console.log(JSON.stringify({base,negatives},null,2));
if(base.passed!==base.total||negatives.some(x=>!x.detected))process.exitCode=1;
