// #860 controlled CSV audit; not an API or product test.
const fs=require('node:fs'),path=require('node:path');
function day(s,delta){let d=new Date(s+"T00:00:00Z");d.setUTCDate(d.getUTCDate()+delta);return d.toISOString().slice(0,10)}
function row(spec){let [id,last,resume,fr,de,en,type]=spec;return [id,"FR",type==="School"?day(last,1):last,resume?day(resume,-1):"",type,"Regional",`FR ${fr},DE ${de},EN ${en}`,"CO"].join(";")}
function audit(base,candidate,sub,specs){
 const rows=s=>s.replace(/^\uFEFF/,"").trimEnd().split(/\r?\n/).slice(1).map(x=>x.split(";"));
 const old=rows(base), current=rows(candidate);
 const checks={};const test=(name,ok)=>{checks[name]=!!ok};
 test("exact old bytes preserved",candidate.startsWith(base));
 test("exactly seven new rows",current.length===old.length+specs.length);
 test("header and final newline preserved",candidate.split("\n")[0]===base.split("\n")[0]&&candidate.endsWith("\n"));
 test("provider CO identity",rows(sub).some(r=>r[0]==="FR"&&r[1]==="FR-CO"&&r[3]==="CO"));
 const ids=current.map(r=>r[0]);test("unique local IDs",ids.length===new Set(ids).size);
 test("no new non-CO row",current.slice(old.length).every(r=>r.length===8&&r[1]==="FR"&&r[5]==="Regional"&&r[7]==="CO"));
 const target=current.filter(r=>r[2]>="2026-07-05");
 const hit=(date)=>target.filter(r=>r[4]==="School"&&r[2]<=date&&date<=(r[3]||r[2]));
 for(const spec of specs){
  const [id,last,resume,fr,de,en,type]=spec;const found=current.filter(r=>r[0]===id);
  test(id+" exact row",found.length===1&&found[0].join(";")===row(spec));
  test(id+" correct type/scope",found.length===1&&found[0][4]===type&&found[0][7]==="CO");
  if(type==="School"){
   test(id+" last school day excluded",!hit(last).some(r=>r[0]===id));
   test(id+" first full day included",hit(day(last,1)).some(r=>r[0]===id));
   test(id+" last full day included",hit(day(resume,-1)).some(r=>r[0]===id));
   test(id+" resume excluded",!hit(resume).some(r=>r[0]===id));
  }else{test(id+" no invented end",found.length===1&&found[0][3]==="")}
 }
 test("Christmas crosses calendar year",hit("2026-12-31").length===1&&hit("2027-01-01").length===1);
 test("September return excluded",hit("2026-09-03").length===0);
 test("no unknown summer interval 2027",!target.some(r=>r[4]==="School"&&r[2]>="2027-07-03"));
 test("all new school intervals nonoverlapping",target.filter(r=>r[4]==="School").every((r,i,a)=>a.every((s,j)=>i===j||s[3]<r[2]||r[3]<s[2])));
 return {passed:Object.values(checks).filter(Boolean).length,total:Object.keys(checks).length,failed:Object.keys(checks).filter(k=>!checks[k])};
}
const specs=[
  [
    "d73d6af7-f884-4b9f-9b19-ae8659156a3f",
    "2026-07-04",
    "2026-09-03",
    "Vacances d'été",
    "Sommerferien",
    "Summer Holidays",
    "School"
  ],
  [
    "cb809f72-b4e1-4b73-9843-d4bc4715f99d",
    "2026-10-17",
    "2026-11-02",
    "Vacances de la Toussaint",
    "Allerheiligenferien",
    "All Saints Holidays",
    "School"
  ],
  [
    "ca4ba8d6-9d83-4bae-b717-d092fe4a1067",
    "2026-12-19",
    "2027-01-04",
    "Vacances de Noël",
    "Weihnachtsferien",
    "Christmas Holidays",
    "School"
  ],
  [
    "8e9daf64-719c-4d13-8662-853792fe5aae",
    "2027-02-13",
    "2027-03-01",
    "Vacances d'hiver",
    "Winterferien",
    "Winter Holidays",
    "School"
  ],
  [
    "db886fed-1157-4550-973a-f9b0191377ab",
    "2027-04-10",
    "2027-04-26",
    "Vacances de printemps",
    "Frühjahrsferien",
    "Spring Holidays",
    "School"
  ],
  [
    "e33a0282-aa96-4bb9-bc88-55bc2452297f",
    "2027-05-05",
    "2027-05-10",
    "Pont de l'Ascension",
    "Brückentage zu Christi Himmelfahrt",
    "Ascension Bridge",
    "School"
  ],
  [
    "a589cdd9-294d-4428-8da5-6f3e09732ef2",
    "2027-07-03",
    "",
    "Fin des cours",
    "Unterrichtsende",
    "End of lessons",
    "EndOfLessons"
  ]
];
const root=process.argv[2],patched=process.argv[3];
if(!root||!patched)throw Error('usage: node audit.cjs provider-checkout patched-corsica.csv');
const base=fs.readFileSync(path.join(root,'src/fr/holidays/holidays.school.co.csv'),'utf8');
const sub=fs.readFileSync(path.join(root,'src/fr/subdivisions.csv'),'utf8');
const before=audit(base,base,sub,specs),after=audit(base,fs.readFileSync(patched,'utf8'),sub,specs);
console.log(JSON.stringify({before,after},null,2));if(after.passed!==after.total)process.exitCode=1;
