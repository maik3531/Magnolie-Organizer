'use strict';
// Host validation of the test-APK scenario against the real shared contact UI.
// The storage/ACK bridge below is explicitly synthetic. No Android execution,
// image decoder, Keystore or native recovery checkpoint is claimed by this file.
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const zlib = require('node:zlib');
const {webcrypto} = require('node:crypto');
const {JSDOM, VirtualConsole} = require('jsdom');
const root = path.resolve(__dirname, '..');
const repo = path.dirname(root);
const shared = path.join(repo, 'magnolie-organizer/web');
const assets = path.join(root, 'app/src/androidTest/assets');
const scenarioSource = fs.readFileSync(path.join(assets, 'contact-photo-choice.js'), 'utf8');
const expectUnpatchedProjection = process.argv.includes('--expect-unpatched-projection');
assert.ok(process.argv.slice(2).every(arg => arg === '--expect-unpatched-projection'), 'Unknown test argument');
const timezones = path.join(repo, 'port-adapters/timezones');
const timezoneSource = require(path.join(timezones, 'projection-assets.cjs'))(
  name => fs.readFileSync(path.join(timezones, name)))['normative-timezones.js'].toString();
const plain = value => JSON.parse(JSON.stringify(value));
const tick = () => new Promise(resolve => setTimeout(resolve, 10));
let checks = 0;
function check(test, name) { assert.ok(test, name); checks++; process.stdout.write('PASS ' + name + '\n'); }
async function until(test, name) {
  const end = Date.now() + 5000;
  while (Date.now() < end) { if (test()) return; await tick(); }
  throw Error('Timed out: ' + name);
}
function normalizedPhotoScope(book, contactId) {
  const result = plain(book);
  const target = result.kontakte.find(row => row.id === contactId);
  assert.ok(target);
  for (const key of ['foto', 'fotoAlternativen', 'fotoQuellen', 'fotoQuelle', 'fotoManuell', 'geaendert', 'kontaktZeit'])
    delete target[key];
  return result;
}
function photoVariants(contact) {
  return [{foto: contact.foto, quellen: contact.fotoQuellen}, ...contact.fotoAlternativen]
    .map(plain).sort((a, b) => a.foto.localeCompare(b.foto));
}
function crc32(bytes) {
  let crc = 0xffffffff;
  for (const byte of bytes) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit++) crc = (crc >>> 1) ^ ((crc & 1) ? 0xedb88320 : 0);
  }
  return (crc ^ 0xffffffff) >>> 0;
}
function pngPixels(dataUri) {
  const bytes = Buffer.from(dataUri.split(',')[1], 'base64');
  assert.deepEqual(bytes.subarray(0, 8), Buffer.from([137,80,78,71,13,10,26,10]));
  let at = 8, header = null, ended = false;
  const compressed = [];
  while (at < bytes.length) {
    const length = bytes.readUInt32BE(at);
    assert.ok(at + length + 12 <= bytes.length, 'PNG chunk is truncated');
    const kind = bytes.subarray(at + 4, at + 8).toString('ascii');
    const value = bytes.subarray(at + 8, at + 8 + length);
    assert.equal(crc32(bytes.subarray(at + 4, at + 8 + length)), bytes.readUInt32BE(at + 8 + length), 'PNG CRC');
    if (kind === 'IHDR') header = value;
    if (kind === 'IDAT') compressed.push(value);
    if (kind === 'IEND') { assert.equal(length, 0); ended = true; }
    at += length + 12;
  }
  assert.ok(ended && header && compressed.length);
  assert.equal(header.readUInt32BE(0), 12); assert.equal(header.readUInt32BE(4), 12);
  assert.deepEqual([...header.subarray(8)], [8,2,0,0,0]);
  const raw = zlib.inflateSync(Buffer.concat(compressed));
  assert.equal(raw.length, 12 * (1 + 12 * 3));
  for (let row = 0; row < 12; row++) assert.equal(raw[row * 37], 0);
  return raw;
}

async function openShared(initialBook = null) {
  const errors = [], messages = [], virtualConsole = new VirtualConsole();
  virtualConsole.on('jsdomError', error => errors.push(error));
  const dom = new JSDOM(fs.readFileSync(path.join(shared, 'index.html'), 'utf8'), {
    url: 'https://app.magnolie.invalid/', runScripts: 'outside-only', pretendToBeVisual: true, virtualConsole
  });
  const w = dom.window;
  let disk = initialBook === null ? null : plain(initialBook);
  let snapshotOk = true;
  Object.defineProperty(w, 'crypto', {value: webcrypto});
  w.TextEncoder = TextEncoder; w.TextDecoder = TextDecoder;
  w.Element.prototype.getAnimations = () => [];
  w.Element.prototype.scrollIntoView = () => {};
  w.__MAGNOLIE_BRUECKE__ = 'bridge';
  w.TabletNative = {postMessage(text) {
    const message = JSON.parse(text); messages.push(message);
    if (message.cmd === 'speichern') {
      disk = JSON.parse(message.text);
      queueMicrotask(() => { if (w.document) w.App.gespeichert({id: message.id, ok: true}); });
    }
    if (message.cmd === 'mutations_snapshot') {
      const ok = snapshotOk;
      queueMicrotask(() => { if (w.document) w.App.mutationsSnapshot({token: message.token, ok}); });
    }
    return 'synthetic-host-bridge';
  }};
  w.webkit = {messageHandlers: {bridge: {postMessage(text) { return w.TabletNative.postMessage(text); }}}};
  for (const name of ['i18n.js', 'mcp-protocol.js', 'contact-group-aliases.js'])
    w.eval(fs.readFileSync(path.join(shared, name), 'utf8'));
  w.MagnolieI18n.setLocale('en');
  w.eval(timezoneSource);
  w.eval(fs.readFileSync(path.join(shared, 'anwendung.js'), 'utf8'));
  w.document.dispatchEvent(new w.Event('DOMContentLoaded'));
  w.App.init({daten: disk, neu: disk === null});
  await tick();
  w.eval(fs.readFileSync(path.join(assets, 'scenarios.js'), 'utf8'));
  w.eval(scenarioSource);
  async function save() {
    await new Promise((resolve, reject) => w.OrganizerTest.nachDauerhaftemSpeichern(resolve, reject));
    assert.ok(disk);
  }
  return {dom, w, messages, errors, save,
    disk: () => plain(disk), rejectSnapshot: () => { snapshotOk = false; }, acceptSnapshot: () => { snapshotOk = true; }};
}

async function verifyObserver() {
  const host = await openShared();
  const w = host.w, api = w.NativeContactPhotoChoice;
  try {
    const common = w.webkit.messageHandlers.bridge, native = w.TabletNative;
    const commonOriginal = common.postMessage, nativeOriginal = native.postMessage;
    api.startObservation();
    const result = common.postMessage('{"cmd":"observer-control"}');
    assert.equal(result, 'synthetic-host-bridge');
    assert.deepEqual(plain(api.commands()), ['observer-control']);
    assert.deepEqual(plain(api.nativeCommands()), ['observer-control']);
    check(host.messages.at(-1).cmd === 'observer-control', 'both observers forward the unchanged payload and return value');
    const originalFailure = new Error('original bridge failure');
    api.stopObservation();
    common.postMessage = function (...args) {
      assert.equal(this, common); assert.deepEqual(args, ['{"cmd":"throws"}', 7]); throw originalFailure;
    };
    const throwing = common.postMessage;
    api.startObservation();
    assert.throws(() => common.postMessage('{"cmd":"throws"}', 7), error => error === originalFailure);
    assert.deepEqual(plain(api.commands()), ['throws']);
    assert.deepEqual(plain(api.nativeCommands()), []);
    api.stopObservation();
    check(common.postMessage === throwing && native.postMessage === nativeOriginal, 'observer preserves receiver, extra arguments, thrown error and original methods');
    common.postMessage = commonOriginal;
    api.startObservation();
    w.eval(scenarioSource);
    check(common.postMessage === commonOriginal && native.postMessage === nativeOriginal, 'reloading the scenario restores existing observation without nested wrappers');
    assert.equal(host.errors.length, 0, host.errors.map(String).join('\n'));
  } finally { host.dom.window.close(); }
}

function verifyVisibility(w, api, fixture) {
  // JSDOM has no layout or image decoder. Supply geometry only for these
  // visibility-oracle counterexamples, then restore it before the UI tests.
  const targets = [
    {name: 'card', image: api.photoButton().querySelector('img'),
      shown: () => api.inspect().cardVisible},
    {name: 'gallery', image: api.option(fixture.selectedFoto).querySelector('img'),
      shown: () => api.inspect().gallery.find(row => row.foto === fixture.selectedFoto).visible}
  ];
  let geometryCases = 0, hiddenCases = 0, scrollCases = 0;
  for (const {name, image, shown} of targets) {
    const originalGeometry = Object.getOwnPropertyDescriptor(image, 'getClientRects');
    let rects = [{width: 12, height: 12, left: 0, top: 0, right: 12, bottom: 12}];
    Object.defineProperty(image, 'getClientRects', {configurable: true, value: () => rects});
    try {
      assert.equal(shown(), true, name + ': positive visible geometry'); geometryCases++;
      for (const invalid of [[], [{width: 0, height: 12}], [{width: 12, height: 0}], [{width: 0, height: 0}]]) {
        rects = invalid;
        assert.equal(shown(), false, name + ': empty or zero-area geometry'); geometryCases++;
      }
      rects = [{width: 12, height: 12, left: 0, top: 0, right: 12, bottom: 12}];
      const ancestors = [...new Set([image, image.parentElement, image.parentElement.parentElement, w.document.body])];
      for (const element of ancestors) {
        for (const [property, value] of [['display', 'none'], ['visibility', 'hidden'], ['visibility', 'collapse'], ['opacity', '0']]) {
          const elementStyle = element.getAttribute('style'), imageStyle = image.getAttribute('style');
          try {
            // An ancestor with hidden visibility must still be rejected when
            // the descendant explicitly restores its own computed visibility.
            if (element !== image && property === 'visibility') image.style.visibility = 'visible';
            element.style.setProperty(property, value, 'important');
            assert.equal(shown(), false, name + ': ' + element.tagName + ' ' + property + ':' + value);
            hiddenCases++;
          } finally {
            if (elementStyle === null) element.removeAttribute('style'); else element.setAttribute('style', elementStyle);
            if (imageStyle === null) image.removeAttribute('style'); else image.setAttribute('style', imageStyle);
          }
          assert.equal(shown(), true, name + ': CSS visibility restored');
        }
        const hidden = element.getAttribute('hidden');
        try {
          element.setAttribute('hidden', '');
          assert.equal(shown(), false, name + ': hidden attribute on ' + element.tagName); hiddenCases++;
        } finally {
          if (hidden === null) element.removeAttribute('hidden'); else element.setAttribute('hidden', hidden);
        }
        assert.equal(shown(), true, name + ': hidden attribute restored');
      }
      rects = [{width: 12, height: 12, left: w.innerWidth + 200, top: w.innerHeight + 200,
        right: w.innerWidth + 212, bottom: w.innerHeight + 212}];
      assert.equal(shown(), true, name + ': scrollable offscreen image remains eligible'); scrollCases++;
    } finally {
      if (originalGeometry) Object.defineProperty(image, 'getClientRects', originalGeometry);
      else delete image.getClientRects;
    }
    assert.equal(shown(), false, name + ': synthetic host geometry was removed');
  }
  check(geometryCases === 10, 'card and gallery visibility reject empty or zero-area rectangles in 10 host geometry cases');
  check(hiddenCases === 40, 'card and gallery reject opacity, hidden visibility, display and hidden attributes in 40 image/ancestor counterexamples');
  check(scrollCases === 2, 'visibility allows scrollable offscreen images without claiming host layout or native decoding');
}

async function verifyScenario() {
  let host = await openShared();
  let {w} = host;
  let api = w.NativeContactPhotoChoice;
  const token = 'a'.repeat(32);
  try {
    const fixture = plain(await api.seed(token));
    await host.save();
    // Match the native stage's ordinary initialization reload before its first
    // baseline. Fresh editor records gain optional defaults on this first load;
    // no normalization is allowed to hide changes after the photo operation.
    const seeded = host.disk();
    assert.equal(host.errors.length, 0, host.errors.map(String).join('\n'));
    host.dom.window.close();
    host = await openShared(seeded); w = host.w; api = w.NativeContactPhotoChoice;
    api.load(fixture); await api.showContact(); await host.save();
    const baseline = host.disk();
    const first = baseline.kontakte.find(row => row.id === fixture.contactId);
    assert.equal(baseline.kontakte.length, 2);
    assert.ok(baseline.notizen.some(row => row.id === fixture.sentinelNoteId));
    assert.equal(first.fotoManuell, false); assert.equal(first.geaendert, 1700000000000);
    assert.equal(first.fotoQuelle.uid, 'synthetic-photo-original');
    check(first.foto === fixture.originalFoto && first.fotoAlternativen.length === 2, 'actual contact and note editors seed the original plus two photo alternatives and unrelated sentinels');
    const decoded = [fixture.originalFoto, fixture.selectedFoto, fixture.otherFoto].map(pngPixels);
    assert.equal(new Set(decoded.map(bytes => bytes.toString('hex'))).size, 3);
    check(true, 'all three fixture PNGs have valid CRCs, 12x12 RGB pixels and distinct images');
    const unchanged = JSON.stringify(api.snapshot());
    const alteredReceipt = plain(fixture); alteredReceipt.variants[0].quellen.push('external mutation');
    assert.throws(() => api.load(alteredReceipt), /variants changed/);
    for (const invalid of ['', 'B'.repeat(32), 'a'.repeat(31), null])
      assert.throws(() => api.load({...fixture, runToken: invalid}), /fixture binding/);
    assert.throws(() => api.load({...fixture, contactId: fixture.sentinelContactId}), /identities overlap/);
    api.load(fixture); api.inspect();
    assert.equal(JSON.stringify(api.snapshot()), unchanged);
    await assert.rejects(api.seed(token), /seeded twice/);
    check(true, 'receipt loading validates identity and image binding without reseeding or repairing book data');
    api.photoButton().click();
    assert.equal(api.inspect().gallery.length, 3);
    assert.equal(api.inspect().gallery.filter(row => row.pressed).length, 1);
    assert.equal(api.inspect().gallery.find(row => row.pressed).foto, fixture.originalFoto);
    assert.ok(api.option(fixture.selectedFoto)); assert.ok(api.cancelButton());
    check(api.inspect().controlsEnabled, 'actual direct photo dialog exposes exactly the three seeded choices');
    verifyVisibility(w, api, fixture);
    api.startObservation();
    api.cancelButton().click();
    await tick();
    assert.equal(api.inspect().dialogOpen, false);
    assert.deepEqual(plain(api.snapshot()), baseline);
    assert.deepEqual(plain(api.commands()), []);
    check(true, 'dialog cancellation changes neither book nor bridge commands');
    host.rejectSnapshot();
    api.photoButton().click(); api.option().click();
    await until(() => api.inspect().dialogError, 'rejected snapshot feedback');
    assert.equal(api.inspect().contactFoto, fixture.originalFoto);
    assert.equal(api.inspect().controlsEnabled, true);
    assert.deepEqual(host.disk(), baseline);
    assert.deepEqual(plain(api.snapshot()), baseline);
    const request = host.messages.findLast(message => message.cmd === 'mutations_snapshot');
    assert.equal(request.reason, 'pre-contact');
    assert.ok(api.nativeCommands().includes('mutations_snapshot'));
    check(true, 'a rejected synthetic checkpoint leaves the complete book intact and keeps the actual dialog usable');
    api.cancelButton().click(); host.acceptSnapshot(); api.startObservation();
    api.photoButton().click(); api.option().click();
    await until(() => !api.inspect().dialogOpen && api.inspect().contactTimestampReady, 'photo save and content timestamp');
    await host.save();
    const expected = host.disk();
    const selected = expected.kontakte.find(row => row.id === fixture.contactId);
    assert.equal(selected.foto, fixture.selectedFoto); assert.equal(selected.fotoManuell, true);
    assert.equal(selected.fotoQuelle, undefined);
    assert.deepEqual(photoVariants(selected), fixture.variants.slice().sort((a,b) => a.foto.localeCompare(b.foto)));
    assert.deepEqual(normalizedPhotoScope(expected, fixture.contactId), normalizedPhotoScope(baseline, fixture.contactId));
    assert.deepEqual(plain(api.snapshot()), expected);
    check(true, 'real photo selection keeps every original variant, source label, unrelated contact and book field through synthetic SaveACK');
    const commands = plain(api.commands());
    assert.ok(commands.includes('mutations_snapshot') && commands.includes('speichern'));
    assert.ok(commands.every(cmd => ['mutations_snapshot', 'speichern'].includes(cmd)), commands.join(','));
    check(true, 'ordinary photo choice issues only checkpoint and save commands, with no provider write or trash change');
    check(api.inspect().cardPhoto === fixture.selectedFoto && !api.inspect().cardDecoded,
      'host observes the real selected img source and does not invent successful image decoding');
    assert.equal(host.errors.length, 0, host.errors.map(String).join('\n'));
    host.dom.window.close();
    host = await openShared(expected); w = host.w; api = w.NativeContactPhotoChoice;
    const loaded = plain(api.snapshot());
    api.load(fixture); await api.showContact();
    assert.deepEqual(plain(api.snapshot()), loaded);
    assert.deepEqual(loaded, expected);
    assert.equal(api.inspect().cardPhoto, fixture.selectedFoto);
    api.photoButton().click();
    assert.equal(api.inspect().gallery.length, 3);
    assert.equal(api.inspect().gallery.find(row => row.pressed).foto, fixture.selectedFoto);
    check(true, 'a second fresh host DOM loads the saved choice and preserved alternatives without reseeding');
    api.cancelButton().click();
    const local = w.OrganizerTest.daten().kontakte.find(row => row.id === fixture.contactId);
    local.fotoAlternativen.pop();
    const damaged = plain(api.snapshot());
    api.load(fixture); await api.showContact();
    assert.deepEqual(plain(api.snapshot()), damaged);
    assert.notDeepEqual(damaged, expected);
    check(true, 'loading the receipt never repairs a lost alternative');
    w.OrganizerTest.daten().kontakte = w.OrganizerTest.daten().kontakte.filter(row => row.id !== fixture.contactId);
    const missing = plain(api.snapshot());
    api.load(fixture);
    await assert.rejects(api.showContact(), /exactly one saved photo contact/);
    assert.deepEqual(plain(api.snapshot()), missing);
    check(true, 'a missing saved contact fails and cannot be silently recreated by the cold-stage helper');
    assert.equal(host.errors.length, 0, host.errors.map(String).join('\n'));
  } finally { host.dom.window.close(); }
}

// Optional negative control for the public pre-#1217 adapter. Keep this explicit:
// a future adapter supporting the real checkpoint must fail this old-baseline
// expectation, not be changed merely to keep this control passing.
async function openProjected(initialBook = null) {
  const web = path.join(root, 'app/build/generated/projection/assets/web');
  const read = name => fs.readFileSync(path.join(web, name), 'utf8');
  const errors = [], messages = [], virtualConsole = new VirtualConsole();
  virtualConsole.on('jsdomError', error => errors.push(error));
  const dom = new JSDOM(read('index.html'), {
    url: 'https://appassets.androidplatform.net/assets/web/index.html',
    runScripts: 'outside-only', pretendToBeVisual: true, virtualConsole
  });
  const w = dom.window, session = webcrypto.randomUUID();
  let revision = webcrypto.randomUUID(), disk = initialBook === null ? null : plain(initialBook), ready = false;
  Object.defineProperty(w, 'crypto', {value: webcrypto});
  w.TextEncoder = TextEncoder; w.TextDecoder = TextDecoder;
  w.Element.prototype.getAnimations = () => [];
  w.Element.prototype.scrollIntoView = () => {};
  // Only the Android endpoint is synthetic; every projected script and the
  // common-to-native adapter remain the generated product bytes.
  w.TabletNative = {postMessage(text) {
    const message = JSON.parse(text); messages.push(message);
    setTimeout(() => {
      if (!w.document) return;
      if (message.cmd === 'bereit')
        w.Tablet.receive({callback: 'init', payload: {daten: disk, session, revision}});
      if (message.cmd === 'tablet_loaded') {
        w.Tablet.receive({callback: 'ready', payload: {session, revision}}); ready = true;
      }
      if (message.cmd === 'speichern') {
        assert.equal(message.session, session); assert.equal(message.revision, revision);
        disk = JSON.parse(message.text); revision = webcrypto.randomUUID();
        w.Tablet.receive({callback: 'gespeichert', payload: {
          id: message.id, ok: true, session, expectedRevision: message.revision, revision
        }});
      }
    }, 0);
    return true;
  }};
  for (const script of w.document.querySelectorAll('script[src]')) w.eval(read(script.getAttribute('src')));
  await until(() => ready && disk !== null, 'generated Tablet initialization and initial save');
  w.MagnolieI18n.setLocale('en');
  w.eval(fs.readFileSync(path.join(assets, 'scenarios.js'), 'utf8'));
  w.eval(scenarioSource);
  return {dom, w, messages, errors, disk: () => plain(disk),
    save: () => new Promise((resolve, reject) => w.MagnolieTabletActions.persist(resolve, reject))};
}

async function verifyUnpatchedProjection() {
  let host = await openProjected(), api = host.w.NativeContactPhotoChoice;
  try {
    const fixture = plain(await api.seed('b'.repeat(32))); await host.save();
    const seeded = host.disk();
    assert.equal(host.errors.length, 0, host.errors.map(String).join('\n'));
    host.dom.window.close(); host = await openProjected(seeded); api = host.w.NativeContactPhotoChoice;
    api.load(fixture); await api.showContact(); await host.save();
    const baseline = host.disk();
    api.startObservation(); api.photoButton().click(); api.option().click();
    await until(() => api.inspect().dialogError, 'unpatched Tablet checkpoint rejection');
    assert.ok(host.w.Tablet.rejected.has('mutations_snapshot'));
    assert.equal(api.inspect().contactFoto, fixture.originalFoto);
    assert.ok(api.inspect().dialogOpen && api.inspect().controlsEnabled);
    assert.deepEqual(plain(api.snapshot()), baseline); assert.deepEqual(host.disk(), baseline);
    assert.deepEqual(plain(api.commands()).filter(cmd => cmd !== 'erinnerung_einrichten'), ['mutations_snapshot']);
    assert.ok(!api.nativeCommands().includes('mutations_snapshot'));
    assert.ok(!host.messages.some(message => message.cmd === 'mutations_snapshot'));
    check(true, 'the real unpatched Tablet projection rejects pre-contact before Android and preserves the entire book');
    api.cancelButton().click(); assert.equal(api.inspect().dialogOpen, false);
    api.stopObservation();
    assert.equal(host.errors.length, 0, host.errors.map(String).join('\n'));
  } finally { host.dom.window.close(); }
}

(async () => {
  await verifyObserver();
  await verifyScenario();
  if (expectUnpatchedProjection) await verifyUnpatchedProjection();
  console.log(JSON.stringify({checks, scope: 'shared contact UI and test-APK helper with synthetic host bridge',
    unpatchedProjectionNegativeControl: expectUnpatchedProjection,
    nativeAndroidProof: false, nativeImageDecodingProof: false, nativeCheckpointProof: false}));
})().catch(error => { console.error(error); process.exitCode = 1; });
