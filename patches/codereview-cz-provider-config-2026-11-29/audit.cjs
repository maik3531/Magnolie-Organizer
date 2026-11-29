"use strict";
// Controlled source/config/CSV model, not a native C# importer or API test.
function audit(cfgText, candidateText, manager, holiday, group, originalCsv, dataPatch, configPatch){
  const parse=s=>JSON.parse(s.replace(/^\uFEFF/,""));
  const report={shared:[],before:[],after:[],negative:[]};
  function check(bucket,name,ok){report[bucket].push({name,pass:!!ok});}
  const before=parse(cfgText), candidate=parse(candidateText);
  const country=(o,c)=>o.Sources.Regional.filter(x=>x.CountryCode===c);
  const rows=country(candidate,"CZ");
  check("shared","unique CZ configuration",rows.length===1&&country(before,"CZ").length===1);
  const stripped=parse(candidateText);delete country(stripped,"CZ")[0].GroupsFileName;
  check("shared","all other settings unchanged",JSON.stringify(stripped)===JSON.stringify(before));
  check("shared","BOM and final newline preserved",cfgText.startsWith("\uFEFF")===candidateText.startsWith("\uFEFF")&&cfgText.endsWith("\n")===candidateText.endsWith("\n"));
  const p=configPatch.split("\n"), at=p.findIndex(x=>x.startsWith("@@ ")), h=p[at].match(/^@@ -(\d+),(\d+) \+(\d+),(\d+) @@$/), raw=cfgText.split("\n"), newraw=candidateText.split("\n");
  const body=p.slice(at+1).filter(x=>x.length), old=body.filter(x=>x[0]!="+").map(x=>x.slice(1)), neu=body.filter(x=>x[0]!="-").map(x=>x.slice(1)), start=Number(h[1])-1;
  check("shared","exact forward context and complete output",old.length===Number(h[2])&&raw.slice(start,start+old.length).join("\n")===old.join("\n")&&[...raw.slice(0,start),...neu,...raw.slice(start+old.length)].join("\n")===candidateText);
  check("shared","exact reverse context and complete output",neu.length===Number(h[4])&&newraw.slice(start,start+neu.length).join("\n")===neu.join("\n")&&[...newraw.slice(0,start),...old,...newraw.slice(start+neu.length)].join("\n")===cfgText);
  const gAt=manager.indexOf("if (!string.IsNullOrEmpty(regionalSource.GroupsFileName))"), gLoad=manager.indexOf("ImportToDatabaseAsync<CsvGroup>",gAt), sAt=manager.indexOf("ImportToDatabaseAsync<CsvSubdivision>",gLoad), hAt=manager.indexOf("ImportToDatabaseAsync<CsvHoliday>",sAt);
  check("shared","actual source gate and group-before-subdivision-before-holiday import",gAt>=0&&gLoad>gAt&&sAt>gLoad&&hAt>sAt&&manager.slice(gAt,gLoad).includes("regionalSource.GroupsFileName")&&manager.slice(gAt,gLoad).includes("groupsFile.Exists"));
  check("shared","actual holiday reference resolves by country and ShortName, fails if missing",holiday.includes("x.CountryId == holiday.CountryId && x.ShortName == csvGroup")&&holiday.includes('throw new CsvImportException("Unkown group")'));
  check("shared","actual group importer requires name/category and country",group.includes("No group names definied")&&group.includes("No official country names definied")&&group.includes("x.IsoCode == Country")&&group.includes("dbContext.Set<Group>().Add(group)"));
  const parts=dataPatch.split(/^diff --git /m).filter(Boolean);
  const school=parts.find(s=>s.startsWith("a/src/cz/holidays/holidays.school.csv ")), groups=parts.find(s=>s.startsWith("a/src/cz/groups.csv "));
  function payload(s,sign){return s.split("\n").filter(l=>l.startsWith(sign)&&!l.startsWith(sign.repeat(3))).map(l=>l.slice(1));}
  const baseLines=payload(school,"-"), newLines=payload(school,"+"), groupLines=payload(groups,"+");
  check("shared","previous data patch bound to original school CSV",baseLines.join("\n").replace(/\r/g,"")===originalCsv.replace(/\r/g,"").replace(/\n$/,""));
  function records(ls){const headers=ls[0].replace(/^\uFEFF/,"").split(";");return ls.slice(1).map(l=>{const fields=l.split(";");if(fields.length!==headers.length)throw Error("CSV shape differs");return Object.fromEntries(headers.map((k,j)=>[k,fields[j]]));});}
  const schoolRows=records(newLines), groupRows=records(groupLines);
  const refs=schoolRows.flatMap(r=>(r.Groups||"").split(",").filter(Boolean).map(key=>({id:r.Id,country:r.Country,key,start:r.StartDate,end:r.EndDate})));
  check("shared","117 school records and 18 actual references",schoolRows.length===117&&refs.length===18);
  check("shared","exact two group identities",groupRows.length===2&&groupRows.every(r=>r.Country==="CZ"&&r.Category&&r.Name)&&groupRows.map(r=>r.Code).sort().join(",")==="CZ-PR15,CZ-PR610");
  check("shared","nine references per group",refs.filter(r=>r.key==="PR15").length===9&&refs.filter(r=>r.key==="PR610").length===9);
  check("shared","groups use existing PR administrative association",schoolRows.filter(r=>r.Groups).every(r=>r.Subdivisions==="PR"));
  // Controlled model of the actual source gate and country/ShortName lookup; not .NET execution.
  function model(config, availableFiles){
    const c=country(config,"CZ")[0];
    const filename=c.GroupsFileName;
    const loaded=filename&&availableFiles[filename]||[];
    return {loaded,resolved:refs.map(r=>loaded.filter(g=>g.Country===r.country&&g.ShortName===r.key).length===1)};
  }
  const fileMap={"groups.csv":groupRows};
  for(const [bucket,config] of [["before",before],["after",candidate]]){
    const m=model(config,fileMap);
    check(bucket,"configuration selects actual delivered groups.csv",country(config,"CZ")[0].GroupsFileName==="groups.csv");
    check(bucket,"both proposed groups loaded before holiday stage",m.loaded.length===2);
    refs.forEach((r,j)=>check(bucket,"reference "+r.id+" "+r.key,m.resolved[j]));
  }
  for(const [name,mutator,files] of [
    ["missing file",()=>{},{}],
    ["wrong filename",c=>{country(c,"CZ")[0].GroupsFileName="missing.csv";},fileMap],
    ["missing group",()=>{},{"groups.csv":groupRows.slice(0,1)}],
    ["wrong country",()=>{},{"groups.csv":groupRows.map(g=>({...g,Country:"DE"}))}],
    ["duplicate group",()=>{},{"groups.csv":[...groupRows,groupRows[0]]}],
    ["old configuration",c=>{delete country(c,"CZ")[0].GroupsFileName;},fileMap]
  ]){const c=parse(candidateText);mutator(c);check("negative",name,model(c,files).resolved.some(v=>!v));}
  report.summary=Object.fromEntries(Object.entries(report).map(([k,v])=>[k,{passed:v.filter(t=>t.pass).length,total:v.length}]));
  return report;
}
const fs=require("node:fs");
const args=process.argv.slice(2); if(args.length!==7)throw Error("Usage: node audit.cjs ORIGINAL_CONFIG CANDIDATE_CONFIG IMPORT_MANAGER CSV_HOLIDAY CSV_GROUP ORIGINAL_SCHOOL_CSV PREVIOUS_DATA_PATCH");
const read=p=>fs.readFileSync(p,"utf8");
const result=audit(...args.map(read),read(require("node:path").join(__dirname,"cz-groups-cli-860.patch"))); console.log(JSON.stringify(result,null,2)); const s=result.summary; if(s.shared.passed!==s.shared.total||s.before.passed!==0||s.after.passed!==s.after.total||s.negative.passed!==s.negative.total)process.exitCode=1;
