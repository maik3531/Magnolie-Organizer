"use strict";
// Exercise the real rendered task card, completed list and print selection. The
// concurrent edits below stand in for another writer while a dialog is open.
const assert = require("node:assert/strict");
const { boot, roots } = require("./desktop-state-regressions.js");
const tick = () => new Promise(resolve => setImmediate(resolve));
const find = (root, selector, text) => {
  const rows = [...root.querySelectorAll(selector)].filter(n => n.textContent.includes(text));
  assert.equal(rows.length, 1, selector + " / " + text);
  return rows[0];
};
const plain = value => JSON.parse(JSON.stringify(value));
const task = (id, person = "one") => ({
  id, uid: id + "-uid", titel: "Test " + id, personen: [person], sync: true,
  erledigt: true, geaendert: 42, prio: 2, notiz: "kept"
});

async function exercise(web, route, action) {
  const single = route === "single", print = route === "print";
  const positive = ["confirm", "no-trash", "other-edited", "parent"].includes(action);
  const fixture = {
    personen: [{id:"one",name:"One"}, {id:"two",name:"Two"}],
    aufgaben: [task("alpha"), task("beta"), task("outside", "two")],
    einstellungen: {papierkorb: {an: action !== "no-trash"}}
  };
  if (action === "parent") fixture.aufgaben[0].elternUid = "beta-uid";
  const b = await boot(web, fixture);
  try {
    const errors = [];
    b.w.addEventListener("error", e => errors.push(e.message));
    const d = b.w.document, q = s => d.querySelector(s);
    b.t.zustand().aufgaben.filter.person = "one";
    await b.t.wechsel("aufgaben");
    const book = b.t.daten(), rows = book.aufgaben;
    const row = id => rows.find(t => t.id === id);
    const beta = row("beta");
    assert.equal(rows.length, 3);
    assert.ok(beta && beta.erledigt);
    assert.equal(book.einstellungen.papierkorb.an, action !== "no-trash");
    if (action === "parent") assert.equal(row("alpha").elternUid, beta.uid);
    let button, sheet;
    if (print) {
      q("#knopf-drucken").click();
      sheet = q("#druck-schleier");
      find(sheet, "button", "None").click();
      for (const id of ["alpha", "beta"]) {
        find(sheet, ".druck-zeile", "Test " + id).querySelector("input").click();
      }
      button = find(sheet, "button", "Delete selection");
    } else if (single) {
      button = find(q("#inhalt-links"), "li.zeile", "Test beta").querySelector(".loesch-x");
    } else button = q(".zwischentitel button");
    assert.ok(button && !button.disabled);
    const guard = action === "during-guard";
    if (guard) b.input("#aufgabe-titel", "Independent unsaved draft");
    if (action === "before-click") beta.notiz = "changed after rendering";
    const start = b.timers.length, saves = b.saves().length;
    button.click();
    if (guard) {
      await tick();
      beta.notiz = "changed during navigation";
      b.answer("Discard");
    }
    await tick();
    const shown = !q("#dialog-schleier").classList.contains("verborgen");
    if (shown) assert.match(q("#dialog-text").textContent,
      print ? /2 selected entries/ : single ? /Test beta/ : /2 completed tasks/);
    else assert.ok(guard || action === "before-click", "no confirmation");
    switch (action) {
      case "replace": rows[rows.indexOf(beta)] = plain(beta); break;
      case "new-uid": rows[rows.indexOf(beta)] = {...beta, uid:"replacement-uid"}; break;
      case "edit": beta.notiz = "different content, same timestamp"; break;
      case "nested": beta.personen.push("two"); break;
      case "duplicate-id": rows.push({...beta, uid:"different-uid"}); break;
      case "duplicate-uid": rows.push({...beta, id:"different-id"}); break;
      case "missing": rows.splice(rows.indexOf(beta),1); break;
      case "reopened": beta.erledigt = false; break;
      case "other-edited": row("outside").notiz = "irrelevant edit"; break;
    }
    const before = JSON.stringify(book);
    if (shown) q(action === "cancel" ? "#dialog-nein" : "#dialog-ja").click();
    await tick();
    assert.deepEqual(errors, []);
    assert.equal(b.saves().length, saves);
    const timers = b.timers.slice(start).filter(t => !t.cancelled && t.fn === b.t.speichereJetzt);
    if (!positive) {
      assert.ok(JSON.stringify(b.t.daten()) === before, "mutated current book");
      assert.equal(timers.length, 0, "scheduled a save");
      if (action !== "cancel") assert.equal(q("#zettel").textContent, "Conflict");
      if (print) assert.equal(sheet.querySelectorAll(".druck-zeile input:checked").length, 2);
      return;
    }
    assert.equal(timers.length, 1, "expected one pending save");
    timers[0].fn(); await tick();
    assert.equal(b.saves().length, saves + 1);
    const saved = JSON.parse(b.ack().text);
    const deleted = single ? ["beta"] : ["alpha","beta"];
    assert.deepEqual(saved.aufgaben.map(t => t.id).sort(), single ? ["alpha","outside"] : ["outside"]);
    assert.deepEqual(saved.papierkorb.map(t => t.eintrag.id).sort(), action === "no-trash" ? [] : deleted);
    assert.deepEqual(saved.geloescht.aufgaben.map(t => t.uid).sort(), print ? [] : deleted.map(id => id + "-uid"));
    if (action === "other-edited") assert.equal(saved.aufgaben.find(t => t.id === "outside").notiz, "irrelevant edit");
    if (action === "parent" && single) assert.equal(saved.aufgaben.find(t => t.id === "alpha").elternUid, "");
  } finally { b.close(); }
}

(async () => {
  const failures = [];
  let count = 0;
  assert.ok(roots.length);
  for (const web of roots) {
    for (const route of ["single","clear","print"]) {
      for (const action of ["confirm","no-trash","other-edited","parent","cancel","replace","new-uid","edit",
        "nested","duplicate-id","duplicate-uid","missing","reopened","before-click",
        ...(route === "print" ? [] : ["during-guard"])]) {
        const label = `${web} ${route} ${action}`;
        count++;
        try { await exercise(web, route, action); console.log("PASS",label); }
        catch (err) {
          failures.push(label);
          console.error("FAIL",label,err.stack.split("\n").slice(0,7).join(" "));
        }
      }
    }
  }
  console.log(`${count-failures.length}/${count} task deletion checks passed`);
  if (failures.length) process.exitCode = 1;
})().catch(err => { console.error(err); process.exitCode = 1; });
