import assert from "node:assert/strict";
import { boot, tick } from "./ui_harness.mjs";

const mode = process.argv[3];
assert.ok(["before","after","final"].includes(mode));
const patched = mode !== "before";
const final = mode === "final";
const b = await boot(process.argv[2], Date.parse("2026-07-01T10:00:00Z"));
const {w,t,messages} = b;
const get = id => {const e=w.document.getElementById(id);assert.ok(e,id);return e;};
const writes = () => messages.filter(m=>m.cmd==="regional_einstellungen");
const lastSave = () => messages.filter(m=>m.cmd==="speichern").at(-1);
const ack = async (save,ok=true) => {
  assert.ok(save);
  w.MacBeta.receive("gespeichert",{id:save.id,ok,fehler:ok?"":"Synthetic save failure"});
  await tick();
};
try {
  w.MacBeta.receive("init",{neu:false,regional:{language:"en",timeZone:"Europe/Berlin"},daten:{
    termine:[
      {id:"local",titel:"Local",datum:"2026-07-01",zeit:"09:00",endDatum:"2026-07-01",endZeit:"10:00",icsRoundtrip:[]},
      {id:"utc",titel:"UTC",datum:"2026-07-01",zeit:"07:00",endDatum:"2026-07-01",endZeit:"08:00",icsRoundtrip:["DTSTART:20260701T070000Z","DTEND:20260701T080000Z"]}
    ],
    aufgaben:[{id:"due",titel:"Due",faellig:"2026-07-01",faelligZeit:"12:00",icsRoundtrip:[]}],
    kontakte:[],notizen:[{id:"note",titel:"Note",text:"Before"}],
    einstellungen:{allgemein:{handbuchHinweisGezeigt:true},regional:{timeZone:"Europe/Berlin",language:"en"}}
  }});
  await tick();
  // Fixture's saved zone is explicit; don't depend on the CI machine's timezone.
  assert.equal(t.daten().einstellungen.regional.timeZone,"Europe/Berlin");
  const utc=JSON.stringify(t.daten().termine.find(x=>x.id==="utc"));
  const open=()=>{get("knopf-einstellungen").click();get("einst-tab-regional").click();};
  open();
  get("regional-zeitzone").value="Asia/Tokyo";
  assert.equal(get("regional-zeitzone").value,"Asia/Tokyo");
  t.daten().notizen[0].text="Dirty note before region";
  const first=lastSave()?.id;
  get("regional-speichern").click();await tick();
  const save=lastSave();
  assert.ok(save && save.id!==first,"real save message");
  assert.equal(writes().length,0,"no regional write before durable ACK");
  const saved=JSON.parse(save.text);
  const local=saved.termine.find(x=>x.id==="local");
  const due=saved.aufgaben.find(x=>x.id==="due");
  assert.ok(local && due,"fixture entries survive actual normalizer");
  assert.equal((local.icsRoundtrip||[]).includes("DTSTART;TZID=Europe/Berlin:20260701T090000"),patched,"local start anchor");
  assert.equal((local.icsRoundtrip||[]).includes("DTEND;TZID=Europe/Berlin:20260701T100000"),patched,"local end anchor");
  assert.equal((due.icsRoundtrip||[]).includes("DUE;TZID=Europe/Berlin:20260701T120000"),patched,"due anchor");
  assert.equal(JSON.stringify(saved.termine.find(x=>x.id==="utc")),utc,"explicit UTC entry unchanged");
  assert.equal(saved.einstellungen.regional.timeZone,"Europe/Berlin","old zone remains in durable snapshot");
  await ack(save);
  assert.equal(writes().length,1,"exactly one native command after ACK");
  assert.equal(writes()[0].regional.timeZone,"Asia/Tokyo");
  console.log(mode+": local event + due task durable anchors, explicit UTC, ACK ordering: expected behavior confirmed");
  if(patched) {
    // Diagnostic only: a regenerated form must not silently bypass an outstanding native ACK.
    // Reopen explicitly if the original modal was not restored by the canonical helper.
    if(get("einstellungen-schleier").classList.contains("verborgen"))open();
    get("einst-tab-regional").click();
    get("regional-zeitzone").value="UTC";
    get("regional-speichern").click();await tick();
    const second=lastSave();
    if(second && second.id!==save.id)await ack(second);
    console.log("pre-regional-ACK second-click diagnostic: "+JSON.stringify(writes().map(m=>m.regional.timeZone)));
    assert.deepEqual(writes().map(m=>m.regional.timeZone),final?["Asia/Tokyo"]:["Asia/Tokyo","UTC"],
      "pre-ACK second click: historical candidate reproduces duplicate; cumulative candidate fences it");
    if(final) {
      assert.equal(get("regional-speichern").disabled,true,"rebuilt form still fenced");
      w.MacBeta.receive("regionalErgebnis",{ok:true,regional:writes()[0].regional});await tick();
      assert.equal(t.daten().einstellungen.regional.timeZone,"Asia/Tokyo","actual native success delivered");
      get("einst-tab-regional").click();
      assert.equal(get("regional-speichern").disabled,false,"success releases current form");
      get("regional-zeitzone").value="UTC";
      t.daten().notizen[0].text="Retry with different zone";
      const saveBefore=lastSave()?.id;
      get("regional-speichern").click();await tick();
      const retry=lastSave();assert.ok(retry && retry.id!==saveBefore);
      assert.equal(writes().length,1,"retry awaits save");
      await ack(retry);
      assert.equal(writes().length,2,"new operation admitted after previous ACK");
      w.MacBeta.receive("regionalErgebnis",{ok:false,fehler:"Synthetic native failure"});await tick();
      get("einst-tab-regional").click();
      assert.equal(t.daten().einstellungen.regional.timeZone,"Asia/Tokyo","native failure retains prior zone");
      assert.equal(get("regional-speichern").disabled,false,"native failure releases rebuilt form");
      get("regional-zeitzone").value="UTC";
      t.daten().notizen[0].text="Fail save before region";
      const oldSave=lastSave()?.id;
      get("regional-speichern").click();await tick();
      const rejected=lastSave();assert.ok(rejected && rejected.id!==oldSave);
      await ack(rejected,false);
      assert.equal(writes().length,2,"failed durable save cannot dispatch");
      get("einst-tab-regional").click();
      assert.equal(get("regional-speichern").disabled,false,"failed save releases current form");
      console.log("cumulative: pending form fence, positive ACK, negative native ACK, durable save failure passed");
    }
  }
} finally {b.close();}
