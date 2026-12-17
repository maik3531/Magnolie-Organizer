"use strict";
const assert = require("node:assert/strict"), fs = require("node:fs"), path = require("node:path");
const { webcrypto } = require("node:crypto"), { JSDOM } = require("jsdom");
const tick = () => new Promise(r => setTimeout(r, 5));
async function check(web, mode) {
  const dom = new JSDOM(fs.readFileSync(path.join(web, "index.html"), "utf8"), {
    url: "https://app.magnolie.invalid/", runScripts: "outside-only", pretendToBeVisual: true });
  const w = dom.window, messages = [], boundary = mode === "name-boundary";
  Object.defineProperty(w, "crypto", { value: webcrypto }); w.TextEncoder = TextEncoder; w.TextDecoder = TextDecoder;
  w.__MAGNOLIE_BRUECKE__ = "test";
  w.webkit = { messageHandlers: { test: { postMessage(text) {
    const m = JSON.parse(text); messages.push(m);
    if (m.cmd === "speichern") queueMicrotask(() => w.App.gespeichert({ id: m.id, ok: true }));
    // Keep recovery acknowledgements under the test's explicit control.
  } } } };
  try {
    w.eval(fs.readFileSync(path.join(web, "i18n.js"), "utf8")); w.MagnolieI18n.setLocale("en");
    w.eval(fs.readFileSync(path.join(web, "normative-timezones.js"), "utf8"));
    w.eval(fs.readFileSync(path.join(web, "anwendung.js"), "utf8")); w.document.dispatchEvent(new w.Event("DOMContentLoaded"));
    const T = w.OrganizerTest;
    w.App.init({ neu: false, regional: { language: "en" }, daten: {
      kontakte: [{ id: "keep", uid: "keep-uid", vorname: boundary ? "C" : "Same", nachname: boundary ? "A|B" : "Person", fotoManuell: true,
        geburtstag: "1980-05-06", notiz: "Local note",
        telefon: "01597777", importHerkunfte: ["Gmail"],
        email: boundary ? "a@example.test" : "same@example.test", baumKontakt: { freigabeId: "first", version: 3, partner: ["a"] } },
        { id: "remove", uid: "other-uid", vorname: boundary ? "B|C" : "Same", nachname: boundary ? "A" : "Person", firma: "Source",
          geburtstag: "1980-05-06", notiz: "Imported note",
          telefon: "016095347", importHerkunfte: ["Telefon"],
          email: boundary ? "b@example.test" : "same@example.test", baumKontakt: { freigabeId: "second", version: 7, partner: ["b"] } }],
      aufgaben: [{ id: "task", titel: "Keep link", kontaktId: "remove" }],
      jahrestage: [
        { id: "birthday-keep", typ: "birthday", name: "Same Person", datum: "1980-05-06", kontaktId: "keep" },
        { id: "birthday-remove", typ: "birthday", name: "Same Person", datum: "1980-05-06", kontaktId: "remove" },
        { id: "anniversary", typ: "anniversary", name: "Individual anniversary", datum: "2005-06-07",
          kontaktId: "remove", notiz: "Keep this separate event" }
      ]
    } });
    const before = JSON.stringify(T.daten().kontakte);
    T.oeffneEinstellungen(); w.document.querySelector("#einst-tab-adressen").click();
    const openReview = () => {
      const button = [...w.document.querySelectorAll("button")].find(b => b.textContent === "Merge duplicate contact cards");
      assert.ok(button, "duplicate menu missing");
      button.click();
    };
    openReview();
    if (boundary) {
      // A false name match used to open the existing merge review. Wait for
      // either observable outcome, rather than treating a silent timeout as a pass.
      const noDuplicates = () => w.document.querySelector("#zettel").textContent === "No duplicate contact cards were found.";
      for (let n = 0; n < 400 && !noDuplicates() && !w.document.querySelector("[data-import-entscheidung]"); n++) await tick();
      assert.ok(noDuplicates(), "separate name fields were classified as duplicate contacts");
      assert.equal(w.document.querySelector("[data-import-entscheidung]"), null);
      assert.equal(JSON.stringify(T.daten().kontakte), before);
      assert.equal(T.daten().aufgaben[0].kontaktId, "remove");
      assert.equal(T.daten().papierkorb.length, 0);
      assert.ok(!messages.some(m => m.cmd === "mutations_snapshot"), "false match requested a merge snapshot");
      return;
    }
    for (let n = 0; n < 400 && !w.document.querySelector("[data-import-entscheidung]"); n++) await tick();
    const choice = w.document.querySelector("[data-import-entscheidung]"); assert.ok(choice, "duplicate menu did not open explicit review");
    const phoneDifference = w.document.querySelector('[data-kontakt-unterschied="Phone numbers"]');
    assert.ok(phoneDifference, "individual decision lacks a concrete phone-number comparison");
    for (const value of ["Gmail", "01597777", "Telefon", "016095347"])
      assert.ok(phoneDifference.textContent.includes(value), "comparison omitted source/value: " + value);
    assert.equal(choice.closest("details").open, true, "unresolved differences are hidden by default");
    assert.equal(w.document.querySelector('[data-kontakt-unterschied="Birthday"]'), null, "equal birthday marked as different");
    if (mode === "cancel") [...w.document.querySelectorAll(".kontakt-datei-pruefung button")].find(b => b.textContent === "Cancel").click();
    else { choice.value = "merge"; choice.dispatchEvent(new w.Event("change")); w.document.querySelector("[data-import-anwenden]").click(); }
    const positive = ["merge", "wrong-token", "duplicate-ack", "array-token", "null-ack"].includes(mode);
    const snapshots = () => messages.filter(m => m.cmd === "mutations_snapshot" && m.reason === "pre-contact-merge");
    if (mode !== "cancel") {
      for (let n = 0; n < 400 && !snapshots().length; n++) await tick();
      assert.equal(snapshots().length, 1, "expected exactly one recovery request");
      const token = snapshots()[0].token;
      assert.ok(token, "recovery request missing token");
      assert.equal(JSON.stringify(T.daten().kontakte), before, "mutated before recovery ACK");
      assert.equal(T.daten().papierkorb.length, 0);
      if (mode === "stale") T.daten().kontakte[0].notiz = "Changed meanwhile";
      if (mode === "editor-before-ack") {
        T.oeffneTerminBlatt(null, "2026-12-17");
        assert.ok(w.document.querySelector("#termin-schleier"), "appointment editor did not open");
      }
      if (mode === "dialog-before-ack") {
        openReview();
        for (let n = 0; n < 400 && !w.document.querySelector("[data-import-entscheidung]"); n++) await tick();
        assert.ok(w.document.querySelector("[data-import-entscheidung]"), "second review did not open");
      }
      if (mode === "wrong-token") {
        w.App.mutationsSnapshot({ token: token + "-wrong", ok: true });
        assert.equal(JSON.stringify(T.daten().kontakte), before);
        assert.equal(T.daten().papierkorb.length, 0);
      }
      if (mode === "array-token" || mode === "null-ack") {
        w.App.mutationsSnapshot(mode === "array-token" ? { token: [token], ok: true } : null);
        assert.equal(JSON.stringify(T.daten().kontakte), before, "invalid ACK performed a merge");
        assert.equal(T.daten().papierkorb.length, 0);
      }
      if (mode === "string-false") w.App.mutationsSnapshot({ token, ok: "false" });
      else if (mode === "number-true") w.App.mutationsSnapshot({ token, ok: 1 });
      else if (mode !== "no-ack") w.App.mutationsSnapshot({ token, ok: mode !== "snapshot-error" });
      if (mode === "duplicate-ack") w.App.mutationsSnapshot({ token, ok: true });
      if (positive) for (let n = 0; n < 400 && T.daten().kontakte.length === 2; n++) await tick();
    }
    await tick(); await tick();
    if (!positive) {
      assert.equal(T.daten().kontakte.length, 2);
      assert.equal(T.daten().aufgaben[0].kontaktId, "remove");
      if (mode !== "stale") assert.equal(JSON.stringify(T.daten().kontakte), before);
      assert.equal(T.daten().papierkorb.length, 0);
      assert.equal(snapshots().length, mode === "cancel" ? 0 : 1);
      if (mode === "editor-before-ack") assert.ok(w.document.querySelector("#termin-schleier"));
      if (mode === "dialog-before-ack") assert.ok(w.document.querySelector("[data-import-entscheidung]"));
    } else {
      const contact = T.daten().kontakte[0]; assert.equal(T.daten().kontakte.length, 1);
      assert.equal(contact.id, "keep"); assert.equal(contact.firma, "Source"); assert.equal(contact.fotoManuell, true);
      assert.equal(contact.baumKontakt.freigabeId, "first");
      assert.equal(contact.baumKontakt.weitere.length, 1); assert.equal(contact.baumKontakt.weitere[0].freigabeId, "second");
      assert.equal(T.daten().aufgaben[0].kontaktId, "keep");
      assert.ok(contact.notiz.includes("Local note") && contact.notiz.includes("Imported note"), "merging discarded a note");
      assert.equal(T.jahrestageAm("2026-05-06", true).length, 1, "merging created duplicate birthday reminders");
      const anniversary = T.daten().jahrestage.find(j => j.id === "anniversary");
      assert.equal(anniversary.kontaktId, "keep");
      assert.equal(anniversary.notiz, "Keep this separate event");
      assert.equal(T.daten().papierkorb.length, 1); assert.equal(T.daten().geloescht.kontakte.length, 0);
      assert.ok(contact.kontaktAliase.ids.includes("remove"));
      assert.equal(T.ausDemPapierkorb(T.daten().papierkorb[0]), true);
      assert.equal(T.daten().kontakte[1].sync, false); assert.ok(!T.daten().kontakte[1].baumKontakt);
    }
  } finally { w.close(); }
}
const roots = require("./web-test-roots");
if (!process.env.MAGNOLIE_WEB && roots.length === 1) {
  // The standalone source archive has no sibling Linux checkout.
  roots.push(path.resolve(__dirname, "../shared/magnolie-organizer/web"));
}
(async () => { for (const web of roots) {
    for (const mode of ["merge", "cancel", "snapshot-error", "stale", "name-boundary", "wrong-token", "duplicate-ack", "no-ack", "editor-before-ack", "dialog-before-ack", "string-false", "number-true", "array-token", "null-ack"]) await check(web, mode);
    console.log("CONTACT DUPLICATE REVIEW PASSED: menu, source bindings, aliases, reference repair and guards " + web);
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
