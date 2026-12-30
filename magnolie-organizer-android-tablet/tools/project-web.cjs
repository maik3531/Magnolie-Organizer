/* Generated build projection only. No writes to canonical desktop/Notes sources. */
const fs = require('node:fs');
const path = require('node:path');
const os = require('node:os');
const vm = require('node:vm');
const { createHash } = require('node:crypto');
const { execFileSync } = require('node:child_process');
const root = path.resolve(__dirname, '..');
const parent = path.dirname(root);
const desktop = path.join(parent, 'magnolie-organizer/web');
const windowsWeb = path.join(parent, 'magnolie-organizer-windows/app/web');
const handbook = path.join(parent, 'magnolie-handbuch');
const handbookWeb = path.join(handbook, 'web');
const handbookLanguageList = path.join(handbook, 'po/LINGUAS');
const handbookLanguages = ['en', ...fs.readFileSync(handbookLanguageList, 'utf8').trim().split(/\s+/)];
const handbookCatalogPrefix = 'assets/manual/i18n/';
const handbookCatalogTool = path.join(handbook, 'werkzeuge/kataloge_bauen.py');
const calendarNotice = 'calendar-data-NOTICE.txt';
const out = path.join(root, 'app/build/generated/projection');
const sha = b => createHash('sha256').update(b).digest('hex');
const releaseVersion = process.env.MAGNOLIE_TABLET_WEB_RELEASE_VERSION || null;
if (releaseVersion !== null && !/^[0-9]+\.[0-9]+\.[0-9]+$/.test(releaseVersion)) {
  throw Error('Invalid production Tablet web version');
}
const editionName = releaseVersion === null ? 'Magnolie Organizer Android Tablet Beta' : 'Magnolie Organizer Android Tablet';
const editionVersion = releaseVersion ?? '2.0.30Beta';
const editionTitle = `${editionName} ${editionVersion}`;
function walk(dir) {
  return fs.readdirSync(dir, { withFileTypes: true }).sort((a,b) => a.name.localeCompare(b.name, 'en'))
    .flatMap(e => { const p = path.join(dir, e.name);
      if (e.isSymbolicLink()) throw Error('Symlinks are forbidden in projection inputs: ' + p);
      return e.isDirectory() ? walk(p) : [p]; });
}
// The desktop generator may already have run in this checkout. The tablet
// regenerates these exact assets from the tracked rules below (Refs #810).
const desktopTimezoneOutputs = new Set([
  'normative-timezones.js', 'timezones/LICENSE-tzdb.txt', 'timezones/provenance.json', 'timezones/tzdb-2026egtz.json'
].map(name => path.join(desktop,name)));
const inputs = [...walk(desktop).filter(file => !desktopTimezoneOutputs.has(file)),
  ...walk(handbookWeb).filter(file => !file.startsWith(path.join(handbookWeb, 'i18n') + path.sep)),
  handbookLanguageList, handbookCatalogTool, path.join(handbook, 'werkzeuge/po_zu_js.py'),
  path.join(handbook, 'po/english/protected.po'),
  ...handbookLanguages.slice(1).map(language => path.join(handbook, 'po', language + '.po')),
  ...walk(path.join(windowsWeb,'schriften')), path.join(windowsWeb,'stil.css'),
  path.join(windowsWeb,calendarNotice), ...walk(path.join(root, 'web')),
  ...walk(path.join(parent,'port-adapters')),
  path.join(windowsWeb,'anwendung.js'), ...walk(path.join(windowsWeb,'i18n')),
  ...walk(path.join(root, 'app/src')), ...walk(path.join(root, 'tests')),
  ...walk(path.join(root, 'tools')), ...walk(path.join(parent, 'contracts')),
  path.join(parent,'magnolie-organizer-windows/tests/personal-custom-consent.js'),
  path.join(parent,'magnolie-organizer-windows/tests/setup-holidays.js'),
  path.join(parent,'magnolie-organizer-windows/app/native-i18n.json'),
  ...['gradlew','gradle/wrapper/gradle-wrapper.jar','gradle/wrapper/gradle-wrapper.properties']
    .map(f=>path.join(parent,'magnolie-notes',f)),
  ...['DatenDateiKrypto.kt','DateiDauerhaft.kt'].map(f => path.join(parent,
    'magnolie-notes/app/src/main/java/io/gitlab/maik3531/magnolienotes/daten', f)),
  ...['app/build.gradle.kts','build.gradle.kts','settings.gradle.kts','gradle.properties','package.json','bun.lock'].map(f => path.join(root,f))];
const buffers = new Map(inputs.map(p => [p, fs.readFileSync(p)]));
if (releaseVersion !== null) {
  const source = buffers.get(path.join(desktop, 'anwendung.js')).toString();
  const sharedVersion = source.match(/^const FASSUNG = "([0-9]+\.[0-9]+\.[0-9]+)";$/m)?.[1];
  if (releaseVersion !== sharedVersion) throw Error(`Tablet release version ${releaseVersion} differs from Organizer ${sharedVersion}`);
}
const hashes = Object.fromEntries([...buffers].map(([p,b]) => [path.relative(parent,p),sha(b)]).sort(([a],[b])=>a.localeCompare(b,'en')));
const sourceHash = sha(JSON.stringify(releaseVersion === null ? hashes : {inputs:hashes, releaseVersion}));
function markCandidateStale(reason) {
  const file=path.join(root,'artifacts/candidate.json');
  if (!fs.existsSync(file)) return;
  const candidate=JSON.parse(fs.readFileSync(file));
  candidate.stale=true; candidate.currentSourceHash=sourceHash;
  candidate.status='STALE debug beta; not current-source readiness or production acceptance';
  candidate.staleReason=reason;
  fs.writeFileSync(file,JSON.stringify(candidate,null,2)+'\n');
}
if (process.argv.includes('--check')) {
  const manifest = JSON.parse(fs.readFileSync(path.join(out,'assets/projection.json')));
  if ((manifest.releaseVersion ?? null) !== releaseVersion) throw Error('Tablet web projection has a different release version');
  if (sourceHash !== manifest.sourceHash) {
    const changed=Object.keys({...manifest.inputs,...hashes}).filter(p=>manifest.inputs[p]!==hashes[p]);
    markCandidateStale('Source inputs changed: '+changed.join(', '));
    throw Error('Sources changed. Rebuild the beta; do not publish stale assets.\n'+changed.join('\n'));
  }
  const listedCatalogs = new Set(Object.keys(manifest.outputs).filter(name => name.startsWith(handbookCatalogPrefix)));
  if (listedCatalogs.size !== handbookLanguages.length ||
      handbookLanguages.some(language => !listedCatalogs.has(handbookCatalogPrefix + language + '.js'))) {
    throw Error('Tablet handbook projection has a different catalog inventory');
  }
  for (const [name, hash] of Object.entries(manifest.outputs)) {
    if (sha(fs.readFileSync(path.join(out,name))) !== hash) throw Error('Generated projection modified: '+name);
  }
  console.log('Projection matches current source: ' + sourceHash);
  const candidateFile=path.join(root,'artifacts/candidate.json');
  if(fs.existsSync(candidateFile) && JSON.parse(fs.readFileSync(candidateFile)).sourceHash!==sourceHash) {
    markCandidateStale('Existing APK uses an older projection');
    console.log('Existing debug APK is stale; this source check is not full readiness.');
  }
  process.exit(0);
}
markCandidateStale('Projection regeneration in progress; artifact verification pending');
const timezoneRoot=path.join(parent,'port-adapters/timezones');
const timezoneInput=name=>buffers.get(path.join(timezoneRoot,name));
const timezoneBuilder={module:{exports:{}},Buffer,require:name=>{
  if(name!=='node:crypto') throw Error('Unexpected timezone build dependency');
  return require(name);
}};
vm.runInNewContext(timezoneInput('projection-assets.cjs').toString(),timezoneBuilder,{filename:'shared-timezone-assets.cjs'});
const timezoneAssets=timezoneBuilder.module.exports(timezoneInput);
const generated = new Map();
for (const [p,b] of buffers) if (p.startsWith(desktop + path.sep)) generated.set('assets/web/'+path.relative(desktop,p),b);
for (const [p,b] of buffers) {
  if (p.startsWith(handbookWeb + path.sep)) generated.set('assets/manual/'+path.relative(handbookWeb,p),b);
}
for (const name of ['kaffee-qr', 'maik-walter']) {
  if (!generated.has('assets/manual/'+name+'.mga') ||
      ['.png','.jpg'].some(suffix => generated.has('assets/manual/'+name+suffix))) {
    throw Error('Tablet handbook must bundle only protected personal images');
  }
}
const handbookEntry = generated.get('assets/manual/index.html').toString();
const localeInitialiser = '<script src="i18n-start.js"></script>';
const handbookScripts = [...handbookEntry.matchAll(/<script src="i18n\/([A-Za-z_]+)\.js"><\/script>/g)]
  .map(match => match[1]).sort();
if (handbookEntry.split(localeInitialiser).length !== 2 ||
    handbookScripts.join() !== [...handbookLanguages].sort().join()) {
  throw Error('Tablet handbook entry or catalog inventory changed');
}
const handbookCatalogs = fs.mkdtempSync(path.join(os.tmpdir(), 'magnolie-tablet-handbook-'));
try {
  execFileSync('python3', ['-B', handbookCatalogTool, '--web-catalog-dir', handbookCatalogs], {stdio:'inherit'});
  for (const language of handbookLanguages) {
    generated.set(handbookCatalogPrefix+language+'.js', fs.readFileSync(path.join(handbookCatalogs, language+'.js')));
  }
} finally {
  fs.rmSync(handbookCatalogs, {recursive:true, force:true});
}
generated.set('assets/manual/index.html', Buffer.from(handbookEntry.replace(localeInitialiser,
  '<script src="tablet-manual.js"></script>\n'+localeInitialiser)));
generated.set('assets/manual/tablet-manual.js', buffers.get(path.join(root,'web/tablet-manual.js')));
generated.set('assets/web/'+calendarNotice,buffers.get(path.join(windowsWeb,calendarNotice)));
if (!generated.has('assets/web/places-NOTICE.txt')) throw Error('Missing place search attribution');
// Finalized strokes share Undo/Redo/reopen/export rendering without changing
// the canonical Linux/Windows source or the live pointer-motion path.
const drawingPatch = JSON.parse(buffers.get(path.join(parent,'port-adapters/drawing-finish-patch.json')));
const drawingSource = generated.get('assets/web/zeichenblatt.js').toString();
// main already contains the reviewed Desktop pointer-release correction.
// Normalize only that exact block before checking the unchanged baseline hash.
const drawingBase = typeof drawingPatch.releaseBefore === 'string' && typeof drawingPatch.releaseAfter === 'string'
  ? drawingSource.replace(drawingPatch.releaseAfter,drawingPatch.releaseBefore) : drawingSource;
if (drawingPatch.schema !== 1 || sha(drawingBase) !== drawingPatch.canonicalSHA256 ||
    drawingBase.split(drawingPatch.before).length !== 2 ||
    typeof drawingPatch.releaseBefore !== 'string' || typeof drawingPatch.releaseAfter !== 'string' ||
    drawingBase.split(drawingPatch.releaseBefore).length !== 2) throw Error('Canonical drawing finish anchor changed');
const drawingContext = '    const context = canvas.getContext("2d");';
const tabletDrawing = drawingBase.replace(drawingPatch.before,drawingPatch.after).replace(drawingPatch.releaseBefore,drawingPatch.releaseAfter);
if (tabletDrawing.split(drawingContext).length !== 2) throw Error('Canonical drawing context anchor changed');
generated.set('assets/web/zeichenblatt.js',Buffer.from(tabletDrawing.replace(drawingContext,'    const context = canvas.getContext("2d", { willReadFrequently: true });')));
// Android does not provide the desktop's Noto Serif / DejaVu families by name.
// Reuse live Windows @font-face definitions and bytes, never host font discovery.
const fontFaces = buffers.get(path.join(windowsWeb,'stil.css')).toString().match(/@font-face\s*\{[^}]+\}/g) || [];
if (!fontFaces.some(face=>face.includes('"Noto Serif"')) || !fontFaces.some(face=>face.includes('"DejaVu Sans"')))
  throw Error('Canonical desktop font definitions changed');
for (const [p,b] of buffers) if (p.startsWith(path.join(windowsWeb,'schriften')+path.sep)) {
  const name='assets/web/schriften/'+path.basename(p);
  if (generated.has(name) && !generated.get(name).equals(b)) throw Error('Desktop font variants disagree: '+name);
  generated.set(name,b);
}
for (const match of fontFaces.join('\n').matchAll(/url\(["']?([^"')]+)["']?\)/g)) {
  if (!match[1].startsWith('schriften/') || !generated.has('assets/web/'+match[1])) throw Error('Unbundled desktop font: '+match[1]);
}
generated.set('assets/web/desktop-fonts.css',Buffer.from(fontFaces.join('\n\n')+'\n'));
const timezonePatcher={module:{exports:{}},require:timezoneBuilder.require};
vm.runInNewContext(timezoneInput('projection-patches.cjs').toString(),timezonePatcher,{filename:'shared-timezone-patches.cjs'});
const occurrencePatcher={module:{exports:{}},require:timezoneBuilder.require};
vm.runInNewContext(buffers.get(path.join(parent,'port-adapters/occurrence-identity-projection.cjs')).toString(),occurrencePatcher,{filename:'shared-occurrence-identity-projection.cjs'});
const appSource = occurrencePatcher.module.exports(
  timezonePatcher.module.exports(buffers.get(path.join(desktop,'anwendung.js')).toString(),timezoneInput),
  name=>buffers.get(path.join(parent,'port-adapters',name)));
const regionalAnchor = '    { id: "ort", name: msgid("Country & holidays") },';
if (appSource.split(regionalAnchor).length !== 2) throw Error('Desktop regional settings anchor changed');
let regionalSource = appSource.replace(regionalAnchor,
  '    { id: "regional", name: msgid("Language and regional display") },\n'+regionalAnchor);
const alarmHelper = buffers.get(path.join(parent,'port-adapters/display-alarm-roundtrip.js')).toString();
const alarmHelperAnchor = '  function spiegeleTerminInIcs(termin, vorher = null) {';
const alarmRebuildAnchor = `    for (const alarm of saubereAlarme(termin.alarme).filter((a) => a.bearbeitbar && a.aktiviert)) {
      const trigger = alarm.offsetMinuten ? "-PT" + alarm.offsetMinuten + "M" : "-PT0M";
      neu.push("BEGIN:VALARM", "TRIGGER;RELATED=" + alarm.related + ":" + trigger,
        "ACTION:DISPLAY", "DESCRIPTION:" + icsSicher(termin.titel || "Termin"), "END:VALARM");
    }`;
if (regionalSource.split(alarmHelperAnchor).length !== 2) throw Error('Canonical DISPLAY alarm anchor changed');
if (regionalSource.split(alarmRebuildAnchor).length === 2) {
  regionalSource = regionalSource.replace(alarmHelperAnchor,
    '/*PORT_DISPLAY_ALARM_HELPER_BEGIN*/\n'+alarmHelper+'/*PORT_DISPLAY_ALARM_HELPER_END*/\n'+alarmHelperAnchor)
    .replace(alarmRebuildAnchor,'    neu.push(...portDisplayAlarmLines(termin, vorher, alt));');
} else {
  const accepted = JSON.parse(buffers.get(path.join(parent,'port-adapters/display-alarm-source.json')));
  const begin=regionalSource.indexOf('  function erhalteDisplayAlarme(termin, vorher, alt) {');
  const end=regionalSource.indexOf(alarmHelperAnchor,begin);
  if (accepted.schema!==1 || begin<0 || end<begin || sha(regionalSource.slice(begin,end))!==accepted.mainHelperSHA256 ||
      regionalSource.split('    neu.push(...erhalteDisplayAlarme(termin, vorher, alt));').length!==2)
    throw Error('Canonical DISPLAY alarm anchor changed');
}
const automaticZoneAnchor = '  async function aktualisiereAutomatischeZeitzone() {';
if (regionalSource.split(automaticZoneAnchor).length !== 2) throw Error('Desktop automatic time-zone anchor changed');
// Android Beta has no native source-bound detection. Preserve imported settings
// while refusing to initiate the desktop-only background MCP transaction.
regionalSource = regionalSource.replace(automaticZoneAnchor, automaticZoneAnchor+' return;');
// The zone detector above is disabled. Only run the display clock while visible.
const dayTimer = '    setInterval(aktualisiereHeutigenTag, 30000);';
const zoneTimer = '    setInterval(aktualisiereAutomatischeZeitzone, 15 * 60 * 1000);';
for (const anchor of [dayTimer, zoneTimer]) {
  if (regionalSource.split(anchor).length !== 2) throw Error('Desktop display timer changed');
}
regionalSource = regionalSource.replace(zoneTimer, '    /*TABLET_ZONE_TIMER_DISABLED*/')
  .replace(dayTimer, `    /*TABLET_DAY_TIMER_BEGIN*/
    let tabletDayTimer = null;
    const syncTabletDayTimer = () => {
      if (document.hidden) {
        if (tabletDayTimer !== null) clearInterval(tabletDayTimer);
        tabletDayTimer = null;
      } else if (tabletDayTimer === null) {
        tabletDayTimer = setInterval(aktualisiereHeutigenTag, 30000);
      }
    };
    document.addEventListener("visibilitychange", syncTabletDayTimer);
    syncTabletDayTimer(); /*TABLET_DAY_TIMER_END*/`);
const aboutAnchor = '    else if (einstSeite === "ueber") baueSeiteUeber(blatt);';
if (regionalSource.split(aboutAnchor).length !== 2) throw Error('Canonical About settings anchor changed');
if (regionalSource.split('  function baueSeiteUeber(wurzel, ausgabe = null) {').length !== 2 ||
    regionalSource.split('    links.append(baueKaffeeKasten());').length !== 2 ||
    !generated.has('assets/web/kaffee-qr.mga') || generated.has('assets/web/kaffee-qr.png')) {
  throw Error('Canonical Tablet coffee QR inputs changed');
}
regionalSource = regionalSource.replace(aboutAnchor,
  `    else if (einstSeite === "ueber") /*TABLET_SETTINGS_ABOUT_BEGIN*/baueSeiteUeber(blatt, {
      name: ${JSON.stringify(editionName)}, version: ${JSON.stringify(editionVersion)}, hinweis: window.Tablet.aboutLimits(),
      handbuch: true
    })/*TABLET_SETTINGS_ABOUT_END*/;`);
const mapOptions = `      ["auto", _("GNOME Maps, otherwise OpenStreetMap")],
      ["gnome-maps", _("GNOME Maps only")],
      ["openstreetmap", _("OpenStreetMap in the browser")],
      ["google", _("Google Maps in the browser")]
    ], a.karten);`;
const mapAction = `      wege.append(bildknopf("karte", !eigenesProfil && ea.route ? _("Route") : _("Map"),
        () => zeigeKarte(k, eigenesProfil),
        ea.route ? _("Calculate the route to this address")
          : _("Show this address on the map")));`;
if ([mapOptions,mapAction].some(anchor=>regionalSource.split(anchor).length !== 2))
  throw Error('Canonical map settings or action anchor changed');
regionalSource = regionalSource.replace(mapOptions, `/*TABLET_SETTINGS_MAP_OPTIONS_BEGIN*/      ["auto", _("Map") + " (Android)"],
      ["openstreetmap", _("OpenStreetMap in the browser")],
      ["google", _("Google Maps in the browser")]
    ], a.karten === "gnome-maps" ? "auto" : a.karten);/*TABLET_SETTINGS_MAP_OPTIONS_END*/`)
  .replace(mapAction, `/*TABLET_SETTINGS_MAP_ACTION_BEGIN*/      const map = bildknopf("karte", _("Map"), () => zeigeKarte(k, true),
        _("Show this address on the map"));
      map.classList.add("tablet-map-action"); wege.append(map);/*TABLET_SETTINGS_MAP_ACTION_END*/`);
const bookDetails = {
  CONTACT_DETAIL: '          z.auswahlId = k.id;\n          z.modus = "ansehen";\n          zeichneAlles();',
  NOTE_DETAIL: 'const auswaehlen = () => { z.auswahlId = n.id; zeichneAlles(); };',
  TASK_DETAIL: 'const bearbeiten = () => navigiereMitGuard(() => { z.bearbeiteId = a.id; zeichneAlles(); });'
};
for (const [key, anchor] of Object.entries(bookDetails)) {
  if (regionalSource.split(anchor).length !== 2) throw Error(`Canonical ${key} selection changed`);
  const action = anchor.replace('zeichneAlles();', 'window.Tablet.openBookDetail(zeichneAlles);');
  regionalSource = regionalSource.replace(anchor, `/*TABLET_SETTINGS_${key}_BEGIN*/${action}/*TABLET_SETTINGS_${key}_END*/`);
}
const addressPicker = '    ab.append(holReihe);';
const letterStart = '    const briefHak = document.createElement("input");';
const letterEnd = '    const karteHak = document.createElement("input");';
const letterAction = 'if (!eigenesProfil && ea.brief && anschriften.length) {';
const letterSave = ' brief: briefHak.checked, briefLayout: briefLayout.value,\n       ';
const letterListeners = 'briefHak, briefLayout, ';
if ([addressPicker,letterStart,letterEnd,letterAction,letterSave,letterListeners].some(anchor=>regionalSource.split(anchor).length !== 2))
  throw Error('Canonical desktop letter settings anchor changed');
const letterControls = regionalSource.slice(regionalSource.indexOf(letterStart),regionalSource.indexOf(letterEnd));
regionalSource = regionalSource.replace(addressPicker,
  '/*TABLET_SETTINGS_CONTACT_ADDRESS_BEGIN*/    window.Tablet.renderContactAddressChoice(ab, absender, DATEN.kontakte.flatMap(kontaktKartenZiele));/*TABLET_SETTINGS_CONTACT_ADDRESS_END*/')
  .replace(letterControls, '/*TABLET_SETTINGS_LETTER_CONTROLS_BEGIN*//*TABLET_SETTINGS_LETTER_CONTROLS_END*/')
  .replace(letterSave, '/*TABLET_SETTINGS_LETTER_SAVE_BEGIN*//*TABLET_SETTINGS_LETTER_SAVE_END*/')
  .replace(letterListeners, '/*TABLET_SETTINGS_LETTER_LISTENERS_BEGIN*//*TABLET_SETTINGS_LETTER_LISTENERS_END*/')
  .replace(letterAction, 'if (/*TABLET_SETTINGS_LETTER_ACTION_BEGIN*/false && /*TABLET_SETTINGS_LETTER_ACTION_END*/!eigenesProfil && ea.brief && anschriften.length) {');
const androidSystem = (name, body) => '/*TABLET_SYSTEM_UI_'+name+'_BEGIN*/'+body+'/*TABLET_SYSTEM_UI_'+name+'_END*/';
const photoListener = regionalSource.match(/^    datei\.addEventListener\("change", \(\) => \{\n      const bilddatei = datei\.files\?\.\[0\];[\s\S]*?^    \}\);/m)?.[0];
const photoReader = photoListener?.replace(
  /^    datei\.addEventListener\("change", \(\) => \{\n      const bilddatei = datei\.files\?\.\[0\]; /,
  '    const leseKontaktFotoDatei = (bilddatei, istAktuell) => {\n      ')
  .replace('if (!gueltig() || folge !== leseFolge) return;',
    'if (!gueltig() || folge !== leseFolge) return;\n        if (!istAktuell()) { melden(_("The photo could not be read.")); return; }')
  .replace(/\n    \}\);$/, '\n    };');
if (!photoReader?.includes('if (!istAktuell())')) throw Error('Canonical contact photo reader changed');
const draftPhotoListener = regionalSource.match(/^      datei\.addEventListener\("change", \(\) => \{\n        const bilddatei = datei\.files && datei\.files\[0\];[\s\S]*?^      \}\);/m)?.[0];
const draftPhotoReader = draftPhotoListener?.replace(
  /^      datei\.addEventListener\("change", \(\) => \{\n        const bilddatei = datei\.files && datei\.files\[0\];\n/,
  '      const leseEntwurfsfoto = (bilddatei, istAktuell) => {\n')
  .replace('if (leseFolge !== fotoLeseFolge || !fotoKasten.isConnected) return;',
    'if (leseFolge !== fotoLeseFolge || !fotoKasten.isConnected) return;\n          if (!istAktuell()) { zettel(_("The photo could not be read.")); return; }')
  .replace(/\n      \}\);$/, '\n      };');
if (!draftPhotoReader?.includes('if (!istAktuell())')) throw Error('Canonical contact draft photo reader changed');
const draftPhotoButton = '        } else {\n          datei.click();\n        }\n      });\n      fotoKnopf.id = "kontakt-foto-knopf";';
const systemControls = {
  CONTEXT: ['    document.addEventListener("contextmenu", beiRechtsklick);', ''],
  LANGUAGE: ['    if (an) feld.setAttribute("lang", rechtschreibSprache());', ''],
  WEBSITE_CHOICE: ['for (const url of kontaktWebseiten(k)) {',
    'for (const url of kontaktWebseiten(k).filter(url => url.startsWith("https://"))) {'],
  WEBSITE_ACTION: ['web.href = url; web.title = url;', `web.href = url; web.title = url;
      web.addEventListener("click", event => {
        event.preventDefault();
        window.Tablet.openContactWebsite(url);
      });`],
  MAIL_ACTION: ['      wege.append(bildknopf("post", _("Email"), () => schreibePost(k, ersteEmail),\n' +
    '        uebersetzt("Write a message to %(address)s", { address: ersteEmail })));',
    '      const emailButton = bildknopf("post", _("Email"), () => schreibePost(k, ersteEmail),\n' +
    '        uebersetzt("Write a message to %(address)s", { address: ersteEmail }));\n' +
    '      emailButton.classList.add("tablet-email-action"); wege.append(emailButton);'],
  PROFILE_SEND: ['    if (eigenesProfil) wege.append(bildknopf("post", _("Send"), eigenesProfilSenden));', ''],
  PHOTO_READER: [photoListener, photoReader],
  PHOTO_PICK: ['knopf(_("Choose local image…"), "hauptknopf", () => datei.click())',
    'knopf(_("Choose local image…"), "hauptknopf", () => window.Tablet.chooseContactPhoto(leseKontaktFotoDatei, melden))'],
  PHOTO_DECODE: ['kontaktFotoSkalieren(roh, wert => fertig(wert, ""));',
    'kontaktFotoSkalieren(roh, wert => fertig(wert, wert ? "" : _("This image format cannot be used.")), true);'],
  DRAFT_PHOTO_READER: [draftPhotoListener, draftPhotoReader],
  DRAFT_PHOTO_PICK: [draftPhotoButton,
    draftPhotoButton.replace('datei.click();',
      'window.Tablet.chooseContactPhoto(leseEntwurfsfoto, fehler => { if (fotoKasten.isConnected) zettel(fehler); });')],
  PROFILE_EDITOR: [regionalSource.slice(regionalSource.indexOf('    const exportCard = () => {'),
    regionalSource.indexOf('    registriereFormEditor(form, store,')), `    const buttons = el("div", "knopfreihe");
    buttons.append(knopf(_("Save"), "haupt", store));
    form.append(buttons);
`]
};
for (const [name, [before, after]] of Object.entries(systemControls)) {
  if (!before || regionalSource.split(before).length !== 2) throw Error('Canonical Tablet system UI anchor changed: '+name);
  regionalSource = regionalSource.replace(before, androidSystem(name, after));
}
const drawingTools = '    aktionen.append(dokumentZeile, zeichnenZeile); werkzeuge.append(einstellungen, aktionen);';
const drawingPanel = '    ziel.append(werkzeuge, tablet, zeichenflaeche, status, tabletHilfe);';
const drawingDispose = '  function beendeZeicheneingabe(erhalten = false) {';
if ([drawingTools,drawingPanel,drawingDispose].some(anchor=>regionalSource.split(anchor).length !== 2))
  throw Error('Canonical drawing controls anchor changed');
regionalSource = regionalSource.replace(drawingTools, `/*TABLET_SETTINGS_DRAWING_TOOLS_BEGIN*/
    const dateiMenue = el("details", "tablet-drawing-file"), dateiTitel = el("summary", "knopf", _("File"));
    dateiMenue.append(dateiTitel, dokumentZeile);
    dokumentZeile.addEventListener("click", event => {
      if (!event.target.closest("button")) return;
      const returnFocus = dokumentZeile.contains(document.activeElement);
      dateiMenue.open = false;
      if (returnFocus && dateiTitel.isConnected) dateiTitel.focus({preventScroll:true});
    });
    werkzeuge.classList.add("tablet-drawing-tools");
    zeichnenZeile.tabIndex = 0;
    zeichnenZeile.setAttribute("role", "group");
    zeichnenZeile.setAttribute("aria-label", _("Drawing sheet"));
    aktionen.append(zeichnenZeile);
    werkzeuge.append(einstellungen, dateiMenue, aktionen);/*TABLET_SETTINGS_DRAWING_TOOLS_END*/`)
  .replace(drawingPanel, `/*TABLET_SETTINGS_DRAWING_PANEL_BEGIN*/
    status.textContent = "";
    status.classList.add("tablet-drawing-status");
    ziel.append(werkzeuge, tablet, zeichenflaeche, status);
    window.Tablet.bindDrawingFocus({
      owner: ziel, toolbar: werkzeuge, surface: zeichenflaeche, status, editor,
      title: modul.title || _("Drawing sheet"), register: registriereModal, unregister: beendeModal,
      back: () => modalTaste(new KeyboardEvent("keydown", {key: "Escape"}))
    });/*TABLET_SETTINGS_DRAWING_PANEL_END*/`)
  .replace(drawingDispose, drawingDispose +
    '/*TABLET_SETTINGS_DRAWING_DISPOSE_BEGIN*/window.Tablet.dismissDrawingFocus();/*TABLET_SETTINGS_DRAWING_DISPOSE_END*/');
const visibleBookTabs = 'SEKTIONEN.filter((sektion) => registerAktiv(sektion.id))';
if (regionalSource.split(visibleBookTabs).length !== 2) throw Error('Canonical register selection changed');
regionalSource = regionalSource.replace(visibleBookTabs,
  '/*TABLET_SETTINGS_BOOK_TAB_ORDER_BEGIN*/window.Tablet.orderBookTabs(SEKTIONEN, zeichneRegister).filter((sektion) => registerAktiv(sektion.id))/*TABLET_SETTINGS_BOOK_TAB_ORDER_END*/');
const registerFont = 'beschriftung.style.fontSize = schrift + "px";';
if (regionalSource.split(registerFont).length !== 3) throw Error('Canonical register font anchors changed');
regionalSource = regionalSource.replaceAll(registerFont,
  '/*TABLET_SETTINGS_REGISTER_FONT_BEGIN*/beschriftung.style.setProperty("--tablet-register-font", schrift + "px");/*TABLET_SETTINGS_REGISTER_FONT_END*/');
// The actual shared DAV form and source-selection renderer remain authoritative.
// Prefixes isolate Android account setup/discovery from desktop-only services.
const davPatch = (name, body) => '/*TABLET_DAV_'+name+'_BEGIN*/'+body+'/*TABLET_DAV_'+name+'_END*/';
function amendDav(before, after) {
  if (regionalSource.split(before).length !== 2) throw Error('Canonical DAV anchor changed: '+before.slice(0,90));
  regionalSource = regionalSource.replace(before,after);
}
const davSyncAnchor = '  function baueSeiteSync(wurzel) {';
amendDav(davSyncAnchor,davSyncAnchor+davPatch('PAGE',`{
    const section = abschnitt(window.Tablet.systemText("title"), window.Tablet.systemText("scope"));
    section.id = "tablet-dav-discovery";
    const status = el("p", "sync-status", _("Checking online accounts …")); status.id = "sync-status";
    const choices = el("div", "sync-wahl"); choices.id = "sync-wahl";
    const start = knopf(_("Synchronize now"), "", () => starteSync(false)); start.id = "sync-jetzt"; start.disabled = true;
    const limitation = el("p", "einst-hinweis", "Account setup and read-only discovery. Calendar/contact synchronization is not implemented."); limitation.id = "tablet-dav-limit";
    const systemAccess = el("div", ""); systemAccess.id = "tablet-system-access";
    section.append(status, systemAccess, choices, start, limitation); wurzel.append(section);
    if (letzterEdsStatus) fuelleEdsAuswahl(letzterEdsStatus);
    Bruecke.sende({ cmd: "eds_status" });
    baueNextcloudKonto(wurzel); window.TabletDav.accountRendered(briefkastenStand); return;
  }`));
const davStartAnchor = '  function starteSync(stumm, start = null) {';
amendDav(davStartAnchor,davStartAnchor+davPatch('SYNC',
  'if (!stumm) zettel("Calendar/contact synchronization is not implemented. DAV account setup and read-only discovery are available."); return;'));
amendDav('        kennwortLoeschen: !!kennwortLoeschen });',
  '        kennwortLoeschen: !!kennwortLoeschen'+davPatch('REVISION',', expectedRevision: briefkastenStand.revision')+' });');
amendDav('Bruecke.sende({ cmd: "baum_briefkasten_pruefen" })',
  'Bruecke.sende({ cmd: "baum_briefkasten_pruefen"'+davPatch('TEST_REVISION',', expectedRevision: briefkastenStand.revision')+' })');
const davSourceAnchor = '  function fuelleEdsAuswahl(nutzlast) {';
const sourceStart = regionalSource.indexOf(davSourceAnchor);
const schoolImportStart = regionalSource.indexOf('  const schulferienImportAnfragen = new Map();',sourceStart);
const sourceEnd = schoolImportStart >= 0 ? schoolImportStart : regionalSource.indexOf('  function starteImport(',sourceStart);
if (sourceStart<0 || sourceEnd<0 || regionalSource.split(davSourceAnchor).length!==2) throw Error('Canonical DAV source renderer changed');
let sourceRenderer = regionalSource.slice(sourceStart,sourceEnd);
const sourceClose = sourceRenderer.lastIndexOf('}');
sourceRenderer = sourceRenderer.slice(0,sourceClose)+davPatch('SOURCE_END',
  '} finally { window.TabletDav.sourcesRendered(nutzlast); }')+sourceRenderer.slice(sourceClose);
sourceRenderer = sourceRenderer.replace(davSourceAnchor,davSourceAnchor+davPatch('SOURCE_START',
  'nutzlast = window.TabletDav.sourceView(nutzlast, DATEN.einstellungen.sync); try {'));
regionalSource = regionalSource.slice(0,sourceStart)+sourceRenderer+regionalSource.slice(sourceEnd);
// Preserve calendar-level source properties in the very same canonical book save as its records.
const schoolMergeAnchor = '      const { teile, doppelt, counts, changed } = ergebnis;\n      if (changed || ferienRegeln) {';
if (regionalSource.includes(schoolMergeAnchor)) {
  const beforeRules = '      let ergebnis;\n      if (ferienRegeln) {';
  if (regionalSource.split(schoolMergeAnchor).length !== 2 || regionalSource.split(beforeRules).length !== 2)
    throw Error('Canonical school-calendar merge anchor changed');
  regionalSource = regionalSource.replace(beforeRules,
    '/*TABLET_ICS_MERGE_BEGIN*/      const calendarMetadata = window.Tablet.calendarMetadata(DATEN, nutzlast, false);\n/*TABLET_ICS_MERGE_END*/' + beforeRules)
    .replace(schoolMergeAnchor,
      '      const { teile, doppelt, counts, changed } = ergebnis;\n' +
      '      if (changed || ferienRegeln/*TABLET_ICS_SAVE_BEGIN*/ || calendarMetadata/*TABLET_ICS_SAVE_END*/) {/*TABLET_ICS_COMMIT_BEGIN*/\n' +
      '        if (calendarMetadata) window.Tablet.calendarMetadata(DATEN, nutzlast, true);/*TABLET_ICS_COMMIT_END*/');
} else {
const calendarMergeCall = [
  '      const { teile, doppelt, changed } = wendeDateiImportDatenAn(nutzlast, termineNormalisiert, kontaktPruefung);',
  '      const { teile, doppelt, counts, changed } = wendeDateiImportDatenAn(nutzlast, termineNormalisiert, kontaktPruefung);'
].find(call=>regionalSource.includes(call+'\n      if (changed) {'));
if (!calendarMergeCall) throw Error('Canonical calendar merge anchor changed');
const calendarMergeAnchor = calendarMergeCall+'\n      if (changed) {';
if (regionalSource.split(calendarMergeAnchor).length !== 2) throw Error('Canonical calendar merge anchor changed');
regionalSource = regionalSource.replace(calendarMergeAnchor,
  '/*TABLET_ICS_MERGE_BEGIN*/      const calendarMetadata = window.Tablet.calendarMetadata(DATEN, nutzlast, false);\n/*TABLET_ICS_MERGE_END*/' +
  calendarMergeCall+'\n' +
  '      if (changed/*TABLET_ICS_SAVE_BEGIN*/ || calendarMetadata/*TABLET_ICS_SAVE_END*/) {/*TABLET_ICS_COMMIT_BEGIN*/\n' +
  '        if (calendarMetadata) window.Tablet.calendarMetadata(DATEN, nutzlast, true);/*TABLET_ICS_COMMIT_END*/');
}
const calendarExportAnchor = '  function starteExport(art) {';
if (regionalSource.split(calendarExportAnchor).length !== 2) throw Error('Canonical ICS export action anchor changed');
regionalSource=regionalSource.replace(calendarExportAnchor,calendarExportAnchor+
  '/*TABLET_ICS_EXPORT_BEGIN*/\n    if (["ics-termine","ics-aufgaben","ics-jahrestage"].includes(art)) return window.Tablet.exportCalendar(art);/*TABLET_ICS_EXPORT_END*/');
const anchor = '  window.App = App;';
if (appSource.split(anchor).length !== 2) throw Error('Desktop adapter anchor changed');
// Deferred classic scripts preserve dependency order, but readyState is already
// interactive. Keep the canonical start after the adapter's DOMContentLoaded
// handler, with translations and the tablet controls installed first.
const startupBefore = '  if (document.readyState === "loading") {';
const startupAfter = '  if (document.readyState === "loading" || document.currentScript?.defer && document.readyState === "interactive") {';
if (regionalSource.split(startupBefore).length !== 2) throw Error('Canonical document startup anchor changed');
regionalSource = regionalSource.replace(startupBefore,startupAfter);
const systemActions = `/*TABLET_SYSTEM_ACTIONS_BEGIN*/
  Object.assign(window.MagnolieTabletActions, {
    absoluteAlarms: festeKalenderAlarme,
    detachedRelativeAlarms: icsAusnahmeErinnerungen,
    systemRange(from, to) {
      if (!gueltigesISO(from) || !gueltigesISO(to) || to < from) throw new Error("invalid_window");
      const next = new Date(to + "T00:00:00Z"); next.setUTCDate(next.getUTCDate() + 1);
      if (next.getTime() - Date.parse(from + "T00:00:00Z") > 366 * 86400000) throw new Error("invalid_window");
      const zone = eigeneIanaZeitzone();
      const start = eindeutigerOrtszeitpunkt(from, "00:00", zone, "earlier");
      const end = eindeutigerOrtszeitpunkt(next.toISOString().slice(0,10), "00:00", zone, "earlier");
      if (end <= start || end - start > 368 * 86400000) throw new Error("invalid_window");
      return {from:start,to:end,dateFrom:from,dateTo:to};
    },
    systemEvent(entry) { return zeitzonenEintragPlan(entry, false, {mode:"display",time_zone:eigeneIanaZeitzone()}).next; },
    importSystem(plan) {
      if (gesperrt || editorIstGeaendert() || DATEN !== plan.book || !["kontakte","termine"].includes(plan.collection) ||
          JSON.stringify(DATEN[plan.collection]) !== plan.before || JSON.stringify(DATEN.jahrestage) !== plan.anniversariesBefore)
        throw new Error("stale_request");
      DATEN[plan.collection].push(...plan.rows);
      DATEN.jahrestage.push(...plan.anniversaries);
      terminIndexVeraltet = true; jahrestagIndexVeraltet = true;
      planeSpeichern(); zeichneAlles();
    }
  });
/*TABLET_SYSTEM_ACTIONS_END*/`;
generated.set('assets/web/anwendung.js', Buffer.from(regionalSource.replace(anchor,
  '  window.MagnolieTabletActions = { afterSave: (action, failed) => navigiereMitGuard(() => nachDauerhaftemSpeichern(action, failed)), persist: (action, failed) => nachDauerhaftemSpeichern(action, failed), applyRegional: (book, expected, regional) => { if (DATEN !== book || gesperrt || editorIstGeaendert() || JSON.stringify(book.einstellungen.regional) !== expected) throw Error("regional_source_changed"); if (regional.timeZone !== book.einstellungen.regional.timeZone) { const plan = zeitzonenVerankerungsPlan(book, eigeneIanaZeitzone(book.einstellungen.regional)); for (const value of plan) Object.assign(value.entry, value.next); } book.einstellungen.regional = regional; const applied = JSON.stringify(book); return () => DATEN === book && !gesperrt && !editorIstGeaendert() && letzterSpeicherText === applied && JSON.stringify(book) === applied; }, guardBusy: () => !!aenderungsGuard, currentSave: id => Number.isSafeInteger(id) && laufenderSpeicher?.id === id, exportCalendar: art => starteExport(art) };\n'+systemActions+anchor)));
let html = timezonePatcher.module.exports.stripCanonicalBootstrap(buffers.get(path.join(desktop,'index.html')).toString());
if (!html.includes('<script src="anwendung.js"></script>')) throw Error('Desktop entry point changed');
html = html.replace('<title>Magnolie Organizer</title>', `<title>${editionTitle}</title>`)
  .replace('</head>', '<link rel="stylesheet" href="desktop-fonts.css">\n<link rel="stylesheet" href="tablet.css">\n<script src="tablet.js"></script>\n</head>');
if(html.split('<script src="tablet.js"></script>').length!==2) throw Error('Tablet bootstrap ordering anchor changed');
html=html.replace('<script src="tablet.js"></script>','<script src="normative-timezones.js"></script>\n<script src="tablet.js"></script>');
for(const [name,bytes] of Object.entries(timezoneAssets)) generated.set('assets/web/'+name,bytes);
generated.set('assets/web/index.html',Buffer.from(html));
for (const f of ['tablet.js','tablet.css']) generated.set('assets/web/'+f,buffers.get(path.join(root,'web',f)));
generated.set('assets/web/tablet.js',Buffer.concat([buffers.get(path.join(root,'web/system-import.js')),Buffer.from('\n'),generated.get('assets/web/tablet.js')]));
generated.set('assets/web/tablet.css',Buffer.concat([generated.get('assets/web/tablet.css'),
  Buffer.from('\n'),buffers.get(path.join(parent,'port-adapters/legacy-display.css'))]));
const systemStrings=JSON.parse(buffers.get(path.join(root,'web/system-import-i18n.json')));
const betaStrings = buffers.get(path.join(root,'web/beta-i18n.json')).toString();
const beta = JSON.parse(betaStrings);
const systemKeys=['title','copyNote','windowNote','busy','scope','allowAccess','permissionHelp','startDate','endDate','identityConflict'];
if (Object.keys(systemStrings).sort().join() !== Object.keys(beta).sort().join() ||
    Object.values(systemStrings).some(value=>Object.keys(value).sort().join()!==[...systemKeys].sort().join() || systemKeys.some(key=>typeof value[key]!=='string' || !value[key].trim())))
  throw Error('Complete Android import translations in all 20 locales are required');
const catalogs = {};
let active = '/* Generated from the live canonical catalogs. */\n';
for (const [p,b] of buffers) if (p.startsWith(desktop+'/i18n/')) {
  active += b.toString()+'\n';
  vm.runInNewContext(b.toString(),{window:{MagnolieI18n:{registerCatalog:(code,c)=>{catalogs[code.replace('_','-').toLowerCase()]=c.messages;}}}});
}
generated.set('assets/web/i18n-active.js',Buffer.from(active));
html = html.replace('<script src="tablet.js">', '<script src="beta-i18n.js"></script>\n<script src="tablet.js">');
const scripts = [...html.matchAll(/<script src="([^"]+)"><\/script>/g)];
const expectedScripts = ['normative-timezones.js','beta-i18n.js','tablet.js','i18n.js','i18n-active.js','i18n-start.js','zeichenblatt.js','mcp-protocol.js','contact-group-aliases.js','qr-decoder.js','qr-dialog.js',...(generated.has('assets/web/appearance.js') ? ['appearance.js'] : []),'anwendung.js'];
if (JSON.stringify(scripts.map(item=>item[1])) !== JSON.stringify(expectedScripts)) throw Error('Tablet ordered startup script set changed');
html = html.replace(/<script src="([^"]+)"><\/script>/g, '<script src="$1" defer></script>');
generated.set('assets/web/index.html',Buffer.from(html));
const labels = {cancel:'Cancel', close:'Close', import_label:'Import', export_label:'Export',
  restore:'Restore', password:'Backup password', saved:'Saved.', failed:'Failed',
  save_failed:'Warning: The data could not be saved.', import_failed:'Import failed.',
  notifications:'Notifications', custom:'Custom', about:'About',
  replacement:'The current data will be backed up first and then completely replaced with this file:\n%(path)s'};
const nativeStartup = JSON.parse(buffers.get(path.join(root,'web/native-startup-i18n.json')));
const nativeStartupKeys = ['webview_title','webview_body','webview_update','webview_settings','webview_retry','webview_no_update','webview_unknown_provider'];
if (Object.keys(nativeStartup).sort().join() !== Object.keys(beta).sort().join()) throw Error('All 20 native startup locales are required');
for (const [locale,strings] of Object.entries(nativeStartup)) {
  if (Object.keys(strings).sort().join() !== [...nativeStartupKeys].sort().join() || nativeStartupKeys.some(key=>typeof strings[key]!=='string' || !strings[key].trim()))
    throw Error('Incomplete native startup translation: '+locale);
}
if (Object.keys(beta).length !== 20) throw Error('All 20 beta locales are required');
const xml = s => '"'+s.replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('"','\\"').replaceAll("'","\\'").replaceAll('\n','\\n')+'"';
const tabletStrings = {};
for (const [locale,strings] of Object.entries(beta)) {
  const catalog = catalogs[locale==='zh_CN'?'zh-cn':locale] || {};
  if (releaseVersion === null) {
    tabletStrings[locale] = strings;
  } else {
    // The first sentence identifies the beta. Keep the localized capability
    // details that follow it, including the notification and consent limits.
    const limits = strings[1].match(/^[^.。।]+[.。।]\s*(\S.*)$/u)?.[1];
    const unavailable = locale === 'en' ? 'Unavailable' : catalog.Unavailable;
    if (!limits || !unavailable) throw Error('Incomplete production Tablet translation: '+locale);
    tabletStrings[locale] = [unavailable, limits, ...strings.slice(2)];
  }
  const [unavailable, limits] = tabletStrings[locale];
  const values = {...Object.fromEntries(Object.entries(labels).map(([k,id])=> {
    if (locale !== 'en' && !catalog[id]) throw Error('Missing reused translation: '+locale+' / '+id);
    return [k,catalog[id] || id];
  })), unavailable, limits, ...nativeStartup[locale]};
  const qualifier = locale==='en' ? 'values' : locale==='zh_CN' ? 'values-zh-rCN' : 'values-'+locale;
  generated.set('res/'+qualifier+'/strings.xml',Buffer.from('<?xml version="1.0" encoding="utf-8"?>\n<resources>\n'+
    Object.entries(values).map(([k,v])=>'  <string name="'+k+'" formatted="false">'+xml(v)+'</string>').join('\n')+'\n</resources>\n'));
}
generated.set('assets/web/beta-i18n.js',Buffer.from('window.TabletStrings = '+
  (releaseVersion === null ? betaStrings : JSON.stringify(tabletStrings))+
  ';\nwindow.TabletSystemStrings = '+JSON.stringify(systemStrings)+';'));
// Detect mid-projection edits before replacing the previous generated projection.
for (const [p,b] of buffers) if (!b.equals(fs.readFileSync(p))) throw Error('Source changed while projecting: '+p);
fs.mkdirSync(out,{recursive:true});
fs.rmSync(out,{recursive:true});
for (const [p,b] of generated) { const dest = path.join(out,p); fs.mkdirSync(path.dirname(dest),{recursive:true}); fs.writeFileSync(dest,b); }
const manifest = {format:1, kind:releaseVersion === null ? 'debug-beta-generated-build-projection' : 'production-generated-build-projection',
  sourceHash, inputs:hashes, ...(releaseVersion === null ? {} : {releaseVersion}),
  transformations:['index: Tablet title, adapter and responsive stylesheet',
    'handbook: canonical offline reader, 20 compiled catalogs and isolated Android print bridge',
    'timezones: verified common normative data/resolver/runtime/license loaded synchronously before the adapter and app with hash-checked shared app/worker time-path adapters',
    'alarms: shared port-adapters helper preserves opaque DISPLAY properties/parameters and blocks ambiguous edits',
    'fonts: live Windows font-face rules, bundled font bytes and licenses (no Android system-font substitution)',
    'anwendung: expose existing editor guard + durable action queue; reuse canonical DAV account/selection renderers for native setup and read-only discovery with revision fences; add explicit Android copies with canonical normalization/time-zone display and append-only local commit; keep synchronization unsupported; expose regional form and suppress unsupported native automatic time-zone polling',
    'i18n-active: concatenate canonical catalogs', 'native resources: reuse catalogs + 20 manual beta translations'],
  outputs:Object.fromEntries([...generated].map(([p,b])=>[p,sha(b)]))};
fs.writeFileSync(path.join(out,'assets/projection.json'),JSON.stringify(manifest,null,2)+'\n');
console.log('Generated desktop projection: '+sourceHash);
