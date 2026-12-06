// Synthetic capability boundary checks; run with Node and two original files at the documented pin.
// node 64-provider-probe.cjs tbsync-managed.mjs api.js
const fs=require("node:fs");
const crypto=require("node:crypto");
async function probe(eas,google){
  const results=[]; const check=(name,pass)=>results.push({name,pass:!!pass});
  {
    let listener, mutations=0; const account={accountId:"synthetic",provider:"eas",enabled:true,custom:{user:"synthetic@example.invalid",server:"https://example.invalid",servertype:"office365"}}; const rows=[{folderId:"task",targetType:"tasks",displayName:"Tasks",selected:true,targetID:"local-task"},{folderId:"contacts",targetType:"contacts",displayName:"Contacts",selected:false,targetID:null}];const accounts={list:async()=>[account],get:async()=>account};const folders={listForAccount:async()=>rows};const ui={invokeRpc:async()=>{mutations++;throw Error("unexpected mutation")}};const isProviderConnected=()=>true;const browser={runtime:{onMessageExternal:{addListener:f=>listener=f}}};
    eval(eas.replace(/^import .*;\r?\n/gm,""));
    const caller={id:"magnolie-bridge@magnolie-organizer.org"};const call=(op,extra={})=>listener({protocol:1,op,...extra},caller);const s=await call("status");check("EAS provider ready",s.ready===true);check("selected task folder visible in status",s.accounts[0].folders[0].type==="tasks"&&s.accounts[0].folders[0].selected===true);check("task capability remains false despite selected folder",s.tasks.available===false);
    for(const op of ["source-folder-inspect","source-folder-prepare"]){let error;try{await call(op,{accountId:"synthetic",folderId:"task"})}catch(e){error=e.message}check(op+" rejects unsupported task",error==="source_folder_unavailable");}
    rows.splice(1,1);const list=await call("source-folder-list");check("catalog does not advertise task-only folder",list.complete===true&&list.folders.length===0);check("unknown caller cannot query",listener({protocol:1,op:"status"},{id:"foreign"})===undefined);check("no mutation",mutations===0);
  }
  {
    const book={dirType:1,getStringValue:k=>k==="carddav.url"?"https://www.googleapis.com/carddav/example":"synthetic@example.invalid"};const calRow={type:"caldav",uri:{spec:"https://apidata.googleusercontent.com/caldav/example"},getProperty:k=>k==="username"?"synthetic@example.invalid":false};const MailServices={ab:{directories:[book]}};const cal={manager:{getCalendars:()=>[calRow]}};const Services={prefs:{getBoolPref:()=>false,getStringPref:(_k,d)=>d},env:{get:()=>""}};const Ci={nsIAbManager:{CARDDAV_DIRECTORY_TYPE:1}};const ChromeUtils={importESModule:p=>p.includes("ExtensionCommon")?{ExtensionCommon:{ExtensionAPI:class{}}}:p.includes("XPCOMUtils")?{XPCOMUtils:{defineLazyGlobalGetters(){}}}:p.includes("MailServices")?{MailServices}:p.includes("calUtils")?{cal}:p.includes("CardDAVDirectory")?{CardDAVDirectory:{}}:{CalDavGenericRequest:class{}}};const PathUtils={profileDir:"synthetic"};
    const api=eval(google+"\nnew magnolie().getAPI().magnolie;");
    const s=await api.request({version:1,id:"a".repeat(32),op:"status"});check("Google account recognized",s.google.accounts[0]==="synthetic@example.invalid");check("account enabled",s.google.details[0].enabled===true);check("Google Tasks remains unavailable",s.google.tasks.available===false&&s.google.tasks.transport==="google-tasks");let err;try{await api.request({version:2,id:"a".repeat(32),op:"status"})}catch(e){err=e.message};check("invalid protocol rejected",err==="protocol");
  }
  return results;
}
(async()=>{const files=process.argv.slice(2);if(files.length!==2)throw Error("two pinned files required");const bytes=files.map(f=>fs.readFileSync(f));const hashes=bytes.map(b=>crypto.createHash("sha1").update("blob "+b.length+"\0").update(b).digest("hex"));if(JSON.stringify(hashes)!==JSON.stringify(["b4c9c603db57a5070e316de9d59628df0a867a6b","3eebb043adcf7a2a1b939525d645d8d34daa5100"]))throw Error("wrong source blobs");const results=await probe(...bytes.map(b=>b.toString("utf8")));console.log(JSON.stringify({hashes,results},null,2));if(results.some(x=>!x.pass))process.exitCode=1;})().catch(e=>{console.error(e);process.exitCode=1;});
