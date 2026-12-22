'use strict';
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
function boot(req, res) {
  const messages=[];let time=0, seq=0, saves=0;
  const peer={device_id:'peer',fingerprint:'key',own_device:true,remote_own_device:true,state:'online_wifi',contacts_read_available:true,capabilities:{items:{device_status:{versions:[7]}}}};
  const profile={data:{vorname:'Manual'}};
  const ctx=vm.createContext({telefonStand:{peers:[peer]},DATEN:{eigenesProfil:profile},gesperrt:false,crypto:{randomUUID:()=>String(++seq)},performance:{now:()=>time},setTimeout:()=>({}),clearTimeout:()=>{},Bruecke:{sende:m=>messages.push(m)},erganzeEigenprofilDaten:(draft,data)=>{if(!draft.geburtstag&&data.geburtstag){draft.geburtstag=data.geburtstag;return true;}return false;},planeSpeichern:()=>saves++,zeichneAlles:()=>{}});
  vm.runInContext(`const eigenesProfilTelefonGelesen=new WeakMap();let eigenesProfilTelefonAnfrage=null,eigenesProfilTelefonKontext=null;${req}\nconst App={${res}};globalThis.start=eigenesProfilTelefonAnfordern;globalThis.answer=App.eigenesProfilTelefon;`,ctx);
  const reply=(fields)=>ctx.answer({requestId:messages.at(-1)?.requestId,device_id:'peer',...fields});
  return {ctx,peer,profile,messages,start:(force=false)=>ctx.start(()=>{},force),reply,advance:ms=>time+=ms,saves:()=>saves};
}
const cases={
 'unavailable cooldown and later recovery'(b){b.start();b.reply({ok:false,state:'unavailable'});for(let i=0;i<20;i++){b.advance(10000);b.start();}assert.equal(b.messages.length,1);b.advance(100000);b.start();assert.equal(b.messages.length,2);b.reply({ok:true,fingerprint:'key',data:{geburtstag:'--05-10'}});assert.equal(b.profile.data.geburtstag,'--05-10');assert.equal(b.saves(),1);},
 'valid success is not polled again'(b){b.start();b.reply({ok:true,fingerprint:'key',data:{geburtstag:'--05-10'}});b.advance(900000);b.start();assert.equal(b.messages.length,1);},
 'wrong fingerprint is not cached'(b){b.start();b.reply({ok:true,fingerprint:'wrong',data:{geburtstag:'--05-10'}});assert.equal(b.saves(),0);b.start();assert.equal(b.messages.length,2);},
 'missing payload is not cached'(b){b.start();b.reply({ok:true,fingerprint:'key'});b.start();assert.equal(b.messages.length,2);},
 'explicit refresh overrides cooldown'(b){b.start();b.reply({ok:false,state:'unavailable'});b.start(true);assert.equal(b.messages.length,2);},
 'unready source never queried'(b){b.peer.contacts_read_available=false;b.start();assert.equal(b.messages.length,0);b.peer.contacts_read_available=true;b.start();assert.equal(b.messages.length,1);},
 'transient failure can retry'(b){b.start();b.reply({ok:false});b.start();assert.equal(b.messages.length,2);},
 'in-flight request not duplicated'(b){b.start();b.start();assert.equal(b.messages.length,1);},
 'changed peer fingerprint rejects stale response'(b){b.start();b.peer.fingerprint='other';b.reply({ok:true,fingerprint:'key',data:{geburtstag:'--05-10'}});assert.equal(b.saves(),0);b.start();assert.equal(b.messages.length,2);},
 'book replacement rejects late reply'(b){b.start();b.ctx.DATEN={eigenesProfil:{data:{vorname:'Other'}}};b.reply({ok:true,fingerprint:'key',data:{geburtstag:'--05-10'}});assert.equal(b.saves(),0);b.start();assert.equal(b.messages.length,2);},
 'locked book never requested'(b){b.ctx.gesperrt=true;b.start();assert.equal(b.messages.length,0);},
 'unavailable response never merges'(b){b.start();b.reply({ok:false,state:'unavailable',data:{geburtstag:'--05-10'}});assert.equal(b.saves(),0);assert.equal(b.profile.data.vorname,'Manual');}
};
const roots = process.argv.length > 2 ? process.argv.slice(2) : [
  path.resolve(__dirname, '../app/web/anwendung.js'),
  path.resolve(__dirname, '../../magnolie-organizer/web/anwendung.js')
];
let failed = 0;
for (const file of roots) {
  const source = fs.readFileSync(file, 'utf8');
  function excerpt(start, end) {
    const a=source.indexOf(start), b=source.indexOf(end,a);
    assert.ok(a>=0 && b>a, `${file}: missing product function`);
    return source.slice(a,b);
  }
  const req=excerpt('  function eigenesProfilTelefonAnfordern(', '  let eigenesProfilTelefonKontext');
  const res=excerpt('    eigenesProfilTelefon(result) {', '    eigenesProfilOffice(');
  const rows=[];
  for(const [name,test] of Object.entries(cases)) {
    try { test(boot(req,res)); rows.push({name,pass:true}); }
    catch(e) { rows.push({name,pass:false,error:e.message}); failed++; }
  }
  console.log(JSON.stringify({file,rows},null,2));
}
process.exitCode = failed ? 1 : 0;
