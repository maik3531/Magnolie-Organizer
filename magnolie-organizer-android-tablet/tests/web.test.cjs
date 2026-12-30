const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const {webcrypto,createHash} = require('node:crypto');
const {execFileSync} = require('node:child_process');
const {JSDOM,VirtualConsole} = require('jsdom');
const root = path.resolve(__dirname,'..');
const web = path.join(root,'app/build/generated/projection/assets/web');
const read = f => fs.readFileSync(path.join(web,f),'utf8');
const wait = () => new Promise(resolve=>setTimeout(resolve,30));
let passed=0;
const ok = (condition,label) => {assert.ok(condition,label); passed++; console.log('PASS '+label);};
(async()=>{
  const beta=JSON.parse(fs.readFileSync(path.join(root,'web/beta-i18n.json')));
  const releaseVersion=process.env.MAGNOLIE_TABLET_WEB_RELEASE_VERSION || null;
  const expectedTitle=releaseVersion === null ? 'Magnolie Organizer Android Tablet Beta 2.0.30Beta'
    : `Magnolie Organizer Android Tablet ${releaseVersion}`;
  passed+=require('./webview-startup.test.cjs')({root});
  passed+=await require('./deferred-startup.test.cjs')({web});
  for (const result of require('./startup-reminder-ready.test.cjs')(fs.readFileSync(path.join(root,'web/tablet.js'),'utf8')))
    ok(result.ok,'#1075 '+result.name+(result.error ? ': '+result.error : ''));
  ok(Object.keys(beta).length===20 && Object.values(beta).every(x=>x.length===7 && x.every(Boolean)), '20 manual beta locales');
  const canonical=fs.readFileSync(path.join(root,'../magnolie-organizer/web/anwendung.js'),'utf8');
  const withoutTimezone=require(path.join(root,'../port-adapters/timezones/projection-patches.cjs'))(read('anwendung.js'),name=>fs.readFileSync(path.join(root,'../port-adapters/timezones',name)),true,canonical);
  const projected=require('../../port-adapters/occurrence-identity-projection.cjs')(withoutTimezone,
    name=>fs.readFileSync(path.join(root,'../port-adapters',name)),true);
  const alarmAnchor='    for (const alarm of saubereAlarme(termin.alarme).filter((a) => a.bearbeitbar && a.aktiviert)) {';
  const alarmStart=canonical.indexOf(alarmAnchor);
  let withoutAlarmAdapter=projected;
  if(alarmStart>=0) {
    const alarmEnd=canonical.indexOf('\n    }',alarmStart)+6;
    assert.equal((projected.match(/PORT_DISPLAY_ALARM_HELPER_BEGIN/g)||[]).length,1);
    assert.equal(projected.split('    neu.push(...portDisplayAlarmLines(termin, vorher, alt));').length,2);
    withoutAlarmAdapter=projected.replace(/\/\*PORT_DISPLAY_ALARM_HELPER_BEGIN\*\/[\s\S]*?\/\*PORT_DISPLAY_ALARM_HELPER_END\*\/\n/g,'')
      .replace('    neu.push(...portDisplayAlarmLines(termin, vorher, alt));',canonical.slice(alarmStart,alarmEnd));
  } else {
    assert(!projected.includes('PORT_DISPLAY_ALARM_HELPER_BEGIN'));
    assert(projected.includes('    neu.push(...erhalteDisplayAlarme(termin, vorher, alt));'));
  }
  const originalSettings = {
    ABOUT: 'baueSeiteUeber(blatt)',
    MAP_OPTIONS: canonical.match(/^      \["auto", _\("GNOME Maps, otherwise OpenStreetMap"\)\],\n[\s\S]*?^    \], a\.karten\);/m)[0],
    MAP_ACTION: canonical.match(/^      wege\.append\(bildknopf\("karte",[\s\S]*?"Show this address on the map"\)\)\);/m)[0],
    CONTACT_DETAIL: '          z.auswahlId = k.id;\n          z.modus = "ansehen";\n          zeichneAlles();',
    NOTE_DETAIL: 'const auswaehlen = () => { z.auswahlId = n.id; zeichneAlles(); };',
    TASK_DETAIL: 'const bearbeiten = () => navigiereMitGuard(() => { z.bearbeiteId = a.id; zeichneAlles(); });',
    CONTACT_ADDRESS: '    ab.append(holReihe);',
    LETTER_CONTROLS: canonical.match(/^    const briefHak = document\.createElement\("input"\);[\s\S]*?(?=^    const karteHak)/m)[0],
    LETTER_SAVE: ' brief: briefHak.checked, briefLayout: briefLayout.value,\n       ',
    LETTER_LISTENERS: 'briefHak, briefLayout, ',
    LETTER_ACTION: '',
    DRAWING_TOOLS: '    aktionen.append(dokumentZeile, zeichnenZeile); werkzeuge.append(einstellungen, aktionen);',
    DRAWING_PANEL: '    ziel.append(werkzeuge, tablet, zeichenflaeche, status, tabletHilfe);',
    DRAWING_DISPOSE: '',
     REGISTER_FONT: 'beschriftung.style.fontSize = schrift + "px";',
     BOOK_TAB_ORDER: 'SEKTIONEN.filter((sektion) => registerAktiv(sektion.id))'
  };
  const originalSystemUI = {
    CONTEXT: '    document.addEventListener("contextmenu", beiRechtsklick);',
    LANGUAGE: '    if (an) feld.setAttribute("lang", rechtschreibSprache());',
    WEBSITE_CHOICE: 'for (const url of kontaktWebseiten(k)) {',
    WEBSITE_ACTION: 'web.href = url; web.title = url;',
    MAIL_ACTION: canonical.match(/^      wege\.append\(bildknopf\("post", _\("Email"\),[\s\S]+?address: ersteEmail \}\)\)\);/m)[0],
    PROFILE_SEND: '    if (eigenesProfil) wege.append(bildknopf("post", _("Send"), eigenesProfilSenden));',
    PHOTO_READER: canonical.match(/^    datei\.addEventListener\("change", \(\) => \{\n      const bilddatei = datei\.files\?\.\[0\];[\s\S]*?^    \}\);/m)[0],
    PHOTO_PICK: 'knopf(_("Choose local image…"), "hauptknopf", () => datei.click())',
    PHOTO_DECODE: 'kontaktFotoSkalieren(roh, wert => fertig(wert, ""));',
    DRAFT_PHOTO_READER: canonical.match(/^      datei\.addEventListener\("change", \(\) => \{\n        const bilddatei = datei\.files && datei\.files\[0\];[\s\S]*?^      \}\);/m)[0],
    DRAFT_PHOTO_PICK: '        } else {\n          datei.click();\n        }\n      });\n      fotoKnopf.id = "kontakt-foto-knopf";',
    PROFILE_EDITOR: canonical.match(/^    const exportCard = \(\) => \{[\s\S]+?(?=^    registriereFormEditor\(form, store,)/m)[0]
  };
  const reviewed=withoutAlarmAdapter.replace(/\/\*TABLET_ICS_([A-Z_]+)_BEGIN\*\/[\s\S]*?\/\*TABLET_ICS_\1_END\*\//g,'').replace(/\/\*TABLET_DAV_([A-Z_]+)_BEGIN\*\/[\s\S]*?\/\*TABLET_DAV_\1_END\*\//g,'')
    .replace(/\/\*TABLET_SETTINGS_([A-Z_]+)_BEGIN\*\/[\s\S]*?\/\*TABLET_SETTINGS_\1_END\*\//g, (_, key) => originalSettings[key])
    .replace(/\/\*TABLET_SYSTEM_UI_([A-Z_]+)_BEGIN\*\/[\s\S]*?\/\*TABLET_SYSTEM_UI_\1_END\*\//g, (_, key) => originalSystemUI[key])
    .replace(/\/\*TABLET_DAY_TIMER_BEGIN\*\/[\s\S]*?\/\*TABLET_DAY_TIMER_END\*\//,'setInterval(aktualisiereHeutigenTag, 30000);')
    .replace('/*TABLET_ZONE_TIMER_DISABLED*/','setInterval(aktualisiereAutomatischeZeitzone, 15 * 60 * 1000);')
    .replace(/\/\*TABLET_SYSTEM_ACTIONS_BEGIN\*\/[\s\S]*?\/\*TABLET_SYSTEM_ACTIONS_END\*\//g,'');
  const clock = projected.match(/\/\*TABLET_DAY_TIMER_BEGIN\*\/[\s\S]*?(?=\n\n)/);
  assert.ok(clock);
  assert.ok(clock[0].includes('/*TABLET_ZONE_TIMER_DISABLED*/'));
  for (const hidden of [true,false]) {
    const listeners = [], timers = new Map();
    let next = 0, updates = 0;
    const document = {hidden, addEventListener(type, fn) {
      assert.equal(type,'visibilitychange'); listeners.push(fn);
    }};
    vm.runInNewContext(clock[0], {
      document, window:{addEventListener() {}}, aktualisiereAutomatischeZeitzone() {},
      aktualisiereHeutigenTag() { updates++; },
      setInterval(fn, ms) { assert.equal(ms,30000); timers.set(next,fn); return next++; },
      clearInterval(id) { assert.ok(timers.delete(id)); }
    });
    assert.equal(timers.size,hidden ? 0 : 1);
    for (const hide of [true,true,false,true,false]) {
      document.hidden = hide;
      listeners.forEach(fn => fn());
      assert.equal(timers.size,hide ? 0 : 1);
      timers.forEach(fn => fn());
    }
    assert.equal(updates,4); // Two immediate refreshes, two regular ticks.
  }
  ok(true,'Tablet display clock stops when hidden and resumes once');
  const orderedStartup=reviewed.replace('  if (document.readyState === "loading" || document.currentScript?.defer && document.readyState === "interactive") {', '  if (document.readyState === "loading") {');
  ok(orderedStartup.replace('  window.MagnolieTabletActions = { afterSave: (action, failed) => navigiereMitGuard(() => nachDauerhaftemSpeichern(action, failed)), persist: (action, failed) => nachDauerhaftemSpeichern(action, failed), applyRegional: (book, expected, regional) => { if (DATEN !== book || gesperrt || editorIstGeaendert() || JSON.stringify(book.einstellungen.regional) !== expected) throw Error("regional_source_changed"); if (regional.timeZone !== book.einstellungen.regional.timeZone) { const plan = zeitzonenVerankerungsPlan(book, eigeneIanaZeitzone(book.einstellungen.regional)); for (const value of plan) Object.assign(value.entry, value.next); } book.einstellungen.regional = regional; const applied = JSON.stringify(book); return () => DATEN === book && !gesperrt && !editorIstGeaendert() && letzterSpeicherText === applied && JSON.stringify(book) === applied; }, guardBusy: () => !!aenderungsGuard, currentSave: id => Number.isSafeInteger(id) && laufenderSpeicher?.id === id, exportCalendar: art => starteExport(art) };\n','').replace('    { id: "regional", name: msgid("Language and regional display") },\n','').replace('  async function aktualisiereAutomatischeZeitzone() { return;', '  async function aktualisiereAutomatischeZeitzone() {')===canonical,
    'generated core differs only by reviewed guards, deferred startup ordering, regional entry, DAV prefixes and native detection suppression');
  const fontCss=read('desktop-fonts.css');
  assert.match(read('index.html'),/href="desktop-fonts\.css"/);
  for (const family of ['Noto Serif','DejaVu Sans','Noto Sans','DejaVu Sans Mono','Magnolie Handschrift'])
    assert.ok(fontCss.includes('font-family: "'+family+'"'),family+' must be bundled');
  for (const match of fontCss.matchAll(/url\("([^"]+)"\)/g)) {
    assert.deepEqual(fs.readFileSync(path.join(web,match[1])),
      fs.readFileSync(path.join(root,'../magnolie-organizer-windows/app/web',match[1])));
  }
  for (const license of ['DejaVu-LIZENZ.txt','Noto-LIZENZ.txt','Z003-LIZENZ.txt'])
    assert.ok(read('schriften/'+license).length>100);
  ok(true,'desktop font families, faces and licenses use the live bundled Windows bytes');
  const calendarNotice = 'calendar-data-NOTICE.txt';
  assert.deepEqual(fs.readFileSync(path.join(web,calendarNotice)),
    fs.readFileSync(path.join(root,'../magnolie-organizer-windows/app/web',calendarNotice)));
  ok(true,'calendar data attribution uses the canonical notice bytes');
  assert.deepEqual(fs.readFileSync(path.join(web,'places-NOTICE.txt')),
    fs.readFileSync(path.join(root,'../magnolie-organizer/web/places-NOTICE.txt')));
  ok(true,'place search attribution uses the canonical desktop notice bytes');
  let disk=null, messages=[], failSave=false;
  let accountChanges=0, credential='', accountCounter=1, discoveryError='';
  let account={kontoArt:'nextcloud',davAktiv:false,briefkastenAktiv:false,url:'',benutzer:'',
    kennwortVorhanden:false,revision:accountCounter.toString(16).padStart(64,'0'),zustand:'disabled',fehler:''};
  const calendars=[{uid:'nextcloud-caldav:available',name:'Native DAV calendar',art:'nextcloud-caldav',supportsVtodo:false}];
  const addressBooks=[{uid:'nextcloud-carddav:available',name:'Native DAV contacts',art:'nextcloud-carddav'}];
  const systemPermissions={events:'not_granted',contacts:'not_granted',reminders:'unsupported'};
  const sourceSnapshot=()=>({permissions:{...systemPermissions},verfuegbar:!discoveryError,buchOk:true,kalender:calendars,adressbuecher:addressBooks,
    fehler:discoveryError,systemAccountSyncImplemented:false});
  const davCallbacks=['baumBriefkastenStatus','baumBriefkastenGespeichert','baumBriefkastenPruefung','baumDavPruefung','edsStatus'];
  function callbackForwarding(target,expected,label) {
    let forwarded=0;
    const originals=Object.fromEntries(davCallbacks.map(name=>[name,target.App[name]]));
    for(const name of davCallbacks) target.App[name]=()=>{forwarded++;};
    try { for(const name of davCallbacks) target.Tablet.receive({callback:name,payload:{revision:'a'.repeat(64)}}); }
    finally { for(const name of davCallbacks) target.App[name]=originals[name]; }
    ok(forwarded===expected,label);
  }
  const browserErrors=[];
  async function open({holdReady=false, contributor=false, repairPreview=null}={}) {
    const session=webcrypto.randomUUID(); let revision=webcrypto.randomUUID();
    const console=new VirtualConsole(); console.on('jsdomError',error=>browserErrors.push(error));
    const dom=new JSDOM(read('index.html'),{url:'https://appassets.androidplatform.net/assets/web/index.html',
      runScripts:'outside-only',pretendToBeVisual:true,virtualConsole:console});
    const w=dom.window;
    dom.authority=()=>({session,revision});
    w.TextEncoder=TextEncoder; w.TextDecoder=TextDecoder;
    Object.defineProperty(w,'crypto',{value:webcrypto});
    w.Element.prototype.getAnimations=()=>[];
    w.TabletNative={postMessage(text) {
      const m=JSON.parse(text); messages.push(m);
      setTimeout(()=>{
        if (!w.document) return;
        if(m.cmd==='bereit') {
          if (repairPreview) w.Tablet.receive({callback:'calendarRepairPreview',payload:{...repairPreview,session,revision}});
          else w.Tablet.receive({callback:'init',payload:{daten:disk,session,revision,contributorAktiv:contributor}});
        }
        if(m.cmd==='contributor_pruefen') {
          assert.equal(m.session,session); assert.equal(m.revision,revision);
          w.Tablet.receive({callback:'contributorGeprueft',payload:{session,ok:contributor && m.key==='abc'}});
        }
        if(['baum_briefkasten_status','baum_briefkasten_speichern','baum_briefkasten_pruefen','baum_dav_pruefen','eds_status','android_systemzugriff'].includes(m.cmd)) {
          assert.equal(m.session,session); assert.equal(m.revision,revision);
          if(m.cmd==='baum_briefkasten_status') w.Tablet.receive({callback:'baumBriefkastenStatus',payload:{...account}});
          if(m.cmd==='eds_status') w.Tablet.receive({callback:'edsStatus',payload:{...sourceSnapshot(),requestId:m.requestId}});
          if(m.cmd==='android_systemzugriff') {
            assert.ok(['events','contacts'].includes(m.art)); assert.equal(typeof m.requestId,'string');
            systemPermissions[m.art]=m.art==='events'?'authorized':'not_granted';
            w.Tablet.receive({callback:'edsStatus',payload:{...sourceSnapshot(),requestId:m.requestId}});
          }
          if(m.cmd==='baum_briefkasten_speichern') {
            const conflict=m.expectedRevision!==account.revision;
            if(!conflict) {
              if(m.kennwortLoeschen) credential=''; else if(m.anwendungskennwort) credential=m.anwendungskennwort;
              account={...account,kontoArt:m.kontoArt,davAktiv:m.davAktiv,briefkastenAktiv:m.briefkastenAktiv,
                url:m.url,benutzer:m.benutzer,kennwortVorhanden:!!credential,fehler:'',
                revision:(++accountCounter).toString(16).padStart(64,'0')}; accountChanges++;
            }
            w.Tablet.receive({callback:'baumBriefkastenGespeichert',payload:{...account,ok:!conflict,
              persisted:!conflict,verified:!conflict,fehler:conflict?'Account changed; reload its current state.':''}});
          }
          if(m.cmd==='baum_briefkasten_pruefen') {
            assert.equal(m.expectedRevision,account.revision);
            w.Tablet.receive({callback:'baumBriefkastenPruefung',payload:{...account,fehler:discoveryError}});
          }
        }
        if(m.cmd==='tablet_loaded' && !holdReady) w.Tablet.receive({callback:'ready',payload:{session,revision}});
        if(m.cmd==='speichern') {
          assert.equal(m.session,session); assert.equal(m.revision,revision);
          if(!failSave) disk=JSON.parse(m.text);
          if(!failSave) revision=webcrypto.randomUUID();
          w.Tablet.receive({callback:'gespeichert',payload:{id:m.id,ok:!failSave,session,expectedRevision:m.revision,revision}});
        }
      },0);
    }};
    for (const script of w.document.querySelectorAll('script[src]')) w.eval(read(script.getAttribute('src')));
    await wait(); await wait();
    assert.equal(w.document.title,expectedTitle);
    ok(!w.document.querySelector('#tablet-bar'),'no duplicate Android action bar above the binder');
    return dom;
  }
  let dom=await open(), w=dom.window, T=w.OrganizerTest;
  const previewId = 'repair-preview-retained';
  const previewBook = T.normalisiere(T.normalisiere({...T.leereDaten(),
    termine:[{id:previewId,titel:'Confirmed original',datum:'2030-03-17'}]}));
  for (const [fixture, expected] of [[previewBook,true],[{...previewBook,termine:[]},false]]) {
    const start = messages.length;
    const preview = await open({holdReady:true, repairPreview:{daten:fixture,retainedId:previewId}});
    const authority = preview.authority();
    assert.deepEqual(messages.slice(start), [{cmd:'bereit'},
      {cmd:'tablet_calendar_repair_preview',...authority,valid:expected}]);
    if (expected) {
      preview.window.Tablet.receive({callback:'init',payload:{daten:fixture,...authority}});
      await wait(); await wait();
      assert.deepEqual(messages.slice(start + 2), [{cmd:'tablet_loaded',...authority}]);
    }
    preview.window.close();
  }
  ok(true,'calendar repair preview validates the exact retained row without starting or saving the book');
  for (const [locale, betaCopy] of Object.entries(beta)) {
    const copy = Array.from(w.TabletStrings[locale]);
    if (releaseVersion === null) {
      assert.deepEqual(copy, betaCopy);
    } else {
      w.MagnolieI18n.setLocale(locale);
      assert.equal(copy[0], w.MagnolieI18n.gettext('Unavailable'));
      assert.ok(copy[1] && copy[1] !== betaCopy[1] && betaCopy[1].endsWith(copy[1]), locale);
      assert.deepEqual(copy.slice(2), betaCopy.slice(2));
    }
    const qualifier = locale==='en' ? 'values' : locale==='zh_CN' ? 'values-zh-rCN' : 'values-'+locale;
    const xml = fs.readFileSync(path.join(web,'../../res',qualifier,'strings.xml'),'utf8');
    const resource = new w.DOMParser().parseFromString(xml,'text/xml');
    for (const [i, name] of ['unavailable','limits'].entries()) {
      assert.equal(resource.querySelector(`string[name="${name}"]`).textContent.slice(1,-1)
        .replace(/\\(['"])/g,'$1'), copy[i], `${locale}: web and Android ${name}`);
    }
  }
  w.MagnolieI18n.setLocale('en');
  if (releaseVersion !== null) {
    assert.match(w.TabletStrings.en[1], /^Android data can be copied with permission;/);
    assert.match(w.TabletStrings.de[1], /^Android-Daten lassen sich mit Berechtigung übernehmen;/);
  }
  T.oeffneEinstellungen(); await wait();
  for (const [tab, labels] of Object.entries({import:['Import JSON','Import ICS'],export:['Export JSON'],erinnerung:['Notifications']})) {
    w.document.querySelector('#einst-tab-'+tab).click(); await wait();
    const buttons = [...w.document.querySelectorAll('#einst-seite-'+tab+' button:not(:disabled)')];
    for (const label of labels) assert.equal(buttons.filter(button=>button.textContent===label).length,1,label);
  }
  w.document.querySelector('#einst-tab-ueber').click(); await wait();
  const about = w.document.querySelector('#einst-seite-ueber');
  const info = about.querySelector('.ueber-programmspalte');
  const version = releaseVersion ?? '2.0.30Beta';
  assert.equal(`${info.querySelector('.ueber-name').textContent} ${version}`, expectedTitle);
  assert.equal(info.querySelector('.ueber-fassung').textContent, `Version ${version}`);
  assert.ok(info.querySelector('.ueber-blume path') && info.querySelector('.ueber-beschreibung').textContent.trim());
  assert.match(info.querySelector('.ueber-rechtliches').textContent, /Maik Walter.*GNU General Public License/);
  assert.doesNotMatch(about.textContent, /\/usr\/share\/common-licenses|sudo apt/);
  assert.equal(about.querySelector('.ueber-werkzeugspalte,#update-pruefen,#handbuch-oeffnen,#contributor-key'), null);
  const manualButton = info.querySelector('#tablet-manual-open');
  assert.ok(manualButton && !manualButton.disabled);
  assert.equal(manualButton.textContent, 'Open manual');
  const requestsBeforeManual = messages.length;
  manualButton.click();
  const [manualRequest] = messages.slice(requestsBeforeManual);
  assert.equal(messages.length, requestsBeforeManual + 1);
  assert.equal(manualRequest.cmd, 'handbuch_oeffnen');
  assert.equal(manualRequest.language, 'en');
  assert.deepEqual(Object.keys(manualRequest).sort(), ['cmd','language','revision','session']);
  const manual = path.join(web,'../manual');
  const canonicalManual = path.join(root,'../magnolie-handbuch');
  const languages = ['en', ...fs.readFileSync(path.join(canonicalManual,'po/LINGUAS'),'utf8').trim().split(/\s+/)];
  assert.deepEqual(fs.readdirSync(path.join(manual,'i18n')).sort(), languages.map(language=>language+'.js').sort());
  for (const resource of ['handbuch.js','inhalt.js','stil.css','kaffee-qr.mga','maik-walter.mga']) {
    assert.deepEqual(fs.readFileSync(path.join(manual,resource)),
      fs.readFileSync(path.join(canonicalManual,'web',resource)));
  }
  assert.ok(!fs.existsSync(path.join(manual,'kaffee-qr.png')) && !fs.existsSync(path.join(manual,'maik-walter.jpg')));
  const reader = new JSDOM('<!doctype html>', {runScripts:'outside-only',
    url:'https://magnolie-handbuch.invalid/assets/manual/index.html?language=ar'});
  try {
    const printRequests = [];
    reader.window.HandbookPrint = {postMessage:html=>printRequests.push(html)};
    for (const script of ['i18n.js','i18n/en.js','i18n/ar.js','tablet-manual.js','i18n-start.js']) {
      reader.window.eval(fs.readFileSync(path.join(manual,script),'utf8'));
    }
    assert.equal(reader.window.document.documentElement.lang,'ar');
    assert.equal(reader.window.document.documentElement.dir,'rtl');
    const bridge = reader.window.webkit.messageHandlers.bruecke;
    bridge.postMessage(JSON.stringify({cmd:'speichern',html:'not a print document'}));
    bridge.postMessage(JSON.stringify({cmd:'drucken',html:'<html>Handbook print</html>'}));
    assert.deepEqual(printRequests,['<html>Handbook print</html>']);
  } finally { reader.window.close(); }
  ok(true,'Tablet About opens the isolated offline handbook with the active locale and the shared protected content');
  const coffee = info.querySelector('img.kaffee-qr');
  assert.equal(coffee.getAttribute('src'), 'kaffee-qr.png');
  assert.equal(coffee.dataset.qrInteractive, 'true');
  assert.deepEqual(fs.readFileSync(path.join(web,'kaffee-qr.mga')),
    fs.readFileSync(path.join(root,'../magnolie-organizer/web/kaffee-qr.mga')));
  assert.ok(!fs.existsSync(path.join(web,'kaffee-qr.png')));
  ok(info.querySelector('.ueber-ausgabe-hinweis').textContent===w.TabletStrings.en[1],
    'visible Tablet limits and all 20 web/Android translations match the selected edition');
  w.document.querySelector('#einst-tab-allgemein').click(); await wait();
  assert.ok(w.document.querySelector('#allgemein-gruppe-tray').hidden);
  w.document.querySelector('#einst-tab-schrift').click(); await wait();
  ok(!w.document.querySelector('#einst-seite-schrift').textContent.includes('sudo apt') &&
    !w.document.querySelector('#schrift-pruefung').disabled, 'Android spelling does not advertise a Linux dictionary');
  const addresses = T.daten().einstellungen.adressen;
  const initialProvider = addresses.karten;
  addresses.karten = 'gnome-maps';
  w.document.querySelector('#einst-tab-adressen').click(); await wait();
  const provider = w.document.querySelector('#adressen-karten');
  assert.equal(provider.value, 'auto');
  assert.deepEqual([...provider.options].map(option => option.value), ['auto','openstreetmap','google']);
  assert.match(provider.selectedOptions[0].textContent, /Android/);
  assert.equal(addresses.karten, 'gnome-maps');
  assert.ok(w.document.querySelector('#adressen-route').closest('label').hidden);
  assert.ok(!w.document.querySelector('#einst-seite-adressen').textContent.includes('LibreOffice'));
  addresses.karten = initialProvider;
  w.document.querySelector('#einstellungen-zu').click();
  ok(!!disk && w.document.querySelector('#buch.offen'),'real binder initializes through JSON bridge and saves');
  ok(w.document.querySelector('#seite-links') && w.document.querySelector('#seite-rechts'),'both canonical binder pages present');
  T.daten().termine.push({id:'calendar-1',datum:'2030-05-10',zeit:'10:00',titel:'Calendar beta',wiederholung:{art:'none'}});
  T.daten().aufgaben.push({id:'task-1',faellig:'2030-05-10',faelligZeit:'11:00',titel:'Task beta',erinnern:true,erledigt:false});
  T.daten().kontakte.push({id:'contact-1',vorname:'Beta',nachname:'Tablet',emails:['local@example.test'],vcardRoundtrip:['URL:https://example.test/contact'],
    telefone:[{wert:'+12025550123',typen:['CELL']}],email:'local@example.test'});
  T.daten().notizen.push({id:'note-1',titel:'Beta note',text:'<b>Local</b>',notizbuchId:T.daten().notizbuecher[0].id,anhaenge:[]});
  T.daten().customOrganizer.modules.push({id:'module-1',type:'tasks',title:'Garden',reminders:true,
    items:[{id:'item-1',title:'Water',due:'2030-05-10',time:'12:00',remind:true,done:false}]});
  T.speichereJetzt(); await wait();
  ok(disk.termine.length===1 && disk.aufgaben.length===1 && disk.kontakte.length===1 && disk.notizen.length===1,
    'calendar/tasks/contacts/notes use canonical JSON persistence');
  let alarms=w.Tablet.alarms();
  ok(alarms.some(x=>x.section==='kalender') && alarms.some(x=>x.section==='aufgaben'&&!x.custom) && alarms.some(x=>x.custom),
    'calendar, tasks and consented custom alarm projections');
  T.daten().customOrganizer.modules[0].reminders=false;
  ok(!w.Tablet.alarms().some(x=>x.custom),'custom module revocation removes alarms');
  T.daten().termine[0].wiederholung={art:'weekly'};
  ok(!w.Tablet.alarms().some(x=>x.section==='kalender'),'unsupported recurrence is never scheduled as a false one-off');
  T.speichereJetzt(); await wait();
  const before=JSON.stringify(disk);
  w.Tablet.validateImport(before);
  dom.window.close(); dom=await open(); w=dom.window; T=w.OrganizerTest;
  ok(T.daten().termine[0].titel==='Calendar beta' && T.daten().customOrganizer.modules[0].items[0].title==='Water',
    'reload restores actual calendar and custom data');
  for(const section of ['kalender','aufgaben','adressen','notizen','planer','gesundheit']) {
    await T.wechsel(section); ok(w.document.querySelector('#inhalt-links').childElementCount>0,'canonical section renders: '+section);
  }
  T.zustand().adressen.auswahlId='contact-1'; T.zustand().adressen.modus='ansehen';
  await T.wechsel('adressen'); await wait();
  const sms=w.document.querySelector('.kontakt-sms'), call=w.document.querySelector('.kontakt-anruf');
  assert.ok(sms && call,'real contact communication controls must exist');
  const priorMessages=messages.length;
  sms.click(); call.click();
  sms.dispatchEvent(new w.MouseEvent('contextmenu',{bubbles:true,cancelable:true}));
  ok(sms.disabled && call.disabled && messages.length===priorMessages && !w.document.querySelector('#sms-plan-dialog'),
     'actual contact SMS/call actions and SMS context planning are disabled without sending');
  w.document.querySelector('.tablet-email-action').click();
  ok(messages.at(-1)?.cmd==='mail' && messages.at(-1)?.email==='local@example.test',
    'contact email is routed to the typed Android mail action');
  w.document.querySelector('a.kontakt-web').click();
  ok(messages.at(-1)?.cmd==='tablet_contact_website' && messages.at(-1)?.url==='https://example.test/contact',
    'contact HTTPS website is routed to the Android browser action');
  await T.wechsel('notizen'); await wait();
  const pdfButtons=[...w.document.querySelectorAll('.notiz-zusatz-knopf')].filter(b=>b.textContent==='PDF');
  ok(pdfButtons.length===1 && pdfButtons[0].disabled,
    'unsupported attachment picker is visibly disabled');
  const tabHelp='Tab: insert a tab stop. Shift+Tab: previous field. Ctrl+Tab: next field.';
  assert.ok(w.document.querySelector('.schreib-tab-hinweis'),'canonical context/Tab help rendered');
  for(const locale of Object.keys(beta)) {
    w.MagnolieI18n.setLocale(locale);
    for(const key of ['Undo','Redo',tabHelp,'School holidays are not available for this region.']) {
      const value=w.MagnolieI18n.gettext(key);
      assert.ok(value && (locale==='en' || value!==key),locale+' / '+key);
    }
  }
  w.MagnolieI18n.setLocale('en');
  ok(true,'current Undo/Redo, context Tab help and school-holiday keys resolve in all 20 locales');
  T.daten().einstellungen.erinnerung.an=false;
  w.Tablet.receive({callback:'notificationConsent',payload:{enabled:true,...dom.authority()}}); await wait();
  ok(T.daten().einstellungen.erinnerung.an && disk.einstellungen.erinnerung.an,
    'explicit native consent re-enables imported reminder projection and persists it');
  T.oeffneEinstellungen(); await wait();
  ok(!w.document.querySelector('#einst-tab-sync').disabled && w.document.querySelector('#einst-tab-baum').disabled,
    'DAV setup tab is available while desktop tree integration stays disabled');
  const originalSync=structuredClone(T.daten().einstellungen.sync);
  Object.assign(T.daten().einstellungen.sync,{kalenderUid:'imported-offline-calendar',kalenderUids:['imported-offline-calendar'],
    adressbuchUid:'imported-offline-book'});
  T.speichereJetzt(); await wait();
  const accountProfile=JSON.stringify(T.daten());
  w.document.querySelector('#einst-tab-sync').click(); await wait(); await wait();
  ok(!!w.document.querySelector('#nextcloud-konto') && !w.document.querySelector('#graph-konto') &&
    !w.document.querySelector('#nextcloud-briefkasten') && !w.document.querySelector('#telefon-kontakte-quelle') &&
    w.document.querySelector('#tablet-dav-limit').textContent.includes('read-only discovery'),
    'actual canonical DAV form is isolated from Linux, Graph, mailbox and phone configuration');
  ok(messages.every(message=>message.cmd!=='android_systemzugriff'),'source discovery never requests Android permissions automatically');
  const beforePermissions=JSON.stringify(T.daten());
  w.document.querySelector('[data-system-access="events"]').click();await wait();
  const accessRequest=messages.findLast(message=>message.cmd==='android_systemzugriff');
  ok(accessRequest?.art==='events' && typeof accessRequest.requestId==='string' &&
    w.document.querySelector('[data-system-access="events"]').disabled && JSON.stringify(T.daten())===beforePermissions,
    'explicit calendar permission action is typed and does not mutate source selections');
  w.document.querySelector('[data-system-access="contacts"]').click();await wait();
  ok(!w.document.querySelector('[data-system-access="contacts"]').disabled &&
    !w.document.querySelector('[data-system-access="reminders"]') && JSON.stringify(T.daten())===beforePermissions,
    'denied contacts access preserves selections and Android task providers stay unsupported');
  const refreshBefore=messages.length;
  w.document.getElementById('tablet-system-refresh').click();await wait();
  ok(messages.slice(refreshBefore).some(message=>message.cmd==='eds_status' && typeof message.requestId==='string'),
    'system source refresh is correlated and performs no permission request');
  const form=w.document.querySelector('#nextcloud-konto');
  ok(!form.querySelector('#nextcloud-dav-an').disabled && !form.querySelector('#briefkasten-url').disabled,
    'capability exceptions enable only actual native DAV account controls');
  const input=(id,value)=>{const field=w.document.getElementById(id);field.value=value;field.dispatchEvent(new w.Event('input',{bubbles:true}));};
  const namedButton=label=>[...w.document.querySelectorAll('#nextcloud-konto button')].find(button=>button.textContent===label);
  const serviceFailure={ok:false,fehler:'Native account service unavailable',fehlerCode:'native_account_unavailable'};
  w.Tablet.receive({callback:'baumBriefkastenStatus',payload:serviceFailure}); await wait();
  ok(namedButton('Save').disabled && w.document.getElementById('briefkasten-url').disabled &&
    !w.document.getElementById('tablet-dav-refresh').disabled &&
    Object.keys(serviceFailure).sort().join(',')==='fehler,fehlerCode,ok' &&
    JSON.stringify(T.daten())===accountProfile,
    'missing native account snapshot disables mutation without inventing account revision or changing profile');
  const beforeRefresh=messages.filter(m=>m.cmd==='baum_briefkasten_status').length;
  w.document.getElementById('tablet-dav-refresh').click(); await wait(); await wait();
  ok(messages.filter(m=>m.cmd==='baum_briefkasten_status').length===beforeRefresh+1 &&
    !namedButton('Save').disabled && !w.document.getElementById('briefkasten-url').disabled &&
    !w.document.getElementById('tablet-dav-refresh') && JSON.stringify(T.daten())===accountProfile &&
    JSON.stringify(disk)===accountProfile,
    'explicit read-only Refresh obtains real native status and recovers account controls without changing profile');
  input('briefkasten-url',' https://dav.example.test/remote.php/dav ');
  input('briefkasten-benutzer',' synthetic-dav-user ');
  input('briefkasten-kennwort','public-synthetic-app-password');
  const enable=w.document.getElementById('nextcloud-dav-an'); enable.checked=true;enable.dispatchEvent(new w.Event('change',{bubbles:true}));
  const firstRevision=account.revision;
  namedButton('Save').click(); await wait(); await wait();
  const accountSave=messages.filter(m=>m.cmd==='baum_briefkasten_speichern').at(-1);
  ok(accountSave?.expectedRevision===firstRevision && accountSave.kontoArt==='nextcloud' && accountSave.davAktiv &&
    accountSave.briefkastenAktiv===false && accountSave.url==='https://dav.example.test/remote.php/dav' &&
    accountSave.benutzer==='synthetic-dav-user' && accountSave.anwendungskennwort==='public-synthetic-app-password' &&
    accountChanges===1 && w.document.getElementById('briefkasten-kennwort').value==='',
    'actual DAV GUI save sends account revision and app password to the native account service only');
  T.speichereJetzt();await wait();
  ok(JSON.stringify(T.daten())===accountProfile && JSON.stringify(disk)===accountProfile &&
    !JSON.stringify(disk).includes('synthetic-dav-user') && !JSON.stringify(disk).includes('public-synthetic-app-password') &&
    !JSON.stringify(disk).includes('dav.example.test'),
    'account save and saved callback never insert credentials or account configuration into Organizer JSON');
  const folderControls=w.document.getElementById('dav-file-folder-check');
  const folderPath=folderControls.querySelector('input'), folderButton=folderControls.querySelector('button');
  const folderResult=folderControls.querySelector('[role=status]');
  const setFolder=path=>{folderPath.value=path;folderPath.dispatchEvent(new w.Event('input',{bubbles:true}));};
  setFolder('/Photos/Köln');
  folderButton.click();
  const firstFolder=messages.filter(m=>m.cmd==='dav_originale_ordner_pruefen').at(-1);
  setFolder('/Videos');
  folderButton.click();
  const checkedFolder=messages.filter(m=>m.cmd==='dav_originale_ordner_pruefen').at(-1);
  ok(firstFolder.expectedRevision===account.revision && JSON.stringify(firstFolder.remote)==='["Photos","Köln"]' &&
    checkedFolder.requestId!==firstFolder.requestId && JSON.stringify(checkedFolder.remote)==='["Videos"]' &&
    !Object.hasOwn(checkedFolder,'url') && !Object.hasOwn(checkedFolder,'anwendungskennwort') && folderButton.disabled,
    'file DAV account sends the selected components and saved revision without endpoint, credentials or grants');
  w.Tablet.receive({callback:'davOriginaleOrdnerPruefung',payload:{requestId:firstFolder.requestId,
    revision:account.revision,ok:true,verifiedCollection:true}});
  assert.equal(folderResult.textContent,'');
  assert.ok(folderButton.disabled);
  w.Tablet.receive({callback:'davOriginaleOrdnerPruefung',payload:{requestId:checkedFolder.requestId,
    revision:account.revision,ok:true,verifiedCollection:true}});
  ok(folderResult.textContent==='Server folder verified.' && !folderButton.disabled &&
    accountChanges===1 && JSON.stringify(disk)===accountProfile,
    'only the current folder check is displayed and no account or record is saved');
  const permissions=w.document.getElementById('dav-file-folder-grants');
  const photos=permissions.querySelector('[data-lane="photo_upload"]');
  photos.querySelector('input[type=text]').value='/Photos';
  photos.querySelector('input[type=checkbox]').checked=true;
  const serverField=w.document.getElementById('briefkasten-url');
  const savedServer=serverField.value;
  serverField.value='https://draft-elsewhere.example/';
  const beforeDraft=messages.length;
  photos.querySelector('button').click();
  assert.equal(messages.length,beforeDraft,'an unsaved DAV endpoint must not open the chooser for the old account');
  serverField.value=savedServer;
  photos.querySelector('button').click();
  const pick=messages.filter(m=>m.cmd==='dav_originale_freigabe').at(-1);
  const pickCount=messages.filter(m=>m.cmd==='dav_originale_freigabe').length;
  photos.querySelector('button').click();
  ok(permissions.querySelectorAll('[data-lane]').length===4 && pick.lane==='photo_upload' && pick.action==='select' &&
    pick.delete===true && JSON.stringify(pick.remote)==='["Photos"]' && !Object.hasOwn(pick,'tree') &&
    messages.filter(m=>m.cmd==='dav_originale_freigabe').length===pickCount,
    'one native folder chooser request binds the explicitly selected DAV direction without granting a web-supplied tree');
  w.Tablet.receive({callback:'davOriginaleFreigabe',payload:{requestId:'old-folder',ok:true,status:account}});
  assert.ok(permissions.disabled);
  w.Tablet.receive({callback:'davOriginaleFreigabe',payload:{requestId:pick.requestId,cancelled:true}});
  ok(!permissions.disabled && !permissions.querySelector('[data-lane="photo_upload"] p').textContent &&
     accountChanges===1 && JSON.stringify(disk)===accountProfile,
    'cancelling the correlated chooser leaves existing data and directions unchanged');
  account={...account,revision:(++accountCounter).toString(16).padStart(64,'0'),
    originals:{photo_upload:{remote:['Photos'],delete:true,permissionCurrent:true}}};
  const staleRevision=accountSave.expectedRevision;
  namedButton('Save').click(); await wait();await wait();
  const staleSave=messages.filter(m=>m.cmd==='baum_briefkasten_speichern').at(-1);
  ok(staleSave.expectedRevision!==account.revision && staleSave.expectedRevision!==staleRevision && accountChanges===1 &&
    w.document.getElementById('nextcloud-status').textContent.includes('Account changed'),
    'stale GUI revision is not silently replaced and native conflict cannot change account or book');
  const afterRejectedSave=w.document.querySelector('#dav-file-folder-grants [data-lane="photo_upload"]');
  ok(afterRejectedSave.querySelector('p').textContent==='Folder selected' &&
    [...afterRejectedSave.querySelectorAll('button')].some(control=>control.textContent==='Revoke' && !control.disabled),
    'a rejected account save leaves the existing grant visible and revocable');
  w.Tablet.receive({callback:'baumBriefkastenStatus',payload:account});await wait();
  const selectedPermissions=w.document.getElementById('dav-file-folder-grants');
  selectedPermissions.querySelector('[data-lane="photo_upload"] button').click();
  const repeatedPick=messages.filter(m=>m.cmd==='dav_originale_freigabe').at(-1);
  assert.ok(selectedPermissions.disabled);
  w.Tablet.receive({callback:'davOriginaleFreigabe',payload:{requestId:repeatedPick.requestId,ok:true,status:account}});
  ok(!selectedPermissions.disabled && selectedPermissions.querySelector('[data-lane="photo_upload"] p').textContent==='Folder selected',
     'unchanged successful folder selection re-enables all direction controls and retains the grant');
  const withScheduledUploads={...account,uploadJobsAvailable:true,originals:{
    ...account.originals,
    photo_upload:{...account.originals.photo_upload,uploadScheduled:true},
    video_upload:{remote:['Videos'],delete:false,permissionCurrent:false,uploadScheduled:true},
    photo_download:{remote:['Photos'],delete:false,permissionCurrent:true,uploadScheduled:true}
  }};
  w.Tablet.receive({callback:'baumBriefkastenStatus',payload:withScheduledUploads});await wait();
  const jobs=w.document.getElementById('dav-file-folder-grants');
  ok(jobs.querySelector(':scope > p').textContent.startsWith('Download from the DAV folder:') &&
     jobs.querySelector('[data-lane="photo_upload"] [role=status]')?.textContent==='Scheduled' &&
     !jobs.querySelector('[data-lane="video_upload"] [role=status]') &&
     !jobs.querySelector('[data-lane="photo_download"] [role=status]'),
     'a confirmed native job is shown only in the permitted upload direction; downloads retain their availability notice');
  w.Tablet.receive({callback:'baumBriefkastenStatus',payload:account});await wait();
  ok(!w.document.querySelector('#dav-file-folder-grants [data-lane="photo_upload"] [role=status]'),
     'an older native response without job evidence does not retain the scheduled label');
  discoveryError='Synthetic DAV discovery is unavailable';
  namedButton('Test connection').click();await wait();await wait();
  const connection=messages.filter(m=>m.cmd==='baum_briefkasten_pruefen').at(-1);
  ok(connection.expectedRevision===account.revision && w.document.getElementById('sync-status').textContent.includes(discoveryError) &&
    w.document.getElementById('sync-jetzt').disabled && JSON.stringify(T.daten())===accountProfile,
    'actual connection-test GUI uses current account revision; failed discovery preserves the full document');
  const retained=w.document.querySelector('#sync-wahl input[data-kalender-uid="imported-offline-calendar"]');
  const available=w.document.querySelector('#sync-wahl input[data-kalender-uid="nextcloud-caldav:available"]');
  const bookChoice=w.document.querySelector('#sync-wahl select');
  ok(retained?.checked && !!available && bookChoice?.value==='imported-offline-book' &&
    [...bookChoice.options].some(option=>option.value==='nextcloud-carddav:available'),
    'canonical source renderer retains unavailable imported UIDs alongside cached native DAV choices');
  available.checked=true;available.dispatchEvent(new w.Event('change',{bubbles:true}));
  bookChoice.value='nextcloud-carddav:available';bookChoice.dispatchEvent(new w.Event('change',{bubbles:true}));
  T.speichereJetzt();await wait();
  ok(disk.einstellungen.sync.kalenderUids.includes('imported-offline-calendar') &&
    disk.einstellungen.sync.kalenderUids.includes('nextcloud-caldav:available') &&
    disk.einstellungen.sync.adressbuchUid==='nextcloud-carddav:available',
    'actual cached-source controls persist through canonical UID selection handlers without dropping an offline calendar');
  const beforeSourceError=JSON.stringify(T.daten());
  w.Tablet.receive({callback:'edsStatus',payload:{android:true,systemAccountSyncImplemented:false,
    permissions:{events:'not_granted',contacts:'not_granted',reminders:'unsupported'},fehler:'Synthetic provider unavailable'}});
  await wait();
  ok(JSON.stringify(T.daten())===beforeSourceError &&
    w.document.querySelector('#sync-wahl input[data-kalender-uid="imported-offline-calendar"]')?.checked &&
    w.document.querySelector('#sync-wahl input[data-kalender-uid="nextcloud-caldav:available"]')?.checked &&
    w.document.querySelector('#sync-wahl select')?.value==='nextcloud-carddav:available',
    'permission revocation or missing provider arrays preserve every saved source selection');
  const beforeUnsupportedSync=messages.length;
  T.starteSync(false); await wait();
  ok(messages.length===beforeUnsupportedSync && w.document.getElementById('sync-jetzt').disabled &&
    w.document.getElementById('zettel').textContent.includes('not implemented'),
    'synchronization stays explicitly unsupported even after account configuration and successful discovery');
  callbackForwarding(w,davCallbacks.length,'DAV callback router forwards all supported callbacks only in the loaded writable page');
  discoveryError=''; T.daten().einstellungen.sync=originalSync;T.speichereJetzt();await wait();
  Object.assign(T.daten().einstellungen.ort,{land:'DE',region:'DE-BE',ferien:true,alleRegionen:false});
  w.document.querySelector('#einst-tab-ort').click(); await wait();
  ok(!w.document.querySelector('#ort-abrufen').disabled && !w.document.querySelector('#ort-jahre').disabled &&
    !w.document.querySelector('#ort-ferien').disabled && !w.document.querySelector('#tablet-holiday-limit'),
    'native holiday retrieval and period controls are available');
  w.document.querySelector('#ort-abrufen').click(); await wait();
  const holidayRequest=messages.filter(m=>m.cmd==='feiertage').at(-1);
  ok(holidayRequest && holidayRequest.land==='DE' && holidayRequest.region==='DE-BE' &&
    holidayRequest.session===dom.authority().session && holidayRequest.jahre.length===2,
    'canonical regional holiday request carries actual native document authority');
  const holidayYear=holidayRequest.jahre[0], holidayDate=holidayYear+'-12-25';
  const holidayRows=[{
    von:holidayDate,bis:holidayDate,name:'Synthetic holiday',art:'public-holiday',country:'DE',nationwide:true,regions:[]}];
  const beforePartial=JSON.stringify(T.daten().feiertage);
  const beforePartialDisk=JSON.stringify(disk.feiertage);
  w.Tablet.receive({callback:'feiertageErgebnis',payload:{jahre:[holidayYear],feiertage:holidayRows}});
  await wait();
  ok(JSON.stringify(T.daten().feiertage)===beforePartial && JSON.stringify(disk.feiertage)===beforePartialDisk,
    'a response for only one of the two requested years preserves the holiday cache');
  w.document.querySelector('#ort-abrufen').click(); await wait();
  const retryHolidayRequest=messages.filter(m=>m.cmd==='feiertage').at(-1);
  assert.notEqual(retryHolidayRequest,holidayRequest);
  assert.deepEqual(retryHolidayRequest.jahre,holidayRequest.jahre);
  w.Tablet.receive({callback:'feiertageErgebnis',payload:{jahre:retryHolidayRequest.jahre,feiertage:holidayRows}});
  await wait(); T.speichereJetzt(); await wait();
  ok(T.daten().feiertage.some(h=>h.name==='Synthetic holiday') && disk.feiertage.some(h=>h.name==='Synthetic holiday'),
    'native holiday result uses the canonical importer and durable save protocol');
  const holidayBefore=JSON.stringify(T.daten().feiertage);
  w.document.querySelector('#ort-abrufen').click(); await wait();
  w.Tablet.receive({callback:'feiertageErgebnis',payload:{fehler:'Synthetic HTTP failure'}});
  ok(JSON.stringify(T.daten().feiertage)===holidayBefore && JSON.stringify(disk.feiertage)===holidayBefore,
    'failed retrieval preserves the complete existing holiday cache');
  ok(w.document.querySelector('#ort-zeitzonenmanagement').disabled,
    'native-only time-zone management cannot open an unsupported MCP transaction');
  w.document.querySelector('#einst-tab-regional').click(); await wait();
  w.document.querySelector('#regional-sprache').value='en';
  w.document.querySelector('#regional-formatgebiet').value='en-GB';
  w.document.querySelector('#regional-zeitzone').value='Europe/Berlin';
  const regionalCommands=messages.length;
  w.document.querySelector('#regional-speichern').click(); await wait(); await wait();
  ok(disk.einstellungen.regional.formatLocale==='en-GB' &&
    disk.einstellungen.regional.timeZone==='Europe/Berlin' &&
    w.document.querySelector('#tablet-status').textContent.includes('Regional settings saved.') &&
    !w.document.querySelector('#regional-speichern').disabled,
    'local regional form persists through native save ACK without desktop MCP');
  assert.ok(messages.slice(regionalCommands).every(m=>['speichern','erinnerung_einrichten'].includes(m.cmd)));
  disk.einstellungen.regional.timeZoneManagement='automatic';
  dom.window.close(); dom=await open(); w=dom.window; T=w.OrganizerTest;
  const nativeBeforeAutomatic=messages.length, rejectedBeforeAutomatic=Array.from(w.Tablet.rejected);
  w.dispatchEvent(new w.Event('focus')); await wait();
  assert.deepEqual(Array.from(w.Tablet.rejected),rejectedBeforeAutomatic);
  ok(T.daten().einstellungen.regional.timeZoneManagement==='automatic' && messages.length===nativeBeforeAutomatic,
    'imported automatic time-zone mode is preserved without unsupported native MCP polling');
  ok(T.daten().einstellungen.regional.formatLocale==='en-GB' &&
    T.daten().einstellungen.regional.timeZone==='Europe/Berlin',
    'regional choices survive a real binder reload from native document data');
  T.oeffneEinstellungen(); await wait();
  w.document.querySelector('#einst-tab-regional').click(); await wait();
  const savedRegional=JSON.stringify(disk.einstellungen.regional);
  failSave=true; T.daten().notizen[0].text='Unsaved regional guard boundary';
  w.document.querySelector('#regional-formatgebiet').value='en-US';
  w.document.querySelector('#regional-speichern').click(); await wait(); await wait();
  ok(JSON.stringify(disk.einstellungen.regional)===savedRegional &&
    JSON.stringify(T.daten().einstellungen.regional)===savedRegional &&
    w.document.querySelector('#tablet-status').textContent.includes('could not be saved') &&
    !w.document.querySelector('#regional-speichern').disabled,
    'failed pre-change save keeps regional preferences intact and makes retry available');
  failSave=false; T.speichereJetzt(); await wait();
  failSave=true;
  w.document.querySelector('#regional-speichern').click(); await wait(); await wait();
  ok(JSON.stringify(disk.einstellungen.regional)===savedRegional &&
    T.daten().einstellungen.regional.formatLocale==='en-US' &&
    w.document.querySelector('#tablet-status').textContent.includes('could not be saved') &&
    !w.document.querySelector('#regional-speichern').disabled,
    'failed regional write reports failure and retains the visible unsaved choice for retry');
  failSave=false;
  w.document.querySelector('#regional-speichern').click(); await wait(); await wait();
  ok(disk.einstellungen.regional.formatLocale==='en-US' &&
    w.document.querySelector('#tablet-status').textContent.includes('Regional settings saved.'),
    'retry after failed regional persistence commits the chosen preferences');
  assert.throws(()=>w.webkit.messageHandlers.bridge.postMessage('{"cmd":"invented_success"}'));
  for(const cmd of ['telefon_waehlen','kde_sms_senden','sms']) {
    assert.throws(()=>w.webkit.messageHandlers.bridge.postMessage(JSON.stringify({cmd})));
    assert.ok(!messages.some(x=>x.cmd===cmd));
  }
  ok(!messages.some(x=>x.cmd==='invented_success'),'unimplemented bridge calls reject instead of ACK');
  assert.throws(()=>w.Tablet.validateImport('{"version":6,"termine":[],"aufgaben":[],"kontakte":[]}'));
  assert.throws(()=>w.Tablet.validateImport(JSON.stringify({...disk,termine:[{id:'bad',datum:'invalid'}]})));
  const extension=JSON.stringify({...disk,unrecognizedScalar:'must not disappear'});
  const imported=w.Tablet.validateImport(extension);
  assert.equal(imported.unrecognizedScalar,'must not disappear');
  assert.ok(imported.kontakte[0].telefone[0].typen.includes('CELL'));
  assert.ok(imported.kontakte[0].telefone[0].typen.includes('VOICE'));
  const normalize=T.normalisiere;
  T.normalisiere=input=>{const value=normalize(input); value.kontakte[0].telefone[0].typen=[]; return value;};
  assert.throws(()=>w.Tablet.validateImport(extension)); T.normalisiere=normalize;
  ok(true,'saved mobile contact accepts canonical VOICE enrichment but rejects lost phone types');
  T.normalisiere=input=>{const value=normalize(input); delete value.unrecognizedScalar; return value;};
  assert.throws(()=>w.Tablet.validateImport(extension)); T.normalisiere=normalize;
  ok(w.Tablet.validateImport(before).kontakte.length===1,'shared normalizer validates JSON import, rejects dropped records');
  T.schliesseEinstellungen();
  w.eval(fs.readFileSync(path.join(root,'app/src/androidTest/assets/scenarios.js'),'utf8'));
  const createdCalendar=await w.NativeScenario.calendar(); await wait();
  ok(disk.termine.some(x=>x.id===createdCalendar.id && x.titel==='Synthetic native calendar'),
    'actual instrumentation calendar editor scenario persists its new record');
  const createdTask=await w.NativeScenario.task('Synthetic native task','2030-05-10','11:00',1,true); await wait();
  ok(disk.aufgaben.some(x=>x.id===createdTask.id && x.faelligZeit==='11:00' && x.individuelleErinnerungTage===1 && x.erinnern),
    'actual instrumentation task editor scenario preserves early and due reminders');
  const createdContact=await w.NativeScenario.contact(); await wait();
  ok(disk.kontakte.some(x=>x.id===createdContact.id && x.vorname==='Synthetic' && x.nachname==='Tablet'),
    'actual instrumentation contact editor scenario persists its new record');
  const createdNote=await w.NativeScenario.note(); await wait();
  ok(createdNote.titel==='Synthetic native note' && createdNote.text==='Private synthetic note body' &&
    disk.notizen.some(x=>x.id===createdNote.id && x.text===createdNote.text) &&
    !w.document.querySelector('.eingabe-dialog'),
    'actual instrumentation note scenario confirms the creation dialog and saves editor title/body');
  const createdModule=await w.NativeScenario.custom(); await wait();
  ok(disk.customOrganizer.modules.some(x=>x.id===createdModule.id &&
    x.items.some(item=>item.title==='Synthetic custom appointment' && item.time==='12:35')),
    'actual instrumentation custom designer and time editor scenario persists its new item');
  await T.wechsel('gesundheit'); await wait();
  // Prime the old index first: omitting canonical mutation notification must
  // not turn the native 17-series stress fixture into a zero-worker no-op.
  T.daten().einstellungen.regional.timeZone='UTC'; // Same explicit zone as native launch().
  T.termineAm('2030-05-10',true);
  w.NativeScenario.navigationFixture(); await wait();
  const recurrence=w.NativeScenario.recurrenceProof();
  ok(recurrence.active && recurrence.series===17 && recurrence.occurrences===17 &&
    recurrence.uniqueOccurrences===17 && recurrence.datedOccurrences===17,
    'actual native navigation fixture invalidates a primed index and projects all 17 old series');
  const diagnosticScript=fs.readFileSync(path.join(root,'app/src/androidTest/assets/startup-diagnostics.js'),'utf8');
  const priorStatus=w.document.getElementById('tablet-status').textContent;
  w.document.getElementById('tablet-status').textContent='Import failed. [load-validation]';
  const startup=w.eval(diagnosticScript);
  assert.equal(startup.origin,'https://appassets.androidplatform.net');
  assert.equal(startup.statusCode,'load-validation');
  assert.ok(startup.tabletPresent && startup.organizerPresent);
  assert.deepEqual(Object.keys(startup).sort(),['readyState','origin','tabletPresent','organizerPresent','storageBlocked','statusCode','browserTiming'].sort());
  assert.deepEqual(Object.keys(startup.browserTiming).sort(),['sampledEpochMs','timeOriginMs','sampledNowMs','navigation','scripts'].sort());
  assert.deepEqual(Array.from(startup.browserTiming.scripts,x=>x.name),['normative-timezones.js','beta-i18n.js','tablet.js','i18n.js','i18n-active.js','i18n-start.js','zeichenblatt.js','mcp-protocol.js','contact-group-aliases.js','qr-decoder.js','qr-dialog.js','appearance.js','anwendung.js']);
  assert.ok(!JSON.stringify(startup).includes('Synthetic'));
  w.document.getElementById('tablet-status').textContent=priorStatus;
  ok(true,'startup diagnostics expose fixed technical fields without document or status message content');
  // The production codec's release-oracle shape enters the real shared importer,
  // then records and source metadata must appear in the same native save envelope.
  const calendarOracle=JSON.parse(fs.readFileSync(path.join(root,'app/src/test/resources/calendar-import-v2.0.30.json'))).cases[0];
  const calendarPayload={...structuredClone(calendarOracle.importExpected),icsImportMetadata:{version:1,
    sourceSHA256:createHash('sha256').update(calendarOracle.importSource).digest('hex'),calendarProperties:['VERSION:2.0','X-WR-CALNAME:Synthetic import']}};
  const calendarReply=(request,data,extra={})=>({callback:'calendarImport',payload:{requestId:request.requestId,
    pickerToken:301,...dom.authority(),data,...extra}});
  async function calendarPicker() {
    const count=messages.filter(m=>m.cmd==='tablet_import').length;
    w.Tablet.action('tablet_import','ics'); await wait(); await wait();
    assert.equal(messages.filter(m=>m.cmd==='tablet_import').length,count+1);
    const request=messages.filter(m=>m.cmd==='tablet_import').at(-1);
    assert.equal(request.format,'ics'); return request;
  }
  let picker=await calendarPicker();
  const preCalendar=disk.termine.length;
  const preStaleCalendar=JSON.stringify(disk);
  w.Tablet.receive(calendarReply(picker,calendarPayload,{revision:'old-book-revision'})); await wait();
  ok(JSON.stringify(disk)===preStaleCalendar,'ICS result from an obsolete book revision cannot mutate the current page');
  w.Tablet.receive(calendarReply(picker,calendarPayload)); await wait(); await wait();
  const calendarSave=messages.filter(m=>m.cmd==='speichern' && JSON.parse(m.text).icsImportSources?.[calendarPayload.icsImportMetadata.sourceSHA256]).at(-1);
  ok(disk.termine.length===preCalendar+1 && !!calendarSave &&
    JSON.parse(calendarSave.text).termine.some(item=>item.uid==='monthly-ordinal') &&
    disk.icsImportSources[calendarPayload.icsImportMetadata.sourceSHA256].calendarProperties.includes('X-WR-CALNAME:Synthetic import'),
    'ICS merges through shared UI and saves its source metadata with records in one native book save');
  ok(messages.some(m=>m.cmd==='tablet_calendar_import_done' && m.requestId===picker.requestId),
    'ICS picker is consumed only after durable book-save acknowledgement');
  picker=await calendarPicker(); const priorDone=messages.filter(m=>m.cmd==='tablet_calendar_import_done').length;
  w.Tablet.receive(calendarReply(picker,calendarPayload)); await wait(); await wait();
  ok(disk.termine.length===preCalendar+1 && messages.filter(m=>m.cmd==='tablet_calendar_import_done').length===priorDone+1,
    'duplicate/no-op ICS import still finishes its one-shot picker without duplicating records');
  // Exact native SAF fixture, independently bound to production decoder output
  // by NativeCalendarFileFixtureTest. Shared task identity is source-qualified.
  const nativeFiles=JSON.parse(fs.readFileSync(path.join(root,'app/src/test/resources/calendar-files-native-merge.json')));
  const graph=[{id:nativeFiles.sourceId+'\u0000'+nativeFiles.taskUid,uid:''}];
  T.normalisiereAufgabenGraph(graph);
  const stableTaskUid=graph[0].uid;
  const nativeBefore=Object.fromEntries(['termine','aufgaben','jahrestage'].map(key=>[key,disk[key].length]));
  const nativeUnrelated=JSON.stringify({notizen:disk.notizen,kontakte:disk.kontakte});
  picker=await calendarPicker();w.Tablet.receive(calendarReply(picker,structuredClone(nativeFiles.document)));await wait();await wait();
  const nativeTask=disk.aufgaben.find(item=>item.icsImportUid===nativeFiles.taskUid);
  ok(stableTaskUid!==nativeFiles.taskUid && nativeTask?.uid===stableTaskUid && nativeTask.icsQuelleId===nativeFiles.sourceId &&
    !disk.aufgaben.some(item=>item.uid===nativeFiles.taskUid),
    'actual native SAF fixture uses canonical stable task UID and preserves external UID/source; the former raw-UID wait cannot succeed');
  ok(nativeTask.titel==='Synthetic calendar files task' && nativeTask.faellig==='2030-04-06' && nativeTask.faelligZeit==='' && nativeTask.prio===1 && !nativeTask.erledigt &&
    ['termine','aufgaben','jahrestage'].every(key=>disk[key].length===nativeBefore[key]+1) && JSON.stringify({notizen:disk.notizen,kontakte:disk.kontakte})===nativeUnrelated,
    'native SAF fixture preserves task fields and adds one record per collection without changing unrelated data');
  const nativeHash=nativeFiles.document.icsImportMetadata.sourceSHA256;
  const nativeEnvelope=messages.findLast(message=>message.cmd==='speichern' && JSON.parse(message.text).icsImportSources?.[nativeHash]);
  ok(!!nativeEnvelope && JSON.parse(nativeEnvelope.text).aufgaben.some(item=>item.uid===stableTaskUid && item.icsImportUid===nativeFiles.taskUid && item.icsQuelleId===nativeFiles.sourceId) &&
    messages.some(message=>message.cmd==='tablet_calendar_import_done' && message.requestId===picker.requestId),
    'actual native fixture records and source SHA share the durable envelope before its picker is completed');
  const ridCase=JSON.parse(fs.readFileSync(path.join(root,'app/src/test/resources/calendar-import-v2.0.30.json'))).cases.find(item=>item.name==='caldav-series-resource');
  const ridPayload=structuredClone(ridCase.importExpected);
  for(const record of ridPayload.termine) {record.icsQuelleId='rid-source-A';record.icsQuelleName='Synthetic RID source';}
  ridPayload.icsImportMetadata={version:1,sourceSHA256:createHash('sha256').update(ridCase.importSource).digest('hex'),calendarProperties:['VERSION:2.0']};
  const ridExpected=ridPayload.termine.map(item=>item.uid).sort();
  assert.ok(ridExpected.includes('caldav-series-1-magnolie-instanz-1201680171431eb3'));
  const ridBefore=disk.termine.length;
  picker=await calendarPicker();w.Tablet.receive(calendarReply(picker,ridPayload));await wait();await wait();
  const importedRid=()=>disk.termine.filter(item=>item.icsQuelleId==='rid-source-A');
  assert.deepEqual(importedRid().map(item=>item.uid).sort(),ridExpected);
  ok(disk.termine.length===ridBefore+2 && importedRid().some(item=>item.uid.endsWith('1201680171431eb3') && item.icsRoundtrip.includes('RECURRENCE-ID;TZID=Europe/Berlin:20261102T100000')),
    'source-qualified recurrence override keeps unchanged published canonical UID and raw RID after durable merge');
  picker=await calendarPicker();w.Tablet.receive(calendarReply(picker,structuredClone(ridPayload)));await wait();await wait();
  assert.deepEqual(importedRid().map(item=>item.uid).sort(),ridExpected);
  ok(disk.termine.length===ridBefore+2 && messages.some(message=>message.cmd==='tablet_calendar_import_done' && message.requestId===picker.requestId),
    'source-qualified recurrence reimport retains canonical identities without duplicate records and finishes its durable picker');
  const taskTemplates=JSON.parse(fs.readFileSync(path.join(root,'app/src/test/resources/calendar-import-v2.0.30.json'))).cases.find(item=>item.name==='tasks').importExpected.aufgaben;
  const taskGraphPayload={termine:[],jahrestage:[],aufgaben:['source-A','source-B'].flatMap(source=>taskTemplates.map(item=>({...structuredClone(item),
    icsQuelleId:source,icsQuelleName:source,icsElternQuelleId:source,titel:source+' '+item.titel}))),
    icsImportMetadata:{version:1,sourceSHA256:'c'.repeat(64),calendarProperties:['VERSION:2.0']}};
  picker=await calendarPicker(); w.Tablet.receive(calendarReply(picker,taskGraphPayload)); await wait(); await wait();
  function taskGraphPreserved(book) {
    return ['source-A','source-B'].every(source=>{
      const tasks=book.aufgaben.filter(item=>item.icsQuelleId===source);
      const parent=tasks.find(item=>item.icsImportUid==='task-parent');
      const child=tasks.find(item=>item.icsImportUid==='task-child');
      return tasks.length===2 && parent && child && child.elternUid===parent.uid && child.icsElternQuelleId===source;
    }) && new Set(book.aufgaben.filter(item=>['source-A','source-B'].includes(item.icsQuelleId)).map(item=>item.uid)).size===4;
  }
  ok(taskGraphPreserved(disk),'common ICS merge preserves two source-qualified task graphs sharing external parent and child UIDs');
  async function schoolCalendarPicker() {
    const count=messages.filter(m=>m.cmd==='tablet_import').length;
    T.starteSchulferienImport(); await wait(); await wait();
    const requests=messages.filter(m=>m.cmd==='tablet_import');
    assert.equal(requests.length,count+1,'explicit school-calendar action reaches the existing SAF path');
    assert.equal(requests.at(-1).format,'ics');
    return requests.at(-1);
  }
  const schoolPayload={termine:[{uid:'school-picked-161',datum:'2030-05-10',endDatum:'2030-05-15',
    titel:'Reformationsfest',icsQuelleId:'ics:school-picked-161',icsQuelleName:'Selected holiday source',
    standardErinnerung:true,icsRoundtrip:['BEGIN:VALARM','ACTION:DISPLAY','TRIGGER;VALUE=DATE-TIME:20300510T080000Z','END:VALARM']}],
    aufgaben:[],jahrestage:[],schulferienToken:'untrusted-payload-token',
    icsImportMetadata:{version:1,sourceSHA256:'d'.repeat(64),calendarProperties:['VERSION:2.0']}};
  picker=await schoolCalendarPicker();
  w.Tablet.receive(calendarReply(picker,schoolPayload)); await wait(); await wait();
  const schoolSave=messages.findLast(message=>message.cmd==='speichern' && JSON.parse(message.text).termine.some(item=>item.uid==='school-picked-161'));
  const savedSchool=JSON.parse(schoolSave.text), schoolRecord=savedSchool.termine.find(item=>item.uid==='school-picked-161');
  ok(!!schoolRecord && savedSchool.einstellungen.erinnerung.schulferienQuellen.some(rule=>rule.feld==='icsQuelleId' && rule.id==='ics:school-picked-161') &&
    !schoolSave.alarms.some(alarm=>alarm.id.includes(':'+schoolRecord.id+':')),
    'explicit first school-calendar import binds its local intention and source rule before the first saved Android alarm projection');
  const afterSchool=JSON.stringify(disk);
  w.Tablet.receive(calendarReply(picker,{...schoolPayload,termine:[{...schoolPayload.termine[0],uid:'replayed-school'}]})); await wait();
  ok(JSON.stringify(disk)===afterSchool,'consumed native picker cannot replay the school-calendar selection');
  const cancelledSchool=await schoolCalendarPicker();
  w.Tablet.receive({callback:'cancelled',payload:{requestId:cancelledSchool.requestId}}); await wait();
  const failedSchool=await schoolCalendarPicker();
  w.Tablet.receive(calendarReply(failedSchool,null,{fehler:'Synthetic selected-file failure'})); await wait();
  const finalSchool=await schoolCalendarPicker();
  w.Tablet.receive({callback:'cancelled',payload:{requestId:finalSchool.requestId}}); await wait();
  ok(JSON.stringify(disk)===afterSchool,'cancellation and decoder failure release only the pending school import and allow retry without extra classification');
  const cancelledPicker=await calendarPicker();
  w.Tablet.receive({callback:'cancelled',payload:{requestId:cancelledPicker.requestId}});
  picker=await calendarPicker(); const unchanged=JSON.stringify(disk);
  w.Tablet.receive(calendarReply(cancelledPicker,calendarPayload)); await wait();
  ok(JSON.stringify(disk)===unchanged,'cancelled older ICS result cannot consume the new picker or mutate its book');
  w.Tablet.receive(calendarReply(picker,{...calendarPayload,icsImportMetadata:{version:1,sourceSHA256:'invalid',calendarProperties:[]}})); await wait();
  ok(JSON.stringify(disk)===unchanged,'invalid ICS source metadata rejects the whole candidate before the shared merge');
  picker=await calendarPicker();
  const failedPayload=structuredClone(calendarPayload); failedPayload.termine[0].uid='failed-import-unique';
  failedPayload.icsImportMetadata.sourceSHA256='b'.repeat(64);
  failSave=true; w.Tablet.receive(calendarReply(picker,failedPayload)); await wait(); await wait();
  ok(JSON.stringify(disk)===unchanged && w.document.getElementById('tablet-status').textContent.includes('could not be saved'),
    'failed atomic ICS save reports failure without writing records or metadata to the native book');
  failSave=false; T.speichereJetzt(); await wait(); await wait();
  ok(disk.termine.some(item=>item.uid==='failed-import-unique') && !!disk.icsImportSources['b'.repeat(64)],
    'retry commits the complete unsaved ICS merge with its metadata');
  dom.window.close(); dom=await open(); w=dom.window; T=w.OrganizerTest;
  ok(taskGraphPreserved(T.daten()),'reopened book retains both source-qualified task graphs without cross-linking parents');
  ok(T.daten().termine.some(item=>item.uid==='failed-import-unique') && !!T.daten().icsImportSources['b'.repeat(64)],
    'reopened native book retains the merged ICS records and source metadata');
  picker=await calendarPicker();
  w.Tablet.receive({callback:'calendarImport',payload:{requestId:picker.requestId,...dom.authority(),revision:'old-book-revision',fehler:'Import failed.'}});
  await wait(); const jsonCount=messages.filter(m=>m.cmd==='tablet_import').length;
  w.Tablet.action('tablet_import'); await wait(); await wait();
  ok(messages.filter(m=>m.cmd==='tablet_import').length===jsonCount+1 && messages.filter(m=>m.cmd==='tablet_import').at(-1).format==='json',
    'failed or obsolete-revision ICS read releases its picker and JSON backup import remains an explicit independent format');
  w.Tablet.receive({callback:'cancelled',payload:{}});
  w.MagnolieI18n.setLocale('de'); T.oeffneEinstellungen(); await wait();
  w.document.querySelector('#einst-tab-import').click(); await wait();
  ok(w.document.querySelector('#einst-seite-import').textContent.includes(beta.de[2]) &&
    !w.document.querySelector('#einst-seite-import').textContent.includes('ICS adds calendar items'),
    'German import flow explains ICS merge and confirmed JSON replacement without English implementation text');
  T.schliesseEinstellungen(); w.MagnolieI18n.setLocale('en');
  w.MagnolieI18n.setLocale('de'); T.oeffneEinstellungen(); await wait();
  w.document.querySelector('#einst-tab-export').click(); await wait();
  ok(w.document.querySelector('#einst-seite-export').textContent.includes(beta.de[3]),
    'ICS export explains its unencrypted format separately from complete encrypted JSON backup');
  for (const [kind,label] of [['ics-termine','Appointments (.ics)'],['ics-aufgaben','Tasks (.ics)'],['ics-jahrestage','Anniversaries (.ics)']]) {
    const priorPasswordExport=messages.filter(m=>m.cmd==='tablet_export').length;
    const control=[...w.document.querySelectorAll('#einst-seite-export button')].find(item=>item.textContent===w.MagnolieI18n.gettext(label));
    assert.ok(control); control.click(); await wait(); await wait();
    const request=messages.filter(m=>m.cmd==='tablet_export_ics').at(-1);
    assert.equal(request.art,kind); assert.equal(Object.hasOwn(request,'daten'),false);
    assert.equal(messages.filter(m=>m.cmd==='tablet_export').length,priorPasswordExport);
    w.Tablet.receive({callback:'exportErgebnis',payload:{requestId:'stale',session:dom.authority().session,ok:true}});
    w.Tablet.receive({callback:'exportErgebnis',payload:{requestId:request.requestId,session:dom.authority().session,ok:false}});
    ok(w.document.getElementById('tablet-status').textContent===w.MagnolieI18n.gettext('Export failed.'),
      kind+' uses a bounded native-authority request without a password dialog and reports write failure');
  }
  T.schliesseEinstellungen(); w.MagnolieI18n.setLocale('en');
  w.Tablet.exportCalendar('ics-termine'); await wait(); await wait();
  const completedExport=messages.filter(m=>m.cmd==='tablet_export_ics').at(-1);
  w.Tablet.receive({callback:'exportErgebnis',payload:{requestId:completedExport.requestId,session:'old-page',ok:true}});
  assert.notEqual(w.document.getElementById('tablet-status').textContent,'Saved.');
  w.Tablet.receive({callback:'exportErgebnis',payload:{requestId:completedExport.requestId,session:dom.authority().session,ok:true,anzahl:3}});
  ok(w.document.getElementById('tablet-status').textContent==='Saved.','ICS export completion requires its correlated current-session native result');
  const originalExportCount=messages.filter(m=>m.cmd==='tablet_export_ics').length;
  assert.throws(()=>w.Tablet.exportCalendar('csv-termine'));
  failSave=true; T.daten().notizen[0].text='unsaved ICS export guard';
  w.Tablet.exportCalendar('ics-termine'); await wait(); await wait();
  ok(messages.filter(m=>m.cmd==='tablet_export_ics').length===originalExportCount,
    'ICS picker is not requested when preceding durable book save fails');
  failSave=false; T.speichereJetzt(); await wait();
  w.Tablet.exportCalendar('ics-termine'); await wait(); await wait();
  const cancelledExport=messages.filter(m=>m.cmd==='tablet_export_ics').at(-1);
  w.Tablet.receive({callback:'cancelled',payload:{requestId:cancelledExport.requestId}});
  ok(w.document.getElementById('tablet-status').textContent==='Cancel','SAF ICS cancellation has no successful export acknowledgement');
  const priorExports=messages.filter(x=>x.cmd==='tablet_export').length;
  failSave=true; T.daten().notizen[0].text='unsaved change';
  w.Tablet.action('tablet_export'); await wait();
  ok(messages.filter(x=>x.cmd==='tablet_export').length===priorExports,'SAF export is gated by durable save failure');
  failSave=false; T.speichereJetzt(); await wait();
  const token='native-selected-import';
  w.Tablet.receive({callback:'importCandidate',payload:{token,text:JSON.stringify(disk)}});
  const confirm=messages.findLast(x=>x.cmd==='tablet_replace');
  callbackForwarding(w,0,'DAV callbacks cannot mutate account UI or source selections during replacement');
  ok(confirm?.token===token && !Object.hasOwn(confirm,'text'),'restore authorization submits no imported body or file-supplied authority');
  const count=messages.filter(x=>x.cmd==='speichern').length;
  w.Tablet.receive({callback:'restoreFailed',payload:{token,outcome:'uncertain',text:'Import failed.'}});
  w.Tablet.receive({callback:'cancelled',payload:{token}});
  w.Tablet.receive({callback:'error',payload:'late unrelated error'});
  w.Tablet.receive({callback:'ready',payload:{session:confirm.session,revision:confirm.revision}});
  T.daten().notizen[0].text='stale A'; w.Tablet.flush(); T.speichereJetzt();
  w.Tablet.action('tablet_export'); await wait();
  ok(w.document.getElementById('schreibtisch').inert && messages.filter(x=>x.cmd==='speichern').length===count,
    'uncertain restore stays fenced through late cancel/error/ready and explicit save/pause flush');
  callbackForwarding(w,0,'DAV callbacks stay fenced after storage becomes uncertain');
  dom.window.close();
  dom=await open({holdReady:true});
  callbackForwarding(dom.window,0,'DAV callbacks are ignored before native initialization is acknowledged');
  dom.window.close();
  disk.einstellungen.ort = {land:'FR', feiertage:true, ferien:false};
  disk.einstellungen.adressen = {absender:'Synthetic address\n75001 Paris\nFrance', land:'FR', landCode:'FR'};
  disk.feiertage = [{id:'fr-public', von:'2027-05-01', bis:'2027-05-01', country:'FR',
    art:'public-holiday', name:'Fête du Travail', region:'', regions:[], nationwide:true}];
  dom=await open(); w=dom.window; T=w.OrganizerTest;
  try {
    const holidays=JSON.stringify(T.daten().feiertage);
    const prior=messages.length;
    T.oeffneEinstellungen();
    w.document.querySelector('#einst-tab-ort').click();
    function setLocation(selector, property, value) {
      const input=w.document.querySelector(selector);
      assert.ok(input,selector);
      input[property]=value;
      input.dispatchEvent(new w.Event('change',{bubbles:true}));
    }
    function checkMotif(iso, expected) {
      const cell=w.document.querySelector(`.wo-tag[data-appearance-date="${iso}"]`);
      assert.ok(cell,`Missing projected Week cell for ${iso}`);
      const motifs=[...cell.querySelectorAll('[data-appearance-watermark]')];
      assert.deepEqual(motifs.map(motif=>motif.dataset.appearanceWatermark),expected ? [expected] : [],iso);
      assert.ok(motifs.every(motif=>motif.getAttribute('aria-hidden')==='true'));
      if (expected==='memorial-gravestone') for (const part of ['headstone','memorial-cross','stone-base'])
        assert.ok(motifs[0].querySelector(`path[data-motif-part="${part}"]`)?.getAttribute('d'),part);
      if (expected?.includes('carnival')) {
        const svg=motifs[0], mask=expected==='carnival-mask'||expected==='valentine-carnival';
        for (const part of ['mask-outline','eyeholes','mouth'])
          assert.equal(!!svg.querySelector(`[data-motif-part="${part}"]`),mask,`${iso}: ${part}`);
        assert.equal(!!svg.querySelector('[data-motif-part="streamers"]'),!mask);
        if (expected.startsWith('valentine-')) for (const part of ['first-heart','second-heart'])
          assert.equal(svg.querySelectorAll(`[data-motif-part="${part}"]`).length,1);
      }
    }
    T.zustand().kalender.tag='2027-05-01';
    await T.wechsel('aufgaben'); await T.wechsel('kalender');
    assert.match(T.daten().einstellungen.adressen.absender, /Paris/);
    assert.equal(T.feiertageAm('2027-05-01',true).length,1);
    checkMotif('2027-05-01',null);
    assert.equal(w.document.querySelector('#ort-motiv-bestaetigen'), null);
    setLocation('#ort-land', 'value', 'DE');
    setLocation('#ort-land', 'value', 'FR');
    checkMotif('2027-05-01','may-lily-of-the-valley');
    assert.equal(w.document.querySelector('#ort-festtagsmotive').checked, true);
    setLocation('#ort-festtagsmotive', 'checked', false);
    checkMotif('2027-05-01',null);
    assert.equal(T.feiertageAm('2027-05-01',true).length,1);
    T.speichereJetzt();
    await wait();
    assert.equal(disk.einstellungen.ort.motivLand,'FR');
    assert.equal(disk.einstellungen.ort.festtagsmotive,false);
    const reopened=await open();
    try {
      const reopenedTest=reopened.window.OrganizerTest;
      reopenedTest.zustand().kalender.tag='2027-05-01';
      await reopenedTest.wechsel('aufgaben'); await reopenedTest.wechsel('kalender');
      assert.equal(reopened.window.document.querySelector(
        '.wo-tag[data-appearance-date="2027-05-01"] [data-appearance-watermark="may-lily-of-the-valley"]'),null);
      assert.deepEqual(JSON.parse(JSON.stringify(reopenedTest.daten().feiertage)),JSON.parse(holidays));
    } finally {reopened.window.close();}
    setLocation('#ort-festtagsmotive', 'checked', true);
    checkMotif('2027-05-01','may-lily-of-the-valley');
    ok(true,'Tablet holiday motif choice updates the calendar and survives book reopening independently of holiday data');
    // Fixed acceptance vectors from contracts/appearance-v1.md (Refs #853),
    // including the published Italian 1986 exception; never ask the model
    // under test to calculate its own expected dates or motifs.
    const nationalDays = [
      ['DE','2027-10-03','unity-gate'], ['AT','2027-10-26','neutrality-parliament'],
      ['CH','2027-08-01','swiss-lantern'], ['FR','2027-07-14','french-rosette'],
      ['NL','2025-04-26','kings-crown'], ['BE','2027-07-21','belgian-banner'],
      ['LU','2027-06-23','luxembourg-concert'], ['IT','2027-06-02','italian-ballot'],
      ['PL','2027-11-11','polish-banner'], ['LI','2027-08-15','liechtenstein-lights'],
      ['CZ','2027-10-28','czech-proclamation'], ['ES','2027-10-12','spanish-ribbon']
    ];
    const nationalBoundaries = [
      ['DE','1989-10-03',null], ['DE','1990-10-03','unity-gate'],
      ['AT','1964-10-26',null], ['AT','1965-10-26','neutrality-parliament'],
      ['CH','1993-08-01',null], ['CH','1994-08-01','swiss-lantern'],
      ['FR','1879-07-14',null], ['FR','1880-07-14','french-rosette'],
      ['BE','1889-07-21',null], ['BE','1890-07-21','belgian-banner'],
      ['LU','1963-06-23',null], ['LU','1964-06-23','luxembourg-concert'],
      ['LI','1939-08-15',null], ['LI','1940-08-15','liechtenstein-lights'],
      ['CZ','1992-10-28',null], ['CZ','1993-10-28','czech-proclamation'],
      ['ES','1981-10-12',null], ['ES','1982-10-12','spanish-ribbon'],
      ['NL','2013-04-27',null], ['NL','2014-04-26','kings-crown'],
      ['NL','2014-04-27',null], ['NL','2026-04-26',null], ['NL','2026-04-27','kings-crown'],
      ['IT','1946-06-02',null], ['IT','1947-06-02','italian-ballot'], ['IT','1948-06-02','italian-ballot'],
      ['IT','1976-06-02','italian-ballot'], ['IT','1977-06-02',null], ['IT','1977-06-05','italian-ballot'],
      ['IT','1986-06-01',null], ['IT','1986-06-02','italian-ballot'], ['IT','1987-06-07','italian-ballot'],
      ['IT','2000-06-02',null], ['IT','2000-06-04','italian-ballot'],
      ['IT','2001-06-02','italian-ballot'], ['IT','2001-06-03',null],
      ['PL','1936-11-11',null], ['PL','1937-11-11','polish-banner'], ['PL','1938-11-11','polish-banner'],
      ['PL','1939-11-11',null], ['PL','1988-11-11',null], ['PL','1989-11-11','polish-banner']
    ];
    assert.deepEqual(fs.readFileSync(path.join(web,'appearance.js')),
      fs.readFileSync(path.join(root,'../magnolie-organizer/web/appearance.js')));
    assert.equal(new Set(nationalDays.map(([country])=>country)).size,12);
    let nationalCases = 0;
    async function checkNational(country, date, expected) {
      T.oeffneEinstellungen();
      w.document.querySelector('#einst-tab-ort').click();
      setLocation('#ort-land','value',country);
      w.document.querySelector('#einstellungen-zu').click();
      assert.ok(w.document.querySelector('#einstellungen-schleier').classList.contains('verborgen'));
      T.zustand().kalender.tag=date;
      await T.wechsel('aufgaben'); await T.wechsel('kalender');
      checkMotif(date,expected);
      if (expected) {
        const svg=w.document.querySelector(`.wo-tag[data-appearance-date="${date}"] [data-appearance-watermark]`);
        const paths=[...svg.querySelectorAll('path')];
        assert.equal(svg.getAttribute('focusable'),'false');
        assert.ok(paths.length>0 && paths.every(part=>part.getAttribute('d')?.trim()),`${country} ${date}: empty SVG`);
      }
      nationalCases++;
    }
    // Keep the same German UI for every country, including shared-language
    // countries. Only the explicit calendar selection may choose the motif.
    w.MagnolieI18n.setLocale('de');
    assert.equal(w.document.documentElement.lang,'de','national matrix requires the actual German catalog');
    for (const [country,date,motif] of nationalDays) {
      await checkNational(country,date,motif);
      for (const offset of [-1,1]) {
        const neighbor=new Date(Date.parse(date+'T12:00:00Z')+offset*86400000).toISOString().slice(0,10);
        await checkNational(country,neighbor,null);
      }
      await checkNational(country==='FR'?'DE':'FR',date,null);
      await checkNational('',date,null);
    }
    for (const vector of nationalBoundaries) await checkNational(...vector);
    assert.equal(nationalCases,102);
    assert.equal(JSON.stringify(T.daten().feiertage),holidays);
    ok(true,'all 12 national motifs: 102 projected Week cases cover neighbors, wrong/missing country and historical boundaries');
    w.MagnolieI18n.setLocale('en');
    T.oeffneEinstellungen();
    w.document.querySelector('#einst-tab-ort').click();
    for(const [country, date, motif] of [
      ['DE','2026-12-24','santa'],['DE','2026-12-25','christmas-tree'],
      ['DE','2026-12-26','christmas-tree'],['FR','2026-12-26',null],
      ['RU','2026-01-06','santa'],['RU','2026-01-07','christmas-tree'],
      ['RU','2026-12-24',null],['','2026-12-25',null],
      ['CH','2027-08-01','swiss-lantern'],['NL','2025-04-26','kings-crown'],['CZ','2027-10-28','czech-proclamation'],
      ['NL','1999-12-05',null],['NL','2000-12-05','pakjesavond-shoe'],['NL','2027-12-05','pakjesavond-shoe'],
      ['NL','2027-12-06','boots'],['BE','2027-12-05',null],
      ['PL','1950-11-01',null],['PL','1951-11-01','polish-memorial-lights'],['PL','2027-11-01','polish-memorial-lights'],
      ['PL','2027-11-02',null],['PL','2027-11-11','polish-banner'],['CZ','2027-11-01',null],
      ['FR','2001-05-01',null],['FR','2002-05-01','may-lily-of-the-valley'],
      ['FR','2027-04-30',null],['FR','2027-05-02',null],['BE','2027-05-01',null],
      ['ES','2027-01-06','three-kings'],['IT','2027-01-06','befana-stocking'],['DE','2027-01-06',null],
      ['DE','2027-02-14','valentine-hearts'],['DE','1994-02-14','valentine-carnival-streamers'],
      ['DE','2024-02-14','valentine-carnival-streamers'],['DE','2040-02-14','valentine-carnival'],
      ['DE','2026-02-16','carnival-streamers'],['DE','2026-02-17','carnival-mask'],['DE','2026-02-18','carnival-streamers'],
      ['DE','2027-02-08','carnival-streamers'],['DE','2027-02-09','carnival-mask'],['DE','2027-02-10','carnival-streamers'],
      ['DE','2028-02-28','carnival-streamers'],['DE','2028-02-29','carnival-mask'],['DE','2028-03-01','carnival-streamers'],
      ['DE','2027-02-07',null],['DE','2027-02-11',null],['AT','2027-02-08',null],
      ['FR','2027-02-09',null],['CH','2027-02-10',null],['','2027-02-09',null],
      ['DE','2027-05-06','father-handcart'],['DE','2027-05-09','mother-rose'],['DE','2027-06-01','childrens-candies'],
      ['DE','2027-09-20','childrens-candies'],['DE','2027-10-31','halloween-pumpkin'],
      ['DE','2026-11-22','memorial-gravestone'],['DE','2028-11-26','memorial-gravestone'],
      ['DE','2026-11-21',null],['DE','2026-11-23',null],
      ['FR','2026-11-22',null],['AT','2026-11-22',null],['','2026-11-22',null],
      ['DE','2027-11-20',null],['DE','2027-04-30',null]
    ]) {
      if(T.daten().einstellungen.ort.land!==country) setLocation('#ort-land','value',country);
      T.zustand().kalender.tag=date;
      await T.wechsel('aufgaben'); await T.wechsel('kalender');
      checkMotif(date,motif);
    }
    setLocation('#ort-region','value','DE-SN');
    checkMotif('2027-04-30','walpurgis-broom');
    setLocation('#ort-alle-regionen','checked',true);
    checkMotif('2027-04-30',null);
    setLocation('#ort-alle-regionen','checked',false);
    checkMotif('2027-04-30',null);
    setLocation('#ort-region','value','DE-BE');
    checkMotif('2027-04-30',null);
    setLocation('#ort-region','value','DE-SN');
    checkMotif('2027-04-30','walpurgis-broom');
    for (const [country,date,flames,expected] of [
      ['DE','2026-11-29',1,['advent']], ['DE','2026-12-06',2,['advent','boots']],
      ['DE','2026-12-13',3,['advent']], ['DE','2026-12-20',4,['advent']],
      ['AT','2028-12-24',4,['advent','santa']], ['FR','2026-12-06',0,['boots']]
    ]) {
      setLocation('#ort-land','value',country);
      T.zustand().kalender.tag=date;
      await T.wechsel('aufgaben'); await T.wechsel('kalender');
      const cell=w.document.querySelector(`.wo-tag[data-appearance-date="${date}"]`);
      assert.deepEqual([...cell.querySelectorAll('[data-appearance-watermark]')].map(icon=>icon.dataset.appearanceWatermark),expected);
      assert.equal(cell.querySelectorAll('[data-motif-part="advent-flame"]').length,flames);
    }
    assert.equal(JSON.stringify(T.daten().feiertage),holidays);
    assert.ok(!messages.slice(prior).some(message=>message.cmd==='feiertage'||/tray_darstellung_test/.test(message.cmd)));
    ok(true,'projected Week motifs follow calendar date and explicit country/state without changing holiday data');
  } finally { dom.window.close(); }
  disk=null;
  const branded=await open({contributor:true});
  try {
    const bw=branded.window;
    const bd=bw.document;
    bw.OrganizerTest.oeffneEinstellungen();
    bd.querySelector('#einst-tab-ueber').click();
    const key=bd.querySelector('#contributor-key');
    const unlock=bd.querySelector('#contributor-freischalten');
    assert.ok(bd.querySelector('#contributor-wasserzeichen') && key.type==='password' && !unlock.disabled);
    key.value='wrong'; unlock.click();
    await wait();
    assert.ok(bd.querySelector('#contributor-wasserzeichen') && !unlock.disabled);
    assert.equal(disk?.einstellungen.allgemein.contributorFreigeschaltet ?? false,false);
    key.value='abc'; unlock.click();
    await wait(); await wait();
    assert.equal(bd.querySelector('#contributor-wasserzeichen,#contributor-key'),null);
    assert.equal(disk.einstellungen.allgemein.contributorFreigeschaltet,true);
    assert.ok(!JSON.stringify(disk).includes('"key":"abc"'));
    ok(true,'configured Tablet branding uses the About column and persists only the verified unlock flag');
  } finally { branded.window.close(); }
  const reopened=await open({contributor:true});
  try {
    reopened.window.OrganizerTest.oeffneEinstellungen();
    reopened.window.document.querySelector('#einst-tab-ueber').click();
    ok(!reopened.window.document.querySelector('#contributor-wasserzeichen,#contributor-key'),
       'Tablet branding remains removed after reopening the saved book');
  } finally { reopened.window.close(); }
  disk=null;
  const duplicates = await open();
  try {
    const {document: doc, OrganizerTest: book, Tablet, webkit} = duplicates.window;
    const data = book.daten();
    const fixture = book.normalisiere({
      kontakte: [
        {id:'duplicate-a', uid:'duplicate-a-uid', vorname:'Same', nachname:'Person',
          notiz:'Local note', email:'same@example.test'},
        {id:'duplicate-b', uid:'duplicate-b-uid', vorname:'Same', nachname:'Person',
          notiz:'Other note', firma:'Source Office', email:'same@example.test'}
      ],
      aufgaben: [{id:'duplicate-task', uid:'duplicate-task-uid', titel:'Keep the task link', kontaktId:'duplicate-b'}]
    });
    data.kontakte = fixture.kontakte;
    data.aufgaben = fixture.aufgaben;
    data.einstellungen.papierkorb.an = true;
    const startMerge = async () => {
      book.oeffneEinstellungen();
      doc.querySelector('#einst-tab-adressen').click();
      [...doc.querySelectorAll('button')].find(button => button.textContent === 'Merge duplicate contact cards').click();
      await wait(); await wait();
      const decision = doc.querySelector('[data-import-entscheidung]');
      assert.ok(decision, 'true duplicate must open the regular review');
      decision.value = 'merge';
      decision.dispatchEvent(new duplicates.window.Event('change'));
      const start = messages.length;
      doc.querySelector('[data-import-anwenden]').click();
      await wait(); await wait();
      const request = messages.slice(start).findLast(message => message.cmd === 'mutations_snapshot');
      assert.equal(request?.reason, 'pre-contact-merge');
      assert.deepEqual({session:request.session, revision:request.revision}, duplicates.authority());
      assert.equal(data.kontakte.length, 2, 'merge must wait for its checkpoint');
      return request;
    };
    const start = messages.length;
    assert.throws(() => webkit.messageHandlers.bridge.postMessage(JSON.stringify(
      {cmd:'mutations_snapshot', reason:'pre-contact-unrelated', token:'other'}
    )));
    assert.equal(messages.length, start, 'unrelated deletion checkpoints stay unavailable');
    const failed = await startMerge();
    Tablet.receive({callback:'mutationsSnapshot', payload:{...failed, ok:false}});
    assert.equal(data.kontakte.length, 2);
    assert.equal(data.papierkorb.length, 0);
    const stale = await startMerge();
    Tablet.receive({callback:'mutationsSnapshot', payload:{...stale, revision:webcrypto.randomUUID(), ok:true}});
    assert.equal(data.kontakte.length, 2);
    assert.equal(data.papierkorb.length, 0);
    const confirmed = await startMerge();
    Tablet.receive({callback:'mutationsSnapshot', payload:{...confirmed, ok:true}});
    book.speichereJetzt();
    await wait(); await wait();
    assert.equal(disk.kontakte.length, 1);
    assert.equal(disk.aufgaben[0].kontaktId, disk.kontakte[0].id);
    assert.ok(disk.kontakte[0].notiz.includes('Local note') && disk.kontakte[0].notiz.includes('Other note'));
    assert.equal(disk.papierkorb.length, 1);
    ok(true,'an explicit duplicate merge waits for the current Tablet checkpoint and keeps notes and links');
  } finally { duplicates.window.close(); }
  const mergedContacts = await open();
  try {
    const book = mergedContacts.window.OrganizerTest.daten();
    assert.equal(book.kontakte.length, 1);
    assert.equal(book.aufgaben[0].kontaktId, book.kontakte[0].id);
    ok(book.papierkorb.length === 1,'fresh Tablet projection loads the merged card, task link and archived duplicate');
  } finally { mergedContacts.window.close(); }
  const firstPhoto = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAIAAADYYG7QAAAARUlEQVR4nO3OsQEAEADAMPz/M7slI0NzQeYef1mvA7dCUkgKSSEpJIWkkBSSQlJICkkhKSSFpJAUkkJSSApJISkkhaSQHEnhAV+0eRpfAAAAAElFTkSuQmCC';
  const secondPhoto = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAIAAADYYG7QAAAARklEQVR4nO3OsQEAEADAMFzudLulI0NyQebY4yvrdeAmVISKUBEqQkWoCBWhIlSEilARKkJFqAgVoSJUhIpQESpCRagIlQPMPgDgNw6LvQAAAABJRU5ErkJggg==';
  disk=null;
  const photoBook = await open();
  try {
    const {document: doc, OrganizerTest: book, Tablet} = photoBook.window;
    const data = book.daten();
    data.kontakte = book.normalisiere({kontakte:[{
      id:'photo-card', uid:'photo-card-uid', vorname:'Synthetic', nachname:'Abel', foto:firstPhoto,
      fotoAlternativen:[{foto:secondPhoto, quellen:['local']}]
    }]}).kontakte;
    data.einstellungen.adressen.foto = true;
    await book.wechsel('adressen');
    doc.querySelector('[data-fokus="kontakt:photo-card"]').click();
    await wait();
    doc.querySelector('.kontakt-karte .kontakt-foto-auswahl').click();
    const photoOption = [...doc.querySelectorAll('.kontakt-foto-option')]
      .find(button => button.querySelector('img')?.getAttribute('src') === secondPhoto);
    assert.ok(photoOption, 'stored contact photo must be selectable from the normal card');
    const start = messages.length;
    const selectPhoto = async () => {
      const after = messages.length;
      photoOption.click();
      await wait(); await wait();
      const request = messages.slice(after).findLast(message => message.cmd === 'mutations_snapshot');
      assert.equal(request?.reason, 'pre-contact');
      assert.deepEqual({session:request.session, revision:request.revision}, photoBook.authority());
      assert.equal(data.kontakte[0].foto, firstPhoto, 'photo change must wait for the checkpoint');
      return request;
    };
    const failed = await selectPhoto();
    Tablet.receive({callback:'mutationsSnapshot', payload:{...failed, ok:false}});
    assert.ok(doc.querySelector('.kontakt-foto-dialog .einst-warnung').textContent);
    assert.equal(data.kontakte[0].foto, firstPhoto);
    const allowed = await selectPhoto();
    Tablet.receive({callback:'mutationsSnapshot', payload:{...allowed, ok:true}});
    for (let attempt=0; attempt<30 && doc.querySelector('.kontakt-foto-dialog'); attempt++) await wait();
    assert.equal(doc.querySelector('.kontakt-foto-dialog'), null);
    assert.equal(disk.kontakte[0].foto, secondPhoto);
    assert.equal(disk.kontakte[0].fotoManuell, true);
    assert.deepEqual(disk.kontakte[0].fotoAlternativen.map(item => item.foto), [firstPhoto]);
    assert.equal(disk.papierkorb.length, 0);
    assert.ok(!messages.slice(start).some(message => /^(telefon_kontakt|android_systemimport|sync_)/.test(message.cmd)));
    ok(true,'contact photo selection retains its alternative and avoids Trash or provider commands after the checkpoint');
  } finally { photoBook.window.close(); }
  const reopenedPhoto = await open();
  try {
    const w = reopenedPhoto.window, doc = w.document, book = w.OrganizerTest, data = book.daten();
    assert.equal(data.kontakte[0].foto, secondPhoto);
    ok(data.papierkorb.length === 0,'fresh Tablet projection retains the contact photo without a Trash item');
    await book.wechsel('adressen');
    doc.querySelector('[data-fokus="kontakt:photo-card"]').click();
    await wait();
    doc.querySelector('.kontakt-karte .kontakt-foto-auswahl').click();
    const dialog = doc.querySelector('.kontakt-foto-dialog');
    const choose = [...dialog.querySelectorAll('button')].find(button => button.textContent === 'Choose local image…');
    assert.ok(choose);
    await wait();
    assert.ok(dialog.querySelector('input[type="file"]').disabled, 'generic file input stays disabled');
    const pick = () => {
      const start = messages.length;
      choose.click();
      const request = messages.slice(start).find(message => message.cmd === 'tablet_contact_photo');
      assert.ok(request, 'the contact action must open the typed native picker');
      assert.deepEqual({session:request.session, revision:request.revision}, reopenedPhoto.authority());
      return request;
    };
    const finish = payload => w.Tablet.receive({callback:'contactPhotoPicked', payload});
    const cancelled = pick();
    finish({...cancelled, cancelled:true});
    assert.equal(data.kontakte[0].foto, secondPhoto);
    const stale = pick();
    finish({...stale, revision:'old-revision', ok:true, mimeType:'image/png', base64:firstPhoto.split(',')[1]});
    assert.equal(data.kontakte[0].foto, secondPhoto);
    assert.ok(dialog.querySelector('.einst-warnung').textContent);

    // Keep File and FileReader real; jsdom does not decode images.
    w.Image = class { set src(value) { if (value) queueMicrotask(() => this.onerror?.()); } };
    const damaged = pick();
    const beforeFailure = messages.length;
    finish({...damaged, ok:true, mimeType:'image/png', base64:firstPhoto.split(',')[1]});
    for (let attempt=0; attempt<30 && !dialog.querySelector('.einst-warnung').textContent.includes('image format'); attempt++) await wait();
    assert.match(dialog.querySelector('.einst-warnung').textContent, /image format/);
    assert.equal(data.kontakte[0].foto, secondPhoto);
    assert.ok(!messages.slice(beforeFailure).some(message => message.cmd === 'mutations_snapshot'));

    let finishDecoding;
    w.Image = class {
      constructor() { this.width = this.height = 48; }
      set src(value) { if (value) finishDecoding = () => this.onload?.(); }
    };
    const pendingDecode = pick();
    finish({...pendingDecode, ok:true, mimeType:'image/png', base64:firstPhoto.split(',')[1]});
    for (let attempt=0; attempt<30 && !finishDecoding; attempt++) await wait();
    assert.ok(finishDecoding);
    data.einstellungen.erinnerung.an = !data.einstellungen.erinnerung.an;
    book.speichereJetzt();
    await new Promise((resolve, reject) => w.MagnolieTabletActions.persist(resolve, reject));
    assert.notEqual(reopenedPhoto.authority().revision, pendingDecode.revision);
    const afterSave = messages.length;
    finishDecoding();
    assert.equal(data.kontakte[0].foto, secondPhoto);
    assert.ok(!messages.slice(afterSave).some(message => message.cmd === 'mutations_snapshot'));

    const newPhoto = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAADAAAAAwCAIAAADYYG7QAAAASElEQVR4nO3OoQHAIBAAsYf9d249JhLEZYKsmW9esm8HToWkkBSSQlJICkkhKSSFpJAUkkJSSApJISkkhaSQFJJCUkgKSSH5AUfjAV8gKmuXAAAAAElFTkSuQmCC';
    let decoded = '';
    w.Image = class {
      constructor() { this.width = this.height = 48; }
      set src(value) { if (value) { decoded = value; queueMicrotask(() => this.onload?.()); } }
    };
    const request = pick();
    const start = messages.length;
    finish({...request, ok:true, mimeType:'image/png', base64:newPhoto.split(',')[1]});
    for (let attempt=0; attempt<30 && !messages.slice(start).some(message => message.cmd === 'mutations_snapshot'); attempt++) await wait();
    assert.equal(decoded, newPhoto);
    assert.equal(data.kontakte[0].foto, secondPhoto);
    const checkpoint = messages.slice(start).find(message => message.cmd === 'mutations_snapshot');
    assert.equal(checkpoint?.reason, 'pre-contact');
    w.Tablet.receive({callback:'mutationsSnapshot', payload:{...checkpoint, ok:true}});
    for (let attempt=0; attempt<30 && doc.querySelector('.kontakt-foto-dialog'); attempt++) await wait();
    assert.equal(doc.querySelector('.kontakt-foto-dialog'), null);
    assert.equal(disk.kontakte[0].foto, newPhoto);
    assert.equal(disk.papierkorb.length, 0);
    ok(true,'typed photo result goes through FileReader and the durable contact checkpoint before saving');
  } finally { reopenedPhoto.window.close(); }
  disk = null;
  const draftPhotos = await open();
  try {
    const w = draftPhotos.window, doc = w.document, book = w.OrganizerTest;
    const data = book.daten();
    data.einstellungen.adressen.foto = true;
    book.speichereJetzt();
    await wait();
    const until = async (test, label) => {
      for (let attempt=0; attempt<40; attempt++) {
        const found = test();
        if (found) return found;
        await wait();
      }
      assert.fail(label);
    };
    const click = (scope, label) => {
      const button = [...scope.querySelectorAll('button')].find(item => item.textContent.trim() === label);
      assert.ok(button && !button.disabled, label);
      button.click();
    };
    const start = messages.length;
    const pick = action => {
      const after = messages.length;
      action();
      const request = messages.slice(after).find(message => message.cmd === 'tablet_contact_photo');
      assert.ok(request, 'draft must use the native image picker');
      return request;
    };
    const reply = (request, payload) => w.Tablet.receive({callback:'contactPhotoPicked', payload:{...request, ...payload}});
    const selected = {ok:true, mimeType:'image/png', base64:firstPhoto.split(',')[1]};
    w.Image = class {
      constructor() { this.width = this.height = 48; }
      set src(value) { if (value) queueMicrotask(() => this.onload?.()); }
    };
    const beginContact = async () => {
      click(doc.querySelector('#kopf-links'), 'New');
      return until(() => doc.querySelector('.kontakt-formular.neu'), 'new contact editor');
    };
    await book.wechsel('adressen');
    let form = await beginContact();
    assert.ok(form.querySelector('#kontakt-foto-datei').disabled);
    reply(pick(() => click(form, 'Choose photo…')), {cancelled:true});
    assert.ok(form.querySelector('.kontakt-foto.vorschau').classList.contains('verborgen'));
    const late = pick(() => click(form, 'Choose photo…'));
    click(form, 'Cancel');
    await until(() => !form.isConnected, 'unmodified draft closes');
    reply(late, selected);
    assert.equal(data.kontakte.length, 0);

    form = await beginContact();
    const lastName = form.querySelector('#kontakt-nachname');
    lastName.value = 'Abel';
    lastName.dispatchEvent(new w.Event('input', {bubbles:true}));
    const preview = form.querySelector('.kontakt-foto.vorschau');
    const choose = () => pick(() => click(form, 'Choose photo…'));
    reply(choose(), {ok:false});
    assert.ok(preview.classList.contains('verborgen'));
    reply(choose(), selected);
    await until(() => preview.getAttribute('src') === firstPhoto, 'local image displayed in contact draft');
    assert.equal(data.kontakte.length, 0);
    assert.equal(disk.kontakte.length, 0);
    click(form, 'Remove photo');
    assert.ok(preview.classList.contains('verborgen'));
    reply(choose(), selected);
    await until(() => preview.getAttribute('src') === firstPhoto, 'second choice after removal');
    click(form, 'Create contact');
    book.speichereJetzt();
    await until(() => disk.kontakte.some(card => card.foto === firstPhoto), 'normal contact save persists photo');

    click(doc.querySelector('#kopf-links'), 'Own profile');
    const profile = await until(() => doc.querySelector('.kontakt-formular.eigenes-profil'), 'first own-profile editor');
    const profileName = profile.querySelector('#kontakt-nachname');
    profileName.value = 'Synthetic';
    profileName.dispatchEvent(new w.Event('input', {bubbles:true}));
    const chooseProfile = async (profileForm, image) => {
      click(profileForm, 'Choose photo…');
      const dialog = await until(() => doc.querySelector('.kontakt-foto-dialog'), 'own-profile draft dialog');
      reply(pick(() => click(dialog, 'Choose local image…')),
        {ok:true, mimeType:'image/png', base64:image.split(',')[1]});
      await until(() => profileForm.querySelector('.kontakt-foto.vorschau')?.src === image, 'own-profile draft preview');
    };
    await chooseProfile(profile, firstPhoto);
    assert.ok(!disk.eigenesProfil?.data?.foto);
    click(profile, 'Save');
    book.speichereJetzt();
    await until(() => disk.eigenesProfil?.data?.foto === firstPhoto, 'first profile save persists the image');
    const savedProfileCard = await until(() => doc.querySelector('.kontakt-karte'), 'saved own-profile card');
    click(savedProfileCard, 'Edit');
    const editProfile = await until(() => doc.querySelector('.kontakt-formular.eigenes-profil'), 'existing own-profile editor');
    await chooseProfile(editProfile, secondPhoto);
    assert.equal(disk.eigenesProfil.data.foto, firstPhoto);
    click(editProfile, 'Cancel');
    click(await until(() => doc.querySelector('.aenderungen-dialog'), 'discard choice'), 'Discard');
    await until(() => !editProfile.isConnected, 'own-profile draft discarded');
    assert.equal(data.eigenesProfil.data.foto, firstPhoto);
    assert.ok(!messages.slice(start).some(message => message.cmd === 'mutations_snapshot'));
    ok(true,'normal contact and own-profile editors use the scoped picker and save only on explicit submission');
  } finally { draftPhotos.window.close(); }
  const reopenedDraftPhotos = await open();
  try {
    const data = reopenedDraftPhotos.window.OrganizerTest.daten();
    assert.equal(data.kontakte[0].foto, firstPhoto);
    assert.equal(data.eigenesProfil.data.foto, firstPhoto);
    ok(data.papierkorb.length === 0,'saved contact and profile pictures reopen without a Trash entry');
  } finally { reopenedDraftPhotos.window.close(); }
  disk=null;
  const contacts = await open();
  try {
    const {document: doc, OrganizerTest: book, Tablet} = contacts.window;
    const data = book.daten();
    data.kontakte.push({id:'trash-contact', uid:'trash-contact-uid', vorname:'Synthetic', nachname:'Abel'});
    data.aufgaben.push({id:'linked-task', uid:'linked-task-uid', titel:'Synthetic linked task', kontaktId:'trash-contact'});
    data.einstellungen.papierkorb.an = true;
    await book.wechsel('adressen');
    doc.querySelector('[data-fokus="kontakt:trash-contact"]').click();
    await wait();
    let removalStart;
    const remove = () => {
      removalStart = messages.length;
      [...doc.querySelectorAll('.kontakt-karte button')]
        .find(button => button.textContent === 'Delete').click();
    };
    const respond = request => Tablet.receive({callback:'mutationsSnapshot', payload: request});
    const currentRequest = () => {
      const requests = messages.slice(removalStart).filter(message => message.cmd === 'mutations_snapshot');
      assert.equal(requests.length, 1, 'contact deletion must request exactly one checkpoint');
      return requests[0];
    };
    const pending = () => {
      assert.equal(data.kontakte.length, 1, 'contact must stay until an authorized durable snapshot');
      assert.equal(data.papierkorb.length, 0);
    };

    remove();
    assert.ok(!doc.querySelector('#dialog-schleier').classList.contains('verborgen'));
    doc.querySelector('#dialog-ja').click();
    await wait(); await wait();
    const failed = currentRequest();
    assert.equal(failed.reason, 'pre-contact-delete');
    assert.deepEqual({session:failed.session, revision:failed.revision}, contacts.authority());
    pending();
    respond({...failed, ok:false});
    pending();

    data.einstellungen.papierkorb.kontaktNurEndgueltigFragen = true;
    remove();
    assert.ok(doc.querySelector('#dialog-schleier').classList.contains('verborgen'));
    await wait(); await wait();
    const stale = currentRequest();
    assert.notEqual(stale.token, failed.token);
    respond({...stale, revision:'old-revision', ok:true});
    respond({...stale, ok:true});
    pending();

    remove();
    await wait(); await wait();
    const allowed = currentRequest();
    assert.notEqual(allowed.token, stale.token);
    respond({...allowed, session:'other-session', ok:true});
    pending();
    respond({...allowed, ok:true});
    book.speichereJetzt();
    await wait(); await wait();
    assert.equal(disk.kontakte.length, 0);
    assert.equal(disk.aufgaben[0].kontaktId, '');
    assert.equal(disk.papierkorb.length, 1);
    assert.equal(disk.papierkorb[0].eintrag.id, 'trash-contact');
    assert.equal(disk.papierkorb[0].nur_manuell, true);
    ok(true,'contact deletion waits for a successful current Tablet checkpoint, then saves to Trash');
  } finally { contacts.window.close(); }
  const trash = await open();
  try {
    const {document: doc, OrganizerTest: book} = trash.window;
    assert.equal(book.daten().papierkorb[0].eintrag.id, 'trash-contact');
    book.oeffneEinstellungen();
    doc.querySelector('#einst-tab-sicherheit').click();
    [...doc.querySelectorAll('#papierkorb-liste button')].find(button => button.textContent === 'Restore').click();
    book.speichereJetzt();
    await wait(); await wait();
    assert.equal(disk.papierkorb.length, 0);
    assert.equal(disk.kontakte[0].id, 'trash-contact');
    assert.equal(disk.aufgaben[0].kontaktId, 'trash-contact');
    ok(true,'the reopened Tablet Trash restores the contact and its available task link');
  } finally { trash.window.close(); }
  // #258: off-mode local times need their former zone before the Tablet commits a new one.
  disk = { ...disk, termine: [
    {id:'regional-local',titel:'Local time',datum:'2030-01-15',zeit:'09:00',endZeit:'10:00',icsRoundtrip:[]},
    {id:'regional-utc',titel:'UTC time',datum:'2030-01-15',zeit:'09:00',icsRoundtrip:['DTSTART:20300115T080000Z']},
    {id:'regional-day',titel:'Day',datum:'2030-01-15',icsRoundtrip:[]}],
    aufgaben:[{id:'regional-task',titel:'Local due',faellig:'2030-01-15',faelligZeit:'09:00',icsRoundtrip:[]}] };
  disk.einstellungen.regional={...disk.einstellungen.regional,language:'en',timeZone:'Europe/Berlin',timeZoneManagement:'off'};
  const regionDom=await open();
  try {
    const {document:doc, OrganizerTest:book}=regionDom.window;
    book.oeffneEinstellungen();
    doc.querySelector('#einst-tab-regional').click(); await wait();
    const post=regionDom.window.TabletNative.postMessage;
    let held;
    regionDom.window.TabletNative.postMessage=function(text) {
      const m=JSON.parse(text);
      if (m.cmd==='speichern' && JSON.parse(m.text).einstellungen.regional.timeZone==='Asia/Tokyo') {
        held=text;
        return; // Hold the real ACK until all negative probes have settled.
      }
      return post.call(this,text);
    };
    doc.querySelector('#regional-zeitzone').value='Asia/Tokyo';
    doc.querySelector('#regional-speichern').click(); await wait(); await wait();
    assert.ok(held,'regional save reached the native bridge');
    const save=JSON.parse(held);
    const saved=()=>doc.querySelector('#tablet-status').textContent.includes('Regional settings saved.');
    assert.equal(saved(),false,'no regional success before any ACK');
    const rejectAck=async (id,revision,label)=>{
      regionDom.window.Tablet.receive({callback:'gespeichert',payload:{
        session:save.session,expectedRevision:save.revision,id,ok:true,revision}});
      await wait();
      assert.equal(saved(),false,label+': no premature regional success');
      assert.ok(regionDom.window.MagnolieTabletActions.currentSave(save.id),label+': original save still pending');
    };
    await rejectAck(save.id+1000,webcrypto.randomUUID(),'unrelated save ID');
    await rejectAck(save.id,save.revision,'unchanged revision');
    for (const invalid of [null,42,'','unrelated','AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA',
      'aaaaaaaa-aaaa-1aaa-8aaa-aaaaaaaaaaaa','aaaaaaaa-aaaa-4aaa-7aaa-aaaaaaaaaaaa',
      'aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa-extra'])
      await rejectAck(save.id,invalid,'invalid revision '+String(invalid));
    regionDom.window.TabletNative.postMessage=post;
    post.call(regionDom.window.TabletNative,held);
    await wait(); await wait();
    assert.notEqual(regionDom.authority().revision,save.revision);
    assert.equal(disk.einstellungen.regional.timeZone,'Asia/Tokyo');
    assert.equal(saved(),true,'regional success only after the fresh native UUID-v4 ACK');
    assert.ok(disk.termine.find(x=>x.id==='regional-local').icsRoundtrip.includes('DTSTART;TZID=Europe/Berlin:20300115T090000'));
    assert.ok(disk.aufgaben.find(x=>x.id==='regional-task').icsRoundtrip.includes('DUE;TZID=Europe/Berlin:20300115T090000'));
    assert.ok(disk.termine.find(x=>x.id==='regional-utc').icsRoundtrip.includes('DTSTART:20300115T080000Z'));
    assert.ok(!disk.termine.find(x=>x.id==='regional-day').icsRoundtrip.some(line=>line.startsWith('DTSTART;TZID=')));
    ok(true,'Tablet zone change stores previous local anchors with new zone after native SaveACK');
  } finally { regionDom.window.close(); }
  await wait();
  assert.equal(browserErrors.length,0,browserErrors.map(e=>String(e)).join('\n'));
  ok(true,'no uncaught browser errors, including teardown');
  // Read-only execution of the existing cross-platform shared contract vectors.
  execFileSync(process.execPath,[path.join(root,'../magnolie-organizer-windows/tests/personal-custom-consent.js')],{stdio:'inherit'});
  passed++;
  const vectors=JSON.parse(fs.readFileSync(path.join(root,'../contracts/personal-custom-consent-v4-vectors.json')));
  const start=projected.indexOf('  function personalSyncKanonisch(');
  const end=projected.indexOf('  function personalSyncAutoEntscheidung(',start);
  const contract=vm.runInNewContext(projected.slice(start,end)+'\n({personalSyncCustomSourceId,personalSyncCustomAllowed});',
    {TextEncoder,crypto:webcrypto});
  for(const v of vectors.identities) assert.equal(await contract.personalSyncCustomSourceId(vectors.source_id,v.item_id),v.id);
  ok(!contract.personalSyncCustomAllowed(vectors.local,vectors.revoked,[4],[4],true,true,
    vectors.revoked.epoch,vectors.local.epoch,vectors.revoked.revision,vectors.local.revision),
    'projected core passes shared custom identity/revocation vectors');
  execFileSync(process.execPath,[path.join(root,'tests/calendar-export-ui.cjs')],{stdio:'inherit',env:process.env});
  ok(true,'standard web gate verifies actual imported/saved alarm golden, current canonical normalizers and the unchanged published reference');
  passed+=await require('../../port-adapters/tests/display-alarm-roundtrip.cjs')({web,platform:'tablet'});
  passed+=require('../../port-adapters/tests/legacy-display.cjs')({web,platform:'tablet'});
  passed+=require('../../port-adapters/tests/drawing-finish.cjs')({web});
  const drawingHistory=require('../../port-adapters/tests/drawing-history.cjs')(read('zeichenblatt.js'));
  for(const result of drawingHistory) ok(result.pass,'projected drawing history #954: '+JSON.stringify(result));
  passed+=await require('../../port-adapters/tests/occurrence-identity.cjs')({web,platform:'tablet'});
  passed+=await require('../../port-adapters/tests/domains-host.cjs')({web});
  const manifest=JSON.parse(fs.readFileSync(path.join(web,'../projection.json')));
  fs.mkdirSync(path.join(root,'artifacts'),{recursive:true});
  fs.writeFileSync(path.join(root,'artifacts/web-test-proof.json'),JSON.stringify({passed,
    sourceHash:manifest.sourceHash,emulator:false,scope:'jsdom + shared contract vectors; not Android runtime acceptance'},null,2)+'\n');
  console.log(`${passed} checks passed; no emulator run.`);
})().catch(error=>{console.error(error);process.exit(1);});
