// Node.js, run from a checkout at 0e0aff66abad3d01a29f3376e2704c0f3e85b9ab. No real account access.
const fs=require("node:fs");
async function probe(src,platform){
  const names=["starteImport","guiImportSenden","guiImportQuittung","guiImportAktuell","guiImportWeiter","guiImportSpeichern"];
  const code=names.map(n=>{const re=new RegExp("^  (?:async )?function "+n+"\\([^\\n]*\\) \\{\\n[\\s\\S]*?^  \\}","m");const m=src.match(re);if(!m)throw Error("missing "+n);return m[0]}).join("\n");
  const factory=new Function(code+`
    const DATEN={syncEpoch:"fixture-epoch"}; let updateGeneration=1, initialisiert=true, antwortErhalten=true, gesperrt=false, setupImportBesitzer=null, setupImportLaeuft=false, mcpRestoreAktiv=null, guiImport=null, laufenderSpeicher=null, wartenderSpeicherText=null, naechsteSpeicherId=7;
    const calls=[], Bruecke={vorhanden:true,sende:p=>(calls.push(["send",JSON.parse(JSON.stringify(p))]),sendOK)}; let sendOK=true, allowJob=true, snapshot=null, hash="a".repeat(64), saveRegisters=true;
    const _=s=>s, zettel=s=>calls.push(["notice",s]);
    function guiImportNeu(quelle,bereich,setup){calls.push(["new",quelle,bereich]);return allowJob?(guiImport={id:"fixture-job",quelle,bereich,setup,generation:updateGeneration,epoch:DATEN.syncEpoch,phase:"snapshot"}):null}
    function guiImportSnapshot(job,aktion,fehler){calls.push(["snapshot"]);snapshot=aktion}
    function guiImportFrist(job){calls.push(["deadline"])}
    function guiImportVerwerfen(job){calls.push(["discard"]);if(guiImport===job)guiImport=null}
    function guiImportSpeicherFehler(job){calls.push(["save-fail"])}
    function mitMutationsSnapshot(reason,action){calls.push(["file-snapshot",reason]);action()}
    async function kontaktFotoHash(){return hash}
    function sichereNotizSnapshot(){calls.push(["notes-snapshot"])}
    function speichereJetzt(){calls.push(["save"]);if(saveRegisters)guiImport.beleg.auftrag={id:7}}
    function configure(o){if("sendOK" in o)sendOK=o.sendOK;if("allowJob" in o)allowJob=o.allowJob;if("online" in o)Bruecke.vorhanden=o.online;if("generation" in o)updateGeneration=o.generation;if("epoch" in o)DATEN.syncEpoch=o.epoch;if("busy" in o)laufenderSpeicher=o.busy;if("saveRegisters" in o)saveRegisters=o.saveRegisters;if("restore" in o)mcpRestoreAktiv=o.restore}
    function ackFixture(){const job=guiImportNeu("thunderbird","alle",null);job.beleg={id:7,text:"fixture",fertig:()=>calls.push(["finish"])};return {job,auftrag:{id:7,text:"fixture"},antwort:{id:7,ok:true,committed:true,repairPending:false,standSha256:hash}}}
    return {start:starteImport,calls,configure,runSnapshot:()=>snapshot?.(),job:()=>guiImport,ackFixture,ack:guiImportQuittung,save:guiImportSpeichern};`);
  const outcomes=[];
  const test=async(name,fn)=>{try{if(!await fn(factory()))throw Error("assertion");outcomes.push({name,pass:true})}catch(e){outcomes.push({name,pass:false,error:String(e)})}};
  const tb=x=>platform==="Windows"?x.start("thunderbird"):x.start("lokal",false,"thunderbird");
  const sent=x=>x.calls.filter(c=>c[0]==="send");
  await test("Thunderbird: snapshot before local dispatch",x=>{tb(x);if(sent(x).length!==0||x.job().quelle!=="thunderbird")return false;x.runSnapshot();const p=sent(x)[0]?.[1];return sent(x).length===1&&p.cmd==="import_lokal"&&p.guiImportId==="fixture-job"&&(platform==="Windows"?p.bereich==="thunderbird":p.quelle==="thunderbird")});
  await test("no duplicate dispatch",x=>{tb(x);x.runSnapshot();x.runSnapshot();return sent(x).length===1});
  await test("no bridge",x=>{x.configure({online:false});tb(x);return sent(x).length===0&&x.calls.some(c=>c[0]==="notice")});
  await test("no job granted",x=>{x.configure({allowJob:false});tb(x);x.runSnapshot();return sent(x).length===0});
  await test("send fails: job discarded",x=>{x.configure({sendOK:false});tb(x);x.runSnapshot();return x.job()===null&&x.calls.some(c=>c[0]==="discard")});
  await test("VCF remains separate file import",x=>{x.start("vcf");return x.calls.some(c=>c[0]==="file-snapshot")&&sent(x)[0]?.[1].cmd==="import"});
  await test("save registers proof",x=>{const {job}=x.ackFixture();x.save(job,()=>{});return job.phase==="save"&&job.beleg.id===7&&!!job.beleg.auftrag&&x.calls.some(c=>c[0]==="save")});
  await test("busy save rejected",x=>{const {job}=x.ackFixture();x.configure({busy:{}});x.save(job,()=>{});return x.calls.some(c=>c[0]==="save-fail")&&!x.calls.some(c=>c[0]==="save")});
  await test("missing save registration rejected",x=>{const {job}=x.ackFixture();x.configure({saveRegisters:false});x.save(job,()=>{});return x.calls.some(c=>c[0]==="save-fail")});
  const changes=[
    ["exact ACK",()=>{},true],["wrong response ID",f=>f.antwort.id=8,false],["wrong request ID",f=>f.auftrag.id=8,false],["different text",f=>f.auftrag.text="other",false],["partial text",f=>f.auftrag.textTeile={offset:1},false],["complete text",f=>f.auftrag.textTeile={offset:7},true],["not committed",f=>f.antwort.committed=false,false],["repair pending",f=>f.antwort.repairPending=true,false],["missing repair flag",f=>delete f.antwort.repairPending,false],["wrong hash",f=>f.antwort.standSha256="b".repeat(64),false],["reload needed",f=>f.antwort.reloadRequired=true,false],["aborted",f=>f.antwort.abgebrochen=true,false]
  ];
  for(const [name,change,ok] of changes)await test(name,async x=>{const f=x.ackFixture();change(f);await x.ack(f.job,f.auftrag,f.antwort);return x.calls.some(c=>c[0]==="finish")===ok&&x.calls.some(c=>c[0]==="save-fail")===!ok&&f.job.beleg===null});
  await test("generation change prevents finish",async x=>{const f=x.ackFixture();x.configure({generation:2});await x.ack(f.job,f.auftrag,f.antwort);return !x.calls.some(c=>c[0]==="finish")});
  await test("epoch change prevents finish",async x=>{const f=x.ackFixture();x.configure({epoch:"other"});await x.ack(f.job,f.auftrag,f.antwort);return !x.calls.some(c=>c[0]==="finish")});
  await test("restore delays finish",async x=>{const f=x.ackFixture(),restore={};x.configure({restore});await x.ack(f.job,f.auftrag,f.antwort);if(x.calls.some(c=>c[0]==="finish")||typeof restore.guiImportWeiter!=="function")return false;x.configure({restore:null});restore.guiImportWeiter();return x.calls.some(c=>c[0]==="finish")});
  return outcomes;
}
(async()=>{for(const [platform,path] of [["Windows","magnolie-organizer-windows/app/web/anwendung.js"],["Linux","magnolie-organizer/web/anwendung.js"]]){const outcomes=await probe(fs.readFileSync(path,"utf8"),platform);console.log(JSON.stringify({platform,outcomes},null,2));if(outcomes.some(x=>!x.pass))process.exitCode=1;}})().catch(e=>{console.error(e);process.exitCode=1});
