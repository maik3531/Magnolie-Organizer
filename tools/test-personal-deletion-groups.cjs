'use strict';
// node tools/test-personal-deletion-groups.cjs
// Real projection, trash and decision logic; simulated selection and persistence.
const assert = require('node:assert/strict');
const path = require('node:path');
const {webcrypto} = require('node:crypto');
const fs = require('node:fs');
const vm = require('node:vm');
const files = ['magnolie-organizer/web/anwendung.js', 'magnolie-organizer-windows/app/web/anwendung.js'];
const uuid = () => webcrypto.randomUUID();
const clone = structuredClone;
const ids = rows => rows.map(x => x.id).sort();
const errors = [];

function harness(file) {
  const source = fs.readFileSync(path.resolve(__dirname, '..', file), 'utf8');
  const get = re => {
    const match = source.match(re);
    assert.ok(match, `${file}: missing ${re}`);
    return match[0];
  };
  const defs = ['kopie','kanonischerEntwurf','enumWert','uid','papierkorbNurManuell',
    'begrenzePapierkorb','inDenPapierkorb', ...[
      'Kanonisch','Utf8','Hash','Vergleiche','Vereinige','ProposalId','Wert','NurFormatwechsel',
      'NotizIdGueltig','NotizId','NotizLokalId','NotizWireId','EigeneNotiz','AnhangId',
      'AnhangLokalId','AnhangSnapshot','SnapshotAusBestand','DatenFormat',
      'NotizPeer','NotizImport','NotizBereit','Loeschziel','LoeschMeta','LoeschPeerSchluessel',
      'Loeschrecht','LoeschvorschlaegeVormerken','OffeneEntscheidungen','EntscheidungImBestand',
      'EntscheidungenSichern','EntscheidungGebunden','EntscheidungWiederholen','EntscheidungenFortsetzen'
    ].map(n=>'personalSync'+n)].map(n=>get(new RegExp(`\\n  (?:async )?function ${n}\\([\\s\\S]*?\\n  \\}`))).join('\n');
  const accepted = get(/\n    personalSyncDecisionAccepted\(nutzlast\) \{[\s\S]*?\n    \},/);
  return vm.compileFunction(`
    "use strict";
    const NOTIZ_STANDARD_BUCH = "notizbuch-lose-notizen", PAPIERKORB_HOECHSTENS = 3000;
    const personalSyncEntscheidungsStand = new WeakMap(), wartendeSpeicherAktionen = [];
    let letzterSpeicherText = JSON.stringify(DATEN);
    const gesperrt = false, initialisiert = true, antwortErhalten = true, _ = s => s;
    const document = {querySelector:()=>null}, editorIstGeaendert = ()=>io.dirty,
      sichereNotizSnapshot = ()=>{}, zeichneAlles = ()=>io.draws++, planeSpeichern = ()=>{},
      zettel = s=>io.warnings.push(s), frage = async ()=>{io.asked++; return io.confirm;},
      personalSyncBetriebFehler = e=>{throw e;}, Bruecke = {sende:m=>io.out.push(structuredClone(m))},
      personalSyncLoeschauswahl = (list, conflict, more=0)=>{
        io.views.push({ids:list.map(x=>x.id), conflict, more});
        return io.choose(list, conflict, more);
      },
      nachDauerhaftemSpeichern = (ok, fail)=>{
        const text=JSON.stringify(DATEN);
        io.saves.push({text, fail, ack:(saved=text)=>{letzterSpeicherText=saved; ok();}});
      };
    ${defs}
    return {${accepted}
      review:()=>personalSyncOffeneEntscheidungen(telefonStand.peers[0], io.run),
      snapshot:()=>personalSyncSnapshotAusBestand(DATEN, ['notes','tasks'], 14, io.pid, {independentRemovals:true}),
      receive:personalSyncLoeschvorschlaegeVormerken, resume:personalSyncEntscheidungenFortsetzen,
      proposalId:personalSyncProposalId, merge:personalSyncVereinige,
      retry:()=>{letzterSpeicherText=JSON.stringify(DATEN); wartendeSpeicherAktionen.shift().aktion();}
    };`, ['DATEN','telefonStand','io','crypto'], {filename:file});
}

async function suite(file) {
  const make = harness(file);
  const test = async (label, run) => {
    try { await run(); console.log('OK', file, label); }
    catch (e) { errors.push(new Error(`${file}: ${label}`, {cause:e})); }
  };
  const attachment = id => ({id, name:id+'.pdf', art:'pdf',
    daten:'data:application/pdf;base64,'+Buffer.from(`%PDF-1.4\n% ${id}\n%%EOF\n`).toString('base64')});
  const choose = (...wanted) => list=>({entscheidung:'delete', gewaehlt:list.filter(p=>wanted.includes(p.id))});
  const all = list=>({entscheidung:'delete', gewaehlt:list});
  async function fresh(order=['n','a','t']) {
    const grant = ()=>({grants:{personal_notes_sync:true, personal_tasks_sync:true, personal_deletions_sync:true}});
    const peer = {device_id:uuid(), decision_epoch:'e'.repeat(64), contacts_fingerprint:'a'.repeat(64),
      own_device:true, remote_own_device:true, local_grants:grant(), grants:grant(),
      capabilities:{items:{personal_notes_sync:{versions:[14]}, personal_tasks_sync:{versions:[14]}}}};
    const book = {einstellungen:{papierkorb:{an:true}}, papierkorb:[],
      personalSync:{counter:0, entities:{}, pending_proposals:[], pending_decisions:[], applied_decisions:[]},
      notizbuecher:[{id:'nb',name:'Notebook'}], aufgaben:[{id:'t',titel:'Task'}],
      notizen:[{id:'n',titel:'Parent',text:'Original',notizbuchId:'nb',anhaenge:[attachment('a'),attachment('b')]},
        {id:'other',titel:'Other',notizbuchId:'nb',anhaenge:[attachment('a')]}]};
    const io = {run:uuid(), pid:peer.device_id, choose:all, confirm:false, dirty:false, asked:0,
      draws:0, views:[], warnings:[], saves:[], out:[], hashes:[]};
    const crypto = {randomUUID:uuid, subtle:{digest(...args) {
      const digest = webcrypto.subtle.digest(...args);
      io.hashes.push(digest);
      if (io.onDigest) { const hook=io.onDigest; io.onDigest=null; hook(); }
      return digest;
    }}};
    const api = make(book,{peers:[peer]},io,crypto);
    const records = await api.snapshot();
    const note = records.find(r=>r.kind==='note' && r.id==='n');
    assert.deepEqual(note.value.attachments.map(x=>x.attachment_id), ['a','b']);
    assert.equal(records.attachmentSources.length,2);
    const ps = book.personalSync, remote=uuid(), batch=uuid();
    const source = new Map(), props = new Map();
    async function add(id, counter=1) {
      const kind = id==='n'?'note':id==='t'?'task':'attachment';
      const parent_id = kind==='attachment'?'n':'';
      const key = [kind,parent_id,id].filter(Boolean).join('\0');
      const meta = ps.entities[key];
      assert.equal(meta.state,'live');
      const clock = api.merge(meta.clock,[{actor_id:remote,counter}]);
      const proposal_id = await api.proposalId(peer.device_id,kind,id,parent_id,clock,meta.hash);
      const proposal = {kind,id,parent_id,proposal_id,prior_hash:meta.hash,clock,deleted_ms:Date.now(),label:id};
      const receipt = {decision_epoch:peer.decision_epoch,peer_key:peer.contacts_fingerprint,pending_message_id:uuid()};
      const body = {format:1, run_id:io.run, proposal_batch_id:batch, sequence:source.size,
        last:source.size===order.length-1, proposals:[proposal]};
      assert.equal(api.receive(peer,body,receipt),true);
      source.set(proposal_id,receipt.pending_message_id);
      props.set(id,proposal);
    }
    for (const id of order) await add(id,order.slice(0,source.size).filter(x=>x===id).length+1);
    const before = clone(book);
    const untouched = ()=>{
      assert.deepEqual(book.notizen.find(x=>x.id==='other'),before.notizen[1]);
      assert.deepEqual(ps.entities['attachment\0other\0a'],before.personalSync.entities['attachment\0other\0a']);
      assert.deepEqual(book.notizbuecher,before.notizbuecher);
    };
    const idle = ()=>{
      assert.deepEqual(book,before);
      assert.equal(io.saves.length+io.out.length+io.draws,0);
    };
    function saved(wanted) {
      untouched();
      assert.equal(io.saves.length,1);
      assert.equal(io.draws,1);
      assert.equal(io.out.length,0);
      const durable=JSON.parse(io.saves[0].text);
      assert.deepEqual(durable,book);
      assert.deepEqual(ids(ps.pending_decisions),[...wanted].sort());
      assert.deepEqual(ids(ps.applied_decisions),[...wanted].sort());
      assert.deepEqual(ids(ps.pending_proposals),order.filter(id=>!wanted.includes(id)).sort());
      assert.equal(new Set(ps.pending_decisions.map(x=>x.decision_id)).size,wanted.length);
      assert.ok(ps.pending_decisions.every(x=>x.state==='pending'));
      api.resume();
      assert.equal(io.out.length,0);
      assert.equal(io.saves.length,1);
      return durable;
    }
    function sent(wanted, decision='delete') {
      assert.equal(io.out.length,wanted.length);
      assert.deepEqual(io.out.map(m=>m.inhalt._local_decision.target.id).sort(),[...wanted].sort());
      for (const m of io.out) {
        assert.equal(m.cmd,'personal_sync_senden');
        assert.equal(m.art,'personal_sync.deletion_decision');
        assert.equal(m.kennung,io.pid);
        const {_local_decision:local,...body} = m.inhalt;
        const {id,kind,parent_id,proposal_id,prior_hash,clock}=props.get(local.target.id);
        assert.deepEqual(local,{epoch:peer.decision_epoch,peer_key:peer.contacts_fingerprint,
          source:source.get(proposal_id),target:{id,kind,parent_id,proposal_id,prior_hash}});
        const row=ps.pending_decisions.find(x=>x.proposal_id===proposal_id);
        assert.equal(row.state,'queued');
        assert.deepEqual(body,{format:1,run_id:io.run,decision_id:row.decision_id,
          decisions:[{proposal_id,decision,expected_clock:clock}]});
      }
    }
    return {api,io,book,peer,ps,before,idle,saved,sent,untouched};
  }

  for (const order of [['n','a','t'],['a','n','t'],['t','b','n','a']]) {
    await test('group '+order.join('/'),async()=>{
      const f=await fresh(order);
      await f.api.review();
      assert.deepEqual(f.io.views,[{ids:order,conflict:false,more:0}]);
      f.saved(order);
      assert.deepEqual(ids(f.book.notizen),['other']);
      assert.equal(f.book.aufgaben.length,0);
      const trash=f.book.papierkorb;
      assert.equal(trash.length,order.length);
      const parent=trash.find(x=>x.art==='note');
      const children=trash.filter(x=>x.art==='attachment');
      assert.deepEqual(parent.eintrag.anhaenge,order.includes('b')?[]:[attachment('b')]);
      assert.ok(children.every(x=>x.parent_id==='n' && trash.indexOf(x)<trash.indexOf(parent)));
      assert.deepEqual(children.map(x=>x.eintrag).sort((a,b)=>a.id.localeCompare(b.id)),
        order.includes('b')?[attachment('a'),attachment('b')]:[attachment('a')]);
      assert.deepEqual(trash.find(x=>x.art==='task').eintrag,f.before.aufgaben[0]);
      for (const x of f.ps.pending_decisions) {
        const meta=f.ps.entities[[x.kind,x.parent_id,x.id].filter(Boolean).join('\0')];
        assert.equal(meta.state,'deleted');
        assert.equal(meta.proposal_id,x.proposal_id);
      }
      f.io.saves[0].ack(); f.sent(order);
      for (const m of f.io.out) {
        const {_local_decision,...body}=m.inhalt;
        const event={device_id:f.io.pid,peer_key:f.peer.contacts_fingerprint,
          decision_epoch:f.peer.decision_epoch,message_id:uuid(),decision_id:body.decision_id,body};
        const n=f.ps.pending_decisions.length;
        f.api.personalSyncDecisionAccepted({...event,decision_epoch:'x'.repeat(64)});
        assert.equal(f.ps.pending_decisions.length,n);
        f.api.personalSyncDecisionAccepted(event);
        f.api.personalSyncDecisionAccepted(event);
        assert.equal(f.ps.pending_decisions.length,n-1);
      }
      assert.equal(f.ps.pending_decisions.length,0);
    });
  }
  await test('parent without separate child proposal',async()=>{
    const f=await fresh(['n','t']);
    f.io.choose=choose('n'); await f.api.review(); f.saved(['n']);
    assert.deepEqual(f.book.papierkorb.map(x=>x.eintrag),[f.before.notizen[0]]);
    assert.deepEqual(f.book.aufgaben,f.before.aufgaben);
    f.io.saves[0].ack(); f.sent(['n']);
  });
  await test('parent alone must leave an unchecked child reachable',async()=>{
    const f=await fresh();
    f.io.choose=choose('n'); await f.api.review(); f.idle();
    assert.ok(f.io.warnings.includes('Conflict'));
  });
  await test('an unresolved child using an older parent alias still protects the same note',async()=>{
    const f=await fresh();
    f.ps.note_aliases={'old-parent':'n'};
    f.ps.pending_proposals.find(p=>p.kind==='attachment').parent_id='old-parent';
    const before=clone(f.book);
    f.io.choose=choose('n'); await f.api.review();
    assert.deepEqual(f.book,before);
    assert.equal(f.io.saves.length+f.io.out.length+f.io.draws,0);
    assert.ok(f.io.warnings.includes('Conflict'));
  });
  await test('attachment alone',async()=>{
    const f=await fresh();
    f.io.choose=choose('a'); await f.api.review(); f.saved(['a']);
    assert.deepEqual(f.book.notizen[0],{...f.before.notizen[0],anhaenge:[attachment('b')]});
    assert.deepEqual(f.book.aufgaben,f.before.aufgaben);
    assert.deepEqual(f.book.papierkorb.map(x=>[x.parent_id,x.eintrag]),[['n',attachment('a')]]);
    f.io.saves[0].ack(); f.sent(['a']);
  });
  await test('unchecked sibling keeps parent; independent selections remain valid',async()=>{
    const f=await fresh(['n','a','b','t']);
    f.io.choose=choose('n','a','t'); await f.api.review(); f.saved(['a','t']);
    assert.deepEqual(f.book.notizen[0].anhaenge,[attachment('b')]);
    f.io.saves[0].ack(); f.sent(['a','t']);
  });
  await test('conflicting child is not implicitly deleted with parent',async()=>{
    const f=await fresh();
    f.ps.entities['attachment\0n\0a'].conflict=true;
    await f.api.review();
    assert.deepEqual(f.io.views,[{ids:['n','t'],conflict:false,more:1}]);
    f.saved(['t']);
    assert.deepEqual(f.book.notizen,f.before.notizen);
    f.io.saves[0].ack(); f.sent(['t']);
  });
  await test('conflict confirmation cancelled',async()=>{
    const f=await fresh();
    f.ps.entities['attachment\0n\0a'].conflict=true;
    const prior=clone(f.book);
    f.io.choose=(list,conflict)=>conflict?all(list):{konflikte:true};
    await f.api.review();
    assert.equal(f.io.asked,1);
    assert.deepEqual(f.io.views[1],{ids:['a'],conflict:true,more:0});
    assert.deepEqual(f.book,prior);
    assert.equal(f.io.saves.length+f.io.out.length,0);
  });
  await test('attachment edit during real projection hash',async()=>{
    const f=await fresh();
    f.io.onDigest=()=>{f.book.notizen[0].anhaenge[0].name='edited.pdf';};
    await f.api.review();
    assert.deepEqual(f.io.views[0].ids,['t']);
    f.saved(['t']);
    assert.equal(f.book.notizen[0].anhaenge[0].name,'edited.pdf');
    f.io.saves[0].ack(); f.sent(['t']);
  });
  await test('child clock changed while choosing',async()=>{
    const f=await fresh();
    f.io.choose=list=>{ f.ps.entities['attachment\0n\0a'].clock[0].counter++; return all(list); };
    await f.api.review(); f.saved(['t']);
    assert.deepEqual(f.book.notizen,f.before.notizen);
    f.io.saves[0].ack(); f.sent(['t']);
  });
  await test('parent edit while choosing',async()=>{
    const f=await fresh();
    f.io.choose=list=>{ f.book.notizen[0].text='edited'; return all(list); };
    await f.api.review(); f.saved(['t']);
    assert.deepEqual(f.book.notizen[0],{...f.before.notizen[0],text:'edited'});
    f.io.saves[0].ack(); f.sent(['t']);
  });
  await test('cancel',async()=>{
    const f=await fresh(); f.io.choose=()=>null; await f.api.review(); f.idle();
  });
  await test('real apply conflict after staged child, task and parent',async()=>{
    // Two separate proposals with different clocks and IDs for the same live target.
    const f=await fresh(['a','t','n','n']);
    const prior=clone(f.book);
    await f.api.review();
    assert.deepEqual(f.io.views[0].ids,['a','t','n','n']);
    assert.ok(f.io.warnings.includes('Conflict'));
    assert.deepEqual(f.book,prior);
    assert.equal(f.io.draws+f.io.saves.length+f.io.out.length,0);
  });
  await test('incomplete SaveACK',async()=>{
    const f=await fresh(); await f.api.review();
    const saved=f.saved(['a','t','n']); saved.personalSync.pending_decisions.pop();
    f.io.saves[0].ack(JSON.stringify(saved)); f.api.resume();
    assert.equal(f.io.out.length,0);
  });
  await test('failed save, retry and exact SaveACK',async()=>{
    const f=await fresh(); await f.api.review(); f.saved(['a','t','n']);
    f.io.saves[0].fail(); f.api.resume(); assert.equal(f.io.out.length,0);
    f.api.retry(); f.sent(['a','t','n']);
  });
  await test('epoch changed before SaveACK',async()=>{
    const f=await fresh(); await f.api.review(); f.saved(['a','t','n']);
    f.peer.decision_epoch='c'.repeat(64); f.io.saves[0].ack(); f.api.resume();
    assert.equal(f.io.out.length,0);
  });
  await test('live attachment reappears before SaveACK',async()=>{
    const f=await fresh();
    f.io.choose=choose('a'); await f.api.review(); f.saved(['a']);
    f.book.notizen[0].anhaenge.push(attachment('a'));
    f.io.saves[0].ack(); f.api.resume();
    assert.equal(f.io.out.length,0);
    assert.equal(f.ps.pending_decisions[0].state,'pending');
  });
  await test('pending restore keeps child reachable until acknowledged',async()=>{
    const f=await fresh();
    f.io.choose=list=>({...choose('a')(list),entscheidung:'restore'});
    await f.api.review(); f.saved(['a']);
    f.io.saves[0].ack();
    await Promise.all(f.io.hashes); await new Promise(resolve=>setImmediate(resolve));
    f.sent(['a'],'restore');
    const prior=clone(f.book);
    f.io.choose=choose('n'); await f.api.review();
    assert.deepEqual(f.book,prior);
    assert.equal(f.io.saves.length,1);
    const {_local_decision,...body}=f.io.out[0].inhalt;
    f.api.personalSyncDecisionAccepted({device_id:f.io.pid,peer_key:f.peer.contacts_fingerprint,
      decision_epoch:f.peer.decision_epoch,message_id:uuid(),decision_id:body.decision_id,body});
    assert.equal(f.ps.pending_decisions.length,0);
    await f.api.review();
    assert.equal(f.io.saves.length,2);
    assert.deepEqual(ids(f.ps.pending_decisions),['n']);
    assert.deepEqual(f.book.papierkorb[0].eintrag,f.before.notizen[0]);
  });
  await test('restore without mutation; attachment edited before SaveACK',async()=>{
    const f=await fresh();
    f.io.choose=list=>({entscheidung:'restore',gewaehlt:list});
    await f.api.review(); f.saved(['n','a','t']);
    assert.deepEqual(f.book.notizen,f.before.notizen);
    assert.deepEqual(f.book.aufgaben,f.before.aufgaben);
    assert.deepEqual(f.book.papierkorb,[]);
    f.book.notizen[0].anhaenge[0].name='changed.pdf';
    f.io.saves[0].ack();
    await Promise.all(f.io.hashes); await new Promise(resolve=>setImmediate(resolve));
    f.sent(['t'],'restore');
  });
}

(async()=>{
  for (const file of files) {
    try { await suite(file); } catch (e) { errors.push(new Error(file,{cause:e})); }
  }
  if (errors.length) throw new AggregateError(errors,'Mixed deletion checks failed');
})().catch(e=>{console.error(e);process.exitCode=1;});
