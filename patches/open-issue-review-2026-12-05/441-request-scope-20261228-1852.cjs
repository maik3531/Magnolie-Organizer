// Node.js: node probe.cjs /path/to/pinned/anwendung.js [second-pinned-file]
const fs=require("node:fs");
function probe(src){
 const start=src.indexOf("  function starteSync(stumm,"),end=src.indexOf("\n  function syncEnde(",start);
 if(start<0||end<0)throw Error("start/end marker missing");
 const fn=src.slice(start,end);
 const run=Function("return (DATEN)=>{"+
 `let syncLaeuft=false,kontaktSyncPruefungLauf=null,originalKontaktLauf=null,originalKontaktSpeicher=null,mcpSyncLauf=null,kontaktSyncPruefungMoeglich=false,kontaktSyncNachlauf=null,startSyncSpeicher=null,aktiverEditor=null,gesperrt=false;
 const sent=[],errors=[],snapshot=[];
 const sichereNotizSnapshot=()=>{},Bruecke={vorhanden:true,sende:m=>{sent.push(JSON.parse(JSON.stringify(m)));return true;}},mcpSyncAktiv=()=>null,aktualisiereKontaktpersonen=()=>{},zettel=m=>errors.push(m),_=x=>x,$=()=>null,window={crypto:{getRandomValues:b=>{b.fill(3);return b;}}},nachDauerhaftemSpeichern=cb=>{snapshot.push(JSON.parse(JSON.stringify(DATEN.syncAbgleichBasis||null)));cb();};
 `+fn+`\n starteSync(false,true);return {sent,errors,snapshot,base:DATEN.syncAbgleichBasis||null};}`)();
 const clone=x=>JSON.parse(JSON.stringify(x));
 const sel=(a,k)=>({adressbuchUid:a,kalenderUid:k[0]||"",kalenderUids:k});
 const scope=x=>x?JSON.stringify([x.adressbuchUid,x.kalenderUid,x.kalenderUids]):null;
 const book=wahl=>({einstellungen:{sync:wahl},termine:[{id:"t"}],aufgaben:[{id:"a"}],kontakte:[{id:"c"}],jahrestage:[{id:"j1",uid:"same"},{id:"j2",uid:"same"}],geloescht:{termine:[],aufgaben:[],kontakte:[]},syncEpoch:"fixture-epoch",syncMetadaten:{nextcloud:{}},letzterSync:0,letzteSyncs:{}});
 const contact=sel("contacts-fixture",[]),cal=sel("",["cal-A"]),mixed=sel("contacts-fixture",["cal-A","cal-B"]);
 const results=[];
 for(const [name,old,live,resume] of [["fresh contact",contact,contact,false],["fresh calendar",cal,cal,false],["fresh mixed",mixed,mixed,false],["resume contact after selection changed",contact,mixed,true],["resume mixed after selection changed",mixed,contact,true],["resume calendar after selection changed",cal,mixed,true]]){
   const b=book(clone(live)),initial=book(clone(old));
   if(resume){b.syncMetadaten.nextcloud.ausstehendeTransaktion="a".repeat(64);b.syncAbgleichBasis={wahl:clone(old),termine:initial.termine,aufgaben:initial.aufgaben,kontakte:initial.kontakte,jahrestage:initial.jahrestage,geloescht:initial.geloescht,syncEpoch:initial.syncEpoch};b.jahrestage.push({id:"late"});}
   const x=run(b),m=x.sent[0];
   const row={name,resume,requestCount:x.sent.length,choice:m?.wahl,choicePreserved:scope(m?.wahl)===scope(old),baseChoicePreserved:scope(x.snapshot[0]?.wahl)===scope(old),basisInRequest:Object.prototype.hasOwnProperty.call(m?.daten||{},"syncAbgleichBasis"),settingsDiffers:scope(m?.daten?.einstellungen?.sync)!==scope(old),anniversaries:m?.daten?.jahrestage?.length,originalAnniversariesPreserved:JSON.stringify(m?.daten?.jahrestage)===JSON.stringify(initial.jahrestage),transactionPreserved:m?.transactionId===(resume?"a".repeat(64):"03".repeat(32)),errors:x.errors};
   row.expectedFrontendBehavior=row.requestCount===1&&row.choicePreserved&&row.baseChoicePreserved&&row.originalAnniversariesPreserved&&row.transactionPreserved&&row.errors.length===0&&row.settingsDiffers===resume;
   results.push(row);
 }
 return results;
}
for(const path of process.argv.slice(2)){const src=fs.readFileSync(path,"utf8");const a=probe(src),b=probe(src);console.log(JSON.stringify({path,repeatIdentical:JSON.stringify(a)===JSON.stringify(b),cases:a},null,2));if(a.some(x=>!x.expectedFrontendBehavior)||JSON.stringify(a)!==JSON.stringify(b))process.exitCode=1;}
