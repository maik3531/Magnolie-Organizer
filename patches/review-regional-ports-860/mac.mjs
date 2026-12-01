// Refs #860: actual generated Mac UI and real bridge adapter, controlled Python-router responses.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { boot, tick } from "../../Magnolie-Organizer-macOS-Beta/tests/ui_harness.mjs";
const root=process.argv[2], fixture=JSON.parse(readFileSync(process.argv[3],"utf8"));
const plain=x=>JSON.parse(JSON.stringify(x));
const school=rows=>rows.filter(r=>r.art==="school-holiday");
const old={id:"old-sn-port",name:"Old unknown SN",von:"2026-10-12",bis:"2026-10-24",art:"school-holiday",country:"DE",region:"DE-SN",regions:["DE-SN"],nationwide:false};
let assertions=0;
const check=(condition,label)=>{assert.ok(condition,label);assertions++;console.log("PASS "+label);};
const init=(app,daten)=>app.w.MacBeta.receive("init",{daten,neu:false,regional:{language:"en",timeZone:"UTC"}});
const open=app=>{app.t.oeffneEinstellungen();app.w.document.querySelector("#einst-tab-ort").click();};
const save=app=>{
  app.t.speichereJetzt();
  const req=app.messages.filter(m=>m.cmd==="speichern").at(-1);assert.ok(req);
  app.w.MacBeta.receive("gespeichert",{id:req.id,ok:true});
  return JSON.parse(req.text);
};
const request=(app,region,payload)=>{
  Object.assign(app.t.daten().einstellungen.ort,{land:"DE",region,ferien:true,alleRegionen:false});
  open(app);app.w.document.querySelector("#ort-jahre").value="2026";
  const count=app.messages.filter(m=>m.cmd==="feiertage").length;
  app.w.document.querySelector("#ort-abrufen").click();
  const reqs=app.messages.filter(m=>m.cmd==="feiertage");
  assert.equal(reqs.length,count+1);const req=reqs.at(-1);
  assert.equal(req.region,region);assert.equal(req.land,"DE");assert.deepEqual(req.jahre,[2026]);
  app.w.MacBeta.receive("feiertageErgebnis",{...payload,...(req.requestId?{requestId:req.requestId}:{})});
};
const a=await boot(root,Date.parse("2026-11-28T12:00:00Z"));
try {
  init(a,{feiertage:[old],einstellungen:{ort:{land:"DE",region:"DE-SN",ferien:true},allgemein:{handbuchHinweisGezeigt:true}},notizen:[{id:"keep",titel:"Keep",text:"Keep"}]});
  const prior=plain(a.t.daten().feiertage.find(r=>r.id===old.id));
  request(a,"DE-SN",fixture.owned);
  check(school(a.t.daten().feiertage).some(r=>r.sourceId==="synthetic-de-sn"),"regional owner import");
  assert.deepEqual(plain(a.t.daten().feiertage.find(r=>r.id===old.id)),prior);check(true,"unknown old row retained");
  request(a,"DE-BY",fixture.sibling);
  const expected=school(fixture.sibling.feiertage)[0];
  check(school(a.t.daten().feiertage).some(r=>r.name===expected.name&&r.regions.length===1&&r.regions[0]==="DE-BY"),"positive legacy sibling import");
  check(save(a).einstellungen.ort.abrufNachweis.offeneJahre.includes(2026),"no full-year authority");
  const p={country:"DE",region:"DE-BY",art:"school-holiday",year:2026,sourceRevision:"",scope:""};
  request(a,"DE-BY",{...fixture.sibling,quellen:[{...p,sourceId:"openholidays",status:"failed"},{...p,sourceId:"",status:"unavailable"}]});
  const saved=save(a);
  assert.deepEqual(saved.einstellungen.ort.abrufNachweis.quellen.filter(r=>r.art==="school-holiday"),[{...p,sourceId:"openholidays",status:"failed"}]);check(true,"negative sibling receipt persisted without forged owner receipt");
  const b=await boot(root,Date.parse("2026-11-28T12:00:00Z"));
  try {
    init(b,saved);open(b);
    assert.deepEqual(plain(b.t.daten().feiertage),plain(a.t.daten().feiertage));check(true,"cold projected DOM reopen preserves rows");
    check(b.w.document.querySelector("#ort-stand").textContent.includes("OpenHolidays"),"negative source status visible on reopen");
    check(b.t.daten().notizen.some(r=>r.id==="keep"),"unrelated note retained");
  } finally {await tick();b.close();}
} finally {await tick();a.close();}
console.log("Regional Mac projected DOM: "+assertions+" checks; not WKWebView or installed Mac.");
