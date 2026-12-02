#!/usr/bin/env node
// #860 – source audit only; no API or product execution.
const fs=require('node:fs');
function build(source){
  const lines=source.slice(0,-1).split("\n");
  if(lines[0]!=="\ufeffId;Country;StartDate;EndDate;Type;RegionalScope;Name;Subdivisions;Comment"||!source.endsWith("\n"))throw Error("Unexpected original CSV format");
  const result=[lines[0]+";Groups"];let pr=0,aut=0;
  for(const line of lines.slice(1)){
    const f=line.split(";");if(f.length!==9)throw Error("unexpected row shape");
    let group="";
    if(f[7]==="PR"){
      if(f[8].startsWith("CS Praha 1 až 5,"))group="PR15";
      else if(f[8].startsWith("CS Praha 6 až 10,"))group="PR610";
      else throw Error("Unclassified Prague row");
      pr++;
    }
    if(f[0]==="c900bc46-820a-410d-bede-be93634f8f4f"){
      if(f[2]!=="2027-10-27"||f[3]!=="2027-10-29"||f[4]!=="School"||f[5]!=="National"||group)throw Error("Unexpected autumn row");
      const first=f.slice();first[3]=first[2];
      const second=f.slice();second[0]="c94a809c-e58f-4dc3-befd-3d396699b4d1";second[2]=second[3];
      result.push(first.join(";")+";",second.join(";")+";");aut++;
    }else result.push(line+";"+group);
  }
  if(pr!==18||aut!==1)throw Error("Unexpected source row count");
  return {school:result.join("\n")+"\n",groups:"\ufeffCountry;Code;ShortName;Category;Name\nCZ;CZ-PR15;PR15;CS školní oblast,EN school area,DE Schulferiengebiet;CS Praha 1 až 5,EN Prague 1–5,DE Prag 1–5\nCZ;CZ-PR610;PR610;CS školní oblast,EN school area,DE Schulferiengebiet;CS Praha 6 až 10,EN Prague 6–10,DE Prag 6–10\n"};
}
function audit(original,school,groups,publicCsv,subCsv){
  const rows=t=>{if(!t)return [];const ls=t.trimEnd().split("\n");const h=ls.shift().replace(/^\uFEFF/,"").split(";");return ls.map((line)=>{const v=line.split(";");if(v.length!==h.length)throw Error("CSV row shape mismatch");return Object.fromEntries(h.map((k,i)=>[k,v[i]]));});};
  const o=rows(original),s=rows(school),g=rows(groups),p=rows(publicCsv),sub=rows(subCsv);
  const results=[];const check=(name,pass)=>results.push({name,passed:!!pass});
  const same=(x,y)=>JSON.stringify(x)===JSON.stringify(y);
  const byId=new Map(s.map(r=>[r.Id,r]));
  const ids=new Set(s.map(r=>r.Id));
  const origId=new Set(o.map(r=>r.Id));
  const groupMap=new Map(g.map(r=>[r.ShortName,r.Code]));
  const splitID="c94a809c-e58f-4dc3-befd-3d396699b4d1",autID="c900bc46-820a-410d-bede-be93634f8f4f";
  check("two distinct explicit school-area group codes",g.length===2&&groupMap.get("PR15")==="CZ-PR15"&&groupMap.get("PR610")==="CZ-PR610");
  check("group codes are not administrative subdivision identities",g.every(r=>r.Country==="CZ"&&!sub.some(t=>t.Code===r.Code||t.ShortName===r.ShortName)));
  check("new stable UUID, all source IDs preserved and no duplicate ID",ids.size===s.length&&s.length===o.length+1&&o.every(r=>byId.has(r.Id))&&!origId.has(splitID)&&byId.has(splitID));
  check("all rows valid CZ School, date order and recognized groups",s.every(r=>r.Country==="CZ"&&r.Type==="School"&&/^\d{4}-\d\d-\d\d$/.test(r.StartDate)&&/^\d{4}-\d\d-\d\d$/.test(r.EndDate)&&r.StartDate<=r.EndDate&&(!r.Groups||groupMap.has(r.Groups))));
  check("no national rows assigned to a group",s.filter(r=>r.RegionalScope==="National").every(r=>!r.Groups&&!r.Subdivisions));
  check("no non-Prague rows assigned to a group",s.filter(r=>r.Subdivisions!=="PR").every(r=>!r.Groups));
  for(const r of o){
    const n=byId.get(r.Id);const expected={...r,Groups:r.Subdivisions==="PR"?(r.Comment.startsWith("CS Praha 1 až 5,")?"PR15":"PR610"):""};
    if(r.Id===autID)expected.EndDate="2027-10-27";
    check("source row unchanged except explicitly intended fields "+r.Id,!!n&&Object.keys(expected).every(k=>(n[k]||"")===(expected[k]||""))&&Object.keys(n).length===Object.keys(expected).length);
  }
  check("autumn split retains all metadata for second day",!!byId.get(splitID)&&Object.keys(o.find(r=>r.Id===autID)).every(k=>byId.get(splitID)[k]===({Id:splitID,StartDate:"2027-10-29",EndDate:"2027-10-29"}[k]??o.find(r=>r.Id===autID)[k])));
  const days=["2027-10-27","2027-10-28","2027-10-29"];
  for(const [i,day] of days.entries())check("autumn school classification "+day,s.some(r=>r.Name.includes("CS Podzimní prázdniny,")&&r.StartDate<=day&&r.EndDate>=day)===(i!==1));
  check("separate 28 October public holiday remains in unchanged public CSV",p.some(r=>r.Type==="Public"&&r.StartDate==="2027-10-28"&&r.Name.includes("CS Den vzniku samostatného československého státu")));
  // Exact country/group predicate for these two flat codes. This is a source-level
  // model of the documented API filter, not execution of the C# API/importer.
  const groupRows=(year,group)=>s.filter(r=>r.StartDate<=`${year}-12-31`&&r.EndDate>=`${year}-01-01`&&((!r.Subdivisions&&!r.Groups)||r.Groups===group));
  const cityRows=year=>s.filter(r=>r.StartDate<=`${year}-12-31`&&r.EndDate>=`${year}-01-01`&&(!r.Subdivisions||r.Subdivisions.split(",").includes("PR")));
  const spring=r=>r.Name.includes("CS Jarní prázdniny,");
  for(const [year,dates] of [[2027,[["2027-02-22","2027-02-28"],["2027-03-01","2027-03-07"]]],[2028,[["2028-03-06","2028-03-12"],["2028-03-13","2028-03-19"]]]]){
    for(const [j,group] of ["PR15","PR610"].entries()){
      const matches=groupRows(year,group).filter(spring);
      check(`group ${group} ${year} matches exactly its official period`,same(matches.map(r=>[r.StartDate,r.EndDate]),[dates[j]]));
      const national=s.filter(r=>r.RegionalScope==="National"&&r.StartDate<=`${year}-12-31`&&r.EndDate>=`${year}-01-01`);
      check(`group ${group} ${year} retains nationwide periods`,national.every(r=>groupRows(year,group).some(t=>t.Id===r.Id)));
    }
    check(`legacy Prague city query ${year} retains both periods`,same(cityRows(year).filter(spring).map(r=>[r.StartDate,r.EndDate]).sort(),dates.slice().sort()));
  }
  check("all 18 explicitly labelled Prague rows have exactly their group",s.filter(r=>r.Subdivisions==="PR").length===18&&s.filter(r=>r.Subdivisions==="PR").every(r=>r.Groups===(r.Comment.startsWith("CS Praha 1 až 5,")?"PR15":"PR610")));
  return {passed:results.filter(r=>r.passed).length,total:results.length,failures:results.filter(r=>!r.passed).map(r=>r.name)};
}
const [source,publicFile,subFile]=process.argv.slice(2).map(p=>fs.readFileSync(p,'utf8'));
const candidate=build(source);
const before=audit(source,source,'',publicFile,subFile),after=audit(source,candidate.school,candidate.groups,publicFile,subFile);
console.log(JSON.stringify({before,after},null,2));if(after.failures.length||!before.failures.length)process.exitCode=1;
