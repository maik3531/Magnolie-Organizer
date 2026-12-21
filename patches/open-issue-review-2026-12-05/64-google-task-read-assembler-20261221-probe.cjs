"use strict";
const fs=require("node:fs");
const cp=require("node:child_process");
const {assembleTasks}=require("./64-google-task-read-assembler-20261221.cjs");
function originalMethod(source) {
  const match=source.match(/  asyncPaginatedRequest: async function\(aRequest, onFirst, onEach, onLast\) \{[\s\S]*?\n  \},/);
  if(!match) throw Error("original pagination method missing");
  return new Function("return ({"+match[0].trim().replace(/,$/,"")+"}).asyncPaginatedRequest")();
}
async function runTests(source,calendarSource) {
  const results=[];
  const check=(name,ok)=>{if(!ok)throw Error(name);results.push(name);};
  const original=originalMethod(source);
  const mk=(items=[],nextPageToken)=>({kind:"tasks#tasks",items,...(nextPageToken===undefined?{}:{nextPageToken})});
  const row=id=>({kind:"tasks#task",id,title:"synthetic"});
  let requests=0,partial=0,completed=0;
  const host={asyncPaginatedRequest:original,asyncItemRequest:async()=>{if(++requests===5)throw Error("fixture stop");return mk([row("x")],"same");}};
  try{await original.call(host,{addQueryParameter(){}},null,()=>{partial++;},()=>{completed++;});}catch(e){if(e.message!=="fixture stop")throw e;}
  check("upstream repeats identical token until fixture stops it",requests===5&&partial===4&&completed===0);
  requests=0;partial=0;completed=0;
  host.asyncItemRequest=async()=>{if(++requests===2)throw Error("page failure");return mk([row("x")],"next");};
  try{await original.call(host,{addQueryParameter(){}},null,()=>{partial++;},()=>{completed++;});}catch(e){if(e.message!=="page failure")throw e;}
  check("upstream exposes first page before later rejection",requests===2&&partial===1&&completed===0);
  check("upstream task request shares 1000 default",calendarSource.includes('gdataSyncPrefs.get("settings.maxResultsPerRequest", 1000)')&&calendarSource.includes('tasksRequest.addQueryParameter("maxResults", maxResults)'));
  check("upstream task request omits assigned flag",!calendarSource.includes('tasksRequest.addQueryParameter("showAssigned"'));
  const identity={profile:"p",account:"a",list:"l",session:"s",revision:"r"};
  const good=()=>({...identity});
  const attempt=async(pages,opts={})=>{
    let n=0,reqs=[];
    const result=await assembleTasks(opts.identity??identity,opts.binding??good,async(binding,request)=>{
      reqs.push({binding,request});const value=pages[n++];if(value instanceof Error)throw value;return value;
    },opts.limits);
    return {result,n,reqs};
  };
  const failed=x=>!x.result.ok&&x.result.records.length===0&&x.result.deleteAuthority===false;
  let x=await attempt([mk([row("1")],"p2"),mk([row("2")])]);
  check("two pages assembled only at terminal page",x.result.ok&&x.result.records.length===2&&x.result.paginationComplete&&x.result.scope==="unassigned-only"&&!x.result.deleteAuthority);
  check("request restricted to explicit list and documented flags",x.reqs[0].binding.list==="l"&&x.reqs[0].request.maxResults===100&&x.reqs[0].request.showCompleted&&x.reqs[0].request.showHidden&&x.reqs[0].request.showDeleted&&x.reqs[0].request.showAssigned===false&&!("updatedMin" in x.reqs[0].request)&&x.reqs[1].request.pageToken==="p2");
  x=await attempt([mk([])]);check("explicit empty terminal page never authorizes delete",x.result.ok&&x.result.records.length===0&&!x.result.deleteAuthority);
  x=await attempt([mk([row("1")],"same"),mk([row("2")],"same")]);check("repeat token rejects without exposing rows",failed(x)&&x.n===2);
  x=await attempt([mk([row("1")],"x"),mk([row("2")],"y"),mk([row("3")],"x")]);check("multi-token cycle rejected",failed(x)&&x.n===3);
  x=await attempt([mk([row("1")],"next"),new Error("private provider error")]);check("partial network failure yields no rows or private error",failed(x)&&!JSON.stringify(x.result).includes("private"));
  x=await attempt([mk([row("1")],"next"),mk([row("1")])]);check("duplicate identity rejects entire read",failed(x));
  x=await attempt([{kind:"tasks#tasks"}]);check("omitted items conservatively treated as incomplete",failed(x));
  x=await attempt([{kind:"tasks#taskLists",items:[]}]);check("wrong collection type rejected",failed(x));
  x=await attempt([mk([row("1")],1)]);check("non-string token rejected",failed(x));
  x=await attempt([mk(Array.from({length:101},(_,i)=>row(String(i))))]);check("overlong page rejected",failed(x));
  x=await attempt([mk([row("1")],"next")],{limits:{maxPages:1}});check("page budget failure yields no rows",failed(x)&&x.n===1);
  x=await attempt([mk([row("1"),row("2")])],{limits:{maxRows:1}});check("row budget failure yields no rows",failed(x));
  x=await attempt([mk([row("1")])],{limits:{maxBytes:1}});check("payload budget failure yields no rows",failed(x));
  x=await attempt([mk([row("1")])],{identity:{...identity,list:"@default"}});check("unresolved default alias rejected before I/O",failed(x)&&x.n===0);
  x=await attempt([mk([row("1")])],{binding:()=>({...identity,account:"wrong"})});check("different account rejected before I/O",failed(x)&&x.n===0);
  let bindCalls=0;
  x=await attempt([mk([row("1")])],{binding:()=>({...identity,session:++bindCalls===1?"s":"changed"})});check("session switch during request rejects rows",failed(x)&&x.n===1);
  bindCalls=0;
  x=await attempt([mk([row("1")],"next"),mk([row("2")])],{binding:()=>({...identity,revision:++bindCalls<4?"r":"changed"})});check("revision change on final page rejects entire read",failed(x)&&x.n===2);
  x=await attempt([mk([row("1")])],{binding:()=>{throw Error("source unavailable");}});check("unavailable binding rejected",failed(x)&&x.n===0);
  x=await attempt([mk([row("1")])],{limits:{maxPages:1001}});check("cannot override hard bounds",failed(x)&&x.n===0);
  return results;
}
const [session,calendar]=process.argv.slice(2);
if(!session||!calendar)throw Error("Usage: node probe.cjs upstream-session-file upstream-calendar-file");
for(const [file,sha] of [[session,"a757b612d52f3a7b83b1e257a6044fcbd24e3805"],[calendar,"a47cdf5e556cf3a3a4a7b6a27b893b923e332ed9"]]){if(cp.execFileSync("git",["hash-object","--",file],{encoding:"utf8"}).trim()!==sha)throw Error("upstream blob mismatch");}
runTests(fs.readFileSync(session,"utf8"),fs.readFileSync(calendar,"utf8")).then(r=>console.log(JSON.stringify({passed:r.length,results:r},null,2))).catch(e=>{console.error(e);process.exitCode=1;});
