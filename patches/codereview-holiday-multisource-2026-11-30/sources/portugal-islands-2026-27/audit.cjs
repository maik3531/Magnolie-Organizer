// Usage: node audit.cjs provider.json coverage-inventory.json source-facts.json
function audit(rows,inventory,facts){
 const pt=inventory.countries.find(c=>c.country==="PT");
 const checks=[];
 const check=(name,ok,detail)=>checks.push({name,ok:Boolean(ok),detail});
 check("provider snapshot count",rows.length===18,rows.length);
 check("all provider rows declare national scope",rows.every(r=>r.nationwide===true&&r.regionalScope==="National"&&!(r.subdivisions||[]).length),rows.filter(r=>r.nationwide===true).length);
 for(const scope of ["PT-MA","PT-MA-FU","PT-AC","PT-AC-PV","PT-LI"])check("selectable "+scope,pt.selectableScopes.includes(scope),scope);
 for(const f of facts.periods){
  const candidates=rows.filter(r=>r.startDate.slice(0,4)===f.start.slice(0,4)&&r.name?.some(n=>n.language==="EN"&&n.text===f.kind));
  const exact=candidates.filter(r=>r.startDate===f.start&&r.endDate===f.end);
  let actual=candidates.length===0?"missing":candidates.length!==1?"ambiguous":exact.length===1?"equal":"different";
  if(f.kind==="semester interruption"){const dates=rows.filter(r=>r.startDate===f.start&&r.endDate===f.end);if(dates.length)actual="equal";}
  check(f.scope+" "+f.kind,actual===f.expected,{expected:f.expected,actual,authorityPeriod:[f.start,f.end],providerPeriods:candidates.map(r=>({id:r.id,dates:[r.startDate,r.endDate]}))});
 }
 check("term end difference is not a summer interval",facts.termEnds.madeiraGrades5to8and10!==facts.termEnds.mainlandGrades5to8and10,facts.termEnds);
 return {checks,passed:checks.filter(c=>c.ok).length,total:checks.length};
}
if (require.main === module) { const fs = require("node:fs"); const [rows,inventory,facts]=process.argv.slice(2).map(p=>JSON.parse(fs.readFileSync(p,"utf8"))); const result=audit(rows,inventory,facts); console.log(JSON.stringify(result,null,2)); process.exitCode=result.passed===result.total?0:1; }
module.exports=audit;
