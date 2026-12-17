const assert=require('node:assert/strict'), fs=require('node:fs'), path=require('node:path');
const {JSDOM,VirtualConsole}=require('jsdom');
const {webcrypto}=require('node:crypto');
const root=path.resolve(__dirname,'..'), web=path.join(root,'app/build/generated/projection/assets/web');
const read=f=>fs.readFileSync(path.join(web,f),'utf8');
const tick=()=>new Promise(r=>setTimeout(r,30));
(async()=>{
  const errors=[], console=new VirtualConsole(); console.on('jsdomError',e=>errors.push(e));
  const dom=new JSDOM(read('index.html'),{url:'https://appassets.androidplatform.net/assets/web/index.html',
    runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:console});
  const w=dom.window; w.TextEncoder=TextEncoder; w.TextDecoder=TextDecoder;
  Object.defineProperty(w,'crypto',{value:webcrypto}); w.Element.prototype.getAnimations=()=>[];
  const session=webcrypto.randomUUID(); let revision=webcrypto.randomUUID(), savedAlarms;
  w.TabletNative={postMessage(text){const m=JSON.parse(text); setTimeout(()=>{
    if(m.cmd==='bereit') w.Tablet.receive({callback:'init',payload:{daten:null,session,revision}});
    if(m.cmd==='tablet_loaded') w.Tablet.receive({callback:'ready',payload:{session,revision}});
    if(m.cmd==='speichern') {
      savedAlarms=m.alarms;
      assert.equal(m.session,session); assert.equal(m.revision,revision); revision=webcrypto.randomUUID();
      w.Tablet.receive({callback:'gespeichert',payload:{id:m.id,ok:true,session,expectedRevision:m.revision,revision}});
    }
  },0);}};
  try {
    for(const f of ['normative-timezones.js','beta-i18n.js','tablet.js','i18n.js','i18n-active.js','i18n-start.js','anwendung.js']) w.eval(read(f));
    await tick(); await tick();
    const T=w.OrganizerTest, d=w.document;
    require('../../port-adapters/tests/school-holiday-sources.cjs')(T, 'tablet');
    T.daten().einstellungen.regional.timeZone='UTC';
    w.MagnolieI18n.setLocale('en'); await T.wechsel('aufgaben');
    const set=(selector,value)=>{const el=d.querySelector(selector); assert.ok(el,selector); el.value=value; el.dispatchEvent(new w.Event('input',{bubbles:true}));};
    set('#aufgabe-titel','A3 editor task');
    T.setzeDatumswert(d.querySelector('#aufgabe-faellig-zeile input'),'2030-05-10');
    d.querySelector('#aufgabe-faellig-zeile').dispatchEvent(new w.MouseEvent('contextmenu',{bubbles:true,cancelable:true}));
    const mode=[...d.querySelectorAll('#vorschlags-menue button')].find(b=>b.textContent==='Due on / Time');
    assert.ok(mode,'actual editor due-time mode'); mode.click();
    set('#aufgabe-faellig-zeit-zeile input','10:00');
    set('#aufgabe-individuelle-erinnerung','1 day before');
    d.querySelector('#aufgabe-erinnern').checked=false;
    const add=[...d.querySelectorAll('#inhalt-rechts button')].find(b=>b.textContent==='Add');
    assert.ok(add); add.click(); await tick();
    const task=T.daten().aufgaben.find(t=>t.titel==='A3 editor task');
    assert.ok(task); assert.equal(task.erinnern,false); assert.equal(task.individuelleErinnerungTage,1);
    global.console.log('Actual editor output:',JSON.stringify(task));
    const cases=[];
    const project=(name,record,zone,expected)=>{
      T.daten().aufgaben=[record]; T.daten().einstellungen.regional.timeZone=zone;
      const result=w.Tablet.alarms().filter(a=>a.section==='aufgaben');
      assert.deepEqual(Array.from(result,a=>new Date(a.at).toISOString()),expected,name);
      assert.equal(new Set(result.map(a=>a.id)).size,result.length,name+' separate IDs');
      cases.push({name,task:JSON.parse(JSON.stringify(record)),zone,alarms:JSON.parse(JSON.stringify(result))});
      global.console.log('PASS '+name); return result;
    };
    const alarms=project('editor early-only UTC',task,'UTC',['2030-05-09T10:00:00.000Z']);
    assert.equal(alarms.length,1,'early-only editor task needs an alarm');
    assert.equal(alarms[0].at,Date.parse('2030-05-09T10:00:00Z'));
    // Edit the same actual source-generated record through the visible form, not a reduced fixture.
    async function edit(days,due) {
      const row=d.querySelector('#inhalt-links .zeilen-aktion'); assert.ok(row); row.click(); await tick();
      set('#aufgabe-individuelle-erinnerung',days ? '1 day before' : '');
      d.querySelector('#aufgabe-erinnern').checked=due;
      const save=[...d.querySelectorAll('#inhalt-rechts button')].find(b=>b.textContent==='Save changes');
      assert.ok(save); save.click(); await tick();
      return JSON.parse(JSON.stringify(T.daten().aufgaben.find(t=>t.id===task.id)));
    }
    const dueOnly=await edit(0,true);
    const dueResult=project('editor due-only UTC',dueOnly,'UTC',['2030-05-10T10:00:00.000Z']);
    assert.equal(dueResult[0].id,'aufgaben:'+dueOnly.id+':'+Date.parse('2030-05-10T10:00:00Z'),'existing due receipts remain valid');
    const combined=await edit(1,true);
    project('editor combined UTC',combined,'UTC',['2030-05-09T10:00:00.000Z','2030-05-10T10:00:00.000Z']);
    project('spring DST calendar day, not 24 hours',{...combined,faellig:'2026-03-29'},'Europe/Berlin',
      ['2026-03-28T09:00:00.000Z','2026-03-29T08:00:00.000Z']);
    project('autumn DST calendar day, not 24 hours',{...combined,faellig:'2026-10-25'},'Europe/Berlin',
      ['2026-10-24T08:00:00.000Z','2026-10-25T09:00:00.000Z']);
    project('source UTC wins over organizer timezone',{...combined,icsRoundtrip:['DUE:20300510T100000Z']},'Asia/Tokyo',
      ['2030-05-09T10:00:00.000Z','2030-05-10T10:00:00.000Z']);
    project('source TZID DST wins over organizer timezone',{...combined,faellig:'2026-03-29',
      icsRoundtrip:['DUE;TZID=Europe/Berlin:20260329T100000']},'America/New_York',
      ['2026-03-28T09:00:00.000Z','2026-03-29T08:00:00.000Z']);
    project('all-day default 08:00',{...combined,faelligZeit:''},'UTC',
      ['2030-05-09T08:00:00.000Z','2030-05-10T08:00:00.000Z']);
    project('done task',{...combined,erledigt:true},'UTC',[]);
    project('missing date',{...combined,faellig:''},'UTC',[]);
    project('invalid date',{...combined,faellig:'2030-02-30'},'UTC',[]);
    T.daten().einstellungen.erinnerung.an=false;
    project('global web opt-out',combined,'UTC',[]); T.daten().einstellungen.erinnerung.an=true;
    for(const [name,extra] of [
      ['structured recurrence',{wiederholung:{art:'weekly'}}],
      ['raw recurrence',{icsRoundtrip:['RRULE:FREQ=DAILY']}],
      ['malformed recurrence',{icsRoundtrip:['RRULE broken']}],
      ['EXRULE',{icsRoundtrip:['EXRULE:FREQ=DAILY']}],
      ['override',{icsRangeOverrides:[['RECURRENCE-ID:20300510T100000Z']]}],
      ['invalid DTSTART',{icsRoundtrip:['DTSTART:bad','DUE:20300510T100000Z']}],
      ['invalid DUE',{icsRoundtrip:['DUE:bad']}],
      ['unresolved timezone',{icsRoundtrip:['DUE;TZID=Not/AZone:20300510T100000']}],
      ['contradictory timezone',{icsRoundtrip:['DUE;TZID=Europe/Berlin:20300510T100000Z']}],
      ['DATE with time',{icsRoundtrip:['DUE;VALUE=DATE:20300510T100000']}],
      ['date with timezone',{icsRoundtrip:['DUE;TZID=Europe/Berlin;VALUE=DATE:20300510']}],
      ['duplicate DTSTART',{icsRoundtrip:['DTSTART:20300509T100000Z','DTSTART:20300509T110000Z','DUE:20300510T100000Z']}]
    ]) project('explicit unsupported '+name,{...combined,...extra},'UTC',[]);
    const block=(trigger,action='DISPLAY')=>['BEGIN:VALARM',`ACTION:${action}`,trigger,'END:VALARM'];
    const trigger='TRIGGER;VALUE=DATE-TIME:20300510T103017Z';
    const raw=[...block(trigger),...block(trigger),
      ...block('TRIGGER;VALUE=DATE-TIME:20300230T103017Z'),
      ...block('TRIGGER;VALUE=DATE-TIME:20300510T103019Z','EMAIL'),
      ...block('TRIGGER;VALUE=DATE-TIME;TZID=Europe/Berlin:20300510T103020Z'),
      ...block('TRIGGER;VALUE=DATE-TIME;RELATED=END:20300510T103021Z'),
      ...block('TRIGGER;VALUE=DATE-TIME:20300510T103022')];
    const data=T.daten();
    data.termine=T.normalisiere({termine:[
      {id:'absolute-event',titel:'Absolute event',datum:'2030-06-10',zeit:'09:00',
        icsRoundtrip:['RRULE:FREQ=DAILY',...raw]},
      {id:'cancelled-event',titel:'Cancelled event',datum:'2030-06-10',zeit:'09:00',
        icsRoundtrip:['STATUS:CANCELLED','RRULE:FREQ=DAILY',...raw]},
      {id:'disabled-event',titel:'Disabled event',datum:'2030-06-10',zeit:'09:00',
        icsRoundtrip:['RRULE:FREQ=DAILY',...raw],alarme:[]},
    ]}).termine;
    const taskAlarm={id:'absolute-task',titel:'Absolute task',icsRoundtrip:['CLASS:PUBLIC',...raw]};
    data.aufgaben=[taskAlarm,{...taskAlarm,id:'done-task',erledigt:true},
      {...taskAlarm,id:'cancelled-task',icsRoundtrip:['STATUS:CANCELLED',...raw]},
      {...taskAlarm,id:'private-task',icsRoundtrip:['CLASS:PRIVATE',...raw]},
      {...taskAlarm,id:'legacy-unclassified',icsRoundtrip:raw},
      {...taskAlarm,id:'occurrence-task',folge:true}];
    const exact=Date.parse('2030-05-10T10:30:17Z');
    const projected=JSON.parse(JSON.stringify(w.Tablet.alarms()));
    assert.deepEqual(projected.map(a=>[a.section,a.title,a.at,a.custom]),[
      ['kalender','Absolute event',exact,false],['aufgaben','Absolute task',exact,false],
      ['aufgaben','Task reminder',exact,false],
    ],'single UTC trigger per item even outside recurrence and without task due');
    savedAlarms=null;
    await new Promise((resolve,reject)=>w.MagnolieTabletActions.persist(resolve,reject));
    assert.deepEqual(savedAlarms,projected,'regular durable save passes exact alarms to native');
    cases.push({name:'absolute ICS alarms through document save',alarms:savedAlarms});
    data.einstellungen.erinnerung.an=false;
    assert.equal(w.Tablet.alarms().length,0,'disabled global reminders');
    data.einstellungen.erinnerung.an=true;
    data.einstellungen.erinnerung.vorlauf=0;
    data.termine=T.normalisiere({termine:[
      {id:'coincident-event',titel:'Coincident event',datum:'2030-05-10',zeit:'10:30',
        icsRoundtrip:block('TRIGGER;VALUE=DATE-TIME:20300510T103000Z')},
      {id:'other-event',titel:'Other event',datum:'2030-05-10',zeit:'10:30'},
    ]}).termine;
    data.aufgaben=[];
    const grouped=JSON.parse(JSON.stringify(w.Tablet.alarms()));
    assert.equal(grouped.filter(a=>a.at===Date.parse('2030-05-10T10:30:00Z')).length,2,
      'Same item and instant has one alarm; different items remain independent');
    savedAlarms=null;
    await new Promise((resolve,reject)=>w.MagnolieTabletActions.persist(resolve,reject));
     assert.deepEqual(savedAlarms,grouped,'normal document save keeps coincident alarms grouped');
     cases.push({name:'coincident absolute and normal alarms through document save',alarms:savedAlarms});
     const day = '2026-12-06';
     const copies = ['system','import','subscription'].map((source,index)=>({
       id:`advent-${source}`, uid:'advent@test.invalid', datum:day, titel:'Zweiter Advent', sync:true,
       icsQuelleId:source, kalenderQuelle:{id:source}, notiz:'Gedenk- und Festtage',
       icsRoundtrip:['TRANSP:TRANSPARENT','DTSTART;VALUE=DATE:20261206','DTEND;VALUE=DATE:20261207'],
       individuelleErinnerungTage:index===1 ? 1 : 0, standardErinnerung:true,
     }));
     const independent = {...copies[0], id:'other-observance', uid:'other@test.invalid'};
     data.termine=T.normalisiere({termine:[...copies,independent]}).termine;
     const firstOrder=JSON.parse(JSON.stringify(w.Tablet.alarms()));
     const groupedCopy=firstOrder.find(alarm=>alarm.deliveryAliases?.length===3);
     assert.ok(groupedCopy,'one shared alarm retains the three original delivery keys');
     assert.equal(firstOrder.length,3,'shared due alarm, intentionally earlier alarm, independent same-name occurrence');
     assert.equal(T.termineAm(day,true).length,2,'calendar and due-alarm grouping agree');
     assert.equal(T.daten().termine.length,4,'no source records were deleted');
     data.termine=data.termine.filter(item=>item.id!==copies[0].id).reverse();
     savedAlarms=null;
     await new Promise((resolve,reject)=>w.MagnolieTabletActions.persist(resolve,reject));
     assert.deepEqual(savedAlarms.map(a=>a.deliveryKey).sort(),firstOrder.map(a=>a.deliveryKey).sort(),
       'changing the representative source does not change delivery identity');
      cases.push({name:'shared calendar alarm and independent early delivery',alarms:savedAlarms});
      const exception = {
        id:'detached-one', uid:'stored-instance', icsSerienUid:'series', icsQuelleId:'calendar-file',
        datum:'2030-05-10', titel:'Gedenktag', notiz:'Gedenktag', sync:true,
        icsRoundtrip:['RECURRENCE-ID;VALUE=DATE:20300507','DTSTART;VALUE=DATE:20300510',
          ...block(trigger),...block('TRIGGER:-PT15M'),...block('TRIGGER;RELATED=END:-PT16H')],
      };
      data.termine=T.normalisiere({termine:[
        exception,
        {...exception,id:'detached-two'},
        {...exception,id:'detached-distinct',
          icsRoundtrip:['RECURRENCE-ID;VALUE=DATE:20300506',...exception.icsRoundtrip.slice(1)]},
      ]}).termine;
      savedAlarms=null;
      await new Promise((resolve,reject)=>w.MagnolieTabletActions.persist(resolve,reject));
      const expectedDates = [
        ['alarm-start-15',Date.parse('2030-05-10T07:45:00Z')],
        ['standard',Date.parse('2030-05-10T08:00:00Z')],
        ['alarm-end-960',Date.parse('2030-05-10T08:00:00Z')],
        [null,exact],
      ];
      for (const id of ['detached-distinct','detached-one','detached-two']) {
        const forRow = savedAlarms.map(a=>JSON.parse(a.deliveryKey)).filter(parts=>parts[2]===id);
        assert.deepEqual(forRow.map(parts=>[parts[4] ?? null,parts[3]]).sort(),expectedDates.slice().sort(),
          'DATE start/end and separate coincident modes reach the native vault');
      }
      assert.equal(savedAlarms.length,12,'no observance key conceals an ICS exception');
      cases.push({name:'stored detached copy and distinct RID through document save',
        book:JSON.parse(JSON.stringify(data)),alarms:savedAlarms,expectedNativeCount:8});
      const fold = {
        ...exception, datum:'2026-10-25', zeit:'02:30',
        icsRoundtrip:['RECURRENCE-ID:20261024T003000Z','DTSTART:20261025T003007Z'],
      };
      data.einstellungen.regional.timeZone='Europe/Berlin';
      data.termine=T.normalisiere({termine:[
        fold,
        {...fold,id:'fold-other',icsRoundtrip:[fold.icsRoundtrip[0],'DTSTART:20261025T013007Z']},
        {...fold,id:'fold-private',vertraulich:true},
        {...fold,id:'fold-cancelled',icsRoundtrip:[...fold.icsRoundtrip,'STATUS:CANCELLED']},
      ]}).termine;
      const foldAlarms = w.Tablet.alarms();
      assert.deepEqual(Array.from(foldAlarms,a=>new Date(a.at).toISOString()),[
        '2026-10-25T00:30:07.000Z','2026-10-25T01:30:07.000Z',
      ],'same Berlin wall time preserves actual UTC seconds; cancelled and private are silent');
      data.einstellungen.regional.timeZone='UTC';
      // Refs #161: only the explicitly selected source is quiet. Imported
     // titles/categories and secondary aliases never confer that selection.
     const holidaySourceRules=[
       {feld:'icsQuelleId',id:'school-feed'},
       {feld:'syncKalenderUid',id:'school-system'},
       {feld:'kalenderQuelle.id',id:'school-calendar'},
     ];
     data.einstellungen.erinnerung.schulferienQuellen=holidaySourceRules;
     const holidayDay={datum:'2030-05-10',titel:'Summer holidays',standardErinnerung:true};
     data.termine=T.normalisiere({termine:[
       {...holidayDay,id:'holiday-default',icsQuelleId:'school-feed'},
       {...holidayDay,id:'holiday-individual',datum:'2030-05-11',syncKalenderUid:'school-system',
         individuelleErinnerungTage:1,standardErinnerung:false},
       {...holidayDay,id:'holiday-explicit',kalenderQuelle:{id:'school-calendar'},
         icsRoundtrip:block('TRIGGER;VALUE=DATE-TIME:20300510T103000Z')},
       {...holidayDay,id:'holiday-end',icsQuelleId:'school-feed',endDatum:'2030-05-17',
         alarme:[{offsetMinuten:60,related:'END',aktiviert:true,bearbeitbar:true,aktion:'display'}]},
       {...holidayDay,id:'private-same-title',icsQuelleId:'personal',kategorien:'School'},
       {...holidayDay,id:'secondary-alias',icsQuelleId:'personal',syncKalenderUid:'school-system'},
       {...holidayDay,id:'unknown-source'},
     ]}).termine;
     const sourceRecords=JSON.stringify(data.termine);
     const filtered=JSON.parse(JSON.stringify(w.Tablet.alarms()));
     assert.deepEqual(filtered.map(alarm=>alarm.id.split(':')[1]).sort(),
       ['private-same-title','secondary-alias','unknown-source'],
       'selected holiday sources suppress standard, individual, relative END and absolute alarms only');
     assert.equal(JSON.stringify(data.termine),sourceRecords,'source policy never edits or deletes calendar entries');
     const normalized=T.normalisiere(JSON.parse(JSON.stringify(data)));
     assert.deepEqual(JSON.parse(JSON.stringify(normalized.einstellungen.erinnerung.schulferienQuellen)),
       holidaySourceRules,'source choices survive canonical reload normalization');
     savedAlarms=null;
     await new Promise((resolve,reject)=>w.MagnolieTabletActions.persist(resolve,reject));
     assert.deepEqual(savedAlarms,filtered,'durable save sends only the filtered alarm projection to Android');
     cases.push({name:'explicit holiday sources before native alarm projection',alarms:savedAlarms});
     data.einstellungen.erinnerung.schulferienQuellen=[];
     const restored=JSON.parse(JSON.stringify(w.Tablet.alarms()));
     assert.ok(restored.some(alarm=>alarm.id.startsWith('kalender:holiday-default:')),'removing source choice restores standard alarm');
     assert.ok(restored.some(alarm=>alarm.id.startsWith('kalender:holiday-individual:')),'removing source choice restores individual alarm');
     assert.ok(restored.some(alarm=>alarm.id.startsWith('kalender:holiday-explicit:') && alarm.at===Date.parse('2030-05-10T10:30:00Z')),
       'removing source choice restores exact imported absolute trigger');
     assert.ok(restored.some(alarm=>alarm.id.startsWith('kalender:holiday-end:') && alarm.at===Date.parse('2030-05-17T07:00:00Z')),
       'removing source choice restores relative period-end trigger');
     assert.equal(JSON.stringify(data.termine),sourceRecords,'re-enabling source reminders leaves source records unchanged');
     data.termine=[];
    {
      const originalNow = w.Date.now;
      w.Date.now = () => Date.parse('2026-03-29T05:30:00Z');
      try {
        data.einstellungen.regional.timeZone='Europe/Berlin';
        data.einstellungen.erinnerung.an=true;
        data.einstellungen.erinnerung.vorlauf=15;
        data.einstellungen.erinnerung.schulferienEinmal=true;
        data.einstellungen.erinnerung.schulferienQuellen=[{feld:'icsQuelleId',id:'school-feed'}];
        data.aufgaben=[]; data.feiertage=[];
        const holiday={id:'period-local',uid:'period-source',icsQuelleId:'school-feed',
          datum:'2026-03-29',endDatum:'2026-04-04',zeit:'',endZeit:'',titel:'One holiday period'};
        data.termine=[holiday,{...holiday,id:'private',uid:'private-uid',icsQuelleId:'personal'}];
        const once=()=>w.Tablet.alarms().filter(a=>a.deliveryKey.startsWith('school-holiday-once:'));
        const first=once(); assert.equal(first.length,1);
        assert.equal(first[0].at,Date.parse('2026-03-29T05:45:00Z'),'08:00 in organizer zone minus lead across DST');
        assert.equal(first[0].id,first[0].deliveryKey,'native receipt has stable period key');
        assert.ok(w.Tablet.alarms().some(a=>a.id.startsWith('kalender:private:')),'private matching title keeps reminder');
        holiday.vertraulich=true; data.einstellungen.sicherheit.vertraulicheErinnerungen=false;
        assert.equal(once().length,0,'confidential period requires the existing disclosure opt-in');
        data.einstellungen.sicherheit.vertraulicheErinnerungen=true;
        assert.equal(once().length,1,'explicit confidential reminder consent permits the same period');
        holiday.vertraulich=false; data.einstellungen.sicherheit.vertraulicheErinnerungen=false;
        holiday.id='reimport-new-local'; holiday.titel='Translated title';
        holiday.datum='2026-03-30'; holiday.endDatum='2026-04-05';
        assert.equal(once()[0].deliveryKey,first[0].deliveryKey,'date/title/local-ID changes keep period identity');
        assert.equal(once()[0].at,Date.parse('2026-03-30T05:45:00Z'),'date edit moves native schedule');
        await new Promise((resolve,reject)=>w.MagnolieTabletActions.persist(resolve,reject));
        assert.equal(savedAlarms.filter(a=>a.deliveryKey.startsWith('school-holiday-once:')).length,1,'once candidate enters actual save bridge');
        const onceBook=JSON.parse(JSON.stringify(data));
        cases.push({name:'one school period native projection',book:onceBook,alarms:savedAlarms});
        data.einstellungen.erinnerung.schulferienEinmal=false; assert.equal(once().length,0,'once opt-out removes active native candidate');
        data.einstellungen.erinnerung.schulferienEinmal=true;
        data.einstellungen.erinnerung.schulferienQuellen=[]; assert.equal(once().length,0,'source revocation removes native candidate');
      } finally {
        w.Date.now=originalNow; data.einstellungen.erinnerung.schulferienEinmal=false;
        data.termine=[]; data.feiertage=[]; data.einstellungen.regional.timeZone='UTC';
      }
    }
    T.daten().aufgaben=[];
    const module={id:'custom-a3',type:'tasks',title:'Custom',reminders:false,
      items:[{id:'custom-item',title:'Custom task',due:'2030-05-10',time:'10:00',remind:true,done:false}]};
    T.daten().customOrganizer.modules=[module];
    assert.equal(w.Tablet.alarms().length,0,'custom module opt-out');
    module.reminders=true; const custom=w.Tablet.alarms(); assert.equal(custom.length,1); assert.ok(custom[0].custom);
    cases.push({name:'custom native consent fixture',alarms:JSON.parse(JSON.stringify(custom))});
    module.items[0].remind=false; assert.equal(w.Tablet.alarms().length,0,'custom item opt-out');
    const sourceHash=JSON.parse(fs.readFileSync(path.join(web,'../projection.json'))).sourceHash;
    fs.mkdirSync(path.join(root,'artifacts'),{recursive:true});
    fs.writeFileSync(path.join(root,'artifacts/a3-editor-vectors.json'),JSON.stringify({sourceHash,cases},null,2)+'\n');
    global.console.log('A3 actual-editor matrix passed: '+cases.length+' cases, plus module/item opt-out');
  } finally {dom.window.close(); await tick(); assert.equal(errors.length,0,errors.map(String).join('\n'));}
})().catch(e=>{console.error(e);process.exit(1);});
