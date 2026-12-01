import fs from "node:fs";
import assert from "node:assert/strict";
async function run(patch, protocols) {
  const chunks=patch.split(/^diff --git /m).filter(x=>x.startsWith("a/magnolie-organizer/")||x.startsWith("a/magnolie-organizer-windows/"));
  function extract(chunk){const ls=chunk.split("\n"), s=ls.findIndex(x=>x==="+  function mcpFeiertagWerkzeuge() {"),e=ls.findIndex((x,i)=>i>s&&x==="+  }");if(s<0||e<0)throw Error("missing factory");return ls.slice(s,e+1).filter(x=>x.startsWith("+")).map(x=>x.slice(1)).join("\n")}
  if(chunks.length!==2||protocols.length!==2||protocols[0]!==protocols[1]||extract(chunks[0])!==extract(chunks[1]))throw Error("desktop parity mismatch");
  const results=[], schemas=[];
  class ControllerDouble {
    constructor(){const listeners=new Set();this.signal={aborted:false,addEventListener:(type,fn)=>listeners.add(fn),removeEventListener:(type,fn)=>listeners.delete(fn)};this.abort=()=>{this.signal.aborted=true;for(const fn of listeners)fn()}}
  }
  for(let i=0;i<2;i++){
    const platform=i?"Windows":"Linux", win={};
    new Function("window","AbortController",protocols[i])(win,typeof AbortController==="function"?AbortController:ControllerDouble);
    const mcp=win.MagnolieMcp, R="a".repeat(64), rev={expected_revision:R};
    const argsLog=[], auth=[], saves=[];
    const book={einstellungen:{ort:{land:"PL",region:"PL-02",ferien:false}},feiertage:[]};
    const profiles=[{version:1,country:"PL",region:"PL-02",scope:"general-public-school"}];
    const deps={
      DATEN:book, LAENDER:[{code:"PL"},{code:"CZ"},{code:"DE"}], feiertageLaufen:false,
      MagnolieMcp:mcp, personalSyncHash:async()=>R, mcpEditorPruefen:()=>{},
      feiertagsAuswahlGeneration:()=>0, kopie:x=>JSON.parse(JSON.stringify(x)),
      expliziteSchulbereiche:()=>profiles,
      mcpSchreiben:async(signal,fn)=>{const v=await fn();saves.push(v);return {...v,persisted:true}},
      wendeOrtAuswahlDatenAn:v=>{argsLog.push(v);return v.schulbereich===undefined||["general-public-school","general-school-calendar"].includes(v.schulbereich)}
    };
    const tools=new Function(...Object.keys(deps),extract(chunks[i])+"\nreturn mcpFeiertagWerkzeuge();")(...Object.values(deps));
    const schema=tools.find(t=>t.name==="organizer_holidays_settings_update").inputSchema;
    schemas.push(schema);
    const cases=[["PL scope only",{...rev,school_scope:"general-public-school"},true],["CZ scope only",{...rev,school_scope:"general-school-calendar"},true],["old country",{...rev,country:"DE"},true],["old region",{...rev,region:"DE-SN"},true],["old all regions",{...rev,all_regions:false},true],["old public visibility",{...rev,public_holidays:false},true],["old school inclusion",{...rev,school_holidays:false},true],["combined",{...rev,country:"PL",region:"PL-02",school_scope:"general-public-school",school_holidays:false},true],["128 ASCII",{...rev,school_scope:"a".repeat(128)},true],["semantic check deferred",{...rev,school_scope:"unknown.profile:1"},true],["missing revision",{school_scope:"general-public-school"},false],["bad revision",{expected_revision:"bad",school_scope:"general-public-school"},false],["no mutation",rev,false],["empty",{...rev,school_scope:""},false],["null",{...rev,school_scope:null},false],["number",{...rev,school_scope:1},false],["object",{...rev,school_scope:{}},false],["array",{...rev,school_scope:["general-public-school"]},false],["129 ASCII",{...rev,school_scope:"a".repeat(129)},false],["spaces",{...rev,school_scope:"general public"},false],["newline",{...rev,school_scope:"general-public-school\n"},false],["unicode",{...rev,school_scope:"Schüler"},false],["slash",{...rev,school_scope:"x/y"},false],["unknown extra",{...rev,school_scope:"general-public-school",extra:true},false],["wrong school flag",{...rev,school_scope:"general-public-school",school_holidays:"false"},false],["prototype key",JSON.parse('{"expected_revision":"'+R+'","school_scope":"x","__proto__":{}}'),false]];
    const add=(name,pass)=>results.push({platform,name,pass:!!pass});
    for(const [name,value,expected] of cases){let accepted=true,code;try{mcp.validate(value,schema)}catch(e){accepted=false;code=e.code}add("validate "+name,accepted===expected&&(accepted||code===-32602))}
    const session=mcp.createSession({tools,serverInfo:{name:"test",version:"1"},authorize:async(name,a)=>{auth.push(name)}});
    let id=0;const req=(method,params)=>session.dispatch({jsonrpc:"2.0",id:++id,method,params});
    const init=await req("initialize",{protocolVersion:"2025-11-25",capabilities:{},clientInfo:{name:"scope-test",version:"1"}});
    add("initialize",init.result?.protocolVersion==="2025-11-25");
    await session.dispatch({jsonrpc:"2.0",method:"notifications/initialized"});
    const list=await req("tools/list",{}); const descriptor=list.result?.tools.find(t=>t.name==="organizer_holidays_settings_update");
    add("listed exact input schema",JSON.stringify(descriptor?.inputSchema)===JSON.stringify(schema));
    const read=await req("tools/call",{name:"organizer_holidays_read",arguments:{}});
    add("read forwards scope list and revision",JSON.stringify(read.result?.structuredContent?.school_scopes)===JSON.stringify(profiles)&&read.result?.structuredContent?.revision===R);
    for(const [name,value,expected] of cases){
      const before=[auth.length,argsLog.length,saves.length];
      const reply=await req("tools/call",{name:"organizer_holidays_settings_update",arguments:value});
      if(!expected)add("dispatch "+name,reply.error?.code===-32602&&auth.length===before[0]&&argsLog.length===before[1]&&saves.length===before[2]);
      else {
        const reject=value.school_scope!==undefined&&!["general-public-school","general-school-calendar"].includes(value.school_scope);
        const called=argsLog.at(-1), forwarded=called?.schulbereich===value.school_scope&&called?.land===value.country&&called?.region===value.region&&called?.ferien===value.school_holidays&&called?.feiertage===value.public_holidays&&called?.alleRegionen===value.all_regions;
        add("dispatch "+name,argsLog.length===before[1]+1&&auth.length===before[0]+(reject?1:2)&&forwarded&&(reject?reply.result?.isError===true&&reply.result?.structuredContent?.code==="invalid_selection"&&saves.length===before[2]:reply.result?.isError===false&&reply.result?.structuredContent?.persisted===true&&saves.length===before[2]+1));
      }
    }
    const before=argsLog.length;
    const stale=await req("tools/call",{name:"organizer_holidays_settings_update",arguments:{expected_revision:"b".repeat(64),school_scope:"general-public-school"}});
    add("stale revision stops before setter",stale.result?.structuredContent?.code==="conflict"&&argsLog.length===before);
    session.close();
  }
  if(JSON.stringify(schemas[0])!==JSON.stringify(schemas[1]))throw Error("schema parity mismatch");
  return results;
}
const [patchFile,linuxFile,windowsFile]=process.argv.slice(2);
assert.ok(patchFile && linuxFile && windowsFile,"Pass explicit-scope patch, Linux and Windows mcp-protocol.js");
const results=await run(fs.readFileSync(patchFile,"utf8"),[fs.readFileSync(linuxFile,"utf8"),fs.readFileSync(windowsFile,"utf8")]);
console.log(JSON.stringify(results,null,2));
assert.ok(results.every(x=>x.pass));
