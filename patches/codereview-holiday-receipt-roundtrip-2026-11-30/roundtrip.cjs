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
const cases=[];
for(const sourceId of ["pl-men-general","cz-msmt-general"]){
 const source=routing.sources[sourceId], country=source.country, region=source.regions[0];
 const rows=source.calendar.entries.filter(x=>x.regions.includes(region)&&x.von>="2027-01-01"&&x.bis<="2027-12-31").map(x=>entry("fixture-"+x.sourceRecordId,{...x,region,regions:[region],nationwide:false,sourceId,sourceRevision:source.revision,sourceScope:source.scope}));
 assert.ok(rows.length>=2,sourceId+" needs two actual published intervals");
 const receipts=[2026,2027].map(year=>receipt(country,region,sourceId,source,year));
 const mutation=(kind)=>s=>{
  if(kind==="current")return s;
  const clause=kind==="removed"?"return null;":kind==="revoked"?"return {...holidaySourceRouting.sources[sourceId],status:'blocked'};":kind==="scope"?"return {...holidaySourceRouting.sources[sourceId],scope:'changed-scope'};":"return {...holidaySourceRouting.sources[sourceId],revision:'0'.repeat(64)};";
  return replaceOnce(s,"function kalenderQuelle(sourceId) {","function kalenderQuelle(sourceId) {\n    if (sourceId === "+JSON.stringify(sourceId)+") { "+clause+" }");
 };
 for(const kind of ["current","removed","revoked","scope","revision"]) for(const withRow of [false,true]) cases.push({
  name:sourceId+"/"+kind+"/"+(withRow?"row":"receipt-only"),
  kind,run(web){
   const b=boot(web,[],{land:country,region,ferien:true});
   let saved,expected,expectedProof;
   try{
    b.start(2); b.reply({jahre:[2026,2027],feiertage:withRow?[rows[0]]:[],quellen:receipts,abrufbereiche:[]});
    expected=b.entries(); assert.equal(expected.length,withRow?1:0,"initial import control");
    expectedProof=proof(b); assert.equal(expectedProof.quellen.length,2,"real import records both receipts");
    saved=b.save(); assert.deepEqual(saved.einstellungen.ort.abrufNachweis,expectedProof,"normal save payload retains receipts");
   }finally{b.close();}
   const reopened=boot(web,[],{},saved,mutation(kind));
   try{
    open(reopened); assert.deepEqual(reopened.entries(),expected,"reopening preserves cached records");
    assert.deepEqual(proof(reopened),expectedProof,"historical receipt survives source change");
    if(kind==="current")assert.doesNotMatch(status(reopened),/Unknown source|Source:.*(?:Unknown|Unavailable)/);
    else assert.match(status(reopened),/Source:.*(?:Unknown|Unavailable)/,"withdrawn or changed receipt visible even without a row");
    const again=reopened.save(); assert.deepEqual(again.einstellungen.ort.abrufNachweis,expectedProof,"second normal save retains receipt");
    if(kind!=="current"){
      reopened.start(2); reopened.reply({jahre:[2026,2027],feiertage:[rows[1]],quellen:receipts,abrufbereiche:[]});
      assert.deepEqual(reopened.entries(),expected,"new import with no current proof is rejected; old rows remain");
    }
   }finally{reopened.close();}
  }
 });
}
const results=[];
for(const web of ["magnolie-organizer/web","magnolie-organizer-windows/app/web"]) for(const item of cases){
 try{item.run(web);results.push({web,name:item.name,kind:item.kind,pass:true});console.log("PASS",web,item.name);}
 catch(e){results.push({web,name:item.name,kind:item.kind,pass:false,error:e.stack});console.log("FAIL",web,item.name,e.stack);}
 if(global.gc)global.gc();
}
const report={sources:Object.fromEntries(["contracts/holiday-source-routing.json","magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"].map(p=>[p,createHash("sha256").update(fs.readFileSync(p)).digest("hex")])),results,passed:results.filter(x=>x.pass).length,total:results.length};
fs.writeFileSync(process.env.REPORT,JSON.stringify(report,null,2)+"\n");
console.log(JSON.stringify({passed:report.passed,total:report.total,sources:report.sources}));
if(report.passed!==report.total)process.exitCode=1;
