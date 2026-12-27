// node 1400-restore-recheck-20261227-0452.cjs path/to/anwendung.js
const fs=require("node:fs");
function probe(src){
 const a=src.indexOf("  let setupAbsichtenUebernommen = false;"),b=src.indexOf("  function kontaktAssistentAbschliessen(",a);
 if(a<0||b<=a)throw Error("Setup source boundaries");
 const c=src.indexOf("  function updateBuchwechsel() {"),d=src.indexOf("  let updateInstallationLaeuft",c);
 const lifecycle=c>=0&&d>c?src.slice(c,d):"function updateBuchwechsel(){ ++updateGeneration; }";
 const e=src.indexOf("  let mcpRestoreAktiv = null;"),f=src.indexOf("  let mcpSchreiber",e);
 if(e<0||f<=e)throw Error("restore source bounds");
 const restore=src.slice(e,f);
 const factory=new Function(`
 let DATEN, gesperrt=false, initialisiert=true, antwortErhalten=true, timers=[], calls=[], updateGeneration=0, updateAuftrag=null, handbuchStatus="", handbuchFehler="", handbuchDownload=null, einstSeite="";
 const book=()=>({syncEpoch:"fixture-epoch",einstellungen:{allgemein:{registerkarten:{},customTab:{},cloudSicherung:{},tray:{}},sync:{},kalender:{},adressen:{absender:"Synthetisch"},ort:{land:"DE"},regional:{homeCountry:"DE"}}});
 DATEN=book(); const initialGeneration=updateGeneration;
 const setTimeout=fn=>{timers.push(fn)},planeSpeichern=()=>{}, LAENDER=[], schulferienOhneRegion=()=>false,motivOrtNachweis=()=>({}),ortsStandardGeaendert=()=>{},_=x=>x,Bruecke={vorhanden:false};
 const App={importErgebnis(payload){calls.push({kind:"staged",value:payload.label,owner:updateGeneration===initialGeneration})}},
 starteImport=(...args)=>calls.push({kind:"native",value:args[0],owner:updateGeneration===initialGeneration}),
 starteSync=()=>calls.push({kind:"sync",owner:updateGeneration===initialGeneration});
 ${lifecycle}
 ${restore}
 ${src.slice(a,b)}
 return {start:raw=>uebernehmeSetupAbsichten({setupSelections:raw}),next:()=>{const fn=timers.shift();if(fn)fn()},complete:()=>{setupImportLaeuft=false;starteNaechstenSetupImport()},replace:()=>{DATEN=JSON.parse(JSON.stringify(DATEN));updateBuchwechsel()},rebuild:()=>{DATEN=JSON.parse(JSON.stringify(DATEN))},epoch:()=>{DATEN.syncEpoch="fixture-new-epoch"},lock:()=>{gesperrt=true},unlock:()=>{gesperrt=false},notReady:()=>{initialisiert=false},noAnswer:()=>{antwortErhalten=false},beginRestore:()=>{mcpRestoreAktiv={}}, release:()=>restoreFreigeben(), calls,timers,state:()=>({queued:setupImportWarteschlange.length,running:setupImportLaeuft,sync:setupSyncStarten})};
 `);
 const staged={stagedImports:[{payload:{label:"a"}},{payload:{label:"b"}}],calendarUids:["fixture"]};
 const cases=[
 ["restore before first: wait and resume",s=>{s.start(staged);s.beginRestore();s.next();if(s.calls.length)return false;s.release();s.next();s.complete();s.complete();return s.calls.map(x=>x.kind).join(",")==="staged,staged,sync"}],
 ["restore between imports: wait and resume",s=>{s.start(staged);s.next();s.beginRestore();s.complete();if(s.calls.length!==1)return false;s.release();s.next();s.complete();return s.calls.map(x=>x.kind).join(",")==="staged,staged,sync"}],
 ["restore before sync only: wait and resume",s=>{s.start({calendarUids:["fixture"]});s.beginRestore();s.next();if(s.calls.length)return false;s.release();s.next();return s.calls.length===1&&s.calls[0].kind==="sync"}],
 ["restore replaces book: discard",s=>{s.start(staged);s.beginRestore();s.next();if(s.calls.length)return false;s.replace();s.release();s.next();return s.calls.length===0}],
 ["restore changes epoch before final sync: discard",s=>{s.start({stagedImports:[{payload:{label:"a"}}],calendarUids:["fixture"]});s.next();s.beginRestore();s.complete();if(s.calls.length!==1)return false;s.epoch();s.release();s.next();return s.calls.length===1&&!s.state().sync}],
 ["duplicate restore release does not duplicate dispatch",s=>{s.start(staged);s.beginRestore();s.next();s.release();s.release();s.next();s.next();s.complete();s.complete();return s.calls.map(x=>x.kind).join(",")==="staged,staged,sync"}],
 ["same-book staged imports then sync",s=>{s.start(staged);s.next();s.complete();s.complete();return s.calls.map(x=>x.kind+":"+(x.value||"")).join(",")==="staged:a,staged:b,sync:"&&s.calls.every(x=>x.owner)}],
 ["identical reopened book before first timer",s=>{s.start(staged);s.replace();s.next();return s.calls.length===0}],
 ["book replacement between queued imports",s=>{s.start(staged);s.next();s.replace();s.complete();return s.calls.length===1&&s.calls[0].value==="a"}],
 ["epoch change before first timer",s=>{s.start(staged);s.epoch();s.next();return s.calls.length===0}],
 ["locked before first timer",s=>{s.start(staged);s.lock();s.next();return s.calls.length===0}],
 ["legacy source after book replacement",s=>{s.start({oneTimeImports:["thunderbird"]});s.replace();s.next();return s.calls.length===0}],
 ["sync-only after book replacement",s=>{s.start({calendarUids:["fixture"]});s.replace();s.next();return s.calls.length===0}],
 ["same-book legacy source",s=>{s.start({oneTimeImports:["thunderbird"]});s.next();return s.calls.length===1&&s.calls[0].kind==="native"&&s.calls[0].owner}],
 ["skip does not start import or sync",s=>{s.start({...staged,setupSkipped:true});s.next();return s.calls.length===0&&s.timers.length===0}],
 ["same-book sync once",s=>{s.start({calendarUids:["fixture"]});s.next();s.complete();return s.calls.length===1&&s.calls[0].kind==="sync"}],
 ["old queued sync discarded after first import",s=>{s.start({stagedImports:[{payload:{label:"a"}}],calendarUids:["fixture"]});s.next();s.replace();s.complete();return s.calls.length===1&&s.calls[0].kind==="staged"}],
 ["accepted same-epoch rebuild retains queue",s=>{s.start(staged);s.next();s.rebuild();s.complete();s.complete();return s.calls.map(x=>x.kind).join(",")==="staged,staged,sync"&&s.calls.every(x=>x.owner)}],
 ["discarded queue cannot resume after unlocking",s=>{s.start(staged);s.lock();s.next();s.unlock();s.complete();return s.calls.length===0&&s.state().queued===0&&!s.state().sync}],
 ["not initialized at dispatch",s=>{s.start(staged);s.notReady();s.next();return s.calls.length===0}],
 ["missing load answer at dispatch",s=>{s.start(staged);s.noAnswer();s.next();return s.calls.length===0}],
 ["epoch changes during import",s=>{s.start(staged);s.next();s.epoch();s.complete();return s.calls.length===1&&s.state().queued===0&&!s.state().sync}],
 ["repeated completion after stale queue invalidation",s=>{s.start(staged);s.next();s.replace();s.complete();s.complete();return s.calls.length===1&&!s.state().running&&!s.state().sync}]
 ];
 return {actualLifecycle:c>=0&&d>c,results:cases.map(([name,fn])=>{try{const s=factory();const pass=fn(s);return{name,pass,calls:s.calls}}catch(e){return{name,pass:false,error:String(e)}}})};
}

const result=probe(fs.readFileSync(process.argv[2],"utf8"));console.log(JSON.stringify(result,null,2));if(!result.results.every(x=>x.pass))process.exitCode=1;
