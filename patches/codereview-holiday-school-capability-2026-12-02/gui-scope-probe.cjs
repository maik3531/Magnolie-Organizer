// Refs #860: actual composed GUI transport functions, isolated JS doubles, not an installed GUI.
const fs = require("node:fs");
function probe(source) {
  function extract(a,b) {const i=source.indexOf(a),j=source.indexOf(b,i);if(i<0||j<0)throw new Error("Missing "+a);return source.slice(i,j);}
  const state=extract("  let feiertageLaufen = false;","\n  function starteSetupFerienAbruf(");
  const match=extract("  function feiertagsAuswahlPasst(","\n  function ortStandText(");
  const transport=extract("  function effektiveFeiertagsAuswahl(","\n  function zeitZeileLetzterSync(");
  const reply=extract("    feiertageErgebnis(nutzlast) {","\n    regionalStand(");
  const init=extract("    init(nutzlast) {","      verwerfeZyklusAnzeige();")+"      verwerfeZyklusAnzeige();\n    },";
  function cases() {
    const outcomes=[];
    let DATEN, initialisiert=true, gesperrt=false, holidaySchoolScopesV1=true, holidayHostEpoch=1;
    let sent=[], imports=[], mcp=[], messages=[], saves=0, seq=0, timerSeq=0, sendOK=true, sendHook=null, timers=new Map();
    const button={disabled:false}, stand={textContent:""}, overlay={classList:{contains:()=>true}};
    const $=s=>s==="#ort-abrufen"?button:s==="#ort-stand"?stand:overlay;
    const _=s=>s, uebersetzt=(s,o)=>s.replace("%(years)s",o.years);
    const zettel=s=>messages.push(s), ortStandText=()=> "current status";
    const ortStandAktualisieren=()=>{stand.textContent=ortStandText();};
    const planeSpeichern=()=>saves++, zeichneAlles=()=>{}, baueEinstellungen=()=>{}, verwerfeZyklusAnzeige=()=>{};
    const crypto={randomUUID:()=>`probe-gui-${++seq}`};
    const setTimeout=(fn,ms)=>{let id=++timerSeq;timers.set(id,{fn,ms});return id;};
    const clearTimeout=id=>timers.delete(id);
    const LAENDER=[{code:"PL",regionen:[["PL-LB","Lubuskie"]],ferienArt:"published"},{code:"US",regionen:[["US-CA","California"]],ferienArt:"local"}];
    const schulferienOhneRegion=()=>false;
    const schulbereichAbrufKompatibel=o=>!o.ferien||!Object.hasOwn(o,"schulbereichAuswahl")||o.schulbereichAuswahl?.scope==="general-public-school";
    const Bruecke={vorhanden:true,sende(obj){sent.push(obj);if(sendHook)sendHook();return sendOK;}};
    const mcpNativeAntwort=(v,cb)=>mcp.push([v.requestId,cb]);
    const wendeFeiertageDatenAn=(v,a)=>{imports.push({v,a});return v.invalidImporter?null:1;};
    // PRODUCT_STATE
    // PRODUCT_MATCH
    // PRODUCT_TRANSPORT
    const App={
      // PRODUCT_REPLY
      // PRODUCT_INIT
    };
    const scope={version:1,country:"PL",region:"PL-LB",scope:"general-public-school"};
    function reset(){
      DATEN={einstellungen:{ort:{land:"PL",region:"PL-LB",alleRegionen:false,ferien:true,schulbereichAuswahl:{...scope}}}};
      initialisiert=true;gesperrt=false;holidaySchoolScopesV1=true;holidayHostEpoch=1;
      feiertageLaufen=false;feiertageAnfrage=null;sent=[];imports=[];mcp=[];messages=[];saves=0;
      timers.clear();button.disabled=false;stand.textContent="";sendOK=true;sendHook=null;Bruecke.vorhanden=true;
    }
    const last=()=>sent.at(-1);
    const response=(changes={})=>({requestId:last()?.requestId??"unbound",jahre:[2027],feiertage:[],
      ...(last()?.schoolScopes?{schoolScopes:last().schoolScopes.map(x=>({...x}))}:{}),...changes});
    const start=()=>starteFeiertage([2027]);
    const current=()=>App.feiertageErgebnis(response());
    const test=(name,fn)=>{reset();try{outcomes.push([name,fn()===true]);}catch(e){outcomes.push([name,false,String(e)]);}};
    test("explicit scope + request identity",()=>{start();return last()?.requestId&&last().ferien===true&&JSON.stringify(last().schoolScopes)===JSON.stringify([scope])?true:false;});
    test("older host public-only without changing selection",()=>{holidaySchoolScopesV1=false;start();return last()?.ferien===false&&!Object.hasOwn(last(),"schoolScopes")&&DATEN.einstellungen.ort.ferien===true&&DATEN.einstellungen.ort.schulbereichAuswahl.scope===scope.scope;});
    test("legacy school request remains supported",()=>{delete DATEN.einstellungen.ort.schulbereichAuswahl;holidaySchoolScopesV1=false;start();return last()?.ferien===true&&!Object.hasOwn(last(),"schoolScopes");});
    test("incompatible selection keeps public retrieval",()=>{DATEN.einstellungen.ort.schulbereichAuswahl.scope="";start();return last()?.ferien===false&&DATEN.einstellungen.ort.ferien===true;});
    test("local calendar does not request school data",()=>{Object.assign(DATEN.einstellungen.ort,{land:"US",region:"US-CA"});delete DATEN.einstellungen.ort.schulbereichAuswahl;start();return last()?.ferien===false&&!Object.hasOwn(last(),"schoolScopes");});
    test("matching reply imports once and saves",()=>{start();current();current();return imports.length===1&&saves===1&&!feiertageLaufen&&!button.disabled;});
    test("uncorrelated legacy reply cannot consume pending GUI request",()=>{start();App.feiertageErgebnis({jahre:[2027],feiertage:[]});return imports.length===0&&feiertageLaufen&&button.disabled;});
    test("other request routes to MCP without consuming GUI",()=>{start();App.feiertageErgebnis(response({requestId:"mcp-other"}));return mcp.length===1&&mcp[0][0]==="mcp-other"&&imports.length===0&&feiertageLaufen;});
    test("wrong year fails matching request",()=>{start();App.feiertageErgebnis(response({jahre:[2028]}));return !feiertageLaufen&&imports.length===0&&saves===0&&messages.includes("Retrieval failed.");});
    test("duplicate years fail matching request",()=>{starteFeiertage([2027,2028]);App.feiertageErgebnis(response({jahre:[2027,2027]}));return !feiertageLaufen&&imports.length===0&&saves===0;});
    test("missing scope echo fails",()=>{start();const r=response();delete r.schoolScopes;App.feiertageErgebnis(r);return !feiertageLaufen&&imports.length===0;});
    test("mismatched scope echo fails",()=>{start();App.feiertageErgebnis(response({schoolScopes:[{...scope,scope:"another"}]}));return !feiertageLaufen&&imports.length===0;});
    test("mismatched school row scope fails",()=>{start();App.feiertageErgebnis(response({feiertage:[{art:"school-holiday",country:"PL",sourceScope:"another"}]}));return !feiertageLaufen&&imports.length===0;});
    test("mismatched verified school proof fails",()=>{start();App.feiertageErgebnis(response({quellen:[{art:"school-holiday",status:"verified",country:"PL",region:"PL-LB",scope:"another"}]}));return !feiertageLaufen&&imports.length===0;});
    test("away-and-back generation invalidates matching old reply",()=>{start();entwerteFeiertagsAbrufe();entwerteFeiertagsAbrufe();current();return !feiertageLaufen&&imports.length===0&&saves===0;});
    test("book identity invalidates old reply",()=>{start();DATEN=JSON.parse(JSON.stringify(DATEN));current();return !feiertageLaufen&&imports.length===0;});
    test("reinit retires GUI request but not future one",()=>{start();const old=response();App.init({});holidaySchoolScopesV1=true;start();const id=last()?.requestId;App.feiertageErgebnis(old);const kept=feiertageLaufen&&imports.length===0&&old.requestId!==id;current();return kept&&imports.length===1&&!feiertageLaufen;});
    test("locked reply does not import",()=>{start();gesperrt=true;current();return !feiertageLaufen&&imports.length===0;});
    test("send failure clears busy and enables retry",()=>{sendOK=false;start();const clear=!feiertageLaufen&&!button.disabled&&timers.size===0;sendOK=true;start();return clear&&sent.length===2&&feiertageLaufen;});
    test("timeout releases request and late reply cannot consume retry",()=>{start();const old=response(),t=[...timers.values()][0];if(!t||t.ms!==180000)return false;t.fn();if(feiertageLaufen||button.disabled||timers.size!==0)return false;start();App.feiertageErgebnis(old);const kept=feiertageLaufen&&imports.length===0;t.fn();const still=feiertageLaufen;current();return kept&&still&&imports.length===1&&!feiertageLaufen;});
    test("native error clears only its matching request",()=>{start();App.feiertageErgebnis(response({fehler:"native error"}));return !feiertageLaufen&&imports.length===0&&messages.includes("native error");});
    test("runtime correlation metadata not passed to importer",()=>{start();current();const a=imports[0]?.a;return !!a&&["requestId","payload","timer","hostEpoch"].every(k=>!Object.hasOwn(a,k))&&a.schulbereichAuswahl?.scope===scope.scope;});
    test("public-only imported with effective false and coverage warning",()=>{holidaySchoolScopesV1=false;start();current();return imports[0]?.a.ferien===false&&imports[0]?.a.ferienAuswahl===true&&messages.some(x=>x.includes("School holiday coverage could not be confirmed for 2027."));});
    test("duplicate request years rejected before native send",()=>{starteFeiertage([2027,2027]);return sent.length===0&&!feiertageLaufen;});
    test("locked start cannot send",()=>{gesperrt=true;start();return sent.length===0&&!feiertageLaufen;});
    test("MCP busy flag blocks GUI start",()=>{feiertageLaufen=true;start();return sent.length===0&&feiertageLaufen;});
    test("reinit does not release an MCP-owned busy flag",()=>{feiertageLaufen=true;App.init({});return feiertageLaufen&&feiertageAnfrage===null;});
    test("synchronous callback does not leak timer",()=>{sendHook=current;start();return imports.length===1&&!feiertageLaufen&&timers.size===0;});
    return outcomes;
  }
  let body=cases.toString();
  for(const [marker,code] of [["PRODUCT_STATE",state],["PRODUCT_MATCH",match],["PRODUCT_TRANSPORT",transport],["PRODUCT_REPLY",reply],["PRODUCT_INIT",init]])body=body.replace("// "+marker,()=>code);
  return new Function("return ("+body+")()")();
}
const before=probe(fs.readFileSync(process.argv[2],"utf8")), after=probe(fs.readFileSync(process.argv[3],"utf8"));
console.log(JSON.stringify({before,after}));
if (after.length!==28 || before.length!==28 || !after.every(x=>x[1]===true) || before.every(x=>x[1]===true) || !before.every((x,i)=>x[0]===after[i][0])) process.exitCode=1;
