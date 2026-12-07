'use strict';
// Executed probe body; input paths are pristine and candidate module files.
const fs=require('node:fs');
function probe(source,revised) {
  const byteLen=s=>encodeURIComponent(s).replace(/%[0-9A-F]{2}/g,"x").length;
  const clone=v=>JSON.parse(JSON.stringify(v));
  const eq=(x,y)=>JSON.stringify(x)===JSON.stringify(y);
  const check=(v,msg)=>{if(!v)throw Error(msg);};
  class Encoder{encode(s){return {length:byteLen(s)};}}
  const sourceUid="android-contacts:"+"a".repeat(64), evUid="android-events:"+"b".repeat(64);
  const req={art:"contacts",sourceUid,requestId:"req",session:"s",revision:"r"};
  const eventReq={...req,art:"events",sourceUid:evUid,from:Date.UTC(2030,0,1),to:Date.UTC(2030,0,2),dateFrom:"2030-01-01",dateTo:"2030-01-01"};
  const book=()=>({einstellungen:{regional:{homeCountry:"DE"}},kontakte:[],termine:[],jahrestage:[],notizen:[{id:"keep",text:"Unverändert 🌼"}]});
  const rec=(n,binding=n)=>{const id="android-contact:"+n.toString(16).padStart(64,"0");return {recordId:id,identityKind:"source-id",rowBinding:"android-contact-row:"+binding.toString(16).padStart(64,"0"),data:{uid:id,anzeigename:"Kontakt "+n,vorname:"Jörg",nachname:"例",notiz:"Eigene Notiz",sync:false}};};
  const known=(r)=>({...r.data,id:r.recordId,syncQuellen:{},androidSystemImport:{schema:2,kind:"contacts",sourceUid,recordId:r.recordId,scope:"source-contacts",identityKind:r.identityKind,rowBinding:r.rowBinding}});
  const evId="android-event:"+"e".repeat(64);
  const event={recordId:evId,identityKind:"single-event",data:{uid:evId,titel:"Termin",datum:"2030-01-01",zeit:"09:00",endZeit:"10:00",sync:false,icsRoundtrip:["DTSTART:20300101T090000Z","DTEND:20300101T100000Z"],wiederholung:{art:"none"}}};
  const payload=(r,records,extra={})=>({...r,kind:r.art,ok:true,complete:true,scope:r.art==="contacts"?"source-contacts":"calendar-instances-window",identitySchema:2,records,...extra});
  const cases=[];
  function add(name,b,r,records,expected,extra={},mode="normal"){cases.push({name,b,r,p:payload(r,records,extra),expected,mode});}
  add("neuer Kontakt",book(),req,[rec(1)],"ok");
  const stable=book();stable.kontakte=[known(rec(1))];stable.kontakte[0].notiz="Lokal bearbeitet";
  add("bekannte Identitaet, neue RowBinding",stable,req,[rec(1,9)],"ok");
  const large=book();large.kontakte=Array.from({length:10000},(_,i)=>({id:"local-"+i,uid:"local-"+i,anzeigename:"K "+i,notiz:"Text ü "+i,sync:false}));large.jahrestage=Array.from({length:2000},(_,i)=>({id:"j"+i,kontaktId:"local-"+i,datum:"--01-02",name:"N "+i}));large.notizen.push({id:"extra",text:"x".repeat(10000)});
  add("10000 Kontakte + 2000 Jahrestage",large,req,[rec(1)],"ok");
  add("leere Quelle",large,req,[],"ok");
  add("Termin",book(),eventReq,[event],"ok");
  add("Geburtstag ableiten",book(),req,[{...rec(1),data:{...rec(1).data,geburtstag:"--02-29"}}],"ok",{},"birthday");
  add("falsche Quelle",book(),req,[rec(1)],"stale_request",{sourceUid:evUid});
  add("Sync-Freigabe",book(),req,[{...rec(1),data:{...rec(1).data,sync:true}}],"invalid_record");
  add("doppelte Identitaet",book(),req,[rec(1),rec(1)],"duplicate_result");
  add("recycelte lokale Zeile",stable,req,[rec(2,1)],"identity_conflict");
  add("verlorene neue Zeile",book(),req,[rec(1)],"lossy_result",{},"drop");
  add("veraenderte Altzeile",stable,req,[rec(2)],"existing_record_conflict",{},"conflict");
  add("unvollstaendiger Provider",book(),req,[rec(1)],"incomplete_result",{complete:false});
  const results=[];
  function run(src,c){
    const b=clone(c.b),p=clone(c.p),req=clone(c.r),before=JSON.stringify(b);let parsedBytes=0,parsedCalls=0,normCalls=0,projectCalls=0;
    const J={stringify:JSON.stringify,parse(s){parsedCalls++;parsedBytes+=byteLen(s);return JSON.parse(s);}};
    const module={exports:{}};
    const prepare=new Function("module","TextEncoder","JSON",src+";\nreturn module.exports.prepare;")(module,Encoder,J);
    const api={empty:book,normalize(v){normCalls++;
      const x=clone(v);
      if(c.mode==="drop")x.kontakte=[];
      if(c.mode==="birthday"){for(const k of x.kontakte)if(k.geburtstag&&!x.jahrestage.some(j=>j.kontaktId===k.id))x.jahrestage.push({id:"birthday:"+k.id,kontaktId:k.id,datum:k.geburtstag});}
      if(c.mode==="conflict"&&x.kontakte.length>1)x.kontakte[0].notiz="Unzulässige Änderung";
      return x;
    },projectEvent(v){projectCalls++;return {...v,zeit:"10:00",endZeit:"11:00",icsAnzeigeZeitzone:"Europe/Berlin"};}};
    let out,err;
    try{const plan=prepare(p,req,b,api);check(plan.book===b,"book ref");out=JSON.stringify({...plan,book:undefined});}
    catch(e){err=e.message;}
    check(JSON.stringify(b)===before,"original mutated "+c.name);
    return {out,err:err||"ok",parsedBytes,parsedCalls,normCalls,projectCalls};
  }
  for(const c of cases){const a=run(source,c),b=run(revised,c);
    check(a.err===c.expected&&b.err===c.expected,c.name+" error "+a.err+" / "+b.err);
    check(a.out===b.out,c.name+" plan mismatch");
    check(a.normCalls===b.normCalls&&a.projectCalls===b.projectCalls,c.name+" guard count");
    const reached=a.err==="ok"||a.err==="existing_record_conflict";
    if(reached){check(a.parsedCalls-b.parsedCalls===2,c.name+" expected 2 fewer clones");const expected=byteLen(JSON.stringify(c.b[c.r.art==="contacts"?"kontakte":"termine"]))+byteLen(JSON.stringify(c.b.jahrestage));check(a.parsedBytes-b.parsedBytes===expected,c.name+" bytes");}
    else check(a.parsedBytes===b.parsedBytes&&a.parsedCalls===b.parsedCalls,c.name+" early rejection");
    results.push({case:c.name,result:b.err,bytesBefore:a.parsedBytes,bytesAfter:b.parsedBytes,clonesBefore:a.parsedCalls,clonesAfter:b.parsedCalls,normalizations:b.normCalls});
  }
  return results;
}
console.log(JSON.stringify(probe(fs.readFileSync(process.argv[2],'utf8'),fs.readFileSync(process.argv[3],'utf8')),null,2));
