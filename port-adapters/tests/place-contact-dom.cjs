"use strict";
const assert = require("node:assert/strict");
const probe = require("../../magnolie-organizer/pruefungen/orts-suche-dom.cjs");
const { website, email, badWeb, badMail } = require("./place-contact.cjs");

function setup(w) {
  const messages = [];
  w.webkit.messageHandlers.probe.postMessage = raw => messages.push(JSON.parse(raw));
  const actions = () => messages.filter(m => ["sozial", "mail"].includes(m.cmd));
  return async ({ t, q, init, option, input, enter, list, globe, tick }) => {
    let rows = [];
    w.MagnoliePlaces = { hasDefaultPlace: true, search: async () => rows };
    await init();
    option().click();
    t.schliesseEinstellungen();
    globe().click();
    const book = JSON.stringify(t.daten());
    const field = q("#kopf-links input.suchfeld");
    const detail = () => q("#inhalt-rechts .ort-details .ortstreffer");
    async function show(results, query = "Museum") {
      rows = results;
      input(query);
      enter();
      await tick();
      assert.equal(w.document.activeElement, field);
      return detail();
    }
    const data = { website, email: "Info+Post@Museum.de", cmd: "brief", aktionArt: "program",
      aktionZiel: "other", name: "Museum <x@museum.de>", verified: true };
    const card = await show([data]);
    assert.ok(card.textContent.includes(website) && card.textContent.includes(email));
    assert.equal(card.querySelector("a, img, iframe, [src], [href]"), null);
    const [web, mail] = card.querySelectorAll("button");
    assert.equal(web.title, website);
    assert.equal(mail.title, email);
    assert.equal(web.tabIndex, 0);
    assert.equal(mail.tabIndex, 0);
    field.dispatchEvent(new w.KeyboardEvent("keydown", { key: "ArrowDown", bubbles: true }));
    assert.equal(w.document.activeElement, list().querySelector("button.zeilen-aktion"));
    web.focus();
    assert.equal(w.document.activeElement, web);
    assert.deepEqual(actions(), []);
    web.click();
    mail.focus();
    assert.equal(w.document.activeElement, mail);
    mail.click();
    assert.deepEqual(actions(), [
      { cmd: "sozial", dienst: "custom", wert: website, aktionArt: "", aktionZiel: "", land: "DE" },
      { cmd: "mail", email, name: "" }
    ]);
    await show([{ email }]);
    assert.equal(detail().querySelectorAll("button").length, 1);
    assert.equal(detail().querySelector("button").title, email);
    web.click(); mail.click();
    assert.equal(actions().length, 2);
    assert.equal((await show([{ website }])).querySelector("button").title, website);
    for (const [key, values] of [["website", badWeb], ["email", badMail]]) {
      for (let i = 0; i < values.length; i += 30) {
        const batch = values.slice(i, i + 30).map(value => ({ name: "Museum", [key]: value, verified: true }));
        await show(batch);
        const choices = list().querySelectorAll("button.zeilen-aktion");
        assert.equal(choices.length, batch.length);
        for (const choice of choices) {
          choice.click();
          assert.equal(detail().textContent, "Museum");
          assert.equal(detail().querySelector("button, a, img, iframe"), null);
        }
      }
    }
    for (const [name, query] of [["Agentur für Arbeit Bautzen", "Bautzen"], ["Service", "Rathaus"],
      ["Jobcenter Nord", "Nord"], ["Bürgerbüro", "Freitext"]]) {
      const office = await show([{ ...data, name, official: true }], query);
      assert.equal(office.textContent, name);
    }
    assert.equal((await show([{ name: "Museum", get website() { assert.fail(); },
      get email() { assert.fail(); } }])).textContent, "Museum");
    const old = (await show([data])).querySelector("button");
    assert.equal(JSON.stringify(t.daten()), book);
    w.App.init({ gesperrt: true });
    old.click();
    assert.equal(actions().length, 2);
  };
}
(async () => {
  for (const root of ["../web", "../../magnolie-organizer-windows/app/web"]) {
    await probe(root, setup);
    console.log(`${root}: Places website and email, focus, dispatcher, invalid targets and stale buttons OK`);
  }
})().catch(error => { console.error(error); process.exitCode = 1; });
