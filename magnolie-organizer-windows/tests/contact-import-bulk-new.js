"use strict";
const assert = require("node:assert/strict"), fs = require("node:fs"), path = require("node:path");
const { webcrypto } = require("node:crypto"), { JSDOM } = require("jsdom");
const tick = () => new Promise(resolve => setTimeout(resolve, 5));
async function until(test) {
  for (let n = 0; n < 600; n++) { if (test()) return; await tick(); }
  throw new Error("Bulk import review timeout");
}
async function check(web, checkboxFirst, mode = "success") {
  const dom = new JSDOM(fs.readFileSync(path.join(web, "index.html"), "utf8"), {
    url: "https://app.magnolie.invalid/", runScripts: "outside-only", pretendToBeVisual: true });
  const w = dom.window, messages = [];
  Object.defineProperty(w, "crypto", { value: webcrypto }); w.TextEncoder = TextEncoder; w.TextDecoder = TextDecoder;
  w.__MAGNOLIE_BRUECKE__ = "test";
  w.webkit = { messageHandlers: { test: { postMessage(text) {
    const message = JSON.parse(text); messages.push(message);
    if (message.cmd === "speichern") queueMicrotask(() => w.App.gespeichert({ id: message.id, ok: true }));
  } } } };
  try {
    w.eval(fs.readFileSync(path.join(web, "i18n.js"), "utf8")); w.MagnolieI18n.setLocale("en");
    w.eval(fs.readFileSync(path.join(web, "normative-timezones.js"), "utf8"));
    w.eval(fs.readFileSync(path.join(web, "anwendung.js"), "utf8")); w.document.dispatchEvent(new w.Event("DOMContentLoaded"));
    const T = w.OrganizerTest;
    if (typeof mode === "function") return await mode(w, T, messages);
    if (mode.startsWith("mixed-") || mode === "same-merge") return await checkTemplates(w, messages, mode);
    // Name-only candidates are deliberately not proof that either saved person
    // is the incoming one. Creating separate contacts needs no guessed target.
    w.App.init({ neu: false, daten: { kontakte: [
      { id: "a", vorname: "Alex", nachname: "Fixture", notiz: "Saved A" },
      { id: "b", vorname: "Alex", nachname: "Fixture", notiz: "Saved B" }
    ] } });
    const before = JSON.stringify(T.daten().kontakte);
    const count = mode === "page-late" || mode === "success" && checkboxFirst ? 27 : 2;
    const incoming = Array.from({ length: count }, (_, i) => ({ uid: "or6:synthetic:" + i,
      vorname: "Alex", nachname: "Fixture", notiz: "Incoming " + i }));
    const importing = w.App.importErgebnis({ kontakte: incoming });
    await until(() => w.document.querySelector('[data-import-rest]:not(:disabled)'));
    const change = field => field.dispatchEvent(new w.Event("change"));
    const rest = w.document.querySelector("[data-import-rest]");
    if (mode === "individual") {
      const individual = w.document.querySelector('[data-import-entscheidung="1"]');
      individual.value = "skip"; change(individual);
    }
    if (checkboxFirst) { rest.checked = true; change(rest); }
    let decision = w.document.querySelector('[data-import-entscheidung="0"]');
    decision.value = mode === "merge" ? "merge" : "new"; change(decision);
    if (mode === "page-late") {
      const next = Array.from(w.document.querySelectorAll(".kontakt-datei-pruefung button")).find(b => b.textContent === "Next");
      next.click();
      rest.checked = true; change(rest);
      assert.equal(w.document.querySelector('[data-import-entscheidung="26"]').value, "new", "Bulk checkbox did not use an earlier page's explicit choice");
      const prev = Array.from(w.document.querySelectorAll(".kontakt-datei-pruefung button")).find(b => b.textContent === "Previous page");
      prev.click();
    } else if (!checkboxFirst) { rest.checked = true; change(rest); }
    if (mode === "merge") {
      assert.equal(w.document.querySelector('[data-import-entscheidung="1"]').value, "",
        "Target-dependent merge propagated across ambiguous identities");
      w.document.querySelector("[data-import-anwenden]").click();
      await tick();
      assert.equal(messages.some(m => m.cmd === "mutations_snapshot"), false);
      w.document.querySelector(".kontakt-datei-pruefung .dialog-knoepfe button:last-child").click();
      await importing;
      assert.equal(JSON.stringify(T.daten().kontakte), before);
      return;
    }
    assert.equal(w.document.querySelector('[data-import-entscheidung="1"]').value, mode === "individual" ? "skip" : "new",
      "Explicit create-new-for-all left name-only conflicts undecided");
    if (count > 25) {
      const next = Array.from(w.document.querySelectorAll(".kontakt-datei-pruefung button")).find(b => b.textContent === "Next");
      next.click();
      assert.equal(w.document.querySelector('[data-import-entscheidung="26"]').value, "new", "Bulk choice missed the next page");
    }
    assert.equal(JSON.stringify(T.daten().kontakte), before, "Preview mutated the saved contacts");
    if (mode === "cancel") {
      w.document.querySelector(".kontakt-datei-pruefung .dialog-knoepfe button:last-child").click();
      await importing;
      assert.equal(JSON.stringify(T.daten().kontakte), before);
      assert.equal(messages.some(m => m.cmd === "mutations_snapshot"), false);
      return;
    }
    if (mode === "stale") {
      T.daten().kontakte[0].notiz = "Concurrent local edit";
      w.document.querySelector("[data-import-anwenden]").click();
      await importing;
      assert.equal(T.daten().kontakte.length, 2);
      assert.equal(T.daten().kontakte[0].notiz, "Concurrent local edit");
      assert.equal(messages.some(m => m.cmd === "mutations_snapshot"), false);
      return;
    }
    w.document.querySelector("[data-import-anwenden]").click();
    await until(() => messages.some(m => m.cmd === "mutations_snapshot"));
    const snapshot = messages.find(m => m.cmd === "mutations_snapshot");
    w.App.mutationsSnapshot({ token: snapshot.token, ok: true });
    await importing;
    const expected = mode === "individual" ? incoming.slice(0, 1) : incoming;
    assert.equal(T.daten().kontakte.length, 2 + expected.length, "Bulk create did not retain incoming people separately");
    assert.equal(JSON.stringify(T.daten().kontakte.slice(0, 2)), before, "Bulk create changed an existing person");
    assert.deepEqual(Array.from(T.daten().kontakte.slice(2), k => k.notiz), expected.map(k => k.notiz));
  } finally { w.close(); }
}

async function checkTemplates(w, messages, mode) {
  const people = Array.from({ length: 4 }, (_, i) => ({
    uid: "synthetic-person-" + i, vorname: "Fixture " + i, firma: "Saved " + i,
    anschriften: [{ typen: ["WORK"], strasse: "Original " + i }]
  }));
  w.App.init({ neu: false, daten: { kontakte: people.map((k, i) => ({ ...k, id: "local-" + i })) } });
  const contacts = () => JSON.stringify(w.OrganizerTest.daten().kontakte);
  const before = contacts();
  const importing = w.App.importErgebnis({ kontakte: people.map((k, i) => ({
    ...k, firma: "Incoming " + i, anschriften: [{ typen: ["WORK"], strasse: "Incoming " + i }]
  })) });
  await until(() => w.document.querySelector("[data-import-rest]:not(:disabled)"));
  const choice = i => w.document.querySelector(`[data-import-entscheidung="${i}"]`);
  const field = (i, selector) => choice(i).closest("details").querySelector(selector);
  const choose = (input, value) => {
    assert.ok(input && !input.disabled);
    input.value = value;
    assert.equal(input.value, value);
    input.dispatchEvent(new w.Event("change"));
  };
  const actions = mode === "mixed-replace" ? ["replace", "new"] :
    mode === "mixed-new" ? ["new", "replace"] : ["merge", "merge"];
  const company = '[data-import-feld="firma"]', address = '[data-import-liste="anschriften"]';
  for (const [i, action] of actions.entries()) {
    choose(choice(i), action);
    if (action === "merge") {
      choose(field(i, company), i && mode === "mixed-field" ? "keep" : "incoming");
      choose(field(i, address), i && mode === "mixed-list" ? "keep" : "add");
    }
  }
  assert.deepEqual([choice(2).value, choice(3).value], ["", ""]);
  const rest = w.document.querySelector("[data-import-rest]");
  rest.checked = true;
  rest.dispatchEvent(new w.Event("change"));
  if (mode === "same-merge") {
    for (const i of [2, 3]) {
      assert.equal(choice(i).value, "merge");
      assert.equal(field(i, company).value, "incoming");
      assert.equal(field(i, address).value, "add");
    }
  } else {
    assert.ok(!choice(2).value && !choice(3).value, "Ambiguous bulk choice applied: " + choice(2).value);
    w.document.querySelector("[data-import-anwenden]").click();
    await tick();
    assert.ok(w.document.querySelector("[data-import-anwenden]"));
    choose(choice(2), "new");
    assert.deepEqual([choice(2).value, choice(3).value], ["new", "new"]);
  }
  assert.deepEqual([choice(0).value, choice(1).value], actions);
  if (actions[0] === "merge") {
    assert.equal(field(0, company).value, "incoming");
    assert.equal(field(1, company).value, mode === "mixed-field" ? "keep" : "incoming");
    assert.equal(field(0, address).value, "add");
    assert.equal(field(1, address).value, mode === "mixed-list" ? "keep" : "add");
  }
  w.document.querySelector(".kontakt-datei-pruefung .dialog-knoepfe button:last-child").click();
  await importing;
  assert.equal(contacts(), before);
  assert.equal(messages.some(m => m.cmd === "mutations_snapshot" || m.cmd === "speichern"), false);
}

function fixture(n) {
  const types = ["HOME", "WORK", "HOME", "WORK"];
  const telefone = types.map((type, i) => ({
    wert: `+120255501${n}${i}`, typen: [type, i < 2 ? "VOICE" : "CELL"]
  }));
  const anschriften = types.map((type, i) => ({
    postfach: `Box ${n}${i}`, zusatz: `Unit ${i}`, strasse: `Fixture Lane ${n}${i}`, plz: `000${n}${i}`, ort: `Test City ${i}`,
    region: `Region ${n}`, land: "Testland", typen: [type]
  }));
  return { uid: `or6:fixture:${n}`, vorname: "Alex", nachname: "Fixture", notiz: `Card ${n}`,
    telefone, anschriften };
}

function payload() {
  // Two identical rows must still create separate people. Within a row,
  // redundant list entries must not displace other values of the same type.
  const kontakte = [1, 2, 3, 3].map(n => {
    const card = fixture(n);
    card.telefone.push({ ...card.telefone[1] });
    card.anschriften.push({ ...card.anschriften[0] });
    return card;
  });
  return { kontaktQuelle: "synthetic:bulk-new", kontakte };
}

async function fieldRun(web, checkboxFirst, bulk) {
  return check(web, checkboxFirst, async (w, T, messages) => {
    w.App.init({ neu: false, daten: { kontakte: [
      { ...fixture(0), id: "saved-a" }, { ...fixture(0), id: "saved-b", uid: "or6:fixture:b" }
    ] } });
    const before = JSON.stringify(T.daten().kontakte);
    const query = selector => w.document.querySelector(selector);
    const row = i => query(`[data-import-entscheidung="${i}"]`);
    const ready = () => query("[data-import-rest]:not(:disabled)");
    const choose = (i, value) => {
      const field = row(i);
      assert.equal(field.disabled, false);
      field.value = value;
      field.dispatchEvent(new w.Event("change"));
    };
    const importing = w.App.importErgebnis(payload());
    await until(ready);
    const choices = () => [0, 1, 2, 3].map(i => row(i).value);
    assert.deepEqual(choices(), ["", "", "", ""]);
    choose(1, "skip");
    if (bulk && checkboxFirst) ready().click();
    choose(0, "new");
    if (bulk && !checkboxFirst) ready().click();
    assert.equal(ready().checked, bulk);
    if (!bulk) {
      assert.deepEqual(choices(), ["new", "skip", "", ""]);
      choose(2, "new");
      choose(3, "new");
    }
    assert.deepEqual(choices(), ["new", "skip", "new", "new"]);
    assert.equal(JSON.stringify(T.daten().kontakte), before);
    query("[data-import-anwenden]").click();
    const snapshot = () => messages.find(m => m.cmd === "mutations_snapshot");
    await until(snapshot);
    w.App.mutationsSnapshot({ token: snapshot().token, ok: true });
    await importing;

    const saved = T.daten().kontakte;
    assert.equal(saved.length, 5);
    assert.equal(JSON.stringify(saved.slice(0, 2)), before);
    assert.ok(saved.every(k => k.id));
    assert.equal(new Set(saved.map(k => k.id)).size, 5);
    const actual = JSON.parse(JSON.stringify(saved.slice(2).map(k => ({
      uid: k.uid, vorname: k.vorname, nachname: k.nachname, notiz: k.notiz,
      telefon: k.telefon, mobil: k.mobil, telefone: k.telefone,
      strasse: k.strasse, plz: k.plz, ort: k.ort, anschriften: k.anschriften
    }))));
    assert.deepEqual(actual, [1, 3, 3].map(n => {
      const card = fixture(n);
      const { strasse, plz, ort } = card.anschriften[0];
      return { ...card, telefon: `+120255501${n}0`, mobil: `+120255501${n}2`, strasse, plz, ort };
    }));
    const rejected = Array.from(T.daten().kontaktImportAblehnungen);
    assert.equal(rejected.length, 1);

    const after = JSON.stringify(saved);
    const repeat = w.App.importErgebnis(payload());
    await until(ready);
    assert.deepEqual(choices().map(value => value === "skip"), [false, true, false, false]);
    query(".kontakt-datei-pruefung .dialog-knoepfe button:last-child").click();
    await repeat;
    assert.equal(JSON.stringify(T.daten().kontakte), after);
    assert.deepEqual(Array.from(T.daten().kontaktImportAblehnungen), rejected);
    assert.equal(messages.filter(m => m.cmd === "mutations_snapshot").length, 1);
    return { actual, rejected };
  });
}

(async () => {
  const results = [];
  for (const web of require("./web-test-roots")) for (const [checkboxFirst, mode] of [
    [true, "success"], [false, "success"], [false, "page-late"], [true, "merge"], [true, "individual"], [true, "cancel"], [true, "stale"],
    [false, "mixed-replace"], [false, "mixed-new"], [false, "mixed-field"], [false, "mixed-list"], [false, "same-merge"]
  ]) {
    try { await check(web, checkboxFirst, mode); results.push({ web, checkboxFirst, mode, passed: true }); }
    catch (error) { results.push({ web, checkboxFirst, mode, passed: false, error: error.message }); }
  }
  for (const web of require("./web-test-roots")) {
    const individual = await fieldRun(web, false, false);
    for (const checkboxFirst of [true, false]) {
      const mode = checkboxFirst ? "fields-rest-then-new" : "fields-new-then-rest";
      try {
        const bulk = await fieldRun(web, checkboxFirst, true);
        assert.deepEqual(bulk, individual);
        results.push({ web, mode, passed: true });
      } catch (error) { results.push({ web, mode, passed: false, error: error.message }); }
    }
  }
  console.log(JSON.stringify(results, null, 2));
  assert.ok(results.every(result => result.passed), "Bulk create-new review failed");
})().catch(error => { console.error(error); process.exitCode = 1; });
