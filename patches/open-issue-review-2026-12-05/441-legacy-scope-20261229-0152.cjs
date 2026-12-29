// Usage: node this-file.cjs release-anwendung.js candidate-anwendung.js linux|windows
// Synthetic frontend fixtures; no native save or provider access.
function probe(source,platform,oldSource=source){
 const clone=x=>JSON.parse(JSON.stringify(x));
 const extractStart=s=>{let b=s.indexOf("  function starteSync("),e=s.indexOf("\n  function ",b+20);if(b<0||e<0)throw Error("start boundary");return s.slice(b,e)};
 const extractReconcile=s=>{let b=s.indexOf("  function syncKontaktLoeschmarkenAbgleichen"),end="    return nutzlast;\n  }",e=s.indexOf(end,b);if(b<0||e<0)throw Error("reconcile boundary");return s.slice(b,e+end.length)};
 const tx="a".repeat(64),annual=(id,note="base")=>({id,uid:"shared",syncKalenderUid:"calendar-a",typ:"wedding",name:id,datum:"2001-02-03",notiz:note});
 const collection={termine:[],aufgaben:[],kontakte:[{id:"c",uid:"contact",notiz:"before"}],jahrestage:[annual("a"),annual("b")],geloescht:{termine:[],aufgaben:[],kontakte:[]}};
 const contactsOnly={adressbuchUid:"book",kalenderUid:"",kalenderUids:[]};
 const live={adressbuchUid:"other-book",kalenderUid:"calendar-b",kalenderUids:["calendar-b"]};
 const makeBook=()=>({...clone(collection),syncEpoch:"fixture",einstellungen:{sync:clone(contactsOnly)},syncMetadaten:{nextcloud:{}},letzterSync:0,letzteSyncs:{}});
 function dispatch(s,data){
  const messages=[],errors=[];
  const fn=new Function("DATEN","messages","errors",`let ack=null,syncLaeuft=false,originalKontaktLauf=null,originalKontaktSpeicher=null,kontaktSyncPruefungLauf=null,kontaktSyncPruefungMoeglich=false,mcpSyncLauf=null,startSyncSpeicher=null,syncAntwortTimer=null;
  const sichereNotizSnapshot=()=>{},aktualisiereKontaktpersonen=()=>{},mcpSyncAktiv=()=>null,$=()=>null,_=x=>x,uid=()=>"fixture-request",window={crypto:{getRandomValues:b=>b.fill(170)}},setTimeout=()=>1,merkeSyncFehler=x=>errors.push(x),zettel=x=>errors.push(x),Bruecke={vorhanden:true,sende:m=>{messages.push(JSON.parse(JSON.stringify(m)));return true;}},nachDauerhaftemSpeichern=f=>{ack=f;};
  ${extractStart(s)}
  starteSync(false); const before=messages.length; if(ack) ack(); return before;`);
  const before=fn(data,messages,errors);return {before,messages,errors};
 }
 function reconcile(s,data,payload){
  const errors=[];
  const fn=new Function("DATEN","errors","payload",`const _=x=>x, merkeSyncFehler=x=>errors.push(x), kanonischerEntwurf=x=>JSON.stringify(x), istGeburtstagTyp=x=>x==="birthday";\n${extractReconcile(s)}\nreturn syncSammlungenAbgleichen(payload);`);
  const result=fn(data,errors,payload);return {accepted:!!result,result,errors};
 }
 const first=makeBook(),created=dispatch(oldSource,first);
 if(created.before!==0||created.messages.length!==1||!first.syncAbgleichBasis)throw Error("original start fixture failed");
 const base=clone(first.syncAbgleichBasis),cases=[];
 for(const variant of ["old-explicit-empty","synthetic-missing-list","synthetic-primary-only","selected-calendar"]){
  const book=clone(first);
  book.einstellungen.sync=clone(live);
  if(variant==="synthetic-missing-list")delete book.syncAbgleichBasis.wahl.kalenderUids;
  if(variant==="synthetic-primary-only"){delete book.syncAbgleichBasis.wahl.kalenderUids;book.syncAbgleichBasis.wahl.kalenderUid="calendar-a";}
  if(variant==="selected-calendar"){book.syncAbgleichBasis.wahl.kalenderUid="calendar-a";book.syncAbgleichBasis.wahl.kalenderUids=["calendar-a"];}
  book.jahrestage[1].notiz="local";
  const reopened=clone(book),scopeBefore=clone(reopened.syncAbgleichBasis.wahl);
  let dispatchResult=null;
  if(platform==="windows"){
    const resumed=dispatch(source,reopened);
    dispatchResult={beforeAck:resumed.before,messages:resumed.messages.length,choice:resumed.messages[0]?.wahl||null,oldTransaction:resumed.messages[0]?.transactionId===tx,originalChoice:JSON.stringify(resumed.messages[0]?.wahl)===JSON.stringify(scopeBefore),errors:resumed.errors};
  }
  for(const nativeScope of ["absent","explicit-empty"]){
    for(const remoteChanged of [false,true]){
      const data=clone(reopened),payload=clone(collection);
      payload.kontakte[0].notiz="remote";
      if(platform==="windows")payload.transactionId=tx;else payload.requestId=base.requestId;
      if(nativeScope==="explicit-empty")payload.syncScope={addressBook:"book",calendarIds:[]};
      if(remoteChanged)payload.jahrestage[0].notiz="remote-change";
      const r=reconcile(source,data,payload);
      cases.push({variant,nativeScope,remoteChanged,accepted:r.accepted,localPreserved:r.accepted&&JSON.stringify(r.result.jahrestage)===JSON.stringify(reopened.jahrestage),proofPreserved:r.accepted&&JSON.stringify(data.syncAbgleichNachweis?.jahrestage)===JSON.stringify(reopened.jahrestage),errors:r.errors,...(dispatchResult?{dispatch:dispatchResult}:{})});
    }
  }
 }
 return {platform,oldCreation:{beforeAck:created.before,messages:created.messages.length,choice:base.wahl},cases};
}
if(typeof module!=="undefined"&&require.main===module){const fs=require("node:fs"); const platform=process.argv[4]; if(!["linux","windows"].includes(platform))throw Error("platform"); const old=fs.readFileSync(process.argv[2],"utf8"),src=fs.readFileSync(process.argv[3],"utf8");const r=probe(src,platform,old);const repeat=probe(src,platform,old);if(JSON.stringify(r)!==JSON.stringify(repeat))throw Error("Non-deterministic");console.log(JSON.stringify(r,null,2));const explicit=r.cases.filter(c=>c.variant==="old-explicit-empty");if(explicit.some(c=>c.remoteChanged?c.accepted:!c.accepted||!c.localPreserved||!c.proofPreserved)||r.cases.some(c=>c.variant!=="old-explicit-empty"&&c.accepted))process.exitCode=1;}
