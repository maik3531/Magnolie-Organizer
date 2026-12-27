// Node.js; run from the Magnolie product checkout with both refs present.
// Read-only probe; no product initialization, I/O to devices, or native bridge.
const {execFileSync}=require("node:child_process");
const assert=require("node:assert/strict");
const ref="ccd6987a023b7d330b66b4c17a66f2e0d1394db0";
const keys=["dateien","zwischenablage","zwischenablageAutomatisch","ordnerBeiAnnahme"], inputs=[];
for(let n=0;n<16;n++){let obj=Object.fromEntries(keys.map((k,i)=>[k,!!(n&(1<<i))]));obj.geraetId="fixture-device";obj.ordner="/tmp/fixture";inputs.push({name:"bool-"+n,input:obj,expected:obj});}
for(const v of [undefined,null,{},false,"legacy",[]])inputs.push({name:"empty-"+String(v),input:v,expected:{...Object.fromEntries(keys.map(k=>[k,false])),geraetId:"",ordner:""}});
for(const v of [1,0,"true","false",null])inputs.push({name:"legacy-"+String(v),input:{...Object.fromEntries(keys.map(k=>[k,v])),geraetId:42,ordner:null},expected:{...Object.fromEntries(keys.map(k=>[k,false])),geraetId:"42",ordner:""}});
inputs.push({name:"unicode",input:{dateien:true,geraetId:"Gerät-ä",ordner:"/tmp/Grüße"},expected:{dateien:true,zwischenablage:false,zwischenablageAutomatisch:false,ordnerBeiAnnahme:false,geraetId:"Gerät-ä",ordner:"/tmp/Grüße"}});
const canonical=v=>JSON.stringify(Object.fromEntries(Object.entries(v).sort(([a],[b])=>a.localeCompare(b))));
const expected=[{"path":"magnolie-organizer/web/anwendung.js","base":"ccd6987a023b7d330b66b4c17a66f2e0d1394db0","sha":"b9bcdc6e1d802b335483b604990741333bbf104c","lines":[9873,9882],"passed":28,"total":28,"failed":[]},{"path":"magnolie-organizer/web/anwendung.js","base":"v2.0.34","sha":"f61b99afa2011f57b0d504378ef008bb3cbe2bd3","lines":[9474,9483],"passed":28,"total":28,"failed":[]},{"path":"magnolie-organizer-windows/app/web/anwendung.js","base":"ccd6987a023b7d330b66b4c17a66f2e0d1394db0","sha":"abd1aa7af085f2268ada90e60a82e78225d0a7f1","lines":[9579,9588],"passed":28,"total":28,"failed":[]},{"path":"magnolie-organizer-windows/app/web/anwendung.js","base":"v2.0.34","sha":"234660842c215f55f3374da28e3821bf12de8b7f","lines":[9112,9121],"passed":28,"total":28,"failed":[]}];
for(const item of expected){
 const {path,base,sha}=item;
 const blob=execFileSync("git",["rev-parse",base+":"+path],{encoding:"utf8"}).trim();assert.equal(blob,sha);
 const lines=execFileSync("git",["show",base+":"+path],{encoding:"utf8",maxBuffer:32*1024*1024}).split("\n");
 const start=lines.findIndex(x=>x.includes("const kdeEmpfang = sy.kdeEmpfang"));
 const end=lines.findIndex((x,n)=>n>start&&x.trim()==="};");
 assert.deepEqual([start+1,end+1],item.lines);
 const s=lines.find(x=>x.includes("const S = (x) => (x === undefined || x === null)"));
 const fn=new Function("sy",s+"\nconst d={einstellungen:{sync:{}}};\n"+lines.slice(start,end+1).join("\n")+"\nreturn d.einstellungen.sync.kdeEmpfang;");
 const cases=inputs.map(c=>({name:c.name,pass:canonical(fn({kdeEmpfang:c.input}))===canonical(c.expected)}));
 const passed=cases.filter(c=>c.pass).length;
 console.log(JSON.stringify({path,base,sha,passed,total:cases.length,failed:cases.filter(c=>!c.pass)}));
 assert.equal(passed,cases.length);
}
