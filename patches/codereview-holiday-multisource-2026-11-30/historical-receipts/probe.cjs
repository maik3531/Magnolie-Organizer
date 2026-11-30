const fs=require('node:fs');
const path=require('node:path');
const oldBlock="      const source = kalenderQuelle(item.sourceId), rule = kalenderQuellenRegel(item.country, item.art);\n      if (!source || !rule?.sources?.includes(item.sourceId) || source.country !== item.country || source.art !== item.art ||\n        source.scope !== item.scope || !targets.has(item.region) && (source.requiresRegion || item.region !== \"\")) continue;";
const newBlock="      const source = kalenderQuelle(item.sourceId), rule = kalenderQuellenRegel(item.country, item.art);\n      if (aktuell) {\n        if (!source || !rule?.sources?.includes(item.sourceId) || source.country !== item.country || source.art !== item.art ||\n          source.scope !== item.scope || !targets.has(item.region) && (source.requiresRegion || item.region !== \"\")) continue;\n      } else {\n        // Persisted receipts are historical display evidence, not current import authority.\n        // Keep their original source/scope even after a policy or source is withdrawn.\n        const id = v => typeof v === \"string\" && /^[A-Za-z0-9._:-]{1,128}$/.test(v);\n        if (!id(item.sourceId) || !id(item.scope) || !targets.has(item.region) && item.region !== \"\") continue;\n      }";
function run(fixtures,oldBlock,newBlock){
 const result=[];
 for(const f of fixtures){
  const logs=[];
  if(!f.funcs.includes(oldBlock)||f.funcs.replace(oldBlock,newBlock).replace(newBlock,oldBlock)!==f.funcs)throw Error("text roundtrip");
  for(const [id,src] of Object.entries(f.routing.sources)){
   const country=src.country,region=src.regions[0],year=2027,art=src.art;
   const proof={country,region,art,year,sourceId:id,sourceRevision:src.revision,scope:src.scope,status:"verified"};
   const cases=[];
   function add(name,mutate,historical,current,warn){const d={routing:JSON.parse(JSON.stringify(f.routing)),proofs:[{...proof}],country,region,year,ferien:true,alleRegionen:false};mutate(d,d.routing.sources[id]);cases.push({name,d,expected:[historical,current,warn]});}
   add("valid",()=>{},1,1,false);
   add("removed source",d=>delete d.routing.sources[id],1,0,true);
   add("removed policy",d=>d.routing.policies=d.routing.policies.filter(p=>p.country!==country||p.art!==art),1,0,true);
   add("removed source from policy",d=>{d.routing.policies.find(p=>p.country===country&&p.art===art).sources=[]},1,0,true);
   add("scope changed",(d,s)=>s.scope="new-scope",1,0,true);
   add("source country changed",(d,s)=>s.country="XX",1,0,true);
   add("source art changed",(d,s)=>s.art="public-holiday",1,0,true);
   add("revision changed",(d,s)=>s.revision="a".repeat(64),1,0,true);
   add("blocked",(d,s)=>s.status="blocked",1,0,true);
   add("retired",(d,s)=>s.status="retired",1,0,true);
   add("unverified",(d,s)=>s.status="unverified",1,0,true);
   add("withdrawn year",(d,s)=>s.years=s.years.filter(x=>x!==year),1,0,true);
   add("withdrawn region",(d,s)=>s.regions=s.regions.filter(x=>x!==region),1,0,true);
   add("historical national proof",d=>d.proofs[0].region="",1,0,true);
   add("wrong country",d=>d.proofs[0].country="XX",0,0,false);
   add("wrong region",d=>d.proofs[0].region="XX-XX",0,0,false);
   add("wrong year",d=>d.proofs[0].year=2029,0,0,false);
   add("invalid revision",d=>d.proofs[0].sourceRevision="bad",0,0,false);
   add("invalid source identifier",d=>d.proofs[0].sourceId="<bad>",0,0,false);
   add("invalid scope",d=>d.proofs[0].scope="x y",0,0,false);
   add("missing scope",d=>delete d.proofs[0].scope,0,0,false);
   add("unknown status",d=>d.proofs[0].status="maybe",0,0,false);
   add("school disabled",d=>d.ferien=false,0,0,false);
   add("duplicate",d=>d.proofs.push({...proof}),1,1,false);
   add("failed live receipt",d=>d.proofs[0].status="failed",1,1,true);
   add("unavailable retired source",d=>{d.routing.sources[id].status="retired";d.proofs[0].status="unavailable"},1,1,true);
   for(const c of cases){
    function execute(funcs,d){
     const code=f.after.slice(f.after.indexOf("    const offeneFeiertage"),f.after.indexOf("    const hinweis ="));
     const fn=new Function("d",`const holidaySourceRouting=d.routing, LAENDER=[{code:d.country,regionen:[[d.region,"test"]]}], _=x=>x, uebersetzt=x=>x;
const DATEN={feiertage:[]}, request={land:d.country,region:d.region,jahre:[d.year],ferien:d.ferien,alleRegionen:d.alleRegionen,offeneFeiertagsJahre:[]},ortPasst=true,o={ferien:d.ferien},offen=[];
const feiertagLand=f=>f.country,feiertagPasstZurAuswahl=()=>true,feiertagRegionen=f=>f.regions||[],feiertagRegionsformGueltig=()=>true,gueltigesISO=v=>typeof v==="string"&&/^\\d{4}-\\d{2}-\\d{2}$/.test(v);
${funcs}
const historical=normalisiereFeiertagsQuellenNachweise(d.proofs,request);
const current=normalisiereFeiertagsQuellenNachweise(d.proofs,request,true);
const abruf={...request,quellen:historical};
${code}
return {summary:[historical.length,current.length,hinweise.some(x=>x.startsWith("Source:"))],historical,current};`);
     const snap=JSON.stringify(d),out=fn(d);if(JSON.stringify(d)!==snap)throw Error("input changed");return out;
    }
    const before=execute(f.funcs,c.d),after=execute(f.funcs.replace(oldBlock,newBlock),c.d);
    const currentUnchanged=JSON.stringify(before.current)===JSON.stringify(after.current);
    const historicalExact=after.historical.every(x=>c.d.proofs.some(p=>Object.keys(x).every(k=>x[k]===p[k])));
    logs.push({case:id+":"+c.name,expected:c.expected,before:before.summary,after:after.summary,beforePass:JSON.stringify(before.summary)===JSON.stringify(c.expected),afterPass:JSON.stringify(after.summary)===JSON.stringify(c.expected),currentUnchanged,historicalExact});
   }
  }
  result.push({path:f.path,total:logs.length,before:logs.filter(x=>x.beforePass).length,after:logs.filter(x=>x.afterPass).length,currentUnchanged:logs.filter(x=>x.currentUnchanged).length,historicalExact:logs.filter(x=>x.historicalExact).length,logs});
 }
 return result;
}
const result=run(JSON.parse(fs.readFileSync(path.join(__dirname,'../source-revocation-display/fixtures.json'),'utf8')),oldBlock,newBlock);
console.log(JSON.stringify(result,null,2));
if(result.some(x=>x.after!==x.total||x.currentUnchanged!==x.total||x.historicalExact!==x.total))process.exitCode=1;
