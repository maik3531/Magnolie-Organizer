// node 1402-start-sync-20261227-0452.cjs path/to/anwendung.js
const fs=require("node:fs");
function probeStartup(src){
 const re=/if \(Bruecke\.vorhanden && DATEN\.einstellungen\.sync\.beimStart &&\s*!kontaktAssistentAusstehend\) \{\s*setTimeout\(\(\) => starteSync\(true\), 1500\);\s*\}/g;
 const matches=[...src.matchAll(re)]; if(matches.length!==1)throw Error("startup schedule match count "+matches.length);
 const a=src.indexOf("  function starteSync("), b=src.indexOf("  function syncEnde(",a);
 if(a<0||b<=a)throw Error("sync method bounds");
 const factory=new Function(`
 let DATEN, gesperrt=false, initialisiert=true, antwortErhalten=true, kontaktAssistentAusstehend=false, mcpRestoreAktiv=null, timers=[], saves=[], syncLaeuft=false, kontaktSyncPruefungLauf=null, originalKontaktLauf=null, originalKontaktSpeicher=null, mcpSyncLauf=null, kontaktSyncPruefungMoeglich=false;
 const book=(name,auto=true,epoch="e1",sources=true)=>({name,syncEpoch:epoch,einstellungen:{sync:{beimStart:auto,kalenderUids:sources?[name+"-calendar"]:[],kalenderUid:sources?name+"-calendar":"",adressbuchUid:""}},syncMetadaten:{},termine:[],aufgaben:[],kontakte:[],jahrestage:[],geloescht:[]});
 DATEN=book("A");
 const Bruecke={vorhanden:true},setTimeout=(fn,delay)=>timers.push({fn,delay}),sichereNotizSnapshot=()=>{},mcpSyncAktiv=()=>null,aktualisiereKontaktpersonen=()=>{},uid=()=>"fixture-id",$=()=>null,_=x=>x,zettel=()=>{},window={crypto:{getRandomValues:b=>{b.fill(1);return b}}};
 const nachDauerhaftemSpeichern=fn=>saves.push({book:DATEN.name,auto:DATEN.einstellungen.sync.beimStart,epoch:DATEN.syncEpoch,wahl:DATEN.syncAbgleichBasis?.wahl,restore:!!mcpRestoreAktiv,locked:gesperrt});
 ${src.slice(a,b)}
 return {schedule:()=>{${matches[0][0]}},tick:()=>{for(const t of timers.splice(0))if(t.delay===1500)t.fn()},replace:(...args)=>{DATEN=book(...args)},disable:()=>{DATEN.einstellungen.sync.beimStart=false},restore:()=>{mcpRestoreAktiv={}},lock:()=>{gesperrt=true},setEpoch:()=>{DATEN.syncEpoch="e2"},noSources:()=>{DATEN.einstellungen.sync.kalenderUid="";DATEN.einstellungen.sync.kalenderUids=[]},saves};
 `);
 const cases=[["unchanged auto",s=>{},1],["same book option disabled before timer",s=>s.disable(),0],["new book automatic start disabled",s=>s.replace("B",false),0],["new book no sources",s=>s.replace("B",false,"e1",false),0],["restore pending",s=>s.restore(),0],["locked after scheduling",s=>s.lock(),0],["epoch changed",s=>s.setEpoch(),0]];
 return cases.map(([name,mutate,wanted])=>{try{const s=factory();s.schedule();mutate(s);s.tick();return{name,wanted,observed:s.saves.length,pass:s.saves.length===wanted,saves:s.saves}}catch(e){return{name,error:String(e)}}});
}
const r=probeStartup(fs.readFileSync(process.argv[2],"utf8"));console.log(JSON.stringify(r,null,2));if(!r.every(x=>x.pass))process.exitCode=1;
