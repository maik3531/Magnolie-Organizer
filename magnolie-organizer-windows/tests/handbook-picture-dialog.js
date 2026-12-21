"use strict";

const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const { JSDOM } = require("jsdom");

// Exercise the standalone Windows copy even when the Linux sibling is present.
const web = path.resolve(__dirname, "../shared/magnolie-handbuch/web");
const read = name => fs.readFileSync(path.join(web, name), "utf8");
const { window: w } = new JSDOM(read("index.html"), {
  url: "https://handbuch.magnolie.test/", runScripts: "outside-only", pretendToBeVisual: true
});
try {
  const d = w.document, calls = [];
  w.webkit = { messageHandlers: { bruecke: { postMessage: value => calls.push(value) } } };
  w.__MAGNOLIE_PLATFORM__ = "windows";
  w.eval(read("i18n.js"));
  w.eval(read("i18n/de.js"));
  w.MagnolieI18n.setLocale("de");
  for (const name of ["mobile-downloads.js", "inhalt.js", "platform.js"]) w.eval(read(name));
  const id = "picture-fixture";
  // Collect existing figures on one test page without loading the image files.
  const figures = ["the-week-view", "the-task-list", "creating-a-contact",
    "birthdays-and-special-occasions", "sms-spelling", "phone-pair-code-compare",
    "phone-pair-remove", "phone-call-assignment"].map(pageId => {
    const body = d.createElement("div");
    body.innerHTML = w.HANDBUCH_SEITEN.find(page => page.id === pageId).inhalt;
    return body.querySelector("figure img[src][alt]").closest("figure").outerHTML;
  });
  w.HANDBUCH_SEITEN = [
    w.HANDBUCH_SEITEN.find(page => page.platzhalter === "inhalt"),
    { id, titel: "Abbildungen", inhalt: figures.join("") },
    { id: "exceptions", titel: "Test", inhalt: `<figure>
      <img class="autorenfoto" alt="Portrait"><img class="kaffee-qr" alt="QR">
      <img class="download-qr" alt="Download"><a href="#link"><img alt="Link"></a>
      <img alt=""></figure>` }
  ];
  const qr = [];
  w.MagnolieQr = { bind: image => qr.push(image.className) };
  const dialog = d.querySelector("#handbuch-bild"), close = dialog.querySelector("button");
  assert.equal(close.closest("form").getAttribute("method"), "dialog");
  assert.equal(close.textContent, "Schließen");
  // jsdom lacks the browser's modal focus management. Check the focus handed to it.
  let opener;
  dialog.showModal = () => { opener = d.activeElement; dialog.open = true; close.focus(); };
  w.eval(read("handbuch.js"));
  if (!w.Handbuch) d.dispatchEvent(new w.Event("DOMContentLoaded"));
  w.Handbuch.oeffneBuch();
  w.Handbuch.blaettereZuId(id);
  const images = d.querySelectorAll("#seiten figure img[src]");
  assert.equal(images.length, 8);
  const key = (node, value, options = {}) => node.dispatchEvent(new w.KeyboardEvent(
    "keydown", { key: value, bubbles: true, cancelable: true, ...options }));
  const spread = w.Handbuch.bogen();
  for (const image of images) {
    assert.equal(image.tabIndex, 0);
    assert.equal(image.getAttribute("aria-haspopup"), "dialog");
    assert.equal(image.title, "Zum Öffnen anklicken");
    assert.ok(key(image, "Enter", { ctrlKey: true }) && !dialog.open);
    for (const action of ["click", "Enter", " "]) {
      if (action === "click") image.click();
      else assert.equal(key(image, action), false);
      assert.equal(opener, image);
      assert.ok(dialog.open);
      assert.equal(dialog.querySelector("img").src, image.src);
      assert.equal(d.getElementById(dialog.getAttribute("aria-labelledby")).textContent, image.alt);
      assert.ok(key(close, "ArrowLeft") && key(close, "Escape"));
      assert.equal(w.Handbuch.bogen(), spread);
      dialog.open = false;
    }
  }
  assert.deepEqual(qr, ["kaffee-qr", "download-qr"]);
  for (const image of d.querySelectorAll("#seiten figure img:not([src])")) {
    assert.ok(!image.hasAttribute("aria-haspopup"));
    image.click();
    assert.ok(!dialog.open);
  }
  assert.deepEqual(calls, []);
  console.log("Windows handbook: pictures, keyboard, dialog focus and exclusions passed");
} finally { w.close(); }
