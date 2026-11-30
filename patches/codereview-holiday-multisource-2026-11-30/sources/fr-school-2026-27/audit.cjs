// Node: node audit.cjs evidence.json FR-SchoolHolidays.json coverage-inventory.json
const fs=require("node:fs");
function audit(e, rows, inv) {
 const result=[];const check=(name,ok)=>result.push({name,ok:!!ok});
 const shift=(d,n)=>{const a=new Date(d+"T00:00:00Z");a.setUTCDate(a.getUTCDate()+n);return a.toISOString().slice(0,10)};
 const fr=inv.countries.find(x=>x.country==="FR");
 check("five unique scopes",e.scopes.length===5&&new Set(e.scopes.map(s=>s.code)).size===5);
 check("no approval",e.productApproval===false&&e.deleteAuthority===false);
 const summary=[];
 for(const s of e.scopes){
  check(s.code+" selectable",fr.selectableScopes.includes(s.code));
  const own=rows.filter(r=>r.type==="School"&&r.subdivisions?.some(x=>x.code===s.code));
  const relevant=own.filter(r=>r.endDate>="2026-09-03"&&r.startDate<="2027-07-03");
  const outcomes=s.pairs.map(([event,depart,resume])=>{
   const start=shift(depart,1),end=shift(resume,-1);
   check(s.code+" "+event+" valid full-day interval",start<=end&&depart<resume&&start>depart&&end<resume);
   const exact=own.filter(r=>r.startDate===start&&r.endDate===end);
   const overlap=own.filter(r=>r.startDate<=end&&r.endDate>=start);
   return {event,start,end,classification:exact.length?"exact":overlap.length?"different-boundary":"missing",provider:overlap.map(r=>({id:r.id,start:r.startDate,end:r.endDate}))};
  });
  const expected=s.code==="FR-RU"?["different-boundary","exact","exact","exact"]:s.pairs.map(()=> "missing");
  check(s.code+" classifications",JSON.stringify(outcomes.map(x=>x.classification))===JSON.stringify(expected));
  check(s.code+" current-school-year provider count",relevant.length===(s.code==="FR-RU"?4:0));
  check(s.code+" no exact summer departure",!own.some(r=>r.startDate===s.summerDeparture));
  summary.push({scope:s.code,providerRowsInWindow:relevant.length,outcomes,summerDeparture:s.summerDeparture,summerProvider:own.filter(r=>r.startDate>="2027-07-03"&&r.startDate<="2027-08-31").map(r=>({start:r.startDate,end:r.endDate})),conflicts:s.conflicts||[]});
 }
 check("Reunion 19 Dec is Saturday",new Date("2026-12-19T00:00:00Z").getUTCDay()===6);
 check("Guadeloupe source conflict",e.scopes.find(s=>s.code==="FR-GP")?.conflicts?.[0]?.nationalDeparture==="2027-03-26"&&e.scopes.find(s=>s.code==="FR-GP")?.conflicts?.[0]?.localDeparture==="2027-03-25");
 check("Guyane source conflict",e.scopes.find(s=>s.code==="FR-GY")?.conflicts?.[0]?.nationalResumption==="2027-02-22"&&e.scopes.find(s=>s.code==="FR-GY")?.conflicts?.[0]?.localResumption==="2027-02-18");
 return {checks:result,summary};
}
function negatives(e,rows,inv){
 const copy=x=>JSON.parse(JSON.stringify(x));const cases=[];
 const run=(name,edit)=>{const x=copy(e),r=copy(rows),i=copy(inv);edit(x,r,i);cases.push({name,detected:audit(x,r,i).checks.some(c=>!c.ok)})};
 run("global approval",(x)=>x.productApproval=true);
 run("deletion approval",(x)=>x.deleteAuthority=true);
 run("missing scope",(x)=>x.scopes.pop());
 run("incorrect selectable scope",(x,r,i)=>i.countries.find(c=>c.country==="FR").selectableScopes=i.countries.find(c=>c.country==="FR").selectableScopes.filter(s=>s!=="FR-CO"));
 run("Reunion date boundary changed",(x,r)=>r.find(v=>v.id==="fe0139e3-dcc2-4a80-b0aa-025acbb97122").endDate="2026-10-25");
 run("Reunion Christmas changed",(x,r)=>r.find(v=>v.id==="68539219-fa49-4ff7-bff1-8e6b42604404").endDate="2027-01-30");
 run("wrong holiday data kind",(x,r)=>r.find(v=>v.id==="68539219-fa49-4ff7-bff1-8e6b42604404").type="Public");
 run("source conflict suppressed",(x)=>delete x.scopes.find(s=>s.code==="FR-GY").conflicts);
 return cases;
}
const [e,r,i]=process.argv.slice(2).map(p=>JSON.parse(fs.readFileSync(p,"utf8")));const o=audit(e,r,i);o.negative=negatives(e,r,i);console.log(JSON.stringify(o,null,2));if(o.checks.some(c=>!c.ok)||o.negative.some(c=>!c.detected))process.exitCode=1;
