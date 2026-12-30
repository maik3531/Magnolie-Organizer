"use strict";
// Compare the visible chapter strings, not whole files containing all translations.
const fs = require("node:fs");
const path = require("node:path");
const crypto = require("node:crypto");
const { JSDOM, VirtualConsole } = require("jsdom");
const root = path.resolve("magnolie-handbuch");
const { verifyPageIds } = require(path.join(root, "pruefungen/handbook_inventory.js"));
const read = file => fs.readFileSync(path.join(root, file), "utf8");
const languages = ["en", ...read("po/LINGUAS").trim().split(/\s+/)];
const editions = ["linux", "windows", "macos", "tablet"];
const sha = text => crypto.createHash("sha256").update(text).digest("hex");
let stage = "start";
function check(ok) { if (!ok) throw new Error("comparison"); }
function collect() {
  const books = {};
  const scripts = ["i18n.js", ...languages.map(id => `i18n/${id}.js`),
    "mobile-downloads.js", "inhalt.js", "platform.js"].map(file => read("web/" + file));
  for (const platform of editions) {
    let failed = false;
    const virtualConsole = new VirtualConsole();
    virtualConsole.on("jsdomError", () => { failed = true; });
    const dom = new JSDOM("<!doctype html><html></html>", { runScripts: "outside-only", virtualConsole });
    try {
      const w = dom.window;
      w.__MAGNOLIE_PLATFORM__ = platform;
      for (const script of scripts) w.eval(script);
      for (const lang of languages) {
        stage = `${platform}/${lang}`;
        w.MagnolieI18n.setLocale(lang);
        check(!failed && w.document.documentElement.lang === lang.toLowerCase().replace("_", "-"));
        verifyPageIds(w.HANDBUCH_SEITEN, stage);
        books[stage] = Array.from(w.HANDBUCH_SEITEN, ({ id, kapitel, titel, inhalt }) =>
          [id, sha(JSON.stringify([kapitel, titel])), sha(inhalt)]);
      }
    } finally { dom.window.close(); }
  }
  return books;
}
try {
  const [mode, file] = process.argv.slice(2);
  check(languages.length === 20 && new Set(languages).size === 20);
  const books = collect();
  check(Object.keys(books).length === 80);
  if (mode === "before") {
    fs.writeFileSync(file, JSON.stringify(books), { flag: "wx" });
  } else {
    check(mode === "after");
    const original = JSON.parse(fs.readFileSync(file, "utf8"));
    check(JSON.stringify(Object.keys(books)) === JSON.stringify(Object.keys(original)));
    let changed = 0, total = 0;
    for (const [which, items] of Object.entries(books)) {
      stage = which;
      const lang = which.split("/")[1];
      check(items.length === original[which].length);
      for (const [index, [id, title, body]] of items.entries()) {
        const [oldId, oldTitle, oldBody] = original[which][index];
        stage = `${which}/${id}`;
        check(oldId === id && oldTitle === title);
        const expected = id === "creating-a-contact" ||
          id === "searching-and-using-the-alphabetical-index" ||
          (lang === "ar" && id === "printing-and-duplicate-contacts");
        check((oldBody !== body) === expected);
        changed += Number(expected);
        total++;
      }
    }
    check(total === 13840 && changed === 164);
    console.log(`PAGES923 PASS books=80 chapters=${total} changed=${changed} otherChanges=0`);
  }
} catch {
  console.error(`PAGES923 FAIL ${stage}`);
  process.exitCode = 1;
}
