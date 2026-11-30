#!/usr/bin/env node
// node probe.cjs ORIGINAL.csv PATCHED.csv PT-SchoolHolidays.json provider-record-identities.json
const fs=require('node:fs');
function audit(csv, original, raw, map){
 const parse=s=>s.replace(/^\uFEFF/,"").split(/\r?\n/).filter(Boolean).slice(1).map(l=>l.split(";"));
 const localized=s=>s?s.split(",").map(v=>{const i=v.indexOf(" ");return {language:v.slice(0,i),text:decodeURIComponent(v.slice(i+1))}}):[];
 const rows=parse(csv),old=parse(original),by=new Map(rows.map(r=>[r[0],r])), checks=[];
 const check=(name,pass,detail)=>checks.push({name,passed:!!pass,...(detail===undefined?{}:{detail})});
 const expect="5.º, 6.º, 7.º, 8.º e 10.º anos de escolaridade";
 const affected=old.filter(r=>r[7].includes("PT 5.º%2C 6.º%2C, 7.º%2C 8.º e 10.º anos de escolaridade"));
 check("CSV 8 columns, unique IDs, BOM and line terminator retained",rows.every(r=>r.length===8)&&rows.length===new Set(rows.map(r=>r[0])).size&&csv.startsWith("\uFEFF")===original.startsWith("\uFEFF")&&csv.endsWith("\n")===original.endsWith("\n"),rows.length);
 check("all source IDs and order unchanged",JSON.stringify(rows.map(r=>r[0]))===JSON.stringify(old.map(r=>r[0])));
 const c=by.get(map.correction.id);
 check("official Christmas start",c?.[2]===map.correction.start,c?.[2]);
 check("official Christmas end",c?.[3]===map.correction.end,c?.[3]);
 check("Christmas country, type, scope and names unchanged",c&&[1,4,5,6,7].every(i=>c[i]===old.find(r=>r[0]===c[0])[i]));
 for(const a of affected){const row=by.get(a[0]),com=localized(row?.[7]);check("complete Portuguese comment "+a[2],com.length===3&&com.map(t=>t.language).join(",")==="PT,EN,DE"&&com[0].text===expect,com.map(v=>v.language));check("other languages and non-comment fields unchanged "+a[2],row&&row.slice(0,7).join(";")===a.slice(0,7).join(";")&&row[7].split(",EN ")[1]===a[7].split(",EN ")[1]);}
 const ids=new Set(affected.map(x=>x[0]).concat(map.correction.id));
 check("all unrelated records byte-equivalent in parsed fields",old.filter(x=>!ids.has(x[0])).every(x=>JSON.stringify(x)===JSON.stringify(by.get(x[0]))));
 check("all geographic scopes unchanged",old.every(x=>by.get(x[0])?.[5]===x[5]));
 check("raw API confirms stale Christmas identity",raw.some(r=>r.id===map.correction.id&&r.startDate===map.correction.oldStart&&r.endDate===map.correction.oldEnd&&r.type==="School"&&r.nationwide===true));
 for(const e of map.rows){const row=by.get(e.id),api=raw.find(r=>r.id===e.id);check("cohort identity "+e.year+" "+e.group,!!row&&row[1]==="PT"&&row[2]===e.providerStart&&(row[3]||row[2])===e.providerEnd&&row[4]===e.providerType&&api?.id===e.id&&api?.startDate===e.providerStart&&api?.endDate===e.providerEnd&&api?.type===e.providerType&&api?.nationwide===true&&!api?.groups?.length);}
 check("each grade 1–12 has exactly one local evidence group",map.groups.flatMap(g=>g.grades).sort((a,b)=>a-b).join(",")==="1,2,3,4,5,6,7,8,9,10,11,12"&&map.groups.filter(g=>g.preschool).length===1);
 check("each year has three distinct alternatives, 2028 only EndOfLessons", [2026,2027,2028].every(y=>{const e=map.rows.filter(r=>r.year===y);return e.length===3&&new Set(e.map(r=>r.group)).size===3&&new Set(e.map(r=>r.id)).size===3&&e.every(r=>r.providerType===(y===2028?"EndOfLessons":"School")&&!r.holidayEndVerified)}));
 const mid=map.rows.filter(r=>r.year!==2028&&r.group==="PT-MAINLAND-G05-08-10");
 check("raw API reproduces truncated middle cohort and bogus language token",mid.every(e=>{const a=raw.find(r=>r.id===e.id)?.comment||[];return a.find(t=>t.language==="PT")?.text==="5.º, 6.º,"&&a.some(t=>t.language===" 7"&&t.text.startsWith("º,"))}));
 return checks;
}
const [original,candidate,fixture,mapFile]=process.argv.slice(2).map(p=>fs.readFileSync(p,'utf8'));
const checks=audit(candidate,original,JSON.parse(fixture),JSON.parse(mapFile));
console.log(JSON.stringify({pass:checks.filter(t=>t.passed).length,fail:checks.filter(t=>!t.passed).length,checks},null,2));process.exitCode=checks.some(t=>!t.passed)?1:0;
