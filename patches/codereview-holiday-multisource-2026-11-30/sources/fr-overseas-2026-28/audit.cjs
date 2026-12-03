// Re-run with node audit.cjs /path/to/checkout-of-853c6f61d6d39b321ebf061f4d9df6b358556d52
const fs=require('node:fs');const path=require('node:path');const crypto=require('node:crypto');
function audit(data,subs,inv,e){
 const checks=[];const ck=(name,ok)=>checks.push({name,ok:!!ok});const eq=(a,b)=>JSON.stringify([...a].sort())===JSON.stringify([...b].sort());
 const keys=Object.keys(e.law);const fr=inv.countries.find(x=>x.country==="FR");
 ck("law/decree exact area set",eq(keys,Object.keys(e.decree)));ck("seven distinct areas",keys.length===7);
 for(const k of keys){ck("law/decree date "+k,e.law[k]===e.decree[k]);ck("metadata exact code and ISO "+k,subs.filter(x=>x.code===k&&x.isoCode===e.iso[k]).length===1);ck("inventory selectable "+k,fr?.selectableScopes.includes(k))}
 const rows=data.filter(x=>x.name?.some(n=>n.language==="FR"&&/abolition.*esclavage/i.test(n.text)));
 const ids=rows.map(x=>x.id);ck("18 provider rows",rows.length===18);ck("unique source identifiers",ids.every(x=>typeof x==="string"&&x.length>0)&&new Set(ids).size===ids.length);
 const scopeFacts=[];
 for(const y of e.years){
  const yr=rows.filter(x=>x.startDate?.startsWith(y+"-"));
  const dates=[...new Set(Object.values(e.law))].map(d=>y+"-"+d);
  ck(y+" exact six dates",eq(yr.map(x=>x.startDate),dates));
  for(const d of dates){
   const rr=yr.filter(x=>x.startDate===d);const expected=keys.filter(k=>y+"-"+e.law[k]===d);
   ck(d+" exactly one source row",rr.length===1);
   const r=rr[0];ck(d+" exact scope",eq(r?.subdivisions?.map(s=>s.code)||[],expected));ck(d+" full-day regional public",r?.endDate===d&&r?.type==="Public"&&r?.temporalScope==="FullDay"&&r?.regionalScope==="Regional"&&r?.nationwide===false);
   if(r)scopeFacts.push({date:d,id:r.id,scopes:r.subdivisions?.map(s=>s.code)});
  }
  for(const k of keys){const relevant=yr.filter(x=>x.subdivisions?.some(s=>s.code===k));ck(y+" "+k+" single exact date",relevant.length===1&&relevant[0].startDate===y+"-"+e.law[k])}
  for(const k of e.nonScope)ck(y+" no extension "+k,!yr.some(x=>x.subdivisions?.some(s=>s.code===k)));
 }
 ck("no expanded rights or coverage",Object.values(e.status).every(x=>x===false));
 ck("Mayotte extra agreements retained as unknown",e.mayotteAdditional.includes("No dates")&&e.mayotteAdditional.includes("collective agreements"));
 return {passed:checks.filter(x=>x.ok).length,total:checks.length,checks,scopeFacts};
}
function run(data,subs,inv,e){
 const base=audit(data,subs,inv,e);const negative=[];
 const mutations=[
 ["missing row",d=>d.splice(d.findIndex(x=>x.id==="584b0723-23b0-49e8-ab38-415f685348cc"),1)],
 ["wrong date",d=>{d.find(x=>x.id==="584b0723-23b0-49e8-ab38-415f685348cc").startDate="2026-04-28"}],
 ["nationwide",d=>{d.find(x=>x.id==="584b0723-23b0-49e8-ab38-415f685348cc").nationwide=true}],
 ["wrong type",d=>{d.find(x=>x.id==="584b0723-23b0-49e8-ab38-415f685348cc").type="School"}],
 ["part-day",d=>{d.find(x=>x.id==="584b0723-23b0-49e8-ab38-415f685348cc").temporalScope="PartDay"}],
 ["missing shared region",d=>{d.find(x=>x.id==="bf91d47d-680e-4469-99ab-bd9b157671da").subdivisions.pop()}],
 ["foreign region",d=>{d.find(x=>x.id==="584b0723-23b0-49e8-ab38-415f685348cc").subdivisions.push({code:"FR-SP"})}],
 ["duplicate row",d=>{d.push(JSON.parse(JSON.stringify(d.find(x=>x.id==="584b0723-23b0-49e8-ab38-415f685348cc"))))}],
 ["extended interval",d=>{d.find(x=>x.id==="584b0723-23b0-49e8-ab38-415f685348cc").endDate="2026-04-28"}]
 ];
 for(const [name,mutate] of mutations){const d=JSON.parse(JSON.stringify(data));mutate(d);const result=audit(d,subs,inv,e);negative.push({name,detected:result.passed<result.total,failed:result.checks.filter(x=>!x.ok).map(x=>x.name)})}
 const s=JSON.parse(JSON.stringify(subs));s.find(x=>x.code==="FR-GP").isoCode="FR-972";const a=audit(data,s,inv,e);negative.push({name:"wrong ISO",detected:a.passed<a.total,failed:a.checks.filter(x=>!x.ok).map(x=>x.name)});
 const i=JSON.parse(JSON.stringify(inv));i.countries.find(x=>x.country==="FR").selectableScopes=i.countries.find(x=>x.country==="FR").selectableScopes.filter(x=>x!=="FR-GP");const b=audit(data,subs,i,e);negative.push({name:"missing UI scope",detected:b.passed<b.total,failed:b.checks.filter(x=>!x.ok).map(x=>x.name)});
 const p=JSON.parse(JSON.stringify(e));p.status.deleteAuthority=true;const c=audit(data,subs,inv,p);negative.push({name:"invented delete authority",detected:c.passed<c.total,failed:c.checks.filter(x=>!x.ok).map(x=>x.name)});
 return {runtime:"V8 function execution",base,negative,negativePassed:negative.filter(x=>x.detected).length};
}
const e=JSON.parse(fs.readFileSync(path.join(__dirname,'evidence.json'),'utf8'));
const input=e.paths.map((p,i)=>{const b=fs.readFileSync(path.join(process.argv[2]||'.',p));const hash=crypto.createHash('sha1').update('blob '+b.length+'\0').update(b).digest('hex');if(hash!==e.pins[i])throw new Error('Input blob mismatch: '+p);return JSON.parse(b)});const result=run(...input,e);result.runtime='Node.js';console.log(JSON.stringify(result,null,2));if(result.base.passed!==result.base.total||result.negativePassed!==result.negative.length)process.exitCode=1;
