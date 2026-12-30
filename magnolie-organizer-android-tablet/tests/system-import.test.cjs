'use strict';
// Real generated organizer + synthetic Android provider/SaveACK. Refs #791/#682/#799/#800.
// This exercises the actual UI and core; it is not Android permission/provider proof.
const assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {webcrypto}=require('node:crypto');
const {JSDOM,VirtualConsole}=require('jsdom');
const root=path.resolve(__dirname,'..'),web=path.join(root,'app/build/generated/projection/assets/web');
const read=name=>fs.readFileSync(path.join(web,name),'utf8');
const wait=()=>new Promise(resolve=>setTimeout(resolve,40));
const contactsSource='android-contacts:'+'a'.repeat(64),eventsSource='android-events:'+'b'.repeat(64);
let checks=0;
function check(value,label){assert.ok(value,label);checks++;console.log('PASS '+label);}
(async()=>{
  const errors=[],vc=new VirtualConsole();vc.on('jsdomError',error=>errors.push(String(error)));
  const dom=new JSDOM(read('index.html'),{url:'https://appassets.androidplatform.net/assets/web/index.html',
    runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:vc});
  const w=dom.window,session=webcrypto.randomUUID();let revision=webcrypto.randomUUID(),disk=null,failSave=false,holdSave=false;
  const messages=[],saves=[];let permissions={contacts:'authorized',events:'authorized'}, allSources=false;
  const secondSource='android-contacts:'+'9'.repeat(64);
  w.TextEncoder=TextEncoder;w.TextDecoder=TextDecoder;Object.defineProperty(w,'crypto',{value:webcrypto});
  w.Element.prototype.getAnimations=()=>[];
  const reply=(callback,payload)=>w.Tablet.receive({callback,payload});
  let resolveAck,rejectAck;
  const firstAck=new Promise((resolve,reject)=>{resolveAck=resolve;rejectAck=reject;});
  function startupError(reason){
    const counts=['bereit','tablet_loaded','speichern'].map(cmd=>cmd+'='+messages.filter(m=>m.cmd===cmd).length);
    return Error('First SaveACK '+reason+'; '+counts.join(' ')+' jsdomErrors='+errors.length);
  }
  function acknowledge(m,ok=true){
    if(ok){disk=JSON.parse(m.text);revision=webcrypto.randomUUID();}
    reply('gespeichert',{id:m.id,ok,session,expectedRevision:m.revision,revision});
  }
  function sources(extra={}){return {...extra,verfuegbar:true,buchOk:true,permissions:{...permissions},
    systemImportImplemented:{contacts:true,events:'instances-window'},
    kalender:[{uid:eventsSource,name:'Local calendar',art:'android-events'}],
    adressbuecher:[{uid:contactsSource,name:'Local contacts',art:'android-contacts'},
      ...(allSources ? [{uid:secondSource,name:'Second contact account',art:'android-contacts'}] : [])]};}
  w.TabletNative={postMessage(text){const m=JSON.parse(text);messages.push(m);setTimeout(()=>{
    if(!w.document)return;
    if(m.cmd==='bereit')reply('init',{daten:disk,session,revision});
    if(m.cmd==='tablet_loaded')reply('ready',{session,revision});
    if(m.cmd==='speichern'){
      try {
        assert.equal(m.session,session);assert.equal(m.revision,revision);
        if(resolveAck)assert.ok(w.MagnolieTabletActions.currentSave(m.id));
        if(holdSave)saves.push(m);else acknowledge(m,!failSave);
        if(resolveAck && !holdSave && !failSave){
          assert.ok(!w.MagnolieTabletActions.currentSave(m.id));
          resolveAck();resolveAck=null;
        }
      } catch(error){
        if(!resolveAck)throw error;
        rejectAck(startupError('dispatch failed'));
      }
    }
    if(m.cmd==='eds_status')reply('edsStatus',sources({requestId:m.requestId}));
    if(m.cmd==='baum_briefkasten_status')reply('baumBriefkastenStatus',{kontoArt:'nextcloud',davAktiv:false,briefkastenAktiv:false,
      url:'',benutzer:'',kennwortVorhanden:false,revision:'f'.repeat(64),zustand:'disabled',fehler:''});
  },0);}};
  for(const name of ['normative-timezones.js','beta-i18n.js','tablet.js','i18n.js','i18n-active.js','i18n-start.js',
    'mcp-protocol.js',...(fs.existsSync(path.join(web,'appearance.js'))?['appearance.js']:[]),'anwendung.js'])w.eval(read(name));
  try {
    const deadline=setTimeout(()=>rejectAck(startupError('timeout (5s)')),5000);
    try {await firstAck;} finally {clearTimeout(deadline);}
    const T=w.OrganizerTest;
    check(!!disk,'generated UI initialization and first synthetic native SaveACK complete');
    T.daten().einstellungen.regional.timeZone='Europe/Berlin';
    T.daten().notizen.push({id:'kept-note',titel:'Keep',text:'Unrelated text',notizbuchId:T.daten().notizbuecher[0].id,anhaenge:[]});
    T.speichereJetzt();await wait();
    T.oeffneEinstellungen();await wait();w.document.getElementById('einst-tab-sync').click();await wait();await wait();
    check(w.document.getElementById('einst-tab-baum').hidden,'tablet setup omits Notes/KDE pairing tab');
    check(messages.every(m=>m.cmd!=='android_systemzugriff' && m.cmd!=='android_systemimport'),'startup and discovery do not read record bodies or prompt for permission');
    for (const kind of ['contacts','events']) {
      const source=w.document.getElementById('tablet-system-source-'+kind);
      check(source.querySelectorAll('input[type=radio]').length===1 && !source.querySelector('input:checked') &&
        w.document.getElementById('tablet-system-import-'+kind).disabled,
        kind+' shows an inline single-choice list and waits for an explicit source selection');
    }
    const permissionMark=messages.length;
    for (const kind of ['contacts','events']) {
      const access=()=>w.document.getElementById('tablet-system-access-'+kind);
      const label=access().textContent;
      for (const state of ['not_granted','unavailable','authorized']) {
        permissions[kind]=state;reply('edsStatus',sources());await wait();
        const button=access(),row=button.parentElement,description=row.querySelector('span');
        const granted=state==='authorized';
        const expected=state==='not_granted' ? w.Tablet.systemText('permissionHelp') : w.MagnolieI18n.gettext('Unavailable');
        check(button.textContent===label && button.disabled===granted &&
          w.document.getElementById('tablet-system-source-'+kind).disabled===!granted &&
          (granted ? !description && !button.hasAttribute('aria-describedby') :
            description && description.textContent.trim()===expected &&
            w.document.getElementById(button.getAttribute('aria-describedby'))===description &&
            w.document.getElementById('tablet-system-import-'+kind).disabled),
          kind+' '+state+' keeps the access label, control states and matching description');
      }
    }
    check(messages.length===permissionMark,'permission updates send no automatic command or save');
    function select(kind){
      const value=kind==='contacts'?contactsSource:eventsSource;
      w.document.querySelector('#tablet-system-source-'+kind+' input[value="'+value+'"]').click();
    }
    async function start(kind='contacts'){
      select(kind);const count=messages.filter(m=>m.cmd==='android_systemimport').length;
      w.document.getElementById('tablet-system-import-'+kind).click();await wait();await wait();
      const requests=messages.filter(m=>m.cmd==='android_systemimport');assert.equal(requests.length,count+1);
      return requests.at(-1);
    }
    function contact(letter='c',name='Ada') {const recordId='android-contact:'+letter.repeat(64);return {recordId,
      identityKind:'source-id',rowBinding:'android-contact-row:'+letter.repeat(64),data:{uid:recordId,
      anzeigename:name,vorname:name,nachname:'Example',firma:'',notiz:'Preserved note',sync:false,
      telefone:[{wert:'+4930123456',typen:['WORK']}],emailEintraege:[{wert:'ada@example.test',typen:['WORK']}],
      anschriften:[],geburtstag:'--02-29'}};}
    function result(request,records,extra={}) {return {...request,kind:request.art,ok:true,complete:true,identitySchema:2,
      scope:request.art==='contacts'?'source-contacts':'calendar-instances-window',records,...extra};}
    let request=await start(),before=JSON.stringify(disk),c=contact();
    holdSave=true;reply('androidSystemImport',result(request,[c]));await wait();await wait();
    check(JSON.stringify(disk)===before && saves.length===1,'provider completion does not claim durable success before native SaveACK');
    check(!w.document.getElementById('tablet-status').textContent.startsWith('Imported:'),'no import success while SaveACK is pending');
    acknowledge(saves.shift());holdSave=false;await wait();
    check(disk.kontakte.length===1 && disk.kontakte[0].vorname==='Ada' && disk.kontakte[0].geburtstag==='--02-29','contact content and unknown birthday year survive canonical normalization and save');
    check(disk.kontakte[0].sync===false && Object.keys(disk.kontakte[0].syncQuellen).length===0,'import grants no provider-write or sync authority');
    check(disk.notizen[0].text==='Unrelated text','unrelated notes remain unchanged');
    const reopened=w.Tablet.validateImport(JSON.stringify(disk));
    check(reopened.kontakte[0].uid===c.recordId && reopened.kontakte[0].androidSystemImport.recordId===c.recordId,'copy identity survives validated book reopen');
    check(reopened.kontakte[0].androidSystemImport.schema===2 && reopened.kontakte[0].androidSystemImport.identityKind==='source-id' &&
      reopened.kontakte[0].androidSystemImport.rowBinding===c.rowBinding,'stable contact identity metadata survives canonical save and reopen');
    check(reopened.jahrestage.length===1 && reopened.jahrestage[0].kontaktId===c.recordId &&
      T.normalisiere(reopened).jahrestage.length===1,'derived contact birthday remains stable across consecutive reopens');
    const api={empty:T.leereDaten,normalize:T.normalisiere,projectEvent:w.MagnolieTabletActions.systemEvent};
    const pureRequest={cmd:'android_systemimport',art:'contacts',sourceUid:contactsSource,requestId:'pure',session,revision};
    const countryBook=T.leereDaten();countryBook.einstellungen.regional.homeCountry='US';
    const twoPhones=contact('a','Distinct numbers');twoPhones.data.telefone=[{wert:'2025550100',typen:['HOME']},{wert:'+492025550100',typen:['HOME']}];
    const phonePlan=w.TabletSystemImport.prepare(result(pureRequest,[twoPhones]),pureRequest,countryBook,api);
    check(phonePlan.rows[0].telefone.length===2,'new contact normalization uses the existing home country instead of a default');
    const conflictBook=T.leereDaten();conflictBook.jahrestage.push({id:'manual-birthday',uid:'',name:'Ada Example',datum:'--12-01',kontaktId:'',typ:'birthday'});
    const conflictBefore=JSON.stringify(conflictBook);
    assert.throws(()=>w.TabletSystemImport.prepare(result(pureRequest,[c]),pureRequest,conflictBook,api),/existing_record_conflict|unstable_reopen/);
    check(JSON.stringify(conflictBook)===conflictBefore,'ambiguous existing birthday is rejected without linking or folding old entries');
    const stableBook=JSON.parse(JSON.stringify(reopened));stableBook.kontakte[0].notiz='Local identity copy';
    const reassigned=contact();reassigned.rowBinding='android-contact-row:'+'9'.repeat(64);
    let stablePlan=w.TabletSystemImport.prepare(result(pureRequest,[reassigned]),pureRequest,stableBook,api);
    check(stablePlan.added===0 && stablePlan.skipped===1 && stableBook.kontakte[0].notiz==='Local identity copy',
      'same provider contact with a reassigned local row keeps the existing local copy');
    const newPerson=contact('f','Different person');newPerson.rowBinding=c.rowBinding;
    const stableBefore=JSON.stringify(stableBook);
    assert.throws(()=>w.TabletSystemImport.prepare(result(pureRequest,[newPerson]),pureRequest,stableBook,api),/identity_conflict/);
    check(JSON.stringify(stableBook)===stableBefore,'new identity on a previously copied provider row rejects without replacing another person');
    const fallbackBook=JSON.parse(JSON.stringify(stableBook));fallbackBook.kontakte[0].androidSystemImport.identityKind='device-raw-id';
    assert.throws(()=>w.TabletSystemImport.prepare(result(pureRequest,[newPerson]),pureRequest,fallbackBook,api),/identity_conflict/);
    check(fallbackBook.kontakte.length===1,'local fallback gaining a different source identity is not silently merged');
    const legacyBook=JSON.parse(JSON.stringify(stableBook));legacyBook.kontakte[0].androidSystemImport.schema=1;
    assert.throws(()=>w.TabletSystemImport.prepare(result(pureRequest,[contact('f')]),pureRequest,legacyBook,api),/legacy_identity_conflict/);
    check(legacyBook.kontakte.length===1,'experimental contact copies without a stable identity require review before new copies');
    const emptyLegacyPlan=w.TabletSystemImport.prepare(result(pureRequest,[]),pureRequest,legacyBook,api);
    check(emptyLegacyPlan.added===0 && emptyLegacyPlan.skipped===0,'an empty source result does not invent a legacy identity conflict');
    const otherSourceBook=JSON.parse(JSON.stringify(legacyBook));otherSourceBook.kontakte[0].androidSystemImport.sourceUid='android-contacts:'+'8'.repeat(64);
    check(w.TabletSystemImport.prepare(result(pureRequest,[contact('f','Other')]),pureRequest,otherSourceBook,api).added===1,
      'legacy copies from another source do not block the selected source');
    for(const [label,change] of [
      ['missing row binding',{rowBinding:undefined}],['unknown identity kind',{identityKind:'guessed-name'}]
    ]){
      assert.throws(()=>w.TabletSystemImport.prepare(result(pureRequest,[{...contact('f'),...change}]),pureRequest,T.leereDaten(),api),/invalid_identity/);
      check(true,label+' cannot authorize a contact copy');
    }
    const duplicateRow=contact('f','Duplicate row');duplicateRow.rowBinding=c.rowBinding;
    assert.throws(()=>w.TabletSystemImport.prepare(result(pureRequest,[c,duplicateRow]),pureRequest,T.leereDaten(),api),/identity_conflict/);
    check(true,'two payload identities cannot claim the same local provider row');
    assert.throws(()=>w.TabletSystemImport.prepare(result(pureRequest,[c],{identitySchema:1}),pureRequest,T.leereDaten(),api),/invalid_identity/);
    check(true,'obsolete native identity schema is rejected');
    T.daten().kontakte[0].notiz='Locally edited';T.speichereJetzt();await wait();
    request=await start();reply('androidSystemImport',result(request,[contact('c','Changed remotely')]));await wait();await wait();
    check(disk.kontakte.length===1 && disk.kontakte[0].vorname==='Ada' && disk.kontakte[0].notiz==='Locally edited','repeated import skips existing identities and preserves local edits');
    request=await start();before=JSON.stringify(disk);reply('androidSystemImport',result(request,[newPerson]));await wait();await wait();
    check(JSON.stringify(disk)===before && w.document.querySelector('#tablet-system-access #tablet-system-status')?.textContent===w.TabletSystemStrings.en.identityConflict,
      'identity conflict renders inside the import section and leaves the complete saved book unchanged');
    for(const [label,change] of [
      ['partial result',{complete:false}],['wrong source',{sourceUid:eventsSource}],['duplicate record',{records:[contact('d'),contact('d')]}],
      ['provider failure',{ok:false,errorCode:'permission_required'}],['invalid sync grant',{records:[{...contact('d'),data:{...contact('d').data,sync:true}}]}]
    ]){
      request=await start();before=JSON.stringify(disk);reply('androidSystemImport',result(request,[contact('d')],change));await wait();await wait();
      check(JSON.stringify(disk)===before,label+' changes no saved data');
    }
    request=await start();before=JSON.stringify(disk);
    reply('androidSystemImport',result(request,[contact('d')],{requestId:'unrelated'}));await wait();
    check(JSON.stringify(disk)===before,'unrelated request callback is ignored');
    T.daten().notizen[0].text='Concurrent edit';T.speichereJetzt();await wait();before=JSON.stringify(disk);
    reply('androidSystemImport',result(request,[contact('d')]));await wait();await wait();
    check(JSON.stringify(disk)===before,'old native revision cannot overwrite a newer book');
    async function cancelRead(read, row) {
      const mark=messages.length, saved=JSON.stringify(disk), live=JSON.stringify(T.daten());
      const cancel=w.document.getElementById('tablet-system-import-cancel');
      assert.ok(cancel && !cancel.disabled);cancel.click();
      assert.deepEqual(messages.slice(mark).filter(m=>m.cmd==='android_systemimport_cancel'),
        [{cmd:'android_systemimport_cancel',requestId:read.requestId,readRevision:read.revision,session,revision}]);
      reply('androidSystemImport',result(read,[row]));await wait();await wait();
      check(JSON.stringify(disk)===saved && JSON.stringify(T.daten())===live &&
        !messages.slice(mark).some(m=>m.cmd==='speichern' || m.cmd==='android_systemimport'),
        read.art+' cancellation fences late success, follow-up reads and saves');
    }
    await cancelRead(await start(),contact('d'));
    permissions.contacts='not_granted';reply('edsStatus',sources());await wait();
    check(w.document.getElementById('tablet-system-import-contacts').disabled,'revoked contact permission disables the import control');
    permissions.contacts='authorized';reply('edsStatus',sources());await wait();
    w.document.getElementById('tablet-system-from').value='2030-03-31';w.document.getElementById('tablet-system-from').dispatchEvent(new w.Event('change'));
    w.document.getElementById('tablet-system-to').value='2030-03-31';w.document.getElementById('tablet-system-to').dispatchEvent(new w.Event('change'));
    request=await start('events');
    check(request.to-request.from===23*3600000,'calendar date window follows the book time zone across DST');
    const eventId='android-event:'+'e'.repeat(64),event={recordId:eventId,identityKind:'single-event',data:{uid:eventId,titel:'Android event',notiz:'Exact instant',ort:'',
      datum:'2030-03-31',zeit:'09:00',endDatum:'',endZeit:'10:00',icsAnzeigeZeitzone:'UTC',
      icsRoundtrip:['DTSTART:20300331T090000Z','DTEND:20300331T100000Z'],wiederholung:{art:'none',bis:''},
      sync:false,standardErinnerung:false,icsEndeFehlt:false,icsNullDauer:false}};
    await cancelRead(request,event);
    request=await start('events');
    reply('androidSystemImport',result(request,[event]));await wait();await wait();
    check(disk.termine.length===1 && disk.termine[0].zeit==='11:00' && disk.termine[0].icsAnzeigeZeitzone==='Europe/Berlin','UTC provider instant displays in the organizer time zone');
    check(disk.termine[0].icsRoundtrip.includes('DTSTART:20300331T090000Z') && disk.termine[0].wiederholung.art==='none','original instant survives without invented recurrence rules');
    check(disk.termine[0].androidSystemImport.schema===2 && disk.termine[0].androidSystemImport.identityKind==='single-event',
      'calendar copy persists the exact native identity contract');
    // #791: count JSON round trips of the populated originals, excluding stringify-only guards.
    function checkCopies(req,record,field,nested){
      const book=T.leereDaten();
      for(const key of ['einstellungen','kontakte','termine','jahrestage'])
        book[key]=JSON.parse(JSON.stringify(disk[key]));
      const original=JSON.stringify(book),input=JSON.stringify(record);
      const rows=JSON.stringify(book[field]),dates=JSON.stringify(book.jahrestage);
      assert.ok(book[field].length && book.jahrestage.length);
      const books=[],parse=w.JSON.parse;
      let rowCopies=0,dateCopies=0,plan;
      try {
        w.JSON.parse=function(text,...args){
          const value=parse(text,...args);
          if(text===original)books.push(value);
          if(text===rows)rowCopies++;
          if(text===dates)dateCopies++;
          return value;
        };
        plan=w.TabletSystemImport.prepare(result(req,[record]),req,book,api);
      } finally {w.JSON.parse=parse;}
      // Only the contact normalization candidate needs separate copies of both arrays.
      const contacts=field==='kontakte',expected=contacts?1:0;
      assert.deepEqual([rowCopies,dateCopies],[expected,expected],field+' standalone copies');
      assert.equal(books.length,2,field+' proposal and baseline');
      const proposed=books.find(b=>b[field].length===book[field].length+1);
      assert.ok(proposed && plan.added===1 && plan.rows[0].id===record.recordId);
      assert.equal(plan.anniversaries.length,expected);
      if(contacts)assert.equal(plan.anniversaries[0].kontaktId,record.recordId);
      assert.equal(JSON.stringify(proposed),JSON.stringify({...book,
        [field]:book[field].concat(plan.rows),jahrestage:book.jahrestage.concat(plan.anniversaries)}));
      proposed[field][0][nested].length=0;
      proposed.jahrestage[0].kontaktId='changed';
      plan.rows[0][nested].length=0;
      assert.equal(JSON.stringify(record),input);
      check(JSON.stringify(book)===original,field+' proposal preserves data and isolates nested edits');
    }
    checkCopies(pureRequest,contact('d','Berta'),'kontakte','telefone');
    const nextId='android-event:'+'f'.repeat(64);
    checkCopies(request,{...event,recordId:nextId,data:{...event.data,uid:nextId,titel:'Second event'}},
      'termine','icsRoundtrip');
    const movedEvent=JSON.parse(JSON.stringify(event));movedEvent.data.zeit='12:00';movedEvent.data.endZeit='13:00';
    movedEvent.data.icsRoundtrip=['DTSTART:20300331T120000Z','DTEND:20300331T130000Z'];
    request=await start('events');reply('androidSystemImport',result(request,[movedEvent]));await wait();await wait();
    check(disk.termine.length===1 && disk.termine[0].zeit==='11:00','rescheduled provider event with the same identity does not add or overwrite the local copy');
    const oldEventBook=JSON.parse(JSON.stringify(disk));oldEventBook.termine[0].androidSystemImport.schema=1;
    assert.throws(()=>w.TabletSystemImport.prepare(result(request,[movedEvent]),request,oldEventBook,api),/legacy_identity_conflict/);
    check(oldEventBook.termine.length===1,'old experimental calendar identities are not heuristically migrated');
    request=await start('contacts');before=JSON.stringify(disk);failSave=true;
    reply('androidSystemImport',result(request,[contact('d')]));await wait();await wait();
    check(JSON.stringify(disk)===before && !w.document.getElementById('tablet-status').textContent.startsWith('Imported:'),'failed native save never reports import success');
    failSave=false;T.speichereJetzt();await wait();
    check(disk.kontakte.length===2,'unsaved complete copy remains available for an explicit save retry');
    const social={cmd:'sozial',dienst:'custom',wert:'https://example.test/file%20name.pdf',aktionArt:'url',
      aktionZiel:'https://example.test/file%20name.pdf',land:'DE'};
    w.webkit.messageHandlers.bridge.postMessage(JSON.stringify(social));await wait();await wait();
    const launch=messages.findLast(m=>m.cmd==='sozial');
    check(launch && launch.wert===social.wert && launch.session===session && launch.revision===revision,'explicit attachment action reaches native unchanged after a durable save guard');
    reply('externalAttachmentResult',{requestId:launch.requestId,session,revision,ok:false,reason:'attachment_not_saved'});await wait();
    check(w.document.getElementById('tablet-status').textContent==='Unavailable','native rejection of an unsaved attachment stays visible');
    assert.throws(()=>w.webkit.messageHandlers.bridge.postMessage(JSON.stringify({...social,dienst:'email'})));
    check(!messages.some(m=>m.cmd==='sozial'&&m.dienst==='email'),'attachment path does not enable other communication commands');
    allSources=true;
    w.document.getElementById('tablet-system-refresh').click();await wait();await wait();
    const additional=contact('1','Hedy'); delete additional.data.geburtstag;
    additional.data.anschriften=[{typen:['HOME'],strasse:'Musterweg 1',plz:'12345',ort:'Musterstadt',land:'Deutschland'}];
    async function readAll() {
      const count=messages.filter(m=>m.cmd==='android_systemimport').length;
      w.document.getElementById('tablet-system-import-all-contacts').click();await wait();await wait();
      const first=messages.filter(m=>m.cmd==='android_systemimport');
      assert.equal(first.length,count+1);assert.equal(first.at(-1).sourceUid,contactsSource);
      reply('androidSystemImport',result(first.at(-1),[c]));await wait();
      const next=messages.filter(m=>m.cmd==='android_systemimport');
      assert.equal(next.length,count+2);assert.equal(next.at(-1).sourceUid,secondSource);
      return next.at(-1);
    }
    before=JSON.stringify(disk);
    await cancelRead(await readAll(),additional);
    request=await readAll();
    check(JSON.stringify(disk)===before && T.daten().kontakte.length===2,'all-contact import waits for each account before changing the book');
    reply('androidSystemImport',result(request,[additional],{ok:false,errorCode:'permission_required'}));await wait();await wait();
    check(JSON.stringify(disk)===before && T.daten().kontakte.length===2,'denial on a later account leaves no partial import');
    request=await readAll();reply('androidSystemImport',result(request,[additional]));await wait();await wait();
    check(disk.kontakte.length===3 && disk.kontakte[0].notiz==='Locally edited' &&
      disk.kontakte.find(row=>row.id===additional.recordId).androidSystemImport.sourceUid===secondSource,
      'one all-contact action skips existing identities and saves the second account with its own provenance');
    // #791: a late success for A must not complete, save or displace its replacement B.
    async function restart(kind, stale, fresh, field) {
      const first=await start(kind), mark=messages.length;
      const saved=JSON.stringify(disk), live=JSON.stringify(T.daten());
      const oldButton=w.document.getElementById('tablet-system-import-cancel');
      oldButton.click();
      const next=await start(kind);
      assert.notEqual(first.requestId,next.requestId);
      assert.deepEqual({...first,requestId:next.requestId},next);
      const current=w.document.getElementById('tablet-system-import-cancel');
      oldButton.click();
      reply('androidSystemImport',result(first,[stale]));await wait();await wait();
      const sent=cmd=>messages.slice(mark).filter(m=>m.cmd===cmd);
      assert.deepEqual(sent('android_systemimport_cancel').map(m=>m.requestId),[first.requestId]);
      check(current && !current.disabled && current===w.document.getElementById('tablet-system-import-cancel') &&
        sent('speichern').length===0 && JSON.stringify(disk)===saved && JSON.stringify(T.daten())===live,
        kind+' restart ignores stale click and late success while replacement is reading');
      reply('androidSystemImport',result(next,[fresh]));await wait();await wait();
      const ids=disk[field].map(row=>row.uid);
      check(sent('speichern').length===1 && sent('android_systemimport').length===1 &&
        !ids.includes(stale.recordId) && ids.includes(fresh.recordId) &&
        !w.document.getElementById('tablet-system-import-cancel'),kind+' restart commits only the replacement');
    }
    const testContact=letter=>{
      const row=contact(letter,'Fixture '+letter);
      delete row.data.geburtstag;
      return row;
    };
    const testEvent=letter=>{
      const recordId='android-event:'+letter.repeat(64);
      return {...event,recordId,data:{...event.data,uid:recordId,titel:'Fixture '+letter}};
    };
    await restart('contacts',testContact('7'),testContact('8'),'kontakte');
    await restart('events',testEvent('7'),testEvent('8'),'termine');
    w.document.getElementById('einst-tab-adressen').click();await wait();
    const choose=w.document.getElementById('tablet-choose-contact-address');
    const option=[...choose.options].find(entry=>entry.textContent.includes('Musterweg 1'));
    choose.value=option.value;choose.dispatchEvent(new w.Event('change',{bubbles:true}));
    check(T.daten().einstellungen.adressen.absender.includes('Musterweg 1\n12345 Musterstadt') &&
      !w.document.getElementById('einst-seite-adressen').textContent.includes('LibreOffice'),
      'an imported contact can supply the own address and the settings omit LibreOffice');
    check(errors.length===0,'no uncaught generated-UI errors');
    console.log(checks+' Android copy, address and attachment integration checks passed; synthetic provider and storage, no Android runtime.');
  } finally {dom.window.close();}
})().catch(error=>{console.error(error);process.exitCode=1;});
