'use strict';
const assert = require('node:assert/strict');
const fs = require('node:fs'), vm = require('node:vm');
const note = id => 'note\0' + id;
const child = id => 'attachment\0' + id + '\0child';
const fixture = () => ({
  personalSync: {
    note_ids: { local:'x' }, note_aliases:{x:'c',z:'b'}, notebook_aliases:{q:'p'},
    entities: {
      [note('c')]:{hash:'same',acknowledged_by_peer:true},
      [child('c')]:{hash:'file',parent_id:'c',acknowledged_by_peer:true}
    }
  },
  notizen:[{id:'local',angelegt:100,personalGeaendert:200,anhaenge:[{id:'child'}]}]
});
const value = (book, file) => ({title:'Synthetic',notebook_id:book,html:'Body',text:'Body',
  attachments:[{attachment_id:file,name:'Synthetic',sha256:'4'.repeat(64)}],created_ms:300,modified_ms:400});
const cases = {
  merge() {},
  deletion(s) { s.pending_proposals=[{kind:'attachment', parent_id:'c'}]; },
  restore(s) { s.restoration_requests=[child('c')]; },
  decision(s) { s.pending_decisions=[{kind:'note'}]; },
  foreign(s,b) { b.notizen[0].baumFreigabe={id:'foreign'}; },
  childDeleted(s) { s.entities[child('c')].state='deleted'; },
  conflict(s) { s.entities[note('c')].conflict=true; },
  otherBook(s) { s.notebook_aliases.q='a'; },
  otherContent(s,b,r) { r.value.attachments[0].sha256='5'.repeat(64); }
};
for (const file of ['magnolie-organizer/web/anwendung.js','magnolie-organizer-windows/app/web/anwendung.js']) {
  const src=fs.readFileSync(file,'utf8');
  const names=['personalSyncUtf8','personalSyncKanonisch','personalSyncNotizIdGueltig','personalSyncNotizId',
    'personalSyncNotizWireId','personalSyncNotizInhalt','personalSyncAnhangPaare','saubereNotizZusammenfuehrungen',
    'merkeNotizZusammenfuehrung','personalSyncNotizZuordnen'];
  const defs=names.map(name=>{
    const fn=src.match(new RegExp(`\\n  function ${name}\\([\\s\\S]*?\\n  \\}`));
    assert.ok(fn,name);
    return fn[0];
  }).join('\n');
  const init=vm.compileFunction(`"use strict"; const _=s=>s; ${defs}\nreturn personalSyncNotizZuordnen;`,['DATEN']);
  for (const [label,change] of Object.entries(cases)) for (const isolated of [false,true]) {
    const candidate=fixture(), live=fixture();
    live.personalSync.note_aliases.z='a';
    const local=value('p','child'), values=new Map([[note('c'),local]]);
    const incoming={kind:'note',id:'z',value:value('q','other'),modified_ms:400};
    change(candidate.personalSync,candidate,incoming);
    const original=structuredClone(incoming), before=structuredClone(candidate), prior=structuredClone(live);
    const assign=init(isolated?live:candidate);
    const result=isolated?assign(incoming,values,candidate):assign(incoming,values);
    assert.deepEqual(live,prior,file+' incoming mapping changed the live book: '+label);
    assert.deepEqual(incoming,original);
    assert.equal(result.id,'b',label);
    const ps=candidate.personalSync;
    if (label==='merge') {
      assert.equal(ps.note_ids.local,'b');
      assert.equal(ps.note_aliases.c,'b');
      assert.deepEqual([...values.keys()],[note('b')]);
      assert.equal(values.get(note('b')),local);
      assert.deepEqual(ps.entities,{[note('b')]:{hash:'same',acknowledged_by_peer:false},
        [child('b')]:{hash:'file',parent_id:'b',acknowledged_by_peer:false}});
      assert.deepEqual(candidate.notizen[0].zusammenfuehrungen.map(x=>[x.id,x.art]),[['local','sync'],['z','sync']]);
    } else {
      assert.deepEqual(candidate,before,label);
      assert.deepEqual([...values.keys()],[note('c')]);
    }
  }
  console.log(file,'9 separate and 9 default incoming note mappings passed');
}
