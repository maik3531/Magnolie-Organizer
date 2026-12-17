// Run with Node: node 194-weather-web-rebase-20261217-probe.cjs <anwendung.js> [...]
// Extracted real product functions; simulated clock, transport, books and DOM.
const fs=require("node:fs");
function probe(s){
 const get=(name)=>{const a=s.indexOf("  function "+name+"("),b=s.indexOf("\n  function ",a+1);if(a<0||b<0)throw Error("missing "+name);return s.slice(a,b).trimEnd();};
 const state=s.slice(s.indexOf("  const wetterStand ="),s.indexOf(";",s.indexOf("  const wetterStand ="))+1);
 const methods=s.slice(s.indexOf(s.includes("  function wetterCacheAktuell()")?"  function wetterCacheAktuell()":s.includes("  function wetterAnfrageAktuell()")?"  function wetterAnfrageAktuell()":"  function planeWetterAktualisierung()"),s.indexOf("  function zeichneWetter("));
 const cb=s.slice(s.indexOf("    wetterErgebnis(nutzlast)"),s.indexOf("    feiertageErgebnis(nutzlast)"));
 const factory=new Function(`
 const window={}; let now=1000000, next=0, events=new Map(), sends=[], redraws=0, sendOK=true, gesperrt=false;
 const Date={now:()=>now}, setTimeout=(fn,ms)=>{events.set(++next,{fn,at:now+ms});return next;}, clearTimeout=id=>events.delete(id);
 const newBook=()=>({einstellungen:{allgemein:{wetter:true,wetterOhneOrtAbrufen:false,wetterIntervall:180},adressen:{absender:"12345 Testort"}}});
 let DATEN=newBook(); const Bruecke={vorhanden:true,sende:v=>{sends.push({...v});return sendOK;}};
 const _=s=>s, gueltigesISO=s=>/^\\d{4}-\\d{2}-\\d{2}$/.test(s), zustand={sektion:"kalender"}, zeichneAlles=()=>{redraws++;};
 ${state}
 ${get("wetterOrtAusAbsender")}
 ${get("wetterSchluessel")}
 ${get("wetterIntervallMillis")}
 ${methods}
 const el=(tag,cls,label)=>({tag,cls,label,children:[],classList:{add(){}},setAttribute(){},append(...nodes){this.children.push(...nodes);}});
 const wetterZeichen=()=>el("svg"), temperaturSpanne=()=>"1/4", tageDiff=()=>1, isoHeute=()=>"2026-12-15", wochentagName=()=>"Wed", ausISO=()=>({getDay:()=>3});
 ${get("zeichneWetter")}
 ${get("wetterImWochentag")}
 const App={${cb}};
 return {weekly:()=>wetterImWochentag("2026-12-16"), month:()=>{const root=el("root");zeichneWetter(root);return JSON.stringify(root);}, start:fordereWetterAn, plan:planeWetterAktualisierung, state:wetterStand, sends, events, redraws:()=>redraws, now:()=>now,
    tick:ms=>{const target=now+ms;let steps=0;while(true){const due=[...events].filter(([_,e])=>e.at<=target).sort((a,b)=>a[1].at-b[1].at)[0];if(!due)break;if(++steps>100)throw Error("timer spin");events.delete(due[0]);now=due[1].at;due[1].fn();}now=target;},
    reply:(kennung, extra={})=>App.wetterErgebnis({kennung,ort:"Testort",quelle:"adresse",anbieter:"wttr.in",tage:[{datum:"2026-12-16",min:1,max:4,code:113,beschreibung:"synthetic"}],...extra}),
    addr:value=>DATEN.einstellungen.adressen.absender=value,
    perm:value=>DATEN.einstellungen.allgemein.wetterOhneOrtAbrufen=value,
    enabled:value=>DATEN.einstellungen.allgemein.wetter=value,
    lock:value=>gesperrt=value,
    replace:()=>{DATEN=newBook();}, bridge:value=>Bruecke.vorhanden=value, fail:()=>sendOK=false, port:(key)=>window[key]=true};
 `);
 const cases=[];
 const check=(name,fn)=>{try{const ok=fn(factory());cases.push({name,pass:!!ok});}catch(e){cases.push({name,pass:false,error:String(e)});}};
 check("missing answer releases request at 45s",h=>{h.start();h.tick(44999);if(!h.state.laeuft)return false;h.tick(1);return !h.state.laeuft&&!h.state.daten&&h.state.zeit===h.now()&&h.redraws()===1;});
 check("timeout schedules one retry at existing 15min interval",h=>{h.start();h.tick(45000);h.tick(899999);if(h.sends.length!==1)return false;h.tick(1);return h.sends.length===2&&h.state.laeuft;});
 check("late answer after timeout cannot overwrite failure",h=>{h.start();const id=h.sends[0].kennung;h.tick(45000);h.reply(id);return !h.state.daten&&!h.state.daten;});
 check("successful reply cancels watchdog and preserves forecast",h=>{h.start();h.tick(20000);h.reply(h.sends[0].kennung);h.tick(45000);return h.state.daten?.tage[0].max===4&&!h.state.laeuft&&h.sends.length===1&&h.events.size===1;});
 check("ordinary refresh interval unchanged",h=>{h.start();h.reply(h.sends[0].kennung);h.tick(10799999);if(h.sends.length!==1)return false;h.tick(1);return h.sends.length===2;});
 check("same current request is deduplicated",h=>{h.start();h.tick(1000);h.start();return h.sends.length===1;});
 check("old location deadline cannot terminate replacement",h=>{h.start();h.tick(20000);h.addr("54321 Other");h.start();const id=h.sends[1].kennung;h.tick(25000);return h.state.laeuft&&h.state.kennung===id&&h.sends.length===2;});
 check("late result after address change before next request rejected",h=>{h.start();h.addr("54321 Other");h.reply(h.sends[0].kennung);return !h.state.daten&&!h.state.laeuft;});
 check("same-address new book gets independent request",h=>{h.start();h.replace();h.start();return h.sends.length===2&&h.sends[0].kennung!==h.sends[1].kennung;});
 check("new book rejects previous pending result",h=>{h.start();h.replace();h.reply(h.sends[0].kennung);return !h.state.daten&&!h.state.laeuft;});
 check("same-address permission change invalidates response",h=>{h.start();h.perm(true);h.reply(h.sends[0].kennung);return !h.state.daten&&!h.state.laeuft;});
 check("disabled weather does not retry timed-out request",h=>{h.start();h.enabled(false);h.tick(945001);return !h.state.laeuft&&h.sends.length===1&&h.events.size===0;});
 check("locked state does not retry timed-out request",h=>{h.start();h.lock(true);h.tick(945001);return !h.state.laeuft&&h.sends.length===1&&h.events.size===0;});
 check("bridge loss does not retry timed-out request",h=>{h.start();h.bridge(false);h.tick(945001);return !h.state.laeuft&&h.sends.length===1&&h.events.size===0;});
 check("dispatch false still releases immediately",h=>{h.fail();h.start();return !h.state.laeuft&&!h.state.daten&&h.events.size===1;});
 check("no-location result stays silent without retry",h=>{h.start();h.reply(h.sends[0].kennung,{ohneOrt:true,tage:[]});h.tick(945001);return !h.state.laeuft&&h.state.ohneOrt&&h.sends.length===1&&h.events.size===0;});
 check("valid negative result keeps existing error backoff",h=>{h.start();h.reply(h.sends[0].kennung,{ok:false,fehler:"synthetic failure"});return !h.state.daten&&!h.state.laeuft&&h.events.size===1;});
 check("replanning while pending cannot shorten response deadline",h=>{h.start();h.tick(10000);h.plan();h.tick(34999);if(!h.state.laeuft)return false;h.tick(1);return !h.state.laeuft;});
 check("duplicate result after success ignored",h=>{h.start();let id=h.sends[0].kennung;h.reply(id);h.reply(id,{fehler:"duplicate"});return h.state.daten?.tage.length===1&&!h.state.fehler;});

 const fill=h=>{h.start();h.reply(h.sends[0].kennung);};
 check("cache same book valid in weekly view",h=>{fill(h);return !!h.weekly();});
 check("cache same book valid in monthly view",h=>{fill(h);return h.month().includes("Testort")&&h.sends.length===1;});
 check("same-address replacement book hides weekly cache",h=>{fill(h);h.replace();return h.weekly()===null;});
 check("same-address replacement book hides monthly cache and requests fresh",h=>{fill(h);h.replace();return !h.month().includes("Testort")&&h.sends.length===2;});
 check("same-address replacement book bypasses old freshness",h=>{fill(h);h.replace();h.start();return h.sends.length===2&&h.state.daten===null;});
 check("changed permission hides existing weekly cache",h=>{fill(h);h.perm(true);return h.weekly()===null;});
 check("changed permission hides existing monthly cache",h=>{fill(h);h.perm(true);return !h.month().includes("Testort")&&h.sends.length===2;});
 check("old no-location result not reused in replacement book",h=>{h.start();h.reply(h.sends[0].kennung,{ohneOrt:true,tage:[]});h.replace();h.start();return h.sends.length===2&&h.state.ohneOrt===false;});
 check("old failure does not delay replacement book",h=>{h.start();h.reply(h.sends[0].kennung,{ok:false,fehler:"synthetic failure"});h.replace();h.start();return h.sends.length===2&&!h.state.fehler;});
 check("timeout cache not reused in replacement book",h=>{h.start();h.tick(45000);h.replace();h.start();return h.sends.length===2&&!h.state.fehler;});
 check("locked weekly cache not shown",h=>{fill(h);h.lock(true);return h.weekly()===null;});
 check("disabled then replanned clears cache before reenable",h=>{fill(h);h.enabled(false);h.plan();h.enabled(true);h.start();return h.sends.length===2&&h.state.daten===null;});
 check("old scheduled refresh removed on book change",h=>{fill(h);h.replace();h.plan();return h.events.size===0&&h.state.daten===null;});
 check("new book fresh response visible",h=>{fill(h);h.replace();h.start();if(h.sends.length!==2)return false;h.reply(h.sends[1].kennung);return !!h.weekly()&&h.month().includes("Testort");});
 check("missing native data renders no weather box",h=>{const html=h.month();return !html.includes("wetter-kasten")&&h.sends.length===1;});
 check("negative answer hides earlier forecast without error text",h=>{fill(h);h.tick(10800000);h.reply(h.sends[1].kennung,{ok:false,fehler:"synthetic failure"});const html=h.month();return !html.includes("wetter-kasten")&&!html.includes("synthetic failure");});
 check("empty forecast remains hidden",h=>{h.start();h.reply(h.sends[0].kennung,{tage:[]});return !h.month().includes("wetter-kasten");});
 check("invalid id rejected while pending",h=>{h.start();h.reply(0);h.reply(String(h.sends[0].kennung));return h.state.laeuft&&!h.state.daten;});
 if(s.includes("if (window.MacBeta || window.Tablet) return;")){
 check("Mac projection cannot dispatch",h=>{h.port("MacBeta");h.start();return h.sends.length===0;});
 check("Tablet projection cannot dispatch",h=>{h.port("Tablet");h.start();return h.sends.length===0;});
 }
 return cases;
}


for(const path of process.argv.slice(2)){const src=fs.readFileSync(path,"utf8");new Function(src);const cases=probe(src);console.log(JSON.stringify({path,cases},null,2));if(cases.some(x=>!x.pass))process.exitCode=1;}
