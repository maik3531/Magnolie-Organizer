// Run with Node.js, arguments: pinned Linux JS and pinned Windows JS.
// The controlled method harness deliberately stubs browser/native services.
const fs=require("node:fs");
const assert=require("node:assert/strict");
const crypto=require("node:crypto");
const expected=["60c10ea6ba2ab652ded26a00d0cdee8b60bf9d14","1928f6c5f991dc70b943eeaf5853bbb11807209e"];
const test=`let initialisiert=true,antwortErhalten=true,gesperrt=false,Bruecke={vorhanden:true},window={MagnolieMcp:true},document={hidden:false},DATEN={einstellungen:{regional:{timeZoneManagement:"automatic"}}};
let mcpRestoreAktiv={phase:"sent"},aktiveZeichenblaetter=new Map(),modalStapel=[],automatischeZonenPruefungen=new WeakMap();
let calls={status:0,detect:0,save:0,import:0,sync:0}, setupImportWarteschlange=["thunderbird"],setupImportLaeuft=false,setupSyncStarten=true;
class AbortController {constructor(){this.signal={aborted:false}}}
function mcpRestoreBusy(){throw new Error("native_busy")}function restoreBuchAktuell(){return true}function editorIstGeaendert(){return false}
function mcpRegionaleEinstellungenWerkzeuge(){return [{call:async()=>{calls.status++;return {revision:1,time_zone_detection_available:true}}}]}
function mcpZeitzonenWerkzeuge(){return [{},{call:async()=>{calls.detect++}}]}
function eigeneIanaZeitzone(){return "Europe/Berlin"}function zeitzonenVerankerungsPlan(){return []}
function planeSpeichern(){calls.save++}function nachDauerhaftemSpeichern(ok){ok()}function starteImport(){calls.import++}function starteSync(){calls.sync++}
return (async()=>{const checks=[]; const check=(name,ok)=>{checks.push({name,ok});if(!ok)throw Error(name)};
await aktualisiereAutomatischeZeitzone();check("pending restore blocks automatic zone query",calls.status===0&&calls.detect===0);
let blocked=false;try{await sichereZeitzonenVerankerung({aborted:false})}catch(e){blocked=e.message==="native_busy"}check("pending restore blocks anchoring save",blocked&&calls.save===0);
starteNaechstenSetupImport();check("setup queue itself has no restore/ACK gate (integration constraint)",calls.import===1);
mcpRestoreAktiv=null;setupImportLaeuft=false;starteNaechstenSetupImport();check("existing setup queue drains to sync",calls.sync===1);
await aktualisiereAutomatischeZeitzone();check("automatic zone check resumes after cleared restore",calls.status===1&&calls.detect===1);return checks})()`;
(async()=>{assert.equal(process.argv.length,4);for(let n=0;n<2;n++){const bytes=fs.readFileSync(process.argv[n+2]);const sha=crypto.createHash("sha1").update("blob "+bytes.length+"\0").update(bytes).digest("hex");assert.equal(sha,expected[n]);const c=bytes.toString("utf8");function extract(name){const lines=c.split("\n");let i=lines.findIndex(l=>new RegExp("^  (?:async )?function "+name+"\\(").test(l));assert(i>=0,name);let j=lines.findIndex((l,k)=>k>i&&l==="  }");assert(j>=0,name);return lines.slice(i,j+1).join("\n")}const methods=["mcpEditorPruefen","aktualisiereAutomatischeZeitzone","sichereZeitzonenVerankerung","starteNaechstenSetupImport"].map(extract).join("\n");console.log(JSON.stringify({sha,checks:await new Function(methods+"\n"+test)()},null,2))}})().catch(e=>{console.error(e);process.exitCode=1});
