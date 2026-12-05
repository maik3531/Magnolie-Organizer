'use strict';
function probe(source,port,manifest,mac,tablet,fixture,candidateSource){
 const clone=v=>JSON.parse(JSON.stringify(v)), eq=(a,b)=>JSON.stringify(a)===JSON.stringify(b), assert=(ok,msg)=>{if(!ok)throw Error(msg)};
 const extract=(s,n)=>{const a="  function "+n+"(",i=s.indexOf(a),e=s.indexOf("\n  }\n",i);assert(i>=0&&e>i&&s.indexOf(a,i+a.length)<0,n);return s.slice(i,e+5)};
 const c=Function(candidateSource.split("module.exports=")[0]+"\nreturn {plan,makeModel,sha256};")();
 const m=JSON.parse(manifest),old=source.includes(m.mainBefore)?m.mainBefore:m.before,hash=old===m.mainBefore?m.mainSHA256:m.sha256;
 assert(c.sha256(old)===hash&&source.split(old).length===2,"projection anchor");
 const projected=source.replace(old,()=>m.after.replace("/*PORT_OCCURRENCE_HELPER*/",()=>port)+(old===m.mainBefore?"/*PORT_OCCURRENCE_MAIN_SOURCE*/\n":""));
 const start=projected.indexOf("(function () {"),end=projected.lastIndexOf('  if (document.readyState === "loading")');assert(start>=0&&end>start,"IIFE markers");
 const time={zoneId:()=> "UTC",wallParts:(z,d)=>({year:d.getUTCFullYear(),month:d.getUTCMonth()+1,day:d.getUTCDate(),hour:d.getUTCHours(),minute:d.getUTCMinutes(),second:d.getUTCSeconds()})};
 const prod=Function("window","document","navigator","localStorage","MagnolieTime","return "+projected.slice(start,end)+"  return {normalisiere,normalisiereTermine,leereDaten};\n})();")({addEventListener(){}},{addEventListener(){}},{},{},time);
 const preserve=Function("structuredClone",extract(mac,"preserve")+"\nreturn preserve;")(clone);
 const validate=Function("window","tr",extract(tablet,"validateImport")+"\nreturn validateImport;")({OrganizerTest:prod},x=>x);
 const macValidate=b=>preserve(b,prod.normalisiere(clone(b))),tabValidate=b=>validate(JSON.stringify(b));
 const model=c.makeModel(source,port),keep="legacy-local",drop="canonical-local";
 const raw=clone(fixture.cases.find(x=>x.name==="caldav-series-resource").importExpected),row=raw.termine.find(t=>t.uid==="caldav-series-1-magnolie-instanz-1201680171431eb3");
 assert(row,"fixture");raw.termine[0].id="master";row.id=drop;row.aufgaben=["task-new"];raw.aufgaben=[{id:"task-new",vonTermin:drop,titel:"New",angelegt:100},{id:"task-old",vonTermin:drop,titel:"Old",angelegt:100}];
 const single=prod.normalisiere(raw);single.termine.find(t=>t.id===drop).aufgaben=["task-new","task-old"];
 const stable=prod.normalisiere(single);
 const make=()=>{const b=clone(stable),t=b.termine.find(x=>x.id===drop);t.aufgaben=["task-new"];b.termine.push({...clone(t),id:keep,uid:"caldav-series-1-magnolie-instanz-7f5e24178d89f683",aufgaben:["task-old"]});b.aufgaben.find(x=>x.id==="task-old").vonTermin=keep;return b};
 const findings=[];function run(name,fn){try{findings.push({name,pass:true,observation:fn()})}catch(e){findings.push({name,pass:false,error:String(e)})}}
 const dangling=b=>b.aufgaben.filter(t=>t.vonTermin&&!b.termine.some(x=>x.id===t.vonTermin)).map(t=>t.id);
 function refused(guard,b,pattern){let error;const saved=JSON.stringify(b);try{guard(b)}catch(e){error=String(e)}assert(error&&pattern.test(error),"wrong rejection: "+error);assert(saved===JSON.stringify(b),"input changed");return error}
 for(const [name,guard,pattern] of [["Mac",macValidate,/lossy normalization of existing records/],["Tablet",tabValidate,/Import failed\..*\$\.termine/]]){
  run(name+" existing single record control",()=>{const b=clone(stable),out=guard(b);assert(out.termine.length===2&&dangling(out).length===0,"control");return {rows:out.termine.length}});
  for(const reverse of [false,true])run(name+" existing pair "+(reverse?"legacy-first":"canonical-first")+" blocked",()=>{const b=make();if(reverse)[b.termine[1],b.termine[2]]=[b.termine[2],b.termine[1]];return refused(guard,b,pattern)});
  run(name+" conflicting pair blocked",()=>{const b=make();b.termine[2].notiz="different";b.termine[2].opaqueReview={v:2};return refused(guard,b,pattern)});
  run(name+" targeted candidate passes unchanged guard",()=>{const b=make(),before=JSON.stringify(b),r=c.plan(b,keep,drop,model,c.sha256);assert(r.status==="candidate-only"&&!r.approval,"candidate "+r.status);const out=guard(r.candidate);assert(out.termine.length===2&&out.termine.some(x=>x.id===keep)&&dangling(out).length===0&&out.aufgaben.every(t=>t.vonTermin===keep)&&JSON.stringify(b)===before,"candidate result");return {rows:out.termine.length,dangling:dangling(out),approval:r.approval}});
  run(name+" different RID preserved",()=>{const b=make();b.termine[2].icsRoundtrip=b.termine[2].icsRoundtrip.map(x=>/^RECURRENCE-ID[;:]/i.test(x)?x.replace(/T\d{6}/,"T010203"):x);const out=guard(b);assert(out.termine.length===3&&dangling(out).length===0,"distinct");return {rows:out.termine.length}});
 }
 return {checks:findings.length,passed:findings.filter(x=>x.pass).length,findings};
}
const fs=require('node:fs');const a=process.argv.slice(2);if(a.length!==7)throw Error('usage: node reopen-probe.cjs anwendung.js occurrence-identity.js occurrence-identity-patch.json macos-beta.js tablet.js calendar-native-v2.0.30-oracle.json pair-candidate.cjs');const s=a.map(x=>fs.readFileSync(x,'utf8'));const r=probe(...s.slice(0,5),JSON.parse(s[5]),s[6]);console.log(JSON.stringify(r,null,2));if(r.passed!==r.checks)process.exitCode=1;
