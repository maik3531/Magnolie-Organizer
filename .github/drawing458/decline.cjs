// Host-only checks of shared native domain inputs. Real canvas/trusted input is
// deliberately left to the native stage; no canvas shim pretends to prove ink.
const fs=require('node:fs'),path=require('node:path'),assert=require('node:assert/strict');
const {createRequire}=require('node:module'),{webcrypto}=require('node:crypto');
const repository=process.cwd();
const {JSDOM,VirtualConsole}=createRequire(path.join(repository,'magnolie-organizer-android-tablet/package.json'))('jsdom');
module.exports=async function run({web}) {
 let disk=null,rejectSave=false,revision=webcrypto.randomUUID();const session=webcrypto.randomUUID(),errors=[];
 const console=new VirtualConsole();console.on('jsdomError',error=>errors.push(error));

 const clone=value=>JSON.parse(JSON.stringify(value));
 const same=require('node:util').isDeepStrictEqual;
 const observations=new WeakMap();
 async function bounded(promise,label) {
   let timer;
   try {return await Promise.race([promise,new Promise((_,fail)=>{
     timer=setTimeout(()=>fail(Error(label+' timed out')),10000);
   })]);} finally {clearTimeout(timer);}
 }
 async function open() {
   let signal;
   const ready=new Promise(resolve=>{signal=resolve});
   const state={phase:'init',model:null,pending:new Map(),acks:[]};
   function settled(){if(state.phase==='idle' && !state.pending.size)signal();}

  const dom=new JSDOM(fs.readFileSync(path.join(web,'index.html'),'utf8'),{runScripts:'outside-only',pretendToBeVisual:true,
   url:'https://appassets.androidplatform.net/assets/web/index.html',virtualConsole:console});
  const w=dom.window;
  w.TextEncoder=TextEncoder;w.TextDecoder=TextDecoder;Object.defineProperty(w,'crypto',{value:webcrypto});
  w.Element.prototype.getAnimations=()=>[];w.Element.prototype.scrollIntoView=()=>{};
  w.TabletNative={postMessage(text){const m=JSON.parse(text);
   if(m.cmd==='speichern'){
     assert.ok(w.MagnolieTabletActions.currentSave(m.id));
     assert.ok(!state.pending.has(m.id));
     state.pending.set(m.id,state.phase);
   }
   setTimeout(()=>{
   if(!w.document)return;
   if(m.cmd==='bereit')w.Tablet.receive({callback:'init',payload:{daten:clone(disk),session,revision}});

   if(m.cmd==='tablet_loaded'){
     assert.equal(state.phase,'init');
     assert.equal(m.session,session);assert.equal(m.revision,revision);
     state.phase='ready';
     w.Tablet.receive({callback:'ready',payload:{session,revision}});
     state.model=clone(w.OrganizerTest.daten());
     state.phase='idle';settled();
   }
   if(m.cmd==='speichern') {assert.equal(m.session,session);assert.equal(m.revision,revision);
    assert.ok(state.pending.has(m.id));
    assert.ok(w.MagnolieTabletActions.currentSave(m.id));
    if(rejectSave) {state.pending.delete(m.id);w.Tablet.receive({callback:'gespeichert',payload:{id:m.id,ok:false,session,expectedRevision:m.revision,revision}});return;}
    disk=JSON.parse(m.text);revision=webcrypto.randomUUID();
    w.Tablet.receive({callback:'gespeichert',payload:{id:m.id,ok:true,session,expectedRevision:m.revision,revision}});
    assert.ok(!w.MagnolieTabletActions.currentSave(m.id),'Host ACK not consumed');
    state.acks.push({phase:state.pending.get(m.id),matches:same(disk,state.model)});
    state.pending.delete(m.id);settled();}
  },0)}};
  for(const script of w.document.querySelectorAll('script[src]'))w.eval(fs.readFileSync(path.join(web,script.getAttribute('src')),'utf8'));

   observations.set(dom,state);
   try {await bounded(ready,'tablet_loaded / ready / pending ACK');}
   catch(error){w.close();throw error;}
   w.MagnolieI18n.setLocale('en');
  w.eval(fs.readFileSync(path.join(repository,'port-adapters/tests/domain-scenarios.js'),'utf8'));
  w.eval(fs.readFileSync(path.join(repository,'port-adapters/tests/domain-batch.js'),'utf8'));return dom;
 }

 const all=JSON.parse(fs.readFileSync('magnolie-organizer-android-tablet/app/src/test/resources/calendar-import-v2.0.30.json','utf8')).cases;
 const records=all.filter(x=>x.name==='caldav-series-resource');
 assert.equal(records.length,1);
 const decode=records[0].importExpected.termine[1];
 assert.equal(decode.icsRoundtrip[0],'RECURRENCE-ID;TZID=Europe/Berlin:20261102T100000');
 const preparedScript="\n            (() => {\n                const T = OrganizerTest;\n                const book = T.normalisiere(T.normalisiere({...T.leereDaten(), termine:[$imported], aufgaben:[{\n                    id:'repair-confirmed-task', titel:'Confirmed repair task', vonTermin:'repair-redundant-appointment', angelegt:100,\n                }]}));\n                Tablet.validateImport(JSON.stringify(book));\n                const retained = JSON.parse(JSON.stringify(book.termine[0]));\n                retained.id = 'repair-original-appointment';\n                retained.uid = '$retainedUid';\n                retained.aufgaben = [];\n                if ($sameUid) book.termine.unshift(retained);\n                else book.termine.push(retained);\n                return book;\n            })()\n        ";
 for(const sameUid of [false,true]){
   disk=null;
   const first=await open();
   const imported=clone(decode);
   assert.equal(imported.uid,'caldav-series-1-magnolie-instanz-1201680171431eb3');
   imported.id='repair-redundant-appointment';
   imported.aufgaben=['repair-confirmed-task'];
   if(sameUid)imported.futureCalendarRepair={keep:'synthetic opaque field'};
   const retainedUid=sameUid?imported.uid:'caldav-series-1-magnolie-instanz-7f5e24178d89f683';
   const prepared=clone(first.window.eval(preparedScript.replace('$imported',JSON.stringify(imported))
     .replace('$sameUid',String(sameUid)).replace('$retainedUid',retainedUid)));
   const rows=b=>clone({termine:b.termine,aufgaben:b.aufgaben});
   const normalized=first.window.Tablet.validateImport(JSON.stringify(prepared));
   assert.equal(normalized.termine.length,2);
   assert.deepEqual(normalized.termine.map(t=>t.id).join('/'),prepared.termine.map(t=>t.id).join('/'));
   assert.ok(normalized.termine.every(t=>same(clone(t.icsRoundtrip),decode.icsRoundtrip)));
   assert.equal(new Set(normalized.termine.map(t=>t.uid)).size,sameUid?1:2);
   assert.equal(new Set(normalized.termine.map(t=>t.id)).size,2);
   assert.ok(same(rows(normalized),rows(prepared)),'normalization changed rows');
   const bad=clone(prepared);bad.termine[0].datum='invalid';
   assert.throws(()=>first.window.Tablet.validateImport(JSON.stringify(bad)));
   first.window.close();disk=clone(prepared);
   const reopened=await open();
   const observed=observations.get(reopened);
   assert.ok(same(rows(observed.model),rows(prepared)),'decline changed rows');
   assert.ok(same(rows(disk),rows(prepared)),'automatic save changed rows');
   assert.equal(observed.pending.size,0);
   assert.equal(observed.model.aufgaben[0].vonTermin,'repair-redundant-appointment');
   assert.ok(observed.acks.every(x=>x.phase==='ready' && x.matches));
   process.stdout.write(`PAIR465 sameUid=${sameUid} rows=2 link=true readyAcks=${observed.acks.length} malformedRejected=true\n`);
   reopened.window.close();
 }
 assert.equal(errors.length,0);
};
module.exports({web:process.argv[2]}).catch(e=>{process.stderr.write(String(e.name)+' '+String(e.stack).split('\n').filter(x=>x.trim().startsWith('at ')).slice(0,4).join(' ')+'\n');process.exitCode=1;});
