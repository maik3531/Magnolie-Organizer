"use strict";
// #860: actual complete desktop DOM + normal application save and new instance.
// Source mutations affect only lookup within the test copy, not product files.
const fs=require("node:fs"), path=require("node:path"), Module=require("node:module"), assert=require("node:assert/strict"), {createHash}=require("node:crypto");
const root=process.cwd();
const file=path.join(root,"magnolie-organizer-windows/tests/holiday-cache.js");
const original=fs.readFileSync(file,"utf8"), boundary="const cases = [];";
assert.equal(original.split(boundary).length,2);
function replaceOnce(s,a,b) { assert.equal(s.split(a).length,2,"Unique harness/source boundary: "+a); return s.replace(a,b); }
let harness=original.split(boundary)[0];
harness=replaceOnce(harness,"function boot(web, entries, options = {}, saved)","function boot(web, entries, options = {}, saved, transform = s => s)");
harness=replaceOnce(harness,'w.eval(read(`${web}/anwendung.js`));','w.eval(transform(read(`${web}/anwendung.js`)));');
const mod=new Module(file,module); mod.filename=file; mod.paths=Module._nodeModulePaths(path.dirname(file)); mod._compile(harness+"\nmodule.exports={boot,entry};",file);
const {boot,entry}=mod.exports;
const routing=JSON.parse(fs.readFileSync("contracts/holiday-source-routing.json","utf8"));
const plain=x=>JSON.parse(JSON.stringify(x));
const receipt=(country,region,sourceId,source,year)=>({country,region,art:"school-holiday",year,sourceId,sourceRevision:source.revision,scope:source.scope,status:"verified"});
const open=b=>{b.t.oeffneEinstellungen();b.w.document.querySelector("#einst-tab-ort").click();};
const status=b=>b.w.document.querySelector("#ort-stand").textContent;
const proof=b=>plain(b.t.daten().einstellungen.ort.abrufNachweis);

const results=[];
function select(b,region) {
 open(b);
 const picker=b.w.document.querySelector("#ort-region");
 assert.ok([...picker.options].some(o=>o.value===region),"actual region option exists");
 picker.value=region; picker.dispatchEvent(new b.w.Event("change",{bubbles:true}));
 assert.equal(b.t.daten().einstellungen.ort.region,region);
}
function unavailable(b,year) { return status(b).includes("Unavailable ("+year+")"); }
function run(web,sourceId,mode) {
 const source=routing.sources[sourceId],country=source.country,[a,z]=source.regions;
 const first=receipt(country,a,sourceId,source,2026);
 const second=receipt(country,mode==="region"?z:a,sourceId,source,2026);
 const b=boot(web,[],{land:country,region:a,ferien:true});
 let saved, observed;
 try {
  b.start(2); b.reply({jahre:[2026,2027],feiertage:[],quellen:[{...first,status:"failed"},{...first,year:2027,status:"failed"}],abrufbereiche:[]});
  assert.equal(proof(b).quellen.length,2);
  assert.ok(unavailable(b,2026)&&unavailable(b,2027),"first source failure must be visible");
  if(mode==="region")select(b,z);
  if(mode==="retry"){
    b.start(2); b.reply({jahre:[2026,2027],feiertage:[],quellen:[second,{...second,year:2027}],abrufbereiche:[]});
  }else{
    b.start(); b.reply({jahre:[2026],feiertage:[],quellen:[second],abrufbereiche:[]});
  }
  assert.equal(proof(b).region,second.region);
  assert.equal(proof(b).quellen.length,mode==="retry"?2:1);
  if(mode==="region")select(b,a);
  observed={warning2026:unavailable(b,2026),warning2027:unavailable(b,2027),latest:proof(b)};
  saved=b.save(); assert.equal(saved.feiertage.length,0);
 }finally{b.close();}
 const reopened=boot(web,[],{},saved);
 try {
  open(reopened);
  assert.equal(reopened.t.daten().einstellungen.ort.region,a);
  const reopenedWarning2027=unavailable(reopened,2027);
  const reopenedWarning2026=unavailable(reopened,2026);
  assert.equal(reopenedWarning2027,observed.warning2027,"save/reopen must not silently change observed warning");
  assert.equal(reopenedWarning2026,observed.warning2026);
  assert.deepEqual(proof(reopened),observed.latest);
  const expectationMet=mode==="retry"?!reopenedWarning2026&&!reopenedWarning2027:
    mode==="region"?reopenedWarning2026&&reopenedWarning2027:!reopenedWarning2026&&reopenedWarning2027;
  return {web,sourceId,mode,regionA:a,regionB:second.region,observed,reopenedWarning2026,reopenedWarning2027,expectationMet};
 }finally{reopened.close();}
}
for(const web of ["magnolie-organizer/web","magnolie-organizer-windows/app/web"]) for(const sourceId of ["pl-men-general","cz-msmt-general"]) for(const mode of ["retry","region","narrow-year"]){
 try{const item=run(web,sourceId,mode);results.push(item);console.log(item.expectationMet?"PASS":"GAP",web,sourceId,mode,JSON.stringify({warning2026:item.reopenedWarning2026,warning2027:item.reopenedWarning2027,latest:item.observed.latest}));}
 catch(e){results.push({web,sourceId,mode,error:e.stack});console.log("HARNESS ERROR",web,sourceId,mode,e.stack);}
 if(global.gc)global.gc();
}

function extra(web,sourceId,mode) {
 const source=routing.sources[sourceId],country=source.country,[a,z]=source.regions;
 const first=receipt(country,a,sourceId,source,2026);
 const b=boot(web,[],{land:country,region:a,ferien:true});
 let saved;
 try{
  b.start(2);b.reply({jahre:[2026,2027],feiertage:[],quellen:[{...first,status:"failed"},{...first,year:2027,status:"failed"}],abrufbereiche:[]});
  assert.ok(unavailable(b,2026)&&unavailable(b,2027));
  if(mode==="optout"){
   const toggle=value=>{open(b);const input=b.w.document.querySelector("#ort-ferien");input.checked=value;input.dispatchEvent(new b.w.Event("change",{bubbles:true}));};
   toggle(false);assert.equal(b.t.daten().einstellungen.ort.ferien,false);
   b.start();b.reply({jahre:[2026],feiertage:[],quellen:[],abrufbereiche:[]});
   assert.ok(!unavailable(b,2026)&&!unavailable(b,2027));
   toggle(true);assert.ok(unavailable(b,2026)&&unavailable(b,2027),"public-only retrieval cannot erase school evidence");
  }
  saved=b.save();
 }finally{b.close();}
 if(mode==="legacy")delete saved.einstellungen.ort.abrufVerlauf;
 if(mode==="retired"){
  const old=plain(saved.einstellungen.ort.abrufNachweis);
  const reopened=boot(web,[],{},saved,s=>replaceOnce(s,"  function kalenderQuellenHinweis(land) {","  LAENDER.find(item => item.code === "+JSON.stringify(country)+").regionen = LAENDER.find(item => item.code === "+JSON.stringify(country)+").regionen.filter(item => item[0] !== "+JSON.stringify(a)+");\n  function kalenderQuellenHinweis(land) {"));
  try{
   open(reopened);
   assert.ok(![...reopened.w.document.querySelector("#ort-region").options].some(o=>o.value===a),"retired region not offered");
   assert.deepEqual(proof(reopened),old,"retired exact-region receipt survives");
   assert.ok(reopened.t.daten().einstellungen.ort.abrufVerlauf.some(x=>x.region===a&&x.jahre.includes(2027)));
   assert.ok(reopened.save().einstellungen.ort.abrufVerlauf.some(x=>x.region===a));
  }finally{reopened.close();}
  return;
 }
 const reopened=boot(web,[],{},saved);
 try{
  open(reopened);
  assert.ok(unavailable(reopened,2026)&&unavailable(reopened,2027));
  if(mode==="legacy"){
   reopened.start();reopened.reply({jahre:[2026],feiertage:[],quellen:[first],abrufbereiche:[]});
   assert.ok(!unavailable(reopened,2026)&&unavailable(reopened,2027),"legacy last request migrates by year");
  }
  const history=plain(reopened.t.daten().einstellungen.ort.abrufVerlauf);
  assert.equal(new Set(history.map(x=>JSON.stringify([x.land,x.region,x.alleRegionen,x.ferien,x.jahre[0]]))).size,history.length);
  assert.deepEqual(reopened.save().einstellungen.ort.abrufVerlauf,history);
 }finally{reopened.close();}
}
for(const web of ["magnolie-organizer/web","magnolie-organizer-windows/app/web"]) for(const sourceId of ["pl-men-general","cz-msmt-general"]) for(const mode of ["optout","legacy","retired"]){
 try{extra(web,sourceId,mode);results.push({web,sourceId,mode,expectationMet:true});console.log("PASS",web,sourceId,mode);}
 catch(e){results.push({web,sourceId,mode,error:e.stack});console.log("HARNESS ERROR",web,sourceId,mode,e.stack);}
 if(global.gc)global.gc();
}

const report={sources:Object.fromEntries(["contracts/holiday-source-routing.json","magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"].map(p=>[p,createHash("sha256").update(fs.readFileSync(p)).digest("hex")])),results,passed:results.filter(x=>x.expectationMet).length,gaps:results.filter(x=>x.expectationMet===false).length,errors:results.filter(x=>x.error).length,total:results.length};
fs.writeFileSync(process.env.REPORT,JSON.stringify(report,null,2)+"\n");
console.log(JSON.stringify({passed:report.passed,gaps:report.gaps,errors:report.errors,total:report.total,sources:report.sources}));
if(report.errors||report.gaps)process.exitCode=1;
