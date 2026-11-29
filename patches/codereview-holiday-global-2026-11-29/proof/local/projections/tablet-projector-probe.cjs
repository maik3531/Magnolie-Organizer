#!/usr/bin/env node
// Refs #860: run the existing projector with output-only filesystem redirection.
// Canonical inputs and projector bytes are unchanged. No native build is run.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const {createHash} = require('node:crypto');
const repo = path.resolve(process.argv[2]);
const target = path.resolve(process.argv[3]);
const reportPath = path.resolve(process.argv[4]);
const tablet = path.join(repo,'Magnolie-Organizer-Android-Tablet-Beta');
const projector = path.join(tablet,'tools/project-web.cjs');
const originalOut = path.join(tablet,'app/build/generated/projection');
const candidate = path.join(tablet,'artifacts/candidate.json');
const sha = bytes => createHash('sha256').update(bytes).digest('hex');
const logs = [];
const writes = [];
function mappedOutput(p) {
  const absolute = path.resolve(String(p));
  assert(absolute === originalOut || absolute.startsWith(originalOut+path.sep), 'Projector attempted a write outside its disposable output');
  return path.join(target,path.relative(originalOut,absolute));
}
const readOnlyInputs = {
  readFileSync:(p,...args)=>fs.readFileSync(p,...args),
  readdirSync:(p,...args)=>fs.readdirSync(p,...args),
  // Candidate staleness bookkeeping is intentionally unavailable in this probe.
  existsSync:p=>path.resolve(String(p)) === candidate ? false : fs.existsSync(p),
  mkdirSync:(p,...args)=>{const dest=mappedOutput(p);writes.push(path.relative(target,dest));return fs.mkdirSync(dest,...args);},
  rmSync:(p,...args)=>{const dest=mappedOutput(p);return fs.rmSync(dest,...args);},
  writeFileSync:(p,...args)=>{const dest=mappedOutput(p);writes.push(path.relative(target,dest));return fs.writeFileSync(dest,...args);},
};
const program=fs.readFileSync(projector);
const allowedFs = new Set(Object.keys(readOnlyInputs));
for(const match of program.toString().matchAll(/\bfs\.([A-Za-z0-9_]+)/g))
  assert(allowedFs.has(match[1]),'Unreviewed filesystem operation: '+match[1]);
vm.runInNewContext(program.toString(),{
  __dirname:path.dirname(projector),Buffer,
  require:name=>{
    if(name==='node:fs') return readOnlyInputs;
    assert(['node:path','node:vm','node:crypto'].includes(name),'Unexpected projector dependency');
    return require(name);
  },
  process:{argv:[process.execPath,projector],exit:code=>{throw Error('Unexpected projector exit '+code);}},
  console:{log:message=>logs.push(String(message))},
},{filename:projector});

const web=path.join(target,'assets/web');
const source=fs.readFileSync(path.join(repo,'magnolie-organizer/web/anwendung.js'),'utf8');
const projectedApp=fs.readFileSync(path.join(web,'anwendung.js'),'utf8');
// Same reversible comparison used by existing tests/web.test.cjs, without its
// unrelated browser/UI suite or dependencies.
const withoutTimezone=require(path.join(repo,'port-adapters/timezones/projection-patches.cjs'))(
  projectedApp,name=>fs.readFileSync(path.join(repo,'port-adapters/timezones',name)),true,source);
const projected=require(path.join(repo,'port-adapters/occurrence-identity-projection.cjs'))(
  withoutTimezone,name=>fs.readFileSync(path.join(repo,'port-adapters',name)),true);
const alarmAnchor='    for (const alarm of saubereAlarme(termin.alarme).filter((a) => a.bearbeitbar && a.aktiviert)) {';
const alarmStart=source.indexOf(alarmAnchor);
let withoutAlarmAdapter=projected;
if(alarmStart>=0) {
  const alarmEnd=source.indexOf('\n    }',alarmStart)+6;
  assert.equal((projected.match(/PORT_DISPLAY_ALARM_HELPER_BEGIN/g)||[]).length,1);
  assert.equal(projected.split('    neu.push(...portDisplayAlarmLines(termin, vorher, alt));').length,2);
  withoutAlarmAdapter=projected.replace(/\/\*PORT_DISPLAY_ALARM_HELPER_BEGIN\*\/[\s\S]*?\/\*PORT_DISPLAY_ALARM_HELPER_END\*\/\n/g,'')
    .replace('    neu.push(...portDisplayAlarmLines(termin, vorher, alt));',source.slice(alarmStart,alarmEnd));
} else {
  assert(!projected.includes('PORT_DISPLAY_ALARM_HELPER_BEGIN'));
  assert(projected.includes('    neu.push(...erhalteDisplayAlarme(termin, vorher, alt));'));
}
const reviewed=withoutAlarmAdapter.replace(/\/\*TABLET_ICS_([A-Z_]+)_BEGIN\*\/[\s\S]*?\/\*TABLET_ICS_\1_END\*\//g,'')
  .replace(/\/\*TABLET_DAV_([A-Z_]+)_BEGIN\*\/[\s\S]*?\/\*TABLET_DAV_\1_END\*\//g,'')
  .replace(/\/\*TABLET_SYSTEM_ACTIONS_BEGIN\*\/[\s\S]*?\/\*TABLET_SYSTEM_ACTIONS_END\*\//g,'');
const ordered=reviewed.replace('  if (document.readyState === "loading" || document.currentScript?.defer && document.readyState === "interactive") {','  if (document.readyState === "loading") {');
const restored=ordered.replace('  window.MagnolieTabletActions = { afterSave: (action, failed) => navigiereMitGuard(() => nachDauerhaftemSpeichern(action, failed)), persist: (action, failed) => nachDauerhaftemSpeichern(action, failed), exportCalendar: art => starteExport(art) };\n','')
  .replace('    { id: "regional", name: msgid("Language and regional display") },\n','')
  .replace('  async function aktualisiereAutomatischeZeitzone() { return;','  async function aktualisiereAutomatischeZeitzone() {');
assert.equal(restored,source,'Existing tablet adapter reversal differs from current canonical app');
const notice=fs.readFileSync(path.join(repo,'magnolie-organizer-windows/app/web/calendar-data-NOTICE.txt'));
assert.deepEqual(fs.readFileSync(path.join(web,'calendar-data-NOTICE.txt')),notice);
const appearance=fs.readFileSync(path.join(repo,'magnolie-organizer/web/appearance.js'));
assert.deepEqual(fs.readFileSync(path.join(web,'appearance.js')),appearance);
assert.deepEqual(fs.readFileSync(path.join(repo,'magnolie-organizer-windows/app/web/appearance.js')),appearance);
const festivalContract=fs.readFileSync(path.join(repo,'contracts/holiday-festival-identities.json'));
const manifest=JSON.parse(fs.readFileSync(path.join(target,'assets/projection.json')));
assert.equal(manifest.inputs['magnolie-organizer-windows/app/web/calendar-data-NOTICE.txt'],sha(notice));
assert.equal(manifest.inputs['magnolie-organizer/web/anwendung.js'],sha(Buffer.from(source)));
assert.equal(manifest.inputs['magnolie-organizer/web/appearance.js'],sha(appearance));
assert.equal(manifest.inputs['contracts/holiday-festival-identities.json'],sha(festivalContract));
const report={
  platform:'Android Tablet',status:'pass',nativeBuildOrDeviceRun:false,
  projector:'Magnolie-Organizer-Android-Tablet-Beta/tools/project-web.cjs',projectorSha256:sha(program),
  method:'Unchanged existing projector in VM; only generated-output writes redirected to temporary directory; candidate bookkeeping unavailable; unreviewed writes rejected.',
  canonicalAppSha256:sha(Buffer.from(source)),projectedAppSha256:sha(Buffer.from(projectedApp)),
  restoredAppSha256:sha(Buffer.from(restored)),wholeAppRestoredToCanonical:true,
  noticeSha256:sha(notice),noticeBytes:notice.length,noticeByteIdentical:true,
  appearanceSha256:sha(appearance),appearanceBytes:appearance.length,appearanceByteIdentical:true,
  desktopAppearanceSourcesIdentical:true,festivalIdentityContractSha256:sha(festivalContract),
  projectionSourceHash:manifest.sourceHash,inputManifestBindsCurrentNoticeAndApp:true,
  outputWriteOperations:writes.length,logs,
};
fs.writeFileSync(reportPath,JSON.stringify(report,null,2)+'\n');
console.log('PASS Tablet: current notice bytes identical; existing adapter reversal restores complete current anwendung.js');
console.log('PASS Tablet: complete appearance.js including current festival identities is byte-identical to both desktop sources');
