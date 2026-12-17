// Run: node 194-duplicate-editor-guard-20261217-probe.cjs <original anwendung.js> [<original anwendung.js> ...]

const oldGuard = "    const gueltig = () => DATEN === bestand && !gesperrt && !syncLaeuft && kanonischerEntwurf(DATEN) === revision;";
const newGuard = "    const gueltig = () => DATEN === bestand && !gesperrt && !syncLaeuft &&\n      !aktiverEditor && !kontaktDateiPruefungSchliessen && kanonischerEntwurf(DATEN) === revision;";
function extract(src) {
  const match=src.match(/  async function starteDublettenAbgleich\(\) \{[\s\S]*?\n  \}\n(?=\n  function )/);
  if (!match) throw Error("actual product method not found");
  return match[0];
}
const modes=["normal","hash-editor","hash-dialog","preview-editor","preview-dialog","snapshot-editor","snapshot-dialog","hash-lock","preview-book","snapshot-revision"];
async function run(fn,mode) {
 const make=new Function("mode",`return (async()=> {
 let gesperrt=false,syncLaeuft=false,aktiverEditor=null,kontaktDateiPruefungSchliessen=null;
 const a={id:"a",uid:"a",vorname:"A"}, b={id:"b",uid:"b",vorname:"A"};
 let DATEN={kontakte:[a,b],jahrestage:[]};
 let preview=0,snapshot=0,trash=0,draw=0,notes=[];
 const kanonischerEntwurf=JSON.stringify, findeDubletten=()=>[[a,b]], dublettenSchluessel=()=>["n:A"];
 const _=s=>s,zettel=s=>notes.push(s),kopie=x=>JSON.parse(JSON.stringify(x));
 const kontaktKonfliktNurErgaenzungen=()=>true;
 const baumKontaktBindungen=()=>[],baumKontaktBindung=()=>null,setzeBaumKontaktBindung=()=>{},kontaktFotoVarianten=()=>[],merkeKontaktFoto=()=>{};
 function change(stage){if(mode===stage+"-editor")aktiverEditor={draft:true};if(mode===stage+"-dialog")kontaktDateiPruefungSchliessen=()=>{};if(mode===stage+"-lock")gesperrt=true;if(mode===stage+"-book")DATEN={kontakte:[a,b],jahrestage:[]};if(mode===stage+"-revision")DATEN.other=1;}
 const kontaktInhaltszeit=async()=>{change("hash");return 1};
 // Mirror the real preview's initial lock / other-contact-review guard.
 const pruefeKontaktDateiImport=async()=>{preview++;if(gesperrt||kontaktDateiPruefungSchliessen)return null;change("preview");return {gueltig:()=>true,daten:{kontakte:[kopie(a),kopie(b)],jahrestage:[]}}};
 const mitMutationsSnapshot=(reason,cb)=>{snapshot++;change("snapshot");cb()};
 const inDenPapierkorb=()=>trash++,kontaktName=k=>k.id,normalisiereKontaktVerweise=()=>{},zeichneAlles=()=>draw++,nachDauerhaftemSpeichern=()=>{};
 ${fn}
 await starteDublettenAbgleich();
 return {preview,snapshot,trash,draw,count:DATEN.kontakte.length,notes};
 })()`);
 return await make(mode);
}
function ok(mode,x) {
 const expected=mode==="normal"?1:0;
 return x.trash===expected&&x.draw===expected&&x.count===2-expected&&(mode.startsWith("hash-")?x.preview===0:mode.startsWith("preview-")?x.snapshot===0:true);
}
async function inspect(src) {
 const method=extract(src);
 if (method.split(oldGuard).length!==2) throw Error("original guard not unique");
 const corrected=method.replace(oldGuard,newGuard);
 const matrix=[];
 for (const mode of modes) {
   const old=await run(method,mode),fixed=await run(corrected,mode);
   matrix.push({mode,old:ok(mode,old),fixed:ok(mode,fixed),oldCount:old.count,fixedCount:fixed.count,oldPreview:old.preview,fixedPreview:fixed.preview,oldSnapshot:old.snapshot,fixedSnapshot:fixed.snapshot});
 }
 return matrix;
}

(async()=>{ const fs=require("node:fs"); if(process.argv.length<3)throw Error("supply original source path(s)"); for(const path of process.argv.slice(2)){const results=await inspect(fs.readFileSync(path,"utf8"));console.log(JSON.stringify({path,results},null,2));if(results.some(x=>!x.fixed))process.exitCode=1;}})().catch(e=>{console.error(e);process.exitCode=1;});
