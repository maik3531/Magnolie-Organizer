"use strict";
// Exact-source test of registered provider identity semantics; no provider login or network.
function probe(source) {
  const cases = [];
  function check(name, condition) {
    if (!condition) throw Error(name);
    cases.push({name, pass:true});
  }
  function extract(start, end) {
    const i=source.indexOf(start), j=source.indexOf(end,i+start.length);
    if(i<0||j<0) throw Error("missing original method markers");
    return source.slice(i,j).trim();
  }
  const methods=[
    extract("  ensureSession() {","  ensureWritable()"),
    extract("  get isDefaultCalendar() {","  /*\n   * implement calICalendar"),
    extract("  get uri() {","  set uri(aUri)"),
    extract("  set uri(aUri) {","  createEventsURI("),
    extract("  createTasksURI(...extraParts) {","  getUpdatedMin(")
  ];
  let sessions=0;
  const lazy={
    getGoogleSessionManager:()=>({getSessionByCalendar(calendar){
      sessions++;
      return {id:calendar.uri.prePath};
    }}),
    messenger:{gdataSyncPrefs:{get:()=>undefined}},
    API_BASE:{TASKS:"https://tasks.googleapis.com/tasks/v1/"},
    LOG(){}
  };
  const host=new Function("lazy","MIN_REFRESH_INTERVAL","Services","return ({"+methods.join(",\n")+"});")(lazy,15,{});
  function uri(account,query) {
    const prePath="googleapi://"+account;
    const pathQueryRef="/?"+query;
    return {prePath,pathQueryRef,spec:prePath+pathQueryRef,schemeIs:s=>s==="googleapi"};
  }
  function registered(id,account,query){
    const c=Object.create(host);
    Object.assign(c,{id,session:null,mCalendarName:null,mTasklistName:null,
      getProperty:()=>30,setProperty(){throw Error("unexpected preference change");}});
    c.uri=uri(account,query);
    return c;
  }
  const a=registered("calendar-a","account-a.invalid","tasks=shared");
  const b=registered("calendar-b","account-b.invalid","tasks=shared");
  check("same task route does not establish same account",a.createTasksURI("tasks")===b.createTasksURI("tasks")&&a.session.id!==b.session.id);
  const c=registered("calendar-c","account-a.invalid","tasks=other");
  check("same account does not establish same task list",a.session.id===c.session.id&&a.createTasksURI("tasks")!==c.createTasksURI("tasks"));
  const alias=registered("calendar-alias","account-a.invalid","tasks=%40default");
  check("default alias remains alias not resolved list identity",alias.mTasklistName==="@default"&&alias.createTasksURI("tasks").endsWith("/%40default/tasks"));
  const mixed=registered("calendar-mixed","account-a.invalid","calendar=events&tasks=tasks");
  check("event and task identities differ",mixed.mCalendarName==="events"&&mixed.mTasklistName==="tasks");
  const calendar=registered("calendar-events","account-a.invalid","calendar=events");
  check("calendar-only source has no task list",calendar.createTasksURI("tasks")===null);
  const ambiguous=registered("calendar-ambiguous","account-a.invalid","tasks=first&tasks=second");
  check("duplicate query key resolved by provider not stable external identifier",ambiguous.mTasklistName==="second");
  const old=a.session, before=sessions;
  a.uri=uri("account-b.invalid","tasks=rebound");
  check("changing provider URI alone retains existing session in exact setter",a.session===old&&sessions===before&&a.mTasklistName==="rebound");
  check("registered calendar ID alone cannot bind changed list/account",a.id==="calendar-a"&&a.uri.prePath==="googleapi://account-b.invalid"&&a.session.id==="googleapi://account-a.invalid");
  return cases;
}
module.exports=probe;
if (require.main===module) console.log(JSON.stringify(probe(require("node:fs").readFileSync(process.argv[2],"utf8")),null,2));
