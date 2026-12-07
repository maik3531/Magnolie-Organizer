/* Refs #194: actual product blocks + protocol core, controlled bridge, book, timers and abort. */
"use strict";
const fs=require("node:fs"),crypto=require("node:crypto");
function blocks(s) {
  function between(a,b){let i=s.indexOf(a), j=s.indexOf(b,i+a.length);if(i<0||j<0)throw Error(a);return s.slice(i,j);}
  function fn(a){let i=s.indexOf("  function "+a+"(");if(i<0)throw Error(a);let j=s.indexOf("\n  }",i);if(j<0)throw Error(a);return s.slice(i,j+4);}
  return {peer:fn("entwicklerDiagnoseQuelle"),native:fn("mcpNativeAntwort"),diagnostics:fn("mcpNotesDiagnose"),schema:fn("mcpErgebnisSchema"),
    descriptor:between('{ name: "notes_diagnostics_read"',',\n      { name: "notes_contact_groups_diagnostics_read"'),
    rpc:between("  App.mcpRequest = async payload => {","  window.App = App;")};
}
const edits=[
  [
    "    mcpNotesQuellen.set(signal, { device, fingerprint });",
    "    const book = DATEN, epoch = DATEN.syncEpoch;\n    mcpNotesQuellen.set(signal, { device, fingerprint, book, epoch });"
  ],
  [
    "        if (gesperrt || DATEN.einstellungen.allgemein.entwicklermodus !== true || !current ||\n            current.device_id !== device || current.fingerprint !== fingerprint || value.kennung !== device)",
    "        if (DATEN !== book || DATEN.syncEpoch !== epoch || gesperrt ||\n            DATEN.einstellungen.allgemein.entwicklermodus !== true || !current ||\n            current.device_id !== device || current.fingerprint !== fingerprint || value.kennung !== device)"
  ],
  [
    "            if (!current || current.device_id !== expected.device || current.fingerprint !== expected.fingerprint)",
    "            if (DATEN !== expected.book || DATEN.syncEpoch !== expected.epoch ||\n                !current || current.device_id !== expected.device || current.fingerprint !== expected.fingerprint)"
  ]
];
function applyEdits(s,reverse=false){for(const [a,b] of edits){const from=reverse?b:a,to=reverse?a:b;if(s.split(from).length!==2)throw Error("Nonunique hunk "+from);s=s.replace(from,to);}return s;}
async function runProbe(source,protocol) {
  const b=blocks(source);
  class AC{constructor(){const listeners=new Set();this.signal={aborted:false,addEventListener:(type,fn)=>{if(type==="abort")listeners.add(fn)},removeEventListener:(type,fn)=>{if(type==="abort")listeners.delete(fn)}};this.abort=()=>{if(this.signal.aborted)return;this.signal.aborted=true;for(const fn of [...listeners])fn()}}}
  const out=[];
  const cases=[
    ["normal","ok",null,null],
    ["unrelated book edit","ok","edit",null],
    ["wrong request ignored","ok","wrongRequest",null],
    ["wrong callback ignored","ok","wrongCallback",null],
    ["book replaced before response","source_changed","replace",null],
    ["restore epoch changed before response","source_changed","epoch",null],
    ["book replaced after callback","source_changed",null,"replace"],
    ["restore epoch changed after callback","source_changed",null,"epoch"],
    ["peer fingerprint changed","source_changed","peer",null],
    ["developer disabled before callback","source_changed","developer",null],
    ["locked before callback","source_changed","locked",null],
    ["native failure","diagnostics_unavailable","nativeFailure",null],
    ["cancelled","cancelled","cancel",null],
    ["developer disabled at request","developer_mode_disabled","initialDeveloper",null],
    ["locked at request","locked_or_not_ready","initialLock",null],
    ["wrong peer in native reply","source_changed","wrongPeer",null],
    ["developer disabled after callback","developer_mode_disabled",null,"developer"],
    ["peer changed after callback","source_changed",null,"peer"]
  ];
  for(const [name,want,pre,post] of cases){
    try{
      const window={};const activeTimers=new Set();let serial=0;
      const timer=()=>{let id=++serial;activeTimers.add(id);return id};
      const clear=id=>activeTimers.delete(id);
      const MagnolieMcp=new Function("window","AbortController","setTimeout","clearTimeout",protocol+"\nreturn window.MagnolieMcp;")(window,AC,timer,clear);
      const api=new Function("window","MagnolieMcp","setTimeout","clearTimeout",`
        const App={},mcpSitzungen=new Map(),mcpNativeAnfragen=new Map(),mcpNotesQuellen=new WeakMap();
        let initialisiert=true,antwortErhalten=true,gesperrt=false, DATEN={syncEpoch:"a",einstellungen:{allgemein:{entwicklermodus:true}}};
        const peer={device_id:"phone-a",fingerprint:"key-a",state:"online_wifi",own_device:true,remote_own_device:true};
        let telefonStand={peers:[peer]}, n=0;
        const FASSUNG="test",crypto={randomUUID:()=> "request-"+(++n)},kopie=x=>JSON.parse(JSON.stringify(x));
        const messages=[],Bruecke={vorhanden:true,sende:v=>{messages.push(v);return true;}};
        ${b.peer}
        ${b.native}
        ${b.diagnostics}
        ${b.schema}
        function mcpWerkzeuge(){const tool=${b.descriptor};return [{...tool,outputSchema:mcpErgebnisSchema(tool.name)}]}
        ${b.rpc}
        return {App, messages, pending:()=>mcpNativeAnfragen.size, receive:mcpNativeAntwort, change(kind){
          if(kind==="replace")DATEN={syncEpoch:"a",einstellungen:{allgemein:{entwicklermodus:true}}};
          if(kind==="epoch")DATEN.syncEpoch="b";
          if(kind==="edit")DATEN.unrelated="new value";
          if(kind==="peer")telefonStand={peers:[{...peer,fingerprint:"key-b"}]};
          if(kind==="developer")DATEN.einstellungen.allgemein.entwicklermodus=false;
          if(kind==="locked")gesperrt=true;
        }, book:()=>JSON.stringify(DATEN)};
      `)(window,MagnolieMcp,timer,clear);
      let seq=0;
      function rpc(method,params,id){return api.App.mcpRequest({session:"a".repeat(48),invocation:(++seq).toString(16).padStart(48,"0"),message:{jsonrpc:"2.0",method,params,...(id===undefined?{}:{id})}});}
      await rpc("initialize",{protocolVersion:"2025-11-25",capabilities:{},clientInfo:{name:"probe",version:"1"}},1);
      await rpc("notifications/initialized",{});
      if(pre==="initialDeveloper")api.change("developer");
      if(pre==="initialLock")api.change("locked");
      const call=rpc("tools/call",{name:"notes_diagnostics_read",arguments:{}},2);
      for(let i=0;i<20;i++)await Promise.resolve();
      const native=api.messages.find(x=>x.cmd==="telefon_entwickler_diagnose");
      if(pre==="initialDeveloper"||pre==="initialLock"){if(native)throw Error("Unexpected native dispatch");}
      else {
        if(!native||api.pending()!==1)throw Error("No pending native call");
        const response={requestId:native.requestId,kennung:"phone-a",ok:true,diagnose:{format:1,app_version:"fixture",events:[],crash_report:{available:true,text:"synthetic-marker",truncated:false}}};
        if(pre==="wrongRequest"){api.receive({...response,requestId:"other"});if(api.pending()!==1)throw Error("Wrong request accepted");}
        else if(pre==="wrongCallback"){api.receive(response,"kontaktGruppenErgebnis");if(api.pending()!==1)throw Error("Wrong callback accepted");}
        else if(pre==="cancel"){await rpc("notifications/cancelled",{requestId:2});}
        else if(pre==="nativeFailure"){response.ok=false;delete response.diagnose;}
        else if(pre==="wrongPeer")response.kennung="other-phone";
        else if(pre)api.change(pre);
        api.receive(response);
        if(post)api.change(post);
      }
      await call;
      const result=api.messages.filter(x=>x.cmd==="mcp_antwort"&&x.response?.id===2).at(-1)?.response?.result;
      if(!result)throw Error("No response");
      const actual=result.isError?result.structuredContent.code:"ok";
      const disclosure=JSON.stringify(result).includes("synthetic-marker");
      const safe=api.pending()===0&&activeTimers.size===0&&!api.book().includes("synthetic-marker")&&(actual==="ok"||!disclosure);
      out.push({name,want,actual,pass:actual===want&&safe,disclosure,safe});
    }catch(e){out.push({name,want,actual:String(e),pass:false})}
  }
  return out;
}
(async()=>{const [, , sourceFile, protocolFile]=process.argv;if(!sourceFile||!protocolFile)throw Error("Usage: node 194-diagnostics-book-probe.cjs anwendung.js mcp-protocol.js");const source=fs.readFileSync(sourceFile,"utf8"),protocol=fs.readFileSync(protocolFile,"utf8");const sha=s=>crypto.createHash("sha1").update("blob "+Buffer.byteLength(s)+"\0").update(s).digest("hex");const candidate=applyEdits(source);if(applyEdits(candidate,true)!==source)throw Error("reverse mismatch");const before=await runProbe(source,protocol),after=await runProbe(candidate,protocol);console.log(JSON.stringify({source_blob:sha(source),protocol_blob:sha(protocol),before,after},null,2));if(before.filter(t=>t.pass).length!==14||after.some(t=>!t.pass))process.exitCode=1;})().catch(e=>{console.error(e);process.exitCode=1});
