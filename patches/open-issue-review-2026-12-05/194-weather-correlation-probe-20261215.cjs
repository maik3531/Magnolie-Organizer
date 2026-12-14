"use strict";
// Re-run against a checkout of the pinned original main or release; no network or native bridge.
const fs=require("node:fs"),path=require("node:path");
const paths=["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js"];
const old="      if (Number(nutzlast.kennung) &&\n        Number(nutzlast.kennung) !== wetterStand.kennung) return;",fix="      if (!wetterStand.laeuft || !Number.isSafeInteger(nutzlast.kennung) ||\n        nutzlast.kennung <= 0 || nutzlast.kennung !== wetterStand.kennung) return;";
function run(src){
 function fixture(pending=true,id=2){
  const state={laeuft:pending,angefragt:"ort:fixture",schluessel:"ort:previous",kennung:id,zeit:1,daten:{ort:"previous",tage:[]},fehler:"",ohneOrt:false,timer:null}; let draws=0,timers=0;
  const fn=new Function("wetterStand","Date","gueltigesISO","_","planeWetterAktualisierung","zustand","zeichneAlles","return ({"+src+"}).wetterErgebnis")(state,{now:()=>12345},v=>v==="2026-12-15",x=>x,()=>timers++,{sektion:"kalender"},()=>draws++);
  return {state,fn,snapshot:()=>JSON.stringify([state,draws,timers]),counts:()=>[draws,timers]};
 }
 const payload={kennung:2,ok:true,ort:"synthetic",quelle:"contact",anbieter:"Open-Meteo",tage:[{datum:"2026-12-15",min:2,max:6,code:113,beschreibung:"fixture"}]};
 const results=[]; const test=(name,f)=>{try{results.push([name,!!f()])}catch(e){results.push([name,false,String(e)])}};
 for(const [name,id] of [["missing",undefined],["zero",0],["null",null],["empty",""],["nan","not-a-number"],["numeric-string","2"],["array",[2]],["old",1],["future",3],["fraction",2.5]])test(name,()=>{let x=fixture();let b=x.snapshot();x.fn({...payload,kennung:id});return x.snapshot()===b});
 test("no pending",()=>{let x=fixture(false);let b=x.snapshot();x.fn(payload);return x.snapshot()===b});
 test("positive",()=>{let x=fixture();x.fn(payload);return !x.state.laeuft&&x.state.schluessel==="ort:fixture"&&x.state.daten?.tage[0].max===6&&x.state.daten.anbieter==="Open-Meteo"&&x.counts().join()==="1,1"});
 test("provider failure",()=>{let x=fixture();x.fn({kennung:2,ok:false,fehler:"synthetic failure"});return !x.state.laeuft&&!x.state.daten&&x.state.fehler==="synthetic failure"});
 test("no location",()=>{let x=fixture();x.fn({kennung:2,ok:true,ohneOrt:true,tage:[]});return !x.state.laeuft&&!x.state.daten&&x.state.ohneOrt&&!x.state.fehler});
 test("no forecast",()=>{let x=fixture();x.fn({kennung:2,ok:true,tage:[]});return !x.state.laeuft&&!x.state.daten&&!!x.state.fehler});
 test("duplicate after positive",()=>{let x=fixture();x.fn(payload);let b=x.snapshot();x.fn({kennung:2,ok:false,fehler:"late"});return x.snapshot()===b});
 test("zero without pending",()=>{let x=fixture(false,0);let b=x.snapshot();x.fn({...payload,kennung:0});return x.snapshot()===b});
 return {pass:results.filter(x=>x[1]).length,total:results.length,fail:results.filter(x=>!x[1]),results};
}
const fnv=s=>{let h=2166136261;for(let i=0;i<s.length;i++)h=Math.imul(h^s.charCodeAt(i),16777619)>>>0;return h.toString(16)};
const root=process.argv[2]||".";
let bad=false;
for(const p of paths){const full=fs.readFileSync(path.join(root,p),"utf8"); const src=full.match(/^    wetterErgebnis\(nutzlast\) \{[\s\S]*?^    \},/m)?.[0];if(!src||src.length!==1546||fnv(src)!=="e4e6740d"){console.error("Unexpected original method: "+p);bad=true;continue;}const candidate=src.replace(old,fix);const before=run(src),after=run(candidate);new Function(full.replace(src,candidate));console.log(JSON.stringify({path:p,before,after,syntax:"passed"}));if(before.pass!==7||after.pass!==17||candidate.replace(fix,old)!==src)bad=true;}
if(bad)process.exitCode=1;
