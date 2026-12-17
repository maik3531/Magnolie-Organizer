// Usage: node 194-duplicate-snapshot-chain-20261217-probe.cjs <unpatched anwendung.js> [<unpatched anwendung.js> ...]
// Extracts actual pinned functions; native bridge, save completion, preview and data are fixtures.
function extract(src,name,method=false){const re=method?new RegExp("    "+name+"\\(nutzlast\\) \\{[\\s\\S]*?\\n    \\},"):new RegExp("  (?:async )?function "+name+"\\([^\\n]*\\) \\{[\\s\\S]*?\\n  \\}");const matches=src.match(re);if(!matches)throw Error("missing "+name);return method?"function "+matches[0].trim().slice(0,-1):matches[0]}
const modes=["normal","save-failed","send-failed","negative-ack","wrong-token","duplicate-ack","no-ack","editor-before-ack","dialog-before-ack","book-before-ack","revision-before-ack","lock-before-ack","sync-before-ack","cancel-preview","reject-preview","invalid-preview"];
async function run(source,mode,patched){
 const original=extract(source,"starteDublettenAbgleich");
 const old="const gueltig = () => DATEN === bestand && !gesperrt && !syncLaeuft && kanonischerEntwurf(DATEN) === revision;";
 const next="const gueltig = () => DATEN === bestand && !gesperrt && !syncLaeuft &&\n      !aktiverEditor && !kontaktDateiPruefungSchliessen && kanonischerEntwurf(DATEN) === revision;";
 if(original.split(old).length!==2)throw Error("guard mismatch");
 const code=[patched?original.replace(old,next):original,...["mitMutationsSnapshot","nachDauerhaftemSpeichern","kanonischerEntwurf"].map(n=>extract(source,n)),extract(source,"mutationsSnapshot",true)].join("\n");
 const f=new Function("mode",`return (async()=>{
 let gesperrt=false,syncLaeuft=false,aktiverEditor=null,kontaktDateiPruefungSchliessen=null;
 let initialisiert=true,antwortErhalten=true,wartendeSpeicherAktionen=[];
 const a={id:"a",uid:"ua",vorname:"A"},b={id:"b",uid:"ub",vorname:"A"};
 let DATEN={kontakte:[a,b],jahrestage:[]}; const original=DATEN;
 const mutationsAktionen=new Map(),notes=[],messages=[],events=[];let serial=0,trash=0,draw=0;
 const uid=()=>"snapshot-"+(++serial),_=s=>s,zettel=s=>notes.push(s),kopie=x=>JSON.parse(JSON.stringify(x));
 const findeDubletten=()=>DATEN.kontakte.length===2?[[a,b]]:[],dublettenSchluessel=()=>["n:A"];
 const kontaktKonfliktNurErgaenzungen=()=>true;
 const baumKontaktBindungen=()=>[],baumKontaktBindung=()=>null,setzeBaumKontaktBindung=()=>{},kontaktFotoVarianten=()=>[],merkeKontaktFoto=()=>{};
 const kontaktInhaltszeit=async()=>1;
 // Preview boundary fixture: the actual UI and draft builder are not run.
 const pruefeKontaktDateiImport=async()=>mode==="cancel-preview"?null:{gueltig:()=>mode!=="invalid-preview",daten:{kontakte:[kopie(a),kopie(b)],jahrestage:[]}};
 const inDenPapierkorb=()=>{trash++;events.push("trash")},kontaktName=k=>k.id,normalisiereKontaktVerweise=()=>{},zeichneAlles=()=>{draw++;events.push("draw")};
 const speichereJetzt=()=>{events.push("save-request")};
 const Bruecke={vorhanden:true,sende:m=>{messages.push(m);events.push("snapshot-send");return mode!=="send-failed"}};
 ${code}
 if(mode==="reject-preview")kontaktDateiPruefungSchliessen=()=>{};
 await starteDublettenAbgleich();
 const beforeSave={trash,count:DATEN.kontakte.length,sent:messages.length,pending:mutationsAktionen.size};
 function settleSave(ok){const q=wartendeSpeicherAktionen;wartendeSpeicherAktionen=[];for(const x of q)ok?x.aktion():x.beiFehler(Error("synthetic save failure"));}
 settleSave(mode!=="save-failed");
 const afterSave={trash,count:DATEN.kontakte.length,sent:messages.length,pending:mutationsAktionen.size};
 const token=messages[0]?.token;
 if(mode==="editor-before-ack")aktiverEditor={draft:true};
 if(mode==="dialog-before-ack")kontaktDateiPruefungSchliessen=()=>{};
 if(mode==="book-before-ack")DATEN={kontakte:[kopie(a),kopie(b)],jahrestage:[]};
 if(mode==="revision-before-ack")DATEN.extra=1;
 if(mode==="lock-before-ack")gesperrt=true;
 if(mode==="sync-before-ack")syncLaeuft=true;
 if(token&&mode!=="no-ack"){events.push("snapshot-ack");mutationsSnapshot({token:mode==="wrong-token"?"other":token,ok:mode!=="negative-ack"});}
 if(mode==="duplicate-ack"&&token)mutationsSnapshot({token,ok:true});
 const afterAck={trash,count:DATEN.kontakte.length,draw,pending:mutationsAktionen.size,originalCount:original.kontakte.length,savePending:wartendeSpeicherAktionen.length};
 return {beforeSave,afterSave,afterAck,notes,events,messages:messages.map(m=>({cmd:m.cmd,reason:m.reason,token:m.token}))};
 })()`);
 return await f(mode)
}
function check(mode,r){
 const mutate=["normal","duplicate-ack"].includes(mode),previewBlock=["cancel-preview","reject-preview","invalid-preview"].includes(mode);
 const dispatched=!previewBlock&&mode!=="save-failed", pendingAfter=["wrong-token","no-ack"].includes(mode)?1:0;
 return r.beforeSave.trash===0&&r.beforeSave.count===2&&r.beforeSave.sent===0&&r.beforeSave.pending===(previewBlock?0:1)&&r.afterSave.trash===0&&r.afterSave.count===2&&r.afterSave.sent===(dispatched?1:0)&&r.afterSave.pending===(dispatched&&mode!=="send-failed"?1:0)&&r.afterAck.trash===+mutate&&r.afterAck.count===2-+mutate&&r.afterAck.draw===+mutate&&r.afterAck.pending===pendingAfter&&r.afterAck.savePending===+mutate&&r.messages.every(m=>m.cmd==="mutations_snapshot"&&m.reason==="pre-contact-merge"&&m.token==="snapshot-1");
}
async function inspect(source){
 const matrix=[];for(const m of modes){const before=await run(source,m,false),after=await run(source,m,true);matrix.push({mode:m,before:check(m,before),after:check(m,after),beforeDetails:before,afterDetails:after})}return matrix;
}
(async()=>{const fs=require("node:fs");if(process.argv.length<3)throw Error("supply original source path(s)");for(const path of process.argv.slice(2)){const matrix=await inspect(fs.readFileSync(path,"utf8"));console.log(JSON.stringify({path,matrix},null,2));if(matrix.some(r=>!r.after))process.exitCode=1;}})().catch(e=>{console.error(e);process.exitCode=1;});
