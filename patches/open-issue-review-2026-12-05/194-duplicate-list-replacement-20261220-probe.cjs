// Node CLI: pass both full JS files reconstructed at ddaccafd after six preceding 20.12 patches, BEFORE this patch.
const fs=require("node:fs");
function extract(s,n){const m=new RegExp("^  (?:async )?function "+n+"\\(","m").exec(s);if(!m)throw Error("missing "+n);const e=s.indexOf("\n  }",m.index);return s.slice(m.index,e+4)}
async function runProbe(source){
const funcs=["bereiteKontaktDateiPruefungVor","wendeKontaktDateiVorgabenAn","kontaktKonfliktNurErgaenzungen","mcpErgaenzeImportListenAuswahl","mcpImportEntscheidungenAnwenden","kontaktDateiAuswahlVollstaendig","mcpDublettenAuftragStatus","mcpDublettenAuftragEntscheiden","baumKontaktEntwurf"];
const code=funcs.map(n=>extract(source,n)).join("\n");
const modes=["same-call","incremental","correction","unique","cross-field","add-replace","keep","stale","duplicate-incoming-index","unchosen-address","exact-match"];
const test=new Function("mode",`return (async()=>{
const kopie=x=>JSON.parse(JSON.stringify(x)), _=x=>x, uid=()=>"fixture-id";
const kanonischerEntwurf=JSON.stringify, kontaktZeitGueltig=x=>Number.isFinite(x)&&x>0, kontaktInhaltszeit=async k=>k.id==="t"?10:20, personalSyncHash=async()=>"a".repeat(64);
const indexiereKontakt=()=>{},baumKontaktIndexiere=()=>{},kontaktKonfliktHerkunft=()=>"fixture",kontaktKonfliktInhalt=k=>JSON.stringify([k.telefone||[],k.emailEintraege||[],k.anschriften||[]]);
const telefonListe=k=>k.telefone||[],emailEintragListe=k=>k.emailEintraege||[],anschriftListe=k=>k.anschriften||[];
const BAUM_KONTAKT_FELDER=["vorname","nachname","notiz"],BAUM_KONTAKT_LISTEN=Object.fromEntries(["telefone","emailEintraege","anschriften"].map(field=>[field,{lesen:k=>k[field]||[],setzen:(k,v)=>k[field]=v}]));
const kontaktFotoVarianten=()=>[],merkeKontaktFoto=()=>{},speichereKontaktFotoVarianten=()=>{},gueltigesTeildatum=()=>false;
const MagnolieMcp={ToolError:class extends Error{constructor(code,msg){super(msg);this.code=code}}};
const ziel={id:"t",vorname:"Target",telefone:[{wert:"10"},{wert:"20"}],emailEintraege:[{wert:"old@invalid.test"}],anschriften:mode==="unchosen-address"?[{wert:"old"}]:[]};
const source={id:"s",vorname:"Source",vcardRev:20,telefone:[{wert:mode==="exact-match"?"10":"30"},{wert:"40"}],emailEintraege:[{wert:"new@invalid.test"}],anschriften:mode==="unchosen-address"?[{wert:"new"}]:[]};
const DATEN={kontakte:[ziel,source],einstellungen:{sync:{kontaktNeuereBevorzugen:false}}};
const initial=JSON.stringify(DATEN);
${code}
const preparation=bereiteKontaktDateiPruefungVor([source],"",false,ziel.id,true);await preparation.hashes;wendeKontaktDateiVorgabenAn(preparation);
if(preparation.bestand!==DATEN||preparation.plaene[0].kandidaten[0]!==ziel||preparation.plaene[0].karte.id!==undefined)throw Error("fixture prep binding");
const job={token:"token",ziel,anderer:source,bookRevision:"rev",version:0,expires:1000,preparation};
const mcpDublettenAuftragLesen=()=>job, signal={aborted:false};
const rep=(i,j,field="telefone")=>({field,incoming_index:i,existing_index:j,choice:"replace"});
const add=(i,field="telefone")=>({field,incoming_index:i,choice:"add"});
function choose(lists,action="merge",expected=job.version){return mcpDublettenAuftragEntscheiden("owner",{token:"token",expected_selection_revision:expected,decision:{index:0,target_id:"t",action,lists}},signal)}
const state=()=>JSON.stringify([job.version,job.preparation.plaene]);
let error=null,lateError=null,unchanged=null,status=null,phones=null,mails=null,expectedError=null,expectedPhones=null;
if(mode==="incremental"||mode==="correction")choose([rep(0,0)]);
if(mode==="stale")choose([rep(0,0)]);
let before=state();
try{
if(mode==="same-call")status=choose([rep(0,0),rep(1,0)]);
else if(mode==="incremental"||mode==="correction")status=choose([rep(1,0)]);
else if(mode==="unique")status=choose([rep(0,0),rep(1,1)]);
else if(mode==="cross-field")status=choose([rep(0,0),rep(0,0,"emailEintraege")]);
else if(mode==="add-replace")status=choose([rep(0,0),add(1)]);
else if(mode==="keep")status=choose([],"keep");
else if(mode==="stale")status=choose([rep(1,1)],"merge",0);
else if(mode==="duplicate-incoming-index")status=choose([rep(0,0),rep(0,1)]);
else if(mode==="unchosen-address")status=choose([rep(0,0)]);
else if(mode==="exact-match")status=choose([rep(1,1)]);
}catch(e){error=e.code||e.message}
unchanged=state()===before;
if(mode==="correction"&&error==="invalid_selection"){status=choose([rep(1,1)]);}
if(status?.decision_ready){
const plan=job.preparation.plaene[0];
try{const draft=baumKontaktEntwurf(ziel,plan.karte,plan.auswahl,plan.modus,"import");phones=telefonListe(draft).map(x=>x.wert);mails=emailEintragListe(draft).map(x=>x.wert)}catch(e){lateError=e.message}
}
if(["same-call","incremental","correction","duplicate-incoming-index"].includes(mode))expectedError="invalid_selection";
if(mode==="stale")expectedError="conflict";
if(mode==="unique"||mode==="correction")expectedPhones=["30","40"];
if(mode==="cross-field"||mode==="add-replace")expectedPhones=["30","20","40"];
if(mode==="keep")expectedPhones=["10","20"];
if(mode==="exact-match")expectedPhones=["10","40"];
let pass=JSON.stringify(DATEN)===initial&&!lateError;
if(expectedError)pass=pass&&error===expectedError&&unchanged;
else pass=pass&&!error;
if(expectedPhones)pass=pass&&status?.decision_ready===true&&JSON.stringify(phones)===JSON.stringify(expectedPhones);
if(mode==="cross-field")pass=pass&&JSON.stringify(mails)===JSON.stringify(["new@invalid.test"]);
if(mode==="unchosen-address")pass=pass&&status?.decision_ready===false;
return {mode,pass:!!pass,error,lateError,unchanged,ready:status?.decision_ready??null,revision:job.version,phones,mails,bookUnchanged:JSON.stringify(DATEN)===initial};
})()`);
return Promise.all(modes.map(test));
}
const oldAnchor="    mcpImportEntscheidungenAnwenden(job, [kopie(decision)]);\n    return mcpDublettenAuftragStatus(job);\n",newAnchor="    // Validate the effective (possibly incrementally selected) list plan before\n    // publishing its revision; the import draft rejects a double replacement.\n    const staged = { ...job, preparation: { ...job.preparation } };\n    mcpImportEntscheidungenAnwenden(staged, [kopie(decision)]);\n    const plan = staged.preparation.plaene[0];\n    if (plan.modus === \"merge\") {\n      const target = plan.kandidaten.find(contact => contact.id === plan.zielId);\n      for (const [field, rule] of Object.entries(BAUM_KONTAKT_LISTEN)) {\n        const old = rule.lesen(target), incoming = rule.lesen(plan.karte), replaced = new Set();\n        for (const [index, entry] of incoming.entries()) {\n          if (old.some(value => kanonischerEntwurf(value) === kanonischerEntwurf(entry))) continue;\n          const choice = plan.auswahl.listen?.[field]?.[index];\n          if (typeof choice !== \"string\" || !choice.startsWith(\"replace:\")) continue;\n          const existing = Number(choice.slice(8));\n          if (!Number.isInteger(existing) || existing < 0 || existing >= old.length || replaced.has(existing))\n            throw new MagnolieMcp.ToolError(\"invalid_selection\", \"Each existing list entry can be replaced only once\");\n          replaced.add(existing);\n        }\n      }\n    }\n    job.preparation.plaene = staged.preparation.plaene;\n    job.version = staged.version;\n    return mcpDublettenAuftragStatus(job);\n";
(async()=>{for(const path of process.argv.slice(2)){const s=fs.readFileSync(path,"utf8");if(s.split(oldAnchor).length!==2)throw Error("context");const t=s.replace(oldAnchor,newAnchor);new Function(s);new Function(t);if(t.replace(newAnchor,oldAnchor)!==s)throw Error("roundtrip");const before=await runProbe(s),after=await runProbe(t);console.log(JSON.stringify({path,before,after},null,2));if(before.filter(x=>x.pass).length!==8||after.some(x=>!x.pass))process.exitCode=1;}})().catch(e=>{console.error(e);process.exitCode=1});
