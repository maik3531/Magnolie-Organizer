// Run: node audit.cjs ORIGINAL.csv PATCHED.csv
const fs=require("node:fs");
function audit(original,candidate,fixtures,corrections,additions){
 const parse=s=>s.trimEnd().split("\n").slice(1).map(l=>l.split(";")), old=parse(original), rows=parse(candidate);
 const checks=[];const check=(name,ok)=>checks.push({name,ok:!!ok});
 check("header",candidate.split("\n")[0]===original.split("\n")[0]);check("row-count",rows.length===old.length+additions.length);
 check("unique ids",new Set(rows.map(r=>r[0])).size===rows.length);
 for(const r of rows){check("schema "+r[0],r.length===8&&/^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/.test(r[0])&&r[1]==="FR"&&r[5]==="Regional"&&r[7]==="GY"&&r[6].includes("FR ")&&r[6].includes("DE ")&&r[6].includes("EN ")&&["School","EndOfLessons"].includes(r[4])&&/^\d{4}-\d{2}-\d{2}$/.test(r[2])&&(r[4]==="EndOfLessons"?r[3]==="":/^\d{4}-\d{2}-\d{2}$/.test(r[3])&&r[2]<=r[3]));}
 for(const r of old){const expected=[...r],c=corrections[r[0]];if(c){expected[2]=c[0];expected[3]=c[1];if(c[2])expected[6]=c[2];}check("preserve/approved "+r[0],JSON.stringify(rows.find(x=>x[0]===r[0]))===JSON.stringify(expected));}
 for(const a of additions){const r=rows.find(x=>x[0]===a[0]);check("new "+a[0],r&&r[2]===a[1]&&r[3]===a[2]&&r[4]===(a[3]==="end"?"EndOfLessons":"School"));}
 const school=rows.filter(r=>r[4]==="School");
 for(const [s,e] of fixtures)check("official interval "+s,school.filter(r=>r[2]===s&&r[3]===e).length===1);
 let days=0;for(let d=Date.parse("2024-03-29T00:00:00Z");d<=Date.parse("2027-07-03T00:00:00Z");d+=86400000){const day=new Date(d).toISOString().slice(0,10),wanted=fixtures.filter(([s,e])=>s<=day&&day<=e).length,got=school.filter(r=>r[2]<=day&&day<=r[3]).length;check("coverage "+day,got===wanted);days++;}
 check("2027 end marker",rows.filter(r=>r[4]==="EndOfLessons"&&r[2]==="2027-07-03"&&r[3]==="").length===1);
 check("no invented 2027 summer end",school.every(r=>r[2]<"2027-07-04"));
 return {total:checks.length,passed:checks.filter(c=>c.ok).length,failed:checks.filter(c=>!c.ok).map(c=>c.name),days};
}
const fixtures=[
  [
    "2024-03-29",
    "2024-04-02"
  ],
  [
    "2024-04-21",
    "2024-05-01"
  ],
  [
    "2024-05-10",
    "2024-05-11"
  ],
  [
    "2024-07-07",
    "2024-09-01"
  ],
  [
    "2024-10-20",
    "2024-11-03"
  ],
  [
    "2024-12-22",
    "2025-01-05"
  ],
  [
    "2025-02-23",
    "2025-03-09"
  ],
  [
    "2025-04-18",
    "2025-05-04"
  ],
  [
    "2025-05-30",
    "2025-05-31"
  ],
  [
    "2025-07-06",
    "2025-08-31"
  ],
  [
    "2025-10-19",
    "2025-11-02"
  ],
  [
    "2025-12-21",
    "2026-01-04"
  ],
  [
    "2026-02-08",
    "2026-02-22"
  ],
  [
    "2026-04-02",
    "2026-04-15"
  ],
  [
    "2026-05-15",
    "2026-05-16"
  ],
  [
    "2026-07-05",
    "2026-08-31"
  ],
  [
    "2026-10-18",
    "2026-11-02"
  ],
  [
    "2026-12-20",
    "2027-01-03"
  ],
  [
    "2027-02-07",
    "2027-02-17"
  ],
  [
    "2027-03-26",
    "2027-04-11"
  ],
  [
    "2027-04-30",
    "2027-05-10"
  ]
];
const corrections={
  "833e17c3-66f2-4033-add3-c9a2b6952c4b": [
    "2024-03-29",
    "2024-04-02",
    "FR Pont à Pâques,DE Osterbrückentage,EN Easter Bridge"
  ],
  "c807882e-40e5-483e-8ca3-61c2d33f3ff2": [
    "2024-04-21",
    "2024-05-01",
    null
  ]
};
const additions=[
  [
    "c2976f0e-bfa3-46d4-a991-395ef0c18e0a",
    "2024-07-07",
    "2024-09-01",
    "summer"
  ],
  [
    "8844ab22-70b1-484b-af1f-151574866f3b",
    "2026-07-05",
    "2026-08-31",
    "summer"
  ],
  [
    "61b784cf-fb73-4a35-8d94-1fa6fa00ba5d",
    "2026-10-18",
    "2026-11-02",
    "all"
  ],
  [
    "04a21b98-d59a-458a-b25f-2776b8d69183",
    "2026-12-20",
    "2027-01-03",
    "christmas"
  ],
  [
    "0f90195b-798b-43db-96d8-1742b5f1e153",
    "2027-02-07",
    "2027-02-17",
    "carnival"
  ],
  [
    "8a1578a3-7f8b-4297-8b51-1be69e2c2f12",
    "2027-03-26",
    "2027-04-11",
    "easter"
  ],
  [
    "56d077ae-cc86-42b2-9d88-2dfbd0188775",
    "2027-04-30",
    "2027-05-10",
    "bridge"
  ],
  [
    "35d27fcd-65da-46ea-bd59-38f25f678bb8",
    "2027-07-03",
    "",
    "end"
  ]
];
const original=fs.readFileSync(process.argv[2],"utf8"),candidate=fs.readFileSync(process.argv[3],"utf8");
const before=audit(original,original,fixtures,corrections,additions),after=audit(original,candidate,fixtures,corrections,additions);console.log(JSON.stringify({before,after},null,2));process.exitCode=after.failed.length?1:0;
