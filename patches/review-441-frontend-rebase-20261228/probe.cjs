"use strict";
// Isolated original functions. Only translation/conflict callback and state fixture supplied; no DOM/native bridge.
function extract(s,name,optional=false){const a=s.indexOf("  function "+name+"("),b=s.indexOf("\n  }",a);if(a<0||b<0){if(optional)return "";throw Error("missing "+name);}return s.slice(a,b+4);}
function probe(s){
 const names=["syncSammlungenAbgleichen","syncKontaktSchluessel","syncKontaktLoeschmarkenAbgleichen","kanonischerEntwurf","istGeburtstagTyp","jahrestagsArt","jahrestagTypId","kanonischerText","jahrestageStarkIdentisch","jahrestagIdentitaet","jahrestagStarkeKennungen","gueltigesJahresdatum","gueltigesISO","gueltigesTeildatum","monatTag","geburtstagsInhalt"];
 const defs=names.map(n=>extract(s,n,["syncKontaktSchluessel","syncKontaktLoeschmarkenAbgleichen"].includes(n))).join("\n");
 const typStart=s.indexOf("const JT_TYPEN ="),typEnd=s.indexOf("];",typStart)+2;
 if(typStart<0||typEnd<2)throw Error("type table");
 const factory=new Function("DATEN","merkeSyncFehler","_","msgid",s.slice(typStart,typEnd)+"\nconst JT_TYPEN_NACH_ID=new Map(JT_TYPEN.map(t=>[t[0],t]));\n"+defs+"\nreturn {syncSammlungenAbgleichen,jahrestageStarkIdentisch};");
 const clone=x=>JSON.parse(JSON.stringify(x));
 const ann=(id,src,extra={})=>({id,uid:"shared@example.test",syncKalenderUid:src,typ:"wedding-anniversary",name:"Synthetic wedding",datum:"--02-29",notiz:id+" original",sync:true,syncQuellen:{},...extra});
 const a=ann("a","calendar-a"),b=ann("b","calendar-b");
 const cases=[
 ["same UID separate calendars", [a,b], [a,b], [a,b], false, o=>o?.jahrestage?.length===2&&o.jahrestage[0].id==="a"&&o.jahrestage[1].id==="b"],
 ["late local A and remote B", [a,b], [{...a,notiz:"A local"},b], [a,{...b,notiz:"B remote"}],false,o=>o?.jahrestage?.length===2&&o.jahrestage[0].notiz==="A local"&&o.jahrestage[1].notiz==="B remote"],
 ["late deletion B", [a,b], [a], [a,{...b,notiz:"B remote"}],false,o=>o?.jahrestage?.length===1&&o.jahrestage[0].id==="a"],
 ["UID vs local ID", [{...a,uid:"b",syncKalenderUid:""},{...b,uid:"",syncKalenderUid:""}],[{...a,uid:"b",syncKalenderUid:"",notiz:"A local"},{...b,uid:"",syncKalenderUid:""}],[{...a,uid:"b",syncKalenderUid:""},{...b,uid:"",syncKalenderUid:""}],false,o=>o?.jahrestage?.length===2&&o.jahrestage[0].notiz==="A local"],
 ["same UID imported sources",[ann("a","",{icsQuelleId:"import-a"}),ann("b","",{icsQuelleId:"import-b"})],[ann("a","",{icsQuelleId:"import-a",notiz:"A local"}),ann("b","",{icsQuelleId:"import-b"})],[ann("a","",{icsQuelleId:"import-a"}),ann("b","",{icsQuelleId:"import-b"})],false,o=>o?.jahrestage?.length===2&&o.jahrestage[0].notiz==="A local"],
 ["first binding preserves local edit",[ann("a","",{sync:false})],[ann("a","",{sync:false,notiz:"local edit"})],[a],false,o=>o?.jahrestage?.length===1&&o.jahrestage[0].notiz==="local edit"&&o.jahrestage[0].syncKalenderUid==="calendar-a"],
 ["ambiguous same source rejected",[a,ann("b","calendar-a")],[a,ann("b","calendar-a")],[a,ann("b","calendar-a")],false,(o,d,err)=>o===null&&err.length===1&&!d.syncAbgleichNachweis],
 ["addressbook preserves both",[a,b],[a,{...b,notiz:"B local"}],[a,b],true,o=>o?.jahrestage?.length===2&&o.jahrestage[1].notiz==="B local"],
 ["addressbook omitted anniversaries",[a,b],[a],undefined,true,o=>o?.jahrestage?.length===1&&o.jahrestage[0].id==="a"],
 ["addressbook cannot rewrite",[a,b],[a,b],[{...a,notiz:"unexpected"},b],true,(o,d,err)=>o===null&&err.length===1&&!d.syncAbgleichNachweis],
 ["addressbook unbound birthday append",[a,b],[a,{...b,notiz:"B local"}],[a,b,{uid:"new-contact-birthday",name:"Synthetic",datum:"--02-29",typ:"birthday"}],true,o=>o?.jahrestage?.length===3&&o.jahrestage[1].notiz==="B local"&&o.jahrestage[2].uid==="new-contact-birthday"],
 ["addressbook bound birthday rejected",[a,b],[a,b],[a,b,ann("c","calendar-c",{uid:"new",typ:"birthday"})],true,(o,d,err)=>o===null&&err.length===1&&!d.syncAbgleichNachweis],
 ["distinct UID control",[a,{...b,uid:"different"}],[{...a,notiz:"A local"},{...b,uid:"different"}],[a,{...b,uid:"different"}],false,o=>o?.jahrestage?.length===2&&o.jahrestage[0].notiz==="A local"]
 ];
 const results=[];
 for(const [name,old,local,remote,contactOnly,check] of cases){
  const empty=()=>({termine:[],aufgaben:[],kontakte:[],geloescht:{termine:[],aufgaben:[],kontakte:[]}});
  const base={...empty(),syncEpoch:1,wahl:contactOnly?{adressbuchUid:"contacts",kalenderUids:[]}:{kalenderUids:["calendar-a","calendar-b"]},jahrestage:clone(old)};
  const data={...empty(),syncEpoch:1,syncAbgleichBasis:clone(base),jahrestage:clone(local)};
  const payload={...empty(),transactionId:"test"};if(remote!==undefined)payload.jahrestage=clone(remote);
  let errs=[];try{const fn=factory(data,x=>errs.push(x),x=>x,x=>x);let out=fn.syncSammlungenAbgleichen(payload);results.push({name,pass:!!check(out,data,errs),count:out?.jahrestage?.length??null,notes:out?.jahrestage?.map(j=>[j.id??null,j.notiz??null]),errors:errs});}catch(e){results.push({name,pass:false,error:String(e)});}
 }
 const fn=factory({},()=>{},x=>x,x=>x);
 for(const [name,left,right,want] of [["normalizer separate source",a,b,false],["normalizer separate contacts",{...a,kontaktId:"one"},{...a,kontaktId:"two"},false],["normalizer same record control",a,{...a},true]]){try{const got=fn.jahrestageStarkIdentisch(left,right);results.push({name,pass:got===want,got});}catch(e){results.push({name,pass:false,error:String(e)})}}
 return results;
}
module.exports={probe};
if(require.main===module){const fs=require("node:fs"); for(const p of process.argv.slice(2)){const results=probe(fs.readFileSync(p,"utf8"));console.log(JSON.stringify({path:p,passed:results.filter(x=>x.pass).length,total:results.length,results},null,2));}}
