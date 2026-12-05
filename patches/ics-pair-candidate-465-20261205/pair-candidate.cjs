'use strict';
// #465 candidate-only: no file writes, no save, no approval. Reproduce from repository root.
function extract(s,n){const p="  function "+n+"(",i=s.indexOf(p);if(i<0||s.indexOf(p,i+p.length)>=0)throw Error(n);const e=s.indexOf("\n  }\n",i);if(e<0)throw Error(n);return s.slice(i,e+5);}

function makeModel(source,portSource){return Function(["alteAndroidTerminIdentitaet","personalSyncKanonisch","personalSyncUtf8"].map(n=>extract(source,n)).join("\n")+"\n"+portSource+"\nreturn {identity:alteAndroidTerminIdentitaet, canonical:personalSyncKanonisch, compatible:portTerminOccurrenceCompatible};")();}

function plan(book,keepId,dropId,m,digest){
  const reject=reason=>({status:reason,approval:false});
  const clone=v=>JSON.parse(JSON.stringify(v));
  const equal=(a,b)=>m.canonical(a)===m.canonical(b);
  if(!Array.isArray(book?.termine)||!Array.isArray(book?.aufgaben)||typeof keepId!=="string"||!keepId||typeof dropId!=="string"||!dropId||keepId===dropId)return reject("invalid-selection");
  const aa=book.termine.filter(t=>t?.id===keepId),bb=book.termine.filter(t=>t?.id===dropId);
  if(aa.length!==1||bb.length!==1)return reject("ambiguous-selection");
  const [a,b]=[aa[0],bb[0]], x=m.identity(a), y=m.identity(b);
  if(!x||!y||x.key!==y.key||!m.compatible(a,b))return reject("unqualified-identity");
  if(book.termine.filter(t=>m.identity(t)?.key===x.key).length!==2)return reject("additional-matching-row");
  const material=m.canonical([x.params,x.wert]);
  const canonical=x.serie+"-magnolie-instanz-"+digest(material).slice(0,16);
  const legacy=x.serie+"-magnolie-instanz-"+digest(material.replace(/\//g,"\\/")).slice(0,16);
  if(canonical===legacy||a.uid!==legacy||b.uid!==canonical)return reject("unproved-legacy-canonical-pair");
  if(book.termine.some(t=>t!==a&&t!==b&&(t?.uid===legacy||t?.uid===canonical)))return reject("other-uid-holder");
  const bound=t=>t.sync||t.syncKalenderUid||Object.keys(t.syncQuellen||{}).length||t.kalenderQuelle?.anbieter&&t.kalenderQuelle.anbieter!=="ICS";
  if(bound(a)||bound(b))return reject("provider-or-sync-binding");
  const candidate=clone(book), retained=candidate.termine.find(t=>t.id===keepId), removed=candidate.termine.find(t=>t.id===dropId);
  // No generic union, no truncation, no overwrite of disagreeing values.
  const conflicts=[];
  for(const field of new Set([...Object.keys(retained),...Object.keys(removed)])){
    if(["id","uid","aufgaben"].includes(field))continue;
    if(!Object.hasOwn(retained,field)||!Object.hasOwn(removed,field)||!equal(retained[field],removed[field]))conflicts.push(field);
  }
  if(conflicts.length)return {...reject("field-conflict"),fields:conflicts.sort()};
  const links=t=>t.aufgaben===undefined?[]:t.aufgaben;
  const la=links(a),lb=links(b);
  if(!Array.isArray(la)||!Array.isArray(lb)||[la,lb].some(v=>v.some(id=>typeof id!=="string"||!id)||new Set(v).size!==v.length))return reject("invalid-task-links");
  const ids=[...new Set([...la,...lb])];
  for(const id of ids)if(candidate.aufgaben.filter(t=>t?.id===id).length!==1)return reject("ambiguous-task");
  let rewired=0;
  for(const task of candidate.aufgaben){
    if(task?.vonTermin===dropId){
      if(!lb.includes(task.id))return reject("unconfirmed-task-backlink");
      task.vonTermin=keepId;rewired++;
    }
  }
  if(a.aufgaben!==undefined||b.aufgaben!==undefined)retained.aufgaben=ids;
  candidate.termine=candidate.termine.filter(t=>t.id!==dropId);
  // Substring detection is intentionally conservative; opaque or encoded links can still escape it.
  const needles=[dropId,canonical];
  const contains=s=>needles.some(n=>s.includes(n));
  const references=[];
  function scan(v,path){
    if(typeof v==="string"){if(contains(v))references.push(path);}
    else if(Array.isArray(v))v.forEach((value,i)=>scan(value,path+"/"+i));
    else if(v&&typeof v==="object")for(const [k,value] of Object.entries(v)){
      if(contains(k))references.push(path+"/@key");
      scan(value,path+"/"+k.replace(/~/g,"~0").replace(/\//g,"~1"));
    }
  }
  scan(candidate,"");
  if(references.length)return {...reject("unresolved-reference"),referenceCount:references.length};
  // This is a draft only, not a save operation, and does not authorize removal.
  return {status:"candidate-only",approval:false,rewired,original:clone(book),candidate};
}

function run(source,portSource,oracle,calendar,digest){
  const m=makeModel(source,portSource),tests=[];
  function test(name,fn){try{if(!fn())throw Error("unexpected result");tests.push({name,pass:true});}catch(e){tests.push({name,pass:false,error:String(e)});}}
  for(const [i,r] of oracle.recurrences.entries())test("historical oracle "+i,()=>{const t=m.canonical([r.parameters,r.value]),l=t.replace(/\//g,"\\/");return t===r.canonical&&l===r.legacyAndroid&&digest(t)===r.canonicalSHA256&&digest(l)===r.legacySHA256;});
  const raw=calendar.cases.find(c=>c.name==="caldav-series-resource").importExpected;
  const clone=v=>JSON.parse(JSON.stringify(v));
  const baseline=()=>{const b=clone(raw), row=b.termine.find(t=>t.uid==="caldav-series-1-magnolie-instanz-1201680171431eb3");if(!row)throw Error("fixture");b.termine[0].id="master";row.id="canonical-local";row.aufgaben=["task-new"];b.termine.push({...clone(row),id:"legacy-local",uid:"caldav-series-1-magnolie-instanz-7f5e24178d89f683",aufgaben:["task-old"]});b.aufgaben=[{id:"task-new",vonTermin:row.id,titel:"New"},{id:"task-old",vonTermin:"legacy-local",titel:"Old"}];return b;};
  function check(name,change,predicate){test(name,()=>{const b=baseline();change(b);const snapshot=JSON.stringify(b);const r=plan(b,"legacy-local","canonical-local",m,digest);return r.approval===false&&JSON.stringify(b)===snapshot&&predicate(r,b);});}
  const status=s=>r=>r.status===s;
  check("actual hash pair with product task backlink",()=>{},(r,b)=>r.status==="candidate-only"&&r.rewired===1&&JSON.stringify(r.original)===JSON.stringify(b)&&r.candidate.termine.length===2&&JSON.stringify(r.candidate.termine[0])===JSON.stringify(b.termine[0])&&r.candidate.termine[1].uid.endsWith("7f5e24178d89f683")&&JSON.stringify(r.candidate.termine[1].aufgaben)===JSON.stringify(["task-old","task-new"])&&r.candidate.aufgaben.every(t=>t.vonTermin==="legacy-local")&&JSON.stringify(r.candidate.termine[1].icsRoundtrip)===JSON.stringify(b.termine[1].icsRoundtrip));
  check("unknown canonical hash",b=>b.termine[1].uid="caldav-series-1-magnolie-instanz-0000000000000000",status("unproved-legacy-canonical-pair"));
  check("source boundary",b=>b.termine[1].icsQuelleId="other",status("unqualified-identity"));
  check("RID boundary",b=>b.termine[1].icsRoundtrip[0]="RECURRENCE-ID;TZID=Europe/Berlin:20261109T100000",status("unqualified-identity"));
  check("third exact row",b=>b.termine.push({...clone(b.termine[1]),id:"third"}),status("additional-matching-row"));
  check("other source with same UID",b=>b.termine.push({...clone(b.termine[1]),id:"third",icsQuelleId:"other"}),status("other-uid-holder"));
  check("conflicting notes",b=>b.termine[1].notiz="different",status("field-conflict"));
  check("one-sided unknown field",b=>b.termine[1].futureExtra={opaque:1},status("field-conflict"));
  check("equal unknown fields",b=>{b.termine[1].futureExtra={opaque:1};b.termine[2].futureExtra={opaque:1};},r=>r.status==="candidate-only"&&r.candidate.termine[1].futureExtra.opaque===1);
  check("different raw component",b=>b.termine[1].icsRoundtrip.push("X-CUSTOM:other"),status("field-conflict"));
  check("different timezone component",b=>b.termine[1].icsTimezones.push(["BEGIN:VTIMEZONE","TZID:Other","END:VTIMEZONE"]),status("field-conflict"));
  check("sync binding",b=>{b.termine[1].sync=true;b.termine[2].sync=true;},status("provider-or-sync-binding"));
  check("ambiguous task",b=>b.aufgaben.push(clone(b.aufgaben[0])),status("ambiguous-task"));
  check("missing task",b=>b.aufgaben.shift(),status("ambiguous-task"));
  check("unconfirmed backlink",b=>b.aufgaben.push({id:"unlinked",vonTermin:"canonical-local"}),status("unconfirmed-task-backlink"));
  check("unknown exact reference",b=>b.opaque={link:"canonical-local"},status("unresolved-reference"));
  check("embedded reference",b=>b.opaque={link:"prefix:canonical-local:suffix"},status("unresolved-reference"));
  check("reference key",b=>b.opaque={"canonical-local":"x"},status("unresolved-reference"));
  check("unresolved canonical UID",b=>b.opaque={link:b.termine[1].uid},status("unresolved-reference"));
  check("duplicate selection",b=>b.termine.push({...clone(b.termine[1])}),status("ambiguous-selection"));
  test("reverse selection is refused",()=>{const b=baseline();return plan(b,"canonical-local","legacy-local",m,digest).status==="unproved-legacy-canonical-pair";});
  return {passed:tests.filter(t=>t.pass).length,total:tests.length,tests};
}

function sha256(s){
 const bytes=[];for(const c of s){const n=c.codePointAt(0);if(n<128)bytes.push(n);else if(n<2048)bytes.push(192|n>>6,128|n&63);else if(n<65536)bytes.push(224|n>>12,128|n>>6&63,128|n&63);else bytes.push(240|n>>18,128|n>>12&63,128|n>>6&63,128|n&63);}
 const bits=bytes.length*8;bytes.push(128);while(bytes.length%64!==56)bytes.push(0);for(let i=7;i>=0;i--)bytes.push(Math.floor(bits/2**(i*8))&255);
 const k=[],h=[];let n=2;while(k.length<64){if(!Array.from({length:Math.max(0,Math.floor(Math.sqrt(n))-1)},(_,i)=>i+2).some(x=>n%x===0)){if(h.length<8)h.push((Math.sqrt(n)%1*2**32)>>>0);k.push((Math.cbrt(n)%1*2**32)>>>0);}n++;}
 const r=(x,n)=>(x>>>n)|(x<<(32-n));
 for(let p=0;p<bytes.length;p+=64){const w=[];for(let i=0;i<16;i++)w.push((bytes[p+i*4]<<24)|(bytes[p+i*4+1]<<16)|(bytes[p+i*4+2]<<8)|bytes[p+i*4+3]);for(let i=16;i<64;i++){const a=w[i-15],b=w[i-2];w[i]=(w[i-16]+(r(a,7)^r(a,18)^(a>>>3))+w[i-7]+(r(b,17)^r(b,19)^(b>>>10)))|0;}let [a,b,c,d,e,f,g,j]=h;for(let i=0;i<64;i++){const t1=(j+(r(e,6)^r(e,11)^r(e,25))+((e&f)^(~e&g))+k[i]+w[i])|0,t2=((r(a,2)^r(a,13)^r(a,22))+((a&b)^(a&c)^(b&c)))|0;j=g;g=f;f=e;e=(d+t1)|0;d=c;c=b;b=a;a=(t1+t2)|0;}[a,b,c,d,e,f,g,j].forEach((v,i)=>h[i]=(h[i]+v)|0);}
 return h.map(v=>(v>>>0).toString(16).padStart(8,"0")).join("");
}
module.exports={plan,run,makeModel};
if(require.main===module){const fs=require('node:fs'),crypto=require('node:crypto');const args=process.argv.slice(2);if(args.length!==4)throw Error('usage: node pair-candidate.cjs anwendung.js occurrence-identity.js legacy-android-alias-evidence.json calendar-native-v2.0.30-oracle.json');const [s,p,o,c]=args.map(f=>fs.readFileSync(f,'utf8'));const result=run(s,p,JSON.parse(o),JSON.parse(c),x=>crypto.createHash('sha256').update(x,'utf8').digest('hex'));console.log(JSON.stringify(result,null,2));if(result.passed!==result.total)process.exitCode=1;}
