// CSV source checks only; node audit.cjs ORIGINAL.csv PATCHED.csv
const fs=require('node:fs');
function audit(original,candidate){
 const split=s=>s.trimEnd().split("\n");
 const old=split(original), all=split(candidate), data=all.slice(1).map(l=>l.split(";")), added=all.slice(old.length).map(l=>l.split(";"));
 const checks=[];function ok(name,pass){checks.push({name,pass:!!pass})}
 const expected=[
 ["2026-07-05","2026-08-31","School","GP,BL,MF"],["2026-10-18","2026-11-02","School","GP,BL,MF"],["2026-12-20","2027-01-03","School","GP,BL,MF"],["2027-02-07","2027-02-21","School","GP,BL,MF"],["2027-03-04","","School","GP,MF"],["2027-03-26","2027-04-11","School","GP,BL,MF"],["2027-05-07","","School","GP,BL,MF"],["2027-07-03","","EndOfLessons","GP,BL,MF"]];
 const date=s=>new Date(s+"T00:00:00Z").toISOString().slice(0,10);
 const shift=(s,n)=>new Date(Date.parse(s+"T00:00:00Z")+n*86400000).toISOString().slice(0,10);
 const valid=s=>{try{return /^\d{4}-\d{2}-\d{2}$/.test(s)&&date(s)===s}catch{return false}};
 const visible=(d,region)=>added.filter(r=>r[4]==="School"&&r[7]?.split(",").includes(region)&&r[2]<=d&&d<=(r[3]||r[2]));
 ok("Originalpräfix bytegleich",candidate.startsWith(original));
 ok("Header/BOM unverändert",all[0]===old[0]);
 ok("Zeilenanzahl",added.length===8);
 ok("Keine lokale UUID-Dopplung",new Set(data.map(r=>r[0])).size===data.length);
 ok("Neue UUIDs gültig",added.length===8&&added.every(r=>/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(r[0])));
 ok("CSV-Feldzahl",data.every(r=>r.length===8));
 ok("Neue Zeilen ausschließlich FR/Regional",added.length===8&&added.every(r=>r[1]==="FR"&&r[5]==="Regional"));
 ok("Datumswerte gültig",added.length===8&&added.every(r=>valid(r[2])&&(!r[3]||valid(r[3])&&r[3]>=r[2])));
 ok("Drei vorhandene Übersetzungssprachen",added.length===8&&added.every(r=>/^FR .+,DE .+,EN .+$/.test(r[6])));
 for(const [s,e,t,scope] of expected){
  ok("Exakter amtlicher Eintrag "+s,added.filter(r=>r[2]===s&&r[3]===e&&r[4]===t&&r[7]===scope).length===1);
  for(const region of ["GP","BL","MF","CO"]){
   const wanted=t==="School"&&scope.split(",").includes(region)?1:0;
   ok("Start "+s+" "+region,visible(s,region).length===wanted);
   ok("Ende "+(e||s)+" "+region,visible(e||s,region).length===wanted);
   ok("Vorgrenze "+s+" "+region,visible(shift(s,-1),region).length===0);
   ok("Nachgrenze "+(e||s)+" "+region,visible(shift(e||s,1),region).length===0);
  }
 }
 ok("Keine neue öffentliche Feiertagszeile",added.every(r=>["School","EndOfLessons"].includes(r[4])));
 ok("Keine unbestätigten Sommerferien 2027",added.filter(r=>r[2]>="2027-07-03").length===1&&added.some(r=>r[2]==="2027-07-03"&&r[3]===""&&r[4]==="EndOfLessons"));
 return {passed:checks.filter(x=>x.pass).length,total:checks.length,failed:checks.filter(x=>!x.pass).map(x=>x.name)};
}
const before=fs.readFileSync(process.argv[2],'utf8'), after=fs.readFileSync(process.argv[3],'utf8');
const result=audit(before,after); console.log(JSON.stringify(result,null,2)); if(result.failed.length)process.exitCode=1;
