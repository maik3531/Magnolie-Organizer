// Controlled, read-only status-method checks. No native device or external calls.
async function probe(src) {
  const start=src.indexOf("  function mcpKdeVerbindungStatus("),end=src.indexOf("  function mcpKdeVerbindungWerkzeuge(",start);
  if(start<0||end<=start)throw Error("source boundary");
  class ToolError extends Error{constructor(code,msg){super(msg);this.code=code}}
  const outcomes={};
  const H="a".repeat(64),id="c".repeat(48),target="fixture";
  const pending={id:target,name:"Fixture",fingerprint:H,attempt_id:"fixture-attempt",code:"00000000",expires_ms:1900000000000,local_confirmed:false,remote_confirmed:false};
  const snapshot={revision:H,integration:"direct",running:true,owned_listener:true,listening:true,listen_port:1716,local_id:"fixture-local",local_fingerprint:H,error_present:false,capabilities:{refresh:true,pairing:true,remove:true,receive_preferences:false},peers:[],candidates:[],pending:[pending]};
  const peer={id:target,name:"Fixture",fingerprint:H,paired:true,reachable:false,type:"phone"};
  const status=(l,r,revision)=>({...snapshot,revision:revision.repeat(64),pending:[{...pending,local_confirmed:l,remote_confirmed:r}]});
  const setup=()=>{
    const reads=[],owner={};
    const m=new Function("MagnolieMcp","mcpNativeAufruf","kopie",src.slice(start,end)+"\nreturn {jobs:mcpKdePaarungsLaeufe, tools:mcpKdePaarungsWerkzeuge};")({ToolError},()=>new Promise(resolve=>reads.push(resolve)),v=>JSON.parse(JSON.stringify(v)));
    m.jobs.set(id,{id,owner,action:"begin",phase:"pending",error:"none",unknown:false,state:snapshot,target,attempt:pending.attempt_id,fingerprint:H,observedAttempt:pending,expires:Date.now()+10000,controller:{abort(){}}});
    const tool=m.tools(owner).find(x=>x.name==="organizer_kde_pairing_status");
    return {read:()=>tool.call({operation_id:id},{}),reply:(i,s)=>reads[i]({ok:true,status:s}),reads};
  };
  async function check(name,fn){try{outcomes[name]={pass:!!await fn()}}catch(e){outcomes[name]={pass:false,error:String(e)}}}
  await check("three_reads_reverse_progress",async()=>{const t=setup(),a=t.read(),b=t.read(),c=t.read();t.reply(2,status(true,true,"d"));const newest=await c;t.reply(1,status(true,false,"b"));const middle=await b;t.reply(0,status(false,false,"a"));const oldest=await a;return newest.state.revision==="d".repeat(64)&&newest.phase==="pending"&&JSON.stringify(newest)===JSON.stringify(middle)&&JSON.stringify(newest)===JSON.stringify(oldest)});
  await check("incomparable_then_complete",async()=>{const t=setup(),a=t.read(),b=t.read(),c=t.read();t.reply(0,status(true,false,"b"));const first=await a;t.reply(1,status(false,true,"c"));const second=await b;t.reply(2,status(true,true,"d"));const last=await c;return first.state.pending[0].local_confirmed&&!first.state.pending[0].remote_confirmed&&JSON.stringify(first)===JSON.stringify(second)&&last.state.pending[0].local_confirmed&&last.state.pending[0].remote_confirmed&&last.state.revision==="d".repeat(64)&&last.phase==="pending"});
  await check("terminal_followed_by_two_old_reads",async()=>{const t=setup(),a=t.read(),b=t.read(),c=t.read();t.reply(2,{...snapshot,revision:"d".repeat(64),pending:[],peers:[peer]});const last=await c;t.reply(0,status(false,false,"a"));const first=await a;t.reply(1,status(true,true,"b"));const middle=await b;return last.phase==="paired"&&last.paired_verified===true&&JSON.stringify(first)===JSON.stringify(last)&&JSON.stringify(middle)===JSON.stringify(last)});
  await check("sequential_fresh_snapshot",async()=>{const t=setup(),a=t.read();t.reply(0,status(true,true,"b"));const first=await a;const b=t.read();t.reply(1,status(true,true,"c"));const second=await b;return first.phase==="pending"&&second.phase==="pending"&&first.state.revision==="b".repeat(64)&&second.state.revision==="c".repeat(64)&&second.state.pending[0].local_confirmed&&second.state.pending[0].remote_confirmed});
  return outcomes;
}
if(require.main===module){const fs=require('node:fs');(async()=>{for(const path of process.argv.slice(2)){const result=await probe(fs.readFileSync(path,'utf8'));console.log(JSON.stringify({path,result}));}})().catch(e=>{console.error(e);process.exitCode=1;});}
