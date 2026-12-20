// Node CLI: pass full JS files reconstructed at ddaccafd after the five preceding 20.12 patches, BEFORE this patch.
// Real import/merge/contact-person/reference/duplicate-apply product excerpts; synthetic leaf providers, selected plan, session and native transport.
const fs=require("node:fs");
function extract(s,n){const m=new RegExp("^  (?:async )?function "+n+"\\(","m").exec(s);if(!m)throw Error("missing "+n);const e=s.indexOf("\n  }",m.index);return s.slice(m.index,e+4)}
const modes=["keep-target-source","keep-target-source-alias","keep-target-own-alias","replace-source-target","replace-source-own-alias","merge-source-target","merge-target-source","keep-target-third","replace-source-third","third-source-remap","replace-removes-target-link","keep-discards-source-link","unrelated-self"];
async function runProbe(source){
const names=["kontaktpersonenListe","setzeKontaktpersonen","aufgeloesteKontaktpersonen","aktualisiereKontaktpersonen","kontaktZeitInhaltGleich","normalisiereKontaktVerweise","vervollstaendigeDublettenEntwurf","kontaktDateiAuswahlVollstaendig","erstelleKontaktDateiEntwurf","mitBaumKontaktEntwurf","baumKontaktEntwurf","mergeKontakte","inDenPapierkorb","begrenzePapierkorb","mcpDublettenAuftragAnwenden"];
const code=names.map(n=>extract(source,n)).join("\n");
const test=new Function("mode",`return (async()=>{
const kopie=x=>JSON.parse(JSON.stringify(x)), _=x=>x, uid=()=>"trash-1", kontaktName=k=>k.id;
const kanonischerText=x=>String(x||"").toLowerCase(), telefonSchluessel=x=>String(x||""), kanonischerEntwurf=JSON.stringify, sauberesFoto=()=>"", telefonListe=k=>k.telefon?[{wert:k.telefon}]:[], emailEintragListe=()=>[], anschriftListe=()=>[], sozialeMedienListe=()=>[], setzeSozialeMedien=()=>{}, setzeTelefonListe=()=>{}, setzeEmailListe=()=>{}, setzeAnschriftListe=()=>{}, vereineSozialeMedien=()=>[];
const baumKontaktBindungen=()=>[],baumKontaktBindung=()=>null,setzeBaumKontaktBindung=()=>{},kontaktFotoVarianten=()=>[],merkeKontaktFoto=()=>{},speichereKontaktFotoVarianten=()=>{},uebernehmeKontaktFoto=()=>false;
const BAUM_KONTAKT_FELDER=["vorname","nachname"], BAUM_KONTAKT_LISTEN={telefone:{lesen:telefonListe,setzen:setzeTelefonListe},emailEintraege:{lesen:emailEintragListe,setzen:setzeEmailListe},anschriften:{lesen:anschriftListe,setzen:setzeAnschriftListe}};
const kontaktKonfliktInhalt=JSON.stringify, personalSyncKanonisch=JSON.stringify,kontaktBaumInhalt=k=>({kontakt:k}),kontaktInhaltszeit=async()=>1,kontaktZeitAusQuelle=async()=>{},merkeTelefonAbgleichSchreibwunsch=()=>{},kontaktWerteProjektion=()=>({}),gueltigesTeildatum=()=>false,kanonischesGeburtsdatum=()=>"",kanonischesJahresdatum=()=>"",kontaktGeburtstagNurAmKontakt=()=>false,verknuepfeKontaktGeburtstag=()=>{},verknuepfeKontaktJubilaeum=()=>{};
const papierkorbNurManuell=()=>false,PAPIERKORB_HOECHSTENS=100,enumWert=(v,values,fallback)=>values[v]||fallback, weckeAutomatischenNotesAbgleich=()=>{throw Error("unexpected live trash")},personalSyncNotizWireId=x=>x;
const MagnolieMcp={ToolError:class extends Error{constructor(code,msg){super(msg);this.code=code}}};
const ziel={id:"t",uid:"ut",vorname:"Target",kontaktAliase:{ids:["old-t"],uids:[]}},anderer={id:"s",uid:"us",vorname:"Source",kontaktAliase:{ids:["old-s"],uids:[]}},third={id:"x",uid:"ux",vorname:"Third"};
const link=(k,id)=>setzeKontaktpersonen(k,[{kontaktId:id,name:"cached",status:"friend"}]);
const action=mode.startsWith("replace")?"replace":mode.startsWith("merge")?"merge":"keep";
if(mode==="keep-target-source"||mode==="merge-target-source"||mode==="replace-removes-target-link")link(ziel,"s");
if(mode==="keep-target-source-alias")link(ziel,"old-s");
if(mode==="keep-target-own-alias")link(ziel,"old-t");
if(mode==="replace-source-target"||mode==="merge-source-target"||mode==="keep-discards-source-link")link(anderer,"t");
if(mode==="replace-source-own-alias")link(anderer,"old-s");
if(mode==="keep-target-third")link(ziel,"x");
if(mode==="replace-source-third")link(anderer,"x");
if(mode==="third-source-remap")link(third,"old-s");
if(mode==="unrelated-self")link(third,"x");
let DATEN={kontakte:[ziel,anderer,third],jahrestage:[],termine:[],aufgaben:[],smsVerlauf:[],smsPlanung:[],papierkorb:[],kontaktImportAblehnungen:[],einstellungen:{papierkorb:{an:true}}};
const original=JSON.stringify(DATEN);
let gesperrt=false,Bruecke={vorhanden:true},terminIndexVeraltet=false,jahrestagIndexVeraltet=false, originalKontaktLetzterAck=null,letzterSpeicherText=original,letzterSpeicherSha256="a".repeat(64),laufenderSpeicher=null,snapshots=0,commits=0,removed=false;
const mcpDublettenUnbestaetigteSpeicherungen=new WeakMap();
const signal={aborted:false,addEventListener(){},removeEventListener(){}};
const job={token:"token",ziel,anderer,book:DATEN,before:original,bookRevision:"rev",version:1,controller:{signal},preparation:{bestand:DATEN,plaene:[{karte:kopie(anderer),zielId:"t",modus:action,gewaehlt:true,auswahl:{felder:{},listen:{}}}],ablehnungen:[],providerIds:["t"],hashes:Promise.resolve()}};
const mcpDublettenAuftragLesen=()=>job,mcpDublettenAuftragStatus=()=>({decision_ready:true}),mcpDublettenAuftragPruefen=()=>{if(JSON.stringify(DATEN)!==original)throw Error("live data modified before commit")},mcpDublettenAuftragEntfernen=()=>{removed=true};
const mcpMutationsSnapshot=async(reason,signal,check)=>{if(check)check();snapshots++;};
const mcpSchreiben=async(signal,mutation)=>{let r=await mutation();commits++;letzterSpeicherText=JSON.stringify(DATEN);originalKontaktLetzterAck={text:letzterSpeicherText,sha256:letzterSpeicherSha256};return {...r,persisted:true}};
${code}
let error=null,result=null;try{result=await mcpDublettenAuftragAnwenden("owner",{token:"token",expected_book_revision:"rev",expected_selection_revision:1},signal)}catch(e){error=e.code||e.message}
const survivor=DATEN.kontakte.find(k=>k.id==="t"), self=aufgeloesteKontaktpersonen(survivor,DATEN).some(p=>p.kontaktId==="t"&&p.verknuepfungFehlt===true);
const conflict=["keep-target-source","keep-target-source-alias","keep-target-own-alias","replace-source-target","replace-source-own-alias","merge-source-target","merge-target-source"].includes(mode);
const thirdLink=aufgeloesteKontaktpersonen(DATEN.kontakte.find(k=>k.id==="x"),DATEN);
const linkOk=mode==="keep-target-third"||mode==="replace-source-third"?aufgeloesteKontaktpersonen(survivor,DATEN).some(p=>p.kontaktId==="x"&&!p.verknuepfungFehlt&&p.name==="Third"):mode==="third-source-remap"?thirdLink.some(p=>p.kontaktId==="t"&&!p.verknuepfungFehlt&&p.name==="Target"):mode==="unrelated-self"?thirdLink.some(p=>p.kontaktId==="x"&&p.verknuepfungFehlt):true;
const pass=conflict?error==="conflict"&&JSON.stringify(DATEN)===original&&snapshots===0&&commits===0:!error&&result?.persisted===true&&snapshots===1&&commits===1&&!self&&linkOk&&DATEN.kontakte.length===2&&DATEN.papierkorb.length===1;
return {mode,pass,error,snapshots,commits,self,linkOk,unchanged:JSON.stringify(DATEN)===original};
})()`);
return Promise.all(modes.map(test));
}
const oldAnchor="      normalisiereKontaktVerweise(draft);\n      mcpDublettenAuftragPruefen(job);\n      let expectedSaveText, previousSaveAck;\n",newAnchor="      normalisiereKontaktVerweise(draft);\n      const mergedContact = draft.kontakte.find(k => k.id === job.ziel.id);\n      if (kontaktpersonenListe(mergedContact).some(person => person.kontaktId === mergedContact.id || ids.has(person.kontaktId)))\n        throw new MagnolieMcp.ToolError(\"conflict\", \"The merged contact cannot be its own contact person; resolve the link before applying\");\n      mcpDublettenAuftragPruefen(job);\n      let expectedSaveText, previousSaveAck;\n";
(async()=>{for(const path of process.argv.slice(2)){const s=fs.readFileSync(path,"utf8");if(s.split(oldAnchor).length!==2)throw Error("context");const t=s.replace(oldAnchor,newAnchor);new Function(s);new Function(t);const before=await runProbe(s),after=await runProbe(t);console.log(JSON.stringify({path,before,after},null,2));if(before.filter(x=>x.pass).length!==6||after.some(x=>!x.pass))process.exitCode=1;}})().catch(e=>{console.error(e);process.exitCode=1;});
