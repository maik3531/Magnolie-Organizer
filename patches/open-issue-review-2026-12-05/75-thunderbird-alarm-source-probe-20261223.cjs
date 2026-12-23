// GPL-3.0-or-later
// #75: diagnostic only. Run: node <this-file> <main-api.js> <release-api.js>
function runProbe(source) {
  function extract(start,end) {
    const a=source.indexOf(start), b=source.indexOf(end,a+start.length);
    if(a<0||b<=a||source.indexOf(start,a+start.length)!==-1) throw Error("missing or ambiguous extraction anchor: "+start);
    return source.slice(a,b);
  }
  const block=extract("function sourceProfile() {","async function cardMultiget(");
  const managed=extract("const managed = ","\n");
  const compile=new Function("Services","MailServices","Ci","CardDAVDirectory","cal","URL",managed+"\n"+block+"\nreturn {sources,sourceProfile};");
  const p1="10000000-0000-4000-8000-000000000001",p2="10000000-0000-4000-8000-000000000002";
  const u1="https://one.invalid/cal",u2="https://two.invalid/cal",u3="http://one.invalid/cal";
  // A deliberately narrow URL fixture: not a URL security/normalization test.
  class FixtureURL {
    constructor(url) {
      const match=/^(https?):\/\/(one|two)\.invalid(\/cal)$/.exec(url);
      if(!match) throw Error("unexpected fixture URL");
      this.protocol=match[1]+":";this.origin=match[1]+"://"+match[2]+".invalid";this.pathname=match[3];this.username="";this.password="";
    }
  }
  function calendar(opt={}) {
    const {id="same-id",name="Geburtstage",type="caldav",url=u1,disabled=false,readOnly=false,session=true,tasks=true,cached=false}=opt;
    const provider=session?{session:{}}:{};
    return {id,name,type,uri:url===null?null:{spec:url},readOnly,
      wrappedJSObject:cached?{mUncachedCalendar:{wrappedJSObject:provider}}:provider,
      getProperty:k=>({"disabled":disabled,"capabilities.tasks.supported":tasks,"username":""})[k]};
  }
  function fixture({profile=p1,managedMode=false,calendars=[calendar()],directories=[],failSave=false}={}) {
    let saved=profile, writes=0, flushes=0, generations=0;
    const api=compile({prefs:{getStringPref:()=>saved,getBoolPref:()=>managedMode,
      setStringPref:(_key,val)=>{saved=val;writes++},savePrefFile:()=>{flushes++;if(failSave)throw Error("synthetic save failure")}},
      uuid:{generateUUID:()=>{generations++;return "{"+p2+"}"}}},
      {ab:{directories}},{nsIAbManager:{CARDDAV_DIRECTORY_TYPE:7}},
      {forFile:()=>({_serverURL:u1})},{manager:{getCalendars:()=>calendars}},FixtureURL);
    return {api,stats:()=>({saved,writes,flushes,generations})};
  }
  const pass=[];
  function check(name,condition){if(!condition)throw Error("FAIL "+name);pass.push(name);}
  const uid=options=>fixture(options).api.sources()[0]?.uid;
  const base=uid();
  check("personal-https-dav",base===`thunderbird-calendar:${p1}:same-id`);
  check("different-profile-separated",uid({profile:p2})!==base);
  check("managed-profile-separated",uid({managedMode:true})===`thunderbird-calendar:managed:${p1}:same-id`);
  check("different-calendar-separated",uid({calendars:[calendar({id:"other-id"})]})!==base);
  check("renaming-does-not-change-uid",uid({calendars:[calendar({name:"Andere Bezeichnung"})]})===base);
  check("local-storage-excluded",uid({calendars:[calendar({type:"storage"})]})===undefined);
  check("ics-excluded",uid({calendars:[calendar({type:"ics"})]})===undefined);
  check("disabled-excluded",uid({calendars:[calendar({disabled:true})]})===undefined);
  check("http-excluded",uid({calendars:[calendar({url:u3})]})===undefined);
  check("missing-uri-excluded",uid({calendars:[calendar({url:null})]})===undefined);
  check("missing-session-excluded",uid({calendars:[calendar({session:false})]})===undefined);
  check("cached-caldav-included",uid({calendars:[calendar({cached:true})]})===base);
  const ro=fixture({calendars:[calendar({readOnly:true})]}).api.sources()[0];
  check("readonly-calendar-kept-without-task-write",ro?.readOnly===true&&ro.tasks===false);
  check("no-task-capability-kept-without-task-write",fixture({calendars:[calendar({tasks:false})]}).api.sources()[0]?.tasks===false);
  const book=fixture({directories:[{dirType:7,readOnly:false,fileName:"synthetic",UID:"same-id",dirName:"Geburtstage"}]}).api.sources();
  check("addressbook-and-calendar-distinct",book.length===2&&book[0].uid===`thunderbird-addressbook:${p1}:same-id`&&book[1].uid===base);
  const fresh=fixture({profile:""});const first=fresh.api.sources()[0].uid,second=fresh.api.sources()[0].uid;
  check("profile-generated-once",first===second&&first===`thunderbird-calendar:${p2}:same-id`&&fresh.stats().writes===1&&fresh.stats().flushes===1&&fresh.stats().generations===1);
  let failed=false;try{fixture({profile:"",failSave:true}).api.sources()}catch(e){failed=e.message==="synthetic save failure"}
  check("initial-pref-write-failure-propagates",failed);
  // Same stored profile UUID plus same calendar id in two isolated synthetic profiles.
  const a=fixture({calendars:[calendar({url:u1})]}).api.sources()[0],b=fixture({calendars:[calendar({url:u2})]}).api.sources()[0];
  check("copied-uuid-and-id-can-alias-distinct-endpoints",a.uid===b.uid&&a.url!==b.url);
  // Existing UID is a routing key, not an alarm-specific identity/receipt.
  check("source-inventory-no-alarm-identity",["eventUid","recurrenceId","alarmId","triggerTime","receipt"].every(k=>!(k in a)));
  return {passed:pass.length,cases:pass,block,managed};
}
if(typeof module!=="undefined") { module.exports=runProbe; if(require.main===module) { const fs=require("node:fs"); if(process.argv.length!==4)throw Error("Expected main and release api.js"); const a=runProbe(fs.readFileSync(process.argv[2],"utf8")),b=runProbe(fs.readFileSync(process.argv[3],"utf8")); if(a.block!==b.block||a.managed!==b.managed)throw Error("source blocks differ"); console.log(JSON.stringify({main:{passed:a.passed,cases:a.cases},release:{passed:b.passed,cases:b.cases},identicalMethods:true},null,2)); } }
