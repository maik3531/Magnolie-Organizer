const fs=require("node:fs");
// Run: node 194-weather-deadline-20261215-probe.cjs <unmodified-main-or-release-anwendung.js> [...]
// This executes only actual weather methods with controlled clock/transport. No provider request.

function once(s,a,b){if(s.indexOf(a)<0||s.indexOf(a)!==s.lastIndexOf(a))throw Error("Non-unique source anchor: "+a.slice(0,100));return s.replace(a,b);}

function prior(s){
  s=once(s,`      if (Number(nutzlast.kennung) &&
        Number(nutzlast.kennung) !== wetterStand.kennung) return;`,`      if (!wetterStand.laeuft || !Number.isSafeInteger(nutzlast.kennung) ||
        nutzlast.kennung <= 0 || nutzlast.kennung !== wetterStand.kennung) return;`);
  return once(s,`    Bruecke.sende({ cmd: "wetter", ort: ort,
      ohneOrtAbrufen: !!DATEN.einstellungen.allgemein.wetterOhneOrtAbrufen,
      kennung: wetterStand.kennung });`,`    if (!Bruecke.sende({ cmd: "wetter", ort: ort,
      ohneOrtAbrufen: !!DATEN.einstellungen.allgemein.wetterOhneOrtAbrufen,
      kennung: wetterStand.kennung })) {
      wetterStand.kennung += 1;
      wetterStand.laeuft = false;
      wetterStand.angefragt = "";
      wetterStand.schluessel = schluessel;
      wetterStand.zeit = Date.now();
      wetterStand.daten = null;
      wetterStand.fehler = _("Retrieval failed.");
      planeWetterAktualisierung();
    }`);
}

function changes(s){
 const a=`  const wetterStand = { laeuft: false, angefragt: "", schluessel: "",
    kennung: 0, zeit: 0, daten: null, fehler: "", ohneOrt: false, timer: null };`;
 const b=`  const wetterStand = { laeuft: false, angefragt: "", schluessel: "",
    kennung: 0, zeit: 0, daten: null, fehler: "", ohneOrt: false, timer: null,
    antwortTimer: null, anfrageBuch: null, anfrageFreigabe: false };`;
 const start=s.indexOf("  function planeWetterAktualisierung() {"), end=s.indexOf("  function zeichneWetter(", start);
 if(start<0||end<0)throw Error("Weather methods not found");
 const old=s.slice(start,end).trimEnd();
 const updated=`  function wetterAnfrageAktuell() {
    return wetterStand.laeuft && !gesperrt && Bruecke.vorhanden &&
      !!DATEN.einstellungen.allgemein.wetter && wetterStand.anfrageBuch === DATEN &&
      wetterStand.angefragt === wetterSchluessel() &&
      wetterStand.anfrageFreigabe === !!DATEN.einstellungen.allgemein.wetterOhneOrtAbrufen;
  }

  function beendeWetterAnfrage() {
    clearTimeout(wetterStand.antwortTimer);
    wetterStand.antwortTimer = null;
    wetterStand.laeuft = false;
    wetterStand.angefragt = "";
    wetterStand.anfrageBuch = null;
    wetterStand.anfrageFreigabe = false;
  }

  function verwerfeWetterAnfrage() {
    if (wetterStand.laeuft) wetterStand.kennung += 1;
    beendeWetterAnfrage();
  }

  function wetterAnfrageFehlgeschlagen(kennung) {
    if (!wetterStand.laeuft || wetterStand.kennung !== kennung) return false;
    if (!wetterAnfrageAktuell()) {
      verwerfeWetterAnfrage();
      return false;
    }
    const schluessel = wetterStand.angefragt;
    verwerfeWetterAnfrage();
    wetterStand.schluessel = schluessel;
    wetterStand.zeit = Date.now();
    wetterStand.daten = null;
    wetterStand.fehler = _("Retrieval failed.");
    planeWetterAktualisierung();
    return true;
  }

  function planeWetterAktualisierung() {
    clearTimeout(wetterStand.timer);
    wetterStand.timer = null;
    if (wetterStand.laeuft) {
      if (wetterAnfrageAktuell()) return;
      verwerfeWetterAnfrage();
    }
    if (gesperrt || !DATEN.einstellungen.allgemein.wetter || !Bruecke.vorhanden ||
      !wetterStand.zeit || wetterStand.ohneOrt) return;
    const abstand = wetterStand.daten ? wetterIntervallMillis() : 15 * 60 * 1000;
    const warten = Math.max(1000, abstand - (Date.now() - wetterStand.zeit));
    wetterStand.timer = setTimeout(() => {
      wetterStand.timer = null;
      fordereWetterAn();
    }, warten);
  }

  function fordereWetterAn() {
    if (wetterStand.laeuft) {
      if (wetterAnfrageAktuell()) return;
      verwerfeWetterAnfrage();
    }
    if (gesperrt || !DATEN.einstellungen.allgemein.wetter || !Bruecke.vorhanden) return;
    const ort = wetterOrtAusAbsender();
    const schluessel = wetterSchluessel();
    if (wetterStand.schluessel === schluessel &&
      Date.now() - wetterStand.zeit < (wetterStand.daten
        ? wetterIntervallMillis() : 15 * 60 * 1000)) {
      planeWetterAktualisierung();
      return;
    }
    clearTimeout(wetterStand.timer);
    wetterStand.timer = null;
    wetterStand.laeuft = true;
    wetterStand.angefragt = schluessel;
    wetterStand.kennung += 1;
    wetterStand.anfrageBuch = DATEN;
    wetterStand.anfrageFreigabe = !!DATEN.einstellungen.allgemein.wetterOhneOrtAbrufen;
    wetterStand.fehler = "";
    wetterStand.ohneOrt = false;
    const kennung = wetterStand.kennung;
    // The native provider budget is 30 s; leave time for bridge dispatch.
    wetterStand.antwortTimer = setTimeout(() => {
      if (wetterAnfrageFehlgeschlagen(kennung) && zustand.sektion === "kalender") zeichneAlles();
    }, 45000);
    if (!Bruecke.sende({ cmd: "wetter", ort: ort,
      ohneOrtAbrufen: wetterStand.anfrageFreigabe, kennung: kennung })) {
      wetterAnfrageFehlgeschlagen(kennung);
    }
  }`;
 const oldcb=`      if (!wetterStand.laeuft || !Number.isSafeInteger(nutzlast.kennung) ||
        nutzlast.kennung <= 0 || nutzlast.kennung !== wetterStand.kennung) return;
      wetterStand.laeuft = false;
      wetterStand.schluessel = wetterStand.angefragt;`;
 const newcb=`      if (!wetterStand.laeuft || !Number.isSafeInteger(nutzlast.kennung) ||
        nutzlast.kennung <= 0 || nutzlast.kennung !== wetterStand.kennung) return;
      if (!wetterAnfrageAktuell()) {
        verwerfeWetterAnfrage();
        return;
      }
      wetterStand.schluessel = wetterStand.angefragt;
      beendeWetterAnfrage();`;
 const oldsettings=`      if (erlaubnisVorher !== a.wetterOhneOrtAbrufen) {
        wetterStand.kennung += 1;
        wetterStand.laeuft = false;
        wetterStand.angefragt = "";
      }`;
 const newsettings=`      if (!a.wetter || erlaubnisVorher !== a.wetterOhneOrtAbrufen) {
        verwerfeWetterAnfrage();
      }`;
 return [[a,b],[old,updated],[oldcb,newcb],[oldsettings,newsettings]];
}

function transform(s, pairs){for(const [a,b] of pairs)s=once(s,a,b);return s;}

function probe(s){
 const get=(name)=>{const a=s.indexOf("  function "+name+"("),b=s.indexOf("\n  function ",a+1);if(a<0||b<0)throw Error("missing "+name);return s.slice(a,b).trimEnd();};
 const state=s.slice(s.indexOf("  const wetterStand ="),s.indexOf(";",s.indexOf("  const wetterStand ="))+1);
 const methods=s.slice(s.indexOf(s.includes("  function wetterCacheAktuell()")?"  function wetterCacheAktuell()":s.includes("  function wetterAnfrageAktuell()")?"  function wetterAnfrageAktuell()":"  function planeWetterAktualisierung()"),s.indexOf("  function zeichneWetter("));
 const cb=s.slice(s.indexOf("    wetterErgebnis(nutzlast)"),s.indexOf("    feiertageErgebnis(nutzlast)"));
 const factory=new Function(`
 let now=1000000, next=0, events=new Map(), sends=[], redraws=0, sendOK=true, gesperrt=false;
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
    replace:()=>{DATEN=newBook();}, bridge:value=>Bruecke.vorhanden=value, fail:()=>sendOK=false};
 `);
 const cases=[];
 const check=(name,fn)=>{try{const ok=fn(factory());cases.push({name,pass:!!ok});}catch(e){cases.push({name,pass:false,error:String(e)});}};
 check("missing answer releases request at 45s",h=>{h.start();h.tick(44999);if(!h.state.laeuft)return false;h.tick(1);return !h.state.laeuft&&h.state.fehler==="Retrieval failed."&&h.state.zeit===h.now()&&h.redraws()===1;});
 check("timeout schedules one retry at existing 15min interval",h=>{h.start();h.tick(45000);h.tick(899999);if(h.sends.length!==1)return false;h.tick(1);return h.sends.length===2&&h.state.laeuft;});
 check("late answer after timeout cannot overwrite failure",h=>{h.start();const id=h.sends[0].kennung;h.tick(45000);h.reply(id);return !h.state.daten&&h.state.fehler==="Retrieval failed.";});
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
 check("dispatch false still releases immediately",h=>{h.fail();h.start();return !h.state.laeuft&&h.state.fehler==="Retrieval failed."&&h.events.size===1;});
 check("no-location result stays silent without retry",h=>{h.start();h.reply(h.sends[0].kennung,{ohneOrt:true,tage:[]});h.tick(945001);return !h.state.laeuft&&h.state.ohneOrt&&h.sends.length===1&&h.events.size===0;});
 check("valid negative result keeps existing error backoff",h=>{h.start();h.reply(h.sends[0].kennung,{ok:false,fehler:"synthetic failure"});return h.state.fehler==="synthetic failure"&&!h.state.laeuft&&h.events.size===1;});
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
 return cases;
}

function cacheChanges(s){
 return [
 ["    antwortTimer: null, anfrageBuch: null, anfrageFreigabe: false };","    antwortTimer: null, anfrageBuch: null, anfrageFreigabe: false,\n    cacheBuch: new WeakSet(), cacheFreigabe: false };"],
 ["  function wetterAnfrageAktuell() {",`  function wetterCacheAktuell() {
    return !gesperrt && !!DATEN.einstellungen.allgemein.wetter &&
      wetterStand.cacheBuch.has(DATEN) &&
      wetterStand.cacheFreigabe === !!DATEN.einstellungen.allgemein.wetterOhneOrtAbrufen &&
      wetterStand.schluessel === wetterSchluessel();
  }

  function wetterCacheBinden() {
    wetterStand.cacheBuch = new WeakSet([DATEN]);
    wetterStand.cacheFreigabe = !!DATEN.einstellungen.allgemein.wetterOhneOrtAbrufen;
  }

  function verwerfeWetterCache() {
    clearTimeout(wetterStand.timer);
    wetterStand.timer = null;
    wetterStand.schluessel = "";
    wetterStand.zeit = 0;
    wetterStand.daten = null;
    wetterStand.fehler = "";
    wetterStand.ohneOrt = false;
    wetterStand.cacheBuch = new WeakSet();
    wetterStand.cacheFreigabe = false;
  }

  function wetterAnfrageAktuell() {`],
 ["    wetterStand.schluessel = schluessel;\n    wetterStand.zeit = Date.now();","    wetterStand.schluessel = schluessel;\n    wetterCacheBinden();\n    wetterStand.zeit = Date.now();"],
 ["    if (gesperrt || !DATEN.einstellungen.allgemein.wetter || !Bruecke.vorhanden ||\n      !wetterStand.zeit || wetterStand.ohneOrt) return;","    if (!wetterCacheAktuell()) {\n      verwerfeWetterCache();\n      return;\n    }\n    if (!Bruecke.vorhanden || !wetterStand.zeit || wetterStand.ohneOrt) return;"],
 ["    if (gesperrt || !DATEN.einstellungen.allgemein.wetter || !Bruecke.vorhanden) return;\n    const ort = wetterOrtAusAbsender();","    if (!wetterCacheAktuell()) verwerfeWetterCache();\n    if (gesperrt || !DATEN.einstellungen.allgemein.wetter || !Bruecke.vorhanden) return;\n    const ort = wetterOrtAusAbsender();"],
 ["    const aktuellerSchluessel = wetterSchluessel();\n    const passt = !Bruecke.vorhanden || wetterStand.schluessel === aktuellerSchluessel;","    const passt = wetterCacheAktuell();"],
 ["    if (!DATEN.einstellungen.allgemein.wetter || !wetterStand.daten) return null;\n    const schluessel = wetterSchluessel();\n    if (Bruecke.vorhanden && wetterStand.schluessel !== schluessel) return null;","    if (!wetterCacheAktuell() || !wetterStand.daten) return null;"],
 ["      wetterStand.schluessel = wetterStand.angefragt;\n      beendeWetterAnfrage();","      wetterStand.schluessel = wetterStand.angefragt;\n      wetterCacheBinden();\n      beendeWetterAnfrage();"]
 ];
}

for(const path of process.argv.slice(2)){const src=fs.readFileSync(path,"utf8"),p=prior(src),base=transform(p,changes(p)),candidate=transform(base,cacheChanges(base));new Function(base);new Function(candidate);const before=probe(base),after=probe(candidate);console.log(JSON.stringify({path,before,after},null,2));if(after.some(x=>!x.pass))process.exitCode=1;}
