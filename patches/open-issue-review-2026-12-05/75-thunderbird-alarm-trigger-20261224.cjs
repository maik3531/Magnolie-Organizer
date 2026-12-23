// #75: exact-method diagnostic, not a product adapter. Node CLI: node this.cjs CalAlarmService.sys.mjs CalAlarmMonitor.sys.mjs
function probe(service, monitor) {
  "use strict";
  const results=[];
  function check(name, condition) { if (!condition) throw Error(name); results.push(name); }
  function method(source, name) {
    const start=source.indexOf("\n  "+name+"(");
    if(start<0 || source.indexOf("\n  "+name+"(",start+1)>=0) throw Error("missing/ambiguous "+name);
    const end=source.indexOf("\n  },", start);
    if(end<0) throw Error("missing end "+name);
    return source.slice(start+1,end+4);
  }
  const created=[], dispatch=[], alerts=[], sounds=[], widgets=[];
  const newTimerWithCallback=(callback,delay,repeating)=>{const t={callback,delay,repeating,canceled:false,cancel(){this.canceled=true;}};created.push(t);return t;};
  class Event {}
  class Scheduling {}
  const Ci={calIEvent:Event,calISchedulingSupport:Scheduling,nsIAlertsService:{}};
  const lazy={CalEvent:Event,NotificationSounds:{playCustomSound(url){sounds.push(url);}}};
  const Cc={"@mozilla.org/alerts-service;1":{getService(){return {showAlertWithCallbacks(alert){alerts.push(alert);}};}}};
  const Services={prefs:{getBoolPref(){return false;}}};
  const AppConstants={platform:"linux"};
  const AlertNotification=function(o){Object.assign(this,o);};
  const ChromeUtils={generateQI(){return ()=>{};}};
  const cal={window:{getCalendarWindow(){return null;}}};
  const peekAlarmWindow=()=>({addWidgetFor(...a){widgets.push(a);}});
  const m=Function("Services","lazy","Ci","Cc","AppConstants","AlertNotification","ChromeUtils","cal","peekAlarmWindow",
    "return ({"+["onAlarm","onNotification"].map(n=>method(monitor,n)).join(",")+"})")(Services,lazy,Ci,Cc,AppConstants,AlertNotification,ChromeUtils,cal,peekAlarmWindow);
  m.mAlarms=[];
  const s=Function("newTimerWithCallback","return ({"+["addNotificationForItem","removeFiredNotificationTimer","removeNotificationForItem","addTimer","alarmFired"].map(n=>method(service,n)).join(",")+"})")(newTimerWithCallback);
  s.mNotificationTimerMap={}; s.mTimerMap={}; s._logger={debug(){}};
  s.mObservers={notify(name,args){dispatch.push({name,args:[...args]});m[name](...args);}};
  s.calculateNotificationTimeouts=()=>[300,900];
  function item(calendarId,hashId,id="uid",status="CONFIRMED"){return {id,hashId,status,title:"synthetic",calendar:{id:calendarId,getProperty(){return false;}},getProperty(key){return key==="STATUS"?status:"fixture";}};}
  const a=item("calA","uid/instanceA");
  s.addNotificationForItem(a);
  check("two different timer delays preserved by scheduler",created.length===2&&created[0].delay===300&&created[1].delay===900);
  check("two timers share callback object",created[0].callback===created[1].callback);
  check("timers initially scoped by calendar and instance",s.mNotificationTimerMap.calA[a.hashId].length===2);
  created[0].callback.notify();
  check("first timer consumed and second remains",s.mNotificationTimerMap.calA[a.hashId].length===1&&s.mNotificationTimerMap.calA[a.hashId][0]===created[1]);
  created[1].callback.notify();
  check("second timer consumed and map cleared",Object.keys(s.mNotificationTimerMap).length===0);
  check("both callbacks send one identical item argument only",dispatch.length===2&&dispatch.every(d=>d.name==="onNotification"&&d.args.length===1&&d.args[0]===a));
  check("both notifications reach standard alert service",alerts.length===2);
  check("distinct delay alerts have same name",alerts[0].name===alerts[1].name&&alerts[0].name===a.id);
  const b=item("calB","uid/instanceB"), c=item("calA","uid/instanceC");
  m.onNotification(b);m.onNotification(c);
  check("same UID in other calendar has same alert name",alerts[2].name===alerts[0].name);
  check("same UID in other recurrence has same alert name",alerts[3].name===alerts[0].name);
  m.onNotification(item("calA","cancelled","uid","CANCELLED"));
  check("cancelled event still excluded",alerts.length===4);
  const alarm1={action:"DISPLAY",icalString:"trigger-A"}, alarm2={action:"DISPLAY",icalString:"trigger-B"};
  s.addTimer(a,alarm1,400);s.addTimer(a,alarm2,800);
  const t1=created[2],t2=created[3];t1.callback.notify();t2.callback.notify();
  check("VALARM path retains distinct alarm definitions",dispatch.length===4&&dispatch[2].name==="onAlarm"&&dispatch[3].name==="onAlarm"&&dispatch[2].args[1]===alarm1&&dispatch[3].args[1]===alarm2);
  check("both DISPLAY alarms reach monitor list",m.mAlarms.length===2&&m.mAlarms[0][1]===alarm1&&m.mAlarms[1][1]===alarm2);
  s.alarmFired(a,{action:"EMAIL",icalString:"email"});
  check("non-DISPLAY alarm not added to monitor list",m.mAlarms.length===2);
  const d=item("calD","cancel"); s.addNotificationForItem(d);
  const remaining=created.slice(-2); s.removeNotificationForItem(d);
  check("removal cancels both outstanding notification timers",remaining.every(t=>t.canceled)&&!s.mNotificationTimerMap.calD);
  return results;
}
module.exports=probe;
if(require.main===module){const fs=require("node:fs"),crypto=require("node:crypto");const inputs=process.argv.slice(2).map(p=>fs.readFileSync(p));const pins=["48b52db184a844e4761c8ace56de6e11a22aa5be","ab37c6207deeeedd13c055e355dcb0a942818a04"];if(inputs.length!==2)throw Error("two pinned files required");for(let i=0;i<2;i++){const actual=crypto.createHash("sha1").update("blob "+inputs[i].length+"\0").update(inputs[i]).digest("hex");if(actual!==pins[i])throw Error("blob mismatch "+i);}const tests=probe(...inputs.map(b=>b.toString("utf8")));console.log(JSON.stringify({passed:tests.length,tests},null,2));}
