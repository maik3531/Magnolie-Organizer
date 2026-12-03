// Refs #860. Node wrapper; same pure audit function executed in V8 against exact GitHub inputs.
const fs=require('node:fs');const path=require('node:path');const crypto=require('node:crypto');
function audit(candidate, publicRows, schoolRows, groups, subdivisions){
 const checks=[];function check(n,v){checks.push({name:n,passed:!!v});}
 const iso=d=>d.toISOString().slice(0,10), dt=s=>new Date(s+"T00:00:00Z"), add=(s,n)=>iso(new Date(+dt(s)+86400000*n)), wd=s=>dt(s).getUTCDay();
 const monday=(y,m,last=false)=>{let d=last?new Date(Date.UTC(y,m,0)):new Date(Date.UTC(y,m-1,1));let delta=last?-((d.getUTCDay()+6)%7):(8-d.getUTCDay())%7;return add(iso(d),delta);};
 function easter(y){let a=y%19,b=Math.floor(y/100),c=y%100,d=Math.floor(b/4),e=b%4,f=Math.floor((b+8)/25),g=Math.floor((b-f+1)/3),h=(19*a+b-d-g+15)%30,i=Math.floor(c/4),k=c%4,l=(32+2*e+2*i-h-k)%7,m=Math.floor((a+11*h+22*l)/451),v=h+l-7*m+114;return iso(new Date(Date.UTC(y,Math.floor(v/31)-1,v%31+1)));}
 const publicExpected=[],schoolExpected=[];
 for(const y of [2026,2027,2028]){
 const feb=`${y}-02-01`;const list=[`${y}-01-01`,wd(feb)===5?feb:monday(y,2),`${y}-03-17`,add(easter(y),1),monday(y,5),monday(y,6),monday(y,8),monday(y,10,true),`${y}-12-25`,`${y}-12-26`];
 check(`statutory rule ${y}`,JSON.stringify(list)===JSON.stringify(candidate.publicDates[y].map(x=>`${y}-${x}`)));publicExpected.push(...list);
 check(`10 unique national public ${y}`,publicRows.filter(r=>r.startDate.startsWith(String(y))).length===10&&new Set(publicRows.filter(r=>r.startDate.startsWith(String(y))).map(r=>r.startDate)).size===10);
 check(`no Good Friday ${y}`,!publicRows.some(r=>r.startDate===add(easter(y),-2)));
 }
 check("February Friday exception 2030",wd("2030-02-01")===5);
 for(const r of publicRows){check(`public shape ${r.id}`,r.type==="Public"&&r.startDate===r.endDate&&r.nationwide===true&&r.temporalScope==="FullDay");}
 const missingPublic=publicExpected.filter(x=>!publicRows.some(r=>r.startDate===x)),extraPublic=publicRows.filter(r=>!publicExpected.includes(r.startDate)).map(r=>({id:r.id,date:r.startDate}));
 check("exact public mismatch",JSON.stringify(missingPublic)===JSON.stringify(["2027-06-07"])&&extraPublic.length===1&&extraPublic[0].date==="2027-06-04");
 check("school group metadata empty",groups.length===0&&subdivisions.length===0);
 for(const sy of candidate.schoolYears){
 check(`${sy.year} Christmas excludes last day and reopening`,sy.christmas[0]===add(sy.christmasLastInstruction,1)&&sy.christmas[1]===add(sy.christmasReopen,-1));
 check(`${sy.year} Easter excludes last day and reopening`,sy.easter[0]===add(sy.easterLastInstruction,1)&&sy.easter[1]===add(sy.easterReopen,-1));
 check(`${sy.year} February primary vs post`,sy.febPrimary[0]===add(sy.febPost[0],3)&&sy.febPrimary[1]===sy.febPost[1]&&wd(sy.febPrimary[0])===4&&wd(sy.febPost[0])===1);
 check(`${sy.year} October exact weekday scope`,wd(sy.oct[0])===1&&sy.oct[1]===add(sy.oct[0],4));
 check(`${sy.year} Easter contingency distinct`,sy.easterContingencyStart===add(sy.easter[0],5)&&sy.easterContingencyStart<sy.easter[1]);
 for(const key of ["oct","christmas","febPrimary","febPost","easter"]){const [start,end]=sy[key];if(end>="2026-01-01"&&start<="2028-12-31")schoolExpected.push({key,start,end,year:sy.year});}
 }
 const first=candidate.schoolYears[0]; const en=r=>r.name.find(x=>x.language==="EN")?.text, comment=r=>r.comment?.find(x=>x.language==="EN")?.text;
 const discrepancies=schoolRows.map(r=>{const key=en(r)==="Christmas"?"christmas":en(r)==="Easter"?"easter":comment(r)==="Primary schools"?"febPrimary":comment(r)==="Post-primary schools"?"febPost":"unknown";const a=first[key];return {id:r.id,key,actual:[r.startDate,r.endDate],expected:a||null,match:!!a&&a[0]===r.startDate&&a[1]===r.endDate,nationwide:r.nationwide};});
 check("exact four captured school rows",discrepancies.length===4&&new Set(discrepancies.map(x=>x.key)).size===4&&discrepancies.every(x=>x.nationwide===true));
 check("Christmas and Easter start one day early",discrepancies.filter(x=>!x.match).map(x=>x.key).sort().join(",")==="christmas,easter"&&discrepancies.filter(x=>!x.match).every(x=>x.expected[0]===add(x.actual[0],1)&&x.expected[1]===x.actual[1]));
 check("16 standard source intervals overlap capture window",schoolExpected.length===16);
 const absent=schoolExpected.filter(x=>!discrepancies.some(r=>r.key===x.key&&x.year==="2025/26"));
 check("12 additional standard intervals absent",absent.length===12&&schoolRows.every(r=>r.startDate<"2026-10-01"));
 check("candidate not activated or deletion-authoritative",candidate.status==="source-candidate-not-activated"&&!candidate.schoolCoverageComplete&&!candidate.schoolDeletionAuthority&&!candidate.publicDeletionAuthority);
 return {checks,passed:checks.filter(x=>x.passed).length,total:checks.length,missingPublic,extraPublic,discrepancies,absentSchoolIntervals:absent};
}
const candidate=JSON.parse(fs.readFileSync(path.join(__dirname,'candidate.json'),'utf8'));
const root=process.argv[2];if(!root)throw Error('pass raw capture directory from commit 853c6f61d6d39b321ebf061f4d9df6b358556d52');
const names=['IE-PublicHolidays.json','IE-SchoolHolidays.json','IE-Groups.json','IE-Subdivisions.json'];const pins=["0ffb255ccc9fea1e75c308f392d6ccc60ecb7ef2","5ffd7801749688a72375a15ff3acd5a28d961311","0637a088a01e8ddab3bf3fa98dbe804cbde1a0dc","0637a088a01e8ddab3bf3fa98dbe804cbde1a0dc"];
const inputs=names.map((n,i)=>{const b=fs.readFileSync(path.join(root,n));const sha=crypto.createHash('sha1').update('blob '+b.length+'\\0'.replace('\\0','\0')).update(b).digest('hex');if(sha!==pins[i])throw Error(n+' unexpected blob '+sha);return JSON.parse(b);});
const result=audit(candidate,...inputs);console.log(JSON.stringify(result,null,2));if(result.passed!==result.total)process.exitCode=1;
