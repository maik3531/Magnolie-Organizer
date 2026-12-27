"use strict";
// Exercise unmodified application code through App.init and real importErgebnis.
// No native services, no nonzero timer (in particular, no scheduled startup sync).
const {boot,roots}=require("./desktop-state-regressions.js");
const assert=require("node:assert/strict");
const {createHash}=require("node:crypto");
const tick=()=>new Promise(resolve=>setImmediate(resolve));
const oldEpoch="24000000-0000-4000-8000-000000000001";
const newEpoch="24000000-0000-4000-8000-000000000002";
const staged=n=>({payload:{notizen:[{titel:`stage-${n}`,text:`synthetic import ${n}`}] }});
const cases=[
  ["replace-first","staged",0,"restore",[]],
  ["replace-next","staged",1,"restore",[]],
  ["replace-sync","sync",0,"restore",[]],
  ["retry-first","staged",0,"restore",["stage-1","stage-2","sync"]],
  ["retry-next","staged",1,"restore",["stage-2","sync"]],
  ["retry-sync","sync",0,"restore",["sync"]],
  ["locked","staged",0,"lock",[]],
  ["reopened","staged",1,"reopen",[]],
  ["epoch-between","staged",1,"epoch",[]],
  ["ordered","staged",0,"none",["stage-1","stage-2","sync"]],
  ["legacy","legacy",0,"none",["import_lokal"]],
  ["sync","sync",0,"none",["sync"]],
  ["skip","skip",0,"none",[]],
  ["before","staged",0,"copy",[]],
  ["between","staged",1,"copy",[]],
  ["after","staged",2,"copy",[]],
  ["epoch","staged",0,"epoch",[]],
  ["legacy-copy","legacy",0,"copy",[]],
  ["sync-copy","sync",0,"copy",[]],
  ["sync-epoch","sync",0,"epoch",[]],
];
async function exercise(web,[name,kind,advance,change,wanted],alias) {
  const b=await boot(web,{},false);
  try {
    let cursor=0;
    const {App}=b.w;
    const done=new Set(),init=daten=>({daten,neu:false,regional:{language:"en",timeZone:"UTC"}});
    const state=()=>b.t.daten();
    const notes=()=>Array.from(state().notizen,n=>n.titel).filter(n=>n.startsWith("stage-")).sort();
    const selection=kind==="legacy"?{oneTimeImports:["thunderbird"]}:
      {calendarUids:["calendar-fixture"],...(kind==="sync"?{}:{stagedImports:[staged(1),staged(2)]}),setupSkipped:kind==="skip"};
    App.init({...init({syncEpoch:oldEpoch,einstellungen:{allgemein:{handbuchHinweisGezeigt:true}}}),[alias]:selection});
    const events=[];
    async function settle(){
      await tick();
      while(cursor<b.messages.length){
        assert.ok(cursor<125);
        const m=b.messages[cursor++];
        if(m.cmd==="speichern"){
          assert.equal(typeof m.text,"string");
          const sha256=createHash("sha256").update(m.text).digest("hex");
          App.gespeichert({id:m.id,ok:true,committed:true,repairPending:false,standSha256:sha256});
        }else if(m.cmd==="mutations_snapshot"){
          assert.equal(m.reason,"pre-contact-import");
          App.mutationsSnapshot({ok:true,token:m.token});
        }else if(["sync","import","import_lokal"].includes(m.cmd)){
          events.push(m.cmd);
        }
        await tick();
      }
    }
    async function turn(){
      const before=notes();
      for(const timer of b.timers.slice()){
        if(timer.delay!==0||timer.cancelled||done.has(timer))continue;
        done.add(timer);
        timer.fn();
      }
      for(const n of notes())if(!before.includes(n))events.push(n);
      await settle();
    }
    await settle();
    assert.deepEqual(events,[]);
    for(let i=0;i<advance;i++)await turn();
    assert.deepEqual(events,["stage-1","stage-2"].slice(0,advance));
    events.length=0;
    if(change==="restore"){
      const owner=state(),before=JSON.stringify(owner);
      App.sicherungAusgewaehlt({ok:true,pfad:"synthetic.json",geprueft:true});
      b.w.document.querySelector("#sicherung-bestaetigen").click();
      await settle();
      const packets=b.messages.filter(m=>m.cmd==="sicherung_wiederherstellen");
      assert.equal(packets.length,1);
      const {requestId}=packets[0];
      assert.match(requestId,/^gui-restore:/);
      const fail={requestId,ok:false,committed:false,fehler:"Synthetic failure"};
      App.sicherungWiederhergestellt({...fail,requestId:"unrelated"});
      App.sicherungWiederhergestellt({...fail,outcomeUnknown:true});
      await turn();
      if(events.length){
        console.log("EARLY",alias,name,JSON.stringify(events));
        return false;
      }
      assert.equal(JSON.stringify(state()),before);
      const replace=name.includes("replace");
      const reply=replace?{requestId,ok:true,committed:true,daten:JSON.parse(before)}:fail;
      App.sicherungWiederhergestellt(reply);
      App.sicherungWiederhergestellt(reply);
      if(replace)assert.notEqual(state(),owner);
      else assert.equal(state(),owner);
      await settle();
    }
    const owner=state();
    if(change==="lock"||change==="reopen"){
      const copy=JSON.parse(JSON.stringify(owner));
      App.init({gesperrt:true});
      await turn();
      assert.deepEqual(events,[]);
      if(change==="reopen")App.init(init(copy));
    }else if(change==="copy"){
      const copy=JSON.parse(JSON.stringify(owner));
      App.init(init(copy));
      assert.notEqual(state(),owner);
      assert.equal(state().syncEpoch,owner.syncEpoch);
    }else if(change==="epoch"){
      assert.notEqual(state().syncEpoch,newEpoch);
      state().syncEpoch=newEpoch;
    }
    await settle();
    assert.deepEqual(events,[]);
    for(let i=0;i<5;i++)await turn();
    console.log("CASE",alias,name,JSON.stringify(events));
    return JSON.stringify(events)===JSON.stringify(wanted);
  }finally{b.close();}
}
(async()=>{
  assert.ok(roots.length);
  for(const web of roots){
    const alias=require("node:path").basename(require("node:path").dirname(web))==="app"?"setupSelections":"setupAuswahl";
    const failed=[];
    for(const test of cases)if(!await exercise(web,test,alias))failed.push(test[0]);
    console.log("OBSERVED",alias,JSON.stringify(failed));
    assert.deepEqual(failed,[]);
  }
  console.log("PASS setup queue",roots.length,cases.length);
})().catch(err=>{console.error(err);process.exitCode=1;});
