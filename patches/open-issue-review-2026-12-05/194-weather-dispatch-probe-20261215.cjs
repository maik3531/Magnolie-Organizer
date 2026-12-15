// Node: node 194-weather-dispatch-probe-20261215.cjs /path/to/anwendung.js [more paths]
// Extracts actual methods from each supplied original source and tests the replacement.
const fs=require("node:fs");
const old="    Bruecke.sende({ cmd: \"wetter\", ort: ort,\n      ohneOrtAbrufen: !!DATEN.einstellungen.allgemein.wetterOhneOrtAbrufen,\n      kennung: wetterStand.kennung });";
const replacement="    if (!Bruecke.sende({ cmd: \"wetter\", ort: ort,\n      ohneOrtAbrufen: !!DATEN.einstellungen.allgemein.wetterOhneOrtAbrufen,\n      kennung: wetterStand.kennung })) {\n      wetterStand.kennung += 1;\n      wetterStand.laeuft = false;\n      wetterStand.angefragt = \"\";\n      wetterStand.schluessel = schluessel;\n      wetterStand.zeit = Date.now();\n      wetterStand.daten = null;\n      wetterStand.fehler = _(\"Retrieval failed.\");\n      planeWetterAktualisierung();\n    }";
const corrOld="      if (Number(nutzlast.kennung) &&\n        Number(nutzlast.kennung) !== wetterStand.kennung) return;",corrNew="      if (!wetterStand.laeuft || !Number.isSafeInteger(nutzlast.kennung) ||\n        nutzlast.kennung <= 0 || nutzlast.kennung !== wetterStand.kennung) return;";
function probe(src){
 const method=name=>{const start=src.indexOf("  function "+name+"("),end=src.indexOf("\n  }",start);if(start<0||end<0)throw Error(name);return src.slice(start,end+4)};
 const bridgeStart=src.indexOf("  const Bruecke = {"),bridgeEnd=src.indexOf("\n\n",bridgeStart);
 const bridge=src.slice(bridgeStart,bridgeEnd);
 const factory=new Function("post","clock","timers",`const window={webkit:{messageHandlers:{bridge:{postMessage:post}}}};
 const Date={now:()=>clock.now}; const setTimeout=(fn,ms)=>{const t={fn,ms,cancelled:false};timers.push(t);return t;};const clearTimeout=t=>{if(t)t.cancelled=true;};
 const DATEN={einstellungen:{allgemein:{wetter:true,wetterOhneOrtAbrufen:false}}};let ort="01234 Synthetic";
 const wetterOrtAusAbsender=()=>ort,wetterIntervallMillis=()=>180*60000,_=s=>s;
 const wetterStand={laeuft:false,angefragt:"",schluessel:"",kennung:0,zeit:0,daten:null,fehler:"",ohneOrt:false,timer:null};
 ${bridge}\n${method("wetterSchluessel")}\n${method("planeWetterAktualisierung")}\n${method("fordereWetterAn")}
 return {s:wetterStand,request:fordereWetterAn,settings:DATEN.einstellungen.allgemein,setOrt:v=>ort=v,bridge:Bruecke};`);
 const results=[];const check=(name,fn)=>{try{results.push({name,pass:!!fn()})}catch(e){results.push({name,pass:false,error:String(e)})}};
 const make=()=>{const clock={now:1e6},timers=[],calls=[],control={fail:false};const h=factory(raw=>{calls.push(JSON.parse(raw));if(control.fail)throw Error("synthetic transport failure");},clock,timers);return {...h,clock,timers,calls,control}};
 check("disabled makes no send",()=>{const h=make();h.settings.wetter=false;h.request();return h.calls.length===0&&!h.s.laeuft});
 check("bridge missing makes no send",()=>{const h=make();h.bridge.vorhanden=false;h.request();return h.calls.length===0&&!h.s.laeuft});
 check("success preserves request contract",()=>{const h=make();h.request();const c=h.calls[0];return h.s.laeuft&&c.cmd==="wetter"&&c.ort==="01234 Synthetic"&&c.kennung===h.s.kennung&&c.ohneOrtAbrufen===false});
 check("same active key coalesces",()=>{const h=make();h.request();h.request();return h.calls.length===1});
 check("fresh cache schedules not sends",()=>{const h=make();Object.assign(h.s,{schluessel:"ort:01234 Synthetic",zeit:h.clock.now,daten:{tage:[]}});h.request();return h.calls.length===0&&h.s.timer.ms===180*60000});
 check("failed send releases flight",()=>{const h=make();h.control.fail=true;h.request();return h.calls.length===1&&!h.s.laeuft&&h.s.angefragt===""});
 check("failure invalidates sent identifier",()=>{const h=make();h.control.fail=true;h.request();return h.s.kennung>h.calls[0].kennung});
 check("failure produces current-key status",()=>{const h=make();h.control.fail=true;h.request();return h.s.schluessel==="ort:01234 Synthetic"&&h.s.zeit===h.clock.now&&h.s.fehler==="Retrieval failed."});
 check("failure drops stale other-location data",()=>{const h=make();Object.assign(h.s,{schluessel:"ort:elsewhere",daten:{tage:[1]}});h.control.fail=true;h.request();return h.s.daten===null});
 check("failure schedules existing 15min retry",()=>{const h=make();h.control.fail=true;h.request();return h.s.timer?.ms===900000});
 check("redraw does not create tight retry loop",()=>{const h=make();h.control.fail=true;h.request();h.request();return h.calls.length===1&&h.s.timer?.ms===900000});
 check("retry succeeds after bridge recovers",()=>{const h=make();h.control.fail=true;h.request();const t=h.s.timer;h.control.fail=false;h.clock.now+=900000;t.fn();return h.calls.length===2&&h.s.laeuft&&h.calls[1].kennung>h.calls[0].kennung});
 check("changed location bypasses failed key cooldown",()=>{const h=make();h.control.fail=true;h.request();h.control.fail=false;h.setOrt("54321 Other");h.request();return h.calls.length===2&&h.calls[1].ort==="54321 Other"&&h.s.laeuft});
 check("retry respects disabled weather",()=>{const h=make();h.control.fail=true;h.request();const t=h.s.timer;h.settings.wetter=false;h.control.fail=false;h.clock.now+=900000;t.fn();return h.calls.length===1&&!h.s.laeuft});
 check("approximate location permission unchanged",()=>{const h=make();h.setOrt("");h.settings.wetterOhneOrtAbrufen=true;h.request();return h.calls[0].ohneOrtAbrufen===true&&h.calls[0].ort===""});
 return results;
}
for(const p of process.argv.slice(2)){const s=fs.readFileSync(p,"utf8");if(s.split(old).length!==2||s.split(corrOld).length!==2)throw Error("Unexpected source: "+p);const c=s.replace(old,replacement),both=c.replace(corrOld,corrNew);if(c.replace(replacement,old)!==s||both!==s.replace(corrOld,corrNew).replace(old,replacement))throw Error("Round-trip/order");new Function(c);new Function(both);const before=probe(s),after=probe(c),combined=probe(both);console.log(JSON.stringify({p,before,after,combined},null,2));if(!after.every(x=>x.pass)||!combined.every(x=>x.pass))process.exitCode=1;}
