// Run the actual rendering functions against synthetic nodes, never a user profile.
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const frontends = ['../app/web/anwendung.js'];
if (fs.existsSync(path.join(__dirname, '../../magnolie-organizer/web/anwendung.js')))
  frontends.push('../../magnolie-organizer/web/anwendung.js');
for (const relative of frontends) {
  const request = "geraeteKennungenAnfragen.set(offenesGeraet, { id: 'new-request', deadline: performance.now() + 60000 });";
  const source = fs.readFileSync(path.join(__dirname, relative), 'utf8');
  const start = source.indexOf('  const geraeteKennungen = new Map();');
  const end = source.indexOf('  function personalCustomBeschriftung()', start);
  assert(start > 0 && end > start);
  const fields = Object.fromEntries(['phone_number', 'serial', 'imei'].map(key => [key, { textContent: '', previousElementSibling: {} }]));
  const peer = { device_id: 'fixture', fingerprint: 'fixture-key', own_device: true, remote_own_device: true, state: 'online_wifi',
    capabilities: { revision: 1, items: { device_status: { versions: [1, 2, 3, 4] } } },
    grants: { grants: { device_status: true } }, local_grants: { grants: { device_status: true } } };
  let wall = Date.now(), tick = 1000;
  const context = vm.createContext({ Date: { now: () => wall }, Map, Number, String, Math, performance: { now: () => tick }, offenesGeraet: 'fixture', telefonStand: { peers: [peer] },
    _: text => text, geraeteZeit: () => '', geraeteDauer: () => '', setTimeout: () => {},
    $: () => ({ querySelectorAll: () => [], querySelector: selector => fields[selector.match(/data-identifier="([^"]+)"/)?.[1]] || null }) });
  vm.runInContext(source.slice(start, end), context);
  const report = { request_id: 'new-request', identifiers_expires_ms: wall + 60000, identifiers_window_ms: 30000, identifiers_peer_fingerprint: 'fixture-key', identifiers: {
    phone_number: { status: 'permission_missing', value: '' }, serial: { status: 'os_restricted', value: '' },
    imei: { status: 'available', value: '000000000000001' } } };
  context.report = report;
  vm.runInContext('zeichneGeraeteStatus(report)', context);
  assert(!fields.imei.textContent.startsWith('0'), 'Unrequested rendering');
  vm.runInContext(request + 'zeichneGeraeteStatus(report)', context);
  assert(fields.imei.textContent.startsWith('0'), 'Lost string leading zero');
  assert.equal(fields.serial.textContent, '');
  assert(fields.serial.hidden && fields.serial.previousElementSibling.hidden, 'Unavailable identifier row must be hidden');
  assert(!fields.imei.hidden && !fields.imei.previousElementSibling.hidden, 'Available identifier row must remain visible');
  wall += 3600000;
  vm.runInContext('zeichneGeraeteKennungen()', context);
  assert(!fields.imei.hidden, 'A forward wall-clock jump hid a still-current identifier');
  vm.runInContext(request + 'zeichneGeraeteStatus(report)', context);
  assert(!fields.imei.hidden, 'A still-current native reply was rejected after a wall-clock jump');
  wall -= 7200000;
  tick += 30000;
  vm.runInContext('zeichneGeraeteKennungen()', context);
  assert(fields.imei.hidden, 'A backward wall-clock jump prolonged the original identifier interval');
  wall += 3600000;
  for (const invalid of [undefined, -1, 60001]) {
    report.identifiers_window_ms = invalid;
    vm.runInContext(request + 'zeichneGeraeteStatus(report)', context);
    assert(fields.imei.hidden, 'Invalid native request window displayed identifiers');
  }
  report.identifiers_window_ms = 30000;
  vm.runInContext(request, context);
  tick += 30000;
  vm.runInContext('zeichneGeraeteStatus(report)', context);
  assert(fields.imei.hidden, 'Late UI delivery restarted the original request window');
  peer.fingerprint = 'changed-key';
  vm.runInContext('zeichneGeraeteKennungen();' + request + 'zeichneGeraeteStatus(report)', context);
  assert(!fields.imei.textContent.startsWith('0'), 'Changed peer rendered stale identifiers');
  peer.fingerprint = 'fixture-key';
  peer.own_device = false;
  vm.runInContext('zeichneGeraeteKennungen()', context);
  assert(fields.imei.hidden && fields.imei.previousElementSibling.hidden, 'Ownership did not hide fields');
  peer.own_device = true;
  vm.runInContext('zeichneGeraeteStatus(report)', context);
  assert(!fields.imei.textContent.startsWith('0'), 'Consent-off request revived');
  vm.runInContext(request + 'zeichneGeraeteStatus(report)', context);
  peer.capabilities.revision++;
  vm.runInContext('zeichneGeraeteKennungen()', context);
  assert(!fields.imei.textContent.startsWith('0'), 'Capability revision failed to purge');
  report.identifiers_expires_ms = Date.now() - 1;
  report.identifiers_window_ms = 0;
  vm.runInContext(request + 'zeichneGeraeteStatus(report)', context);
  assert(!fields.imei.textContent.startsWith('0'), 'Expired identifier displayed');
  peer.state = 'offline';
  vm.runInContext('zeichneGeraeteKennungen()', context);
  assert.equal(vm.runInContext('geraeteKennungenAnfragen.size + geraeteKennungen.size', context), 0);
  {
    peer.state = 'online_wifi'; report.identifiers_expires_ms = wall + 60000; report.identifiers_window_ms = 30000;
    report.request_id = 'old-request';
    vm.runInContext(request + 'zeichneGeraeteStatus(report)', context);
    assert(!fields.imei.textContent.startsWith('0'), 'Reopened dialog accepted old native request');
  }
}
console.log(`Identifier rendering: ${frontends.length} desktop frontends passed consent, expiry and leading-zero checks.`);
