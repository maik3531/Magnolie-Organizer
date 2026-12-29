'use strict';
// #1351: candidate and live books deliberately disagree. Synthetic identities only.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const key = id => 'notebook\0' + id;
const fresh = () => ({
  notizbuecher: [{id: 'local', name: 'Same name'}],
  personalSync: {
    notebook_aliases: {y:'c', z:'b'}, notebook_ids: {local:'y'},
    entities: {[key('c')]: {state:'live', acknowledged_by_peer:true, modified_ms:15}},
    pending_decisions: [], pending_proposals: [], restoration_requests: []
  }
});
const cases = {
  merge() {},
  aliasProposal(ps) { ps.pending_proposals.push({kind:'notebook', id:'z'}); },
  aliasRestore(ps) { ps.restoration_requests.push(key('y')); },
  ambiguous(ps, book) { book.notizbuecher.push({id:'extra',name:'Same name'}); },
  busy(ps) { ps.pending_decisions.push({kind:'task'}); },
  conflict(ps) { ps.entities[key('c')].conflict = true; },
  deleted(ps) { ps.entities[key('c')].state = 'deleted'; },
  existing(ps) { ps.entities[key('b')] = {state:'live'}; },
};
for (const file of ['magnolie-organizer/web/anwendung.js', 'magnolie-organizer-windows/app/web/anwendung.js']) {
  const src = fs.readFileSync(file, 'utf8');
  const defs = ['Utf8','NotizIdGueltig','NotizId','NotizWireId','BuchZuordnen'].map(name => {
    const fn = src.match(new RegExp(`\\n  function personalSync${name}\\([\\s\\S]*?\\n  \\}`));
    assert.ok(fn, name);
    return fn[0];
  }).join('\n');
  const assign = vm.compileFunction(`"use strict"; const _=s=>s; ${defs}\nreturn personalSyncBuchZuordnen;`, ['DATEN']);
  const incoming = {id:'z',kind:'notebook',value:{name:'Same name'}};
  for (const [scenario, prepare] of Object.entries(cases)) {
    const live = fresh(), candidate = fresh();
    live.personalSync.notebook_aliases = {z:'a', y:'c'};
    prepare(candidate.personalSync,candidate);
    const prior = structuredClone(live), expected = structuredClone(candidate);
    const accepted = assign(live)(incoming,candidate);
    assert.deepEqual(live, prior, file + ' live book changed: ' + scenario);
    assert.equal(accepted, scenario === 'merge');
    if (accepted) {
      const state = expected.personalSync;
      state.notebook_ids.local = 'b';
      state.notebook_aliases.c = 'b';
      state.entities[key('b')] = {...state.entities[key('c')],acknowledged_by_peer:false};
      delete state.entities[key('c')];
    }
    assert.deepEqual(candidate, expected, scenario);
    const direct = fresh();
    prepare(direct.personalSync,direct);
    assert.equal(assign(direct)(incoming), accepted);
    assert.deepEqual(direct, expected, 'legacy ' + scenario);
  }
  console.log(file, '8 independent candidate and 8 direct notebook assignments passed');
}
