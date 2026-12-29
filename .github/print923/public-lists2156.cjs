"use strict";

// #923: run from the public repository root after kataloge_bauen.py.
const fs = require("node:fs");
const path = require("node:path");
let stage = "setup";

function check(ok) {
  if (!ok) throw new Error(stage);
}

function lists(document, page) {
  const box = document.createElement("div");
  box.innerHTML = page.inhalt || "";
  // Fail closed if flattening in document order would lose nesting.
  check(!box.querySelector("ol ol, ol[reversed], ol[type], ol > li[value]"));
  return Array.from(box.querySelectorAll("ol"), ol => {
    const items = ol.querySelectorAll(":scope > li");
    check(items.length > 0 && ol.start > 0);
    return Array.from(items, (_, i) => ol.start + i);
  });
}

function main() {
  const { JSDOM, VirtualConsole } = require("jsdom");
  const root = path.resolve("magnolie-handbuch");
  const { verifyPageIds } = require(path.join(root, "pruefungen/handbook_inventory.js"));
  const read = name => fs.readFileSync(path.join(root, name), "utf8");
  const languages = ["en", ...read("po/LINGUAS").trim().split(/\s+/)];
  check(languages.length === 20 && new Set(languages).size === 20);
  check(languages.every(code => /^[a-z]{2,3}(?:_[A-Z]{2})?$/.test(code)));
  const html = read("web/index.html");
  const scripts = ["i18n.js", ...languages.map(code => `i18n/${code}.js`),
    "i18n-start.js", "mobile-downloads.js", "inhalt.js", "platform.js"]
    .map(name => read("web/" + name));
  let chapters;
  for (const language of languages) {
    stage = language;
    const console = new VirtualConsole();
    let failed = false;
    console.on("jsdomError", () => { failed = true; });
    const dom = new JSDOM(html, { runScripts: "outside-only", virtualConsole: console });
    try {
      const w = dom.window;
      w.__MAGNOLIE_PLATFORM__ = "linux";
      w.__MAGNOLIE_SPRACHE__ = language;
      for (const script of scripts) w.eval(script);
      check(!failed && w.document.documentElement.lang === language.replace("_", "-").toLowerCase());
      verifyPageIds(w.HANDBUCH_SEITEN, language);
      const current = Array.from(w.HANDBUCH_SEITEN, (page, index) => {
        stage = `${language} chapter=${index + 1}`;
        const structure = lists(w.document, page);
        if (chapters) check(JSON.stringify(structure) === JSON.stringify(chapters[index]));
        return structure;
      });
      chapters ??= current;
    } finally {
      dom.window.close();
    }
  }
  check(chapters.some(chapter => chapter.length));
  process.stdout.write(JSON.stringify({ languages, chapters }) + "\n");
}

try {
  main();
} catch {
  // DOM errors and assertion messages can contain source text.
  console.error(`PRINT923 FAIL lists ${stage}`);
  process.exitCode = 1;
}
