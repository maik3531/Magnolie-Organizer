// #192: reproducible isolated lifecycle projection probe (Node.js, existing Git checkout).
// The corresponding test logic was executed on fetched pinned original sources; this CLI wrapper was not separately run.
const {execFileSync}=require("node:child_process");
const assert=require("node:assert/strict");
const refs=[["magnolie-organizer/web/anwendung.js","ccd6987a023b7d330b66b4c17a66f2e0d1394db0","b9bcdc6e1d802b335483b604990741333bbf104c"],["magnolie-organizer/web/anwendung.js","a70e3f2ee2cdaf3480757d9c871b3ac7f060820b","f61b99afa2011f57b0d504378ef008bb3cbe2bd3"],["magnolie-organizer-windows/app/web/anwendung.js","ccd6987a023b7d330b66b4c17a66f2e0d1394db0","abd1aa7af085f2268ada90e60a82e78225d0a7f1"],["magnolie-organizer-windows/app/web/anwendung.js","a70e3f2ee2cdaf3480757d9c871b3ac7f060820b","234660842c215f55f3374da28e3821bf12de8b7f"]];
const output=[];
for(const [path,ref,sha] of refs){
  assert.equal(execFileSync("git",["rev-parse",ref+":"+path],{encoding:"utf8"}).trim(),sha);
  const original=execFileSync("git",["show",ref+":"+path],{encoding:"utf8",maxBuffer:32*1024*1024});
  const a=original.indexOf("  function mcpKdeVerbindungStatus("),b=original.indexOf("  const mcpKdePaarungsLaeufe",a);
  assert.ok(a>=0&&b>a&&original.indexOf("  function mcpKdeVerbindungStatus(",a+1)===-1);
  class ToolError extends Error{constructor(code,msg){super(msg);this.code=code;}}
  const fn=Function("MagnolieMcp",original.slice(a,b)+"\\nreturn mcpKdeVerbindungStatus;".replace("\\n","\n"))({ToolError});
  const fixture=(flag,integration="direct",running=true)=>({ok:true,status:{revision:"a".repeat(64),integration,running,owned_listener:integration==="direct",listening:integration==="direct"?running:null,listen_port:integration==="direct"?1716:null,local_id:null,local_fingerprint:null,error_present:false,capabilities:{refresh:true,pairing:integration==="direct",remove:false,receive_preferences:flag},peers:[],candidates:[],pending:[]}});
  const checks=[];
  for(const [name,flag,mode,running] of [["direct_on",true,"direct",true],["direct_off",false,"direct",true],["direct_stopped",true,"direct",false],["system_off",false,"system",true]]){
    const result=fn(fixture(flag,mode,running));assert.equal(result.capabilities.receive_preferences,flag);assert.equal(result.running,running);assert.ok(!("receive" in result)&&!("persisted" in result));checks.push([name,true]);
  }
  for(const [name,flag] of [["null",null],["string","true"],["number",1],["missing",undefined]]){assert.throws(()=>fn(fixture(flag)),{code:"invalid_result"});checks.push([name,true]);}
  for(const code of ["unsupported_feature","native_unavailable"]){assert.throws(()=>fn({ok:false,code}),{code});checks.push([code==="unsupported_feature"?"explicit_unsupported":"explicit_unavailable",true]);}
  output.push({path,ref,sha,checks});
}
console.log(JSON.stringify(output,null,2));
