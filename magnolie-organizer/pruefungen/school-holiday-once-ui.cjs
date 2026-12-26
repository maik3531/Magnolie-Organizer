"use strict";
// Refs #161: execute both actual desktop sources and their save/normalization
// paths. Native operating-system delivery is tested separately by each port.
const assert = require("node:assert/strict"), fs = require("node:fs"), path = require("node:path");
const cp = require("node:child_process"), Module = require("node:module");
const { createHash, webcrypto } = require("node:crypto");
const linuxRoot = path.resolve(__dirname, "..");
const canonicalWindows = path.resolve(linuxRoot, "../magnolie-organizer-windows");
const windowsRoot = fs.existsSync(path.join(canonicalWindows, "tests/desktop-state-regressions.js"))
  ? canonicalWindows : path.resolve(linuxRoot, "../..");
const root = path.dirname(windowsRoot), python = process.env.MAGNOLIE_PYTHON || "python3";
const timezoneBootstrap = cp.execFileSync(python, ["-c", `
import importlib.util, sys
spec = importlib.util.spec_from_file_location('holiday_once_timezones', 'werkzeuge/zeitzonen_erzeugen.py')
module = importlib.util.module_from_spec(spec); spec.loader.exec_module(module)
sys.stdout.buffer.write(module.build_assets(module.read_inputs(module.source_directory()))['normative-timezones.js'])
`], { cwd: linuxRoot, encoding: "utf8", maxBuffer: 64 * 1024 * 1024 });
const harnessFile = path.join(windowsRoot, "tests/desktop-state-regressions.js"), harness = new Module(harnessFile, module);
harness.filename = harnessFile; harness.paths = Module._nodeModulePaths(path.dirname(harnessFile));
harness.holidayTimezoneBootstrap = timezoneBootstrap;
let source = fs.readFileSync(harnessFile, "utf8").split("async function run(web)")[0];
const read = 'w.eval(fs.readFileSync(path.join(web, "normative-timezones.js"), "utf8"));';
assert.equal(source.split(read).length, 2);
source = source.replace(read, "w.eval(module.holidayTimezoneBootstrap);");
harness._compile(source + "\nmodule.exports = { boot };", harnessFile);
const plain = value => JSON.parse(JSON.stringify(value));
const frame = parts => parts.map(part => Buffer.byteLength(part, "utf8") + ":" + part).join("");
const key = parts => "school-holiday-once:" + createHash("sha256").update(frame(parts), "utf8").digest("hex");
const sourceId = "owned-calendar", rule = { feld: "icsQuelleId", id: sourceId };
const periodKey = (uid, source = sourceId) => key(["v1", "import", "icsQuelleId", source, "uid", uid, ""]);
const event = (extra = {}) => ({ id: "local-event", uid: "external-event", icsQuelleId: sourceId, titel: "School break",
  datum: "2030-07-01", endDatum: "2030-07-12", zeit: "", endZeit: "", ...extra });
const book = (termine = [event()], extra = {}) => ({ termine, ...extra, einstellungen: {
  allgemein: { handbuchHinweisGezeigt: true }, ort: { land: "DE", region: "DE-SN", ferien: true },
  ...extra.einstellungen, erinnerung: { an: true, schulferienEinmal: true, schulferienQuellen: [plain(rule)],
    ...extra.einstellungen?.erinnerung } } });
const lower = Date.parse("2029-01-01T00:00:00Z"), upper = Date.parse("2032-01-01T00:00:00Z");
const periods = (b, data = b.t.daten(), from = lower, through = upper) => plain(b.t.schulferienPerioden(data, from, through));
let assertions = 0, scenarios = 0;
function equal(actual, expected, message) { assert.deepEqual(plain(actual), plain(expected), message); assertions++; }
function check(value, message) { assert.ok(value, message); assertions++; }
async function scenario(web, name, data, run) {
  const b = await harness.exports.boot(web, plain(data));
  try { await run(b); scenarios++; }
  catch(error) { error.message = path.relative(root, web) + " / " + name + ": " + error.message; throw error; }
  finally { b.close(); }
}
function save(b) {
  b.t.speichereJetzt(); const sent = b.saves().at(-1); check(sent, "The real book save path emitted bytes");
  b.w.App.gespeichert({id:sent.id,ok:true}); return JSON.parse(sent.text);
}
async function run(web) {
  await scenario(web, "independent identity vectors", {}, async b => {
    const vectors = [[], [""], ["", ""], ["v1", "native", "openholidays", "DE", "", "id"],
      ["v1", "import", "icsQuelleId", "Ä😀:source", "uid", "A/B", ""],
      ["v1", "import", "icsQuelleId", " e\u0301 ", "period", "é", ""], ["x".repeat(2048), "界".repeat(2048)]];
    for (const parts of vectors) {
      const digest = Buffer.from(await webcrypto.subtle.digest("SHA-256", new TextEncoder().encode(frame(parts)))).toString("hex");
      equal(b.t.schulferienEinmalSchluessel(parts), "school-holiday-once:" + digest, "Product framing equals independent WebCrypto digest");
    }
    for (const invalid of [0, false, {}, [], "\ud800", "\udc00", "x\u0000y", "x\n", "x\u007f", "x".repeat(2049)])
      equal(b.t.schulferienEinmalSchluessel(["v1", invalid]), "", "Invalid identity cannot produce a key");
    check(key(["ab", "c"]) !== key(["a", "bc"]), "Length framing prevents ambiguous concatenation");
    check(key(["é"]) !== key(["e\u0301"]), "Unicode normalization does not merge identities");
  });
  await scenario(web, "strict default and opt-in save", {}, async b => {
    equal(b.t.daten().einstellungen.erinnerung.schulferienEinmal, false, "New books remain silent by default");
    for (const value of ["true", 1, [], {}, null])
      equal(b.t.normalisiere(book([], {einstellungen:{erinnerung:{schulferienEinmal:value}}})).einstellungen.erinnerung.schulferienEinmal,
        false, "Only literal true opts in");
    b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-erinnerung").click();
    const control = b.w.document.querySelector("#erinnerung-schulferien-einmal"); check(control && !control.checked, "The option is visible and initially unchecked");
    control.checked = true; control.dispatchEvent(new b.w.Event("change", {bubbles:true}));
    equal(b.t.daten().einstellungen.erinnerung.schulferienEinmal, true, "Changing the checkbox applies without a second confirmation");
    const saved=save(b); equal(b.t.normalisiere(saved).einstellungen.erinnerung.schulferienEinmal,true,"The real saved book reopens with opt-in");
    control.checked=false;control.dispatchEvent(new b.w.Event("change",{bubbles:true}));
    equal(b.t.daten().einstellungen.erinnerung.schulferienEinmal,false,"The option can be revoked directly");
  });
  await scenario(web, "period identity and existing-source isolation", book(), async b => {
    const original=periods(b); equal(original.length,1,"A selected multiday all-day event supplies one period");
    equal(original[0],{key:periodKey("external-event"),von:"2030-07-01",bis:"2030-07-12",name:"School break",vertraulich:false},"Complete common projection");
    const corrected=book([event({id:"new-local-id",titel:"Translated title",datum:"2030-07-02",endDatum:"2030-07-15"})]);
    equal(periods(b,corrected)[0].key,original[0].key,"Title, local ID and corrected date boundaries keep one delivery identity");
    equal(periods(b,book([event(),event({icsQuelleId:"personal",id:"private"})])).length,1,"An unselected same-title source does not become a holiday");
    equal(periods(b,book([event({icsQuelleId:"",syncKalenderUid:sourceId})])).length,0,"The field is part of source identity");
    const other=book([event(),event({icsQuelleId:"second",id:"other"})],{einstellungen:{erinnerung:{schulferienQuellen:[rule,{feld:"icsQuelleId",id:"second"}]}}});
    equal(periods(b,other).map(p=>p.key).sort(),[periodKey("external-event"),periodKey("external-event","second")].sort(),"Same UID in distinct selected sources remains distinct");
    equal(periods(b,book([event()],{einstellungen:{erinnerung:{schulferienQuellen:[]}}})),[],"Revoking a source removes its optional alarm");
    equal(periods(b,book([event()],{einstellungen:{erinnerung:{schulferienEinmal:false}}})),[],"Turning off the option removes all optional alarms");
  });
  await scenario(web, "daily grouping and ambiguity", book(), async b => {
    const daily=[1,2,3].map(day=>event({id:"day-"+day,uid:"day-"+day,datum:"2030-07-0"+day,endDatum:""}));
    equal(periods(b,book(daily)),[],"Independent day UIDs never recreate daily alarms");
    const explicit={id:"group-1",von:"2030-07-01",bis:"2030-07-03"};
    daily.forEach(t=>t.schulferienPeriode=explicit);
    equal(periods(b,book(daily)).length,1,"An explicitly shared period yields one alarm");
    equal(periods(b,book(daily))[0].key,key(["v1","import","icsQuelleId",sourceId,"period","group-1",""]),"Explicit groups use their stable ID");
    const conflicting=plain(daily); conflicting[2].schulferienPeriode.bis="2030-07-04";
    equal(periods(b,book(conflicting)),[],"Conflicting dates for the same period mute the whole group");
    equal(periods(b,book([event(),event({datum:"2030-07-02"})])),[],"Conflicting multiday copies also remain silent");
    for(const bad of [{id:1,von:explicit.von,bis:explicit.bis},{...explicit,id:"\ud800"},{...explicit,bis:"2030-02-31"},{...explicit,von:"2030-07-05"},null])
      equal(periods(b,book([event({schulferienPeriode:bad})])),[],"Malformed explicit period does not fall back to a broader UID alarm");
    const invalidGroup=book([daily[0],{...daily[1],schulferienPeriode:{...explicit,bis:"2030-02-31"}}]);
    equal(periods(b,b.t.normalisiere(invalidGroup)),[],"Normalization retains the known invalid group identity and poisons its valid sibling");
    const invalidRaw={...daily[1],icsRoundtrip:["UID:day-2","DTSTART;VALUE=DATE:20300231","DTEND;VALUE=DATE:20300301"]};
    equal(periods(b,book([daily[0],invalidRaw])),[],"Invalid Gregorian raw dates cannot authorize an explicitly grouped day");
    equal(periods(b,book([event({datum:"2030-07-05",schulferienPeriode:explicit})])),[],"The event must lie inside its explicit period");
  });
  await scenario(web, "source provenance survives save and reimport", book([event({schulferienPeriode:{id:"group-owned",von:"2030-07-01",bis:"2030-07-20"}})]),async b=>{
    const prior=periods(b)[0].key, saved=save(b), reopened=b.t.normalisiere(saved);
    equal(periods(b,reopened)[0].key,prior,"Explicit group identity survives saved book reopening");
    await b.w.App.importErgebnis({art:"ics",termine:[event({id:"new-import",geaendert:Date.now()+1000,titel:"New title"})]});
    equal(periods(b)[0].key,prior,"A same-source, same-UID reimport keeps the explicit local grouping");
    const malformed=b.t.normalisiere(book([event({uid:42})]));
    equal(periods(b,malformed),[],"Generic normalization cannot make a numeric UID eligible");
    const nonselected=plain(b.t.daten().termine[0]); nonselected.icsQuelleId="personal";
    equal(periods(b,book([nonselected])),[],"Saved group metadata cannot authorize another source");
  });
  await scenario(web,"explicit daily grouping UI and correction",book([1,2,3].map(day=>event({id:"ui-day-"+day,uid:"ui-day-"+day,datum:"2030-07-0"+day,endDatum:""}))),async b=>{
    const before=plain(b.t.daten().termine);
    b.t.oeffneEinstellungen();b.w.document.querySelector("#einst-tab-erinnerung").click();
    const button=b.w.document.querySelector("[data-schulferien-perioden-quelle]");check(button&&!button.disabled,"The selected daily calendar offers an explicit grouping action");
    button.click();check(b.w.document.querySelector("#schulferien-periode-dialog"),"The actual period dialog opens");
    const from=b.w.document.querySelector("#schulferien-periode-von"),through=b.w.document.querySelector("#schulferien-periode-bis");
    b.t.setzeDatumswert(from,"2030-07-01");b.t.setzeDatumswert(through,"2030-07-03");
    b.w.document.querySelector("#schulferien-periode-speichern").click();
    check(!b.w.document.querySelector("#schulferien-periode-dialog"),"The grouping saves without a second confirmation");
    const after=periods(b);equal(after.length,1,"The explicit date choice groups daily entries into one period");
    const group=b.t.daten().termine[0].schulferienPeriode.id;
    check(group&&b.t.daten().termine.every(item=>item.schulferienPeriode.id===group),"Chosen day rows share a locally created stable identity");
    equal(b.t.daten().termine.map(item=>({...plain(item),schulferienPeriode:undefined})),before.map(item=>({...item,schulferienPeriode:undefined})),"Grouping preserves original calendar records and alarms");
    save(b);
    b.t.oeffneSchulferienTagesperiode(rule);
    const selector=b.w.document.querySelector("#schulferien-periode-auswahl");selector.value=group;selector.dispatchEvent(new b.w.Event("change",{bubbles:true}));
    b.t.setzeDatumswert(b.w.document.querySelector("#schulferien-periode-von"),"2030-07-02");
    b.w.document.querySelector("#schulferien-periode-speichern").click();
    equal(periods(b)[0].key,after[0].key,"Editing an existing period keeps its once-delivery key");
    equal(periods(b)[0].von,"2030-07-02","The period beginning changes without inventing a new identity");
    check(!b.t.daten().termine[0].schulferienPeriode,"Excluded day rows remain visible but are detached from this period");
    const snapshot=JSON.stringify(b.t.daten());
    equal(b.t.setzeSchulferienTagesperiode(rule,"2030-07-01","2030-07-03"),false,"A new group cannot silently overwrite a different existing group");
    equal(JSON.stringify(b.t.daten()),snapshot,"A refused overlapping group leaves the complete book unchanged");
    equal(b.t.setzeSchulferienTagesperiode(rule,"","",group,true),true,"A deliberate removal clears the local period association");
    equal(periods(b),[],"The daily entries become silent after removing their explicit period");
    equal(b.t.daten().termine.length,3,"Removing a period never removes calendar entries");
  });
  const native={id:"local-native",ferienPeriodenId:"provider-owned",art:"school-holiday",providerType:"School",temporalScope:"FullDay",
    country:"DE",regions:["DE-SN"],von:"2030-07-01",bis:"2030-07-12",name:"Summer holidays"};
  await scenario(web,"native provider and selection",book([],{feiertage:[native]}),async b=>{
    const found=periods(b);equal(found.length,1,"A native full school period in the selected region is eligible");
    equal(found[0].key,key(["v1","native","openholidays","DE","","provider-owned"]),"Native key excludes local IDs, dates, names and regions");
    const saved=save(b);equal(saved.feiertage[0].ferienPeriodenId,"provider-owned","Provider identity is present in actual saved bytes");
    equal(periods(b,b.t.normalisiere(saved))[0].key,found[0].key,"Native identity survives book reload");
    for(const change of [{art:"public-holiday"},{providerType:"BackToSchool"},{temporalScope:"HalfDay"},{country:"AT"},{regions:["DE-BY"]},{ferienPeriodenId:"\ud800"},{ferienPeriodenId:null}])
      equal(periods(b,book([],{feiertage:[{...native,...change}]})),[],"Inapplicable or malformed native row does not notify");
    for(const ort of [{land:"DE",region:"",ferien:true},{land:"DE",region:"DE-SN",ferien:false},{land:"AT",region:"AT-1",ferien:true}])
      equal(periods(b,book([],{feiertage:[native],einstellungen:{ort}})),[],"The actual country/region/visibility selection is honored");
    const origin={...native,sourceId:"reviewed-provider",sourceRecordId:"record-123",sourceScope:"scope-1",sourceRevision:"a".repeat(64)};
    const base=periods(b,book([],{feiertage:[origin]}))[0].key;
    equal(base,key(["v1","native","reviewed-provider","DE","scope-1","record-123"]),"Existing reviewed provenance supplies the stable native identity");
    equal(periods(b,book([],{feiertage:[{...origin,sourceRevision:"b".repeat(64),von:"2030-07-03",name:"Correction"}]}))[0].key,base,"A source revision/date/name correction does not create another alarm");
    equal(periods(b,book([],{feiertage:[native,{...native,regions:["DE-BY"]}],einstellungen:{ort:{land:"DE",alleRegionen:true,ferien:true}}})).length,1,"Changing or broadening selected regions does not duplicate a provider period");
    for (const bad of [{...origin,sourceRevision:"broken"},{...native,sourceId:"partial-origin"}]) {
      equal(periods(b,book([],{feiertage:[bad]})),[],"Malformed stronger provenance cannot use the weaker provider ID");
      const normalized=b.t.normalisiere(book([],{feiertage:[bad]}));
      check(normalized.feiertage[0].schulferienHerkunftUngueltig,"Normalization preserves the rejected provenance evidence");
      equal(periods(b,b.t.normalisiere(normalized)),[],"Saving and reopening cannot enable a provenance fallback");
    }
    for (const end of ["", "2030-06-30", "2030-02-31"]) {
      const bad={...native,bis:end};
      equal(periods(b,book([],{feiertage:[native,bad]})),[],"An invalid boundary poisons the known native period identity");
      const normalized=b.t.normalisiere(book([],{feiertage:[native,bad]}));
      check(normalized.feiertage[1].schulferienZeitraumUngueltig,"Display date repair retains the missing period evidence");
      equal(periods(b,b.t.normalisiere(normalized)),[],"Saving a repaired native row cannot authorize a once alarm");
    }
    check(!b.t.schulferienPeriodenMetadaten({...native,schulferienZeitraumUngueltig:true,schulferienHerkunftUngueltig:true},true).schulferienZeitraumUngueltig,
      "A genuinely new valid provider period recomputes stale invalid-span evidence");
  });
  await scenario(web,"actual native correction merge",book([],{feiertage:[native]}),async b=>{
    const prior=periods(b)[0],oldId=b.t.daten().feiertage[0].id;
    const request={land:"DE",region:"DE-SN",alleRegionen:false,ferien:true,jahre:[2030]};
    const result=b.t.wendeFeiertageDatenAn({feiertage:[{...native,von:"2030-07-02",bis:"2030-07-15",name:"Corrected provider name"}],jahre:[2030],abrufbereiche:[],quellen:[]},request);
    check(result!==null,"The real native import merge accepts the selected provider period");
    equal(b.t.daten().feiertage.length,1,"Provider date corrections replace their exact identified period without a conflicting old copy");
    equal(b.t.daten().feiertage[0].id,oldId,"The native correction preserves the local object identity");
    equal(periods(b)[0].key,prior.key,"The native correction preserves the durable once-delivery identity");
    equal(periods(b)[0].von,"2030-07-02","The corrected start reaches the scheduling projection");
  });
  await scenario(web,"timed, cancelled and excluded entries",book(),async b=>{
    for(const change of [{zeit:"10:00"},{endZeit:"10:00"},{icsStatus:"CANCELLED"},{icsRoundtrip:["STATUS:CANCELLED"]},{icsRoundtrip:["DTSTART:20300701T080000Z"]}])
      equal(periods(b,book([event(change)])),[],"Timed/cancelled events do not acquire a holiday alarm");
    const excluded=book([event({kalenderQuelle:{id:"excluded"}})],{einstellungen:{adressen:{gruppenAusschluss:{enabled:true,notifications:{scope:"appointments",groups:[],calendars:["excluded"]}}}}});
    equal(periods(b,excluded),[],"Existing calendar exclusion also applies to the optional alarm");
    equal(periods(b,book([event({vertraulich:true})]))[0].vertraulich,true,"Confidential provenance reaches native filtering");
    equal(periods(b,book([event({icsRoundtrip:["CLASS:PRIVATE"]})]))[0].vertraulich,true,"Raw private calendar provenance also reaches native filtering");
  });
  const series=event({uid:"yearly-school",icsRoundtrip:["UID:yearly-school","DTSTART;VALUE=DATE:20300701","DTEND;VALUE=DATE:20300713","RRULE:FREQ=YEARLY;COUNT=2"]});
  await scenario(web,"original recurrence identity and detached correction",book([series]),async b=>{
    const result=periods(b);equal(result.length,2,"A yearly multiday school series supplies one alarm per occurrence");
    equal(result.map(p=>p.key),["2030-07-01","2031-07-01"].map(date=>key(["v1","occurrence",periodKey("yearly-school"),date])),"Each series key is bound to the original DATE");
    const moved=event({id:"detached",uid:"yearly-school#20310701",icsSerienUid:"yearly-school",datum:"2031-07-03",endDatum:"2031-07-15",
      icsRoundtrip:["UID:yearly-school","RECURRENCE-ID;VALUE=DATE:20310701","DTSTART;VALUE=DATE:20310703","DTEND;VALUE=DATE:20310716"]});
    const replaced=periods(b,book([series,moved]));equal(replaced.length,2,"A detached instance replaces its master occurrence");
    equal(replaced.find(p=>p.von==="2031-07-03").key,result[1].key,"A moved instance keeps the original recurrence date identity");
    const gone=periods(b,book([series,{...moved,icsStatus:"CANCELLED"}]));equal(gone.length,1,"A cancelled detached instance removes the period");
    const rawRange=["UID:yearly-school","RECURRENCE-ID;VALUE=DATE;RANGE=THISANDFUTURE:20310701",
      "DTSTART;VALUE=DATE:20310703","DTEND;VALUE=DATE:20310716","SUMMARY:Private range title"];
    for (const privateRange of [{...moved,icsRoundtrip:[...rawRange,"CLASS:PRIVATE"]},
      {...moved,vertraulich:true,icsRoundtrip:rawRange}]) {
      const longer={...series,icsRoundtrip:series.icsRoundtrip.map(line=>line.replace("COUNT=2","COUNT=3"))};
      const result=periods(b,book([longer,privateRange]),lower,Date.parse("2033-01-01T00:00:00Z"));
      equal(result.length,3,"A range override retains the intended occurrences");
      equal(result.map(p=>p.vertraulich),[false,true,true],"Private range contents stay confidential on detached and future master occurrences");
      equal(result.filter(p=>!p.vertraulich).map(p=>p.name),["School break"],"The normal native privacy filter cannot expose the private range title");
    }
    const broken={...series,id:"broken-copy",icsRoundtrip:series.icsRoundtrip.map(line=>line.startsWith("DTEND")?"DTEND;VALUE=DATE:20300231":line)};
    equal(periods(b,book([series,broken])),[],"Malformed raw boundaries poison known occurrence identities as well as their base");
  });
  await scenario(web,"recorded real OpenHolidays ICS",{},async b=>{
    const imported=JSON.parse(fs.readFileSync(path.join(__dirname,"fixtures/openholidays-schulferien-bw-2026.import.json"),"utf8")).payload.termine;
    const data=book(imported,{einstellungen:{erinnerung:{schulferienQuellen:[{feld:"icsQuelleId",id:imported[0].icsQuelleId}]}}});
    const found=periods(b,b.t.normalisiere(data),Date.parse("2025-01-01T00:00:00Z"),Date.parse("2027-12-31T23:59:59Z"));
    equal(found.length,6,"The six real multiday VEVENT periods are eligible, the separate one-day record stays silent");
    equal(new Set(found.map(p=>p.key)).size,6,"Real recurring titles do not merge distinct provider UIDs");
    equal(found.find(p=>p.von==="2026-07-30").bis,"2026-09-12","The actual decoder's inclusive end date is preserved");
  });
}
(async()=>{for(const web of [path.join(linuxRoot,"web"),path.join(windowsRoot,"app/web")]) await run(web);
  console.log(`School holiday once UI: ${scenarios} scenarios / ${assertions} assertions passed (both desktop sources).`);
})().catch(error=>{console.error(error);process.exitCode=1;});
