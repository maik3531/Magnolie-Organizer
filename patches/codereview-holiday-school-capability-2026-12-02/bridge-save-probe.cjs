// Refs #860: actual composed JS bridge and save lane, controlled host ACK (not native file I/O).
async function bridgeProbe(source) {
  function extract(a,b) {const i=source.indexOf(a),j=source.indexOf(b,i);if(i<0||j<0)throw Error("Missing "+a);return source.slice(i,j);}
  function func(n){const k=source.indexOf("  function "+n+"(");if(k<0)throw Error("missing "+n);const e=source.indexOf("\n  }",k);return source.slice(k,e+4)}
  const registry=extract("  const holidaySourceRouting =","  // END GENERATED HOLIDAY SOURCE ROUTING");
  const countries=extract("  const LAENDER = [","\n  ];")+"\n  ];";
  const state=extract("  let feiertageLaufen = false;","\n  function starteSetupFerienAbruf(");
  const bridge=extract("  let holidaySchoolScopesV1 = false;","\n  let speicherTimer");
  const reply=extract("    feiertageErgebnis(nutzlast) {","\n    regionalStand(");
  const ack=extract("    gespeichert(ergebnis) {","\n    contributorGeprueft(");
  const names=["enumWert","ausISO","isoVon","gueltigesISO","feiertagRegionen","feiertagRegionsformGueltig","feiertagMetadaten","feiertagHerkunft","kalenderQuellenRegel","kalenderRegionaleQuellenGebiete","kalenderQuellenZustaendig","kalenderRegionaleLegacyZeile","kalenderQuelle","normalisiereFeiertagsQuellenNachweise","feiertagGepruefteQuelle","feiertagQuelltyp","feiertagGebietIstGewaehlt","istGanzerGesetzlicherFeiertag","istEchterFerientag","feiertagLand","feiertagPasstZurAuswahl","kalenderGebietGiltIn","hatSchulferiengruppen","schulferienOhneRegion","legacySchulbereich","expliziteSchulbereiche","normalisiereSchulbereichAuswahl","schulbereichAbrufKompatibel","normalisiereFeiertagsAbrufNachweis","normalisiereFeiertagsAbrufVerlauf","feiertagsAuswahlPasst","ortStandText","wendeFeiertageDatenAn","effektiveFeiertagsAuswahl","feiertagsAbrufDaten","feiertagsAntwortScopePasst","beendeGuiFeiertagsAnfrage","guiFeiertagsAnfrageAktuell","guiFeiertagsAbrufFehler","starteFeiertage","mcpNativeAufruf","mcpNativeAntwort","mcpSchreiben","mcpFeiertagWerkzeuge","speicherWartezeit","planeSpeichern","speichereJetzt","pumpeSpeichern","nachDauerhaftemSpeichern","beendeSpeicherAktionen","speicherFehlgeschlagen"];
  const fixture=String.raw`
    const msgid=x=>x, _=x=>x, S=x=>String(x??""), pad2=x=>String(x).padStart(2,"0");
    const uebersetzt=(s,v)=>s.replace(/%\(([^)]+)\)s/g,(_,k)=>String(v[k]));
    const uebersetztMehrzahl=(a,b,n)=>uebersetzt(n===1?a:b,{count:n});
    let DATEN, initialisiert=true, antwortErhalten=true, gesperrt=false;
    let sent=[], messages=[], timers=new Map(), seq=0, timerSeq=0, status="", statusOK=false;
    const window={__MAGNOLIE_BRUECKE__:"probe",webkit:{messageHandlers:{probe:{postMessage:text=>sent.push(JSON.parse(text))}}}};
    const crypto={randomUUID:()=> "request-"+(++seq)};
    const setTimeout=(fn,ms)=>{let id=++timerSeq;timers.set(id,{fn,ms});return id;},clearTimeout=id=>timers.delete(id);
    const button={disabled:false},stand={textContent:""},overlay={classList:{contains:()=>true}};
    const $=s=>s==="#ort-abrufen"?button:s==="#ort-stand"?stand:s==="#einstellungen-schleier"?overlay:null;
    const document={querySelector:()=>null};
    const uid=()=>"fixture-"+(++seq), zettel=s=>messages.push(s), ortStandAktualisieren=()=>{stand.textContent=ortStandText();};
    const zeichneAlles=()=>{},baueEinstellungen=()=>{},sichereNotizSnapshot=()=>{},setzeSpeicherStatus=(s,ok)=>{status=s;statusOK=ok;};
    const zeitAbgleichAutomatisch=()=>{},personalConnectionStartPruefen=()=>{},starteOriginalKontaktUpdates=()=>{},originalKontaktUpdatesWiderrufen=()=>{},kontaktAssistentSpeicherFehler=()=>{};
    const organizerDatumzeitTeile=()=>({stunde:12,minute:0});
    const mcpEditorPruefen=()=>{},editorIstGeaendert=()=>false,planeTelefonKontaktGruppen=()=>{},kopie=v=>JSON.parse(JSON.stringify(v));
    const personalSyncHash=async v=>"revision:"+v;
    const MagnolieMcp={ToolError:class extends Error{constructor(code,msg){super(msg);this.code=code;}}};
    let mcpSchreibKette=Promise.resolve(),mcpNativeAnfragen=new Map();
    const signal={aborted:false,addEventListener(){},removeEventListener(){}};
    let speicherTimer=null, speicherAntwortTimer=null, letzterSpeicherText=null, wartenderSpeicherText=null,laufenderSpeicher=null,beendenGewuenscht=false,wartendeSpeicherAktionen=[],naechsteSpeicherId=1,letzterSpeicherSha256="";
    let terminIndexVeraltet=false,jahrestagIndexVeraltet=false,baumSpeicherNachweis=null,originalKontaktSpeicher=null,originalKontaktLetzterAck=null,originalKontaktDauerNachweis=null,originalKontaktGeneration=0,originalKontaktFreigaben=0,ausstehendeAdressbuchBaseline=null,kontaktSyncPruefungLauf=false,syncLaeuft=false,speicherTextV1=false,speicherTextV2=false;
  `;
  const tests=String.raw`
    const profile=holidaySourceRouting.sources["pl-men-general"],region=profile.regions[0];
    const scope={version:1,country:"PL",region,scope:profile.scope};
    const selection={land:"PL",region,alleRegionen:false,ferien:true,regionName:region,schulbereichAuswahl:scope};
    const pub={id:"public",art:"public-holiday",country:"PL",nationwide:true,region:"",regions:[],name:"Fixture public holiday",von:"2027-01-01",bis:"2027-01-01"};
    const row={...pub,id:"old-school",art:"school-holiday",nationwide:false,region,regions:[region],name:"Fixture prior school row",sourceId:"pl-men-general",sourceRevision:profile.revision,sourceRecordId:"fixture-old",sourceScope:profile.scope};
    const proof={country:"PL",region,art:"school-holiday",year:2027,sourceId:"pl-men-general",sourceRevision:profile.revision,status:"verified",scope:profile.scope};
    const oldReceipt={land:"PL",region,ferien:true,alleRegionen:false,jahre:[2027],offeneJahre:[],offeneFeiertagsJahre:[],quellen:[proof]};
    const warn="School holiday coverage could not be confirmed for ";
    function reset(capability) {
      DATEN={version:6,syncEpoch:"fixture-epoch",syncMetadaten:{syncEpoch:"fixture-epoch"},einstellungen:{ort:kopie(selection)},feiertage:[kopie(row)],termine:[{id:"unrelated-event",titel:"Keep"}],notizen:[],aufgaben:[],kontakte:[]};
      DATEN.einstellungen.ort.abrufNachweis=kopie(oldReceipt);
      DATEN.einstellungen.ort.abrufVerlauf=normalisiereFeiertagsAbrufVerlauf([],oldReceipt);
      sent=[];messages=[];timers.clear();status="";statusOK=false;button.disabled=false;
      holidaySchoolScopesV1=capability;holidayHostEpoch++;feiertageLaufen=false;feiertageAnfrage=null;
      speicherTimer=speicherAntwortTimer=laufenderSpeicher=wartenderSpeicherText=null;
      wartendeSpeicherAktionen=[];letzterSpeicherText=JSON.stringify(DATEN);letzterSpeicherSha256="";beendenGewuenscht=false;
    }
    const last=cmd=>sent.filter(x=>x.cmd===cmd).at(-1);
    const settle=async pred=>{for(let i=0;i<80;i++){if(pred())return;await Promise.resolve();}throw Error("no expected event");};
    const check=(name,condition)=>{if(!condition)throw Error(name);};
    const results=[];
    function verifyBook(book,capability){
      const o=book.einstellungen.ort;
      check("school selection retained",JSON.stringify(o.schulbereichAuswahl)===JSON.stringify(scope)&&o.ferien===true);
      check("unrelated calendar entry retained",book.termine[0].id==="unrelated-event");
      check("old school row retained",book.feiertage.some(x=>x.id==="old-school"&&x.sourceRecordId==="fixture-old"));
      check("new public row imported",book.feiertage.some(x=>x.name==="Fixture public holiday"));
      if(!capability){
        check("earlier source receipt retained",o.abrufVerlauf.some(x=>x.quellen?.some(p=>p.sourceId==="pl-men-general")));
        check("skipped school marker persisted",o.abrufNachweis.ferienNichtAbgerufen===true&&o.abrufNachweis.offeneJahre.includes(2027)&&o.abrufNachweis.ferien===false);
      }
    }
    async function run(lane,capability,badAck=false,wrongReply=false){
      reset(capability);
      const baseline=JSON.stringify(DATEN);let pending, settled=false, value, error;
      if(lane==="GUI")starteFeiertage([2027]);
      else {
        const tools=mcpFeiertagWerkzeuge(), read=await tools.find(x=>x.name==="organizer_holidays_read").call();
        pending=tools.find(x=>x.name==="organizer_holidays_retrieve").call({expected_revision:read.revision,years:[2027]},signal);
        pending.then(v=>{settled=true;value=v},e=>{settled=true;error=e});
        await settle(()=>!!last("feiertage")||settled);
        if(error)throw error;
      }
      const req=last("feiertage");
      check("request scope",req.ferien===capability&&(capability?JSON.stringify(req.schoolScopes)===JSON.stringify([scope]):!Object.hasOwn(req,"schoolScopes")));
      const response={requestId:req.requestId,jahre:[2027],feiertage:[pub],abrufbereiche:[],quellen:[],...(req.schoolScopes?{schoolScopes:req.schoolScopes}:{})};
      if(wrongReply)response.jahre=[2028];
      App.feiertageErgebnis(response);
      if(wrongReply){
        if(pending)await settle(()=>settled);
        check("mismatched year cannot modify book",JSON.stringify(DATEN)===baseline&&!last("speichern")&&!feiertageLaufen);
        if(pending)check("MCP rejects mismatched year",error?.code==="native_operation_failed");
        return {lane,capability,case:"wrong-year",pass:true};
      }
      if(lane==="GUI"){check("GUI scheduled save",speicherTimer!==null);timers.get(speicherTimer).fn();}
      else {await settle(()=>!!last("speichern")||settled);if(error)throw error;}
      const save=last("speichern");
      check("actual bridge sends whole book",typeof save.text==="string"&&Number.isSafeInteger(save.id));
      verifyBook(JSON.parse(save.text),capability);
      App.gespeichert({id:save.id+100,ok:true,committed:true,standSha256:"a".repeat(64)});
      await Promise.resolve();
      check("wrong SaveACK cannot confirm",laufenderSpeicher?.id===save.id&&!statusOK&&!settled);
      if(badAck){
        App.gespeichert({id:save.id,ok:false,fehler:"fixture write error"});
        if(pending)await settle(()=>settled);
        check("failed save not confirmed",!statusOK&&letzterSpeicherText===null);
        if(pending)check("MCP rejects failed save",error?.code==="save_failed");
        return {lane,capability,case:"save-error",pass:true};
      }
      // Controlled host ACK, not evidence that a native file was written.
      App.gespeichert({id:save.id,ok:true,committed:true,standSha256:"a".repeat(64)});
      if(pending)await settle(()=>settled);
      check("correct SaveACK releases only current save",!laufenderSpeicher&&statusOK&&letzterSpeicherText===save.text);
      if(pending)check("MCP reports persistence only after ACK",value?.persisted===true&&!error);
      const book=JSON.parse(save.text), o=book.einstellungen.ort;
      o.abrufNachweis=normalisiereFeiertagsAbrufNachweis(o.abrufNachweis,true);
      o.abrufVerlauf=normalisiereFeiertagsAbrufVerlauf(o.abrufVerlauf,o.abrufNachweis);
      o.schulbereichAuswahl=normalisiereSchulbereichAuswahl(o,o);
      DATEN=book;
      verifyBook(book,capability);
      if(!capability)check("warning after relevant normalizer roundtrip",ortStandText().includes(warn+"2027"));
      return {lane,capability,case:"success",pass:true,request:req,baseline,save};
    }
    for(const lane of ["GUI","MCP"])for(const capability of [false,true])for(const mode of ["success","wrong-year","save-error"]){
      try{results.push(await run(lane,capability,mode==="save-error",mode==="wrong-year"));}
      catch(e){results.push({lane,capability,case:mode,pass:false,error:String(e),stack:String(e.stack).split("\n").slice(0,5).join("\n")});}
    }
    return results;
  `;
  return new Function(fixture+"\n"+registry+"\n"+countries+"\n"+state+"\n"+bridge+"\n"+names.map(func).join("\n")+"\nconst App={\n"+reply+"\n"+ack+"\n};\nreturn (async()=>{\n"+tests+"\n})();")();
}
if (typeof module !== "undefined" && require.main===module) (async()=>{const fs=require("node:fs");const r=await bridgeProbe(fs.readFileSync(process.argv[2],"utf8"));console.log(JSON.stringify(r,null,2));if(r.length!==12||r.some(x=>!x.pass))process.exitCode=1;})().catch(e=>{console.error(e);process.exitCode=1;});
