const fs=require('node:fs');
function run(fixtures){
 const results=[];
 for(const f of fixtures){
  const cases=[];
  for(const id of Object.keys(f.routing.sources)){
   const src=f.routing.sources[id],country=src.country,region=src.regions[0],year=2027,art=src.art;
   const proof={country,region,art,year,sourceId:id,sourceRevision:src.revision,scope:src.scope,status:"verified"};
   const row={country,region,regions:[region],art,von:"2027-01-02",bis:"2027-01-03",sourceId:id,sourceRevision:src.revision,sourceScope:src.scope,sourceRecordId:"fixture-1"};
   function scenario(name,mutate,expected){const data={routing:JSON.parse(JSON.stringify(f.routing)),proofs:[{...proof}],rows:[{...row}],country,region,year,ferien:true,ortPasst:true};mutate(data,data.routing.sources[id]);cases.push({name:id+":"+name,data,expected});}
   scenario("current",()=>{},[false,false]);
   scenario("blocked same revision",(d,s)=>s.status="blocked",[true,true]);
   scenario("retired same revision",(d,s)=>s.status="retired",[true,true]);
   scenario("unverified same revision",(d,s)=>s.status="unverified",[true,true]);
   scenario("revision changed",(d,s)=>s.revision="a".repeat(64),[true,true]);
   scenario("year withdrawn",(d,s)=>s.years=s.years.filter(y=>y!==year),[true,true]);
   scenario("region withdrawn",(d,s)=>s.regions=s.regions.filter(r=>r!==region),[true,true]);
   scenario("scope changed",(d,s)=>s.scope="other",[true,true]);
   scenario("policy removed",d=>d.routing.policies=d.routing.policies.filter(p=>p.country!==country||p.art!==art),[true,true]);
   scenario("source removed",d=>delete d.routing.sources[id],[true,true]);
   scenario("row only stale",d=>{d.proofs=[];d.rows[0].sourceRevision="b".repeat(64)},[false,true]);
   scenario("row unknown provenance",d=>{d.proofs=[];delete d.rows[0].sourceId},[false,true]);
   scenario("row scope mismatch",d=>{d.proofs=[];d.rows[0].sourceScope="other"},[false,true]);
   scenario("row crosses unsupported year",d=>{d.proofs=[];d.rows[0].bis="2029-01-03"},[false,true]);
   scenario("row wrong region",d=>{d.proofs=[];d.rows[0].regions=["XX-XX"];d.rows[0].region="XX-XX"},[false,true]);
   scenario("unrelated public row",d=>{d.proofs=[];d.rows=[{country,art:"public-holiday"}]},[false,false]);
   scenario("failed receipt",d=>d.proofs[0].status="failed",[true,false]);
   scenario("school disabled",d=>{d.ferien=false;d.rows=[];d.proofs[0].status="failed"},[false,false]);
   scenario("selection differs",d=>{d.ortPasst=false;d.rows=[];d.proofs[0].status="failed"},[false,false]);
  }
  function execute(raw,d){
   const code=raw.slice(raw.indexOf("    const offeneFeiertage"),raw.indexOf("    const hinweis ="));
   const fn=new Function("d",`const holidaySourceRouting=d.routing, LAENDER=[{code:d.country,regionen:[[d.region,"test"]]}], _=x=>x, uebersetzt=x=>x;
const DATEN={feiertage:d.rows}, abruf={land:d.country,region:d.region,jahre:[d.year],ferien:d.ferien,alleRegionen:false,quellen:d.proofs,offeneFeiertagsJahre:[]},ortPasst=d.ortPasst,o={ferien:d.ferien},offen=[];
const feiertagLand=f=>f.country,feiertagPasstZurAuswahl=()=>true,feiertagRegionen=f=>f.regions||[],feiertagRegionsformGueltig=()=>true,gueltigesISO=v=>typeof v==="string"&&/^\\d{4}-\\d{2}-\\d{2}$/.test(v);
${f.funcs}
${code}
return [hinweise.some(x=>x.startsWith("Source:")),unbekannteQuellen>0];`);
   const old=JSON.stringify(d),out=fn(d);if(JSON.stringify(d)!==old)throw Error("mutated fixture");return out;
  }
  const log=cases.map(c=>{const before=execute(f.raw,c.data),after=execute(f.after,c.data);return {case:c.name,expected:c.expected,before,after,beforePass:JSON.stringify(before)===JSON.stringify(c.expected),afterPass:JSON.stringify(after)===JSON.stringify(c.expected)}});
  results.push({path:f.path,total:log.length,before:log.filter(r=>r.beforePass).length,after:log.filter(r=>r.afterPass).length,log});
 }
 return results;
}
const result=run(JSON.parse(fs.readFileSync(require('node:path').join(__dirname,'fixtures.json'),'utf8'))); console.log(JSON.stringify(result,null,2)); if(result.some(r=>r.after!==r.total)) process.exitCode=1;
