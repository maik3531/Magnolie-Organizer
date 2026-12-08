"use strict";
const fs=require("node:fs"), assert=require("node:assert/strict");
const edits=[
  [
    "    const gelesen = eigenesProfilTelefonGelesen.get(DATEN) || new Set();",
    "    const gelesen = eigenesProfilTelefonGelesen.get(DATEN) || new Map();"
  ],
  [
    "    if (gelesen.has(key) || eigenesProfilTelefonAnfrage) { fallback(); return; }",
    "    if ((gelesen.get(key) ?? 0) > performance.now() || eigenesProfilTelefonAnfrage) { fallback(); return; }"
  ],
  [
    "      if (result.ok || result.state === \"unavailable\") request.gelesen.add(request.key);\n      if (result.ok && result.fingerprint === request.fingerprint && result.data) {",
    "      const validProfile = result.ok && result.fingerprint === request.fingerprint && result.data;\n      if (validProfile) request.gelesen.set(request.key, Infinity);\n      // An unavailable provider can become readable later; reuse existing status events only.\n      else if (!result.ok && result.state === \"unavailable\")\n        request.gelesen.set(request.key, performance.now() + 5 * 60 * 1000);\n      if (validProfile) {"
  ]
];
function transform(s,reverse=false){for(const pair of edits){const [a,b]=reverse?pair.slice().reverse():pair;if(s.split(a).length!==2)throw Error("Nonunique hunk");s=s.replace(a,b)}return s}

function extract(s){const a=s.indexOf("  const eigenesProfilTelefonGelesen = new WeakMap();"),b=s.indexOf("  let eigenesProfilTelefonKontext",a),c=s.indexOf("    eigenesProfilTelefon(result) {"),d=s.indexOf("    eigenesProfilOffice(nutzlast)",c);if([a,b,c,d].some(x=>x<0))throw Error("method missing");return s.slice(a,b)+"\nconst callback = ({\n"+s.slice(c,d)+"}).eigenesProfilTelefon;"}

function test(s){
const host=new Function(extract(s)+`
let DATEN={eigenesProfil:{data:{vorname:"Manual"}}},gesperrt=false,eigenesProfilTelefonAnfrage=null,eigenesProfilTelefonKontext=null;
let now=1000, seq=0, sent=[],writes=0,fall=0;
const peer={device_id:"peer",fingerprint:"key",own_device:true,remote_own_device:true,state:"online_wifi",contacts_read_available:true,capabilities:{items:{device_status:{versions:[7]}}}};
let telefonStand={peers:[peer]};
const performance={now:()=>now}, crypto={randomUUID:()=>String(++seq)}, setTimeout=()=>1,clearTimeout=()=>{};
const Bruecke={sende:(m)=>{sent.push(m);return true;}};
const erganzeEigenprofilDaten=(draft,data)=>{if(!draft.foto && data.foto){draft.foto=data.foto;return true}return false};
const planeSpeichern=()=>writes++, zeichneAlles=()=>{};
return {peer,request:(force=false)=>eigenesProfilTelefonAnfordern(()=>fall++,force), reply:(v)=>callback({requestId:sent[sent.length-1]?.requestId,device_id:"peer",...v}),advance:(ms)=>now+=ms,count:()=>sent.length, data:()=>DATEN.eigenesProfil.data,writes:()=>writes, switchBook:()=>{DATEN={eigenesProfil:{data:{vorname:"Other"}}}},lock:()=>gesperrt=true};`);
let checks=[];function check(name,fn){try{checks.push({name,pass:!!fn(host())})}catch(e){checks.push({name,pass:false,error:String(e)})}}
check("unavailable expires on next existing request",h=>{h.request();h.reply({ok:false,state:"unavailable"});h.advance(300000);h.request();return h.count()===2});
check("negative cache suppresses requests until deadline",h=>{h.request();h.reply({ok:false,state:"unavailable"});h.advance(299999);for(let i=0;i<20;i++)h.request();return h.count()===1});
check("successful reread preserves manual data and caches",h=>{h.request();h.reply({ok:false,state:"unavailable"});h.advance(300000);h.request();if(h.count()!==2)return false;h.reply({ok:true,fingerprint:"key",data:{foto:"synthetic"}});h.advance(600000);h.request();return h.count()===2&&h.data().foto==="synthetic"&&h.data().vorname==="Manual"&&h.writes()===1});
check("malformed success cannot poison cache",h=>{h.request();h.reply({ok:true,fingerprint:"other",data:{foto:"wrong"}});h.request();return h.count()===2&&!h.data().foto&&h.writes()===0});
check("explicit force bypasses unavailable cache",h=>{h.request();h.reply({ok:false,state:"unavailable"});h.request(true);return h.count()===2});
check("ordinary failure retries",h=>{h.request();h.reply({ok:false});h.request();return h.count()===2});
check("successful read remains cached",h=>{h.request();h.reply({ok:true,fingerprint:"key",data:{foto:"synthetic"}});h.advance(600000);h.request();return h.count()===1&&h.writes()===1});
check("pending duplicate suppressed",h=>{h.request();h.request();return h.count()===1});
check("wrong request cannot mutate",h=>{h.request();h.reply({requestId:"stale",ok:true,fingerprint:"key",data:{foto:"wrong"}});return h.writes()===0&&!h.data().foto});
check("locked book does not read",h=>{h.lock();h.request();return h.count()===0});
check("unready peer does not read",h=>{h.peer.contacts_read_available=false;h.request();return h.count()===0});
check("book switch ignores old response",h=>{h.request();h.switchBook();h.reply({ok:true,fingerprint:"key",data:{foto:"wrong"}});return h.writes()===0&&!h.data().foto});
return checks;
}

function makeHunks(s){
 const lines=s.split("\n");
 const index=edits.map(([a])=>s.slice(0,s.indexOf(a)).split("\n").length-1);
 const regions=[[index[0],index[1]+1],[index[2],index[2]+2]];
 let offset=0;
 return regions.map(([start,end])=>{
   const before=lines.slice(start-3,start),old=lines.slice(start,end),after=lines.slice(end,end+3);
   let modified=old.join("\n");for(const [a,b] of edits)modified=modified.replace(a,b);
   const next=modified.split("\n"),h={start:start-3,offset,old:before.concat(old,after),next:before.concat(next,after),body:before.map(x=>" "+x).concat(old.map(x=>"-"+x),next.map(x=>"+"+x),after.map(x=>" "+x))};
   offset+=next.length-old.length;return h;
 });
}

function apply(s,hunks,reverse=false){
 const l=s.split("\n");for(const h of hunks.slice().reverse()){const at=h.start+(reverse?h.offset:0),a=reverse?h.next:h.old,b=reverse?h.old:h.next;if(JSON.stringify(l.slice(at,at+a.length))!==JSON.stringify(a))throw Error("context mismatch");l.splice(at,a.length,...b)}return l.join("\n");
}
for(const filename of process.argv.slice(2)){const s=fs.readFileSync(filename,"utf8"),t=transform(s),hs=makeHunks(s);assert.equal(apply(s,hs),t);assert.equal(apply(t,hs,true),s);const before=test(s),after=test(t);assert.equal(before.filter(x=>x.pass).length,9);assert.ok(after.every(x=>x.pass));console.log(JSON.stringify({filename,before,after,contextRoundtrip:true},null,2));}
