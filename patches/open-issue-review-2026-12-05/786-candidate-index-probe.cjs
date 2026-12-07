// Refs #786. Run: node 786-candidate-index-probe.cjs before.js after.js
// Exact production methods are extracted from supplied files. Host doubles only.
"use strict";
const fs = require("node:fs");
const crypto = require("node:crypto");
const original = fs.readFileSync(process.argv[2], "utf8"), patched = fs.readFileSync(process.argv[3], "utf8");
const gitBlob = s => crypto.createHash("sha1").update("blob "+Buffer.byteLength(s)+"\0").update(s).digest("hex");
if(gitBlob(original)!=="ed432444951b1cc941a538e3d19043763f2f83ef") throw Error("Unexpected original blob");
const old="      const existing = new Map(DATEN[key].map(row => [row.id, row]));\n      normalized[key] = raw[key].map(row => {\n        const old = existing.get(row.id);\n        if (old && macOSBetaSyncCanonical(old) === macOSBetaSyncCanonical(row)) return kopie(row);\n        const matches = probed[key].filter(item => item.id === row.id);\n        if (matches.length !== 1)\n          throw new Error(macOSBetaSyncText(\"Invalid system synchronization candidate.\"));\n        const value = matches[0];", replacement="      const existing = new Map(DATEN[key].map(row => [row.id, row]));\n      // Scan the normalized collection once, and index only rows that changed.\n      // A duplicate normalized identity must still reject a changed row.\n      const changed = new Set(), changedIDs = new Set();\n      for (const row of raw[key]) {\n        const old = existing.get(row.id);\n        if (!old || macOSBetaSyncCanonical(old) !== macOSBetaSyncCanonical(row)) {\n          changed.add(row); changedIDs.add(row.id);\n        }\n      }\n      const matches = new Map();\n      if (changedIDs.size) probed[key].forEach(item => {\n        const id = item.id;\n        if (id === id && changedIDs.has(id))\n          matches.set(id, matches.has(id) ? null : item);\n      });\n      normalized[key] = raw[key].map(row => {\n        if (!changed.has(row)) return kopie(row);\n        const value = matches.get(row.id);\n        if (!value)\n          throw new Error(macOSBetaSyncText(\"Invalid system synchronization candidate.\"));";
if(original.split(old).length!==2||original.replace(old,replacement)!==patched||patched.replace(replacement,old)!==original) throw Error("Unexpected patch or reverse mismatch");
function probe(original,patched,Encoder) {
  const keys=["termine","kontakte","aufgaben"];
  function extract(src,start,end) {
    const a=src.indexOf(start),b=src.indexOf(end,a+start.length);
    if(a<0||b<0) throw new Error("Missing method");
    return src.slice(a,b);
  }
  function run(src, count, changes, mode="normal") {
    const copy=x=>JSON.parse(JSON.stringify(x));
    const book={syncEpoch:"epoch",termine:[],kontakte:[],aufgaben:[],notizen:[{id:"note",text:"keep"}],other:{retain:true}};
    for(let i=0;i<count;i++)book.termine.push({id:"t"+i,titel:"old"+i,unrelated:"keep"});
    book.kontakte.push({id:"k",name:"old"});book.aufgaben.push({id:"a",titel:"old",reihenfolge:42});
    const raw=copy(book);
    for(let i=0;i<changes;i++)raw.termine[i].titel="changed"+i;
    if(mode==="mixed"){raw.kontakte[0].name="new";raw.aufgaben[0].titel="new";raw.termine.push({id:"new",titel:"added"});}
    if(mode==="wrongEpoch")raw.syncEpoch="wrong";
    const current={epoch:"epoch",phase:"requested",runID:mode==="wrongRun"?"another":undefined};
    if(mode==="wrongPhase")current.phase="saving";
    const counts={termine:0,kontakte:0,aufgaben:0};let calls=0,preserveCalls=0;
    const normalize=cloned=>{
      for(const key of keys){
        cloned[key].forEach(item=>{item.normalized=true;if(key==="aufgaben")item.reihenfolge=99;});
        if(key==="termine"&&mode==="duplicate")cloned[key].push(copy(cloned[key][0]));
        if(key==="termine"&&mode==="duplicateUntouched")cloned[key].push(copy(cloned[key][count-1]));
        if(key==="termine"&&mode==="missing")cloned[key].shift();
        const arr=cloned[key];
        Object.defineProperty(arr,"filter",{value:function(cb){return Array.prototype.filter.call(this,(...args)=>{counts[key]++;return cb(...args)})}});
        Object.defineProperty(arr,"forEach",{value:function(cb){return Array.prototype.forEach.call(this,(...args)=>{counts[key]++;return cb(...args)})}});
      }
      return cloned;
    };
    const canonical=extract(src,"  function macOSBetaSyncCanonical(","\n  function macOSBetaSyncSettingsDraft(");
    const prepare=extract(src,"  function macOSBetaPrepareSystemSync(","\n  async function macOSBetaCommitSystemSync(");
    const fn=Function("DATEN","kopie","normalisiere","window","macOSBetaSyncCurrent","macOSBetaSyncText","TextEncoder",canonical+"\n"+prepare+"\nreturn macOSBetaPrepareSystemSync;")(
      book,copy,normalize,{MacBeta:{preserve:(row,value)=>{preserveCalls++;return {...row,...value};}}},
      req=>{calls++;if(req!=="request"||(mode==="staleAfter"&&calls===2))throw Error("stale guard");return current;},x=>x,Encoder);
    const before=JSON.stringify(book);
    try {
      const result=fn("request","run",JSON.stringify(raw));
      const out=JSON.parse(result.text);
      return {ok:true,out,counts,preserveCalls,untouched:JSON.stringify(book)===before,phase:current.phase,calls};
    } catch(e){return {ok:false,error:String(e.message),counts,preserveCalls,untouched:JSON.stringify(book)===before,phase:current.phase,calls}}
  }
  const scenarios=[
    ["unchanged",20,0,"normal",true],["one change",20,1,"normal",true],
    ["100 changes / 10000 rows",10000,100,"normal",true],
    ["mixed collections and new row",20,3,"mixed",true],
    ["duplicate changed identity",20,1,"duplicate",false],
    ["duplicate untouched identity",20,1,"duplicateUntouched",true],
    ["missing changed identity",20,1,"missing",false],
    ["wrong epoch",20,1,"wrongEpoch",false],["wrong run",20,1,"wrongRun",false],
    ["wrong phase",20,1,"wrongPhase",false],["stale second guard",20,1,"staleAfter",false]
  ];
  const results=[];
  for(const [name,count,changes,mode,expect] of scenarios){
    const before=run(original,count,changes,mode),after=run(patched,count,changes,mode);
    const same=before.ok===after.ok&&before.ok===expect&&before.untouched&&after.untouched&&before.phase===after.phase&&before.calls===after.calls&&(expect?JSON.stringify(before.out)===JSON.stringify(after.out)&&before.preserveCalls===after.preserveCalls:before.error===after.error);
    let additional=true;
    if(expect){
      additional=after.out.notizen[0].text==="keep"&&after.out.other.retain===true;
      if(mode==="mixed")additional=additional&&after.out.aufgaben[0].reihenfolge===42&&after.out.kontakte[0].normalized===true&&after.out.termine.at(-1).id==="new";
      if(changes<count)additional=additional&&after.out.termine[changes].normalized===undefined;
      if(changes)additional=additional&&after.out.termine[0].normalized===true;
    }
    if(mode==="normal"&&expect)additional=additional&&before.counts.termine===count*changes&&after.counts.termine===(changes?count:0);
    results.push({name,pass:same&&additional,before:before.counts,after:after.counts,expected:expect,actual:after.ok,error:after.error});
  }
  return results;
}
const results=probe(original,patched,TextEncoder);console.log(JSON.stringify({original:gitBlob(original),patched:gitBlob(patched),results},null,2));if(results.some(r=>!r.pass))process.exitCode=1;
