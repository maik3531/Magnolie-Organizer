import fs from "node:fs";
import { createRequire } from "node:module";
// Input order: original Linux/Windows web, six earlier patches in order, original generator, dispatcher, original fixture, this patch.
function compose(src,path,patches,reverse=false){
 for(const patch of patches){const s=patch.split(/^diff --git /m).find(x=>x.startsWith("a/"+path+" b/"));if(!s)throw Error("missing "+path);
 for(const h of s.split(/^@@ [^\n]+\n/m).slice(1)){const l=h.split("\n").filter(x=>/^[ +\-]/.test(x));let old=l.filter(x=>x[0]!=="+").map(x=>x.slice(1)).join("\n")+"\n",neu=l.filter(x=>x[0]!=="-").map(x=>x.slice(1)).join("\n")+"\n";if(reverse)[old,neu]=[neu,old];const i=src.indexOf(old);if(i<0||src.indexOf(old,i+1)>=0)throw Error("nonunique/missing hunk "+path+" "+old.slice(0,200));src=src.slice(0,i)+neu+src.slice(i+old.length);}}return src;
}
function load(s,linux,windows,dispatcher,nativeRequire){
 const stats={assertions:0};const real=nativeRequire("node:assert/strict");
 const assert={equal(...a){stats.assertions++;return real.equal(...a)},deepEqual(...a){stats.assertions++;return real.deepEqual(...a)},throws(...a){stats.assertions++;return real.throws(...a)}};
 const mockRequire=name=>{if(name==="node:assert/strict")return assert;if(name==="node:path")return{join:(...xs)=>xs.join("/"),resolve:()=>"/win"};if(name==="node:fs")return{readFileSync:p=>p==="/linux/web/anwendung.js"?linux:p==="/win/app/web/anwendung.js"?windows:p==="/linux/bin/magnolie-organizer"?dispatcher:(()=>{throw Error(p)})()};return nativeRequire(name)};
 const m={exports:{}};new Function("require","module","__dirname",s)(mockRequire,m,"/win/tests");return {api:m.exports,stats};
}
function run(a,nativeRequire){
 const paths=["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"];
 const path="magnolie-organizer-windows/tests/linux-parity-fixture.js";
 const composed=paths.map((p,i)=>compose(a[i],p,a.slice(2,8))),source=a[8],dispatcher=a[9],fixture=JSON.parse(a[10]),patch=a[11],candidate=compose(source,path,[patch]);
 const result={checks:[]};
 function check(name,condition,detail){result.checks.push({name,ok:!!condition,...(detail===undefined?{}:{detail})});}
 let old=load(source,a[0],a[1],dispatcher,nativeRequire),base=old.api.generate("/linux");
 check("original full generator works",base.commands.length>40,{commands:base.commands.length,callbacks:base.callbacks.length,selftests:old.stats.assertions});
 check("original canonical semantic contract equals checked-in fixture",old.api.canonicalContract(base)===old.api.canonicalContract(fixture));
 check("committed fixture canonical SHA-256 verified",old.api.sha256(old.api.canonicalContract(fixture))===fixture.contractSha256);
 try{load(source,composed[0],composed[1],dispatcher,nativeRequire).api.generate("/linux");check("old generator rejects composed holiday spread",false)}catch(e){check("old generator rejects composed holiday spread",String(e).includes("...feiertagsAbrufDaten(abruf, land, jahre)"),String(e));}
 let fixed=load(candidate,composed[0],composed[1],dispatcher,nativeRequire),newFixture=fixed.api.generate("/linux");
 check("fixed full generator parses composed files",newFixture.commands.includes("feiertage"),{commands:newFixture.commands.length,callbacks:newFixture.callbacks.length,selftests:fixed.stats.assertions});
 check("composed semantic contract equals committed fixture",fixed.api.canonicalContract(newFixture)===fixed.api.canonicalContract(fixture));
 check("composed canonical SHA-256 unchanged",newFixture.contractSha256===fixture.contractSha256);
 const baseFixed=load(candidate,a[0],a[1],dispatcher,nativeRequire);check("fixed generator backward compatible",baseFixed.api.canonicalContract(baseFixed.api.generate("/linux"))===old.api.canonicalContract(base));
 check("context patch reverse restores original",compose(candidate,path,[patch],true)===source);
 result.generatedSources=newFixture.sources;result.contractSha256=newFixture.contractSha256;result.patchSha256=fixed.api.sha256(patch);
 if(result.checks.some(x=>!x.ok))throw Error(JSON.stringify(result));
 return result;
}
const args=process.argv.slice(2);if(args.length!==12)throw Error("Expected twelve input files");
console.log(JSON.stringify(run(args.map(p=>fs.readFileSync(p,"utf8")),createRequire(import.meta.url)),null,2));
