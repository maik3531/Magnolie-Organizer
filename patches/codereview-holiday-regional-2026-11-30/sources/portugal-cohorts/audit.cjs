// Source audit only. Pass the package directory from the immutable review checkout.
const fs=require("node:fs"),path=require("node:path");
function cityFixtures(p){return ["PT-LI-LI-SchoolHolidays-2026.json","PT-PO-PO-SchoolHolidays-2026.json"].map(n=>JSON.parse(p.split("diff --git ").find(x=>x.split("\n")[0].endsWith("/"+n)).split("\n").find(x=>x.startsWith("+[")).slice(1)))}
function audit(rows,groups,fixtures){
 const checks=[]; const check=(name,pass,detail)=>checks.push({name,pass,detail});
 const en=(r,k)=>r[k]?.find(x=>x.language==="EN")?.text;
 const starts=[["2026-06-06","2026-06-13","2026-07-01"],["2027-06-05","2027-06-12","2027-07-01"],["2028-06-07","2028-06-14","2028-06-30"]];
 const cohorts=["9th, 11th and 12th grades","5th, 6th, 7th, 8th and 10th grades","Pre-school education and 1st, 2nd, 3rd and 4th grades"];
 for(let y=0;y<3;y++)for(let c=0;c<3;c++){const a=rows.filter(r=>r.startDate===starts[y][c]&&r.type===(y===2?"EndOfLessons":"School")&&en(r,"comment")===cohorts[c]);check(`cohort ${2026+y}/${c+1}`,a.length===1,a.map(r=>r.id))}
 const dates=[["2025-12-17","2026-01-02","Christmas"],["2026-02-16","2026-02-18","Carnival"],["2026-03-30","2026-04-10","Easter"],["2026-12-16","2026-12-31","Christmas"],["2027-02-08","2027-02-10","Carnival"],["2027-03-22","2027-04-02","Easter"],["2027-12-20","2027-12-31","Christmas"],["2028-02-28","2028-03-01","Carnival"],["2028-04-03","2028-04-17","Easter"]];
 for(const [s,e,n] of dates){const a=rows.filter(r=>r.startDate===s&&r.endDate===e&&r.type==="School"&&en(r,"name")===n+" holidays");check(`official ${s} ${n}`,a.length===1,a.map(r=>r.id))}
 const summer=rows.filter(r=>r.type==="School"&&en(r,"name")==="Summer holidays");
 check("no structured provider groups",groups.length===0&&summer.every(r=>!r.groups?.length&&r.nationwide===true),groups.length);
 check("both cities have all alternatives",fixtures.length===2&&fixtures.every(f=>{const a=f.filter(r=>en(r,"name")==="Summer holidays");return a.length===3&&a.every(r=>r.nationwide===true&&!r.groups?.length)&&a.map(r=>r.startDate).join()===starts[0].join()}),fixtures.map(f=>f.length));
 const stale=rows.find(r=>r.id==="d5ea568d-f5ad-4cc3-849f-8dd7ae7c23ce");
 check("stale row identified",stale?.startDate==="2025-12-16"&&stale?.endDate==="2026-01-05",stale);
 check("2028 lesson-end not summer interval",rows.filter(r=>r.startDate.startsWith("2028")&&r.type==="EndOfLessons").length===3&&!summer.some(r=>r.startDate.startsWith("2028")),null);
 return {checks,pass:checks.filter(c=>c.pass).length,fail:checks.filter(c=>!c.pass).length};
}
function run(rows,gs,fixtures){const result=audit(rows,gs,fixtures),changed=JSON.parse(JSON.stringify(rows));changed.find(r=>r.startDate==="2026-06-06").startDate="2026-06-07";return {...result,mutations:[{name:"shift cohort",detected:audit(changed,gs,fixtures).fail>result.fail},{name:"remove city alternative",detected:audit(rows,gs,[fixtures[0],fixtures[1].filter(r=>r.startDate!=="2026-06-13")]).fail>result.fail},{name:"invent group",detected:audit(rows,[{code:"invented"}],fixtures).fail>result.fail}]}}
const root=process.argv[2];if(!root)throw Error("Pass regional package directory");const read=p=>fs.readFileSync(path.join(root,p),"utf8");const result=run(JSON.parse(read("sources/openholidays/raw/PT-SchoolHolidays.json")),JSON.parse(read("sources/openholidays/raw/PT-Groups.json")),cityFixtures(read("product-regional-expansion-860.part-01.patch")));console.log(JSON.stringify(result,null,2));process.exitCode=result.fail?1:0;
