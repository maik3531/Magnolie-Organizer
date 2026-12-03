// Node usage: node audit.cjs /path/to/checkout/contracts/holiday-official-catalog.json
'use strict';
const fs=require('node:fs');
const {source}=JSON.parse(fs.readFileSync(require('node:path').join(__dirname,'results.json'),'utf8'));
function audit(dk, source) {
 const result={regions:{},errors:[],missing:[],checks:0};
 const check=(ok,message)=>{result.checks++;if(!ok)result.errors.push(message)};
 for(const [region,s] of Object.entries(source)){
  const rows=dk.entries.filter(e=>e.regions.includes(region));
  const intervals=rows.filter(e=>e.providerType==='School');
  let matches=0;
  check(dk.regions.includes(region),region+' selectable');
  for(const [von,bis,kind] of s.facts){
   check(von<=bis,region+' ordered '+von);
   const found=intervals.filter(e=>e.von===von&&e.bis===bis);
   check(found.length<=1,region+' no duplicate '+von);
   if(found.length===1){matches++;const e=found[0];check(e.country==='DK'&&e.art==='school-holiday'&&e.temporalScope==='FullDay'&&!e.nationwide&&e.regions.length===1,region+' exact school scope '+von);}
   else result.missing.push({region,von,bis,kind,intersects2026to2028:von<='2028-12-31'&&bis>='2026-01-01'});
  }
  for(const e of intervals)check(s.facts.some(([v,b])=>v===e.von&&b===e.bis),region+' no unsupported interval '+e.von);
  for(const day of s.markers||[])check(rows.some(e=>e.von===day&&e.bis===day&&e.providerType==='BackToSchool')&&!intervals.some(e=>e.von<=day&&e.bis>=day),region+' school restart not vacation '+day);
  for(const day of s.openEnd||[])check(!intervals.some(e=>e.von===day),region+' no invented end '+day);
  for(const day of s.gradeSpecific||[])check(!intervals.some(e=>e.von===day),region+' no general holiday from grade-specific last day '+day);
  check(!Object.hasOwn(dk.schoolCoverage,region),region+' no calendar-year coverage assertion');
  result.regions[region]={publishedCompleteIntervals:s.facts.length,exactMatches:matches,catalogIntervals:intervals.length};
 }
 return result;
}
function run(dk,source) {
 const result=audit(dk,source);
 const mutations=[];
 for(const [name,mutate] of [
 ["wrong-end",d=>d.entries.find(e=>e.regions.includes("DK-VEJLE")&&e.von==="2026-06-27").bis="2026-08-09"],
 ["duplicate",d=>d.entries.push(JSON.parse(JSON.stringify(d.entries.find(e=>e.regions.includes("DK-ROSKILDE")&&e.providerType==="School"))))],
 ["wrong-type",d=>d.entries.find(e=>e.regions.includes("DK-ROSKILDE")&&e.providerType==="BackToSchool").providerType="School"],
 ["wrong-scope",d=>d.entries.find(e=>e.regions.includes("DK-KALUNDBORG")&&e.providerType==="School").nationwide=true],
 ["false-complete",d=>d.schoolCoverage["DK-KALUNDBORG"]=[2026]],
 ["invented-end",d=>d.entries.push({...d.entries.find(e=>e.regions.includes("DK-VEJLE")&&e.providerType==="School"),von:"2028-06-24",bis:"2028-08-09"})]]){
  const copy=JSON.parse(JSON.stringify(dk));mutate(copy);const a=audit(copy,source);mutations.push({name,detected:a.errors.length>0,errors:a.errors});
 }
 const copy=JSON.parse(JSON.stringify(dk));
 const candidate=result.missing.filter(m=>m.intersects2026to2028).map(m=>({country:'DK',von:m.von,bis:m.bis,kind:m.kind,art:'school-holiday',providerType:'School',temporalScope:'FullDay',nationwide:false,regions:[m.region],sourceIds:['dk-kalundborg-school'],dateBasis:'published-inclusive'}));
 copy.entries.push(...candidate);
 const after=audit(copy,source);
 const candidateChecks={eightInWindow:candidate.length===8,allInWindowNowPresent:after.missing.every(m=>!m.intersects2026to2028),noNewErrors:after.errors.length===0,unchangedExisting:JSON.stringify(copy.entries.slice(0,dk.entries.length))===JSON.stringify(dk.entries),unchangedCoverage:JSON.stringify(copy.schoolCoverage)===JSON.stringify(dk.schoolCoverage),fiveBeyondWindow:after.missing.length===5};
 if(result.errors.length||mutations.some(m=>!m.detected)||Object.values(candidateChecks).some(v=>!v))throw Error('Audit or candidate failed');
 return {result,mutations,candidate,candidateChecks,afterCandidate:after};
}
const dk=JSON.parse(fs.readFileSync(process.argv[2],'utf8')).countries.DK;
console.log(JSON.stringify(run(dk,source),null,2));
