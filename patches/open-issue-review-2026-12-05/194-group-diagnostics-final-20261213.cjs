/* Refs #194: actual product methods + MCP protocol, synthetic bridge/book/peer/timers. */
"use strict";
const fs=require("node:fs"), crypto=require("node:crypto");
const edits=[
  [
    "  const mcpNotesQuellen = new WeakMap();",
    "  const mcpNotesQuellen = new WeakMap();\n  const mcpKontaktGruppenDiagnoseQuellen = new WeakMap();"
  ],
  [
    "    if (!source || !valid()) throw new MagnolieMcp.ToolError(\"diagnostics_unavailable\", \"A current bound own Notes phone with contact-group diagnostics is required\");",
    "    if (!source || !valid()) throw new MagnolieMcp.ToolError(\"diagnostics_unavailable\", \"A current bound own Notes phone with contact-group diagnostics is required\");\n    mcpKontaktGruppenDiagnoseQuellen.set(signal, valid);"
  ],
  [
    "          if (name === \"notes_diagnostics_read\" && DATEN.einstellungen.allgemein.entwicklermodus !== true)",
    "          if (name === \"notes_contact_groups_diagnostics_read\" && mcpKontaktGruppenDiagnoseQuellen.has(signal) &&\n              !mcpKontaktGruppenDiagnoseQuellen.get(signal)())\n            throw new MagnolieMcp.ToolError(\"source_changed\", \"Contact diagnostic source changed\");\n          if (name === \"notes_diagnostics_read\" && DATEN.einstellungen.allgemein.entwicklermodus !== true)"
  ]
];
function applyEdits(s,edits,reverse=false){for(const [a,b] of (reverse?[...edits].reverse():edits)){const [from,to]=reverse?[b,a]:[a,b];if(s.split(from).length!==2)throw Error("Nonunique edit: "+from);s=s.replace(from,to)}return s}
async function probe(source,protocol) {
  function fn(n){const i=source.search(new RegExp("  (?:async )?function "+n+"\\("));const j=source.indexOf("\n  }",i);if(i<0||j<0)throw Error(n);return source.slice(i,j+4)}
  function between(a,b){const i=source.indexOf(a),j=source.indexOf(b,i+a.length);if(i<0||j<0)throw Error(a);return source.slice(i,j)}
  const methods=["kontaktGruppenSchluessel","kontaktGruppeKanonisch","saubereGruppenAuswahl","normalisiereTelefonGruppenStand","normalisiereTelefonGruppenAenderung","mcpNativeAufruf","mcpNativeAntwort","mcpKontaktGruppenDiagnose","mcpErgebnisSchema"].map(fn).join("\n");
  const tool=between('{ name: "notes_contact_groups_diagnostics_read"',',\n      { name: "organizer_status"');
  const rpc=between("  App.mcpRequest = async payload => {","  window.App = App;");
  const maps=source.includes("  const mcpKontaktGruppenDiagnoseQuellen = new WeakMap();")?"const mcpKontaktGruppenDiagnoseQuellen = new WeakMap();":"";
  const changes=["epoch","book","contact","binding","peer","dev","offline","capability","revoke"];
  const cases=[["normal","ok"],["late_edit","ok"],...changes.flatMap(x=>[["before_"+x,"source_changed"],["late_"+x,"source_changed"]]),["bad_result","diagnostics_unavailable"],["wrong_request","ok"],["cancel","cancelled"],["initial_dev","diagnostics_unavailable"]];
  const out=[];
  for(const [mode,want] of cases){
    try{
      class AC{constructor(){const ls=new Set();this.signal={aborted:false,addEventListener:(t,f)=>ls.add(f),removeEventListener:(t,f)=>ls.delete(f)};this.abort=()=>{if(this.signal.aborted)return;this.signal.aborted=true;for(const f of [...ls])f()}}}
      const timers=new Set();let serial=0;const set=()=>{timers.add(++serial);return serial},clear=i=>timers.delete(i),window={};
      const core=new Function("window","AbortController","setTimeout","clearTimeout",protocol+"\nreturn window.MagnolieMcp;")(window,AC,set,clear);
      const api=new Function("window","MagnolieMcp","setTimeout","clearTimeout",`const App={},mcpSitzungen=new Map(),mcpNativeAnfragen=new Map(),mcpNotesQuellen=new WeakMap();${maps}let initialisiert=true,antwortErhalten=true,gesperrt=false,n=0;const id="phone",fingerprint="a".repeat(64),contact={id:"owned-contact",telefonGruppenStand:{deviceId:"notes:"+id,fingerprint,uid:"native-uid",groups:["Family"]}};let DATEN={syncEpoch:"a",kontakte:[contact],einstellungen:{allgemein:{entwicklermodus:true}}};let telefonStand={peers:[{device_id:id,own_device:true,remote_own_device:true,state:"online_wifi",contacts_fingerprint:fingerprint,capabilities:{items:{device_status:{versions:[18]}}}}]};const FASSUNG="fixture",crypto={randomUUID:()=>String(++n)},kopie=x=>JSON.parse(JSON.stringify(x)),messages=[],Bruecke={vorhanden:true,sende:v=>{messages.push(v);return true;}};${methods}
function mcpWerkzeuge(){const t=${tool};return [{...t,outputSchema:mcpErgebnisSchema(t.name)}]}
${rpc}
return {App,messages,receive:mcpNativeAntwort,pending:()=>mcpNativeAnfragen.size,book:()=>JSON.stringify(DATEN),change(k){if(k==="epoch")DATEN.syncEpoch="b";if(k==="book")DATEN=kopie(DATEN);if(k==="contact")DATEN.kontakte=[];if(k==="binding")contact.telefonGruppenStand.uid="other";if(k==="peer")telefonStand.peers[0].contacts_fingerprint="b".repeat(64);if(k==="dev")DATEN.einstellungen.allgemein.entwicklermodus=false;if(k==="edit")contact.vorname="edited";if(k==="offline")telefonStand.peers[0].state="offline";if(k==="capability")telefonStand.peers[0].capabilities.items.device_status.versions=[17];if(k==="revoke")telefonStand.peers[0].remote_own_device=false;}};`)(window,core,set,clear);
      let seq=0;const call=(method,params,id)=>api.App.mcpRequest({session:"a".repeat(48),invocation:(++seq).toString(16).padStart(48,"0"),message:{jsonrpc:"2.0",method,params,...(id===undefined?{}:{id})}});
      await call("initialize",{protocolVersion:"2025-11-25",capabilities:{},clientInfo:{name:"probe",version:"1"}},1);await call("notifications/initialized",{});
      if(mode==="initial_dev")api.change("dev");
      const p=call("tools/call",{name:"notes_contact_groups_diagnostics_read",arguments:{id:"owned-contact"}},2);
      for(let i=0;i<20;i++)await Promise.resolve();
      const native=api.messages.find(x=>x.cmd==="telefon_kontaktgruppen");
      if(mode==="initial_dev"){if(native)throw Error("unexpected native dispatch")}
      else{
        if(!native||api.pending()!==1)throw Error("no dispatch");
        if(mode.startsWith("before_"))api.change(mode.slice(7));
        const response={requestId:native.requestId,ok:true,version:18,uid:mode==="bad_result"?"other":native.uid,device_id:native.device_id,fingerprint:native.fingerprint,action:"diagnostics",state:"failed",stage:"groups",error_type:"SecurityException",reason:"provider_failure",raw_count:1,version_count:1,account_count:1,mime_supported:true,reader_complete:false,account:{name:"private-marker"},token:"private-marker"};
        if(mode==="wrong_request"){api.receive({...response,requestId:"other"},"kontaktGruppenErgebnis");if(api.pending()!==1)throw Error("wrong id accepted")}
        if(mode==="cancel")await call("notifications/cancelled",{requestId:2});
        api.receive(response,"kontaktGruppenErgebnis");
        if(mode.startsWith("late_")){await Promise.resolve();api.change(mode.slice(5))}
      }
      const expectedBook=api.book();await p;
      const result=api.messages.find(x=>x.cmd==="mcp_antwort"&&x.response?.id===2)?.response?.result;
      const actual=result?.isError?result.structuredContent.code:result?"ok":"missing",containsDiagnostic=!!result?.structuredContent?.diagnostics;
      const safe=api.pending()===0&&timers.size===0&&expectedBook===api.book()&&!api.messages.some(m=>m.cmd==="speichern")&&!JSON.stringify(result).includes("private-marker")&&(actual==="ok"||!containsDiagnostic);
      out.push({mode,want,actual,containsDiagnostic,safe,pass:actual===want&&safe});
    }catch(e){out.push({mode,want,error:String(e),pass:false})}
  }return out;
}
(async()=>{const [, , sourceFile, protocolFile]=process.argv;if(!sourceFile||!protocolFile)throw Error("Usage: node probe.cjs anwendung.js mcp-protocol.js");const source=fs.readFileSync(sourceFile,"utf8"),protocol=fs.readFileSync(protocolFile,"utf8"),candidate=applyEdits(source,edits);if(applyEdits(candidate,edits,true)!==source)throw Error("reverse mismatch");const before=await probe(source,protocol),after=await probe(candidate,protocol);const sha=s=>crypto.createHash("sha1").update("blob "+Buffer.byteLength(s)+"\0").update(s).digest("hex");console.log(JSON.stringify({source_blob:sha(source),protocol_blob:sha(protocol),before,after},null,2));if(before.filter(x=>x.pass).length!==15||after.some(x=>!x.pass))process.exitCode=1;})().catch(e=>{console.error(e);process.exitCode=1});
