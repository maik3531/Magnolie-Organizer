"use strict";
// Refs #161: both desktop UIs, actual Python ICS parser in the checkout, its
// byte-bound reviewed output in standalone Windows archives, synthetic native
// messages/save acknowledgements. This is not an installed GUI test.
const assert = require("node:assert/strict");
const fs = require("node:fs"), path = require("node:path"), cp = require("node:child_process"), Module = require("node:module");
const { createHash } = require("node:crypto");
const linuxRoot = path.resolve(__dirname, "..");
const canonicalWindows = path.resolve(linuxRoot, "../magnolie-organizer-windows");
const windowsRoot = fs.existsSync(path.join(canonicalWindows, "tests/desktop-state-regressions.js"))
  ? canonicalWindows : path.resolve(linuxRoot, "../..");
const root = path.dirname(windowsRoot);
const python = process.env.MAGNOLIE_PYTHON || "python3";
const pythonOptions = { cwd: linuxRoot, encoding: "utf8", maxBuffer: 64 * 1024 * 1024,
  env: { ...process.env, TZ: "UTC", PYTHONDONTWRITEBYTECODE: "1" } };
const plain = value => JSON.parse(JSON.stringify(value));
const tick = () => new Promise(resolve => setImmediate(resolve));

const recorded = JSON.parse(fs.readFileSync(path.join(__dirname, "fixtures/openholidays-schulferien-bw-2026.import.json"), "utf8"));
assert.equal(recorded.schemaVersion, 1);
assert.equal(recorded.fixture, "openholidays-schulferien-bw-2026.ics");
assert.equal(recorded.parser, "magnolie-organizer/bin/magnolie-organizer:ics_lesen");
const icsFile = path.join(__dirname, "fixtures", recorded.fixture);
// Git may check out CRLF on Windows; Python's text reader uses universal newlines.
const canonicalIcs = fs.readFileSync(icsFile, "utf8").replace(/\r\n/g, "\n");
assert.equal(createHash("sha256").update(canonicalIcs, "utf8").digest("hex"), recorded.fixtureSHA256,
  "The recorded native import must remain bound to the original ICS bytes with LF line endings");
const nativeBackend = path.join(linuxRoot, "bin/magnolie-organizer");
const liveParser = fs.existsSync(nativeBackend);
const payload = liveParser ? JSON.parse(cp.execFileSync(python, ["-c", `
import importlib.machinery, importlib.util, json, pathlib, sys
backend, fixture, name, source = sys.argv[1:]
sys.path.insert(0, str(pathlib.Path(backend).parent))
loader = importlib.machinery.SourceFileLoader('holiday_source_ui_import', backend)
spec = importlib.util.spec_from_loader(loader.name, loader)
module = importlib.util.module_from_spec(spec)
sys.modules[loader.name] = module
loader.exec_module(module)
module._REGIONAL['timeZone'] = 'UTC'
result = module.ics_lesen(pathlib.Path(fixture).read_text(), quellenname=name, quellen_id=source)
result.update(art='ics', abgebrochen=False)
print(json.dumps(result))
`, nativeBackend, icsFile, recorded.quellenname, recorded.quellen_id], pythonOptions)) : recorded.payload;
if (liveParser) {
  // The ICS has a floating CREATED time. Its host-local timestamp can differ
  // across operating systems; compare all calendar/source fields exactly.
  const stable = value => { const copy = plain(value); copy.termine.forEach(item => { delete item.geaendert; }); return copy; };
  assert.deepEqual(stable(payload), stable(recorded.payload), "The standalone fixture matches the current native parser output");
}
assert.equal(payload.termine.length, 7, "The native parser must read the complete original seven-event fixture");
assert.equal(payload.uebersprungen, 0, "The original ICS fixture must not lose events");

// The existing DOM harness normally reads a generated timezone file. Generate
// its same reviewed bootstrap in memory, without trusting a stale build cache.
const timezoneBootstrap = cp.execFileSync(python, ["-c", `
import importlib.util, sys
spec = importlib.util.spec_from_file_location('holiday_ui_timezones', 'werkzeuge/zeitzonen_erzeugen.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
sys.stdout.buffer.write(module.build_assets(module.read_inputs(module.source_directory()))['normative-timezones.js'])
`], pythonOptions);
const harnessFile = path.join(windowsRoot, "tests/desktop-state-regressions.js");
const harness = new Module(harnessFile, module);
harness.filename = harnessFile;
harness.paths = Module._nodeModulePaths(path.dirname(harnessFile));
harness.holidayTimezoneBootstrap = timezoneBootstrap;
let harnessSource = fs.readFileSync(harnessFile, "utf8").split("async function run(web)")[0];
const timezoneRead = 'w.eval(fs.readFileSync(path.join(web, "normative-timezones.js"), "utf8"));';
assert.equal(harnessSource.split(timezoneRead).length, 2, "The canonical harness timezone entry point changed");
harnessSource = harnessSource.replace(timezoneRead, "w.eval(module.holidayTimezoneBootstrap);");
harness._compile(harnessSource + "\nmodule.exports = { boot };", harnessFile);

const vectorFile = [root, windowsRoot, path.join(windowsRoot, "shared")]
  .map(base => path.join(base, "contracts/fixtures/holiday-reminder-sources-161.json")).find(file => fs.existsSync(file));
assert.ok(vectorFile, "The shared source policy vectors must be included in the checkout or source archive");
const vectors = JSON.parse(fs.readFileSync(vectorFile, "utf8"));
const desktops = [path.join(linuxRoot, "web"), path.join(windowsRoot, "app/web")];
let assertions = 0, scenarios = 0;
function equal(actual, expected, label) { assert.deepEqual(plain(actual), plain(expected), label); assertions++; }
function check(value, label) { assert.ok(value, label); assertions++; }
const sourceRule = () => ({ feld: "icsQuelleId", id: payload.termine[0].icsQuelleId });
const settings = rules => ({ erinnerung: { an: true, wecken: true, schulferienQuellen: rules },
  allgemein: { handbuchHinweisGezeigt: true } });
const privateItem = () => ({ id: "owned-private", uid: "owned-private", datum: payload.termine[3].datum,
  titel: payload.termine[3].titel, kategorien: "School", icsQuelleId: "owned-private-calendar", icsReadOnly: true });
const imports = b => b.messages.filter(message => message.cmd === "import" && message.art === "ics");
function start(b) {
  const before = imports(b).length;
  b.t.starteSchulferienImport();
  equal(imports(b).length, before + 1, "A new explicit school-calendar import can start");
  const request = imports(b).at(-1);
  check(typeof request.schulferienToken === "string" && request.schulferienToken.length > 0, "The request has a local correlation token");
  check(!request.requestId, "The token must not select the MCP path instead of opening the file dialog");
  return request.schulferienToken;
}
const acked = new WeakMap();
function save(b) {
  const seen = acked.get(b) || new Set(); acked.set(b, seen);
  b.t.speichereJetzt();
  for (let count = 0; count < 10; count++) {
    const pending = b.saves().find(message => !seen.has(message.id));
    if (!pending) break;
    seen.add(pending.id);
    b.w.App.gespeichert({ id: pending.id, ok: true });
  }
  check(b.saves().length > 0, "The real save path emitted book bytes");
  return JSON.parse(b.saves().at(-1).text);
}
async function drainImport(b, promise, timerStart) {
  const executed = new Set(); let done = false, failure;
  Promise.resolve(promise).then(() => { done = true; }, error => { done = true; failure = error; });
  for (let turn = 0; turn < 20 && !done; turn++) {
    await tick();
    const timer = b.timers.slice(timerStart).find(item => !item.cancelled && item.delay === 0 && !executed.has(item));
    if (timer) { executed.add(timer); timer.fn(); }
  }
  await tick();
  check(done, "The controlled chunked import completed");
  if (failure) throw failure;
}
async function scenario(web, name, fn, book = {}) {
  const b = await harness.exports.boot(web, plain(book), true, { restoreProbe: true });
  try { await fn(b); scenarios++; }
  catch (error) { error.message = path.relative(root, web) + " / " + name + ": " + error.message; throw error; }
  finally { b.close(); }
}

async function run(web) {
  await scenario(web, "shared source contract and load normalization", async b => {
    for (const test of vectors.sourceCases) {
      equal(b.t.schulferienQuelle(plain(test.item)), test.expectedSource, test.name);
      const item = { ...(test.item && typeof test.item === "object" ? plain(test.item) : {}),
        id: "owned-normalizer", uid: "owned-normalizer", datum: "2030-01-02", titel: "Owned record" };
      const normalized = b.t.normalisiere({ termine: [item] }).termine[0];
      equal(b.t.schulferienQuelle(normalized), test.expectedSource, test.name + " survives the real book normalizer");
    }
    for (const test of vectors.matchCases) {
      const book = { einstellungen: { erinnerung: { schulferienQuellen: plain(test.rules) } } };
      equal(b.t.schulferienQuellenPruefer(book)(plain(test.item)), test.expectedMatch, test.name);
    }
    for (const test of vectors.normalizationCases)
      equal(b.t.saubereSchulferienQuellen(plain(test.rules)), test.expectedRules, test.name);
    for (const value of [false, 0, [], ["owned-source"], {}]) {
      const item = { id: "malformed", uid: "malformed", datum: "2030-01-02", titel: "Keep alarm",
        icsQuelleId: value, syncKalenderUid: "owned-source" };
      const book = { termine: [item], einstellungen: settings([
        { feld: "icsQuelleId", id: String(value) }, { feld: "syncKalenderUid", id: "owned-source" }
      ]) };
      equal(b.t.schulferienQuellenPruefer(book)(item), false, "Raw malformed stronger source keeps its alarm");
      const normalized = b.t.normalisiere(book);
      equal(b.t.schulferienQuellenPruefer(normalized)(normalized.termine[0]), false,
        "Normalization cannot turn a malformed source into a selected string or alias");
    }
  });

  const fieldIcs = { ...plain(payload.termine[3]), id: "field-ics", icsQuelleId: "same-source-id", syncKalenderUid: "" };
  const fieldSync = { ...plain(payload.termine[3]), id: "field-sync", icsQuelleId: "", syncKalenderUid: "same-source-id" };
  const fieldRule = { feld: "icsQuelleId", id: "same-source-id" };
  await scenario(web, "source field is part of load and import identity", async b => {
    const restored = b.t.normalisiere({ termine: [plain(fieldIcs), plain(fieldSync)], einstellungen: settings([fieldRule]) });
    equal(restored.termine.length, 2, "Same UID, title, date and source text in different fields remain two records on load");
    equal(restored.termine.filter(b.t.schulferienQuellenPruefer(restored)).length, 1,
      "Only the selected field+ID pair is muted after normalizing a book");
    const before = plain(b.t.daten().termine[0]);
    await b.w.App.importErgebnis({ art: "ics", termine: [plain(fieldSync)] });
    equal(b.t.daten().termine.length, 2, "Normal import cannot merge equal source text across different identity fields");
    equal(b.t.daten().termine.find(item => item.id === "field-ics"), before, "Import leaves the existing selected record intact");
    equal(b.t.erinnerungsdienstOptionen({ an: true, wecken: true }).termine.map(b.t.schulferienQuelle),
      [{ feld: "syncKalenderUid", id: "same-source-id" }], "The same-text sync calendar keeps its reminder");
  }, { termine: [fieldIcs], einstellungen: settings([fieldRule]) });

  const fallbackA = { ...plain(payload.termine[3]), id: "fallback-a", icsQuelleId: "", syncKalenderUid: "",
    kalenderQuelle: { id: "fallback-A" } };
  const fallbackB = { ...plain(fallbackA), id: "fallback-b", kalenderQuelle: { id: "fallback-B" } };
  const fallbackRule = { feld: "kalenderQuelle.id", id: "fallback-A" };
  await scenario(web, "normal import keeps distinct fallback sources", async b => {
    const restored = b.t.normalisiere({ termine: [plain(fallbackA), plain(fallbackB)], einstellungen: settings([fallbackRule]) });
    equal(restored.termine.length, 2, "Distinct nested source IDs survive load even with the same external event UID");
    const before = plain(b.t.daten().termine[0]);
    await b.w.App.importErgebnis({ art: "ics", termine: [plain(fallbackB)] });
    equal(b.t.daten().termine.length, 2, "Normal import preserves the existing fallback source and adds the other source");
    equal(b.t.daten().termine.find(item => item.id === "fallback-a"), before, "Fallback source B cannot overwrite source A");
    equal(b.t.erinnerungsdienstOptionen({ an: true, wecken: true }).termine.map(b.t.schulferienQuelle),
      [{ feld: "kalenderQuelle.id", id: "fallback-B" }], "Only the explicitly selected fallback source is muted");
  }, { termine: [fallbackA], einstellungen: settings([fallbackRule]) });

  await scenario(web, "first import, reimport, save and restores", async b => {
    const privateBefore = plain(b.t.daten().termine);
    const token = start(b);
    b.t.starteSchulferienImport();
    equal(imports(b).length, 1, "Double click does not create a second active file request");
    await b.w.App.importErgebnis({ ...plain(payload), schulferienToken: token });
    equal(b.t.daten().termine.length, 8, "All seven parser events and the private record remain stored");
    equal(b.t.daten().einstellungen.erinnerung.schulferienQuellen, [sourceRule()], "The explicit import creates one exact source rule");
    equal(b.t.daten().termine.filter(item => item.id === "owned-private"), privateBefore,
      "The same-name private readonly record remains unchanged");
    equal(b.t.erinnerungsdienstOptionen({ an: true, vorlauf: 0, wecken: true }).termine.map(item => item.id),
      ["owned-private"], "The first reminder projection contains only the unselected private record");
    const firstSaved = save(b);
    equal(firstSaved.einstellungen.erinnerung.schulferienQuellen, [sourceRule()], "The source rule is in the first saved generation");
    for (const message of b.saves()) {
      const snapshot = JSON.parse(message.text);
      if (snapshot.termine.some(item => item.icsQuelleId === sourceRule().id))
        equal(snapshot.einstellungen.erinnerung.schulferienQuellen, [sourceRule()], "No saved imported generation precedes its classification");
    }
    const firstRows = plain(b.t.daten().termine);
    await b.w.App.importErgebnis({ ...plain(payload), schulferienToken: token });
    equal(b.t.daten().termine, firstRows, "A consumed token cannot replay a completed import");
    const again = start(b);
    await b.w.App.importErgebnis({ ...plain(payload), schulferienToken: again });
    equal(b.t.daten().termine, firstRows, "A deliberate reimport preserves existing source-bound identities");
    equal(b.t.daten().einstellungen.erinnerung.schulferienQuellen, [sourceRule()], "Reimport does not duplicate source rules");
    const saved = save(b);
    for (const method of ["journalWiederhergestellt", "sicherungWiederhergestellt", "gesamtarchivImportiert"]) {
      b.t.restoreFromNative(method, { ok: true, daten: plain(saved), kennwort: false });
      equal(b.t.daten().einstellungen.erinnerung.schulferienQuellen, [sourceRule()], method + " retains the exact rule");
      equal(b.t.erinnerungsdienstOptionen({ an: true, vorlauf: 0, wecken: true }).termine.map(item => item.id),
        ["owned-private"], method + " retains source-specific silence");
    }
    b.w.App.init({ daten: plain(saved), neu: false, regional: { language: "en", timeZone: "UTC" } });
    equal(b.t.daten().einstellungen.erinnerung.schulferienQuellen, [sourceRule()], "Reopening preserves the source rule");
  }, { termine: [privateItem()], einstellungen: settings([]) });

  await scenario(web, "ordinary import cannot declare school sources", async b => {
    const ordinary = { ...plain(payload), schulferienQuellen: [sourceRule()] };
    ordinary.termine.forEach(item => { item.schoolHoliday = true; item.providerType = "School"; });
    await b.w.App.importErgebnis(ordinary);
    equal(b.t.daten().termine.length, 7, "The ordinary import still works");
    equal(b.t.daten().einstellungen.erinnerung.schulferienQuellen, [], "Payload flags do not create a local source choice");
    equal(b.t.erinnerungsdienstOptionen({ an: true, vorlauf: 0, wecken: true }).termine.length, 7,
      "Unselected imported calendars retain ordinary reminder behavior");
  });

  await scenario(web, "unknown tokens, abort and malformed source", async b => {
    const unchanged = JSON.stringify(b.t.daten());
    for (const token of ["not-requested", 17, true]) {
      await b.w.App.importErgebnis({ ...plain(payload), schulferienToken: token });
      equal(JSON.stringify(b.t.daten()), unchanged, "Unknown or malformed tokens do not mutate a book");
    }
    const token = start(b);
    const cancel = { art: "ics", schulferienToken: token, abgebrochen: true };
    await b.w.App.importErgebnis(cancel); await b.w.App.importErgebnis(cancel);
    await b.w.App.importErgebnis({ ...plain(payload), schulferienToken: token });
    equal(JSON.stringify(b.t.daten()), unchanged, "Abort is idempotent and a late success cannot revive it");
    const invalid = start(b), bad = plain(payload);
    bad.termine[0].icsQuelleId = []; bad.termine[0].syncKalenderUid = "owned-fallback";
    await b.w.App.importErgebnis({ ...bad, schulferienToken: invalid });
    equal(JSON.stringify(b.t.daten()), unchanged, "Malformed raw parser identity is rejected before normalization");
    const replacement = start(b);
    await b.w.App.importErgebnis({ art: "ics", schulferienToken: replacement, abgebrochen: true });
  }, { termine: [privateItem()], einstellungen: settings([]) });

  await scenario(web, "rule capacity and source capacity", async b => {
    const unchanged = JSON.stringify(b.t.daten());
    const token = start(b);
    await b.w.App.importErgebnis({ ...plain(payload), schulferienToken: token });
    equal(JSON.stringify(b.t.daten()), unchanged, "An exhausted source-rule cap rejects the import without leaving active alarms");
    const next = start(b);
    const tooMany = { ...plain(payload), schulferienToken: next, termine: Array.from({ length: 257 }, (_, index) =>
      ({ ...plain(payload.termine[3]), uid: "bounded-" + index, icsQuelleId: "new-source-" + index })) };
    await b.w.App.importErgebnis(tooMany);
    equal(JSON.stringify(b.t.daten()), unchanged, "More than 256 incoming source identities are rejected atomically");
  }, { einstellungen: settings(Array.from({ length: 256 }, (_, index) => ({ feld: "icsQuelleId", id: "existing-" + index }))) });

  await scenario(web, "source checkbox saves without editing readonly records", async b => {
    const beforeRows = plain(b.t.daten().termine);
    const panel = b.w.document.createElement("div"); b.t.baueSchulferienQuellenAuswahl(panel);
    const checkbox = [...panel.querySelectorAll("input[type=checkbox]")].find(input =>
      input.dataset.schulferienQuelle === JSON.stringify(["icsQuelleId", sourceRule().id]));
    check(checkbox && checkbox.checked && !checkbox.disabled, "The selected readonly calendar has an editable local reminder choice");
    checkbox.checked = false; checkbox.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    equal(b.t.daten().einstellungen.erinnerung.schulferienQuellen, [], "Unchecking restores ordinary reminders");
    equal(save(b).einstellungen.erinnerung.schulferienQuellen, [], "The unselected choice is persisted");
    checkbox.checked = true; checkbox.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    equal(save(b).einstellungen.erinnerung.schulferienQuellen, [sourceRule()], "Checking persists the exact source identity");
    equal(b.t.daten().termine, beforeRows, "Changing reminder policy does not mutate readonly imported records");
    b.w.OrganizerTest.restoreFromNative("journalWiederhergestellt", { ok: true, daten: { termine: [], einstellungen: settings([]) } });
    checkbox.checked = false; checkbox.dispatchEvent(new b.w.Event("change", { bubbles: true }));
    equal(b.t.daten().einstellungen.erinnerung.schulferienQuellen, [], "An old checkbox cannot change a different restored book");
  }, { termine: payload.termine.map(item => ({ ...plain(item), icsReadOnly: true })), einstellungen: settings([sourceRule()]) });

  await scenario(web, "a later import failure cannot publish partial rows or rules", async b => {
    const unchanged = JSON.stringify(b.t.daten());
    const token = start(b);
    const failing = { ...plain(payload), schulferienToken: token,
      // The real importer processes appointments before tasks. This deliberate
      // malformed JSON task fails string conversion after valid ICS rows merge.
      aufgaben: [{ uid: "broken-task", titel: { toString: "not-a-function" } }] };
    try { await b.w.App.importErgebnis(failing); }
    catch (error) { check(error instanceof Error || typeof error?.message === "string", "A bounded downstream failure surfaced"); }
    equal(JSON.stringify(b.t.daten()), unchanged, "A failure after appointment merging leaves the entire live book unchanged");
    const saved = save(b);
    equal(saved.termine.map(item => item.id), ["owned-private"], "No partially imported holiday rows reach saved bytes");
    equal(saved.einstellungen.erinnerung.schulferienQuellen, [], "No partial source classification reaches saved bytes");
    await b.w.App.importErgebnis({ ...plain(payload), schulferienToken: token });
    equal(JSON.stringify(b.t.daten()), unchanged, "A failed consumed token cannot be replayed as a new import");
    const next = start(b);
    await b.w.App.importErgebnis({ art: "ics", schulferienToken: next, abgebrochen: true });
  }, { termine: [privateItem()], einstellungen: settings([]) });

  await scenario(web, "bulk restore clears pending source import", async b => {
    const token = start(b), marker = b.timers.length;
    const many = Array.from({ length: 1001 }, (_, index) => ({ ...plain(payload.termine[3]), uid: "bulk-" + index }));
    const promise = b.w.App.importErgebnis({ ...plain(payload), termine: many, schulferienToken: token });
    b.w.OrganizerTest.restoreFromNative("journalWiederhergestellt", { ok: true, daten: { termine: [privateItem()], einstellungen: settings([]) } });
    const restored = JSON.stringify(b.t.daten());
    await drainImport(b, promise, marker);
    equal(JSON.stringify(b.t.daten()), restored, "A suspended old import cannot append to the restored book");
    await b.w.App.importErgebnis({ ...plain(payload), schulferienToken: token });
    equal(JSON.stringify(b.t.daten()), restored, "A late callback from the previous book remains rejected");
    const next = start(b);
    await b.w.App.importErgebnis({ art: "ics", schulferienToken: next, abgebrochen: true });
  });

  await scenario(web, "identity drift across normalization yields", async b => {
    const unchanged = JSON.stringify(b.t.daten());
    const token = start(b), marker = b.timers.length;
    const many = Array.from({ length: 1001 }, (_, index) => ({ ...plain(payload.termine[3]), uid: "drift-" + index }));
    const promise = b.w.App.importErgebnis({ ...plain(payload), termine: many, schulferienToken: token });
    many[1000].icsQuelleId = "different-source-after-yield";
    await drainImport(b, promise, marker);
    equal(JSON.stringify(b.t.daten()), unchanged, "Changing source identities during normalization does not mutate the book");
    const next = start(b);
    await b.w.App.importErgebnis({ art: "ics", schulferienToken: next, abgebrochen: true });
  }, { termine: [privateItem()], einstellungen: settings([]) });
}

(async () => {
  for (const web of desktops) await run(web);
  console.log(JSON.stringify({ issue: 161, desktopFrontends: desktops.length, scenarios, assertions,
    sharedVectors: vectors.sourceCases.length + vectors.matchCases.length + vectors.normalizationCases.length,
    parser: liveParser ? "actual Python ics_lesen" : "reviewed native parser output bound to original ICS bytes", fixtureEvents: payload.termine.length,
    nativeMessageAndSaveAcknowledgements: "synthetic", installedUiAndNativeDelivery: false }));
})().catch(error => { console.error(error); process.exitCode = 1; });
