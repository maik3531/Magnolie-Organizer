"use strict";
// Refs #860: actual desktop bridge/import/save/reopen, synthetic metadata in memory only.
const fs = require("node:fs"), path = require("node:path"), Module = require("node:module");
const assert = require("node:assert/strict"), {createHash} = require("node:crypto");
const root = path.resolve(__dirname, "../..");
const fixture = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const harnessPath = path.join(root, "magnolie-organizer-windows/tests/holiday-cache.js");
const harnessSource = fs.readFileSync(harnessPath, "utf8"), split = "const cases = [];";
assert.equal(harnessSource.split(split).length, 2);
const original = "const { read, ref, webRoots } = inputs;";
assert.equal(harnessSource.split(original).length, 2);
const injected = [
  "const { ref, webRoots } = inputs;",
  "const metadata = JSON.parse(require('node:fs').readFileSync(process.argv[2], 'utf8')).metadata;",
  "const read = relative => {",
  "  const content = inputs.read(relative);",
  "  if (!relative.endsWith('/anwendung.js')) return content;",
  "  const start = '  // BEGIN GENERATED HOLIDAY SOURCE ROUTING';",
  "  const end = '  // END GENERATED HOLIDAY SOURCE ROUTING';",
  "  require('node:assert/strict').equal(content.split(start).length, 2);",
  "  require('node:assert/strict').equal(content.split(end).length, 2);",
  "  const [before, rest] = content.split(start);",
  "  return before + start + '\\n  const holidaySourceRouting = Object.freeze(' + JSON.stringify(metadata) + ');\\n' + end + rest.split(end)[1];",
  "};"
].join("\n");
const harness = new Module(harnessPath, module);
harness.filename = harnessPath;
harness.paths = Module._nodeModulePaths(path.dirname(harnessPath));
harness._compile(harnessSource.split(split)[0].replace(original, injected) +
  "\nmodule.exports = {boot, entry, scope};", harnessPath);
const {boot, entry, scope} = harness.exports;
const school = rows => rows.filter(row => row.art === "school-holiday");
const find = (b, id) => b.entries().find(row => row.id === id);
const local = (id, region, values={}) => entry(id, {region, regions:[region], nationwide:false, ...values});
const options = region => ({land:"DE",region,ferien:true});
const open = b => {b.t.oeffneEinstellungen();b.w.document.querySelector("#einst-tab-ort").click();};
const cases = [
  ["Owner accepts reviewed row, retains unknown old row and persists receipt", web => {
    const b = boot(web,[local("old","DE-SN")],options("DE-SN"));
    try {
      const before=find(b,"old"); assert.equal(b.start().region,"DE-SN");
      b.reply(fixture.owned);
      assert.deepEqual(find(b,"old"),before);
      assert.equal(school(b.entries()).filter(r=>r.sourceId==="synthetic-de-sn").length,1);
      const saved=b.save();
      assert.ok(saved.einstellungen.ort.abrufNachweis.quellen.some(r=>r.sourceId==="synthetic-de-sn" && r.status==="verified"));
      const reopen=boot(web,[],{},saved);
      try {open(reopen);assert.deepEqual(reopen.entries(),b.entries());} finally {reopen.close();}
    } finally {b.close();}
  }],
  ["Sibling accepts actual positive legacy response without deleting old data", web => {
    const b=boot(web,[local("old-by","DE-BY"),local("old-sn","DE-SN")],options("DE-BY"));
    try {
      const before=b.entries(); assert.equal(b.start().region,"DE-BY");b.reply(fixture.sibling);
      for(const row of before) assert.deepEqual(find(b,row.id),row);
      const expected=school(fixture.sibling.feiertage)[0];
      assert.ok(school(b.entries()).some(r=>r.name===expected.name && r.von===expected.von && r.regions.length===1 && r.regions[0]==="DE-BY"),
        "Positive sibling row from actual patched native router must survive the UI import");
      assert.ok(!school(b.entries()).some(r=>r.sourceId==="synthetic-de-sn"));
      assert.ok(b.save().einstellungen.ort.abrufNachweis.offeneJahre.includes(2026),"No full-year authority");
    } finally {b.close();}
  }],
  ["Owner rejects legacy row and forged whole-year deletion authority", web => {
    const b=boot(web,[local("old","DE-SN")],options("DE-SN"));
    try {
      const before=find(b,"old");b.start();
      const forged=["01-01","12-31"].map(day=>local("forged-"+day,"DE-SN",{name:"forged-"+day,von:"2026-"+day,bis:"2026-"+day}));
      b.reply({...fixture.blocked,feiertage:[...fixture.blocked.feiertage,...forged],abrufbereiche:[...fixture.blocked.abrufbereiche,scope("DE-SN")]});
      assert.deepEqual(find(b,"old"),before);
      assert.equal(school(b.entries()).length,1);
    } finally {b.close();}
  }],
  ["Sibling rejects overbroad and foreign legacy rows, keeps old data", web => {
    const b=boot(web,[local("old","DE-BY")],options("DE-BY"));
    try {
      const before=find(b,"old");b.start();
      b.reply({...fixture.sibling,feiertage:[local("foreign","DE-SN",{name:"foreign"}),local("national","",{name:"national",regions:[],nationwide:true}),
        local("both","DE-BY,DE-SN",{name:"both",regions:["DE-BY","DE-SN"]})]});
      assert.deepEqual(find(b,"old"),before);
      assert.equal(school(b.entries()).length,1);
    } finally {b.close();}
  }],
  ["Positive sibling cannot aggregate with same-date old managed legacy row", web => {
    const expected=school(fixture.sibling.feiertage)[0];
    const old=local("old-sn","DE-SN",{...expected,id:"old-sn",region:"DE-SN",regions:["DE-SN"],nationwide:false});
    const b=boot(web,[old],options("DE-BY"));
    try {
      const before=find(b,"old-sn");b.start();b.reply(fixture.sibling);
      assert.deepEqual(find(b,"old-sn"),before);
      assert.ok(school(b.entries()).some(r=>r.id!=="old-sn" && r.regions.length===1 && r.regions[0]==="DE-BY"));
      assert.equal(school(b.entries()).length,2);
    } finally {b.close();}
  }],
  ["Negative current receipts distinguish owner and sibling", web => {
    const b=boot(web,[],options("DE-BY"));
    try {
      b.start();
      const p={country:"DE",region:"DE-BY",art:"school-holiday",year:2026,sourceRevision:"",scope:""};
      b.reply({...fixture.sibling,quellen:[{...p,sourceId:"openholidays",status:"failed"},{...p,sourceId:"",status:"unavailable"}]});
      const saved=b.save();
      const receipts=saved.einstellungen.ort.abrufNachweis.quellen.filter(r=>r.art==="school-holiday");
      assert.deepEqual(receipts,[{...p,sourceId:"openholidays",status:"failed"}]);
      const reopen=boot(web,[],{},saved);
      try {open(reopen);assert.ok(reopen.w.document.querySelector("#ort-stand").textContent.includes("OpenHolidays"));} finally {reopen.close();}
    } finally {b.close();}
  }],
  ["Sibling cannot use fabricated full-year authority even with positive year edges", web => {
    const b=boot(web,[local("old","DE-BY")],options("DE-BY"));
    try {
      const before=find(b,"old");b.start();
      const edges=["01-01","12-31"].map(day=>local("edge-"+day,"DE-BY",{name:"edge-"+day,von:"2026-"+day,bis:"2026-"+day}));
      b.reply({...fixture.sibling,feiertage:[...fixture.sibling.feiertage,...edges],abrufbereiche:[...fixture.sibling.abrufbereiche,scope("DE-BY")]});
      assert.deepEqual(find(b,"old"),before);
      assert.ok(b.save().einstellungen.ort.abrufNachweis.offeneJahre.includes(2026));
    } finally {b.close();}
  }]
];
(async()=>{
  const results=[];
  for(const web of ["magnolie-organizer/web","magnolie-organizer-windows/app/web"]) for(const [name,fn] of cases){
    try{fn(web);results.push({web,name,passed:true});}
    catch(e){results.push({web,name,passed:false,error:e.stack});console.error(web,name,e.stack);}
    finally{await new Promise(resolve=>setImmediate(resolve));if(global.gc)global.gc();}
  }
  const report={sourceHashes:Object.fromEntries(["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"].map(p=>[p,createHash("sha256").update(fs.readFileSync(path.join(root,p))).digest("hex")])),results,passed:results.filter(x=>x.passed).length,total:results.length};
  fs.writeFileSync(process.argv[3],JSON.stringify(report,null,2)+"\n");
  console.log("Integrated regional desktop cases: "+report.passed+"/"+report.total);
  if(report.passed!==report.total)process.exitCode=1;
})().catch(e=>{console.error(e);process.exitCode=1;});
