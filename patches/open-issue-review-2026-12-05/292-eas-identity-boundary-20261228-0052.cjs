"use strict";
async function probe(source) {
 const tail="connect().catch(() => setTimeout(connect, 30000));";
 if(source.split(tail).length!==2 || !source.trimEnd().endsWith(tail)) throw Error("Unexpected entrypoint");
 const results=[];
 const profile="12345678-1234-4234-8234-123456789abc";
 const folders=["personal-ms","office365"].flatMap(account_id=>["contacts","calendars"].map(kind=>({protocol:1,version:1,account_id,folder_id:kind,kind,name:account_id+" "+kind,source_identity:String(1+2*["personal-ms","office365"].indexOf(account_id)+["contacts","calendars"].indexOf(kind)).repeat(64),revision:String(5+2*["personal-ms","office365"].indexOf(account_id)+["contacts","calendars"].indexOf(kind)).repeat(64),selected:false,target_id:null,provider_sync_confirmed:false})));
 let listener, pending, failure=false, requests=[], native=[], responsePort;
 const port={onMessage:{addListener(fn){listener=fn}},onDisconnect:{addListener(){}},postMessage(msg){pending(msg)},disconnect(){throw Error("unexpected disconnect")}};
 const browser={magnolie:{async request(msg){native.push(msg); if(msg.op==="environment")return {managed:true,probe:false}; if(msg.op==="managed-source-scope")return {profile_id:profile}; if(msg.op==="sources")return {sources:[]}; throw Error("unexpected native operation");}},runtime:{connectNative(name){responsePort=name;return port},async sendMessage(provider,msg){requests.push({provider,...msg}); if(failure) throw Error("synthetic offline"); if(msg.op==="source-folder-list")return {protocol:1,version:1,complete:true,folders};const f=folders.find(f=>f.account_id===msg.accountId&&f.folder_id===msg.folderId); if(!f)throw Error("unknown synthetic folder");const {name,...row}=f; if(msg.op==="source-folder-inspect")return {...row,state:"current"}; if(msg.op==="source-folder-prepare")return {...row,state:"prepared",token:profile}; if(msg.op==="source-folder-enable")return {...row,state:"selected",selected:true,revision:"f"+f.revision.slice(1),target_id:"local-"+f.account_id+"-"+f.kind};throw Error("unexpected op");}}};
 await Function("browser","setTimeout","clearTimeout",source.replace(tail,"return connect();"))(browser,()=>1,()=>{});
 let seq=0;
 async function check(name,op,extra,verify){const id=(++seq).toString(16).padStart(32,"0");let start=requests.length,nstart=native.length;const reply=await new Promise(resolve=>{pending=resolve;listener({version:1,id,op,...extra})});let ok=false;try{ok=reply.id===id&&reply.version===1&&verify(reply,requests.slice(start),native.slice(nstart));}catch(e){} results.push({name,pass:!!ok});}
 const scopeOk=n=>n.length===2&&n.every(x=>x.op==="managed-source-scope");
 const one=(req,op)=>req.length===1&&req[0].provider==="tbsync@jobisoft.de"&&req[0].op===op;
 await check("catalog four folders","eas-source-list",{},(x,q,n)=>x.ok===true&&x.profile_id===profile&&x.complete===true&&x.folders.length===4&&new Set(x.folders.map(f=>f.source_identity)).size===4&&new Set(x.folders.map(f=>f.revision)).size===4&&x.folders.every(f=>f.provider_sync_confirmed===false)&&one(q,"source-folder-list")&&scopeOk(n)&&responsePort==="org.magnolie.accounts");
 for(const f of folders){let extra={account_id:f.account_id,folder_id:f.folder_id};for(const [op,state] of [["inspect","current"],["prepare","prepared"],["enable","selected"]]){let args=op==="enable"?{...extra,token:profile,revision:f.revision}:extra;await check(f.account_id+" "+f.kind+" "+op,"eas-source-"+op,args,(x,q,n)=>x.ok===true&&x.profile_id===profile&&x.account_id===f.account_id&&x.folder_id===f.folder_id&&x.kind===f.kind&&x.source_identity===f.source_identity&&x.revision===(op==="enable"?"f"+f.revision.slice(1):f.revision)&&x.state===state&&x.provider_sync_confirmed===false&&one(q,"source-folder-"+op)&&q[0].accountId===f.account_id&&q[0].folderId===f.folder_id&&scopeOk(n)&&(op!=="enable"||x.target_id==="local-"+f.account_id+"-"+f.kind));}}
 failure=true;await check("provider offline not empty catalog","eas-source-list",{},(x,q,n)=>x.ok===false&&!Object.hasOwn(x,"folders")&&one(q,"source-folder-list")&&n.length===1);
 failure=false;await check("catalog after reconnect simulation","eas-source-list",{},(x,q,n)=>x.ok===true&&x.folders.length===4&&one(q,"source-folder-list")&&scopeOk(n));
 await check("ordinary source listing remains separate","sources",{},(x,q,n)=>x.ok===true&&Array.isArray(x.sources)&&q.length===0&&n.length===1&&n[0].op==="sources");
 return results;
}
module.exports=probe;
if(require.main===module) (async()=>{const r=await probe(require('node:fs').readFileSync(process.argv[2],'utf8'));console.log(JSON.stringify(r,null,2));if(r.some(x=>!x.pass))process.exitCode=1;})().catch(e=>{console.error(e);process.exitCode=1;});
