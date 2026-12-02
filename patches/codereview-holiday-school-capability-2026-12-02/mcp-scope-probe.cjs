const fs = require('node:fs');
function extract(source,name) {
  const start=source.indexOf("  function "+name+"("), end=source.indexOf("\n  }",start);
  if(start<0||end<0) throw Error("missing "+name);
  return source.slice(start,end+4);
}
async function exercise(source,after) {
  const names=["feiertagsAbrufDaten","effektiveFeiertagsAuswahl","mcpFeiertagWerkzeuge"];if(after) names.push("feiertagsAntwortScopePasst");
  const code=names.map(n=>extract(source,n)).join("\n");
  const make=new Function(code+"\n"+`
    let holidaySchoolScopesV1=true, holidayHostEpoch=1, initialisiert=true, gesperrt=false, feiertageLaufen=false, gen=0;
    const key={version:1,country:"PL",region:"PL-LB",scope:"general-public-school"};
    const regionen=[["PL-LB","Lubuskie"]], land={code:"PL",regionen}, LAENDER=[land], ort={land:"PL",region:"PL-LB",alleRegionen:false,ferien:true,schulbereichAuswahl:key};
    const DATEN={einstellungen:{ort},feiertage:[]}, letzteSchulferienAbrufe=new WeakMap(), Bruecke={vorhanden:true};
    const schulferienOhneRegion=()=>false, schulbereichAbrufKompatibel=o=>!o.ferien||!Object.hasOwn(o,"schulbereichAuswahl")||o.schulbereichAuswahl?.scope===key.scope;
    const mcpEditorPruefen=()=>{}, feiertagsAuswahlGeneration=()=>gen, kopie=v=>JSON.parse(JSON.stringify(v));
    const personalSyncHash=async()=>"revision", mcpSchreiben=async(signal,fn)=>fn();
    const MagnolieMcp={ToolError:class extends Error{constructor(code,msg){super(msg);this.code=code}}};
    let sent,imported=null, response=()=>({}), n=0;
    const mcpNativeAufruf=async(cmd,payload,callback,signal,start)=>{sent=payload;const id="id-"+(++n);if(start)start(id);return response(payload,id)};
    const wendeFeiertageDatenAn=(value,request)=>{imported=request;letzteSchulferienAbrufe.set(DATEN,{offeneJahre:[],offeneFeiertagsJahre:[]});return 1};
    return {key,ort,land, build:(correlated=true)=>feiertagsAbrufDaten(ort,land,[2026],correlated),
      capability:v=>{holidaySchoolScopesV1=v}, epoch:()=>{holidayHostEpoch++}, bump:()=>{gen++},
      result:()=>({sent,imported,busy:feiertageLaufen}), reply:fn=>{response=fn}, call:async()=>mcpFeiertagWerkzeuge().find(t=>t.name==="organizer_holidays_retrieve").call({expected_revision:"revision",years:[2026]},{aborted:false})};
  `);
  const outcomes=[], check=async(name,fn)=>{try {outcomes.push([name,!!(await fn())]);}catch(e){outcomes.push([name,false,String(e)]);}};
  const good=(payload,id)=>({requestId:id,jahre:[2026],feiertage:[],...(payload.schoolScopes?{schoolScopes:payload.schoolScopes}: {})});
  const run=async(change,reply)=>{const a=make();if(change)change(a);a.reply((p,id)=>reply?reply(a,p,id):good(p,id));try{return {a,value:await a.call()}}catch(e){return {a,error:e.code||String(e)}}};
  const rejects=async(reply,code="native_operation_failed")=>{const x=await run(null,reply);return x.error===code&&!x.a.result().imported&&!x.a.result().busy};
  await check("builder passes exact v1 key",()=>{const a=make();return JSON.stringify(a.build().schoolScopes)===JSON.stringify([a.key])});
  await check("old host public only without mutating persisted choice",()=>{const a=make();a.capability(false);const p=a.build();return p.ferien===false&&!Object.hasOwn(p,"schoolScopes")&&a.ort.ferien===true});
  await check("legacy choice retains previous request",()=>{const a=make();delete a.ort.schulbereichAuswahl;a.capability(false);const p=a.build();return p.ferien===true&&!Object.hasOwn(p,"schoolScopes")});
  await check("unavailable explicit choice public only",()=>{const a=make();a.ort.schulbereichAuswahl={...a.key,scope:""};return a.build().ferien===false});
  await check("local holidays do not emit scope",()=>{const a=make();a.land.ferienArt="local";const p=a.build();return p.ferien===false&&!Object.hasOwn(p,"schoolScopes")});
  await check("uncorrelated GUI builder unchanged",()=>{const a=make();return a.build(false).ferien===true&&!Object.hasOwn(a.build(false),"schoolScopes")});
  await check("actual MCP sends scope and imports matching reply",async()=>{const x=await run();return x.value?.imported_count===1&&JSON.stringify(x.a.result().sent.schoolScopes)===JSON.stringify([x.a.key])});
  await check("MCP old host public only, school years unconfirmed",async()=>{const x=await run(a=>a.capability(false));return x.value?.imported_count===1&&x.value.unconfirmed_school_holiday_years?.[0]===2026&&x.a.result().imported?.ferien===false&&x.a.ort.ferien===true});
  await check("MCP missing echo rejected",()=>rejects((a,p,id)=>({requestId:id,jahre:[2026],feiertage:[]})));
  await check("MCP wrong echo rejected",()=>rejects((a,p,id)=>({...good(p,id),schoolScopes:[{...a.key,scope:"wrong"}]})));
  await check("MCP wrong ID rejected",()=>rejects((a,p,id)=>({...good(p,id),requestId:"stale"})));
  await check("MCP wrong year rejected",()=>rejects((a,p,id)=>({...good(p,id),jahre:[2027]})));
  await check("MCP reinit epoch rejected",()=>rejects((a,p,id)=>{a.epoch();return good(p,id)},"conflict"));
  await check("MCP selection generation rejected",()=>rejects((a,p,id)=>{a.bump();return good(p,id)},"conflict"));
  await check("MCP wrong school row scope rejected",()=>rejects((a,p,id)=>({...good(p,id),feiertage:[{art:"school-holiday",country:"PL",sourceScope:"wrong"}]})));
  await check("MCP wrong verified proof rejected",()=>rejects((a,p,id)=>({...good(p,id),quellen:[{art:"school-holiday",country:"PL",region:"PL-LB",status:"verified",scope:"wrong"}]})));
  await check("MCP unavailable proof accepted",async()=>{const x=await run(null,(a,p,id)=>({...good(p,id),quellen:[{art:"school-holiday",country:"PL",region:"PL-LB",status:"unavailable",scope:""}]}));return x.value?.imported_count===1});
  return outcomes;
}
(async()=>{const a=await exercise(fs.readFileSync(process.argv[2],'utf8'),false), b=await exercise(fs.readFileSync(process.argv[3],'utf8'),true); console.log(JSON.stringify({before:a,after:b},null,2));if(a.every(x=>x[1])||b.some(x=>!x[1]))process.exitCode=1;})().catch(e=>{console.error(e);process.exitCode=1});
