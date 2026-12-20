// Node CLI: node 194-duplicate-identity-collisions-20261220-probe.cjs <before.js> <after.js> [<before-windows.js> <after-windows.js>]
// Inputs must be the full candidate after the first three 20.12 patches, and then after this fourth patch.
// Actual product function excerpts; import preparation, native snapshot/save, session/revision guard and UI helpers are synthetic.
const fs=require("node:fs");
function extract(s,name){const re=new RegExp("^  (?:async )?function "+name+"\\(","m");let m=re.exec(s);if(!m)throw Error("missing "+name);let end=s.indexOf("\n  }",m.index);return s.slice(m.index,end+4)}
const modes=["normal","source-old-id-alias","target-old-id-alias","removed-id-alias","source-old-id-live","source-old-uid-alias","source-old-uid-live","target-uid-live","same-pair-uid","namespace-separate","unrelated-ambiguity","trash-disabled","pre-snapshot-cancel"];
async function runProbe(source,modes){
 const names=["vervollstaendigeDublettenEntwurf","normalisiereKontaktVerweise","inDenPapierkorb","begrenzePapierkorb","mcpDublettenAuftragAnwenden"];
 const code=names.map(n=>extract(source,n)).join("\n");
 const test=new Function("mode",`return (async()=> {
 const kopie=x=>JSON.parse(JSON.stringify(x)), _=x=>x, uid=()=>"trash-1", kontaktName=k=>k.id;
 const baumKontaktBindungen=()=>[], baumKontaktBindung=()=>null, setzeBaumKontaktBindung=()=>{}, kontaktFotoVarianten=()=>[], merkeKontaktFoto=()=>{};
 const aktualisiereKontaktpersonen=()=>{}, papierkorbNurManuell=()=>false, PAPIERKORB_HOECHSTENS=100;
 const enumWert=(v,values,fallback)=>values[v]||fallback;
 const weckeAutomatischenNotesAbgleich=()=>{throw Error("unexpected live trash mutation")}, personalSyncNotizWireId=x=>x;
 const MagnolieMcp={ToolError:class extends Error{constructor(code,msg){super(msg);this.code=code}}};
 let ziel={id:"t",uid:"ut",kontaktAliase:{ids:["old-t"],uids:["old-ut"]}}, anderer={id:"s",uid:"us",kontaktAliase:{ids:["old-s"],uids:["old-us"]}}, third={id:"x",uid:"ux"};
 if(mode==="source-old-id-alias")third.kontaktAliase={ids:["old-s"]};
 if(mode==="target-old-id-alias")third.kontaktAliase={ids:["old-t"]};
 if(mode==="removed-id-alias")third.kontaktAliase={ids:["s"]};
 if(mode==="source-old-id-live")third.id="old-s";
 if(mode==="source-old-uid-alias")third.kontaktAliase={uids:["old-us"]};
 if(mode==="source-old-uid-live")third.uid="old-us";
 if(mode==="target-uid-live")third.uid="ut";
 if(mode==="same-pair-uid")anderer.uid=ziel.uid;
 if(mode==="namespace-separate")third.uid="old-s";
 const DATEN={kontakte:[ziel,anderer,third],jahrestage:[{kontaktId:"s"}],termine:[{kontaktId:"old-s"}],aufgaben:[{kontaktId:"old-t"}],smsVerlauf:[{kontaktId:"s"}],smsPlanung:[{kontaktId:"old-s"}],papierkorb:[],einstellungen:{papierkorb:{an:mode!=="trash-disabled"}}};
 if(mode==="unrelated-ambiguity"){third.kontaktAliase={ids:["other"]};DATEN.kontakte.push({id:"y",uid:"uy",kontaktAliase:{ids:["other"]}});DATEN.termine.push({kontaktId:"other"});}
 const original=JSON.stringify(DATEN);
 let gesperrt=false,Bruecke={vorhanden:true},terminIndexVeraltet=false,jahrestagIndexVeraltet=false, originalKontaktLetzterAck=null,letzterSpeicherText="",snapshots=0,commits=0,removed=false;
 const signal={aborted:false,addEventListener(){},removeEventListener(){}};
 const job={token:"token",ziel,anderer,book:DATEN,bookRevision:"rev",version:1,controller:{signal},preparation:{}};
 const mcpDublettenAuftragLesen=()=>job,mcpDublettenAuftragStatus=()=>({decision_ready:true}),mcpDublettenAuftragPruefen=()=>{if(signal.aborted)throw new MagnolieMcp.ToolError("cancelled","cancelled");if(JSON.stringify(DATEN)!==original)throw Error("live data modified before commit")};
 const mcpDublettenAuftragEntfernen=()=>{removed=true};
 const erstelleKontaktDateiEntwurf=async()=>({daten:{...DATEN,kontakte:kopie(DATEN.kontakte),jahrestage:kopie(DATEN.jahrestage)}});
 const mcpMutationsSnapshot=async()=>{snapshots++;if(mode==="pre-snapshot-cancel")signal.aborted=true;};
 const mcpSchreiben=async(signal,mutation)=>{let r=await mutation();commits++;letzterSpeicherText=JSON.stringify(DATEN);originalKontaktLetzterAck={text:letzterSpeicherText};return {...r,persisted:true}};
 ${code}
 let error=null,result=null;try{result=await mcpDublettenAuftragAnwenden("owner",{token:"token",expected_book_revision:"rev",expected_selection_revision:1},signal)}catch(e){error=e.code||e.message}
 const conflict=["source-old-id-alias","target-old-id-alias","removed-id-alias","source-old-id-live","source-old-uid-alias","source-old-uid-live","target-uid-live"].includes(mode);
 let pass= conflict ? error==="conflict"&&JSON.stringify(DATEN)===original&&snapshots===0&&commits===0 : mode==="pre-snapshot-cancel" ? error==="cancelled"&&JSON.stringify(DATEN)===original&&snapshots===1&&commits===0 : !error&&result?.persisted===true&&snapshots===1&&commits===1&&DATEN.kontakte.filter(k=>k.id==="s").length===0&&["jahrestage","termine","aufgaben","smsVerlauf","smsPlanung"].every(f=>DATEN[f][0].kontaktId==="t")&&DATEN.papierkorb.length===(mode==="trash-disabled"?0:1)&&(mode==="trash-disabled"||DATEN.papierkorb[0].eintrag.id==="s")&&(mode!=="unrelated-ambiguity"||DATEN.termine[1].kontaktId==="other");
 return {mode,pass,error,snapshots,commits,removed,liveUnchanged:JSON.stringify(DATEN)===original,refs:["jahrestage","termine","aufgaben","smsVerlauf","smsPlanung"].map(f=>DATEN[f][0].kontaktId)};
 })()`);
 return Promise.all(modes.map(test));
}
(async()=>{const args=process.argv.slice(2);if(!args.length||args.length%2)throw Error("Provide before/after source pairs");let all=[];for(let i=0;i<args.length;i+=2){const a=fs.readFileSync(args[i],"utf8"),b=fs.readFileSync(args[i+1],"utf8");new Function(a);new Function(b);const before=await runProbe(a,modes),after=await runProbe(b,modes);all.push({before,after});if(before.filter(x=>x.pass).length!==7||after.some(x=>!x.pass))process.exitCode=1;}console.log(JSON.stringify(all,null,2));})().catch(e=>{console.error(e);process.exitCode=1;});
