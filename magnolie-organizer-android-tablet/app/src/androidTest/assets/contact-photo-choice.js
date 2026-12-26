/* Test APK only. #1217 exercises the existing contact card and photo dialog.
 * Product saves, checkpoint replies and image decoding are never substituted.
 * Only seed() creates test records; load()/showContact()/inspect() cannot repair
 * a persisted photo or repopulate a missing contact after a cold process start.
 */
window.NativeContactPhotoChoice?.stopObservation?.();
window.NativeContactPhotoChoice = (() => {
  'use strict';
  const T = window.OrganizerTest;
  const copy = value => JSON.parse(JSON.stringify(value));
  const tick = () => new Promise(resolve => setTimeout(resolve, 50));
  // Three exact 12x12 RGB PNGs. Distinct pixels prevent gallery deduplication.
  const photos = {
    originalFoto: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAwAAAAMCAIAAADZF8uwAAAAE0lEQVR42mO4JCJCEDGMKhqMigBmgoyhBwRgegAAAABJRU5ErkJggg==',
    selectedFoto: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAwAAAAMCAIAAADZF8uwAAAAE0lEQVR42mMQWW9EEDGMKhqMigB6NYnRZI0coAAAAABJRU5ErkJggg==',
    otherFoto: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAwAAAAMCAIAAADZF8uwAAAAE0lEQVR42mOQNL9OEDGMKhqMigCFXaXxgvlT7QAAAABJRU5ErkJggg=='
  };
  const variants = [
    {foto: photos.originalFoto, quellen: ['system', 'Synthetic original']},
    {foto: photos.selectedFoto, quellen: ['local', 'Synthetic choice']},
    {foto: photos.otherFoto, quellen: ['import', 'Synthetic retained']}
  ];
  let fixture = null;
  let observations = [];
  let observedCommands = [];
  let observedNativeCommands = [];

  function requireFixture() {
    if (!fixture) throw Error('Contact-photo fixture has not been loaded');
    return fixture;
  }
  function load(value) {
    if (!value || value.schema !== 1 || !/^[0-9a-f]{32}$/.test(value.runToken || ''))
      throw Error('Invalid contact-photo fixture binding');
    for (const key of ['contactId', 'sentinelContactId', 'sentinelNoteId']) {
      if (typeof value[key] !== 'string' || !value[key] || value[key].length > 256)
        throw Error('Invalid contact-photo fixture identity');
    }
    if (new Set([value.contactId, value.sentinelContactId, value.sentinelNoteId]).size !== 3)
      throw Error('Contact-photo fixture identities overlap');
    for (const [key, photo] of Object.entries(photos)) {
      if (value[key] !== photo) throw Error('Contact-photo fixture image changed');
    }
    if (JSON.stringify(value.variants) !== JSON.stringify(variants))
      throw Error('Contact-photo fixture variants changed');
    fixture = copy(value);
    return copy(fixture);
  }
  function contact() {
    const id = requireFixture().contactId;
    const rows = T.daten().kontakte.filter(row => row.id === id);
    if (rows.length !== 1) throw Error('Expected exactly one saved photo contact');
    return rows[0];
  }
  async function seed(runToken) {
    if (fixture) throw Error('Contact-photo fixture must not be seeded twice');
    if (!/^[0-9a-f]{32}$/.test(runToken || '')) throw Error('Invalid contact-photo run token');
    const target = await NativeScenario.contact();
    const sentinel = await NativeScenario.contact();
    sentinel.vorname = 'Unrelated';
    sentinel.notiz = 'The ordinary photo choice must preserve this second contact.';
    T.planeSpeichern();
    const note = await NativeScenario.note();
    // Leave the note editor before recording the fixed contact fixture, so a
    // later navigation guard cannot overwrite any seeded values from an editor.
    await T.wechsel('adressen');
    Object.assign(target, {
      foto: photos.originalFoto,
      fotoManuell: false,
      fotoQuelle: {deviceId: 'synthetic-photo-source', fingerprint: 'synthetic-photo-fingerprint',
        uid: 'synthetic-photo-original', hash: '0'.repeat(64), modified_ms: 1700000000000},
      fotoQuellen: copy(variants[0].quellen),
      fotoAlternativen: copy(variants.slice(1)),
      geaendert: 1700000000000
    });
    delete target.kontaktZeit;
    T.daten().einstellungen.adressen.foto = true;
    load({schema: 1, runToken, contactId: target.id, sentinelContactId: sentinel.id,
      sentinelNoteId: note.id, ...photos, variants: copy(variants)});
    T.planeSpeichern();
    await showContact();
    return copy(fixture);
  }
  async function showContact() {
    const target = contact();
    if (document.querySelector('.kontakt-foto-dialog'))
      throw Error('Close the photo dialog before navigating the test contact');
    if (T.zustand().sektion === 'adressen') await T.wechsel('kalender');
    Object.assign(T.zustand().adressen, {auswahlId: target.id, buchstabe: 'T', suche: '',
      gruppenFilter: 'all', modus: 'ansehen'});
    await T.wechsel('adressen');
    await tick();
    if (!photoButton()) throw Error('The saved contact photo control is not available');
    return inspect();
  }
  function photoButton() {
    contact();
    return document.querySelector('#inhalt-rechts .kontakt-foto-auswahl');
  }
  function option(foto = requireFixture().selectedFoto) {
    return [...document.querySelectorAll('.kontakt-foto-dialog .kontakt-foto-option')]
      .find(button => button.querySelector('img')?.getAttribute('src') === foto) || null;
  }
  function cancelButton() {
    const label = window.MagnolieI18n?.gettext('Cancel') || 'Cancel';
    return [...document.querySelectorAll('.kontakt-foto-dialog .dialog-knoepfe button')]
      .find(button => button.textContent.trim() === label) || null;
  }
  function decoded(image) {
    return !!image && image.complete === true && image.naturalWidth === 12 && image.naturalHeight === 12;
  }
  function visible(image) {
    if (!image || ![...image.getClientRects()].some(rect =>
      Number.isFinite(rect.width) && rect.width > 0 && Number.isFinite(rect.height) && rect.height > 0)) return false;
    for (let element = image; element; element = element.parentElement) {
      const style = window.getComputedStyle(element);
      const opacity = style.opacity === '' ? 1 : Number(style.opacity);
      if (element.hidden || style.display === 'none' || style.visibility === 'hidden' ||
          style.visibility === 'collapse' || !Number.isFinite(opacity) || opacity <= 0) return false;
    }
    // Gallery items may be outside the current scroll viewport. The native tap
    // helper scrolls its specific target into view and verifies the hit target.
    return true;
  }
  function inspect() {
    const target = contact();
    const dialog = document.querySelector('.kontakt-foto-dialog');
    const card = photoButton()?.querySelector('img');
    const buttons = [...(dialog?.querySelectorAll('button') || [])];
    return {
      contactId: target.id, contactFoto: target.foto,
      contactTimestampReady: !!target.kontaktZeit && target.kontaktZeit.zeit === target.geaendert &&
        /^[0-9a-f]{64}$/.test(target.kontaktZeit.hash || ''),
      dialogOpen: !!dialog,
      dialogError: dialog?.querySelector('.einst-warnung')?.textContent.trim() || '',
      controlsEnabled: buttons.length > 0 && buttons.every(button => !button.disabled),
      cardPhoto: card?.getAttribute('src') || '', cardDecoded: decoded(card),
      cardVisible: visible(card),
      gallery: [...(dialog?.querySelectorAll('.kontakt-foto-option') || [])].map(button => ({
        foto: button.querySelector('img')?.getAttribute('src') || '',
        pressed: button.getAttribute('aria-pressed') === 'true',
        decoded: decoded(button.querySelector('img')),
        visible: visible(button.querySelector('img')),
        disabled: button.disabled
      }))
    };
  }
  function snapshot() { return copy(T.daten()); }
  function stopObservation() {
    for (const observation of observations.reverse()) {
      if (observation.bridge.postMessage === observation.wrapped)
        observation.bridge.postMessage = observation.original;
    }
    observations = [];
    return true;
  }
  function observeBridge(bridge, commands) {
    if (!bridge || typeof bridge.postMessage !== 'function') throw Error('Native bridge is unavailable');
    const original = bridge.postMessage;
    const wrapped = function (...args) {
      // Observe command names only. Forward the same receiver, payload and
      // return value; preserve product errors, native replies and timing.
      let cmd = 'invalid-message';
      try {
        const message = JSON.parse(args[0]);
        if (typeof message?.cmd === 'string') cmd = message.cmd;
      } catch (_) {}
      commands.push(cmd);
      return Reflect.apply(original, this, args);
    };
    observations.push({bridge, original, wrapped});
    bridge.postMessage = wrapped;
    if (bridge.postMessage !== wrapped) throw Error('Native bridge observation could not be installed');
  }
  function startObservation() {
    stopObservation();
    observedCommands = [];
    observedNativeCommands = [];
    try {
      observeBridge(window.webkit?.messageHandlers?.bridge, observedCommands);
      observeBridge(window.TabletNative, observedNativeCommands);
    } catch (error) {
      stopObservation();
      throw error;
    }
    return true;
  }
  function commands() { return observedCommands.slice(); }
  function nativeCommands() { return observedNativeCommands.slice(); }
  return {seed, load, showContact, inspect, snapshot, option, cancelButton, photoButton,
    startObservation, commands, nativeCommands, stopObservation};
})();
