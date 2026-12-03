// Refs #860 — source-scope audit, not a product test or source activation.
// 2026-12-04; base 05d9ab8aed0afdf88a53c1cf9e7568501e88efb3; catalog blob 8cc2b34395bd5b57cbb66de9bf695a01008a7007; facts blob 24fc1b374c3f8d7ca71b245de830589507e45013.
// Official municipal plan: https://skoler.esbjerg.dk/praktisk-information/feriekalender
// School governance statute, annex 3, p.21 (effective 2025-08-01, page visually inspected):
// https://skoler.esbjerg.dk/Files/Filer/Folkeskole/Praktisk%20information/Styrelsesvedt%C3%A6gt%20pr%201.%20august%202025%20vedtaget%20i%20B%26S%20udvalget%20og%20byr%C3%A5det%20-%20PDF.pdf
// Separate municipal institution (not same scope): https://csv.esbjerg.dk/center-for-specialundervisning/ferieplan
// Upper-secondary counterexample: https://www.esbjerggymnasium.dk/ferieplan
// Independent-school counterexample: https://www.esbjergrealskole.dk/om-skolen/praktisk/ferieplan/
// Unverified aggregator: https://skoleklar.nu/ferieplan/esbjerg/ (2027/28 dates conflict).
// Easter consistency check: https://www.bankingsupervision.europa.eu/services/contacts/working-hours/html/index.en.html (Easter Monday, not Danish public calendar).
// The municipal statute corroborates timing rules only, not the exact Christmas or summer end dates.
// The CSV calendar also has additional course dates; not a replacement for the municipal public schools.
// No full alternate authority or raw source capture obtained; previous HTTP 403 route not repeated.
// Run in checkout: node patches/dk-esbjerg-860-20261203/source-crosscheck.cjs .
// Actual V8 result: {"assertions":88,"statutoryRuleIntervals":13,"otherMunicipalInstitutionMatches":7,"upperSecondaryDifferences":3,"otherSourceDifferences":4,"remainingUnconfirmedSummerEnd":"2028-06-24","negativeMutationsRejected":5}
function audit(facts,dk){
 const day=86400000,t=s=>Date.parse(s+"T00:00:00Z"),date=n=>new Date(n).toISOString().slice(0,10),dow=s=>new Date(t(s)).getUTCDay(),add=(s,n)=>date(t(s)+n*day),week=s=>{let d=new Date(t(s));d.setUTCDate(d.getUTCDate()+4-(d.getUTCDay()||7));return Math.ceil(((d-Date.UTC(d.getUTCFullYear(),0,1))/day+1)/7)};
 let n=0;const eq=(a,b,m)=>{n++;if(JSON.stringify(a)!==JSON.stringify(b))throw Error(m+": "+JSON.stringify([a,b]))};
 const easter={"2026":"2026-04-05","2027":"2027-03-28","2028":"2028-04-16"}; // dates independently supported by ecclesiastical/EU calendar; only rule consistency, no new public coverage
 const find=(kind,year)=>facts.periods.find(p=>p[2]===kind&&p[0].startsWith(year));
 const contains=(p,d)=>p[0]<=d&&d<=p[1];
 eq(facts.periods.length,19,"period count");eq(new Set(facts.periods.map(p=>p[0]+"/"+p[1])).size,19,"duplicate");
 let rules=0;for(const p of facts.periods){const [a,b,kind]=p,y=a.slice(0,4);eq(t(a)<=t(b),true,"order");if(kind==="summer"){eq(dow(a),6,"summer Saturday");eq(Number(a.slice(-2))>=24&&a.slice(5,7)==="06",true,"last June Saturday");eq((t(b)-t(a))/day+1>=42,true,"six weeks");rules++}
 else if(kind==="autumn"||kind==="winter"){const w=kind==="autumn"?42:7;eq(week(add(a,2)),w,"ISO school week");eq(dow(a),6,"Saturday");eq(dow(b),0,"Sunday");eq((t(b)-t(a))/day,8,"nine days");rules++}
 else if(kind==="easter"){const sun=easter[y];for(const off of [-6,-5,-4])eq(contains(p,add(sun,off)),true,"three days before Maundy Thursday");eq(b,add(sun,1),"Easter Monday");rules++}
 else if(kind==="ascension"){const th=add(easter[y],39);eq(a,th,"Ascension Thursday");eq(contains(p,add(th,1)),true,"following Friday");rules++}}
 eq(facts.partial,["2026-06-05","12:00"],"constitution noon");eq(facts.periods.some(p=>contains(p,"2026-06-05")),false,"not full day");
 eq(facts.unknownSummerStart,"2028-06-24","unknown summer starts");eq(dow(facts.unknownSummerStart),6,"unknown starts Saturday");eq(facts.periods.some(p=>p[0]===facts.unknownSummerStart),false,"unknown end not invented");
 const csv=[["2026-06-27","2026-08-12","summer"],["2026-10-10","2026-10-18","autumn"],["2026-12-23","2027-01-03","christmas"],["2027-02-13","2027-02-21","winter"],["2027-03-20","2027-03-29","easter"],["2027-05-06","2027-05-09","ascension"],["2027-05-15","2027-05-17","pentecost"]];
 for(const p of csv)eq(facts.periods.some(q=>JSON.stringify(q.slice(0,3))===JSON.stringify(p)),true,"CSV comparison (summer end derived from first lesson)");
 const gym=[["2026-06-27","2026-08-10","summer"],["2027-06-26","2027-08-08","summer"],["2027-12-23","2028-01-02","christmas"]];
 for(const p of gym)eq(facts.periods.some(q=>JSON.stringify(q.slice(0,3))===JSON.stringify(p)),false,"reject upper-secondary scope");
 const secondary=[["2026-12-21","2027-01-03","christmas"],["2027-06-28","2027-08-06","summer"],["2027-12-22","2028-01-02","christmas"],["2028-06-26","2028-08-04","summer"]];
 for(const p of secondary)eq(facts.periods.some(q=>JSON.stringify(q.slice(0,3))===JSON.stringify(p)),false,"reject nonauthoritative dates");
 eq(dk.entries.filter(e=>e.nationwide&&e.von==="2026-06-05").map(e=>[e.providerType,e.temporalScope]),[["Bank","FullDay"]],"existing national June5 is bank only");
 eq(dk.regions.includes(facts.region),false,"municipality absent");eq(dk.entries.some(e=>e.regions.includes(facts.region)),false,"no released rows");eq(dk.schoolCoverage,{},"no school deletion authority");
 return {assertions:n,statutoryRuleIntervals:rules,otherMunicipalInstitutionMatches:csv.length,upperSecondaryDifferences:gym.length,otherSourceDifferences:secondary.length,remainingUnconfirmedSummerEnd:facts.unknownSummerStart};
}
function run(facts,dk){const results=audit(facts,dk);let rejected=0;for(const mutate of [f=>{f.periods.find(p=>p[2]==="summer")[0]="2026-06-26"},f=>{f.periods.find(p=>p[2]==="winter").splice(0,2,"2026-02-14","2026-02-22")},f=>{f.partial[1]="13:00"},f=>{f.periods[18]=["2028-06-24","2028-08-04","summer","2027-2028"]},f=>{f.periods.find(p=>p[0]==="2026-12-23")[0]="2026-12-21"}]){const clone=JSON.parse(JSON.stringify(facts));mutate(clone);try{audit(clone,dk)}catch(e){rejected++;continue}throw Error("Mutation escaped");}return {...results,negativeMutationsRejected:rejected}}
const fs=require("node:fs"),path=require("node:path"),cp=require("node:child_process");
const root=process.argv[2]||".";const catalog=path.join(root,"contracts/holiday-official-catalog.json");
if(cp.execFileSync("git",["hash-object",catalog],{encoding:"utf8"}).trim()!=="8cc2b34395bd5b57cbb66de9bf695a01008a7007")throw Error("catalog blob changed");
const facts=JSON.parse(fs.readFileSync(path.join(__dirname,"facts.json"),"utf8"));
const dk=JSON.parse(fs.readFileSync(catalog,"utf8")).countries.DK;
console.log(JSON.stringify(run(facts,dk),null,2));
