"use strict";

// Refs #954: actual application save queue and fresh App.init, with a temporary
// JSON file standing in for the native book writer. Canvas is a model-only double.
const assert = require("node:assert/strict");
const fs = require("node:fs"), os = require("node:os"), path = require("node:path");
const Module = require("node:module");
const plain = value => JSON.parse(JSON.stringify(value));
const tick = () => new Promise(resolve => setImmediate(resolve));

function replaceOnce(source, before, after) {
  assert.equal(source.split(before).length, 2, "drawing test harness anchor must be unique");
  return source.replace(before, after);
}

const harnessFile = path.join(__dirname, "desktop-state-regressions.js");
const harness = new Module(harnessFile, module);
harness.filename = harnessFile;
harness.paths = Module._nodeModulePaths(__dirname);
const harnessSource = fs.readFileSync(harnessFile, "utf8");
assert.equal(harnessSource.split("async function run(web)").length, 2);
const loadApp = 'w.eval(fs.readFileSync(path.join(web, "anwendung.js"), "utf8"));';
const hook = "speichereJetzt: speichereJetzt,";
const instrumentedLoad = `{
  const source = fs.readFileSync(path.join(web, "anwendung.js"), "utf8");
  assert.equal(source.split(${JSON.stringify(hook)}).length, 2);
  w.eval(source.replace(${JSON.stringify(hook)},
    "drawingController: id => aktiveZeichenblaetter.get(id)?.editor, drawingAfterSave: nachDauerhaftemSpeichern, " + ${JSON.stringify(hook)}));
}`;
harness._compile(replaceOnce(harnessSource.split("async function run(web)")[0], loadApp, instrumentedLoad) +
  "\nmodule.exports = {boot, roots};", harnessFile);

function installCanvas(w) {
  w.HTMLCanvasElement.prototype.getContext = function () {
    return this.drawingContext ||= {
      save() {}, restore() {}, clearRect() {}, drawImage() {}, setTransform() {},
      translate() {}, rotate() {}, beginPath() {}, closePath() {}, arc() {}, fill() {},
      moveTo() {}, lineTo() {}, stroke() {}, bezierCurveTo() {},
      createLinearGradient() { return { addColorStop() {} }; }
    };
  };
  w.HTMLCanvasElement.prototype.getBoundingClientRect = () =>
    ({ left: 0, top: 0, width: 640, height: 480 });
  w.HTMLCanvasElement.prototype.toDataURL = () => "data:image/png;base64,iVBORw0KGgo=";
}

const primaryId = "owned-drawing-954", otherId = "owned-other-drawing-954";
const emptySheet = () => ({ version: 4, width: 640, height: 480, autoSize: false, strokes: [] });
const fixture = () => ({
  einstellungen: { allgemein: { customTab: { enabled: true } } },
  notizen: [{ id: "owned-note-954", titel: "Unrelated note", text: "Keep äöü / ć / 東京", html: "Keep äöü / ć / 東京" }],
  customOrganizer: { modules: [
    { id: primaryId, type: "drawing", title: "Owned drawing #954", page: "right", order: 0,
      items: [], modified_ms: 1700000000000, drawing: emptySheet() },
    { id: otherId, type: "drawing", title: "Unrelated drawing", page: "left", order: 1,
      items: [], modified_ms: 1700000000000, drawing: { ...emptySheet(), strokes: [
        { tool: "pen", color: "#34895c", width: 3, points: [[.2, .3, .7], [.4, .6, .9]] }
      ] } }
  ] }
});

function drawing(book) {
  const found = book.customOrganizer.modules.find(value => value.id === primaryId);
  assert.ok(found, "saved book must contain the original drawing module ID");
  return found.drawing;
}

function draw(b, x = .125) {
  assert.equal(b.editor.begin(x, .25, .375), true);
  b.editor.move(x + .125, .625, .875);
  b.editor.finish();
}

function completion(b) {
  const result = { success: 0, errors: 0 };
  b.t.drawingAfterSave(() => result.success++, () => result.errors++);
  return result;
}

async function context(web) {
  const directory = fs.mkdtempSync(path.join(os.tmpdir(), "magnolie-drawing-954-"));
  const filename = path.join(directory, "organizer.json"), apps = [];
  let sentinels;

  function checkBook(book, expected, label) {
    assert.deepEqual(plain(drawing(book)), expected, label + ": complete drawing model");
    assert.equal(book.customOrganizer.modules.length, 2, label + ": sheet count");
    assert.deepEqual(plain(book.customOrganizer.modules.find(value => value.id === otherId)),
      sentinels.other, label + ": unrelated drawing");
    assert.deepEqual(plain(book.notizen), sentinels.notes, label + ": unrelated notes");
  }

  async function boot(data) {
    // Install the Canvas double before initialization can render a loaded sheet.
    const b = await harness.exports.boot(web, {}, false);
    apps.push(b);
    installCanvas(b.w);
    // Keep modification timestamps stable so returning to an accepted model can
    // exercise a byte-identical save baseline, including after a lost ACK.
    b.w.Date.now = () => 1796774400000;
    b.w.App.init({ daten: data, neu: false, regional: { language: "en", timeZone: "UTC" } });
    await tick();
    await b.t.wechsel("custom");
    b.editor = b.t.drawingController(primaryId);
    assert.ok(b.editor, "fresh application must attach its real drawing controller");
    b.sheet = () => plain(drawing(b.t.daten()));
    return b;
  }

  function request(b, expected, automatic = false) {
    const count = b.saves().length;
    const history = [b.editor.canUndo(), b.editor.canRedo()];
    if (automatic) {
      const timer = b.timers.findLast(value => !value.cancelled && value.delay === 400);
      assert.ok(timer, "drawing notification must schedule the ordinary automatic save");
      timer.fn();
    } else b.t.speichereJetzt();
    assert.equal(b.saves().length, count + 1, "exactly one new save must reach the bridge");
    const message = b.saves().at(-1);
    assert.ok(Number.isSafeInteger(message.id));
    assert.equal(typeof message.text, "string");
    checkBook(JSON.parse(message.text), expected, "outgoing save");
    assert.deepEqual([b.editor.canUndo(), b.editor.canRedo()], history, "serialization must preserve live history");
    return message;
  }

  function write(message) {
    // This is the test's native-boundary double, not a native/encrypted writer test.
    fs.writeFileSync(filename, message.text, "utf8");
    assert.equal(fs.readFileSync(filename, "utf8"), message.text, "stored UTF-8 bytes must match the bridge payload");
  }

  function accept(b, message) {
    write(message);
    const before = b.sheet(), history = [b.editor.canUndo(), b.editor.canRedo()];
    b.w.App.gespeichert({ id: message.id, ok: true });
    assert.deepEqual(b.sheet(), before, "matching ACK must not mutate the drawing");
    assert.deepEqual([b.editor.canUndo(), b.editor.canRedo()], history, "matching ACK must preserve live history");
  }

  function save(b, expected, automatic = false) {
    const message = request(b, expected, automatic);
    accept(b, message);
    return message;
  }

  async function reopen(expected) {
    const stored = JSON.parse(fs.readFileSync(filename, "utf8"));
    checkBook(stored, expected, "file before reopen");
    const b = await boot(stored);
    checkBook(b.t.daten(), expected, "fresh App.init");
    assert.equal(b.editor.canRedo(), false, "unsaved Redo history is not part of the book format");
    assert.equal(b.editor.canUndo(), expected.strokes.length > 0, "loaded strokes retain the product's initial Undo history");
    return b;
  }

  function close() {
    for (const app of apps) app.close();
    fs.rmSync(directory, { recursive: true, force: true });
  }

  try {
    const b = await boot(fixture());
    sentinels = { other: plain(b.t.daten().customOrganizer.modules.find(value => value.id === otherId)),
      notes: plain(b.t.daten().notizen) };
    save(b, emptySheet());
    return { b, filename, checkBook, request, write, accept, save, reopen, close };
  } catch (error) { close(); throw error; }
}

const cases = [
  ["rotation then two Undo actions save an empty sheet automatically", async c => {
    const { b } = c;
    draw(b); const original = b.sheet(); assert.equal(b.editor.rotateSheet(90), true);
    c.save(b, b.sheet());
    b.editor.undo(); c.save(b, original, true);
    b.editor.undo();
    assert.equal(b.editor.canRedo(), true);
    c.save(b, emptySheet(), true);
    assert.equal(b.editor.canRedo(), true);
    await c.reopen(emptySheet());
  }],
  ["Redo still works after saving the Undo state and never duplicates a stroke", async c => {
    const { b } = c;
    draw(b); const original = b.sheet();
    assert.equal(b.editor.rotateSheet(90), true); const rotated = b.sheet();
    b.editor.undo(); b.editor.undo(); c.save(b, emptySheet());
    b.editor.redo(); c.save(b, original, true); await c.reopen(original);
    b.editor.redo(); c.save(b, rotated, true); await c.reopen(rotated);
  }],
  ["identical strokes remain distinct through saved Undo and Redo", async c => {
    const { b } = c;
    draw(b); const single = b.sheet(); draw(b); const pair = b.sheet();
    assert.deepEqual(pair.strokes[0], pair.strokes[1], "fixture must contain identical strokes");
    assert.equal(b.editor.rotateSheet(90), true); b.editor.undo(); b.editor.undo();
    c.save(b, single); await c.reopen(single);
    b.editor.redo(); c.save(b, pair); await c.reopen(pair);
  }],
  ["quill metadata, pressure, color and geometry survive saved history", async c => {
    const { b } = c;
    draw(b); const pen = b.sheet();
    b.editor.setTool("quill"); b.editor.setColor("#ba3625");
    b.editor.setWidth(7.5); b.editor.setNibAngle(17); draw(b, .5);
    const both = b.sheet();
    assert.equal(both.strokes[1].nibAngle, 17);
    assert.equal(b.editor.rotateSheet(90), true);
    b.editor.undo(); b.editor.undo(); c.save(b, pen); await c.reopen(pen);
    b.editor.redo(); c.save(b, both); await c.reopen(both);
  }],
  ["sheet replacement and Clear restore the exact saved sheet", async c => {
    const { b } = c;
    draw(b); const original = b.sheet();
    assert.equal(b.editor.rotateSheet(90), true); const rotated = b.sheet();
    assert.equal(b.editor.replaceSheet({ ...emptySheet(), width: 900, height: 700 }), true);
    draw(b, .5); b.editor.clear(); b.editor.undo(); b.editor.undo(); b.editor.undo();
    c.save(b, rotated); await c.reopen(rotated);
    b.editor.undo(); c.save(b, original);
    b.editor.undo(); c.save(b, emptySheet()); await c.reopen(emptySheet());
  }],
  ["reopened strokes can be rotated, undone, saved and reopened again", async c => {
    draw(c.b); const single = c.b.sheet(); draw(c.b, .5); const pair = c.b.sheet();
    c.save(c.b, pair);
    const loaded = await c.reopen(pair);
    assert.equal(loaded.editor.rotateSheet(90), true); loaded.editor.undo(); loaded.editor.undo();
    c.save(loaded, single); const reloaded = await c.reopen(single);
    reloaded.editor.undo(); c.save(reloaded, emptySheet()); await c.reopen(emptySheet());
    reloaded.editor.redo(); c.save(reloaded, single); await c.reopen(single);
  }],
  ["a new stroke after Undo discards the old Redo branch on disk", async c => {
    const { b } = c;
    draw(b); assert.equal(b.editor.rotateSheet(90), true); b.editor.undo(); b.editor.undo();
    draw(b, .625); const branch = b.sheet();
    assert.equal(branch.strokes.length, 1);
    assert.equal(branch.strokes[0].points[0][0], .625);
    assert.equal(b.editor.canRedo(), false);
    b.editor.redo(); c.save(b, branch); await c.reopen(branch);
  }],
  ["an in-flight save queues the latest Undo or Redo state and ignores stale ACKs", async c => {
    const { b } = c;
    draw(b); const original = b.sheet(); assert.equal(b.editor.rotateSheet(90), true);
    const first = c.request(b, b.sheet()), firstText = first.text, count = b.saves().length;
    b.editor.undo(); b.editor.undo(); b.t.speichereJetzt();
    b.editor.redo(); b.t.speichereJetzt();
    const finished = completion(b);
    assert.equal(b.saves().length, count, "newest state must wait for the in-flight save");
    b.w.App.gespeichert({ id: first.id + 100, ok: true });
    b.w.App.gespeichert({ ok: true });
    assert.equal(b.saves().length, count, "foreign and missing ACK IDs cannot release the queue");
    assert.deepEqual(finished, { success: 0, errors: 0 });
    assert.equal(first.text, firstText, "queued edits must not mutate an older payload");
    c.accept(b, first);
    assert.equal(b.saves().length, count + 1);
    assert.deepEqual(finished, { success: 0, errors: 0 }, "older matching ACK must wait for the newer snapshot");
    const latest = b.saves().at(-1);
    assert.notEqual(latest.id, first.id);
    c.checkBook(JSON.parse(latest.text), original, "queued latest snapshot");
    b.w.App.gespeichert({ id: first.id, ok: false });
    assert.equal(b.saves().length, count + 1, "late error for an old save is ignored");
    assert.deepEqual(finished, { success: 0, errors: 0 });
    c.accept(b, latest);
    assert.deepEqual(finished, { success: 1, errors: 0 }, "only the latest matching ACK completes the operation");
    await c.reopen(original);
  }],
  ["a rejected older save retries the current Undo state without changing the saved file", async c => {
    const { b } = c, before = fs.readFileSync(c.filename, "utf8");
    draw(b); assert.equal(b.editor.rotateSheet(90), true);
    const failed = c.request(b, b.sheet());
    b.editor.undo(); b.editor.undo(); b.t.speichereJetzt();
    b.w.App.gespeichert({ id: failed.id, ok: false, fehler: "Synthetic writer rejection" });
    assert.equal(fs.readFileSync(c.filename, "utf8"), before, "rejected writes cannot replace the accepted file");
    assert.equal(b.editor.canRedo(), true);
    const retry = c.request(b, emptySheet());
    const finished = completion(b);
    assert.notEqual(retry.id, failed.id);
    b.w.App.gespeichert({ id: failed.id, ok: true });
    assert.equal(b.editor.canRedo(), true, "late success cannot clear current history");
    assert.deepEqual(finished, { success: 0, errors: 0 }, "late success cannot complete the retry");
    c.accept(b, retry);
    assert.deepEqual(finished, { success: 1, errors: 0 });
    await c.reopen(emptySheet());
  }],
  ["a lost ACK after a write still allows the reverted sheet to be saved", async c => {
    const { b } = c;
    draw(b); const original = b.sheet(), accepted = c.save(b, original);
    assert.equal(b.editor.rotateSheet(90), true);
    const lost = c.request(b, b.sheet()); c.write(lost);
    const timeout = b.timers.findLast(value => !value.cancelled && value.delay === 30000);
    assert.ok(timeout, "save ACK deadline must be armed"); timeout.fn();
    b.editor.undo();
    const retry = c.request(b, original);
    assert.equal(retry.text, accepted.text, "retry must rewrite the complete previously acknowledged baseline");
    const finished = completion(b);
    b.w.App.gespeichert({ id: lost.id, ok: true });
    assert.deepEqual(finished, { success: 0, errors: 0 }, "lost ACK arriving late cannot complete the retry");
    assert.equal(fs.readFileSync(c.filename, "utf8"), lost.text, "late ACK alone cannot write the retried state");
    c.accept(b, retry);
    assert.deepEqual(finished, { success: 1, errors: 0 });
    await c.reopen(original);
  }]
];

async function run() {
  const results = [];
  for (const web of harness.exports.roots) {
    for (const [name, test] of cases) {
      let c;
      try {
        c = await context(web); await test(c);
        results.push({ web, name, pass: true });
        if (process.env.MAGNOLIE_TEST_TRACE) console.log("PASS", web, name);
      } catch (error) {
        results.push({ web, name, pass: false, error: error.stack || String(error) });
        console.error("FAIL", web, name, error);
      } finally { c?.close(); }
    }
  }
  assert.ok(results.length > 0, "at least one application source must be tested");
  console.log(`${results.filter(value => value.pass).length}/${results.length} drawing save/reopen cases passed ` +
    "(application JS, temporary JSON writer, mock Canvas)");
  if (process.env.MAGNOLIE_DRAWING_SAVE_REPORT)
    fs.writeFileSync(process.env.MAGNOLIE_DRAWING_SAVE_REPORT, JSON.stringify(results, null, 2) + "\n");
  assert.ok(results.every(value => value.pass), "drawing save/reopen regression failed");
}

// The inherited browser timers are controlled by the test. Keep a real Node
// timer alive so an unresolved application Promise cannot look like exit 0.
const watchdog = setTimeout(() => {
  console.error("Drawing save/reopen regression exceeded 120 seconds");
  process.exit(1);
}, 120000);
run().catch(error => { console.error(error); process.exitCode = 1; })
  .finally(() => clearTimeout(watchdog));
