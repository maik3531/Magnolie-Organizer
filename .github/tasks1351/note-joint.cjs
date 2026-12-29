'use strict';
const fs = require('node:fs'), path = require('node:path'), assert = require('node:assert/strict');
// Test-only adapter beside the desktop harness. No change to production exports.
const dir = path.resolve('magnolie-organizer-windows/tests');
const src = fs.readFileSync(path.join(dir,'desktop-state-regressions.js'),'utf8');
const start = src.indexOf('  if (options.restoreProbe) {');
assert.ok(start>0);
const injected = `  if (options.isolatedJoint) {
    const text=fs.readFileSync(path.join(web,'anwendung.js'),'utf8');
    const target='window.OrganizerTest = {';
    assert.equal(text.split(target).length,2);
    w.eval(text.replace(target,target+' applyJoint:personalSyncAnwendenMitBestand,'));
  } else `;
const tmp = path.join(dir,'joint-harness.cjs');
fs.writeFileSync(tmp,src.slice(0,start)+injected+src.slice(start),{flag:'wx'});
const {boot,roots}=require(tmp);
const plain=x=>JSON.parse(JSON.stringify(x));
const actors=['11111111-1111-4111-8111-111111111111','22222222-2222-4222-8222-222222222222'];
const modules=['notes','tasks'];
function sample(side,scenario) {
  const book=scenario==='book alias' ? (side?'a-book':'z-book') : 'book';
  const note=scenario==='note alias' ? (side?'a-note':'z-note') : (side?'incoming':'local');
  const text=scenario==='note alias' ? 'Identical note' : 'Note '+side;
  const row={id:note,notizbuchId:book,titel:text,text,html:text,angelegt:100};
  return {personalSync:{actor_id:actors[side]},notizbuecher:[{id:book,name:'Same notebook'}],
    notizen:!side && scenario==='duplicates'?[row,{...row,id:'duplicate'}]:[row],
    aufgaben:[{id:'task-'+side,uid:'own-'+side,titel:'Task '+side}]};
}
(async()=>{
  assert.equal(roots.length,2);
  for (const web of roots) {
    for (const format of [1,3,14]) for (const scenario of ['book alias','note alias','duplicates','distinct']) {
      const live=await boot(web,{notizen:[{id:'untouched',titel:'Unrelated'}]},true,{isolatedJoint:true});
      const direct=await boot(web,sample(0,scenario));
      try {
        live.w.Date.now=direct.w.Date.now=()=>1800000000000;
        const peer=actors[1], candidate=plain(direct.t.daten());
        const source=live.t.normalisiere(sample(1,scenario));
        const records=plain(await live.t.personalSyncSnapshotAusBestand(source,modules,format,actors[0]));
        assert.deepEqual(records.map(x=>x.kind),['note','notebook','task']);
        const before=plain(live.t.daten()),count=live.messages.length;
        const expected=await direct.t.personalSyncAnwenden(plain(records),{},format,peer,modules);
        const actual=await live.t.applyJoint(candidate,plain(records),{},format,peer,modules,{},true);
        assert.deepEqual(plain(live.t.daten()),before,'Live state changed during '+scenario);
        assert.equal(live.messages.length,count);
        assert.deepEqual(plain(actual),plain(expected));
        assert.equal(candidate.aufgaben.length,2);
        assert.equal(candidate.notizen.length,scenario==='note alias'?1:2);
        assert.equal(candidate.notizbuecher.length,1);
        for (const k of ['notizen','notizbuecher','aufgaben','personalSync'])
          assert.deepEqual(plain(candidate[k]),plain(direct.t.daten()[k]),`${scenario} format ${format} ${k}`);
      } finally { live.close(); direct.close(); }
    }
    console.log(web,'12 isolated mixed imports agree with independent live imports');
  }
})().catch(err=>{console.error(err);process.exitCode=1;});
