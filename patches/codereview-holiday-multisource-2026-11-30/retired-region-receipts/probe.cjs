// Standalone V8 host regression for the bound source extracts.
const run = function run(fixtures){
 const results=[],clone=x=>JSON.parse(JSON.stringify(x));
 for(const f of fixtures){
  const cases=[],baseCountries=Object.values(f.routing.sources).reduce((acc,s)=>{let land=acc.find(x=>x.code===s.country);if(!land){land={code:s.country,regionen:[],allowAllRegions:false};acc.push(land)} for(const r of s.regions||[])if(!land.regionen.some(x=>x[0]===r))land.regionen.push([r,r]);return acc;},[]);
  function host(version,registry,countries){
    return new Function("LAENDER","holidaySourceRouting","schulferienOhneRegion",f.helpers+"\n"+(version==="before"?f.outer:f.after)+"\nreturn {normalize:normalisiereFeiertagsAbrufNachweis,load:or=>{const o={};\n"+(version==="before"?f.call:f.callAfter)+"\nreturn o.abrufNachweis??null;}};")(countries,registry,()=>false);
  }
  for(const src of Object.values(f.routing.sources).filter(x=>x.art==="school-holiday"&&x.status==="verified")){
    const id=Object.keys(f.routing.sources).find(k=>f.routing.sources[k]===src),region=src.regions[0],year=src.years[0];
    const proof={country:src.country,region,art:src.art,year,sourceId:id,sourceRevision:src.revision,status:"verified",scope:src.scope};
    const value={land:src.country,region,ferien:true,alleRegionen:false,jahre:[year],offeneJahre:[year],offeneFeiertagsJahre:[],quellen:[proof]};
    const retired=clone(baseCountries);retired.find(x=>x.code===src.country).regionen=retired.find(x=>x.code===src.country).regionen.filter(x=>x[0]!==region);
    const revoked=clone(f.routing);delete revoked.sources[id];revoked.policies=revoked.policies.filter(x=>!(x.country===src.country&&x.art===src.art));
    const add=(name,v,c,r,expect,retiredOnly=false)=>{
      const before=host("before",r,c),after=host("after",r,c),original=JSON.stringify(v),reg=JSON.stringify(r),land=JSON.stringify(c);
      const b=before.load({abrufNachweis:clone(v)}),a=after.load({abrufNachweis:clone(v)}),bstrict=before.normalize(clone(v)),astrict=after.normalize(clone(v));
      const expected=expect==="same"?b:expect,repeat=a===null?null:after.load({abrufNachweis:clone(a)}),eq=(x,y)=>JSON.stringify(x)===JSON.stringify(y);
      cases.push({name:src.country+":"+name,before:eq(b,expected),after:eq(a,expected),repeat:eq(repeat,a),strict:eq(bstrict,astrict),unchanged:original===JSON.stringify(v)&&reg===JSON.stringify(r)&&land===JSON.stringify(c),retiredStrict:!retiredOnly||astrict===null});
    };
    add("ordinary current",value,baseCountries,f.routing,value);
    add("removed exact region",value,retired,f.routing,value,true);
    add("removed region and source",value,retired,revoked,value,true);
    add("removed region and source, failed receipt",{...value,quellen:[{...proof,status:"failed"}]},retired,revoked,{...value,quellen:[{...proof,status:"failed"}]},true);
    add("removed source, still valid region",value,baseCountries,revoked,value);
    add("retired region no receipt",{...value,quellen:[]},retired,f.routing,null,true);
    add("retired region national receipt only",{...value,quellen:[{...proof,region:""}]},retired,f.routing,null,true);
    add("retired region wrong year",{...value,quellen:[{...proof,year:year+1}]},retired,f.routing,null,true);
    add("retired region wrong country",{...value,quellen:[{...proof,country:"ZZ"}]},retired,f.routing,null,true);
    add("retired region foreign region",{...value,region:"ZZ-TEST",quellen:[{...proof,region:"ZZ-TEST"}]},retired,f.routing,null,true);
    add("retired region malformed",{...value,region:src.country+"-BAD/REGION",quellen:[{...proof,region:src.country+"-BAD/REGION"}]},retired,f.routing,null,true);
    add("retired all regions",{...value,alleRegionen:true},retired,f.routing,null,true);
    add("retired unknown country",{...value,land:"ZZ",region:"ZZ-TEST",quellen:[{...proof,country:"ZZ",region:"ZZ-TEST"}]},retired,f.routing,null,true);
    add("retired school opted out",{...value,ferien:false},retired,f.routing,null,true);
    add("retired duplicate years",{...value,jahre:[year,year]},retired,f.routing,null,true);
    add("retired malformed source revision",{...value,quellen:[{...proof,sourceRevision:"bad"}]},retired,f.routing,null,true);
    add("retired wrong receipt scope syntax",{...value,quellen:[{...proof,scope:"bad/"}]},retired,f.routing,null,true);
    add("current no source proof",{...value,quellen:[]},baseCountries,f.routing,{...value,quellen:[]});
  }
  results.push({path:f.path,total:cases.length,before:cases.filter(c=>c.before).length,after:cases.filter(c=>c.after).length,repeat:cases.filter(c=>c.repeat).length,strict:cases.filter(c=>c.strict).length,unchanged:cases.filter(c=>c.unchanged).length,retiredStrict:cases.filter(c=>c.retiredStrict).length,failed:cases.filter(c=>!c.after||!c.repeat||!c.strict||!c.unchanged||!c.retiredStrict),cases});
 }
 return results;
};
const results=run(require("./fixture.json")); console.log(JSON.stringify(results,null,2)); if(results.some(r=>r.total!==36||r.after!==36||r.failed.length)) process.exitCode=1;
