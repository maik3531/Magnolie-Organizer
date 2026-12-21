"use strict";
// Synthetic exact-source probe; no provider login or network.
const probe = async function probe(apiSource,upSource){
  const cases=[];const check=(name,v)=>{cases.push({name,pass:!!v});if(!v)throw Error(name)};
  const extract=(start,end)=>{let i=upSource.indexOf(start),j=upSource.indexOf(end,i+start.length);if(i<0||j<0)throw Error("upstream method markers");return upSource.slice(i,j).trim()};
  const typeMethod=extract("  get type() {","  get providerID()");
  const uriMethod=extract("  createTasksURI(...extraParts) {","  getUpdatedMin(");
  const read1=extract("  getItem(aId) {","  getItems(aFilter, aCount, aRangeStart, aRangeEnd)");
  const read2=extract("  getItems(aFilter, aCount, aRangeStart, aRangeEnd) {","  refresh()");
  const replayMethod=extract("  replayChangesOn(aListener) {","  /**\n   * Implement calISchedulingSupport.");
  let idleTime=0, throttle=true, failSecond=false, networkCalls=0, batch=0;
  let pageReads=[],changes=[],completions=0,results=[];
  class Request{constructor(){this.GET="GET";this.params={};this.requestDate={icalString:"20261221T090000Z",toString:()=>"synthetic timestamp"}}addQueryParameter(k,v){this.params[k]=v}}
  const lazy={API_BASE:{TASKS:"https://tasks.googleapis.com/tasks/v1/"},messenger:{gdataSyncPrefs:{get:(k,d)=>d}},LOG(){},LOGerror(){},stringException:String,setTimeout(fn){fn()},calGoogleRequest:Request,ItemSaver:class{async parseItemStream(data){pageReads.push(data)}async complete(){completions++}}};
  const Cc={"@mozilla.org/widget/useridleservice;1":{getService:()=>({idleTime})}},Ci={nsIUserIdleService:{}},Cr={NS_OK:0,NS_ERROR_FAILURE:1};
  const cal={dtz:{toRFC3339:()=> "2026-12-20T00:00:00Z"}};
  const methods=new Function("lazy","Cc","Ci","Cr","cal","return ({"+[typeMethod,uriMethod,read1,read2,replayMethod].join(",\n")+"});")(lazy,Cc,Ci,Cr,cal);
  const cached={id:"synthetic-task",title:"cached only"};
  const provider=Object.create(methods);
  Object.assign(provider,{id:"list-one",name:"Synthetic task list",uri:{spec:"googleapi://account.invalid/?tasks=list-one"},mTasklistName:"list / one",mCalendarName:null,readOnly:false,
    getProperty(k){return k==="capabilities.tasks.supported"?true:""},setProperty(k,v){changes.push([k,v])},getUpdatedMin(){return null},createEventsURI(){return null},checkThrottle(){return throttle},
    mOfflineStorage:{getItem:id=>id===cached.id?cached:null,getItems:()=>[cached],startBatch(){batch++},endBatch(){batch--}},
    session:{async asyncPaginatedRequest(req,onFirst,onPage,onLast){networkCalls++;check("provider request targets encoded task-list route",req.uri==="https://tasks.googleapis.com/tasks/v1/lists/list%20%2F%20one/tasks");check("completed and hidden requested",req.params.showCompleted==="true"&&req.params.showHidden==="true");await onFirst({});await onPage({items:[{id:"page-1"}]});if(failSecond)throw Error("synthetic second page failure");await onPage({items:[{id:"page-2"}]});await onLast({});}}});
  check("upstream provider type is gdata",provider.type==="gdata");
  check("provider task URI list identity encoded",provider.createTasksURI("tasks","abc")==="https://tasks.googleapis.com/tasks/v1/lists/list%20%2F%20one/tasks/abc");
  provider.mTasklistName=null;check("no list means no task route",provider.createTasksURI("tasks")===null);provider.mTasklistName="list / one";
  check("getItem reads cached data",provider.getItem(cached.id)===cached);
  check("getItems reads cached data without provider request",provider.getItems(0,0,null,null)[0]===cached&&networkCalls===0);
  const listener={onResult(a){results.push(a.status)}};
  idleTime=301000;await provider.replayChangesOn(listener);check("idle refresh can report success without provider request",results.at(-1)===0&&networkCalls===0&&changes.length===0);
  idleTime=0;throttle=false;await provider.replayChangesOn(listener);check("throttled refresh can report success without provider request",results.at(-1)===0&&networkCalls===0&&batch===0);
  throttle=true;failSecond=true;await provider.replayChangesOn(listener);check("failed second page reports failure",results.at(-1)===1);
  check("failed second page does not advance task watermark",changes.length===0&&completions===0&&batch===0);
  failSecond=false;pageReads=[];await provider.replayChangesOn(listener);check("complete pagination reports success and advances watermark",results.at(-1)===0&&pageReads.length===2&&completions===1&&changes.length===1&&changes[0][0]==="lastUpdated.tasks"&&batch===0);
  let davCalls=0;
  const modules={"ExtensionCommon.sys.mjs":{ExtensionCommon:{ExtensionAPI:class{}}},"XPCOMUtils.sys.mjs":{XPCOMUtils:{defineLazyGlobalGetters(){}}},"MailServices.sys.mjs":{MailServices:{ab:{directories:[]}}},"CardDAVDirectory.sys.mjs":{CardDAVDirectory:{}},"calUtils.sys.mjs":{cal:{manager:{getCalendars:()=>[provider]}}},"CalDavRequest.sys.mjs":{CalDavGenericRequest:class{constructor(){davCalls++;throw Error("unexpected DAV")}}}};
  const chrome={importESModule:uri=>modules[uri.split("/").at(-1)]};
  const services={prefs:{getBoolPref:()=>false,getStringPref:()=> "synthetic-profile"}};
  const api=new Function("ChromeUtils","Services","Ci",apiSource+"\nreturn new magnolie().getAPI().magnolie;")(chrome,services,{nsIAbManager:{CARDDAV_DIRECTORY_TYPE:102}});
  const req={version:1,id:"a".repeat(32)};
  check("Magnolie excludes gdata from DAV sources",(await api.request({...req,op:"sources"})).sources.length===0);
  const status=await api.request({...req,op:"status"});
  check("gdata-only account not projected by existing Google DAV discovery",status.google.accounts.length===0&&status.google.tasks.available===false);
  let rejected=false;try{await api.request({...req,op:"http",source:"thunderbird-calendar:synthetic-profile:list-one",method:"REPORT",url:provider.uri.spec})}catch(e){rejected=e.message==="missing-source"}
  check("forged gdata DAV source rejected without network",rejected&&davCalls===0);
  return cases;
};
module.exports = probe;
if (require.main === module) { const fs = require("node:fs"); const [api, upstream] = process.argv.slice(2); probe(fs.readFileSync(api,"utf8"),fs.readFileSync(upstream,"utf8")).then(r=>console.log(JSON.stringify(r,null,2))).catch(e=>{console.error(e);process.exitCode=1;}); }
