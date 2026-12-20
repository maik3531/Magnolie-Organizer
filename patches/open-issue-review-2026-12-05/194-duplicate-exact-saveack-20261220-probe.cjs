// Run: node this-file.cjs PATH... (candidate files with both prerequisite patches applied, without this fix).
const fs=require('node:fs');
const path=require('node:path');
const proof=function proof(oldProbeSource){
const prior=new Function("require",oldProbeSource.slice(0,oldProbeSource.lastIndexOf("(async()=>"))+"\nreturn {fixture,sourceHarness};")(()=>({}));
const fix=function fix(src){const changes=[
["      const saved = await mcpSchreiben(job.controller.signal, async () => {\n", "      let expectedSaveText, previousSaveAck;\n      const saved = await mcpSchreiben(job.controller.signal, async () => {\n"],
["        // Consume before commit; a failed/uncertain SaveACK must not permit replay.\n","        // Bind success to the exact post-merge book and a fresh native commit witness.\n        expectedSaveText = JSON.stringify(draft);\n        previousSaveAck = originalKontaktLetzterAck;\n        // Consume before commit; a failed/uncertain SaveACK must not permit replay.\n"],
["      return saved;\n    } finally {\n      signal.removeEventListener(\"abort\", abort);\n      mcpDublettenAuftragEntfernen(job);\n", "      if (!Bruecke.vorhanden || !expectedSaveText || originalKontaktLetzterAck === previousSaveAck ||\n          originalKontaktLetzterAck?.text !== expectedSaveText || letzterSpeicherText !== expectedSaveText ||\n          JSON.stringify(DATEN) !== expectedSaveText)\n        throw new MagnolieMcp.ToolError(\"save_unconfirmed\", \"The duplicate decision was applied but its exact completed native save could not be confirmed; check current data before retrying\");\n      return saved;\n    } finally {\n      signal.removeEventListener(\"abort\", abort);\n      mcpDublettenAuftragEntfernen(job);\n"]
];for(const [a,b] of changes){let i=src.indexOf(a);if(i<0||src.indexOf(a,i+1)>=0)throw Error("fix anchor");src=src.slice(0,i)+b+src.slice(i+a.length);}return src;};
const extract=(src,n)=>{let a=src.indexOf("  function "+n+"(");if(a<0)throw Error("extract "+n);let b=src.indexOf("\n  }",a);return src.slice(a,b+4);};
const meth=(src,n)=>{let a=src.indexOf("    "+n+"(");if(a<0)throw Error("method "+n);let b=src.indexOf("\n    },",a);return src.slice(a,b+6);};
const extra=String.raw`
let letzterSpeicherText=JSON.stringify(DATEN), letzterSpeicherSha256="", laufenderSpeicher=null, wartenderSpeicherText=null,
 speicherTimer=null, speicherAntwortTimer=null, wartendeSpeicherAktionen=[], beendenGewuenscht=false, naechsteSpeicherId=1,
 originalKontaktSpeicher=null, originalKontaktLetzterAck=null, originalKontaktDauerNachweis=null, originalKontaktGeneration=0,
 originalKontaktFreigaben=0, baumSpeicherNachweis=null, ausstehendeAdressbuchBaseline=null, kontaktSyncPruefungStand=null,
 speicherTextV1=false,speicherTextV2=false;
const mutationsAktionen=new Map(), performance={now:()=>currentTime}, uid=()=>"snapshot-"+(++seq), speicherWartezeit=()=>100,
 setzeSpeicherStatus=()=>{}, zettel=()=>{}, kontaktAssistentSpeicherFehler=()=>{}, $=()=>null, document={querySelector:()=>null},
 organizerDatumzeitTeile=()=>({stunde:1,minute:2}), pad2=x=>String(x).padStart(2,"0"), uebersetzt=x=>x,
 zeitAbgleichAutomatisch=()=>{}, personalConnectionStartPruefen=()=>{}, starteOriginalKontaktUpdates=()=>{}, aktualisiereModalEbenen=()=>{},
 originalKontaktUpdatesWiderrufen=()=>{originalKontaktLetzterAck=originalKontaktDauerNachweis=null;},
 merkeSyncFehler=x=>x;
const messages=[];
Bruecke.sende=m=>{messages.push(m);if(m.cmd==="mutations_snapshot")snapshot=m;else if(m.cmd==="speichern")save=m;return true;};
const ack=(changes={})=>App.gespeichert({id:save.id,ok:true,committed:true,repairPending:false,standSha256:"c".repeat(64),...changes});
const snap=(changes={})=>App.mutationsSnapshot({token:snapshot.token,ok:true,...changes});
`;
let fixture=prior.fixture.replace("const Date={now:()=>currentTime}, Bruecke={vorhanden:true},","const RealDate=globalThis.Date; class Date extends RealDate {static now(){return currentTime;}} const Bruecke={vorhanden:true},").replace(' planeSpeichern=()=>calls.push("schedule-save"),','').replace('planeTelefonKontaktGruppen=()=>calls.push("phone"),\n nachDauerhaftemSpeichern=(ok,bad)=>{calls.push("wait-save");save={ok,bad};};','planeTelefonKontaktGruppen=()=>calls.push("phone");');
let a=fixture.indexOf("function mcpMutationsSnapshot("),b=fixture.indexOf("\nDATEN=",a);if(a<0||b<0)throw Error("fixture");fixture=fixture.slice(0,a)+fixture.slice(b);
const modes=String.raw`
const tests={
 async normal(){const r=decide(await begin());let settled=false;const p=apply(r).then(v=>{settled=true;return v;});p.catch(()=>{});await tick();check(snapshot&&!save&&!settled&&DATEN.kontakte.length===3,"before checkpoint");snap({token:"foreign"});await tick();check(!save&&DATEN.kontakte.length===3,"foreign snapshot");snap();await tick();check(save&&!settled&&DATEN.kontakte.length===2,"before ack");ack({id:save.id+1});await tick();check(!settled,"foreign save");ack();check((await p).persisted===true,"success");check(await err(()=>apply(r),"not_found"),"no replay");check(!timers.size&&!mutationsAktionen.size,"cleanup");},
 async repair(){const r=decide(await begin());const p=err(()=>apply(r),"save_unconfirmed");await tick();snap();await tick();ack({repairPending:true});check(await p,"repairPending must not be reported as confirmed");check(DATEN.kontakte.length===2&&await err(()=>apply(r),"not_found"),"do not replay");},
 async missingCommit(){const r=decide(await begin());const p=err(()=>apply(r),"save_unconfirmed");await tick();snap();await tick();ack({committed:undefined});check(await p,"missing commit proof");},
 async falseCommit(){const r=decide(await begin());const p=err(()=>apply(r),"save_unconfirmed");await tick();snap();await tick();ack({committed:false});check(await p,"false commit proof");},
 async malformedHash(){const r=decide(await begin());const p=err(()=>apply(r),"save_unconfirmed");await tick();snap();await tick();ack({standSha256:"not-a-hash"});check(await p,"malformed hash");},
 async badSave(){const r=decide(await begin());const p=err(()=>apply(r),"save_failed");await tick();snap();await tick();ack({ok:false,committed:false});check(await p,"negative ack");check(await err(()=>apply(r),"not_found"),"no replay");},
 async badSnapshot(){const r=decide(await begin());const p=err(()=>apply(r),"snapshot_failed");await tick();snap({ok:false});check(await p,"negative snapshot");check(!save&&DATEN.kontakte.length===3,"no mutation");},
 async cancellation(){const r=decide(await begin());const c=controller();const p=err(()=>apply(r,c.signal),"cancelled");await tick();c.abort();check(await p,"cancel");snap();await tick();check(!save&&DATEN.kontakte.length===3&&!mutationsAktionen.size,"late ACK ignored");},
 async changedAfterMutation(){const r=decide(await begin());const p=err(()=>apply(r),"save_unconfirmed");await tick();snap();await tick();const first=save.id;DATEN.notizen.push({id:"next"});speichereJetzt();ack();await tick();check(save.id!==first,"queued edit sent");ack();check(await p,"latest ack differs from exact decision");check(await err(()=>apply(r),"not_found"),"no replay");},
 async dirtyBeforeSnapshot(){letzterSpeicherText=null;const r=decide(await begin());const p=apply(r);p.catch(()=>{});await tick();check(save&&!snapshot&&DATEN.kontakte.length===3,"old book first");const first=save.id;ack();await tick();check(snapshot&&DATEN.kontakte.length===3,"after original save");snap();await tick();check(save.id!==first,"fresh postmerge save");ack();check((await p).persisted,"success");}
};
`;
const run=async(src)=>{const actual=prior.sourceHarness(src)+"\n"+["planeSpeichern","nachDauerhaftemSpeichern","speichereJetzt","pumpeSpeichern","speicherFehlgeschlagen","beendeSpeicherAktionen","mitMutationsSnapshot","mcpMutationsSnapshot"].map(n=>extract(src,n)).join("\n")+"\nconst App={"+meth(src,"gespeichert")+","+meth(src,"mutationsSnapshot")+"};";
const make=(suffix)=>new Function(fixture+"\n"+extra+"\n"+actual+"\n"+modes+"\n"+suffix);
const out={};for(const n of make("return Object.keys(tests);")()){try{await make("return tests["+JSON.stringify(n)+"]();")();out[n]="PASS";}catch(e){out[n]=String(e);}}return out;};return {fix,run};
};
(async()=>{const {run,fix}=proof(fs.readFileSync(path.join(__dirname,'194-duplicate-owner-job-20261220-probe.cjs'),'utf8'));for(const file of process.argv.slice(2)){const src=fs.readFileSync(file,'utf8');new Function(src);const patched=fix(src);new Function(patched);const before=await run(src),after=await run(patched);console.log(JSON.stringify({file,before,after},null,2));const expected=['changedAfterMutation','falseCommit','malformedHash','missingCommit','repair'];if(JSON.stringify(Object.keys(before).filter(k=>before[k]!=='PASS').sort())!==JSON.stringify(expected)||Object.values(after).some(v=>v!=='PASS'))throw Error('unexpected regression matrix: '+file);}})().catch(e=>{console.error(e);process.exitCode=1;});
