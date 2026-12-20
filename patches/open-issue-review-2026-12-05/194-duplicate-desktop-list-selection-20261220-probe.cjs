// Pass reconstructed full JS files; Node uses real WebCrypto/UTF-8/base64.
function extract(s,n){const m=new RegExp("^  (?:async )?function "+n+"\\(","m").exec(s);if(!m)throw Error("missing "+n);const e=s.indexOf("\n  }",m.index);return s.slice(m.index,e+4)}
async function runProbe(source,host){
const names=["kanonischerText","kanonischerEntwurf","telefonTypen","kontaktLabel","telefonTypGruppe","telefonSchluessel","istEdsZeigerwert","telefonListe","emailAdresse","emailEintragListe","emailListe","anschriftListe","dublettenSchluessel","kontaktKonfliktNurErgaenzungen","bereiteKontaktDateiPruefungVor","wendeKontaktDateiVorgabenAn","kontaktDateiAuswahlVollstaendig","mcpErgaenzeImportListenAuswahl","mcpImportEntscheidungenAnwenden","pruefeDublettenPaar","mcpDublettenAuftragEntfernen","mcpDublettenAuftragPruefen","mcpDublettenAuftragLesen","mcpDublettenAuftragStatus","mcpDublettenAuftragEntscheiden","mcpDublettenWerkzeuge","mcpErgebnisSchema"];
const constants=source.match(/^  const BAUM_KONTAKT_FELDER = [^\n]+\n  const BAUM_KONTAKT_LISTEN = \{[\s\S]*?\n  \};/m)?.[0];if(!constants)throw Error("constants");
return new Function("host",`return (async()=>{
const {TextEncoder,crypto,btoa,decodeBase64,decodeUTF8}=host;
const kopie=x=>JSON.parse(JSON.stringify(x)),_=x=>x,S=x=>String(x??""),uid=()=>"fixture-id";
const telefonHeimatland=()=>"DE",TELEFON_REGIONEN={};
const kontaktZeitGueltig=x=>Number.isFinite(x)&&x>0,kontaktInhaltszeit=async k=>k.id==="t"?10:20,personalSyncHash=async()=>"a".repeat(64);
const indexiereKontakt=()=>{},baumKontaktIndexiere=()=>{},kontaktKonfliktHerkunft=()=>"fixture";
const kontaktKonfliktInhalt=k=>kanonischerEntwurf([telefonListe(k),emailEintragListe(k),anschriftListe(k)]);
const setzeTelefonListe=()=>{},setzeEmailListe=()=>{},setzeAnschriftListe=()=>{};
const MagnolieMcp={ToolError:class extends Error{constructor(code,msg){super(msg);this.code=code}}};
const mcpDublettenKontextPruefen=()=>{},clearTimeout=()=>{},mcpDublettenAuftraege=new Map();
const mcpDublettenAuftragBeginnen=()=>{},mcpDublettenAuftragAbbrechen=()=>{},mcpDublettenAuftragAnwenden=()=>{};
const ziel={id:"t",vorname:"Ada",nachname:"Beispiel",telefone:[{wert:"+491234567890",label:"Alt"}],emailEintraege:[{wert:"old@example.test"}],anschriften:[{strasse:"Alte Straße 1",ort:"Berlin",plz:"10115"}]};
const other={id:"s",vorname:"Ada",nachname:"Beispiel",vcardRev:20,telefone:[{wert:"+491234567891",label:"Büro 🪷"},{wert:"+491234567892",label:"e\\u0301 東京"}],emailEintraege:[{wert:"ÄDA@EXAMPLE.TEST",label:"Łódź"},{wert:"äda@example.test",typen:["WORK"]}],anschriften:[{strasse:"新しい通り 2",ort:"東京",plz:"100-0001",label:"家 🪷"}]};
const DATEN={kontakte:[ziel,other],einstellungen:{sync:{kontaktNeuereBevorzugen:false}}},initial=JSON.stringify(DATEN);
${constants}
${names.map(n=>extract(source,n)).join("\n")}
const preparation=bereiteKontaktDateiPruefungVor([other],"",false,ziel.id,true);await preparation.hashes;wendeKontaktDateiVorgabenAn(preparation);
const token="b".repeat(48),job={token,owner:"owner",book:DATEN,before:initial,ziel,anderer:other,bookRevision:"a".repeat(64),version:0,expires:Date.now()+100000,preparation,phase:"review",controller:{signal:{aborted:false},abort(){this.signal.aborted=true}}};
mcpDublettenAuftraege.set(token,job);
const tools=mcpDublettenWerkzeuge("owner"),foreign=mcpDublettenWerkzeuge("other"),lookup=(t,n)=>t.find(x=>x.name==="organizer_contact_duplicate_review_"+n);
const signal={aborted:false},read=()=>lookup(tools,"read").call({token},signal);
const list=(side,field,offset=0,limit=7,expected_revision)=>lookup(tools,"list_read").call({token,side,field,offset,limit,...(expected_revision===undefined?{}:{expected_revision})},signal);
async function whole(side,field,limit=7){let p=await list(side,field,0,limit),revision=p.revision,total=p.total_bytes,bytes=[...decodeBase64(p.data)],next=p.next_offset;while(next!==null){p=await list(side,field,next,limit,revision);if(p.revision!==revision||p.total_bytes!==total||p.offset!==next)throw Error("chunk binding");bytes.push(...decodeBase64(p.data));next=p.next_offset;if(bytes.length>total)throw Error("chunk overflow")}if(bytes.length!==total)throw Error("chunk length");return {value:JSON.parse(decodeUTF8(bytes)),revision,total}}
const choose=(action,lists=[])=>lookup(tools,"decide").call({token,expected_selection_revision:job.version,decision:{index:0,target_id:"t",action,lists}},signal);
const rep=(i,j,field="telefone")=>({field,incoming_index:i,existing_index:j,choice:"replace"}),keep=(i,field="telefone")=>({field,incoming_index:i,choice:"keep"});
const checks=[],check=(name,ok)=>checks.push({name,ok:!!ok}),eq=(x,y)=>JSON.stringify(x)===JSON.stringify(y);
check("actual preparation binds pair and strips source ID",preparation.bestand===DATEN&&preparation.plaene[0].kandidaten[0]===ziel&&preparation.plaene[0].karte.id===undefined);
check("initial action not confirmed",(await read()).decision_ready===false);
const p=await whole("source","telefone",1),e=await whole("source","emailEintraege",2),a=await whole("source","anschriften",3);
check("normalized phone Unicode byte chunks",eq(p.value,telefonListe(other))&&p.value[0].label==="Büro 🪷"&&p.value[1].label==="e\\u0301 東京");
check("normalized email Unicode dedup and chunks",eq(e.value,emailEintragListe(other))&&e.value.length===1&&e.value[0].wert==="äda@example.test"&&e.value[0].label==="Łódź");
check("normalized address Unicode chunks",eq(a.value,anschriftListe(other))&&a.value[0].ort==="東京"&&a.value[0].label==="家 🪷");
check("target data separate",eq((await whole("target","telefone")).value,telefonListe(ziel)));
check("selection is a supported side",lookup(tools,"list_read").inputSchema.properties.side.enum.includes("selection"));
let m=await choose("merge",[rep(0,0),keep(1)]);check("unresolved address blocks merge",m.decision_ready===false&&(await read()).lists.find(x=>x.field==="anschriften").unresolved_count===1);
const selected=await whole("selection","telefone",1);
check("recorded replacement and keep readable",eq(selected.value,{"0":"replace:0","1":"keep"}));
check("unresolved choice distinguishable",eq((await whole("selection","anschriften",1)).value,{"0":""}));
m=await choose("keep");check("keep decision ready",m.decision_ready===true);
check("inactive merge has no unresolved list choices",(await read()).lists.every(x=>x.unresolved_count===0));
check("inactive merge selection is empty",eq((await whole("selection","telefone")).value,{}));
m=await choose("merge",[keep(0),{field:"anschriften",incoming_index:0,choice:"add"}]);
check("reopened merge has corrected choices",m.decision_ready===true&&eq((await whole("selection","telefone")).value,{"0":"keep","1":"keep"}));
let error="";try{await list("selection","telefone",1,2,selected.revision)}catch(e){error=e.code}
check("old selection content revision rejected",error==="conflict");
error="";try{await list("source","telefone",1,2)}catch(e){error=e.code}
check("later content chunk requires revision",error==="conflict");
error="";try{await lookup(foreign,"list_read").call({token,side:"source",field:"telefone"},signal)}catch(e){error=e.code}
check("foreign session cannot read",error==="not_found");
error="";try{await list("source","telefone",p.total+1,2,p.revision)}catch(e){error=e.code}
check("out-of-range byte offset refused",error==="invalid_offset");
const s=mcpErgebnisSchema("organizer_contact_duplicate_review_list_read");
check("existing strict response schema retained",s.additionalProperties===false&&s.required.includes("revision")&&s.required.includes("data"));
check("live book unchanged",JSON.stringify(DATEN)===initial);return checks;
})()`)(host)
}
const fs=require("node:fs");
const host={TextEncoder,crypto:require("node:crypto").webcrypto,btoa,decodeBase64:s=>[...Buffer.from(s,"base64")],decodeUTF8:b=>new TextDecoder("utf-8",{fatal:true}).decode(Uint8Array.from(b))};
(async()=>{for(const path of process.argv.slice(2)){const results=await runProbe(fs.readFileSync(path,"utf8"),host);console.log(JSON.stringify({path,results},null,2));if(results.some(x=>!x.ok))process.exitCode=1}})().catch(e=>{console.error(e);process.exitCode=1});
