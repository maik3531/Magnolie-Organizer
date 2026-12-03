// #860 source-data comparison; node audit.cjs /path/to/checkout
const fs=require('node:fs');const path=require('node:path');
function audit(dk,facts){
 let checks=0;const eq=(a,b,m)=>{checks++;if(JSON.stringify(a)!==JSON.stringify(b))throw Error(m+" "+JSON.stringify([a,b]));};const sorted=x=>x.map(y=>JSON.stringify(y)).sort();const results={};
 for(const [region,ref] of Object.entries(facts.reference)){
  const rows=dk.entries.filter(e=>e.regions.includes(region));
  eq(dk.regions.includes(region),true,region);
  eq(sorted(rows.filter(e=>e.providerType==="School"&&e.temporalScope==="FullDay").map(e=>[e.von,e.bis])),sorted(ref.full),region+" full dates");
  eq(sorted(rows.filter(e=>["BackToSchool","EndOfLessons"].includes(e.providerType)).map(e=>[e.von,e.providerType])),sorted(ref.markers),region+" markers");
  for(const [a,b] of ref.full){const matches=rows.filter(e=>e.von===a&&e.bis===b&&e.providerType==="School"&&e.temporalScope==="FullDay");eq(matches.length,1,region+" exact interval");eq(matches[0].nationwide,false,region+" not national");eq(matches[0].art,"school-holiday",region+" type");}
  for(const day of ref.unknown)eq(rows.some(e=>e.providerType==="School"&&e.von===day),false,"unknown endpoint");
  eq(Object.hasOwn(dk.schoolCoverage,region),false,"no coverage grant");
  results[region]={full:ref.full.length,markers:ref.markers.length,derived:ref.derived?.length||0};
 }
 eq(dk.regions.includes(facts.region),false,"new region absent");eq(dk.entries.some(e=>e.regions.includes(facts.region)),false,"new region has no rows");
 eq(facts.periods.length,19,"Esbjerg intervals");eq(new Set(facts.periods.map(x=>x[0]+"/"+x[1])).size,19,"duplicate");
 for(const [a,b] of facts.periods){eq(a<=b,true,"valid order");eq(a<= "2028-12-31"&&b>="2026-01-01",true,"window");eq(a!==facts.partial[0],true,"partial not full");eq(a!==facts.unknownSummerStart,true,"unknown not full");}
 eq(dk.allowAllRegions,false,"exclusive scopes");eq(dk.schoolCoverage,{},"school coverage");
 return {checks,results,newRegion:facts.region,fullCandidate:facts.periods.length,partialCandidate:1,unknownSummerStart:facts.unknownSummerStart};
}
const facts=JSON.parse(fs.readFileSync(path.join(__dirname,'facts.json'),'utf8'));
const dk=JSON.parse(fs.readFileSync(path.join(process.argv[2],'contracts/holiday-official-catalog.json'),'utf8')).countries.DK;
console.log(JSON.stringify(audit(dk,facts),null,2));
