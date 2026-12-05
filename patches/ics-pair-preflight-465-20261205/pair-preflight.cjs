'use strict';
// Read-only #465 method preflight; never a mutation or approval.
function extract(source,name) {
  const marker="  function "+name+"(";
  const i=source.indexOf(marker);
  if(i<0||source.indexOf(marker,i+marker.length)>=0)throw Error("method anchor "+name);
  if(name==="pad2")return source.slice(i,source.indexOf("\n",i));
  const end=source.indexOf("\n  }\n",i);
  if(end<0)throw Error("method end "+name);
  return source.slice(i,end+5);
}

function getBody(source,port) {
  const names=["kopie","pad2","isoVon","ausISO","gueltigesISO","terminIdentitaetsText","terminIdentitaet","terminStarkeKennungen","termineStarkIdentisch","vereinigeTerminMetadaten","alteAndroidTerminIdentitaet"];
  const constants=["ALARME","TEILNEHMER","ANHAENGE"].map(n=>{
    const re=new RegExp("const TERMIN_MAX_"+n+" = [0-9]+;");
    const match=source.match(re);if(!match)throw Error("missing "+n);return match[0];
  });
  return constants.concat(names.map(n=>extract(source,n)),[port]).join("\n");
}

function model(source,port) {
  return Function(getBody(source,port)+"\nreturn {strong:termineStarkIdentisch, identity:alteAndroidTerminIdentitaet, compatible:portTerminOccurrenceCompatible, fold:vereinigeTerminMetadaten};")();
}

function inspectPair(book,keeperID,otherID,m) {
  const clone=v=>JSON.parse(JSON.stringify(v));
  const rows=book?.termine;
  if(!Array.isArray(rows)||typeof keeperID!=="string"||!keeperID||typeof otherID!=="string"||!otherID||keeperID===otherID) return {status:"invalid-selection",approval:false};
  const aa=rows.filter(t=>t?.id===keeperID),bb=rows.filter(t=>t?.id===otherID);
  if(aa.length!==1||bb.length!==1)return {status:"ambiguous-selection",approval:false};
  const [a,b]=[aa[0],bb[0]].map(clone);
  const x=m.identity(a),y=m.identity(b);
  if(!x||!y||x.key!==y.key||!m.compatible(a,b)||!m.strong(a,b))return {status:"different-or-unproven-identity",approval:false};
  if(rows.filter(t=>m.identity(t)?.key===x.key).length!==2)return {status:"additional-matching-row",approval:false};
  if(typeof a.uid!=="string"||!a.uid||typeof b.uid!=="string"||!b.uid)return {status:"missing-local-uid",approval:false};
  const merged=m.fold(clone(a),clone(b));
  const unionFields=new Set(["icsRoundtrip","icsAusnahmen","icsZusatzDaten","icsZusatzTermine","syncKonflikte","alarme","teilnehmer","kalenderAnhaenge","aufgaben"]);
  const same=(a,b)=>JSON.stringify(a)===JSON.stringify(b);
  const object=v=>v!==null&&typeof v==="object"&&!Array.isArray(v);
  const esc=k=>String(k).replace(/~/g,"~0").replace(/\//g,"~1");
  const loss=new Set();
  function compare(old,now,p,rootField){
    if(same(old,now))return;
    if(Array.isArray(old)&&Array.isArray(now)&&unionFields.has(rootField)&&p==="/"+esc(rootField)){
      const remaining=now.slice();
      for(const v of old){const at=remaining.findIndex(n=>same(n,v));if(at<0){loss.add(p);break;}remaining.splice(at,1);}
      return;
    }
    if(object(old)&&object(now)){for(const k of Object.keys(old)){const next=p+"/"+esc(k);if(!Object.hasOwn(now,k))loss.add(next);else compare(old[k],now[k],next,rootField);}return;}
    loss.add(p);
  }
  for(const row of [a,b])for(const field of Object.keys(row)){
    if(field==="id"||field==="uid")continue;
    compare(row[field],merged[field],"/"+esc(field),field);
  }
  const references=[];
  const keys=new Set([b.id]);if(a.uid!==b.uid)keys.add(b.uid);
  function scan(value,p){
    if(typeof value==="string"&&keys.has(value)){references.push(p);return;}
    if(Array.isArray(value)){value.forEach((v,i)=>scan(v,p+"/"+i));return;}
    if(object(value))for(const k of Object.keys(value)){
      const q=p+"/"+esc(k);if(keys.has(k))references.push(q+"/@key");scan(value[k],q);
    }
  }
  // This scan reports exact scalar/key matches, never proves absence of encoded or external references.
  // Include retained row and all other book fields; omit only the removed row's own id/uid.
  scan(book,"");
  const index=rows.indexOf(bb[0]);
  const refs=references.filter(p=>p!=="/termine/"+index+"/id"&&p!=="/termine/"+index+"/uid").sort();
  return {status:loss.size||refs.length?"unsafe-fold":"no-obvious-loss-in-method",approval:false,lossPaths:[...loss].sort(),referencePaths:refs};
}

function run(source,portSource,fixtureText){
  const m=model(source,portSource), f=JSON.parse(fixtureText), base=f.cases.find(x=>x.name==="distinct-rids").document.termine[1];
  const clone=x=>JSON.parse(JSON.stringify(x));
  const pair=()=>({termine:[{...clone(base),id:"keep-local",futureIdentity:{common:1}},{...clone(base),id:"remove-local",futureIdentity:{common:1}}],aufgaben:[]});
  const tests=[];
  function check(name,change,predicate){
    const book=pair();change(book);const before=JSON.stringify(book);let got,error;
    try{got=inspectPair(book,"keep-local","remove-local",m);if(JSON.stringify(book)!==before)throw Error("mutated input");if(got.approval!==false||!predicate(got))throw Error("unexpected report");}
    catch(e){error=String(e);}
    tests.push({name,pass:!error,result:got,...(error?{error}:{})});
  }
  const has=p=>r=>r.status==="unsafe-fold"&&r.lossPaths.includes(p);
  check("identical qualified pair",()=>{},r=>r.status==="no-obvious-loss-in-method");
  check("different RID",b=>b.termine[1].icsRoundtrip[0]="RECURRENCE-ID:20300508T100000Z",r=>r.status==="different-or-unproven-identity");
  check("different source",b=>b.termine[1].icsQuelleId="other",r=>r.status==="different-or-unproven-identity");
  check("different wire UID",b=>b.termine[1].icsSerienUid="other",r=>r.status==="different-or-unproven-identity");
  check("missing RID",b=>b.termine[1].icsRoundtrip.shift(),r=>r.status==="different-or-unproven-identity");
  check("third matching row",b=>b.termine.push({...clone(b.termine[0]),id:"third"}),r=>r.status==="additional-matching-row");
  check("duplicate selection ID",b=>b.termine.push({...clone(b.termine[0])}),r=>r.status==="ambiguous-selection");
  check("unknown field only on removed row",b=>b.termine[1].futureExtra={opaque:7},has("/futureExtra"));
  check("conflicting opaque values",b=>b.termine[1].futureIdentity={common:2},has("/futureIdentity/common"));
  check("conflicting provider mapping",b=>{b.termine[0].syncQuellen={a:{id:"first"}};b.termine[1].syncQuellen={a:{id:"second"}};},has("/syncQuellen/a/id"));
  check("range override lost",b=>b.termine[1].icsRangeOverrides=[{rid:"20300507T100000Z"}],has("/icsRangeOverrides"));
  check("exception list lost",b=>b.termine[1].icsAusnahmeTermine=[{rid:"20300507T100000Z"}],has("/icsAusnahmeTermine"));
  check("timezone list lost",b=>b.termine[1].icsTimezones=[{opaque:"zone"}],has("/icsTimezones"));
  check("bounded list truncation",b=>{b.termine[0].syncKonflikte=Array.from({length:16},(_,i)=>({i}));b.termine[1].syncKonflikte=[{i:16}];},has("/syncKonflikte"));
  check("local note conflict",b=>b.termine[1].notiz="different",has("/notiz"));
  check("task references union",b=>{b.termine[0].aufgaben=["a"];b.termine[1].aufgaben=["b"];},r=>r.status==="no-obvious-loss-in-method"&&!r.lossPaths.includes("/aufgaben"));
  check("exact backlink",b=>b.aufgaben=[{opaqueRef:"remove-local"}],r=>r.status==="unsafe-fold"&&r.referencePaths.includes("/aufgaben/0/opaqueRef"));
  check("different alias UID still requires reference check",b=>{b.termine[1].uid="synthetic-alias";b.aufgaben=[{opaqueRef:"synthetic-alias"}];},r=>r.status==="unsafe-fold"&&r.referencePaths.includes("/aufgaben/0/opaqueRef"));
  return {passed:tests.filter(t=>t.pass).length,total:tests.length,tests};
}
module.exports={run,inspectPair,model};
if(require.main===module){const fs=require('node:fs');const args=process.argv.slice(2);if(args.length!==3)throw Error('usage: node pair-preflight.cjs anwendung.js occurrence-identity.js distinct-rid-same-slot.json');const result=run(...args.map(p=>fs.readFileSync(p,'utf8')));console.log(JSON.stringify(result,null,2));if(result.passed!==result.total)process.exitCode=1;}
