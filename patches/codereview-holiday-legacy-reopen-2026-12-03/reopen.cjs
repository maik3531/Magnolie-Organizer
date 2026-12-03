"use strict";
// Refs #860: existing desktop UI harness, using real Python-host envelopes.
// SaveACK is a controlled bridge acknowledgement; no encrypted native book.
const fs=require("node:fs"),path=require("node:path"),Module=require("node:module"),assert=require("node:assert/strict"),crypto=require("node:crypto");
const [oldRoot,newRoot,oldFile,newFile,output]=process.argv.slice(2);
const old=JSON.parse(fs.readFileSync(oldFile)),fresh=JSON.parse(fs.readFileSync(newFile));
assert.equal(old.commit,"f74dbc58114361eafa738a458ceaeb87fda4c165");
assert.equal(fresh.commit,"7adceb91c9fbcc00683568d484ea3114e820d6e4");
const plain=x=>JSON.parse(JSON.stringify(x));
function harness(root){
  const filename=path.join(root,"magnolie-organizer-windows/tests/holiday-cache.js"),source=fs.readFileSync(filename,"utf8");
  const marker="\nconst cases = [];";
  assert.equal(source.split(marker).length,2);
  const m=new Module(filename,module);m.filename=filename;m.paths=Module._nodeModulePaths(path.dirname(filename));
  m._compile(source.split(marker)[0]+"\nmodule.exports={boot};",filename);
  return m.exports.boot;
}
const oldBoot=harness(oldRoot),newBoot=harness(newRoot);
const day="2026-06-15",parent="GB-SCT",child="GB-SCT-EDINBURGH";
const opts={land:"GB",region:parent,ferien:false,feiertage:true,alleRegionen:false};
const special=b=>b.entries().filter(r=>r.country==="GB"&&r.art==="public-holiday"&&r.von===day);
function projected(b){
 const sheet=b.t.zeitOdsNutzlast(2026,5,"",[15]).sheet;
 return plain(sheet.calendar.holidays.filter(r=>r.date===day));
}
function choose(b,region){
 b.t.oeffneEinstellungen();b.w.document.querySelector("#einst-tab-ort").click();
 const area=b.w.document.querySelector("#ort-region");
 assert.ok([...area.options].some(o=>o.value===region),"actual selectable region");
 area.value=region;area.dispatchEvent(new b.w.Event("change",{bubbles:true}));
 assert.equal(b.t.daten().einstellungen.ort.region,region);
 b.t.schliesseEinstellungen();
}
function request(b,region,envelope){
 const msg=b.start();assert.equal(msg.land,"GB");assert.equal(msg.region,region);
 assert.deepEqual(plain(msg.jahre),[2026]);assert.equal(msg.ferien,false);
 b.reply({...plain(envelope),requestId:msg.requestId});
 b.t.schliesseEinstellungen();
}
const results=[];
for(const web of ["magnolie-organizer/web","magnolie-organizer-windows/app/web"]){
 let book,legacy,offlineBook;
 const oldApp=oldBoot(web,[],opts);
 try{
  request(oldApp,parent,old.cases.parent);
  const rows=special(oldApp);assert.equal(rows.length,1);legacy=rows[0];assert.deepEqual(legacy.regions,[parent]);
  book=oldApp.save();assert.equal(book.feiertage.find(r=>r.id===legacy.id).id,legacy.id);
 }finally{oldApp.close()}
 const before=newBoot(web,[],opts,plain(book));
 try{
  assert.equal(special(before).length,1);assert.equal(projected(before).length,1);
  choose(before,child);
  const offline=projected(before);
  assert.equal(offline.length,0,"known legacy offline gap");
  assert.deepEqual(special(before)[0].regions,[parent]);
  offlineBook=before.save();
 }finally{before.close()}
 const reopened=newBoot(web,[],opts,plain(offlineBook));
 let refreshed;
 try{
  assert.equal(reopened.t.daten().einstellungen.ort.region,child);
  assert.equal(projected(reopened).length,0,"gap survives SaveACK/reopen");
  const unchanged=special(reopened)[0];assert.equal(unchanged.id,legacy.id);
  request(reopened,child,fresh.cases.child);
  assert.equal(projected(reopened).length,1,"current native response restores projection");
  const after=special(reopened);assert.equal(after.length,1,"no duplicate");
  assert.equal(after[0].id,legacy.id,"preserve identity");
  assert.ok(after[0].regions.includes(parent)&&after[0].regions.includes(child));
  refreshed=reopened.save();
 }finally{reopened.close()}
 const final=newBoot(web,[],opts,plain(refreshed));
 try{
  assert.equal(projected(final).length,1);
  assert.equal(special(final)[0].id,legacy.id);
  choose(final,"GB-ENG");assert.equal(projected(final).length,0);
  choose(final,parent);assert.equal(projected(final).length,1);
  for(const field of ["termine","notizen","aufgaben"])assert.deepEqual(refreshed[field],book[field]);
  results.push({web,legacy,final:special(final)[0],oldRows:book.feiertage.length,newRows:refreshed.feiertage.length,offlineGapAfterSaveAck:true,refreshRestored:true,identityPreserved:true,foreignExcluded:true});
 }finally{final.close()}
}
const out={node:process.version,host:{old:old.sha256,new:fresh.sha256},results};
fs.writeFileSync(output,JSON.stringify(out,null,2)+"\n");
console.log(JSON.stringify(out,null,2));
