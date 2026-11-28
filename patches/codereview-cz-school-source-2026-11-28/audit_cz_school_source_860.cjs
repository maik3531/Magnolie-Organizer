'use strict';
// #860: source-only acceptance audit; requires separately obtained OpenHolidays CSVs.
const official = {
  "groups": [
    "LI-CL LI-JN LI-LB LI-SM VY-HB VY-JI VY-PE VY-TR VY-ZR ST-KL ST-KO ST-KH JC-PI KR-NA MO-BR",
    "ST-MB ST-PB JC-TA JC-PT JC-ST US-UL US-CV US-MO KR-JC KR-RK OL-OC OL-SU MO-OP OL-JE",
    "ST-BN ST-BE PL-RO JC-CB JC-CK PL-KT KR-TU PA-PU PA-CR PA-SY PA-UO MO-OV OL-PV",
    "JM-BK JM-BM JM-BO JM-BV JM-HO JM-VY JM-ZN PL-DO PL-TC US-LN MO-KI",
    "KA-CH KA-KV KA-SO ST-NB JC-JH US-LT US-DC OL-PR MO-FM",
    "ZL-KM ZL-UH ZL-VS ZL-ZL ST-PH ST-PZ ST-ME ST-RA PL-PM PL-PS PL-PJ KR-HK US-TP MO-NJ"
  ],
  "starts": {
    "2027": [
      "2027-02-01",
      "2027-02-08",
      "2027-02-15",
      "2027-02-22",
      "2027-03-01",
      "2027-03-08"
    ],
    "2028": [
      "2028-02-14",
      "2028-02-21",
      "2028-02-28",
      "2028-03-06",
      "2028-03-13",
      "2028-02-07"
    ]
  },
  "national": [
    [
      "2026-10-29",
      "2026-10-30"
    ],
    [
      "2026-12-23",
      "2027-01-03"
    ],
    [
      "2027-01-29",
      "2027-01-29"
    ],
    [
      "2027-03-25",
      "2027-03-25"
    ],
    [
      "2027-07-01",
      "2027-08-31"
    ],
    [
      "2027-12-23",
      "2028-01-02"
    ],
    [
      "2028-02-04",
      "2028-02-04"
    ],
    [
      "2028-04-13",
      "2028-04-13"
    ],
    [
      "2028-07-01",
      "2028-09-03"
    ]
  ],
  "pragueGroups": [
    "Praha 1 až 5",
    "Praha 6 až 10"
  ]
};
function audit(subdivisionText,holidayText,official){
  function csv(text,header){
    const lines=text.replace(/^\uFEFF/,"").trimEnd().split(/\r?\n/);
    if(lines.shift()!==header.join(";"))throw Error("Unexpected CSV header");
    return lines.map(line=>{const fields=line.split(";");if(fields.length!==header.length)throw Error("Unsupported CSV shape: "+line);return Object.fromEntries(header.map((key,i)=>[key,fields[i]]));});
  }
  function plusSix(s){const d=new Date(s+"T00:00:00Z");d.setUTCDate(d.getUTCDate()+6);return d.toISOString().slice(0,10);}
  const subdivisions=csv(subdivisionText,["Country","Code","IsoCode","ShortName","Category","Name","OfficialLanguages","Parent"]);
  const rows=csv(holidayText,["Id","Country","StartDate","EndDate","Type","RegionalScope","Name","Subdivisions","Comment"]);
  const checks=[];const check=(name,ok)=>checks.push({name,ok:!!ok});
  const districts=subdivisions.filter(x=>x.Parent);
  const unique=(xs)=>new Set(xs).size===xs.length;
  const same=(a,b)=>JSON.stringify([...a].sort())===JSON.stringify([...b].sort());
  const expected=official.groups.flatMap(x=>x.split(" "));
  check("76 distinct official non-Prague district keys",expected.length===76&&unique(expected));
  check("provider district keys exactly cover official district keys",same(districts.map(x=>x.ShortName),expected));
  check("14 top-level administrative regions",subdivisions.filter(x=>!x.Parent).length===14);
  check("distinct provider and ISO keys",unique(subdivisions.map(x=>x.Code))&&unique(subdivisions.map(x=>x.IsoCode))&&subdivisions.every(x=>x.Code!==x.IsoCode&&x.Code==="CZ-"+x.ShortName));
  check("valid parent for every district",districts.every(x=>subdivisions.some(y=>!y.Parent&&y.ShortName===x.Parent)));
  for(const [year,dates] of Object.entries(official.starts)){
    const spring=rows.filter(x=>x.StartDate.startsWith(year+"-")&&x.Name.startsWith("CS Jarní prázdniny,"));
    check(year+" eight source rows for six weeks (incl. two Prague rows)",spring.length===8);
    for(let i=0;i<dates.length;i++){
      const day=dates[i],end=plusSix(day),wanted=official.groups[i].split(" ");
      const matching=spring.filter(x=>x.StartDate===day&&x.Subdivisions!=="PR");
      check(year+" "+day+" exact district membership and inclusive week",matching.length===1&&matching[0].EndDate===end&&matching[0].RegionalScope==="Regional"&&same(matching[0].Subdivisions.split(","),wanted));
    }
    const pr=spring.filter(x=>x.Subdivisions==="PR");
    for(let j=0;j<2;j++){const found=pr.filter(x=>x.Comment.split(",")[0]==="CS "+official.pragueGroups[j]);check(year+" "+official.pragueGroups[j]+" dates in comment-only scope",found.length===1&&found[0].StartDate===dates[j+3]&&found[0].EndDate===plusSix(dates[j+3]));}
    check(year+" Prague collision explicitly detected",pr.length===2&&unique(pr.map(x=>x.StartDate))&&subdivisions.filter(x=>x.ShortName==="PR").length===1&&!subdivisions.some(x=>x.Parent==="PR"));
    check(year+" every non-Prague district exactly once",same(spring.filter(x=>x.Subdivisions!=="PR").flatMap(x=>x.Subdivisions.split(",")),expected));
  }
  for(const [start,end] of official.national)check("national "+start+".."+end,rows.filter(x=>x.StartDate===start&&x.EndDate===end&&x.RegionalScope==="National"&&!x.Subdivisions).length===1);
  const autumn=rows.filter(x=>x.StartDate==="2027-10-27"&&x.EndDate==="2027-10-29"&&x.RegionalScope==="National"&&!x.Subdivisions);
  check("2027 autumn combined interval explicitly detected",autumn.length===1);
  return {checks,passed:checks.filter(x=>x.ok).length,total:checks.length,pragueReleaseReady:false,sourceOnly:true,limitations:["Two school areas share PR; CSV comments are not verified API scope identities.","October 28 2027 lies inside the provider autumn range but is a public holiday, not one of the two ministry-designated school holiday dates."]};
}
if (require.main === module) {
  const fs = require('node:fs');
  if (process.argv.length !== 4) throw Error('Usage: node audit_cz_school_source_860.cjs subdivisions.csv holidays.school.csv');
  const result = audit(fs.readFileSync(process.argv[2], 'utf8'), fs.readFileSync(process.argv[3], 'utf8'), official);
  console.log(JSON.stringify(result, null, 2));
  // Successful comparison is NOT a release authorization; Prague remains unresolved.
  process.exitCode = result.passed === result.total ? 0 : 1;
}
module.exports = {audit, official};
