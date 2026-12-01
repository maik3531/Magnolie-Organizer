"use strict";
// Refs #860. Actual Python service replies -> both complete desktop scripts ->
// normal settings callback, date display, exports, SaveACK and application reopen.
const fs = require("node:fs"), path = require("node:path"), os = require("node:os"), Module = require("node:module");
const assert = require("node:assert/strict"), {execFileSync} = require("node:child_process");
const {createHash} = require("node:crypto");
const root = path.resolve(__dirname, "../.."), scratch = fs.mkdtempSync(path.join(os.tmpdir(), "holiday-countries-860-"));
function harness(relative, boundary, exports) {
  const file = path.join(root, relative), text = fs.readFileSync(file, "utf8");
  assert.equal(text.split(boundary).length, 2, "Real full-script harness boundary is unique");
  const mod = new Module(file, module); mod.filename = file; mod.paths = Module._nodeModulePaths(path.dirname(file));
  mod._compile(text.split(boundary)[0] + "\nmodule.exports = {" + exports + "};", file);
  return mod.exports;
}
const {boot} = harness("magnolie-organizer-windows/tests/holiday-cache.js", "const cases = [];", "boot");
const setupHarness = harness("magnolie-organizer-windows/tests/setup-holidays.js", "const address = {", "boot");
const visual = harness("magnolie-organizer-windows/tests/holiday-semantics.js",
  "const cases = [], test = (name, fn) => cases.push({ name, fn });",
  "calendarCell, assertCalendar, assertYearMini, assertAgenda, assertPlanner");
const responseFile = path.join(scratch, "actual-python-responses.json");
execFileSync(process.env.MAGNOLIE_PYTHON || process.env.PYTHON || "python3", ["-B", path.join(root,
  "magnolie-organizer/pruefungen/test_holiday_official_catalog.py"), "--emit-responses", responseFile],
  {cwd: root, encoding:"utf8", maxBuffer:8 * 1024 * 1024});
const actual = JSON.parse(fs.readFileSync(responseFile, "utf8"));
assert.equal(actual.cases.length, 20, "All actual service scopes and school opt-ins are captured");
const plain = value => JSON.parse(JSON.stringify(value));
const expectedCountries = "AD AE AL AT AU BE BG BH BY CA CH CN CZ DE DJ DK DZ EE EG ES FR GB HR HU IE IN IQ IT JO JP KM KW LB LI LT LU LV LY MA MC MD MR MT MX NL NO NZ OM PL PS PT QA RO RS RU SA SD SE SI SK SM SO SY TD TN TR UA US VA YE ZA".split(" ");
const newCountries = "AD AL BG BY EE HR HU IE LT LV MC MD MT MX PT RO RS SE SI SK SM VA ZA US GB RU TR".split(" ");
const locales = "en de fr es it nl pt ru cs pl hsb da nb hi zh_CN ja ar uk be tr".split(" ");
const cases = [], test = (name, fn) => cases.push({name, fn});
const settings = b => { b.t.oeffneEinstellungen(); b.w.document.querySelector("#einst-tab-ort").click(); };
const choose = (b, country) => {
  settings(b); const select = b.w.document.querySelector("#ort-land"); select.value = country;
  select.dispatchEvent(new b.w.Event("change", {bubbles:true}));
};
const dates = b => plain(b.t.zeitKalenderProjektion()).holidays.map(row => row.date);
const responseCase = (country, region = "", school = false, all = false) => actual.cases.find(item =>
  item.query.land === country && item.query.region === region && item.query.ferien === school && !!item.query.regionen.length === all);
function imported(web, sample, cached = []) {
  assert.ok(sample, "Actual adapter reply exists for the requested concrete selection");
  const q = sample.query, b = boot(web, cached, {land:q.land, region:q.region, alleRegionen:!!q.regionen.length, ferien:q.ferien});
  const request = b.start(3);
  assert.deepEqual(request.jahre, q.jahre, "UI issues the exact three-year request exercised by the real adapter");
  assert.equal(request.land, q.land); assert.equal(request.region, q.region);
  assert.deepEqual(request.regionen, [], "Official school/employee alternatives are never combined");
  assert.equal(request.ferien, q.ferien && q.land !== "RU", "Published school opt-in and local-only school display remain distinct");
  b.reply(sample.response); return b;
}

test("Calendar list contains 71 reviewed calendar countries, not empty Brazil or guessed language defaults", web => {
  const b = boot(web, [], {land:"", region:""});
  try {
    settings(b);
    assert.deepEqual([...b.w.document.querySelector("#ort-land").options].map(o=>o.value).filter(Boolean).sort(), expectedCountries);
    assert.equal(b.w.document.querySelectorAll('#ort-land option[value="BR"]').length, 0);
  } finally { b.close(); }
});
for (const code of newCountries) test(`${code}: visible selection reaches the native country request`, web => {
  const b = boot(web, [], {land:"DE", region:"DE-SN", ferien:true});
  try {
    choose(b, code); const request = b.start();
    assert.equal(request.land, code); assert.equal(request.region, "");
    if (code === "RU") {
      assert.equal(request.ferien, false, "A local-only calendar cannot silently request a national school calendar");
      assert.equal(b.w.document.querySelector("#ort-ferien").disabled, false, "Deliberately imported local calendars remain displayable");
      assert.match(b.w.document.querySelector("#ort-ferien-text").textContent, /Show imported school holidays/);
      assert.match(b.w.document.querySelector("#ort-quelle").textContent, /local authority or school/);
    }
    if (["US","GB"].includes(code)) {
      assert.equal(request.ferien, true, "An explicit school opt-in requests the published partial school facts");
      assert.deepEqual(request.regionen, [], "Country information does not combine school authorities");
      assert.equal(b.w.document.querySelector("#ort-ferien").disabled, false);
      assert.match(b.w.document.querySelector("#ort-ferien-text").textContent, /Include school holidays/);
      assert.match(b.w.document.querySelector("#ort-quelle").textContent, /Published school periods may not cover the whole selected year/);
      assert.match(b.w.document.querySelector("#ort-quelle").textContent, /Alternative scopes cannot be combined/);
    }
    if (["US","GB","RU","TR"].includes(code))
      assert.match(b.w.document.querySelector("#ort-quelle").textContent, /Official calendar snapshot: 2026, 2027/);
    b.reply({feiertage:[], abrufbereiche:[]});
  } finally { b.close(); }
});
for (const [country, state] of [["US","US-FED"],["US","California"],["RU","Moscow"],["TR","Ankara"],["PT","Lisboa"]])
  test(`${country}: an address subdivision cannot invent a calendar scope (${state})`, web => {
    const b = setupHarness.boot(path.join(root,web),{}, {addressChanged:true, address:{firstName:"Ada",lastName:"Example",
      street:"Example 1",postalCode:"12345",city:"Example",country,state},schoolHolidays:false,schoolHolidayRegion:""});
    try {
      const place=b.t.daten().einstellungen.ort;
      assert.equal(place.land,country); assert.equal(place.region,""); assert.equal(place.alleRegionen,false);
      assert.equal(place.ferien,false); assert.equal(b.holidays().length,0,"No address import grants a holiday retrieval opt-in");
    } finally {b.close();}
  });
test("An imported US all-regions flag cannot select federal-employment applicability", web => {
  const b=boot(web,[],{land:"US",region:"",alleRegionen:true,ferien:true});
  try {assert.equal(b.t.daten().einstellungen.ort.alleRegionen,false); assert.equal(b.t.daten().einstellungen.ort.ferien,true);}
  finally {b.close();}
});
for (const locale of locales) test(`${locale}: calendar-country names follow the interface language`, web => {
  const b = boot(web, [], {land:"US", region:"", ferien:false});
  try {
    b.w.MagnolieI18n.setLocale(locale); settings(b);
    const names = new b.w.Intl.DisplayNames([locale.replace("_","-")], {type:"region"});
    for (const country of ["US","GB","RU","TR","PT","BY"])
      assert.equal(b.w.document.querySelector(`#ort-land option[value="${country}"]`).textContent, names.of(country));
    assert.equal(b.t.daten().einstellungen.ort.land, "US", "A language change never selects another holiday country");
  } finally { b.close(); }
});
for (const failure of ["missing API", "unsupported locale", "formatter exception", "country code only", "empty country name"])
  test(`Country-name fallback: ${failure} preserves the loaded translation`, web => {
    const b = boot(web, [], {land:"US", region:"", ferien:false});
    const original = b.w.Intl.DisplayNames;
    try {
      b.w.eval(fs.readFileSync(path.join(root,web,"i18n/de.js"),"utf8"));
      b.w.MagnolieI18n.setLocale("de");
      assert.equal(b.w.MagnolieI18n.gettext("United States"), "Vereinigte Staaten", "Actual German catalog is loaded");
      b.w.Intl.DisplayNames = failure === "missing API" ? undefined : class {
        static supportedLocalesOf(locales) { return failure === "unsupported locale" ? [] : locales; }
        constructor() {
          if (failure === "unsupported locale" || failure === "formatter exception") throw new Error(failure);
        }
        of(code) { return failure === "country code only" ? code : ""; }
      };
      settings(b);
      for (const [country, source] of [["US","United States"],["GB","United Kingdom"],["RU","Russia"],["TR","Türkiye"],["PT","Portugal"],["BY","Belarus"]])
        assert.equal(b.w.document.querySelector(`#ort-land option[value="${country}"]`).textContent,
          b.w.MagnolieI18n.gettext(source), "A missing browser name uses the reviewed catalog translation");
    } finally { b.w.Intl.DisplayNames = original; b.close(); }
  });
for (const [index, sample] of actual.cases.entries()) test(`Actual adapter reply ${index+1}: ${sample.query.land}/${sample.query.region || (sample.query.regionen.length ? "all" : "country")}/school=${sample.query.ferien}`, web => {
  const old = {id:"local-school",country:sample.query.land,region:"",regions:[],nationwide:true,
    von:"2027-09-01",bis:"2027-09-03",name:"Previously imported local school calendar",art:"school-holiday",providerType:"School",temporalScope:"FullDay",comment:"Keep exact local school data"};
  const b = imported(web, sample, [old]);
  try {
    const rows = b.entries();
    assert.ok(rows.some(row => row.id === old.id), "No official public calendar erases unconfirmed local school data");
    for (const row of sample.response.feiertage) assert.ok(rows.some(saved => saved.country===row.country &&
      saved.von===row.von && saved.bis===row.bis && saved.art===row.art && saved.name.startsWith(row.name) &&
      saved.providerType===row.providerType && saved.temporalScope===row.temporalScope && saved.comment===row.comment),
      `Positive native row retains its dates and semantics: ${row.country} ${row.von} ${row.name}`);
    const saved = b.save(), reopened = boot(web, [], {}, saved);
    try { assert.deepEqual(reopened.entries(), rows, "Normal SaveACK/reopen preserves the whole imported result"); }
    finally { reopened.close(); }
    if (["RU","TR"].includes(sample.query.land))
      assert.match(b.w.document.querySelector("#ort-stand").textContent, /Public holiday coverage could not be confirmed for 2028/);
  } finally { b.close(); }
});

test("US country-only view does not apply federal-employee days to all workplaces", async web => {
  const b = imported(web, responseCase("US"));
  try {
    assert.deepEqual(dates(b), []);
    await visual.assertCalendar(b, "2026-07-03", ["Independence Day", "US-FED"], "");
    visual.assertPlanner(b, "2026-07-03", ["Independence Day", "US-FED"], "");
    settings(b); assert.equal(b.w.document.querySelector("#ort-alle-regionen"), null, "Federal scope is not labelled all states");
  } finally { b.close(); }
});
test("Explicit US federal calendar uses observed dates across calendar-year boundaries", async web => {
  const b = imported(web, responseCase("US","US-FED"));
  try {
    const present = dates(b);
    for (const day of ["2026-07-03","2027-06-18","2027-07-05","2027-12-24","2027-12-31"]) assert.ok(present.includes(day));
    for (const day of ["2026-07-04","2027-06-19","2027-07-04","2027-12-25","2028-01-01"]) assert.ok(!present.includes(day));
    await visual.assertCalendar(b,"2026-07-03",["Independence Day"],"public");
    await visual.assertYearMini(b,"2027-12-31",["New Year"],"public");
    visual.assertPlanner(b,"2027-12-31",["New Year"],"public");
  } finally { b.close(); }
});
for (const region of ["GB-ENG","GB-WLS","GB-SCT","GB-NIR"]) test(`${region}: observed Christmas and regional holidays stay in the selected constituent country`, async web => {
  const b = imported(web,responseCase("GB",region));
  try {
    const present = dates(b);
    for (const day of ["2026-12-28","2027-12-27","2027-12-28"]) assert.ok(present.includes(day));
    assert.equal(present.includes("2026-06-15"), region === "GB-SCT");
    assert.equal(present.includes("2026-03-17"), region === "GB-NIR");
    assert.ok(!present.includes("2027-12-25") && !present.includes("2027-12-26"));
    await visual.assertCalendar(b,"2027-12-27",["Christmas Day","Substitute"],"public");
  } finally { b.close(); }
});
test("RU includes January 8 and transferred rest days, never the transferred working Saturday", async web => {
  const b = imported(web,responseCase("RU"));
  try {
    const present = dates(b);
    for (const day of ["2026-01-08","2026-01-09","2026-03-09","2026-05-11","2026-12-31","2027-02-22","2027-11-05","2027-12-31"]) assert.ok(present.includes(day));
    assert.ok(!present.includes("2027-02-20"));
    assert.match(b.w.document.querySelector("#ort-quelle").textContent,/Additional working days: 2027-02-20\. Adjust working time separately\./);
    await visual.assertCalendar(b,"2026-01-08",["New Year holidays"],"public");
  } finally { b.close(); }
});
test("TR half days, overlapping full holidays and real school markers retain different meanings", async web => {
  const b = imported(web,responseCase("TR","",true));
  try {
    const present = dates(b), half = b.entries().filter(row=>row.temporalScope === "HalfDay");
    assert.equal(half.length,6);
    for (const row of half) { assert.ok(!present.includes(row.von)); assert.match(row.comment,/13:00/); }
    await visual.assertCalendar(b,"2026-10-28",["Half-day holiday","13:00"],"");
    visual.assertPlanner(b,"2026-10-28",["Half-day holiday","13:00"],"");
    await visual.assertYearMini(b,"2026-10-28",["Half-day holiday"],"");
    await visual.assertAgenda(b,"2026-10-28","Half-day holiday","");
    for(const view of ["month","week"]) {
      const cell=await visual.calendarCell(b,"2027-03-09",view);
      assert.ok(cell.classList.contains("feiertag"),"The published Ramadan day remains a full public holiday");
      const school=b.entries().find(row=>row.art==="school-holiday" && row.von<="2027-03-09" && row.bis>="2027-03-09");
      assert.ok(school && b.t.feiertageAm("2027-03-09",true).some(row=>row.art==="school-holiday"),
        "The simultaneous MEB break remains in the date's visible school records");
      assert.ok(present.includes("2027-03-09"));
    }
    const overlapping = b.entries().filter(row=>row.von==="2027-05-19" && row.art==="public-holiday");
    assert.equal(overlapping.length,2,"Both officially named coincident holidays are retained");
    const marker = b.entries().find(row=>row.von==="2027-06-25" && row.providerType==="EndOfLessons");
    assert.ok(marker);
    await visual.assertCalendar(b,marker.von,["School calendar information"],"");
    await visual.assertCalendar(b,"2026-09-06",["Summer"],"school");
    assert.ok(!b.entries().some(row=>row.providerType==="School" && row.von<="2026-09-07" && row.bis>="2026-09-07"),
      "Known preschool/first-grade orientation is not shown as a nationwide vacation");
  } finally { b.close(); }
});

test("GB separate Scotland and England selections preserve the Scottish holiday without a union", async web => {
  const b=imported(web,responseCase("GB","GB-SCT"));
  try {
    assert.equal(b.w.document.querySelector("#ort-alle-regionen"),null);
    assert.equal(b.t.daten().einstellungen.ort.region,"GB-SCT");
    await visual.assertCalendar(b,"2026-06-15",["World Cup bank holiday"],"public");
    visual.assertPlanner(b,"2026-06-15",["World Cup bank holiday"],"public");
    settings(b);let area=b.w.document.querySelector("#ort-region");
    area.value="GB-ENG";area.dispatchEvent(new b.w.Event("change",{bubbles:true}));
    const request=b.start(3);assert.equal(request.region,"GB-ENG");assert.deepEqual(request.regionen,[]);
    b.reply(responseCase("GB","GB-ENG").response);
    assert.ok(!dates(b).includes("2026-06-15"),"The Scottish date never becomes an English holiday");
    assert.ok(!b.t.feiertageAm("2026-06-15",true).some(row=>row.name.includes("World Cup bank holiday")));
    assert.ok(b.entries().some(row=>row.von==="2026-06-15" && row.regions.includes("GB-SCT")),
      "Changing constituent country preserves the separately scoped source fact");
    const saved=b.save(),reopened=boot(web,[],{},saved);
    try {
      assert.equal(reopened.t.daten().einstellungen.ort.region,"GB-ENG");
      assert.ok(!dates(reopened).includes("2026-06-15"));
      settings(reopened);area=reopened.w.document.querySelector("#ort-region");
      area.value="GB-SCT";area.dispatchEvent(new reopened.w.Event("change",{bubbles:true}));
      await visual.assertCalendar(reopened,"2026-06-15",["World Cup bank holiday"],"public");
    }
    finally {reopened.close();}
  } finally {b.close();}
});
for(const country of ["US","GB","RU"]) test(`${country}: local school import stays protected alongside the applicable school retrieval policy`, async web => {
  const old={id:"local-school-visibility",country,region:"",regions:[],nationwide:true,
    von:"2027-09-01",bis:"2027-09-03",name:"My local school holidays",art:"school-holiday",providerType:"School",temporalScope:"FullDay",comment:"Personally imported local school calendar"};
  const sample=responseCase(country,"",true),b=imported(web,sample,[old]);
  try {
    const request=b.messages.filter(row=>row.cmd==="feiertage").at(-1);
    assert.equal(request.ferien,country!=="RU","Only RU remains local-display-only; US/GB publish selected partial school calendars");
    assert.deepEqual(request.regionen,[]);
    assert.equal(b.t.daten().einstellungen.ort.ferien,true);
    assert.ok(!sample.response.abrufbereiche.some(scope=>scope.art==="school-holiday"),
      "Positive partial school facts do not certify a national or complete school year");
    if(country==="RU") {
      assert.doesNotMatch(b.w.document.querySelector("#ort-stand").textContent,/School holiday coverage could not be confirmed/);
      assert.ok(!sample.response.feiertage.some(row=>row.art==="school-holiday"));
    } else {
      assert.doesNotMatch(b.w.document.querySelector("#ort-stand").textContent,/School holiday coverage could not be confirmed/,
        "The country information view has no selected school authority to certify");
      assert.match(b.w.document.querySelector("#ort-stand").textContent,/Additional information: [1-9]\d*/);
      assert.match(b.w.document.querySelector("#ort-quelle").textContent,/Published school periods may not cover the whole selected year/);
      assert.ok(sample.response.feiertage.some(row=>row.art==="school-holiday" && !row.nationwide && row.regions.length),
        "Published school facts retain their specific source geography in the country information view");
      assert.ok(!responseCase(country,"",false).response.feiertage.some(row=>row.art==="school-holiday"),
        "School opt-out still excludes the newly published school facts");
    }
    await visual.assertCalendar(b,"2027-09-01",[old.name],"school");
    settings(b);b.w.document.querySelector("#ort-ferien").click();
    assert.equal(b.t.daten().einstellungen.ort.ferien,false);
    assert.ok(!b.t.feiertageAm("2027-09-01",true).some(row=>row.art==="school-holiday"));
    b.w.document.querySelector("#ort-ferien").click();
    const saved=b.save(),reopened=boot(web,[],{},saved);
    try {await visual.assertCalendar(reopened,"2027-09-01",[old.name],"school");}
    finally {reopened.close();}
  } finally {b.close();}
});

(async () => {
  const results=[];
  try {
    for (const web of ["magnolie-organizer/web","magnolie-organizer-windows/app/web"])
      for (const item of cases) {
        try { await item.fn(web); results.push({web,name:item.name,ok:true}); }
        catch (error) { results.push({web,name:item.name,ok:false,error:error.stack}); console.error(`FAIL ${web}: ${item.name}\n${error.stack}`); }
        finally { await new Promise(resolve=>setImmediate(resolve)); if(global.gc)global.gc(); }
      }
    const report={ok:results.every(r=>r.ok),passed:results.filter(r=>r.ok).length,total:results.length,
      sourceSHA256:Object.fromEntries(["magnolie-organizer/web/anwendung.js","magnolie-organizer-windows/app/web/anwendung.js",
        "contracts/holiday-official-catalog.json"].map(file=>[file,createHash("sha256").update(fs.readFileSync(path.join(root,file))).digest("hex")])),
      nativeSourceBindings:actual.sourceBindings,results};
    if(process.env.MAGNOLIE_HOLIDAY_REPORT)fs.writeFileSync(process.env.MAGNOLIE_HOLIDAY_REPORT,JSON.stringify(report,null,2)+"\n");
    console.log(JSON.stringify({ok:report.ok,passed:report.passed,total:report.total,actualNativeResponses:actual.cases.length}));
    if(!report.ok)process.exitCode=1;
  } finally { fs.rmSync(scratch,{recursive:true,force:true}); }
})().catch(error=>{console.error(error);process.exitCode=1;});
