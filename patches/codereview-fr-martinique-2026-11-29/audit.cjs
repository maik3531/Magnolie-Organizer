// Run: node audit.cjs original.csv patched.csv
const fs=require('node:fs');
function audit(base,candidate,expected,oldId){
 const out=[];const check=(name,ok)=>out.push({name,ok:!!ok});
 const rows=s=>s.trimEnd().split("\n").slice(1).map(l=>l.split(";"));
 const a=rows(base),b=rows(candidate),by=new Map(b.map(r=>[r[0],r]));
 check("BOM and header",base.split("\n")[0]===candidate.split("\n")[0]);check("trailing LF",candidate.endsWith("\n"));check("count + 8",b.length===a.length+8);check("unique IDs",by.size===b.length);
 for(const r of a){let want=r.slice();if(r[0]===oldId){want[2]="2026-04-03";want[3]="2026-04-19"}check("existing identity "+r[0],JSON.stringify(by.get(r[0]))===JSON.stringify(want))}
 for(const row of expected){let r=row.split(";"),v=by.get(r[0]);check("exact new row "+r[0],JSON.stringify(v)===JSON.stringify(r));check("valid UUID "+r[0],/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/.test(r[0]));check("new ID not in base "+r[0],!a.some(x=>x[0]===r[0]));}
 for(const r of b){check("scope/schema "+r[0],r.length===8&&r[1]==="FR"&&r[5]==="Regional"&&r[7]==="MQ"&&r[6].startsWith("FR ")&&r[6].includes(",DE ")&&r[6].includes(",EN ")&&((r[4]==="School"&&r[3]>=r[2])||(r[4]==="EndOfLessons"&&!r[3])))}
 const intervals=[["2026-04-03","2026-04-19"],["2026-05-15","2026-05-16"],...expected.map(x=>x.split(";")).filter(x=>x[4]==="School").map(x=>[x[2],x[3]])];
 let days=0, mismatches=[];for(let t=Date.UTC(2026,2,25);t<=Date.UTC(2027,6,4);t+=86400000){const d=new Date(t).toISOString().slice(0,10);const want=intervals.filter(x=>x[0]<=d&&d<=x[1]).length;const got=b.filter(x=>x[4]==="School"&&x[7]==="MQ"&&x[2]<=d&&d<=x[3]).length;days++;if(got!==want)mismatches.push({d,want,got});}
 check("all "+days+" date boundaries and school-day gaps",mismatches.length===0);
 check("end marker not holiday",b.some(x=>x[4]==="EndOfLessons"&&x[2]==="2027-07-03"&&!x[3])&&!b.some(x=>x[4]==="School"&&x[2]<="2027-07-03"&&x[3]>="2027-07-03"));
 return {passed:out.filter(x=>x.ok).length,total:out.length,failed:out.filter(x=>!x.ok).map(x=>x.name),days,mismatches};
}
const expected=[
  "05a26fe1-688d-49a4-91bb-9f450a429a90;FR;2026-07-05;2026-08-31;School;Regional;FR Vacances d'été,DE Sommerferien,EN Summer Holidays;MQ",
  "c8874d33-9229-4277-b657-19890fea8355;FR;2026-10-21;2026-11-02;School;Regional;FR Vacances de la Toussaint,DE Allerheiligenferien,EN All Saints Holidays;MQ",
  "773875df-5917-4edc-8e29-d35306899bf3;FR;2026-12-20;2027-01-03;School;Regional;FR Vacances de Noël,DE Weihnachtsferien,EN Christmas Holidays;MQ",
  "c753e72d-1d4c-4b78-95f9-71b7e0bdced1;FR;2027-02-07;2027-02-21;School;Regional;FR Vacances de Carnaval,DE Karnevalsferien,EN Carnival holidays;MQ",
  "c435f77f-a6c7-449c-90f0-c9f7c212e6a6;FR;2027-03-25;2027-03-31;School;Regional;FR Fêtes pascales,DE Osterfestferien,EN Easter festivities holidays;MQ",
  "63a7bb14-62c7-4b01-bc75-07a3656e8b2c;FR;2027-04-21;2027-05-02;School;Regional;FR Vacances de Pâques,DE Osterferien,EN Easter holidays;MQ",
  "6a51b369-ce12-4fdc-a405-46bcf96ae875;FR;2027-05-07;2027-05-08;School;Regional;FR Pas de cours,DE Unterrichtsfrei,EN No lessons;MQ",
  "ebea950c-137a-4f88-91ac-b626466254a2;FR;2027-07-03;;EndOfLessons;Regional;FR Fin des cours,DE Unterrichtsende,EN End of lessons;MQ"
];
const result=audit(fs.readFileSync(process.argv[2],'utf8'),fs.readFileSync(process.argv[3],'utf8'),expected,"9c0b1813-6eb9-4dd1-b513-50968c8f52d1");
console.log(JSON.stringify(result,null,2));
if(result.failed.length)process.exitCode=1;
