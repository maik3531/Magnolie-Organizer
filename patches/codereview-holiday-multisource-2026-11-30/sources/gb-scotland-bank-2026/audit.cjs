// Node.js, run with path to the exact bound catalog-shard.json.
const fs = require('node:fs');
const crypto = require('node:crypto');
const raw=fs.readFileSync(process.argv[2]);
const blob=crypto.createHash('sha1').update('blob '+raw.length+'\0').update(raw).digest('hex');
if(blob!=="00e595843d9592994c808e432447f26e135fea05")throw Error('wrong Git blob '+blob);
const expected=[
  [
    "2026-01-01",
    "New Year’s Day"
  ],
  [
    "2026-01-02",
    "2nd January"
  ],
  [
    "2026-04-03",
    "Good Friday"
  ],
  [
    "2026-05-04",
    "Early May bank holiday"
  ],
  [
    "2026-05-25",
    "Spring bank holiday"
  ],
  [
    "2026-06-15",
    "World Cup bank holiday"
  ],
  [
    "2026-08-03",
    "Summer bank holiday"
  ],
  [
    "2026-11-30",
    "St Andrew’s Day"
  ],
  [
    "2026-12-25",
    "Christmas Day"
  ],
  [
    "2026-12-28",
    "Boxing Day"
  ]
];
function audit(g, expected) {
 const errors=[]; let checks=0; const check=(v,n)=>{checks++;if(!v)errors.push(n)};
 const reg=["GB-SCT","GB-SCT-EDINBURGH"];
 const rows=g.entries.filter(x=>x.art==="public-holiday"&&x.von.startsWith("2026")&&(x.sourceDivision==="scotland"||x.regions.includes(reg[0])||x.regions.includes(reg[1])));
 check(rows.length===expected.length,"row count");
 for(const [d,name] of expected){const a=rows.filter(x=>x.von===d);check(a.length===1,d+" identity count");const x=a[0]||{};check(x.bis===d,d+" end");check(x.name===name,d+" name");check(x.country==="GB"&&x.sourceDivision==="scotland",d+" division");check(x.art==="public-holiday"&&x.providerType==="Public"&&x.temporalScope==="FullDay",d+" type");check(x.nationwide===false&&JSON.stringify(x.regions?.slice().sort())===JSON.stringify(reg.slice().sort()),d+" exact scopes");}
 check(rows.find(x=>x.von==="2026-12-28")?.comment==="Substitute day","Boxing substitute label");
 for(const d of ["2026-04-06","2026-08-31","2026-12-26"])check(!rows.some(x=>x.von===d),d+" not Scottish bank holiday");
 check(g.entries.filter(x=>x.art==="public-holiday"&&x.von==="2026-06-15").length===1,"one-off no other division");
 check(!g.entries.some(x=>x.art==="school-holiday"&&x.regions.includes(reg[1])&&x.von<="2026-06-15"&&x.bis>="2026-06-15"),"no Edinburgh school closure from one-off");
 check(JSON.stringify(g.publicParentRegions[reg[1]])===JSON.stringify([reg[0]]),"Edinburgh parent");
 check(g.schoolCoverage[reg[1]]===undefined,"no school deletion authority");
 check(g.workingDayOverrides.length===0,"no working day override");
 check(!g.entries.some(x=>x.art==="public-holiday"&&x.sourceDivision==="scotland"&&x.von!=="2026-06-15"&&x.name==="World Cup bank holiday"),"no recurring special holiday");
 return {checks,errors};
}
function mutations(g,expected){
 const variants=[["missing one-off",x=>x.entries=x.entries.filter(r=>r.name!=="World Cup bank holiday")],["wrong end",x=>x.entries.find(r=>r.name==="World Cup bank holiday").bis="2026-06-16"],["wrong sibling region",x=>x.entries.find(r=>r.name==="World Cup bank holiday").regions.push("GB-ENG")],["nationwide",x=>x.entries.find(r=>r.name==="World Cup bank holiday").nationwide=true],["false school closure",x=>x.entries.push({...x.entries.find(r=>r.name==="World Cup bank holiday"),art:"school-holiday",providerType:"School"})],["false annual school authority",x=>x.schoolCoverage["GB-SCT-EDINBURGH"]=[2026]],["actual Boxing date instead of substitute",x=>{const r=x.entries.find(r=>r.sourceDivision==="scotland"&&r.von==="2026-12-28");r.von=r.bis="2026-12-26"}],["repeat special holiday",x=>x.entries.push({...x.entries.find(r=>r.name==="World Cup bank holiday"),von:"2027-06-15",bis:"2027-06-15"})]];
 return variants.map(([name,mutate])=>{const v=JSON.parse(JSON.stringify(g));mutate(v);return {name,errors:audit(v,expected).errors}});
}
const g=JSON.parse(raw).countries.GB;
const result={positive:audit(g,expected),mutations:mutations(g,expected)};
console.log(JSON.stringify(result,null,2));
if(result.positive.errors.length||result.mutations.some(x=>!x.errors.length))process.exitCode=1;
