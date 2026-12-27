"use strict";
// Usage: node probe.cjs <linux-app.js> <windows-app.js>
function probe(source) {
  function between(a,b) { const i=source.indexOf(a), j=source.indexOf(b,i+a.length); if(i<0||j<0) throw Error("missing source anchor "+a); return source.slice(i,j); }
  const S=source.split("\n").find(x=>x.trim().startsWith("const S = (x) =>"));
  const durations=source.split("\n").find(x=>x.trim().startsWith("const SMS_BENACHRICHTIGUNGS_DAUERN ="));
  const normalize=between("    za.smsBenachrichtigungDauer = SMS_BENACHRICHTIGUNGS_DAUERN.includes(", "    const al = (e.allgemein");
  const projection=between("    const settings = () => {\n      const addresses = DATEN.einstellungen.adressen;", "    return [\n      { name: \"organizer_communication_settings_read\"");
  const schema=between('    if (name === "organizer_communication_settings_read" || name === "organizer_sms_notification_settings_update"', '    if (name === "organizer_contact_settings_update")');
  const normalizeFn=new Function("ad", S+"\n"+durations+"\nconst za={};\n"+normalize+"\nreturn za;");
  const projectFn=new Function("DATEN",projection+"\nreturn settings();");
  const schemaFn=new Function("name",durations+'\nconst shape=(properties,required,additionalProperties=false)=>({type:"object",properties,required,additionalProperties});\n'+schema);
  const fields=schemaFn("organizer_communication_settings_read").properties.settings;
  function validates(value) {return Object.keys(value).length===5 && fields.required.every(k=>Object.hasOwn(value,k)) && Object.entries(fields.properties).every(([k,s])=>(s.type==="integer"?Number.isInteger(value[k]):typeof value[k]===s.type)&&(!s.enum||s.enum.includes(value[k])));}
  const rows=[];
  const equal=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  function check(name,input,expected) {
    const before=JSON.stringify(input); const norm=normalizeFn(input); const actual=projectFn({einstellungen:{adressen:norm}});
    rows.push({name,pass:equal(actual,expected)&&validates(actual)&&JSON.stringify(input)===before,actual,expected});
  }
  for(const sms of ["kde","system","program"]) for(const call of ["magnolie","system","program"]) for(const schedule of [false,true]) for(const duration of [0,15,30,60,120]){
    check([sms,call,schedule,duration].join("/"),{kommunikation:{sms:{art:sms,programm:"synthetic"},anruf:{art:call,programm:"synthetic"}},smsSchedulingEnabled:schedule,smsBenachrichtigungDauer:duration},{sms_route:sms,call_route:call,incoming_call_notifications:call==="magnolie",sms_scheduling_enabled:schedule,sms_notification_duration_seconds:duration});
  }
  const defaults={sms_route:"kde",call_route:"magnolie",incoming_call_notifications:true,sms_scheduling_enabled:false,sms_notification_duration_seconds:60};
  check("legacy missing",{},defaults);
  check("unknown routes and duration",{kommunikation:{sms:{art:"unknown"},anruf:{art:"unknown"}},smsBenachrichtigungDauer:45},defaults);
  check("empty program",{kommunikation:{sms:{art:"program",programm:"  "},anruf:{art:"program",programm:""}},smsBenachrichtigungDauer:60},defaults);
  check("string schedule is not true",{smsSchedulingEnabled:"true"},defaults);
  check("numeric string duration",{smsBenachrichtigungDauer:"15"},{...defaults,sms_notification_duration_seconds:15});
  check("call flags follow route",{kommunikation:{anruf:{art:"system",eingehendBenachrichtigen:true,computerTelefonie:true}}},{...defaults,call_route:"system",incoming_call_notifications:false});
  check("never dismiss",{smsBenachrichtigungDauer:0},{...defaults,sms_notification_duration_seconds:0});
  return {count:rows.length,passed:rows.filter(r=>r.pass).length,failures:rows.filter(r=>!r.pass),schema:fields,rows};
}
if (require.main === module) { const fs=require("node:fs"); for (const path of process.argv.slice(2)) { const r=probe(fs.readFileSync(path,"utf8")); console.log(JSON.stringify({path,...r},null,2)); if(r.count!==r.passed) process.exitCode=1; } }
module.exports=probe;
