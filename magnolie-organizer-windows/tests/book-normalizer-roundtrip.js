"use strict";

// Refs #919, #911, PR #1349. Host/model regression: intentionally no native
// storage or DOM editor. The actual normalizer, save queue and ACK handler
// run in a fresh VM with a synthetic bridge and a status-label double.
const assert = require("node:assert/strict"), fs = require("node:fs"), path = require("node:path");
const vm = require("node:vm"), { webcrypto } = require("node:crypto");
const windows = path.resolve(__dirname, "../app/web");
const siblingLinux = path.resolve(__dirname, "../../magnolie-organizer");
const embeddedLinux = path.resolve(__dirname, "../shared/magnolie-organizer");
const linux = path.resolve(process.env.MAGNOLIE_LINUX_SOURCE ||
  (fs.existsSync(path.join(siblingLinux, "web/anwendung.js")) ? siblingLinux : embeddedLinux), "web");
const roots = process.env.MAGNOLIE_WEB ? [path.resolve(process.env.MAGNOLIE_WEB)] :
  [windows, linux].filter(root => fs.existsSync(path.join(root, "anwendung.js")));
assert.ok(roots.length, "No web sources to test");

function boot(web) {
  const messages = [], status = { textContent: "", classList: { toggle() {} } };
  const ctx = vm.createContext({ console, TextEncoder, TextDecoder, crypto: webcrypto,
    setTimeout: () => 0, clearTimeout() {}, setInterval: () => 0, clearInterval() {},
    queueMicrotask, requestAnimationFrame: () => 0, addEventListener() {},
    navigator: { language: "en" }, location: { href: "https://book-test.invalid/" },
    document: { readyState: "loading", addEventListener() {}, documentElement: { lang: "en" },
      querySelector: selector => selector === "#status-speicher" ? status : null },
    __MAGNOLIE_BRUECKE__: "regression",
    webkit: { messageHandlers: { regression: { postMessage: text => messages.push(JSON.parse(text)) } } }
  });
  ctx.window = ctx;
  for (const name of ["i18n.js", "zeichenblatt.js", "appearance.js", "normative-timezones.js"]) {
    if (name === "appearance.js" && !fs.existsSync(path.join(web, name))) continue;
    vm.runInContext(fs.readFileSync(path.join(web, name), "utf8"), ctx, { filename: name });
  }
  const source = fs.readFileSync(path.join(web, "anwendung.js"), "utf8");
  const anchor = "  window.OrganizerTest = {";
  assert.equal(source.split(anchor).length, 2, "Test hook anchor changed");
  // Only install the already-normalized book and mark the synthetic read as
  // completed. Do not replace any normalizer, serializer or ACK behavior.
  const hooked = source.replace(anchor, anchor + `
    loadBookForRoundtrip(raw) {
      DATEN = normalisiere(JSON.parse(raw));
      initialisiert = true; antwortErhalten = true;
      return DATEN;
    },`);
  vm.runInContext(hooked, ctx, { filename: "anwendung.js" });
  return { ctx, messages, status, t: ctx.OrganizerTest,
    objectPrototype: vm.runInContext("Object.prototype", ctx) };
}

const clone = value => JSON.parse(JSON.stringify(value));
function metadata(marker) {
  return JSON.parse('{"constructor":{"marker":' + JSON.stringify(marker) +
    '},"toString":"stored string","__proto__":{"magnolieRegression1349":true},' +
    '"extension":{"nested":[null,false,12.5,{"constructor":"nested","toString":0,"__proto__":{"keep":true}}]}}');
}
function checkFields(actual, expected, prototype) {
  for (const [name, value] of Object.entries(expected)) {
    assert.ok(Object.hasOwn(actual, name), "missing own field " + name);
    assert.deepEqual(clone(actual[name]), value, name);
  }
  assert.equal(Object.getPrototypeOf(actual), prototype);
  assert.equal(prototype.magnolieRegression1349, undefined);
}
function checkSecurity(book, linuxFilters) {
  const security = book.einstellungen.sicherheit;
  assert.equal(security.erinnernTrotzKennwort, false);
  assert.equal(security.vertraulicheErinnerungen, false);
  assert.equal(book.personalSync.actor_id, "");
  const provider = book.termine[0].providerMetadaten;
  assert.deepEqual(clone(provider), { demo: { allowed: "keep" } });
  if (linuxFilters) {
    const background = security.hintergrund;
    assert.equal(background.encryptionPolicy, "notify_then_unlock");
    assert.equal(background.permissions.kde_pairing, false);
    assert.equal(Object.hasOwn(background.permissions, "inventedPermission"), false);
    assert.equal(Object.hasOwn(background, "__proto__"), false);
    assert.equal(Object.hasOwn(book.einstellungen.sync.kdeEmpfang, "dateienAutomatisch"), false);
  }
}

for (const web of roots) {
  let passed = 0;
  let failed = 0;
  const linuxFilters = path.resolve(web) === linux;
  for (const [key, field] of [["aufgaben", "titel"], ["kontakte", "nachname"], ["notizen", "titel"]]) {
    const a = { id: "first", uid: "first", [field]: "Original", ...metadata("first") };
    const b = { id: "second", uid: "second", [field]: "Unchanged", ...metadata("second") };
    // Empty HTML means the note normalizer does not need a DOM parser.
    if (key === "notizen") { a.text = "First body"; b.text = "Second body"; }
    const raw = JSON.stringify({ [key]: [a, b], extensionBook: metadata("book"),
      termine: [{ id: "filter-control", uid: "filter-control", titel: "Filter control", datum: "2030-01-02",
        providerMetadaten: { demo: { allowed: "keep", password: "discard", "bad key": "discard" } } }],
      personalSync: { actor_id: "invalid" },
      einstellungen: { ...metadata("settings"), sicherheit: { erinnernTrotzKennwort: false,
        vertraulicheErinnerungen: true, hintergrund: { encryptionPolicy: "bypass",
          permissions: { kde_pairing: false, inventedPermission: true }, ...metadata("background") } },
        sync: { kdeEmpfang: { dateienAutomatisch: true } } } });
    const check = (book, title, proto) => {
      assert.equal(book[key].length, 2);
      for (const [id, name] of [["first", title], ["second", "Unchanged"]]) {
        const row = book[key].find(value => value.id === id);
        assert.ok(row, id);
        assert.equal(row[field], name);
        checkFields(row, metadata(id), proto);
        if (key === "notizen") assert.equal(row.text, id === "first" ? "First body" : "Second body");
      }
      checkFields(book.extensionBook, metadata("book"), proto);
      checkFields(book.einstellungen, metadata("settings"), proto);
      checkSecurity(book, linuxFilters);
    };
    try {
      const first = boot(web);
      const book = first.t.loadBookForRoundtrip(raw);
      check(book, "Original", first.objectPrototype);
      book[key].find(row => row.id === "first")[field] = "Edited";
      check(book, "Edited", first.objectPrototype);
      first.t.speichereJetzt();
      const saves = () => first.messages.filter(m => m.cmd === "speichern");
      assert.equal(saves().length, 1);
      const save = saves()[0];
      check(JSON.parse(save.text), "Edited", Object.prototype);
      const pendingStatus = first.status.textContent;
      first.ctx.App.gespeichert({ id: save.id + 1, ok: true });
      assert.equal(first.status.textContent, pendingStatus, "stale ACK changed save status");
      // A stale ACK cannot clear the pending save.
      first.t.speichereJetzt();
      assert.equal(saves().length, 1);
      first.ctx.App.gespeichert({ id: save.id, ok: true });
      assert.match(first.status.textContent, /Saved|Gespeichert/);
      first.t.speichereJetzt();
      assert.equal(saves().length, 1, "unchanged book should not save again");
      const reopened = boot(web);
      check(reopened.t.loadBookForRoundtrip(save.text), "Edited", reopened.objectPrototype);
      console.log(web + ": " + key + " passed (normalize/edit/save/ACK/reopen)");
      passed++;
    } catch (error) {
      console.error(web + ": " + key + " failed: " + error.stack);
      failed++;
    }
  }
  console.log(web + ": " + passed + "/3 passed");
  if (failed) process.exitCode = 1;
}
