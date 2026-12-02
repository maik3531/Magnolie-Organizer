"use strict";
// Actual shared init prefix and bridge methods with controlled DOM/native doubles.
const fs=require("node:fs");
function probe(source){
 const marker="  // Host session capability; never persisted in book data.";
 const bs=source.includes(marker)?source.indexOf(marker):source.indexOf("  const Bruecke = {");
 const be=source.indexOf("  let speicherTimer = null;",bs);
 const is=source.indexOf("    init(nutzlast) {");
 const ie=source.indexOf("      setTimeout(starteSetupFerienAbruf, 0);",is);
 if(bs<0||be<0||is<0||ie<0)throw Error("missing actual extraction boundary");
 const bridge=source.slice(bs,be), init=source.slice(is,ie);
 const posted=[];
 const empty=()=>({einstellungen:{regional:{},allgemein:{},erinnerung:{}},notizen:[]});
 const state={window:{webkit:{messageHandlers:{bridge:{postMessage(value){posted.push(typeof value==="string"?JSON.parse(value):value)}}}}},performance:{now:()=>1},versionsSchluessel:()=>[],normalisiere:data=>{if(data?.fail)throw Error("synthetic normalizer failure");return empty()},leereDaten:empty,zustand:{kalender:{},planer:{}},organizerDatumzeitTeile:()=>({jahr:2026,monat:12}),isoHeute:()=>"2026-12-02",frage:()=>({then(){}}),_:x=>x,originalKontaktFreigaben:0,originalKontaktLauf:null,originalKontaktSpeicher:null,originalKontaktDauerNachweis:null,muellImportLauf:null,kdeKontaktLauf:null};
 const noop=()=>{};
 const env=new Proxy(state,{has:()=>true,get:(o,k)=>k===Symbol.unscopables?undefined:k in o?o[k]:k in globalThis?globalThis[k]:noop,set:(o,k,v)=>(o[k]=v,true)});
 const a=new Function("env",`with(env){let initialisiert=false;let gesperrt=false;${bridge}\nconst App={${init}\n}};return {init: x=>App.init(x),send:x=>Bruecke.sende(x),present:x=>{Bruecke.vorhanden=x}};}`)(env);
 const explicit={cmd:"feiertage",ferien:true,schoolScopes:[{version:1,country:"PL",region:"PL-14",scope:"general-public-school"}],requestId:"probe"};
 const legacy={cmd:"feiertage",ferien:true};
 const outcomes=[];
 function check(label,expected,action){try{const v=action();outcomes.push({label,expected,actual:v,pass:v===expected})}catch(e){outcomes.push({label,expected,error:String(e),pass:false})}}
 function send(obj=explicit){const n=posted.length;const ok=a.send(obj);if(posted.length!==n+(ok?1:0))throw Error("send return/posted count mismatch");return ok;}
 check("before init",false,()=>send());
 check("legacy request before init unchanged",true,()=>send(legacy));
 check("fresh true",true,()=>{a.init({holidaySchoolScopesV1:true});return send()});
 check("reinit missing",false,()=>{a.init({});return send()});
 for(const v of [false,null,1,"true",{},[]])check("malformed/false "+JSON.stringify(v),false,()=>{a.init({holidaySchoolScopesV1:true});a.init({holidaySchoolScopesV1:v});return send()});
 check("book flag is not host",false,()=>{a.init({daten:{holidaySchoolScopesV1:true}});return send()});
 check("locked true",false,()=>{a.init({holidaySchoolScopesV1:true});a.init({holidaySchoolScopesV1:true,gesperrt:true});return send()});
 check("unlock without flag",false,()=>{a.init({});return send()});
 check("unlock with fresh true",true,()=>{a.init({holidaySchoolScopesV1:true});return send()});
 check("load error true",false,()=>{a.init({holidaySchoolScopesV1:true,ladeFehler:"synthetic error"});return send()});
 check("normalization exception clears prior state",false,()=>{a.init({holidaySchoolScopesV1:true});try{a.init({holidaySchoolScopesV1:true,daten:{fail:true}})}catch(e){if(!String(e).includes("synthetic normalizer failure"))throw e}return send()});
 check("no bridge",false,()=>{a.present(false);a.init({holidaySchoolScopesV1:true});return send()});
 check("bridge restored without fresh init",false,()=>{a.present(true);return send()});
 check("legacy after reset unchanged",true,()=>send(legacy));
 check("other command unchanged",true,()=>send({cmd:"unrelated",schoolScopes:[]}));
 check("fresh true sends exact payload",true,()=>{a.init({holidaySchoolScopesV1:true});const ok=send();return ok&&JSON.stringify(posted.at(-1))===JSON.stringify(explicit)});
 return outcomes;
}
const before=process.argv[2],after=process.argv[3];
if(!before||!after)throw Error("Usage: node host-gate-probe.cjs BEFORE_JS AFTER_JS");
const results={before:probe(fs.readFileSync(before,"utf8")),after:probe(fs.readFileSync(after,"utf8"))};
console.log(JSON.stringify(results,null,2));
if(results.before.every(x=>x.pass)||results.after.some(x=>!x.pass))process.exitCode=1;
