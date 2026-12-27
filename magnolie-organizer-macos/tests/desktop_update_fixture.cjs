// Test-only desktop capability and loopback transport for #898/#1399.
// The Mac Beta has no updater. Do not edit the projected scripts, manufacture
// an update job, or send an update command to WebKit or the network.
function requestDesktopUpdate(w) {
  const check = (condition, message) => { if (!condition) throw new Error(message); };
  const t = w.OrganizerTest;
  const book = t.daten();
  const state = () => JSON.stringify(book.einstellungen.update);
  const before = state();
  const rejected = { ok: false, fehler: 'unowned update result' };
  w.App.updateErgebnis(rejected);
  check(state() === before, 'Unsolicited update changed the book');

  // Build the real About controls without opening a second modal.
  if (!w.document.getElementById('update-pruefen')) {
    t.baueEinstellungen();
    w.document.getElementById('einst-tab-ueber').click();
  }
  const button = w.document.getElementById('update-pruefen');
  check(button && !button.disabled, 'Update request control unavailable');
  const original = Object.getOwnPropertyDescriptor(w, 'MacBeta');
  check(original?.configurable && original.value?.send, 'Expected projected Mac bridge');
  const packets = [];
  const transport = { send(packet) {
    packets.push(JSON.parse(JSON.stringify(packet)));
    return packet.cmd === 'update_pruefen';
  } };
  // Only for this synchronous click: report desktop at the platform check,
  // then expose only the offline transport to the projected Bruecke.sende.
  // No other operation may run with this platform override across an await.
  let reads = 0;
  try {
    Object.defineProperty(w, 'MacBeta', { configurable: true, get() {
      return ++reads === 1 ? undefined : transport;
    } });
    button.click();
  } finally {
    Object.defineProperty(w, 'MacBeta', original);
  }
  check(reads === 2 && packets.length === 1 && packets[0].cmd === 'update_pruefen',
    'Expected one desktop update request through the projected bridge');
  const { requestId } = packets[0];
  check(typeof requestId === 'string' && requestId.length > 0, 'Missing update request ID');
  w.App.updateErgebnis({ ...rejected, requestId: w.crypto.randomUUID() });
  check(state() === before, 'Foreign update consumed the request');
  return result => {
    check(w.MacBeta === original.value && t.daten() === book, 'Changed update owner');
    w.App.updateErgebnis({ ...result, requestId });
    const u = book.einstellungen.update;
    check(u.letztePruefung > 0 && u.letzteVersion === (result.version || '') &&
      u.letzterFehler === (result.ok ? '' : result.fehler), 'Matching update was not applied');
    const applied = state();
    w.App.updateErgebnis({ ...rejected, requestId });
    check(state() === applied, 'Duplicate update changed the book');
  };
}
if (typeof module !== 'undefined') module.exports = requestDesktopUpdate;
